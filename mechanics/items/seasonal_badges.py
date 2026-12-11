"""Pure Layer-2 badge and tag extraction helpers for seasonal, weather, and festival items."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping

from mechanics.items.envelope import extract_item_envelope

_PASSIVE_PACK_TAGS = frozenset({"umbrella_passive", "parasol_passive", "warmer_passive"})

_BADGE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("passive_pack", "Active in Pack", "sky"),
    ("rainproof", "Rainproof", "sky"),
    ("winter_insulated", "Winter Insulated", "cyan"),
    ("breathable", "Breathable", "emerald"),
    ("rad_sealed", "Hazard Sealed", "amber"),
    ("dries_wet", "Dries Wetness", "teal"),
    ("spirit_bazaar", "Spirit Bazaar", "violet"),
    ("festival_limited", "Festival Limited", "amber"),
    ("festival_attire", "Festival Attire", "rose"),
    ("festival_gift", "Festival Keepsake", "pink"),
    ("mystery_item", "Mystery", "purple"),
)


def _collect_normalized_tags(
    item: Mapping[str, Any] | None,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> tuple[set[str], dict[str, Any]]:
    meta = dict(eq_meta) if isinstance(eq_meta, Mapping) else {}
    if not meta:
        meta = extract_item_envelope(item)
    if isinstance(cons_meta, Mapping):
        for ck, cv in cons_meta.items():
            meta.setdefault(ck, cv)

    tags: set[str] = set()
    for holder in (item, meta):
        if not isinstance(holder, Mapping):
            continue
        raw_tags = holder.get("tags")
        if isinstance(raw_tags, str) and raw_tags.strip().startswith(("{", "[")):
            try:
                raw_tags = json.loads(raw_tags)
            except (ValueError, TypeError):
                pass
        if isinstance(raw_tags, Mapping):
            for val in raw_tags.values():
                if isinstance(val, (list, tuple, set)):
                    tags.update(str(v).strip().lower() for v in val if str(v).strip())
                elif isinstance(val, str) and val.strip():
                    tags.add(val.strip().lower())
        elif isinstance(raw_tags, (list, tuple, set)):
            tags.update(str(v).strip().lower() for v in raw_tags if str(v).strip())
        elif isinstance(raw_tags, str) and raw_tags.strip():
            tags.add(raw_tags.strip().lower())
    return tags, meta


def is_passive_pack_item(
    item: Mapping[str, Any] | None,
    eq_meta: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if an item functions passively from the backpack without equipping."""
    tags, meta = _collect_normalized_tags(item, eq_meta=eq_meta)
    return bool(tags & _PASSIVE_PACK_TAGS)


