"""Pure Layer-2 8-plot semester arcs draw logic, Plot #7 protection, expiration scars, and Summer cleanup."""
from __future__ import annotations

import copy
import hashlib
import json
import random
import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import db
from content.data_paths import load_high_school_semester_arcs_catalog
from mechanics.world.events.engine import spawn_quest_world_scar

from .exams import register_term_arc_rollover_hook

SUPPORTED_LOCALES: Tuple[str, ...] = ("en", "pl", "ms", "de", "zh")
_PLOT_FRAMED_CLASSMATE: str = "hs_arc_framed_classmate"
_DEFAULT_CURFEW_MINUTE: int = 1200  # 20:00
_ROMANTIC_TRACK_MARKERS: frozenset[str] = frozenset({
    "romantic",
    "romance",
    "dating",
    "partner",
    "lover",
    "boyfriend",
    "girlfriend",
    "spouse",
    "engaged",
    "intimate",
})
_SCAR_SESSION_EXTRA_KEYS_TO_CLEAR: Tuple[str, ...] = (
    "condemned_wing_nodes",
    "hs_scar_early_curfew",
    "hs_scar_condemned_wing",
    "hs_scar_conduct_crackdown",
    "hs_scar_club_lockout",
    "hs_scar_harsh_proctoring",
    "hs_scar_morale_slump",
    "hs_scar_classmate_suspended",
    "hs_scar_heritage_closure",
)


def _normalize_locale(raw_lang: Any) -> str:
    code = str(raw_lang or "en").strip().lower().split("-")[0].split("_")[0]
    return code if code in SUPPORTED_LOCALES else "en"


def _localized_text(value: Any, lang: str = "en") -> str:
    if isinstance(value, Mapping):
        eff = _normalize_locale(lang)
        picked = value.get(eff)
        if picked is not None and str(picked).strip():
            return str(picked).strip()
        fallback = value.get("en")
        return str(fallback).strip() if fallback is not None else ""
    return str(value or "").strip()


def _parse_json_dict(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _parse_json_list(raw: Any) -> List[Any]:
    if isinstance(raw, (list, tuple)):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return []


def _extract_arc_id(entry: Any) -> str:
    if isinstance(entry, Mapping):
        return str(entry.get("arc_id") or entry.get("id") or "").strip()
    return str(entry or "").strip()


def _normalize_id_set(raw_ids: Optional[Sequence[Any] | Set[str]]) -> Set[str]:
    out: Set[str] = set()
    for item in raw_ids or ():
        s = str(item or "").strip().lower()
        if s:
            out.add(s)
    return out


def _get_catalog_plots() -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    catalog = load_high_school_semester_arcs_catalog()
    raw_plots = catalog.get("plots") or {}
    plots: Dict[str, Dict[str, Any]] = {
        str(k): dict(v) for k, v in raw_plots.items() if isinstance(v, Mapping)
    }
    raw_order = catalog.get("plot_order") or list(plots.keys())
    order: List[str] = [str(k) for k in raw_order if str(k) in plots]
    for k in sorted(plots.keys()):
        if k not in order:
            order.append(k)
    return order, plots


def _stable_shuffle(items: Sequence[str], seed_material: str) -> List[str]:
    digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest, "big"))
    out = list(items)
    rng.shuffle(out)
    return out


def draw_semester_arcs(
    session_id: int,
    scenario_key: str,
    prev_year_arc_ids: Sequence[str] = (),
    *,
    school_year_number: int = 1,
) -> List[str]:
    """Deterministically draw 4 unique semester arc IDs; Year 2+ prioritizes unused plots first."""
    all_ids, _plots = _get_catalog_plots()
    if len(all_ids) <= 4:
        return list(all_ids)

    prev_set = {_extract_arc_id(entry) for entry in (prev_year_arc_ids or ())}
    prev_set.discard("")

    unused = [aid for aid in all_ids if aid not in prev_set]
    used = [aid for aid in all_ids if aid in prev_set]

    base_seed = f"hs_arcs:{int(session_id or 0)}:{str(scenario_key or '').strip().lower()}:{int(school_year_number or 1)}"
    picked = _stable_shuffle(unused, f"{base_seed}:unused")[:4]
    if len(picked) < 4:
        topup = _stable_shuffle(used, f"{base_seed}:used")
        for aid in topup:
            if aid not in picked:
                picked.append(aid)
            if len(picked) >= 4:
                break
    return picked


