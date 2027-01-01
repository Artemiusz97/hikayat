"""mechanics/combat/enemy_turn.py

Phase 3 Enemy Counter-Attacks resolution: morale routing & surrender,
normalized breach & Hard-CC turn suppression (zero dict-repr leak),
two-turn hybrid boss telegraph cadence & Phase-2 desperation windup,
solo 1vN 2-attacker direct-strike token cap with non-burst tactical pressure,
threat-hysteresis target selection, and 0-MP caster cantrips.
"""
from __future__ import annotations

import random
from typing import Any, Callable, Dict, List, Mapping, Optional, Set

import db
from mechanics.combat.damage import apply_damage_to_combatant
from mechanics.combat.enemies import get_enemy_weapon_profile, get_intent_code
from mechanics.items.equipment import parse_equipment_metadata
from mechanics.combat.attributes import calculate_combat_attributes
from mechanics.stealth import is_actor_combat_vanished

from .bridge import CombatContext
from .bridges.spatial_bridge import (
    _record_triggered_impact as _record_spatial_impact,
    _slugify as _spatial_slugify,
    apply_combat_garment_and_composure_wear,
    compute_effective_cover_modifiers,
    resolve_actor_posture_state,
    resolve_attack_range_band,
)
from .buildcraft_hooks import (
    resolve_on_kill_buildcraft_rewards,
    resolve_reactive_counter_and_riposte,
)
from .formulas import (
    apply_elemental_reaction_on_hit,
    calculate_tactical_damage,
    compute_crit_chance,
    compute_hit_chance,
    is_combat_target_wet,
    resolve_attack_roll,
    resolve_weapon_hit_damage_channel,
    try_inflict_status,
)
from .loadouts import is_mundane_combat_scenario
from .status_effects import (
    apply_status_effect,
    extract_status_effect_modifiers,
    get_status_stat_modifiers,
    normalize_status_effect,
)
from .targeting import arm_boss_telegraph, populate_enemy_hud_telemetry, resolve_threat_target
from .types import get_combatant_stat

_CC_KEYWORDS = (
    "stunned", "stun", "staggered", "stagger", "frozen", "paralyzed",
    "asleep", "sleep", "surprised", "petrified", "incapacitated",
)
_ROUTING_ARCHETYPES = {
    "Skirmisher", "Scavenger", "Scrap-Scavenger", "Rival Debater", "Gossip Monger", "Coward",
}
_CASTER_ARCHETYPES = {
    "Caster", "Psionic Alien", "Netrunner Spec-Op", "Cognitohazard Caster",
}


def _is_ally_vanished(
    ally_obj: Dict[str, Any],
    session: Any,
    acting_char_name: str,
    acting_user_id: Any,
) -> bool:
    for eff in ally_obj.get("status_effects", []) or []:
        if eff and "hidden in shadows" in normalize_status_effect(eff)["name"].lower():
            return True
    a_uid = ally_obj.get("user_id")
    if isinstance(session, dict):
        if a_uid is not None:
            return is_actor_combat_vanished(session, a_uid)
        if ally_obj.get("name") == acting_char_name:
            return is_actor_combat_vanished(session, acting_user_id)
    return False


def _sync_companion_after_hit(
    chosen_target: Dict[str, Any],
    target_name: str,
    current_npcs: List[Dict[str, Any]],
    active_party_npcs: List[Dict[str, Any]],
) -> None:
    for npc in current_npcs:
        if npc.get("name") == target_name:
            npc["hp"] = chosen_target["hp"]
            npc["mp"] = chosen_target.get("mp", npc.get("mp", 0))
            if "temp_hp" in chosen_target:
                npc["temp_hp"] = chosen_target["temp_hp"]
    for p_comp in active_party_npcs:
        if p_comp.get("name") == target_name:
            p_comp["hp"] = chosen_target["hp"]
            p_comp["mp"] = chosen_target.get("mp", p_comp.get("mp", 0))
            if "temp_hp" in chosen_target:
                p_comp["temp_hp"] = chosen_target["temp_hp"]


def _handle_companion_post_hit(
    chosen_target: Dict[str, Any],
    target_name: str,
    enemy: Dict[str, Any],
    actual_dmg: int,
    ctx: Dict[str, Any],
    active_party_npcs: List[Dict[str, Any]],
    slain_civilians: List[Dict[str, Any]],
    combat_log: List[str],
    is_anom_combat: bool,
    sess_id_cbt: Any,
    session: Dict[str, Any],
    *,
    note: str = "",
    is_cleave: bool = False,
) -> None:
    _t_anom_tag = str(chosen_target.get("anomalous_npc_tag") or "").strip().lower()
    is_unawakened_hit = False
    if (
        is_anom_combat
        and _t_anom_tag in ("civilian", "unawakened")
        and not chosen_target.get("is_folklore_villager")
        and not chosen_target.get("is_folklore_local")
    ):
        from mechanics.characters.rosters.anomalous_npc_tags import is_supernatural_anomalous_entity
        is_unawakened_hit = is_supernatural_anomalous_entity(enemy)
    if chosen_target.get("is_summon"):
        if not is_cleave:
            combat_log.append(f"💥 **{enemy['name']}** struck summon **{target_name}**: Dealt **{actual_dmg} damage**{note}.")
        if chosen_target["hp"] <= 0:
            combat_log.append(f"💀 **{target_name}** was destroyed!")
    elif is_anom_combat and _t_anom_tag in ("civilian", "unawakened"):
        if not is_cleave:
            vuln_note = " *(Unawakened: +50% dmg taken from anomaly)*" if is_unawakened_hit else ""
            combat_log.append(f"💥 **{enemy['name']}** attacked **{target_name}** (*Unawakened*): Dealt **{actual_dmg} damage**{note}{vuln_note}.")
        if chosen_target["hp"] <= 0:
            if is_unawakened_hit:
                from mechanics.characters.rosters.anomalous_npc_tags import apply_civilian_permadeath
                apply_civilian_permadeath(sess_id_cbt, session, target_name, enemy.get("name", "Anomalous Entity"))
                slain_civilians.append({"name": target_name, "killer": enemy.get("name", "Anomalous Entity")})
                ctx["current_npcs"] = [n for n in ctx["current_npcs"] if n.get("name") != target_name]
                combat_log.append(
                    f"💀 **{target_name}** (*Unawakened — No Mana Barrier*) could not withstand **{enemy['name']}** and was **permanently killed**!"
                )
            else:
                apply_status_effect(chosen_target, "Incapacitated", source="knockout")
                combat_log.append(f"⚠️ **{target_name}** (*Unawakened*) was knocked unconscious!")
    elif is_anom_combat and _t_anom_tag in ("special_agent", "awakened"):
        if not is_cleave:
            combat_log.append(f"💥 **{enemy['name']}** attacked **{target_name}** (*Awakened*): Dealt **{actual_dmg} damage**{note}.")
        if chosen_target["hp"] <= 0:
            apply_status_effect(chosen_target, "Incapacitated", source="barrier_shatter")
            for p_comp in active_party_npcs:
                if p_comp.get("name") == target_name:
                    apply_status_effect(p_comp, "Incapacitated", source="barrier_shatter")
            combat_log.append(f"⚠️ **{target_name}**'s mana barrier shattered — they are **Knocked Out / Incapacitated**!")
    else:
        if not is_cleave:
            combat_log.append(f"💥 **{enemy['name']}** attacked **{target_name}**: Dealt **{actual_dmg} damage**{note}.")
        if chosen_target["hp"] <= 0:
            combat_log.append(f"⚠️ **{target_name}** was knocked down!")


def _has_mirage_decoy(actor: Mapping[str, Any]) -> bool:
    for eff in actor.get("status_effects") or ():
        if eff and "mirage decoy" in normalize_status_effect(eff)["name"].strip().lower():
            return True
    return False


def _consume_mirage_decoy_turn(actor: Dict[str, Any]) -> None:
    effects = actor.get("status_effects")
    if not isinstance(effects, list) or not effects:
        return
    updated: List[Any] = []
    consumed = False
    for eff in effects:
        if not consumed and eff and "mirage decoy" in normalize_status_effect(eff)["name"].strip().lower():
            consumed = True
            inst = normalize_status_effect(eff)
            rem = int(inst.get("remaining_duration", 1) or 1) - 1
            if rem > 0:
                if isinstance(eff, dict):
                    copy_eff = dict(eff)
                    copy_eff["remaining_duration"] = rem
                    copy_eff["duration"] = rem
                    updated.append(copy_eff)
                else:
                    u = "turn" if rem == 1 else "turns"
                    updated.append(f"Mirage Decoy [{rem} {u}]")
            continue
        updated.append(eff)
    actor["status_effects"] = updated


def _tick_enemy_cooldowns(enemy: Dict[str, Any]) -> None:
    cds = enemy.get("skill_cooldowns")
    if not isinstance(cds, dict) or not cds:
        return
    updated: Dict[str, int] = {}
    for k, v in cds.items():
        rem = int(v or 0) - 1
        if rem > 0:
            updated[str(k)] = rem
    enemy["skill_cooldowns"] = updated


def _record_observed_move(enemy: Dict[str, Any], move: Mapping[str, Any]) -> None:
    move_id = str(move.get("id") or "").strip()
    move_name = str(move.get("name") or "").strip()
    if not move_name or move_id == "fallback_strike":
        return
    observed = enemy.setdefault("_observed_moves", [])
    if not isinstance(observed, list):
        observed = []
        enemy["_observed_moves"] = observed
    if move_name not in observed:
        observed.append(move_name)