def can_item_dry_wet(
    item: Mapping[str, Any] | None,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if an item provides reusable wetness drying without being consumed."""
    tags, meta = _collect_normalized_tags(item, eq_meta=eq_meta, cons_meta=cons_meta)
    if "dries_wet" in tags:
        return True
    name_low = str((item or {}).get("name") or meta.get("name") or "").strip().lower()
    return "sports towel" in name_low or "hachimaki & towel" in name_low


def extract_seasonal_item_badges(
    item: Mapping[str, Any] | None,
    *,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> List[Dict[str, str]]:
    """Return ordered structured seasonal/weather/festival badge descriptors for an item."""
    if not isinstance(item, Mapping):
        return []
    tags, meta = _collect_normalized_tags(item, eq_meta=eq_meta, cons_meta=cons_meta)

    active_keys: set[str] = set()
    if tags & _PASSIVE_PACK_TAGS:
        active_keys.add("passive_pack")
    if tags & {"rainproof", "waterproof", "stormproof", "umbrella_passive"}:
        active_keys.add("rainproof")
    if tags & {"winter_insulated", "insulated", "thermal", "warmer_passive"}:
        active_keys.add("winter_insulated")
    if tags & {"breathable", "summer_wear", "cooling", "parasol_passive"}:
        active_keys.add("breathable")
    if tags & {"rad_sealed", "hazmat", "environmental_seal", "vacuum_sealed"}:
        active_keys.add("rad_sealed")
    if can_item_dry_wet(item, eq_meta=meta, cons_meta=cons_meta):
        active_keys.add("dries_wet")
    if bool(item.get("requires_spirit_bazaar") or meta.get("requires_spirit_bazaar") or ("spirit_bazaar" in tags)):
        active_keys.add("spirit_bazaar")
    if bool(item.get("festival_limited") or meta.get("festival_limited")):
        active_keys.add("festival_limited")
    if tags & {"festival_outfit", "festival_accessory", "festival_attire"}:
        active_keys.add("festival_attire")
    if bool(item.get("festival_gift") or meta.get("festival_gift") or ("festival_gift" in tags)):
        active_keys.add("festival_gift")
    if bool(item.get("mystery_kind") or meta.get("mystery_kind") or ("mystery_item" in tags)):
        active_keys.add("mystery_item")

    return [
        {"key": key, "label": label, "tone": tone}
        for key, label, tone in _BADGE_SPECS
        if key in active_keys
    ]


def extract_seasonal_badge_labels(
    item: Mapping[str, Any] | None,
    *,
    eq_meta: Mapping[str, Any] | None = None,
    cons_meta: Mapping[str, Any] | None = None,
) -> List[str]:
    """Return concise player-facing seasonal/weather/festival labels for compact store cards."""
    return [b["label"] for b in extract_seasonal_item_badges(item, eq_meta=eq_meta, cons_meta=cons_meta)]


def merge_normalized_stat_modifiers(meta: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Merge stat_modifiers and non-overlapping social_modifiers without double-counting legacy clones."""
    if not isinstance(meta, Mapping):
        return {}
    stat_raw = meta.get("stat_modifiers") if isinstance(meta.get("stat_modifiers"), Mapping) else {}
    soc_raw = meta.get("social_modifiers") if isinstance(meta.get("social_modifiers"), Mapping) else {}
    merged: Dict[str, Any] = dict(stat_raw)
    is_store_or_seasonal = bool(
        meta.get("seasonal_tag") or meta.get("festival_limited") or meta.get("store_category")
    )
    for sk, sv in soc_raw.items():
        if sk in merged and (merged[sk] == sv or is_store_or_seasonal):
            continue
        try:
            merged[sk] = (merged.get(sk, 0) or 0) + sv
        except TypeError:
            merged[sk] = sv
    try:
        base_dt_val = int(meta.get("base_dt") or meta.get("dt") or 0)
    except (TypeError, ValueError):
        base_dt_val = 0
    if base_dt_val > 0:
        merged.pop("dt", None)
    return merged


def format_stat_badge(stat_key: str, stat_val: Any) -> str:
    """Format a stat or resistance modifier cleanly for inventory inspection badges."""
    key_str = str(stat_key or "").strip()
    low = key_str.lower()
    if low.endswith("_res"):
        chan = low[:-4].replace("_", " ").title()
        return f"{int(float(stat_val)):+d}% {chan} Res"
    if low.endswith("_pct"):
        return f"{int(float(stat_val) * 100):+d}% {key_str[:-4].upper()}"
    return f"{float(stat_val):+g} {key_str.upper()}"


def format_equipment_stat_badges(
    eq_meta: Mapping[str, Any] | None,
    *,
    is_weapon: bool = False,
    is_narrative: bool = False,
) -> List[str]:
    """Build clean non-duplicated equipment stat badges including elemental splits and resistances."""
    if not isinstance(eq_meta, Mapping):
        return []
    badges: List[str] = []
    if is_narrative:
        badges.append("Narrative Item")
        for mk, mv in merge_normalized_stat_modifiers(eq_meta).items():
            if mv:
                badges.append(format_stat_badge(mk, mv))
        return badges

    if is_weapon:
        raw_mult = eq_meta.get("multiplier")
        if raw_mult is None:
            raw_mult = eq_meta.get("damage_mult", 1.0)
        mult = float(raw_mult or 1.0)
        crit = int(eq_meta.get("crit_bonus", 0) or 0)
        hand = eq_meta.get("handedness", "1H")
        badges.append(f"{mult:.2f}x DMG")
        if crit:
            badges.append(f"+{crit}% Crit")
        badges.append(str(hand))
        conv_pct = float(eq_meta.get("elem_convert_pct") or 0.0)
        conv_type = str(eq_meta.get("elem_convert_type") or "").strip()
        if conv_pct > 0 and conv_type:
            badges.append(f"{int(round(conv_pct * 100))}% {conv_type.title()}")

    if eq_meta.get("base_dt"):
        badges.append(f"+{int(eq_meta['base_dt'])} DT")
    if eq_meta.get("block_chance"):
        badges.append(f"+{int(eq_meta['block_chance'])}% Block")
    if eq_meta.get("is_anomalous"):
        badges.append(f"⚡ Anomalous ({str(eq_meta.get('element') or 'Arcane').title()})")
    granted_sp = eq_meta.get("granted_spell")
    if isinstance(granted_sp, dict) and granted_sp.get("name"):
        badges.append(f"✨ Grants: {granted_sp['name']}")

    for mk, mv in merge_normalized_stat_modifiers(eq_meta).items():
        if mv:
            badges.append(format_stat_badge(mk, mv))
    return badges
