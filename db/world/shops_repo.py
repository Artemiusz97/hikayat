"""Normalized per-shop state and turn-rollback snapshot persistence (`db.world.shops_repo`).

Belongs here: CRUD, lazy legacy `sessions.merchant_json` import, restock invalidation, and
turn-snapshot/rollback handlers for `session_shops` and `session_shop_turn_snapshots`.
Does not belong here: pricing math, catalog generation, or spatial vendor resolution
(`mechanics/economy/merchant/`), nor HTTP routes (`api/routes/`).
"""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from ..core import UnitOfWork, get_conn, is_in_uow

_SHOP_COLUMNS: tuple[str, ...] = (
    "session_id",
    "node_id",
    "vendor_key",
    "merchant_types_json",
    "commerce_tier",
    "created_turn",
    "restock_day",
    "restock_minute",
    "festival_shop_sig",
    "stock_json",
    "buyback_json",
    "haggle_attempts",
    "haggle_discount_pct",
    "haggle_locked_today",
    "patronage_points",
    "pricing_meta_json",
    "updated_at",
)

_ALLOWED_COMMERCE_TIERS = frozenset({"local", "town", "master"})


def _parse_json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, tuple):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            return []
    return []


def _parse_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return {}
    return {}


def _encode_json_list(payload: dict[str, Any], key: str, json_key: str, fallback: str) -> str:
    if key in payload and payload[key] is not None:
        return json.dumps(_parse_json_list(payload[key]), default=str)
    if json_key in payload and payload[json_key] is not None:
        return json.dumps(_parse_json_list(payload[json_key]), default=str)
    return fallback


def _encode_json_dict(payload: dict[str, Any], key: str, json_key: str, fallback: str) -> str:
    if key in payload and payload[key] is not None:
        return json.dumps(_parse_json_dict(payload[key]), default=str)
    if json_key in payload and payload[json_key] is not None:
        return json.dumps(_parse_json_dict(payload[json_key]), default=str)
    return fallback


def _hydrate_shop_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    raw = dict(row)
    mtypes_json = str(raw.get("merchant_types_json") or "[]")
    stock_json = str(raw.get("stock_json") or "[]")
    buyback_json = str(raw.get("buyback_json") or "[]")
    pmeta_json = str(raw.get("pricing_meta_json") or "{}")
    tier = str(raw.get("commerce_tier") or "local").strip().lower()
    if tier not in _ALLOWED_COMMERCE_TIERS:
        tier = "local"
    return {
        "session_id": int(raw.get("session_id") or 0),
        "node_id": str(raw.get("node_id") or ""),
        "vendor_key": str(raw.get("vendor_key") or ""),
        "merchant_types_json": mtypes_json,
        "merchant_types": [str(x) for x in _parse_json_list(mtypes_json) if str(x or "").strip()],
        "commerce_tier": tier,
        "created_turn": max(0, int(raw.get("created_turn") or 0)),
        "restock_day": max(0, int(raw.get("restock_day") or 0)),
        "restock_minute": int(raw.get("restock_minute") or 0),
        "festival_shop_sig": str(raw.get("festival_shop_sig") or ""),
        "stock_json": stock_json,
        "stock": _parse_json_list(stock_json),
        "buyback_json": buyback_json,
        "buyback": _parse_json_list(buyback_json),
        "haggle_attempts": max(0, int(raw.get("haggle_attempts") or 0)),
        "haggle_discount_pct": max(0, int(raw.get("haggle_discount_pct") or 0)),
        "haggle_locked_today": bool(raw.get("haggle_locked_today")),
        "patronage_points": max(0, int(raw.get("patronage_points") or 0)),
        "pricing_meta_json": pmeta_json,
        "pricing_meta": _parse_json_dict(pmeta_json),
        "updated_at": float(raw.get("updated_at") or 0.0),
    }


