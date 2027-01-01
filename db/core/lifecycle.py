from __future__ import annotations

from contextlib import contextmanager
import inspect
import json
import re
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from .registry import get_purge_specs, get_snapshot_prune_specs
from .module_proxy import unwrap_callable_target
from .connection import (
    ReadUnitOfWork,
    _advance_maintenance_counter,
    _get_independent_conn,
    _is_test_mode,
    _log,
    _resolve_db_path,
    close_all_connections,
    get_conn,
    is_in_uow,
    set_db_path,
    uow_cache_get,
    uow_cache_set,
)
from .schema import (
    DEFAULT_SNAPSHOT_KEEP_LAST,
    WAL_MAINTENANCE_TURN_INTERVAL,
)

def _call_get_character_compat(
    get_char_fn: Callable[..., Any],
    user_id: int,
    *,
    session_id: Any = None,
    settings: Optional[Dict[str, Any]] = None,
) -> Any:
    """Invokes db.get_character (or a monkeypatched test spy) passing only accepted optional kwargs."""
    target = unwrap_callable_target(get_char_fn)
    try:
        sig = inspect.signature(target)
    except (TypeError, ValueError):
        return get_char_fn(user_id)
    params = sig.parameters
    has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    kwargs: Dict[str, Any] = {}
    if session_id is not None and (
        ("session_id" in params and params["session_id"].kind != inspect.Parameter.POSITIONAL_ONLY)
        or has_varkw
    ):
        kwargs["session_id"] = session_id
    if ("settings" in params and params["settings"].kind != inspect.Parameter.POSITIONAL_ONLY) or has_varkw:
        kwargs["settings"] = settings
    return get_char_fn(user_id, **kwargs)

def preload_prepare_action_bundle(
    session_id: int,
    user_id: int,
    *,
    session: Optional[Dict[str, Any]] = None,
    char: Optional[Dict[str, Any]] = None,
    include_world_events: bool = True,
    include_inventory: bool = True,
) -> Dict[str, Any]:
    """Hydrates session, character, settings, world_events_snapshot, inventory, factions, and world_nodes in one ReadUnitOfWork."""
    db_mod = __import__("db")
    with ReadUnitOfWork():
        eff_sess = session
        if eff_sess is None:
            sess_row = db_mod.get_session(session_id)
            eff_sess = dict(sess_row) if sess_row else None
        settings = db_mod.get_settings(user_id) or {}
        if isinstance(eff_sess, dict) and not eff_sess.get("seasonal_mechanics_intensity"):
            _host_uid = int(eff_sess.get("host_user_id") or 0)
            if _host_uid > 0:
                _u_cfg = settings if _host_uid == int(user_id or 0) else (db_mod.get_settings(_host_uid) or {})
                if isinstance(_u_cfg, dict) and _u_cfg.get("seasonal_mechanics_intensity"):
                    eff_sess["seasonal_mechanics_intensity"] = _u_cfg["seasonal_mechanics_intensity"]
        eff_char = char
        if eff_char is None:
            eff_sid = session_id or (eff_sess.get("id") if isinstance(eff_sess, dict) else None)
            char_row = _call_get_character_compat(
                db_mod.get_character,
                user_id,
                session_id=eff_sid,
                settings=settings,
            )
            eff_char = dict(char_row) if char_row else None
        else:
            eff_char = dict(eff_char)
        we_snap: Any = None
        if include_world_events and isinstance(eff_sess, dict) and eff_sess.get("id") and "_world_events_snapshot" not in eff_sess:
            try:
                we_snap = db_mod.get_world_events_snapshot(int(eff_sess["id"]))
            except Exception:
                we_snap = {}
        inv = (
            db_mod.get_inventory(user_id, char=eff_char)
            if isinstance(eff_char, dict) and eff_char.get("id") is not None
            else []
        ) if include_inventory else None
        if include_inventory and isinstance(eff_char, dict) and user_id:
            eff_cap_sid = session_id or (eff_sess.get("id") if isinstance(eff_sess, dict) else None)
            eff_char["is_over_capacity"] = db_mod.is_over_capacity_fast(
                int(user_id),
                inv or [],
                char=eff_char,
                session_id=int(eff_cap_sid) if eff_cap_sid else None,
            )
        factions = (
            db_mod.get_factions(int(eff_sess["id"])) or []
            if isinstance(eff_sess, dict) and eff_sess.get("id")
            else None
        )
        world_nodes = (
            db_mod.get_session_world_nodes(int(eff_sess["id"]))
            if isinstance(eff_sess, dict) and eff_sess.get("id")
            else None
        )
    return {
        "session": eff_sess,
        "char": eff_char,
        "settings": settings,
        "inventory": inv,
        "world_events_snapshot": we_snap,
        "factions": factions,
        "world_nodes": world_nodes,
    }

