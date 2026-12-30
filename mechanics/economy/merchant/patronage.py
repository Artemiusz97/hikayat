"""Per-shop Patronage progression, vendor capability matrix, casualty decay, and Buyback eviction.

Belongs here: pure Layer-2 capability gating, volume-based Patronage earning and +40/day caps,
Clerk Affinity synergy, casualty replacement halving, and highest-payout per-character Buyback
pruning. Does not belong here: SQLite persistence (`db/`) or HTTP delivery handlers (`api/`).
"""
from __future__ import annotations

from typing import Any, Literal, Mapping, Sequence

from .catalog import SPIRIT_COURT_MERCHANT_HOME_COURT

PATRONAGE_DAILY_CAP = 40
PATRONAGE_MIN_TRADE_GOLD = 15
PATRONAGE_BUY_GOLD_PER_PT = 20
PATRONAGE_SELL_GOLD_PER_PT = 40
CLERK_AFFINITY_MULTIPLIER = 1.5
BUYBACK_CAP_PER_CHARACTER = 15

PATRONAGE_TIERS: tuple[dict[str, Any], ...] = (
    {
        "rank": 0,
        "rank_label": "newcomer",
        "min_points": 0,
        "next_rank_points": 30,
        "buy_discount_pct": 0,
        "sell_bonus_pct": 0,
        "back_room_slots_unlocked": 0,
    },
    {
        "rank": 1,
        "rank_label": "regular",
        "min_points": 30,
        "next_rank_points": 90,
        "buy_discount_pct": 5,
        "sell_bonus_pct": 0,
        "back_room_slots_unlocked": 1,
    },
    {
        "rank": 2,
        "rank_label": "valued_patron",
        "min_points": 90,
        "next_rank_points": 180,
        "buy_discount_pct": 8,
        "sell_bonus_pct": 5,
        "back_room_slots_unlocked": 1,
    },
    {
        "rank": 3,
        "rank_label": "vip",
        "min_points": 180,
        "next_rank_points": None,
        "buy_discount_pct": 10,
        "sell_bonus_pct": 10,
        "back_room_slots_unlocked": 2,
    },
)

_SPIRIT_MERCHANT_TYPES: frozenset[str] = frozenset(
    {*SPIRIT_COURT_MERCHANT_HOME_COURT.keys(), "crossroads_bazaar_merchant"}
)


def get_vendor_capabilities(
    vendor_kind: str,
    *,
    merchant_type: str = "",
    is_phone_shop: bool = False,
    store_mode: str = "",
    kiosk_bypass: bool = False,
    is_spirit_enclave: bool = False,
    is_monastic_shrine: bool = False,
) -> dict[str, bool]:
    """Return the exact capability matrix for a vendor counter (Spec §4.1)."""
    vk = str(vendor_kind or "").strip().lower()
    mtype = str(merchant_type or "").strip().lower()
    smode = str(store_mode or "").strip().lower()

    if (
        is_phone_shop
        or smode in ("online_general", "school_mart")
        or mtype in ("online_merchant", "school_mart")
        or vk in ("phone", "online", "online_general", "school_mart")
    ):
        return {
            "can_haggle": False,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": False,
            "can_buyback": False,
            "can_workshop": False,
        }

    if kiosk_bypass or vk == "kiosk":
        return {
            "can_haggle": False,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": False,
            "can_buyback": False,
            "can_workshop": False,
        }

    if (
        is_monastic_shrine
        or vk in ("monastic", "monastic_shrine")
        or mtype in ("monastic_shrine", "monastic_daily")
    ):
        return {
            "can_haggle": False,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": False,
            "can_buyback": False,
            "can_workshop": False,
        }

    if vk in ("festival", "festival_stall") or mtype == "festival_stall":
        return {
            "can_haggle": False,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": False,
            "can_buyback": False,
            "can_workshop": False,
        }

    if (
        is_spirit_enclave
        or vk in ("spirit_enclave", "folklore", "spirit_stall")
        or mtype in _SPIRIT_MERCHANT_TYPES
    ):
        return {
            "can_haggle": True,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": True,
            "can_buyback": True,
            "can_workshop": True,
        }

    if (
        vk in ("quartermaster", "faction", "faction_hq")
        or mtype in ("faction_quartermaster", "club_merchant")
    ):
        return {
            "can_haggle": False,
            "has_patronage": False,
            "has_clerk_synergy": False,
            "has_back_room": False,
            "can_sell": True,
            "can_buyback": True,
            "can_workshop": True,
        }

    if vk == "roamer":
        return {
            "can_haggle": True,
            "has_patronage": True,
            "has_clerk_synergy": True,
            "has_back_room": True,
            "can_sell": True,
            "can_buyback": True,
            "can_workshop": False,
        }

    return {
        "can_haggle": True,
        "has_patronage": True,
        "has_clerk_synergy": True,
        "has_back_room": True,
        "can_sell": True,
        "can_buyback": True,
        "can_workshop": True,
    }