def _select_raw_shop_row(
    conn: sqlite3.Connection,
    session_id: int,
    node_id: str,
    vendor_key: str,
) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT * FROM session_shops
           WHERE session_id = ? AND node_id = ? AND vendor_key = ?""",
        (int(session_id), str(node_id or ""), str(vendor_key or "")),
    ).fetchone()
    return dict(row) if row is not None else None


def _snapshot_rows_on_conn(
    conn: sqlite3.Connection,
    session_id: int,
    turn_number: int,
    *,
    overwrite: bool = True,
) -> None:
    sid = int(session_id)
    t_num = int(turn_number)
    rows = conn.execute(
        """SELECT * FROM session_shops
           WHERE session_id = ?
           ORDER BY node_id ASC, vendor_key ASC""",
        (sid,),
    ).fetchall()
    serialized = json.dumps([dict(r) for r in rows], default=str)
    sql = (
        """INSERT OR REPLACE INTO session_shop_turn_snapshots (session_id, turn_number, shops_json)
           VALUES (?, ?, ?)"""
        if overwrite
        else """INSERT OR IGNORE INTO session_shop_turn_snapshots (session_id, turn_number, shops_json)
                VALUES (?, ?, ?)"""
    )
    conn.execute(sql, (sid, t_num, serialized))


def _resolve_default_created_turn(conn: sqlite3.Connection, session_id: int) -> int:
    row = conn.execute(
        "SELECT turn_count FROM sessions WHERE id = ?",
        (int(session_id),),
    ).fetchone()
    if row is None:
        return 0
    try:
        return max(0, int(row["turn_count"] or 0))
    except (TypeError, ValueError):
        return 0


def get_session_shop(
    session_id: int,
    node_id: str,
    vendor_key: str,
    *,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    """Fetch one normalized shop row for `(session_id, node_id, vendor_key)`."""
    if not session_id:
        return None

    def _run(c: sqlite3.Connection) -> dict[str, Any] | None:
        raw = _select_raw_shop_row(c, int(session_id), str(node_id or ""), str(vendor_key or ""))
        return _hydrate_shop_row(raw) if raw is not None else None

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def list_session_shops(
    session_id: int,
    *,
    node_id: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """List normalized shop rows for a session, optionally filtered to one `node_id`."""
    if not session_id:
        return []

    def _run(c: sqlite3.Connection) -> list[dict[str, Any]]:
        if node_id is not None:
            rows = c.execute(
                """SELECT * FROM session_shops
                   WHERE session_id = ? AND node_id = ?
                   ORDER BY vendor_key ASC""",
                (int(session_id), str(node_id)),
            ).fetchall()
        else:
            rows = c.execute(
                """SELECT * FROM session_shops
                   WHERE session_id = ?
                   ORDER BY node_id ASC, vendor_key ASC""",
                (int(session_id),),
            ).fetchall()
        return [_hydrate_shop_row(r) for r in rows]

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def upsert_session_shop(
    session_id: int,
    node_id: str,
    vendor_key: str,
    payload: dict[str, Any],
    *,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Merge-upsert a normalized shop row and auto-capture a Turn-0 baseline on first Turn-0 write."""
    if not session_id:
        raise ValueError("session_id is required")
    sid = int(session_id)
    nid = str(node_id or "")
    vkey = str(vendor_key or "")
    data = dict(payload or {})
    now = time.time()

    def _run(c: sqlite3.Connection) -> dict[str, Any]:
        existing = _select_raw_shop_row(c, sid, nid, vkey)
        base = existing or {}

        mtypes_json = _encode_json_list(
            data, "merchant_types", "merchant_types_json", str(base.get("merchant_types_json") or "[]")
        )
        raw_tier = str(
            data["commerce_tier"] if "commerce_tier" in data and data["commerce_tier"] is not None
            else base.get("commerce_tier") or "local"
        ).strip().lower()
        commerce_tier = raw_tier if raw_tier in _ALLOWED_COMMERCE_TIERS else "local"

        if existing is None:
            if "created_turn" in data and data["created_turn"] is not None:
                created_turn = max(0, int(data["created_turn"]))
            else:
                created_turn = _resolve_default_created_turn(c, sid)
        else:
            created_turn = max(0, int(base.get("created_turn") or 0))

        restock_day = (
            max(0, int(data["restock_day"]))
            if "restock_day" in data and data["restock_day"] is not None
            else max(0, int(base.get("restock_day") or 0))
        )
        restock_minute = (
            int(data["restock_minute"])
            if "restock_minute" in data and data["restock_minute"] is not None
            else int(base.get("restock_minute") or 0)
        )
        festival_shop_sig = (
            str(data["festival_shop_sig"])
            if "festival_shop_sig" in data and data["festival_shop_sig"] is not None
            else str(base.get("festival_shop_sig") or "")
        )
        stock_json = _encode_json_list(data, "stock", "stock_json", str(base.get("stock_json") or "[]"))
        buyback_json = _encode_json_list(data, "buyback", "buyback_json", str(base.get("buyback_json") or "[]"))
        haggle_attempts = (
            max(0, int(data["haggle_attempts"]))
            if "haggle_attempts" in data and data["haggle_attempts"] is not None
            else max(0, int(base.get("haggle_attempts") or 0))
        )
        haggle_discount_pct = (
            max(0, int(data["haggle_discount_pct"]))
            if "haggle_discount_pct" in data and data["haggle_discount_pct"] is not None
            else max(0, int(base.get("haggle_discount_pct") or 0))
        )
        haggle_locked_today = (
            int(bool(data["haggle_locked_today"]))
            if "haggle_locked_today" in data and data["haggle_locked_today"] is not None
            else int(bool(base.get("haggle_locked_today")))
        )
        patronage_points = (
            max(0, int(data["patronage_points"]))
            if "patronage_points" in data and data["patronage_points"] is not None
            else max(0, int(base.get("patronage_points") or 0))
        )
        pricing_meta_json = _encode_json_dict(
            data, "pricing_meta", "pricing_meta_json", str(base.get("pricing_meta_json") or "{}")
        )

        c.execute(
            """INSERT INTO session_shops (
                   session_id, node_id, vendor_key, merchant_types_json, commerce_tier,
                   created_turn, restock_day, restock_minute, festival_shop_sig,
                   stock_json, buyback_json, haggle_attempts, haggle_discount_pct,
                   haggle_locked_today, patronage_points, pricing_meta_json, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, node_id, vendor_key) DO UPDATE SET
                   merchant_types_json = excluded.merchant_types_json,
                   commerce_tier = excluded.commerce_tier,
                   restock_day = excluded.restock_day,
                   restock_minute = excluded.restock_minute,
                   festival_shop_sig = excluded.festival_shop_sig,
                   stock_json = excluded.stock_json,
                   buyback_json = excluded.buyback_json,
                   haggle_attempts = excluded.haggle_attempts,
                   haggle_discount_pct = excluded.haggle_discount_pct,
                   haggle_locked_today = excluded.haggle_locked_today,
                   patronage_points = excluded.patronage_points,
                   pricing_meta_json = excluded.pricing_meta_json,
                   updated_at = excluded.updated_at""",
            (
                sid,
                nid,
                vkey,
                mtypes_json,
                commerce_tier,
                created_turn,
                restock_day,
                restock_minute,
                festival_shop_sig,
                stock_json,
                buyback_json,
                haggle_attempts,
                haggle_discount_pct,
                haggle_locked_today,
                patronage_points,
                pricing_meta_json,
                now,
            ),
        )

        # Auto-capture a Turn-0 baseline snapshot on the first Turn-0 write if none exists yet.
        if existing is None and created_turn == 0:
            has_t0 = c.execute(
                """SELECT 1 FROM session_shop_turn_snapshots
                   WHERE session_id = ? AND turn_number = 0
                   LIMIT 1""",
                (sid,),
            ).fetchone()
            if has_t0 is None:
                _snapshot_rows_on_conn(c, sid, 0, overwrite=False)

        updated = _select_raw_shop_row(c, sid, nid, vkey)
        return _hydrate_shop_row(updated or {})

    if conn is not None:
        return _run(conn)
    if is_in_uow():
        with get_conn() as c:
            return _run(c)
    with UnitOfWork() as c:
        return _run(c)


