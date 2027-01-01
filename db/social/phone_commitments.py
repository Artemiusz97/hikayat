from __future__ import annotations

import db
import json
import sqlite3
import time
from typing import Any, Callable, Optional
from ..core import get_conn, uow_cache_get, uow_cache_set, uow_fast_copy

def _resolve_phone_contact_keys(conn: sqlite3.Connection, session_id: int, contact_npc_id: str) -> tuple[str, list[str]]:
    raw = str(contact_npc_id or "").strip()
    raw_slug = raw.lower().replace(" ", "_")
    try:
        from mechanics.social.relationships.relationship_graph import canonical_person_key
        canon_slug = canonical_person_key(raw)
    except Exception:
        canon_slug = raw_slug

    keys: list[str] = []
    for k in (raw_slug, canon_slug):
        if k and k not in keys:
            keys.append(k)

    if session_id and raw:
        row = conn.execute(
            "SELECT npc_id, name FROM contacts WHERE session_id=? AND (lower(npc_id) IN (?, ?) OR lower(name)=?)",
            (session_id, raw_slug, canon_slug, raw.lower()),
        ).fetchone()
        if row:
            db_npc_id = str(row["npc_id"] or "").strip().lower().replace(" ", "_")
            db_name_slug = str(row["name"] or "").strip().lower().replace(" ", "_")
            for k in (db_npc_id, db_name_slug):
                if k and k not in keys:
                    keys.append(k)
            if db_npc_id:
                return db_npc_id, keys

    return (raw_slug or canon_slug), keys

def save_phone_message(
    session_id: int,
    contact_npc_id: str,
    sender: str,
    message: str,
    intent: str = "chat",
    is_read: Optional[bool] = None,
) -> int:
    now = time.time()
    eff_read = (
        (1 if str(sender or "").strip().lower() in ("player", "you") else 0)
        if is_read is None
        else (1 if is_read else 0)
    )
    with get_conn() as conn:
        primary_key, _ = _resolve_phone_contact_keys(conn, session_id, contact_npc_id)
        cur = conn.execute(
            "INSERT INTO phone_messages (session_id, contact_npc_id, sender, message, intent, timestamp, is_read) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, primary_key, sender, message, intent, now, eff_read)
        )
        if eff_read == 0:
            conn.execute(
                "DELETE FROM phone_notification_acks WHERE session_id = ? AND notif_key = 'unread_dms'",
                (int(session_id),),
            )
        return int(cur.lastrowid or 0)

def get_phone_messages_page(
    session_id: int,
    contact_npc_id: str,
    limit: int = 30,
    before_id: int | None = None,
) -> dict[str, Any]:
    """Return one cursor-paginated slice of phone DMs ordered oldest-to-newest (`id ASC`)."""
    safe_limit = max(1, min(200, int(limit if limit is not None else 30)))
    with get_conn() as conn:
        _, keys = _resolve_phone_contact_keys(conn, session_id, contact_npc_id)
        if not keys:
            return {"messages": [], "has_more": False, "next_before_id": None}
        placeholders = ",".join("?" for _ in keys)
        sql = (
            f"SELECT * FROM phone_messages "
            f"WHERE session_id=? AND contact_npc_id IN ({placeholders})"
        )
        params: list[Any] = [session_id, *keys]
        if before_id is not None:
            sql += " AND id < ?"
            params.append(int(before_id))
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(safe_limit + 1)
        rows = conn.execute(sql, tuple(params)).fetchall()
    has_more = len(rows) > safe_limit
    page = [dict(r) for r in rows[:safe_limit]]
    page.reverse()
    return {
        "messages": page,
        "has_more": has_more,
        "next_before_id": page[0]["id"] if has_more and page else None,
    }


def get_phone_messages(
    session_id: int,
    contact_npc_id: str,
    limit: int = 15,
    before_id: int | None = None,
) -> list[dict]:
    """Return phone DMs for a contact ordered oldest-to-newest."""
    return get_phone_messages_page(
        session_id,
        contact_npc_id,
        limit=limit,
        before_id=before_id,
    )["messages"]


