from __future__ import annotations
"""
db/sessions/memory.py — Long-Term Memory CRUD Layer
==========================================
Provides persistence for the Hierarchical Memory Engine:
  - commitments_ledger: active promises, pacts, secrets, debts between player and NPCs.
  - session_digests / sessions.chapter_digest_json: episodic arc summaries (Tier 2 Memory).
"""
import json
import logging
import re
import threading
import time
from typing import Callable

from ..core import ReadUnitOfWork, UnitOfWork, get_conn, uow_cache_get, uow_cache_set, uow_fast_copy

log = logging.getLogger("hikayat.db.memory")

# ---------------------------------------------------------------------------
# Commitments Ledger
# ---------------------------------------------------------------------------

VALID_COMMITMENT_TYPES = frozenset({"promise", "secret", "debt", "pact", "threat"})


def add_commitment(
    session_id: int,
    source_entity: str,
    target_entity: str,
    commitment_type: str,
    description: str,
    turn_number: int = 0,
    metadata: dict | None = None,
) -> dict:
    """Record a new commitment (promise, pact, secret, etc.) between entities.

    Returns the newly inserted row as a dict, or {} on validation failure.
    """
    if not description or not description.strip():
        return {}
    
    # Delegate to commitments_engine for full unified schema population
    try:
        from mechanics.system.commitments_engine import create_promise
        merged_meta = dict(metadata or {})
        if target_entity and target_entity.strip():
            merged_meta.setdefault("raw_target_entity", target_entity.strip())
        res = create_promise(
            session_id=session_id,
            promiser=source_entity or "player",
            promisee=target_entity or "player",
            description=description.strip(),
            commitment_type=commitment_type or "promise",
            scheduled_day=merged_meta.get("scheduled_day"),
            start_minute=merged_meta.get("start_minute"),
            title=str(merged_meta.get("title") or ""),
            turn_created=turn_number,
            metadata=merged_meta,
        )
        if res:
            if merged_meta.get("raw_target_entity"):
                res["target_entity"] = merged_meta["raw_target_entity"]
            return res
    except Exception as exc:
        log.warning("add_commitment create_promise delegation failed: %s", exc)

    commitment_type = commitment_type.lower().strip()
    if commitment_type not in VALID_COMMITMENT_TYPES:
        commitment_type = "promise"

    now = time.time()
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO commitments_ledger
               (session_id, source_entity, target_entity, commitment_type,
                description, status, turn_created, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)""",
            (
                session_id,
                (source_entity or "player").strip(),
                (target_entity or "player").strip(),
                commitment_type,
                description.strip(),
                turn_number,
                now,
                now,
            ),
        )
        row_id = cur.lastrowid
    return get_commitment(session_id, row_id)


def _hydrate_memory_commitment_row(row_dict: dict) -> dict:
    if not row_dict:
        return {}
    meta_raw = row_dict.get("metadata_json")
    if meta_raw:
        try:
            meta = json.loads(meta_raw) if isinstance(meta_raw, str) else meta_raw
            if isinstance(meta, dict) and meta.get("raw_target_entity"):
                row_dict["target_entity"] = meta["raw_target_entity"]
        except Exception:
            pass
    return row_dict


def get_commitment(session_id: int, commitment_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM commitments_ledger WHERE id=? AND session_id=?",
            (commitment_id, session_id),
        ).fetchone()
    return _hydrate_memory_commitment_row(dict(row)) if row else {}


def _filter_memory_commitments_slice(
    all_rows: list[dict],
    *,
    entity_name: str | None = None,
    limit: int = 50,
) -> list[dict]:
    if limit is not None and int(limit) == 0:
        return []
    if entity_name:
        name_lower = entity_name.strip().lower()
        name_slug = name_lower.replace(" ", "_")
        name_spaced = name_lower.replace("_", " ")
        keys = (name_slug, name_spaced) if name_spaced != name_slug else (name_slug,)
        matched: list[dict] = []
        for d in all_rows:
            src_low = str(d.get("source_entity") or "").lower()
            tgt_low = str(d.get("target_entity") or "").lower()
            if src_low not in keys and tgt_low not in keys:
                part_low = str(d.get("participants_json") or "").lower()
                if not any(k in part_low for k in keys):
                    continue
            matched.append(d)
            if limit is not None and int(limit) >= 0 and len(matched) >= int(limit):
                break
        return matched
    if limit is not None and int(limit) >= 0:
        return all_rows[:int(limit)]
    return list(all_rows)


def get_active_commitments(
    session_id: int,
    entity_name: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Return all active commitments for a session, optionally filtered to
    those involving a specific entity (as source OR target OR in participants_json, case-insensitive).
    """
    cache_key = ("mem_all_active_commitments", int(session_id or 0))
    if session_id:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            sliced = _filter_memory_commitments_slice(cached, entity_name=entity_name, limit=limit)
            return uow_fast_copy(sliced)
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM commitments_ledger
               WHERE session_id=? AND status IN ('active', 'pending', 'approaching', 'arrived', 'in_progress')
               ORDER BY turn_created ASC""",
            (session_id,),
        ).fetchall()
    all_res = [_hydrate_memory_commitment_row(dict(r)) for r in rows]
    if session_id:
        uow_cache_set(cache_key, uow_fast_copy(all_res))
    return _filter_memory_commitments_slice(all_res, entity_name=entity_name, limit=limit)


def bulk_add_commitments(
    session_id: int,
    commitments: list[dict],
    turn_number: int = 0,
) -> int:
    """Bulk-insert a list of commitment dicts (from LLM digest output).
    Each dict must have: source_entity, target_entity, commitment_type, description.
    Returns number of successfully inserted rows.
    """
    inserted = 0
    for c in (commitments or []):
        if not isinstance(c, dict):
            continue
        result = add_commitment(
            session_id=session_id,
            source_entity=str(c.get("source_entity", "player")),
            target_entity=str(c.get("target_entity", "")),
            commitment_type=str(c.get("commitment_type", "promise")),
            description=str(c.get("description", "")),
            turn_number=turn_number,
        )
        if result:
            inserted += 1
    return inserted


# ---------------------------------------------------------------------------
# Chapter Digest (Tier 2 Memory)
# ---------------------------------------------------------------------------

# Maximum number of bullet-point strings kept in the rolling digest.
MAX_ROLLING_DIGEST_BULLETS = 30
MAX_DIGEST_BULLETS = MAX_ROLLING_DIGEST_BULLETS


def _rebuild_session_digests_fts_inner(conn, session_id: int | None = None) -> int:
    """Repopulate 3-column session_digests_fts on an active SQLite connection."""
    from mechanics.system.memory.tokenization import tokenize_for_fts

    has_compaction_cols = True
    try:
        if session_id is not None:
            rows = conn.execute(
                "SELECT session_id, summary_bullets_json, entities_json, location_tag, compacted_count FROM session_digests WHERE session_id = ? AND is_compacted = 0 ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            conn.execute("DELETE FROM session_digests_fts WHERE session_id = ?", (session_id,))
        else:
            rows = conn.execute(
                "SELECT session_id, summary_bullets_json, entities_json, location_tag, compacted_count FROM session_digests WHERE is_compacted = 0 ORDER BY id ASC"
            ).fetchall()
            conn.execute("DELETE FROM session_digests_fts")
    except Exception:
        has_compaction_cols = False
        if session_id is not None:
            rows = conn.execute(
                "SELECT session_id, summary_bullets_json, entities_json, location_tag FROM session_digests WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            conn.execute("DELETE FROM session_digests_fts WHERE session_id = ?", (session_id,))
        else:
            rows = conn.execute(
                "SELECT session_id, summary_bullets_json, entities_json, location_tag FROM session_digests ORDER BY id ASC"
            ).fetchall()
            conn.execute("DELETE FROM session_digests_fts")

    inserted = 0
    for r in rows:
        sid = r["session_id"]
        try:
            row_bullets = json.loads(r["summary_bullets_json"] or "[]")
        except Exception:
            row_bullets = []
        if not isinstance(row_bullets, list):
            row_bullets = []
        cc = int(r["compacted_count"] or 0) if has_compaction_cols else 0
        active_row_bullets = row_bullets[cc:] if cc > 0 else row_bullets
        try:
            row_entities = json.loads(r["entities_json"] or "[]")
        except Exception:
            row_entities = []
        loc = str(r["location_tag"] or "")
        meta_suffix = " ".join([loc] + [str(e) for e in row_entities if e]).strip()
        for b in active_row_bullets:
            if not isinstance(b, str) or not b.strip():
                continue
            clean_b = b.strip()
            tokens = tokenize_for_fts(f"{clean_b} {meta_suffix}" if meta_suffix else clean_b)
            conn.execute(
                "INSERT INTO session_digests_fts (session_id, bullet_text, search_tokens) VALUES (?, ?, ?)",
                (sid, clean_b, tokens),
            )
            inserted += 1
    return inserted


def rebuild_session_digests_fts(conn_or_session_id=None, session_id: int | None = None) -> int:
    """Repopulate 3-column session_digests_fts from authoritative session_digests rows.

    Polymorphic facade: accepts `(conn, session_id)`, `(conn,)`, `(session_id,)`, or `()`.
    """
    if hasattr(conn_or_session_id, "execute"):
        return _rebuild_session_digests_fts_inner(conn_or_session_id, session_id)
    target_sid = conn_or_session_id if session_id is None else session_id
    with get_conn() as conn:
        return _rebuild_session_digests_fts_inner(conn, target_sid)


def append_chapter_digest(
    session_id: int,
    turn_start: int,
    turn_end: int,
    bullets: list[str],
    entities: list[str] | None = None,
    location_tag: str = "",
    quest_ids: list[str] | None = None,
) -> list[str]:
    """Append new narrative bullet points to the session's rolling chapter digest.
    Atomically persists session_digests metadata, 3-column multilingual FTS5 tokens,
    and sessions.chapter_digest_json inside one transaction.
    """
    from mechanics.system.memory.tokenization import tokenize_for_fts

    if not bullets:
        return get_chapter_digest(session_id)

    now = time.time()
    clean_bullets = [b.strip() for b in bullets if isinstance(b, str) and b.strip()]
    if not clean_bullets:
        return get_chapter_digest(session_id)

    clean_entities = [str(e).strip() for e in (entities or []) if e and str(e).strip()]
    clean_quests = [str(q).strip() for q in (quest_ids or []) if q and str(q).strip()]
    clean_loc = str(location_tag or "").strip()
    meta_suffix = " ".join([clean_loc] + clean_entities).strip()

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO session_digests
               (session_id, turn_start, turn_end, summary_bullets_json, entities_json, location_tag, quest_ids_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                int(turn_start),
                int(turn_end),
                json.dumps(clean_bullets),
                json.dumps(clean_entities),
                clean_loc,
                json.dumps(clean_quests),
                now,
            ),
        )
        for b in clean_bullets:
            tokens = tokenize_for_fts(f"{b} {meta_suffix}" if meta_suffix else b)
            conn.execute(
                "INSERT INTO session_digests_fts (session_id, bullet_text, search_tokens) VALUES (?, ?, ?)",
                (session_id, b, tokens),
            )

        sess_row = conn.execute(
            "SELECT chapter_digest_json FROM sessions WHERE id=?",
            (session_id,),
        ).fetchone()
        current: list[str] = []
        if sess_row and sess_row["chapter_digest_json"]:
            try:
                parsed = json.loads(sess_row["chapter_digest_json"])
                if isinstance(parsed, list):
                    current = parsed
            except Exception:
                current = []
        dedup_clean = list(dict.fromkeys(clean_bullets))
        clean_set = set(dedup_clean)
        trimmed = ([b for b in current if b not in clean_set] + dedup_clean)[-MAX_DIGEST_BULLETS:]
        conn.execute(
            "UPDATE sessions SET chapter_digest_json=? WHERE id=?",
            (json.dumps(trimmed), session_id),
        )
    return trimmed


def get_session_digests(session_id: int) -> list[dict]:
    """Return all session_digests rows for a session ordered chronologically."""
    if not session_id:
        return []
    cache_key = ("session_digests", int(session_id))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM session_digests WHERE session_id = ? ORDER BY turn_end ASC, id ASC",
            (session_id,),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, uow_fast_copy(res), conn=conn)
        return res


_active_tier3_compactions: set[int] = set()
_active_tier3_compactions_lock = threading.Lock()


def run_deterministic_tier3_compaction(session_id: int) -> bool:
    """Synchronously compact oldest 15 Tier 2 bullets into a Tier 3 Saga Chronicle when >= 24 bullets accumulate."""
    import os
    import uuid
    from mechanics.system.memory.compaction import build_deterministic_chronicle
    from ..core import acquire_distributed_lock, release_distributed_lock

    if not session_id:
        return False

    with _active_tier3_compactions_lock:
        if session_id in _active_tier3_compactions:
            return False

    lock_key = f"tier3_compact_{session_id}"
    owner_id = f"proc_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    if not acquire_distributed_lock(lock_key, owner_id, timeout_seconds=60):
        return False

    with _active_tier3_compactions_lock:
        if session_id in _active_tier3_compactions:
            release_distributed_lock(lock_key, owner_id)
            return False
        _active_tier3_compactions.add(session_id)
    try:
        bullets = get_chapter_digest(session_id)
        if len(bullets) < 24:
            return False

        bullets_to_compact = bullets[:15]
        remaining_active = bullets[len(bullets_to_compact):]
        existing = get_session_chronicles(session_id)
        chapter_number = len(existing) + 1
        result = build_deterministic_chronicle(bullets_to_compact, chapter_number=chapter_number)

        act_title = result.get("act_title", f"Chronicle of Chapter {chapter_number}")
        summary_narrative = result.get("summary_narrative", "")
        key_consequences = result.get("key_consequences", [])
        if not summary_narrative:
            return False

        with get_conn() as conn:
            sess_row = conn.execute(
                "SELECT turn_count FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            current_turn = int((sess_row["turn_count"] if sess_row else 0) or 0)

            uncompacted_rows = conn.execute(
                """SELECT id, turn_start, turn_end, summary_bullets_json, compacted_count
                   FROM session_digests
                   WHERE session_id = ? AND is_compacted = 0
                   ORDER BY turn_end ASC, id ASC""",
                (session_id,),
            ).fetchall()

            parsed_uncompacted: list[tuple[dict, list[str], int]] = []
            total_uncompacted = 0
            for ur in uncompacted_rows:
                try:
                    rb = json.loads(ur["summary_bullets_json"] or "[]")
                except Exception:
                    rb = []
                rb_list = rb if isinstance(rb, list) else []
                old_cc = int(ur["compacted_count"] or 0)
                avail = max(0, len(rb_list) - old_cc)
                total_uncompacted += avail
                parsed_uncompacted.append((dict(ur), rb_list, old_cc))

            to_compact_in_rows = (
                max(len(bullets_to_compact), total_uncompacted - len(remaining_active))
                if parsed_uncompacted
                else len(bullets_to_compact)
            )

            chron_turn_start = 0
            chron_turn_end = 0
            actual_compacted = 0
            rem = to_compact_in_rows

            touched_rows: list[tuple[int, int, int]] = []
            for ur_dict, rb_list, old_cc in parsed_uncompacted:
                if rem <= 0:
                    break
                avail = max(0, len(rb_list) - old_cc)
                if avail <= 0:
                    conn.execute(
                        "UPDATE session_digests SET is_compacted = 1 WHERE id = ?",
                        (ur_dict["id"],),
                    )
                    continue
                take = min(rem, avail)
                new_cc = old_cc + take
                new_is_comp = 1 if new_cc >= len(rb_list) else 0
                if chron_turn_start == 0:
                    chron_turn_start = int(ur_dict.get("turn_start") or 0)
                chron_turn_end = max(chron_turn_end, int(ur_dict.get("turn_end") or 0))
                touched_rows.append((new_cc, new_is_comp, int(ur_dict["id"])))
                rem -= take
                actual_compacted += take

            created_turn = max(current_turn, chron_turn_end)
            for new_cc, new_is_comp, row_id in touched_rows:
                conn.execute(
                    "UPDATE session_digests SET compacted_count = ?, compacted_at_turn = ?, is_compacted = ? WHERE id = ?",
                    (new_cc, created_turn, new_is_comp, row_id),
                )

            conn.execute(
                """INSERT INTO session_chronicles
                   (session_id, chapter_number, act_title, summary_narrative, key_consequences_json,
                    turn_start, turn_end, created_turn, bullet_count, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    chapter_number,
                    act_title,
                    summary_narrative,
                    json.dumps(key_consequences or []),
                    chron_turn_start,
                    chron_turn_end,
                    created_turn,
                    actual_compacted or len(bullets_to_compact),
                    time.time(),
                ),
            )

            _rebuild_session_digests_fts_inner(conn, session_id)
            conn.execute(
                "UPDATE sessions SET chapter_digest_json = ? WHERE id = ?",
                (json.dumps(remaining_active), session_id),
            )

        log.info(
            "Successfully compacted %d bullets into Saga Chronicle Chapter %d: %s",
            len(bullets_to_compact),
            chapter_number,
            act_title,
        )
        return True
    except Exception as exc:
        log.error("Failed to run deterministic Tier 3 Saga Compaction: %s", exc)
        return False
    finally:
        with _active_tier3_compactions_lock:
            _active_tier3_compactions.discard(session_id)
        release_distributed_lock(lock_key, owner_id)


