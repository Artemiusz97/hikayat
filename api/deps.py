from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import inspect
import json
import logging
from typing import Any, AsyncGenerator, Dict, Iterable, List, Optional, Tuple
from fastapi import HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

import db
from db import adb
import game_engine
from mechanics.system import skill_check
from mechanics.system.text_bounds import (
    CALENDAR_PIN_TEXT_MAX,
    CLASS_DESC_MAX,
    CUSTOM_GENDER_MAX,
    CUSTOM_RACE_MAX,
    DISPLAY_TITLE_MAX_LEN,
    HERO_NAME_MAX,
    MAX_ACTIVE_SESSION_SLOTS,
    PLAYER_ACTION_MAX,
    PLAYER_DM_MAX,
    RACE_DESC_MAX,
    WEAPON_DESC_MAX,
)
from mechanics.system.concurrency import (
    LockAcquisitionError,
    distributed_adventure_lock as _core_distributed_adventure_lock,
    distributed_session_lock as _core_distributed_session_lock,
    distributed_user_lock as _core_distributed_user_lock,
)
from content import character_data as cd
from services.crash_capture import to_json_safe as _crash_to_json_safe
from services.idempotency import (
    IdempotencyKeyTuple,
    IdempotencyStore,
    idempotency_store,
)
from services.task_supervisor import task_supervisor

logger = logging.getLogger("hikayat-server")


def _normalize_text_for_bounds(v: Any) -> Any:
    """Normalize CRLF/CR line endings and surrounding whitespace before Pydantic max_length checks."""
    if isinstance(v, str):
        return v.replace("\r\n", "\n").replace("\r", "\n").strip()
    return v


@asynccontextmanager
async def distributed_session_lock(session_id: int, owner_id: Optional[str] = None) -> AsyncGenerator[None, None]:
    """HTTP-layer session lock wrapper mapping LockAcquisitionError to HTTPException(409)."""
    try:
        async with _core_distributed_session_lock(session_id, owner_id=owner_id):
            yield
    except LockAcquisitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@asynccontextmanager
async def distributed_user_lock(user_id: int, owner_id: Optional[str] = None) -> AsyncGenerator[None, None]:
    """HTTP-layer user lock wrapper mapping LockAcquisitionError to HTTPException(409)."""
    try:
        async with _core_distributed_user_lock(user_id, owner_id=owner_id):
            yield
    except LockAcquisitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@asynccontextmanager
async def distributed_adventure_lock(
    user_id: Optional[int],
    session_ids: int | Iterable[int] | None = None,
    owner_id: Optional[str] = None,
) -> AsyncGenerator[None, None]:
    """HTTP-layer hierarchical lock wrapper mapping LockAcquisitionError to HTTPException(409)."""
    try:
        async with _core_distributed_adventure_lock(user_id, session_ids=session_ids, owner_id=owner_id):
            yield
    except LockAcquisitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def ensure_realm_comms_available(
    session_id: int,
    node_id: str | None = None,
    *,
    session: dict[str, Any] | None = None,
    allow_spirit_relay: bool = False,
) -> dict[str, Any]:
    """Enforces realm comms_isolated gating for remote Phone/Realty/Bounty/E-Shop REST actions."""
    from mechanics.world.locations.realms import check_realm_comms_available

    eff_nid = node_id if node_id is not None else (
        (session or {}).get("current_node_id") if isinstance(session, dict) else None
    )
    comms = await adb(check_realm_comms_available, int(session_id), eff_nid)
    if not comms.get("available") and not (allow_spirit_relay and comms.get("supports_spirit_relay")):
        raise HTTPException(
            status_code=403,
            detail=str(comms.get("reason") or "No signal — isolated realm."),
        )
    return comms


_CRITICAL_WS_FRAME_TYPES = frozenset({
    "STREAM_START",
    "STREAM_RESET",
    "TURN_COMPLETE",
    "STREAM_END",
    "NEW_SCENE",
    "STREAM_ERROR",
    "TURN_CANCELLED",
    "KICKED",
    "PRESENCE_UPDATE",
})

_TERMINAL_OR_BOUNDARY_WS_TYPES = frozenset({
    "STREAM_START",
    "STREAM_RESET",
    "STREAM_END",
    "NEW_SCENE",
    "TURN_COMPLETE",
    "TURN_CANCELLED",
    "STREAM_ERROR",
})


