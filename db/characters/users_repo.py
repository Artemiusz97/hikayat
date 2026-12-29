"""Web-native user accounts, scrypt password hashing, server metadata, and guest cleanup (`db.characters.users_repo`).

Belongs here: CRUD for `users` and `server_meta`, atomic guest upgrades, account deletion/cascade,
and scrypt password hashing. Does not belong here: HTTP cookies/HMAC tokens (`api/security.py`).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from typing import Any, Optional

from ..core import UnitOfWork, get_conn, purge_session_records

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_REVOKED_USERS_META_KEY = "revoked_user_ids"


def hash_password(password: str) -> str:
    """Hash a plaintext password using stdlib scrypt with a unique 16-byte random salt."""
    if not isinstance(password, str) or password == "":
        raise ValueError("Password must not be empty.")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
        maxmem=_SCRYPT_MAXMEM,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    if password == "" or stored_hash == "":
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected_dk = bytes.fromhex(parts[5])
    except ValueError:
        return False
    if n < 1024 or (n & (n - 1)) != 0 or r < 1 or p < 1 or not salt or not expected_dk:
        return False
    if 128 * r * (n + 2) > _SCRYPT_MAXMEM:
        return False
    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected_dk),
            maxmem=_SCRYPT_MAXMEM,
        )
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(derived, expected_dk)


def get_server_meta(key: str, default: Optional[str] = None) -> Optional[str]:
    """Read a string value from the global `server_meta` table."""
    clean_key = str(key or "").strip()
    if not clean_key:
        return default
    with get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM server_meta WHERE key = ? LIMIT 1",
            (clean_key,),
        ).fetchone()
        if row is None:
            return default
        return str(row["value"])


def set_server_meta(key: str, value: str, *, only_if_absent: bool = False) -> str:
    """Write or atomically initialize a string value in `server_meta`."""
    clean_key = str(key or "").strip()
    if not clean_key:
        raise ValueError("server_meta key must not be empty.")
    val_str = str(value)
    now = time.time()
    with get_conn() as conn:
        if only_if_absent:
            conn.execute(
                "INSERT OR IGNORE INTO server_meta (key, value, updated_at) VALUES (?, ?, ?)",
                (clean_key, val_str, now),
            )
            row = conn.execute(
                "SELECT value FROM server_meta WHERE key = ? LIMIT 1",
                (clean_key,),
            ).fetchone()
            return str(row["value"]) if row is not None else val_str
        conn.execute(
            """INSERT INTO server_meta (key, value, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET
                   value = excluded.value,
                   updated_at = excluded.updated_at""",
            (clean_key, val_str, now),
        )
        return val_str


def is_user_id_revoked(user_id: int) -> bool:
    """Return True if `user_id` corresponds to a deliberately deleted user account."""
    try:
        uid = int(user_id)
    except (ValueError, TypeError):
        return False
    if uid <= 0:
        return False
    try:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT value FROM server_meta WHERE key = ? LIMIT 1",
                (_REVOKED_USERS_META_KEY,),
            ).fetchone()
            if row is None or not row["value"]:
                return False
            parsed = json.loads(str(row["value"]))
            return isinstance(parsed, list) and uid in {int(x) for x in parsed if isinstance(x, (int, str))}
    except (sqlite3.OperationalError, ValueError, TypeError):
        return False


def _record_revoked_user_conn(conn: sqlite3.Connection, user_id: int, now: float) -> None:
    existing: list[int] = []
    try:
        row = conn.execute(
            "SELECT value FROM server_meta WHERE key = ? LIMIT 1",
            (_REVOKED_USERS_META_KEY,),
        ).fetchone()
        if row is not None and row["value"]:
            parsed = json.loads(str(row["value"]))
            if isinstance(parsed, list):
                existing = [int(x) for x in parsed if isinstance(x, (int, str))]
    except (sqlite3.OperationalError, ValueError, TypeError):
        existing = []
    if int(user_id) not in existing:
        existing.append(int(user_id))
    conn.execute(
        """INSERT INTO server_meta (key, value, updated_at)
           VALUES (?, ?, ?)
           ON CONFLICT(key) DO UPDATE SET
               value = excluded.value,
               updated_at = excluded.updated_at""",
        (_REVOKED_USERS_META_KEY, json.dumps(existing), now),
    )


def _count_admin_users_conn(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM users WHERE is_admin = 1 AND is_guest = 0"
    ).fetchone()
    return int(row["cnt"] or 0) if row is not None else 0


def create_user(
    username: str,
    password: str,
    *,
    display_name: str = "",
    is_admin: bool | int = False,
    auto_admin_if_first: bool = False,
) -> dict[str, Any]:
    """Create a registered web account with scrypt password hashing inside one UnitOfWork."""
    clean_username = str(username or "").strip()
    if not clean_username:
        raise ValueError("Username is required.")
    pw_hash = hash_password(password)
    clean_display = str(display_name or "").strip() or clean_username
    now = time.time()

    with UnitOfWork() as conn:
        eff_admin = 1 if (is_admin or (auto_admin_if_first and _count_admin_users_conn(conn) == 0)) else 0
        try:
            cur = conn.execute(
                """INSERT INTO users (
                       username, display_name, password_hash, is_guest, is_admin, token_version, created_at, updated_at
                   ) VALUES (?, ?, ?, 0, ?, 1, ?, ?)""",
                (clean_username, clean_display, pw_hash, eff_admin, now, now),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Username is already taken.") from exc
        row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)


def create_guest_user(display_name: str = "") -> dict[str, Any]:
    """Create an ephemeral guest row in `users` with `username = NULL`."""
    raw_display = str(display_name or "").strip()
    now = time.time()
    with UnitOfWork() as conn:
        cur = conn.execute(
            """INSERT INTO users (
                   username, display_name, password_hash, is_guest, is_admin, token_version, created_at, updated_at
               ) VALUES (NULL, '', '', 1, 0, 1, ?, ?)""",
            (now, now),
        )
        uid = int(cur.lastrowid)
        eff_display = raw_display if (raw_display and raw_display != "Adventurer") else f"Guest-{uid}"
        conn.execute(
            "UPDATE users SET display_name = ? WHERE id = ?",
            (eff_display, uid),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(row)


def get_user_by_id(user_id: int) -> Optional[dict[str, Any]]:
    """Fetch a user row by primary key `id`, or None if not found."""
    try:
        uid = int(user_id)
    except (ValueError, TypeError):
        return None
    if uid <= 0:
        return None
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ? LIMIT 1", (uid,)).fetchone()
        return dict(row) if row is not None else None


def get_user_by_username(username: str) -> Optional[dict[str, Any]]:
    """Fetch a registered user row case-insensitively by username."""
    clean_username = str(username or "").strip()
    if not clean_username:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE LIMIT 1",
            (clean_username,),
        ).fetchone()
        return dict(row) if row is not None else None


def get_user_session_ids(user_id: int) -> list[int]:
    """Return all distinct session IDs where `user_id` is host or member."""
    uid = int(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT DISTINCT id FROM sessions
               WHERE host_user_id = ?
                  OR id IN (SELECT session_id FROM session_members WHERE user_id = ?)
               ORDER BY id ASC""",
            (uid, uid),
        ).fetchall()
        return [int(r["id"]) for r in rows if r["id"] is not None]


