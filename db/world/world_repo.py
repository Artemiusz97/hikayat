from __future__ import annotations

import db
import json
import logging
import sqlite3
import time
import re
import heapq
from collections import defaultdict, deque
from contextlib import nullcontext
from typing import Any
from ..core import *
from ..core import _to_str, _find_anomalous_agent_entry

log = logging.getLogger(__name__)

def save_merchant_state(session_id: int, merchant: dict):
    """Persists the full merchant encounter/shop blob for a session
    (available/active flags, stock, rumors, haggle_attempts, discount_pct, pending_vote).
    A single JSON column, same pattern as choices_json
    above, so this survives server restarts like everything else session-side."""
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET merchant_json=? WHERE id=?",
                      (json.dumps(merchant), session_id))

def upsert_lorebook_entity(session_id: int, entity_type: str, name: str,
                            description: str = "", disposition: str = "neutral", faction: str = "",
                            traits: list | str = None, motivation: str = "", mannerisms: str = "",
                            race: str = "", appearance: dict = None, status: str = "active",
                            gender: str = ""):
    name = (name or "").strip()
    if not name:
        return
    race = (race or "").strip()
    gender = (gender or "").strip().lower()
    status = (status or "active").strip().lower()
    # Defensively coerce string fields — the LLM can sometimes return a dict
    # instead of a plain string (e.g. disposition={"mood": "friendly"}).
    description = _to_str(description)
    disposition = _to_str(disposition, "neutral")
    faction     = _to_str(faction)
    motivation  = _to_str(motivation)
    mannerisms  = _to_str(mannerisms)
    traits_json = json.dumps(traits) if isinstance(traits, (list, tuple)) else (traits or "[]")
    app_json = json.dumps(appearance) if isinstance(appearance, dict) else (appearance or "{}")

    from content import namegen
    if entity_type.lower() == "person":
        if namegen.is_collective_entity_name(name):
            return
        if namegen.is_generic_role_name(name) or not namegen.is_valid_entity_name(name):
            role_title = name
            matched_name = None
            with get_conn() as conn:
                fac_rows = conn.execute("SELECT leadership_roster_json FROM factions WHERE session_id=?", (session_id,)).fetchall()
                for fr in fac_rows:
                    try:
                        r_list = json.loads(fr["leadership_roster_json"] or "[]")
                        for r in r_list:
                            if r.get("title", "").lower() == role_title.lower() or role_title.lower() in r.get("title", "").lower():
                                matched_name = r.get("name")
                                break
                        if matched_name: break
                    except Exception:
                        pass
                if not matched_name:
                    try:
                        wr_role_rows = conn.execute(
                            "SELECT name, role, gender FROM world_roster WHERE session_id=? ORDER BY met_in_person DESC, id ASC",
                            (session_id,),
                        ).fetchall()
                        rt_low = role_title.lower()
                        for wr_r in wr_role_rows:
                            wr_rl = str(wr_r["role"] or "").strip().lower()
                            if wr_r["name"] and wr_rl and (wr_rl == rt_low or rt_low in wr_rl or wr_rl in rt_low):
                                matched_name = str(wr_r["name"]).strip()
                                if not gender and wr_r["gender"]:
                                    gender = str(wr_r["gender"]).strip().lower()
                                break
                    except Exception:
                        pass
            try:
                with get_conn() as conn:
                    s_row = conn.execute("SELECT scenario FROM sessions WHERE id=?", (session_id,)).fetchone()
                    scen = s_row["scenario"] if s_row and s_row["scenario"] else "fantasy"
            except Exception:
                scen = "fantasy"
            if not gender and session_id:
                try:
                    p_gen = db.get_session_player_gender(session_id)
                    from content.scenario_data import should_skew_female_npcs
                    if should_skew_female_npcs(scen, p_gen):
                        import random
                        gender = "female" if random.random() < (2.0 / 3.0) else "male"
                except Exception:
                    pass
            name = matched_name or namegen.generate_person_name(scen, gender=gender)
            if role_title.lower() not in (description or "").lower():
                description = f"{role_title} — {description or ''}".strip(" —")

    canonical_gender = ""
    canonical_race = ""
    canonical_app: dict[str, Any] = {}
    canonical_traits: list[str] = []
    if entity_type.lower() == "person" and name and session_id:
        name_low = str(name).strip().lower()
        npc_slug = name_low.replace(" ", "_")
        with get_conn() as conn:
            sid_int = int(session_id)
            try:
                hit_sd, cached_sd = uow_cache_get(("school_roster", sid_int), conn=conn)
                if hit_sd and isinstance(cached_sd, list):
                    sd_row = next(
                        (
                            r for r in cached_sd
                            if str(r.get("name") or "").strip().lower() == name_low
                            or str(r.get("npc_id") or "") == npc_slug
                        ),
                        None,
                    )
                else:
                    hit_eb, cached_eb = uow_cache_get(("contact_enrichment_bundle", sid_int), conn=conn)
                    if hit_eb and isinstance(cached_eb, tuple) and len(cached_eb) == 3 and isinstance(cached_eb[2], dict):
                        sd_row = (
                            (cached_eb[2].get("school_by_name") or {}).get(name_low)
                            or (cached_eb[2].get("school_by_id") or {}).get(npc_slug)
                        )
                    else:
                        sd_row = conn.execute(
                            "SELECT gender, race FROM school_directory WHERE session_id=? AND (lower(name)=? OR npc_id=?) LIMIT 1",
                            (session_id, name_low, npc_slug)
                        ).fetchone()
                if sd_row:
                    if sd_row["gender"] and str(sd_row["gender"]).strip().lower() not in ("", "unknown", "none"):
                        canonical_gender = str(sd_row["gender"]).strip().lower()
                    if sd_row["race"] and str(sd_row["race"]).strip().lower() not in ("", "unknown", "none"):
                        canonical_race = str(sd_row["race"]).strip()
            except Exception:
                pass
            try:
                hit_wr, cached_wr = uow_cache_get(("raw_world_roster", sid_int), conn=conn)
                if hit_wr and isinstance(cached_wr, list):
                    wr_row = next(
                        (
                            r for r in cached_wr
                            if str(r.get("name") or "").strip().lower() == name_low
                            or str(r.get("npc_id") or "").strip().lower() == npc_slug
                        ),
                        None,
                    )
                else:
                    wr_row = conn.execute(
                        "SELECT gender, race, appearance_json, traits_json FROM world_roster WHERE session_id=? AND (lower(name)=? OR lower(npc_id)=?) LIMIT 1",
                        (session_id, name_low, npc_slug)
                    ).fetchone()
                if wr_row:
                    if not canonical_gender and wr_row["gender"] and str(wr_row["gender"]).strip().lower() not in ("", "unknown", "none"):
                        canonical_gender = str(wr_row["gender"]).strip().lower()
                    if not canonical_race and wr_row["race"] and str(wr_row["race"]).strip().lower() not in ("", "unknown", "none"):
                        canonical_race = str(wr_row["race"]).strip()
                    try:
                        _wr_app_d = (
                            wr_row["appearance"]
                            if isinstance(wr_row, dict) and isinstance(wr_row.get("appearance"), dict)
                            else json.loads(wr_row["appearance_json"] or "{}")
                        )
                        if isinstance(_wr_app_d, dict) and _wr_app_d:
                            canonical_app = _wr_app_d
                    except Exception:
                        pass
                    try:
                        _wr_tr_l = (
                            wr_row["traits"]
                            if isinstance(wr_row, dict) and isinstance(wr_row.get("traits"), list)
                            else json.loads(wr_row["traits_json"] or "[]")
                        )
                        if isinstance(_wr_tr_l, list) and _wr_tr_l:
                            canonical_traits = [str(x).strip() for x in _wr_tr_l if str(x or "").strip()]
                    except Exception:
                        pass
            except Exception:
                pass
            if not canonical_gender or not canonical_race:
                try:
                    ar_row = _find_anomalous_agent_entry(conn, session_id, name_low, npc_slug)
                    if ar_row:
                        if not canonical_gender and ar_row.get("gender") and str(ar_row.get("gender")).strip().lower() not in ("", "unknown", "none"):
                            canonical_gender = str(ar_row.get("gender")).strip().lower()
                        if not canonical_race and ar_row.get("race") and str(ar_row.get("race")).strip().lower() not in ("", "unknown", "none"):
                            canonical_race = str(ar_row.get("race")).strip()
                except Exception:
                    pass

    with get_conn() as conn:
        hit_lb, cached_lb = uow_cache_get(("raw_lorebook", int(session_id)), conn=conn) if session_id else (False, None)
        if hit_lb and isinstance(cached_lb, list):
            name_low_ex = str(name or "").lower()
            existing = next(
                (r for r in cached_lb if str(r.get("name") or "").lower() == name_low_ex),
                None,
            )
        else:
            existing = conn.execute(
                "SELECT id, description, disposition, faction, motivation, mannerisms, race, appearance_json, status, gender, traits FROM lorebook WHERE session_id=? AND lower(name)=lower(?)",
                (session_id, name)).fetchone()
        if existing:
            existing_race = canonical_race or existing["race"]
            existing_gender = str(existing["gender"] or "").strip()
            if canonical_gender:
                gender = canonical_gender
            elif existing_gender and existing_gender.lower() not in ("", "unknown", "none"):
                gender = existing_gender
            if existing_race and str(existing_race).strip().lower() not in ("", "unknown", "human"):
                final_race = existing_race
            elif race and str(race).strip().lower() not in ("", "unknown", "human"):
                final_race = race
            elif existing_race and str(existing_race).strip().lower() not in ("", "unknown"):
                final_race = existing_race
            else:
                final_race = race or existing_race or ""

            import mechanics.intimacy as intimacy
            existing_app = json.loads(existing["appearance_json"] or "{}")
            incoming_app = appearance if isinstance(appearance, dict) else (json.loads(app_json) if app_json and app_json != "{}" else {})
            merged_app = intimacy.merge_appearance_safely(existing_app or canonical_app, incoming_app or canonical_app)
            if canonical_app:
                merged_app = intimacy.merge_appearance_safely(merged_app, canonical_app)
            final_app_json = json.dumps(merged_app)

            # Union traits preserving existing established traits
            try:
                _ex_traits_list = json.loads(existing["traits"] or "[]")
                if not isinstance(_ex_traits_list, list):
                    _ex_traits_list = []
            except Exception:
                _ex_traits_list = []
            try:
                _in_traits_list = json.loads(traits_json or "[]")
                if not isinstance(_in_traits_list, list):
                    _in_traits_list = []
            except Exception:
                _in_traits_list = []
            _seen_t: set[str] = set()
            _merged_traits: list[str] = []
            for _tl in (_ex_traits_list, _in_traits_list, canonical_traits):
                for _tv in _tl:
                    _ts = str(_tv or "").strip()
                    if _ts and _ts.lower() not in _seen_t:
                        _seen_t.add(_ts.lower())
                        _merged_traits.append(_ts)
            final_traits_json = json.dumps(_merged_traits) if _merged_traits else (existing["traits"] or "[]")

            # If existing status is something terminal like 'deceased', usually it shouldn't be blindly overwritten
            # by a casual 'active' update unless explicitly meant. 
            final_status = existing["status"]
            if final_status != "deceased" or status == "deceased":
                final_status = status

            _next_desc = description or existing["description"]
            _next_disp = disposition or existing["disposition"]
            _next_fac = faction or existing["faction"]
            _next_traits = (
                final_traits_json
                if (final_traits_json and final_traits_json != "[]")
                else existing["traits"]
            )
            _next_motiv = motivation or existing["motivation"]
            _next_mann = mannerisms or existing["mannerisms"]
            _next_gender = gender or existing["gender"]
            if (
                _next_desc == existing["description"]
                and _next_disp == existing["disposition"]
                and _next_fac == existing["faction"]
                and _next_traits == existing["traits"]
                and _next_motiv == existing["motivation"]
                and _next_mann == existing["mannerisms"]
                and _next_gender == existing["gender"]
                and final_race == existing["race"]
                and final_app_json == existing["appearance_json"]
                and final_status == existing["status"]
            ):
                return
            conn.execute(
                """UPDATE lorebook SET description=COALESCE(NULLIF(?, ''), description),
                                        disposition=COALESCE(NULLIF(?, ''), disposition),
                                        faction=COALESCE(NULLIF(?, ''), faction),
                                        traits=COALESCE(NULLIF(?, '[]'), NULLIF(?, ''), traits),
                                        motivation=COALESCE(NULLIF(?, ''), motivation),
                                        mannerisms=COALESCE(NULLIF(?, ''), mannerisms),
                                        gender=COALESCE(NULLIF(?, ''), gender),
                                        race=?,
                                        appearance_json=?,
                                        status=?,
                                        updated_at=? WHERE id=?""",
                (description, disposition, faction, final_traits_json, final_traits_json, motivation, mannerisms, gender, final_race, final_app_json, final_status, time.time(), existing["id"]))
        else:
            ins_gender = canonical_gender or gender
            ins_race = canonical_race or race or ""
            import mechanics.intimacy as intimacy
            _in_app_ins = appearance if isinstance(appearance, dict) else (json.loads(app_json) if app_json and app_json != "{}" else {})
            if canonical_app:
                _ins_app_dict = intimacy.merge_appearance_safely(canonical_app, _in_app_ins)
                ins_app_json = json.dumps(_ins_app_dict)
            else:
                ins_app_json = app_json
            ins_traits_json = traits_json
            if canonical_traits and (not ins_traits_json or ins_traits_json == "[]"):
                ins_traits_json = json.dumps(canonical_traits)
            conn.execute(
                """INSERT INTO lorebook (session_id, entity_type, name, description, disposition,
                                          faction, traits, motivation, mannerisms, gender, race, appearance_json, status, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (session_id, entity_type, name, description, disposition or "neutral",
                 faction, ins_traits_json, motivation or "", mannerisms or "", ins_gender, ins_race, ins_app_json, status, time.time()))

def _load_raw_lorebook(session_id: int, conn: Any = None) -> list[dict[str, Any]]:
    """Canonical UoW-cached loader for all lorebook rows in `session_id` (ordered by updated_at)."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_lorebook", sid)
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: Any) -> list[dict[str, Any]]:
        rows = c.execute(
            "SELECT * FROM lorebook WHERE session_id=? ORDER BY updated_at",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, res, conn=c, copy_value=True)
        return res

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def _hydrate_lorebook_row(d_in: dict[str, Any]) -> dict[str, Any]:
    d = dict(d_in)
    traits_val = d.get("traits", "[]")
    if isinstance(traits_val, str):
        try:
            d["traits"] = json.loads(traits_val)
        except Exception:
            d["traits"] = []
    elif not isinstance(traits_val, list):
        d["traits"] = []
    try:
        d["appearance"] = json.loads(d.get("appearance_json") or "{}")
    except Exception:
        d["appearance"] = {}
    return d


def get_lorebook(session_id: int) -> dict:
    if session_id:
        hit, cached = uow_cache_get(("lorebook", int(session_id)))
        if hit:
            return uow_fast_copy(cached)
    rows = _load_raw_lorebook(session_id) if session_id else []
    grouped = {"person": [], "place": [], "faction": []}
    for r in rows:
        d = _hydrate_lorebook_row(r)
        grouped.setdefault(r.get("entity_type"), []).append(d)
    if session_id:
        uow_cache_set(("lorebook", int(session_id)), grouped, copy_value=True)
    return grouped


