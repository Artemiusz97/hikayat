"""Single-prefix starting prop builder and co-op grant helper for Living Starting Hooks."""
from __future__ import annotations

import copy
import json
from collections.abc import Mapping, Sequence
from typing import Any

import db
from mechanics.items.consumables.metadata import serialize_consumable_metadata
from mechanics.items.envelope import ENVELOPE_PREFIXES, ITEM_PREFIX, serialize_item
from mechanics.narrative.hooks.schema import HookPropResult

_CONSUMABLE_PREFIX = "[CONSUMABLE_JSON]"
_VALID_PROP_KINDS: frozenset[str] = frozenset({"key_item", "quick_belt", "portable_prop"})
_PORTABLE_ITEM_TYPES: dict[str, str] = {"tool": "tool", "misc": "misc"}
_CONSUMABLE_SPEC_KEYS: tuple[str, ...] = (
    "tier",
    "tactical_kind",
    "purpose_tags",
    "effect_tags",
    "damage",
    "inflict_status",
    "cure_status",
    "hp_restore",
    "mp_restore",
    "buffs",
)
_STR_LIST_KEYS: frozenset[str] = frozenset(
    {"purpose_tags", "effect_tags", "inflict_status", "cure_status"}
)
_NON_NEG_INT_KEYS: frozenset[str] = frozenset({"damage", "hp_restore", "mp_restore"})


def _coerce_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _coerce_non_neg_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return max(0, val)


def _coerce_tier(raw: Any) -> int:
    if isinstance(raw, bool) or raw is None:
        return 3
    try:
        tier = int(raw)
    except (TypeError, ValueError):
        return 3
    return max(1, min(3, tier))


def _coerce_str_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        cleaned = raw.strip()
        return [cleaned] if cleaned else []
    if not isinstance(raw, Sequence) or isinstance(raw, (bytes, bytearray)):
        return []
    out: list[str] = []
    for entry in raw:
        cleaned = str(entry or "").strip()
        if cleaned:
            out.append(cleaned)
    return out


def _extract_party_member_ids(entry: Any) -> tuple[int | None, int | None]:
    """Return `(user_id, character_id)` from tuple, list, or dict party entries."""
    user_id: int | None = None
    char_id: int | None = None
    char_dict: Mapping[str, Any] | None = None

    if isinstance(entry, (tuple, list)):
        if len(entry) >= 1 and isinstance(entry[0], Mapping):
            char_dict = entry[0]
            user_id = _coerce_positive_int(char_dict.get("user_id"))
            if user_id is None and len(entry) >= 2:
                user_id = _coerce_positive_int(entry[1])
        elif len(entry) >= 1:
            user_id = _coerce_positive_int(entry[0])
            if len(entry) >= 2 and isinstance(entry[1], Mapping):
                char_dict = entry[1]
    elif isinstance(entry, Mapping):
        char_dict = entry
        user_id = _coerce_positive_int(entry.get("user_id"))

    if char_dict is not None:
        char_id = _coerce_positive_int(char_dict.get("id"))
        if char_id is None:
            char_id = _coerce_positive_int(char_dict.get("character_id"))

    return user_id, char_id


def _build_consumable_effect(raw_prop: Mapping[str, Any]) -> str:
    """Serialize `quick_belt` metadata strictly using `parse_item_effect()` keys."""
    nested = raw_prop.get("consumable_spec")
    spec: Mapping[str, Any] = nested if isinstance(nested, Mapping) else {}
    meta: dict[str, Any] = {}

    for key in _CONSUMABLE_SPEC_KEYS:
        if key in spec:
            val = spec.get(key)
        elif key in raw_prop:
            val = raw_prop.get(key)
        else:
            continue

        if key == "tier":
            meta["tier"] = _coerce_tier(val)
        elif key == "tactical_kind":
            t_kind = str(val or "").strip().lower()
            if t_kind:
                meta["tactical_kind"] = t_kind
        elif key in _STR_LIST_KEYS:
            items = _coerce_str_list(val)
            if items:
                meta[key] = items
        elif key in _NON_NEG_INT_KEYS:
            num = _coerce_non_neg_int(val)
            if num is not None and num > 0:
                meta[key] = num
        elif key == "buffs" and isinstance(val, Mapping) and val:
            meta["buffs"] = copy.deepcopy(dict(val))

    meta.setdefault("tier", 3)
    return serialize_consumable_metadata(meta)


