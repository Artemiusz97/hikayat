"""
mechanics/system/commitments_engine.py — Unified Commitments & Rendezvous Engine
================================================================================
Central service coordinator for all player and NPC commitments across both
modern (phone) and fantasy/historical scenarios.

Taxonomy (Minimal Binary Split):
  - 'rendezvous': Physical meetups at a specific location and time window.
  - 'promise': All non-spatial obligations (tasks, debts, pacts, secrets, oaths).

Lifecycle Statuses:
  - 'pending': Scheduled or agreed, waiting for start window or deadline.
  - 'approaching': 15 minutes before start window (triggers NPC schedule transit override).
  - 'arrived': Player or counterparty has arrived at the rendezvous location.
  - 'in_progress': In active dialogue or interaction at the location.
  - 'fulfilled': Successfully completed, debt repaid, or task resolved.
  - 'flaked': Missed deadline or appointment time elapsed (affinity loss & hurt memory).
  - 'abandoned': Player walked out mid-rendezvous without saying goodbye.
  - 'broken': Broken pledge, oath, or exposed secret.
  - 'cancelled': Gracefully cancelled in advance by player or NPC without penalty.
  - 'voided': NPC became incapacitated, arrested, or departed town.
"""
from __future__ import annotations
from contextlib import contextmanager, nullcontext
import json
import logging
import sqlite3
import time
import uuid
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

import db
from db.core import get_conn
from localization import get_living_world_message

log = logging.getLogger("hikayat.commitments_engine")

VALID_COMMITMENT_TYPES = frozenset({"rendezvous", "promise"})
ACTIVE_STATUSES = frozenset({"pending", "approaching", "arrived", "in_progress", "active"})


@contextmanager
def _use_conn(conn_override: Optional[sqlite3.Connection] = None):
    if conn_override is not None:
        yield conn_override
    else:
        with get_conn() as conn:
            yield conn


def _canon_key(val: str) -> str:
    raw = str(val or "").strip()
    if not raw:
        return ""
    try:
        from mechanics.social.relationships.relationship_graph import canonical_person_key, is_player_person_key
        if is_player_person_key(raw):
            return "player"
        return canonical_person_key(raw)
    except Exception:
        return raw.lower().replace(" ", "_")


def _resolve_contact_row(
    session_id: int,
    entity_key: str,
    *,
    preloaded_contacts: Optional[List[Dict[str, Any]]] = None,
    preloaded_contacts_loaded: bool = False,
) -> Optional[Dict[str, Any]]:
    """Resolves a contact row across slug/hyphen/space/case variations."""
    raw = str(entity_key or "").strip()
    if not session_id or not raw or raw == "group":
        return None
    if preloaded_contacts_loaded:
        clean_id = raw.lower().replace(" ", "_")
        clean_name = raw.lower()
        target_ck = _canon_key(raw)
        rows_desc = sorted(
            (r for r in (preloaded_contacts or []) if isinstance(r, dict)),
            key=lambda r: int(r.get("id") or 0),
            reverse=True,
        )
        for row in rows_desc:
            nid_l = str(row.get("npc_id") or "").strip().lower()
            nm_l = str(row.get("name") or "").strip().lower()
            if nid_l == clean_id or nm_l == clean_name:
                return row
        for row in rows_desc:
            nid_l = str(row.get("npc_id") or "").strip().lower()
            nm_l = str(row.get("name") or "").strip().lower()
            if (
                nid_l.startswith(f"{clean_id}_")
                or nm_l.startswith(f"{clean_name} ")
                or (nm_l and clean_name.startswith(nm_l))
                or _canon_key(nid_l) == target_ck
                or _canon_key(nm_l) == target_ck
            ):
                return row
        return None
    if hasattr(db, "get_contact"):
        try:
            direct = db.get_contact(session_id, raw)
            if direct:
                return direct
        except Exception:
            pass
    if hasattr(db, "get_contacts"):
        try:
            target_ck = _canon_key(raw)
            for row in (db.get_contacts(session_id) or []):
                if (
                    str(row.get("npc_id") or "").strip().lower() == raw.lower()
                    or str(row.get("name") or "").strip().lower() == raw.lower()
                    or _canon_key(row.get("npc_id") or "") == target_ck
                    or _canon_key(row.get("name") or "") == target_ck
                ):
                    return row
        except Exception:
            pass
    return None


def _adjust_contact_affinity_delta(
    session_id: int,
    entity_key: str,
    delta: int,
    *,
    preloaded_contact: Optional[Dict[str, Any]] = None,
    preloaded_contacts: Optional[List[Dict[str, Any]]] = None,
    preloaded_contacts_loaded: bool = False,
) -> Optional[Dict[str, Any]]:
    """Applies a signed affinity delta to the matched contact via db.update_contact_score."""
    row = preloaded_contact if preloaded_contact is not None else _resolve_contact_row(
        session_id,
        entity_key,
        preloaded_contacts=preloaded_contacts,
        preloaded_contacts_loaded=preloaded_contacts_loaded,
    )
    if not row:
        return None
    new_score = max(-100, min(100, int(row.get("relationship_score") or 0) + int(delta)))
    if hasattr(db, "update_contact_score"):
        db.update_contact_score(session_id, row["npc_id"], new_score)
    row["relationship_score"] = new_score
    return row


def _compute_abs_window(c: Dict[str, Any]) -> Tuple[int, int]:
    """Computes monotonic absolute [start_min, end_min] across day boundaries (including midnight wrap-around)."""
    s_day = max(1, int(c.get("scheduled_day") or 1))
    s_min = max(0, int(c.get("start_minute") if c.get("start_minute") is not None else 0))
    raw_end = int(c.get("end_minute") if c.get("end_minute") is not None else 1439)
    if raw_end >= 1440:
        extra_days, e_min = divmod(raw_end, 1440)
        e_day = s_day + extra_days
    else:
        e_min = max(0, raw_end)
        if c.get("end_day") is not None:
            e_day = max(s_day, int(c["end_day"]))
        elif e_min < s_min:
            e_day = s_day + 1
        else:
            e_day = s_day
    abs_start = (s_day - 1) * 1440 + s_min
    abs_end = (e_day - 1) * 1440 + e_min
    return abs_start, abs_end


def _normalize_participants(
    organizer: str,
    participants: Optional[Union[List[Union[Dict[str, Any], str]], str]],
    primary_target: str = ""
) -> Tuple[str, List[Dict[str, Any]]]:
    """Normalizes participant lists into structured dicts with canonical person_key/npc_id, name, and status."""
    org_canon = _canon_key(organizer) or "player"
    norm: List[Dict[str, Any]] = [
        {"person_key": org_canon, "role": "organizer", "status": "active"}
    ]
    primary = _canon_key(primary_target) if primary_target else ""
    
    raw_list: List[Any] = []
    if isinstance(participants, list):
        raw_list = participants
    elif isinstance(participants, str) and participants.strip():
        raw_list = [participants.strip()]
    elif primary:
        raw_list = [primary]

    for p in raw_list:
        if isinstance(p, dict):
            raw_k = str(p.get("person_key") or p.get("npc_id") or p.get("name") or "").strip()
            p_key = _canon_key(raw_k)
            p_name = str(p.get("name") or p.get("npc_name") or raw_k or p_key).strip()
            if "_" in p_name and p_name == p_name.lower():
                p_name = p_name.replace("_", " ").title()
            p_role = str(p.get("role") or "participant").strip()
            p_stat = str(p.get("status") or "pending").strip()
            if p_key and p_key != org_canon:
                norm.append({
                    "person_key": p_key,
                    "npc_id": p_key,
                    "name": p_name or p_key,
                    "role": p_role,
                    "status": p_stat
                })
                if not primary:
                    primary = p_key
        elif isinstance(p, str) and p.strip():
            clean = p.strip()
            clean_key = _canon_key(clean)
            if clean_key and clean_key != org_canon:
                display_name = clean.replace("_", " ").title() if "_" in clean else clean
                norm.append({
                    "person_key": clean_key,
                    "npc_id": clean_key,
                    "name": display_name,
                    "role": "participant",
                    "status": "pending"
                })
                if not primary:
                    primary = clean_key

    return primary or (norm[1]["person_key"] if len(norm) > 1 else "target"), norm


# ---------------------------------------------------------------------------
# Creation & Ingestion
# ---------------------------------------------------------------------------

_NPC_PROPOSED_ORIGINS = frozenset({
    "npc_invite", "npc_proposal", "npc_message", "npc_sms", "phone_npc",
})


def avoid_school_class_hours(minute: int, is_school_day: bool) -> int:
    """Steer weekday school-block minutes (`480..599`, `780..899`) to free midday (`600`) or after-school (`900`)."""
    m = int(minute)
    if not is_school_day:
        return m
    if 480 <= m < 600:
        return 600
    if 780 <= m < 900:
        return 900
    return m