def get_lorebook_entity(session_id: int, name: str) -> dict | None:
    """Returns a specific lorebook entity by name (case-insensitive) for a session."""
    if not name or not session_id:
        return None
    clean_name = str(name).strip().lower()
    cache_key = ("lorebook_entity", int(session_id), clean_name)
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    rows = _load_raw_lorebook(session_id)
    matched = [
        r
        for r in rows
        if (nm_low := str(r.get("name") or "").lower()) == clean_name
        or clean_name in nm_low
        or clean_name.startswith(nm_low)
    ]
    if not matched:
        uow_cache_set(cache_key, None)
        return None
    best = max(matched, key=lambda r: int(r.get("id") or 0))
    d = _hydrate_lorebook_row(best)
    uow_cache_set(cache_key, d, copy_value=True)
    return d

def get_known_world_data(session_id: int) -> dict:
    """Batches fetching of lorebook, contacts, and factions
    in a single database connection pass for optimal prompt building performance."""
    from ..social import get_factions

    with get_conn() as conn:
        lore_rows = sorted(
            _load_raw_lorebook(session_id, conn=conn),
            key=lambda r: float(r.get("updated_at") or 0.0),
            reverse=True,
        )
        contact_rows = conn.execute(
            "SELECT * FROM contacts WHERE session_id=? ORDER BY updated_at DESC",
            (session_id,)
        ).fetchall()

    lore = {"place": [], "person": [], "faction": [], "world_lore": []}
    for d in lore_rows:
        d = dict(d)
        if d.get("traits"):
            try:
                d["traits"] = json.loads(d["traits"]) if isinstance(d["traits"], str) else d["traits"]
            except Exception:
                d["traits"] = []
        try:
            d["appearance"] = json.loads(d.get("appearance_json") or "{}")
        except Exception:
            d["appearance"] = {}
        etype = d.get("entity_type")
        if etype in lore:
            lore[etype].append(d)

    contacts = []
    import mechanics.characters.persona as persona
    for r in contact_rows:
        d = dict(r)
        try:
            d["basic_info"] = json.loads(d.get("basic_info_json") or "{}")
        except Exception:
            d["basic_info"] = {}
        try:
            raw_traits = json.loads(d.get("unlocked_traits_json") or "[]")
        except Exception:
            raw_traits = []
        try:
            raw_prefs = json.loads(d.get("preferences_json") or "[]")
        except Exception:
            raw_prefs = []

        clean_traits, clean_prefs = persona.split_traits_and_preferences(raw_traits, raw_prefs)
        d["unlocked_traits"] = clean_traits
        d["preferences"] = clean_prefs

        if d.get("basic_info") and isinstance(d["basic_info"], dict) and d["basic_info"].get("description"):
            d["basic_info"]["description"] = persona.sanitize_npc_description(d["basic_info"]["description"], d.get("appearance"))

        try:
            d["appearance"] = json.loads(d.get("appearance_json") or "{}")
        except Exception:
            d["appearance"] = {}
        contacts.append(d)

    factions = get_factions(session_id)

    return {
        "lore": lore,
        "contacts": contacts,
        "factions": factions,
    }

