"""mechanics/combat/player_spells.py

Extracted Phase 1 spell resolution handler for Player turns: resolves
Awakened Resonance basic strikes, SPELL_REGISTRY spells, Pact overdraws,
AoE/Chain/Single targeting, all 11 metamagic runes, dynamic Cast Modes,
Catalyst Resonance, support/curses/summons/threat, and Stagger Surge /
Overcast interruption against telegraphing bosses.
"""
from __future__ import annotations

import json
import random
from typing import Any, Callable, Dict, List, Mapping, Optional, Set, Tuple

from content import scenario_data
from mechanics.combat.attributes import calculate_combat_attributes
from mechanics.combat.awakened_resonance import (
    compute_attribute_matchup_modifiers,
    compute_awakened_spell_power,
    evaluate_tier_passives,
)
from mechanics.combat.enemies import get_enemy_armor_profile
from mechanics.magic.spells import (
    CAST_MODES,
    SUMMON_TEMPLATES,
    calculate_spell_damage,
    canonicalize_spell_id,
    compute_effective_spell_mp_cost,
    get_spell,
    resolve_spell_system_mode,
)
from mechanics.magic.spells.awakened_kits import (
    ATTRIBUTE_META,
    get_awakened_basic_strike,
    normalize_anomalous_attribute,
)
from mechanics.magic.spells.spirit_court_perks import is_spirit_court_summon_spell_active
from mechanics.stealth import set_actor_combat_vanished
from mechanics.system.elements import resolve_canonical_element

from .bridge import CombatContext
from .bridges.spatial_bridge import (
    apply_combat_acoustic_alert,
    compute_effective_cover_modifiers,
)
from .bridges.world_bridge import is_tactical_intel_round_one
from .buildcraft_hooks import (
    BUILDCRAFT_CAPS,
    compute_crit_damage_mult,
    compute_execute_mult,
    resolve_on_kill_buildcraft_rewards,
)
from .formulas import (
    apply_elemental_reaction_on_hit,
    get_elemental_multiplier,
    get_seasonal_weather_damage_mult,
    hydrate_enemy_dt_attrs,
    is_combat_target_wet,
    matches_damage_type,
    try_inflict_status,
)
from .status_effects import (
    CLEANSEABLE_NEGATIVE_SOCIAL_NAMES,
    HARD_CC_NAMES,
    apply_status_effect,
    get_status_spell_mp_cost_delta,
    get_status_stat_modifiers,
    hydrate_weapon_coating,
    is_weapon_coating_status,
    lookup_status_registry_entry,
    normalize_status_effect,
)
from .targeting import apply_boss_cc_stagger_surge, update_threat_on_action

_NON_CORPOREAL_ZERO_CHANNELS: frozenset[str] = frozenset({
    "physical",
    "ballistic",
    "ranged",
    "slash",
    "slashing",
    "hack",
    "thrust",
    "pierce",
    "piercing",
    "stabbing",
    "blunt",
    "bludgeoning",
    "strike",
    "crush",
    "crushing",
    "slam",
})

_NEGATIVE_STATUS_TOKENS: Tuple[str, ...] = (
    "bleed",
    "poison",
    "burn",
    "ignite",
    "stun",
    "weak",
    "blind",
    "chill",
    "frost",
    "froz",
    "curse",
    "disrupt",
    "slow",
    "expos",
    "crippl",
    "shaken",
    "disorient",
    "confus",
    "corrod",
    "demoraliz",
    "stagger",
    "paralyz",
    "swarm",
    "enfeebl",
    "petrif",
    "prone",
    "incapacitat",
    "asleep",
    "sleep",
    "fatigue",
    "burnout",
    "sickness",
)


def _is_physical_spell_channel(dmg_type: str) -> bool:
    low = str(dmg_type or "").strip().lower()
    if low in _NON_CORPOREAL_ZERO_CHANNELS:
        return True
    return resolve_canonical_element(low) in ("physical", "ballistic")


def _is_negative_status(eff: Any) -> bool:
    inst = normalize_status_effect(eff)
    nm = inst["name"].strip().lower()
    if nm in CLEANSEABLE_NEGATIVE_SOCIAL_NAMES:
        return True
    reg = lookup_status_registry_entry(nm)
    if reg is not None:
        return str(reg.get("category") or "") in ("debuff", "dot", "cc")
    cat = str(inst.get("category") or "").strip().lower()
    if cat in ("buff", "stance"):
        return False
    if cat in ("debuff", "dot", "cc"):
        return True
    return any(tok in nm for tok in _NEGATIVE_STATUS_TOKENS)


def _strip_negative_statuses(actor: Dict[str, Any], *, all_negative: bool = False) -> List[str]:
    """Strip 1 (or all) negative status effects from `actor`, never popping buffs."""
    effects = actor.get("status_effects")
    if not isinstance(effects, list) or not effects:
        return []
    removed: List[str] = []
    kept: List[Any] = []
    for eff in effects:
        if (all_negative or not removed) and _is_negative_status(eff):
            removed.append(normalize_status_effect(eff)["name"])
            continue
        kept.append(eff)
    if removed:
        actor["status_effects"] = kept
    return removed


def _is_cursed_or_undead_foe(target: Mapping[str, Any]) -> bool:
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    if bool(target.get("is_ethereal")) or is_incorporeal_combatant(target):
        return True
    parts = [str(t).lower() for t in (list(target.get("tags") or ()) + list(target.get("categories") or ()))]
    parts.append(str(target.get("essence") or "").lower())
    parts.append(str(target.get("anomaly_type") or "").lower())
    corpus = " ".join(parts)
    return any(tok in corpus for tok in ("cursed", "corrupt", "undead", "ethereal", "spirit", "phantom", "demon", "fiend", "aberration"))


def _is_debuffed_foe(target: Mapping[str, Any]) -> bool:
    if bool(target.get("is_breached")):
        return True
    return any(_is_negative_status(e) for e in (target.get("status_effects") or ()))


def _foe_has_status_token(target: Optional[Mapping[str, Any]], token: str) -> bool:
    if not isinstance(target, Mapping):
        return False
    tok = token.strip().lower()
    return any(tok in normalize_status_effect(e)["name"].strip().lower() for e in (target.get("status_effects") or ()))


