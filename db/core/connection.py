from __future__ import annotations

import asyncio
from contextlib import contextmanager, nullcontext
import contextvars
import copy
import itertools
import json
import logging
import os
import pickle
import queue
import re
import sqlite3
import sys
import threading
from typing import Any, Callable, Optional

from config import DB_PATH as _INITIAL_DB_PATH
from . import locks as _locks

_log = logging.getLogger(__name__)
_LAST_SYNCED_DB_PATH: str = str(_INITIAL_DB_PATH)

_SINGLE_TABLE_WRITE_RE = re.compile(
    r"^\s*(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE\s+(?:OR\s+\w+\s+)?)[`\"\[\s]*([a-zA-Z_][a-zA-Z0-9_]*)",
    re.IGNORECASE,
)
_SINGLE_TABLE_DELETE_RE = re.compile(
    r"^\s*DELETE\s+FROM\s+[`\"\[\s]*([a-zA-Z_][a-zA-Z0-9_]*)",
    re.IGNORECASE,
)
_CTE_WRITE_KW_RE = re.compile(r"\b(?:INSERT|UPDATE|DELETE|REPLACE)\b", re.IGNORECASE)
# Tables with ON DELETE CASCADE children or DELETE triggers (trg_cleanup_implicated_contact)
# still fall back to global invalidation on DELETE.
_SAFE_SINGLE_TABLE_DELETE: frozenset[str] = frozenset({
    "actor_physical_turn_snapshots",
    "social_turn_snapshots",
    "session_contract_turn_snapshots",
    "session_shop_turn_snapshots",
    "phone_notification_acks",
    "quest_waypoints",
    "actor_physical_states",
    "actor_garments",
    "contact_dossier_discoveries",
    "social_topic_states",
    "inventory",
})
_NON_WRITE_PREFIXES: tuple[str, ...] = (
    "SELECT",
    "PRAGMA",
    "EXPLAIN",
    "SAVEPOINT",
    "RELEASE",
    "BEGIN",
    "COMMIT",
)
_DDL_OR_TX_PREFIXES: frozenset[str] = frozenset({
    "CREATE",
    "ALTER",
    "DROP",
    "VACUUM",
    "ATTACH",
    "DETACH",
    "REINDEX",
})
_ROLLBACK_TO_RE = re.compile(r"^ROLLBACK\s+(?:TRANSACTION\s+)?TO\b", re.IGNORECASE)