class ConnectionManager:
    """WebSocket Connection Manager with bounded per-client send queues and supervised writers."""

    def __init__(
        self,
        *,
        queue_maxsize: int = 64,
        send_timeout: float = 10.0,
        coalesce_depth_threshold: int = 32,
    ):
        self.active_connections: Dict[int, List[Dict[str, Any]]] = {}
        self.queue_maxsize = max(1, int(queue_maxsize))
        self.send_timeout = max(0.05, float(send_timeout))
        self.coalesce_depth_threshold = max(0, int(coalesce_depth_threshold))

    @staticmethod
    def _normalize_session_id(session_id: int | str) -> int | str:
        try:
            return int(session_id)
        except (ValueError, TypeError):
            return session_id

    def _get_session_entries(self, clean_sid: int | str) -> List[Dict[str, Any]]:
        conns = self.active_connections.get(clean_sid)
        if conns is not None:
            return conns
        if isinstance(clean_sid, int):
            return self.active_connections.get(str(clean_sid), [])
        if isinstance(clean_sid, str) and clean_sid.isdigit():
            return self.active_connections.get(int(clean_sid), [])
        return []

    def _is_entry_active(self, clean_sid: int | str, entry: Dict[str, Any]) -> bool:
        if entry.get("closed"):
            return False
        return any(c is entry for c in self._get_session_entries(clean_sid))

    def _schedule_close_ws(self, ws: Any, *, code: int = 1008) -> None:
        if ws is None:
            return
        async def _close_coro():
            try:
                res = ws.close(code=int(code))
                if inspect.isawaitable(res):
                    await asyncio.wait_for(res, timeout=0.5)
            except Exception:
                pass

        if not task_supervisor.is_shutting_down:
            try:
                task_supervisor.spawn(
                    _close_coro(),
                    name="ws_close_stalled",
                    drain_on_shutdown=False,
                )
                return
            except RuntimeError:
                pass
        try:
            res = ws.close(code=int(code))
            if inspect.isawaitable(res):
                res.close()
        except Exception:
            pass

    def _stop_entry_writer(self, entry: Dict[str, Any]) -> Optional[asyncio.Task]:
        entry["closed"] = True
        q = entry.get("queue")
        if isinstance(q, deque):
            q.clear()
        wake = entry.get("wake")
        if isinstance(wake, asyncio.Event):
            wake.set()
        task = entry.get("writer_task")
        entry["writer_task"] = None
        if isinstance(task, asyncio.Task) and not task.done():
            try:
                task.cancel()
            except RuntimeError:
                pass
            return task
        return None

    def _ensure_entry_runtime(self, clean_sid: int | str, entry: Dict[str, Any]) -> None:
        if "queue" not in entry or not isinstance(entry["queue"], deque):
            entry["queue"] = deque()
        if "wake" not in entry or not isinstance(entry["wake"], asyncio.Event):
            entry["wake"] = asyncio.Event()
        if "closed" not in entry:
            entry["closed"] = False
        task = entry.get("writer_task")
        if (task is None or (isinstance(task, asyncio.Task) and task.done())) and not entry.get("closed"):
            if not task_supervisor.is_shutting_down:
                try:
                    entry["writer_task"] = task_supervisor.spawn(
                        self._ws_writer(clean_sid, entry),
                        name=f"ws_writer_{clean_sid}_{entry.get('user_id')}",
                        drain_on_shutdown=False,
                    )
                except RuntimeError:
                    entry["writer_task"] = None

    async def _ws_writer(self, clean_sid: int | str, entry: Dict[str, Any]) -> None:
        q: deque = entry["queue"]
        wake: asyncio.Event = entry["wake"]
        ws = entry.get("ws")
        try:
            while not entry.get("closed"):
                if not q:
                    if not self._is_entry_active(clean_sid, entry):
                        break
                    wake.clear()
                    if not q:
                        await wake.wait()
                    continue
                msg = q.popleft()
                if entry.get("closed") or ws is None:
                    break
                try:
                    await asyncio.wait_for(ws.send_json(msg), timeout=self.send_timeout)
                except asyncio.TimeoutError:
                    logger.warning(
                        "WebSocket send timed out after %.1fs for user %s in session %s; disconnecting stalled client.",
                        self.send_timeout,
                        entry.get("user_id"),
                        clean_sid,
                    )
                    self._schedule_close_ws(ws, code=1008)
                    self.disconnect(clean_sid, ws)
                    break
                except Exception as exc:
                    logger.error(f"Error broadcasting to user {entry.get('user_id')}: {exc}")
                    self.disconnect(clean_sid, ws)
                    break
        except asyncio.CancelledError:
            raise

    def _enqueue_frame(self, entry: Dict[str, Any], safe_message: dict) -> bool:
        q: deque = entry["queue"]
        wake: asyncio.Event = entry["wake"]
        msg = dict(safe_message) if isinstance(safe_message, dict) else safe_message
        msg_type = str(msg.get("type") or "") if isinstance(msg, dict) else ""

        if msg_type == "STREAM_CHUNK" and isinstance(msg, dict):
            field = msg.get("field")
            turn_id = msg.get("turn_id")
            chunk_text = str(msg.get("text") or "")

            def _same_turn(item_obj: dict[str, Any]) -> bool:
                return item_obj.get("turn_id") == turn_id

            if (
                q
                and isinstance(q[-1], dict)
                and q[-1].get("type") == "STREAM_CHUNK"
                and q[-1].get("field") == field
                and _same_turn(q[-1])
            ):
                q[-1]["text"] = str(q[-1].get("text") or "") + chunk_text
                wake.set()
                return True
            if len(q) > self.coalesce_depth_threshold or len(q) >= self.queue_maxsize:
                for idx in range(len(q) - 1, -1, -1):
                    item = q[idx]
                    if not isinstance(item, dict):
                        continue
                    itype = item.get("type")
                    if itype in _TERMINAL_OR_BOUNDARY_WS_TYPES:
                        break
                    if itype == "STREAM_CHUNK":
                        if item.get("field") != field or not _same_turn(item):
                            break
                        item["text"] = str(item.get("text") or "") + chunk_text
                        wake.set()
                        return True

        if len(q) >= self.queue_maxsize:
            if msg_type in _CRITICAL_WS_FRAME_TYPES:
                # 1. Shed coalescible prose chunks first.
                retained = [
                    item
                    for item in q
                    if not (isinstance(item, dict) and item.get("type") == "STREAM_CHUNK")
                ]
                q.clear()
                q.extend(retained)
                # 2. If still full, shed non-critical control/heartbeat/thinking frames.
                if len(q) >= self.queue_maxsize:
                    retained = [
                        item
                        for item in q
                        if isinstance(item, dict) and item.get("type") in _CRITICAL_WS_FRAME_TYPES
                    ]
                    q.clear()
                    q.extend(retained)
                # 3. If still full, supersede older PRESENCE_UPDATE snapshots.
                if len(q) >= self.queue_maxsize:
                    latest_presence_idx = None
                    if msg_type != "PRESENCE_UPDATE":
                        for idx, item in enumerate(q):
                            if isinstance(item, dict) and item.get("type") == "PRESENCE_UPDATE":
                                latest_presence_idx = idx
                    retained = [
                        item
                        for idx, item in enumerate(q)
                        if not (isinstance(item, dict) and item.get("type") == "PRESENCE_UPDATE")
                        or idx == latest_presence_idx
                    ]
                    q.clear()
                    q.extend(retained)
            if len(q) >= self.queue_maxsize:
                return False

        q.append(msg)
        wake.set()
        return True

    async def connect(self, session_id: int, user_id: int, websocket: WebSocket):
        await websocket.accept()
        clean_sid = self._normalize_session_id(session_id)
        if clean_sid not in self.active_connections:
            self.active_connections[clean_sid] = []
        entry: Dict[str, Any] = {
            "ws": websocket,
            "user_id": user_id,
            "queue": deque(),
            "wake": asyncio.Event(),
            "closed": False,
            "writer_task": None,
        }
        self.active_connections[clean_sid].append(entry)
        self._ensure_entry_runtime(clean_sid, entry)
        logger.info(f"User {user_id} connected to WebSocket session {clean_sid}")
        await self.broadcast_presence(clean_sid)

    def disconnect(self, session_id: int, websocket: WebSocket):
        clean_sid = self._normalize_session_id(session_id)
        removed: List[Dict[str, Any]] = []
        keys_to_check = [clean_sid]
        if isinstance(clean_sid, int):
            keys_to_check.append(str(clean_sid))
        elif isinstance(clean_sid, str) and clean_sid.isdigit():
            keys_to_check.append(int(clean_sid))
        for k in keys_to_check:
            conns = self.active_connections.get(k)
            if not conns:
                continue
            kept = []
            for c in conns:
                if c.get("ws") == websocket:
                    removed.append(c)
                else:
                    kept.append(c)
            if kept:
                self.active_connections[k] = kept
            else:
                self.active_connections.pop(k, None)
        for entry in removed:
            self._stop_entry_writer(entry)

    def reset(self) -> None:
        """Stop all active writer tasks and clear tracked connections for clean test teardown."""
        all_entries = [
            entry
            for conns in list(self.active_connections.values())
            for entry in conns
        ]
        self.active_connections.clear()
        for entry in all_entries:
            self._stop_entry_writer(entry)

    async def disconnect_user(
        self,
        session_id: int,
        user_id: int,
        *,
        event_type: str = "KICKED",
        reason: str = "Removed from session by host.",
        close_code: int = 4003,
    ) -> int:
        """Send a terminal frame to all sockets owned by `user_id` in `session_id` and close them."""
        clean_sid = self._normalize_session_id(session_id)
        target_uid = int(user_id)
        conns = self.active_connections.get(clean_sid)
        if conns is None and isinstance(clean_sid, int):
            conns = self.active_connections.get(str(clean_sid))
        if not conns:
            return 0

        kept: List[Dict[str, Any]] = []
        removed: List[Dict[str, Any]] = []
        for entry in conns:
            try:
                entry_uid = int(entry.get("user_id"))
            except (TypeError, ValueError):
                entry_uid = None
            if entry_uid == target_uid:
                removed.append(entry)
            else:
                kept.append(entry)

        if kept:
            self.active_connections[clean_sid] = kept
        else:
            self.active_connections.pop(clean_sid, None)
            if isinstance(clean_sid, int):
                self.active_connections.pop(str(clean_sid), None)

        payload = _to_json_safe(
            {
                "type": event_type,
                "session_id": clean_sid,
                "user_id": target_uid,
                "reason": reason,
            }
        )
        for entry in removed:
            writer_task = self._stop_entry_writer(entry)
            if writer_task is not None:
                try:
                    await asyncio.wait_for(asyncio.gather(writer_task, return_exceptions=True), timeout=0.5)
                except Exception:
                    pass
            ws = entry.get("ws")
            if ws is None:
                continue
            lock = entry.setdefault("lock", asyncio.Lock())
            async with lock:
                try:
                    await asyncio.wait_for(ws.send_json(payload), timeout=self.send_timeout)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(ws.close(code=int(close_code)), timeout=0.5)
                except Exception:
                    pass
        return len(removed)

    async def broadcast_presence(self, session_id: int):
        clean_sid = self._normalize_session_id(session_id)
        if not self._get_session_entries(clean_sid):
            return
        def _load_presence_bundle() -> tuple[list, dict[int, dict]]:
            with db.ReadUnitOfWork():
                sess_members = list(db.get_session_members(clean_sid) or [])
                sess_chars = {
                    int(c["user_id"]): dict(c)
                    for c in (db.get_session_characters(clean_sid) or [])
                    if isinstance(c, dict) and c.get("user_id") is not None
                }
                for uid in sess_members:
                    u_int = int(uid)
                    if u_int not in sess_chars:
                        ch = db.get_character(u_int)
                        if isinstance(ch, dict):
                            sess_chars[u_int] = dict(ch)
                return sess_members, sess_chars

        members, chars_by_uid = await adb(_load_presence_bundle)
        conns = list(self._get_session_entries(clean_sid))
        if not conns:
            return
        connected_uids = [c["user_id"] for c in conns]

        member_profiles = []
        for uid in members:
            c = chars_by_uid.get(int(uid))
            member_profiles.append({
                "user_id": uid,
                "name": c["name"] if c else f"User {uid}",
                "level": c["level"] if c else 1,
                "online": uid in connected_uids
            })

        payload = {
            "type": "PRESENCE_UPDATE",
            "session_id": clean_sid,
            "members": member_profiles
        }
        await self.broadcast(clean_sid, payload)

    async def broadcast(self, session_id: int, message: dict):
        clean_sid = self._normalize_session_id(session_id)
        conns = list(self._get_session_entries(clean_sid))
        if not conns:
            return
        safe_message = _to_json_safe(message)
        if isinstance(safe_message, dict) and isinstance(safe_message.get("session"), dict):
            sess_m = safe_message["session"]
            distinct_uids = {
                int(c.get("user_id") or 0)
                for c in conns
                if not c.get("closed") and int(c.get("user_id") or 0) > 0
            }
            is_mp_bcast = (
                int(sess_m.get("capacity") or 1) > 1
                or str(sess_m.get("mode") or "solo").strip().lower() != "solo"
                or len(distinct_uids) > 1
            )
            if is_mp_bcast:
                safe_message = {
                    **safe_message,
                    "session": strip_personal_calendar_from_session(sess_m),
                }
        stalled: List[Dict[str, Any]] = []
        for entry in conns:
            if entry.get("closed"):
                continue
            self._ensure_entry_runtime(clean_sid, entry)
            if not self._enqueue_frame(entry, safe_message):
                stalled.append(entry)

        for entry in stalled:
            ws = entry.get("ws")
            logger.warning(
                "WebSocket send queue overflow (maxsize=%d) for user %s in session %s; evicting stalled client.",
                self.queue_maxsize,
                entry.get("user_id"),
                clean_sid,
            )
            self._schedule_close_ws(ws, code=1008)
            self.disconnect(clean_sid, ws)

        await asyncio.sleep(0)

    async def send_personal(self, session_id: int, websocket: WebSocket, message: dict) -> None:
        """Send a serialized JSON message to a single socket via its bounded send queue."""
        clean_sid = self._normalize_session_id(session_id)
        conns = list(self._get_session_entries(clean_sid))
        target = next((c for c in conns if c.get("ws") is websocket), None)
        safe_message = _to_json_safe(message)
        if target is None:
            await asyncio.wait_for(websocket.send_json(safe_message), timeout=self.send_timeout)
            return
        self._ensure_entry_runtime(clean_sid, target)
        if not self._enqueue_frame(target, safe_message):
            self._schedule_close_ws(websocket, code=1008)
            self.disconnect(clean_sid, websocket)
        await asyncio.sleep(0)