def _collect_party_buff_targets(
    acting_char_data: Dict[str, Any],
    living_allies: List[Dict[str, Any]],
    active_constructs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    seen_ids: set[int] = set()
    out: List[Dict[str, Any]] = []
    for cand in [acting_char_data, *living_allies, *active_constructs]:
        if not isinstance(cand, dict) or int(cand.get("hp", 0) or 0) <= 0:
            continue
        if id(cand) in seen_ids:
            continue
        if cand.get("is_summon") and not (cand.get("is_autonomous_construct") or cand.get("spirit_court")):
            continue
        seen_ids.add(id(cand))
        out.append(cand)
    return out or [acting_char_data]


def _clear_telegraphed_overcast(
    enemy_obj: Dict[str, Any],
    *,
    reason: str = "",
    combat_log: Optional[List[str]] = None,
) -> bool:
    """Cancel an Elite/Boss caster's telegraphed Overcast cleanly on Disrupted/Break/Hard CC."""
    has_overcast = bool(enemy_obj.get("telegraphed_overcast"))
    tel_sk = enemy_obj.get("telegraphed_skill")
    is_sk_overcast = bool(
        isinstance(tel_sk, Mapping)
        and (tel_sk.get("is_overcast") or tel_sk.get("cast_mode") == "overcast")
    )
    if not (has_overcast or is_sk_overcast):
        return False
    ov = enemy_obj.get("telegraphed_overcast") if isinstance(enemy_obj.get("telegraphed_overcast"), Mapping) else {}
    sk_name = str(
        (ov.get("skill_name") if isinstance(ov, Mapping) else None)
        or (tel_sk.get("skill_name") if isinstance(tel_sk, Mapping) else None)
        or "Overcast Spell"
    )
    enemy_obj["telegraphed_overcast"] = None
    if is_sk_overcast:
        enemy_obj["telegraphed_skill"] = None
        enemy_obj["stagger_pct"] = 0
    if str(enemy_obj.get("intent_code") or "").strip().lower() == "heavy":
        enemy_obj["intent_code"] = "magic"
    if combat_log is not None:
        why = f" ({reason})" if reason else ""
        combat_log.append(
            f"⚡ **{enemy_obj.get('name', 'Caster')}**'s telegraphed **Overcast ({sk_name})** was interrupted{why}!"
        )
    return True


def _normalize_cast_mode_key(
    raw_mode: Any,
    spell: Mapping[str, Any],
    *,
    is_basic_action: bool = False,
    is_awk_basic: bool = False,
) -> str:
    if is_basic_action or is_awk_basic or bool(spell.get("is_basic_strike")):
        return "standard"
    if bool(spell.get("is_ultimate")) and int(spell.get("pip_cost", 0) or 0) > 0:
        return "standard"
    if bool(spell.get("is_pact_skill")):
        return "standard"
    sp_id = canonicalize_spell_id(str(spell.get("id") or "").strip())
    if str(spell.get("cast_mode_locked") or "").strip().lower() == "standard" or sp_id in (
        "clarity_t3_st",
        "mana_tide_t2_st",
    ):
        return "standard"
    mode = str(raw_mode or "standard").strip().lower()
    if mode in ("quick_pulse", "quick"):
        return "snap"
    if mode in ("overdrive",):
        return "overcast"
    return mode if mode in CAST_MODES else "standard"


def _collect_spell_runes(spell: Mapping[str, Any], skill_progress: Optional[Mapping[str, Any]]) -> Set[str]:
    if isinstance(skill_progress, Mapping):
        inscribed = skill_progress.get("inscribed_spell_runes")
        if isinstance(inscribed, Mapping):
            raw_id = str(spell.get("id") or "").strip()
            canon_id = canonicalize_spell_id(raw_id)
            for key in (canon_id, raw_id):
                if key and key in inscribed and isinstance(inscribed.get(key), (list, tuple, set)):
                    return {
                        str(r or "").strip().lower()
                        for r in inscribed[key]
                        if str(r or "").strip()
                    }
    return {
        str(x or "").strip().lower()
        for x in (list(spell.get("affixes") or ()) + list(spell.get("runes") or ()))
        if str(x or "").strip()
    }


def _build_enemy_attrs(m: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    from mechanics.enemies.taxonomy import is_incorporeal_combatant

    m_arch = m.get("archetype", "Brute")
    m_armor = dict(m.get("armor_profile") or get_enemy_armor_profile(m_arch))
    m_attrs = calculate_combat_attributes(m, actor_role="enemy")
    hydrate_enemy_dt_attrs(m_attrs, m_armor)
    m_attrs.update({
        "weaknesses": list(m.get("weaknesses") or ()),
        "resistances": list(m.get("resistances") or ()),
        "immunities": list(m.get("immunities") or ()),
        "physicality": "non_corporeal" if is_incorporeal_combatant(m) else "corporeal",
    })
    if isinstance(m.get("status_res"), Mapping):
        m_attrs["status_res"] = dict(m["status_res"])
    if isinstance(m.get("tags"), (list, tuple, set)):
        m_attrs["tags"] = list(m["tags"])
    return m_armor, m_attrs


def _format_scaled_status_tag(
    base_name: str,
    *,
    dur: int,
    stat_target: str = "",
    pct_val: int = 0,
    dot_dmg: int = 0,
    init_penalty: int = 0,
) -> str:
    dur_i = max(1, int(dur or 1))
    dur_u = "turn" if dur_i == 1 else "turns"
    nm_low = str(base_name or "").strip().lower()
    st = str(stat_target or "").strip().upper()
    parts: List[str] = [str(base_name).strip()]
    if dot_dmg > 0:
        parts.append(f"[{int(dot_dmg)} DOT]")
    if pct_val != 0:
        sign = "+" if pct_val > 0 else "-"
        mag = abs(int(pct_val))
        if st == "AGI" or nm_low in ("haste", "slowed"):
            parts.append(f"[{sign}{mag} EVA]")
            parts.append(f"[{sign}{mag} INIT]")
        elif st == "EVA":
            parts.append(f"[{sign}{mag} EVA]")
        elif st == "ACC" or nm_low in ("blinded", "weakpoint analyzed"):
            parts.append(f"[{sign}{mag} ACC]")
        elif st in ("ATK", "MATK", "DEF", "MDEF", "DMG"):
            parts.append(f"[{sign}{mag}% {st}]")
        else:
            parts.append(f"[{sign}{mag}% {st or 'ATK'}]")
    if init_penalty != 0 and st != "AGI":
        parts.append(f"[{int(init_penalty)} INIT]")
    parts.append(f"[{dur_i} {dur_u}]")
    return " ".join(parts)


def compute_hybrid_spell_heal(
    spell: Dict[str, Any],
    target_max_hp: int,
    caster_matk: float,
) -> int:
    """Compute hybrid flat + target_max_hp + caster_matk spell healing.

    Note SPELL_REGISTRY uses tier 3=Basic (floor 25), tier 2=Advanced (floor 65),
    tier 1=Master (floor 150).
    """
    raw_floor = int(spell.get("heal_amount") or 0)
    tier_raw = spell.get("tier")
    try:
        tier_num = int(tier_raw) if tier_raw is not None else 0
    except (TypeError, ValueError):
        tier_num = 0
    if tier_num == 1 or raw_floor >= 100:
        floor_hp, hp_pct, matk_mult = max(150, raw_floor), 0.50, 1.5
    elif tier_num == 2 or raw_floor >= 50:
        floor_hp, hp_pct, matk_mult = max(65, raw_floor), 0.30, 1.0
    else:
        floor_hp, hp_pct, matk_mult = max(25, raw_floor), 0.15, 0.6
    scaled = int(round(hp_pct * max(0, int(target_max_hp or 0)) + matk_mult * max(0.0, float(caster_matk or 0.0))))
    return max(floor_hp, scaled)


def _record_spell_hit_affinity_reveal(target_enemy: Dict[str, Any], dmg_type: Any) -> None:
    """Reveal matched canonical weaknesses/resistances/immunities when a spell hits `target_enemy`."""
    if not isinstance(target_enemy, dict):
        return
    raw_dt = str(dmg_type or "").strip().lower()
    if not raw_dt:
        return
    canon_dt = resolve_canonical_element(raw_dt)
    probes = list(dict.fromkeys([p for p in (canon_dt, raw_dt) if p]))
    for src_key, dst_key in (
        ("weaknesses", "revealed_weaknesses"),
        ("resistances", "revealed_resistances"),
        ("immunities", "revealed_immunities"),
    ):
        raw_vals = target_enemy.get(src_key) or ()
        known = {resolve_canonical_element(str(x)) for x in raw_vals if x}
        known_raw = {str(x).strip().lower() for x in raw_vals if x}
        matched = [p for p in probes if p in known or p in known_raw]
        if matched:
            existing = list(target_enemy.get(dst_key) or ())
            # Preserve canonical element probe when present.
            reveal_tok = canon_dt if canon_dt in matched else matched[0]
            target_enemy[dst_key] = list(dict.fromkeys([*existing, reveal_tok]))
    raw_hid_w = str(target_enemy.get("hidden_weakness") or "").strip()
    if raw_hid_w and raw_hid_w != "?":
        hid_canon = resolve_canonical_element(raw_hid_w)
        if hid_canon in probes or raw_hid_w.lower() in probes:
            existing_w = list(target_enemy.get("revealed_weaknesses") or ())
            rev_hid = hid_canon if hid_canon in probes else raw_hid_w.lower()
            target_enemy["revealed_weaknesses"] = list(dict.fromkeys([*existing_w, rev_hid]))
            target_enemy["hidden_weakness_revealed"] = True


def _is_raw_spell_weakness_hit(
    damage_type: str,
    raw_elem_mult: float,
    defender_attrs: Dict[str, Any],
) -> bool:
    if matches_damage_type(defender_attrs.get("immunities", []), damage_type):
        return False
    return bool(raw_elem_mult > 1.0 or matches_damage_type(defender_attrs.get("weaknesses", []), damage_type))


def apply_status_with_boss_surge(
    enemy_obj: Dict[str, Any],
    enemy_attrs: Optional[Dict[str, Any]],
    status_tag: str,
    boss_telegraph_state: Dict[str, Any],
    combat_log: list[str],
    use_try_inflict: bool = True,
    source: str = "player_spell",
    rng: Optional[random.Random] = None,
    source_attrs: Optional[Mapping[str, Any]] = None,
) -> bool:
    """Apply status to enemy; intercepts standard boss physical windups into Stagger Surge,
    while Disrupted / Hard CC cleanly cancels Elite/Boss Caster telegraphed Overcast.
    """
    norm_name = normalize_status_effect(status_tag)["name"].strip().lower()
    has_overcast_tel = bool(
        enemy_obj.get("telegraphed_overcast")
        or (
            isinstance(enemy_obj.get("telegraphed_skill"), Mapping)
            and (
                enemy_obj["telegraphed_skill"].get("is_overcast")
                or enemy_obj["telegraphed_skill"].get("cast_mode") == "overcast"
            )
        )
    )
    if has_overcast_tel and (norm_name == "disrupted" or norm_name in HARD_CC_NAMES):
        applied_ov = (
            bool(try_inflict_status(enemy_obj, enemy_attrs or {}, status_tag, combat_log, rng=rng, source=source, source_attrs=source_attrs))
            if use_try_inflict
            else bool(apply_status_effect(enemy_obj, status_tag, source=source, rng=rng, source_attrs=source_attrs))
        )
        if applied_ov:
            _clear_telegraphed_overcast(enemy_obj, reason=norm_name.title(), combat_log=combat_log)
        return applied_ov

    if (
        enemy_obj.get("telegraphed_skill")
        and norm_name in HARD_CC_NAMES
        and norm_name != "staggered"
        and apply_boss_cc_stagger_surge(
            enemy_obj,
            status_tag,
            boss_telegraph_state,
            combat_log=combat_log,
        )
    ):
        return False
    if use_try_inflict:
        return bool(try_inflict_status(enemy_obj, enemy_attrs or {}, status_tag, combat_log, rng=rng, source=source, source_attrs=source_attrs))
    return bool(apply_status_effect(enemy_obj, status_tag, source=source, rng=rng, source_attrs=source_attrs))


def resolve_player_spell_action(
    ctx: Dict[str, Any],
    tier: str,
    target_enemy: Dict[str, Any],
    enemy_attrs: Dict[str, Any],
    enemy_armor: Dict[str, Any],
    pre_mark_fn: Callable[[Dict[str, Any], int, str], Tuple[int, str]],
    post_resolve_fn: Callable[[Dict[str, Any], int, str], None],
) -> None:
    """Resolves a player spell or innate awakened attack during Phase 1."""
    action = ctx["action"]
    acting_char_data = ctx["acting_char_data"]
    acting_char_name = ctx["acting_char_name"]
    acting_user_id = ctx["acting_user_id"]
    session = ctx["session"]
    enemies = ctx["enemies"]
    living_allies = ctx["living_allies"]
    current_npcs = ctx["current_npcs"]
    active_constructs = ctx["active_constructs"]
    combat_log = ctx["combat_log"]
    player_attrs = ctx["player_attrs"]
    weapon_item = ctx["weapon_item"]
    is_anom_combat = ctx["is_anom_combat"]
    is_vanished = ctx["is_vanished"]
    p_attr = ctx["p_attr"]
    p_med = ctx["p_med"]
    boss_telegraph_state = ctx["boss_telegraph_state"]
    threat_matrix = ctx["threat_matrix"]
    sticky_taunts = ctx["sticky_taunts"]
    player_mp_change_by_name = ctx["player_mp_change_by_name"]
    player_heal_by_name = ctx["player_heal_by_name"]
    apply_damage_to_enemy = ctx["apply_damage_to_enemy"]
    register_kill = ctx["register_kill"]
    ensure_construct_fn = ctx.get("ensure_autonomous_construct")
    is_non_lethal_active = bool(ctx.get("is_non_lethal_active", False))
    _eff_caps_early = (ctx.get("effective_caps_by_name") or {}).get(acting_char_name)
    _eff_max_hp = int(_eff_caps_early[0]) if _eff_caps_early is not None else max(1, int(player_attrs.get("effective_max_hp") or acting_char_data.get("max_hp", 100) or 100))
    _eff_max_mp = int(_eff_caps_early[1]) if _eff_caps_early is not None else max(0, int(player_attrs.get("effective_max_mp") if player_attrs.get("effective_max_mp") is not None else acting_char_data.get("max_mp", 50)))
    _rewarded_kill_ids: set[int] = set()
    caster_level = max(1, int(acting_char_data.get("level", 1) or 1))

    scen_sp = (
        str(session.get("scenario") or acting_char_data.get("scenario") or "fantasy")
        if isinstance(session, Mapping)
        else str(acting_char_data.get("scenario") or "fantasy")
    )
    spell_sys_mode = resolve_spell_system_mode(scen_sp)
    t_passives = (
        evaluate_tier_passives(
            acting_char_data,
            int(acting_char_data.get("tier") or acting_char_data.get("level") or 1),
        )
        if is_anom_combat
        else {"modifiers": {}}
    )
    t_mods: Dict[str, Any] = dict(t_passives.get("modifiers") or {}) if is_anom_combat else {}
    shield_mult = float(t_mods.get("shield_strength_mult", 1.0) or 1.0)

    def _check_spell_kill_rewards(m_obj: Dict[str, Any], pre_hp_val: int) -> None:
        if (
            pre_hp_val > 0
            and int(m_obj.get("hp", 0) or 0) <= 0
            and id(m_obj) not in _rewarded_kill_ids
            and not m_obj.get("sparring")
            and not is_non_lethal_active
            and not m_obj.get("is_subdued")
        ):
            _rewarded_kill_ids.add(id(m_obj))
            rewards = resolve_on_kill_buildcraft_rewards(
                acting_char_data,
                player_attrs,
                eff_max_hp=_eff_max_hp,
                eff_max_mp=_eff_max_mp,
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
                combat_log.append(f"✨ **{acting_char_name}** recovered **{', '.join(r_parts)}** on defeating **{m_obj['name']}**!")

    raw_sp_prog = acting_char_data.get("skill_progress") if isinstance(acting_char_data, dict) else None
    if isinstance(raw_sp_prog, str):
        try:
            raw_sp_prog = json.loads(raw_sp_prog)
        except Exception:
            raw_sp_prog = {}
    sp_prog_dict = raw_sp_prog if isinstance(raw_sp_prog, dict) else {}

    spell_id = action.get("spell_id")
    canon_spell_id = canonicalize_spell_id(str(spell_id or "").strip()) if spell_id else ""
    is_awk_basic = bool(is_anom_combat and (action.get("is_basic_strike") or str(spell_id or "").startswith("awk_basic_")))
    if is_awk_basic:
        spell = get_awakened_basic_strike(p_attr, p_med, equipped_weapon=weapon_item)
    else:
        spell = get_spell(canon_spell_id) if canon_spell_id else None

    sp_id_pre = str((spell.get("id") if isinstance(spell, dict) else None) or canon_spell_id or spell_id or "").strip()
    if sp_id_pre.startswith("spirit_summon_"):
        eff_sid_sp = (session.get("id") if isinstance(session, dict) else None) or ctx.get("sess_id_cbt")
        if not eff_sid_sp or not is_spirit_court_summon_spell_active(int(eff_sid_sp), sp_id_pre):
            sp_disp = (spell.get("name") if isinstance(spell, dict) else None) or sp_id_pre
            combat_log.append(
                f"⚠️ **{acting_char_name}** tried to invoke **{sp_disp}**, "
                "but the Sovereign's Sworn Ally pact is dormant (Spirit Court standing below 90)."
            )
            return

    emp_list = sp_prog_dict.get("empowered_granted_spells")
    is_dup_emp = bool(sp_id_pre in emp_list) if isinstance(emp_list, list) else bool(spell and spell.get("duplicate_empowered"))
    is_basic_action = bool(is_awk_basic or action.get("is_basic_strike"))

    if not spell:
        raw_fb_mp = max(0, int(action.get("mp_cost", 0) or 0))
        if not is_basic_action and raw_fb_mp > 0:
            raw_fb_mp += get_status_spell_mp_cost_delta(acting_char_data.get("status_effects"))
        mp_cost = raw_fb_mp
        fallback_base = get_spell("arcane_dart_t3_st") or {
            "id": "arcane_dart_t3_st",
            "name": "Arcane Dart",
            "emoji": "🔮",
            "art": "conduit",
            "discipline": "attack",
            "damage_type": "magical",
            "tier": 3,
            "target_type": "single",
            "mp_cost": 0,
            "power_mult": 1.2,
            "stability_shred": 20,
            "is_silent": False,
        }
        spell = dict(fallback_base, _is_missing_spell_fallback=True)
        spell_runes = _collect_spell_runes(spell, sp_prog_dict)
        eff_spell = dict(spell, duplicate_empowered=is_dup_emp, affixes=sorted(spell_runes), runes=sorted(spell_runes))
    else:
        spell_runes = _collect_spell_runes(spell, sp_prog_dict)
        eff_spell = dict(spell, duplicate_empowered=is_dup_emp, affixes=sorted(spell_runes), runes=sorted(spell_runes))
        cast_mode_for_mp = _normalize_cast_mode_key(action.get("cast_mode"), eff_spell, is_basic_action=is_basic_action)
        mp_cost = compute_effective_spell_mp_cost(
            eff_spell,
            player_attrs=player_attrs,
            status_effects=acting_char_data.get("status_effects"),
            cast_mode=cast_mode_for_mp,
            is_basic_strike=is_basic_action,
        )
        if is_anom_combat and eff_spell.get("is_awakened_innate") and mp_cost > 0 and int(t_mods.get("mp_discount", 0) or 0) > 0:
            mp_cost = max(1, mp_cost - int(t_mods["mp_discount"]))

    if mp_cost > 0 and not action.get("_mp_already_deducted"):
        old_mp = int(acting_char_data.get("mp", 0) or 0)
        new_mp = max(0, old_mp - mp_cost)
        actual_mp_spent = max(0, old_mp - new_mp)
        acting_char_data["mp"] = new_mp
        if actual_mp_spent > 0:
            player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) - actual_mp_spent

    emp_mult = 1.20 if is_dup_emp else 1.0
    empowered_rune_mult = 1.20 if ("empowered" in spell_runes and not eff_spell.get("empowered_baked")) else 1.0

    cast_mode_key = _normalize_cast_mode_key(action.get("cast_mode"), eff_spell, is_basic_action=is_basic_action)
    cm_spec = CAST_MODES.get(cast_mode_key) or CAST_MODES["standard"]
    cm_power_mult = float(cm_spec.get("power_mult", 1.0) or 1.0)
    cm_heal_mult = float(cm_spec.get("heal_mult", 1.0) or 1.0)
    cm_barrier_mult = float(cm_spec.get("barrier_mult", 1.0) or 1.0)
    cm_buff_mult = float(cm_spec.get("buff_mult", 1.0) or 1.0)
    cm_summon_mult = float(cm_spec.get("summon_stat_mult", 1.0) or 1.0)
    cm_summon_dur_delta = int(cm_spec.get("summon_duration_delta", 0) or 0)
    cm_status_chance_delta = float(cm_spec.get("status_chance_delta", 0.0) or 0.0)
    cm_status_dur_delta = int(cm_spec.get("status_duration_delta", 0) or 0)
    cm_reaction_mult = float(cm_spec.get("reaction_mult", 1.0) or 1.0)
    cm_shred_mult = 0.80 if cast_mode_key == "snap" else (1.35 if cast_mode_key == "overcast" else 1.0)

    # Catalyst Resonance elements (equipped catalysts + active elemental imbue), skipped in tech_protocol
    eff_catalyst_elems: Set[str] = set()
    if spell_sys_mode != "tech_protocol":
        for raw_ce in (player_attrs.get("catalyst_elements") or ()):
            canon_ce = resolve_canonical_element(str(raw_ce))
            if canon_ce:
                eff_catalyst_elems.add(canon_ce)
        active_coat_res = hydrate_weapon_coating(acting_char_data)
        if isinstance(active_coat_res, Mapping) and int(active_coat_res.get("rounds", 0) or 0) > 0 and active_coat_res.get("element"):
            if player_attrs.get("has_magic_channel") or eff_catalyst_elems:
                canon_imb = resolve_canonical_element(str(active_coat_res["element"]))
                if canon_imb:
                    eff_catalyst_elems.add(canon_imb)
        if acting_char_data.get("catalyst_imbue_element"):
            canon_ci = resolve_canonical_element(str(acting_char_data["catalyst_imbue_element"]))
            if canon_ci:
                eff_catalyst_elems.add(canon_ci)

    sp_elem_raw = str(eff_spell.get("damage_type") or eff_spell.get("source_element") or "magical").lower()
    sp_canon_elem = resolve_canonical_element(sp_elem_raw)
    is_relic_spell = bool(
        (eff_spell.get("is_equipment_granted") or eff_spell.get("source_element"))
        and not (eff_spell.get("is_awakened_innate") or eff_spell.get("is_pact_skill") or is_awk_basic)
    )
    relic_attr = (
        normalize_anomalous_attribute(str(eff_spell.get("source_element") or sp_canon_elem), fallback="")
        if (is_anom_combat and is_relic_spell)
        else ""
    )
    relic_harmony_active = bool(is_anom_combat and is_relic_spell and relic_attr and relic_attr == p_attr)
    catalyst_resonance_active = bool(spell_sys_mode != "tech_protocol" and sp_canon_elem in eff_catalyst_elems)
    has_harmony_res = bool(catalyst_resonance_active or relic_harmony_active)
    res_power_mult = 1.12 if has_harmony_res else 1.0
    res_ailment_bonus = 0.10 if has_harmony_res else 0.0
    catalytic_ailment_bonus = 0.15 if "catalytic" in spell_runes else 0.0
    catalytic_rx_mult = 1.25 if "catalytic" in spell_runes else 1.0
    lingering_dur_bonus = 1 if "lingering" in spell_runes else 0
    total_ailment_chance_bonus = res_ailment_bonus + catalytic_ailment_bonus + cm_status_chance_delta

    # 100-scale Awakened Medium power (never leaks raw INT into somatic_overdrive or ordnance_imbuement)
    if is_anom_combat and (eff_spell.get("is_awakened_innate") or is_awk_basic):
        _, awk_pow_100, _ = compute_awakened_spell_power(acting_char_data, p_med, equipped_weapon=weapon_item)
        p_mods_sp = get_status_stat_modifiers(acting_char_data)
        eff_caster_matk = float(awk_pow_100) * float(p_mods_sp.get("damage_dealt_mult", 1.0) or 1.0)
    else:
        eff_caster_matk = float(player_attrs.get("matk", 20) or 20)
    # INT +2%/pt Spell & Status Potency + Sharp Focus (+5%) + Archmind (+15%)
    spell_potency_bonus = max(0.0, float(player_attrs.get("spell_status_potency", 0.0) or 0.0))
    if spell_potency_bonus > 0.0:
        eff_caster_matk *= (1.0 + spell_potency_bonus)

    if eff_spell.get("unavoidable") and tier in ("fail", "failure", "crit_fail"):
        tier = "success"
    if eff_spell.get("is_pact_skill") and not action.get("_pact_hp_already_applied_in_combat"):
        p_meta_cbt = action.get("_pact_cast_meta") if isinstance(action.get("_pact_cast_meta"), Mapping) else {}
        p_hp_cost = max(0, int(p_meta_cbt.get("hp_cost") or 0))
        if p_hp_cost > 0:
            cur_p_hp = max(0, int(acting_char_data.get("hp") if acting_char_data.get("hp") is not None else _eff_max_hp))
            action["_pact_pre_cast_hp"] = cur_p_hp
            if action.get("is_lethal_overdraw") or cur_p_hp <= p_hp_cost:
                hp_spent_cbt = cur_p_hp
                acting_char_data["hp"] = 0
                action["is_lethal_overdraw"] = True
            else:
                hp_spent_cbt = p_hp_cost
                acting_char_data["hp"] = max(1, cur_p_hp - p_hp_cost)
            dmg_map_cbt = ctx.get("player_damage_by_name")
            if isinstance(dmg_map_cbt, dict):
                dmg_map_cbt[acting_char_name] = int(dmg_map_cbt.get(acting_char_name, 0) or 0) + hp_spent_cbt
            action["_pact_hp_already_applied_in_combat"] = True
    if eff_spell.get("is_pact_skill") and action.get("is_lethal_overdraw"):
        combat_log.append(
            f"🩸 **LETHAL OVERDRAW!** **{acting_char_name}** pours their remaining lifeblood into **{eff_spell['name']}** — the invocation erupts at full power before collapse!"
        )

    discipline = eff_spell.get("discipline", "attack")
    target_type = eff_spell.get("target_type", "single")
    if is_anom_combat:
        if eff_spell.get("is_ultimate"):
            ctx["turn_cast_ultimate"] = True
        if eff_spell.get("resummons_construct") and p_med == "autonomous_construct" and ensure_construct_fn:
            re_c = ensure_construct_fn(acting_char_data, living_allies, force_resummon=True, current_npcs=current_npcs)
            if re_c and re_c not in active_constructs:
                active_constructs.append(re_c)
            combat_log.append(f"🤖 **{acting_char_name}** re-deployed **{re_c['name']}** via Heavy Resonance!")

    crit_bonus = float(eff_spell.get("crit_bonus", 0.0) or 0.0)
    glance_floor = float(eff_spell.get("glance_floor", 0.35) or 0.35)

    seasonal_cmods_cast = ctx.get("seasonal_combat_modifiers") or {}
    if is_anom_combat and isinstance(session, dict):
        try:
            from mechanics.world.anomalies.sites.domain_rules import (
                apply_domain_modifiers_to_combat_attrs,
                evaluate_turn_domain_effects,
            )
            dom_sp = session.get("_active_anomalous_domain")
            if not isinstance(dom_sp, dict) and session.get("current_location"):
                dom_sp = evaluate_turn_domain_effects(
                    int(session.get("id") or 0), session, [(acting_char_data, [])], persist_db=False, is_retry=True
                )
            if isinstance(dom_sp, dict) and dom_sp.get("active"):
                apply_domain_modifiers_to_combat_attrs(
                    player_attrs,
                    dom_sp,
                    include_ambient_element_amp=not bool(seasonal_cmods_cast.get("absorbs_site_ambient_amps")),
                )
        except Exception:
            pass

    def _safe_apply_spell_dmg(m_tgt: Dict[str, Any], dmg_amt: int) -> int:
        applied = int(apply_damage_to_enemy(m_tgt, dmg_amt) or 0)
        if (is_non_lethal_active or m_tgt.get("sparring") or m_tgt.get("requires_non_lethal_subdue")) and int(m_tgt.get("hp", 0) or 0) <= 0:
            m_tgt["hp"] = 1
            m_tgt["is_subdued"] = True
            m_tgt["is_subdued_ready"] = True
        return applied

    def _compute_spell_hit_on_enemy(
        m: Dict[str, Any],
        m_armor_in: Optional[Dict[str, Any]] = None,
        m_attrs_in: Optional[Dict[str, Any]] = None,
        *,
        damage_mult: float = 1.0,
    ) -> Tuple[int, Dict[str, Any], Dict[str, Any], bool]:
        from mechanics.enemies.taxonomy import is_incorporeal_combatant

        if m_armor_in and m_attrs_in:
            m_armor = dict(m_armor_in)
            m_attrs = dict(m_attrs_in)
            if not m_attrs.get("weaknesses") and m.get("weaknesses"):
                m_attrs["weaknesses"] = list(m["weaknesses"])
            if not m_attrs.get("resistances") and m.get("resistances"):
                m_attrs["resistances"] = list(m["resistances"])
            if not m_attrs.get("immunities") and m.get("immunities"):
                m_attrs["immunities"] = list(m["immunities"])
            if not m_attrs.get("physicality") or is_incorporeal_combatant(m):
                m_attrs["physicality"] = "non_corporeal" if is_incorporeal_combatant(m) else "corporeal"
        else:
            m_armor, m_attrs = _build_enemy_attrs(m)

        if not eff_spell.get("pierces_dt"):
            _sp_cctx = ctx.get("combat_context")
            _, _sp_cov_dt = compute_effective_cover_modifiers(
                str(m.get("name") or ""),
                _sp_cctx if isinstance(_sp_cctx, CombatContext) else None,
                range_band="ranged",
            )
            if _sp_cov_dt > 0:
                m_attrs["innate_phys_dt"] = int(m_attrs.get("innate_phys_dt", 0) or 0) + _sp_cov_dt
                m_attrs["innate_magic_dt"] = int(m_attrs.get("innate_magic_dt", 0) or 0) + _sp_cov_dt

        sp_dmg_t = sp_elem_raw
        if (is_incorporeal_combatant(m) or is_incorporeal_combatant(m_attrs)) and _is_physical_spell_channel(sp_dmg_t):
            return 0, m_armor, m_attrs, True

        raw_elem_mult = get_elemental_multiplier({sp_dmg_t: 1.0}, m_armor, m_attrs)
        elem_mult = raw_elem_mult
        seasonal_cmods = seasonal_cmods_cast

        amp_map = player_attrs.get("elemental_amp") or {}
        amp_bonus = 0.0
        if isinstance(amp_map, Mapping):
            for amp_k, amp_v in amp_map.items():
                if matches_damage_type([str(amp_k)], sp_dmg_t):
                    amp_bonus += max(0.0, float(amp_v or 0.0))
        if amp_bonus > 0.0:
            elem_mult *= (1.0 + min(0.60, amp_bonus))

        elem_mult *= get_seasonal_weather_damage_mult(
            sp_dmg_t,
            seasonal_cmods,
            target_is_wet=is_combat_target_wet(m, ctx),
        )
        matchup_mods: Dict[str, Any] = (
            compute_attribute_matchup_modifiers(sp_dmg_t, acting_char_data, m)
            if is_anom_combat
            else {}
        )
        eff_sunder_pct = float(matchup_mods.get("dt_pierce", 0.0) or 0.0)
        if is_anom_combat and normalize_anomalous_attribute(sp_dmg_t, fallback="") == "physical":
            eff_sunder_pct += float(t_mods.get("extra_dt_pierce", 0.0) or 0.0)
        if is_anom_combat and matchup_mods.get("pierces_temp_hp"):
            m["_pierce_temp_hp_this_hit"] = True
        base_dmg = calculate_spell_damage(
            eff_caster_matk,
            eff_spell,
            elem_mult,
            defender_attrs=m_attrs,
            armor_type_dt={} if eff_spell.get("pierces_dt") else m_armor.get("type_dt", {}),
            armor_base_dt=0 if eff_spell.get("pierces_dt") else m_armor.get("base_dt", 0),
            armor_base_magic_dt=0 if eff_spell.get("pierces_dt") else m_armor.get("base_magic_dt", 0),
            sunder_pct=eff_sunder_pct,
            caster_level=caster_level,
        )
        if base_dmg <= 0:
            return 0, m_armor, m_attrs, False

        if eff_spell.get("strips_shields") and int(m.get("temp_hp", 0) or 0) > 0:
            m["temp_hp"] = 0
        if _is_raw_spell_weakness_hit(sp_dmg_t, raw_elem_mult, m_attrs):
            if is_tactical_intel_round_one(ctx, session):
                _sp_cctx_intel = ctx.get("combat_context")
                _sp_ti_map = getattr(_sp_cctx_intel, "target_intel", None)
                if isinstance(_sp_ti_map, dict):
                    _sp_ti = _sp_ti_map.get(str(m.get("name") or "").strip())
                    if isinstance(_sp_ti, dict) and _sp_ti.get("matched"):
                        base_dmg = int(round(base_dmg * float(_sp_ti.get("weakness_dmg_mult", 1.0) or 1.0)))

        total_mult = cm_power_mult * res_power_mult * damage_mult
        if is_anom_combat:
            total_mult *= float(matchup_mods.get("outgoing_mult", 1.0) or 1.0)
            if m.get("is_breached"):
                if eff_spell.get("breach_bonus_mult"):
                    total_mult *= float(eff_spell["breach_bonus_mult"])
                if eff_spell.get("is_pact_skill"):
                    total_mult *= 1.25
                if t_mods.get("breach_dmg_bonus"):
                    total_mult *= (1.0 + float(t_mods["breach_dmg_bonus"]))
            if t_mods.get("mono_attr_buff_bonus") and normalize_anomalous_attribute(sp_dmg_t, fallback="") == p_attr:
                total_mult *= (1.0 + float(t_mods["mono_attr_buff_bonus"]))
            if target_type == "aoe" and t_mods.get("aoe_power_bonus"):
                total_mult *= (1.0 + float(t_mods["aoe_power_bonus"]))
            if t_mods.get("boss_dmg_bonus") and (
                bool(m.get("is_boss")) or str(m.get("rank") or "").lower() == "boss" or int(m.get("tier_rank") or 0) >= 5
            ):
                total_mult *= (1.0 + float(t_mods["boss_dmg_bonus"]))
            if t_mods.get("cursed_dmg_bonus") and _is_cursed_or_undead_foe(m):
                total_mult *= (1.0 + float(t_mods["cursed_dmg_bonus"]))
            if t_mods.get("debuffed_dmg_bonus") and _is_debuffed_foe(m):
                total_mult *= (1.0 + float(t_mods["debuffed_dmg_bonus"]))

        # Stealth ambush bonus capped <= 50% for spells
        is_spell_ambush = bool(is_vanished or player_attrs.get("is_ambush"))
        ambush_gear = min(0.50, max(0.0, float(player_attrs.get("ambush_bonus", 0.0) or 0.0)))
        if is_spell_ambush:
            total_mult *= 1.50
        elif int(player_attrs.get("combat_turn", 1) or 1) <= 1 and ambush_gear > 0.0:
            total_mult *= (1.0 + ambush_gear)

        scaled = max(1, int(round(base_dmg * total_mult)))
        return scaled, m_armor, m_attrs, False

    def _resolve_hit_tier(
        dmg: int,
        tier_val: str,
        is_chain_bounce: bool = False,
        target_m: Optional[Mapping[str, Any]] = None,
    ) -> int:
        if dmg <= 0:
            return 0
        if tier_val == "crit_success":
            extra_crit_dmg = 0.0
            if is_anom_combat:
                if t_mods.get("frozen_crit_dmg_bonus") and _foe_has_status_token(target_m, "frozen"):
                    extra_crit_dmg += float(t_mods["frozen_crit_dmg_bonus"])
                if t_mods.get("confused_crit_dmg_bonus") and (
                    _foe_has_status_token(target_m, "confused")
                    or (isinstance(target_m, Mapping) and _is_debuffed_foe(target_m))
                ):
                    extra_crit_dmg += float(t_mods["confused_crit_dmg_bonus"])
            return int(round(dmg * compute_crit_damage_mult(1.5 + crit_bonus + extra_crit_dmg, player_attrs)))
        if action.get("_fate_touched_glancing") or action.get("_serendipity_glancing"):
            return max(1, int(round(dmg * 0.50)))
        if tier_val in ("fail", "failure", "crit_fail"):
            if target_type == "aoe":
                return max(1, int(round(dmg * glance_floor)))
            if is_chain_bounce:
                return max(1, int(round(dmg * 0.5)))
            return 0
        return dmg

    _sp_rng = ctx.get("rng") if ctx.get("rng") is not None else random
    _sig_rng = _sp_rng if isinstance(_sp_rng, random.Random) else None
    _sp_cmods = ctx.get("seasonal_combat_modifiers") or {}
    _wx_wet_active = bool(
        isinstance(_sp_cmods, Mapping)
        and _sp_cmods.get("is_active")
        and _sp_cmods.get("weather_applies_wet")
    )

    def _spell_base_shred(sp_obj: Mapping[str, Any], mult_override: float = 1.0) -> int:
        raw_sh = int(sp_obj.get("stability_shred", 20) or 20)
        if sp_obj.get("is_pact_skill"):
            raw_sh = max(1, int(round(raw_sh * float(sp_obj.get("poise_shred_mult", 1.0) or 1.0))))
        if not (is_awk_basic or sp_obj.get("is_basic_strike") or sp_obj.get("is_pact_skill") or (sp_obj.get("is_ultimate") and int(sp_obj.get("pip_cost", 0) or 0) > 0)):
            raw_sh = max(1, int(round(raw_sh * cm_shred_mult)))
        return max(1, int(round(raw_sh * mult_override)))

    def _finalize_spell_hit(
        m_tgt: Dict[str, Any],
        m_tgt_attrs: Dict[str, Any],
        dmg_type_str: str,
        hit_dmg: int,
        shred_val: int,
        attr_val: str,
    ) -> int:
        if is_anom_combat:
            hit_matchup = compute_attribute_matchup_modifiers(dmg_type_str, acting_char_data, m_tgt)
            ls_b = float(hit_matchup.get("lifesteal_bonus", 0.0) or 0.0)
            if ls_b > 0.0 and hit_dmg > 0:
                siph = max(1, int(round(hit_dmg * ls_b)))
                old_h_ls = int(acting_char_data.get("hp", 0) or 0)
                acting_char_data["hp"] = min(_eff_max_hp, old_h_ls + siph)
                gained_ls = max(0, acting_char_data["hp"] - old_h_ls)
                if gained_ls > 0:
                    player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_ls
        rx_hit_dmg = max(1, int(round(hit_dmg * cm_reaction_mult * catalytic_rx_mult)))
        rx = apply_elemental_reaction_on_hit(
            m_tgt,
            dmg_type_str,
            rx_hit_dmg,
            target_attrs=m_tgt_attrs,
            weather_applies_wet=bool(_wx_wet_active and is_combat_target_wet(m_tgt, ctx)),
            boss_telegraph_state=boss_telegraph_state,
            combat_log=combat_log,
            rng=_sig_rng,
            source="spell_reaction",
            apply_bonus_damage=lambda bd: _safe_apply_spell_dmg(m_tgt, bd),
            source_attrs=player_attrs,
        )
        eff_shred = shred_val
        if rx and float(rx.get("bonus_stability_shred_pct", 0.0) or 0.0) > 0.0 and is_anom_combat:
            eff_shred = int(round(eff_shred * (1.0 + float(rx["bonus_stability_shred_pct"]))))
            if not m_tgt.get("is_breached") and int(m_tgt.get("max_stability", 0) or 0) > 0:
                if int(m_tgt.get("stability", 100)) - eff_shred <= 0:
                    m_tgt["_will_breach_this_hit"] = True
        rx_bonus_applied = 0
        if rx and rx.get("bonus_damage_applied"):
            rx_bonus_applied = int(rx.get("applied_bonus_damage", 0) or 0)
            ctx["total_enemy_damage"] += rx_bonus_applied
        ctx["_spell_off_weakness_shred_mult"] = float(eff_spell.get("off_weakness_shred_mult") or 0.0)
        ctx["_spell_is_pact_skill"] = bool(eff_spell.get("is_pact_skill"))
        try:
            post_resolve_fn(m_tgt, eff_shred, attr_val)
        finally:
            ctx.pop("_spell_off_weakness_shred_mult", None)
            ctx.pop("_spell_is_pact_skill", None)
        if m_tgt.get("is_breached") or m_tgt.get("_breached_this_round"):
            _clear_telegraphed_overcast(m_tgt, reason="Stability Break", combat_log=combat_log)
        if rx and rx.get("skip_signature_ailment"):
            return rx_bonus_applied
        if m_tgt.get("hp", 0) <= 0:
            return rx_bonus_applied

        if eff_spell.get("status_ailment"):
            raw_ail_ch = eff_spell.get("status_ailment_chance")
            if raw_ail_ch is not None:
                eff_ail_ch = max(0.05, min(1.0, float(raw_ail_ch) + total_ailment_chance_bonus))
            else:
                eff_ail_ch = 1.0
            if eff_ail_ch >= 1.0 or _sp_rng.random() < eff_ail_ch:
                ail_dur = max(1, int(eff_spell.get("duration", 2) or 2) + cm_status_dur_delta + lingering_dur_bonus)
                dot_val = 0
                if eff_spell.get("dot_damage"):
                    st_pot_mult = 1.0 + max(0.0, float(player_attrs.get("status_potency_pct", player_attrs.get("spell_status_potency", 0.0)) or 0.0))
                    dot_val = max(1, int(round(float(eff_spell["dot_damage"]) * cm_power_mult * empowered_rune_mult * res_power_mult * st_pot_mult)))
                ail_tag = _format_scaled_status_tag(
                    str(eff_spell["status_ailment"]),
                    dur=ail_dur,
                    dot_dmg=dot_val,
                )
                apply_status_with_boss_surge(
                    m_tgt,
                    m_tgt_attrs,
                    ail_tag,
                    boss_telegraph_state,
                    combat_log,
                    rng=_sig_rng,
                    source_attrs=player_attrs,
                )
        elif eff_spell.get("weakness_implant_attr"):
            imp_a = normalize_anomalous_attribute(str(eff_spell["weakness_implant_attr"]), fallback=p_attr)
            imp_lbl = ATTRIBUTE_META.get(imp_a, {}).get("label", imp_a.title())
            imp_dur = max(1, 2 + cm_status_dur_delta + lingering_dur_bonus)
            apply_status_with_boss_surge(
                m_tgt,
                m_tgt_attrs,
                f"Weakness Implant ({imp_lbl}) [{imp_dur} turns]",
                boss_telegraph_state,
                combat_log,
                rng=_sig_rng,
                source_attrs=player_attrs,
            )

        if player_attrs.get("has_magic_channel"):
            cat_debuffs = (player_attrs.get("signature_passives") or {}).get("on_hit_debuffs") or []
            for db_proc in cat_debuffs:
                if not isinstance(db_proc, Mapping) or not db_proc.get("status"):
                    continue
                base_ch = float(db_proc.get("chance", 0.20) or 0.0)
                eff_ch = max(0.0, min(1.0, base_ch + total_ailment_chance_bonus))
                if _sp_rng.random() < eff_ch:
                    dur = max(1, int(db_proc.get("duration", 2) or 2) + lingering_dur_bonus)
                    dur_unit = "turn" if dur == 1 else "turns"
                    apply_status_with_boss_surge(
                        m_tgt,
                        m_tgt_attrs,
                        f"{db_proc['status']} [{dur} {dur_unit}]",
                        boss_telegraph_state,
                        combat_log,
                        source="catalyst_signature",
                        rng=_sig_rng,
                        source_attrs=player_attrs,
                    )
        return rx_bonus_applied

    support_targets_resolved: List[Dict[str, Any]] = []
    cast_damage_dealt = 0
    primary_target_dmg = 0

    ctx["_spell_off_weakness_shred_mult"] = float(eff_spell.get("off_weakness_shred_mult") or 0.0)
    ctx["_spell_is_pact_skill"] = bool(eff_spell.get("is_pact_skill"))

    if discipline == "attack":
        sp_dmg_loop = sp_elem_raw
        if target_type == "aoe":
            is_glancing = tier in ("fail", "failure", "crit_fail")
            first = True
            for m in enemies:
                if m.get("hp", 0) <= 0:
                    continue
                raw_dmg, _, m_attrs, _ = _compute_spell_hit_on_enemy(m)
                dmg = _resolve_hit_tier(raw_dmg, tier, target_m=m)
                if dmg > 0:
                    _exec_aoe = compute_execute_mult(int(m.get("hp", 0) or 0), int(m.get("max_hp", 0) or 0), player_attrs)
                    if _exec_aoe > 1.0:
                        dmg = int(round(dmg * _exec_aoe))
                _pre_hp_aoe = int(m.get("hp", 0) or 0)
                _shred_aoe, _attr_aoe = pre_mark_fn(
                    m, _spell_base_shred(eff_spell), eff_spell.get("awakened_attribute") or eff_spell.get("source_element") or p_attr
                )
                actual_aoe_dmg = _safe_apply_spell_dmg(m, dmg)
                if actual_aoe_dmg > 0 or matches_damage_type(m_attrs.get("immunities", []), sp_dmg_loop):
                    _record_spell_hit_affinity_reveal(m, sp_dmg_loop)
                cast_damage_dealt += actual_aoe_dmg
                if m is target_enemy:
                    primary_target_dmg += actual_aoe_dmg
                ctx["total_enemy_damage"] += actual_aoe_dmg
                glance_tag = " *(Glancing blast!)*" if is_glancing else ""
                if first:
                    combat_log.append(
                        f"🔮 **{acting_char_name}** cast **{eff_spell['name']}** on **{m['name']}**: Dealt **{actual_aoe_dmg} damage**{glance_tag}."
                    )
                    first = False
                else:
                    combat_log.append(f"   ↳ **{m['name']}**: **{actual_aoe_dmg} damage**{glance_tag}.")
                if actual_aoe_dmg > 0:
                    ctx.setdefault("_step_hits", []).append({"attacker": acting_char_data, "target": m, "result": {"hit": True, "damage": actual_aoe_dmg, "is_weapon_attack": False, "skip_stability_shred": True}, "pips_already_updated": is_anom_combat})
                    if int(m.get("hp", 0) or 0) > 0:
                        aoe_rx_bonus = _finalize_spell_hit(m, m_attrs, sp_dmg_loop, actual_aoe_dmg, _shred_aoe, _attr_aoe)
                        cast_damage_dealt += aoe_rx_bonus
                        if m is target_enemy:
                            primary_target_dmg += aoe_rx_bonus
                    else:
                        post_resolve_fn(m, _shred_aoe, _attr_aoe)
                    _check_spell_kill_rewards(m, _pre_hp_aoe)
                else:
                    m.pop("_will_breach_this_hit", None)
                    m.pop("_pierce_temp_hp_this_hit", None)

        elif target_type == "chain":
            living = [m for m in enemies if m.get("hp", 0) > 0]
            max_bounces = int(eff_spell.get("max_bounces", 3) or 3) + int(t_mods.get("extra_chain_bounce", 0) or 0)
            decay_rate = float(eff_spell.get("decay_rate", 0.25) or 0.25)
            targets = living[:max_bounces]
            for bounce_idx, m in enumerate(targets):
                bounce_mult = (1.0 - decay_rate) ** bounce_idx
                raw_dmg, _, m_attrs, _ = _compute_spell_hit_on_enemy(m, damage_mult=bounce_mult)
                dmg = _resolve_hit_tier(raw_dmg, tier, is_chain_bounce=(bounce_idx > 0), target_m=m)
                if dmg > 0:
                    _exec_ch = compute_execute_mult(int(m.get("hp", 0) or 0), int(m.get("max_hp", 0) or 0), player_attrs)
                    if _exec_ch > 1.0:
                        dmg = int(round(dmg * _exec_ch))
                _pre_hp_ch = int(m.get("hp", 0) or 0)
                _shred_ch, _attr_ch = pre_mark_fn(
                    m, _spell_base_shred(eff_spell), eff_spell.get("awakened_attribute") or eff_spell.get("source_element") or p_attr
                )
                actual_ch_dmg = _safe_apply_spell_dmg(m, dmg)
                if actual_ch_dmg > 0 or matches_damage_type(m_attrs.get("immunities", []), sp_dmg_loop):
                    _record_spell_hit_affinity_reveal(m, sp_dmg_loop)
                cast_damage_dealt += actual_ch_dmg
                if m is target_enemy:
                    primary_target_dmg += actual_ch_dmg
                ctx["total_enemy_damage"] += actual_ch_dmg
                if bounce_idx == 0:
                    combat_log.append(
                        f"⚡ **{acting_char_name}** cast **{eff_spell['name']}** on **{m['name']}**: Dealt **{actual_ch_dmg} damage**."
                    )
                else:
                    pct = int(bounce_mult * 100)
                    combat_log.append(f"   ↳ Arc ricochets to **{m['name']}** ({pct}%): **{actual_ch_dmg} damage**.")
                if actual_ch_dmg > 0:
                    ctx.setdefault("_step_hits", []).append({"attacker": acting_char_data, "target": m, "result": {"hit": True, "damage": actual_ch_dmg, "is_weapon_attack": False, "skip_stability_shred": True}, "pips_already_updated": is_anom_combat})
                    if int(m.get("hp", 0) or 0) > 0:
                        ch_rx_bonus = _finalize_spell_hit(m, m_attrs, sp_dmg_loop, actual_ch_dmg, _shred_ch, _attr_ch)
                        cast_damage_dealt += ch_rx_bonus
                        if m is target_enemy:
                            primary_target_dmg += ch_rx_bonus
                    else:
                        post_resolve_fn(m, _shred_ch, _attr_ch)
                    _check_spell_kill_rewards(m, _pre_hp_ch)
                else:
                    m.pop("_will_breach_this_hit", None)
                    m.pop("_pierce_temp_hp_this_hit", None)

        else:
            raw_st_dmg, _, st_attrs, is_nc_zero = _compute_spell_hit_on_enemy(
                target_enemy,
                enemy_armor if enemy_armor else None,
                enemy_attrs if enemy_attrs else None,
            )
            if is_nc_zero:
                m_dmg = 0
                combat_log.append(
                    f"🛡️ **{target_enemy['name']}** is **Non-Corporeal** — physical resonance from **{eff_spell['name']}** phased harmlessly through it (0 damage)!"
                )
            else:
                m_dmg = _resolve_hit_tier(raw_st_dmg, tier, target_m=target_enemy)
                if m_dmg > 0:
                    _exec_st = compute_execute_mult(int(target_enemy.get("hp", 0) or 0), int(target_enemy.get("max_hp", 0) or 0), player_attrs)
                    if _exec_st > 1.0:
                        m_dmg = int(round(m_dmg * _exec_st))

            if m_dmg > 0:
                _pre_hp_st = int(target_enemy.get("hp", 0) or 0)
                _shred_st, _attr_st = pre_mark_fn(
                    target_enemy,
                    _spell_base_shred(eff_spell),
                    eff_spell.get("attack_attribute") or eff_spell.get("awakened_attribute") or eff_spell.get("source_element") or p_attr,
                )
                actual_st_dmg = _safe_apply_spell_dmg(target_enemy, m_dmg)
                if actual_st_dmg > 0:
                    _record_spell_hit_affinity_reveal(target_enemy, sp_dmg_loop)
                cast_damage_dealt += actual_st_dmg
                primary_target_dmg += actual_st_dmg
                ctx["total_enemy_damage"] += actual_st_dmg
                crit_tag = " *(Critical hit!)*" if tier == "crit_success" else ""
                combat_log.append(
                    f"🔮 **{acting_char_name}** cast **{eff_spell['name']}** on **{target_enemy['name']}**: Dealt **{actual_st_dmg} damage**{crit_tag}."
                )
                if actual_st_dmg > 0:
                    ctx.setdefault("_step_hits", []).append({"attacker": acting_char_data, "target": target_enemy, "result": {"hit": True, "damage": actual_st_dmg, "is_weapon_attack": False, "skip_stability_shred": True}, "pips_already_updated": is_anom_combat})
                    if int(target_enemy.get("hp", 0) or 0) > 0:
                        st_rx_bonus = _finalize_spell_hit(target_enemy, st_attrs, sp_dmg_loop, actual_st_dmg, _shred_st, _attr_st)
                        cast_damage_dealt += st_rx_bonus
                        primary_target_dmg += st_rx_bonus
                    else:
                        post_resolve_fn(target_enemy, _shred_st, _attr_st)
                    _check_spell_kill_rewards(target_enemy, _pre_hp_st)
                else:
                    target_enemy.pop("_will_breach_this_hit", None)
                    target_enemy.pop("_pierce_temp_hp_this_hit", None)
            else:
                target_enemy.pop("_will_breach_this_hit", None)
                target_enemy.pop("_pierce_temp_hp_this_hit", None)
                if not is_nc_zero:
                    if tier in ("fail", "failure", "crit_fail"):
                        combat_log.append(
                            f"💨 **{acting_char_name}** cast **{eff_spell['name']}** on **{target_enemy['name']}**, but the spell missed!"
                        )
                    else:
                        if matches_damage_type(st_attrs.get("immunities", []), sp_dmg_loop):
                            _record_spell_hit_affinity_reveal(target_enemy, sp_dmg_loop)
                        combat_log.append(
                            f"🛡️ **{target_enemy['name']}** negated **{eff_spell['name']}** (0 damage)!"
                        )

        # Strip stealth AFTER applying <=50% ambush bonus on direct-damage spells
        if is_vanished or any("invisib" in normalize_status_effect(s)["name"].lower() for s in acting_char_data.get("status_effects", [])):
            acting_char_data["status_effects"] = [
                s for s in acting_char_data.get("status_effects", [])
                if "hidden in shadows" not in normalize_status_effect(s)["name"].lower()
                and "invisib" not in normalize_status_effect(s)["name"].lower()
            ]
            if isinstance(session, dict):
                set_actor_combat_vanished(session, False, user_id=acting_user_id, also_set_hidden=False)

        # Twinned (50% echo routed through _finalize_spell_hit using THIS cast's power/damage)
        if "twinned" in spell_runes and cast_damage_dealt > 0 and tier not in ("fail", "failure", "crit_fail"):
            living_other = [m for m in enemies if m is not target_enemy and int(m.get("hp", 0) or 0) > 0]
            echo_tgt = living_other[0] if living_other else (target_enemy if int(target_enemy.get("hp", 0) or 0) > 0 else None)
            if echo_tgt is not None:
                raw_echo, _, echo_attrs, echo_nc_zero = _compute_spell_hit_on_enemy(echo_tgt, damage_mult=0.50)
                if echo_nc_zero or raw_echo <= 0:
                    echo_dmg = 0
                elif echo_tgt is target_enemy:
                    echo_dmg = max(1, int(round(primary_target_dmg * 0.50))) if primary_target_dmg > 0 else 0
                else:
                    echo_dmg = _resolve_hit_tier(raw_echo, tier, target_m=echo_tgt)
                if echo_dmg > 0:
                    _pre_hp_tw = int(echo_tgt.get("hp", 0) or 0)
                    _shred_tw, _attr_tw = pre_mark_fn(
                        echo_tgt,
                        _spell_base_shred(eff_spell, mult_override=0.50),
                        eff_spell.get("awakened_attribute") or eff_spell.get("source_element") or p_attr,
                    )
                    actual_tw = _safe_apply_spell_dmg(echo_tgt, echo_dmg)
                    if actual_tw > 0:
                        _record_spell_hit_affinity_reveal(echo_tgt, sp_dmg_loop)
                    cast_damage_dealt += actual_tw
                    ctx["total_enemy_damage"] += actual_tw
                    combat_log.append(f"✨ **Twinned** echo strikes **{echo_tgt['name']}** for **{actual_tw} damage**!")
                    if actual_tw > 0:
                        if int(echo_tgt.get("hp", 0) or 0) > 0:
                            cast_damage_dealt += _finalize_spell_hit(echo_tgt, echo_attrs, sp_dmg_loop, actual_tw, _shred_tw, _attr_tw)
                        else:
                            post_resolve_fn(echo_tgt, _shred_tw, _attr_tw)
                        _check_spell_kill_rewards(echo_tgt, _pre_hp_tw)
                    else:
                        echo_tgt.pop("_will_breach_this_hit", None)
                        echo_tgt.pop("_pierce_temp_hp_this_hit", None)
                elif not echo_nc_zero and matches_damage_type(echo_attrs.get("immunities", []), sp_dmg_loop):
                    _record_spell_hit_affinity_reveal(echo_tgt, sp_dmg_loop)

        # Vampiric (heals 25% of THIS cast's cast_damage_dealt, never round total)
        if cast_damage_dealt > 0 and "vampiric" in spell_runes:
            leech_val = max(1, int(round(cast_damage_dealt * 0.25)))
            old_hp = int(acting_char_data.get("hp", 0) or 0)
            acting_char_data["hp"] = min(_eff_max_hp, old_hp + leech_val)
            actual_leech = acting_char_data["hp"] - old_hp
            if actual_leech > 0:
                player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + actual_leech
                combat_log.append(f"🩸 **{acting_char_name}** siphoned **{actual_leech} HP** with Vampiric Touch!")

        # Catalyst mp_on_hit: restore ONCE per cast when cast_damage_dealt > 0
        if cast_damage_dealt > 0:
            mp_on_hit_val = max(0, min(int(BUILDCRAFT_CAPS["mp_on_hit"]), int(player_attrs.get("mp_on_hit", 0) or 0)))
            if mp_on_hit_val > 0:
                cur_mp_moh = int(acting_char_data.get("mp", 0) or 0)
                gained_moh = max(0, min(mp_on_hit_val, max(0, _eff_max_mp - cur_mp_moh)))
                if gained_moh > 0:
                    acting_char_data["mp"] = cur_mp_moh + gained_moh
                    player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + gained_moh
                    combat_log.append(f"🔮 **{acting_char_name}** recovered **+{gained_moh} MP** on spell hit!")

        if eff_spell.get("is_pact_skill"):
            if cast_damage_dealt > 0 and eff_spell.get("lifesteal_pct") and not action.get("is_lethal_overdraw"):
                _ls_val = max(1, int(round(cast_damage_dealt * float(eff_spell["lifesteal_pct"]))))
                _old_h = int(acting_char_data.get("hp", 0) or 0)
                acting_char_data["hp"] = min(_eff_max_hp, _old_h + _ls_val)
                _gained_h = acting_char_data["hp"] - _old_h
                if _gained_h > 0:
                    player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + _gained_h
                    combat_log.append(f"🩸 **{acting_char_name}** devoured **{_gained_h} HP** via **{eff_spell['name']}**!")
            if (
                eff_spell.get("execute_threshold")
                and target_enemy.get("hp", 0) > 0
                and not target_enemy.get("is_boss")
                and not target_enemy.get("sparring")
                and not is_non_lethal_active
                and not target_enemy.get("requires_non_lethal_subdue")
            ):
                _ex_cap = max(1, int(round(target_enemy.get("max_hp", 100) * float(eff_spell["execute_threshold"]))))
                if target_enemy["hp"] <= _ex_cap:
                    _pre_hp_ex = int(target_enemy.get("hp", 0) or 0)
                    target_enemy["hp"] = 0
                    register_kill(target_enemy)
                    _check_spell_kill_rewards(target_enemy, _pre_hp_ex)
                    combat_log.append(f"⚰️ **COVENANT EXECUTION!** **{eff_spell['name']}** reaped **{target_enemy['name']}** outright!")
            if eff_spell.get("enters_stealth"):
                apply_status_effect(acting_char_data, "Hidden in Shadows [2 turns]", source="pact_skill")
                if isinstance(session, dict):
                    set_actor_combat_vanished(session, True, user_id=acting_user_id, also_set_hidden=False)
                combat_log.append(f"🌑 **{acting_char_name}** slipped into anomalous shadow veil!")
            if eff_spell.get("grants_temp_hp_pct"):
                _thp_p = max(4, int(round(acting_char_data.get("max_hp", 70) * float(eff_spell["grants_temp_hp_pct"]))))
                acting_char_data["temp_hp"] = max(int(acting_char_data.get("temp_hp", 0) or 0), _thp_p)
                combat_log.append(f"🛡️ **{acting_char_name}** gained **+{_thp_p} Temp Barrier**!")
            if eff_spell.get("self_status_ailment"):
                apply_status_effect(acting_char_data, str(eff_spell["self_status_ailment"]), source="pact_skill")

        if is_anom_combat:
            if eff_spell.get("self_temp_hp_pct"):
                _self_thp = max(4, int(round(_eff_max_hp * float(eff_spell["self_temp_hp_pct"]) * shield_mult * cm_barrier_mult)))
                acting_char_data["temp_hp"] = max(int(acting_char_data.get("temp_hp", 0) or 0), _self_thp)
                combat_log.append(f"🛡️ **{acting_char_name}** raised a **+{_self_thp} Hume Barrier**!")

            if eff_spell.get("party_temp_hp_shield") or eff_spell.get("party_heal_amount") or eff_spell.get("party_buff_pct"):
                atk_party_targets = _collect_party_buff_targets(acting_char_data, living_allies, active_constructs)
                if eff_spell.get("party_temp_hp_shield"):
                    sh_v = max(1, int(round(int(eff_spell["party_temp_hp_shield"]) * shield_mult * cm_barrier_mult)))
                    for p_tgt in atk_party_targets:
                        p_tgt["temp_hp"] = max(int(p_tgt.get("temp_hp", 0) or 0), sh_v)
                    combat_log.append(f"🛡️ **{acting_char_name}** shielded the squad for **+{sh_v} Hume Ward**!")
                if eff_spell.get("party_heal_amount"):
                    p_heal_spec = dict(eff_spell, heal_amount=int(eff_spell["party_heal_amount"]))
                    for p_tgt in atk_party_targets:
                        p_nm = str(p_tgt.get("name") or "")
                        p_caps = (ctx.get("effective_caps_by_name") or {}).get(p_nm)
                        p_max = int(p_caps[0]) if p_caps is not None else (_eff_max_hp if p_tgt is acting_char_data else max(1, int(p_tgt.get("max_hp", 100) or 100)))
                        h_amt = max(1, int(round(compute_hybrid_spell_heal(p_heal_spec, p_max, eff_caster_matk) * cm_heal_mult)))
                        old_ph = int(p_tgt.get("hp", 0) or 0)
                        p_tgt["hp"] = min(p_max, old_ph + h_amt)
                        gained_ph = max(0, p_tgt["hp"] - old_ph)
                        if gained_ph > 0 and (p_nm in player_heal_by_name or p_tgt is acting_char_data):
                            player_heal_by_name[p_nm or acting_char_name] = player_heal_by_name.get(p_nm or acting_char_name, 0) + gained_ph
                    combat_log.append(f"💚 **{acting_char_name}**'s resonance restored squad vitality!")
                if eff_spell.get("party_buff_pct"):
                    pb_pct = int(round((float(eff_spell["party_buff_pct"]) + float(t_mods.get("mono_attr_buff_bonus") or 0.0)) * cm_buff_mult * 100))
                    for p_tgt in atk_party_targets:
                        apply_status_effect(p_tgt, f"Harmonic Surge [+{pb_pct}% ATK] [2 turns]", source="awakened_ultimate")
                    combat_log.append(f"✨ **{acting_char_name}** empowered the squad (**+{pb_pct}% ATK**)!")
                if eff_spell.get("cleanses_debuff"):
                    for p_tgt in atk_party_targets:
                        _strip_negative_statuses(p_tgt, all_negative=False)

        if is_anom_combat and p_med == "autonomous_construct" and not eff_spell.get("is_ultimate"):
            c_unit = next((c for c in living_allies if c.get("is_autonomous_construct") and c.get("hp", 0) > 0), None)
            if c_unit is not None:
                c_unit["queued_windup"] = {
                    "name": f"{eff_spell['name']} Overdrive",
                    "damage": max(15, int(round(c_unit.get("atk", 15) * 1.35))),
                    "attr": p_attr,
                    "_queued_this_round": True,
                }

    elif discipline == "support":
        is_aoe_party = bool(
            eff_spell.get("aoe_party")
            or eff_spell.get("heals_party_pct")
            or eff_spell.get("party_heal_amount")
            or eff_spell.get("party_temp_hp_shield")
        )
        # Build eligible ally lists
        seen_sup_ids: set[int] = set()
        all_living_allies: List[Dict[str, Any]] = []
        for cand in [acting_char_data, *living_allies, *active_constructs]:
            if isinstance(cand, dict) and int(cand.get("hp", 0) or 0) > 0 and id(cand) not in seen_sup_ids:
                seen_sup_ids.add(id(cand))
                all_living_allies.append(cand)

        non_summon_living_allies = [a for a in all_living_allies if not a.get("is_summon")]

        if is_aoe_party:
            # Party-wide AoE heals/wards/buffs affect players, companions, active Autonomous Construct, and Spirit Court summons
            support_targets_resolved = [
                a for a in all_living_allies
                if (not a.get("is_summon")) or bool(a.get("is_autonomous_construct")) or bool(a.get("spirit_court"))
            ] or [acting_char_data]
        else:
            req_ally = str(action.get("ally_target") or "").strip().lower()
            chosen_ally: Optional[Dict[str, Any]] = None
            if req_ally:
                chosen_ally = next(
                    (
                        a for a in non_summon_living_allies
                        if str(a.get("name") or "").strip().lower() == req_ally
                        or (a.get("id") is not None and str(a.get("id")).strip().lower() == req_ally)
                        or (a.get("user_id") is not None and str(a.get("user_id")).strip().lower() == req_ally)
                    ),
                    None,
                )
            support_targets_resolved = [chosen_ally or acting_char_data]

        sup_emp_mult = emp_mult * empowered_rune_mult * res_power_mult
        total_sup_heal = 0
        total_sup_buff_threat = 0

        def _target_max_hp(tgt: Dict[str, Any]) -> int:
            t_nm = str(tgt.get("name") or "")
            caps = (ctx.get("effective_caps_by_name") or {}).get(t_nm)
            if caps is not None:
                return max(1, int(caps[0]))
            if tgt is acting_char_data:
                return _eff_max_hp
            return max(1, int(tgt.get("max_hp", 100) or 100))

        # Apply Temp HP wards (with max() ceiling so wards never stack infinitely)
        raw_ward_amt = int(eff_spell.get("temp_hp_shield") or eff_spell.get("temp_hp") or eff_spell.get("party_temp_hp_shield") or 0)
        if raw_ward_amt > 0:
            scaled_ward = max(1, int(round(raw_ward_amt * sup_emp_mult * cm_barrier_mult * shield_mult)))
            for s_tgt in support_targets_resolved:
                s_tgt["temp_hp"] = max(int(s_tgt.get("temp_hp", 0) or 0), scaled_ward)
            total_sup_buff_threat += scaled_ward
            combat_log.append(f"🛡️ **{acting_char_name}** cast **{eff_spell['name']}**: Granted **+{scaled_ward} Ward**!")
        elif eff_spell.get("grants_temp_hp_pct"):
            for s_tgt in support_targets_resolved:
                _sup_thp = max(4, int(round(_target_max_hp(s_tgt) * float(eff_spell["grants_temp_hp_pct"]) * sup_emp_mult * cm_barrier_mult * shield_mult)))
                s_tgt["temp_hp"] = max(int(s_tgt.get("temp_hp", 0) or 0), _sup_thp)
                total_sup_buff_threat += _sup_thp

        if eff_spell.get("cleanses_party"):
            for s_tgt in support_targets_resolved:
                _strip_negative_statuses(s_tgt, all_negative=True)
            total_sup_buff_threat += 12
        elif eff_spell.get("cleanses") or eff_spell.get("cleanses_debuff"):
            for s_tgt in support_targets_resolved:
                _strip_negative_statuses(s_tgt, all_negative=False)
            total_sup_buff_threat += 10

        if eff_spell.get("enters_stealth") or eff_spell.get("grants_stealth"):
            for s_tgt in support_targets_resolved:
                apply_status_effect(s_tgt, "Hidden in Shadows [2 turns]", source="support_spell")
            if isinstance(session, dict):
                set_actor_combat_vanished(session, True, user_id=acting_user_id, also_set_hidden=False)
            total_sup_buff_threat += 8

        if eff_spell.get("self_status_ailment"):
            apply_status_effect(acting_char_data, str(eff_spell["self_status_ailment"]), source="support_spell")
        if eff_spell.get("mono_attribute_buff"):
            brk_eff = float(eff_spell.get("break_efficiency_bonus") or 0.0) + float(t_mods.get("mono_attr_buff_bonus") or 0.0)
            brk_pct = int(round(brk_eff * 100))
            apply_status_effect(
                acting_char_data,
                {
                    "name": f"Harmony ({eff_spell['mono_attribute_buff'].title()})",
                    "category": "buff",
                    "duration": 2 + lingering_dur_bonus,
                    "remaining_duration": 2 + lingering_dur_bonus,
                    "source": "support_spell",
                    "metadata": {
                        "break_efficiency_bonus": round(brk_eff, 4),
                        "raw_tag": f"Harmony ({eff_spell['mono_attribute_buff'].title()}) [+{brk_pct}% Break] [{2 + lingering_dur_bonus} turns]",
                    },
                },
                source="support_spell",
            )
            total_sup_buff_threat += 12

        # Elemental Imbue (11-element weapon & catalyst alignment for non-awakened spellbook spells)
        if eff_spell.get("imbue_turns") and not eff_spell.get("is_awakened_innate"):
            raw_imb = str(action.get("imbue_element") or "").strip().lower()
            if not raw_imb:
                if spell_sys_mode == "tech_protocol":
                    raw_imb = "electric"
                elif eff_catalyst_elems:
                    raw_imb = next(iter(sorted(eff_catalyst_elems)))
                else:
                    raw_imb = str(eff_spell.get("default_imbue_element") or "arcane")
            imb_elem = resolve_canonical_element(raw_imb)
            imb_dur = max(1, int(eff_spell.get("imbue_turns") or eff_spell.get("duration") or 3) + cm_status_dur_delta + lingering_dur_bonus)
            dur_u = "turn" if imb_dur == 1 else "turns"
            for s_tgt in support_targets_resolved:
                s_tgt["status_effects"] = [
                    s for s in (s_tgt.get("status_effects") or [])
                    if not is_weapon_coating_status(s)
                ]
                s_tgt["weapon_coating"] = {
                    "element": imb_elem,
                    "rounds": imb_dur,
                    "convert_pct": 1.0,
                    "applied_this_round": True,
                }
                s_tgt["catalyst_imbue_element"] = imb_elem
                apply_status_effect(s_tgt, f"{imb_elem.title()} Coating [{imb_dur} {dur_u}]", source="elemental_imbue")
            total_sup_buff_threat += 15
            combat_log.append(f"🌀 **{acting_char_name}** imbued **{imb_elem.title()}** energy for {imb_dur} turns!")

        if eff_spell.get("heal_self_pct") or eff_spell.get("heals_party_pct"):
            _hp_pct_s = float(eff_spell.get("heals_party_pct") or eff_spell.get("heal_self_pct") or 0.25)
            for s_tgt in support_targets_resolved:
                t_max = _target_max_hp(s_tgt)
                heal_val = max(4, int(round(t_max * _hp_pct_s * sup_emp_mult * cm_heal_mult)))
                if not action.get("is_lethal_overdraw"):
                    old_h = int(s_tgt.get("hp", 0) or 0)
                    s_tgt["hp"] = min(t_max, old_h + heal_val)
                    gained_h = max(0, s_tgt["hp"] - old_h)
                    total_sup_heal += gained_h
                    t_nm = str(s_tgt.get("name") or "")
                    if t_nm in player_heal_by_name or s_tgt is acting_char_data:
                        player_heal_by_name[t_nm or acting_char_name] = player_heal_by_name.get(t_nm or acting_char_name, 0) + gained_h
            combat_log.append(f"💚 **{acting_char_name}** invoked **{eff_spell['name']}**: Restored vitality!")
        elif "heal_amount" in eff_spell or eff_spell.get("party_heal_amount"):
            heal_spec = dict(eff_spell)
            if "heal_amount" not in heal_spec:
                heal_spec["heal_amount"] = int(eff_spell.get("party_heal_amount") or 0)
            last_heal_disp = 0
            for s_tgt in support_targets_resolved:
                t_max = _target_max_hp(s_tgt)
                base_hybrid = compute_hybrid_spell_heal(heal_spec, t_max, eff_caster_matk)
                heal_val = max(1, int(round(base_hybrid * sup_emp_mult * cm_heal_mult)))
                if tier == "crit_success":
                    heal_val = int(round(heal_val * 1.4))
                last_heal_disp = heal_val
                old_h = int(s_tgt.get("hp", 0) or 0)
                s_tgt["hp"] = min(t_max, old_h + heal_val)
                gained_h = max(0, s_tgt["hp"] - old_h)
                total_sup_heal += gained_h
                t_nm = str(s_tgt.get("name") or "")
                if t_nm in player_heal_by_name or s_tgt is acting_char_data:
                    player_heal_by_name[t_nm or acting_char_name] = player_heal_by_name.get(t_nm or acting_char_name, 0) + gained_h
            combat_log.append(f"💚 **{acting_char_name}** cast **{eff_spell['name']}**: Restored **{last_heal_disp} HP**.")

            # Twinned on single-target Bastion heal/ward: echo 50% onto second living non-summon ally (never dead ally, never over max_hp)
            if "twinned" in spell_runes and not is_aoe_party:
                secondary_allies = [a for a in non_summon_living_allies if a is not support_targets_resolved[0] and int(a.get("hp", 0) or 0) > 0]
                if secondary_allies:
                    echo_ally = min(secondary_allies, key=lambda a: float(a.get("hp", 0) or 0) / float(_target_max_hp(a)))
                    e_max = _target_max_hp(echo_ally)
                    echo_heal = max(1, int(round(last_heal_disp * 0.50)))
                    old_eh = int(echo_ally.get("hp", 0) or 0)
                    echo_ally["hp"] = min(e_max, old_eh + echo_heal)
                    gained_eh = max(0, echo_ally["hp"] - old_eh)
                    total_sup_heal += gained_eh
                    e_nm = str(echo_ally.get("name") or "")
                    if e_nm in player_heal_by_name:
                        player_heal_by_name[e_nm] = player_heal_by_name.get(e_nm, 0) + gained_eh
                    combat_log.append(f"✨ **Twinned** echo healed **{e_nm or 'Ally'}** for **+{gained_eh} HP**!")
        elif "mp_amount" in eff_spell:
            mp_gain = int(round(int(eff_spell["mp_amount"]) * emp_mult * empowered_rune_mult))
            acting_char_data["mp"] = min(_eff_max_mp, int(acting_char_data.get("mp", 0) or 0) + mp_gain)
            player_mp_change_by_name[acting_char_name] = player_mp_change_by_name.get(acting_char_name, 0) + mp_gain
            total_sup_buff_threat += max(10, mp_gain // 2)
            combat_log.append(f"💙 **{acting_char_name}** cast **{eff_spell['name']}**: Restored **{mp_gain} MP**.")
        if (eff_spell.get("buff_pct") or eff_spell.get("status_ailment")) and (not eff_spell.get("imbue_turns") or eff_spell.get("is_awakened_innate")):
            buff_tag = str(eff_spell.get("status_ailment") or ("Harmonic Boost" if eff_spell.get("mono_attribute_buff") else "Fortified"))
            dur = max(1, int(eff_spell.get("duration", 2) or 2) + cm_status_dur_delta + lingering_dur_bonus)
            raw_bpct = float(eff_spell.get("buff_pct", 0.15) or 0.15)
            if eff_spell.get("mono_attribute_buff") and t_mods.get("mono_attr_buff_bonus"):
                raw_bpct += float(t_mods["mono_attr_buff_bonus"])
            buff_pct = int(round(raw_bpct * sup_emp_mult * cm_buff_mult * 100))
            stat_t = str(eff_spell.get("stat_target") or "DEF").upper()
            buff_str = _format_scaled_status_tag(buff_tag, dur=dur, stat_target=stat_t, pct_val=buff_pct)
            for s_tgt in support_targets_resolved:
                apply_status_effect(s_tgt, buff_str, source="support_spell")
            total_sup_buff_threat += max(10, buff_pct)
            combat_log.append(f"✨ **{acting_char_name}** cast **{eff_spell['name']}**: Granted **+{buff_pct}% {stat_t}** for {dur} turns.")

        # Twinned on single-target Bastion ward-only spells (when not already handled inside heal_amount branch)
        if "twinned" in spell_runes and not is_aoe_party and raw_ward_amt > 0 and "heal_amount" not in eff_spell:
            secondary_allies = [a for a in non_summon_living_allies if a is not support_targets_resolved[0] and int(a.get("hp", 0) or 0) > 0]
            if secondary_allies:
                echo_ally = min(secondary_allies, key=lambda a: float(a.get("hp", 0) or 0) / float(_target_max_hp(a)))
                echo_ward = max(1, int(round(raw_ward_amt * sup_emp_mult * cm_barrier_mult * shield_mult * 0.50)))
                echo_ally["temp_hp"] = max(int(echo_ally.get("temp_hp", 0) or 0), echo_ward)
                total_sup_buff_threat += echo_ward
                combat_log.append(f"✨ **Twinned** echo shielded **{echo_ally.get('name', 'Ally')}** with **+{echo_ward} Ward**!")

        all_eids = [str(e.get("id") or e.get("name")) for e in enemies if int(e.get("hp", 0) or 0) > 0]
        if all_eids:
            if total_sup_heal > 0:
                update_threat_on_action(
                    threat_matrix,
                    str(acting_char_name),
                    "heal",
                    [],
                    all_eids,
                    effective_healing=int(total_sup_heal),
                    sticky_taunts=sticky_taunts,
                )
            elif total_sup_buff_threat > 0:
                update_threat_on_action(
                    threat_matrix,
                    str(acting_char_name),
                    "buff",
                    [],
                    all_eids,
                    effective_healing=int(total_sup_buff_threat),
                    sticky_taunts=sticky_taunts,
                )

    elif discipline == "curse":
        debuff_tag = str(eff_spell.get("status_ailment") or "Weakened")
        dur = max(1, int(eff_spell.get("duration", 2) or 2) + cm_status_dur_delta + lingering_dur_bonus)
        if target_type != "aoe" and tier in ("fail", "failure", "crit_fail"):
            combat_log.append(f"💨 **{acting_char_name}** cast **{eff_spell['name']}** on **{target_enemy['name']}**, but the hex missed!")
        else:
            tier_curse_mult = 1.25 if tier == "crit_success" else (glance_floor if (target_type == "aoe" and tier in ("fail", "failure", "crit_fail")) else 1.0)
            st_pot_mult = 1.0 + max(0.0, float(player_attrs.get("status_potency_pct", player_attrs.get("spell_status_potency", 0.0)) or 0.0))
            debuff_pct = max(
                1,
                min(
                    50,
                    int(round(float(eff_spell.get("debuff_pct", 0.15) or 0.15) * emp_mult * empowered_rune_mult * cm_buff_mult * tier_curse_mult * st_pot_mult * 100)),
                ),
            )
            dot_val = 0
            if eff_spell.get("dot_damage"):
                dot_val = max(1, int(round(float(eff_spell["dot_damage"]) * emp_mult * empowered_rune_mult * cm_power_mult * tier_curse_mult * st_pot_mult)))
            init_pen = int(round(float(eff_spell.get("init_penalty", 0) or 0) * cm_buff_mult))
            stat_t = str(eff_spell.get("stat_target") or "ATK").upper()
            eff_str = _format_scaled_status_tag(
                debuff_tag,
                dur=dur,
                stat_target=stat_t,
                pct_val=-debuff_pct,
                dot_dmg=dot_val,
                init_penalty=init_pen,
            )

            curse_targets = [m for m in enemies if int(m.get("hp", 0) or 0) > 0] if target_type == "aoe" else ([target_enemy] if int(target_enemy.get("hp", 0) or 0) > 0 else [])
            cursed_eids: List[str] = []
            for m in curse_targets:
                _, m_attrs = _build_enemy_attrs(m)
                inflicted = apply_status_with_boss_surge(
                    m,
                    m_attrs,
                    eff_str,
                    boss_telegraph_state,
                    combat_log,
                    use_try_inflict=True,
                    source="curse_spell",
                    rng=_sig_rng,
                    source_attrs=player_attrs,
                )
                if inflicted:
                    cursed_eids.append(str(m.get("id") or m.get("name")))
                    if eff_spell.get("leech_pct") and dot_val > 0:
                        siphon_hp = max(1, int(round(dot_val * float(eff_spell["leech_pct"]))))
                        old_ch = int(acting_char_data.get("hp", 0) or 0)
                        acting_char_data["hp"] = min(_eff_max_hp, old_ch + siphon_hp)
                        gained_ch = acting_char_data["hp"] - old_ch
                        if gained_ch > 0:
                            player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + gained_ch

            if target_type == "aoe":
                combat_log.append(
                    f"💀 **{acting_char_name}** cast **{eff_spell['name']}** over all enemies: Inflicted **-{debuff_pct}% {stat_t}** for {dur} turns."
                )
            else:
                combat_log.append(
                    f"💀 **{acting_char_name}** cast **{eff_spell['name']}** on **{target_enemy['name']}**: Inflicted **-{debuff_pct}% {stat_t}** for {dur} turns."
                )
                # Twinned on single-target Bane curses: 50% echo onto a second living enemy
                if "twinned" in spell_runes:
                    sec_foes = [m for m in enemies if m is not target_enemy and int(m.get("hp", 0) or 0) > 0]
                    if sec_foes:
                        m2 = sec_foes[0]
                        _, m2_attrs = _build_enemy_attrs(m2)
                        echo_pct = max(1, int(round(debuff_pct * 0.50)))
                        echo_dot = max(1, int(round(dot_val * 0.50))) if dot_val > 0 else 0
                        echo_str = _format_scaled_status_tag(
                            debuff_tag,
                            dur=dur,
                            stat_target=stat_t,
                            pct_val=-echo_pct,
                            dot_dmg=echo_dot,
                            init_penalty=int(round(init_pen * 0.50)) if init_pen else 0,
                        )
                        if apply_status_with_boss_surge(
                            m2,
                            m2_attrs,
                            echo_str,
                            boss_telegraph_state,
                            combat_log,
                            use_try_inflict=True,
                            source="curse_twinned",
                            rng=_sig_rng,
                            source_attrs=player_attrs,
                        ):
                            cursed_eids.append(str(m2.get("id") or m2.get("name")))
                            combat_log.append(f"✨ **Twinned** hex echoed onto **{m2['name']}**!")

            all_eids = [str(e.get("id") or e.get("name")) for e in enemies if int(e.get("hp", 0) or 0) > 0]
            if cursed_eids and all_eids:
                update_threat_on_action(
                    threat_matrix,
                    str(acting_char_name),
                    "debuff",
                    cursed_eids,
                    all_eids,
                    damage_dealt=max(10, debuff_pct),
                    sticky_taunts=sticky_taunts,
                )

    elif discipline == "summon":
        template_key = eff_spell.get("summon_template", "spirit_wolf")
        template = SUMMON_TEMPLATES.get(template_key, SUMMON_TEMPLATES["spirit_wolf"])
        s_count = int(eff_spell.get("summon_count", template.get("count", 1)) or 1)
        base_s_dur = int(eff_spell.get("summon_duration", template.get("duration", 3)) or 3)
        s_dur = max(1, base_s_dur + cm_summon_dur_delta + lingering_dur_bonus)
        s_arch = eff_spell.get("summon_archetype", template.get("archetype", "Skirmisher"))
        c_lvl = caster_level
        raw_s_hp = int(template.get("base_hp", 20)) + (c_lvl * int(template.get("hp_per_level", 5)))
        summon_scale = cm_summon_mult * empowered_rune_mult * emp_mult
        s_hp = max(1, int(round(raw_s_hp * summon_scale)))
        s_mp = int(template.get("max_mp", 25) or 25)
        s_name = template.get("name", "Summoned Minion")
        stat_weights = template.get("stat_weights")
        _s_stat_fb = min(10, 3 + max(0, (c_lvl - 1) // 5))
        base_stats = (
            dict(stat_weights)
            if isinstance(stat_weights, dict)
            else {
                "STR": _s_stat_fb, "AGI": _s_stat_fb, "INT": _s_stat_fb,
                "PER": _s_stat_fb, "END": _s_stat_fb, "CHA": 1, "LUK": 1,
            }
        )
        tmpl_loadout = template.get("combat_loadout")
        for idx in range(s_count):
            minion_name = f"{s_name} #{idx+1}" if s_count > 1 else s_name
            summon_npc: Dict[str, Any] = {
                "name": minion_name,
                "archetype": s_arch,
                "combat_role": template.get("combat_role") or s_arch,
                "level": c_lvl,
                "hp": s_hp,
                "max_hp": s_hp,
                "mp": s_mp,
                "max_mp": s_mp,
                "summon_duration": s_dur,
                "summon_atk_mult": round(summon_scale, 4),
                "summon_shred_mult": round(cm_shred_mult, 4),
                "cast_mode": cast_mode_key,
                "is_summon": True,
                "stats": dict(base_stats),
            }
            if template.get("element"):
                summon_npc["element"] = str(template["element"])
            if template.get("spirit_court"):
                summon_npc["spirit_court"] = str(template["spirit_court"])
            if isinstance(tmpl_loadout, list) and tmpl_loadout:
                summon_npc["combat_loadout"] = [dict(sk) for sk in tmpl_loadout]
            current_npcs.append(summon_npc)
            living_allies.append(summon_npc)
        combat_log.append(f"🔮 **{acting_char_name}** cast **{eff_spell['name']}**: Summoned **{s_count}x {s_name}** for {s_dur} turns!")

        if is_anom_combat and template.get("spirit_court") and target_enemy and int(target_enemy.get("hp", 0) or 0) > 0:
            sc_elem = normalize_anomalous_attribute(str(template.get("element") or sp_elem_raw or "aether"), fallback="aether")
            sc_shred_base = max(1, int(round(15 * cm_shred_mult)))
            sc_shred_val, sc_attr_val = pre_mark_fn(target_enemy, sc_shred_base, sc_elem)
            if sc_shred_val > 0:
                post_resolve_fn(target_enemy, sc_shred_val, sc_attr_val)
                combat_log.append(f"🦊 **{s_name}**'s manifestation rattled **{target_enemy['name']}**'s Stability!")

        all_eids = [str(e.get("id") or e.get("name")) for e in enemies if int(e.get("hp", 0) or 0) > 0]
        if all_eids:
            update_threat_on_action(
                threat_matrix,
                str(acting_char_name),
                "summon",
                all_eids,
                all_eids,
                damage_dealt=max(12, (s_hp * s_count) // 4),
                sticky_taunts=sticky_taunts,
            )

    ctx.pop("_spell_off_weakness_shred_mult", None)
    ctx.pop("_spell_is_pact_skill", None)

    # Anomalous Medium Loops & Resonance Focus (Light/Heavy innate casts)
    if is_anom_combat:
        slot_tier_low = str(eff_spell.get("slot_tier") or "").strip().lower()
        if p_med == "ordnance_imbuement" and slot_tier_low in ("light", "heavy") and eff_spell.get("imbue_turns"):
            imb_ord_dur = max(1, int(eff_spell.get("imbue_turns") or 2) + int(t_mods.get("extra_imbue_turns") or 0))
            dur_u_ord = "turn" if imb_ord_dur == 1 else "turns"
            acting_char_data["status_effects"] = [
                s for s in (acting_char_data.get("status_effects") or ())
                if not is_weapon_coating_status(s)
            ]
            acting_char_data["weapon_coating"] = {
                "element": p_attr,
                "rounds": imb_ord_dur,
                "convert_pct": 1.0,
                "applied_this_round": True,
                "source": "ordnance_imbuement",
            }
            apply_status_effect(acting_char_data, f"{p_attr.title()} Coating [{imb_ord_dur} {dur_u_ord}]", source="ordnance_imbuement")
            ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data.get("status_effects") or [])
            ctx.setdefault("player_status_replace_names", set()).add(acting_char_name)
            combat_log.append(f"🔫 **{acting_char_name}**'s **Ordnance Imbuement** charged weapon rounds with **{p_attr.title()}** ({imb_ord_dur}t)!")

        if p_med == "somatic_overdrive" and slot_tier_low in ("light", "heavy") and eff_spell.get("somatic_buff_turns"):
            som_turns = max(1, int(eff_spell.get("somatic_buff_turns") or 1))
            som_dur = som_turns + 1  # Survives round-end tick so Turn+1 melee follow-up & EVA stance stay active
            som_eva = 10 + int(round(float(t_mods.get("stance_eva_bonus") or 0.0) * 100))
            dur_u_som = "turn" if som_dur == 1 else "turns"
            apply_status_effect(
                acting_char_data,
                f"Somatic Overdrive [+{som_eva} EVA] [+10% ATK] [{som_dur} {dur_u_som}]",
                source="somatic_overdrive",
            )
            ctx.setdefault("player_status_sync_by_name", {})[acting_char_name] = list(acting_char_data.get("status_effects") or [])
            ctx.setdefault("player_status_replace_names", set()).add(acting_char_name)
            combat_log.append(f"🥋 **{acting_char_name}** entered **Somatic Overdrive** (+{som_eva}% EVA, melee synergy)!")

        if p_med == "direct_manifestation" and eff_spell.get("is_awakened_innate"):
            cur_f = max(0, min(3, int(acting_char_data.get("resonance_focus") or 0)))
            new_f = min(3, cur_f + 1)
            acting_char_data["resonance_focus"] = new_f
            if isinstance(session, dict):
                session.setdefault("_resonance_focus", {})[str(acting_user_id or acting_char_name)] = new_f
            combat_log.append(f"🔮 **{acting_char_name}**'s **Resonance Focus** rose to **{new_f}/3**!")

        # Anomalous High School public/campus loud Overdrive witness panic check (Quick Pulse / Standard stay discreet)
        if (
            cast_mode_key == "overcast"
            and not is_awk_basic
            and not eff_spell.get("is_pact_skill")
            and not eff_spell.get("is_ultimate")
            and isinstance(session, dict)
            and scenario_data.is_anomalous_high_school_scenario(scen_sp)
        ):
            is_sparring_bout = any(isinstance(e, dict) and e.get("sparring") for e in enemies)
            loc_low = " ".join(
                str(session.get(k) or "")
                for k in ("current_node_id", "current_location", "location", "focal_point")
            ).strip().lower()
            on_campus = any(
                w in loc_low
                for w in ("school", "academy", "campus", "classroom", "hallway", "courtyard", "cafeteria", "gym")
            )
            if on_campus and not is_sparring_bout:
                from mechanics.characters.rosters.anomalous_npc_tags import TAG_CIVILIAN, classify_anomalous_npc_tag

                sess_id_sc = int(session.get("id") or ctx.get("sess_id_cbt") or 0)
                civ_witnesses = [
                    n for n in (current_npcs or [])
                    if isinstance(n, dict) and classify_anomalous_npc_tag(n, session_id=sess_id_sc, scen_key=scen_sp) == TAG_CIVILIAN
                ]
                if civ_witnesses:
                    panic_ev = {
                        "type": "school_civilian_panic",
                        "actor": acting_char_name,
                        "skill_name": str(eff_spell.get("name") or ""),
                        "cast_mode": "overcast",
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
                        f"😱 **CAMPUS WITNESS PANIC!** Unawakened bystanders recoiled in alarm at **{acting_char_name}**'s unmasked **Overdrive**!"
                    )

    # Universal Post-Cast Metamagic Runes: cleansing, warded, decoy (all disciplines)
    primary_cleanse_target = support_targets_resolved[0] if (discipline == "support" and len(support_targets_resolved) == 1) else acting_char_data
    if "cleansing" in spell_runes or eff_spell.get("cleanses_debuff"):
        if not (discipline == "support" and (eff_spell.get("cleanses") or eff_spell.get("cleanses_debuff") or eff_spell.get("cleanses_party"))):
            cleansed_list = _strip_negative_statuses(primary_cleanse_target, all_negative=False)
            if cleansed_list:
                combat_log.append(f"✨ **{primary_cleanse_target.get('name', acting_char_name)}** cleansed **{cleansed_list[0]}**!")
    elif eff_spell.get("cleanses_party") and discipline != "support":
        cleansed_all = _strip_negative_statuses(acting_char_data, all_negative=True)
        if cleansed_all:
            combat_log.append(f"✨ **{acting_char_name}**'s Entity Covenant purged negative afflictions!")

    if "warded" in spell_runes:
        sp_tier_w = int(eff_spell.get("tier") or 3)
        base_ward = {3: 15, 2: 25, 1: 40}.get(sp_tier_w, 15)
        ward_hp = max(1, int(round(base_ward * cm_barrier_mult * empowered_rune_mult * shield_mult)))
        ward_target = support_targets_resolved[0] if (discipline == "support" and len(support_targets_resolved) == 1) else acting_char_data
        ward_target["temp_hp"] = max(int(ward_target.get("temp_hp", 0) or 0), ward_hp)
        combat_log.append(f"🛡️ **{ward_target.get('name', acting_char_name)}** gained a **+{ward_hp} Ward** barrier!")

    if "decoy" in spell_runes:
        decoy_dur = 2 + lingering_dur_bonus
        decoy_u = "turn" if decoy_dur == 1 else "turns"
        apply_status_effect(acting_char_data, f"Mirage Decoy [{decoy_dur} {decoy_u}]", source="decoy_rune")
        combat_log.append(f"🪞 **{acting_char_name}** conjured a **Mirage Decoy** ({decoy_dur}t)!")
