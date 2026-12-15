from __future__ import annotations
import db
import json
import logging
import math
import time
from content import character_data as cd
from ..core import UnitOfWork, get_conn, is_in_readonly_uow, uow_cache_get, uow_cache_set, uow_fast_copy

log = logging.getLogger(__name__)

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
    if isinstance(raw, list):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return []

def learn_spell(
    user_id: int,
    spell_id: str,
    spell_data: dict | None = None,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> bool:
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
            save_procedural_spell(spell_data)
        spells = get_learned_spells(user_id, char=char)
        if spell_id in spells:
            return False
        spells.append(spell_id)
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
    sp_json = json.dumps(spells)
    cur_raw = char.get("learned_spells")
    if isinstance(cur_raw, list):
        if cur_raw == spells:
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
    spells = get_learned_spells(user_id, char=char, character_id=character_id, session_id=session_id)
    return spell_id in spells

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

STACKABLE_CONSUMABLE_TYPES = {"potion", "food", "drink", "consumable"}


def compute_inventory_used_slots(items: list[dict]) -> int:
    """Computes inventory slot usage with 5x virtual stacking for identical unequipped consumables (D9)."""
    total = 0
    stack_counts: dict[tuple[str, str, str, int], int] = {}
    for item in (items or []):
        if not isinstance(item, dict):
            continue
        raw_cost = int(item["slot_cost"]) if item.get("slot_cost") is not None else 1
        if raw_cost <= 0:
            continue
        is_equipped = bool(item.get("equipped"))
        it_type_low = str(item.get("item_type") or "").strip().lower()
        if not is_equipped and it_type_low in STACKABLE_CONSUMABLE_TYPES:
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
    cap = db.get_character_inventory_capacity(user_id, char=char)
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
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    raise_on_error: bool = True,
) -> None:
    """Runs physical-state garment/holding sync and equipped anomalous spell sync inside the caller's UnitOfWork."""
    _sync_equipment_to_physical_state(
        user_id,
        changed_slot=changed_slot,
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

def equip_item(
    user_id: int,
    item_id: int,
    slot: str,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict | None:
    if slot not in cd.EQUIPMENT_SLOTS:
        raise ValueError(f"'{slot}' is not a valid equipment slot.")
    from mechanics.items.equipment import is_two_handed

    with UnitOfWork():
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            raise ValueError("No active character found.")
        char_id = char["id"]

        with get_conn() as conn:
            owned = conn.execute("SELECT * FROM inventory WHERE id=? AND (character_id=? OR (character_id IS NULL AND user_id=?))",
                                  (item_id, char_id, user_id)).fetchone()
            if not owned:
                raise ValueError("That item isn't in your inventory.")
            item_dict = dict(owned)

            # 0.0 Scenario Equip Compatibility Validation (Single Source of Truth)
            from mechanics.items.clothing import can_equip_item_in_scenario
            active_sid = session_id or char.get("active_session_id")
            current_scen = None
            if active_sid:
                s_row = conn.execute("SELECT scenario FROM sessions WHERE id=?", (active_sid,)).fetchone()
                if s_row:
                    current_scen = s_row[0] if isinstance(s_row, (list, tuple)) else s_row["scenario"]
            if not current_scen:
                current_scen = char.get("scenario") or "fantasy"
            allowed_scen, scen_rejection = can_equip_item_in_scenario(item_dict, slot, current_scen)
            if not allowed_scen:
                raise ValueError(scen_rejection)

            # 0. Slot-Type Compatibility Validation
            from mechanics.items.equipment import parse_equipment_metadata
            from mechanics.items.seasonal_badges import is_passive_pack_item

            item_meta = parse_equipment_metadata(item_dict) or {}
            raw_col_type = str(item_dict.get("item_type") or "").strip().title()
            meta_type = str(item_meta.get("item_type") or "").strip().title()
            item_type = (
                meta_type
                if (raw_col_type == "Lingerie" and meta_type == "Accessory")
                else (raw_col_type or meta_type)
            )
            if is_passive_pack_item(item_dict, eq_meta=item_meta) and not bool(item_dict.get("equipped")):
                raise ValueError("This item works passively from your backpack and does not need to be equipped.")
            if item_type == "Misc" and not str(item_meta.get("archetype") or "").strip():
                raise ValueError("This item works passively from your backpack and does not need to be equipped.")
            archetype = str(item_meta.get("archetype") or "").strip().lower()

            from mechanics.items.clothing import CLOTHING_TOPS, CLOTHING_BOTTOMS
            from mechanics.items.headwear import HEADWEAR_ARCHETYPES
            from mechanics.items.gloves import GLOVE_ARCHETYPES
            from mechanics.items.shoes import SHOE_ARCHETYPES
            from mechanics.items.accessories import ACCESSORY_ARCHETYPES

            # Check combat body armor vs civilian clothing vs headwear vs weapon vs shield
            is_civilian_clothing = (item_type in ("Clothing", "Lingerie")) or (
                archetype in CLOTHING_TOPS or archetype in CLOTHING_BOTTOMS
            )
            is_headwear = (item_type in ("Headwear", "Helmet", "Head")) or (archetype in HEADWEAR_ARCHETYPES)
            is_shield = (item_type == "Shield") or (archetype in ("buckler", "heater_shield", "tower_shield", "riot_shield", "energy_shield"))
            is_accessory = (item_type == "Accessory") or (archetype in ACCESSORY_ARCHETYPES or archetype in ("ring", "amulet", "belt", "necklace", "charm", "cloak", "bracelet", "earring", "talisman"))
            is_gloves = (item_type in ("Gloves", "Handwear")) or (archetype in GLOVE_ARCHETYPES or "glove" in archetype or "gauntlet" in archetype or "mitt" in archetype)
            is_shoes = (item_type in ("Shoes", "Footwear", "Boots")) or (archetype in SHOE_ARCHETYPES or "shoe" in archetype or "boot" in archetype or "greave" in archetype)

            non_armor_types = ("Clothing", "Lingerie", "Headwear", "Helmet", "Head", "Gloves", "Handwear", "Shoes", "Footwear", "Boots", "Accessory", "Shield", "Weapon")
            non_armor_slots = ("Top", "Bottom", "Head", "Gloves", "Shoes", "Shield", "Weapon", "Accessory 1", "Accessory 2", "Accessory 3", "Accessory 4")

            is_combat_armor = (
                (item_type == "Armor")
                or (slot == "Armor" and item_meta.get("base_dt", 0) > 2)
                or (
                    item_type not in non_armor_types
                    and slot not in non_armor_slots
                    and not (is_headwear or is_gloves or is_shoes or is_accessory or is_shield or is_civilian_clothing)
                    and archetype in ("plate", "kevlar", "chainmail", "lamellar", "ceramic", "composite", "power_armor", "magic_robe", "cuirass", "leather")
                )
            )
            # Only classify as weapon via archetype/multiplier heuristics when item_type doesn't
            # already identify the item as something else (the heuristic archetype defaults to
            # "sword" for unrecognised names, which would otherwise misclassify non-weapon gear).
            _type_already_known = is_combat_armor or is_civilian_clothing or is_headwear or is_shield or is_accessory or is_gloves or is_shoes
            is_weapon = (item_type == "Weapon") or (
                not _type_already_known and (("multiplier" in item_meta) or (archetype in ("dagger", "shortsword", "wand", "pistol", "throwing", "sword", "axe", "mace", "spear", "revolver", "greatsword", "polearm", "warhammer", "staff", "bow", "crossbow", "rifle", "shotgun", "machinegun", "explosive", "katana")))
            )

            if is_combat_armor and slot not in ("Armor",):
                raise ValueError("Combat body armor can only be equipped in the dedicated 'Armor' slot.")
            if is_civilian_clothing and slot not in ("Top", "Bottom"):
                raise ValueError("Civilian clothing can only be equipped in 'Top' or 'Bottom' slots.")
            if is_headwear and slot not in ("Head",):
                raise ValueError("Headwear and helmets can only be equipped in the 'Head' slot.")
            if is_shield and slot not in ("Shield",):
                raise ValueError("Shields can only be equipped in the 'Shield' slot.")
            if is_weapon and slot not in ("Weapon", "Shield"):
                raise ValueError("Weapons can only be equipped in 'Weapon' (main-hand) or 'Shield' (off-hand) slots.")
            if is_accessory and slot not in ("Accessory 1", "Accessory 2", "Accessory 3", "Accessory 4"):
                raise ValueError("Accessories can only be equipped in 'Accessory 1-4' slots.")
            if is_gloves and slot not in ("Gloves",):
                raise ValueError("Gloves can only be equipped in the 'Gloves' slot.")
            if is_shoes and slot not in ("Shoes",):
                raise ValueError("Shoes can only be equipped in the 'Shoes' slot.")

            # 0.5 Restraint Dual-Wield / Two-Handed Gate (Invariant 12)
            if slot in ("Weapon", "Shield"):
                try:
                    cand_sid = session_id or char.get("active_session_id")
                    active_sid_check = None
                    if cand_sid:
                        s_row = conn.execute(
                            "SELECT id FROM sessions WHERE id=? AND status IN ('active', 'waiting')",
                            (cand_sid,),
                        ).fetchone()
                        if s_row:
                            active_sid_check = int(s_row["id"])
                    if active_sid_check is None and not cand_sid:
                        active_sid_check = db.get_active_session_id_for_user(user_id)
                    if active_sid_check:
                        import mechanics.characters.physical_state as ps
                        p_state = ps.get_actor_physical_state(active_sid_check, char.get("name", "Hero"), conn=conn) or ps.get_actor_physical_state(active_sid_check, "player", conn=conn)
                        if p_state:
                            has_other_hand = bool(conn.execute(
                                "SELECT 1 FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND slot=? AND equipped=1",
                                (char_id, user_id, "Shield" if slot == "Weapon" else "Weapon"),
                            ).fetchone())
                            if is_two_handed(item_dict) or (is_weapon and has_other_hand):
                                allowed_eq, eq_reason = ps.can_actor_travel_or_dual_wield(p_state)
                                if not allowed_eq:
                                    raise ValueError(eq_reason)
                except ValueError:
                    raise
                except Exception:
                    pass

            # 1. 2-Handed Weapon & Shield / Off-Hand mutual exclusion
            if slot == "Weapon" and is_two_handed(item_dict):
                # Unequip shield/off-hand if equipping a 2H weapon
                shield_row = conn.execute(
                    "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND slot='Shield' AND equipped=1",
                    (char_id, user_id)).fetchone()
                if shield_row:
                    if bool(shield_row["is_pact_locked"]):
                        raise ValueError(
                            f"Cannot displace pact-bound symbiotic gear '{shield_row['name']}' in your Shield slot while its contract is active."
                        )
                    conn.execute("UPDATE inventory SET equipped=0, slot=NULL WHERE id=?", (shield_row["id"],))
            elif slot == "Shield":
                if is_two_handed(item_dict):
                    raise ValueError("Two-handed weapons cannot be equipped in the off-hand slot.")
                # Unequip 2H weapon if equipping a shield or off-hand weapon
                weapon_row = conn.execute(
                    "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND slot='Weapon' AND equipped=1",
                    (char_id, user_id)).fetchone()
                if weapon_row and is_two_handed(dict(weapon_row)):
                    if bool(weapon_row["is_pact_locked"]):
                        raise ValueError(
                            f"Cannot displace two-handed pact-bound weapon '{weapon_row['name']}' with an off-hand item while its contract is active."
                        )
                    conn.execute("UPDATE inventory SET equipped=0, slot=NULL WHERE id=?", (weapon_row["id"],))

            # 2. Unequip whatever was previously in this slot
            previous_row = conn.execute(
                "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND slot=? AND equipped=1 AND id!=?",
                (char_id, user_id, slot, item_id)).fetchone()
            previous = dict(previous_row) if previous_row else None
            if previous:
                if bool(previous.get("is_pact_locked")):
                    raise ValueError(
                        f"Cannot overwrite pact-bound symbiotic gear '{previous['name']}' in '{slot}' while its contract is active."
                    )
                conn.execute("UPDATE inventory SET equipped=0, slot=NULL WHERE id=?", (previous["id"],))

            conn.execute("UPDATE inventory SET equipped=1, slot=?, character_id=? WHERE id=?", (slot, char_id, item_id))
        _sync_post_equipment_mutation(
            user_id,
            changed_slot=slot,
            char=char,
            character_id=char_id,
            session_id=session_id,
            raise_on_error=True,
        )
        return previous


def unequip_slot(
    user_id: int,
    slot: str,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
) -> dict | None:
    if slot not in cd.EQUIPMENT_SLOTS:
        raise ValueError(f"'{slot}' is not a valid equipment slot.")
    with UnitOfWork():
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            return None
        char_id = char["id"]
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND slot=? AND equipped=1",
                                (char_id, user_id, slot)).fetchone()
            if not row:
                return None
            if bool(row["is_pact_locked"]):
                raise ValueError(
                    f"Pact-bound symbiotic gear '{row['name']}' cannot be unequipped while its contract is active."
                )
            conn.execute("UPDATE inventory SET equipped=0, slot=NULL WHERE id=?", (row["id"],))
        _sync_post_equipment_mutation(
            user_id,
            changed_slot=slot,
            char=char,
            character_id=char_id,
            session_id=session_id,
            raise_on_error=True,
        )
        return dict(row)


_OUTERWEAR_TOP_KEYWORDS = (
    "raincoat",
    "rain coat",
    "rain jacket",
    "parka",
    "poncho",
    "coat",
    "jacket",
    "cloak",
    "trench",
    "cape",
    "duster",
    "overcoat",
    "windbreaker",
    "slicker",
    "greatcoat",
)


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


def _is_outerwear_top(item: dict | None, meta: dict | None) -> bool:
    if not isinstance(item, dict):
        return False
    m = meta if isinstance(meta, dict) else {}
    tags = set(_extract_flat_item_tags(m, item))
    if "outerwear" in tags:
        return True
    style = str(m.get("style") or "").strip().lower()
    if style == "outerwear":
        return True
    probe = f"{item.get('name') or ''} {m.get('name') or ''} {m.get('archetype') or ''}".lower()
    return any(kw in probe for kw in _OUTERWEAR_TOP_KEYWORDS)


def _sync_equipment_to_physical_state(
    user_id: int,
    changed_slot: str | None = None,
    *,
    char: dict | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    raise_on_error: bool = False,
) -> None:
    """Invariant 5: Synchronizes equipped weapon holding and garment layers to active session physical state without clobbering unrelated garment states or posture/restraints."""
    try:
        char = _resolve_target_char(user_id, char=char, character_id=character_id, session_id=session_id)
        if not char:
            return
        cand_sid = session_id or char.get("active_session_id")
        if not cand_sid:
            return
        active_sid = None
        with get_conn() as conn:
            s_row = conn.execute("SELECT id, status FROM sessions WHERE id=?", (cand_sid,)).fetchone()
            if s_row and s_row["status"] in ("active", "waiting"):
                active_sid = int(s_row["id"])
            elif not is_in_readonly_uow():
                conn.execute("UPDATE characters SET active_session_id=NULL WHERE id=?", (char["id"],))
        if not active_sid:
            return
        equipment = get_equipment(user_id, char=char, session_id=active_sid)
        import mechanics.characters.physical_state as ps
        from mechanics.items.equipment import parse_equipment_metadata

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

        main_w = equipment.get("Weapon")
        off_w = equipment.get("Shield")
        state_patch: dict = {"actor_type": "player"}

        # Auto-clear temporary held props when equipping/unequipping Weapon or Shield (or when weapons are equipped)
        if main_w and off_w:
            state_patch["holding"] = f"{main_w['name']} & {off_w['name']}"
        elif main_w:
            state_patch["holding"] = main_w["name"]
        elif off_w:
            state_patch["holding"] = off_w["name"]
        elif changed_slot in ("Weapon", "Shield", None) or not existing_actor:
            state_patch["holding"] = "Empty hands"

        arm = equipment.get("Armor")
        top = equipment.get("Top")
        bot = equipment.get("Bottom")
        shoes = equipment.get("Shoes")
        head = equipment.get("Head")

        arm_meta = parse_equipment_metadata(arm) if isinstance(arm, dict) else {}
        top_meta = parse_equipment_metadata(top) if isinstance(top, dict) else {}
        bot_meta = parse_equipment_metadata(bot) if isinstance(bot, dict) else {}
        shoes_meta = parse_equipment_metadata(shoes) if isinstance(shoes, dict) else {}
        head_meta = parse_equipment_metadata(head) if isinstance(head, dict) else {}

        garments: dict = {}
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

        top_is_outer = bool(top and _is_outerwear_top(top, top_meta))

        if arm:
            garments["outerwear"] = {"state": "worn", "item_name": arm.get("name", "")}
            eq_garment_tags["outerwear"] = _extract_flat_item_tags(arm_meta, arm)
            if top:
                garments["top"] = {"state": "worn", "item_name": top.get("name", "")}
                eq_garment_tags["top"] = _extract_flat_item_tags(top_meta, top)
            elif changed_slot in ("Top", None) or not existing_actor:
                garments["top"] = {"state": "worn", "item_name": "Clothed"}
                eq_garment_tags.pop("top", None)
        elif top and top_is_outer:
            garments["outerwear"] = {"state": "worn", "item_name": top.get("name", "")}
            eq_garment_tags["outerwear"] = _extract_flat_item_tags(top_meta, top)
            garments["top"] = {"state": "worn", "item_name": "Clothed"}
            eq_garment_tags.pop("top", None)
        else:
            if changed_slot in ("Armor", "Top", None) or not existing_actor:
                garments["outerwear"] = {"state": "none", "item_name": ""}
                eq_garment_tags.pop("outerwear", None)
            if top:
                garments["top"] = {"state": "worn", "item_name": top.get("name", "")}
                eq_garment_tags["top"] = _extract_flat_item_tags(top_meta, top)
            elif changed_slot in ("Top", None) or not existing_actor:
                garments["top"] = {"state": "worn", "item_name": "Clothed"}
                eq_garment_tags.pop("top", None)

        if bot:
            garments["bottom"] = {"state": "worn", "item_name": bot.get("name", "")}
            eq_garment_tags["bottom"] = _extract_flat_item_tags(bot_meta, bot)
        elif changed_slot in ("Bottom", None) or not existing_actor:
            garments["bottom"] = {"state": "worn", "item_name": "Clothed"}
            eq_garment_tags.pop("bottom", None)

        if shoes:
            garments["footwear"] = {"state": "worn", "item_name": shoes.get("name", "")}
            eq_garment_tags["footwear"] = _extract_flat_item_tags(shoes_meta, shoes)
        elif changed_slot in ("Shoes", None) or not existing_actor:
            garments["footwear"] = {"state": "worn", "item_name": "Worn"}
            eq_garment_tags.pop("footwear", None)

        if head:
            garments["head"] = {"state": "worn", "item_name": head.get("name", "")}
            eq_garment_tags["head"] = _extract_flat_item_tags(head_meta, head)
        elif changed_slot in ("Head", None) or not existing_actor:
            garments["head"] = {"state": "none", "item_name": ""}
            eq_garment_tags.pop("head", None)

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
        rows = conn.execute(
            "SELECT * FROM inventory WHERE (character_id=? OR (character_id IS NULL AND user_id=?)) AND equipped=1 AND slot IS NOT NULL",
            (char_id, user_id)).fetchall()
        by_slot = {r["slot"]: dict(r) for r in rows}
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



