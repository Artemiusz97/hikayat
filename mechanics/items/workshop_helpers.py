"""Cohesive pure Layer-2 helper functions for workshop previews, additive enchanting, reforging, passive switching, and mods."""
from __future__ import annotations

import copy
import hashlib
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from mechanics.combat.attributes import LEGACY_FOLDED_DT_KEYS
from mechanics.items.anomalous_gear import (
    ANOMALOUS_ELEMENTS,
    ELEMENT_OPPOSITE_PENALTY,
    _build_wearable_passive,
    _sync_anomalous_description,
    get_anomalous_grade1_passive_branches,
    restore_curse_drawback_penalty,
    upgrade_anomalous_grade,
)
from mechanics.items.equipment.affixes import (
    AFFIX_BUDGET_BY_E_TIER,
    apply_affix_stat_deltas,
    fold_affix_profiles,
    generate_affix_choices,
    resolve_weapon_role,
    roll_curated_affixes,
    strip_affix_effects,
)
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
    normalize_dual_tier_metadata,
)
from mechanics.items.equipment.tables import (
    E3_SIGNATURE_PASSIVE_BRANCHES,
    build_signature_passive,
    get_e3_signature_passive_branches,
)
from mechanics.items.mods import (
    MOD_CATALOG,
    get_compatible_mods,
    get_mod_slot_capacity,
    is_moddable_item,
    resolve_weapon_family,
    scenario_supports_mod_coexistence,
    strip_all_mods_for_awakening,
    strip_conflicting_conversion_mods,
)
from mechanics.items.naming import update_name_for_upgrade
from mechanics.items.synthesizer.matrices import (
    ELEMENT_CONVERT_KEYS,
    apply_defensive_affix_effects,
    carry_bonus_for_quality,
)
from mechanics.system.elements import (
    is_elemental_or_metaphysical,
    resolve_anomalous_element_key,
    resolve_theme_key,
)

_DEFENSIVE_SLOTS_SET: frozenset[str] = frozenset({
    "armor", "shield", "head", "face", "gloves", "shoes",
})
_PREVIEW_SCALAR_KEYS: tuple[str, ...] = (
    "base_dt",
    "base_magic_dt",
    "multiplier",
    "projectile_damage",
    "magic_weapon_mult",
    "block_chance",
    "social_affinity_bonus",
    "mp_discount",
    "armor_penetration",
)
_LEGACY_TYPE_DT_FOLDS: dict[str, tuple[str, ...]] = {
    "ballistic_weave": ("pistol_round", "scatter_shot"),
    "ceramic_insert": ("rifle_round", "high_caliber_round"),
    "anti_puncture": ("arrow", "bolt"),
    "ablative_coating": ("energy_cell", "energy"),
    "magic_dt": ("magical",),
}
_ANOMALOUS_WEARABLE_REGEN_SLOTS: frozenset[str] = frozenset({
    "Armor", "Outer Top", "Inner Top", "Top", "Head", "Face",
})
_ANOMALOUS_EVA_DEFAULT_SLOTS: frozenset[str] = frozenset({"Shoes", "Bottom"})
_PROFILE_ONLY_AFFIX_KEYS: frozenset[str] = frozenset({
    "stealth", "thermal_comfort", "carry_bonus",
})


