"""mechanics/combat/ally_turn.py

Phase 1 extra synchronized player actions and Phase 2 Friendly Allies turn
resolution: autonomous construct windups, legacy companion vitals hydration,
genre-gated 3-slot skill priorities (Triage -> Smart Emergency Peel Only ->
Slot 3 Skill -> Slot 2 Tactical -> Slot 1 Tactical Damage / 0-MP Cantrip).
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Mapping, Optional

from mechanics.combat.awakened_resonance import (
    apply_stability_and_break,
    compute_stability_shred,
    get_seasonal_weather_shred_mult,
    update_encounter_pips,
)
from mechanics.combat.enemies import get_enemy_armor_profile, get_enemy_weapon_profile
from mechanics.magic.spells import CAST_MODES, calculate_spell_damage, get_spell, resolve_dual_element_weapon_layering
from mechanics.magic.spells.awakened_kits import normalize_anomalous_attribute
from mechanics.combat.attributes import calculate_combat_attributes, resolve_party_command_aura
from mechanics.system.elements import ELEMENT_SIGNATURE_AILMENTS, is_elemental_type, resolve_canonical_element

from .buildcraft_hooks import (
    compute_crit_damage_mult,
    compute_execute_mult,
    resolve_on_kill_buildcraft_rewards,
)
from .formulas import (
    _resolve_weapon_elem_convert,
    apply_elemental_reaction_on_hit,
    calculate_tactical_damage,
    compute_crit_chance,
    compute_hit_chance,
    get_elemental_multiplier,
    get_seasonal_weather_damage_mult,
    hydrate_enemy_dt_attrs,
    is_combat_target_wet,
    resolve_attack_roll,
    resolve_weapon_hit_damage_channel,
)
from .loadouts import compute_companion_vitals, ensure_combatant_loadout, tick_combatant_cooldowns
from .player_spells import compute_hybrid_spell_heal
from .status_effects import HARD_CC_NAMES, apply_status_effect, get_status_stat_modifiers, hydrate_weapon_coating, normalize_status_effect
from .targeting import apply_boss_cc_stagger_surge, update_threat_on_action
from .types import get_combatant_stat

_NEGATIVE_CLEANSE_TOKENS = (
    "poison", "bleed", "burn", "stagger", "stun", "blind", "crippl",
    "weak", "corrod", "slow", "froz", "paralyz", "curse", "disrupt",
)


def _resolve_ally_trait_profile(ctx: Dict[str, Any], comp: Dict[str, Any]) -> Dict[str, Any]:
    combat_ctx = ctx.get("combat_context")
    if combat_ctx is not None and hasattr(combat_ctx, "companion_perks"):
        perks_map = (combat_ctx.companion_perks or {}).get("companions") or {}
        c_name = str(comp.get("name") or "")
        entry = perks_map.get(c_name)
        if isinstance(entry, dict) and isinstance(entry.get("trait_ai"), dict):
            return entry["trait_ai"]
    from mechanics.combat.bridges.social_bridge import resolve_companion_trait_ai_profile

    return resolve_companion_trait_ai_profile(comp)


def _enemy_is_debuffed_or_exposed(enemy: Dict[str, Any]) -> bool:
    for eff in enemy.get("status_effects") or ():
        nm = normalize_status_effect(eff)["name"].lower()
        if any(tok in nm for tok in ("vulnerab", "stagger", "stun", "blind", "expos", "corrod", "weak", "crippl", "slow", "demoraliz", "bleed", "poison", "burn")):
            return True
    return False


def _enemy_effective_base_dt(enemy: Dict[str, Any]) -> int:
    arm = enemy.get("armor_profile") if isinstance(enemy.get("armor_profile"), dict) else None
    if arm is not None and arm.get("base_dt") is not None:
        return int(arm.get("base_dt") or 0)
    return int(get_enemy_armor_profile(str(enemy.get("archetype") or "Brute")).get("base_dt", 0) or 0)


def _ally_has_cleanseable_debuff(ally: Dict[str, Any]) -> bool:
    for eff in ally.get("status_effects") or ():
        nm = normalize_status_effect(eff)["name"].lower()
        if any(tok in nm for tok in _NEGATIVE_CLEANSE_TOKENS):
            return True
    return False


def _skill_can_cleanse(skill: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(skill, dict):
        return False
    return bool(
        skill.get("cleanses_debuff")
        or skill.get("cleanses_party")
        or skill.get("cure_status")
    )


def _pick_safe_target(
    living_enemies: List[Dict[str, Any]],
    is_non_lethal_active: bool,
    trait_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if is_non_lethal_active:
        safe_pool = list(living_enemies)
    else:
        safe_pool = [
            e for e in living_enemies
            if not (
                e.get("requires_non_lethal_subdue") and (
                    e.get("is_breached")
                    or e.get("hp", 100) <= 1
                    or (e.get("hp", 100) / max(1, e.get("max_hp", 100))) <= float(e.get("subdue_threshold_pct") or 0.35)
                )
            )
        ] or list(living_enemies)

    if isinstance(trait_profile, dict):
        if trait_profile.get("prefers_debuffed_low_dt"):
            return max(
                safe_pool,
                key=lambda e: (
                    100 if _enemy_is_debuffed_or_exposed(e) else 0,
                    -_enemy_effective_base_dt(e),
                    -int(e.get("hp", 100) or 100),
                ),
            )
        if trait_profile.get("prefers_burst"):
            return max(
                safe_pool,
                key=lambda e: (
                    int(e.get("tier_rank", 2) or 2) * 20
                    + int((1.0 - (float(e.get("hp", 100) or 0) / max(1.0, float(e.get("max_hp", 100) or 100)))) * 30),
                    -int(e.get("hp", 100) or 100),
                ),
            )

    if is_non_lethal_active:
        return min(safe_pool, key=lambda e: e.get("hp", 100))
    return random.choice(safe_pool)

_MAGICAL_CALC_TYPES = {
    "magical", "energy", "fire", "shock", "electric", "ice",
    "holy", "dark", "poison", "bio", "acid", "water", "earth", "wind", "aether", "psychic",
}


def resolve_extra_player_actions(ctx: Dict[str, Any]) -> None:
    """Executes synchronized secondary player actions (co-op turns or batch actions)."""
    actions = ctx["actions"]
    if not isinstance(actions, list) or len(actions) <= 1:
        return

    session = ctx["session"]
    enemies = ctx["enemies"]
    acting_char_data = ctx["acting_char_data"]
    acting_char_name = ctx["acting_char_name"]
    acting_user_id = ctx["acting_user_id"]
    player_attrs = ctx["player_attrs"]
    is_anom_combat = ctx["is_anom_combat"]
    is_non_lethal_active = ctx["is_non_lethal_active"]
    p_attr = ctx["p_attr"]
    p_arch = ctx["p_arch"]
    pips_map = ctx["pips_map"]
    combat_log = ctx["combat_log"]
    player_mp_change_by_name = ctx["player_mp_change_by_name"]
    player_heal_by_name = ctx["player_heal_by_name"]
    boss_telegraph_state = ctx["boss_telegraph_state"]
    apply_damage_to_enemy = ctx["apply_damage_to_enemy"]
    scen = session.get("scenario", "fantasy") if isinstance(session, dict) else "fantasy"

    for extra_act in actions[1:]:
        if not isinstance(extra_act, dict):
            continue
        living_for_extra = [m for m in enemies if m.get("hp", 0) > 0]
        if not living_for_extra:
            break
        ex_foe = living_for_extra[0]
        raw_ex_target = extra_act.get("target_enemy") or extra_act.get("combat_target") or extra_act.get("target")
        if isinstance(raw_ex_target, dict) and raw_ex_target.get("hp", 0) > 0:
            ex_foe = raw_ex_target
        elif isinstance(raw_ex_target, str) and raw_ex_target.strip():
            ex_t_low = raw_ex_target.strip().lower()
            ex_foe = next((m for m in living_for_extra if str(m.get("name") or "").lower() == ex_t_low), ex_foe)
        elif isinstance(extra_act.get("target_index"), int) and 0 <= extra_act["target_index"] < len(enemies):
            cand_foe = enemies[extra_act["target_index"]]
            if isinstance(cand_foe, dict) and cand_foe.get("hp", 0) > 0:
                ex_foe = cand_foe

        ex_char = extra_act.get("char") if isinstance(extra_act.get("char"), dict) else acting_char_data
        ex_name = ex_char.get("name", acting_char_name)
        ex_uid = extra_act.get("user_id") or ex_char.get("user_id") or acting_user_id
        ex_attrs = (
            dict(
                calculate_combat_attributes(
                    ex_char,
                    scenario=scen,
                    allow_non_combat=True,
                    session_id=session.get("id") if isinstance(session, Mapping) else None,
                    actor_role="player",
                )
            )
            if isinstance(ex_char, dict) and ex_char is not acting_char_data
            else dict(player_attrs)
        )
        _ex_aura = resolve_party_command_aura(
            ctx.get("living_allies") or [],
            scenario=scen,
            session=session if isinstance(session, Mapping) else None,
            exclude_actor_id=id(ex_char),
            exclude_user_id=ex_uid,
        )
        if float(_ex_aura.get("atk_mult_bonus", 0.0) or 0.0) > 0.0:
            ex_attrs["atk"] = max(1, int(round(ex_attrs.get("atk", 15) * (1.0 + float(_ex_aura["atk_mult_bonus"])))))
        if float(_ex_aura.get("matk_mult_bonus", 0.0) or 0.0) > 0.0:
            ex_attrs["matk"] = max(1, int(round(ex_attrs.get("matk", 15) * (1.0 + float(_ex_aura["matk_mult_bonus"])))))
        if int(_ex_aura.get("acc_bonus", 0) or 0) > 0:
            ex_attrs["acc"] = int(ex_attrs.get("acc", 66)) + int(_ex_aura["acc_bonus"])
        if int(_ex_aura.get("macc_bonus", 0) or 0) > 0:
            ex_attrs["macc"] = int(ex_attrs.get("macc", 66)) + int(_ex_aura["macc_bonus"])
        ex_tier = extra_act.get("tier") or (
            extra_act["check"].tier if "check" in extra_act and hasattr(extra_act["check"], "tier") else "success"
        )
        if ex_tier not in ("crit_success", "success"):
            combat_log.append(f"⚔️ **{ex_name}** attacked **{ex_foe['name']}**: Attack missed.")
            continue

        ex_dmg = max(8, int(ex_attrs.get("atk", 20)))
        if ex_tier == "crit_success":
            ex_dmg = int(round(ex_dmg * 1.5))

        if is_anom_combat:
            ex_attr = normalize_anomalous_attribute(ex_char.get("attribute") or p_attr, fallback=p_attr)
            ex_arch = str(ex_char.get("combat_archetype") or p_arch).strip().lower()
            ex_cat_bonus = 0.25 if any("harmony" in normalize_status_effect(s)["name"].lower() for s in ex_char.get("status_effects", [])) else 0.0
            ex_shred_mult = get_seasonal_weather_shred_mult(
                ex_attr,
                ctx.get("seasonal_combat_modifiers"),
                target_is_wet=is_combat_target_wet(ex_foe, ctx),
            )
            _sh_ex = compute_stability_shred(
                12,
                ex_attr,
                ex_arch,
                ex_attr,
                ex_foe,
                catalyst_bonus=ex_cat_bonus,
                weather_shred_mult=ex_shred_mult,
            )
            if not ex_foe.get("is_breached") and int(ex_foe.get("max_stability", 0) or 0) > 0:
                if int(ex_foe.get("stability", 100)) - _sh_ex <= 0:
                    ex_foe["_will_breach_this_hit"] = True
            if ex_attr == "aether":
                ex_foe["_pierce_temp_hp_this_hit"] = True
            apply_damage_to_enemy(ex_foe, ex_dmg)
            ex_foe.pop("_will_breach_this_hit", None)
            ex_foe.pop("_pierce_temp_hp_this_hit", None)
            ex_triggered_break = False
            ex_extra_pips = 0
            if ex_foe.get("hp", 0) > 0:
                ex_atk_power = max(ex_attrs.get("matk", 20), ex_attrs.get("atk", 20))
                ex_br = apply_stability_and_break(ex_foe, _sh_ex, ex_attr, ex_atk_power, combat_log, non_lethal_mode=is_non_lethal_active)
                if ex_br.get("triggered_break"):
                    ex_foe["_breached_this_round"] = True
                    ex_triggered_break = True
                    ex_extra_pips = int(ex_br.get("bonus_pips", 0) or 0)
                    if ex_foe.get("telegraphed_skill"):
                        apply_boss_cc_stagger_surge(
                            ex_foe, "Staggered [1 turn]", boss_telegraph_state, combat_log=combat_log, is_stability_breach=True
                        )
                    if ex_br.get("mp_refund", 0) > 0 and isinstance(ex_char, dict):
                        mp_ref = int(ex_br["mp_refund"])
                        ex_char["mp"] = min(ex_char.get("max_mp", 100), ex_char.get("mp", 0) + mp_ref)
                        player_mp_change_by_name[ex_name] = player_mp_change_by_name.get(ex_name, 0) + mp_ref
                    if ex_br.get("squad_heal", 0) > 0 and isinstance(ex_char, dict):
                        sh_amt = int(ex_br["squad_heal"])
                        ex_char["hp"] = min(ex_char.get("max_hp", 100), ex_char.get("hp", 0) + sh_amt)
                        player_heal_by_name[ex_name] = player_heal_by_name.get(ex_name, 0) + sh_amt
                    ex_other_foes = [f for f in enemies if f is not ex_foe and f.get("hp", 0) > 0]
                    if ex_splash := int(ex_br.get("aoe_splash_damage", 0) or 0):
                        if ex_other_foes:
                            for of in ex_other_foes:
                                apply_damage_to_enemy(of, ex_splash)
                                ctx["total_enemy_damage"] += ex_splash
                            combat_log.append(f"🌪️ **Synchronized Vacuum Shear (AoE Splash):** Dealt **{ex_splash} damage** to secondary foes!")
                    elif ex_chain := int(ex_br.get("chain_damage", 0) or 0):
                        if ex_other_foes:
                            apply_damage_to_enemy(ex_other_foes[0], ex_chain)
                            ctx["total_enemy_damage"] += ex_chain
                            combat_log.append(f"⚡ **Synchronized Grid Overload (Chain Arc):** Arced to **{ex_other_foes[0]['name']}** for **{ex_chain} damage**!")
                elif ex_br.get("super_break_damage", 0) > 0:
                    sb = int(ex_br["super_break_damage"])
                    apply_damage_to_enemy(ex_foe, sb)
                    ctx["total_enemy_damage"] += sb
            ex_pip_key = str(ex_uid or ex_name)
            pips_map[ex_pip_key] = update_encounter_pips(
                pips_map.get(ex_pip_key, 0),
                hit_landed=True,
                triggered_break_this_turn=ex_triggered_break,
                cast_ultimate=False,
                extra_break_pips=ex_extra_pips,
            )
            if isinstance(session, dict):
                session["player_resonance_pips"] = pips_map
        else:
            apply_damage_to_enemy(ex_foe, ex_dmg)
        ctx["total_enemy_damage"] += ex_dmg
        combat_log.append(f"⚔️ **{ex_name}** attacked **{ex_foe['name']}**: Dealt **{ex_dmg} damage**.")


def _sync_companion_state(
    comp: Dict[str, Any],
    active_party_npcs: List[Dict[str, Any]],
    current_npcs: List[Dict[str, Any]],
    party: List[Any],
    player_user_ids: set[Any],
) -> None:
    """Propagates companion mutations back to session party_npcs, current_npcs, and party dicts."""
    c_name = str(comp.get("name") or "").strip().lower()
    if not c_name:
        return
    fields = ("hp", "max_hp", "mp", "max_mp", "temp_hp", "stats", "combat_loadout", "skill_cooldowns", "status_effects", "weapon_profile", "armor_profile", "weapon_coating")
    targets: List[Dict[str, Any]] = []
    for lst in (active_party_npcs, current_npcs):
        for entry in lst:
            if isinstance(entry, dict) and str(entry.get("name") or "").strip().lower() == c_name:
                targets.append(entry)
    for p in party:
        p_obj = p[0] if isinstance(p, (tuple, list)) else p
        if not isinstance(p_obj, dict):
            continue
        if p_obj.get("user_id") is not None and p_obj.get("user_id") in player_user_ids:
            continue
        if str(p_obj.get("name") or "").strip().lower() == c_name:
            targets.append(p_obj)
    for tgt in targets:
        if tgt is comp:
            continue
        for fld in fields:
            if fld in comp:
                tgt[fld] = comp[fld]


def _apply_companion_status_with_surge(
    target_enemy: Dict[str, Any],
    status_tag: str,
    boss_telegraph_state: Dict[str, Any],
    combat_log: List[str],
    source: str,
    source_attrs: Optional[Mapping[str, Any]] = None,
    target_attrs: Optional[Mapping[str, Any]] = None,
    rng: Optional[random.Random] = None,
) -> None:
    norm_name = normalize_status_effect(status_tag)["name"].strip().lower()
    if (
        target_enemy.get("telegraphed_skill")
        and norm_name in HARD_CC_NAMES
        and norm_name != "staggered"
        and apply_boss_cc_stagger_surge(
            target_enemy,
            status_tag,
            boss_telegraph_state,
            combat_log=combat_log,
        )
    ):
        return
    apply_status_effect(
        target_enemy,
        status_tag,
        source=source,
        target_attrs=target_attrs,
        rng=rng,
        source_attrs=source_attrs,
    )


def _execute_companion_tactical_attack(
    ctx: Dict[str, Any],
    comp: Dict[str, Any],
    skill: Dict[str, Any],
    target_m: Dict[str, Any],
    scen_cbt: str,
) -> int:
    """Executes an offensive companion skill through calculate_tactical_damage & subdue clamps."""
    combat_log = ctx["combat_log"]
    boss_telegraph_state = ctx["boss_telegraph_state"]
    apply_damage_to_enemy = ctx["apply_damage_to_enemy"]
    is_non_lethal_active = ctx["is_non_lethal_active"]

    comp_name = comp.get("name", "Companion")
    comp_arch = comp.get("archetype", "Companion")
    comp_lvl = int(comp.get("level", 1) or 1)

    _comp_eq_raw = comp.get("equipped_items") if comp.get("equipped_items") is not None else comp.get("equipped")
    if isinstance(_comp_eq_raw, Mapping):
        _comp_eq_items: Optional[List[Dict[str, Any]]] = [dict(i) for i in _comp_eq_raw.values() if isinstance(i, Mapping)]
    elif isinstance(_comp_eq_raw, (list, tuple)):
        _comp_eq_items = [dict(i) for i in _comp_eq_raw if isinstance(i, Mapping)]
    else:
        _comp_eq_items = None
    comp_attrs = calculate_combat_attributes(comp, _comp_eq_items, scenario=scen_cbt, allow_non_combat=True, actor_role="companion")
    party_aura = resolve_party_command_aura(ctx.get("living_allies") or [], scenario=scen_cbt, session=ctx.get("session"))
    if float(party_aura.get("atk_mult_bonus", 0.0) or 0.0) > 0.0:
        comp_attrs["atk"] = max(1, int(round(comp_attrs.get("atk", 15) * (1.0 + float(party_aura["atk_mult_bonus"])))))
        comp_attrs["matk"] = max(1, int(round(comp_attrs.get("matk", 15) * (1.0 + float(party_aura["matk_mult_bonus"])))))
    if int(party_aura.get("acc_bonus", 0) or 0) > 0:
        comp_attrs["acc"] = int(comp_attrs.get("acc", 66)) + int(party_aura["acc_bonus"])
        comp_attrs["macc"] = int(comp_attrs.get("macc", 66)) + int(party_aura["macc_bonus"])
    if comp.get("is_summon") and comp.get("summon_atk_mult") is not None:
        try:
            s_atk_m = max(0.1, float(comp.get("summon_atk_mult") or 1.0))
        except (TypeError, ValueError):
            s_atk_m = 1.0
        if s_atk_m != 1.0:
            comp_attrs["atk"] = max(1, int(round(comp_attrs.get("atk", 15) * s_atk_m)))
            comp_attrs["matk"] = max(1, int(round(comp_attrs.get("matk", 15) * s_atk_m)))
    c_mods = get_status_stat_modifiers(comp)
    if c_mods.get("damage_dealt_mult", 1.0) != 1.0:
        d_m = float(c_mods["damage_dealt_mult"])
        comp_attrs["atk"] = max(1, int(round(comp_attrs.get("atk", 15) * d_m)))
        comp_attrs["matk"] = max(1, int(round(comp_attrs.get("matk", 15) * d_m)))

    base_weapon = dict(comp.get("weapon_profile") or get_enemy_weapon_profile(comp_arch))
    base_weapon.pop("attack_profiles", None)
    raw_dtype = str(skill.get("damage_type") or "physical").lower()
    calc_dtype = "electric" if raw_dtype == "lightning" else raw_dtype
    if skill.get("uses_matk") and calc_dtype not in _MAGICAL_CALC_TYPES:
        calc_dtype = "magical"
    base_weapon["damage_types"] = {calc_dtype: 1.0}
    active_coat = hydrate_weapon_coating(comp)
    coat_elem_active = (
        str(active_coat["element"]).strip().lower()
        if isinstance(active_coat, dict) and int(active_coat.get("rounds", 0) or 0) > 0 and active_coat.get("element")
        else ""
    )
    comp_native_elem = ""
    if coat_elem_active and not skill.get("spell_id"):
        if calc_dtype == "physical" and not base_weapon.get("elem_convert_type"):
            base_weapon["elem_convert_type"] = coat_elem_active
            base_weapon["elem_convert_pct"] = float(active_coat.get("convert_pct", 1.0) or 1.0)
        else:
            comp_native_elem = str(base_weapon.get("elem_convert_type") or calc_dtype).strip().lower()
    if skill.get("armor_penetration") is not None:
        base_weapon["armor_penetration"] = float(skill["armor_penetration"])
    base_weapon["multiplier"] = float(skill.get("damage_mult", 1.0) or 1.0)

    t_arch = target_m.get("archetype", "Brute")
    t_armor = dict(target_m.get("armor_profile") or get_enemy_armor_profile(t_arch))
    t_attrs = calculate_combat_attributes(target_m, actor_role="enemy")
    hydrate_enemy_dt_attrs(t_attrs, t_armor)
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    t_attrs.update({
        "weaknesses": target_m.get("weaknesses", []),
        "resistances": target_m.get("resistances", []),
        "immunities": target_m.get("immunities", []),
        "physicality": "non_corporeal" if is_incorporeal_combatant(target_m) else "corporeal",
    })

    _rng = ctx.get("rng") if ctx.get("rng") is not None else random
    _is_comp_spell = bool((skill.get("spell_id") or skill.get("uses_matk")) and calc_dtype in _MAGICAL_CALC_TYPES)
    # Single-owner status accuracy routing: keep accuracy_mult (Blinded) and accuracy_bonus separate
    eff_c_acc_base = float(comp_attrs.get("macc", comp_attrs.get("acc", 66))) if _is_comp_spell else float(comp_attrs.get("acc", 66))
    eff_c_acc = eff_c_acc_base * float(c_mods.get("accuracy_mult", 1.0))
    hit_chance = compute_hit_chance(
        eff_c_acc,
        float(t_attrs.get("eva", 11)),
        status_acc_bonus=float(c_mods.get("accuracy_bonus", 0.0)),
    )
    _comp_crit_key = "spell_crit_chance" if _is_comp_spell else "crit_chance"
    _comp_luk = get_combatant_stat(comp, "LUK", default=3)
    _fallback_crit = compute_crit_chance(
        _comp_luk,
        weapon_crit_bonus=float(base_weapon.get("crit_bonus", 0.0)),
        status_crit_bonus=float(c_mods.get("crit_flat", 0.0)),
    )
    _bare_luk_crit = compute_crit_chance(
        _comp_luk,
        status_crit_bonus=float(c_mods.get("crit_flat", 0.0)),
    )
    if _comp_eq_items and _comp_crit_key in comp_attrs:
        crit_chance = max(5, min(50, int(round(float(comp_attrs[_comp_crit_key])))))
    elif _comp_crit_key in comp_attrs and int(round(float(comp_attrs[_comp_crit_key]))) != _bare_luk_crit:
        crit_chance = max(5, min(50, int(round(float(comp_attrs[_comp_crit_key])))))
    else:
        crit_chance = _fallback_crit
    roll_res = resolve_attack_roll(hit_chance, crit_chance, rng=_rng)
    tier = roll_res["tier"]

    # Resolve linked SPELL_REGISTRY spell if Slot 3 points to one
    s_mods_a = ctx.get("seasonal_combat_modifiers") or {}
    wx_wet_a = bool(
        isinstance(s_mods_a, Mapping)
        and s_mods_a.get("is_active")
        and s_mods_a.get("weather_applies_wet")
        and is_combat_target_wet(target_m, ctx)
    )
    rng_a = _rng if isinstance(_rng, random.Random) else None
    def _handle_comp_kill_rewards(pre_hp_val: int) -> None:
        if (
            pre_hp_val > 0
            and int(target_m.get("hp", 0) or 0) <= 0
            and not is_non_lethal_active
            and not target_m.get("sparring")
            and not target_m.get("is_subdued")
        ):
            reg_kill = ctx.get("register_kill")
            if callable(reg_kill):
                reg_kill(target_m)
            c_max_hp = max(1, int(comp_attrs.get("effective_max_hp") or comp.get("max_hp", 100) or 100))
            c_max_mp = max(0, int(comp_attrs.get("effective_max_mp") if comp_attrs.get("effective_max_mp") is not None else comp.get("max_mp", 50)))
            rew = resolve_on_kill_buildcraft_rewards(comp, comp_attrs, eff_max_hp=c_max_hp, eff_max_mp=c_max_mp)
            if rew["hp_restored"] > 0 or rew["mp_restored"] > 0:
                r_parts = []
                if rew["hp_restored"] > 0:
                    r_parts.append(f"+{rew['hp_restored']} HP")
                if rew["mp_restored"] > 0:
                    r_parts.append(f"+{rew['mp_restored']} MP")
                combat_log.append(f"✨ **{comp_name}** recovered **{', '.join(r_parts)}** on defeating **{target_m['name']}**!")

    spell_id = skill.get("spell_id")
    if spell_id and calc_dtype in _MAGICAL_CALC_TYPES:
        sp_obj = get_spell(str(spell_id))
        if sp_obj:
            if tier in ("fail", "failure", "crit_fail"):
                combat_log.append(f"🎯 **{comp_name}** cast **{skill['name']}** on **{target_m['name']}**, but the spell missed.")
                return 0
            elem_mult = get_elemental_multiplier({calc_dtype: 1.0}, t_armor, t_attrs)
            elem_mult *= get_seasonal_weather_damage_mult(
                calc_dtype,
                ctx.get("seasonal_combat_modifiers"),
                target_is_wet=is_combat_target_wet(target_m, ctx),
            )
            sp_dmg = calculate_spell_damage(
                comp_attrs.get("matk", 18),
                sp_obj,
                elem_mult,
                defender_attrs=t_attrs,
                armor_type_dt=t_armor.get("type_dt", {}),
                armor_base_dt=t_armor.get("base_dt", 0),
                armor_base_magic_dt=t_armor.get("base_magic_dt", 0),
                caster_level=comp_lvl,
            )
            if tier == "crit_success":
                sp_dmg = int(round(sp_dmg * compute_crit_damage_mult(1.45, comp_attrs)))
            t_hp = int(target_m.get("hp", 100) or 0)
            if sp_dmg > 0:
                exec_m = compute_execute_mult(t_hp, int(target_m.get("max_hp", 100) or 100), comp_attrs)
                if exec_m > 1.0:
                    sp_dmg = int(round(sp_dmg * exec_m))
            if sp_dmg > 0:
                if is_non_lethal_active or target_m.get("requires_non_lethal_subdue"):
                    sp_dmg = min(max(0, t_hp - 1), sp_dmg)
                    if t_hp > 1:
                        sp_dmg = max(1, sp_dmg)
                else:
                    sp_dmg = max(1, sp_dmg)
            actual = apply_damage_to_enemy(target_m, sp_dmg, attacker=comp)
            ctx["total_enemy_damage"] += actual
            combat_log.append(f"✨ **{comp_name}** invoked **{skill['name']}** on **{target_m['name']}**: Dealt **{actual} damage**!")
            rx_sp = (
                apply_elemental_reaction_on_hit(
                    target_m,
                    calc_dtype,
                    actual,
                    target_attrs=t_attrs,
                    weather_applies_wet=wx_wet_a,
                    boss_telegraph_state=boss_telegraph_state,
                    combat_log=combat_log,
                    rng=rng_a,
                    source="ally_reaction",
                    apply_bonus_damage=lambda bd: apply_damage_to_enemy(target_m, bd, attacker=comp),
                    source_attrs=comp_attrs,
                )
                if actual > 0
                else None
            )
            if rx_sp and rx_sp.get("bonus_damage_applied"):
                rx_applied = int(rx_sp.get("applied_bonus_damage", 0) or 0)
                ctx["total_enemy_damage"] += rx_applied
                actual += rx_applied
            if (
                not (rx_sp and rx_sp.get("skip_signature_ailment"))
                and skill.get("status_ailment")
                and target_m.get("hp", 0) > 0
            ):
                _apply_companion_status_with_surge(target_m, str(skill["status_ailment"]), boss_telegraph_state, combat_log, source="ally_spell", source_attrs=comp_attrs)
            if (
                ctx.get("is_anom_combat")
                and comp.get("spirit_court")
                and actual > 0
                and target_m.get("hp", 0) > 0
                and int(target_m.get("max_stability", 0) or 0) > 0
            ):
                sc_elem = normalize_anomalous_attribute(str(comp.get("element") or calc_dtype or "aether"), fallback="aether")
                sc_base_sh = max(1, int(round(15 * float(comp.get("summon_shred_mult", 1.0) or 1.0))))
                sc_w_m = get_seasonal_weather_shred_mult(sc_elem, ctx.get("seasonal_combat_modifiers"), target_is_wet=is_combat_target_wet(target_m, ctx))
                sc_shred = compute_stability_shred(sc_base_sh, sc_elem, "vanguard", sc_elem, target_m, weather_shred_mult=sc_w_m)
                sc_br = apply_stability_and_break(target_m, sc_shred, sc_elem, max(10, int(comp_attrs.get("matk", 18) or 18)), combat_log, non_lethal_mode=is_non_lethal_active)
                if sc_br.get("triggered_break"):
                    target_m["_breached_this_round"] = True
                elif sc_br.get("super_break_damage", 0) > 0:
                    sb_sc = int(sc_br["super_break_damage"])
                    apply_damage_to_enemy(target_m, sb_sc, attacker=comp)
                    ctx["total_enemy_damage"] += sb_sc
            _handle_comp_kill_rewards(t_hp)
            return actual

    tres = calculate_tactical_damage(
        attacker_attrs=comp_attrs,
        defender_attrs=t_attrs,
        weapon_meta=base_weapon,
        armor_meta=t_armor,
        tier=tier,
        attacker_level=comp_lvl,
        defender_max_hp=int(target_m.get("max_hp", 100) or 100),
        seasonal_combat_mods=ctx.get("seasonal_combat_modifiers"),
        target_is_wet=is_combat_target_wet(target_m, ctx),
    )
    dmg = int(tres.get("damage", 0) or 0)
    comp_layered_packets: Optional[List[tuple[str, int, float]]] = None
    if comp_native_elem and coat_elem_active and tier in ("crit_success", "success"):
        canon_c_nat = resolve_canonical_element(comp_native_elem)
        canon_c_coat = resolve_canonical_element(coat_elem_active)
        if canon_c_nat == canon_c_coat:
            if dmg > 0:
                comp_layered_packets = resolve_dual_element_weapon_layering(dmg, comp_native_elem, coat_elem_active)
                dmg = max(1, int(comp_layered_packets[0][1]))
        else:
            coat_w_meta = dict(base_weapon)
            coat_w_meta["damage_types"] = {canon_c_coat: 1.0}
            coat_w_meta["elem_convert_type"] = canon_c_coat
            coat_w_meta["elem_convert_pct"] = 1.0
            coat_tres = calculate_tactical_damage(
                attacker_attrs=comp_attrs,
                defender_attrs=t_attrs,
                weapon_meta=coat_w_meta,
                armor_meta=t_armor,
                tier=tier,
                attacker_level=comp_lvl,
                defender_max_hp=int(target_m.get("max_hp", 100) or 100),
                seasonal_combat_mods=ctx.get("seasonal_combat_modifiers"),
                target_is_wet=is_combat_target_wet(target_m, ctx),
            )
            coat_full_dmg = int(coat_tres.get("damage", 0) or 0)
            p0_c = resolve_dual_element_weapon_layering(dmg, comp_native_elem, coat_elem_active)[0][1] if dmg > 0 else 0
            p1_c = resolve_dual_element_weapon_layering(coat_full_dmg, comp_native_elem, coat_elem_active)[1][1] if coat_full_dmg > 0 else 0
            comp_layered_packets = [(canon_c_nat, p0_c, 1.0), (canon_c_coat, p1_c, 1.0)]
            dmg = max(0, p0_c + p1_c)

    if tier in ("crit_success", "success") and dmg > 0:
        t_hp = int(target_m.get("hp", 100) or 0)
        if is_non_lethal_active or target_m.get("requires_non_lethal_subdue"):
            dmg = min(max(0, t_hp - 1), dmg)
        actual = apply_damage_to_enemy(target_m, dmg, attacker=comp)
        ctx["total_enemy_damage"] += actual
        prefix = "🐾" if comp.get("is_summon") else "🎯"
        combat_log.append(f"{prefix} **{comp_name}** used **{skill['name']}** on **{target_m['name']}**: Dealt **{actual} damage**.")
        in_dtype, in_subtype = resolve_weapon_hit_damage_channel(base_weapon)
        rx_atk: Optional[Dict[str, Any]] = None
        if actual > 0:
            if comp_layered_packets and len(comp_layered_packets) > 1:
                for pkt_elem, pkt_dmg, _ in comp_layered_packets:
                    if pkt_dmg <= 0 or target_m.get("hp", 0) <= 0:
                        continue
                    pkt_rx = apply_elemental_reaction_on_hit(
                        target_m,
                        pkt_elem,
                        pkt_dmg,
                        target_attrs=t_attrs,
                        attack_subtype=in_subtype,
                        weather_applies_wet=wx_wet_a,
                        boss_telegraph_state=boss_telegraph_state,
                        combat_log=combat_log,
                        rng=rng_a,
                        source="ally_reaction",
                        apply_bonus_damage=lambda bd: apply_damage_to_enemy(target_m, bd, attacker=comp),
                        source_attrs=comp_attrs,
                    )
                    if pkt_rx:
                        if rx_atk is None:
                            rx_atk = dict(pkt_rx)
                        else:
                            rx_atk["skip_signature_ailment"] = bool(rx_atk.get("skip_signature_ailment")) or bool(pkt_rx.get("skip_signature_ailment"))
                            if pkt_rx.get("bonus_damage_applied"):
                                rx_atk["bonus_damage_applied"] = True
                                rx_atk["applied_bonus_damage"] = int(rx_atk.get("applied_bonus_damage", 0) or 0) + int(pkt_rx.get("applied_bonus_damage", 0) or 0)
            else:
                rx_atk = apply_elemental_reaction_on_hit(
                    target_m,
                    in_dtype,
                    actual,
                    target_attrs=t_attrs,
                    attack_subtype=in_subtype,
                    weather_applies_wet=wx_wet_a,
                    boss_telegraph_state=boss_telegraph_state,
                    combat_log=combat_log,
                    rng=rng_a,
                    source="ally_reaction",
                    apply_bonus_damage=lambda bd: apply_damage_to_enemy(target_m, bd, attacker=comp),
                    source_attrs=comp_attrs,
                )
        if rx_atk and rx_atk.get("bonus_damage_applied"):
            rx_applied_atk = int(rx_atk.get("applied_bonus_damage", 0) or 0)
            ctx["total_enemy_damage"] += rx_applied_atk
            actual += rx_applied_atk
        if (
            not (rx_atk and rx_atk.get("skip_signature_ailment"))
            and skill.get("status_ailment")
            and target_m.get("hp", 0) > 0
            and "taunted" not in str(skill["status_ailment"]).lower()
        ):
            _apply_companion_status_with_surge(target_m, str(skill["status_ailment"]), boss_telegraph_state, combat_log, source="ally_skill", source_attrs=comp_attrs)
        if (
            not (rx_atk and rx_atk.get("skip_signature_ailment"))
            and coat_elem_active
            and not skill.get("spell_id")
            and isinstance(active_coat, dict)
            and target_m.get("hp", 0) > 0
        ):
            coat_proc_ch = float(active_coat.get("proc_chance", 0.0) or 0.0)
            if coat_proc_ch > 0.0 and _rng.random() < coat_proc_ch:
                coat_canon_elem = resolve_canonical_element(coat_elem_active)
                sig_coat_status = ELEMENT_SIGNATURE_AILMENTS.get(coat_canon_elem)
                if sig_coat_status:
                    _apply_companion_status_with_surge(
                        target_m,
                        f"{sig_coat_status} [2 turns]",
                        boss_telegraph_state,
                        combat_log,
                        source="weapon_coating_proc",
                        source_attrs=comp_attrs,
                        target_attrs=t_attrs,
                        rng=rng_a,
                    )
        if (
            ctx.get("is_anom_combat")
            and comp.get("spirit_court")
            and actual > 0
            and target_m.get("hp", 0) > 0
            and int(target_m.get("max_stability", 0) or 0) > 0
        ):
            sc_elem = normalize_anomalous_attribute(str(comp.get("element") or in_dtype or "aether"), fallback="aether")
            sc_base_sh = max(1, int(round(15 * float(comp.get("summon_shred_mult", 1.0) or 1.0))))
            sc_w_m = get_seasonal_weather_shred_mult(sc_elem, ctx.get("seasonal_combat_modifiers"), target_is_wet=is_combat_target_wet(target_m, ctx))
            sc_shred = compute_stability_shred(sc_base_sh, sc_elem, "vanguard", sc_elem, target_m, weather_shred_mult=sc_w_m)
            sc_br = apply_stability_and_break(target_m, sc_shred, sc_elem, max(10, int(comp_attrs.get("atk", 15) or 15)), combat_log, non_lethal_mode=is_non_lethal_active)
            if sc_br.get("triggered_break"):
                target_m["_breached_this_round"] = True
            elif sc_br.get("super_break_damage", 0) > 0:
                sb_sc = int(sc_br["super_break_damage"])
                apply_damage_to_enemy(target_m, sb_sc, attacker=comp)
                ctx["total_enemy_damage"] += sb_sc
        _handle_comp_kill_rewards(t_hp)
        return actual

    combat_log.append(f"🎯 **{comp_name}** used **{skill['name']}** on **{target_m['name']}**: Attack deflected by {target_m['name']}.")
    return 0


def _resolve_single_construct_step(ctx: Dict[str, Any], c_unit: Dict[str, Any]) -> Dict[str, Any]:
    enemies = ctx["enemies"]
    combat_log = ctx["combat_log"]
    companion_actions = ctx["companion_actions"]
    apply_damage_to_enemy = ctx["apply_damage_to_enemy"]
    windup = c_unit.get("queued_windup")
    if not windup:
        return {"actor": c_unit.get("name", "Construct"), "acted": False}
    if windup.get("_queued_this_round"):
        windup.pop("_queued_this_round", None)
        combat_log.append(f"⚙️ **{c_unit['name']}** charges **{windup['name']}** for next turn!")
        return {"actor": c_unit.get("name", "Construct"), "acted": True}
    engageable_c = [
        e for e in enemies
        if e.get("hp", 0) > 0 and not (
            e.get("requires_non_lethal_subdue") and (
                e.get("is_breached")
                or e.get("hp", 100) <= 1
                or (e.get("hp", 100) / max(1, e.get("max_hp", 100))) <= float(e.get("subdue_threshold_pct") or 0.35)
            )
        )
    ]
    c_unit["queued_windup"] = None
    if engageable_c:
        t_foe = engageable_c[0]
        w_dmg = int(windup.get("damage", 16))
        apply_damage_to_enemy(t_foe, w_dmg, attacker=c_unit)
        ctx["total_enemy_damage"] += w_dmg
        if t_foe.get("hp", 0) > 0 and int(t_foe.get("max_stability", 0) or 0) > 0:
            c_attr = str(windup.get("attr") or "aether")
            c_w_mult = get_seasonal_weather_shred_mult(
                c_attr,
                ctx.get("seasonal_combat_modifiers"),
                target_is_wet=is_combat_target_wet(t_foe, ctx),
            )
            c_shred = compute_stability_shred(15, c_attr, "vanguard", c_attr, t_foe, weather_shred_mult=c_w_mult)
            c_br = apply_stability_and_break(t_foe, c_shred, c_attr, w_dmg, combat_log)
            if c_br.get("triggered_break"):
                t_foe["_breached_this_round"] = True
            elif c_br.get("super_break_damage", 0) > 0:
                sb = int(c_br["super_break_damage"])
                apply_damage_to_enemy(t_foe, sb, attacker=c_unit)
                ctx["total_enemy_damage"] += sb
        combat_log.append(
            f"🤖 **{c_unit['name']}** executed queued **{windup['name']}** on **{t_foe['name']}**: Dealt **{w_dmg} damage**!"
        )
        companion_actions.append({"actor": c_unit.get("name", "Construct"), "skill_id": "windup", "skill_name": windup["name"], "target": t_foe.get("name")})
        ctx.setdefault("_step_hits", []).append(
            {
                "attacker": c_unit,
                "target": t_foe,
                "result": {"hit": True, "damage": w_dmg, "is_weapon_attack": True, "skip_stability_shred": True},
                "pips_already_updated": True,
            }
        )
    return {"actor": c_unit.get("name", "Construct"), "acted": True}


def _is_protected_capture_target(e_obj: Mapping[str, Any]) -> bool:
    if not e_obj.get("requires_non_lethal_subdue"):
        return False
    if e_obj.get("is_breached") or int(e_obj.get("hp", 100) or 0) <= 1:
        return True
    sub_pct = float(e_obj.get("subdue_threshold_pct") or 0.35)
    return (int(e_obj.get("hp", 100) or 0) / max(1, int(e_obj.get("max_hp", 100) or 100))) <= sub_pct


def _classify_civilian_weapon_channel(weapon_meta: Mapping[str, Any]) -> tuple[bool, bool, str, float]:
    """Return `(is_non_mundane, has_elem_portion, primary_channel, elem_convert_pct)` for Civilian Unawakened rules."""
    all_types = list(weapon_meta.get("attack_types") or ())
    active_type = all_types[0] if all_types else None
    profiles = weapon_meta.get("attack_profiles") or {}
    profile = profiles.get(active_type) if isinstance(profiles, Mapping) and active_type else None
    if isinstance(profile, Mapping) and profile.get("damage_type"):
        chosen_dmg_type = str(profile["damage_type"]).strip().lower()
    else:
        dmg_types = weapon_meta.get("damage_types")
        if isinstance(dmg_types, Mapping) and dmg_types:
            chosen_dmg_type = str(next(iter(dmg_types.keys()))).strip().lower()
        else:
            chosen_dmg_type = "physical"

    convert_type, convert_pct = _resolve_weapon_elem_convert(weapon_meta, chosen_dmg_type)
    primary_is_elem = is_elemental_type(chosen_dmg_type)
    conv_is_elem = bool(convert_type and convert_pct > 0.0 and is_elemental_type(convert_type))
    anom_elem = str(weapon_meta.get("anomalous_element") or "").strip().lower()
    explicit_infused = bool(
        weapon_meta.get("mana_infused")
        or weapon_meta.get("is_mana_infused")
        or weapon_meta.get("is_anomalous_weapon")
        or weapon_meta.get("is_elemental_flask")
    )
    has_elem_portion = primary_is_elem or conv_is_elem
    if primary_is_elem:
        eff_conv_pct = 1.0
    elif conv_is_elem:
        eff_conv_pct = min(1.0, max(0.0, float(convert_pct)))
    else:
        eff_conv_pct = 0.0
    is_non_mundane = (
        primary_is_elem
        or (conv_is_elem and eff_conv_pct >= 1.0)
        or explicit_infused
        or anom_elem not in ("", "physical", "ballistic", "none")
    )
    primary_channel = convert_type if conv_is_elem else chosen_dmg_type
    return is_non_mundane, has_elem_portion, primary_channel, eff_conv_pct


def _extract_equipped_items_list(comp: Mapping[str, Any]) -> Optional[List[Dict[str, Any]]]:
    raw_eq = comp.get("equipped_items") if comp.get("equipped_items") is not None else comp.get("equipped")
    if isinstance(raw_eq, Mapping):
        items = [dict(i) for i in raw_eq.values() if isinstance(i, Mapping)]
        return items or None
    if isinstance(raw_eq, (list, tuple)):
        items = [dict(i) for i in raw_eq if isinstance(i, Mapping)]
        return items or None
    return None


def resolve_civilian_unawakened_turn(
    comp: Dict[str, Any],
    living_enemies: List[Dict[str, Any]],
    living_allies: List[Dict[str, Any]],
    apply_damage_fn: Any,
    combat_log: List[str],
    *,
    scen_cbt: str = "anomalous_incursions",
    is_non_lethal_active: bool = False,
    seasonal_combat_mods: Optional[Mapping[str, Any]] = None,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    """Unified v5.0 channel-aware Unawakened combat resolution for Civilian allies."""
    from mechanics.characters.rosters.anomalous_npc_tags import (
        is_supernatural_anomalous_entity,
        resolve_civilian_weapon_profile,
    )
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    if not living_enemies:
        return {"acted": False, "damage": 0}

    r = rng if rng is not None else random
    comp_name = str(comp.get("name") or "Ally")
    engageable_enemies = [
        e for e in living_enemies if int(e.get("hp", 0) or 0) > 0 and not _is_protected_capture_target(e)
    ]
    if not engageable_enemies:
        held_name = living_enemies[0].get("name", "the specimen")
        combat_log.append(
            f"🛡️ **{comp_name}** (*Civilian*) holds fire so the containment team can subdue **{held_name}** alive!"
        )
        return {"acted": True, "damage": 0, "held_fire": True, "skill_name": "Hold Fire"}

    target_m = r.choice(engageable_enemies)
    role_txt = str(comp.get("role") or "")
    weapon_src = comp.get("weapon_profile")
    weapon = dict(weapon_src) if isinstance(weapon_src, Mapping) else resolve_civilian_weapon_profile(role_txt, seed_str=comp_name)
    w_name = str(weapon.get("name") or "Improvised Object")
    is_non_mundane, has_elem_portion, primary_channel, eff_conv_pct = _classify_civilian_weapon_channel(weapon)
    is_incorp = is_incorporeal_combatant(target_m)

    if is_incorp and not has_elem_portion:
        target_m["spotter_marked"] = True
        spot_eff = "Spotter Cover [+5% EVA] [1 turn]"
        for ally in living_allies:
            if isinstance(ally, dict) and int(ally.get("hp", 0) or 0) > 0:
                effs = ally.setdefault("status_effects", [])
                if isinstance(effs, list) and spot_eff not in effs:
                    effs.append(spot_eff)
        combat_log.append(
            f"🔦 **{comp_name}** (*Civilian — {w_name}*) cannot harm non-corporeal **{target_m['name']}** "
            f"with mundane weapons (0 dmg) — instead provides a **Tactical Spotter & Cover Assist** "
            f"(**+5% EVA** & **+1 containment bonus**)!"
        )
        return {"acted": True, "damage": 0, "spotter_assist": True, "skill_name": "Spotter Assist", "target": target_m.get("name")}

    comp_lvl = max(1, int(comp.get("level") or comp.get("intrinsic_level") or 1))
    eq_items = _extract_equipped_items_list(comp)
    comp_attrs = calculate_combat_attributes(
        comp,
        eq_items,
        scenario=scen_cbt,
        allow_non_combat=True,
        actor_role="companion",
    )
    if not eq_items:
        w_atk_bonus = int(weapon.get("atk_bonus", 0) or 0)
        w_matk_bonus = int(weapon.get("matk_bonus", 0) or 0)
        if w_atk_bonus:
            comp_attrs["atk"] = max(1, int(comp_attrs.get("atk", 22) or 22) + w_atk_bonus)
        if w_matk_bonus:
            comp_attrs["matk"] = max(1, int(comp_attrs.get("matk", 22) or 22) + w_matk_bonus)

    party_aura = resolve_party_command_aura(living_allies, scenario=scen_cbt)
    if float(party_aura.get("atk_mult_bonus", 0.0) or 0.0) > 0.0:
        comp_attrs["atk"] = max(1, int(round(comp_attrs.get("atk", 15) * (1.0 + float(party_aura["atk_mult_bonus"])))))
        comp_attrs["matk"] = max(1, int(round(comp_attrs.get("matk", 15) * (1.0 + float(party_aura["matk_mult_bonus"])))))
    if int(party_aura.get("acc_bonus", 0) or 0) > 0:
        comp_attrs["acc"] = int(comp_attrs.get("acc", 66)) + int(party_aura["acc_bonus"])
        comp_attrs["macc"] = int(comp_attrs.get("macc", 66)) + int(party_aura["macc_bonus"])
    c_mods = get_status_stat_modifiers(comp)
    if c_mods.get("damage_dealt_mult", 1.0) != 1.0:
        d_m = float(c_mods["damage_dealt_mult"])
        comp_attrs["atk"] = max(1, int(round(comp_attrs.get("atk", 15) * d_m)))
        comp_attrs["matk"] = max(1, int(round(comp_attrs.get("matk", 15) * d_m)))

    t_arch = str(target_m.get("archetype") or "Brute")
    t_armor = dict(target_m.get("armor_profile") or get_enemy_armor_profile(t_arch))
    t_attrs = calculate_combat_attributes(target_m, actor_role="enemy")
    hydrate_enemy_dt_attrs(t_attrs, t_armor)
    t_attrs.update({
        "weaknesses": target_m.get("weaknesses", []),
        "resistances": target_m.get("resistances", []),
        "immunities": target_m.get("immunities", []),
        "physicality": "non_corporeal" if is_incorp else "corporeal",
    })

    eff_c_acc = float(comp_attrs.get("acc", 66)) * float(c_mods.get("accuracy_mult", 1.0))
    hit_chance = compute_hit_chance(
        eff_c_acc,
        float(t_attrs.get("eva", 11)),
        status_acc_bonus=float(c_mods.get("accuracy_bonus", 0.0)),
    )
    crit_chance = compute_crit_chance(
        get_combatant_stat(comp, "LUK", default=3),
        weapon_crit_bonus=float(weapon.get("crit_bonus", 0.0)),
        status_crit_bonus=float(c_mods.get("crit_flat", 0.0)),
    )
    roll_res = resolve_attack_roll(hit_chance, crit_chance, rng=r)
    tier = str(roll_res["tier"])
    if tier not in ("crit_success", "success"):
        combat_log.append(
            f"💨 **{comp_name}** (*Civilian — {w_name}*) swung at **{target_m['name']}**, but failed to connect."
        )
        return {"acted": True, "damage": 0, "hit": False, "skill_name": w_name, "target": target_m.get("name")}

    tres = calculate_tactical_damage(
        attacker_attrs=comp_attrs,
        defender_attrs=t_attrs,
        weapon_meta=weapon,
        armor_meta=t_armor,
        tier=tier,
        attacker_level=comp_lvl,
        defender_max_hp=int(target_m.get("max_hp", 100) or 100),
        seasonal_combat_mods=seasonal_combat_mods,
        target_is_wet=bool(target_m.get("is_wet")),
    )
    dmg = int(tres.get("damage", 0) or 0)
    t_hp = int(target_m.get("hp", 100) or 0)
    is_anom_target = is_supernatural_anomalous_entity(target_m)
    is_partial_elem_corp = bool(
        is_anom_target and not is_non_mundane and not is_incorp and 0.0 < eff_conv_pct < 1.0
    )
    is_pure_mundane_corp = bool(
        is_anom_target and not is_non_mundane and not is_incorp and eff_conv_pct <= 0.0
    )
    is_incorp_elem_surviving = bool(is_incorp and has_elem_portion)

    if dmg > 0 and is_partial_elem_corp:
        # Halve only the mundane share; the converted elemental share deals full damage.
        civ_dmg_mult = (1.0 - eff_conv_pct) * 0.50 + eff_conv_pct
        civ_dmg = max(1, int(round(dmg * civ_dmg_mult)))
    elif dmg > 0 and is_pure_mundane_corp:
        civ_dmg = max(1, int(round(dmg * 0.50)))
    elif dmg > 0:
        civ_dmg = max(1, dmg)
    else:
        civ_dmg = 0

    if civ_dmg > 0:
        if is_non_lethal_active or target_m.get("requires_non_lethal_subdue"):
            civ_dmg = min(max(0, t_hp - 1), civ_dmg)
        civ_dmg = min(t_hp, civ_dmg)

    ret = apply_damage_fn(target_m, civ_dmg)
    actual = int(ret) if isinstance(ret, int) else civ_dmg

    if is_pure_mundane_corp:
        combat_log.append(
            f"🔫 **{comp_name}** (*Civilian — {w_name}*) struck **{target_m['name']}**: "
            f"Dealt **{actual} chip damage** *(Unawakened: mundane weapon -50% vs. anomaly)*."
        )
    elif is_partial_elem_corp:
        combat_log.append(
            f"🔫 **{comp_name}** (*Civilian — {w_name}*) struck **{target_m['name']}** "
            f"({primary_channel.title()} partial): Dealt **{actual} chip damage** "
            f"*(Unawakened: mundane share -50% vs. anomaly)*."
        )
    elif is_anom_target and (is_non_mundane or is_incorp_elem_surviving):
        combat_log.append(
            f"✨ **{comp_name}** (*Civilian — {w_name}*) struck **{target_m['name']}** "
            f"({primary_channel.title()} channel): Dealt **{actual} damage**."
        )
    else:
        combat_log.append(
            f"🔫 **{comp_name}** (*Civilian — {w_name}*) attacked **{target_m['name']}**: Dealt **{actual} damage**."
        )
    return {"acted": True, "damage": actual, "hit": True, "skill_name": w_name, "target": target_m.get("name")}


def resolve_ally_step(ctx: Dict[str, Any], comp: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one single companion, summon, or autonomous construct step."""
    enemies = ctx["enemies"]
    living_allies = ctx["living_allies"]
    is_anom_combat = ctx["is_anom_combat"]
    is_non_lethal_active = ctx["is_non_lethal_active"]
    scen_cbt = ctx["scen_cbt"]
    current_npcs = ctx["current_npcs"]
    active_party_npcs = ctx["active_party_npcs"]
    party = ctx["party"]
    combat_log = ctx["combat_log"]
    player_chars = ctx["player_chars"]
    player_heal_by_name = ctx["player_heal_by_name"]
    threat_matrix = ctx["threat_matrix"]
    sticky_taunts = ctx["sticky_taunts"]
    companion_actions = ctx["companion_actions"]
    apply_damage_to_enemy = ctx["apply_damage_to_enemy"]

    if not isinstance(comp, dict) or int(comp.get("hp", 0) or 0) <= 0:
        return {"acted": False}

    if is_anom_combat and comp.get("is_autonomous_construct"):
        return _resolve_single_construct_step(ctx, comp)

    player_user_ids = {p.get("user_id") for p in player_chars if isinstance(p, dict) and p.get("user_id") is not None}
    player_names = {str(p.get("name") or "").strip().lower() for p in player_chars if isinstance(p, dict)}

    living_enemies = [m for m in enemies if m.get("hp", 0) > 0]
    if not living_enemies:
        return {"acted": False}

    if is_anom_combat and not comp.get("is_summon") and (
        comp.get("anomalous_npc_tag") in ("special_agent", "civilian", "folklore_villager")
        or comp.get("is_folklore_villager")
    ):
        c_tag_low = str(comp.get("anomalous_npc_tag") or "").strip().lower()
        if c_tag_low == "civilian" and not comp.get("is_folklore_villager"):
            civ_res = resolve_civilian_unawakened_turn(
                comp=comp,
                living_enemies=living_enemies,
                living_allies=living_allies,
                apply_damage_fn=apply_damage_to_enemy,
                combat_log=combat_log,
                scen_cbt=scen_cbt,
                is_non_lethal_active=is_non_lethal_active,
                seasonal_combat_mods=ctx.get("seasonal_combat_modifiers"),
                rng=ctx.get("rng"),
            )
            civ_dealt = int(civ_res.get("damage", 0) or 0)
            ctx["total_enemy_damage"] = int(ctx.get("total_enemy_damage", 0) or 0) + civ_dealt
            companion_actions.append({
                "actor": comp.get("name", "Ally"),
                "skill_id": "civilian_unawakened_action",
                "skill_name": str(civ_res.get("skill_name") or "Civilian Strike"),
                "damage": civ_dealt,
            })
            _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
            return {"actor": comp.get("name", "Ally"), "acted": True, "damage": civ_dealt}
        from mechanics.characters.rosters.anomalous_npc_tags import resolve_anomalous_ally_combat_action
        resolve_anomalous_ally_combat_action(
            comp=comp,
            living_enemies=living_enemies,
            living_allies=living_allies,
            current_npcs=current_npcs,
            apply_damage_fn=apply_damage_to_enemy,
            combat_log=combat_log,
            rng=ctx.get("rng"),
        )
        companion_actions.append({"actor": comp.get("name", "Ally"), "skill_id": "anomalous_tag_action", "skill_name": "Anomalous Support"})
        _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
        return {"actor": comp.get("name", "Ally"), "acted": True}

    comp_name = comp.get("name", "Companion")
    comp_arch = comp.get("archetype", "Companion")
    comp_lvl = max(1, int(comp.get("level", 1) or 1))
    anom_tag = str(comp.get("anomalous_npc_tag") or "").strip().lower()
    is_civilian = anom_tag == "civilian"

    if not comp.get("is_summon") and ("max_hp" not in comp or int(comp.get("max_hp") or 0) <= 25):
        old_max = int(comp.get("max_hp") or 0)
        old_hp = comp.get("hp")
        new_max_hp, new_max_mp = compute_companion_vitals(comp_lvl, comp.get("stats") or {}, is_civilian=is_civilian)
        comp["max_hp"] = new_max_hp
        comp["max_mp"] = new_max_mp
        if old_hp is None or (0 < old_max <= 25 and int(old_hp) >= old_max):
            comp["hp"] = new_max_hp
        else:
            comp["hp"] = min(new_max_hp, int(old_hp))
        if comp.get("mp") is None or (0 < old_max <= 25):
            comp["mp"] = new_max_mp
        else:
            comp["mp"] = min(new_max_mp, int(comp["mp"]))

    if "max_mp" not in comp:
        comp["max_mp"] = 0 if is_civilian else 20
    if "mp" not in comp:
        comp["mp"] = comp["max_mp"]

    tick_combatant_cooldowns(comp)
    loadout = ensure_combatant_loadout(comp, scenario_key=scen_cbt)
    cds = comp.setdefault("skill_cooldowns", {})
    slots = {int(s.get("slot", i + 1)): s for i, s in enumerate(loadout) if isinstance(s, dict)}
    slot1: Dict[str, Any] = slots.get(1) or {"id": "weapon_strike", "slot": 1, "name": "Weapon Strike", "category": "attack", "mana_cost": 0, "cooldown": 0, "damage_mult": 1.0}
    slot2: Optional[Dict[str, Any]] = slots.get(2)
    slot3: Optional[Dict[str, Any]] = slots.get(3)

    comp_mp = int(comp.get("mp", 0) or 0)
    comp_stats = comp.get("stats", {})
    trait_profile = _resolve_ally_trait_profile(ctx, comp)
    triage_threshold = float(trait_profile.get("triage_threshold", 0.30) or 0.30)
    peel_threshold = float(trait_profile.get("peel_threshold", 0.40) or 0.40)
    prefers_peel_guard = bool(trait_profile.get("prefers_peel_guard"))
    prefers_triage_cleanse = bool(trait_profile.get("prefers_triage_cleanse"))
    prefers_debuffed_low_dt = bool(trait_profile.get("prefers_debuffed_low_dt"))
    prefers_burst = bool(trait_profile.get("prefers_burst"))

    # Priority 1: Emergency Triage Heal (ally <= 30% HP; Healer/Support auto-Snap < 35% HP; Empathetic raises to 55%)
    is_healer_role = str(comp_arch or "").strip().lower() in ("healer", "support", "medic", "cleric", "sage")
    eff_triage_threshold = max(triage_threshold, 0.35) if is_healer_role else triage_threshold
    emergency_below_35 = [
        a for a in living_allies
        if a.get("hp", 0) > 0 and (float(a.get("hp", 100)) / max(1.0, float(a.get("max_hp", 100)))) < 0.35
    ]
    critically_wounded = [
        a for a in living_allies
        if a.get("hp", 0) > 0 and (float(a.get("hp", 100)) / max(1.0, float(a.get("max_hp", 100)))) <= eff_triage_threshold
    ]
    debuffed_allies = (
        [a for a in living_allies if a.get("hp", 0) > 0 and _ally_has_cleanseable_debuff(a)]
        if prefers_triage_cleanse
        else []
    )
    use_snap_heal = bool(is_healer_role and emergency_below_35)
    heal_skill: Optional[Dict[str, Any]] = None
    if critically_wounded or debuffed_allies:
        def _heal_mp_cost(s: Mapping[str, Any]) -> int:
            raw_c = int(s.get("mana_cost", 0) or 0)
            if use_snap_heal and raw_c > 0:
                return max(1, int(round(raw_c * float(CAST_MODES["snap"]["mp_mult"]))))
            return raw_c

        def _skill_usable_heal(s: Optional[Dict[str, Any]]) -> bool:
            return bool(
                s
                and int(cds.get(s["id"], 0) or 0) <= 0
                and comp_mp >= _heal_mp_cost(s)
                and int(s.get("heal_amount", 0) or 0) > 0
            )

        def _skill_usable_cleanse(s: Optional[Dict[str, Any]]) -> bool:
            return bool(
                s
                and int(cds.get(s["id"], 0) or 0) <= 0
                and comp_mp >= _heal_mp_cost(s)
                and _skill_can_cleanse(s)
            )

        if debuffed_allies and _skill_usable_cleanse(slot3):
            heal_skill = slot3
        elif debuffed_allies and _skill_usable_cleanse(slot2):
            heal_skill = slot2
        elif _skill_usable_heal(slot3):
            heal_skill = slot3
        elif _skill_usable_heal(slot2):
            heal_skill = slot2
        elif critically_wounded and (is_healer_role or comp_arch == "Caster" or comp_stats.get("INT", 3) >= 5):
            snap_aid_cost = max(1, int(round(6 * float(CAST_MODES["snap"]["mp_mult"])))) if use_snap_heal else 6
            if comp_mp >= snap_aid_cost:
                heal_skill = {"id": "emergency_aid", "name": "Restorative Aid", "mana_cost": 6, "cooldown": 0, "heal_amount": comp_lvl * 6 + 15}

    if (critically_wounded or (debuffed_allies and _skill_can_cleanse(heal_skill))) and heal_skill:
        if _skill_can_cleanse(heal_skill) and debuffed_allies:
            wounded_and_debuffed = [a for a in debuffed_allies if a in critically_wounded]
            triage_pool = wounded_and_debuffed if wounded_and_debuffed else debuffed_allies
        else:
            triage_pool = critically_wounded if critically_wounded else debuffed_allies
        heal_target = min(triage_pool, key=lambda a: float(a.get("hp", 100)) / max(1.0, float(a.get("max_hp", 100))))
        raw_heal_cost = int(heal_skill.get("mana_cost", 0) or 0)
        heal_cast_mode = "snap" if use_snap_heal else "standard"
        heal_cost = (
            max(1, int(round(raw_heal_cost * float(CAST_MODES["snap"]["mp_mult"]))))
            if (use_snap_heal and raw_heal_cost > 0)
            else raw_heal_cost
        )
        t_name = str(heal_target.get("name") or "Ally")
        t_hp = int(heal_target.get("hp", 100) or 0)
        caps = (ctx.get("effective_caps_by_name") or {}).get(t_name)
        t_max = int(caps[0]) if caps is not None else max(1, int(heal_target.get("max_hp", 100) or 100))
        comp_heal_attrs = calculate_combat_attributes(comp, scenario=scen_cbt, allow_non_combat=True)
        h_sp_id = heal_skill.get("spell_id")
        h_sp_obj = get_spell(str(h_sp_id)) if h_sp_id else None
        if isinstance(h_sp_obj, Mapping) and ("heal_amount" in h_sp_obj or int(heal_skill.get("heal_amount", 0) or 0) > 0):
            merged_h_sp = dict(h_sp_obj)
            if int(heal_skill.get("heal_amount", 0) or 0) > 0:
                merged_h_sp["heal_amount"] = max(int(merged_h_sp.get("heal_amount", 0) or 0), int(heal_skill["heal_amount"]))
            heal_amt = compute_hybrid_spell_heal(merged_h_sp, t_max, float(comp_heal_attrs.get("matk", 18) or 18))
        else:
            heal_amt = int(heal_skill.get("heal_amount") or ((comp_lvl * 6 + 15) if not _skill_can_cleanse(heal_skill) else 0))
        if heal_amt > 0 and heal_cast_mode == "snap":
            heal_amt = max(1, int(round(heal_amt * float(CAST_MODES["snap"]["heal_mult"]))))
        comp["mp"] = max(0, comp_mp - heal_cost)
        if int(heal_skill.get("cooldown", 0) or 0) > 0:
            cds[str(heal_skill["id"])] = int(heal_skill["cooldown"])
        actual_healed = 0
        if heal_amt > 0:
            heal_target["hp"] = min(t_max, t_hp + heal_amt)
            actual_healed = heal_target["hp"] - t_hp
            if t_name in player_heal_by_name:
                player_heal_by_name[t_name] += actual_healed
        cleansed_note = ""
        if _skill_can_cleanse(heal_skill) and _ally_has_cleanseable_debuff(heal_target):
            heal_target["status_effects"] = [
                eff for eff in (heal_target.get("status_effects") or [])
                if not any(tok in normalize_status_effect(eff)["name"].lower() for tok in _NEGATIVE_CLEANSE_TOKENS)
            ]
            cleansed_note = " and cleansed negative conditions"
        snap_note = " *(Snap Cast!)*" if heal_cast_mode == "snap" else ""
        combat_log.append(f"✨ **{comp_name}** channeled **{heal_skill['name']}** into **{t_name}**: Restored **+{actual_healed} HP**{cleansed_note}!{snap_note}")
        if actual_healed > 0:
            all_eids = [str(e.get("id") or e.get("name")) for e in living_enemies if e.get("hp", 0) > 0]
            update_threat_on_action(
                threat_matrix, str(comp_name), "heal", [], all_eids,
                effective_healing=actual_healed, sticky_taunts=sticky_taunts,
            )
        companion_actions.append({"actor": comp_name, "skill_id": str(heal_skill["id"]), "skill_name": str(heal_skill["name"]), "target": t_name, "heal": actual_healed, "cast_mode": heal_cast_mode})
        _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
        return {"actor": comp_name, "acted": True, "heal": actual_healed, "cast_mode": heal_cast_mode, "cooldowns_ticked": True}

    target_m = _pick_safe_target(living_enemies, is_non_lethal_active, trait_profile=trait_profile)

    # Priority 2: Smart Emergency Peel Only (Guardian/Vanguard/Tank; Protective peels any injured ally <70% HP)
    if slot2 and slot2.get("id") == "intercept_taunt" and int(cds.get("intercept_taunt", 0) or 0) <= 0:
        has_stalker_foe = any(
            any(tok in str(e.get("archetype") or "").lower() for tok in ("stalker", "assassin"))
            for e in living_enemies
        )
        needs_peel = False
        comp_name_low = str(comp_name or "").strip().lower()
        for ally in living_allies:
            a_name_low = str(ally.get("name") or "").strip().lower()
            if ally is comp or (comp_name_low and a_name_low == comp_name_low):
                continue
            a_hp = int(ally.get("hp", 0) or 0)
            a_max = max(1, int(ally.get("max_hp", 1) or 1))
            if a_hp <= 0:
                continue
            ratio = a_hp / float(a_max)
            a_arch_low = f"{ally.get('archetype', '')} {ally.get('combat_archetype', '')}".lower()
            is_vip = (a_name_low in player_names) or any(h in a_arch_low for h in ("healer", "medic", "cleric", "support", "caster"))
            if prefers_peel_guard and ratio < peel_threshold:
                needs_peel = True
                break
            if (is_vip and ratio < 0.40) or (has_stalker_foe and ratio < 0.25):
                needs_peel = True
                break

        if needs_peel:
            cds["intercept_taunt"] = int(slot2.get("cooldown", 3) or 3)
            if slot2.get("self_status"):
                apply_status_effect(comp, str(slot2["self_status"]), source="intercept_taunt")
            peel_dmg = _execute_companion_tactical_attack(ctx, comp, slot2, target_m, scen_cbt)
            target_eid = str(target_m.get("id") or target_m.get("name"))
            all_eids = [str(e.get("id") or e.get("name")) for e in living_enemies if e.get("hp", 0) > 0]
            update_threat_on_action(
                threat_matrix, str(comp_name), "taunt", [target_eid], all_eids,
                damage_dealt=peel_dmg, is_taunt=True, sticky_taunts=sticky_taunts,
            )
            combat_log.append(f"🛡️ **{comp_name}** intercepted the assault with **Intercept Taunt**, drawing **{target_m['name']}** away from wounded allies!")
            companion_actions.append({"actor": comp_name, "skill_id": "intercept_taunt", "skill_name": slot2["name"], "target": target_m.get("name"), "damage": peel_dmg})
            _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
            if peel_dmg > 0:
                ctx.setdefault("_step_hits", []).append({"attacker": comp, "target": target_m, "result": {"hit": True, "damage": peel_dmg, "skip_stability_shred": True}})
            return {"actor": comp_name, "acted": True, "damage": peel_dmg, "cooldowns_ticked": True}

    # Trait AI bonus priority: Cunning/Strategic prioritizes debuffing an un-debuffed foe with Slot 2 before raw Slot 3
    if (
        prefers_debuffed_low_dt
        and slot2
        and slot2.get("status_ailment")
        and slot2.get("id") not in ("intercept_taunt", "field_triage", "take_cover")
        and int(cds.get(slot2["id"], 0) or 0) <= 0
        and not _enemy_is_debuffed_or_exposed(target_m)
    ):
        s2_id = str(slot2["id"])
        cds[s2_id] = int(slot2.get("cooldown", 2) or 2)
        s2_dmg = _execute_companion_tactical_attack(ctx, comp, slot2, target_m, scen_cbt)
        companion_actions.append({"actor": comp_name, "skill_id": s2_id, "skill_name": slot2["name"], "target": target_m.get("name"), "damage": s2_dmg})
        _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
        if s2_dmg > 0:
            ctx.setdefault("_step_hits", []).append({"attacker": comp, "target": target_m, "result": {"hit": True, "damage": s2_dmg, "skip_stability_shred": True}})
        return {"actor": comp_name, "acted": True, "damage": s2_dmg, "cooldowns_ticked": True}

    # Priority 3: Slot 3 Genre Skill / SPELL_REGISTRY
    if slot3 and int(cds.get(slot3["id"], 0) or 0) <= 0 and comp_mp >= int(slot3.get("mana_cost", 0) or 0):
        s3_cost = int(slot3.get("mana_cost", 0) or 0)
        subdue_safe = not (
            slot3.get("target_type") in ("single_enemy", "all_enemies")
            and target_m.get("requires_non_lethal_subdue")
            and (target_m.get("hp", 100) / max(1, target_m.get("max_hp", 100))) <= float(target_m.get("subdue_threshold_pct") or 0.35)
        )
        if slot3.get("category") == "support" and not (prefers_burst and not prefers_peel_guard and not prefers_triage_cleanse):
            comp["mp"] = max(0, comp_mp - s3_cost)
            cds[str(slot3["id"])] = int(slot3.get("cooldown", 2) or 2)
            s3_comp_attrs = calculate_combat_attributes(comp, scenario=scen_cbt, allow_non_combat=True)
            buff_target = next((a for a in living_allies if str(a.get("name") or "").strip().lower() in player_names and a.get("hp", 0) > 0), comp)
            if slot3.get("status_ailment"):
                apply_status_effect(buff_target, f"{slot3['status_ailment']} [2 turns]", source="ally_support", source_attrs=s3_comp_attrs)
            s3_heal_amt = 0
            if int(slot3.get("heal_amount", 0) or 0) > 0 or slot3.get("spell_id"):
                s3_sp = get_spell(str(slot3["spell_id"])) if slot3.get("spell_id") else None
                if isinstance(s3_sp, Mapping) and ("heal_amount" in s3_sp or int(slot3.get("heal_amount", 0) or 0) > 0):
                    merged_s3 = dict(s3_sp)
                    if int(slot3.get("heal_amount", 0) or 0) > 0:
                        merged_s3["heal_amount"] = max(int(merged_s3.get("heal_amount", 0) or 0), int(slot3["heal_amount"]))
                    b_name = str(buff_target.get("name") or "Ally")
                    b_caps = (ctx.get("effective_caps_by_name") or {}).get(b_name)
                    b_max = int(b_caps[0]) if b_caps is not None else max(1, int(buff_target.get("max_hp", 100) or 100))
                    s3_heal_amt = compute_hybrid_spell_heal(merged_s3, b_max, float(s3_comp_attrs.get("matk", 18) or 18))
                    old_bh = int(buff_target.get("hp", 0) or 0)
                    buff_target["hp"] = min(b_max, old_bh + s3_heal_amt)
                    gained_bh = max(0, buff_target["hp"] - old_bh)
                    if b_name in player_heal_by_name:
                        player_heal_by_name[b_name] += gained_bh
            combat_log.append(f"🛡️ **{comp_name}** cast **{slot3['name']}**, fortifying **{buff_target.get('name', comp_name)}**!")
            companion_actions.append({"actor": comp_name, "skill_id": str(slot3["id"]), "skill_name": str(slot3["name"]), "target": buff_target.get("name"), "heal": s3_heal_amt})
            _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
            return {"actor": comp_name, "acted": True, "heal": s3_heal_amt, "cooldowns_ticked": True}
        elif slot3.get("category") != "support" and subdue_safe:
            comp["mp"] = max(0, comp_mp - s3_cost)
            cds[str(slot3["id"])] = int(slot3.get("cooldown", 2) or 2)
            s3_dmg = _execute_companion_tactical_attack(ctx, comp, slot3, target_m, scen_cbt)
            companion_actions.append({"actor": comp_name, "skill_id": str(slot3["id"]), "skill_name": str(slot3["name"]), "target": target_m.get("name"), "damage": s3_dmg})
            _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
            if s3_dmg > 0:
                ctx.setdefault("_step_hits", []).append({"attacker": comp, "target": target_m, "result": {"hit": True, "damage": s3_dmg, "skip_stability_shred": True}})
            return {"actor": comp_name, "acted": True, "damage": s3_dmg, "cooldowns_ticked": True}

    # Priority 4: Slot 2 Non-Taunt / Non-Heal Tactical Skill
    if slot2 and int(cds.get(slot2["id"], 0) or 0) <= 0:
        s2_id = str(slot2.get("id") or "")
        if s2_id == "take_cover" and not trait_profile.get("skip_take_cover"):
            c_hp = int(comp.get("hp", 100) or 0)
            c_max = max(1, int(comp.get("max_hp", 100) or 100))
            cover_thresh = 0.75 if prefers_peel_guard else 0.60
            if (c_hp / float(c_max)) < cover_thresh:
                cds["take_cover"] = int(slot2.get("cooldown", 3) or 3)
                apply_status_effect(comp, str(slot2.get("status_ailment") or "Braced [+4 DT] [1 turn]"), source="take_cover")
                combat_log.append(f"🛡️ **{comp_name}** took defensive cover to stay safe!")
                companion_actions.append({"actor": comp_name, "skill_id": "take_cover", "skill_name": slot2["name"], "target": comp_name})
                _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
                return {"actor": comp_name, "acted": True, "cooldowns_ticked": True}
        elif s2_id not in ("intercept_taunt", "field_triage", "take_cover"):
            cds[s2_id] = int(slot2.get("cooldown", 2) or 2)
            s2_dmg = _execute_companion_tactical_attack(ctx, comp, slot2, target_m, scen_cbt)
            companion_actions.append({"actor": comp_name, "skill_id": s2_id, "skill_name": slot2["name"], "target": target_m.get("name"), "damage": s2_dmg})
            _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
            if s2_dmg > 0:
                ctx.setdefault("_step_hits", []).append({"attacker": comp, "target": target_m, "result": {"hit": True, "damage": s2_dmg, "skip_stability_shred": True}})
            return {"actor": comp_name, "acted": True, "damage": s2_dmg, "cooldowns_ticked": True}

    # Priority 5: Slot 1 Basic Weapon / 0-MP Cantrip
    s1_dmg = _execute_companion_tactical_attack(ctx, comp, slot1, target_m, scen_cbt)
    companion_actions.append({"actor": comp_name, "skill_id": str(slot1["id"]), "skill_name": str(slot1["name"]), "target": target_m.get("name"), "damage": s1_dmg})
    _sync_companion_state(comp, active_party_npcs, current_npcs, party, player_user_ids)
    if s1_dmg > 0:
        ctx.setdefault("_step_hits", []).append({"attacker": comp, "target": target_m, "result": {"hit": True, "damage": s1_dmg, "is_weapon_attack": True, "skip_stability_shred": True}})
    return {"actor": comp_name, "acted": True, "damage": s1_dmg, "cooldowns_ticked": True}


def resolve_ally_combat_phase(ctx: Dict[str, Any]) -> None:
    """Compatibility wrapper: executes Phase 2 Autonomous Constructs + Companion 3-Slot Priority AI."""
    living_allies = ctx["living_allies"]
    acting_char_name = ctx["acting_char_name"]
    is_anom_combat = ctx["is_anom_combat"]
    player_chars = ctx["player_chars"]

    player_user_ids = {p.get("user_id") for p in player_chars if isinstance(p, dict) and p.get("user_id") is not None}

    if is_anom_combat:
        for c_unit in [a for a in living_allies if a.get("is_autonomous_construct") and a.get("hp", 0) > 0]:
            resolve_ally_step(ctx, c_unit)

    seen_comp_names: set[str] = {str(acting_char_name or "").strip().lower()}
    for ally in living_allies:
        if not isinstance(ally, dict) or ally.get("hp", 0) <= 0 or ally.get("is_autonomous_construct"):
            continue
        aname_low = str(ally.get("name") or "").strip().lower()
        if not aname_low or aname_low in seen_comp_names:
            continue
        if ally.get("user_id") is not None and ally.get("user_id") in player_user_ids:
            continue
        seen_comp_names.add(aname_low)
        resolve_ally_step(ctx, ally)
