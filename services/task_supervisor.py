"""Layer-3 asyncio background task supervisor for clean tracked spawning and bounded shutdown."""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Coroutine, Dict

logger = logging.getLogger("hikayat-supervisor")


class TaskSupervisor:
    """Tracks background asyncio tasks and enforces bounded drain-then-cancel shutdown."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()
        self._drain_tasks: set[asyncio.Task] = set()
        self._shutting_down: bool = False
        self._lock = threading.Lock()

    @property
    def is_shutting_down(self) -> bool:
        """Return True once `shutdown()` has been initiated and until `reset()` is called."""
        with self._lock:
            return self._shutting_down

    def spawn(
        self,
        coro: Coroutine[Any, Any, Any],
        *,
        name: str,
        drain_on_shutdown: bool = False,
    ) -> asyncio.Task:
        """Spawn and track a named asyncio task, rejecting spawns once shutting down."""
        with self._lock:
            if self._shutting_down:
                if hasattr(coro, "close"):
                    try:
                        coro.close()
                    except Exception:
                        pass
                raise RuntimeError(f"TaskSupervisor is shutting down; rejected spawn '{name}'")

        task: asyncio.Task = asyncio.create_task(coro, name=name)
        with self._lock:
            self._tasks.add(task)
            if drain_on_shutdown:
                self._drain_tasks.add(task)

        def _on_done(done_task: asyncio.Task) -> None:
            with self._lock:
                self._tasks.discard(done_task)
                self._drain_tasks.discard(done_task)
            if done_task.cancelled():
                return
            try:
                exc = done_task.exception()
            except asyncio.CancelledError:
                return
            except Exception as err:
                logger.error("Failed inspecting task '%s' exception: %s", done_task.get_name(), err)
                return
            if exc is not None:
                logger.error(
                    "Unhandled exception in supervised task '%s': %s",
                    done_task.get_name(),
                    exc,
                    exc_info=(type(exc), exc, exc.__traceback__),
                )

        task.add_done_callback(_on_done)
        return task

    async def shutdown(self, drain_timeout: float = 5.0, cancel_timeout: float = 3.0) -> Dict[str, int]:
        """Drain critical DB-writing tasks up to `drain_timeout`, then cancel remaining tasks."""
        with self._lock:
            self._shutting_down = True
            drain_pending = [t for t in list(self._drain_tasks) if not t.done()]

        drained = 0
        cancelled = 0
        timed_out = 0

        if drain_pending:
            done, _still = await asyncio.wait(
                drain_pending,
                timeout=max(0.0, float(drain_timeout)),
            )
            drained = len(done)

        with self._lock:
            remaining = [t for t in list(self._tasks) if not t.done()]

        if remaining:
            for t in remaining:
                t.cancel()
            try:
                await asyncio.wait_for(
                    asyncio.gather(*remaining, return_exceptions=True),
                    timeout=max(0.0, float(cancel_timeout)),
                )
                cancelled = len(remaining)
            except asyncio.TimeoutError:
                timed_out = sum(1 for t in remaining if not t.done())
                cancelled = len(remaining) - timed_out

        return {
            "drained": drained,
            "cancelled": cancelled,
            "timed_out": timed_out,
        }

    def reset(self) -> None:
        """Cancel any lingering tasks and reset supervisor state for test/lifespan isolation."""
        with self._lock:
            tracked = list(self._tasks)
            self._tasks.clear()
            self._drain_tasks.clear()
            self._shutting_down = False
        for t in tracked:
            try:
                if not t.done():
                    t.cancel()
            except RuntimeError:
                pass


task_supervisor = TaskSupervisor()

__all__ = ["TaskSupervisor", "task_supervisor"]