def finalize_turn_memory(
    session_id: int,
    target_turn: int,
    history: list,
    present_npcs: list[str] | None = None,
    current_location: str = "",
    active_quest_ids: list[str] | None = None,
    arc_boundary: bool = False,
) -> dict:
    """Synchronously finalize post-history Tier 2 digest and Tier 3 chronicle compaction."""
    from mechanics.system.memory.digest import (
        MIN_TURNS_FOR_DIGEST,
        RAW_HISTORY_LIMIT,
        build_deterministic_arc_digest,
        format_digest_bullets_and_commitments,
    )

    if not session_id or target_turn <= 0:
        return {"digested": False, "compacted": False}

    hit_ldt, cached_ldt = uow_cache_get(("session_last_digested_turn", int(session_id)))
    if hit_ldt and isinstance(cached_ldt, int):
        last_digested = int(cached_ldt)
    else:
        with get_conn() as conn:
            sess_row = conn.execute(
                "SELECT last_digested_turn FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if not sess_row:
            return {"digested": False, "compacted": False}
        last_digested = int(sess_row["last_digested_turn"] or 0)
        uow_cache_set(("session_last_digested_turn", int(session_id)), last_digested)
    delta = int(target_turn) - last_digested
    should_digest = delta >= RAW_HISTORY_LIMIT or (arc_boundary and delta >= MIN_TURNS_FOR_DIGEST)
    if not should_digest:
        compacted = run_deterministic_tier3_compaction(session_id)
        return {"digested": False, "compacted": compacted}

    action_turns = [
        t for t in (history or [])
        if not (isinstance(t, dict) and t.get("type") == "scene")
    ]
    if not action_turns:
        return {"digested": False, "compacted": False}

    slice_len = min(delta, len(action_turns))
    slice_turns = action_turns[-slice_len:]
    overall_turn_start = max(last_digested + 1, int(target_turn) - len(slice_turns) + 1)

    all_bullets: list[str] = []
    chunk_step = max(1, int(RAW_HISTORY_LIMIT))
    turn_end = int(target_turn)

    with UnitOfWork() as conn:
        existing_descs = {
            str(c.get("description") or "").strip().lower()
            for c in get_active_commitments(session_id, limit=50)
        }

        for offset in range(0, len(slice_turns), chunk_step):
            chunk = slice_turns[offset : offset + chunk_step]
            if not chunk:
                continue
            c_start = overall_turn_start + offset
            c_end = min(int(target_turn), c_start + len(chunk) - 1)
            is_last_chunk = (offset + chunk_step) >= len(slice_turns)

            digest_res = build_deterministic_arc_digest(chunk)
            bullets, commitments = format_digest_bullets_and_commitments(digest_res)

            merged_entities: list[str] = []
            extra_npcs = list(present_npcs or []) if is_last_chunk else []
            for ent in list(digest_res.get("entities") or []) + extra_npcs:
                clean_e = str(ent or "").strip()
                if clean_e and clean_e.lower() not in {"none", "player", "hero"} and clean_e not in merged_entities:
                    merged_entities.append(clean_e)

            merged_quests: list[str] = []
            extra_qids = list(active_quest_ids or []) if is_last_chunk else []
            for qid in list(digest_res.get("quest_ids") or []) + extra_qids:
                clean_q = str(qid or "").strip()
                if clean_q and clean_q not in merged_quests:
                    merged_quests.append(clean_q)

            fallback_loc = current_location if is_last_chunk else ""
            loc_raw = str(digest_res.get("location_tag") or fallback_loc or "").strip()
            loc_tag = loc_raw.split("➔")[-1].strip() if "➔" in loc_raw else loc_raw

            if bullets:
                append_chapter_digest(
                    session_id=session_id,
                    turn_start=c_start,
                    turn_end=c_end,
                    bullets=bullets,
                    entities=merged_entities,
                    location_tag=loc_tag,
                    quest_ids=merged_quests,
                )
                all_bullets.extend(bullets)

            if commitments:
                fresh_commits = []
                for c in commitments:
                    desc_key = str(c.get("description") or "").strip().lower()
                    if desc_key and desc_key not in existing_descs:
                        existing_descs.add(desc_key)
                        fresh_commits.append(c)
                if fresh_commits:
                    bulk_add_commitments(session_id, fresh_commits, turn_number=c_end)

        conn.execute(
            "UPDATE sessions SET last_digested_turn = ? WHERE id = ?",
            (turn_end, session_id),
        )

    compacted = run_deterministic_tier3_compaction(session_id)
    return {
        "digested": True,
        "turn_start": overall_turn_start,
        "turn_end": turn_end,
        "bullets": all_bullets,
        "compacted": compacted,
    }


def resync_latest_digest_turn(session_id: int, history: list) -> bool:
    """Re-synchronize the latest uncompacted session_digests row when manual retry_narration updates prose on an already-digested turn."""
    from mechanics.system.memory.digest import (
        build_deterministic_arc_digest,
        format_digest_bullets_and_commitments,
    )

    if not session_id:
        return False

    action_turns = [
        t for t in (history or [])
        if not (isinstance(t, dict) and t.get("type") == "scene")
    ]
    if not action_turns:
        return False

    with get_conn() as conn:
        sess_row = conn.execute(
            "SELECT turn_count, last_digested_turn FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if not sess_row:
            return False
        t_cnt = int(sess_row["turn_count"] or 0)
        l_dig = int(sess_row["last_digested_turn"] or 0)
        if t_cnt <= 0 or l_dig != t_cnt:
            return False

        latest_row = conn.execute(
            """SELECT id, turn_start, turn_end
               FROM session_digests
               WHERE session_id = ? AND turn_end = ? AND is_compacted = 0 AND compacted_count = 0
               ORDER BY id DESC LIMIT 1""",
            (session_id, t_cnt),
        ).fetchone()
        if not latest_row:
            return False

        w_len = max(1, int(latest_row["turn_end"]) - int(latest_row["turn_start"]) + 1)
        window_turns = action_turns[-min(w_len, len(action_turns)):]
        digest_res = build_deterministic_arc_digest(window_turns)
        bullets, _ = format_digest_bullets_and_commitments(digest_res)
        if not bullets:
            return False

        merged_entities: list[str] = []
        for ent in list(digest_res.get("entities") or []):
            clean_e = str(ent or "").strip()
            if clean_e and clean_e.lower() not in {"none", "player", "hero"} and clean_e not in merged_entities:
                merged_entities.append(clean_e)

        merged_quests: list[str] = []
        for qid in list(digest_res.get("quest_ids") or []):
            clean_q = str(qid or "").strip()
            if clean_q and clean_q not in merged_quests:
                merged_quests.append(clean_q)

        loc_raw = str(digest_res.get("location_tag") or "").strip()
        loc_tag = loc_raw.split("➔")[-1].strip() if "➔" in loc_raw else loc_raw

        conn.execute(
            """UPDATE session_digests
               SET summary_bullets_json = ?, entities_json = ?, location_tag = ?, quest_ids_json = ?
               WHERE id = ?""",
            (json.dumps(bullets), json.dumps(merged_entities), loc_tag, json.dumps(merged_quests), latest_row["id"]),
        )
        _rebuild_session_digests_fts_inner(conn, session_id)

        rem_rows = conn.execute(
            "SELECT summary_bullets_json, compacted_count FROM session_digests WHERE session_id = ? AND is_compacted = 0 ORDER BY turn_end ASC, id ASC",
            (session_id,),
        ).fetchall()
        rem_bullets: list[str] = []
        for rr in rem_rows:
            try:
                b_list = json.loads(rr["summary_bullets_json"] or "[]")
                if isinstance(b_list, list):
                    cc = int(rr["compacted_count"] or 0)
                    for b in b_list[cc:]:
                        if isinstance(b, str) and b.strip():
                            rem_bullets.append(b.strip())
            except Exception:
                pass
        conn.execute(
            "UPDATE sessions SET chapter_digest_json = ? WHERE id = ?",
            (json.dumps(rem_bullets[-MAX_ROLLING_DIGEST_BULLETS:]), session_id),
        )
    return True


def remove_oldest_chapter_digest_bullets(session_id: int, count: int):
    """Remove the oldest N bullets from the active rolling digest after Tier 3 compaction."""
    if count <= 0:
        return
    with get_conn() as conn:
        row = conn.execute("SELECT chapter_digest_json FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not row or not row["chapter_digest_json"]:
            return
        try:
            current = json.loads(row["chapter_digest_json"])
            if not isinstance(current, list) or not current:
                return
        except Exception:
            return
        trimmed = current[count:]
        conn.execute(
            "UPDATE sessions SET chapter_digest_json=? WHERE id=?",
            (json.dumps(trimmed), session_id),
        )


def get_chapter_digest(session_id: int) -> list[str]:
    """Return the current list of chapter digest bullet strings for a session."""
    if not session_id:
        return []
    cache_key = ("chapter_digest", int(session_id))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return list(cached)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT chapter_digest_json FROM sessions WHERE id=?",
            (session_id,),
        ).fetchone()
    if not row:
        uow_cache_set(cache_key, [])
        return []
    raw = row["chapter_digest_json"] or "[]"
    try:
        result = json.loads(raw)
        out = result if isinstance(result, list) else []
    except Exception:
        out = []
    uow_cache_set(cache_key, list(out))
    return out


def search_chapter_digests(session_id: int, query_text: str, limit: int = 6) -> list[str]:
    """Search chapter digest bullets using 5-language + CJK bigram FTS5 BM25 matching."""
    from mechanics.system.memory.tokenization import sanitize_fts_query

    if not session_id or not query_text or not query_text.strip():
        return []

    fts_query = sanitize_fts_query(query_text)
    if not fts_query:
        return []

    with get_conn() as conn:
        try:
            fts_rows = conn.execute(
                """SELECT bullet_text FROM session_digests_fts
                   WHERE session_id=? AND session_digests_fts MATCH ?
                   ORDER BY rank LIMIT 25""",
                (session_id, fts_query),
            ).fetchall()
            seen: set[str] = set()
            deduped: list[str] = []
            for r in fts_rows:
                bt = r["bullet_text"]
                if bt and bt not in seen:
                    seen.add(bt)
                    deduped.append(bt)
            return deduped[:limit]
        except Exception as e:
            log.warning(f"FTS5 chapter digest search failed: {e}")
            return []


def recall_chapter_digests(
    session_id: int,
    query_text: str = "",
    present_npcs: list[str] | None = None,
    current_location: str = "",
    active_quest_ids: list[str] | None = None,
    limit: int = 6,
) -> list[str]:
    """Retrieve contextually relevant historic arc bullets via 2-Signal Scoring (Entity/Location/Quest + FTS5 BM25)."""
    from mechanics.system.memory.tokenization import sanitize_fts_query, score_digest_candidates

    if not session_id:
        return []

    fts_query = sanitize_fts_query(query_text) if query_text else ""
    fts_ranks: dict[str, float] = {}
    parsed_rows: list[dict] = []
    dig_cache_key = ("session_digests_recent30", int(session_id))
    hit_dig, cached_dig = uow_cache_get(dig_cache_key)

    with get_conn() as conn:
        if fts_query:
            try:
                rows = conn.execute(
                    """SELECT bullet_text FROM session_digests_fts
                       WHERE session_id = ? AND session_digests_fts MATCH ?
                       ORDER BY rank LIMIT 25""",
                    (session_id, fts_query),
                ).fetchall()
                for idx, r in enumerate(rows):
                    bt = r["bullet_text"]
                    if bt and bt not in fts_ranks:
                        fts_ranks[bt] = 1.0 / (idx + 1)
            except Exception:
                pass

        if hit_dig:
            parsed_rows = uow_fast_copy(cached_dig)
        else:
            raw_digests = conn.execute(
                """SELECT summary_bullets_json, entities_json, location_tag, quest_ids_json, compacted_count
                   FROM session_digests
                   WHERE session_id = ? AND is_compacted = 0
                   ORDER BY turn_end DESC, id DESC LIMIT 30""",
                (session_id,),
            ).fetchall()

            for r in raw_digests:
                try:
                    bullets = json.loads(r["summary_bullets_json"] or "[]")
                except Exception:
                    bullets = []
                if isinstance(bullets, list):
                    cc = int(r["compacted_count"] or 0)
                    bullets = bullets[cc:] if cc > 0 else bullets
                else:
                    bullets = []
                try:
                    entities = json.loads(r["entities_json"] or "[]")
                except Exception:
                    entities = []
                try:
                    quests = json.loads(r["quest_ids_json"] or "[]")
                except Exception:
                    quests = []
                parsed_rows.append(
                    {
                        "bullets": bullets,
                        "entities": entities if isinstance(entities, list) else [],
                        "location_tag": str(r["location_tag"] or ""),
                        "quest_ids": quests if isinstance(quests, list) else [],
                    }
                )
            uow_cache_set(dig_cache_key, uow_fast_copy(parsed_rows), conn=conn)

    return score_digest_candidates(
        digest_rows=parsed_rows,
        fts_ranks=fts_ranks,
        present_npcs=present_npcs,
        current_location=current_location,
        active_quest_ids=active_quest_ids,
        limit=limit,
    )


def active_recall_search(session_id: int, query_text: str, limit: int = 10) -> list[str]:
    """Execute a deep FTS5 search across all past chapters specifically for resolving player 'recall' questions."""
    return search_chapter_digests(session_id, query_text, limit=limit)


def format_digest_prompt_block(
    session_id: int,
    query_context: str = "",
    max_recent: int = 6,
    max_relevant: int = 6,
    present_npcs: list[str] | None = None,
    current_location: str = "",
    active_quest_ids: list[str] | None = None,
) -> str:
    """Format Tier 3 Saga Chronicles + Tier 2 Chapter Digest into a compact prompt block."""
    bullets = get_chapter_digest(session_id)
    chronicles = get_session_chronicles(session_id)
    if not bullets and not chronicles:
        return ""

    chronicle_block = ""
    if chronicles:
        recent_chronicles = chronicles[-3:]
        chronicle_lines = ["[SAGA CHRONICLES — Epic events of past chapters]:"]
        if len(chronicles) > len(recent_chronicles):
            chronicle_lines.append(f"• [Earlier chapters 1 through {chronicles[-4]['chapter_number']} have been archived from immediate memory]")
        for c in recent_chronicles:
            chronicle_lines.append(f"• Chapter {c['chapter_number']} ({c['act_title']}): {c['summary_narrative']}")
        chronicle_block = "\n".join(chronicle_lines)

    if not bullets:
        return chronicle_block

    # 1. Grab recent chronological anchor
    recent = bullets[-max_recent:]
    recent_set = set(recent)

    # 2. Grab relevant historic bullets via 2-signal entity + multilingual FTS5 recall
    relevant = []
    if query_context or present_npcs or current_location or active_quest_ids:
        recalled = recall_chapter_digests(
            session_id,
            query_text=query_context,
            present_npcs=present_npcs,
            current_location=current_location,
            active_quest_ids=active_quest_ids,
            limit=max_relevant,
        )
        for match in recalled:
            if match not in recent_set:
                relevant.append(match)

    if not recent and not relevant:
        return chronicle_block

    def _categorize(bullet_list: list[str]) -> tuple[list[str], list[str], list[str]]:
        story, hooks, resources = [], [], []
        for b in bullet_list:
            if b.startswith("[HOOK]"):
                hooks.append(b[len("[HOOK]"):].strip())
            elif b.startswith("[RESOURCE]"):
                resources.append(b[len("[RESOURCE]"):].strip())
            else:
                story.append(b)
        return story, hooks, resources

    lines = ["[PAST ARC MEMORY — Earlier events in this adventure]:"]
    if relevant:
        rel_story, rel_hooks, rel_resources = _categorize(relevant)
        lines.append("(Relevant History):")
        for b in rel_story:
            lines.append(f"• {b}")
        if rel_hooks:
            for b in rel_hooks:
                lines.append(f"• [Hook] {b}")
        if rel_resources:
            for b in rel_resources:
                lines.append(f"• [Resource] {b}")

    if recent:
        rec_story, rec_hooks, rec_resources = _categorize(recent)
        if relevant:
            lines.append("(Recent Arc):")
        if rec_story:
            lines.append("(Story Events):")
            for b in rec_story:
                lines.append(f"• {b}")
        if rec_hooks:
            lines.append("(Active Hooks & Rumors):")
            for b in rec_hooks:
                lines.append(f"• {b}")
        if rec_resources:
            lines.append("(Recent Resource Diffs):")
            for b in rec_resources:
                lines.append(f"• {b}")

    if chronicle_block:
        return chronicle_block + "\n\n" + "\n".join(lines)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Advanced Memory (Tier 3: Chronicles & Tier 1.5: NPC Episodic Memory)
# ---------------------------------------------------------------------------

def add_session_chronicle(
    session_id: int,
    chapter_number: int,
    act_title: str,
    summary_narrative: str,
    consequences: list = None,
    turn_start: int = 0,
    turn_end: int = 0,
    created_turn: int = 0,
    bullet_count: int = 15,
):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO session_chronicles 
               (session_id, chapter_number, act_title, summary_narrative, key_consequences_json,
                turn_start, turn_end, created_turn, bullet_count, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                chapter_number,
                act_title,
                summary_narrative,
                json.dumps(consequences or []),
                int(turn_start or 0),
                int(turn_end or 0),
                int(created_turn or 0),
                int(bullet_count or 15),
                time.time(),
            ),
        )

def get_session_chronicles(session_id: int) -> list[dict]:
    if not session_id:
        return []
    cache_key = ("session_chronicles", int(session_id))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM session_chronicles WHERE session_id=? ORDER BY chapter_number ASC", 
            (session_id,)
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, uow_fast_copy(res), conn=conn)
        return res

