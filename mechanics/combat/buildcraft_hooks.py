"""Twelve cross-slot-capped combat buildcraft hooks and deterministic runtime helpers (Layer 2).

Belongs here: `BUILDCRAFT_CAPS`, `aggregate_buildcraft_stats()` with active-hand weapon
scoping and clothing suppression handling, and pure combat helpers for crit damage,
execute scaling, on-hit procs (`mp_on_hit`, `bleed_chance`), on-kill rewards
(`hp_on_kill`, `mp_on_kill`), and reactive counter/riposte hits.
"""
from __future__ import annotations

import random
from typing import Any, Collection, Mapping, Sequence

from mechanics.combat.status_effects import apply_status_effect
from mechanics.items.mods import resolve_item_mod_bonuses

BUILDCRAFT_CAPS: dict[str, float | int] = {
    "crit_damage": 0.60,
    "execute_bonus": 0.45,
    "counter_thorns": 0.30,
    "riposte_chance": 0.35,
    "hp_on_kill": 30,
    "mp_on_kill": 20,
    "mp_on_hit": 8,
    "bleed_chance": 0.45,
    "guard_bonus": 12,
    "status_duration": 2,
    "first_strike_crit": 35,
}

_RATIO_HOOK_KEYS: tuple[str, ...] = (
    "crit_damage",
    "execute_bonus",
    "counter_thorns",
    "riposte_chance",
    "bleed_chance",
)
_INT_HOOK_KEYS: tuple[str, ...] = (
    "hp_on_kill",
    "mp_on_kill",
    "mp_on_hit",
    "guard_bonus",
    "status_duration",
    "first_strike_crit",
)
_DEFENSIVE_WEAPON_HOOK_KEYS: frozenset[str] = frozenset({
    "riposte_chance",
    "counter_thorns",
    "guard_bonus",
})
_LOW_LIGHT_TAG = "low_light_mitigation"


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _as_ratio(val: Any) -> float:
    """Coerce a decimal ratio (0.15) or integer percentage (15) into a ratio float."""
    try:
        f = float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return (f / 100.0) if abs(f) > 1.0 else f


def _resolve_signature_payload(
    sig: Mapping[str, Any],
    *,
    slot_name: str,
    item_type: str,
) -> dict[str, Any]:
    """Flatten a flat or nested E3 `signature_passive` dict for the item's slot role."""
    if any(isinstance(sig.get(k), Mapping) for k in ("weapon", "wearable", "warding")):
        slot_low = slot_name.strip().lower()
        type_low = item_type.strip().lower()
        if type_low == "weapon" or "weapon" in slot_low:
            sub_key = "weapon"
        elif slot_low in ("inner top", "outer top", "bottom", "top") or type_low == "clothing":
            sub_key = "warding"
        else:
            sub_key = "wearable"
        sub_payload = sig.get(sub_key)
        if not isinstance(sub_payload, Mapping):
            sub_payload = sig.get("wearable") or sig.get("warding") or sig.get("weapon") or {}
        merged: dict[str, Any] = {
            k: v for k, v in sig.items() if k not in ("weapon", "wearable", "warding")
        }
        merged.update(dict(sub_payload))
        return merged
    return dict(sig)


def _has_low_light_trait(source: Mapping[str, Any]) -> bool:
    if bool(source.get(_LOW_LIGHT_TAG)):
        return True
    for key in ("functional_traits", "special_traits"):
        raw = source.get(key)
        if isinstance(raw, (list, tuple, set)):
            if any(str(t or "").strip().lower() == _LOW_LIGHT_TAG for t in raw):
                return True
    tags = source.get("tags")
    if isinstance(tags, Mapping):
        for val in tags.values():
            if isinstance(val, (list, tuple, set)):
                if any(str(t or "").strip().lower() == _LOW_LIGHT_TAG for t in val):
                    return True
            elif isinstance(val, str) and val.strip().lower() == _LOW_LIGHT_TAG:
                return True
    elif isinstance(tags, (list, tuple, set)):
        if any(str(t or "").strip().lower() == _LOW_LIGHT_TAG for t in tags):
            return True
    return False