def _build_contact_lookup(session_id: int) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Map lowercased npc_id/contact_id and display_name -> contact dict for affinity and ID resolution."""
    by_id: Dict[str, Dict[str, Any]] = {}
    by_name: Dict[str, Dict[str, Any]] = {}
    if session_id <= 0:
        return by_id, by_name
    try:
        contacts = db.get_contacts(int(session_id), resolve_relations=False, ensure_scene=False) or []
    except sqlite3.OperationalError:
        return by_id, by_name
    for c in contacts:
        if not isinstance(c, Mapping):
            continue
        c_dict = dict(c)
        for key_field in ("npc_id", "actor_key", "id"):
            val = str(c_dict.get(key_field) or "").strip().lower()
            if val:
                by_id[val] = c_dict
        nm = str(c_dict.get("name") or "").strip().lower()
        if nm:
            by_name[nm] = c_dict
    return by_id, by_name


def _contact_for_rank_row(
    row: Mapping[str, Any],
    by_id: Mapping[str, Dict[str, Any]],
    by_name: Mapping[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    akey = str(row.get("actor_key") or "").strip().lower()
    if akey and akey in by_id:
        return by_id[akey]
    dname = str(row.get("display_name") or "").strip().lower()
    if dname and dname in by_name:
        return by_name[dname]
    return None


def _row_matches_id_set(
    row: Mapping[str, Any],
    id_set: Set[str],
    by_id: Mapping[str, Dict[str, Any]],
    by_name: Mapping[str, Dict[str, Any]],
) -> bool:
    if not id_set:
        return False
    akey = str(row.get("actor_key") or "").strip().lower()
    dname = str(row.get("display_name") or "").strip().lower()
    if akey and akey in id_set:
        return True
    if dname and dname in id_set:
        return True
    contact = _contact_for_rank_row(row, by_id, by_name)
    if contact is not None:
        for field in ("npc_id", "actor_key", "id", "name"):
            val = str(contact.get(field) or "").strip().lower()
            if val and val in id_set:
                return True
    return False


def _row_affinity(
    row: Mapping[str, Any],
    by_id: Mapping[str, Dict[str, Any]],
    by_name: Mapping[str, Dict[str, Any]],
) -> float:
    contact = _contact_for_rank_row(row, by_id, by_name)
    if contact is None:
        return 0.0
    raw = contact.get("relationship_score")
    if raw is None:
        raw = contact.get("affinity")
    try:
        return float(raw) if raw is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _discover_protected_contacts(session_id: int) -> Tuple[Set[str], Set[str]]:
    party_ids: Set[str] = set()
    romantic_ids: Set[str] = set()
    if session_id <= 0:
        return party_ids, romantic_ids

    try:
        party_rows = db.get_session_party_npcs(int(session_id)) or []
    except sqlite3.OperationalError:
        party_rows = []
    for p in party_rows:
        if not isinstance(p, Mapping):
            continue
        for field in ("npc_id", "actor_key", "name", "id"):
            val = str(p.get(field) or "").strip().lower()
            if val:
                party_ids.add(val)

    try:
        contacts = db.get_contacts(int(session_id), resolve_relations=False, ensure_scene=False) or []
    except sqlite3.OperationalError:
        contacts = []
    for c in contacts:
        if not isinstance(c, Mapping):
            continue
        track = str(c.get("relationship_track") or c.get("track") or "").strip().lower()
        b_info = _parse_json_dict(c.get("basic_info") if c.get("basic_info") is not None else c.get("basic_info_json"))
        rel_stage = str(b_info.get("relationship_stage") or b_info.get("romantic_status") or "").strip().lower()
        is_rom = (
            track in _ROMANTIC_TRACK_MARKERS
            or rel_stage in _ROMANTIC_TRACK_MARKERS
            or bool(b_info.get("is_romantic_partner"))
        )
        if is_rom:
            for field in ("npc_id", "actor_key", "name", "id"):
                val = str(c.get(field) or "").strip().lower()
                if val:
                    romantic_ids.add(val)

    return party_ids, romantic_ids


def select_framed_classmate(
    session_id: int,
    party_contact_ids: Optional[Set[str] | Sequence[str]] = None,
    romantic_contact_ids: Optional[Set[str] | Sequence[str]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Choose Plot #7 target classmate deterministically:
    - Excludes active party companions FIRST.
    - Excludes romantic partners SECOND.
    - If every non-party homeroom classmate is a romantic partner, falls back deterministically
      to the lowest-affinity non-party homeroom classmate (never returning None if non-party peers exist).
    """
    sid = int(session_id or 0)
    if sid <= 0:
        return None
    ranks = db.list_academic_ranks(sid) or []
    all_peers = [dict(r) for r in ranks if not bool(r.get("is_player"))]
    if not all_peers:
        return None

    active_peers = [r for r in all_peers if str(r.get("status") or "active").strip().lower() != "suspended"]
    peers = active_peers if active_peers else all_peers

    party_set = _normalize_id_set(party_contact_ids)
    romantic_set = _normalize_id_set(romantic_contact_ids)
    by_id, by_name = _build_contact_lookup(sid)

    non_party = [r for r in peers if not _row_matches_id_set(r, party_set, by_id, by_name)]
    if not non_party:
        return None

    unprotected = [r for r in non_party if not _row_matches_id_set(r, romantic_set, by_id, by_name)]
    pool = unprotected if unprotected else non_party
    pool.sort(
        key=lambda row: (
            _row_affinity(row, by_id, by_name),
            float(row.get("current_score") or 0.0),
            str(row.get("actor_key") or ""),
        )
    )
    return dict(pool[0])