# Maps every uow_cache key prefix to its exact table dependencies so unrelated writes
# (e.g. contact_dossier_discoveries / actor_physical_states / lorebook) do not evict
# read-only catalogs (world_nodes, quests, factions, households, social_ties, etc.).
_CACHE_KEY_TABLES: dict[str, tuple[str, ...]] = {
    "world_nodes": ("world_nodes",),
    "world_nodes_by_id": ("world_nodes",),
    "resolve_node_id": ("world_nodes",),
    "session_locations": ("world_nodes",),
    "locations_seeded": ("world_nodes",),
    "excluded_static_res_names": ("world_nodes",),
    "world_edges": ("world_edges",),
    "world_events": ("world_events",),
    "raw_world_events": ("world_events",),
    "world_events_snapshot": ("world_events", "sessions"),
    "factions": ("factions", "world_nodes"),
    "player_properties": ("player_properties",),
    "raw_quests": ("quests",),
    "quest_by_id": ("quests",),
    "active_quest_sub_objectives": ("quests",),
    "raw_quest_waypoints": ("quest_waypoints",),
    "all_session_waypoints_by_qid": ("quest_waypoints",),
    "quest_waypoints": ("quest_waypoints",),
    "active_waypoint": ("quest_waypoints",),
    "quest_wp_target_loc": ("quest_waypoints",),
    "quest_dossier": ("quest_dossiers",),
    "campaign_spine": ("campaign_spines",),
    "session_clues": ("session_clues",),
    "session_quests": (
        "quests", "quest_waypoints", "quest_dossiers", "contacts", "world_nodes",
        "social_ties", "social_persons", "households", "commitments", "world_roster", "intimate_events",
    ),
    "active_story_quest": (
        "quests", "quest_waypoints", "quest_dossiers", "contacts", "world_nodes",
        "social_ties", "social_persons", "households", "commitments", "world_roster", "intimate_events",
    ),
    "all_active_waypoints": (
        "quests", "quest_waypoints", "quest_dossiers", "contacts", "world_nodes",
        "social_ties", "social_persons", "households", "commitments", "world_roster", "intimate_events",
    ),
    "story_active_waypoints_sched": ("quests", "quest_waypoints"),
    "waypoint_sched_ctx": (
        "contacts", "world_nodes", "social_ties", "social_persons", "households",
        "commitments", "world_roster", "intimate_events",
    ),
    "rg_ties": ("social_ties", "social_persons"),
    "session_active_social_ties": ("social_ties", "social_persons"),
    "player_active_social_ties": ("social_ties",),
    "household_by_id": ("households",),
    "household_by_key": ("households",),
    "household_members": ("households", "contacts"),
    "session_households_by_id": ("households",),
    "raw_session_intimate_events": ("intimate_events",),
    "session_intimate_events_bundle": ("intimate_events",),
    "contacts_intimate_events_by_char": ("intimate_events",),
    "contacts": (
        "contacts", "households", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory", "social_ties", "social_persons",
    ),
    "contact": (
        "contacts", "households", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory", "social_ties", "social_persons",
    ),
    "contact_slim": (
        "contacts", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory",
    ),
    "contacts_by_key": (
        "contacts", "households", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory", "social_ties", "social_persons",
    ),
    "contacts_complete_list": (
        "contacts", "households", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory", "social_ties", "social_persons",
    ),
    "contacts_slim": (
        "contacts", "households", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory", "social_ties", "social_persons",
    ),
    "scene_npcs_ensured": (
        "contacts", "households", "intimate_events", "world_roster",
        "lorebook", "school_roster", "school_directory", "social_ties", "social_persons",
    ),
    "contact_enrichment_bundle": ("world_roster", "lorebook", "school_roster", "school_directory", "households", "contacts"),
    "raw_world_roster": ("world_roster",),
    "session_roster_keys": ("world_roster",),
    "session_contact_keys": ("contacts",),
    "world_roster": ("world_roster",),
    "world_roster_by_key": ("world_roster",),
    "world_roster_npc": ("world_roster",),
    "school_roster": ("school_roster", "school_directory"),
    "school_directory_unhydrated": ("school_directory",),
    "raw_session_contacts": ("contacts",),
    "raw_lorebook": ("lorebook",),
    "lorebook": ("lorebook",),
    "lorebook_entity": ("lorebook",),
    "raw_commitments_ledger": ("commitments", "phone_rendezvous"),
    "ce_all_active_commitments": ("commitments", "phone_rendezvous"),
    "mem_all_active_commitments": ("commitments", "phone_rendezvous"),
    "phone_rendezvous_all": ("commitments", "phone_rendezvous"),
    "npc_social_composure": ("npc_social_composure", "npc_drive_states", "social_topic_states"),
    "npc_drive_state": ("npc_social_composure", "npc_drive_states", "social_topic_states"),
    "social_topic_states_all": ("npc_social_composure", "npc_drive_states", "social_topic_states"),
    "raw_actor_physical_states": ("actor_physical_states",),
    "all_actor_phys_states": ("actor_physical_states",),
    "actor_phys_states_by_key": ("actor_physical_states",),
    "raw_actor_garments": ("actor_garments",),
    "phys_state": ("actor_physical_states", "actor_garments", "sessions"),
    "session_meta": ("sessions",),
    "session_extra_dict": ("sessions",),
    "session_time": ("sessions",),
    "session_chapter": ("sessions",),
    "session_party_npcs": ("sessions",),
    "session_temp_companions": ("sessions",),
    "session_cooldowns": ("sessions",),
    "session_merchant_json": ("sessions",),
    "session_physical_state_json": ("sessions",),
    "session_schema_epoch": ("sessions",),
    "session_world_seed": ("sessions",),
    "session_world_pity_state": ("sessions",),
    "session_contact_enrich_meta": ("sessions",),
    "session_turn_snapshot_meta": ("sessions",),
    "campaign_goals": ("sessions",),
    "session_last_digested_turn": ("sessions",),
    "session_owner": ("sessions",),
    "character": ("characters", "users", "sessions"),
    "character_raw": ("characters", "users", "sessions"),
    "character_by_id": ("characters", "users", "sessions"),
    "character_by_id_raw": ("characters", "users", "sessions"),
    "session_characters": ("characters", "users", "sessions"),
    "session_characters_raw": ("characters", "users", "sessions"),
    "canonical_user_id": ("characters", "users", "sessions"),
    "inventory": ("inventory",),
    "equipment": ("inventory",),
    "user_settings": ("user_settings",),
    "session_digests": ("session_digests", "chronicles"),
    "session_digests_recent30": ("session_digests", "chronicles"),
    "chapter_digest": ("session_digests", "chronicles"),
    "session_chronicles": ("session_digests", "chronicles"),
    "raw_entity_contracts": ("session_entity_contracts",),
    "player_active_pacts": ("session_entity_contracts",),
    "session_pacts_batch": ("session_entity_contracts",),
    "raw_contract_grudges": ("session_contract_grudges",),
    "session_active_grudges": ("session_contract_grudges",),
    "session_anomaly_records": ("session_anomaly_records",),
    "epistemic_matrix_all": ("epistemic_claims", "epistemic_knowledge"),
    "academic_state": ("academic_states", "academic_students"),
    "academic_student": ("academic_states", "academic_students"),
    "academic_students": ("academic_states", "academic_students"),
    "academic_ranks": ("academic_states", "academic_students"),
    "is_school_break_day": ("sessions", "world_events"),
    "cal_sched_ovr": ("sessions", "world_events"),
    "pt_cal_flags": ("sessions", "world_events"),
    "folklore_roster_mem": ("world_roster", "contacts"),
    "pronoun_gender_map": ("contacts", "characters", "world_roster", "school_roster", "school_directory", "lorebook"),
    "rg_player_display_name": ("characters", "sessions", "social_persons"),
    "session_quest_dossiers": ("quest_dossiers",),
    "world_node_ancestors": ("world_nodes",),
    "campus_zone_names": ("world_nodes",),
    "extreme_weather_shelter": ("sessions", "world_events", "world_nodes"),
    "session_full": ("sessions", "actor_physical_states", "actor_garments", "world_nodes", "session_anomaly_records"),
    "households_parent_rows": ("households",),
    "rg_household_raw": ("households",),
    "rg_ex_partners": ("social_ties", "social_persons", "characters", "sessions"),
    "rg_person_by_key": ("social_persons",),
    "session_player_char_names": ("characters", "sessions"),
    "session_scenario": ("sessions",),
    "__social_v50_schema_ok": (),
}


class _TrackedCursor(sqlite3.Cursor):
    """Cursor subclass that records single-table writes on its owning `_TrackedConnection`."""

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        conn = self.connection
        if isinstance(conn, _TrackedConnection):
            before = conn.total_changes
            try:
                return super().execute(sql, parameters)
            finally:
                conn._note_sql(sql, rows_changed=(conn.total_changes != before))
        return super().execute(sql, parameters)

    def executemany(self, sql: str, seq_of_parameters: Any, /) -> sqlite3.Cursor:
        conn = self.connection
        if isinstance(conn, _TrackedConnection):
            before = conn.total_changes
            try:
                return super().executemany(sql, seq_of_parameters)
            finally:
                conn._note_sql(sql, rows_changed=(conn.total_changes != before))
        return super().executemany(sql, seq_of_parameters)

    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        conn = self.connection
        if isinstance(conn, _TrackedConnection):
            conn._global_dirty_epoch += 1
        return super().executescript(sql_script)