def delete_session_shops_for_node(
    session_id: int,
    node_id: str,
    *,
    conn: sqlite3.Connection | None = None,
) -> int:
    """Delete all normalized shop rows anchored to `(session_id, node_id)`."""
    if not session_id:
        return 0

    def _run(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "DELETE FROM session_shops WHERE session_id = ? AND node_id = ?",
            (int(session_id), str(node_id or "")),
        )
        return int(cur.rowcount or 0)

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def invalidate_session_shop_stocks(
    session_id: int,
    *,
    clear_buyback: bool = True,
    reset_haggle: bool = True,
    conn: sqlite3.Connection | None = None,
) -> int:
    """Force restock invalidation for all shops in a session while preserving `patronage_points`."""
    if not session_id:
        return 0
    now = time.time()
    set_clauses = [
        "stock_json = '[]'",
        "festival_shop_sig = ''",
        "restock_day = 0",
        "restock_minute = 0",
        "updated_at = ?",
    ]
    if clear_buyback:
        set_clauses.append("buyback_json = '[]'")
    if reset_haggle:
        set_clauses.extend(
            [
                "haggle_attempts = 0",
                "haggle_discount_pct = 0",
                "haggle_locked_today = 0",
            ]
        )
    sql = f"UPDATE session_shops SET {', '.join(set_clauses)} WHERE session_id = ?"

    def _run(c: sqlite3.Connection) -> int:
        cur = c.execute(sql, (now, int(session_id)))
        return int(cur.rowcount or 0)

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def snapshot_session_shops_for_turn(
    session_id: int,
    turn_number: int,
    *,
    conn: sqlite3.Connection | None = None,
    overwrite: bool = True,
) -> None:
    """Capture an idempotent per-turn snapshot of all `session_shops` rows for rollback."""
    if not session_id:
        return

    def _run(c: sqlite3.Connection) -> None:
        _snapshot_rows_on_conn(c, int(session_id), int(turn_number), overwrite=overwrite)

    if conn is not None:
        _run(conn)
        return
    with get_conn() as c:
        _run(c)