def add_npc_memory(
    session_id: int,
    npc_name: str,
    turn_index: int,
    memory_fact: str,
    sentiment_delta: int = 0,
    importance: int = 1,
    is_secret: bool = False,
    emotional_tone: str = "",
    open_thread: str = "",
):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO npc_memories 
               (session_id, npc_name, turn_index, memory_fact, sentiment_delta, importance, is_secret, emotional_tone, open_thread, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session_id, npc_name, turn_index, memory_fact, sentiment_delta, importance, 1 if is_secret else 0, emotional_tone or "", open_thread or "", time.time())
        )

def get_npc_memories(session_id: int, npc_name: str) -> list[dict]:
    with get_conn() as conn:
        # Sort by importance (Salience) first, then recency, to prevent core memories from being pushed out
        rows = conn.execute(
            "SELECT * FROM npc_memories WHERE session_id=? AND lower(npc_name)=lower(?) ORDER BY importance DESC, turn_index DESC", 
            (session_id, npc_name)
        ).fetchall()
        return [dict(r) for r in rows]


def get_npc_memories_batch(
    session_id: int,
    npc_names: list[str] | None,
    per_npc_limit: int = 5,
) -> dict[str, list[dict]]:
    """Fetch top-N memories per NPC in a single SQLite window query (`ROW_NUMBER() OVER`)."""
    if not session_id or per_npc_limit <= 0 or not npc_names:
        return {}
    clean_names = sorted({str(n).strip().lower() for n in npc_names if n and str(n).strip()})
    if not clean_names:
        return {}

    placeholders = ",".join("?" for _ in clean_names)
    sql = f"""
        WITH ranked AS (
            SELECT id, session_id, npc_name, turn_index, memory_fact, sentiment_delta,
                   importance, is_secret, emotional_tone, open_thread, created_at,
                   LOWER(npc_name) AS npc_key,
                   ROW_NUMBER() OVER (
                       PARTITION BY LOWER(npc_name)
                       ORDER BY importance DESC, turn_index DESC, id DESC
                   ) AS rn
            FROM npc_memories
            WHERE session_id = ? AND LOWER(npc_name) IN ({placeholders})
        )
        SELECT id, session_id, npc_name, turn_index, memory_fact, sentiment_delta,
               importance, is_secret, emotional_tone, open_thread, created_at, npc_key
        FROM ranked
        WHERE rn <= ?
        ORDER BY npc_key ASC, importance DESC, turn_index DESC, id DESC
    """
    params = [int(session_id), *clean_names, int(per_npc_limit)]
    grouped: dict[str, list[dict]] = {}
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        for r in rows:
            d = dict(r)
            key = d.pop("npc_key", str(d.get("npc_name") or "").strip().lower())
            grouped.setdefault(key, []).append(d)
    return grouped


