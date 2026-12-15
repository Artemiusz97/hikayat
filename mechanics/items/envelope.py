from __future__ import annotations

import copy
import json
from typing import Any, Mapping, Sequence

ITEM_PREFIX = "[ITEM_JSON]"
ENVELOPE_PREFIXES: tuple[str, ...] = (
    "[ITEM_JSON]",
    "[GEAR_JSON]",
    "[CONSUMABLE_JSON]",
    "[SPELLBOOK_JSON]",
)


def _extract_tag_set(raw: Any) -> set[str]:
    tags: set[str] = set()
    src = raw
    if isinstance(src, str) and src.strip().startswith(("{", "[")):
        try:
            src = json.loads(src)
        except (ValueError, TypeError):
            pass
    if isinstance(src, Mapping):
        for val in src.values():
            if isinstance(val, (list, tuple, set)):
                tags.update(str(v).strip().lower() for v in val if str(v).strip())
            elif isinstance(val, str) and val.strip():
                tags.add(val.strip().lower())
    elif isinstance(src, (list, tuple, set)):
        tags.update(str(v).strip().lower() for v in src if str(v).strip())
    elif isinstance(src, str) and src.strip():
        tags.add(src.strip().lower())
    return tags


def _append_tag(meta: dict[str, Any], tag: str) -> None:
    clean_tag = str(tag or "").strip()
    if not clean_tag:
        return
    clean_low = clean_tag.lower()
    raw_tags = meta.get("tags")
    if raw_tags is None:
        meta["tags"] = [clean_tag]
        return
    if isinstance(raw_tags, list):
        if clean_low not in {str(t).strip().lower() for t in raw_tags if str(t).strip()}:
            raw_tags.append(clean_tag)
        return
    if isinstance(raw_tags, (tuple, set)):
        existing = list(raw_tags)
        if clean_low not in {str(t).strip().lower() for t in existing if str(t).strip()}:
            existing.append(clean_tag)
        meta["tags"] = existing
        return
    if isinstance(raw_tags, dict):
        if clean_low in _extract_tag_set(raw_tags):
            return
        bucket = raw_tags.get("seasonal")
        if isinstance(bucket, list):
            bucket.append(clean_tag)
        else:
            raw_tags["seasonal"] = [clean_tag]


