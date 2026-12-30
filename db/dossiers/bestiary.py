"""Dual-layer Bestiary persistence (per-session rollback-safe records + monotonic account archive)."""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Sequence

from ..core import UnitOfWork, get_conn
from .profiles import _deserialize_json_field, _effective_session_turn

_BESTIARY_STAGE_RANK: dict[str, int] = {
    "undiscovered": 0,
    "sighted": 1,
    "analyzed": 2,
    "mastered": 3,
}


def _normalize_user_ids(user_ids: int | Sequence[int] | None) -> list[int]:
    if user_ids is None:
        return []
    raw_items: Sequence[Any]
    if isinstance(user_ids, bool):
        return []
    if isinstance(user_ids, int):
        raw_items = (user_ids,)
    else:
        raw_items = user_ids
    out: list[int] = []
    seen: set[int] = set()
    for item in raw_items:
        if isinstance(item, bool):
            continue
        try:
            uid = int(item)
        except (TypeError, ValueError):
            continue
        if uid > 0 and uid not in seen:
            seen.add(uid)
            out.append(uid)
    return out


def _safe_str_list(raw: Any) -> list[str]:
    parsed = _deserialize_json_field(raw, []) if isinstance(raw, str) else raw
    if not isinstance(parsed, (list, tuple)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in parsed:
        val = str(item or "").strip()
        if not val:
            continue
        key = val.lower()
        if key not in seen:
            seen.add(key)
            out.append(val)
    return out


def _merge_str_list(existing: Any, additions: Sequence[str] | None) -> list[str]:
    merged = _safe_str_list(existing)
    seen = {v.lower() for v in merged}
    for item in additions or ():
        val = str(item or "").strip()
        if not val:
            continue
        key = val.lower()
        if key not in seen:
            seen.add(key)
            merged.append(val)
    return merged


def _compute_bestiary_stage(
    prev_stage: str,
    req_stage: str,
    times_defeated: int,
    times_pacified: int,
    highest_tier_seen: int,
) -> str:
    base_rank = max(
        _BESTIARY_STAGE_RANK.get(prev_stage, 0),
        _BESTIARY_STAGE_RANK.get(req_stage, 1),
    )
    total_resolved = int(times_defeated) + int(times_pacified)
    if total_resolved >= 3 or (
        int(highest_tier_seen) >= 3 and total_resolved >= 1 and base_rank >= 2
    ):
        return "mastered"
    if base_rank >= 3:
        return "mastered"
    if base_rank == 2:
        return "analyzed"
    return "sighted"


def _hydrate_bestiary_row(row: sqlite3.Row, *, include_history: bool = False) -> dict[str, Any]:
    out = dict(row)
    out["discovered_weaknesses"] = _safe_str_list(out.get("discovered_weaknesses_json"))
    out["discovered_resistances"] = _safe_str_list(out.get("discovered_resistances_json"))
    out["discovered_immunities"] = _safe_str_list(out.get("discovered_immunities_json"))
    out["discovered_moves"] = _safe_str_list(out.get("discovered_moves_json"))
    if include_history:
        raw_hist = _deserialize_json_field(out.get("stage_history_json"), [])
        out["stage_history"] = list(raw_hist) if isinstance(raw_hist, list) else []
    return out


def _resolve_effective_turn(
    c: sqlite3.Connection,
    session_id: int | None,
    turn_number: int | None,
) -> int:
    if turn_number is not None:
        return int(turn_number)
    if session_id:
        s_row = c.execute(
            "SELECT turn_count, last_turn_snapshot_json FROM sessions WHERE id = ?",
            (int(session_id),),
        ).fetchone()
        if s_row:
            return _effective_session_turn(s_row)
    return 0


def _stamp_session_bestiary_meta(
    c: sqlite3.Connection,
    session_id: int | None,
    user_id: int,
    species_id: str,
    *,
    first_t: int,
    mastered_t: int | None,
) -> None:
    if not session_id:
        return
    s_row = c.execute(
        "SELECT extra_json FROM sessions WHERE id = ?",
        (int(session_id),),
    ).fetchone()
    if not s_row:
        return
    extra = _deserialize_json_field(s_row["extra_json"], {})
    if not isinstance(extra, dict):
        extra = {}
    fs_map = dict(extra.get("_bestiary_first_sightings") or {})
    key = f"{user_id}:{species_id}"
    prev = dict(fs_map.get(key) or {})
    entry: dict[str, Any] = {
        "first_turn": int(prev["first_turn"]) if prev.get("first_turn") is not None else int(first_t),
    }
    if prev.get("mastered_turn") is not None:
        entry["mastered_turn"] = int(prev["mastered_turn"])
    elif mastered_t is not None:
        entry["mastered_turn"] = int(mastered_t)
    fs_map[key] = entry
    extra["_bestiary_first_sightings"] = fs_map
    c.execute(
        "UPDATE sessions SET extra_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(extra), time.time(), int(session_id)),
    )


def get_session_bestiary_records(
    session_id: int,
    *,
    conn: Any = None,
) -> dict[str, dict[str, Any]]:
    """Returns per-session Bestiary unlock rows keyed by `species_id`."""
    if not session_id or int(session_id) <= 0:
        return {}

    def _run(c: sqlite3.Connection) -> dict[str, dict[str, Any]]:
        try:
            rows = c.execute(
                "SELECT * FROM session_bestiary_records WHERE session_id = ?",
                (int(session_id),),
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return {}
            raise
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            sp_id = str(row["species_id"] or "").strip()
            if sp_id:
                out[sp_id] = _hydrate_bestiary_row(row, include_history=True)
        return out

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def rollback_session_bestiary_after_turn(
    session_id: int,
    turn_number: int,
    *,
    conn: Any = None,
) -> dict[str, int]:
    """Reverts `session_bestiary_records` after `turn_number` without rolling back `user_bestiary_codex`."""
    if not session_id or int(session_id) <= 0:
        return {"bestiary_deleted": 0, "bestiary_restored": 0}
    t_num = int(turn_number)

    def _run(c: sqlite3.Connection) -> dict[str, int]:
        try:
            rows = c.execute(
                "SELECT * FROM session_bestiary_records WHERE session_id = ?",
                (int(session_id),),
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return {"bestiary_deleted": 0, "bestiary_restored": 0}
            raise

        deleted = 0
        restored = 0
        for row in rows:
            sp_id = str(row["species_id"] or "").strip()
            first_turn = int(row["first_turn"] or 0)
            turn_updated = int(row["turn_updated"] or 0)
            if first_turn > t_num:
                c.execute(
                    "DELETE FROM session_bestiary_records WHERE session_id = ? AND species_id = ?",
                    (int(session_id), sp_id),
                )
                deleted += 1
                continue

            raw_hist = _deserialize_json_field(row["stage_history_json"], [])
            if not isinstance(raw_hist, list):
                raw_hist = []

            def _hist_turn(entry: Any) -> int:
                try:
                    return int(entry.get("turn", 0))
                except (TypeError, ValueError):
                    return 0

            surv = sorted(
                (
                    h
                    for h in raw_hist
                    if isinstance(h, dict) and _hist_turn(h) <= t_num
                ),
                key=_hist_turn,
            )
            if turn_updated > t_num or len(surv) != len(raw_hist):
                if surv:
                    last = surv[-1]
                    restored_turn = _hist_turn(last) if last.get("turn") is not None else first_turn
                    restored_stage = str(last.get("unlock_stage") or "sighted").strip().lower()
                    restored_sighted = int(last.get("times_sighted") or 1)
                    restored_defeated = int(last.get("times_defeated") or 0)
                    restored_pacified = int(last.get("times_pacified") or 0)
                    restored_tier = max(1, int(last.get("highest_tier_seen") or 1))
                    restored_weak = _safe_str_list(last.get("discovered_weaknesses") or [])
                    restored_res = _safe_str_list(last.get("discovered_resistances") or [])
                    restored_imm = _safe_str_list(last.get("discovered_immunities") or [])
                    restored_moves = _safe_str_list(last.get("discovered_moves") or [])
                    c.execute(
                        """UPDATE session_bestiary_records
                           SET unlock_stage = ?,
                               times_sighted = ?,
                               times_defeated = ?,
                               times_pacified = ?,
                               highest_tier_seen = ?,
                               turn_updated = ?,
                               discovered_weaknesses_json = ?,
                               discovered_resistances_json = ?,
                               discovered_immunities_json = ?,
                               discovered_moves_json = ?,
                               stage_history_json = ?
                           WHERE session_id = ? AND species_id = ?""",
                        (
                            restored_stage,
                            restored_sighted,
                            restored_defeated,
                            restored_pacified,
                            restored_tier,
                            restored_turn,
                            json.dumps(restored_weak),
                            json.dumps(restored_res),
                            json.dumps(restored_imm),
                            json.dumps(restored_moves),
                            json.dumps(surv),
                            int(session_id),
                            sp_id,
                        ),
                    )
                    restored += 1
                else:
                    # Corrupted or empty history with no snapshot <= t_num: delete so turn_updated > t_num never lingers.
                    c.execute(
                        "DELETE FROM session_bestiary_records WHERE session_id = ? AND species_id = ?",
                        (int(session_id), sp_id),
                    )
                    deleted += 1

        # Rewind `_bestiary_first_sightings` metadata in sessions.extra_json atomically.
        s_row = c.execute(
            "SELECT extra_json FROM sessions WHERE id = ?",
            (int(session_id),),
        ).fetchone()
        if s_row and s_row["extra_json"]:
            extra = _deserialize_json_field(s_row["extra_json"], {})
            if isinstance(extra, dict) and isinstance(extra.get("_bestiary_first_sightings"), dict):
                fs_map = dict(extra["_bestiary_first_sightings"])
                changed_fs = False
                for fs_k in list(fs_map.keys()):
                    entry = fs_map.get(fs_k)
                    if not isinstance(entry, dict):
                        fs_map.pop(fs_k, None)
                        changed_fs = True
                        continue
                    try:
                        f_turn = int(entry.get("first_turn") or 0)
                    except (TypeError, ValueError):
                        f_turn = 0
                    if f_turn > t_num:
                        fs_map.pop(fs_k, None)
                        changed_fs = True
                        continue
                    if entry.get("mastered_turn") is not None:
                        try:
                            m_turn = int(entry["mastered_turn"])
                        except (TypeError, ValueError):
                            m_turn = t_num + 1
                        if m_turn > t_num:
                            new_entry = dict(entry)
                            new_entry.pop("mastered_turn", None)
                            fs_map[fs_k] = new_entry
                            changed_fs = True
                if changed_fs:
                    if fs_map:
                        extra["_bestiary_first_sightings"] = fs_map
                    else:
                        extra.pop("_bestiary_first_sightings", None)
                    c.execute(
                        "UPDATE sessions SET extra_json = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(extra), time.time(), int(session_id)),
                    )
        return {"bestiary_deleted": deleted, "bestiary_restored": restored}

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def get_user_bestiary_codex(
    user_id: int,
    *,
    conn: Any = None,
) -> dict[str, dict[str, Any]]:
    """Returns lifetime account-wide Bestiary unlock rows keyed by `species_id`."""
    if not user_id or int(user_id) <= 0:
        return {}

    def _run(c: sqlite3.Connection) -> dict[str, dict[str, Any]]:
        try:
            rows = c.execute(
                "SELECT * FROM user_bestiary_codex WHERE user_id = ?",
                (int(user_id),),
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return {}
            raise
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            sp_id = str(row["species_id"] or "").strip()
            if sp_id:
                out[sp_id] = _hydrate_bestiary_row(row, include_history=False)
        return out

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def get_users_bestiary_codex_batch(
    user_ids: Sequence[int],
    *,
    conn: Any = None,
) -> dict[int, dict[str, dict[str, Any]]]:
    """Returns account-wide Bestiary unlock rows for multiple users in one `WHERE user_id IN (...)` query."""
    uniq_uids = _normalize_user_ids(user_ids)
    if not uniq_uids:
        return {}

    def _run(c: sqlite3.Connection) -> dict[int, dict[str, dict[str, Any]]]:
        out: dict[int, dict[str, dict[str, Any]]] = {uid: {} for uid in uniq_uids}
        placeholders = ",".join("?" for _ in uniq_uids)
        try:
            rows = c.execute(
                f"SELECT * FROM user_bestiary_codex WHERE user_id IN ({placeholders})",
                tuple(uniq_uids),
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return out
            raise
        for row in rows:
            uid_r = int(row["user_id"] or 0)
            sp_id = str(row["species_id"] or "").strip()
            if uid_r in out and sp_id:
                out[uid_r][sp_id] = _hydrate_bestiary_row(row, include_history=False)
        return out

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def record_bestiary_progress(
    session_id: int | None,
    user_ids: Sequence[int],
    species_id: str,
    *,
    genre_family: str = "fantasy",
    stage: str = "sighted",
    defeated: bool = False,
    pacified: bool = False,
    tier_rank: int = 1,
    discovered_weaknesses: Sequence[str] = (),
    discovered_resistances: Sequence[str] = (),
    discovered_immunities: Sequence[str] = (),
    discovered_moves: Sequence[str] = (),
    turn_number: int | None = None,
    increment_sighted: bool = True,
    conn: Any = None,
) -> dict[str, Any]:
    """
    Records Bestiary progress in both rollback-safe `session_bestiary_records` (when `session_id`
    is set) and monotonic account-wide `user_bestiary_codex` (for each user in `user_ids`).
    """
    sp_id = str(species_id or "").strip()
    sid_val = int(session_id) if session_id and int(session_id) > 0 else None
    uid_list = _normalize_user_ids(user_ids)
    eff_genre = str(genre_family or "fantasy").strip().lower() or "fantasy"
    norm_stage = str(stage or "sighted").strip().lower()
    eff_defeated = bool(defeated) or norm_stage == "defeated"
    eff_pacified = bool(pacified) or norm_stage == "pacified"
    if norm_stage in ("defeated", "pacified"):
        req_stage = "sighted"
    elif norm_stage in _BESTIARY_STAGE_RANK and norm_stage != "undiscovered":
        req_stage = norm_stage
    else:
        req_stage = "sighted"
    eff_tier = max(1, int(tier_rank or 1))

    if not sp_id or (sid_val is None and not uid_list):
        return {
            "updated": False,
            "species_id": sp_id,
            "session_stage": "undiscovered",
            "account_stage": "undiscovered",
        }

    now = time.time()

    def _run(c: sqlite3.Connection) -> dict[str, Any]:
        eff_turn = _resolve_effective_turn(c, sid_val, turn_number)
        session_stage = "undiscovered"
        account_stage = "undiscovered"

        if sid_val is not None:
            existing_sess = c.execute(
                "SELECT * FROM session_bestiary_records WHERE session_id = ? AND species_id = ?",
                (sid_val, sp_id),
            ).fetchone()
            if not existing_sess:
                new_sighted = 1
                new_defeated = 1 if eff_defeated else 0
                new_pacified = 1 if eff_pacified else 0
                new_tier = eff_tier
                new_weak = _merge_str_list([], discovered_weaknesses)
                new_res = _merge_str_list([], discovered_resistances)
                new_imm = _merge_str_list([], discovered_immunities)
                new_moves = _merge_str_list([], discovered_moves)
                new_stage = _compute_bestiary_stage(
                    "undiscovered", req_stage, new_defeated, new_pacified, new_tier
                )
                snap = {
                    "turn": eff_turn,
                    "unlock_stage": new_stage,
                    "times_sighted": new_sighted,
                    "times_defeated": new_defeated,
                    "times_pacified": new_pacified,
                    "highest_tier_seen": new_tier,
                    "discovered_weaknesses": new_weak,
                    "discovered_resistances": new_res,
                    "discovered_immunities": new_imm,
                    "discovered_moves": new_moves,
                }
                c.execute(
                    """INSERT INTO session_bestiary_records (
                        session_id, species_id, genre_family, unlock_stage,
                        times_sighted, times_defeated, times_pacified, highest_tier_seen,
                        first_turn, turn_updated,
                        discovered_weaknesses_json, discovered_resistances_json,
                        discovered_immunities_json, discovered_moves_json, stage_history_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sid_val,
                        sp_id,
                        eff_genre,
                        new_stage,
                        new_sighted,
                        new_defeated,
                        new_pacified,
                        new_tier,
                        eff_turn,
                        eff_turn,
                        json.dumps(new_weak),
                        json.dumps(new_res),
                        json.dumps(new_imm),
                        json.dumps(new_moves),
                        json.dumps([snap]),
                    ),
                )
                session_stage = new_stage
            else:
                prev_stage = str(existing_sess["unlock_stage"] or "sighted").strip().lower()
                new_sighted = int(existing_sess["times_sighted"] or 1) + (
                    1 if (norm_stage == "sighted" and increment_sighted) else 0
                )
                new_defeated = int(existing_sess["times_defeated"] or 0) + (1 if eff_defeated else 0)
                new_pacified = int(existing_sess["times_pacified"] or 0) + (1 if eff_pacified else 0)
                new_tier = max(int(existing_sess["highest_tier_seen"] or 1), eff_tier)
                new_weak = _merge_str_list(
                    existing_sess["discovered_weaknesses_json"], discovered_weaknesses
                )
                new_res = _merge_str_list(
                    existing_sess["discovered_resistances_json"], discovered_resistances
                )
                new_imm = _merge_str_list(
                    existing_sess["discovered_immunities_json"], discovered_immunities
                )
                new_moves = _merge_str_list(
                    existing_sess["discovered_moves_json"], discovered_moves
                )
                new_stage = _compute_bestiary_stage(
                    prev_stage, req_stage, new_defeated, new_pacified, new_tier
                )
                raw_hist = _deserialize_json_field(existing_sess["stage_history_json"], [])
                def _hist_turn_w(entry: Any) -> int:
                    try:
                        return int(entry.get("turn", 0))
                    except (TypeError, ValueError):
                        return 0

                snap = {
                    "turn": eff_turn,
                    "unlock_stage": new_stage,
                    "times_sighted": new_sighted,
                    "times_defeated": new_defeated,
                    "times_pacified": new_pacified,
                    "highest_tier_seen": new_tier,
                    "discovered_weaknesses": new_weak,
                    "discovered_resistances": new_res,
                    "discovered_immunities": new_imm,
                    "discovered_moves": new_moves,
                }
                hist = [h for h in raw_hist if isinstance(h, dict)] if isinstance(raw_hist, list) else []
                replaced_same_turn = False
                for _hi, _h_entry in enumerate(hist):
                    if _hist_turn_w(_h_entry) == eff_turn:
                        hist[_hi] = snap
                        replaced_same_turn = True
                        break
                if not replaced_same_turn:
                    hist.append(snap)
                hist.sort(key=_hist_turn_w)
                existing_ft = existing_sess["first_turn"]
                new_first_turn = (
                    min(int(existing_ft), eff_turn)
                    if existing_ft is not None
                    else eff_turn
                )
                new_turn_updated = max(int(existing_sess["turn_updated"] or 0), eff_turn)
                c.execute(
                    """UPDATE session_bestiary_records
                       SET genre_family = ?,
                           unlock_stage = ?,
                           times_sighted = ?,
                           times_defeated = ?,
                           times_pacified = ?,
                           highest_tier_seen = ?,
                           first_turn = ?,
                           turn_updated = ?,
                           discovered_weaknesses_json = ?,
                           discovered_resistances_json = ?,
                           discovered_immunities_json = ?,
                           discovered_moves_json = ?,
                           stage_history_json = ?
                       WHERE session_id = ? AND species_id = ?""",
                    (
                        str(existing_sess["genre_family"] or "").strip().lower() or eff_genre,
                        new_stage,
                        new_sighted,
                        new_defeated,
                        new_pacified,
                        new_tier,
                        new_first_turn,
                        new_turn_updated,
                        json.dumps(new_weak),
                        json.dumps(new_res),
                        json.dumps(new_imm),
                        json.dumps(new_moves),
                        json.dumps(hist),
                        sid_val,
                        sp_id,
                    ),
                )
                session_stage = new_stage

        for uid in uid_list:
            existing_user = c.execute(
                "SELECT * FROM user_bestiary_codex WHERE user_id = ? AND species_id = ?",
                (uid, sp_id),
            ).fetchone()
            if not existing_user:
                u_sighted = 1
                u_defeated = 1 if eff_defeated else 0
                u_pacified = 1 if eff_pacified else 0
                u_tier = eff_tier
                u_weak = _merge_str_list([], discovered_weaknesses)
                u_res = _merge_str_list([], discovered_resistances)
                u_imm = _merge_str_list([], discovered_immunities)
                u_moves = _merge_str_list([], discovered_moves)
                u_stage = _compute_bestiary_stage(
                    "undiscovered", req_stage, u_defeated, u_pacified, u_tier
                )
                c.execute(
                    """INSERT INTO user_bestiary_codex (
                        user_id, species_id, genre_family, unlock_stage,
                        times_sighted, times_defeated, times_pacified, highest_tier_seen,
                        discovered_weaknesses_json, discovered_resistances_json,
                        discovered_immunities_json, discovered_moves_json,
                        first_discovered_at, updated_at, first_session_id, first_turn
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        uid,
                        sp_id,
                        eff_genre,
                        u_stage,
                        u_sighted,
                        u_defeated,
                        u_pacified,
                        u_tier,
                        json.dumps(u_weak),
                        json.dumps(u_res),
                        json.dumps(u_imm),
                        json.dumps(u_moves),
                        now,
                        now,
                        sid_val,
                        eff_turn if sid_val is not None else None,
                    ),
                )
                _stamp_session_bestiary_meta(
                    c,
                    sid_val,
                    uid,
                    sp_id,
                    first_t=eff_turn,
                    mastered_t=eff_turn if u_stage == "mastered" else None,
                )
                if _BESTIARY_STAGE_RANK.get(u_stage, 0) > _BESTIARY_STAGE_RANK.get(account_stage, 0):
                    account_stage = u_stage
            else:
                prev_u_stage = str(existing_user["unlock_stage"] or "sighted").strip().lower()
                u_sighted = int(existing_user["times_sighted"] or 1) + (
                    1 if (norm_stage == "sighted" and increment_sighted) else 0
                )
                u_defeated = int(existing_user["times_defeated"] or 0) + (1 if eff_defeated else 0)
                u_pacified = int(existing_user["times_pacified"] or 0) + (1 if eff_pacified else 0)
                u_tier = max(int(existing_user["highest_tier_seen"] or 1), eff_tier)
                u_weak = _merge_str_list(
                    existing_user["discovered_weaknesses_json"], discovered_weaknesses
                )
                u_res = _merge_str_list(
                    existing_user["discovered_resistances_json"], discovered_resistances
                )
                u_imm = _merge_str_list(
                    existing_user["discovered_immunities_json"], discovered_immunities
                )
                u_moves = _merge_str_list(
                    existing_user["discovered_moves_json"], discovered_moves
                )
                u_stage = _compute_bestiary_stage(
                    prev_u_stage, req_stage, u_defeated, u_pacified, u_tier
                )
                c.execute(
                    """UPDATE user_bestiary_codex
                       SET genre_family = ?,
                           unlock_stage = ?,
                           times_sighted = ?,
                           times_defeated = ?,
                           times_pacified = ?,
                           highest_tier_seen = ?,
                           discovered_weaknesses_json = ?,
                           discovered_resistances_json = ?,
                           discovered_immunities_json = ?,
                           discovered_moves_json = ?,
                           updated_at = ?
                       WHERE user_id = ? AND species_id = ?""",
                    (
                        str(existing_user["genre_family"] or "").strip().lower() or eff_genre,
                        u_stage,
                        u_sighted,
                        u_defeated,
                        u_pacified,
                        u_tier,
                        json.dumps(u_weak),
                        json.dumps(u_res),
                        json.dumps(u_imm),
                        json.dumps(u_moves),
                        now,
                        uid,
                        sp_id,
                    ),
                )
                if prev_u_stage != "mastered" and u_stage == "mastered" and u_sighted <= 1:
                    f_turn = (
                        int(existing_user["first_turn"])
                        if existing_user["first_turn"] is not None
                        else eff_turn
                    )
                    _stamp_session_bestiary_meta(
                        c,
                        sid_val,
                        uid,
                        sp_id,
                        first_t=f_turn,
                        mastered_t=eff_turn,
                    )
                if _BESTIARY_STAGE_RANK.get(u_stage, 0) > _BESTIARY_STAGE_RANK.get(account_stage, 0):
                    account_stage = u_stage

        return {
            "updated": True,
            "species_id": sp_id,
            "session_stage": session_stage,
            "account_stage": account_stage,
            "turn_number": eff_turn,
        }

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def session_has_bestiary_mastery(
    session_id: int | None,
    species_id: str,
    *,
    conn: Any = None,
) -> bool:
    """Returns True strictly when `species_id` is `mastered` inside the current session."""
    sp_id = str(species_id or "").strip()
    if not session_id or int(session_id) <= 0 or not sp_id:
        return False

    def _run(c: sqlite3.Connection) -> bool:
        try:
            row = c.execute(
                "SELECT unlock_stage FROM session_bestiary_records WHERE session_id = ? AND species_id = ?",
                (int(session_id), sp_id),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).lower():
                return False
            raise
        if not row:
            return False
        return str(row["unlock_stage"] or "").strip().lower() == "mastered"

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)
