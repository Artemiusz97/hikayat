from __future__ import annotations

import re
import db
import game_engine
from content import namegen
from content import scenario_data
from typing import Any, Callable, Optional
from contextlib import nullcontext
from db import adb
from mechanics.combat import is_in_combat
from mechanics.narrative.scene.intent import is_movement_intent
from mechanics.social.relationships.relationships_engine import safe_get_contacts
from mechanics.system.concurrency import await_uninterruptible as _await_uninterruptible_post
from mechanics.system.time_engine import calculate_action_time_cost, is_sleep_action
from mechanics.world.locations import humanize_focal_point, resolve_player_actor_key
from models.llm_schemas import TurnOutcome
from .encounter_narrative import ensure_enemy_encounter_narrative
from game_engine.npcs.cast_planner import resolve_present_pose_actor
from .generation import log
from .phase_state import PreTurnState, PromptAssemblyState


def _merge_injected_choices(
    base_choices: list,
    injected_choices: list,
    *,
    max_injected: int = 4,
    min_scene_keep: int = 4,
    max_total: int = 12,
) -> list:
    """Merge injected site/event/epilogue choices while keeping trailing bystanders un-truncated."""
    base_list = [c for c in (base_choices or []) if isinstance(c, dict)]
    base_lbls = {str(c.get("label") or "").strip().lower() for c in base_list}
    inj_list = []
    seen_inj: set[str] = set()
    for o in (injected_choices or []):
        if not isinstance(o, dict):
            continue
        ol = str(o.get("label") or "").strip().lower()
        if not ol or ol in base_lbls or ol in seen_inj:
            continue
        seen_inj.add(ol)
        inj_list.append(o)
    if not inj_list:
        return base_list
    kept_inj = inj_list[:max_injected] if max_injected > 0 else inj_list

    def _is_pinned_travel_quest(ch: dict) -> bool:
        c_int = str(ch.get("intent") or "").strip().lower()
        c_lbl = str(ch.get("label") or "").strip().lower()
        if ch.get("is_story_quest") or ch.get("is_bounty") or ch.get("quest_id") or ch.get("bounty_id"):
            return True
        return c_int in ("travel", "movement") and c_lbl.startswith(("travel to", "head to", "return to"))

    pinned_base = [c for c in base_list if _is_pinned_travel_quest(c)]
    non_pinned_base = [c for c in base_list if not _is_pinned_travel_quest(c)]
    trailing_bystanders = [
        c
        for c in non_pinned_base
        if c.get("_auto_injected_bystander") or c.get("_companion_speak_choice")
    ]
    core_scene = [
        c
        for c in non_pinned_base
        if not (c.get("_auto_injected_bystander") or c.get("_companion_speak_choice"))
    ]
    room_for_core = max(min_scene_keep, max_total - len(pinned_base) - len(kept_inj))
    kept_core = core_scene[:room_for_core]
    if len(pinned_base) + len(kept_core) + len(kept_inj) > max_total:
        kept_inj = kept_inj[: max(1, max_total - len(pinned_base) - min(min_scene_keep, len(kept_core)))]
        kept_core = core_scene[: max(0, max_total - len(pinned_base) - len(kept_inj))]
    return pinned_base + kept_inj + kept_core + trailing_bystanders


def _collect_dead_combatant_names_low(cur_res: Any, session: Any = None) -> tuple[set[str], list[str]]:
    """Collects lowercase names and raw aliases for all enemies/NPCs killed this turn."""
    dead_low: set[str] = set()
    dead_raw: list[str] = []
    if not isinstance(cur_res, dict):
        return dead_low, dead_raw
    raw_items: list[Any] = []
    for k in ("_dead_enemies", "dead_enemies", "dead_npcs", "deceased_characters", "dead_monsters"):
        vals = cur_res.get(k)
        if isinstance(vals, list):
            raw_items.extend(vals)
    for item in raw_items:
        cands: list[Any] = []
        if isinstance(item, dict):
            cands.extend(
                [
                    item.get("name"),
                    item.get("entity_name"),
                    item.get("public_name"),
                    item.get("base_name"),
                    item.get("canonical_name"),
                ]
            )
            bp = item.get("anomaly_blueprint")
            if isinstance(bp, dict):
                ds = bp.get("disguise_state") if isinstance(bp.get("disguise_state"), dict) else {}
                cands.extend(
                    [
                        bp.get("entity_name"),
                        bp.get("name"),
                        bp.get("public_name"),
                        bp.get("canonical_name"),
                        ds.get("disguise_alias"),
                    ]
                )
        else:
            cands.append(item)
        for cand in cands:
            c_str = str(cand or "").strip()
            c_low = c_str.lower()
            if c_low and c_low not in dead_low:
                dead_low.add(c_low)
                dead_raw.append(c_str)
    return dead_low, dead_raw