def count_admin_users() -> int:
    """Count non-guest administrator accounts in `users`."""
    with get_conn() as conn:
        return _count_admin_users_conn(conn)


def upgrade_guest_user(
    user_id: int,
    username: str,
    password: str,
    *,
    display_name: Optional[str] = None,
    is_admin: Optional[bool | int] = None,
    auto_admin_if_first: bool = False,
) -> dict[str, Any]:
    """Atomically promote a guest account in place, keeping the exact `user_id` and all data."""
    uid = int(user_id)
    clean_username = str(username or "").strip()
    if not clean_username:
        raise ValueError("Username is required.")
    pw_hash = hash_password(password)
    now = time.time()

    with UnitOfWork() as conn:
        cur_row = conn.execute("SELECT * FROM users WHERE id = ? LIMIT 1", (uid,)).fetchone()
        if cur_row is None:
            raise LookupError("User not found.")
        if int(cur_row["is_guest"] or 0) != 1:
            raise ValueError("Account is already registered.")
        dup = conn.execute(
            "SELECT id FROM users WHERE username = ? COLLATE NOCASE AND id != ? LIMIT 1",
            (clean_username, uid),
        ).fetchone()
        if dup is not None:
            raise ValueError("Username is already taken.")

        clean_display = (
            str(display_name).strip()
            if display_name is not None and str(display_name).strip()
            else clean_username
        )
        if is_admin is not None:
            eff_admin = 1 if is_admin else 0
        elif auto_admin_if_first and _count_admin_users_conn(conn) == 0:
            eff_admin = 1
        else:
            eff_admin = int(cur_row["is_admin"] or 0)

        try:
            conn.execute(
                """UPDATE users
                   SET username = ?, display_name = ?, password_hash = ?,
                       is_guest = 0, is_admin = ?, updated_at = ?
                   WHERE id = ?""",
                (clean_username, clean_display, pw_hash, eff_admin, now, uid),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Username is already taken.") from exc
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(updated)


def update_user_display_name(user_id: int, display_name: str) -> Optional[dict[str, Any]]:
    """Update a user's display name cleanly."""
    clean_display = str(display_name or "").strip()
    if not clean_display:
        raise ValueError("Display name must not be empty.")
    uid = int(user_id)
    now = time.time()
    with UnitOfWork() as conn:
        cur = conn.execute(
            "UPDATE users SET display_name = ?, updated_at = ? WHERE id = ?",
            (clean_display, now, uid),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(row) if row is not None else None


def update_user_password(user_id: int, new_password: str) -> Optional[dict[str, Any]]:
    """Update password hash and atomically increment `token_version` to revoke prior tokens."""
    pw_hash = hash_password(new_password)
    uid = int(user_id)
    now = time.time()
    with UnitOfWork() as conn:
        cur = conn.execute(
            """UPDATE users
               SET password_hash = ?,
                   token_version = COALESCE(token_version, 1) + 1,
                   updated_at = ?
               WHERE id = ?""",
            (pw_hash, now, uid),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(row) if row is not None else None


def set_user_admin(user_id: int, is_admin: bool | int) -> Optional[dict[str, Any]]:
    """Grant or revoke the `is_admin` flag on a user account."""
    uid = int(user_id)
    now = time.time()
    with UnitOfWork() as conn:
        cur = conn.execute(
            "UPDATE users SET is_admin = ?, updated_at = ? WHERE id = ?",
            (1 if is_admin else 0, now, uid),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(row) if row is not None else None


def delete_user_account(user_id: int) -> dict[str, Any]:
    """Atomically delete a user account and all personal records, transferring/purging sessions."""
    uid = int(user_id)
    now = time.time()
    purged_sessions = 0
    transferred_sessions: dict[int, int] = {}

    with UnitOfWork() as conn:
        sess_rows = conn.execute(
            """SELECT DISTINCT id FROM sessions
               WHERE host_user_id = ?
                  OR id IN (SELECT session_id FROM session_members WHERE user_id = ?)""",
            (uid, uid),
        ).fetchall()
        session_ids = [int(r["id"]) for r in sess_rows if r["id"] is not None]

        for sid in session_ids:
            conn.execute(
                "DELETE FROM session_members WHERE session_id = ? AND user_id = ?",
                (sid, uid),
            )
            rem_rows = conn.execute(
                """SELECT user_id FROM session_members
                   WHERE session_id = ?
                   ORDER BY COALESCE(joined_at, 0) ASC, user_id ASC""",
                (sid,),
            ).fetchall()
            remaining_members = [int(r["user_id"]) for r in rem_rows if r["user_id"] is not None]

            sess_row = conn.execute(
                """SELECT host_user_id, turn_order, current_turn_index, pending_picks_json, character_id
                   FROM sessions WHERE id = ? LIMIT 1""",
                (sid,),
            ).fetchone()
            if sess_row is None:
                continue

            try:
                old_to = [int(x) for x in json.loads(sess_row["turn_order"] or "[]") if x is not None]
            except (ValueError, TypeError):
                old_to = []

            # Preserve surviving co-op participants present in either session_members or turn_order
            remaining_all: list[int] = list(remaining_members)
            for member_id in old_to:
                if member_id != uid and member_id not in remaining_all:
                    remaining_all.append(member_id)

            if not remaining_all:
                purge_session_records(conn, sid)
                purged_sessions += 1
                continue

            old_idx = int(sess_row["current_turn_index"] or 0)
            removed_before = sum(1 for idx, member_id in enumerate(old_to) if member_id == uid and idx < old_idx)
            new_to = [member_id for member_id in old_to if member_id != uid]
            if not new_to:
                new_to = [remaining_all[0]]
                new_idx = 0
            else:
                new_idx = max(0, old_idx - removed_before) % len(new_to)

            try:
                picks = json.loads(sess_row["pending_picks_json"] or "{}")
                if not isinstance(picks, dict):
                    picks = {}
            except (ValueError, TypeError):
                picks = {}
            picks.pop(str(uid), None)

            new_host_id = int(sess_row["host_user_id"]) if sess_row["host_user_id"] is not None else remaining_all[0]
            new_char_id = sess_row["character_id"]
            host_changed = sess_row["host_user_id"] is None or int(sess_row["host_user_id"]) == uid
            deleted_char_match = False
            if new_char_id is not None:
                c_owner = conn.execute(
                    "SELECT user_id FROM characters WHERE id = ? LIMIT 1",
                    (new_char_id,),
                ).fetchone()
                if c_owner is not None and int(c_owner["user_id"]) == uid:
                    deleted_char_match = True
            if host_changed:
                new_host_id = remaining_all[0]
                transferred_sessions[sid] = new_host_id
            if host_changed or deleted_char_match:
                nh_char = conn.execute(
                    """SELECT id FROM characters
                       WHERE user_id = ?
                       ORDER BY CASE WHEN active_session_id = ? THEN 0 WHEN is_active = 1 THEN 1 ELSE 2 END, id DESC
                       LIMIT 1""",
                    (new_host_id, sid),
                ).fetchone()
                new_char_id = int(nh_char["id"]) if nh_char is not None else None

            conn.execute(
                """UPDATE sessions
                   SET host_user_id = ?, character_id = ?, turn_order = ?,
                       current_turn_index = ?, pending_picks_json = ?, updated_at = ?
                   WHERE id = ?""",
                (
                    new_host_id,
                    new_char_id,
                    json.dumps(new_to),
                    new_idx,
                    json.dumps(picks),
                    now,
                    sid,
                ),
            )

        conn.execute("DELETE FROM session_members WHERE user_id = ?", (uid,))
        conn.execute(
            "DELETE FROM inventory WHERE user_id = ? OR character_id IN (SELECT id FROM characters WHERE user_id = ?)",
            (uid, uid),
        )
        conn.execute(
            "DELETE FROM adventure_saves WHERE user_id = ? OR character_id IN (SELECT id FROM characters WHERE user_id = ?)",
            (uid, uid),
        )
        conn.execute("DELETE FROM characters WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM user_settings WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM user_folklore_codex WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM user_bestiary_codex WHERE user_id = ?", (uid,))
        conn.execute("DELETE FROM user_patron_compendium WHERE user_id = ?", (uid,))
        cur = conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        deleted = cur.rowcount > 0
        if deleted:
            _record_revoked_user_conn(conn, uid, now)

    return {
        "deleted": deleted,
        "user_id": uid,
        "purged_sessions": purged_sessions,
        "transferred_sessions": transferred_sessions,
    }


def prune_abandoned_guests(max_age_days: int = 7) -> int:
    """Prune stale empty guest accounts older than `max_age_days` that own zero game data."""
    now = time.time()
    cutoff = now - max(0.0, float(max_age_days)) * 86400.0
    with UnitOfWork() as conn:
        rows = conn.execute(
            """SELECT u.id FROM users u
               WHERE u.is_guest = 1
                 AND u.created_at < ?
                 AND u.updated_at < ?
                 AND NOT EXISTS (SELECT 1 FROM characters c WHERE c.user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM adventure_saves a WHERE a.user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM session_members sm WHERE sm.user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM sessions s WHERE s.host_user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM inventory i WHERE i.user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM user_folklore_codex fc WHERE fc.user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM user_bestiary_codex bc WHERE bc.user_id = u.id)
                 AND NOT EXISTS (SELECT 1 FROM user_patron_compendium pc WHERE pc.user_id = u.id)""",
            (cutoff, cutoff),
        ).fetchall()
        stale_ids = [int(r["id"]) for r in rows if r["id"] is not None]
        if not stale_ids:
            return 0
        ids_json = json.dumps(stale_ids)
        conn.execute(
            "DELETE FROM user_settings WHERE user_id IN (SELECT value FROM json_each(?))",
            (ids_json,),
        )
        cur = conn.execute(
            "DELETE FROM users WHERE id IN (SELECT value FROM json_each(?))",
            (ids_json,),
        )
        deleted_cnt = int(cur.rowcount or 0)
        if deleted_cnt > 0:
            for gid in stale_ids:
                _record_revoked_user_conn(conn, gid, now)
        return deleted_cnt