def _maybe_trigger_boss_phase2_shift(enemy: Dict[str, Any], ctx: Dict[str, Any]) -> None:
    """Trigger one-time role-driven Boss Phase-2 shift at `<= 50% HP` (<= 5 living foe cap)."""
    if enemy.get("_phase2_shifted") or int(enemy.get("hp", 0) or 0) <= 0:
        return
    spec = enemy.get("phase2_shift_spec")
    if not isinstance(spec, Mapping):
        return
    max_hp = max(1, int(enemy.get("max_hp", 100) or 100))
    trigger_pct = float(spec.get("trigger_hp_pct", 0.50) or 0.50)
    if (int(enemy.get("hp", 0) or 0) / float(max_hp)) > trigger_pct:
        return

    enemy["_phase2_shifted"] = True
    shift_kind = str(spec.get("shift_kind") or "").strip().lower()
    combat_log = ctx["combat_log"]
    label = str(spec.get("label") or f"{enemy.get('name', 'Boss')} shifts into Phase 2!")
    enemies = ctx["enemies"]
    rng = ctx.get("rng")

    if shift_kind == "summon_minions":
        from mechanics.enemies.packs import generate_enemy as _generate_phase2_enemy

        max_living = min(5, int(spec.get("max_living_enemies", 5) or 5))
        living_count = sum(1 for e in enemies if isinstance(e, Mapping) and int(e.get("hp", 0) or 0) > 0)
        slots = max(0, max_living - living_count)
        want = max(0, int(spec.get("summon_count", 1) or 1))
        spawn_n = min(slots, want)
        spawned_names: List[str] = []
        sess_p2 = ctx.get("session") if isinstance(ctx.get("session"), Mapping) else {}
        acting_p2 = ctx.get("acting_char_data") if isinstance(ctx.get("acting_char_data"), Mapping) else {}
        lang_p2 = str(
            ctx.get("language")
            or sess_p2.get("narration_language")
            or sess_p2.get("ui_language")
            or sess_p2.get("language")
            or acting_p2.get("language")
            or "en"
        ).strip() or "en"
        loc_p2 = str(
            ctx.get("location")
            or sess_p2.get("current_location")
            or sess_p2.get("location")
            or ""
        ).strip()
        biome_p2 = str(
            ctx.get("biome")
            or sess_p2.get("current_biome")
            or sess_p2.get("biome")
            or loc_p2
        ).strip()
        raw_plvl_p2 = ctx.get("player_level") if ctx.get("player_level") is not None else acting_p2.get("level")
        try:
            player_lvl_p2 = (
                int(raw_plvl_p2)
                if raw_plvl_p2 is not None and not isinstance(raw_plvl_p2, bool) and int(raw_plvl_p2) > 0
                else max(1, int(enemy.get("level", 1) or 1))
            )
        except (TypeError, ValueError):
            player_lvl_p2 = max(1, int(enemy.get("level", 1) or 1))

        for _ in range(spawn_n):
            minion = _generate_phase2_enemy(
                str(ctx.get("scen_cbt") or "fantasy"),
                location=loc_p2,
                biome=biome_p2,
                chapter=max(1, int(enemy.get("level", 1) or 1)),
                exact_level=max(1, int(enemy.get("level", 2) or 2) - 1),
                exact_tier=1,
                species_id=str(spec.get("summon_species_id") or "") or None,
                role_id=str(spec.get("summon_role_id") or "skirmisher"),
                language=lang_p2,
                player_level=player_lvl_p2,
                rng=rng if isinstance(rng, random.Random) else None,
            )
            minion["is_phase2_reinforcement"] = True
            enemies.append(minion)
            spawned_names.append(str(minion.get("name") or "Reinforcement"))
        if spawned_names:
            combat_log.append(f"⚠️ **PHASE 2 SHIFT!** {label} *({', '.join(spawned_names)})*")
        else:
            combat_log.append(f"⚠️ **PHASE 2 SHIFT!** {label} *(Field already at maximum capacity!)*")
        return

    if shift_kind == "elemental_overcharge":
        aura_status = str(spec.get("aura_status") or "").strip()
        # Never stack damage_mult_bonus on top of aura_status [+15% MATK].
        if aura_status:
            apply_status_effect(enemy, aura_status, source="phase2_shift")
        elif float(spec.get("damage_mult_bonus", 0.0) or 0.0) > 0.0:
            enemy["_phase2_damage_mult_bonus"] = float(spec["damage_mult_bonus"])
        enemy["_phase2_shift_kind"] = "elemental_overcharge"
        combat_log.append(f"⚠️ **PHASE 2 SHIFT!** {label}")
        return

    status_eff = str(spec.get("status_effect") or "").strip()
    if status_eff:
        apply_status_effect(enemy, status_eff, source="phase2_shift")
    enemy["_phase2_shift_kind"] = shift_kind or "stance_shift"
    combat_log.append(f"⚠️ **PHASE 2 SHIFT!** {label}")


def _resolve_enemy_target(
    eid_cur: str,
    enemy_arch: str,
    target_pool: List[Dict[str, Any]],
    threat_matrix: Dict[str, Dict[str, float]],
    sticky_taunts: Dict[str, Dict[str, Any]],
    current_aggro_targets: Dict[str, str],
) -> Dict[str, Any]:
    """Sticky Taunt -> Construct Decoy (60%) -> Threat/Stalker-Dive -> Archetype Opener -> Random."""
    if sticky_taunts and eid_cur in sticky_taunts:
        t_info = sticky_taunts[eid_cur]
        if isinstance(t_info, dict) and int(t_info.get("remaining_turns", 0) or 0) > 0:
            forced = resolve_threat_target(
                eid_cur, target_pool, threat_matrix,
                sticky_taunts=sticky_taunts,
                current_aggro_targets=current_aggro_targets,
                enemy_archetype=enemy_arch,
            )
            if forced is not None:
                return forced

    construct_decoys = [a for a in target_pool if a.get("is_autonomous_construct") and a.get("hp", 0) > 0]
    if construct_decoys and random.random() < 0.60:
        decoy = construct_decoys[0]
        current_aggro_targets[eid_cur] = str(decoy.get("name") or decoy.get("id") or "")
        return decoy

    threat_target = resolve_threat_target(
        eid_cur,
        target_pool,
        threat_matrix,
        sticky_taunts=sticky_taunts,
        current_aggro_targets=current_aggro_targets,
        enemy_archetype=enemy_arch,
    )
    if threat_target is not None:
        return threat_target

    if enemy_arch in ("Stalker", "Assassin", "Chrome Cyberhound", "Spatial Stalker"):
        chosen = min(target_pool, key=lambda t: t.get("hp", 100))
    elif enemy_arch in _CASTER_ARCHETYPES:
        chosen = min(target_pool, key=lambda t: get_combatant_stat(t, "LUK"))
    elif enemy_arch in ("Brute", "Heavy Mech", "Heavy Borg", "Bio-Horror Brute"):
        chosen = max(target_pool, key=lambda t: get_combatant_stat(t, "STR"))
    else:
        chosen = random.choice(target_pool)
    current_aggro_targets[eid_cur] = str(chosen.get("name") or chosen.get("id") or "")
    return chosen


