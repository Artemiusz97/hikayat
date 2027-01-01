"""mechanics/combat/round_engine.py

Dynamic-Initiative interleaved combat round engine:
- Bridges Task 3's CombatContext / CombatScenarioAdapter (`on_round_start`, `on_attack_hit`).
- Interleaves all living players, allies/constructs, and enemies by Dynamic Initiative.
- Re-sorts the remaining unacted queue mid-round whenever `Haste`, `Slowed`,
  `Crippled`, `Staggered`, or any initiative-altering status lands.
- Preserves solo 1vN 2-direct-strike cap, 2-turn boss telegraph release at `-25`,
  and contested-AGI `flee` early round termination at `+20`.
- Exposes explicit extension hooks for cover/posture (Task 9), `quick_belt_item`
  (`+100` priority, Task 14), and pre-lethal companion intercept (Task 13).
- Ticks round-end DoTs, timers, cooldowns, and `hp_regen`/`mp_regen` into `VitalsLedger`.
"""
from __future__ import annotations

import copy
import random
from typing import Any, Callable, Dict, List, Mapping, Optional, Set

from .ally_turn import resolve_ally_step
from .attributes import calculate_combat_attributes
from .bridge import CombatContext, emit_combat_event, gather_combat_context, get_scenario_adapter
from .bridges.spatial_bridge import LOUD_COMBAT_NOISE_THRESHOLD, resolve_actor_posture_state
from .enemy_turn import _build_pre_lethal_callback, resolve_enemy_step
from .initiative import (
    ACTION_PRIORITY,
    SIDE_RANK,
    compute_initiative_score,
    get_action_priority,
    sort_turn_queue,
)
from .loadouts import tick_combatant_cooldowns
from .player_turn import resolve_player_step
from .status_effects import (
    HARD_CC_NAMES,
    extract_status_effect_modifiers,
    get_status_stat_modifiers,
    hydrate_weapon_coating,
    is_weapon_coating_status,
    lookup_status_registry_entry,
    tick_status_instance_timers,
)
from .targeting import arm_boss_telegraph, populate_enemy_hud_telemetry
from .types import get_combatant_stat
from .vitals_ledger import VitalsLedgerEntry, record_vitals_event

_RESORT_TRIGGER_STATUSES: frozenset[str] = frozenset({
    "haste",
    "slowed",
    "crippled",
    "staggered",
    "surprised",
})


def evaluate_pre_lethal_hooks(
    target: Dict[str, Any],
    incoming_dmg: int,
    attacker: Optional[Dict[str, Any]],
    ctx: Dict[str, Any],
) -> tuple[int, Optional[int], Optional[str]]:
    """Evaluate pre-lethal damage hooks (e.g. Task 13 Devoted Guardian Intercept) before HP hits 0.

    Returns `(adjusted_damage, floor_hp_override, log_message)`.
    """
    if not isinstance(target, dict) or incoming_dmg <= 0:
        return incoming_dmg, None, None
    curr_hp = int(target.get("hp", target.get("max_hp", 100)) or 0)
    curr_temp = int(target.get("temp_hp", 0) or 0)
    if curr_hp <= 0 or (curr_hp + curr_temp - incoming_dmg) > 0:
        return incoming_dmg, None, None

    hooks: List[Callable[..., Any]] = []
    direct_hook = ctx.get("pre_lethal_hook")
    if callable(direct_hook):
        hooks.append(direct_hook)

    combat_ctx = ctx.get("combat_context")
    if isinstance(combat_ctx, CombatContext) and isinstance(combat_ctx.companion_perks, Mapping):
        perks = combat_ctx.companion_perks
        for single_key in ("pre_lethal_hook", "guardian_intercept"):
            fn = perks.get(single_key)
            if callable(fn):
                hooks.append(fn)
        multi = perks.get("pre_lethal_hooks")
        if isinstance(multi, (list, tuple)):
            for fn in multi:
                if callable(fn):
                    hooks.append(fn)

    adj_dmg = int(incoming_dmg)
    floor_hp: Optional[int] = None
    messages: List[str] = []
    for hook in hooks:
        res = hook(target, adj_dmg, attacker, ctx)
        if isinstance(res, dict):
            if res.get("damage") is not None:
                adj_dmg = max(0, int(res["damage"]))
            if res.get("floor_hp") is not None:
                f_val = max(0, int(res["floor_hp"]))
                floor_hp = f_val if floor_hp is None else max(floor_hp, f_val)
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
            msg = str(res.get("message") or "").strip()
            if msg:
                messages.append(msg)
        elif isinstance(res, (int, float)) and not isinstance(res, bool):
            adj_dmg = max(0, int(res))

    return adj_dmg, floor_hp, (" ".join(messages) if messages else None)


def _is_enemy_incapacitated(enemy: Mapping[str, Any], surrendered_names: Set[str]) -> bool:
    if int(enemy.get("hp", 0) or 0) <= 0:
        return True
    if enemy.get("is_subdued") and not enemy.get("requires_non_lethal_subdue"):
        return True
    e_name = enemy.get("name")
    if e_name and e_name in surrendered_names:
        return True
    return False