def _is_session_school_day(
    session_id: int,
    day_number: int,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Return True when `session_id` has active student academics and `day_number` is a school/exam weekday."""
    if not session_id:
        return False
    try:
        acad_state = db.get_academic_state(int(session_id), conn=conn) if hasattr(db, "get_academic_state") else None
        if not acad_state or int(acad_state.get("is_active", 0) or 0) == 0:
            return False
        if int(acad_state.get("permanent_school_break") or 0) == 1:
            return False
        sess = db.get_session_meta(int(session_id)) or {}
        scen_key = str(sess.get("scenario") or "")
        extra_raw = sess.get("extra") if sess.get("extra") is not None else sess.get("extra_json")
        extra_dict = json.loads(extra_raw) if isinstance(extra_raw, str) and extra_raw.strip().startswith("{") else (extra_raw if isinstance(extra_raw, dict) else {})
        origin_mode = str(sess.get("origin_mode") or extra_dict.get("origin_mode") or "")
        from content import scenario_data as _scen_cm
        if not _scen_cm.is_student_academic_session(scen_key, origin_mode):
            return False
        cal_raw = sess.get("calendar_state") if sess.get("calendar_state") is not None else sess.get("calendar_state_json")
        cal_state = json.loads(cal_raw) if isinstance(cal_raw, str) and cal_raw.strip().startswith("{") else (dict(cal_raw) if isinstance(cal_raw, dict) else {})
        if not isinstance(cal_state.get("anchor"), dict):
            cal_state["anchor"] = {"anchor_day": 1, "year": 1, "season_index": 2, "day_of_season": 1}
        season_len = int(sess.get("season_length") or cal_state.get("season_length") or 21)
        from mechanics.world.calendar.calendar_engine import resolve_calendar_date as _res_cal_cm
        from mechanics.academics.calendar_terms import (
            is_regular_school_day as _is_reg_cm,
            is_term_exam_day as _is_exam_cm,
        )
        cal_d = _res_cal_cm(max(1, int(day_number or 1)), season_length=season_len, calendar_state=cal_state)
        yr = int(cal_d["year"])
        sn = str(cal_d["season"])
        dos = int(cal_d["day_of_season"])
        slen = int(cal_d["season_length"])
        return bool(
            _is_reg_cm(yr, sn, dos, slen, scenario_key=scen_key)
            or _is_exam_cm(yr, sn, dos, slen, scenario_key=scen_key)
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except (sqlite3.OperationalError, TypeError, ValueError, json.JSONDecodeError):
        return False


def create_rendezvous(
    session_id: int,
    organizer: str = "player",
    participants: Optional[Union[List[Union[Dict[str, Any], str]], str]] = None,
    location: str = "",
    day: int = 1,
    start_minute: int = 0,
    end_minute: int = 1439,
    *,
    end_day: Optional[int] = None,
    title: str = "",
    description: str = "",
    purpose: str = "",
    origin: str = "in_person",
    source_channel: str = "",
    node_id: Optional[str] = None,
    is_confidential: bool = False,
    metadata: Optional[Dict[str, Any]] = None,
    current_turn: int = 0,
    conn: Optional[sqlite3.Connection] = None,
    sync_legacy: bool = False
) -> Dict[str, Any]:
    """Creates a new physical rendezvous commitment in commitments_ledger."""
    if not location or not session_id:
        return {}

    org_canon = _canon_key(organizer) or "player"
    target_entity, norm_participants = _normalize_participants(org_canon, participants)
    if not node_id and hasattr(db, "resolve_node_id_from_location"):
        try:
            node_id = db.resolve_node_id_from_location(session_id, location)
        except Exception:
            node_id = ""

    s_day = max(1, int(day or 1))
    s_min = max(0, int(start_minute or 0))
    raw_end_min = int(end_minute if end_minute is not None else 1439)
    if raw_end_min >= 1440:
        extra_days, e_min = divmod(raw_end_min, 1440)
        resolved_end_day = s_day + extra_days
    else:
        e_min = max(0, raw_end_min)
        if end_day is not None:
            resolved_end_day = max(s_day, int(end_day))
        elif e_min < s_min:
            resolved_end_day = s_day + 1
        else:
            resolved_end_day = s_day

    eff_origin = (source_channel or origin or "in_person").strip()
    now = time.time()
    c_key = f"rendezvous_{session_id}_{target_entity}_{int(now)}_{uuid.uuid4().hex[:6]}"
    
    first_npc_name = target_entity
    # Try resolving contact display names from database
    if session_id and hasattr(db, "get_contacts"):
        try:
            contacts = db.get_contacts(session_id) or []
            for c in contacts:
                c_id = _canon_key(c.get("npc_id") or c.get("name") or "")
                c_nm = str(c.get("name") or "").strip()
                if not c_nm:
                    continue
                for p in norm_participants:
                    if p.get("person_key") == c_id:
                        p["name"] = c_nm
        except Exception:
            pass

    for p in norm_participants:
        if p.get("role") != "organizer":
            first_npc_name = p.get("name") or p.get("person_key")
            break

    if not title:
        disp_title = first_npc_name.title() if isinstance(first_npc_name, str) and first_npc_name == first_npc_name.lower() else (first_npc_name or "Group")
        title = f"Meetup with {disp_title}"
    if not description:
        description = f"Meet at {location}"

    meta = dict(metadata or {})
    meta.setdefault("reminder_sent", False)
    if purpose:
        meta["purpose"] = purpose

    _is_npc_prop = (
        org_canon != "player"
        or bool(meta.get("npc_proposed"))
        or eff_origin.lower() in _NPC_PROPOSED_ORIGINS
    )
    if _is_npc_prop and _is_session_school_day(session_id, s_day, conn=conn):
        _is_default_end = end_day is None and raw_end_min == 1439
        _end_abs = (resolved_end_day - s_day) * 1440 + e_min
        if _is_default_end:
            _steered_s_min = avoid_school_class_hours(s_min, is_school_day=True)
        elif s_min < 600 and _end_abs > 480:
            _steered_s_min = 600
        elif s_min < 900 and _end_abs > 780:
            _steered_s_min = 900
        else:
            _steered_s_min = s_min
        if _steered_s_min != s_min:
            if _is_default_end:
                s_min = _steered_s_min
                e_min = 1439
                resolved_end_day = s_day
            else:
                _dur_min = max(0, _end_abs - s_min)
                s_min = _steered_s_min
                _extra_d, e_min = divmod(s_min + _dur_min, 1440)
                resolved_end_day = s_day + _extra_d
            meta["steered_around_class"] = True

    is_rom = bool(meta.get("is_romantic") or meta.get("romantic") or purpose == "date" or is_confidential)

    # Kinship guard: parents/guardians & NPC-to-NPC kin remain blocked; player-initiated adult siblings route as secret kin_taboo
    if (is_rom or is_confidential) and target_entity and target_entity != "group":
        try:
            import mechanics.social.relationships.relationship_graph as rg
            org_k = rg.canonical_person_key(org_canon)
            tgt_k = rg.canonical_person_key(target_entity)
            if rg.is_incestuous(session_id, org_k, tgt_k, conn=conn):
                is_player_init = bool(meta.get("player_initiated") or rg.is_player_person_key(org_k))
                other_k = tgt_k if rg.is_player_person_key(org_k) else (org_k if rg.is_player_person_key(tgt_k) else "")
                if is_player_init and other_k and rg.is_player_adult_sibling(session_id, other_k, conn=conn):
                    is_confidential = True
                    meta["scandal_type"] = "kin_taboo"
                else:
                    is_confidential = False
                    is_rom = False
                    meta["is_romantic"] = False
                    meta["incest_guarded"] = True
                    log.info("Romantic rendezvous blocked by kinship guard between %s and %s", org_k, tgt_k)
        except Exception:
            pass

    meta["is_romantic"] = is_rom

    # Invariant 5: Emergent Secret Affair detection via Social Graph
    if is_rom and target_entity and target_entity != "group":
        try:
            import mechanics.social.relationships.relationship_graph as rg
            org_k = rg.canonical_person_key(org_canon)
            tgt_k = rg.canonical_person_key(target_entity)
            partner_org = rg.get_current_partner(session_id, org_k, conn=conn)
            partner_tgt = rg.get_current_partner(session_id, tgt_k, conn=conn)
            if (partner_org and partner_org.get("person_key") != tgt_k) or (partner_tgt and partner_tgt.get("person_key") != org_k):
                meta["is_secret_affair"] = True
                meta.setdefault("exposure_risk", 0.5)
        except Exception:
            pass

    # Invariant 3: Permissive Double-Booking detection
    conflicts = check_double_booking(session_id, day=s_day, start_minute=s_min, end_minute=e_min, end_day=resolved_end_day, conn=conn)
    if conflicts:
        meta["has_conflicts"] = True
        meta["conflicting_ids"] = [c.get("id") for c in conflicts if c.get("id")]

    with _use_conn(conn) as active_conn:
        cur = active_conn.execute(
            """INSERT INTO commitments_ledger (
                session_id, commitment_key, commitment_type, source_entity, target_entity,
                participants_json, target_location, target_node_id, scheduled_day, end_day,
                start_minute, end_minute, deadline_turn, status, origin,
                is_confidential, title, description, metadata_json, turn_created,
                created_at, updated_at
            ) VALUES (?, ?, 'rendezvous', ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id, c_key, org_canon, target_entity, json.dumps(norm_participants),
                location.strip(), (node_id or "").strip(), s_day, resolved_end_day,
                s_min, e_min,
                eff_origin, 1 if is_confidential else 0, title.strip(), description.strip(),
                json.dumps(meta), max(0, int(current_turn or 0)), now, now
            )
        )
        row_id = cur.lastrowid
        created = get_commitment(session_id, row_id, conn=active_conn)
    if created and "id" in created:
        created["commitment_id"] = created["id"]
    return created