def get_recent_incoming_phone_messages(session_id: int, limit: int = 10) -> list[dict]:
    """Return recent non-player phone messages for a session ordered newest-first."""
    if not session_id:
        return []
    safe_limit = max(1, min(100, int(limit or 10)))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, session_id, contact_npc_id, sender, message, intent, timestamp, is_read
               FROM phone_messages
               WHERE session_id=? AND LOWER(COALESCE(sender, '')) NOT IN ('player', 'you')
               ORDER BY id DESC
               LIMIT ?""",
            (session_id, safe_limit),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_phone_messages_read(
    session_id: int,
    contact_npc_id: str | None = None,
    *,
    max_id: int | None = None,
) -> int:
    """Marks non-player phone messages as read for one contact (or the entire session when None)."""
    if not session_id:
        return 0
    if max_id is not None and (isinstance(max_id, bool) or int(max_id) <= 0):
        return 0
    bound_id = int(max_id) if max_id is not None else None
    with get_conn() as conn:
        if contact_npc_id:
            _, keys = _resolve_phone_contact_keys(conn, session_id, contact_npc_id)
            if not keys:
                return 0
            placeholders = ",".join("?" for _ in keys)
            params: list[object] = [session_id, *keys]
            cursor_clause = ""
            if bound_id is not None:
                cursor_clause = " AND id <= ?"
                params.append(bound_id)
            cur = conn.execute(
                f"""UPDATE phone_messages
                    SET is_read = 1
                    WHERE session_id = ? AND is_read = 0
                      AND contact_npc_id IN ({placeholders}){cursor_clause}""",
                tuple(params),
            )
            if cur.rowcount:
                conn.execute(
                    "DELETE FROM phone_notification_acks WHERE session_id = ? AND notif_key = 'unread_dms'",
                    (int(session_id),),
                )
            return int(cur.rowcount or 0)
        if bound_id is not None:
            cur = conn.execute(
                "UPDATE phone_messages SET is_read = 1 WHERE session_id = ? AND is_read = 0 AND id <= ?",
                (session_id, bound_id),
            )
        else:
            cur = conn.execute(
                "UPDATE phone_messages SET is_read = 1 WHERE session_id = ? AND is_read = 0",
                (session_id,),
            )
        if cur.rowcount:
            conn.execute(
                "DELETE FROM phone_notification_acks WHERE session_id = ? AND notif_key = 'unread_dms'",
                (int(session_id),),
            )
        return int(cur.rowcount or 0)


def get_unread_dm_counts(session_id: int) -> dict[str, int]:
    """Returns unread incoming DM counts grouped by normalized contact_npc_id."""
    if not session_id:
        return {}
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT contact_npc_id, COUNT(*) AS cnt
               FROM phone_messages
               WHERE session_id = ?
                 AND is_read = 0
                 AND LOWER(COALESCE(sender, '')) NOT IN ('player', 'you')
               GROUP BY contact_npc_id""",
            (session_id,),
        ).fetchall()
    return {
        str(r["contact_npc_id"] or "").strip().lower(): int(r["cnt"] or 0)
        for r in rows
        if r["contact_npc_id"] and int(r["cnt"] or 0) > 0
    }

def update_contact_in_person_timestamp(session_id: int, npc_name_or_id: str | dict, ts: float = None) -> None:
    """Updates the last_in_person_ts timestamp in contact basic_info to mark recent phone messages as acknowledged in person."""
    if not session_id or not npc_name_or_id:
        return
    if isinstance(npc_name_or_id, dict):
        npc_name_or_id = npc_name_or_id.get("name") or npc_name_or_id.get("npc_id") or ""
    npc_str = str(npc_name_or_id).strip()
    if not npc_str:
        return
    if ts is None:
        ts = time.time()
    clean_id = npc_str.lower().replace(" ", "_")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, basic_info_json FROM contacts WHERE session_id=? AND (npc_id=? OR lower(name)=?)",
            (session_id, clean_id, npc_str.lower())
        ).fetchone()
        if row:
            cid = row["id"]
            try:
                binfo = json.loads(row["basic_info_json"] or "{}")
            except Exception:
                binfo = {}
            binfo["last_in_person_ts"] = ts
            conn.execute(
                "UPDATE contacts SET basic_info_json=? WHERE id=?",
                (json.dumps(binfo), cid)
            )