def _is_hs_campus_scar_event(ev: Mapping[str, Any]) -> bool:
    meta = _parse_json_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
    mods = _parse_json_dict(ev.get("modifiers") if ev.get("modifiers") is not None else ev.get("modifiers_json"))
    if bool(meta.get("is_campus_scar")) or bool(mods.get("is_campus_scar")):
        return True
    if str(meta.get("scar_scope") or mods.get("scar_scope") or "").strip().lower() == "campus":
        return True
    for candidate in (
        ev.get("event_key"),
        ev.get("template_key"),
        meta.get("scar_type"),
        meta.get("scar_key"),
        mods.get("scar_type"),
        mods.get("scar_key"),
    ):
        if "hs_scar_" in str(candidate or "").strip().lower():
            return True
    return False


def _is_matching_arc_event(ev: Mapping[str, Any], arc_id: str, term: int) -> bool:
    if _is_hs_campus_scar_event(ev):
        return False
    meta = _parse_json_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
    ev_key = str(ev.get("event_key") or "").strip().lower()
    tmpl_key = str(ev.get("template_key") or "").strip().lower()
    meta_arc = str(meta.get("arc_id") or "").strip().lower()
    target = arc_id.strip().lower()
    if meta_arc == target or ev_key.startswith(target) or tmpl_key.startswith(target):
        return True
    if bool(meta.get("is_semester_arc")) and int(meta.get("term") or 0) == int(term):
        return True
    return False


def _emit_scar_peerpulse_post(
    session_id: int,
    *,
    scar_type: str,
    author_name: str,
    author_handle: str,
    content: str,
) -> bool:
    if session_id <= 0 or not content.strip():
        return False
    tag = "arc_scar"
    try:
        recent = db.get_gossip_feed_page(session_id, limit=25).get("posts") or []
    except sqlite3.OperationalError:
        return False
    needle = content.strip().lower()
    for row in recent:
        if (
            str(row.get("tag") or "").strip().lower() == tag
            and str(row.get("content") or "").strip().lower() == needle
        ):
            return False
    try:
        ids = db.save_gossip_feed(
            session_id,
            [
                {
                    "author_name": author_name or "Campus Watch",
                    "author_handle": author_handle or "@campus_watch",
                    "content": content.strip(),
                    "tag": tag,
                    "clue_hook": scar_type,
                    "time_ago": "Just now",
                }
            ],
        )
        return bool(ids)
    except sqlite3.OperationalError:
        return False


def expire_and_scar_term_arc(
    session_id: int,
    term: int,
    turn_number: int,
    *,
    day_number: Optional[int] = None,
    party_contact_ids: Optional[Set[str] | Sequence[str]] = None,
    romantic_contact_ids: Optional[Set[str] | Sequence[str]] = None,
    activate_next_term: bool = True,
) -> Dict[str, Any]:
    """
    Expire an unfinished semester arc chapter at term rollover (including Term 4):
    - Marks active chapter world events as `expired` (zero unearned rewards).
    - Records `arc_outcomes[str(term)]["status"] = "ignored_scar"` for Chronicle Tapestry.
    - Spawns peak `WorldScar` via `spawn_quest_world_scar(..., scar_tier="peak", spawn_remediation_bounty=False)`.
    - Emits deduplicated PeerPulse fallout.
    - For Plot #7 (`hs_arc_framed_classmate`), suspends the deterministically chosen protected peer.
    """
    sid = int(session_id or 0)
    safe_term = max(1, min(4, int(term or 1)))
    t_num = int(turn_number or 0)
    if sid <= 0:
        return {"ok": False, "skipped": True, "reason": "invalid_session", "term": safe_term}

    with db.UnitOfWork() as conn:
        return _expire_and_scar_term_arc_inner(
            sid,
            safe_term,
            t_num,
            day_number=day_number,
            party_contact_ids=party_contact_ids,
            romantic_contact_ids=romantic_contact_ids,
            activate_next_term=activate_next_term,
            conn=conn,
        )