_ARCHIVE_REF_TAG_RE = re.compile(r"</?ref\b[^>]*>", re.IGNORECASE)
_ARCHIVE_INTERNAL_TAG_RE = re.compile(
    r"\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|SECRET|GM_NOTE)[^\]]*\].*?(?=\n|$)",
    re.IGNORECASE,
)
_ARCHIVE_MAX_HISTORY_ENTRIES = 200


def _clean_archive_text(val: object) -> str:
    raw = str(val or "")
    if not raw:
        return ""
    cleaned = _ARCHIVE_REF_TAG_RE.sub("", raw)
    cleaned = _ARCHIVE_INTERNAL_TAG_RE.sub("", cleaned)
    return " ".join(cleaned.split()).strip()


def _extract_archive_snippet(
    text: str,
    query_folded: str,
    tokens: list[str],
    max_len: int = 160,
    *,
    precleaned: bool = False,
) -> str:
    clean = str(text or "") if precleaned else _clean_archive_text(text)
    if not clean:
        return ""
    if len(clean) <= max_len:
        return clean

    from mechanics.system.memory.tokenization import fold_diacritics

    folded = fold_diacritics(clean).lower()
    hit_idx = folded.find(query_folded)
    if hit_idx < 0:
        for tok in tokens:
            idx = folded.find(tok)
            if idx >= 0:
                hit_idx = idx
                break
    if hit_idx < 0:
        hit_idx = 0

    half = max_len // 2
    start = max(0, hit_idx - half)
    end = min(len(clean), start + max_len)
    if end == len(clean):
        start = max(0, end - max_len)

    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def _score_archive_match(
    fields: list[tuple[str, float]],
    query_folded: str,
    tokens: list[str],
    *,
    fts_bonus: float = 0.0,
    precleaned: bool = False,
) -> float:
    from mechanics.system.memory.tokenization import fold_diacritics

    best = 0.0
    combined_parts: list[str] = []
    for raw_text, weight in fields:
        clean = str(raw_text or "") if precleaned else _clean_archive_text(raw_text)
        if not clean:
            continue
        folded = fold_diacritics(clean).lower()
        combined_parts.append(folded)
        if query_folded and query_folded in folded:
            score = weight * 1.0
            if folded.startswith(query_folded):
                score += weight * 0.25
            best = max(best, score)
        elif tokens:
            matched_toks = sum(1 for tok in tokens if tok in folded)
            if matched_toks == len(tokens):
                best = max(best, weight * 0.72)

    if best <= 0.0 and tokens and len(combined_parts) > 1:
        combined = " ".join(combined_parts)
        if all(tok in combined for tok in tokens):
            best = 0.45

    if best <= 0.0 and fts_bonus > 0.0:
        best = fts_bonus
    elif best > 0.0 and fts_bonus > 0.0:
        best += fts_bonus
    return round(best, 4)


