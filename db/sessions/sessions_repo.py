from __future__ import annotations
from contextlib import nullcontext
import copy
import hashlib
from typing import Callable, Optional, Any, Mapping
import db
import json
import logging
import re
import secrets
import time

log = logging.getLogger(__name__)
import sqlite3
from content import character_data as cd
from mechanics.system.text_bounds import (
    MAX_ACTIVE_SESSION_SLOTS,
    MAX_PARTY_SIZE,
    MAX_TEMP_COMPANIONS,
)
from ..core import *
from ..core import _delete_session_records, _to_str, _sanitize_npcs_list, _json_dataclass_default
from ..core.registry import get_purge_specs, get_simple_rollback_specs
from .settings import (
    normalize_dialogue_mode,
    normalize_narration_style,
    normalize_narrative_pacing,
)

_INVITE_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def generate_invite_code(length: int = 8) -> str:
    """Generate an unambiguous uppercase alphanumeric invite code (excluding 0/O/1/I/L)."""
    n = max(4, int(length or 8))
    return "".join(secrets.choice(_INVITE_CODE_ALPHABET) for _ in range(n))


def _pick_unique_invite_code(conn: sqlite3.Connection, *, exclude_code: str = "") -> str:
    excl = str(exclude_code or "").strip().upper()
    for _ in range(32):
        cand = generate_invite_code()
        if cand == excl:
            continue
        exists = conn.execute(
            "SELECT 1 FROM sessions WHERE invite_code = ? AND status IN ('waiting', 'active') LIMIT 1",
            (cand,),
        ).fetchone()
        if exists is None:
            return cand
    return generate_invite_code(10)


def generate_unique_invite_code(conn: Optional[sqlite3.Connection] = None, *, exclude_code: str = "") -> str:
    """Generate a unique co-op invite code not currently in use by any active/waiting session."""
    if conn is not None:
        return _pick_unique_invite_code(conn, exclude_code=exclude_code)
    with get_conn() as active_conn:
        return _pick_unique_invite_code(active_conn, exclude_code=exclude_code)


def create_session(host_user_id: int, mode: str, capacity: int, verbosity: str,
                    dialogue_mode: str, image_gen_enabled: int | bool = 0,
                    scenario: str = "fantasy",
                    show_percentages: int = 1, language: str = "en",
                    narration_language: str = None,
                    character_id: int = None, slot: int = 1,
                    schema_epoch: int = 2,
                    narrative_pacing: Optional[str] = None,
                    show_enemy_hp: int = 1,
                    show_enemy_intent: int = 1,
                    show_social_meter: int = 0,
                    is_public: int | bool = 0,
                    invite_code: Optional[str] = None,
                    season_length: int = 21,
                    seasonal_mechanics_intensity: Optional[str] = None,
                    calendar_anchor: Optional[dict] = None,
                    world_seed: Optional[int] = None) -> int:
    from mechanics.world.calendar import (
        DEFAULT_SEASONAL_INTENSITY,
        normalize_season_length,
        normalize_seasonal_intensity,
    )
    if slot is None:
        eff_slot = 1
    elif isinstance(slot, bool):
        raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).")
    else:
        try:
            eff_slot = int(slot)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).") from exc
        if not (1 <= eff_slot <= MAX_ACTIVE_SESSION_SLOTS):
            raise ValueError(f"Invalid campaign slot (must be 1–{MAX_ACTIVE_SESSION_SLOTS}).")
    status = "active" if capacity <= 1 else "waiting"
    eff_narr_lang = narration_language or language or "en"
    if narrative_pacing is not None and str(narrative_pacing).strip() != "":
        eff_pacing = normalize_narrative_pacing(narrative_pacing)
        eff_verbosity = (
            "normal"
            if str(verbosity or "").strip().lower() in ("concise", "direct")
            else normalize_narration_style(verbosity)
        )
    else:
        eff_verbosity = normalize_narration_style(verbosity, allow_legacy_concise=True)
        eff_pacing = normalize_narrative_pacing(None, verbosity=verbosity)
    eff_dialogue = normalize_dialogue_mode(dialogue_mode)
    if isinstance(image_gen_enabled, bool):
        eff_img_gen = 1 if image_gen_enabled else 0
    elif isinstance(image_gen_enabled, str):
        s_mode = image_gen_enabled.strip().lower()
        if s_mode in ("2", "on_demand", "ondemand"):
            eff_img_gen = 2
        elif s_mode in ("1", "auto", "true", "yes", "on"):
            eff_img_gen = 1
        else:
            eff_img_gen = 0
    else:
        try:
            parsed_img = int(image_gen_enabled)
        except (TypeError, ValueError):
            parsed_img = 0
        eff_img_gen = parsed_img if parsed_img in (0, 1, 2) else (1 if parsed_img else 0)
    is_coop = int(capacity or 1) > 1 or str(mode or "solo").strip().lower() != "solo"
    eff_public = 1 if (is_public and is_coop) else 0
    with get_conn() as conn:
        if invite_code is not None:
            eff_invite = re.sub(r"[\s-]+", "", str(invite_code).strip()).upper()
        elif is_coop:
            eff_invite = _pick_unique_invite_code(conn)
        else:
            eff_invite = ""
        eff_season_length = normalize_season_length(season_length)
        cal_state: dict[str, Any] = {}
        if seasonal_mechanics_intensity is not None:
            cal_state["seasonal_mechanics_intensity"] = normalize_seasonal_intensity(
                seasonal_mechanics_intensity
            )
        elif host_user_id:
            try:
                u_int_row = conn.execute(
                    "SELECT seasonal_mechanics_intensity FROM user_settings WHERE user_id=?",
                    (host_user_id,),
                ).fetchone()
                if u_int_row and u_int_row["seasonal_mechanics_intensity"] is not None:
                    norm_host_int = normalize_seasonal_intensity(
                        u_int_row["seasonal_mechanics_intensity"]
                    )
                    if norm_host_int != DEFAULT_SEASONAL_INTENSITY:
                        cal_state["seasonal_mechanics_intensity"] = norm_host_int
            except sqlite3.OperationalError:
                pass
        if isinstance(calendar_anchor, dict) and calendar_anchor:
            raw_anchor = (
                calendar_anchor["anchor"]
                if isinstance(calendar_anchor.get("anchor"), dict)
                else calendar_anchor
            )
            if raw_anchor:
                cal_state["anchor"] = copy.deepcopy(raw_anchor)
        eff_cal_state_json = json.dumps(cal_state) if cal_state else "{}"
        eff_world_seed = int(world_seed) if world_seed is not None else (secrets.randbits(63) or 1)
        cur = conn.execute(
            """INSERT INTO sessions (mode, capacity, status, turn_order, current_turn_index,
                                      choices_json, history_json, pending_picks_json,
                                      current_location, nearby_enemies_json, current_npcs_json,
                                      verbosity, narrative_pacing, dialogue_mode, image_gen_enabled,
                                      scenario, host_user_id, created_at, updated_at,
                                      show_percentages, show_enemy_hp, show_enemy_intent, show_social_meter,
                                      language, narration_language, character_id, slot, schema_epoch,
                                      invite_code, is_public, season_length, calendar_state_json, world_seed)
               VALUES (?,?,?,?,0,'[]','[]','{}','','[]','[]',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (mode, capacity, status, json.dumps([host_user_id]), eff_verbosity, eff_pacing,
             eff_dialogue, eff_img_gen,
             scenario, host_user_id, time.time(), time.time(),
             1 if show_percentages else 0, 1 if show_enemy_hp else 0, 1 if show_enemy_intent else 0,
             1 if show_social_meter else 0,
             language or eff_narr_lang, eff_narr_lang, character_id, eff_slot, schema_epoch,
             eff_invite, eff_public, eff_season_length, eff_cal_state_json, eff_world_seed),
        )
        session_id = cur.lastrowid
        conn.execute("INSERT INTO session_members (session_id, user_id, joined_at) VALUES (?,?,?)",
                      (session_id, host_user_id, time.time()))
        if character_id:
            conn.execute("UPDATE characters SET active_session_id=? WHERE id=?",
                          (session_id, character_id))
        else:
            conn.execute("UPDATE characters SET active_session_id=? WHERE user_id=? AND is_active=1",
                          (session_id, host_user_id))
    return session_id

def join_session(session_id: int, user_id: int) -> dict:
    session = db.get_session(session_id)
    if not session:
        raise ValueError("That session no longer exists.")
    if session["status"] != "waiting":
        raise ValueError("That game is no longer accepting players.")
    members = get_session_members(session_id)
    if user_id in members:
        raise ValueError("You're already in this game.")
    if len(members) >= session["capacity"]:
        raise ValueError("That game is already full.")

    turn_order = list(session["turn_order"])
    turn_order.append(user_id)
    new_status = "active" if len(turn_order) >= session["capacity"] else "waiting"

    with get_conn() as conn:
        conn.execute("INSERT INTO session_members (session_id, user_id, joined_at) VALUES (?,?,?)",
                      (session_id, user_id, time.time()))
        conn.execute("UPDATE sessions SET turn_order=?, status=?, updated_at=? WHERE id=?",
                      (json.dumps(turn_order), new_status, time.time(), session_id))
        conn.execute("UPDATE characters SET active_session_id=? WHERE user_id=? AND is_active=1",
                      (session_id, user_id))
    return db.get_session(session_id)

def _hydrate_session_row(row: Any, conn: sqlite3.Connection, *, include_heavy_state: bool = True) -> dict:
    """Hydrates a raw SQLite `sessions` row into the canonical dictionary shape."""
    from mechanics.world.calendar import normalize_season_length
    d = dict(row)
    sid = int(d["id"])
    d["turn_order"] = json.loads(d["turn_order"] or "[]")
    d["choices"] = json.loads(d.pop("choices_json") or "[]")
    d["history"] = json.loads(d.pop("history_json") or "[]")
    d["pending_picks"] = json.loads(d.pop("pending_picks_json") or "{}")
    enemies_raw = d.pop("nearby_enemies_json", None) or "[]"
    d["nearby_enemies"] = json.loads(enemies_raw if isinstance(enemies_raw, str) else json.dumps(enemies_raw))
    d["current_npcs"] = json.loads(d.pop("current_npcs_json") or "[]")
    raw_merchant_str = d.pop("merchant_json", None) or "{}"
    uow_cache_set(("session_merchant_json", sid), raw_merchant_str, conn=conn)
    d["merchant"] = json.loads(raw_merchant_str)
    raw_phys_str = d.pop("physical_state_json", None) or "{}"
    uow_cache_set(("session_physical_state_json", sid), raw_phys_str, conn=conn)
    if include_heavy_state:
        try:
            from mechanics.characters.physical_state import materialize_session_physical_state
            mat_phys = materialize_session_physical_state(sid, conn=conn)
            d["physical_state"] = mat_phys if mat_phys else json.loads(raw_phys_str)
        except Exception:
            d["physical_state"] = json.loads(raw_phys_str)
    else:
        d["physical_state"] = json.loads(raw_phys_str)
    raw_last_turn_snap = d.pop("last_turn_snapshot_json", None)
    d["last_turn_snapshot"] = json.loads(raw_last_turn_snap or "{}")
    d["combat_threat_ledger"] = json.loads(d.pop("combat_threat_ledger_json", None) or "{}")
    d["combat_boss_telegraph"] = json.loads(d.pop("combat_boss_telegraph_json", None) or "{}")
    d["party_npcs"] = json.loads(d.pop("party_npcs_json", None) or "[]")
    uow_cache_set(("session_party_npcs", sid), d["party_npcs"], conn=conn, copy_value=True)
    raw_party_cds = d.pop("party_recruit_cooldowns_json", None)
    raw_conf_cds = d.pop("confession_cooldowns_json", None)
    d["party_recruit_cooldowns"] = json.loads(raw_party_cds or "{}")
    d["confession_cooldowns"] = json.loads(raw_conf_cds or "{}")
    d["phone_social_state"] = json.loads(d.pop("phone_social_state_json", None) or "{}")
    d["scenario"] = d.get("scenario") or "fantasy"
    d["schema_epoch"] = int(d.get("schema_epoch") or 1)
    raw_verb = d.get("verbosity")
    eff_pacing = normalize_narrative_pacing(d.get("narrative_pacing"), verbosity=raw_verb)
    d["narrative_pacing"] = eff_pacing
    d["verbosity"] = normalize_narration_style(
        raw_verb, allow_legacy_concise=(eff_pacing == "concise")
    )
    d["dialogue_mode"] = normalize_dialogue_mode(d.get("dialogue_mode"))
    d.setdefault("show_enemy_hp", 1)
    d.setdefault("show_enemy_intent", 1)
    d.setdefault("show_social_meter", 0)
    d["invite_code"] = str(d.get("invite_code") or "")
    d["is_public"] = int(d.get("is_public") or 0)
    d["season_length"] = normalize_season_length(d.get("season_length"))
    try:
        _cal_parsed = json.loads(d.pop("calendar_state_json", None) or "{}")
        d["calendar_state"] = _cal_parsed if isinstance(_cal_parsed, dict) else {}
    except Exception:
        d["calendar_state"] = {}
    d["dialogue_partners"] = []
    raw_dp = d.get("dialogue_partner")
    if raw_dp:
        try:
            parsed_dp = json.loads(raw_dp)
            if isinstance(parsed_dp, list):
                d["dialogue_partners"] = [str(x) for x in parsed_dp if x]
            elif isinstance(parsed_dp, str):
                d["dialogue_partners"] = [parsed_dp]
            else:
                d["dialogue_partners"] = [str(raw_dp)]
        except Exception:
            d["dialogue_partners"] = [str(raw_dp)]
    d["dialogue_partner"] = d["dialogue_partners"][0] if d["dialogue_partners"] else None

    # Enrich with Spatial Graph Node data
    node_id = d.get("current_node_id")
    if node_id:
        from ..world import format_node_tiered_location, get_world_node

        node = get_world_node(sid, node_id, conn=conn)
        if node:
            d["current_world_node"] = node
            if not d.get("current_location"):
                d["current_location"] = format_node_tiered_location(sid, node_id, conn=conn) or node["name"]

    raw_extra_for_meta = d.get("extra_json") or "{}"
    extra_dict_cache: dict = {}
    if "extra_json" in d:
        extra_raw = d.pop("extra_json", None) or "{}"
        try:
            extra_dict = json.loads(extra_raw if isinstance(extra_raw, str) else json.dumps(extra_raw))
            if isinstance(extra_dict, dict):
                extra_dict_cache = extra_dict
                d.update(extra_dict)
        except Exception:
            extra_dict_cache = {}
        uow_cache_set(("session_extra_dict", sid), extra_dict_cache, conn=conn, copy_value=True)
    if include_heavy_state:
        from content.scenario_data import is_anomalous_incursions_scenario

        _has_anom_extra = any(
            k in d
            for k in (
                "anomaly_field_log",
                "anomalous_vault_requisitions",
                "anomalous_vault_log",
                "contained_anomalies_log",
            )
        )
        if _has_anom_extra or is_anomalous_incursions_scenario(d.get("scenario")):
            from ..dossiers import hydrate_session_anomaly_records

            hydrate_session_anomaly_records(sid, d, conn=conn)
    if "daily_incursions" in d and "daily_breaches" not in d:
        d["daily_breaches"] = d["daily_incursions"]
    if "stealth_state" not in d or not isinstance(d["stealth_state"], dict):
        from mechanics.stealth import init_stealth_state
        d["stealth_state"] = init_stealth_state(False)
    else:
        from mechanics.stealth.core import _normalize_stealth_state
        _normalize_stealth_state(d["stealth_state"])
    s_day = int(d["current_day"]) if d.get("current_day") is not None else 1
    s_min = int(d["current_minute"]) if d.get("current_minute") is not None else 480
    s_awake = int(d["consecutive_days_awake"]) if d.get("consecutive_days_awake") is not None else 0
    uow_cache_set(("session_time", sid), (s_day, s_min, s_awake), conn=conn)
    uow_cache_set(("session_turn_snapshot_meta", sid), (int(d.get("turn_count") or 0), raw_last_turn_snap), conn=conn)
    uow_cache_set(("session_cooldowns", sid), (raw_party_cds, raw_conf_cds, s_day, s_min), conn=conn)
    uow_cache_set(("session_last_digested_turn", sid), int(d.get("last_digested_turn") or 0), conn=conn)
    uow_cache_set(("session_chapter", sid), int(d.get("current_chapter") or 1), conn=conn)
    uow_cache_set(("session_schema_epoch", sid), int(d.get("schema_epoch") or 1), conn=conn)
    uow_cache_set(
        ("session_contact_enrich_meta", sid),
        (d["scenario"], d.get("narrative") or "", raw_extra_for_meta),
        conn=conn,
    )
    try:
        raw_goals = d.get("campaign_end_goals_json")
        parsed_goals = json.loads(raw_goals) if raw_goals else []
        if not isinstance(parsed_goals, list):
            parsed_goals = []
    except Exception:
        parsed_goals = []
    uow_cache_set(("campaign_goals", sid), parsed_goals, conn=conn, copy_value=True)
    try:
        raw_cdig = d.get("chapter_digest_json")
        parsed_cdig = json.loads(raw_cdig or "[]")
        if not isinstance(parsed_cdig, list):
            parsed_cdig = []
    except Exception:
        parsed_cdig = []
    uow_cache_set(("chapter_digest", sid), parsed_cdig, conn=conn)
    try:
        raw_wc = d.get("recent_witness_catches_json")
        wc_list = json.loads(raw_wc or "[]") if raw_wc else []
        if not isinstance(wc_list, list):
            wc_list = []
    except Exception:
        wc_list = []
    try:
        raw_ng = d.get("npc_gossip_shared_today_json")
        ng_dict = json.loads(raw_ng or "{}") if raw_ng else {}
        if not isinstance(ng_dict, dict):
            ng_dict = {}
    except Exception:
        ng_dict = {}
    uow_cache_set(
        ("session_world_pity_state", sid),
        {
            "event_pity_counter": float(d.get("event_pity_counter") or 0.0),
            "rumor_pity_counter": float(d.get("rumor_pity_counter") or 0.0),
            "minor_event_pity_counter": float(d.get("minor_event_pity_counter") or 0.0),
            "player_scandal_cooldown_until_day": int(d.get("player_scandal_cooldown_until_day") or 0),
            "recent_witness_catches": wc_list,
            "npc_gossip_shared_today": ng_dict,
        },
        conn=conn,
    )
    meta_snap = {
        k: d[k]
        for k in (
            "id", "mode", "capacity", "status", "turn_order", "current_turn_index",
            "scene_title", "current_location", "current_node_id", "focal_point",
            "current_day", "current_minute", "consecutive_days_awake",
            "current_chapter", "campaign_end_goals_json",
            "nearby_enemies", "current_npcs", "party_npcs",
            "verbosity", "narrative_pacing", "dialogue_mode",
            "image_gen_enabled",
            "scenario", "dialogue_partner", "dialogue_partners", "host_user_id",
            "created_at", "updated_at",
            "faction_reinforcements_used", "show_percentages", "show_enemy_hp", "show_enemy_intent", "show_social_meter",
            "language", "narration_language", "scene_image_url", "character_id", "slot", "schema_epoch",
            "turn_count", "last_digested_turn", "invite_code", "is_public",
            "season_length", "calendar_state", "world_seed",
        )
        if k in d
    }
    meta_snap["temporary_companions"] = _parse_json_list_fast(d.get("temporary_companions_json"))
    uow_cache_set(("session_temp_companions", sid), meta_snap["temporary_companions"], conn=conn, copy_value=True)
    if extra_dict_cache:
        for ek, ev in extra_dict_cache.items():
            if ek != "_turn_location_snapshots":
                meta_snap[ek] = ev
    if "daily_incursions" in meta_snap and "daily_breaches" not in meta_snap:
        meta_snap["daily_breaches"] = meta_snap["daily_incursions"]
    uow_cache_set(("session_meta", sid, False), meta_snap, conn=conn, copy_value=True)
    if not node_id or "current_world_node" in d:
        if "current_world_node" in d:
            meta_snap_wn = dict(meta_snap)
            meta_snap_wn["current_world_node"] = d["current_world_node"]
        else:
            meta_snap_wn = meta_snap
        uow_cache_set(("session_meta", sid, True), meta_snap_wn, conn=conn, copy_value=True)
    return d


def get_session(session_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            return None
        return _hydrate_session_row(row, conn)


_SESSION_META_COLUMNS = (
    "id, mode, capacity, status, turn_order, current_turn_index, "
    "scene_title, current_location, current_node_id, focal_point, "
    "current_day, current_minute, consecutive_days_awake, "
    "current_chapter, campaign_end_goals_json, "
    "nearby_enemies_json, current_npcs_json, party_npcs_json, "
    "temporary_companions_json, "
    "verbosity, narrative_pacing, dialogue_mode, "
    "image_gen_enabled, "
    "scenario, dialogue_partner, host_user_id, "
    "created_at, updated_at, extra_json, "
    "faction_reinforcements_used, show_percentages, show_enemy_hp, show_enemy_intent, show_social_meter, "
    "language, narration_language, scene_image_url, character_id, slot, schema_epoch, "
    "turn_count, last_digested_turn, invite_code, is_public, season_length, calendar_state_json, world_seed, "
    "merchant_json, party_recruit_cooldowns_json, confession_cooldowns_json, "
    "event_pity_counter, rumor_pity_counter, minor_event_pity_counter, "
    "player_scandal_cooldown_until_day, recent_witness_catches_json, npc_gossip_shared_today_json"
)


def _parse_json_list_fast(raw: Any) -> list:
    if raw is None or raw == "" or raw == "[]":
        return []
    if isinstance(raw, str):
        return json.loads(raw)
    return json.loads(json.dumps(raw))


def _hydrate_session_meta_row(row: Any, conn: sqlite3.Connection, *, include_world_node: bool = False) -> dict:
    """Hydrates lightweight scalar/metadata session columns without heavy JSON blobs or normalized materialization."""
    from mechanics.world.calendar import normalize_season_length
    d = dict(row)
    sid = int(d["id"])
    d["turn_order"] = _parse_json_list_fast(d.get("turn_order"))
    d["nearby_enemies"] = _parse_json_list_fast(d.pop("nearby_enemies_json", None))
    d["current_npcs"] = _parse_json_list_fast(d.pop("current_npcs_json", None))
    d["party_npcs"] = _parse_json_list_fast(d.pop("party_npcs_json", None))
    d["temporary_companions"] = _parse_json_list_fast(d.pop("temporary_companions_json", None))
    uow_cache_set(("session_party_npcs", sid), d["party_npcs"], conn=conn, copy_value=True)
    uow_cache_set(("session_temp_companions", sid), d["temporary_companions"], conn=conn, copy_value=True)
    d["scenario"] = d.get("scenario") or "fantasy"
    d["schema_epoch"] = int(d.get("schema_epoch") or 1)
    raw_verb = d.get("verbosity")
    eff_pacing = normalize_narrative_pacing(d.get("narrative_pacing"), verbosity=raw_verb)
    d["narrative_pacing"] = eff_pacing
    d["verbosity"] = normalize_narration_style(
        raw_verb, allow_legacy_concise=(eff_pacing == "concise")
    )
    d["dialogue_mode"] = normalize_dialogue_mode(d.get("dialogue_mode"))
    d.setdefault("show_enemy_hp", 1)
    d.setdefault("show_enemy_intent", 1)
    d.setdefault("show_social_meter", 0)
    d["invite_code"] = str(d.get("invite_code") or "")
    d["is_public"] = int(d.get("is_public") or 0)
    d["season_length"] = normalize_season_length(d.get("season_length"))
    try:
        _cal_parsed_meta = json.loads(d.pop("calendar_state_json", None) or "{}")
        d["calendar_state"] = _cal_parsed_meta if isinstance(_cal_parsed_meta, dict) else {}
    except Exception:
        d["calendar_state"] = {}
    d["dialogue_partners"] = []
    raw_dp = d.get("dialogue_partner")
    if raw_dp:
        if isinstance(raw_dp, str) and not raw_dp.lstrip().startswith(("[", '"')):
            d["dialogue_partners"] = [raw_dp]
        else:
            try:
                parsed_dp = json.loads(raw_dp)
                if isinstance(parsed_dp, list):
                    d["dialogue_partners"] = [str(x) for x in parsed_dp if x]
                elif isinstance(parsed_dp, str):
                    d["dialogue_partners"] = [parsed_dp]
                else:
                    d["dialogue_partners"] = [str(raw_dp)]
            except Exception:
                d["dialogue_partners"] = [str(raw_dp)]
    d["dialogue_partner"] = d["dialogue_partners"][0] if d["dialogue_partners"] else None

    node_id = d.get("current_node_id")
    if include_world_node and node_id:
        from ..world import format_node_tiered_location, get_world_node

        node = get_world_node(sid, node_id, conn=conn)
        if node:
            d["current_world_node"] = node
            if not d.get("current_location"):
                d["current_location"] = format_node_tiered_location(sid, node_id, conn=conn) or node["name"]

    if "extra_json" in d:
        extra_raw = d.pop("extra_json", None)
        extra_dict_cache: dict = {}
        if extra_raw and extra_raw != "{}":
            try:
                extra_dict = json.loads(extra_raw if isinstance(extra_raw, str) else json.dumps(extra_raw))
                if isinstance(extra_dict, dict):
                    extra_dict_cache = extra_dict
                    d.update(extra_dict)
            except Exception:
                extra_dict_cache = {}
        uow_cache_set(("session_extra_dict", sid), extra_dict_cache, conn=conn, copy_value=True)
    d.pop("_turn_location_snapshots", None)
    if "daily_incursions" in d and "daily_breaches" not in d:
        d["daily_breaches"] = d["daily_incursions"]
    raw_merchant_m = d.pop("merchant_json", None) or "{}"
    uow_cache_set(("session_merchant_json", sid), raw_merchant_m, conn=conn)
    raw_party_cds_m = d.pop("party_recruit_cooldowns_json", None)
    raw_conf_cds_m = d.pop("confession_cooldowns_json", None)
    s_day_m = int(d["current_day"]) if d.get("current_day") is not None else 1
    s_min_m = int(d["current_minute"]) if d.get("current_minute") is not None else 480
    uow_cache_set(("session_cooldowns", sid), (raw_party_cds_m, raw_conf_cds_m, s_day_m, s_min_m), conn=conn)
    ev_pity_m = d.pop("event_pity_counter", 0.0)
    rum_pity_m = d.pop("rumor_pity_counter", 0.0)
    min_pity_m = d.pop("minor_event_pity_counter", 0.0)
    scandal_cd_m = d.pop("player_scandal_cooldown_until_day", 0)
    raw_wc_m = d.pop("recent_witness_catches_json", None)
    raw_ng_m = d.pop("npc_gossip_shared_today_json", None)
    try:
        wc_list_m = json.loads(raw_wc_m or "[]") if raw_wc_m else []
        if not isinstance(wc_list_m, list):
            wc_list_m = []
    except Exception:
        wc_list_m = []
    try:
        ng_dict_m = json.loads(raw_ng_m or "{}") if raw_ng_m else {}
        if not isinstance(ng_dict_m, dict):
            ng_dict_m = {}
    except Exception:
        ng_dict_m = {}
    uow_cache_set(
        ("session_world_pity_state", sid),
        {
            "event_pity_counter": float(ev_pity_m or 0.0),
            "rumor_pity_counter": float(rum_pity_m or 0.0),
            "minor_event_pity_counter": float(min_pity_m or 0.0),
            "player_scandal_cooldown_until_day": int(scandal_cd_m or 0),
            "recent_witness_catches": wc_list_m,
            "npc_gossip_shared_today": ng_dict_m,
        },
        conn=conn,
    )
    uow_cache_set(
        ("session_time", sid),
        (
            s_day_m,
            s_min_m,
            int(d["consecutive_days_awake"]) if d.get("consecutive_days_awake") is not None else 0,
        ),
        conn=conn,
    )
    uow_cache_set(("session_last_digested_turn", sid), int(d.get("last_digested_turn") or 0), conn=conn)
    uow_cache_set(("session_chapter", sid), int(d.get("current_chapter") or 1), conn=conn)
    uow_cache_set(("session_schema_epoch", sid), int(d.get("schema_epoch") or 1), conn=conn)
    try:
        raw_goals_m = d.get("campaign_end_goals_json")
        parsed_goals_m = json.loads(raw_goals_m) if raw_goals_m else []
        if not isinstance(parsed_goals_m, list):
            parsed_goals_m = []
    except Exception:
        parsed_goals_m = []
    uow_cache_set(("campaign_goals", sid), parsed_goals_m, conn=conn, copy_value=True)
    return d


def get_session_meta(session_id: int, *, include_world_node: bool = False) -> dict | None:
    """Fetches lightweight scalar/metadata columns for a session without heavy JSON blobs or normalized materialization."""
    if not session_id:
        return None
    cache_key = ("session_meta", int(session_id), bool(include_world_node))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    with get_conn() as conn:
        row = conn.execute(
            f"SELECT {_SESSION_META_COLUMNS} FROM sessions WHERE id=?",
            (session_id,),
        ).fetchone()
        res = (
            _hydrate_session_meta_row(row, conn, include_world_node=include_world_node)
            if row
            else None
        )
    uow_cache_set(cache_key, res, copy_value=True)
    return res


def _coerce_world_seed(raw: Any, fallback_session_id: int) -> int:
    """Normalize an int or string world_seed (e.g. test overrides) into a stable positive int."""
    if raw is not None and not isinstance(raw, bool):
        if isinstance(raw, int):
            if raw != 0:
                return abs(raw)
        else:
            s_val = str(raw).strip()
            if s_val:
                try:
                    n_val = int(s_val)
                    if n_val != 0:
                        return abs(n_val)
                except ValueError:
                    h_val = int(hashlib.sha256(s_val.encode("utf-8")).hexdigest()[:16], 16)
                    return (h_val & ((1 << 63) - 1)) or 1
    return int(fallback_session_id or 1)


def get_session_world_seed(session_id: int, *, session: Optional[Mapping[str, Any]] = None) -> int:
    """Return the session's stable procedural `world_seed` (falling back to `session_id` for legacy NULL saves)."""
    sid = int(session_id or 0)
    if isinstance(session, Mapping) and session.get("world_seed") is not None:
        return _coerce_world_seed(session.get("world_seed"), sid)
    if sid <= 0:
        return 1
    cache_key = ("session_world_seed", sid)
    hit, cached = uow_cache_get(cache_key)
    if hit and cached is not None:
        return int(cached)
    meta = get_session_meta(sid)
    raw = (meta or {}).get("world_seed") if isinstance(meta, Mapping) else None
    val = _coerce_world_seed(raw, sid)
    uow_cache_set(cache_key, val)
    return val


def get_session_members(session_id: int) -> list:
    if not session_id:
        return []
    sid = int(session_id)
    hit, cached = uow_cache_get(("session_members", sid))
    if hit:
        return list(cached)
    with get_conn() as conn:
        rows = conn.execute("SELECT user_id FROM session_members WHERE session_id=?",
                             (session_id,)).fetchall()
        out = [r["user_id"] for r in rows]
        uow_cache_set(("session_members", sid), list(out), conn=conn)
        return out

def add_session_member(session_id: int, user_id: int):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO session_members (session_id, user_id, joined_at) VALUES (?,?,?)",
                     (session_id, user_id, time.time()))

