"""mechanics/combat/player_turn.py

Phase 1 Active Player Turn resolution: equipment & attribute modifiers,
Anomalous Resonance stability shred / break / pips, taboo evaluation,
Guard Focus (+15% Max MP), tactical maneuvers, and physical attacks.
"""
from __future__ import annotations

import random
import re
from typing import Any, Dict, Mapping, Optional, Tuple

import db
from content import scenario_data
from mechanics.combat.awakened_resonance import (
    apply_stability_and_break, compute_attribute_matchup_modifiers,
    compute_stability_shred, ensure_autonomous_construct, evaluate_tier_passives,
    get_seasonal_weather_shred_mult, get_starting_encounter_pips,
    resolve_signature_stability_shred_bonus, update_encounter_pips,
)
from mechanics.combat.enemies import get_enemy_armor_profile, get_enemy_weapon_profile
from mechanics.enemies.catalog import resolve_enemy_genre_family
from mechanics.items.equipment import parse_equipment_metadata
from mechanics.items.anomalous_gear import aggregate_equipped_anomalous_passives
from mechanics.items.consumables import (
    compute_consumable_restore,
    is_combat_quick_belt_consumable,
    normalize_consumable_metadata,
    parse_consumable_metadata,
    parse_item_effect,
    parse_item_tier,
)
from mechanics.items.consumables.effects import (
    apply_slotted_consumable_status,
    build_consumable_status_instance,
    compute_abs_minute_day0,
    compute_throwable_damage,
)
from mechanics.magic.spells import (
    CAST_MODES,
    canonicalize_spell_id,
    get_actor_spell,
    get_spell,
    resolve_dual_element_weapon_layering,
)
from mechanics.magic.spells.awakened_kits import (
    derive_default_3axis, get_awakened_basic_strike, normalize_anomalous_attribute,
)
from mechanics.combat.attributes import calculate_combat_attributes, resolve_party_command_aura
from mechanics.stealth import is_actor_combat_vanished, is_actor_hidden, set_actor_combat_vanished
from mechanics.system.elements import (
    CANONICAL_ELEMENTS,
    ELEMENT_SIGNATURE_AILMENTS,
    resolve_canonical_element,
)
from mechanics.system.skill_check import CheckResult, resolve_check  # static-check: ignore[unused-import]

from .ally_turn import resolve_extra_player_actions
from .bridge import CombatContext
from .bridges.spatial_bridge import (
    LOUD_COMBAT_NOISE_THRESHOLD,
    _find_actor_physical_record,
    _load_room_props_list,
    _record_triggered_impact as _record_spatial_impact,
    _slugify as _spatial_slugify,
    anchor_actor_cover,
    apply_combat_acoustic_alert,
    classify_combat_action_noise,
    clear_actor_cover,
    compute_break_free_chance,
    compute_combat_vanish_odds,
    compute_effective_cover_modifiers,
    is_session_realm_locked_down,
    resolve_actor_posture_state,
    resolve_attack_range_band,
    resolve_cover_bonuses,
)
from .bridges.world_bridge import is_tactical_intel_round_one
from .custom_classifier import classify_custom_combat_action
from .buildcraft_hooks import (
    compute_crit_damage_mult,
    resolve_on_hit_buildcraft_procs,
    resolve_on_kill_buildcraft_rewards,
)
from .formulas import (
    _resolve_base_weapon_ap,
    apply_elemental_reaction_on_hit,
    calculate_tactical_damage,
    compute_hit_chance,
    hydrate_enemy_dt_attrs,
    is_combat_target_wet,
    resolve_attack_roll,
    resolve_weapon_hit_damage_channel,
    try_inflict_status,
)
from .player_spells import (
    _foe_has_status_token,
    _is_cursed_or_undead_foe,
    _is_debuffed_foe,
    _strip_negative_statuses,
    apply_status_with_boss_surge,
    resolve_player_spell_action,
)
from .reconcile import _enemy_has_unsealed_tether, _is_bestiary_eligible_enemy
from .status_effects import (
    apply_status_effect,
    clear_hostile_statuses,
    extract_status_effect_modifiers,
    get_status_stat_modifiers,
    hydrate_weapon_coating,
    is_weapon_coating_status,
    normalize_status_effect,
)
from .targeting import apply_boss_cc_stagger_surge, update_threat_on_action
from .types import get_combatant_stat


def _is_incorporeal_target(target: Optional[Mapping[str, Any]]) -> bool:
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    return is_incorporeal_combatant(target)


def _extract_native_weapon_element(
    weapon_meta: Mapping[str, Any],
    attack_type: Optional[str] = None,
) -> Optional[str]:
    """Return canonical native elemental channel of a weapon before temporary imbue/coating."""
    if not isinstance(weapon_meta, Mapping):
        return None
    for raw_cand in (
        weapon_meta.get("anomalous_element"),
        (
            weapon_meta.get("elem_convert_type")
            if float(weapon_meta.get("elem_convert_pct", 0.0) or 0.0) > 0.0
            else None
        ),
    ):
        if raw_cand:
            canon = resolve_canonical_element(str(raw_cand))
            if canon in CANONICAL_ELEMENTS:
                return canon
    profiles = weapon_meta.get("attack_profiles") or {}
    all_types = list(weapon_meta.get("attack_types") or ())
    active_type = attack_type if (attack_type and attack_type in all_types) else (all_types[0] if all_types else attack_type)
    prof = profiles.get(active_type) if isinstance(profiles, Mapping) and active_type else None
    if isinstance(prof, Mapping) and prof.get("damage_type"):
        dt_low = str(prof["damage_type"]).strip().lower()
        if dt_low not in ("physical", "magical", "ballistic", "explosive", "energy", "none", ""):
            canon = resolve_canonical_element(dt_low)
            if canon in CANONICAL_ELEMENTS:
                return canon
    dmg_types = weapon_meta.get("damage_types")
    if isinstance(dmg_types, Mapping):
        for dt_k, dt_v in dmg_types.items():
            if float(dt_v or 0.0) <= 0.0:
                continue
            dt_low = str(dt_k or "").strip().lower()
            if dt_low in ("physical", "magical", "ballistic", "explosive", "energy", "none", ""):
                continue
            canon = resolve_canonical_element(dt_low)
            if canon in CANONICAL_ELEMENTS:
                return canon
    stat_mods = weapon_meta.get("stat_modifiers")
    if isinstance(stat_mods, Mapping):
        for sm_k, sm_v in stat_mods.items():
            if str(sm_k).endswith("_convert") and float(sm_v or 0.0) > 0.0:
                canon = resolve_canonical_element(str(sm_k).split("_", 1)[0].strip().lower())
                if canon in CANONICAL_ELEMENTS:
                    return canon
    from mechanics.items.mods import resolve_item_mod_bonuses

    resolved_mods = resolve_item_mod_bonuses(weapon_meta)
    mod_ec = resolved_mods.get("elem_convert") if isinstance(resolved_mods, Mapping) else None
    if isinstance(mod_ec, Mapping):
        for ec_k, ec_v in mod_ec.items():
            if ec_k and float(ec_v or 0.0) > 0.0:
                canon = resolve_canonical_element(str(ec_k).strip().lower())
                if canon in CANONICAL_ELEMENTS:
                    return canon
    return None


def _apply_status_or_boss_surge(
    target_obj: Dict[str, Any],
    status_tag: str,
    boss_telegraph_state: Dict[str, Any],
    combat_log: list[str],
    source: str = "player_action",
    source_attrs: Optional[Mapping[str, Any]] = None,
    use_try_inflict: bool = False,
    target_attrs: Optional[Mapping[str, Any]] = None,
    rng: Optional[random.Random] = None,
) -> bool:
    return bool(
        apply_status_with_boss_surge(
            target_obj,
            target_attrs,
            status_tag,
            boss_telegraph_state,
            combat_log,
            use_try_inflict=use_try_inflict,
            source=source,
            rng=rng,
            source_attrs=source_attrs,
        )
    )


_DISCREET_ITEM_ARCHETYPES: frozenset[str] = frozenset({"smoke_bomb", "blade_venom"})
_LOUD_THROWABLE_ARCHETYPES: frozenset[str] = frozenset({
    "incendiary_bomb",
    "cryo_flask",
    "arc_emp_grenade",
    "caustic_acid_flask",
    "consecrated_salt_bomb",
    "concussion_charge",
    "flashbang",
})
_UNARMED_WEAPON_ARCHETYPES: frozenset[str] = frozenset({"unarmed", "fists", "fist"})


def _resolve_item_now_abs_minute(session: Any) -> int:
    if isinstance(session, Mapping):
        return compute_abs_minute_day0(
            int(session.get("current_day") or 1),
            int(session.get("current_minute") or 0),
        )
    return 0