def save_gossip_feed(session_id: int, posts: list[dict]) -> list[int]:
    now = time.time()
    inserted_ids: list[int] = []
    with get_conn() as conn:
        existing_ids: set[int] = set()
        candidate_int_ids: list[int] = []
        for p in posts:
            raw_id = p.get("id") if isinstance(p, dict) else None
            if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id > 0:
                candidate_int_ids.append(raw_id)
        if candidate_int_ids:
            ph = ",".join("?" for _ in candidate_int_ids)
            rows = conn.execute(
                f"SELECT id FROM phone_gossip_feed WHERE session_id = ? AND id IN ({ph})",
                (session_id, *candidate_int_ids),
            ).fetchall()
            existing_ids = {int(r["id"]) for r in rows}

        for p in posts:
            if not isinstance(p, dict):
                continue
            raw_id = p.get("id")
            if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id in existing_ids:
                continue
            cur = conn.execute(
                """INSERT INTO phone_gossip_feed (session_id, author_name, author_handle, content, tag, clue_hook, time_ago, created_at, is_read)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    p.get("author_name", "Anonymous"),
                    p.get("author_handle", "@anon"),
                    p.get("content", ""),
                    p.get("tag", ""),
                    p.get("clue_hook", ""),
                    p.get("time_ago", "Just now"),
                    now,
                    1 if p.get("is_read") else 0,
                )
            )
            if cur.lastrowid:
                inserted_ids.append(int(cur.lastrowid))
                if not p.get("is_read"):
                    conn.execute(
                        "DELETE FROM phone_notification_acks WHERE session_id = ? AND notif_key = 'feed'",
                        (int(session_id),),
                    )
    return inserted_ids


def delete_phone_gossip_posts_by_ids(session_id: int, post_ids: list[int]) -> int:
    """Deletes specific gossip feed rows by primary key within one session."""
    clean_ids = [int(i) for i in (post_ids or []) if isinstance(i, (int, str)) and str(i).isdigit() and int(i) > 0]
    if not session_id or not clean_ids:
        return 0
    with get_conn() as conn:
        ph = ",".join("?" for _ in clean_ids)
        cur = conn.execute(
            f"DELETE FROM phone_gossip_feed WHERE session_id = ? AND id IN ({ph})",
            (session_id, *clean_ids),
        )
        return int(cur.rowcount or 0)


def mark_gossip_feed_read(session_id: int, *, max_id: int | None = None) -> int:
    """Marks PeerPulse gossip posts in a session as read (optionally bounded by max_id)."""
    if not session_id:
        return 0
    if max_id is not None and (isinstance(max_id, bool) or int(max_id) <= 0):
        return 0
    bound_id = int(max_id) if max_id is not None else None
    with get_conn() as conn:
        if bound_id is not None:
            cur = conn.execute(
                "UPDATE phone_gossip_feed SET is_read = 1 WHERE session_id = ? AND is_read = 0 AND id <= ?",
                (session_id, bound_id),
            )
        else:
            cur = conn.execute(
                "UPDATE phone_gossip_feed SET is_read = 1 WHERE session_id = ? AND is_read = 0",
                (session_id,),
            )
        if cur.rowcount:
            conn.execute(
                "DELETE FROM phone_notification_acks WHERE session_id = ? AND notif_key = 'feed'",
                (int(session_id),),
            )
        return int(cur.rowcount or 0)


def get_latest_unread_gossip_cursor(session_id: int) -> int:
    """Returns MAX(id) among unread PeerPulse gossip posts in a session, or 0."""
    if not session_id:
        return 0
    with get_conn() as conn:
        row = conn.execute(
            "SELECT MAX(id) AS max_id FROM phone_gossip_feed WHERE session_id = ? AND is_read = 0",
            (session_id,),
        ).fetchone()
    return int(row["max_id"] or 0) if row else 0


def get_latest_unread_dm_cursor(session_id: int) -> int:
    """Returns MAX(id) among unread incoming phone DMs in a session, or 0."""
    if not session_id:
        return 0
    with get_conn() as conn:
        row = conn.execute(
            """SELECT MAX(id) AS max_id
               FROM phone_messages
               WHERE session_id = ?
                 AND is_read = 0
                 AND LOWER(COALESCE(sender, '')) NOT IN ('player', 'you')""",
            (session_id,),
        ).fetchone()
    return int(row["max_id"] or 0) if row else 0


def get_unread_gossip_count(session_id: int) -> int:
    """Returns count of unread PeerPulse gossip posts in a session."""
    if not session_id:
        return 0
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM phone_gossip_feed WHERE session_id = ? AND is_read = 0",
            (session_id,),
        ).fetchone()
    return int(row["cnt"] or 0) if row else 0


def get_phone_notification_acks(session_id: int) -> dict[str, str]:
    """Returns `{notif_key: ack_signature}` for dismissed/seen home notifications."""
    if not session_id:
        return {}
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT notif_key, ack_signature FROM phone_notification_acks WHERE session_id = ?",
            (session_id,),
        ).fetchall()
    return {str(r["notif_key"]): str(r["ack_signature"] or "") for r in rows if r["notif_key"]}


def upsert_phone_notification_ack(
    session_id: int,
    notif_key: str,
    ack_signature: str,
    updated_turn: int = 0,
) -> None:
    """Persists a home notification acknowledgement signature for a session."""
    key = str(notif_key or "").strip()[:120]
    if not session_id or not key:
        return
    sig = str(ack_signature or "").strip()[:4096]
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO phone_notification_acks (session_id, notif_key, ack_signature, updated_turn, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(session_id, notif_key) DO UPDATE SET
                   ack_signature = excluded.ack_signature,
                   updated_turn = excluded.updated_turn,
                   updated_at = excluded.updated_at""",
            (int(session_id), key, sig, int(updated_turn or 0), now),
        )