def set_session_active(session_id: int, turn_order: list = None):
    kwargs = {"status": "active"}
    if turn_order is not None:
        kwargs["turn_order"] = json.dumps(turn_order, default=str) if isinstance(turn_order, list) else str(turn_order)
    update_session(session_id, **kwargs)


def get_character_sessions(character_id: int) -> list[dict]:
    """Returns all active/waiting sessions belonging to a character, ordered by slot (1..MAX_ACTIVE_SESSION_SLOTS)."""
    if not character_id:
        return []
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM sessions 
               WHERE character_id = ? AND status IN ('active', 'waiting')
               ORDER BY slot ASC, id DESC""",
            (character_id,)
        ).fetchall()
        return [_hydrate_session_row(r, conn, include_heavy_state=False) for r in rows]

def get_character_session_in_slot(character_id: int, slot: int) -> dict | None:
    """Returns the active session for a character in a specific slot (1..MAX_ACTIVE_SESSION_SLOTS)."""
    if not character_id or slot is None or isinstance(slot, bool):
        return None
    try:
        slot_num = int(slot)
    except (TypeError, ValueError):
        return None
    if not (1 <= slot_num <= MAX_ACTIVE_SESSION_SLOTS):
        return None
    with get_conn() as conn:
        row = conn.execute(
            """SELECT * FROM sessions 
               WHERE character_id = ? AND slot = ? AND status IN ('active', 'waiting')
               ORDER BY id DESC LIMIT 1""",
            (character_id, slot_num)
        ).fetchone()
        return _hydrate_session_row(row, conn) if row else None

def get_active_session_id_for_user(user_id: int):
    char = db.get_character(user_id)
    if not char:
        return None
    session_id = char.get("active_session_id")
    if session_id:
        session = db.get_session(session_id)
        if session and session.get("status") in ("active", "waiting"):
            return session_id
        # Session is finished or missing -- clear stale reference on active character
        if not is_in_readonly_uow():
            with get_conn() as conn:
                conn.execute("UPDATE characters SET active_session_id=NULL WHERE id=?", (char["id"],))
    return None

def save_session_scene(session_id: int, scene_title: str, narrative: str, choices: list, history: list,
                        location: str = None, nearby_enemies: list = None, current_npcs: list = None,
                        physical_state: dict = None,
                        dialogue_partner: str = "__NOOP__",
                        current_node_id: str = None,
                        focal_point: str = None,
                        scene_image_url: str = None,
                        combat_threat_ledger: dict = None,
                        combat_boss_telegraph: dict = None,
                        *,
                        preloaded_extra: dict | None = None):
    clean_narrative = _to_str(narrative)
    if clean_narrative:
        from game_engine.text.keywords import (
            sanitize_internal_tags_and_raw_stats,
            sanitize_meta_objective_leaks,
        )
        clean_narrative = sanitize_meta_objective_leaks(
            sanitize_internal_tags_and_raw_stats(clean_narrative)
        )

    fields = {
        "scene_title": _to_str(scene_title),
        "narrative": clean_narrative,
        "choices_json": json.dumps(choices, default=_json_dataclass_default) if not isinstance(choices, str) else choices,
        "history_json": json.dumps(history, default=_json_dataclass_default) if not isinstance(history, str) else history,
        "scene_image_url": scene_image_url,
        "updated_at": time.time(),
    }

    with UnitOfWork() as conn:
        if current_node_id:
            fields["current_node_id"] = current_node_id
            if location is None:
                from ..world import format_node_tiered_location, get_world_node

                node = get_world_node(session_id, current_node_id)
                if node:
                    fields["current_location"] = (
                        format_node_tiered_location(session_id, current_node_id) or node["name"]
                    )

        if focal_point is not None:
            fields["focal_point"] = _to_str(focal_point)

        if location is not None:
            clean_loc = _to_str(location)
            if isinstance(location, dict) or (clean_loc.startswith("{") and ("tier" in clean_loc.lower() or "zone" in clean_loc.lower())):
                try:
                    from mechanics.world.locations.hierarchy import parse_tiered_location, format_tiered_location_string
                    z, p, s = parse_tiered_location(location if isinstance(location, dict) else clean_loc)
                    clean_loc = format_tiered_location_string(z, p, s)
                except Exception:
                    pass
            fields["current_location"] = clean_loc

        if nearby_enemies is not None:
            json_str = json.dumps(nearby_enemies, default=_json_dataclass_default) if not isinstance(nearby_enemies, str) else nearby_enemies
            fields["nearby_enemies_json"] = json_str
        if current_npcs is not None:
            sanitized_npcs = _sanitize_npcs_list(session_id, current_npcs)
            fields["current_npcs_json"] = json.dumps(sanitized_npcs, default=_json_dataclass_default)
            try:
                enemy_set = set()
                raw_enemies = nearby_enemies if isinstance(nearby_enemies, list) else []
                for en in raw_enemies:
                    en_name = str(en.get("name") if isinstance(en, dict) else en or "").strip().lower()
                    if en_name:
                        enemy_set.add(en_name)
                scene_met_names = []
                for sn in (sanitized_npcs or []):
                    sn_name = str(sn.get("name") if isinstance(sn, dict) else sn or "").strip()
                    if sn_name and sn_name.lower() != "none" and sn_name.lower() not in enemy_set:
                        scene_met_names.append(sn_name)
                hit_ex, cached_ex = uow_cache_get(("session_extra_dict", int(session_id)), conn=conn)
                if hit_ex and isinstance(cached_ex, dict):
                    ex_dict = uow_fast_copy(cached_ex)
                elif isinstance(preloaded_extra, dict):
                    ex_dict = dict(preloaded_extra)
                else:
                    ex_row = conn.execute("SELECT extra_json FROM sessions WHERE id=?", (session_id,)).fetchone()
                    ex_dict = {}
                    if ex_row and ex_row["extra_json"]:
                        try:
                            ex_dict = json.loads(ex_row["extra_json"])
                        except Exception:
                            ex_dict = {}
                is_fresh_opening = isinstance(history, list) and len(history) == 0
                old_prev_met = list(ex_dict.get("met_npc_names") or [])
                prev_met = [] if is_fresh_opening else list(old_prev_met)
                seen_low = {str(m).strip().lower() for m in prev_met if isinstance(m, str) and m.strip()}
                for sm in scene_met_names:
                    if sm.lower() not in seen_low:
                        prev_met.append(sm)
                        seen_low.add(sm.lower())
                if is_fresh_opening or prev_met != old_prev_met:
                    ex_dict["met_npc_names"] = prev_met
                    fields["extra_json"] = json.dumps(ex_dict, default=str)
            except Exception:
                pass
        is_fresh_opening_scene = isinstance(history, list) and len(history) == 0
        phys_dict_to_sync: dict | None = None
        if physical_state is not None:
            if isinstance(physical_state, dict):
                if "actors" in physical_state:
                    phys_dict_to_sync = physical_state
                scene_meta = {k: v for k, v in physical_state.items() if k != "actors"}
                fields["physical_state_json"] = json.dumps(scene_meta, default=str)
            elif isinstance(physical_state, str):
                try:
                    parsed_ps = json.loads(physical_state)
                    if isinstance(parsed_ps, dict):
                        if "actors" in parsed_ps:
                            phys_dict_to_sync = parsed_ps
                        fields["physical_state_json"] = json.dumps({k: v for k, v in parsed_ps.items() if k != "actors"}, default=str)
                    else:
                        fields["physical_state_json"] = physical_state
                except Exception:
                    fields["physical_state_json"] = physical_state
            else:
                fields["physical_state_json"] = json.dumps(physical_state, default=str)
        if dialogue_partner != "__NOOP__":
            if isinstance(dialogue_partner, list):
                fields["dialogue_partner"] = json.dumps(dialogue_partner, default=str) if dialogue_partner else None
            else:
                fields["dialogue_partner"] = dialogue_partner if dialogue_partner else None

        if combat_threat_ledger is not None:
            fields["combat_threat_ledger_json"] = json.dumps(combat_threat_ledger, default=_json_dataclass_default) if not isinstance(combat_threat_ledger, str) else combat_threat_ledger
        if combat_boss_telegraph is not None:
            fields["combat_boss_telegraph_json"] = json.dumps(combat_boss_telegraph, default=_json_dataclass_default) if not isinstance(combat_boss_telegraph, str) else combat_boss_telegraph

        cols = ", ".join(f"{k}=?" for k in fields)
        if phys_dict_to_sync is not None:
            try:
                import mechanics.characters.physical_state as ps
                ps.sync_state_dict_to_db(session_id, phys_dict_to_sync, conn=conn)
            except Exception:
                pass
        conn.execute(f"UPDATE sessions SET {cols} WHERE id=?", (*fields.values(), session_id))
        if is_fresh_opening_scene:
            try:
                from ..social import snapshot_session_physical_state_for_turn
                snapshot_session_physical_state_for_turn(session_id, 0, conn=conn)
            except Exception:
                pass

def update_session(session_id: int, **kwargs):
    """Dynamically updates one or more fields on a session record in the database.

    Accepts direct column names (e.g. pending_picks_json, history_json, narrative)
    or friendly aliases (e.g. choices, history, current_npcs, nearby_enemies, location, extra).
    """
    if not kwargs:
        return
    from mechanics.world.calendar import normalize_season_length

    # Handle 'extra' dictionary and stealth_state if supplied
    st_val = kwargs.pop("stealth_state", None)
    extra_update = kwargs.pop("extra", None)
    if st_val is not None:
        if extra_update is None or not isinstance(extra_update, dict):
            extra_update = {}
        extra_update["stealth_state"] = st_val

    if "narrative_style" in kwargs:
        style_val = kwargs.pop("narrative_style")
        if style_val is not None:
            kwargs.setdefault("verbosity", style_val)
    unlock_legacy_verbosity = False
    if kwargs.get("narrative_pacing") is not None:
        kwargs["narrative_pacing"] = normalize_narrative_pacing(kwargs["narrative_pacing"])
        if kwargs.get("verbosity") is not None:
            kwargs["verbosity"] = (
                "normal"
                if str(kwargs["verbosity"]).strip().lower() in ("concise", "direct")
                else normalize_narration_style(kwargs["verbosity"])
            )
        else:
            unlock_legacy_verbosity = True
    elif kwargs.get("verbosity") is not None:
        raw_sess_v = str(kwargs["verbosity"]).strip().lower()
        if raw_sess_v in ("concise", "direct"):
            kwargs["verbosity"] = raw_sess_v
            kwargs.setdefault("narrative_pacing", "concise")
        else:
            kwargs["verbosity"] = normalize_narration_style(kwargs["verbosity"])
    if kwargs.get("dialogue_mode") is not None:
        kwargs["dialogue_mode"] = normalize_dialogue_mode(kwargs["dialogue_mode"])

    column_aliases = {
        "history": "history_json",
        "choices": "choices_json",
        "current_npcs": "current_npcs_json",
        "nearby_enemies": "nearby_enemies_json",
        "location": "current_location",
        "node_id": "current_node_id",
        "focal_point": "focal_point",
        "physical_state": "physical_state_json",
        "party_npcs": "party_npcs_json",
        "last_turn_snapshot": "last_turn_snapshot_json",
        "combat_threat_ledger": "combat_threat_ledger_json",
        "combat_boss_telegraph": "combat_boss_telegraph_json",
        "calendar_state": "calendar_state_json",
        "merchant": "merchant_json",
    }

    with UnitOfWork() as conn:
        if extra_update and isinstance(extra_update, dict):
            try:
                from ..dossiers import SESSION_ANOMALY_KEY_TO_RECORD_TYPE, sync_session_anomaly_records_from_extra
                synced_anom = sync_session_anomaly_records_from_extra(session_id, extra_update, conn=conn)
                ex_cache_key = ("session_extra_dict", int(session_id))
                hit_ex, cached_ex = uow_cache_get(ex_cache_key, conn=conn)
                if hit_ex and isinstance(cached_ex, dict):
                    row_exists = True
                    existing_extra = uow_fast_copy(cached_ex)
                else:
                    row = conn.execute("SELECT extra_json FROM sessions WHERE id=?", (session_id,)).fetchone()
                    row_exists = row is not None
                    existing_extra = {}
                    if row and row["extra_json"]:
                        try:
                            parsed_extra = json.loads(row["extra_json"])
                            if isinstance(parsed_extra, dict):
                                existing_extra = parsed_extra
                        except Exception:
                            existing_extra = {}
                existing_extra_before = dict(existing_extra)
                existing_extra.update(extra_update)
                if synced_anom:
                    for anom_k in SESSION_ANOMALY_KEY_TO_RECORD_TYPE:
                        existing_extra.pop(anom_k, None)
                # Filter out None values so callers can delete keys by setting them to None
                cleaned_extra = {k: v for k, v in existing_extra.items() if v is not None}
                if (
                    row_exists
                    and not kwargs
                    and not synced_anom
                    and cleaned_extra == existing_extra_before
                    and json.dumps(cleaned_extra, sort_keys=True, default=str)
                    == json.dumps(existing_extra_before, sort_keys=True, default=str)
                ):
                    if not hit_ex:
                        uow_cache_set(ex_cache_key, existing_extra_before, conn=conn, copy_value=True)
                    return
                kwargs["extra_json"] = json.dumps(cleaned_extra, default=str)
            except Exception as extra_exc:
                log.warning("update_session(%s): extra_update merge failed: %s", session_id, extra_exc)

        fields = {}
        phys_update_to_sync: dict | None = None
        for k, v in kwargs.items():
            col = column_aliases.get(k, k)
            if col == "current_npcs_json" and not isinstance(v, str):
                sanitized = _sanitize_npcs_list(session_id, v)
                v = json.dumps(sanitized, default=str)
            elif col == "physical_state_json":
                if isinstance(v, dict):
                    if "actors" in v:
                        phys_update_to_sync = v
                    v = json.dumps({pk: pv for pk, pv in v.items() if pk != "actors"}, default=_json_dataclass_default)
                elif isinstance(v, str):
                    try:
                        parsed_pv = json.loads(v)
                        if isinstance(parsed_pv, dict):
                            if "actors" in parsed_pv:
                                phys_update_to_sync = parsed_pv
                            v = json.dumps({pk: pv for pk, pv in parsed_pv.items() if pk != "actors"}, default=_json_dataclass_default)
                    except Exception:
                        pass
            elif col == "season_length":
                v = normalize_season_length(v)
            elif col.endswith("_json") and not isinstance(v, str):
                v = json.dumps(v, default=_json_dataclass_default)
            elif col in ("scene_title", "narrative", "current_location") and v is not None:
                clean_v = _to_str(v)
                if col == "current_location" and (isinstance(v, dict) or (clean_v.startswith("{") and ("tier" in clean_v.lower() or "zone" in clean_v.lower()))):
                    try:
                        from mechanics.world.locations.hierarchy import parse_tiered_location, format_tiered_location_string
                        z, p, s = parse_tiered_location(v if isinstance(v, dict) else clean_v)
                        clean_v = format_tiered_location_string(z, p, s)
                    except Exception:
                        pass
                v = clean_v
            elif col == "dialogue_partner":
                if isinstance(v, list):
                    v = json.dumps(v, default=str) if v else None
                elif not v:
                    v = None
            fields[col] = v

        if unlock_legacy_verbosity:
            cur_v_row = conn.execute(
                "SELECT verbosity FROM sessions WHERE id=?",
                (session_id,),
            ).fetchone()
            if cur_v_row and str(cur_v_row["verbosity"] or "").strip().lower() in ("concise", "direct"):
                fields["verbosity"] = "normal"

        fields["updated_at"] = time.time()

        cols = ", ".join(f"{k}=?" for k in fields)
        if phys_update_to_sync is not None:
            try:
                import mechanics.characters.physical_state as ps
                ps.sync_state_dict_to_db(session_id, phys_update_to_sync, conn=conn)
            except Exception:
                pass
        try:
            conn.execute(f"UPDATE sessions SET {cols} WHERE id=?", (*fields.values(), session_id))
        except sqlite3.OperationalError as e:
            err_msg = str(e).lower()
            if "no such column: extra_json" in err_msg:
                try:
                    from ..core import run_schema_migrations
                    run_schema_migrations(conn)
                    conn.execute(f"UPDATE sessions SET {cols} WHERE id=?", (*fields.values(), session_id))
                except Exception:
                    fields.pop("extra_json", None)
                    if fields:
                        cols2 = ", ".join(f"{k}=?" for k in fields)
                        conn.execute(f"UPDATE sessions SET {cols2} WHERE id=?", (*fields.values(), session_id))
            else:
                raise

def update_session_dialogue_partner(session_id: int, partner: str | list | None):

    if isinstance(partner, list):
        val = json.dumps(partner) if partner else None
    else:
        val = partner if partner else None
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET dialogue_partner=?, updated_at=? WHERE id=?",
                     (val, time.time(), session_id))

def get_turn_snapshot(session_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT last_turn_snapshot_json FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not row or not row["last_turn_snapshot_json"]:
            return {}
        try:
            return json.loads(row["last_turn_snapshot_json"])
        except json.JSONDecodeError:
            return {}

def _read_node_props_state_tx(conn: Any, session_id: int, node_id: str) -> dict[str, Any]:
    """Reads `props_state` from `world_nodes.state_json` inside an active connection."""
    if not session_id or not node_id:
        return {}
    row = conn.execute(
        "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
        (int(session_id), str(node_id)),
    ).fetchone()
    if not row or not row["state_json"]:
        return {}
    try:
        parsed = json.loads(row["state_json"]) if isinstance(row["state_json"], str) else dict(row["state_json"])
    except Exception:
        return {}
    if isinstance(parsed, dict) and isinstance(parsed.get("props_state"), dict):
        return json.loads(json.dumps(parsed["props_state"], default=str))
    return {}


def _restore_node_props_state_tx(conn: Any, session_id: int, node_id: str, props_state: Any) -> None:
    """Restores `props_state` on `world_nodes.state_json` inside an active transaction."""
    if not session_id or not node_id:
        return
    row = conn.execute(
        "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
        (int(session_id), str(node_id)),
    ).fetchone()
    if not row:
        return
    cur_state: dict[str, Any] = {}
    if row["state_json"]:
        try:
            parsed = json.loads(row["state_json"]) if isinstance(row["state_json"], str) else dict(row["state_json"])
            if isinstance(parsed, dict):
                cur_state = parsed
        except Exception:
            cur_state = {}
    if isinstance(props_state, dict) and props_state:
        cur_state["props_state"] = dict(props_state)
    else:
        cur_state.pop("props_state", None)
    conn.execute(
        "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
        (json.dumps(cur_state, default=str), int(session_id), str(node_id)),
    )


def ensure_turn_node_props_snapshot(
    session_id: int,
    turn_count: int,
    node_id: str,
    *,
    conn: Any = None,
) -> None:
    """Captures pre-turn `props_state` for `node_id` once per turn before post-turn prop deltas mutate it."""
    if not session_id or not node_id:
        return
    nid_str = str(node_id).strip()
    if not nid_str:
        return
    ctx = nullcontext(conn) if conn is not None else get_conn()
    with ctx as c:
        row = c.execute(
            "SELECT last_turn_snapshot_json, extra_json FROM sessions WHERE id = ?",
            (int(session_id),),
        ).fetchone()
        if not row:
            return
        try:
            snap_obj = json.loads(row["last_turn_snapshot_json"] or "{}")
        except Exception:
            snap_obj = {}
        if not isinstance(snap_obj, dict):
            snap_obj = {}
        try:
            cur_extra = json.loads(row["extra_json"] or "{}")
        except Exception:
            cur_extra = {}
        if not isinstance(cur_extra, dict):
            cur_extra = {}

        t_int = int(turn_count or 0)
        t_key = str(t_int)
        snap_dirty = False
        extra_dirty = False
        baseline_props: Optional[dict[str, Any]] = None

        pre_t = snap_obj.get("pre_turn")
        if isinstance(pre_t, dict):
            pre_tc = pre_t.get("pre_turn_count")
            if pre_tc is not None and int(pre_tc) == t_int:
                nps = pre_t.get("node_props_state")
                if not isinstance(nps, dict):
                    nps = {}
                if nid_str not in nps:
                    baseline_props = _read_node_props_state_tx(c, int(session_id), nid_str)
                    nps[nid_str] = baseline_props
                    pre_t["node_props_state"] = nps
                    snap_dirty = True

        snap_map = cur_extra.get("_turn_location_snapshots")
        if isinstance(snap_map, dict) and isinstance(snap_map.get(t_key), dict):
            loc_entry = snap_map[t_key]
            loc_nps = loc_entry.get("node_props_state")
            if not isinstance(loc_nps, dict):
                loc_nps = {}
            if nid_str not in loc_nps:
                if baseline_props is None:
                    baseline_props = _read_node_props_state_tx(c, int(session_id), nid_str)
                loc_nps[nid_str] = baseline_props
                loc_entry["node_props_state"] = loc_nps
                extra_dirty = True

        if snap_dirty and extra_dirty:
            c.execute(
                "UPDATE sessions SET last_turn_snapshot_json = ?, extra_json = ? WHERE id = ?",
                (json.dumps(snap_obj, default=str), json.dumps(cur_extra, default=str), int(session_id)),
            )
        elif snap_dirty:
            c.execute(
                "UPDATE sessions SET last_turn_snapshot_json = ? WHERE id = ?",
                (json.dumps(snap_obj, default=str), int(session_id)),
            )
        elif extra_dirty:
            c.execute(
                "UPDATE sessions SET extra_json = ? WHERE id = ?",
                (json.dumps(cur_extra, default=str), int(session_id)),
            )


def set_turn_snapshot(
    session_id: int,
    snapshot: dict,
    *,
    extra_fields: dict[str, Any] | None = None,
    preloaded_extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    upd_kwargs = dict(extra_fields or {})
    merged_extra = upd_kwargs.pop("extra", None)
    upd_extra_json: str | None = None
    cleaned_snap_extra: dict[str, Any] | None = None
    from mechanics.world.calendar import normalize_season_length, parse_calendar_state
    with UnitOfWork() as conn:
        if isinstance(snapshot, dict) and isinstance(snapshot.get("pre_turn"), dict):
            pre_t = snapshot["pre_turn"]
            pre_t["scene_stage_state"] = (
                dict(pre_t["scene_stage_state"])
                if isinstance(pre_t.get("scene_stage_state"), dict)
                else {}
            )
            pre_nid = str(pre_t.get("current_node_id") or "").strip()
            if pre_nid:
                nps_map = pre_t.get("node_props_state")
                if not isinstance(nps_map, dict):
                    nps_map = {}
                if pre_nid not in nps_map:
                    nps_map[pre_nid] = _read_node_props_state_tx(conn, int(session_id), pre_nid)
                    pre_t["node_props_state"] = nps_map
            if pre_t.get("pre_turn_count") is not None:
                try:
                    t_key = str(int(pre_t["pre_turn_count"]))
                    ex_cache_key = ("session_extra_dict", int(session_id))
                    hit_ex, cached_ex = uow_cache_get(ex_cache_key, conn=conn)
                    if hit_ex and isinstance(cached_ex, dict):
                        cur_extra = uow_fast_copy(cached_ex)
                    elif isinstance(preloaded_extra, dict):
                        cur_extra = dict(preloaded_extra)
                    else:
                        row = conn.execute("SELECT extra_json FROM sessions WHERE id=?", (session_id,)).fetchone()
                        cur_extra = {}
                        if row and row["extra_json"]:
                            try:
                                parsed_ex = json.loads(row["extra_json"]) or {}
                                if isinstance(parsed_ex, dict):
                                    cur_extra = parsed_ex
                            except Exception:
                                cur_extra = {}
                    snap_map = dict(cur_extra.get("_turn_location_snapshots") or {}) if isinstance(cur_extra.get("_turn_location_snapshots"), dict) else {}
                    snap_entry: dict[str, Any] = {
                        "location": str(pre_t.get("location") or ""),
                        "current_node_id": str(pre_t.get("current_node_id") or ""),
                        "focal_point": str(pre_t.get("focal_point") or ""),
                        "waiting_outside_companions": list(pre_t.get("waiting_outside_companions") or []),
                    }
                    if isinstance(pre_t.get("node_props_state"), dict):
                        snap_entry["node_props_state"] = dict(pre_t["node_props_state"])
                    snap_entry["scene_stage_state"] = (
                        dict(pre_t["scene_stage_state"])
                        if isinstance(pre_t.get("scene_stage_state"), dict)
                        else {}
                    )
                    snap_entry["etiquette_strikes"] = (
                        dict(pre_t["etiquette_strikes"])
                        if isinstance(pre_t.get("etiquette_strikes"), dict)
                        else {}
                    )
                    if isinstance(pre_t.get("scene_friction"), dict):
                        _sf_snap = copy.deepcopy(pre_t["scene_friction"])
                        if isinstance(_sf_snap.get("threat_clock_ticked_locations"), (tuple, list)):
                            _sf_snap["threat_clock_ticked_locations"] = [
                                str(x) for x in _sf_snap["threat_clock_ticked_locations"]
                            ]
                        snap_entry["scene_friction"] = _sf_snap
                    else:
                        snap_entry["scene_friction"] = {}
                    if pre_t.get("current_day") is not None:
                        snap_entry["current_day"] = int(pre_t["current_day"])
                    if pre_t.get("current_minute") is not None:
                        snap_entry["current_minute"] = int(pre_t["current_minute"])
                    if pre_t.get("season_length") is not None:
                        snap_entry["season_length"] = normalize_season_length(pre_t["season_length"])
                    if pre_t.get("calendar_state") is not None:
                        snap_entry["calendar_state"] = copy.deepcopy(parse_calendar_state(pre_t["calendar_state"]))
                    if isinstance(pre_t.get("merchant"), dict):
                        snap_entry["merchant"] = copy.deepcopy(pre_t["merchant"])
                    if pre_t.get("pre_phone_msg_max_id") is not None:
                        try:
                            snap_entry["pre_phone_msg_max_id"] = max(0, int(pre_t["pre_phone_msg_max_id"]))
                        except (TypeError, ValueError):
                            pass
                    if pre_t.get("pre_phone_gossip_max_id") is not None:
                        try:
                            snap_entry["pre_phone_gossip_max_id"] = max(0, int(pre_t["pre_phone_gossip_max_id"]))
                        except (TypeError, ValueError):
                            pass
                    if isinstance(pre_t.get("pre_phone_daily_rows"), list):
                        snap_entry["pre_phone_daily_rows"] = copy.deepcopy(pre_t["pre_phone_daily_rows"])
                    snap_map[t_key] = snap_entry
                    if len(snap_map) > 50:
                        sorted_keys = sorted(snap_map.keys(), key=lambda k: int(k) if str(k).lstrip("-").isdigit() else -1)
                        snap_map = {k: snap_map[k] for k in sorted_keys[-50:]}
                    cur_extra["_turn_location_snapshots"] = snap_map
                    if isinstance(merged_extra, dict) and merged_extra:
                        try:
                            from ..dossiers import SESSION_ANOMALY_KEY_TO_RECORD_TYPE, sync_session_anomaly_records_from_extra
                            synced_anom = sync_session_anomaly_records_from_extra(session_id, merged_extra, conn=conn)
                        except Exception:
                            synced_anom = False
                            SESSION_ANOMALY_KEY_TO_RECORD_TYPE = ()
                        cur_extra.update(merged_extra)
                        if synced_anom:
                            for anom_k in SESSION_ANOMALY_KEY_TO_RECORD_TYPE:
                                cur_extra.pop(anom_k, None)
                    cleaned_snap_extra = {k: v for k, v in cur_extra.items() if v is not None}
                    upd_extra_json = json.dumps(cleaned_snap_extra, default=str)
                except (TypeError, ValueError):
                    cleaned_snap_extra = None
                    upd_extra_json = None
        if upd_extra_json is not None:
            update_session(session_id, last_turn_snapshot=snapshot, extra_json=upd_extra_json, **upd_kwargs)
        else:
            if isinstance(merged_extra, dict) and merged_extra:
                upd_kwargs["extra"] = merged_extra
            update_session(session_id, last_turn_snapshot=snapshot, **upd_kwargs)
    return cleaned_snap_extra

def get_session_physical_state(session_id: int) -> dict:
    """Materializes session physical state from normalized actor_physical_states + actor_garments and room metadata."""
    if not session_id:
        return {}
    import mechanics.characters.physical_state as ps
    with get_conn() as conn:
        return ps.materialize_session_physical_state(session_id, conn=conn)


def update_session_physical_state(
    session_id: int,
    physical_state: dict,
    sync_tables: bool = True,
    *,
    preloaded_actors: list[dict] | None = None,
    preloaded_garments: list[dict] | None = None,
) -> bool:
    """Persists actor physical state & garments exclusively to normalized tables, storing only scene-level room metadata on sessions."""
    if not session_id:
        return False
    import mechanics.characters.physical_state as ps
    with get_conn() as conn:
        if isinstance(physical_state, dict):
            tables_changed = False
            if sync_tables:
                tables_changed = bool(
                    ps.sync_state_dict_to_db(
                        session_id,
                        physical_state,
                        conn=conn,
                        preloaded_actors=preloaded_actors,
                        preloaded_garments=preloaded_garments,
                    )
                )
            scene_meta = {k: v for k, v in physical_state.items() if k != "actors"}
            scene_json = json.dumps(scene_meta)
            conn.execute(
                "UPDATE sessions SET physical_state_json=?, updated_at=? WHERE id=? AND COALESCE(physical_state_json, '') != ?",
                (scene_json, time.time(), session_id, scene_json),
            )
            return tables_changed
        else:
            conn.execute(
                "UPDATE sessions SET physical_state_json=?, updated_at=? WHERE id=? AND COALESCE(physical_state_json, '') != ?",
                ("{}", time.time(), session_id, "{}"),
            )
            return False

def get_actor_physical_state(session_id: int, canonical_key: str) -> Optional[dict]:
    """Returns normalized physical state dict for an actor including garments."""
    import mechanics.characters.physical_state as ps
    return ps.get_actor_physical_state(session_id, canonical_key)

def get_all_actor_physical_states(session_id: int) -> list[dict]:
    """Returns all normalized actor physical states for a session."""
    import mechanics.characters.physical_state as ps
    return ps.get_all_actor_physical_states(session_id)

def get_actor_garments(session_id: int, actor_key: str) -> list[dict]:
    """Returns garments for a specific actor in a session."""
    import mechanics.characters.physical_state as ps
    return ps.get_actor_garments(session_id, actor_key)

def get_session_time(session_id: int) -> tuple[int, int, int]:
    """Returns (current_day, current_minute, consecutive_days_awake)."""
    if not session_id:
        return 1, 480, 0
    hit, cached = uow_cache_get(("session_time", int(session_id)))
    if hit:
        return cached
    try:
        with get_conn() as conn:
            row = conn.execute("SELECT current_day, current_minute, consecutive_days_awake FROM sessions WHERE id=?", (session_id,)).fetchone()
            if not row:
                res = (1, 480, 0)
            else:
                c_day = int(row["current_day"]) if row["current_day"] is not None else 1
                c_min = int(row["current_minute"]) if row["current_minute"] is not None else 480
                c_awake = int(row["consecutive_days_awake"]) if row["consecutive_days_awake"] is not None else 0
                res = (c_day, c_min, c_awake)
            uow_cache_set(("session_time", int(session_id)), res)
            return res
    except Exception:
        return 1, 480, 0

def update_session_time(
    session_id: int,
    current_day: int,
    current_minute: int,
    consecutive_days_awake: int = 0,
    *,
    event_pity_counter: float | None = None,
    rumor_pity_counter: float | None = None,
    minor_event_pity_counter: float | None = None,
):
    try:
        with get_conn() as conn:
            if (
                event_pity_counter is not None
                and rumor_pity_counter is not None
                and minor_event_pity_counter is not None
            ):
                conn.execute(
                    """UPDATE sessions
                       SET current_day=?, current_minute=?, consecutive_days_awake=?,
                           event_pity_counter=?, rumor_pity_counter=?, minor_event_pity_counter=?,
                           updated_at=?
                       WHERE id=?""",
                    (
                        int(current_day),
                        int(current_minute),
                        int(consecutive_days_awake),
                        float(event_pity_counter),
                        float(rumor_pity_counter),
                        float(minor_event_pity_counter),
                        time.time(),
                        session_id,
                    ),
                )
            else:
                conn.execute(
                    "UPDATE sessions SET current_day=?, current_minute=?, consecutive_days_awake=?, updated_at=? WHERE id=?",
                    (int(current_day), int(current_minute), int(consecutive_days_awake), time.time(), session_id),
                )
    except Exception:
        pass

def increment_days_adventured(
    user_id: int,
    delta: int = 1,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
):
    try:
        char = (
            db.get_character_by_id(character_id)
            if character_id
            else None
        ) or db.get_character(user_id, session_id=session_id)
        if not char:
            return
        with get_conn() as conn:
            conn.execute("UPDATE characters SET days_adventured = COALESCE(days_adventured, 1) + ? WHERE id=?",
                         (delta, char["id"]))
    except Exception as exc:
        log.warning("Failed to increment days_adventured for user %s: %s", user_id, exc)

def update_session_npcs(session_id: int, npcs: list):
    sanitized_npcs = _sanitize_npcs_list(session_id, npcs)
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET current_npcs_json=?, updated_at=? WHERE id=?",
                     (json.dumps(sanitized_npcs), time.time(), session_id))

def update_session_enemies(session_id: int, enemies: list):
    json_str = json.dumps(enemies) if not isinstance(enemies, str) else enemies
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET nearby_enemies_json=?, updated_at=? WHERE id=?",
                     (json_str, time.time(), session_id))

def get_session_party_npcs(session_id: int, conn: Optional[sqlite3.Connection] = None) -> list[dict]:
    if not session_id:
        return []
    cache_key = ("session_party_npcs", int(session_id))
    hit, cached = uow_cache_get(cache_key, conn=conn)
    if hit:
        return uow_fast_copy(cached)

    def _run(c: sqlite3.Connection) -> list[dict]:
        row = c.execute("SELECT party_npcs_json FROM sessions WHERE id=?", (session_id,)).fetchone()
        res: list[dict] = []
        if row and row["party_npcs_json"]:
            try:
                parsed = json.loads(row["party_npcs_json"])
                if isinstance(parsed, list):
                    res = parsed
            except Exception:
                res = []
        uow_cache_set(cache_key, res, conn=c, copy_value=True)
        return res

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)

def set_session_party_npcs(
    session_id: int,
    party_npcs: list[dict],
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    payload = json.dumps(party_npcs or [], default=_json_dataclass_default)
    if conn is not None:
        conn.execute("UPDATE sessions SET party_npcs_json=?, updated_at=? WHERE id=?",
                     (payload, time.time(), session_id))
        return
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET party_npcs_json=?, updated_at=? WHERE id=?",
                     (payload, time.time(), session_id))

def add_session_party_npc(
    session_id: int,
    npc_dict: dict,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Adds an NPC to party_npcs if total party size (humans + companions) is under MAX_PARTY_SIZE."""
    party = get_session_party_npcs(session_id, conn=conn)
    sess = db.get_session(session_id)
    human_count = len(sess.get("turn_order", [])) if sess else 1
    if human_count + len(party) >= MAX_PARTY_SIZE:
        return False
    name_clean = str(npc_dict.get("name", "")).strip().lower()
    if any(str(p.get("name", "")).strip().lower() == name_clean for p in party):
        return False
    party.append(npc_dict)
    set_session_party_npcs(session_id, party, conn=conn)
    return True