def _resolve_combat_item_target(
    action: Mapping[str, Any],
    party: Any,
    current_npcs: Any,
    living_allies: Any,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Resolve optional player or companion NPC target for combat Quick-Belt items."""
    act_t_type = str(action.get("target_type") or "self").strip().lower()
    act_t_name = str(action.get("target_name") or action.get("target_npc") or "").strip().lower()
    act_t_uid = action.get("target_user_id")
    healed_target_char: Optional[Dict[str, Any]] = None
    healed_target_npc: Optional[Dict[str, Any]] = None
    if act_t_type == "player" and (act_t_uid is not None or act_t_name):
        for p_entry in (party or []):
            pc = p_entry[0] if isinstance(p_entry, (tuple, list)) and p_entry else (p_entry if isinstance(p_entry, dict) else None)
            if not isinstance(pc, dict):
                continue
            if (act_t_uid is not None and pc.get("user_id") == act_t_uid) or (act_t_name and str(pc.get("name") or "").strip().lower() == act_t_name):
                healed_target_char = pc
                break
    elif act_t_type == "companion" and act_t_name:
        for ally in (living_allies or []):
            if isinstance(ally, dict) and str(ally.get("name") or "").strip().lower() == act_t_name:
                healed_target_npc = ally
                break
        if healed_target_npc is None:
            for npc in (current_npcs or []):
                if isinstance(npc, dict) and str(npc.get("name") or "").strip().lower() == act_t_name:
                    healed_target_npc = npc
                    break
    return healed_target_char, healed_target_npc


def _sync_companion_combat_target(
    target_npc: Optional[Dict[str, Any]],
    active_party_npcs: Any,
    current_npcs: Any,
    living_allies: Any,
) -> None:
    """Mirror Quick-Belt companion mutations across active_party_npcs, current_npcs, and living_allies."""
    if not isinstance(target_npc, dict):
        return
    c_name = str(target_npc.get("name") or "").strip().lower()
    if not c_name:
        return
    fields = ("hp", "mp", "temp_hp", "status_effects", "weapon_coating")
    for lst in (active_party_npcs, current_npcs, living_allies):
        for entry in (lst or ()):
            if not isinstance(entry, dict) or entry is target_npc:
                continue
            if str(entry.get("name") or "").strip().lower() != c_name:
                continue
            for fld in fields:
                if fld in target_npc:
                    entry[fld] = target_npc[fld]


def _has_bestiary_mastery_perk(ctx: Mapping[str, Any], target_enemy: Optional[Mapping[str, Any]]) -> bool:
    """Return True strictly when current session has Bestiary Mastery for an eligible `target_enemy`."""
    if not isinstance(target_enemy, Mapping):
        return False
    if (
        target_enemy.get("is_combat_sim_enemy")
        or target_enemy.get("is_sparring_monster")
        or target_enemy.get("sparring")
    ):
        return False
    if target_enemy.get("_bestiary_mastery_perk") is True:
        return True
    if target_enemy.get("_bestiary_mastery_perk") is False or target_enemy.get("_bestiary_mastery_checked"):
        return False
    sess_id = int(ctx.get("sess_id_cbt") or 0)
    if sess_id <= 0:
        return False
    from .simulation_room import is_session_in_combat_sim

    session_obj = ctx.get("session")
    if is_session_in_combat_sim(session_obj if isinstance(session_obj, dict) else None):
        return False

    genre_family = resolve_enemy_genre_family(str(ctx.get("scen_cbt") or "fantasy"))
    if not _is_bestiary_eligible_enemy(target_enemy, genre_family=genre_family):
        return False
    sp_id = str(target_enemy.get("species_id") or "").strip()
    if not sp_id:
        return False
    cache = ctx.get("_bestiary_mastery_cache")
    if not isinstance(cache, dict):
        cache = {}
        if isinstance(ctx, dict):
            ctx["_bestiary_mastery_cache"] = cache
    if sp_id not in cache:
        cache[sp_id] = bool(db.session_has_bestiary_mastery(sess_id, sp_id))
    return bool(cache[sp_id])


def _record_hit_affinity_reveal(
    target_enemy: Dict[str, Any],
    *,
    single_dtype: Optional[str] = None,
    single_subtype: Optional[str] = None,
    layered_packets: Optional[list[tuple[str, int, float]]] = None,
) -> None:
    """Reveal matched canonical weaknesses/resistances/immunities on `target_enemy` when struck."""
    if not isinstance(target_enemy, dict):
        return
    probes: list[str] = []
    if layered_packets:
        for pkt in layered_packets:
            if pkt and pkt[0]:
                probes.append(resolve_canonical_element(str(pkt[0])))
    if single_dtype:
        probes.append(resolve_canonical_element(str(single_dtype)))
    if single_subtype:
        probes.append(str(single_subtype).strip().lower())
    if not probes:
        return
    for src_key, dst_key in (
        ("weaknesses", "revealed_weaknesses"),
        ("resistances", "revealed_resistances"),
        ("immunities", "revealed_immunities"),
    ):
        known = {resolve_canonical_element(str(x)) for x in (target_enemy.get(src_key) or ()) if x}
        known_raw = {str(x).strip().lower() for x in (target_enemy.get(src_key) or ()) if x}
        matched = [p for p in probes if p in known or p in known_raw]
        if matched:
            existing = list(target_enemy.get(dst_key) or ())
            target_enemy[dst_key] = list(dict.fromkeys([*existing, *matched]))
    raw_hid_w = str(target_enemy.get("hidden_weakness") or "").strip()
    if raw_hid_w and raw_hid_w != "?":
        hid_canon = resolve_canonical_element(raw_hid_w)
        matched_hid = [p for p in probes if p == hid_canon or p == raw_hid_w.lower()]
        if matched_hid:
            existing_w = list(target_enemy.get("revealed_weaknesses") or ())
            target_enemy["revealed_weaknesses"] = list(dict.fromkeys([*existing_w, matched_hid[0]]))
            target_enemy["hidden_weakness_revealed"] = True


def _compute_layered_weapon_tactical_damage(
    *,
    attacker_attrs: Mapping[str, Any],
    defender_attrs: Mapping[str, Any],
    weapon_meta: Mapping[str, Any],
    armor_meta: Mapping[str, Any],
    tier: str,
    attacker_level: int,
    defender_max_hp: int,
    attack_type: Optional[str],
    stance: Optional[str],
    seasonal_combat_mods: Optional[Mapping[str, Any]],
    target_is_wet: bool,
    target_hp: Optional[int],
    native_elem: Optional[str],
    active_coat: Any,
    imbue_elem_active: str,
    is_anom_combat: bool,
    acting_char_data: Mapping[str, Any],
    target_enemy: Mapping[str, Any],
    base_ap_sum: float = 0.0,
) -> Tuple[Dict[str, Any], Dict[str, Any], int, Optional[list[tuple[str, int, float]]]]:
    """Compute tactical weapon damage with dual-element coating layering."""
    eff_meta = dict(weapon_meta)
    if imbue_elem_active and native_elem is None:
        eff_meta["elem_convert_type"] = imbue_elem_active
        eff_meta["elem_convert_pct"] = float((active_coat or {}).get("convert_pct", 1.0) or 1.0)

    tactical_res = calculate_tactical_damage(
        attacker_attrs=dict(attacker_attrs),
        defender_attrs=dict(defender_attrs),
        weapon_meta=eff_meta,
        armor_meta=dict(armor_meta),
        tier=tier,
        attacker_level=attacker_level,
        defender_max_hp=defender_max_hp,
        attack_type=attack_type,
        stance=stance,
        seasonal_combat_mods=seasonal_combat_mods,
        target_is_wet=target_is_wet,
        target_hp=target_hp,
    )
    dmg = int(tactical_res.get("damage", 0) or 0)
    layered_packets: Optional[list[tuple[str, int, float]]] = None
    if imbue_elem_active and native_elem is not None and tier in ("crit_success", "success"):
        canon_nat = resolve_canonical_element(native_elem)
        canon_imb = resolve_canonical_element(imbue_elem_active)
        if canon_nat == canon_imb:
            if dmg > 0:
                layered_packets = resolve_dual_element_weapon_layering(dmg, native_elem, imbue_elem_active)
                dmg = max(1, int(layered_packets[0][1]))
        else:
            imbue_weapon_meta = dict(eff_meta)
            imbue_weapon_meta["damage_types"] = {canon_imb: 1.0}
            imbue_weapon_meta["elem_convert_type"] = canon_imb
            imbue_weapon_meta["elem_convert_pct"] = 1.0
            imbue_weapon_meta["anomalous_element"] = canon_imb
            imbue_matchup = (
                compute_attribute_matchup_modifiers(canon_imb, dict(acting_char_data), dict(target_enemy))
                if is_anom_combat
                else {}
            )
            imbue_extra_ap = float(imbue_matchup.get("dt_pierce", 0.0) or 0.0)
            if base_ap_sum > 0.0 or imbue_extra_ap > 0.0:
                imbue_weapon_meta["armor_penetration"] = min(0.75, base_ap_sum + imbue_extra_ap)
            else:
                imbue_weapon_meta.pop("armor_penetration", None)
            raw_profs_l = eff_meta.get("attack_profiles") or {}
            if isinstance(raw_profs_l, Mapping) and raw_profs_l:
                imbue_weapon_meta["attack_profiles"] = {
                    pk: (dict(pv, damage_type=canon_imb) if isinstance(pv, Mapping) else pv)
                    for pk, pv in raw_profs_l.items()
                }
            tactical_imbue_res = calculate_tactical_damage(
                attacker_attrs=dict(attacker_attrs),
                defender_attrs=dict(defender_attrs),
                weapon_meta=imbue_weapon_meta,
                armor_meta=dict(armor_meta),
                tier=tier,
                attacker_level=attacker_level,
                defender_max_hp=defender_max_hp,
                attack_type=attack_type,
                stance=stance,
                seasonal_combat_mods=seasonal_combat_mods,
                target_is_wet=target_is_wet,
                target_hp=target_hp,
            )
            p0_dmg = (
                resolve_dual_element_weapon_layering(dmg, native_elem, imbue_elem_active)[0][1]
                if dmg > 0
                else 0
            )
            imbue_full_dmg = int(tactical_imbue_res.get("damage", 0) or 0)
            p1_dmg = (
                resolve_dual_element_weapon_layering(imbue_full_dmg, native_elem, imbue_elem_active)[1][1]
                if imbue_full_dmg > 0
                else 0
            )
            layered_packets = [(canon_nat, p0_dmg, 1.0), (canon_imb, p1_dmg, 1.0)]
            dmg = max(0, p0_dmg + p1_dmg)
    return tactical_res, eff_meta, dmg, layered_packets


def _apply_layered_elemental_reactions(
    *,
    target_enemy: Dict[str, Any],
    layered_packets: Optional[list[tuple[str, int, float]]],
    single_dtype: str,
    single_subtype: Optional[str],
    actual_dmg: int,
    target_attrs: Mapping[str, Any],
    weather_applies_wet: bool,
    boss_telegraph_state: Dict[str, Any],
    combat_log: list[str],
    rng: Optional[random.Random],
    apply_damage_to_enemy: Any,
    source_attrs: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Run single-channel or per-packet elemental reactions and merge results."""
    if actual_dmg <= 0:
        return None
    if layered_packets and len(layered_packets) > 1:
        merged_rx: Optional[Dict[str, Any]] = None
        for pkt_elem, pkt_dmg, _ in layered_packets:
            if pkt_dmg <= 0 or target_enemy.get("hp", 0) <= 0:
                continue
            pkt_rx = apply_elemental_reaction_on_hit(
                target_enemy,
                pkt_elem,
                pkt_dmg,
                target_attrs=target_attrs,
                attack_subtype=single_subtype,
                weather_applies_wet=weather_applies_wet,
                boss_telegraph_state=boss_telegraph_state,
                combat_log=combat_log,
                rng=rng,
                source="elemental_reaction",
                apply_bonus_damage=lambda bd: apply_damage_to_enemy(target_enemy, int(bd)),
                source_attrs=source_attrs,
            )
            if pkt_rx:
                if merged_rx is None:
                    merged_rx = dict(pkt_rx)
                else:
                    merged_rx["skip_signature_ailment"] = bool(merged_rx.get("skip_signature_ailment")) or bool(pkt_rx.get("skip_signature_ailment"))
                    merged_rx["bonus_stability_shred_pct"] = float(merged_rx.get("bonus_stability_shred_pct", 0.0) or 0.0) + float(pkt_rx.get("bonus_stability_shred_pct", 0.0) or 0.0)
                    if pkt_rx.get("bonus_damage_applied"):
                        merged_rx["bonus_damage_applied"] = True
                        merged_rx["applied_bonus_damage"] = int(merged_rx.get("applied_bonus_damage", 0) or 0) + int(pkt_rx.get("applied_bonus_damage", 0) or 0)
        return merged_rx
    return apply_elemental_reaction_on_hit(
        target_enemy,
        single_dtype,
        actual_dmg,
        target_attrs=target_attrs,
        attack_subtype=single_subtype,
        weather_applies_wet=weather_applies_wet,
        boss_telegraph_state=boss_telegraph_state,
        combat_log=combat_log,
        rng=rng,
        source="elemental_reaction",
        apply_bonus_damage=lambda bd: apply_damage_to_enemy(target_enemy, int(bd)),
        source_attrs=source_attrs,
    )


def _maybe_apply_poise_shred_stagger(
    *,
    is_anom_combat: bool,
    reaction_superseded: bool,
    poise_stag_ch: float,
    actual_dmg: int,
    target_enemy: Dict[str, Any],
    enemy_attrs: Mapping[str, Any],
    boss_telegraph_state: Dict[str, Any],
    combat_log: list[str],
    acting_char_name: str,
    player_attrs: Mapping[str, Any],
    rng: Any,
) -> None:
    if (
        not is_anom_combat
        and not reaction_superseded
        and poise_stag_ch > 0.0
        and actual_dmg > 0
        and target_enemy.get("hp", 0) > 0
        and rng.random() < poise_stag_ch
    ):
        poise_applied = apply_status_with_boss_surge(
            target_enemy,
            enemy_attrs,
            "Staggered [1 turn]",
            boss_telegraph_state,
            combat_log,
            use_try_inflict=True,
            source="poise_shred",
            rng=rng if isinstance(rng, random.Random) else None,
            source_attrs=player_attrs,
        )
        if poise_applied:
            combat_log.append(
                f"💥 **{acting_char_name}**'s heavy poise-shredding blow **Staggered** **{target_enemy['name']}**!"
            )


def _has_coatable_weapon(
    target_actor: Mapping[str, Any],
    *,
    target_weapon_item: Any = None,
    target_weapon_meta: Optional[Mapping[str, Any]] = None,
    is_npc: bool = False,
) -> bool:
    """Return True if target has a coatable equipped weapon (any weapon including ranged/bow/catalyst; bare unarmed fists rejected)."""
    if bool(target_actor.get("is_unarmed")):
        return False
    if is_npc:
        npc_wpn = target_actor.get("equipped_weapon") or target_actor.get("weapon") or target_actor.get("main_weapon")
        if isinstance(npc_wpn, Mapping):
            arch = str(npc_wpn.get("archetype") or "").strip().lower()
            nm_low = str(npc_wpn.get("name") or "").strip().lower()
            if arch in _UNARMED_WEAPON_ARCHETYPES or nm_low in ("unarmed", "bare fists", "fists", "none"):
                return False
            return True
        if isinstance(npc_wpn, str) and npc_wpn.strip().lower() in ("unarmed", "bare fists", "fists", "none"):
            return False
        if "has_weapon" in target_actor and not target_actor.get("has_weapon"):
            return False
        return True
    if not isinstance(target_weapon_item, Mapping):
        return False
    arch = str((target_weapon_meta or {}).get("archetype") or target_weapon_item.get("archetype") or "").strip().lower()
    if arch in _UNARMED_WEAPON_ARCHETYPES:
        return False
    nm_low = str(target_weapon_item.get("name") or "").strip().lower()
    if not arch and nm_low in ("unarmed", "bare fists", "fists"):
        return False
    return True


def _compute_item_temp_hp(meta_norm: Mapping[str, Any], target_max_hp: int) -> int:
    raw_temp = int(meta_norm.get("temp_hp") or 0)
    pct_temp = float(meta_norm.get("temp_hp_pct") or 0.0)
    if raw_temp <= 0 and pct_temp <= 0.0:
        return 0
    return max(raw_temp, int(round(pct_temp * max(1, target_max_hp))))


def _summarize_modifier_notes(modifiers: Mapping[str, Any]) -> list[str]:
    notes: list[str] = []
    if modifiers.get("dt_flat"):
        notes.append(f"+{int(modifiers['dt_flat'])} DT")
    if modifiers.get("dr_add"):
        notes.append(f"+{int(round(float(modifiers['dr_add']) * 100))}% DR")
    if modifiers.get("atk_mult"):
        notes.append(f"+{int(round(float(modifiers['atk_mult']) * 100))}% ATK")
    if modifiers.get("matk_mult"):
        notes.append(f"+{int(round(float(modifiers['matk_mult']) * 100))}% MATK")
    if modifiers.get("eva_flat"):
        notes.append(f"+{int(modifiers['eva_flat'])}% EVA")
    if modifiers.get("acc_flat"):
        notes.append(f"+{int(modifiers['acc_flat'])} ACC")
    if modifiers.get("macc_flat"):
        notes.append(f"+{int(modifiers['macc_flat'])} MACC")
    if modifiers.get("crit_flat"):
        notes.append(f"+{int(round(float(modifiers['crit_flat'])))}% Crit")
    if modifiers.get("init_flat"):
        notes.append(f"+{int(modifiers['init_flat'])} INIT")
    if modifiers.get("hp_regen"):
        notes.append(f"+{int(modifiers['hp_regen'])} HP/r")
    if modifiers.get("mp_regen"):
        notes.append(f"+{int(modifiers['mp_regen'])} MP/r")
    elem_dr = modifiers.get("elem_dr")
    if isinstance(elem_dr, Mapping):
        for wk, wv in elem_dr.items():
            fv = float(wv or 0.0)
            if fv != 0.0:
                notes.append(f"+{int(round(fv * 100))}% {str(wk).replace('_', ' ').title()}")
    status_res = modifiers.get("status_res")
    if isinstance(status_res, Mapping) and status_res:
        max_sr = max(int(v or 0) for v in status_res.values())
        if max_sr > 0:
            notes.append(f"+{max_sr}% Status Res")
    return notes


def _apply_combat_item_buffs_and_barrier(
    tgt_actor: Dict[str, Any],
    *,
    tgt_name: str,
    item_obj: Mapping[str, Any],
    meta_norm: Mapping[str, Any],
    parsed_item: Mapping[str, Any],
    target_max_hp: int,
    now_abs_min: int,
    is_npc: bool,
    item_notes: list[str],
    ctx: Dict[str, Any],
) -> None:
    thp_val = _compute_item_temp_hp(meta_norm, target_max_hp)
    if thp_val > 0:
        tgt_actor["temp_hp"] = max(int(tgt_actor.get("temp_hp", 0) or 0), thp_val)
        item_notes.append(f"+{thp_val} Barrier")

    has_buff_payload = bool(
        parsed_item.get("buffs")
        or meta_norm.get("ward_cluster")
        or meta_norm.get("status_res")
        or (thp_val > 0 and meta_norm.get("buff_slot") == "elixir")
    )
    if not has_buff_payload:
        return
    eff_inst = build_consumable_status_instance(item_obj, now_abs_minute=now_abs_min, source="consumable")
    if eff_inst is None:
        return
    if thp_val > 0:
        eff_inst.setdefault("metadata", {})["temp_hp"] = thp_val
    updated_effs, _ = apply_slotted_consumable_status(list(tgt_actor.get("status_effects") or []), eff_inst)
    tgt_actor["status_effects"] = updated_effs
    if not is_npc:
        ctx.setdefault("player_status_sync_by_name", {})[tgt_name] = list(updated_effs)
        ctx.setdefault("player_status_replace_names", set()).add(tgt_name)
    mod_notes = _summarize_modifier_notes(eff_inst.get("metadata", {}).get("modifiers", {}))
    dur_val = int(eff_inst.get("remaining_duration") or 0)
    if mod_notes:
        item_notes.append(f"Gained **{', '.join(mod_notes)}** for {dur_val} turns")


def _maybe_trigger_campus_explosive_panic(
    ctx: Dict[str, Any],
    session: Any,
    scen_sp: str,
    enemies: list[Dict[str, Any]],
    current_npcs: list[Dict[str, Any]],
    acting_char_name: str,
    item_display_name: str,
    item_arch_id: str,
    combat_log: list[str],
) -> None:
    """Mirror player_spells.py campus witness panic for loud throwables/flashbangs on non-sparring public campus fights."""
    if item_arch_id in _DISCREET_ITEM_ARCHETYPES:
        return
    if not isinstance(session, dict) or not scenario_data.is_anomalous_high_school_scenario(scen_sp):
        return
    is_sparring_bout = bool(ctx.get("is_non_lethal_active")) or any(
        isinstance(e, dict) and e.get("sparring") for e in enemies
    )
    if is_sparring_bout:
        return
    loc_low = " ".join(
        str(session.get(k) or "")
        for k in ("current_node_id", "current_location", "location", "focal_point")
    ).strip().lower()
    on_campus = any(
        w in loc_low
        for w in ("school", "academy", "campus", "classroom", "hallway", "courtyard", "cafeteria", "gym")
    )
    if not on_campus:
        return
    from mechanics.characters.rosters.anomalous_npc_tags import TAG_CIVILIAN, classify_anomalous_npc_tag

    sess_id_sc = int(session.get("id") or ctx.get("sess_id_cbt") or 0)
    civ_witnesses = [
        n for n in (current_npcs or [])
        if isinstance(n, dict) and classify_anomalous_npc_tag(n, session_id=sess_id_sc, scen_key=scen_sp) == TAG_CIVILIAN
    ]
    if not civ_witnesses:
        return
    panic_ev = {
        "type": "school_civilian_panic",
        "actor": acting_char_name,
        "item_name": item_display_name,
        "archetype_id": item_arch_id,
    }
    session.setdefault("_school_civilian_panic_events", []).append(panic_ev)
    ctx["school_civilian_panic"] = True
    _alert_ov = apply_combat_acoustic_alert(
        session,
        50,
        location_node_id=str(session.get("current_node_id") or ""),
        persist_db=False,
    )
    if _alert_ov is not None:
        ctx["_combat_acoustic_dirty"] = True
        if isinstance(session.get("stealth_state"), dict):
            ctx["_combat_stealth_state"] = dict(session["stealth_state"])
    combat_log.append(
        f"😱 **CAMPUS WITNESS PANIC!** Unawakened bystanders recoiled in alarm at **{acting_char_name}**'s **{item_display_name}** detonation!"
    )


def _apply_damage_with_sparring_floor(
    foe: Dict[str, Any],
    dmg: int,
    apply_damage_to_enemy: Any,
    *,
    is_non_lethal_active: bool,
) -> int:
    pre_hp = int(foe.get("hp", 0) or 0)
    capped_dmg = int(dmg)
    is_sparring = bool(is_non_lethal_active or foe.get("sparring"))
    if pre_hp > 0 and is_sparring:
        capped_dmg = min(capped_dmg, max(0, pre_hp - 1))
    applied = int(apply_damage_to_enemy(foe, capped_dmg))
    if pre_hp > 0 and is_sparring and int(foe.get("hp", 0) or 0) < 1:
        foe["hp"] = 1
        foe["is_subdued_ready"] = True
    return applied


def _is_flee_action(action: Dict[str, Any], c_type: str) -> bool:
    lbl_low = str(action.get("label") or "").lower()
    return bool(
        c_type == "EVADE_TACTICAL_FLEE"
        or action.get("action_category") == "flee"
        or action.get("action_class") == "flee"
        or "flee" in lbl_low
        or "disengage" in lbl_low
    )


def _record_step_hit(
    ctx: Dict[str, Any],
    attacker: Dict[str, Any],
    target: Dict[str, Any],
    damage: int,
    *,
    is_weapon_attack: bool = False,
    pips_already_updated: bool = False,
) -> None:
    ctx.setdefault("_step_hits", []).append(
        {
            "attacker": attacker,
            "target": target,
            "result": {
                "hit": True,
                "damage": int(damage or 0),
                "is_weapon_attack": is_weapon_attack,
                "skip_stability_shred": True,
            },
            "pips_already_updated": pips_already_updated,
        }
    )


def _resolve_acting_combat_inventory(
    acting_char_data: Mapping[str, Any],
    acting_user_id: Any,
    party: Any,
    sess_id_cbt: Any,
) -> list[dict[str, Any]]:
    """Collect the acting character's carried inventory without hitting DB unnecessarily."""
    for key in ("inventory", "_preloaded_inventory"):
        raw_inv = acting_char_data.get(key)
        if isinstance(raw_inv, list):
            return [it for it in raw_inv if isinstance(it, dict)]
    if party:
        for p_entry in party:
            if not isinstance(p_entry, (tuple, list)) or len(p_entry) < 2 or not isinstance(p_entry[1], list):
                continue
            p_char = p_entry[0] if isinstance(p_entry[0], dict) else {}
            if p_char is acting_char_data or (
                acting_user_id is not None and p_char.get("user_id") == acting_user_id
            ):
                return [it for it in p_entry[1] if isinstance(it, dict)]
    if acting_user_id:
        try:
            rows = db.call_with_supported_kwargs(db.get_inventory, acting_user_id, session_id=sess_id_cbt)
            if isinstance(rows, list):
                return [it for it in rows if isinstance(it, dict)]
        except Exception:
            pass
    return []


def _match_actor_owned_spell_for_combat(
    spell_hint: Any,
    acting_char_data: Mapping[str, Any],
    *,
    session: Optional[Mapping[str, Any]] = None,
    equipped_list: tuple[Any, ...] | list[Any] = (),
) -> Optional[str]:
    """Strictly match a `spell_hint` (exact case-insensitive ID or name) against owned/innate actor spells."""
    hint_raw = str(spell_hint or "").strip()
    if not hint_raw:
        return None
    hint_low = hint_raw.lower()
    hint_canon = canonicalize_spell_id(hint_raw).lower()

    skill_prog = db.get_skill_progress(dict(acting_char_data)) if isinstance(acting_char_data, Mapping) else {}
    owned_entries: list[tuple[str, str]] = []
    seen_ids: set[str] = set()

    def _register_spell_entry(raw_id: Any, sp_dict: Optional[Mapping[str, Any]] = None) -> None:
        sid = str(raw_id or (sp_dict.get("id") if isinstance(sp_dict, Mapping) else "") or "").strip()
        if not sid:
            return
        canon = canonicalize_spell_id(sid)
        sp_def = (
            dict(sp_dict)
            if isinstance(sp_dict, Mapping)
            else (
                get_actor_spell(canon, skill_prog)
                or get_spell(canon)
                or get_spell(sid)
                or (
                    session.get("procedural_spells", {}).get(canon)
                    if isinstance(session, Mapping) and isinstance(session.get("procedural_spells"), Mapping)
                    else None
                )
            )
        )
        sp_name = str((sp_def or {}).get("name") or "").strip()
        eff_id = str((sp_def or {}).get("id") or canon or sid)
        if eff_id not in seen_ids:
            seen_ids.add(eff_id)
            owned_entries.append((eff_id, sp_name))
        if sid != eff_id:
            owned_entries.append((sid, sp_name))

    raw_learned = acting_char_data.get("learned_spells")
    if isinstance(raw_learned, str) and raw_learned.strip().startswith("["):
        try:
            import json as _sp_json

            raw_learned = _sp_json.loads(raw_learned)
        except (ValueError, TypeError):
            raw_learned = []
    for raw_sp_list in (raw_learned, acting_char_data.get("spells")):
        if isinstance(raw_sp_list, (list, tuple, set)):
            for entry in raw_sp_list:
                if isinstance(entry, Mapping):
                    _register_spell_entry(entry.get("id"), entry)
                elif entry:
                    _register_spell_entry(entry)

    for prog_key in ("innate_spells", "equipped_relic_spells", "equipped_granted_spells", "awakened_spells"):
        raw_p_list = skill_prog.get(prog_key) if isinstance(skill_prog, Mapping) else None
        if isinstance(raw_p_list, (list, tuple, set)):
            for sid in raw_p_list:
                if sid:
                    _register_spell_entry(sid)

    for eq_it in (equipped_list or ()):
        if not isinstance(eq_it, Mapping):
            continue
        eq_meta = parse_equipment_metadata(dict(eq_it)) or {}
        g_sp = eq_meta.get("granted_spell")
        g_id = eq_meta.get("granted_spell_id") or (g_sp.get("id") if isinstance(g_sp, Mapping) else None)
        if g_id:
            _register_spell_entry(g_id, g_sp if isinstance(g_sp, Mapping) else None)

    scen = str((session or {}).get("scenario") or acting_char_data.get("scenario") or "fantasy")
    if scenario_data.is_anomalous_incursions_scenario(scen) and (
        acting_char_data.get("attribute")
        or acting_char_data.get("combat_archetype")
        or acting_char_data.get("ability_medium")
        or (isinstance(skill_prog, Mapping) and skill_prog.get("innate_spells"))
    ):
        try:
            from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids

            def_a, def_ar, def_m = derive_default_3axis(
                char_class=str(acting_char_data.get("char_class") or ""),
                seed=acting_char_data.get("name"),
            )
            for k_sid in build_awakened_kit_ids(
                acting_char_data.get("attribute") or def_a,
                acting_char_data.get("combat_archetype") or def_ar,
                acting_char_data.get("ability_medium") or def_m,
            ):
                _register_spell_entry(k_sid)
        except Exception:
            pass

    for eff_id, sp_name in owned_entries:
        eff_low = eff_id.lower()
        if hint_low == eff_low or hint_canon == eff_low:
            return eff_id
        if sp_name and hint_low == sp_name.lower():
            return eff_id
    return None


def _match_quick_belt_consumable_for_combat(
    item_hint: Any,
    acting_inv: list[dict[str, Any]],
    *,
    matched_item: Optional[Mapping[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Strictly match a carried Quick-Belt consumable without hijacking mundane combat prose."""
    qb_items = [
        it
        for it in (acting_inv or ())
        if isinstance(it, dict) and not it.get("equipped") and is_combat_quick_belt_consumable(it)
    ]
    if not qb_items:
        return None
    if isinstance(matched_item, Mapping):
        m_id = matched_item.get("id")
        if m_id is not None:
            for it in qb_items:
                if it.get("id") == m_id:
                    return it
        m_name = str(matched_item.get("name") or "").strip().lower()
        if m_name:
            for it in qb_items:
                if str(it.get("name") or "").strip().lower() == m_name:
                    return it

    hint_raw = str(item_hint or "").strip().lower()
    hint_clean = re.sub(
        r"^(?:(?:a|an|the|my|some|swój|swoją|swoje|dein|deine|deinen|ein|eine|einen)\s+)+",
        "",
        hint_raw,
        flags=re.IGNORECASE,
    ).strip()
    if not hint_clean:
        return None

    for it in qb_items:
        it_name_low = str(it.get("name") or "").strip().lower()
        if it_name_low and it_name_low == hint_clean:
            return it

    hint_tokens = [
        t
        for t in re.findall(r"[^\W_]+", hint_clean, re.UNICODE)
        if len(t) >= 3 or any("\u4e00" <= ch <= "\u9fff" for ch in t)
    ]
    if not hint_tokens:
        return None

    overlaps: list[dict[str, Any]] = []
    for it in qb_items:
        it_name_low = str(it.get("name") or "").strip().lower()
        if not it_name_low:
            continue
        is_cjk_it = any("\u4e00" <= ch <= "\u9fff" for ch in it_name_low)
        matched_it = (
            (it_name_low in hint_clean)
            if is_cjk_it
            else bool(
                re.search(
                    rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(it_name_low)}(?![a-zA-Z0-9\u00C0-\u024F])",
                    hint_clean,
                )
            )
        )
        if matched_it:
            overlaps.append(it)
    if len(overlaps) == 1:
        return overlaps[0]
    return None


def resolve_player_step(
    ctx: Dict[str, Any],
    player_char: Optional[Dict[str, Any]] = None,
    action: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute one single player action step (usable by the interleaved Dynamic-Initiative round engine)."""
    session = ctx["session"]
    party = ctx["party"]
    actions = ctx["actions"]
    enemies = ctx["enemies"]
    living_allies = ctx["living_allies"]
    current_npcs = ctx["current_npcs"]
    primary_char = ctx["acting_char_data"]
    acting_char_data = player_char if isinstance(player_char, dict) else primary_char
    is_primary_player = acting_char_data is primary_char
    acting_char_name = str(acting_char_data.get("name") or ctx.get("acting_char_name") or "Hero")
    player_luk_val = int(
        acting_char_data.get("luk", ctx.get("player_luk_val", 5))
        if acting_char_data.get("luk") is not None
        else ctx.get("player_luk_val", 5)
    )
    is_anom_combat = ctx["is_anom_combat"]
    sess_id_cbt = ctx["sess_id_cbt"]
    combat_log = ctx["combat_log"]
    player_damage_by_name = ctx["player_damage_by_name"]
    player_heal_by_name = ctx["player_heal_by_name"]
    player_mp_change_by_name = ctx["player_mp_change_by_name"]
    threat_matrix = ctx["threat_matrix"]
    sticky_taunts = ctx["sticky_taunts"]
    boss_telegraph_state = ctx["boss_telegraph_state"]
    surrendered_enemies = ctx["surrendered_enemies"]
    surrendered_enemy_dicts = ctx["surrendered_enemy_dicts"]
    fled_enemies = ctx["fled_enemies"]
    items_consumed_this_turn = ctx["items_consumed_this_turn"]
    is_non_lethal_active = ctx["is_non_lethal_active"]
    apply_damage_to_enemy = ctx["apply_damage_to_enemy"]
    register_kill = ctx["register_kill"]
    _rng = ctx.get("rng") if ctx.get("rng") is not None else random
    combat_ctx = ctx.get("combat_context")
    step_hits_start = len(ctx.get("_step_hits") or ())

    # Save primary ctx slots when executing a secondary player step
    saved_primary_ctx: Dict[str, Any] = {}
    if not is_primary_player:
        for k in (
            "acting_char_data", "acting_char_name", "acting_user_id", "player_luk_val",
            "action", "player_weapon", "player_armor", "player_attrs", "anom_passives",
            "weapon_item", "c_type", "is_vanished", "p_attr", "p_arch", "p_med",
            "pips_map", "uid_pip_key", "turn_hit_landed", "turn_triggered_break",
            "turn_extra_pips", "turn_cast_ultimate",
        ):
            if k in ctx:
                saved_primary_ctx[k] = ctx[k]

    acting_user_id = acting_char_data.get("user_id")
    preloaded_eq = session.get("_preloaded_equipment_by_uid") if isinstance(session, dict) else None
    acting_uid_int = int(acting_user_id or 0) if acting_user_id else 0
    if acting_uid_int and isinstance(preloaded_eq, dict) and acting_uid_int in preloaded_eq:
        player_equip = preloaded_eq[acting_uid_int] or {}
    else:
        player_equip = (
            db.call_with_supported_kwargs(
                db.get_equipment,
                acting_user_id,
                char=acting_char_data,
                session_id=sess_id_cbt,
            )
            if acting_user_id
            else {}
        )
    equipped_list = [item for item in player_equip.values() if item] if player_equip else []

    if action is None:
        action = actions[0] if actions else {"choice_type": "MELEE_ATTACK", "label": "Attack"}
    orig_action = action
    _custom_txt_p = str(action.get("custom_action_text") or "").strip()
    _custom_classified: Optional[Dict[str, Any]] = None
    if _custom_txt_p:
        _room_props_cls = _load_room_props_list(session)
        _p_lang = (
            str((session or {}).get("narration_language") or (session or {}).get("language") or "en")
            if isinstance(session, dict)
            else "en"
        )
        _cls_inv = _resolve_acting_combat_inventory(acting_char_data, acting_user_id, party, sess_id_cbt)
        _custom_classified = classify_custom_combat_action(
            _custom_txt_p,
            language=_p_lang,
            inventory_items=_cls_inv,
            room_props=_room_props_cls,
        )
        _cls_cm = str(_custom_classified.get("cast_mode") or "").strip().lower()
        _cm_locked = bool(action.get("cast_mode_locked"))
        _existing_cm = str(action.get("cast_mode") or "").strip().lower()
        _has_spell_or_magic = bool(
            action.get("spell_id") or action.get("choice_type") in ("MAGIC_SPELL", "MAGIC_ATTACK")
        )
        if _has_spell_or_magic and _cls_cm in ("snap", "standard", "overcast") and not _cm_locked and _existing_cm in ("", "standard"):
            action = dict(action)
            action["cast_mode"] = _cls_cm
        if not action.get("spell_id"):
            _sp_hint = _custom_classified.get("spell_hint") or _custom_classified.get("matched_spell_id")
            _matched_sid = (
                _match_actor_owned_spell_for_combat(
                    _sp_hint,
                    acting_char_data,
                    session=session if isinstance(session, Mapping) else None,
                    equipped_list=equipped_list,
                )
                if _sp_hint
                else None
            )
            if _matched_sid:
                action = dict(action)
                action["spell_id"] = _matched_sid
                action["choice_type"] = "MAGIC_SPELL"
                action["action_category"] = "magic"
                action["stat"] = "INT"
                if _cls_cm in ("snap", "standard", "overcast") and not _cm_locked and _existing_cm in ("", "standard"):
                    action["cast_mode"] = _cls_cm
        if (
            not action.get("spell_id")
            and not action.get("item_id")
            and _custom_classified.get("consumable_verb")
            and (_custom_classified.get("item_hint") or _custom_classified.get("matched_item"))
        ):
            _qb_match = _match_quick_belt_consumable_for_combat(
                _custom_classified.get("item_hint"),
                _cls_inv,
                matched_item=_custom_classified.get("matched_item"),
            )
            if _qb_match is not None:
                action = dict(action)
                action["item_id"] = _qb_match.get("id")
                action["item"] = _qb_match
                action["item_name"] = _qb_match.get("name")
                action["action_type"] = "quick_belt_item"
                action["stat"] = "ITEM"

    is_quick_belt_action = bool(
        str(action.get("action_type") or "").strip().lower() == "quick_belt_item"
        or action.get("quick_belt_item")
        or action.get("is_quick_belt")
    )
    if is_quick_belt_action:
        qb_val = action.get("quick_belt_item")
        eff_qb_item = action.get("item") or (qb_val if isinstance(qb_val, dict) else None)
        if not eff_qb_item and isinstance(qb_val, str) and qb_val.strip():
            qb_low = qb_val.strip().lower()
            for p_entry in (party or []):
                if isinstance(p_entry, (tuple, list)) and len(p_entry) > 1 and isinstance(p_entry[1], list):
                    p_match = next(
                        (itm for itm in p_entry[1] if isinstance(itm, dict) and str(itm.get("name") or "").strip().lower() == qb_low),
                        None,
                    )
                    if p_match is not None:
                        eff_qb_item = p_match
                        break
        action = dict(action)
        action["stat"] = "ITEM"
        if eff_qb_item is not None:
            action["item"] = eff_qb_item
            action.setdefault("item_name", eff_qb_item.get("name"))
    main_weapon_item = (player_equip.get("Main Weapon") or player_equip.get("Weapon")) if player_equip else None
    offhand_weapon_item = player_equip.get("Off-Hand Weapon") if player_equip else None
    use_offhand_slot = action.get("weapon_slot") == "Off-Hand Weapon" and offhand_weapon_item is not None
    weapon_item = offhand_weapon_item if use_offhand_slot else (main_weapon_item or offhand_weapon_item)
    armor_item = player_equip.get("Armor") if player_equip else None

    if use_offhand_slot and isinstance(offhand_weapon_item, dict) and isinstance(main_weapon_item, dict):
        # Compute active-hand weapon_mult, magic_weapon_mult, and tier from the Off-Hand Weapon
        # while keeping both weapons equipped so dual_wield synergy remains active.
        equipped_list_for_calc = [
            (
                {**offhand_weapon_item, "slot": "Main Weapon"}
                if item is offhand_weapon_item
                else ({**main_weapon_item, "slot": "Off-Hand Weapon"} if item is main_weapon_item else item)
            )
            for item in equipped_list
        ]
    else:
        equipped_list_for_calc = equipped_list

    player_weapon = parse_equipment_metadata(weapon_item) if weapon_item else {}
    player_armor = parse_equipment_metadata(armor_item) if armor_item else {}
    alive_non_summon_p = [
        a for a in (living_allies or ())
        if isinstance(a, Mapping)
        and int(a.get("hp", a.get("max_hp", 1)) or 0) > 0
        and not a.get("is_summon")
        and not a.get("is_autonomous_construct")
    ]
    is_solo_p = len(alive_non_summon_p) <= 1
    apex_state = session.setdefault("_attribute_apex_state", {}) if isinstance(session, dict) else {}
    player_attrs = calculate_combat_attributes(
        acting_char_data,
        equipped_list_for_calc,
        scenario=session.get("scenario", "fantasy"),
        allow_non_combat=True,
        session_id=sess_id_cbt,
        actor_role="player",
        is_solo=is_solo_p,
    )
    if not is_solo_p:
        _party_aura = resolve_party_command_aura(
            alive_non_summon_p,
            scenario=session.get("scenario", "fantasy"),
            session=session,
            exclude_actor_id=id(acting_char_data),
            exclude_user_id=acting_user_id,
        )
        if float(_party_aura.get("atk_mult_bonus", 0.0) or 0.0) > 0.0:
            player_attrs["atk"] = max(1, int(round(player_attrs.get("atk", 15) * (1.0 + float(_party_aura["atk_mult_bonus"])))))
        if float(_party_aura.get("matk_mult_bonus", 0.0) or 0.0) > 0.0:
            player_attrs["matk"] = max(1, int(round(player_attrs.get("matk", 15) * (1.0 + float(_party_aura["matk_mult_bonus"])))))
        if int(_party_aura.get("acc_bonus", 0) or 0) > 0:
            player_attrs["acc"] = int(player_attrs.get("acc", 66)) + int(_party_aura["acc_bonus"])
        if int(_party_aura.get("macc_bonus", 0) or 0) > 0:
            player_attrs["macc"] = int(player_attrs.get("macc", 66)) + int(_party_aura["macc_bonus"])
    player_attrs["combat_turn"] = session.get("combat_turn", 1)
    if any(t in player_attrs.get("tags", []) for t in ("precision", "optics", "hud", "smart_link")):
        player_attrs["acc"] += 5

    eff_max_hp = max(1, int(player_attrs.get("effective_max_hp") or acting_char_data.get("max_hp", 100) or 100))
    eff_max_mp = max(0, int(player_attrs.get("effective_max_mp") if player_attrs.get("effective_max_mp") is not None else acting_char_data.get("max_mp", 50)))
    eff_caps_map = ctx.setdefault("effective_caps_by_name", {})
    if equipped_list_for_calc or acting_char_name not in eff_caps_map:
        eff_caps_map[acting_char_name] = (eff_max_hp, eff_max_mp)
    else:
        eff_max_hp, eff_max_mp = eff_caps_map[acting_char_name]

    # Single-owner status accuracy routing: keep accuracy_mult (Blinded) and accuracy_bonus separate
    # for compute_hit_chance(); do NOT bake unbracketed accuracy_bonus into player_attrs["acc"].
    p_mods = get_status_stat_modifiers(acting_char_data)
    if p_mods.get("damage_dealt_mult", 1.0) != 1.0:
        d_mult = float(p_mods["damage_dealt_mult"])
        player_attrs["atk"] = max(1, int(round(player_attrs.get("atk", 15) * d_mult)))
        player_attrs["matk"] = max(1, int(round(player_attrs.get("matk", 15) * d_mult)))

    anom_passives: dict = dict(player_attrs.get("anomalous_passives") or {})
    if is_anom_combat and not anom_passives:
        try:
            anom_passives = aggregate_equipped_anomalous_passives(player_equip)
            if anom_passives.get("elemental_amp"):
                player_attrs["elemental_amp"] = dict(anom_passives["elemental_amp"])
        except Exception:
            anom_passives = {}
    seasonal_cmods = ctx.get("seasonal_combat_modifiers") or {}
    if is_anom_combat and isinstance(session, dict):
        try:
            from mechanics.world.anomalies.sites.domain_rules import (
                apply_domain_modifiers_to_combat_attrs,
                evaluate_turn_domain_effects,
            )
            domain_res_p = session.get("_active_anomalous_domain")
            if not isinstance(domain_res_p, dict) and session.get("current_location"):
                domain_res_p = evaluate_turn_domain_effects(
                    int(session.get("id") or 0),
                    session,
                    [(acting_char_data, [])],
                    persist_db=False,
                    is_retry=True,
                )
            if isinstance(domain_res_p, dict) and domain_res_p.get("active"):
                apply_domain_modifiers_to_combat_attrs(
                    player_attrs,
                    domain_res_p,
                    include_ambient_element_amp=not bool(seasonal_cmods.get("absorbs_site_ambient_amps")),
                )
        except Exception:
            pass

    _has_low_light = (
        bool(player_attrs.get("low_light_mitigation"))
        if "low_light_mitigation" in player_attrs
        else ("low_light_mitigation" in (player_attrs.get("gear_tags") or ()))
    )
    ranged_per_delta = int(seasonal_cmods.get("ranged_per_delta") or 0) if isinstance(seasonal_cmods, dict) else 0
    if ranged_per_delta < 0 and not _has_low_light and (
        str(action.get("attack_type") or "").lower() == "ranged"
        or "ranged" in [str(x).lower() for x in (player_weapon.get("attack_types") or ())]
    ):
        player_attrs["acc"] = max(10, int(player_attrs.get("acc", 66)) + ranged_per_delta * 4)
    is_hidden_now = bool(is_actor_hidden(session, acting_user_id) or action.get("is_stealth") or action.get("stance") == "stealth")
    is_vanished = bool(
        is_actor_combat_vanished(session, acting_user_id)
        or any("hidden in shadows" in normalize_status_effect(s)["name"].lower() for s in acting_char_data.get("status_effects", []))
    )
    player_attrs["combat_vanished"] = is_vanished
    player_attrs["is_ambush"] = bool(session.get("is_ambush") or (is_hidden_now and player_attrs["combat_turn"] <= 1))

    if player_attrs["is_ambush"] and player_attrs["combat_turn"] <= 1:
        for m in enemies:
            if m.get("hp", 0) > 0 and not any("surprised" in normalize_status_effect(s)["name"].lower() for s in m.get("status_effects", [])):
                _apply_status_or_boss_surge(m, "Surprised [1 turn]", boss_telegraph_state, combat_log, source="ambush", source_attrs=player_attrs)
        combat_log.append("⚡ **Surprise Round!** Caught completely off-guard by the ambush, enemies are stunned for Turn 1!")

    _rewarded_kill_ids: set[int] = set()

    def _check_and_grant_kill_rewards(enemy_obj: Dict[str, Any], pre_hp_val: int) -> None:
        if (
            pre_hp_val > 0
            and int(enemy_obj.get("hp", 0) or 0) <= 0
            and id(enemy_obj) not in _rewarded_kill_ids
            and not enemy_obj.get("sparring")
            and not is_non_lethal_active
            and not enemy_obj.get("is_subdued")
        ):
            _rewarded_kill_ids.add(id(enemy_obj))
            rewards = resolve_on_kill_buildcraft_rewards(
                acting_char_data,
                player_attrs,
                eff_max_hp=eff_max_hp,
                eff_max_mp=eff_max_mp,
            )
            hp_r = int(rewards.get("hp_restored", 0) or 0)
            mp_r = int(rewards.get("mp_restored", 0) or 0)
            if hp_r > 0:
                player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + hp_r
            if mp_r > 0:
                player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + mp_r
            if hp_r > 0 or mp_r > 0:
                r_parts = []
                if hp_r > 0:
                    r_parts.append(f"+{hp_r} HP")
                if mp_r > 0:
                    r_parts.append(f"+{mp_r} MP")
                combat_log.append(f"✨ **{acting_char_name}** recovered **{', '.join(r_parts)}** on defeating **{enemy_obj['name']}**!")

    def _run_on_hit_buildcraft(
        enemy_obj: Dict[str, Any],
        actual_dmg_val: int,
        *,
        allow_mp_on_hit: bool,
    ) -> None:
        if actual_dmg_val <= 0:
            return
        eff_attrs_for_proc: Mapping[str, Any] = (
            player_attrs
            if int(enemy_obj.get("hp", 0) or 0) > 0
            else {**player_attrs, "bleed_chance": 0.0}
        )
        proc_res = resolve_on_hit_buildcraft_procs(
            eff_attrs_for_proc,
            enemy_obj,
            actual_dmg=actual_dmg_val,
            target_attrs=enemy_attrs,
            attacker_data=acting_char_data,
            eff_max_mp=eff_max_mp,
            allow_mp_on_hit=allow_mp_on_hit,
            source="buildcraft_bleed",
            combat_log=combat_log,
            rng=_rng if isinstance(_rng, random.Random) else None,
        )
        mp_r = int(proc_res.get("mp_restored", 0) or 0)
        if mp_r > 0:
            player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + mp_r

    c_type = action.get("choice_type", "MELEE_ATTACK")
    stat_name = action.get("stat", "STR")
    req_val = action.get("requirement", 10)

    p_attr, p_arch, p_med = ("physical", "vanguard", "direct_manifestation")
    pips_map: dict[str, int] = {}
    uid_pip_key = str(acting_user_id or acting_char_name)

    if is_anom_combat:
        def_a, def_ar, def_m = derive_default_3axis(
            char_class=str(acting_char_data.get("char_class") or ""),
            seed=acting_char_name,
        )
        p_attr = normalize_anomalous_attribute(acting_char_data.get("attribute") or def_a, fallback=def_a)
        p_arch = str(acting_char_data.get("combat_archetype") or def_ar).strip().lower()
        p_med = str(acting_char_data.get("ability_medium") or def_m).strip().lower()
        if isinstance(session, dict):
            raw_pm = session.get("player_resonance_pips")
            if isinstance(raw_pm, dict):
                pips_map = dict(raw_pm)
            elif isinstance(raw_pm, (int, float)):
                pips_map = {uid_pip_key: max(0, min(3, int(raw_pm)))}
            else:
                pips_map = {}
            if uid_pip_key not in pips_map:
                pips_map[uid_pip_key] = get_starting_encounter_pips(int(acting_char_data.get("level", 1) or 1))

    ctx.update({
        "acting_char_data": acting_char_data,
        "acting_char_name": acting_char_name,
        "acting_user_id": acting_user_id,
        "player_luk_val": player_luk_val,
        "action": action,
        "player_weapon": player_weapon,
        "player_armor": player_armor,
        "player_attrs": player_attrs,
        "anom_passives": anom_passives,
        "weapon_item": weapon_item,
        "c_type": c_type,
        "is_vanished": is_vanished,
        "p_attr": p_attr,
        "p_arch": p_arch,
        "p_med": p_med,
        "pips_map": pips_map,
        "uid_pip_key": uid_pip_key,
        "turn_hit_landed": False,
        "turn_triggered_break": False,
        "turn_extra_pips": 0,
        "turn_cast_ultimate": False,
    })

    def _pre_mark_anomalous_hit(m_obj: dict, base_shred: int, atk_attr: str) -> Tuple[int, str]:
        if not is_anom_combat:
            return 0, "physical"
        norm_atk_a = normalize_anomalous_attribute(atk_attr, fallback=p_attr)
        t_mods_pm = evaluate_tier_passives(
            acting_char_data,
            int(acting_char_data.get("tier") or acting_char_data.get("level") or 1),
        ).get("modifiers") or {}
        cat_bonus = 0.0
        for s_eff in (acting_char_data.get("status_effects") or ()):
            if "harmony" in normalize_status_effect(s_eff)["name"].lower():
                s_meta = s_eff.get("metadata") if isinstance(s_eff, Mapping) else None
                if isinstance(s_meta, Mapping) and s_meta.get("break_efficiency_bonus") is not None:
                    cat_bonus = max(cat_bonus, float(s_meta["break_efficiency_bonus"]))
                else:
                    cat_bonus = max(cat_bonus, 0.25 + float(t_mods_pm.get("mono_attr_buff_bonus") or 0.0))
        sig_shred_bonus = resolve_signature_stability_shred_bonus(
            player_attrs.get("signature_passives"),
            norm_atk_a,
            m_obj,
        )
        w_shred_mult = get_seasonal_weather_shred_mult(
            norm_atk_a,
            seasonal_cmods,
            target_is_wet=is_combat_target_wet(m_obj, ctx),
        )
        shred_val = compute_stability_shred(
            base_shred,
            norm_atk_a,
            p_arch,
            p_attr,
            m_obj,
            catalyst_bonus=cat_bonus + sig_shred_bonus,
            weather_shred_mult=w_shred_mult,
            poise_shred=float(player_attrs.get("poise_shred", 0.0) or 0.0),
            shred_flat_bonus=int(t_mods_pm.get("shred_flat_bonus") or 0),
            off_weakness_shred_mult=float(ctx.get("_spell_off_weakness_shred_mult") or 0.0),
        )
        if not m_obj.get("is_breached") and int(m_obj.get("max_stability", 0) or 0) > 0:
            if int(m_obj.get("stability", 100)) - shred_val <= 0:
                m_obj["_will_breach_this_hit"] = True
        if norm_atk_a == "aether":
            m_obj["_pierce_temp_hp_this_hit"] = True
        return shred_val, norm_atk_a

    def _post_resolve_anomalous_hit(m_obj: dict, shred_val: int, norm_atk_a: str) -> None:
        if not is_anom_combat:
            return
        m_obj.pop("_will_breach_this_hit", None)
        m_obj.pop("_pierce_temp_hp_this_hit", None)
        ctx["turn_hit_landed"] = True
        if m_obj.get("hp", 0) <= 0 and not m_obj.get("is_breached"):
            return
        atk_power = max(player_attrs.get("matk", 20), player_attrs.get("atk", 20))
        br_res = apply_stability_and_break(
            m_obj,
            shred_val,
            norm_atk_a,
            atk_power,
            combat_log,
            non_lethal_mode=is_non_lethal_active,
            attacker_actor=acting_char_data,
        )
        if br_res["triggered_break"]:
            m_obj["_breached_this_round"] = True
            ctx["turn_triggered_break"] = True
            ctx["turn_extra_pips"] += int(br_res.get("bonus_pips", 0) or 0)
            if ctx.get("_spell_is_pact_skill"):
                ctx["turn_extra_pips"] += 1
            if m_obj.get("telegraphed_skill"):
                apply_boss_cc_stagger_surge(
                    m_obj,
                    "Staggered [1 turn]",
                    boss_telegraph_state,
                    combat_log=combat_log,
                    is_stability_breach=True,
                )
            if br_res.get("mp_refund", 0) > 0:
                mp_ref = int(br_res["mp_refund"])
                acting_char_data["mp"] = min(eff_max_mp, acting_char_data.get("mp", 0) + mp_ref)
                player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + mp_ref
            if br_res.get("siphon_hp", 0) > 0:
                sip_amt = int(br_res["siphon_hp"])
                old_sh = int(acting_char_data.get("hp", 0) or 0)
                acting_char_data["hp"] = min(eff_max_hp, old_sh + sip_amt)
                gained_sh = max(0, acting_char_data["hp"] - old_sh)
                if gained_sh > 0:
                    player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_sh
            if br_res.get("squad_heal", 0) > 0:
                sh_amt = int(br_res["squad_heal"])
                old_sqh = int(acting_char_data.get("hp", 0) or 0)
                acting_char_data["hp"] = min(eff_max_hp, old_sqh + sh_amt)
                gained_sqh = max(0, acting_char_data["hp"] - old_sqh)
                if gained_sqh > 0:
                    player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_sqh
                for ally_sq in living_allies:
                    if isinstance(ally_sq, dict) and ally_sq is not acting_char_data and int(ally_sq.get("hp", 0) or 0) > 0:
                        a_max = max(1, int(ally_sq.get("max_hp", 100) or 100))
                        ally_sq["hp"] = min(a_max, int(ally_sq["hp"]) + sh_amt)
            if br_res.get("squad_cleanse", 0) > 0:
                cl_cnt = int(br_res["squad_cleanse"])
                for ally_cl in [acting_char_data, *living_allies]:
                    if isinstance(ally_cl, dict) and int(ally_cl.get("hp", 0) or 0) > 0:
                        for _ in range(cl_cnt):
                            if not _strip_negative_statuses(ally_cl, all_negative=False):
                                break
            if br_res.get("init_pushback", 0) > 0:
                ctx["_queue_dirty"] = True
            other_foes = [f for f in enemies if f is not m_obj and f.get("hp", 0) > 0]
            if splash := int(br_res.get("aoe_splash_damage", 0) or 0):
                if other_foes:
                    for of in other_foes:
                        apply_damage_to_enemy(of, splash)
                        ctx["total_enemy_damage"] += splash
                    combat_log.append(f"🌪️ **Vacuum Shear (AoE Splash):** Dealt **{splash} damage** to secondary foes!")
            elif chain := int(br_res.get("chain_damage", 0) or 0):
                if other_foes:
                    apply_damage_to_enemy(other_foes[0], chain)
                    ctx["total_enemy_damage"] += chain
                    combat_log.append(f"⚡ **Grid Overload (Chain Arc):** Arced to **{other_foes[0]['name']}** for **{chain} damage**!")
        elif br_res.get("super_break_damage", 0) > 0:
            sb = int(br_res["super_break_damage"])
            apply_damage_to_enemy(m_obj, sb)
            ctx["total_enemy_damage"] += sb

    req_target = str(
        action.get("combat_target") or action.get("target_entity") or action.get("target_npc") or action.get("target_enemy") or action.get("target") or ""
    ).strip().lower()
    target_enemy = None

    if req_target:
        target_enemy = next(
            (m for m in enemies if m.get("hp", 0) > 0 and (
                str(m.get("id")) == req_target or str(m.get("enemy_id")) == req_target or m["name"].lower() == req_target
            )), None
        ) or next(
            (m for m in enemies if m.get("hp", 0) > 0 and (
                req_target in m["name"].lower() or m["name"].lower() in req_target
            )), None
        )

    if not target_enemy and action.get("label"):
        lbl_lower = action["label"].lower()
        target_enemy = next(
            (m for m in enemies if m.get("hp", 0) > 0 and m["name"].lower() in lbl_lower),
            None,
        )

    if not target_enemy:
        target_enemy = next((m for m in enemies if m.get("hp", 0) > 0), enemies[0] if enemies else None)

    tier = "none"
    reaction_superseded_ailment = False
    wx_wet_active_p = bool(
        isinstance(seasonal_cmods, Mapping)
        and seasonal_cmods.get("is_active")
        and seasonal_cmods.get("weather_applies_wet")
    )
    _actor_posture = resolve_actor_posture_state(session, acting_char_data)
    _is_break_free_action = bool(
        action.get("is_break_free")
        or action.get("combat_tactical_archetype") == "break_free"
        or str(action.get("sub_intent") or "").strip().lower() == "break_free"
    )
    _custom_cover_prop = (
        action.get("matched_prop")
        if isinstance(action.get("matched_prop"), dict)
        else ((_custom_classified or {}).get("matched_prop") if isinstance((_custom_classified or {}).get("matched_prop"), dict) else None)
    )
    _custom_wants_cover = bool(
        _custom_cover_prop
        and (
            (_custom_classified or {}).get("action_class") == "defend"
            or any(kw in _custom_txt_p.lower() for kw in ("cover", "behind", "duck", "crouch", "hide", "shelter"))
        )
    )
    _is_spell_action_chk = bool(
        c_type in ("MAGIC_SPELL", "MAGIC_ATTACK")
        or action.get("action_category") == "magic"
        or "spell_id" in action
    )
    _is_defensive_action = bool(c_type == "DEFENSIVE_GUARD" or action.get("action_category") == "guard" or _custom_wants_cover)
    _is_offensive_blocked_by_restraint = bool(
        _actor_posture["locks_offense"]
        and not _is_break_free_action
        and not _is_defensive_action
        and stat_name != "ITEM"
        and c_type not in ("DIPLOMACY_TAUNT", "WEAKNESS_EXPLOIT", "EVADE_TACTICAL_FLEE", "STEALTH_VANISH")
        and action.get("combat_tactical_archetype") != "combat_parley"
        and str(action.get("discipline") or "").lower() not in ("heal", "support", "buff", "shield", "cleanse")
    )
    if target_enemy:
        enemy_arch = target_enemy.get("archetype", "Brute")
        enemy_armor = dict(target_enemy.get("armor_profile") or get_enemy_armor_profile(enemy_arch))
        enemy_weapon = dict(target_enemy.get("weapon_profile") or get_enemy_weapon_profile(enemy_arch))
        enemy_attrs = calculate_combat_attributes(target_enemy, actor_role="enemy")
        hydrate_enemy_dt_attrs(enemy_attrs, enemy_armor)
        enemy_attrs.update({
            "weaknesses": target_enemy.get("weaknesses", []),
            "resistances": target_enemy.get("resistances", []),
            "immunities": target_enemy.get("immunities", []),
            "physicality": "non_corporeal" if _is_incorporeal_target(target_enemy) else "corporeal",
        })
        # PER 7 Analytical Gaze / PER 11 Deadeye Round-1 auto-scan (skip non-targeted self-actions)
        _is_non_targeted_self_act = bool(
            _is_defensive_action
            or stat_name == "ITEM"
            or str(action.get("action_category") or "").lower() in ("item", "consumable", "flee", "stealth")
            or c_type in ("EVADE_TACTICAL_FLEE", "STEALTH_VANISH")
            or (
                _is_spell_action_chk
                and str(action.get("discipline") or "").lower() in ("heal", "support", "buff", "shield", "cleanse")
            )
        )
        if (
            not _is_non_targeted_self_act
            and int(player_attrs.get("combat_turn", 1) or 1) <= 1
            and not apex_state.get("per_auto_scan_done")
            and (player_attrs.get("auto_scan_all_weaknesses") or int(player_attrs.get("auto_scan_weaknesses", 0) or 0) > 0)
        ):
            def _unrevealed_weaknesses(e_obj: Mapping[str, Any]) -> list[str]:
                rev_set = {str(w).strip().lower() for w in (e_obj.get("revealed_weaknesses") or ())}
                cands = list(e_obj.get("weaknesses") or ())
                if e_obj.get("hidden_weakness"):
                    cands.append(e_obj["hidden_weakness"])
                return [str(w) for w in cands if w and str(w).strip().lower() not in rev_set]

            scan_target = target_enemy if _unrevealed_weaknesses(target_enemy) else next(
                (m for m in enemies if isinstance(m, dict) and int(m.get("hp", 0) or 0) > 0 and _unrevealed_weaknesses(m)),
                None,
            )
            if scan_target is not None:
                weak_all = _unrevealed_weaknesses(scan_target)
                apex_state["per_auto_scan_done"] = True
                if player_attrs.get("auto_scan_all_weaknesses"):
                    revealed_w = weak_all
                else:
                    revealed_w = weak_all[: int(player_attrs.get("auto_scan_weaknesses", 1) or 1)]
                scan_target["revealed_weaknesses"] = list(
                    dict.fromkeys(list(scan_target.get("revealed_weaknesses") or ()) + revealed_w)
                )
                _scen_auto_scan = (
                    str((session or {}).get("scenario") or ctx.get("scen_cbt") or "fantasy")
                    if isinstance(session, Mapping)
                    else str(ctx.get("scen_cbt") or "fantasy")
                )
                if _is_bestiary_eligible_enemy(scan_target, genre_family=resolve_enemy_genre_family(_scen_auto_scan)):
                    scan_target["_bestiary_analyzed"] = True
                combat_log.append(
                    f"👁️ **{acting_char_name}** automatically analyzed **{scan_target['name']}**'s weakpoints: {', '.join(revealed_w)}!"
                )
        _target_intel_r1: Dict[str, Any] = {}
        if isinstance(combat_ctx, CombatContext) and is_tactical_intel_round_one(ctx, session):
            _ti_cand = combat_ctx.target_intel.get(str(target_enemy.get("name") or "").strip())
            if isinstance(_ti_cand, dict) and _ti_cand.get("matched"):
                _target_intel_r1 = _ti_cand

        if is_anom_combat and not action.get("incursion_non_damage_turn") and not action.get("is_subdue_contain") and (target_enemy.get("taboo") or isinstance(target_enemy.get("anomaly_blueprint"), dict)):
            try:
                from mechanics.world.anomalies.anomaly_engine import evaluate_taboo_interaction
                bp_eval = target_enemy.get("anomaly_blueprint") if isinstance(target_enemy.get("anomaly_blueprint"), dict) else {
                    "name": target_enemy.get("name", "Anomaly"),
                    "taboo": target_enemy.get("taboo") or {},
                }
                act_cat_low = str(action.get("action_category") or "").lower()
                is_non_attack_tactic = (
                    c_type in ("DEFENSIVE_GUARD", "DIPLOMACY_TAUNT", "WEAKNESS_EXPLOIT", "EVADE_TACTICAL_FLEE", "STEALTH_VANISH")
                    or act_cat_low in ("tactics", "flee", "item", "consumable")
                    or bool(action.get("is_subdue_contain"))
                    or bool(action.get("is_taboo_exploit"))
                    or str(action.get("incursion_action") or "").lower() in ("subdue", "combat_persuade", "exploit_taboo", "sever_tether", "folklore_offering_rite")
                )
                if is_non_attack_tactic:
                    elem_eval = str(action.get("element") or "").lower()
                elif action.get("spell_id"):
                    from mechanics.magic.spells import get_spell as _get_sp_tb
                    sp_id_tb = action.get("spell_id")
                    if action.get("is_basic_strike") or str(sp_id_tb or "").startswith("awk_basic_"):
                        sp_tb = get_awakened_basic_strike(p_attr, p_med, equipped_weapon=weapon_item)
                    else:
                        sp_tb = _get_sp_tb(sp_id_tb)
                    sp_disc_tb = str((sp_tb or {}).get("discipline") or "attack").lower()
                    if sp_disc_tb in ("heal", "buff", "support", "shield", "cleanse"):
                        elem_eval = str(action.get("element") or "").lower()
                    else:
                        elem_eval = str(
                            action.get("element")
                            or (sp_tb or {}).get("damage_type")
                            or (sp_tb or {}).get("element")
                            or ""
                        ).lower()
                else:
                    elem_eval = str(
                        action.get("element")
                        or player_weapon.get("anomalous_element")
                        or p_attr
                        or ""
                    ).lower()
                taboo_res = evaluate_taboo_interaction(
                    bp_eval,
                    action=action,
                    stat_used=stat_name,
                    element_used=elem_eval,
                    action_text=str(action.get("label") or ""),
                )
                if taboo_res.get("exploited"):
                    target_enemy["taboo_exploited"] = True
                    target_enemy["taboo_seal_unlocked"] = True
                    req_val = max(2, int(req_val) - 3)
                    enemy_attrs["def"] = max(1, int(enemy_attrs.get("def", 15)) - 6)
                    enemy_attrs["mdef"] = max(1, int(enemy_attrs.get("mdef", 15)) - 6)
                    combat_log.append(f"🔓 **Taboo Exploited!** {taboo_res['message']} (**[🛡️ Subdue & Contain]** seal unlocked!)")
                elif taboo_res.get("violated"):
                    v_eff = taboo_res.get("violation_effect") or {}
                    combat_log.append(f"⚠️ **Taboo Violated!** {taboo_res['message']}")
                    if v_eff.get("type") == "heal_enemy":
                        h_e = max(4, int(target_enemy.get("max_hp", 80) * 0.12))
                        target_enemy["hp"] = min(target_enemy.get("max_hp", 80), target_enemy.get("hp", 10) + h_e)
                    else:
                        b_dmg = int(v_eff.get("value", 8) or 8)
                        acting_char_data["hp"] = max(1, acting_char_data.get("hp", 50) - b_dmg)
                        player_damage_by_name[acting_char_name] = player_damage_by_name.get(acting_char_name, 0) + b_dmg
            except Exception:
                pass

        if _is_flee_action(action, c_type) and is_session_realm_locked_down(session):
            tier = "fail"
        elif "check" in action and action["check"] is not None and not action.get("_defer_combat_attack_roll"):
            tier = action["check"].tier if hasattr(action["check"], "tier") else getattr(action["check"], "get", lambda k, d=None: d)("tier", "success")
        elif "tier" in action and action["tier"] not in (None, "", "pending") and not action.get("_defer_combat_attack_roll"):
            tier = action["tier"]
        elif _is_flee_action(action, c_type):
            living_foes = [m for m in enemies if int(m.get("hp", 0) or 0) > 0]
            p_agi = int(player_attrs.get("agi") or get_combatant_stat(acting_char_data, "AGI", 5))
            max_e_agi = max((get_combatant_stat(m, "AGI", 3) for m in living_foes), default=3)
            p_luk = int(player_attrs.get("luk") or player_luk_val or 5)
            flee_chance = max(15, min(95, 50 + (p_agi - max_e_agi) * 8 + (p_luk - 5) * 2))
            flee_roll = int(_rng.randint(1, 100))
            tier = "success" if flee_roll <= flee_chance else "fail"
        elif action.get("combat_tactical_archetype") == "combat_parley":
            from mechanics.combat.bridges.social_bridge import compute_morale_parley_bonus

            morale_roll_info = compute_morale_parley_bonus(
                session,
                acting_char_data,
                enemies,
                living_allies=living_allies,
                target_enemy=target_enemy,
                authority_stand_down=(
                    combat_ctx.extra.get("authority_stand_down")
                    if isinstance(combat_ctx, CombatContext)
                    else None
                ),
            )
            _mastery_parley = _has_bestiary_mastery_perk(ctx, target_enemy)
            _base_morale_bonus = float(morale_roll_info.get("total_bonus", 0) or 0)
            _extra_social_mod = -1 if _mastery_parley else 0
            if _mastery_parley:
                action["_bestiary_mastery_parley_bonus"] = 1
            if target_enemy.get("npc_capable"):
                from mechanics.enemies.npc_bridge import compute_npc_capable_parley_check

                opposed = compute_npc_capable_parley_check(
                    player_attrs,
                    target_enemy,
                    _base_morale_bonus,
                    extra_social_mod=_extra_social_mod,
                )
                parley_chance = max(5, min(95, int(opposed["chance"])))
            else:
                _eff_morale_bonus = _base_morale_bonus + (15.0 if _mastery_parley else 0.0)
                parley_chance = max(15, min(95, 40 + int(round(_eff_morale_bonus))))
            p_roll = int(_rng.randint(1, 100))
            if p_roll <= max(5, int(parley_chance * 0.2)):
                tier = "crit_success"
            elif p_roll <= parley_chance:
                tier = "success"
            else:
                tier = "fail"
        elif _is_break_free_action:
            bf_chance = compute_break_free_chance(acting_char_data, target_enemy)
            tier = "success" if int(_rng.randint(1, 100)) <= bf_chance else "fail"
        elif c_type == "STEALTH_VANISH" or action.get("action_category") == "stealth":
            van_odds = compute_combat_vanish_odds(session, acting_char_data, target_enemy, equipped_items=equipped_list)
            tier = "success" if int(_rng.randint(1, 100)) <= int(van_odds["success_chance"]) else "fail"
        else:
            _atk_range_band = resolve_attack_range_band(action, player_weapon, action.get("attack_type"))
            _cov_eva, _cov_dt = compute_effective_cover_modifiers(
                str(target_enemy.get("name") or ""),
                combat_ctx if isinstance(combat_ctx, CombatContext) else None,
                range_band=_atk_range_band,
            )
            _t_statuses = target_enemy.get("status_effects") or ()
            _shadow_eva_bonus = 0.0
            _target_is_shadowed = bool(
                target_enemy.get("combat_vanished")
                or target_enemy.get("is_vanished")
                or target_enemy.get("is_shadowed")
            )
            for _ts in _t_statuses:
                _ts_parsed = extract_status_effect_modifiers(_ts)
                _ts_name = str(_ts_parsed.get("name") or "").lower()
                if any(tok in _ts_name for tok in ("hidden in shadows", "shadow", "vanish", "smoke", "invisib")):
                    _target_is_shadowed = True
                    _seva = float(_ts_parsed.get("eva_flat", 0.0) or 0.0)
                    if _seva > 0.0:
                        _shadow_eva_bonus += _seva
            if _has_low_light and _atk_range_band == "ranged" and _target_is_shadowed and _cov_eva > 0:
                _cov_eva = int(round(_cov_eva * 0.5))
            cover_eva_delta = float(-_cov_eva)
            if _cov_dt > 0:
                enemy_attrs["innate_phys_dt"] = int(enemy_attrs.get("innate_phys_dt", 0) or 0) + _cov_dt
                enemy_attrs["innate_magic_dt"] = int(enemy_attrs.get("innate_magic_dt", 0) or 0) + _cov_dt
            _t_posture = resolve_actor_posture_state(session, target_enemy)
            _t_post_eva = _t_posture["melee_eva_mod"] if _atk_range_band == "melee" else _t_posture["ranged_eva_mod"]
            _eff_enemy_eva = max(0.0, float(enemy_attrs.get("eva", 11)) + float(_t_post_eva))
            if _has_low_light and _atk_range_band == "ranged" and _shadow_eva_bonus > 0.0:
                _eff_enemy_eva = max(0.0, _eff_enemy_eva - (_shadow_eva_bonus * 0.5))
            is_spell_action = bool(
                c_type in ("MAGIC_SPELL", "MAGIC_ATTACK")
                or action.get("action_category") == "magic"
                or bool(action.get("spell_id"))
            )
            sp_def_roll: Optional[Dict[str, Any]] = None
            sp_affixes_roll: set[str] = set()
            is_auto_hit_roll = bool(action.get("auto_hit"))
            cm_acc_delta = 0.0
            sp_crit_bonus_pct = 0.0
            if is_spell_action:
                raw_sid_r = str(action.get("spell_id") or "").strip()
                raw_sp_r = acting_char_data.get("skill_progress") if isinstance(acting_char_data, dict) else None
                if isinstance(raw_sp_r, Mapping):
                    _sp_prog_r: Dict[str, Any] = dict(raw_sp_r)
                elif isinstance(raw_sp_r, str) and raw_sp_r.strip():
                    _sp_prog_r = db.get_skill_progress(acting_char_data)
                else:
                    _sp_prog_r = {}
                if is_anom_combat and (action.get("is_basic_strike") or raw_sid_r.startswith("awk_basic_")):
                    sp_def_roll = get_awakened_basic_strike(p_attr, p_med, equipped_weapon=weapon_item)
                elif raw_sid_r:
                    canon_sid_r = canonicalize_spell_id(raw_sid_r)
                    sp_def_roll = get_spell(canon_sid_r) or get_actor_spell(canon_sid_r, _sp_prog_r)
                if isinstance(sp_def_roll, Mapping):
                    sp_affixes_roll = {
                        str(a or "").strip().lower()
                        for a in (sp_def_roll.get("affixes") or ())
                    } | {
                        str(r or "").strip().lower()
                        for r in (sp_def_roll.get("runes") or ())
                    }
                    inscribed_roll = _sp_prog_r.get("inscribed_spell_runes") if isinstance(_sp_prog_r, Mapping) else None
                    if isinstance(inscribed_roll, Mapping):
                        sp_id_ins = canonicalize_spell_id(str(sp_def_roll.get("id") or raw_sid_r or ""))
                        for key_ins in (sp_id_ins, raw_sid_r):
                            if key_ins and key_ins in inscribed_roll and isinstance(inscribed_roll.get(key_ins), (list, tuple, set)):
                                sp_affixes_roll = {
                                    str(r_ins or "").strip().lower()
                                    for r_ins in inscribed_roll[key_ins]
                                    if str(r_ins or "").strip()
                                }
                                break
                    is_auto_hit_roll = bool(
                        is_auto_hit_roll
                        or sp_def_roll.get("auto_hit")
                        or sp_def_roll.get("unavoidable")
                        or sp_def_roll.get("discipline") == "support"
                    )
                    sp_id_canon_r = canonicalize_spell_id(str(sp_def_roll.get("id") or raw_sid_r))
                    is_cm_locked = (
                        str(sp_def_roll.get("cast_mode_locked") or "").strip().lower() == "standard"
                        or sp_id_canon_r in ("clarity_t3_st", "mana_tide_t2_st")
                    )
                    eff_cm_r = "standard" if is_cm_locked else str(action.get("cast_mode") or "standard").strip().lower()
                    cm_spec_r = CAST_MODES.get(eff_cm_r) or CAST_MODES["standard"]
                    cm_acc_delta = float(cm_spec_r.get("acc_delta", 0) or 0)
                    raw_sp_cb = float(
                        action.get("crit_bonus", 0.0)
                        or sp_def_roll.get("crit_bonus", 0.0)
                        or 0.0
                    )
                    sp_crit_bonus_pct = (raw_sp_cb * 100.0) if 0.0 < abs(raw_sp_cb) <= 1.0 else raw_sp_cb
                if "seeking" in sp_affixes_roll and cover_eva_delta < 0.0:
                    cover_eva_delta = 0.0

            if is_spell_action and is_anom_combat:
                sp_elem_roll = str((sp_def_roll or {}).get("damage_type") or p_attr)
                roll_matchup = compute_attribute_matchup_modifiers(sp_elem_roll, acting_char_data, target_enemy)
                if roll_matchup.get("ignores_cover") and cover_eva_delta < 0.0:
                    cover_eva_delta = 0.0
                sp_crit_bonus_pct += float(roll_matchup.get("crit_bonus", 0.0) or 0.0) * 100.0
                if p_med == "direct_manifestation" and isinstance(sp_def_roll, Mapping) and sp_def_roll.get("is_awakened_innate"):
                    cur_rf = max(0, min(3, int(acting_char_data.get("resonance_focus") or ((session.get("_resonance_focus") or {}).get(uid_pip_key) if isinstance(session, dict) else 0) or 0)))
                    if cur_rf > 0:
                        cm_acc_delta += float(cur_rf * 5)
                        sp_crit_bonus_pct += float(cur_rf * 5)

            profile_acc_mod = float(
                action.get("acc_mod", 0.0)
                or (sp_def_roll.get("acc_mod", 0.0) if isinstance(sp_def_roll, Mapping) else 0.0)
                or 0.0
            )
            if is_spell_action:
                profile_acc_mod += cm_acc_delta + (10.0 if "seeking" in sp_affixes_roll else 0.0)
            profile_crit_bonus = float(action.get("crit_bonus", 0.0) or 0.0)
            _intel_acc_bonus = float(_target_intel_r1.get("acc_bonus", 0.0) or 0.0)
            eff_acc_base = float(player_attrs.get("macc", player_attrs.get("acc", 66))) if is_spell_action else float(player_attrs.get("acc", 66))
            eff_acc_mult = float(p_mods.get("accuracy_mult", 1.0))
            if (
                eff_acc_mult < 1.0
                and player_attrs.get("blinded_glancing_immune")
                and any("blind" in normalize_status_effect(s)["name"].lower() for s in (acting_char_data.get("status_effects") or ()))
            ):
                eff_acc_mult = 1.0
            eff_acc = eff_acc_base * eff_acc_mult
            hit_c = compute_hit_chance(
                eff_acc,
                _eff_enemy_eva,
                stance_acc_mod=profile_acc_mod,
                cover_eva_delta=cover_eva_delta,
                status_acc_bonus=float(p_mods.get("accuracy_bonus", 0.0)) + _intel_acc_bonus,
                auto_hit=is_auto_hit_roll,
            )
            eff_first_strike_crit = (
                float(player_attrs.get("first_strike_crit", 0.0) or 0.0)
                if (int(player_attrs.get("combat_turn", 1) or 1) <= 1 or is_hidden_now or is_vanished)
                else 0.0
            )
            slipstream_crit_bonus = 0.0
            if apex_state.get("slipstream_dodge_ready"):
                slipstream_crit_bonus = float(player_attrs.get("first_dodge_counter_crit_pct", 0.0) or 0.0) * 100.0
                apex_state["slipstream_dodge_ready"] = False
            mastery_crit_bonus = 5.0 if _has_bestiary_mastery_perk(ctx, target_enemy) else 0.0
            if is_spell_action:
                raw_crit_c = (
                    float(player_attrs.get("spell_crit_chance", player_attrs.get("crit_chance", 12)))
                    + sp_crit_bonus_pct
                    + eff_first_strike_crit
                    + slipstream_crit_bonus
                    + mastery_crit_bonus
                )
            else:
                raw_crit_c = (
                    float(player_attrs.get("crit_chance", 12))
                    + profile_crit_bonus
                    + eff_first_strike_crit
                    + slipstream_crit_bonus
                    + mastery_crit_bonus
                )
            crit_c = max(5, min(50, int(round(raw_crit_c))))
            _dbg_chk_mode = str(action.get("_check_mode") or "").strip().lower()
            if _dbg_chk_mode == "always_crit_success":
                roll_res = {"tier": "crit_success", "hit": True, "roll": 1, "crit_roll": 1, "hit_chance": hit_c, "crit_chance": crit_c}
            elif _dbg_chk_mode == "always_success":
                roll_res = {"tier": "success", "hit": True, "roll": min(hit_c, 50), "crit_roll": 100, "hit_chance": hit_c, "crit_chance": crit_c}
            elif _dbg_chk_mode == "always_fail":
                roll_res = {"tier": "fail", "hit": False, "roll": max(hit_c + 1, 90), "crit_roll": None, "hit_chance": hit_c, "crit_chance": crit_c}
            elif _dbg_chk_mode == "always_crit_fail":
                roll_res = {"tier": "crit_fail", "hit": False, "roll": 100, "crit_roll": None, "hit_chance": hit_c, "crit_chance": crit_c}
            else:
                roll_res = resolve_attack_roll(hit_c, crit_c, rng=_rng, auto_hit=is_auto_hit_roll)
                if is_spell_action and "seeking" in sp_affixes_roll and roll_res.get("tier") == "crit_fail":
                    roll_res["tier"] = "fail"
                # LUK 7 Serendipity fires BEFORE LUK 11 Fate-Touched on normal fail to preserve defensive crit-downgrade
                if roll_res.get("tier") == "crit_fail" and player_attrs.get("serendipity_once_per_combat") and not apex_state.get("serendipity_used"):
                    apex_state["serendipity_used"] = True
                    roll_res["tier"] = "fail"
                    combat_log.append(f"🍀 **Serendipity!** **{acting_char_name}** turned a critical blunder into a normal miss!")
                elif roll_res.get("tier") == "fail" and player_attrs.get("serendipity_once_per_combat") and not apex_state.get("serendipity_used"):
                    apex_state["serendipity_used"] = True
                    roll_res["tier"] = "success"
                    roll_res["hit"] = True
                    action["_serendipity_glancing"] = True
                    combat_log.append(f"🍀 **Serendipity!** **{acting_char_name}** grazed the target on a narrow miss!")
                elif roll_res.get("tier") == "fail" and player_attrs.get("fate_touched_once_per_combat") and not apex_state.get("fate_touched_used"):
                    apex_state["fate_touched_used"] = True
                    roll_res["tier"] = "success"
                    roll_res["hit"] = True
                    action["_fate_touched_glancing"] = True
                    combat_log.append(f"🍀 **Fate-Touched!** **{acting_char_name}** turned a missed strike into a glancing graze!")
            tier = roll_res["tier"]
            if action.get("_defer_combat_attack_roll") or "check" not in action or action.get("check") is None:
                eff_chk = CheckResult(
                    chance=int(roll_res["hit_chance"]),
                    roll=float(roll_res["roll"]),
                    tier=str(tier),
                    tier_label=str(tier).replace("_", " ").title(),
                    succeeded=bool(roll_res["hit"]),
                    requirement=int(action.get("requirement", 0) or 0),
                )
                action["check"] = eff_chk
                action["rate"] = int(eff_chk.chance)
                action["tier"] = str(eff_chk.tier)
                action["success"] = bool(eff_chk.succeeded)
                action["crit"] = str(eff_chk.tier) in ("crit_success", "crit_fail")
                action["roll"] = float(eff_chk.roll)
                if isinstance(action.get("check_breakdown"), dict):
                    action["check_breakdown"].update({
                        "chance": int(eff_chk.chance),
                        "roll": round(float(eff_chk.roll), 1),
                        "tier": str(eff_chk.tier),
                        "tier_label": str(eff_chk.tier_label),
                    })

        _is_entering_spell_branch = bool(
            c_type in ("MAGIC_SPELL", "MAGIC_ATTACK")
            or action.get("action_category") == "magic"
            or bool(action.get("spell_id"))
            or (stat_name == "INT" and c_type not in ("DEFENSIVE_GUARD", "DIPLOMACY_TAUNT", "WEAKNESS_EXPLOIT", "EVADE_TACTICAL_FLEE", "ENVIRONMENTAL_TRAP"))
        )
        if is_anom_combat and p_med == "direct_manifestation" and (
            _is_offensive_blocked_by_restraint
            or _is_break_free_action
            or bool(action.get("incursion_non_damage_turn"))
            or not _is_entering_spell_branch
        ):
            acting_char_data["resonance_focus"] = 0
            if isinstance(session, dict) and isinstance(session.get("_resonance_focus"), dict):
                session["_resonance_focus"][uid_pip_key] = 0

        _item_action_rejected = False
        _item_was_loud_throwable = False
        _item_arch_for_noise = ""
        if _is_offensive_blocked_by_restraint:
            combat_log.append(
                f"⛓️ **{acting_char_name}** is **Restrained** and cannot execute offensive actions until they **Break Free**!"
            )
        elif _is_break_free_action:
            if tier in ("crit_success", "success"):
                _old_post = resolve_actor_posture_state(session, acting_char_data)
                _rest_tokens = ("restrained", "restraint", "bound", "tied", "shackled", "handcuffed", "grappled", "pinned down", "tethered")
                acting_char_data["status_effects"] = [
                    s for s in (acting_char_data.get("status_effects") or [])
                    if not any(tok in normalize_status_effect(s)["name"].lower() for tok in _rest_tokens)
                ]
                acting_char_data["tether_type"] = "none"
                acting_char_data["tether"] = "none"
                _ps_key, _ = _find_actor_physical_record(session, acting_char_data)
                if _ps_key and isinstance(session, dict) and isinstance(session.get("physical_state"), dict):
                    _ps_actors = session["physical_state"].get("actors")
                    if isinstance(_ps_actors, dict) and isinstance(_ps_actors.get(_ps_key), dict):
                        _ps_actors[_ps_key]["tether_type"] = "none"
                        _ps_actors[_ps_key]["tether"] = "none"
                _new_post = resolve_actor_posture_state(session, acting_char_data)
                _post_init_delta = int(_new_post["init_mod"]) - int(_old_post["init_mod"])
                if isinstance(combat_ctx, CombatContext):
                    combat_ctx.extra.setdefault("posture_by_actor", {})[acting_char_name] = _new_post
                    _deltas_bucket = combat_ctx.actor_stat_deltas.setdefault(acting_char_name, {})
                    _deltas_bucket["init_mod"] = int(_deltas_bucket.get("init_mod", 0) or 0) + _post_init_delta
                ctx["_queue_dirty"] = True
                ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data.get("status_effects") or [])
                ctx.setdefault("player_status_replace_names", set()).add(acting_char_name)
                combat_log.append(f"⛓️ **{acting_char_name}** broke free from their restraints!")
            else:
                combat_log.append(f"⛓️ **{acting_char_name}** struggled against their restraints, but remains **Restrained**!")
        elif action.get("incursion_non_damage_turn"):
            combat_log.append(
                f"🛡️ **{acting_char_name}** focused on containment procedures against **{target_enemy['name']}** without dealing lethal damage!"
            )

        elif (
            c_type in ("MAGIC_SPELL", "MAGIC_ATTACK")
            or action.get("action_category") == "magic"
            or bool(action.get("spell_id"))
            or (stat_name == "INT" and c_type not in ("DEFENSIVE_GUARD", "DIPLOMACY_TAUNT", "WEAKNESS_EXPLOIT", "EVADE_TACTICAL_FLEE", "ENVIRONMENTAL_TRAP"))
        ):
            ctx["ensure_autonomous_construct"] = ensure_autonomous_construct
            resolve_player_spell_action(
                ctx,
                tier,
                target_enemy,
                enemy_attrs,
                enemy_armor,
                _pre_mark_anomalous_hit,
                _post_resolve_anomalous_hit,
            )

        elif stat_name == "ITEM":
            label_lower = action.get("label", "").lower()
            item_obj = action.get("item") or {}
            parsed_item = (
                parse_item_effect(item_obj)
                if item_obj
                else parse_item_effect({"name": action.get("item_name") or action.get("label", ""), "effect": ""})
            )
            meta_norm = normalize_consumable_metadata(parse_consumable_metadata(item_obj), item_obj) if item_obj else {}
            item_arch_id = str(meta_norm.get("archetype_id") or "").strip().lower()
            item_role_chk = str(meta_norm.get("consumable_role") or "potion").strip().lower()
            _item_arch_for_noise = item_arch_id
            item_display_name = str(item_obj.get("name") or action.get("item_name") or action.get("label") or "Item")
            now_abs_min = _resolve_item_now_abs_minute(session)
            tactical_kind = parsed_item.get("tactical_kind")
            healed_target_char, healed_target_npc = _resolve_combat_item_target(
                action, party, current_npcs, living_allies
            )

            # Option 1 defense guard: Food/Drink/OOC covert items never consume or apply in combat.
            if item_obj and not is_combat_quick_belt_consumable(item_obj):
                _item_action_rejected = True
                combat_log.append(
                    f"🚫 **{acting_char_name}** cannot use **{item_display_name}** in combat — food, drinks, and out-of-combat vials can only be used outside combat."
                )

            # Coating eligibility check BEFORE deducting item (bare unarmed fists rejected cleanly).
            coat_tgt_npc = healed_target_npc
            coat_tgt_char = healed_target_char or acting_char_data
            if not _item_action_rejected and tactical_kind == "weapon_coating" and isinstance(parsed_item.get("weapon_coating"), dict):
                if coat_tgt_npc is not None:
                    can_coat = _has_coatable_weapon(coat_tgt_npc, is_npc=True)
                elif coat_tgt_char is acting_char_data:
                    can_coat = _has_coatable_weapon(
                        acting_char_data,
                        target_weapon_item=weapon_item,
                        target_weapon_meta=player_weapon,
                        is_npc=False,
                    )
                else:
                    tgt_uid_c = coat_tgt_char.get("user_id")
                    tgt_uid_int = int(tgt_uid_c or 0) if tgt_uid_c else 0
                    if tgt_uid_int and isinstance(preloaded_eq, dict) and tgt_uid_int in preloaded_eq:
                        tgt_eq = preloaded_eq[tgt_uid_int] or {}
                    elif tgt_uid_c:
                        tgt_eq = db.call_with_supported_kwargs(db.get_equipment, tgt_uid_c, char=coat_tgt_char, session_id=sess_id_cbt) or {}
                    else:
                        tgt_eq = {}
                    tgt_wpn_item = (tgt_eq.get("Main Weapon") or tgt_eq.get("Weapon") or tgt_eq.get("Off-Hand Weapon")) if tgt_eq else None
                    tgt_wpn_meta = parse_equipment_metadata(tgt_wpn_item) if tgt_wpn_item else {}
                    can_coat = _has_coatable_weapon(
                        coat_tgt_char,
                        target_weapon_item=tgt_wpn_item,
                        target_weapon_meta=tgt_wpn_meta,
                        is_npc=False,
                    )
                if not can_coat:
                    _item_action_rejected = True
                    combat_log.append(
                        f"⚠️ **{acting_char_name}** cannot apply **{item_display_name}** — target has no weapon equipped (unarmed fists cannot be coated)."
                    )

            item_available = not _item_action_rejected
            if item_available and not orig_action.get("item_consumed") and acting_user_id:
                consume_item_name = item_obj.get("name") or action.get("item_name")
                consume_item_id = item_obj.get("id") or action.get("item_id")
                if not consume_item_name:
                    m_use = re.search(r"^(?:Use|Drink|Throw)\s+(.+?)(?:\s+on|\s+at|$)", action.get("label", ""), re.IGNORECASE)
                    consume_item_name = m_use.group(1).strip() if m_use else action.get("label", "").strip()
                if consume_item_name or consume_item_id is not None:
                    found_in_inv = False
                    acting_inv: Optional[list] = None
                    if party:
                        for p_entry in party:
                            if not isinstance(p_entry, (tuple, list)) or len(p_entry) < 2 or not isinstance(p_entry[1], list):
                                continue
                            p_char_obj = p_entry[0] if isinstance(p_entry[0], dict) else {}
                            if p_char_obj is acting_char_data or (
                                acting_user_id is not None and p_char_obj.get("user_id") == acting_user_id
                            ):
                                acting_inv = p_entry[1]
                                break
                        if acting_inv is None and isinstance(party[0], (tuple, list)) and len(party[0]) > 1 and isinstance(party[0][1], list):
                            acting_inv = party[0][1]
                    if acting_inv is not None:
                        for idx, itm in enumerate(acting_inv):
                            if not isinstance(itm, dict):
                                continue
                            id_match = consume_item_id is not None and itm.get("id") == consume_item_id
                            name_match = bool(consume_item_name) and itm.get("name", "").strip().lower() == str(consume_item_name).lower()
                            if id_match or name_match:
                                acting_inv.pop(idx)
                                found_in_inv = True
                                break
                    elif acting_user_id:
                        inv_rows = db.call_with_supported_kwargs(
                            db.get_inventory,
                            acting_user_id,
                            session_id=sess_id_cbt,
                        )
                        found_in_inv = any(
                            (consume_item_id is not None and i.get("id") == consume_item_id)
                            or (bool(consume_item_name) and i.get("name", "").strip().lower() == str(consume_item_name).lower())
                            for i in inv_rows
                        )
                    else:
                        found_in_inv = True

                    if not found_in_inv:
                        item_available = False
                        _item_action_rejected = True
                        combat_log.append(f"⚠️ **{acting_char_name}** reached for **{consume_item_name or item_display_name}**, but had none left in inventory!")
                    else:
                        orig_action["item_consumed"] = True
                        action["item_consumed"] = True
                        items_consumed_this_turn.append(str(consume_item_name or item_display_name))

            has_barrier_or_ward = bool(
                int(meta_norm.get("temp_hp") or 0) > 0
                or float(meta_norm.get("temp_hp_pct") or 0.0) > 0.0
                or meta_norm.get("ward_cluster")
                or meta_norm.get("status_res")
            )
            is_heal_cure_buff_item = bool(
                parsed_item.get("hp_restore", 0) > 0
                or parsed_item.get("mp_restore", 0) > 0
                or parsed_item.get("cure_status")
                or parsed_item.get("buffs")
                or has_barrier_or_ward
            )
            if not item_available:
                pass
            elif tactical_kind == "smoke_bomb":
                eva_b = int(parsed_item.get("vanish_eva_bonus") or 20)
                if isinstance(session, dict):
                    set_actor_combat_vanished(session, True, user_id=acting_user_id, also_set_hidden=True)
                apply_status_effect(acting_char_data, f"Hidden in Shadows [+{eva_b} EVA] [2 turns]", source="smoke_bomb")
                ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data.get("status_effects") or [])
                combat_log.append(
                    f"💨 **{acting_char_name}** popped **{item_display_name}**, vanishing into dense smoke (+{eva_b} EVA)!"
                )
            elif tactical_kind == "flashbang":
                _item_was_loud_throwable = True
                fb_targets = (
                    [target_enemy] + [e for e in enemies if e is not target_enemy and int(e.get("hp", 0) or 0) > 0]
                    if str(meta_norm.get("delivery") or "").strip().lower() == "splash_aoe" and target_enemy is not None
                    else ([target_enemy] if target_enemy is not None else [])
                )
                from mechanics.items.consumables.usage import _resolve_throwable_element
                fb_elem = _resolve_throwable_element(item_obj, parsed_item, item_display_name) or "electric"
                for idx_fb, foe_fb in enumerate(fb_targets):
                    _pre_hp_fb = int(foe_fb.get("hp", 0) or 0)
                    is_splash_fb = idx_fb > 0
                    fb_arch = foe_fb.get("archetype", "Brute")
                    fb_armor = get_enemy_armor_profile(fb_arch)
                    if foe_fb is target_enemy:
                        fb_attrs = dict(enemy_attrs)
                    else:
                        fb_attrs = hydrate_enemy_dt_attrs(calculate_combat_attributes(foe_fb), fb_armor)
                        fb_attrs.update({
                            "armor_type": fb_armor.get("armor_type", "medium"),
                            "weaknesses": foe_fb.get("weaknesses", []),
                            "resistances": foe_fb.get("resistances", []),
                            "immunities": foe_fb.get("immunities", []),
                            "physicality": "non_corporeal" if _is_incorporeal_target(foe_fb) else "corporeal",
                        })
                    fb_shred = 0
                    fb_attr = fb_elem
                    if is_anom_combat:
                        fb_shred, fb_attr = _pre_mark_anomalous_hit(foe_fb, 10 if not is_splash_fb else 6, fb_elem)
                    if parsed_item.get("damage", 0) > 0:
                        fb_calc = compute_throwable_damage(
                            item_obj,
                            player_attrs,
                            fb_attrs,
                            is_splash=is_splash_fb,
                            seasonal_combat_mods=seasonal_cmods,
                        )
                        fb_dmg = _apply_damage_with_sparring_floor(
                            foe_fb,
                            int(fb_calc["damage"]),
                            apply_damage_to_enemy,
                            is_non_lethal_active=bool(is_non_lethal_active),
                        )
                        ctx["total_enemy_damage"] += fb_dmg
                        if fb_dmg > 0:
                            if is_anom_combat:
                                _post_resolve_anomalous_hit(foe_fb, fb_shred, fb_attr)
                            _record_step_hit(ctx, acting_char_data, foe_fb, fb_dmg, is_weapon_attack=False, pips_already_updated=is_anom_combat)
                        _check_and_grant_kill_rewards(foe_fb, _pre_hp_fb)
                    elif is_anom_combat:
                        _post_resolve_anomalous_hit(foe_fb, fb_shred, fb_attr)
                    _fb_rng = _rng if isinstance(_rng, random.Random) else None
                    _apply_status_or_boss_surge(
                        foe_fb,
                        "Blinded [2 turns]",
                        boss_telegraph_state,
                        combat_log,
                        source="flashbang",
                        source_attrs=player_attrs,
                        use_try_inflict=True,
                        target_attrs=fb_attrs,
                        rng=_fb_rng,
                    )
                    _apply_status_or_boss_surge(
                        foe_fb,
                        "Staggered [1 turn]",
                        boss_telegraph_state,
                        combat_log,
                        source="flashbang",
                        source_attrs=player_attrs,
                        use_try_inflict=True,
                        target_attrs=fb_attrs,
                        rng=_fb_rng,
                    )
                ctx["_queue_dirty"] = True
                _scen_fb = str((session or {}).get("scenario") or ctx.get("scen_cbt") or "fantasy") if isinstance(session, Mapping) else str(ctx.get("scen_cbt") or "fantasy")
                _maybe_trigger_campus_explosive_panic(
                    ctx, session, _scen_fb, enemies, current_npcs, acting_char_name, item_display_name, item_arch_id or "flashbang", combat_log
                )
                if target_enemy is not None:
                    combat_log.append(
                        f"💥 **{acting_char_name}** tossed **{item_display_name}** at **{target_enemy['name']}**, inflicting **Blinded** and **Staggered**!"
                    )
            elif tactical_kind == "weapon_coating" and isinstance(parsed_item.get("weapon_coating"), dict):
                coat_tgt = coat_tgt_npc if coat_tgt_npc is not None else coat_tgt_char
                coat_tgt_nm = str(coat_tgt.get("name") or acting_char_name)
                coat_inst = build_consumable_status_instance(item_obj, now_abs_minute=now_abs_min, source="weapon_coating") if item_obj else None
                wc = parsed_item["weapon_coating"]
                raw_wc_meta = meta_norm.get("weapon_coating") if isinstance(meta_norm.get("weapon_coating"), Mapping) else {}
                c_elem = resolve_canonical_element(str((coat_inst or {}).get("metadata", {}).get("element") or raw_wc_meta.get("element") or wc.get("element") or "fire"))
                c_rounds = max(1, int((coat_inst or {}).get("metadata", {}).get("rounds") or raw_wc_meta.get("rounds") or wc.get("rounds") or 3))
                c_pct = max(0.1, min(1.0, float((coat_inst or {}).get("metadata", {}).get("convert_pct") or raw_wc_meta.get("convert_pct") or wc.get("convert_pct") or 1.0)))
                c_proc = max(0.0, min(1.0, float((coat_inst or {}).get("metadata", {}).get("proc_chance") if (coat_inst or {}).get("metadata", {}).get("proc_chance") is not None else raw_wc_meta.get("proc_chance", 0.0) or 0.0)))
                filtered_effs = [
                    s for s in (coat_tgt.get("status_effects") or [])
                    if not is_weapon_coating_status(s)
                ]
                if coat_inst is not None:
                    coat_inst.setdefault("metadata", {})["proc_chance"] = c_proc
                    updated_coat_effs, _ = apply_slotted_consumable_status(filtered_effs, coat_inst)
                    coat_tgt["status_effects"] = updated_coat_effs
                else:
                    pct_tag = f" [{int(round(c_pct * 100))}%]" if c_pct < 1.0 else ""
                    coat_tgt["status_effects"] = filtered_effs
                    apply_status_effect(coat_tgt, f"{c_elem.title()} Coating{pct_tag} [{c_rounds} turns]", source="weapon_coating")
                coat_tgt["weapon_coating"] = {
                    "element": c_elem,
                    "rounds": c_rounds,
                    "convert_pct": c_pct,
                    "proc_chance": c_proc,
                    "applied_this_round": True,
                }
                if coat_tgt_npc is not None:
                    _sync_companion_combat_target(
                        coat_tgt_npc,
                        ctx.get("active_party_npcs"),
                        current_npcs,
                        living_allies,
                    )
                else:
                    ctx.setdefault("player_status_sync_by_name", {})[coat_tgt_nm] = list(coat_tgt.get("status_effects") or [])
                    ctx.setdefault("player_status_replace_names", set()).add(coat_tgt_nm)
                coat_on = f" to **{coat_tgt_nm}**'s weapon" if coat_tgt is not acting_char_data else ""
                combat_log.append(
                    f"✨ **{acting_char_name}** applied **{item_display_name}**{coat_on}: Weapon attacks deal **{c_elem.title()}** damage for {c_rounds} rounds!"
                )
            elif parsed_item.get("damage", 0) > 0 or (
                not is_heal_cure_buff_item
                and any(w in label_lower for w in ["grenade", "flask", "throw", "acid", "poison", "molotov", "damage"])
            ):
                is_aoe_throw = str(meta_norm.get("delivery") or "").strip().lower() == "splash_aoe"
                throw_targets = (
                    [target_enemy] + [e for e in enemies if e is not target_enemy and int(e.get("hp", 0) or 0) > 0]
                    if is_aoe_throw and target_enemy is not None
                    else ([target_enemy] if target_enemy is not None else [])
                )
                is_loud_throw = bool(
                    item_arch_id not in _DISCREET_ITEM_ARCHETYPES
                    and (
                        item_arch_id in _LOUD_THROWABLE_ARCHETYPES
                        or any(tok in f"{item_display_name.lower()} {label_lower}" for tok in ("grenade", "bomb", "explos", "incendiary", "flashbang", "cryo flask", "acid flask", "caustic flask", "emp", "salt bomb", "concussion", "molotov"))
                    )
                )
                if is_loud_throw:
                    _item_was_loud_throwable = True
                from mechanics.items.consumables.usage import _resolve_throwable_element
                for idx_t, foe_t in enumerate(throw_targets):
                    is_splash = bool(is_aoe_throw and idx_t > 0)
                    foe_arch = foe_t.get("archetype", "Brute")
                    foe_armor = get_enemy_armor_profile(foe_arch)
                    if foe_t is target_enemy:
                        foe_attrs = dict(enemy_attrs)
                    else:
                        foe_attrs = calculate_combat_attributes(foe_t)
                        hydrate_enemy_dt_attrs(foe_attrs, foe_armor)
                        foe_attrs.update({
                            "weaknesses": foe_t.get("weaknesses", []),
                            "resistances": foe_t.get("resistances", []),
                            "immunities": foe_t.get("immunities", []),
                            "physicality": "non_corporeal" if _is_incorporeal_target(foe_t) else "corporeal",
                        })
                    foe_attrs.setdefault("armor_type", foe_armor.get("armor_type", "medium"))
                    if int(parsed_item.get("damage", 0) or 0) > 0:
                        th_res = compute_throwable_damage(
                            item_obj,
                            player_attrs,
                            foe_attrs,
                            is_splash=is_splash,
                            seasonal_combat_mods=seasonal_cmods,
                        )
                        base_throw_dmg = int(th_res["damage"])
                        throw_elem = str(th_res.get("element") or _resolve_throwable_element(item_obj, parsed_item, item_display_name))
                    else:
                        fb_raw = max(20, int(foe_t.get("max_hp", 100) * 0.40) + 15)
                        base_throw_dmg = max(1, int(round(fb_raw * 0.75))) if is_splash else fb_raw
                        throw_elem = _resolve_throwable_element(item_obj, parsed_item, item_display_name)
                    th_shred = 0
                    th_attr = throw_elem or "physical"
                    if is_anom_combat:
                        th_shred, th_attr = _pre_mark_anomalous_hit(foe_t, 10 if not is_splash else 6, throw_elem or "physical")
                    _pre_hp_th = int(foe_t.get("hp", 0) or 0)
                    applied_dmg = _apply_damage_with_sparring_floor(
                        foe_t,
                        base_throw_dmg,
                        apply_damage_to_enemy,
                        is_non_lethal_active=bool(is_non_lethal_active),
                    )
                    ctx["total_enemy_damage"] += applied_dmg
                    if applied_dmg > 0:
                        _record_step_hit(ctx, acting_char_data, foe_t, applied_dmg, is_weapon_attack=False, pips_already_updated=is_anom_combat)
                    splash_tag = " (splash)" if is_splash else ""
                    combat_log.append(f"💣 **{acting_char_name}** threw **{item_display_name}**{splash_tag}: Dealt **{applied_dmg} damage** to {foe_t['name']}!")
                    rx_throw = None
                    if throw_elem and applied_dmg > 0:
                        rx_throw = apply_elemental_reaction_on_hit(
                            foe_t,
                            throw_elem,
                            applied_dmg,
                            target_attrs=foe_attrs,
                            weather_applies_wet=bool(wx_wet_active_p and is_combat_target_wet(foe_t, ctx)),
                            boss_telegraph_state=boss_telegraph_state,
                            combat_log=combat_log,
                            rng=_rng if isinstance(_rng, random.Random) else None,
                            source="item_throw_reaction",
                            apply_bonus_damage=lambda bd, _f=foe_t: _apply_damage_with_sparring_floor(
                                _f,
                                int(bd),
                                apply_damage_to_enemy,
                                is_non_lethal_active=bool(is_non_lethal_active),
                            ),
                            source_attrs=player_attrs,
                        )
                        if rx_throw:
                            if foe_t is target_enemy:
                                reaction_superseded_ailment = bool(rx_throw.get("skip_signature_ailment"))
                            rx_th_pct = float(rx_throw.get("bonus_stability_shred_pct", 0.0) or 0.0)
                            if is_anom_combat and rx_th_pct > 0.0:
                                th_shred = int(round(th_shred * (1.0 + rx_th_pct)))
                                if not foe_t.get("is_breached") and int(foe_t.get("max_stability", 0) or 0) > 0:
                                    if int(foe_t.get("stability", 100)) - th_shred <= 0:
                                        foe_t["_will_breach_this_hit"] = True
                            if rx_throw.get("bonus_damage_applied"):
                                ctx["total_enemy_damage"] += int(rx_throw.get("applied_bonus_damage", 0) or 0)
                    if applied_dmg > 0 and is_anom_combat:
                        _post_resolve_anomalous_hit(foe_t, th_shred, th_attr)
                    _check_and_grant_kill_rewards(foe_t, _pre_hp_th)
                    if parsed_item.get("inflict_status") and foe_t.get("hp", 0) > 0 and not (rx_throw and rx_throw.get("skip_signature_ailment")):
                        for inf_st in parsed_item["inflict_status"]:
                            _apply_status_or_boss_surge(
                                foe_t,
                                str(inf_st),
                                boss_telegraph_state,
                                combat_log,
                                source="item_throw",
                                source_attrs=player_attrs,
                                use_try_inflict=True,
                                target_attrs=foe_attrs,
                                rng=_rng if isinstance(_rng, random.Random) else None,
                            )
                if is_loud_throw:
                    _scen_th = str((session or {}).get("scenario") or ctx.get("scen_cbt") or "fantasy") if isinstance(session, Mapping) else str(ctx.get("scen_cbt") or "fantasy")
                    _maybe_trigger_campus_explosive_panic(
                        ctx, session, _scen_th, enemies, current_npcs, acting_char_name, item_display_name, item_arch_id, combat_log
                    )
            elif is_heal_cure_buff_item:
                raw_h_val = int(parsed_item.get("hp_restore", 0) or 0)
                raw_m_val = int(parsed_item.get("mp_restore", 0) or 0)
                restore_scale = float(meta_norm.get("restore_scale") or 1.0) if meta_norm.get("restore_scale") else 1.0
                item_tier = int(parsed_item.get("tier") or (parse_item_tier(item_obj) if item_obj else 3))
                item_notes: list[str] = []
                cure_list = list(parsed_item.get("cure_status") or ())
                if healed_target_npc is not None:
                    n_max_hp = max(1, int(healed_target_npc.get("max_hp", 40) or 40))
                    n_max_mp = max(0, int(healed_target_npc.get("max_mp", 20) or 20))
                    h_val = int(round(max(raw_h_val, compute_consumable_restore(item_tier, n_max_hp, role=item_role_chk, resource="hp")) * restore_scale)) if raw_h_val > 0 else 0
                    m_val = int(round(max(raw_m_val, compute_consumable_restore(item_tier, n_max_mp, role=item_role_chk, resource="mp")) * restore_scale)) if raw_m_val > 0 else 0
                    if h_val > 0:
                        n_hp = int(healed_target_npc.get("hp", n_max_hp) if healed_target_npc.get("hp") is not None else n_max_hp)
                        new_n_hp = min(n_max_hp, n_hp + h_val)
                        healed_target_npc["hp"] = new_n_hp
                        actual_n_h = max(0, new_n_hp - n_hp)
                        if actual_n_h > 0:
                            item_notes.append(f"+{actual_n_h} HP")
                        all_eids = [str(e.get("id") or e.get("name")) for e in enemies if e.get("hp", 0) > 0]
                        update_threat_on_action(threat_matrix, str(acting_char_name), "heal", [], all_eids, effective_healing=actual_n_h, sticky_taunts=sticky_taunts)
                    if m_val > 0:
                        n_mp = int(healed_target_npc.get("mp", n_max_mp) if healed_target_npc.get("mp") is not None else n_max_mp)
                        new_n_mp = min(n_max_mp, n_mp + m_val)
                        healed_target_npc["mp"] = new_n_mp
                        actual_n_m = max(0, new_n_mp - n_mp)
                        if actual_n_m > 0:
                            item_notes.append(f"+{actual_n_m} MP")
                    if cure_list:
                        cure_low = {str(c).strip().lower() for c in cure_list}
                        if "all" in cure_low:
                            clear_hostile_statuses(healed_target_npc)
                        else:
                            clear_hostile_statuses(healed_target_npc, targets=cure_list)
                        item_notes.append(f"cleansed {', '.join(cure_list)}")
                    _apply_combat_item_buffs_and_barrier(
                        healed_target_npc,
                        tgt_name=str(healed_target_npc.get("name") or "Companion"),
                        item_obj=item_obj,
                        meta_norm=meta_norm,
                        parsed_item=parsed_item,
                        target_max_hp=n_max_hp,
                        now_abs_min=now_abs_min,
                        is_npc=True,
                        item_notes=item_notes,
                        ctx=ctx,
                    )
                    _sync_companion_combat_target(
                        healed_target_npc,
                        ctx.get("active_party_npcs"),
                        current_npcs,
                        living_allies,
                    )
                    combat_log.append(
                        f"🧪 **{acting_char_name}** used **{item_display_name}** on **{healed_target_npc['name']}**"
                        + (f": {', '.join(item_notes)}." if item_notes else ".")
                    )
                else:
                    tgt_c = healed_target_char or acting_char_data
                    tgt_nm = str(tgt_c.get("name") or acting_char_name)
                    tgt_caps = (ctx.get("effective_caps_by_name") or {}).get(tgt_nm)
                    if tgt_caps is not None:
                        tgt_max_hp, tgt_max_mp = int(tgt_caps[0]), int(tgt_caps[1])
                    else:
                        tgt_max_hp = eff_max_hp if tgt_c is acting_char_data else max(1, int(tgt_c.get("max_hp", 100) or 100))
                        tgt_max_mp = eff_max_mp if tgt_c is acting_char_data else max(0, int(tgt_c.get("max_mp", 100) or 100))
                    h_val = int(round(max(raw_h_val, compute_consumable_restore(item_tier, tgt_max_hp, role=item_role_chk, resource="hp")) * restore_scale)) if raw_h_val > 0 else 0
                    m_val = int(round(max(raw_m_val, compute_consumable_restore(item_tier, tgt_max_mp, role=item_role_chk, resource="mp")) * restore_scale)) if raw_m_val > 0 else 0
                    if h_val > 0:
                        old_hp = int(tgt_c.get("hp", 0) or 0)
                        new_hp = min(tgt_max_hp, old_hp + h_val)
                        actual_h = max(0, new_hp - old_hp)
                        tgt_c["hp"] = new_hp
                        if actual_h > 0:
                            player_heal_by_name[tgt_nm] = player_heal_by_name.get(tgt_nm, 0) + actual_h
                            item_notes.append(f"Restored **+{actual_h} HP**")
                            all_eids = [str(e.get("id") or e.get("name")) for e in enemies if e.get("hp", 0) > 0]
                            update_threat_on_action(threat_matrix, str(acting_char_name), "heal", [], all_eids, effective_healing=actual_h, sticky_taunts=sticky_taunts)
                    if m_val > 0:
                        old_mp = int(tgt_c.get("mp", 0) or 0)
                        new_mp = min(tgt_max_mp, old_mp + m_val)
                        actual_m = max(0, new_mp - old_mp)
                        tgt_c["mp"] = new_mp
                        if actual_m > 0:
                            player_mp_change_by_name[tgt_nm] = player_mp_change_by_name.get(tgt_nm, 0) + actual_m
                            item_notes.append(f"**+{actual_m} MP**")
                    if cure_list:
                        cure_low = {str(c).strip().lower() for c in cure_list}
                        if "all" in cure_low:
                            clear_hostile_statuses(tgt_c)
                        else:
                            clear_hostile_statuses(tgt_c, targets=cure_list)
                        ctx.setdefault("player_status_sync_by_name", {})[tgt_nm] = list(tgt_c.get("status_effects") or [])
                        ctx.setdefault("player_status_replace_names", set()).add(tgt_nm)
                        item_notes.append(f"cleansed **{', '.join(cure_list)}**")
                    _apply_combat_item_buffs_and_barrier(
                        tgt_c,
                        tgt_name=tgt_nm,
                        item_obj=item_obj,
                        meta_norm=meta_norm,
                        parsed_item=parsed_item,
                        target_max_hp=tgt_max_hp,
                        now_abs_min=now_abs_min,
                        is_npc=False,
                        item_notes=item_notes,
                        ctx=ctx,
                    )
                    tgt_desc = f" on **{tgt_nm}**" if tgt_nm != acting_char_name else ""
                    combat_log.append(
                        f"🧪 **{acting_char_name}** used **{item_display_name}**{tgt_desc}"
                        + (f": {', '.join(item_notes)}." if item_notes else ".")
                    )
            else:
                combat_log.append(f"🎒 **{acting_char_name}** used item: {item_display_name}.")

        elif c_type == "DEFENSIVE_GUARD" or action.get("action_category") == "guard" or _custom_wants_cover:
            g_bonus = max(0, int(player_attrs.get("guard_bonus", 0) or 0))
            g_dt = 6 + int(player_attrs.get("shield_defend_dt_bonus", 0) or 0) + g_bonus
            g_blk = 30 + int(player_attrs.get("shield_defend_block_bonus", 0) or 0) + g_bonus
            apply_status_effect(acting_char_data, f"Defensive Guard [+{g_dt} DT] [+{g_blk}% Block] [1 turn]", source="guard")
            player_attrs["base_dt"] = player_attrs.get("base_dt", 0) + g_dt
            player_attrs["block_chance"] = player_attrs.get("block_chance", 0) + g_blk
            guard_mp_note = ""
            if eff_max_mp > 0:
                cur_mp = int(acting_char_data.get("mp", 0) or 0)
                rec_mp = max(2, int(round(eff_max_mp * 0.15)))
                new_mp = min(eff_max_mp, cur_mp + rec_mp)
                gained_mp = max(0, new_mp - cur_mp)
                acting_char_data["mp"] = new_mp
                if gained_mp > 0:
                    player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + gained_mp
                    guard_mp_note = f" Restored **+{gained_mp} MP** via Guard Focus!"
            _cov_prop_to_anchor: Optional[Dict[str, Any]] = None
            if action.get("grants_cover") and action.get("cover_prop_name"):
                _cov_prop_to_anchor = {
                    "name": str(action["cover_prop_name"]),
                    "slug": str(action.get("cover_prop_slug") or _spatial_slugify(str(action["cover_prop_name"]))),
                    "cover_bonus": int(action.get("cover_bonus") or 2),
                }
            elif _custom_cover_prop is not None and _custom_wants_cover:
                _cov_prop_to_anchor = dict(_custom_cover_prop)
            if _cov_prop_to_anchor is not None:
                _anch = anchor_actor_cover(session, acting_char_data, _cov_prop_to_anchor, user_id=acting_user_id)
                _anch_bonus = int(_anch.get("cover_bonus") or 2)
                if isinstance(combat_ctx, CombatContext):
                    combat_ctx.cover_by_actor[acting_char_name] = _anch_bonus
                    combat_ctx.extra.setdefault("cover_details_by_actor", {})[acting_char_name] = resolve_cover_bonuses(_anch_bonus)
                _cov_tier_txt = "Heavy" if _anch_bonus >= 4 else "Light"
                combat_log.append(
                    f"🛡️ **{acting_char_name}** ducks behind **{_anch.get('focal_point', _cov_prop_to_anchor['name'])}** ({_cov_tier_txt} Cover) and braces defensively! (+{g_dt} DT and +{g_blk}% Block chance){guard_mp_note}"
                )
            else:
                combat_log.append(
                    f"🛡️ **{acting_char_name}** braces and assumes a defensive guard! (+{g_dt} DT and +{g_blk}% Block chance for incoming attacks!){guard_mp_note}"
                )

        elif c_type == "DIPLOMACY_TAUNT" or action.get("action_category") == "taunt":
            if tier in ("crit_success", "success"):
                debuff_val = 25 if tier == "crit_success" else 15
                apply_status_effect(target_enemy, f"Demoralized [-{debuff_val}% ATK] [2 turns]", source="taunt", source_attrs=player_attrs)
                combat_log.append(f"🗣️ **{acting_char_name}** intimidates **{target_enemy['name']}**! They are demoralized and suffer -{debuff_val}% ATK!")
                target_eid = str(target_enemy.get("id") or target_enemy.get("name"))
                all_eids = [str(e.get("id") or e.get("name")) for e in enemies if e.get("hp", 0) > 0]
                update_threat_on_action(threat_matrix, str(acting_char_name), "taunt", [target_eid], all_eids, is_taunt=True, sticky_taunts=sticky_taunts)
            else:
                combat_log.append(f"🗣️ **{acting_char_name}** attempted to taunt **{target_enemy['name']}**, but they brushed off the insult!")

        elif c_type == "WEAKNESS_EXPLOIT" or action.get("action_category") == "exploit" or "scan" in action.get("label", "").lower():
            if tier in ("crit_success", "success"):
                res_list = target_enemy.get("resistances", [])
                weak_list = target_enemy.get("weaknesses", [])
                imm_list = target_enemy.get("immunities", [])
                # Reveal affinities for ALL genres (not only Anomalous Incursions).
                target_enemy["revealed_weaknesses"] = list(dict.fromkeys([*(target_enemy.get("revealed_weaknesses") or ()), *weak_list]))
                target_enemy["revealed_resistances"] = list(dict.fromkeys([*(target_enemy.get("revealed_resistances") or ()), *res_list]))
                target_enemy["revealed_immunities"] = list(dict.fromkeys([*(target_enemy.get("revealed_immunities") or ()), *imm_list]))

                _scen_scan = (
                    str((session or {}).get("scenario") or ctx.get("scen_cbt") or "fantasy")
                    if isinstance(session, Mapping)
                    else str(ctx.get("scen_cbt") or "fantasy")
                )
                if _is_bestiary_eligible_enemy(target_enemy, genre_family=resolve_enemy_genre_family(_scen_scan)):
                    target_enemy["_bestiary_analyzed"] = True
                r_str = f"Resistances: {', '.join(res_list)}" if res_list else "No resistances"
                w_str = f"Weaknesses: {', '.join(weak_list)}" if weak_list else "No weaknesses"
                i_str = f" | Immunities: {', '.join(imm_list)}" if imm_list else ""
                apply_status_effect(acting_char_data, "Weakpoint Analyzed [+15% ACC] [2 turns]", source="scan")
                scan_extra = ""
                if target_enemy.get("taboo") or isinstance(target_enemy.get("anomaly_blueprint"), dict):
                    target_enemy["dossier_revealed"] = True
                    if isinstance(target_enemy.get("anomaly_blueprint"), dict):
                        from mechanics.world.folklore.folklore_mechanics import unmask_blueprint_disguise
                        unmasked_bp, unmask_msg = unmask_blueprint_disguise(target_enemy["anomaly_blueprint"])
                        unmasked_bp["dossier_revealed"] = True
                        target_enemy["anomaly_blueprint"] = unmasked_bp
                        if unmask_msg:
                            target_enemy["name"] = str(unmasked_bp.get("canonical_name") or unmasked_bp.get("name") or target_enemy["name"])
                            target_enemy["is_disguised"] = False
                            scan_extra += f" | {unmask_msg}"
                        if sess_id_cbt:
                            try:
                                db.record_session_anomaly_field_log(int(sess_id_cbt), unmasked_bp, stage="verified")
                                if unmasked_bp.get("codex_id"):
                                    db.record_folklore_codex_progress(
                                        db.get_session_participant_user_ids(int(sess_id_cbt)) or ([acting_user_id] if acting_user_id else []),
                                        str(unmasked_bp["codex_id"]),
                                        stage="verified",
                                    )
                            except Exception:
                                pass
                        if sess_id_cbt and (target_enemy.get("incursion_id") or target_enemy.get("breach_id") or target_enemy.get("linked_quest_id")):
                            try:
                                from mechanics.world.events.anomalous import reveal_anomaly_dossier
                                _scan_inc = str(target_enemy.get("incursion_id") or target_enemy.get("breach_id") or "")
                                reveal_anomaly_dossier(
                                    session_id=int(sess_id_cbt),
                                    quest_id=str(target_enemy.get("linked_quest_id") or ""),
                                    incursion_id=_scan_inc,
                                    breach_id=_scan_inc,
                                )
                            except Exception:
                                pass
                    tb_scan = target_enemy.get("taboo") or (target_enemy.get("anomaly_blueprint") or {}).get("taboo") or {}
                    rule_txt = tb_scan.get("rule_text") or tb_scan.get("taboo_rule") or ""
                    hint_txt = tb_scan.get("exploit_hint") or tb_scan.get("containment_protocol") or ""
                    if isinstance(tb_scan, dict) and (rule_txt or hint_txt):
                        scan_extra += f" | 📜 Taboo: {rule_txt} ({hint_txt})"
                combat_log.append(f"👁️ **{acting_char_name}** scanned **{target_enemy['name']}**! {w_str} | {r_str}{i_str}.{scan_extra}")
            else:
                combat_log.append(f"👁️ **{acting_char_name}** scanned **{target_enemy['name']}**, but could not expose a clear weakness.")

        elif c_type == "EVADE_TACTICAL_FLEE" or action.get("action_category") == "flee" or "flee" in action.get("label", "").lower() or "disengage" in action.get("label", "").lower():
            if is_session_realm_locked_down(session):
                combat_log.append(
                    f"🔒 **{acting_char_name}** tried to disengage, but escape is blocked by the area lockdown — clear all hostiles first!"
                )
            elif tier in ("crit_success", "success"):
                ctx["fled_battle"] = True
                combat_log.append(f"🏃 **{acting_char_name}** successfully disengaged and fled from combat!")
            else:
                combat_log.append(f"🏃 **{acting_char_name}** attempted to disengage, but was cut off by **{target_enemy['name']}**!")

        elif (
            c_type == "STEALTH_VANISH"
            or action.get("action_category") == "stealth"
            or "vanish" in action.get("label", "").lower()
            or "hide in shadows" in action.get("label", "").lower()
        ):
            if tier in ("crit_success", "success"):
                if isinstance(session, dict):
                    set_actor_combat_vanished(session, True, user_id=acting_user_id, also_set_hidden=True)
                crit_note = " *(Perfect Shadow Blend!)*" if tier == "crit_success" else ""
                apply_status_effect(acting_char_data, "Hidden in Shadows [+50% Next Attack, Aggro Shed] [1 turn]", source="stealth")
                combat_log.append(f"💨 **{acting_char_name}** slipped into the shadows and vanished from enemy sight!{crit_note}")
            else:
                combat_log.append(f"💨 **{acting_char_name}** attempted to vanish into the shadows, but **{target_enemy['name']}** kept line-of-sight!")

        elif (
            c_type == "ENVIRONMENTAL_TRAP"
            or action.get("action_category") == "trap"
            or action.get("combat_tactical_archetype") == "environmental_hazard"
        ):
            if tier in ("crit_success", "success"):
                trap_stat = max(player_attrs.get("matk", 20), player_attrs.get("atk", 20))
                mult = 1.85 if tier == "crit_success" else 1.25
                trap_dmg = max(12, int(round(trap_stat * mult)))
                _pre_hp_tr = int(target_enemy.get("hp", 0) or 0)
                applied_dmg = apply_damage_to_enemy(target_enemy, trap_dmg)
                ctx["total_enemy_damage"] += applied_dmg
                if applied_dmg > 0:
                    _record_step_hit(ctx, acting_char_data, target_enemy, applied_dmg, is_weapon_attack=False, pips_already_updated=is_anom_combat)
                _check_and_grant_kill_rewards(target_enemy, _pre_hp_tr)
                if not target_enemy.get("telegraphed_skill"):
                    _apply_status_or_boss_surge(target_enemy, "Staggered [1 turn]", boss_telegraph_state, combat_log, source="trap", source_attrs=player_attrs)
                crit_tag = " *(Critical hit!)*" if tier == "crit_success" else ""
                combat_log.append(f"⚙️ **{acting_char_name}** triggered an environmental hazard on **{target_enemy['name']}**: Dealt **{applied_dmg} damage** and Staggered them{crit_tag}!")
            else:
                combat_log.append(f"⚙️ **{acting_char_name}** attempted to use the environment against **{target_enemy['name']}**, but it failed to trigger!")

        elif action.get("combat_tactical_archetype") == "combat_parley":
            from mechanics.combat.bridges.social_bridge import compute_morale_parley_bonus

            enemy_tier_rank = int(target_enemy.get("tier_rank", 2) or 2)
            enemy_hp_pct = target_enemy.get("hp", 100) / max(1, target_enemy.get("max_hp", 100))
            morale_info = compute_morale_parley_bonus(
                session,
                acting_char_data,
                enemies,
                living_allies=living_allies,
                target_enemy=target_enemy,
            )
            strong_morale_leverage = bool(
                (morale_info.get("hp_low") or morale_info.get("outnumbered"))
                and int(morale_info.get("total_bonus", 0) or 0) >= 20
            )
            if target_enemy.get("requires_non_lethal_subdue"):
                if tier in ("crit_success", "success"):
                    target_enemy["hp"] = 0
                    target_enemy["surrendered"] = True
                    target_enemy["contained_via_parley"] = True
                    surrendered_enemies.append(target_enemy["name"])
                    surrendered_enemy_dicts.append(dict(target_enemy))
                    fled_enemies.append(target_enemy["name"])
                    combat_log.append(
                        f"🗣️ **{acting_char_name}** calmed **{target_enemy['name']}**'s agitation! "
                        f"**{target_enemy['name']}** lowered its guard and entered containment willingly!"
                    )
                else:
                    combat_log.append(
                        f"🗣️ **{acting_char_name}** attempted to calm **{target_enemy['name']}**, "
                        f"but its agitated resonance lashed back!"
                    )
            elif (
                target_enemy.get("is_anomalous_manifestation")
                and str(target_enemy.get("sapience") or "").lower() in ("instinctual", "non_sapient")
                and not target_enemy.get("taboo_seal_unlocked")
            ):
                combat_log.append(
                    f"🗣️ **{acting_char_name}** attempted to parley with **{target_enemy['name']}**, "
                    f"but the {target_enemy.get('sapience', 'non-sapient')} anomaly cannot be reasoned with verbally!"
                )
            elif (
                target_enemy.get("is_anomalous_manifestation")
                and str(target_enemy.get("sapience") or "").lower() == "compulsive"
                and not (
                    target_enemy.get("dossier_revealed")
                    or (target_enemy.get("anomaly_blueprint") or {}).get("dossier_revealed")
                    or target_enemy.get("taboo_seal_unlocked")
                )
            ):
                combat_log.append(
                    f"🗣️ **{acting_char_name}** tried to talk **{target_enemy['name']}** down, but its compulsive loop "
                    f"ignores words until its folklore pattern is understood!"
                )
            elif _enemy_has_unsealed_tether(target_enemy):
                combat_log.append(
                    f"🏺 **{target_enemy['name']}** wavers at **{acting_char_name}**'s words, but its bound vessel keeps "
                    f"re-anchoring it—seal the tether before it can be contained!"
                )
            elif tier == "crit_success" or (
                tier == "success"
                and (
                    (enemy_tier_rank <= 3 and enemy_hp_pct <= 0.50)
                    or (enemy_tier_rank <= int((player_attrs.get("party_command_aura") or {}).get("parley_max_tier", 0) or 0) and enemy_tier_rank >= 3)
                    or (enemy_tier_rank <= 4 and strong_morale_leverage and enemy_hp_pct < 0.35)
                    or (enemy_tier_rank <= 2 and strong_morale_leverage)
                )
            ):
                surrendered_enemies.append(target_enemy["name"])
                fled_enemies.append(target_enemy["name"])
                target_enemy["hp"] = 0
                target_enemy["surrendered"] = True
                if target_enemy.get("is_anomalous_manifestation"):
                    target_enemy["contained_via_parley"] = True
                    surrendered_enemy_dicts.append(dict(target_enemy))
                elif (
                    not target_enemy.get("is_combat_sim_enemy")
                    and not target_enemy.get("is_sparring_monster")
                    and not target_enemy.get("sparring")
                    and not target_enemy.get("non_lethal_ko")
                ):
                    if target_enemy.get("npc_capable"):
                        target_enemy["_promotion_outcome"] = "pacified"
                    surrendered_enemy_dicts.append(dict(target_enemy))
                leverage_note = " *(Morale Leverage)*" if strong_morale_leverage else ""
                combat_log.append(
                    f"🏳️ **{acting_char_name}** broke **{target_enemy['name']}**'s will to fight{leverage_note}! "
                    f"**{target_enemy['name']}** dropped their weapon and surrendered!"
                )
            elif tier == "success":
                apply_status_effect(target_enemy, "Hesitating / Demoralized [-25% ATK] [2 turns]", source="parley", source_attrs=player_attrs)
                _apply_status_or_boss_surge(target_enemy, "Staggered [1 turn]", boss_telegraph_state, combat_log, source="parley", source_attrs=player_attrs)
                combat_log.append(
                    f"🗣️ **{acting_char_name}** shook **{target_enemy['name']}**'s resolve! "
                    f"They are **Hesitating / Demoralized (-25% ATK)** and **Staggered** for 1 turn!"
                )
            else:
                combat_log.append(f"🗣️ **{acting_char_name}** attempted to parley with **{target_enemy['name']}**, but they refused to yield!")

        elif action.get("combat_tactical_archetype") == "tactical_debuff":
            if tier in ("crit_success", "success"):
                apply_status_effect(target_enemy, "Vulnerable [-25% EVA, -20% ATK] [2 turns]", source="debuff", source_attrs=player_attrs)
                _apply_status_or_boss_surge(target_enemy, "Staggered [1 turn]", boss_telegraph_state, combat_log, source="debuff", source_attrs=player_attrs)
                combat_log.append(
                    f"🎯 **{acting_char_name}** executed a tactical disruption on **{target_enemy['name']}**: "
                    f"Inflicted **Vulnerable (-25% EVA, -20% ATK)** and **Staggered [1 turn]**!"
                )
            else:
                combat_log.append(f"🎯 **{acting_char_name}** attempted a tactical disruption against **{target_enemy['name']}**, but they anticipated the feint!")

        elif action.get("combat_tactical_archetype") == "reposition":
            if tier in ("crit_success", "success"):
                apply_status_effect(acting_char_data, "Evasive Maneuver [+30% EVA] [1 turn]", source="reposition")
                apply_status_effect(acting_char_data, "Flanking Advantage [+25% ACC, +20% ATK] [2 turns]", source="reposition")
                player_attrs["dodge_chance"] = min(85, player_attrs.get("dodge_chance", 5) + 30)
                try:
                    phys = session.get("physical_state") if isinstance(session, dict) else None
                    if isinstance(phys, dict) and isinstance(phys.get("actors"), dict):
                        for ak, av in phys["actors"].items():
                            if ak.lower() == acting_char_name.lower() and isinstance(av, dict):
                                av["tether"] = "none"
                except Exception:
                    pass
                combat_log.append(
                    f"💨 **{acting_char_name}** repositioned with agile footwork! "
                    f"Cleared restraints, gained **+30% Evasion** this turn, and secured **Flanking Advantage (+25% ACC, +20% ATK)**!"
                )
            else:
                combat_log.append(f"💨 **{acting_char_name}** tried to reposition around **{target_enemy['name']}**, but was forced back!")

        elif action.get("combat_tactical_archetype") == "called_shot":
            _cs_band_chk = resolve_attack_range_band(action, player_weapon, action.get("attack_type"))
            if _cs_band_chk == "melee" and clear_actor_cover(session, acting_char_data, user_id=acting_user_id):
                if isinstance(combat_ctx, CombatContext):
                    combat_ctx.cover_by_actor.pop(acting_char_name, None)
                    _cs_cd_map = combat_ctx.extra.get("cover_details_by_actor")
                    if isinstance(_cs_cd_map, dict):
                        _cs_cd_map.pop(acting_char_name, None)
                combat_log.append(f"🏃 **{acting_char_name}** left cover to close into melee.")
            if is_vanished:
                acting_char_data["status_effects"] = [
                    s for s in acting_char_data.get("status_effects", [])
                    if "hidden in shadows" not in normalize_status_effect(s)["name"].lower()
                ]
                ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data["status_effects"])
                ctx.setdefault("player_status_replace_names", set()).add(acting_char_name)
                if isinstance(session, dict):
                    set_actor_combat_vanished(session, False, user_id=acting_user_id)
            if tier in ("crit_success", "success"):
                reduced_armor = dict(enemy_armor)
                reduced_armor["base_dt"] = int(reduced_armor.get("base_dt", 0) * 0.60)
                reduced_armor["base_magic_dt"] = int(reduced_armor.get("base_magic_dt", 0) * 0.60)
                cs_enemy_attrs = dict(enemy_attrs)
                cs_enemy_attrs["base_dt"] = int(cs_enemy_attrs.get("base_dt", 0) * 0.60)
                cs_enemy_attrs["base_magic_dt"] = int(cs_enemy_attrs.get("base_magic_dt", 0) * 0.60)
                raw_cs_tdt = cs_enemy_attrs.get("type_dt")
                if isinstance(raw_cs_tdt, dict):
                    cs_enemy_attrs["type_dt"] = {
                        k: (int(v * 0.60) if isinstance(v, (int, float)) else v)
                        for k, v in raw_cs_tdt.items()
                    }
                native_w_elem_cs = _extract_native_weapon_element(player_weapon, action.get("attack_type"))
                active_coat_cs = hydrate_weapon_coating(acting_char_data)
                imbue_elem_cs = (
                    str(active_coat_cs["element"]).strip().lower()
                    if isinstance(active_coat_cs, dict) and int(active_coat_cs.get("rounds", 0) or 0) > 0 and active_coat_cs.get("element")
                    else ""
                )
                _cs_is_heavy, _cs_is_unarmed = _is_heavy_or_unarmed_attack(
                    action, player_attrs, weapon_item, player_weapon, action.get("stance")
                )
                _cs_ap_bonus = float(player_attrs.get("heavy_unarmed_ap_bonus", 0.0) or 0.0) if (_cs_is_heavy or _cs_is_unarmed) else 0.0
                _cs_eff_wmeta = dict(player_weapon)
                _cs_base_ap = _resolve_base_weapon_ap(_cs_eff_wmeta)
                if _cs_ap_bonus > 0.0:
                    _cs_eff_wmeta["armor_penetration"] = min(0.75, _cs_base_ap + _cs_ap_bonus)
                tactical_res, cs_weapon_meta, cs_base_dmg, cs_layered_packets = _compute_layered_weapon_tactical_damage(
                    attacker_attrs=player_attrs,
                    defender_attrs=cs_enemy_attrs,
                    weapon_meta=_cs_eff_wmeta,
                    armor_meta=reduced_armor,
                    tier="success",
                    attacker_level=acting_char_data.get("level", 1),
                    defender_max_hp=target_enemy.get("max_hp", 100),
                    attack_type=action.get("attack_type"),
                    stance=None,
                    seasonal_combat_mods=seasonal_cmods,
                    target_is_wet=is_combat_target_wet(target_enemy, ctx),
                    target_hp=target_enemy.get("hp"),
                    native_elem=native_w_elem_cs,
                    active_coat=active_coat_cs,
                    imbue_elem_active=imbue_elem_cs,
                    is_anom_combat=is_anom_combat,
                    acting_char_data=acting_char_data,
                    target_enemy=target_enemy,
                    base_ap_sum=_cs_base_ap + _cs_ap_bonus,
                )
                mult = 1.60 if tier == "crit_success" else 1.15
                if _cs_is_heavy and float(player_attrs.get("heavy_damage_mult_bonus", 0.0) or 0.0) > 0.0:
                    mult *= (1.0 + float(player_attrs["heavy_damage_mult_bonus"]))
                if float(tactical_res.get("matchup_mult", 1.0) or 1.0) > 1.0:
                    mult *= float(_target_intel_r1.get("weakness_dmg_mult", 1.0) or 1.0)
                cs_dmg = max(6, int(round(cs_base_dmg * mult)))
                if cs_layered_packets:
                    cs_layered_packets = [
                        (pe, max(0, int(round(pd * mult))), ps)
                        for pe, pd, ps in cs_layered_packets
                    ]
                pre_hp_cs = int(target_enemy.get("hp", 0) or 0)
                pre_sub_cs = bool(target_enemy.get("is_subdued_ready"))
                applied_dmg = apply_damage_to_enemy(target_enemy, cs_dmg)
                ctx["total_enemy_damage"] += applied_dmg
                if applied_dmg > 0:
                    _record_step_hit(ctx, acting_char_data, target_enemy, applied_dmg, is_weapon_attack=True, pips_already_updated=is_anom_combat)
                    cs_in_dt, cs_in_sub = resolve_weapon_hit_damage_channel(cs_weapon_meta, action.get("attack_type"))
                    _record_hit_affinity_reveal(
                        target_enemy,
                        single_dtype=cs_in_dt,
                        single_subtype=cs_in_sub,
                        layered_packets=cs_layered_packets,
                    )
                    rx_cs = _apply_layered_elemental_reactions(
                        target_enemy=target_enemy,
                        layered_packets=cs_layered_packets,
                        single_dtype=cs_in_dt,
                        single_subtype=cs_in_sub,
                        actual_dmg=applied_dmg,
                        target_attrs=cs_enemy_attrs,
                        weather_applies_wet=bool(wx_wet_active_p and is_combat_target_wet(target_enemy, ctx)),
                        boss_telegraph_state=boss_telegraph_state,
                        combat_log=combat_log,
                        rng=_rng if isinstance(_rng, random.Random) else None,
                        apply_damage_to_enemy=apply_damage_to_enemy,
                        source_attrs=player_attrs,
                    )
                    if rx_cs:
                        reaction_superseded_ailment = bool(rx_cs.get("skip_signature_ailment"))
                        if rx_cs.get("bonus_damage_applied"):
                            ctx["total_enemy_damage"] += int(rx_cs.get("applied_bonus_damage", 0) or 0)
                    was_nl_cs = bool(is_non_lethal_active or target_enemy.get("sparring") or acting_char_data.get("is_non_lethal"))
                    mercy_ov_cs = bool(
                        was_nl_cs
                        and (
                            applied_dmg < cs_dmg
                            or (not pre_sub_cs and bool(target_enemy.get("is_subdued_ready")))
                            or (pre_hp_cs <= 1 and applied_dmg == 0)
                        )
                    )
                    ls_rate_cs = min(0.12, max(0.0, float(player_attrs.get("lifesteal", 0.0) or 0.0)))
                    if ls_rate_cs > 0.0 and _cs_band_chk in ("melee", "reach") and not mercy_ov_cs:
                        ls_heal_cs = int(round(applied_dmg * ls_rate_cs))
                        if ls_heal_cs > 0:
                            old_hp_cs = int(acting_char_data.get("hp", 0) or 0)
                            acting_char_data["hp"] = min(eff_max_hp, old_hp_cs + ls_heal_cs)
                            gained_cs = acting_char_data["hp"] - old_hp_cs
                            if gained_cs > 0:
                                player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_cs
                                combat_log.append(f"🩸 **{acting_char_name}** drained **+{gained_cs} HP** via Lifesteal!")
                    _run_on_hit_buildcraft(target_enemy, applied_dmg, allow_mp_on_hit=True)
                    _check_and_grant_kill_rewards(target_enemy, pre_hp_cs)
                lbl_low = str(action.get("label", "")).lower()
                if any(w in lbl_low for w in ("eye", "eyes", "head", "face", "visor", "sensor", "helm")):
                    part_status = "Blinded [-25% ACC] [2 turns]"
                elif any(w in lbl_low for w in ("hand", "wrist", "arm", "weapon", "grip", "blade", "gun")):
                    part_status = "Disarmed [-25% ATK] [2 turns]"
                else:
                    part_status = "Crippled [-25% EVA] [2 turns]"
                    _apply_status_or_boss_surge(target_enemy, "Staggered [1 turn]", boss_telegraph_state, combat_log, source="called_shot", source_attrs=player_attrs)
                apply_status_effect(target_enemy, part_status, source="called_shot", source_attrs=player_attrs)
                if (
                    tier == "crit_success"
                    and (_cs_is_heavy or _cs_is_unarmed)
                    and player_attrs.get("stagger_on_crit")
                    and target_enemy.get("hp", 0) > 0
                ):
                    _apply_status_or_boss_surge(
                        target_enemy, "Staggered [1 turn]", boss_telegraph_state, combat_log, source="apex_titan", source_attrs=player_attrs
                    )
                crit_tag = " *(Critical Called Shot!)*" if tier == "crit_success" else ""
                combat_log.append(
                    f"🎯 **{acting_char_name}** landed a precision called shot on **{target_enemy['name']}**: "
                    f"Dealt **{applied_dmg} damage** (piercing 40% armor) and inflicted **{part_status.split('[')[0].strip()}**{crit_tag}!"
                )
            else:
                combat_log.append(
                    f"🎯 **{acting_char_name}** aimed a called shot at **{target_enemy['name']}**, but the narrow target slipped out of reach!"
                )

        else:
            action_stance = action.get("stance")
            attack_type = action.get("attack_type")
            _active_hand_model = (
                player_attrs.get("off_hand_model")
                if player_attrs.get("combat_stance") == "offhand_only"
                else player_attrs.get("main_hand_model")
            )
            if use_offhand_slot and not attack_type and _active_hand_model in ("projectile_flat", "draw_hybrid"):
                attack_type = "ranged"
            _melee_band_chk = resolve_attack_range_band(action, player_weapon, attack_type)
            if _melee_band_chk == "melee" and clear_actor_cover(session, acting_char_data, user_id=acting_user_id):
                if isinstance(combat_ctx, CombatContext):
                    combat_ctx.cover_by_actor.pop(acting_char_name, None)
                    _cd_map = combat_ctx.extra.get("cover_details_by_actor")
                    if isinstance(_cd_map, dict):
                        _cd_map.pop(acting_char_name, None)
                combat_log.append(f"🏃 **{acting_char_name}** left cover to close into melee.")
            eff_weapon_meta = dict(player_weapon)
            native_w_elem = _extract_native_weapon_element(player_weapon, attack_type)
            active_coat = hydrate_weapon_coating(acting_char_data)
            imbue_elem_active = (
                str(active_coat["element"]).strip().lower()
                if isinstance(active_coat, dict) and int(active_coat.get("rounds", 0) or 0) > 0 and active_coat.get("element")
                else ""
            )
            if imbue_elem_active and native_w_elem is None:
                eff_weapon_meta["elem_convert_type"] = imbue_elem_active
                eff_weapon_meta["elem_convert_pct"] = float(active_coat.get("convert_pct", 1.0) or 1.0)
            profile_ap_bonus = float(action.get("ap_bonus", 0.0) or 0.0)
            is_heavy_atk, is_unarmed_atk = _is_heavy_or_unarmed_attack(
                action, player_attrs, weapon_item, player_weapon, action_stance
            )
            if is_heavy_atk or is_unarmed_atk:
                profile_ap_bonus += float(player_attrs.get("heavy_unarmed_ap_bonus", 0.0) or 0.0)
            w_t_mods: Dict[str, Any] = (
                evaluate_tier_passives(
                    acting_char_data,
                    int(acting_char_data.get("tier") or acting_char_data.get("level") or 1),
                ).get("modifiers") or {}
                if is_anom_combat
                else {}
            )
            w_primary_channel = native_w_elem or imbue_elem_active or "physical"
            w_matchup: Dict[str, Any] = (
                compute_attribute_matchup_modifiers(w_primary_channel, acting_char_data, target_enemy)
                if is_anom_combat
                else {}
            )
            extra_wpn_ap = float(w_matchup.get("dt_pierce", 0.0) or 0.0)
            base_w_ap = _resolve_base_weapon_ap(eff_weapon_meta)
            if profile_ap_bonus > 0.0 or extra_wpn_ap > 0.0:
                eff_weapon_meta["armor_penetration"] = min(0.75, base_w_ap + profile_ap_bonus + extra_wpn_ap)
            atk_attrs_for_calc = player_attrs
            _atk_profiles_map = eff_weapon_meta.get("attack_profiles") or {}
            _chosen_prof = _atk_profiles_map.get(attack_type) if attack_type else None
            _is_hybrid_melee = bool(
                attack_type in ("thrust", "blunt", "slash", "hack")
                and (
                    (isinstance(_chosen_prof, dict) and _chosen_prof.get("damage_model") == "melee_mult")
                    or eff_weapon_meta.get("archetype") == "musket"
                    or "bayonet_equipped" in (eff_weapon_meta.get("special_traits") or ())
                )
                and _active_hand_model in ("projectile_flat", "draw_hybrid")
            )
            if _is_hybrid_melee:
                atk_attrs_for_calc = dict(player_attrs)
                _p_str = int(player_attrs.get("str", acting_char_data.get("str_", 5)) or 5)
                _p_agi = int(player_attrs.get("agi", acting_char_data.get("agi", 5)) or 5)
                _p_lvl = max(1, int(acting_char_data.get("level", 1) or 1))
                _melee_base = 10 + (_p_str * 10) + (_p_agi * 2) + max(0, (_p_lvl - 1) * 2)
                _melee_flat = int(player_attrs.get("flat_atk", 0) or 0)
                _melee_mult = 1.0 + float(player_attrs.get("mult_atk", 0.0) or 0.0)
                _dmg_dealt_mult = float(p_mods.get("damage_dealt_mult", 1.0))
                atk_attrs_for_calc["atk"] = max(1, int(round((_melee_base + _melee_flat) * _melee_mult * _dmg_dealt_mult)))
                eff_weapon_meta.pop("projectile_type", None)
            tactical_res, eff_weapon_meta, m_dmg, layered_packets = _compute_layered_weapon_tactical_damage(
                attacker_attrs=atk_attrs_for_calc,
                defender_attrs=enemy_attrs,
                weapon_meta=eff_weapon_meta,
                armor_meta=enemy_armor,
                tier=tier,
                attacker_level=acting_char_data.get("level", 1),
                defender_max_hp=target_enemy.get("max_hp", 100),
                attack_type=attack_type,
                stance=action_stance,
                seasonal_combat_mods=seasonal_cmods,
                target_is_wet=is_combat_target_wet(target_enemy, ctx),
                target_hp=target_enemy.get("hp"),
                native_elem=native_w_elem,
                active_coat=active_coat,
                imbue_elem_active=imbue_elem_active,
                is_anom_combat=is_anom_combat,
                acting_char_data=acting_char_data,
                target_enemy=target_enemy,
                base_ap_sum=base_w_ap + profile_ap_bonus,
            )
            profile_dmg_mult = float(action.get("dmg_mult", 1.0) or 1.0)
            if is_heavy_atk and float(player_attrs.get("heavy_damage_mult_bonus", 0.0) or 0.0) > 0.0:
                profile_dmg_mult *= (1.0 + float(player_attrs["heavy_damage_mult_bonus"]))
            if action.get("_fate_touched_glancing") or action.get("_serendipity_glancing"):
                profile_dmg_mult *= 0.50
            if m_dmg > 0 and profile_dmg_mult != 1.0:
                m_dmg = max(1, int(round(m_dmg * profile_dmg_mult)))
                if layered_packets:
                    layered_packets = [
                        (pe, (max(1, int(round(pv * profile_dmg_mult))) if pv > 0 else 0), ps)
                        for pe, pv, ps in layered_packets
                    ]
            if is_anom_combat and m_dmg > 0:
                is_non_corp = _is_incorporeal_target(target_enemy)
                if (
                    layered_packets is not None
                    and len(layered_packets) >= 2
                    and normalize_anomalous_attribute(layered_packets[0][0], fallback="") != normalize_anomalous_attribute(layered_packets[1][0], fallback="")
                ):
                    p0_elem, p0_val, p0_share = layered_packets[0]
                    p1_elem, p1_val, p1_share = layered_packets[1]
                    m0_out = float(w_matchup.get("outgoing_mult", 1.0) or 1.0)
                    m1_out = float(compute_attribute_matchup_modifiers(p1_elem, acting_char_data, target_enemy).get("outgoing_mult", 1.0) or 1.0)
                    if p0_val > 0 and m0_out != 1.0 and not (is_non_corp and normalize_anomalous_attribute(p0_elem, fallback="physical") == "physical"):
                        p0_val = max(1, int(round(p0_val * m0_out)))
                    if p1_val > 0 and m1_out != 1.0 and not (is_non_corp and normalize_anomalous_attribute(p1_elem, fallback="physical") == "physical"):
                        p1_val = max(1, int(round(p1_val * m1_out)))
                    layered_packets = [(p0_elem, p0_val, p0_share), (p1_elem, p1_val, p1_share)]
                    m_dmg = max(0, p0_val + p1_val)
                else:
                    m_out_w = float(w_matchup.get("outgoing_mult", 1.0) or 1.0)
                    is_phys_chan = normalize_anomalous_attribute(w_primary_channel, fallback="physical") == "physical"
                    if m_out_w != 1.0 and not (is_non_corp and is_phys_chan):
                        m_dmg = max(1, int(round(m_dmg * m_out_w)))
                if target_enemy.get("is_breached") and w_t_mods.get("breach_dmg_bonus"):
                    m_dmg = max(1, int(round(m_dmg * (1.0 + float(w_t_mods["breach_dmg_bonus"])))))
                if w_t_mods.get("boss_dmg_bonus") and (
                    bool(target_enemy.get("is_boss")) or str(target_enemy.get("rank") or "").lower() == "boss" or int(target_enemy.get("tier_rank") or 0) >= 5
                ):
                    m_dmg = max(1, int(round(m_dmg * (1.0 + float(w_t_mods["boss_dmg_bonus"])))))
                if w_t_mods.get("cursed_dmg_bonus") and _is_cursed_or_undead_foe(target_enemy):
                    m_dmg = max(1, int(round(m_dmg * (1.0 + float(w_t_mods["cursed_dmg_bonus"])))))
                if w_t_mods.get("debuffed_dmg_bonus") and _is_debuffed_foe(target_enemy):
                    m_dmg = max(1, int(round(m_dmg * (1.0 + float(w_t_mods["debuffed_dmg_bonus"])))))
                if tier == "crit_success":
                    w_extra_crit = 0.0
                    if w_t_mods.get("frozen_crit_dmg_bonus") and _foe_has_status_token(target_enemy, "frozen"):
                        w_extra_crit += float(w_t_mods["frozen_crit_dmg_bonus"])
                    if w_t_mods.get("confused_crit_dmg_bonus") and (_foe_has_status_token(target_enemy, "confused") or _is_debuffed_foe(target_enemy)):
                        w_extra_crit += float(w_t_mods["confused_crit_dmg_bonus"])
                    if w_extra_crit > 0.0:
                        m_dmg = max(1, int(round(m_dmg * (compute_crit_damage_mult(1.5 + w_extra_crit, player_attrs) / max(1.0, compute_crit_damage_mult(1.5, player_attrs))))))
                if p_med == "somatic_overdrive" and _melee_band_chk in ("melee", "reach") and any(
                    "somatic overdrive" in normalize_status_effect(s)["name"].lower()
                    for s in (acting_char_data.get("status_effects") or ())
                ):
                    m_dmg = max(1, int(round(m_dmg * 1.15)))
            _intel_weak_mult = float(_target_intel_r1.get("weakness_dmg_mult", 1.0) or 1.0)
            if m_dmg > 0 and _intel_weak_mult > 1.0 and float(tactical_res.get("matchup_mult", 1.0) or 1.0) > 1.0:
                m_dmg = max(1, int(round(m_dmg * _intel_weak_mult)))
            if tactical_res["blocked"]:
                combat_log.append(f"🛡️ **{target_enemy['name']}** raised their guard, mitigating 40% damage!")

            _target_tier_rank = int(target_enemy.get("tier_rank") or 0)
            _target_tier_str = str(target_enemy.get("tier") or "").strip().lower()
            _is_boss_or_elite_target = (
                _target_tier_rank >= 3
                or _target_tier_str in ("elite", "miniboss", "boss")
                or bool(
                    target_enemy.get("is_boss")
                    or target_enemy.get("is_climax_boss")
                    or target_enemy.get("is_site_locus_boss")
                )
            )
            if (
                not _is_boss_or_elite_target
                and not target_enemy.get("requires_non_lethal_subdue")
                and tier == "crit_success"
                and (target_enemy.get("hp", 100) / max(1, target_enemy.get("max_hp", 100))) <= 0.60
            ):
                if _rng.random() < 0.30:
                    m_dmg = target_enemy.get("hp", 100)

            if tier in ("crit_success", "success") and m_dmg > 0:
                ctx["total_enemy_damage"] += m_dmg
                _basic_info = get_awakened_basic_strike(p_attr, p_med, equipped_weapon=weapon_item) if is_anom_combat else {}
                _base_wpn_shred = int(_basic_info.get("stability_shred", 12) or 12)
                if is_anom_combat and p_med == "somatic_overdrive" and _melee_band_chk in ("melee", "reach") and any(
                    "somatic overdrive" in normalize_status_effect(s)["name"].lower()
                    for s in (acting_char_data.get("status_effects") or ())
                ):
                    _base_wpn_shred += 8
                _shred_m, _attr_m = _pre_mark_anomalous_hit(
                    target_enemy, _base_wpn_shred, _basic_info.get("attack_attribute", p_attr)
                )
                is_ordnance_coat = bool(
                    (isinstance(active_coat, dict) and active_coat.get("source") == "ordnance_imbuement")
                    or p_med == "ordnance_imbuement"
                )
                if is_anom_combat and imbue_elem_active:
                    _shred_imb, _attr_imb = _pre_mark_anomalous_hit(
                        target_enemy, 8 if is_ordnance_coat else 6, imbue_elem_active
                    )
                    _shred_m += _shred_imb
                    if _attr_imb in {str(w).strip().lower() for w in (target_enemy.get("weaknesses") or ())}:
                        _attr_m = _attr_imb
                pre_hp_m = int(target_enemy.get("hp", 0) or 0)
                pre_sub_m = bool(target_enemy.get("is_subdued_ready"))
                actual_m_dmg = apply_damage_to_enemy(target_enemy, m_dmg)
                in_dtype_m, in_subtype_m = resolve_weapon_hit_damage_channel(eff_weapon_meta, attack_type)
                _record_hit_affinity_reveal(
                    target_enemy,
                    single_dtype=in_dtype_m,
                    single_subtype=in_subtype_m,
                    layered_packets=layered_packets,
                )
                rx_m = _apply_layered_elemental_reactions(
                    target_enemy=target_enemy,
                    layered_packets=layered_packets,
                    single_dtype=in_dtype_m,
                    single_subtype=in_subtype_m,
                    actual_dmg=actual_m_dmg,
                    target_attrs=enemy_attrs,
                    weather_applies_wet=bool(wx_wet_active_p and is_combat_target_wet(target_enemy, ctx)),
                    boss_telegraph_state=boss_telegraph_state,
                    combat_log=combat_log,
                    rng=_rng if isinstance(_rng, random.Random) else None,
                    apply_damage_to_enemy=apply_damage_to_enemy,
                    source_attrs=player_attrs,
                )
                if rx_m:
                    reaction_superseded_ailment = bool(rx_m.get("skip_signature_ailment"))
                    rx_shred_pct = float(rx_m.get("bonus_stability_shred_pct", 0.0) or 0.0)
                    if is_anom_combat and rx_shred_pct > 0.0:
                        _shred_m = int(round(_shred_m * (1.0 + rx_shred_pct)))
                        if not target_enemy.get("is_breached") and int(target_enemy.get("max_stability", 0) or 0) > 0:
                            if int(target_enemy.get("stability", 100)) - _shred_m <= 0:
                                target_enemy["_will_breach_this_hit"] = True
                    if rx_m.get("bonus_damage_applied"):
                        ctx["total_enemy_damage"] += int(rx_m.get("applied_bonus_damage", 0) or 0)
                _post_resolve_anomalous_hit(target_enemy, _shred_m, _attr_m)
                _record_step_hit(
                    ctx,
                    acting_char_data,
                    target_enemy,
                    m_dmg,
                    is_weapon_attack=True,
                    pips_already_updated=is_anom_combat,
                )

                # Tactical hooks: Melee Lifesteal (capped at 12%, skipped on non-lethal mercy overflow)
                was_nl_m = bool(is_non_lethal_active or target_enemy.get("sparring") or acting_char_data.get("is_non_lethal"))
                mercy_ov_m = bool(
                    was_nl_m
                    and (
                        actual_m_dmg < m_dmg
                        or (not pre_sub_m and bool(target_enemy.get("is_subdued_ready")))
                        or (pre_hp_m <= 1 and actual_m_dmg == 0)
                    )
                )
                ls_rate_m = min(0.12, max(0.0, float(player_attrs.get("lifesteal", 0.0) or 0.0)))
                if ls_rate_m > 0.0 and _melee_band_chk in ("melee", "reach") and actual_m_dmg > 0 and not mercy_ov_m:
                    ls_heal_m = int(round(actual_m_dmg * ls_rate_m))
                    if ls_heal_m > 0:
                        old_hp_m = int(acting_char_data.get("hp", 0) or 0)
                        acting_char_data["hp"] = min(eff_max_hp, old_hp_m + ls_heal_m)
                        gained_m = acting_char_data["hp"] - old_hp_m
                        if gained_m > 0:
                            player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_m
                            combat_log.append(f"🩸 **{acting_char_name}** drained **+{gained_m} HP** via Lifesteal!")

                # Buildcraft hooks: mp_on_hit (once per weapon step) and independent bleed_chance
                _run_on_hit_buildcraft(target_enemy, actual_m_dmg, allow_mp_on_hit=True)
                _is_catalyst_basic_hit = bool(
                    _active_hand_model == "catalyst"
                    and not _is_hybrid_melee
                    and not (isinstance(_chosen_prof, dict) and _chosen_prof.get("damage_model") == "melee_mult")
                )
                if _is_catalyst_basic_hit and actual_m_dmg > 0:
                    _cur_mp_cat = int(acting_char_data.get("mp", 0) or 0)
                    _cat_mp_gain = max(0, min(3, eff_max_mp - _cur_mp_cat))
                    if _cat_mp_gain > 0:
                        acting_char_data["mp"] = _cur_mp_cat + _cat_mp_gain
                        player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + _cat_mp_gain
                        combat_log.append(f"🔮 **{acting_char_name}** channeled **+{_cat_mp_gain} MP** on catalyst hit!")
                _check_and_grant_kill_rewards(target_enemy, pre_hp_m)

                # Tactical hooks: Standard-combat poise_shred stagger proc (capped 25%, Boss Stagger Surge safe)
                poise_stag_ch = min(0.25, max(0.0, float(player_attrs.get("poise_shred_stagger_chance", 0.0) or 0.0)))
                _maybe_apply_poise_shred_stagger(
                    is_anom_combat=is_anom_combat,
                    reaction_superseded=reaction_superseded_ailment,
                    poise_stag_ch=poise_stag_ch,
                    actual_dmg=actual_m_dmg,
                    target_enemy=target_enemy,
                    enemy_attrs=enemy_attrs,
                    boss_telegraph_state=boss_telegraph_state,
                    combat_log=combat_log,
                    acting_char_name=acting_char_name,
                    player_attrs=player_attrs,
                    rng=_rng,
                )

                tags_log = []
                if tactical_res.get("dual_wield") or action_stance == "dual_wield" or action.get("dual_wield"):
                    tags_log.append("*(Dual-Wield Flurry!)*")
                if tactical_res.get("versatile_2h"):
                    tags_log.append("*(Two-Handed Grip! +20% damage, +10% AP)*")
                if tactical_res.get("flanking_backstab"):
                    tags_log.append("*(Flanking Backstab! +50% damage)*")
                    acting_char_data["status_effects"] = [
                        s for s in acting_char_data.get("status_effects", [])
                        if "hidden in shadows" not in normalize_status_effect(s)["name"].lower()
                    ]
                    ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data["status_effects"])
                    ctx.setdefault("player_status_replace_names", set()).add(acting_char_name)
                    if isinstance(session, dict):
                        set_actor_combat_vanished(session, False, user_id=acting_user_id)
                elif tactical_res.get("ambush_strike"):
                    tags_log.append("*(Ambush Strike! +50% surprise damage)*")
                    if isinstance(session, dict):
                        set_actor_combat_vanished(session, False, user_id=acting_user_id, also_set_hidden=False)
                if tactical_res.get("brawler_synergy"):
                    tags_log.append("*(Brawler Synergy! +25% unarmed strike)*")
                if tactical_res.get("ap_ratio", 0) > 0:
                    ap_pct = int(round(tactical_res["ap_ratio"] * 100))
                    tags_log.append(f"*(Armor Pierced {ap_pct}%)*")
                tag_str = (" " + " ".join(tags_log)) if tags_log else ""
                combat_log.append(f"⚔️ **{acting_char_name}** attacked **{target_enemy['name']}**: Dealt **{m_dmg} damage**{tag_str}.")

                on_crit_status = action.get("on_crit_status")
                if tier == "crit_success" and on_crit_status and target_enemy.get("hp", 0) > 0:
                    _apply_status_or_boss_surge(
                        target_enemy, f"{on_crit_status} [2 turns]", boss_telegraph_state, combat_log, source="heavy_crit", source_attrs=player_attrs
                    )
                if (
                    tier == "crit_success"
                    and (is_heavy_atk or is_unarmed_atk)
                    and player_attrs.get("stagger_on_crit")
                    and target_enemy.get("hp", 0) > 0
                ):
                    _apply_status_or_boss_surge(
                        target_enemy, "Staggered [1 turn]", boss_telegraph_state, combat_log, source="apex_titan", source_attrs=player_attrs
                    )

                fu_chance = float(player_attrs.get("offhand_followup_chance", 0.0) or 0.0)
                if (
                    player_attrs.get("dual_wield")
                    and not use_offhand_slot
                    and offhand_weapon_item is not None
                    and target_enemy.get("hp", 0) > 0
                    and fu_chance > 0.0
                    and _rng.random() < fu_chance
                ):
                    off_meta = parse_equipment_metadata(offhand_weapon_item)
                    off_model = player_attrs.get("off_hand_model")
                    off_attrs = dict(player_attrs)
                    off_attack_type: Optional[str] = None
                    if player_attrs.get("off_hand_power"):
                        _fu_mult = float(p_mods.get("damage_dealt_mult", 1.0))
                        _scaled_off_power = max(1, int(round(int(player_attrs["off_hand_power"]) * _fu_mult)))
                        if off_model == "catalyst":
                            off_attrs["matk"] = _scaled_off_power
                            off_attack_type = "magical"
                        else:
                            off_attrs["atk"] = _scaled_off_power
                    if off_model in ("projectile_flat", "draw_hybrid"):
                        off_attack_type = "ranged"
                    off_native_elem = _extract_native_weapon_element(off_meta, off_attack_type)
                    off_res, off_eff_meta, off_base_dmg, off_layered_packets = _compute_layered_weapon_tactical_damage(
                        attacker_attrs=off_attrs,
                        defender_attrs=enemy_attrs,
                        weapon_meta=off_meta,
                        armor_meta=enemy_armor,
                        tier="success",
                        attacker_level=acting_char_data.get("level", 1),
                        defender_max_hp=target_enemy.get("max_hp", 100),
                        attack_type=off_attack_type,
                        stance=None,
                        seasonal_combat_mods=seasonal_cmods,
                        target_is_wet=is_combat_target_wet(target_enemy, ctx),
                        target_hp=target_enemy.get("hp"),
                        native_elem=off_native_elem,
                        active_coat=active_coat,
                        imbue_elem_active=imbue_elem_active,
                        is_anom_combat=is_anom_combat,
                        acting_char_data=acting_char_data,
                        target_enemy=target_enemy,
                        base_ap_sum=_resolve_base_weapon_ap(off_meta),
                    )
                    fu_dmg = max(1, int(round(off_base_dmg * 0.65)))
                    if off_layered_packets:
                        off_layered_packets = [
                            (pe, max(0, int(round(pd * 0.65))), ps)
                            for pe, pd, ps in off_layered_packets
                        ]
                    off_shred_base = max(6, int(round(_base_wpn_shred * 0.65)))
                    _off_shred = 0
                    _off_attr = off_native_elem or _basic_info.get("attack_attribute", p_attr)
                    if is_anom_combat:
                        _off_shred, _off_attr = _pre_mark_anomalous_hit(target_enemy, off_shred_base, _off_attr)
                        if imbue_elem_active:
                            _off_shred_imb, _off_attr_imb = _pre_mark_anomalous_hit(
                                target_enemy, 8 if is_ordnance_coat else 6, imbue_elem_active
                            )
                            _off_shred += _off_shred_imb
                            if _off_attr_imb in {str(w).strip().lower() for w in (target_enemy.get("weaknesses") or ())}:
                                _off_attr = _off_attr_imb
                    pre_hp_fu = int(target_enemy.get("hp", 0) or 0)
                    pre_sub_fu = bool(target_enemy.get("is_subdued_ready"))
                    actual_fu_dmg = apply_damage_to_enemy(target_enemy, fu_dmg)
                    ctx["total_enemy_damage"] += actual_fu_dmg
                    off_in_dt, off_in_sub = resolve_weapon_hit_damage_channel(off_eff_meta, off_attack_type)
                    _record_hit_affinity_reveal(
                        target_enemy,
                        single_dtype=off_in_dt,
                        single_subtype=off_in_sub,
                        layered_packets=off_layered_packets,
                    )
                    rx_fu = _apply_layered_elemental_reactions(
                        target_enemy=target_enemy,
                        layered_packets=off_layered_packets,
                        single_dtype=off_in_dt,
                        single_subtype=off_in_sub,
                        actual_dmg=actual_fu_dmg,
                        target_attrs=enemy_attrs,
                        weather_applies_wet=bool(wx_wet_active_p and is_combat_target_wet(target_enemy, ctx)),
                        boss_telegraph_state=boss_telegraph_state,
                        combat_log=combat_log,
                        rng=_rng if isinstance(_rng, random.Random) else None,
                        apply_damage_to_enemy=apply_damage_to_enemy,
                        source_attrs=player_attrs,
                    )
                    off_rx_superseded = False
                    if rx_fu:
                        off_rx_superseded = bool(rx_fu.get("skip_signature_ailment"))
                        rx_fu_pct = float(rx_fu.get("bonus_stability_shred_pct", 0.0) or 0.0)
                        if is_anom_combat and rx_fu_pct > 0.0:
                            _off_shred = int(round(_off_shred * (1.0 + rx_fu_pct)))
                            if not target_enemy.get("is_breached") and int(target_enemy.get("max_stability", 0) or 0) > 0:
                                if int(target_enemy.get("stability", 100)) - _off_shred <= 0:
                                    target_enemy["_will_breach_this_hit"] = True
                        if rx_fu.get("bonus_damage_applied"):
                            ctx["total_enemy_damage"] += int(rx_fu.get("applied_bonus_damage", 0) or 0)
                    if actual_fu_dmg > 0:
                        _post_resolve_anomalous_hit(target_enemy, _off_shred, _off_attr)
                    _record_step_hit(ctx, acting_char_data, target_enemy, actual_fu_dmg, is_weapon_attack=True, pips_already_updated=is_anom_combat)
                    off_disp = off_meta.get("name") or offhand_weapon_item.get("name") or "Off-Hand"
                    combat_log.append(
                        f"⚔️ **{acting_char_name}** lands an **Off-Hand Follow-Up** with **{off_disp}** on **{target_enemy['name']}**: Dealt **{actual_fu_dmg} damage**!"
                    )
                    if (
                        not off_rx_superseded
                        and actual_fu_dmg > 0
                        and target_enemy.get("hp", 0) > 0
                        and isinstance(active_coat, dict)
                        and int(active_coat.get("rounds", 0) or 0) > 0
                        and active_coat.get("element")
                    ):
                        fu_coat_ch = float(active_coat.get("proc_chance", 0.0) or 0.0)
                        if fu_coat_ch > 0.0 and _rng.random() < fu_coat_ch:
                            fu_coat_canon = resolve_canonical_element(str(active_coat["element"]))
                            sig_fu_status = ELEMENT_SIGNATURE_AILMENTS.get(fu_coat_canon)
                            if sig_fu_status:
                                _apply_status_or_boss_surge(
                                    target_enemy,
                                    f"{sig_fu_status} [2 turns]",
                                    boss_telegraph_state,
                                    combat_log,
                                    source="weapon_coating_proc",
                                    source_attrs=player_attrs,
                                    use_try_inflict=True,
                                    target_attrs=enemy_attrs,
                                    rng=_rng if isinstance(_rng, random.Random) else None,
                                )
                    _maybe_apply_poise_shred_stagger(
                        is_anom_combat=is_anom_combat,
                        reaction_superseded=off_rx_superseded,
                        poise_stag_ch=poise_stag_ch,
                        actual_dmg=actual_fu_dmg,
                        target_enemy=target_enemy,
                        enemy_attrs=enemy_attrs,
                        boss_telegraph_state=boss_telegraph_state,
                        combat_log=combat_log,
                        acting_char_name=acting_char_name,
                        player_attrs=player_attrs,
                        rng=_rng,
                    )
                    was_nl_fu = bool(is_non_lethal_active or target_enemy.get("sparring") or acting_char_data.get("is_non_lethal"))
                    mercy_ov_fu = bool(
                        was_nl_fu
                        and (
                            actual_fu_dmg < fu_dmg
                            or (not pre_sub_fu and bool(target_enemy.get("is_subdued_ready")))
                            or (pre_hp_fu <= 1 and actual_fu_dmg == 0)
                        )
                    )
                    off_band_fu = resolve_attack_range_band(None, off_meta, off_attack_type)
                    if ls_rate_m > 0.0 and off_band_fu in ("melee", "reach") and actual_fu_dmg > 0 and not mercy_ov_fu:
                        ls_heal_fu = int(round(actual_fu_dmg * ls_rate_m))
                        if ls_heal_fu > 0:
                            old_hp_fu = int(acting_char_data.get("hp", 0) or 0)
                            acting_char_data["hp"] = min(eff_max_hp, old_hp_fu + ls_heal_fu)
                            gained_fu = acting_char_data["hp"] - old_hp_fu
                            if gained_fu > 0:
                                player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_fu
                                combat_log.append(f"🩸 **{acting_char_name}** drained **+{gained_fu} HP** via Lifesteal!")
                    # Off-Hand Follow-Up rolls bleed_chance; mp_on_hit stays strictly once per weapon attack step
                    _run_on_hit_buildcraft(target_enemy, actual_fu_dmg, allow_mp_on_hit=False)
                    _check_and_grant_kill_rewards(target_enemy, pre_hp_fu)
                elif (
                    player_attrs.get("combat_stance") == "finesse_1h"
                    and weapon_item is not None
                    and target_enemy.get("hp", 0) > 0
                    and fu_chance > 0.0
                    and _rng.random() < fu_chance
                ):
                    _, _, nim_base_dmg, nim_layered_packets = _compute_layered_weapon_tactical_damage(
                        attacker_attrs=atk_attrs_for_calc,
                        defender_attrs=enemy_attrs,
                        weapon_meta=eff_weapon_meta,
                        armor_meta=enemy_armor,
                        tier="success",
                        attacker_level=acting_char_data.get("level", 1),
                        defender_max_hp=target_enemy.get("max_hp", 100),
                        attack_type=attack_type,
                        stance=action_stance,
                        seasonal_combat_mods=seasonal_cmods,
                        target_is_wet=is_combat_target_wet(target_enemy, ctx),
                        target_hp=target_enemy.get("hp"),
                        native_elem=native_w_elem,
                        active_coat=active_coat,
                        imbue_elem_active=imbue_elem_active,
                        is_anom_combat=is_anom_combat,
                        acting_char_data=acting_char_data,
                        target_enemy=target_enemy,
                        base_ap_sum=base_w_ap + profile_ap_bonus,
                    )
                    nim_dmg = max(1, int(round(nim_base_dmg * 0.50)))
                    if nim_layered_packets:
                        nim_layered_packets = [
                            (pe, max(0, int(round(pd * 0.50))), ps)
                            for pe, pd, ps in nim_layered_packets
                        ]
                    nim_shred_base = max(4, int(round(_base_wpn_shred * 0.50)))
                    _nim_shred = 0
                    _nim_attr = native_w_elem or _basic_info.get("attack_attribute", p_attr)
                    if is_anom_combat:
                        _nim_shred, _nim_attr = _pre_mark_anomalous_hit(target_enemy, nim_shred_base, _nim_attr)
                    pre_hp_nim = int(target_enemy.get("hp", 0) or 0)
                    actual_nim_dmg = apply_damage_to_enemy(target_enemy, nim_dmg)
                    ctx["total_enemy_damage"] += actual_nim_dmg
                    nim_in_dt, nim_in_sub = resolve_weapon_hit_damage_channel(eff_weapon_meta, attack_type)
                    rx_nim = _apply_layered_elemental_reactions(
                        target_enemy=target_enemy,
                        layered_packets=nim_layered_packets,
                        single_dtype=nim_in_dt,
                        single_subtype=nim_in_sub,
                        actual_dmg=actual_nim_dmg,
                        target_attrs=enemy_attrs,
                        weather_applies_wet=bool(wx_wet_active_p and is_combat_target_wet(target_enemy, ctx)),
                        boss_telegraph_state=boss_telegraph_state,
                        combat_log=combat_log,
                        rng=_rng if isinstance(_rng, random.Random) else None,
                        apply_damage_to_enemy=apply_damage_to_enemy,
                        source_attrs=player_attrs,
                    )
                    if rx_nim and rx_nim.get("bonus_damage_applied"):
                        ctx["total_enemy_damage"] += int(rx_nim.get("applied_bonus_damage", 0) or 0)
                    if actual_nim_dmg > 0:
                        _post_resolve_anomalous_hit(target_enemy, _nim_shred, _nim_attr)
                    _record_step_hit(ctx, acting_char_data, target_enemy, actual_nim_dmg, is_weapon_attack=True, pips_already_updated=is_anom_combat)
                    combat_log.append(
                        f"⚡ **Nimble Follow-up!** **{acting_char_name}** followed through swiftly on **{target_enemy['name']}** for **{actual_nim_dmg} damage**!"
                    )
                    _run_on_hit_buildcraft(target_enemy, actual_nim_dmg, allow_mp_on_hit=False)
                    _check_and_grant_kill_rewards(target_enemy, pre_hp_nim)
            else:
                if tactical_res.get("flanking_backstab") or is_vanished:
                    acting_char_data["status_effects"] = [
                        s for s in acting_char_data.get("status_effects", [])
                        if "hidden in shadows" not in normalize_status_effect(s)["name"].lower()
                    ]
                    ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data["status_effects"])
                    ctx.setdefault("player_status_replace_names", set()).add(acting_char_name)
                    if isinstance(session, dict):
                        set_actor_combat_vanished(session, False, user_id=acting_user_id)
                if tactical_res.get("ambush_strike") or player_attrs.get("is_ambush"):
                    if isinstance(session, dict):
                        set_actor_combat_vanished(session, False, user_id=acting_user_id, also_set_hidden=False)
                combat_log.append(f"⚔️ **{acting_char_name}** attacked **{target_enemy['name']}**: Attack failed / deflected.")

            if tactical_res.get("stagger_inflicted"):
                apply_status_effect(acting_char_data, "Staggered [1 turn]", source="counter")
                combat_log.append(f"🛡️ **{target_enemy['name']}**'s heavy tank armor countered the blow! **{acting_char_name}** is Staggered!")

        if not reaction_superseded_ailment and is_anom_combat and ctx["turn_hit_landed"] and target_enemy and target_enemy.get("hp", 0) > 0:
            for db_proc in (anom_passives.get("on_hit_debuffs") or []):
                if isinstance(db_proc, dict) and db_proc.get("status") and _rng.random() < float(db_proc.get("chance", 0.20)):
                    try_inflict_status(target_enemy, enemy_attrs, f"{db_proc['status']} [2 turns]", combat_log, source_attrs=player_attrs)

        sig_on_hit_debuffs = (player_attrs.get("signature_passives") or {}).get("on_hit_debuffs") or []
        weapon_mod_on_hit_debuffs = player_attrs.get("weapon_mod_on_hit_debuffs") or []
        step_weapon_hit_landed = any(
            isinstance(h, dict)
            and h.get("attacker") is acting_char_data
            and h.get("target") is target_enemy
            and (h.get("result") or {}).get("hit")
            and (h.get("result") or {}).get("is_weapon_attack")
            for h in (ctx.get("_step_hits") or ())[step_hits_start:]
        )
        if not reaction_superseded_ailment and (sig_on_hit_debuffs or weapon_mod_on_hit_debuffs) and step_weapon_hit_landed and target_enemy and target_enemy.get("hp", 0) > 0:
            sig_rng = _rng if isinstance(_rng, random.Random) else None
            for db_proc in sig_on_hit_debuffs:
                if isinstance(db_proc, dict) and db_proc.get("status") and _rng.random() < float(db_proc.get("chance", 0.20) or 0.0):
                    dur = max(1, int(db_proc.get("duration", 2) or 2))
                    dur_unit = "turn" if dur == 1 else "turns"
                    try_inflict_status(
                        target_enemy,
                        enemy_attrs,
                        f"{db_proc['status']} [{dur} {dur_unit}]",
                        combat_log,
                        rng=sig_rng,
                        source_attrs=player_attrs,
                    )
            for db_proc in weapon_mod_on_hit_debuffs:
                if isinstance(db_proc, dict) and db_proc.get("status") and _rng.random() < float(db_proc.get("chance", 0.20) or 0.0):
                    dur = max(1, int(db_proc.get("duration", 2) or 2))
                    dur_unit = "turn" if dur == 1 else "turns"
                    apply_status_with_boss_surge(
                        target_enemy,
                        enemy_attrs,
                        f"{db_proc['status']} [{dur} {dur_unit}]",
                        boss_telegraph_state,
                        combat_log,
                        use_try_inflict=True,
                        source="weapon_mod",
                        rng=sig_rng,
                        source_attrs=player_attrs,
                    )

        # Tier-scaled weapon coating / blade_venom bonus elemental/venom status proc on weapon hits (T3: 0%, T2: 25%, T1: 45%)
        if not reaction_superseded_ailment and step_weapon_hit_landed and target_enemy and target_enemy.get("hp", 0) > 0:
            coat_for_proc = hydrate_weapon_coating(acting_char_data)
            if isinstance(coat_for_proc, dict) and int(coat_for_proc.get("rounds", 0) or 0) > 0 and coat_for_proc.get("element"):
                coat_proc_ch = float(coat_for_proc.get("proc_chance", 0.0) or 0.0)
                if coat_proc_ch > 0.0 and _rng.random() < coat_proc_ch:
                    coat_canon_elem = resolve_canonical_element(str(coat_for_proc["element"]))
                    sig_coat_status = ELEMENT_SIGNATURE_AILMENTS.get(coat_canon_elem)
                    if sig_coat_status:
                        coat_rng = _rng if isinstance(_rng, random.Random) else None
                        apply_status_with_boss_surge(
                            target_enemy,
                            enemy_attrs,
                            f"{sig_coat_status} [2 turns]",
                            boss_telegraph_state,
                            combat_log,
                            use_try_inflict=True,
                            source="weapon_coating_proc",
                            rng=coat_rng,
                            source_attrs=player_attrs,
                        )

        if not _is_offensive_blocked_by_restraint and not _is_break_free_action and not _item_action_rejected:
            _sp_for_noise = None
            if action.get("spell_id"):
                from mechanics.magic.spells import get_spell as _get_sp_noise
                _sp_for_noise = _get_sp_noise(str(action["spell_id"]))
            _scen_noise = str((session or {}).get("scenario") or acting_char_data.get("scenario") or "fantasy") if isinstance(session, Mapping) else str(acting_char_data.get("scenario") or "fantasy")
            _cm_noise = str(action.get("cast_mode") or "standard").strip().lower()
            _is_discreet_ahs_cast = bool(
                is_anom_combat
                and _is_spell_action_chk
                and scenario_data.is_anomalous_high_school_scenario(_scen_noise)
                and _cm_noise in ("snap", "quick_pulse", "quick", "standard")
            )
            _is_discreet_item = (stat_name == "ITEM" and _item_arch_for_noise in _DISCREET_ITEM_ARCHETYPES)
            _act_noise = 0 if (_is_discreet_ahs_cast or _is_discreet_item) else (
                50 if (stat_name == "ITEM" and _item_was_loud_throwable) else classify_combat_action_noise(
                    action,
                    weapon_meta=None if stat_name == "ITEM" else player_weapon,
                    spell=_sp_for_noise,
                    combat_log=combat_log,
                )
            )
            if _act_noise >= LOUD_COMBAT_NOISE_THRESHOLD:
                ctx["round_max_noise"] = max(int(ctx.get("round_max_noise", 0) or 0), _act_noise)
                if isinstance(session, dict):
                    _sb_st = session.setdefault("_spatial_bridge_state", {})
                    if isinstance(_sb_st, dict):
                        _sb_st["max_noise_level"] = max(int(_sb_st.get("max_noise_level", 0) or 0), _act_noise)
                _alert_res = apply_combat_acoustic_alert(
                    session,
                    _act_noise,
                    location_node_id=str(session.get("current_node_id") or "") if isinstance(session, dict) else "",
                    persist_db=False,
                )
                if _alert_res is not None:
                    ctx["_combat_acoustic_dirty"] = True
                    if isinstance(session, dict) and isinstance(session.get("stealth_state"), dict):
                        ctx["_combat_stealth_state"] = dict(session["stealth_state"])
                    _record_spatial_impact(
                        combat_ctx if isinstance(combat_ctx, CombatContext) else None,
                        session,
                        impact_id="acoustic_alert",
                        label_key="combat.impact.acoustic_alert",
                        fallback_key="impact.acoustic_alert",
                        extra_fields={"noise": _alert_res["noise"]},
                    )

    if is_anom_combat and isinstance(session, dict):
        pips_map[uid_pip_key] = update_encounter_pips(
            pips_map.get(uid_pip_key, 0),
            hit_landed=ctx["turn_hit_landed"],
            triggered_break_this_turn=ctx["turn_triggered_break"],
            cast_ultimate=ctx["turn_cast_ultimate"],
            extra_break_pips=ctx["turn_extra_pips"],
        )
        session["player_resonance_pips"] = pips_map

    step_result: Dict[str, Any] = {
        "actor": acting_char_name,
        "tier": tier if target_enemy else "none",
        "hit": bool(ctx.get("turn_hit_landed")) if is_anom_combat else bool(target_enemy and tier in ("success", "crit_success")),
        "fled_battle": bool(ctx.get("fled_battle")),
        "target": target_enemy.get("name") if isinstance(target_enemy, dict) else None,
    }

    if not is_primary_player:
        for k in (
            "acting_char_data", "acting_char_name", "acting_user_id", "player_luk_val",
            "action", "player_weapon", "player_armor", "player_attrs", "anom_passives",
            "weapon_item", "c_type", "is_vanished", "p_attr", "p_arch", "p_med",
            "pips_map", "uid_pip_key", "turn_hit_landed", "turn_triggered_break",
            "turn_extra_pips", "turn_cast_ultimate",
        ):
            if k in saved_primary_ctx:
                ctx[k] = saved_primary_ctx[k]
            else:
                ctx.pop(k, None)

    return step_result