def _hydrate_gossip_row(r: sqlite3.Row | dict) -> dict:
    d = dict(r)
    if str(d.get("tag") or "").strip() == "#VerifiedLead":
        d["is_lead"] = True
    return d


def get_gossip_feed_page(
    session_id: int,
    limit: int = 30,
    before_id: int | None = None,
    row_filter: Callable[[dict], bool] | None = None,
) -> dict[str, Any]:
    """Return one cursor-paginated slice of gossip feed posts ordered newest-first (`id DESC`)."""
    safe_limit = max(1, min(200, int(limit if limit is not None else 30)))
    if row_filter is None:
        with get_conn() as conn:
            sql = "SELECT * FROM phone_gossip_feed WHERE session_id=?"
            params: list[Any] = [session_id]
            if before_id is not None:
                sql += " AND id < ?"
                params.append(int(before_id))
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(safe_limit + 1)
            rows = conn.execute(sql, tuple(params)).fetchall()
        has_more = len(rows) > safe_limit
        page = [_hydrate_gossip_row(r) for r in rows[:safe_limit]]
        return {
            "posts": page,
            "has_more": has_more,
            "next_before_id": page[-1]["id"] if has_more and page else None,
        }

    batch_size = max(safe_limit + 1, 40)
    max_batches = 25
    cursor_id: int | None = int(before_id) if before_id is not None else None
    accepted: list[dict] = []
    exhausted = False
    with get_conn() as conn:
        for _ in range(max_batches):
            sql = "SELECT * FROM phone_gossip_feed WHERE session_id=?"
            params_list: list[Any] = [session_id]
            if cursor_id is not None:
                sql += " AND id < ?"
                params_list.append(cursor_id)
            sql += " ORDER BY id DESC LIMIT ?"
            params_list.append(batch_size)
            batch = conn.execute(sql, tuple(params_list)).fetchall()
            if not batch:
                exhausted = True
                break
            for r in batch:
                row_dict = _hydrate_gossip_row(r)
                if row_filter(row_dict):
                    accepted.append(row_dict)
                    if len(accepted) > safe_limit:
                        break
            if len(accepted) > safe_limit:
                break
            cursor_id = int(batch[-1]["id"])
            if len(batch) < batch_size:
                exhausted = True
                break

    if len(accepted) > safe_limit:
        page = accepted[:safe_limit]
        has_more = True
        next_before_id = page[-1]["id"]
    elif exhausted:
        page = accepted
        has_more = False
        next_before_id = None
    else:
        page = accepted
        has_more = cursor_id is not None
        next_before_id = cursor_id if has_more else None
    return {
        "posts": page,
        "has_more": has_more,
        "next_before_id": next_before_id,
    }


def get_gossip_feed(
    session_id: int,
    limit: int = 10,
    before_id: int | None = None,
) -> list[dict]:
    """Return recent gossip feed posts ordered newest-first (`id DESC`)."""
    return get_gossip_feed_page(
        session_id,
        limit=limit,
        before_id=before_id,
    )["posts"]

def _commitment_row_to_appointment_dict(r: sqlite3.Row | dict) -> dict:
    """Projects a normalized commitments_ledger row into the phone appointment dict view."""
    d = dict(r)
    try:
        participants = json.loads(d.get("participants_json") or "[]")
    except Exception:
        participants = []
    try:
        meta = json.loads(d.get("metadata_json") or "{}")
    except Exception:
        meta = {}

    npc_id = ""
    npc_name = ""
    for p in participants:
        if not isinstance(p, dict):
            continue
        pk = str(p.get("npc_id") or p.get("person_key") or "").strip()
        if pk and pk.lower() != "player" and not pk.lower().startswith("player:"):
            npc_id = pk.lower().replace(" ", "_")
            npc_name = str(p.get("name") or pk.replace("_", " ").title()).strip()
            break
    if not npc_id:
        tgt = str(d.get("target_entity") or "").strip()
        src = str(d.get("source_entity") or "").strip()
        cand = tgt if (tgt and tgt.lower() != "player") else src
        npc_id = cand.lower().replace(" ", "_")
        npc_name = cand.replace("_", " ").title()

    s_day = max(1, int(d.get("scheduled_day") or 1))
    s_min = max(0, int(d.get("start_minute") or 0))
    e_min = max(0, int(d.get("end_minute") if d.get("end_minute") is not None else 1439))
    raw_end_day = d.get("end_day")
    if raw_end_day is not None:
        e_day = max(s_day, int(raw_end_day))
    else:
        e_day = s_day + 1 if e_min < s_min else s_day

    created_min = (s_day - 1) * 1440 + s_min
    expiry_min = (e_day - 1) * 1440 + e_min

    raw_status = str(d.get("status") or "pending").strip().lower()
    if raw_status == "fulfilled":
        mapped_status = "completed"
    elif raw_status in ("flaked", "broken", "expired"):
        mapped_status = "stood_up"
    elif raw_status in ("arrived", "in_progress"):
        mapped_status = "arrived"
    elif raw_status == "cancelled":
        mapped_status = "cancelled"
    else:
        mapped_status = "pending"

    return {
        "id": d.get("id"),
        "commitment_id": d.get("id"),
        "session_id": d.get("session_id"),
        "npc_id": npc_id,
        "npc_name": npc_name,
        "rendezvous_location": d.get("target_location") or "",
        "target_node_id": d.get("target_node_id") or "",
        "topic": d.get("description") or d.get("title") or "",
        "is_confidential": 1 if d.get("is_confidential") else 0,
        "origin": d.get("origin") or "phone",
        "created_minute": created_min,
        "expiry_minute": expiry_min,
        "reminder_sent": 1 if meta.get("reminder_sent") else 0,
        "status": mapped_status,
        "ledger_status": raw_status,
        "scheduled_day": s_day,
        "end_day": e_day,
        "start_minute": s_min,
        "end_minute": e_min,
        "created_at": d.get("created_at") or 0.0,
    }