def deterministic_seed(*parts: Any) -> int:
    """Return a stable 64-bit integer seed derived from the provided parts."""
    digest = hashlib.sha256("|".join(str(p or "") for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big")


def scenario_supports_mods(scenario: dict[str, Any] | str | None) -> bool:
    """Return True if ``scenario`` permits 1-3 slot tactical mods (tech, hybrid combinator, or anomalous)."""
    from mechanics.items.mods import _resolve_mod_genre_tags

    return bool(_resolve_mod_genre_tags(scenario))


def _is_bag_meta(meta: Mapping[str, Any]) -> bool:
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    return str(traits.get("family") or "").strip().lower() == "bag"


def _map_slot_key(slot: str, meta: Mapping[str, Any]) -> Tuple[str, Optional[str], str]:
    """Return ``(affix_slot_key, weapon_role, signature_role)``."""
    if _is_bag_meta(meta):
        return ("clothing", None, "warding")
    s_low = str(slot or "").strip().lower()
    if s_low in ("main weapon", "off-hand weapon", "weapon"):
        return ("weapon", resolve_weapon_role(meta), "weapon")
    if s_low == "shield":
        return ("shield", None, "wearable")
    if s_low == "armor":
        return ("armor", None, "wearable")
    if s_low in ("head", "face", "gloves", "shoes"):
        return (s_low, None, "wearable")
    if s_low.startswith("accessory"):
        return ("accessory", None, "warding")
    return ("clothing", None, "warding")


def _resolve_base_dmg_key(meta: Mapping[str, Any]) -> str:
    """Resolve the natural base damage channel for a weapon via ``resolve_weapon_family``."""
    w_family = resolve_weapon_family(meta)
    if w_family == "energy_weapon":
        return "energy"
    if w_family == "firearm":
        return "ballistic"
    return "physical"


def _extract_installed_mods_copy(meta: Mapping[str, Any]) -> List[Dict[str, Any]]:
    comps = meta.get("components")
    if not isinstance(comps, Mapping):
        return []
    raw_mods = comps.get("mods")
    if not isinstance(raw_mods, list):
        return []
    return [copy.deepcopy(dict(m)) for m in raw_mods if isinstance(m, Mapping)]


def _is_conversion_mod_record(rec: Mapping[str, Any]) -> bool:
    if rec.get("is_conversion_mod"):
        return True
    mod_id = str(rec.get("mod_id") or "")
    cat_entry = MOD_CATALOG.get(mod_id)
    if cat_entry and cat_entry.get("is_conversion_mod"):
        return True
    deltas = rec.get("deltas")
    return isinstance(deltas, Mapping) and any(str(k).endswith("_convert") for k in deltas)


def collect_mods_strip_info(meta: Mapping[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    """Return ``(mods_to_strip, mod_refund_credit)`` for non-coexistence awakening without mutating ``meta``."""
    mods = _extract_installed_mods_copy(meta)
    refund_credit = 0
    for rec in mods:
        cost = max(0, int(rec.get("installed_cost", 0) or 0))
        refund_credit += int(round(cost * 0.50))
    return (mods, refund_credit)


def collect_conversion_mods_strip_info(meta: Mapping[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    """Return ``(conversion_mods_to_strip, mod_refund_credit)`` without mutating ``meta``."""
    mods = [rec for rec in _extract_installed_mods_copy(meta) if _is_conversion_mod_record(rec)]
    refund_credit = 0
    for rec in mods:
        cost = max(0, int(rec.get("installed_cost", 0) or 0))
        refund_credit += int(round(cost * 0.50))
    return (mods, max(0, refund_credit))


def build_mod_slots_payload(
    meta: Mapping[str, Any],
    scenario: dict[str, Any] | str | None,
) -> Dict[str, Any]:
    """Build the ``mod_slots`` summary payload for ``evaluate_workshop_inventory``."""
    eligible = is_moddable_item(meta, scenario)
    installed = _extract_installed_mods_copy(meta)
    for rec in installed:
        inst_cost = max(0, int(rec.get("installed_cost", 0) or 0))
        rec["refund_on_remove"] = int(round(inst_cost * 0.50))
    max_slots = get_mod_slot_capacity(str(meta.get("quality_tier") or "standard")) if eligible else 0
    return {
        "used": len(installed),
        "max": max_slots,
        "eligible": eligible,
        "installed": installed,
    }


def compute_install_mod_cost(mod_def: Mapping[str, Any], *, disc_factor: float) -> Tuple[int, int]:
    """Return ``(raw_cost, final_cost)`` for installing a catalog mod."""
    raw_cost = max(1, int(mod_def.get("base_cost", 100) or 100))
    final_cost = max(1, int(round(raw_cost * disc_factor)))
    return (raw_cost, final_cost)


def build_available_mods_payload(
    meta: Mapping[str, Any],
    scenario: dict[str, Any] | str | None,
    *,
    venue_tier: str,
    disc_factor: float,
    mods_enabled: bool,
) -> List[Dict[str, Any]]:
    """Build compatible mods enriched with discounted workshop install pricing."""
    if not mods_enabled or not is_moddable_item(meta, scenario):
        return []
    out: List[Dict[str, Any]] = []
    for entry in get_compatible_mods(meta, scenario, venue_tier=venue_tier):
        raw_cost, final_price = compute_install_mod_cost(entry, disc_factor=disc_factor)
        item = dict(entry)
        item["raw_cost"] = raw_cost
        item["price"] = final_price
        item["cost"] = final_price
        out.append(item)
    return out


def compute_preview_deltas(old_meta: Mapping[str, Any], new_meta: Mapping[str, Any]) -> Dict[str, Any]:
    """Compute scalar, tier/theme, and stat_modifier diffs between two metadata snapshots."""
    deltas: Dict[str, Any] = {}
    for key in _PREVIEW_SCALAR_KEYS:
        old_v = old_meta.get(key)
        new_v = new_meta.get(key)
        if old_v is None and new_v is None:
            continue
        if isinstance(old_v, (int, float)) or isinstance(new_v, (int, float)):
            ov = float(old_v or 0)
            nv = float(new_v or 0)
            if round(nv - ov, 4) != 0:
                deltas[key] = round(nv - ov, 2) if isinstance(nv, float) or isinstance(ov, float) else int(nv - ov)

    old_sm = old_meta.get("stat_modifiers") if isinstance(old_meta.get("stat_modifiers"), Mapping) else {}
    new_sm = new_meta.get("stat_modifiers") if isinstance(new_meta.get("stat_modifiers"), Mapping) else {}
    stat_keys = sorted(set(old_sm.keys()) | set(new_sm.keys()))
    for s_key in stat_keys:
        if s_key == "base_dt":
            continue
        ov_raw = old_sm.get(s_key, 0)
        nv_raw = new_sm.get(s_key, 0)
        if isinstance(ov_raw, Mapping) or isinstance(nv_raw, Mapping):
            continue
        if isinstance(ov_raw, (int, float)) or isinstance(nv_raw, (int, float)):
            ov = float(ov_raw or 0)
            nv = float(nv_raw or 0)
            if round(nv - ov, 4) != 0:
                diff = round(nv - ov, 2) if isinstance(nv, float) or isinstance(ov, float) else int(nv - ov)
                deltas[s_key] = diff

    if old_meta.get("quality_tier") != new_meta.get("quality_tier"):
        deltas["quality_tier"] = f"{old_meta.get('quality_tier')} -> {new_meta.get('quality_tier')}"
    if old_meta.get("enchantment_tier") != new_meta.get("enchantment_tier"):
        deltas["enchantment_tier"] = f"{old_meta.get('enchantment_tier')} -> {new_meta.get('enchantment_tier')}"
    if old_meta.get("element") != new_meta.get("element") and new_meta.get("element"):
        deltas["element"] = str(new_meta.get("element"))
    if old_meta.get("enchantment_theme") != new_meta.get("enchantment_theme") and new_meta.get("enchantment_theme"):
        deltas["enchantment_theme"] = str(new_meta.get("enchantment_theme"))
    return deltas


def build_upgrade_preview(
    old_meta: Mapping[str, Any],
    new_meta: Mapping[str, Any],
    *,
    added_affixes: Sequence[Mapping[str, Any]] = (),
    removed_affixes: Sequence[Mapping[str, Any]] = (),
    warnings: Sequence[str] = (),
    mods_to_strip: Sequence[Mapping[str, Any]] = (),
    mod_refund_credit: int = 0,
) -> Dict[str, Any]:
    """Construct the structured ``upgrade_preview`` payload consumed by the Workshop API/UI."""
    old_sig = old_meta.get("signature_passive")
    new_sig = new_meta.get("signature_passive")
    sig_preview = copy.deepcopy(new_sig) if (new_sig and new_sig != old_sig) else None
    return {
        "added_affixes": [copy.deepcopy(dict(a)) for a in added_affixes if isinstance(a, Mapping)],
        "removed_affixes": [copy.deepcopy(dict(a)) for a in removed_affixes if isinstance(a, Mapping)],
        "signature_passive_preview": sig_preview,
        "stat_deltas": compute_preview_deltas(old_meta, new_meta),
        "warnings": list(warnings),
        "mods_to_strip": [copy.deepcopy(dict(m)) for m in mods_to_strip if isinstance(m, Mapping)],
        "mod_refund_credit": int(mod_refund_credit),
    }


def lazy_migrate_legacy_dt_model(meta: Dict[str, Any]) -> None:
    """Lazily strip legacy folded DT keys before Quality scaling and stamp ``dt_model='additive_v2'``."""
    if str(meta.get("dt_model") or "").strip().lower() == "additive_v2":
        return
    stat_mods = meta.get("stat_modifiers")
    if not isinstance(stat_mods, Mapping):
        meta["dt_model"] = "additive_v2"
        return

    item_type_low = str(meta.get("item_type") or "").strip().lower()
    slot_low = str(meta.get("slot") or "").strip().lower()
    is_defensive = item_type_low in _DEFENSIVE_SLOTS_SET or slot_low in _DEFENSIVE_SLOTS_SET or item_type_low in ("headwear", "facewear")
    if is_defensive:
        orig_raw_base_dt = max(0, int(meta.get("base_dt") or 0))
        folded_dt = 0
        if "dt_bonus" in LEGACY_FOLDED_DT_KEYS and stat_mods.get("dt_bonus"):
            folded_dt = max(0, int(stat_mods.get("dt_bonus") or 0))
            if folded_dt > 0 and meta.get("base_dt") is not None:
                meta["base_dt"] = max(0, orig_raw_base_dt - folded_dt)
            if folded_dt > 0 and meta.get("dt_contribution") is not None:
                meta["dt_contribution"] = max(0, int(meta.get("dt_contribution") or 0) - folded_dt)
            if isinstance(meta.get("stat_modifiers"), dict) and "base_dt" in meta["stat_modifiers"]:
                meta["stat_modifiers"]["base_dt"] = max(0, int(meta["stat_modifiers"]["base_dt"] or 0) - folded_dt)
        unfolded_base_dt = max(0, orig_raw_base_dt - folded_dt)

        type_dt = meta.get("type_dt")
        if isinstance(type_dt, dict):
            for fold_key in LEGACY_FOLDED_DT_KEYS:
                if fold_key == "dt_bonus" or not stat_mods.get(fold_key):
                    continue
                fold_val = max(0, int(stat_mods.get(fold_key) or 0))
                if fold_val <= 0:
                    continue
                for dt_k in _LEGACY_TYPE_DT_FOLDS.get(fold_key, ()):
                    if dt_k in type_dt:
                        rem = max(0, int(type_dt.get(dt_k) or 0) - fold_val)
                        if rem > 0:
                            type_dt[dt_k] = rem
                        else:
                            type_dt.pop(dt_k, None)
            # Convert remaining non-elemental absolute legacy type_dt values into deltas vs unfolded_base_dt
            for dt_k, raw_v in list(type_dt.items()):
                if not isinstance(raw_v, (int, float)) or isinstance(raw_v, bool):
                    continue
                d_low = str(dt_k or "").strip().lower()
                if is_elemental_or_metaphysical(d_low):
                    rem_el = max(0, int(raw_v))
                    if rem_el > 0:
                        type_dt[dt_k] = rem_el
                    else:
                        type_dt.pop(dt_k, None)
                else:
                    delta = max(0, int(raw_v) - unfolded_base_dt)
                    if delta > 0:
                        type_dt[dt_k] = delta
                    else:
                        type_dt.pop(dt_k, None)

    meta["dt_model"] = "additive_v2"


def _enforce_bag_non_combat_invariants(meta: Dict[str, Any], q_tier: str) -> None:
    if not _is_bag_meta(meta):
        return
    meta["base_dt"] = 0
    if "dt" in meta:
        meta["dt"] = 0
    meta["dt_contribution"] = 0
    meta["base_magic_dt"] = 0
    meta["type_dt"] = {}
    meta["block_chance"] = 0
    u_tags = list(meta.get("utility_tags") or [])
    if any(str(t).startswith("carry_bonus:") for t in u_tags):
        new_cb = carry_bonus_for_quality(q_tier)
        meta["utility_tags"] = [
            f"carry_bonus:{new_cb}" if str(t).startswith("carry_bonus:") else t
            for t in u_tags
        ]


def _affix_entry_to_stat_deltas(entry: Mapping[str, Any]) -> Dict[str, Any]:
    """Convert one curated affix entry into a ``stat_deltas`` dict for ``apply_affix_stat_deltas``."""
    key = str(entry.get("key") or "").strip().lower()
    if not key or key in _PROFILE_ONLY_AFFIX_KEYS:
        return {}
    if key == "elemental_amp":
        amp_el = str(entry.get("element") or "arcane").strip().lower()
        return {"elemental_amp": {amp_el: float(entry.get("value") or 0.0)}}
    return {key: entry.get("value", 0)}


def _apply_curated_affix_entries(
    meta: Dict[str, Any],
    entries: Sequence[Mapping[str, Any]],
    *,
    slot_key: str,
) -> None:
    """Apply curated affix entries cleanly to ``meta``."""
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    damage_model = str(meta.get("damage_model") or traits.get("damage_model") or "melee_mult")
    base_dmg_key = _resolve_base_dmg_key(meta)
    for entry in entries:
        stat_deltas = _affix_entry_to_stat_deltas(entry)
        if stat_deltas:
            apply_affix_stat_deltas(
                meta,
                stat_deltas,
                damage_model=damage_model,
                base_dmg_key=base_dmg_key,
            )
            if slot_key in _DEFENSIVE_SLOTS_SET and not _is_bag_meta(meta):
                apply_defensive_affix_effects(meta, stat_deltas)
    fold_affix_profiles(meta, entries)


def _strip_affix_entry_clean(meta: Dict[str, Any], affixes: Sequence[Mapping[str, Any]]) -> None:
    """Invoke shared Layer-2 ``strip_affix_effects`` with weapon-family-aware ``base_dmg_key``."""
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    damage_model = str(meta.get("damage_model") or traits.get("damage_model") or "melee_mult")
    strip_affix_effects(
        meta,
        affixes,
        damage_model=damage_model,
        base_dmg_key=_resolve_base_dmg_key(meta),
    )


def _annotate_affix_choices(
    choices: Sequence[Mapping[str, Any]],
    meta: Mapping[str, Any],
    *,
    slot_key: str,
) -> List[Dict[str, Any]]:
    """Attach ``strip_on_convert`` and ``mod_refund_credit`` flags to each affix candidate."""
    conv_mods, conv_refund = collect_conversion_mods_strip_info(meta)
    has_conv_mod = bool(conv_mods) and slot_key == "weapon"
    annotated: List[Dict[str, Any]] = []
    for raw in choices:
        entry = copy.deepcopy(dict(raw))
        is_conv = bool(has_conv_mod and str(entry.get("key") or "").endswith("_convert"))
        entry["strip_on_convert"] = is_conv
        entry["mod_refund_credit"] = conv_refund if is_conv else 0
        annotated.append(entry)
    return annotated


def _strip_preview_keys(entry: Mapping[str, Any]) -> Dict[str, Any]:
    """Return a clean persisted affix/passive dict without UI preview flags."""
    cleaned = copy.deepcopy(dict(entry))
    cleaned.pop("strip_on_convert", None)
    cleaned.pop("mod_refund_credit", None)
    return cleaned


def _resolve_validated_signature_passive(
    theme: str,
    *,
    role: str,
    passive_id: str | None = None,
    prev_signature_passive: Mapping[str, Any] | None = None,
    prev_theme: str | None = None,
) -> Dict[str, Any]:
    """Validate optional ``passive_id`` against ``theme`` branches and build the payload."""
    canon_theme = resolve_theme_key(theme) or str(theme or "").strip().lower()
    branches = get_e3_signature_passive_branches(canon_theme)
    if not branches:
        raise ValueError(f"Unsupported enchantment theme '{theme}'.")

    chosen_id: str
    if passive_id is not None and str(passive_id).strip():
        pid = str(passive_id).strip()
        if pid not in {b["id"] for b in branches}:
            raise ValueError(f"Invalid signature passive '{passive_id}' for theme '{canon_theme}'.")
        chosen_id = pid
    elif isinstance(prev_signature_passive, Mapping) and len(branches) > 1:
        prev_id = str(prev_signature_passive.get("id") or "").strip()
        old_branches = get_e3_signature_passive_branches(prev_theme) if prev_theme else []
        if len(old_branches) > 1 and prev_id == old_branches[1]["id"]:
            chosen_id = branches[1]["id"]
        else:
            chosen_id = branches[0]["id"]
    else:
        chosen_id = branches[0]["id"]

    built = build_signature_passive(canon_theme, role=role, passive_id=chosen_id)
    if not built:
        raise ValueError(f"Failed to build signature passive '{chosen_id}' for theme '{canon_theme}'.")
    return built


def _resolve_validated_anomalous_passive(
    elem: str,
    *,
    role: str,
    passive_id: str | None = None,
    prev_signature_passive: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Validate optional ``passive_id`` against Anomalous Grade I branches and build the payload."""
    canon_elem = resolve_anomalous_element_key(elem) or str(elem or "").strip().lower()
    anom_role = "weapon" if role == "weapon" else "wearable"
    branches = get_anomalous_grade1_passive_branches(canon_elem, role=anom_role)
    if not branches:
        raise ValueError(f"Unsupported anomalous resonance element '{elem}'.")

    if passive_id is not None and str(passive_id).strip():
        pid = str(passive_id).strip()
        matched = next((b for b in branches if b.get("id") == pid), None)
        if matched is None:
            raise ValueError(f"Invalid signature passive '{passive_id}' for element '{canon_elem}'.")
        return copy.deepcopy(matched)

    if isinstance(prev_signature_passive, Mapping) and len(branches) > 1:
        prev_id = str(prev_signature_passive.get("id") or "").strip()
        if prev_id.endswith(("_overdrive", "_retaliate")):
            return copy.deepcopy(branches[1])
    return copy.deepcopy(branches[0])


def _sync_fantasy_element_tags(meta: Dict[str, Any], chosen_theme: str) -> None:
    """Remove stale ``elem_*`` / ``elemental`` tags and apply current theme tags."""
    tags = meta.get("tags")
    if not isinstance(tags, dict):
        return
    st_list = tags.get("special_traits")
    if not isinstance(st_list, list):
        if chosen_theme in ELEMENT_CONVERT_KEYS:
            tags["special_traits"] = ["elemental", f"elem_{chosen_theme}"]
        return
    cleaned = [
        t for t in st_list
        if str(t) != "elemental" and not str(t).startswith("elem_")
    ]
    if chosen_theme in ELEMENT_CONVERT_KEYS:
        cleaned.extend(["elemental", f"elem_{chosen_theme}"])
    tags["special_traits"] = cleaned


def _build_anomalous_passive_candidate(
    category_key: str,
    *,
    slot: str,
    tier_num: int,
    elem: str,
    mult: float,
) -> Dict[str, Any]:
    """Build an Anomalous wearable passive entry and attach its ``key`` for Workshop choices."""
    if ":" in category_key:
        cat, stat_tgt = category_key.split(":", 1)
        stat_tgt = stat_tgt.strip().upper()
    else:
        cat = category_key.strip()
        stat_tgt = "EVA" if slot in _ANOMALOUS_EVA_DEFAULT_SLOTS else "ACC"

    entry = _build_wearable_passive(cat, slot, tier_num, elem, mult=mult)
    if cat == "combat_buff":
        if stat_tgt == "EVA":
            entry["buff_name"] = "Phase-Step Ward"
            entry["stat_target"] = "EVA"
        else:
            entry["buff_name"] = "Tactical Resonance Ward"
            entry["stat_target"] = "ACC"
        entry["label"] = f"{entry['buff_name']} (+{entry['bonus_val']}% {entry['stat_target']})"
        key = f"combat_buff:{entry['stat_target']}"
    else:
        key = cat
    entry["key"] = key
    entry["strip_on_convert"] = False
    entry["mod_refund_credit"] = 0
    return entry


def _clean_anomalous_passive_entry(candidate: Mapping[str, Any]) -> Dict[str, Any]:
    """Strip choice-only keys (``key``, ``strip_on_convert``, ``mod_refund_credit``) before persisting."""
    cleaned = _strip_preview_keys(candidate)
    cleaned.pop("key", None)
    return cleaned


def _anomalous_passive_key(passive: Mapping[str, Any]) -> str:
    cat = str(passive.get("category") or "").strip()
    if cat == "combat_buff":
        return f"combat_buff:{str(passive.get('stat_target') or 'ACC').strip().upper()}"
    return cat


def build_upgrade_affix_choices(
    meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    new_e: str,
    chosen_theme: str,
    scenario: dict[str, Any] | str | None,
    is_anom: bool = False,
) -> List[Dict[str, Any]]:
    """Build deterministic Pick-1-of-3 candidates for ``upgrade_enchantment``."""
    old_e = canonicalize_enchantment_tier(meta.get("enchantment_tier"))
    slot_key, weapon_role, _ = _map_slot_key(slot, meta)

    if is_anom:
        if slot_key in ("weapon", "accessory"):
            return []
        tier_num = {"mythic": 1, "major": 2, "minor": 3}.get(new_e, 3)
        target_count = 1 if tier_num == 3 else 2
        existing = [p for p in (meta.get("anomalous_passives") or []) if isinstance(p, Mapping)]
        if old_e != "none" and len(existing) >= target_count:
            return []
        seen_cats = {str(p.get("category") or "") for p in existing}
        buff_cat = "turn_regen" if slot in _ANOMALOUS_WEARABLE_REGEN_SLOTS else "combat_buff"
        mult = 1.5 if meta.get("is_cursed_relic") else (1.15 if meta.get("is_purified_relic") else 1.0)
        cat_keys: List[str] = []
        if "elemental_amp" not in seen_cats:
            cat_keys.append("elemental_amp")
        if buff_cat == "turn_regen":
            if "turn_regen" not in seen_cats:
                cat_keys.append("turn_regen")
        elif "combat_buff" not in seen_cats:
            default_tgt = "EVA" if slot in _ANOMALOUS_EVA_DEFAULT_SLOTS else "ACC"
            alt_tgt = "ACC" if default_tgt == "EVA" else "EVA"
            cat_keys.append(f"combat_buff:{default_tgt}")
            if "on_hit_debuff" not in seen_cats:
                cat_keys.append("on_hit_debuff")
            cat_keys.append(f"combat_buff:{alt_tgt}")
        if "on_hit_debuff" not in seen_cats and "on_hit_debuff" not in cat_keys:
            cat_keys.append("on_hit_debuff")
        return [
            _build_anomalous_passive_candidate(ck, slot=slot, tier_num=tier_num, elem=chosen_theme, mult=mult)
            for ck in cat_keys[:3]
        ]

    existing_affixes = [a for a in (meta.get("enchantment_affixes") or []) if isinstance(a, Mapping)]
    exclude_keys = [str(a.get("key") or "") for a in existing_affixes if a.get("key")]
    raw_choices = generate_affix_choices(
        slot_key=slot_key,
        scenario=scenario,
        e_tier=new_e,
        theme=chosen_theme,
        weapon_role=weapon_role,
        exclude_keys=exclude_keys,
        seed_parts=(item_id, slot, old_e, new_e, chosen_theme, scenario, "additive"),
        count=3,
    )
    return _annotate_affix_choices(raw_choices, meta, slot_key=slot_key)


def build_reforge_affix_choices(
    meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    replace_affix_key: str,
    scenario: dict[str, Any] | str | None,
    is_anom: bool = False,
) -> List[Dict[str, Any]]:
    """Build deterministic replacement candidates for ``reforge_affix`` on one existing affix/passive."""
    old_e = canonicalize_enchantment_tier(meta.get("enchantment_tier"))
    slot_key, weapon_role, _ = _map_slot_key(slot, meta)

    if is_anom:
        if slot_key in ("weapon", "accessory"):
            return []
        passives = [p for p in (meta.get("anomalous_passives") or []) if isinstance(p, Mapping)]
        if not passives:
            return []
        req_key = str(replace_affix_key or "").strip()
        target_idx: Optional[int] = None
        for idx, p in enumerate(passives):
            pk = _anomalous_passive_key(p)
            if pk.lower() == req_key.lower() or (req_key.lower() == "combat_buff" and p.get("category") == "combat_buff"):
                target_idx = idx
                break
        if target_idx is None:
            return []
        target_p = passives[target_idx]
        target_cat = str(target_p.get("category") or "")
        other_cats = {str(p.get("category") or "") for idx, p in enumerate(passives) if idx != target_idx}
        elem = str(meta.get("element") or meta.get("anomalous_element") or "aether")
        tier_num = {"mythic": 1, "major": 2, "minor": 3}.get(old_e, 3)
        mult = 1.5 if meta.get("is_cursed_relic") else (1.15 if meta.get("is_purified_relic") else 1.0)
        buff_cat = "turn_regen" if slot in _ANOMALOUS_WEARABLE_REGEN_SLOTS else "combat_buff"

        cand_keys: List[str] = []
        if target_cat != "elemental_amp" and "elemental_amp" not in other_cats:
            cand_keys.append("elemental_amp")
        if buff_cat == "turn_regen":
            if target_cat != "turn_regen" and "turn_regen" not in other_cats:
                cand_keys.append("turn_regen")
        elif "combat_buff" not in other_cats:
            if target_cat == "combat_buff":
                cur_tgt = str(target_p.get("stat_target") or "ACC").strip().upper()
                cand_keys.append(f"combat_buff:{'ACC' if cur_tgt == 'EVA' else 'EVA'}")
            else:
                def_tgt = "EVA" if slot in _ANOMALOUS_EVA_DEFAULT_SLOTS else "ACC"
                alt_tgt = "ACC" if def_tgt == "EVA" else "EVA"
                cand_keys.extend([f"combat_buff:{def_tgt}", f"combat_buff:{alt_tgt}"])
        if target_cat != "on_hit_debuff" and "on_hit_debuff" not in other_cats:
            cand_keys.append("on_hit_debuff")
        return [
            _build_anomalous_passive_candidate(ck, slot=slot, tier_num=tier_num, elem=elem, mult=mult)
            for ck in cand_keys[:3]
        ]

    raw_existing = meta.get("enchantment_affixes")
    if not isinstance(raw_existing, list) or not raw_existing:
        return []
    replace_low = str(replace_affix_key or "").strip().lower()
    existing = [a for a in raw_existing if isinstance(a, Mapping)]
    if not any(str(a.get("key") or "").strip().lower() == replace_low for a in existing):
        return []
    other_keys = [
        str(a.get("key") or "")
        for a in existing
        if a.get("key") and str(a.get("key") or "").strip().lower() != replace_low
    ]
    exclude_keys = [*other_keys, replace_low]
    theme = str(meta.get("enchantment_theme") or "arcane")
    reforge_count = max(0, int(meta.get("reforge_count") or 0))
    raw_choices = generate_affix_choices(
        slot_key=slot_key,
        scenario=scenario,
        e_tier=old_e,
        theme=theme,
        weapon_role=weapon_role,
        exclude_keys=exclude_keys,
        seed_parts=(item_id, slot, old_e, theme, replace_low, reforge_count, scenario, "reforge"),
        count=3,
    )
    return _annotate_affix_choices(raw_choices, meta, slot_key=slot_key)


def apply_additive_fantasy_enchant(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    new_e: str,
    chosen_theme: str,
    scenario: dict[str, Any] | str | None,
    affix_choice_key: str | None = None,
    passive_id: str | None = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Additively upgrade Fantasy/magic-enabled enchantment tier with Pick-1-of-3 affix & E3 branch selection."""
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    eff_theme = str(chosen_theme or prev_meta.get("enchantment_theme") or "arcane")
    if old_e != "none" and prev_meta.get("enchantment_theme"):
        eff_theme = str(prev_meta["enchantment_theme"])

    slot_key, weapon_role, sig_role = _map_slot_key(slot, prev_meta)
    choices = build_upgrade_affix_choices(
        prev_meta,
        item_id=item_id,
        slot=slot,
        new_e=new_e,
        chosen_theme=eff_theme,
        scenario=scenario,
        is_anom=False,
    )

    chosen_entry: Optional[Dict[str, Any]] = None
    if affix_choice_key is not None and str(affix_choice_key).strip():
        req_low = str(affix_choice_key).strip().lower()
        chosen_entry = next(
            (c for c in choices if str(c.get("key") or "").strip().lower() == req_low),
            None,
        )
        if chosen_entry is None:
            raise ValueError(f"Invalid affix choice '{affix_choice_key}' for this upgrade.")
    elif choices:
        chosen_entry = choices[0]

    validated_passive: Optional[Dict[str, Any]] = None
    if new_e == "mythic":
        validated_passive = _resolve_validated_signature_passive(
            eff_theme,
            role=sig_role,
            passive_id=passive_id,
        )
    elif passive_id is not None and str(passive_id).strip():
        raise ValueError("Signature passive branches are only available when upgrading to Mythic (E3).")

    new_meta = copy.deepcopy(dict(prev_meta))
    if (new_meta.get("components") or {}).get("mods"):
        if not scenario_supports_mod_coexistence(scenario):
            if old_e == "none":
                new_meta, _, _ = strip_all_mods_for_awakening(new_meta)
        elif (
            slot_key == "weapon"
            and chosen_entry is not None
            and str(chosen_entry.get("key") or "").endswith("_convert")
        ):
            new_meta, _, _ = strip_conflicting_conversion_mods(new_meta)

    existing_affixes = [
        copy.deepcopy(dict(a))
        for a in (new_meta.get("enchantment_affixes") or [])
        if isinstance(a, Mapping)
    ]
    added_affixes: List[Dict[str, Any]] = [_strip_preview_keys(chosen_entry)] if chosen_entry else []
    if not added_affixes:
        # Fallback if deterministic choice pool is unexpectedly empty
        exclude_keys = [str(a.get("key") or "") for a in existing_affixes if a.get("key")]
        rng_obj = random.Random(deterministic_seed(item_id, slot, old_e, new_e, eff_theme, scenario, "additive"))
        added_affixes, _ = roll_curated_affixes(
            slot_key=slot_key,
            scenario=scenario,
            e_tier=new_e,
            theme=eff_theme,
            weapon_role=weapon_role,
            rng_obj=rng_obj,
            count=1,
            exclude_keys=exclude_keys,
        )

    _apply_curated_affix_entries(new_meta, added_affixes, slot_key=slot_key)
    new_meta["enchantment_affixes"] = [*existing_affixes, *added_affixes]
    new_meta["enchantment_theme"] = eff_theme
    new_meta["enchantment_tier"] = new_e
    restore_curse_drawback_penalty(new_meta)

    if validated_passive is not None:
        new_meta["signature_passive"] = validated_passive

    if eff_theme in ELEMENT_CONVERT_KEYS:
        tags = new_meta.get("tags")
        if isinstance(tags, dict):
            st_list = tags.setdefault("special_traits", [])
            if isinstance(st_list, list):
                for extra_t in ("elemental", f"elem_{eff_theme}"):
                    if extra_t not in st_list:
                        st_list.append(extra_t)

    _enforce_bag_non_combat_invariants(new_meta, old_q)

    if not bool(prev_meta.get("custom_name_locked")):
        name_seed = dict(new_meta)
        name_seed["enchantment_theme"] = eff_theme
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, new_e, scenario)
        new_meta["name"] = new_name
        new_meta["name_parts"] = new_parts

    return (normalize_dual_tier_metadata(new_meta, scenario=scenario), added_affixes)


def apply_reattune_fantasy(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    chosen_theme: str,
    scenario: dict[str, Any] | str | None,
    resynthesize_fn: Any,
    passive_id: str | None = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Re-attune theme preserving custom bonuses, cleaning stale tags, and accepting ``passive_id`` on E3."""
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    slot_key, weapon_role, sig_role = _map_slot_key(slot, prev_meta)
    prev_theme = str(prev_meta.get("enchantment_theme") or "")
    prev_sig = prev_meta.get("signature_passive") if isinstance(prev_meta.get("signature_passive"), Mapping) else None

    validated_passive: Optional[Dict[str, Any]] = None
    if old_e == "mythic":
        validated_passive = _resolve_validated_signature_passive(
            chosen_theme,
            role=sig_role,
            passive_id=passive_id,
            prev_signature_passive=prev_sig,
            prev_theme=prev_theme,
        )
    elif passive_id is not None and str(passive_id).strip():
        raise ValueError("Signature passive branches are only available on Mythic (E3) items.")

    raw_existing = prev_meta.get("enchantment_affixes")
    has_explicit_affixes = isinstance(raw_existing, list) and len(raw_existing) > 0

    if not has_explicit_affixes:
        synth_meta = resynthesize_fn(
            prev_meta,
            item_id=item_id,
            slot=slot,
            new_e=old_e,
            chosen_theme=chosen_theme,
            scenario=scenario,
        )
        if validated_passive is not None:
            synth_meta["signature_passive"] = validated_passive
        _sync_fantasy_element_tags(synth_meta, chosen_theme)
        added = list(synth_meta.get("enchantment_affixes") or [])
        warnings: List[str] = ["legacy_affixes_will_reroll"]
        if slot_key == "weapon" and any(str(a.get("key") or "").endswith("_convert") for a in added):
            synth_meta, stripped, _ = strip_conflicting_conversion_mods(synth_meta)
            if stripped:
                warnings.append("mods_will_be_stripped")
        return (normalize_dual_tier_metadata(synth_meta, scenario=scenario), added, [], warnings)

    new_meta = copy.deepcopy(dict(prev_meta))
    removed_affixes = [copy.deepcopy(dict(a)) for a in raw_existing if isinstance(a, Mapping)]
    _strip_affix_entry_clean(new_meta, removed_affixes)

    budget = AFFIX_BUDGET_BY_E_TIER.get(old_e, 1)
    rng_obj = random.Random(deterministic_seed(item_id, slot, old_e, chosen_theme, scenario, "reattune"))
    added_affixes, _ = roll_curated_affixes(
        slot_key=slot_key,
        scenario=scenario,
        e_tier=old_e,
        theme=chosen_theme,
        weapon_role=weapon_role,
        rng_obj=rng_obj,
        count=budget,
    )

    warnings_out: List[str] = []
    if slot_key == "weapon" and any(str(a.get("key") or "").endswith("_convert") for a in added_affixes):
        new_meta, stripped, _ = strip_conflicting_conversion_mods(new_meta)
        if stripped:
            warnings_out.append("mods_will_be_stripped")

    _apply_curated_affix_entries(new_meta, added_affixes, slot_key=slot_key)
    new_meta["enchantment_affixes"] = added_affixes
    new_meta["enchantment_theme"] = chosen_theme
    new_meta["enchantment_tier"] = old_e
    restore_curse_drawback_penalty(new_meta)
    if validated_passive is not None:
        new_meta["signature_passive"] = validated_passive
    _sync_fantasy_element_tags(new_meta, chosen_theme)

    _enforce_bag_non_combat_invariants(new_meta, old_q)
    if not bool(prev_meta.get("custom_name_locked")):
        name_seed = dict(new_meta)
        name_seed["enchantment_theme"] = chosen_theme
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, old_e, scenario)
        new_meta["name"] = new_name
        new_meta["name_parts"] = new_parts

    return (normalize_dual_tier_metadata(new_meta, scenario=scenario), added_affixes, removed_affixes, warnings_out)


def apply_additive_anomalous_enchant(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    new_e: str,
    chosen_elem: str,
    scenario: dict[str, Any] | str | None,
    affix_choice_key: str | None = None,
    passive_id: str | None = None,
) -> Dict[str, Any]:
    """Additively awaken or upgrade Anomalous Resonance while preserving spells, passives, and tags."""
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    slot_key, _, sig_role = _map_slot_key(slot, prev_meta)
    is_weapon = slot_key == "weapon"
    is_accessory = slot_key == "accessory"

    eff_elem = chosen_elem
    if old_e != "none" and prev_meta.get("element"):
        eff_elem = resolve_anomalous_element_key(str(prev_meta["element"])) or chosen_elem

    validated_passive: Optional[Dict[str, Any]] = None
    if new_e == "mythic":
        validated_passive = _resolve_validated_anomalous_passive(
            eff_elem,
            role="weapon" if is_weapon else sig_role,
            passive_id=passive_id,
        )
    elif passive_id is not None and str(passive_id).strip():
        raise ValueError("Signature passive branches are only available at Grade I (Mythic).")

    chosen_wearable_choice: Optional[Dict[str, Any]] = None
    if not is_weapon and not is_accessory:
        choices = build_upgrade_affix_choices(
            prev_meta,
            item_id=item_id,
            slot=slot,
            new_e=new_e,
            chosen_theme=eff_elem,
            scenario=scenario,
            is_anom=True,
        )
        if affix_choice_key is not None and str(affix_choice_key).strip():
            req_low = str(affix_choice_key).strip().lower()
            chosen_wearable_choice = next(
                (
                    c for c in choices
                    if str(c.get("key") or "").lower() == req_low
                    or (req_low == "combat_buff" and str(c.get("category") or "") == "combat_buff")
                ),
                None,
            )
            if chosen_wearable_choice is None:
                raise ValueError(f"Invalid anomalous passive choice '{affix_choice_key}'.")
        elif choices:
            chosen_wearable_choice = choices[0]
    elif affix_choice_key is not None and str(affix_choice_key).strip():
        raise ValueError("Affix choices are not supported on this Anomalous item.")

    base_meta = copy.deepcopy(dict(prev_meta))
    if (base_meta.get("components") or {}).get("mods"):
        if is_weapon:
            if scenario_supports_mod_coexistence(scenario):
                base_meta, _, _ = strip_conflicting_conversion_mods(base_meta)
            else:
                base_meta, _, _ = strip_all_mods_for_awakening(base_meta)
        elif not scenario_supports_mod_coexistence(scenario) and old_e == "none":
            base_meta, _, _ = strip_all_mods_for_awakening(base_meta)

    seed = deterministic_seed(item_id, slot, old_e, new_e, eff_elem, scenario, "anomalous")
    upgraded = upgrade_anomalous_grade(
        base_meta,
        target_enchantment_tier=new_e,
        element=eff_elem,
        rng=random.Random(seed),
    )

    if isinstance(upgraded.get("anomalous_passives"), list):
        prev_cb = next(
            (
                p for p in (prev_meta.get("anomalous_passives") or [])
                if isinstance(p, Mapping) and str(p.get("category") or "") == "combat_buff"
            ),
            None,
        )
        if prev_cb is not None:
            prev_tgt = str(prev_cb.get("stat_target") or "").strip().upper()
            prev_bname = str(prev_cb.get("buff_name") or "").strip()
            if prev_tgt in ("EVA", "ACC"):
                for p in upgraded["anomalous_passives"]:
                    if isinstance(p, dict) and str(p.get("category") or "") == "combat_buff":
                        p["stat_target"] = prev_tgt
                        p["buff_name"] = prev_bname or ("Phase-Step Ward" if prev_tgt == "EVA" else "Tactical Resonance Ward")
                        b_val = int(p.get("bonus_val", 0) or 0)
                        p["label"] = f"{p['buff_name']} (+{b_val}% {prev_tgt})"
                _sync_anomalous_description(upgraded)

    if chosen_wearable_choice is not None and isinstance(upgraded.get("anomalous_passives"), list):
        prev_cats = {
            str(p.get("category") or "")
            for p in (prev_meta.get("anomalous_passives") or [])
            if isinstance(p, Mapping)
        }
        chosen_clean = _clean_anomalous_passive_entry(chosen_wearable_choice)
        if old_e == "none":
            upgraded["anomalous_passives"] = [chosen_clean]
        else:
            replaced = False
            out_passives: List[Dict[str, Any]] = []
            for p in upgraded["anomalous_passives"]:
                if not replaced and isinstance(p, Mapping) and str(p.get("category") or "") not in prev_cats:
                    out_passives.append(chosen_clean)
                    replaced = True
                else:
                    out_passives.append(p)
            if not replaced and len(out_passives) > len(prev_cats):
                out_passives[-1] = chosen_clean
            upgraded["anomalous_passives"] = out_passives
        _sync_anomalous_description(upgraded)

    if validated_passive is not None:
        upgraded["signature_passive"] = validated_passive
        _sync_anomalous_description(upgraded)

    # Preserve campus / academic / utility / garment / relic metadata verbatim
    prev_soc = prev_meta.get("social_profile") if isinstance(prev_meta.get("social_profile"), Mapping) else {}
    prev_traits = prev_meta.get("traits") if isinstance(prev_meta.get("traits"), Mapping) else {}
    if prev_soc.get("style"):
        upgraded.setdefault("social_profile", {})["style"] = prev_soc["style"]
    if prev_traits.get("style"):
        upgraded.setdefault("traits", {})["style"] = prev_traits["style"]

    is_bag = _is_bag_meta(prev_meta)
    merged_u_tags: List[str] = []
    for tag in [*(prev_meta.get("utility_tags") or []), *(upgraded.get("utility_tags") or [])]:
        t_str = str(tag).strip()
        if not t_str:
            continue
        if is_bag and t_str.startswith("carry_bonus:"):
            t_str = f"carry_bonus:{carry_bonus_for_quality(old_q)}"
        if t_str not in merged_u_tags:
            merged_u_tags.append(t_str)
    upgraded["utility_tags"] = merged_u_tags

    if prev_meta.get("social_flags"):
        s_flags = list(upgraded.get("social_flags") or [])
        for fl in prev_meta["social_flags"]:
            if fl not in s_flags:
                s_flags.append(fl)
        upgraded["social_flags"] = s_flags

    if is_bag:
        upgraded.setdefault("traits", {})["family"] = "bag"
        _enforce_bag_non_combat_invariants(upgraded, old_q)

    if not bool(prev_meta.get("custom_name_locked")):
        name_seed = dict(upgraded)
        name_seed["enchantment_theme"] = upgraded.get("enchantment_theme") or upgraded.get("element") or eff_elem
        name_seed["element"] = upgraded.get("element") or eff_elem
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, new_e, scenario)
        upgraded["name"] = new_name
        upgraded["name_parts"] = new_parts

    return normalize_dual_tier_metadata(upgraded, scenario=scenario)


def apply_reattune_anomalous(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    chosen_elem: str,
    scenario: dict[str, Any] | str | None,
    passive_id: str | None = None,
) -> Dict[str, Any]:
    """Mutate an Anomalous item in-place to ``chosen_elem`` while preserving relics, curses, mods, and locks."""
    canon_elem = resolve_anomalous_element_key(chosen_elem)
    if not canon_elem or canon_elem not in ANOMALOUS_ELEMENTS:
        raise ValueError(f"Unsupported anomalous resonance element '{chosen_elem}'.")

    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    if old_e == "none":
        raise ValueError("Enchant this item before re-attuning it.")

    slot_key, _, sig_role = _map_slot_key(slot, prev_meta)
    is_weapon = slot_key == "weapon"
    is_accessory = slot_key == "accessory"
    tier_num = {"mythic": 1, "major": 2, "minor": 3}.get(old_e, 3)

    prev_sig = prev_meta.get("signature_passive") if isinstance(prev_meta.get("signature_passive"), Mapping) else None
    validated_passive: Optional[Dict[str, Any]] = None
    if old_e == "mythic":
        validated_passive = _resolve_validated_anomalous_passive(
            canon_elem,
            role="weapon" if is_weapon else sig_role,
            passive_id=passive_id,
            prev_signature_passive=prev_sig,
        )
    elif passive_id is not None and str(passive_id).strip():
        raise ValueError("Signature passive branches are only available at Grade I (Mythic).")

    new_meta = copy.deepcopy(dict(prev_meta))
    old_elem = str(prev_meta.get("element") or prev_meta.get("anomalous_element") or "").strip().lower()

    is_cursed = bool(
        prev_meta.get("is_cursed_relic")
        or prev_meta.get("cursed_drawback")
        or prev_meta.get("anomalous_curse")
    )
    old_db = (
        prev_meta.get("cursed_drawback")
        if isinstance(prev_meta.get("cursed_drawback"), Mapping)
        else (prev_meta.get("anomalous_curse") if isinstance(prev_meta.get("anomalous_curse"), Mapping) else {})
    )
    curse_pen_pct = int(old_db.get("res_penalty_pct") or (25 if tier_num == 1 else 20))
    curse_hp_drain = int(old_db.get("hp_drain_per_turn") or (3 if tier_num == 1 else 2))

    # 1. Refund old opposite-element penalty cleanly before transferring elemental stats
    restore_curse_drawback_penalty(new_meta)

    new_meta["is_anomalous"] = True
    new_meta["element"] = canon_elem
    new_meta["anomalous_element"] = canon_elem
    new_meta["enchantment_tier"] = old_e
    new_meta["quality_tier"] = old_q
    if is_weapon and (new_meta.get("components") or {}).get("mods"):
        new_meta, _, _ = strip_conflicting_conversion_mods(new_meta)

    stat_mods = new_meta.setdefault("stat_modifiers", {})

    if is_weapon:
        conv_pct = float(prev_meta.get("elem_convert_pct") or (0.50 if tier_num == 1 else (0.40 if tier_num == 2 else 0.30)))
        for ck in [k for k in stat_mods if str(k).endswith("_convert")]:
            stat_mods.pop(ck, None)
        base_dmg_key = _resolve_base_dmg_key(new_meta)
        new_meta["elem_convert_type"] = canon_elem
        new_meta["elem_convert_pct"] = conv_pct
        stat_mods[f"{canon_elem}_convert"] = conv_pct
        if base_dmg_key == canon_elem:
            new_meta["damage_types"] = {canon_elem: 1.0}
        else:
            new_meta["damage_types"] = {base_dmg_key: round(1.0 - conv_pct, 2), canon_elem: conv_pct}
        if isinstance(new_meta.get("attack_profiles"), dict):
            for prof in new_meta["attack_profiles"].values():
                if isinstance(prof, dict) and not (base_dmg_key != "physical" and prof.get("damage_model") == "melee_mult"):
                    prof["damage_type"] = canon_elem
    else:
        res_bonus = 35 if tier_num == 1 else (25 if tier_num == 2 else 15)
        dt_bonus = 16 if tier_num == 1 else (10 if tier_num == 2 else 6)
        canon_res_key = f"{canon_elem}_res"
        if old_elem and old_elem != canon_elem:
            old_res_key = f"{old_elem}_res"
            old_res_val = int(stat_mods.get(old_res_key, 0) or 0)
            if old_res_val > 0:
                moved = min(old_res_val, res_bonus)
                rem_res = old_res_val - moved
                if rem_res > 0:
                    stat_mods[old_res_key] = rem_res
                else:
                    stat_mods.pop(old_res_key, None)
                stat_mods[canon_res_key] = int(stat_mods.get(canon_res_key, 0) or 0) + moved
            else:
                stat_mods[canon_res_key] = max(res_bonus, int(stat_mods.get(canon_res_key, 0) or 0))
        else:
            stat_mods[canon_res_key] = max(res_bonus, int(stat_mods.get(canon_res_key, 0) or 0))

        type_dt = new_meta.setdefault("type_dt", {})
        if isinstance(type_dt, dict):
            transferred_dt = dt_bonus
            if old_elem and old_elem != canon_elem and old_elem in type_dt:
                transferred_dt = max(dt_bonus, int(type_dt.pop(old_elem) or 0))
            type_dt[canon_elem] = max(transferred_dt, int(type_dt.get(canon_elem, 0) or 0))

        prots = new_meta.get("protection_types")
        if isinstance(prots, list):
            if old_elem and old_elem != canon_elem:
                prots = [p for p in prots if p != old_elem]
            if canon_elem not in prots:
                prots.append(canon_elem)
            new_meta["protection_types"] = prots

        if not is_accessory and isinstance(new_meta.get("anomalous_passives"), list):
            mult = 1.5 if is_cursed else (1.15 if prev_meta.get("is_purified_relic") else 1.0)
            re_passives: List[Dict[str, Any]] = []
            for p in new_meta["anomalous_passives"]:
                if not isinstance(p, Mapping):
                    continue
                cat = str(p.get("category") or "")
                if cat in ("elemental_amp", "on_hit_debuff"):
                    re_passives.append(_build_wearable_passive(cat, slot, tier_num, canon_elem, mult=mult))
                else:
                    re_passives.append(copy.deepcopy(dict(p)))
            new_meta["anomalous_passives"] = re_passives

    # 2. Re-apply curse drawback onto ELEMENT_OPPOSITE_PENALTY[chosen_elem] if cursed
    if is_cursed:
        opp_elem = ELEMENT_OPPOSITE_PENALTY.get(canon_elem, "aether")
        new_meta["is_cursed_relic"] = True
        new_meta["is_purified_relic"] = False
        new_db = {
            "element": opp_elem,
            "res_penalty_pct": curse_pen_pct,
            "hp_drain_per_turn": curse_hp_drain,
            "label": f"Cursed Relic: -{curse_pen_pct}% {opp_elem.title()} Res & -{curse_hp_drain} HP/turn",
        }
        new_meta["cursed_drawback"] = new_db
        new_meta["anomalous_curse"] = dict(new_db)
        stat_mods[f"{opp_elem}_res"] = int(stat_mods.get(f"{opp_elem}_res", 0) or 0) - curse_pen_pct
    elif prev_meta.get("is_purified_relic"):
        new_meta["is_purified_relic"] = True

    # 3. Clean element tags
    tags = new_meta.get("tags")
    if isinstance(tags, dict):
        st_list = tags.setdefault("special_traits", [])
        if isinstance(st_list, list):
            cleaned_traits = [
                t for t in st_list
                if not str(t).startswith("elem_") and str(t) not in ANOMALOUS_ELEMENTS
            ]
            for extra_t in ("anomalous", "elemental", f"elem_{canon_elem}", canon_elem):
                if extra_t not in cleaned_traits:
                    cleaned_traits.append(extra_t)
            tags["special_traits"] = cleaned_traits
    elif isinstance(tags, list):
        cleaned_list = [
            t for t in tags
            if not str(t).startswith("elem_") and str(t) not in ANOMALOUS_ELEMENTS
        ]
        for extra_t in ("anomalous", "elemental", f"elem_{canon_elem}", canon_elem):
            if extra_t not in cleaned_list:
                cleaned_list.append(extra_t)
        new_meta["tags"] = cleaned_list

    # 4. Regenerate granted_spell deterministically in chosen_elem if already present
    has_granted_spell = bool(
        prev_meta.get("granted_spell_id")
        or (isinstance(prev_meta.get("granted_spell"), Mapping) and prev_meta["granted_spell"].get("id"))
    )
    if has_granted_spell and (is_weapon or is_accessory):
        from mechanics.magic.spells.procedural import generate_procedural_spell
        from mechanics.magic.spells.registry import register_spell

        slot_role = "weapon" if is_weapon else "accessory"
        saved_rng_state = random.getstate()
        try:
            random.seed(deterministic_seed(item_id, slot, old_e, canon_elem, scenario, "reattune_spell"))
            proc_spell = generate_procedural_spell(
                scenario="anomalous_incursions",
                tier=tier_num if tier_num in (1, 2, 3) else 3,
                element=canon_elem,
                slot_role=slot_role,
            )
        finally:
            random.setstate(saved_rng_state)
        proc_spell["is_equipment_granted"] = True
        proc_spell["source_element"] = canon_elem
        register_spell(proc_spell)
        new_meta["granted_spell"] = proc_spell
        new_meta["granted_spell_id"] = proc_spell["id"]

    if validated_passive is not None:
        new_meta["signature_passive"] = validated_passive

    if _is_bag_meta(new_meta):
        _enforce_bag_non_combat_invariants(new_meta, old_q)

    _sync_anomalous_description(new_meta)

    if not bool(prev_meta.get("custom_name_locked")):
        name_seed = dict(new_meta)
        name_seed["enchantment_theme"] = canon_elem
        name_seed["element"] = canon_elem
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, old_e, scenario)
        new_meta["name"] = new_name
        new_meta["name_parts"] = new_parts

    return normalize_dual_tier_metadata(new_meta, scenario=scenario)


def apply_reforge_affix(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    replace_affix_key: str,
    affix_choice_key: str | None,
    scenario: dict[str, Any] | str | None,
    is_anom: bool = False,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], List[str], List[Dict[str, Any]], int]:
    """Reforge a single affix (or Anomalous wearable passive) in-place without mutating name or paid price."""
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    if old_e == "none":
        raise ValueError("Enchant this item before reforging an affix.")
    slot_key, _, _ = _map_slot_key(slot, prev_meta)
    reforge_count = max(0, int(prev_meta.get("reforge_count") or 0))

    if is_anom:
        if slot_key == "weapon":
            raise ValueError("Anomalous weapons cannot reforge affixes; use reattune or switch_passive.")
        raw_passives = prev_meta.get("anomalous_passives")
        if slot_key == "accessory" or not isinstance(raw_passives, list) or not raw_passives:
            raise ValueError("This Anomalous item has no reforgable passives.")

        req_low = str(replace_affix_key or "").strip().lower()
        target_idx: Optional[int] = None
        for idx, p in enumerate(raw_passives):
            if not isinstance(p, Mapping):
                continue
            pk = _anomalous_passive_key(p).lower()
            if pk == req_low or (req_low == "combat_buff" and str(p.get("category") or "") == "combat_buff"):
                target_idx = idx
                break
        if target_idx is None:
            raise ValueError(f"Anomalous passive '{replace_affix_key}' is not present on this item.")

        candidates = build_reforge_affix_choices(
            prev_meta,
            item_id=item_id,
            slot=slot,
            replace_affix_key=replace_affix_key,
            scenario=scenario,
            is_anom=True,
        )
        if not candidates:
            raise ValueError("No alternative passives available to reforge.")

        chosen_cand: Optional[Dict[str, Any]] = None
        if affix_choice_key is not None and str(affix_choice_key).strip():
            choice_low = str(affix_choice_key).strip().lower()
            chosen_cand = next(
                (
                    c for c in candidates
                    if str(c.get("key") or "").lower() == choice_low
                    or (choice_low == "combat_buff" and str(c.get("category") or "") == "combat_buff")
                ),
                None,
            )
            if chosen_cand is None:
                raise ValueError(f"Invalid affix choice '{affix_choice_key}' for reforging '{replace_affix_key}'.")
        else:
            chosen_cand = candidates[0]

        new_meta = copy.deepcopy(dict(prev_meta))
        removed_p = copy.deepcopy(dict(new_meta["anomalous_passives"][target_idx]))
        added_p = _clean_anomalous_passive_entry(chosen_cand)
        new_meta["anomalous_passives"][target_idx] = added_p
        new_meta["reforge_count"] = reforge_count + 1
        _sync_anomalous_description(new_meta)
        return (normalize_dual_tier_metadata(new_meta, scenario=scenario), [added_p], [removed_p], [], [], 0)

    raw_existing = prev_meta.get("enchantment_affixes")
    if not isinstance(raw_existing, list) or not raw_existing:
        raise ValueError("Re-attune this legacy item once to migrate its affixes for reforging")

    replace_low = str(replace_affix_key or "").strip().lower()
    target_idx_f: Optional[int] = None
    for idx, a in enumerate(raw_existing):
        if isinstance(a, Mapping) and str(a.get("key") or "").strip().lower() == replace_low:
            target_idx_f = idx
            break
    if target_idx_f is None:
        raise ValueError(f"Affix '{replace_affix_key}' is not present on this item.")

    candidates = build_reforge_affix_choices(
        prev_meta,
        item_id=item_id,
        slot=slot,
        replace_affix_key=replace_affix_key,
        scenario=scenario,
        is_anom=False,
    )
    if not candidates:
        raise ValueError("No alternative affixes available to reforge.")

    chosen_cand_f: Optional[Dict[str, Any]] = None
    if affix_choice_key is not None and str(affix_choice_key).strip():
        choice_low = str(affix_choice_key).strip().lower()
        chosen_cand_f = next(
            (c for c in candidates if str(c.get("key") or "").strip().lower() == choice_low),
            None,
        )
        if chosen_cand_f is None:
            raise ValueError(f"Invalid affix choice '{affix_choice_key}' for reforging '{replace_affix_key}'.")
    else:
        chosen_cand_f = candidates[0]

    new_meta = copy.deepcopy(dict(prev_meta))
    removed_aff = copy.deepcopy(dict(raw_existing[target_idx_f]))
    added_aff = _strip_preview_keys(chosen_cand_f)

    mods_to_strip: List[Dict[str, Any]] = []
    mod_refund_credit = 0
    warnings: List[str] = []
    if slot_key == "weapon" and str(added_aff.get("key") or "").endswith("_convert"):
        new_meta, mods_to_strip, mod_refund_credit = strip_conflicting_conversion_mods(new_meta)
        if mods_to_strip:
            warnings.append("mods_will_be_stripped")

    _strip_affix_entry_clean(new_meta, [removed_aff])
    _apply_curated_affix_entries(new_meta, [added_aff], slot_key=slot_key)
    new_meta["enchantment_affixes"][target_idx_f] = added_aff
    new_meta["reforge_count"] = reforge_count + 1
    _enforce_bag_non_combat_invariants(new_meta, canonicalize_quality_tier(new_meta.get("quality_tier")))

    return (
        normalize_dual_tier_metadata(new_meta, scenario=scenario),
        [added_aff],
        [removed_aff],
        warnings,
        mods_to_strip,
        mod_refund_credit,
    )


def _infer_standard_theme_for_passive_switch(meta: Mapping[str, Any]) -> str:
    """Resolve canonical theme for ``switch_passive`` including legacy pre-v2 E3 items."""
    raw_theme = str(
        meta.get("enchantment_theme")
        or meta.get("element")
        or (meta.get("signature_passive") or {}).get("theme")
        or ""
    ).strip()
    canon = resolve_theme_key(raw_theme)
    if canon:
        return canon
    sig_id = str((meta.get("signature_passive") or {}).get("id") or "").strip()
    if sig_id:
        for theme_key, branches in E3_SIGNATURE_PASSIVE_BRANCHES.items():
            if any(b.get("id") == sig_id for b in branches):
                return theme_key
    raise ValueError("Unable to determine enchantment theme for passive switch.")


def apply_switch_passive(
    prev_meta: Mapping[str, Any],
    *,
    slot: str,
    passive_id: str,
    scenario: dict[str, Any] | str | None,
    is_anom: bool = False,
) -> Dict[str, Any]:
    """Switch the Branch A/B E3 (or Grade I) signature passive without modifying affixes, mods, name, or paid price."""
    cur_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    if cur_e != "mythic":
        raise ValueError("Signature passive switching is only available on Mythic (Grade I) items.")
    if not str(passive_id or "").strip():
        raise ValueError("Please specify a passive_id to switch to.")

    slot_key, _, sig_role = _map_slot_key(slot, prev_meta)
    new_meta = copy.deepcopy(dict(prev_meta))

    if is_anom:
        raw_elem = str(
            prev_meta.get("element")
            or prev_meta.get("anomalous_element")
            or (prev_meta.get("signature_passive") or {}).get("element")
            or ""
        ).strip()
        canon_elem = resolve_anomalous_element_key(raw_elem)
        if not canon_elem:
            raise ValueError("Unable to determine anomalous element for passive switch.")
        new_meta["signature_passive"] = _resolve_validated_anomalous_passive(
            canon_elem,
            role="weapon" if slot_key == "weapon" else sig_role,
            passive_id=passive_id,
        )
        _sync_anomalous_description(new_meta)
    else:
        canon_theme = _infer_standard_theme_for_passive_switch(prev_meta)
        new_meta["signature_passive"] = _resolve_validated_signature_passive(
            canon_theme,
            role=sig_role,
            passive_id=passive_id,
        )

    return normalize_dual_tier_metadata(new_meta, scenario=scenario)


def get_mod_catalog_entry(mod_id: str | None) -> Optional[Dict[str, Any]]:
    """Lookup a catalog mod definition safely by ID."""
    if not mod_id:
        return None
    entry = MOD_CATALOG.get(str(mod_id))
    return dict(entry) if entry else None


__all__ = [
    "apply_additive_anomalous_enchant",
    "apply_additive_fantasy_enchant",
    "apply_reattune_anomalous",
    "apply_reattune_fantasy",
    "apply_reforge_affix",
    "apply_switch_passive",
    "build_available_mods_payload",
    "build_mod_slots_payload",
    "build_reforge_affix_choices",
    "build_upgrade_affix_choices",
    "build_upgrade_preview",
    "collect_conversion_mods_strip_info",
    "collect_mods_strip_info",
    "compute_install_mod_cost",
    "compute_preview_deltas",
    "deterministic_seed",
    "get_mod_catalog_entry",
    "lazy_migrate_legacy_dt_model",
    "scenario_supports_mods",
]
