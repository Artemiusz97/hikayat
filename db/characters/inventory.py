from __future__ import annotations
import db
import json
import logging
import math
import time
from typing import Any, Mapping
from content import character_data as cd
from ..core import UnitOfWork, get_conn, is_in_readonly_uow, uow_cache_get, uow_cache_set, uow_fast_copy

log = logging.getLogger(__name__)

def _canonicalize_spell_id_list(raw_ids: Any) -> list[str]:
    from mechanics.magic.spells.catalog import canonicalize_spell_id

    if isinstance(raw_ids, str):
        try:
            raw_ids = json.loads(raw_ids) if raw_ids.strip() else []
        except Exception:
            return []
    if not isinstance(raw_ids, (list, tuple, set)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_ids:
        canon = canonicalize_spell_id(str(item or "").strip())
        if canon and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


def _sanitize_spell_progress_map(raw_progress: Any) -> dict[str, Any]:
    from mechanics.magic.spells.catalog import canonicalize_spell_id

    if isinstance(raw_progress, str):
        try:
            raw_progress = json.loads(raw_progress) if raw_progress.strip() else {}
        except Exception:
            raw_progress = {}
    progress = dict(raw_progress) if isinstance(raw_progress, Mapping) else {}

    if isinstance(progress.get("inscribed_spell_runes"), Mapping):
        clean_inscribed: dict[str, list[str]] = {}
        for raw_k, raw_v in progress["inscribed_spell_runes"].items():
            ck = canonicalize_spell_id(str(raw_k or "").strip())
            if not ck or not isinstance(raw_v, (list, tuple, set)):
                continue
            dedup_runes: list[str] = []
            seen_r: set[str] = set()
            for r in raw_v:
                r_low = str(r or "").strip().lower()
                if r_low and r_low not in seen_r:
                    seen_r.add(r_low)
                    dedup_runes.append(r_low)
            clean_inscribed[ck] = dedup_runes
        progress["inscribed_spell_runes"] = clean_inscribed

    if isinstance(progress.get("spell_reforge_counts"), Mapping):
        clean_counts: dict[str, int] = {}
        for raw_k, raw_v in progress["spell_reforge_counts"].items():
            ck = canonicalize_spell_id(str(raw_k or "").strip())
            if not ck:
                continue
            try:
                clean_counts[ck] = clean_counts.get(ck, 0) + max(0, int(raw_v or 0))
            except (TypeError, ValueError):
                clean_counts[ck] = clean_counts.get(ck, 0)
        progress["spell_reforge_counts"] = clean_counts

    for list_key in ("pinned_spells", "equipped_granted_spells", "empowered_granted_spells", "innate_spells"):
        if list_key in progress and isinstance(progress.get(list_key), (list, tuple, set)):
            progress[list_key] = _canonicalize_spell_id_list(progress[list_key])

    if "pinned_quick_belt_keys" in progress:
        progress["pinned_quick_belt_keys"] = _sanitize_quick_belt_pin_keys(progress.get("pinned_quick_belt_keys"))

    return progress


_MAX_QUICK_BELT_PINS = 4


def _normalize_quick_belt_pin_token(raw_key: Any) -> str:
    text = str(raw_key or "").strip().lower()
    if not text:
        return ""
    if "|" in text:
        return "|".join(" ".join(part.strip().split()) for part in text.split("|"))
    return " ".join(text.split())


def _sanitize_quick_belt_pin_keys(raw_keys: Any) -> list[str]:
    if isinstance(raw_keys, str):
        try:
            raw_keys = json.loads(raw_keys) if raw_keys.strip() else []
        except Exception:
            return []
    if not isinstance(raw_keys, (list, tuple, set)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for entry in raw_keys:
        norm = _normalize_quick_belt_pin_token(entry)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        out.append(norm)
        if len(out) >= _MAX_QUICK_BELT_PINS:
            break
    return out


def get_pinned_quick_belt_keys(char: Mapping[str, Any] | None) -> list[str]:
    """Return up to 4 deduplicated Quick-Belt pin keys from ``char['skill_progress']``."""
    if not isinstance(char, Mapping):
        return []
    raw_prog = char.get("skill_progress")
    if isinstance(raw_prog, Mapping):
        progress = dict(raw_prog)
    else:
        progress = get_skill_progress(dict(char))
    return _sanitize_quick_belt_pin_keys(progress.get("pinned_quick_belt_keys"))


def get_learned_spells(
    user_id: int,
    char: dict | None = None,
    *,
    character_id: int | None = None,
    session_id: int | None = None,
) -> list[str]:
    if char is None:
        char = _resolve_target_char(
            user_id,
            character_id=character_id,
            session_id=session_id,
            include_overrides=False,
        )
    if not char:
        return []
    raw = char.get("learned_spells", "[]")
    return _canonicalize_spell_id_list(raw)

def learn_spell(
    user_id: int,
    spell_id: str,
    spell_data: dict | None = None,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    from mechanics.magic.spells.catalog import canonicalize_spell_id

    canon_id = canonicalize_spell_id(str(spell_id or "").strip())
    if not canon_id:
        return False
    with UnitOfWork() as conn:
        char = _resolve_target_char(
            user_id,
            char=char,
            character_id=character_id,
            session_id=session_id,
            include_overrides=False,
        )
        if not char:
            return False
        if spell_data and isinstance(spell_data, dict):
            sp_copy = dict(spell_data)
            if sp_copy.get("id"):
                sp_copy["id"] = canonicalize_spell_id(str(sp_copy["id"]).strip()) or canon_id
            else:
                sp_copy["id"] = canon_id
            save_procedural_spell(sp_copy)
        spells = get_learned_spells(user_id, char=char)
        if canon_id in spells:
            return False
        spells.append(canon_id)
        conn.execute("UPDATE characters SET learned_spells=? WHERE id=?", (json.dumps(spells), char["id"]))
    return True

def save_procedural_spell(spell_def: dict) -> None:
    if not isinstance(spell_def, dict) or not spell_def.get("id"):
        return
    spell_id = str(spell_def["id"]).strip()
    payload = json.dumps(spell_def)
    now = time.time()
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO procedural_spells (id, spell_data, created_at) VALUES (?, ?, ?)",
            (spell_id, payload, now)
        )

def get_procedural_spell(spell_id: str) -> dict | None:
    if not spell_id:
        return None
    with get_conn() as conn:
        row = conn.execute("SELECT spell_data FROM procedural_spells WHERE id=?", (spell_id,)).fetchone()
        if row and row["spell_data"]:
            try:
                return json.loads(row["spell_data"])
            except Exception:
                return None
    return None

def get_all_procedural_spells() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT spell_data FROM procedural_spells").fetchall()
        spells = []
        for r in rows:
            try:
                spells.append(json.loads(r["spell_data"]))
            except Exception:
                pass
        return spells

def set_learned_spells(
    user_id: int,
    spells: list[str],
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    if not (isinstance(char, dict) and char.get("id") and "learned_spells" in char):
        char = _resolve_target_char(
            user_id,
            char=char,
            character_id=character_id,
            session_id=session_id,
            include_overrides=False,
        )
    if not char:
        return False
    canon_spells = _canonicalize_spell_id_list(spells)
    sp_json = json.dumps(canon_spells)
    cur_raw = char.get("learned_spells")
    if isinstance(cur_raw, list):
        if cur_raw == canon_spells:
            return True
    elif cur_raw == sp_json:
        return True
    with get_conn() as conn:
        conn.execute(
            "UPDATE characters SET learned_spells=? WHERE id=? AND COALESCE(learned_spells, '') != ?",
            (sp_json, char["id"], sp_json),
        )
    return True

def has_learned_spell(
    user_id: int,
    spell_id: str,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    from mechanics.magic.spells.catalog import canonicalize_spell_id

    canon_id = canonicalize_spell_id(str(spell_id or "").strip())
    if not canon_id:
        return False
    spells = get_learned_spells(user_id, char=char, character_id=character_id, session_id=session_id)
    return canon_id in spells

def get_skill_progress(char: dict) -> dict:
    try:
        return json.loads(char.get("skill_progress") or "{}")
    except json.JSONDecodeError:
        return {}

def set_skill_progress(
    user_id: int,
    progress: dict,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
):
    target_cid = character_id or (int(char["id"]) if isinstance(char, dict) and char.get("id") else None)
    db.update_character_fields(
        user_id,
        session_id=session_id,
        character_id=target_cid,
        skill_progress=json.dumps(progress),
    )


def update_spell_progress(
    user_id: int,
    patch: Mapping[str, Any],
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict[str, Any]:
    """Atomically merges ``patch`` into ``characters.skill_progress`` with canonicalized spell IDs."""
    with UnitOfWork():
        target_char = _resolve_target_char(
            user_id,
            char=char,
            character_id=character_id,
            session_id=session_id,
            include_overrides=False,
        )
        if not target_char:
            return {}
        progress = get_skill_progress(target_char)
        for key, val in (patch or {}).items():
            progress[str(key)] = val
        sanitized = _sanitize_spell_progress_map(progress)
        set_skill_progress(
            user_id,
            sanitized,
            char=target_char,
            character_id=int(target_char["id"]),
            session_id=session_id,
        )
        return sanitized


def set_pinned_spells(
    user_id: int,
    pinned_ids: list[str] | tuple[str, ...] | set[str],
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> list[str]:
    """Canonicalizes, deduplicates, and persists ``skill_progress['pinned_spells']``."""
    clean_pinned = _canonicalize_spell_id_list(list(pinned_ids or ()))
    with UnitOfWork():
        updated = update_spell_progress(
            user_id,
            {"pinned_spells": clean_pinned},
            char=char,
            character_id=character_id,
            session_id=session_id,
        )
    return list(updated.get("pinned_spells") or [])


def set_pinned_quick_belt_keys(
    user_id: int,
    keys: list[str] | tuple[str, ...] | set[str],
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> list[str]:
    """Deduplicates, caps at 4, and persists ``skill_progress['pinned_quick_belt_keys']``."""
    clean_keys = _sanitize_quick_belt_pin_keys(list(keys or ()))
    with UnitOfWork():
        updated = update_spell_progress(
            user_id,
            {"pinned_quick_belt_keys": clean_keys},
            char=char,
            character_id=character_id,
            session_id=session_id,
        )
    return list(updated.get("pinned_quick_belt_keys") or [])


STACKABLE_CONSUMABLE_TYPES = {"potion", "food", "drink", "consumable", "throwable", "remedy", "elixir", "tactical", "coating"}


def compute_inventory_used_slots(items: list[dict]) -> int:
    """Computes backpack slot usage excluding equipped items, with 5x virtual stacking for identical unequipped consumables (D9)."""
    total = 0
    stack_counts: dict[tuple[str, str, str, int], int] = {}
    for item in (items or []):
        if not isinstance(item, dict):
            continue
        if bool(item.get("equipped") or item.get("is_equipped")):
            continue
        raw_cost = int(item["slot_cost"]) if item.get("slot_cost") is not None else 1
        if raw_cost <= 0:
            continue
        it_type_low = str(item.get("item_type") or "").strip().lower()
        if it_type_low in STACKABLE_CONSUMABLE_TYPES:
            key = (
                str(item.get("name") or "").strip().lower(),
                it_type_low,
                str(item.get("effect") or "").strip(),
                raw_cost,
            )
            stack_counts[key] = stack_counts.get(key, 0) + 1
        else:
            total += raw_cost
    for (_name, _itype, _eff, unit_cost), cnt in stack_counts.items():
        total += math.ceil(cnt / 5) * unit_cost
    return total


def is_over_capacity_fast(
    user_id: int,
    items: list[dict] | None,
    *,
    char: dict | None = None,
    session_id: int | None = None,
) -> bool:
    """Returns True when unequipped backpack slots strictly exceed inventory capacity (fast-path skips DB when used <= 30)."""
    used = compute_inventory_used_slots(items or [])
    if used <= 30:
        return False
    cap = db.get_character_inventory_capacity(user_id, char=char, session_id=session_id)
    return bool(used > cap)


def can_add_item(
    user_id: int,
    slot_cost: int = 1,
    name: str = "",
    item_type: str = "",
    effect: str = "",
    char: dict | None = None,
    *,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    if char is None:
        char = _resolve_target_char(user_id, character_id=character_id, session_id=session_id)
    if not char:
        return True
    cap = db.get_character_inventory_capacity(user_id, char=char, session_id=session_id)
    existing = get_inventory(user_id, char=char, session_id=session_id)
    raw_cost = int(slot_cost) if slot_cost is not None else 1
    if raw_cost <= 0:
        return True
    if name or item_type:
        candidate = {
            "name": name,
            "item_type": item_type,
            "effect": effect,
            "slot_cost": raw_cost,
            "equipped": 0,
        }
        return compute_inventory_used_slots(existing + [candidate]) <= cap
    return (compute_inventory_used_slots(existing) + raw_cost) <= cap


def can_add_items(
    user_id: int,
    candidates: list[dict],
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    """Checks whether all candidate items fit simultaneously, honoring 5x virtual consumable stacking."""
    if char is None:
        char = _resolve_target_char(user_id, character_id=character_id, session_id=session_id)
    if not char or not candidates:
        return True
    cap = db.get_character_inventory_capacity(user_id, char=char, session_id=session_id)
    existing = get_inventory(user_id, char=char, session_id=session_id)
    normalized: list[dict] = []
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        raw_cost = int(cand["slot_cost"]) if cand.get("slot_cost") is not None else 1
        if raw_cost <= 0:
            continue
        normalized.append(
            {
                "name": str(cand.get("name") or ""),
                "item_type": str(cand.get("item_type") or ""),
                "effect": str(cand.get("effect") or ""),
                "slot_cost": raw_cost,
                "equipped": 0,
            }
        )
    if not normalized:
        return True
    return compute_inventory_used_slots(existing + normalized) <= cap


def add_item(
    user_id: int,
    name: str,
    item_type: str,
    effect: str = "",
    slot_cost: int = 1,
    force: bool = False,
    char: dict | None = None,
    is_quest_locked: int = 0,
    linked_quest_id: str = "",
    is_pact_locked: int = 0,
    linked_contract_key: str = "",
    *,
    character_id: int | None = None,
    session_id: int | None = None,
) -> int | None:
    if char is None:
        char = _resolve_target_char(user_id, character_id=character_id, session_id=session_id)
    char_id = character_id or _extract_char_id(char)
    if not force and char:
        if not can_add_item(
            user_id,
            slot_cost=slot_cost,
            name=name,
            item_type=item_type,
            effect=effect,
            char=char,
            character_id=char_id,
            session_id=session_id,
        ):
            return None
    if not is_quest_locked:
        try:
            from mechanics.world.locations.spirit_realm.folklore_veil import is_folklore_permission_token_name
            if is_folklore_permission_token_name(name):
                is_quest_locked = 1
        except Exception:
            pass
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO inventory (user_id, character_id, name, item_type, effect, slot_cost, is_quest_locked, linked_quest_id, is_pact_locked, linked_contract_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                user_id,
                char_id,
                name,
                item_type,
                effect,
                slot_cost,
                int(bool(is_quest_locked)),
                str(linked_quest_id or ""),
                int(bool(is_pact_locked)),
                str(linked_contract_key or ""),
            ),
        )
        return cur.lastrowid


def set_item_quest_lock(
    user_id: int,
    quest_id: str,
    locked: int = 0,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> int:
    """Unlocks or locks inventory items bound to a specific quest_id for a target character."""
    char = _resolve_target_char(
        user_id,
        char=char,
        character_id=character_id,
        session_id=session_id,
        include_overrides=False,
    )
    char_id = char["id"] if char else None
    if not quest_id:
        return 0
    with get_conn() as conn:
        if char_id is not None:
            cur = conn.execute(
                "UPDATE inventory SET is_quest_locked = ? WHERE (character_id = ? OR (character_id IS NULL AND user_id = ?)) AND linked_quest_id = ?",
                (int(bool(locked)), char_id, user_id, str(quest_id)),
            )
        else:
            cur = conn.execute(
                "UPDATE inventory SET is_quest_locked = ? WHERE user_id = ? AND linked_quest_id = ?",
                (int(bool(locked)), user_id, str(quest_id)),
            )
        return cur.rowcount

def _sync_post_equipment_mutation(
    user_id: int,
    changed_slot: str | None = None,
    *,
    extra_changed_slots: set[str] | frozenset[str] | None = None,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    raise_on_error: bool = True,
) -> None:
    """Runs physical-state garment/holding sync and equipped anomalous spell sync inside the caller's UnitOfWork."""
    _sync_equipment_to_physical_state(
        user_id,
        changed_slot=changed_slot,
        extra_changed_slots=extra_changed_slots,
        char=char,
        character_id=character_id,
        session_id=session_id,
        raise_on_error=raise_on_error,
    )
    from mechanics.items.anomalous_gear import sync_equipped_anomalous_spells
    try:
        try:
            sync_equipped_anomalous_spells(
                user_id,
                char=char,
                character_id=character_id,
                session_id=session_id,
                raise_on_error=raise_on_error,
            )
        except TypeError:
            try:
                sync_equipped_anomalous_spells(user_id, raise_on_error=raise_on_error)
            except TypeError:
                sync_equipped_anomalous_spells(user_id)
    except Exception as e:
        if raise_on_error:
            raise
        log.warning("Failed syncing anomalous spells for user %s: %s", user_id, e, exc_info=True)


def _extract_char_id(char: dict | None) -> int | None:
    if not char:
        return None
    raw = char.get("id") if isinstance(char, dict) else (char["id"] if hasattr(char, "keys") and "id" in char.keys() else None)
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _resolve_target_char(
    user_id: int,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    include_overrides: bool = True,
) -> dict | None:
    raw_cid = character_id or _extract_char_id(char)
    target_cid = int(raw_cid) if raw_cid else None
    if target_cid:
        resolved = db.get_character_by_id(int(target_cid), include_overrides=include_overrides)
        if resolved:
            return resolved
    if session_id is not None:
        return db.get_character(user_id, session_id=session_id, include_overrides=include_overrides)
    return db.get_character(user_id, include_overrides=include_overrides)


def remove_item_by_name(
    user_id: int,
    name: str,
    force: bool = False,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    target_clean = (name or "").strip().lower()
    if not target_clean:
        return False

    with UnitOfWork():
        target_char = (
            char
            if (isinstance(char, dict) and char.get("id"))
            else _resolve_target_char(
                user_id,
                char=char,
                character_id=character_id,
                session_id=session_id,
                include_overrides=False,
            )
        )
        if not target_char:
            return False
        char_id = target_char["id"]

        was_equipped = False
        removed_slot: str | None = None
        removed = False
        with get_conn() as conn:
            # 1. Exact case-insensitive match
            row = conn.execute(
                "SELECT id, name, equipped, slot, is_quest_locked, is_pact_locked FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND LOWER(name)=? LIMIT 1",
                (char_id, user_id, target_clean)
            ).fetchone()

            # 2. Substring match
            if not row:
                rows = conn.execute(
                    "SELECT id, name, equipped, slot, is_quest_locked, is_pact_locked FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?)",
                    (char_id, user_id)
                ).fetchall()
                for r in rows:
                    r_name = str(r["name"] or "").strip().lower()
                    if target_clean in r_name or r_name in target_clean:
                        row = r
                        break

                # 3. Token overlap match
                if not row:
                    target_tokens = set(target_clean.split()) - {"a", "an", "the", "of", "in", "my", "your", "lost", "item"}
                    best_match = None
                    best_score = 0
                    for r in rows:
                        r_tokens = set(str(r["name"] or "").strip().lower().split())
                        overlap = len(target_tokens & r_tokens)
                        if overlap > best_score:
                            best_score = overlap
                            best_match = r
                    if best_match and best_score >= 1:
                        row = best_match

            if row:
                if bool(row["is_pact_locked"]):
                    return False
                if not force and bool(row["is_quest_locked"]):
                    return False
                was_equipped = bool(row["equipped"])
                removed_slot = row["slot"]
                cur = conn.execute("DELETE FROM inventory WHERE id=?", (row["id"],))
                removed = cur.rowcount > 0

        if removed and was_equipped:
            _sync_post_equipment_mutation(
                user_id,
                changed_slot=removed_slot,
                char=target_char,
                character_id=target_char["id"],
                session_id=session_id,
                raise_on_error=True,
            )
        return removed


def remove_item(
    user_id: int,
    item_id: int,
    force: bool = False,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
    with UnitOfWork():
        target_char = (
            char
            if (isinstance(char, dict) and char.get("id"))
            else _resolve_target_char(
                user_id,
                char=char,
                character_id=character_id,
                session_id=session_id,
                include_overrides=False,
            )
        )
        if not target_char:
            return False
        was_equipped = False
        removed_slot: str | None = None
        removed = False
        with get_conn() as conn:
            row = conn.execute(
                "SELECT id, equipped, slot, is_quest_locked, is_pact_locked FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (item_id, target_char["id"], user_id),
            ).fetchone()
            if not row or bool(row["is_pact_locked"]) or (not force and bool(row["is_quest_locked"])):
                return False
            was_equipped = bool(row["equipped"])
            removed_slot = row["slot"]
            cur = conn.execute(
                "DELETE FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (item_id, target_char["id"], user_id),
            )
            removed = cur.rowcount > 0

        if removed and was_equipped:
            _sync_post_equipment_mutation(
                user_id,
                changed_slot=removed_slot,
                char=target_char,
                character_id=target_char["id"],
                session_id=session_id,
                raise_on_error=True,
            )
        return removed


def atomic_merchant_purchase(
    user_id: int,
    name: str,
    item_type: str,
    effect: str,
    slot_cost: int,
    price: int,
    *,
    char: dict | None = None,
    character_id: int | None = None,
) -> int:
    """Atomically verifies gold & capacity, deducts gold, and inserts the purchased item inside a single UnitOfWork."""
    with UnitOfWork():
        target_char = _resolve_target_char(user_id, char=char, character_id=character_id)
        if not target_char:
            raise LookupError("Character not found")
        target_cid = int(target_char["id"])
        eff_price = max(0, int(price or 0))
        if eff_price > 0 and int(target_char.get("gold", 0) or 0) < eff_price:
            raise ValueError(f"Not enough gold! Need {eff_price}g, have {target_char.get('gold', 0)}g.")
        if not can_add_item(user_id, slot_cost, name, item_type, effect, char=target_char):
            raise ValueError("Inventory is full!")
        if eff_price > 0:
            updated = db.apply_hp_mp_delta(user_id, gold_delta=-eff_price, character_id=target_cid)
            if updated is None:
                raise RuntimeError(f"Failed to deduct purchase price for user {user_id}")
        item_id = add_item(user_id, name, item_type=item_type, effect=effect, slot_cost=slot_cost, char=target_char)
        if not item_id:
            raise ValueError("Inventory is full!")
        return int(item_id)


def atomic_merchant_purchase_many(
    user_id: int,
    name: str,
    item_type: str,
    effect: str,
    slot_cost: int,
    total_price: int,
    quantity: int = 1,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> list[int]:
    """Atomically verifies gold & 5x-stacked capacity, deducts `total_price` once, and inserts `quantity` rows."""
    qty = int(quantity or 1)
    if qty < 1:
        raise ValueError("Quantity must be at least 1.")
    unit_cost = int(slot_cost) if slot_cost is not None else 1
    candidate = {
        "name": name,
        "item_type": item_type,
        "effect": effect,
        "slot_cost": unit_cost,
        "equipped": 0,
    }
    with UnitOfWork():
        target_char = _resolve_target_char(
            user_id, char=char, character_id=character_id, session_id=session_id
        )
        if not target_char:
            raise LookupError("Character not found")
        target_cid = int(target_char["id"])
        eff_total = max(0, int(total_price or 0))
        if eff_total > 0 and int(target_char.get("gold", 0) or 0) < eff_total:
            raise ValueError(f"Not enough gold! Need {eff_total}g, have {target_char.get('gold', 0)}g.")
        if not can_add_items(
            user_id,
            [candidate] * qty,
            char=target_char,
            character_id=target_cid,
            session_id=session_id,
        ):
            raise ValueError("Inventory is full!")
        if eff_total > 0:
            updated = db.apply_hp_mp_delta(user_id, gold_delta=-eff_total, character_id=target_cid)
            if updated is None:
                raise RuntimeError(f"Failed to deduct purchase price for user {user_id}")
        item_ids: list[int] = []
        for _ in range(qty):
            item_id = add_item(
                user_id,
                name,
                item_type=item_type,
                effect=effect,
                slot_cost=unit_cost,
                force=True,
                char=target_char,
                character_id=target_cid,
                session_id=session_id,
            )
            if not item_id:
                raise ValueError("Inventory is full!")
            item_ids.append(int(item_id))
        return item_ids


def sell_inventory_items_bulk(
    user_id: int,
    item_payouts: list[tuple[int, int]],
    *,
    char: dict | None = None,
    character_id: int | None = None,
) -> int:
    """Atomically sells multiple eligible unequipped items in one UnitOfWork; returns 0 with no mutation on any invalid entry."""
    from mechanics.items import is_digital_item, is_key_item

    if not item_payouts:
        return 0
    seen_ids: set[int] = set()
    parsed: list[tuple[int, int]] = []
    for raw_pair in item_payouts:
        if not isinstance(raw_pair, (tuple, list)) or len(raw_pair) != 2:
            return 0
        try:
            iid = int(raw_pair[0])
            payout = int(raw_pair[1])
        except (TypeError, ValueError):
            return 0
        if iid <= 0 or payout < 0 or iid in seen_ids:
            return 0
        seen_ids.add(iid)
        parsed.append((iid, payout))

    ids = [iid for iid, _ in parsed]
    placeholders = ",".join("?" for _ in ids)
    total_payout = sum(payout for _, payout in parsed)

    with UnitOfWork():
        target_char = _resolve_target_char(user_id, char=char, character_id=character_id)
        if not target_char:
            return 0
        target_cid = int(target_char["id"])
        with get_conn() as conn:
            rows = conn.execute(
                f"""SELECT id, name, item_type, effect, equipped, is_quest_locked, is_pact_locked
                    FROM inventory
                    WHERE id IN ({placeholders})
                      AND (character_id=? OR (character_id IS NULL AND user_id=?))""",
                [*ids, target_cid, user_id],
            ).fetchall()
            if len(rows) != len(ids):
                return 0
            for row in rows:
                row_dict = dict(row)
                if (
                    bool(row_dict.get("equipped"))
                    or bool(row_dict.get("is_quest_locked"))
                    or bool(row_dict.get("is_pact_locked"))
                    or is_key_item(row_dict)
                    or is_digital_item(row_dict)
                ):
                    return 0
            cur = conn.execute(
                f"""DELETE FROM inventory
                    WHERE id IN ({placeholders})
                      AND (character_id=? OR (character_id IS NULL AND user_id=?))""",
                [*ids, target_cid, user_id],
            )
            if cur.rowcount != len(ids):
                raise RuntimeError("Bulk sell rowcount mismatch; rolling back transaction.")
        if total_payout > 0:
            updated = db.apply_hp_mp_delta(user_id, gold_delta=total_payout, character_id=target_cid)
            if updated is None:
                raise RuntimeError(f"Failed to credit bulk resale payout for user {user_id}")
        return total_payout


def sell_inventory_item(
    user_id: int,
    item_id: int,
    price: int,
    *,
    char: dict | None = None,
    character_id: int | None = None,
) -> bool:
    """Atomically removes an eligible unequipped inventory item and credits `price` gold inside a single UnitOfWork."""
    from mechanics.items import is_digital_item, is_key_item

    payout = max(0, int(price or 0))
    with UnitOfWork():
        target_char = _resolve_target_char(user_id, char=char, character_id=character_id)
        if not target_char:
            return False
        target_cid = int(target_char["id"])
        with get_conn() as conn:
            row = conn.execute(
                """SELECT id, name, item_type, effect, equipped, is_quest_locked, is_pact_locked
                   FROM inventory
                   WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))""",
                (item_id, target_cid, user_id),
            ).fetchone()
            if not row:
                return False
            row_dict = dict(row)
            if (
                bool(row_dict.get("equipped"))
                or bool(row_dict.get("is_quest_locked"))
                or bool(row_dict.get("is_pact_locked"))
                or is_key_item(row_dict)
                or is_digital_item(row_dict)
            ):
                return False
            cur = conn.execute(
                "DELETE FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (item_id, target_cid, user_id),
            )
            if cur.rowcount <= 0:
                return False
        if payout != 0:
            updated = db.apply_hp_mp_delta(user_id, gold_delta=payout, character_id=target_cid)
            if updated is None:
                raise RuntimeError(f"Failed to credit resale payout for user {user_id}")
        return True

def _resolve_char_id_fast(
    conn,
    user_id: int,
    *,
    session_id: int | None = None,
) -> int | None:
    canon_uid = db.resolve_canonical_user_id(user_id)
    if session_id is not None:
        row = conn.execute(
            """SELECT c.id FROM characters c
               JOIN sessions s ON s.character_id = c.id
               WHERE s.id = ? AND c.user_id = ?
               LIMIT 1""",
            (int(session_id), canon_uid),
        ).fetchone()
        if not row:
            row = conn.execute(
                """SELECT id FROM characters
                   WHERE user_id = ? AND active_session_id = ?
                   ORDER BY is_active DESC, id DESC
                   LIMIT 1""",
                (canon_uid, int(session_id)),
            ).fetchone()
        if row:
            return int(row["id"])
    row = conn.execute("SELECT id FROM characters WHERE user_id=? AND is_active=1 LIMIT 1", (canon_uid,)).fetchone()
    if not row:
        row = conn.execute("SELECT id FROM characters WHERE user_id=? ORDER BY id DESC LIMIT 1", (canon_uid,)).fetchone()
        if row and not is_in_readonly_uow():
            conn.execute("UPDATE characters SET is_active=1 WHERE id=?", (row["id"],))
    return int(row["id"]) if row else None


def get_inventory(user_id: int, char: dict | None = None, *, session_id: int | None = None) -> list[dict]:
    char_id = _extract_char_id(char) if char is not None else None
    sid_norm = int(session_id) if session_id is not None else None
    if char is None:
        uid_int = int(user_id or 0)
        for cand_uid in (uid_int, int(db.resolve_canonical_user_id(user_id) or 0)):
            if not cand_uid:
                continue
            for ck in (
                ("character", cand_uid, sid_norm, None),
                ("character", cand_uid, sid_norm, "off"),
                ("character", cand_uid, sid_norm, "max"),
                ("character", cand_uid, sid_norm, "min"),
            ):
                hit_c, cached_c = uow_cache_get(ck)
                if hit_c and isinstance(cached_c, dict) and cached_c.get("id") is not None:
                    char_id = int(cached_c["id"])
                    break
            if char_id is not None:
                break
    if char_id is not None:
        cache_key = ("inventory", int(user_id or 0), int(char_id))
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?)",
                (char_id, user_id),
            ).fetchall()
            res = [dict(r) for r in rows]
            uow_cache_set(cache_key, res, conn=conn, copy_value=True)
            return res
    if char is not None:
        return []
    with get_conn() as conn:
        char_id = _resolve_char_id_fast(conn, user_id, session_id=session_id)
        if char_id is None:
            return []
        cache_key = ("inventory", int(user_id or 0), int(char_id))
        hit, cached = uow_cache_get(cache_key, conn=conn)
        if hit:
            return uow_fast_copy(cached)
        rows = conn.execute(
            "SELECT * FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?)",
            (char_id, user_id),
        ).fetchall()
        res = [dict(r) for r in rows]
        uow_cache_set(cache_key, res, conn=conn, copy_value=True)
        return res


def get_inventories_for_characters(chars: list[dict]) -> dict[int, list[dict]]:
    """Batch-loads inventory rows for multiple characters in a single SQLite query, keyed by character id."""
    valid_chars = [c for c in (chars or []) if isinstance(c, dict) and c.get("id") is not None]
    if not valid_chars:
        return {}
    char_ids = list(dict.fromkeys(int(c["id"]) for c in valid_chars))
    uids = list(dict.fromkeys(int(c["user_id"]) for c in valid_chars if c.get("user_id") is not None))
    by_char_id: dict[int, list[dict]] = {cid: [] for cid in char_ids}
    uid_to_cid: dict[int, int] = {}
    for c in valid_chars:
        if c.get("user_id") is None:
            continue
        u_int = int(c["user_id"])
        c_int = int(c["id"])
        if u_int not in uid_to_cid or bool(c.get("is_active")):
            uid_to_cid[u_int] = c_int
    cids_json = json.dumps(char_ids)
    with get_conn() as conn:
        if uids:
            uids_json = json.dumps(uids)
            rows = conn.execute(
                "SELECT * FROM inventory WHERE character_id IN (SELECT value FROM json_each(?)) "
                "OR (character_id IS NULL AND user_id IN (SELECT value FROM json_each(?)))",
                (cids_json, uids_json),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM inventory WHERE character_id IN (SELECT value FROM json_each(?))",
                (cids_json,),
            ).fetchall()
    for r in rows:
        cid = r["character_id"]
        if cid is not None and int(cid) in by_char_id:
            by_char_id[int(cid)].append(dict(r))
        elif cid is None and r["user_id"] is not None:
            mapped = uid_to_cid.get(int(r["user_id"]))
            if mapped is not None:
                by_char_id[mapped].append(dict(r))
    return by_char_id

def _resolve_char_session_gating_context(
    conn: Any,
    char: dict[str, Any],
    session_id: int | None = None,
) -> tuple[int | None, str, str, str, bool]:
    """Return `(active_sid, sess_status, scenario, gender, is_child)` for equipment gating."""
    from mechanics.characters.rosters.origin_mode import is_child_player_profile

    active_sid_raw = session_id or char.get("active_session_id")
    active_sid: int | None = None
    sess_status = ""
    sess_dict: dict[str, Any] = {}
    if active_sid_raw:
        s_row = conn.execute(
            "SELECT id, scenario, status, extra_json FROM sessions WHERE id=?",
            (active_sid_raw,),
        ).fetchone()
        if s_row:
            active_sid = int(s_row["id"])
            sess_status = str(s_row["status"] or "")
            sess_dict = dict(s_row)
            raw_extra = s_row["extra_json"]
            if isinstance(raw_extra, str) and raw_extra.strip().startswith("{"):
                try:
                    parsed_extra = json.loads(raw_extra)
                    if isinstance(parsed_extra, dict):
                        for ek, ev in parsed_extra.items():
                            sess_dict.setdefault(ek, ev)
                except (TypeError, ValueError, json.JSONDecodeError):
                    pass
    current_scen = str(sess_dict.get("scenario") or char.get("scenario") or "fantasy")
    gender = str(char.get("gender") or "")
    is_child = is_child_player_profile(sess_dict, char)
    return active_sid, sess_status, current_scen, gender, is_child


def _load_current_equipment_rows(
    conn: Any,
    char_id: int,
    user_id: int,
    *,
    scenario: str = "fantasy",
    gender: str = "",
    is_child: bool = False,
) -> dict[str, dict[str, Any]]:
    """Load equipped rows keyed by canonical `EQUIPMENT_SLOTS` (defensively normalizing legacy aliases)."""
    from mechanics.items.equipment.slots import normalize_slot_alias

    rows = conn.execute(
        "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
        "AND equipped=1 AND slot IS NOT NULL ORDER BY id ASC",
        (char_id, user_id),
    ).fetchall()
    by_slot: dict[str, dict[str, Any]] = {}
    for r in rows:
        rd = dict(r)
        raw_slot = str(rd.get("slot") or "").strip()
        if raw_slot == "Shield" and str(rd.get("item_type") or "").strip().lower() == "weapon":
            canon = "Off-Hand Weapon"
        elif raw_slot in cd.EQUIPMENT_SLOTS:
            canon = raw_slot
        else:
            canon = normalize_slot_alias(
                raw_slot,
                item=rd,
                scenario=scenario,
                gender=gender,
                is_child=is_child,
            ) or raw_slot
        if canon:
            by_slot[canon] = rd
    return by_slot


def equip_item(
    user_id: int,
    item_id: int,
    slot: str,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    return_details: bool = False,
) -> dict | None:
    raw_slot = str(slot or "").strip()
    if not raw_slot:
        raise ValueError(f"'{slot}' is not a valid equipment slot.")

    from mechanics.items.clothing import can_equip_item_in_scenario
    from mechanics.items.equipment import is_two_handed, parse_equipment_metadata
    from mechanics.items.equipment.slots import (
        classify_item_valid_slots,
        is_full_body_garment,
        is_full_undergarment_set,
        normalize_slot_alias,
        resolve_equip_conflicts,
        validate_accessory_uniqueness,
    )
    from mechanics.items.seasonal_badges import is_passive_pack_item

    with UnitOfWork():
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            raise ValueError("No active character found.")
        char_id = int(char["id"])

        with get_conn() as conn:
            owned = conn.execute(
                "SELECT * FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (item_id, char_id, user_id),
            ).fetchone()
            if not owned:
                raise ValueError("That item isn't in your inventory.")
            item_dict = dict(owned)

            active_sid, sess_status, current_scen, gender, is_child = _resolve_char_session_gating_context(
                conn, char, session_id=session_id
            )

            # Canonicalize legacy slot aliases (e.g. 'Weapon' -> 'Main Weapon', 'Top' -> 'Inner Top'/'Outer Top').
            # Check explicit gating first for legacy 'Lingerie' so SFW/child/male receive the clear error message.
            if raw_slot in cd.EQUIPMENT_SLOTS:
                canon_slot = raw_slot
            else:
                if raw_slot.lower() == "lingerie":
                    allowed_ling, ling_rejection = can_equip_item_in_scenario(
                        item_dict, raw_slot, current_scen, gender=gender, is_child=is_child
                    )
                    if not allowed_ling:
                        raise ValueError(ling_rejection)
                canon_slot = normalize_slot_alias(
                    raw_slot,
                    item=item_dict,
                    scenario=current_scen,
                    gender=gender,
                    is_child=is_child,
                )
                if not canon_slot or canon_slot not in cd.EQUIPMENT_SLOTS:
                    raise ValueError(f"'{slot}' is not a valid equipment slot.")

            # 0.0 Scenario + NSFW + age + gender gating (single source of truth)
            allowed_scen, scen_rejection = can_equip_item_in_scenario(
                item_dict, canon_slot, current_scen, gender=gender, is_child=is_child
            )
            if not allowed_scen:
                raise ValueError(scen_rejection)

            # 0.1 Item type / passive pack / slot-class compatibility
            item_meta = parse_equipment_metadata(item_dict) or {}
            if is_passive_pack_item(item_dict, eq_meta=item_meta) and not bool(item_dict.get("equipped")):
                raise ValueError("This item works passively from your backpack and does not need to be equipped.")

            valid_slots = classify_item_valid_slots(
                item_dict,
                eq_meta=item_meta,
                scenario=current_scen,
                gender=gender,
                is_child=is_child,
            )
            if not valid_slots:
                raise ValueError(f"'{item_dict.get('name', 'Item')}' cannot be equipped in '{canon_slot}'.")
            if canon_slot not in valid_slots:
                valid_str = ", ".join(f"'{s}'" for s in valid_slots)
                raise ValueError(f"'{item_dict.get('name', 'Item')}' can only be equipped in {valid_str}, not '{canon_slot}'.")

            # Prevent moving an already-equipped pact-locked item out of its fused slot
            orig_slot = str(item_dict.get("slot") or "").strip() if bool(item_dict.get("equipped")) else ""
            if orig_slot and orig_slot != canon_slot and bool(item_dict.get("is_pact_locked")):
                raise ValueError(
                    f"Pact-bound symbiotic gear '{item_dict['name']}' cannot be moved out of '{orig_slot}' while its contract is active."
                )

            equipment = _load_current_equipment_rows(
                conn,
                char_id,
                user_id,
                scenario=current_scen,
                gender=gender,
                is_child=is_child,
            )

            # 0.5 Restraint Dual-Wield / Two-Handed Gate (Invariant 12)
            if canon_slot in ("Main Weapon", "Off-Hand Weapon", "Shield"):
                try:
                    cand_sid = active_sid if sess_status in ("active", "waiting") else None
                    if cand_sid is None and not (session_id or char.get("active_session_id")):
                        cand_sid = db.get_active_session_id_for_user(user_id)
                    if cand_sid:
                        import mechanics.characters.physical_state as ps
                        p_state = (
                            ps.get_actor_physical_state(cand_sid, char.get("name", "Hero"), conn=conn)
                            or ps.get_actor_physical_state(cand_sid, "player", conn=conn)
                        )
                        if p_state:
                            other_hand_slots = ("Off-Hand Weapon", "Shield") if canon_slot == "Main Weapon" else ("Main Weapon",)
                            has_other_hand = any(
                                isinstance(equipment.get(oslot), dict)
                                and int(equipment[oslot].get("id") or -1) != int(item_id)
                                for oslot in other_hand_slots
                            )
                            is_wpn = str(item_meta.get("item_type") or item_dict.get("item_type") or "").strip().lower() in ("weapon", "main weapon", "off-hand weapon")
                            if is_two_handed(item_dict) or (is_wpn and has_other_hand):
                                allowed_eq, eq_reason = ps.can_actor_travel_or_dual_wield(p_state)
                                if not allowed_eq:
                                    raise ValueError(eq_reason)
                except ValueError:
                    raise
                except Exception:
                    pass

            # 1. Validate unique accessories & Smart Auto-Swap conflicts BEFORE any SQL UPDATE
            validate_accessory_uniqueness(equipment, canon_slot, item_dict)
            displaced = resolve_equip_conflicts(equipment, canon_slot, item_dict)

            prev_occ = equipment.get(canon_slot)
            previous = (
                dict(prev_occ)
                if isinstance(prev_occ, dict) and int(prev_occ.get("id") or -1) != int(item_id)
                else None
            )

            # 2. Execute atomic unequip of all displaced items, then place candidate
            slot_by_id = {
                int(eq_row["id"]): eq_slot
                for eq_slot, eq_row in equipment.items()
                if isinstance(eq_row, dict) and eq_row.get("id") is not None
            }
            extra_changed: set[str] = set()
            for disp_row in displaced:
                disp_slot = str(disp_row.get("slot") or "").strip()
                canon_disp_slot = slot_by_id.get(int(disp_row["id"]), disp_slot) if disp_row.get("id") is not None else disp_slot
                if canon_disp_slot:
                    extra_changed.add(canon_disp_slot)
                if canon_disp_slot == "Bra" and is_full_undergarment_set(disp_row):
                    extra_changed.add("Underwear")
                if canon_disp_slot == "Inner Top" and is_full_body_garment(disp_row):
                    extra_changed.add("Bottom")
                conn.execute("UPDATE inventory SET equipped=0, slot=NULL WHERE id=?", (disp_row["id"],))
            orig_canon_slot = slot_by_id.get(int(item_id), orig_slot) if orig_slot else ""
            if orig_canon_slot and orig_canon_slot != canon_slot:
                extra_changed.add(orig_canon_slot)
                if orig_canon_slot == "Bra" and is_full_undergarment_set(item_dict):
                    extra_changed.add("Underwear")
                if orig_canon_slot == "Inner Top" and is_full_body_garment(item_dict):
                    extra_changed.add("Bottom")

            conn.execute(
                "UPDATE inventory SET equipped=1, slot=?, character_id=? WHERE id=?",
                (canon_slot, char_id, item_id),
            )

        _sync_post_equipment_mutation(
            user_id,
            changed_slot=canon_slot,
            extra_changed_slots=extra_changed,
            char=char,
            character_id=char_id,
            session_id=session_id,
            raise_on_error=True,
        )
        if return_details:
            return {
                "unequipped_previous": previous,
                "unequipped_items": displaced,
                "slot": canon_slot,
            }
        return previous


def unequip_slot(
    user_id: int,
    slot: str,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict | None:
    from mechanics.items.equipment.slots import (
        is_full_body_garment,
        is_full_undergarment_set,
        normalize_slot_alias,
    )

    raw_slot = str(slot or "").strip()
    if not raw_slot:
        raise ValueError(f"'{slot}' is not a valid equipment slot.")
    canon_slot = raw_slot if raw_slot in cd.EQUIPMENT_SLOTS else normalize_slot_alias(raw_slot)
    if not canon_slot or canon_slot not in cd.EQUIPMENT_SLOTS:
        raise ValueError(f"'{slot}' is not a valid equipment slot.")

    with UnitOfWork():
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            return None
        char_id = int(char["id"])
        extra_changed: set[str] = set()
        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
                "AND slot=? AND equipped=1",
                (char_id, user_id, canon_slot),
            ).fetchone()
            if not row and raw_slot != canon_slot:
                row = conn.execute(
                    "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
                    "AND slot=? AND equipped=1",
                    (char_id, user_id, raw_slot),
                ).fetchone()
            if not row:
                return None
            row_dict = dict(row)
            if bool(row_dict["is_pact_locked"]):
                raise ValueError(
                    f"Pact-bound symbiotic gear '{row_dict['name']}' cannot be unequipped while its contract is active."
                )
            if canon_slot == "Bra" and is_full_undergarment_set(row_dict):
                extra_changed.add("Underwear")
            if canon_slot == "Inner Top" and is_full_body_garment(row_dict):
                extra_changed.add("Bottom")
            conn.execute("UPDATE inventory SET equipped=0, slot=NULL WHERE id=?", (row_dict["id"],))
        _sync_post_equipment_mutation(
            user_id,
            changed_slot=canon_slot,
            extra_changed_slots=extra_changed,
            char=char,
            character_id=char_id,
            session_id=session_id,
            raise_on_error=True,
        )
        return row_dict


def swap_weapon_hands(
    user_id: int,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict[str, Any]:
    """Atomically swap Main Weapon and Off-Hand Weapon (staging through NULL to satisfy the unique index)."""
    from mechanics.items.equipment.slots import _get_weapon_handedness

    with UnitOfWork():
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            raise ValueError("No active character found.")
        char_id = int(char["id"])
        new_main: dict[str, Any] | None = None
        new_off: dict[str, Any] | None = None

        with get_conn() as conn:
            main_row = conn.execute(
                "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
                "AND slot='Main Weapon' AND equipped=1",
                (char_id, user_id),
            ).fetchone()
            off_row = conn.execute(
                "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
                "AND slot='Off-Hand Weapon' AND equipped=1",
                (char_id, user_id),
            ).fetchone()
            shield_row = conn.execute(
                "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
                "AND slot='Shield' AND equipped=1",
                (char_id, user_id),
            ).fetchone()

            if not main_row and not off_row:
                return {"main_weapon": None, "off_hand_weapon": None}

            if main_row and bool(main_row["is_pact_locked"]):
                raise ValueError(
                    f"Cannot swap pact-bound weapon '{main_row['name']}' from 'Main Weapon' while its contract is active."
                )
            if off_row and bool(off_row["is_pact_locked"]):
                raise ValueError(
                    f"Cannot swap pact-bound weapon '{off_row['name']}' from 'Off-Hand Weapon' while its contract is active."
                )

            if main_row:
                handedness = _get_weapon_handedness(dict(main_row))
                if handedness in ("2H", "Versatile"):
                    raise ValueError(
                        f"Cannot swap {handedness} weapon '{main_row['name']}' into 'Off-Hand Weapon'."
                    )

            if main_row and off_row:
                # Stage Main Weapon through NULL so idx_inventory_char_equipped_slot never collides
                conn.execute("UPDATE inventory SET slot=NULL WHERE id=?", (main_row["id"],))
                conn.execute(
                    "UPDATE inventory SET slot='Main Weapon', character_id=? WHERE id=?",
                    (char_id, off_row["id"]),
                )
                conn.execute(
                    "UPDATE inventory SET slot='Off-Hand Weapon', character_id=? WHERE id=?",
                    (char_id, main_row["id"]),
                )
                new_main = {**dict(off_row), "slot": "Main Weapon", "character_id": char_id}
                new_off = {**dict(main_row), "slot": "Off-Hand Weapon", "character_id": char_id}
            elif off_row:
                conn.execute(
                    "UPDATE inventory SET slot='Main Weapon', character_id=? WHERE id=?",
                    (char_id, off_row["id"]),
                )
                new_main = {**dict(off_row), "slot": "Main Weapon", "character_id": char_id}
                new_off = None
            else:
                assert main_row is not None
                if shield_row:
                    raise ValueError(
                        f"Cannot move '{main_row['name']}' into 'Off-Hand Weapon' while '{shield_row['name']}' occupies 'Shield'."
                    )
                conn.execute(
                    "UPDATE inventory SET slot='Off-Hand Weapon', character_id=? WHERE id=?",
                    (char_id, main_row["id"]),
                )
                new_main = None
                new_off = {**dict(main_row), "slot": "Off-Hand Weapon", "character_id": char_id}

        _sync_post_equipment_mutation(
            user_id,
            changed_slot="Main Weapon",
            extra_changed_slots={"Off-Hand Weapon"},
            char=char,
            character_id=char_id,
            session_id=session_id,
            raise_on_error=True,
        )
        return {"main_weapon": new_main, "off_hand_weapon": new_off}


def _extract_flat_item_tags(meta: dict | None, item: dict | None = None) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    for src in ((item or {}).get("tags"), (meta or {}).get("tags")):
        if isinstance(src, dict):
            vals = [v for bucket in src.values() for v in (bucket if isinstance(bucket, (list, tuple, set)) else [bucket])]
        elif isinstance(src, (list, tuple, set)):
            vals = list(src)
        else:
            vals = []
        for raw_v in vals:
            clean_v = str(raw_v or "").strip().lower()
            if clean_v and clean_v not in seen:
                seen.add(clean_v)
                tags.append(clean_v)
    return tags


def _merge_flat_tags(*tag_lists: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for tlist in tag_lists:
        for tag in tlist:
            if tag not in seen:
                seen.add(tag)
                merged.append(tag)
    return merged


def _sync_equipment_to_physical_state(
    user_id: int,
    changed_slot: str | None = None,
    *,
    extra_changed_slots: set[str] | frozenset[str] | None = None,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    raise_on_error: bool = False,
) -> None:
    """Invariant 5: Synchronizes equipped weapon holding and 1:1 garment layers without stripping migrated undergarments on general resync."""
    try:
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            return
        cand_sid = session_id or char.get("active_session_id")
        if not cand_sid:
            return
        active_sid = None
        current_scen = str(char.get("scenario") or "fantasy")
        gender = str(char.get("gender") or "")
        is_child = False
        in_combat = False
        with get_conn() as conn:
            s_row = conn.execute(
                "SELECT id, status, scenario, extra_json, nearby_enemies_json FROM sessions WHERE id=?",
                (cand_sid,),
            ).fetchone()
            if s_row and s_row["status"] in ("active", "waiting"):
                active_sid = int(s_row["id"])
                sess_dict = dict(s_row)
                raw_extra = s_row["extra_json"]
                if isinstance(raw_extra, str) and raw_extra.strip().startswith("{"):
                    try:
                        parsed_extra = json.loads(raw_extra)
                        if isinstance(parsed_extra, dict):
                            for ek, ev in parsed_extra.items():
                                sess_dict.setdefault(ek, ev)
                    except (TypeError, ValueError, json.JSONDecodeError):
                        pass
                current_scen = str(sess_dict.get("scenario") or current_scen)
                from mechanics.characters.rosters.origin_mode import is_child_player_profile
                is_child = is_child_player_profile(sess_dict, char)
                try:
                    raw_enemies = s_row["nearby_enemies_json"]
                    parsed_enemies = json.loads(raw_enemies) if isinstance(raw_enemies, str) and raw_enemies.strip() else []
                    has_live_enemy = False
                    if isinstance(parsed_enemies, list):
                        for en in parsed_enemies:
                            if not isinstance(en, dict):
                                continue
                            en_st = str(en.get("status") or "").strip().lower()
                            en_hp = en.get("hp", en.get("current_hp", 1))
                            try:
                                hp_pos = int(en_hp if en_hp is not None else 1) > 0
                            except (TypeError, ValueError):
                                hp_pos = True
                            if hp_pos and en_st not in ("dead", "defeated", "fled", "incapacitated"):
                                has_live_enemy = True
                                break
                    if has_live_enemy:
                        from content import scenario_data as _sd_inv
                        in_combat = bool(_sd_inv.is_mechanic_enabled(current_scen, "tactical_combat"))
                except (TypeError, ValueError, json.JSONDecodeError):
                    in_combat = False
            elif not is_in_readonly_uow():
                conn.execute("UPDATE characters SET active_session_id=NULL WHERE id=?", (char["id"],))
        if not active_sid:
            return
        equipment = get_equipment(user_id, char=char, session_id=active_sid)
        import mechanics.characters.physical_state as ps
        from mechanics.characters.persona.core import is_male_gender
        from mechanics.items.equipment import parse_equipment_metadata
        from mechanics.items.equipment.slots import (
            derive_armor_coverage,
            is_full_body_garment,
            is_full_undergarment_set,
            is_undergarment_slots_enabled,
        )

        mutated_slots: set[str] = set(extra_changed_slots or ())
        if changed_slot:
            mutated_slots.add(changed_slot)

        player_name = str(char.get("name") or "Hero").strip() or "Hero"
        existing_actor = None
        with get_conn() as conn:
            row = conn.execute(
                "SELECT actor_name FROM actor_physical_states WHERE session_id=? AND LOWER(actor_name)=LOWER(?) LIMIT 1",
                (active_sid, player_name),
            ).fetchone()
            if not row:
                player_rows = conn.execute(
                    "SELECT actor_name FROM actor_physical_states WHERE session_id=? AND (actor_type='player' OR canonical_key='player') LIMIT 2",
                    (active_sid,),
                ).fetchall()
                if len(player_rows) == 1 and player_rows[0]["actor_name"]:
                    row = player_rows[0]
            if row and row["actor_name"]:
                player_name = row["actor_name"]
            existing_actor = ps.get_actor_physical_state(active_sid, player_name, conn=conn)

        main_w = equipment.get("Main Weapon")
        off_w = equipment.get("Off-Hand Weapon")
        shield = equipment.get("Shield")
        state_patch: dict[str, Any] = {"actor_type": "player"}

        held_names = [
            str(it["name"])
            for it in (main_w, off_w, shield)
            if isinstance(it, dict) and it.get("name")
        ]
        weapon_slot_mutated = bool(mutated_slots & {"Main Weapon", "Off-Hand Weapon", "Shield"})
        is_full_sync = bool(changed_slot is None or not existing_actor)
        if in_combat:
            if held_names:
                state_patch["holding"] = " & ".join(held_names)
            elif weapon_slot_mutated or is_full_sync:
                state_patch["holding"] = "Empty hands"
        elif not existing_actor:
            state_patch["holding"] = "Empty hands"
        elif weapon_slot_mutated:
            prev_hold = str(existing_actor.get("holding") or "").strip()
            if not held_names:
                if not ps.normalize_holding_is_empty(prev_hold) and ps.classify_holding_kind(prev_hold) != "portable_prop":
                    state_patch["holding"] = "Empty hands"
            else:
                if not ps.normalize_holding_is_empty(prev_hold) and ps.classify_holding_kind(prev_hold) == "weapon":
                    state_patch["holding"] = " & ".join(held_names)

        # Outfit-swap hygiene outside combat clears stale wet/bloodied conditions
        if not in_combat and bool(mutated_slots & {"Inner Top", "Bottom", "Outer Top", "Armor"}):
            state_patch["is_bloodied"] = 0
            state_patch["is_wet"] = 0

        arm = equipment.get("Armor")
        outer_top = equipment.get("Outer Top")
        inner_top = equipment.get("Inner Top")
        bot = equipment.get("Bottom")
        head = equipment.get("Head")
        face = equipment.get("Face")
        gloves = equipment.get("Gloves")
        shoes = equipment.get("Shoes")
        bra = equipment.get("Bra")
        underwear = equipment.get("Underwear")

        arm_meta = parse_equipment_metadata(arm) if isinstance(arm, dict) else {}
        outer_top_meta = parse_equipment_metadata(outer_top) if isinstance(outer_top, dict) else {}
        inner_top_meta = parse_equipment_metadata(inner_top) if isinstance(inner_top, dict) else {}
        bot_meta = parse_equipment_metadata(bot) if isinstance(bot, dict) else {}
        head_meta = parse_equipment_metadata(head) if isinstance(head, dict) else {}
        face_meta = parse_equipment_metadata(face) if isinstance(face, dict) else {}
        gloves_meta = parse_equipment_metadata(gloves) if isinstance(gloves, dict) else {}
        shoes_meta = parse_equipment_metadata(shoes) if isinstance(shoes, dict) else {}
        bra_meta = parse_equipment_metadata(bra) if isinstance(bra, dict) else {}
        underwear_meta = parse_equipment_metadata(underwear) if isinstance(underwear, dict) else {}

        garments: dict[str, Any] = {}
        eq_garment_tags: dict[str, list[str]] = {}
        if isinstance(existing_actor, dict):
            raw_wm = existing_actor.get("wardrobe_meta_json") or existing_actor.get("wardrobe_meta")
            if isinstance(raw_wm, str) and raw_wm.strip().startswith("{"):
                try:
                    raw_wm = json.loads(raw_wm)
                except Exception:
                    raw_wm = {}
            existing_wmeta = dict(raw_wm) if isinstance(raw_wm, dict) else {}
        else:
            existing_wmeta = {}
        prev_tag_map = existing_wmeta.get("equipped_garment_tags")
        if isinstance(prev_tag_map, dict):
            for gk, gv in prev_tag_map.items():
                if isinstance(gv, list):
                    eq_garment_tags[str(gk)] = list(gv)

        # Armor + Outer Top -> outerwear (slot-scoped: never clobber untouched live states)
        arm_coverage = derive_armor_coverage(arm, arm_meta) if isinstance(arm, dict) else ""
        if is_full_sync or bool(mutated_slots & {"Armor", "Outer Top"}):
            if arm and arm_coverage != "concealable":
                arm_name = str(arm.get("name", ""))
                if outer_top:
                    outer_name = str(outer_top.get("name", ""))
                    garments["outerwear"] = {"state": "worn", "item_name": f"{outer_name} over {arm_name}"}
                    eq_garment_tags["outerwear"] = _merge_flat_tags(
                        _extract_flat_item_tags(outer_top_meta, outer_top),
                        _extract_flat_item_tags(arm_meta, arm),
                    )
                else:
                    garments["outerwear"] = {"state": "worn", "item_name": arm_name}
                    eq_garment_tags["outerwear"] = _extract_flat_item_tags(arm_meta, arm)
            elif outer_top:
                garments["outerwear"] = {"state": "worn", "item_name": str(outer_top.get("name", ""))}
                outer_tags = _extract_flat_item_tags(outer_top_meta, outer_top)
                if arm:
                    outer_tags = _merge_flat_tags(outer_tags, _extract_flat_item_tags(arm_meta, arm))
                eq_garment_tags["outerwear"] = outer_tags
            elif arm:
                garments["outerwear"] = {"state": "worn", "item_name": str(arm.get("name", ""))}
                eq_garment_tags["outerwear"] = _extract_flat_item_tags(arm_meta, arm)
            else:
                garments["outerwear"] = {"state": "none", "item_name": ""}
                eq_garment_tags.pop("outerwear", None)

        # Inner Top -> top (slot-scoped)
        if is_full_sync or "Inner Top" in mutated_slots:
            if inner_top:
                garments["top"] = {"state": "worn", "item_name": str(inner_top.get("name", ""))}
                eq_garment_tags["top"] = _extract_flat_item_tags(inner_top_meta, inner_top)
            else:
                garments["top"] = {"state": "worn", "item_name": "Clothed"}
                eq_garment_tags.pop("top", None)

        # Bottom -> bottom (slot-scoped; also updated when full-body Inner Top mutates)
        prev_bot_val = ""
        if isinstance(existing_actor, dict):
            ex_g = existing_actor.get("clothing") if isinstance(existing_actor.get("clothing"), dict) else {}
            raw_bv = ex_g.get("bottom")
            prev_bot_val = str(raw_bv.get("item_name") if isinstance(raw_bv, dict) else raw_bv or "")
        inner_covers_bot = bool(inner_top and is_full_body_garment(inner_top, inner_top_meta))
        if (
            is_full_sync
            or "Bottom" in mutated_slots
            or ("Inner Top" in mutated_slots and (inner_covers_bot or prev_bot_val.lower().startswith("covered (")))
        ):
            if inner_covers_bot:
                garments["bottom"] = {"state": "worn", "item_name": f"Covered ({inner_top.get('name', '')})"}
                eq_garment_tags["bottom"] = _extract_flat_item_tags(inner_top_meta, inner_top)
            elif bot:
                garments["bottom"] = {"state": "worn", "item_name": str(bot.get("name", ""))}
                eq_garment_tags["bottom"] = _extract_flat_item_tags(bot_meta, bot)
            else:
                garments["bottom"] = {"state": "worn", "item_name": "Clothed"}
                eq_garment_tags.pop("bottom", None)

        # Head / Face / Gloves -> direct 1:1 (slot-scoped)
        for slot_key, garment_key, item_obj, item_meta in (
            ("Head", "head", head, head_meta),
            ("Face", "face", face, face_meta),
            ("Gloves", "gloves", gloves, gloves_meta),
        ):
            if not (is_full_sync or slot_key in mutated_slots):
                continue
            if item_obj:
                garments[garment_key] = {"state": "worn", "item_name": str(item_obj.get("name", ""))}
                eq_garment_tags[garment_key] = _extract_flat_item_tags(item_meta, item_obj)
            else:
                garments[garment_key] = {"state": "none", "item_name": ""}
                eq_garment_tags.pop(garment_key, None)

        # Shoes -> footwear (slot-scoped)
        if is_full_sync or "Shoes" in mutated_slots:
            if shoes:
                garments["footwear"] = {"state": "worn", "item_name": str(shoes.get("name", ""))}
                eq_garment_tags["footwear"] = _extract_flat_item_tags(shoes_meta, shoes)
            else:
                garments["footwear"] = {"state": "worn", "item_name": "Worn"}
                eq_garment_tags.pop("footwear", None)

        # NSFW Undergarments (Non-Stripping Legacy Rule + slot-scoped):
        # NEVER strip migrated under_top/under_bottom="Worn" on changed_slot=None or unrelated slots.
        if is_undergarment_slots_enabled(current_scen, is_child=is_child) and (
            is_full_sync or bool(mutated_slots & {"Bra", "Underwear"})
        ):
            bra_is_set = bool(bra and is_full_undergarment_set(bra, bra_meta))
            if (is_full_sync or "Bra" in mutated_slots):
                if bra:
                    garments["under_top"] = {"state": "worn", "item_name": str(bra.get("name", ""))}
                    eq_garment_tags["under_top"] = _extract_flat_item_tags(bra_meta, bra)
                    if bra_is_set:
                        garments["under_bottom"] = {"state": "worn", "item_name": str(bra.get("name", ""))}
                        eq_garment_tags["under_bottom"] = _extract_flat_item_tags(bra_meta, bra)
                elif "Bra" in mutated_slots and not is_male_gender(gender):
                    garments["under_top"] = {"state": "none", "item_name": "None (Bra-less)"}
                    eq_garment_tags.pop("under_top", None)

            if (is_full_sync or "Underwear" in mutated_slots):
                if underwear:
                    garments["under_bottom"] = {"state": "worn", "item_name": str(underwear.get("name", ""))}
                    eq_garment_tags["under_bottom"] = _extract_flat_item_tags(underwear_meta, underwear)
                elif "Underwear" in mutated_slots and not bra_is_set:
                    garments["under_bottom"] = {"state": "none", "item_name": "None (Commando)"}
                    eq_garment_tags.pop("under_bottom", None)

        existing_wmeta["equipped_garment_tags"] = eq_garment_tags
        state_patch["wardrobe_meta"] = existing_wmeta

        ps.upsert_actor_physical_state(
            active_sid,
            player_name,
            state_patch,
            garments=garments if garments else None,
        )
    except Exception as e:
        if raise_on_error:
            raise
        log.warning(f"Error syncing equipment to physical state for user {user_id}: {e}")


def get_equipment(
    user_id: int,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict:
    char_id = character_id or _extract_char_id(char)
    if char_id is None:
        resolved = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        char_id = _extract_char_id(resolved)
    if char_id is None:
        return {slot: None for slot in cd.EQUIPMENT_SLOTS}
    cache_key = ("equipment", int(user_id or 0), int(char_id))
    hit, cached = uow_cache_get(cache_key)
    if hit and isinstance(cached, dict):
        return uow_fast_copy(cached)
    with get_conn() as conn:
        hit_c, cached_c = uow_cache_get(cache_key, conn=conn)
        if hit_c and isinstance(cached_c, dict):
            return uow_fast_copy(cached_c)
        from mechanics.items.equipment.slots import normalize_slot_alias
        rows = conn.execute(
            "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) "
            "AND equipped=1 AND slot IS NOT NULL ORDER BY id ASC",
            (char_id, user_id),
        ).fetchall()
        by_slot: dict[str, dict[str, Any]] = {}
        for r in rows:
            rd = dict(r)
            raw_slot = str(rd.get("slot") or "").strip()
            if raw_slot == "Shield" and str(rd.get("item_type") or "").strip().lower() == "weapon":
                canon = "Off-Hand Weapon"
            elif raw_slot in cd.EQUIPMENT_SLOTS:
                canon = raw_slot
            else:
                canon = normalize_slot_alias(raw_slot, item=rd) or raw_slot
            if canon:
                by_slot[canon] = rd
        res = {slot: by_slot.get(slot) for slot in cd.EQUIPMENT_SLOTS}
        uow_cache_set(cache_key, res, conn=conn, copy_value=True)
        return res

def used_slots(
    user_id: int,
    char: dict | None = None,
    *,
    character_id: int | None = None,
    session_id: int | None = None,
) -> int:
    if char is None and character_id:
        char = _resolve_target_char(user_id, character_id=character_id, session_id=session_id)
    return compute_inventory_used_slots(get_inventory(user_id, char=char, session_id=session_id))


def drop_item_to_session_floor(user_id: int, item_dict: dict, session_id: int | None = None) -> bool:
    """Places a dropped inventory item onto the active room floor with preserved metadata (D20, max 10 items)."""
    if not isinstance(item_dict, dict):
        return False
    name = str(item_dict.get("name") or "").strip()
    if not name:
        return False
    sid = session_id or db.get_active_session_id_for_user(user_id)
    if not sid:
        return False
    try:
        phys_st = db.get_session_physical_state(sid) or {}
        if not isinstance(phys_st, dict):
            phys_st = {}
        dropped = list(phys_st.get("dropped_items") or [])
        dropped.append(name)
        if len(dropped) > 10:
            dropped = dropped[-10:]
        phys_st["dropped_items"] = dropped

        meta_map = dict(phys_st.get("dropped_item_meta") or {})
        meta_map[name.lower()] = {
            "name": name,
            "item_type": str(item_dict.get("item_type") or "Item"),
            "effect": str(item_dict.get("effect") or ""),
            "slot_cost": int(item_dict["slot_cost"]) if item_dict.get("slot_cost") is not None else 1,
        }
        active_lower = {str(d).strip().lower() for d in dropped if str(d).strip()}
        for k in list(meta_map.keys()):
            if k not in active_lower:
                meta_map.pop(k, None)
        phys_st["dropped_item_meta"] = meta_map
        db.update_session_physical_state(sid, phys_st, sync_tables=False)
        return True
    except Exception as e:
        log.warning(f"Failed to record floor drop for user {user_id}: {e}")
        return False


def transfer_item_between_users(
    from_user_id: int,
    to_user_id: int,
    item_id: int,
    *,
    allow_quest_locked: bool = True,
) -> tuple[bool, str, dict | None]:
    """Atomically transfers ownership of an unequipped item between two player characters."""
    if int(from_user_id) == int(to_user_id):
        return False, "Cannot transfer an item to yourself.", None

    with UnitOfWork():
        from_char = db.get_character(from_user_id)
        to_char = db.get_character(to_user_id)
        if not from_char or not to_char:
            return False, "Character not found.", None

        with get_conn() as conn:
            row = conn.execute(
                "SELECT * FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (int(item_id), from_char["id"], int(from_user_id)),
            ).fetchone()
            if not row:
                return False, "Item not found in inventory.", None

            item_dict = dict(row)
            if bool(item_dict.get("equipped")):
                return False, "Unequip the item before giving it away.", None
            if bool(item_dict.get("is_pact_locked")):
                return False, "Pact-bound items cannot be transferred.", None
            if bool(item_dict.get("is_quest_locked")) and not allow_quest_locked:
                return False, "Quest-locked items cannot be transferred.", None

            slot_cost = int(item_dict["slot_cost"]) if item_dict.get("slot_cost") is not None else 1
            if slot_cost > 0:
                if not can_add_item(
                    int(to_user_id),
                    slot_cost=slot_cost,
                    name=str(item_dict.get("name") or ""),
                    item_type=str(item_dict.get("item_type") or ""),
                    effect=str(item_dict.get("effect") or ""),
                    char=to_char,
                ):
                    target_disp = to_char.get("name") or "Target"
                    return False, f"{target_disp}'s backpack is full.", None

            cur = conn.execute(
                "UPDATE inventory SET user_id=?, character_id=?, equipped=0, slot=NULL WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (int(to_user_id), int(to_char["id"]), int(item_id), int(from_char["id"]), int(from_user_id)),
            )
            if cur.rowcount <= 0:
                return False, "Could not transfer item.", None

            updated_row = conn.execute("SELECT * FROM inventory WHERE id=?", (int(item_id),)).fetchone()
            transferred = dict(updated_row) if updated_row else item_dict
            target_disp = to_char.get("name") or "party member"
            return True, f"Transferred {item_dict.get('name', 'Item')} to {target_disp}.", transferred


def get_inventory_item_by_id(item_id: int, user_id: int | None = None) -> dict | None:
    """Fetches a single inventory item row by ID (optionally scoped to user_id)."""
    if not item_id:
        return None
    with get_conn() as conn:
        if user_id is not None:
            row = conn.execute(
                "SELECT * FROM inventory WHERE id=? AND user_id=?",
                (int(item_id), int(user_id)),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM inventory WHERE id=?",
                (int(item_id),),
            ).fetchone()
    return dict(row) if row else None


def update_inventory_item_effect(item_id: int, effect: str, user_id: int | None = None) -> bool:
    """Updates an inventory item's serialized effect/metadata string by ID."""
    if not item_id:
        return False
    with get_conn() as conn:
        if user_id is not None:
            cur = conn.execute(
                "UPDATE inventory SET effect=? WHERE id=? AND user_id=?",
                (str(effect or ""), int(item_id), int(user_id)),
            )
        else:
            cur = conn.execute(
                "UPDATE inventory SET effect=? WHERE id=?",
                (str(effect or ""), int(item_id)),
            )
    return cur.rowcount > 0


def update_inventory_item(
    user_id: int,
    item_id: int,
    *,
    name: str | None = None,
    effect: str | None = None,
    slot: str | None = None,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict | None:
    """Updates an owned inventory row in place inside UnitOfWork and syncs equipped state if equipped == 1."""
    if not item_id:
        return None
    with UnitOfWork():
        target_char = (
            char
            if (isinstance(char, dict) and char.get("id"))
            else _resolve_target_char(
                user_id,
                char=char,
                character_id=character_id,
                session_id=session_id,
                include_overrides=False,
            )
        )
        if not target_char:
            return None
        target_cid = int(target_char["id"])

        with get_conn() as conn:
            prev_row = conn.execute(
                "SELECT * FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (int(item_id), target_cid, int(user_id)),
            ).fetchone()
            if not prev_row:
                return None

            updates: list[str] = []
            params: list[Any] = []
            if name is not None:
                updates.append("name=?")
                params.append(str(name))
            if effect is not None:
                updates.append("effect=?")
                params.append(str(effect))
            if slot is not None:
                updates.append("slot=?")
                params.append(str(slot))

            if updates:
                params.extend([int(item_id), target_cid, int(user_id)])
                conn.execute(
                    f"UPDATE inventory SET {', '.join(updates)} "
                    "WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                    tuple(params),
                )

            updated_row = conn.execute(
                "SELECT * FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                (int(item_id), target_cid, int(user_id)),
            ).fetchone()

        if not updated_row:
            return None
        updated_dict = dict(updated_row)

        if bool(prev_row["equipped"]) or bool(updated_dict.get("equipped")):
            db.invalidate_uow_cache()
            prev_slot = str(prev_row["slot"]) if prev_row["slot"] else None
            new_slot = str(updated_dict.get("slot")) if updated_dict.get("slot") else None
            extra_slots = {new_slot} if new_slot and new_slot != prev_slot else None
            _sync_post_equipment_mutation(
                user_id,
                changed_slot=prev_slot or new_slot,
                extra_changed_slots=extra_slots,
                char=target_char,
                character_id=target_cid,
                session_id=session_id,
                raise_on_error=True,
            )
        return updated_dict