class _TrackedConnection(sqlite3.Connection):
    """SQLite connection tracking per-table write epochs for targeted UoW read cache invalidation."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._table_write_epochs: dict[str, int] = {}
        self._global_dirty_epoch: int = 0

    def _note_sql(self, sql: Any, *, rows_changed: bool = True) -> None:
        if not sql or not isinstance(sql, str):
            return
        stripped = sql.lstrip()
        if not stripped:
            return
        head = stripped.split(None, 1)[0].upper()
        if head in _NON_WRITE_PREFIXES:
            return
        if head == "ROLLBACK":
            if _ROLLBACK_TO_RE.match(stripped):
                return
            self._global_dirty_epoch += 1
            return
        if head in _DDL_OR_TX_PREFIXES:
            self._global_dirty_epoch += 1
            return
        if not rows_changed:
            return
        if head == "WITH" and not _CTE_WRITE_KW_RE.search(stripped):
            return
        m = _SINGLE_TABLE_WRITE_RE.match(stripped)
        if m:
            tbl = m.group(1).lower()
            self._table_write_epochs[tbl] = self._table_write_epochs.get(tbl, 0) + 1
            return
        md = _SINGLE_TABLE_DELETE_RE.match(stripped)
        if md:
            tbl_d = md.group(1).lower()
            if tbl_d in _SAFE_SINGLE_TABLE_DELETE:
                self._table_write_epochs[tbl_d] = self._table_write_epochs.get(tbl_d, 0) + 1
                return
        self._global_dirty_epoch += 1

    def cursor(self, factory: Any = _TrackedCursor) -> sqlite3.Cursor:
        return super().cursor(factory)

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        before = self.total_changes
        try:
            return super().execute(sql, parameters)
        finally:
            self._note_sql(sql, rows_changed=(self.total_changes != before))

    def executemany(self, sql: str, seq_of_parameters: Any, /) -> sqlite3.Cursor:
        before = self.total_changes
        try:
            return super().executemany(sql, seq_of_parameters)
        finally:
            self._note_sql(sql, rows_changed=(self.total_changes != before))

    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        self._global_dirty_epoch += 1
        return super().executescript(sql_script)

    def rollback(self) -> None:
        self._global_dirty_epoch += 1
        super().rollback()


def _normalize_db_path(db_path: str) -> str:
    """Normalize filesystem SQLite paths consistently without altering raw `:memory:` or `file:` URIs."""
    raw = str(db_path or "")
    if not raw or raw == ":memory:" or raw.startswith("file:"):
        return raw
    return os.path.normcase(os.path.abspath(raw))


def _resolve_db_path() -> str:
    """Resolve active SQLite DB path honoring monkeypatches on either `db.core.DB_PATH` or `db.DB_PATH`."""
    core_mod = sys.modules.get("db.core")
    db_mod = sys.modules.get("db")
    core_path = getattr(core_mod, "DB_PATH", None) if core_mod is not None else None
    db_path = getattr(db_mod, "DB_PATH", None) if db_mod is not None else None
    if core_path and str(core_path) != _LAST_SYNCED_DB_PATH:
        return str(core_path)
    if db_path and str(db_path) != _LAST_SYNCED_DB_PATH:
        return str(db_path)
    return str(core_path or db_path or _LAST_SYNCED_DB_PATH)


_POOL: dict[str, queue.Queue] = {}

_POOL_LOCK = threading.Lock()

MAX_CONNECTIONS = 15

_MAINTENANCE_LOCK = threading.Lock()

_TURNS_SINCE_MAINTENANCE = 0


def _advance_maintenance_counter(interval: int, *, force: bool = False) -> bool:
    global _TURNS_SINCE_MAINTENANCE
    with _MAINTENANCE_LOCK:
        _TURNS_SINCE_MAINTENANCE += 1
        if not force and _TURNS_SINCE_MAINTENANCE < interval:
            return False
        _TURNS_SINCE_MAINTENANCE = 0
        return True

_VERIFIED_TABLE_GROUPS: set[tuple[str, str]] = set()

_VERIFIED_TABLE_GROUPS_LOCK = threading.Lock()

_uow_conn_var = contextvars.ContextVar("_uow_conn_var", default=None)

_uow_scope_var: contextvars.ContextVar[Optional[tuple[list[bool], int]]] = contextvars.ContextVar(
    "_uow_scope_var", default=None
)

_uow_db_path_var = contextvars.ContextVar("_uow_db_path_var", default=None)

_uow_is_readonly_var: contextvars.ContextVar[bool] = contextvars.ContextVar("_uow_is_readonly_var", default=False)

_uow_strict_readonly_var: contextvars.ContextVar[bool] = contextvars.ContextVar("_uow_strict_readonly_var", default=False)

_uow_explicit_var: contextvars.ContextVar[bool] = contextvars.ContextVar("_uow_explicit_var", default=False)

_uow_rollback_savepoint_depth_var: contextvars.ContextVar[int] = contextvars.ContextVar(
    "_uow_rollback_savepoint_depth_var", default=0
)

_uow_added_table_groups_var: contextvars.ContextVar[Optional[set[tuple[str, str]]]] = contextvars.ContextVar(
    "_uow_added_table_groups_var", default=None
)

_UOW_STAMP_KEY = object()

_uow_read_cache_var: contextvars.ContextVar[Optional[dict[Any, Any]]] = contextvars.ContextVar(
    "_uow_read_cache_var", default=None
)

_uow_cache_epoch_var: contextvars.ContextVar[int] = contextvars.ContextVar("_uow_cache_epoch_var", default=0)

_GLOBAL_WRITE_EPOCH: int = 0

_GLOBAL_WRITE_EPOCH_LOCK = threading.Lock()

_IMMUTABLE_SCALAR_TYPES = frozenset((str, int, float, bool, type(None), bytes, frozenset))

_uow_savepoint_seq = itertools.count(1)

_MAIN_EVENT_LOOP: Optional[asyncio.AbstractEventLoop] = None


def _bump_global_write_epoch() -> None:
    """Bumps global write epoch so committed writes across connections invalidate active UoW caches."""
    global _GLOBAL_WRITE_EPOCH
    with _GLOBAL_WRITE_EPOCH_LOCK:
        _GLOBAL_WRITE_EPOCH += 1


def _is_uow_scope_live() -> bool:
    """Return True only when `_uow_conn_var` belongs to an active, unclosed scope on the current thread."""
    if _uow_conn_var.get() is None:
        return False
    scope = _uow_scope_var.get()
    if scope is None:
        return True
    active_flag, owner_tid = scope
    return bool(active_flag[0]) and owner_tid == threading.get_ident()


def _get_active_uow_conn(norm_path: str) -> Optional[sqlite3.Connection]:
    """Return the context-bound connection only if its owning scope is live on this thread and matches `norm_path`."""
    if not _is_uow_scope_live():
        return None
    existing_conn = _uow_conn_var.get()
    if existing_conn is not None and _uow_db_path_var.get() == norm_path:
        return existing_conn
    return None


def invalidate_uow_cache() -> None:
    """Clears the active UoW read cache and bumps the local UoW cache epoch."""
    if not _is_uow_scope_live():
        return
    _uow_cache_epoch_var.set(_uow_cache_epoch_var.get() + 1)
    cache = _uow_read_cache_var.get()
    if cache is not None:
        cache.clear()


def _uow_cache_active(
    conn: Optional[sqlite3.Connection] = None,
) -> tuple[Optional[dict[Any, Any]], Optional[sqlite3.Connection]]:
    """Returns `(cache_dict, active_conn)` only inside an active explicit UoW on the bound connection."""
    if not _is_uow_scope_live():
        return None, None
    if not _uow_explicit_var.get():
        return None, None
    cache = _uow_read_cache_var.get()
    if cache is None:
        return None, None
    active_conn = _uow_conn_var.get()
    if active_conn is None:
        return None, None
    if conn is not None:
        if conn is not active_conn:
            return None, None
    elif _uow_db_path_var.get() != _normalize_db_path(_resolve_db_path()):
        return None, None
    return cache, active_conn


def _entry_stamp(active_conn: sqlite3.Connection, key: Any) -> tuple[Any, ...]:
    uow_ep = _uow_cache_epoch_var.get()
    glob_ep = _GLOBAL_WRITE_EPOCH
    if (
        isinstance(active_conn, _TrackedConnection)
        and isinstance(key, tuple)
        and key
        and key[0] in _CACHE_KEY_TABLES
    ):
        tbls = _CACHE_KEY_TABLES[key[0]]
        tw = active_conn._table_write_epochs
        return (
            active_conn._global_dirty_epoch,
            uow_ep,
            glob_ep,
            tuple(tw.get(t, 0) for t in tbls),
        )
    return ("all", active_conn.total_changes, uow_ep, glob_ep)


def _uow_cache_ctx(
    conn: Optional[sqlite3.Connection] = None,
) -> tuple[Optional[dict[Any, Any]], Optional[tuple[int, int, int]]]:
    """Legacy wrapper returning `(cache_dict, stamp)` for callers inspecting active UoW cache state."""
    cache, active_conn = _uow_cache_active(conn=conn)
    if cache is None or active_conn is None:
        return None, None
    stamp = (active_conn.total_changes, _uow_cache_epoch_var.get(), _GLOBAL_WRITE_EPOCH)
    return cache, stamp


def uow_cache_get(key: Any, *, conn: Optional[sqlite3.Connection] = None) -> tuple[bool, Any]:
    """Reads a table-stamp-validated cached value within the active explicit UoW."""
    cache, active_conn = _uow_cache_active(conn=conn)
    if cache is None or active_conn is None:
        return False, None
    entry = cache.get(key)
    if entry is None:
        return False, None
    if isinstance(entry, tuple) and len(entry) == 2 and entry[0] == _entry_stamp(active_conn, key):
        return True, entry[1]
    cache.pop(key, None)
    return False, None


def uow_cache_set(
    key: Any,
    value: Any,
    *,
    conn: Optional[sqlite3.Connection] = None,
    copy_value: bool = False,
) -> None:
    """Stores a value in the active explicit UoW read cache stamped by its read-table write epochs."""
    cache, active_conn = _uow_cache_active(conn=conn)
    if cache is None or active_conn is None:
        return
    cache[key] = (_entry_stamp(active_conn, key), uow_fast_copy(value) if copy_value else value)


def _uow_fast_copy_impl(
    val: Any,
    _imm: frozenset[type] = _IMMUTABLE_SCALAR_TYPES,
    _type: Any = type,
    _deepcopy: Any = copy.deepcopy,
) -> Any:
    t = _type(val)
    if t in _imm:
        return val
    if t is dict:
        return {
            k: (v if _type(v) in _imm else _uow_fast_copy_impl(v))
            for k, v in val.items()
        }
    if t is list:
        return [
            (v if _type(v) in _imm else _uow_fast_copy_impl(v))
            for v in val
        ]
    if t is tuple:
        return tuple(
            (v if _type(v) in _imm else _uow_fast_copy_impl(v))
            for v in val
        )
    if t is set:
        return {
            (v if _type(v) in _imm else _uow_fast_copy_impl(v))
            for v in val
        }
    return _deepcopy(val)


_PICKLE_DUMPS = pickle.dumps
_PICKLE_LOADS = pickle.loads
_PICKLE_PROTO = 5
_SP_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_]")


def uow_fast_copy(val: Any) -> Any:
    """Fast recursive defensive copy for JSON-like dicts/lists/tuples/sets."""
    if type(val) in _IMMUTABLE_SCALAR_TYPES:
        return val
    try:
        return _PICKLE_LOADS(_PICKLE_DUMPS(val, _PICKLE_PROTO))
    except Exception:
        return _uow_fast_copy_impl(val)


def is_in_uow() -> bool:
    """Return True when executing inside an active explicit `UnitOfWork` or `ReadUnitOfWork` context."""
    return _is_uow_scope_live() and bool(_uow_explicit_var.get())


def is_in_readonly_uow() -> bool:
    """Return True when executing inside an active `ReadUnitOfWork` context."""
    return _is_uow_scope_live() and bool(_uow_is_readonly_var.get())


def is_in_rollback_savepoint() -> bool:
    """Return True when executing inside an active `savepoint(..., rollback_always=True)` dry-run."""
    return _is_uow_scope_live() and _uow_rollback_savepoint_depth_var.get() > 0

def _publish_verified_table_groups(groups: Optional[set[tuple[str, str]]]) -> None:
    """Publishes transaction-verified lazy-DDL table groups only after commit or clean read verification."""
    if not groups:
        return
    with _VERIFIED_TABLE_GROUPS_LOCK:
        _VERIFIED_TABLE_GROUPS.update(groups)

def _discard_verified_table_groups(groups: Optional[set[tuple[str, str]]]) -> None:
    """Removes uncommitted lazy-DDL cache entries when a transaction rolls back."""
    if not groups:
        return
    with _VERIFIED_TABLE_GROUPS_LOCK:
        _VERIFIED_TABLE_GROUPS.difference_update(groups)

def _read_schema_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("PRAGMA schema_version").fetchone()
        return int(row[0]) if row else 0
    except sqlite3.Error:
        return 0

@contextmanager
def savepoint(conn: sqlite3.Connection, name: str = "sp_nested", *, rollback_always: bool = False):
    """Wraps a SQLite sub-operation in a named SAVEPOINT and rolls back pending lazy-DDL cache keys on revert."""
    clean_name = _SP_SAFE_NAME_RE.sub("_", str(name or "sp_nested")).strip("_") or "sp_nested"
    if clean_name[0].isdigit():
        clean_name = f"sp_{clean_name}"
    is_live_uow = conn is _uow_conn_var.get() and _is_uow_scope_live()
    pending = _uow_added_table_groups_var.get() if is_live_uow else None
    pending_before = set(pending) if pending is not None else None
    sp_before_changes = conn.total_changes
    sp_before_schema = _read_schema_version(conn) if rollback_always else None
    sp_cache_ref = (
        _uow_read_cache_var.get()
        if (rollback_always and is_live_uow and _uow_explicit_var.get())
        else None
    )
    sp_can_selective = bool(
        rollback_always
        and is_live_uow
        and sp_cache_ref is not None
        and isinstance(conn, _TrackedConnection)
    )
    sp_before_global_dirty = conn._global_dirty_epoch if sp_can_selective else 0
    sp_before_table_epochs = dict(conn._table_write_epochs) if sp_can_selective else {}
    sp_before_cache_epoch = _uow_cache_epoch_var.get() if sp_can_selective else 0
    sp_before_global_write = _GLOBAL_WRITE_EPOCH if sp_can_selective else 0
    sp_before_valid_cache: dict[Any, Any] = {}
    if sp_can_selective and sp_cache_ref:
        for _ck, _ce in sp_cache_ref.items():
            if isinstance(_ce, tuple) and len(_ce) == 2 and _ce[0] == _entry_stamp(conn, _ck):
                sp_before_valid_cache[_ck] = _ce[1]
    conn.execute(f"SAVEPOINT {clean_name}")
    rb_depth_token = None
    try:
        if rollback_always:
            rb_depth_token = _uow_rollback_savepoint_depth_var.set(_uow_rollback_savepoint_depth_var.get() + 1)
        yield conn
        if rollback_always:
            conn.execute(f"ROLLBACK TO SAVEPOINT {clean_name}")
            conn.execute(f"RELEASE SAVEPOINT {clean_name}")
            pending_changed = pending is not None and pending_before is not None and pending != pending_before
            if pending is not None and pending_before is not None:
                pending.intersection_update(pending_before)
            schema_changed = sp_before_schema is not None and _read_schema_version(conn) != sp_before_schema
            if (conn is _uow_conn_var.get() and _is_uow_scope_live()) and (
                conn.total_changes != sp_before_changes
                or pending_changed
                or schema_changed
            ):
                cur_cache = _uow_read_cache_var.get()
                if (
                    sp_can_selective
                    and cur_cache is sp_cache_ref
                    and not pending_changed
                    and not schema_changed
                    and conn._global_dirty_epoch == sp_before_global_dirty
                    and _uow_cache_epoch_var.get() == sp_before_cache_epoch
                    and _GLOBAL_WRITE_EPOCH == sp_before_global_write
                ):
                    dirty_tbls = [
                        tbl
                        for tbl, ep in conn._table_write_epochs.items()
                        if ep != sp_before_table_epochs.get(tbl, 0)
                    ]
                    for tbl in dirty_tbls:
                        conn._table_write_epochs[tbl] = conn._table_write_epochs.get(tbl, 0) + 1
                    stale_keys = [
                        k
                        for k, entry in list(cur_cache.items())
                        if not (
                            isinstance(entry, tuple)
                            and len(entry) == 2
                            and isinstance(k, tuple)
                            and k
                            and k[0] in _CACHE_KEY_TABLES
                            and entry[0] == _entry_stamp(conn, k)
                        )
                    ]
                    for k in stale_keys:
                        cur_cache.pop(k, None)
                    for k, val in sp_before_valid_cache.items():
                        cur_cache[k] = (_entry_stamp(conn, k), val)
                else:
                    invalidate_uow_cache()
        else:
            conn.execute(f"RELEASE SAVEPOINT {clean_name}")
    except BaseException:
        try:
            conn.execute(f"ROLLBACK TO SAVEPOINT {clean_name}")
        except sqlite3.Error:
            pass
        try:
            conn.execute(f"RELEASE SAVEPOINT {clean_name}")
        except sqlite3.Error:
            pass
        if pending is not None and pending_before is not None:
            pending.intersection_update(pending_before)
        if conn is _uow_conn_var.get() and _is_uow_scope_live():
            invalidate_uow_cache()
        raise
    finally:
        if rb_depth_token is not None:
            _uow_rollback_savepoint_depth_var.reset(rb_depth_token)

def is_table_group_verified(conn: sqlite3.Connection, group_name: str) -> bool:
    """Return True if `group_name` is already verified for the active UoW `db_path`."""
    uow_conn = _uow_conn_var.get() if _is_uow_scope_live() else None
    if uow_conn is not None and conn is uow_conn:
        active_db_path = _uow_db_path_var.get()
        if active_db_path:
            key = (_normalize_db_path(active_db_path), str(group_name))
            with _VERIFIED_TABLE_GROUPS_LOCK:
                if key in _VERIFIED_TABLE_GROUPS:
                    return True
            pending = _uow_added_table_groups_var.get()
            if pending is not None and key in pending:
                return True
    return False

def ensure_table_group_once(
    conn: sqlite3.Connection,
    group_name: str,
    check_and_create_fn: Callable[[sqlite3.Connection], None],
) -> None:
    """Runs lazy DDL guard at most once per active db_path (publishing to shared cache only after commit)."""
    uow_conn = _uow_conn_var.get() if _is_uow_scope_live() else None
    if uow_conn is not None and conn is uow_conn:
        active_db_path = _uow_db_path_var.get()
        if active_db_path:
            key = (_normalize_db_path(active_db_path), str(group_name))
            with _VERIFIED_TABLE_GROUPS_LOCK:
                if key in _VERIFIED_TABLE_GROUPS:
                    return
            pending = _uow_added_table_groups_var.get()
            if pending is not None and key in pending:
                return
            sv_before = _read_schema_version(conn)
            check_and_create_fn(conn)
            if _read_schema_version(conn) != sv_before:
                invalidate_uow_cache()
            if pending is not None:
                pending.add(key)
            elif not conn.in_transaction:
                with _VERIFIED_TABLE_GROUPS_LOCK:
                    _VERIFIED_TABLE_GROUPS.add(key)
            return
    check_and_create_fn(conn)

def _acquire_pooled_conn(db_path: str) -> tuple[queue.Queue, sqlite3.Connection]:
    norm_path = _normalize_db_path(db_path)
    with _POOL_LOCK:
        if norm_path not in _POOL:
            _POOL[norm_path] = queue.Queue(maxsize=MAX_CONNECTIONS)
        pool = _POOL[norm_path]
    try:
        conn = pool.get_nowait()
    except queue.Empty:
        conn = _create_new_connection(db_path)
    return pool, conn

def _release_pooled_conn(pool: queue.Queue, conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        try:
            conn.rollback()
        except sqlite3.Error:
            try:
                conn.close()
            except sqlite3.Error:
                pass
            return
    try:
        pool.put_nowait(conn)
    except queue.Full:
        conn.close()

def _is_test_mode() -> bool:
    """Return True when HIKAYAT_TEST_MODE enables fast ephemeral SQLite test behavior."""
    return os.environ.get("HIKAYAT_TEST_MODE", "").strip().lower() in ("1", "true", "yes")


def close_all_connections(*, optimize: bool = True):
    """Drains all connection pools. Vital for test teardown on Windows."""
    global _TURNS_SINCE_MAINTENANCE
    drained: list[list[sqlite3.Connection]] = []
    with _POOL_LOCK:
        for _path, q in _POOL.items():
            conns: list[sqlite3.Connection] = []
            while not q.empty():
                try:
                    conns.append(q.get_nowait())
                except queue.Empty:
                    break
            if conns:
                drained.append(conns)
        _POOL.clear()
    with _MAINTENANCE_LOCK:
        _TURNS_SINCE_MAINTENANCE = 0
    with _VERIFIED_TABLE_GROUPS_LOCK:
        _VERIFIED_TABLE_GROUPS.clear()
    _bump_global_write_epoch()
    invalidate_uow_cache()
    if _uow_read_cache_var.get() is not None:
        _uow_read_cache_var.set(None)

    for conns in drained:
        optimized_path = False
        for conn in conns:
            if optimize and not optimized_path:
                try:
                    if not conn.in_transaction:
                        optimized_path = True
                        conn.execute("PRAGMA optimize")
                except sqlite3.Error:
                    pass
            try:
                conn.close()
            except sqlite3.Error:
                pass

def _create_new_connection(db_path: str):
    parent_dir = os.path.dirname(db_path)
    if parent_dir and db_path != ":memory:" and not db_path.startswith("file:"):
        os.makedirs(parent_dir, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False, factory=_TrackedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    if _is_test_mode():
        conn.execute("PRAGMA synchronous = OFF")
        conn.execute("PRAGMA cache_size = -16000")
        conn.execute("PRAGMA temp_store = MEMORY")
    else:
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA cache_size = -64000")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA mmap_size = 268435456")
    conn.execute("PRAGMA wal_autocheckpoint = 1000")
    conn.execute("PRAGMA journal_size_limit = 67108864")
    return conn

@contextmanager
def _get_independent_conn(db_path: str = None):
    """Acquires an independent pooled connection that commits immediately, bypassing active contextvars."""
    raw_path = _resolve_db_path() if db_path is None else str(db_path)
    norm_path = _normalize_db_path(raw_path)
    pool, conn = _acquire_pooled_conn(raw_path)
    before_changes = conn.total_changes
    before_schema_version = _read_schema_version(conn)
    ind_added_groups: set[tuple[str, str]] = set()
    active_flag = [True]
    scope_token = _uow_scope_var.set((active_flag, threading.get_ident()))
    token = _uow_conn_var.set(conn)
    path_token = _uow_db_path_var.set(norm_path)
    ro_token = _uow_is_readonly_var.set(False)
    strict_token = _uow_strict_readonly_var.set(False)
    exp_token = _uow_explicit_var.set(False)
    cache_token = _uow_read_cache_var.set(None)
    added_token = _uow_added_table_groups_var.set(ind_added_groups)
    committed = False
    try:
        yield conn
        conn.commit()
        committed = True
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        if committed:
            _publish_verified_table_groups(ind_added_groups)
            if (
                conn.total_changes > before_changes
                or ind_added_groups
                or _read_schema_version(conn) != before_schema_version
            ):
                _bump_global_write_epoch()
        _uow_added_table_groups_var.reset(added_token)
        _uow_read_cache_var.reset(cache_token)
        _uow_explicit_var.reset(exp_token)
        _uow_strict_readonly_var.reset(strict_token)
        _uow_is_readonly_var.reset(ro_token)
        _uow_db_path_var.reset(path_token)
        _uow_conn_var.reset(token)
        active_flag[0] = False
        _uow_scope_var.reset(scope_token)
        _release_pooled_conn(pool, conn)

@contextmanager
def UnitOfWork(db_path: str = None):
    """Context manager that begins a write transaction (`BEGIN IMMEDIATE`) and yields the connection."""
    raw_path = _resolve_db_path() if db_path is None else str(db_path)
    norm_path = _normalize_db_path(raw_path)

    existing_conn = _get_active_uow_conn(norm_path)
    if existing_conn is not None:
        if _uow_strict_readonly_var.get():
            raise RuntimeError(
                f"Cannot nest UnitOfWork inside ReadUnitOfWork(strict_readonly=True) on {raw_path}"
            )
        if _uow_is_readonly_var.get():
            raise RuntimeError(
                f"Cannot nest UnitOfWork inside active ReadUnitOfWork on {raw_path}"
            )
        if not existing_conn.in_transaction:
            existing_conn.execute("BEGIN IMMEDIATE")
        nested_exp_token = _uow_explicit_var.set(True)
        nested_cache_token = _uow_read_cache_var.set({}) if _uow_read_cache_var.get() is None else None
        try:
            with savepoint(existing_conn, f"_uow_sp_{next(_uow_savepoint_seq)}"):
                yield existing_conn
        finally:
            if nested_cache_token is not None:
                _uow_read_cache_var.reset(nested_cache_token)
            _uow_explicit_var.reset(nested_exp_token)
        return

    pool, conn = _acquire_pooled_conn(raw_path)
    before_changes = conn.total_changes
    before_schema_version: Optional[int] = None
    added_groups: set[tuple[str, str]] = set()
    active_flag = [True]
    scope_token = _uow_scope_var.set((active_flag, threading.get_ident()))
    token = _uow_conn_var.set(conn)
    path_token = _uow_db_path_var.set(norm_path)
    ro_token = _uow_is_readonly_var.set(False)
    strict_token = _uow_strict_readonly_var.set(False)
    exp_token = _uow_explicit_var.set(True)
    cache_token = _uow_read_cache_var.set({})
    added_token = _uow_added_table_groups_var.set(added_groups)
    committed = False
    try:
        # Execute BEGIN IMMEDIATE inside try so lock/busy failures always release the pooled conn.
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        before_schema_version = _read_schema_version(conn)
        yield conn
        conn.commit()
        committed = True
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        if committed:
            _publish_verified_table_groups(added_groups)
            if (
                conn.total_changes > before_changes
                or added_groups
                or (
                    before_schema_version is not None
                    and _read_schema_version(conn) != before_schema_version
                )
            ):
                _bump_global_write_epoch()
        _uow_added_table_groups_var.reset(added_token)
        _uow_read_cache_var.reset(cache_token)
        _uow_explicit_var.reset(exp_token)
        _uow_strict_readonly_var.reset(strict_token)
        _uow_is_readonly_var.reset(ro_token)
        _uow_db_path_var.reset(path_token)
        _uow_conn_var.reset(token)
        active_flag[0] = False
        _uow_scope_var.reset(scope_token)
        _release_pooled_conn(pool, conn)

@contextmanager
def ReadUnitOfWork(db_path: str | None = None, *, strict_readonly: bool = False):
    """Context manager pinning a pooled connection for consistent WAL reads (`BEGIN DEFERRED`) without taking a write lock."""
    raw_path = _resolve_db_path() if db_path is None else str(db_path)
    norm_path = _normalize_db_path(raw_path)

    existing_conn = _get_active_uow_conn(norm_path)
    if existing_conn is not None:
        if not strict_readonly or _uow_strict_readonly_var.get():
            nested_exp_token = _uow_explicit_var.set(True)
            nested_cache_token = _uow_read_cache_var.set({}) if _uow_read_cache_var.get() is None else None
            try:
                yield existing_conn
            finally:
                if nested_cache_token is not None:
                    _uow_read_cache_var.reset(nested_cache_token)
                _uow_explicit_var.reset(nested_exp_token)
            return
        parent_kind = "ReadUnitOfWork" if _uow_is_readonly_var.get() else "UnitOfWork"
        raise RuntimeError(
            f"Cannot nest ReadUnitOfWork(strict_readonly=True) inside active {parent_kind} on {raw_path}"
        )

    pool, conn = _acquire_pooled_conn(raw_path)
    before_changes = conn.total_changes
    # Read PRAGMA schema_version before BEGIN DEFERRED when writable so no WAL read snapshot
    # is pinned prematurely before a caller's lazy write.
    before_schema_version: Optional[int] = None if strict_readonly else _read_schema_version(conn)
    added_groups: set[tuple[str, str]] = set()
    query_only_enabled = False
    active_flag = [True]
    scope_token = _uow_scope_var.set((active_flag, threading.get_ident()))
    token = _uow_conn_var.set(conn)
    path_token = _uow_db_path_var.set(norm_path)
    ro_token = _uow_is_readonly_var.set(True)
    strict_token = _uow_strict_readonly_var.set(bool(strict_readonly))
    exp_token = _uow_explicit_var.set(True)
    cache_token = _uow_read_cache_var.set({})
    added_token = _uow_added_table_groups_var.set(added_groups)
    succeeded = False
    committed_lazy_write = False
    try:
        if strict_readonly:
            conn.execute("PRAGMA query_only = ON")
            query_only_enabled = True
        if not conn.in_transaction:
            conn.execute("BEGIN DEFERRED")
        yield conn
        # SQLite total_changes counts DML only; PRAGMA schema_version catches lazy DDL (CREATE TABLE/INDEX).
        if not strict_readonly and (
            conn.total_changes > before_changes
            or (before_schema_version is not None and _read_schema_version(conn) != before_schema_version)
        ):
            conn.commit()
            committed_lazy_write = True
        elif conn.in_transaction:
            conn.rollback()
        succeeded = True
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        if succeeded:
            _publish_verified_table_groups(added_groups)
            if committed_lazy_write:
                _bump_global_write_epoch()
        _uow_added_table_groups_var.reset(added_token)
        _uow_read_cache_var.reset(cache_token)
        _uow_explicit_var.reset(exp_token)
        _uow_strict_readonly_var.reset(strict_token)
        _uow_is_readonly_var.reset(ro_token)
        _uow_db_path_var.reset(path_token)
        _uow_conn_var.reset(token)
        active_flag[0] = False
        _uow_scope_var.reset(scope_token)
        release_to_pool = True
        if query_only_enabled:
            try:
                conn.execute("PRAGMA query_only = OFF")
            except sqlite3.Error:
                release_to_pool = False
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
        if release_to_pool:
            _release_pooled_conn(pool, conn)

@contextmanager
def get_conn():
    """Returns the active context connection if inside one, else acquires a pooled connection and binds it to context."""
    raw_path = _resolve_db_path()
    norm_path = _normalize_db_path(raw_path)
    existing_conn = _get_active_uow_conn(norm_path)
    if existing_conn is not None:
        yield existing_conn
    else:
        pool, conn = _acquire_pooled_conn(raw_path)
        before_changes = conn.total_changes
        before_schema_version = _read_schema_version(conn)
        added_groups: set[tuple[str, str]] = set()
        active_flag = [True]
        scope_token = _uow_scope_var.set((active_flag, threading.get_ident()))
        token = _uow_conn_var.set(conn)
        path_token = _uow_db_path_var.set(norm_path)
        ro_token = _uow_is_readonly_var.set(False)
        strict_token = _uow_strict_readonly_var.set(False)
        exp_token = _uow_explicit_var.set(False)
        cache_token = _uow_read_cache_var.set(None)
        added_token = _uow_added_table_groups_var.set(added_groups)
        committed = False
        try:
            yield conn
            conn.commit()
            committed = True
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            if committed:
                _publish_verified_table_groups(added_groups)
                if (
                    conn.total_changes > before_changes
                    or added_groups
                    or _read_schema_version(conn) != before_schema_version
                ):
                    _bump_global_write_epoch()
            _uow_added_table_groups_var.reset(added_token)
            _uow_read_cache_var.reset(cache_token)
            _uow_explicit_var.reset(exp_token)
            _uow_strict_readonly_var.reset(strict_token)
            _uow_is_readonly_var.reset(ro_token)
            _uow_db_path_var.reset(path_token)
            _uow_conn_var.reset(token)
            active_flag[0] = False
            _uow_scope_var.reset(scope_token)
            _release_pooled_conn(pool, conn)

def _conn_ctx(conn: sqlite3.Connection | None):
    return nullcontext(conn) if conn is not None else get_conn()

def _opt_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None

def _restore_session_table_rows(
    conn: sqlite3.Connection,
    table_name: str,
    session_id: int,
    rows_or_json: Any,
) -> int:
    """Replace a session's rows in `table_name` from a JSON string or list of row dicts."""
    if isinstance(rows_or_json, str):
        try:
            items = json.loads(rows_or_json or "[]")
        except Exception:
            items = []
    else:
        items = rows_or_json
    valid_cols = {
        r["name"] if isinstance(r, sqlite3.Row) else r[1]
        for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    sid = int(session_id)
    conn.execute(f"DELETE FROM {table_name} WHERE session_id = ?", (sid,))
    restored = 0
    for item in (items if isinstance(items, list) else []):
        if not isinstance(item, dict):
            continue
        row_dict = {
            k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
            for k, v in item.items()
            if k in valid_cols and k not in ("id", "session_id")
        }
        if not row_dict:
            continue
        row_dict["session_id"] = sid
        cols_sql = ",".join(row_dict.keys())
        qmarks = ",".join("?" * len(row_dict))
        conn.execute(f"INSERT INTO {table_name} ({cols_sql}) VALUES ({qmarks})", list(row_dict.values()))
        restored += 1
    return restored

def get_main_event_loop() -> Optional[asyncio.AbstractEventLoop]:
    """Returns the last active main asyncio event loop if still running."""
    loop = _MAIN_EVENT_LOOP
    if loop is not None and not loop.is_closed() and loop.is_running():
        return loop
    return None

async def adb(fn, /, *args, **kwargs):
    """Async wrapper for any synchronous ``db.*`` function.

    Offloads the blocking SQLite call to the default thread-pool executor so
    the asyncio event loop is never stalled.

    Usage inside an ``async def`` handler::

        char = await adb(db.get_character, user_id)
        session = await adb(db.get_session, session_id)
    """
    global _MAIN_EVENT_LOOP
    try:
        _MAIN_EVENT_LOOP = asyncio.get_running_loop()
    except RuntimeError:
        pass
    return await asyncio.to_thread(fn, *args, **kwargs)


def acquire_distributed_lock(
    lock_key: str,
    owner_id: str,
    timeout_seconds: int = 210,
) -> bool:
    """Delegate in-process exclusive lock acquisition to `db.core.locks`."""
    return _locks.acquire_distributed_lock(lock_key, owner_id, timeout_seconds=timeout_seconds)


def release_distributed_lock(lock_key: str, owner_id: str) -> bool:
    """Delegate in-process lock release to `db.core.locks`."""
    return _locks.release_distributed_lock(lock_key, owner_id)


def reset_in_process_locks() -> None:
    """Delegate clearing all in-process locks to `db.core.locks`."""
    _locks.reset_in_process_locks()


def set_db_path(new_path: str):
    """Dynamically switches the active SQLite database path and resets connection pools."""
    global _LAST_SYNCED_DB_PATH
    import config
    close_all_connections(optimize=not _is_test_mode())
    _locks.reset_in_process_locks()
    _LAST_SYNCED_DB_PATH = str(new_path)
    db_mod = sys.modules.get("db")
    if db_mod is not None:
        db_mod.DB_PATH = new_path
    core_mod = sys.modules.get("db.core")
    if core_mod is not None:
        core_mod.DB_PATH = new_path
    config.DB_PATH = new_path