def save_session_location(
    session_id: int,
    location_id: str,
    zone_name: str,
    primary_name: str,
    sub_name: str,
    atmosphere: str = "",
    is_dynamic: int = 0,
    preferred_realm_id: str = "",
):
    """Upserts a discovered or seed location into the session map (world_nodes authoritative in Epoch 2)."""
    with UnitOfWork() as conn:
        epoch = get_session_schema_epoch(session_id)
        has_graph = bool(
            epoch >= 2
            and session_id
            and conn.execute(
                "SELECT 1 FROM world_nodes WHERE session_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
        )
        if has_graph:
            try:
                with savepoint(conn, "sp_sync_spatial"):
                    _sync_location_to_spatial_graph(
                        session_id,
                        location_id,
                        zone_name,
                        primary_name,
                        sub_name,
                        atmosphere=atmosphere,
                        is_dynamic=is_dynamic,
                        preferred_realm_id=preferred_realm_id,
                    )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as exc:
                log.warning(
                    "Spatial graph sync failed in save_session_location for session %s (%s): %s",
                    session_id,
                    location_id,
                    exc,
                )
            return True

        conn.execute(
            """INSERT INTO session_locations
               (session_id, location_id, zone_name, primary_name, sub_name, atmosphere, is_dynamic, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, location_id) DO UPDATE SET
               zone_name=excluded.zone_name,
               primary_name=excluded.primary_name,
               sub_name=excluded.sub_name,
               atmosphere=excluded.atmosphere,
               is_dynamic=excluded.is_dynamic""",
            (session_id, location_id, zone_name, primary_name, sub_name, atmosphere, is_dynamic, time.time())
        )
        try:
            with savepoint(conn, "sp_sync_spatial"):
                _sync_location_to_spatial_graph(
                    session_id, location_id, zone_name, primary_name, sub_name,
                    atmosphere=atmosphere, is_dynamic=is_dynamic,
                    preferred_realm_id=preferred_realm_id,
                )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as exc:
            log.warning(
                "Spatial graph sync failed in save_session_location for session %s (%s): %s",
                session_id,
                location_id,
                exc,
            )
    return True


def format_node_tiered_location(
    session_id: int,
    node_id: str,
    fallback_zone: str = "World Region",
    conn: Any = None,
    *,
    nodes_by_id: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Formats a world_nodes node_id into its canonical 'Zone ➔ Facility ➔ Room' string via the unified formatter."""
    if not session_id or not node_id:
        return ""
    if nodes_by_id is not None:
        node_map = nodes_by_id
    else:
        _, node_map = _get_session_world_nodes_ro(session_id, conn=conn)
        if not node_map:
            return ""
    if node_id not in node_map:
        return ""
    from mechanics.world.locations.realms import format_tiered_location_in_memory

    return format_tiered_location_in_memory(
        node_id,
        node_map,
        fallback_zone=fallback_zone,
        session_id=session_id,
    )


def _is_world_node_hidden_unrevealed(node: dict[str, Any] | None, state: dict[str, Any]) -> bool:
    if not isinstance(node, dict):
        return False
    is_hid = bool(node.get("is_hidden") == 1 or state.get("is_hidden"))
    if not is_hid:
        return False
    if state.get("discovered") is True and not state.get("is_hidden"):
        return False
    return True


def _is_unit_interior_hidden_local(
    unit_node: dict[str, Any],
    unit_state: dict[str, Any],
    *,
    current_node_id: str = "",
    current_day: int = 1,
    current_minute: int | None = None,
    owned_node_ids: set[str] | None = None,
    ancestor_of_current: set[str] | None = None,
) -> bool:
    """Pure DB-local unit fog check matching spec §4.4 `is_unit_interior_hidden` semantics."""
    role = str(unit_node.get("space_role") or unit_state.get("space_role") or "room").strip().lower()
    if role not in ("unit", "wing"):
        return False
    access_tier = str(unit_node.get("access_tier") or "").strip().lower()
    col_priv = str(unit_node.get("privacy_level") or "").strip().lower()
    state_priv = str(unit_state.get("privacy_level") or "").strip().lower()
    if access_tier != "private" and col_priv != "private" and state_priv != "private":
        return False
    unit_id = str(unit_node.get("node_id") or "")
    if not unit_id:
        return False
    if owned_node_ids and unit_id in owned_node_ids:
        return False
    if ancestor_of_current and unit_id in ancestor_of_current:
        return False
    if current_node_id and current_node_id == unit_id:
        return False
    is_rental_suite = (
        unit_id.lower() in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi")
        or bool(unit_state.get("suite_fee"))
    )
    if (
        (not is_rental_suite and (unit_state.get("discovered") is True or unit_state.get("visited") is True))
        or unit_state.get("is_player_owned") is True
        or unit_state.get("player_owned") is True
        or unit_state.get("owned_by_player") is True
        or unit_state.get("player_has_spare_key") is True
        or unit_state.get("spare_key_granted") is True
        or unit_state.get("has_spare_key") is True
        or unit_state.get("unlocked_permanent") is True
        or unit_state.get("is_unlocked") is True
        or unit_state.get("unlocked") is True
        or unit_state.get("invited") is True
        or unit_state.get("npc_invited") is True
        or unit_state.get("player_invited") is True
    ):
        return False
    cur_d = max(1, int(current_day or 1))
    try:
        unlocked_until = int(unit_state.get("unlocked_until_day") or 0)
    except (TypeError, ValueError):
        unlocked_until = 0
    if unlocked_until > 0 and unlocked_until >= cur_d:
        return False
    try:
        suite_paid_day = int(unit_state.get("suite_paid_day") or 0)
    except (TypeError, ValueError):
        suite_paid_day = 0
    if suite_paid_day > 0:
        if suite_paid_day >= cur_d:
            return False
        if current_minute is not None:
            try:
                safe_min = int(current_minute) % 1440
            except (TypeError, ValueError):
                safe_min = -1
            if safe_min >= 0 and suite_paid_day + 1 == cur_d and safe_min < 720:
                return False
    return True


def _synthesize_session_locations_from_world_nodes(
    session_id: int,
    nodes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Synthesizes canonical 3-tier location dicts directly from world_nodes for Epoch-2 & fallback callers."""
    if not nodes:
        return []
    from mechanics.world.locations.hierarchy import resolve_default_sublocation
    from mechanics.world.locations.realms import (
        get_node_hierarchy_roles_in_memory,
        parse_node_state_json,
    )

    node_map = {str(n["node_id"]): n for n in nodes if isinstance(n, dict) and n.get("node_id")}
    state_map = {nid: parse_node_state_json(n) for nid, n in node_map.items()}

    hidden_realms = {
        nid
        for nid, n in node_map.items()
        if str(n.get("node_type") or "").upper() == "REALM"
        and _is_world_node_hidden_unrevealed(n, state_map.get(nid, {}))
    }
    hidden_zones = {
        nid
        for nid, n in node_map.items()
        if str(n.get("node_type") or "").upper() == "ZONE"
        and _is_world_node_hidden_unrevealed(n, state_map.get(nid, {}))
    }

    has_private_container = False
    for nid, n in node_map.items():
        if str(n.get("node_type") or "").upper() != "ROOM":
            continue
        n_st = state_map.get(nid, {})
        role = str(n.get("space_role") or n_st.get("space_role") or "room").strip().lower()
        if role in ("unit", "wing") and (
            str(n.get("access_tier") or "").strip().lower() == "private"
            or str(n.get("privacy_level") or "").strip().lower() == "private"
            or str(n_st.get("privacy_level") or "").strip().lower() == "private"
        ):
            has_private_container = True
            break

    current_node_id = ""
    current_day = 1
    current_minute: int | None = None
    owned_node_ids: set[str] = set()
    ancestor_of_current: set[str] = set()
    if has_private_container and session_id:
        with get_conn() as conn:
            s_row = conn.execute(
                "SELECT current_node_id, current_day, current_minute FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if s_row:
                current_node_id = str(s_row["current_node_id"] or "").strip()
                current_day = max(1, int(s_row["current_day"] or 1))
                current_minute = (
                    int(s_row["current_minute"]) if s_row["current_minute"] is not None else None
                )
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='player_properties' LIMIT 1"
            ).fetchone():
                pp_rows = conn.execute(
                    "SELECT facility_node_id FROM player_properties WHERE session_id = ?",
                    (session_id,),
                ).fetchall()
                owned_node_ids = {
                    str(r["facility_node_id"] or "").strip()
                    for r in pp_rows
                    if r["facility_node_id"]
                }
        cur_ptr = current_node_id
        seen_anc: set[str] = set()
        while cur_ptr and cur_ptr not in seen_anc:
            seen_anc.add(cur_ptr)
            cur_obj = node_map.get(cur_ptr)
            if not cur_obj:
                break
            pid = str(cur_obj.get("parent_id") or "").strip()
            if pid:
                ancestor_of_current.add(pid)
            cur_ptr = pid

    hidden_unit_ids: set[str] = set()
    if has_private_container:
        for nid, n in node_map.items():
            if str(n.get("node_type") or "").upper() != "ROOM":
                continue
            if _is_unit_interior_hidden_local(
                n,
                state_map.get(nid, {}),
                current_node_id=current_node_id,
                current_day=current_day,
                current_minute=current_minute,
                owned_node_ids=owned_node_ids,
                ancestor_of_current=ancestor_of_current,
            ):
                hidden_unit_ids.add(nid)

    synthesized: list[dict[str, Any]] = []
    facilities_with_rooms: set[str] = set()

    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("node_id") or "")
        if not nid or str(n.get("node_type") or "").upper() != "ROOM":
            continue
        n_state = state_map.get(nid, {})
        if _is_world_node_hidden_unrevealed(n, n_state):
            continue

        if hidden_unit_ids:
            is_inside_hidden_unit = False
            ptr = str(n.get("parent_id") or "").strip()
            seen_u: set[str] = {nid}
            while ptr and ptr not in seen_u:
                seen_u.add(ptr)
                if ptr in hidden_unit_ids:
                    is_inside_hidden_unit = True
                    break
                p_obj = node_map.get(ptr)
                if not p_obj or str(p_obj.get("node_type") or "").upper() != "ROOM":
                    break
                ptr = str(p_obj.get("parent_id") or "").strip()
            if is_inside_hidden_unit:
                continue

        roles = get_node_hierarchy_roles_in_memory(nid, node_map)
        realm = roles.get("realm")
        zone = roles.get("zone")
        fac = roles.get("facility")

        realm_id = str((realm or {}).get("node_id") or "")
        zone_id = str((zone or {}).get("node_id") or "")
        fac_id = str((fac or {}).get("node_id") or "")
        if realm_id in hidden_realms or zone_id in hidden_zones:
            continue
        if fac_id:
            fac_state = state_map.get(fac_id, {})
            if _is_world_node_hidden_unrevealed(fac, fac_state) and not fac_state.get("mundane_name"):
                continue
            facilities_with_rooms.add(fac_id)

        z_name = str((zone or {}).get("name") or (realm or {}).get("name") or (fac or {}).get("name") or "World Region")
        p_name = str((fac or {}).get("name") or (realm or {}).get("name") or n.get("name") or nid)
        s_name = str(n.get("name") or "").strip()
        if not s_name or s_name.lower() == "main area":
            s_name = resolve_default_sublocation(p_name, z_name, session_id=session_id, nodes_by_id=node_map)
        atm = str(
            n.get("atmosphere")
            or ((fac or {}).get("atmosphere") if fac else "")
            or ((zone or {}).get("atmosphere") if zone else "")
            or ""
        )
        synthesized.append({
            "location_id": nid,
            "zone_name": z_name,
            "primary_name": p_name,
            "sub_name": s_name,
            "atmosphere": atm,
            "is_dynamic": int(n.get("is_dynamic") or 0),
        })

    # Include visible roomless FACILITIES as fallback entries so standalone facilities remain addressable
    for n in nodes:
        if not isinstance(n, dict):
            continue
        fac_id = str(n.get("node_id") or "")
        if not fac_id or fac_id in facilities_with_rooms or str(n.get("node_type") or "").upper() != "FACILITY":
            continue
        fac_state = state_map.get(fac_id, {})
        if _is_world_node_hidden_unrevealed(n, fac_state) and not fac_state.get("mundane_name"):
            continue
        roles = get_node_hierarchy_roles_in_memory(fac_id, node_map)
        realm = roles.get("realm")
        zone = roles.get("zone")
        if str((realm or {}).get("node_id") or "") in hidden_realms or str((zone or {}).get("node_id") or "") in hidden_zones:
            continue
        z_name = str((zone or {}).get("name") or (realm or {}).get("name") or "World Region")
        p_name = str(n.get("name") or fac_id)
        s_name = resolve_default_sublocation(p_name, z_name, session_id=session_id, nodes_by_id=node_map)
        synthesized.append({
            "location_id": fac_id,
            "zone_name": z_name,
            "primary_name": p_name,
            "sub_name": s_name,
            "atmosphere": str(n.get("atmosphere") or ((zone or {}).get("atmosphere") if zone else "") or ""),
            "is_dynamic": int(n.get("is_dynamic") or 0),
        })

    return synthesized


def get_session_locations(session_id: int) -> list[dict]:
    """Retrieve all locations registered for a session (authoritative world_nodes in Epoch 2, session_locations fallback in Epoch 1)."""
    if session_id:
        hit, cached = uow_cache_get(("session_locations", int(session_id)))
        if hit:
            return [dict(loc) for loc in cached]
    result: list[dict]
    epoch = get_session_schema_epoch(session_id)
    if epoch >= 2:
        nodes = get_session_world_nodes(session_id)
        if nodes:
            synthesized = _synthesize_session_locations_from_world_nodes(session_id, nodes)
            if synthesized:
                if session_id:
                    uow_cache_set(("session_locations", int(session_id)), [dict(loc) for loc in synthesized])
                return synthesized

    with get_conn() as conn:
        rows = conn.execute(
            "SELECT location_id, zone_name, primary_name, sub_name, atmosphere, is_dynamic FROM session_locations WHERE session_id = ? ORDER BY id ASC",
            (session_id,)
        ).fetchall()
        if rows:
            result = [dict(r) for r in rows]
            if session_id:
                uow_cache_set(("session_locations", int(session_id)), [dict(loc) for loc in result])
            return result

    # Fallback: synthesize 3-tier location records directly from world_nodes
    nodes = get_session_world_nodes(session_id)
    result = _synthesize_session_locations_from_world_nodes(session_id, nodes)
    if session_id:
        uow_cache_set(("session_locations", int(session_id)), [dict(loc) for loc in result])
    return result


# =========================================================================
# Spatial Graph (world_nodes and world_edges) CRUD Operations
# =========================================================================

def save_world_node(
    session_id: int,
    node_id: str,
    parent_id: str | None,
    name: str,
    node_type: str,
    category: str = "academic",
    privacy_level: str = "public",
    is_enclosed: int = 1,
    is_transit_hub: int = 0,
    access_tier: str = "open",
    curfew_start_min: int | None = None,
    curfew_end_min: int | None = None,
    atmosphere: str = "",
    is_dynamic: int = 0,
    state_json: str | dict | None = None,
    space_role: str | None = None,
    created_turn: int | None = None,
) -> bool:
    """Upserts a spatial graph node into world_nodes, preserving state_json, space_role, and created_turn if not provided."""
    s_json_val = json.dumps(state_json) if isinstance(state_json, dict) else state_json
    exp_space_role = 1 if space_role is not None else 0
    ins_space_role = (str(space_role).strip().lower() or "room") if space_role is not None else "room"
    exp_created_turn = 1 if created_turn is not None else 0
    ins_created_turn = int(created_turn) if created_turn is not None else 0
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO world_nodes
               (session_id, node_id, parent_id, name, node_type, category, privacy_level,
                is_enclosed, is_transit_hub, access_tier, curfew_start_min, curfew_end_min,
                atmosphere, is_dynamic, state_json, created_at, space_role, created_turn)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_id, node_id) DO UPDATE SET
               parent_id=excluded.parent_id,
               name=excluded.name,
               node_type=excluded.node_type,
               category=excluded.category,
               privacy_level=excluded.privacy_level,
               is_enclosed=excluded.is_enclosed,
               is_transit_hub=excluded.is_transit_hub,
               access_tier=excluded.access_tier,
               curfew_start_min=excluded.curfew_start_min,
               curfew_end_min=excluded.curfew_end_min,
               atmosphere=excluded.atmosphere,
               is_dynamic=excluded.is_dynamic,
               state_json=CASE WHEN excluded.state_json IS NOT NULL THEN excluded.state_json ELSE COALESCE(world_nodes.state_json, '{}') END,
               space_role=CASE WHEN ? THEN excluded.space_role ELSE COALESCE(NULLIF(world_nodes.space_role, ''), 'room') END,
               created_turn=CASE WHEN ? THEN excluded.created_turn ELSE COALESCE(world_nodes.created_turn, 0) END""",
            (
                session_id, node_id, parent_id, name, node_type, category, privacy_level,
                is_enclosed, is_transit_hub, access_tier, curfew_start_min, curfew_end_min,
                atmosphere, is_dynamic, s_json_val, time.time(), ins_space_role, ins_created_turn,
                exp_space_role, exp_created_turn,
            )
        )
    return True


_SCHOOL_CLUB_NODE_ID_FALLBACKS: dict[str, tuple[str, ...]] = {
    "loc_sports_club_facility": ("loc_school_athletics", "bld_school_athletics"),
    "sub_student_council": ("loc_student_council",),
    "loc_auditorium": ("loc_auditorium_stage",),
    "sub_old_storage_3b": ("loc_old_storage_3b",),
    "sub_occult_clubroom": ("loc_old_storage_3b",),
    "sub_custodian_boiler_locker": ("loc_delinquent_boiler_den",),
    "sub_gym_foyer": ("loc_athletics_foyer",),
    "sub_gym_court": ("loc_gymnasium",),
}


def _resolve_school_fallback_row(conn, session_id: int, node_id: str, select_cols: str = "*"):
    candidates = _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(str(node_id or "").lower())
    if not candidates:
        return None, ""
    for cand in candidates:
        row = conn.execute(
            f"SELECT {select_cols} FROM world_nodes WHERE session_id = ? AND node_id = ?",
            (session_id, cand),
        ).fetchone()
        if row:
            return row, cand
    return None, ""


def _lookup_world_node_in_map(nodes_by_id: dict[str, dict], node_id: str) -> dict | None:
    hit = nodes_by_id.get(node_id)
    if hit is not None:
        return dict(hit)
    alias = _LEGACY_NODE_ID_ALIASES.get(node_id)
    if alias and alias in nodes_by_id:
        return dict(nodes_by_id[alias])
    for cand in _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(str(node_id or "").lower(), ()):
        if cand in nodes_by_id:
            return dict(nodes_by_id[cand])
    return None


def get_world_node(session_id: int, node_id: str, conn: Any = None) -> dict | None:
    """Retrieves a single world_node row by node_id."""
    if not node_id:
        return None
    sid = int(session_id or 0)
    if is_in_uow() or conn is None:
        hit, nodes_by_id = uow_cache_get(("world_nodes_by_id", sid), conn=conn)
        if hit:
            return _lookup_world_node_in_map(nodes_by_id, node_id)
        if is_in_uow():
            _nodes_ro, by_id_ro = _get_session_world_nodes_ro(sid, conn=conn)
            return _lookup_world_node_in_map(by_id_ro, node_id)
    ctx = nullcontext(conn) if conn is not None else get_conn()
    with ctx as c:
        row = c.execute(
            "SELECT * FROM world_nodes WHERE session_id = ? AND node_id = ?",
            (session_id, node_id)
        ).fetchone()
        if not row and node_id in _LEGACY_NODE_ID_ALIASES:
            row = c.execute(
                "SELECT * FROM world_nodes WHERE session_id = ? AND node_id = ?",
                (session_id, _LEGACY_NODE_ID_ALIASES[node_id])
            ).fetchone()
        if not row:
            row, _ = _resolve_school_fallback_row(c, session_id, node_id, select_cols="*")
        return dict(row) if row else None


def get_world_node_state(session_id: int, node_id: str) -> dict:
    """Retrieves state_json for a node as a dict (default {})."""
    if not session_id or not node_id:
        return {}
    if is_in_uow():
        hit_map, _ = uow_cache_get(("world_nodes_by_id", int(session_id)))
        if hit_map:
            node = get_world_node(session_id, node_id)
            raw_st = node.get("state_json") if node else None
            if not raw_st:
                return {}
            try:
                return json.loads(raw_st) if isinstance(raw_st, str) else uow_fast_copy(dict(raw_st))
            except Exception:
                return {}
    with get_conn() as conn:
        row = conn.execute(
            "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
            (session_id, node_id)
        ).fetchone()
        if not row and node_id in _LEGACY_NODE_ID_ALIASES:
            row = conn.execute(
                "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
                (session_id, _LEGACY_NODE_ID_ALIASES[node_id])
            ).fetchone()
        if not row:
            row, _ = _resolve_school_fallback_row(conn, session_id, node_id, select_cols="state_json")
        if not row or not row["state_json"]:
            return {}
        try:
            return json.loads(row["state_json"]) if isinstance(row["state_json"], str) else dict(row["state_json"])
        except Exception:
            return {}


def update_world_node_state(session_id: int, node_id: str, updates: dict) -> dict:
    """Merges updates into state_json for a node and returns the updated state dict."""
    if not session_id or not node_id:
        return {}
    with UnitOfWork() as conn:
        target_id = node_id
        row = conn.execute(
            "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
            (session_id, node_id),
        ).fetchone()
        if row is None and node_id in _LEGACY_NODE_ID_ALIASES:
            target_id = _LEGACY_NODE_ID_ALIASES[node_id]
            row = conn.execute(
                "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
                (session_id, target_id),
            ).fetchone()
        elif row is None:
            fb_row, fb_id = _resolve_school_fallback_row(conn, session_id, node_id, select_cols="state_json")
            if fb_row and fb_id:
                target_id = fb_id
                row = fb_row
        cur_state: dict = {}
        if row and row["state_json"]:
            try:
                cur_state = json.loads(row["state_json"]) if isinstance(row["state_json"], str) else dict(row["state_json"])
            except Exception:
                cur_state = {}
        cur_state.update(updates or {})
        conn.execute(
            "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
            (json.dumps(cur_state), session_id, target_id),
        )
    return cur_state


def get_world_node_props_state(session_id: int, node_id: str) -> dict[str, dict]:
    """Retrieves sparse props_state dictionary for a node from world_nodes.state_json."""
    st = get_world_node_state(session_id, node_id)
    props_st = st.get("props_state")
    if isinstance(props_st, dict):
        return props_st
    return {}


def update_world_node_prop_delta(session_id: int, node_id: str, prop_name: str, delta: dict) -> dict:
    """Merges a delta into props_state for a prop in world_nodes.state_json.
    Normalizes prop key via _slugify to prevent casing and whitespace desynchronization.
    """
    if not session_id or not node_id or not prop_name:
        return {}
    from mechanics.world.locations.seeds import slugify_location
    prop_key = slugify_location(prop_name)
    with UnitOfWork():
        cur_state = get_world_node_state(session_id, node_id)
        props_state = dict(cur_state.get("props_state") or {})
        prop_cur = dict(props_state.get(prop_key) or {})
        prop_cur.update(delta or {})
        props_state[prop_key] = prop_cur
        cur_state["props_state"] = props_state
        update_world_node_state(session_id, node_id, cur_state)
    return prop_cur


def get_session_schema_epoch(session_id: int) -> int:
    """Returns the schema_epoch for a session.
    If the session exists in DB and has schema_epoch set, returns it.
    If no session row exists (e.g. synthetic test session), defaults to 2 (current epoch).
    """
    if not session_id:
        return 2
    sid = int(session_id)
    hit, cached = uow_cache_get(("session_schema_epoch", sid))
    if hit:
        return cached
    epoch_val = 2
    with get_conn() as conn:
        row = conn.execute("SELECT schema_epoch FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row is not None:
            epoch_val = int(row["schema_epoch"] or 1)
    uow_cache_set(("session_schema_epoch", sid), epoch_val)
    return epoch_val


def set_session_schema_epoch(session_id: int, epoch: int = 2) -> None:
    """Sets schema_epoch for a session."""
    if not session_id:
        return
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET schema_epoch = ? WHERE id = ?", (epoch, session_id))


def _get_session_world_nodes_ro(session_id: int, conn: Any = None) -> tuple[list[dict], dict[str, dict]]:
    """Returns cached read-only references `(nodes_list, nodes_by_id)` within active UoW. Callers MUST NOT mutate."""
    sid = int(session_id or 0)
    hit_n, cached_n = uow_cache_get(("world_nodes", sid), conn=conn)
    hit_m, cached_m = uow_cache_get(("world_nodes_by_id", sid), conn=conn)
    if hit_n and hit_m and isinstance(cached_n, list) and isinstance(cached_m, dict):
        return cached_n, cached_m
    ctx = nullcontext(conn) if conn is not None else get_conn()
    with ctx as c:
        rows = c.execute(
            "SELECT * FROM world_nodes WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
        nodes = [dict(r) for r in rows]
        by_id = {str(n["node_id"]): n for n in nodes if n.get("node_id")}
        uow_cache_set(("world_nodes", sid), nodes, conn=c)
        uow_cache_set(("world_nodes_by_id", sid), by_id, conn=c)
        return nodes, by_id


def get_session_world_nodes(session_id: int, conn: Any = None) -> list[dict]:
    """Retrieves all spatial graph nodes for a session ordered by hierarchy."""
    nodes_ro, _ = _get_session_world_nodes_ro(session_id, conn=conn)
    return [dict(n) for n in nodes_ro]


_VALID_SOUND_TRANSMISSIONS: frozenset[str] = frozenset({"open", "muffled", "blocked"})
_BLOCKED_PROPAGATION_EDGE_TYPES: frozenset[str] = frozenset({
    "portal", "planar_portal", "dimensional_rift", "ftl_jump", "shuttle_route",
    "leyline_spirit_passage", "transit_hub", "transit", "cross_zone",
    "soundproof", "soundproof_door", "airlock", "blast_door",
})
_OPEN_SIGHTLINE_EDGE_TYPES: frozenset[str] = frozenset({
    "archway", "courtyard", "pathway", "glass_partition", "glass", "open_arch",
})
_OPEN_BLIND_EDGE_TYPES: frozenset[str] = frozenset({
    "hallway", "internal", "stairs", "stairwell", "corridor", "alcove_threshold",
})


def infer_edge_propagation_defaults(edge_type: str | None) -> tuple[str, int]:
    """Derives canonical `(sound_transmission, has_sightline)` defaults from `edge_type`."""
    et = str(edge_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    if (
        et in _BLOCKED_PROPAGATION_EDGE_TYPES
        or any(tok in et for tok in ("portal", "rift", "soundproof", "leyline", "transit_hub"))
    ):
        return ("blocked", 0)
    if et in _OPEN_SIGHTLINE_EDGE_TYPES:
        return ("open", 1)
    if et in _OPEN_BLIND_EDGE_TYPES:
        return ("open", 0)
    return ("muffled", 0)


_EDGE_CONFLICT_UPDATE_SQL = """ON CONFLICT(session_id, from_node_id, to_node_id) DO UPDATE SET
               travel_minutes=excluded.travel_minutes,
               edge_type=excluded.edge_type,
               is_bidirectional=excluded.is_bidirectional,
               is_locked=excluded.is_locked,
               lock_key_item=excluded.lock_key_item,
               skill_check_type=excluded.skill_check_type,
               skill_check_dc=excluded.skill_check_dc,
               sound_transmission = CASE
                   WHEN ? THEN excluded.sound_transmission
                   WHEN LOWER(REPLACE(REPLACE(TRIM(COALESCE(excluded.edge_type, '')), '-', '_'), ' ', '_')) != LOWER(REPLACE(REPLACE(TRIM(COALESCE(world_edges.edge_type, '')), '-', '_'), ' ', '_'))
                       THEN excluded.sound_transmission
                   WHEN world_edges.sound_transmission IS NULL OR TRIM(world_edges.sound_transmission) = ''
                       THEN excluded.sound_transmission
                   ELSE world_edges.sound_transmission
               END,
               has_sightline = CASE
                   WHEN ? THEN excluded.has_sightline
                   WHEN LOWER(REPLACE(REPLACE(TRIM(COALESCE(excluded.edge_type, '')), '-', '_'), ' ', '_')) != LOWER(REPLACE(REPLACE(TRIM(COALESCE(world_edges.edge_type, '')), '-', '_'), ' ', '_'))
                       THEN excluded.has_sightline
                   WHEN world_edges.has_sightline IS NULL
                       THEN excluded.has_sightline
                   ELSE world_edges.has_sightline
               END"""


def _parse_sightline_flag(has_sightline: int | bool | str | None) -> int | None:
    """Parses explicit sightline bool/int/str token or returns `None` when omitted/invalid."""
    if has_sightline is None or (isinstance(has_sightline, str) and not has_sightline.strip()):
        return None
    if isinstance(has_sightline, bool):
        return 1 if has_sightline else 0
    if isinstance(has_sightline, str):
        tok = has_sightline.strip().lower()
        if tok in ("none", "null", "n/a", "undefined"):
            return None
        if tok in ("0", "false", "no", "off", "n"):
            return 0
        if tok in ("1", "true", "yes", "on", "y"):
            return 1
        try:
            return 1 if int(tok) != 0 else 0
        except (TypeError, ValueError):
            return None
    try:
        return 1 if int(has_sightline) != 0 else 0
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_edge_propagation(
    edge_type: str | None,
    sound_transmission: str | None = None,
    has_sightline: int | bool | None = None,
) -> tuple[str, int]:
    """Normalizes `(sound_transmission, has_sightline)` with `edge_type` defaults when omitted."""
    def_sound, def_sight = infer_edge_propagation_defaults(edge_type)
    raw_sound = str(sound_transmission or "").strip().lower()
    eff_sound = raw_sound if raw_sound in _VALID_SOUND_TRANSMISSIONS else def_sound
    parsed_sight = _parse_sightline_flag(has_sightline)
    eff_sight = def_sight if parsed_sight is None else parsed_sight
    return (eff_sound, eff_sight)


def _propagation_override_flags(
    sound_transmission: str | None,
    has_sightline: int | bool | None,
) -> tuple[int, int]:
    """Returns `(explicit_sound, explicit_sight)` flags for conflict-preserving edge upserts."""
    raw_sound = str(sound_transmission or "").strip().lower()
    exp_sound = 1 if raw_sound in _VALID_SOUND_TRANSMISSIONS else 0
    exp_sight = 1 if _parse_sightline_flag(has_sightline) is not None else 0
    return (exp_sound, exp_sight)


def save_world_edge(
    session_id: int,
    from_node_id: str,
    to_node_id: str,
    travel_minutes: int = 2,
    edge_type: str = "hallway",
    is_bidirectional: int = 1,
    is_locked: int = 0,
    lock_key_item: str = "",
    skill_check_type: str = "",
    skill_check_dc: int = 0,
    sound_transmission: str | None = None,
    has_sightline: int | bool | None = None,
) -> bool:
    """Upserts a directional navigation edge between two nodes."""
    eff_sound, eff_sight = normalize_edge_propagation(edge_type, sound_transmission, has_sightline)
    exp_sound, exp_sight = _propagation_override_flags(sound_transmission, has_sightline)
    upsert_sql = (
        "INSERT INTO world_edges "
        "(session_id, from_node_id, to_node_id, travel_minutes, edge_type, "
        "is_bidirectional, is_locked, lock_key_item, skill_check_type, skill_check_dc, "
        "created_at, sound_transmission, has_sightline) "
        f"VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) {_EDGE_CONFLICT_UPDATE_SQL}"
    )
    with get_conn() as conn:
        now = time.time()
        conn.execute(
            upsert_sql,
            (
                session_id, from_node_id, to_node_id, travel_minutes, edge_type,
                is_bidirectional, is_locked, lock_key_item, skill_check_type, skill_check_dc,
                now, eff_sound, eff_sight, exp_sound, exp_sight,
            ),
        )
        if is_bidirectional and from_node_id != to_node_id:
            conn.execute(
                upsert_sql,
                (
                    session_id, to_node_id, from_node_id, travel_minutes, edge_type,
                    is_bidirectional, is_locked, lock_key_item, skill_check_type, skill_check_dc,
                    now, eff_sound, eff_sight, exp_sound, exp_sight,
                ),
            )
    return True


def _sync_location_to_spatial_graph(
    session_id: int,
    location_id: str,
    zone_name: str,
    primary_name: str,
    sub_name: str,
    atmosphere: str = "",
    is_dynamic: int = 0,
    preferred_realm_id: str = "",
):
    """Ensures a location saved to session_locations also exists in world_nodes and world_edges (scoped to realm)."""
    if not session_id or not zone_name or not primary_name:
        return
    existing_nodes = get_session_world_nodes(session_id)
    if not existing_nodes and not is_dynamic:
        # Initial bulk seed will seed the full graph
        return

    from mechanics.world.locations.seeds import slugify_location as _slugify
    from mechanics.world.locations.graph_seeder import (
        infer_node_category, infer_node_privacy,
        infer_is_enclosed, infer_is_transit_hub, infer_access_tier,
        infer_curfew_window
    )
    from mechanics.world.locations.realms import (
        get_node_realm_id_in_memory,
        get_primary_realm_in_memory,
    )

    nodes_by_id = {n["node_id"]: n for n in existing_nodes if n.get("node_id")}
    if location_id and str(location_id) in nodes_by_id:
        return
    eff_realm_id = str(preferred_realm_id or "").strip()
    has_realm_nodes = any(str(n.get("node_type") or "").upper() == "REALM" for n in existing_nodes)
    if not is_dynamic and eff_realm_id and has_realm_nodes and eff_realm_id not in nodes_by_id:
        return
    if not eff_realm_id:
        sess_row = db.get_session_meta(session_id)
        curr_nid = str((sess_row or {}).get("current_node_id") or "").strip()
        if curr_nid and curr_nid in nodes_by_id:
            eff_realm_id = get_node_realm_id_in_memory(curr_nid, nodes_by_id)
    if not eff_realm_id:
        prim_r = get_primary_realm_in_memory(nodes_by_id)
        eff_realm_id = str(prim_r["node_id"]) if prim_r else ""

    def _in_eff_realm(n: dict) -> bool:
        if not eff_realm_id:
            return True
        return get_node_realm_id_in_memory(n["node_id"], nodes_by_id) == eff_realm_id

    realm_nodes = [n for n in existing_nodes if _in_eff_realm(n)]

    z_id = next((n["node_id"] for n in realm_nodes if n["node_type"] == "ZONE" and n["name"].lower() == zone_name.lower()), None)
    if not z_id:
        # Check if zone_name actually names a compact REALM itself
        matching_realm = next((n for n in existing_nodes if n["node_type"] == "REALM" and n["name"].lower() == zone_name.lower()), None)
        if matching_realm and (not eff_realm_id or matching_realm["node_id"] == eff_realm_id):
            z_id = matching_realm["node_id"]
    if not z_id:
        z_id = f"zone_dyn_{_slugify(zone_name)}"
        if z_id in nodes_by_id and not _in_eff_realm(nodes_by_id[z_id]) and eff_realm_id:
            z_id = f"zone_dyn_{_slugify(eff_realm_id)}_{_slugify(zone_name)}"
        z_cat = infer_node_category(z_id, "", zone_name)
        z_acc = infer_access_tier("ZONE", z_id, z_id, zone_name, z_cat)
        z_cs, z_ce = infer_curfew_window("ZONE", z_id, z_id, zone_name, z_cat)
        save_world_node(
            session_id=session_id, node_id=z_id, parent_id=eff_realm_id or None, name=zone_name,
            node_type="ZONE", category=z_cat,
            privacy_level="public", is_enclosed=0, is_transit_hub=1,
            access_tier=z_acc, curfew_start_min=z_cs, curfew_end_min=z_ce,
            atmosphere=atmosphere, is_dynamic=is_dynamic
        )
        nodes_by_id[z_id] = {"node_id": z_id, "parent_id": eff_realm_id or None, "node_type": "ZONE", "name": zone_name}

    p_id = next((n["node_id"] for n in realm_nodes if n["node_type"] == "FACILITY" and n["name"].lower() == primary_name.lower()), None)
    if not p_id:
        p_id = f"loc_dyn_{_slugify(zone_name)}_{_slugify(primary_name)}"
        if p_id in nodes_by_id and not _in_eff_realm(nodes_by_id[p_id]) and eff_realm_id:
            p_id = f"loc_dyn_{_slugify(eff_realm_id)}_{_slugify(zone_name)}_{_slugify(primary_name)}"
        cat = infer_node_category(z_id, p_id, primary_name)
        p_acc = infer_access_tier("FACILITY", z_id, p_id, primary_name, cat)
        p_cs, p_ce = infer_curfew_window("FACILITY", z_id, p_id, primary_name, cat)
        save_world_node(
            session_id=session_id, node_id=p_id, parent_id=z_id, name=primary_name,
            node_type="FACILITY", category=cat,
            privacy_level=infer_node_privacy("FACILITY", p_id, primary_name),
            is_enclosed=infer_is_enclosed("FACILITY", p_id, primary_name),
            is_transit_hub=infer_is_transit_hub("FACILITY", z_id, p_id, primary_name),
            access_tier=p_acc, curfew_start_min=p_cs, curfew_end_min=p_ce,
            atmosphere=atmosphere, is_dynamic=is_dynamic
        )
        # Link to sibling facilities in the same zone (5 mins) or same-realm hub (15 mins across zones)
        same_zone_facs = [n["node_id"] for n in realm_nodes if n["node_type"] == "FACILITY" and n.get("parent_id") == z_id and n["node_id"] != p_id]
        for sf_id in same_zone_facs[:3]:
            save_world_edge(session_id, p_id, sf_id, travel_minutes=5, edge_type="pathway", is_bidirectional=1)
        if not same_zone_facs:
            any_hub = next((n["node_id"] for n in realm_nodes if n["node_type"] == "FACILITY" and n.get("is_transit_hub")), None)
            if any_hub and any_hub != p_id:
                save_world_edge(session_id, p_id, any_hub, travel_minutes=15, edge_type="Cross-Zone", is_bidirectional=1)

    from mechanics.world.locations.hierarchy import resolve_default_sublocation
    s_clean = (sub_name or "").strip()
    if not s_clean or s_clean.lower() == "main area":
        s_clean = resolve_default_sublocation(primary_name, zone_name, session_id=session_id)
    r_id = next((n["node_id"] for n in realm_nodes if n["node_type"] == "ROOM" and n.get("parent_id") == p_id and n["name"].lower() == s_clean.lower()), None)
    if not r_id:
        r_id = location_id if str(location_id).startswith("sub_") else f"sub_dyn_{_slugify(primary_name)}_{_slugify(s_clean)}"
        if r_id in nodes_by_id and not _in_eff_realm(nodes_by_id[r_id]) and eff_realm_id:
            r_id = f"sub_dyn_{_slugify(eff_realm_id)}_{_slugify(primary_name)}_{_slugify(s_clean)}"
        cat = infer_node_category(z_id, p_id, primary_name)
        r_acc = infer_access_tier("ROOM", z_id, r_id, s_clean, cat)
        r_cs, r_ce = infer_curfew_window("ROOM", z_id, r_id, s_clean, cat)
        save_world_node(
            session_id=session_id, node_id=r_id, parent_id=p_id, name=s_clean,
            node_type="ROOM", category=cat,
            privacy_level=infer_node_privacy("ROOM", r_id, s_clean),
            is_enclosed=infer_is_enclosed("ROOM", r_id, s_clean),
            is_transit_hub=0, access_tier=r_acc, curfew_start_min=r_cs, curfew_end_min=r_ce,
            atmosphere=atmosphere, is_dynamic=is_dynamic
        )
        save_world_edge(session_id, p_id, r_id, travel_minutes=1, edge_type="internal", is_bidirectional=1)
        sibling_rooms = [n["node_id"] for n in realm_nodes if n["node_type"] == "ROOM" and n.get("parent_id") == p_id and n["node_id"] != r_id]
        for sr_id in sibling_rooms:
            save_world_edge(session_id, r_id, sr_id, travel_minutes=1, edge_type="internal", is_bidirectional=1)


def get_outgoing_edges(session_id: int, from_node_id: str, include_parent_pathways: bool = True) -> list[dict]:
    """Retrieves all traversable outgoing edges from a specific node, optionally inheriting parent pathways."""
    if not from_node_id:
        return []
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT e.*, n.name as to_node_name, n.node_type as to_node_type,
                      n.category as to_category, n.is_transit_hub as to_is_transit_hub
               FROM world_edges e
               JOIN world_nodes n ON e.session_id = n.session_id AND e.to_node_id = n.node_id
               WHERE e.session_id = ? AND e.from_node_id = ?
               ORDER BY e.travel_minutes ASC""",
            (session_id, from_node_id)
        ).fetchall()
        if not rows and from_node_id in _LEGACY_NODE_ID_ALIASES:
            from_node_id = _LEGACY_NODE_ID_ALIASES[from_node_id]
            rows = conn.execute(
                """SELECT e.*, n.name as to_node_name, n.node_type as to_node_type,
                          n.category as to_category, n.is_transit_hub as to_is_transit_hub
                   FROM world_edges e
                   JOIN world_nodes n ON e.session_id = n.session_id AND e.to_node_id = n.node_id
                   WHERE e.session_id = ? AND e.from_node_id = ?
                   ORDER BY e.travel_minutes ASC""",
                (session_id, from_node_id)
            ).fetchall()
        edges = []
        for r in rows:
            ed = dict(r)
            eff_s, eff_v = normalize_edge_propagation(
                ed.get("edge_type"),
                ed.get("sound_transmission"),
                ed.get("has_sightline"),
            )
            ed["sound_transmission"] = eff_s
            ed["has_sightline"] = eff_v
            edges.append(ed)

    if include_parent_pathways:
        curr_node = get_world_node(session_id, from_node_id)
        if curr_node and curr_node.get("node_type") == "ROOM" and curr_node.get("parent_id"):
            parent_id = curr_node["parent_id"]
            parent_node = get_world_node(session_id, parent_id)
            if parent_node and str(parent_node.get("node_type") or "").upper() == "FACILITY":
                def _node_is_entrance(n_obj: dict[str, Any]) -> bool:
                    raw_st = n_obj.get("state_json")
                    st_obj: dict[str, Any] = {}
                    if isinstance(raw_st, dict):
                        st_obj = raw_st
                    elif isinstance(raw_st, str) and raw_st.strip():
                        try:
                            parsed = json.loads(raw_st)
                            if isinstance(parsed, dict):
                                st_obj = parsed
                        except (TypeError, ValueError, json.JSONDecodeError):
                            st_obj = {}
                    return bool(st_obj.get("is_entrance"))

                nodes_ro, _ = _get_session_world_nodes_ro(session_id)
                sibling_rooms = [
                    n for n in nodes_ro
                    if str(n.get("node_type") or "").upper() == "ROOM"
                    and str(n.get("parent_id") or "") == str(parent_id)
                ]
                has_any_entrance = any(_node_is_entrance(sn) for sn in sibling_rooms)
                allow_inherit = _node_is_entrance(curr_node) or not has_any_entrance
                if allow_inherit:
                    parent_edges = get_outgoing_edges(session_id, parent_id, include_parent_pathways=False)
                    existing_targets = {e["to_node_id"] for e in edges} | {from_node_id, parent_id}
                    for pe in parent_edges:
                        if pe.get("edge_type") in ("pathway", "cross_zone", "Cross-Zone") and pe["to_node_id"] not in existing_targets:
                            inherited = dict(pe)
                            inherited["from_node_id"] = from_node_id
                            inherited["travel_minutes"] = int(pe.get("travel_minutes", 2)) + 1
                            inherited["_inherited_parent_edge"] = True
                            edges.append(inherited)
                            existing_targets.add(pe["to_node_id"])
                    edges.sort(key=lambda x: x.get("travel_minutes", 0))

    return edges