def _accumulate_hook_mapping(
    totals: dict[str, float | int],
    src: Mapping[str, Any],
    *,
    include_offensive: bool,
    include_defensive: bool,
    low_light_found: list[bool],
) -> None:
    for r_key in _RATIO_HOOK_KEYS:
        is_def = r_key in _DEFENSIVE_WEAPON_HOOK_KEYS
        if (is_def and not include_defensive) or (not is_def and not include_offensive):
            continue
        raw_v = src.get(r_key)
        if raw_v is not None:
            val = max(0.0, _as_ratio(raw_v))
            totals[r_key] = float(totals[r_key]) + val

    for i_key in _INT_HOOK_KEYS:
        is_def = i_key in _DEFENSIVE_WEAPON_HOOK_KEYS
        if (is_def and not include_defensive) or (not is_def and not include_offensive):
            continue
        raw_v = src.get(i_key)
        if raw_v is not None:
            val = max(0, _safe_int(raw_v))
            totals[i_key] = int(totals[i_key]) + val

    if include_offensive and not low_light_found[0] and _has_low_light_trait(src):
        low_light_found[0] = True


def _empty_buildcraft_stats() -> dict[str, Any]:
    return {
        "crit_damage": 0.0,
        "execute_bonus": 0.0,
        "counter_thorns": 0.0,
        "riposte_chance": 0.0,
        "hp_on_kill": 0,
        "mp_on_kill": 0,
        "mp_on_hit": 0,
        "bleed_chance": 0.0,
        "guard_bonus": 0,
        "status_duration": 0,
        "first_strike_crit": 0,
        "low_light_mitigation": False,
    }


def _classify_hand_slot(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    assigned_hands: set[str],
    normalize_slot_alias: Any,
) -> str | None:
    slot_check = str(item.get("slot") or meta.get("slot") or "").strip()
    type_check = str(item.get("item_type") or meta.get("item_type") or "").strip().lower()
    if slot_check == "Shield" and (
        type_check == "weapon"
        or "multiplier" in meta
        or meta.get("slot") in ("Weapon", "Main Weapon", "Off-Hand Weapon")
    ):
        target = "Off-Hand Weapon"
    elif slot_check == "Shield" or type_check == "shield":
        return None
    elif slot_check in ("Main Weapon", "Weapon"):
        target = "Main Weapon"
        if target in assigned_hands and "Off-Hand Weapon" not in assigned_hands and type_check == "weapon":
            target = "Off-Hand Weapon"
    elif slot_check == "Off-Hand Weapon":
        target = "Off-Hand Weapon"
    else:
        resolved = normalize_slot_alias(slot_check, item=dict(item))
        if resolved not in ("Main Weapon", "Off-Hand Weapon"):
            return None
        target = resolved
        if target == "Main Weapon" and target in assigned_hands and "Off-Hand Weapon" not in assigned_hands and type_check == "weapon":
            target = "Off-Hand Weapon"
    assigned_hands.add(target)
    return target


