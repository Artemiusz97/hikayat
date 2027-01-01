from __future__ import annotations
"""
Normalized SQLite Persistence for Entity Contracts, Grudge Nemeses, Snapshots & Compendium (Layer 3).

Tables (Migration v52):
- `session_entity_contracts`: Active/severed/spurned player & Special Agent pacts per session.
- `session_contract_grudges`: Violently severed Stage 2 Grudge Nemesis & Soul Scar tracking.
- `session_contract_turn_snapshots`: Turn-indexed contract & grudge snapshots for rollback & retry idempotency.
- `user_patron_compendium`: Account-wide Patron mastery & Folklore Encyclopedia badge tracking.
"""

import json
import logging
import sqlite3
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import db
from ..core import (
    UnitOfWork,
    _restore_session_table_rows,
    get_conn,
    uow_cache_get,
    uow_cache_set,
    uow_fast_copy,
)

log = logging.getLogger(__name__)

ENTITY_CONTRACTS_V52_DDL: Tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS session_entity_contracts (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id          INTEGER NOT NULL,
        character_id        INTEGER DEFAULT NULL,
        contract_key        TEXT NOT NULL,
        patron_id           TEXT NOT NULL,
        source_pool         TEXT NOT NULL DEFAULT 'bespoke',
        codex_id            TEXT NOT NULL DEFAULT '',
        entity_name         TEXT NOT NULL,
        element             TEXT NOT NULL DEFAULT 'aether',
        synergy_stat        TEXT NOT NULL DEFAULT 'INT',
        holder_type         TEXT NOT NULL DEFAULT 'player',
        holder_id           TEXT NOT NULL,
        status              TEXT NOT NULL DEFAULT 'active',
        tier                INTEGER NOT NULL DEFAULT 1,
        resonance_xp        INTEGER NOT NULL DEFAULT 0,
        appraisal_state     TEXT NOT NULL DEFAULT 'neutral',
        breach_stage        INTEGER NOT NULL DEFAULT 0,
        unpaid_blood_debt   INTEGER NOT NULL DEFAULT 0,
        bound_gear_item_id  INTEGER DEFAULT NULL,
        bound_gear_slot     TEXT NOT NULL DEFAULT '',
        taboo_id            TEXT NOT NULL DEFAULT '',
        tithe_schedule_json TEXT NOT NULL DEFAULT '{}',
        stat_locks_json     TEXT NOT NULL DEFAULT '{}',
        metadata_json       TEXT NOT NULL DEFAULT '{}',
        turn_signed         INTEGER NOT NULL DEFAULT 1,
        turn_updated        INTEGER NOT NULL DEFAULT 1,
        created_at          REAL NOT NULL,
        updated_at          REAL NOT NULL,
        UNIQUE(session_id, contract_key)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_entity_contracts_sess_holder ON session_entity_contracts(session_id, holder_type, holder_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_entity_contracts_sess_patron ON session_entity_contracts(session_id, patron_id, tier, status)",
    "CREATE INDEX IF NOT EXISTS idx_entity_contracts_char ON session_entity_contracts(character_id, status)",
    """CREATE TABLE IF NOT EXISTS session_contract_grudges (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id          INTEGER NOT NULL,
        character_id        INTEGER DEFAULT NULL,
        grudge_key          TEXT NOT NULL,
        patron_id           TEXT NOT NULL,
        entity_name         TEXT NOT NULL,
        holder_id           TEXT NOT NULL,
        status              TEXT NOT NULL DEFAULT 'active',
        soul_scar_active    INTEGER NOT NULL DEFAULT 1,
        nemesis_spawned     INTEGER NOT NULL DEFAULT 0,
        metadata_json       TEXT NOT NULL DEFAULT '{}',
        severance_turn      INTEGER NOT NULL DEFAULT 1,
        resolved_turn       INTEGER DEFAULT NULL,
        created_at          REAL NOT NULL,
        updated_at          REAL NOT NULL,
        UNIQUE(session_id, grudge_key)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_contract_grudges_sess_holder ON session_contract_grudges(session_id, holder_id, status)",
    """CREATE TABLE IF NOT EXISTS session_contract_turn_snapshots (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id          INTEGER NOT NULL,
        turn_number         INTEGER NOT NULL,
        contracts_json      TEXT NOT NULL DEFAULT '[]',
        grudges_json        TEXT NOT NULL DEFAULT '[]',
        created_at          REAL NOT NULL,
        UNIQUE(session_id, turn_number)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_contract_snaps_sess_turn ON session_contract_turn_snapshots(session_id, turn_number)",
    """CREATE TABLE IF NOT EXISTS user_patron_compendium (
        id                      INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id                 INTEGER NOT NULL,
        patron_id               TEXT NOT NULL,
        source_pool             TEXT NOT NULL DEFAULT 'bespoke',
        codex_id                TEXT NOT NULL DEFAULT '',
        entity_name             TEXT NOT NULL DEFAULT '',
        max_tier_reached        INTEGER NOT NULL DEFAULT 1,
        times_signed            INTEGER NOT NULL DEFAULT 1,
        times_invoked           INTEGER NOT NULL DEFAULT 0,
        times_severed           INTEGER NOT NULL DEFAULT 0,
        is_currently_contracted INTEGER NOT NULL DEFAULT 1,
        metadata_json           TEXT NOT NULL DEFAULT '{}',
        first_discovered_at     REAL NOT NULL,
        updated_at              REAL NOT NULL,
        UNIQUE(user_id, patron_id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_user_patron_comp_uid ON user_patron_compendium(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_patron_comp_codex ON user_patron_compendium(user_id, codex_id)",
    "ALTER TABLE inventory ADD COLUMN is_pact_locked INTEGER DEFAULT 0",
    "ALTER TABLE inventory ADD COLUMN linked_contract_key TEXT DEFAULT ''",
    "CREATE INDEX IF NOT EXISTS idx_inventory_pact_contract ON inventory(linked_contract_key) WHERE linked_contract_key != ''",
)


def _ensure_contracts_v52_tables(conn: sqlite3.Connection) -> None:
    """Self-healing DDL guard for isolated unit tests that bypass full migrations."""
    def _check(c: sqlite3.Connection) -> None:
        row = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='session_entity_contracts' LIMIT 1"
        ).fetchone()
        if row is not None:
            return
        for sql in ENTITY_CONTRACTS_V52_DDL:
            try:
                c.execute(sql)
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise

    from ..core import ensure_table_group_once
    ensure_table_group_once(conn, "contracts_v52", _check)


def build_contract_key(session_id: int, holder_id: str | int, patron_id: str) -> str:
    return f"pact_{int(session_id)}_{str(holder_id).strip()}_{str(patron_id).strip()}"


def build_grudge_key(session_id: int, holder_id: str | int, patron_id: str) -> str:
    return f"grudge_{int(session_id)}_{str(holder_id).strip()}_{str(patron_id).strip()}"


def _hydrate_contract_row(row: sqlite3.Row | Dict[str, Any]) -> Dict[str, Any]:
    d = dict(row)
    for j_col, out_col in (
        ("tithe_schedule_json", "tithe_schedule"),
        ("stat_locks_json", "stat_locks"),
        ("metadata_json", "metadata"),
    ):
        raw = d.get(j_col)
        if isinstance(raw, str):
            try:
                d[out_col] = json.loads(raw) if raw.strip() else {}
            except Exception:
                d[out_col] = {}
        elif isinstance(raw, dict):
            d[out_col] = dict(raw)
        else:
            d[out_col] = {}
    return d


def _query_player_pacts(
    c: sqlite3.Connection,
    session_ids_json: str,
    hid: str,
    *,
    character_id: Optional[int] = None,
    include_inactive: bool = False,
) -> List[Dict[str, Any]]:
    _ensure_contracts_v52_tables(c)
    status_clause = "" if include_inactive else " AND status = 'active'"
    if character_id is not None:
        rows = c.execute(
            f"""SELECT * FROM session_entity_contracts
                WHERE session_id IN (SELECT value FROM json_each(?))
                  AND holder_type = 'player'{status_clause}
                  AND (holder_id = ? OR character_id = ?)
                ORDER BY id ASC""",
            (session_ids_json, hid, int(character_id)),
        ).fetchall()
    else:
        rows = c.execute(
            f"""SELECT * FROM session_entity_contracts
                WHERE session_id IN (SELECT value FROM json_each(?))
                  AND holder_type = 'player'{status_clause}
                  AND holder_id = ?
                ORDER BY id ASC""",
            (session_ids_json, hid),
        ).fetchall()
    return [_hydrate_contract_row(r) for r in rows]


def _load_raw_session_contracts(
    session_id: int,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Canonical UoW-cached loader for all entity contract rows in `session_id`."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_entity_contracts", sid)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: sqlite3.Connection) -> List[Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        rows = c.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? ORDER BY id ASC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, res, conn=c, copy_value=True)
        return res

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def _load_raw_session_grudges(
    session_id: int,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Canonical UoW-cached loader for all contract grudge rows in `session_id`."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_contract_grudges", sid)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: sqlite3.Connection) -> List[Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        rows = c.execute(
            "SELECT * FROM session_contract_grudges WHERE session_id = ? ORDER BY id ASC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, res, conn=c, copy_value=True)
        return res

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def get_player_active_pacts(
    session_id: int,
    user_id: int | str,
    *,
    character_id: Optional[int] = None,
    include_inactive: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Returns active Entity Contracts for a specific player (`holder_id=str(user_id)`) in `session_id`."""
    if not session_id or user_id is None:
        return []
    sid = int(session_id)
    hid = str(user_id).strip()
    cache_key = ("player_active_pacts", sid, hid, character_id, bool(include_inactive))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    raw_rows = _load_raw_session_contracts(sid, conn=conn)
    cid_int = int(character_id) if character_id is not None else None
    res: List[Dict[str, Any]] = []
    for r in raw_rows:
        if str(r.get("holder_type") or "") != "player":
            continue
        if not include_inactive and str(r.get("status") or "") != "active":
            continue
        r_hid = str(r.get("holder_id") or "")
        if cid_int is not None:
            r_cid = r.get("character_id")
            if r_hid != hid and (r_cid is None or int(r_cid) != cid_int):
                continue
        elif r_hid != hid:
            continue
        res.append(_hydrate_contract_row(r))
    uow_cache_set(cache_key, res, conn=conn, copy_value=True)
    return res


def get_sessions_player_pacts_and_grudges_batch(
    session_ids: Iterable[int],
    user_id: int | str,
    *,
    character_id: Optional[int] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[int, List[Dict[str, Any]]]]:
    """Batch-loads active player pacts and active grudges across multiple sessions in two queries."""
    sids = list(dict.fromkeys(int(s) for s in (session_ids or []) if s))
    if not sids or user_id is None:
        return {}, {}
    hid = str(user_id).strip()
    sids_json = json.dumps(sids)

    def _run(c: sqlite3.Connection) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[int, List[Dict[str, Any]]]]:
        pacts_by_sid: Dict[int, List[Dict[str, Any]]] = {s: [] for s in sids}
        grudges_by_sid: Dict[int, List[Dict[str, Any]]] = {s: [] for s in sids}

        for hd in _query_player_pacts(c, sids_json, hid, character_id=character_id, include_inactive=False):
            pacts_by_sid.setdefault(int(hd["session_id"]), []).append(hd)

        grudge_rows = c.execute(
            """SELECT * FROM session_contract_grudges
               WHERE session_id IN (SELECT value FROM json_each(?))
                 AND holder_id = ? AND status = 'active'
               ORDER BY id ASC""",
            (sids_json, hid),
        ).fetchall()
        for r in grudge_rows:
            gd = dict(r)
            grudges_by_sid.setdefault(int(gd["session_id"]), []).append(gd)

        return pacts_by_sid, grudges_by_sid

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def get_session_pacts_batch(
    session_id: int,
    *,
    holder_type: Optional[str] = None,
    active_only: bool = True,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Batch-loads contracts in a single query, keyed by `holder_id` (`str(user_id)` or `npc_id`)."""
    if not session_id:
        return {}
    sid = int(session_id)
    cache_key = ("session_pacts_batch", sid, str(holder_type or ""), bool(active_only))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    raw_rows = _load_raw_session_contracts(sid, conn=conn)
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for r in raw_rows:
        if holder_type and str(r.get("holder_type") or "") != str(holder_type):
            continue
        if active_only and str(r.get("status") or "") != "active":
            continue
        hd = _hydrate_contract_row(r)
        grouped.setdefault(str(hd["holder_id"]), []).append(hd)
    uow_cache_set(cache_key, grouped, conn=conn, copy_value=True)
    return grouped


def get_exclusive_tier3_holder(
    session_id: int,
    patron_id: str,
    *,
    exclude_holder_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Checks if a Patron is currently locked in an Exclusive Tier III pact by another holder in `session_id`."""
    if not session_id or not patron_id:
        return None
    sid = int(session_id)
    pid = str(patron_id).strip()

    def _run(c: sqlite3.Connection) -> Optional[Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        if exclude_holder_id:
            row = c.execute(
                """SELECT * FROM session_entity_contracts
                   WHERE session_id = ? AND patron_id = ? AND tier >= 3
                     AND status = 'active' AND holder_id != ?
                   LIMIT 1""",
                (sid, pid, str(exclude_holder_id)),
            ).fetchone()
        else:
            row = c.execute(
                """SELECT * FROM session_entity_contracts
                   WHERE session_id = ? AND patron_id = ? AND tier >= 3 AND status = 'active'
                   LIMIT 1""",
                (sid, pid),
            ).fetchone()
        return _hydrate_contract_row(row) if row else None

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def is_patron_spurned_for_holder(
    session_id: int,
    holder_id: str | int,
    patron_id: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Returns True if `holder_id` violently breached (`status = 'spurned'`) `patron_id` in this session."""
    if not session_id or not patron_id:
        return False
    sid = int(session_id)
    hid = str(holder_id).strip()
    pid = str(patron_id).strip()

    def _run(c: sqlite3.Connection) -> bool:
        _ensure_contracts_v52_tables(c)
        row = c.execute(
            """SELECT 1 FROM session_entity_contracts
               WHERE session_id = ? AND holder_id = ? AND patron_id = ? AND status = 'spurned'
               LIMIT 1""",
            (sid, hid, pid),
        ).fetchone()
        return row is not None

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def upsert_user_patron_compendium(
    user_id: int,
    patron: Dict[str, Any],
    *,
    tier: int = 1,
    signed_delta: int = 0,
    invoked_delta: int = 0,
    severed_delta: int = 0,
    is_currently_contracted: Optional[bool] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    """Updates the account-wide Patron Compendium & Folklore `Contracted` badge table."""
    if not user_id or not isinstance(patron, dict) or not patron.get("patron_id"):
        return
    uid = int(user_id)
    pid = str(patron["patron_id"]).strip()
    now = time.time()

    def _run(c: sqlite3.Connection) -> None:
        _ensure_contracts_v52_tables(c)
        existing = c.execute(
            "SELECT * FROM user_patron_compendium WHERE user_id = ? AND patron_id = ?",
            (uid, pid),
        ).fetchone()
        if existing:
            ex = dict(existing)
            new_max_tier = max(int(ex.get("max_tier_reached") or 1), int(tier or 1))
            new_signed = max(0, int(ex.get("times_signed") or 0) + int(signed_delta))
            new_invoked = max(0, int(ex.get("times_invoked") or 0) + int(invoked_delta))
            new_severed = max(0, int(ex.get("times_severed") or 0) + int(severed_delta))
            cur_flag = int(bool(is_currently_contracted)) if is_currently_contracted is not None else int(ex.get("is_currently_contracted") or 0)
            c.execute(
                """UPDATE user_patron_compendium
                   SET max_tier_reached = ?, times_signed = ?, times_invoked = ?,
                       times_severed = ?, is_currently_contracted = ?, updated_at = ?
                   WHERE id = ?""",
                (new_max_tier, new_signed, new_invoked, new_severed, cur_flag, now, ex["id"]),
            )
        else:
            cur_flag = int(bool(is_currently_contracted)) if is_currently_contracted is not None else 1
            c.execute(
                """INSERT INTO user_patron_compendium (
                       user_id, patron_id, source_pool, codex_id, entity_name,
                       max_tier_reached, times_signed, times_invoked, times_severed,
                       is_currently_contracted, metadata_json, first_discovered_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?)""",
                (
                    uid,
                    pid,
                    str(patron.get("source_pool") or "bespoke"),
                    str(patron.get("codex_id") or ""),
                    str(patron.get("name") or patron.get("display_name") or pid),
                    max(1, int(tier or 1)),
                    max(1, int(signed_delta or 1)),
                    max(0, int(invoked_delta)),
                    max(0, int(severed_delta)),
                    cur_flag,
                    now,
                    now,
                ),
            )

    if conn is not None:
        _run(conn)
    else:
        with get_conn() as c:
            _run(c)


def get_user_patron_compendium(
    user_id: int,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Returns all Patron Compendium entries discovered/contracted across saves by `user_id`."""
    if not user_id:
        return []
    uid = int(user_id)

    def _run(c: sqlite3.Connection) -> List[Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        rows = c.execute(
            "SELECT * FROM user_patron_compendium WHERE user_id = ? ORDER BY first_discovered_at ASC, id ASC",
            (uid,),
        ).fetchall()
        return [dict(r) for r in rows]

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def get_users_contracted_codex_map(
    user_ids: Iterable[int],
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Dict[str, Any]]:
    """Batch-loads `codex_id -> compendium summary` for `build_encyclopedia_payload` (`Contracted` badge)."""
    uids = list(dict.fromkeys(int(u) for u in (user_ids or []) if u))
    if not uids:
        return {}

    def _run(c: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        qmarks = ",".join("?" * len(uids))
        rows = c.execute(
            f"""SELECT codex_id, patron_id, MAX(max_tier_reached) AS max_tier,
                       SUM(times_signed) AS total_signed, SUM(times_invoked) AS total_invoked,
                       MAX(is_currently_contracted) AS active_flag
                FROM user_patron_compendium
                WHERE user_id IN ({qmarks}) AND codex_id != ''
                GROUP BY codex_id""",
            uids,
        ).fetchall()
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            cid = str(r["codex_id"] or "")
            if cid:
                out[cid] = {
                    "codex_id": cid,
                    "patron_id": str(r["patron_id"] or ""),
                    "contracted_ever": True,
                    "max_pact_tier": int(r["max_tier"] or 1),
                    "times_signed": int(r["total_signed"] or 1),
                    "times_invoked": int(r["total_invoked"] or 0),
                    "is_currently_contracted": bool(r["active_flag"]),
                }
        return out

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def _bind_or_update_symbiotic_gear_in_conn(
    conn: sqlite3.Connection,
    user_id: int,
    char: Dict[str, Any],
    patron: Dict[str, Any],
    tier: int,
    contract_key: str,
) -> Tuple[Optional[int], str]:
    """Equips or scales `[Pact-Bound]` symbiotic gear inside an active transaction, enforcing 18-slot locks."""
    from mechanics.items.equipment.slots import normalize_slot_alias, resolve_equip_conflicts
    from mechanics.magic.pacts.appraisal import build_pact_bound_gear_spec

    spec = build_pact_bound_gear_spec(char, patron, tier, contract_key)
    if not spec:
        return None, ""

    char_id = int(char["id"])
    raw_target_slot = str(spec["slot"])
    target_slot = normalize_slot_alias(raw_target_slot, item=spec) or raw_target_slot
    existing_bound = conn.execute(
        "SELECT * FROM inventory WHERE character_id = ? AND linked_contract_key = ? LIMIT 1",
        (char_id, contract_key),
    ).fetchone()
    existing_bound_id = int(existing_bound["id"]) if existing_bound else None

    equipped_rows = conn.execute(
        """SELECT * FROM inventory
           WHERE (character_id = ? OR (character_id IS NULL AND user_id = ?))
             AND equipped = 1 AND slot IS NOT NULL
           ORDER BY id ASC""",
        (char_id, user_id),
    ).fetchall()
    current_eq: Dict[str, Dict[str, Any]] = {}
    for row in equipped_rows:
        rd = dict(row)
        if existing_bound_id is not None and int(rd.get("id") or -1) == existing_bound_id:
            continue
        r_slot = str(rd.get("slot") or "").strip()
        if r_slot == "Shield" and str(rd.get("item_type") or "").strip().lower() == "weapon":
            canon_r_slot = "Off-Hand Weapon"
        else:
            canon_r_slot = normalize_slot_alias(r_slot, item=rd) or r_slot
        if canon_r_slot:
            current_eq[canon_r_slot] = rd

    cand_dict: Dict[str, Any] = {
        **spec,
        "id": existing_bound_id if existing_bound_id is not None else -1,
        "slot": target_slot,
        "is_pact_locked": 1,
        "linked_contract_key": contract_key,
    }
    # Validate all slot & cross-slot conflicts BEFORE executing any SQL UPDATE/INSERT
    displaced = resolve_equip_conflicts(current_eq, target_slot, cand_dict)
    for disp_row in displaced:
        conn.execute("UPDATE inventory SET equipped = 0, slot = NULL WHERE id = ?", (disp_row["id"],))

    if existing_bound:
        conn.execute(
            "UPDATE inventory SET name = ?, effect = ?, equipped = 1, slot = ?, is_pact_locked = 1 WHERE id = ?",
            (spec["name"], spec["effect"], target_slot, existing_bound["id"]),
        )
        return int(existing_bound["id"]), target_slot

    cur = conn.execute(
        """INSERT INTO inventory (
               user_id, character_id, name, item_type, equipped, effect,
               slot_cost, slot, is_quest_locked, linked_quest_id, is_pact_locked, linked_contract_key
           ) VALUES (?, ?, ?, ?, 1, ?, 0, ?, 0, '', 1, ?)""",
        (user_id, char_id, spec["name"], spec["item_type"], spec["effect"], target_slot, contract_key),
    )
    return int(cur.lastrowid), target_slot


def _remove_symbiotic_gear_in_conn(
    conn: sqlite3.Connection,
    contract_key: str,
    bound_gear_item_id: Optional[int] = None,
) -> Optional[str]:
    """Removes `[Pact-Bound]` gear linked to `contract_key` on severance or rollback."""
    removed_slot: Optional[str] = None
    if contract_key:
        row = conn.execute(
            "SELECT id, slot FROM inventory WHERE linked_contract_key = ? LIMIT 1",
            (contract_key,),
        ).fetchone()
        if row:
            removed_slot = row["slot"]
            conn.execute("DELETE FROM inventory WHERE id = ?", (row["id"],))
    if bound_gear_item_id and removed_slot is None:
        row2 = conn.execute(
            "SELECT id, slot FROM inventory WHERE id = ? AND is_pact_locked = 1",
            (int(bound_gear_item_id),),
        ).fetchone()
        if row2:
            removed_slot = row2["slot"]
            conn.execute("DELETE FROM inventory WHERE id = ?", (row2["id"],))
    return removed_slot


def sign_entity_contract(
    session_id: int,
    user_id: int,
    patron: Dict[str, Any],
    *,
    tier: int = 1,
    turn_number: int = 1,
    current_day: int = 1,
    is_deaths_door: bool = False,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Atomically validates slots, base-stat minimums, Tier III exclusivity, and signs a player Entity Contract."""
    from mechanics.magic.pacts.appraisal import (
        can_afford_stat_locks,
        compute_tier_locks_for_patron,
        evaluate_patron_appraisal,
        get_pact_slot_capacity,
    )
    from mechanics.magic.pacts.catalog import ensure_pact_spells_registered

    ensure_pact_spells_registered()
    sid = int(session_id)
    uid = int(user_id)
    hid = str(uid)
    if isinstance(patron, str):
        from mechanics.magic.pacts.catalog import get_patron_by_id
        patron_dict = get_patron_by_id(patron)
        if not patron_dict:
            raise ValueError(f"Unknown patron id: {patron}")
        patron = patron_dict
    pid = str(patron.get("patron_id") or "").strip()
    if not pid:
        raise ValueError("Invalid Patron definition.")

    with UnitOfWork() as conn:
        _ensure_contracts_v52_tables(conn)
        # Load raw DB character row so base stats & max_hp are exact
        char_row = conn.execute(
            """SELECT * FROM characters
               WHERE user_id = ? AND (active_session_id = ? OR is_active = 1)
               ORDER BY CASE WHEN active_session_id = ? THEN 0 ELSE 1 END ASC, id DESC
               LIMIT 1""",
            (uid, sid, sid),
        ).fetchone()
        if not char_row:
            raise ValueError("No active character found for user.")
        raw_char = dict(char_row)
        char_id = int(raw_char["id"])

        if is_patron_spurned_for_holder(sid, hid, pid, conn=conn):
            raise ValueError(f"{patron.get('name', 'This entity')} has permanently Spurned you after a violent breach.")

        active_pacts = get_player_active_pacts(sid, uid, character_id=char_id, conn=conn)
        if any(p["patron_id"] == pid for p in active_pacts):
            raise ValueError(f"You already hold an active contract with {patron.get('name', pid)}.")

        slot_cap = get_pact_slot_capacity(raw_char)
        if len(active_pacts) >= slot_cap:
            raise ValueError(
                f"Pact Slot capacity reached ({len(active_pacts)}/{slot_cap}). Sever an existing contract first."
            )

        appraisal = evaluate_patron_appraisal(raw_char, patron, is_deaths_door=is_deaths_door)
        if isinstance(extra_metadata, dict):
            h_ov = str(extra_metadata.get("haggle_appraisal_override") or "").strip().lower()
            if h_ov in ("favored", "neutral", "disdained"):
                from mechanics.magic.pacts.appraisal import APPRAISAL_COST_MULTIPLIERS
                appraisal["state"] = h_ov
                appraisal["cost_mult"] = APPRAISAL_COST_MULTIPLIERS[h_ov]
                appraisal["upfront_tier_cap"] = 3 if h_ov == "favored" else 1
                appraisal["max_unlocked_tier"] = 2 if h_ov == "disdained" else 3
        req_tier = max(1, min(3, int(tier or 1)))
        if req_tier > int(appraisal["upfront_tier_cap"]):
            raise ValueError(
                f"Upfront Tier {req_tier} requires 'Favored' appraisal (current: {appraisal['state'].title()})."
            )
        if req_tier > int(appraisal["max_unlocked_tier"]):
            raise ValueError(f"{patron.get('name', 'Patron')} disdains you and refuses Tier III Exclusive binding.")

        if req_tier >= 3:
            ex_holder = get_exclusive_tier3_holder(sid, pid, exclude_holder_id=hid, conn=conn)
            if ex_holder:
                holder_label = (ex_holder.get("metadata") or {}).get("holder_name") or ex_holder["holder_id"]
                raise ValueError(
                    f"{patron.get('name', 'Patron')}'s Exclusive Core (Tier III) is already bound to {holder_label}."
                )

        stat_locks, hp_lock_pct = compute_tier_locks_for_patron(patron, req_tier, appraisal["state"])
        ok_stats, stat_err = can_afford_stat_locks(raw_char, stat_locks, active_pacts)
        if not ok_stats:
            raise ValueError(stat_err)

        ckey = build_contract_key(sid, hid, pid)
        gear_item_id, gear_slot = _bind_or_update_symbiotic_gear_in_conn(
            conn, uid, raw_char, patron, req_tier, ckey
        )

        costs = patron.get("costs") or {}
        tithe_cfg = costs.get("tithe")
        tithe_schedule: Dict[str, Any] = {}
        if isinstance(tithe_cfg, dict) and tithe_cfg.get("interval_days"):
            interval = max(1, int(tithe_cfg["interval_days"]))
            tithe_schedule = {
                "interval_days": interval,
                "next_due_day": int(current_day) + interval,
                "last_fed_day": int(current_day),
                "label": str(tithe_cfg.get("label") or "Patron Offering"),
                "credit_fallback": int(tithe_cfg.get("credit_fallback") or 50),
                "item_keywords": list(tithe_cfg.get("item_keywords") or []),
                "appeasement_tags": list(tithe_cfg.get("appeasement_tags") or []),
            }

        meta_dict: Dict[str, Any] = {
            "max_hp_lock_pct": hp_lock_pct,
            "regulated": bool(patron.get("regulated", True)),
            "daily_charges_used": 0,
            "last_charge_reset_day": int(current_day),
            "zero_minute_used_day": 0,
            "appraisal_quote": appraisal["quote"],
            "holder_name": str(raw_char.get("name") or "Player"),
        }
        if extra_metadata:
            meta_dict.update(extra_metadata)

        now = time.time()
        conn.execute(
            """INSERT INTO session_entity_contracts (
                   session_id, character_id, contract_key, patron_id, source_pool, codex_id,
                   entity_name, element, synergy_stat, holder_type, holder_id, status,
                   tier, resonance_xp, appraisal_state, breach_stage, unpaid_blood_debt,
                   bound_gear_item_id, bound_gear_slot, taboo_id, tithe_schedule_json,
                   stat_locks_json, metadata_json, turn_signed, turn_updated, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'player', ?, 'active', ?, 0, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, contract_key) DO UPDATE SET
                   character_id = excluded.character_id,
                   status = 'active',
                   tier = excluded.tier,
                   appraisal_state = excluded.appraisal_state,
                   breach_stage = 0,
                   unpaid_blood_debt = 0,
                   bound_gear_item_id = excluded.bound_gear_item_id,
                   bound_gear_slot = excluded.bound_gear_slot,
                   tithe_schedule_json = excluded.tithe_schedule_json,
                   stat_locks_json = excluded.stat_locks_json,
                   metadata_json = excluded.metadata_json,
                   turn_signed = excluded.turn_signed,
                   turn_updated = excluded.turn_updated,
                   updated_at = excluded.updated_at""",
            (
                sid,
                char_id,
                ckey,
                pid,
                str(patron.get("source_pool") or "bespoke"),
                str(patron.get("codex_id") or ""),
                str(patron.get("name") or patron.get("display_name") or pid),
                str(patron.get("element") or "aether"),
                str(patron.get("synergy_stat") or "INT"),
                hid,
                req_tier,
                appraisal["state"],
                gear_item_id,
                gear_slot,
                str(costs.get("taboo_id") or ""),
                json.dumps(tithe_schedule),
                json.dumps(stat_locks),
                json.dumps(meta_dict),
                int(turn_number),
                int(turn_number),
                now,
                now,
            ),
        )

        # Clamp stored characters.hp if derived max_hp dropped below current hp
        eff_char = db.get_character(uid, session_id=sid)
        if eff_char and int(raw_char.get("hp") or 0) > int(eff_char.get("max_hp") or 100):
            conn.execute(
                "UPDATE characters SET hp = ? WHERE id = ?",
                (int(eff_char["max_hp"]), char_id),
            )

        upsert_user_patron_compendium(
            uid, patron, tier=req_tier, signed_delta=1, is_currently_contracted=True, conn=conn
        )
        created_row = conn.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? AND contract_key = ?",
            (sid, ckey),
        ).fetchone()
        result = _hydrate_contract_row(created_row)
        if gear_slot:
            try:
                from .inventory import _sync_post_equipment_mutation
                _sync_post_equipment_mutation(
                    uid,
                    changed_slot=gear_slot,
                    character_id=char_id,
                    session_id=sid,
                    raise_on_error=False,
                )
            except Exception:
                pass

    return result


def seed_npc_entity_contract(
    session_id: int,
    npc_id: str,
    npc_name: str,
    patron: Dict[str, Any],
    *,
    tier: int = 1,
    turn_number: int = 0,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Registers a pre-contracted Special Agent's pact in `session_entity_contracts` (respecting Tier III uniqueness)."""
    if not session_id or not npc_id or not isinstance(patron, dict):
        return None
    sid = int(session_id)
    hid = str(npc_id).strip()
    pid = str(patron.get("patron_id") or "").strip()
    eff_tier = max(1, min(3, int(tier or 1)))

    def _run(c: sqlite3.Connection) -> Optional[Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        if eff_tier >= 3 and get_exclusive_tier3_holder(sid, pid, exclude_holder_id=hid, conn=c):
            return None
        ckey = build_contract_key(sid, hid, pid)
        now = time.time()
        meta = {
            "holder_name": str(npc_name or hid),
            "regulated": bool(patron.get("regulated", True)),
            "daily_charges_used": 0,
        }
        c.execute(
            """INSERT OR IGNORE INTO session_entity_contracts (
                   session_id, character_id, contract_key, patron_id, source_pool, codex_id,
                   entity_name, element, synergy_stat, holder_type, holder_id, status,
                   tier, resonance_xp, appraisal_state, breach_stage, unpaid_blood_debt,
                   bound_gear_item_id, bound_gear_slot, taboo_id, tithe_schedule_json,
                   stat_locks_json, metadata_json, turn_signed, turn_updated, created_at, updated_at
               ) VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, 'npc', ?, 'active', ?, 0, 'favored', 0, 0, NULL, '', ?, '{}', '{}', ?, ?, ?, ?, ?)""",
            (
                sid,
                ckey,
                pid,
                str(patron.get("source_pool") or "bespoke"),
                str(patron.get("codex_id") or ""),
                str(patron.get("name") or pid),
                str(patron.get("element") or "aether"),
                str(patron.get("synergy_stat") or "INT"),
                hid,
                eff_tier,
                str((patron.get("costs") or {}).get("taboo_id") or ""),
                json.dumps(meta),
                int(turn_number),
                int(turn_number),
                now,
                now,
            ),
        )
        row = c.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? AND contract_key = ?",
            (sid, ckey),
        ).fetchone()
        return _hydrate_contract_row(row) if row else None

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def upgrade_entity_contract_tier(
    session_id: int,
    user_id: int,
    patron_id: str,
    patron: Dict[str, Any],
    *,
    target_tier: Optional[int] = None,
    turn_number: int = 1,
    xp_thresholds: Optional[Dict[int, int]] = None,
    compute_locks_fn: Optional[Callable[..., Any]] = None,
    can_afford_locks_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Upgrades an active Pact to Tier II or Tier III (checking Resonance XP, Appraisal cap, stat locks & exclusivity)."""
    if xp_thresholds is None or compute_locks_fn is None or can_afford_locks_fn is None:
        from mechanics.magic.pacts.appraisal import (
            RESONANCE_XP_THRESHOLDS,
            can_afford_stat_locks,
            compute_tier_locks_for_patron,
        )
        eff_thresholds = xp_thresholds if xp_thresholds is not None else RESONANCE_XP_THRESHOLDS
        eff_compute_locks = compute_locks_fn if compute_locks_fn is not None else compute_tier_locks_for_patron
        eff_can_afford = can_afford_locks_fn if can_afford_locks_fn is not None else can_afford_stat_locks
    else:
        eff_thresholds = xp_thresholds
        eff_compute_locks = compute_locks_fn
        eff_can_afford = can_afford_locks_fn

    sid = int(session_id)
    uid = int(user_id)
    hid = str(uid)
    pid = str(patron_id).strip()

    with UnitOfWork() as conn:
        _ensure_contracts_v52_tables(conn)
        active = get_player_active_pacts(sid, uid, conn=conn)
        current = next((p for p in active if p["patron_id"] == pid), None)
        if not current:
            raise ValueError("No active contract found for that Patron.")
        if int(current.get("breach_stage") or 0) >= 1:
            raise ValueError("Cannot deepen a contract while the Patron is Displeased (Stage 1 Breach).")

        cur_tier = int(current.get("tier") or 1)
        next_tier = int(target_tier) if target_tier is not None else (cur_tier + 1)
        if next_tier <= cur_tier or next_tier > 3:
            raise ValueError("Contract is already at maximum available Tier.")

        app_state = str(current.get("appraisal_state") or "neutral").lower()
        if app_state == "disdained" and next_tier >= 3:
            raise ValueError(f"{current['entity_name']} disdains you and refuses Exclusive Tier III binding.")

        req_xp = eff_thresholds.get(next_tier, 99)
        if app_state != "favored" and int(current.get("resonance_xp") or 0) < req_xp:
            raise ValueError(
                f"Insufficient Pact Resonance ({current.get('resonance_xp', 0)}/{req_xp}) for Tier {next_tier}."
            )

        if next_tier >= 3:
            ex_holder = get_exclusive_tier3_holder(sid, pid, exclude_holder_id=hid, conn=conn)
            if ex_holder:
                holder_label = (ex_holder.get("metadata") or {}).get("holder_name") or ex_holder["holder_id"]
                raise ValueError(f"{current['entity_name']} Tier III Exclusive Core is currently held by {holder_label}.")

        char_row = conn.execute(
            "SELECT * FROM characters WHERE id = ? LIMIT 1",
            (current.get("character_id"),),
        ).fetchone() or conn.execute(
            "SELECT * FROM characters WHERE user_id = ? ORDER BY is_active DESC, id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        raw_char = dict(char_row)

        stat_locks, hp_lock_pct = eff_compute_locks(patron, next_tier, app_state)
        ok_stats, stat_err = eff_can_afford(
            raw_char, stat_locks, active, replacing_contract_key=current["contract_key"]
        )
        if not ok_stats:
            raise ValueError(stat_err)

        gear_item_id, gear_slot = _bind_or_update_symbiotic_gear_in_conn(
            conn, uid, raw_char, patron, next_tier, current["contract_key"]
        )
        meta = dict(current.get("metadata") or {})
        meta["max_hp_lock_pct"] = hp_lock_pct
        now = time.time()
        conn.execute(
            """UPDATE session_entity_contracts
               SET tier = ?, stat_locks_json = ?, metadata_json = ?,
                   bound_gear_item_id = COALESCE(?, bound_gear_item_id),
                   bound_gear_slot = CASE WHEN ? != '' THEN ? ELSE bound_gear_slot END,
                   turn_updated = ?, updated_at = ?
               WHERE id = ?""",
            (
                next_tier,
                json.dumps(stat_locks),
                json.dumps(meta),
                gear_item_id,
                gear_slot,
                gear_slot,
                int(turn_number),
                now,
                current["id"],
            ),
        )
        upsert_user_patron_compendium(uid, patron, tier=next_tier, is_currently_contracted=True, conn=conn)
        updated_row = conn.execute(
            "SELECT * FROM session_entity_contracts WHERE id = ?", (current["id"],)
        ).fetchone()
        res = _hydrate_contract_row(updated_row)
        if gear_slot:
            try:
                from .inventory import _sync_post_equipment_mutation
                _sync_post_equipment_mutation(
                    uid,
                    changed_slot=gear_slot,
                    character_id=raw_char.get("id") or current.get("character_id"),
                    session_id=sid,
                    raise_on_error=False,
                )
            except Exception:
                pass

    return res


def record_pact_resonance_and_charges(
    session_id: int,
    contract_key: str,
    *,
    user_id: Optional[int] = None,
    patron: Optional[Dict[str, Any]] = None,
    xp_delta: int = 1,
    charge_delta: int = 0,
    current_day: Optional[int] = None,
    clear_breach: bool = False,
    advance_tithe: bool = False,
    turn_number: int = 1,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Updates `resonance_xp`, daily cast charges, tithe due date, or clears Stage 1 `Displeased`."""
    sid = int(session_id)
    now = time.time()

    def _run(c: sqlite3.Connection) -> Optional[Dict[str, Any]]:
        _ensure_contracts_v52_tables(c)
        row = c.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? AND contract_key = ?",
            (sid, contract_key),
        ).fetchone()
        if not row:
            return None
        cur = _hydrate_contract_row(row)
        new_xp = max(0, int(cur.get("resonance_xp") or 0) + int(xp_delta))
        meta = dict(cur.get("metadata") or {})
        if current_day is not None and int(meta.get("last_charge_reset_day") or 0) != int(current_day):
            meta["daily_charges_used"] = 0
            meta["last_charge_reset_day"] = int(current_day)
        if charge_delta:
            meta["daily_charges_used"] = max(0, int(meta.get("daily_charges_used") or 0) + int(charge_delta))

        tithe = dict(cur.get("tithe_schedule") or {})
        if advance_tithe and tithe.get("interval_days") and current_day is not None:
            tithe["last_fed_day"] = int(current_day)
            tithe["next_due_day"] = int(current_day) + int(tithe["interval_days"])

        new_breach = 0 if clear_breach else int(cur.get("breach_stage") or 0)
        new_debt = 0 if clear_breach else int(cur.get("unpaid_blood_debt") or 0)

        c.execute(
            """UPDATE session_entity_contracts
               SET resonance_xp = ?, breach_stage = ?, unpaid_blood_debt = ?,
                   tithe_schedule_json = ?, metadata_json = ?, turn_updated = ?, updated_at = ?
               WHERE id = ?""",
            (
                new_xp,
                new_breach,
                new_debt,
                json.dumps(tithe),
                json.dumps(meta),
                int(turn_number),
                now,
                cur["id"],
            ),
        )
        if user_id and patron and charge_delta > 0:
            upsert_user_patron_compendium(int(user_id), patron, tier=int(cur.get("tier") or 1), invoked_delta=1, conn=c)
        refreshed = c.execute("SELECT * FROM session_entity_contracts WHERE id = ?", (cur["id"],)).fetchone()
        return _hydrate_contract_row(refreshed) if refreshed else None

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def mark_pact_zero_minute_step_used(
    session_id: int,
    contract_key: str,
    current_day: int,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    """Marks the 1/day 0-minute threshold transit step as used for `current_day`."""
    if not session_id or not contract_key:
        return
    sid = int(session_id)
    now = time.time()

    def _run(c: sqlite3.Connection) -> None:
        _ensure_contracts_v52_tables(c)
        row = c.execute(
            "SELECT id, metadata_json FROM session_entity_contracts WHERE session_id = ? AND contract_key = ?",
            (sid, str(contract_key)),
        ).fetchone()
        if not row:
            return
        try:
            meta = json.loads(row["metadata_json"] or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
        meta["zero_minute_used_day"] = int(current_day or 1)
        c.execute(
            "UPDATE session_entity_contracts SET metadata_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(meta), now, row["id"]),
        )

    if conn is not None:
        _run(conn)
    else:
        with get_conn() as c:
            _run(c)


def apply_contract_breach_strike(
    session_id: int,
    contract_key: str,
    *,
    reason: str = "unpaid_blood_debt",
    blood_debt_amount: int = 0,
    turn_number: int = 1,
    spawn_grudge_if_stage2: bool = True,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Escalates a contract from Stage 0 -> Stage 1 (`Displeased`) or Stage 1 -> Stage 2 (`Violent Severance`)."""
    sid = int(session_id)
    now = time.time()

    def _run(c: sqlite3.Connection) -> Dict[str, Any]:
        _ensure_contracts_v52_tables(c)
        row = c.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? AND contract_key = ?",
            (sid, contract_key),
        ).fetchone()
        if not row:
            return {"escalated_to": 0}
        cur = _hydrate_contract_row(row)
        prev_stage = int(cur.get("breach_stage") or 0)
        meta = dict(cur.get("metadata") or {})
        meta["last_breach_reason"] = str(reason)
        meta["last_breach_turn"] = int(turn_number)

        if prev_stage == 0:
            new_debt = int(cur.get("unpaid_blood_debt") or 0) + max(1, int(blood_debt_amount or 1))
            c.execute(
                """UPDATE session_entity_contracts
                   SET breach_stage = 1, unpaid_blood_debt = ?, metadata_json = ?, turn_updated = ?, updated_at = ?
                   WHERE id = ?""",
                (new_debt, json.dumps(meta), int(turn_number), now, cur["id"]),
            )
            return {
                "escalated_to": 1,
                "contract_key": contract_key,
                "patron_id": cur["patron_id"],
                "entity_name": cur["entity_name"],
                "holder_id": cur["holder_id"],
                "reason": reason,
            }

        # Stage 1 -> Stage 2: Violent Severance!
        removed_slot = _remove_symbiotic_gear_in_conn(c, contract_key, cur.get("bound_gear_item_id"))
        c.execute(
            """UPDATE session_entity_contracts
               SET status = 'spurned', breach_stage = 2, bound_gear_item_id = NULL,
                   bound_gear_slot = '', metadata_json = ?, turn_updated = ?, updated_at = ?
               WHERE id = ?""",
            (json.dumps(meta), int(turn_number), now, cur["id"]),
        )

        is_unregulated = not bool(meta.get("regulated", True))
        grudge_key = build_grudge_key(sid, cur["holder_id"], cur["patron_id"])
        nemesis_flag = 1 if (spawn_grudge_if_stage2 and is_unregulated) else 0
        c.execute(
            """INSERT INTO session_contract_grudges (
                   session_id, character_id, grudge_key, patron_id, entity_name, holder_id,
                   status, soul_scar_active, nemesis_spawned, metadata_json,
                   severance_turn, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, 'active', 1, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, grudge_key) DO UPDATE SET
                   status = 'active',
                   soul_scar_active = 1,
                   nemesis_spawned = excluded.nemesis_spawned,
                   severance_turn = excluded.severance_turn,
                   updated_at = excluded.updated_at""",
            (
                sid,
                cur.get("character_id"),
                grudge_key,
                cur["patron_id"],
                cur["entity_name"],
                cur["holder_id"],
                nemesis_flag,
                json.dumps({"reason": reason, "element": cur.get("element", "aether"), "tier": cur.get("tier", 1)}),
                int(turn_number),
                now,
                now,
            ),
        )
        if cur.get("holder_type") == "player" and str(cur.get("holder_id", "")).isdigit():
            c.execute(
                """UPDATE user_patron_compendium
                   SET is_currently_contracted = 0, times_severed = times_severed + 1, updated_at = ?
                   WHERE user_id = ? AND patron_id = ?""",
                (now, int(cur["holder_id"]), cur["patron_id"]),
            )
        return {
            "escalated_to": 2,
            "contract_key": contract_key,
            "grudge_key": grudge_key,
            "patron_id": cur["patron_id"],
            "entity_name": cur["entity_name"],
            "holder_id": cur["holder_id"],
            "soul_scar_applied": True,
            "grudge_nemesis_spawned": bool(nemesis_flag),
            "removed_gear_slot": removed_slot,
            "reason": reason,
        }

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def sever_entity_contract(
    session_id: int,
    user_id: int,
    patron_id: str,
    *,
    turn_number: int = 1,
    mark_spurned: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Cleanly terminates an active player contract (after Medical/Temple scrub or Exorcism victory)."""
    sid = int(session_id)
    uid = int(user_id)
    hid = str(uid)
    pid = str(patron_id).strip()
    now = time.time()

    def _run(c: sqlite3.Connection) -> Dict[str, Any]:
        _ensure_contracts_v52_tables(c)
        row = c.execute(
            """SELECT * FROM session_entity_contracts
               WHERE session_id = ? AND holder_type = 'player' AND holder_id = ?
                 AND patron_id = ? AND status = 'active'
               LIMIT 1""",
            (sid, hid, pid),
        ).fetchone()
        if not row:
            raise ValueError("No active contract found for that Patron.")
        cur = _hydrate_contract_row(row)
        r_slot = _remove_symbiotic_gear_in_conn(c, cur["contract_key"], cur.get("bound_gear_item_id"))
        new_status = "spurned" if mark_spurned else "severed"
        c.execute(
            """UPDATE session_entity_contracts
               SET status = ?, bound_gear_item_id = NULL, bound_gear_slot = '',
                   turn_updated = ?, updated_at = ?
               WHERE id = ?""",
            (new_status, int(turn_number), now, cur["id"]),
        )
        c.execute(
            """UPDATE user_patron_compendium
               SET is_currently_contracted = 0, times_severed = times_severed + 1, updated_at = ?
               WHERE user_id = ? AND patron_id = ?""",
            (now, uid, pid),
        )
        if r_slot:
            try:
                from .inventory import _sync_post_equipment_mutation
                _sync_post_equipment_mutation(
                    uid,
                    changed_slot=r_slot,
                    character_id=cur.get("character_id"),
                    session_id=sid,
                    raise_on_error=False,
                )
            except Exception:
                pass
        return {"status": new_status, "patron_id": pid, "entity_name": cur["entity_name"], "removed_gear_slot": r_slot}

    if conn is not None:
        res = _run(conn)
    else:
        with UnitOfWork() as uow_c:
            res = _run(uow_c)
    return res


def liberate_npc_exclusive_pacts(
    session_id: int,
    npc_identifier: str,
    *,
    turn_number: int = 1,
    conn: Optional[sqlite3.Connection] = None,
) -> List[str]:
    """Frees any Exclusive Tier III Patrons held by a defeated/exorcised hostile VIP Special Agent."""
    if not session_id or not npc_identifier:
        return []
    sid = int(session_id)
    needle = str(npc_identifier).strip().lower()
    now = time.time()

    def _run(c: sqlite3.Connection) -> List[str]:
        _ensure_contracts_v52_tables(c)
        rows = c.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? AND holder_type = 'npc' AND status = 'active'",
            (sid,),
        ).fetchall()
        freed: List[str] = []
        for r in rows:
            hd = _hydrate_contract_row(r)
            h_name = str((hd.get("metadata") or {}).get("holder_name") or "").strip().lower()
            if str(hd["holder_id"]).strip().lower() == needle or (h_name and h_name == needle):
                c.execute(
                    "UPDATE session_entity_contracts SET status = 'severed', turn_updated = ?, updated_at = ? WHERE id = ?",
                    (int(turn_number), now, hd["id"]),
                )
                freed.append(str(hd["patron_id"]))
        return freed

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def get_session_active_grudges(
    session_id: int,
    holder_id: Optional[str | int] = None,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    if not session_id:
        return []
    sid = int(session_id)
    holder_str = str(holder_id).strip() if holder_id is not None else None
    cache_key = ("session_active_grudges", sid, holder_str)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    raw_grudges = _load_raw_session_grudges(sid, conn=conn)
    res: List[Dict[str, Any]] = []
    for r in raw_grudges:
        if str(r.get("status") or "") != "active":
            continue
        if holder_str is not None and str(r.get("holder_id") or "") != holder_str:
            continue
        res.append(dict(r))
    uow_cache_set(cache_key, res, conn=conn, copy_value=True)
    return res


def save_contract_turn_snapshot(
    session_id: int,
    turn_number: int,
    *,
    overwrite: bool = False,
    conn: Optional[sqlite3.Connection] = None,
    preloaded_contracts: Optional[list[dict[str, Any]]] = None,
    preloaded_grudges: Optional[list[dict[str, Any]]] = None,
) -> None:
    """Captures `session_entity_contracts` and `session_contract_grudges` at `turn_number`."""
    if not session_id:
        return
    sid = int(session_id)
    t_num = int(turn_number)
    now = time.time()

    def _run(c: sqlite3.Connection) -> None:
        _ensure_contracts_v52_tables(c)
        if not overwrite:
            existing = c.execute(
                "SELECT 1 FROM session_contract_turn_snapshots WHERE session_id = ? AND turn_number = ? LIMIT 1",
                (sid, t_num),
            ).fetchone()
            if existing is not None:
                return
        src_contracts = preloaded_contracts if preloaded_contracts is not None else _load_raw_session_contracts(sid, conn=c)
        src_grudges = preloaded_grudges if preloaded_grudges is not None else _load_raw_session_grudges(sid, conn=c)
        contracts = [
            {k: v for k, v in r.items() if k != "id"}
            for r in src_contracts
        ]
        grudges = [
            {k: v for k, v in r.items() if k != "id"}
            for r in src_grudges
        ]
        c_json = json.dumps(contracts, default=str)
        g_json = json.dumps(grudges, default=str)
        if overwrite:
            ex_row = c.execute(
                "SELECT contracts_json, grudges_json FROM session_contract_turn_snapshots WHERE session_id = ? AND turn_number = ? LIMIT 1",
                (sid, t_num),
            ).fetchone()
            if ex_row is not None and ex_row["contracts_json"] == c_json and ex_row["grudges_json"] == g_json:
                return
            c.execute(
                """INSERT INTO session_contract_turn_snapshots (
                       session_id, turn_number, contracts_json, grudges_json, created_at
                   ) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(session_id, turn_number) DO UPDATE SET
                       contracts_json = excluded.contracts_json,
                       grudges_json = excluded.grudges_json,
                       created_at = excluded.created_at""",
                (sid, t_num, c_json, g_json, now),
            )
        else:
            c.execute(
                """INSERT OR IGNORE INTO session_contract_turn_snapshots (
                       session_id, turn_number, contracts_json, grudges_json, created_at
                   ) VALUES (?, ?, ?, ?, ?)""",
                (sid, t_num, c_json, g_json, now),
            )

    if conn is not None:
        _run(conn)
    else:
        with get_conn() as c:
            _run(c)


def rollback_entity_contracts_after_turn(
    session_id: int,
    turn_number: int,
    conn: Optional[sqlite3.Connection] = None,
    *,
    patron_lookup_fn: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
) -> Dict[str, int]:
    """Restores contracts, grudges, and `[Pact-Bound]` gear to `turn_number` inside atomic session rollback."""
    if not session_id:
        return {"contracts_restored": 0, "grudges_restored": 0, "pact_gear_pruned": 0}
    sid = int(session_id)
    t_num = int(turn_number)

    def _run(c: sqlite3.Connection) -> Dict[str, int]:
        _ensure_contracts_v52_tables(c)
        snap_row = c.execute(
            """SELECT turn_number, contracts_json, grudges_json
               FROM session_contract_turn_snapshots
               WHERE session_id = ? AND turn_number <= ?
               ORDER BY turn_number DESC
               LIMIT 1""",
            (sid, t_num),
        ).fetchone()
        c.execute(
            "DELETE FROM session_contract_turn_snapshots WHERE session_id = ? AND turn_number > ?",
            (sid, t_num),
        )

        contracts_restored = 0
        grudges_restored = 0

        if snap_row is not None:
            contracts_restored = _restore_session_table_rows(c, "session_entity_contracts", sid, snap_row["contracts_json"])
            grudges_restored = _restore_session_table_rows(c, "session_contract_grudges", sid, snap_row["grudges_json"])
        else:
            c.execute(
                "DELETE FROM session_entity_contracts WHERE session_id = ? AND turn_signed > ?",
                (sid, t_num),
            )
            c.execute(
                "DELETE FROM session_contract_grudges WHERE session_id = ? AND severance_turn > ?",
                (sid, t_num),
            )

        # Prune any [Pact-Bound] gear in this session whose contract is no longer active
        gear_cur = c.execute(
            """DELETE FROM inventory
               WHERE is_pact_locked = 1
                 AND linked_contract_key != ''
                 AND linked_contract_key NOT IN (
                     SELECT contract_key FROM session_entity_contracts
                     WHERE session_id = ? AND status = 'active'
                 )
                 AND (
                     character_id IN (
                         SELECT id FROM characters
                         WHERE active_session_id = ?
                            OR user_id = (SELECT host_user_id FROM sessions WHERE id = ?)
                     )
                     OR user_id = (SELECT host_user_id FROM sessions WHERE id = ?)
                 )""",
            (sid, sid, sid, sid),
        )
        pruned_gear = int(gear_cur.rowcount or 0)

        # Re-create & re-link [Pact-Bound] gear if an active contract lost its item (e.g., violent severance rolled back!)
        lookup_patron = patron_lookup_fn
        if lookup_patron is None:
            from mechanics.magic.pacts.catalog import get_patron_by_id
            lookup_patron = get_patron_by_id
        active_player_rows = c.execute(
            "SELECT * FROM session_entity_contracts WHERE session_id = ? AND holder_type = 'player' AND status = 'active'",
            (sid,),
        ).fetchall()
        for pr in active_player_rows:
            phd = _hydrate_contract_row(pr)
            if not str(phd.get("holder_id") or "").isdigit():
                continue
            uid = int(phd["holder_id"])
            patron = lookup_patron(phd["patron_id"])
            if not patron or not patron.get("bound_gear"):
                continue
            c_row = c.execute("SELECT * FROM characters WHERE id = ? LIMIT 1", (phd.get("character_id"),)).fetchone()
            if not c_row:
                continue
            try:
                g_id, g_slot = _bind_or_update_symbiotic_gear_in_conn(
                    c, uid, dict(c_row), patron, int(phd.get("tier") or 1), phd["contract_key"]
                )
                if g_id:
                    c.execute(
                        "UPDATE session_entity_contracts SET bound_gear_item_id = ?, bound_gear_slot = ? WHERE id = ?",
                        (g_id, g_slot, phd["id"]),
                    )
            except sqlite3.Error:
                raise
            except Exception as exc:
                log.warning(
                    "Symbiotic gear rebinding skipped on contract rollback (session=%s, contract=%s): %s",
                    sid,
                    phd.get("contract_key"),
                    exc,
                )

        return {
            "contracts_restored": contracts_restored,
            "grudges_restored": grudges_restored,
            "pact_gear_pruned": pruned_gear,
        }

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def refresh_stale_folklore_contract_schedules(
    session_id: int,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    """Idempotently refresh folklore contracts saved with legacy fallback offering/taboo metadata."""
    if not session_id:
        return 0
    sid = int(session_id)
    from mechanics.magic.pacts.catalog import synthesize_folklore_patron

    def _run(c: sqlite3.Connection) -> int:
        _ensure_contracts_v52_tables(c)
        rows = c.execute(
            """SELECT id, patron_id, codex_id, taboo_id, tithe_schedule_json
               FROM session_entity_contracts
               WHERE session_id = ? AND status = 'active' AND (source_pool = 'folklore' OR codex_id != '')""",
            (sid,),
        ).fetchall()
        updated = 0
        now = time.time()
        for r in rows:
            cid = str(r["codex_id"] or "").strip() or str(r["patron_id"] or "").strip()
            if not cid:
                continue
            patron = synthesize_folklore_patron(cid)
            if not patron:
                continue
            costs = patron.get("costs") or {}
            new_taboo_id = str(costs.get("taboo_id") or "").strip()
            tithe_cfg = costs.get("tithe") if isinstance(costs.get("tithe"), dict) else {}
            try:
                old_sched = json.loads(r["tithe_schedule_json"] or "{}") if r["tithe_schedule_json"] else {}
            except (TypeError, ValueError):
                old_sched = {}
            if not isinstance(old_sched, dict):
                old_sched = {}
            changed = False
            new_sched = dict(old_sched)
            old_lbl = str(old_sched.get("label") or "")
            new_lbl = str(tithe_cfg.get("label") or "")
            if new_lbl and (not old_lbl or old_lbl.endswith("Ritual Offering")):
                new_sched["label"] = new_lbl
                changed = True
            new_kws = list(tithe_cfg.get("item_keywords") or [])
            if new_kws and old_sched.get("item_keywords") != new_kws:
                new_sched["item_keywords"] = new_kws
                changed = True
            new_app = list(tithe_cfg.get("appeasement_tags") or [])
            if new_app and old_sched.get("appeasement_tags") != new_app:
                new_sched["appeasement_tags"] = new_app
                changed = True
            cur_taboo_id = str(r["taboo_id"] or "").strip()
            eff_taboo_id = (
                new_taboo_id
                if (new_taboo_id and (not cur_taboo_id or cur_taboo_id.startswith("taboo_folk_")))
                else cur_taboo_id
            )
            if eff_taboo_id != cur_taboo_id:
                changed = True
            if changed:
                c.execute(
                    """UPDATE session_entity_contracts
                       SET taboo_id = ?, tithe_schedule_json = ?, updated_at = ?
                       WHERE id = ?""",
                    (eff_taboo_id, json.dumps(new_sched), now, r["id"]),
                )
                updated += 1
        return updated

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)