def _active_hard_cc_set(enemy: Mapping[str, Any]) -> frozenset[str]:
    names: Set[str] = set()
    for eff in enemy.get("status_effects") or ():
        nm = extract_status_effect_modifiers(eff)["name"]
        reg = lookup_status_registry_entry(nm)
        if nm in HARD_CC_NAMES or (reg and reg.get("hard_cc")):
            names.add(nm)
    return frozenset(names)


def _maybe_trigger_synergy_followup(
    ctx: Dict[str, Any],
    player_actor: Dict[str, Any],
    step_res: Any,
    pre_cc_by_enemy: Dict[int, frozenset[str]],
) -> None:
    if ctx.get("fled_battle"):
        return
    combat_ctx = ctx.get("combat_context")
    if not isinstance(combat_ctx, CombatContext) or not isinstance(combat_ctx.companion_perks, Mapping):
        return
    synergy_fn = combat_ctx.companion_perks.get("synergy_followup")
    if not callable(synergy_fn):
        return

    tier_val = str(step_res.get("tier") or "") if isinstance(step_res, dict) else ""
    enemies = [e for e in (ctx.get("enemies") or ()) if isinstance(e, dict)]
    cc_target: Optional[Dict[str, Any]] = None
    for enemy in enemies:
        after_cc = _active_hard_cc_set(enemy)
        before_cc = pre_cc_by_enemy.get(id(enemy), frozenset())
        if after_cc - before_cc:
            cc_target = enemy
            break

    trigger_reason = ""
    if tier_val == "crit_success":
        trigger_reason = "crit_success"
    elif cc_target is not None:
        trigger_reason = "hard_cc"
    if not trigger_reason:
        return

    target_enemy = cc_target
    if target_enemy is None and isinstance(step_res, dict) and step_res.get("target"):
        t_low = str(step_res["target"]).strip().lower()
        target_enemy = next(
            (e for e in enemies if str(e.get("name") or "").strip().lower() == t_low and int(e.get("hp", 0) or 0) > 0),
            None,
        )
    synergy_fn(ctx, player_actor, target_enemy, trigger_reason)


def _snapshot_actor_init_state(actor: Mapping[str, Any]) -> tuple[int, frozenset[str]]:
    init_mod = int(round(get_status_stat_modifiers(dict(actor)).get("init_flat", 0.0)))
    names: Set[str] = set()
    for eff in actor.get("status_effects") or ():
        nm = extract_status_effect_modifiers(eff)["name"]
        if nm in _RESORT_TRIGGER_STATUSES:
            names.add(nm)
    return init_mod, frozenset(names)


def _resolve_actor_for_init(
    actor: Dict[str, Any],
    *,
    side: str,
    session: Any,
    scen_cbt: str,
    sess_id_cbt: int,
    round_num: int = 1,
) -> Dict[str, Any]:
    """Return a lightweight view containing effective AGI/PER, gear_init_mod, and Phantom R1 surge."""
    view: Dict[str, Any] = dict(actor)
    if side in ("player", "ally"):
        if side == "ally" and (actor.get("is_summon") or actor.get("is_autonomous_construct")):
            return view
        eq_list: List[Dict[str, Any]] = []
        if side == "player" and isinstance(session, dict):
            uid = actor.get("user_id")
            pre_eq = session.get("_preloaded_equipment_by_uid")
            eq_dict: Dict[str, Any] = {}
            if uid and isinstance(pre_eq, dict):
                try:
                    eq_dict = pre_eq.get(int(uid)) or {}
                except (TypeError, ValueError):
                    eq_dict = {}
            if eq_dict:
                eq_list = [v for v in eq_dict.values() if isinstance(v, dict)]
        elif side == "ally":
            raw_eq = actor.get("equipped_items") if actor.get("equipped_items") is not None else actor.get("equipped")
            if isinstance(raw_eq, Mapping):
                eq_list = [dict(v) for v in raw_eq.values() if isinstance(v, Mapping)]
            elif isinstance(raw_eq, (list, tuple)):
                eq_list = [dict(v) for v in raw_eq if isinstance(v, Mapping)]
        attrs = calculate_combat_attributes(
            actor,
            eq_list,
            scenario=scen_cbt,
            allow_non_combat=True,
            session_id=sess_id_cbt,
            actor_role="player" if side == "player" else "companion",
        )
        view["effective_agi"] = int(attrs.get("agi", get_combatant_stat(actor, "AGI", 3)))
        view["effective_per"] = int(attrs.get("per", get_combatant_stat(actor, "PER", 3)))
        init_bp_flat = int(attrs.get("init_bp_flat", 0) or 0)
        enc_init_pen = int(attrs.get("encumbrance_init_penalty", 0) or 0)
        r1_bonus = (
            int(attrs.get("round1_init_flat", 0) or 0)
            if (side == "player" and int(round_num or 1) <= 1)
            else 0
        )
        view["gear_init_mod"] = int(attrs.get("gear_init_mod", 0) or 0) + init_bp_flat + r1_bonus + enc_init_pen
        return view
    return view


