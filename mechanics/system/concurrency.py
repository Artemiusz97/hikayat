"""Layer-2 in-process locks for sessions, users, and hierarchical adventure actions.

Belongs here: non-blocking in-process lock acquisition/release and pure `LockAcquisitionError` signaling.
Does not belong here: SQLite lock tables or HTTP 409 exception mapping (`server.py`, `api/`).
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging
from typing import AsyncGenerator, Iterable, Optional
import uuid

import db

log = logging.getLogger("hikayat.concurrency")


class LockAcquisitionError(Exception):
    pass


def _resolve_lock_user_id(user_id: int) -> int:
    uid = int(user_id)
    try:
        canon = db.resolve_canonical_user_id(uid)
        if canon and int(canon) > 0:
            return int(canon)
    except Exception:
        pass
    return uid


async def await_uninterruptible(coro, *, reraise_cancel: bool = True):
    """Await a short transactional coroutine without letting outer cancellation abort DB cleanup.

    If the inner task itself is cancelled directly, propagate CancelledError immediately instead
    of looping on asyncio.shield(task).
    """
    task = asyncio.ensure_future(coro)
    deferred_cancel: Optional[asyncio.CancelledError] = None
    while True:
        try:
            res = await asyncio.shield(task)
            break
        except asyncio.CancelledError as c_err:
            if task.cancelled():
                raise
            deferred_cancel = c_err
            if task.done():
                res = task.result()
                break
    if deferred_cancel is not None and reraise_cancel:
        raise deferred_cancel
    return res


@asynccontextmanager
async def distributed_session_lock(
    session_id: int,
    owner_id: Optional[str] = None,
) -> AsyncGenerator[None, None]:
    """Acquire an exclusive in-process lock for session state mutations.

    Raises LockAcquisitionError if the lock is already held.
    """
    if not owner_id:
        owner_id = str(uuid.uuid4())
    lock_key = f"session_{session_id}"

    acquired = bool(db.acquire_distributed_lock(lock_key, owner_id))
    if not acquired:
        log.warning(f"Failed to acquire in-process lock for session {session_id} by {owner_id}")
        raise LockAcquisitionError("Turn resolution currently in progress for this session. Please wait.")

    try:
        yield
    finally:
        try:
            db.release_distributed_lock(lock_key, owner_id)
        except Exception as exc:
            log.exception("Failed to release in-process lock %s: %s", lock_key, exc)


@asynccontextmanager
async def distributed_user_lock(
    user_id: int,
    owner_id: Optional[str] = None,
) -> AsyncGenerator[None, None]:
    """Acquire an exclusive in-process lock for user-level operations.

    Raises LockAcquisitionError if the lock is already held.
    """
    if not owner_id:
        owner_id = str(uuid.uuid4())
    canon_uid = _resolve_lock_user_id(user_id)
    lock_key = f"user_{canon_uid}"

    acquired = bool(db.acquire_distributed_lock(lock_key, owner_id))
    if not acquired:
        log.warning(f"Failed to acquire in-process lock for user {canon_uid} by {owner_id}")
        raise LockAcquisitionError("Adventure start already in progress for this user.")

    try:
        yield
    finally:
        try:
            db.release_distributed_lock(lock_key, owner_id)
        except Exception as exc:
            log.exception("Failed to release in-process lock %s: %s", lock_key, exc)


@asynccontextmanager
async def distributed_adventure_lock(
    user_id: Optional[int],
    session_ids: int | Iterable[int] | None = None,
    owner_id: Optional[str] = None,
) -> AsyncGenerator[None, None]:
    """Acquire hierarchical `user_{uid}` BEFORE sorted `session_{sid}` locks.

    Eliminates cross-endpoint races and ABBA deadlocks across start/load/save/end/companion flows.
    Raises LockAcquisitionError if any required lock is already held.
    """
    if not owner_id:
        owner_id = str(uuid.uuid4())

    lock_keys: list[str] = []
    if user_id is not None and int(user_id) > 0:
        canon_uid = _resolve_lock_user_id(int(user_id))
        lock_keys.append(f"user_{canon_uid}")

    raw_sids: list[int] = []
    if isinstance(session_ids, int):
        raw_sids = [session_ids]
    elif session_ids is not None:
        raw_sids = [int(s) for s in session_ids if s is not None and int(s) > 0]

    for sid in sorted({s for s in raw_sids if s > 0}):
        lock_keys.append(f"session_{sid}")

    acquired_keys: list[str] = []
    try:
        for lk in lock_keys:
            ok = bool(db.acquire_distributed_lock(lk, owner_id))
            if not ok:
                log.warning("Failed to acquire hierarchical lock %s by %s", lk, owner_id)
                err_msg = (
                    "Adventure start already in progress for this user. Please wait."
                    if lk.startswith("user_")
                    else "Another action is currently in progress for this adventure session. Please wait."
                )
                raise LockAcquisitionError(err_msg)
            acquired_keys.append(lk)
        yield
    finally:
        for lk in reversed(acquired_keys):
            try:
                db.release_distributed_lock(lk, owner_id)
            except Exception as exc:
                log.exception("Failed to release hierarchical lock %s: %s", lk, exc)


@asynccontextmanager
async def acquire_background_session_lock(
    session_id: int,
    *,
    retries: int = 12,
    delay_seconds: float = 0.5,
) -> AsyncGenerator[bool, None]:
    """Retry non-blocking session lock briefly so background jobs serialize behind an active turn."""
    lock_key = f"session_{session_id}"
    owner_id = str(uuid.uuid4())
    acquired = False
    try:
        attempts = max(1, int(retries or 1))
        for attempt in range(attempts):
            acquired = bool(db.acquire_distributed_lock(lock_key, owner_id))
            if acquired:
                break
            if attempt + 1 < attempts:
                await asyncio.sleep(delay_seconds)
        yield acquired
    finally:
        if acquired:
            try:
                db.release_distributed_lock(lock_key, owner_id)
            except Exception as exc:
                log.exception("Failed to release background lock %s: %s", lock_key, exc)