def _lookup_legacy_catalogue_entry(
    catalogues: dict[str, Any],
    vendor_key: str,
) -> dict[str, Any] | None:
    vkey = str(vendor_key or "").strip()
    if not vkey or not isinstance(catalogues, dict):
        return None
    if isinstance(catalogues.get(vkey), dict):
        return dict(catalogues[vkey])
    if vkey.startswith("faction:"):
        legacy_key = "faction_" + vkey[len("faction:"):]
        if isinstance(catalogues.get(legacy_key), dict):
            return dict(catalogues[legacy_key])
    return None


def rollback_session_shops_after_turn(
    conn: sqlite3.Connection,
    session_id: int,
    target_turn: int,
) -> dict[str, int]:
    """Restore `session_shops` to `<= target_turn` using turn snapshots or safe legacy fallback."""
    if not session_id:
        return {"shops_restored": 0, "shops_deleted": 0, "shop_snapshots_deleted": 0}
    sid = int(session_id)
    t_num = int(target_turn)

    snap_row = conn.execute(
        """SELECT turn_number, shops_json
           FROM session_shop_turn_snapshots
           WHERE session_id = ? AND turn_number <= ?
           ORDER BY turn_number DESC
           LIMIT 1""",
        (sid, t_num),
    ).fetchone()
    pruned_cur = conn.execute(
        "DELETE FROM session_shop_turn_snapshots WHERE session_id = ? AND turn_number > ?",
        (sid, t_num),
    )
    snapshots_deleted = int(pruned_cur.rowcount or 0)

    if snap_row is not None:
        prev_cnt_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM session_shops WHERE session_id = ?",
            (sid,),
        ).fetchone()
        prev_count = int(prev_cnt_row["cnt"] or 0) if prev_cnt_row else 0
        raw_rows = _parse_json_list(snap_row["shops_json"])
        conn.execute("DELETE FROM session_shops WHERE session_id = ?", (sid,))
        restored = 0
        placeholders = ", ".join("?" for _ in _SHOP_COLUMNS)
        col_list = ", ".join(_SHOP_COLUMNS)
        for item in raw_rows:
            if not isinstance(item, dict):
                continue
            vals = (
                sid,
                str(item.get("node_id") or ""),
                str(item.get("vendor_key") or ""),
                str(item.get("merchant_types_json") or "[]"),
                str(item.get("commerce_tier") or "local"),
                max(0, int(item.get("created_turn") or 0)),
                max(0, int(item.get("restock_day") or 0)),
                int(item.get("restock_minute") or 0),
                str(item.get("festival_shop_sig") or ""),
                str(item.get("stock_json") or "[]"),
                str(item.get("buyback_json") or "[]"),
                max(0, int(item.get("haggle_attempts") or 0)),
                max(0, int(item.get("haggle_discount_pct") or 0)),
                int(bool(item.get("haggle_locked_today"))),
                max(0, int(item.get("patronage_points") or 0)),
                str(item.get("pricing_meta_json") or "{}"),
                float(item.get("updated_at") or time.time()),
            )
            conn.execute(
                f"INSERT OR REPLACE INTO session_shops ({col_list}) VALUES ({placeholders})",
                vals,
            )
            restored += 1
        return {
            "shops_restored": restored,
            "shops_deleted": max(0, prev_count - restored),
            "shop_snapshots_deleted": snapshots_deleted,
        }

    # Missing-snapshot fallback
    if t_num <= 0:
        cur_del = conn.execute("DELETE FROM session_shops WHERE session_id = ?", (sid,))
        return {
            "shops_restored": 0,
            "shops_deleted": int(cur_del.rowcount or 0),
            "shop_snapshots_deleted": snapshots_deleted,
        }

    cur_del = conn.execute(
        "DELETE FROM session_shops WHERE session_id = ? AND created_turn > ?",
        (sid, t_num),
    )
    deleted_count = int(cur_del.rowcount or 0)

    legacy_cats: dict[str, Any] = {}
    sess_row = conn.execute(
        "SELECT last_turn_snapshot_json FROM sessions WHERE id = ?",
        (sid,),
    ).fetchone()
    if sess_row and sess_row["last_turn_snapshot_json"]:
        snap_obj = _parse_json_dict(sess_row["last_turn_snapshot_json"])
        pre_turn = snap_obj.get("pre_turn") if isinstance(snap_obj.get("pre_turn"), dict) else {}
        pre_merchant = pre_turn.get("merchant") if isinstance(pre_turn.get("merchant"), dict) else {}
        if isinstance(pre_merchant.get("catalogues"), dict):
            legacy_cats = pre_merchant["catalogues"]

    surviving = conn.execute(
        "SELECT node_id, vendor_key FROM session_shops WHERE session_id = ?",
        (sid,),
    ).fetchall()
    now = time.time()
    restored_count = 0
    for srow in surviving:
        nid = str(srow["node_id"] or "")
        vkey = str(srow["vendor_key"] or "")
        cat_entry = _lookup_legacy_catalogue_entry(legacy_cats, vkey)
        if cat_entry is not None:
            stock_json = json.dumps(_parse_json_list(cat_entry.get("stock")), default=str)
            buyback_json = json.dumps(_parse_json_list(cat_entry.get("buyback")), default=str)
            festival_sig = str(cat_entry.get("festival_shop_sig") or "")
            restock_day = max(0, int(cat_entry.get("restock_day") or 0))
            restock_minute = int(cat_entry.get("restock_minute") or 0)
            haggle_attempts = max(0, int(cat_entry.get("haggle_attempts") or 0))
            haggle_discount_pct = max(
                0, int(cat_entry.get("haggle_discount_pct", cat_entry.get("discount_pct", 0)) or 0)
            )
            haggle_locked_today = int(bool(cat_entry.get("haggle_locked_today")))
        else:
            stock_json = "[]"
            buyback_json = "[]"
            festival_sig = ""
            restock_day = 0
            restock_minute = 0
            haggle_attempts = 0
            haggle_discount_pct = 0
            haggle_locked_today = 0
        conn.execute(
            """UPDATE session_shops
               SET stock_json = ?,
                   buyback_json = ?,
                   festival_shop_sig = ?,
                   restock_day = ?,
                   restock_minute = ?,
                   haggle_attempts = ?,
                   haggle_discount_pct = ?,
                   haggle_locked_today = ?,
                   updated_at = ?
               WHERE session_id = ? AND node_id = ? AND vendor_key = ?""",
            (
                stock_json,
                buyback_json,
                festival_sig,
                restock_day,
                restock_minute,
                haggle_attempts,
                haggle_discount_pct,
                haggle_locked_today,
                now,
                sid,
                nid,
                vkey,
            ),
        )
        restored_count += 1
    return {
        "shops_restored": restored_count,
        "shops_deleted": deleted_count,
        "shop_snapshots_deleted": snapshots_deleted,
    }