def _build_pre_lethal_callback(
    ctx: Dict[str, Any],
) -> Optional[Callable[[Dict[str, Any], int, Optional[Dict[str, Any]]], Any]]:
    hooks: List[Callable[..., Any]] = []
    direct = ctx.get("pre_lethal_hook")
    if callable(direct):
        hooks.append(direct)
    combat_ctx = ctx.get("combat_context")
    if isinstance(combat_ctx, CombatContext) and isinstance(combat_ctx.companion_perks, Mapping):
        for key in ("pre_lethal_hook", "guardian_intercept"):
            fn = combat_ctx.companion_perks.get(key)
            if callable(fn):
                hooks.append(fn)
        multi = combat_ctx.companion_perks.get("pre_lethal_hooks")
        if isinstance(multi, (list, tuple)):
            for fn in multi:
                if callable(fn):
                    hooks.append(fn)
    if not hooks:
        return None

    def _run_hooks(target: Dict[str, Any], incoming_dmg: int, attacker: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        adj_dmg = int(incoming_dmg)
        floor_hp: Optional[int] = None
        msgs: List[str] = []
        for fn in hooks:
            res = fn(target, adj_dmg, attacker, ctx)
            if isinstance(res, dict):
                if res.get("damage") is not None:
                    adj_dmg = max(0, int(res["damage"]))
                if res.get("floor_hp") is not None:
                    fv = max(0, int(res["floor_hp"]))
                    floor_hp = fv if floor_hp is None else max(floor_hp, fv)
                if res.get("intercepted"):
                    ctx.setdefault("pre_lethal_intercepts", []).append(
                        {
                            "target": str(target.get("name") or ""),
                            "attacker": str(attacker.get("name") or "") if isinstance(attacker, dict) else "",
                            "original_damage": int(incoming_dmg),
                            "adjusted_damage": adj_dmg,
                            "floor_hp": floor_hp,
                        }
                    )
                m_txt = str(res.get("message") or "").strip()
                if m_txt:
                    msgs.append(m_txt)
            elif isinstance(res, (int, float)) and not isinstance(res, bool):
                adj_dmg = max(0, int(res))
        out: Dict[str, Any] = {"damage": adj_dmg}
        if floor_hp is not None:
            out["floor_hp"] = floor_hp
        if msgs:
            out["message"] = " ".join(msgs)
        return out

    return _run_hooks


def resolve_enemy_step(
    ctx: Dict[str, Any],
    enemy: Dict[str, Any],
    *,
    armed_prior_ids: Optional[Set[int]] = None,
    cap_solo_1vn: bool = False,
    step_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute one single enemy turn step (usable by the interleaved Dynamic-Initiative round engine)."""
    if not isinstance(enemy, dict) or enemy.get("hp", 0) <= 0:
        return {"acted": False}

    session = ctx["session"]
    enemies = ctx["enemies"]
    living_allies = ctx["living_allies"]
    player_chars = ctx["player_chars"]
    acting_char_name = ctx["acting_char_name"]
    acting_user_id = ctx.get("acting_user_id")
    action = ctx.get("action") or {}
    c_type = ctx.get("c_type", "")
    is_anom_combat = ctx["is_anom_combat"]
    is_non_lethal_active = ctx["is_non_lethal_active"]
    sess_id_cbt = ctx["sess_id_cbt"]
    scen_cbt = ctx["scen_cbt"]
    turn_count_cbt = ctx["turn_count_cbt"]
    combat_log = ctx["combat_log"]
    player_damage_by_name = ctx["player_damage_by_name"]
    companion_damage_by_name = ctx["companion_damage_by_name"]
    attackers_against_player = ctx["attackers_against_player"]
    surrendered_enemies = ctx["surrendered_enemies"]
    surrendered_enemy_dicts = ctx["surrendered_enemy_dicts"]
    fled_enemies = ctx["fled_enemies"]
    slain_civilians = ctx["slain_civilians"]
    active_party_npcs = ctx["active_party_npcs"]
    threat_ledger = ctx["threat_ledger"]
    threat_matrix = ctx["threat_matrix"]
    sticky_taunts = ctx["sticky_taunts"]
    boss_telegraph_state = ctx["boss_telegraph_state"]
    _rng = ctx.get("rng") if ctx.get("rng") is not None else random
    combat_ctx = ctx.get("combat_context")
    state = step_state if isinstance(step_state, dict) else {"direct_strike_tokens_used": 0, "idx_e": 0}
    idx_e = int(state.get("idx_e", 0) or 0)
    state["idx_e"] = idx_e + 1
    prior_armed = armed_prior_ids if armed_prior_ids is not None else set()

    current_aggro_targets: Dict[str, str] = threat_ledger.setdefault("current_aggro_targets", {})
    non_construct_allies = [
        a for a in living_allies
        if isinstance(a, dict) and a.get("hp", 0) > 0 and not a.get("is_autonomous_construct")
    ]
    living_ally_count = int(
        state.get("living_ally_count")
        or max(
            1,
            len(non_construct_allies) if non_construct_allies else len([a for a in living_allies if isinstance(a, dict) and a.get("hp", 0) > 0]),
        )
    )

    player_names = {p.get("name") for p in player_chars if isinstance(p, dict)}
    is_mundane = is_mundane_combat_scenario(scen_cbt)
    scen_low = str(scen_cbt or "fantasy").strip().lower()
    is_scifi = any(t in scen_low for t in ("cyber", "sci_fi", "scifi", "space"))
    raw_preloaded_eq = session.get("_preloaded_equipment_by_uid") if isinstance(session, dict) else None
    equip_cache_by_uid: Dict[int, Dict[str, Any]] = (
        {int(k): v for k, v in raw_preloaded_eq.items() if k is not None}
        if isinstance(raw_preloaded_eq, dict)
        else {}
    )
    raw_preloaded_inv = session.get("_preloaded_inventory_by_uid") if isinstance(session, dict) else None
    inv_cache_by_uid: Dict[int, List[Any]] = (
        {int(k): list(v or ()) for k, v in raw_preloaded_inv.items() if k is not None}
        if isinstance(raw_preloaded_inv, dict)
        else {}
    )

    enemy_arch = enemy.get("archetype", "Brute")
    tier_rank = int(enemy.get("tier_rank", 2) or 2)
    eid_cur = str(enemy.get("id") or enemy.get("name"))

    _tick_enemy_cooldowns(enemy)
    norm_statuses = [normalize_status_effect(s) for s in (enemy.get("status_effects") or []) if s]
    is_demoralized = any("demoralized" in st["name"].lower() for st in norm_statuses)
    hp_pct = enemy.get("hp", 100) / max(1, enemy.get("max_hp", 100))

    capture_mode = bool(
        is_non_lethal_active
        or enemy.get("requires_non_lethal_subdue")
        or (isinstance(session, dict) and session.get("active_capture_quest"))
    )
    has_morale_chassis = bool(
        enemy.get("morale_profile") is not None
        or isinstance(enemy.get("nature"), Mapping)
        or isinstance(enemy.get("cognition"), Mapping)
    )
    if (
        not enemy.get("requires_non_lethal_subdue")
        and not enemy.get("sparring")
        and not enemy.get("morale_immune")
        and "Volatile" not in (enemy.get("affixes") or ())
    ):
        if has_morale_chassis:
            from mechanics.enemies.ai import evaluate_morale_profile_rout

            rout = evaluate_morale_profile_rout(
                enemy,
                leader_fallen=bool(ctx.get("_leader_fallen")),
                is_non_lethal_active=capture_mode,
                rng=_rng if isinstance(_rng, random.Random) else None,
            )
            if rout is not None:
                if rout["action"] == "surrender":
                    enemy["hp"] = 1
                    enemy["surrendered"] = True
                    enemy["is_subdued"] = True
                    enemy["is_subdued_ready"] = True
                    surrendered_enemies.append(enemy["name"])
                    surrendered_enemy_dicts.append(dict(enemy))
                    combat_log.append(f"🏳️ **{enemy['name']}** threw down their weapons and surrendered as a captive!")
                else:
                    eq_map = enemy.get("equipped_items") if isinstance(enemy.get("equipped_items"), Mapping) else {}
                    main_wpn = eq_map.get("weapon") or eq_map.get("Main Weapon")
                    if isinstance(main_wpn, Mapping) and main_wpn.get("name") and not main_wpn.get("is_natural"):
                        enemy["_dropped_weapon"] = dict(main_wpn)
                    enemy["hp"] = 0
                    fled_enemies.append(enemy["name"])
                    ctx.setdefault("fled_enemy_dicts", []).append(dict(enemy))
                    combat_log.append(f"🏃💨 **{enemy['name']}**'s morale broke! They dropped their weapon and fled the battlefield!")
                return {"actor": enemy.get("name", "Enemy"), "acted": False, "routed": True, "cooldowns_ticked": True}
        elif tier_rank <= 2 and (enemy_arch in _ROUTING_ARCHETYPES or is_demoralized):
            if hp_pct < 0.15 or is_demoralized:
                stats = enemy.get("stats", {})
                morale = stats.get("END", 1) + stats.get("CHA", 1)
                if _rng.random() > (morale / 20.0):
                    if capture_mode:
                        enemy["hp"] = 1
                        enemy["surrendered"] = True
                        enemy["is_subdued"] = True
                        enemy["is_subdued_ready"] = True
                        surrendered_enemies.append(enemy["name"])
                        surrendered_enemy_dicts.append(dict(enemy))
                        combat_log.append(f"🏳️ **{enemy['name']}** threw down their weapons and surrendered as a captive!")
                    else:
                        enemy["hp"] = 0
                        fled_enemies.append(enemy["name"])
                        ctx.setdefault("fled_enemy_dicts", []).append(dict(enemy))
                        combat_log.append(f"🏃💨 **{enemy['name']}**'s morale broke! They dropped their weapon and fled the battlefield!")
                    return {"actor": enemy.get("name", "Enemy"), "acted": False, "routed": True, "cooldowns_ticked": True}

    # Normalized Breach, Disrupted-Overcast interrupt & Hard-CC turn suppression (zero dict-repr leak)
    has_overcast_tel = bool(isinstance(enemy.get("telegraphed_overcast"), Mapping) and enemy.get("telegraphed_overcast"))
    if is_anom_combat and (enemy.get("is_breached") or enemy.get("_breached_this_round")):
        overcast_cancelled = False
        if has_overcast_tel:
            enemy["telegraphed_overcast"] = None
            if str(enemy.get("intent_code") or "").strip().lower() == "heavy":
                enemy["intent_code"] = "magic"
            overcast_cancelled = True
            combat_log.append(f"⚡ **{enemy['name']}**'s telegraphed **Overcast** was shattered by **Stability Break**!")
        else:
            combat_log.append(f"⚡ **{enemy['name']}** is **ANOMALY BREACHED** and staggered this turn!")
        return {"actor": enemy.get("name", "Enemy"), "acted": False, "cc_skipped": True, "overcast_interrupted": overcast_cancelled, "cooldowns_ticked": True}

    active_cc_inst = next(
        (st for st in norm_statuses if any(k in st["name"].lower() for k in _CC_KEYWORDS)),
        None,
    )
    if active_cc_inst:
        cc_label = active_cc_inst["name"].strip().title()
        overcast_cancelled = False
        if has_overcast_tel:
            enemy["telegraphed_overcast"] = None
            if str(enemy.get("intent_code") or "").strip().lower() == "heavy":
                enemy["intent_code"] = "magic"
            overcast_cancelled = True
            combat_log.append(f"💫 **{enemy['name']}** is **{cc_label}** — their telegraphed **Overcast** was interrupted!")
        else:
            combat_log.append(f"💫 **{enemy['name']}** is **{cc_label}** and cannot act this turn!")
        return {"actor": enemy.get("name", "Enemy"), "acted": False, "cc_skipped": True, "overcast_interrupted": overcast_cancelled, "cooldowns_ticked": True}

    if has_overcast_tel and any("disrupted" in st["name"].lower() for st in norm_statuses):
        enemy["telegraphed_overcast"] = None
        if str(enemy.get("intent_code") or "").strip().lower() == "heavy":
            enemy["intent_code"] = "magic"
        combat_log.append(f"⚡ **{enemy['name']}** is **Disrupted** — their telegraphed **Overcast** fizzled!")
        return {"actor": enemy.get("name", "Enemy"), "acted": False, "overcast_interrupted": True, "cooldowns_ticked": True}

    # Two-Turn Hybrid Boss Telegraph: Cadence windup arms & skips Turn-N basic swing
    if id(enemy) not in prior_armed and not enemy.get("telegraphed_skill"):
        tel_armed = arm_boss_telegraph(
            enemy,
            turn_count_cbt,
            boss_telegraph_state,
            living_ally_count=living_ally_count,
            trigger_mode="cadence",
        )
        if tel_armed:
            skill_disp = tel_armed.get("skill_name") or "Cataclysmic Onslaught"
            combat_log.append(
                f"⚠️ **TELEGRAPHED WINDUP!** **{enemy['name']}** gathers overwhelming power for **{skill_disp}**! "
                f"*(Strike decisively or trigger a Stability Breach before next turn to interrupt!)*"
            )
            return {"actor": enemy.get("name", "Enemy"), "acted": True, "armed_telegraph": True, "cooldowns_ticked": True}

    active_targets = [a for a in living_allies if a.get("hp", 0) > 0]
    if not active_targets:
        return {"actor": enemy.get("name", "Enemy"), "acted": False, "cooldowns_ticked": True}

    visible_targets = [a for a in active_targets if not _is_ally_vanished(a, session, acting_char_name, acting_user_id)]
    target_pool = visible_targets if visible_targets else active_targets

    # Solo 1vN Action-Economy Cap: Max 2 direct damage strikes; excess foes apply non-burst pressure
    if cap_solo_1vn and int(state.get("direct_strike_tokens_used", 0) or 0) >= 2:
        if enemy_arch in ("Guardian", "Heavy Mech", "Heavy Borg", "Corrupted Treant", "Hall Monitor") or idx_e % 3 == 1:
            apply_status_effect(enemy, "Defensive Posture [+6 DT] [2 turns]", source="tactical_pressure")
            combat_log.append(f"🛡️ **{enemy['name']}** tightens its guard into a defensive posture, waiting for an opening!")
        elif idx_e % 3 == 2 and enemy.get("intent_code") != "heavy":
            enemy["intent_code"] = "heavy"
            enemy["intent"] = "Winding up a heavy swing"
            enemy["_primed_intent_this_turn"] = True
            combat_log.append(f"⚠️ **{enemy['name']}** maneuvers along the flank, winding up a heavy blow for next round!")
        else:
            p_tgt = _resolve_enemy_target(eid_cur, enemy_arch, target_pool, threat_matrix, sticky_taunts, current_aggro_targets)
            try_inflict_status(p_tgt, {}, "Swarmed [-10% ACC] [2 turns]", combat_log)
            combat_log.append(f"🌪️ **{enemy['name']}** harries **{p_tgt.get('name', 'Hero')}** from the flank (Swarmed)!")
        return {"actor": enemy.get("name", "Enemy"), "acted": True, "pressure_only": True, "cooldowns_ticked": True}

    state["direct_strike_tokens_used"] = int(state.get("direct_strike_tokens_used", 0) or 0) + 1
    enemy_anom_tag = str(enemy.get("anomalous_npc_tag") or "").strip().lower()
    active_overcast_pre = enemy.get("telegraphed_overcast") if isinstance(enemy.get("telegraphed_overcast"), Mapping) else None
    ai_decision: Optional[Dict[str, Any]] = None
    ai_move: Optional[Dict[str, Any]] = None
    ai_move_handled_mp = False
    ai_damage_mult = 1.0
    ai_status_ailment = ""
    ai_action_note = ""
    ai_is_magic_move = False
    if (
        enemy_anom_tag not in ("civilian", "special_agent")
        and id(enemy) not in prior_armed
        and active_overcast_pre is None
        and (enemy.get("combat_loadout") or enemy.get("carried_consumables"))
    ):
        from mechanics.enemies.ai import select_enemy_action
        from mechanics.enemies.equipment import build_carried_consumable_cues

        living_packmates = [m for m in enemies if isinstance(m, Mapping) and int(m.get("hp", 0) or 0) > 0]
        ai_decision = select_enemy_action(
            enemy,
            target_pool,
            living_packmates,
            turn_count=max(1, int(turn_count_cbt or 1)),
            is_hard_cc=False,
            is_staggered=False,
            rng=_rng if isinstance(_rng, random.Random) else None,
        )
        ai_kind = str(ai_decision.get("action_kind") or "")
        if ai_kind == "consumable_heal":
            used_cons = ai_decision.get("consumable") or {}
            heal_amt = int(ai_decision.get("heal_amount", 0) or 0)
            enemy["hp"] = min(int(enemy.get("max_hp", 100) or 100), int(enemy.get("hp", 0) or 0) + heal_amt)
            enemy["carried_consumable_cues"] = build_carried_consumable_cues(enemy.get("carried_consumables") or ())
            c_name = str(used_cons.get("name") or "Healing Tonic")
            combat_log.append(f"🧪 **{enemy['name']}** used **{c_name}** and recovered **+{heal_amt} HP**!")
            return {"actor": enemy.get("name", "Enemy"), "acted": True, "heal_amount": heal_amt, "consumable_used": c_name, "cooldowns_ticked": True}
        if ai_kind == "consumable_buff":
            used_cons = ai_decision.get("consumable") or {}
            c_name = str(used_cons.get("name") or "Stimulant")
            buff_tag = str(used_cons.get("status_ailment") or "Emboldened [+15% ATK] [2 turns]")
            apply_status_effect(enemy, buff_tag, source="consumable_buff")
            enemy["carried_consumable_cues"] = build_carried_consumable_cues(enemy.get("carried_consumables") or ())
            combat_log.append(f"🧪 **{enemy['name']}** used **{c_name}** (*{buff_tag}*)!")
            return {"actor": enemy.get("name", "Enemy"), "acted": True, "consumable_used": c_name, "cooldowns_ticked": True}
        if ai_kind == "consumable_throwable":
            used_cons = ai_decision.get("consumable") or {}
            c_name = str(used_cons.get("name") or "Throwable")
            enemy["carried_consumable_cues"] = build_carried_consumable_cues(enemy.get("carried_consumables") or ())
            ai_damage_mult = 1.25
            ai_status_ailment = str(used_cons.get("status_ailment") or "")
            ai_action_note = f" *(Threw **{c_name}**!)*"
        elif ai_kind == "move" and isinstance(ai_decision.get("move"), Mapping):
            ai_move = dict(ai_decision["move"])
            mana_cost_ai = max(0, int(ai_decision.get("mana_cost", 0) or 0))
            if mana_cost_ai > 0:
                enemy["mp"] = max(0, int(enemy.get("mp", 0) or 0) - mana_cost_ai)
            ai_move_handled_mp = True
            cd_ai = max(0, int(ai_decision.get("cooldown", 0) or 0))
            mv_id = str(ai_move.get("id") or "")
            if cd_ai > 0 and mv_id:
                enemy.setdefault("skill_cooldowns", {})[mv_id] = cd_ai
            _record_observed_move(enemy, ai_move)
            mv_cat = str(ai_move.get("category") or "attack").strip().lower()
            mv_name = str(ai_move.get("name") or "Strike")
            if mv_cat == "heal":
                heal_tgt = ai_decision.get("target") if isinstance(ai_decision.get("target"), dict) else enemy
                heal_amt = max(0, int(ai_decision.get("heal_amount", 0) or 0))
                heal_tgt["hp"] = min(int(heal_tgt.get("max_hp", 100) or 100), int(heal_tgt.get("hp", 0) or 0) + heal_amt)
                combat_log.append(f"✨ **{enemy['name']}** used **{mv_name}** on **{heal_tgt.get('name', 'ally')}**, restoring **+{heal_amt} HP**!")
                return {"actor": enemy.get("name", "Enemy"), "acted": True, "move_id": mv_id, "heal_amount": heal_amt, "cooldowns_ticked": True}
            if mv_cat in ("buff", "support", "defend"):
                buff_tag = str(ai_move.get("status_ailment") or "Defensive Posture [+6 DT] [2 turns]")
                apply_status_effect(enemy, buff_tag, source="ai_move")
                combat_log.append(f"🛡️ **{enemy['name']}** used **{mv_name}** (*{buff_tag}*)!")
                return {"actor": enemy.get("name", "Enemy"), "acted": True, "move_id": mv_id, "cooldowns_ticked": True}
            raw_mult = ai_move.get("damage_mult")
            if raw_mult is None or isinstance(raw_mult, bool) or str(raw_mult).strip() == "":
                ai_damage_mult = 1.0
            else:
                try:
                    ai_damage_mult = max(0.0, float(raw_mult))
                except (TypeError, ValueError):
                    ai_damage_mult = 1.0
            ai_status_ailment = str(ai_move.get("status_ailment") or "")
            ai_is_magic_move = (mv_cat == "spell") or (str(ai_move.get("intent_code") or "") == "magic")
            if mv_id == "caster_cantrip":
                ai_action_note = f" *(Channeled **{mv_name}**!)*"
            else:
                ai_action_note = f" *(Used **{mv_name}**!)*"
            if not enemy.get("telegraphed_skill") and not enemy.get("telegraphed_overcast"):
                enemy["intent_code"] = str(ai_decision.get("intent_code") or "basic")
                enemy["intent"] = mv_name

    ai_preferred_target = ai_decision.get("target") if isinstance(ai_decision, Mapping) else None
    if isinstance(ai_preferred_target, dict) and ai_preferred_target in target_pool:
        chosen_target = ai_preferred_target
    else:
        chosen_target = _resolve_enemy_target(eid_cur, enemy_arch, target_pool, threat_matrix, sticky_taunts, current_aggro_targets)
    if _has_mirage_decoy(chosen_target):
        orig_decoy_name = chosen_target.get("name", "Hero")
        _consume_mirage_decoy_turn(chosen_target)
        redirect_pool = [a for a in target_pool if a is not chosen_target and not _has_mirage_decoy(a)]
        if redirect_pool:
            chosen_target = _rng.choice(redirect_pool)
            combat_log.append(
                f"🪞 **{enemy['name']}** struck **{orig_decoy_name}**'s **Mirage Decoy** — the attack veered toward **{chosen_target.get('name', 'Ally')}**!"
            )
        else:
            if enemy.get("telegraphed_overcast"):
                enemy["telegraphed_overcast"] = None
                if str(enemy.get("intent_code") or "").strip().lower() == "heavy":
                    enemy["intent_code"] = "magic"
            combat_log.append(
                f"🪞 **{orig_decoy_name}**'s **Mirage Decoy** deceived **{enemy['name']}**, causing the strike to miss harmlessly!"
            )
            return {"actor": enemy.get("name", "Enemy"), "acted": True, "hit": False, "damage": 0, "decoy_evaded": True, "cooldowns_ticked": True}
    target_name = chosen_target.get("name", "Hero")
    target_max_hp = chosen_target.get("max_hp", 100)

    enemy_weapon = dict(get_enemy_weapon_profile(enemy_arch))
    if isinstance(enemy.get("weapon_profile"), dict) and enemy["weapon_profile"]:
        enemy_weapon.update(enemy["weapon_profile"])
    if ai_decision and ai_decision.get("action_kind") in ("move", "consumable_throwable"):
        ai_dtype = str(ai_decision.get("damage_type") or "").strip().lower()
        if ai_dtype:
            enemy_weapon.pop("attack_profiles", None)
            enemy_weapon["damage_types"] = {ai_dtype: 1.0}
    enemy_atk_attrs = calculate_combat_attributes(enemy, actor_role="enemy")
    enemy_atk_attrs.update({
        "weaknesses": enemy.get("weaknesses", []),
        "resistances": enemy.get("resistances", []),
        "immunities": enemy.get("immunities", []),
    })

    # Single-owner status accuracy routing: keep accuracy_mult (Blinded) and accuracy_bonus separate
    e_mods = get_status_stat_modifiers(enemy)
    if e_mods.get("damage_dealt_mult", 1.0) != 1.0:
        dm = float(e_mods["damage_dealt_mult"])
        enemy_atk_attrs["atk"] = max(1, int(round(enemy_atk_attrs.get("atk", 10) * dm)))
        enemy_atk_attrs["matk"] = max(1, int(round(enemy_atk_attrs.get("matk", 10) * dm)))

    if "Overclocked" in enemy.get("affixes", []):
        enemy_atk_attrs["atk"] = int(enemy_atk_attrs.get("atk", 10) * 1.25)
        enemy_atk_attrs["matk"] = int(enemy_atk_attrs.get("matk", 10) * 1.25)
        enemy_atk_attrs["acc"] = enemy_atk_attrs.get("acc", 66) + 15

    enemy_atk_attrs["atk"] += enemy_weapon.get("atk_bonus", 0)
    enemy_atk_attrs["matk"] += enemy_weapon.get("matk_bonus", 0)

    t_user_id = chosen_target.get("user_id", 0)
    t_uid_int = int(t_user_id or 0) if t_user_id else 0
    if t_uid_int:
        if t_uid_int not in equip_cache_by_uid:
            equip_cache_by_uid[t_uid_int] = db.call_with_supported_kwargs(
                db.get_equipment,
                t_uid_int,
                char=chosen_target if isinstance(chosen_target, dict) else None,
                session_id=session.get("id") if isinstance(session, dict) else None,
            )
        t_equipped = equip_cache_by_uid[t_uid_int]
    else:
        t_equipped = {}
    t_equipped_items = [i for i in t_equipped.values() if i] if t_equipped else []
    if not t_equipped_items and isinstance(chosen_target, dict):
        _raw_ceq = chosen_target.get("equipped_items") if chosen_target.get("equipped_items") is not None else chosen_target.get("equipped")
        if isinstance(_raw_ceq, Mapping):
            t_equipped_items = [dict(i) for i in _raw_ceq.values() if isinstance(i, Mapping)]
        elif isinstance(_raw_ceq, (list, tuple)):
            t_equipped_items = [dict(i) for i in _raw_ceq if isinstance(i, Mapping)]
    target_is_player = target_name in player_names
    alive_non_summon_allies = [
        a for a in (living_allies or ())
        if isinstance(a, Mapping)
        and int(a.get("hp", a.get("max_hp", 1)) or 0) > 0
        and not a.get("is_summon")
        and not a.get("is_autonomous_construct")
    ]
    target_is_solo = len(alive_non_summon_allies) <= 1
    target_attrs = calculate_combat_attributes(
        chosen_target,
        t_equipped_items,
        allow_non_combat=True,
        actor_role="player" if target_is_player else "companion",
        is_solo=target_is_solo,
    )
    apex_state = session.setdefault("_attribute_apex_state", {}) if isinstance(session, dict) else {}
    if target_is_player and target_is_solo and int(turn_count_cbt or 1) <= 1:
        t_aura = target_attrs.get("party_command_aura") or {}
        r1_enemy_atk_mult = float(t_aura.get("solo_round1_enemy_atk_mult", 1.0) or 1.0)
        if 0.0 < r1_enemy_atk_mult < 1.0:
            enemy_atk_attrs["atk"] = max(1, int(round(enemy_atk_attrs.get("atk", 10) * r1_enemy_atk_mult)))
            enemy_atk_attrs["matk"] = max(1, int(round(enemy_atk_attrs.get("matk", 10) * r1_enemy_atk_mult)))
    target_armor = parse_equipment_metadata(t_equipped.get("Armor") or t_equipped.get("Top") or {})

    is_phasing = "Phasing" in enemy.get("affixes", [])
    if is_phasing:
        target_attrs["base_dt"] = max(0, int(target_attrs.get("base_dt", 0) * 0.5))
        target_attrs["base_magic_dt"] = max(0, int(target_attrs.get("base_magic_dt", 0) * 0.5))
        raw_tdt = target_attrs.get("type_dt")
        if isinstance(raw_tdt, dict):
            target_attrs["type_dt"] = {
                k: (int(v * 0.5) if isinstance(v, (int, float)) else v)
                for k, v in raw_tdt.items()
            }
        target_attrs["block_chance"] = 0

    active_overcast = enemy.get("telegraphed_overcast") if isinstance(enemy.get("telegraphed_overcast"), Mapping) else None
    cur_intent = str(enemy.get("intent") or "").strip()
    cur_intent_code = enemy.get("intent_code") or get_intent_code(cur_intent)
    is_heavy_intent = (cur_intent_code == "heavy") and (active_overcast is None)
    is_magic_intent = (active_overcast is not None) or (cur_intent_code == "magic") or (not cur_intent_code and enemy_arch in _CASTER_ARCHETYPES and not is_mundane)
    is_ambush_intent = cur_intent_code == "ambush"
    is_defensive_intent = cur_intent_code == "defensive"
    is_swarm_intent = cur_intent_code == "swarm"

    if is_defensive_intent:
        enemy_atk_attrs["base_dt"] = enemy_atk_attrs.get("base_dt", 0) + 8
        enemy_atk_attrs["block_chance"] = min(85, enemy_atk_attrs.get("block_chance", 0) + 25)
        combat_log.append(f"🛡️ **{enemy['name']}** holds their defensive posture! (+8 DT, +25% Block)")

    if is_swarm_intent:
        if "multiplying" in cur_intent.lower():
            heal_amt = int(enemy.get("max_hp", 50) * 0.20)
            enemy["hp"] = min(enemy.get("max_hp", 50), enemy.get("hp", 0) + heal_amt)
            combat_log.append(f"🌀 **{enemy['name']}** multiplies rapidly! Restored **+{heal_amt} HP** and expanded the swarm!")
        else:
            enemy_atk_attrs["acc"] = enemy_atk_attrs.get("acc", 66) + 15
            try_inflict_status(chosen_target, target_attrs, "Swarmed [-10% ACC] [2 turns]", combat_log)

    enemy_anom_tag = str(enemy.get("anomalous_npc_tag") or "").strip().lower()
    hostile_sa_cast_note = ""
    if enemy_anom_tag == "civilian":
        enemy["mp"] = 0
        enemy["max_mp"] = 0
        is_magic_intent = False
    elif enemy_anom_tag == "special_agent":
        from mechanics.characters.rosters.anomalous_npc_tags import resolve_hostile_special_agent_ability_modifier
        sa_mod = resolve_hostile_special_agent_ability_modifier(enemy, combat_log)
        if isinstance(sa_mod, dict):
            if sa_mod.get("skip_attack"):
                return {"actor": enemy.get("name", "Enemy"), "acted": True, "cooldowns_ticked": True}
            sp_e = sa_mod.get("spell") or {}
            mult_e = float(sa_mod.get("damage_mult", 1.25) or 1.25)
            enemy_atk_attrs["atk"] = int(enemy_atk_attrs.get("atk", 12) * mult_e)
            enemy_atk_attrs["matk"] = int(enemy_atk_attrs.get("matk", 12) * mult_e)
            if sp_e.get("damage_type"):
                enemy_weapon.pop("attack_profiles", None)
                enemy_weapon["damage_types"] = {str(sp_e["damage_type"]): 1.0}
            if sp_e.get("name"):
                hostile_sa_cast_note = f" *(Cast **{sp_e['name']}** — -{sa_mod.get('cost', 8)} MP!)*"
        is_magic_intent = False

    overcast_failed_mp = False
    if is_magic_intent and not ai_move_handled_mp:
        mana_cost = (
            int(active_overcast.get("mana_cost") or 0)
            if (isinstance(active_overcast, Mapping) and active_overcast.get("mana_cost"))
            else (6 + (int(enemy.get("level", 1) or 1) * 2))
        )
        current_mp = int(enemy.get("mp", enemy.get("max_mp", 20)) or 0)
        enemy_weapon.pop("attack_profiles", None)
        if current_mp >= mana_cost:
            enemy["mp"] = current_mp - mana_cost
            enemy_atk_attrs["matk"] = int(enemy_atk_attrs.get("matk", 15) * 1.3)
            enemy_weapon["damage_types"] = {"magical": 1.0}
        elif is_mundane:
            overcast_failed_mp = active_overcast is not None
            enemy_atk_attrs["atk"] = max(1, int(round(enemy_atk_attrs.get("atk", 12) * 0.85)))
            enemy_weapon["damage_types"] = {"physical": 1.0}
        else:
            overcast_failed_mp = active_overcast is not None
            cantrip_name = "Tech Pulse" if is_scifi else ("Resonance Bolt" if is_anom_combat else "Arcane Cantrip")
            cantrip_dmg_type = "electric" if is_scifi else ("aether" if is_anom_combat else "magical")
            enemy_atk_attrs["matk"] = max(1, int(round(enemy_atk_attrs.get("matk", 15) * 0.85)))
            enemy_weapon["damage_types"] = {cantrip_dmg_type: 1.0}
            hostile_sa_cast_note = f" *(Channeled **{cantrip_name}**)*"
    elif ai_is_magic_move:
        is_magic_intent = True

    if is_ambush_intent:
        enemy_weapon["armor_penetration"] = 0.40

    has_guard_status = False
    for s in (chosen_target.get("status_effects") or []):
        parsed_g = extract_status_effect_modifiers(s)
        if "defensive guard" in parsed_g["name"].lower():
            has_guard_status = True
            break
    if not has_guard_status and t_user_id == acting_user_id and (c_type == "DEFENSIVE_GUARD" or action.get("action_category") == "guard"):
        # Under additive_v2, base_dt is the shared baseline added to type_dt deltas; updating base_dt alone avoids double-counting.
        g_bonus = max(0, int(target_attrs.get("guard_bonus", 0) or 0))
        g_dt = 6 + int(target_attrs.get("shield_defend_dt_bonus", 0) or 0) + g_bonus
        g_blk = 30 + int(target_attrs.get("shield_defend_block_bonus", 0) or 0) + g_bonus
        target_attrs["base_dt"] = target_attrs.get("base_dt", 0) + g_dt
        target_attrs["block_chance"] = min(90, target_attrs.get("block_chance", 0) + g_blk)

    has_optics = any(t in enemy_atk_attrs.get("tags", []) for t in ("precision", "optics", "hud", "smart_link"))
    stance_acc_mod = 5.0 if has_optics else 0.0
    seasonal_cmods = ctx.get("seasonal_combat_modifiers") or {}
    ranged_per_delta = int(seasonal_cmods.get("ranged_per_delta") or 0) if isinstance(seasonal_cmods, dict) else 0
    if ranged_per_delta < 0 and (
        "ranged" in [str(x).lower() for x in (enemy_weapon.get("attack_types") or ())]
        or "ranged" in str(enemy.get("archetype") or "").lower()
    ):
        stance_acc_mod += float(ranged_per_delta * 4)
    if t_user_id == acting_user_id and action.get("tier") in ("fail", "failure", "crit_fail"):
        stance_acc_mod += 25.0

    dom_crit_bonus_pct = 0.0
    dom_ctx = session.get("_active_anomalous_domain") if isinstance(session, dict) else None
    if isinstance(dom_ctx, dict) and dom_ctx.get("active") and not dom_ctx.get("pacified"):
        dom_cmods = dom_ctx.get("combat_modifiers") if isinstance(dom_ctx.get("combat_modifiers"), dict) else {}
        if float(dom_cmods.get("enemy_crit_bonus") or 0.0) > 0:
            dom_crit_bonus_pct = float(dom_cmods["enemy_crit_bonus"]) * 100.0
        if float(dom_cmods.get("enemy_regen_pct") or 0.0) > 0 and enemy.get("hp", 0) > 0:
            regen_amt = max(1, int(round(int(enemy.get("max_hp", 20) or 20) * float(dom_cmods["enemy_regen_pct"]))))
            enemy["hp"] = min(int(enemy.get("max_hp", 20) or 20), int(enemy["hp"]) + regen_amt)
        e_amp_map = dom_cmods.get("enemy_element_amp") if isinstance(dom_cmods.get("enemy_element_amp"), dict) else {}
        if e_amp_map:
            e_amp_cur = dict(enemy_atk_attrs.get("elemental_amp") or {})
            for ek, ev in e_amp_map.items():
                e_amp_cur[str(ek).lower()] = min(0.60, round(float(e_amp_cur.get(str(ek).lower(), 0.0) or 0.0) + float(ev or 0.0), 3))
            enemy_atk_attrs["elemental_amp"] = e_amp_cur

    _e_range_band = "ranged" if is_magic_intent else resolve_attack_range_band(None, enemy_weapon)
    _e_cov_eva, _e_cov_dt = compute_effective_cover_modifiers(
        target_name,
        combat_ctx if isinstance(combat_ctx, CombatContext) else None,
        range_band=_e_range_band,
    )
    cover_eva_delta = float(-_e_cov_eva)
    if _e_cov_dt > 0:
        target_attrs["innate_phys_dt"] = int(target_attrs.get("innate_phys_dt", 0) or 0) + _e_cov_dt
        target_attrs["innate_magic_dt"] = int(target_attrs.get("innate_magic_dt", 0) or 0) + _e_cov_dt
    _t_posture_e = resolve_actor_posture_state(session, chosen_target)
    _t_post_eva_e = _t_posture_e["melee_eva_mod"] if _e_range_band == "melee" else _t_posture_e["ranged_eva_mod"]
    _eff_target_eva_e = max(0.0, float(target_attrs.get("eva", 11)) + float(_t_post_eva_e))

    if target_is_player and target_is_solo and int(turn_count_cbt or 1) <= 1:
        t_aura_acc = target_attrs.get("party_command_aura") or {}
        acc_pen = float(t_aura_acc.get("solo_opening_enemy_acc_penalty", 0.0) or 0.0)
        if acc_pen > 0.0:
            stance_acc_mod -= acc_pen * 100.0
    is_magic_attack_e = bool(is_magic_intent or hostile_sa_cast_note or active_overcast)
    eff_e_acc_base = float(enemy_atk_attrs.get("macc", enemy_atk_attrs.get("acc", 66))) if is_magic_attack_e else float(enemy_atk_attrs.get("acc", 66))
    eff_e_acc = eff_e_acc_base * float(e_mods.get("accuracy_mult", 1.0))
    hit_chance = compute_hit_chance(
        eff_e_acc,
        _eff_target_eva_e,
        stance_acc_mod=stance_acc_mod,
        cover_eva_delta=cover_eva_delta,
        status_acc_bonus=float(e_mods.get("accuracy_bonus", 0.0)),
    )
    crit_chance = compute_crit_chance(
        get_combatant_stat(enemy, "LUK", 3),
        weapon_crit_bonus=float(enemy_weapon.get("crit_bonus", 0.0)) + dom_crit_bonus_pct,
        status_crit_bonus=float(e_mods.get("crit_flat", 0.0)),
    )
    roll_res = resolve_attack_roll(hit_chance, crit_chance, rng=_rng)
    e_tier = roll_res["tier"]
    # LUK 11 Fate-Touched: downgrade incoming enemy crit_success -> normal hit (1/combat)
    if (
        e_tier == "crit_success"
        and target_is_player
        and target_attrs.get("fate_touched_once_per_combat")
        and not apex_state.get("fate_touched_used")
    ):
        apex_state["fate_touched_used"] = True
        e_tier = "success"
        combat_log.append(
            f"🍀 **Fate-Touched!** **{target_name}** bent fate aside, downgrading **{enemy['name']}**'s critical strike into a normal hit!"
        )
    # AGI 10 Slipstream: first dodge/miss grants +10% counter crit chance
    if (
        e_tier in ("fail", "failure", "crit_fail")
        and target_is_player
        and float(target_attrs.get("first_dodge_counter_crit_pct", 0.0) or 0.0) > 0.0
        and not apex_state.get("slipstream_dodge_used")
    ):
        apex_state["slipstream_dodge_used"] = True
        apex_state["slipstream_dodge_ready"] = True

    t_inv: Any = ()
    t_has_explicit_wet = False
    if isinstance(chosen_target, dict):
        t_inv = chosen_target.get("inventory") or chosen_target.get("inventory_items") or ()
        t_has_explicit_wet = "is_wet" in chosen_target
        if (
            not t_inv
            and t_uid_int
            and isinstance(seasonal_cmods, dict)
            and seasonal_cmods.get("is_active")
            and seasonal_cmods.get("weather_applies_wet")
        ):
            if t_uid_int not in inv_cache_by_uid:
                inv_cache_by_uid[t_uid_int] = list(
                    db.call_with_supported_kwargs(
                        db.get_inventory,
                        t_uid_int,
                        char=chosen_target,
                        session_id=session.get("id") if isinstance(session, dict) else None,
                    )
                    or ()
                )
            t_inv = inv_cache_by_uid[t_uid_int]
    wet_target_obj: Dict[str, Any] = (
        {
            "name": target_name,
            "equipped": t_equipped,
            "inventory": t_inv,
            "status_effects": chosen_target.get("status_effects", []),
        }
        if isinstance(chosen_target, dict)
        else {"name": target_name}
    )
    if t_has_explicit_wet and isinstance(chosen_target, dict):
        wet_target_obj["is_wet"] = chosen_target["is_wet"]
    target_wet_flag = is_combat_target_wet(wet_target_obj, ctx)
    e_res = calculate_tactical_damage(
        attacker_attrs=enemy_atk_attrs,
        defender_attrs=target_attrs,
        weapon_meta=enemy_weapon,
        armor_meta=target_armor,
        tier=e_tier,
        attacker_level=enemy.get("level") or 1,
        defender_max_hp=target_max_hp,
        is_enemy_attacker=True,
        seasonal_combat_mods=seasonal_cmods,
        target_is_wet=target_wet_flag,
    )
    e_dmg = e_res["damage"]
    if ai_damage_mult == 0.0:
        if e_tier not in ("fail", "failure", "crit_fail") and bool(e_res.get("hit", True)):
            if ai_status_ailment:
                try_inflict_status(chosen_target, target_attrs, ai_status_ailment, combat_log, rng=_rng)
            combat_log.append(f"✨ **{enemy['name']}** targeted **{target_name}**{ai_action_note or '.'}")
            return {"actor": enemy.get("name", "Enemy"), "acted": True, "hit": True, "damage": 0, "cooldowns_ticked": True}
        combat_log.append(f"💨 **{enemy['name']}** attempted a technique against **{target_name}**, but it missed.{ai_action_note}")
        return {"actor": enemy.get("name", "Enemy"), "acted": True, "hit": False, "damage": 0, "cooldowns_ticked": True}
    if e_dmg > 0 and ai_damage_mult != 1.0:
        e_dmg = max(1, int(round(e_dmg * ai_damage_mult)))
    if e_dmg > 0 and float(enemy.get("_phase2_damage_mult_bonus", 0.0) or 0.0) > 0.0:
        e_dmg = max(1, int(round(e_dmg * (1.0 + float(enemy["_phase2_damage_mult_bonus"])))))

    telegraph = enemy.get("telegraphed_skill")
    supreme_note = ""
    if id(enemy) in prior_armed and isinstance(telegraph, dict) and telegraph:
        s_name = telegraph.get("skill_name", "Supreme Strike")
        supreme_note = f" *(Supreme Attack: {s_name}!)*"
        if e_tier not in ("fail", "failure", "crit_fail"):
            dmg_mult = float(telegraph.get("damage_mult", 1.75))
            e_dmg = max(1, int(e_dmg * dmg_mult))
            combat_log.append(f"💥 **SUPREME ATTACK UNLEASHED!** **{enemy['name']}** unleashed **{s_name}**!")
        else:
            combat_log.append(f"💨 **{enemy['name']}** unleashed **{s_name}**, but **{target_name}** narrowly dodged the apocalyptic blow!")
        enemy["telegraphed_skill"] = None
        enemy["stagger_pct"] = 0
        boss_telegraph_state.pop(eid_cur, None)

    overcast_unleashed = False
    if active_overcast is not None:
        ov_name = str(active_overcast.get("skill_name") or "Arcane Overcast")
        ov_mult = float(active_overcast.get("damage_mult", 1.40) or 1.40)
        if overcast_failed_mp:
            combat_log.append(f"💨 **{enemy['name']}** lacked the mana to sustain **{ov_name}** and fell back to a cantrip!")
        else:
            overcast_unleashed = True
            if e_tier not in ("fail", "failure", "crit_fail"):
                e_dmg = max(1, int(round(e_dmg * ov_mult)))
                combat_log.append(f"🔥 **OVERCAST UNLEASHED!** **{enemy['name']}** unleashed **{ov_name}**!")
            else:
                combat_log.append(f"💨 **{enemy['name']}** released **{ov_name}**, but **{target_name}** dodged!")
            supreme_note = supreme_note or f" *(Overcast: {ov_name}!)*"
        enemy["telegraphed_overcast"] = None
        if str(enemy.get("intent_code") or "").strip().lower() == "heavy":
            enemy["intent_code"] = "magic"

    if is_heavy_intent and not e_res["blocked"]:
        e_dmg = int(e_dmg * 1.35)
        if target_name in player_names:
            if not (c_type == "DEFENSIVE_GUARD" or action.get("action_category") == "guard"):
                try_inflict_status(chosen_target, target_attrs, "Staggered [2 turns]", combat_log, rng=_rng)

    if e_res["blocked"]:
        combat_log.append(f"🛡️ **{target_name}** blocked **{enemy['name']}**'s strike with their shield!")

    if e_res.get("stagger_inflicted"):
        apply_status_effect(enemy, "Staggered [2 turns]", source="tank_counter")
        combat_log.append(f"🛡️ **{target_name}**'s heavy tank armor countered the blow! **{enemy['name']}** is Staggered!")

    pre_lethal_cb = _build_pre_lethal_callback(ctx) if target_name in player_names else None
    _t_anom_tag = str(chosen_target.get("anomalous_npc_tag") or "").strip().lower()
    is_unawakened_anomaly_hit = False
    actual_dmg = 0
    if e_dmg > 0:
        if (
            is_anom_combat
            and target_name not in player_names
            and _t_anom_tag in ("civilian", "unawakened")
            and not chosen_target.get("is_folklore_villager")
            and not chosen_target.get("is_folklore_local")
        ):
            from mechanics.characters.rosters.anomalous_npc_tags import is_supernatural_anomalous_entity
            is_unawakened_anomaly_hit = is_supernatural_anomalous_entity(enemy)
        e_dmg = max(1, e_dmg)
        actual_dmg = apply_damage_to_combatant(
            target=chosen_target,
            dmg=e_dmg,
            attacker=enemy,
            combat_log=combat_log,
            is_anom_combat=is_anom_combat,
            pre_lethal_hook=pre_lethal_cb,
            is_crit=(e_tier == "crit_success"),
            apex_state=apex_state if target_is_player else None,
            target_attrs=target_attrs,
        )
        rx_e: Optional[Dict[str, Any]] = None
        if actual_dmg > 0:
            e_in_dtype, e_in_subtype = resolve_weapon_hit_damage_channel(enemy_weapon)
            wx_wet_e = bool(
                isinstance(seasonal_cmods, Mapping)
                and seasonal_cmods.get("is_active")
                and seasonal_cmods.get("weather_applies_wet")
                and target_wet_flag
            )
            rx_e = apply_elemental_reaction_on_hit(
                chosen_target,
                e_in_dtype,
                actual_dmg,
                target_attrs=target_attrs,
                attack_subtype=e_in_subtype,
                weather_applies_wet=wx_wet_e,
                boss_telegraph_state=None,
                combat_log=combat_log,
                rng=_rng if isinstance(_rng, random.Random) else None,
                source="enemy_reaction",
                apply_bonus_damage=lambda bd: apply_damage_to_combatant(
                    target=chosen_target,
                    dmg=int(bd),
                    attacker=enemy,
                    combat_log=combat_log,
                    is_anom_combat=is_anom_combat,
                    pre_lethal_hook=pre_lethal_cb,
                    apex_state=apex_state if target_is_player else None,
                    target_attrs=target_attrs,
                    skip_unawakened_vuln=True,
                ),
            )
            if rx_e and rx_e.get("bonus_damage_applied"):
                actual_dmg += int(rx_e.get("applied_bonus_damage", 0) or 0)
        if ai_status_ailment and not (rx_e and rx_e.get("skip_signature_ailment")):
            try_inflict_status(chosen_target, target_attrs, ai_status_ailment, combat_log, rng=_rng)
        if not (rx_e and rx_e.get("skip_signature_ailment")) and (
            enemy_weapon.get("damage_types", {}).get("poison", 0) > 0
            or any(w in enemy_arch.lower() for w in ["poison", "toxic", "venom", "spider", "snake"])
        ):
            try_inflict_status(chosen_target, target_attrs, "Poisoned [2 turns]", combat_log)
        ctx.setdefault("_step_hits", []).append(
            {
                "attacker": enemy,
                "target": chosen_target,
                "result": {"hit": True, "damage": actual_dmg, "is_weapon_attack": True, "skip_stability_shred": True},
                "pips_already_updated": False,
            }
        )
        if actual_dmg > 0 and isinstance(dom_ctx, dict) and dom_ctx.get("active") and not dom_ctx.get("pacified"):
            dom_cm_e = dom_ctx.get("combat_modifiers") or {}
            ls_pct = float(dom_cm_e.get("enemy_lifesteal") or 0.0)
            if ls_pct > 0 and enemy.get("hp", 0) > 0:
                ls_heal = max(1, int(round(actual_dmg * ls_pct)))
                enemy["hp"] = min(int(enemy.get("max_hp", 20) or 20), int(enemy["hp"]) + ls_heal)
            if dom_cm_e.get("bio_rot") and chosen_target.get("hp", 0) > 0 and _rng.random() < 0.25:
                try_inflict_status(chosen_target, target_attrs, "Poisoned [2 turns]", combat_log)

        if target_name in player_names:
            if enemy["name"] not in attackers_against_player:
                attackers_against_player.append(enemy["name"])
            player_damage_by_name[target_name] = player_damage_by_name.get(target_name, 0) + actual_dmg
            ctx["total_player_damage"] += actual_dmg
            intent_note = hostile_sa_cast_note or ai_action_note or supreme_note
            if not intent_note:
                if is_heavy_intent:
                    intent_note = " *(Telegraphed Heavy Strike!)*"
                elif is_magic_intent:
                    intent_note = " *(Telegraphed Arcane Burst!)*"
                elif is_ambush_intent:
                    intent_note = " *(Telegraphed Ambush!)*"
            combat_log.append(f"💥 **{enemy['name']}** attacked **{target_name}**: Dealt **{actual_dmg} damage**{intent_note}.")

            if is_anom_combat and enemy.get("hp", 0) > 0 and target_attrs.get("on_hit_debuffs"):
                for _r_deb in (target_attrs.get("on_hit_debuffs") or []):
                    if isinstance(_r_deb, dict) and _rng.random() < float(_r_deb.get("proc_chance", 0.0) or 0.0):
                        _r_ail = str(_r_deb.get("ailment") or "Staggered")
                        if not any(_r_ail.lower() in normalize_status_effect(s)["name"].lower() for s in enemy.get("status_effects", [])):
                            apply_status_effect(enemy, f"{_r_ail} [2 turns]", source="retaliation_ward", source_attrs=target_attrs)
                            combat_log.append(
                                f"⚡ **Anomalous Retaliation Ward:** **{target_name}**'s gear inflicted **{_r_ail}** on **{enemy['name']}**!"
                            )

            if enemy.get("hp", 0) > 0:
                _sig_wards = (target_attrs.get("signature_passives") or {}).get("retaliation_wards") or []
                for _rw in _sig_wards:
                    if not isinstance(_rw, dict):
                        continue
                    _rw_chance = float(_rw.get("chance", _rw.get("proc_chance", 0.0)) or 0.0)
                    if _rw_chance > 0.0 and _rng.random() < _rw_chance:
                        _rw_status = str(_rw.get("status") or _rw.get("ailment") or "Staggered").strip()
                        _rw_dur = max(1, int(_rw.get("duration", 1) or 1))
                        if not any(_rw_status.lower() in normalize_status_effect(s)["name"].lower() for s in enemy.get("status_effects", [])):
                            _dur_label = "turn" if _rw_dur == 1 else "turns"
                            apply_status_effect(enemy, f"{_rw_status} [{_rw_dur} {_dur_label}]", source="retaliation_ward", source_attrs=target_attrs)
                            combat_log.append(
                                f"⚡ **Retaliation Ward:** **{target_name}**'s mythic gear inflicted **{_rw_status}** on **{enemy['name']}**!"
                            )

            has_combat_armor = bool(t_equipped.get("Armor")) or (target_attrs.get("base_dt", 0) > 2)
            _eff_t_max_hp = int(target_attrs.get("effective_max_hp") or target_max_hp or 100)
            _e_dmg_types = list((enemy_weapon.get("damage_types") or {}).keys())
            _wear_res = apply_combat_garment_and_composure_wear(
                session,
                chosen_target,
                damage_taken=actual_dmg,
                effective_max_hp=_eff_t_max_hp,
                damage_types=_e_dmg_types,
                defeat_extracted=False,
                has_combat_armor=has_combat_armor,
                persist_db=False,
            )
            if _wear_res is not None:
                ctx.setdefault("_combat_wear_events", []).append(
                    {
                        "actor": target_name,
                        "composure": _wear_res["composure"],
                        "garments": dict(_wear_res["garments"]),
                        "damage_taken": int(actual_dmg),
                        "effective_max_hp": _eff_t_max_hp,
                        "damage_types": _e_dmg_types,
                        "defeat_extracted": False,
                    }
                )
                _record_spatial_impact(
                    combat_ctx if isinstance(combat_ctx, CombatContext) else None,
                    session,
                    impact_id=f"garment_wear_{_spatial_slugify(target_name)}",
                    label_key="combat.impact.garment_wear",
                    fallback_key="impact.garment_wear",
                    actor=target_name,
                    extra_fields={"composure": _wear_res["composure"]},
                )
                combat_log.append(f"🧵 **{target_name}**'s outfit was disheveled by the blow!")
        else:
            companion_damage_by_name[target_name] = companion_damage_by_name.get(target_name, 0) + actual_dmg
            _sync_companion_after_hit(chosen_target, target_name, ctx["current_npcs"], active_party_npcs)
            h_note = hostile_sa_cast_note or ai_action_note or supreme_note
            _handle_companion_post_hit(
                chosen_target,
                target_name,
                enemy,
                actual_dmg,
                ctx,
                active_party_npcs,
                slain_civilians,
                combat_log,
                is_anom_combat,
                sess_id_cbt,
                session,
                note=h_note,
                is_cleave=False,
            )

        is_boss_unit = bool(tier_rank >= 4 or enemy.get("is_boss"))
        if is_boss_unit and actual_dmg > 0 and len(target_pool) > 1:
            sec_pool = [a for a in target_pool if a.get("name") != target_name and a.get("hp", 0) > 0]
            if sec_pool:
                sec_target = max(sec_pool, key=lambda t: get_combatant_stat(t, "END") + get_combatant_stat(t, "STR"))
                sec_name = sec_target.get("name", "Ally")
                splash_base = max(1, int(round(actual_dmg / 1.50))) if is_unawakened_anomaly_hit else actual_dmg
                splash_dmg = max(1, int(splash_base * 0.50))
                sec_cb = _build_pre_lethal_callback(ctx) if sec_name in player_names else None
                actual_splash = apply_damage_to_combatant(
                    target=sec_target,
                    dmg=splash_dmg,
                    attacker=enemy,
                    combat_log=combat_log,
                    is_anom_combat=is_anom_combat,
                    pre_lethal_hook=sec_cb,
                )
                if sec_name in player_names:
                    player_damage_by_name[sec_name] = player_damage_by_name.get(sec_name, 0) + actual_splash
                    ctx["total_player_damage"] += actual_splash
                    combat_log.append(f"🌊 **CLEAVE!** **{enemy['name']}**'s sweeping strike cleaved into **{sec_name}**: Dealt **{actual_splash} splash damage**!")
                else:
                    companion_damage_by_name[sec_name] = companion_damage_by_name.get(sec_name, 0) + actual_splash
                    _sync_companion_after_hit(sec_target, sec_name, ctx["current_npcs"], active_party_npcs)
                    combat_log.append(f"🌊 **CLEAVE!** **{enemy['name']}**'s sweeping strike cleaved into **{sec_name}**: Dealt **{actual_splash} splash damage**!")
                    _handle_companion_post_hit(
                        sec_target,
                        sec_name,
                        enemy,
                        actual_splash,
                        ctx,
                        active_party_npcs,
                        slain_civilians,
                        combat_log,
                        is_anom_combat,
                        sess_id_cbt,
                        session,
                        note="",
                        is_cleave=True,
                    )

        if "Vampiric" in enemy.get("affixes", []):
            leech = max(1, int(actual_dmg * 0.25))
            enemy["hp"] = min(enemy.get("max_hp", 100), enemy.get("hp", 0) + leech)
            combat_log.append(f"🩸 **{enemy['name']}** siphoned life! Healed **+{leech} HP**.")

        if "Corrosive" in enemy.get("affixes", []):
            try_inflict_status(chosen_target, target_attrs, "Corroded Armor [-2 DT] [2 turns]", combat_log)

    elif e_res.get("blocked"):
        pass
    elif e_res.get("hit"):
        combat_log.append(f"🛡️ **{enemy['name']}** struck **{target_name}**, but the blow was completely absorbed by their armor!")
    elif not supreme_note:
        combat_log.append(f"💨 **{enemy['name']}** attacked **{target_name}**: Attack missed.")

    _is_throwable_e = bool(ai_decision and ai_decision.get("action_kind") == "consumable_throwable")
    _is_melee_or_reach_e = (
        (not is_magic_intent)
        and (not _is_throwable_e)
        and (not bool(hostile_sa_cast_note))
        and (_e_range_band in ("melee", "reach"))
    )
    _evaded_e = (not bool(e_res.get("hit"))) or (e_tier in ("fail", "failure", "crit_fail"))
    _blocked_e = bool(e_res.get("blocked"))
    _def_alive_e = int(chosen_target.get("hp", 0) or 0) > 0
    _enemy_non_corp_e = str(enemy.get("physicality") or "").strip().lower() == "non_corporeal"
    if _is_melee_or_reach_e and _def_alive_e and int(enemy.get("hp", 0) or 0) > 0:
        _counter_res = resolve_reactive_counter_and_riposte(
            enemy,
            target_attrs,
            actual_dmg=actual_dmg,
            blocked=_blocked_e,
            evaded=_evaded_e,
            defender_alive=_def_alive_e,
            is_melee_or_reach=True,
            non_lethal=bool(is_non_lethal_active),
            is_non_corporeal=_enemy_non_corp_e,
            rng=_rng if isinstance(_rng, random.Random) else None,
        )
        _c_proc = _counter_res.get("proc_type")
        _c_dmg = int(_counter_res.get("damage", 0) or 0)
        if _c_proc and _c_dmg > 0:
            if _c_proc == "riposte":
                combat_log.append(
                    f"⚔️ **Riposte!** **{target_name}** countered **{enemy['name']}** for **{_c_dmg} damage**!"
                )
            else:
                combat_log.append(
                    f"🛡️ **Thorns!** **{target_name}**'s gear reflected **{_c_dmg} damage** back to **{enemy['name']}**!"
                )
            ctx["total_enemy_damage"] = int(ctx.get("total_enemy_damage", 0) or 0) + _c_dmg
            _edbn = ctx.setdefault("enemy_damage_by_name", {})
            _edbn[enemy["name"]] = int(_edbn.get(enemy["name"], 0) or 0) + _c_dmg
            if _counter_res.get("lethal"):
                _reg_kill_e = ctx.get("register_kill")
                if callable(_reg_kill_e):
                    _reg_kill_e(enemy)
                if int(enemy.get("tier_rank", 1) or 1) >= 3 and not enemy.get("_leader_cascade_applied"):
                    from mechanics.enemies.ai import apply_leader_death_morale_cascade

                    enemy["_leader_cascade_applied"] = True
                    ctx["_leader_fallen"] = True
                    for _cm in apply_leader_death_morale_cascade(enemy, [m for m in enemies if m is not enemy and int(m.get("hp", 0) or 0) > 0]):
                        combat_log.append(f"😱 {_cm}")
                if not enemy.get("sparring") and not is_non_lethal_active and not enemy.get("is_subdued"):
                    _eff_caps_e = (ctx.get("effective_caps_by_name") or {}).get(target_name)
                    _def_max_hp = int(_eff_caps_e[0]) if _eff_caps_e is not None else max(1, int(target_attrs.get("effective_max_hp") or target_max_hp or 100))
                    _def_max_mp = int(_eff_caps_e[1]) if _eff_caps_e is not None else max(0, int(target_attrs.get("effective_max_mp") if target_attrs.get("effective_max_mp") is not None else chosen_target.get("max_mp", 50)))
                    _k_rew = resolve_on_kill_buildcraft_rewards(
                        chosen_target,
                        target_attrs,
                        eff_max_hp=_def_max_hp,
                        eff_max_mp=_def_max_mp,
                    )
                    if target_name in player_names:
                        if _k_rew["hp_restored"] > 0:
                            _ph_map = ctx.setdefault("player_heal_by_name", {})
                            _ph_map[target_name] = _ph_map.get(target_name, 0) + _k_rew["hp_restored"]
                        if _k_rew["mp_restored"] > 0:
                            _pm_map = ctx.setdefault("player_mp_change_by_name", {})
                            _pm_map[target_name] = _pm_map.get(target_name, 0) + _k_rew["mp_restored"]
                    else:
                        _sync_companion_after_hit(chosen_target, target_name, ctx["current_npcs"], active_party_npcs)

    # Selective Tactical AI: Elite/Boss Casters occasionally telegraph Overcast (-25 INIT) for next turn
    _ov_mana_cost = 6 + (int(enemy.get("level", 1) or 1) * 2)
    if (
        not overcast_unleashed
        and not active_overcast
        and not enemy.get("telegraphed_skill")
        and int(enemy.get("hp", 0) or 0) > 0
        and not is_mundane
        and enemy_arch in _CASTER_ARCHETYPES
        and (tier_rank >= 3 or enemy.get("is_boss"))
        and turn_count_cbt > 0
        and turn_count_cbt % 2 == 0
        and int(enemy.get("mp", 0) or 0) >= max(10, _ov_mana_cost)
        and _rng.random() < 0.45
    ):
        enemy["telegraphed_overcast"] = {
            "skill_name": "Arcane Overcast",
            "cast_mode": "overcast",
            "init_priority": -25,
            "damage_mult": 1.40,
            "mana_cost": _ov_mana_cost,
        }
        enemy["intent_code"] = "heavy"
        combat_log.append(
            f"⚠️ **OVERCAST TELEGRAPH!** **{enemy['name']}** begins channeling a slow **Overcast (-25 INIT)** spell for next round!"
        )

    out_step: Dict[str, Any] = {
        "actor": enemy.get("name", "Enemy"),
        "acted": True,
        "hit": bool(e_res.get("hit")),
        "damage": actual_dmg,
        "tier": e_tier,
        "cooldowns_ticked": True,
    }
    if overcast_unleashed:
        out_step["overcast_unleashed"] = True
    return out_step


def resolve_enemy_combat_phase(ctx: Dict[str, Any]) -> None:
    """Compatibility wrapper: executes Phase 3 Enemy turns, 2-turn telegraph lifecycle, 1vN cap, and HUD telemetry."""
    enemies = ctx["enemies"]
    living_allies = ctx["living_allies"]
    turn_count_cbt = ctx["turn_count_cbt"]
    combat_log = ctx["combat_log"]
    threat_ledger = ctx["threat_ledger"]
    boss_telegraph_state = ctx["boss_telegraph_state"]

    living_enemies = [m for m in enemies if m.get("hp", 0) > 0]
    if not living_enemies or ctx.get("fled_battle"):
        populate_enemy_hud_telemetry(enemies, threat_ledger, living_allies)
        return

    non_construct_allies = [
        a for a in living_allies
        if isinstance(a, dict) and a.get("hp", 0) > 0 and not a.get("is_autonomous_construct")
    ]
    living_ally_count = max(
        1,
        len(non_construct_allies) if non_construct_allies else len([a for a in living_allies if isinstance(a, dict) and a.get("hp", 0) > 0]),
    )

    armed_prior_ids = {
        id(e) for e in living_enemies
        if isinstance(e.get("telegraphed_skill"), dict) and e.get("telegraphed_skill")
    }
    cap_solo_1vn = living_ally_count == 1 and len(living_enemies) >= 3
    step_state: Dict[str, Any] = {
        "direct_strike_tokens_used": 0,
        "idx_e": 0,
        "living_ally_count": living_ally_count,
    }

    ordered_enemies = sorted(
        living_enemies,
        key=lambda e: (
            1 if id(e) in armed_prior_ids else 0,
            int(e.get("tier_rank", 2) or 2),
            get_combatant_stat(e, "AGI", 3),
            int(e.get("level", 1) or 1),
        ),
        reverse=True,
    )

    for enemy in ordered_enemies:
        if enemy.get("hp", 0) <= 0:
            continue
        resolve_enemy_step(
            ctx,
            enemy,
            armed_prior_ids=armed_prior_ids,
            cap_solo_1vn=cap_solo_1vn,
            step_state=step_state,
        )

    # End-of-round Phase-2 desperation arming & role-driven shift for surviving <=50% HP bosses
    for enemy in living_enemies:
        if enemy.get("hp", 0) > 0:
            _maybe_trigger_boss_phase2_shift(enemy, ctx)
        if enemy.get("hp", 0) > 0 and not enemy.get("telegraphed_skill") and not enemy.get("_phase2_telegraphed"):
            p2_tel = arm_boss_telegraph(
                enemy,
                turn_count_cbt,
                boss_telegraph_state,
                living_ally_count=living_ally_count,
                trigger_mode="phase2",
            )
            if p2_tel:
                s_disp = p2_tel.get("skill_name") or "Cataclysmic Onslaught"
                combat_log.append(
                    f"⚠️ **PHASE 2 DESPERATION!** **{enemy['name']}** erupts with desperate fury, winding up **{s_disp}** for next turn!"
                )

    populate_enemy_hud_telemetry(enemies, threat_ledger, living_allies)