manager = ConnectionManager()


_JSON_SAFE_TRANSIENT_KEYS = frozenset({"_ctx", "_target_turn", "_world_events_snapshot", "_dealt_social_seeds", "_prompt_epoch", "prompt_epoch"})


def _to_json_safe(val, _seen: set[int] | None = None):
    return _crash_to_json_safe(
        val,
        _seen,
        transient_keys=_JSON_SAFE_TRANSIENT_KEYS,
        sanitize_paths=False,
        stringify_unknown=False,
    )


def require_active_session(session: Optional[Dict[str, Any]]) -> None:
    """Raise HTTP 400 if the adventure session is missing or no longer active."""
    if not session or str(session.get("status") or "active").strip().lower() != "active":
        raise HTTPException(status_code=400, detail="This adventure session is no longer active.")


def strip_personal_calendar_from_session(session_obj: Any) -> Any:
    """Return a shallow-copied session dict with user-private calendar pin/claim fields stripped for co-op broadcasts."""
    if not isinstance(session_obj, dict):
        return session_obj
    cal_obj = session_obj.get("calendar")
    if not isinstance(cal_obj, dict):
        return session_obj
    return {
        **session_obj,
        "calendar": {
            **cal_obj,
            "today_pins": [],
            "upcoming_7d_pins": [],
            "player_birthday_claimed_this_year": False,
        },
    }


def serializable_action(action: dict) -> dict:
    """Returns a deep copy of the action dict safe for json.dumps (no raw dataclass objects at any depth)."""
    if not isinstance(action, dict):
        return {}
    safe = _to_json_safe(action)
    if (
        isinstance(safe, dict)
        and isinstance(safe.get("check"), dict)
        and isinstance(safe.get("check_breakdown"), dict)
        and "breakdown" not in safe["check"]
    ):
        safe["check"]["breakdown"] = dict(safe["check_breakdown"])
    return safe


_serializable_action = serializable_action


@dataclass
class IdempotencyHandle:
    """Handle passed to mutation executors so async 202 jobs can hand off completion."""

    store: IdempotencyStore
    key: IdempotencyKeyTuple
    handed_off: bool = False
    evicted: bool = False

    def record_accepted(self, status_code: int, body: Any) -> None:
        self.handed_off = True
        self.store.record_accepted(self.key, status_code, body)

    def complete(self, status_code: int, body: Any) -> None:
        self.store.complete(self.key, status_code, body)

    def evict(self) -> None:
        self.evicted = True
        self.store.evict(self.key)


def extract_idempotency_key(request: Request | None) -> Optional[str]:
    """Extract an optional trimmed `Idempotency-Key` header (validated by `IdempotencyStore`)."""
    if request is None:
        return None
    headers = getattr(request, "headers", None)
    if headers is None or not hasattr(headers, "get"):
        return None
    raw = headers.get("idempotency-key")
    if raw is None:
        return None
    val = str(raw).strip()
    return val or None