def remove_session_party_npc(
    session_id: int,
    npc_name: str,
    conn: Optional[sqlite3.Connection] = None,
) -> dict | None:
    party = get_session_party_npcs(session_id, conn=conn)
    name_clean = str(npc_name).strip().lower()
    removed = None
    new_party = []
    for p in party:
        if str(p.get("name", "")).strip().lower() == name_clean and removed is None:
            removed = p
        else:
            new_party.append(p)
    if removed is not None:
        set_session_party_npcs(session_id, new_party, conn=conn)
    return removed

def get_temporary_companions(session_id: int) -> list[dict]:
    """Returns the list of active temporary hangout/walking companions (max MAX_TEMP_COMPANIONS)."""
    if not session_id:
        return []
    cache_key = ("session_temp_companions", int(session_id))
    hit, cached = uow_cache_get(cache_key)
    if hit:
        return uow_fast_copy(cached)
    with get_conn() as conn:
        row = conn.execute("SELECT temporary_companions_json FROM sessions WHERE id=?", (session_id,)).fetchone()
        res: list[dict] = []
        if row and row["temporary_companions_json"]:
            try:
                parsed = json.loads(row["temporary_companions_json"])
                if isinstance(parsed, list):
                    res = parsed
            except Exception:
                res = []
    uow_cache_set(cache_key, res, copy_value=True)
    return res