def _expire_and_scar_term_arc_inner(
    sid: int,
    safe_term: int,
    t_num: int,
    *,
    day_number: Optional[int] = None,
    party_contact_ids: Optional[Set[str] | Sequence[str]] = None,
    romantic_contact_ids: Optional[Set[str] | Sequence[str]] = None,
    activate_next_term: bool = True,
    conn: sqlite3.Connection | None = None,
) -> Dict[str, Any]:
    acad_state = db.get_academic_state(sid, conn=conn)
    if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
        return {"ok": False, "skipped": True, "reason": "academic_inactive", "term": safe_term}

    outcomes = _parse_json_dict(acad_state.get("arc_outcomes_json"))
    term_key = str(safe_term)
    existing = outcomes.get(term_key)
    if isinstance(existing, Mapping):
        existing_status = str(existing.get("status") or "").strip().lower()
        if existing_status in ("completed", "resolved", "ignored_scar", "expired"):
            next_act = (
                activate_next_semester_arc_chapter(sid, safe_term, turn_number=t_num)
                if (activate_next_term and safe_term < 4)
                else None
            )
            return {
                "ok": True,
                "skipped": True,
                "already_recorded": True,
                "session_id": sid,
                "term": safe_term,
                "arc_id": str(existing.get("arc_id") or ""),
                "scar_type": str(existing.get("scar_type") or existing.get("scar_key") or ""),
                "status": existing_status,
                "outcome": dict(existing),
                "next_chapter_activation": next_act,
            }

    expired_chapter = 3
    active_arc_meta = outcomes.get("active_arc")
    if isinstance(active_arc_meta, Mapping):
        meta_ch = active_arc_meta.get("chapter")
        if meta_ch is not None and str(meta_ch).isdigit() and int(active_arc_meta.get("term") or safe_term) == safe_term:
            expired_chapter = max(1, min(3, int(meta_ch)))

    rolled = _parse_json_list(acad_state.get("rolled_arc_ids_json"))
    if len(rolled) < safe_term:
        return {"ok": False, "skipped": True, "reason": "no_arc_for_term", "term": safe_term}
    arc_id = _extract_arc_id(rolled[safe_term - 1])
    if not arc_id:
        return {"ok": False, "skipped": True, "reason": "empty_arc_id", "term": safe_term}

    _order, plots = _get_catalog_plots()
    plot = plots.get(arc_id)
    if plot is None:
        return {
            "ok": False,
            "skipped": True,
            "reason": "unknown_arc_id",
            "arc_id": arc_id,
            "term": safe_term,
        }

    sess = db.get_session(sid) or {}
    lang = _normalize_locale(sess.get("narration_language") or sess.get("language") or "en")
    eff_day = max(1, int(day_number if day_number is not None else (sess.get("current_day") or acad_state.get("today_day") or 1)))

    arc_title = _localized_text(plot.get("title"), lang)
    scar_cfg = dict(plot.get("scar") or {})
    scar_type = str(scar_cfg.get("scar_type") or "").strip()
    scar_title = _localized_text(scar_cfg.get("title"), lang)
    scar_desc = _localized_text(scar_cfg.get("description"), lang)
    target_node_id = str(plot.get("target_node_id") or "").strip()
    venue_name = str(plot.get("location_name") or "").strip()
    scar_mods = dict(scar_cfg.get("modifiers") or {})
    scar_mods.setdefault("scar_key", scar_type)
    scar_mods.setdefault("scar_type", scar_type)
    scar_mods.setdefault("is_campus_scar", True)
    scar_mods.setdefault("scar_scope", "campus")

    # Expire any active Story Quest belonging to this term on seasonal High School spines.
    active_sq = None
    try:
        active_sq = db.get_active_story_quest(sid, resolve_schedule=False)
    except sqlite3.OperationalError:
        active_sq = None
    if isinstance(active_sq, Mapping) and active_sq.get("quest_id"):
        sq_id = str(active_sq["quest_id"])
        dos = None
        try:
            dos = db.get_quest_dossier(sid, sq_id)
        except sqlite3.OperationalError:
            dos = None
        sq_ch = int(
            (dos or {}).get("chapter")
            or ((dos or {}).get("climax_spec") or {}).get("chapter")
            or db.get_session_chapter(sid)
            or 0
        )
        term_start = (safe_term - 1) * 3 + 1
        term_end = safe_term * 3
        active_arc_qid = str(active_arc_meta.get("quest_id") or "") if isinstance(active_arc_meta, Mapping) else ""
        if (term_start <= sq_ch <= term_end) or (active_arc_qid and active_arc_qid == sq_id):
            if term_start <= sq_ch <= term_end:
                expired_chapter = ((sq_ch - 1) % 3) + 1
            db.update_quest_status(sid, sq_id, "Expired")
            if dos is not None:
                db.append_dossier_state_event(sid, sq_id, t_num, "quest_status", "Active", "Expired")

    # Expire any active chapter world events for this arc (no unearned rewards).
    try:
        active_events = db.get_world_events(sid, include_hidden=True, statuses=("active",)) or []
    except sqlite3.OperationalError:
        active_events = []
    for ev in active_events:
        if not isinstance(ev, Mapping):
            continue
        if not _is_matching_arc_event(ev, arc_id, safe_term):
            continue
        ev_meta = _parse_json_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
        raw_ev_ch = ev_meta.get("chapter")
        if raw_ev_ch is not None and str(raw_ev_ch).isdigit():
            expired_chapter = max(1, min(3, int(raw_ev_ch)))
        ev_key = str(ev.get("event_key") or "").strip()
        if ev_key:
            db.resolve_world_event(
                sid,
                ev_key,
                "expired",
                current_day=eff_day,
                current_minute=480,
                turn_number=t_num,
                aftermath_hours=0,
            )

    # Plot #7: deterministically pick and suspend a protected-filtered homeroom classmate.
    suspended_info: Optional[Dict[str, Any]] = None
    if arc_id == _PLOT_FRAMED_CLASSMATE:
        disc_party, disc_rom = _discover_protected_contacts(sid)
        eff_party = disc_party | _normalize_id_set(party_contact_ids)
        eff_rom = disc_rom | _normalize_id_set(romantic_contact_ids)
        chosen = select_framed_classmate(
            sid,
            party_contact_ids=eff_party,
            romantic_contact_ids=eff_rom,
        )
        if chosen is not None:
            chosen_key = str(chosen.get("actor_key") or "")
            ranks_now = db.list_academic_ranks(sid) or []
            updated_rows: List[Dict[str, Any]] = []
            for r in ranks_now:
                nr = dict(r)
                if str(nr.get("actor_key") or "") == chosen_key:
                    nr["status"] = "suspended"
                    nr["updated_turn"] = t_num
                updated_rows.append(nr)
            db.replace_academic_ranks(sid, updated_rows, conn=conn)
            school_yr_ev = int(acad_state.get("school_year_number") or 1)
            db.append_academic_event(
                sid,
                chosen_key,
                safe_term,
                eff_day,
                0,
                "classmate_suspended",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "arc_id": arc_id,
                    "suspended_actor_key": chosen_key,
                    "school_year_number": school_yr_ev,
                    "ranks_snapshot": updated_rows,
                },
                turn_number=t_num,
                conn=conn,
            )
            suspended_info = {
                "actor_key": chosen_key,
                "display_name": str(chosen.get("display_name") or chosen_key),
            }

    scar_spec: Dict[str, Any] = {
        "scar_type": scar_type,
        "scar_tier": "peak",
        "template_key": scar_type,
        "event_subtype": "crisis",
        "title": scar_title,
        "description": scar_desc,
        "modifiers": scar_mods,
    }
    school_year_scar = int(acad_state.get("school_year_number") or 1)
    scar_ev = spawn_quest_world_scar(
        sid,
        source_quest_id=f"y{school_year_scar}_{arc_id[:20]}",
        scar_spec=scar_spec,
        location_name=venue_name,
        location_node_id=target_node_id,
        turn_number=t_num,
        spawn_remediation_bounty=False,
        scar_tier="peak",
    )
    scar_event_key = str((scar_ev or {}).get("event_key") or "")

    # Emit localized PeerPulse fallout.
    pp_cfg = dict(scar_cfg.get("peerpulse") or {})
    pp_content = _localized_text(pp_cfg.get("content"), lang)
    if suspended_info is not None and lang == "en":
        pp_content = f"Everyone went quiet when {suspended_info['display_name']}'s suspension notice posted today—that empty desk in homeroom will linger."
    peerpulse_posted = _emit_scar_peerpulse_post(
        sid,
        scar_type=scar_type,
        author_name=_localized_text(pp_cfg.get("author_name"), lang),
        author_handle=str(pp_cfg.get("author_handle") or "@campus_watch"),
        content=pp_content,
    )

    outcome_entry: Dict[str, Any] = dict(existing) if isinstance(existing, Mapping) else {}
    outcome_entry.update(
        {
            "arc_id": arc_id,
            "title": arc_title,
            "term": safe_term,
            "status": "ignored_scar",
            "scar_type": scar_type,
            "scar_key": scar_type,
            "event_key": scar_event_key,
            "expired_chapter": expired_chapter,
            "turn_number": t_num,
        }
    )
    if suspended_info is not None:
        outcome_entry["suspended_actor_key"] = suspended_info["actor_key"]
        outcome_entry["suspended_name"] = suspended_info["display_name"]

    outcomes[term_key] = outcome_entry
    if isinstance(outcomes.get("active_arc"), Mapping):
        act = outcomes["active_arc"]
        if str(act.get("arc_id") or "") == arc_id or int(act.get("term") or 0) == safe_term:
            outcomes.pop("active_arc", None)

    db.upsert_academic_state(
        sid,
        arc_outcomes=outcomes,
        updated_turn=t_num,
    )

    next_act = (
        activate_next_semester_arc_chapter(sid, safe_term, turn_number=t_num)
        if (activate_next_term and safe_term < 4)
        else None
    )

    return {
        "ok": True,
        "skipped": False,
        "session_id": sid,
        "term": safe_term,
        "arc_id": arc_id,
        "arc_title": arc_title,
        "status": "ignored_scar",
        "scar_type": scar_type,
        "scar_key": scar_type,
        "event_key": scar_event_key,
        "expired_chapter": expired_chapter,
        "suspended_classmate": suspended_info,
        "peerpulse_posted": peerpulse_posted,
        "outcome": outcome_entry,
        "next_chapter_activation": next_act,
    }