def create_promise(
    session_id: int,
    promiser: str = "player",
    promisee: str = "",
    description: str = "",
    *,
    commitment_type: str = "promise",
    subtype: str = "",
    deadline_day: Optional[int] = None,
    deadline_minute: Optional[int] = None,
    deadline_turn: Optional[int] = None,
    scheduled_day: Optional[int] = None,
    start_minute: Optional[int] = None,
    title: str = "",
    metadata: Optional[Dict[str, Any]] = None,
    turn_created: int = 0
) -> Dict[str, Any]:
    """Creates a non-spatial obligation (promise, pact, debt, secret, task)."""
    if not description or not description.strip() or not session_id:
        return {}

    c_type = commitment_type.lower().strip()
    if c_type not in VALID_COMMITMENT_TYPES:
        if not subtype and c_type in ("secret", "debt", "pact", "threat", "task", "oath"):
            subtype = c_type
        c_type = "promise"

    meta = dict(metadata or {})
    if subtype:
        meta["subtype"] = subtype
    has_time_deadline = (deadline_day is not None) or (deadline_minute is not None)
    if has_time_deadline:
        meta["has_deadline"] = True

    now = time.time()
    raw_target = (promisee or "player").strip()
    clean_target = _canon_key(raw_target) or raw_target
    promiser_canon = _canon_key(promiser) or "player"
    c_key = f"promise_{session_id}_{clean_target}_{int(now)}_{uuid.uuid4().hex[:6]}"
    disp_target = raw_target.replace("_", " ").title() if "_" in raw_target else raw_target
    title_val = str(title or meta.get("title") or "").strip() or (f"Promise to {disp_target}" if raw_target else "Pledge")

    participants = [
        {"person_key": promiser_canon, "role": "promiser", "status": "active"},
        {"person_key": clean_target, "name": disp_target or clean_target, "role": "promisee", "status": "pending"}
    ]
    explicit_sched_day = scheduled_day if scheduled_day is not None else meta.get("scheduled_day")
    if explicit_sched_day is not None:
        sched_day_val: Optional[int] = max(1, int(explicit_sched_day))
    else:
        sched_day_val = max(1, int(deadline_day or 1)) if has_time_deadline else None
    end_day_val = max(1, int(deadline_day or sched_day_val or 1)) if (has_time_deadline or sched_day_val is not None) else None
    explicit_start_min = start_minute if start_minute is not None else meta.get("start_minute")
    if explicit_start_min is not None:
        start_min_val = max(0, int(explicit_start_min))
    else:
        start_min_val = max(0, int(deadline_minute or 0)) if deadline_minute is not None else 0
    end_min_val = max(0, int(deadline_minute if deadline_minute is not None else 1439)) if has_time_deadline else 1439

    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO commitments_ledger (
                session_id, commitment_key, commitment_type, source_entity, target_entity,
                participants_json, target_location, target_node_id, scheduled_day, end_day,
                start_minute, end_minute, deadline_turn, status, origin,
                is_confidential, title, description, metadata_json, turn_created,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, '', '', ?, ?, ?, ?, ?, 'active', 'in_person', ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id, c_key, c_type, promiser_canon, clean_target,
                json.dumps(participants), sched_day_val, end_day_val,
                start_min_val,
                end_min_val,
                deadline_turn, 1 if meta.get("is_confidential") or subtype == "secret" else 0,
                title_val, description.strip(), json.dumps(meta), turn_created, now, now
            )
        )
        row_id = cur.lastrowid

    return get_commitment(session_id, row_id)


# ---------------------------------------------------------------------------
# State Lifecycle Transitions
# ---------------------------------------------------------------------------

def advance_rendezvous_to_arrived(
    session_id: int,
    commitment_id_or_key: Union[int, str],
    arriving_entity: str = "player"
) -> bool:
    """Marks a rendezvous as 'arrived' upon player or entity reaching the venue."""
    c = get_commitment(session_id, commitment_id_or_key)
    if not c or c.get("status") in ("fulfilled", "completed", "flaked", "cancelled", "voided"):
        return False

    now = time.time()
    raw_parts = c.get("participants_json") or "[]"
    try:
        parts = json.loads(raw_parts) if isinstance(raw_parts, str) else list(raw_parts)
    except Exception:
        parts = []

    entity_low = arriving_entity.strip().lower()
    for p in parts:
        if p.get("person_key", "").lower() == entity_low or p.get("npc_id", "").lower() == entity_low:
            p["status"] = "arrived"

    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status='arrived', participants_json=?, updated_at=?
               WHERE session_id=? AND (id=? OR commitment_key=?)""",
            (json.dumps(parts), now, session_id, c.get("id"), str(commitment_id_or_key))
        )

    # Invariant 5: Secret Affair Exposure Risk (Flat probability roll generating rumors in Phone Gossip + A2 suspicion counter)
    meta = c.get("metadata") or {}
    if (meta.get("is_secret_affair") or meta.get("affair")) and hasattr(db, "save_gossip_feed"):
        import random
        if random.random() < 0.30 or meta.get("force_rumor"):
            try:
                affair_disp = str(c.get("target_entity", "someone")).replace("_", " ").title()
                db.save_gossip_feed(session_id, [{
                    "author_name": "Anonymous Insider",
                    "author_handle": "@school_whispers",
                    "content": f"Spotted someone having a secretive rendezvous with {affair_disp}... What's going on between them?",
                    "tag": "#SecretAffair",
                    "clue_hook": "affair_rumor",
                    "time_ago": "Just now"
                }])
                # Phase 2.4 (A2): Increment primary partner suspicion counter on witness leaks; 2+ leaks trigger angry DM confrontation
                import mechanics.social.relationships.relationship_graph as rg
                prim = rg.get_current_partner(session_id, "player")
                tgt_k = rg.canonical_person_key(c.get("target_entity", ""))
                if prim and prim.get("person_key") != tgt_k:
                    prim_key = str(prim.get("person_key") or "")
                    prim_npc_id = rg.resolve_npc_id_for_person(session_id, prim_key) or prim_key
                    prim_disp = str(prim.get("display_name") or prim_key.replace("_", " ").title())
                    with get_conn() as conn:
                        tie_row = conn.execute(
                            """SELECT id, metadata_json FROM social_ties
                               WHERE session_id = ? AND status = 'active'
                                 AND ((person_a_key = 'player' AND person_b_key = ?) OR (person_a_key = ? AND person_b_key = 'player'))
                               ORDER BY closeness DESC LIMIT 1""",
                            (session_id, prim_key, prim_key),
                        ).fetchone()
                        if tie_row:
                            try:
                                t_meta = json.loads(tie_row["metadata_json"] or "{}")
                            except Exception:
                                t_meta = {}
                            leaks = int(t_meta.get("affair_leak_count") or 0) + 1
                            t_meta["affair_leak_count"] = leaks
                            should_confront = (leaks >= 2 and not t_meta.get("affair_confronted"))
                            if should_confront:
                                t_meta["affair_confronted"] = True
                            conn.execute(
                                "UPDATE social_ties SET metadata_json = ?, updated_at = ? WHERE id = ?",
                                (json.dumps(t_meta), now, tie_row["id"]),
                            )
                            if should_confront:
                                if hasattr(db, "update_relationship_score"):
                                    db.update_relationship_score(session_id, prim_npc_id, delta_score=-25)
                                rg.adjust_closeness(session_id, "player", prim_key, delta=-25, conn=conn)
                                if hasattr(db, "save_phone_message"):
                                    db.save_phone_message(
                                        session_id=session_id,
                                        contact_npc_id=prim_npc_id,
                                        sender="npc",
                                        message=f"People keep posting #SecretAffair rumors about you sneaking around behind my back... Tell me the truth right now. Are you cheating on me?!",
                                        intent="refusal",
                                    )
                                if hasattr(db, "add_npc_memory"):
                                    db.add_npc_memory(
                                        session_id=session_id,
                                        npc_name=prim_disp,
                                        turn_index=0,
                                        memory_fact="Saw repeated #SecretAffair gossip leaks on the phone feed and confronted player via DM.",
                                        importance=4,
                                        emotional_tone="suspicious",
                                        open_thread="affair_suspicion",
                                    )
            except Exception as _gossip_err:
                log.debug("Affair rumor / suspicion processing skipped: %s", _gossip_err)

    return True


def fulfill_commitment(
    session_id: int,
    commitment_id_or_key: Union[int, str],
    *,
    notes: str = "",
    fulfilled_by: str = "player",
    current_turn: int = 0
) -> bool:
    """Marks commitment as successfully fulfilled/completed."""
    c = get_commitment(session_id, commitment_id_or_key)
    if not c:
        return False
    if c.get("status") in ("fulfilled", "completed"):
        return True

    now = time.time()
    meta = c.get("metadata") or {}
    if notes:
        meta["fulfillment_notes"] = notes
    meta["fulfilled_by"] = fulfilled_by
    if current_turn:
        meta["fulfilled_turn"] = int(current_turn)

    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status='fulfilled', metadata_json=?, updated_at=?
               WHERE session_id=? AND (id=? OR commitment_key=?)""",
            (json.dumps(meta), now, session_id, c.get("id"), str(commitment_id_or_key))
        )
        tgt = c.get("target_entity", "")
        if tgt and tgt != "group":
            try:
                import mechanics.social.relationships.relationship_graph as rg
                p_k = rg.canonical_person_key(fulfilled_by)
                tgt_k = rg.canonical_person_key(tgt)
                rg.adjust_closeness(session_id, p_k, tgt_k, delta=5, conn=conn)
            except Exception:
                pass
            if c.get("commitment_type") == "promise":
                try:
                    _adjust_contact_affinity_delta(session_id, tgt, 5)
                except Exception:
                    pass

    return True


