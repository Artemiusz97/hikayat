"""Layer-3 bounded LRU+TTL HTTP idempotency key store for high-value mutations."""
from __future__ import annotations

from collections import OrderedDict
import copy
from dataclasses import dataclass
import hashlib
import threading
import time
from typing import Any, Optional, Tuple

MAX_IDEMPOTENCY_KEY_LEN = 128
DEFAULT_MAX_ENTRIES = 512
DEFAULT_TTL_SECONDS = 120.0

IdempotencyKeyTuple = Tuple[int, str, str, str]


@dataclass
class IdempotencyEntry:
    """Tracks in-flight or completed HTTP response metadata for a scoped idempotency key."""

    key: IdempotencyKeyTuple
    state: str
    created_at: float
    updated_at: float
    status_code: Optional[int] = None
    body: Any = None
    accepted_response: Optional[Tuple[int, Any]] = None


class IdempotencyStore:
    """Thread-safe bounded LRU+TTL idempotency store scoped by `(user_id, method, route_key, key_hash)`."""

    def __init__(
        self,
        *,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
    ) -> None:
        self.max_entries = max(1, int(max_entries))
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self._lock = threading.Lock()
        self._entries: "OrderedDict[IdempotencyKeyTuple, IdempotencyEntry]" = OrderedDict()

    @staticmethod
    def hash_raw_key(raw_key: str) -> str:
        """Validate length/control chars on a client key and return its SHA-256 hex digest."""
        if not isinstance(raw_key, str):
            raise ValueError("Idempotency-Key must be a string.")
        stripped = raw_key.strip()
        if not stripped:
            raise ValueError("Idempotency-Key cannot be empty.")
        if len(stripped) > MAX_IDEMPOTENCY_KEY_LEN or any(ch in stripped for ch in ("\r", "\n", "\x00")):
            raise ValueError(f"Idempotency-Key header must be <= {MAX_IDEMPOTENCY_KEY_LEN} printable characters.")
        return hashlib.sha256(stripped.encode("utf-8")).hexdigest()

    def _prune_expired_locked(self, now: float) -> None:
        cutoff = now - self.ttl_seconds
        expired = [k for k, v in self._entries.items() if v.updated_at <= cutoff]
        for k in expired:
            self._entries.pop(k, None)

    def begin(
        self,
        canonical_user_id: int,
        method: str,
        route_key: str,
        raw_key: str,
    ) -> Tuple[str, IdempotencyEntry]:
        """Acquire or inspect an idempotency slot; returns `('acquired' | 'in_flight' | 'replay', entry)`."""
        key_hash = self.hash_raw_key(raw_key)
        full_key: IdempotencyKeyTuple = (
            int(canonical_user_id),
            str(method or "POST").upper(),
            str(route_key or ""),
            key_hash,
        )
        now = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now)
            existing = self._entries.get(full_key)
            if existing is not None:
                self._entries.move_to_end(full_key)
                if existing.state == "done":
                    return ("replay", copy.deepcopy(existing))
                return ("in_flight", copy.deepcopy(existing))

            while len(self._entries) >= self.max_entries:
                self._entries.popitem(last=False)

            entry = IdempotencyEntry(
                key=full_key,
                state="in_flight",
                created_at=now,
                updated_at=now,
            )
            self._entries[full_key] = entry
            return ("acquired", copy.deepcopy(entry))

    def record_accepted(
        self,
        full_key: IdempotencyKeyTuple,
        status_code: int,
        body: Any,
    ) -> None:
        """Attach an accepted `202` payload to an active `in_flight` async-WS entry."""
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(full_key)
            if entry is None:
                return
            entry.accepted_response = (int(status_code), copy.deepcopy(body))
            entry.updated_at = now
            self._entries.move_to_end(full_key)

    def complete(
        self,
        full_key: IdempotencyKeyTuple,
        status_code: int,
        body: Any,
    ) -> None:
        """Transition an entry to `'done'` and store its replayable HTTP status and JSON body."""
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(full_key)
            if entry is None:
                entry = IdempotencyEntry(
                    key=full_key,
                    state="done",
                    created_at=now,
                    updated_at=now,
                )
                while len(self._entries) >= self.max_entries:
                    self._entries.popitem(last=False)
                self._entries[full_key] = entry
            entry.state = "done"
            entry.status_code = int(status_code)
            entry.body = copy.deepcopy(body)
            entry.updated_at = now
            self._entries.move_to_end(full_key)

    def evict(self, full_key: IdempotencyKeyTuple) -> None:
        """Remove an entry (e.g. on unhandled 5xx failure) so a subsequent retry can re-execute."""
        with self._lock:
            self._entries.pop(full_key, None)

    def clear(self) -> None:
        """Clear all stored entries (for deterministic test isolation)."""
        with self._lock:
            self._entries.clear()


idempotency_store = IdempotencyStore(
    max_entries=DEFAULT_MAX_ENTRIES,
    ttl_seconds=DEFAULT_TTL_SECONDS,
)


def reset_idempotency_store() -> None:
    """Reset the singleton `idempotency_store` between tests."""
    idempotency_store.clear()


__all__ = [
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TTL_SECONDS",
    "IdempotencyEntry",
    "IdempotencyKeyTuple",
    "IdempotencyStore",
    "MAX_IDEMPOTENCY_KEY_LEN",
    "idempotency_store",
    "reset_idempotency_store",
]