def _is_agency_or_anomalous_semester_storylet(storylet: Mapping[str, Any]) -> bool:
    """Return True only when a semester arc storylet explicitly represents agency/anomalous opposition."""
    from mechanics.narrative.quests.heat_engine import (
        _AGENCY_OR_OPPOSITION_RE,
        _has_agency_or_opposition_marker,
    )

    if _has_agency_or_opposition_marker(None, None, storylet, {}):
        return True
    raw_tags = storylet.get("tags")
    if isinstance(raw_tags, (list, tuple, set)):
        return any(
            _AGENCY_OR_OPPOSITION_RE.search(str(tag or "").strip().lower())
            for tag in raw_tags
            if str(tag or "").strip()
        )
    return False


def activate_next_semester_arc_chapter(
    session_id: int,
    completed_term: int,
    *,
    turn_number: int = 0,
) -> Optional[Dict[str, Any]]:
    """
    Activate Term `T + 1` Chapter 1 (`chapter = T * 3 + 1`) on seasonal High School spines
    strictly on Term `T` Exam rollover (`T < 4`), idempotently clearing any idle-boundary flags.
    """
    sid = int(session_id or 0)
    safe_term = int(completed_term or 0)
    t_num = int(turn_number or 0)
    if sid <= 0 or safe_term < 0 or safe_term >= 4:
        return None

    with db.UnitOfWork() as conn:
        try:
            spine = db.get_campaign_spine(sid)
        except sqlite3.OperationalError:
            return None
        if not isinstance(spine, Mapping):
            return None
        hb = spine.get("hidden_bible")
        if not isinstance(hb, Mapping) or str(hb.get("spine_mode") or "") != "seasonal_high_school":
            return None

        next_term = safe_term + 1
        next_ch = safe_term * 3 + 1
        acad_state = db.get_academic_state(sid, conn=conn)
        if acad_state is None:
            return None
        outcomes = _parse_json_dict(acad_state.get("arc_outcomes_json"))
        next_outcome = outcomes.get(str(next_term))
        if isinstance(next_outcome, Mapping):
            if str(next_outcome.get("status") or "").strip().lower() in ("completed", "resolved", "ignored_scar", "expired"):
                return None

        cur_ch = int(db.get_session_chapter(sid) or 1)
        active_sq = db.get_active_story_quest(sid, resolve_schedule=False)
        if cur_ch > next_ch:
            return None
        if cur_ch == next_ch and active_sq is not None:
            return None

        from mechanics.narrative.quests.campaign_spine import select_chapter_storylet
        from mechanics.narrative.quests.heat_engine import (
            build_initial_heat_state,
            is_heat_eligible,
        )
        from mechanics.narrative.quests.situation_compiler import compile_truth_graph_v2
        from mechanics.narrative.scene.dossier_compiler import compile_quest_dossier

        sess = db.get_session(sid) or {"id": sid}
        scen_key = str(sess.get("scenario") or spine.get("scenario") or "high_school_drama")
        lang = _normalize_locale(sess.get("narration_language") or sess.get("language") or "en")
        school_year = int(acad_state.get("school_year_number") or 1)

        storylet = select_chapter_storylet(sid, next_ch, spine=dict(spine), lang=lang)
        next_sq_id = f"SQ-Y{school_year}-T{next_term}C1"
        next_title = str(storylet.get("title") or f"Term {next_term} Ch. 1")
        next_engine = str(storylet.get("engine") or "MYSTERY_CASE")
        next_obj = str(storylet.get("objective") or storylet.get("pacing_directive") or "A new semester mystery unfolds.")
        cand_venue = str(storylet.get("preferred_location") or "Main Academy Campus").strip()

        next_quest = db.upsert_quest(
            session_id=sid,
            quest_id=next_sq_id,
            quest_type="Story Quest",
            title=next_title,
            objective=next_obj,
            progress="0/1 Main Objective",
            current_clues="",
            status="Active",
            reward_xp=250 + (next_ch * 30),
            reward_gold=60 + (next_ch * 10),
            is_story_quest=1,
            clues_required=1,
            sub_objectives=[],
            deadline_day=None,
            deadline_minute=None,
            engine=next_engine,
            dossier_stage="compiled",
        )
        compiled_dos = compile_quest_dossier(
            session_id=sid,
            quest_id=next_sq_id,
            tag_or_archetype=next_engine,
            title=next_title,
            objective=next_obj,
            family_tier="story",
            chapter=next_ch,
            turn_number=t_num,
            target_npc="",
            preferred_location=cand_venue,
            reward_gold=60 + (next_ch * 10),
            scen_key=scen_key,
            lang=lang,
        )

        # Attach Truth Graph v2 hybrid climax_spec with strict Heat scoping:
        # non-anomalous high_school_drama and non-agency campus arcs MUST keep heat.enabled=False.
        is_agency_arc = _is_agency_or_anomalous_semester_storylet(storylet)
        arc_id_val = str(storylet.get("arc_id") or "").strip()
        arc_faction_id = str(storylet.get("faction_id") or "").strip()
        arc_faction_scope = str(storylet.get("faction_scope") or "").strip()
        arc_opp_faction = str(storylet.get("opposition_faction") or "").strip()
        arc_track = str(
            storylet.get("track") or ("agency_incursion" if is_agency_arc else "campus_slice_of_life")
        ).strip()
        sess_for_heat = {**sess, "current_chapter": next_ch}
        base_climax = dict((compiled_dos or {}).get("climax_spec") or {})
        base_nid = str(base_climax.get("node_id") or "").strip()
        storylet_nid = str(storylet.get("target_node_id") or "").strip()
        try:
            base_schema_ver = int(base_climax.get("schema_version") or 1)
        except (TypeError, ValueError):
            base_schema_ver = 1
        has_base_v2 = base_schema_ver >= 2 and isinstance(base_climax.get("situation_graph"), dict)
        if has_base_v2 and (not storylet_nid or storylet_nid == base_nid):
            v2_env = dict(base_climax)
            v2_sg = copy.deepcopy(dict(base_climax["situation_graph"]))
        else:
            from mechanics.world.presence.presence_graph import slugify_key as _slugify_arc_npc

            climax_node_id = storylet_nid or base_nid
            wn_rows = db.get_session_world_nodes(sid) or []
            wn_by_id = {
                str(n.get("node_id") or "").strip(): n
                for n in wn_rows
                if isinstance(n, dict) and n.get("node_id")
            }
            climax_loc = str(
                (wn_by_id.get(climax_node_id) or {}).get("name")
                or base_climax.get("location")
                or cand_venue
            ).strip()
            base_culprit_name = str(base_climax.get("true_culprit") or base_climax.get("target_npc") or "").strip()
            base_clx_sg = (
                (base_climax.get("situation_graph") or {}).get("climax")
                if isinstance(base_climax.get("situation_graph"), dict)
                else {}
            )
            base_culprit_id = str(
                (base_clx_sg or {}).get("culprit_npc_id")
                or (_slugify_arc_npc(base_culprit_name) if base_culprit_name else "")
            ).strip()
            v2_env = compile_truth_graph_v2(
                sid,
                quest_id=next_sq_id,
                engine=next_engine,
                family_tier="story",
                title=next_title,
                objective=next_obj,
                climax_node_id=climax_node_id,
                climax_location=climax_loc,
                culprit_npc_id=base_culprit_id,
                culprit_name=base_culprit_name,
                scen_key=scen_key,
                lang=lang,
                session=sess_for_heat,
                twist_spec={"faction_id": arc_faction_id} if arc_faction_id else None,
            )
            v2_sg = dict(v2_env.get("situation_graph") or {})
        v2_sg["track"] = arc_track
        if arc_faction_id:
            v2_sg["faction_id"] = arc_faction_id
        if arc_faction_scope:
            v2_sg["faction_scope"] = arc_faction_scope
        if arc_opp_faction:
            v2_sg["opposition_faction"] = arc_opp_faction
        if is_agency_arc:
            v2_sg["is_agency_quest"] = True
            if storylet.get("is_adversarial"):
                v2_sg["is_adversarial"] = True
            v2_sg.pop("is_cozy", None)
        else:
            v2_sg["is_cozy"] = True

        climax_spec: Dict[str, Any] = dict(base_climax)
        for key, val in v2_env.items():
            if key == "situation_graph":
                continue
            if key in (
                "schema_version",
                "has_structured_model",
                "node_id",
                "zone_id",
                "realm_id",
                "faction_id",
                "gate_type",
                "gate_mode",
                "is_unlocked",
            ):
                climax_spec[key] = val
            elif key in ("location", "target_location", "true_culprit", "target_npc") and val:
                climax_spec[key] = val
            else:
                climax_spec.setdefault(key, val)
        climax_spec["main_stages"] = []
        climax_spec["schema_version"] = 2
        climax_spec["has_structured_model"] = True
        climax_spec["chapter"] = next_ch
        climax_spec["arc_id"] = arc_id_val
        climax_spec["term"] = next_term
        climax_spec["track"] = arc_track
        if arc_faction_id:
            climax_spec["faction_id"] = arc_faction_id
        if arc_faction_scope:
            climax_spec["faction_scope"] = arc_faction_scope
        if arc_opp_faction:
            climax_spec["opposition_faction"] = arc_opp_faction
        if is_agency_arc:
            climax_spec["is_agency_quest"] = True
            if storylet.get("is_adversarial"):
                climax_spec["is_adversarial"] = True
            climax_spec.pop("is_cozy", None)
        else:
            climax_spec["is_cozy"] = True

        quest_probe = {
            "quest_id": next_sq_id,
            "quest_type": "Story Quest",
            "is_story_quest": 1,
        }
        dossier_probe = {
            "quest_id": next_sq_id,
            "engine": next_engine,
            "family_tier": "story",
            "track": arc_track,
            "faction_id": arc_faction_id,
            "faction_scope": arc_faction_scope,
            "is_agency_quest": is_agency_arc,
            "is_cozy": not is_agency_arc,
            "climax_spec": {**climax_spec, "situation_graph": v2_sg},
        }
        heat_enabled = is_heat_eligible(sess_for_heat, quest_probe, dossier_probe)
        v2_sg["heat"] = build_initial_heat_state(
            enabled=heat_enabled,
            time_pressure_enabled=bool(heat_enabled),
        )
        climax_spec["situation_graph"] = v2_sg

        saved_dos = db.upsert_quest_dossier(
            sid,
            next_sq_id,
            engine=next_engine,
            family_tier="story",
            status_stage="compiled",
            compiled_at_turn=t_num,
            climax_spec=climax_spec,
            turn_number=t_num,
            is_baseline_enrichment=True,
            conn=conn,
        )
        if saved_dos:
            db.sync_quest_projection_from_dossier(sid, next_sq_id, dossier=saved_dos, conn=conn)

        db.set_session_chapter(sid, next_ch)
        db.update_session(
            sid,
            extra={
                "semester_arc_idle": False,
                "semester_arc_idle_term": None,
                "semester_arc_idle_message": "",
            },
        )
        outcomes["active_arc"] = {
            "arc_id": arc_id_val,
            "term": next_term,
            "chapter": 1,
            "global_chapter": next_ch,
            "quest_id": next_sq_id,
            "status": "active",
        }
        db.upsert_academic_state(
            sid,
            arc_outcomes=outcomes,
            updated_turn=t_num,
            conn=conn,
        )
        return {
            "activated": True,
            "term": next_term,
            "chapter": next_ch,
            "quest_id": next_sq_id,
            "arc_id": arc_id_val,
            "title": next_title,
            "quest": next_quest,
        }