def flake_commitment(
    session_id: int,
    commitment_id_or_key: Union[int, str],
    *,
    flaked_entity: str = "player",
    reason: str = "time_window_elapsed",
    current_turn: int = 0,
    preloaded_commitment: Optional[Dict[str, Any]] = None,
    preloaded_contacts: Optional[List[Dict[str, Any]]] = None,
    preloaded_contacts_loaded: bool = False,
) -> Dict[str, Any]:
    """Applies flaking consequences: tiered affinity loss, hurt memory, and notification."""
    c = preloaded_commitment if preloaded_commitment is not None else get_commitment(session_id, commitment_id_or_key)
    if not c or c.get("status") in ("fulfilled", "completed", "cancelled", "voided", "flaked", "broken"):
        return {}

    now = time.time()
    meta = c.get("metadata") or {}
    meta["flaked_by"] = flaked_entity
    meta["flake_reason"] = reason
    if current_turn:
        meta["flaked_turn"] = int(current_turn)

    is_romantic = bool(meta.get("is_romantic") or c.get("is_confidential"))
    is_rendezvous = c.get("commitment_type") == "rendezvous"
    
    # Tiered affinity penalty: -25 for romantic date, -15 for casual hangout or promise
    penalty = -25 if (is_rendezvous and is_romantic) else -15
    meta["applied_penalty"] = penalty

    npc_id = c.get("target_entity", "")
    short_loc = c.get("target_location", "the meetup location")
    if "➔" in short_loc:
        short_loc = short_loc.split("➔")[-1].strip()

    # Resolve contact before mutating commitments_ledger so reads hit active UoW cache.
    contact_row: Optional[Dict[str, Any]] = None
    if npc_id and npc_id != "group":
        try:
            contact_row = _resolve_contact_row(
                session_id,
                npc_id,
                preloaded_contacts=preloaded_contacts,
                preloaded_contacts_loaded=preloaded_contacts_loaded,
            )
        except Exception:
            contact_row = None

    new_status = "broken" if (not is_rendezvous and "broken" in str(reason).lower()) else "flaked"
    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status=?, metadata_json=?, updated_at=?
               WHERE session_id=? AND (id=? OR commitment_key=?)""",
            (new_status, json.dumps(meta), now, session_id, c.get("id"), str(commitment_id_or_key))
        )

    # Apply affinity deduction and sync with social graph
    if npc_id and npc_id != "group":
        try:
            if contact_row is not None:
                contact_row = _adjust_contact_affinity_delta(
                    session_id,
                    npc_id,
                    penalty,
                    preloaded_contact=contact_row,
                )
            if str(flaked_entity or "player").strip().lower() in ("player", "protagonist") and hasattr(db, "set_clear_the_air_gate"):
                _gate_npc = (contact_row.get("npc_id") if contact_row else None) or npc_id
                db.set_clear_the_air_gate(session_id, _gate_npc, reason="flaked_commitment", turn_updated=int(current_turn or 0))
        except Exception as e:
            log.warning("Affinity penalty deduction failed: %s", e)

        try:
            import mechanics.social.relationships.relationship_graph as rg
            p_k = rg.canonical_person_key(flaked_entity)
            tgt_k = rg.canonical_person_key(npc_id)
            rg.adjust_closeness(session_id, p_k, tgt_k, delta=penalty)

            # If affinity collapsed below 0 on romantic track, trigger breakup in graph
            if contact_row and str(contact_row.get("track", "")).lower() == "romantic" and int(contact_row.get("relationship_score", 0)) < 0:
                eff_npc_id = contact_row.get("npc_id") or npc_id
                if hasattr(db, "update_contact_track"):
                    db.update_contact_track(session_id, eff_npc_id, "platonic")
                rg.end_all_romantic_ties(session_id, p_k, tgt_k, turn=current_turn, reason="flake_affinity_collapse")
                rg.materialize_and_save_relations(session_id, eff_npc_id)
                contact_row["track"] = "platonic"
        except Exception as e:
            log.debug("Social graph tie sync on flake skipped: %s", e)

    # Log hurt memory
    if npc_id and npc_id != "group" and hasattr(db, "add_npc_memory"):
        try:
            mem_msg = (
                f"Stood up and hurt when {flaked_entity} flaked on scheduled meetup at {short_loc}."
                if is_rendezvous
                else f"Felt betrayed when {flaked_entity} broke or failed their promise: '{c.get('description', '')}'."
            )
            db.add_npc_memory(
                session_id=session_id,
                npc_name=(contact_row.get("name") if contact_row else None) or c.get("target_entity", npc_id),
                turn_index=current_turn,
                memory_fact=mem_msg,
                importance=4 if is_romantic else 3,
                emotional_tone="hurt",
                open_thread="unresolved_flake"
            )
        except Exception as e:
            log.warning("Hurt memory logging failed: %s", e)

    # Send angry text message if modern phone scenario and rendezvous
    if is_rendezvous and npc_id and npc_id != "group" and hasattr(db, "save_phone_message"):
        try:
            msg_npc_id = (contact_row.get("npc_id") if contact_row else None) or npc_id
            db.save_phone_message(
                session_id=session_id,
                contact_npc_id=msg_npc_id,
                sender="npc",
                message=f"I waited at {short_loc}, but you never showed up. Don't make plans if you're just going to flake.",
                intent="refusal"
            )
        except Exception:
            pass

    return {
        "status": new_status,
        "penalty": penalty,
        "npc_id": npc_id,
        "is_romantic": is_romantic,
        "commitment_id": c.get("id")
    }


def abandon_rendezvous(
    session_id: int,
    commitment_id_or_key: Union[int, str],
    *,
    reason: str = "walked out mid-meeting"
) -> Dict[str, Any]:
    """Invariant 13: Player walked out during an active rendezvous without saying goodbye."""
    c = get_commitment(session_id, commitment_id_or_key)
    if not c or c.get("status") not in ("arrived", "in_progress", "pending"):
        return {}

    now = time.time()
    meta = c.get("metadata") or {}
    meta["abandoned"] = True
    meta["abandon_reason"] = reason
    penalty = -10
    meta["applied_penalty"] = penalty

    npc_id = c.get("target_entity", "")
    short_loc = c.get("target_location", "the venue")
    if "➔" in short_loc:
        short_loc = short_loc.split("➔")[-1].strip()

    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status='abandoned', metadata_json=?, updated_at=?
               WHERE session_id=? AND (id=? OR commitment_key=?)""",
            (json.dumps(meta), now, session_id, c.get("id"), str(commitment_id_or_key))
        )

    if npc_id and npc_id != "group":
        try:
            _adjust_contact_affinity_delta(session_id, npc_id, penalty)
            if hasattr(db, "set_clear_the_air_gate"):
                db.set_clear_the_air_gate(session_id, npc_id, reason="abandoned_rendezvous")
        except Exception:
            pass
        try:
            import mechanics.social.relationships.relationship_graph as rg
            p_k = rg.canonical_person_key("player")
            tgt_k = rg.canonical_person_key(npc_id)
            rg.adjust_closeness(session_id, p_k, tgt_k, delta=penalty)
        except Exception:
            pass

    if npc_id and npc_id != "group" and hasattr(db, "add_npc_memory"):
        try:
            db.add_npc_memory(
                session_id=session_id,
                npc_name=c.get("target_entity", npc_id),
                turn_index=0,
                memory_fact=f"Felt insulted and abandoned when player abruptly walked out of their meetup at {short_loc}.",
                importance=3,
                emotional_tone="irritated",
                open_thread="unresolved_walkout"
            )
        except Exception:
            pass

    return {
        "status": "abandoned",
        "penalty": penalty,
        "npc_id": npc_id,
        "commitment_id": c.get("id")
    }


def cancel_commitment(
    session_id: int,
    commitment_id_or_key: Union[int, str],
    *,
    reason: str = "",
    cancelled_by: str = "player"
) -> bool:
    """Cancels a commitment gracefully without penalties."""
    c = get_commitment(session_id, commitment_id_or_key)
    if not c:
        return False

    now = time.time()
    meta = c.get("metadata") or {}
    meta["cancelled_by"] = cancelled_by
    if reason:
        meta["cancel_reason"] = reason

    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status='cancelled', metadata_json=?, updated_at=?
               WHERE session_id=? AND (id=? OR commitment_key=?)""",
            (json.dumps(meta), now, session_id, c.get("id"), str(commitment_id_or_key))
        )

    return True


def void_commitment(
    session_id: int,
    commitment_id_or_key: Union[int, str],
    *,
    reason: str = "counterparty_unavailable"
) -> bool:
    """Cleanly voids a commitment due to world disruption (NPC arrested, departed, or incapacitated)."""
    c = get_commitment(session_id, commitment_id_or_key)
    if not c:
        return False

    now = time.time()
    meta = c.get("metadata") or {}
    meta["void_reason"] = reason

    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status='voided', metadata_json=?, updated_at=?
               WHERE session_id=? AND (id=? OR commitment_key=?)""",
            (json.dumps(meta), now, session_id, c.get("id"), str(commitment_id_or_key))
        )

    return True