def aggregate_buildcraft_stats(
    equipped_items: Sequence[Mapping[str, Any]],
    sig_passives: Mapping[str, Any] | None = None,
    *,
    stance: str = "standard",
    clothing_suppressed_ids: Collection[int] = (),
) -> dict[str, Any]:
    """Aggregate and clamp all 12 buildcraft hooks across equipped gear, mods, and E3 passives.

    Offensive weapon hooks (`crit_damage`, `execute_bonus`, `bleed_chance`, `mp_on_hit`,
    `first_strike_crit`, `status_duration`, weapon `hp_on_kill`/`mp_on_kill`, and weapon
    `low_light_mitigation`) scope strictly to active attacking hand(s) for ``stance``.
    Defensive/reactive weapon hooks (`riposte_chance`, `counter_thorns`, `guard_bonus`)
    aggregate from all equipped weapons plus non-weapon wearables.
    """
    from mechanics.items.envelope import extract_item_envelope
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items.equipment.metadata import canonicalize_enchantment_tier
    from mechanics.items.equipment.slots import normalize_slot_alias

    stance_low = str(stance or "standard").strip().lower()
    if stance_low == "offhand_only":
        active_hands = {"Off-Hand Weapon"}
    elif stance_low == "dual_wield":
        active_hands = {"Main Weapon", "Off-Hand Weapon"}
    else:
        active_hands = {"Main Weapon"}

    suppressed_set = {int(x) for x in clothing_suppressed_ids if x is not None}
    totals: dict[str, float | int] = {
        **{k: 0.0 for k in _RATIO_HOOK_KEYS},
        **{k: 0 for k in _INT_HOOK_KEYS},
    }
    low_light_found = [False]
    assigned_hands: set[str] = set()

    for item in (equipped_items or ()):
        if not isinstance(item, Mapping):
            continue
        item_dict = dict(item)
        meta = parse_equipment_metadata(item_dict)
        hand_slot = _classify_hand_slot(item_dict, meta, assigned_hands, normalize_slot_alias)
        is_weapon = hand_slot is not None
        include_offensive = (not is_weapon) or (hand_slot in active_hands)
        include_defensive = True

        item_db_id = item_dict.get("id")
        is_suppressed = (id(item) in suppressed_set) or (
            item_db_id is not None and isinstance(item_db_id, int) and item_db_id in suppressed_set
        )

        if not is_suppressed:
            stat_mods = meta.get("stat_modifiers")
            if isinstance(stat_mods, Mapping):
                _accumulate_hook_mapping(
                    totals,
                    stat_mods,
                    include_offensive=include_offensive,
                    include_defensive=include_defensive,
                    low_light_found=low_light_found,
                )
            if include_offensive and not low_light_found[0] and _has_low_light_trait(meta):
                low_light_found[0] = True

            mod_b = resolve_item_mod_bonuses(meta)
            mod_sd = mod_b.get("stat_deltas")
            if isinstance(mod_sd, Mapping):
                _accumulate_hook_mapping(
                    totals,
                    mod_sd,
                    include_offensive=include_offensive,
                    include_defensive=include_defensive,
                    low_light_found=low_light_found,
                )
            if include_offensive and not low_light_found[0]:
                if any(str(t or "").strip().lower() == _LOW_LIGHT_TAG for t in (mod_b.get("functional_traits") or ())):
                    low_light_found[0] = True

        # Only read item-level signature_passive when caller did not pass pre-aggregated sig_passives
        if sig_passives is None and not is_suppressed:
            raw_env = extract_item_envelope(
                item_dict,
                prefixes=("[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]"),
                normalize=False,
            )
            raw_e = raw_env.get("enchantment_tier") if raw_env else item_dict.get("enchantment_tier")
            if raw_e is not None and canonicalize_enchantment_tier(raw_e) != "mythic":
                continue
            slot_name = str(meta.get("slot") or item_dict.get("slot") or "").strip()
            item_type = str(meta.get("item_type") or item_dict.get("item_type") or "").strip()
            if slot_name.lower() in ("bra", "underwear", "lingerie") or item_type.lower() in ("bra", "underwear", "lingerie"):
                continue
            raw_sig = meta.get("signature_passive")
            if isinstance(raw_sig, Mapping) and raw_sig:
                payload = _resolve_signature_payload(raw_sig, slot_name=slot_name, item_type=item_type)
                _accumulate_hook_mapping(
                    totals,
                    payload,
                    include_offensive=include_offensive,
                    include_defensive=include_defensive,
                    low_light_found=low_light_found,
                )

    if isinstance(sig_passives, Mapping):
        has_top_level_hooks = any(k in sig_passives for k in BUILDCRAFT_CAPS) or (_LOW_LIGHT_TAG in sig_passives)
        if has_top_level_hooks:
            _accumulate_hook_mapping(
                totals,
                sig_passives,
                include_offensive=True,
                include_defensive=True,
                low_light_found=low_light_found,
            )
        elif isinstance(sig_passives.get("passives"), Sequence) and not isinstance(sig_passives.get("passives"), (str, bytes)):
            for payload in sig_passives["passives"]:
                if isinstance(payload, Mapping):
                    _accumulate_hook_mapping(
                        totals,
                        payload,
                        include_offensive=True,
                        include_defensive=True,
                        low_light_found=low_light_found,
                    )

    result = _empty_buildcraft_stats()
    for r_key in _RATIO_HOOK_KEYS:
        cap = float(BUILDCRAFT_CAPS[r_key])
        result[r_key] = round(max(0.0, min(cap, float(totals[r_key]))), 4)
    for i_key in _INT_HOOK_KEYS:
        cap = int(BUILDCRAFT_CAPS[i_key])
        result[i_key] = max(0, min(cap, int(totals[i_key])))
    result[_LOW_LIGHT_TAG] = bool(low_light_found[0])
    return result


def compute_crit_damage_mult(
    base_mult: float,
    attacker_attrs: Mapping[str, Any] | None,
) -> float:
    """Add capped `crit_damage` ratio bonus onto ``base_mult``."""
    bonus = 0.0
    if isinstance(attacker_attrs, Mapping):
        bonus = max(0.0, min(float(BUILDCRAFT_CAPS["crit_damage"]), _as_ratio(attacker_attrs.get("crit_damage", 0.0))))
    return round(max(1.0, float(base_mult) + bonus), 4)