def _resolve_context_init_mod(
    actor: Mapping[str, Any],
    combat_ctx: Optional[CombatContext],
    *,
    session: Any = None,
) -> int:
    mod = int(actor.get("context_init_mod", 0) or 0)
    name = str(actor.get("name") or "").strip()
    tracked_posture = False
    if isinstance(combat_ctx, CombatContext):
        posture_map = combat_ctx.extra.get("posture_by_actor")
        if name and isinstance(posture_map, Mapping) and name in posture_map:
            tracked_posture = True
        if name and isinstance(combat_ctx.actor_stat_deltas.get(name), Mapping):
            mod += int(combat_ctx.actor_stat_deltas[name].get("init_mod", 0) or 0)
    if not tracked_posture:
        mod += int(resolve_actor_posture_state(session if isinstance(session, Mapping) else None, actor)["init_mod"])
    return mod


def build_round_queue(
    ctx: Dict[str, Any],
    rng: random.Random,
    *,
    armed_prior_ids: Optional[Set[int]] = None,
) -> List[Dict[str, Any]]:
    """Build and sort the Dynamic-Initiative queue for all living actors in `ctx`."""
    session = ctx.get("session")
    scen_cbt = str(ctx.get("scen_cbt") or (session.get("scenario") if isinstance(session, dict) else "fantasy") or "fantasy")
    sess_id_cbt = int(ctx.get("sess_id_cbt") or (session.get("id") if isinstance(session, dict) else 0) or 0)
    combat_ctx = ctx.get("combat_context")
    actions = list(ctx.get("actions") or [])
    player_chars = list(ctx.get("player_chars") or [])
    living_allies = list(ctx.get("living_allies") or [])
    enemies = list(ctx.get("enemies") or [])
    surrendered_names: Set[str] = set(ctx.get("surrendered_enemies") or ())
    armed_ids = armed_prior_ids if armed_prior_ids is not None else set()

    is_ambush_opener = bool(
        isinstance(session, dict)
        and session.get("is_ambush")
        and int(ctx.get("turn_count_cbt") or session.get("combat_turn") or 1) <= 1
    )

    queue: List[Dict[str, Any]] = []
    seen_actor_ids: Set[int] = set()
    player_obj_ids: Set[int] = {id(p) for p in player_chars if isinstance(p, dict)}
    player_user_ids: Set[Any] = {p.get("user_id") for p in player_chars if isinstance(p, dict) and p.get("user_id") is not None}

    # Map player actions to owning player characters
    primary_player = player_chars[0] if player_chars else None
    actions_by_player_id: Dict[int, List[Dict[str, Any]]] = {}
    for idx_act, act in enumerate(actions):
        if not isinstance(act, dict):
            continue
        owner: Optional[Dict[str, Any]] = None
        act_char = act.get("char")
        if isinstance(act_char, dict) and id(act_char) in player_obj_ids:
            owner = act_char
        elif act.get("user_id") is not None:
            owner = next((p for p in player_chars if isinstance(p, dict) and p.get("user_id") == act.get("user_id")), None)
        if owner is None:
            owner = primary_player
        if owner is not None:
            actions_by_player_id.setdefault(id(owner), []).append(act)

    def _enqueue(actor: Dict[str, Any], side: str, action: Optional[Dict[str, Any]] = None, cid_suffix: str = "") -> None:
        if not isinstance(actor, dict) or int(actor.get("hp", 0) or 0) <= 0:
            return
        if side == "enemy" and _is_enemy_incapacitated(actor, surrendered_names):
            return
        init_view = _resolve_actor_for_init(
            actor,
            side=side,
            session=session,
            scen_cbt=scen_cbt,
            sess_id_cbt=sess_id_cbt,
            round_num=int(ctx.get("turn_count_cbt") or (session.get("combat_turn") if isinstance(session, dict) else 1) or 1),
        )
        telegraph_releasing = bool(side == "enemy" and id(actor) in armed_ids)
        action_prio = get_action_priority(
            action,
            side=side,
            combatant=actor,
            telegraph_releasing=telegraph_releasing,
        )
        if is_ambush_opener and side == "player" and action_prio == ACTION_PRIORITY["standard"]:
            action_prio = ACTION_PRIORITY["ambush"]
        status_init_mod, status_names = _snapshot_actor_init_state(actor)
        context_init_mod = _resolve_context_init_mod(actor, combat_ctx, session=session)
        jitter = int(rng.randint(0, 6))
        eff_agi = int(init_view.get("effective_agi") if init_view.get("effective_agi") is not None else get_combatant_stat(init_view, "AGI", 3))
        score = compute_initiative_score(
            init_view,
            action_priority=action_prio,
            status_init_mod=status_init_mod,
            context_init_mod=context_init_mod,
            jitter=jitter,
        )
        base_cid = str(
            actor.get("combatant_id")
            if actor.get("combatant_id") is not None
            else (actor.get("id") if actor.get("id") is not None else (actor.get("name") or f"{side}_{len(queue)}"))
        )
        cid = f"{base_cid}{cid_suffix}"
        queue.append(
            {
                "combatant_id": cid,
                "name": str(actor.get("name") or cid),
                "side": side,
                "side_rank": SIDE_RANK[side],
                "actor": actor,
                "action": action,
                "init_view": init_view,
                "init_score": score,
                "effective_agi": eff_agi,
                "action_priority": action_prio,
                "status_init_mod": status_init_mod,
                "status_names": status_names,
                "context_init_mod": context_init_mod,
                "jitter": jitter,
                "telegraph_releasing": telegraph_releasing,
            }
        )

    for pc in player_chars:
        if not isinstance(pc, dict) or id(pc) in seen_actor_ids:
            continue
        seen_actor_ids.add(id(pc))
        pc_actions = actions_by_player_id.get(id(pc)) or [None]
        for a_idx, act in enumerate(pc_actions):
            _enqueue(pc, "player", action=act, cid_suffix=(f"#act{a_idx}" if a_idx > 0 else ""))

    for ally in living_allies:
        if not isinstance(ally, dict) or id(ally) in seen_actor_ids or id(ally) in player_obj_ids:
            continue
        if ally.get("user_id") is not None and ally.get("user_id") in player_user_ids:
            continue
        seen_actor_ids.add(id(ally))
        _enqueue(ally, "ally")

    for enemy in enemies:
        if not isinstance(enemy, dict) or id(enemy) in seen_actor_ids:
            continue
        seen_actor_ids.add(id(enemy))
        _enqueue(enemy, "enemy")

    return sort_turn_queue(queue)


