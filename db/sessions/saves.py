from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Optional
import db
import hashlib
import json
import logging
import math
import time
import re
import sqlite3
from mechanics.system.text_bounds import DISPLAY_DESC_MAX_LEN, truncate_display_text
from ..core import *
from ..core import _json_dataclass_default
from ..core.registry import SessionTableSpec, get_load_specs, get_save_specs
from .settings import (
    normalize_dialogue_mode,
    normalize_narration_style,
    normalize_narrative_pacing,
    normalize_protagonist_voice,
)

_log = logging.getLogger(__name__)
MAX_SAVE_SLOTS_PER_CHAR = 50
MAX_AUTOSAVE_SLOTS_PER_CHAR = 10
AUTOSAVE_SLOT_PREFIX = "autosave:"
MAX_SAVE_SLOT_NAME_LEN = 64

_MAX_IMPORT_GOLD = 1_000_000_000
_MAX_IMPORT_XP = 1_000_000_000
_MAX_IMPORT_DAYS = 1_000_000
_MAX_IMPORT_PENDING_STAT_POINTS = 1_000
_MAX_IMPORT_VITAL = 1_000_000
_MAX_IMPORT_FACTION_RANK = 100

_SAVE_SLOT_NAME_RE = re.compile(r"^[\w\s\-]+$", re.UNICODE)
_PORTABLE_IMAGE_URL_RE = re.compile(r"^/images/[A-Za-z0-9._-]+$")


_PROC_ID_RE = re.compile(r"^proc_[A-Za-z0-9_]{1,96}$")
_VALID_PROC_DISCIPLINES = frozenset({"attack", "support", "curse", "summon"})
_VALID_PROC_TARGET_TYPES = frozenset({"single", "aoe", "chain", "support", "summon"})
_VALID_PROC_INIT_PRIORITIES = frozenset({-25, 0, 20})


def _extract_proc_ids_from_spell_state(
    char_state: Mapping[str, Any],
    inv_rows: list[dict[str, Any]] | tuple[dict[str, Any], ...],
) -> tuple[set[str], dict[str, dict[str, Any]]]:
    """Collect all ``proc_*`` spell IDs and inline definitions referenced by character state & inventory."""
    proc_ids: set[str] = set()
    inline_defs: dict[str, dict[str, Any]] = {}

    raw_learned = char_state.get("learned_spells", "[]")
    if isinstance(raw_learned, str):
        try:
            learned_list = json.loads(raw_learned) if raw_learned.strip() else []
        except (json.JSONDecodeError, TypeError, ValueError):
            learned_list = []
    elif isinstance(raw_learned, (list, tuple, set)):
        learned_list = list(raw_learned)
    else:
        learned_list = []
    for sid in learned_list:
        s_str = str(sid or "").strip()
        if s_str.startswith("proc_"):
            proc_ids.add(s_str)

    raw_prog = char_state.get("skill_progress", "{}")
    if isinstance(raw_prog, str):
        try:
            prog_obj = json.loads(raw_prog) if raw_prog.strip() else {}
        except (json.JSONDecodeError, TypeError, ValueError):
            prog_obj = {}
    elif isinstance(raw_prog, Mapping):
        prog_obj = dict(raw_prog)
    else:
        prog_obj = {}

    for map_key in ("inscribed_spell_runes", "spell_reforge_counts"):
        sub_map = prog_obj.get(map_key)
        if isinstance(sub_map, Mapping):
            for k in sub_map.keys():
                k_str = str(k or "").strip()
                if k_str.startswith("proc_"):
                    proc_ids.add(k_str)

    for list_key in ("pinned_spells", "equipped_granted_spells", "empowered_granted_spells", "innate_spells"):
        sub_list = prog_obj.get(list_key)
        if isinstance(sub_list, (list, tuple, set)):
            for k in sub_list:
                k_str = str(k or "").strip()
                if k_str.startswith("proc_"):
                    proc_ids.add(k_str)

    for row in inv_rows or ():
        if not isinstance(row, Mapping):
            continue
        eff = str(row.get("effect") or "").strip()
        if eff.startswith("[SPELLBOOK_JSON]"):
            try:
                sb_meta = json.loads(eff[len("[SPELLBOOK_JSON]"):].strip())
            except (json.JSONDecodeError, TypeError, ValueError):
                sb_meta = None
            if isinstance(sb_meta, dict):
                sb_id = str(sb_meta.get("spell_id") or "").strip()
                if sb_id.startswith("proc_"):
                    proc_ids.add(sb_id)
                sb_data = sb_meta.get("spell_data")
                if isinstance(sb_data, dict):
                    sd_id = str(sb_data.get("id") or sb_id).strip()
                    if sd_id.startswith("proc_"):
                        proc_ids.add(sd_id)
                        inline_defs[sd_id] = dict(sb_data, id=sd_id)
        elif eff.startswith("[GEAR_JSON]"):
            try:
                g_meta = json.loads(eff[len("[GEAR_JSON]"):].strip())
            except (json.JSONDecodeError, TypeError, ValueError):
                g_meta = None
            if isinstance(g_meta, dict):
                gid = str(g_meta.get("granted_spell_id") or "").strip()
                if gid.startswith("proc_"):
                    proc_ids.add(gid)
                gsp = g_meta.get("granted_spell")
                if isinstance(gsp, dict):
                    gsp_id = str(gsp.get("id") or gid).strip()
                    if gsp_id.startswith("proc_"):
                        proc_ids.add(gsp_id)
                        inline_defs[gsp_id] = dict(gsp, id=gsp_id)

    return proc_ids, inline_defs


def _sanitize_imported_procedural_spell(raw_id: Any, raw_def: Any) -> dict[str, Any] | None:
    """Validate and clamp an untrusted procedural spell definition for safe import/load."""
    if not isinstance(raw_def, Mapping):
        return None
    from mechanics.magic.spells.arts import canonicalize_art
    from mechanics.magic.spells.catalog import METAMAGIC_RUNES, RUNE_BUDGET_BY_TIER, canonicalize_spell_id
    from mechanics.system.elements import resolve_canonical_element

    cand_id = canonicalize_spell_id(str(raw_def.get("id") or raw_id or "").strip())
    if not cand_id or not _PROC_ID_RE.match(cand_id):
        return None

    tier = _clamp_loaded_int(raw_def.get("tier"), min_val=1, max_val=3, fallback=3)
    art = canonicalize_art(raw_def.get("art") or raw_def.get("school"))

    raw_disc = str(raw_def.get("discipline") or "attack").strip().lower()
    if raw_disc == "damage":
        raw_disc = "attack"
    elif raw_disc == "buff":
        raw_disc = "support"
    discipline = raw_disc if raw_disc in _VALID_PROC_DISCIPLINES else "attack"

    raw_tt = str(raw_def.get("target_type") or "").strip().lower()
    if raw_tt not in _VALID_PROC_TARGET_TYPES:
        target_type = "support" if discipline == "support" else ("summon" if discipline == "summon" else "single")
    else:
        target_type = raw_tt

    default_mp = {3: 6, 2: 14, 1: 26}[tier]
    mp_cost = _clamp_loaded_int(raw_def.get("mp_cost"), min_val=0, max_val=200, fallback=default_mp)

    raw_pow = raw_def.get("power_mult", 1.0)
    if isinstance(raw_pow, bool):
        power_mult = 1.0
    else:
        try:
            power_mult = float(raw_pow if raw_pow is not None else 1.0)
            if not math.isfinite(power_mult):
                power_mult = 1.0
        except (TypeError, ValueError):
            power_mult = 1.0
    power_mult = round(max(0.25, min(5.0, power_mult)), 3)

    rune_cap = int(RUNE_BUDGET_BY_TIER.get(tier, 1) or 1)
    raw_runes = raw_def.get("runes") if isinstance(raw_def.get("runes"), (list, tuple, set)) else raw_def.get("affixes")
    clean_runes: list[str] = []
    seen_runes: set[str] = set()
    if isinstance(raw_runes, (list, tuple, set)):
        for r in raw_runes:
            r_low = str(r or "").strip().lower()
            if r_low in METAMAGIC_RUNES and r_low not in seen_runes:
                seen_runes.add(r_low)
                clean_runes.append(r_low)
                if len(clean_runes) >= rune_cap:
                    break

    raw_dmg = str(raw_def.get("damage_type") or raw_def.get("canonical_element") or raw_def.get("source_element") or "arcane").strip().lower()
    canon_elem = resolve_canonical_element(raw_def.get("canonical_element") or raw_def.get("source_element") or raw_dmg)
    src_elem = str(raw_def.get("source_element") or canon_elem).strip().lower() or canon_elem

    raw_init = raw_def.get("init_priority")
    try:
        init_val = int(raw_init) if raw_init is not None and not isinstance(raw_init, bool) else None
    except (TypeError, ValueError):
        init_val = None
    if init_val not in _VALID_PROC_INIT_PRIORITIES:
        init_val = -25 if ((target_type == "aoe" and discipline != "support") or (tier == 1 and discipline in ("attack", "summon"))) else 0

    name_clean = str(raw_def.get("name") or "Imported Arcane Spell").strip()[:80] or "Imported Arcane Spell"
    desc_clean = str(raw_def.get("description") or "").strip()[:400]

    sanitized: dict[str, Any] = {
        "id": cand_id,
        "name": name_clean,
        "emoji": str(raw_def.get("emoji") or "🔮")[:8],
        "art": art,
        "school": str(raw_def.get("school") or art).strip()[:40],
        "discipline": discipline,
        "damage_type": raw_dmg[:40] or "arcane",
        "source_element": src_elem[:40],
        "canonical_element": canon_elem[:40],
        "target_type": target_type,
        "tier": tier,
        "tier_name": {3: "Basic", 2: "Advanced", 1: "Master"}[tier],
        "mp_cost": mp_cost,
        "power_mult": power_mult,
        "init_priority": init_val,
        "runes": list(clean_runes),
        "affixes": list(clean_runes),
        "quickened_baked": bool(raw_def.get("quickened_baked", False)),
        "empowered_baked": bool(raw_def.get("empowered_baked", False)),
        "is_silent": bool(raw_def.get("is_silent", False)),
        "aoe_party": bool(raw_def.get("aoe_party", False)),
        "auto_hit": bool(raw_def.get("auto_hit", discipline in ("support", "summon"))),
        "description": desc_clean,
    }
    if raw_def.get("shape"):
        sanitized["shape"] = str(raw_def["shape"]).strip()[:40]
    if raw_def.get("is_equipment_granted"):
        sanitized["is_equipment_granted"] = True
    if raw_def.get("heal_amount") is not None:
        sanitized["heal_amount"] = _clamp_loaded_int(raw_def.get("heal_amount"), min_val=0, max_val=500, fallback=0)
    if raw_def.get("temp_hp") is not None:
        sanitized["temp_hp"] = _clamp_loaded_int(raw_def.get("temp_hp"), min_val=0, max_val=500, fallback=0)
    if raw_def.get("dot_damage") is not None:
        sanitized["dot_damage"] = _clamp_loaded_int(raw_def.get("dot_damage"), min_val=0, max_val=200, fallback=0)
    if raw_def.get("duration") is not None:
        sanitized["duration"] = _clamp_loaded_int(raw_def.get("duration"), min_val=1, max_val=10, fallback=2)
    if raw_def.get("summon_duration") is not None:
        sanitized["summon_duration"] = _clamp_loaded_int(raw_def.get("summon_duration"), min_val=1, max_val=10, fallback=3)
    if raw_def.get("summon_count") is not None:
        sanitized["summon_count"] = _clamp_loaded_int(raw_def.get("summon_count"), min_val=1, max_val=5, fallback=1)
    if raw_def.get("summon_template"):
        sanitized["summon_template"] = str(raw_def["summon_template"]).strip()[:60]
    if raw_def.get("summon_archetype"):
        sanitized["summon_archetype"] = str(raw_def["summon_archetype"]).strip()[:40]
    if raw_def.get("status_ailment"):
        sanitized["status_ailment"] = str(raw_def["status_ailment"]).strip()[:60]
    if raw_def.get("stat_target"):
        sanitized["stat_target"] = str(raw_def["stat_target"]).strip()[:20]
    for pct_k in ("buff_pct", "debuff_pct"):
        if raw_def.get(pct_k) is not None and not isinstance(raw_def.get(pct_k), bool):
            try:
                pv = float(raw_def[pct_k])
                if math.isfinite(pv):
                    sanitized[pct_k] = round(max(0.0, min(0.75, pv)), 3)
            except (TypeError, ValueError):
                pass
    if isinstance(raw_def.get("tags"), list):
        sanitized["tags"] = [str(t)[:60] for t in raw_def["tags"][:10] if t is not None]
    return sanitized