def compute_execute_mult(
    target_hp: int,
    target_max_hp: int,
    attacker_attrs: Mapping[str, Any] | None,
    *,
    threshold: float = 0.35,
) -> float:
    """Return `(1.0 + execute_bonus)` when target HP ratio is at or below ``threshold``."""
    if not isinstance(attacker_attrs, Mapping):
        return 1.0
    max_hp = int(target_max_hp or 0)
    if max_hp <= 0:
        return 1.0
    bonus = max(0.0, min(float(BUILDCRAFT_CAPS["execute_bonus"]), _as_ratio(attacker_attrs.get("execute_bonus", 0.0))))
    if bonus <= 0.0:
        return 1.0
    if (float(target_hp) / float(max(1, max_hp))) <= threshold:
        return round(1.0 + bonus, 4)
    return 1.0


def resolve_on_hit_buildcraft_procs(
    attacker_attrs: Mapping[str, Any] | None,
    target: dict[str, Any],
    *,
    actual_dmg: int,
    target_attrs: Mapping[str, Any] | None = None,
    attacker_data: dict[str, Any] | None = None,
    eff_max_mp: int | None = None,
    allow_mp_on_hit: bool = True,
    source: str = "buildcraft_bleed",
    combat_log: list[str] | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve `mp_on_hit` (once per weapon step) and independent `bleed_chance` proc on a landing hit."""
    if actual_dmg <= 0 or not isinstance(attacker_attrs, Mapping):
        return {"mp_restored": 0, "bleed_applied": False}

    mp_restored = 0
    if allow_mp_on_hit:
        mp_gain = max(0, min(int(BUILDCRAFT_CAPS["mp_on_hit"]), _safe_int(attacker_attrs.get("mp_on_hit", 0))))
        if mp_gain > 0:
            if attacker_data is not None:
                cur_mp = _safe_int(attacker_data.get("mp", 0))
                max_mp = int(eff_max_mp) if eff_max_mp is not None else _safe_int(attacker_data.get("max_mp", cur_mp + mp_gain))
                mp_restored = max(0, min(mp_gain, max(0, max_mp - cur_mp)))
                attacker_data["mp"] = cur_mp + mp_restored
            else:
                mp_restored = mp_gain

    bleed_applied = False
    bleed_chance = max(0.0, min(float(BUILDCRAFT_CAPS["bleed_chance"]), _as_ratio(attacker_attrs.get("bleed_chance", 0.0))))
    if bleed_chance > 0.0:
        _rng = rng if rng is not None else random
        if _rng.random() < bleed_chance:
            bleed_applied = apply_status_effect(
                target,
                "Bleeding [2 turns]",
                source=source,
                target_attrs=dict(target_attrs) if isinstance(target_attrs, Mapping) else None,
                combat_log=combat_log,
                rng=_rng,
                source_attrs=attacker_attrs,
            )

    return {"mp_restored": mp_restored, "bleed_applied": bleed_applied}


def resolve_on_kill_buildcraft_rewards(
    actor_data: dict[str, Any],
    actor_attrs: Mapping[str, Any],
    *,
    eff_max_hp: int,
    eff_max_mp: int,
) -> dict[str, int]:
    """Restore capped `hp_on_kill` and `mp_on_kill` on ``actor_data``, clamped to effective max vitals."""
    hp_gain = max(0, min(int(BUILDCRAFT_CAPS["hp_on_kill"]), _safe_int(actor_attrs.get("hp_on_kill", 0))))
    mp_gain = max(0, min(int(BUILDCRAFT_CAPS["mp_on_kill"]), _safe_int(actor_attrs.get("mp_on_kill", 0))))

    hp_restored = 0
    if hp_gain > 0:
        cur_hp = _safe_int(actor_data.get("hp", 0))
        hp_cap = max(0, int(eff_max_hp))
        hp_restored = max(0, min(hp_gain, max(0, hp_cap - cur_hp)))
        actor_data["hp"] = cur_hp + hp_restored

    mp_restored = 0
    if mp_gain > 0:
        cur_mp = _safe_int(actor_data.get("mp", 0))
        mp_cap = max(0, int(eff_max_mp))
        mp_restored = max(0, min(mp_gain, max(0, mp_cap - cur_mp)))
        actor_data["mp"] = cur_mp + mp_restored

    return {"hp_restored": hp_restored, "mp_restored": mp_restored}


def _apply_pure_counter_damage(
    attacker: dict[str, Any],
    raw_damage: int,
    *,
    non_lethal: bool,
) -> tuple[int, bool]:
    cur_hp = _safe_int(attacker.get("hp", 0))
    raw_max_hp = attacker.get("max_hp")
    max_hp = max(1, _safe_int(raw_max_hp, max(1, cur_hp)))
    dmg_cap = max(1, int(round(max_hp * 0.25)))
    dmg = max(1, min(int(raw_damage), dmg_cap))

    temp_hp = max(0, _safe_int(attacker.get("temp_hp", 0)))
    hp_dmg = dmg
    if temp_hp > 0:
        if temp_hp >= dmg:
            attacker["temp_hp"] = temp_hp - dmg
            hp_dmg = 0
        else:
            hp_dmg = dmg - temp_hp
            attacker["temp_hp"] = 0

    requires_mercy = bool(
        non_lethal
        or attacker.get("sparring")
        or attacker.get("is_subdued_ready")
        or attacker.get("is_subdued")
        or attacker.get("requires_non_lethal_subdue")
    )
    if requires_mercy and cur_hp > 0:
        new_hp = max(1, cur_hp - hp_dmg)
        attacker["hp"] = new_hp
        if new_hp == 1 and (cur_hp - hp_dmg) < 1:
            attacker["is_subdued_ready"] = True
        return dmg, False

    new_hp = max(0, cur_hp - hp_dmg)
    attacker["hp"] = new_hp
    lethal = cur_hp > 0 and new_hp <= 0
    return dmg, lethal


def resolve_reactive_counter_and_riposte(
    attacker: dict[str, Any],
    defender_attrs: Mapping[str, Any] | None,
    *,
    actual_dmg: int,
    blocked: bool = False,
    evaded: bool = False,
    defender_alive: bool = True,
    is_melee_or_reach: bool = True,
    non_lethal: bool = False,
    is_non_corporeal: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve at most one pure reactive counter proc per incoming melee/reach hit.

    On blocked hits, `riposte_chance` rolls first and suppresses `counter_thorns` on proc.
    On evaded hits, only `riposte_chance` can trigger.
    Pure damage only: capped at 25% of attacker max HP, non-lethal leaves attacker >= 1 HP,
    and non-corporeal attackers take zero counter damage.
    """
    cur_hp = _safe_int(attacker.get("hp", 0)) if isinstance(attacker, dict) else 0
    no_proc = {"proc_type": None, "damage": 0, "attacker_hp_after": cur_hp, "lethal": False}

    if (
        not isinstance(attacker, dict)
        or not isinstance(defender_attrs, Mapping)
        or not defender_alive
        or not is_melee_or_reach
        or is_non_corporeal
        or bool(attacker.get("is_non_corporeal"))
    ):
        return no_proc

    tags_raw = attacker.get("tags") or ()
    if isinstance(tags_raw, (list, tuple, set)):
        tag_lows = {str(t or "").strip().lower() for t in tags_raw}
        if "incorporeal" in tag_lows or "non_corporeal" in tag_lows:
            return no_proc

    _rng = rng if rng is not None else random
    if blocked or evaded:
        rip_chance = max(0.0, min(float(BUILDCRAFT_CAPS["riposte_chance"]), _as_ratio(defender_attrs.get("riposte_chance", 0.0))))
        if rip_chance > 0.0 and _rng.random() < rip_chance:
            def_atk = max(0, _safe_int(defender_attrs.get("atk", 20), 20))
            raw_rip_dmg = max(1, int(round(def_atk * 0.50)))
            dealt, lethal = _apply_pure_counter_damage(attacker, raw_rip_dmg, non_lethal=non_lethal)
            return {
                "proc_type": "riposte",
                "damage": dealt,
                "attacker_hp_after": _safe_int(attacker.get("hp", 0)),
                "lethal": lethal,
            }

    if not evaded and actual_dmg > 0:
        thorns = max(0.0, min(float(BUILDCRAFT_CAPS["counter_thorns"]), _as_ratio(defender_attrs.get("counter_thorns", 0.0))))
        if thorns > 0.0:
            raw_thorns_dmg = max(1, int(round(actual_dmg * thorns)))
            dealt, lethal = _apply_pure_counter_damage(attacker, raw_thorns_dmg, non_lethal=non_lethal)
            return {
                "proc_type": "thorns",
                "damage": dealt,
                "attacker_hp_after": _safe_int(attacker.get("hp", 0)),
                "lethal": lethal,
            }

    return no_proc


__all__ = [
    "BUILDCRAFT_CAPS",
    "aggregate_buildcraft_stats",
    "compute_crit_damage_mult",
    "compute_execute_mult",
    "resolve_on_hit_buildcraft_procs",
    "resolve_on_kill_buildcraft_rewards",
    "resolve_reactive_counter_and_riposte",
]