def _resort_remaining_queue_if_needed(
    remaining_queue: List[Dict[str, Any]],
    ctx: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], bool]:
    changed = bool(ctx.pop("_queue_dirty", False))
    combat_ctx = ctx.get("combat_context")
    for entry in remaining_queue:
        actor = entry["actor"]
        new_init_mod, new_names = _snapshot_actor_init_state(actor)
        new_ctx_mod = _resolve_context_init_mod(actor, combat_ctx, session=ctx.get("session"))
        if (
            new_init_mod != entry["status_init_mod"]
            or new_ctx_mod != entry["context_init_mod"]
            or (new_names - entry["status_names"])
        ):
            changed = True
            entry["status_init_mod"] = new_init_mod
            entry["context_init_mod"] = new_ctx_mod
            entry["status_names"] = new_names
            entry["init_score"] = compute_initiative_score(
                entry["init_view"],
                action_priority=entry["action_priority"],
                status_init_mod=new_init_mod,
                context_init_mod=new_ctx_mod,
                jitter=entry["jitter"],
            )
    if changed:
        return sort_turn_queue(remaining_queue), True
    return remaining_queue, False


def _sync_step_vitals_to_ledger(
    ctx: Dict[str, Any],
    before_snaps: Dict[int, tuple[int, int, int]],
    *,
    actor_label: str,
) -> None:
    """When running standalone (not deferred by precompute), mirror in-step player vitals into VitalsLedger."""
    if ctx.get("_defer_round_end_ledger"):
        return
    ledger: Optional[Dict[int, VitalsLedgerEntry]] = ctx.get("vitals_ledger")
    lid_map: Dict[int, int] = ctx.get("ledger_id_by_char_obj") or {}
    if not isinstance(ledger, dict) or not lid_map:
        return
    for pc in ctx.get("player_chars") or ():
        if not isinstance(pc, dict) or id(pc) not in before_snaps:
            continue
        l_cid = lid_map.get(id(pc))
        if l_cid is None or l_cid not in ledger:
            continue
        b_hp, b_thp, b_mp = before_snaps[id(pc)]
        a_hp = max(0, int(pc.get("hp") if pc.get("hp") is not None else 0))
        a_thp = max(0, int(pc.get("temp_hp") or 0))
        a_mp = max(0, int(pc.get("mp") if pc.get("mp") is not None else 0))
        if a_hp > b_hp:
            record_vitals_event(ledger, l_cid, kind="heal", hp_delta=a_hp - b_hp, actor=actor_label)
        elif a_hp < b_hp or a_thp < b_thp:
            record_vitals_event(
                ledger,
                l_cid,
                kind="damage",
                hp_delta=a_hp - b_hp if a_hp < b_hp else 0,
                temp_hp_delta=a_thp - b_thp if a_thp < b_thp else 0,
                actor=actor_label,
            )
        if a_thp > b_thp:
            record_vitals_event(ledger, l_cid, kind="temp_hp", temp_hp_delta=a_thp, actor=actor_label)
        if a_mp != b_mp:
            record_vitals_event(
                ledger,
                l_cid,
                kind="mp_refund" if a_mp > b_mp else "mp_cost",
                mp_delta=a_mp - b_mp,
                actor=actor_label,
            )