def get_session_world_edges(session_id: int) -> list[dict]:
    """Retrieves all edges defined for a session."""
    if session_id:
        hit, cached = uow_cache_get(("world_edges", int(session_id)))
        if hit:
            return [dict(e) for e in cached]
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM world_edges WHERE session_id = ? ORDER BY id ASC",
            (session_id,)
        ).fetchall()
        out = []
        for r in rows:
            ed = dict(r)
            eff_s, eff_v = normalize_edge_propagation(
                ed.get("edge_type"),
                ed.get("sound_transmission"),
                ed.get("has_sightline"),
            )
            ed["sound_transmission"] = eff_s
            ed["has_sightline"] = eff_v
            out.append(ed)
    if session_id:
        uow_cache_set(("world_edges", int(session_id)), [dict(e) for e in out])
    return out


def get_node_ancestors(session_id: int, node_id: str) -> list[dict]:
    """Traverses parent_id pointers up to the root zone node."""
    if not session_id or not node_id:
        return []
    sid = int(session_id)
    nid_str = str(node_id)
    anc_key = ("world_node_ancestors", sid, nid_str)
    hit, cached = uow_cache_get(anc_key)
    if hit:
        return [dict(a) for a in cached]
    _nodes_ro, by_id = _get_session_world_nodes_ro(sid)

    def _lookup(nid: str) -> dict | None:
        if not nid:
            return None
        hit_n = by_id.get(nid)
        if hit_n is not None:
            return hit_n
        alias = _LEGACY_NODE_ID_ALIASES.get(nid)
        if alias and alias in by_id:
            return by_id[alias]
        for cand in _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(str(nid).lower(), ()):
            if cand in by_id:
                return by_id[cand]
        return None

    ancestors: list[dict] = []
    curr = _lookup(nid_str)
    visited: set[str] = set()
    while curr and curr.get("parent_id"):
        p_id = curr["parent_id"]
        if p_id in visited:
            break
        visited.add(p_id)
        p_node = _lookup(p_id)
        if p_node:
            ancestors.append(p_node)
            curr = p_node
        else:
            break
    uow_cache_set(anc_key, ancestors)
    return [dict(a) for a in ancestors]


