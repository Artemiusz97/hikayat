"""Deterministic enemy tactical AI, capped consumables, morale routing, and leader-death cascades.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import random
from typing import Any, Mapping, Sequence

from mechanics.combat.status_effects import apply_status_effect, normalize_status_effect
from mechanics.system.elements import resolve_canonical_element, resolve_elemental_status_reaction

_NO_ROUT_BANDS: frozenset[str] = frozenset({"mindless", "fanatical"})
_CAUTIOUS_BANDS: frozenset[str] = frozenset({"cautious", "opportunistic"})
_LOYAL_BANDS: frozenset[str] = frozenset({"disciplined", "pack_loyal"})
_MAX_HEAL_CONSUMABLES_PER_FIGHT: int = 1
_HEAL_TRIGGER_RATIO: float = 0.40
_HEAL_MAX_HP_CAP_PCT: float = 0.30


def _extract_morale_profile(enemy: Mapping[str, Any]) -> tuple[str, bool]:
    """Extract `(band, can_surrender)` accepting both dict and bare string forms (Ruling 7)."""
    nature = enemy.get("nature") if isinstance(enemy.get("nature"), Mapping) else {}
    cognition = enemy.get("cognition") if isinstance(enemy.get("cognition"), Mapping) else {}
    raw = enemy.get("morale_profile")
    if raw is None:
        raw = nature.get("morale_profile")

    sapience = str(cognition.get("sapience") or "").strip().lower()
    if isinstance(raw, Mapping):
        band = str(raw.get("band") or "").strip().lower() or (
            "mindless" if sapience == "mindless" else "cautious"
        )
        can_surrender = bool(raw["can_surrender"]) if "can_surrender" in raw else (band not in _NO_ROUT_BANDS)
        return band, can_surrender
    if isinstance(raw, str) and raw.strip():
        band = raw.strip().lower()
        return band, band not in _NO_ROUT_BANDS
    default_band = "mindless" if sapience == "mindless" else "cautious"
    return default_band, default_band not in _NO_ROUT_BANDS


def _has_status(actor: Mapping[str, Any], keyword: str) -> bool:
    kw = keyword.strip().lower()
    for eff in actor.get("status_effects") or ():
        if eff and kw in normalize_status_effect(eff)["name"].strip().lower():
            return True
    return False


def _is_immune_to_status(actor: Mapping[str, Any], status_name: str) -> bool:
    needle = status_name.strip().lower()
    cognition = actor.get("cognition") if isinstance(actor.get("cognition"), Mapping) else {}
    if needle in ("demoralized", "confused") and str(cognition.get("sapience") or "").strip().lower() == "mindless":
        return True
    for raw in actor.get("status_immunities") or ():
        if str(raw or "").strip().lower() == needle:
            return True
    return False


def _classify_consumable(item: Mapping[str, Any]) -> str:
    cat = str(item.get("category") or "").strip().lower()
    role = str(item.get("consumable_role") or "").strip().lower()
    sub = str(item.get("sub_role") or "").strip().lower()
    if cat == "healing" or role in ("potion", "remedy") or "heal" in sub or "recovery" in sub or item.get("heal_pct") or item.get("heal_amount"):
        return "healing"
    if cat == "throwable" or role == "throwable":
        return "throwable"
    if cat == "buff" or role in ("elixir", "food", "drink"):
        return "buff"
    return ""


def _find_consumable_index(enemy: Mapping[str, Any], wanted_kind: str) -> int | None:
    items = enemy.get("carried_consumables")
    if not isinstance(items, list):
        return None
    for idx, item in enumerate(items):
        if not isinstance(item, Mapping) or item.get("_consumed"):
            continue
        if _classify_consumable(item) == wanted_kind:
            return idx
    return None


def _compute_capped_heal(enemy: Mapping[str, Any], item: Mapping[str, Any]) -> int:
    max_hp = max(1, int(enemy.get("max_hp", 100) or 100))
    cap = int(max_hp * _HEAL_MAX_HP_CAP_PCT)
    if item.get("heal_pct") is not None:
        raw_heal = int(max_hp * float(item["heal_pct"] or 0.0))
    elif item.get("heal_amount") is not None:
        raw_heal = int(item["heal_amount"] or 0)
    else:
        raw_heal = int(max_hp * 0.25)
    return min(cap, max(0, raw_heal))


def _living_list(actors: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for actor in actors or ():
        if not isinstance(actor, Mapping):
            continue
        if int(actor.get("hp", 1) or 0) > 0:
            out.append(actor)  # type: ignore[arg-type]
    return out


def _get_intellect(enemy: Mapping[str, Any]) -> str:
    cognition = enemy.get("cognition") if isinstance(enemy.get("cognition"), Mapping) else {}
    val = str(cognition.get("tactical_intellect") or enemy.get("tactical_intellect") or "cunning").strip().lower()
    return val if val in ("feral", "cunning", "disciplined", "mastermind") else "cunning"


def _ready_moves(enemy: Mapping[str, Any]) -> list[dict[str, Any]]:
    cooldowns = enemy.get("skill_cooldowns") if isinstance(enemy.get("skill_cooldowns"), Mapping) else {}
    cur_mp = int(enemy.get("mp", 0) or 0)
    ready: list[dict[str, Any]] = []
    for mv in enemy.get("combat_loadout") or ():
        if not isinstance(mv, Mapping):
            continue
        mid = str(mv.get("id") or "")
        if int(cooldowns.get(mid, 0) or 0) > 0:
            continue
        if int(mv.get("mana_cost", 0) or 0) > cur_mp:
            continue
        ready.append(dict(mv))
    return ready


def _pick_target(
    intellect: str,
    role_id: str,
    targets: list[dict[str, Any]],
    picker: random.Random,
) -> dict[str, Any]:
    if len(targets) == 1:
        return targets[0]
    if intellect == "feral":
        return targets[0]
    if intellect == "cunning" or role_id == "stalker":
        return min(targets, key=lambda t: int(t.get("hp", 1)) / max(1, int(t.get("max_hp", 1))))
    if intellect == "disciplined":
        healers = [
            t for t in targets
            if str(t.get("role_id") or t.get("archetype") or "").strip().lower()
            in ("support", "healer", "caster", "medic", "cleric")
        ]
        if healers:
            return healers[0]
        return min(targets, key=lambda t: int(t.get("hp", 1)) / max(1, int(t.get("max_hp", 1))))
    return picker.choice(targets)


def _score_offensive_move(
    mv: Mapping[str, Any],
    target: Mapping[str, Any],
    *,
    intellect: str,
    last_move_id: str,
    picker: random.Random,
) -> float:
    score = float(mv.get("damage_mult", 1.0) or 0.0) * 10.0
    elem = resolve_canonical_element(str(mv.get("damage_type") or "physical"))
    weak_set = {resolve_canonical_element(str(x)) for x in (target.get("weaknesses") or ())}
    res_set = {resolve_canonical_element(str(x)) for x in (target.get("resistances") or ())}
    imm_set = {resolve_canonical_element(str(x)) for x in (target.get("immunities") or ())}

    if elem in imm_set:
        score -= 25.0
    elif elem in weak_set:
        score += 9.0 if intellect in ("disciplined", "mastermind") else 4.0
    elif elem in res_set:
        score -= 5.0

    # Elemental reaction awareness scales sharply with tactical_intellect.
    target_statuses = list(target.get("status_effects") or ())
    if target_statuses:
        reaction = resolve_elemental_status_reaction(
            target_statuses,
            elem,
            20,
            attack_subtype=str(mv.get("attack_subtype") or "") or None,
        )
        if reaction:
            mult_bonus = {"mastermind": 18.0, "disciplined": 10.0, "cunning": 5.0, "feral": 0.0}
            score += mult_bonus.get(intellect, 5.0)
        elif intellect == "mastermind" and elem == "electric" and any("soaked" in str(s).lower() or "wet" in str(s).lower() for s in target_statuses):
            score += 18.0

    ailment = str(mv.get("status_ailment") or "").strip()
    if ailment:
        ail_name = ailment.split("[", 1)[0].strip()
        if ail_name and _has_status(target, ail_name):
            score -= 4.0
        elif ail_name:
            score += 3.5

    if str(mv.get("id") or "") == last_move_id and last_move_id:
        score -= 3.0
    score += picker.uniform(0.0, 2.5 if intellect == "feral" else 1.5)
    return score


def select_enemy_action(
    enemy: dict[str, Any],
    living_allies: Sequence[Mapping[str, Any]],
    living_enemies: Sequence[Mapping[str, Any]],
    *,
    turn_count: int = 1,
    is_hard_cc: bool = False,
    is_staggered: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Select an enemy's tactical action (`living_allies` = player side, `living_enemies` = foe pack)."""
    picker = rng if rng is not None else random.Random()
    if is_hard_cc or is_staggered:
        return {
            "action_kind": "skip",
            "reason": "hard_cc" if is_hard_cc else "staggered",
            "move": None,
            "target": None,
            "target_name": "",
            "intent_code": "skip",
            "damage_type": "physical",
            "mana_cost": 0,
            "cooldown": 0,
            "heal_amount": 0,
            "consumable": None,
            "spends_turn": True,
        }

    targets = _living_list(living_allies)
    packmates = _living_list(living_enemies)
    hp = int(enemy.get("hp", 0) or 0)
    max_hp = max(1, int(enemy.get("max_hp", 100) or 100))
    hp_ratio = hp / float(max_hp)
    role_id = str(enemy.get("role_id") or "").strip().lower()
    affixes = {str(a) for a in (enemy.get("affixes") or ())}
    intellect = _get_intellect(enemy)

    # 1. Armed Boss Telegraph executes immediately.
    armed = enemy.get("telegraphed_skill")
    if isinstance(armed, Mapping):
        chosen_target = _pick_target(intellect, role_id, targets, picker) if targets else None
        move_dict = dict(armed)
        return {
            "action_kind": "telegraph",
            "reason": "armed_telegraph",
            "move": move_dict,
            "target": chosen_target,
            "target_name": str((chosen_target or {}).get("name") or ""),
            "intent_code": str(move_dict.get("intent_code") or "heavy"),
            "damage_type": resolve_canonical_element(str(move_dict.get("damage_type") or "physical")),
            "mana_cost": 0,
            "cooldown": 0,
            "heal_amount": 0,
            "consumable": None,
            "spends_turn": True,
        }

    # 2. Capped Emergency Self-Recovery (<=40% HP, max 1 heal consumable per fight, <=30% max_hp heal).
    if hp_ratio <= _HEAL_TRIGGER_RATIO:
        used_heals = int(enemy.get("_heal_consumables_used", 0) or 0)
        if used_heals < _MAX_HEAL_CONSUMABLES_PER_FIGHT:
            heal_idx = _find_consumable_index(enemy, "healing")
            if heal_idx is not None:
                used_item = enemy["carried_consumables"].pop(heal_idx)
                heal_amount = _compute_capped_heal(enemy, used_item)
                enemy["_heal_consumables_used"] = used_heals + 1
                return {
                    "action_kind": "consumable_heal",
                    "reason": "emergency_heal_consumable",
                    "move": None,
                    "target": enemy,
                    "target_name": str(enemy.get("name") or ""),
                    "intent_code": "defensive",
                    "damage_type": "physical",
                    "mana_cost": 0,
                    "cooldown": 0,
                    "heal_amount": heal_amount,
                    "consumable": used_item,
                    "spends_turn": True,
                }

    ready = _ready_moves(enemy)
    heal_moves = [m for m in ready if m.get("category") == "heal" or int(m.get("heal_amount", 0) or 0) > 0]
    buff_moves = [m for m in ready if m.get("category") in ("buff", "support", "defend")]
    offensive_moves = [m for m in ready if m.get("category") in ("attack", "spell", "debuff")]

    if hp_ratio <= _HEAL_TRIGGER_RATIO and heal_moves:
        hm = heal_moves[0]
        raw_amt = int(hm.get("heal_amount") or int(max_hp * float(hm.get("heal_pct", 0.25) or 0.25)))
        capped = min(int(max_hp * _HEAL_MAX_HP_CAP_PCT), max(0, raw_amt))
        enemy["_last_move_id"] = str(hm.get("id") or "")
        return {
            "action_kind": "move",
            "reason": "emergency_heal_skill",
            "move": hm,
            "target": enemy,
            "target_name": str(enemy.get("name") or ""),
            "intent_code": "defensive",
            "damage_type": resolve_canonical_element(str(hm.get("damage_type") or "holy")),
            "mana_cost": int(hm.get("mana_cost", 0) or 0),
            "cooldown": int(hm.get("cooldown", 3) or 0),
            "heal_amount": capped,
            "consumable": None,
            "spends_turn": True,
        }

    # 3. Pack Support triage & opening buffs.
    if role_id == "support" or "Tactician" in affixes:
        wounded_mates = [
            m for m in packmates
            if (int(m.get("hp", 0) or 0) / max(1, int(m.get("max_hp", 1) or 1))) < 0.50
        ]
        if wounded_mates and heal_moves:
            ally_target = min(wounded_mates, key=lambda m: int(m.get("hp", 1)) / max(1, int(m.get("max_hp", 1))))
            hm = heal_moves[0]
            ally_max = max(1, int(ally_target.get("max_hp", 100) or 100))
            heal_amt = min(int(ally_max * _HEAL_MAX_HP_CAP_PCT), max(1, int(hm.get("heal_amount") or int(ally_max * 0.25))))
            enemy["_last_move_id"] = str(hm.get("id") or "")
            return {
                "action_kind": "move",
                "reason": "pack_triage_heal",
                "move": hm,
                "target": ally_target,
                "target_name": str(ally_target.get("name") or ""),
                "intent_code": "defensive",
                "damage_type": resolve_canonical_element(str(hm.get("damage_type") or "holy")),
                "mana_cost": int(hm.get("mana_cost", 0) or 0),
                "cooldown": int(hm.get("cooldown", 3) or 0),
                "heal_amount": heal_amt,
                "consumable": None,
                "spends_turn": True,
            }
        if turn_count <= 2:
            buff_idx = _find_consumable_index(enemy, "buff")
            if buff_idx is not None:
                used_buff = enemy["carried_consumables"].pop(buff_idx)
                return {
                    "action_kind": "consumable_buff",
                    "reason": "opening_buff_consumable",
                    "move": None,
                    "target": enemy,
                    "target_name": str(enemy.get("name") or ""),
                    "intent_code": "defensive",
                    "damage_type": "physical",
                    "mana_cost": 0,
                    "cooldown": 0,
                    "heal_amount": 0,
                    "consumable": used_buff,
                    "spends_turn": True,
                }
            if buff_moves:
                bm = buff_moves[0]
                enemy["_last_move_id"] = str(bm.get("id") or "")
                return {
                    "action_kind": "move",
                    "reason": "opening_support_buff",
                    "move": bm,
                    "target": enemy,
                    "target_name": str(enemy.get("name") or ""),
                    "intent_code": "defensive",
                    "damage_type": resolve_canonical_element(str(bm.get("damage_type") or "physical")),
                    "mana_cost": int(bm.get("mana_cost", 0) or 0),
                    "cooldown": int(bm.get("cooldown", 2) or 0),
                    "heal_amount": 0,
                    "consumable": None,
                    "spends_turn": True,
                }

    if not targets:
        return {
            "action_kind": "skip",
            "reason": "no_living_targets",
            "move": None,
            "target": None,
            "target_name": "",
            "intent_code": "basic",
            "damage_type": "physical",
            "mana_cost": 0,
            "cooldown": 0,
            "heal_amount": 0,
            "consumable": None,
            "spends_turn": False,
        }

    # 4. Offensive / Tactical Scoring (moves + optional throwable consumable for non-feral foes).
    best_target = _pick_target(intellect, role_id, targets, picker)
    last_move_id = str(enemy.get("_last_move_id") or "")

    scored_candidates: list[tuple[float, str, dict[str, Any], dict[str, Any] | None, int | None]] = []
    for mv in offensive_moves:
        cand_target = best_target
        if intellect == "mastermind" and len(targets) > 1:
            cand_target = max(
                targets,
                key=lambda t: _score_offensive_move(mv, t, intellect=intellect, last_move_id=last_move_id, picker=picker),
            )
        sc = _score_offensive_move(mv, cand_target, intellect=intellect, last_move_id=last_move_id, picker=picker)
        scored_candidates.append((sc, "move", mv, cand_target, None))

    if intellect != "feral":
        throw_idx = _find_consumable_index(enemy, "throwable")
        if throw_idx is not None:
            throw_item = enemy["carried_consumables"][throw_idx]
            throw_proxy = {
                "id": f"throw_{throw_idx}",
                "damage_mult": 1.25,
                "damage_type": str(throw_item.get("damage_type") or "explosive"),
                "status_ailment": throw_item.get("status_ailment"),
            }
            sc_throw = _score_offensive_move(throw_proxy, best_target, intellect=intellect, last_move_id=last_move_id, picker=picker)
            scored_candidates.append((sc_throw, "consumable_throwable", throw_proxy, best_target, throw_idx))

    if scored_candidates:
        scored_candidates.sort(key=lambda item: item[0], reverse=True)
        _sc, kind, chosen_mv, chosen_target, throw_idx = scored_candidates[0]
        if kind == "consumable_throwable" and throw_idx is not None:
            used_throw = enemy["carried_consumables"].pop(throw_idx)
            return {
                "action_kind": "consumable_throwable",
                "reason": "tactical_throwable",
                "move": None,
                "target": chosen_target,
                "target_name": str((chosen_target or {}).get("name") or ""),
                "intent_code": "heavy",
                "damage_type": resolve_canonical_element(str(used_throw.get("damage_type") or "explosive")),
                "mana_cost": 0,
                "cooldown": 0,
                "heal_amount": 0,
                "consumable": used_throw,
                "spends_turn": True,
            }
        enemy["_last_move_id"] = str(chosen_mv.get("id") or "")
        return {
            "action_kind": "move",
            "reason": "scored_tactical_move",
            "move": chosen_mv,
            "target": chosen_target,
            "target_name": str((chosen_target or {}).get("name") or ""),
            "intent_code": str(chosen_mv.get("intent_code") or "basic"),
            "damage_type": resolve_canonical_element(str(chosen_mv.get("damage_type") or "physical")),
            "mana_cost": int(chosen_mv.get("mana_cost", 0) or 0),
            "cooldown": int(chosen_mv.get("cooldown", 0) or 0),
            "heal_amount": 0,
            "consumable": None,
            "spends_turn": True,
        }

    # 5. OOM / All-on-cooldown fallback: 0-MP basic strike or cantrip.
    loadout = list(enemy.get("combat_loadout") or ())
    slot1 = loadout[0] if loadout and isinstance(loadout[0], Mapping) and int(loadout[0].get("mana_cost", 0) or 0) == 0 else {
        "id": "fallback_strike",
        "name": "Desperate Strike",
        "category": "attack",
        "intent_code": "basic",
        "mana_cost": 0,
        "cooldown": 0,
        "damage_mult": 0.90,
        "damage_type": "physical",
        "target_type": "single_enemy",
    }
    enemy["_last_move_id"] = str(slot1.get("id") or "")
    return {
        "action_kind": "move",
        "reason": "fallback_zero_mp",
        "move": dict(slot1),
        "target": best_target,
        "target_name": str(best_target.get("name") or ""),
        "intent_code": str(slot1.get("intent_code") or "basic"),
        "damage_type": resolve_canonical_element(str(slot1.get("damage_type") or "physical")),
        "mana_cost": 0,
        "cooldown": 0,
        "heal_amount": 0,
        "consumable": None,
        "spends_turn": True,
    }