def preload_turn_party_bundle(
    session_id: int,
) -> Tuple[Optional[Dict[str, Any]], List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]]:
    """Hydrates session and batch-loaded party (character, inventory) pairs in one ReadUnitOfWork."""
    db_mod = __import__("db")
    with ReadUnitOfWork():
        session = db_mod.get_session(session_id)
        if not session:
            return None, []
        _host_uid = int(session.get("host_user_id") or 0)
        if _host_uid > 0 and not session.get("seasonal_mechanics_intensity"):
            _u_cfg = db_mod.get_settings(_host_uid)
            if isinstance(_u_cfg, dict) and _u_cfg.get("seasonal_mechanics_intensity"):
                session["seasonal_mechanics_intensity"] = _u_cfg["seasonal_mechanics_intensity"]
        party_chars = list(db_mod.get_session_characters(session_id) or [])
        owner_char: Optional[Dict[str, Any]] = dict(party_chars[0]) if party_chars and isinstance(party_chars[0], dict) else None
        if owner_char is None and _host_uid > 0:
            mc = db_mod.get_character(_host_uid, session_id=session_id)
            if isinstance(mc, dict):
                owner_char = dict(mc)
        if not owner_char:
            return session, []
        inv_by_cid = db_mod.get_inventories_for_characters([owner_char])
        cid = owner_char.get("id")
        if cid is not None and int(cid) in inv_by_cid:
            inv = inv_by_cid[int(cid)]
        else:
            inv_uid = int(owner_char.get("user_id") or _host_uid or 0)
            inv = db_mod.get_inventory(inv_uid, char=owner_char)
        owner_uid = int(owner_char.get("user_id") or _host_uid or 0)
        owner_char["is_over_capacity"] = (
            db_mod.is_over_capacity_fast(
                owner_uid,
                list(inv or []),
                char=owner_char,
                session_id=session_id,
            )
            if owner_uid > 0
            else False
        )
        return session, [(owner_char, list(inv or []))]

def nullify_orphaned_implicated_contacts(conn: sqlite3.Connection, session_id: int | None = None) -> int:
    """Safely nulls out any dangling soft FK references from world_events.implicated_contact_id."""
    try:
        if session_id is not None:
            cur = conn.execute(
                """UPDATE world_events
                   SET implicated_contact_id = NULL
                   WHERE session_id = ?
                     AND implicated_contact_id IS NOT NULL
                     AND implicated_contact_id NOT IN (SELECT id FROM contacts WHERE session_id = ?)""",
                (int(session_id), int(session_id)),
            )
        else:
            cur = conn.execute(
                """UPDATE world_events
                   SET implicated_contact_id = NULL
                   WHERE implicated_contact_id IS NOT NULL
                     AND implicated_contact_id NOT IN (SELECT id FROM contacts)"""
            )
        return cur.rowcount
    except sqlite3.OperationalError:
        return 0

def _delete_session_child_records_only(conn, session_id: int, preserve_members: bool = False):
    """Deletes all child records belonging to a session without deleting the sessions row itself (useful for Turn 0 retry)."""
    try:
        conn.execute("UPDATE contacts SET household_id=NULL WHERE session_id=?", (session_id,))
    except sqlite3.OperationalError:
        pass
    nullify_orphaned_implicated_contacts(conn, session_id)
    try:
        conn.execute("""
            UPDATE user_patron_compendium SET is_currently_contracted = 0
            WHERE (user_id, patron_id) IN (
                SELECT CAST(holder_id AS INTEGER), patron_id
                FROM session_entity_contracts WHERE session_id = ? AND holder_type = 'player'
            )
            AND NOT EXISTS (
                SELECT 1 FROM session_entity_contracts sec
                WHERE sec.session_id != ? AND sec.holder_type = 'player'
                  AND CAST(sec.holder_id AS INTEGER) = user_patron_compendium.user_id
                  AND sec.patron_id = user_patron_compendium.patron_id
                  AND sec.status = 'active'
            )
        """, (session_id, session_id))
        conn.execute("""
            DELETE FROM inventory WHERE is_pact_locked = 1 AND linked_contract_key IN (
                SELECT contract_key FROM session_entity_contracts WHERE session_id = ?
            )
        """, (session_id,))
    except sqlite3.OperationalError:
        pass
    for spec in get_purge_specs(preserve_members=preserve_members):
        try:
            conn.execute(f"DELETE FROM {spec.name} WHERE session_id=?", (session_id,))
        except sqlite3.OperationalError:
            pass