def set_temporary_companions(session_id: int, companions: list[dict]):
    """Saves the list of temporary hangout/walking companions."""
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET temporary_companions_json=?, updated_at=? WHERE id=?",
                     (json.dumps(companions or []), time.time(), session_id))

def add_temporary_companion(session_id: int, npc_info: dict | str, activity: str = "walking_together") -> bool:
    """Adds an NPC to temporary_companions if under the MAX_TEMP_COMPANIONS cap."""
    comps = get_temporary_companions(session_id)
    if len(comps) >= MAX_TEMP_COMPANIONS:
        return False
    if isinstance(npc_info, str):
        npc_name = npc_info.strip()
        comp_obj = {"name": npc_name, "activity": activity, "joined_at": time.time()}
    else:
        npc_name = str(npc_info.get("name", "")).strip()
        comp_obj = dict(npc_info)
        comp_obj.setdefault("activity", activity)
        comp_obj.setdefault("joined_at", time.time())
    if not npc_name:
        return False
    name_clean = npc_name.lower()
    if any(str(c.get("name", "")).strip().lower() == name_clean for c in comps):
        return True
    comps.append(comp_obj)
    set_temporary_companions(session_id, comps)
    return True

def remove_temporary_companion(session_id: int, npc_name: str) -> dict | None:
    """Removes a specific temporary companion by name."""
    comps = get_temporary_companions(session_id)
    name_clean = str(npc_name).strip().lower()
    removed = None
    new_comps = []
    for c in comps:
        if str(c.get("name", "")).strip().lower() == name_clean and removed is None:
            removed = c
        else:
            new_comps.append(c)
    if removed is not None:
        set_temporary_companions(session_id, new_comps)
    return removed

def clear_temporary_companions(session_id: int):
    """Clears all temporary companions (e.g. at end of day, parting ways, or private rendezvous)."""
    if not session_id or not get_temporary_companions(session_id):
        return
    set_temporary_companions(session_id, [])

def advance_turn(session_id: int):
    session = db.get_session(session_id)
    if not session or len(session["turn_order"]) <= 1:
        return
    next_index = (session["current_turn_index"] + 1) % len(session["turn_order"])
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET current_turn_index=? WHERE id=?", (next_index, session_id))

def current_turn_user_id(session: dict):
    if not session["turn_order"]:
        return None
    return session["turn_order"][session["current_turn_index"] % len(session["turn_order"])]

def reset_character_for_new_adventure(
    user_id: int,
    new_scenario: str = None,
    regrant_loadout: bool = True,
    scenario: str = None,
    *,
    character_id: int | None = None,
    session_id: int | None = None,
):
    """Resets a character's transient adventure state when leaving or starting a new adventure.
    
    Cleared & Regenerated:
      - Old adventure inventory & equipment wiped and regenerated with fresh class starter gear
        matching the new adventure's scenario (or custom tags)
      - Status effects (reset to empty list)
      - HP/MP restored to max
      - Gold reset to STARTING_GOLD
    
    Preserved (unaffected):
      - Level, XP
      - Stats (STR, PER, END, CHA, INT, AGI, LUK)
      - Pending (unspent) stat points
    """
    char = (
        (db.get_character_by_id(character_id) if character_id else None)
        or db.get_character(user_id, session_id=session_id)
    )
    if not char:
        return
    char_id = char["id"]
    max_hp = int(char.get("_base_max_hp") or char["max_hp"])
    max_mp = char["max_mp"]
    scenario = new_scenario or scenario or char.get("scenario", "fantasy")
    char_class = char.get("char_class", "")
    from content.scenario_data import is_anomalous_incursions_scenario
    is_anom_scen = is_anomalous_incursions_scenario(scenario)

    with UnitOfWork() as conn:
        # Wipe entire inventory (items + equipment, equipped flags are part of these rows)
        conn.execute(
            "DELETE FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?)",
            (char_id, user_id)
        )
        # Reset vitals, gold, status effects, scenario, and unlink stale active session
        if not is_anom_scen:
            conn.execute(
                "UPDATE characters SET hp=?, mp=?, temp_hp=0, gold=?, status_effects='[]', scenario=?, active_session_id=NULL, attribute=NULL, combat_archetype=NULL, ability_medium=NULL WHERE id=?",
                (max_hp, max_mp, cd.STARTING_GOLD, scenario, char_id)
            )
        else:
            conn.execute(
                "UPDATE characters SET hp=?, mp=?, temp_hp=0, gold=?, status_effects='[]', scenario=?, active_session_id=NULL WHERE id=?",
                (max_hp, max_mp, cd.STARTING_GOLD, scenario, char_id)
            )

        # Clear transient scenario-specific spell state and OOC magic/resonance timers on reset
        try:
            prog = db.get_skill_progress(char)
            prog_changed = False
            for ooc_key in ("resonance_scan_until_minute", "last_ooc_meditation_minute", "resonance_focus"):
                if ooc_key in prog:
                    prog.pop(ooc_key, None)
                    prog_changed = True
            if not is_anom_scen:
                old_anom_spells = set(prog.get("innate_spells") or []) | set(prog.get("equipped_granted_spells") or [])
                if "innate_spells" in prog or "equipped_granted_spells" in prog or "empowered_granted_spells" in prog:
                    prog.pop("innate_spells", None)
                    prog.pop("equipped_granted_spells", None)
                    prog.pop("empowered_granted_spells", None)
                    prog_changed = True
                cur_learned = db.get_learned_spells(user_id, char=char, character_id=char_id, session_id=session_id) or []
                filtered_spells = [
                    sp_id for sp_id in cur_learned
                    if sp_id not in old_anom_spells and not str(sp_id).startswith(("anom_", "awk_"))
                ]
                if len(filtered_spells) != len(cur_learned):
                    db.set_learned_spells(user_id, filtered_spells, char=char, character_id=char_id, session_id=session_id)
            if prog_changed:
                db.set_skill_progress(user_id, prog, char=char, character_id=char_id, session_id=session_id)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            log.warning("Failed clearing transient spell state on reset for user %s: %s", user_id, exc)
        if not regrant_loadout:
            return

        from content.scenario_data import is_non_combat_scenario, is_school_scenario
        if is_non_combat_scenario(scenario):
            scen_classes = cd.get_class_templates(scenario) or {}
            if char_class not in scen_classes:
                char_class = (
                    "Student"
                    if is_school_scenario(scenario)
                    else (next(iter(scen_classes.keys())) if scen_classes else "Student")
                )

        # Re-grant starting items and starter gear matching the character's class template
        starting_items = cd.get_starting_items(scenario, char_class)
        gear_map = cd.get_starter_gear_by_class(scenario, char_class, gender=char.get("gender", "Male"), race=char.get("race", "Human"))
        db.apply_adventure_loadout(
            user_id=user_id,
            scenario=scenario,
            char_class=char_class,
            class_description=char.get("class_description", ""),
            gear_map=gear_map,
            starting_items=starting_items,
            character_id=char_id,
            session_id=session_id,
        )

def finish_session(session_id: int):
    with UnitOfWork() as conn:
        # Collect all members before we clear their active_session_id
        members = get_session_members(session_id)
        sess = get_session(session_id)
        sess_scenario = sess.get("scenario") if sess else None
        bound_rows = conn.execute(
            "SELECT id, user_id FROM characters WHERE active_session_id=?",
            (session_id,),
        ).fetchall()
        bound_cid_by_uid = {
            int(r["user_id"]): int(r["id"])
            for r in bound_rows
            if r["user_id"] is not None and r["id"] is not None
        }
        conn.execute("UPDATE sessions SET status='finished', updated_at=? WHERE id=?",
                      (time.time(), session_id))
        conn.execute("UPDATE characters SET active_session_id=NULL WHERE active_session_id=?", (session_id,))
        # Reset each member's transient state so it doesn't bleed into the next adventure
        for uid in members:
            reset_character_for_new_adventure(
                uid,
                new_scenario=sess_scenario,
                character_id=bound_cid_by_uid.get(int(uid)),
                session_id=session_id,
            )

def delete_session(session_id: int):
    """Permanently removes a session and all its associated child records."""
    with get_conn() as conn:
        _delete_session_records(conn, session_id)
        conn.execute("UPDATE characters SET active_session_id=NULL WHERE active_session_id=?", (session_id,))

def prune_orphaned_and_finished_sessions(dry_run: bool = False, include_finished: bool = True) -> dict:
    """Finds and permanently deletes:
    1. Orphaned ghost sessions where no valid character exists in characters table.
    2. Finished sessions (from /adventure leave or runs superseded by new adventures).

    CRITICAL SAFETY GUARANTEE:
    Active sessions belonging to existing characters are NEVER touched, ensuring
    players who return after days or months retain 100% of their progress.
    """
    with get_conn() as conn:
        conditions = []
        if include_finished:
            conditions.append("s.status = 'finished'")

        # Sessions where none of the session_members exist in characters table
        conditions.append("""
            NOT EXISTS (
                SELECT 1 FROM session_members sm
                JOIN characters c ON sm.user_id = c.user_id
                WHERE sm.session_id = s.id
            )
        """)

        # Sessions where capacity=1 or solo, but host_user has no character
        conditions.append("""
            s.host_user_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM characters c WHERE c.user_id = s.host_user_id
            )
        """)

        where_clause = " OR ".join(conditions)
        query = f"SELECT id FROM sessions s WHERE {where_clause}"
        stale_rows = conn.execute(query).fetchall()
        stale_ids = [r["id"] for r in stale_rows]

        counts = {
            "sessions_identified": len(stale_ids),
            "dry_run": dry_run,
            "deleted_by_table": {}
        }

        if not stale_ids:
            return counts

        chunk_size = 500
        for i in range(0, len(stale_ids), chunk_size):
            chunk = stale_ids[i:i + chunk_size]
            placeholders = ",".join("?" * len(chunk))

            for spec in get_purge_specs():
                try:
                    if dry_run:
                        cnt = conn.execute(
                            f"SELECT count(*) FROM {spec.name} WHERE session_id IN ({placeholders})",
                            chunk,
                        ).fetchone()[0]
                        counts["deleted_by_table"][spec.name] = counts["deleted_by_table"].get(spec.name, 0) + cnt
                    else:
                        cur = conn.execute(
                            f"DELETE FROM {spec.name} WHERE session_id IN ({placeholders})",
                            chunk,
                        )
                        counts["deleted_by_table"][spec.name] = counts["deleted_by_table"].get(spec.name, 0) + cur.rowcount
                except sqlite3.OperationalError:
                    if not spec.optional_table:
                        raise

            if dry_run:
                cnt = conn.execute(f"SELECT count(*) FROM sessions WHERE id IN ({placeholders})", chunk).fetchone()[0]
                counts["deleted_by_table"]["sessions"] = counts["deleted_by_table"].get("sessions", 0) + cnt
            else:
                cur = conn.execute(f"DELETE FROM sessions WHERE id IN ({placeholders})", chunk)
                counts["deleted_by_table"]["sessions"] = counts["deleted_by_table"].get("sessions", 0) + cur.rowcount

        # Also purge any child records whose session was already deleted directly
        for spec in get_purge_specs():
            try:
                if dry_run:
                    cnt = conn.execute(
                        f"SELECT count(*) FROM {spec.name} WHERE session_id NOT IN (SELECT id FROM sessions)"
                    ).fetchone()[0]
                    if cnt > 0:
                        counts["deleted_by_table"][spec.name] = counts["deleted_by_table"].get(spec.name, 0) + cnt
                else:
                    cur = conn.execute(
                        f"DELETE FROM {spec.name} WHERE session_id NOT IN (SELECT id FROM sessions)"
                    )
                    if cur.rowcount > 0:
                        counts["deleted_by_table"][spec.name] = counts["deleted_by_table"].get(spec.name, 0) + cur.rowcount
            except sqlite3.OperationalError:
                pass

        return counts


def set_pending_pick(session_id: int, user_id: int, pick: dict):
    session = db.get_session(session_id)
    picks = dict(session["pending_picks"])
    picks[str(user_id)] = pick
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET pending_picks_json=? WHERE id=?",
                      (json.dumps(picks, default=_json_dataclass_default), session_id))

