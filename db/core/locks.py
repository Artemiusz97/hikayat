"""Thread-safe in-process concurrency lock registry for sessions, users, and background jobs.

Belongs here: synchronous in-memory `acquire_distributed_lock`, `release_distributed_lock`, and `reset_in_process_locks`.
Does not belong here: SQLite I/O, asyncio thread hops, or HTTP exception mapping.
"""
from __future__ import annotations

import threading
from typing import Dict

_LOCK = threading.Lock()
_HELD_LOCKS: Dict[str, str] = {}


def acquire_distributed_lock(
    lock_key: str,
    owner_id: str,
    timeout_seconds: int = 210,
) -> bool:
    """Acquire an in-process exclusive lock for `lock_key` under `owner_id`.

    Re-entrant when `lock_key` is already held by the same `owner_id`.
    Returns True if acquired, False if held by another owner.
    """
    _ = timeout_seconds
    key = str(lock_key)
    owner = str(owner_id)
    with _LOCK:
        cur_owner = _HELD_LOCKS.get(key)
        if cur_owner is None or cur_owner == owner:
            _HELD_LOCKS[key] = owner
            return True
        return False


def release_distributed_lock(lock_key: str, owner_id: str) -> bool:
    """Release `lock_key` if currently held by `owner_id`."""
    key = str(lock_key)
    owner = str(owner_id)
    with _LOCK:
        if _HELD_LOCKS.get(key) == owner:
            del _HELD_LOCKS[key]
            return True
        return False


def reset_in_process_locks() -> None:
    """Clear all in-process locks (for DB isolation switches and test teardown)."""
    with _LOCK:
        _HELD_LOCKS.clear()