def save_phone_appointment(
    session_id: int,
    npc_id: str,
    npc_name: str,
    rendezvous_location: str,
    topic: str = "",
    is_confidential: bool = False,
    origin: str = "phone",
    created_minute: int = 0,
    expiry_minute: int = 0,
    expiry_minutes: int = 0,
    target_node_id: str = "",
) -> bool:
    """Upserts a pending meetup appointment into commitments_ledger. Returns True if saved."""
    if not rendezvous_location or not npc_id:
        return False
    clean_npc_id = npc_id.strip().lower().replace(" ", "_")
    now = time.time()
    if created_minute == 0 and session_id:
        try:
            curr_day, curr_min, _ = db.get_session_time(session_id)
            created_minute = max(0, curr_day - 1) * 1440 + curr_min
        except Exception:
            pass
    if not expiry_minute and expiry_minutes > 0 and created_minute >= 0:
        expiry_minute = created_minute + int(expiry_minutes)
    elif not expiry_minute and created_minute:
        expiry_minute = created_minute + 45

    day_val = (created_minute // 1440) + 1 if created_minute > 0 else 1
    start_m = created_minute % 1440 if created_minute > 0 else 0
    end_day_val = (expiry_minute // 1440) + 1 if expiry_minute > 0 else day_val
    end_m = expiry_minute % 1440 if expiry_minute > 0 else (min(1439, start_m + 45) if created_minute > 0 else 1439)
    if end_day_val < day_val:
        end_day_val = day_val

    try:
        from mechanics.social.relationships.relationship_graph import canonical_person_key
        canon_npc_id = canonical_person_key(npc_id)
    except Exception:
        canon_npc_id = clean_npc_id

    with get_conn() as conn:
        # Supersede any prior pending/approaching 1-on-1 rendezvous with this exact NPC (e.g. meetup relocation)
        conn.execute(
            """UPDATE commitments_ledger
               SET status = 'cancelled', updated_at = ?
               WHERE session_id = ? AND commitment_type = 'rendezvous'
                 AND status IN ('pending', 'approaching')
                 AND (lower(target_entity) IN (?, ?) OR lower(source_entity) IN (?, ?))""",
            (now, session_id, clean_npc_id, canon_npc_id, clean_npc_id, canon_npc_id)
        )
        from mechanics.system.commitments_engine import create_rendezvous
        created = create_rendezvous(
            session_id=session_id,
            organizer="player",
            participants=[{"npc_id": clean_npc_id, "name": npc_name.strip()}],
            location=rendezvous_location.strip(),
            day=day_val,
            end_day=end_day_val,
            start_minute=start_m,
            end_minute=end_m,
            title=f"Meetup with {npc_name.strip()}",
            description=topic.strip() or f"Meet at {rendezvous_location.strip()}",
            origin=origin,
            node_id=target_node_id or None,
            is_confidential=is_confidential,
            conn=conn,
        )
        return bool(created)

def save_rendezvous_appointment(
    session_id: int,
    npc_id: str,
    npc_name: str,
    rendezvous_location: str,
    topic: str = "",
    is_confidential: bool = True,
    created_minute: int = 0,
    expiry_minute: int = 0,
    expiry_minutes: int = 0,
    target_node_id: str = "",
) -> bool:
    """Specialized helper for in-person dialogue rendezvous appointments."""
    return save_phone_appointment(
        session_id=session_id,
        npc_id=npc_id,
        npc_name=npc_name,
        rendezvous_location=rendezvous_location,
        topic=topic,
        is_confidential=is_confidential,
        origin="dialogue",
        created_minute=created_minute,
        expiry_minute=expiry_minute,
        expiry_minutes=expiry_minutes,
        target_node_id=target_node_id,
    )

def get_all_session_commitments(
    session_id: int,
    conn: Optional[sqlite3.Connection] = None,
) -> list[dict[str, Any]]:
    """Canonical UoW-cached loader for all commitments_ledger rows in `session_id`."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_commitments_ledger", sid)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: sqlite3.Connection) -> list[dict[str, Any]]:
        rows = c.execute(
            "SELECT * FROM commitments_ledger WHERE session_id = ? ORDER BY id ASC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, res, conn=c, copy_value=True)
        return res

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def _get_all_session_rendezvous_rows(session_id: int) -> list[tuple[str, dict]]:
    """Loads and UoW-caches all rendezvous commitment rows for `session_id` in creation order."""
    if not session_id:
        return []
    cache_key = ("phone_rendezvous_all", int(session_id))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    raw_rows = get_all_session_commitments(session_id)
    rendezvous_rows = [
        r for r in raw_rows if str(r.get("commitment_type") or "") == "rendezvous"
    ]
    rendezvous_rows.sort(key=lambda r: (float(r.get("created_at") or 0.0), int(r.get("id") or 0)))
    pairs = [
        (str(r.get("status") or "pending").strip().lower(), _commitment_row_to_appointment_dict(r))
        for r in rendezvous_rows
    ]
    uow_cache_set(cache_key, pairs, copy_value=True)
    return pairs


def get_phone_appointments(session_id: int, status: str = "pending") -> list[dict]:
    """Returns all rendezvous appointments for a session matching the requested status."""
    st_clean = str(status or "pending").strip().lower()
    if st_clean == "completed":
        ledger_statuses = ("fulfilled",)
    elif st_clean in ("stood_up", "flaked", "missed"):
        ledger_statuses = ("flaked", "broken", "expired")
    elif st_clean == "arrived":
        ledger_statuses = ("arrived", "in_progress")
    elif st_clean == "cancelled":
        ledger_statuses = ("cancelled",)
    else:
        ledger_statuses = ("pending", "approaching")

    allowed = set(ledger_statuses)
    pairs = _get_all_session_rendezvous_rows(session_id)
    return [uow_fast_copy(appt) for raw_st, appt in pairs if raw_st in allowed]


def get_active_rendezvous_appointments(session_id: int) -> list[dict]:
    """Returns all active rendezvous appointments (pending, approaching, arrived, in_progress) for a session."""
    allowed = {"pending", "approaching", "arrived", "in_progress"}
    pairs = _get_all_session_rendezvous_rows(session_id)
    return [uow_fast_copy(appt) for raw_st, appt in pairs if raw_st in allowed]

def update_phone_appointment_status(session_id: int, npc_id: str, status: str):
    """Updates a meetup appointment status in commitments_ledger."""
    clean_npc_id = npc_id.strip().lower().replace(" ", "_")
    ledger_status = str(status or "").strip().lower()
    if ledger_status == "stood_up":
        ledger_status = "flaked"
    elif ledger_status == "completed":
        ledger_status = "fulfilled"
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            """UPDATE commitments_ledger
               SET status=?, updated_at=?
               WHERE session_id=? AND commitment_type='rendezvous'
                 AND (lower(target_entity)=? OR lower(source_entity)=? OR lower(participants_json) LIKE ?)
                 AND status IN ('pending', 'approaching', 'arrived', 'in_progress', 'active')""",
            (ledger_status, now, session_id, clean_npc_id, clean_npc_id, f"%{clean_npc_id}%")
        )

def get_due_reminder_appointments(session_id: int, current_minute: int) -> list[dict]:
    """Finds pending rendezvous appointments waiting >= 30 minutes without a reminder sent."""
    if not current_minute or current_minute <= 0:
        return []
    pairs = _get_all_session_rendezvous_rows(session_id)
    due = []
    for raw_st, appt in pairs:
        if raw_st not in ("pending", "approaching"):
            continue
        if appt.get("reminder_sent"):
            continue
        c_min = appt.get("created_minute", 0)
        if c_min > 0 and (current_minute - c_min) >= 30:
            due.append(uow_fast_copy(appt))
    return due

def expire_overdue_appointments(session_id: int, current_minute: int) -> list[dict]:
    """Delegates overdue rendezvous expiration to commitments_ledger using monotonic absolute minutes."""
    if not current_minute or current_minute <= 0:
        return []
    curr_day = (int(current_minute) // 1440) + 1
    curr_min_of_day = int(current_minute) % 1440
    from mechanics.system.commitments_engine import flake_commitment
    expired_appts = []
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM commitments_ledger
               WHERE session_id=? AND commitment_type='rendezvous'
                 AND status IN ('pending', 'approaching')""",
            (session_id,)
        ).fetchall()
        overdue_rows = []
        for r in rows:
            appt = _commitment_row_to_appointment_dict(r)
            exp_min = appt.get("expiry_minute", 0)
            if exp_min > 0 and int(current_minute) >= exp_min:
                overdue_rows.append((r["id"], appt))

    for cid, appt in overdue_rows:
        flake_commitment(
            session_id,
            cid,
            flaked_entity="player",
            reason="deadline_elapsed",
        )
        appt["status"] = "stood_up"
        appt["ledger_status"] = "flaked"
        expired_appts.append(appt)
    return expired_appts

def get_phone_daily_limits(session_id: int, npc_id: str, current_day: int) -> dict:
    """Returns structured daily action allowances, usage counts, and status for a contact on current_day."""
    clean_npc_id = str(npc_id).strip().lower().replace(" ", "_")
    raw_npc_low = str(npc_id).strip().lower()
    limits = {
        "chat": {"used": 0, "max": 3, "locked": False, "over_limit_count": 0},
        "flirt": {"used": 0, "max": 3, "locked": False, "history": [], "last_outcome": "", "over_limit_count": 0},
        "meetup": {"used": 0, "max": 1, "locked": False, "status": "available", "relocations_left": 0, "relocations_used": 0, "last_outcome": "", "over_limit_count": 0},
        "photo": {"used": 0, "max": 3, "locked": False, "over_limit_count": 0},
        "spicy": {"used": 0, "max": 3, "locked": False, "over_limit_count": 0},
        "rumor": {"used": 0, "max": 1, "locked": False, "over_limit_count": 0},
    }
    with get_conn() as conn:
        c_row = conn.execute(
            """SELECT relationship_score FROM contacts
               WHERE session_id=? AND (lower(npc_id)=? OR lower(name)=? OR lower(name)=?)
               ORDER BY relationship_score DESC LIMIT 1""",
            (session_id, clean_npc_id, raw_npc_low, clean_npc_id.replace("_", " ")),
        ).fetchone()
        contact_score = int(c_row["relationship_score"] or 0) if c_row else 0
        max_chat = 5 if contact_score >= 100 else 3
        limits["chat"]["max"] = max_chat

        # Check active rendezvous commitments for this NPC
        appt_row = conn.execute(
            """SELECT target_location AS rendezvous_location, status FROM commitments_ledger
               WHERE session_id=? AND commitment_type='rendezvous'
                 AND status IN ('pending', 'approaching')
                 AND (lower(target_entity)=? OR lower(source_entity)=? OR lower(participants_json) LIKE ?)
               ORDER BY id DESC LIMIT 1""",
            (session_id, clean_npc_id, clean_npc_id, f"%{clean_npc_id}%")
        ).fetchone()
        has_active_appt = bool(appt_row)

        rows = conn.execute(
            "SELECT intent, attempt_count, success_count, over_limit_count, last_outcome, metadata_json "
            "FROM phone_daily_interactions WHERE session_id=? AND npc_id=? AND current_day=?",
            (session_id, clean_npc_id, int(current_day))
        ).fetchall()

        for r in rows:
            intent = r["intent"]
            used = int(r["attempt_count"] or 0)
            over_limit = int(r["over_limit_count"] or 0)
            outcome = r["last_outcome"] or ""
            meta = {}
            if r["metadata_json"]:
                try:
                    meta = json.loads(r["metadata_json"])
                except Exception:
                    meta = {}

            if intent == "flirt":
                limits["flirt"]["used"] = used
                limits["flirt"]["locked"] = used >= 3
                limits["flirt"]["history"] = meta.get("history", [])
                limits["flirt"]["last_outcome"] = outcome
                limits["flirt"]["over_limit_count"] = over_limit
            elif intent == "meetup":
                limits["meetup"]["used"] = used
                relocations_used = meta.get("relocations_used", 0)
                limits["meetup"]["relocations_used"] = relocations_used
                if has_active_appt:
                    limits["meetup"]["status"] = "accepted"
                    limits["meetup"]["relocations_left"] = max(0, 2 - relocations_used)
                    limits["meetup"]["locked"] = relocations_used >= 2
                    limits["meetup"]["rendezvous_location"] = appt_row["rendezvous_location"]
                else:
                    limits["meetup"]["status"] = "failed" if used >= 1 else "available"
                    limits["meetup"]["relocations_left"] = 0
                    limits["meetup"]["locked"] = used >= 1
                limits["meetup"]["last_outcome"] = outcome
                limits["meetup"]["over_limit_count"] = over_limit
            elif intent in ("photo", "photo_ask", "photo_send"):
                limits["photo"]["used"] += used
                limits["photo"]["over_limit_count"] = limits["photo"].get("over_limit_count", 0) + over_limit
            elif intent in ("spicy", "spicy_ask", "spicy_send", "nsfw_photo", "nsfw_video"):
                limits["spicy"]["used"] += used
                limits["spicy"]["over_limit_count"] = limits["spicy"].get("over_limit_count", 0) + over_limit
            elif intent in ("rumor", "intel_rumor", "intel"):
                limits["rumor"]["used"] += used
                limits["rumor"]["locked"] = limits["rumor"]["used"] >= 1
                limits["rumor"]["over_limit_count"] += over_limit
            elif intent in ("chat", "custom"):
                limits["chat"]["used"] += used
                limits["chat"]["over_limit_count"] += over_limit

        limits["chat"]["locked"] = limits["chat"]["used"] >= limits["chat"]["max"]
        limits["photo"]["locked"] = limits["photo"]["used"] >= 3
        limits["spicy"]["locked"] = limits["spicy"]["used"] >= 3
        limits["flirt"]["locked"] = limits["flirt"]["used"] >= 3
        limits["rumor"]["locked"] = limits["rumor"]["used"] >= 1

        if has_active_appt and limits["meetup"]["status"] != "accepted":
            limits["meetup"]["status"] = "accepted"
            relocations_used = limits["meetup"].get("relocations_used", 0)
            limits["meetup"]["relocations_left"] = max(0, 2 - relocations_used)
            limits["meetup"]["locked"] = relocations_used >= 2
            limits["meetup"]["rendezvous_location"] = appt_row["rendezvous_location"]

    return limits

def record_phone_daily_interaction(session_id: int, npc_id: str, current_day: int, intent: str, outcome: str, metadata: dict = None, is_over_limit: bool = False) -> dict:
    """Atomically records or updates a daily interaction attempt."""
    clean_npc_id = str(npc_id).strip().lower().replace(" ", "_")
    norm_intent = intent
    if intent in ("photo_ask", "photo_send"):
        norm_intent = "photo"
    elif intent in ("spicy_ask", "spicy_send", "nsfw_photo", "nsfw_video"):
        norm_intent = "spicy"
    elif intent in ("intel_rumor", "intel"):
        norm_intent = "rumor"
    elif intent in ("chat", "custom"):
        norm_intent = "chat"

    with get_conn() as conn:
        row = conn.execute(
            "SELECT attempt_count, success_count, over_limit_count, metadata_json FROM phone_daily_interactions "
            "WHERE session_id=? AND npc_id=? AND current_day=? AND intent=?",
            (session_id, clean_npc_id, int(current_day), norm_intent)
        ).fetchone()

        now = time.time()
        succeeded = outcome in ("success", "crit_success")

        if row:
            curr_attempts = int(row["attempt_count"] or 0)
            curr_successes = int(row["success_count"] or 0)
            curr_over = int(row["over_limit_count"] or 0)
            existing_meta = {}
            if row["metadata_json"]:
                try:
                    existing_meta = json.loads(row["metadata_json"])
                except Exception:
                    existing_meta = {}

            if is_over_limit:
                new_over = curr_over + 1
                new_attempts = curr_attempts
                new_successes = curr_successes
            else:
                new_over = curr_over
                new_attempts = curr_attempts + 1
                new_successes = curr_successes + (1 if succeeded else 0)

            if metadata:
                existing_meta.update(metadata)

            conn.execute(
                """UPDATE phone_daily_interactions
                   SET attempt_count=?, success_count=?, over_limit_count=?, last_outcome=?, metadata_json=?, updated_at=?
                   WHERE session_id=? AND npc_id=? AND current_day=? AND intent=?""",
                (new_attempts, new_successes, new_over, outcome, json.dumps(existing_meta), now,
                 session_id, clean_npc_id, int(current_day), norm_intent)
            )
        else:
            new_attempts = 0 if is_over_limit else 1
            new_successes = 1 if (succeeded and not is_over_limit) else 0
            new_over = 1 if is_over_limit else 0
            meta_json = json.dumps(metadata or {})
            conn.execute(
                """INSERT INTO phone_daily_interactions
                   (session_id, npc_id, current_day, intent, attempt_count, success_count, over_limit_count, last_outcome, metadata_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (session_id, clean_npc_id, int(current_day), norm_intent, new_attempts, new_successes, new_over, outcome, meta_json, now)
            )

    return get_phone_daily_limits(session_id, clean_npc_id, current_day)