def normalize_legacy_item_metadata(
    meta: Mapping[str, Any] | None,
    item: Mapping[str, Any] | None = None,
    *,
    scenario: str | None = None,
    gender: str | None = None,
    is_child: bool = False,
) -> dict[str, Any]:
    """Return a defensively normalized copy of parsed item metadata (self-healing legacy saves)."""
    if not isinstance(meta, Mapping):
        return {}
    out: dict[str, Any] = copy.deepcopy(dict(meta))

    # 1. Weapon multiplier fallback (`damage_mult` -> `multiplier`)
    if ("multiplier" not in out or out.get("multiplier") is None) and out.get("damage_mult") is not None:
        try:
            out["multiplier"] = float(out["damage_mult"])
        except (TypeError, ValueError):
            pass

    # 2. Deduplicate legacy cloned `social_modifiers` and redundant `stat_modifiers["dt"]`
    stat_mods_raw = out.get("stat_modifiers") if isinstance(out.get("stat_modifiers"), Mapping) else None
    social_mods_raw = out.get("social_modifiers") if isinstance(out.get("social_modifiers"), Mapping) else None
    stat_mods: dict[str, Any] = dict(stat_mods_raw) if stat_mods_raw is not None else {}
    social_mods: dict[str, Any] = dict(social_mods_raw) if social_mods_raw is not None else {}

    is_store_or_seasonal = bool(
        out.get("seasonal_tag") or out.get("festival_limited") or out.get("store_category")
    )
    if stat_mods and social_mods:
        for sk in list(social_mods.keys()):
            if sk in stat_mods and (social_mods[sk] == stat_mods[sk] or is_store_or_seasonal):
                social_mods.pop(sk, None)

    try:
        base_dt_val = int(out.get("base_dt") or out.get("dt") or 0)
    except (TypeError, ValueError):
        base_dt_val = 0
    if base_dt_val > 0:
        if "dt" in stat_mods:
            stat_mods.pop("dt", None)
        if "dt" in social_mods:
            social_mods.pop("dt", None)

    if stat_mods_raw is not None:
        out["stat_modifiers"] = stat_mods
    if social_mods_raw is not None:
        out["social_modifiers"] = social_mods

    # 3. Delegate slot healing to Layer-2 slot engine (lazy import prevents cycles)
    item_map = item if isinstance(item, Mapping) else {}
    raw_slot = str(out.get("slot") or item_map.get("slot") or "").strip()
    raw_itype = str(out.get("item_type") or item_map.get("item_type") or "").strip()
    tags_low = _extract_tag_set(out.get("tags")) | _extract_tag_set(item_map.get("tags"))

    is_legacy_outerwear = raw_slot.lower() == "outerwear" or raw_itype.lower() == "outerwear"
    is_legacy_lingerie = raw_slot.lower() == "lingerie" or (
        raw_itype.lower() == "lingerie" and raw_slot in ("", "Lingerie")
    )
    if is_legacy_outerwear:
        if raw_itype.lower() in ("", "outerwear"):
            out["item_type"] = "Clothing"
        _append_tag(out, "outerwear")
    elif is_legacy_lingerie:
        _append_tag(out, "lingerie")

    if raw_slot or raw_itype:
        from mechanics.items.equipment.slots import (
            _classify_undergarment_kind,
            _collect_tags,
            _resolve_meta,
            migrate_legacy_slot_for_item,
        )

        probe: dict[str, Any] = dict(item_map)
        probe.pop("metadata", None)
        probe.pop("effect", None)
        probe.update(out)
        if "equipped" in item_map:
            probe["equipped"] = item_map["equipped"]
        eff_scenario = scenario if scenario is not None else "nsfw_isekai_fantasy"
        eff_gender = gender if gender is not None else ("Female" if scenario is None else "Male")
        migrated_slot, keep_equipped = migrate_legacy_slot_for_item(
            probe,
            scenario=eff_scenario,
            gender=eff_gender,
            is_child=is_child,
        )
        if migrated_slot:
            out["slot"] = migrated_slot
            if is_legacy_lingerie and migrated_slot == "Accessory 1":
                out["item_type"] = "Accessory"
        elif not keep_equipped:
            probe_meta = _resolve_meta(probe)
            probe_tags = _collect_tags(probe, probe_meta)
            probe_ug_kind = _classify_undergarment_kind(probe, probe_meta, probe_tags)
            if (
                is_legacy_lingerie
                or raw_slot.lower() in ("bra", "underwear", "lingerie")
                or probe_ug_kind in ("bra", "underwear")
                or (scenario is not None and raw_itype.lower() in ("bra", "underwear", "lingerie"))
            ):
                out["slot"] = ""

    tags_low |= _extract_tag_set(out.get("tags"))
    if tags_low & {"umbrella_passive", "parasol_passive", "warmer_passive"}:
        if not bool(item_map.get("equipped")):
            out["slot"] = ""
            if str(out.get("item_type") or raw_itype).strip().lower() in ("accessory", "misc", ""):
                out["item_type"] = "Misc"

    return out


def extract_item_envelope(
    item: Mapping[str, Any] | None,
    *,
    prefixes: Sequence[str] = ENVELOPE_PREFIXES,
    merge_effect_and_metadata: bool = False,
    normalize: bool = True,
) -> dict[str, Any]:
    """Extract structured JSON metadata from item['metadata'] and/or item['effect'] envelope."""
    if not isinstance(item, Mapping):
        return {}

    parsed: dict[str, Any] = {}
    raw_meta = item.get("metadata")
    if isinstance(raw_meta, Mapping) and not merge_effect_and_metadata:
        parsed = dict(raw_meta)
    else:
        eff = str(item.get("effect") or "").strip()
        for prefix in prefixes:
            if eff.startswith(prefix):
                try:
                    loaded = json.loads(eff[len(prefix):])
                    if isinstance(loaded, Mapping):
                        parsed.update(loaded)
                except (ValueError, TypeError):
                    pass
                break
        if isinstance(raw_meta, Mapping):
            parsed.update(raw_meta)

    if not parsed:
        return {}
    return normalize_legacy_item_metadata(parsed, item) if normalize else parsed


def serialize_item(data: dict) -> str:
    """Serializes item metadata into [ITEM_JSON]{...} format."""
    return f"{ITEM_PREFIX}{json.dumps(data, separators=(',', ':'))}"


def parse_item(item: dict) -> dict:
    """Reads the effect field and returns a unified dict."""
    if not item or not isinstance(item, dict):
        return {}
    return extract_item_envelope(item, prefixes=(ITEM_PREFIX,))


def is_item_json(item: dict) -> bool:
    """Returns True if the item is encoded with the ITEM_PREFIX."""
    if not item or not isinstance(item, dict):
        return False
    effect = str(item.get("effect", ""))
    return effect.startswith(ITEM_PREFIX)