async def run_post_turn_phase(
    session: dict,
    party: list,
    actions: list,
    pre_state: PreTurnState,
    llm_state: PromptAssemblyState,
    *,
    stream_callback=None,
    is_retry: bool = False,
    post_llm_hook: Optional[Callable[[Any, Any, list], Any]] = None,
) -> TurnOutcome:
    _anom_domain_res = pre_state._anom_domain_res
    _in_intimate_for_core = pre_state._in_intimate_for_core
    _pre_turn_dialogue_partners = pre_state._pre_turn_dialogue_partners
    _pre_turn_incursion_notice = pre_state._pre_turn_incursion_notice
    _pre_turn_site_items_by_uid = pre_state._pre_turn_site_items_by_uid
    _pre_turn_sleep_info = pre_state._pre_turn_sleep_info
    _pre_turn_time_info = pre_state._pre_turn_time_info
    _staged_domain_vitals = pre_state._staged_domain_vitals
    _pending_calendar_last_observed = getattr(pre_state, "_pending_calendar_last_observed", None)
    _pending_season_arrival_toast = getattr(pre_state, "_pending_season_arrival_toast", None)
    _calendar_transition_cue = str(getattr(pre_state, "calendar_transition_cue", "") or "").strip()
    _pending_discovered_omens = list(getattr(pre_state, "_pending_discovered_omens", None) or [])
    _is_silent_phase2_seed = bool(getattr(pre_state, "_is_silent_phase2_seed", False))
    _pending_birthday_gifts = list(getattr(pre_state, "pending_birthday_gifts", None) or [])
    from game_engine.npcs.cast_planner import apply_cast_events
    from mechanics.combat import reconcile_combat_results
    from mechanics.system.time_engine import advance_time, apply_sleep_rest
    from mechanics.world.locations import is_location_engine_enabled
    _staged_time_op = pre_state._staged_time_op
    _lead_fp_cname = str(
        (party[0][0].get("name") if (party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict)) else (party[0].get("name") if (party and isinstance(party[0], dict)) else ""))
        or (session.get("character_name") if isinstance(session, dict) else "")
        or ""
    ).strip()
    cast_plan = pre_state.cast_plan
    ctx = pre_state.ctx
    effective_location = pre_state.effective_location
    has_exited_convo = pre_state.has_exited_convo
    hs_turn_events = pre_state.hs_turn_events
    pre_intimate_res = pre_state.pre_intimate_res
    pre_quest_res = pre_state.pre_quest_res
    pre_social_res = pre_state.pre_social_res
    pre_turn_enemy_names = pre_state.pre_turn_enemy_names
    pre_turn_stage_npcs = pre_state.pre_turn_stage_npcs
    pre_vitals_res = pre_state.pre_vitals_res
    precomputed = pre_state.precomputed
    scen_key = pre_state.scen_key
    session_id_val = pre_state.session_id_val
    stage_info = pre_state.stage_info
    _next_prompt_epoch = llm_state._next_prompt_epoch
    beat_inputs = dict(getattr(llm_state, "beat_inputs", None) or {})
    outcome_inputs = dict(getattr(llm_state, "outcome_inputs", None) or {})
    _pre_outcome_res = getattr(pre_state, "outcome_resolution", None)
    _outcome_directive_pt = str(
        outcome_inputs.get("compact_directive")
        or (getattr(_pre_outcome_res, "compact_directive", "") if _pre_outcome_res is not None else "")
        or ""
    ).strip()
    _choice_focus_directive_pt = str(getattr(llm_state, "choice_focus_directive", "") or "").strip()
    departing_for_schedule = llm_state.departing_for_schedule
    final_system_prompt_list = llm_state.final_system_prompt_list
    new_partners = llm_state.new_partners
    result = llm_state.result
    schedule_stay_choice = llm_state.schedule_stay_choice
    schedule_transition_choice = llm_state.schedule_transition_choice
    user_prompt = llm_state.user_prompt

    # Safety coercion: llm_client now returns dicts, but guard against Pydantic objects leaking through
    if getattr(result, "model_dump", None):
        result = result.model_dump(exclude_unset=False)

    outcome_narrative = ""
    next_narrative = ""

    if isinstance(result, dict):
        # Guarantee all list-expected fields on `result` (including LLM extra fields) are actual lists
        # before any `.setdefault(..., [])` or `.append(...)` runs.
        for _list_key in (
            "character_outcomes",
            "relationship_updates",
            "quest_updates",
            "faction_updates",
            "npcs_present",
            "nearby_enemies",
            "new_entities",
            "cast_events",
            "choices",
            "next_choices",
            "npc_departures",
            "dead_enemies",
            "dead_monsters",
            "deceased_characters",
            "speaking_characters",
        ):
            if _list_key in result and not isinstance(result[_list_key], list):
                _raw_v = result[_list_key]
                if isinstance(_raw_v, dict):
                    result[_list_key] = [_raw_v] if _raw_v else []
                elif isinstance(_raw_v, str) and _raw_v.strip():
                    result[_list_key] = [_raw_v.strip()]
                else:
                    result[_list_key] = []
        if isinstance(result.get("character_outcomes"), list):
            for _co_item in result["character_outcomes"]:
                if isinstance(_co_item, dict):
                    _co_item.pop("xp_change", None)
                    for _sub_lk in ("items_gained", "items_lost", "status_effects"):
                        if _sub_lk in _co_item and not isinstance(_co_item[_sub_lk], list):
                            _sv = _co_item[_sub_lk]
                            if isinstance(_sv, dict):
                                _co_item[_sub_lk] = [_sv] if _sv else []
                            elif isinstance(_sv, str) and _sv.strip():
                                _co_item[_sub_lk] = [_sv.strip()]
                            else:
                                _co_item[_sub_lk] = []

        result["_llm_system_prompt_list"] = final_system_prompt_list
        if beat_inputs:
            result["_beat_inputs"] = dict(beat_inputs)
        if outcome_inputs:
            result["_outcome_inputs"] = dict(outcome_inputs)
        if _outcome_directive_pt:
            result["_outcome_directive"] = _outcome_directive_pt
        if _choice_focus_directive_pt:
            result["_choice_focus_directive"] = _choice_focus_directive_pt
        _overhear_beat_pt = getattr(llm_state, "overhear_beat", None)
        if isinstance(_overhear_beat_pt, dict) and _overhear_beat_pt.get("speakers") and not result.get("is_fallback"):
            result["_overhear_beat"] = dict(_overhear_beat_pt)
        if _pre_outcome_res is not None:
            result["_outcome_resolution"] = _pre_outcome_res
        result = game_engine.sync_hostile_entities(result, session)

        if precomputed is not None:
            result = await adb(reconcile_combat_results, session, result, precomputed, party=party, persist_db=False)
        if _pre_turn_incursion_notice:
            result["_combat_resolved_notice"] = (
                f"{_pre_turn_incursion_notice}\n{result['_combat_resolved_notice']}".strip()
                if result.get("_combat_resolved_notice")
                else _pre_turn_incursion_notice
            )
            result["nearby_enemies"] = session.get("nearby_enemies", [])




        # --- HYBRID STATUS EFFECT TIMER TICK ---

        from mechanics.combat import tick_status_timers
        from mechanics.combat.formulas import is_combat_target_wet
        from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

        hostiles = session.get("nearby_enemies") or []
        _has_any_status_effects = any(
            isinstance((entry[0] if isinstance(entry, (tuple, list)) else entry), dict)
            and bool((entry[0] if isinstance(entry, (tuple, list)) else entry).get("status_effects"))
            for entry in (party or ())
        ) or any(
            isinstance(monster, dict) and bool(monster.get("status_effects"))
            for monster in (hostiles or ())
        )
        if _has_any_status_effects:
            _pre_sc_ctx = pre_state.get("seasonal_mechanics_ctx") if pre_state is not None else None
            if isinstance(_pre_sc_ctx, dict) and _pre_sc_ctx:
                _dot_s_ctx = _pre_sc_ctx
            else:
                _dot_s_ctx = (
                    resolve_session_seasonal_mechanics_context(
                        int(session.get("id") or 0),
                        session,
                        party=party,
                        in_combat=True,
                        weather_payload=session.get("weather") if isinstance(session.get("weather"), dict) else None,
                        nodes=session.get("_world_nodes") if isinstance(session.get("_world_nodes"), list) else None,
                    )
                    if isinstance(session, dict)
                    else {}
                )
            _dot_weather_arch = (
                ""
                if (_dot_s_ctx.get("is_indoor") or _dot_s_ctx.get("is_temporal_stasis"))
                else str(_dot_s_ctx.get("weather_archetype") or "")
            )
            _dot_c_ctx = {"session": session, "seasonal_combat_modifiers": _dot_s_ctx.get("combat_modifiers") or {}, "seasonal_weather_context": _dot_s_ctx}
        else:
            _dot_weather_arch = ""
            _dot_c_ctx = {"session": session, "seasonal_combat_modifiers": {}, "seasonal_weather_context": {}}

        for entry in party:

            char = entry[0] if isinstance(entry, (tuple, list)) else entry

            if isinstance(char, dict) and char.get("status_effects"):

                tick_status_timers(
                    char,
                    is_wet=is_combat_target_wet(char, _dot_c_ctx),
                    weather_archetype=_dot_weather_arch,
                )



        surviving_hostiles = []

        dot_xp_gain = 0

        dot_gold_gain = 0

        dot_dead = []
        dot_dead_dicts = []

        for monster in hostiles:

            if isinstance(monster, dict):

                if monster.get("status_effects"):

                    _is_non_lethal_dot = bool(
                        isinstance(session, dict)
                        and (session.get("non_lethal_combat") or session.get("non_lethal_mode"))
                    )
                    tick_status_timers(
                        monster,
                        non_lethal_mode=_is_non_lethal_dot,
                        is_wet=is_combat_target_wet(monster, _dot_c_ctx),
                        weather_archetype=_dot_weather_arch,
                    )

                if monster.get("hp", 1) <= 0:
                    # DoT kills must honour the 2-Stage Vessel Tether exactly like direct damage:
                    # Stage 1 reforms at 25% HP; Stage 2 unsealed dispersal blocks Vault capture (60% rewards).
                    try:
                        from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state, try_resolve_zero_hp_tether
                        if get_enemy_tether_state(monster):
                            _dot_teth = try_resolve_zero_hp_tether(monster)
                            if _dot_teth.get("outcome") == "unsealed_dispersion":
                                monster["prevent_vault_capture"] = True
                    except Exception:
                        pass

                if monster.get("hp", 1) > 0:

                    surviving_hostiles.append(monster)

                else:

                    dot_dead.append(monster.get("name", "Enemy"))
                    dot_dead_dicts.append(dict(monster))

                    if not monster.get("requires_non_lethal_subdue"):
                        tier = monster.get("tier_rank", 1)
                        mult = monster.get("xp_multiplier", 1.0)
                        if monster.get("prevent_vault_capture"):
                            mult = float(mult or 1.0) * 0.60
                        xp, gold = {1: (40, 15), 2: (75, 25), 3: (150, 60), 4: (260, 120), 5: (450, 250)}.get(tier, (75, 25))
                        dot_xp_gain += int(xp * mult)
                        dot_gold_gain += int(gold * mult)

            else:

                surviving_hostiles.append(monster)

        session["nearby_enemies"] = surviving_hostiles

        if dot_dead and isinstance(result, dict):
            from mechanics.combat import prune_dead_combat_state
            prune_dead_combat_state(session, surviving_hostiles, llm_outcome=result)
            result["nearby_enemies"] = surviving_hostiles
            if not surviving_hostiles and isinstance(session, dict) and isinstance(session.get("party_npcs"), list):
                result["party_npcs"] = session["party_npcs"]
                if session.get("id"):
                    try:
                        await adb(db.set_session_party_npcs, int(session["id"]), session["party_npcs"])
                    except Exception:
                        pass
            dot_confiscated = False
            dot_killed_non_hostile = [
                d for d in dot_dead_dicts if isinstance(d, dict) and d.get("requires_non_lethal_subdue")
            ]
            dot_nh_notices: list[str] = []
            def _run_dot_pre_checks() -> tuple[list[str], bool]:
                local_notices: list[str] = []
                local_confiscated = False
                if dot_killed_non_hostile and session.get("id"):
                    try:
                        from mechanics.world.events.anomalous import handle_killed_non_hostile_entity
                        party_uids_dot = [
                            p[0].get("user_id")
                            for p in (party or [])
                            if p and isinstance(p[0], dict) and p[0].get("user_id")
                        ]
                        lead_dot_nh = party_uids_dot[0] if party_uids_dot else session.get("host_user_id")
                        with db.UnitOfWork():
                            for nh_dead in dot_killed_non_hostile:
                                nh_res = handle_killed_non_hostile_entity(
                                    session_id=int(session["id"]),
                                    dead_enemy=nh_dead,
                                    user_id=lead_dot_nh,
                                    party_user_ids=party_uids_dot,
                                    session=session,
                                )
                                if nh_res.get("message"):
                                    local_notices.append(nh_res["message"])
                    except Exception:
                        pass

                if scenario_data.is_anomalous_incursions_scenario(scen_key):
                    try:
                        from mechanics.narrative.quests.bounty import should_confiscate_anomalous_combat_loot
                        lead_dot_uid = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")
                        local_confiscated = should_confiscate_anomalous_combat_loot(
                            int(session.get("id") or 0),
                            session=session,
                            user_id=lead_dot_uid,
                            defeated_enemies=dot_dead_dicts,
                        )
                    except Exception:
                        local_confiscated = False
                return local_notices, local_confiscated

            dot_nh_notices, dot_confiscated = await adb(_run_dot_pre_checks)
            if dot_confiscated or len(dot_killed_non_hostile) == len(dot_dead_dicts):
                dot_gold_gain = 0
            elif dot_gold_gain > 0:
                result["_combat_gold"] = int(result.get("_combat_gold", 0) or 0) + dot_gold_gain

            c_outcomes = result.setdefault("character_outcomes", [])

            if not c_outcomes and party and party[0]:

                c_name = party[0][0].get("name", "Hero") if isinstance(party[0][0], dict) else "Hero"

                c_outcomes.append({"name": c_name, "hp_change": 0, "mp_change": 0, "xp_change": 0, "gold_change": 0})

            for co in c_outcomes:

                if isinstance(co, dict):

                    co["xp_change"] = co.get("xp_change", 0) + dot_xp_gain
                    if dot_xp_gain > 0 and co.get("name"):
                        _auth_xp_map = result.setdefault("_auth_combat_xp", {})
                        _ck_low = str(co["name"]).strip().lower()
                        _auth_xp_map[_ck_low] = int(_auth_xp_map.get(_ck_low, 0) or 0) + int(dot_xp_gain)

                    co["gold_change"] = co.get("gold_change", 0) + dot_gold_gain

            

            result["dead_enemies"] = result.get("dead_enemies", []) + dot_dead

            result["dead_monsters"] = result.get("dead_monsters", []) + dot_dead

            _dot_hook_list = list(result.get("_dead_enemies") or [])
            _dot_hook_low = {
                str(d.get("name") if isinstance(d, dict) else d).strip().lower()
                for d in _dot_hook_list
            }
            for _dd_ent in (dot_dead_dicts or dot_dead):
                _dd_nm = str(_dd_ent.get("name") if isinstance(_dd_ent, dict) else _dd_ent).strip().lower()
                if _dd_nm and _dd_nm not in _dot_hook_low:
                    _dot_hook_low.add(_dd_nm)
                    _dot_hook_list.append(_dd_ent)
            if _dot_hook_list:
                result["_dead_enemies"] = _dot_hook_list

            result["nearby_enemies"] = surviving_hostiles

            

            if not surviving_hostiles:
                if len(dot_killed_non_hostile) == len(dot_dead_dicts) and dot_nh_notices:
                    msg = "\n".join(dot_nh_notices)
                else:
                    msg = (
                        f"⚔️ Victory! {', '.join(dot_dead)} succumbed to their wounds!\n**Rewards:** +{dot_xp_gain} XP, +0 Gold *(Taxpayer Mandate: All anomalous salvage & spoils requisitioned by Public Agency HQ)*"
                        if dot_confiscated
                        else f"⚔️ Victory! {', '.join(dot_dead)} succumbed to their wounds!\n**Rewards:** +{dot_xp_gain} XP, +{dot_gold_gain} Gold"
                    )
                    if dot_nh_notices:
                        msg += "\n" + "\n".join(dot_nh_notices)

                def _run_dot_victory_db_updates() -> list[str]:
                    extra_msgs: list[str] = []
                    dot_inc_flags: dict = {}
                    for d in dot_dead_dicts:
                        if not isinstance(d, dict) or d.get("requires_non_lethal_subdue"):
                            continue
                        _d_inc = str(d.get("incursion_id") or d.get("breach_id") or "")
                        if _d_inc:
                            dot_inc_flags[_d_inc] = bool(dot_inc_flags.get(_d_inc) or d.get("prevent_vault_capture"))
                    dot_locus_bosses = [
                        d for d in dot_dead_dicts
                        if isinstance(d, dict) and d.get("is_site_locus_boss") and not d.get("requires_non_lethal_subdue")
                    ]
                    if not ((dot_inc_flags and session.get("id")) or (dot_locus_bosses and session.get("id")) or dot_dead_dicts):
                        return extra_msgs
                    with db.UnitOfWork() as dot_uow_conn:
                        try:
                            if dot_inc_flags and session.get("id"):
                                from mechanics.world.events.anomalous import mark_hostile_incursion_resolved_on_victory
                                lead_dot_uid = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")
                                for d_inc_id, d_prevent in dot_inc_flags.items():
                                    inc_done_res = mark_hostile_incursion_resolved_on_victory(
                                        int(session["id"]), d_inc_id, user_id=lead_dot_uid, prevent_vault_capture=d_prevent
                                    )
                                    if inc_done_res and inc_done_res.get("message"):
                                        extra_msgs.append(inc_done_res["message"])
                            if dot_locus_bosses and session.get("id"):
                                from mechanics.world.anomalies.sites import complete_site_pacification
                                lead_dot_uid_sb = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")
                                seen_dot_sites: set[str] = set()
                                for d_sb in dot_locus_bosses:
                                    sid_dot = str(d_sb.get("anomalous_site_id") or session.get("current_node_id") or "").strip()
                                    if not sid_dot or sid_dot in seen_dot_sites:
                                        continue
                                    seen_dot_sites.add(sid_dot)
                                    pac_dot = complete_site_pacification(
                                        int(session["id"]),
                                        sid_dot,
                                        user_id=int(lead_dot_uid_sb or 1),
                                        method="locus_boss_slain",
                                        scen_key=str(session.get("scenario") or "anomalous_incursions"),
                                        current_day=int(session.get("current_day", 1) or 1),
                                        turn_number=len(session.get("history") or []) + 1,
                                    )
                                    if isinstance(pac_dot, dict) and pac_dot.get("message"):
                                        extra_msgs.append(pac_dot["message"])
                        except Exception:
                            pass

                        if dot_dead_dicts:
                            from mechanics.social.epistemic.epistemic_engine import neutralize_witnesses_from_combat_or_skill
                            _b17_dot_ko = [
                                d for d in dot_dead_dicts
                                if isinstance(d, dict) and d.get("requires_non_lethal_subdue")
                            ]
                            _b17_dot_killed = [
                                d for d in dot_dead_dicts
                                if not (isinstance(d, dict) and d.get("requires_non_lethal_subdue"))
                            ]
                            neutralize_witnesses_from_combat_or_skill(
                                int(session_id_val or session.get("id") or 0),
                                defeated_npcs=_b17_dot_ko,
                                killed_npcs=_b17_dot_killed,
                                present_witnesses=result.get("npcs") or session.get("npcs") or [],
                                turn=int(session.get("turn_count") or 0),
                                location_node_id=str(session.get("current_node_id") or session.get("location") or ""),
                                mode="combat",
                                conn=dot_uow_conn,
                            )
                    return extra_msgs

                for _extra_dot_m in await adb(_run_dot_victory_db_updates):
                    msg += f"\n{_extra_dot_m}"
                if result.get("_combat_resolved_notice"):

                    if ", ".join(dot_dead) not in result["_combat_resolved_notice"]:

                        result["_combat_resolved_notice"] += "\n" + msg

                else:

                    result["_combat_resolved_notice"] = msg

                try:
                    from mechanics.combat.reconcile import award_post_combat_auto_loot
                    award_post_combat_auto_loot(
                        session,
                        party,
                        dot_dead_dicts or dot_dead,
                        result,
                        confiscated=dot_confiscated,
                        killed_non_hostiles_count=len(dot_killed_non_hostile),
                    )
                except Exception:
                    pass

                # Filter out obsolete weapon attacks and post-combat loot prompts (auto-loot already awarded)
                c_list = result.get("next_choices") or result.get("choices") or []
                filtered_c = [
                    c for c in c_list
                    if not any(
                        kw in (str(c.get("label", "")) if isinstance(c, dict) else str(c)).lower()
                        for kw in ("attack", "strike with", "loot", "search the fallen", "search the bodies", "gather spoils")
                    )
                ]
                c_list = filtered_c[:4]

                result["next_choices"] = c_list

                result["choices"] = c_list

                # Despawn summons and strip slain combatants from active scene & dialogue partners
                _dot_dead_low, _ = _collect_dead_combatant_names_low(result, session)
                session["current_npcs"] = [
                    npc for npc in session.get("current_npcs", [])
                    if not (isinstance(npc, dict) and npc.get("is_summon"))
                    and game_engine._get_npc_name(npc).strip().lower() not in _dot_dead_low
                ]

                result["npcs_present"] = session["current_npcs"]
                if _dot_dead_low and isinstance(result.get("dialogue_partners"), list):
                    result["dialogue_partners"] = [
                        p for p in result["dialogue_partners"]
                        if str(p or "").strip().lower() not in _dot_dead_low
                    ]
                    result["dialogue_partner"] = result["dialogue_partners"][0] if result["dialogue_partners"] else None



    from content import character_data

    from mechanics.social.relationships.relationships_engine import safe_clamp_delta

    outcome_narrative = ""
    next_narrative = ""
    if isinstance(result, dict):
        result["_llm_system_prompt_list"] = final_system_prompt_list
        result["_llm_user_prompt"] = user_prompt

        # Determine if this turn is non-combat or a social interaction without combat
        scen_key = session.get("scenario", "fantasy") if session else "fantasy"
        is_non_combat_scen = scenario_data.is_non_combat_scenario(scen_key)
        active_enemies = (game_engine.get_active_enemies(result) or game_engine.get_active_enemies(session)) if result else []
        is_combat_turn = bool(active_enemies or (result and (result.get("_combat_log") or result.get("_enemy_attack_notice"))))

        from mechanics.intimacy.intimate_excitement import is_intimate_action_label, matches_boundary
        from mechanics.characters.physical_state import is_erotic_intimate_contact
        _sess_phys = (session.get("physical_state") if isinstance(session, dict) else None) or {}
        _res_phys_upd = (result.get("physical_updates") if isinstance(result, dict) else None) or {}
        _is_intimate_turn = (
            is_erotic_intimate_contact(str(_sess_phys.get("intimate_contact", "")))
            or is_erotic_intimate_contact(str(_res_phys_upd.get("intimate_contact", "")))
        )

        is_social_turn = not is_combat_turn and (
            _is_intimate_turn
            or any(
                str(a.get("action_category") or "").lower() in (
                    "dialogue", "disclosure_inquiry", "affection", "social_invite", "romantic_confession", "party_recruit", "social", "conversation", "chat", "flirt"
                ) or
                str(a.get("stat") or "").upper() == "CHA" or
                is_intimate_action_label(str(a.get("label") or "")) or
                bool(session.get("dialogue_partner") and matches_boundary(str(a.get("label") or "").lower(), ("talk", "speak", "ask", "tell", "say", "flirt", "tease", "confess", "whisper", "joke", "challenge", "inquire", "chat", "greet")))
                for a in (actions or [])
            )
        )
        # Merge deterministic pre-turn character outcomes (vitals, MP, gold, loot, consumables)
        if pre_vitals_res and pre_vitals_res.get("character_outcomes"):
            res_cos = result.setdefault("character_outcomes", [])
            for pv_co in pre_vitals_res["character_outcomes"]:
                pv_name = str(pv_co.get("name", "")).strip().lower()
                existing_co = next((co for co in res_cos if isinstance(co, dict) and str(co.get("name", "")).strip().lower() == pv_name), None)
                if existing_co:
                    if pv_co.get("hp_change", 0) != 0:
                        existing_co["hp_change"] = pv_co["hp_change"]
                    if pv_co.get("mp_change", 0) != 0:
                        existing_co["mp_change"] = pv_co["mp_change"]
                    if pv_co.get("gold_change", 0) != 0:
                        existing_co["gold_change"] = pv_co["gold_change"]
                    for itm in pv_co.get("items_gained", []):
                        if itm not in existing_co.setdefault("items_gained", []):
                            existing_co["items_gained"].append(itm)
                    for itm_l in pv_co.get("items_lost", []):
                        if itm_l not in existing_co.setdefault("items_lost", []):
                            existing_co["items_lost"].append(itm_l)
                    for st in pv_co.get("status_effects", []):
                        if st not in existing_co.setdefault("status_effects", []):
                            existing_co["status_effects"].append(st)
                else:
                    res_cos.append(dict(pv_co))

        # Merge deterministic pre-turn social affinity deltas
        if pre_social_res and pre_social_res.get("affinity_deltas"):
            res_rus = result.setdefault("relationship_updates", [])
            for npc_n, aff_delta in pre_social_res["affinity_deltas"].items():
                existing_ru = next((ru for ru in res_rus if isinstance(ru, dict) and str(ru.get("npc_name", "")).strip().lower() == npc_n.strip().lower()), None)
                if existing_ru:
                    if aff_delta != 0 and existing_ru.get("delta_score", 0) == 0:
                        existing_ru["delta_score"] = aff_delta
                    existing_ru["_pre_turn_resolved"] = True
                else:
                    res_rus.append({"npc_name": npc_n, "delta_score": aff_delta, "_pre_turn_resolved": True})

        # Merge deterministic pre-turn quest progression
        if pre_quest_res:
            if pre_quest_res.get("completed_quests"):
                res_qus = result.setdefault("quest_updates", [])
                for comp_qid in pre_quest_res["completed_quests"]:
                    existing_qu = next((qu for qu in res_qus if isinstance(qu, dict) and str(qu.get("quest_id", qu.get("id", ""))) == str(comp_qid)), None)
                    if existing_qu:
                        existing_qu["status"] = "Completed"
                    else:
                        res_qus.append({"quest_id": comp_qid, "status": "Completed"})
            if pre_quest_res.get("reward_notices"):
                result["_quest_reward_notices"] = list(pre_quest_res["reward_notices"])
            if pre_quest_res.get("waypoint_notices"):
                result["_waypoint_notices"] = list(pre_quest_res["waypoint_notices"])
            if pre_quest_res.get("completed_sub_quests"):
                result["_completed_sub_quests"] = list(pre_quest_res["completed_sub_quests"])
            if pre_quest_res.get("quests_advanced_this_turn"):
                result["_quests_advanced_this_turn"] = list(pre_quest_res["quests_advanced_this_turn"])

        result["_pre_turn_vitals"] = pre_vitals_res
        result["_pre_turn_social"] = pre_social_res
        result["_pre_turn_quests"] = pre_quest_res
        if pre_intimate_res:
            result["_pre_turn_intimacy"] = pre_intimate_res
            if pre_intimate_res.get("physical_state"):
                result["_physical_state"] = pre_intimate_res["physical_state"]
            if pre_intimate_res.get("excitement_res"):
                result["_pre_turn_excitement_res"] = pre_intimate_res["excitement_res"]
            if pre_intimate_res.get("intimate_update") and not result.get("intimate_update"):
                result["intimate_update"] = pre_intimate_res["intimate_update"]
        if pre_vitals_res:
            if pre_vitals_res.get("merchant_encounter") and not result.get("merchant_encounter"):
                result["merchant_encounter"] = pre_vitals_res["merchant_encounter"]
            if pre_vitals_res.get("gifted_items"):
                result["_pre_turn_gifted"] = list(pre_vitals_res["gifted_items"])
            if pre_vitals_res.get("media_captured"):
                result["_pre_turn_media_captured"] = list(pre_vitals_res["media_captured"])
            if pre_vitals_res.get("consumed_items"):
                result["_pre_turn_consumed"] = list(pre_vitals_res["consumed_items"])
            if pre_vitals_res.get("loot_items_rolled"):
                result["_authorized_loot"] = list(pre_vitals_res["loot_items_rolled"])
        if pre_social_res and pre_social_res.get("faction_updates"):
            _res_fus = result.setdefault("faction_updates", [])
            _seen_fu = {
                (
                    str(f.get("faction_name") or f.get("name") or "").strip().lower(),
                    int(f.get("delta_score") or f.get("delta") or 0),
                    str(f.get("notes") or "").strip(),
                )
                for f in _res_fus
                if isinstance(f, dict)
            }
            for _pfu in pre_social_res["faction_updates"]:
                if not isinstance(_pfu, dict):
                    continue
                _fu_sig = (
                    str(_pfu.get("faction_name") or _pfu.get("name") or "").strip().lower(),
                    int(_pfu.get("delta_score") or _pfu.get("delta") or 0),
                    str(_pfu.get("notes") or "").strip(),
                )
                if _fu_sig not in _seen_fu:
                    _seen_fu.add(_fu_sig)
                    _res_fus.append(dict(_pfu))
        if pre_social_res and pre_social_res.get("forced_dialogue_exit_npcs"):
            _pt_forced = {str(x).strip().lower() for x in pre_social_res["forced_dialogue_exit_npcs"] if x}
            if _pt_forced:
                _cur_dps = [
                    p for p in (result.get("dialogue_partners") or [])
                    if str(p or "").strip().lower() not in _pt_forced
                ]
                result["dialogue_partners"] = _cur_dps
                if _cur_dps:
                    result["dialogue_partner"] = _cur_dps[0]
                else:
                    result["dialogue_partner"] = None
                    result["has_exited_convo"] = True
        if pre_social_res and pre_social_res.get("faction_promotion_result") and not result.get("faction_promotion_result"):
            result["faction_promotion_result"] = pre_social_res["faction_promotion_result"]
        if pre_social_res and pre_social_res.get("fulfilled_commitments") and not result.get("fulfilled_commitments"):
            result["fulfilled_commitments"] = list(pre_social_res["fulfilled_commitments"])
        if pre_social_res and pre_social_res.get("broken_commitments") and not result.get("broken_commitments"):
            result["broken_commitments"] = list(pre_social_res["broken_commitments"])
        if pre_social_res and pre_social_res.get("created_commitments"):
            result["_created_commitments"] = list(pre_social_res["created_commitments"])

        if "character_outcomes" in result and isinstance(result["character_outcomes"], list):
            party_by_name = {char["name"].lower(): char for char, inv in party}
            filtered_outcomes = []
            has_failed_check = any(
                getattr(a.get("check"), "tier", "") in ("fail", "crit_fail") or
                (isinstance(a.get("check"), dict) and a["check"].get("tier") in ("fail", "crit_fail"))
                for a in (actions or [])
            )

            _vitals_auth = bool(
                result.get("_combat_vitals_authoritative")
                or result.get("_combat_vitals_committed")
            )
            for outcome in result["character_outcomes"]:
                if isinstance(outcome, dict) and outcome.get("name"):
                    c_name = str(outcome["name"]).strip()
                    if c_name.lower() in party_by_name:
                        char = party_by_name[c_name.lower()]
                        if (is_non_combat_scen or is_social_turn) and not _vitals_auth:
                            raw_hp = outcome.get("hp_change", 0)
                            if raw_hp and int(raw_hp) < 0:
                                log.info("[VitalsGuard] Suppressed non-combat HP damage (%s) for '%s' in non-combat/social scene.", raw_hp, c_name)
                                outcome["hp_change"] = 0
                            if outcome.get("temp_hp_change", 0) and int(outcome["temp_hp_change"]) < 0:
                                outcome["temp_hp_change"] = 0

                            act_mp_spent = sum(int(a.get("mp_spent") or 0) for a in (actions or []) if isinstance(a, dict) and (a.get("char") or {}).get("name", "").strip().lower() == c_name.lower())
                            raw_mp = outcome.get("mp_change", 0)
                            if raw_mp and int(raw_mp) < 0 and act_mp_spent == 0:
                                log.info("[VitalsGuard] Suppressed ungrounded non-combat MP drain (%s) for '%s' (no spell/mp spent in action).", raw_mp, c_name)
                                outcome["mp_change"] = 0

                            act_gold_spent = sum(
                                int(a.get("gold_spent") or 0)
                                for a in (actions or [])
                                if isinstance(a, dict)
                                and not a.get("_gold_spend_blocked_on_fail")
                                and (
                                    len(party) <= 1
                                    or (a.get("char") or {}).get("name", "").strip().lower() == c_name.lower()
                                    or a.get("user_id") == char.get("user_id")
                                )
                            )
                            raw_gold = outcome.get("gold_change", 0)
                            if raw_gold and int(raw_gold) < 0 and act_gold_spent == 0:
                                log.info("[VitalsGuard] Suppressed ungrounded non-combat Gold deduction (%s) for '%s' (no authorized gold_spent in action).", raw_gold, c_name)
                                outcome["gold_change"] = 0

                        reconciled = character_data.reconcile_character_outcomes(char, outcome, is_non_combat=(is_non_combat_scen or is_social_turn))
                        if not _vitals_auth:
                            outcome["hp_change"] = reconciled["actual_hp_delta"]
                            outcome["mp_change"] = reconciled["actual_mp_delta"]
                        outcome["gold_change"] = reconciled["actual_gold_delta"]
                        filtered_outcomes.append(outcome)
            result["character_outcomes"] = filtered_outcomes

            # Enforce that failed checks in social/non-combat scenes impact relationship affinity rather than physical HP
            if (is_non_combat_scen or is_social_turn) and has_failed_check:
                from mechanics.world.venues.mobility import get_session_dialogue_partners
                from game_engine.text.matching import matches_keyword_boundary
                dp_list = get_session_dialogue_partners(session) if isinstance(session, dict) else []
                target_npc = None
                if actions:
                    for a in actions:
                        if a.get("target_npc"):
                            target_npc = a["target_npc"]
                            break
                        if a.get("combat_target"):
                            target_npc = a["combat_target"]
                            break
                        lbl = str(a.get("label") or a.get("text") or "").lower()
                        for dp in dp_list:
                            dp_low = dp.lower().strip()
                            dp_first = (dp_low.split() or [""])[0]
                            if matches_keyword_boundary(lbl, dp_low) or (len(dp_first) >= 3 and matches_keyword_boundary(lbl, dp_first)):
                                target_npc = dp
                                break
                        if target_npc:
                            break
                if not target_npc:
                    target_npc = dp_list[0] if dp_list else None

                _is_anom_rel_skip = False
                if target_npc:
                    try:
                        from mechanics.world.events.anomalous import is_anomalous_scene_entity
                        _is_anom_rel_skip = bool(is_anomalous_scene_entity(target_npc, session=session))
                    except Exception:
                        pass
                if target_npc and not _is_anom_rel_skip:
                    rel_updates = result.setdefault("relationship_updates", [])
                    target_ru = next(
                        (ru for ru in rel_updates if isinstance(ru, dict) and str(ru.get("npc_name", "")).strip().lower() == target_npc.lower()),
                        None
                    )
                    check_tier = "fail"
                    failed_stat = ""
                    for a in (actions or []):
                        t = getattr(a.get("check"), "tier", None) or (a.get("check", {}).get("tier") if isinstance(a.get("check"), dict) else None)
                        if t in ("fail", "crit_fail"):
                            check_tier = t
                            failed_stat = str(a.get("stat") or "").strip().upper()
                            break
                    if check_tier == "crit_fail":
                        penalty = -2
                    elif failed_stat == "CHA":
                        penalty = 0
                    else:
                        penalty = -1

                    if target_ru is not None:
                        cur_ds = int(target_ru.get("delta_score", 0) or 0)
                        if penalty == 0:
                            if cur_ds > 0:
                                target_ru["delta_score"] = 0
                                log.info("[VitalsGuard] Clamped CHA failed check consequence for %s to 0", target_npc)
                        elif cur_ds >= 0:
                            target_ru["delta_score"] = penalty
                            log.info("[VitalsGuard] Converted failed check consequence for %s into relationship delta: %s", target_npc, penalty)
                    else:
                        lead_name = party[0][0].get("name", "Player") if party and party[0] else "Player"
                        rel_updates.append({
                            "npc_name": target_npc,
                            "delta_score": penalty,
                            "track": "platonic",
                            "memory_summary": f"Felt awkward or put off after {lead_name}'s misstep."
                        })
                        log.info("[VitalsGuard] Added affinity penalty (%s) for %s due to failed social check.", penalty, target_npc)



        if "relationship_updates" in result and isinstance(result["relationship_updates"], list):
            _home_aff_bonus = 0
            if session_id_val:
                try:
                    from mechanics.world.locations.residences import get_player_owned_or_starter_property_for_node
                    _eff_aff_nid = str(
                        (stage_info.get("effective_node_id") if isinstance(stage_info, dict) else None)
                        or session.get("current_node_id")
                        or ""
                    )
                    if _eff_aff_nid:
                        _owned_aff = await adb(
                            get_player_owned_or_starter_property_for_node,
                            int(session_id_val),
                            _eff_aff_nid,
                            session=session,
                        )
                        if _owned_aff and _owned_aff.get("catalog_entry"):
                            _home_aff_bonus = int(_owned_aff["catalog_entry"].get("hangout_affinity_bonus") or 0)
                except Exception:
                    _home_aff_bonus = 0
            for ru in result["relationship_updates"]:
                if isinstance(ru, dict) and "delta_score" in ru:
                    _raw_d = safe_clamp_delta(ru["delta_score"], -20, 20)
                    if _home_aff_bonus > 0 and _raw_d >= 0:
                        _raw_d = safe_clamp_delta(_raw_d + _home_aff_bonus, -20, 20)
                    ru["delta_score"] = _raw_d

            for ru in result["relationship_updates"]:

                if isinstance(ru, dict) and "delta_score" in ru:

                    ru["delta_score"] = safe_clamp_delta(ru["delta_score"], -20, 20)



        if "faction_updates" in result and isinstance(result["faction_updates"], list):

            for fu in result["faction_updates"]:

                if isinstance(fu, dict) and "delta_score" in fu:

                    fu["delta_score"] = safe_clamp_delta(fu["delta_score"], -20, 20)



        has_explicit_next = bool(str(result.get("next_narrative") or "").strip())
        outcome_narrative = (
            result.get("outcome_narrative")
            or result.get("action_outcome")
            or result.get("resolution")
            or (
                ""
                if has_explicit_next
                else (
                    result.get("story")
                    or result.get("scene_text")
                    or result.get("description")
                    or result.get("narrative")
                    or result.get("text")
                    or result.get("content")
                    or ""
                )
            )
            or ""
        ).strip()

        next_narrative = (
            result.get("next_narrative")
            or result.get("narrative")
            or result.get("scene_text")
            or result.get("story")
            or result.get("description")
            or result.get("text")
            or result.get("content")
            or ""
        ).strip()

        if not outcome_narrative and not next_narrative:
            a_label = actions[0].get("label", "acts") if actions else "acts"
            c_name = party[0][0].get("name", "The party") if party and party[0] else "The party"
            is_second_person = str(c_name).strip().lower() in ("you", "i")
            obs_keywords = ("observe", "inspect", "look", "examine", "survey", "perceive", "listen", "watch", "glance")
            if any(kw in a_label.lower() for kw in obs_keywords):
                take_verb = "take" if is_second_person else "takes"
                outcome_narrative = f"{c_name} {take_verb} a moment to carefully observe the surroundings and inspect those present."
            elif any(a_label.lower().startswith(pfx) for pfx in ("i travel to ", "travel to ", "i head to ", "head to ", "i walk to ", "walk to ")):
                dest_clean = a_label
                for pfx in ("i travel to ", "travel to ", "i head to ", "head to ", "i walk to ", "walk to "):
                    if a_label.lower().startswith(pfx):
                        dest_clean = a_label[len(pfx):].strip().rstrip(".")
                        break
                travel_verb = "travel" if is_second_person else "travels"
                outcome_narrative = f"{c_name} {travel_verb} to {dest_clean}."
            else:
                act_verb = "act" if is_second_person else "acts"
                outcome_narrative = f"{c_name} {act_verb} with deliberate intent: {a_label}."
            result["is_fallback"] = True
            result["_is_fallback_narrative"] = True

        if outcome_narrative and (not next_narrative or next_narrative == outcome_narrative):
            if result.get("_is_fallback_narrative"):
                curr_loc = session.get("current_location", "the area")
                lead_npc = next((game_engine._get_npc_name(n) for n in (session.get("current_npcs") or []) if n), None)
                npc_mention = f" beside {lead_npc}" if lead_npc else ""
                next_narrative = f"The atmosphere settles around {curr_loc}{npc_mention} as the immediate action resolves. The surrounding area remains active with subtle movement and tension, awaiting the party's next move."
                result["is_fallback"] = True
                result["_is_fallback_narrative"] = True
            else:
                outcome_narrative, next_narrative = game_engine.split_outcome_and_next_paragraphs(
                    outcome_narrative, next_narrative
                )

        result["outcome_narrative"] = outcome_narrative
        result["next_narrative"] = next_narrative



    def _exec_bundle_1(
        b1_partners: list,
        *,
        deferred_writes: list | None = None,
    ) -> tuple[Any, bool, str, Any, Any, bool, list]:
        b1_res = namegen.resolve_tokens_deep(result, scenario=scen_key)
        game_engine._sanitize_outcome_person_names(b1_res, session["id"], scen_key)
        b1_loc_enabled = bool(isinstance(b1_res, dict) and is_location_engine_enabled(scen_key))
        b1_old_loc = str(stage_info.get("old_location") or session.get("current_location") or "")
        b1_old_node_id = str(
            stage_info.get("old_node_id")
            or stage_info.get("departed_node_id")
            or session.get("current_node_id")
            or ""
        )
        b1_new_loc: Any = b1_old_loc
        b1_new_node_id: Any = session.get("current_node_id")
        b1_has_exited = bool(has_exited_convo)
        if not b1_loc_enabled:
            return b1_res, False, b1_old_loc, b1_new_loc, b1_new_node_id, b1_has_exited, b1_partners

        b1_fp = None
        if b1_res.get("_anomalous_extracted") or b1_res.get("_realm_extracted") or b1_res.get("_spirit_warden_rescued"):
            b1_new_loc = b1_res.get("location") or b1_old_loc
            b1_new_node_id = b1_res.get("current_node_id") or session.get("current_node_id")
            b1_fp = None
            stage_info.pop("focal_point", None)
        else:
            from mechanics.world.locations.realms import get_node_realm_id
            _gv_post = (
                ctx.spatial_graph
                if (ctx is not None and session.get("id") and hasattr(ctx, "spatial_graph"))
                else None
            )
            if _gv_post is not None and not _gv_post.nodes_by_id:
                _gv_post = None
            curr_nid = session.get("current_node_id") or (
                db.resolve_node_id_from_location(session["id"], b1_old_loc) if session.get("id") else None
            )
            curr_realm_id = (
                (
                    _gv_post.realm_id_by_node.get(str(curr_nid), "")
                    if _gv_post is not None
                    else get_node_realm_id(session["id"], str(curr_nid))
                )
                if session.get("id") and curr_nid
                else ""
            )
            has_graph = bool(curr_nid)
            eff_nid_ov: Optional[str] = None
            if stage_info.get("is_movement"):
                r_loc = effective_location or b1_old_loc
            elif has_graph:
                r_loc = b1_old_loc
                cand_post_nid = b1_res.get("destination_node_id") or (
                    db.resolve_node_id_from_location(
                        session["id"],
                        b1_res.get("location"),
                        preferred_realm_id=curr_realm_id,
                    )
                    if session.get("id") and b1_res.get("location") and b1_res.get("location") != b1_old_loc
                    else None
                )
                # Anti-hallucination teleport wall: never cross realms without a pre-staged portal traversal
                if cand_post_nid and curr_realm_id and not stage_info.get("crossed_realm"):
                    cand_realm_id = (
                        _gv_post.realm_id_by_node.get(str(cand_post_nid), "")
                        if _gv_post is not None
                        else get_node_realm_id(session["id"], str(cand_post_nid))
                    )
                    if cand_realm_id and cand_realm_id != curr_realm_id:
                        cand_post_nid = None
                if cand_post_nid and cand_post_nid != curr_nid and session.get("id"):
                    try:
                        from mechanics.world.locations.pathfinding import find_spatial_path
                        from mechanics.world.locations.movement import is_movement_action
                        has_move_or_quest_trigger = any(
                            (isinstance(a, dict) and (a.get("target_location") or a.get("target_node_id") or is_movement_intent(a.get("intent")) or a.get("intent") == "social_invite"))
                            or is_movement_action(a.get("label", "") if isinstance(a, dict) else str(a))
                            for a in (actions or [])
                        )
                        if has_move_or_quest_trigger and find_spatial_path(
                            session["id"], curr_nid, cand_post_nid, graph_view=_gv_post
                        ):
                            r_loc = (
                                db.format_node_tiered_location(
                                    session["id"],
                                    cand_post_nid,
                                    nodes_by_id=_gv_post.nodes_by_id if _gv_post is not None else None,
                                )
                                or b1_res.get("location")
                                or b1_old_loc
                            )
                            eff_nid_ov = cand_post_nid
                    except Exception:
                        pass
            else:
                r_loc = b1_res.get("location") or b1_old_loc
            r_nid = (
                eff_nid_ov
                or stage_info.get("effective_node_id")
                or (db.resolve_node_id_from_location(session["id"], r_loc, preferred_realm_id=curr_realm_id) if session.get("id") and r_loc else None)
                or session.get("current_node_id")
            )
            r_fp = stage_info.get("focal_point") if stage_info.get("focal_point") is not None else b1_res.get("focal_point")
            if eff_nid_ov:
                stage_info["effective_node_id"] = eff_nid_ov
            b1_new_loc, b1_new_node_id, b1_fp = r_loc, r_nid, r_fp

        b1_res["_old_location"] = b1_old_loc
        b1_res["_old_node_id"] = b1_old_node_id
        b1_res["location"] = b1_new_loc
        b1_res["current_node_id"] = b1_new_node_id
        if b1_fp is not None:
            b1_fp = humanize_focal_point(
                b1_fp,
                session_id=int(session.get("id") or 0),
                node_id=str(b1_new_node_id or ""),
                scenario_key=scen_key,
                char_name=_lead_fp_cname,
            )
            b1_res["focal_point"] = b1_fp
        _b1_loc_changed = bool(
            (b1_new_loc != b1_old_loc)
            or (b1_old_node_id and b1_new_node_id and str(b1_old_node_id) != str(b1_new_node_id))
        )
        if _b1_loc_changed:
            if effective_location == b1_new_loc:
                staged_seed = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in (pre_turn_stage_npcs or [])]
            else:
                # Filter old room bystanders out when location changed post-stage
                try:
                    t_comps, _ = game_engine.classify_scene_npcs(session, actions, old_primary=b1_old_loc, dest_primary=b1_new_loc)
                    staged_seed = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in (t_comps or [])]
                except Exception:
                    staged_seed = []
        else:
            staged_seed = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in (pre_turn_stage_npcs or b1_res.get("npcs_present") or [])]
        try:
            b1_res["npcs_present"] = game_engine.process_scene_npcs(
                b1_res,
                session,
                new_loc=b1_new_loc,
                old_loc=b1_old_loc,
                actions=actions,
                staged_npcs=staged_seed,
                party=party,
                stage_info=stage_info,
                deferred_writes=deferred_writes,
            )
        except Exception:
            b1_res["npcs_present"] = staged_seed
        session["current_location"] = b1_new_loc
        if b1_new_node_id:
            session["current_node_id"] = b1_new_node_id

        # Rendezvous Convergence on Arrival (staged for atomic commit in apply_outcome)
        completed_appt_npc_ids = []
        if session.get("id") and b1_new_loc:
            try:
                from mechanics.system.commitments_engine import (
                    _canon_key,
                    get_active_rendezvous_at_node,
                )
                eff_day = int(
                    b1_res.get("_staged_day")
                    or session.get("_staged_day")
                    or (ctx.clock.staged_day if ctx is not None else None)
                    or session.get("current_day")
                    or 1
                )
                eff_min = (
                    session.get("_staged_minute")
                    if session.get("_staged_minute") is not None
                    else (
                        ctx.clock.staged_minute
                        if ctx is not None and ctx.clock.staged_minute is not None
                        else session.get("current_minute")
                    )
                )
                probes = []
                for p_probe in (b1_new_node_id, b1_new_loc):
                    if p_probe and str(p_probe) not in probes:
                        probes.append(str(p_probe))

                window_appts: list[dict] = []
                seen_cids: set = set()
                contact_by_key: dict[str, dict] = {}
                phone_appts_by_key: dict[str, dict] = {}
                for loc_probe in probes:
                    for r in get_active_rendezvous_at_node(
                        session["id"],
                        loc_probe,
                        current_day=eff_day,
                        current_minute=eff_min,
                        enforce_window=True,
                    ):
                        cid = r.get("id") or r.get("commitment_key")
                        if cid not in seen_cids:
                            seen_cids.add(cid)
                            window_appts.append(r)

                if window_appts:
                    contacts_now = safe_get_contacts(session["id"], ensure_scene=False, resolve_relations=False)
                    for kc in contacts_now:
                        k_nm = str(kc.get("name") or "").strip()
                        k_id = str(kc.get("npc_id") or "").strip()
                        for kk in (k_id, k_nm, _canon_key(k_nm) if k_nm else ""):
                            if kk:
                                contact_by_key[str(kk).strip().lower()] = kc
                    try:
                        for pa in (db.get_active_rendezvous_appointments(session["id"]) or []):
                            for pak in (pa.get("npc_id"), pa.get("npc_name"), _canon_key(str(pa.get("npc_name") or ""))):
                                if pak:
                                    phone_appts_by_key[str(pak).strip().lower()] = pa
                    except Exception:
                        pass

                    departed_lows = {
                        str(d.get("name") if isinstance(d, dict) else (d or "")).strip().lower()
                        for d in (b1_res.get("npc_departures") or [])
                        if (d.get("name") if isinstance(d, dict) else d)
                    }
                    for appt in window_appts:
                        cand_pairs = []
                        for part in (appt.get("participants") or []):
                            if not isinstance(part, dict):
                                continue
                            pk = str(part.get("npc_id") or part.get("person_key") or "").strip()
                            if pk.lower() == "player" or pk.lower().startswith("player:"):
                                continue
                            kc = contact_by_key.get(pk.lower()) or contact_by_key.get(_canon_key(pk))
                            a_name = str((kc.get("name") if kc else "") or part.get("name") or pk.replace("_", " ").title()).strip()
                            pa_row = phone_appts_by_key.get(a_name.lower()) or phone_appts_by_key.get(pk.lower())
                            a_npc_id = str((pa_row.get("npc_id") if pa_row else "") or (kc.get("npc_id") if kc else "") or pk or a_name).strip()
                            if a_name:
                                cand_pairs.append((a_npc_id, a_name))
                        if not cand_pairs:
                            tgt = str(appt.get("target_entity") or "").strip()
                            if tgt and tgt.lower() not in ("player", "group"):
                                kc = contact_by_key.get(tgt.lower()) or contact_by_key.get(_canon_key(tgt))
                                a_name = str((kc.get("name") if kc else "") or tgt.replace("_", " ").title()).strip()
                                pa_row = phone_appts_by_key.get(a_name.lower()) or phone_appts_by_key.get(tgt.lower())
                                a_npc_id = str((pa_row.get("npc_id") if pa_row else "") or (kc.get("npc_id") if kc else "") or tgt or a_name).strip()
                                cand_pairs.append((a_npc_id, a_name))

                        for a_npc_id, a_name in cand_pairs:
                            if a_name.lower() in departed_lows:
                                continue
                            already_present = any(
                                game_engine.is_dialogue_partner(a_name, [game_engine._get_npc_name(n)])
                                for n in b1_res["npcs_present"]
                            )
                            if not already_present and _b1_loc_changed:
                                b1_res["npcs_present"].append({"name": a_name, "role": "Rendezvous Partner", "status_effects": ["Present"]})
                                already_present = True
                            if already_present:
                                if a_npc_id and a_npc_id not in completed_appt_npc_ids:
                                    completed_appt_npc_ids.append(a_npc_id)
                                if a_name not in b1_partners:
                                    b1_partners.append(a_name)
                                b1_has_exited = False
            except Exception:
                pass
        if completed_appt_npc_ids:
            b1_res["_completed_appointment_npc_ids"] = completed_appt_npc_ids

        if session.get("id") and scenario_data.is_anomalous_incursions_scenario(scen_key):
            try:
                from mechanics.world.events.anomalous import sync_non_hostile_anomaly_scene_presence as _sync_nh_pre_cast
                _tmp_anom_sess = dict(session, current_npcs=list(b1_res.get("npcs_present") or []))
                b1_res["npcs_present"] = _sync_nh_pre_cast(
                    int(session["id"]),
                    session=_tmp_anom_sess,
                    location_str=str(b1_new_loc or ""),
                    node_id=str(b1_new_node_id or ""),
                    persist_db=False,
                )
            except Exception:
                pass

        _b1_dead_low, _ = _collect_dead_combatant_names_low(b1_res, session)
        if _b1_dead_low:
            b1_res["npcs_present"] = [
                n for n in (b1_res.get("npcs_present") or [])
                if game_engine._get_npc_name(n).strip().lower() not in _b1_dead_low
            ]
            b1_partners = [p for p in b1_partners if str(p or "").strip().lower() not in _b1_dead_low]

        if cast_plan is not None:
            cast_plan.present_npcs = list(b1_res.get("npcs_present") or [])
            # If the player explicitly traveled to meet / speak with a named NPC and that NPC is present on arrival,
            # deterministically engage them in dialogue (unless stealth is active or player exited conversation)
            if not b1_has_exited and not cast_plan.has_exited_convo and not cast_plan.stealth_active:
                from mechanics.world.venues.mobility import is_action_targeting_present_npc_meetup
                for _pn_obj in cast_plan.present_npcs:
                    _pn_nm = game_engine._get_npc_name(_pn_obj).strip()
                    if _pn_nm and _pn_nm not in b1_partners:
                        if is_action_targeting_present_npc_meetup(_pn_nm, actions=actions):
                            b1_partners.append(_pn_nm)
            if b1_partners:
                for np_nm in b1_partners:
                    if np_nm and np_nm not in cast_plan.dialogue_partners:
                        cast_plan.dialogue_partners.append(np_nm)
        return b1_res, True, b1_old_loc, b1_new_loc, b1_new_node_id, b1_has_exited, b1_partners

    def _exec_bundle_2(
        b2_res: Any,
        b2_partners: list,
        b2_has_exited: bool,
        b2_out_nar: str,
        b2_nxt_nar: str,
        post_loc_enabled: bool,
        new_node_id_arg: Any,
        reloc_deferred_writes: list | None = None,
    ) -> tuple[Any, list, bool, str, str, str]:
        b2_appended = ""
        if post_loc_enabled and isinstance(b2_res, dict):
            if cast_plan is not None:
                raw_cast_events = b2_res.get("cast_events") or []
                final_plan, cast_rejections = apply_cast_events(
                    cast_plan,
                    raw_cast_events,
                    session=session,
                    party=party,
                    stage_info=stage_info,
                    persist_db=False,
                    narrative_text=f"{b2_res.get('outcome_narrative') or ''}\n\n{b2_res.get('next_narrative') or ''}",
                )
                b2_partners = final_plan.dialogue_partners
                b2_res["_cast_rejections"] = cast_rejections
                if b2_has_exited or cast_plan.has_exited_convo:
                    b2_partners = []
                    for n in final_plan.present_npcs:
                        if isinstance(n, dict):
                            if n.get("stage_role") == "active_partner":
                                n["stage_role"] = "room_bystander"
                            if n.get("attention_ring") in ("ring_1_primary", "ring_1_partner"):
                                n["attention_ring"] = "ring_3_bystander"
                            if isinstance(n.get("micro_blocking"), dict) and n["micro_blocking"].get("proximity") == "conversational_distance":
                                n["micro_blocking"]["proximity"] = "across_room"
                b2_res["npcs_present"] = final_plan.present_npcs
                session["current_npcs"] = final_plan.present_npcs
            elif b2_has_exited and b2_res.get("npcs_present"):
                b2_partners = []
                for n in b2_res["npcs_present"]:
                    if isinstance(n, dict):
                        if n.get("stage_role") == "active_partner":
                            n["stage_role"] = "room_bystander"
                        if n.get("attention_ring") in ("ring_1_primary", "ring_1_partner"):
                            n["attention_ring"] = "ring_3_bystander"
                        if isinstance(n.get("micro_blocking"), dict) and n["micro_blocking"].get("proximity") == "conversational_distance":
                            n["micro_blocking"]["proximity"] = "across_room"

            _b2_dead_low, _ = _collect_dead_combatant_names_low(b2_res, session)
            if _b2_dead_low and isinstance(b2_res.get("npcs_present"), list):
                b2_res["npcs_present"] = [
                    n for n in b2_res["npcs_present"]
                    if game_engine._get_npc_name(n).strip().lower() not in _b2_dead_low
                ]
                session["current_npcs"] = b2_res["npcs_present"]

            if b2_res.get("npcs_present") and b2_partners:
                pres_names = [game_engine._get_npc_name(n) for n in b2_res["npcs_present"] if game_engine._get_npc_name(n)]
                b2_partners = [
                    p for p in b2_partners
                    if str(p or "").strip().lower() not in _b2_dead_low
                    and any(game_engine.is_dialogue_partner(p, [pn]) for pn in pres_names)
                ]
            else:
                b2_partners = []

            b2_res["dialogue_partners"] = b2_partners
            b2_res["dialogue_partner"] = b2_partners[0] if b2_partners else None
            b2_res["has_exited_convo"] = b2_has_exited

            if departing_for_schedule:
                try:
                    from mechanics.social.conversation.conversation_choices import relocate_departed_schedule_npcs
                    relocate_departed_schedule_npcs(
                        session,
                        b2_res,
                        departing_for_schedule,
                        stage_info=stage_info,
                        deferred_writes=reloc_deferred_writes,
                    )
                    b2_partners = list(b2_res.get("dialogue_partners") or [])
                    b2_has_exited = bool(b2_has_exited or (not b2_partners))
                    b2_res["has_exited_convo"] = b2_has_exited
                except Exception as _reloc_err:
                    log.warning("Failed relocating departed schedule NPCs: %s", _reloc_err)

            if session.get("cast_state"):
                b2_res["_staged_cast_state"] = session["cast_state"]
            _ctx_q_enc = session.get("_active_quest_encounter") or (ctx.combat.active_quest_encounter if ctx is not None else None)
            if _ctx_q_enc:
                b2_res["_active_quest_encounter"] = _ctx_q_enc
            if session.get("nearby_enemies") and not b2_res.get("nearby_enemies"):
                b2_res["nearby_enemies"] = session["nearby_enemies"]
            if stage_info.get("unlocked_edges") or stage_info.get("unlocked_nodes") or stage_info.get("consumed_key_items"):
                b2_res["_staged_spatial_mutations"] = {
                    "unlocked_edges": stage_info.get("unlocked_edges") or [],
                    "unlocked_nodes": stage_info.get("unlocked_nodes") or [],
                    "consumed_key_items": stage_info.get("consumed_key_items") or [],
                }
            if session.get("id") and (new_node_id_arg or stage_info.get("departed_node_id")):
                b2_res["_staged_scene_residue"] = {
                    "node_id": str(new_node_id_arg or ""),
                    "departed_node_id": str(stage_info.get("departed_node_id") or ""),
                    "unlocked_by": stage_info.get("access_gate", {}).get("unlocked_by", ""),
                }
            if stage_info.get("pending_folklore_ops"):
                fk_ops_copy = dict(stage_info["pending_folklore_ops"])
                if is_retry:
                    fk_ops_copy["is_retry"] = True
                b2_res["_staged_folklore_ops"] = fk_ops_copy
            if stage_info.get("pending_roster_ops"):
                from game_engine.npcs.stage_manager import _merge_staged_roster_ops
                _merge_staged_roster_ops(
                    b2_res.setdefault("_staged_roster_ops", {}),
                    stage_info["pending_roster_ops"],
                )

        if isinstance(b2_res, dict):
            b2_res["_llm_system_prompt_list"] = final_system_prompt_list
            game_engine.sanitize_narrator_prose(
                b2_res,
                session=session,
                party=party,
                actions=actions,
                present_npcs=b2_res.get("npcs_present"),
            )
            b2_out_nar = (b2_res.get("outcome_narrative") or b2_out_nar).strip()
            b2_nxt_nar = (b2_res.get("next_narrative") or b2_nxt_nar).strip()

            b2_res["_llm_system_prompt_list"] = final_system_prompt_list
            b2_res["_llm_user_prompt"] = user_prompt
            if _next_prompt_epoch is not None and not b2_res.get("_is_fallback_narrative"):
                session["prompt_epoch"] = _next_prompt_epoch
                b2_res["_prompt_epoch"] = _next_prompt_epoch
            b2_res = game_engine.reconcile_implied_hostile_encounter(
                b2_res,
                session,
                actions=actions,
            )
            b2_res, b2_appended = ensure_enemy_encounter_narrative(
                b2_res,
                session,
                party,
                actions=actions,
                pre_turn_enemy_names=pre_turn_enemy_names,
            )
            if b2_appended:
                b2_nxt_nar = str(b2_res.get("next_narrative") or "").strip()

        return b2_res, b2_partners, b2_has_exited, b2_out_nar, b2_nxt_nar, b2_appended

    def _exec_mid_sync_steps(cur_res: Any, cur_partners: list) -> None:
        if isinstance(cur_res, dict) and (stage_info.get("pending_folklore_ops") or {}).get("treaty_violation_village"):
            if stage_info.get("effective_location"):
                cur_res["location"] = stage_info["effective_location"]
                session["current_location"] = stage_info["effective_location"]
            if stage_info.get("effective_node_id"):
                cur_res["current_node_id"] = stage_info["effective_node_id"]
                session["current_node_id"] = stage_info["effective_node_id"]
            cur_res["nearby_enemies"] = []
            session["nearby_enemies"] = []

        # --- ATTACH ADVANCED IN-GAME TIME & DAY/NIGHT PROGRESSION ---
        if isinstance(cur_res, dict) and _staged_domain_vitals is not None:
            cur_res["_staged_domain_vitals"] = _staged_domain_vitals
        if not is_retry:
            if isinstance(cur_res, dict) and isinstance(_pending_calendar_last_observed, dict) and _pending_calendar_last_observed:
                cur_res["_pending_calendar_last_observed"] = dict(_pending_calendar_last_observed)
            if isinstance(cur_res, dict) and isinstance(_pending_season_arrival_toast, dict):
                cur_res["_pending_season_arrival_toast"] = dict(_pending_season_arrival_toast)
            if isinstance(cur_res, dict) and _calendar_transition_cue:
                cur_res["_calendar_transition_cue"] = _calendar_transition_cue
            if isinstance(cur_res, dict) and _pending_discovered_omens:
                cur_res["_pending_discovered_omens"] = list(_pending_discovered_omens)
            if isinstance(cur_res, dict):
                cur_res["_is_silent_phase2_seed"] = _is_silent_phase2_seed
            if isinstance(cur_res, dict) and _pending_birthday_gifts:
                cur_res["_pending_birthday_gifts"] = list(_pending_birthday_gifts)
            if isinstance(cur_res, dict):
                _fm_interacted: list[Any] = list(cur_partners or ())
                for _fa in (actions or ()):
                    if isinstance(_fa, dict):
                        _ftgt = _fa.get("target_npc") or _fa.get("combat_target")
                        if _ftgt:
                            _fm_interacted.append(_ftgt)
                for _fru in (cur_res.get("relationship_updates") or ()):
                    if isinstance(_fru, dict):
                        _fnm = _fru.get("npc_name") or _fru.get("npc") or _fru.get("name")
                        if _fnm:
                            _fm_interacted.append(_fnm)
                _fm_party = list(session.get("party_npcs") or ()) + list(session.get("temporary_companions") or ())
                _fm_gifted = [
                    _fa.get("target_npc")
                    for _fa in (actions or ())
                    if isinstance(_fa, dict)
                    and _fa.get("target_npc")
                    and ("gift" in str(_fa.get("intent") or "").lower() or "gift" in str(_fa.get("label") or "").lower())
                ]
                _fm_commits = [str(aid) for aid in (cur_res.get("_completed_appointment_npc_ids") or ()) if aid]
                _fm_bounties = [
                    str(_fq.get("title") or _fq.get("quest_id") or "").strip()
                    for _fq in (cur_res.get("quest_updates") or ())
                    if isinstance(_fq, dict)
                    and str(_fq.get("status") or "").strip().lower() == "completed"
                    and (
                        str(_fq.get("quest_id") or "").upper().startswith("APEX-")
                        or "festival" in str(_fq.get("board_source") or "").lower()
                        or "seasonal" in str(_fq.get("board_source") or "").lower()
                    )
                ]
                cur_res["_festival_memory_turn_signals"] = {
                    "interacted_npcs": _fm_interacted,
                    "party_companions": _fm_party,
                    "gifted_npcs": _fm_gifted,
                    "commitment_npcs": _fm_commits,
                    "present_npcs": list(cur_res.get("npcs_present") or session.get("current_npcs") or ()),
                    "completed_bounties": [b for b in _fm_bounties if b],
                    "location": str(cur_res.get("location") or session.get("current_location") or ""),
                }
        if not is_retry:
            if isinstance(cur_res, dict) and _staged_time_op is not None:
                cur_res["_staged_time_op"] = _staged_time_op
            if _pre_turn_sleep_info is not None:
                if isinstance(cur_res, dict):
                    cur_res["_sleep_info"] = _pre_turn_sleep_info
                    c_name = (party[0][0].get("name") if party and party[0] else "You") if isinstance(party[0], (tuple, list)) else "You"
                    surf_lbl = _pre_turn_sleep_info.get("surface_label", "bed").lower()
                    wake_str = _pre_turn_sleep_info.get("clock_display", "07:00")
                    if "nap_minutes" in _pre_turn_sleep_info:
                        nap_m = _pre_turn_sleep_info["nap_minutes"]
                        cur_res["outcome_narrative"] = f"{c_name} took a {nap_m}-minute rest on the {surf_lbl}. Energy is partially restored."
                    else:
                        cur_res["outcome_narrative"] = f"{c_name} turned in for the night on the {surf_lbl}, resting until {wake_str} AM. Vitals and energy are restored."
            elif _pre_turn_time_info is not None:
                if isinstance(cur_res, dict):
                    cur_res["_time_info"] = _pre_turn_time_info
            elif _staged_time_op is None and session.get("id"):
                party_uids = [
                    (char["user_id"] if isinstance(char, dict) else char[0]["user_id"])
                    for char in party if char
                ]
                if actions and any(is_sleep_action(a.get("label", "")) for a in actions if isinstance(a, dict)):
                    sleep_info = apply_sleep_rest(session["id"], party_uids, scen_key=scen_key)
                    if isinstance(cur_res, dict):
                        cur_res["_sleep_info"] = sleep_info
                        # Ensure outcome narrative reflects a refreshing sleep
                        if not cur_res.get("outcome_narrative") or "sleep" not in cur_res.get("outcome_narrative", "").lower():
                            c_name = (party[0][0].get("name") if party and party[0] else "You") if isinstance(party[0], (tuple, list)) else "You"
                            wake_str = sleep_info.get("clock_display", "07:00")
                            cur_res["outcome_narrative"] = f"{c_name} turned in for the night, resting deeply until morning light broke across the horizon at {wake_str} AM. Vitals and energy are fully restored."
                else:
                    first_act = actions[0] if actions else {}
                    is_dialogue_active = bool(cur_partners)
                    is_combat_active = bool(game_engine.get_active_enemies(session) or (isinstance(cur_res, dict) and game_engine.get_active_enemies(cur_res)))
                    old_loc_val = str(stage_info.get("old_location") or session.get("current_location", "") or "")
                    new_loc_val = (cur_res.get("location") if isinstance(cur_res, dict) else None) or old_loc_val
                    time_delta = calculate_action_time_cost(
                        first_act,
                        scen_key=scen_key,
                        old_loc=old_loc_val,
                        new_loc=new_loc_val,
                        is_dialogue=is_dialogue_active,
                        is_combat=is_combat_active,
                        session_id=session["id"],
                    )
                    time_delta += int(_anom_domain_res.get("time_slip_min") or 0)
                    from mechanics.world.locations.realms import get_realm_time_scale
                    _fb_nid = (cur_res.get("current_node_id") if isinstance(cur_res, dict) else None) or session.get("current_node_id")
                    _fb_scale = get_realm_time_scale(session["id"], _fb_nid)
                    if _fb_scale <= 0.0:
                        time_delta = 0
                    elif _fb_scale != 1.0:
                        time_delta = max(1, int(round(time_delta * _fb_scale))) if time_delta > 0 else 0
                    time_report = advance_time(session["id"], time_delta, party_uids=party_uids)
                    if isinstance(cur_res, dict):
                        cur_res["_time_info"] = time_report

        # Subsystem 3: Deterministic Invariant Verifier (Hallucination Guardrail)
        if not isinstance(cur_res, dict):
            return

        dead_list = session.get("dead_characters", [])
        if cur_res.get("deceased_characters"):
            dead_list.extend(cur_res["deceased_characters"])

        # Cross-reference speaking characters against known dead
        if cur_res.get("speaking_characters"):
            speakers = [s.strip().lower() for s in cur_res["speaking_characters"]]
            for dead in dead_list:
                d_lower = dead.strip().lower()
                if d_lower in speakers:
                    log.warning(f"Invariant Violation caught: Deceased NPC '{dead}' spoke. Applying hallucination mask.")
                    if cur_res.get("next_narrative"):
                        cur_res["next_narrative"] += f"\n\n*(A cold wind blows. The words of {dead} echo in your mind, but they are gone. It is merely a memory...)*"

        # Register contact request cooldown before building next turn choices if attempt failed
        if session.get("id") and actions:
            for a in actions:
                if not isinstance(a, dict):
                    continue
                a_lbl = str(a.get("label") or a.get("text") or "").lower()
                a_intent = str(a.get("intent") or "").lower()
                is_contact = (
                    a_intent == "phone_contact_exchange"
                    or any(kw in a_lbl for kw in ("phone number", "contact info", "line id"))
                )
                if is_contact:
                    chk = a.get("check")
                    chk_tier = getattr(chk, "tier", None) or (chk.get("tier") if isinstance(chk, dict) else None)
                    if chk_tier in ("fail", "crit_fail"):
                        tgt = a.get("target_npc") or a.get("combat_target")
                        if not tgt:
                            tgt_partners = (
                                cur_res.get("dialogue_partners")
                                or stage_info.get("new_partners")
                                or session.get("dialogue_partners")
                                or []
                            )
                            if tgt_partners:
                                tgt = tgt_partners[0]
                        if tgt:
                            try:
                                db.set_contact_request_cooldown(session["id"], str(tgt), hours=24, until_next_day=True)
                                log.info("[ContactCooldown] Registered failed contact exchange cooldown for '%s' in session %s until next day.", tgt, session["id"])
                            except Exception:
                                pass

        if not is_retry and cur_partners and not _in_intimate_for_core and not game_engine.get_active_enemies(cur_res):
            try:
                from mechanics.social.conversation.conversation_choices import record_partner_conversation_turn
                lead_p_rec = str(cur_partners[0]).strip()
                was_partner_before = lead_p_rec.lower() in _pre_turn_dialogue_partners
                record_partner_conversation_turn(
                    session,
                    lead_p_rec,
                    actions,
                    party=party,
                    current_npcs=cur_res.get("npcs_present") or session.get("current_npcs"),
                    was_already_partner=was_partner_before,
                    persist_db=True,
                )
            except Exception as _led_err:
                log.warning("Failed recording partner conversation turn ledger: %s", _led_err)

    _ep_intents = {
        str(a.get("intent") or "").strip().lower()
        for a in (actions or []) if isinstance(a, dict)
    }

    def _exec_bundle_3(cur_res: dict, cur_partners: list, deferred_writes: Optional[list] = None) -> dict:
        _is_epilogue_turn = bool(
            session.get("epilogue_ready")
            or cur_res.get("epilogue_ready")
            or int(session.get("chapter") or 1) >= 11
            or ("epilogue_conclude_campaign" in _ep_intents)
            or ("epilogue_endless_mode" in _ep_intents)
        )
        raw_turn_choices = cur_res.get("next_choices") if cur_res.get("next_choices") is not None else cur_res.get("choices")
        hybrid_kwargs: dict[str, Any] = {
            "session": session,
            "party": party,
            "result": cur_res,
            "actions": actions,
            "stage_info": stage_info,
            "schedule_transition_choice": schedule_transition_choice,
            "schedule_stay_choice": schedule_stay_choice,
        }
        _pre_dps_htc = getattr(pre_state, "_pre_turn_dialogue_partners", None)
        if deferred_writes is not None or _pre_dps_htc is not None:
            import inspect
            _htc_sig = inspect.signature(game_engine.build_hybrid_turn_choices)
            _htc_has_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in _htc_sig.parameters.values()
            )
            if deferred_writes is not None and ("deferred_writes" in _htc_sig.parameters or _htc_has_var_kw):
                hybrid_kwargs["deferred_writes"] = deferred_writes
            if _pre_dps_htc is not None and ("pre_turn_dialogue_partners" in _htc_sig.parameters or _htc_has_var_kw):
                hybrid_kwargs["pre_turn_dialogue_partners"] = _pre_dps_htc
        hybrid_choices = game_engine.build_hybrid_turn_choices(
            raw_turn_choices or [],
            **hybrid_kwargs,
        )
        def _strip_notice_markup(raw_txt: Any) -> str:
            txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", str(raw_txt or ""))
            txt = re.sub(r"\*([^*]+)\*", r"\1", txt)
            txt = txt.replace("`", "")
            return re.sub(r"\s+", " ", txt).strip()

        def _append_scene_notice(
            target_res: dict,
            *,
            kind: str,
            icon: str,
            title: str,
            body: str,
        ) -> None:
            clean_title = _strip_notice_markup(title)
            clean_body = _strip_notice_markup(body)
            if not clean_title and not clean_body:
                return
            notices = target_res.setdefault("scene_notices", [])
            if not isinstance(notices, list):
                notices = []
                target_res["scene_notices"] = notices
            if any(
                isinstance(n, dict) and n.get("kind") == kind and n.get("title") == clean_title
                for n in notices
            ):
                return
            notices.append({
                "kind": kind,
                "icon": icon,
                "title": clean_title,
                "body": clean_body,
            })

        if _is_epilogue_turn:
            from game_engine.quests.quest_lifecycle import build_universal_epilogue_choices, resolve_epilogue_choice
            act_lbl_joined = " ".join(
                str(a.get("label") or a.get("action") or "").lower()
                for a in (actions or []) if isinstance(a, dict)
            )
            _chose_endless = (
                "epilogue_endless_mode" in _ep_intents
                or "continue in endless" in act_lbl_joined
                or "endless sandbox mode" in act_lbl_joined
            )
            _chose_archive = (
                "epilogue_conclude_campaign" in _ep_intents
                or "conclude campaign (archive chronicle)" in act_lbl_joined
                or "archive chronicle" in act_lbl_joined
            )
            if _chose_endless:
                session["epilogue_ready"] = False
                session["endless_mode_unlocked"] = True
                if session.get("id"):
                    try:
                        resolve_epilogue_choice(int(session["id"]), "epilogue_endless_mode", db.infer_session_turn(session))
                    except Exception:
                        pass
                _append_scene_notice(
                    cur_res,
                    kind="epilogue_endless",
                    icon="♾️",
                    title="Endless Sandbox Mode Unlocked",
                    body="Though the overarching campaign climax has concluded, your journey continues freely across the living world with side contracts, relationships, and regional events.",
                )
            elif _chose_archive:
                session["epilogue_ready"] = False
                session["campaign_archived"] = True
                session["chronicle_archived"] = True
                if session.get("id"):
                    try:
                        resolve_epilogue_choice(int(session["id"]), "epilogue_conclude_campaign", db.infer_session_turn(session))
                    except Exception:
                        pass
                _append_scene_notice(
                    cur_res,
                    kind="epilogue_archived",
                    icon="🏁",
                    title="Chronicle Archived — Campaign Complete",
                    body="Your party's deeds and legacy have been permanently sealed into the annals of the chronicle.",
                )
            elif session.get("epilogue_ready") or cur_res.get("epilogue_ready"):
                epilogue_opts = build_universal_epilogue_choices(scen_key)
                hybrid_choices = _merge_injected_choices(hybrid_choices, epilogue_opts, max_injected=4, min_scene_keep=4)

        if True:
            # Anomalous incursions & interactive site choices apply only in anomalous scenarios
            if True:
                if scenario_data.is_anomalous_incursions_scenario(scen_key):
                    # Daily Anomalous Incursions & Quest Non-Hostile Containment Choices
                    dp_end = ""
                    try:
                        from mechanics.world.events.anomalous import (
                            get_active_incursion_at_location,
                            is_non_hostile_entity_containment_waypoint,
                            extract_non_hostile_entity_name,
                            get_non_hostile_entity_temperament,
                            get_temperament_scene_hint,
                            build_non_hostile_narrative_choices,
                            build_sapient_anomaly_dialogue_choices,
                            sync_non_hostile_anomaly_scene_presence,
                            is_anomalous_scene_entity as _is_anomalous_scene_entity_b3,
                        )
                        if session.get("id"):
                            eff_loc_sync = str(cur_res.get("location") or session.get("current_location") or "")
                            eff_nid_sync = str(cur_res.get("current_node_id") or session.get("current_node_id") or "")
                            _b3_dead_low, _b3_dead_raw = _collect_dead_combatant_names_low(cur_res, session)
                            if _b3_dead_raw:
                                from mechanics.world.events.anomalous import prune_anomaly_from_scene_npcs as _prune_dead_anom
                                _prune_dead_anom(
                                    int(session["id"]),
                                    _b3_dead_raw[0],
                                    extra_names=_b3_dead_raw[1:],
                                    session=session,
                                    persist_db=True,
                                )
                            synced_npcs = sync_non_hostile_anomaly_scene_presence(
                                int(session["id"]),
                                session=session,
                                location_str=eff_loc_sync,
                                node_id=eff_nid_sync,
                                persist_db=True,
                            )
                            if _b3_dead_low:
                                synced_npcs = [
                                    n for n in (synced_npcs or [])
                                    if game_engine._get_npc_name(n).strip().lower() not in _b3_dead_low
                                ]
                            cur_res["npcs_present"] = synced_npcs
                            session["current_npcs"] = synced_npcs
                        cur_enemies_end = game_engine.get_active_enemies(cur_res) or game_engine.get_active_enemies(session) or []
                        lead_char_end = (party[0][0] if isinstance(party[0], (tuple, list)) else party[0]) if (party and party[0]) else None
                        if cur_res.get("has_exited_convo"):
                            dp_end = ""
                        elif "dialogue_partner" in cur_res:
                            dp_end = str(cur_res.get("dialogue_partner") or "").strip()
                        else:
                            dp_end = str(session.get("dialogue_partner") or "").strip()
                        if not cur_enemies_end and dp_end and _is_anomalous_scene_entity_b3(dp_end, session=session, current_npcs=cur_res.get("npcs_present")):
                            hybrid_choices = build_sapient_anomaly_dialogue_choices(
                                dp_end,
                                session_id=int(session["id"]) if session.get("id") else None,
                                session=session,
                                char=lead_char_end if isinstance(lead_char_end, dict) else None,
                            )
                        elif cur_enemies_end:
                            for e_sub in cur_enemies_end:
                                if isinstance(e_sub, dict) and (e_sub.get("requires_non_lethal_subdue") or e_sub.get("is_anomalous_manifestation")) and int(e_sub.get("hp", 0) or 0) > 0:
                                    e_hp = int(e_sub.get("hp", 10) or 10)
                                    e_max = max(1, int(e_sub.get("max_hp", 40) or 40))
                                    e_sap = str(e_sub.get("sapience") or ("sapient" if e_sub.get("requires_non_lethal_subdue") else "instinctual")).strip().lower()
                                    def_sub_pct = 0.50 if (not e_sub.get("requires_non_lethal_subdue") and e_sap == "instinctual") else 0.35
                                    sub_pct = float(e_sub.get("subdue_threshold_pct") or def_sub_pct)
                                    ent_disp = e_sub.get("name", "Entity")
                                    is_tb_exp = bool(e_sub.get("taboo_exploited") or e_sub.get("taboo_seal_unlocked"))
                                    is_dos_rev = bool(
                                        e_sub.get("dossier_revealed")
                                        or (isinstance(e_sub.get("anomaly_blueprint"), dict) and e_sub["anomaly_blueprint"].get("dossier_revealed"))
                                    )
                                    is_compulsive_ready = bool(e_sap == "compulsive" and (is_dos_rev or is_tb_exp))
                                    persuade_dc = 6 if (e_hp <= max(1, int(e_max * 0.50)) or is_tb_exp) else 8
                                    if is_dos_rev:
                                        persuade_dc = max(4, persuade_dc - 2)
                                    persuade_lbl = (
                                        f"🗣️ Enact Counter-Rite / Calm {ent_disp}"
                                        if e_sap == "compulsive"
                                        else f"🗣️ Persuade / Calm {ent_disp} (De-escalate)"
                                    )
                                    combat_nh_opts = []
                                    if e_hp <= max(1, int(e_max * sub_pct)) or bool(e_sub.get("is_breached")) or is_tb_exp:
                                        sub_lbl = f"🛡️ Subdue & Contain {ent_disp}"
                                        if not any(sub_lbl.lower() in str(c.get("label", "")).lower() for c in hybrid_choices if isinstance(c, dict)):
                                            combat_nh_opts.append({
                                                "label": sub_lbl,
                                                "stat": "FREE",
                                                "requirement": 0,
                                                "mp_cost": 0,
                                                "intent": "anomalous_incursion_action",
                                                "incursion_action": "subdue",
                                                "incursion_id": e_sub.get("incursion_id", ""),
                                                "quest_id": e_sub.get("linked_quest_id", ""),
                                            })
                                    if (e_sub.get("requires_non_lethal_subdue") or e_sap == "sapient" or is_compulsive_ready) and not any(persuade_lbl.lower() in str(c.get("label", "")).lower() for c in hybrid_choices if isinstance(c, dict)):
                                        combat_nh_opts.append({
                                            "label": persuade_lbl,
                                            "stat": "CHA",
                                            "requirement": persuade_dc,
                                            "mp_cost": 0,
                                            "intent": "anomalous_incursion_action",
                                            "incursion_action": "combat_persuade",
                                            "incursion_id": e_sub.get("incursion_id", ""),
                                            "quest_id": e_sub.get("linked_quest_id", ""),
                                        })
                                    if combat_nh_opts:
                                        hybrid_choices = combat_nh_opts + hybrid_choices
                        elif session.get("id"):
                            eff_loc_end = str(cur_res.get("location") or session.get("current_location") or "")
                            eff_nid_end = str(cur_res.get("current_node_id") or session.get("current_node_id") or "")
                            from mechanics.world.waypoints.core import get_active_local_quest_hooks
                            lead_uid_ch = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")

                            def _load_incursion_choice_context() -> tuple[Any, list[dict], Any, list[dict], list[dict]]:
                                local_q_hooks = get_active_local_quest_hooks(int(session["id"]), eff_loc_end) or []
                                nh_wp = next(
                                    (
                                        w for w in local_q_hooks
                                        if is_non_hostile_entity_containment_waypoint(
                                            w,
                                            all_wps=db.get_quest_waypoints(int(session["id"]), str(w.get("quest_id") or ""), w.get("sub_obj_id")) or [],
                                        )
                                    ),
                                    None,
                                )
                                if nh_wp:
                                    q_id_r = str(nh_wp.get("quest_id") or "")
                                    so_id_r = nh_wp.get("sub_obj_id")
                                    ent_r = extract_non_hostile_entity_name(nh_wp)
                                    nh_c = build_non_hostile_narrative_choices(
                                        ent_r,
                                        mode="quest",
                                        char=lead_char_end if isinstance(lead_char_end, dict) else None,
                                        quest_id=q_id_r,
                                        sub_obj_id=so_id_r,
                                        stage_index=int(nh_wp.get("stage_index", 2) or 2),
                                        is_story_quest=bool(nh_wp.get("is_story_quest")),
                                        contract_type=str(nh_wp.get("completion_trigger") or "skill_check"),
                                        session_id=int(session["id"]),
                                        include_converse=True,
                                    )
                                    return nh_wp, nh_c, None, [], []
                                act_inc = get_active_incursion_at_location(
                                    int(session["id"]),
                                    location_str=eff_loc_end,
                                    node_id=eff_nid_end,
                                )
                                inc_nh_c: list[dict] = []
                                lrn_sp: list[dict] = []
                                if act_inc and not act_inc.get("resolved"):
                                    if act_inc.get("subtype") == "non_hostile_entity":
                                        inc_nh_c = build_non_hostile_narrative_choices(
                                            act_inc["entity_name"],
                                            mode="incursion",
                                            char=lead_char_end if isinstance(lead_char_end, dict) else None,
                                            incursion_id=act_inc["incursion_id"],
                                            breach_id=act_inc["incursion_id"],
                                            session_id=int(session["id"]),
                                            include_converse=True,
                                        )
                                    if lead_uid_ch and act_inc.get("subtype") != "hostile_breach":
                                        lrn_sp = db.get_learned_spells(
                                            lead_uid_ch,
                                            char=lead_char_end if isinstance(lead_char_end, dict) else None,
                                            session_id=int(session["id"]),
                                        ) or []
                                return None, [], act_inc, inc_nh_c, lrn_sp

                            nh_q_wp, nh_q_choices, active_inc, inc_nh_choices, learned_sp = _load_incursion_choice_context()
                            if nh_q_wp:
                                q_id_nh = str(nh_q_wp.get("quest_id") or "")
                                ent_nm_q = extract_non_hostile_entity_name(nh_q_wp)
                                temp_q = get_non_hostile_entity_temperament(seed_key=q_id_nh, quest_notes=str(nh_q_wp.get("quest_notes") or ""))
                                existing_apps = {
                                    str(c.get("approach") or "")
                                    for c in hybrid_choices
                                    if isinstance(c, dict) and c.get("quest_id") == q_id_nh
                                }
                                missing_q_opts = [o for o in nh_q_choices if o.get("approach") not in existing_apps]
                                if missing_q_opts:
                                    hybrid_choices = _merge_injected_choices(
                                        hybrid_choices,
                                        missing_q_opts,
                                        max_injected=6,
                                        min_scene_keep=4,
                                    )
                                temp_hint_q = get_temperament_scene_hint(ent_nm_q, temp_q)
                                if ent_nm_q.lower() not in str(cur_res.get("next_narrative") or "").lower():
                                    _append_scene_notice(
                                        cur_res,
                                        kind="non_hostile_entity",
                                        icon="🕊️",
                                        title="Non-Hostile Entity Encounter",
                                        body=temp_hint_q,
                                    )
                            else:
                                if active_inc and not active_inc.get("resolved"):
                                    inc_id = active_inc["incursion_id"]
                                    ent_nm = active_inc["entity_name"]
                                    pref_stat = str(active_inc.get("preferred_stat") or "INT").upper()
                                    inc_opts = []
                                    if isinstance(active_inc.get("anomaly_blueprint"), dict) and not active_inc.get("dossier_revealed"):
                                        inc_opts.append({
                                            "label": f"🔍 Scan Anomaly Dossier: {ent_nm} (Optional)",
                                            "stat": "PER",
                                            "requirement": 5,
                                            "mp_cost": 0,
                                            "intent": "anomalous_incursion_action",
                                            "incursion_action": "reveal_dossier",
                                            "incursion_id": inc_id,
                                            "breach_id": inc_id,
                                        })
                                    if active_inc.get("subtype") == "hostile_breach":
                                        inc_opts.append({
                                            "label": f"⚔️ Engage Anomaly Breach: {ent_nm} (Optional)",
                                            "stat": "STR",
                                            "requirement": 6,
                                            "mp_cost": 0,
                                            "intent": "anomalous_incursion_action",
                                            "incursion_action": "attack",
                                            "incursion_id": inc_id,
                                            "breach_id": inc_id,
                                        })
                                    elif active_inc.get("subtype") == "non_hostile_entity":
                                        inc_opts.extend(inc_nh_choices)
                                    else:
                                        inc_opts.append({
                                            "label": f"🔬 Analyze & Seal {ent_nm} (Optional)",
                                            "stat": pref_stat,
                                            "requirement": 7,
                                            "mp_cost": 0,
                                            "intent": "anomalous_incursion_action",
                                            "incursion_action": "analyze",
                                            "incursion_id": inc_id,
                                            "breach_id": inc_id,
                                        })
                                    # Offer Sacred/Sealing Ability option if operative knows any ability
                                    if lead_uid_ch and active_inc.get("subtype") != "hostile_breach" and learned_sp:
                                        inc_opts.append({
                                            "label": f"✨ Use Sealing Ability on {ent_nm} (Optional)",
                                            "stat": "INT",
                                            "requirement": 5,
                                            "mp_cost": 8,
                                            "intent": "anomalous_incursion_action",
                                            "incursion_action": "seal_ability",
                                            "incursion_id": inc_id,
                                            "breach_id": inc_id,
                                        })
                                    hybrid_choices = _merge_injected_choices(
                                        hybrid_choices,
                                        inc_opts,
                                        max_injected=4,
                                        min_scene_keep=4,
                                    )
                                    if ent_nm.lower() not in str(cur_res.get("next_narrative") or "").lower():
                                        extra_temp_note = ""
                                        if active_inc.get("subtype") == "non_hostile_entity":
                                            inc_temp = get_non_hostile_entity_temperament(
                                                seed_key=inc_id,
                                                explicit=str(active_inc.get("temperament") or ""),
                                            )
                                            extra_temp_note = " " + get_temperament_scene_hint(ent_nm, inc_temp)
                                        _inc_body = (
                                            f"{active_inc.get('description', '')}{extra_temp_note} "
                                            f"(Manifestation: {ent_nm} — optional: engage or contain for bonus rewards, or bypass safely.)"
                                        ).strip()
                                        _append_scene_notice(
                                            cur_res,
                                            kind="anomaly_breach",
                                            icon="🌀",
                                            title="Active Anomaly Breach — Optional",
                                            body=_inc_body,
                                        )
                    except Exception as _inc_ch_err:
                        log.warning("Failed anomalous incursion choice injection: %s", _inc_ch_err)

                    try:
                        if (
                            session.get("id")
                            and not game_engine.get_active_enemies(cur_res)
                            and not game_engine.get_active_enemies(session)
                            and not dp_end
                        ):
                            from mechanics.world.anomalies.sites import (
                                build_site_harvest_choices,
                                build_site_puzzle_choices,
                                has_quest_or_breach_priority_at_node,
                            )
                            _site_loc_end = str(cur_res.get("location") or session.get("current_location") or "")
                            _site_nid_end = str(cur_res.get("current_node_id") or session.get("current_node_id") or "")
                            _site_inv_end = (party[0][1] if (party and isinstance(party[0], (tuple, list)) and len(party[0]) > 1) else [])

                            def _build_site_post_choices_bundle() -> list[dict]:
                                try:
                                    _site_day_end, _site_min_end, _ = db.get_session_time(int(session["id"]))
                                except Exception:
                                    _site_day_end = int(session.get("current_day", 1) or 1)
                                    _site_min_end = int(session.get("current_minute", 720) or 720)
                                _has_site_prio = has_quest_or_breach_priority_at_node(
                                    int(session["id"]),
                                    location_str=_site_loc_end,
                                    node_id=_site_nid_end,
                                )
                                if _has_site_prio:
                                    return []
                                _puz_opts = build_site_puzzle_choices(
                                    int(session["id"]),
                                    location_str=_site_loc_end,
                                    node_id=_site_nid_end,
                                    scen_key=scen_key,
                                    current_day=int(_site_day_end or 1),
                                    current_minute=int(_site_min_end or 720),
                                    inventory=_site_inv_end,
                                    has_priority_event=False,
                                    session=session,
                                )
                                _har_opts = build_site_harvest_choices(
                                    int(session["id"]),
                                    location_str=_site_loc_end,
                                    node_id=_site_nid_end,
                                    scen_key=scen_key,
                                    current_day=int(_site_day_end or 1),
                                    has_priority_event=False,
                                )
                                return _puz_opts + _har_opts

                            _site_opts = _build_site_post_choices_bundle()
                            if _site_opts:
                                _existing_site_lbls = {str(c.get("label") or "") for c in hybrid_choices if isinstance(c, dict)}
                                _new_site_opts = [o for o in _site_opts if o.get("label") not in _existing_site_lbls]
                                if _new_site_opts:
                                    hybrid_choices = _merge_injected_choices(
                                        hybrid_choices,
                                        _new_site_opts,
                                        max_injected=4,
                                        min_scene_keep=4,
                                    )
                    except Exception as _site_ch_err:
                        log.warning("Failed anomalous site choice injection: %s", _site_ch_err)

                if hs_turn_events:
                    if hs_turn_events.get("override_location"):
                        cur_res["location"] = hs_turn_events["override_location"]
                    if hs_turn_events.get("override_node_id"):
                        cur_res["current_node_id"] = hs_turn_events["override_node_id"]
                    if hs_turn_events.get("dialogue_partners") and not has_exited_convo and not cur_res.get("has_exited_convo"):
                        _hs_post_dps = [str(p).strip() for p in hs_turn_events["dialogue_partners"] if str(p or "").strip()]
                        if _hs_post_dps:
                            _merged_dps = list(cur_res.get("dialogue_partners") or cur_partners or [])
                            for _hp in _hs_post_dps:
                                if not any(str(x).strip().lower() == _hp.lower() for x in _merged_dps):
                                    _merged_dps.append(_hp)
                                if not any(str(x).strip().lower() == _hp.lower() for x in cur_partners):
                                    cur_partners.append(_hp)
                            cur_res["dialogue_partners"] = _merged_dps
                            cur_res["dialogue_partner"] = _merged_dps[0]
                            _cur_npcs_list = list(cur_res.get("npcs_present") or [])
                            for _hp in _hs_post_dps:
                                if not any(
                                    str((n.get("name") if isinstance(n, dict) else n) or "").strip().lower() == _hp.lower()
                                    for n in _cur_npcs_list
                                ):
                                    _cur_npcs_list.append({"name": _hp, "stage_role": "active_partner"})
                            cur_res["npcs_present"] = _cur_npcs_list
                    if hs_turn_events.get("choices"):
                        hybrid_choices = _merge_injected_choices(
                            hybrid_choices,
                            hs_turn_events["choices"],
                            max_injected=4,
                            min_scene_keep=4,
                        )
                    if hs_turn_events.get("callout"):
                        _hs_ev_t = str(hs_turn_events.get("event_type") or "")
                        _hs_icon, _hs_title = (
                            ("💝", "Gift Received")
                            if _hs_ev_t == "valentine_chocolate_approach"
                            else (
                                ("🤫", "Secret Affair Discovered")
                                if _hs_ev_t == "discreet_affair"
                                else ("👀", "Secluded Encounter")
                            )
                        )
                        _append_scene_notice(
                            cur_res,
                            kind=_hs_ev_t or "campus_event",
                            icon=_hs_icon,
                            title=_hs_title,
                            body=str(hs_turn_events["callout"]),
                        )

                try:
                    from mechanics.stealth import inject_covert_exploration_choices
                    _sess_for_stealth = dict(session) if isinstance(session, dict) else {}
                    _sess_for_stealth["dialogue_partners"] = list(cur_partners or [])
                    _sess_for_stealth["dialogue_partner"] = cur_partners[0] if cur_partners else None
                    hybrid_choices = inject_covert_exploration_choices(hybrid_choices, _sess_for_stealth)
                except Exception as _st_ch_err:
                    log.warning("Failed covert choice injection: %s", _st_ch_err)

                if cur_partners and not _in_intimate_for_core and not game_engine.get_active_enemies(cur_res):
                    try:
                        from mechanics.social.conversation.conversation_choices import pin_dialogue_exit_last
                        hybrid_choices = pin_dialogue_exit_last(
                            hybrid_choices,
                            cur_partners,
                            max_total=8,
                        )
                    except Exception as _pin_err:
                        log.warning("Failed pinning dialogue exit choice: %s", _pin_err)

                _pres_and_party_low = {
                    game_engine._get_npc_name(n).strip().lower()
                    for n in (cur_res.get("npcs_present") or session.get("current_npcs") or [])
                    if game_engine._get_npc_name(n)
                } | {
                    str(enm.get("name") or "").strip().lower()
                    for enm in (cur_res.get("nearby_enemies") or session.get("nearby_enemies") or [])
                    if isinstance(enm, dict) and enm.get("name")
                }
                if isinstance(session, dict) and session.get("character_name"):
                    _pres_and_party_low.add(str(session["character_name"]).strip().lower())
                for _pm_ch in (party or []):
                    _p_obj_ch = _pm_ch[0] if isinstance(_pm_ch, (tuple, list)) and _pm_ch else _pm_ch
                    if isinstance(_p_obj_ch, dict) and _p_obj_ch.get("name"):
                        _pres_and_party_low.add(str(_p_obj_ch["name"]).strip().lower())
                _dead_choice_low, _ = _collect_dead_combatant_names_low(cur_res, session)
                _rej_target_low: set[str] = {
                    str(rj.get("npc") or "").strip().lower()
                    for rj in (cur_res.get("_cast_rejections") or [])
                    if isinstance(rj, dict) and rj.get("npc")
                } | _dead_choice_low
                _present_objs_for_pose = list(
                    cur_res.get("npcs_present") or session.get("current_npcs") or []
                ) + list(cur_res.get("nearby_enemies") or session.get("nearby_enemies") or [])
                for _ap_nm in (cur_res.get("actor_poses") or {}):
                    _ap_str = str(_ap_nm or "").strip()
                    _ap_low = _ap_str.lower()
                    if _ap_low and _ap_low not in ("player", "you") and _ap_low not in _pres_and_party_low:
                        if not resolve_present_pose_actor(
                            _ap_str,
                            _present_objs_for_pose,
                            party_names=_pres_and_party_low | {"player", "you"},
                        ):
                            _rej_target_low.add(_ap_low)
                for _ag_r in (
                    session.get("anomalous_agent_roster")
                    or ((session.get("extra") or {}).get("anomalous_agent_roster") if isinstance(session.get("extra"), dict) else None)
                    or []
                ):
                    if isinstance(_ag_r, dict) and _ag_r.get("name"):
                        _ag_low = str(_ag_r["name"]).strip().lower()
                        if _ag_low not in _pres_and_party_low:
                            _rej_target_low.add(_ag_low)
                if _rej_target_low:
                    hybrid_choices = [
                        ch for ch in hybrid_choices
                        if not (
                            isinstance(ch, dict)
                            and not is_movement_intent(ch.get("intent"))
                            and str(ch.get("intent") or "").strip().lower() != "phone_comm"
                            and str(ch.get("target_npc") or "").strip().lower() in _rej_target_low
                        )
                    ]

                hybrid_choices = game_engine.order_choices_canonically(
                    hybrid_choices,
                    in_dialogue=bool(cur_partners and not _in_intimate_for_core),
                    in_combat=bool(game_engine.get_active_enemies(cur_res) or game_engine.get_active_enemies(session)),
                    in_intimate=bool(_in_intimate_for_core),
                )
                cur_res["choices"] = hybrid_choices
                cur_res["next_choices"] = hybrid_choices
                cur_res["_hybrid_choices_built"] = True

                if _pre_turn_site_items_by_uid and isinstance(cur_res, dict):
                    cur_res["_site_items_gained"] = _pre_turn_site_items_by_uid

                if isinstance(cur_res, dict):
                    _end_nid_fp = str(cur_res.get("current_node_id") or session.get("current_node_id") or "")
                    _end_sid_fp = int(session.get("id") or 0) if isinstance(session, dict) else 0
                    _llm_pose_fp = session.pop("_llm_pose_focal_point", None) if isinstance(session, dict) else None
                    _anchored_end = set(stage_info.get("anchored_actor_keys") or ())
                    _lead_end_key = resolve_player_actor_key(actions[0] if actions else None, session=session, party=party)
                    _lead_took_struct = (
                        (_lead_end_key in _anchored_end)
                        if _anchored_end
                        else bool(stage_info.get("player_took_prop_anchor_this_turn"))
                    )
                    if _llm_pose_fp and not _lead_took_struct:
                        _clean_llm_fp = humanize_focal_point(
                            _llm_pose_fp,
                            session_id=_end_sid_fp,
                            node_id=_end_nid_fp,
                            scenario_key=scen_key,
                            char_name=_lead_fp_cname,
                        )
                        cur_res["focal_point"] = _clean_llm_fp
                        session["focal_point"] = _clean_llm_fp
                    elif "focal_point" in stage_info:
                        _raw_stage_fp = stage_info["focal_point"]
                        _clean_stage_fp = (
                            humanize_focal_point(
                                _raw_stage_fp,
                                session_id=_end_sid_fp,
                                node_id=_end_nid_fp,
                                scenario_key=scen_key,
                                char_name=_lead_fp_cname,
                            )
                            if _raw_stage_fp
                            else _raw_stage_fp
                        )
                        cur_res["focal_point"] = _clean_stage_fp
                        session["focal_point"] = _clean_stage_fp
                    from localization import format_talking_with_label, is_dialogue_focal_label

                    _stage_st_end = session.setdefault("scene_stage_state", {}) if isinstance(session, dict) else {}
                    _p_anchors_end = _stage_st_end.setdefault("player_anchors", {}) if isinstance(_stage_st_end, dict) else {}
                    _lead_rec_end = dict(_p_anchors_end.get(_lead_end_key) or {}) if isinstance(_p_anchors_end, dict) else {}
                    _has_real_prop_anchor = bool(
                        _lead_took_struct
                        or _llm_pose_fp
                        or _lead_rec_end.get("anchor_prop_slug")
                        or _lead_rec_end.get("cover_active")
                        or (isinstance(_stage_st_end, dict) and _stage_st_end.get("active_threshold_barrier"))
                    )
                    _in_active_noncombat_dlg = bool(
                        cur_partners
                        and not _in_intimate_for_core
                        and not is_in_combat(session)
                        and not game_engine.get_active_enemies(cur_res)
                    )

                    def _ensure_stage_state_persisted() -> None:
                        if not (_end_sid_fp and isinstance(_stage_st_end, dict)):
                            return
                        if deferred_writes is not None:
                            has_patch = any(
                                isinstance(getattr(fn, "_session_extra_patch", None), tuple)
                                and len(getattr(fn, "_session_extra_patch")) == 2
                                and isinstance(getattr(fn, "_session_extra_patch")[1], dict)
                                and "scene_stage_state" in getattr(fn, "_session_extra_patch")[1]
                                for fn in deferred_writes
                            )
                            if not has_patch:
                                def _flush_dlg_stage(_sid: Any = _end_sid_fp, _st: dict = _stage_st_end) -> None:
                                    try:
                                        db.update_session(_sid, extra={"scene_stage_state": _st})
                                    except Exception:
                                        pass

                                _flush_dlg_stage._session_extra_patch = (int(_end_sid_fp), {"scene_stage_state": _stage_st_end})
                                deferred_writes.append(_flush_dlg_stage)
                        else:
                            try:
                                db.update_session(int(_end_sid_fp), extra={"scene_stage_state": _stage_st_end})
                            except Exception:
                                pass

                    if _in_active_noncombat_dlg and not _has_real_prop_anchor:
                        _sess_lang_fp = str(session.get("narration_language") or session.get("language") or "en")
                        _dlg_fp = format_talking_with_label(cur_partners, language=_sess_lang_fp)
                        if _dlg_fp:
                            cur_res["focal_point"] = _dlg_fp
                            session["focal_point"] = _dlg_fp
                            _dlg_anchor = {
                                "focal_point": _dlg_fp,
                                "anchor_prop_slug": "",
                                "cover_active": False,
                                "is_dialogue_focal": True,
                            }
                            if _lead_fp_cname:
                                _dlg_anchor["char_name"] = _lead_fp_cname
                            _p_anchors_end[_lead_end_key] = _dlg_anchor
                            _ensure_stage_state_persisted()
                    elif not _in_active_noncombat_dlg and not _lead_took_struct and not _llm_pose_fp:
                        _cur_fp_val = str(
                            cur_res.get("focal_point")
                            if cur_res.get("focal_point") is not None
                            else (session.get("focal_point") or "")
                        )
                        if _lead_rec_end.get("is_dialogue_focal") or is_dialogue_focal_label(_cur_fp_val):
                            cur_res["focal_point"] = ""
                            session["focal_point"] = ""
                            _clr_anchor = {
                                "focal_point": "",
                                "anchor_prop_slug": "",
                                "cover_active": False,
                                "is_dialogue_focal": False,
                            }
                            if _lead_fp_cname:
                                _clr_anchor["char_name"] = _lead_fp_cname
                            _p_anchors_end[_lead_end_key] = _clr_anchor
                            _ensure_stage_state_persisted()
                    if session.get("id"):
                        if "previous_node_id" in session:
                            cur_res["_staged_previous_node_id"] = session["previous_node_id"]
                        if stage_info.get("waiting_outside_companions_dirty"):
                            cur_res["_staged_waiting_outside_companions"] = list(
                                stage_info.get("waiting_outside_companions") or []
                            )
                        if isinstance(stage_info.get("relocation_extra_updates"), dict) and stage_info["relocation_extra_updates"]:
                            cur_res["_staged_relocation_extra"] = dict(stage_info["relocation_extra_updates"])
                        if isinstance(stage_info.get("pending_realm_ops"), dict) and stage_info["pending_realm_ops"]:
                            cur_res["_staged_realm_ops"] = dict(stage_info["pending_realm_ops"])
                    if stage_info.get("schedule_departed_npcs"):
                        cur_res["schedule_departed_npcs"] = stage_info["schedule_departed_npcs"]

                    try:
                        from mechanics.social.conversation.activity_tags import sync_scene_npc_activities

                        _act_loc_end = str(cur_res.get("location") or session.get("current_location") or "")
                        _act_nid_end = str(cur_res.get("current_node_id") or session.get("current_node_id") or "")
                        _act_dps_end = (
                            []
                            if cur_res.get("has_exited_convo")
                            else (
                                cur_res.get("dialogue_partners")
                                if "dialogue_partners" in cur_res
                                else session.get("dialogue_partners")
                            )
                        )
                        _pre_act_by_low = {
                            game_engine._get_npc_name(pn).strip().lower(): pn
                            for pn in (pre_turn_stage_npcs or [])
                            if isinstance(pn, dict) and game_engine._get_npc_name(pn).strip() and pn.get("activity_tag")
                        }
                        _act_loc_changed_post = bool(
                            (_act_loc_end and stage_info.get("old_location") and _act_loc_end != stage_info.get("old_location"))
                            or (
                                _act_nid_end
                                and stage_info.get("old_node_id")
                                and str(_act_nid_end) != str(stage_info.get("old_node_id"))
                            )
                        )
                        _act_dp_lows_end = {
                            str(p or "").strip().lower()
                            for p in (
                                [_act_dps_end]
                                if isinstance(_act_dps_end, str)
                                else (_act_dps_end or [])
                            )
                            if str(p or "").strip()
                        }
                        _has_explicit_time_skip = any(
                            isinstance(a, dict) and (a.get("sleep_mode") or int(a.get("skip_minutes") or 0) > 0)
                            for a in (actions or [])
                        )
                        _preserve_bystander_act = (
                            not _act_loc_changed_post
                            and not _has_explicit_time_skip
                            and not bool(cur_res.get("nearby_enemies"))
                            and not bool(session.get("in_combat"))
                            and not bool(session.get("in_erotic_scene"))
                        )
                        def _restore_stable_bystander_activities(npc_list: list) -> None:
                            if not _preserve_bystander_act or not _pre_act_by_low:
                                return
                            for _en_a in npc_list:
                                if not isinstance(_en_a, dict):
                                    continue
                                _nm_a = game_engine._get_npc_name(_en_a).strip().lower()
                                if not _nm_a or _nm_a in _act_dp_lows_end:
                                    continue
                                _prev_a = _pre_act_by_low.get(_nm_a)
                                if not _prev_a:
                                    continue
                                _was_dp = str(_prev_a.get("stage_role") or "") == "active_partner"
                                _now_dp = str(_en_a.get("stage_role") or "") == "active_partner"
                                if _was_dp != _now_dp or str(_en_a.get("activity_mode") or "") == "joined":
                                    continue
                                for _ak in ("activity_key", "activity_tag", "secondary_tag", "activity_mode"):
                                    if _prev_a.get(_ak):
                                        _en_a[_ak] = _prev_a[_ak]
                        if isinstance(cur_res.get("npcs_present"), list):
                            sync_scene_npc_activities(
                                cur_res["npcs_present"],
                                session=session,
                                dialogue_partners=_act_dps_end,
                                location=_act_loc_end,
                                node_id=_act_nid_end,
                                scenario=str(session.get("scenario") or scen_key),
                                extra_enemies=cur_res.get("nearby_enemies"),
                            )
                            _restore_stable_bystander_activities(cur_res["npcs_present"])
                        if isinstance(session.get("current_npcs"), list):
                            sync_scene_npc_activities(
                                session["current_npcs"],
                                session=session,
                                dialogue_partners=_act_dps_end,
                                location=_act_loc_end,
                                node_id=_act_nid_end,
                                scenario=str(session.get("scenario") or scen_key),
                                extra_enemies=cur_res.get("nearby_enemies"),
                            )
                            _restore_stable_bystander_activities(session["current_npcs"])
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception as _post_act_err:
                        log.debug("Post-turn activity sync skipped (non-fatal): %s", _post_act_err)

                    try:
                        from game_engine.text.pronoun_resolver import annotate_turn_pronouns
                        cur_res = annotate_turn_pronouns(cur_res, session=session, party=party)
                    except Exception:
                        pass

        return cur_res

    def _run_post_llm_unified_sync() -> dict[str, Any]:
        hook_ran_in_uow = False
        with (db.UnitOfWork() if session.get("id") else nullcontext()) as uow_conn:
            post_deferred_writes: list = []
            b1_res, post_loc_on, o_loc, n_loc, n_nid, b1_has_exited, b1_partners = _exec_bundle_1(
                list(new_partners),
                deferred_writes=post_deferred_writes,
            )
            if post_loc_on and cast_plan is not None and not is_in_combat(session):
                try:
                    from game_engine.npcs.cast_contract import evaluate_cast_contract_precheck
                    cc_violations, need_llm_repair = evaluate_cast_contract_precheck(
                        b1_res,
                        present_npcs=cast_plan.present_npcs,
                        party=party,
                        session=session,
                    )
                    if need_llm_repair:
                        for _pw_fn in post_deferred_writes:
                            _pw_fn()
                        return {
                            "stage": "need_cast_repair",
                            "result": b1_res,
                            "post_loc_enabled": post_loc_on,
                            "old_loc": o_loc,
                            "new_loc": n_loc,
                            "new_node_id": n_nid,
                            "has_exited_convo": b1_has_exited,
                            "new_partners": b1_partners,
                            "violations": cc_violations,
                        }
                except Exception as _cc_err:
                    log.warning("Cast contract check failed: %s", _cc_err)

            b2_res, b2_partners, b2_has_exited, b2_out_nar, b2_nxt_nar, app_enc_txt = _exec_bundle_2(
                b1_res, b1_partners, b1_has_exited, outcome_narrative, next_narrative, post_loc_on, n_nid,
                reloc_deferred_writes=post_deferred_writes,
            )
            if app_enc_txt and stream_callback:
                for _pw_fn in post_deferred_writes:
                    _pw_fn()
                return {
                    "stage": "need_stream_append",
                    "result": b2_res,
                    "post_loc_enabled": post_loc_on,
                    "old_loc": o_loc,
                    "new_loc": n_loc,
                    "new_node_id": n_nid,
                    "has_exited_convo": b2_has_exited,
                    "new_partners": b2_partners,
                    "outcome_narrative": b2_out_nar,
                    "next_narrative": b2_nxt_nar,
                    "appended_encounter_text": app_enc_txt,
                }

            _exec_mid_sync_steps(b2_res, b2_partners)
            if isinstance(b2_res, dict):
                b2_res = _exec_bundle_3(b2_res, b2_partners, deferred_writes=post_deferred_writes)
            if post_llm_hook is not None:
                post_llm_hook(b2_res, uow_conn, post_deferred_writes)
                hook_ran_in_uow = True
            else:
                for _pw_fn in post_deferred_writes:
                    _pw_fn()
        if hook_ran_in_uow:
            try:
                db.maybe_run_wal_maintenance()
            except Exception as _wal_err:
                log.warning("WAL maintenance check failed: %s", _wal_err)
        return {
            "stage": "done",
            "result": b2_res,
            "post_loc_enabled": post_loc_on,
            "old_loc": o_loc,
            "new_loc": n_loc,
            "new_node_id": n_nid,
            "has_exited_convo": b2_has_exited,
            "new_partners": b2_partners,
            "outcome_narrative": b2_out_nar,
            "next_narrative": b2_nxt_nar,
            "appended_encounter_text": app_enc_txt,
        }

    def _run_post_llm_from_b2(
        b2_in_res: Any,
        b2_partners: list,
        b2_has_exited: bool,
        b2_out_nar: str,
        b2_nxt_nar: str,
        post_loc_on: bool,
        n_nid: Any,
    ) -> dict[str, Any]:
        hook_ran_in_uow = False
        with (db.UnitOfWork() if session.get("id") else nullcontext()) as uow_conn:
            reloc_deferred_writes_b2: list = []
            b2_res, out_partners, out_exited, out_nar, nxt_nar, app_enc_txt = _exec_bundle_2(
                b2_in_res, b2_partners, b2_has_exited, b2_out_nar, b2_nxt_nar, post_loc_on, n_nid,
                reloc_deferred_writes=reloc_deferred_writes_b2,
            )
            if app_enc_txt and stream_callback:
                for _reloc_fn in reloc_deferred_writes_b2:
                    _reloc_fn()
                return {
                    "stage": "need_stream_append",
                    "result": b2_res,
                    "new_partners": out_partners,
                    "has_exited_convo": out_exited,
                    "outcome_narrative": out_nar,
                    "next_narrative": nxt_nar,
                    "appended_encounter_text": app_enc_txt,
                }
            _exec_mid_sync_steps(b2_res, out_partners)
            if isinstance(b2_res, dict):
                b2_res = _exec_bundle_3(b2_res, out_partners)
            if post_llm_hook is not None:
                post_llm_hook(b2_res, uow_conn, reloc_deferred_writes_b2)
                hook_ran_in_uow = True
            else:
                for _reloc_fn in reloc_deferred_writes_b2:
                    _reloc_fn()
        if hook_ran_in_uow:
            try:
                db.maybe_run_wal_maintenance()
            except Exception as _wal_err:
                log.warning("WAL maintenance check failed: %s", _wal_err)
        return {
            "stage": "done",
            "result": b2_res,
            "new_partners": out_partners,
            "has_exited_convo": out_exited,
            "outcome_narrative": out_nar,
            "next_narrative": nxt_nar,
            "appended_encounter_text": app_enc_txt,
        }

    def _run_post_llm_from_mid(cur_res: Any, cur_partners: list) -> Any:
        hook_ran_in_uow = False
        with (db.UnitOfWork() if session.get("id") else nullcontext()) as uow_conn:
            _exec_mid_sync_steps(cur_res, cur_partners)
            if isinstance(cur_res, dict):
                cur_res = _exec_bundle_3(cur_res, cur_partners)
            if post_llm_hook is not None:
                post_llm_hook(cur_res, uow_conn, [])
                hook_ran_in_uow = True
        if hook_ran_in_uow:
            try:
                db.maybe_run_wal_maintenance()
            except Exception as _wal_err:
                log.warning("WAL maintenance check failed: %s", _wal_err)
        return cur_res

    sync_res = await (
        _await_uninterruptible_post(adb(_run_post_llm_unified_sync))
        if post_llm_hook is not None
        else adb(_run_post_llm_unified_sync)
    )
    result = sync_res["result"]
    _post_loc_enabled = sync_res["post_loc_enabled"]
    old_loc = sync_res["old_loc"]
    new_loc = sync_res["new_loc"]
    new_node_id = sync_res["new_node_id"]
    has_exited_convo = sync_res["has_exited_convo"]
    new_partners = sync_res["new_partners"]

    if sync_res["stage"] == "need_cast_repair":
        try:
            from game_engine.npcs.cast_contract import repair_cast_contract_violations
            await repair_cast_contract_violations(
                result,
                present_npcs=cast_plan.present_npcs,
                party=party,
                session=session,
                scenario_label=str(session.get("scenario") or ""),
                prechecked_violations=sync_res.get("violations"),
            )
        except Exception as _cc_err:
            log.warning("Cast contract check failed: %s", _cc_err)
        _b2_coro = adb(
            _run_post_llm_from_b2,
            result,
            new_partners,
            has_exited_convo,
            outcome_narrative,
            next_narrative,
            _post_loc_enabled,
            new_node_id,
        )
        sync_res = await (
            _await_uninterruptible_post(_b2_coro) if post_llm_hook is not None else _b2_coro
        )
        result = sync_res["result"]
        new_partners = sync_res["new_partners"]
        has_exited_convo = sync_res["has_exited_convo"]

    if sync_res["stage"] == "need_stream_append":
        appended_encounter_text = sync_res.get("appended_encounter_text") or ""
        if appended_encounter_text and stream_callback:
            try:
                if getattr(stream_callback, "_accepts_field", False):
                    await stream_callback(f"\n\n{appended_encounter_text}", "next_narrative")
                else:
                    await stream_callback(f"\n\n{appended_encounter_text}")
            except Exception:
                pass
        _mid_coro = adb(_run_post_llm_from_mid, result, new_partners)
        result = await (_await_uninterruptible_post(_mid_coro) if post_llm_hook is not None else _mid_coro)

    return result