def _dispatch_step_hits_to_adapter(ctx: Dict[str, Any]) -> None:
    hits = ctx.pop("_step_hits", None)
    if not hits:
        return
    adapter = ctx.get("scenario_adapter")
    combat_ctx = ctx.get("combat_context")
    if adapter is None or combat_ctx is None:
        return
    session = ctx.get("session")
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        attacker = hit.get("attacker")
        target = hit.get("target")
        result = dict(hit.get("result") or {})
        if not isinstance(attacker, dict) or not isinstance(target, dict):
            continue
        saved_pips = None
        saved_actor_pips = None
        if hit.get("pips_already_updated"):
            if isinstance(session, dict) and isinstance(session.get("player_resonance_pips"), dict):
                saved_pips = dict(session["player_resonance_pips"])
            if "ult_pips" in attacker:
                saved_actor_pips = attacker["ult_pips"]
        adapter.on_attack_hit(combat_ctx, attacker, target, result)
        if hit.get("pips_already_updated"):
            if saved_pips is not None and isinstance(session, dict):
                session["player_resonance_pips"] = saved_pips
                combat_ctx.extra["player_resonance_pips"] = dict(saved_pips)
            if saved_actor_pips is not None:
                attacker["ult_pips"] = saved_actor_pips


def _get_effective_player_caps(
    player_char: Dict[str, Any],
    ctx: Dict[str, Any],
) -> tuple[int, int, int, int]:
    """Return `(effective_max_hp, effective_max_mp, hp_regen, mp_regen)` for a player character."""
    name = str(player_char.get("name") or "Hero")
    caps_by_name = ctx.get("effective_caps_by_name") if isinstance(ctx.get("effective_caps_by_name"), dict) else {}
    caps_by_cid = ctx.get("effective_caps_by_cid") if isinstance(ctx.get("effective_caps_by_cid"), dict) else {}
    lid_map = ctx.get("ledger_id_by_char_obj") if isinstance(ctx.get("ledger_id_by_char_obj"), dict) else {}
    l_cid = lid_map.get(id(player_char))
    base_max_hp = max(1, int(player_char.get("max_hp") if player_char.get("max_hp") is not None else 100))
    base_max_mp = max(0, int(player_char.get("max_mp") if player_char.get("max_mp") is not None else 50))

    session = ctx.get("session")
    uid = player_char.get("user_id")
    eq_list: List[Dict[str, Any]] = []
    if uid and isinstance(session, dict):
        pre_eq = session.get("_preloaded_equipment_by_uid")
        if isinstance(pre_eq, dict):
            try:
                eq_dict = pre_eq.get(int(uid)) or {}
                eq_list = [v for v in eq_dict.values() if isinstance(v, dict)]
            except (TypeError, ValueError):
                eq_list = []

    hp_regen = 0
    mp_regen = 0
    eff_max_hp = base_max_hp
    eff_max_mp = base_max_mp
    if eq_list or player_char.get("status_effects"):
        sess_id_raw = ctx.get("sess_id_cbt")
        attrs = calculate_combat_attributes(
            player_char,
            eq_list,
            scenario=str(ctx.get("scen_cbt") or "fantasy"),
            allow_non_combat=True,
            session_id=int(sess_id_raw) if sess_id_raw else None,
        )
        eff_max_hp = max(1, int(attrs.get("effective_max_hp") or base_max_hp))
        eff_max_mp = max(0, int(attrs.get("effective_max_mp") if attrs.get("effective_max_mp") is not None else base_max_mp))
        hp_regen = max(0, int(attrs.get("hp_regen", 0) or 0))
        mp_regen = max(0, int(attrs.get("mp_regen", 0) or 0))
    elif l_cid in caps_by_cid:
        eff_max_hp, eff_max_mp = caps_by_cid[l_cid]
    elif name in caps_by_name:
        eff_max_hp, eff_max_mp = caps_by_name[name]

    return int(eff_max_hp), int(eff_max_mp), hp_regen, mp_regen