def _restore_session_and_node_scar_overrides(session_id: int) -> None:
    sess = db.get_session(session_id)
    if isinstance(sess, Mapping):
        raw_extra = sess.get("extra") if sess.get("extra") is not None else sess.get("extra_json")
        extra = _parse_json_dict(raw_extra)
        updates: Dict[str, Any] = {}
        curfew_val = sess.get("campus_curfew_minute")
        if curfew_val is None:
            curfew_val = extra.get("campus_curfew_minute")
        if curfew_val is not None:
            try:
                if int(curfew_val) != _DEFAULT_CURFEW_MINUTE:
                    updates["campus_curfew_minute"] = _DEFAULT_CURFEW_MINUTE
            except (TypeError, ValueError):
                updates["campus_curfew_minute"] = _DEFAULT_CURFEW_MINUTE
        for key in _SCAR_SESSION_EXTRA_KEYS_TO_CLEAR:
            if (key in sess and sess[key] is not None) or (key in extra and extra[key] is not None):
                updates[key] = None
        if updates:
            db.update_session(session_id, extra=updates)

    try:
        nodes = db.get_session_world_nodes(session_id) or []
    except sqlite3.OperationalError:
        nodes = []
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        state = _parse_json_dict(node.get("state") if node.get("state") is not None else node.get("state_json"))
        condemned_by = str(state.get("condemned_by_scar") or state.get("locked_by_scar") or "").strip().lower()
        if condemned_by.startswith("hs_scar_"):
            nid = str(node.get("node_id") or "").strip()
            if nid:
                state["is_locked"] = False
                state.pop("condemned_by_scar", None)
                state.pop("locked_by_scar", None)
                db.update_world_node_state_json(session_id, nid, state)