def _is_heavy_or_unarmed_attack(
    action: Mapping[str, Any],
    player_attrs: Mapping[str, Any],
    weapon_item: Optional[Mapping[str, Any]],
    player_weapon: Mapping[str, Any],
    action_stance: Optional[str] = None,
) -> tuple[bool, bool]:
    """Return `(is_heavy, is_unarmed)` for STR 7/10/11 breakpoints across attacks and called shots."""
    stance_eff = str(action_stance or action.get("stance") or "").strip().lower()
    combat_stance = str(player_attrs.get("combat_stance") or "").strip().lower()
    handedness = str(player_weapon.get("handedness") or "").strip().lower()
    mass_val = str(player_weapon.get("mass") or "").strip().lower()
    is_heavy = bool(
        action.get("intent_code") == "heavy"
        or action.get("action_category") == "heavy"
        or stance_eff in ("2h", "versatile_2h", "two_handed")
        or combat_stance in ("two_handed", "versatile_2h")
        or handedness in ("2h", "two-handed", "two_handed")
        or mass_val == "heavy"
        or "heavy" in str(action.get("label") or "").lower()
    )
    w_arch = str(player_weapon.get("archetype") or "").strip().lower()
    is_unarmed = bool(
        weapon_item is None
        or w_arch in ("unarmed", "fists", "cloth_wraps", "brass_knuckles", "fist", "fist_weapon")
    )
    return is_heavy, is_unarmed


def resolve_player_combat_phase(ctx: Dict[str, Any]) -> None:
    """Compatibility wrapper: executes Phase 1 primary player action + extra synchronized actions."""
    actions = ctx.get("actions") or []
    primary_action = actions[0] if actions else None
    resolve_player_step(ctx, ctx.get("acting_char_data"), primary_action)
    resolve_extra_player_actions(ctx)
