from __future__ import annotations

import asyncio
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
import logging
import sys
import threading
import time
import httpx
from openai import APIError as OpenAIAPIError
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from typing import Any, Dict, List, Optional

from db.core.module_proxy import callable_accepts_kwarg as _callable_accepts_kwarg_impl
from mechanics.system.concurrency import await_uninterruptible as _await_uninterruptible_shared

log = logging.getLogger(__name__)
logger = log


def _callable_accepts_kwarg(fn: Any, kwarg: str) -> bool:
    """Returns True if callable (or wrapped mock side_effect) accepts `kwarg` or `**kwargs`."""
    return _callable_accepts_kwarg_impl(fn, kwarg)


def _is_llm_unavailable_exception(exc: BaseException) -> bool:
    """Return True only when an exception originates from upstream LLM/network unavailability."""
    if isinstance(exc, (OpenAIAPIError, httpx.HTTPError, TimeoutError, ConnectionError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, RuntimeError) and "all llm candidate models in fallback chain failed" in str(exc).lower():
        return True
    cause = getattr(exc, "__cause__", None)
    if cause is not None and cause is not exc:
        return _is_llm_unavailable_exception(cause)
    return False


_BACKGROUND_TASKS: set[asyncio.Task] = set()

WATERFALL_PHASES = (
    "preload_ms",
    "classify_ms",
    "mechanics_ms",
    "prompt_build_ms",
    "llm_ttft_ms",
    "llm_stream_ms",
    "post_process_ms",
    "db_commit_ms",
    "enrich_ms",
    "ws_broadcast_ms",
)
_TURN_WATERFALL_LOCK = threading.Lock()
_RECENT_TURN_WATERFALLS: deque[Dict[str, Any]] = deque(maxlen=20)
_ACTIVE_TURN_TIMER: ContextVar[Optional["TurnPhaseTimer"]] = ContextVar(
    "_active_turn_timer", default=None
)


def record_turn_waterfall(entry: Dict[str, Any]) -> None:
    """Append a normalized turn latency waterfall snapshot to the bounded ring buffer."""
    if not isinstance(entry, dict):
        return
    with _TURN_WATERFALL_LOCK:
        _RECENT_TURN_WATERFALLS.append(dict(entry))


def get_recent_turn_waterfalls() -> List[Dict[str, Any]]:
    """Return a snapshot list of up to the 20 most recent turn latency waterfalls."""
    with _TURN_WATERFALL_LOCK:
        return [dict(item) for item in _RECENT_TURN_WATERFALLS]


def reset_turn_waterfalls() -> None:
    """Clear recorded turn latency waterfalls (used in test isolation)."""
    with _TURN_WATERFALL_LOCK:
        _RECENT_TURN_WATERFALLS.clear()


class TurnPhaseTimer:
    """Lightweight per-turn latency timer tracking deterministic and LLM execution phases."""

    def __init__(
        self,
        *,
        session_id: Optional[int] = None,
        turn_id: Optional[str] = None,
    ) -> None:
        self.session_id = session_id
        self.turn_id = turn_id
        self.started_at = time.perf_counter()
        self.timestamp = time.time()
        self.phases: Dict[str, float] = {k: 0.0 for k in WATERFALL_PHASES}
        self._lock = threading.Lock()
        self._committed = False
        self._committed_snapshot: Optional[Dict[str, Any]] = None

    def add_ms(self, phase: str, elapsed_ms: float) -> None:
        """Accumulate positive elapsed milliseconds onto `phase` (no-op after `commit()`)."""
        if phase not in self.phases:
            return
        try:
            delta = float(elapsed_ms)
        except (TypeError, ValueError):
            return
        if delta <= 0.0:
            return
        with self._lock:
            if self._committed:
                return
            self.phases[phase] += delta

    def set_ms(self, phase: str, elapsed_ms: float) -> None:
        """Set `phase` duration in milliseconds (clamped to `>= 0`; no-op after `commit()`)."""
        if phase not in self.phases:
            return
        try:
            clean = max(0.0, float(elapsed_ms))
        except (TypeError, ValueError):
            return
        with self._lock:
            if self._committed:
                return
            self.phases[phase] = clean

    @contextmanager
    def measure(self, phase: str):
        """Measure elapsed wall time in milliseconds for `phase` and add it."""
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.add_ms(phase, (time.perf_counter() - t0) * 1000.0)

    def _snapshot_locked(self) -> Dict[str, Any]:
        if self._committed_snapshot is not None:
            return dict(self._committed_snapshot)
        wall_ms = (time.perf_counter() - self.started_at) * 1000.0
        sum_ms = sum(float(v) for v in self.phases.values())
        snap: Dict[str, Any] = {
            "timestamp": round(self.timestamp, 3),
            "session_id": self.session_id,
            "turn_id": self.turn_id,
        }
        for k in WATERFALL_PHASES:
            snap[k] = round(float(self.phases.get(k, 0.0) or 0.0), 1)
        snap["total_ms"] = round(max(wall_ms, sum_ms), 1)
        return snap

    def to_dict(self) -> Dict[str, Any]:
        """Serialize current phase timings and `total_ms`."""
        with self._lock:
            return self._snapshot_locked()

    def commit(self) -> Dict[str, Any]:
        """Freeze and record this timer snapshot into `_RECENT_TURN_WATERFALLS` once."""
        with self._lock:
            if self._committed and self._committed_snapshot is not None:
                return dict(self._committed_snapshot)
            snap = self._snapshot_locked()
            self._committed = True
            self._committed_snapshot = dict(snap)
        record_turn_waterfall(snap)
        return snap


@contextmanager
def active_turn_timer(timer: Optional[TurnPhaseTimer]):
    """Bind a `TurnPhaseTimer` to the active async/sync execution context."""
    token = _ACTIVE_TURN_TIMER.set(timer)
    try:
        yield timer
    finally:
        _ACTIVE_TURN_TIMER.reset(token)


def get_active_turn_timer() -> Optional[TurnPhaseTimer]:
    """Return the active `TurnPhaseTimer` from the current ContextVar, or None."""
    return _ACTIVE_TURN_TIMER.get()


class TurnResponse(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    success: bool
    session: Dict[str, Any]
    outcome: Dict[str, Any]          # Always a dict — outcome is coerced before storing here
    action: Dict[str, Any]
    actions: List[Dict[str, Any]] = []
    items_gained_by_user: Dict[Any, List[str]]   # {user_id: [item_name, ...]}
    xp_gained: int
    levels_gained: List[int]
    xp_by_user: Dict[Any, int] = {}
    levels_by_user: Dict[Any, List[int]] = {}
    new_char: Dict[str, Any]
    scene_persisted: bool = False
    scene_title: str = ""
    next_narrative: str = ""
    cleaned_choices: List[Dict[str, Any]] = Field(default_factory=list)
    season_arrival_toast: Optional[Dict[str, Any]] = None
    combat_report: Optional[Dict[str, Any]] = None


async def _await_uninterruptible(coro, *, reraise_cancel: bool = True):
    """Await a short transactional coroutine without letting task cancellation abort DB cleanup."""
    return await _await_uninterruptible_shared(coro, reraise_cancel=reraise_cancel)


def _get_turn_service():
    """Resolve TurnService dynamically so test monkeypatches on services.turn_service.TurnService apply."""
    mod = sys.modules.get("services.turn_service")
    if mod is None:
        import services.turn_service as mod
    return mod.TurnService