def evaluate_morale_profile_rout(
    enemy: Mapping[str, Any],
    *,
    leader_fallen: bool = False,
    is_non_lethal_active: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any] | None:
    """Evaluate whether an enemy routs (`flee` or `surrender`) under its `morale_profile`."""
    if enemy.get("requires_non_lethal_subdue") or enemy.get("sparring"):
        return None
    picker = rng if rng is not None else random.Random()
    band, can_surrender = _extract_morale_profile(enemy)
    if band in _NO_ROUT_BANDS:
        return None
    if int(enemy.get("tier_rank", 1) or 1) >= 3:
        return None

    hp = max(0, int(enemy.get("hp", 0) or 0))
    max_hp = max(1, int(enemy.get("max_hp", 100) or 100))
    hp_ratio = hp / float(max_hp)
    is_demoralized = _has_status(enemy, "demoralized")

    reason = ""
    if band in _CAUTIOUS_BANDS:
        if hp_ratio < 0.20:
            reason = "low_hp"
        elif is_demoralized:
            reason = "demoralized"
    elif band in _LOYAL_BANDS:
        if leader_fallen and hp_ratio < 0.15:
            reason = "leader_fallen"
    else:
        if hp_ratio < 0.15 and is_demoralized:
            reason = "demoralized"

    if not reason:
        return None

    action = "surrender" if (can_surrender and (is_non_lethal_active or picker.random() < 0.40)) else "flee"
    return {
        "action": action,
        "band": band,
        "reason": reason,
        "can_surrender": can_surrender,
        "bestiary_credit": "sighted_only",
    }