def _delete_session_records(conn, session_id: int):
    """Deletes a session and all its related child records on an existing connection."""
    _delete_session_child_records_only(conn, session_id, preserve_members=False)
    conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))


purge_session_records = _delete_session_records

def prune_session_turn_snapshots(
    conn: sqlite3.Connection,
    session_id: int,
    keep_last: int = DEFAULT_SNAPSHOT_KEEP_LAST,
) -> dict[str, int]:
    """Trims turn-indexed snapshot tables to the most recent `keep_last` turns for a session."""
    deleted: dict[str, int] = {}
    if not session_id:
        return deleted
    sid = int(session_id)
    for spec in get_snapshot_prune_specs():
        tcol = spec.snapshot_table_turn_col
        if not tcol:
            continue
        effective_keep = max(2, int(keep_last if keep_last != DEFAULT_SNAPSHOT_KEEP_LAST else spec.snapshot_keep_last))
        try:
            cur = conn.execute(
                f"""DELETE FROM {spec.name}
                    WHERE session_id = ?
                      AND {tcol} NOT IN (
                          SELECT {tcol} FROM {spec.name}
                          WHERE session_id = ?
                          ORDER BY {tcol} DESC
                          LIMIT ?
                      )""",
                (sid, sid, effective_keep),
            )
            deleted[spec.name] = int(cur.rowcount or 0)
        except sqlite3.OperationalError:
            deleted[spec.name] = 0
    return deleted

def maybe_run_wal_maintenance(
    conn: sqlite3.Connection | None = None,
    *,
    force: bool = False,
) -> bool:
    """Periodically runs PRAGMA optimize and passive WAL checkpointing outside active write transactions."""
    if not _advance_maintenance_counter(WAL_MAINTENANCE_TURN_INTERVAL, force=force):
        return False

    def _run_maint(c: sqlite3.Connection) -> None:
        try:
            c.execute("PRAGMA optimize")
        except sqlite3.Error:
            pass
        try:
            c.execute("PRAGMA wal_checkpoint(PASSIVE)")
        except sqlite3.Error:
            pass

    if conn is not None:
        _run_maint(conn)
    else:
        with _get_independent_conn() as c:
            _run_maint(c)
    return True

def vacuum_database() -> None:
    """Reclaims unused disk space by rebuilding the database file."""
    with get_conn() as conn:
        try:
            conn.execute("PRAGMA optimize")
        except sqlite3.Error:
            pass
        conn.execute("VACUUM")


