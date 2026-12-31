"""Curated role-, slot-, and genre-filtered affix rolling, deterministic choices, and profile folding (Layer 2 — Schema v2).

Consumes static catalog definitions from ``mechanics/items/equipment/affix_catalog.py``
and enforces strict E0-E3 budgets, grouped defensive wards, role isolation
(melee/ranged/catalyst), zero Fantasy/Steampunk ballistic/tech bleeding,
tier-scaled ``impression_bonus`` / legacy ``cha``/``per`` secondary bonuses, and symmetric effect stripping.
"""
from __future__ import annotations

import copy
import hashlib
import random
from typing import Any, Collection, Mapping, Sequence

from content.scenario_data import (
    is_anomalous_incursions_scenario,
    is_magic_enabled_scenario,
    is_non_combat_scenario,
    resolve_scenario_key,
    resolve_tag_keys,
)
from mechanics.items.equipment.affix_catalog import (
    AFFIX_BUDGET_BY_E_TIER,
    CURATED_AFFIX_POOL,
    _E_TIER_ORDER,
    _MAGIC_GENRES,
    _PROFILE_ONLY_AFFIXES,
    _RATIO_STATS,
    _RATIO_STAT_CAPS,
    _UNDERGARMENT_SLOTS,
    _WEAPON_SLOTS,
)
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_theme_key

_CORE_STAT_KEYS: frozenset[str] = frozenset({
    "str", "str_", "per", "per_", "end", "end_",
    "cha", "int", "int_", "agi", "luk", "luck",
})

_BAG_ARCHETYPES: frozenset[str] = frozenset({
    "school_satchel",
    "canvas_backpack",
    "tote_bag",
    "binder_folder",
})


def _is_bag_meta(meta: Mapping[str, Any]) -> bool:
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    if str(traits.get("family") or "").strip().lower() == "bag":
        return True
    return str(meta.get("archetype") or "").strip().lower() in _BAG_ARCHETYPES


