"""mechanics/combat/damage.py

Centralized damage mutation and intercept engine for Hikayat's Phase 2 Unified Combatant Architecture.
Handles Damage Thresholds, Temp HP absorption, Universal 1 HP Mercy Clamps, and True Execute Breach windows.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Mapping, Optional

from .status_effects import apply_status_effect, extract_status_effect_modifiers


def _is_player_target_for_apex(target: Mapping[str, Any]) -> bool:
    if target.get("_is_party_npc") or target.get("is_summon") or target.get("is_autonomous_construct"):
        return False
    e_type = str(target.get("entity_type") or "").strip().lower()
    if e_type in ("enemy", "monster", "companion", "construct", "summon"):
        return False
    if target.get("is_enemy") or target.get("is_monster"):
        return False
    if e_type == "player":
        return True
    return target.get("user_id") is not None


def _base_stat_value(target: Mapping[str, Any], up_key: str, low_key: str) -> int:
    nested = target.get("stats") if isinstance(target.get("stats"), Mapping) else {}
    for src in (target, nested):
        for k in (up_key, low_key, up_key.lower()):
            val = src.get(k)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    pass
    return 0


def apply_damage_to_combatant(
    target: Dict[str, Any],
    dmg: int,
    attacker: Optional[Dict[str, Any]] = None,
    combat_log: Optional[List[str]] = None,
    is_anom_combat: bool = False,
    non_lethal_mode: bool = False,
    pierce_temp_hp: bool = False,
    pre_lethal_hook: Optional[Callable[[Dict[str, Any], int, Optional[Dict[str, Any]]], Any]] = None,
    *,
    is_crit: bool = False,
    apex_state: Optional[Dict[str, Any]] = None,
    target_attrs: Optional[Mapping[str, Any]] = None,
    skip_unawakened_vuln: bool = False,
) -> int:
    """Applies incoming damage to any combatant (Player, Companion, or Enemy) with unified rules:
    
    1. Breach Vulnerability: +35% damage if defender is Breached in Anomalous combat.
    2. Temp HP Absorption: Absorbs damage before reducing core HP.
    3. Universal 1 HP Mercy Clamp & Subdue: If non-lethal is active or target requires subdue,
       ally attacks clamp defender at 1 HP with 'is_subdued_ready' flag.
    4. Boss Phase 2 & True Execute Window:
       - If lethal damage strikes during an Anomalous Breach, boss dies outright (Phase 2 bypassed).
       - If non-lethal damage strikes during Breach, Phase 2 is delayed until Breach expires.
       - Otherwise, dropping below 50% triggers standard Phase 2 surge (+20% heal, Enraged, Stability reset).
    5. Clean HP floor clamp at 0.
    """
    if not isinstance(target, dict) or dmg <= 0:
        return 0
    curr_hp = int(target.get("hp", target.get("max_hp", 100)) or 0)
    if curr_hp <= 0:
        return 0

    # 1. Anomalous Breach Damage Amplification
    if is_anom_combat and target.get("is_breached") and not target.get("_breached_this_round"):
        dmg = max(1, int(round(dmg * 1.35)))

    is_player_tgt = _is_player_target_for_apex(target)

    # 1b. Unawakened Vulnerability: +50% incoming damage from supernatural Anomalies
    if (
        is_anom_combat
        and not skip_unawakened_vuln
        and isinstance(attacker, dict)
        and not is_player_tgt
        and not _is_player_target_for_apex(attacker)
        and str(attacker.get("entity_type") or "").strip().lower() != "player"
    ):
        _t_basic = target.get("basic_info") if isinstance(target.get("basic_info"), Mapping) else {}
        _t_tag = str(target.get("anomalous_npc_tag") or _t_basic.get("anomalous_npc_tag") or "").strip().lower()
        if (
            _t_tag in ("civilian", "unawakened")
            and not target.get("is_folklore_villager")
            and not target.get("is_folklore_local")
        ):
            from mechanics.characters.rosters.anomalous_npc_tags import is_supernatural_anomalous_entity
            if is_supernatural_anomalous_entity(attacker):
                dmg = max(1, round(dmg * 1.50))

    # Pre-lethal Priority #1: LUK 11 Fate-Touched downgrades an incoming enemy crit BEFORE lethal checks.
    has_fate_touched = bool(
        is_player_tgt
        and (
            bool(target_attrs.get("fate_touched_once_per_combat"))
            if isinstance(target_attrs, Mapping)
            else _base_stat_value(target, "LUK", "luk") >= 11
        )
    )
    if (
        is_crit
        and has_fate_touched
        and isinstance(apex_state, dict)
        and not apex_state.get("fate_touched_used")
    ):
        apex_state["fate_touched_used"] = True
        dmg = max(1, int(round(dmg / 1.475)))
        if combat_log is not None:
            t_name_ft = target.get("name", "Hero")
            combat_log.append(
                f"🍀 **Fate-Touched!** **{t_name_ft}** bent fate aside, downgrading a critical strike into a normal hit!"
            )

    # Bastion (END 10) passive omni combat damage mitigation
    if isinstance(target_attrs, Mapping):
        attr_dt_mult = float(target_attrs.get("attr_damage_taken_mult", 1.0) or 1.0)
        if 0.0 < attr_dt_mult < 1.0:
            dmg = max(1, int(round(dmg * attr_dt_mult)))

    # Status Effect Damage Taken Multipliers (e.g. Staggered 1.25x, Defending 0.70x)
    stagger_mult = 1.0
    for eff in (target.get("status_effects") or []):
        if isinstance(eff, dict):
            meta = eff.get("metadata") or {}
            if meta.get("damage_taken_mult") is not None:
                stagger_mult *= float(meta["damage_taken_mult"])
            elif meta.get("stagger_vulnerable"):
                stagger_mult *= 1.25
            else:
                parsed_eff = extract_status_effect_modifiers(eff)
                eff_dt_mult = float(parsed_eff.get("damage_taken_mult", 1.0) or 1.0)
                if eff_dt_mult != 1.0:
                    stagger_mult *= eff_dt_mult
                elif "stagger" in str(eff.get("name", "")).lower():
                    stagger_mult *= 1.25
        elif isinstance(eff, str):
            parsed_eff = extract_status_effect_modifiers(eff)
            eff_dt_mult = float(parsed_eff.get("damage_taken_mult", 1.0) or 1.0)
            if eff_dt_mult != 1.0:
                stagger_mult *= eff_dt_mult
            elif "stagger" in eff.lower():
                stagger_mult *= 1.25
    if stagger_mult != 1.0 and stagger_mult > 0.0:
        dmg = max(1, int(round(dmg * stagger_mult)))

    # 2. Temp HP Absorption
    temp_hp = int(target.get("temp_hp", 0) or 0)
    actual_dmg = dmg
    if temp_hp > 0 and not pierce_temp_hp:
        if temp_hp >= dmg:
            target["temp_hp"] = temp_hp - dmg
            return 0
        else:
            actual_dmg = dmg - temp_hp
            target["temp_hp"] = 0

    max_hp = int(target.get("max_hp", 100) or 100)
    tier_rank = int(target.get("tier_rank", 1) or 1)
    is_boss = bool(tier_rank >= 5 or target.get("is_boss"))
    phase_triggered = bool(target.get("phase_2_triggered", False))

    # 3. Universal 1 HP Mercy Clamp & Subdue (Cycle 1 & Cycle 2 Locked Decisions)
    is_ai_ally = bool(
        attacker
        and (
            attacker.get("entity_type") in ("companion", "construct")
            or attacker.get("_is_party_npc")
            or attacker.get("is_summon")
            or attacker.get("is_autonomous_construct")
        )
    )
    is_attacker_ally = (
        attacker is None
        or attacker.get("team") == "ally"
        or attacker.get("entity_type") in ("player", "companion", "construct")
    )
    requires_subdue = bool(
        non_lethal_mode
        or target.get("sparring")
        or (attacker and attacker.get("is_non_lethal"))
        or (target.get("requires_non_lethal_subdue") and is_ai_ally)
    )

    if requires_subdue and is_attacker_ally:
        if (curr_hp - actual_dmg) < 1:
            actual_dmg = max(0, curr_hp - 1)
            target["is_subdued_ready"] = True
            target["is_subdued"] = True
            target["hp"] = max(1, curr_hp - actual_dmg)
            if combat_log is not None and not target.get("_subdue_logged"):
                target["_subdue_logged"] = True
                atk_name = attacker.get("name", "Ally") if attacker else "Ally"
                t_name = target.get("name", "Target")
                combat_log.append(
                    f"🎯 **{atk_name}** held back their strike! **{t_name}** was incapacitated and cornered at 1 HP!"
                )
            return actual_dmg

    new_hp = curr_hp - actual_dmg

    # 4. Boss Phase 2 & True Execute Window (Cycle 3 Locked Decision)
    if is_boss and not phase_triggered and (new_hp < max_hp * 0.5):
        if is_anom_combat and (target.get("_will_breach_this_hit") or target.get("is_breached")):
            if new_hp <= 0:
                target["hp"] = 0
                target["phase_2_bypassed"] = True
                target["phase_2_triggered"] = True
                if combat_log is not None:
                    atk_name = attacker.get("name", "Hero") if attacker else "Hero"
                    b_name = target.get("name", "Boss")
                    combat_log.append(
                        f"💥 **BREACH EXECUTE!** **{atk_name}** shattered **{b_name}** during the Breach window! Phase 2 was completely bypassed!"
                    )
                return actual_dmg
            else:
                was_delayed = bool(target.get("delayed_phase_2"))
                target["delayed_phase_2"] = True
                target["hp"] = new_hp
                if not was_delayed and combat_log is not None:
                    b_name = target.get("name", "Boss")
                    combat_log.append(
                        f"⚡ **BREACH OVERRIDES PHASE 2!** **{b_name}**'s Stability shatters before it can surge — Phase 2 delayed for 1 Breach round!"
                    )
                return actual_dmg

        # Standard Phase 2 Transition (outside breach)
        target["phase_2_triggered"] = True
        if is_anom_combat and int(target.get("max_stability", 0) or 0) > 0:
            target["stability"] = int(target.get("max_stability", 200))
        heal_amt = int(max_hp * 0.2)
        transition_hp = max(int(max_hp * 0.5), new_hp) + heal_amt
        target["hp"] = min(max_hp, max(1, transition_hp))

        cur_eff = target.get("status_effects")
        if isinstance(cur_eff, str):
            try:
                target["status_effects"] = json.loads(cur_eff) if cur_eff.strip().startswith("[") else ([cur_eff] if cur_eff.strip() else [])
            except Exception:
                target["status_effects"] = [cur_eff] if cur_eff.strip() else []
        elif not isinstance(cur_eff, list):
            target["status_effects"] = []

        apply_status_effect(target, "Enraged [3 turns]", source="boss_phase2")

        if combat_log is not None:
            b_name = target.get("name", "Boss")
            combat_log.append(
                f"⚠️ **BOSS PHASE TRANSITION!** **{b_name}** survives the blow and enters Phase 2! Healed **+{heal_amt} HP** and became **Enraged**!"
            )
        return actual_dmg

    # 5. Core HP reduction — pre-lethal order:
    #    1) LUK 11 crit downgrade (applied above before Temp HP / lethality check)
    #    2) pre_lethal_hook (Devoted Guardian Intercept)
    #    3) END 11 Unbreakable Grit (1/combat, 1 HP + +6 DT)
    floor_hp = 0
    if new_hp <= 0 and pre_lethal_hook is not None:
        hook_res = pre_lethal_hook(target, actual_dmg, attacker)
        if isinstance(hook_res, dict):
            if hook_res.get("damage") is not None:
                actual_dmg = max(0, int(hook_res["damage"]))
            if hook_res.get("floor_hp") is not None:
                floor_hp = max(0, int(hook_res["floor_hp"]))
            if hook_res.get("message") and combat_log is not None:
                combat_log.append(str(hook_res["message"]))
        elif isinstance(hook_res, (int, float)) and not isinstance(hook_res, bool):
            actual_dmg = max(0, int(hook_res))
        new_hp = curr_hp - actual_dmg

    if new_hp <= 0 and floor_hp <= 0 and is_player_tgt and isinstance(apex_state, dict) and not apex_state.get("unbreakable_used"):
        has_unbreakable = bool(
            bool(target_attrs.get("has_unbreakable_grit"))
            if isinstance(target_attrs, Mapping)
            else _base_stat_value(target, "END", "end_") >= 11
        )
        if has_unbreakable:
            apex_state["unbreakable_used"] = True
            floor_hp = 1
            apply_status_effect(target, "Unbreakable Grit [+6 DT] [1 turn]", source="apex_unbreakable")
            if combat_log is not None:
                t_name_ub = target.get("name", "Hero")
                combat_log.append(
                    f"🔥 **UNBREAKABLE!** **{t_name_ub}** refused to fall — clinging to **1 HP** with **+6 DT**!"
                )

    target["hp"] = max(floor_hp, new_hp)
    return max(0, curr_hp - target["hp"])