def _extract_plain_or_envelope_dict(raw_prop: Mapping[str, Any]) -> dict[str, Any]:
    """Extract clean non-prefixed metadata for `[ITEM_JSON]` serialization."""
    payload: dict[str, Any] = {}
    raw_effect = raw_prop.get("effect")
    raw_desc = str(raw_prop.get("description") or "").strip()

    if isinstance(raw_effect, Mapping):
        payload.update(copy.deepcopy(dict(raw_effect)))
    elif isinstance(raw_effect, str):
        eff_str = raw_effect.strip()
        matched_prefix = ""
        for prefix in ENVELOPE_PREFIXES:
            if eff_str.startswith(prefix):
                matched_prefix = prefix
                break
        if matched_prefix:
            remainder = eff_str[len(matched_prefix):].strip()
            try:
                loaded = json.loads(remainder)
            except (ValueError, TypeError):
                loaded = None
            if isinstance(loaded, Mapping):
                payload.update(copy.deepcopy(dict(loaded)))
            elif remainder and not raw_desc:
                raw_desc = remainder
        elif eff_str and not raw_desc:
            raw_desc = eff_str

    if raw_desc:
        payload["description"] = raw_desc

    raw_tags = raw_prop.get("tags")
    if raw_tags is not None and "tags" not in payload:
        tag_list = _coerce_str_list(raw_tags)
        if tag_list:
            payload["tags"] = tag_list

    return payload


def _build_item_effect(raw_prop: Mapping[str, Any], *, kind: str, item_type: str) -> str:
    """Serialize `key_item` or `portable_prop` as a single `[ITEM_JSON]` envelope."""
    payload = _extract_plain_or_envelope_dict(raw_prop)
    payload["item_type"] = item_type
    if kind == "key_item":
        payload["is_key_item"] = True
    return serialize_item(payload)