def clear_year_campus_scars(
    session_id: int,
    *,
    turn_number: int = 0,
    day_number: Optional[int] = None,
) -> int:
    """
    Summer Vacation cleanup called by `start_ng_plus_school_year()`:
    - Expires active `hs_scar_*` / campus `world_events` with status `'expired'` (zero unearned rewards).
    - Reinstates any Plot #7 `status = 'suspended'` classmates back to `'active'`.
    - Restores `20:00` (`1200`) curfew and clears condemned-wing / `hs_scar_*` overrides.
    """
    sid = int(session_id or 0)
    if sid <= 0:
        return 0

    with db.UnitOfWork():
        sess = db.get_session(sid) or {}
        eff_day = max(1, int(day_number if day_number is not None else (sess.get("current_day") or 1)))
        t_num = int(turn_number or 0)

        cleared_count = 0
        try:
            active_events = db.get_world_events(sid, include_hidden=True, statuses=("active",)) or []
        except sqlite3.OperationalError:
            active_events = []

        for ev in active_events:
            if not isinstance(ev, Mapping):
                continue
            if not _is_hs_campus_scar_event(ev):
                continue
            ev_key = str(ev.get("event_key") or "").strip()
            if not ev_key:
                continue
            ok = db.resolve_world_event(
                sid,
                ev_key,
                "expired",
                current_day=eff_day,
                current_minute=480,
                turn_number=t_num,
                aftermath_hours=0,
            )
            if ok:
                cleared_count += 1

        # Reinstate Plot #7 suspended classmates
        try:
            ranks = db.list_academic_ranks(sid) or []
        except sqlite3.OperationalError:
            ranks = []
        if ranks and any(str(r.get("status") or "").strip().lower() == "suspended" for r in ranks):
            reinstated: List[Dict[str, Any]] = []
            for r in ranks:
                nr = dict(r)
                if str(nr.get("status") or "").strip().lower() == "suspended":
                    nr["status"] = "active"
                    if t_num > 0:
                        nr["updated_turn"] = t_num
                reinstated.append(nr)
            db.replace_academic_ranks(sid, reinstated)

        _restore_session_and_node_scar_overrides(sid)
        return cleared_count


# Register rollover hook with exams.py on import.
register_term_arc_rollover_hook(expire_and_scar_term_arc)

__all__ = [
    "activate_next_semester_arc_chapter",
    "clear_year_campus_scars",
    "draw_semester_arcs",
    "expire_and_scar_term_arc",
    "select_framed_classmate",
]