def clear_pending_picks(session_id: int):
    with get_conn() as conn:
        conn.execute("UPDATE sessions SET pending_picks_json='{}' WHERE id=?", (session_id,))


def reset_session_for_opening_retry(session_id: int, user_id: int = 0) -> None:
    """Purges Turn 0 child rows and any previously granted opening starting_prop before regenerating Turn 0."""
    if not session_id:
        return
    from ..core import _delete_session_child_records_only
    from mechanics.world.calendar import normalize_seasonal_intensity, parse_calendar_state
    with UnitOfWork() as conn:
        sess_row = conn.execute(
            "SELECT extra_json, host_user_id, character_id, calendar_state_json FROM sessions WHERE id=?",
            (session_id,),
        ).fetchone()
        eff_uid = int(user_id or (sess_row["host_user_id"] if sess_row and sess_row["host_user_id"] else 0))
        extra_dict: dict = {}
        if sess_row and sess_row["extra_json"]:
            try:
                extra_dict = json.loads(sess_row["extra_json"]) or {}
            except Exception:
                extra_dict = {}
        prop_grants = extra_dict.pop("opening_starting_prop_grants", None)
        prop_name = str(extra_dict.pop("opening_starting_prop_name", "") or "").strip()
        extra_dict.pop("opening_hook_hydration_v1", None)
        extra_dict.pop("origin_hook_meta", None)
        extra_dict.pop("threat_clock_delta_pending", None)
        extra_dict.pop("non_lethal_default", None)
        sel_hook = str(extra_dict.get("selected_starting_hook_id") or "").strip()
        if not sel_hook or sel_hook.lower() == "random":
            extra_dict.pop("selected_starting_hook_id", None)
        else:
            extra_dict["selected_starting_hook_id"] = sel_hook
        extra_dict.pop("stealth_state", None)
        extra_dict.pop("scene_stage_state", None)
        extra_dict.pop("_turn_location_snapshots", None)
        extra_dict.pop("player_resonance_pips", None)
        extra_dict.pop("telemetry_calibrations_used", None)
        extra_dict.pop("anomaly_field_log", None)
        extra_dict.pop("retired_folklore_ids", None)
        extra_dict.pop("folklore_cooldowns", None)
        extra_dict.pop("singular_folklore_states", None)
        extra_dict.pop("contained_anomalies_log", None)
        extra_dict.pop("anomalous_vault_log", None)
        extra_dict.pop("anomalous_vault_requisitions", None)
        extra_dict.pop("daily_incursions", None)
        extra_dict.pop("daily_breaches", None)
        extra_dict.pop("anomalous_faction_state", None)
        extra_dict.pop("anomalous_starting_faction", None)
        extra_dict.pop("anomalous_starting_location", None)
        extra_dict.pop("starter_hook_id", None)
        extra_dict.pop("folklore_villager_roster", None)
        extra_dict.pop("folklore_roster_pc_bucket", None)
        extra_dict.pop("folklore_free_tokens_granted", None)
        extra_dict.pop("etiquette_strikes", None)
        extra_dict.pop("scene_friction", None)
        extra_dict.pop("spirit_realm_state", None)
        extra_dict.pop("spirit_crossroads_roster", None)
        extra_dict.pop("leyline_spirit_passage_unlocked", None)
        extra_dict.pop("leyline_unlocked_turn", None)
        extra_dict.pop("leyline_unlock_reason", None)
        extra_dict.pop("prompt_epoch", None)
        extra_dict.pop("resonance_scan_until_minute", None)
        if isinstance(prop_grants, list) and prop_grants:
            deleted_targets: set[tuple[int, str]] = set()
            for entry in prop_grants:
                if not isinstance(entry, dict):
                    continue
                g_name = str(entry.get("name") or "").strip()
                if not g_name:
                    continue
                g_cid = entry.get("character_id")
                g_uid = entry.get("user_id")
                try:
                    resolved_cid = int(g_cid) if g_cid is not None and not isinstance(g_cid, bool) else 0
                except (TypeError, ValueError):
                    resolved_cid = 0
                if resolved_cid <= 0 and g_uid is not None and not isinstance(g_uid, bool):
                    try:
                        uid_int = int(g_uid)
                    except (TypeError, ValueError):
                        uid_int = 0
                    if uid_int > 0:
                        c_row = conn.execute(
                            "SELECT id FROM characters WHERE user_id=? AND is_active=1 ORDER BY id DESC LIMIT 1",
                            (uid_int,),
                        ).fetchone()
                        if c_row:
                            resolved_cid = int(c_row["id"])
                if resolved_cid > 0:
                    d_key = (resolved_cid, g_name.lower())
                    if d_key not in deleted_targets:
                        deleted_targets.add(d_key)
                        conn.execute(
                            "DELETE FROM inventory WHERE character_id=? AND LOWER(name)=LOWER(?)",
                            (resolved_cid, g_name),
                        )
        elif prop_name:
            char_id = sess_row["character_id"] if sess_row and sess_row["character_id"] else None
            if not char_id and eff_uid:
                char_row = conn.execute(
                    "SELECT id FROM characters WHERE user_id=? AND is_active=1 ORDER BY id DESC LIMIT 1",
                    (eff_uid,),
                ).fetchone()
                char_id = char_row["id"] if char_row else None
            if char_id:
                inv_row = conn.execute(
                    "SELECT id FROM inventory WHERE character_id=? AND LOWER(name)=LOWER(?) ORDER BY id DESC LIMIT 1",
                    (char_id, prop_name),
                ).fetchone()
                if inv_row:
                    conn.execute("DELETE FROM inventory WHERE id=?", (inv_row["id"],))

        reset_cal_state: dict[str, Any] = {}
        if sess_row and sess_row["calendar_state_json"]:
            prev_cal = parse_calendar_state(sess_row["calendar_state_json"])
            if "seasonal_mechanics_intensity" in prev_cal:
                reset_cal_state["seasonal_mechanics_intensity"] = normalize_seasonal_intensity(
                    prev_cal.get("seasonal_mechanics_intensity")
                )
            if isinstance(prev_cal.get("anchor"), dict) and prev_cal["anchor"]:
                reset_cal_state["anchor"] = copy.deepcopy(prev_cal["anchor"])
            if prev_cal.get("birthday_seed") is not None:
                reset_cal_state["birthday_seed"] = prev_cal["birthday_seed"]
            if isinstance(prev_cal.get("pins"), dict) and prev_cal["pins"]:
                reset_cal_state["pins"] = copy.deepcopy(prev_cal["pins"])

        from .academics import reset_academic_tables
        reset_academic_tables(session_id, conn=conn)
        _delete_session_child_records_only(conn, session_id, preserve_members=True)
        conn.execute(
            """UPDATE sessions
               SET history_json='[]', narrative=NULL, choices_json='[]',
                   last_turn_snapshot_json='{}', merchant_json='{}', party_npcs_json='[]',
                   combat_threat_ledger_json='{}', combat_boss_telegraph_json='{}',
                   current_npcs_json='[]', nearby_enemies_json='[]', dialogue_partner=NULL,
                   physical_state_json='{}', current_location='', current_node_id=NULL, focal_point='',
                   scene_title=NULL, scene_image_url=NULL,
                   temporary_companions_json='[]', phone_social_state_json='{}',
                   current_day=1, current_minute=480,
                   calendar_state_json=?,
                   event_pity_counter=0.0, rumor_pity_counter=0.0, minor_event_pity_counter=0.0,
                   player_scandal_cooldown_until_day=0,
                   recent_witness_catches_json='[]', npc_gossip_shared_today_json='{}',
                   campaign_end_goals_json='[]',
                   chapter_digest_json='[]', turn_count=0, last_digested_turn=0,
                   extra_json=?, updated_at=?
               WHERE id=?""",
            (json.dumps(reset_cal_state), json.dumps(extra_dict), time.time(), session_id),
        )


_SESSION_ROLLBACK_HOOKS: list[Callable[[int], Any]] = []


def register_session_rollback_hook(cb: Callable[[int], Any]) -> None:
    """Register an observer callback invoked after `rollback_session_normalized_state_after_turn` commits."""
    if callable(cb) and cb not in _SESSION_ROLLBACK_HOOKS:
        _SESSION_ROLLBACK_HOOKS.append(cb)