def _tick_round_end_effects(ctx: Dict[str, Any], acted_cooldown_ids: Set[int]) -> None:
    """Tick DoTs, status timers, remaining cooldowns, and hp_regen/mp_regen into VitalsLedger."""
    player_chars = list(ctx.get("player_chars") or [])
    living_allies = list(ctx.get("living_allies") or [])
    enemies = list(ctx.get("enemies") or [])
    is_non_lethal = bool(ctx.get("is_non_lethal_active"))
    combat_log = ctx.setdefault("combat_log", [])
    ledger: Optional[Dict[int, VitalsLedgerEntry]] = ctx.get("vitals_ledger")
    lid_map: Dict[int, int] = ctx.get("ledger_id_by_char_obj") or {}
    defer_ledger = bool(ctx.get("_defer_round_end_ledger"))
    deferred_events: List[Dict[str, Any]] = ctx.setdefault("_round_end_ledger_events", [])

    seasonal_mods = ctx.get("seasonal_combat_modifiers") if isinstance(ctx.get("seasonal_combat_modifiers"), Mapping) else {}
    weather_arch = str(seasonal_mods.get("weather_archetype") or "")
    register_kill = ctx.get("register_kill")

    # Capture pre-round-end player snapshots when precompute defers ledger application
    if defer_ledger:
        ctx["_in_round_player_snapshots"] = {
            id(pc): (
                max(0, int(pc.get("hp") if pc.get("hp") is not None else 0)),
                max(0, int(pc.get("temp_hp") or 0)),
                max(0, int(pc.get("mp") if pc.get("mp") is not None else 0)),
            )
            for pc in player_chars
            if isinstance(pc, dict)
        }

    all_seen: Set[int] = set()
    player_ids = {id(p) for p in player_chars if isinstance(p, dict)}
    enemy_ids = {id(e) for e in enemies if isinstance(e, dict)}
    surrendered_names: Set[str] = set(ctx.get("surrendered_enemies") or ())
    ordered_actors: List[Dict[str, Any]] = []
    for actor in [*player_chars, *living_allies, *enemies]:
        if isinstance(actor, dict) and id(actor) not in all_seen:
            all_seen.add(id(actor))
            ordered_actors.append(actor)

    for actor in ordered_actors:
        if id(actor) not in acted_cooldown_ids:
            tick_combatant_cooldowns(actor)

        hp_before = int(actor.get("hp", 0) or 0)
        thp_before = int(actor.get("temp_hp", 0) or 0)
        if hp_before <= 0:
            continue
        if id(actor) in enemy_ids and id(actor) not in player_ids and _is_enemy_incapacitated(actor, surrendered_names):
            continue

        is_player = id(actor) in player_ids
        coat = hydrate_weapon_coating(actor)
        coat_applied_now = bool(isinstance(coat, dict) and coat.get("applied_this_round"))
        had_coating_status = any(is_weapon_coating_status(s) for s in (actor.get("status_effects") or ()))
        saved_coating_entries = (
            [copy.deepcopy(s) for s in (actor.get("status_effects") or ()) if is_weapon_coating_status(s)]
            if coat_applied_now
            else []
        )
        pre_lethal_dot_cb = _build_pre_lethal_callback(ctx) if is_player else None
        sess = ctx.get("session")
        scen_cbt = str(sess.get("scenario") or "fantasy") if isinstance(sess, Mapping) else "fantasy"
        sess_id_cbt = int(sess.get("id") or 0) if isinstance(sess, Mapping) else 0
        dot_apex_state = sess.setdefault("_attribute_apex_state", {}) if (is_player and isinstance(sess, dict)) else None
        dot_target_attrs = None
        if is_player:
            dot_eq: List[Dict[str, Any]] = []
            if isinstance(sess, dict):
                _d_uid = actor.get("user_id")
                _d_pre_eq = sess.get("_preloaded_equipment_by_uid")
                if _d_uid and isinstance(_d_pre_eq, Mapping):
                    try:
                        _d_map = _d_pre_eq.get(int(_d_uid)) or {}
                        if isinstance(_d_map, Mapping):
                            dot_eq = [v for v in _d_map.values() if isinstance(v, dict)]
                    except (TypeError, ValueError):
                        dot_eq = []
            dot_target_attrs = calculate_combat_attributes(
                actor,
                dot_eq,
                scenario=scen_cbt,
                allow_non_combat=True,
                session_id=sess_id_cbt,
                actor_role="player",
            )
        tick_status_instance_timers(
            actor,
            non_lethal_mode=is_non_lethal,
            is_wet=bool(actor.get("is_wet")),
            weather_archetype=weather_arch,
            pre_lethal_hook=pre_lethal_dot_cb,
            combat_log=combat_log,
            apex_state=dot_apex_state,
            target_attrs=dot_target_attrs,
        )
        if isinstance(coat, dict):
            if coat_applied_now:
                coat.pop("applied_this_round", None)
                if saved_coating_entries:
                    non_coat = [s for s in (actor.get("status_effects") or ()) if not is_weapon_coating_status(s)]
                    actor["status_effects"] = non_coat + saved_coating_entries
            else:
                rem_rounds = int(coat.get("rounds", 0) or 0) - 1
                if rem_rounds <= 0:
                    actor.pop("weapon_coating", None)
                else:
                    coat["rounds"] = rem_rounds
        if is_player and had_coating_status:
            p_nm_coat = str(actor.get("name") or "Hero")
            ctx.setdefault("player_status_sync_by_name", {})[p_nm_coat] = list(actor.get("status_effects") or [])
            ctx.setdefault("player_status_replace_names", set()).add(p_nm_coat)
        hp_after_dot = int(actor.get("hp", 0) or 0)
        thp_after_dot = int(actor.get("temp_hp", 0) or 0)
        dot_hp_loss = max(0, hp_before - hp_after_dot)
        dot_thp_loss = max(0, thp_before - thp_after_dot)

        if dot_hp_loss > 0 or dot_thp_loss > 0:
            total_dot = dot_hp_loss + dot_thp_loss
            combat_log.append(f"🔥 **{actor.get('name', 'Combatant')}** suffered **{total_dot} damage** from ongoing effects!")
            if is_player:
                l_cid = lid_map.get(id(actor))
                if l_cid is not None and isinstance(ledger, dict) and l_cid in ledger:
                    ev_dot = {
                        "character_id": l_cid,
                        "kind": "dot",
                        "hp_delta": -dot_hp_loss,
                        "temp_hp_delta": -dot_thp_loss if dot_thp_loss > 0 else 0,
                        "actor": "status_dot",
                    }
                    if defer_ledger:
                        deferred_events.append(ev_dot)
                    else:
                        record_vitals_event(
                            ledger,
                            l_cid,
                            kind="dot",
                            hp_delta=ev_dot["hp_delta"],
                            temp_hp_delta=ev_dot["temp_hp_delta"],
                            actor=ev_dot["actor"],
                        )
            elif hp_after_dot <= 0 and callable(register_kill):
                register_kill(actor)

        if is_player and int(actor.get("hp", 0) or 0) > 0:
            eff_max_hp, eff_max_mp, hp_regen, mp_regen = _get_effective_player_caps(actor, ctx)
            gained_hp = 0
            gained_mp = 0
            if hp_regen > 0:
                cur_hp = int(actor.get("hp", 0) or 0)
                new_hp = min(eff_max_hp, cur_hp + hp_regen)
                gained_hp = max(0, new_hp - cur_hp)
                actor["hp"] = new_hp
            if mp_regen > 0:
                cur_mp = int(actor.get("mp", 0) or 0)
                new_mp = min(eff_max_mp, cur_mp + mp_regen)
                gained_mp = max(0, new_mp - cur_mp)
                actor["mp"] = new_mp
            if gained_hp > 0 or gained_mp > 0:
                l_cid = lid_map.get(id(actor))
                if l_cid is not None and isinstance(ledger, dict) and l_cid in ledger:
                    ev_reg = {
                        "character_id": l_cid,
                        "kind": "regen",
                        "hp_delta": gained_hp,
                        "mp_delta": gained_mp,
                        "actor": "round_regen",
                    }
                    if defer_ledger:
                        deferred_events.append(ev_reg)
                    else:
                        record_vitals_event(
                            ledger,
                            l_cid,
                            kind="regen",
                            hp_delta=ev_reg["hp_delta"],
                            mp_delta=ev_reg["mp_delta"],
                            actor=ev_reg["actor"],
                        )