def _load_existing_grants(session: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Collect existing `opening_starting_prop_grants` from `session['extra']` and top level."""
    sources: list[Any] = []
    extra = session.get("extra")
    if isinstance(extra, Mapping) and isinstance(extra.get("opening_starting_prop_grants"), list):
        sources.append(extra.get("opening_starting_prop_grants"))
    if isinstance(session.get("opening_starting_prop_grants"), list):
        sources.append(session.get("opening_starting_prop_grants"))

    merged: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, int | None, str, str]] = set()
    for src in sources:
        for row in src:
            if not isinstance(row, Mapping):
                continue
            uid = _coerce_positive_int(row.get("user_id"))
            name = str(row.get("name") or "").strip()
            if uid is None or not name:
                continue
            cid = _coerce_positive_int(row.get("character_id"))
            kind = str(row.get("kind") or "portable_prop").strip().lower()
            if kind not in _VALID_PROP_KINDS:
                kind = "portable_prop"
            dedup_key = (uid, cid, name.lower(), kind)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            merged.append(
                {
                    "user_id": uid,
                    "character_id": cid,
                    "name": name,
                    "kind": kind,
                }
            )
    return merged


def _already_granted(
    grants: Sequence[Mapping[str, Any]],
    *,
    user_id: int,
    character_id: int | None,
    prop_name: str,
) -> bool:
    name_low = prop_name.lower()
    for entry in grants:
        if entry.get("user_id") != user_id:
            continue
        if str(entry.get("name") or "").strip().lower() != name_low:
            continue
        existing_cid = entry.get("character_id")
        if existing_cid is None or character_id is None or existing_cid == character_id:
            return True
    return False


def _record_grants(
    session: dict[str, Any],
    grants: list[dict[str, Any]],
    *,
    host_prop_name: str,
    session_id: int | None,
) -> None:
    extra_dict = session.get("extra")
    if not isinstance(extra_dict, dict):
        extra_dict = {}
        session["extra"] = extra_dict

    extra_dict["opening_starting_prop_grants"] = grants
    session["opening_starting_prop_grants"] = grants

    extra_payload: dict[str, Any] = {"opening_starting_prop_grants": grants}
    if host_prop_name:
        extra_dict["opening_starting_prop_name"] = host_prop_name
        session["opening_starting_prop_name"] = host_prop_name
        extra_payload["opening_starting_prop_name"] = host_prop_name

    if session_id is not None:
        db.update_session(session_id, extra=extra_payload)


def grant_hook_starting_prop(
    session: dict[str, Any],
    party: Sequence[Any],
    hook_ctx: Mapping[str, Any],
    *,
    scen_key: str = "",
) -> list[HookPropResult]:
    """Grant a hook's starting prop using single-prefix envelopes and co-op rules.

    - `quick_belt`: `[CONSUMABLE_JSON]` (`item_type="consumable"`) to all valid party members.
    - `key_item`: `[ITEM_JSON]` (`item_type="Key Item"`) host-only (`party[0]`).
    - `portable_prop` (default): `[ITEM_JSON]` (`item_type` preserving `"tool"`/`"misc"`) host-only.
    """
    _ = scen_key  # reserved for downstream scenario-scoped prop tuning
    if not isinstance(hook_ctx, Mapping) or not party:
        return []
    raw_prop = hook_ctx.get("starting_prop")
    if not isinstance(raw_prop, Mapping):
        return []
    prop_name = str(raw_prop.get("name") or "").strip()
    if not prop_name:
        return []

    raw_kind = str(raw_prop.get("kind") or "portable_prop").strip().lower()
    kind = raw_kind if raw_kind in _VALID_PROP_KINDS else "portable_prop"
    qty = max(1, _coerce_positive_int(raw_prop.get("qty")) or 1)

    if kind == "quick_belt":
        item_type = "consumable"
        envelope_prefix = _CONSUMABLE_PREFIX
        effect_str = _build_consumable_effect(raw_prop)
        indexed_targets: list[tuple[int, Any]] = list(enumerate(party))
    elif kind == "key_item":
        item_type = "Key Item"
        envelope_prefix = ITEM_PREFIX
        effect_str = _build_item_effect(raw_prop, kind=kind, item_type=item_type)
        indexed_targets = [(0, party[0])]
    else:
        raw_itype = str(raw_prop.get("item_type") or "tool").strip().lower()
        item_type = _PORTABLE_ITEM_TYPES.get(raw_itype, "tool")
        envelope_prefix = ITEM_PREFIX
        effect_str = _build_item_effect(raw_prop, kind=kind, item_type=item_type)
        indexed_targets = [(0, party[0])]

    session_id = _coerce_positive_int(session.get("id")) if isinstance(session, Mapping) else None
    grants = _load_existing_grants(session) if isinstance(session, Mapping) else []
    results: list[HookPropResult] = []
    any_new_grant = False
    host_prop_name = ""

    for idx, entry in indexed_targets:
        user_id, char_id = _extract_party_member_ids(entry)
        if user_id is None:
            continue

        if _already_granted(grants, user_id=user_id, character_id=char_id, prop_name=prop_name):
            results.append(
                HookPropResult(
                    name=prop_name,
                    kind=kind,
                    item_type=item_type,
                    user_id=user_id,
                    character_id=char_id,
                    granted=False,
                    envelope_prefix=envelope_prefix,
                    qty=qty,
                )
            )
            continue

        inserted_any = False
        for _ in range(qty):
            row_id = db.add_item(
                user_id=user_id,
                name=prop_name,
                item_type=item_type,
                effect=effect_str,
                force=True,
                character_id=char_id,
                session_id=session_id,
            )
            if row_id is not None:
                inserted_any = True

        if inserted_any:
            any_new_grant = True
            grants.append(
                {
                    "user_id": user_id,
                    "character_id": char_id,
                    "name": prop_name,
                    "kind": kind,
                }
            )
            if idx == 0:
                host_prop_name = prop_name

        results.append(
            HookPropResult(
                name=prop_name,
                kind=kind,
                item_type=item_type,
                user_id=user_id,
                character_id=char_id,
                granted=inserted_any,
                envelope_prefix=envelope_prefix,
                qty=qty,
            )
        )

    if any_new_grant and isinstance(session, dict):
        _record_grants(
            session,
            grants,
            host_prop_name=host_prop_name,
            session_id=session_id,
        )

    return results


__all__ = ["grant_hook_starting_prop"]