def _normalize_slot_key(slot_key: str) -> str:
    raw = str(slot_key or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in ("main_weapon", "weapon"):
        return "weapon"
    if raw in ("off_hand_weapon", "off_hand", "offhand"):
        return "off_hand_weapon"
    if raw.startswith("accessory"):
        return "accessory"
    if raw in _UNDERGARMENT_SLOTS:
        return "undergarment"
    if raw in ("outer_top", "inner_top", "bottom", "clothing"):
        return raw
    if raw in ("armor", "body", "chest"):
        return "armor"
    if raw == "shield":
        return "shield"
    if raw in ("head", "headwear", "helmet"):
        return "head"
    if raw in ("face", "facewear", "eyewear", "mask", "goggles"):
        return "face"
    if raw in ("gloves", "glove", "hands", "gauntlets"):
        return "gloves"
    if raw in ("shoes", "boots", "feet", "footwear"):
        return "shoes"
    if raw == "combat_wearable":
        return "combat_wearable"
    return raw


def _normalize_affix_theme(theme: str | None) -> str | None:
    if not theme:
        return None
    resolved = resolve_theme_key(theme)
    if resolved:
        return resolved
    return str(theme).strip().lower().replace("-", "_").replace(" ", "_")


def _resolve_affix_genre(scenario: dict[str, Any] | str | None) -> str:
    if scenario is None:
        return "fantasy"
    if not is_magic_enabled_scenario(scenario):
        return "non_magic"
    if is_non_combat_scenario(scenario) and not is_anomalous_incursions_scenario(scenario):
        return "non_combat"
    if is_anomalous_incursions_scenario(scenario):
        return "anomalous"
    if isinstance(scenario, Mapping):
        raw_tags = scenario.get("tags")
        tags = set(resolve_tag_keys(raw_tags)) if raw_tags else set()
        raw_str = str(scenario.get("key") or scenario.get("id") or scenario.get("scenario") or "").strip().lower()
    else:
        raw_str = str(scenario or "fantasy").strip().lower()
        if raw_str.startswith("custom_combinator_"):
            tags = set(resolve_tag_keys(raw_str[len("custom_combinator_"):]))
        else:
            tags = set(resolve_tag_keys(resolve_scenario_key(raw_str)))
    if "steampunk" in tags or "steampunk" in raw_str:
        return "steampunk"
    if "dark_fantasy" in tags or "dark_fantasy" in raw_str:
        return "dark_fantasy"
    if "isekai" in tags or "isekai" in raw_str:
        return "isekai"
    if "urban_fantasy" in tags or "urban_fantasy" in raw_str:
        return "urban_fantasy"
    return "fantasy"


def resolve_weapon_role(meta: Mapping[str, Any]) -> str:
    """Classify a weapon metadata dict as 'melee', 'ranged', or 'catalyst'."""
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else {}
    damage_model = str(meta.get("damage_model") or traits.get("damage_model") or "").strip().lower()
    family = str(traits.get("family") or "").strip().lower()
    arch = str(meta.get("archetype") or "").strip().lower()
    raw_modes = meta.get("attack_types") or traits.get("attack_modes") or ()
    modes = {str(m).strip().lower() for m in raw_modes if m}

    if damage_model == "catalyst" or "magic_channel" in modes or family == "catalyst" or arch in ("wand", "staff"):
        return "catalyst"
    if (
        damage_model in ("projectile_flat", "draw_hybrid")
        or "ranged" in modes
        or family in ("bow", "crossbow", "firearm", "energy_weapon", "explosive", "thrown")
    ):
        return "ranged"
    return "melee"


def get_eligible_affixes(
    slot_key: str,
    scenario: dict[str, Any] | str | None,
    *,
    weapon_role: str | None = None,
    e_tier: str = "minor",
    theme: str | None = None,
    exclude_keys: Collection[str] = (),
) -> list[str]:
    """Return all curated affix keys eligible for the given slot, scenario, role, tier, and theme."""
    norm_slot = _normalize_slot_key(slot_key)
    if norm_slot in _UNDERGARMENT_SLOTS:
        return []
    tier_norm = str(e_tier or "none").strip().lower()
    tier_rank = _E_TIER_ORDER.get(tier_norm, 0)
    if tier_rank <= 0:
        return []
    genre = _resolve_affix_genre(scenario)
    if genre not in _MAGIC_GENRES:
        return []

    is_weapon_slot = norm_slot in _WEAPON_SLOTS
    eff_role = str(weapon_role or "melee").strip().lower() if is_weapon_slot else None
    norm_theme = _normalize_affix_theme(theme)
    excluded = {str(k) for k in exclude_keys if k}
    has_existing_convert = any(k.endswith("_convert") for k in excluded)

    eligible: list[str] = []
    for a_key, a_def in CURATED_AFFIX_POOL.items():
        if a_key in excluded:
            continue
        if norm_slot not in a_def["allowed_slots"]:
            continue
        if genre not in a_def["allowed_genres"]:
            continue
        min_tier = a_def.get("slot_min_e_tier", {}).get(norm_slot, a_def["min_e_tier"])
        if tier_rank < _E_TIER_ORDER.get(min_tier, 1):
            continue
        if is_weapon_slot:
            allowed_roles = a_def["allowed_weapon_roles"]
            if allowed_roles and eff_role not in allowed_roles:
                continue
        if a_key.endswith("_convert"):
            if has_existing_convert:
                continue
            if norm_theme is not None and a_key != f"{norm_theme}_convert":
                continue
        eligible.append(a_key)
    return eligible


def _build_affix_entry_and_delta(
    a_key: str,
    rolled_int: int,
    tier_norm: str,
    norm_theme: str,
) -> tuple[dict[str, Any], Any]:
    """Build a normalized affix entry dict and its scalar/map delta value."""
    a_def = CURATED_AFFIX_POOL[a_key]
    is_pct = bool(a_def["is_pct"])

    if a_key.endswith("_convert"):
        elem = str(a_def.get("element") or a_key[:-len("_convert")])
        ratio_val = min(0.50, round(rolled_int / 100.0, 2))
        return (
            {
                "key": a_key,
                "value": ratio_val,
                "tier": tier_norm,
                "is_pct": True,
                "element": elem,
            },
            ratio_val,
        )
    if a_key == "elemental_amp":
        amp_elem = norm_theme if norm_theme in CANONICAL_ELEMENTS else "arcane"
        ratio_val = min(0.60, round(rolled_int / 100.0, 2))
        return (
            {
                "key": a_key,
                "value": ratio_val,
                "tier": tier_norm,
                "is_pct": True,
                "element": amp_elem,
            },
            (amp_elem, ratio_val),
        )
    if a_key in _RATIO_STATS:
        ratio_val = round(rolled_int / 100.0, 2)
        cap = _RATIO_STAT_CAPS.get(a_key)
        if cap is not None:
            ratio_val = min(cap, ratio_val)
        return (
            {
                "key": a_key,
                "value": ratio_val,
                "tier": tier_norm,
                "is_pct": is_pct,
            },
            ratio_val,
        )
    if a_key in ("cha", "per"):
        clamped_stat = max(-1, min(1, int(rolled_int)))
        entry: dict[str, Any] = {
            "key": a_key,
            "value": clamped_stat,
            "tier": tier_norm,
            "is_pct": False,
        }
        sec_by_tier = a_def.get("secondary_bonus_by_tier")
        if isinstance(sec_by_tier, Mapping):
            sec_bonus = sec_by_tier.get(tier_norm)
            if isinstance(sec_bonus, Mapping) and sec_bonus:
                entry["secondary_bonus"] = dict(sec_bonus)
        return (entry, clamped_stat)
    return (
        {
            "key": a_key,
            "value": int(rolled_int),
            "tier": tier_norm,
            "is_pct": is_pct,
        },
        int(rolled_int),
    )


def _select_candidate_keys(
    candidates: Sequence[str],
    *,
    norm_theme: str,
    target_count: int,
    rng_obj: Any,
    sort_pool: bool = False,
) -> list[str]:
    """Select up to ``target_count`` distinct keys prioritizing ``<theme>_convert`` or theme match."""
    ordered = sorted(candidates) if sort_pool else list(candidates)
    chosen: list[str] = []
    conv_pref = f"{norm_theme}_convert"
    if conv_pref in ordered:
        chosen.append(conv_pref)
    else:
        themed_pool = [
            k for k in ordered
            if norm_theme in (CURATED_AFFIX_POOL[k].get("themes") or ()) and not k.endswith("_convert")
        ]
        if themed_pool:
            chosen.append(str(rng_obj.choice(themed_pool)))

    remaining = [k for k in ordered if k not in chosen]
    if any(k.endswith("_convert") for k in chosen):
        remaining = [k for k in remaining if not k.endswith("_convert")]

    while len(chosen) < target_count and remaining:
        pick = str(rng_obj.choice(remaining))
        remaining.remove(pick)
        chosen.append(pick)
        if pick.endswith("_convert"):
            remaining = [k for k in remaining if not k.endswith("_convert")]
    return chosen


def roll_curated_affixes(
    *,
    slot_key: str,
    scenario: dict[str, Any] | str | None,
    e_tier: str,
    theme: str,
    weapon_role: str | None = None,
    rng_obj: Any = None,
    count: int | None = None,
    exclude_keys: Collection[str] = (),
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Roll strictly budgeted curated affixes and return `(affix_entries, stat_deltas)`."""
    _rng = rng_obj if rng_obj is not None else random
    tier_norm = str(e_tier or "none").strip().lower()
    budget = AFFIX_BUDGET_BY_E_TIER.get(tier_norm, 0) if count is None else max(0, int(count))
    if budget <= 0:
        return ([], {})

    norm_theme = _normalize_affix_theme(theme) or "arcane"
    candidates = get_eligible_affixes(
        slot_key,
        scenario,
        weapon_role=weapon_role,
        e_tier=tier_norm,
        theme=norm_theme,
        exclude_keys=exclude_keys,
    )
    if not candidates:
        return ([], {})

    chosen = _select_candidate_keys(
        candidates,
        norm_theme=norm_theme,
        target_count=budget,
        rng_obj=_rng,
        sort_pool=False,
    )

    affix_entries: list[dict[str, Any]] = []
    stat_deltas: dict[str, Any] = {}

    for a_key in chosen:
        a_def = CURATED_AFFIX_POOL[a_key]
        lo, hi = a_def["ranges"].get(tier_norm, (0, 0))
        if hi <= 0:
            continue
        rolled_int = int(_rng.randint(lo, hi))
        entry, delta = _build_affix_entry_and_delta(a_key, rolled_int, tier_norm, norm_theme)
        affix_entries.append(entry)

        if a_key.endswith("_convert"):
            stat_deltas[a_key] = delta
        elif a_key == "elemental_amp":
            amp_elem, ratio_val = delta
            amp_map = stat_deltas.setdefault("elemental_amp", {})
            amp_map[amp_elem] = round(float(amp_map.get(amp_elem, 0.0)) + ratio_val, 2)
        elif a_key in _RATIO_STATS:
            new_ratio = round(float(stat_deltas.get(a_key, 0.0)) + float(delta), 2)
            cap = _RATIO_STAT_CAPS.get(a_key)
            if cap is not None:
                new_ratio = min(cap, new_ratio)
            stat_deltas[a_key] = new_ratio
        elif a_key in ("cha", "per"):
            stat_deltas[a_key] = max(-1, min(1, int(stat_deltas.get(a_key, 0)) + int(delta)))
        else:
            stat_deltas[a_key] = int(stat_deltas.get(a_key, 0)) + int(delta)

    return (affix_entries, stat_deltas)


def generate_affix_choices(
    *,
    slot_key: str,
    scenario: dict[str, Any] | str | None,
    e_tier: str,
    theme: str,
    weapon_role: str | None = None,
    exclude_keys: Collection[str] = (),
    seed_parts: Sequence[Any] = (),
    count: int = 3,
) -> list[dict[str, Any]]:
    """Generate up to ``count`` deterministic distinct affix candidates seeded via SHA-256."""
    target_count = max(0, int(count))
    if target_count <= 0:
        return []
    tier_norm = str(e_tier or "none").strip().lower()
    if AFFIX_BUDGET_BY_E_TIER.get(tier_norm, 0) <= 0:
        return []

    norm_theme = _normalize_affix_theme(theme) or "arcane"
    candidates = get_eligible_affixes(
        slot_key,
        scenario,
        weapon_role=weapon_role,
        e_tier=tier_norm,
        theme=norm_theme,
        exclude_keys=exclude_keys,
    )
    if not candidates:
        return []

    raw_seed_tokens = (
        tuple(str(p) for p in seed_parts)
        if seed_parts
        else (
            str(slot_key),
            _resolve_affix_genre(scenario),
            tier_norm,
            norm_theme,
            str(weapon_role or ""),
            ",".join(sorted(str(k) for k in exclude_keys if k)),
        )
    )
    digest = hashlib.sha256("|".join(raw_seed_tokens).encode("utf-8")).digest()
    rng_obj = random.Random(int.from_bytes(digest[:8], "big"))

    chosen = _select_candidate_keys(
        candidates,
        norm_theme=norm_theme,
        target_count=target_count,
        rng_obj=rng_obj,
        sort_pool=True,
    )

    choices: list[dict[str, Any]] = []
    for a_key in chosen:
        a_def = CURATED_AFFIX_POOL[a_key]
        lo, hi = a_def["ranges"].get(tier_norm, (0, 0))
        if hi <= 0:
            continue
        rolled_int = int(rng_obj.randint(lo, hi))
        entry, _ = _build_affix_entry_and_delta(a_key, rolled_int, tier_norm, norm_theme)
        choices.append(entry)
    return choices


def apply_affix_stat_deltas(
    meta: dict[str, Any],
    stat_deltas: Mapping[str, Any],
    *,
    damage_model: str = "melee_mult",
    base_dmg_key: str = "physical",
) -> None:
    """Apply rolled ``stat_deltas`` onto ``meta['stat_modifiers']`` and synchronized weapon fields."""
    if not stat_deltas:
        return
    stat_mods: dict[str, Any] = meta.setdefault("stat_modifiers", {})
    for k, val in stat_deltas.items():
        if k in _PROFILE_ONLY_AFFIXES or str(k).strip().lower() in _CORE_STAT_KEYS:
            continue
        if k.endswith("_convert"):
            for existing_k in [ek for ek in stat_mods if ek.endswith("_convert")]:
                stat_mods.pop(existing_k, None)
            conv_pct = min(0.50, round(float(val), 2))
            elem = k[:-len("_convert")]
            stat_mods[k] = conv_pct
            meta["elem_convert_type"] = elem
            meta["elem_convert_pct"] = conv_pct
            meta["element"] = elem
            if damage_model == "catalyst" or base_dmg_key == elem:
                meta["damage_types"] = {elem: 1.0}
                for prof in (meta.get("attack_profiles") or {}).values():
                    if isinstance(prof, dict) and prof.get("damage_model") != "melee_mult":
                        prof["damage_type"] = elem
            else:
                meta["damage_types"] = {base_dmg_key: round(1.0 - conv_pct, 2), elem: conv_pct}
        elif k == "elemental_amp" and isinstance(val, Mapping):
            existing_amp = stat_mods.get("elemental_amp")
            amp_dict = copy.deepcopy(dict(existing_amp)) if isinstance(existing_amp, Mapping) else {}
            for amp_el, amp_v in val.items():
                amp_key = str(amp_el or "").strip().lower()
                if amp_key:
                    amp_dict[amp_key] = min(0.60, round(float(amp_dict.get(amp_key, 0.0)) + float(amp_v), 2))
            stat_mods["elemental_amp"] = amp_dict
        elif k == "armor_penetration":
            new_ap = min(0.75, round(float(meta.get("armor_penetration", 0.0) or 0.0) + float(val), 2))
            meta["armor_penetration"] = new_ap
            stat_mods["armor_penetration"] = new_ap
        elif k == "init_mod":
            new_init = int(meta.get("init_mod", 0) or 0) + int(val)
            meta["init_mod"] = new_init
            stat_mods["init_mod"] = new_init
        elif k in _RATIO_STATS:
            new_f = round(float(stat_mods.get(k, 0.0) or 0.0) + float(val), 2)
            cap = _RATIO_STAT_CAPS.get(k)
            if cap is not None:
                new_f = min(cap, new_f)
            stat_mods[k] = new_f
        else:
            stat_mods[k] = int(stat_mods.get(k, 0) or 0) + int(val)


def fold_affix_profiles(meta: dict[str, Any], affixes: Sequence[Mapping[str, Any]]) -> None:
    """Fold cross-system affixes and tier-scaled ``secondary_bonus`` values onto ``meta``."""
    for entry in affixes or ():
        if not isinstance(entry, Mapping):
            continue
        key = str(entry.get("key") or "").strip().lower()
        raw_val = entry.get("value", 0)
        try:
            val = int(round(float(raw_val or 0)))
        except (TypeError, ValueError):
            continue
        if val <= 0:
            continue

        sec = entry.get("secondary_bonus") if isinstance(entry.get("secondary_bonus"), Mapping) else None

        if key == "stealth":
            sp = meta.setdefault("stealth_profile", {"noise": 0, "concealment": 0})
            if isinstance(sp, dict):
                noise_cut = max(1, int(round(val / 2)))
                sp["noise"] = max(0, int(sp.get("noise", 0) or 0) - noise_cut)
                sp["concealment"] = int(sp.get("concealment", 0) or 0) + val
        elif key == "thermal_comfort":
            tp = meta.setdefault(
                "thermal_profile",
                {"insulation": 0, "breathability": 0, "waterproof": False, "hazard_seal": False},
            )
            if isinstance(tp, dict):
                tp["insulation"] = int(tp.get("insulation", 0) or 0) + val
                tp["breathability"] = int(tp.get("breathability", 0) or 0) + val
        elif key == "impression_bonus":
            soc = meta.setdefault(
                "social_profile",
                {"style": "casual", "visibility": "concealable", "impression_bonus": 0},
            )
            if isinstance(soc, dict):
                soc["impression_bonus"] = int(soc.get("impression_bonus", 0) or 0) + val
        elif key == "cha":
            # Legacy compatibility: fold into social impression only, never into Core Attributes.
            imp_delta = int(sec["impression_bonus"]) if (sec is not None and sec.get("impression_bonus") is not None) else max(1, val)
            soc = meta.setdefault(
                "social_profile",
                {"style": "casual", "visibility": "concealable", "impression_bonus": 0},
            )
            if isinstance(soc, dict):
                soc["impression_bonus"] = int(soc.get("impression_bonus", 0) or 0) + imp_delta
        elif key == "per":
            # Legacy compatibility: fold non-core secondary combat bonuses only, never PER.
            stat_mods = meta.setdefault("stat_modifiers", {})
            if isinstance(stat_mods, dict) and sec is not None:
                for sb_k, sb_v in sec.items():
                    if sb_k == "impression_bonus" or str(sb_k).strip().lower() in _CORE_STAT_KEYS:
                        continue
                    sb_int = int(round(float(sb_v or 0)))
                    if sb_int != 0:
                        stat_mods[sb_k] = int(stat_mods.get(sb_k, 0) or 0) + sb_int
        elif key == "carry_bonus":
            tags = meta.setdefault("utility_tags", [])
            if isinstance(tags, list):
                existing_idx: int | None = None
                existing_val = 0
                for idx, tag in enumerate(tags):
                    tag_s = str(tag or "")
                    if tag_s.startswith("carry_bonus:"):
                        existing_idx = idx
                        try:
                            existing_val = int(tag_s.split(":", 1)[1].strip())
                        except (TypeError, ValueError):
                            existing_val = 0
                        break
                updated_tag = f"carry_bonus:{existing_val + val}"
                if existing_idx is not None:
                    tags[existing_idx] = updated_tag
                else:
                    tags.append(updated_tag)


def strip_affix_effects(
    meta: dict[str, Any],
    affixes: Sequence[Mapping[str, Any]],
    *,
    damage_model: str,
    base_dmg_key: str,
) -> None:
    """Reverse the exact stat, profile, ``secondary_bonus``, and weapon deltas recorded by ``affixes``."""
    stat_mods = meta.setdefault("stat_modifiers", {})
    is_bag = _is_bag_meta(meta)

    for entry in affixes or ():
        if not isinstance(entry, Mapping):
            continue
        key = str(entry.get("key") or "").strip().lower()
        raw_val = entry.get("value", 0)
        if not key:
            continue
        sec = entry.get("secondary_bonus") if isinstance(entry.get("secondary_bonus"), Mapping) else None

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
        elif key == "impression_bonus":
            val = int(round(float(raw_val or 0)))
            soc = meta.get("social_profile")
            if isinstance(soc, dict):
                soc["impression_bonus"] = max(0, int(soc.get("impression_bonus", 0) or 0) - val)
        elif key == "cha":
            val = int(round(float(raw_val or 0)))
            if "cha" in stat_mods:
                rem = int(stat_mods.get("cha", 0) or 0) - val
                if rem != 0:
                    stat_mods["cha"] = rem
                else:
                    stat_mods.pop("cha", None)
            imp_delta = int(sec["impression_bonus"]) if (sec is not None and sec.get("impression_bonus") is not None) else max(1, val)
            soc = meta.get("social_profile")
            if isinstance(soc, dict):
                soc["impression_bonus"] = max(0, int(soc.get("impression_bonus", 0) or 0) - imp_delta)
        elif key in _RATIO_STATS:
            rem = round(float(stat_mods.get(key, 0.0) or 0.0) - float(raw_val or 0.0), 2)
            if rem > 0.0:
                stat_mods[key] = rem
            else:
                stat_mods.pop(key, None)
        else:
            if key not in _CORE_STAT_KEYS or key in stat_mods:
                val = int(round(float(raw_val or 0)))
                rem = int(stat_mods.get(key, 0) or 0) - val
                if rem != 0:
                    stat_mods[key] = rem
                else:
                    stat_mods.pop(key, None)

        if sec is not None:
            for sb_k, sb_v in sec.items():
                if sb_k == "impression_bonus":
                    continue
                sb_int = int(round(float(sb_v or 0)))
                rem_sb = int(stat_mods.get(sb_k, 0) or 0) - sb_int
                if rem_sb != 0:
                    stat_mods[sb_k] = rem_sb
                else:
                    stat_mods.pop(sb_k, None)


__all__ = [
    "AFFIX_BUDGET_BY_E_TIER",
    "CURATED_AFFIX_POOL",
    "apply_affix_stat_deltas",
    "fold_affix_profiles",
    "generate_affix_choices",
    "get_eligible_affixes",
    "resolve_weapon_role",
    "roll_curated_affixes",
    "strip_affix_effects",
]