def is_descendant_of(session_id: int, node_id: str, ancestor_id: str) -> bool:
    """Returns True if node_id is equal to ancestor_id or has ancestor_id anywhere in its parent chain."""
    if not node_id or not ancestor_id:
        return False
    if node_id == ancestor_id:
        return True
    if _LEGACY_NODE_ID_ALIASES.get(node_id) == ancestor_id or node_id == _LEGACY_NODE_ID_ALIASES.get(ancestor_id):
        return True
    ancestors = get_node_ancestors(session_id, node_id)
    anc_target = _LEGACY_NODE_ID_ALIASES.get(ancestor_id, ancestor_id)
    return any(a["node_id"] in (ancestor_id, anc_target) for a in ancestors)


def is_node_or_parent_transit_hub(session_id: int, node_id: str) -> bool:
    """Checks if the node itself or any of its non-zone/non-realm parent facilities is a transit hub."""
    if not session_id or not node_id:
        return False
    curr = get_world_node(session_id, node_id)
    if curr and curr.get("is_transit_hub"):
        return True
    ancestors = get_node_ancestors(session_id, node_id)
    return any(bool(a.get("is_transit_hub")) for a in ancestors if a.get("node_type") not in ("ZONE", "REALM"))


def _resolve_node_key_in_map(node_id: str, by_id: dict[str, dict[str, Any]]) -> str | None:
    if not node_id:
        return None
    if node_id in by_id:
        return node_id
    alias = _LEGACY_NODE_ID_ALIASES.get(node_id)
    if alias and alias in by_id:
        return alias
    for cand in _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(str(node_id).lower(), ()):
        if cand in by_id:
            return cand
    return None


def get_node_descendants(
    session_id: int,
    root_node_id: str,
    *,
    include_self: bool = False,
    conn: Any = None,
) -> list[dict]:
    """Returns BFS-ordered descendant world_nodes under root_node_id with cycle protection."""
    if not session_id or not root_node_id:
        return []
    nodes_ro, by_id = _get_session_world_nodes_ro(int(session_id), conn=conn)
    start_id = _resolve_node_key_in_map(str(root_node_id), by_id)
    if not start_id:
        return []
    children_by_parent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for n in nodes_ro:
        pid = str(n.get("parent_id") or "").strip()
        if pid:
            children_by_parent[pid].append(n)
    result: list[dict[str, Any]] = []
    visited: set[str] = {start_id}
    queue: deque[str] = deque([start_id])
    if include_self:
        result.append(dict(by_id[start_id]))
    while queue:
        cur_id = queue.popleft()
        for child in children_by_parent.get(cur_id, ()):
            c_id = str(child.get("node_id") or "").strip()
            if not c_id or c_id in visited:
                continue
            visited.add(c_id)
            result.append(dict(child))
            queue.append(c_id)
    return result


def get_owning_facility_node(
    session_id: int,
    node_id: str,
    *,
    conn: Any = None,
) -> dict | None:
    """Walks parent_id upward (cycle-safe) and returns the owning FACILITY node, or None."""
    if not session_id or not node_id:
        return None
    _, by_id = _get_session_world_nodes_ro(int(session_id), conn=conn)
    start_id = _resolve_node_key_in_map(str(node_id), by_id)
    if not start_id:
        return None
    visited: set[str] = set()
    cur_id: str | None = start_id
    while cur_id and cur_id not in visited:
        visited.add(cur_id)
        cur_node = by_id.get(cur_id)
        if not cur_node:
            break
        if str(cur_node.get("node_type") or "").upper() == "FACILITY":
            return dict(cur_node)
        raw_pid = str(cur_node.get("parent_id") or "").strip()
        cur_id = _resolve_node_key_in_map(raw_pid, by_id) if raw_pid else None
    return None


def get_room_depth_below_facility(
    session_id: int,
    node_id: str,
    *,
    conn: Any = None,
) -> int:
    """Returns 0 for FACILITY/above/missing, 1 for direct child ROOM, and 2-3 for nested rooms/alcoves."""
    if not session_id or not node_id:
        return 0
    _, by_id = _get_session_world_nodes_ro(int(session_id), conn=conn)
    start_id = _resolve_node_key_in_map(str(node_id), by_id)
    if not start_id:
        return 0
    cur_node = by_id.get(start_id)
    if not cur_node or str(cur_node.get("node_type") or "").upper() != "ROOM":
        return 0
    depth = 1
    visited: set[str] = {start_id}
    raw_pid = str(cur_node.get("parent_id") or "").strip()
    while raw_pid:
        p_key = _resolve_node_key_in_map(raw_pid, by_id)
        if not p_key or p_key in visited:
            break
        visited.add(p_key)
        p_node = by_id.get(p_key)
        if not p_node or str(p_node.get("node_type") or "").upper() != "ROOM":
            break
        depth += 1
        raw_pid = str(p_node.get("parent_id") or "").strip()
    return depth


def _parse_node_state_safe(raw_state: Any) -> dict[str, Any]:
    if isinstance(raw_state, dict):
        return dict(raw_state)
    if isinstance(raw_state, str) and raw_state.strip():
        try:
            parsed = json.loads(raw_state)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
    return {}