def shutdown_checkpoint(
    timeout_ms: int = 2000,
    *,
    passive_only: bool = False,
) -> tuple[int, int, int] | None:
    """Flush SQLite WAL during server shutdown, refusing inside an active UnitOfWork."""
    if is_in_uow():
        _log.warning("Refusing shutdown_checkpoint() while inside an active UnitOfWork.")
        return None
    db_path = _resolve_db_path()
    eff_timeout = max(0, int(timeout_ms))
    result: tuple[int, int, int] | None = None
    mode = "PASSIVE" if passive_only else "TRUNCATE"
    if db_path and db_path != ":memory:" and not db_path.startswith("file:"):
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(
                db_path,
                timeout=max(0.1, eff_timeout / 1000.0),
                check_same_thread=False,
            )
            conn.execute(f"PRAGMA busy_timeout = {eff_timeout}")
            row = conn.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
            if row is not None and len(row) >= 3:
                result = (int(row[0]), int(row[1]), int(row[2]))
            if not passive_only and result is not None and result[0] != 0:
                close_all_connections()
                row_retry = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if row_retry is not None and len(row_retry) >= 3:
                    result = (int(row_retry[0]), int(row_retry[1]), int(row_retry[2]))
            _log.info("Shutdown WAL checkpoint(%s) on %s: %s", mode, db_path, result)
        except sqlite3.Error as exc:
            _log.warning("Shutdown WAL checkpoint(%s) failed on %s: %s", mode, db_path, exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
    close_all_connections()
    return result

def _to_str(val, default: str = "") -> str:
    if val is None:
        return default
    if isinstance(val, str):
        return val
    if isinstance(val, dict):
        if any("tier" in str(k).lower() for k in val.keys()):
            try:
                from mechanics.world.locations.hierarchy import parse_structured_location_dict, format_tiered_location_string
                parsed = parse_structured_location_dict(val)
                if parsed:
                    return format_tiered_location_string(*parsed)
            except Exception:
                pass
        return str(val.get("name") or val.get("title") or val.get("location") or val.get("text") or json.dumps(val))
    if isinstance(val, (list, tuple)):
        return json.dumps(val)
    return str(val)

def _json_dataclass_default(obj):
    import dataclasses
    if hasattr(obj, "model_dump") and not isinstance(obj, type):
        return obj.model_dump()
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    return str(obj)

_JS_DECL_RE = re.compile(r"\b(?:const|let|var)\s+[A-Za-z_$][A-Za-z0-9_$]*\s*=")

def _is_suspicious_entity_text(text: str) -> bool:
    if not text or len(text) > 80:
        return True
    t_lower = text.lower()
    suspicious = ("return result", "function(", "function ", "javascript", "this.", "=>", "};", "});", "//", "/*", ")),-1")
    if any(s in t_lower for s in suspicious):
        return True
    return bool(_JS_DECL_RE.search(t_lower))

def _safe_int_db(val, default=None) -> int | None:
    if val is None:
        return default
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    if isinstance(val, float):
        return int(val)
    if isinstance(val, str):
        cleaned = val.strip().lstrip("+")
        try:
            return int(cleaned)
        except (ValueError, TypeError):
            pass
    return default

def _sanitize_npcs_list(session_id: int, npcs: list) -> list:
    """Ensure any NPC in current_npcs has a proper character name instead of a generic role title,
    and filter out malformed or code-injected artifacts. Deduplicates by name (case-insensitive),
    merging stat data from later occurrences into the first so no HP/status info is lost."""
    if not isinstance(npcs, list):
        return []
    from content import namegen
    clean_list = []
    fac_map: dict[str, str] = {}
    scen = "fantasy"
    _lookup_loaded = False

    def _ensure_generic_lookup() -> None:
        nonlocal _lookup_loaded, scen
        if _lookup_loaded:
            return
        _lookup_loaded = True
        try:
            hit_fac, cached_fac = uow_cache_get(("factions", int(session_id or 0)))
            if hit_fac and isinstance(cached_fac, list):
                for fr in cached_fac:
                    r_list = fr.get("leadership_roster") if isinstance(fr, dict) else None
                    if not isinstance(r_list, list) and isinstance(fr, dict):
                        r_list = json.loads(fr.get("leadership_roster_json") or "[]")
                    for r in (r_list or []):
                        if isinstance(r, dict) and r.get("title") and r.get("name"):
                            fac_map[r["title"].lower()] = r["name"]
            else:
                with get_conn() as conn:
                    fac_rows = conn.execute("SELECT leadership_roster_json FROM factions WHERE session_id=?", (session_id,)).fetchall()
                    for fr in fac_rows:
                        r_list = json.loads(fr["leadership_roster_json"] or "[]")
                        for r in r_list:
                            if r.get("title") and r.get("name"):
                                fac_map[r["title"].lower()] = r["name"]
                    try:
                        wr_rows = conn.execute(
                            "SELECT name, role FROM world_roster WHERE session_id=? ORDER BY met_in_person DESC, id ASC",
                            (session_id,),
                        ).fetchall()
                        for wr in wr_rows:
                            wr_nm = str(wr["name"] or "").strip()
                            wr_rl = str(wr["role"] or "").strip().lower()
                            if wr_nm and wr_rl and wr_rl not in fac_map:
                                fac_map[wr_rl] = wr_nm
                    except Exception:
                        pass
        except Exception:
            pass

        try:
            hit_sm, cached_sm = uow_cache_get(("session_meta", int(session_id or 0), False))
            if hit_sm and isinstance(cached_sm, dict) and cached_sm.get("scenario"):
                scen = cached_sm["scenario"]
            else:
                with get_conn() as conn:
                    s_row = conn.execute("SELECT scenario FROM sessions WHERE id=?", (session_id,)).fetchone()
                    if s_row and s_row["scenario"]:
                        scen = s_row["scenario"]
        except Exception:
            pass

    for npc in npcs:
        if isinstance(npc, dict):
            raw_name = str(npc.get("name", "")).strip()
            if not raw_name or _is_suspicious_entity_text(raw_name):
                continue
            if npc.get("is_summon") or npc.get("is_patron_entity") or npc.get("is_astral_communion"):
                proper_name = raw_name[:60]
                role_val = str(npc.get("role") or ("Construct" if npc.get("is_summon") else "Entity"))[:60]
            elif namegen.is_generic_role_name(raw_name) or not namegen.is_valid_entity_name(raw_name):
                _ensure_generic_lookup()
                matched = fac_map.get(raw_name.lower())
                npc_g_hint = str(npc.get("gender") or "").strip().lower()
                if npc_g_hint not in ("female", "male"):
                    npc_g_hint = ""
                proper_name = matched or namegen.generate_person_name(scen, gender=npc_g_hint)
                role_val = str(npc.get("role") or raw_name)[:60]
            else:
                proper_name = raw_name[:60]
                role_val = str(npc.get("role", ""))[:60]

            clean_entry = {
                "name": proper_name,
                "role": role_val,
                "level": _safe_int_db(npc.get("level")),
                "hp": _safe_int_db(npc.get("hp")),
                "max_hp": _safe_int_db(npc.get("max_hp")),
                "mp": _safe_int_db(npc.get("mp")),
                "max_mp": _safe_int_db(npc.get("max_mp")),
                "status_effects": [str(s.get("name", s)) if isinstance(s, dict) else str(s) for s in (npc.get("status_effects") or []) if s and not _is_suspicious_entity_text(str(s))]
            }
            if npc.get("temp_hp") is not None:
                clean_entry["temp_hp"] = _safe_int_db(npc.get("temp_hp"), 0)
            if npc.get("is_summon"):
                clean_entry["is_summon"] = True
                clean_entry["in_party"] = bool(npc.get("in_party", True))
                clean_entry["hostile"] = bool(npc.get("hostile", False))
                if npc.get("is_autonomous_construct"):
                    clean_entry["is_autonomous_construct"] = True
                if npc.get("owner_user_id") is not None:
                    clean_entry["owner_user_id"] = _safe_int_db(npc.get("owner_user_id"), 0)
                if npc.get("summoner_key") is not None:
                    clean_entry["summoner_key"] = str(npc["summoner_key"]).strip()[:60]
                if npc.get("summoner_name"):
                    clean_entry["summoner_name"] = str(npc["summoner_name"]).strip()[:60]
                if npc.get("atk") is not None:
                    clean_entry["atk"] = _safe_int_db(npc.get("atk"), 10)
                if npc.get("taunt_weight") is not None:
                    try:
                        clean_entry["taunt_weight"] = float(npc["taunt_weight"])
                    except (TypeError, ValueError):
                        pass
                if isinstance(npc.get("queued_windup"), dict):
                    clean_entry["queued_windup"] = dict(npc["queued_windup"])
                if isinstance(npc.get("queued_construct_action"), dict):
                    clean_entry["queued_construct_action"] = dict(npc["queued_construct_action"])
            if npc.get("mood"):
                clean_entry["mood"] = str(npc["mood"]).strip()[:40]
            if isinstance(npc.get("micro_blocking"), dict):
                clean_entry["micro_blocking"] = dict(npc["micro_blocking"])
            for k in (
                "composure_state", "stage_role", "attention_ring", "gender", "race", "age_group",
                "club", "grade", "clique", "faction", "activity", "public_role",
                "attribute", "combat_archetype", "ability_medium", "anomalous_npc_tag",
                "npc_type", "social_role_type", "sapience", "temperament",
                "quest_id", "incursion_id", "disposition",
                "activity_key", "activity_id", "activity_tag", "activity_mode",
                "secondary_tag", "npc_id", "person_key",
                "paired_with", "paired_with_name", "spotted_fact_key", "epistemic_tag",
                "patron_id", "codex_id", "element", "synergy_stat", "appraisal_state", "title",
                "exclusive_tier3_holder",
            ):
                if npc.get(k):
                    clean_entry[k] = str(npc[k]).strip()[:80]
            for bool_k in (
                "is_anomalous_entity", "is_anomalous", "anomalous", "is_disguised", "uncanny_presence",
                "non_hostile_anomaly", "talkable", "pattern_observable", "dossier_revealed",
                "activity_is_telltale", "telltale_revealed",
                "is_patron_entity", "is_dwelling_patron", "can_befriend", "can_add_contact", "can_recruit",
                "is_containment_chamber", "is_astral_communion", "astral_private",
                "is_bound_to_player", "is_spurned",
            ):
                if bool_k in npc and npc.get(bool_k) is not None:
                    clean_entry[bool_k] = bool(npc.get(bool_k))
            bi = npc.get("basic_info")
            if isinstance(bi, dict):
                if not clean_entry.get("anomalous_npc_tag") and bi.get("anomalous_npc_tag"):
                    clean_entry["anomalous_npc_tag"] = str(bi["anomalous_npc_tag"]).strip()[:80]
                if not clean_entry.get("is_anomalous_entity") and (
                    bi.get("is_anomalous_entity") or bi.get("is_anomalous") or bi.get("anomalous")
                ):
                    clean_entry["is_anomalous_entity"] = True
            if npc.get("visible_tell_text"):
                clean_entry["visible_tell_text"] = str(npc["visible_tell_text"]).strip()[:200]
            if npc.get("appraisal_quote"):
                clean_entry["appraisal_quote"] = str(npc["appraisal_quote"]).strip()[:300]
            if npc.get("rest_tell_prose"):
                clean_entry["rest_tell_prose"] = str(npc["rest_tell_prose"]).strip()[:300]
            if npc.get("bound_tier") is not None:
                clean_entry["bound_tier"] = _safe_int_db(npc.get("bound_tier"), 0)
            if npc.get("breach_stage") is not None:
                clean_entry["breach_stage"] = _safe_int_db(npc.get("breach_stage"), 0)
            if npc.get("focus_dc_mod") is not None:
                clean_entry["focus_dc_mod"] = _safe_int_db(npc.get("focus_dc_mod"), 0)
            if isinstance(npc.get("join_activity_seed"), dict) and npc["join_activity_seed"]:
                clean_entry["join_activity_seed"] = dict(npc["join_activity_seed"])
            raw_pose_tags = npc.get("sdxl_pose_tags")
            if isinstance(raw_pose_tags, list):
                pose_str = ", ".join(str(x).strip() for x in raw_pose_tags if str(x or "").strip())
                if pose_str:
                    clean_entry["sdxl_pose_tags"] = pose_str[:200]
            elif isinstance(raw_pose_tags, str) and raw_pose_tags.strip():
                clean_entry["sdxl_pose_tags"] = raw_pose_tags.strip()[:200]
            if npc.get("sub_obj_id") is not None:
                clean_entry["sub_obj_id"] = _safe_int_db(npc.get("sub_obj_id"))
            if npc.get("description"):
                clean_entry["description"] = str(npc["description"]).strip()[:300]
            if isinstance(npc.get("appearance"), dict) and npc["appearance"]:
                clean_entry["appearance"] = dict(npc["appearance"])
            if npc.get("composure_ttl") is not None:
                clean_entry["composure_ttl"] = _safe_int_db(npc.get("composure_ttl"), 0)
            clean_list.append(clean_entry)
        elif isinstance(npc, str):
            raw_str = str(npc).strip()
            if not raw_str or _is_suspicious_entity_text(raw_str):
                continue
            if namegen.is_generic_role_name(raw_str) or not namegen.is_valid_entity_name(raw_str):
                _ensure_generic_lookup()
                matched = fac_map.get(raw_str.lower())
                proper_name = matched or namegen.generate_person_name(scen)
                clean_list.append({"name": proper_name, "role": raw_str[:60]})
            else:
                clean_list.append({"name": raw_str[:60], "role": ""})

    # Deduplicate by name (case-insensitive), preserving order.
    # If a later entry has hp/status data that the first lacks, merge it in.
    seen: dict[str, int] = {}  # name_lower -> index in deduped
    deduped: list[dict] = []
    for entry in clean_list:
        key = entry["name"].lower()
        if key in seen:
            existing = deduped[seen[key]]
            # Merge: prefer non-None values from the later entry for stat fields
            for field in (
                "level", "hp", "max_hp", "mp", "max_mp", "temp_hp", "mood", "micro_blocking",
                "composure_state", "composure_ttl", "stage_role", "attention_ring",
                "gender", "race", "age_group", "club", "grade", "clique", "faction", "activity",
                "public_role", "description", "appearance", "is_summon", "is_autonomous_construct", "in_party",
                "owner_user_id", "summoner_key", "summoner_name", "atk", "taunt_weight",
                "queued_windup", "queued_construct_action",
                "attribute", "combat_archetype", "ability_medium", "anomalous_npc_tag",
                "npc_type", "social_role_type", "sapience", "temperament",
                "quest_id", "sub_obj_id", "incursion_id", "disposition",
                "is_anomalous_entity", "is_anomalous", "anomalous", "is_disguised", "uncanny_presence",
                "non_hostile_anomaly", "talkable", "pattern_observable", "dossier_revealed",
                "activity_key", "activity_id", "activity_tag", "activity_mode",
                "secondary_tag", "npc_id", "person_key",
                "activity_is_telltale", "telltale_revealed", "visible_tell_text",
                "paired_with", "paired_with_name",
                "join_activity_seed", "focus_dc_mod", "sdxl_pose_tags",
                "spotted_fact_key", "epistemic_tag",
                "patron_id", "codex_id", "element", "synergy_stat", "appraisal_state", "title",
                "exclusive_tier3_holder", "appraisal_quote", "rest_tell_prose",
                "is_patron_entity", "is_dwelling_patron", "can_befriend", "can_add_contact", "can_recruit",
                "is_containment_chamber", "is_astral_communion", "astral_private",
                "is_bound_to_player", "bound_tier", "breach_stage", "is_spurned",
            ):
                if existing.get(field) in (None, "") and entry.get(field) not in (None, ""):
                    existing[field] = entry[field]

            # Merge status_effects: union without duplicates (handles dict or str)
            existing_se_names = {
                (x["name"].lower() if isinstance(x, dict) else str(x).split("[")[0].strip().lower())
                for x in (existing.get("status_effects") or [])
                if x
            }
            for se in (entry.get("status_effects") or []):
                if not se:
                    continue
                se_name = se["name"].lower() if isinstance(se, dict) else str(se).split("[")[0].strip().lower()
                if se_name not in existing_se_names:
                    existing.setdefault("status_effects", []).append(se)
                    existing_se_names.add(se_name)
        else:
            seen[key] = len(deduped)
            deduped.append(entry)
    return deduped

def _find_anomalous_agent_entry(
    conn: sqlite3.Connection,
    session_id: int,
    name_low: str,
    npc_slug: str,
) -> dict[str, Any] | None:
    """Looks up an anomalous special-agent entry from `sessions.extra_json['anomalous_agent_roster']`."""
    if not session_id or (not name_low and not npc_slug):
        return None
    cache_key = ("session_extra_dict", int(session_id))
    hit_ex, cached_ex = uow_cache_get(cache_key, conn=conn)
    if hit_ex and isinstance(cached_ex, dict):
        extra_data = cached_ex
    else:
        s_row = conn.execute("SELECT extra_json FROM sessions WHERE id=?", (session_id,)).fetchone()
        extra_data = {}
        if s_row and s_row["extra_json"]:
            try:
                parsed = json.loads(s_row["extra_json"]) if isinstance(s_row["extra_json"], str) else s_row["extra_json"]
                if isinstance(parsed, dict):
                    extra_data = parsed
            except Exception:
                extra_data = {}
        uow_cache_set(cache_key, extra_data, conn=conn, copy_value=True)
    raw_ar = extra_data.get("anomalous_agent_roster") if isinstance(extra_data, dict) else None
    if not isinstance(raw_ar, list):
        return None
    for ar in raw_ar:
        if not isinstance(ar, dict):
            continue
        ar_name = str(ar.get("name") or "").strip().lower()
        ar_nid = str(ar.get("npc_id") or "").strip().lower()
        if (name_low and (ar_name == name_low or ar_nid == name_low)) or (
            npc_slug and (ar_nid == npc_slug or ar_name == npc_slug)
        ):
            return dict(ar)
    return None

def create_database_snapshot(tag: str = "auto", max_backups: int = 5, custom_dir: str = "data/backups") -> str:
    """Creates a non-blocking SQLite online backup using SQLite's backup API.
    Maintains a rolling window of the last `max_backups` snapshot files.
    """
    import os

    if not os.path.isabs(custom_dir):
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        custom_dir = os.path.normpath(os.path.join(project_root, custom_dir))

    os.makedirs(custom_dir, exist_ok=True)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    backup_filename = f"hikayat_{tag}_{timestamp}.db"
    backup_path = os.path.join(custom_dir, backup_filename)

    with get_conn() as src:
        try:
            src.execute("PRAGMA optimize")
        except sqlite3.Error:
            pass
        dest = sqlite3.connect(backup_path)
        try:
            src.backup(dest)
        finally:
            dest.close()

    # Rolling retention: purge oldest snapshots if exceeding max_backups
    try:
        existing = [
            os.path.join(custom_dir, f)
            for f in os.listdir(custom_dir)
            if f.startswith("hikayat_") and f.endswith(".db")
        ]
        existing.sort(key=lambda p: os.path.getmtime(p))
        if len(existing) > max_backups:
            to_remove = existing[: len(existing) - max_backups]
            for old_path in to_remove:
                for ext in ["", "-wal", "-shm", "-journal"]:
                    try:
                        p = old_path + ext if ext else old_path
                        if os.path.exists(p):
                            os.remove(p)
                    except OSError:
                        pass
    except Exception:
        pass

    return backup_path

_ISOLATED_PREV_DB_PATHS: dict[str, str] = {}

def isolate_simulation_db(explicit_path: str | None = None, prefix: str = "hikayat_sim_") -> tuple[str, bool]:
    """Switches the active database to an isolated database for simulation/testing.
    Returns:
        (db_path, is_temporary)
    """
    import tempfile

    prev_path = _resolve_db_path()
    if explicit_path:
        target_path = explicit_path
        is_temp = False
    else:
        tf = tempfile.NamedTemporaryFile(prefix=prefix, suffix=".db", delete=False)
        target_path = tf.name
        tf.close()
        is_temp = True

    if is_temp and prev_path and prev_path != target_path:
        _ISOLATED_PREV_DB_PATHS[target_path] = prev_path

    from .migrations import init_db

    set_db_path(target_path)
    init_db()
    return target_path, is_temp

def cleanup_simulation_db(target_path: str, keep: bool = False, is_temp: bool = True):
    """Safely closes connections and cleans up temporary simulation database files on disk."""
    import os
    import gc

    prev_path = _ISOLATED_PREV_DB_PATHS.pop(target_path, None)
    active_path = _resolve_db_path()
    opt_flag = not _is_test_mode()
    if is_temp and not keep and prev_path and active_path == target_path:
        set_db_path(prev_path)
    else:
        close_all_connections(optimize=opt_flag)
    if is_temp and not keep:
        for ext in ["", "-wal", "-shm", "-journal"]:
            f_path = target_path + ext if ext else target_path
            if os.path.exists(f_path):
                for _ in range(5):
                    try:
                        os.unlink(f_path)
                        break
                    except (PermissionError, OSError):
                        gc.collect()
                        time.sleep(0.05)

@contextmanager
def use_temporary_db(custom_path: str | None = None, keep_on_exit: bool = False, prefix: str = "hikayat_sim_"):
    """Context manager for running tests or simulations against an isolated SQLite database."""
    old_path = _resolve_db_path()
    target_path, is_temp = isolate_simulation_db(explicit_path=custom_path, prefix=prefix)
    try:
        yield target_path
    finally:
        set_db_path(old_path)
        cleanup_simulation_db(target_path, keep=keep_on_exit, is_temp=is_temp)