def rollback_session_normalized_state_after_turn(
    session_id: int,
    turn_number: int,
    *,
    invalidate_cache_cb: Optional[Callable[[int], Any]] = None,
) -> dict:
    """Atomically rolls back social_ties, intimate_events, commitments_ledger, world_events, quest_dossiers, campaign_spines, npc_memories, and session_digests after turn_number."""
    if not session_id:
        return {
            "ties_rolled_back": 0,
            "intimate_events_deleted": 0,
            "commitments_deleted": 0,
            "world_events_rolled_back": 0,
            "dossiers_rolled_back": 0,
            "spines_rolled_back": 0,
            "npc_memories_deleted": 0,
            "digests_deleted": 0,
            "chronicles_deleted": 0,
            "turn_outcomes_deleted": 0,
            "session_clues_deleted": 0,
            "physical_actors_restored": 0,
            "garments_restored": 0,
            "properties_deleted": 0,
            "spare_keys_pruned": 0,
            "folklore_villages_reverted": 0,
            "leyline_reverted": 0,
            "folklore_hydrations_reverted": 0,
            "folklore_forms_reverted": 0,
            "folklore_tokens_reverted": 0,
            "folklore_companions_pruned": 0,
            "spirit_nodes_rehidden": 0,
            "spirit_portals_rehidden": 0,
            "spirit_courts_deleted": 0,
            "spirit_rep_reverted": 0,
            "ghoul_tolls_refunded": 0,
            "cottages_reverted": 0,
            "commissions_reverted": 0,
            "contracts_restored": 0,
            "grudges_restored": 0,
            "pact_gear_pruned": 0,
            "world_roster_rolled_back": 0,
            "epistemic_rolled_back": 0,
            "realms_deleted": 0,
            "realms_rehidden": 0,
            "realms_unpacified": 0,
            "vessels_reverted": 0,
            "room_nodes_deleted": 0,
            "room_edges_deleted": 0,
            "units_unmaterialized": 0,
            "cursor_healed": 0,
            "festival_gossip_deleted": 0,
            "festival_dms_deleted": 0,
            "birthday_gifts_deleted": 0,
            "academic_events_deleted": 0,
            "bestiary_deleted": 0,
            "bestiary_restored": 0,
            "shops_restored": 0,
            "shops_deleted": 0,
            "shop_snapshots_deleted": 0,
        }
    import mechanics.social.relationships.relationship_graph as rg
    from mechanics.intimacy.ledger import delete_intimate_events_after_turn
    from ..world.world_events import rollback_world_events_after_turn
    from ..dossiers import (
        rollback_quest_dossiers_after_turn,
        rollback_session_anomaly_logs_after_turn,
        rollback_session_bestiary_after_turn,
    )
    from .memory import MAX_ROLLING_DIGEST_BULLETS, rebuild_session_digests_fts
    from ..social import rollback_actor_physical_state_after_turn
    from ..social.social_pacing import rollback_social_pacing_state_after_turn
    from ..world.properties import rollback_player_properties_after_turn, grant_or_relocate_starter_quarters
    from ..world.shops_repo import rollback_session_shops_after_turn
    from ..characters.contracts import rollback_entity_contracts_after_turn
    from ..social.roster import rollback_world_roster_after_turn
    from ..social.epistemic import rollback_epistemic_state_after_turn
    from mechanics.world.calendar import (
        normalize_season_length,
        normalize_seasonal_intensity,
        parse_calendar_state,
    )

    t_num = int(turn_number)
    festival_gossip_deleted = 0
    festival_dms_deleted = 0
    restore_quarters_arch: str | None = None
    with UnitOfWork() as conn:
        we_res = rollback_world_events_after_turn(session_id, t_num, conn=conn)
        dos_res = rollback_quest_dossiers_after_turn(session_id, t_num, conn=conn)
        rollback_session_anomaly_logs_after_turn(session_id, t_num, conn=conn)
        bestiary_rb = rollback_session_bestiary_after_turn(session_id, t_num, conn=conn)
        ties_cnt = rg.rollback_ties_after_turn(session_id, t_num, conn=conn)
        phys_res = rollback_actor_physical_state_after_turn(session_id, t_num, conn=conn)
        soc_pacing_res = rollback_social_pacing_state_after_turn(session_id, t_num, conn=conn)
        prop_res = rollback_player_properties_after_turn(session_id, t_num, conn=conn)
        shop_rb = rollback_session_shops_after_turn(conn, session_id, t_num)
        pact_res = rollback_entity_contracts_after_turn(session_id, t_num, conn=conn)
        roster_res = rollback_world_roster_after_turn(session_id, t_num, conn=conn)
        ep_res = rollback_epistemic_state_after_turn(session_id, t_num, conn=conn)
        from mechanics.world.locations.spirit_realm.folklore_veil import rollback_folklore_veil_state_after_turn
        veil_res = rollback_folklore_veil_state_after_turn(session_id, t_num, conn=conn)
        from mechanics.world.locations import rollback_hidden_club_discoveries_after_turn
        hidden_clubs_reverted = rollback_hidden_club_discoveries_after_turn(session_id, t_num, conn=conn)
        from mechanics.world.anomalies.sites.lifecycle import rollback_anomalous_sites_after_turn
        anomalous_sites_reverted = rollback_anomalous_sites_after_turn(session_id, t_num, conn=conn)
        from mechanics.world.locations.realms import rollback_realm_state_after_turn
        realm_rb = rollback_realm_state_after_turn(session_id, t_num, conn=conn)
        from ..world.world_repo import rollback_dynamic_room_nodes_after_turn
        room_tree_rb = rollback_dynamic_room_nodes_after_turn(session_id, t_num, conn=conn)
        intimate_cnt = delete_intimate_events_after_turn(session_id, t_num, conn=conn)
        simple_counts: dict[str, int] = {}
        for spec in get_simple_rollback_specs():
            if not spec.rollback_turn_col or not spec.rollback_result_key:
                continue
            cur_simple = conn.execute(
                f"DELETE FROM {spec.name} WHERE session_id = ? AND {spec.rollback_turn_col} > ?",
                (session_id, t_num),
            )
            simple_counts[spec.rollback_result_key] = int(cur_simple.rowcount or 0)

        if conn.execute(
            "SELECT 1 FROM session_academic_state WHERE session_id = ? LIMIT 1",
            (session_id,),
        ).fetchone() is not None:
            from mechanics.academics.rollback import rollback_academic_state_after_turn
            rollback_academic_state_after_turn(session_id, t_num, conn=conn)

        storm_rb_msg_ids: list[int] = []
        storm_meta_rows = conn.execute(
            "SELECT id, metadata_json FROM commitments_ledger WHERE session_id = ?",
            (session_id,),
        ).fetchall()
        for smr in storm_meta_rows:
            raw_sm_meta = smr["metadata_json"] or "{}"
            try:
                sm_meta = json.loads(raw_sm_meta) if isinstance(raw_sm_meta, str) else dict(raw_sm_meta or {})
            except Exception:
                continue
            if not isinstance(sm_meta, dict):
                continue
            meta_changed = False
            try:
                reloc_turn = int(sm_meta.get("storm_relocation_turn") or 0)
            except (TypeError, ValueError):
                reloc_turn = 0
            if reloc_turn > t_num:
                mid_val = sm_meta.pop("storm_relocation_dm_msg_id", None)
                try:
                    if int(mid_val or 0) > 0:
                        storm_rb_msg_ids.append(int(mid_val))
                except (TypeError, ValueError):
                    pass
                for rk in (
                    "storm_relocated_node_id",
                    "storm_relocated_location",
                    "storm_relocation_dm_sent",
                    "storm_relocation_turn",
                    "storm_shelter_note",
                    "storm_weather_archetype",
                ):
                    if rk in sm_meta:
                        sm_meta.pop(rk, None)
                meta_changed = True
            try:
                headsup_turn = int(sm_meta.get("storm_raincheck_headsup_turn") or 0)
            except (TypeError, ValueError):
                headsup_turn = 0
            if headsup_turn > t_num:
                h_mid_val = sm_meta.pop("storm_raincheck_headsup_msg_id", None)
                try:
                    if int(h_mid_val or 0) > 0:
                        storm_rb_msg_ids.append(int(h_mid_val))
                except (TypeError, ValueError):
                    pass
                for hk in (
                    "storm_raincheck_headsup_sent",
                    "storm_raincheck_headsup_turn",
                    "storm_weather_note",
                    "storm_weather_archetype",
                ):
                    if hk in sm_meta:
                        sm_meta.pop(hk, None)
                meta_changed = True
            if meta_changed:
                conn.execute(
                    "UPDATE commitments_ledger SET metadata_json = ? WHERE id = ?",
                    (json.dumps(sm_meta), smr["id"]),
                )
        if storm_rb_msg_ids:
            sm_ph = ",".join("?" for _ in storm_rb_msg_ids)
            conn.execute(
                f"DELETE FROM phone_messages WHERE session_id = ? AND id IN ({sm_ph})",
                [session_id, *storm_rb_msg_ids],
            )

        conn.execute(
            """DELETE FROM inventory
               WHERE is_quest_locked = 1
                 AND linked_quest_id != ''
                 AND linked_quest_id NOT IN (SELECT quest_id FROM quests WHERE session_id = ?)
                 AND (
                     character_id IN (SELECT id FROM characters WHERE active_session_id = ? OR user_id IN (SELECT user_id FROM session_members WHERE session_id = ?))
                     OR user_id IN (SELECT user_id FROM session_members WHERE session_id = ?)
                 )""",
            (session_id, session_id, session_id, session_id),
        )
        conn.execute(
            """UPDATE inventory
               SET is_quest_locked = 0, linked_quest_id = ''
               WHERE is_quest_locked = 1
                 AND linked_quest_id != ''
                 AND (
                     linked_quest_id IN (SELECT quest_id FROM quest_dossiers WHERE session_id = ? AND status_stage = 'pitch')
                     OR linked_quest_id IN (SELECT quest_id FROM quests WHERE session_id = ? AND dossier_stage = 'pitch')
                 )
                 AND (
                     character_id IN (SELECT id FROM characters WHERE active_session_id = ? OR user_id IN (SELECT user_id FROM session_members WHERE session_id = ?))
                     OR user_id IN (SELECT user_id FROM session_members WHERE session_id = ?)
                 )""",
            (session_id, session_id, session_id, session_id, session_id),
        )

        cur_ch = conn.execute(
            "DELETE FROM session_chronicles WHERE session_id = ? AND (turn_end > ? OR (created_turn > 0 AND created_turn > ?))",
            (session_id, t_num, t_num),
        )
        ch_cnt = cur_ch.rowcount

        cur_dg = conn.execute(
            "DELETE FROM session_digests WHERE session_id = ? AND turn_end > ?",
            (session_id, t_num),
        )
        dg_cnt = cur_dg.rowcount

        conn.execute(
            "UPDATE session_digests SET compacted_count = 0, compacted_at_turn = 0, is_compacted = 0 WHERE session_id = ?",
            (session_id,),
        )
        surv_chronicles = conn.execute(
            "SELECT bullet_count, created_turn, turn_end FROM session_chronicles WHERE session_id = ? ORDER BY chapter_number ASC, id ASC",
            (session_id,),
        ).fetchall()
        rem_to_mark = sum(max(0, int(sc["bullet_count"] or 15)) for sc in surv_chronicles)
        last_compacted_turn = max(
            [int(sc["created_turn"] or sc["turn_end"] or 0) for sc in surv_chronicles],
            default=0,
        )
        if rem_to_mark > 0:
            dg_rows = conn.execute(
                "SELECT id, summary_bullets_json FROM session_digests WHERE session_id = ? ORDER BY turn_end ASC, id ASC",
                (session_id,),
            ).fetchall()
            for dr in dg_rows:
                if rem_to_mark <= 0:
                    break
                try:
                    dr_bullets = json.loads(dr["summary_bullets_json"] or "[]")
                except Exception:
                    dr_bullets = []
                if not isinstance(dr_bullets, list) or not dr_bullets:
                    continue
                take = min(rem_to_mark, len(dr_bullets))
                is_comp = 1 if take >= len(dr_bullets) else 0
                conn.execute(
                    "UPDATE session_digests SET compacted_count = ?, compacted_at_turn = ?, is_compacted = ? WHERE id = ?",
                    (take, last_compacted_turn, is_comp, dr["id"]),
                )
                rem_to_mark -= take

        rebuild_session_digests_fts(conn, session_id)

        rem_rows = conn.execute(
            "SELECT summary_bullets_json, compacted_count FROM session_digests WHERE session_id = ? AND is_compacted = 0 ORDER BY turn_end ASC, id ASC",
            (session_id,),
        ).fetchall()
        rem_bullets: list[str] = []
        for rr in rem_rows:
            try:
                b_list = json.loads(rr["summary_bullets_json"] or "[]")
                if isinstance(b_list, list):
                    cc = int(rr["compacted_count"] or 0)
                    for b in b_list[cc:]:
                        if isinstance(b, str) and b.strip():
                            rem_bullets.append(b.strip())
            except Exception:
                pass
        conn.execute(
            """UPDATE sessions
               SET chapter_digest_json = ?,
                   turn_count = MIN(COALESCE(turn_count, 0), ?),
                   last_digested_turn = MIN(COALESCE(last_digested_turn, 0), ?),
                   updated_at = ?
               WHERE id = ?""",
            (json.dumps(rem_bullets[-MAX_ROLLING_DIGEST_BULLETS:]), t_num, t_num, time.time(), session_id),
        )

        # Recompute sessions.current_chapter from surviving active story quest after turn T (Decision D3)
        surv_sq = conn.execute(
            """SELECT q.quest_id, qd.climax_spec_json, qd.pitch_stub_json
               FROM quests q
               LEFT JOIN quest_dossiers qd ON q.session_id = qd.session_id AND q.quest_id = qd.quest_id
               WHERE q.session_id = ? AND (q.is_story_quest = 1 OR LOWER(q.quest_type) IN ('story quest', 'main quest') OR q.quest_id LIKE 'SQ-%')
                 AND q.status = 'Active'
               ORDER BY q.id DESC LIMIT 1""",
            (session_id,),
        ).fetchone()
        rev_ch = None
        if surv_sq:
            try:
                c_spec = json.loads(surv_sq["climax_spec_json"] or "{}")
                if isinstance(c_spec, dict) and c_spec.get("chapter"):
                    rev_ch = int(c_spec["chapter"])
            except Exception:
                pass
            if rev_ch is None:
                try:
                    p_stub = json.loads(surv_sq["pitch_stub_json"] or "{}")
                    if isinstance(p_stub, dict) and p_stub.get("chapter"):
                        rev_ch = int(p_stub["chapter"])
                except Exception:
                    pass
        if rev_ch is not None and rev_ch >= 1:
            conn.execute("UPDATE sessions SET current_chapter = ? WHERE id = ?", (rev_ch, session_id))
        c_rows = conn.execute("SELECT * FROM contacts WHERE session_id = ?", (session_id,)).fetchall()
        for cr in c_rows:
            cd_item = dict(cr)
            try:
                cd_item["relations"] = json.loads(cd_item.get("relations_json") or "{}")
            except Exception:
                cd_item["relations"] = {}
            mat = rg.materialize_relations(session_id, cd_item, conn=conn)
            basic_changed = False
            basic_obj = None
            try:
                basic_raw = cd_item.get("basic_info_json") or "{}"
                basic_obj = json.loads(basic_raw) if isinstance(basic_raw, str) else dict(basic_raw or {})
                if isinstance(basic_obj, dict):
                    pend_req = basic_obj.get("pending_outfit_request")
                    if isinstance(pend_req, dict):
                        if int(pend_req.get("turn_requested") or 0) > t_num:
                            basic_obj.pop("pending_outfit_request", None)
                            basic_changed = True
                        elif str(pend_req.get("status") or "") == "fulfilled" and int(pend_req.get("turn_fulfilled") or 0) > t_num:
                            pend_req["status"] = "deferred_to_venue_or_date"
                            pend_req.pop("turn_fulfilled", None)
                            basic_changed = True
            except Exception:
                basic_changed = False
            if basic_changed and isinstance(basic_obj, dict):
                conn.execute(
                    "UPDATE contacts SET relations_json = ?, basic_info_json = ? WHERE id = ?",
                    (json.dumps(mat), json.dumps(basic_obj), cd_item["id"]),
                )
            else:
                conn.execute("UPDATE contacts SET relations_json = ? WHERE id = ?", (json.dumps(mat), cd_item["id"]))

        snap_row = conn.execute(
            "SELECT last_turn_snapshot_json, extra_json FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        cur_extra: dict[str, Any] = {}
        extra_dirty = False
        try:
            parsed_extra = json.loads((snap_row["extra_json"] if snap_row else None) or "{}")
            if isinstance(parsed_extra, dict):
                cur_extra = parsed_extra
        except Exception:
            cur_extra = {}
        # Clean up stale chapter transition metadata in extra_json if transition happened after turn T
        try:
            if int(cur_extra.get("_last_transition_turn") or -1) > t_num:
                cur_extra.pop("_last_transition_quest_id", None)
                cur_extra.pop("_last_transition_turn", None)
                extra_dirty = True
        except Exception:
            pass

        # Prune festival/birthday phone gossip & DMs recorded on rolled-back turns (> t_num)
        raw_fp_rows = cur_extra.get("_festival_phone_turn_rows")
        if isinstance(raw_fp_rows, list) and raw_fp_rows:
            kept_fp_rows: list[dict[str, Any]] = []
            rb_gossip_ids: list[int] = []
            rb_msg_ids: list[int] = []
            for fp_entry in raw_fp_rows:
                if not isinstance(fp_entry, dict):
                    continue
                try:
                    fp_turn = int(fp_entry.get("turn") or 0)
                except (TypeError, ValueError):
                    fp_turn = 0
                if fp_turn > t_num:
                    for gid in fp_entry.get("gossip_ids") or ():
                        try:
                            gid_i = int(gid)
                            if gid_i > 0:
                                rb_gossip_ids.append(gid_i)
                        except (TypeError, ValueError):
                            continue
                    for mid in fp_entry.get("message_ids") or ():
                        try:
                            mid_i = int(mid)
                            if mid_i > 0:
                                rb_msg_ids.append(mid_i)
                        except (TypeError, ValueError):
                            continue
                else:
                    kept_fp_rows.append(fp_entry)
            if rb_gossip_ids:
                g_ph = ",".join("?" for _ in rb_gossip_ids)
                cur_g = conn.execute(
                    f"DELETE FROM phone_gossip_feed WHERE session_id = ? AND id IN ({g_ph})",
                    [session_id, *rb_gossip_ids],
                )
                festival_gossip_deleted += int(cur_g.rowcount or 0)
            if rb_msg_ids:
                m_ph = ",".join("?" for _ in rb_msg_ids)
                cur_m = conn.execute(
                    f"DELETE FROM phone_messages WHERE session_id = ? AND id IN ({m_ph})",
                    [session_id, *rb_msg_ids],
                )
                festival_dms_deleted += int(cur_m.rowcount or 0)
            if len(kept_fp_rows) != len(raw_fp_rows):
                if kept_fp_rows:
                    cur_extra["_festival_phone_turn_rows"] = kept_fp_rows
                else:
                    cur_extra.pop("_festival_phone_turn_rows", None)
                extra_dirty = True

        # Prune safe-zone birthday keepsake items granted on rolled-back turns (> t_num)
        birthday_gifts_deleted = 0
        raw_bg_rows = cur_extra.get("_birthday_gift_turn_rows")
        if isinstance(raw_bg_rows, list) and raw_bg_rows:
            kept_bg_rows: list[dict[str, Any]] = []
            rb_item_ids: list[int] = []
            for bg_entry in raw_bg_rows:
                if not isinstance(bg_entry, dict):
                    continue
                try:
                    bg_turn = int(bg_entry.get("turn") or 0)
                except (TypeError, ValueError):
                    bg_turn = 0
                if bg_turn > t_num:
                    for iid in bg_entry.get("item_ids") or ():
                        try:
                            iid_i = int(iid)
                            if iid_i > 0:
                                rb_item_ids.append(iid_i)
                        except (TypeError, ValueError):
                            continue
                else:
                    kept_bg_rows.append(bg_entry)
            if rb_item_ids:
                i_ph = ",".join("?" for _ in rb_item_ids)
                cur_bi = conn.execute(
                    f"""DELETE FROM inventory
                        WHERE id IN ({i_ph})
                          AND (
                            character_id IN (
                              SELECT c.id FROM characters c
                              JOIN sessions s ON s.id = ?
                              WHERE c.id = s.character_id
                                 OR c.active_session_id = s.id
                                 OR (
                                   c.is_active = 1
                                   AND (c.active_session_id IS NULL OR c.active_session_id = s.id)
                                   AND (
                                     c.user_id = s.host_user_id
                                     OR c.user_id IN (SELECT user_id FROM session_members WHERE session_id = ?)
                                   )
                                 )
                            )
                            OR (
                              character_id IS NULL
                              AND (
                                user_id = (SELECT host_user_id FROM sessions WHERE id = ?)
                                OR user_id IN (SELECT user_id FROM session_members WHERE session_id = ?)
                              )
                            )
                          )""",
                    [*rb_item_ids, session_id, session_id, session_id, session_id],
                )
                birthday_gifts_deleted += int(cur_bi.rowcount or 0)
            if len(kept_bg_rows) != len(raw_bg_rows):
                if kept_bg_rows:
                    cur_extra["_birthday_gift_turn_rows"] = kept_bg_rows
                else:
                    cur_extra.pop("_birthday_gift_turn_rows", None)
                extra_dirty = True

        if snap_row and snap_row["last_turn_snapshot_json"]:
            try:
                snap_obj = json.loads(snap_row["last_turn_snapshot_json"] or "{}")
                pre_t = snap_obj.get("pre_turn") if isinstance(snap_obj, dict) else None
                pre_tc = (
                    int(pre_t["pre_turn_count"])
                    if isinstance(pre_t, dict) and pre_t.get("pre_turn_count") is not None
                    else -1
                )
                loc_snap: dict[str, Any] | None = None
                if isinstance(pre_t, dict) and pre_tc == t_num:
                    loc_snap = pre_t
                elif isinstance(cur_extra.get("_turn_location_snapshots"), dict):
                    snap_map = cur_extra["_turn_location_snapshots"]
                    if str(t_num) in snap_map and isinstance(snap_map[str(t_num)], dict):
                        loc_snap = snap_map[str(t_num)]
                    else:
                        best_k = None
                        best_t = -1
                        for k_str, k_val in snap_map.items():
                            if isinstance(k_val, dict) and str(k_str).lstrip("-").isdigit():
                                k_int = int(k_str)
                                if best_t < k_int <= t_num:
                                    best_t = k_int
                                    best_k = k_str
                        if best_k is not None:
                            loc_snap = snap_map[best_k]

                if isinstance(loc_snap, dict):
                    pre_loc = loc_snap.get("location")
                    pre_nid = str(loc_snap.get("current_node_id") or "").strip()
                    pre_fp = loc_snap.get("focal_point")
                    wait_relocated = False
                    if pre_loc is not None or pre_nid:
                        nid_ok = True
                        if pre_nid:
                            nid_ok = bool(
                                conn.execute(
                                    "SELECT 1 FROM world_nodes WHERE session_id = ? AND node_id = ?",
                                    (session_id, pre_nid),
                                ).fetchone()
                            )
                        if nid_ok:
                            conn.execute(
                                """UPDATE sessions
                                   SET current_location = COALESCE(?, current_location),
                                       current_node_id = COALESCE(?, current_node_id),
                                       focal_point = COALESCE(?, focal_point),
                                       updated_at = ?
                                   WHERE id = ?""",
                                (
                                    pre_loc if pre_loc is not None else None,
                                    pre_nid if pre_nid else None,
                                    pre_fp if pre_fp is not None else None,
                                    time.time(),
                                    session_id,
                                ),
                            )
                        elif pre_nid:
                            from ..world import (
                                fix_dangling_session_node_after_collapse,
                                format_node_tiered_location,
                                resolve_node_id_from_location,
                            )

                            alt_nid = (
                                str(resolve_node_id_from_location(session_id, str(pre_loc)) or "").strip()
                                if pre_loc
                                else ""
                            )
                            alt_exists = bool(
                                alt_nid
                                and conn.execute(
                                    "SELECT 1 FROM world_nodes WHERE session_id = ? AND node_id = ?",
                                    (session_id, alt_nid),
                                ).fetchone()
                            )
                            if alt_exists:
                                alt_loc = format_node_tiered_location(session_id, alt_nid) or str(pre_loc or "")
                                conn.execute(
                                    "UPDATE sessions SET current_location = ?, current_node_id = ?, focal_point = '', updated_at = ? WHERE id = ?",
                                    (alt_loc, alt_nid, time.time(), session_id),
                                )
                            else:
                                conn.execute(
                                    "UPDATE sessions SET current_node_id = ?, updated_at = ? WHERE id = ?",
                                    (pre_nid, time.time(), session_id),
                                )
                                fix_dangling_session_node_after_collapse(session_id, conn=conn)
                                reloc_row = conn.execute(
                                    "SELECT extra_json FROM sessions WHERE id = ?",
                                    (session_id,),
                                ).fetchone()
                                if reloc_row and reloc_row["extra_json"]:
                                    try:
                                        reloc_extra = json.loads(reloc_row["extra_json"] or "{}")
                                        if isinstance(reloc_extra, dict) and "waiting_outside_companions" in reloc_extra:
                                            cur_extra["waiting_outside_companions"] = list(
                                                reloc_extra["waiting_outside_companions"] or []
                                            )
                                    except Exception:
                                        pass
                                wait_relocated = True
                    if (
                        not wait_relocated
                        and "waiting_outside_companions" in loc_snap
                        and isinstance(loc_snap["waiting_outside_companions"], list)
                    ):
                        cur_extra["waiting_outside_companions"] = list(loc_snap["waiting_outside_companions"])
                        extra_dirty = True
                if isinstance(loc_snap, dict) and isinstance(loc_snap.get("scene_stage_state"), dict):
                    cur_extra["scene_stage_state"] = dict(loc_snap["scene_stage_state"])
                    extra_dirty = True
                elif "scene_stage_state" in cur_extra:
                    cur_extra.pop("scene_stage_state", None)
                    extra_dirty = True
                if isinstance(loc_snap, dict) and isinstance(loc_snap.get("etiquette_strikes"), dict):
                    if loc_snap["etiquette_strikes"]:
                        cur_extra["etiquette_strikes"] = dict(loc_snap["etiquette_strikes"])
                    else:
                        cur_extra.pop("etiquette_strikes", None)
                    extra_dirty = True
                if isinstance(loc_snap, dict) and isinstance(loc_snap.get("scene_friction"), dict):
                    if loc_snap["scene_friction"]:
                        _sf_loc_rb = copy.deepcopy(loc_snap["scene_friction"])
                        if isinstance(_sf_loc_rb.get("threat_clock_ticked_locations"), (tuple, list)):
                            _sf_loc_rb["threat_clock_ticked_locations"] = [
                                str(x) for x in _sf_loc_rb["threat_clock_ticked_locations"]
                            ]
                        cur_extra["scene_friction"] = _sf_loc_rb
                    else:
                        cur_extra.pop("scene_friction", None)
                    extra_dirty = True

                # Restore pre-turn props_state for all nodes touched in turns > t_num
                props_restore_map: dict[str, Any] = {}
                if isinstance(cur_extra.get("_turn_location_snapshots"), dict):
                    snap_map_rb = cur_extra["_turn_location_snapshots"]
                    ordered_keys = sorted(
                        (
                            sk
                            for sk in snap_map_rb
                            if str(sk).lstrip("-").isdigit() and int(sk) >= t_num
                        ),
                        key=lambda k: int(k),
                    )
                    for sk in ordered_keys:
                        sv = snap_map_rb.get(sk)
                        if isinstance(sv, dict) and isinstance(sv.get("node_props_state"), dict):
                            for r_nid, r_pstate in sv["node_props_state"].items():
                                props_restore_map.setdefault(str(r_nid), r_pstate)
                if isinstance(pre_t, dict) and pre_tc >= t_num and isinstance(pre_t.get("node_props_state"), dict):
                    for r_nid, r_pstate in pre_t["node_props_state"].items():
                        if pre_tc == t_num:
                            props_restore_map[str(r_nid)] = r_pstate
                        else:
                            props_restore_map.setdefault(str(r_nid), r_pstate)
                for r_nid, r_pstate in props_restore_map.items():
                    _restore_node_props_state_tx(conn, session_id, r_nid, r_pstate)

                if isinstance(cur_extra.get("_turn_location_snapshots"), dict):
                    pruned_snaps = {
                        sk: sv
                        for sk, sv in cur_extra["_turn_location_snapshots"].items()
                        if not (str(sk).lstrip("-").isdigit() and int(sk) > t_num)
                    }
                    if pruned_snaps != cur_extra["_turn_location_snapshots"]:
                        cur_extra["_turn_location_snapshots"] = pruned_snaps
                        extra_dirty = True

                cal_snap = (
                    pre_t
                    if (isinstance(pre_t, dict) and pre_tc == t_num)
                    else (
                        loc_snap
                        if isinstance(loc_snap, dict)
                        and any(k in loc_snap for k in ("current_day", "current_minute", "season_length", "calendar_state", "merchant"))
                        else None
                    )
                )
                if isinstance(cal_snap, dict):
                    cal_sets: list[str] = []
                    cal_vals: list[Any] = []
                    if cal_snap.get("current_day") is not None:
                        cal_sets.append("current_day = ?")
                        cal_vals.append(max(1, int(cal_snap["current_day"])))
                    if cal_snap.get("current_minute") is not None:
                        cal_sets.append("current_minute = ?")
                        cal_vals.append(int(cal_snap["current_minute"]) % 1440)
                    if cal_snap.get("season_length") is not None:
                        cal_sets.append("season_length = ?")
                        cal_vals.append(normalize_season_length(cal_snap["season_length"]))
                    if "calendar_state" in cal_snap:
                        raw_cs = cal_snap.get("calendar_state")
                        cs_dict = parse_calendar_state(raw_cs) if raw_cs is not None else {}
                        live_cal_row = conn.execute(
                            "SELECT calendar_state_json FROM sessions WHERE id = ?",
                            (session_id,),
                        ).fetchone()
                        live_cal = (
                            parse_calendar_state(live_cal_row["calendar_state_json"])
                            if live_cal_row and live_cal_row["calendar_state_json"]
                            else {}
                        )
                        if "seasonal_mechanics_intensity" not in cs_dict and "seasonal_mechanics_intensity" in live_cal:
                            # Legacy pre-v69 snapshot without intensity: preserve live session intensity if configured.
                            cs_dict["seasonal_mechanics_intensity"] = normalize_seasonal_intensity(
                                live_cal.get("seasonal_mechanics_intensity")
                            )
                        # UI-only Personal Calendar Pins are independent of turn timeline and survive turn rollbacks.
                        if isinstance(live_cal.get("pins"), dict) and live_cal["pins"]:
                            cs_dict["pins"] = copy.deepcopy(live_cal["pins"])
                        else:
                            cs_dict.pop("pins", None)
                        cal_sets.append("calendar_state_json = ?")
                        cal_vals.append(json.dumps(cs_dict, default=str))
                    if "merchant" in cal_snap and isinstance(cal_snap.get("merchant"), dict):
                        cal_sets.append("merchant_json = ?")
                        cal_vals.append(json.dumps(cal_snap["merchant"], default=str))
                    if cal_sets:
                        cal_sets.append("updated_at = ?")
                        cal_vals.extend([time.time(), session_id])
                        conn.execute(
                            f"UPDATE sessions SET {', '.join(cal_sets)} WHERE id = ?",
                            tuple(cal_vals),
                        )
                eff_phone_snap: dict[str, Any] = {}
                if isinstance(pre_t, dict) and pre_tc == t_num:
                    eff_phone_snap = pre_t
                elif isinstance(cur_extra.get("_turn_location_snapshots"), dict):
                    snap_map_ph = cur_extra["_turn_location_snapshots"]
                    if str(t_num) in snap_map_ph and isinstance(snap_map_ph[str(t_num)], dict):
                        eff_phone_snap = snap_map_ph[str(t_num)]
                    else:
                        later_keys = sorted(
                            (
                                k_str
                                for k_str, k_val in snap_map_ph.items()
                                if isinstance(k_val, dict)
                                and str(k_str).lstrip("-").isdigit()
                                and int(k_str) > t_num
                            ),
                            key=lambda k: int(k),
                        )
                        if later_keys:
                            eff_phone_snap = snap_map_ph[later_keys[0]]
                if not eff_phone_snap and isinstance(pre_t, dict) and pre_tc > t_num:
                    eff_phone_snap = pre_t
                eff_max_pm_id = eff_phone_snap.get("pre_phone_msg_max_id")
                if eff_max_pm_id is not None:
                    try:
                        max_pm_id = max(0, int(eff_max_pm_id))
                        cur_pm_rb = conn.execute(
                            "DELETE FROM phone_messages WHERE session_id = ? AND id > ?",
                            (session_id, max_pm_id),
                        )
                        festival_dms_deleted += int(cur_pm_rb.rowcount or 0)
                    except (TypeError, ValueError):
                        pass
                eff_max_pg_id = eff_phone_snap.get("pre_phone_gossip_max_id")
                if eff_max_pg_id is not None:
                    try:
                        max_pg_id = max(0, int(eff_max_pg_id))
                        cur_pg_rb = conn.execute(
                            "DELETE FROM phone_gossip_feed WHERE session_id = ? AND id > ?",
                            (session_id, max_pg_id),
                        )
                        festival_gossip_deleted += int(cur_pg_rb.rowcount or 0)
                    except (TypeError, ValueError):
                        pass
                restored_day = cal_snap.get("current_day") if isinstance(cal_snap, dict) else None
                if restored_day is not None:
                    try:
                        safe_rb_day = max(1, int(restored_day))
                        conn.execute(
                            "DELETE FROM phone_daily_interactions WHERE session_id = ? AND current_day > ?",
                            (session_id, safe_rb_day),
                        )
                        eff_pd_rows = eff_phone_snap.get("pre_phone_daily_rows")
                        if isinstance(eff_pd_rows, list):
                            conn.execute(
                                "DELETE FROM phone_daily_interactions WHERE session_id = ? AND current_day = ?",
                                (session_id, safe_rb_day),
                            )
                            for pd_r in eff_pd_rows:
                                if not isinstance(pd_r, dict) or not pd_r.get("npc_id") or not pd_r.get("intent"):
                                    continue
                                conn.execute(
                                    """INSERT INTO phone_daily_interactions
                                       (session_id, npc_id, current_day, intent, attempt_count, success_count,
                                        over_limit_count, last_outcome, metadata_json, updated_at)
                                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                    (
                                        session_id,
                                        str(pd_r["npc_id"]),
                                        int(pd_r.get("current_day") or safe_rb_day),
                                        str(pd_r["intent"]),
                                        int(pd_r.get("attempt_count") or 0),
                                        int(pd_r.get("success_count") or 0),
                                        int(pd_r.get("over_limit_count") or 0),
                                        str(pd_r.get("last_outcome") or ""),
                                        str(pd_r.get("metadata_json") or "{}"),
                                        float(pd_r.get("updated_at") or time.time()),
                                    ),
                                )
                    except (TypeError, ValueError):
                        pass

                if isinstance(pre_t, dict):
                    if any(k in pre_t for k in ("event_pity_counter", "rumor_pity_counter", "minor_event_pity_counter")):
                        conn.execute(
                            """UPDATE sessions
                               SET event_pity_counter = COALESCE(?, event_pity_counter),
                                   rumor_pity_counter = COALESCE(?, rumor_pity_counter),
                                   minor_event_pity_counter = COALESCE(?, minor_event_pity_counter),
                                   updated_at = ?
                               WHERE id = ?""",
                            (
                                float(pre_t["event_pity_counter"]) if pre_t.get("event_pity_counter") is not None else None,
                                float(pre_t["rumor_pity_counter"]) if pre_t.get("rumor_pity_counter") is not None else None,
                                float(pre_t["minor_event_pity_counter"]) if pre_t.get("minor_event_pity_counter") is not None else None,
                                time.time(),
                                session_id,
                            ),
                        )
                    if "enemies" in pre_t or "nearby_enemies" in pre_t:
                        pre_enemies = pre_t.get("enemies") if "enemies" in pre_t else pre_t.get("nearby_enemies")
                        if isinstance(pre_enemies, list):
                            conn.execute(
                                "UPDATE sessions SET nearby_enemies_json = ?, updated_at = ? WHERE id = ?",
                                (json.dumps(pre_enemies, default=str), time.time(), session_id),
                            )
                    if "party_npcs" in pre_t and isinstance(pre_t["party_npcs"], list):
                        conn.execute(
                            "UPDATE sessions SET party_npcs_json = ?, updated_at = ? WHERE id = ?",
                            (json.dumps(pre_t["party_npcs"], default=str), time.time(), session_id),
                        )
                    if "combat_threat_ledger" in pre_t or "combat_threat_ledger_json" in pre_t:
                        tl = pre_t.get("combat_threat_ledger") if "combat_threat_ledger" in pre_t else pre_t.get("combat_threat_ledger_json")
                        tl_str = tl if isinstance(tl, str) else json.dumps(tl or {}, default=str)
                        conn.execute(
                            "UPDATE sessions SET combat_threat_ledger_json = ?, updated_at = ? WHERE id = ?",
                            (tl_str, time.time(), session_id),
                        )
                    if "combat_boss_telegraph" in pre_t or "combat_boss_telegraph_json" in pre_t:
                        bt = pre_t.get("combat_boss_telegraph") if "combat_boss_telegraph" in pre_t else pre_t.get("combat_boss_telegraph_json")
                        bt_str = bt if isinstance(bt, str) else json.dumps(bt or {}, default=str)
                        conn.execute(
                            "UPDATE sessions SET combat_boss_telegraph_json = ?, updated_at = ? WHERE id = ?",
                            (bt_str, time.time(), session_id),
                        )
                    # etiquette_strikes: only the snapshot taken AT the rollback target turn is authoritative;
                    # older multi-turn rewinds are already restored from _turn_location_snapshots above.
                    if "etiquette_strikes" in pre_t and pre_tc == t_num:
                        _pre_es = pre_t.get("etiquette_strikes")
                        if isinstance(_pre_es, dict) and _pre_es:
                            cur_extra["etiquette_strikes"] = dict(_pre_es)
                        else:
                            cur_extra.pop("etiquette_strikes", None)
                        extra_dirty = True
                    if "scene_friction" in pre_t and pre_tc == t_num:
                        _pre_sf = pre_t.get("scene_friction")
                        if isinstance(_pre_sf, dict) and _pre_sf:
                            _sf_pre_rb = copy.deepcopy(_pre_sf)
                            if isinstance(_sf_pre_rb.get("threat_clock_ticked_locations"), (tuple, list)):
                                _sf_pre_rb["threat_clock_ticked_locations"] = [
                                    str(x) for x in _sf_pre_rb["threat_clock_ticked_locations"]
                                ]
                            cur_extra["scene_friction"] = _sf_pre_rb
                        else:
                            cur_extra.pop("scene_friction", None)
                        extra_dirty = True
                    if (
                        "player_resonance_pips" in pre_t
                        or "telemetry_calibrations_used" in pre_t
                        or "anomalous_faction_state" in pre_t
                        or ("daily_incursions" in pre_t and pre_t.get("daily_incursions") is not None and pre_tc == t_num)
                    ):
                        for _tk in ("_last_transition_turn", "_last_transition_quest_id", "_chapter_transition_marker"):
                            cur_extra.pop(_tk, None)
                        if "player_resonance_pips" in pre_t:
                            raw_pre_pips = pre_t.get("player_resonance_pips")
                            cur_extra["player_resonance_pips"] = (
                                dict(raw_pre_pips) if isinstance(raw_pre_pips, dict) else int(raw_pre_pips or 0)
                            )
                        if "telemetry_calibrations_used" in pre_t and isinstance(pre_t["telemetry_calibrations_used"], dict):
                            cur_extra["telemetry_calibrations_used"] = dict(pre_t["telemetry_calibrations_used"])
                        if "anomalous_faction_state" in pre_t and isinstance(pre_t["anomalous_faction_state"], dict):
                            pre_afs = dict(pre_t["anomalous_faction_state"])
                            post_afs = cur_extra.get("anomalous_faction_state") if isinstance(cur_extra.get("anomalous_faction_state"), dict) else {}
                            pre_arch = str(pre_afs.get("faction_archetype_key") or "").strip().lower()
                            post_arch = str((post_afs or {}).get("faction_archetype_key") or "").strip().lower()
                            cur_extra["anomalous_faction_state"] = pre_afs
                            if pre_arch != post_arch:
                                restore_quarters_arch = pre_arch or (
                                    "student_freelancer"
                                    if str(pre_afs.get("origin_mode") or "").strip().lower() == "student"
                                    else "freelancer"
                                )
                        if "daily_incursions" in pre_t and pre_t.get("daily_incursions") is not None and pre_tc == t_num:
                            cur_extra["daily_incursions"] = list(pre_t["daily_incursions"])
                            cur_extra["daily_breaches"] = list(pre_t["daily_incursions"])
                        extra_dirty = True
                    if "party_factions" in pre_t and isinstance(pre_t["party_factions"], dict):
                        for pf_uid_raw, pf_data in pre_t["party_factions"].items():
                            if not isinstance(pf_data, dict):
                                continue
                            try:
                                pf_uid = int(pf_uid_raw)
                            except (TypeError, ValueError):
                                continue
                            jf_id = str(pf_data.get("joined_faction_id") or "")
                            if "faction_rank" in pf_data or "faction_title" in pf_data:
                                conn.execute(
                                    "UPDATE characters SET joined_faction_id = ?, faction_rank = ?, faction_title = ? WHERE user_id = ? AND (active_session_id = ? OR is_active = 1)",
                                    (
                                        jf_id,
                                        int(pf_data.get("faction_rank") or 0),
                                        str(pf_data.get("faction_title") or ""),
                                        pf_uid,
                                        session_id,
                                    ),
                                )
                            else:
                                conn.execute(
                                    "UPDATE characters SET joined_faction_id = ? WHERE user_id = ? AND (active_session_id = ? OR is_active = 1)",
                                    (jf_id, pf_uid, session_id),
                                )
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        if extra_dirty:
            conn.execute(
                "UPDATE sessions SET extra_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(cur_extra, default=str), time.time(), session_id),
            )
        if restore_quarters_arch:
            try:
                grant_or_relocate_starter_quarters(session_id, restore_quarters_arch, conn=conn)
            except Exception as exc:
                log.warning(
                    "Starter quarters rollback failed for session %s -> %s: %s",
                    session_id,
                    restore_quarters_arch,
                    exc,
                )

    invoked_hooks: set[int] = set()
    if callable(invalidate_cache_cb):
        invoked_hooks.add(id(invalidate_cache_cb))
        invalidate_cache_cb(int(session_id))
    for hook in tuple(_SESSION_ROLLBACK_HOOKS):
        if id(hook) not in invoked_hooks:
            invoked_hooks.add(id(hook))
            hook(int(session_id))
    return {
        "ties_rolled_back": ties_cnt,
        "intimate_events_deleted": intimate_cnt,
        "commitments_deleted": simple_counts.get("commitments_deleted", 0),
        "world_events_rolled_back": we_res.get("total_rolled_back", 0),
        "dossiers_rolled_back": dos_res.get("dossiers_rolled_back", 0),
        "spines_rolled_back": dos_res.get("spines_rolled_back", 0),
        "npc_memories_deleted": simple_counts.get("npc_memories_deleted", 0),
        "digests_deleted": dg_cnt,
        "chronicles_deleted": ch_cnt,
        "turn_outcomes_deleted": simple_counts.get("turn_outcomes_deleted", 0),
        "session_clues_deleted": simple_counts.get("session_clues_deleted", 0),
        "physical_actors_restored": phys_res.get("physical_actors_restored", 0),
        "garments_restored": phys_res.get("garments_restored", 0),
        "social_discoveries_deleted": soc_pacing_res.get("discoveries_deleted", 0),
        "social_composure_restored": soc_pacing_res.get("composure_restored", 0),
        "social_daily_restored": soc_pacing_res.get("daily_restored", 0),
        "social_topics_restored": soc_pacing_res.get("topics_restored", 0),
        "properties_deleted": prop_res.get("properties_deleted", 0),
        "spare_keys_pruned": prop_res.get("spare_keys_pruned", 0),
        "folklore_villages_reverted": veil_res.get("villages_reverted", 0),
        "leyline_reverted": veil_res.get("leyline_reverted", 0),
        "folklore_hydrations_reverted": veil_res.get("hydrations_reverted", 0),
        "folklore_forms_reverted": veil_res.get("forms_reverted", 0),
        "folklore_tokens_reverted": veil_res.get("tokens_reverted", 0),
        "folklore_companions_pruned": veil_res.get("companions_pruned", 0),
        "spirit_nodes_rehidden": veil_res.get("spirit_nodes_rehidden", 0),
        "spirit_portals_rehidden": veil_res.get("spirit_portals_rehidden", 0),
        "spirit_courts_deleted": veil_res.get("spirit_courts_deleted", 0),
        "spirit_rep_reverted": veil_res.get("spirit_rep_reverted", 0),
        "ghoul_tolls_refunded": veil_res.get("ghoul_tolls_refunded", 0),
        "cottages_reverted": veil_res.get("cottages_reverted", 0),
        "commissions_reverted": veil_res.get("commissions_reverted", 0),
        "hidden_clubs_reverted": hidden_clubs_reverted,
        "anomalous_sites_reverted": anomalous_sites_reverted,
        "contracts_restored": pact_res.get("contracts_restored", 0),
        "grudges_restored": pact_res.get("grudges_restored", 0),
        "pact_gear_pruned": pact_res.get("pact_gear_pruned", 0),
        "world_roster_rolled_back": (
            roster_res.get("roster_deleted", 0)
            + roster_res.get("roster_restored", 0)
            + roster_res.get("promoted_contacts_reverted", 0)
        ),
        "epistemic_rolled_back": (
            ep_res.get("facts_deleted", 0)
            + ep_res.get("facts_restored", 0)
            + ep_res.get("knowledge_deleted", 0)
            + ep_res.get("knowledge_restored", 0)
        ),
        "realms_deleted": realm_rb.get("realms_deleted", 0),
        "realms_rehidden": realm_rb.get("realms_rehidden", 0),
        "realms_unpacified": realm_rb.get("realms_unpacified", 0),
        "vessels_reverted": realm_rb.get("vessels_reverted", 0),
        "room_nodes_deleted": room_tree_rb.get("room_nodes_deleted", 0),
        "room_edges_deleted": room_tree_rb.get("room_edges_deleted", 0),
        "units_unmaterialized": room_tree_rb.get("units_unmaterialized", 0),
        "cursor_healed": room_tree_rb.get("cursor_healed", 0),
        "festival_gossip_deleted": festival_gossip_deleted,
        "festival_dms_deleted": festival_dms_deleted,
        "birthday_gifts_deleted": birthday_gifts_deleted,
        "academic_events_deleted": simple_counts.get("academic_events_deleted", 0),
        "bestiary_deleted": bestiary_rb.get("bestiary_deleted", 0),
        "bestiary_restored": bestiary_rb.get("bestiary_restored", 0),
        "shops_restored": shop_rb.get("shops_restored", 0),
        "shops_deleted": shop_rb.get("shops_deleted", 0),
        "shop_snapshots_deleted": shop_rb.get("shop_snapshots_deleted", 0),
    }


def get_session_characters(session_id: int | dict, *, include_overrides: bool = True) -> list[dict]:
    """Batch-loads all active party member characters for a session in a single JOIN query (no N+1)."""
    if isinstance(session_id, dict):
        session_id = session_id.get("id")
    if not session_id:
        return []
    cache_key = ("session_characters", int(session_id))
    if not include_overrides:
        raw_cache_key = ("session_characters_raw", int(session_id))
        hit_raw, cached_raw = uow_cache_get(raw_cache_key)
        if hit_raw:
            return uow_fast_copy(cached_raw)
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
    else:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
    from ..characters import _apply_debug_stat_override
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT c.*
               FROM session_members sm
               JOIN characters c ON c.id = (
                   SELECT c2.id
                   FROM characters c2
                   LEFT JOIN sessions s ON s.id = ?
                   WHERE c2.user_id = sm.user_id
                   ORDER BY
                       CASE
                           WHEN s.character_id = c2.id THEN 0
                           WHEN c2.active_session_id = ? THEN 1
                           WHEN c2.is_active = 1 THEN 2
                           ELSE 3
                       END ASC,
                       c2.id DESC
                   LIMIT 1
               )
               WHERE sm.session_id = ?
               ORDER BY sm.joined_at ASC, c.id ASC""",
            (session_id, session_id, session_id),
        ).fetchall()
        if not rows:
            rows = conn.execute(
                """SELECT c.*
                   FROM characters c
                   JOIN sessions s ON (s.character_id = c.id OR c.active_session_id = s.id OR (s.host_user_id = c.user_id AND c.is_active = 1))
                   WHERE s.id = ?
                   ORDER BY
                       CASE
                           WHEN s.character_id = c.id THEN 0
                           WHEN c.active_session_id = s.id THEN 1
                           ELSE 2
                       END ASC,
                       c.is_active DESC,
                       c.id DESC
                   LIMIT 1""",
                (session_id,),
            ).fetchall()
        if not include_overrides:
            seen_raw_ids: set[int] = set()
            raw_out: list[dict] = []
            for r in rows:
                d_raw = dict(r)
                if d_raw.get("id") not in seen_raw_ids:
                    seen_raw_ids.add(int(d_raw["id"]))
                    raw_out.append(d_raw)
            uow_cache_set(("session_characters_raw", int(session_id)), raw_out, conn=conn, copy_value=True)
            return raw_out
        r_uids = list(dict.fromkeys(int(r["user_id"]) for r in rows if r and r["user_id"] is not None))
        settings_by_uid: dict[int, dict] = {}
        uncached_uids: list[int] = []
        for r_uid in r_uids:
            hit_st, cached_st = uow_cache_get(("user_settings", r_uid), conn=conn)
            if hit_st and isinstance(cached_st, dict):
                settings_by_uid[r_uid] = uow_fast_copy(cached_st)
            else:
                uncached_uids.append(r_uid)
        if len(uncached_uids) == 1:
            settings_by_uid[uncached_uids[0]] = db.get_settings(uncached_uids[0])
        elif uncached_uids:
            s_rows = conn.execute(
                "SELECT * FROM user_settings WHERE user_id IN (SELECT value FROM json_each(?))",
                (json.dumps(uncached_uids),),
            ).fetchall()
            for sr in s_rows:
                if sr and sr["user_id"] is not None:
                    settings_by_uid[int(sr["user_id"])] = dict(sr)
        from ..characters.contracts import get_session_active_grudges, get_session_pacts_batch
        pacts_by_uid = get_session_pacts_batch(int(session_id), holder_type="player", conn=conn)
        grudges_by_uid: dict[str, list[dict]] = {}
        for gr in get_session_active_grudges(int(session_id), conn=conn):
            grudges_by_uid.setdefault(str(gr.get("holder_id") or ""), []).append(gr)
    seen_ids: set[int] = set()
    out: list[dict] = []
    for r in rows:
        u_int = int(r["user_id"]) if r["user_id"] is not None else None
        d = _apply_debug_stat_override(
            dict(r),
            settings=settings_by_uid.get(u_int, {}) if u_int is not None else None,
            session_id=int(session_id),
            active_pacts=pacts_by_uid.get(str(u_int), []) if u_int is not None else [],
            active_grudges=grudges_by_uid.get(str(u_int), []) if u_int is not None else [],
        )
        if d and d.get("id") not in seen_ids:
            seen_ids.add(int(d["id"]))
            out.append(d)
            if u_int is not None:
                snap_d = uow_fast_copy(d)
                uow_cache_set(("canonical_user_id", u_int), u_int)
                uow_cache_set(("character", u_int, int(session_id), None), snap_d)
                if d.get("active_session_id") == int(session_id):
                    uow_cache_set(("character_by_id", int(d["id"])), snap_d)
                if d.get("is_active"):
                    uow_cache_set(("character", u_int, None, None), snap_d)
    uow_cache_set(cache_key, out, copy_value=True)
    return out


def list_open_lobbies_with_members(limit: int = 20) -> list[dict[str, Any]]:
    """Return open public multiplayer lobbies with batched member counts and host names."""
    lim = max(1, int(limit or 20))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, mode, capacity, host_user_id, scenario, scene_title,
                      current_location, status, created_at, invite_code, is_public
               FROM sessions
               WHERE status IN ('waiting', 'active')
                 AND (mode IN ('turn', 'sync', 'multi') OR capacity > 1)
                 AND COALESCE(is_public, 0) = 1
               ORDER BY updated_at DESC LIMIT ?""",
            (lim,),
        ).fetchall()
        if not rows:
            return []
        sids = [int(r["id"]) for r in rows]
        host_uids = list(dict.fromkeys(int(r["host_user_id"]) for r in rows if r["host_user_id"] is not None))
        member_counts: dict[int, int] = {}
        for mr in conn.execute(
            "SELECT session_id, COUNT(*) AS cnt FROM session_members WHERE session_id IN (SELECT value FROM json_each(?)) GROUP BY session_id",
            (json.dumps(sids),),
        ).fetchall():
            member_counts[int(mr["session_id"])] = int(mr["cnt"] or 0)
        host_names: dict[int, str] = {}
        if host_uids:
            for hr in conn.execute(
                """SELECT user_id, name FROM characters
                   WHERE user_id IN (SELECT value FROM json_each(?))
                   ORDER BY is_active DESC, id DESC""",
                (json.dumps(host_uids),),
            ).fetchall():
                u = int(hr["user_id"])
                if u not in host_names and hr["name"]:
                    host_names[u] = str(hr["name"])
        lobbies: list[dict[str, Any]] = []
        for r in rows:
            sid = int(r["id"])
            h_uid = int(r["host_user_id"]) if r["host_user_id"] is not None else 0
            lobbies.append({
                "id": sid,
                "mode": r["mode"],
                "capacity": r["capacity"],
                "member_count": member_counts.get(sid, 0),
                "host_user_id": r["host_user_id"],
                "host_name": host_names.get(h_uid) or f"User {r['host_user_id']}",
                "scenario": r["scenario"],
                "scene_title": r["scene_title"] or "",
                "current_location": r["current_location"] or "",
                "status": r["status"],
                "invite_code": str(r["invite_code"] or ""),
                "is_public": bool(r["is_public"]),
            })
        return lobbies


def get_session_by_invite_code(invite_code: str) -> Optional[dict[str, Any]]:
    """Look up an active/waiting multiplayer session by normalized invite code."""
    code = re.sub(r"[\s-]+", "", str(invite_code or "").strip()).upper()
    if not code:
        return None
    with get_conn() as conn:
        row = conn.execute(
            """SELECT * FROM sessions
               WHERE invite_code = ? AND status IN ('waiting', 'active')
               ORDER BY updated_at DESC LIMIT 1""",
            (code,),
        ).fetchone()
        if row is None:
            return None
        return _hydrate_session_row(row, conn)


def regenerate_session_invite_code(session_id: int) -> Optional[str]:
    """Rotate the invite code for an open session inside one UnitOfWork."""
    sid = int(session_id)
    with UnitOfWork() as conn:
        row = conn.execute(
            "SELECT status, invite_code FROM sessions WHERE id = ? LIMIT 1",
            (sid,),
        ).fetchone()
        if row is None or str(row["status"] or "") not in ("waiting", "active"):
            return None
        new_code = _pick_unique_invite_code(conn, exclude_code=str(row["invite_code"] or ""))
        conn.execute(
            "UPDATE sessions SET invite_code = ?, updated_at = ? WHERE id = ?",
            (new_code, time.time(), sid),
        )
        return new_code


def leave_or_kick_multiplayer_session(
    session_id: int,
    target_user_id: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Remove a player from a session, rotating turn_order/host or finishing if empty."""
    sid = int(session_id)
    target = int(target_user_id)
    now = time.time()
    with UnitOfWork() as conn:
        s_row = conn.execute("SELECT * FROM sessions WHERE id = ? LIMIT 1", (sid,)).fetchone()
        if s_row is None:
            return None, "not_found"
        member_rows = conn.execute(
            """SELECT user_id FROM session_members
               WHERE session_id = ?
               ORDER BY COALESCE(joined_at, 0) ASC, user_id ASC""",
            (sid,),
        ).fetchall()
        cur_members = [int(r["user_id"]) for r in member_rows if r["user_id"] is not None]
        try:
            old_to = [int(u) for u in json.loads(s_row["turn_order"] or "[]") if u is not None]
        except (ValueError, TypeError):
            old_to = []
        prev_host = int(s_row["host_user_id"]) if s_row["host_user_id"] is not None else None
        participants = set(cur_members) | set(old_to)
        if prev_host is not None:
            participants.add(prev_host)
        if target not in participants:
            return None, "not_member"

        conn.execute(
            "DELETE FROM session_members WHERE session_id = ? AND user_id = ?",
            (sid, target),
        )
        conn.execute(
            "UPDATE characters SET active_session_id = NULL WHERE user_id = ? AND active_session_id = ?",
            (target, sid),
        )

        remaining: list[int] = [m for m in cur_members if m != target]
        for u in old_to:
            if u != target and u not in remaining:
                remaining.append(u)

        if not remaining:
            conn.execute(
                """UPDATE sessions
                   SET status = 'finished', turn_order = '[]', current_turn_index = 0,
                       pending_picks_json = '{}', updated_at = ?
                   WHERE id = ?""",
                (now, sid),
            )
            return {
                "session": None,
                "session_id": sid,
                "removed_user_id": target,
                "previous_host_user_id": prev_host,
                "new_host_user_id": None,
                "host_transferred": False,
                "remaining_members": [],
                "session_finished": True,
            }, None

        old_idx = int(s_row["current_turn_index"] or 0)
        removed_before = sum(1 for idx, u in enumerate(old_to) if u == target and idx < old_idx)
        new_to = [u for u in old_to if u != target]
        if not new_to:
            new_to = [remaining[0]]
            new_idx = 0
        else:
            new_idx = max(0, old_idx - removed_before) % len(new_to)

        try:
            picks = json.loads(s_row["pending_picks_json"] or "{}")
            if not isinstance(picks, dict):
                picks = {}
        except (ValueError, TypeError):
            picks = {}
        picks.pop(str(target), None)

        host_transferred = False
        new_host = prev_host
        new_char_id = s_row["character_id"]
        if prev_host is None or prev_host == target:
            new_host = remaining[0]
            host_transferred = prev_host is not None and new_host != prev_host
            nh_char = conn.execute(
                """SELECT id FROM characters
                   WHERE user_id = ?
                   ORDER BY CASE WHEN active_session_id = ? THEN 0 WHEN is_active = 1 THEN 1 ELSE 2 END, id DESC
                   LIMIT 1""",
                (new_host, sid),
            ).fetchone()
            new_char_id = int(nh_char["id"]) if nh_char is not None else None

        conn.execute(
            """UPDATE sessions
               SET host_user_id = ?, character_id = ?, turn_order = ?,
                   current_turn_index = ?, pending_picks_json = ?, updated_at = ?
               WHERE id = ?""",
            (
                new_host,
                new_char_id,
                json.dumps(new_to),
                new_idx,
                json.dumps(picks),
                now,
                sid,
            ),
        )
        return {
            "session": get_session(sid),
            "session_id": sid,
            "removed_user_id": target,
            "previous_host_user_id": prev_host,
            "new_host_user_id": new_host,
            "host_transferred": host_transferred,
            "remaining_members": remaining,
            "session_finished": False,
        }, None


def join_multiplayer_session(
    session_id: int,
    user_id: int,
    char_id: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Atomically join an active/waiting multiplayer session inside one UnitOfWork."""
    with UnitOfWork() as conn:
        s_cur = get_session(session_id)
        if not s_cur or s_cur.get("status") not in ("waiting", "active"):
            return None, "not_found"
        cur_members = list(get_session_members(session_id) or [])
        turn_order = [int(u) for u in (s_cur.get("turn_order") or []) if u is not None]
        participants = {int(u) for u in cur_members} | set(turn_order)
        if s_cur.get("host_user_id") is not None:
            participants.add(int(s_cur["host_user_id"]))
        cap = max(1, int(s_cur.get("capacity") or 1))
        if int(user_id) not in participants and len(participants) >= cap:
            return None, "full"
        add_session_member(session_id, int(user_id))
        if int(user_id) not in turn_order:
            turn_order.append(int(user_id))
        new_status = (
            "active"
            if s_cur.get("status") == "active" or len(turn_order) >= cap
            else "waiting"
        )
        conn.execute(
            "UPDATE sessions SET turn_order=?, status=?, updated_at=? WHERE id=?",
            (json.dumps(turn_order), new_status, time.time(), int(session_id)),
        )
        db.set_character_active_session(int(char_id), int(session_id))
        return get_session(session_id), None


def finalize_overwritten_slot_session(
    old_session_id: int,
    new_session_id: int,
    host_user_id: int,
) -> None:
    """Finalize a superseded save-slot session without resetting the newly embarked host."""
    if not old_session_id or int(old_session_id) == int(new_session_id or 0):
        return
    with UnitOfWork() as conn:
        sess_row = conn.execute(
            "SELECT scenario FROM sessions WHERE id=?",
            (int(old_session_id),),
        ).fetchone()
        sess_scenario = sess_row["scenario"] if sess_row else None
        stale_guest_uids = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT user_id FROM characters WHERE active_session_id=? AND user_id!=?",
                (int(old_session_id), int(host_user_id)),
            ).fetchall()
        ]
        conn.execute(
            "UPDATE sessions SET status='finished', updated_at=? WHERE id=?",
            (time.time(), int(old_session_id)),
        )
        conn.execute(
            "UPDATE characters SET active_session_id=NULL WHERE active_session_id=?",
            (int(old_session_id),),
        )
        for uid in stale_guest_uids:
            reset_character_for_new_adventure(uid, new_scenario=sess_scenario)


def snapshot_embark_rollback_state(char_id: int) -> dict[str, Any] | None:
    """Capture raw character and inventory rows before Turn-0 embark mutates them."""
    if not char_id:
        return None
    with ReadUnitOfWork() as conn:
        char_row = conn.execute(
            "SELECT * FROM characters WHERE id=?",
            (int(char_id),),
        ).fetchone()
        if not char_row:
            return None
        user_id = char_row["user_id"]
        inv_rows = conn.execute(
            "SELECT * FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?) ORDER BY id ASC",
            (int(char_id), user_id),
        ).fetchall()
        return {
            "character_id": int(char_id),
            "character": dict(char_row),
            "inventory": [dict(r) for r in inv_rows],
        }


def restore_embark_rollback_state(snapshot: dict[str, Any] | None) -> None:
    """Restore raw character and inventory rows after a failed Turn-0 embark."""
    if not isinstance(snapshot, dict) or not snapshot.get("character"):
        return
    char_dict = dict(snapshot["character"])
    cid = int(snapshot.get("character_id") or char_dict.get("id") or 0)
    if not cid:
        return
    with UnitOfWork() as conn:
        valid_char_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(characters)").fetchall()
        } - {"id"}
        cols = [k for k in char_dict.keys() if k in valid_char_cols]
        if cols:
            assignments = ", ".join(f"{col}=?" for col in cols)
            conn.execute(
                f"UPDATE characters SET {assignments} WHERE id=?",
                (*[char_dict[col] for col in cols], cid),
            )
        user_id = char_dict.get("user_id")
        if user_id is not None:
            conn.execute(
                "DELETE FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?)",
                (cid, user_id),
            )
        else:
            conn.execute("DELETE FROM inventory WHERE character_id=?", (cid,))
        valid_inv_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(inventory)").fetchall()
        } - {"id"}
        for item in snapshot.get("inventory") or []:
            if not isinstance(item, dict):
                continue
            item_cols = [k for k in item.keys() if k in valid_inv_cols]
            if not item_cols:
                continue
            placeholders = ", ".join("?" for _ in item_cols)
            col_list = ", ".join(item_cols)
            vals = [
                None
                if (k == "character_id" and item.get("character_id") is None)
                else (cid if k == "character_id" else item[k])
                for k in item_cols
            ]
            conn.execute(
                f"INSERT INTO inventory ({col_list}) VALUES ({placeholders})",
                vals,
            )


def snapshot_opening_retry_state(session_id: int) -> dict[str, Any] | None:
    """Capture session row, registry child rows, and starting prop before Turn-0 retry resets them."""
    if not session_id:
        return None
    sid = int(session_id)
    with ReadUnitOfWork() as conn:
        sess_row = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if not sess_row:
            return None
        sess_dict = dict(sess_row)
        child_tables: dict[str, list[dict[str, Any]]] = {}
        for spec in get_purge_specs(preserve_members=True):
            try:
                rows = conn.execute(
                    f"SELECT * FROM {spec.name} WHERE session_id=?",
                    (sid,),
                ).fetchall()
                if rows:
                    child_tables[spec.name] = [dict(r) for r in rows]
            except sqlite3.OperationalError:
                pass
        removed_prop: dict[str, Any] | None = None
        removed_props: list[dict[str, Any]] = []
        try:
            extra_dict = json.loads(sess_dict.get("extra_json") or "{}") or {}
        except Exception:
            extra_dict = {}
        prop_grants = extra_dict.get("opening_starting_prop_grants")
        prop_name = str(extra_dict.get("opening_starting_prop_name") or "").strip()
        if isinstance(prop_grants, list) and prop_grants:
            seen_inv_ids: set[int] = set()
            seen_targets: set[tuple[int, str]] = set()
            for entry in prop_grants:
                if not isinstance(entry, dict):
                    continue
                g_name = str(entry.get("name") or "").strip()
                if not g_name:
                    continue
                g_cid = entry.get("character_id")
                g_uid = entry.get("user_id")
                try:
                    resolved_cid = int(g_cid) if g_cid is not None and not isinstance(g_cid, bool) else 0
                except (TypeError, ValueError):
                    resolved_cid = 0
                if resolved_cid <= 0 and g_uid is not None and not isinstance(g_uid, bool):
                    try:
                        uid_int = int(g_uid)
                    except (TypeError, ValueError):
                        uid_int = 0
                    if uid_int > 0:
                        c_row = conn.execute(
                            "SELECT id FROM characters WHERE user_id=? AND is_active=1 ORDER BY id DESC LIMIT 1",
                            (uid_int,),
                        ).fetchone()
                        if c_row:
                            resolved_cid = int(c_row["id"])
                if resolved_cid > 0:
                    t_key = (resolved_cid, g_name.lower())
                    if t_key in seen_targets:
                        continue
                    seen_targets.add(t_key)
                    inv_rows = conn.execute(
                        "SELECT * FROM inventory WHERE character_id=? AND LOWER(name)=LOWER(?) ORDER BY id ASC",
                        (resolved_cid, g_name),
                    ).fetchall()
                    for ir in inv_rows:
                        ir_d = dict(ir)
                        ir_id = int(ir_d.get("id") or 0)
                        if ir_id not in seen_inv_ids:
                            seen_inv_ids.add(ir_id)
                            removed_props.append(ir_d)
            if removed_props:
                removed_prop = removed_props[0]
        else:
            char_id = sess_dict.get("character_id")
            if prop_name and not char_id:
                eff_uid = sess_dict.get("host_user_id")
                if eff_uid:
                    char_row = conn.execute(
                        "SELECT id FROM characters WHERE user_id=? AND is_active=1 ORDER BY id DESC LIMIT 1",
                        (eff_uid,),
                    ).fetchone()
                    char_id = char_row["id"] if char_row else None
            if prop_name and char_id:
                inv_row = conn.execute(
                    "SELECT * FROM inventory WHERE character_id=? AND LOWER(name)=LOWER(?) ORDER BY id DESC LIMIT 1",
                    (int(char_id), prop_name),
                ).fetchone()
                if inv_row:
                    removed_prop = dict(inv_row)
                    removed_props.append(removed_prop)
        return {
            "session_id": sid,
            "session": sess_dict,
            "child_tables": child_tables,
            "removed_prop": removed_prop,
            "removed_props": removed_props,
        }


def restore_opening_retry_state(snapshot: dict[str, Any] | None) -> None:
    """Restore pre-retry Turn-0 session and child rows when opening regeneration fails."""
    if not isinstance(snapshot, dict) or not snapshot.get("session"):
        return
    sid = int(snapshot.get("session_id") or 0)
    sess_dict = dict(snapshot["session"])
    if not sid:
        return
    from ..core import _delete_session_child_records_only

    with UnitOfWork() as conn:
        _delete_session_child_records_only(conn, sid, preserve_members=True)
        child_tables = snapshot.get("child_tables") or {}
        ordered_names = [
            s.name
            for s in reversed(get_purge_specs(preserve_members=True))
            if s.name in child_tables
        ]
        ordered_names.extend(k for k in child_tables if k not in ordered_names)
        for table_name in ordered_names:
            rows = child_tables[table_name]
            if not rows:
                continue
            try:
                valid_cols = {
                    r[1] for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                }
            except sqlite3.OperationalError:
                continue
            batches: dict[tuple[str, ...], list[list[Any]]] = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                cols = tuple(k for k in row.keys() if k in valid_cols)
                if not cols:
                    continue
                batches.setdefault(cols, []).append([row[c] for c in cols])
            for cols, values_list in batches.items():
                placeholders = ", ".join("?" for _ in cols)
                col_list = ", ".join(cols)
                conn.executemany(
                    f"INSERT OR IGNORE INTO {table_name} ({col_list}) VALUES ({placeholders})",
                    values_list,
                )
        props_to_restore = snapshot.get("removed_props")
        if not isinstance(props_to_restore, list):
            single_prop = snapshot.get("removed_prop")
            props_to_restore = [single_prop] if isinstance(single_prop, dict) else []
        if props_to_restore:
            valid_inv_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(inventory)").fetchall()
            } - {"id"}
            for removed_prop in props_to_restore:
                if not (isinstance(removed_prop, dict) and removed_prop.get("character_id") and removed_prop.get("name")):
                    continue
                # `inventory` stores one row per item instance (no quantity column), so check the
                # captured row `id` first to restore a deleted stacked copy without false-skipping
                # when another identically named item still exists.
                prop_row_id = removed_prop.get("id")
                if prop_row_id is not None:
                    exists_inv = conn.execute(
                        "SELECT 1 FROM inventory WHERE id=? LIMIT 1",
                        (int(prop_row_id),),
                    ).fetchone()
                else:
                    exists_inv = conn.execute(
                        "SELECT 1 FROM inventory WHERE character_id=? AND LOWER(name)=LOWER(?) LIMIT 1",
                        (int(removed_prop["character_id"]), str(removed_prop["name"])),
                    ).fetchone()
                if not exists_inv:
                    icols = [k for k in removed_prop.keys() if k in valid_inv_cols]
                    if icols:
                        placeholders = ", ".join("?" for _ in icols)
                        col_list = ", ".join(icols)
                        conn.execute(
                            f"INSERT INTO inventory ({col_list}) VALUES ({placeholders})",
                            [removed_prop[c] for c in icols],
                        )
        valid_sess_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
        } - {"id"}
        scols = [k for k in sess_dict.keys() if k in valid_sess_cols]
        if scols:
            assignments = ", ".join(f"{c}=?" for c in scols)
            conn.execute(
                f"UPDATE sessions SET {assignments} WHERE id=?",
                (*[sess_dict[c] for c in scols], sid),
            )