def execute_dynamic_round(ctx: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    """Execute one interleaved Dynamic-Initiative combat round and return updated `ctx`."""
    _rng = rng if rng is not None else random.Random()
    ctx["rng"] = _rng
    ctx["_round_engine_active"] = True
    ctx.setdefault("combat_log", [])
    ctx.setdefault("round_turn_order", [])
    ctx.setdefault("queue_resorts", 0)
    ctx.setdefault("pre_lethal_intercepts", [])

    session = ctx.get("session")
    enemies: List[Dict[str, Any]] = ctx.setdefault("enemies", [])
    player_chars: List[Dict[str, Any]] = ctx.setdefault("player_chars", [])
    living_allies: List[Dict[str, Any]] = ctx.setdefault("living_allies", list(player_chars))
    scen_cbt = str(ctx.get("scen_cbt") or (session.get("scenario") if isinstance(session, dict) else "fantasy") or "fantasy")
    ctx["scen_cbt"] = scen_cbt

    # 1. Task 3 CombatBridge: gather context + scenario adapter on_round_start
    combat_ctx = ctx.get("combat_context")
    if not isinstance(combat_ctx, CombatContext):
        combat_ctx = gather_combat_context(
            session,
            living_allies,
            enemies,
            scenario_key=scen_cbt,
            rng=_rng,
        )
        ctx["combat_context"] = combat_ctx
    combat_ctx.extra["persist_db"] = bool(ctx.get("persist_db", False))
    combat_ctx.rng = _rng

    adapter = ctx.get("scenario_adapter") or get_scenario_adapter(scen_cbt)
    ctx["scenario_adapter"] = adapter
    adapter.on_round_start(combat_ctx)

    # 2. Snapshot telegraph windups & solo 1vN cap parameters
    surrendered_names: Set[str] = set(ctx.get("surrendered_enemies") or ())
    living_enemies = [
        e for e in enemies if isinstance(e, dict) and not _is_enemy_incapacitated(e, surrendered_names)
    ]
    armed_prior_ids: Set[int] = {
        id(e)
        for e in living_enemies
        if isinstance(e.get("telegraphed_skill"), dict) and e.get("telegraphed_skill")
    }
    non_construct_allies = [
        a for a in living_allies
        if isinstance(a, dict) and int(a.get("hp", 0) or 0) > 0 and not a.get("is_autonomous_construct")
    ]
    living_ally_count = max(
        1,
        len(non_construct_allies)
        if non_construct_allies
        else len([a for a in living_allies if isinstance(a, dict) and int(a.get("hp", 0) or 0) > 0]),
    )
    cap_solo_1vn = living_ally_count == 1 and len(living_enemies) >= 3
    enemy_step_state: Dict[str, Any] = {
        "direct_strike_tokens_used": 0,
        "idx_e": 0,
        "living_ally_count": living_ally_count,
    }

    # 3. Build and sort initial dynamic initiative queue
    remaining_queue = build_round_queue(ctx, _rng, armed_prior_ids=armed_prior_ids)
    ctx["initial_queue"] = [
        {
            "combatant_id": entry["combatant_id"],
            "name": entry["name"],
            "side": entry["side"],
            "init_score": entry["init_score"],
            "action_priority": entry["action_priority"],
        }
        for entry in remaining_queue
    ]

    acted_cooldown_ids: Set[int] = set()

    # 4. Interleaved turn execution loop with mid-round re-sorting and flee early termination
    while remaining_queue:
        if ctx.get("fled_battle"):
            break
        surrendered_names = set(ctx.get("surrendered_enemies") or ())
        if not any(isinstance(e, dict) and not _is_enemy_incapacitated(e, surrendered_names) for e in enemies):
            break
        if not any(int(a.get("hp", 0) or 0) > 0 for a in living_allies if isinstance(a, dict)):
            break

        entry = remaining_queue.pop(0)
        actor = entry["actor"]
        if not isinstance(actor, dict) or int(actor.get("hp", 0) or 0) <= 0:
            continue

        side = entry["side"]
        if side == "enemy" and _is_enemy_incapacitated(actor, surrendered_names):
            continue
        ctx["round_turn_order"].append(
            {
                "combatant_id": entry["combatant_id"],
                "name": entry["name"],
                "side": side,
                "init_score": entry["init_score"],
                "action_priority": entry["action_priority"],
            }
        )

        before_player_snaps = {
            id(pc): (
                max(0, int(pc.get("hp") if pc.get("hp") is not None else 0)),
                max(0, int(pc.get("temp_hp") or 0)),
                max(0, int(pc.get("mp") if pc.get("mp") is not None else 0)),
            )
            for pc in player_chars
            if isinstance(pc, dict)
        }

        step_res: Any = None
        if side == "player":
            pre_cc_snap = {
                id(e): _active_hard_cc_set(e)
                for e in enemies
                if isinstance(e, dict)
            }
            step_res = resolve_player_step(ctx, actor, entry.get("action"))
            _maybe_trigger_synergy_followup(ctx, actor, step_res, pre_cc_snap)
        elif side == "ally":
            step_res = resolve_ally_step(ctx, actor)
        else:
            step_res = resolve_enemy_step(
                ctx,
                actor,
                armed_prior_ids=armed_prior_ids,
                cap_solo_1vn=cap_solo_1vn,
                step_state=enemy_step_state,
            )

        if isinstance(step_res, dict) and step_res.get("cooldowns_ticked"):
            acted_cooldown_ids.add(id(actor))

        _sync_step_vitals_to_ledger(ctx, before_player_snaps, actor_label=entry["name"])
        _dispatch_step_hits_to_adapter(ctx)

        if ctx.get("fled_battle"):
            break

        if remaining_queue:
            remaining_queue, resorted = _resort_remaining_queue_if_needed(remaining_queue, ctx)
            if resorted:
                ctx["queue_resorts"] += 1

    # 5. End-of-round Phase-2 boss desperation telegraph arming
    if not ctx.get("fled_battle"):
        surrendered_names = set(ctx.get("surrendered_enemies") or ())
        turn_count_cbt = int(ctx.get("turn_count_cbt") or 0)
        boss_telegraph_state = ctx.setdefault("boss_telegraph_state", {})
        combat_log = ctx["combat_log"]
        for enemy in enemies:
            if (
                isinstance(enemy, dict)
                and not _is_enemy_incapacitated(enemy, surrendered_names)
                and not enemy.get("telegraphed_skill")
                and not enemy.get("_phase2_telegraphed")
            ):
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

    # 6. Round-end DoTs, timers, cooldowns, and hp_regen / mp_regen into VitalsLedger
    if not ctx.get("fled_battle"):
        _tick_round_end_effects(ctx, acted_cooldown_ids)

    # 7. Record downed players (after pre-lethal hooks have fired) and refresh HUD telemetry
    ctx["player_downed_names"] = [
        str(pc.get("name") or "Hero")
        for pc in player_chars
        if isinstance(pc, dict) and int(pc.get("hp", 0) or 0) <= 0
    ]
    from mechanics.narrative.scene.events import CombatRoundResolvedEvent
    _r_noise = int(ctx.get("round_max_noise", 0) or 0)
    emit_combat_event(
        CombatRoundResolvedEvent(
            session_id=int(ctx.get("sess_id_cbt") or 0),
            turn=int(ctx.get("turn_count_cbt") or 0),
            round_number=max(1, int(ctx.get("turn_count_cbt") or 1)),
            round_log=list(ctx.get("combat_log") or ()),
            noise_level="loud" if _r_noise >= LOUD_COMBAT_NOISE_THRESHOLD else "normal",
            actor_damage_taken={str(k): int(v or 0) for k, v in (ctx.get("player_damage_by_name") or {}).items()},
            party_uids=[int(pc["user_id"]) for pc in player_chars if isinstance(pc, dict) and pc.get("user_id") is not None],
        )
    )
    populate_enemy_hud_telemetry(enemies, ctx.get("threat_ledger"), living_allies)
    return ctx


__all__ = [
    "build_round_queue",
    "evaluate_pre_lethal_hooks",
    "execute_dynamic_round",
]