def import_legacy_merchant_json_if_needed(
    session_id: int,
    node_id: str,
    vendor_key: str,
    merchant_blob: dict[str, Any] | None,
    *,
    current_turn: int = 0,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    """Read-safely import a legacy `sessions.merchant_json` entry once without mutating `merchant_json`."""
    if not session_id:
        return None
    sid = int(session_id)
    nid = str(node_id or "")
    vkey = str(vendor_key or "").strip()

    def _run(c: sqlite3.Connection) -> dict[str, Any] | None:
        existing = _select_raw_shop_row(c, sid, nid, vkey)
        if existing is not None:
            return _hydrate_shop_row(existing)
        if not isinstance(merchant_blob, dict) or not merchant_blob:
            return None

        catalogues = merchant_blob.get("catalogues") if isinstance(merchant_blob.get("catalogues"), dict) else {}
        matched_key = ""
        cat_entry: dict[str, Any] | None = None

        if isinstance(catalogues.get(vkey), dict):
            matched_key = vkey
            cat_entry = dict(catalogues[vkey])
        elif vkey.startswith("faction:"):
            alias_key = "faction_" + vkey[len("faction:"):]
            if isinstance(catalogues.get(alias_key), dict):
                matched_key = alias_key
                cat_entry = dict(catalogues[alias_key])

        if cat_entry is None and nid == "__phone__":
            if vkey == "online_general" and isinstance(merchant_blob.get("phone_stock"), list) and merchant_blob.get("phone_stock"):
                matched_key = "phone_stock"
                cat_entry = {"stock": list(merchant_blob["phone_stock"])}
                if "restock_day" in merchant_blob:
                    cat_entry["restock_day"] = merchant_blob["restock_day"]
            elif vkey == "school_mart" and isinstance(merchant_blob.get("school_mart_stock"), list) and merchant_blob.get("school_mart_stock"):
                matched_key = "school_mart_stock"
                cat_entry = {"stock": list(merchant_blob["school_mart_stock"])}
                if "restock_day" in merchant_blob:
                    cat_entry["restock_day"] = merchant_blob["restock_day"]

        if cat_entry is None:
            active_sk = str(merchant_blob.get("active_store_key") or "").strip()
            alias_sk = "faction_" + vkey[len("faction:"):] if vkey.startswith("faction:") else ""
            if active_sk and active_sk in {vkey, alias_sk}:
                matched_key = active_sk
                cat_entry = dict(merchant_blob)
            elif not catalogues and not active_sk and vkey == "primary" and (
                merchant_blob.get("stock")
                or merchant_blob.get("discount_pct")
                or merchant_blob.get("haggle_attempts")
            ):
                matched_key = "legacy_root"
                cat_entry = dict(merchant_blob)

        if cat_entry is None:
            return None

        raw_stock = _parse_json_list(cat_entry.get("stock"))
        if "restock_day" in cat_entry and cat_entry.get("restock_day") is not None:
            imported_restock_day = max(0, int(cat_entry.get("restock_day") or 0))
        elif raw_stock and "restock_day" not in merchant_blob:
            imported_restock_day = 1
        else:
            imported_restock_day = 0

        haggle_disc = max(
            0, int(cat_entry.get("haggle_discount_pct", cat_entry.get("discount_pct", 0)) or 0)
        )
        pricing_meta = _parse_json_dict(cat_entry.get("pricing_meta"))
        for flag_key in (
            "is_festival_discounted_shop",
            "festival_discount_multiplier",
            "is_friend_discounted_shop",
            "friend_clerk_multiplier",
            "unbaked_pricing",
            "intro_narrative",
        ):
            if flag_key in cat_entry and flag_key not in pricing_meta:
                pricing_meta[flag_key] = cat_entry[flag_key]
        if "discount_pct" in cat_entry:
            pricing_meta.setdefault("legacy_discount_pct", int(cat_entry.get("discount_pct") or 0))
        if matched_key:
            pricing_meta.setdefault("legacy_store_key", matched_key)

        return upsert_session_shop(
            sid,
            nid,
            vkey,
            {
                "merchant_types": _parse_json_list(cat_entry.get("merchant_types")),
                "commerce_tier": str(cat_entry.get("commerce_tier") or "local"),
                "created_turn": max(0, int(current_turn or 0)),
                "restock_day": imported_restock_day,
                "restock_minute": int(cat_entry.get("restock_minute") or 0),
                "festival_shop_sig": str(cat_entry.get("festival_shop_sig") or ""),
                "stock": raw_stock,
                "buyback": _parse_json_list(cat_entry.get("buyback")),
                "haggle_attempts": max(0, int(cat_entry.get("haggle_attempts") or 0)),
                "haggle_discount_pct": haggle_disc,
                "haggle_locked_today": bool(cat_entry.get("haggle_locked_today")),
                "patronage_points": max(0, int(cat_entry.get("patronage_points") or 0)),
                "pricing_meta": pricing_meta,
            },
            conn=c,
        )

    if conn is not None:
        return _run(conn)
    if is_in_uow():
        with get_conn() as c:
            return _run(c)
    with UnitOfWork() as c:
        return _run(c)


__all__ = [
    "delete_session_shops_for_node",
    "get_session_shop",
    "import_legacy_merchant_json_if_needed",
    "invalidate_session_shop_stocks",
    "list_session_shops",
    "rollback_session_shops_after_turn",
    "snapshot_session_shops_for_turn",
    "upsert_session_shop",
]