def apply_leader_death_morale_cascade(
    fallen_leader: Mapping[str, Any],
    surviving_enemies: Sequence[dict[str, Any]],
) -> list[str]:
    """Apply morale cascade across packmates when a Tier 3+ leader falls."""
    if not isinstance(fallen_leader, Mapping) or int(fallen_leader.get("tier_rank", 1) or 1) < 3:
        return []

    messages: list[str] = []
    for ally in surviving_enemies or ():
        if not isinstance(ally, dict) or ally is fallen_leader:
            continue
        if "hp" in ally and int(ally.get("hp", 0) or 0) <= 0:
            continue
        band, _can_surrender = _extract_morale_profile(ally)
        ally_name = str(ally.get("name") or "Foe")
        if band in _CAUTIOUS_BANDS:
            if _is_immune_to_status(ally, "Demoralized"):
                continue
            apply_status_effect(ally, "Demoralized [1 turn]", source="leader_fallen")
            messages.append(f"{ally_name} is Demoralized [1 turn] after their leader fell!")
        elif band == "pack_loyal":
            # Separate bracket tokens + [+0% DMG] prevent STATUS_REGISTRY["enraged"] (+30% DMG) from double-stacking with +15% ATK.
            apply_status_effect(ally, "Enraged [+15% ATK] [-10% EVA] [+0% DMG] [2 turns]", source="leader_fallen")
            messages.append(f"{ally_name} becomes Enraged [+15% ATK, -10% EVA] [2 turns] after their leader fell!")
    return messages


__all__ = [
    "apply_leader_death_morale_cascade",
    "evaluate_morale_profile_rout",
    "select_enemy_action",
]