def search_session_archive(
    session_id: int,
    query: str,
    *,
    limit: int = 20,
    reveal_all: bool = False,
    quest_redactor: Callable[[dict], dict | None] | None = None,
) -> dict:
    """Search indexed session digests (FTS5 BM25) plus history, clues, lorebook, contacts, quests, and DMs while respecting Fog of War."""
    from mechanics.social.relationships.relationships_engine import (
        collect_met_npc_names,
        is_npc_discovered_by_player,
        is_unlocked_contact,
    )
    from mechanics.system.memory.tokenization import fold_diacritics, sanitize_fts_query
    from .sessions_repo import get_session

    raw_query = str(query or "").strip()
    if len(raw_query) > 120:
        raw_query = raw_query[:120].strip()
    if not session_id or len(raw_query) < 2:
        return {"query": raw_query, "total": 0, "results": [], "grouped": {}}

    eff_limit = max(1, min(50, int(limit or 20)))
    query_folded = fold_diacritics(raw_query).lower()
    tokens = [tok for tok in query_folded.split() if tok]
    if not query_folded:
        return {"query": raw_query, "total": 0, "results": [], "grouped": {}}

    fts_query = sanitize_fts_query(raw_query)
    matches: list[dict] = []

    with ReadUnitOfWork() as conn:
        sess = get_session(session_id)
        if not sess:
            return {"query": raw_query, "total": 0, "results": [], "grouped": {}}

        char_id = sess.get("character_id")
        player_char_name = ""
        if char_id:
            char_row = conn.execute(
                "SELECT name FROM characters WHERE id = ?",
                (char_id,),
            ).fetchone()
            if char_row and char_row["name"]:
                player_char_name = str(char_row["name"])

        party_raw = sess.get("party_npcs") or []
        party_names: set[str] = set()
        for p in party_raw:
            p_name = p.get("name") if isinstance(p, dict) else p
            if isinstance(p_name, str) and p_name.strip():
                party_names.add(p_name.strip().lower())
        met_names = collect_met_npc_names(
            sess,
            party_npcs=party_raw if isinstance(party_raw, list) else [],
            player_char_name=player_char_name,
        )

        # Load contacts upfront so lorebook FOW checks & phone message labels reuse them cleanly.
        contact_rows = conn.execute(
            """SELECT id, npc_id, name, basic_info_json, relationship_score, track, emotional_tone, open_thread
               FROM contacts
               WHERE session_id = ?
               ORDER BY relationship_score DESC, id DESC""",
            (session_id,),
        ).fetchall()
        contacts_by_name: dict[str, dict] = {}
        contacts_by_npc_id: dict[str, dict] = {}
        parsed_contacts: list[dict] = []
        for row in contact_rows:
            c_dict = dict(row)
            c_name = str(c_dict.get("name") or "").strip()
            c_npc_id = str(c_dict.get("npc_id") or "").strip()
            if c_name:
                contacts_by_name[c_name.lower()] = c_dict
            if c_npc_id:
                contacts_by_npc_id[c_npc_id.lower()] = c_dict
            parsed_contacts.append(c_dict)

        # 1. FTS5 BM25 on session_digests_fts + enrichment from session_digests
        fts_ranks: dict[str, float] = {}
        if fts_query:
            try:
                fts_rows = conn.execute(
                    """SELECT bullet_text, bm25(session_digests_fts) AS rank_score
                       FROM session_digests_fts
                       WHERE session_id = ? AND session_digests_fts MATCH ?
                       ORDER BY rank_score ASC LIMIT 40""",
                    (session_id, fts_query),
                ).fetchall()
                for idx, frow in enumerate(fts_rows):
                    bt = str(frow["bullet_text"] or "").strip()
                    if bt and bt not in fts_ranks:
                        fts_ranks[bt] = 1.6 / (idx + 1)
            except Exception as exc:
                log.debug(f"Archive FTS5 match fallback triggered: {exc}")

        digest_rows = conn.execute(
            """SELECT id, turn_start, turn_end, summary_bullets_json, location_tag
               FROM session_digests
               WHERE session_id = ?
               ORDER BY turn_end DESC, id DESC
               LIMIT 100""",
            (session_id,),
        ).fetchall()
        matched_digest_bullets: set[str] = set()
        for drow in digest_rows:
            d_id = int(drow["id"])
            t_start = int(drow["turn_start"] or 0)
            t_end = int(drow["turn_end"] or t_start or 0)
            loc_tag = _clean_archive_text(drow["location_tag"])
            try:
                bullets = json.loads(drow["summary_bullets_json"] or "[]")
            except Exception:
                bullets = []
            if not isinstance(bullets, list):
                continue
            for b_idx, raw_bullet in enumerate(bullets):
                bullet = _clean_archive_text(raw_bullet)
                if not bullet:
                    continue
                fts_bonus = fts_ranks.get(str(raw_bullet or "").strip(), 0.0) or fts_ranks.get(bullet, 0.0)
                score = _score_archive_match(
                    [(bullet, 1.4), (loc_tag, 0.8)],
                    query_folded,
                    tokens,
                    fts_bonus=fts_bonus,
                    precleaned=True,
                )
                if score <= 0.0:
                    continue
                matched_digest_bullets.add(bullet)
                turn_label = f"T{t_start}–T{t_end}" if t_start and t_end and t_start != t_end else (f"T{t_end}" if t_end else "")
                title = f"{turn_label} • {loc_tag}" if (turn_label and loc_tag) else (turn_label or loc_tag or bullet[:60])
                matches.append({
                    "id": f"digest:{d_id}:{b_idx}",
                    "source_type": "digest",
                    "title": title,
                    "snippet": _extract_archive_snippet(bullet, query_folded, tokens, precleaned=True),
                    "turn_number": t_end or t_start or None,
                    "turn_start": t_start or None,
                    "turn_end": t_end or None,
                    "entity_name": None,
                    "score": score,
                    "jump_target": {
                        "kind": "history",
                        "turn_number": t_end or t_start or 1,
                        "query": raw_query,
                    },
                })

        for fts_bullet, fts_bonus in fts_ranks.items():
            clean_fb = _clean_archive_text(fts_bullet)
            if not clean_fb or clean_fb in matched_digest_bullets:
                continue
            matches.append({
                "id": f"digest:fts:{len(matches)}",
                "source_type": "digest",
                "title": clean_fb[:64],
                "snippet": _extract_archive_snippet(clean_fb, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": None,
                "score": round(fts_bonus + 0.5, 4),
                "jump_target": {"kind": "history", "turn_number": 1, "query": raw_query},
            })

        # 2. Raw turn history (`sessions.history_json`) — bounded tail (older turns indexed in FTS digests)
        history_list = sess.get("history") or []
        total_history = len(history_list)
        start_idx = max(0, total_history - _ARCHIVE_MAX_HISTORY_ENTRIES)
        action_turn = sum(
            1
            for prefix_entry in history_list[:start_idx]
            if not (isinstance(prefix_entry, dict) and prefix_entry.get("type") == "scene")
        )
        for h_idx in range(start_idx, total_history):
            entry = history_list[h_idx]
            if isinstance(entry, dict):
                is_scene = entry.get("type") == "scene"
                if not is_scene:
                    action_turn += 1
                turn_num = int(entry.get("turn_number") or entry.get("turn") or (0 if is_scene else action_turn))
                outcome_obj = entry.get("outcome") if isinstance(entry.get("outcome"), dict) else {}
                scene_title = _clean_archive_text(entry.get("scene_title") or outcome_obj.get("scene_title"))
                action_lbl = _clean_archive_text(entry.get("label") or entry.get("summary"))
                prose_text = " ".join(
                    part for part in (
                        _clean_archive_text(entry.get("outcome_narrative")),
                        _clean_archive_text(entry.get("next_narrative")),
                        _clean_archive_text(entry.get("narrative")),
                        _clean_archive_text(outcome_obj.get("outcome_narrative")),
                        _clean_archive_text(outcome_obj.get("next_narrative")),
                    )
                    if part
                )
            else:
                action_turn += 1
                turn_num = action_turn
                scene_title = ""
                action_lbl = ""
                prose_text = _clean_archive_text(entry)

            score = _score_archive_match(
                [(scene_title, 1.5), (action_lbl, 1.25), (prose_text, 1.0)],
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            display_turn = turn_num if turn_num > 0 else (h_idx + 1)
            title = scene_title or action_lbl or f"Turn {display_turn}"
            snippet_src = prose_text or action_lbl or scene_title
            matches.append({
                "id": f"history:{h_idx}",
                "source_type": "history",
                "title": title,
                "snippet": _extract_archive_snippet(snippet_src, query_folded, tokens, precleaned=True),
                "turn_number": turn_num,
                "history_index": h_idx,
                "entity_name": None,
                "score": round(score + min(0.15, h_idx * 0.002), 4),
                "jump_target": {
                    "kind": "history",
                    "turn_number": turn_num,
                    "history_index": h_idx,
                    "query": raw_query,
                },
            })

        # 3. Session Clues (`session_clues`), respecting NPC discovery FOW
        clue_rows = conn.execute(
            """SELECT id, quest_id, chapter, title, lead_text, category, source_location, linked_npc, turn_created
               FROM session_clues
               WHERE session_id = ?
               ORDER BY turn_created DESC, id DESC""",
            (session_id,),
        ).fetchall()
        for crow in clue_rows:
            c_title = _clean_archive_text(crow["title"])
            c_lead = _clean_archive_text(crow["lead_text"])
            c_loc = _clean_archive_text(crow["source_location"])
            c_npc = _clean_archive_text(crow["linked_npc"])
            c_cat = _clean_archive_text(crow["category"])
            if not reveal_all and c_npc:
                clue_contact = contacts_by_name.get(c_npc.lower())
                if not is_npc_discovered_by_player(c_npc, clue_contact, met_names, party_names):
                    c_npc = ""
            clue_fields: list[tuple[str, float]] = [(c_title, 1.8), (c_lead, 1.2), (c_loc, 0.9), (c_cat, 0.7)]
            if c_npc:
                clue_fields.append((c_npc, 1.1))
            score = _score_archive_match(
                clue_fields,
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            turn_created = int(crow["turn_created"] or 0) or None
            matches.append({
                "id": f"clue:{crow['id']}",
                "source_type": "clue",
                "title": c_title or c_lead[:60],
                "snippet": _extract_archive_snippet(c_lead or c_title, query_folded, tokens, precleaned=True),
                "turn_number": turn_created,
                "entity_name": c_npc or None,
                "score": score,
                "jump_target": {
                    "kind": "clue",
                    "clue_id": int(crow["id"]),
                    "quest_id": crow["quest_id"],
                },
            })

        # 4. Lorebook (`lorebook`), respecting FOW on person entities and skipping `_macro_world_state`
        lore_rows = conn.execute(
            """SELECT id, entity_type, name, description, faction, traits, motivation, mannerisms
               FROM lorebook
               WHERE session_id = ?
               ORDER BY id DESC""",
            (session_id,),
        ).fetchall()
        for lrow in lore_rows:
            ent_name = _clean_archive_text(lrow["name"])
            ent_type = str(lrow["entity_type"] or "").strip().lower()
            if not ent_name or ent_name == "_macro_world_state" or ent_name.startswith("_") or ent_type == "macro_world_state":
                continue

            if not reveal_all and ent_type in {"person", "npc", "character"}:
                contact_match = contacts_by_name.get(ent_name.lower())
                if not is_npc_discovered_by_player(ent_name, contact_match, met_names, party_names):
                    continue

            l_desc = _clean_archive_text(lrow["description"])
            l_faction = _clean_archive_text(lrow["faction"])
            fields: list[tuple[str, float]] = [(ent_name, 2.0), (l_desc, 1.1), (l_faction, 0.9)]
            if reveal_all:
                fields.extend([
                    (_clean_archive_text(lrow["traits"]), 0.8),
                    (_clean_archive_text(lrow["motivation"]), 0.7),
                    (_clean_archive_text(lrow["mannerisms"]), 0.7),
                ])

            score = _score_archive_match(fields, query_folded, tokens, precleaned=True)
            if score <= 0.0:
                continue
            matches.append({
                "id": f"lore:{lrow['id']}",
                "source_type": "lore",
                "title": ent_name,
                "snippet": _extract_archive_snippet(l_desc or l_faction or ent_name, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": ent_name,
                "score": score,
                "jump_target": {
                    "kind": "lore",
                    "name": ent_name,
                    "entity_type": ent_type,
                },
            })

        # 5. Contacts (`contacts`), strictly filtering unmet NPCs & private intimate/secret fields
        for c_dict in parsed_contacts:
            c_name = _clean_archive_text(c_dict.get("name"))
            if not c_name:
                continue
            if not reveal_all and not (
                is_unlocked_contact(
                    c_dict,
                    party_names=party_names,
                    met_in_story_names=met_names,
                    include_party=True,
                    preloaded_session=sess,
                    skip_session_lookup=True,
                )
                or is_npc_discovered_by_player(c_name, c_dict, met_names, party_names)
            ):
                continue

            try:
                basic_info = json.loads(c_dict.get("basic_info_json") or "{}")
            except Exception:
                basic_info = {}
            if not isinstance(basic_info, dict):
                basic_info = {}

            role_str = _clean_archive_text(
                basic_info.get("role") or basic_info.get("occupation") or basic_info.get("title") or ""
            )
            faction_str = _clean_archive_text(basic_info.get("faction") or basic_info.get("affiliation") or "")
            summary_str = _clean_archive_text(basic_info.get("description") or basic_info.get("summary") or "")
            open_thread = _clean_archive_text(c_dict.get("open_thread"))
            c_fields: list[tuple[str, float]] = [
                (c_name, 2.0),
                (role_str, 1.15),
                (faction_str, 0.95),
                (summary_str, 1.0),
                (open_thread, 1.05),
            ]
            score = _score_archive_match(c_fields, query_folded, tokens, precleaned=True)
            if score <= 0.0:
                continue

            snippet_src = summary_str or open_thread or " • ".join(p for p in (role_str, faction_str) if p) or c_name
            matches.append({
                "id": f"contact:{c_dict.get('id')}",
                "source_type": "contact",
                "title": c_name,
                "snippet": _extract_archive_snippet(snippet_src, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": c_name,
                "score": score,
                "jump_target": {
                    "kind": "contact",
                    "name": c_name,
                    "npc_id": str(c_dict.get("npc_id") or c_name),
                },
            })

        # 6. Quests (`quests`), omitting internal anomaly blueprints & redacting FOW secrets
        quest_rows = conn.execute(
            """SELECT id, quest_id, title, objective, status, is_story_quest, quest_notes, client_npc, client_location
               FROM quests
               WHERE session_id = ?
               ORDER BY id DESC""",
            (session_id,),
        ).fetchall()
        for qrow in quest_rows:
            q_dict = dict(qrow)
            q_status = str(q_dict.get("status") or "").strip().lower()
            if not reveal_all and q_status in {"hidden", "draft", "internal"}:
                continue
            if not reveal_all and quest_redactor is not None:
                try:
                    redacted = quest_redactor(q_dict)
                except Exception as exc:
                    log.debug(f"Archive quest redactor error: {exc}")
                    redacted = None
                if redacted is None:
                    continue
                q_dict = dict(redacted)

            q_title = _clean_archive_text(q_dict.get("title"))
            q_obj = _clean_archive_text(q_dict.get("objective"))
            q_notes = _clean_archive_text(q_dict.get("quest_notes")) if reveal_all else ""
            q_npc = _clean_archive_text(q_dict.get("client_npc"))
            q_loc = _clean_archive_text(q_dict.get("client_location")) if reveal_all else ""
            if not reveal_all and q_npc:
                q_contact = contacts_by_name.get(q_npc.lower())
                if not is_npc_discovered_by_player(q_npc, q_contact, met_names, party_names):
                    q_npc = ""

            q_fields: list[tuple[str, float]] = [(q_title, 1.8), (q_obj, 1.25)]
            if q_npc:
                q_fields.append((q_npc, 1.0))
            if reveal_all and q_notes:
                q_fields.append((q_notes, 1.0))
            if reveal_all and q_loc:
                q_fields.append((q_loc, 0.9))

            score = _score_archive_match(
                q_fields,
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            q_snippet_src = q_obj or q_notes or q_title
            matches.append({
                "id": f"quest:{qrow['id']}",
                "source_type": "quest",
                "title": q_title or q_obj[:60],
                "snippet": _extract_archive_snippet(q_snippet_src, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": q_npc or None,
                "score": score,
                "jump_target": {
                    "kind": "quest",
                    "quest_id": str(q_dict.get("quest_id") or qrow["id"]),
                    "title": q_title,
                },
            })

        # 7. Phone DMs (`phone_messages`), failing closed for unlinked or unmet contacts
        msg_rows = conn.execute(
            """SELECT id, contact_npc_id, sender, message
               FROM phone_messages
               WHERE session_id = ?
               ORDER BY id DESC
               LIMIT 250""",
            (session_id,),
        ).fetchall()
        for mrow in msg_rows:
            m_sender = _clean_archive_text(mrow["sender"])
            m_body = _clean_archive_text(mrow["message"])
            c_nid = str(mrow["contact_npc_id"] or "").strip()
            linked_contact = contacts_by_npc_id.get(c_nid.lower()) or contacts_by_name.get(c_nid.lower())
            partner_name = _clean_archive_text((linked_contact or {}).get("name") or c_nid or m_sender)
            if not reveal_all:
                if not linked_contact:
                    continue
                if not (
                    is_unlocked_contact(
                        linked_contact,
                        party_names=party_names,
                        met_in_story_names=met_names,
                        include_party=True,
                        preloaded_session=sess,
                        skip_session_lookup=True,
                    )
                    or is_npc_discovered_by_player(partner_name, linked_contact, met_names, party_names)
                ):
                    continue

            score = _score_archive_match(
                [(partner_name, 1.4), (m_sender, 1.1), (m_body, 1.25)],
                query_folded,
                tokens,
                precleaned=True,
            )
            if score <= 0.0:
                continue
            matches.append({
                "id": f"message:{mrow['id']}",
                "source_type": "message",
                "title": partner_name or m_sender or "DM",
                "snippet": _extract_archive_snippet(m_body or m_sender, query_folded, tokens, precleaned=True),
                "turn_number": None,
                "entity_name": partner_name or None,
                "score": score,
                "jump_target": {
                    "kind": "message",
                    "contact_npc_id": c_nid or partner_name,
                    "message_id": int(mrow["id"]),
                },
            })

    matches.sort(
        key=lambda item: (
            -float(item.get("score") or 0.0),
            -(int(item.get("turn_number") or 0)),
            str(item.get("source_type") or ""),
            str(item.get("id") or ""),
        )
    )
    total = len(matches)
    capped = matches[:eff_limit]
    grouped: dict[str, list[dict]] = {}
    for item in capped:
        grouped.setdefault(item["source_type"], []).append(item)

    return {
        "query": raw_query,
        "total": total,
        "results": capped,
        "grouped": grouped,
    }