def apply_apology_recovery(
    session_id: int,
    npc_id: str,
    excuse_text: str = ""
) -> Dict[str, Any]:
    """Invariant 7: Apologizing for a flaked commitment recovers up to 50% of the lost affinity."""
    if not session_id or not npc_id:
        return {}

    clean_npc = npc_id.strip().lower().replace(" ", "_")
    canon_npc = _canon_key(npc_id)
    with get_conn() as conn:
        row = conn.execute(
            """SELECT * FROM commitments_ledger
               WHERE session_id=? AND status='flaked'
                 AND (lower(target_entity) IN (?, ?) OR lower(source_entity) IN (?, ?))
               ORDER BY updated_at DESC LIMIT 1""",
            (session_id, clean_npc, canon_npc, clean_npc, canon_npc)
        ).fetchone()

        if not row:
            return {}

        c = dict(row)
        try:
            meta = json.loads(c.get("metadata_json") or "{}")
        except Exception:
            meta = {}

        if meta.get("apologized"):
            return {}  # Already recovered

        applied_pen = abs(int(meta.get("applied_penalty", 15)))
        recover_amount = max(1, applied_pen // 2)

        meta["apologized"] = True
        meta["apology_text"] = excuse_text
        meta["recovered_affinity"] = recover_amount
        now = time.time()

        conn.execute(
            "UPDATE commitments_ledger SET metadata_json=?, updated_at=? WHERE id=?",
            (json.dumps(meta), now, c["id"])
        )

    try:
        _adjust_contact_affinity_delta(session_id, npc_id, recover_amount)
    except Exception:
        pass

    try:
        import mechanics.social.relationships.relationship_graph as rg
        p_k = rg.canonical_person_key("player")
        tgt_k = rg.canonical_person_key(npc_id)
        rg.adjust_closeness(session_id, p_k, tgt_k, delta=recover_amount)
    except Exception:
        pass

    if hasattr(db, "add_npc_memory"):
        try:
            db.add_npc_memory(
                session_id=session_id,
                npc_name=c.get("target_entity", npc_id),
                turn_index=0,
                memory_fact=f"Accepted apology for the missed rendezvous: '{excuse_text or 'sincere apology'}'. Relieved the tension somewhat.",
                importance=2,
                emotional_tone="relieved",
                open_thread=""
            )
        except Exception:
            pass

    return {
        "recovered": True,
        "recovered_affinity": recover_amount,
        "npc_id": npc_id,
        "commitment_id": c["id"]
    }


# ---------------------------------------------------------------------------
# Queries & Living World Overrides
# ---------------------------------------------------------------------------

def get_commitment(session_id: int, commitment_id_or_key: Union[int, str], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Retrieves a single commitment by ID or unique commitment_key."""
    with _use_conn(conn) as active_conn:
        row = None
        if isinstance(commitment_id_or_key, int) or (isinstance(commitment_id_or_key, str) and str(commitment_id_or_key).isdigit()):
            row = active_conn.execute(
                "SELECT * FROM commitments_ledger WHERE session_id=? AND id=?",
                (session_id, int(commitment_id_or_key))
            ).fetchone()
        if not row and isinstance(commitment_id_or_key, str):
            row = active_conn.execute(
                "SELECT * FROM commitments_ledger WHERE session_id=? AND commitment_key=?",
                (session_id, commitment_id_or_key)
            ).fetchone()

        if not row:
            return {}

        d = dict(row)
        try:
            d["participants"] = json.loads(d.get("participants_json") or "[]")
        except Exception:
            d["participants"] = []
        try:
            d["metadata"] = json.loads(d.get("metadata_json") or "{}")
        except Exception:
            d["metadata"] = {}
        return d


def _filter_active_commitments_slice(
    all_rows: List[Dict[str, Any]],
    *,
    entity_name: Optional[str] = None,
    commitment_type: Optional[str] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    ct_clean = commitment_type.lower().strip() if commitment_type else ""
    ent = entity_name.strip().lower() if entity_name else ""
    ent_canon = _canon_key(entity_name) if entity_name else ""
    ent_keys = (ent, ent_canon) if ent_canon and ent_canon != ent else ((ent,) if ent else ())

    matched: List[Dict[str, Any]] = []
    for d in all_rows:
        if ct_clean and str(d.get("commitment_type") or "").strip().lower() != ct_clean:
            continue
        if ent_keys:
            src_low = str(d.get("source_entity") or "").lower()
            tgt_low = str(d.get("target_entity") or "").lower()
            if src_low not in ent_keys and tgt_low not in ent_keys:
                part_low = str(d.get("participants_json") or "").lower()
                if not any(k in part_low for k in ent_keys):
                    continue
        matched.append(d)
        if limit is not None and int(limit) >= 0 and len(matched) >= int(limit):
            break
    if limit is not None and int(limit) == 0:
        return []
    return matched


def get_active_commitments(
    session_id: int,
    entity_name: Optional[str] = None,
    commitment_type: Optional[str] = None,
    limit: int = 20,
    conn: Optional[sqlite3.Connection] = None
) -> List[Dict[str, Any]]:
    """Returns active commitments for a session."""
    cache_key = ("ce_all_active_commitments", int(session_id or 0))
    if session_id:
        hit, cached = db.uow_cache_get(cache_key, conn=conn)
        if hit:
            sliced = _filter_active_commitments_slice(
                cached,
                entity_name=entity_name,
                commitment_type=commitment_type,
                limit=limit,
            )
            return db.uow_fast_copy(sliced)
    raw_rows = db.get_all_session_commitments(session_id, conn=conn) if session_id else []
    active_statuses = {"pending", "approaching", "arrived", "in_progress", "active"}
    all_results = []
    for r in raw_rows:
        if str(r.get("status") or "") not in active_statuses:
            continue
        d = dict(r)
        try:
            d["participants"] = json.loads(d.get("participants_json") or "[]")
        except Exception:
            d["participants"] = []
        try:
            d["metadata"] = json.loads(d.get("metadata_json") or "{}")
        except Exception:
            d["metadata"] = {}
        all_results.append(d)
    all_results.sort(
        key=lambda d: (
            int(d["scheduled_day"]) if d.get("scheduled_day") is not None else 999999,
            int(d.get("start_minute") or 0),
            int(d.get("turn_created") or 0),
        )
    )
    if session_id:
        db.uow_cache_set(cache_key, db.uow_fast_copy(all_results), conn=conn)
    sliced = _filter_active_commitments_slice(
        all_results,
        entity_name=entity_name,
        commitment_type=commitment_type,
        limit=limit,
    )
    return sliced


def _location_matches_target(
    session_id: int,
    nid: str,
    loc: str,
    target: str,
    check_fn: Any,
    *,
    desc_cache: dict[tuple[str, str], bool] | None = None,
) -> bool:
    clean_nid = str(nid or "").strip()
    clean_loc = str(loc or "").strip()

    def _is_desc(ancestor_nid: str, candidate_nid: str) -> bool:
        key = (ancestor_nid, candidate_nid)
        if desc_cache is not None and key in desc_cache:
            return desc_cache[key]
        res = bool(db.is_descendant_of(session_id, ancestor_nid, candidate_nid))
        if desc_cache is not None:
            desc_cache[key] = res
        return res

    if clean_nid and (
        clean_nid == target
        or _is_desc(target, clean_nid)
        or _is_desc(clean_nid, target)
    ):
        return True
    if clean_loc:
        return bool(
            check_fn(target, clean_loc, session_id=session_id, target_node_id=clean_nid or None)
            or check_fn(clean_loc, target, session_id=session_id)
        )
    return False


def get_active_rendezvous_at_node(
    session_id: int,
    node_id_or_loc: str,
    current_day: Optional[int] = None,
    current_minute: Optional[int] = None,
    enforce_window: bool = True
) -> List[Dict[str, Any]]:
    """Finds active rendezvous appointments scheduled at the given node or shelter (during storm) within [start_min - 15, end_min]."""
    if not session_id or not node_id_or_loc:
        return []

    uow_cm = nullcontext() if db.is_in_uow() else db.ReadUnitOfWork()
    with uow_cm:
        if current_day is None or current_minute is None:
            try:
                s_day, s_min, _ = db.get_session_time(session_id)
                if current_day is None:
                    current_day = s_day
                if current_minute is None:
                    current_minute = s_min
            except Exception:
                current_day = current_day or 1
                current_minute = current_minute or 0

        abs_now = (max(1, int(current_day)) - 1) * 1440 + max(0, int(current_minute))
        target = node_id_or_loc.strip()
        active_rendezvous = get_active_commitments(session_id, commitment_type="rendezvous", limit=50)
        if not active_rendezvous:
            return []
        matched = []

        from mechanics.world.waypoints import check_location_matches_waypoint

        storm_state_loaded = False
        storm_state: Dict[str, Any] = {}
        desc_cache: dict[tuple[str, str], bool] = {}
        shelter_cache: dict[tuple[str, str], tuple[str, str]] = {}

        def _ensure_storm_state() -> Dict[str, Any]:
            nonlocal storm_state_loaded, storm_state
            if not storm_state_loaded:
                storm_state = _resolve_commitment_weather_and_calendar(
                    int(session_id),
                    int(current_day or 1),
                    int(current_minute or 0),
                    include_calendar=False,
                )
                storm_state_loaded = True
            return storm_state

        for r in active_rendezvous:
            abs_start, abs_end = _compute_abs_window(r)
            if enforce_window and r.get("status") not in ("arrived", "in_progress"):
                if not ((abs_start - 15) <= abs_now <= abs_end):
                    continue

            loc = str(r.get("target_location") or "").strip()
            nid = str(r.get("target_node_id") or "").strip()
            r_meta = r.get("metadata") if isinstance(r.get("metadata"), Mapping) else {}
            orig_match = _location_matches_target(
                session_id,
                nid,
                loc,
                target,
                check_location_matches_waypoint,
                desc_cache=desc_cache,
            )

            is_match = orig_match
            if nid or r_meta.get("storm_relocated_node_id"):
                st_info = _ensure_storm_state()
                if not st_info.get("is_temporal_stasis") and st_info.get("is_extreme_storm"):
                    sh_nid = str(r_meta.get("storm_relocated_node_id") or "").strip()
                    sh_loc = str(r_meta.get("storm_relocated_location") or "").strip()
                    if not sh_nid and nid:
                        seed_k = str(r.get("id") or "")
                        sc_k = (nid, seed_k)
                        if sc_k in shelter_cache:
                            sh_nid, sh_loc = shelter_cache[sc_k]
                        else:
                            try:
                                from mechanics.world.presence.npc_schedule import resolve_storm_shelter_for_location

                                sh_nid, sh_loc = resolve_storm_shelter_for_location(
                                    int(session_id),
                                    nid,
                                    scen_key=str(st_info.get("scen_key") or ""),
                                    current_day=int(current_day or 1),
                                    current_minute=int(current_minute or 0),
                                    same_zone_only=True,
                                    seed_key=seed_k,
                                )
                            except (NameError, UnboundLocalError, ImportError):
                                raise
                            except Exception:
                                sh_nid, sh_loc = "", ""
                            shelter_cache[sc_k] = (sh_nid, sh_loc)
                    if sh_nid or sh_loc:
                        is_match = _location_matches_target(
                            session_id,
                            sh_nid,
                            sh_loc,
                            target,
                            check_location_matches_waypoint,
                            desc_cache=desc_cache,
                        )

            if is_match:
                matched.append(r)

        return matched


get_commitments_for_location = get_active_rendezvous_at_node


def inject_npc_schedule_overrides(
    session_id: int,
    npc_id: str,
    current_day: int,
    current_minute: int
) -> Optional[Dict[str, Any]]:
    """Invariant 8: Overrides NPC routine schedule 15 minutes before rendezvous start (including midnight wrap-around)."""
    if not session_id or not npc_id:
        return None

    clean_npc = _canon_key(npc_id)
    active_rendezvous = get_active_commitments(session_id, entity_name=clean_npc, commitment_type="rendezvous", limit=10)
    abs_now = (max(1, int(current_day)) - 1) * 1440 + max(0, int(current_minute))

    for r in active_rendezvous:
        abs_start, abs_end = _compute_abs_window(r)
        lead_start = max(0, abs_start - 15)
        if lead_start <= abs_now <= abs_end:
            phase = "appointment_transit" if abs_now < abs_start else "appointment_waiting"
            ov_nid = str(r.get("target_node_id") or "")
            ov_loc = str(r.get("target_location") or "")
            if ov_nid:
                try:
                    from mechanics.world.presence.npc_schedule import resolve_storm_shelter_for_location

                    sh_nid, sh_nm = resolve_storm_shelter_for_location(
                        int(session_id),
                        ov_nid,
                        current_day=int(current_day or 1),
                        current_minute=int(current_minute or 0),
                        same_zone_only=True,
                        seed_key=str(r.get("id") or ""),
                    )
                    if sh_nid:
                        ov_nid, ov_loc = sh_nid, sh_nm
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass
            return {
                "node_id": ov_nid,
                "location": ov_loc,
                "schedule_phase": phase,
                "commitment_id": r.get("id"),
                "is_confidential": bool(r.get("is_confidential")),
                "title": r.get("title")
            }

    return None


def check_double_booking(
    session_id: int,
    day: int,
    start_minute: int,
    end_minute: int,
    exclude_id: Optional[int] = None,
    end_day: Optional[int] = None,
    conn: Optional[sqlite3.Connection] = None
) -> List[Dict[str, Any]]:
    """Invariant 3: Permissive double-booking detector using monotonic absolute minutes."""
    active = get_active_commitments(session_id, commitment_type="rendezvous", limit=50, conn=conn)
    conflicts = []

    probe_start, probe_end = _compute_abs_window({
        "scheduled_day": day,
        "end_day": end_day,
        "start_minute": start_minute,
        "end_minute": end_minute,
    })

    for r in active:
        if exclude_id and r.get("id") == exclude_id:
            continue
        r_start, r_end = _compute_abs_window(r)
        if max(probe_start, r_start) < min(probe_end, r_end):
            conflicts.append(r)

    return conflicts


def _resolve_commitment_weather_and_calendar(
    session_id: int,
    day: int,
    minute: int,
    target_location: str = "",
    target_node_id: str = "",
    *,
    include_calendar: bool = True,
    session: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolve stasis, storm severity, outdoor venue flag, landmark festivals, and birthdays for a meetup."""
    out: Dict[str, Any] = {
        "is_temporal_stasis": False,
        "weather_archetype": "clear",
        "is_extreme_storm": False,
        "is_outdoor_target": False,
        "festival_titles": [],
        "birthday_names": [],
        "scen_key": "fantasy",
    }
    if not session_id:
        return out
    try:
        from content.data_paths import load_seasonal_mechanics_catalog
        from mechanics.system.calendar_context import _detect_session_stasis, resolve_session_festival_context
        from mechanics.world.calendar import (
            SPIRIT_REALM_ID,
            is_scene_sheltered_or_indoor,
            normalize_season_length,
            resolve_current_weather,
            resolve_overlay_profile,
        )
        from mechanics.world.locations.realms.hierarchy import get_node_realm, get_realm_rules

        sess = dict(session) if isinstance(session, Mapping) else (db.get_session_meta(int(session_id)) or {})
        scen_key = str(sess.get("scenario") or "fantasy")
        out["scen_key"] = scen_key

        curr_nid = str(sess.get("current_node_id") or "").strip()
        is_stasis = bool(_detect_session_stasis(sess))
        if not is_stasis and curr_nid:
            rh = sess.get("realm_hud")
            if isinstance(rh, Mapping) and (rh.get("realm_id") is not None or rh.get("time_scale") is not None):
                rh_ts = rh.get("time_scale", 1.0)
                if str(rh.get("realm_id") or "").strip() == SPIRIT_REALM_ID or (rh_ts is not None and float(rh_ts) <= 0.0):
                    is_stasis = True
            else:
                r_node = get_node_realm(int(session_id), curr_nid)
                if isinstance(r_node, Mapping):
                    r_ts = get_realm_rules(r_node).get("time_scale", 1.0)
                    if str(r_node.get("node_id") or "").strip() == SPIRIT_REALM_ID or (r_ts is not None and float(r_ts) <= 0.0):
                        is_stasis = True
        out["is_temporal_stasis"] = is_stasis

        t_node = None
        if target_node_id:
            try:
                t_node = db.get_world_node(int(session_id), str(target_node_id))
            except Exception:
                t_node = None
        if target_location or t_node is not None:
            is_in = is_scene_sheltered_or_indoor(
                sess,
                current_node=t_node if isinstance(t_node, dict) else None,
                location=str(target_location or (t_node.get("name") if isinstance(t_node, dict) else "") or ""),
            )
            out["is_outdoor_target"] = not bool(is_in)

        if is_stasis:
            return out

        safe_day = max(1, int(day or 1))
        safe_min = int(480 if minute is None else minute) % 1440
        w_res = resolve_current_weather(
            int(session_id),
            safe_day,
            safe_min,
            season_length=normalize_season_length(sess.get("season_length")),
            calendar_state=sess.get("calendar_state") or sess.get("calendar_state_json"),
            scenario_key=scen_key,
        )
        active_w = w_res.get("active") if isinstance(w_res.get("active"), dict) else {}
        arch = str(active_w.get("archetype") or "clear").strip().lower()
        out["weather_archetype"] = arch
        ov = resolve_overlay_profile(scen_key)
        hz_map = ((load_seasonal_mechanics_catalog().get("combat_weather_modifiers") or {}).get("genre_overlay_hazards") or {})
        out["is_extreme_storm"] = bool(
            arch in ("blizzard", "thunderstorm") or isinstance((hz_map.get(ov) or {}).get(arch), dict)
        )

        if include_calendar:
            f_ctx = resolve_session_festival_context(int(session_id), session=sess, current_day=safe_day, include_birthdays=True, include_player_birthdays=False)
            if not f_ctx.get("is_temporal_stasis"):
                bundle = f_ctx.get("festival_bundle") or {}
                out["festival_titles"] = [
                    str(ev.get("title") or "").strip()
                    for ev in (bundle.get("landmarks") or ())
                    if isinstance(ev, dict) and not ev.get("is_masked_omen") and str(ev.get("title") or "").strip()
                ]
                out["birthday_names"] = [
                    str(b.get("name") or b.get("npc_key") or "").strip()
                    for b in (f_ctx.get("active_birthdays") or ())
                    if isinstance(b, dict) and str(b.get("name") or b.get("npc_key") or "").strip()
                ]
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return out


def format_commitment_calendar_cues(
    session_id: int,
    commitments: Sequence[Mapping[str, Any]],
    current_day: int,
    current_minute: int,
) -> List[str]:
    """Return concise stat-free calendar/weather/birthday cues for active rendezvous commitments."""
    if not session_id or not commitments:
        return []
    has_active_rendezvous = any(
        isinstance(c, Mapping)
        and str(c.get("commitment_type") or "") == "rendezvous"
        and str(c.get("status") or "") in ACTIVE_STATUSES
        and (not int(c.get("scheduled_day") or 0) or int(c.get("scheduled_day") or 0) == int(current_day or 1))
        for c in commitments
    )
    if not has_active_rendezvous:
        return []
    sess_meta = db.get_session_meta(int(session_id)) or {}
    cal_info = _resolve_commitment_weather_and_calendar(
        int(session_id), int(current_day or 1), int(current_minute or 480), session=sess_meta
    )
    if cal_info.get("is_temporal_stasis"):
        return []

    cues: List[str] = []
    fest_titles = list(cal_info.get("festival_titles") or ())
    bday_lows = {b.lower(): b for b in (cal_info.get("birthday_names") or ()) if b}
    for c in commitments:
        if not isinstance(c, Mapping):
            continue
        if str(c.get("commitment_type") or "") != "rendezvous":
            continue
        if str(c.get("status") or "") not in ACTIVE_STATUSES:
            continue
        sched_day = int(c.get("scheduled_day") or 0)
        if sched_day and sched_day != int(current_day or 1):
            continue
        loc = str(c.get("target_location") or "").strip()
        nid = str(c.get("target_node_id") or "").strip()
        raw_target = str(c.get("target_entity") or "").strip()
        target_name = (
            raw_target.replace("_", " ").title()
            if ("_" in raw_target and raw_target == raw_target.lower())
            else raw_target.replace("_", " ")
        ).strip() or "your companion"
        loc_info = _resolve_commitment_weather_and_calendar(
            int(session_id),
            int(current_day or 1),
            int(current_minute or 480),
            target_location=loc,
            target_node_id=nid,
            include_calendar=False,
            session=sess_meta,
        )
        short_loc = loc.split("➔")[-1].strip() if loc else "the meetup spot"
        c_meta = c.get("metadata") if isinstance(c.get("metadata"), Mapping) else {}
        notes: List[str] = []
        storm_note_added = False
        if loc_info.get("is_outdoor_target") and loc_info.get("is_extreme_storm"):
            sh_name = str(c_meta.get("storm_relocated_location") or "").strip()
            if not sh_name and nid:
                try:
                    from mechanics.world.presence.npc_schedule import resolve_storm_shelter_for_location

                    _sh_nid, sh_name = resolve_storm_shelter_for_location(
                        int(session_id),
                        nid,
                        current_day=int(current_day or 1),
                        current_minute=int(current_minute or 480),
                        same_zone_only=True,
                        seed_key=str(c.get("id") or ""),
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    sh_name = ""
            if sh_name:
                notes.append(
                    f"severe outdoor weather at {short_loc} moves the meetup indoors to {sh_name} "
                    "(or a raincheck if they prefer)"
                )
            else:
                notes.append(f"severe outdoor weather at {short_loc} may prompt shelter or a raincheck")
            storm_note_added = True
        if not storm_note_added:
            if c_meta.get("storm_shelter_note"):
                notes.append(str(c_meta["storm_shelter_note"]))
            elif c_meta.get("storm_weather_note"):
                notes.append(str(c_meta["storm_weather_note"]))
        if fest_titles:
            notes.append(f"coincides with {fest_titles[0]}")
        matched_bday = bday_lows.get(target_name.lower()) or next(
            (orig for low, orig in bday_lows.items() if low in target_name.lower() or target_name.lower() in low),
            "",
        )
        if matched_bday:
            notes.append(f"today is {matched_bday}'s birthday")
        if notes:
            cues.append(f"Meetup with {target_name}: " + "; ".join(notes) + ".")
    return cues[:3]


def audit_and_expire_commitments(
    session_id: int,
    current_day: int,
    current_minute: int,
    current_turn: int = 0,
    *,
    session_meta: Optional[Mapping[str, Any]] = None,
    proactive_events_out: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Invariants 7 & 11: Audits all commitments against monotonic in-game clock and turns.
    
    Any scheduled appointment or timed promise whose window has passed without completion is flaked.
    Also handles 60-min proactive storm relocations / wilderness heads-ups and 30-min reminders.
    """
    if not session_id:
        return []

    from mechanics.phone.branding import scenario_has_smartphone

    abs_current_min = max(0, int(current_day) - 1) * 1440 + max(0, int(current_minute))
    active = get_active_commitments(session_id, limit=100)
    flaked_events: List[Dict[str, Any]] = []
    macro_events: List[Dict[str, Any]] = []
    try:
        macro_events = db.get_world_events(session_id, entity_type="macro_event") or []
    except Exception:
        macro_events = []
    preloaded_contacts: List[Dict[str, Any]] = []
    preloaded_contacts_loaded = False
    audit_sess_meta: Optional[Dict[str, Any]] = dict(session_meta) if isinstance(session_meta, Mapping) else None

    def _ensure_sess_meta() -> Dict[str, Any]:
        nonlocal audit_sess_meta
        if audit_sess_meta is None:
            audit_sess_meta = db.get_session_meta(int(session_id)) or {}
        return audit_sess_meta

    def _ensure_preloaded_contacts() -> Tuple[List[Dict[str, Any]], bool]:
        nonlocal preloaded_contacts, preloaded_contacts_loaded
        if not preloaded_contacts_loaded and hasattr(db, "get_contacts"):
            try:
                preloaded_contacts = list(db.get_contacts(session_id, ensure_scene=False) or [])
                preloaded_contacts_loaded = True
            except Exception:
                preloaded_contacts = []
                preloaded_contacts_loaded = False
        return preloaded_contacts, preloaded_contacts_loaded

    for c in active:
        c_status = c.get("status")
        c_type = c.get("commitment_type")
        meta = c.get("metadata") or {}
        abs_start_min, abs_end_min = _compute_abs_window(c)

        # 0. World Event Facility Lockdown Auto-Reschedule (Zero Flake / Stood-Up Penalty)
        if c_type == "rendezvous" and c_status in ("pending", "approaching") and macro_events:
            t_nid = str(c.get("target_node_id") or "").strip()
            if t_nid and int(c.get("scheduled_day") or 0) <= int(current_day):
                from mechanics.world.events.modifiers import is_node_locked_by_event
                lock_info = is_node_locked_by_event(macro_events, t_nid)
                if lock_info and lock_info.get("is_locked"):
                    new_s_day = max(int(c.get("scheduled_day") or current_day), int(current_day)) + 1
                    new_e_day = (int(c["end_day"]) + 1) if c.get("end_day") is not None else None
                    meta["event_rescheduled_day"] = int(current_day)
                    meta["reminder_sent"] = False
                    with get_conn() as conn:
                        conn.execute(
                            "UPDATE commitments_ledger SET scheduled_day = ?, end_day = ?, status = 'pending', metadata_json = ? WHERE id = ?",
                            (new_s_day, new_e_day, json.dumps(meta), c["id"]),
                        )
                    npc_id = str(c.get("target_entity") or "")
                    if npc_id and npc_id != "group" and hasattr(db, "save_phone_message"):
                        short_loc = str(c.get("target_location") or "our meetup spot").split("➔")[-1].strip()
                        try:
                            p_contacts, p_loaded = _ensure_preloaded_contacts()
                            c_row = _resolve_contact_row(
                                session_id,
                                npc_id,
                                preloaded_contacts=p_contacts,
                                preloaded_contacts_loaded=p_loaded,
                            )
                            msg_npc_id = (c_row.get("npc_id") if c_row else None) or npc_id
                            db.save_phone_message(
                                session_id=session_id,
                                contact_npc_id=msg_npc_id,
                                sender="npc",
                                message=f"Hey! {short_loc} is cordoned off right now due to {lock_info['title']}. Let's reschedule our meetup for tomorrow at the same time!",
                                intent="reschedule",
                            )
                        except Exception:
                            pass
                    continue

        # 1. Turn fallback expiration (applies to both rendezvous and 'active' promises)
        turn_expired = False
        deadline_turn = c.get("deadline_turn")
        if deadline_turn is not None and current_turn > 0 and current_turn > int(deadline_turn):
            turn_expired = True

        # 2. Time-of-day expiration (rendezvous in pending/approaching OR timed promises with has_deadline)
        time_expired = False
        if c_type == "rendezvous" and c_status in ("pending", "approaching") and abs_current_min > abs_end_min:
            time_expired = True
        elif c_type == "promise" and c_status in ("active", "pending") and meta.get("has_deadline") and abs_current_min > abs_end_min:
            time_expired = True

        if turn_expired or time_expired:
            if c_type == "rendezvous" and c_status in ("pending", "approaching"):
                sched_day = int(c.get("scheduled_day") or current_day)
                sched_min = int(c.get("start_minute") if c.get("start_minute") is not None else current_minute)
                t_loc = str(c.get("target_location") or "")
                t_nid = str(c.get("target_node_id") or "")
                eff_sess = _ensure_sess_meta()
                w_appt = _resolve_commitment_weather_and_calendar(
                    session_id,
                    sched_day,
                    sched_min,
                    target_location=t_loc,
                    target_node_id=t_nid,
                    include_calendar=False,
                    session=eff_sess,
                )
                if (
                    not w_appt.get("is_temporal_stasis")
                    and w_appt.get("is_outdoor_target")
                    and not w_appt.get("is_extreme_storm")
                    and (sched_day != int(current_day) or sched_min != int(current_minute))
                ):
                    w_now = _resolve_commitment_weather_and_calendar(
                        session_id,
                        current_day,
                        current_minute,
                        target_location=t_loc,
                        target_node_id=t_nid,
                        include_calendar=False,
                        session=eff_sess,
                    )
                else:
                    w_now = w_appt
                is_raincheck = bool(
                    not w_appt.get("is_temporal_stasis")
                    and not w_now.get("is_temporal_stasis")
                    and (w_appt.get("is_outdoor_target") or w_now.get("is_outdoor_target"))
                    and (w_appt.get("is_extreme_storm") or w_now.get("is_extreme_storm"))
                )
                if is_raincheck:
                    rain_arch = str(
                        (w_appt.get("weather_archetype") if w_appt.get("is_extreme_storm") else w_now.get("weather_archetype"))
                        or "thunderstorm"
                    )
                    meta["weather_raincheck"] = True
                    meta["weather_archetype"] = rain_arch
                    meta["cancel_reason"] = "extreme_weather_raincheck"
                    with get_conn() as conn:
                        conn.execute(
                            "UPDATE commitments_ledger SET status = 'cancelled', metadata_json = ? WHERE id = ?",
                            (json.dumps(meta), c["id"]),
                        )
                    npc_id = str(c.get("target_entity") or "")
                    short_loc = (t_loc.split("➔")[-1].strip() if "➔" in t_loc else t_loc) or "our meetup spot"
                    npc_disp = npc_id.replace("_", " ").strip() or "Your companion"
                    scen_key_rc = str(w_now.get("scen_key") or w_appt.get("scen_key") or "fantasy")
                    eff_lang_rc = str(eff_sess.get("ui_language") or eff_sess.get("language") or "en").strip().lower()[:2] or "en"
                    if npc_id and npc_id != "group" and hasattr(db, "save_phone_message"):
                        try:
                            p_contacts, p_loaded = _ensure_preloaded_contacts()
                            c_row = _resolve_contact_row(
                                session_id,
                                npc_id,
                                preloaded_contacts=p_contacts,
                                preloaded_contacts_loaded=p_loaded,
                            )
                            if c_row and c_row.get("name"):
                                npc_disp = str(c_row["name"])
                            if scenario_has_smartphone(scen_key_rc):
                                msg_npc_id = (c_row.get("npc_id") if c_row else None) or npc_id
                                db.save_phone_message(
                                    session_id=session_id,
                                    contact_npc_id=msg_npc_id,
                                    sender="npc",
                                    message=get_living_world_message(
                                        "storm_deadline_raincheck_dm",
                                        eff_lang_rc,
                                        location=short_loc,
                                    ),
                                    intent="weather_raincheck",
                                )
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            pass
                    flaked_events.append({
                        "commitment_id": c["id"],
                        "status": "cancelled",
                        "weather_raincheck": True,
                        "npc_name": npc_disp,
                        "location": short_loc,
                        "weather_archetype": rain_arch,
                        "directive": (
                            f"[WEATHER RAINCHECK]: Severe weather prevented an outdoor meetup at {short_loc}; "
                            f"{npc_disp} understood completely and cancelled without hard feelings."
                        ),
                    })
                    continue

            p_contacts, p_loaded = _ensure_preloaded_contacts()
            res = flake_commitment(
                session_id,
                c["id"],
                reason="deadline_elapsed",
                current_turn=current_turn,
                preloaded_commitment=c,
                preloaded_contacts=p_contacts,
                preloaded_contacts_loaded=p_loaded,
            )
            if res:
                flaked_events.append(res)
            continue

        # 2.5 Proactive 60-minute lead storm relocation or wilderness raincheck heads-up
        if (
            c_type == "rendezvous"
            and c_status in ("pending", "approaching")
            and (abs_start_min - 60) <= abs_current_min <= abs_end_min
            and not meta.get("storm_relocation_dm_sent")
            and not meta.get("storm_raincheck_headsup_sent")
        ):
            sched_day_p = int(c.get("scheduled_day") or current_day)
            sched_min_p = int(c.get("start_minute") if c.get("start_minute") is not None else current_minute)
            t_loc_p = str(c.get("target_location") or "")
            t_nid_p = str(c.get("target_node_id") or "")
            eff_sess_p = _ensure_sess_meta()
            w_sched_p = _resolve_commitment_weather_and_calendar(
                session_id,
                sched_day_p,
                sched_min_p,
                target_location=t_loc_p,
                target_node_id=t_nid_p,
                include_calendar=False,
                session=eff_sess_p,
            )
            w_now_p = w_sched_p
            if (
                not w_sched_p.get("is_temporal_stasis")
                and w_sched_p.get("is_outdoor_target")
                and not w_sched_p.get("is_extreme_storm")
                and (sched_day_p != int(current_day) or sched_min_p != int(current_minute))
            ):
                w_now_p = _resolve_commitment_weather_and_calendar(
                    session_id,
                    current_day,
                    current_minute,
                    target_location=t_loc_p,
                    target_node_id=t_nid_p,
                    include_calendar=False,
                    session=eff_sess_p,
                )

            if (
                not w_sched_p.get("is_temporal_stasis")
                and not w_now_p.get("is_temporal_stasis")
                and (w_sched_p.get("is_outdoor_target") or w_now_p.get("is_outdoor_target"))
                and (w_sched_p.get("is_extreme_storm") or w_now_p.get("is_extreme_storm"))
            ):
                scen_key_p = str(w_sched_p.get("scen_key") or eff_sess_p.get("scenario") or "fantasy")
                eff_lang_p = str(eff_sess_p.get("ui_language") or eff_sess_p.get("language") or "en").strip().lower()[:2] or "en"
                eff_turn_p = int(
                    current_turn
                    if current_turn > 0
                    else (db.get_effective_session_turn(session_id, sess=eff_sess_p) or 0)
                )
                eval_day_p = sched_day_p if w_sched_p.get("is_extreme_storm") else int(current_day or sched_day_p)
                eval_min_p = sched_min_p if w_sched_p.get("is_extreme_storm") else int(current_minute or sched_min_p)
                storm_arch_p = str(
                    (w_sched_p.get("weather_archetype") if w_sched_p.get("is_extreme_storm") else w_now_p.get("weather_archetype"))
                    or "thunderstorm"
                )
                sh_nid_p, sh_name_p = ("", "")
                if t_nid_p:
                    try:
                        from mechanics.world.presence.npc_schedule import resolve_storm_shelter_for_location

                        sh_nid_p, sh_name_p = resolve_storm_shelter_for_location(
                            int(session_id),
                            t_nid_p,
                            scen_key=scen_key_p,
                            current_day=eval_day_p,
                            current_minute=eval_min_p,
                            same_zone_only=True,
                            seed_key=str(c.get("id") or ""),
                        )
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        sh_nid_p, sh_name_p = "", ""

                npc_id_p = str(c.get("target_entity") or "")
                short_loc_p = (t_loc_p.split("➔")[-1].strip() if "➔" in t_loc_p else t_loc_p) or "our meetup spot"
                npc_disp_p = npc_id_p.replace("_", " ").title() if ("_" in npc_id_p and npc_id_p == npc_id_p.lower()) else npc_id_p
                npc_disp_p = npc_disp_p.strip() or "your companion"
                c_row_p: Optional[Dict[str, Any]] = None
                if npc_id_p and npc_id_p != "group":
                    p_contacts, p_loaded = _ensure_preloaded_contacts()
                    c_row_p = _resolve_contact_row(
                        session_id,
                        npc_id_p,
                        preloaded_contacts=p_contacts,
                        preloaded_contacts_loaded=p_loaded,
                    )
                    if c_row_p and c_row_p.get("name"):
                        npc_disp_p = str(c_row_p["name"])

                has_phone_p = bool(scenario_has_smartphone(scen_key_p))
                msg_npc_id_p = (c_row_p.get("npc_id") if c_row_p else None) or npc_id_p

                if sh_nid_p:
                    sh_disp = sh_name_p or sh_nid_p
                    meta["storm_relocated_node_id"] = sh_nid_p
                    meta["storm_relocated_location"] = sh_disp
                    meta["storm_relocation_dm_sent"] = True
                    meta["storm_relocation_turn"] = eff_turn_p
                    meta["storm_weather_archetype"] = storm_arch_p
                    shelter_note = get_living_world_message(
                        "storm_relocation_note",
                        eff_lang_p,
                        npc=npc_disp_p,
                        location=short_loc_p,
                        shelter=sh_disp,
                    )
                    if has_phone_p and msg_npc_id_p and msg_npc_id_p != "group" and hasattr(db, "save_phone_message"):
                        dm_id = db.save_phone_message(
                            session_id=session_id,
                            contact_npc_id=msg_npc_id_p,
                            sender="npc",
                            message=get_living_world_message(
                                "storm_relocation_dm",
                                eff_lang_p,
                                location=short_loc_p,
                                shelter=sh_disp,
                            ),
                            intent="storm_relocation",
                        )
                        if dm_id:
                            meta["storm_relocation_dm_msg_id"] = int(dm_id)
                    else:
                        meta["storm_shelter_note"] = shelter_note
                    with get_conn() as conn:
                        conn.execute(
                            "UPDATE commitments_ledger SET metadata_json = ? WHERE id = ?",
                            (json.dumps(meta), c["id"]),
                        )
                    if proactive_events_out is not None:
                        proactive_events_out.append({
                            "commitment_id": c["id"],
                            "storm_relocated": True,
                            "shelter_node_id": sh_nid_p,
                            "shelter_location": sh_disp,
                            "npc_name": npc_disp_p,
                            "location": short_loc_p,
                            "directive": shelter_note,
                        })
                else:
                    # Wilderness / no same-zone shelter: keep commitment live until deadline; send 1 deduped heads-up
                    meta["storm_raincheck_headsup_sent"] = True
                    meta["storm_raincheck_headsup_turn"] = eff_turn_p
                    meta["storm_weather_archetype"] = storm_arch_p
                    wild_note = get_living_world_message(
                        "storm_wilderness_note",
                        eff_lang_p,
                        npc=npc_disp_p,
                        location=short_loc_p,
                    )
                    if has_phone_p and msg_npc_id_p and msg_npc_id_p != "group" and hasattr(db, "save_phone_message"):
                        h_dm_id = db.save_phone_message(
                            session_id=session_id,
                            contact_npc_id=msg_npc_id_p,
                            sender="npc",
                            message=get_living_world_message(
                                "storm_wilderness_headsup_dm",
                                eff_lang_p,
                                location=short_loc_p,
                            ),
                            intent="weather_raincheck_headsup",
                        )
                        if h_dm_id:
                            meta["storm_raincheck_headsup_msg_id"] = int(h_dm_id)
                    else:
                        meta["storm_weather_note"] = wild_note
                    with get_conn() as conn:
                        conn.execute(
                            "UPDATE commitments_ledger SET metadata_json = ? WHERE id = ?",
                            (json.dumps(meta), c["id"]),
                        )
                    if proactive_events_out is not None:
                        proactive_events_out.append({
                            "commitment_id": c["id"],
                            "storm_raincheck_headsup": True,
                            "npc_name": npc_disp_p,
                            "location": short_loc_p,
                            "directive": wild_note,
                        })

        # 3. 30-minute reminder for waiting appointments
        if c_status == "pending" and c_type == "rendezvous":
            if not meta.get("reminder_sent") and abs_current_min >= abs_start_min + 30:
                meta["reminder_sent"] = True
                with get_conn() as conn:
                    conn.execute(
                        "UPDATE commitments_ledger SET metadata_json=? WHERE id=?",
                        (json.dumps(meta), c["id"])
                    )
                npc_id = c.get("target_entity", "")
                if npc_id and npc_id != "group" and hasattr(db, "save_phone_message"):
                    eff_sess_r = _ensure_sess_meta()
                    scen_key_r = str(eff_sess_r.get("scenario") or "fantasy")
                    if scenario_has_smartphone(scen_key_r):
                        reloc_loc_r = str(meta.get("storm_relocated_location") or "").strip()
                        if reloc_loc_r:
                            w_rem = _resolve_commitment_weather_and_calendar(
                                session_id,
                                current_day,
                                current_minute,
                                include_calendar=False,
                                session=eff_sess_r,
                            )
                            if w_rem.get("is_temporal_stasis") or not w_rem.get("is_extreme_storm"):
                                reloc_loc_r = ""
                        short_loc = reloc_loc_r or c.get("target_location", "our meetup location")
                        if "➔" in short_loc:
                            short_loc = short_loc.split("➔")[-1].strip()
                        try:
                            p_contacts, p_loaded = _ensure_preloaded_contacts()
                            c_row = _resolve_contact_row(
                                session_id,
                                npc_id,
                                preloaded_contacts=p_contacts,
                                preloaded_contacts_loaded=p_loaded,
                            )
                            msg_npc_id = (c_row.get("npc_id") if c_row else None) or npc_id
                            eff_lang_r = str(
                                eff_sess_r.get("narration_language")
                                or eff_sess_r.get("language")
                                or "en"
                            )
                            db.save_phone_message(
                                session_id=session_id,
                                contact_npc_id=msg_npc_id,
                                sender="npc",
                                message=get_living_world_message(
                                    "appointment_reminder_dm",
                                    eff_lang_r,
                                    location=short_loc,
                                ),
                                intent="reminder"
                            )
                        except Exception:
                            pass

    return flaked_events


check_commitment_deadlines = audit_and_expire_commitments