def rollback_dynamic_room_nodes_after_turn(
    session_id: int,
    turn_number: int,
    *,
    conn: Any = None,
) -> dict[str, int]:
    """Deletes dynamic ROOM nodes created after turn_number (descendant-first), un-materializes units,
    and heals sessions.current_node_id / current_location if pointing at a deleted node."""
    counts = {
        "room_nodes_deleted": 0,
        "facility_nodes_deleted": 0,
        "room_edges_deleted": 0,
        "units_unmaterialized": 0,
        "cursor_healed": 0,
    }
    if not session_id:
        return counts
    t_num = int(turn_number)

    def _run(c: Any) -> dict[str, int]:
        wn_cols = {
            str(r["name"] if hasattr(r, "keys") else r[1])
            for r in c.execute("PRAGMA table_info(world_nodes)").fetchall()
        }
        if "created_turn" not in wn_cols:
            return counts
        rows = c.execute(
            "SELECT * FROM world_nodes WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
        if not rows:
            return counts
        nodes = [dict(r) for r in rows]
        by_id = {str(n["node_id"]): n for n in nodes if n.get("node_id")}

        def _depth_in_map(nid: str) -> int:
            cur = by_id.get(nid)
            if not cur or str(cur.get("node_type") or "").upper() != "ROOM":
                return 0
            d = 1
            seen: set[str] = {nid}
            pid = str(cur.get("parent_id") or "").strip()
            while pid and pid not in seen:
                seen.add(pid)
                pn = by_id.get(pid)
                if not pn or str(pn.get("node_type") or "").upper() != "ROOM":
                    break
                d += 1
                pid = str(pn.get("parent_id") or "").strip()
            return d

        to_delete = [
            str(n["node_id"])
            for n in nodes
            if str(n.get("node_type") or "").upper() == "ROOM"
            and int(n.get("is_dynamic") or 0) == 1
            and int(n.get("created_turn") or 0) > t_num
        ]
        to_delete.sort(key=_depth_in_map, reverse=True)
        deleted_set = set(to_delete)

        if to_delete:
            ph = ",".join("?" for _ in to_delete)
            cur_edges = c.execute(
                f"DELETE FROM world_edges WHERE session_id = ? AND (from_node_id IN ({ph}) OR to_node_id IN ({ph}))",
                (session_id, *to_delete, *to_delete),
            )
            counts["room_edges_deleted"] = int(cur_edges.rowcount or 0)
            c.execute(
                f"DELETE FROM session_locations WHERE session_id = ? AND location_id IN ({ph})",
                (session_id, *to_delete),
            )
            deleted_nodes = 0
            for del_id in to_delete:
                cur_n = c.execute(
                    "DELETE FROM world_nodes WHERE session_id = ? AND node_id = ?",
                    (session_id, del_id),
                )
                deleted_nodes += int(cur_n.rowcount or 0)
            counts["room_nodes_deleted"] = deleted_nodes

        surviving_by_id = {nid: n for nid, n in by_id.items() if nid not in deleted_set}
        fac_to_delete = [
            str(n["node_id"])
            for n in surviving_by_id.values()
            if str(n.get("node_type") or "").upper() == "FACILITY"
            and int(n.get("is_dynamic") or 0) == 1
            and int(n.get("created_turn") or 0) > t_num
            and not any(
                str(c.get("parent_id") or "").strip() == str(n["node_id"])
                for c in surviving_by_id.values()
            )
        ]
        if fac_to_delete:
            f_ph = ",".join("?" for _ in fac_to_delete)
            cur_f_edges = c.execute(
                f"DELETE FROM world_edges WHERE session_id = ? AND (from_node_id IN ({f_ph}) OR to_node_id IN ({f_ph}))",
                (session_id, *fac_to_delete, *fac_to_delete),
            )
            counts["room_edges_deleted"] += int(cur_f_edges.rowcount or 0)
            c.execute(
                f"DELETE FROM session_locations WHERE session_id = ? AND location_id IN ({f_ph})",
                (session_id, *fac_to_delete),
            )
            deleted_facs = 0
            for del_fid in fac_to_delete:
                cur_f = c.execute(
                    "DELETE FROM world_nodes WHERE session_id = ? AND node_id = ?",
                    (session_id, del_fid),
                )
                deleted_facs += int(cur_f.rowcount or 0)
            counts["facility_nodes_deleted"] = deleted_facs
            deleted_set.update(fac_to_delete)
            for del_fid in fac_to_delete:
                surviving_by_id.pop(del_fid, None)

        _list_ref_keys = ("dynamic_alcove_ids", "alcove_ids", "materialized_child_ids", "child_room_ids")
        _scalar_ref_keys = ("entrance_node_id", "bedroom_node_id")
        for nid, node in surviving_by_id.items():
            st = _parse_node_state_safe(node.get("state_json"))
            if not st:
                continue
            dirty = False
            raw_umt = st.get("unit_materialized_turn")
            try:
                umt = int(raw_umt) if raw_umt is not None else 0
            except (TypeError, ValueError):
                umt = 0
            if umt > t_num:
                st.pop("unit_materialized", None)
                st.pop("unit_materialized_turn", None)
                counts["units_unmaterialized"] += 1
                dirty = True
            if deleted_set:
                for lk in _list_ref_keys:
                    val = st.get(lk)
                    if isinstance(val, list):
                        filtered = [x for x in val if str(x) not in deleted_set]
                        if len(filtered) != len(val):
                            st[lk] = filtered
                            dirty = True
                for sk in _scalar_ref_keys:
                    if str(st.get(sk) or "") in deleted_set:
                        st.pop(sk, None)
                        dirty = True
            if dirty:
                serialized = json.dumps(st)
                node["state_json"] = serialized
                c.execute(
                    "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
                    (serialized, session_id, nid),
                )

        if deleted_set:
            s_row = c.execute(
                "SELECT current_node_id FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            curr_nid = str((s_row["current_node_id"] if s_row else "") or "").strip()
            if curr_nid and curr_nid in deleted_set:
                chosen_nid = ""
                seen_h: set[str] = {curr_nid}
                ptr = str((by_id.get(curr_nid) or {}).get("parent_id") or "").strip()
                while ptr and ptr not in seen_h:
                    seen_h.add(ptr)
                    if ptr in surviving_by_id:
                        cand_node = surviving_by_id[ptr]
                        c_type = str(cand_node.get("node_type") or "").upper()
                        if c_type == "ROOM":
                            chosen_nid = ptr
                            break
                        if c_type == "FACILITY":
                            fac_rooms = [
                                rn for rn in surviving_by_id.values()
                                if str(rn.get("node_type") or "").upper() == "ROOM"
                                and str(rn.get("parent_id") or "").strip() == ptr
                            ]
                            entrance_pick = next(
                                (rn for rn in fac_rooms if _parse_node_state_safe(rn.get("state_json")).get("is_entrance")),
                                fac_rooms[0] if fac_rooms else None,
                            )
                            chosen_nid = str(entrance_pick["node_id"]) if entrance_pick else ptr
                            break
                    ptr = str((by_id.get(ptr) or {}).get("parent_id") or "").strip()
                chosen_loc = (
                    format_node_tiered_location(session_id, chosen_nid, conn=c, nodes_by_id=surviving_by_id)
                    if chosen_nid
                    else ""
                )
                c.execute(
                    "UPDATE sessions SET current_node_id = ?, current_location = ?, updated_at = ? WHERE id = ?",
                    (chosen_nid, chosen_loc, time.time(), session_id),
                )
                counts["cursor_healed"] = 1

        return counts

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as local_conn:
        return _run(local_conn)


from .world_constants import _LEGACY_NODE_ID_ALIASES


_LOC_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u2793\u2795-\u27BF\uFE0F\u200D]+")
_LOC_WS_RE = re.compile(r"\s{2,}")
_LOC_SPLIT_RE = re.compile(r"\s*(?:➔|->|>|/)\s*")


def resolve_node_id_from_location(
    session_id: int,
    location_str: str,
    prefer_facility: bool = False,
    preferred_realm_id: str | None = None,
) -> str | None:
    """
    Deterministically resolves a location string (e.g. 3-tier string, primary name,
    leaf name, or raw node_id) to its corresponding node_id in the session's spatial graph.
    If prefer_facility is True, prefers matching FACILITY nodes over child ROOM nodes.
    If preferred_realm_id is given, matches inside that realm first to prevent cross-realm name collisions.
    """
    if not session_id or not location_str:
        return None
    loc_clean = _LOC_EMOJI_RE.sub("", str(location_str or ""))
    loc_clean = _LOC_WS_RE.sub(" ", loc_clean).strip()
    if not loc_clean:
        return None

    cache_key = (
        "resolve_node_id",
        int(session_id),
        loc_clean,
        bool(prefer_facility),
        str(preferred_realm_id or "").strip(),
    )
    hit, cached_nid = uow_cache_get(cache_key)
    if hit:
        return cached_nid

    def _cache_and_return(nid: str | None) -> str | None:
        uow_cache_set(cache_key, nid)
        return nid

    nodes, nodes_by_id = _get_session_world_nodes_ro(session_id)
    if not nodes:
        return _cache_and_return(None)

    # 1. Exact node_id match (skip DB lookup when string contains tier arrows or whitespace)
    if not any(arrow in loc_clean for arrow in ("➔", "->", ">")) and not any(ch.isspace() for ch in loc_clean):
        if loc_clean in nodes_by_id:
            return _cache_and_return(nodes_by_id[loc_clean]["node_id"])
        alias_direct = _LEGACY_NODE_ID_ALIASES.get(loc_clean)
        if alias_direct and alias_direct in nodes_by_id:
            return _cache_and_return(nodes_by_id[alias_direct]["node_id"])
        for cand in _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(loc_clean.lower(), ()):
            if cand in nodes_by_id:
                return _cache_and_return(nodes_by_id[cand]["node_id"])

    alias_id = _LEGACY_NODE_ID_ALIASES.get(loc_clean.lower())
    if alias_id:
        if alias_id in nodes_by_id:
            return _cache_and_return(nodes_by_id[alias_id]["node_id"])
        aliased = get_world_node(session_id, alias_id)
        if aliased:
            return _cache_and_return(aliased["node_id"])

    fb_candidates = _SCHOOL_CLUB_NODE_ID_FALLBACKS.get(loc_clean.lower())
    if fb_candidates:
        for fb_id in fb_candidates:
            if fb_id in nodes_by_id:
                return _cache_and_return(nodes_by_id[fb_id]["node_id"])
            fb_node = get_world_node(session_id, fb_id)
            if fb_node:
                return _cache_and_return(fb_node["node_id"])

    # Check if exact node_id match exists in nodes
    loc_clean_low = loc_clean.lower()
    for n in nodes:
        if n["node_id"].lower() == loc_clean_low:
            return _cache_and_return(n["node_id"])

    parts = [p.strip() for p in _LOC_SPLIT_RE.split(loc_clean) if p.strip()]
    leaf_name = parts[-1].lower() if parts else ""
    prim_name = parts[1].lower() if len(parts) >= 2 else (parts[0].lower() if parts else "")
    tier0_name = parts[0].lower() if parts else ""

    from mechanics.world.locations.realms import get_node_realm_id_in_memory

    _legacy_display_aliases = {
        "torii-crowned spirit courtyard": "sub_kitsune_inner_plaza",
        "laman beringin diraja": "sub_bunian_inner_plaza",
        "sato-no-inari — hidden kitsune village": "loc_hidden_kitsune_village",
        "kampung kayangan — hidden bunian village": "loc_hidden_bunian_village",
    }
    if not prefer_facility and leaf_name in _legacy_display_aliases and _legacy_display_aliases[leaf_name] in nodes_by_id:
        return _cache_and_return(_legacy_display_aliases[leaf_name])
    if prim_name in _legacy_display_aliases and _legacy_display_aliases[prim_name] in nodes_by_id:
        return _cache_and_return(_legacy_display_aliases[prim_name])

    # If tier0 explicitly names a REALM (e.g. "The Abyssal Underworld ➔ ..."), prefer that realm if preferred_realm_id wasn't forced
    eff_pref_realm = str(preferred_realm_id or "").strip()
    explicit_realm = None
    if len(parts) >= 2 and tier0_name:
        explicit_realm = next((n for n in nodes if n.get("node_type") == "REALM" and n["name"].lower() == tier0_name), None)
        if explicit_realm:
            eff_pref_realm = explicit_realm["node_id"]
            if len(parts) >= 4:
                prim_name = parts[2].lower()

    def _resolve_against_pool(pool: list[dict]) -> str | None:
        if not pool:
            return None
        if len(parts) >= 4:
            children_by_parent: dict[str, list[dict]] = defaultdict(list)
            for pn in pool:
                p_pid = str(pn.get("parent_id") or "").strip()
                if p_pid:
                    children_by_parent[p_pid].append(pn)

            def _match_typed(cands: list[dict], target_low: str, allowed_types: tuple[str, ...]) -> dict | None:
                exact = next(
                    (c for c in cands if c.get("node_type") in allowed_types and str(c.get("name") or "").lower() == target_low),
                    None,
                )
                if exact is not None:
                    return exact
                if target_low in ("main area", "area", "main") or len(target_low) < 3:
                    return None
                return next(
                    (
                        c for c in cands
                        if c.get("node_type") in allowed_types
                        and (target_low in str(c.get("name") or "").lower() or str(c.get("name") or "").lower() in target_low)
                    ),
                    None,
                )

            def _walk_room_chain(fac_node: dict, room_segs: list[str]) -> str | None:
                if prefer_facility:
                    return fac_node["node_id"]
                curr = fac_node
                for seg in room_segs:
                    nxt = _match_typed(children_by_parent.get(str(curr["node_id"]), ()), seg.lower(), ("ROOM",))
                    if nxt is None:
                        return None
                    curr = nxt
                return curr["node_id"]

            rem = parts[1:] if (explicit_realm is not None and parts[0].lower() == explicit_realm["name"].lower()) else parts
            if len(rem) >= 3:
                z_hit = _match_typed(pool, rem[0].lower(), ("ZONE",))
                if z_hit is not None:
                    f_hit = _match_typed(children_by_parent.get(str(z_hit["node_id"]), ()), rem[1].lower(), ("FACILITY",))
                    if f_hit is not None:
                        chain_hit = _walk_room_chain(f_hit, rem[2:])
                        if chain_hit:
                            return chain_hit
            if len(rem) >= 2:
                f_direct = _match_typed(pool, rem[0].lower(), ("FACILITY",))
                if f_direct is not None:
                    chain_hit = _walk_room_chain(f_direct, rem[1:])
                    if chain_hit:
                        return chain_hit
            if len(rem) >= 4:
                f_any = _match_typed(pool, rem[1].lower(), ("FACILITY",))
                if f_any is not None:
                    chain_hit = _walk_room_chain(f_any, rem[2:])
                    if chain_hit:
                        return chain_hit

        prim_node = None
        if prim_name:
            for n in pool:
                if n.get("node_type") in ("FACILITY", "ZONE") and n["name"].lower() == prim_name:
                    prim_node = n
                    break
            if not prim_node:
                for n in pool:
                    if n.get("node_type") in ("FACILITY", "ZONE") and (prim_name in n["name"].lower() or n["name"].lower() in prim_name):
                        prim_node = n
                        break

        if prim_node:
            if prefer_facility:
                return prim_node["node_id"]
            if leaf_name and leaf_name != prim_name:
                prim_id = str(prim_node["node_id"])
                direct_children = [rn for rn in pool if str(rn.get("parent_id") or "").strip() == prim_id]
                child = next((rn for rn in direct_children if str(rn.get("name") or "").lower() == leaf_name), None)
                if child:
                    return child["node_id"]
                desc_rooms: list[dict] = []
                if str(prim_node.get("node_type") or "").upper() == "FACILITY":
                    pool_children: dict[str, list[dict]] = defaultdict(list)
                    for pn in pool:
                        p_pid = str(pn.get("parent_id") or "").strip()
                        if p_pid:
                            pool_children[p_pid].append(pn)
                    visited: set[str] = {prim_id}
                    queue: deque[str] = deque([prim_id])
                    while queue:
                        curr_id = queue.popleft()
                        for rn in pool_children.get(curr_id, ()):
                            rn_id = str(rn.get("node_id") or "")
                            if not rn_id or rn_id in visited:
                                continue
                            visited.add(rn_id)
                            rn_type = str(rn.get("node_type") or "").upper()
                            if rn_type == "FACILITY":
                                continue
                            if rn_type == "ROOM" and str(rn.get("parent_id") or "").strip() != prim_id:
                                desc_rooms.append(rn)
                            queue.append(rn_id)
                desc_child = next((rn for rn in desc_rooms if str(rn.get("name") or "").lower() == leaf_name), None)
                if desc_child:
                    return desc_child["node_id"]
                if leaf_name not in ("main area", "area", "main"):
                    child = next(
                        (
                            rn for rn in direct_children
                            if (rn_low := str(rn.get("name") or "").lower()) and (leaf_name in rn_low or rn_low in leaf_name)
                        ),
                        None,
                    )
                    if child:
                        return child["node_id"]
                    if len(leaf_name) >= 3:
                        desc_child = next(
                            (
                                rn for rn in desc_rooms
                                if (rn_low := str(rn.get("name") or "").lower())
                                and len(rn_low) >= 3
                                and (leaf_name in rn_low or rn_low in leaf_name)
                            ),
                            None,
                        )
                        if desc_child:
                            return desc_child["node_id"]
                    if ("gate path" in leaf_name or "entrance path" in leaf_name or "front gate" in leaf_name) and prim_id == "loc_school_gate":
                        child = next((rn for rn in direct_children if rn["node_id"] == "sub_entrance_path"), None)
                        if child:
                            return child["node_id"]
                    if "homeroom" in leaf_name:
                        child = next(
                            (rn for rn in (*direct_children, *desc_rooms) if rn["node_id"] in ("loc_homeroom", "sub_homeroom")),
                            None,
                        )
                        if child:
                            return child["node_id"]
            return prim_node["node_id"]

        if prim_name and len(parts) >= 2:
            for n in pool:
                if n.get("node_type") == "ROOM" and n["name"].lower() == prim_name:
                    return n["node_id"]
            if "homeroom" in prim_name:
                hr = next((n for n in pool if n["node_id"] == "loc_homeroom"), None)
                if hr:
                    return hr["node_id"]
            for n in pool:
                if n.get("node_type") == "ROOM" and len(prim_name) >= 4 and (prim_name in n["name"].lower() or n["name"].lower() in prim_name):
                    return n["node_id"]

        if leaf_name and leaf_name not in ("main area", "area", "main"):
            type_order = ("FACILITY", "ZONE", "ROOM") if prefer_facility else ("ROOM", "FACILITY", "ZONE")
            for n_type in type_order:
                for n in pool:
                    if n.get("node_type") == n_type and n["name"].lower() == leaf_name:
                        return n["node_id"]

        if leaf_name and len(leaf_name) >= 4 and leaf_name not in ("main area", "area", "main"):
            for n in pool:
                if n.get("node_type") == "REALM":
                    continue
                n_low = n["name"].lower()
                if leaf_name in n_low or n_low in leaf_name:
                    return n["node_id"]

        if prim_name and len(prim_name) >= 4:
            for n in pool:
                if n.get("node_type") == "REALM":
                    continue
                n_low = n["name"].lower()
                if prim_name in n_low or n_low in prim_name:
                    return n["node_id"]
        return None

    if eff_pref_realm:
        in_realm = [n for n in nodes if get_node_realm_id_in_memory(n["node_id"], nodes_by_id) == eff_pref_realm]
        hit_nid = _resolve_against_pool(in_realm)
        if hit_nid:
            return _cache_and_return(hit_nid)
        other_nodes = [n for n in nodes if get_node_realm_id_in_memory(n["node_id"], nodes_by_id) != eff_pref_realm]
        return _cache_and_return(_resolve_against_pool(other_nodes))

    return _cache_and_return(_resolve_against_pool(nodes))


def find_shortest_graph_path_minutes(
    session_id: int,
    from_node_id: str,
    to_node_id: str,
    allow_cross_realm: bool = False,
) -> int | None:
    """
    Computes shortest-path travel time in minutes between two nodes using Dijkstra's algorithm
    over world_edges plus implicit 1-minute parent-child transitions (never through REALM roots).
    Cross-realm travel is blocked by default (`allow_cross_realm=False`) and otherwise restricted
    strictly to `PORTAL_EDGE_TYPES`.
    Returns travel minutes (>= 2 for distinct nodes) or None if unreachable.
    """
    if not session_id or not from_node_id or not to_node_id:
        return None
    if from_node_id == to_node_id:
        return 2

    edges = get_session_world_edges(session_id)
    nodes = get_session_world_nodes(session_id)
    if not edges and not nodes:
        return None

    node_ids_set = {n["node_id"] for n in nodes}
    if from_node_id not in node_ids_set and from_node_id in _LEGACY_NODE_ID_ALIASES:
        from_node_id = _LEGACY_NODE_ID_ALIASES[from_node_id]
    if to_node_id not in node_ids_set and to_node_id in _LEGACY_NODE_ID_ALIASES:
        to_node_id = _LEGACY_NODE_ID_ALIASES[to_node_id]
    if from_node_id == to_node_id:
        return 2

    from mechanics.world.locations.realms import PORTAL_EDGE_TYPES, get_node_realm_id_in_memory
    nodes_by_id = {n["node_id"]: n for n in nodes if n.get("node_id")}
    from_realm = get_node_realm_id_in_memory(from_node_id, nodes_by_id)
    to_realm = get_node_realm_id_in_memory(to_node_id, nodes_by_id)
    if not allow_cross_realm and from_realm and to_realm and from_realm != to_realm:
        return None

    explicit_directed_edges = {
        (e.get("from_node_id"), e.get("to_node_id"))
        for e in edges
        if e.get("from_node_id") and e.get("to_node_id")
    }
    adj = defaultdict(list)
    for e in edges:
        u = e.get("from_node_id")
        v = e.get("to_node_id")
        w = max(1, int(e.get("travel_minutes") or 2))
        etype = str(e.get("edge_type") or "")
        if etype == "leyline_spirit_passage" and int(e.get("is_locked") or 0) == 1:
            continue
        if (
            etype in PORTAL_EDGE_TYPES
            and int(e.get("is_locked") or 0) == 1
            and not e.get("lock_key_item")
            and not e.get("skill_check_type")
        ):
            continue
        if not u or not v:
            continue
        u_realm = get_node_realm_id_in_memory(u, nodes_by_id)
        v_realm = get_node_realm_id_in_memory(v, nodes_by_id)
        if u_realm and v_realm and u_realm != v_realm:
            if not allow_cross_realm or etype not in PORTAL_EDGE_TYPES:
                continue
        adj[u].append((v, w))
        if e.get("is_bidirectional", 1) and (v, u) not in explicit_directed_edges:
            adj[v].append((u, w))

    _mega_complex_ids = {
        "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
        "loc_general_hospital", "loc_theme_park", "loc_eastern_temple",
        "loc_botanical_zoo", "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
        "loc_hidden_kitsune_village", "loc_hidden_bunian_village",
    }
    # Add implicit parent-child transitions (1 minute between facility and room; NEVER through REALM root)
    for n in nodes:
        pid = n.get("parent_id")
        nid = n.get("node_id")
        if not pid or not nid:
            continue
        p_node = nodes_by_id.get(pid)
        if (p_node and str(p_node.get("node_type") or "").upper() == "REALM") or str(n.get("node_type") or "").upper() == "REALM":
            continue
        if (n.get("node_type") == "ROOM" and pid not in _mega_complex_ids) or pid in (from_node_id, to_node_id):
            adj[pid].append((nid, 1))
            adj[nid].append((pid, 1))

    dist = {from_node_id: 0}
    pq = [(0, from_node_id)]

    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float('inf')):
            continue
        if u == to_node_id:
            return max(2, d)
        for v, w in adj.get(u, []):
            if d + w < dist.get(v, float('inf')):
                dist[v] = d + w
                heapq.heappush(pq, (d + w, v))

    return max(2, dist[to_node_id]) if to_node_id in dist else None