def compute_patronage_state(
    patronage_points: int,
    *,
    clerk_affinity: int = 0,
) -> dict[str, Any]:
    """Compute effective Patronage rank, discounts, Back-Room unlocks, and progress."""
    points = max(0, int(patronage_points or 0))
    affinity_bonus = int(round(max(0, int(clerk_affinity or 0)) * CLERK_AFFINITY_MULTIPLIER))
    effective_points = points + affinity_bonus

    selected = PATRONAGE_TIERS[0]
    for tier in PATRONAGE_TIERS:
        if effective_points >= int(tier["min_points"]):
            selected = tier

    next_pts = selected["next_rank_points"]
    if next_pts is None:
        progress_pct = 100
    else:
        span = max(1, int(next_pts) - int(selected["min_points"]))
        raw_pct = ((effective_points - int(selected["min_points"])) / span) * 100.0
        progress_pct = max(0, min(100, int(round(raw_pct))))

    return {
        "points": points,
        "affinity_bonus": affinity_bonus,
        "effective_points": effective_points,
        "rank": int(selected["rank"]),
        "rank_label": str(selected["rank_label"]),
        "next_rank_points": int(next_pts) if next_pts is not None else None,
        "progress_pct": progress_pct,
        "buy_discount_pct": int(selected["buy_discount_pct"]),
        "sell_bonus_pct": int(selected["sell_bonus_pct"]),
        "back_room_slots_unlocked": int(selected["back_room_slots_unlocked"]),
    }


def compute_trade_patronage_delta(
    kind: Literal["buy", "sell", "buyback"],
    gold_amount: int,
) -> int:
    """Compute volume-based Patronage earned for a single trade (Buyback always yields 0)."""
    amt = max(0, int(gold_amount or 0))
    kind_low = str(kind or "").strip().lower()
    if kind_low == "buyback" or amt < PATRONAGE_MIN_TRADE_GOLD:
        return 0
    if kind_low == "buy":
        return max(1, amt // PATRONAGE_BUY_GOLD_PER_PT)
    if kind_low == "sell":
        return max(1, amt // PATRONAGE_SELL_GOLD_PER_PT)
    return 0


def award_patronage_points(
    current_points: int,
    pricing_meta: dict[str, Any] | None,
    *,
    delta: int,
    current_day: int,
    bypass_daily_cap: bool = False,
) -> tuple[int, dict[str, Any], int]:
    """Apply a Patronage delta enforcing the +40 pts/shop/day positive cap and floor at 0."""
    cur = max(0, int(current_points or 0))
    day = max(0, int(current_day or 0))
    step = int(delta or 0)
    meta: dict[str, Any] = dict(pricing_meta) if isinstance(pricing_meta, Mapping) else {}

    stored_day = int(meta.get("patronage_earned_day") or 0)
    if stored_day != day:
        earned_today = 0
        meta["patronage_earned_day"] = day
        meta["patronage_earned_today"] = 0
    else:
        earned_today = max(0, int(meta.get("patronage_earned_today") or 0))

    if step == 0:
        return cur, meta, 0

    if step < 0:
        new_points = max(0, cur + step)
        applied = new_points - cur
        return new_points, meta, applied

    if bypass_daily_cap:
        applied = step
        new_points = cur + applied
    else:
        remaining = max(0, PATRONAGE_DAILY_CAP - earned_today)
        applied = min(step, remaining)
        new_points = cur + applied
        meta["patronage_earned_today"] = earned_today + applied

    return new_points, meta, applied


def apply_casualty_replacement_patronage_decay(
    patronage_points: int,
    pricing_meta: dict[str, Any] | None,
    *,
    replacement_npc_id: str | None,
) -> tuple[int, dict[str, Any], bool]:
    """Halve patronage_points once per distinct D+3 casualty replacement NPC ID."""
    cur = max(0, int(patronage_points or 0))
    meta: dict[str, Any] = dict(pricing_meta) if isinstance(pricing_meta, Mapping) else {}
    rep_id = str(replacement_npc_id or "").strip()
    if not rep_id:
        return cur, meta, False
    last_rep = str(meta.get("last_replacement_npc_id") or "").strip()
    if last_rep == rep_id:
        return cur, meta, False
    meta["last_replacement_npc_id"] = rep_id
    return cur // 2, meta, True


def _buyback_owner_key(entry: Mapping[str, Any]) -> tuple[Any, Any]:
    raw_uid = entry.get("seller_user_id")
    raw_cid = entry.get("seller_character_id")
    uid_norm: Any
    cid_norm: Any
    try:
        uid_norm = int(raw_uid) if raw_uid is not None else None
    except (TypeError, ValueError):
        uid_norm = str(raw_uid)
    try:
        cid_norm = int(raw_cid) if raw_cid is not None else None
    except (TypeError, ValueError):
        cid_norm = str(raw_cid)
    return (uid_norm, cid_norm)


def _buyback_sort_key(indexed_entry: tuple[int, Mapping[str, Any]]) -> tuple[int, int, int, int]:
    idx, entry = indexed_entry
    return (
        int(entry.get("sell_price") or 0),
        int(entry.get("sold_day") or 0),
        int(entry.get("sold_minute") or 0),
        idx,
    )


def prune_buyback_entries(
    entries: Sequence[Mapping[str, Any]],
    *,
    cap_per_character: int = BUYBACK_CAP_PER_CHARACTER,
) -> list[dict[str, Any]]:
    """Retain the top `cap_per_character` highest-payout Buyback entries per character.

    Ties are broken by `(sold_day, sold_minute, insertion_order)` descending so recent sales win.
    """
    cap = max(0, int(cap_per_character))
    if not entries or cap == 0:
        return []

    grouped: dict[tuple[Any, Any], list[tuple[int, dict[str, Any]]]] = {}
    for idx, raw_entry in enumerate(entries):
        if not isinstance(raw_entry, Mapping):
            continue
        item_copy = dict(raw_entry)
        owner = _buyback_owner_key(item_copy)
        grouped.setdefault(owner, []).append((idx, item_copy))

    kept: list[tuple[int, dict[str, Any]]] = []
    for bucket in grouped.values():
        bucket.sort(key=_buyback_sort_key, reverse=True)
        kept.extend(bucket[:cap])

    kept.sort(key=_buyback_sort_key, reverse=True)
    return [entry for _, entry in kept]
