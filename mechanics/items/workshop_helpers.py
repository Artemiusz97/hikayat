"""Cohesive pure Layer-2 helper functions for workshop previews, additive enchanting, mods, and lazy DT migration."""
from __future__ import annotations

import copy
import hashlib
import random
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from mechanics.combat.attributes import LEGACY_FOLDED_DT_KEYS
from mechanics.items.anomalous_gear import restore_curse_drawback_penalty, upgrade_anomalous_grade
from mechanics.system.elements import is_elemental_or_metaphysical
from mechanics.items.equipment.affixes import (
    AFFIX_BUDGET_BY_E_TIER,
    apply_affix_stat_deltas,
    fold_affix_profiles,
    resolve_weapon_role,
    roll_curated_affixes,
)
from mechanics.items.equipment.metadata import (
    canonicalize_enchantment_tier,
    canonicalize_quality_tier,
    normalize_dual_tier_metadata,
)
from mechanics.items.mods import (
    MOD_CATALOG,
    get_compatible_mods,
    get_mod_slot_capacity,
    is_moddable_item,
    strip_all_mods_for_awakening,
)
from mechanics.items.naming import update_name_for_upgrade
from mechanics.items.synthesizer.matrices import (
    ELEMENT_CONVERT_KEYS,
    apply_defensive_affix_effects,
    build_signature_passive,
    carry_bonus_for_quality,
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


def _extract_installed_mods_copy(meta: Mapping[str, Any]) -> List[Dict[str, Any]]:
    comps = meta.get("components")
    if not isinstance(comps, Mapping):
        return []
    raw_mods = comps.get("mods")
    if not isinstance(raw_mods, list):
        return []
    return [copy.deepcopy(dict(m)) for m in raw_mods if isinstance(m, Mapping)]


def collect_mods_strip_info(meta: Mapping[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    """Return ``(mods_to_strip, mod_refund_credit)`` for E0->E1 awakening without mutating ``meta``."""
    mods = _extract_installed_mods_copy(meta)
    refund_credit = 0
    for rec in mods:
        cost = max(0, int(rec.get("installed_cost", 0) or 0))
        refund_credit += int(round(cost * 0.50))
    return (mods, refund_credit)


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


def _strip_affix_effects(
    meta: Dict[str, Any],
    affixes: Sequence[Mapping[str, Any]],
    *,
    damage_model: str,
    base_dmg_key: str,
) -> None:
    """Reverse the exact stat, profile, and weapon deltas recorded by explicit ``affixes``."""
    stat_mods = meta.setdefault("stat_modifiers", {})
    is_bag = _is_bag_meta(meta)

    for entry in affixes:
        if not isinstance(entry, Mapping):
            continue
        key = str(entry.get("key") or "").strip().lower()
        raw_val = entry.get("value", 0)
        if not key:
            continue
        if key == "stealth":
            val = int(round(float(raw_val or 0)))
            sp = meta.get("stealth_profile")
            if isinstance(sp, dict):
                noise_cut = max(1, int(round(val / 2)))
                sp["noise"] = int(sp.get("noise", 0) or 0) + noise_cut
                sp["concealment"] = int(sp.get("concealment", 0) or 0) - val
        elif key == "thermal_comfort":
            val = int(round(float(raw_val or 0)))
            tp = meta.get("thermal_profile")
            if isinstance(tp, dict):
                tp["insulation"] = int(tp.get("insulation", 0) or 0) - val
                tp["breathability"] = int(tp.get("breathability", 0) or 0) - val
        elif key == "carry_bonus":
            val = int(round(float(raw_val or 0)))
            tags = meta.get("utility_tags")
            if isinstance(tags, list):
                for idx, tag in enumerate(tags):
                    tag_s = str(tag or "")
                    if tag_s.startswith("carry_bonus:"):
                        try:
                            cur_cb = int(tag_s.split(":", 1)[1].strip())
                        except (TypeError, ValueError):
                            cur_cb = 0
                        rem_cb = cur_cb - val
                        if rem_cb > 0:
                            tags[idx] = f"carry_bonus:{rem_cb}"
                        else:
                            tags.pop(idx)
                        break
        elif key.endswith("_convert"):
            stat_mods.pop(key, None)
            meta.pop("elem_convert_type", None)
            meta.pop("elem_convert_pct", None)
            meta.pop("element", None)
            if damage_model == "catalyst":
                meta["damage_types"] = {"magical": 1.0}
                for prof in (meta.get("attack_profiles") or {}).values():
                    if isinstance(prof, dict) and prof.get("damage_model") != "melee_mult":
                        prof["damage_type"] = "magical"
            elif meta.get("item_type") == "Weapon":
                meta["damage_types"] = {base_dmg_key: 1.0}
                for prof in (meta.get("attack_profiles") or {}).values():
                    if isinstance(prof, dict) and prof.get("damage_model") != "melee_mult":
                        prof["damage_type"] = base_dmg_key
        elif key == "elemental_amp":
            amp_el = str(entry.get("element") or "").strip().lower()
            existing_amp = stat_mods.get("elemental_amp")
            if amp_el and isinstance(existing_amp, dict):
                rem = round(float(existing_amp.get(amp_el, 0.0) or 0.0) - float(raw_val or 0.0), 2)
                if rem > 0.0:
                    existing_amp[amp_el] = rem
                else:
                    existing_amp.pop(amp_el, None)
                if not existing_amp:
                    stat_mods.pop("elemental_amp", None)
        elif key == "armor_penetration":
            rem = round(max(0.0, float(stat_mods.get(key, 0.0) or 0.0) - float(raw_val or 0.0)), 2)
            if rem > 0.0:
                stat_mods[key] = rem
            else:
                stat_mods.pop(key, None)
            meta[key] = max(0.0, round(float(meta.get(key, 0.0) or 0.0) - float(raw_val or 0.0), 2))
        elif key == "init_mod":
            val = int(round(float(raw_val or 0)))
            rem = int(stat_mods.get(key, 0) or 0) - val
            if rem != 0:
                stat_mods[key] = rem
            else:
                stat_mods.pop(key, None)
            meta[key] = int(meta.get(key, 0) or 0) - val
        elif key == "block_chance":
            val = int(round(float(raw_val or 0)))
            rem = int(stat_mods.get(key, 0) or 0) - val
            if rem != 0:
                stat_mods[key] = rem
            else:
                stat_mods.pop(key, None)
            if not is_bag:
                meta["block_chance"] = max(0, int(meta.get("block_chance", 0) or 0) - val)
        elif key == "cha":
            val = int(round(float(raw_val or 0)))
            rem = int(stat_mods.get("cha", 0) or 0) - val
            if rem != 0:
                stat_mods["cha"] = rem
            else:
                stat_mods.pop("cha", None)
            soc = meta.get("social_profile")
            if isinstance(soc, dict):
                soc["impression_bonus"] = max(0, int(soc.get("impression_bonus", 0) or 0) - max(1, val))
        elif key in ("atk_pct", "matk_pct", "poise_shred", "lifesteal", "ambush_bonus"):
            rem = round(float(stat_mods.get(key, 0.0) or 0.0) - float(raw_val or 0.0), 2)
            if rem > 0.0:
                stat_mods[key] = rem
            else:
                stat_mods.pop(key, None)
        else:
            val = int(round(float(raw_val or 0)))
            rem = int(stat_mods.get(key, 0) or 0) - val
            if rem != 0:
                stat_mods[key] = rem
            else:
                stat_mods.pop(key, None)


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


def apply_additive_fantasy_enchant(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    new_e: str,
    chosen_theme: str,
    scenario: dict[str, Any] | str | None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Additively upgrade Fantasy/magic-enabled enchantment tier, appending exactly 1 affix."""
    new_meta = copy.deepcopy(dict(prev_meta))
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    eff_theme = str(chosen_theme or new_meta.get("enchantment_theme") or "arcane")
    if old_e != "none" and prev_meta.get("enchantment_theme"):
        eff_theme = str(prev_meta["enchantment_theme"])

    if old_e == "none" and (new_meta.get("components") or {}).get("mods"):
        new_meta, _, _ = strip_all_mods_for_awakening(new_meta)

    slot_key, weapon_role, sig_role = _map_slot_key(slot, new_meta)
    traits = new_meta.get("traits") if isinstance(new_meta.get("traits"), Mapping) else {}
    damage_model = str(new_meta.get("damage_model") or traits.get("damage_model") or "melee_mult")
    base_dmg_key = "ballistic" if (weapon_role == "ranged" and traits.get("family") == "firearm") else "physical"

    existing_affixes = [
        copy.deepcopy(dict(a))
        for a in (new_meta.get("enchantment_affixes") or [])
        if isinstance(a, Mapping)
    ]
    exclude_keys = [str(a.get("key") or "") for a in existing_affixes if a.get("key")]
    rng_obj = random.Random(deterministic_seed(item_id, slot, old_e, new_e, eff_theme, scenario, "additive"))

    added_affixes, stat_deltas = roll_curated_affixes(
        slot_key=slot_key,
        scenario=scenario,
        e_tier=new_e,
        theme=eff_theme,
        weapon_role=weapon_role,
        rng_obj=rng_obj,
        count=1,
        exclude_keys=exclude_keys,
    )
    apply_affix_stat_deltas(new_meta, stat_deltas, damage_model=damage_model, base_dmg_key=base_dmg_key)
    fold_affix_profiles(new_meta, added_affixes)
    if slot_key in _DEFENSIVE_SLOTS_SET and not _is_bag_meta(new_meta):
        apply_defensive_affix_effects(new_meta, stat_deltas)

    new_meta["enchantment_affixes"] = [*existing_affixes, *added_affixes]
    new_meta["enchantment_theme"] = eff_theme
    new_meta["enchantment_tier"] = new_e
    restore_curse_drawback_penalty(new_meta)

    if new_e == "mythic":
        new_meta["signature_passive"] = build_signature_passive(eff_theme, role=sig_role)

    tags = new_meta.get("tags")
    if isinstance(tags, dict) and eff_theme in ELEMENT_CONVERT_KEYS:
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
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Re-attune theme preserving custom bonuses when explicit affixes exist, else legacy fallback."""
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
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
        added = list(synth_meta.get("enchantment_affixes") or [])
        return (synth_meta, added, [], ["legacy_affixes_will_reroll"])

    new_meta = copy.deepcopy(dict(prev_meta))
    removed_affixes = [copy.deepcopy(dict(a)) for a in raw_existing if isinstance(a, Mapping)]
    slot_key, weapon_role, sig_role = _map_slot_key(slot, new_meta)
    traits = new_meta.get("traits") if isinstance(new_meta.get("traits"), Mapping) else {}
    damage_model = str(new_meta.get("damage_model") or traits.get("damage_model") or "melee_mult")
    base_dmg_key = "ballistic" if (weapon_role == "ranged" and traits.get("family") == "firearm") else "physical"

    _strip_affix_effects(new_meta, removed_affixes, damage_model=damage_model, base_dmg_key=base_dmg_key)
    budget = AFFIX_BUDGET_BY_E_TIER.get(old_e, 1)
    rng_obj = random.Random(deterministic_seed(item_id, slot, old_e, chosen_theme, scenario, "reattune"))
    added_affixes, stat_deltas = roll_curated_affixes(
        slot_key=slot_key,
        scenario=scenario,
        e_tier=old_e,
        theme=chosen_theme,
        weapon_role=weapon_role,
        rng_obj=rng_obj,
        count=budget,
    )
    apply_affix_stat_deltas(new_meta, stat_deltas, damage_model=damage_model, base_dmg_key=base_dmg_key)
    fold_affix_profiles(new_meta, added_affixes)
    if slot_key in _DEFENSIVE_SLOTS_SET and not _is_bag_meta(new_meta):
        apply_defensive_affix_effects(new_meta, stat_deltas)

    new_meta["enchantment_affixes"] = added_affixes
    new_meta["enchantment_theme"] = chosen_theme
    new_meta["enchantment_tier"] = old_e
    restore_curse_drawback_penalty(new_meta)
    if old_e == "mythic":
        new_meta["signature_passive"] = build_signature_passive(chosen_theme, role=sig_role)

    _enforce_bag_non_combat_invariants(new_meta, old_q)
    if not bool(prev_meta.get("custom_name_locked")):
        name_seed = dict(new_meta)
        name_seed["enchantment_theme"] = chosen_theme
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, old_e, scenario)
        new_meta["name"] = new_name
        new_meta["name_parts"] = new_parts

    return (normalize_dual_tier_metadata(new_meta, scenario=scenario), added_affixes, removed_affixes, [])


def apply_additive_anomalous_enchant(
    prev_meta: Mapping[str, Any],
    *,
    item_id: Any,
    slot: str,
    new_e: str,
    chosen_elem: str,
    scenario: dict[str, Any] | str | None,
) -> Dict[str, Any]:
    """Additively awaken or upgrade Anomalous Resonance while preserving spells, passives, and tags."""
    old_q = canonicalize_quality_tier(prev_meta.get("quality_tier"))
    old_e = canonicalize_enchantment_tier(prev_meta.get("enchantment_tier"))
    base_meta = copy.deepcopy(dict(prev_meta))
    if old_e == "none" and (base_meta.get("components") or {}).get("mods"):
        base_meta, _, _ = strip_all_mods_for_awakening(base_meta)

    seed = deterministic_seed(item_id, slot, old_e, new_e, chosen_elem, scenario, "anomalous")
    upgraded = upgrade_anomalous_grade(
        base_meta,
        target_enchantment_tier=new_e,
        element=chosen_elem,
        rng=random.Random(seed),
    )

    # Preserve campus / academic / utility / garment / relic metadata verbatim
    prev_soc = prev_meta.get("social_profile") if isinstance(prev_meta.get("social_profile"), Mapping) else {}
    prev_traits = prev_meta.get("traits") if isinstance(prev_meta.get("traits"), Mapping) else {}
    if prev_soc.get("style"):
        upgraded.setdefault("social_profile", {})["style"] = prev_soc["style"]
    if prev_traits.get("style"):
        upgraded.setdefault("traits", {})["style"] = prev_traits["style"]

    merged_u_tags: List[str] = []
    for tag in [*(prev_meta.get("utility_tags") or []), *(upgraded.get("utility_tags") or [])]:
        t_str = str(tag).strip()
        if not t_str:
            continue
        if t_str.startswith("carry_bonus:"):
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

    if _is_bag_meta(prev_meta):
        upgraded.setdefault("traits", {})["family"] = "bag"
        _enforce_bag_non_combat_invariants(upgraded, old_q)

    if not bool(prev_meta.get("custom_name_locked")):
        name_seed = dict(upgraded)
        name_seed["enchantment_theme"] = upgraded.get("enchantment_theme") or upgraded.get("element") or chosen_elem
        name_seed["element"] = upgraded.get("element") or chosen_elem
        new_name, new_parts = update_name_for_upgrade(name_seed, old_q, old_q, old_e, new_e, scenario)
        upgraded["name"] = new_name
        upgraded["name_parts"] = new_parts

    return normalize_dual_tier_metadata(upgraded, scenario=scenario)


def get_mod_catalog_entry(mod_id: str | None) -> Optional[Dict[str, Any]]:
    """Lookup a catalog mod definition safely by ID."""
    if not mod_id:
        return None
    entry = MOD_CATALOG.get(str(mod_id))
    return dict(entry) if entry else None


__all__ = [
    "apply_additive_anomalous_enchant",
    "apply_additive_fantasy_enchant",
    "apply_reattune_fantasy",
    "build_available_mods_payload",
    "build_mod_slots_payload",
    "build_upgrade_preview",
    "collect_mods_strip_info",
    "compute_install_mod_cost",
    "compute_preview_deltas",
    "deterministic_seed",
    "get_mod_catalog_entry",
    "lazy_migrate_legacy_dt_model",
    "scenario_supports_mods",
]