def get_session_world_nodes_tx(session_id: int, conn: Any = None) -> list[dict]:
    """Transaction-aware world_nodes fetch reusing `conn` if provided."""
    if not session_id:
        return []
    if conn is not None:
        return get_session_world_nodes(session_id, conn=conn)
    return get_session_world_nodes(session_id)


def get_world_node_tx(session_id: int, node_id: str, conn: Any = None) -> dict | None:
    """Transaction-aware single world_node fetch reusing `conn` if provided."""
    if not session_id or not node_id:
        return None
    if conn is not None:
        sid = int(session_id)
        hit, by_id = uow_cache_get(("world_nodes_by_id", sid), conn=conn)
        if hit:
            node = by_id.get(node_id)
            return dict(node) if node is not None else None
        if is_in_uow():
            get_session_world_nodes(sid, conn=conn)
            hit, by_id = uow_cache_get(("world_nodes_by_id", sid), conn=conn)
            if hit:
                node = by_id.get(node_id)
                return dict(node) if node is not None else None
        row = conn.execute(
            "SELECT * FROM world_nodes WHERE session_id = ? AND node_id = ?",
            (session_id, node_id),
        ).fetchone()
        return dict(row) if row else None
    return get_world_node(session_id, node_id)


def get_session_scenario_tx(session_id: int, conn: Any = None) -> str:
    """Fetches a session's scenario string within `conn` or a pooled connection."""
    if not session_id:
        return "fantasy"
    if conn is not None:
        s_row = conn.execute("SELECT scenario FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return str((s_row["scenario"] if s_row else "") or "fantasy")
    with get_conn() as c:
        s_row = c.execute("SELECT scenario FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return str((s_row["scenario"] if s_row else "") or "fantasy")


def update_world_node_state_json(
    session_id: int,
    node_id: str,
    state: dict | str,
    conn: Any = None,
) -> None:
    """Overwrites world_nodes.state_json for a node inside an optional connection/UoW."""
    if not session_id or not node_id:
        return
    payload = state if isinstance(state, str) else json.dumps(state)
    if conn is not None:
        conn.execute(
            "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
            (payload, session_id, node_id),
        )
        return
    with UnitOfWork() as c:
        c.execute(
            "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
            (payload, session_id, node_id),
        )


def upsert_world_node_tx(
    session_id: int,
    node_id: str,
    parent_id: str | None,
    name: str,
    node_type: str,
    category: str = "academic",
    privacy_level: str = "public",
    is_enclosed: int = 1,
    is_transit_hub: int = 0,
    access_tier: str = "open",
    curfew_start_min: int | None = None,
    curfew_end_min: int | None = None,
    atmosphere: str = "",
    is_dynamic: int = 0,
    state_json: str | dict | None = None,
    overwrite_on_conflict: bool = False,
    conn: Any = None,
) -> None:
    """Transaction-aware world_nodes insert/upsert reusing an active connection when provided."""
    if not session_id or not node_id:
        return
    s_json_val = json.dumps(state_json) if isinstance(state_json, dict) else (state_json or "{}")
    now = time.time()
    sql = (
        """INSERT INTO world_nodes
           (session_id, node_id, parent_id, name, node_type, category, privacy_level,
            is_enclosed, is_transit_hub, access_tier, curfew_start_min, curfew_end_min,
            atmosphere, is_dynamic, state_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(session_id, node_id) DO UPDATE SET
           parent_id=excluded.parent_id, name=excluded.name, node_type=excluded.node_type,
           atmosphere=excluded.atmosphere, is_dynamic=excluded.is_dynamic, state_json=excluded.state_json"""
        if overwrite_on_conflict
        else """INSERT INTO world_nodes
                (session_id, node_id, parent_id, name, node_type, category, privacy_level,
                 is_enclosed, is_transit_hub, access_tier, curfew_start_min, curfew_end_min,
                 atmosphere, is_dynamic, state_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id, node_id) DO NOTHING"""
    )
    params = (
        session_id,
        node_id,
        parent_id,
        name,
        node_type,
        category,
        privacy_level,
        is_enclosed,
        is_transit_hub,
        access_tier,
        curfew_start_min,
        curfew_end_min,
        atmosphere,
        is_dynamic,
        s_json_val,
        now,
    )
    if conn is not None:
        conn.execute(sql, params)
        return
    with UnitOfWork() as c:
        c.execute(sql, params)


def reparent_orphan_zones_to_realm(session_id: int, realm_id: str, conn: Any = None) -> int:
    """Attaches orphan ZONE nodes (parent_id IS NULL or '') under `realm_id`."""
    if not session_id or not realm_id:
        return 0
    sql = "UPDATE world_nodes SET parent_id = ? WHERE session_id = ? AND node_type = 'ZONE' AND (parent_id IS NULL OR parent_id = '')"
    if conn is not None:
        return int(conn.execute(sql, (realm_id, session_id)).rowcount or 0)
    with UnitOfWork() as c:
        return int(c.execute(sql, (realm_id, session_id)).rowcount or 0)


def upsert_world_edge_tx(
    session_id: int,
    from_node_id: str,
    to_node_id: str,
    travel_minutes: int = 2,
    edge_type: str = "hallway",
    is_bidirectional: int = 1,
    is_locked: int = 0,
    lock_key_item: str = "",
    skill_check_type: str = "",
    skill_check_dc: int = 0,
    update_on_conflict: bool = False,
    conn: Any = None,
    sound_transmission: str | None = None,
    has_sightline: int | bool | None = None,
) -> None:
    """Transaction-aware world_edges insert/upsert reusing `conn` if provided."""
    if not session_id or not from_node_id or not to_node_id:
        return
    eff_sound, eff_sight = normalize_edge_propagation(edge_type, sound_transmission, has_sightline)
    exp_sound, exp_sight = _propagation_override_flags(sound_transmission, has_sightline)
    now = time.time()
    base_insert = (
        "INSERT INTO world_edges "
        "(session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, "
        "is_locked, lock_key_item, skill_check_type, skill_check_dc, created_at, sound_transmission, has_sightline) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
    )
    sql = (
        base_insert + _EDGE_CONFLICT_UPDATE_SQL
        if update_on_conflict
        else base_insert + "ON CONFLICT(session_id, from_node_id, to_node_id) DO NOTHING"
    )
    base_params: tuple[Any, ...] = (
        session_id,
        from_node_id,
        to_node_id,
        travel_minutes,
        edge_type,
        is_bidirectional,
        is_locked,
        lock_key_item,
        skill_check_type,
        skill_check_dc,
        now,
        eff_sound,
        eff_sight,
    )
    params = (*base_params, exp_sound, exp_sight) if update_on_conflict else base_params
    if conn is not None:
        conn.execute(sql, params)
        return
    with UnitOfWork() as c:
        c.execute(sql, params)


def delete_world_edges_by_node_type(
    session_id: int,
    edge_type: str,
    node_id: str,
    conn: Any = None,
) -> int:
    """Deletes edges of `edge_type` incident to `node_id`."""
    if not session_id or not edge_type or not node_id:
        return 0
    sql = "DELETE FROM world_edges WHERE session_id = ? AND edge_type = ? AND (from_node_id = ? OR to_node_id = ?)"
    if conn is not None:
        return int(conn.execute(sql, (session_id, edge_type, node_id, node_id)).rowcount or 0)
    with UnitOfWork() as c:
        return int(c.execute(sql, (session_id, edge_type, node_id, node_id)).rowcount or 0)


def unlock_realm_edges_by_types(
    session_id: int,
    member_node_ids: list[str],
    edge_types: tuple[str, ...],
    *,
    lock_return_only: bool = False,
    conn: Any = None,
) -> None:
    """Unlocks portal edges for realm members or re-locks outgoing return edges on rollback."""
    if not session_id or not member_node_ids or not edge_types:
        return
    ph_m = ",".join("?" for _ in member_node_ids)
    ph_e = ",".join("?" for _ in edge_types)

    def _run(c: Any) -> None:
        if lock_return_only:
            c.execute(
                f"UPDATE world_edges SET is_locked = 1, is_bidirectional = 0 WHERE session_id = ? AND from_node_id IN ({ph_m}) AND edge_type IN ({ph_e})",
                (session_id, *member_node_ids, *edge_types),
            )
            c.execute(
                f"UPDATE world_edges SET is_bidirectional = 0 WHERE session_id = ? AND to_node_id IN ({ph_m}) AND edge_type IN ({ph_e})",
                (session_id, *member_node_ids, *edge_types),
            )
        else:
            c.execute(
                f"UPDATE world_edges SET is_locked = 0, is_bidirectional = 1 WHERE session_id = ? AND (from_node_id IN ({ph_m}) OR to_node_id IN ({ph_m})) AND edge_type IN ({ph_e})",
                (session_id, *member_node_ids, *member_node_ids, *edge_types),
            )

    if conn is not None:
        _run(conn)
        return
    with UnitOfWork() as c:
        _run(c)


def delete_realm_nodes_and_edges(
    session_id: int,
    node_ids: list[str],
    realm_id: str,
    conn: Any = None,
) -> dict[str, int]:
    """Deletes `node_ids`, incident edges, session_locations, and dangling portal metadata."""
    if not session_id or not node_ids:
        return {"deleted_nodes": 0, "deleted_edges": 0}
    to_del_set = set(node_ids)
    ph = ",".join("?" for _ in node_ids)

    def _run(c: Any) -> dict[str, int]:
        del_edges = c.execute(
            f"DELETE FROM world_edges WHERE session_id = ? AND (from_node_id IN ({ph}) OR to_node_id IN ({ph}))",
            (session_id, *node_ids, *node_ids),
        ).rowcount or 0
        c.execute(
            f"DELETE FROM session_locations WHERE session_id = ? AND location_id IN ({ph})",
            (session_id, *node_ids),
        )
        del_nodes = c.execute(
            f"DELETE FROM world_nodes WHERE session_id = ? AND node_id IN ({ph})",
            (session_id, *node_ids),
        ).rowcount or 0
        rem_rows = c.execute(
            "SELECT node_id, state_json FROM world_nodes WHERE session_id = ? AND state_json LIKE '%portals%'",
            (session_id,),
        ).fetchall()
        for r in rem_rows:
            nid = str(r["node_id"])
            if nid in to_del_set or not r["state_json"]:
                continue
            try:
                st = json.loads(r["state_json"]) if isinstance(r["state_json"], str) else dict(r["state_json"])
            except Exception:
                continue
            if not isinstance(st, dict):
                continue
            portals = st.get("portals")
            if isinstance(portals, dict):
                pruned = {
                    k: v
                    for k, v in portals.items()
                    if k not in to_del_set and not (isinstance(v, dict) and v.get("target_realm_id") == realm_id)
                }
                if len(pruned) != len(portals):
                    st["portals"] = pruned
                    c.execute(
                        "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
                        (json.dumps(st), session_id, nid),
                    )
        return {"deleted_nodes": int(del_nodes), "deleted_edges": int(del_edges)}

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def restore_session_location_node_tx(
    session_id: int,
    node_id: str,
    location_str: str,
    conn: Any = None,
) -> None:
    """Restores sessions.current_node_id and sessions.current_location inside an optional connection."""
    if not session_id:
        return
    sql = "UPDATE sessions SET current_node_id = ?, current_location = ?, updated_at = ? WHERE id = ?"
    params = (node_id, location_str, time.time(), session_id)
    if conn is not None:
        conn.execute(sql, params)
        return
    with UnitOfWork() as c:
        c.execute(sql, params)


def fix_dangling_session_node_after_collapse(
    session_id: int,
    fallback_node_ids: list[str] | tuple[str, ...] = (),
    conn: Any = None,
) -> bool:
    """Relocates sessions.current_node_id if it references a node deleted during dynamic realm collapse."""
    if not session_id:
        return False

    def _run(c: Any) -> bool:
        s_row = c.execute(
            "SELECT current_node_id, extra_json FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if not s_row:
            return False
        curr_nid = str(s_row["current_node_id"] or "").strip()
        if not curr_nid:
            return False
        exists = c.execute(
            "SELECT 1 FROM world_nodes WHERE session_id = ? AND node_id = ?",
            (session_id, curr_nid),
        ).fetchone()
        if exists:
            return False

        rows = c.execute("SELECT * FROM world_nodes WHERE session_id = ? ORDER BY id ASC", (session_id,)).fetchall()
        nodes = [dict(r) for r in rows]
        nodes_by_id = {str(n["node_id"]): n for n in nodes if n.get("node_id")}
        chosen_nid = ""
        for cand in (fallback_node_ids or ()):
            c_str = str(cand or "").strip()
            if c_str and c_str in nodes_by_id:
                chosen_nid = c_str
                break
        from mechanics.world.locations.realms import (
            format_tiered_location_in_memory,
            get_node_realm_id_in_memory,
            get_node_realm_in_memory,
            get_primary_realm_in_memory,
            get_realm_rules,
            is_node_or_realm_hidden_in_memory,
        )
        if not chosen_nid and nodes:
            prim = get_primary_realm_in_memory(nodes_by_id)
            prim_id = str((prim or {}).get("node_id") or "")
            room_cands = [
                n for n in nodes
                if str(n.get("node_type") or "").upper() == "ROOM"
                and (not prim_id or get_node_realm_id_in_memory(str(n["node_id"]), nodes_by_id) == prim_id)
                and not is_node_or_realm_hidden_in_memory(str(n["node_id"]), nodes_by_id)
            ]
            hub_pick = next(
                (
                    n for n in room_cands
                    if int(n.get("is_transit_hub") or 0) == 1
                    or int((nodes_by_id.get(str(n.get("parent_id") or "")) or {}).get("is_transit_hub") or 0) == 1
                ),
                room_cands[0] if room_cands else None,
            )
            if hub_pick:
                chosen_nid = str(hub_pick["node_id"])
            loc_str = format_tiered_location_in_memory(chosen_nid, nodes_by_id) if chosen_nid else ""
        else:
            loc_str = format_tiered_location_in_memory(chosen_nid, nodes_by_id) if chosen_nid else ""

        dest_realm = get_node_realm_in_memory(chosen_nid, nodes_by_id) if chosen_nid else None
        dest_rules = get_realm_rules(dest_realm) if dest_realm else {}
        extra_sql = ""
        params: list[Any] = [chosen_nid, loc_str, time.time()]
        if not dest_rules.get("restrict_companions"):
            try:
                ex_obj = json.loads(s_row["extra_json"] or "{}") if s_row["extra_json"] else {}
            except Exception:
                ex_obj = {}
            if isinstance(ex_obj, dict) and ex_obj.get("waiting_outside_companions"):
                ex_obj["waiting_outside_companions"] = []
                extra_sql = ", extra_json = ?"
                params.append(json.dumps(ex_obj, default=str))
        params.append(session_id)

        c.execute(
            f"UPDATE sessions SET current_node_id = ?, current_location = ?, focal_point = '', updated_at = ?{extra_sql} WHERE id = ?",
            tuple(params),
        )
        return True

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def _merge_node_state_flags(
    c: sqlite3.Connection,
    sid: int,
    node_id: str,
    patch: dict[str, Any],
    *,
    force_space_role: str | None = None,
    force_privacy: str | None = None,
    existing_row: dict[str, Any] | None = None,
) -> bool:
    row = (
        existing_row
        if existing_row is not None
        else c.execute(
            "SELECT state_json, space_role, privacy_level FROM world_nodes WHERE session_id = ? AND node_id = ? LIMIT 1",
            (sid, node_id),
        ).fetchone()
    )
    if not row:
        return False
    try:
        st = json.loads(row["state_json"] or "{}") if row["state_json"] else {}
        if not isinstance(st, dict):
            st = {}
    except (TypeError, ValueError):
        st = {}
    changed = False
    for k, v in patch.items():
        if st.get(k) != v:
            st[k] = v
            changed = True
    sets: list[str] = []
    params: list[Any] = []
    if changed:
        new_st_json = json.dumps(st)
        sets.append("state_json = ?")
        params.append(new_st_json)
        if existing_row is not None:
            existing_row["state_json"] = new_st_json
    if force_space_role and str(row["space_role"] or "").strip().lower() != force_space_role:
        sets.append("space_role = ?")
        params.append(force_space_role)
        if existing_row is not None:
            existing_row["space_role"] = force_space_role
        changed = True
    if force_privacy and str(row["privacy_level"] or "").strip().lower() != force_privacy:
        sets.append("privacy_level = ?")
        params.append(force_privacy)
        if existing_row is not None:
            existing_row["privacy_level"] = force_privacy
        changed = True
    if sets:
        params.extend([sid, node_id])
        c.execute(
            f"UPDATE world_nodes SET {', '.join(sets)} WHERE session_id = ? AND node_id = ?",
            tuple(params),
        )
    return changed


def ensure_session_patron_dwellings_seeded(
    session_id: int,
    scen_key: str = "anomalous_incursions",
    *,
    conn: sqlite3.Connection | None = None,
) -> dict[str, int]:
    """Idempotently seed isolated Patron containment chambers, intake wings, and wild dwelling flags."""
    if not session_id:
        return {"chambers_added": 0, "dwellings_tagged": 0, "intake_added": 0}
    from content.scenario_data import has_tag, is_anomalous_high_school_scenario
    from mechanics.magic.pacts.catalog import is_entity_contracts_scenario
    from mechanics.magic.pacts.dwellings import (
        INTAKE_WING_SPECS,
        VAULT_PARENT_NODE_IDS,
        WILD_DWELLING_ASSIGNMENTS,
        get_chamber_specs_for_scenario,
    )

    if not is_entity_contracts_scenario(scen_key):
        return {"chambers_added": 0, "dwellings_tagged": 0, "intake_added": 0}
    sid = int(session_id)
    allow_nsfw = bool(has_tag(scen_key, "nsfw"))
    is_hs = bool(is_anomalous_high_school_scenario(scen_key))
    chambers_added = 0
    dwellings_tagged = 0
    intake_added = 0

    def _run(c: sqlite3.Connection) -> dict[str, int]:
        nonlocal chambers_added, dwellings_tagged, intake_added
        rows = c.execute(
            "SELECT node_id, parent_id, category, access_tier, curfew_start_min, curfew_end_min, state_json, space_role, privacy_level FROM world_nodes WHERE session_id = ?",
            (sid,),
        ).fetchall()
        nodes_by_id = {str(r["node_id"]): dict(r) for r in rows if r["node_id"]}
        if not nodes_by_id:
            return {"chambers_added": 0, "dwellings_tagged": 0, "intake_added": 0}
        now = time.time()

        # 1. Intake wings for Freelancers (Public HQ) and Students (Occult Clubroom)
        for wing in INTAKE_WING_SPECS:
            scope = wing.get("scenarios", "")
            if scope == "high_school" and not is_hs:
                continue
            if scope == "incursions" and is_hs:
                # In anomalous_high_school, keep Freelancer wing too only if loc_agency_hq exists.
                pass
            wid = str(wing["node_id"])
            wpid = str(wing["parent_node_id"])
            if wpid not in nodes_by_id:
                continue
            if wid not in nodes_by_id:
                w_state = {
                    "space_role": wing.get("space_role", "wing"),
                    "privacy_level": wing.get("privacy_level", "private"),
                    "venue_profile": "none",
                    "is_intake_vault_wing": True,
                    "is_enclosed": 1,
                    "props": list(wing.get("props") or []),
                }
                w_state_json = json.dumps(w_state)
                c.execute(
                    """INSERT OR IGNORE INTO world_nodes
                       (session_id, node_id, parent_id, name, node_type, category, privacy_level,
                        is_enclosed, is_transit_hub, access_tier, atmosphere, is_dynamic, state_json,
                        created_at, space_role, created_turn)
                       VALUES (?, ?, ?, ?, 'ROOM', ?, ?, 1, 0, 'open', ?, 0, ?, ?, 'wing', 0)""",
                    (
                        sid, wid, wpid, wing["name"], wing.get("category", "restricted_facility"),
                        wing.get("privacy_level", "private"),
                        "Quiet warded intake corridor reserved for bonded anomaly containment.",
                        w_state_json, now,
                    ),
                )
                nodes_by_id[wid] = {
                    "node_id": wid, "parent_id": wpid, "category": wing.get("category", "restricted_facility"),
                    "access_tier": "open", "curfew_start_min": None, "curfew_end_min": None,
                    "state_json": w_state_json, "space_role": "wing", "privacy_level": wing.get("privacy_level", "private"),
                }
                intake_added += 1
            c.execute(
                """INSERT OR IGNORE INTO world_edges
                   (session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, sound_transmission, has_sightline)
                   VALUES (?, ?, ?, 1, 'door', 1, 'blocked', 0)""",
                (sid, wpid, wid),
            )
            c.execute(
                """INSERT OR IGNORE INTO world_edges
                   (session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, sound_transmission, has_sightline)
                   VALUES (?, ?, ?, 1, 'door', 1, 'blocked', 0)""",
                (sid, wid, wpid),
            )

        # 2. Mark vault parent nodes as container wings (`space_role="wing"`) so chambers nest cleanly
        for vp_id in VAULT_PARENT_NODE_IDS:
            if vp_id in nodes_by_id:
                _merge_node_state_flags(
                    c, sid, vp_id, {"space_role": "wing", "venue_profile": "none"},
                    force_space_role="wing",
                    existing_row=nodes_by_id[vp_id],
                )

        # 3. Dedicated isolated containment chamber per Patron
        for spec in get_chamber_specs_for_scenario(scen_key, is_nsfw=allow_nsfw):
            cid = str(spec["node_id"])
            pid = str(spec["parent_node_id"])
            if pid not in nodes_by_id:
                continue
            parent_row = nodes_by_id[pid]
            p_access = str(parent_row.get("access_tier") or "open")
            if spec.get("faction_gate") and p_access == "open":
                p_access = "restricted"
            ch_state = {
                "is_patron_dwelling": True,
                "no_ambient_npcs": True,
                "is_containment_chamber": bool(spec.get("is_containment_chamber", True)),
                "patron_id": str(spec.get("patron_id") or ""),
                "auction_cage_slot": spec.get("auction_cage_slot"),
                "faction_gate": str(spec.get("faction_gate") or ""),
                "venue_profile": "none",
                "privacy_level": "private",
                "is_discreet": True,
                "is_enclosed": 1,
                "sound_transmission": "blocked",
                "has_sightline": 0,
                "props": list(spec.get("props") or []),
            }
            if cid not in nodes_by_id:
                ch_state_json = json.dumps(ch_state)
                c.execute(
                    """INSERT OR IGNORE INTO world_nodes
                       (session_id, node_id, parent_id, name, node_type, category, privacy_level,
                        is_enclosed, is_transit_hub, access_tier, curfew_start_min, curfew_end_min,
                        atmosphere, is_dynamic, state_json, created_at, space_role, created_turn)
                       VALUES (?, ?, ?, ?, 'ROOM', ?, 'private', 1, 0, ?, ?, ?, ?, 0, ?, ?, 'room', 0)""",
                    (
                        sid, cid, pid, spec["name"],
                        str(parent_row.get("category") or "restricted_facility"),
                        p_access,
                        parent_row.get("curfew_start_min"),
                        parent_row.get("curfew_end_min"),
                        "Soundproofed containment chamber humming faintly behind ward-etched glass.",
                        ch_state_json, now,
                    ),
                )
                nodes_by_id[cid] = {
                    "node_id": cid, "parent_id": pid,
                    "category": parent_row.get("category") or "restricted_facility",
                    "access_tier": p_access,
                    "state_json": ch_state_json, "space_role": "room", "privacy_level": "private",
                }
                chambers_added += 1
            else:
                if _merge_node_state_flags(
                    c, sid, cid,
                    {
                        "is_patron_dwelling": True,
                        "no_ambient_npcs": True,
                        "is_containment_chamber": bool(spec.get("is_containment_chamber", True)),
                        "patron_id": str(spec.get("patron_id") or ""),
                        "auction_cage_slot": spec.get("auction_cage_slot"),
                        "faction_gate": str(spec.get("faction_gate") or ""),
                        "venue_profile": "none",
                        "sound_transmission": "blocked",
                        "has_sightline": 0,
                    },
                    force_privacy="private",
                    existing_row=nodes_by_id[cid],
                ):
                    dwellings_tagged += 1
            c.execute(
                """INSERT OR IGNORE INTO world_edges
                   (session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, sound_transmission, has_sightline)
                   VALUES (?, ?, ?, 1, 'soundproof', 1, 'blocked', 0)""",
                (sid, pid, cid),
            )
            c.execute(
                """INSERT OR IGNORE INTO world_edges
                   (session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, sound_transmission, has_sightline)
                   VALUES (?, ?, ?, 1, 'soundproof', 1, 'blocked', 0)""",
                (sid, cid, pid),
            )

        # 4. Tag existing isolated wild / campus mystery / folklore dwelling rooms
        for w_nid, w_meta in WILD_DWELLING_ASSIGNMENTS.items():
            if w_nid not in nodes_by_id:
                continue
            if _merge_node_state_flags(
                c, sid, w_nid,
                {
                    **w_meta,
                    "venue_profile": "none",
                    "privacy_level": "private",
                    "sound_transmission": "blocked",
                },
                force_privacy="private",
                existing_row=nodes_by_id[w_nid],
            ):
                dwellings_tagged += 1

        return {
            "chambers_added": chambers_added,
            "dwellings_tagged": dwellings_tagged,
            "intake_added": intake_added,
        }

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def ensure_contained_specimen_chamber_node(
    session_id: int,
    record: dict[str, Any],
    *,
    faction_archetype_key: str = "",
    scen_key: str = "anomalous_incursions",
    turn_number: int = 0,
    conn: sqlite3.Connection | None = None,
) -> str | None:
    """Materialize an isolated containment chamber for a captured sapient procedural anomaly."""
    if not session_id or not isinstance(record, dict):
        return None
    import hashlib
    from mechanics.magic.pacts.catalog import synthesize_procedural_sapient_patron
    from mechanics.magic.pacts.dwellings import resolve_capture_vault_parent_id

    patron = synthesize_procedural_sapient_patron(record, scenario_or_key=scen_key)
    if not patron:
        return None
    pid = str(patron.get("patron_id") or "").strip()
    raw_seed = str(record.get("anomaly_id") or record.get("id") or record.get("name") or pid)
    slug = hashlib.sha256(raw_seed.encode("utf-8", errors="ignore")).hexdigest()[:10]
    chamber_id = f"sub_contained_{slug}"
    parent_id = resolve_capture_vault_parent_id(faction_archetype_key, scenario_or_key=scen_key)
    sid = int(session_id)

    def _run(c: sqlite3.Connection) -> str | None:
        parent_row = c.execute(
            "SELECT node_id, category, access_tier FROM world_nodes WHERE session_id = ? AND node_id = ? LIMIT 1",
            (sid, parent_id),
        ).fetchone()
        if not parent_row:
            fallback_row = c.execute(
                "SELECT node_id, category, access_tier FROM world_nodes WHERE session_id = ? AND node_id IN ('loc_hq_freelancer_intake', 'sub_occult_warded_alcove', 'loc_hq_containment_sector') LIMIT 1",
                (sid,),
            ).fetchone()
            if not fallback_row:
                return None
            parent_row = fallback_row
        eff_parent = str(parent_row["node_id"])
        existing = c.execute(
            "SELECT 1 FROM world_nodes WHERE session_id = ? AND node_id = ? LIMIT 1",
            (sid, chamber_id),
        ).fetchone()
        if not existing:
            spec_label = f"Containment Chamber — Specimen {slug[:4].upper()}"
            st = {
                "is_patron_dwelling": True,
                "no_ambient_npcs": True,
                "is_containment_chamber": True,
                "patron_id": pid,
                "contained_specimen_id": raw_seed,
                "faction_gate": str(faction_archetype_key or ""),
                "venue_profile": "none",
                "privacy_level": "private",
                "is_enclosed": 1,
                "sound_transmission": "blocked",
                "has_sightline": 0,
                "props": ["Warded Containment Glass", "Specimen Stabilization Pedestal", "Salt Boundary Ring"],
            }
            c.execute(
                """INSERT OR IGNORE INTO world_nodes
                   (session_id, node_id, parent_id, name, node_type, category, privacy_level,
                    is_enclosed, is_transit_hub, access_tier, atmosphere, is_dynamic, state_json,
                    created_at, space_role, created_turn)
                   VALUES (?, ?, ?, ?, 'ROOM', ?, 'private', 1, 0, ?, ?, 1, ?, ?, 'room', ?)""",
                (
                    sid, chamber_id, eff_parent, spec_label,
                    str(parent_row["category"] or "restricted_facility"),
                    str(parent_row["access_tier"] or "open"),
                    "Sealed containment cell housing a captured sapient anomaly.",
                    json.dumps(st), time.time(), max(0, int(turn_number or 0)),
                ),
            )
        c.execute(
            """INSERT OR IGNORE INTO world_edges
               (session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, sound_transmission, has_sightline)
               VALUES (?, ?, ?, 1, 'soundproof', 1, 'blocked', 0)""",
            (sid, eff_parent, chamber_id),
        )
        c.execute(
            """INSERT OR IGNORE INTO world_edges
               (session_id, from_node_id, to_node_id, travel_minutes, edge_type, is_bidirectional, sound_transmission, has_sightline)
               VALUES (?, ?, ?, 1, 'soundproof', 1, 'blocked', 0)""",
            (sid, chamber_id, eff_parent),
        )
        return chamber_id

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)





