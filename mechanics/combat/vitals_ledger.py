"""mechanics/combat/vitals_ledger.py

Single-commit combat vitals ledger tracking per-player HP, Temp HP, and MP
transitions against effective gear-augmented caps without mutating base DB stats.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Mapping, Optional, Tuple, TypedDict

VitalsLedgerEventKind = Literal[
    "damage",
    "heal",
    "dot",
    "regen",
    "triage",
    "mp_cost",
    "mp_refund",
    "temp_hp",
    "stabilize",
]

VALID_VITALS_EVENT_KINDS: frozenset[str] = frozenset({
    "damage",
    "heal",
    "dot",
    "regen",
    "triage",
    "mp_cost",
    "mp_refund",
    "temp_hp",
    "stabilize",
})


class VitalsLedgerEntry(TypedDict):
    character_id: int
    user_id: Optional[int]
    name: str
    start_hp: int
    hp_delta: int
    end_hp: int
    start_temp_hp: int
    end_temp_hp: int
    start_mp: int
    mp_delta: int
    end_mp: int
    effective_max_hp: int
    effective_max_mp: int
    downed: bool
    sources: List[Dict[str, Any]]


def _resolve_entry_id(char: Mapping[str, Any], index: int, used: set[int]) -> int:
    raw_cid = char.get("id")
    if raw_cid is not None:
        try:
            cid = int(raw_cid)
        except (TypeError, ValueError):
            cid = -(index + 1)
    elif char.get("user_id") is not None:
        try:
            cand_uid = int(char["user_id"])
        except (TypeError, ValueError):
            cand_uid = -(index + 1)
        cid = cand_uid if cand_uid not in used else -(index + 1)
    else:
        cid = -(index + 1)
    while cid in used:
        cid -= 1
    used.add(cid)
    return cid


def create_vitals_ledger(
    player_chars: list[dict[str, Any]],
    effective_caps_by_cid: dict[int, tuple[int, int]] | None = None,
) -> dict[int, VitalsLedgerEntry]:
    """Initialize a per-player vitals ledger keyed by character_id."""
    ledger: Dict[int, VitalsLedgerEntry] = {}
    used_ids: set[int] = set()
    caps_map = effective_caps_by_cid or {}

    for idx, char in enumerate(player_chars or ()):
        if not isinstance(char, dict):
            continue
        cid = _resolve_entry_id(char, idx, used_ids)
        base_max_hp = max(1, int(char.get("max_hp") if char.get("max_hp") is not None else 100))
        base_max_mp = max(0, int(char.get("max_mp") if char.get("max_mp") is not None else 50))
        cap_pair: Optional[Tuple[int, int]] = caps_map.get(cid)
        if cap_pair is not None:
            eff_max_hp = max(1, int(cap_pair[0]))
            eff_max_mp = max(0, int(cap_pair[1]))
        else:
            eff_max_hp = base_max_hp
            eff_max_mp = base_max_mp

        start_hp = max(0, int(char.get("hp") if char.get("hp") is not None else eff_max_hp))
        start_temp_hp = max(0, int(char.get("temp_hp") or 0))
        start_mp = max(0, int(char.get("mp") if char.get("mp") is not None else eff_max_mp))
        raw_uid = char.get("user_id")
        uid_val: Optional[int] = None
        if raw_uid is not None:
            try:
                uid_val = int(raw_uid)
            except (TypeError, ValueError):
                uid_val = None

        ledger[cid] = {
            "character_id": cid,
            "user_id": uid_val,
            "name": str(char.get("name") or "Hero"),
            "start_hp": start_hp,
            "hp_delta": 0,
            "end_hp": start_hp,
            "start_temp_hp": start_temp_hp,
            "end_temp_hp": start_temp_hp,
            "start_mp": start_mp,
            "mp_delta": 0,
            "end_mp": start_mp,
            "effective_max_hp": eff_max_hp,
            "effective_max_mp": eff_max_mp,
            "downed": start_hp <= 0,
            "sources": [],
        }

    return ledger


def record_vitals_event(
    ledger: dict[int, VitalsLedgerEntry],
    character_id: int,
    *,
    kind: str,
    hp_delta: int = 0,
    temp_hp_delta: int = 0,
    mp_delta: int = 0,
    actor: str = "",
    override_hp: int | None = None,
    override_mp: int | None = None,
) -> VitalsLedgerEntry:
    """Append a vitals transition event to a character's ledger entry and recompute end state."""
    if kind not in VALID_VITALS_EVENT_KINDS:
        raise ValueError(f"Invalid vitals event kind: {kind!r}")
    cid = int(character_id)
    entry = ledger[cid]

    cur_hp = int(entry["end_hp"])
    cur_temp_hp = int(entry["end_temp_hp"])
    cur_mp = int(entry["end_mp"])
    eff_max_hp = int(entry["effective_max_hp"])
    eff_max_mp = int(entry["effective_max_mp"])
    d_hp = int(hp_delta or 0)
    d_thp = int(temp_hp_delta or 0)
    d_mp = int(mp_delta or 0)

    new_temp_hp = cur_temp_hp
    # Apply explicit negative temp_hp_delta before hp_delta < 0 so pre-absorbed combat deltas never double-absorb.
    if d_thp < 0:
        new_temp_hp = max(0, new_temp_hp + d_thp)

    if override_hp is not None:
        new_hp = max(0, min(eff_max_hp, int(override_hp)))
    elif d_hp < 0:
        damage = abs(d_hp)
        if new_temp_hp >= damage:
            new_temp_hp -= damage
            new_hp = cur_hp
        else:
            remaining = damage - new_temp_hp
            new_temp_hp = 0
            new_hp = max(0, min(eff_max_hp, cur_hp - remaining))
    else:
        new_hp = max(0, min(eff_max_hp, cur_hp + d_hp))

    if d_thp > 0:
        new_temp_hp = max(new_temp_hp, d_thp)

    if override_mp is not None:
        new_mp = max(0, min(eff_max_mp, int(override_mp)))
    else:
        new_mp = max(0, min(eff_max_mp, cur_mp + d_mp))

    entry["end_hp"] = new_hp
    entry["end_temp_hp"] = new_temp_hp
    entry["end_mp"] = new_mp
    entry["hp_delta"] = new_hp - int(entry["start_hp"])
    entry["mp_delta"] = new_mp - int(entry["start_mp"])
    entry["downed"] = new_hp <= 0
    entry["sources"].append(
        {
            "kind": kind,
            "hp_delta": new_hp - cur_hp,
            "temp_hp_delta": new_temp_hp - cur_temp_hp,
            "mp_delta": new_mp - cur_mp,
            "actor": str(actor or ""),
            "override_hp": int(override_hp) if override_hp is not None else None,
            "override_mp": int(override_mp) if override_mp is not None else None,
        }
    )
    return entry


def to_serializable_ledger(
    ledger: dict[int, VitalsLedgerEntry],
) -> dict[str, dict[str, Any]]:
    """Return a JSON-safe string-keyed deep copy of a vitals ledger."""
    out: Dict[str, Dict[str, Any]] = {}
    for cid, entry in (ledger or {}).items():
        if not isinstance(entry, dict):
            continue
        out[str(cid)] = {
            **entry,
            "sources": [dict(src) for src in (entry.get("sources") or ()) if isinstance(src, dict)],
        }
    return out