async def run_idempotent_mutation(
    request: Request | None,
    canonical_user_id: int,
    route_key: str,
    executor: Callable[[Optional[IdempotencyHandle]], Awaitable[Any]],
    *,
    method: str = "POST",
    payload: Any = None,
) -> Any:
    """Deduplicate mutations keyed by `(canonical_user_id, method, route_key, Idempotency-Key)`."""
    raw_key = extract_idempotency_key(request)
    if raw_key is None:
        return await executor(None)

    payload_hash: Optional[str] = None
    if payload is not None:
        try:
            payload_bytes = json.dumps(
                _to_json_safe(payload),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
            qs = str(getattr(getattr(request, "url", None), "query", "") or "") if request is not None else ""
            payload_hash = IdempotencyStore.hash_payload(payload_bytes, query_string=qs)
        except Exception:
            payload_hash = None
    elif request is not None:
        body_fn = getattr(request, "body", None)
        if callable(body_fn):
            try:
                raw_body = await body_fn()
                qs = str(getattr(getattr(request, "url", None), "query", "") or "")
                payload_hash = IdempotencyStore.hash_payload(raw_body, query_string=qs)
            except Exception:
                payload_hash = None

    try:
        state, entry = idempotency_store.begin(
            int(canonical_user_id),
            method,
            route_key,
            raw_key,
            payload_hash=payload_hash,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if state == "mismatch":
        raise HTTPException(
            status_code=422,
            detail="Idempotency-Key was already used with a different request payload.",
        )
    if state == "replay":
        return JSONResponse(
            status_code=int(entry.status_code or 200),
            content=entry.body,
            headers={"X-Idempotency-Replayed": "true"},
        )
    if state == "in_flight":
        if entry.accepted_response is not None:
            acc_status, acc_body = entry.accepted_response
            return JSONResponse(
                status_code=int(acc_status),
                content=acc_body,
                headers={"X-Idempotency-Replayed": "true"},
            )
        raise HTTPException(
            status_code=409,
            detail="A request with this Idempotency-Key is already in progress.",
        )

    handle = IdempotencyHandle(store=idempotency_store, key=entry.key)
    try:
        result = await executor(handle)
        if handle.handed_off or handle.evicted:
            return result
        if isinstance(result, JSONResponse):
            status_code = int(result.status_code)
            try:
                json_body = json.loads(result.body.decode("utf-8"))
            except Exception:
                json_body = {}
        else:
            status_code = 200
            json_body = _to_json_safe(result)
        if status_code >= 400:
            handle.evict()
        else:
            handle.complete(status_code, json_body)
        return result
    except HTTPException:
        handle.evict()
        raise
    except BaseException:
        handle.evict()
        raise


_VALID_ACTION_LENSES = frozenset({"quest", "social", "room", "travel", "general"})


def infer_choice_action_lens(choice: dict[str, Any]) -> str:
    """Deterministically classify a non-combat choice into a UI action lens."""
    if not isinstance(choice, dict):
        return "general"

    lbl = str(choice.get("label") or choice.get("text") or choice.get("action") or "").strip()
    lbl_low = lbl.lower()
    intent_low = str(choice.get("intent") or "").strip().lower()
    sub_intent_low = str(choice.get("sub_intent") or "").strip().lower()
    quest_icon = str(choice.get("quest_icon") or "").strip()
    skill_emoji = str(choice.get("skill_emoji") or "").strip()
    qid = str(choice.get("quest_id") or "").strip()

    is_board_browse = any(
        b in lbl_low
        for b in ("contract board", "notice board", "bounty board", "bulletin board", "quest board")
    )
    if (
        choice.get("is_quest_action")
        or choice.get("is_story_quest")
        or choice.get("is_climax_action")
        or choice.get("_python_verified_quest")
        or choice.get("_quest_dialogue_handoff")
        or choice.get("_active_quest_inquiry")
        or choice.get("clue_pair_ids")
        or choice.get("incursion_action")
        or choice.get("site_action")
        or quest_icon in ("⚡", "⭐", "🎯", "💌")
        or sub_intent_low == "deduce_clues"
        or intent_low in ("investigate_clue", "anomalous_incursion_action", "anomalous_site_action")
        or (bool(qid) and not is_board_browse)
    ):
        return "quest"

    if (
        choice.get("target_prop_slug")
        or choice.get("prop_action")
        or choice.get("_tactical_cover_choice")
        or choice.get("pickup_item_name")
        or choice.get("_access_barrier")
        or sub_intent_low in ("pickup_item", "step_out_cover", "hide", "search_prop", "move_to_prop", "redress")
        or intent_low in ("area_scout", "stealth_covert", "rest_sleep")
        or any(
            kw in lbl_low
            for kw in (
                "pick up ",
                "search ",
                "inspect ",
                "examine ",
                "take cover",
                "step out",
                "look around",
                "observe ",
                "redress",
                "put down what you are carrying",
                "sleep ",
                "camp ",
                "rest ",
                "lockpick",
                "pick the lock",
            )
        )
    ):
        return "room"

    if (
        intent_low in ("movement", "fast_travel")
        or bool(choice.get("target_node_id"))
        or bool(choice.get("target_location"))
        or bool(choice.get("target_realm_id"))
        or skill_emoji == "🚶"
        or any(
            kw in lbl_low
            for kw in (
                "travel ",
                "head to ",
                "head toward ",
                "head for ",
                "walk to ",
                "walk toward ",
                "go to ",
                "return to ",
                "step through",
                "enter the",
                "leave the",
                "depart ",
                "journey ",
                "udaj się",
                "idź do",
                "pergi ke",
                "menuju ke",
                "前往",
                "去往",
                "gehe zu",
                "gehe nach",
                "reise ",
            )
        )
    ):
        return "travel"

    if (
        choice.get("_companion_speak_choice")
        or choice.get("_npc_speak_choice")
        or choice.get("target_npc")
        or choice.get("ends_dialogue")
        or choice.get("dismisses_npc")
        or choice.get("_pinned_dialogue_exit")
        or choice.get("_privacy_nudge")
        or choice.get("is_privacy_nudge")
        or choice.get("_convince_stay")
        or choice.get("_intimate_scene_choice")
        or intent_low
        in (
            "dialogue_init",
            "dialogue_turn",
            "dialogue_exit",
            "dialogue",
            "social_interaction",
            "flirt",
            "gift_offer",
            "phone_contact_exchange",
            "party_recruit",
            "join_activity",
            "epistemic_containment",
        )
        or any(
            kw in lbl_low
            for kw in (
                "speak with",
                "talk to",
                "talk with",
                "ask ",
                "greet ",
                "chat ",
                "flirt",
                "compliment",
                "tease",
                "banter",
                "comfort ",
                "reassure ",
                "confront ",
                "negotiate",
                "excuse yourself",
                "say goodbye",
                "inquire about",
            )
        )
    ):
        return "social"

    return "general"


def enrich_choices_with_odds(
    choices: list,
    user_id: int,
    session: dict = None,
    *,
    char: dict | None = None,
    user_settings: dict | None = None,
    inv: list | None = None,
) -> list:
    """Enriches scene choices with calculated success_pct, chance, odds_breakdown, action_lens, and action icons."""
    from content.scenario_data import is_non_combat_scenario
    from game_engine import (
        get_choice_quest_icon as _get_choice_quest_icon,
        get_choice_skill_emoji as _get_choice_skill_emoji,
        get_choice_emoji as _get_choice_emoji,
    )
    from mechanics.attributes import evaluate_attribute_passives, evaluate_choice_odds
    from mechanics.combat.attributes import compute_effective_special_modifiers
    from mechanics.stealth import compute_choice_stealth_odds
    from services.turn.prepare import resolve_choice_check_edge

    if user_settings is None and user_id:
        user_settings = db.get_settings(user_id)
    if char is None and user_id:
        sess_id = session.get("id") if isinstance(session, dict) else None
        char = db.get_character(user_id, session_id=sess_id, settings=user_settings)
    if user_settings is None:
        user_settings = db.get_settings(char["user_id"]) if char else {}
    check_mode = (user_settings or {}).get("debug_check_mode", "off")
    if inv is None and char and choices and isinstance(session, dict):
        inv = db.get_inventory(user_id, char=char) or []

    eff_luck_val = 1
    equipped_inv: List[Mapping[str, Any]] = []
    parsed_statuses: List[Any] = []
    spec_mods: Dict[str, Any] = {}
    eff_stats_map: Dict[str, int] = {}
    check_edges: Dict[str, int] = {}
    sf_pen_cap: Optional[int] = None
    nc_mods: Dict[str, Any] = {}

    scen = (
        (session.get("scenario") if isinstance(session, Mapping) else None)
        or (char.get("scenario") if isinstance(char, Mapping) else None)
        or "fantasy"
    )
    is_nc = is_non_combat_scenario(scen)

    if isinstance(char, dict):
        equipped_inv = [
            it
            for it in (inv or [])
            if isinstance(it, Mapping)
            and (
                bool(it.get("equipped") or it.get("is_equipped"))
                if ("equipped" in it or "is_equipped" in it)
                else True
            )
        ]
        sc_bonuses = char.get("spirit_court_stat_bonuses") or (
            session.get("spirit_court_stat_bonuses") if isinstance(session, Mapping) else None
        )
        dom_bonuses = (
            session.get("domain_stat_bonuses") or session.get("_domain_stat_bonuses")
            if isinstance(session, Mapping)
            else None
        )
        seasonal_ctx = (
            session.get("seasonal_mechanics_context")
            if isinstance(session, Mapping) and isinstance(session.get("seasonal_mechanics_context"), Mapping)
            else {}
        )
        p_comf = seasonal_ctx.get("player_comfort") if isinstance(seasonal_ctx.get("player_comfort"), Mapping) else {}
        wx_mods = (
            (session.get("weather_check_modifiers") if isinstance(session, Mapping) else None)
            or p_comf.get("check_modifiers")
        )
        fest_cha = int(
            (session.get("festival_cha_bonus") if isinstance(session, Mapping) else None)
            or p_comf.get("festival_cha_bonus")
            or 0
        )

        spec_mods = compute_effective_special_modifiers(
            char,
            equipped_inv,
            weather_check_modifiers=wx_mods,
            festival_cha_bonus=fest_cha,
            spirit_court_bonuses=sc_bonuses,
            domain_bonuses=dom_bonuses,
        )
        base_stats_map = dict(spec_mods.get("base") or {})
        eff_stats_map = dict(spec_mods.get("effective") or {})
        eff_luck_val = max(1, int(eff_stats_map.get("LUK", 1) or 1))
        attr_passives = evaluate_attribute_passives(
            eff_stats_map,
            base_stats_map,
            actor_role="player",
            is_non_combat=is_nc,
        )
        check_edges = dict(attr_passives.get("check_edges") or {})
        nc_mods = attr_passives.get("non_combat_mods") or {}
        raw_sf_cap = int(nc_mods.get("study_fatigue_penalty_cap", -10))
        sf_pen_cap = raw_sf_cap if raw_sf_cap > -10 else None

        raw_se = char.get("status_effects")
        if isinstance(raw_se, str):
            parsed_statuses = _parse_status_effects_list(raw_se)
            if not parsed_statuses and raw_se.strip() and not raw_se.strip().startswith("["):
                parsed_statuses = [raw_se.strip()]
        elif isinstance(raw_se, (list, tuple, set)):
            parsed_statuses = list(raw_se)
        elif raw_se:
            parsed_statuses = [raw_se]

    enriched = []
    for c in (choices or []):
        if not isinstance(c, dict):
            continue
        choice_copy = dict(c)
        stat = str(c.get("stat", "STR") or "STR").strip().upper()
        stat_key = "LUK" if stat == "LUCK" else stat
        req = c.get("requirement", 5)
        try:
            req_int = int(req) if req is not None else 5
        except (TypeError, ValueError):
            req_int = 5

        if char:
            stat_val = char.get(db.STAT_COLUMN.get(stat_key, "str_"), 1)
            raw_hit = c.get("hit_chance")
            hit_override: int | None = None
            if raw_hit is not None:
                try:
                    hit_override = max(0, min(100, int(round(float(raw_hit)))))
                except (TypeError, ValueError):
                    hit_override = None

            is_free_choice = stat_key in ("NONE", "FREE", "ITEM") or (req_int <= 0 and hit_override is None)
            if is_free_choice:
                pct = hit_override if hit_override is not None else 100
                choice_copy.pop("odds_breakdown", None)
            else:
                is_hit_chance = hit_override is not None
                stealth_pct = None
                if not is_hit_chance:
                    stealth_pct = (
                        compute_choice_stealth_odds(
                            session,
                            char,
                            choice_copy,
                            equipped_items=inv,
                            user_id=user_id,
                        )
                        if isinstance(session, dict) and check_mode in ("off", "", None)
                        else None
                    )
                is_stealth_odds = (stealth_pct is not None) and not is_hit_chance
                eff_key = "AGI" if is_stealth_odds else stat_key
                edge_extra = (
                    0
                    if (is_hit_chance or is_stealth_odds)
                    else resolve_choice_check_edge(
                        choice_copy,
                        eff_key,
                        check_edges,
                        extra_category=str(
                            choice_copy.get("action_category")
                            or choice_copy.get("social_category")
                            or ""
                        ),
                    )
                )
                if is_hit_chance or is_stealth_odds or check_mode in (
                    "always_success",
                    "always_crit_success",
                    "always_fail",
                    "always_crit_fail",
                ):
                    bonus_pct = 0
                else:
                    bonus_pct = skill_check.get_status_check_bonus_pct(
                        parsed_statuses,
                        eff_key,
                        equipped_items=equipped_inv,
                        end_study_fatigue_cap=sf_pen_cap,
                    )

                odds = evaluate_choice_odds(
                    char,
                    choice_copy,
                    effective_stats=eff_stats_map,
                    bonus_entries=(spec_mods.get("breakdown") or {}).get(eff_key, ()),
                    status_bonus_pct=bonus_pct,
                    edge_extra=edge_extra,
                    stealth_pct=stealth_pct,
                    check_mode=check_mode,
                    luck_override=eff_luck_val,
                    zero_crit_fail_at_50=bool(nc_mods.get("zero_crit_fail_at_50_pct_odds")),
                )
                pct = int(odds["chance"])
                stat_val = int(odds["effective_stat"])
                choice_copy["odds_breakdown"] = {
                    "stat": odds["stat"],
                    "stat_value": stat_val,
                    "base_stat": int(odds["base_stat"]),
                    "effective_stat": stat_val,
                    "requirement": int(odds["requirement"]),
                    "chance": pct,
                    "bonuses": list(odds["bonuses"]),
                    "crit_success_pct": float(odds["crit_success_pct"]),
                    "crit_fail_pct": float(odds["crit_fail_pct"]),
                    "is_stealth": bool(odds["is_stealth"]),
                    "stealth_pct": odds["stealth_pct"],
                    "is_hit_chance": bool(odds["is_hit_chance"]),
                    "edge_hint": odds["edge_hint"],
                }
            choice_copy["success_pct"] = pct
            choice_copy["chance"] = pct
            choice_copy["stat_val"] = stat_val

        choice_copy["quest_icon"] = _get_choice_quest_icon(choice_copy)
        choice_copy["skill_emoji"] = _get_choice_skill_emoji(choice_copy)
        choice_copy["emoji"] = _get_choice_emoji(choice_copy)
        existing_lens = str(choice_copy.get("action_lens") or "").strip().lower()
        choice_copy["action_lens"] = (
            existing_lens
            if existing_lens in _VALID_ACTION_LENSES
            else infer_choice_action_lens(choice_copy)
        )
        enriched.append(choice_copy)
    return enriched


def _parse_status_effects_list(raw_val: Any) -> List[Any]:
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return raw_val
    if isinstance(raw_val, str):
        try:
            parsed = json.loads(raw_val)
            return parsed if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            return []
    return list(raw_val) if isinstance(raw_val, (tuple, set)) else []


def _batch_load_party_characters(
    missing_uids: List[int],
    *,
    session_id: Optional[int] = None,
) -> Dict[int, Dict[str, Any]]:
    return db.batch_load_party_characters(missing_uids, session_id=session_id)


def _format_party_member_entry(
    uid: Any,
    char_data: Dict[str, Any],
    *,
    used_slots: Optional[int] = None,
    capacity: Optional[int] = None,
) -> Dict[str, Any]:
    raw_eff_val = _parse_status_effects_list(char_data.get("status_effects"))
    eff_cap = int(capacity) if capacity is not None else int(cd.inventory_capacity(int(char_data.get("str_", 5) or 5)))
    eff_used = int(used_slots) if used_slots is not None else 0
    from mechanics.world.calendar import extract_character_birthday

    bday_meta = extract_character_birthday(char_data)
    return {
        "user_id": uid,
        "character_id": char_data.get("id"),
        "name": char_data.get("name"),
        "char_class": char_data.get("char_class"),
        "level": char_data.get("level", 1),
        "hp": char_data.get("hp", 0),
        "max_hp": char_data.get("max_hp", 0),
        "mp": char_data.get("mp", 0),
        "max_mp": char_data.get("max_mp", 0),
        "gold": char_data.get("gold", 0),
        "used_slots": eff_used,
        "capacity": eff_cap,
        "stats": {
            "str": char_data.get("str_", 1),
            "per": char_data.get("per_", 1),
            "end": char_data.get("end_", 1),
            "cha": char_data.get("cha", 1),
            "int": char_data.get("int_", 1),
            "agi": char_data.get("agi", 1),
            "luk": char_data.get("luk", 1),
        },
        "status_effects": cd.sanitize_status_effects(raw_eff_val),
        "gender": char_data.get("gender"),
        "scenario": char_data.get("scenario"),
        "birthday": bday_meta,
    }


def enrich_session_party_members(
    session_dict: Dict[str, Any],
    *,
    preloaded_chars: Optional[Dict[int, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Fetches real-time vitals, capacity, and status effects for all human characters in the party."""
    session_id = session_dict.get("id")
    if not session_id:
        return []
    uids = db.get_session_members(session_id) or (
        [session_dict["host_user_id"]] if session_dict.get("host_user_id") else []
    )
    chars_by_uid: Dict[int, Dict[str, Any]] = {
        int(k): v for k, v in (preloaded_chars or {}).items() if k is not None and isinstance(v, dict)
    }
    missing_uids = [int(u) for u in uids if u is not None and int(u) not in chars_by_uid]
    if len(missing_uids) > 1:
        chars_by_uid.update(_batch_load_party_characters(missing_uids, session_id=session_id))

    resolved_chars: List[Tuple[Any, Dict[str, Any]]] = []
    for uid in uids:
        u_int = int(uid)
        c = chars_by_uid[u_int] if u_int in chars_by_uid else db.get_character(uid, session_id=session_id)
        if c:
            resolved_chars.append((uid, c))

    inv_by_cid: Dict[int, List[Dict[str, Any]]] = {}
    if resolved_chars:
        try:
            inv_by_cid = db.get_inventories_for_characters([c for _, c in resolved_chars]) or {}
        except Exception:
            inv_by_cid = {}

    prop_bonus = db.get_session_property_slot_bonus(int(session_id))
    members: List[Dict[str, Any]] = []
    for uid, c in resolved_chars:
        cid = c.get("id")
        c_inv = inv_by_cid.get(int(cid), []) if cid is not None else []
        try:
            u_slots = db.compute_inventory_used_slots(c_inv)
            cap = db.get_character_inventory_capacity(uid, char=c, session_id=int(session_id))
        except Exception:
            u_slots = len(c_inv)
            cap = cd.inventory_capacity(int(c.get("str_", 1) or 1), bonus_slots=prop_bonus)
        members.append(_format_party_member_entry(uid, c, used_slots=u_slots, capacity=cap))
    return members


# -----------------------------------------------------------------------------
# Pydantic Request Models
# -----------------------------------------------------------------------------
class GuestAuthRequest(BaseModel):
    guest_name: Optional[str] = "Adventurer"
    display_name: Optional[str] = None


class RegisterAuthRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None
    invite_code: Optional[str] = None


class LoginAuthRequest(BaseModel):
    username: str
    password: str


class UpgradeGuestRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None
    invite_code: Optional[str] = None
    user_id: Optional[int] = None


class ProfileUpdateRequest(BaseModel):
    display_name: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class DeleteAccountRequest(BaseModel):
    password: Optional[str] = None


class CharacterCreateRequest(BaseModel):
    model_config = {"populate_by_name": True}

    user_id: int
    name: str = Field(..., max_length=HERO_NAME_MAX)
    char_class: Optional[str] = Field("Warrior", max_length=DISPLAY_TITLE_MAX_LEN)
    class_name: Optional[str] = Field(None, max_length=DISPLAY_TITLE_MAX_LEN)
    class_description: Optional[str] = Field("", max_length=CLASS_DESC_MAX)
    gender: Optional[str] = Field("Male", max_length=CUSTOM_GENDER_MAX)
    race: Optional[str] = Field("Human", max_length=CUSTOM_RACE_MAX)
    race_description: Optional[str] = Field("", max_length=RACE_DESC_MAX)
    scenario: Optional[str] = "fantasy"
    tags: Optional[list[str] | str] = None
    starting_weapon: Optional[str] = Field(None, max_length=DISPLAY_TITLE_MAX_LEN)
    starting_weapon_description: Optional[str] = Field("", max_length=WEAPON_DESC_MAX)
    starter_loadout: Optional[dict] = None
    str_val: int = Field(1, ge=1, le=10, alias="str")
    per: int = Field(1, ge=1, le=10)
    end: int = Field(1, ge=1, le=10)
    cha: int = Field(1, ge=1, le=10)
    int_val: int = Field(1, ge=1, le=10, alias="int")
    agi: int = Field(1, ge=1, le=10)
    luk: int = Field(1, ge=1, le=10)
    appearance: Optional[dict] = None
    age_group: Optional[str] = None
    stature: Optional[str] = None
    physique: Optional[str] = None
    breast_size: Optional[str] = None
    penis_size: Optional[str] = None
    asset_texture: Optional[str] = None
    rear_size: Optional[str] = None
    rear_texture: Optional[str] = None
    starting_faction: Optional[str] = None
    origin_mode: Optional[str] = None
    student_grade: Optional[str] = None
    birthday_season: Optional[str] = None
    birthday_day: Optional[int] = None
    birthday_origin_season_length: Optional[int] = None
    attribute: Optional[str] = None
    combat_archetype: Optional[str] = None
    ability_medium: Optional[str] = None

    @field_validator(
        "name",
        "char_class",
        "class_name",
        "class_description",
        "gender",
        "race",
        "race_description",
        "starting_weapon",
        "starting_weapon_description",
        mode="before",
    )
    @classmethod
    def normalize_bounded_text(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


class CharacterAppearanceUpdateRequest(BaseModel):
    user_id: int
    character_id: Optional[int] = None
    appearance: Optional[dict] = None
    age_group: Optional[str] = None
    stature: Optional[str] = None
    physique: Optional[str] = None
    breast_size: Optional[str] = None
    penis_size: Optional[str] = None
    asset_texture: Optional[str] = None
    rear_size: Optional[str] = None
    rear_texture: Optional[str] = None
    birthday_season: Optional[str] = None
    birthday_day: Optional[int] = None
    birthday_origin_season_length: Optional[int] = None
    clear_birthday: Optional[bool] = None



class PreviewGearRequest(BaseModel):
    char_class: Optional[str] = Field("Warrior", max_length=DISPLAY_TITLE_MAX_LEN)
    class_description: Optional[str] = Field("", max_length=CLASS_DESC_MAX)
    scenario: Optional[str] = "fantasy"
    tags: Optional[list[str] | str] = None
    gender: Optional[str] = Field("Male", max_length=CUSTOM_GENDER_MAX)
    race: Optional[str] = Field("Human", max_length=CUSTOM_RACE_MAX)
    starting_weapon: Optional[str] = Field("", max_length=DISPLAY_TITLE_MAX_LEN)
    weapon_description: Optional[str] = Field(None, max_length=WEAPON_DESC_MAX)
    weapon_archetype_override: Optional[str] = Field(None, max_length=40)
    use_ai_custom_gear: Optional[bool] = False
    force_dynamic: Optional[bool] = True
    starting_faction: Optional[str] = None
    origin_mode: Optional[str] = None
    student_grade: Optional[str] = None
    age_group: Optional[str] = Field(None, max_length=40)

    @field_validator(
        "char_class",
        "class_description",
        "gender",
        "race",
        "starting_weapon",
        "weapon_description",
        "weapon_archetype_override",
        "age_group",
        mode="before",
    )
    @classmethod
    def normalize_bounded_text(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


class RegenerateGearRequest(BaseModel):
    user_id: int
    starting_faction: Optional[str] = None
    origin_mode: Optional[str] = None
    student_grade: Optional[str] = None


class CharacterSwitchRequest(BaseModel):
    user_id: int
    character_id: int


class SpendStatPointRequest(BaseModel):
    user_id: int
    stat: str
    confirm_apex: bool = False
    session_id: Optional[int] = None
    character_id: Optional[int] = None


class RespecAttributesRequest(BaseModel):
    user_id: int
    session_id: Optional[int] = None
    character_id: Optional[int] = None


class EquipRequest(BaseModel):
    user_id: int
    item_id: int
    slot: str
    session_id: Optional[int] = None


class UnequipRequest(BaseModel):
    user_id: int
    slot: str
    session_id: Optional[int] = None


class SwapHandsRequest(BaseModel):
    user_id: int
    session_id: Optional[int] = None


class ItemDropRequest(BaseModel):
    user_id: int
    item_id: int
    session_id: Optional[int] = None


class ItemUseRequest(BaseModel):
    user_id: int
    item_id: int
    target_type: Optional[str] = "self"
    target_name: Optional[str] = "self"
    target_user_id: Optional[int] = None
    session_id: Optional[int] = None


class JoinAdventureRequest(BaseModel):
    user_id: int
    join_code: Optional[str] = None
    invite_code: Optional[str] = None


class RegenerateInviteRequest(BaseModel):
    user_id: Optional[int] = None


class KickMemberRequest(BaseModel):
    user_id: Optional[int] = None
    target_user_id: int


class LeaveSessionRequest(BaseModel):
    user_id: Optional[int] = None


class StartAdventureRequest(BaseModel):
    model_config = {"populate_by_name": True}

    user_id: int
    mode: str = "solo"
    scenario: str = "fantasy"
    capacity: int = 1
    party_user_ids: Optional[List[int]] = []
    tags: Optional[List[str]] = []
    char_class: Optional[str] = Field(None, max_length=DISPLAY_TITLE_MAX_LEN)
    class_description: Optional[str] = Field(None, max_length=CLASS_DESC_MAX)
    weapon_name: Optional[str] = Field(None, max_length=DISPLAY_TITLE_MAX_LEN)
    weapon_description: Optional[str] = Field(None, max_length=WEAPON_DESC_MAX)
    weapon_archetype_override: Optional[str] = Field(None, max_length=40)
    starting_hook_id: Optional[str] = Field(None, max_length=80)
    starter_loadout: Optional[Dict[str, Any]] = None
    starting_items: Optional[List[Dict[str, Any]]] = None
    str_val: Optional[int] = Field(None, ge=1, le=10, alias="str")
    per: Optional[int] = Field(None, ge=1, le=10)
    end: Optional[int] = Field(None, ge=1, le=10)
    cha: Optional[int] = Field(None, ge=1, le=10)
    int_val: Optional[int] = Field(None, ge=1, le=10, alias="int")
    agi: Optional[int] = Field(None, ge=1, le=10)
    luk: Optional[int] = Field(None, ge=1, le=10)
    stature: Optional[str] = None
    physique: Optional[str] = None
    breast_size: Optional[str] = None
    penis_size: Optional[str] = None
    asset_texture: Optional[str] = None
    rear_size: Optional[str] = None
    rear_texture: Optional[str] = None
    starting_faction: Optional[str] = None
    origin_mode: Optional[str] = None
    student_grade: Optional[str] = None
    attribute: Optional[str] = None
    combat_archetype: Optional[str] = None
    ability_medium: Optional[str] = None
    appearance: Optional[Dict[str, Any]] = None
    birthday_season: Optional[str] = None
    birthday_day: Optional[int] = None
    birthday_origin_season_length: Optional[int] = None
    slot: Optional[int] = 1
    character_id: Optional[int] = None
    async_start: Optional[bool] = False
    is_public: Optional[bool] = None
    skip_prologue: bool = False

    @field_validator(
        "char_class",
        "class_description",
        "weapon_name",
        "weapon_description",
        "weapon_archetype_override",
        "starting_hook_id",
        mode="before",
    )
    @classmethod
    def normalize_bounded_text(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)

    @field_validator("slot", mode="before")
    @classmethod
    def reject_bool_slot(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).")
        return v

    @field_validator("scenario", mode="before")
    @classmethod
    def coerce_req_scenario(cls, v: Any) -> str:
        if not v or str(v).strip().lower() in ("", "none", "null", "undefined"):
            return "fantasy"
        return str(v).strip()


class ResumeSessionRequest(BaseModel):
    user_id: int
    session_id: int
    character_id: Optional[int] = None


class ActionRequest(BaseModel):
    session_id: int
    user_id: int
    choice_index: Optional[int] = None
    custom_action_text: Optional[str] = Field(None, max_length=PLAYER_ACTION_MAX)

    @field_validator("custom_action_text", mode="before")
    @classmethod
    def normalize_custom_action_text(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)
    action: Optional[Dict[str, Any]] = None
    direct_choice: Optional[Dict[str, Any]] = None
    combat_target: Optional[str] = None
    intent: Optional[str] = None
    target_npc: Optional[str] = None
    target_prop_slug: Optional[str] = None
    prop_action: Optional[str] = None
    sub_intent: Optional[str] = None
    skip_minutes: Optional[int] = Field(None, ge=0, le=1440)
    sleep_mode: Optional[str] = None
    is_stealth: Optional[bool] = False
    stance: Optional[str] = None
    item_id: Optional[int] = None
    target_type: Optional[str] = None
    target_name: Optional[str] = None
    target_user_id: Optional[int] = None
    use_mode: Optional[str] = None
    spell_id: Optional[str] = None
    cast_mode: Optional[str] = None
    ally_target: Optional[str] = None
    imbue_element: Optional[str] = None
    async_ws: Optional[bool] = False
    autosave_periodic: Optional[bool] = True


class ToggleStealthRequest(BaseModel):
    session_id: int
    user_id: int
    active: Optional[bool] = None


class ToggleNonLethalRequest(BaseModel):
    session_id: int
    user_id: int
    active: Optional[bool] = None


class EndAdventureRequest(BaseModel):
    session_id: int
    user_id: Optional[int] = None


class RetryAdventureRequest(BaseModel):
    session_id: int
    user_id: Optional[int] = None
    async_ws: Optional[bool] = False
    autosave_periodic: Optional[bool] = True


class CancelTurnRequest(BaseModel):
    session_id: int
    user_id: Optional[int] = None


class RerollImageRequest(BaseModel):
    session_id: int
    user_id: Optional[int] = None


class MerchantBuyRequest(BaseModel):
    session_id: int
    user_id: int
    item_name: str
    vendor_key: Optional[str] = None
    item_uid: Optional[str] = None
    quantity: int = Field(1, ge=1, le=20)
    is_phone_shop: Optional[bool] = False
    merchant_type: Optional[str] = None
    store_mode: Optional[str] = None


class MerchantSellRequest(BaseModel):
    session_id: int
    user_id: int
    item_id: int
    vendor_key: Optional[str] = None
    is_phone_shop: Optional[bool] = False
    merchant_type: Optional[str] = None


class MerchantSellBulkRequest(BaseModel):
    session_id: int
    user_id: int
    item_ids: list[int] = Field(..., min_length=1, max_length=50)
    vendor_key: Optional[str] = None
    merchant_type: Optional[str] = None


class MerchantBuybackRequest(BaseModel):
    session_id: int
    user_id: int
    buyback_id: str
    vendor_key: Optional[str] = None
    merchant_type: Optional[str] = None


class MerchantHaggleRequest(BaseModel):
    session_id: int
    user_id: int
    vendor_key: Optional[str] = None
    is_phone_shop: Optional[bool] = False
    merchant_type: Optional[str] = None


class MerchantRumorRequest(BaseModel):
    session_id: int
    user_id: int
    rumor_index: int
    merchant_type: Optional[str] = None


class WorkshopUpgradeRequest(BaseModel):
    session_id: int
    user_id: int
    item_id: int
    action: str  # "upgrade_quality" | "upgrade_enchantment" | "reattune" | "reforge_affix" | "switch_passive" | "cleanse_curse" | "install_mod" | "remove_mod" | "rename"
    vendor_key: Optional[str] = None
    merchant_type: Optional[str] = None
    theme: Optional[str] = None
    element: Optional[str] = None
    mod_id: Optional[str] = None
    custom_name: Optional[str] = Field(None, max_length=200)
    affix_choice_key: Optional[str] = None
    replace_affix_key: Optional[str] = None
    passive_id: Optional[str] = None

    @field_validator("custom_name", mode="before")
    @classmethod
    def normalize_custom_name(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


class WorkshopSpellcraftRequest(BaseModel):
    session_id: int
    user_id: int
    action: str  # "inscribe_rune" | "reforge_rune" | "commission_grimoire"
    choice_key: str
    vendor_key: Optional[str] = None
    merchant_type: Optional[str] = None
    spell_id: Optional[str] = None
    slot_index: Optional[int] = None
    tier: Optional[int] = None
    art: str = "any"
    element: str = "any"


class PinSpellsRequest(BaseModel):
    pinned_spells: list[str] = Field(default_factory=list, max_length=200)
    session_id: Optional[int] = None
    character_id: Optional[int] = None

    @field_validator("pinned_spells", mode="before")
    @classmethod
    def validate_pinned_spells(cls, v: Any) -> Any:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("pinned_spells must be a list of spell IDs.")
        if len(v) > 200:
            raise ValueError("pinned_spells cannot exceed 200 entries.")
        cleaned: list[str] = []
        for item in v:
            if not isinstance(item, str):
                raise ValueError("Each pinned spell ID must be a string.")
            s = item.strip()
            if not s:
                continue
            if len(s) > 128:
                raise ValueError("Spell ID exceeds maximum length of 128 characters.")
            cleaned.append(s)
        return cleaned


class QuickBeltPinRequest(BaseModel):
    user_id: int
    keys: list[str] = Field(default_factory=list, max_length=200)
    session_id: Optional[int] = None
    character_id: Optional[int] = None

    @field_validator("keys", mode="before")
    @classmethod
    def validate_keys(cls, v: Any) -> Any:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("keys must be a list of Quick-Belt pin keys.")
        if len(v) > 200:
            raise ValueError("keys cannot exceed 200 entries.")
        cleaned: list[str] = []
        for item in v:
            if not isinstance(item, str):
                raise ValueError("Each Quick-Belt pin key must be a string.")
            s = item.strip()
            if not s:
                continue
            if len(s) > 128:
                raise ValueError("Quick-Belt pin key exceeds maximum length of 128 characters.")
            cleaned.append(s)
        return cleaned


class AwakeningReattuneRequest(BaseModel):
    attribute: str
    session_id: Optional[int] = None
    character_id: Optional[int] = None


class PhoneMessageRequest(BaseModel):
    user_id: int
    message: Optional[str] = Field("", max_length=PLAYER_DM_MAX)
    intent: Optional[str] = None

    @field_validator("message", mode="before")
    @classmethod
    def normalize_message(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


class CompanionPartyRequest(BaseModel):
    session_id: int
    user_id: int
    npc_name: str
    action: str = "recruit"


class SaveSlotRequest(BaseModel):
    user_id: int
    slot_name: str
    overwrite: bool = True


class LoadSlotRequest(BaseModel):
    user_id: int
    slot_name: str


class SettingsUpdateRequest(BaseModel):
    user_id: int
    language: Optional[str] = None
    ui_language: Optional[str] = None
    narration_language: Optional[str] = None
    verbosity: Optional[str] = None
    narrative_style: Optional[str] = None
    narrative_pacing: Optional[str] = None
    dialogue_mode: Optional[str] = None
    image_gen_enabled: Optional[int] = None
    stream_narrative: Optional[int] = None
    show_percentages: Optional[int] = None
    show_enemy_hp: Optional[int] = None
    show_enemy_intent: Optional[int] = None
    show_social_meter: Optional[int] = None
    image_model: Optional[str] = None
    season_length: Optional[int] = None
    seasonal_mechanics_intensity: Optional[str] = None
    sdxl_intimate_explicitness: Optional[str] = None
    sdxl_intimate_framing: Optional[str] = None

    @field_validator("season_length", mode="before")
    @classmethod
    def _validate_season_length(cls, value: Any) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, (bool, float)):
            raise ValueError("season_length must be 14, 21, or 28")
        if isinstance(value, str):
            raw = value.strip()
            if not raw.isdigit():
                raise ValueError("season_length must be 14, 21, or 28")
            value = int(raw)
        if not isinstance(value, int) or value not in (14, 21, 28):
            raise ValueError("season_length must be 14, 21, or 28")
        return int(value)

    @field_validator("seasonal_mechanics_intensity", mode="before")
    @classmethod
    def _validate_seasonal_mechanics_intensity(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("seasonal_mechanics_intensity must be 'cozy', 'balanced', or 'harsh'")
        clean = value.strip().lower()
        if clean not in ("cozy", "balanced", "harsh"):
            raise ValueError("seasonal_mechanics_intensity must be 'cozy', 'balanced', or 'harsh'")
        return clean

    @field_validator("sdxl_intimate_explicitness", mode="before")
    @classmethod
    def _validate_sdxl_intimate_explicitness(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("sdxl_intimate_explicitness must be 'explicit' or 'suggestive'")
        clean = value.strip().lower()
        if clean not in ("explicit", "suggestive"):
            raise ValueError("sdxl_intimate_explicitness must be 'explicit' or 'suggestive'")
        return clean

    @field_validator("sdxl_intimate_framing", mode="before")
    @classmethod
    def _validate_sdxl_intimate_framing(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("sdxl_intimate_framing must be 'pov' or 'duo'")
        clean = value.strip().lower()
        if clean not in ("pov", "duo"):
            raise ValueError("sdxl_intimate_framing must be 'pov' or 'duo'")
        return clean


class DebugUpdateRequest(BaseModel):
    debug_stat_mode: Optional[str] = None
    debug_check_mode: Optional[str] = None
    debug_reveal_all_info: Optional[int] = None
    action: Optional[str] = None
    session_id: Optional[int] = None
    target_year: Optional[int] = Field(None, ge=1, le=9999)
    target_season: Optional[str] = None
    target_day_of_season: Optional[int] = Field(None, ge=1, le=28)
    weather_override: Optional[str] = None
    festival_id: Optional[str] = None

    @field_validator("target_year", "target_day_of_season", mode="before")
    @classmethod
    def _reject_bool_calendar_fields(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (bool, float)):
            raise ValueError("Calendar debug targets must be valid integers")
        return value


class FactionHQActionRequest(BaseModel):
    user_id: int
    faction_id: str
    action: str  # "join" | "leave" | "rest" | "quartermaster" | "promote" | "calibrate"
    attribute: Optional[str] = None
    combat_archetype: Optional[str] = None
    ability_medium: Optional[str] = None
    origin_mode: Optional[str] = None
    student_grade: Optional[str] = None


class PhoneFeedActionRequest(BaseModel):
    user_id: int
    force_refresh: Optional[bool] = True


class PeerPulseDiscoverRequest(BaseModel):
    user_id: int
    query_name: Optional[str] = Field(None, max_length=DISPLAY_TITLE_MAX_LEN)

    @field_validator("query_name", mode="before")
    @classmethod
    def normalize_query_name(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


class PeerPulseFriendRequest(BaseModel):
    user_id: int
    profile: Dict[str, Any]


class BountyGenerateRequest(BaseModel):
    user_id: Optional[int] = None
    force_refresh: bool = False
    faction_id: Optional[str] = None
    board_scope: Optional[str] = None


class BountyActionRequest(BaseModel):
    user_id: Optional[int] = None
    quest_id: str
    action: str = "accept"  # "accept" | "abandon"
    haggle_advance: bool = False


class ClueDeductionRequest(BaseModel):
    user_id: Optional[int] = None
    clue_a_id: int
    clue_b_id: Optional[int] = None


class SuspectAccusationRequest(BaseModel):
    user_id: Optional[int] = None
    quest_id: str
    suspect_name: str
    mode: str = "private"  # "private" | "formal"


class QuestTurnInRequest(BaseModel):
    user_id: int
    quest_id: str
    disposition: str = "deliver"  # "deliver" | "side_switch" | "blackmail_client" | "keep" | "destroy" | "fence"


class EpilogueChoiceRequest(BaseModel):
    user_id: Optional[int] = None
    choice_id: str = "endless"  # "archive" | "endless"


class PhoneMediaGenerateRequest(BaseModel):
    user_id: int
    force_regenerate: bool = False


class CalendarPinCreateRequest(BaseModel):
    user_id: Optional[int] = None
    year: int
    season: str
    day_of_season: int
    text: str = Field(..., max_length=CALENDAR_PIN_TEXT_MAX)
    recurring: bool = False

    @field_validator("text", mode="before")
    @classmethod
    def normalize_pin_text(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


class CalendarPinUpdateRequest(BaseModel):
    user_id: Optional[int] = None
    year: Optional[int] = None
    season: Optional[str] = None
    day_of_season: Optional[int] = None
    text: Optional[str] = Field(None, max_length=CALENDAR_PIN_TEXT_MAX)
    recurring: Optional[bool] = None

    @field_validator("text", mode="before")
    @classmethod
    def normalize_pin_text(cls, v: Any) -> Any:
        return _normalize_text_for_bounds(v)


_VALID_CAMPAIGN_PHASES: frozenset[str] = frozenset({"prologue", "chapter_aftermath", "chapter_active"})


def _read_session_bridge_attr(session: Mapping[str, Any] | None, key: str, default: Any = None) -> Any:
    if not isinstance(session, Mapping):
        return default
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = session.get("extra")
    if isinstance(extra, Mapping) and key in extra and extra.get(key) is not None:
        return extra.get(key)
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, Mapping) and key in parsed and parsed.get(key) is not None:
                return parsed.get(key)
        except (TypeError, ValueError):
            return default
    return default


def resolve_session_ui_language(
    session: Mapping[str, Any] | None,
    user_settings: Mapping[str, Any] | None = None,
    ui_lang: str | None = None,
) -> str:
    """Resolve effective 2-letter UI language from explicit override, user settings, or session."""
    sess = session if isinstance(session, Mapping) else {}
    settings = user_settings if isinstance(user_settings, Mapping) else {}
    raw = (
        ui_lang
        or settings.get("ui_language")
        or settings.get("language")
        or sess.get("ui_language")
        or sess.get("narration_language")
        or sess.get("language")
        or "en"
    )
    return str(raw or "en").strip().lower()[:2] or "en"


def project_campaign_bridge_fields(
    session: Mapping[str, Any] | None,
    *,
    scen_key: str = "",
    lang: str = "en",
    custom_tags: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build canonical Prologue, chapter bridge, bounty-lock, and veiled-goal projection fields."""
    sess = session if isinstance(session, Mapping) else {}
    raw_phase = str(_read_session_bridge_attr(sess, "campaign_phase", "chapter_active") or "").strip().lower()
    campaign_phase = raw_phase if raw_phase in _VALID_CAMPAIGN_PHASES else "chapter_active"

    raw_bridge = _read_session_bridge_attr(sess, "chapter_bridge", None)
    chapter_bridge: Optional[Dict[str, Any]] = dict(raw_bridge) if isinstance(raw_bridge, Mapping) else None

    eff_sess_probe: Dict[str, Any] = {
        **dict(sess),
        "campaign_phase": campaign_phase,
        "chapter_bridge": chapter_bridge,
    }
    bounty_locked_reason: Optional[str] = (
        "prologue" if game_engine.is_bounty_board_locked_for_prologue(eff_sess_probe) else None
    )

    raw_veiled = _read_session_bridge_attr(sess, "campaign_end_goals_veiled", None)
    campaign_end_goals_veiled = bool(raw_veiled) or (bounty_locked_reason == "prologue")

    eff_scen = str(scen_key or _read_session_bridge_attr(sess, "scenario", "fantasy") or "fantasy")
    eff_tags = custom_tags
    if eff_tags is None:
        raw_tags = _read_session_bridge_attr(sess, "custom_tags", None)
        if isinstance(raw_tags, (list, tuple)):
            eff_tags = [str(t).strip() for t in raw_tags if str(t or "").strip()]
        elif isinstance(raw_tags, str) and raw_tags.strip():
            eff_tags = [p.strip() for p in raw_tags.split(",") if p.strip()]
    prologue_horizon_text = (
        game_engine.get_prologue_horizon_text(eff_scen, lang=lang, custom_tags=eff_tags)
        if campaign_end_goals_veiled
        else ""
    )

    return {
        "campaign_phase": campaign_phase,
        "chapter_bridge": chapter_bridge,
        "bounty_board_locked_reason": bounty_locked_reason,
        "campaign_end_goals_veiled": campaign_end_goals_veiled,
        "prologue_horizon_text": prologue_horizon_text,
    }