def _procedural_spells_semantically_equal(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """Compare two sanitized procedural spell definitions ignoring timestamps."""
    keys = (
        "name", "art", "discipline", "damage_type", "target_type", "tier",
        "mp_cost", "power_mult", "runes", "heal_amount", "temp_hp",
        "dot_damage", "summon_template", "buff_pct", "debuff_pct",
    )
    return all(a.get(k) == b.get(k) for k in keys)


def _sanitize_and_remap_char_spell_state(
    char_state: dict[str, Any],
    *,
    reid_map: Mapping[str, str] | None = None,
    proc_map: Mapping[str, Mapping[str, Any]] | None = None,
) -> None:
    """Canonicalize legacy spell IDs, clamp runes, and apply local proc_* re-IDs on ``char_state``."""
    from mechanics.magic.spells.catalog import METAMAGIC_RUNES, RUNE_BUDGET_BY_TIER, canonicalize_spell_id
    from mechanics.magic.spells.registry import get_spell

    rmap = reid_map or {}
    pmap = proc_map or {}

    def _remap_sid(raw_sid: Any) -> str:
        s = str(raw_sid or "").strip()
        if not s:
            return ""
        canon = canonicalize_spell_id(s)
        return rmap.get(canon) or rmap.get(s) or canon

    def _resolve_tier_for_sid(sid: str) -> int:
        sp = pmap.get(sid) or get_spell(sid)
        if isinstance(sp, Mapping):
            return _clamp_loaded_int(sp.get("tier"), min_val=1, max_val=3, fallback=3)
        return 3

    raw_learned = char_state.get("learned_spells", "[]")
    was_learned_str = isinstance(raw_learned, str)
    if was_learned_str:
        try:
            learned_list = json.loads(raw_learned) if raw_learned.strip() else []
        except (json.JSONDecodeError, TypeError, ValueError):
            learned_list = []
    elif isinstance(raw_learned, (list, tuple, set)):
        learned_list = list(raw_learned)
    else:
        learned_list = []

    clean_learned: list[str] = []
    seen_learned: set[str] = set()
    for raw_sid in learned_list:
        mapped = _remap_sid(raw_sid)
        if mapped and mapped not in seen_learned:
            seen_learned.add(mapped)
            clean_learned.append(mapped)
    char_state["learned_spells"] = json.dumps(clean_learned) if was_learned_str else clean_learned

    raw_prog = char_state.get("skill_progress", "{}")
    was_prog_str = isinstance(raw_prog, str)
    if was_prog_str:
        try:
            prog = json.loads(raw_prog) if raw_prog.strip() else {}
        except (json.JSONDecodeError, TypeError, ValueError):
            prog = {}
    elif isinstance(raw_prog, Mapping):
        prog = dict(raw_prog)
    else:
        prog = {}

    if isinstance(prog.get("inscribed_spell_runes"), Mapping):
        clean_inscribed: dict[str, list[str]] = {}
        for rk, rv in prog["inscribed_spell_runes"].items():
            mapped_k = _remap_sid(rk)
            if not mapped_k or not isinstance(rv, (list, tuple, set)):
                continue
            rcap = int(RUNE_BUDGET_BY_TIER.get(_resolve_tier_for_sid(mapped_k), 1) or 1)
            dedup_r: list[str] = []
            seen_r: set[str] = set()
            for r in rv:
                r_low = str(r or "").strip().lower()
                if r_low in METAMAGIC_RUNES and r_low not in seen_r:
                    seen_r.add(r_low)
                    dedup_r.append(r_low)
                    if len(dedup_r) >= rcap:
                        break
            clean_inscribed[mapped_k] = dedup_r
        prog["inscribed_spell_runes"] = clean_inscribed

    if isinstance(prog.get("spell_reforge_counts"), Mapping):
        clean_counts: dict[str, int] = {}
        for rk, rv in prog["spell_reforge_counts"].items():
            mapped_k = _remap_sid(rk)
            if not mapped_k:
                continue
            clean_counts[mapped_k] = clean_counts.get(mapped_k, 0) + _clamp_loaded_int(rv, min_val=0, max_val=100000, fallback=0)
        prog["spell_reforge_counts"] = clean_counts

    for list_key in ("pinned_spells", "equipped_granted_spells", "empowered_granted_spells", "innate_spells"):
        if isinstance(prog.get(list_key), (list, tuple, set)):
            dedup_l: list[str] = []
            seen_l: set[str] = set()
            for item in prog[list_key]:
                mapped_i = _remap_sid(item)
                if mapped_i and mapped_i not in seen_l:
                    seen_l.add(mapped_i)
                    dedup_l.append(mapped_i)
            prog[list_key] = dedup_l

    char_state["skill_progress"] = json.dumps(prog) if was_prog_str else prog


def _apply_proc_reid_to_inventory(
    inv_rows: list[dict[str, Any]],
    *,
    reid_map: Mapping[str, str],
    proc_map: Mapping[str, Mapping[str, Any]],
) -> None:
    """Update ``[SPELLBOOK_JSON]`` and ``[GEAR_JSON]`` procedural spell IDs/defs in-place."""
    if not inv_rows:
        return
    for item in inv_rows:
        if not isinstance(item, dict):
            continue
        eff = str(item.get("effect") or "").strip()
        if eff.startswith("[SPELLBOOK_JSON]"):
            try:
                sb_meta = json.loads(eff[len("[SPELLBOOK_JSON]"):].strip())
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(sb_meta, dict):
                continue
            changed = False
            sb_id = str(sb_meta.get("spell_id") or "").strip()
            if sb_id and sb_id in reid_map:
                sb_meta["spell_id"] = reid_map[sb_id]
                changed = True
            if isinstance(sb_meta.get("spell_data"), dict):
                sd_id = str(sb_meta["spell_data"].get("id") or sb_id).strip()
                new_sd_id = reid_map.get(sd_id, sd_id)
                if new_sd_id in proc_map:
                    sb_meta["spell_data"] = dict(proc_map[new_sd_id])
                    if sb_id == sd_id:
                        sb_meta["spell_id"] = new_sd_id
                    changed = True
                elif sd_id in reid_map:
                    sb_meta["spell_data"]["id"] = reid_map[sd_id]
                    changed = True
            if changed:
                item["effect"] = "[SPELLBOOK_JSON]" + json.dumps(sb_meta, separators=(",", ":"))
        elif eff.startswith("[GEAR_JSON]"):
            try:
                g_meta = json.loads(eff[len("[GEAR_JSON]"):].strip())
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(g_meta, dict):
                continue
            changed = False
            gid = str(g_meta.get("granted_spell_id") or "").strip()
            if gid and gid in reid_map:
                g_meta["granted_spell_id"] = reid_map[gid]
                changed = True
            if isinstance(g_meta.get("granted_spell"), dict):
                gsp_id = str(g_meta["granted_spell"].get("id") or gid).strip()
                new_gsp_id = reid_map.get(gsp_id, gsp_id)
                if new_gsp_id in proc_map:
                    g_meta["granted_spell"] = dict(proc_map[new_gsp_id])
                    if gid == gsp_id:
                        g_meta["granted_spell_id"] = new_gsp_id
                    changed = True
                elif gsp_id in reid_map:
                    g_meta["granted_spell"]["id"] = reid_map[gsp_id]
                    changed = True
            if changed:
                item["effect"] = "[GEAR_JSON]" + json.dumps(g_meta, separators=(",", ":"))


def _materialize_imported_procedural_spells(
    conn: sqlite3.Connection,
    raw_proc_map: Any,
    inv_rows: list[dict[str, Any]],
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """Validate/clamp imported ``proc_*`` spells and insert collision-safely without overwriting globals."""
    from mechanics.magic.spells.catalog import canonicalize_spell_id

    combined_raw: dict[str, Any] = {}
    if isinstance(raw_proc_map, Mapping):
        for k, v in raw_proc_map.items():
            combined_raw[str(k)] = v

    for row in inv_rows or ():
        if not isinstance(row, Mapping):
            continue
        eff = str(row.get("effect") or "").strip()
        if eff.startswith("[SPELLBOOK_JSON]"):
            try:
                sb_meta = json.loads(eff[len("[SPELLBOOK_JSON]"):].strip())
                if isinstance(sb_meta, dict) and isinstance(sb_meta.get("spell_data"), dict):
                    sd = sb_meta["spell_data"]
                    sd_id = str(sd.get("id") or sb_meta.get("spell_id") or "").strip()
                    if sd_id.startswith("proc_") and sd_id not in combined_raw:
                        combined_raw[sd_id] = sd
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        elif eff.startswith("[GEAR_JSON]"):
            try:
                g_meta = json.loads(eff[len("[GEAR_JSON]"):].strip())
                if isinstance(g_meta, dict) and isinstance(g_meta.get("granted_spell"), dict):
                    gsp = g_meta["granted_spell"]
                    gsp_id = str(gsp.get("id") or g_meta.get("granted_spell_id") or "").strip()
                    if gsp_id.startswith("proc_") and gsp_id not in combined_raw:
                        combined_raw[gsp_id] = gsp
            except (json.JSONDecodeError, TypeError, ValueError):
                pass

    reid_map: dict[str, str] = {}
    resolved_procs: dict[str, dict[str, Any]] = {}
    now = time.time()

    for raw_key, raw_def in combined_raw.items():
        sanitized = _sanitize_imported_procedural_spell(raw_key, raw_def)
        if not sanitized:
            continue
        orig_id = str(sanitized["id"])
        raw_key_canon = canonicalize_spell_id(str(raw_key or "").strip())

        ex_row = conn.execute(
            "SELECT spell_data FROM procedural_spells WHERE id = ?",
            (orig_id,),
        ).fetchone()
        if ex_row and ex_row["spell_data"]:
            try:
                ex_raw = json.loads(ex_row["spell_data"])
            except (json.JSONDecodeError, TypeError, ValueError):
                ex_raw = None
            ex_norm = _sanitize_imported_procedural_spell(orig_id, ex_raw) if isinstance(ex_raw, Mapping) else None
            if ex_norm is not None and _procedural_spells_semantically_equal(ex_norm, sanitized):
                resolved_procs[orig_id] = sanitized
                continue

            # Collision with a different global definition -> local re-ID, NEVER overwrite existing row
            digest = hashlib.sha256(json.dumps(sanitized, sort_keys=True).encode("utf-8")).hexdigest()[:8]
            base_reid = f"{orig_id[:70]}_imp_{digest}"
            cand_reid = base_reid
            suffix_n = 2
            reused_existing = False
            while True:
                cand_row = conn.execute(
                    "SELECT spell_data FROM procedural_spells WHERE id = ?",
                    (cand_reid,),
                ).fetchone()
                if not cand_row:
                    break
                if cand_row["spell_data"]:
                    try:
                        cand_raw = json.loads(cand_row["spell_data"])
                    except (json.JSONDecodeError, TypeError, ValueError):
                        cand_raw = None
                    cand_norm = _sanitize_imported_procedural_spell(cand_reid, cand_raw) if isinstance(cand_raw, Mapping) else None
                    if cand_norm is not None and _procedural_spells_semantically_equal(cand_norm, sanitized):
                        reused_existing = True
                        break
                cand_reid = f"{base_reid[:80]}_{suffix_n}"
                suffix_n += 1
            reid_def = dict(sanitized, id=cand_reid)
            if not reused_existing:
                conn.execute(
                    "INSERT OR IGNORE INTO procedural_spells (id, spell_data, created_at) VALUES (?, ?, ?)",
                    (cand_reid, json.dumps(reid_def), now),
                )
            reid_map[orig_id] = cand_reid
            if raw_key_canon and raw_key_canon != orig_id:
                reid_map[raw_key_canon] = cand_reid
            resolved_procs[cand_reid] = reid_def
        else:
            conn.execute(
                "INSERT OR IGNORE INTO procedural_spells (id, spell_data, created_at) VALUES (?, ?, ?)",
                (orig_id, json.dumps(sanitized), now),
            )
            resolved_procs[orig_id] = sanitized

    return reid_map, resolved_procs


def _bounded_int(
    value: Any,
    *,
    field_name: str,
    min_val: int,
    max_val: int,
    default: int | None = None,
) -> int:
    """Validate an untrusted JSON integer against strict bounds (rejecting booleans and non-ints)."""
    if value is None:
        if default is not None:
            return default
        raise ValueError(f"Invalid save bundle: {field_name} is required.")
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Invalid save bundle: {field_name} must be an integer.")
    if value < min_val or value > max_val:
        raise ValueError(f"Invalid save bundle: {field_name} must be between {min_val} and {max_val}.")
    return int(value)


def _clamp_loaded_int(value: Any, *, min_val: int, max_val: int, fallback: int) -> int:
    """Defensively clamp persisted checkpoint integers before SQLite writes to prevent OverflowError/TypeError."""
    if value is None or isinstance(value, bool):
        return max(min_val, min(max_val, int(fallback)))
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return max(min_val, min(max_val, int(fallback)))
    return max(min_val, min(max_val, parsed))


def _scrub_session_extra_origin_ids(sess: dict[str, Any], *, mark_imported: bool = False) -> None:
    """Strip untrusted `_origin_session_ids` from session `extra_json`, preserving dict/str shape."""
    raw_extra = sess.get("extra_json")
    was_str = isinstance(raw_extra, str)
    if was_str:
        try:
            ex_obj = json.loads(raw_extra) if raw_extra.strip() else {}
        except (json.JSONDecodeError, TypeError, ValueError):
            ex_obj = {}
    elif isinstance(raw_extra, dict):
        ex_obj = dict(raw_extra)
    else:
        ex_obj = {}
    if not isinstance(ex_obj, dict):
        ex_obj = {}
    ex_obj.pop("_origin_session_ids", None)
    ex_obj.pop("_birthday_gift_turn_rows", None)
    ex_obj.pop("_festival_phone_turn_rows", None)
    if mark_imported:
        ex_obj["_imported_bundle"] = True
    else:
        ex_obj.pop("_imported_bundle", None)
    if raw_extra is not None or mark_imported:
        sess["extra_json"] = json.dumps(ex_obj) if was_str else ex_obj


def is_autosave_slot_name(slot_name: str | None) -> bool:
    """Return True if `slot_name` uses the reserved `autosave:` prefix."""
    return str(slot_name or "").strip().lower().startswith(AUTOSAVE_SLOT_PREFIX)


def extract_autosave_trigger(slot_name: str | None) -> str | None:
    """Extract the milestone trigger tag (e.g. 'chapter', 'boss', 'realm', 'periodic') from an autosave slot name."""
    raw = str(slot_name or "").strip()
    if not raw.lower().startswith(AUTOSAVE_SLOT_PREFIX):
        return None
    body = raw[len(AUTOSAVE_SLOT_PREFIX):].strip()
    if not body:
        return "milestone"
    body = re.sub(r"_t\d+$", "", body, flags=re.IGNORECASE).strip("_- ")
    return body.lower() or "milestone"

def _remap_single_proof_ref(raw_ref: str, clue_id_map: dict[int, int], inv_id_map: dict[int, int]) -> str:
    ref = str(raw_ref or "").strip()
    if ":" not in ref:
        return ref
    prefix, rest = ref.split(":", 1)
    prefix_low = prefix.strip().lower()
    if prefix_low == "clue":
        try:
            mapped = clue_id_map.get(int(rest.strip()))
            if mapped is not None:
                return f"clue:{mapped}"
        except (TypeError, ValueError):
            pass
    elif prefix_low in ("inv", "photo"):
        try:
            mapped = inv_id_map.get(int(rest.strip()))
            if mapped is not None:
                return f"{prefix_low}:{mapped}"
        except (TypeError, ValueError):
            pass
    return ref


def _remap_epistemic_proof_refs(
    conn: sqlite3.Connection,
    new_session_id: int,
    clue_id_map: dict[int, int],
    inv_id_map: dict[int, int],
) -> int:
    """Remaps `clue:<id>`, `inv:<id>`, and `photo:<inv_id>` references inside loaded `epistemic_facts` (`D-2`)."""
    if not clue_id_map and not inv_id_map:
        return 0
    try:
        rows = conn.execute(
            "SELECT id, proof_artifact_ref, metadata_json FROM epistemic_facts WHERE session_id = ?",
            (new_session_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return 0
    updated = 0
    for r in rows:
        cur_ref = str(r["proof_artifact_ref"] or "").strip()
        new_ref = _remap_single_proof_ref(cur_ref, clue_id_map, inv_id_map)
        dirty = new_ref != cur_ref
        raw_meta = r["metadata_json"] or "{}"
        try:
            meta = json.loads(raw_meta) if isinstance(raw_meta, str) else dict(raw_meta)
        except (json.JSONDecodeError, TypeError, ValueError):
            meta = {}
        if isinstance(meta, dict):
            snaps = meta.get("_turn_snapshots")
            if isinstance(snaps, dict):
                for snap in snaps.values():
                    if isinstance(snap, dict) and snap.get("proof_artifact_ref"):
                        remapped_snap = _remap_single_proof_ref(str(snap["proof_artifact_ref"]), clue_id_map, inv_id_map)
                        if remapped_snap != snap["proof_artifact_ref"]:
                            snap["proof_artifact_ref"] = remapped_snap
                            dirty = True
            if isinstance(meta.get("proof_refs"), list):
                new_list = [_remap_single_proof_ref(str(x), clue_id_map, inv_id_map) for x in meta["proof_refs"]]
                if new_list != meta["proof_refs"]:
                    meta["proof_refs"] = new_list
                    dirty = True
        if dirty:
            conn.execute(
                "UPDATE epistemic_facts SET proof_artifact_ref = ?, metadata_json = ? WHERE id = ?",
                (new_ref, json.dumps(meta), r["id"]),
            )
            updated += 1
    return updated


def _rewrite_session_key_id(key_str: str, old_session_id: int | None, new_session_id: int) -> str:
    """Safely rewrites the embedded session_id segment in household_key / commitment_key without corrupting timestamps."""
    if not key_str or not old_session_id:
        return key_str or ""
    old_tok = re.escape(str(int(old_session_id)))
    return re.sub(rf"(?:(?<=^)|(?<=[:_\-])){old_tok}(?=$|[:_\-])", str(int(new_session_id)), str(key_str), count=1)


def _rewrite_spine_embedded_ids(val: object, old_session_id: int | None, new_session_id: int) -> object:
    """Recursively rewrites session-prefixed entity keys (`lt_<sid>_*`, `nem_<sid>_*`, `bible_<sid>_*`, etc.) inside campaign_spines JSON payloads."""
    if not old_session_id:
        return val
    if isinstance(val, dict):
        return {k: _rewrite_spine_embedded_ids(v, old_session_id, new_session_id) for k, v in val.items()}
    if isinstance(val, list):
        return [_rewrite_spine_embedded_ids(item, old_session_id, new_session_id) for item in val]
    if isinstance(val, str) and re.match(r"^(?:lt|nem|hh|rv|cm|we|bible|rendezvous|promise|pact|grudge)_\d+(?:_|$)", val):
        return _rewrite_session_key_id(val, old_session_id, new_session_id)
    return val


_CONTACT_ID_FIELDS = (
    "contact_id",
    "implicated_contact_id",
    "npc_contact_id",
    "informant_id",
    "client_id",
    "target_id",
    "accomplice_id",
)


def _apply_char_id_policy(row_dict: dict[str, Any], policy: str, load_ctx: dict[str, Any]) -> None:
    """Applies declarative character_id remapping policy during save-slot restoration."""
    char_id = load_ctx["char_id"]
    old_host = load_ctx["old_host_char_id"]
    if policy == "always_host":
        row_dict["character_id"] = char_id
    elif policy == "if_host_or_empty":
        if row_dict.get("character_id") in (None, 0, old_host):
            row_dict["character_id"] = char_id
    elif policy == "if_host_exact":
        if old_host is not None and row_dict.get("character_id") in (old_host,):
            row_dict["character_id"] = char_id
    elif policy == "dossier_zero_default":
        cur_cid = row_dict.get("character_id")
        if cur_cid is None:
            row_dict["character_id"] = 0
        elif old_host and cur_cid == old_host:
            row_dict["character_id"] = char_id


def _rewrite_snapshot_json_list_fields(
    row_dict: dict[str, Any],
    cols_and_key_fields: tuple[tuple[str, Optional[str]], ...],
    load_ctx: dict[str, Any],
    *,
    remap_null_or_zero_char: bool,
) -> None:
    """Rewrites session_id, character_id, and embedded session keys inside JSON array columns."""
    old_sid = load_ctx["old_session_id"]
    new_sid = load_ctx["new_session_id"]
    char_id = load_ctx["char_id"]
    old_host = load_ctx["old_host_char_id"]
    for col_name, key_field in cols_and_key_fields:
        raw_val = row_dict.get(col_name)
        if not raw_val:
            continue
        try:
            parsed = json.loads(raw_val) if isinstance(raw_val, str) else list(raw_val)
            if not isinstance(parsed, list):
                continue
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                item["session_id"] = new_sid
                if old_sid and key_field and item.get(key_field):
                    item[key_field] = _rewrite_session_key_id(item[key_field], old_sid, new_sid)
                if remap_null_or_zero_char:
                    if item.get("character_id") in (None, 0, old_host):
                        item["character_id"] = char_id
                elif old_host is not None and item.get("character_id") in (old_host,):
                    item["character_id"] = char_id
            row_dict[col_name] = json.dumps(parsed)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            _log.warning("Snapshot JSON column %s rewrite skipped for session %s: %s", col_name, new_sid, exc)


def _hook_restore_contact_row(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    household_id_map: dict[int, int] = load_ctx["id_maps"]["households"]
    household_surname_map: dict[str, int] = load_ctx["household_surname_map"]
    old_hid = row_dict.get("household_id")
    if old_hid is not None:
        mapped_hid = None
        try:
            mapped_hid = household_id_map.get(int(old_hid))
        except (TypeError, ValueError):
            mapped_hid = None
        if mapped_hid is None:
            from content import namegen
            c_name = str(row_dict.get("name") or "").strip()
            _, ex_last = namegen.extract_first_and_last_name(c_name)
            c_last = namegen.normalize_base_surname(ex_last).lower() if ex_last else (c_name.split()[-1].lower() if c_name else "")
            mapped_hid = household_surname_map.get(c_last) or (household_surname_map.get(ex_last.lower()) if ex_last else None)
        row_dict["household_id"] = mapped_hid
    if row_dict.get("household_id") and row_dict.get("relations_json"):
        try:
            rel_obj = json.loads(row_dict["relations_json"]) if isinstance(row_dict["relations_json"], str) else dict(row_dict["relations_json"])
            if isinstance(rel_obj, dict):
                rel_obj["household_id"] = row_dict["household_id"]
                row_dict["relations_json"] = json.dumps(rel_obj)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    row_dict.setdefault("household_role", "child")
    return row_dict


def _hook_remap_social_turn_snapshot_json(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    _rewrite_snapshot_json_list_fields(
        row_dict,
        (("daily_json", None), ("topic_states_json", None)),
        load_ctx,
        remap_null_or_zero_char=True,
    )
    return row_dict


def _hook_remap_entity_contract_holder(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    if row_dict.get("holder_type") == "player" and row_dict.get("character_id") in (None, 0, load_ctx["old_host_char_id"]):
        row_dict["character_id"] = load_ctx["char_id"]
    return row_dict


def _hook_remap_contract_turn_snapshot_json(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    _rewrite_snapshot_json_list_fields(
        row_dict,
        (("contracts_json", "contract_key"), ("grudges_json", "grudge_key")),
        load_ctx,
        remap_null_or_zero_char=False,
    )
    return row_dict


def _hook_rewrite_quest_remediation_scar(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    old_sid = load_ctx["old_session_id"]
    new_sid = load_ctx["new_session_id"]
    if old_sid and "remediation_scar:" in str(row_dict.get("quest_notes") or ""):
        old_scar_tok = f"remediation_scar:scar_{int(old_sid)}_"
        new_scar_tok = f"remediation_scar:scar_{int(new_sid)}_"
        row_dict["quest_notes"] = str(row_dict["quest_notes"]).replace(old_scar_tok, new_scar_tok)
    return row_dict


def _hook_remap_world_event_contact_id(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    contact_id_map: dict[int, int] = load_ctx["id_maps"]["contacts"]
    old_imp = row_dict.get("implicated_contact_id")
    if old_imp is not None:
        try:
            row_dict["implicated_contact_id"] = contact_id_map.get(int(old_imp))
        except (TypeError, ValueError):
            pass
    return row_dict


def _hook_rewrite_campaign_spine_session_keys(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    old_sid = load_ctx["old_session_id"]
    new_sid = load_ctx["new_session_id"]
    if old_sid:
        for sp_col in (
            "mastermind_profile_json",
            "lieutenants_roster_json",
            "chapters_blueprint_json",
            "nemeses_json",
            "hidden_bible_json",
            "ending_axes_json",
            "chronicle_tapestry_json",
            "state_events_json",
        ):
            raw_sp = row_dict.get(sp_col)
            if not raw_sp:
                continue
            try:
                parsed_sp = json.loads(raw_sp) if isinstance(raw_sp, str) else raw_sp
                row_dict[sp_col] = json.dumps(_rewrite_spine_embedded_ids(parsed_sp, old_sid, new_sid))
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                _log.warning("Campaign spine column %s rewrite skipped for session %s: %s", sp_col, new_sid, exc)
    return row_dict


def _hook_normalize_world_roster_row(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    raw_wr_id = str(row_dict.get("npc_id") or row_dict.get("name") or "").strip().lower()
    clean_wr_id = re.sub(r"[^a-z0-9]+", "_", raw_wr_id).strip("_")
    if clean_wr_id:
        row_dict["npc_id"] = clean_wr_id
    try:
        row_dict["affinity_score"] = max(-100, min(300, int(row_dict.get("affinity_score") or 0)))
    except (TypeError, ValueError):
        row_dict["affinity_score"] = 0
    for wr_col, wr_default in (
        ("roaming_route_json", "[]"),
        ("traits_json", "[]"),
        ("discovered_slots_json", "{}"),
        ("basic_info_json", "{}"),
        ("appearance_json", "{}"),
        ("turn_snapshots_json", "{}"),
    ):
        wr_val = row_dict.get(wr_col)
        if wr_val is None:
            row_dict[wr_col] = wr_default
        elif isinstance(wr_val, (dict, list)):
            row_dict[wr_col] = json.dumps(wr_val)
        elif isinstance(wr_val, str):
            try:
                json.loads(wr_val)
            except (json.JSONDecodeError, TypeError, ValueError):
                row_dict[wr_col] = wr_default
    return row_dict


def _remap_nested_contact_ids(obj: Any, contact_id_map: dict[int, int]) -> Any:
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in _CONTACT_ID_FIELDS and v is not None:
                try:
                    out[k] = contact_id_map.get(int(v))
                except (TypeError, ValueError):
                    out[k] = v
            else:
                out[k] = _remap_nested_contact_ids(v, contact_id_map)
        return out
    if isinstance(obj, list):
        return [_remap_nested_contact_ids(x, contact_id_map) for x in obj]
    return obj


def _remap_nested_session_keys(obj: Any, old_sid: int | None, new_sid: int) -> Any:
    if not old_sid or not obj:
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in ("key", "lieutenant_key", "nemesis_id", "seed_key", "node_id", "dossier_key", "quest_key") and isinstance(v, str):
                out[k] = _rewrite_session_key_id(v, old_sid, new_sid)
            else:
                out[k] = _remap_nested_session_keys(v, old_sid, new_sid)
        return out
    if isinstance(obj, list):
        return [_remap_nested_session_keys(x, old_sid, new_sid) for x in obj]
    if isinstance(obj, str) and re.match(r"^(?:lt|nem|hh|rv|cm|we|scar|bible|rendezvous|promise|pact|grudge)_\d+(?:_|$)", obj):
        return _rewrite_session_key_id(obj, old_sid, new_sid)
    return obj


def _remap_nested_clue_ids(obj: Any, clue_id_map: dict[int, int]) -> Any:
    if not obj:
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in ("clue_id", "synthesized_clue_id", "paired_with_clue_id", "clue_a_id", "clue_b_id") and v is not None:
                try:
                    out[k] = clue_id_map.get(int(v))
                except (TypeError, ValueError):
                    out[k] = v
            elif k in ("paired_with", "pairs_with", "consumed_clue_ids"):
                if isinstance(v, int):
                    out[k] = clue_id_map.get(v)
                elif isinstance(v, str) and v.strip().isdigit():
                    mapped_str = clue_id_map.get(int(v.strip()))
                    out[k] = str(mapped_str) if mapped_str is not None else None
                elif isinstance(v, list):
                    remapped_list = []
                    for p in v:
                        if isinstance(p, int):
                            mp = clue_id_map.get(p)
                            if mp is not None:
                                remapped_list.append(mp)
                        elif isinstance(p, str) and p.strip().isdigit():
                            mp = clue_id_map.get(int(p.strip()))
                            if mp is not None:
                                remapped_list.append(str(mp))
                        else:
                            remapped_list.append(p)
                    out[k] = remapped_list
                else:
                    out[k] = v
            else:
                out[k] = _remap_nested_clue_ids(v, clue_id_map)
        return out
    if isinstance(obj, list):
        return [_remap_nested_clue_ids(x, clue_id_map) for x in obj]
    return obj


def _post_sync_loaded_player_properties(load_ctx: dict[str, Any]) -> None:
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    child_data = load_ctx["child_data"]
    try:
        from mechanics.world.locations.realty_catalog import is_anomalous_realty_scenario
        from ..world.properties import grant_or_relocate_starter_quarters, _set_facility_unlock_state
        conn.execute(
            "UPDATE player_properties SET buyer_character_id = ? WHERE session_id = ? AND buyer_character_id IS NOT NULL",
            (int(load_ctx["char_id"]), new_sid),
        )
        load_scen_row = conn.execute("SELECT scenario FROM sessions WHERE id = ?", (new_sid,)).fetchone()
        load_scen = str((load_scen_row["scenario"] if load_scen_row else "") or "")
        if is_anomalous_realty_scenario(load_scen):
            if not child_data.get("player_properties"):
                grant_or_relocate_starter_quarters(new_sid, conn=conn)
            else:
                from mechanics.world.locations.spirit_realm.folklore_spirit_courts import SPIRIT_GUEST_COTTAGE_SPEC
                cottage_by_pid = {str(v.get("property_id") or ""): v for v in SPIRIT_GUEST_COTTAGE_SPEC.values()}
                for pr in conn.execute(
                    "SELECT property_id, facility_node_id, is_starter FROM player_properties WHERE session_id = ?",
                    (new_sid,),
                ).fetchall():
                    m_key = "starter_unlocked" if int(pr["is_starter"] or 0) == 1 else "deed_owned"
                    _set_facility_unlock_state(conn, new_sid, str(pr["facility_node_id"]), unlocked=True, marker_key=m_key)
                    c_spec = cottage_by_pid.get(str(pr["property_id"] or ""))
                    if c_spec:
                        for g_rid in (c_spec.get("room_ids") or ()):
                            r_row = conn.execute(
                                "SELECT state_json FROM world_nodes WHERE session_id = ? AND node_id = ?",
                                (new_sid, g_rid),
                            ).fetchone()
                            if r_row:
                                try:
                                    r_st = json.loads(r_row["state_json"] or "{}") if r_row["state_json"] else {}
                                except (json.JSONDecodeError, TypeError, ValueError):
                                    r_st = {}
                                if not isinstance(r_st, dict):
                                    r_st = {}
                                r_st["is_hidden"] = False
                                r_st["discovered"] = True
                                r_st["unlocked_permanent"] = True
                                r_st["deed_owned"] = True
                                r_st["granted_by_standing"] = True
                                conn.execute(
                                    "UPDATE world_nodes SET state_json = ? WHERE session_id = ? AND node_id = ?",
                                    (json.dumps(r_st), new_sid, g_rid),
                                )
    except (sqlite3.Error, TypeError, ValueError, KeyError) as exc:
        _log.warning("Post-load player property sync failed for session %s: %s", new_sid, exc)


def _post_rebuild_session_digests_fts(load_ctx: dict[str, Any]) -> None:
    from .memory import rebuild_session_digests_fts
    rebuild_session_digests_fts(load_ctx["conn"], load_ctx["new_session_id"])


def _post_remap_clue_deduction_parents(load_ctx: dict[str, Any]) -> None:
    clue_id_map: dict[int, int] = load_ctx["id_maps"]["session_clues"]
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    cl_rows = conn.execute("SELECT id, deduction_parents_json FROM session_clues WHERE session_id = ?", (new_sid,)).fetchall()
    for cl_r in cl_rows:
        try:
            raw_parents = json.loads(cl_r["deduction_parents_json"] or "[]")
            if isinstance(raw_parents, list) and raw_parents:
                remapped_parents = []
                for pid in raw_parents:
                    if pid is None:
                        continue
                    try:
                        mapped_pid = clue_id_map.get(int(pid))
                        if mapped_pid is not None:
                            remapped_parents.append(mapped_pid)
                    except (TypeError, ValueError):
                        pass
                conn.execute(
                    "UPDATE session_clues SET deduction_parents_json = ? WHERE id = ?",
                    (json.dumps(remapped_parents), cl_r["id"]),
                )
        except (json.JSONDecodeError, TypeError, ValueError, sqlite3.Error) as exc:
            _log.warning("Post-load clue deduction remap failed for clue %s: %s", cl_r["id"], exc)


def _post_remap_commitments_conflicting_ids(load_ctx: dict[str, Any]) -> None:
    commitment_id_map: dict[int, int] = load_ctx["id_maps"]["commitments_ledger"]
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    cm_rows = conn.execute("SELECT id, metadata_json FROM commitments_ledger WHERE session_id = ?", (new_sid,)).fetchall()
    for cm_r in cm_rows:
        try:
            cm_meta = json.loads(cm_r["metadata_json"] or "{}")
            if isinstance(cm_meta, dict) and isinstance(cm_meta.get("conflicting_ids"), list):
                remapped_conflicts = []
                for cid in cm_meta["conflicting_ids"]:
                    if cid is None:
                        continue
                    try:
                        mapped_cid = commitment_id_map.get(int(cid))
                        if mapped_cid is not None:
                            remapped_conflicts.append(mapped_cid)
                    except (TypeError, ValueError):
                        pass
                cm_meta["conflicting_ids"] = remapped_conflicts
                conn.execute("UPDATE commitments_ledger SET metadata_json = ? WHERE id = ?", (json.dumps(cm_meta), cm_r["id"]))
        except (json.JSONDecodeError, TypeError, ValueError, sqlite3.Error) as exc:
            _log.warning("Post-load commitment conflict remap failed for commitment %s: %s", cm_r["id"], exc)


def _post_remap_phone_notification_ack_signatures(load_ctx: dict[str, Any]) -> None:
    commitment_id_map: dict[int, int] = load_ctx["id_maps"].get("commitments_ledger") or {}
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    rows = conn.execute(
        "SELECT notif_key, ack_signature FROM phone_notification_acks WHERE session_id = ? AND ack_signature LIKE 'appt:%'",
        (new_sid,),
    ).fetchall()
    for r in rows:
        sig = str(r["ack_signature"] or "")
        body = sig[5:]
        remapped: list[str] = []
        for tok in body.split(","):
            tok_s = tok.strip()
            if not tok_s:
                continue
            try:
                old_id = int(tok_s)
            except (TypeError, ValueError):
                remapped.append(tok_s)
                continue
            mapped = commitment_id_map.get(old_id)
            if mapped is not None:
                remapped.append(str(mapped))
        if remapped:
            conn.execute(
                "UPDATE phone_notification_acks SET ack_signature = ? WHERE session_id = ? AND notif_key = ?",
                (f"appt:{','.join(remapped)}", new_sid, r["notif_key"]),
            )
        else:
            conn.execute(
                "DELETE FROM phone_notification_acks WHERE session_id = ? AND notif_key = ?",
                (new_sid, r["notif_key"]),
            )


def _post_remap_campaign_spines_nested_ids(load_ctx: dict[str, Any]) -> None:
    conn = load_ctx["conn"]
    old_sid = load_ctx["old_session_id"]
    new_sid = load_ctx["new_session_id"]
    contact_id_map: dict[int, int] = load_ctx["id_maps"]["contacts"]
    sp_rows = conn.execute(
        "SELECT id, lieutenants_roster_json, nemeses_json, state_events_json FROM campaign_spines WHERE session_id = ?",
        (new_sid,),
    ).fetchall()
    for sp_r in sp_rows:
        try:
            lts = json.loads(sp_r["lieutenants_roster_json"] or "[]")
            nems = json.loads(sp_r["nemeses_json"] or "[]")
            sp_events = json.loads(sp_r["state_events_json"] or "[]")
            if isinstance(lts, list):
                lts = _remap_nested_session_keys(_remap_nested_contact_ids(lts, contact_id_map), old_sid, new_sid)
            if isinstance(nems, list):
                nems = _remap_nested_session_keys(_remap_nested_contact_ids(nems, contact_id_map), old_sid, new_sid)
            if isinstance(sp_events, list):
                sp_events = _remap_nested_session_keys(_remap_nested_contact_ids(sp_events, contact_id_map), old_sid, new_sid)
            conn.execute(
                "UPDATE campaign_spines SET lieutenants_roster_json = ?, nemeses_json = ?, state_events_json = ? WHERE id = ?",
                (json.dumps(lts), json.dumps(nems), json.dumps(sp_events), sp_r["id"]),
            )
        except (json.JSONDecodeError, TypeError, ValueError, sqlite3.Error) as exc:
            _log.warning("Post-load campaign spine remap failed for spine %s: %s", sp_r["id"], exc)


def _post_remap_quest_dossiers_nested_ids(load_ctx: dict[str, Any]) -> None:
    conn = load_ctx["conn"]
    old_sid = load_ctx["old_session_id"]
    new_sid = load_ctx["new_session_id"]
    contact_id_map: dict[int, int] = load_ctx["id_maps"]["contacts"]
    clue_id_map: dict[int, int] = load_ctx["id_maps"]["session_clues"]
    qd_rows = conn.execute(
        """SELECT id, cast_bindings_json, clue_graph_json, leads_graph_json,
                  twist_spec_json, climax_spec_json, state_events_json
           FROM quest_dossiers WHERE session_id = ?""",
        (new_sid,),
    ).fetchall()
    for qd_r in qd_rows:
        try:
            cast_b = _remap_nested_session_keys(_remap_nested_contact_ids(json.loads(qd_r["cast_bindings_json"] or "{}"), contact_id_map), old_sid, new_sid)
            clue_g = _remap_nested_session_keys(_remap_nested_clue_ids(json.loads(qd_r["clue_graph_json"] or "[]"), clue_id_map), old_sid, new_sid)
            leads_g = _remap_nested_session_keys(_remap_nested_clue_ids(_remap_nested_contact_ids(json.loads(qd_r["leads_graph_json"] or "[]"), contact_id_map), clue_id_map), old_sid, new_sid)
            twist_s = _remap_nested_session_keys(_remap_nested_contact_ids(json.loads(qd_r["twist_spec_json"] or "{}"), contact_id_map), old_sid, new_sid)
            climax_s = _remap_nested_session_keys(_remap_nested_clue_ids(_remap_nested_contact_ids(json.loads(qd_r["climax_spec_json"] or "{}"), contact_id_map), clue_id_map), old_sid, new_sid)
            qd_events = json.loads(qd_r["state_events_json"] or "[]")
            if isinstance(qd_events, list):
                qd_events = _remap_nested_session_keys(_remap_nested_clue_ids(_remap_nested_contact_ids(qd_events, contact_id_map), clue_id_map), old_sid, new_sid)
            conn.execute(
                """UPDATE quest_dossiers
                   SET cast_bindings_json = ?, clue_graph_json = ?, leads_graph_json = ?,
                       twist_spec_json = ?, climax_spec_json = ?, state_events_json = ?
                   WHERE id = ?""",
                (
                    json.dumps(cast_b),
                    json.dumps(clue_g),
                    json.dumps(leads_g),
                    json.dumps(twist_s),
                    json.dumps(climax_s),
                    json.dumps(qd_events),
                    qd_r["id"],
                ),
            )
        except (json.JSONDecodeError, TypeError, ValueError, sqlite3.Error) as exc:
            _log.warning("Post-load quest dossier remap failed for dossier %s: %s", qd_r["id"], exc)


def _post_rematerialize_contacts_relations(load_ctx: dict[str, Any]) -> None:
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    sess_dict = load_ctx["sess_dict"]
    try:
        import mechanics.social.relationships.relationship_graph as rg
        import mechanics.characters.genealogy as gen
        from ..social import _parse_household_row
        scen_key = str(sess_dict.get("scenario") or "fantasy")
        hh_by_id: dict[int, dict[str, Any]] = {}
        try:
            for hh_row in conn.execute("SELECT * FROM households WHERE session_id = ?", (new_sid,)).fetchall():
                parsed_hh = _parse_household_row(hh_row)
                if parsed_hh.get("id") is not None:
                    hh_by_id[int(parsed_hh["id"])] = parsed_hh
        except sqlite3.OperationalError as hh_exc:
            if "no such table" not in str(hh_exc).lower():
                raise
        cloned_contacts = conn.execute("SELECT * FROM contacts WHERE session_id = ?", (new_sid,)).fetchall()
        for cr in cloned_contacts:
            cd_item = dict(cr)
            for j_col, out_col in (
                ("basic_info_json", "basic_info"),
                ("appearance_json", "appearance"),
                ("relations_json", "relations"),
            ):
                try:
                    cd_item[out_col] = json.loads(cd_item.get(j_col) or "{}")
                except (json.JSONDecodeError, TypeError, ValueError):
                    cd_item[out_col] = {}
            mat_rel = rg.materialize_relations(new_sid, cd_item, conn=conn)
            if cd_item.get("household_id"):
                try:
                    hh_key_id = int(cd_item["household_id"])
                except (TypeError, ValueError):
                    hh_key_id = 0
                hh_obj = hh_by_id.get(hh_key_id)
                if hh_obj is None and hh_key_id:
                    hh_obj = db.get_household_by_id(hh_key_id)
                if hh_obj:
                    hh_hydrated = gen._hydrate_household_entity(hh_obj, cd_item, scen_key)
                    mat_rel["family"] = gen.build_family_tree_for_member(
                        hh_hydrated,
                        cd_item.get("name", ""),
                        scenario=scen_key,
                        member_role=cd_item.get("household_role") or "child",
                    )
                    mat_rel["household_id"] = cd_item["household_id"]
                    orig_rel = cd_item.get("relations") if isinstance(cd_item.get("relations"), dict) else {}
                    if orig_rel.get("cohabiting_family") is False:
                        mat_rel["cohabiting_family"] = False
                        if orig_rel.get("residence_location"):
                            mat_rel["residence_location"] = orig_rel["residence_location"]
                        if orig_rel.get("residence_node_id"):
                            mat_rel["residence_node_id"] = orig_rel["residence_node_id"]
                    elif hh_hydrated.get("residence_location"):
                        mat_rel["residence_location"] = hh_hydrated["residence_location"]
            conn.execute(
                "UPDATE contacts SET relations_json = ? WHERE id = ?",
                (json.dumps(mat_rel), cd_item["id"]),
            )
    except Exception as exc:
        _log.warning("Post-load contacts relation rematerialization failed for session %s: %s", new_sid, exc)


def _post_inv_remap_quest_dossiers_inventory_ids(load_ctx: dict[str, Any]) -> None:
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    char_id = load_ctx["char_id"]
    user_id = load_ctx["user_id"]
    inv_id_map: dict[int, int] = load_ctx["inv_id_map"]
    qd_rows = conn.execute(
        "SELECT id, quest_id, tangible_item_json, state_events_json FROM quest_dossiers WHERE session_id = ?",
        (new_sid,),
    ).fetchall()
    for qd_row in qd_rows:
        try:
            t_item = json.loads(qd_row["tangible_item_json"] or "{}")
            t_changed = False
            if isinstance(t_item, dict) and t_item.get("has_item"):
                old_inv_id = t_item.get("inventory_id")
                new_inv_id = inv_id_map.get(old_inv_id) if old_inv_id is not None else None
                if not new_inv_id:
                    q_name = t_item.get("name")
                    inv_match = conn.execute(
                        "SELECT id FROM inventory WHERE (character_id = ? OR user_id = ?) AND name = ? ORDER BY id DESC LIMIT 1",
                        (char_id, user_id, q_name),
                    ).fetchone()
                    if inv_match:
                        new_inv_id = inv_match["id"]
                if new_inv_id and new_inv_id != old_inv_id:
                    t_item["inventory_id"] = new_inv_id
                    t_changed = True
            ev_list = json.loads(qd_row["state_events_json"] or "[]")
            ev_changed = False
            if isinstance(ev_list, list):
                for ev in ev_list:
                    if isinstance(ev, dict) and ev.get("kind") == "tangible_item":
                        for side in ("prev", "next"):
                            snap = ev.get(side)
                            if isinstance(snap, dict) and snap.get("inventory_id") in inv_id_map:
                                snap["inventory_id"] = inv_id_map[snap["inventory_id"]]
                                ev_changed = True
            if t_changed or ev_changed:
                conn.execute(
                    "UPDATE quest_dossiers SET tangible_item_json = ?, state_events_json = ? WHERE id = ?",
                    (json.dumps(t_item), json.dumps(ev_list), qd_row["id"]),
                )
        except (json.JSONDecodeError, TypeError, ValueError, sqlite3.Error) as exc:
            _log.warning("Post-load dossier inventory remap failed for dossier %s: %s", qd_row["id"], exc)


def _post_inv_remap_epistemic_proof_refs(load_ctx: dict[str, Any]) -> None:
    _remap_epistemic_proof_refs(
        load_ctx["conn"],
        load_ctx["new_session_id"],
        load_ctx["id_maps"]["session_clues"],
        load_ctx["inv_id_map"],
    )


def _remap_single_academic_actor_key(
    actor_key: str,
    *,
    new_uid: Any,
    old_host_uid: Any,
    contact_id_map: Mapping[int, int],
) -> tuple[str | None, int | None, bool]:
    """Remap a single academic actor_key. Returns (mapped_key, mapped_uid, should_drop)."""
    key = str(actor_key or "").strip()
    if key.startswith("player:"):
        raw_old_uid = key[len("player:"):].strip()
        try:
            old_uid_int = int(raw_old_uid)
        except (TypeError, ValueError):
            old_uid_int = None
        if old_host_uid is not None and old_uid_int is not None:
            try:
                old_host_int = int(old_host_uid)
            except (TypeError, ValueError):
                old_host_int = None
            if old_host_int is not None and old_uid_int != old_host_int:
                return None, None, True
            if old_host_int is not None and old_uid_int == old_host_int and new_uid is not None:
                return f"player:{int(new_uid)}", int(new_uid), False
        return key, None, False
    if key.startswith("npc:"):
        raw_cid = key[len("npc:"):].strip()
        try:
            old_cid_int = int(raw_cid)
        except (TypeError, ValueError):
            old_cid_int = None
        if old_cid_int is not None:
            mapped_cid = contact_id_map.get(old_cid_int)
            if mapped_cid is not None:
                return f"npc:{int(mapped_cid)}", None, False
            _log.warning(
                "Quarantining unmapped academic npc actor_key %s -> npc:legacy_%d",
                key,
                old_cid_int,
            )
            return f"npc:legacy_{old_cid_int}", None, False
    return key, None, False


def _hook_remap_academic_actor_key(row_dict: dict[str, Any], load_ctx: dict[str, Any]) -> dict[str, Any]:
    """Remap host `player:<old_uid>` (dropping non-host guests) and `npc:<old_contact_id>` keys across academic tables and event metadata snapshots."""
    new_uid = load_ctx.get("user_id")
    sess_dict = load_ctx.get("sess_dict")
    old_host_uid = sess_dict.get("host_user_id") if isinstance(sess_dict, dict) else None
    contact_id_map: dict[int, int] = (load_ctx.get("id_maps") or {}).get("contacts") or {}

    mapped_key, mapped_uid, should_drop = _remap_single_academic_actor_key(
        str(row_dict.get("actor_key") or "").strip(),
        new_uid=new_uid,
        old_host_uid=old_host_uid,
        contact_id_map=contact_id_map,
    )
    if should_drop:
        return {}
    if mapped_key is not None:
        row_dict["actor_key"] = mapped_key
    if "user_id" in row_dict and mapped_uid is not None:
        row_dict["user_id"] = mapped_uid

    if (
        "user_id" in row_dict
        and row_dict.get("user_id") is not None
        and old_host_uid is not None
        and new_uid is not None
    ):
        try:
            if int(row_dict["user_id"]) == int(old_host_uid):
                row_dict["user_id"] = int(new_uid)
        except (TypeError, ValueError):
            pass

    if "metadata_json" in row_dict and row_dict.get("metadata_json") is not None:
        raw_meta = row_dict["metadata_json"]
        meta_obj: dict[str, Any] | None = None
        if isinstance(raw_meta, dict):
            meta_obj = dict(raw_meta)
        elif isinstance(raw_meta, str) and raw_meta.strip():
            try:
                parsed = json.loads(raw_meta)
                if isinstance(parsed, dict):
                    meta_obj = parsed
            except (TypeError, ValueError, json.JSONDecodeError):
                meta_obj = None
        if meta_obj is not None:
            meta_changed = False
            stu_snap = meta_obj.get("student_snapshot")
            if isinstance(stu_snap, dict):
                snap_copy = dict(stu_snap)
                s_akey = str(snap_copy.get("actor_key") or "").strip()
                if s_akey:
                    s_mapped_key, s_mapped_uid, s_drop = _remap_single_academic_actor_key(
                        s_akey,
                        new_uid=new_uid,
                        old_host_uid=old_host_uid,
                        contact_id_map=contact_id_map,
                    )
                    if s_drop:
                        meta_obj.pop("student_snapshot", None)
                        meta_changed = True
                    else:
                        if s_mapped_key != s_akey:
                            snap_copy["actor_key"] = s_mapped_key
                            meta_changed = True
                        if "user_id" in snap_copy and s_mapped_uid is not None:
                            snap_copy["user_id"] = s_mapped_uid
                            meta_changed = True
                        elif (
                            "user_id" in snap_copy
                            and snap_copy.get("user_id") is not None
                            and old_host_uid is not None
                            and new_uid is not None
                        ):
                            try:
                                if int(snap_copy["user_id"]) == int(old_host_uid):
                                    snap_copy["user_id"] = int(new_uid)
                                    meta_changed = True
                            except (TypeError, ValueError):
                                pass
                        meta_obj["student_snapshot"] = snap_copy
            ranks_snap = meta_obj.get("ranks_snapshot")
            if isinstance(ranks_snap, list):
                new_ranks: list[Any] = []
                for entry in ranks_snap:
                    if not isinstance(entry, dict):
                        new_ranks.append(entry)
                        continue
                    r_copy = dict(entry)
                    r_akey = str(r_copy.get("actor_key") or "").strip()
                    if r_akey:
                        r_mapped_key, _r_uid, r_drop = _remap_single_academic_actor_key(
                            r_akey,
                            new_uid=new_uid,
                            old_host_uid=old_host_uid,
                            contact_id_map=contact_id_map,
                        )
                        if r_drop:
                            meta_changed = True
                            continue
                        if r_mapped_key != r_akey:
                            r_copy["actor_key"] = r_mapped_key
                            meta_changed = True
                    new_ranks.append(r_copy)
                meta_obj["ranks_snapshot"] = new_ranks
            if meta_changed:
                row_dict["metadata_json"] = json.dumps(meta_obj, default=str)
    return row_dict


_ROW_TRANSFORM_HOOKS: dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]] = {
    "restore_contact_row": _hook_restore_contact_row,
    "remap_social_turn_snapshot_json": _hook_remap_social_turn_snapshot_json,
    "remap_entity_contract_holder": _hook_remap_entity_contract_holder,
    "remap_contract_turn_snapshot_json": _hook_remap_contract_turn_snapshot_json,
    "rewrite_quest_remediation_scar": _hook_rewrite_quest_remediation_scar,
    "remap_world_event_contact_id": _hook_remap_world_event_contact_id,
    "rewrite_campaign_spine_session_keys": _hook_rewrite_campaign_spine_session_keys,
    "normalize_world_roster_row": _hook_normalize_world_roster_row,
    "remap_academic_student_actor_key": _hook_remap_academic_actor_key,
    "remap_academic_rank_actor_key": _hook_remap_academic_actor_key,
    "remap_academic_event_actor_key": _hook_remap_academic_actor_key,
}

_POST_LOAD_HOOKS: dict[str, Callable[[dict[str, Any]], None]] = {
    "sync_loaded_player_properties": _post_sync_loaded_player_properties,
    "rematerialize_contacts_relations": _post_rematerialize_contacts_relations,
    "rebuild_session_digests_fts": _post_rebuild_session_digests_fts,
    "remap_clue_deduction_parents": _post_remap_clue_deduction_parents,
    "remap_commitments_conflicting_ids": _post_remap_commitments_conflicting_ids,
    "remap_phone_notification_ack_signatures": _post_remap_phone_notification_ack_signatures,
    "remap_campaign_spines_nested_ids": _post_remap_campaign_spines_nested_ids,
    "remap_quest_dossiers_nested_ids": _post_remap_quest_dossiers_nested_ids,
}

_POST_INVENTORY_HOOKS: dict[str, Callable[[dict[str, Any]], None]] = {
    "remap_quest_dossiers_inventory_ids": _post_inv_remap_quest_dossiers_inventory_ids,
    "remap_epistemic_proof_refs": _post_inv_remap_epistemic_proof_refs,
}


def _fallback_lookup_existing_row_id(
    spec: SessionTableSpec,
    row_dict: dict[str, Any],
    load_ctx: dict[str, Any],
) -> Optional[int]:
    conn = load_ctx["conn"]
    new_sid = load_ctx["new_session_id"]
    if spec.name == "households":
        existing = conn.execute(
            "SELECT id FROM households WHERE session_id = ? AND household_key = ?",
            (new_sid, row_dict.get("household_key")),
        ).fetchone()
        return int(existing["id"]) if existing else None
    if spec.name == "contacts":
        existing = conn.execute(
            "SELECT id FROM contacts WHERE session_id = ? AND character_id = ? AND npc_id = ?",
            (new_sid, load_ctx["char_id"], row_dict.get("npc_id")),
        ).fetchone()
        return int(existing["id"]) if existing else None
    return None


def _record_loaded_row_identity(
    spec: SessionTableSpec,
    row_dict: dict[str, Any],
    orig_id: Any,
    lastrowid: int,
    load_ctx: dict[str, Any],
) -> None:
    new_id = lastrowid or _fallback_lookup_existing_row_id(spec, row_dict, load_ctx)
    if orig_id is not None and new_id and spec.name in load_ctx["id_maps"]:
        try:
            load_ctx["id_maps"][spec.name][int(orig_id)] = int(new_id)
        except (TypeError, ValueError):
            pass
    if spec.name == "households" and new_id:
        sname = str(row_dict.get("surname") or "").strip().lower()
        if sname:
            load_ctx["household_surname_map"][sname] = int(new_id)


def count_character_adventure_saves(character_id: int, *, include_autosaves: bool = False) -> int:
    """Returns the total number of saved checkpoints for a specific character (manual only by default)."""
    if not character_id:
        return 0
    with get_conn() as conn:
        if include_autosaves:
            row = conn.execute(
                "SELECT COUNT(*) as cnt FROM adventure_saves WHERE character_id = ?",
                (character_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) as cnt FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) NOT LIKE 'autosave:%'",
                (character_id,),
            ).fetchone()
        return row["cnt"] if row else 0


def count_character_autosaves(character_id: int) -> int:
    """Returns the number of rolling auto-checkpoints stored for a specific character."""
    if not character_id:
        return 0
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) LIKE 'autosave:%'",
            (character_id,),
        ).fetchone()
        return row["cnt"] if row else 0


def _build_session_snapshot_in_conn(
    conn: sqlite3.Connection,
    user_id: int,
    char: dict[str, Any],
    session_id: int,
    *,
    mutate_anomaly_profile: bool = True,
    preloaded_session_row: Any = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Collects an atomic session + child tables + character + inventory snapshot dict."""
    char_id = char["id"]
    sess_row = (
        preloaded_session_row
        if preloaded_session_row is not None
        else conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    )
    if not sess_row or sess_row["status"] != "active":
        raise ValueError("Your current adventure session is not active.")
    sess_dict = dict(sess_row)
    raw_save_verb = sess_dict.get("verbosity")
    sess_dict["narrative_pacing"] = normalize_narrative_pacing(
        sess_dict.get("narrative_pacing"), verbosity=raw_save_verb
    )
    sess_dict["verbosity"] = normalize_narration_style(raw_save_verb)
    sess_dict["dialogue_mode"] = normalize_dialogue_mode(sess_dict.get("dialogue_mode"))
    sess_dict["protagonist_voice"] = normalize_protagonist_voice(sess_dict.get("protagonist_voice"))

    # Gather all child table data declaratively from SESSION_TABLE_REGISTRY
    child_data: dict[str, list[dict[str, Any]]] = {}
    for spec in get_save_specs():
        try:
            if spec.save_row_limit_by_turn and spec.save_order_col:
                rows = conn.execute(
                    f"SELECT * FROM {spec.name} WHERE session_id = ? ORDER BY {spec.save_order_col} DESC LIMIT ?",
                    (session_id, int(spec.save_row_limit_by_turn)),
                ).fetchall()
                rows = list(reversed(rows))
            else:
                rows = conn.execute(
                    f"SELECT * FROM {spec.name} WHERE session_id = ?",
                    (session_id,),
                ).fetchall()
            cleaned_rows = []
            for r in rows:
                rd = dict(r)
                if spec.orig_id_alias:
                    rd[spec.orig_id_alias] = rd.get("id")
                rd.pop("id", None)
                cleaned_rows.append(rd)
            child_data[spec.name] = cleaned_rows
        except sqlite3.OperationalError as exc:
            if spec.optional_table and "no such table" in str(exc).lower():
                child_data[spec.name] = []
            else:
                raise

    # Gather character adventure inventory (including session-scoped quest items where character_id IS NULL)
    inv_rows = conn.execute(
        "SELECT * FROM inventory WHERE character_id = ? OR (character_id IS NULL AND user_id = ?)",
        (char_id, user_id),
    ).fetchall()
    cleaned_inv = []
    for r in inv_rows:
        rd = dict(r)
        orig_id = rd.pop("id", None)
        if orig_id is not None:
            rd["_orig_inventory_id"] = orig_id
        cleaned_inv.append(rd)

    # Character adventure vitals & 3-axis resonance snapshot
    char_state = {
        "hp": char["hp"],
        "max_hp": char.get("max_hp"),
        "mp": char["mp"],
        "max_mp": char.get("max_mp"),
        "temp_hp": int(char.get("temp_hp") or 0),
        "gold": char["gold"],
        "status_effects": char.get("status_effects", "[]"),
        "days_adventured": char.get("days_adventured", 1),
        "attribute": char.get("attribute"),
        "combat_archetype": char.get("combat_archetype"),
        "ability_medium": char.get("ability_medium"),
        "skill_progress": char.get("skill_progress", "{}"),
        "learned_spells": char.get("learned_spells", "[]"),
        "joined_faction_id": char.get("joined_faction_id", ""),
        "faction_rank": char.get("faction_rank", 0),
        "faction_title": char.get("faction_title", ""),
    }

    # Eagerly capture world_ending_anomaly in extra_json if scenario is anomalous incursions
    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        if is_anomalous_incursions_scenario(sess_dict.get("scenario", "")):
            extra_raw = sess_dict.get("extra_json") or "{}"
            extra_dict = json.loads(extra_raw) if isinstance(extra_raw, str) else dict(extra_raw or {})
            if "world_ending_anomaly" not in extra_dict:
                from content import namegen
                extra_dict["world_ending_anomaly"] = namegen.generate_world_ending_anomaly_profile(
                    hash_val=db.get_session_world_seed(session_id)
                )
                sess_dict["extra_json"] = json.dumps(extra_dict)
                if mutate_anomaly_profile:
                    conn.execute("UPDATE sessions SET extra_json = ? WHERE id = ?", (sess_dict["extra_json"], session_id))
    except (json.JSONDecodeError, TypeError, ValueError, sqlite3.Error) as exc:
        _log.warning("Save world_ending_anomaly capture skipped for session %s: %s", session_id, exc)

    # Sanitize mid-combat ephemeral constructs and summons before saving snapshot
    try:
        curr_npcs_raw = sess_dict.get("current_npcs_json") or "[]"
        curr_npcs_list = json.loads(curr_npcs_raw) if isinstance(curr_npcs_raw, str) else list(curr_npcs_raw or [])
        cleaned_npcs = [
            n for n in curr_npcs_list
            if not (isinstance(n, dict) and (n.get("is_summon") or n.get("is_autonomous_construct")))
        ]
        sess_dict["current_npcs_json"] = json.dumps(cleaned_npcs)
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    # Collect referenced procedural spells across learned_spells, skill_progress, [SPELLBOOK_JSON], and [GEAR_JSON]
    proc_ids, inline_proc_defs = _extract_proc_ids_from_spell_state(char_state, cleaned_inv)
    proc_spells_export: dict[str, dict[str, Any]] = {}
    if proc_ids:
        from mechanics.magic.spells.registry import get_spell
        for pid in sorted(proc_ids):
            sp_obj: dict[str, Any] | None = None
            p_row = conn.execute("SELECT spell_data FROM procedural_spells WHERE id = ?", (pid,)).fetchone()
            if p_row and p_row["spell_data"]:
                try:
                    parsed_p = json.loads(p_row["spell_data"])
                    if isinstance(parsed_p, dict):
                        sp_obj = parsed_p
                except (json.JSONDecodeError, TypeError, ValueError):
                    sp_obj = None
            if sp_obj is None and pid in inline_proc_defs:
                sp_obj = dict(inline_proc_defs[pid])
            if sp_obj is None:
                mem_sp = get_spell(pid)
                if isinstance(mem_sp, dict):
                    sp_obj = dict(mem_sp)
            if isinstance(sp_obj, dict):
                proc_spells_export[pid] = json.loads(json.dumps(sp_obj, default=_json_dataclass_default))

    snapshot = {
        "version": 1,
        "session": sess_dict,
        "child_tables": child_data,
        "character_state": char_state,
        "inventory": cleaned_inv,
        "procedural_spells": proc_spells_export,
    }
    return snapshot, sess_dict


def save_adventure_slot(user_id: int, slot_name: str, overwrite: bool = False) -> dict:
    """Creates or overwrites a named checkpoint save slot for the user's active character."""
    cleaned_slot = (slot_name or "").strip()
    if not cleaned_slot or len(cleaned_slot) > MAX_SAVE_SLOT_NAME_LEN:
        raise ValueError(f"Save slot name must be between 1 and {MAX_SAVE_SLOT_NAME_LEN} characters.")
    if is_autosave_slot_name(cleaned_slot):
        raise ValueError("Save slot names cannot start with the reserved 'autosave:' prefix.")
    if not _SAVE_SLOT_NAME_RE.match(cleaned_slot):
        raise ValueError("Slot name contains invalid characters. Use letters, numbers, spaces, hyphens, or underscores.")

    with UnitOfWork() as conn:
        char = db.get_character(user_id)
        if not char:
            raise ValueError("You don't have an active character. Create one with `/character create` first.")
        char_id = char["id"]

        session_id = db.get_active_session_id_for_user(user_id)
        if not session_id:
            raise ValueError("You are not currently in an active adventure to save.")

        existing = conn.execute(
            "SELECT id, slot_name FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
            (char_id, cleaned_slot),
        ).fetchone()

        if existing and not overwrite:
            return {
                "status": "exists",
                "slot_name": existing["slot_name"],
                "message": f"Save slot **{existing['slot_name']}** already exists. Overwrite?",
            }

        total_manual_saves = conn.execute(
            "SELECT COUNT(*) as cnt FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) NOT LIKE 'autosave:%'",
            (char_id,),
        ).fetchone()["cnt"]
        if not existing and total_manual_saves >= MAX_SAVE_SLOTS_PER_CHAR:
            raise ValueError(f"Maximum save slots reached ({MAX_SAVE_SLOTS_PER_CHAR} slots per character). Delete an older save first.")

        snapshot, sess_dict = _build_session_snapshot_in_conn(conn, user_id, char, int(session_id), mutate_anomaly_profile=True)
        snapshot_json = json.dumps(snapshot, default=_json_dataclass_default)

        scenario = sess_dict.get("scenario", "fantasy")
        scene_title = sess_dict.get("scene_title") or "Adventure Continues"
        narrative_snippet = truncate_display_text(sess_dict.get("narrative") or "", DISPLAY_DESC_MAX_LEN)
        current_location = sess_dict.get("current_location") or ""
        realm_name, show_realm_badge = _compute_save_realm_meta_from_snapshot(snapshot)
        show_badge_int = 1 if show_realm_badge else 0
        now = time.time()

        if existing:
            conn.execute(
                """UPDATE adventure_saves
                   SET slot_name = ?, scenario = ?, scene_title = ?, narrative_snippet = ?,
                       current_location = ?, saved_at = ?, realm_name = ?, show_realm_badge = ?, snapshot_data = ?
                   WHERE id = ?""",
                (cleaned_slot, scenario, scene_title, narrative_snippet, current_location, now, realm_name, show_badge_int, snapshot_json, existing["id"]),
            )
            save_id = existing["id"]
        else:
            cur = conn.execute(
                """INSERT INTO adventure_saves (user_id, character_id, slot_name, scenario, scene_title,
                                               narrative_snippet, current_location, saved_at, realm_name, show_realm_badge, snapshot_data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, char_id, cleaned_slot, scenario, scene_title, narrative_snippet, current_location, now, realm_name, show_badge_int, snapshot_json),
            )
            save_id = cur.lastrowid

    return {
        "status": "saved",
        "save_id": save_id,
        "slot_name": cleaned_slot,
        "is_autosave": False,
        "autosave_trigger": None,
        "scenario": scenario,
        "scene_title": scene_title,
        "narrative_snippet": narrative_snippet,
        "current_location": current_location,
        "realm_name": realm_name,
        "show_realm_badge": bool(show_realm_badge),
        "saved_at": now,
    }


def save_auto_checkpoint(
    user_id: int,
    trigger: str,
    label: str = "",
    *,
    session_id: int | None = None,
    turn_count: int | None = None,
) -> dict | None:
    """Creates or refreshes a rolling `autosave:<trigger>_t<turn>` checkpoint inside a single UoW, keeping at most `MAX_AUTOSAVE_SLOTS_PER_CHAR` newest autosaves per character."""
    clean_trigger = re.sub(r"[^a-z0-9_]+", "_", str(trigger or "milestone").strip().lower()).strip("_") or "milestone"
    clean_label = str(label or "").strip()[:120]

    with UnitOfWork() as conn:
        eff_sid = int(session_id) if session_id else db.get_active_session_id_for_user(user_id)
        if not eff_sid:
            return None
        sess_row = conn.execute("SELECT * FROM sessions WHERE id = ?", (eff_sid,)).fetchone()
        if not sess_row or sess_row["status"] != "active":
            return None
        char = db.get_character(user_id, session_id=eff_sid, include_overrides=False)
        if not char:
            sess_cid = dict(sess_row).get("character_id")
            if sess_cid is not None:
                cand = db.get_character_by_id(int(sess_cid))
                eff_uid = int(db.resolve_canonical_user_id(user_id) or user_id)
                if cand and int(cand.get("user_id") or 0) in (int(user_id), eff_uid):
                    char = cand
        if not char:
            cand = db.get_character(user_id, include_overrides=False)
            if cand and (
                session_id is None
                or (
                    cand.get("active_session_id") in (None, eff_sid)
                    and str(cand.get("scenario") or "").strip().lower()
                    == str(sess_row["scenario"] or "").strip().lower()
                )
            ):
                char = cand
        if not char:
            return None
        char_id = int(char["id"])
        eff_turn = int(turn_count) if turn_count is not None else int(sess_row["turn_count"] or 0)

        max_trigger_len = MAX_SAVE_SLOT_NAME_LEN - len(AUTOSAVE_SLOT_PREFIX) - len(f"_t{eff_turn}")
        bounded_trigger = clean_trigger[: max(1, max_trigger_len)].strip("_") or "m"
        slot_name = f"{AUTOSAVE_SLOT_PREFIX}{bounded_trigger}_t{eff_turn}"

        snapshot, sess_dict = _build_session_snapshot_in_conn(
            conn,
            user_id,
            char,
            eff_sid,
            mutate_anomaly_profile=True,
            preloaded_session_row=sess_row,
        )
        snapshot["auto_checkpoint_trigger"] = clean_trigger
        if clean_label:
            snapshot["auto_checkpoint_label"] = clean_label
        snapshot_json = json.dumps(snapshot, default=_json_dataclass_default)

        scenario = sess_dict.get("scenario", "fantasy")
        scene_title = sess_dict.get("scene_title") or "Adventure Continues"
        narrative_snippet = truncate_display_text(sess_dict.get("narrative") or "", DISPLAY_DESC_MAX_LEN)
        current_location = sess_dict.get("current_location") or ""
        realm_name, show_realm_badge = _compute_save_realm_meta_from_snapshot(snapshot)
        show_badge_int = 1 if show_realm_badge else 0
        now = time.time()

        existing = conn.execute(
            "SELECT id FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
            (char_id, slot_name),
        ).fetchone()
        if existing:
            conn.execute(
                """UPDATE adventure_saves
                   SET user_id = ?, slot_name = ?, scenario = ?, scene_title = ?, narrative_snippet = ?,
                       current_location = ?, saved_at = ?, realm_name = ?, show_realm_badge = ?, snapshot_data = ?
                   WHERE id = ?""",
                (user_id, slot_name, scenario, scene_title, narrative_snippet, current_location, now, realm_name, show_badge_int, snapshot_json, existing["id"]),
            )
            save_id = int(existing["id"])
        else:
            cur = conn.execute(
                """INSERT INTO adventure_saves (user_id, character_id, slot_name, scenario, scene_title,
                                               narrative_snippet, current_location, saved_at, realm_name, show_realm_badge, snapshot_data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, char_id, slot_name, scenario, scene_title, narrative_snippet, current_location, now, realm_name, show_badge_int, snapshot_json),
            )
            save_id = int(cur.lastrowid)

        # Rolling FIFO ring prune: retain newest MAX_AUTOSAVE_SLOTS_PER_CHAR autosaves only.
        auto_rows = conn.execute(
            """SELECT id FROM adventure_saves
               WHERE character_id = ? AND LOWER(slot_name) LIKE 'autosave:%'
               ORDER BY saved_at DESC, id DESC""",
            (char_id,),
        ).fetchall()
        if len(auto_rows) > MAX_AUTOSAVE_SLOTS_PER_CHAR:
            stale_ids = [int(r["id"]) for r in auto_rows[MAX_AUTOSAVE_SLOTS_PER_CHAR:]]
            if stale_ids:
                placeholders = ",".join("?" * len(stale_ids))
                conn.execute(f"DELETE FROM adventure_saves WHERE id IN ({placeholders})", stale_ids)

    return {
        "status": "saved",
        "save_id": save_id,
        "slot_name": slot_name,
        "is_autosave": True,
        "autosave_trigger": clean_trigger,
        "autosave_label": clean_label,
        "turn_count": eff_turn,
        "scenario": scenario,
        "scene_title": scene_title,
        "narrative_snippet": narrative_snippet,
        "current_location": current_location,
        "realm_name": realm_name,
        "show_realm_badge": bool(show_realm_badge),
        "saved_at": now,
    }

def load_adventure_slot(user_id: int, slot_name: str) -> dict:
    """Restores an adventure save slot into a fresh active session for the character."""
    from mechanics.world.calendar import normalize_season_length
    with UnitOfWork() as conn:
        char = db.get_character(user_id)
        if not char:
            raise ValueError("You don't have an active character. Create one with `/character create` first.")
        char_id = char["id"]

        row = conn.execute(
            "SELECT * FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
            (char_id, (slot_name or "").strip())
        ).fetchone()

        if not row:
            raise ValueError(f"No save slot found named '{slot_name}'. Use `/adventure saves` to view available saves.")

        snapshot = json.loads(row["snapshot_data"])
        sess_dict = snapshot["session"]
        child_data = snapshot.get("child_tables", {})
        char_state = snapshot.get("character_state", {})
        saved_inv = snapshot.get("inventory", [])

        # If user has an active session in progress, retire it
        active_sess_id = char.get("active_session_id")
        if active_sess_id:
            conn.execute("UPDATE sessions SET status='finished', updated_at=? WHERE id=?", (time.time(), active_sess_id))
            conn.execute("UPDATE characters SET active_session_id=NULL WHERE id=?", (char_id,))

        # Restore session with fresh ID, timestamp, and active status
        now = time.time()
        sess_data = dict(sess_dict)
        sess_data.pop("id", None)
        for _legacy_col in (
            "mode",
            "capacity",
            "turn_order",
            "current_turn_index",
            "pending_picks_json",
            "invite_code",
            "is_public",
        ):
            sess_data.pop(_legacy_col, None)
        old_session_id = sess_dict.get("id")
        if sess_data.get("world_seed") is None and old_session_id is not None:
            try:
                old_sid_int = int(old_session_id)
                if old_sid_int > 0:
                    sess_data["world_seed"] = old_sid_int
            except (TypeError, ValueError):
                pass
        sess_data["character_id"] = char_id
        sess_data.setdefault("schema_epoch", 1)
        if "turn_count" not in sess_data or sess_data.get("turn_count") is None:
            raw_hist = sess_data.get("history_json") or "[]"
            try:
                hist_obj = json.loads(raw_hist) if isinstance(raw_hist, str) else list(raw_hist)
                if isinstance(hist_obj, list):
                    action_turns = [h for h in hist_obj if not (isinstance(h, dict) and h.get("type") == "scene")]
                    sess_data["turn_count"] = len(action_turns)
                else:
                    sess_data["turn_count"] = 0
            except (json.JSONDecodeError, TypeError, ValueError):
                sess_data["turn_count"] = 0
        sess_data.setdefault("last_digested_turn", 0)
        sess_data["status"] = "active"
        sess_data["created_at"] = now
        sess_data["updated_at"] = now

        # Sanitize mid-combat ephemeral constructs and summons on load
        try:
            curr_npcs_raw = sess_data.get("current_npcs_json") or "[]"
            curr_npcs_list = json.loads(curr_npcs_raw) if isinstance(curr_npcs_raw, str) else list(curr_npcs_raw or [])
            cleaned_npcs = [
                n for n in curr_npcs_list
                if not (isinstance(n, dict) and (n.get("is_summon") or n.get("is_autonomous_construct")))
            ]
            sess_data["current_npcs_json"] = json.dumps(cleaned_npcs)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

        # Preserve origin session provenance for folklore codex turn-gating and strip legacy anomaly JSON keys
        from ..dossiers import SESSION_ANOMALY_KEY_TO_RECORD_TYPE, sync_session_anomaly_records_from_extra

        old_session_id = sess_dict.get("id")
        has_rel_anom = bool(child_data.get("session_anomaly_records"))
        raw_extra = sess_data.get("extra_json")
        if isinstance(raw_extra, str):
            try:
                ex_obj = json.loads(raw_extra) if raw_extra.strip() else {}
            except (json.JSONDecodeError, TypeError, ValueError):
                ex_obj = {}
        elif isinstance(raw_extra, dict):
            ex_obj = dict(raw_extra)
        else:
            ex_obj = {}
        if not isinstance(ex_obj, dict):
            ex_obj = {}

        is_imported_bundle = bool(ex_obj.pop("_imported_bundle", False))
        if old_session_id is not None and not is_imported_bundle:
            try:
                old_sid_int = int(old_session_id)
                origin_ids: list[int] = []
                for _osid in (ex_obj.get("_origin_session_ids") or []):
                    try:
                        _iv = int(_osid)
                        if _iv not in origin_ids:
                            origin_ids.append(_iv)
                    except (TypeError, ValueError):
                        pass
                if old_sid_int not in origin_ids:
                    origin_ids.append(old_sid_int)
                ex_obj["_origin_session_ids"] = origin_ids
            except (TypeError, ValueError):
                pass

        legacy_anom_patch: dict[str, list] = {}
        for anom_key in SESSION_ANOMALY_KEY_TO_RECORD_TYPE:
            popped_val = ex_obj.pop(anom_key, None) if anom_key in ex_obj else None
            if not has_rel_anom:
                cand_val = popped_val if isinstance(popped_val, list) and popped_val else sess_dict.get(anom_key)
                if isinstance(cand_val, list) and cand_val:
                    legacy_anom_patch[anom_key] = cand_val
        raw_fs_map = ex_obj.get("_bestiary_first_sightings")
        if isinstance(raw_fs_map, dict) and raw_fs_map:
            old_host_uid = sess_dict.get("host_user_id")
            remapped_fs: dict[str, Any] = {}
            for fs_k, fs_v in raw_fs_map.items():
                key_str = str(fs_k or "")
                if ":" in key_str:
                    prefix_uid, sp_suffix = key_str.split(":", 1)
                    if is_imported_bundle or (old_host_uid is not None and prefix_uid == str(old_host_uid)):
                        remapped_fs[f"{user_id}:{sp_suffix}"] = fs_v
                    else:
                        remapped_fs[key_str] = fs_v
                else:
                    remapped_fs[key_str] = fs_v
            ex_obj["_bestiary_first_sightings"] = remapped_fs
        sess_data["extra_json"] = ex_obj

        legacy_phys_patch: dict | None = None
        raw_phys = sess_data.get("physical_state_json")
        if raw_phys:
            try:
                p_obj = json.loads(raw_phys) if isinstance(raw_phys, str) else dict(raw_phys)
                if isinstance(p_obj, dict) and isinstance(p_obj.get("actors"), dict) and p_obj["actors"]:
                    from .sessions_repo import extract_scene_meta_from_physical_state as _extract_sm_save
                    legacy_phys_patch = dict(p_obj)
                    clean_room_meta = _extract_sm_save(p_obj)
                    sess_data["physical_state_json"] = json.dumps(clean_room_meta) if clean_room_meta else "{}"
            except (json.JSONDecodeError, TypeError, ValueError):
                legacy_phys_patch = None

        # Filter strictly to columns present in live sessions table
        valid_session_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        sess_data.setdefault("combat_threat_ledger_json", "{}")
        sess_data.setdefault("combat_boss_telegraph_json", "{}")
        sess_data.setdefault("show_enemy_hp", 1)
        sess_data.setdefault("show_enemy_intent", 1)
        sess_data.setdefault("show_social_meter", 0)
        if "current_day" in sess_data:
            sess_data["current_day"] = _clamp_loaded_int(
                sess_data.get("current_day"), min_val=1, max_val=_MAX_IMPORT_DAYS, fallback=1
            )
        sess_data["season_length"] = normalize_season_length(sess_data.get("season_length"))
        raw_cal_load = (
            sess_data.get("calendar_state_json")
            if sess_data.get("calendar_state_json") is not None
            else sess_data.pop("calendar_state", None)
        )
        raw_cal_load = _stamp_birthday_seed_if_missing(raw_cal_load, sess_dict.get("id"))
        sanitized_cal_load = _sanitize_calendar_state_json(raw_cal_load)
        sess_data["calendar_state_json"] = _remap_calendar_state_actor_keys(
            sanitized_cal_load,
            old_char_id=sess_dict.get("character_id"),
            new_char_id=char_id,
            old_user_id=sess_dict.get("host_user_id"),
            new_user_id=user_id,
            is_imported=is_imported_bundle,
            is_solo=True,
        )
        raw_load_verb = sess_data.get("verbosity")
        sess_data["narrative_pacing"] = normalize_narrative_pacing(
            sess_data.get("narrative_pacing"), verbosity=raw_load_verb
        )
        sess_data["verbosity"] = normalize_narration_style(raw_load_verb)
        sess_data["dialogue_mode"] = normalize_dialogue_mode(sess_data.get("dialogue_mode"))
        sess_data["protagonist_voice"] = normalize_protagonist_voice(sess_data.get("protagonist_voice"))
        sess_data = {k: v for k, v in sess_data.items() if k in valid_session_cols}

        # Make sure any dict/list fields are serialized
        for k, v in sess_data.items():
            if isinstance(v, (dict, list)):
                sess_data[k] = json.dumps(v)

        cols = list(sess_data.keys())
        placeholders = ",".join("?" * len(cols))
        col_str = ",".join(cols)
        cur = conn.execute(f"INSERT INTO sessions ({col_str}) VALUES ({placeholders})", list(sess_data.values()))
        new_session_id = cur.lastrowid

        # Restore session child tables in declarative registry load_tier order
        load_specs = get_load_specs()
        load_ctx: dict[str, Any] = {
            "conn": conn,
            "user_id": user_id,
            "char_id": char_id,
            "old_session_id": sess_dict.get("id"),
            "new_session_id": new_session_id,
            "old_host_char_id": sess_dict.get("character_id"),
            "sess_dict": sess_dict,
            "child_data": child_data,
            "id_maps": {
                "households": {},
                "contacts": {},
                "commitments_ledger": {},
                "session_clues": {},
            },
            "household_surname_map": {},
            "inv_id_map": {},
        }

        table_cols_cache: dict[str, set[str]] = {}

        def _valid_cols(t_name: str) -> set[str]:
            if t_name not in table_cols_cache:
                table_cols_cache[t_name] = {
                    r["name"] for r in conn.execute(f"PRAGMA table_info({t_name})").fetchall()
                }
            return table_cols_cache[t_name]

        old_session_id = load_ctx["old_session_id"]
        for spec in load_specs:
            rows = child_data.get(spec.name, [])
            if not rows:
                continue
            t_valid = _valid_cols(spec.name)
            if not t_valid:
                continue
            row_hook = _ROW_TRANSFORM_HOOKS.get(spec.row_transform_hook) if spec.row_transform_hook else None
            for r in rows:
                orig_id = r.get(spec.orig_id_alias) if spec.orig_id_alias else None
                if orig_id is None and spec.name == "session_clues":
                    orig_id = r.get("id")
                row_dict = {k: v for k, v in dict(r).items() if not str(k).startswith("_orig_")}
                row_dict["session_id"] = new_session_id
                if spec.char_id_policy != "none":
                    _apply_char_id_policy(row_dict, spec.char_id_policy, load_ctx)
                if old_session_id and spec.session_key_cols:
                    for key_col in spec.session_key_cols:
                        key_val = row_dict.get(key_col, "")
                        if key_val:
                            row_dict[key_col] = _rewrite_session_key_id(key_val, old_session_id, new_session_id)
                if row_hook is not None:
                    row_dict = row_hook(row_dict, load_ctx)
                if spec.name == "world_nodes":
                    if row_dict.get("space_role") is None or not str(row_dict.get("space_role")).strip():
                        row_dict["space_role"] = "room"
                    if row_dict.get("created_turn") is None:
                        row_dict["created_turn"] = 0
                row_dict = {
                    k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                    for k, v in row_dict.items()
                    if k in t_valid and k != "id"
                }
                if not row_dict:
                    continue
                c_names = ",".join(row_dict.keys())
                qmarks = ",".join("?" * len(row_dict))
                cur = conn.execute(
                    f"INSERT OR IGNORE INTO {spec.name} ({c_names}) VALUES ({qmarks})",
                    list(row_dict.values()),
                )
                if spec.orig_id_alias or spec.name == "households":
                    inserted_id = int(cur.lastrowid or 0) if cur.rowcount else 0
                    _record_loaded_row_identity(spec, row_dict, orig_id, inserted_id, load_ctx)

        # Backfill normalized session_anomaly_records when loading a pre-v45 save slot
        if legacy_anom_patch and not child_data.get("session_anomaly_records"):
            sync_session_anomaly_records_from_extra(new_session_id, legacy_anom_patch, conn=conn)

        # Backfill normalized actor_physical_states when loading a pre-v30 save slot
        if legacy_phys_patch and not child_data.get("actor_physical_states"):
            from mechanics.characters import physical_state as ps
            ps.sync_state_dict_to_db(new_session_id, legacy_phys_patch, conn=conn)

        # Backfill Migration 49 zone split & hidden folklore villages when loading a pre-v49 save slot
        try:
            from content import scenario_data as _save_sd
            _load_scen_row = conn.execute("SELECT scenario FROM sessions WHERE id = ?", (new_session_id,)).fetchone()
            _load_scen = str((_load_scen_row["scenario"] if _load_scen_row else "") or "")
            if (
                _save_sd.is_anomalous_incursions_scenario(_load_scen)
                or _save_sd.is_anomalous_high_school_scenario(_load_scen)
                or "urban_anomalies" in _load_scen.lower()
            ):
                _has_sanc = conn.execute(
                    "SELECT 1 FROM world_nodes WHERE session_id = ? AND node_id = 'zone_eastern_sanctuary' LIMIT 1",
                    (new_session_id,),
                ).fetchone()
                if not _has_sanc:
                    from mechanics.world.locations.spirit_realm.folklore_veil_lifecycle import backfill_zone_split_and_hidden_villages_v49
                    backfill_zone_split_and_hidden_villages_v49(conn, session_id=new_session_id)
        except (sqlite3.Error, TypeError, ValueError) as exc:
            _log.warning("Post-load v49 folklore zone backfill skipped for session %s: %s", new_session_id, exc)

        # Backfill Migration 50 contact dossier discoveries on pre-v50 save slots & sync kin/companion/romance exemptions
        try:
            from ..social.social_pacing import backfill_exempt_and_legacy_contact_discoveries
            _is_pre_v50_save = "contact_dossier_discoveries" not in child_data
            backfill_exempt_and_legacy_contact_discoveries(
                conn,
                session_id=new_session_id,
                is_legacy_migration=_is_pre_v50_save,
            )
        except (sqlite3.Error, TypeError, ValueError, json.JSONDecodeError) as exc:
            _log.warning("Post-load v50 contact discovery backfill skipped for session %s: %s", new_session_id, exc)

        # Backfill Migration 77 recursive room trees before v57 integrity backfill so pre-v77 save slots upgrade cleanly
        try:
            from ..core.migrations_backfills import migrate_recursive_room_trees_v77
            migrate_recursive_room_trees_v77(conn, session_id=new_session_id)
        except (sqlite3.Error, TypeError, ValueError, json.JSONDecodeError) as exc:
            _log.warning("Post-load v77 recursive room tree backfill skipped for session %s: %s", new_session_id, exc)

        # Backfill Migration 57 anomalous locations integrity on save load
        try:
            from mechanics.world.anomalies.sites.lifecycle import (
                backfill_anomalous_locations_integrity_v57,
                backfill_outlaw_faction_hqs_and_residences_v60,
            )
            backfill_anomalous_locations_integrity_v57(conn, session_id=new_session_id)
            backfill_outlaw_faction_hqs_and_residences_v60(conn, session_id=new_session_id)
        except (sqlite3.Error, TypeError, ValueError, json.JSONDecodeError) as exc:
            _log.warning("Post-load v57/v60 anomalous location backfill skipped for session %s: %s", new_session_id, exc)

        # Backfill Migration 65 edge sound_transmission / has_sightline when loading pre-v65 or partial save slots
        try:
            saved_edges = child_data.get("world_edges") or []
            edge_dicts = [e for e in saved_edges if isinstance(e, dict)]
            is_pre_v65_edges = bool(edge_dicts) and all(
                ("sound_transmission" not in e or "has_sightline" not in e)
                for e in edge_dicts
            )
            has_missing_or_empty_edge_prop = any(
                (
                    not str(e.get("sound_transmission") or "").strip()
                    or e.get("has_sightline") is None
                    or (isinstance(e.get("has_sightline"), str) and not e.get("has_sightline").strip())
                )
                for e in edge_dicts
            )
            if is_pre_v65_edges or has_missing_or_empty_edge_prop:
                from ..core.migrations_backfills import _migrate_world_edges_propagation_v65
                _migrate_world_edges_propagation_v65(
                    conn,
                    session_id=new_session_id,
                    only_null_or_empty=not is_pre_v65_edges,
                )
        except (sqlite3.Error, TypeError, ValueError) as exc:
            _log.warning("Post-load v65 edge propagation backfill skipped for session %s: %s", new_session_id, exc)

        # Backfill Migration 78 three-scenario room tree reconciliation strictly after v77/v57/v60/v65
        try:
            from ..core.migrations_backfills import reconcile_three_scenario_room_trees_v78
            reconcile_three_scenario_room_trees_v78(conn, session_id=new_session_id)
        except (sqlite3.Error, TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
            _log.warning("Post-load v78 room tree reconciliation skipped for session %s: %s", new_session_id, exc)

        # Run registered post-load hooks (FTS5 rebuild, ID remaps, relations materialization, properties)
        ran_post_hooks: set[str] = set()
        for spec in load_specs:
            if spec.post_load_hook and spec.post_load_hook not in ran_post_hooks:
                ran_post_hooks.add(spec.post_load_hook)
                _POST_LOAD_HOOKS[spec.post_load_hook](load_ctx)

        # Restore character inventory (including session-scoped quest items where character_id IS NULL)
        inv_valid = _valid_cols("inventory")
        conn.execute(
            "DELETE FROM inventory WHERE character_id = ? OR (character_id IS NULL AND user_id = ?)",
            (char_id, user_id),
        )
        inv_id_map = load_ctx["inv_id_map"]
        from ..core.migrations_backfills import _remap_and_deduplicate_inventory_rows
        from mechanics.characters.rosters.origin_mode import is_child_player_profile

        prepared_inv: list[dict[str, Any]] = []
        for item in saved_inv:
            item_dict = dict(item)
            item_dict["character_id"] = char_id
            item_dict["user_id"] = user_id
            linked_ckey = str(item_dict.get("linked_contract_key") or "").strip()
            if linked_ckey and old_session_id:
                linked_ckey = _rewrite_session_key_id(linked_ckey, old_session_id, new_session_id)
                item_dict["linked_contract_key"] = linked_ckey
                raw_eff = str(item_dict.get("effect") or "")
                if raw_eff.startswith("[GEAR_JSON]"):
                    try:
                        eff_meta = json.loads(raw_eff[len("[GEAR_JSON]"):].strip())
                        if isinstance(eff_meta, dict) and eff_meta.get("linked_contract_key"):
                            eff_meta["linked_contract_key"] = linked_ckey
                            item_dict["effect"] = "[GEAR_JSON]" + json.dumps(eff_meta, separators=(",", ":"))
                    except (json.JSONDecodeError, TypeError, ValueError):
                        pass
            raw_eff_dig = str(item_dict.get("effect") or "")
            if raw_eff_dig.startswith("[DIGITAL_JSON]") and new_session_id:
                try:
                    dig_meta = json.loads(raw_eff_dig[len("[DIGITAL_JSON]"):].strip())
                    if isinstance(dig_meta, dict) and dig_meta.get("session_id"):
                        dig_meta["session_id"] = int(new_session_id)
                        item_dict["effect"] = "[DIGITAL_JSON]" + json.dumps(dig_meta, separators=(",", ":"))
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass
            prepared_inv.append(item_dict)

        # Materialize & clamp procedural_spells collision-safely before writing inventory & characters
        proc_reid_map, materialized_procs = _materialize_imported_procedural_spells(
            conn,
            snapshot.get("procedural_spells"),
            prepared_inv,
        )
        _apply_proc_reid_to_inventory(
            prepared_inv,
            reid_map=proc_reid_map,
            proc_map=materialized_procs,
        )
        char_state = dict(char_state)
        _sanitize_and_remap_char_spell_state(
            char_state,
            reid_map=proc_reid_map,
            proc_map=materialized_procs,
        )

        restored_scen = str(sess_data.get("scenario") or char.get("scenario") or "fantasy")
        restored_gender = str(char.get("gender") or "")
        sess_for_child = dict(sess_data)
        if isinstance(ex_obj, dict):
            for ek, ev in ex_obj.items():
                sess_for_child.setdefault(ek, ev)
        restored_is_child = is_child_player_profile(sess_for_child, char)

        remapped_inv = _remap_and_deduplicate_inventory_rows(
            prepared_inv,
            lambda _row: (restored_scen, restored_gender, restored_is_child),
        )
        for entry in remapped_inv:
            item_dict = dict(entry["row"])
            item_dict["equipped"] = entry["new_equipped"]
            item_dict["slot"] = entry["new_slot"]
            if entry["effect_changed"]:
                item_dict["effect"] = entry["new_effect"]
            linked_ckey = str(item_dict.get("linked_contract_key") or "").strip()
            orig_inv_id = item_dict.pop("_orig_inventory_id", None)
            item_dict = {
                k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                for k, v in item_dict.items()
                if k in inv_valid and k != "id"
            }
            if not item_dict:
                continue
            c_names = ",".join(item_dict.keys())
            qmarks = ",".join("?" * len(item_dict))
            cur_inv = conn.execute(f"INSERT INTO inventory ({c_names}) VALUES ({qmarks})", list(item_dict.values()))
            if orig_inv_id is not None and cur_inv.lastrowid:
                try:
                    inv_id_map[int(orig_inv_id)] = int(cur_inv.lastrowid)
                except (TypeError, ValueError):
                    pass
            if linked_ckey and cur_inv.lastrowid:
                try:
                    conn.execute(
                        "UPDATE session_entity_contracts SET bound_gear_item_id = ? WHERE session_id = ? AND contract_key = ?",
                        (int(cur_inv.lastrowid), new_session_id, linked_ckey),
                    )
                except sqlite3.Error as exc:
                    _log.warning(
                        "Post-load bound_gear_item_id link failed for session %s contract %s: %s",
                        new_session_id,
                        linked_ckey,
                        exc,
                    )

        # Run registered post-inventory hooks (MacGuffin inventory_id & epistemic proof_artifact_ref remaps)
        ran_post_inv_hooks: set[str] = set()
        for spec in load_specs:
            if spec.post_inventory_hook and spec.post_inventory_hook not in ran_post_inv_hooks:
                ran_post_inv_hooks.add(spec.post_inventory_hook)
                _POST_INVENTORY_HOOKS[spec.post_inventory_hook](load_ctx)

        # Restore character vitals, 3-axis resonance, spell progress, and link active_session_id
        raw_status = char_state.get("status_effects", "[]")
        status_effects_val = json.dumps(raw_status) if isinstance(raw_status, (list, dict)) else str(raw_status or "[]")
        if isinstance(raw_status, list):
            parsed_status_effects = list(raw_status)
        elif isinstance(raw_status, dict):
            parsed_status_effects = [raw_status]
        else:
            try:
                _parsed_se = json.loads(status_effects_val)
                parsed_status_effects = (
                    _parsed_se if isinstance(_parsed_se, list) else ([_parsed_se] if _parsed_se else [])
                )
            except (json.JSONDecodeError, TypeError, ValueError):
                parsed_status_effects = []
        restored_attr = char_state.get("attribute")
        restored_arch = char_state.get("combat_archetype")
        restored_med = char_state.get("ability_medium")
        raw_prog = char_state["skill_progress"] if "skill_progress" in char_state else char.get("skill_progress", "{}")
        live_raw_prog = char.get("skill_progress", "{}")
        try:
            loaded_prog_dict = json.loads(raw_prog) if isinstance(raw_prog, str) and raw_prog.strip() else (dict(raw_prog) if isinstance(raw_prog, dict) else {})
        except (json.JSONDecodeError, TypeError, ValueError):
            loaded_prog_dict = {}
        try:
            live_prog_dict = json.loads(live_raw_prog) if isinstance(live_raw_prog, str) and live_raw_prog.strip() else (dict(live_raw_prog) if isinstance(live_raw_prog, dict) else {})
        except (json.JSONDecodeError, TypeError, ValueError):
            live_prog_dict = {}
        if isinstance(loaded_prog_dict, dict) and isinstance(live_prog_dict, dict):
            live_respec = int(live_prog_dict.get("respec_count") or 0)
            loaded_respec = int(loaded_prog_dict.get("respec_count") or 0)
            if live_respec > loaded_respec:
                loaded_prog_dict["respec_count"] = live_respec
            prog_val = json.dumps(loaded_prog_dict)
        else:
            prog_val = json.dumps(raw_prog) if isinstance(raw_prog, (list, dict)) else str(raw_prog or "{}")
        raw_spells = char_state["learned_spells"] if "learned_spells" in char_state else char.get("learned_spells", "[]")
        spells_val = json.dumps(raw_spells) if isinstance(raw_spells, (list, dict)) else str(raw_spells or "[]")
        max_hp_cap = _clamp_loaded_int(char.get("max_hp"), min_val=1, max_val=_MAX_IMPORT_VITAL, fallback=100)
        max_mp_cap = _clamp_loaded_int(char.get("max_mp"), min_val=0, max_val=_MAX_IMPORT_VITAL, fallback=0)
        equipped_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM inventory WHERE character_id = ? AND equipped = 1",
                (char_id,),
            ).fetchall()
        ]
        from mechanics.combat.attributes import compute_actor_effective_caps
        char_for_caps = {
            **dict(char),
            "max_hp": max_hp_cap,
            "max_mp": max_mp_cap,
            "status_effects": parsed_status_effects,
            "attribute": restored_attr,
            "combat_archetype": restored_arch,
            "ability_medium": restored_med,
            "skill_progress": prog_val,
            "learned_spells": spells_val,
            "scenario": restored_scen,
        }
        eff_hp_cap, eff_mp_cap = compute_actor_effective_caps(
            char_for_caps,
            equipped_rows,
            scenario=str(restored_scen or ""),
            session_id=new_session_id,
        )
        safe_hp = _clamp_loaded_int(
            char_state.get("hp"),
            min_val=0,
            max_val=max(max_hp_cap, eff_hp_cap),
            fallback=max_hp_cap,
        )
        safe_mp = _clamp_loaded_int(
            char_state.get("mp"),
            min_val=0,
            max_val=max(max_mp_cap, eff_mp_cap),
            fallback=max_mp_cap,
        )
        safe_temp_hp = _clamp_loaded_int(
            char_state.get("temp_hp"),
            min_val=0,
            max_val=_MAX_IMPORT_VITAL,
            fallback=0,
        )
        safe_gold = _clamp_loaded_int(
            char_state.get("gold"),
            min_val=0,
            max_val=_MAX_IMPORT_GOLD,
            fallback=int(char.get("gold") or 0),
        )
        safe_days = _clamp_loaded_int(char_state.get("days_adventured"), min_val=1, max_val=_MAX_IMPORT_DAYS, fallback=1)
        safe_rank = _clamp_loaded_int(char_state.get("faction_rank"), min_val=0, max_val=_MAX_IMPORT_FACTION_RANK, fallback=0)
        conn.execute(
            """UPDATE characters
               SET hp = ?, mp = ?, temp_hp = ?, gold = ?, status_effects = ?, days_adventured = ?,
                   attribute = ?, combat_archetype = ?, ability_medium = ?,
                   skill_progress = ?, learned_spells = ?, active_session_id = ?,
                   joined_faction_id = ?, faction_rank = ?, faction_title = ?
               WHERE id = ?""",
            (
                safe_hp,
                safe_mp,
                safe_temp_hp,
                safe_gold,
                status_effects_val,
                safe_days,
                restored_attr,
                restored_arch,
                restored_med,
                prog_val,
                spells_val,
                new_session_id,
                char_state.get("joined_faction_id", ""),
                safe_rank,
                char_state.get("faction_title", ""),
                char_id,
            )
        )

        try:
            with savepoint(conn, "sp_load_heal_1"):
                from content.scenario_data import is_anomalous_incursions_scenario
                if is_anomalous_incursions_scenario(sess_data.get("scenario", "")):
                    from mechanics.items.anomalous_gear import sync_equipped_anomalous_spells
                    sync_equipped_anomalous_spells(user_id)
        except Exception as exc:
            _log.warning("Post-load anomalous gear sync failed for session %s: %s", new_session_id, exc)

        try:
            with savepoint(conn, "sp_load_heal_2"):
                from mechanics.world.locations import _heal_agency_residence_and_entrances
                _heal_agency_residence_and_entrances(new_session_id, sess_data.get("scenario", ""))
        except Exception as exc:
            _log.warning("Post-load agency residence heal failed for session %s: %s", new_session_id, exc)

        try:
            with savepoint(conn, "sp_load_heal_3"):
                import game_engine
                game_engine.heal_session_quests_on_load(new_session_id)
        except Exception as exc:
            _log.warning("Post-load quest heal failed for session %s: %s", new_session_id, exc)
        try:
            with savepoint(conn, "sp_load_upgrade_arrival"):
                from ..core.migrations_backfills import _migrate_upgrade_legacy_arrival_triggers_v70
                _migrate_upgrade_legacy_arrival_triggers_v70(conn, session_id=new_session_id)
        except Exception as exc:
            _log.warning("Post-load legacy arrival upgrade failed for session %s: %s", new_session_id, exc)
        try:
            with savepoint(conn, "sp_load_realm_wrap"):
                from mechanics.world.locations.realms import ensure_default_realm_wrapper
                _loaded_scen = str((sess_dict or {}).get("scenario") or (dict(row).get("scenario") if row else "") or "fantasy")
                ensure_default_realm_wrapper(new_session_id, _loaded_scen, conn=conn)
        except Exception as exc:
            _log.warning("Post-load realm wrapper failed for session %s: %s", new_session_id, exc)
        try:
            with savepoint(conn, "sp_load_spirit_realm_v64"):
                from mechanics.world.locations.spirit_realm.folklore_spirit_realm_lifecycle import backfill_folklore_spirit_realm_v64
                origin_ids = (ex_obj.get("_origin_session_ids") if isinstance(ex_obj, dict) else None) or []
                naming_seed_sid = int(origin_ids[0]) if origin_ids else (int(old_session_id) if old_session_id else None)
                backfill_folklore_spirit_realm_v64(
                    conn,
                    session_id=new_session_id,
                    naming_seed_session_id=naming_seed_sid,
                )
        except Exception as exc:
            _log.warning("Post-load Spirit Realm v64 backfill failed for session %s: %s", new_session_id, exc)

    return db.get_session(new_session_id)


def _compute_save_realm_meta_from_snapshot(snap: Any) -> tuple[str, bool]:
    """Computes (realm_name, show_realm_badge) from an adventure save snapshot dict."""
    realm_name = ""
    show_badge = False
    if not isinstance(snap, dict):
        return realm_name, show_badge
    try:
        child_tables = snap.get("child_tables") or {}
        w_nodes = child_tables.get("world_nodes") or []
        sess_meta = snap.get("session") or {}
        curr_nid = str(sess_meta.get("current_node_id") or "").strip()
        if isinstance(w_nodes, list) and w_nodes:
            from mechanics.world.locations.realms import get_node_realm_id_in_memory, get_realm_rules
            n_map = {str(n["node_id"]): n for n in w_nodes if isinstance(n, dict) and n.get("node_id")}
            vis_realms = [
                n for n in n_map.values()
                if str(n.get("node_type") or "").upper() == "REALM"
                and not get_realm_rules(n).get("is_hidden")
            ]
            curr_rid = get_node_realm_id_in_memory(curr_nid, n_map) if curr_nid else ""
            curr_r = n_map.get(curr_rid)
            if curr_r:
                realm_name = str(curr_r.get("name") or "")
                r_rules = get_realm_rules(curr_r)
                show_badge = bool(len(vis_realms) >= 2 or not r_rules.get("is_primary_realm", True))
            elif len(vis_realms) >= 2:
                show_badge = True
                prim = next((r for r in vis_realms if get_realm_rules(r).get("is_primary_realm")), vis_realms[0])
                realm_name = str(prim.get("name") or "")
    except (NameError, UnboundLocalError, ImportError):
        raise
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        _log.warning("Save realm meta extraction failed: %s", exc)
    return realm_name, show_badge


def _format_clock_24h(raw_minute: Any) -> str:
    try:
        m = int(480 if raw_minute is None else raw_minute)
    except (TypeError, ValueError):
        m = 480
    m = m % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _extract_active_quest_title(raw_quests: Any) -> str:
    quests_list = raw_quests
    if isinstance(raw_quests, str):
        try:
            quests_list = json.loads(raw_quests)
        except (json.JSONDecodeError, TypeError, ValueError):
            quests_list = []
    if not isinstance(quests_list, list):
        return ""
    fallback_title = ""
    for q in quests_list:
        if not isinstance(q, dict):
            continue
        status_low = str(q.get("status") or "").strip().lower()
        title = str(q.get("title") or "").strip()
        if status_low == "active" and title:
            if int(q.get("is_story_quest") or 0) == 1:
                return title
            if not fallback_title:
                fallback_title = title
    return fallback_title


def _extract_save_realm_meta(row_dict: dict[str, Any], conn: Any = None) -> dict[str, Any]:
    """Populates realm_name & show_realm_badge from columns, falling back to snapshot_data only for legacy NULL rows."""
    raw_snap = row_dict.pop("snapshot_data", None)
    if row_dict.get("realm_name") is None:
        if raw_snap is None and conn is not None and row_dict.get("id"):
            s_row = conn.execute(
                "SELECT snapshot_data FROM adventure_saves WHERE id = ?",
                (row_dict["id"],),
            ).fetchone()
            raw_snap = s_row["snapshot_data"] if s_row else None
        if raw_snap:
            try:
                snap = json.loads(raw_snap) if isinstance(raw_snap, str) else raw_snap
                r_name, show_b = _compute_save_realm_meta_from_snapshot(snap)
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                _log.warning("Legacy save snapshot_data parse failed for save %s: %s", row_dict.get("id"), exc)
                r_name, show_b = "", False
        else:
            r_name, show_b = "", False
        row_dict["realm_name"] = r_name
        row_dict["show_realm_badge"] = bool(show_b)
    else:
        row_dict["realm_name"] = str(row_dict.get("realm_name") or "")
        row_dict["show_realm_badge"] = bool(row_dict.get("show_realm_badge"))
    return row_dict


def _bounded_cal_int(val: Any, lo: int, hi: int) -> int | None:
    """Coerce a numeric JSON field into `[lo, hi]`, returning `None` on bool, NaN/Inf, or overflow."""
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, float) and not math.isfinite(val):
        return None
    try:
        parsed = int(val)
    except (TypeError, ValueError, OverflowError):
        return None
    return max(lo, min(hi, parsed))


def _stamp_birthday_seed_if_missing(raw_val: Any, fallback_session_id: Any) -> Any:
    """Persist original session ID as immutable `birthday_seed` across save/load/export/import."""
    from mechanics.world.calendar import parse_calendar_state
    parsed = parse_calendar_state(raw_val)
    if _bounded_cal_int(parsed.get("birthday_seed"), 1, 2_147_483_647) is not None:
        return parsed if isinstance(raw_val, dict) else raw_val
    seed_val = _bounded_cal_int(fallback_session_id, 1, 2_147_483_647)
    if seed_val is None:
        return raw_val
    parsed["birthday_seed"] = seed_val
    return parsed


def _sanitize_calendar_state_json(raw_val: Any) -> str:
    """Normalize untrusted or legacy calendar state data into a validated JSON dict string."""
    from mechanics.world.calendar import (
        SEASONS,
        WEATHER_ARCHETYPES,
        WEATHER_PERIODS,
        normalize_seasonal_intensity,
        parse_calendar_state,
    )
    parsed = parse_calendar_state(raw_val)
    clean: dict[str, Any] = {}
    anchor = parsed.get("anchor")
    if isinstance(anchor, dict):
        a_day = _bounded_cal_int(anchor.get("anchor_day", 1), 1, _MAX_IMPORT_DAYS)
        a_year = _bounded_cal_int(anchor.get("year", 1), 1, 9999)
        a_sidx = _bounded_cal_int(anchor.get("season_index", 0), 0, 3)
        a_dos = _bounded_cal_int(anchor.get("day_of_season", 1), 1, 28)
        if None not in (a_day, a_year, a_sidx, a_dos):
            clean["anchor"] = {
                "anchor_day": a_day,
                "year": a_year,
                "season_index": a_sidx,
                "day_of_season": a_dos,
            }
    bday_seed = _bounded_cal_int(parsed.get("birthday_seed"), 1, 2_147_483_647)
    if bday_seed is not None:
        clean["birthday_seed"] = bday_seed
    w_ov = parsed.get("weather_override")
    if isinstance(w_ov, str):
        w_type = w_ov.strip().lower()
        if w_type in WEATHER_ARCHETYPES:
            clean["weather_override"] = w_type
    elif isinstance(w_ov, dict):
        w_type = str(w_ov.get("archetype") or w_ov.get("type") or "").strip().lower()
        if w_type in WEATHER_ARCHETYPES:
            ov_entry: dict[str, Any] = {"archetype": w_type}
            if w_ov.get("expires_day") is not None:
                exp_day = _bounded_cal_int(w_ov.get("expires_day"), 1, _MAX_IMPORT_DAYS)
                if exp_day is not None:
                    ov_entry["expires_day"] = exp_day
            if w_ov.get("expires_period"):
                exp_per = str(w_ov["expires_period"]).strip().lower()
                if exp_per in WEATHER_PERIODS:
                    ov_entry["expires_period"] = exp_per
            if w_ov.get("set_by_debug") is not None:
                ov_entry["set_by_debug"] = bool(w_ov["set_by_debug"])
            clean["weather_override"] = ov_entry
    last_obs = parsed.get("last_observed")
    if isinstance(last_obs, dict):
        clean_obs: dict[str, Any] = {}
        obs_year = _bounded_cal_int(last_obs.get("year"), 1, 9999) if last_obs.get("year") is not None else None
        if obs_year is not None:
            clean_obs["year"] = obs_year
        obs_day = _bounded_cal_int(last_obs.get("total_day"), 1, _MAX_IMPORT_DAYS) if last_obs.get("total_day") is not None else None
        if obs_day is not None:
            clean_obs["total_day"] = obs_day
        obs_season = str(last_obs.get("season") or "").strip().lower()
        if obs_season in SEASONS:
            clean_obs["season"] = obs_season
        obs_period = str(last_obs.get("period") or "").strip().lower()
        if obs_period in WEATHER_PERIODS:
            clean_obs["period"] = obs_period
        obs_arch = str(last_obs.get("archetype") or "").strip().lower()
        if obs_arch in WEATHER_ARCHETYPES:
            clean_obs["archetype"] = obs_arch
        if last_obs.get("observed_festival_day") is not None:
            obs_fday = _bounded_cal_int(last_obs.get("observed_festival_day"), 1, _MAX_IMPORT_DAYS)
            if obs_fday is not None:
                clean_obs["observed_festival_day"] = obs_fday
        if last_obs.get("observed_player_birthday_day") is not None:
            obs_pbday = _bounded_cal_int(last_obs.get("observed_player_birthday_day"), 1, _MAX_IMPORT_DAYS)
            if obs_pbday is not None:
                clean_obs["observed_player_birthday_day"] = obs_pbday
        if isinstance(last_obs.get("observed_festival_ids"), list):
            clean_fids: list[str] = []
            seen_fids: set[str] = set()
            for raw_fid in last_obs["observed_festival_ids"]:
                if not isinstance(raw_fid, str):
                    continue
                clean_fid = raw_fid.strip()[:80]
                if clean_fid and clean_fid not in seen_fids:
                    seen_fids.add(clean_fid)
                    clean_fids.append(clean_fid)
                    if len(clean_fids) >= 64:
                        break
            clean_obs["observed_festival_ids"] = clean_fids
        if clean_obs.get("year") is not None and clean_obs.get("season"):
            clean["last_observed"] = clean_obs

    raw_omens = parsed.get("discovered_omens")
    if isinstance(raw_omens, list):
        clean_omens: list[str] = []
        seen_omens: set[str] = set()
        for raw_oid in raw_omens:
            if not isinstance(raw_oid, str):
                continue
            clean_oid = raw_oid.strip()[:80]
            if clean_oid and clean_oid not in seen_omens:
                seen_omens.add(clean_oid)
                clean_omens.append(clean_oid)
                if len(clean_omens) >= 128:
                    break
        if clean_omens:
            clean["discovered_omens"] = clean_omens

    raw_claims = parsed.get("claimed_gift_bonuses")
    if isinstance(raw_claims, dict):
        clean_claims: dict[str, Any] = {}
        for k_raw, v_raw in raw_claims.items():
            if len(clean_claims) >= 256:
                break
            c_key = str(k_raw or "").strip()[:120]
            if not c_key:
                continue
            if isinstance(v_raw, dict):
                entry: dict[str, Any] = {}
                c_day = _bounded_cal_int(v_raw.get("day"), 1, _MAX_IMPORT_DAYS)
                c_yr = _bounded_cal_int(v_raw.get("year"), 1, 9999)
                c_bonus = _bounded_cal_int(v_raw.get("bonus"), 0, 100)
                if c_day is not None:
                    entry["day"] = c_day
                if c_yr is not None:
                    entry["year"] = c_yr
                if c_bonus is not None:
                    entry["bonus"] = c_bonus
                if v_raw.get("reason") is not None:
                    entry["reason"] = str(v_raw.get("reason") or "").strip()[:80]
                clean_claims[c_key] = entry
            elif isinstance(v_raw, bool):
                if v_raw:
                    clean_claims[c_key] = True
            else:
                c_val = _bounded_cal_int(v_raw, 1, _MAX_IMPORT_DAYS)
                if c_val is not None:
                    clean_claims[c_key] = c_val
        if clean_claims:
            clean["claimed_gift_bonuses"] = clean_claims

    raw_sent = parsed.get("sent_festival_phone")
    if isinstance(raw_sent, dict):
        clean_sent: dict[str, Any] = {}
        for k_raw, v_raw in raw_sent.items():
            if len(clean_sent) >= 256:
                break
            s_key = str(k_raw or "").strip()[:120]
            if not s_key:
                continue
            if v_raw is True:
                clean_sent[s_key] = 1
            else:
                s_day = _bounded_cal_int(v_raw, 1, _MAX_IMPORT_DAYS)
                if s_day is not None:
                    clean_sent[s_key] = s_day
        if clean_sent:
            clean["sent_festival_phone"] = clean_sent

    if "seasonal_mechanics_intensity" in parsed:
        clean["seasonal_mechanics_intensity"] = normalize_seasonal_intensity(
            parsed.get("seasonal_mechanics_intensity")
        )

    raw_omikuji = parsed.get("omikuji_draws")
    if isinstance(raw_omikuji, dict):
        clean_omikuji: dict[str, Any] = {}
        for k_raw, v_raw in raw_omikuji.items():
            if len(clean_omikuji) >= 256:
                break
            o_key = str(k_raw or "").strip()[:80]
            if not o_key or not isinstance(v_raw, dict):
                continue
            o_entry: dict[str, Any] = {}
            tier_val = str(v_raw.get("tier") or v_raw.get("last_tier") or "").strip()[:48]
            if tier_val:
                o_entry["tier"] = tier_val
            last_tier_val = str(v_raw.get("last_tier") or "").strip()[:48]
            if last_tier_val:
                o_entry["last_tier"] = last_tier_val
            draw_cnt = _bounded_cal_int(v_raw.get("draw_count"), 0, 10)
            if draw_cnt is not None:
                o_entry["draw_count"] = draw_cnt
            o_day = _bounded_cal_int(v_raw.get("day"), 1, _MAX_IMPORT_DAYS)
            if o_day is not None:
                o_entry["day"] = o_day
            if "redrawn" in v_raw:
                o_entry["redrawn"] = bool(v_raw.get("redrawn"))
            if "shrine_cleared" in v_raw:
                o_entry["shrine_cleared"] = bool(v_raw.get("shrine_cleared"))
            if o_entry:
                clean_omikuji[o_key] = o_entry
        if clean_omikuji:
            clean["omikuji_draws"] = clean_omikuji

    for apex_field in ("seasonal_apex_completed_years", "completed_apex_contracts"):
        raw_apex = parsed.get(apex_field)
        if isinstance(raw_apex, dict):
            clean_apex_dict: dict[str, Any] = {}
            for k_raw, v_raw in raw_apex.items():
                if len(clean_apex_dict) >= 128:
                    break
                a_key = str(k_raw or "").strip()[:48]
                if not a_key:
                    continue
                if isinstance(v_raw, bool):
                    if v_raw:
                        clean_apex_dict[a_key] = True
                elif isinstance(v_raw, list):
                    clean_list = [
                        str(s).strip().lower()[:24]
                        for s in v_raw[:8]
                        if str(s).strip().lower() in SEASONS
                    ]
                    if clean_list:
                        clean_apex_dict[a_key] = clean_list
                elif isinstance(v_raw, dict):
                    sub_map: dict[str, Any] = {}
                    for sk, sv in v_raw.items():
                        s_clean = str(sk or "").strip().lower()[:32]
                        if not s_clean:
                            continue
                        if s_clean in SEASONS or s_clean in (
                            "quest_id",
                            "completed_day",
                            "year",
                            "season",
                            "variant",
                            "completed",
                        ):
                            if isinstance(sv, bool):
                                if sv:
                                    sub_map[s_clean] = True
                            elif isinstance(sv, (int, float)):
                                sub_map[s_clean] = int(sv)
                            elif isinstance(sv, str) and sv.strip():
                                sub_map[s_clean] = sv.strip()[:64]
                    if sub_map:
                        clean_apex_dict[a_key] = sub_map
                elif isinstance(v_raw, (int, float)) and not isinstance(v_raw, bool):
                    clean_apex_dict[a_key] = int(v_raw)
            if clean_apex_dict:
                clean[apex_field] = clean_apex_dict
        elif isinstance(raw_apex, list):
            clean_apex_list: list[str] = []
            seen_apex: set[str] = set()
            for item_raw in raw_apex:
                item_s = str(item_raw or "").strip()[:48]
                if item_s and item_s not in seen_apex:
                    seen_apex.add(item_s)
                    clean_apex_list.append(item_s)
                    if len(clean_apex_list) >= 128:
                        break
            if clean_apex_list:
                clean[apex_field] = clean_apex_list

    bust_tok = parsed.get("shop_cache_bust_token")
    if isinstance(bust_tok, str) and bust_tok.strip():
        clean["shop_cache_bust_token"] = bust_tok.strip()[:64]

    from mechanics.world.calendar import sanitize_festival_memories_map, sanitize_pins_map

    clean_memories = sanitize_festival_memories_map(parsed.get("festival_memories"))
    if clean_memories:
        clean["festival_memories"] = clean_memories

    raw_bday_awarded = parsed.get("player_birthday_awarded")
    if isinstance(raw_bday_awarded, dict):
        clean_bday_awarded: dict[str, int] = {}
        for k_raw, v_raw in raw_bday_awarded.items():
            if len(clean_bday_awarded) >= 256:
                break
            k_str = str(k_raw or "").strip()
            m_b = re.match(r"^(\d+):(\d+):(dm|treat|gift)$", k_str)
            if not m_b:
                continue
            yr_b = _bounded_cal_int(m_b.group(1), 1, 9999)
            uid_b = _bounded_cal_int(m_b.group(2), 1, 2_147_483_647)
            if yr_b is None or uid_b is None:
                continue
            if isinstance(v_raw, bool):
                day_b = 1 if v_raw else None
            elif isinstance(v_raw, dict):
                day_b = _bounded_cal_int(v_raw.get("day", 1), 1, _MAX_IMPORT_DAYS)
            else:
                day_b = _bounded_cal_int(v_raw, 1, _MAX_IMPORT_DAYS)
            if day_b is not None:
                clean_bday_awarded[f"{yr_b}:{uid_b}:{m_b.group(3)}"] = day_b
        if clean_bday_awarded:
            clean["player_birthday_awarded"] = clean_bday_awarded

    clean_pins = sanitize_pins_map(parsed.get("pins"))
    if clean_pins:
        clean["pins"] = clean_pins

    return json.dumps(clean, default=str)


def _merge_omikuji_entry(existing: dict[str, Any] | None, candidate: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(existing, dict):
        return dict(candidate)
    ex_score = (1 if existing.get("redrawn") else 0, int(existing.get("draw_count") or 0))
    cand_score = (1 if candidate.get("redrawn") else 0, int(candidate.get("draw_count") or 0))
    return dict(candidate if cand_score >= ex_score else existing)


def _remap_calendar_state_actor_keys(
    raw_cal_json: str,
    *,
    old_char_id: Any,
    new_char_id: int,
    old_user_id: Any = None,
    new_user_id: int | None = None,
    is_imported: bool = False,
    is_solo: bool = True,
) -> str:
    """Remap actor/user-scoped keys (`omikuji_draws`, `player_birthday_awarded`, `pins`) across save/load/import."""
    from mechanics.system.text_bounds import CALENDAR_MAX_PINS_PER_USER

    try:
        parsed = json.loads(raw_cal_json) if isinstance(raw_cal_json, str) else dict(raw_cal_json or {})
    except (json.JSONDecodeError, TypeError, ValueError):
        return raw_cal_json
    if not isinstance(parsed, dict):
        return raw_cal_json

    try:
        old_cid = int(old_char_id) if old_char_id is not None and int(old_char_id or 0) > 0 else None
    except (TypeError, ValueError):
        old_cid = None
    try:
        new_cid = int(new_char_id) if new_char_id is not None and int(new_char_id or 0) > 0 else None
    except (TypeError, ValueError):
        new_cid = None
    try:
        old_uid = int(old_user_id) if old_user_id is not None and int(old_user_id or 0) > 0 else None
    except (TypeError, ValueError):
        old_uid = None
    try:
        new_uid = int(new_user_id) if new_user_id is not None and int(new_user_id or 0) > 0 else None
    except (TypeError, ValueError):
        new_uid = None

    changed = False
    same_actor = (
        (old_cid is None or old_cid == new_cid)
        and (old_uid is None or new_uid is None or old_uid == new_uid)
        and not is_imported
    )

    if isinstance(parsed.get("omikuji_draws"), dict) and new_cid:
        raw_draws = parsed["omikuji_draws"]
        remapped_draws: dict[str, Any] = {}
        for k_raw, v_raw in raw_draws.items():
            if not isinstance(v_raw, dict):
                continue
            k = str(k_raw or "").strip()
            if ":" not in k:
                continue
            prefix, day_part = k.split(":", 1)
            target_key = k

            if prefix.startswith("char_"):
                try:
                    key_cid = int(prefix[5:])
                except (TypeError, ValueError):
                    key_cid = None
                if old_cid is not None and key_cid == old_cid and old_cid != new_cid:
                    target_key = f"char_{new_cid}:{day_part}"
                elif is_imported and is_solo and key_cid != new_cid:
                    target_key = f"char_{new_cid}:{day_part}"
            elif prefix.isdigit():
                key_uid = int(prefix)
                if not same_actor:
                    if (old_uid is not None and key_uid == old_uid) or (old_cid is not None and old_cid != new_cid):
                        target_key = f"char_{new_cid}:{day_part}"
                    elif is_imported and is_solo:
                        target_key = f"char_{new_cid}:{day_part}"

            remapped_draws[target_key] = _merge_omikuji_entry(remapped_draws.get(target_key), v_raw)

        parsed["omikuji_draws"] = remapped_draws
        changed = True

    if isinstance(parsed.get("player_birthday_awarded"), dict) and new_uid:
        raw_awards = parsed["player_birthday_awarded"]
        remapped_awards: dict[str, Any] = {}
        for k_raw, v_raw in raw_awards.items():
            k_str = str(k_raw or "").strip()
            m_b = re.match(r"^(\d+):(\d+):(dm|treat|gift)$", k_str)
            if not m_b:
                continue
            yr_s, key_uid_s, ch_s = m_b.group(1), m_b.group(2), m_b.group(3)
            key_uid = int(key_uid_s)
            tgt_uid = key_uid
            if old_uid is not None and key_uid == old_uid and old_uid != new_uid:
                tgt_uid = new_uid
            elif is_imported and is_solo:
                tgt_uid = new_uid
            remapped_awards[f"{yr_s}:{tgt_uid}:{ch_s}"] = v_raw
        parsed["player_birthday_awarded"] = remapped_awards
        changed = True

    if isinstance(parsed.get("pins"), dict) and new_uid:
        raw_pins = parsed["pins"]
        remapped_pins: dict[str, list[dict[str, Any]]] = {}
        seen_ids_by_uid: dict[str, set[str]] = {}
        for uid_k, plist in raw_pins.items():
            uid_clean = str(uid_k or "").strip()
            if not uid_clean.isdigit() or not isinstance(plist, list):
                continue
            key_uid = int(uid_clean)
            if old_uid is not None and key_uid == old_uid and old_uid != new_uid:
                tgt_uid_s = str(new_uid)
            elif is_imported and is_solo:
                tgt_uid_s = str(new_uid)
            else:
                tgt_uid_s = str(key_uid)
            bucket = remapped_pins.setdefault(tgt_uid_s, [])
            seen_ids = seen_ids_by_uid.setdefault(tgt_uid_s, set())
            for pin_item in plist:
                if len(bucket) >= CALENDAR_MAX_PINS_PER_USER:
                    break
                if not isinstance(pin_item, dict):
                    continue
                pid = str(pin_item.get("id") or "").strip()
                if pid and pid in seen_ids:
                    continue
                if pid:
                    seen_ids.add(pid)
                bucket.append(dict(pin_item))
        parsed["pins"] = remapped_pins
        changed = True

    return json.dumps(parsed, default=str) if changed else raw_cal_json


def _enrich_save_row_summary(
    row_dict: dict[str, Any],
    char: dict[str, Any] | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Populates lightweight summary metadata on a save listing entry without exposing `snapshot_data`."""
    from mechanics.world.calendar import (
        DEFAULT_SEASON_LENGTH,
        normalize_season_length,
        parse_calendar_state,
        resolve_calendar_date,
    )
    snap_turn = row_dict.pop("_snap_turn_count", None)
    snap_day = row_dict.pop("_snap_current_day", None)
    snap_min = row_dict.pop("_snap_current_minute", None)
    snap_season_len = row_dict.pop("_snap_season_length", None)
    snap_cal_state_json = row_dict.pop("_snap_calendar_state_json", None)
    snap_cal_state = row_dict.pop("_snap_calendar_state", None)
    snap_hp = row_dict.pop("_snap_hp", None)
    snap_max_hp = row_dict.pop("_snap_max_hp", None)
    snap_gold = row_dict.pop("_snap_gold", None)
    snap_quests = row_dict.pop("_snap_quests", None)
    snap_auto_trigger = row_dict.pop("_snap_auto_trigger", None)
    snap_auto_label = row_dict.pop("_snap_auto_label", None)

    raw_snap = row_dict.get("snapshot_data")
    if raw_snap is not None:
        try:
            snap_obj = json.loads(raw_snap) if isinstance(raw_snap, str) else raw_snap
            if isinstance(snap_obj, dict):
                sess_meta = snap_obj.get("session") if isinstance(snap_obj.get("session"), dict) else {}
                cstate = snap_obj.get("character_state") if isinstance(snap_obj.get("character_state"), dict) else {}
                ctables = snap_obj.get("child_tables") if isinstance(snap_obj.get("child_tables"), dict) else {}
                if snap_turn is None:
                    snap_turn = sess_meta.get("turn_count")
                if snap_day is None:
                    snap_day = sess_meta.get("current_day")
                if snap_min is None:
                    snap_min = sess_meta.get("current_minute")
                if snap_season_len is None:
                    snap_season_len = sess_meta.get("season_length")
                if snap_cal_state_json is None:
                    snap_cal_state_json = sess_meta.get("calendar_state_json")
                if snap_cal_state is None:
                    snap_cal_state = sess_meta.get("calendar_state")
                if snap_hp is None:
                    snap_hp = cstate.get("hp")
                if snap_max_hp is None:
                    snap_max_hp = cstate.get("max_hp")
                if snap_gold is None:
                    snap_gold = cstate.get("gold")
                if snap_quests is None:
                    snap_quests = ctables.get("quests")
                if snap_auto_trigger is None:
                    snap_auto_trigger = snap_obj.get("auto_checkpoint_trigger")
                if snap_auto_label is None:
                    snap_auto_label = snap_obj.get("auto_checkpoint_label")
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    _extract_save_realm_meta(row_dict, conn=conn)
    slot_name = str(row_dict.get("slot_name") or "")
    auto_flag = is_autosave_slot_name(slot_name)
    auto_trigger = (
        str(snap_auto_trigger).strip().lower()
        if (auto_flag and snap_auto_trigger)
        else extract_autosave_trigger(slot_name)
    )

    try:
        turn_count = max(0, int(snap_turn)) if snap_turn is not None else 0
    except (TypeError, ValueError):
        turn_count = 0
    try:
        current_day = max(1, int(snap_day)) if snap_day is not None else 1
    except (TypeError, ValueError):
        current_day = 1
    try:
        current_minute = int(snap_min) % 1440 if snap_min is not None else 480
    except (TypeError, ValueError):
        current_minute = 480

    hp_val: int | None = None
    if snap_hp is not None:
        try:
            hp_val = int(snap_hp)
        except (TypeError, ValueError):
            hp_val = None

    max_hp_val: int | None = None
    if snap_max_hp is not None:
        try:
            max_hp_val = int(snap_max_hp)
        except (TypeError, ValueError):
            max_hp_val = None
    elif isinstance(char, dict) and char.get("max_hp") is not None:
        try:
            max_hp_val = int(char["max_hp"])
        except (TypeError, ValueError):
            max_hp_val = None

    gold_val: int | None = None
    if snap_gold is not None:
        try:
            gold_val = int(snap_gold)
        except (TypeError, ValueError):
            gold_val = None

    row_dict["is_autosave"] = bool(auto_flag)
    row_dict["autosave_trigger"] = auto_trigger
    row_dict["autosave_label"] = str(snap_auto_label or "").strip() if auto_flag else ""
    row_dict["turn_count"] = turn_count
    row_dict["current_day"] = current_day
    row_dict["current_minute"] = current_minute
    row_dict["formatted_time"] = _format_clock_24h(current_minute)
    row_dict["hp"] = hp_val
    row_dict["max_hp"] = max_hp_val
    row_dict["gold"] = gold_val
    row_dict["active_quest_title"] = _extract_active_quest_title(snap_quests)
    saved_season_length = normalize_season_length(snap_season_len)
    raw_cal_summary = snap_cal_state_json if snap_cal_state_json is not None else snap_cal_state
    try:
        cal_summary = resolve_calendar_date(
            current_day,
            saved_season_length,
            parse_calendar_state(raw_cal_summary),
        )
    except (TypeError, ValueError, KeyError):
        saved_season_length = DEFAULT_SEASON_LENGTH
        cal_summary = resolve_calendar_date(current_day, DEFAULT_SEASON_LENGTH, {})
    row_dict["saved_season"] = str(cal_summary.get("season") or "spring")
    row_dict["saved_season_day"] = int(cal_summary.get("day_of_season") or 1)
    row_dict["saved_year"] = int(cal_summary.get("year") or 1)
    row_dict["saved_season_length"] = int(cal_summary.get("season_length") or saved_season_length)
    return row_dict


_LIST_SAVES_JSON_EXTRACT_SQL = """
    SELECT id, user_id, character_id, slot_name, scenario, scene_title,
           narrative_snippet, current_location, saved_at, realm_name, show_realm_badge,
           json_extract(snapshot_data, '$.session.turn_count') AS _snap_turn_count,
           json_extract(snapshot_data, '$.session.current_day') AS _snap_current_day,
           json_extract(snapshot_data, '$.session.current_minute') AS _snap_current_minute,
           json_extract(snapshot_data, '$.session.season_length') AS _snap_season_length,
           json_extract(snapshot_data, '$.session.calendar_state_json') AS _snap_calendar_state_json,
           json_extract(snapshot_data, '$.session.calendar_state') AS _snap_calendar_state,
           json_extract(snapshot_data, '$.character_state.hp') AS _snap_hp,
           json_extract(snapshot_data, '$.character_state.max_hp') AS _snap_max_hp,
           json_extract(snapshot_data, '$.character_state.gold') AS _snap_gold,
           json_extract(snapshot_data, '$.child_tables.quests') AS _snap_quests,
           json_extract(snapshot_data, '$.auto_checkpoint_trigger') AS _snap_auto_trigger,
           json_extract(snapshot_data, '$.auto_checkpoint_label') AS _snap_auto_label
    FROM adventure_saves
"""


def list_adventure_saves(user_id: int) -> list[dict]:
    """Returns enriched summary metadata for all save slots owned by the user's active character without returning snapshot blobs."""
    char = db.get_character(user_id)
    if not char:
        return []
    with get_conn() as conn:
        try:
            rows = conn.execute(
                _LIST_SAVES_JSON_EXTRACT_SQL + " WHERE character_id = ? ORDER BY saved_at DESC, id DESC",
                (char["id"],),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = conn.execute(
                """SELECT id, user_id, character_id, slot_name, scenario, scene_title,
                          narrative_snippet, current_location, saved_at, realm_name, show_realm_badge, snapshot_data
                   FROM adventure_saves
                   WHERE character_id = ?
                   ORDER BY saved_at DESC, id DESC""",
                (char["id"],),
            ).fetchall()
        return [_enrich_save_row_summary(dict(r), char=char, conn=conn) for r in rows]


def get_adventure_save_metadata(user_id: int, slot_name: str) -> dict | None:
    """Returns enriched summary metadata for a specific save slot owned by the user's active character."""
    char = db.get_character(user_id)
    if not char:
        return None
    clean_slot = (slot_name or "").strip()
    with get_conn() as conn:
        try:
            row = conn.execute(
                _LIST_SAVES_JSON_EXTRACT_SQL + " WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
                (char["id"], clean_slot),
            ).fetchone()
        except sqlite3.OperationalError:
            row = conn.execute(
                """SELECT id, user_id, character_id, slot_name, scenario, scene_title,
                          narrative_snippet, current_location, saved_at, realm_name, show_realm_badge, snapshot_data
                   FROM adventure_saves
                   WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)""",
                (char["id"], clean_slot),
            ).fetchone()
        return _enrich_save_row_summary(dict(row), char=char, conn=conn) if row else None


def delete_adventure_save(user_id: int, slot_name: str) -> bool:
    """Permanently deletes a save slot for the user's active character."""
    char = db.get_character(user_id)
    if not char:
        return False
    with get_conn() as conn:
        res = conn.execute(
            "DELETE FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
            (char["id"], (slot_name or "").strip()),
        )
        return res.rowcount > 0


def _validate_or_sanitize_image_url(url: Any, *, strict_reject: bool) -> str | None:
    """Allows only safe relative `/images/<filename>` refs without `..`; raises when `strict_reject=True`."""
    if url is None:
        return None
    if not isinstance(url, str):
        if strict_reject:
            raise ValueError("Save bundle contains an invalid scene_image_url.")
        return None
    val = url.strip()
    if not val:
        return None
    if (
        not _PORTABLE_IMAGE_URL_RE.match(val)
        or ".." in val
        or "\\" in val
        or val.rstrip("/") == "/images"
    ):
        if strict_reject:
            raise ValueError("Save bundle contains an unsafe scene_image_url.")
        return None
    return val


def _validate_nested_image_urls(obj: Any) -> None:
    """Recursively validates any `scene_image_url` field inside untrusted imported structures."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "scene_image_url":
                _validate_or_sanitize_image_url(v, strict_reject=True)
            else:
                _validate_nested_image_urls(v)
    elif isinstance(obj, list):
        for item in obj:
            _validate_nested_image_urls(item)


def _scrub_snapshot_for_export(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Produces a portable, scrubbed snapshot copy with user IDs removed and only relative image URLs kept."""
    from mechanics.world.calendar import normalize_season_length
    clean_snap = json.loads(json.dumps(snapshot, default=_json_dataclass_default))
    sess = clean_snap.get("session")
    if isinstance(sess, dict):
        sess["host_user_id"] = None
        if "user_id" in sess:
            sess["user_id"] = None
        for _legacy_col in (
            "mode",
            "capacity",
            "turn_order",
            "current_turn_index",
            "pending_picks_json",
            "invite_code",
            "is_public",
        ):
            sess.pop(_legacy_col, None)
        sess["season_length"] = normalize_season_length(sess.get("season_length"))
        raw_cal_export = (
            sess.get("calendar_state_json")
            if sess.get("calendar_state_json") is not None
            else sess.pop("calendar_state", None)
        )
        raw_cal_export = _stamp_birthday_seed_if_missing(raw_cal_export, sess.get("id"))
        sess["calendar_state_json"] = _sanitize_calendar_state_json(raw_cal_export)
        sess["scene_image_url"] = _validate_or_sanitize_image_url(sess.get("scene_image_url"), strict_reject=False)
        _scrub_session_extra_origin_ids(sess, mark_imported=False)

        raw_hist = sess.get("history_json")
        hist_obj: Any = raw_hist
        was_str = isinstance(raw_hist, str)
        if was_str:
            try:
                hist_obj = json.loads(raw_hist or "[]")
            except (json.JSONDecodeError, TypeError, ValueError):
                hist_obj = None
        if isinstance(hist_obj, list):
            for entry in hist_obj:
                if not isinstance(entry, dict):
                    continue
                entry.pop("user_id", None)
                if "scene_image_url" in entry:
                    entry["scene_image_url"] = _validate_or_sanitize_image_url(
                        entry.get("scene_image_url"), strict_reject=False
                    )
            sess["history_json"] = json.dumps(hist_obj) if was_str else hist_obj

    child_tables = clean_snap.get("child_tables")
    if isinstance(child_tables, dict):
        for rows in child_tables.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if "user_id" in row:
                    row["user_id"] = None
                if "scene_image_url" in row:
                    row["scene_image_url"] = _validate_or_sanitize_image_url(
                        row.get("scene_image_url"), strict_reject=False
                    )

    inv = clean_snap.get("inventory")
    if isinstance(inv, list):
        for item in inv:
            if not isinstance(item, dict):
                continue
            item["user_id"] = None
            item["character_id"] = None

    raw_procs = clean_snap.get("procedural_spells")
    if isinstance(raw_procs, dict):
        clean_procs: dict[str, Any] = {}
        for pk, pv in raw_procs.items():
            san_p = _sanitize_imported_procedural_spell(pk, pv)
            if san_p:
                clean_procs[san_p["id"]] = san_p
        clean_snap["procedural_spells"] = clean_procs
    else:
        cstate_e = clean_snap.get("character_state") if isinstance(clean_snap.get("character_state"), dict) else {}
        inv_e = inv if isinstance(inv, list) else []
        _, inline_defs_e = _extract_proc_ids_from_spell_state(cstate_e, inv_e)
        clean_procs = {}
        for pk, pv in inline_defs_e.items():
            san_p = _sanitize_imported_procedural_spell(pk, pv)
            if san_p:
                clean_procs[san_p["id"]] = san_p
        clean_snap["procedural_spells"] = clean_procs

    return clean_snap


def export_adventure_save_bundle(user_id: int, slot_name: str | None = None) -> dict:
    """Exports a portable lightweight `.hikayat.json` bundle from a saved slot or the user's active session (read-only)."""
    clean_slot = str(slot_name).strip() if slot_name is not None else None
    if clean_slot == "":
        clean_slot = None

    with ReadUnitOfWork() as conn:
        char = db.get_character(user_id)
        if not char:
            raise ValueError("No active character found to export.")

        raw_snapshot: dict[str, Any]
        eff_slot_name: str
        saved_at_val: float

        if clean_slot is not None:
            row = conn.execute(
                "SELECT * FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
                (char["id"], clean_slot),
            ).fetchone()
            if not row:
                raise ValueError(f"Save slot '{clean_slot}' not found.")
            raw_snapshot = json.loads(row["snapshot_data"])
            eff_slot_name = str(row["slot_name"] or clean_slot)
            saved_at_val = float(row["saved_at"] or time.time())
        else:
            session_id = db.get_active_session_id_for_user(user_id)
            if not session_id:
                raise ValueError("You are not currently in an active adventure to export.")
            raw_snapshot, sess_dict = _build_session_snapshot_in_conn(
                conn, user_id, char, int(session_id), mutate_anomaly_profile=False
            )
            eff_slot_name = str(sess_dict.get("scene_title") or "Active Adventure").strip() or "Active Adventure"
            saved_at_val = time.time()

        scrubbed_snapshot = _scrub_snapshot_for_export(raw_snapshot)
        if clean_slot is not None:
            # Backfill any missing procedural_spells from live procedural_spells table for older saved slots
            cstate_chk = scrubbed_snapshot.get("character_state") if isinstance(scrubbed_snapshot.get("character_state"), dict) else {}
            inv_chk = scrubbed_snapshot.get("inventory") if isinstance(scrubbed_snapshot.get("inventory"), list) else []
            needed_pids, _ = _extract_proc_ids_from_spell_state(cstate_chk, inv_chk)
            exp_procs = scrubbed_snapshot.setdefault("procedural_spells", {})
            if isinstance(exp_procs, dict):
                for pid in sorted(needed_pids):
                    if pid not in exp_procs:
                        p_row = conn.execute("SELECT spell_data FROM procedural_spells WHERE id = ?", (pid,)).fetchone()
                        if p_row and p_row["spell_data"]:
                            try:
                                parsed_p = json.loads(p_row["spell_data"])
                                san_p = _sanitize_imported_procedural_spell(pid, parsed_p)
                                if san_p:
                                    exp_procs[san_p["id"]] = san_p
                            except (json.JSONDecodeError, TypeError, ValueError):
                                pass
        sess_meta = scrubbed_snapshot.get("session") if isinstance(scrubbed_snapshot.get("session"), dict) else {}
        cstate = scrubbed_snapshot.get("character_state") if isinstance(scrubbed_snapshot.get("character_state"), dict) else {}

        base_stats = char.get("_base_stats") if isinstance(char.get("_base_stats"), dict) else {}
        stat_cols = {
            "STR": int(base_stats.get("STR", char.get("str_", 5)) or 5),
            "PER": int(base_stats.get("PER", char.get("per_", 5)) or 5),
            "END": int(base_stats.get("END", char.get("end_", 5)) or 5),
            "CHA": int(base_stats.get("CHA", char.get("cha", 5)) or 5),
            "INT": int(base_stats.get("INT", char.get("int_", 5)) or 5),
            "AGI": int(base_stats.get("AGI", char.get("agi", 5)) or 5),
            "LUK": int(base_stats.get("LUK", char.get("luk", 5)) or 5),
        }
        try:
            app_obj = json.loads(char.get("appearance_json") or "{}") if isinstance(char.get("appearance_json"), str) else dict(char.get("appearance_json") or {})
        except (json.JSONDecodeError, TypeError, ValueError):
            app_obj = {}

        profile_scenario = str(sess_meta.get("scenario") or char.get("scenario") or "fantasy")
        character_profile = {
            "name": str(char.get("name") or "Adventurer"),
            "char_class": str(char.get("char_class") or "Adventurer"),
            "class_description": str(char.get("class_description") or ""),
            "gender": str(char.get("gender") or "Male"),
            "scenario": profile_scenario,
            "race": str(char.get("race") or "human"),
            "race_description": str(char.get("race_description") or ""),
            "stats": stat_cols,
            "level": int(char.get("level") or 1),
            "xp": int(char.get("xp") or 0),
            "pending_stat_points": int(char.get("pending_stat_points") or 0),
            "gold": int(cstate.get("gold") if cstate.get("gold") is not None else (char.get("gold") or 0)),
            "appearance": app_obj if isinstance(app_obj, dict) else {},
            "attribute": cstate.get("attribute") if cstate.get("attribute") is not None else char.get("attribute"),
            "combat_archetype": cstate.get("combat_archetype") if cstate.get("combat_archetype") is not None else char.get("combat_archetype"),
            "ability_medium": cstate.get("ability_medium") if cstate.get("ability_medium") is not None else char.get("ability_medium"),
        }

    return {
        "format": "hikayat_save",
        "version": 1,
        "exported_at": datetime.fromtimestamp(saved_at_val, tz=timezone.utc).isoformat().replace("+00:00", "Z"),
        "slot_name": eff_slot_name,
        "scenario": profile_scenario,
        "character_profile": character_profile,
        "snapshot": scrubbed_snapshot,
    }


def _sanitize_imported_slot_name(raw_name: str | None) -> str:
    candidate = str(raw_name or "").strip()
    if is_autosave_slot_name(candidate):
        trig = extract_autosave_trigger(candidate) or "checkpoint"
        candidate = f"Imported {trig}"
    cleaned = re.sub(r"[^\w\s\-]+", " ", candidate, flags=re.UNICODE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        cleaned = "Imported Save"
    return cleaned[:MAX_SAVE_SLOT_NAME_LEN].strip() or "Imported Save"


def _uniquify_slot_name(conn: sqlite3.Connection, char_id: int, base_name: str) -> str:
    clean_base = _sanitize_imported_slot_name(base_name)
    exists = conn.execute(
        "SELECT 1 FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
        (char_id, clean_base),
    ).fetchone()
    if not exists:
        return clean_base
    suffix_idx = 2
    while suffix_idx < 1000:
        suffix = f" {suffix_idx}"
        cand = clean_base[: MAX_SAVE_SLOT_NAME_LEN - len(suffix)].rstrip() + suffix
        if not conn.execute(
            "SELECT 1 FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) = LOWER(?)",
            (char_id, cand),
        ).fetchone():
            return cand
        suffix_idx += 1
    return f"Import {int(time.time())}"[:MAX_SAVE_SLOT_NAME_LEN]


def _uniquify_character_name(conn: sqlite3.Connection, user_id: int, base_name: str) -> str:
    from mechanics.system.input_sanitizer import sanitize_character_name

    clean_base = sanitize_character_name(base_name or "Adventurer", max_len=54, fallback="Adventurer")
    existing_names = {
        str(r["name"] or "").strip().lower()
        for r in conn.execute("SELECT name FROM characters WHERE user_id = ?", (user_id,)).fetchall()
    }
    if clean_base.lower() not in existing_names:
        return clean_base
    idx = 2
    while idx < 1000:
        cand = f"{clean_base[:54]} {idx}"
        if cand.lower() not in existing_names:
            return cand
        idx += 1
    return f"{clean_base[:48]} {int(time.time()) % 10000}"


def import_adventure_save_bundle(
    user_id: int,
    bundle: dict,
    *,
    slot_name: str | None = None,
    create_new_character: bool = False,
) -> dict:
    """Validates an untrusted `.hikayat.json` save bundle and imports it under the active or newly created character inside a single UnitOfWork."""
    from mechanics.world.calendar import normalize_season_length
    if not isinstance(bundle, dict):
        raise ValueError("Invalid save bundle: expected a JSON object.")
    if bundle.get("format") != "hikayat_save":
        raise ValueError("Invalid save bundle format: expected 'hikayat_save'.")
    ver = bundle.get("version")
    if isinstance(ver, bool) or ver != 1:
        raise ValueError("Unsupported save bundle version.")

    raw_snapshot = bundle.get("snapshot")
    if not isinstance(raw_snapshot, dict):
        raise ValueError("Invalid save bundle: missing snapshot object.")
    raw_session = raw_snapshot.get("session")
    if not isinstance(raw_session, dict):
        raise ValueError("Invalid save bundle: missing snapshot session object.")

    child_tables = raw_snapshot.get("child_tables")
    if child_tables is None:
        child_tables = {}
    if not isinstance(child_tables, dict):
        raise ValueError("Invalid save bundle: child_tables must be a mapping.")

    allowed_tables = {spec.name for spec in get_save_specs()}
    for tbl_name, tbl_rows in child_tables.items():
        if tbl_name not in allowed_tables:
            raise ValueError(f"Save bundle contains disallowed child table '{tbl_name}'.")
        if not isinstance(tbl_rows, list) or any(not isinstance(r, dict) for r in tbl_rows):
            raise ValueError(f"Save bundle child table '{tbl_name}' must be a list of row objects.")

    char_state = raw_snapshot.get("character_state")
    if char_state is None:
        char_state = {}
    if not isinstance(char_state, dict):
        raise ValueError("Invalid save bundle: character_state must be an object.")

    raw_inv = raw_snapshot.get("inventory")
    if raw_inv is None:
        raw_inv = []
    if not isinstance(raw_inv, list) or any(not isinstance(item, dict) for item in raw_inv):
        raise ValueError("Invalid save bundle: inventory must be a list of item objects.")

    raw_procs_in = raw_snapshot.get("procedural_spells")
    if raw_procs_in is not None and not isinstance(raw_procs_in, dict):
        raise ValueError("Invalid save bundle: procedural_spells must be a mapping.")

    # Reject any unsafe image URLs inside session, history, or child tables
    _validate_or_sanitize_image_url(raw_session.get("scene_image_url"), strict_reject=True)
    raw_hist = raw_session.get("history_json")
    hist_parsed: Any = raw_hist
    if isinstance(raw_hist, str):
        try:
            hist_parsed = json.loads(raw_hist or "[]")
        except (json.JSONDecodeError, TypeError, ValueError):
            raise ValueError("Invalid save bundle: malformed session history_json.")
    if isinstance(hist_parsed, list):
        _validate_nested_image_urls(hist_parsed)
    _validate_nested_image_urls(child_tables)

    bundle_scenario = str(raw_session.get("scenario") or "").strip()
    if not bundle_scenario:
        raise ValueError("Invalid save bundle: snapshot session missing scenario.")
    if "current_day" in raw_session and raw_session.get("current_day") is not None:
        _bounded_int(
            raw_session.get("current_day"),
            field_name="session.current_day",
            min_val=1,
            max_val=_MAX_IMPORT_DAYS,
        )

    if "hp" in char_state and char_state.get("hp") is not None:
        _bounded_int(char_state.get("hp"), field_name="character_state.hp", min_val=0, max_val=_MAX_IMPORT_VITAL)
    if "mp" in char_state and char_state.get("mp") is not None:
        _bounded_int(char_state.get("mp"), field_name="character_state.mp", min_val=0, max_val=_MAX_IMPORT_VITAL)
    if "gold" in char_state and char_state.get("gold") is not None:
        _bounded_int(char_state.get("gold"), field_name="character_state.gold", min_val=0, max_val=_MAX_IMPORT_GOLD)
    if "days_adventured" in char_state and char_state.get("days_adventured") is not None:
        _bounded_int(
            char_state.get("days_adventured"),
            field_name="character_state.days_adventured",
            min_val=1,
            max_val=_MAX_IMPORT_DAYS,
        )
    if "faction_rank" in char_state and char_state.get("faction_rank") is not None:
        _bounded_int(
            char_state.get("faction_rank"),
            field_name="character_state.faction_rank",
            min_val=0,
            max_val=_MAX_IMPORT_FACTION_RANK,
        )

    # Deep copy snapshot safely for normalized storage
    snapshot_copy = json.loads(json.dumps(raw_snapshot, default=_json_dataclass_default))
    sess_copy = snapshot_copy.setdefault("session", {})
    orig_import_uid = sess_copy.get("host_user_id")
    orig_import_cid = sess_copy.get("character_id")
    sess_copy["host_user_id"] = int(user_id)
    for _legacy_col in (
        "mode",
        "capacity",
        "turn_order",
        "current_turn_index",
        "pending_picks_json",
        "invite_code",
        "is_public",
    ):
        sess_copy.pop(_legacy_col, None)
    sess_copy["season_length"] = normalize_season_length(sess_copy.get("season_length"))
    raw_cal_import = (
        sess_copy.get("calendar_state_json")
        if sess_copy.get("calendar_state_json") is not None
        else sess_copy.pop("calendar_state", None)
    )
    raw_cal_import = _stamp_birthday_seed_if_missing(raw_cal_import, sess_copy.get("id"))
    sess_copy["calendar_state_json"] = _sanitize_calendar_state_json(raw_cal_import)
    _scrub_session_extra_origin_ids(sess_copy, mark_imported=True)

    # Validate & clamp procedural_spells, character_state spells/runes, and inline inventory spell metadata
    raw_snap_procs = snapshot_copy.get("procedural_spells")
    sanitized_snap_procs: dict[str, dict[str, Any]] = {}
    if isinstance(raw_snap_procs, dict):
        for pk, pv in raw_snap_procs.items():
            san_p = _sanitize_imported_procedural_spell(pk, pv)
            if san_p:
                sanitized_snap_procs[san_p["id"]] = san_p
    snapshot_copy["procedural_spells"] = sanitized_snap_procs
    snap_cstate = snapshot_copy.setdefault("character_state", {})
    if isinstance(snap_cstate, dict):
        _sanitize_and_remap_char_spell_state(snap_cstate, proc_map=sanitized_snap_procs)
    snap_inv = snapshot_copy.get("inventory")
    if isinstance(snap_inv, list):
        _apply_proc_reid_to_inventory(snap_inv, reid_map={}, proc_map=sanitized_snap_procs)

    from content import character_data as cd

    validated_stats: dict[str, int] = {}
    raw_profile = bundle.get("character_profile")
    c_gold = cd.STARTING_GOLD
    c_pend = 0
    c_level = 1
    c_xp = 0
    raw_char_hp: int | None = None
    raw_char_mp: int | None = None
    c_days = 1
    if create_new_character:
        if raw_profile is None:
            raw_profile = {}
        if not isinstance(raw_profile, dict):
            raise ValueError("Invalid save bundle: character_profile must be an object.")
        raw_stats = raw_profile.get("stats")
        if raw_stats is None:
            raw_stats = {}
        if not isinstance(raw_stats, dict):
            raise ValueError("Invalid save bundle: character_profile.stats must be an object.")
        for stat_key in cd.STATS:
            stat_col = {"STR": "str_", "PER": "per_", "END": "end_", "CHA": "cha", "INT": "int_", "AGI": "agi", "LUK": "luk"}[stat_key]
            raw_val = raw_stats.get(stat_key)
            if raw_val is None:
                raw_val = raw_stats.get(stat_key.lower())
            if raw_val is None:
                raw_val = raw_stats.get(stat_col)
            if raw_val is None:
                val = 5
            else:
                val = _bounded_int(
                    raw_val,
                    field_name=f"character_profile.stats.{stat_key}",
                    min_val=cd.BASE_STAT_VALUE,
                    max_val=cd.APEX_STAT_VALUE,
                )
            validated_stats[stat_key] = val

        c_gold = _bounded_int(
            raw_profile.get("gold"),
            field_name="character_profile.gold",
            min_val=0,
            max_val=_MAX_IMPORT_GOLD,
            default=cd.STARTING_GOLD,
        )
        c_pend = _bounded_int(
            raw_profile.get("pending_stat_points"),
            field_name="character_profile.pending_stat_points",
            min_val=0,
            max_val=_MAX_IMPORT_PENDING_STAT_POINTS,
            default=0,
        )
        c_level = _bounded_int(
            raw_profile.get("level"),
            field_name="character_profile.level",
            min_val=1,
            max_val=cd.MAX_LEVEL,
            default=1,
        )
        apex_stats = [sk for sk, sv in validated_stats.items() if sv == cd.APEX_STAT_VALUE]
        if len(apex_stats) > 1:
            raise ValueError(
                f"Invalid save bundle: at most one Tier-11 Apex attribute is allowed (got {', '.join(apex_stats)})."
            )
        if apex_stats and c_level < cd.APEX_MIN_LEVEL:
            raise ValueError(
                f"Invalid save bundle: Tier-11 Apex attribute {apex_stats[0]} requires level >= {cd.APEX_MIN_LEVEL} (got level {c_level})."
            )
        c_xp = _bounded_int(
            raw_profile.get("xp"),
            field_name="character_profile.xp",
            min_val=0,
            max_val=_MAX_IMPORT_XP,
            default=0,
        )
        if char_state.get("hp") is not None:
            raw_char_hp = _bounded_int(
                char_state.get("hp"),
                field_name="character_state.hp",
                min_val=0,
                max_val=_MAX_IMPORT_VITAL,
            )
        if char_state.get("mp") is not None:
            raw_char_mp = _bounded_int(
                char_state.get("mp"),
                field_name="character_state.mp",
                min_val=0,
                max_val=_MAX_IMPORT_VITAL,
            )
        c_days = _bounded_int(
            char_state.get("days_adventured"),
            field_name="character_state.days_adventured",
            min_val=1,
            max_val=_MAX_IMPORT_DAYS,
            default=1,
        )

    with UnitOfWork() as conn:
        active_char = db.get_character(user_id)
        if not create_new_character:
            if not active_char:
                raise ValueError("No active character found. Enable 'Import as New Character + Save Slot'.")
            active_scen = str(active_char.get("scenario") or "").strip().lower()
            if active_scen != bundle_scenario.lower():
                raise ValueError(
                    f"Scenario mismatch: save scenario '{bundle_scenario}' does not match active character scenario '{active_char.get('scenario')}'. Use 'Import as New Character + Save Slot'."
                )
            target_char = dict(active_char)
        else:
            raw_profile = raw_profile or {}
            unique_char_name = _uniquify_character_name(conn, user_id, str(raw_profile.get("name") or "Adventurer"))
            c_app = raw_profile.get("appearance") if isinstance(raw_profile.get("appearance"), dict) else None

            created_char = db.create_character(
                user_id,
                unique_char_name,
                char_class=str(raw_profile.get("char_class") or "Adventurer"),
                class_description=str(raw_profile.get("class_description") or ""),
                stats=validated_stats,
                gold=c_gold,
                pending_stat_points=c_pend,
                gender=str(raw_profile.get("gender") or "Male"),
                scenario=bundle_scenario,
                race=str(raw_profile.get("race") or "human"),
                race_description=str(raw_profile.get("race_description") or ""),
                appearance=c_app,
                attribute=raw_profile.get("attribute"),
                combat_archetype=raw_profile.get("combat_archetype"),
                ability_medium=raw_profile.get("ability_medium"),
            )
            new_cid = int(created_char["id"])
            max_hp_bound = cd.derive_hp(validated_stats["END"], c_level)
            max_mp_bound = cd.derive_mp(validated_stats["END"], validated_stats["INT"], c_level)
            c_hp = max(1, min(max_hp_bound, raw_char_hp if raw_char_hp is not None else max_hp_bound))
            c_mp = max(0, min(max_mp_bound, raw_char_mp if raw_char_mp is not None else max_mp_bound))
            conn.execute(
                "UPDATE characters SET level = ?, xp = ?, max_hp = ?, max_mp = ?, hp = ?, mp = ?, days_adventured = ? WHERE id = ?",
                (c_level, c_xp, max_hp_bound, max_mp_bound, c_hp, c_mp, c_days, new_cid),
            )
            target_char = db.get_character_by_id(new_cid) or created_char

        target_char_id = int(target_char["id"])
        sess_copy["character_id"] = target_char_id
        sess_copy["calendar_state_json"] = _remap_calendar_state_actor_keys(
            sess_copy.get("calendar_state_json") or "{}",
            old_char_id=orig_import_cid,
            new_char_id=target_char_id,
            old_user_id=orig_import_uid,
            new_user_id=user_id,
            is_imported=True,
            is_solo=True,
        )
        total_manual = conn.execute(
            "SELECT COUNT(*) as cnt FROM adventure_saves WHERE character_id = ? AND LOWER(slot_name) NOT LIKE 'autosave:%'",
            (target_char_id,),
        ).fetchone()["cnt"]
        if total_manual >= MAX_SAVE_SLOTS_PER_CHAR:
            raise ValueError(f"Maximum save slots reached ({MAX_SAVE_SLOTS_PER_CHAR} slots per character). Delete an older save first.")

        desired_slot = slot_name or bundle.get("slot_name") or sess_copy.get("scene_title") or "Imported Save"
        final_slot_name = _uniquify_slot_name(conn, target_char_id, str(desired_slot))

        snapshot_json = json.dumps(snapshot_copy, default=_json_dataclass_default)
        scene_title = str(sess_copy.get("scene_title") or "Adventure Continues")
        narrative_snippet = truncate_display_text(str(sess_copy.get("narrative") or ""), DISPLAY_DESC_MAX_LEN)
        current_location = str(sess_copy.get("current_location") or "")
        realm_name, show_realm_badge = _compute_save_realm_meta_from_snapshot(snapshot_copy)
        show_badge_int = 1 if show_realm_badge else 0
        now = time.time()

        cur = conn.execute(
            """INSERT INTO adventure_saves (user_id, character_id, slot_name, scenario, scene_title,
                                           narrative_snippet, current_location, saved_at, realm_name, show_realm_badge, snapshot_data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, target_char_id, final_slot_name, bundle_scenario, scene_title, narrative_snippet, current_location, now, realm_name, show_badge_int, snapshot_json),
        )
        save_id = int(cur.lastrowid)

    return {
        "status": "imported",
        "save_id": save_id,
        "slot_name": final_slot_name,
        "character_id": target_char_id,
        "character_name": str(target_char.get("name") or ""),
        "created_new_character": bool(create_new_character),
        "scenario": bundle_scenario,
        "scene_title": scene_title,
        "saved_at": now,
    }

