from __future__ import annotations

import asyncio
import copy
import json
import os
import random
import re
import tempfile
import time
from content.character_data import (
    EQUIPMENT_SLOTS,
    MAX_LEVEL,
    XP_REWARDS,
    derive_hp,
    derive_mp,
    xp_multiplier,
    xp_needed_for_level,
)
from content.scenario_data import is_non_combat_scenario
from mechanics.attributes import APEX_MIN_LEVEL, evaluate_attribute_passives
import db
from db import adb
import game_engine
import llm_client
from content import scenario_data
from mechanics.economy.merchant import apply_merchant_encounter_result
from mechanics.narrative.scene.intent import is_movement_intent
from mechanics.world.calendar import normalize_season_length
from services import crash_capture
from services.task_supervisor import task_supervisor
from typing import Any, Dict, List, Optional, Tuple
from .models import (
    TurnPhaseTimer,
    TurnResponse,
    _BACKGROUND_TASKS,
    _callable_accepts_kwarg,
    _get_turn_service,
    _is_llm_unavailable_exception,
    active_turn_timer,
    get_active_turn_timer,
    log,
)


def _select_chapter_prewarm_args(
    session_id: int,
    cur_ch: int,
    session: Dict[str, Any],
    last_pw_ch: Any,
) -> Optional[Tuple[int, int]]:
    """Determine `(current_chapter, target_chapter)` for background chapter prewarming."""
    if cur_ch >= 11:
        return None
    _pw_phase = str(session.get("campaign_phase") or "").strip().lower()
    _pw_bridge = session.get("chapter_bridge") if isinstance(session.get("chapter_bridge"), dict) else {}
    if _pw_phase == "chapter_aftermath" and _pw_bridge.get("to_chapter"):
        _tgt_bridge_ch = int(_pw_bridge["to_chapter"])
        if last_pw_ch != _tgt_bridge_ch:
            return (cur_ch, _tgt_bridge_ch)
        return None
    _target_pw_ch = 1 if _pw_phase == "prologue" else (cur_ch + 1)
    if last_pw_ch == _target_pw_ch:
        return None
    active_sq = db.get_active_story_quest(session_id, resolve_schedule=False)
    if not active_sq:
        return None
    sq_dos = db.get_quest_dossier(session_id, str(active_sq.get("quest_id") or ""))
    climax_sp = (sq_dos or {}).get("climax_spec") or {}
    m_stages = climax_sp.get("main_stages") or []
    stage2_active = any(
        (int(ms.get("stage_index") or 0) >= 2 and ms.get("status") in ("active", "completed"))
        for ms in m_stages
    ) or any(
        bool(int(so.get("completed_stages") or 0) >= 1 or int(so.get("stage_index") or 1) >= 2)
        for so in (active_sq.get("sub_objectives") or [])
        if isinstance(so, dict)
    )
    if not stage2_active:
        return None
    return (0 if _pw_phase == "prologue" else cur_ch, _target_pw_ch)


def _commit_vitals_ledger_if_authoritative(
    session_id: int,
    outcome: Any,
    uid_char_cache: Dict[Any, Any],
    party: Optional[List[Any]] = None,
) -> bool:
    """Commit `outcome['_vitals_ledger']` end_hp/end_temp_hp/end_mp exactly once inside an active UnitOfWork."""
    if not isinstance(outcome, dict) or outcome.get("_combat_vitals_committed"):
        return False
    raw_ledger = outcome.get("_vitals_ledger")
    if not isinstance(raw_ledger, dict):
        return False
    if not raw_ledger and not outcome.get("_combat_vitals_authoritative"):
        return False
    for raw_key, entry in raw_ledger.items():
        if not isinstance(entry, dict):
            continue
        cid_raw = entry.get("character_id", raw_key)
        try:
            cid = int(cid_raw)
        except (TypeError, ValueError):
            continue
        uid_raw = entry.get("user_id")
        uid_int: Optional[int] = None
        if uid_raw is not None:
            try:
                uid_int = int(uid_raw)
            except (TypeError, ValueError):
                uid_int = None
        cached_char = uid_char_cache.get(uid_int) if uid_int is not None else None
        if not isinstance(cached_char, dict) and cid > 0:
            cached_char = db.get_character_by_id(cid)
            if isinstance(cached_char, dict) and cached_char.get("user_id") is not None:
                uid_int = int(cached_char["user_id"])
                uid_char_cache[uid_int] = cached_char
        if uid_int is None:
            continue
        target_cid = int(cached_char["id"]) if isinstance(cached_char, dict) and cached_char.get("id") else cid
        base_max_hp = int((cached_char or {}).get("max_hp", 100) or 100)
        base_max_mp = int((cached_char or {}).get("max_mp", 50) or 50)
        eff_max_hp = max(
            1,
            int(entry.get("effective_max_hp") if entry.get("effective_max_hp") is not None else base_max_hp),
        )
        eff_max_mp = max(
            0,
            int(entry.get("effective_max_mp") if entry.get("effective_max_mp") is not None else base_max_mp),
        )
        end_hp = max(0, min(eff_max_hp, int(entry.get("end_hp", base_max_hp) or 0)))
        end_temp_hp = max(0, int(entry.get("end_temp_hp", 0) or 0))
        end_mp = max(0, min(eff_max_mp, int(entry.get("end_mp", base_max_mp) or 0)))
        db.update_character_fields(
            uid_int,
            session_id=session_id,
            character_id=target_cid,
            hp=end_hp,
            temp_hp=end_temp_hp,
            mp=end_mp,
        )
        if isinstance(uid_char_cache.get(uid_int), dict):
            uid_char_cache[uid_int]["hp"] = end_hp
            uid_char_cache[uid_int]["temp_hp"] = end_temp_hp
            uid_char_cache[uid_int]["mp"] = end_mp
        for p_entry in (party or ()):
            p_char = p_entry[0] if isinstance(p_entry, (tuple, list)) and p_entry else p_entry
            if isinstance(p_char, dict) and (
                (p_char.get("id") is not None and int(p_char["id"]) == target_cid)
                or (uid_int is not None and p_char.get("user_id") is not None and int(p_char["user_id"]) == uid_int)
            ):
                p_char["hp"] = end_hp
                p_char["temp_hp"] = end_temp_hp
                p_char["mp"] = end_mp
    outcome["_combat_vitals_committed"] = True
    return True


def _resolve_sync_academic_picks_batch(
    session_id: int,
    fallback_user_id: int,
    session: Dict[str, Any],
    party: list,
    actions: List[Any],
    target_turn: int,
) -> Optional[Dict[str, Any]]:
    """Evaluate all co-op `sync` academic picks against the pre-jump clock, then jump the shared clock once."""
    acad_acts = [
        a for a in (actions or ())
        if isinstance(a, dict)
        and (
            str(a.get("intent") or "").strip().lower() in ("attend_class", "take_term_exam")
            or str(a.get("sub_intent") or "").strip().lower() == "academic_study"
        )
        and not isinstance(a.get("_academic_resolved"), dict)
    ]
    if not acad_acts:
        return None

    from mechanics.academics import attendance as _acad_att_sync
    from mechanics.academics import exams as _acad_ex_sync
    from mechanics.academics import grading as _acad_grad_sync

    pre_day, pre_min, pre_awake = db.get_session_time(session_id)
    acted_actor_keys = {
        f"player:{int(a.get('user_id') or (a.get('char') or {}).get('user_id') or fallback_user_id)}"
        for a in acad_acts
    }
    max_abs_min = pre_day * 1440 + pre_min
    any_jumped = False
    class_loc: Optional[str] = None
    class_node_id: Optional[str] = None

    with db.UnitOfWork():
        for act in acad_acts:
            uid = int(act.get("user_id") or (act.get("char") or {}).get("user_id") or fallback_user_id)
            intent_low = str(act.get("intent") or "").strip().lower()
            sub_low = str(act.get("sub_intent") or "").strip().lower()
            # Reset shared clock to pre-jump snapshot before evaluating each sync pick
            if intent_low == "attend_class":
                db.update_session_time(session_id, pre_day, pre_min, pre_awake)
                raw_slot = act.get("session_slot")
                slot_val = int(raw_slot) if str(raw_slot or "").isdigit() and int(raw_slot) in (1, 2) else 0
                if slot_val not in (1, 2):
                    prompt_info = _acad_att_sync.build_school_class_prompt(session, uid, pre_min, in_combat=False)
                    if isinstance(prompt_info, dict) and prompt_info.get("session_slot") in (1, 2):
                        slot_val = int(prompt_info["session_slot"])
                    else:
                        slot_val = 1 if 420 <= (pre_min % 1440) <= 510 else 2
                res = _acad_att_sync.resolve_attend_class(
                    session_id,
                    uid,
                    sub_low or "class_regular",
                    slot_val,
                    target_turn,
                    coop_mode="sync",
                    acted_actor_keys=acted_actor_keys,
                )
                if isinstance(res, dict):
                    res["_pre_jump_day"] = pre_day
                    res["_pre_jump_minute"] = pre_min
                    if res.get("ok"):
                        res["kind"] = "class"
                        res["_clock_already_jumped"] = True
                        any_jumped = True
                        cand_abs = int(res.get("day") or pre_day) * 1440 + int(
                            res["new_minute"] if res.get("new_minute") is not None else pre_min
                        )
                        if cand_abs > max_abs_min:
                            max_abs_min = cand_abs
                        if res.get("effort") != "excused" and res.get("target_location"):
                            class_loc = str(res["target_location"])
                            fresh_m = db.get_session_meta(session_id) or {}
                            class_node_id = str(fresh_m.get("current_node_id") or "") or None
                act["_academic_resolved"] = res
            elif intent_low == "take_term_exam":
                db.update_session_time(session_id, pre_day, pre_min, pre_awake)
                raw_slot = act.get("session_slot")
                slot_val = int(raw_slot) if str(raw_slot or "").isdigit() and int(raw_slot) in (1, 2) else 0
                if slot_val not in (1, 2):
                    prompt_info = _acad_att_sync.build_school_class_prompt(session, uid, pre_min, in_combat=False)
                    if isinstance(prompt_info, dict) and prompt_info.get("session_slot") in (1, 2):
                        slot_val = int(prompt_info["session_slot"])
                    else:
                        slot_val = 1 if (pre_min % 1440) <= 600 else 2
                char_row_ex = db.get_character(uid, session_id=session_id) or {}
                stats_map_ex = {
                    "STR": char_row_ex.get("str_", char_row_ex.get("str", 5)),
                    "PER": char_row_ex.get("per_", char_row_ex.get("per", 5)),
                    "END": char_row_ex.get("end_", char_row_ex.get("end", 5)),
                    "CHA": char_row_ex.get("cha", 5),
                    "INT": char_row_ex.get("int_", char_row_ex.get("int", 5)),
                    "AGI": char_row_ex.get("agi", 5),
                    "LUK": char_row_ex.get("luk", 5),
                }
                raw_fx = char_row_ex.get("status_effects")
                if isinstance(raw_fx, str) and raw_fx.strip():
                    try:
                        parsed_fx = json.loads(raw_fx)
                        fx_list = parsed_fx if isinstance(parsed_fx, list) else [raw_fx]
                    except (TypeError, ValueError, json.JSONDecodeError):
                        fx_list = [raw_fx]
                elif isinstance(raw_fx, list):
                    fx_list = list(raw_fx)
                else:
                    fx_list = []
                res_ex = _acad_ex_sync.resolve_term_exam(
                    session_id,
                    uid,
                    slot_val,
                    sub_low or "exam_steady",
                    target_turn,
                    character_stats=stats_map_ex,
                    status_effects=fx_list,
                )
                if isinstance(res_ex, dict):
                    res_ex["_pre_jump_day"] = pre_day
                    res_ex["_pre_jump_minute"] = pre_min
                    if res_ex.get("ok"):
                        res_ex["kind"] = "exam"
                        res_ex["exam_slot_resolved"] = True
                        res_ex["_clock_already_jumped"] = True
                        any_jumped = True
                        cand_abs = int(res_ex.get("day") or pre_day) * 1440 + int(
                            res_ex["new_minute"] if res_ex.get("new_minute") is not None else pre_min
                        )
                        if cand_abs > max_abs_min:
                            max_abs_min = cand_abs
                act["_academic_resolved"] = res_ex
            elif sub_low == "academic_study":
                char_row = db.get_character(uid, session_id=session_id) or {}
                stats_map = {
                    "STR": char_row.get("str_", char_row.get("str", 5)),
                    "PER": char_row.get("per_", char_row.get("per", 5)),
                    "END": char_row.get("end_", char_row.get("end", 5)),
                    "CHA": char_row.get("cha", 5),
                    "INT": char_row.get("int_", char_row.get("int", 5)),
                    "AGI": char_row.get("agi", 5),
                    "LUK": char_row.get("luk", 5),
                }
                res_s = _acad_grad_sync.resolve_study(
                    session_id,
                    uid,
                    f"player:{uid}",
                    stats_map,
                    str(session.get("current_location") or ""),
                    pre_day,
                    pre_min,
                    target_turn,
                )
                if isinstance(res_s, dict):
                    res_s["_pre_jump_day"] = pre_day
                    res_s["_pre_jump_minute"] = pre_min
                    if res_s.get("ok"):
                        res_s["kind"] = "study"
                        # Defer clock jump to pre_turn._staged_time_op -> apply_outcome.advance_time
                        # so downstream commitments/fatigue/world-pulse hooks run cleanly.
                        res_s["_clock_already_jumped"] = False
                act["_academic_resolved"] = res_s

        final_day, final_min = divmod(max_abs_min, 1440)
        if any_jumped:
            db.update_session_time(session_id, final_day, final_min, pre_awake)
            for act in acad_acts:
                _ar = act.get("_academic_resolved")
                if isinstance(_ar, dict) and _ar.get("ok"):
                    _ar["_sync_final_day"] = final_day
                    _ar["_sync_final_minute"] = final_min
                    if _ar.get("kind") == "study":
                        # Shared clock already jumped past study end (attend_class won max_abs_min).
                        _ar["_clock_already_jumped"] = True
        if class_loc:
            db.update_session(session_id, current_location=class_loc, current_node_id=class_node_id)
    return {
        "any_jumped": any_jumped,
        "day": final_day,
        "minute": final_min,
        "location": class_loc,
        "node_id": class_node_id,
    }


def _resolve_action_serialized_targets(act: dict) -> tuple[Any, Any, Any]:
    """Return `(target_name, target_npc, combat_target)` while stripping location strings on movement actions."""
    intent_low = str(act.get("intent") or "").strip().lower()
    if intent_low == "accompanied_travel":
        raw_npc = str(act.get("target_npc") or act.get("target_name") or "").strip()
        t_loc_low = str(act.get("target_location") or "").strip().lower()
        has_loc_sep = any(sep in raw_npc for sep in ("➔", "->", "·"))
        if raw_npc and raw_npc.lower() != t_loc_low and not has_loc_sep:
            return (raw_npc, raw_npc, None)
        return ("", "", None)
    if is_movement_intent(intent_low):
        return ("", "", None)
    return (
        act.get("target_name") or act.get("target_npc") or act.get("combat_target"),
        act.get("target_npc") or act.get("target_name") or act.get("combat_target"),
        act.get("combat_target") or act.get("target_npc") or act.get("target_name"),
    )


def _flush_deferred_dossier_discoveries(session_id: int, actions: List[Any], target_turn: int) -> None:
    """Persist pre-turn deferred dossier discoveries inside resolve's UnitOfWork at target_turn."""
    for _act_dd in (actions or []):
        if not isinstance(_act_dd, dict):
            continue
        for _dd_entry in (_act_dd.get("_deferred_dossier_discoveries") or []):
            if not isinstance(_dd_entry, dict):
                continue
            _dd_npc = str(_dd_entry.get("npc_name") or "").strip()
            _dd_recs = _dd_entry.get("records") or []
            if not _dd_npc or not _dd_recs:
                continue
            try:
                db.record_contact_dossier_discoveries(
                    session_id,
                    _dd_npc,
                    _dd_recs,
                    discovered_turn=target_turn,
                    primary_character_id=int(_dd_entry.get("primary_character_id") or 0),
                    discovery_source=str(_dd_entry.get("discovery_source") or "intimacy"),
                )
            except (ValueError, TypeError, KeyError) as _dd_err:
                log.warning("Deferred dossier discovery write skipped (invalid entry): %s", _dd_err)

def _has_boss_or_climax_enemy(
    enemies: Any,
    sess_obj: Optional[Dict[str, Any]] = None,
    outcome: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """Return `(True, label)` when an active boss or climax encounter is present."""
    living: List[Dict[str, Any]] = []
    if isinstance(enemies, list):
        for e in enemies:
            if not isinstance(e, dict):
                continue
            hp_val = e.get("hp")
            if hp_val is not None:
                try:
                    if float(hp_val) <= 0:
                        continue
                except (TypeError, ValueError):
                    pass
            living.append(e)

    for e in living:
        rank_low = str(e.get("rank") or e.get("tier") or "").strip().lower()
        try:
            t_rank = int(e.get("tier_rank") or 1)
        except (TypeError, ValueError):
            t_rank = 1
        if (
            e.get("is_boss")
            or e.get("is_climax")
            or rank_low in ("boss", "climax", "world_boss", "mini_boss")
            or t_rank >= 5
        ):
            return True, str(e.get("name") or "Boss Encounter").strip()

    if living and (
        (isinstance(sess_obj, dict) and sess_obj.get("is_climax_encounter"))
        or (isinstance(outcome, dict) and (outcome.get("is_climax_encounter") or outcome.get("is_boss_encounter")))
    ):
        return True, str(living[0].get("name") or "Climax Encounter").strip()
    if isinstance(outcome, dict) and outcome.get("is_boss_encounter"):
        return True, "Boss Encounter"
    return False, ""


def _resolve_session_realm_id_safe(
    session_id: int,
    sess_obj: Optional[Dict[str, Any]] = None,
    outcome: Optional[Dict[str, Any]] = None,
) -> str:
    """Resolve current realm ID from outcome/session metadata or world graph without raising."""
    explicit = ""
    if isinstance(outcome, dict) and outcome.get("active_realm_id"):
        explicit = str(outcome.get("active_realm_id") or "").strip()
    if not explicit and isinstance(sess_obj, dict) and sess_obj.get("active_realm_id"):
        explicit = str(sess_obj.get("active_realm_id") or "").strip()
    if not explicit and isinstance(sess_obj, dict):
        rh = sess_obj.get("realm_hud")
        if isinstance(rh, dict) and rh.get("realm_id"):
            explicit = str(rh.get("realm_id") or "").strip()
    if explicit:
        return explicit
    node_id = ""
    if isinstance(outcome, dict) and outcome.get("current_node_id"):
        node_id = str(outcome.get("current_node_id") or "").strip()
    if not node_id and isinstance(sess_obj, dict) and sess_obj.get("current_node_id"):
        node_id = str(sess_obj.get("current_node_id") or "").strip()
    if not session_id or not node_id:
        return ""
    try:
        from mechanics.world.locations.realms import get_node_realm_id
        return str(get_node_realm_id(int(session_id), node_id) or "").strip()
    except Exception:
        return ""


def _detect_auto_checkpoint_trigger(
    pre_turn: Dict[str, Any],
    post_sess: Dict[str, Any],
    outcome: Optional[Dict[str, Any]] = None,
    *,
    autosave_periodic: bool = True,
    post_realm_id: str = "",
) -> Optional[Tuple[str, str]]:
    """Detect whether the committed turn crossed an auto-checkpoint milestone."""
    try:
        pre_ch = int(pre_turn.get("current_chapter") or 1)
    except (TypeError, ValueError):
        pre_ch = 1
    try:
        post_ch = int(post_sess.get("current_chapter") or 1)
    except (TypeError, ValueError):
        post_ch = 1
    if post_ch > pre_ch:
        return ("chapter", f"Chapter {post_ch}")

    pre_in_boss = bool(pre_turn.get("in_boss_combat"))
    post_in_boss, boss_label = _has_boss_or_climax_enemy(
        post_sess.get("nearby_enemies"), post_sess, outcome
    )
    if post_in_boss and not pre_in_boss:
        return ("boss", boss_label or "Boss Encounter")

    pre_realm = str(pre_turn.get("active_realm_id") or "").strip()
    eff_post_realm = str(
        post_realm_id
        or (outcome.get("active_realm_id") if isinstance(outcome, dict) else "")
        or post_sess.get("active_realm_id")
        or ""
    ).strip()
    if (
        eff_post_realm
        and eff_post_realm != pre_realm
        and (pre_realm or eff_post_realm.lower() not in ("realm_primary", "primary"))
    ):
        return ("realm", eff_post_realm)

    try:
        turn_num = int(post_sess.get("turn_count") or 0)
    except (TypeError, ValueError):
        turn_num = 0
    if autosave_periodic and turn_num > 0 and turn_num % 10 == 0:
        return ("periodic", f"Turn {turn_num}")

    return None


def _maybe_save_auto_checkpoint_sync(
    session_id: int,
    fallback_user_id: int,
    pre_turn: Dict[str, Any],
    post_sess: Optional[Dict[str, Any]],
    outcome: Optional[Dict[str, Any]] = None,
    *,
    autosave_periodic: bool = True,
    forced_trigger: Optional[Tuple[str, str]] = None,
    post_realm_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Commit host-only milestone auto-checkpoint after a turn without blocking gameplay on failure."""
    if os.environ.get("HIKAYAT_DISABLE_AUTOSAVE", "").strip() == "1":
        return None
    if not isinstance(post_sess, dict) or post_sess.get("status") != "active":
        return None
    if isinstance(outcome, dict) and outcome.get("_is_fallback_narrative"):
        return None
    try:
        host_uid = int(post_sess.get("host_user_id") or fallback_user_id or 0)
    except (TypeError, ValueError):
        host_uid = 0
    if not host_uid:
        return None

    try:
        if forced_trigger and forced_trigger[0]:
            eff_trigger: Optional[Tuple[str, str]] = (str(forced_trigger[0]), str(forced_trigger[1] or ""))
        else:
            eff_post_realm_id = (
                str(post_realm_id).strip()
                if post_realm_id is not None
                else _resolve_session_realm_id_safe(session_id, post_sess, outcome)
            )
            eff_trigger = _detect_auto_checkpoint_trigger(
                pre_turn if isinstance(pre_turn, dict) else {},
                post_sess,
                outcome,
                autosave_periodic=bool(autosave_periodic),
                post_realm_id=eff_post_realm_id,
            )
        if not eff_trigger:
            return None

        trig_name, trig_label = eff_trigger
        eff_turn = int(post_sess.get("turn_count") or 0)
        with db.UnitOfWork():
            saved_cp = db.save_auto_checkpoint(
                host_uid,
                trig_name,
                label=trig_label,
                session_id=session_id,
                turn_count=eff_turn,
            )
            if saved_cp is not None:
                cur_snap = (
                    dict(post_sess["last_turn_snapshot"])
                    if isinstance(post_sess, dict)
                    and isinstance(post_sess.get("last_turn_snapshot"), dict)
                    and post_sess.get("last_turn_snapshot")
                    else db.get_turn_snapshot(session_id)
                )
                if isinstance(cur_snap, dict):
                    cur_snap["auto_checkpoint"] = {
                        "trigger": trig_name,
                        "label": trig_label,
                        "turn": eff_turn,
                    }
                    db.update_session(session_id, last_turn_snapshot=cur_snap)
                    if isinstance(post_sess, dict):
                        post_sess["last_turn_snapshot"] = cur_snap
            return saved_cp
    except Exception as exc:
        log.warning("Post-turn auto-checkpoint failed (non-fatal) for session %s: %s", session_id, exc)
        return None


def _commit_scene_in_active_uow(
    *,
    session_id: int,
    session_obj: Dict[str, Any],
    outcome: Dict[str, Any],
    lead_char: Optional[Dict[str, Any]],
    history: List[Dict[str, Any]],
    mode: Optional[str] = None,
    is_retry: bool = False,
    preloaded_extra: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str, List[Dict[str, Any]], bool, List[Any], Any]:
    """Extract, sanitize, and persist post-turn scene state inside the caller's active UnitOfWork."""
    sess_dict = session_obj if isinstance(session_obj, dict) else {}
    raw_choices, next_narrative, scene_title, partner_arg, npcs_arg = game_engine.extract_scene_fields(
        outcome, session=sess_dict
    )
    if isinstance(outcome, dict) and outcome.get("fallback_reason") == "empty_prose":
        warn_prefix = "⚠️ *The engine struggled to narrate the outcome. Showing placeholder.* ⚠️\n\n"
        if not str(next_narrative or "").startswith("⚠️ *The engine struggled"):
            next_narrative = warn_prefix + (next_narrative or "")

    effective_partner = sess_dict.get("dialogue_partner") if partner_arg is ... else partner_arg
    effective_npcs = sess_dict.get("current_npcs", []) if npcs_arg is None else npcs_arg

    from mechanics.social.conversation.conversation_choices import (
        ensure_active_dialogue_exit_choice,
        has_dialogue_exit_choice,
    )

    _in_dlg_fin = bool(
        effective_partner
        if isinstance(effective_partner, list)
        else ([effective_partner] if isinstance(effective_partner, str) and effective_partner.strip() else [])
    )
    _in_cbt_fin = bool(
        game_engine.get_active_enemies(outcome if isinstance(outcome, dict) else sess_dict)
        or game_engine.get_active_enemies(sess_dict)
    )
    _hybrid_built = bool(isinstance(outcome, dict) and outcome.get("_hybrid_choices_built") and raw_choices)
    _loc_arg = (outcome.get("location") if isinstance(outcome, dict) else None) or sess_dict.get("current_location", "")
    _lead_char_dict = dict(lead_char) if isinstance(lead_char, dict) else None
    _departed_arg = (
        outcome.get("departed_characters") or outcome.get("departed_npcs")
        if isinstance(outcome, dict)
        else None
    )
    _outcome_dict = outcome if isinstance(outcome, dict) else None

    if _outcome_dict is not None:
        _outcome_dict["next_narrative"] = next_narrative
        _outcome_dict["scene_title"] = scene_title

    _sess_for_choices = dict(sess_dict)
    if _outcome_dict is not None and "nearby_enemies" in _outcome_dict:
        _sess_for_choices["nearby_enemies"] = _outcome_dict["nearby_enemies"]

    if _hybrid_built:
        choices_local = list(raw_choices)
    else:
        _det_server_markers = (
            "is_desire_room_choice",
            "is_combat_sim_choice",
            "_seed_reconciled",
            "_deterministic_supplement",
            "is_phase2_choice",
            "_npc_speak_choice",
            "_companion_speak_choice",
            "_auto_injected_bystander",
            "_realm_portal",
            "_pinned_dialogue_exit",
            "_quest_dialogue_handoff",
            "_access_barrier",
            "_stealth_injected",
            "_tactical_cover_choice",
            "_intimate_scene_choice",
        )
        _untrusted_llm_choice_keys = (
            "_server_stamped",
            "_priority_slot",
            "_python_verified_quest",
            "_free_bid",
            "free_bid",
            "_accept_active_bid",
            "accept_active_bid",
            "_is_bid_decline",
            "want_id",
            "want_category",
            "bid_type",
            "stage_target",
            "round_two",
            "finish_me",
            "guaranteed_consent",
            "spell_id",
            "cast_mode",
            "item_id",
            "imbue_element",
            "_demoted_repeat",
            "_anomalous_approved_recruit",
            "_secret_privacy_context",
        )
        scrubbed_raw_choices = []
        for _rc_item in (raw_choices or []):
            if isinstance(_rc_item, dict) and not any(_rc_item.get(_mk) for _mk in _det_server_markers):
                scrubbed_raw_choices.append(
                    {k: v for k, v in _rc_item.items() if k not in _untrusted_llm_choice_keys}
                )
            else:
                scrubbed_raw_choices.append(_rc_item)
        choices_local = list(
            game_engine.sanitize_and_diversify_choices(
                scrubbed_raw_choices,
                scenario=sess_dict.get("scenario", "fantasy"),
                location=_loc_arg,
                char=_lead_char_dict,
                dialogue_partner=effective_partner,
                current_npcs=effective_npcs,
                session_id=session_id,
                departed_npcs=_departed_arg,
                session=_sess_for_choices,
                exited_partners=_outcome_dict.get("_exited_partners") if _outcome_dict is not None else None,
            )
            or []
        )
    had_exit_before_local = has_dialogue_exit_choice(choices_local)
    choices_local = ensure_active_dialogue_exit_choice(
        choices_local,
        session=sess_dict,
        partners=effective_partner,
        outcome=_outcome_dict,
    )
    healed_exit = (not had_exit_before_local) and has_dialogue_exit_choice(choices_local)
    choices_local = game_engine.order_choices_canonically(
        choices_local,
        in_dialogue=_in_dlg_fin,
        in_combat=_in_cbt_fin,
    )

    if is_retry or mode == "sync":
        db.clear_pending_picks(session_id)
    elif mode in ("turn", "multi"):
        db.advance_turn(session_id)

    _save_scene_kwargs: Dict[str, Any] = {
        "location": _outcome_dict.get("location") if _outcome_dict is not None else None,
        "nearby_enemies": _outcome_dict.get("nearby_enemies") if _outcome_dict is not None else None,
        "current_npcs": npcs_arg,
        "dialogue_partner": partner_arg,
        "current_node_id": _outcome_dict.get("current_node_id") if _outcome_dict is not None else None,
        "focal_point": _outcome_dict.get("focal_point") if _outcome_dict is not None else None,
        "combat_threat_ledger": _outcome_dict.get("combat_threat_ledger") if _outcome_dict is not None else None,
        "combat_boss_telegraph": _outcome_dict.get("combat_boss_telegraph") if _outcome_dict is not None else None,
    }
    if preloaded_extra is not None and _callable_accepts_kwarg(db.save_session_scene, "preloaded_extra"):
        _save_scene_kwargs["preloaded_extra"] = preloaded_extra
    db.save_session_scene(
        session_id,
        scene_title,
        next_narrative,
        choices_local,
        list(history or []),
        **_save_scene_kwargs,
    )
    return (
        scene_title,
        next_narrative,
        choices_local,
        healed_exit,
        [c.get("label") for c in (raw_choices or []) if isinstance(c, dict)] if healed_exit else [],
        effective_partner,
    )


async def _finalize_and_save_scene(
    session_id: int,
    session_obj: Dict[str, Any],
    outcome: Dict[str, Any],
    lead_char: Optional[Dict[str, Any]],
    history: List[Dict[str, Any]],
    mode: Optional[str] = None,
    is_retry: bool = False,
) -> Tuple[str, str, List[Dict[str, Any]]]:
    """Single source of truth for extracting, sanitizing, and persisting post-turn scene state."""
    def _finalize_and_commit_scene_sync() -> Tuple[str, str, List[Dict[str, Any]], bool, List[Any], Any]:
        with db.UnitOfWork():
            return _commit_scene_in_active_uow(
                session_id=session_id,
                session_obj=session_obj,
                outcome=outcome,
                lead_char=lead_char,
                history=history,
                mode=mode,
                is_retry=is_retry,
            )

    scene_title, next_narrative, cleaned_choices, healed_exit_choice, pre_labels_for_log, effective_partner = await adb(
        _finalize_and_commit_scene_sync
    )
    if healed_exit_choice:
        log.warning(
            "Healed missing dialogue exit choice in _finalize_and_save_scene "
            "(session_id=%s, partner=%r, hybrid_built=%r, pre_labels=%r)",
            session_id,
            effective_partner,
            outcome.get("_hybrid_choices_built") if isinstance(outcome, dict) else None,
            pre_labels_for_log,
        )
    try:
        from services.examine_service import invalidate_examine_cache
        invalidate_examine_cache(int(session_id))
    except Exception:
        pass
    return scene_title, next_narrative, cleaned_choices


async def resolve_action(
    session_id: int,
    user_id: int,
    action: Dict[str, Any],
    mode: str = "solo",
    stream_callback=None,
    actions: Optional[List[Dict[str, Any]]] = None,
    autosave_periodic: bool = True,
) -> TurnResponse:
    """
    Executes the headless turn resolution process for the Web API using non-blocking DB access.
    """
    if os.environ.get("HIKAYAT_CRASH_CAPTURE", "").strip() == "1" and not crash_capture.is_in_crash_capture():
        return await _get_turn_service()._resolve_action_with_crash_capture(
            session_id=session_id,
            user_id=user_id,
            action=action,
            mode=mode,
            stream_callback=stream_callback,
            actions=actions,
            autosave_periodic=autosave_periodic,
        )
    return await _get_turn_service()._resolve_action_inner(
        session_id=session_id,
        user_id=user_id,
        action=action,
        mode=mode,
        stream_callback=stream_callback,
        actions=actions,
        autosave_periodic=autosave_periodic,
    )


async def _resolve_action_with_crash_capture(
    *,
    session_id: int,
    user_id: int,
    action: Dict[str, Any],
    mode: str = "solo",
    stream_callback=None,
    actions: Optional[List[Dict[str, Any]]] = None,
    autosave_periodic: bool = True,
) -> TurnResponse:
    """Captures pre-turn SQLite snapshot and LLM tape when `HIKAYAT_CRASH_CAPTURE=1`."""
    sess_meta = await adb(db.get_session, session_id) or {}
    scenario_val = str(sess_meta.get("scenario") or "fantasy")
    turn_num = int(sess_meta.get("turn_count") or 0) + 1
    action_copy = copy.deepcopy(action)
    actions_copy = copy.deepcopy(actions) if actions is not None else None
    rng_state_json = crash_capture.encode_rng_state(random.getstate())

    tf = tempfile.NamedTemporaryFile(prefix="hikayat_preturn_", suffix=".db", delete=False)
    pre_db_path = tf.name
    tf.close()
    try:
        await adb(crash_capture.snapshot_sqlite_to_file, db.DB_PATH, pre_db_path, read_only=True)
    except Exception as snap_err:
        log.warning("Crash-capture pre-turn snapshot failed: %s", snap_err)

    strict_mod = crash_capture.load_optional_strict_mode()
    strict_ctx = (
        strict_mod.capture()
        if (strict_mod is not None and callable(getattr(strict_mod, "level", None)) and strict_mod.level() > 0)
        else None
    )
    bundle_dir_env = os.environ.get("HIKAYAT_CRASH_DIR", "").strip() or None

    try:
        with crash_capture.crash_capture_scope(), llm_client.record_llm_tape() as tape:
            if strict_ctx is not None:
                with strict_ctx as hits:
                    try:
                        resp = await _get_turn_service()._resolve_action_inner(
                            session_id=session_id,
                            user_id=user_id,
                            action=action,
                            mode=mode,
                            stream_callback=stream_callback,
                            actions=actions,
                            autosave_periodic=autosave_periodic,
                        )
                    except BaseException as exc:
                        if not (isinstance(exc, ValueError) and str(exc) == "waiting_for_party"):
                            try:
                                crash_capture.write_crash_bundle(
                                    bundle_root=bundle_dir_env,
                                    scenario=scenario_val,
                                    session_id=session_id,
                                    user_id=user_id,
                                    turn_number=turn_num,
                                    seed=None,
                                    stage="resolve_action",
                                    mode=mode,
                                    action=action_copy,
                                    actions=actions_copy,
                                    rng_state_json=rng_state_json,
                                    llm_tape=tape,
                                    strict_hits=list(hits),
                                    exc=exc,
                                    pre_turn_db_source=pre_db_path,
                                )
                            except Exception as write_err:
                                log.warning("Failed writing crash bundle: %s", write_err)
                        raise
                    if hits:
                        try:
                            crash_capture.write_crash_bundle(
                                bundle_root=bundle_dir_env,
                                scenario=scenario_val,
                                session_id=session_id,
                                user_id=user_id,
                                turn_number=turn_num,
                                seed=None,
                                stage="resolve_action",
                                mode=mode,
                                action=action_copy,
                                actions=actions_copy,
                                rng_state_json=rng_state_json,
                                llm_tape=tape,
                                strict_hits=list(hits),
                                exc=None,
                                error_summary=f"Swallowed strict-mode error(s): {len(hits)}",
                                pre_turn_db_source=pre_db_path,
                            )
                        except Exception as write_err:
                            log.warning("Failed writing strict-mode crash bundle: %s", write_err)
                    return resp
            else:
                try:
                    return await _get_turn_service()._resolve_action_inner(
                        session_id=session_id,
                        user_id=user_id,
                        action=action,
                        mode=mode,
                        stream_callback=stream_callback,
                        actions=actions,
                        autosave_periodic=autosave_periodic,
                    )
                except BaseException as exc:
                    if not (isinstance(exc, ValueError) and str(exc) == "waiting_for_party"):
                        try:
                            crash_capture.write_crash_bundle(
                                bundle_root=bundle_dir_env,
                                scenario=scenario_val,
                                session_id=session_id,
                                user_id=user_id,
                                turn_number=turn_num,
                                seed=None,
                                stage="resolve_action",
                                mode=mode,
                                action=action_copy,
                                actions=actions_copy,
                                rng_state_json=rng_state_json,
                                llm_tape=tape,
                                strict_hits=[],
                                exc=exc,
                                pre_turn_db_source=pre_db_path,
                            )
                        except Exception as write_err:
                            log.warning("Failed writing crash bundle: %s", write_err)
                    raise
    finally:
        if os.path.exists(pre_db_path):
            try:
                os.unlink(pre_db_path)
            except OSError:
                pass


async def _resolve_action_inner(
    session_id: int,
    user_id: int,
    action: Dict[str, Any],
    mode: str = "solo",
    stream_callback=None,
    actions: Optional[List[Dict[str, Any]]] = None,
    autosave_periodic: bool = True,
) -> TurnResponse:
    """
    Executes the headless turn resolution process for the Web API using non-blocking DB access.
    """
    import dataclasses
    import uuid
    from mechanics.system.skill_check import CheckResult as _SkillCheckResult

    def _json_pick_default(obj: Any) -> Any:
        if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
            return dataclasses.asdict(obj)
        return str(obj)

    def _rehydrate_check_obj(c_val: Any, fallback_req: int = 10) -> Any:
        if isinstance(c_val, dict):
            return _SkillCheckResult(
                chance=int(c_val.get("chance") or 0),
                roll=float(c_val.get("roll") or 0.0),
                tier=str(c_val.get("tier") or "fail"),
                tier_label=str(c_val.get("tier_label") or "Action"),
                succeeded=bool(c_val.get("succeeded", False)),
                requirement=int(c_val.get("requirement") if c_val.get("requirement") is not None else fallback_req),
            )
        return c_val

    def _rehydrate_action_dict(act_obj: Any) -> Any:
        if not isinstance(act_obj, dict):
            return act_obj
        if isinstance(act_obj.get("check"), dict):
            act_obj["check"] = _rehydrate_check_obj(act_obj["check"], int(act_obj.get("requirement") or 10))
        st_out = act_obj.get("stealth_outcome")
        if isinstance(st_out, dict) and isinstance(st_out.get("check"), dict):
            st_out["check"] = _rehydrate_check_obj(st_out["check"], int(act_obj.get("requirement") or 10))
        return act_obj

    def _serialize_action(a):
        c = a.get("check")
        check_breakdown = copy.deepcopy(a["check_breakdown"]) if isinstance(a.get("check_breakdown"), dict) else None
        check_dict = None
        if c:
            check_dict = {
                "chance": getattr(c, "chance", a.get("rate")),
                "roll": getattr(c, "roll", None),
                "tier": getattr(c, "tier", a.get("tier", "fail")),
                "tier_label": getattr(c, "tier_label", "Action"),
                "succeeded": getattr(c, "succeeded", False),
                "requirement": getattr(c, "requirement", a.get("requirement", 0)),
            }
            if check_breakdown is not None:
                check_dict["breakdown"] = copy.deepcopy(check_breakdown)
        ser_t_name, ser_t_npc, ser_t_combat = _resolve_action_serialized_targets(a)
        return {
            "user_id": a.get("user_id", a.get("char", {}).get("user_id", 0)),
            "label": a.get("label", ""),
            "stat": a.get("stat", ""),
            "requirement": getattr(c, "requirement", a.get("requirement", 0)),
            "mp_spent": a.get("mp_spent", 0),
            "gold_spent": a.get("gold_spent", 0),
            "check": check_dict,
            "check_breakdown": check_breakdown,
            "item_name": a.get("item_name"),
            "intent": a.get("intent"),
            "session_slot": a.get("session_slot"),
            "is_academic_choice": bool(a.get("is_academic_choice", False)),
            "property_id": a.get("property_id") or "",
            "price": a.get("price") or 0,
            "sub_intent": a.get("sub_intent"),
            "ends_dialogue": a.get("ends_dialogue", False),
            "_quest_dialogue_handoff": bool(a.get("_quest_dialogue_handoff", False)),
            "dismisses_npc": a.get("dismisses_npc", ""),
            "target_name": ser_t_name,
            "target_npc": ser_t_npc,
            "combat_target": ser_t_combat,
            "target_node_id": a.get("target_node_id") or "",
            "target_location": a.get("target_location") or "",
            "target_realm_id": a.get("target_realm_id") or "",
            "vessel_realm_id": a.get("vessel_realm_id") or "",
            "portal_edge_type": a.get("portal_edge_type") or "",
            "spell_id": a.get("spell_id"),
            "is_pact_skill": bool(a.get("is_pact_skill", False)),
            "is_lethal_overdraw": bool(a.get("is_lethal_overdraw", False)),
            "_pact_cast_meta": dict(a["_pact_cast_meta"]) if isinstance(a.get("_pact_cast_meta"), dict) else None,
            "incursion_action": a.get("incursion_action") or "",
            "site_action": a.get("site_action") or "",
            "site_id": a.get("site_id") or "",
            "step_index": a.get("step_index"),
            "use_ward": bool(a.get("use_ward", False)),
            "ward_item_name": a.get("ward_item_name") or "",
            "quest_id": a.get("quest_id"),
            "sub_obj_id": a.get("sub_obj_id"),
            "stage_index": a.get("stage_index"),
            "approach": a.get("approach") or "",
            "quest_approach": a.get("quest_approach") or "",
            "rush_climax": bool(a.get("rush_climax", False)),
            "is_quest_action": bool(a.get("is_quest_action", False)),
            "is_climax_action": bool(a.get("is_climax_action", False)),
            "is_story_quest": bool(a.get("is_story_quest", False)),
            "contract_type": a.get("contract_type") or "",
            "breakthrough_leveraged": bool(a.get("breakthrough_leveraged", False)),
            "clue_pair_ids": list(a.get("clue_pair_ids") or []),
            "active_recall": a.get("active_recall"),
            "_deferred_dossier_discoveries": list(a.get("_deferred_dossier_discoveries") or []),
            "_child_romance_blocked": bool(a.get("_child_romance_blocked", False)),
            "_child_romance_blocked_npc": str(a.get("_child_romance_blocked_npc") or ""),
            "_accept_active_bid": bool(a.get("_accept_active_bid") or a.get("accept_active_bid", False)),
            "accept_active_bid": bool(a.get("_accept_active_bid") or a.get("accept_active_bid", False)),
            "_free_bid": bool(a.get("_free_bid") or a.get("free_bid", False)),
            "_bid_performance_tier": str(a.get("_bid_performance_tier") or ""),
            "_bid_performance_multiplier": float(a.get("_bid_performance_multiplier", 1.0) or 1.0),
            "is_stealth": a.get("is_stealth", False),
            "stance": a.get("stance", "normal"),
            "stealth_state": a.get("stealth_state"),
            "stealth_outcome": {
                k: (v.__dict__ if hasattr(v, "__dict__") and not isinstance(v, dict) else v)
                for k, v in a["stealth_outcome"].items()
            } if isinstance(a.get("stealth_outcome"), dict) else None,
        }

    def _build_pre_turn_snapshot_bundle(
        sess_obj: Dict[str, Any],
        party_obj: list,
        acts: List[Dict[str, Any]],
        t_id: str,
        prev_st_rb: Any,
    ) -> Dict[str, Any]:
        hist_actions_cnt = sum(
            1 for _h in (sess_obj.get("history") or [])
            if not (isinstance(_h, dict) and _h.get("type") == "scene")
        )
        pt_count_val = int(sess_obj.get("turn_count") or 0)
        pt_hist_snap = copy.deepcopy(list(sess_obj.get("history") or []))
        tgt_turn = max(pt_count_val, hist_actions_cnt) + 1
        pt_daily_incursions_snap = copy.deepcopy(
            sess_obj.get("daily_incursions") if "daily_incursions" in sess_obj else sess_obj.get("daily_breaches")
        )
        pt_anom_extra_snap = {
            _ek: copy.deepcopy(sess_obj.get(_ek))
            for _ek in (
                "anomaly_field_log",
                "retired_folklore_ids",
                "folklore_cooldowns",
                "contained_anomalies_log",
                "anomalous_vault_log",
                "anomalous_vault_requisitions",
                "anomalous_faction_state",
                "last_school_hours_incident_day",
                "dialogue_partners",
                "folklore_villager_roster",
                "folklore_roster_pc_bucket",
                "folklore_free_tokens_granted",
                "leyline_spirit_passage_unlocked",
                "leyline_unlocked_turn",
                "leyline_unlock_reason",
                "prompt_epoch",
                "resonance_scan_until_minute",
                "_just_advanced_quest_ids",
            )
        }
        pt_dlg_partner = sess_obj.get("dialogue_partner")
        pt_char_se: Dict[int, list] = {}
        for _p_entry in (party_obj or []):
            _p_char = _p_entry[0] if isinstance(_p_entry, (tuple, list)) and _p_entry else _p_entry
            if isinstance(_p_char, dict) and _p_char.get("user_id"):
                try:
                    _raw_se_pt = _p_char.get("status_effects")
                    if isinstance(_raw_se_pt, str):
                        _parsed_se_pt = json.loads(_raw_se_pt) if _raw_se_pt.strip() else []
                        _norm_se_pt = (
                            _parsed_se_pt
                            if isinstance(_parsed_se_pt, list)
                            else ([_parsed_se_pt] if _parsed_se_pt else [])
                        )
                    elif isinstance(_raw_se_pt, (list, tuple)):
                        _norm_se_pt = list(_raw_se_pt)
                    else:
                        _norm_se_pt = []
                    pt_char_se[int(_p_char["user_id"])] = copy.deepcopy(_norm_se_pt)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pt_char_se[int(_p_char["user_id"])] = []
        pt_in_boss_pre, _ = _has_boss_or_climax_enemy(sess_obj.get("nearby_enemies"), sess_obj)
        snap_obj = {
            "turn_id": t_id,
            "status": "pending",
            "target_turn": tgt_turn,
            "fallback_reason": None,
            "retry_attempts": 0,
            "mode": mode,
            "actions": [_serialize_action(a) for a in acts],
            "pre_turn": {
                "pre_turn_count": pt_count_val,
                "current_chapter": int(sess_obj.get("current_chapter") or 1),
                "current_day": int(sess_obj.get("current_day") or 1),
                "current_minute": int(480 if sess_obj.get("current_minute") is None else sess_obj.get("current_minute")),
                "season_length": normalize_season_length(sess_obj.get("season_length")),
                "calendar_state": copy.deepcopy(
                    sess_obj.get("calendar_state") if isinstance(sess_obj.get("calendar_state"), dict) else {}
                ),
                "merchant": copy.deepcopy(
                    sess_obj.get("merchant") if isinstance(sess_obj.get("merchant"), dict) else {}
                ),
                "in_boss_combat": bool(pt_in_boss_pre),
                "active_realm_id": str(sess_obj.get("active_realm_id") or "").strip(),
                "autosave_periodic": bool(autosave_periodic),
                "location": sess_obj.get("current_location", ""),
                "current_node_id": sess_obj.get("current_node_id", ""),
                "focal_point": sess_obj.get("focal_point", ""),
                "scene_stage_state": copy.deepcopy(sess_obj.get("scene_stage_state") or {}),
                "node_props_state": {},
                "waiting_outside_companions": copy.deepcopy(list(sess_obj.get("waiting_outside_companions") or [])),
                "narrative": sess_obj.get("narrative", ""),
                "scene_title": sess_obj.get("scene_title", ""),
                "npcs": copy.deepcopy(list(sess_obj.get("current_npcs") or [])),
                "party_npcs": copy.deepcopy(list(sess_obj.get("party_npcs") or [])),
                "enemies": copy.deepcopy(list(sess_obj.get("nearby_enemies") or [])),
                "combat_threat_ledger": copy.deepcopy(sess_obj.get("combat_threat_ledger") or {}),
                "combat_boss_telegraph": copy.deepcopy(sess_obj.get("combat_boss_telegraph") or {}),
                "char_status_effects": {str(k): copy.deepcopy(v) for k, v in pt_char_se.items()},
                "daily_incursions": copy.deepcopy(pt_daily_incursions_snap),
                "stealth_state": prev_st_rb,
                "player_resonance_pips": (
                    copy.deepcopy(sess_obj["player_resonance_pips"])
                    if isinstance(sess_obj.get("player_resonance_pips"), dict)
                    else int(sess_obj.get("player_resonance_pips") or 0)
                ),
                "telemetry_calibrations_used": copy.deepcopy(sess_obj.get("telemetry_calibrations_used") or {}),
                "event_pity_counter": float(sess_obj.get("event_pity_counter") or 0.0),
                "rumor_pity_counter": float(sess_obj.get("rumor_pity_counter") or 0.0),
                "minor_event_pity_counter": float(sess_obj.get("minor_event_pity_counter") or 0.0),
                "anomalous_faction_state": copy.deepcopy(sess_obj.get("anomalous_faction_state")),
                "etiquette_strikes": copy.deepcopy(sess_obj.get("etiquette_strikes") or {}),
                "scene_friction": copy.deepcopy(sess_obj.get("scene_friction") or {}),
                "dialogue_partners": copy.deepcopy(
                    list(
                        sess_obj.get("dialogue_partners")
                        or (
                            [pt_dlg_partner]
                            if isinstance(pt_dlg_partner, str) and pt_dlg_partner.strip()
                            else []
                        )
                    )
                ),
                "party_factions": {
                    int(c["user_id"]): {
                        "joined_faction_id": c.get("joined_faction_id"),
                        "joined_faction_name": c.get("joined_faction_name"),
                        "faction_rank": int(c.get("faction_rank") or 0),
                        "faction_title": str(c.get("faction_title") or ""),
                    }
                    for c, _ in (party_obj or [])
                    if isinstance(c, dict) and c.get("user_id")
                },
                "party_vitals": {
                    str(int(c["id"])): {
                        "user_id": int(c["user_id"]),
                        "hp": int(c.get("hp") or 0),
                        "mp": int(c.get("mp") or 0),
                        "temp_hp": int(c.get("temp_hp") or 0),
                        "max_hp": int(
                            c.get("_base_max_hp")
                            if c.get("_base_max_hp") is not None
                            else (c.get("max_hp") or 0)
                        ),
                        "max_mp": int(
                            c.get("_base_max_mp")
                            if c.get("_base_max_mp") is not None
                            else (c.get("max_mp") or 0)
                        ),
                        "xp": int(c.get("xp") or 0),
                        "level": int(c.get("level") or 1),
                        "pending_stat_points": int(c.get("pending_stat_points") or 0),
                    }
                    for c, _ in (party_obj or [])
                    if isinstance(c, dict) and c.get("id") and c.get("user_id")
                },
                "party_skill_progress": {
                    str(int(c["id"])): {
                        "user_id": int(c["user_id"]),
                        "skill_progress": copy.deepcopy(db.get_skill_progress(c)),
                    }
                    for c, _ in (party_obj or [])
                    if isinstance(c, dict) and c.get("id") and c.get("user_id")
                },
            },
            "applied": {},
        }
        return {
            "pre_turn_count_val": pt_count_val,
            "pre_turn_history_snapshot": pt_hist_snap,
            "target_turn": tgt_turn,
            "pre_turn_daily_incursions_snapshot": pt_daily_incursions_snap,
            "pre_turn_anomaly_extra_snapshot": pt_anom_extra_snap,
            "pre_turn_dialogue_partner": pt_dlg_partner,
            "pre_turn_char_status_effects": pt_char_se,
            "snapshot": snap_obj,
        }

    def _run_pre_turn_setup_ops(
        sess_obj: Dict[str, Any],
        acts: List[Dict[str, Any]],
        snap_obj: Dict[str, Any],
        pt_count_val: int,
    ) -> dict[str, Any]:
        pre_nids: set[str] = set()
        if sess_obj.get("current_node_id"):
            pre_nids.add(str(sess_obj["current_node_id"]).strip())
        for _pa_snap in (acts or []):
            if isinstance(_pa_snap, dict) and _pa_snap.get("target_node_id"):
                pre_nids.add(str(_pa_snap["target_node_id"]).strip())
        if pre_nids:
            snap_obj["pre_turn"]["node_props_state"] = {
                _snid: db.get_world_node_props_state(session_id, _snid)
                for _snid in pre_nids
                if _snid
            }
        we_snap_res: dict[str, Any] = {}
        try:
            we_snap_res = db.get_world_events_snapshot(session_id) or {}
        except Exception:
            we_snap_res = {}
        try:
            db.save_contract_turn_snapshot(session_id, pt_count_val)
            db.snapshot_session_physical_state_for_turn(session_id, pt_count_val)
            db.snapshot_session_social_state_for_turn(session_id, pt_count_val)
            db.snapshot_session_shops_for_turn(session_id, pt_count_val)
        except Exception as _ps_pre_err:
            log.warning("Pre-turn physical/social snapshot failed (non-fatal): %s", _ps_pre_err)
        if isinstance(snap_obj.get("pre_turn"), dict) and not snap_obj["pre_turn"].get("active_realm_id"):
            snap_obj["pre_turn"]["active_realm_id"] = _resolve_session_realm_id_safe(session_id, sess_obj)
        if isinstance(snap_obj.get("pre_turn"), dict) and session_id:
            try:
                from mechanics.phone import scenario_has_smartphone as _snap_has_phone

                if _snap_has_phone(str(sess_obj.get("scenario") or "")):
                    _snap_day = max(1, int(sess_obj.get("current_day") or 1))
                    with db.get_conn() as _pm_conn:
                        _pm_row = _pm_conn.execute(
                            "SELECT COALESCE(MAX(id), 0) AS max_id FROM phone_messages WHERE session_id = ?",
                            (int(session_id),),
                        ).fetchone()
                        snap_obj["pre_turn"]["pre_phone_msg_max_id"] = int(_pm_row["max_id"] or 0) if _pm_row else 0
                        _pg_row = _pm_conn.execute(
                            "SELECT COALESCE(MAX(id), 0) AS max_id FROM phone_gossip_feed WHERE session_id = ?",
                            (int(session_id),),
                        ).fetchone()
                        snap_obj["pre_turn"]["pre_phone_gossip_max_id"] = int(_pg_row["max_id"] or 0) if _pg_row else 0
                        _pd_rows = _pm_conn.execute(
                            """SELECT npc_id, current_day, intent, attempt_count, success_count,
                                      over_limit_count, last_outcome, metadata_json, updated_at
                               FROM phone_daily_interactions
                               WHERE session_id = ? AND current_day = ?""",
                            (int(session_id), _snap_day),
                        ).fetchall()
                        snap_obj["pre_turn"]["pre_phone_daily_rows"] = [dict(r) for r in (_pd_rows or [])]
                else:
                    snap_obj["pre_turn"]["pre_phone_msg_max_id"] = 0
                    snap_obj["pre_turn"]["pre_phone_gossip_max_id"] = 0
                    snap_obj["pre_turn"]["pre_phone_daily_rows"] = []
            except Exception:
                pass
        db.set_turn_snapshot(session_id, snap_obj)
        return we_snap_res

    turn_id = str(uuid.uuid4())
    _outer_phase_timer = get_active_turn_timer()
    _owns_phase_timer = _outer_phase_timer is None
    _phase_timer = _outer_phase_timer or TurnPhaseTimer(session_id=session_id, turn_id=turn_id)
    _hook_db_commit_ms = 0.0
    sync_picks_rollback_json: Optional[str] = None
    _pre_resolved_state: Any = None
    _pre_resolved_ctx: Any = None
    _pre_turn_err: Optional[BaseException] = None

    if mode != "sync":
        def _preload_and_setup_pre_turn_sync():
            _t_pt_preload = time.perf_counter()
            _pt_mech_ms = 0.0
            with db.UnitOfWork() as uow_conn:
                sess_local, party_local = db.preload_turn_party_bundle(session_id)
                if not sess_local:
                    raise ValueError(f"Session {session_id} not found")
                act_local = action
                if actions is not None:
                    acts_local = [_rehydrate_action_dict(a) for a in list(actions)]
                    if acts_local and not act_local:
                        act_local = acts_local[0]
                    mp_local = {
                        (a.get("user_id") or (a.get("char") or {}).get("user_id", user_id)): a.get("mp_spent", 0)
                        for a in acts_local
                        if isinstance(a, dict) and a.get("_mp_already_deducted")
                    }
                else:
                    acts_local = [_rehydrate_action_dict(act_local)]
                    mp_local = (
                        {user_id: act_local.get("mp_spent", 0)}
                        if isinstance(act_local, dict) and act_local.get("_mp_already_deducted")
                        else {}
                    )
                prev_st_rb_local = None
                for a in acts_local:
                    if isinstance(a, dict) and isinstance(a.get("_prev_stealth_state"), dict) and prev_st_rb_local is None:
                        prev_st_rb_local = a.get("_prev_stealth_state")
                    if isinstance(a, dict) and isinstance(a.get("stealth_state"), dict):
                        sess_local["stealth_state"] = copy.deepcopy(a["stealth_state"])
                meta_local = _build_pre_turn_snapshot_bundle(
                    sess_local, party_local, acts_local, turn_id, prev_st_rb_local
                )
                pre_nb_snap_local = copy.deepcopy(list(sess_local.get("nearby_enemies") or []))
                pre_had_tl_local = isinstance(sess_local, dict) and "combat_threat_ledger" in sess_local
                pre_had_bt_local = isinstance(sess_local, dict) and "combat_boss_telegraph" in sess_local

                snap_obj_local = meta_local["snapshot"]
                pt_count_local = meta_local["pre_turn_count_val"]
                _pre_turn_nid_local = str(sess_local.get("current_node_id") or "").strip()
                _pre_realm_id_local = _resolve_session_realm_id_safe(session_id, sess_local)
                if isinstance(snap_obj_local.get("pre_turn"), dict) and not snap_obj_local["pre_turn"].get("active_realm_id"):
                    snap_obj_local["pre_turn"]["active_realm_id"] = _pre_realm_id_local
                pre_nids: set[str] = set()
                if sess_local.get("current_node_id"):
                    pre_nids.add(str(sess_local["current_node_id"]).strip())
                for _pa_snap in (acts_local or []):
                    if isinstance(_pa_snap, dict) and _pa_snap.get("target_node_id"):
                        pre_nids.add(str(_pa_snap["target_node_id"]).strip())
                if pre_nids:
                    snap_obj_local["pre_turn"]["node_props_state"] = {
                        _snid: db.get_world_node_props_state(session_id, _snid)
                        for _snid in pre_nids
                        if _snid
                    }
                we_local: dict[str, Any] = {}
                try:
                    we_local = db.get_world_events_snapshot(session_id) or {}
                except Exception:
                    we_local = {}

                from db.characters.contracts import _load_raw_session_contracts, _load_raw_session_grudges
                from mechanics.characters.physical_state.garments_db import (
                    _load_raw_actor_garments,
                    _load_raw_actor_physical_states,
                )

                _pre_c = _load_raw_session_contracts(session_id, conn=uow_conn)
                _pre_g = _load_raw_session_grudges(session_id, conn=uow_conn)
                _pre_ps = _load_raw_actor_physical_states(session_id, conn=uow_conn)
                _pre_pg = _load_raw_actor_garments(session_id, conn=uow_conn)
                _, _pre_ps_room_json = db.uow_cache_get(
                    ("session_physical_state_json", int(session_id)), conn=uow_conn
                )
                from db.social.social_pacing import _load_raw_social_snapshot_rows
                _pre_soc_c: Any = None
                _pre_soc_d: Any = None
                _pre_soc_t: Any = None
                _social_snap_preloaded = False
                try:
                    _pre_soc_c, _pre_soc_d, _pre_soc_t = _load_raw_social_snapshot_rows(session_id, conn=uow_conn)
                    _social_snap_preloaded = True
                except Exception:
                    _social_snap_preloaded = False

                sess_local["_target_turn"] = meta_local["target_turn"]
                sess_local["_just_advanced_quest_ids"] = []
                sess_local["_world_events_snapshot"] = dict(we_local)
                sess_local.pop("_cached_factions", None)
                sess_local.pop("_room_hierarchy_cache", None)
                turn_ctx_local = game_engine.TurnExecutionContext(
                    session_id, sess_local, party=party_local, actions=acts_local
                )
                turn_ctx_local.clock.target_turn = meta_local["target_turn"]
                turn_ctx_local.world_stage.world_events_snapshot = dict(we_local)
                turn_ctx_local.world_stage.just_advanced_quest_ids = []

                import game_engine.turn.core as _gt_core

                _has_prop_buy = any(
                    isinstance(_pa, dict) and str(_pa.get("intent") or "").strip().lower() == "property_purchase"
                    for _pa in acts_local
                )
                _can_merge_pre_turn = (
                    not _has_prop_buy
                    and _callable_accepts_kwarg(game_engine.resolve_turn, "pre_state")
                    and getattr(_gt_core.run_pre_turn_phase, "__module__", "") == "game_engine.turn.pre_turn"
                )

                pre_state_local: Any = None
                pre_turn_err_local: Optional[BaseException] = None
                if _can_merge_pre_turn:
                    from game_engine.turn.pre_turn import _run_pre_turn_phase_impl
                    pre_eq_by_uid: dict[int, dict[str, Any]] = {}
                    for _pe_entry in (party_local or ()):
                        if isinstance(_pe_entry, (tuple, list)) and len(_pe_entry) >= 2:
                            _pe_char, _pe_inv = _pe_entry[0], _pe_entry[1]
                            if (
                                isinstance(_pe_char, dict)
                                and _pe_char.get("user_id") is not None
                                and isinstance(_pe_inv, list)
                            ):
                                from mechanics.combat.attributes import build_equipment_by_slot as _build_eq_by_slot
                                _equipped_list = [
                                    dict(_it)
                                    for _it in _pe_inv
                                    if isinstance(_it, dict) and _it.get("equipped") and _it.get("slot")
                                ]
                                _by_slot = _build_eq_by_slot(_equipped_list)
                                pre_eq_by_uid[int(_pe_char["user_id"])] = {
                                    _slot: _by_slot.get(_slot) for _slot in EQUIPMENT_SLOTS
                                }
                    _prev_preloaded_eq_local = sess_local.get("_preloaded_equipment_by_uid")
                    if pre_eq_by_uid:
                        sess_local["_preloaded_equipment_by_uid"] = pre_eq_by_uid
                    _t_pt_mech = time.perf_counter()
                    try:
                        with db.savepoint(uow_conn, "sp_merged_pre_turn"):
                            pre_state_local = _run_pre_turn_phase_impl(
                                sess_local,
                                party_local,
                                acts_local,
                                is_retry=False,
                                ctx=turn_ctx_local,
                            )
                    except BaseException as _pt_exc:
                        if not isinstance(_pt_exc, Exception):
                            raise
                        pre_turn_err_local = _pt_exc
                        sess_local.pop("_ctx", None)
                    finally:
                        if _prev_preloaded_eq_local is not None:
                            sess_local["_preloaded_equipment_by_uid"] = _prev_preloaded_eq_local
                        else:
                            sess_local.pop("_preloaded_equipment_by_uid", None)
                        _pt_mech_ms += (time.perf_counter() - _t_pt_mech) * 1000.0

                _pre_state_realm_local = (
                    str(getattr(pre_state_local, "active_realm_id", "") or "").strip()
                    if pre_state_local is not None
                    else ""
                )
                _post_pre_realm_id_local = (
                    _pre_state_realm_local
                    or (
                        _pre_realm_id_local
                        if str(sess_local.get("current_node_id") or "").strip() == _pre_turn_nid_local
                        else _resolve_session_realm_id_safe(session_id, sess_local)
                    )
                )
                if _post_pre_realm_id_local and not sess_local.get("active_realm_id"):
                    sess_local["active_realm_id"] = _post_pre_realm_id_local

                try:
                    _sct_kw: Dict[str, Any] = {}
                    if _callable_accepts_kwarg(db.save_contract_turn_snapshot, "preloaded_contracts"):
                        _sct_kw["preloaded_contracts"] = _pre_c
                        _sct_kw["preloaded_grudges"] = _pre_g
                    db.save_contract_turn_snapshot(session_id, pt_count_local, **_sct_kw)

                    _spt_kw: Dict[str, Any] = {}
                    if _callable_accepts_kwarg(db.snapshot_session_physical_state_for_turn, "preloaded_states"):
                        _spt_kw["preloaded_states"] = _pre_ps
                        _spt_kw["preloaded_garments"] = _pre_pg
                    if isinstance(_pre_ps_room_json, str) and _callable_accepts_kwarg(
                        db.snapshot_session_physical_state_for_turn, "preloaded_room_meta_json"
                    ):
                        _spt_kw["preloaded_room_meta_json"] = _pre_ps_room_json
                    db.snapshot_session_physical_state_for_turn(session_id, pt_count_local, **_spt_kw)
                    _soc_kw: Dict[str, Any] = {"conn": uow_conn}
                    if _social_snap_preloaded and _callable_accepts_kwarg(
                        db.snapshot_session_social_state_for_turn, "preloaded_composure"
                    ):
                        _soc_kw["preloaded_composure"] = _pre_soc_c
                        _soc_kw["preloaded_daily"] = _pre_soc_d
                        _soc_kw["preloaded_topics"] = _pre_soc_t
                    db.snapshot_session_social_state_for_turn(session_id, pt_count_local, **_soc_kw)
                    db.snapshot_session_shops_for_turn(session_id, pt_count_local, conn=uow_conn)
                except Exception as _ps_pre_err:
                    log.warning("Pre-turn physical/social snapshot failed (non-fatal): %s", _ps_pre_err)
                if isinstance(snap_obj_local.get("pre_turn"), dict) and session_id:
                    try:
                        from mechanics.phone import scenario_has_smartphone as _snap_has_phone_l
                        if _snap_has_phone_l(str(sess_local.get("scenario") or "")):
                            _snap_day_l = max(1, int(sess_local.get("current_day") or 1))
                            _pm_row_l = uow_conn.execute(
                                "SELECT COALESCE(MAX(id), 0) AS max_id FROM phone_messages WHERE session_id = ?",
                                (int(session_id),),
                            ).fetchone()
                            snap_obj_local["pre_turn"]["pre_phone_msg_max_id"] = (
                                int(_pm_row_l["max_id"] or 0) if _pm_row_l else 0
                            )
                            _pg_row_l = uow_conn.execute(
                                "SELECT COALESCE(MAX(id), 0) AS max_id FROM phone_gossip_feed WHERE session_id = ?",
                                (int(session_id),),
                            ).fetchone()
                            snap_obj_local["pre_turn"]["pre_phone_gossip_max_id"] = (
                                int(_pg_row_l["max_id"] or 0) if _pg_row_l else 0
                            )
                            _pd_rows_l = uow_conn.execute(
                                """SELECT npc_id, current_day, intent, attempt_count, success_count,
                                          over_limit_count, last_outcome, metadata_json, updated_at
                                   FROM phone_daily_interactions
                                   WHERE session_id = ? AND current_day = ?""",
                                (int(session_id), _snap_day_l),
                            ).fetchall()
                            snap_obj_local["pre_turn"]["pre_phone_daily_rows"] = [dict(r) for r in (_pd_rows_l or [])]
                        else:
                            snap_obj_local["pre_turn"]["pre_phone_msg_max_id"] = 0
                            snap_obj_local["pre_turn"]["pre_phone_gossip_max_id"] = 0
                            snap_obj_local["pre_turn"]["pre_phone_daily_rows"] = []
                    except Exception:
                        pass
                db.set_turn_snapshot(session_id, snap_obj_local)

                _total_pt_sync_ms = (time.perf_counter() - _t_pt_preload) * 1000.0
                return (
                    sess_local,
                    party_local,
                    acts_local,
                    act_local,
                    mp_local,
                    prev_st_rb_local,
                    meta_local,
                    we_local,
                    turn_ctx_local,
                    pre_state_local,
                    pre_turn_err_local,
                    pre_nb_snap_local,
                    pre_had_tl_local,
                    pre_had_bt_local,
                    max(0.0, _total_pt_sync_ms - _pt_mech_ms),
                    _pt_mech_ms,
                )

        (
            session,
            party,
            actions,
            action,
            mp_already_spent,
            prev_st_rollback,
            _pre_meta,
            we_snap,
            _pre_resolved_ctx,
            _pre_resolved_state,
            _pre_turn_err,
            pre_turn_nearby_enemies_snapshot,
            pre_turn_had_threat_ledger,
            pre_turn_had_boss_telegraph,
            _pt_preload_ms,
            _pt_mech_ms_val,
        ) = await adb(_preload_and_setup_pre_turn_sync)
        _phase_timer.add_ms("preload_ms", _pt_preload_ms)
        _phase_timer.add_ms("mechanics_ms", _pt_mech_ms_val)
        pre_turn_count_val = _pre_meta["pre_turn_count_val"]
        pre_turn_history_snapshot = _pre_meta["pre_turn_history_snapshot"]
        target_turn = _pre_meta["target_turn"]
        pre_turn_daily_incursions_snapshot = _pre_meta["pre_turn_daily_incursions_snapshot"]
        pre_turn_anomaly_extra_snapshot = _pre_meta["pre_turn_anomaly_extra_snapshot"]
        pre_turn_dialogue_partner = _pre_meta["pre_turn_dialogue_partner"]
        pre_turn_char_status_effects = _pre_meta["pre_turn_char_status_effects"]
        snapshot = _pre_meta["snapshot"]
        turn_ctx = _pre_resolved_ctx
    else:
        session, party = await adb(db.preload_turn_party_bundle, session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found")

        if actions is not None:
            actions = [_rehydrate_action_dict(a) for a in list(actions)]
            if actions and not action:
                action = actions[0]
            mp_already_spent = {
                (a.get("user_id") or (a.get("char") or {}).get("user_id", user_id)): a.get("mp_spent", 0)
                for a in actions
                if isinstance(a, dict) and a.get("_mp_already_deducted")
            }
            sync_picks_rollback_json = json.dumps(session.get("pending_picks") or {}, default=_json_pick_default)
            await adb(db.update_session, session_id, pending_picks_json="{}")
        elif len(party) > 1:
            picks = session.get("pending_picks", {})
            picks[str(user_id)] = action
            serialized_picks = json.dumps(picks, default=_json_pick_default)
            await adb(db.update_session, session_id, pending_picks_json=serialized_picks)

            if len(picks) < len(party):
                raise ValueError("waiting_for_party")

            # Everyone locked in
            sync_picks_rollback_json = serialized_picks
            actions = [_rehydrate_action_dict(a) for a in picks.values()]
            mp_already_spent = {
                (a.get("user_id") or (a.get("char") or {}).get("user_id", user_id)): a.get("mp_spent", 0)
                for a in actions
                if a.get("_mp_already_deducted")
            }
            await adb(db.update_session, session_id, pending_picks_json="{}")
        else:
            actions = [_rehydrate_action_dict(action)]
            mp_already_spent = (
                {user_id: action.get("mp_spent", 0)}
                if action.get("_mp_already_deducted")
                else {}
            )

        prev_st_rollback = None
        for a in actions:
            if isinstance(a, dict) and isinstance(a.get("_prev_stealth_state"), dict) and prev_st_rollback is None:
                prev_st_rollback = a.get("_prev_stealth_state")
            if isinstance(a, dict) and isinstance(a.get("stealth_state"), dict):
                session["stealth_state"] = copy.deepcopy(a["stealth_state"])

        _pre_meta = _build_pre_turn_snapshot_bundle(session, party, actions, turn_id, prev_st_rollback)
        pre_turn_count_val = _pre_meta["pre_turn_count_val"]
        pre_turn_history_snapshot = _pre_meta["pre_turn_history_snapshot"]
        target_turn = _pre_meta["target_turn"]
        pre_turn_daily_incursions_snapshot = _pre_meta["pre_turn_daily_incursions_snapshot"]
        pre_turn_anomaly_extra_snapshot = _pre_meta["pre_turn_anomaly_extra_snapshot"]
        pre_turn_dialogue_partner = _pre_meta["pre_turn_dialogue_partner"]
        pre_turn_char_status_effects = _pre_meta["pre_turn_char_status_effects"]
        snapshot = _pre_meta["snapshot"]

        def _pre_turn_setup_bundle() -> dict[str, Any]:
            with db.UnitOfWork():
                return _run_pre_turn_setup_ops(session, actions, snapshot, pre_turn_count_val)

        with _phase_timer.measure("preload_ms"):
            we_snap = await adb(_pre_turn_setup_bundle)
        if isinstance(session, dict):
            session["_target_turn"] = target_turn
            session["_just_advanced_quest_ids"] = []
            session["_world_events_snapshot"] = dict(we_snap or {})
            # Per-turn hierarchy caches are rebuilt by context.py; never let a previous turn's copy leak in.
            session.pop("_cached_factions", None)
            session.pop("_room_hierarchy_cache", None)
        turn_ctx = game_engine.TurnExecutionContext(session_id, session, party=party, actions=actions)
        turn_ctx.clock.target_turn = target_turn
        turn_ctx.world_stage.world_events_snapshot = dict(we_snap or {})
        turn_ctx.world_stage.just_advanced_quest_ids = []

        pre_turn_nearby_enemies_snapshot = copy.deepcopy(list(session.get("nearby_enemies") or []))
        pre_turn_had_threat_ledger = isinstance(session, dict) and "combat_threat_ledger" in session
        pre_turn_had_boss_telegraph = isinstance(session, dict) and "combat_boss_telegraph" in session

        _eff_sess_mode = str(session.get("mode") or "").strip().lower() if isinstance(session, dict) else ""
        if _eff_sess_mode == "sync" and (len(party) > 1 or len(actions) > 1):
            _sync_acad_res = await adb(
                _resolve_sync_academic_picks_batch,
                session_id,
                user_id,
                session,
                party,
                actions,
                target_turn,
            )
            if isinstance(_sync_acad_res, dict) and _sync_acad_res.get("any_jumped") and isinstance(session, dict):
                session["current_day"] = int(_sync_acad_res["day"])
                session["current_minute"] = int(_sync_acad_res["minute"])
                if _sync_acad_res.get("location"):
                    session["current_location"] = str(_sync_acad_res["location"])
                if _sync_acad_res.get("node_id"):
                    session["current_node_id"] = str(_sync_acad_res["node_id"])

    async def _rollback_turn_failure(err: BaseException) -> None:
        if isinstance(session, dict):
            session.pop("_target_turn", None)
            session.pop("_pre_turn_quest_res", None)
            session["current_location"] = snapshot["pre_turn"].get("location", "")
            session["current_node_id"] = snapshot["pre_turn"].get("current_node_id", "")
            session["focal_point"] = snapshot["pre_turn"].get("focal_point", "")
            session["scene_stage_state"] = copy.deepcopy(snapshot["pre_turn"].get("scene_stage_state") or {})
            session["etiquette_strikes"] = copy.deepcopy(snapshot["pre_turn"].get("etiquette_strikes") or {})
            session["scene_friction"] = copy.deepcopy(snapshot["pre_turn"].get("scene_friction") or {})
            if snapshot["pre_turn"].get("current_day") is not None:
                session["current_day"] = int(snapshot["pre_turn"]["current_day"])
            if snapshot["pre_turn"].get("current_minute") is not None:
                session["current_minute"] = int(snapshot["pre_turn"]["current_minute"])
            if snapshot["pre_turn"].get("season_length") is not None:
                session["season_length"] = int(snapshot["pre_turn"]["season_length"])
            if isinstance(snapshot["pre_turn"].get("calendar_state"), dict):
                session["calendar_state"] = copy.deepcopy(snapshot["pre_turn"]["calendar_state"])
            if isinstance(snapshot["pre_turn"].get("merchant"), dict):
                session["merchant"] = copy.deepcopy(snapshot["pre_turn"]["merchant"])
            # Transient etiquette / forced-exit state staged by pre_turn must not survive a failed turn.
            session.pop("_etiquette_breach_turn", None)
            session.pop("_pre_turn_social_res", None)
            session["dialogue_partner"] = pre_turn_dialogue_partner
            session["dialogue_partners"] = copy.deepcopy(pre_turn_anomaly_extra_snapshot.get("dialogue_partners"))
            if pre_turn_anomaly_extra_snapshot.get("resonance_scan_until_minute") is None:
                session.pop("resonance_scan_until_minute", None)
            else:
                session["resonance_scan_until_minute"] = copy.deepcopy(
                    pre_turn_anomaly_extra_snapshot["resonance_scan_until_minute"]
                )
            session["waiting_outside_companions"] = copy.deepcopy(
                list(snapshot["pre_turn"].get("waiting_outside_companions") or [])
            )
            session["nearby_enemies"] = copy.deepcopy(pre_turn_nearby_enemies_snapshot)
            session["current_npcs"] = copy.deepcopy(snapshot["pre_turn"]["npcs"])
            if pre_turn_had_threat_ledger:
                session["combat_threat_ledger"] = copy.deepcopy(snapshot["pre_turn"]["combat_threat_ledger"])
            else:
                session.pop("combat_threat_ledger", None)
            if pre_turn_had_boss_telegraph:
                session["combat_boss_telegraph"] = copy.deepcopy(snapshot["pre_turn"]["combat_boss_telegraph"])
            else:
                session.pop("combat_boss_telegraph", None)
        if isinstance(err, Exception):
            log.error("Hard failure during turn execution for session %s: %s", session_id, err, exc_info=True)
        snapshot["status"] = "failed_hard"
        if _is_llm_unavailable_exception(err):
            snapshot["fallback_reason"] = "models_unavailable"
        else:
            snapshot["fallback_reason"] = "engine_error"
            snapshot["error"] = f"{type(err).__name__}: {err}"

        rollback_kwargs: Dict[str, Any] = {
            "turn_count": pre_turn_count_val,
            "current_day": int(snapshot["pre_turn"].get("current_day") or 1),
            "current_minute": int(480 if snapshot["pre_turn"].get("current_minute") is None else snapshot["pre_turn"].get("current_minute")),
            "season_length": normalize_season_length(snapshot["pre_turn"].get("season_length")),
            "calendar_state": copy.deepcopy(snapshot["pre_turn"].get("calendar_state") or {}),
            "merchant_json": json.dumps(snapshot["pre_turn"].get("merchant") or {}, default=str),
            "history_json": json.dumps(pre_turn_history_snapshot, default=str),
            "current_location": snapshot["pre_turn"].get("location", ""),
            "current_node_id": snapshot["pre_turn"].get("current_node_id", ""),
            "focal_point": snapshot["pre_turn"].get("focal_point", ""),
            "nearby_enemies": pre_turn_nearby_enemies_snapshot,
            "current_npcs": snapshot["pre_turn"]["npcs"],
            "dialogue_partner": pre_turn_dialogue_partner,
            "combat_threat_ledger": copy.deepcopy(snapshot["pre_turn"]["combat_threat_ledger"]),
            "combat_boss_telegraph": copy.deepcopy(snapshot["pre_turn"]["combat_boss_telegraph"]),
        }
        has_party_npcs_rb = "party_npcs" in snapshot["pre_turn"]
        if has_party_npcs_rb:
            rollback_kwargs["party_npcs"] = snapshot["pre_turn"]["party_npcs"]
        if prev_st_rollback is not None:
            rollback_kwargs["stealth_state"] = prev_st_rollback
        if sync_picks_rollback_json is not None:
            rollback_kwargs["pending_picks_json"] = sync_picks_rollback_json
        extra_restore: Dict[str, Any] = dict(pre_turn_anomaly_extra_snapshot)
        extra_restore["player_resonance_pips"] = copy.deepcopy(snapshot["pre_turn"]["player_resonance_pips"])
        extra_restore["telemetry_calibrations_used"] = copy.deepcopy(snapshot["pre_turn"]["telemetry_calibrations_used"])
        extra_restore["waiting_outside_companions"] = copy.deepcopy(
            list(snapshot["pre_turn"].get("waiting_outside_companions") or [])
        )
        extra_restore["scene_stage_state"] = copy.deepcopy(
            snapshot["pre_turn"].get("scene_stage_state") or {}
        )
        extra_restore["etiquette_strikes"] = copy.deepcopy(
            snapshot["pre_turn"].get("etiquette_strikes") or {}
        )
        extra_restore["scene_friction"] = copy.deepcopy(
            snapshot["pre_turn"].get("scene_friction") or {}
        )
        if pre_turn_daily_incursions_snapshot is not None:
            extra_restore["daily_incursions"] = pre_turn_daily_incursions_snapshot
            extra_restore["daily_breaches"] = pre_turn_daily_incursions_snapshot
        if extra_restore:
            rollback_kwargs["extra"] = extra_restore

        from services.examine_service import invalidate_examine_cache

        def _apply_turn_failure_rollback_bundle() -> None:
            with db.UnitOfWork() as _rb_uow_conn:
                if isinstance(session, dict) and session.get("_sim_entered_this_turn"):
                    from mechanics.combat.simulation_room import exit_combat_sim_room
                    exit_combat_sim_room(session_id, conn=_rb_uow_conn)
                    session.pop("_sim_entered_this_turn", None)
                if isinstance(session, dict) and session.get("_desire_entered_this_turn"):
                    from mechanics.intimacy.desire_room import exit_desire_room
                    exit_desire_room(session_id, conn=_rb_uow_conn)
                    session.pop("_desire_entered_this_turn", None)
                db.rollback_session_normalized_state_after_turn(
                    session_id,
                    pre_turn_count_val,
                    invalidate_cache_cb=invalidate_examine_cache,
                )
                if has_party_npcs_rb:
                    db.set_session_party_npcs(session_id, snapshot["pre_turn"]["party_npcs"])
                for _rb_uid, _rb_effs in pre_turn_char_status_effects.items():
                    db.set_status_effects(int(_rb_uid), copy.deepcopy(_rb_effs), session_id=session_id)
                for _rb_cid_str, _rb_v in (snapshot["pre_turn"].get("party_vitals") or {}).items():
                    if not isinstance(_rb_v, dict):
                        continue
                    _rb_fields: Dict[str, Any] = {
                        "hp": int(_rb_v["hp"]),
                        "mp": int(_rb_v["mp"]),
                        "temp_hp": int(_rb_v["temp_hp"]),
                        "xp": int(_rb_v["xp"]),
                        "level": int(_rb_v["level"]),
                    }
                    if "max_hp" in _rb_v and _rb_v["max_hp"] is not None:
                        _rb_fields["max_hp"] = int(_rb_v["max_hp"])
                    if "max_mp" in _rb_v and _rb_v["max_mp"] is not None:
                        _rb_fields["max_mp"] = int(_rb_v["max_mp"])
                    if "pending_stat_points" in _rb_v and _rb_v["pending_stat_points"] is not None:
                        _rb_fields["pending_stat_points"] = int(_rb_v["pending_stat_points"])
                    db.update_character_fields(
                        int(_rb_v["user_id"]),
                        session_id=session_id,
                        character_id=int(_rb_cid_str),
                        **_rb_fields,
                    )
                for _rb_cid_str, _rb_sp in (snapshot["pre_turn"].get("party_skill_progress") or {}).items():
                    if not isinstance(_rb_sp, dict):
                        continue
                    db.set_skill_progress(
                        int(_rb_sp["user_id"]),
                        copy.deepcopy(_rb_sp.get("skill_progress") or {}),
                        character_id=int(_rb_cid_str),
                        session_id=session_id,
                    )
                if isinstance(rollback_kwargs.get("calendar_state"), dict):
                    live_meta_rb = db.get_session_meta(session_id) or {}
                    live_cal_rb = live_meta_rb.get("calendar_state") if isinstance(live_meta_rb.get("calendar_state"), dict) else {}
                    rb_cal = copy.deepcopy(rollback_kwargs["calendar_state"])
                    if isinstance(live_cal_rb.get("pins"), dict) and live_cal_rb["pins"]:
                        rb_cal["pins"] = copy.deepcopy(live_cal_rb["pins"])
                    else:
                        rb_cal.pop("pins", None)
                    rollback_kwargs["calendar_state"] = rb_cal
                db.update_session(session_id, **rollback_kwargs)
                db.set_turn_snapshot(session_id, snapshot)

        try:
            await adb(_apply_turn_failure_rollback_bundle)
            if has_party_npcs_rb and isinstance(session, dict):
                session["party_npcs"] = copy.deepcopy(snapshot["pre_turn"]["party_npcs"])
            for _rb_uid, _rb_effs in pre_turn_char_status_effects.items():
                for _p_entry in (party or []):
                    _p_char = _p_entry[0] if isinstance(_p_entry, (tuple, list)) and _p_entry else _p_entry
                    if isinstance(_p_char, dict) and _p_char.get("user_id") and int(_p_char["user_id"]) == int(_rb_uid):
                        _p_char["status_effects"] = copy.deepcopy(_rb_effs)
            for _rb_cid_str, _rb_v in (snapshot["pre_turn"].get("party_vitals") or {}).items():
                if not isinstance(_rb_v, dict):
                    continue
                for _p_entry in (party or []):
                    _p_char = _p_entry[0] if isinstance(_p_entry, (tuple, list)) and _p_entry else _p_entry
                    if isinstance(_p_char, dict) and _p_char.get("id") and int(_p_char["id"]) == int(_rb_cid_str):
                        for _vk in ("hp", "mp", "temp_hp", "max_hp", "max_mp", "xp", "level", "pending_stat_points"):
                            if _vk in _rb_v:
                                _p_char[_vk] = _rb_v[_vk]
            for _rb_cid_str, _rb_sp in (snapshot["pre_turn"].get("party_skill_progress") or {}).items():
                if not isinstance(_rb_sp, dict):
                    continue
                for _p_entry in (party or []):
                    _p_char = _p_entry[0] if isinstance(_p_entry, (tuple, list)) and _p_entry else _p_entry
                    if isinstance(_p_char, dict) and _p_char.get("id") and int(_p_char["id"]) == int(_rb_cid_str):
                        _sp_copy = copy.deepcopy(_rb_sp.get("skill_progress") or {})
                        _p_char["skill_progress"] = json.dumps(_sp_copy) if isinstance(_p_char.get("skill_progress"), str) else _sp_copy
        except Exception as _rb_err:
            log.error(
                "Atomic turn failure rollback failed for session %s: %s",
                session_id,
                _rb_err,
                exc_info=True,
            )
            await adb(db.set_turn_snapshot, session_id, snapshot)

    # Resolve the turn with the LLM — resolve_turn now always returns a dict
    try:
        if _pre_turn_err is not None:
            raise _pre_turn_err
        for _pa in actions:
            if isinstance(_pa, dict) and str(_pa.get("intent") or "").strip().lower() == "property_purchase":
                _p_uid = int(_pa.get("user_id") or (_pa.get("char") or {}).get("user_id") or user_id)
                _p_id = str(_pa.get("property_id") or "").strip()
                if not _p_id and _pa.get("target_node_id"):
                    from mechanics.world.locations.realty_catalog import find_realty_by_node_id
                    _c_fb = await adb(find_realty_by_node_id, str(_pa["target_node_id"]), session_or_id=session or session_id)
                    if _c_fb:
                        _p_id = _c_fb["property_id"]
                if _p_id:
                    _buy_res = await adb(db.atomic_purchase_property, session_id, _p_uid, _p_id, turn_number=target_turn)
                    if _buy_res.get("ok"):
                        _pa["gold_spent"] = 0
                        _pa["_gold_already_deducted"] = True
                        _updated_gold = _buy_res.get("new_gold")
                        if _updated_gold is None:
                            _updated_gold = _buy_res.get("gold")
                        for _idx_m, (_pc, _pinv) in enumerate(party):
                            if int(_pc.get("user_id") or 0) == _p_uid:
                                if _updated_gold is not None:
                                    _pc["gold"] = int(_updated_gold)
                                party[_idx_m] = (_pc, _pinv)
                    else:
                        _pa["target_node_id"] = ""
                        _pa["target_location"] = ""
                        _pa["label"] = f"Inspect the realty listing outside ({_buy_res.get('message') or _buy_res.get('reason') or 'purchase declined'})"

        resolve_kwargs: Dict[str, Any] = {"stream_callback": stream_callback}
        if _callable_accepts_kwarg(game_engine.resolve_turn, "ctx"):
            resolve_kwargs["ctx"] = turn_ctx
        if _pre_resolved_state is not None and _callable_accepts_kwarg(game_engine.resolve_turn, "pre_state"):
            resolve_kwargs["pre_state"] = _pre_resolved_state
    except BaseException as e:
        await _get_turn_service()._await_uninterruptible(_rollback_turn_failure(e), reraise_cancel=False)
        raise e

    raw_hist_pre = list(session.get("history") or [])
    if not raw_hist_pre and session.get("narrative"):
        raw_hist_pre.append({
            "type": "scene",
            "scene_title": session.get("scene_title") or "Beginning",
            "narrative": session.get("narrative") or "",
            "next_narrative": session.get("narrative") or "",
            "location": session.get("current_location") or "",
            "scene_image_url": session.get("scene_image_url"),
        })

    from mechanics.world.events import build_client_world_pulse_payload as _build_wp_payload
    _hook_result: List[Any] = [None]
    _season_toast_holder: List[Optional[Dict[str, Any]]] = [None]

    def _apply_and_finalize_core(
        outcome: Any,
        uow_conn: Any,
        post_deferred_writes: Optional[list] = None,
    ) -> Tuple[
        Dict[Any, List[str]],
        Optional[Dict[str, Any]],
        Optional[Dict[str, Any]],
        List[Any],
        int,
        List[int],
        Dict[Any, int],
        Dict[Any, List[int]],
        Optional[Tuple[int, int]],
        Optional[Tuple[str, str, List[Dict[str, Any]], bool, List[Any], Any]],
    ]:
        prewarm_args: Optional[Tuple[int, int]] = None
        if isinstance(outcome, dict) and isinstance(session, dict) and "stealth_state" not in outcome:
            outcome["stealth_state"] = session.get("stealth_state")
        if isinstance(outcome, dict):
            outcome["_target_turn"] = target_turn
        deferred_tail_writes_local: list = []
        apply_kwargs: Dict[str, Any] = {"actions": actions}
        if _callable_accepts_kwarg(game_engine.apply_outcome, "ctx"):
            apply_kwargs["ctx"] = turn_ctx
        if _callable_accepts_kwarg(game_engine.apply_outcome, "defer_social_snapshot"):
            apply_kwargs["defer_social_snapshot"] = True
        if _callable_accepts_kwarg(game_engine.apply_outcome, "deferred_tail_writes"):
            apply_kwargs["deferred_tail_writes"] = deferred_tail_writes_local
        from mechanics.combat.simulation_room import (
            COMBAT_SIM_INTENT as _SIM_INTENT_RES,
            exit_combat_sim_room as _exit_sim_room_res,
            is_session_in_combat_sim as _is_in_sim_res,
        )
        _sim_acts_res = [
            _sa_r for _sa_r in (actions or [])
            if isinstance(_sa_r, dict) and str(_sa_r.get("intent") or "").strip().lower() == _SIM_INTENT_RES
        ]
        _is_sim_enter_res = any(str(_sa_r.get("sub_intent") or "").strip().lower() == "combat_sim_enter" for _sa_r in _sim_acts_res)
        _is_sim_exit_res = any(str(_sa_r.get("sub_intent") or "").strip().lower() == "combat_sim_exit" for _sa_r in _sim_acts_res)
        _is_sim_turn_res = bool(_is_in_sim_res(session) or _is_sim_enter_res or _is_sim_exit_res)

        from mechanics.intimacy.desire_room import (
            DESIRE_ROOM_INTENT as _DESIRE_INTENT_RES,
            exit_desire_room as _exit_desire_room_res,
            is_session_in_desire_room as _is_in_desire_res,
        )
        _des_acts_res = [
            _da_r for _da_r in (actions or [])
            if isinstance(_da_r, dict) and str(_da_r.get("intent") or "").strip().lower() == _DESIRE_INTENT_RES
        ]
        _is_des_enter_res = any(str(_da_r.get("sub_intent") or "").strip().lower() == "desire_room_enter" for _da_r in _des_acts_res)
        _is_des_exit_res = any(str(_da_r.get("sub_intent") or "").strip().lower() == "desire_room_exit" for _da_r in _des_acts_res)
        _is_des_turn_res = bool(_is_in_desire_res(session) or _is_des_enter_res or _is_des_exit_res)

        try:
            items_gained_local = game_engine.apply_outcome(
                session_id,
                party,
                outcome,
                mp_already_spent,
                **apply_kwargs,
            )
        finally:
            if isinstance(outcome, dict):
                outcome.pop("_target_turn", None)
            if isinstance(session, dict):
                session.pop("_target_turn", None)
        if not isinstance(items_gained_local, dict):
            items_gained_local = {}
        if user_id not in items_gained_local:
            items_gained_local[user_id] = []

        # ── Phase A: Post-turn gameplay hooks & read-heavy choice/merchant updates ──
        if isinstance(outcome, dict):
            try:
                from mechanics.world.events import handle_mid_rumor_npc_promotion, on_quest_or_bounty_completed
                _completed_qids = set()
                for _qu in (outcome.get("quest_updates") or []):
                    if isinstance(_qu, dict) and str(_qu.get("status") or "").strip().lower() == "completed" and _qu.get("quest_id"):
                        _qid = str(_qu["quest_id"])
                        _completed_qids.add(_qid)
                        on_quest_or_bounty_completed(
                            session_id,
                            _qid,
                            quest_type=str(_qu.get("quest_type") or "bounty"),
                            is_story_quest=bool(_qu.get("is_story_quest")),
                        )
                for _rn in (outcome.get("_quest_reward_notices") or []):
                    if isinstance(_rn, dict) and _rn.get("claimed") and _rn.get("quest_id"):
                        _qid = str(_rn["quest_id"])
                        if _qid not in _completed_qids:
                            _completed_qids.add(_qid)
                            on_quest_or_bounty_completed(
                                session_id,
                                _qid,
                                quest_type=str(_rn.get("quest_type") or "bounty"),
                                is_story_quest=bool(_rn.get("is_story_quest")),
                            )

                _fk_scen_key = str((session or {}).get("scenario") or "fantasy")
                _is_fk_scen = bool(
                    scenario_data.is_anomalous_incursions_scenario(_fk_scen_key)
                    or scenario_data.is_anomalous_high_school_scenario(_fk_scen_key)
                    or "urban_anomalies" in _fk_scen_key.lower()
                )
                for _ru in (outcome.get("relationship_updates") or []):
                    if isinstance(_ru, dict) and _ru.get("name"):
                        _trk = str(_ru.get("track") or "").strip().lower()
                        _new_sc = int(_ru.get("new_score") if _ru.get("new_score") is not None else (_ru.get("score") or 0))
                        if _trk in ("romantic", "romance", "lover", "spouse") or _new_sc >= 70:
                            handle_mid_rumor_npc_promotion(session_id, npc_name=str(_ru["name"]))
                        if _is_fk_scen and (_trk in ("romantic", "romance", "lover", "spouse", "friend") or _new_sc >= 30):
                            from mechanics.characters.rosters.folklore_roster import (
                                befriend_folklore_villager,
                                get_folklore_villager_spec,
                                shift_kitsune_form,
                            )
                            _fk_spec = get_folklore_villager_spec(
                                session_id,
                                str(_ru["name"]),
                                session=session,
                                persist_db=False,
                            )
                            if _fk_spec:
                                befriend_folklore_villager(
                                    session_id,
                                    str(_ru["name"]),
                                    turn_number=target_turn,
                                )
                                if (
                                    _new_sc >= 45
                                    and str(_fk_spec.get("folklore_village") or "") == "kitsune"
                                    and str(_fk_spec.get("race") or "") == "kitsune:myobu_fox"
                                ):
                                    shift_kitsune_form(
                                        session_id,
                                        str(_ru["name"]),
                                        "kitsune:humanoid",
                                        turn_number=target_turn,
                                        shift_reason="bond_affinity",
                                    )
            except Exception as _we_post_err:
                log.warning("World event post-turn hooks failed (non-fatal): %s", _we_post_err)

            # Campaign Epilogue Choice, Zero-Plot-Armor NPC Fallout, Combat & Partner-Verified Intimate Hooks
            try:
                game_engine.resolve_post_turn_dossier_hooks(
                    session_id,
                    session,
                    outcome,
                    actions,
                    user_id,
                )
            except Exception as _qd_post_err:
                log.warning("Quest dossier post-turn hooks failed (non-fatal): %s", _qd_post_err)

            if not _is_sim_turn_res and not _is_des_turn_res:
                _flush_deferred_dossier_discoveries(session_id, actions, target_turn)

            if not _is_sim_turn_res and not _is_des_turn_res and isinstance(outcome, dict) and session_id:
                _pre_soc_oc = outcome.get("_pre_turn_social") if isinstance(outcome.get("_pre_turn_social"), dict) else {}
                _oc_comp_map = _pre_soc_oc.get("staged_outcome_composure_deltas") if isinstance(_pre_soc_oc, dict) else None
                _oc_aff_map = _pre_soc_oc.get("staged_outcome_affinity_deltas") if isinstance(_pre_soc_oc, dict) else None
                _oc_actor_cids = (
                    _pre_soc_oc.get("staged_outcome_actor_cids")
                    if isinstance(_pre_soc_oc, dict) and isinstance(_pre_soc_oc.get("staged_outcome_actor_cids"), dict)
                    else {}
                )
                _oc_res_uow = outcome.get("_outcome_resolution")
                _oc_tier_uow = str(
                    _oc_res_uow.get("primary_tier")
                    if isinstance(_oc_res_uow, dict)
                    else (getattr(_oc_res_uow, "primary_tier", "") or "")
                ).strip()
                if isinstance(_oc_comp_map, dict) and _oc_comp_map:
                    from mechanics.social.conversation.pacing import apply_composure_delta

                    _oc_day_uow = max(1, int((session or {}).get("current_day") or 1))
                    _raw_min_uow = (session or {}).get("current_minute")
                    _oc_min_uow = int(480 if _raw_min_uow is None else _raw_min_uow)
                    _oc_scen_uow = str((session or {}).get("scenario") or "fantasy")
                    _lead_cid_uow = int(((party[0][0] if isinstance(party[0], (tuple, list)) else party[0]) or {}).get("id") or 0) if party else 0
                    _oc_party_names_low: set[str] = set()
                    _oc_party_canons: set[str] = set()
                    for _pm_oc in list((session or {}).get("party_npcs") or []) + list(db.get_session_party_npcs(session_id) or []):
                        if isinstance(_pm_oc, dict) and _pm_oc.get("name"):
                            _pm_nm = str(_pm_oc["name"]).strip()
                            _oc_party_names_low.add(_pm_nm.lower())
                            _oc_party_canons.add(db.canon_social_npc_id(_pm_nm))
                    _oc_scene_npcs_by_low: dict[str, dict] = {}
                    for _sn_oc in (
                        list((snapshot.get("pre_turn") or {}).get("npcs") or [])
                        + list((session or {}).get("current_npcs") or [])
                        + list(outcome.get("npcs_present") or [])
                    ):
                        if isinstance(_sn_oc, dict) and _sn_oc.get("name"):
                            _sn_low_oc = str(_sn_oc["name"]).strip().lower()
                            _prev_sn_oc = _oc_scene_npcs_by_low.get(_sn_low_oc)
                            if _prev_sn_oc is None:
                                _oc_scene_npcs_by_low[_sn_low_oc] = dict(_sn_oc)
                            else:
                                if _sn_oc.get("quest_protected"):
                                    _prev_sn_oc["quest_protected"] = True
                                if _sn_oc.get("is_quest_giver"):
                                    _prev_sn_oc["is_quest_giver"] = True
                    _oc_active_quests_blob = str(db.get_quests(session_id, status="active") or []).lower()
                    _oc_cur_loc_low = str(
                        outcome.get("location") or (session or {}).get("current_location") or ""
                    ).strip().lower()
                    _oc_wp_npc_lows: set[str] = set()
                    for _wp_oc in (db.get_all_session_active_waypoints(session_id) or []):
                        if not isinstance(_wp_oc, dict):
                            continue
                        _wp_npc_oc = str(_wp_oc.get("target_npc") or "").strip().lower()
                        _wp_loc_oc = str(_wp_oc.get("target_location") or _wp_oc.get("location") or "").strip().lower()
                        if _wp_npc_oc and (not _wp_loc_oc or _wp_loc_oc == _oc_cur_loc_low):
                            _oc_wp_npc_lows.add(_wp_npc_oc)
                    for _oc_npc, _oc_cd in _oc_comp_map.items():
                        if not _oc_npc or not int(_oc_cd or 0):
                            continue
                        _oc_npc_s = str(_oc_npc).strip()
                        _oc_npc_low = _oc_npc_s.lower()
                        _oc_npc_canon = db.canon_social_npc_id(_oc_npc_s)
                        _oc_scene_npc = _oc_scene_npcs_by_low.get(_oc_npc_low)
                        _oc_is_party = (_oc_npc_low in _oc_party_names_low) or (_oc_npc_canon in _oc_party_canons)
                        _oc_is_quest_stationed = bool(
                            (_oc_scene_npc or {}).get("quest_protected")
                            or (_oc_scene_npc or {}).get("is_quest_giver")
                            or (_oc_npc_low and _oc_npc_low in _oc_active_quests_blob)
                            or (_oc_npc_low in _oc_wp_npc_lows)
                        )
                        _existing_comp_row = db.get_npc_social_composure(session_id, _oc_npc_s, conn=uow_conn)
                        if isinstance(_existing_comp_row, dict) and _existing_comp_row:
                            apply_composure_delta(
                                session_id,
                                _oc_npc_s,
                                delta=int(_oc_cd),
                                current_day=_oc_day_uow,
                                current_minute=_oc_min_uow,
                                scenario=_oc_scen_uow,
                                outcome_tier=_oc_tier_uow,
                                is_quest_stationed_here=_oc_is_quest_stationed,
                                is_party_member=_oc_is_party,
                                turn_updated=int(target_turn),
                            )
                        else:
                            _oc_fb_cid = int(_oc_actor_cids.get(_oc_npc) or _lead_cid_uow or 0)
                            if _oc_fb_cid and db.get_contact(session_id, _oc_npc_s, _oc_fb_cid):
                                _raw_fb_aff = (
                                    _oc_res_uow.get("social_affinity_delta")
                                    if isinstance(_oc_res_uow, dict)
                                    else getattr(_oc_res_uow, "social_affinity_delta", 0)
                                ) if _oc_res_uow is not None else 0
                                _fb_aff_delta = int(_raw_fb_aff) if int(_raw_fb_aff or 0) < 0 else -1
                                db.upsert_contact(
                                    session_id=session_id,
                                    npc_id=_oc_npc_canon,
                                    name=_oc_npc_s,
                                    character_id=_oc_fb_cid,
                                    delta_score=_fb_aff_delta,
                                )
                if isinstance(_oc_aff_map, dict) and _oc_aff_map:
                    _lead_cid_aff = int(((party[0][0] if isinstance(party[0], (tuple, list)) else party[0]) or {}).get("id") or 0) if party else 0
                    for _oc_npc_a, _oc_ad in _oc_aff_map.items():
                        if not _oc_npc_a or not int(_oc_ad or 0):
                            continue
                        _oc_npc_as = str(_oc_npc_a).strip()
                        _oc_aff_cid = int(_oc_actor_cids.get(_oc_npc_a) or _lead_cid_aff or 0)
                        if _oc_aff_cid and db.get_contact(session_id, _oc_npc_as, _oc_aff_cid):
                            db.upsert_contact(
                                session_id=session_id,
                                npc_id=db.canon_social_npc_id(_oc_npc_as),
                                name=_oc_npc_as,
                                character_id=_oc_aff_cid,
                                delta_score=int(_oc_ad),
                            )

                _should_tick_sf_tc = bool(
                    _oc_res_uow.get("should_tick_threat_clock")
                    if isinstance(_oc_res_uow, dict)
                    else getattr(_oc_res_uow, "should_tick_threat_clock", False)
                ) if _oc_res_uow is not None else False
                if _should_tick_sf_tc:
                    from mechanics.narrative.quests.threat_clock import advance_threat_clock_by_segments

                    _sf_sq = db.get_minimal_story_quest(session_id, None, conn=uow_conn)
                    _sf_qid = str((_sf_sq or {}).get("quest_id") or "").strip()
                    if _sf_qid:
                        _sf_tc_res = advance_threat_clock_by_segments(
                            session_id,
                            _sf_qid,
                            delta=1,
                            reason="scene_friction",
                            turn_number=int(target_turn),
                            conn=uow_conn,
                        )
                        if isinstance(_sf_tc_res, dict) and _sf_tc_res.get("ticked"):
                            _prev_tc_tick = outcome.get("threat_clock_tick")
                            if not isinstance(_prev_tc_tick, dict) or not _prev_tc_tick.get("ticked"):
                                outcome["threat_clock_tick"] = _sf_tc_res
                            else:
                                _merged_tc_dirs = list(_prev_tc_tick.get("directives") or []) + list(_sf_tc_res.get("directives") or [])
                                outcome["threat_clock_tick"] = {**_sf_tc_res, "directives": _merged_tc_dirs}

            # Surface Threat Clock ticks & directives if time/sleep/scene_friction advanced during the turn
            _ticked_sources: list[dict[str, Any]] = []
            for _tc_cand in (
                (outcome.get("_sleep_info") or {}).get("threat_clock_tick"),
                (outcome.get("_time_info") or {}).get("threat_clock_tick"),
                outcome.get("threat_clock_tick"),
            ):
                if isinstance(_tc_cand, dict) and _tc_cand.get("ticked"):
                    _ticked_sources.append(_tc_cand)

            if _ticked_sources:
                _merged_tc_dirs: list[str] = []
                _seen_tc_dirs: set[str] = set()
                _merged_tc_notes: list[str] = []
                _seen_tc_notes: set[str] = set()
                for _tsrc in _ticked_sources:
                    for _d_raw in (_tsrc.get("directives") or ()):
                        _d_str = str(_d_raw or "")
                        if _d_str and _d_str not in _seen_tc_dirs:
                            _seen_tc_dirs.add(_d_str)
                            _merged_tc_dirs.append(_d_str)
                    for _n_raw in (_tsrc.get("notes") or ()):
                        _n_str = str(_n_raw or "")
                        if _n_str and _n_str not in _seen_tc_notes:
                            _seen_tc_notes.add(_n_str)
                            _merged_tc_notes.append(_n_str)
                _merged_tc_tick = dict(_ticked_sources[-1])
                _merged_tc_tick["directives"] = _merged_tc_dirs
                if _merged_tc_notes or "notes" in _merged_tc_tick:
                    _merged_tc_tick["notes"] = _merged_tc_notes
                outcome["threat_clock_tick"] = _merged_tc_tick
                if _merged_tc_dirs:
                    existing_qd = list(outcome.get("quest_directives") or [])
                    _existing_qd_set = set(existing_qd)
                    for _d_str in _merged_tc_dirs:
                        if _d_str not in _existing_qd_set:
                            existing_qd.append(_d_str)
                            _existing_qd_set.add(_d_str)
                    outcome["quest_directives"] = existing_qd

            turn_ctx.notices.sync_from_outcome(outcome)

        if (
            not _is_sim_turn_res
            and not _is_des_turn_res
            and session_id
            and scenario_data.is_student_academic_session(
                str((session or {}).get("scenario") or ""),
                origin_mode=str((session or {}).get("origin_mode") or ""),
            )
        ):
            _acad_pre_day = int(snapshot["pre_turn"].get("current_day") or 1)
            _acad_pre_min = int(480 if snapshot["pre_turn"].get("current_minute") is None else snapshot["pre_turn"].get("current_minute"))
            _acad_post_day, _acad_post_min, _ = db.get_session_time(session_id)
            _missed_res: dict | None = None
            if (_acad_post_day, _acad_post_min) > (_acad_pre_day, _acad_pre_min):
                try:
                    from mechanics.academics import attendance as _acad_att_res
                    _is_ext_turn_acad = (
                        isinstance(outcome, dict)
                        and str(
                            outcome.get("terminal_outcome")
                            or (outcome.get("combat_report") or {}).get("outcome")
                            or ""
                        ).strip().lower()
                        == "defeat_extracted"
                    )
                    if _is_ext_turn_acad:
                        # File pass-exempt medical excuse BEFORE missed-session detection so
                        # school-hours extraction isn't penalized as 'skipped' (-4.0/-6.0 pts).
                        _ext_lead_uid = int(user_id or 0)
                        if party:
                            _p0 = party[0][0] if isinstance(party[0], (tuple, list)) and party[0] else party[0]
                            if isinstance(_p0, dict) and _p0.get("user_id") is not None:
                                _ext_lead_uid = int(_p0["user_id"])
                        if _ext_lead_uid > 0:
                            _pre_ext_day_acad = int(outcome.get("_combat_pre_ext_day") or _acad_pre_day)
                            _pre_ext_min_raw = outcome.get("_combat_pre_ext_minute")
                            _pre_ext_min_acad = int(
                                _pre_ext_min_raw if _pre_ext_min_raw is not None else _acad_pre_min
                            )
                            _acad_att_res.file_medical_excuse_for_extraction(
                                session_id,
                                _ext_lead_uid,
                                current_day=_pre_ext_day_acad,
                                current_minute=_pre_ext_min_acad,
                                turn_number=target_turn,
                                session=session,
                                persist_db=True,
                            )
                    _acad_in_combat = bool(
                        game_engine.get_active_enemies(outcome if isinstance(outcome, dict) else session)
                        or game_engine.get_active_enemies(session)
                    )
                    # Only exempt exam actors once the exam resolver succeeded and resolved the slot;
                    # attend_class transitions its own slot away from 'pending', so failed attempts
                    # and secondary slots crossed by multi-slot/multi-day jumps remain detectable.
                    _acad_skip_keys = {
                        f"player:{int(_aa.get('user_id') or user_id)}"
                        for _aa in (actions or ())
                        if isinstance(_aa, dict)
                        and str(_aa.get("intent") or "").strip().lower() == "take_term_exam"
                        and isinstance(_aa.get("_academic_resolved"), dict)
                        and bool(_aa["_academic_resolved"].get("ok"))
                        and bool(_aa["_academic_resolved"].get("exam_slot_resolved"))
                    }
                    _missed_res = _acad_att_res.detect_and_apply_missed_sessions(
                        session_id,
                        _acad_pre_day,
                        _acad_pre_min,
                        _acad_post_day,
                        _acad_post_min,
                        turn_number=target_turn,
                        in_combat=_acad_in_combat,
                        skip_actor_keys=_acad_skip_keys or None,
                    )
                    if isinstance(outcome, dict) and isinstance(_missed_res, dict) and _missed_res.get("notices"):
                        outcome["_academic_missed_notices"] = list(_missed_res["notices"])
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _acad_miss_err:
                    log.warning("detect_and_apply_missed_sessions failed (non-fatal): %s", _acad_miss_err)

            _acad_should_epilogue = any(
                isinstance(_aa, dict)
                and isinstance(_aa.get("_academic_resolved"), dict)
                and bool(_aa["_academic_resolved"].get("ok"))
                and bool(_aa["_academic_resolved"].get("trigger_epilogue"))
                for _aa in (actions or ())
            ) or any(
                isinstance(_fe, dict) and bool(_fe.get("trigger_epilogue"))
                for _fe in ((_missed_res or {}).get("finalized_exams") or ())
            )
            if _acad_should_epilogue:
                try:
                    from game_engine.quests.quest_lifecycle import trigger_graduation_or_promotion_epilogue
                    _acad_ep_res = trigger_graduation_or_promotion_epilogue(session_id, turn_number=target_turn)
                    if isinstance(outcome, dict) and isinstance(_acad_ep_res, dict):
                        outcome["_academic_epilogue"] = _acad_ep_res
                    if isinstance(session, dict) and isinstance(_acad_ep_res, dict):
                        if "epilogue_ready" in _acad_ep_res:
                            session["epilogue_ready"] = bool(_acad_ep_res["epilogue_ready"])
                        if "permanent_school_break" in _acad_ep_res:
                            session["permanent_school_break"] = bool(_acad_ep_res["permanent_school_break"])
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _acad_ep_err:
                    log.warning("trigger_graduation_or_promotion_epilogue failed (non-fatal): %s", _acad_ep_err)

        # Re-tag quest choices now that arrival/skill_check waypoint progression has unlocked next stages
        from mechanics.characters.physical_state import is_erotic_intimate_contact as _ts_is_erotic
        _ts_phys = (
            (outcome.get("_physical_state") if isinstance(outcome, dict) else None)
            or turn_ctx.world_stage.physical_state
            or {}
        )
        _ts_ic_str = str(_ts_phys.get("intimate_contact", "") if isinstance(_ts_phys, dict) else "")
        _ts_in_intimate = _ts_is_erotic(_ts_ic_str) or ("aftercare" in _ts_ic_str.lower())
        if (
            isinstance(outcome, dict)
            and (
                outcome.get("_waypoint_notices")
                or outcome.get("_quests_advanced_this_turn")
                or turn_ctx.world_stage.just_advanced_quest_ids
            )
            and not _ts_in_intimate
            and not (game_engine.get_active_enemies(session) or game_engine.get_active_enemies(outcome))
        ):
            try:
                from game_engine import prune_completed_stage_choices
                from mechanics.world.waypoints import tag_and_enrich_quest_choices
                lead_char = party[0][0] if party and party[0] else None
                raw_c = prune_completed_stage_choices(
                    list(outcome.get("next_choices") or outcome.get("choices") or []),
                    outcome.get("_waypoint_notices") or [],
                )

                eff_loc = outcome.get("location") or session.get("current_location", "")
                if outcome.get("dialogue_partners") is not None:
                    eff_dp = outcome.get("dialogue_partners")
                elif "dialogue_partner" in outcome:
                    eff_dp = outcome.get("dialogue_partner")
                else:
                    eff_dp = ...
                eff_npcs = outcome.get("npcs_present")
                if eff_dp is ...:
                    dp_raw = session.get("dialogue_partners")
                    if isinstance(dp_raw, list) and dp_raw:
                        eff_dp_list = [str(p).strip() for p in dp_raw if str(p).strip()]
                    elif session.get("dialogue_partner"):
                        eff_dp_list = [str(session["dialogue_partner"]).strip()]
                    else:
                        eff_dp_list = []
                elif isinstance(eff_dp, list):
                    eff_dp_list = [str(p).strip() for p in eff_dp if str(p).strip()]
                elif isinstance(eff_dp, str) and eff_dp.strip():
                    eff_dp_list = [eff_dp.strip()]
                else:
                    eff_dp_list = []

                adv_qids_for_enrich = (
                    outcome.get("_quests_advanced_this_turn")
                    or turn_ctx.world_stage.just_advanced_quest_ids
                    or None
                )
                enriched_c = tag_and_enrich_quest_choices(
                    raw_c,
                    session_id,
                    eff_loc,
                    scen_key=session.get("scenario", "fantasy"),
                    char=lead_char,
                    dialogue_partner=eff_dp,
                    current_npcs=eff_npcs,
                    just_advanced_quest_ids=adv_qids_for_enrich,
                )

                enriched_c = prune_completed_stage_choices(enriched_c, outcome.get("_waypoint_notices") or [])
                if enriched_c:
                    if eff_dp_list:
                        from mechanics.social.conversation.conversation_choices import (
                            enforce_conversation_choice_bands,
                            pin_dialogue_exit_last,
                        )
                        sess_post = {
                            **session,
                            "current_location": eff_loc,
                            "dialogue_partners": eff_dp_list,
                            "dialogue_partner": eff_dp_list[0],
                        }
                        final_c = enforce_conversation_choice_bands(
                            enriched_c,
                            sess_post,
                            eff_dp_list,
                            party=party,
                            current_npcs=eff_npcs,
                        )
                        final_c = pin_dialogue_exit_last(
                            final_c,
                            eff_dp_list,
                        )
                    else:
                        from game_engine.choices_cleaner.ordering import _scale_open_exploration_choices
                        deduped_post: list[dict] = []
                        seen_post_lbls: set[str] = set()
                        for ec in enriched_c:
                            if not isinstance(ec, dict):
                                continue
                            lbl_k = str(ec.get("label") or "").strip().lower()
                            if not lbl_k or lbl_k in seen_post_lbls:
                                continue
                            seen_post_lbls.add(lbl_k)
                            deduped_post.append(ec)
                        final_c = _scale_open_exploration_choices(
                            deduped_post, eff_npcs, session=session
                        )
                    final_c = game_engine.order_choices_canonically(
                        final_c,
                        in_dialogue=bool(eff_dp_list),
                    )
                    outcome["next_choices"] = final_c
                    outcome["choices"] = final_c
            except Exception as e:
                log.warning("tag_and_enrich_quest_choices post-update failed (non-fatal): %s", e)

        # Apply merchant encounter state deterministically (clears stale availability when omitted)
        if isinstance(outcome, dict):
            try:
                apply_merchant_encounter_result(session_id, outcome.get("merchant_encounter"))
            except Exception as e:
                log.warning("apply_merchant_encounter_result failed (non-fatal): %s", e)

        # ── Phase B: Remaining READS before finalization writes ──
        _prewarm_next_ch_to_save: Optional[int] = None
        if isinstance(outcome, dict):
            cur_ch = int(db.get_session_chapter(session_id) or 1)
            last_pw_ch = (
                turn_ctx.world_stage.last_prewarmed_chapter
                if turn_ctx.world_stage.last_prewarmed_chapter is not None
                else session.get("_last_prewarmed_chapter")
            )
            selected_pw = _select_chapter_prewarm_args(session_id, cur_ch, session, last_pw_ch)
            if selected_pw is not None:
                _pw_target_ch = selected_pw[1]
                session["_last_prewarmed_chapter"] = _pw_target_ch
                turn_ctx.world_stage.last_prewarmed_chapter = _pw_target_ch
                _prewarm_next_ch_to_save = _pw_target_ch
                prewarm_args = selected_pw

        _uc_scen_low = str((session or {}).get("scenario") or "").strip().lower()
        _needs_fresh_uc = (
            scenario_data.is_anomalous_incursions_scenario(_uc_scen_low)
            or (isinstance(outcome, dict) and bool(
                outcome.get("_combat_log")
                or outcome.get("_enemy_attack_notice")
                or outcome.get("_staged_time_op")
                or outcome.get("_staged_domain_vitals")
                or outcome.get("_party_defeated_notice")
                or outcome.get("_intimacy_vitals_applied")
                or outcome.get("_vitals_ledger")
                or outcome.get("_combat_vitals_authoritative")
                or outcome.get("fulfilled_commitments")
            ))
            or any(
                isinstance(_act_uc, dict)
                and str(_act_uc.get("intent") or "").strip().lower() == "party_recruit"
                for _act_uc in (actions or ())
            )
        )
        uid_char_cache: Dict[Any, Any] = {}
        _fresh_pre_vitals_chars: Dict[int, Dict[str, Any]] = {}
        if not _needs_fresh_uc:
            for _pm_uc in (party or ()):
                _pc_uc = _pm_uc[0] if isinstance(_pm_uc, (tuple, list)) and _pm_uc else _pm_uc
                if isinstance(_pc_uc, dict) and _pc_uc.get("user_id") is not None and _pc_uc.get("id"):
                    uid_char_cache[int(_pc_uc["user_id"])] = dict(_pc_uc)
        if _needs_fresh_uc or user_id not in uid_char_cache:
            uid_char_cache = {
                int(c["user_id"]): c
                for c in (db.get_session_characters(session_id) or [])
                if isinstance(c, dict) and c.get("user_id") is not None
            }
            _fresh_pre_vitals_chars = {k: dict(v) for k, v in uid_char_cache.items()}
            for _dw_kind_m, _dw_payload_m in deferred_tail_writes_local:
                if _dw_kind_m == "vitals_status":
                    _m_u, _m_effs, _m_s, _m_c = _dw_payload_m
                    if _m_u is not None and int(_m_u) in uid_char_cache:
                        uid_char_cache[int(_m_u)]["status_effects"] = list(_m_effs)
                elif _dw_kind_m == "vitals_hp_mp":
                    _m_u, _m_hpd, _m_mpd, _m_gd, _m_thd, _m_s, _m_c, _m_pre = _dw_payload_m
                    if _m_u is not None and int(_m_u) in uid_char_cache and isinstance(uid_char_cache[int(_m_u)], dict):
                        _uc_row = uid_char_cache[int(_m_u)]
                        for _m_p_entry in (party or ()):
                            _m_pc = _m_p_entry[0] if isinstance(_m_p_entry, (tuple, list)) and _m_p_entry else _m_p_entry
                            if isinstance(_m_pc, dict) and _m_pc.get("user_id") is not None and int(_m_pc["user_id"]) == int(_m_u):
                                for _vk_m in ("hp", "mp", "temp_hp", "gold"):
                                    if _vk_m in _m_pc:
                                        _uc_row[_vk_m] = _m_pc[_vk_m]
                                break
        if user_id not in uid_char_cache:
            uid_char_cache[user_id] = db.get_character(user_id, session_id=session_id)
        for _xp_a in actions:
            uid = _xp_a.get("user_id") or (_xp_a.get("char") or {}).get("user_id", user_id)
            if uid not in uid_char_cache:
                uid_char_cache[uid] = db.get_character(uid, session_id=session_id)
        char_row_main = uid_char_cache.get(user_id)
        wp_payload = _build_wp_payload(session_id)
        f_sess = db.get_session(session_id)

        from db.characters.contracts import _load_raw_session_contracts, _load_raw_session_grudges
        from mechanics.characters.physical_state.garments_db import (
            _load_raw_actor_garments,
            _load_raw_actor_physical_states,
        )

        _pre_contracts = _load_raw_session_contracts(session_id, conn=uow_conn)
        _pre_grudges = _load_raw_session_grudges(session_id, conn=uow_conn)
        _pre_phys_states = _load_raw_actor_physical_states(session_id, conn=uow_conn)
        _pre_phys_garments = _load_raw_actor_garments(session_id, conn=uow_conn)
        _, _pre_room_meta_json = db.uow_cache_get(("session_physical_state_json", int(session_id)), conn=uow_conn)
        _hit_pre_ex, _pre_extra_raw = db.uow_cache_get(("session_extra_dict", int(session_id)), conn=uow_conn)
        _pre_extra_dict: Optional[Dict[str, Any]] = (
            db.uow_fast_copy(_pre_extra_raw)
            if (_hit_pre_ex and isinstance(_pre_extra_raw, dict))
            else None
        )

        # ── Phase C: Finalization WRITES (all reads already completed above) ──
        _merged_sess_kwargs: Dict[str, Any] = {}
        _merged_sess_extra: Dict[str, Any] = {}

        # 0) Deferred read-needing callables (stage blocking / schedule relocation / contact & item ops) run FIRST
        #    while Phase B's UoW cache is still warm. Pure session.extra patches are coalesced for set_turn_snapshot.
        for _pw_fn in (post_deferred_writes or ()):
            _ex_patch = getattr(_pw_fn, "_session_extra_patch", None)
            if (
                isinstance(_ex_patch, tuple)
                and len(_ex_patch) == 2
                and int(_ex_patch[0]) == int(session_id)
                and isinstance(_ex_patch[1], dict)
            ):
                _merged_sess_extra.update(_ex_patch[1])
                if isinstance(f_sess, dict):
                    for _pek, _pev in _ex_patch[1].items():
                        if _pev is None:
                            f_sess.pop(_pek, None)
                        else:
                            f_sess[_pek] = _pev
            else:
                _pw_fn()

        for _dw_kind_c, _dw_payload_c in deferred_tail_writes_local:
            if _dw_kind_c == "callable" and callable(_dw_payload_c):
                _dw_payload_c()

        # 1) Deferred vitals status, HP/MP updates, and regen (zero-SELECT paths via preloaded char / character_id)
        _coalesced_vitals_status: Dict[Tuple[int, Optional[int]], Any] = {}
        for _dw_kind_vs, _dw_payload_vs in deferred_tail_writes_local:
            if _dw_kind_vs == "vitals_status":
                _vs_u0, _vs_e0, _vs_s0, _vs_c0 = _dw_payload_vs
                _vs_cid_key = int(_vs_c0) if _vs_c0 is not None else None
                _coalesced_vitals_status[(int(_vs_u0 or 0), _vs_cid_key)] = (
                    _vs_u0,
                    _vs_e0,
                    _vs_s0,
                    _vs_c0,
                )
        for _vs_uid, _vs_effs, _vs_sid, _vs_cid in _coalesced_vitals_status.values():
            db.set_status_effects(_vs_uid, _vs_effs, session_id=_vs_sid, character_id=_vs_cid)

        _ledger_authoritative = isinstance(outcome, dict) and bool(
            outcome.get("_combat_vitals_authoritative")
            or outcome.get("_combat_vitals_committed")
            or isinstance(outcome.get("_vitals_ledger"), dict)
        )
        _hp_delta_accepts_char = _callable_accepts_kwarg(db.apply_hp_mp_delta, "char")
        for _dw_kind, _dw_payload in deferred_tail_writes_local:
            if _dw_kind == "vitals_hp_mp":
                _vh_uid, _vh_hp, _vh_mp, _vh_gold, _vh_thp, _vh_sid, _vh_cid, _vh_pre_char = _dw_payload
                if _ledger_authoritative:
                    _vh_hp = 0
                    _vh_mp = 0
                    _vh_thp = 0
                    if not _vh_gold:
                        continue
                _vh_kwargs: Dict[str, Any] = {"character_id": _vh_cid, "session_id": _vh_sid}
                _vh_base = (
                    _fresh_pre_vitals_chars.get(int(_vh_uid), _vh_pre_char)
                    if _vh_uid is not None
                    else _vh_pre_char
                )
                if _hp_delta_accepts_char and _vh_base is not None:
                    _vh_kwargs["char"] = _vh_base
                _vh_res = db.apply_hp_mp_delta(
                    _vh_uid,
                    _vh_hp,
                    _vh_mp,
                    _vh_gold,
                    _vh_thp,
                    **_vh_kwargs,
                )
                if (
                    isinstance(_vh_res, dict)
                    and _vh_uid is not None
                    and int(_vh_uid) in uid_char_cache
                    and isinstance(uid_char_cache[int(_vh_uid)], dict)
                ):
                    _res_sync_keys = ("gold",) if _ledger_authoritative else ("hp", "mp", "temp_hp", "gold")
                    for _vk in _res_sync_keys:
                        if _vk in _vh_res:
                            uid_char_cache[int(_vh_uid)][_vk] = _vh_res[_vk]

        _commit_vitals_ledger_if_authoritative(session_id, outcome, uid_char_cache, party=party)

        _regen_accepts_char = _callable_accepts_kwarg(db.apply_turn_regen, "char")
        if not (
            isinstance(outcome, dict)
            and (outcome.get("_combat_vitals_committed") or outcome.get("_combat_vitals_authoritative"))
        ):
            for _dw_kind, _dw_payload in deferred_tail_writes_local:
                if _dw_kind == "regen":
                    for _rg_uid, _rg_sid, _rg_cid in _dw_payload:
                        _rg_kwargs: Dict[str, Any] = {}
                        if _rg_sid is not None or _rg_cid is not None:
                            _rg_kwargs["session_id"] = _rg_sid
                            _rg_kwargs["character_id"] = _rg_cid
                        if _regen_accepts_char and _rg_uid is not None and int(_rg_uid) in uid_char_cache:
                            _rg_kwargs["char"] = uid_char_cache[int(_rg_uid)]
                        _rg_res = db.apply_turn_regen(_rg_uid, **_rg_kwargs)
                        if isinstance(_rg_res, dict) and _rg_uid is not None and int(_rg_uid) in uid_char_cache and isinstance(uid_char_cache[int(_rg_uid)], dict):
                            for _rk in ("hp", "mp", "temp_hp", "gold"):
                                if _rk in _rg_res:
                                    uid_char_cache[int(_rg_uid)][_rk] = _rg_res[_rk]

        # 2) Remaining deferred apply_outcome tail writes (zero-SELECT physical state / timestamp / coalesced session fields)
        _phys_tables_changed = False
        _ps_room_meta_json: Optional[str] = (
            _pre_room_meta_json if isinstance(_pre_room_meta_json, str) else None
        )
        _ups_accepts_pre = _callable_accepts_kwarg(db.update_session_physical_state, "preloaded_actors")
        for _dw_kind, _dw_payload in deferred_tail_writes_local:
            if _dw_kind == "physical_state":
                _ps_sid, _ps_dict = _dw_payload
                if _ups_accepts_pre:
                    _phys_tables_changed = bool(
                        db.update_session_physical_state(
                            _ps_sid,
                            _ps_dict,
                            preloaded_actors=_pre_phys_states,
                            preloaded_garments=_pre_phys_garments,
                        )
                    )
                else:
                    _phys_tables_changed = bool(db.update_session_physical_state(_ps_sid, _ps_dict))
                if isinstance(_ps_dict, dict):
                    _ps_room_meta_json = json.dumps({k: v for k, v in _ps_dict.items() if k != "actors"})
                if isinstance(f_sess, dict):
                    f_sess["physical_state"] = _ps_dict
            elif _dw_kind == "in_person_ts":
                _ts_sid, _ts_npcs = _dw_payload
                for _ts_npc in _ts_npcs:
                    db.update_contact_in_person_timestamp(_ts_sid, _ts_npc)
            elif _dw_kind == "sess_updates":
                _su_sid, _su_kwargs = _dw_payload
                if int(_su_sid) == int(session_id) and isinstance(_su_kwargs, dict):
                    for _su_k, _su_v in _su_kwargs.items():
                        if _su_k == "extra" and isinstance(_su_v, dict):
                            _merged_sess_extra.update(_su_v)
                        else:
                            _merged_sess_kwargs[_su_k] = _su_v
                else:
                    try:
                        with db.savepoint(uow_conn, "sp_apply_sess_updates"):
                            db.update_session(_su_sid, **_su_kwargs)
                    except Exception as _ne_e:
                        log.warning("Failed committing nearby_enemies / player_resonance_pips: %s", _ne_e)
                if isinstance(f_sess, dict):
                    for _su_k, _su_v in _su_kwargs.items():
                        if _su_k == "extra" and isinstance(_su_v, dict):
                            for _ek, _ev in _su_v.items():
                                if _ev is None:
                                    f_sess.pop(_ek, None)
                                else:
                                    f_sess[_ek] = _ev
                        else:
                            f_sess[_su_k] = _su_v

        if isinstance(outcome, dict) and isinstance(outcome.get("_combat_wear_events"), list) and outcome["_combat_wear_events"]:
            from mechanics.characters.physical_state import upsert_actor_physical_state as _upsert_combat_wear
            _persisted_any_wear = False
            for _w_ev_res in outcome["_combat_wear_events"]:
                if isinstance(_w_ev_res, dict) and _w_ev_res.get("actor"):
                    _w_garms = (
                        dict(_w_ev_res["garments"])
                        if isinstance(_w_ev_res.get("garments"), dict) and _w_ev_res["garments"]
                        else None
                    )
                    _upsert_combat_wear(
                        session_id,
                        str(_w_ev_res["actor"]),
                        {"composure": str(_w_ev_res.get("composure") or "disheveled"), "actor_type": "player"},
                        garments=_w_garms,
                        conn=uow_conn,
                    )
                    _persisted_any_wear = True
            if _persisted_any_wear:
                _phys_tables_changed = True
                outcome["_combat_wear_persisted"] = True

        try:
            _sps_kwargs: Dict[str, Any] = {}
            if not _phys_tables_changed and _callable_accepts_kwarg(
                db.snapshot_session_physical_state_for_turn, "preloaded_states"
            ):
                _sps_kwargs["preloaded_states"] = _pre_phys_states
                _sps_kwargs["preloaded_garments"] = _pre_phys_garments
            if _ps_room_meta_json is not None and _callable_accepts_kwarg(
                db.snapshot_session_physical_state_for_turn, "preloaded_room_meta_json"
            ):
                _sps_kwargs["preloaded_room_meta_json"] = _ps_room_meta_json
            db.snapshot_session_physical_state_for_turn(session_id, target_turn, **_sps_kwargs)
            db.snapshot_session_social_state_for_turn(session_id, target_turn)
            db.snapshot_session_shops_for_turn(session_id, target_turn)
            _scs_kwargs: Dict[str, Any] = {"overwrite": True}
            if _callable_accepts_kwarg(db.save_contract_turn_snapshot, "preloaded_contracts"):
                _scs_kwargs["preloaded_contracts"] = _pre_contracts
                _scs_kwargs["preloaded_grudges"] = _pre_grudges
            db.save_contract_turn_snapshot(session_id, target_turn, **_scs_kwargs)
        except Exception as _ps_post_err:
            log.warning("Post-turn physical/social snapshot failed (non-fatal): %s", _ps_post_err)

        xp_l_gained = 0
        lvls_l_gained: List[int] = []
        xp_by_u: Dict[Any, int] = {}
        levels_by_u: Dict[Any, List[int]] = {}
        _main_xp_calls = 0
        _main_xp_total = 0

        deduction_xp_bonus = int(outcome.get("_deduction_xp_bonus") or 0) if isinstance(outcome, dict) else 0
        if not _is_sim_exit_res and not _is_des_exit_res:
            for a in actions:
                uid = a.get("user_id") or (a.get("char") or {}).get("user_id", user_id)
                char_for_xp = uid_char_cache.get(uid)
                if not char_for_xp:
                    continue

                check_a = a.get("check")
                if isinstance(check_a, dict):
                    check_tier = check_a.get("tier", "fail")
                elif hasattr(check_a, "tier"):
                    check_tier = check_a.tier
                else:
                    check_tier = a.get("tier", "fail")
                base_xp = XP_REWARDS.get(check_tier, 0)

                bonus_xp = deduction_xp_bonus
                auth_xp_map = (outcome.get("_auth_combat_xp") if isinstance(outcome, dict) else None) or {}
                if isinstance(auth_xp_map, dict):
                    bonus_xp += max(0, int(auth_xp_map.get(char_for_xp["name"].lower(), 0) or 0))

                total_xp = base_xp + bonus_xp
                _xp_kwargs: Dict[str, Any] = {"session_id": session_id, "character_id": char_for_xp.get("id")}
                if _callable_accepts_kwarg(db.add_xp, "char"):
                    _xp_kwargs["char"] = char_for_xp
                lvls = db.add_xp(uid, total_xp, **_xp_kwargs)
                xp_by_u[uid] = total_xp
                levels_by_u[uid] = list(lvls or [])

                if uid == user_id:
                    _main_xp_calls += 1
                    _main_xp_total += total_xp
                    xp_l_gained = total_xp
                    lvls_l_gained = list(lvls or [])

        def _refresh_post_exit_room_choices(target_sess: Any) -> None:
            if not isinstance(outcome, dict):
                return
            from mechanics.combat.simulation_room import COMBAT_SIM_INTENT, COMBAT_SIM_SUB_INTENTS
            from mechanics.intimacy.desire_room import DESIRE_ROOM_INTENT, DESIRE_ROOM_SUB_INTENTS

            def _keep_real_choice(ch: Any) -> bool:
                if not isinstance(ch, dict):
                    return False
                ch_int = str(ch.get("intent") or "").strip().lower()
                ch_sub = str(ch.get("sub_intent") or "").strip().lower()
                return not (
                    ch.get("is_combat_sim_choice")
                    or ch.get("is_desire_room_choice")
                    or ch_int in (COMBAT_SIM_INTENT, DESIRE_ROOM_INTENT)
                    or ch_sub in COMBAT_SIM_SUB_INTENTS
                    or ch_sub in DESIRE_ROOM_SUB_INTENTS
                )

            raw_exit_c = outcome.get("next_choices") if outcome.get("next_choices") is not None else outcome.get("choices")
            filtered_c = [ch for ch in (raw_exit_c or []) if _keep_real_choice(ch)]
            if filtered_c:
                outcome["choices"] = filtered_c
                outcome["next_choices"] = list(filtered_c)
                outcome.pop("_hybrid_choices_built", None)
                return

            eff_sess = target_sess if isinstance(target_sess, dict) else session
            restored_c = [
                ch for ch in ((eff_sess or {}).get("choices") or []) if _keep_real_choice(ch)
            ]
            if not restored_c and hasattr(game_engine, "build_hybrid_turn_choices"):
                try:
                    rebuilt = game_engine.build_hybrid_turn_choices(
                        [],
                        session=eff_sess,
                        party=party,
                        result=outcome,
                    )
                    restored_c = [ch for ch in (rebuilt or []) if _keep_real_choice(ch)]
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _exit_rb_err:
                    log.debug("Post-exit choice rebuild failed (non-fatal): %s", _exit_rb_err)
            outcome["choices"] = restored_c
            outcome["next_choices"] = list(restored_c)
            if restored_c:
                outcome["_hybrid_choices_built"] = True
            else:
                outcome.pop("_hybrid_choices_built", None)

        if _is_sim_exit_res and _is_in_sim_res(session):
            _exit_sim_out = _exit_sim_room_res(session_id, conn=uow_conn)
            _reloaded_after_sim = db.get_session(session_id)
            if isinstance(_reloaded_after_sim, dict):
                f_sess = _reloaded_after_sim
                if isinstance(session, dict):
                    session["current_node_id"] = _reloaded_after_sim.get("current_node_id", "")
                    session["current_location"] = _reloaded_after_sim.get("current_location", "")
                    session["in_combat_sim"] = False
                    if isinstance(session.get("extra"), dict):
                        session["extra"]["in_combat_sim"] = False
                        session["extra"]["combat_sim_entered_turn"] = None
            if isinstance(outcome, dict):
                outcome["location"] = _exit_sim_out.get("origin_location") or ""
                outcome["current_node_id"] = _exit_sim_out.get("origin_node_id") or ""
                outcome["focal_point"] = (f_sess or {}).get("focal_point") or ""
                outcome["nearby_enemies"] = []
                outcome["npcs_present"] = copy.deepcopy((f_sess or {}).get("current_npcs") or [])
                outcome["dialogue_partners"] = (f_sess or {}).get("dialogue_partner")
                outcome["dialogue_partner"] = (f_sess or {}).get("dialogue_partner")
                outcome["combat_threat_ledger"] = {}
                outcome["combat_boss_telegraph"] = {}
                _refresh_post_exit_room_choices(f_sess)
            for _drop_k in (
                "nearby_enemies",
                "current_npcs",
                "dialogue_partner",
                "current_node_id",
                "location",
                "focal_point",
                "party_npcs",
                "merchant",
            ):
                _merged_sess_kwargs.pop(_drop_k, None)
            _merged_sess_extra["in_combat_sim"] = False
            _merged_sess_extra["combat_sim_entered_turn"] = None
            n_char = db.get_character(user_id, session_id=session_id)
            xp_l_gained = 0
            lvls_l_gained = []
            xp_by_u = {}
            levels_by_u = {}
        elif _is_des_exit_res and _is_in_desire_res(session):
            _exit_des_out = _exit_desire_room_res(session_id, conn=uow_conn)
            _reloaded_after_des = db.get_session(session_id)
            if isinstance(_reloaded_after_des, dict):
                f_sess = _reloaded_after_des
                if isinstance(session, dict):
                    session["current_node_id"] = _reloaded_after_des.get("current_node_id", "")
                    session["current_location"] = _reloaded_after_des.get("current_location", "")
                    session["current_day"] = _reloaded_after_des.get("current_day", session.get("current_day", 1))
                    session["current_minute"] = _reloaded_after_des.get("current_minute", session.get("current_minute", 480))
                    session["scene_image_url"] = _reloaded_after_des.get("scene_image_url")
                    session["in_desire_room"] = False
                    session["desire_room_state"] = None
                    if isinstance(session.get("extra"), dict):
                        session["extra"]["in_desire_room"] = False
                        session["extra"]["desire_room_entered_turn"] = None
                        session["extra"]["desire_room_state"] = None
            if isinstance(outcome, dict):
                outcome["location"] = _exit_des_out.get("origin_location") or ""
                outcome["current_node_id"] = _exit_des_out.get("origin_node_id") or ""
                outcome["focal_point"] = (f_sess or {}).get("focal_point") or ""
                outcome["nearby_enemies"] = []
                outcome["npcs_present"] = copy.deepcopy((f_sess or {}).get("current_npcs") or [])
                outcome["dialogue_partners"] = (f_sess or {}).get("dialogue_partners") or []
                outcome["dialogue_partner"] = (f_sess or {}).get("dialogue_partner")
                outcome["_skip_auto_scene_image"] = True
                _refresh_post_exit_room_choices(f_sess)
            for _drop_k in (
                "nearby_enemies",
                "current_npcs",
                "dialogue_partner",
                "current_node_id",
                "location",
                "current_location",
                "focal_point",
                "party_npcs",
                "merchant",
                "current_day",
                "current_minute",
                "consecutive_days_awake",
                "scene_image_url",
                "calendar_state_json",
            ):
                _merged_sess_kwargs.pop(_drop_k, None)
            _merged_sess_extra["in_desire_room"] = False
            _merged_sess_extra["desire_room_entered_turn"] = None
            _merged_sess_extra["desire_room_state"] = None
            _merged_sess_extra["dialogue_partners"] = (f_sess or {}).get("dialogue_partners")
            n_char = db.get_character(user_id, session_id=session_id)
            xp_l_gained = 0
            lvls_l_gained = []
            xp_by_u = {}
            levels_by_u = {}
        elif (
            isinstance(char_row_main, dict)
            and _main_xp_calls <= 1
            and getattr(db.add_xp, "__module__", "") == "db.characters.characters_repo"
        ):
            n_char = dict(char_row_main)
            if _main_xp_total > 0 and int(n_char.get("level") or 1) < MAX_LEVEL:
                _sc_xp = round(_main_xp_total * xp_multiplier(n_char["int_"]))
                if _sc_xp > 0:
                    _nc_xp = int(n_char.get("xp") or 0) + _sc_xp
                    _nc_lvl = int(n_char.get("level") or 1)
                    _nc_old_lvl = _nc_lvl
                    _nc_pend = int(n_char.get("pending_stat_points") or 0)
                    _nc_need = xp_needed_for_level(_nc_lvl)
                    while _nc_xp >= _nc_need and _nc_lvl < MAX_LEVEL:
                        _nc_xp -= _nc_need
                        _nc_lvl += 1
                        _nc_pend += 1
                        _nc_need = xp_needed_for_level(_nc_lvl)
                    if _nc_lvl >= MAX_LEVEL:
                        _nc_xp = 0
                    n_char["xp"] = _nc_xp
                    n_char["level"] = _nc_lvl
                    n_char["pending_stat_points"] = _nc_pend
                    if _nc_lvl > _nc_old_lvl:
                        _nc_base_stats = n_char.get("_base_stats") or {}
                        _nc_end = max(1, int(_nc_base_stats.get("END", n_char.get("end_", 1)) or 1))
                        _nc_int = max(1, int(_nc_base_stats.get("INT", n_char.get("int_", 1)) or 1))
                        _nc_old_max_hp = int(
                            n_char.get("_base_max_hp")
                            if n_char.get("_base_max_hp") is not None
                            else (n_char.get("max_hp") or derive_hp(_nc_end, _nc_old_lvl))
                        )
                        _nc_new_max_hp = derive_hp(_nc_end, _nc_lvl)
                        _nc_hp_gain = max(0, _nc_new_max_hp - _nc_old_max_hp)
                        _nc_pact_lock = float(n_char.get("pact_max_hp_lock_pct") or 0.0)
                        _nc_eff_cap_hp = (
                            max(10, int(round(_nc_new_max_hp * (1.0 - max(0.0, min(0.75, _nc_pact_lock))))))
                            if _nc_pact_lock > 0.0
                            else _nc_new_max_hp
                        )
                        _nc_old_max_mp = int(
                            n_char.get("_base_max_mp")
                            if n_char.get("_base_max_mp") is not None
                            else (n_char.get("max_mp") if n_char.get("max_mp") is not None else derive_mp(_nc_end, _nc_int, _nc_old_lvl))
                        )
                        _nc_new_max_mp = derive_mp(_nc_end, _nc_int, _nc_lvl)
                        _nc_mp_gain = max(0, _nc_new_max_mp - _nc_old_max_mp)
                        n_char["max_hp"] = _nc_eff_cap_hp
                        n_char["max_mp"] = _nc_new_max_mp
                        n_char["hp"] = min(_nc_eff_cap_hp, max(0, int(n_char.get("hp") or 0) + _nc_hp_gain))
                        n_char["mp"] = max(
                            0,
                            min(
                                _nc_new_max_mp,
                                int(n_char.get("mp") if n_char.get("mp") is not None else _nc_old_max_mp) + _nc_mp_gain,
                            ),
                        )
                        if "_base_max_hp" in n_char:
                            n_char["_base_max_hp"] = _nc_new_max_hp
                        if "_base_max_mp" in n_char:
                            n_char["_base_max_mp"] = _nc_new_max_mp
        else:
            n_char = db.get_character(user_id, session_id=session_id)

        _pending_birthday_gifts = (
            outcome.pop("_pending_birthday_gifts", None)
            if isinstance(outcome, dict)
            else None
        )
        _festival_memory_signals = (
            outcome.pop("_festival_memory_turn_signals", None)
            if isinstance(outcome, dict)
            else None
        )

        db_meta_cal = db.get_session_meta(session_id) or {}
        if isinstance(db_meta_cal.get("calendar_state"), dict):
            base_cal_state = dict(db_meta_cal["calendar_state"])
        elif isinstance(f_sess, dict) and isinstance(f_sess.get("calendar_state"), dict):
            base_cal_state = dict(f_sess["calendar_state"])
        elif isinstance(session, dict) and isinstance(session.get("calendar_state"), dict):
            base_cal_state = dict(session["calendar_state"])
        else:
            base_cal_state = {}

        cal_state_changed = False
        _committed_bday_gift_ids: list[int] = []
        if (
            isinstance(_pending_birthday_gifts, list)
            and _pending_birthday_gifts
            and not _is_sim_turn_res
            and not _is_des_turn_res
            and not _is_des_exit_res
        ):
            try:
                from mechanics.world.calendar import prune_player_birthday_awarded

                with db.savepoint(uow_conn, "sp_birthday_gift_dropby"):
                    for pg in _pending_birthday_gifts:
                        if not isinstance(pg, dict):
                            continue
                        pg_uid = int(pg.get("user_id") or 0)
                        pg_cid = int(pg.get("character_id") or 0)
                        pg_key = str(pg.get("award_key") or "").strip()
                        pg_yr = max(1, int(pg.get("year") or 1))
                        pg_day = max(1, int(pg.get("total_day") or 1))
                        pg_gift = pg.get("gift") if isinstance(pg.get("gift"), dict) else None
                        if pg_uid <= 0 or not pg_key or not pg_gift:
                            continue
                        awarded_now = prune_player_birthday_awarded(
                            base_cal_state.get("player_birthday_awarded"),
                            pg_yr,
                        )
                        if pg_key in awarded_now:
                            continue
                        added_gid = db.add_item(
                            pg_uid,
                            str(pg_gift.get("name") or "Birthday Keepsake"),
                            item_type=str(pg_gift.get("item_type") or "Consumable"),
                            effect=str(pg_gift.get("effect") or ""),
                            slot_cost=int(pg_gift.get("slot_cost") or 1),
                            character_id=(pg_cid if pg_cid > 0 else None),
                            session_id=session_id,
                        )
                        if added_gid:
                            items_gained_local.setdefault(pg_uid, []).append(str(pg_gift.get("name") or "Birthday Keepsake"))
                            _committed_bday_gift_ids.append(int(added_gid))
                            awarded_now[pg_key] = pg_day
                            base_cal_state["player_birthday_awarded"] = awarded_now
                            cal_state_changed = True
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _bg_err:
                log.debug("Safe-zone birthday gift commit skipped: %s", _bg_err)

        # Build history entry
        outcome_only_nar = str(outcome.get("outcome_narrative") or "").strip()
        next_only_nar = str(outcome.get("next_narrative") or outcome.get("narrative") or "").strip()
        outcome_nar = outcome_only_nar or next_only_nar
        next_scene_title = str(outcome.get("scene_title") or session.get("scene_title") or "").strip()
        check = action.get("check")
        tier_label = check.tier_label if hasattr(check, "tier_label") else action.get("tier", "action")
        label = action.get("label", "Action")

        char_name = char_row_main["name"] if char_row_main else "Hero"

        witnesses = [char_name]
        npcs_present = outcome.get("npcs_present") or []
        for npc in npcs_present:
            n_name = game_engine._get_npc_name(npc)
            if n_name and n_name.lower() != "none" and n_name not in witnesses:
                witnesses.append(n_name)

        level_up_summary: Optional[Dict[str, Any]] = None
        if lvls_l_gained and isinstance(n_char, dict):
            _lu_ref = char_row_main if isinstance(char_row_main, dict) else n_char
            _lu_from = (
                int(char_row_main.get("level") or max(1, lvls_l_gained[0] - 1))
                if isinstance(char_row_main, dict)
                else max(1, lvls_l_gained[0] - 1)
            )
            _lu_to = int(n_char.get("level") or lvls_l_gained[-1])
            _lu_base_stats = _lu_ref.get("_base_stats") or {}
            _lu_end = max(1, int(_lu_base_stats.get("END", _lu_ref.get("end_", 1)) or 1))
            _lu_int = max(1, int(_lu_base_stats.get("INT", _lu_ref.get("int_", 1)) or 1))
            _lu_old_max_hp = int(
                _lu_ref.get("_base_max_hp")
                if _lu_ref.get("_base_max_hp") is not None
                else (_lu_ref.get("max_hp") or derive_hp(_lu_end, _lu_from))
            )
            _lu_new_max_hp = derive_hp(_lu_end, _lu_to)
            _lu_old_max_mp = int(
                _lu_ref.get("_base_max_mp")
                if _lu_ref.get("_base_max_mp") is not None
                else (_lu_ref.get("max_mp") if _lu_ref.get("max_mp") is not None else derive_mp(_lu_end, _lu_int, _lu_from))
            )
            _lu_new_max_mp = derive_mp(_lu_end, _lu_int, _lu_to)
            _lu_is_nc = is_non_combat_scenario(str((f_sess or session or {}).get("scenario") or ""))
            _lu_before_bps = {
                str(bp.get("id") or "")
                for bp in evaluate_attribute_passives(_lu_ref, _lu_ref.get("_base_stats") or _lu_ref, is_non_combat=_lu_is_nc).get("active_breakpoints", [])
            }
            _lu_after_all = evaluate_attribute_passives(n_char, n_char.get("_base_stats") or n_char, is_non_combat=_lu_is_nc).get("active_breakpoints", [])
            _lu_unlocked_bps = [dict(bp) for bp in _lu_after_all if str(bp.get("id") or "") not in _lu_before_bps]
            level_up_summary = {
                "from_level": _lu_from,
                "to_level": _lu_to,
                "hp_gain": max(0, _lu_new_max_hp - _lu_old_max_hp),
                "mp_gain": max(0, _lu_new_max_mp - _lu_old_max_mp),
                "points_gained": max(0, _lu_to - _lu_from),
                "unlocked_breakpoints": _lu_unlocked_bps,
                "apex_newly_eligible": bool(_lu_from < APEX_MIN_LEVEL <= _lu_to),
            }
            if isinstance(outcome, dict):
                outcome["level_up_summary"] = level_up_summary

        history_entry = {
            "type": "action",
            "turn_number": target_turn,
            "character_name": char_name,
            "label": label,
            "tier": check.tier if hasattr(check, "tier") else action.get("tier", "action"),
            "tier_label": tier_label,
            "stat": action.get("stat"),
            "roll": check.roll if hasattr(check, "roll") else action.get("roll"),
            "chance": check.chance if hasattr(check, "chance") else action.get("rate"),
            "requirement": action.get("requirement"),
            "success": check.succeeded if hasattr(check, "succeeded") else action.get("success", False),
            "narrative": outcome_nar,
            "outcome_narrative": outcome_only_nar,
            "next_narrative": next_only_nar,
            "scene_title": next_scene_title,
            "location": outcome.get("location") or session.get("current_location") or "",
            "items_gained": items_gained_local.get(user_id, []),
            "xp_gained": xp_l_gained,
            "levels_gained": lvls_l_gained,
            **({"level_up_summary": level_up_summary} if level_up_summary is not None else {}),
            "mp_spent": action.get("mp_spent", 0),
            "character_outcomes": outcome.get("character_outcomes") or [],
            "relationship_updates": outcome.get("relationship_updates") or [],
            "social_feedback_pills": list(outcome.get("social_feedback_pills") or []),
            "active_dialogue_mood": outcome.get("active_dialogue_mood"),
            "faction_updates": outcome.get("faction_updates") or [],
            "quest_updates": outcome.get("quest_updates") or [],
            "witnessed_by": witnesses,
            "is_fallback": bool(outcome.get("_is_fallback_narrative") or outcome.get("is_fallback")),
            **({"scene_notices": list(outcome["scene_notices"])} if isinstance(outcome.get("scene_notices"), list) and outcome["scene_notices"] else {}),
            **({"story_feed_banners": list(outcome["_story_feed_banners"])} if isinstance(outcome.get("_story_feed_banners"), list) and outcome["_story_feed_banners"] else {}),
            **({"is_combat_sim": True} if _is_sim_turn_res else {}),
            **({"is_desire_room": True} if _is_des_turn_res else {}),
        }
        raw_bd = action.get("check_breakdown")
        if isinstance(raw_bd, dict):
            bd_copy = copy.deepcopy(raw_bd)
            history_entry["check_breakdown"] = bd_copy
            history_entry["check"] = {
                "chance": history_entry["chance"],
                "roll": history_entry["roll"],
                "tier": history_entry["tier"],
                "tier_label": history_entry["tier_label"],
                "succeeded": history_entry["success"],
                "requirement": history_entry["requirement"],
                "breakdown": copy.deepcopy(bd_copy),
            }
        combat_log = outcome.get("combat_log") or outcome.get("_combat_log")
        if combat_log:
            history_entry["combat_log"] = combat_log
        combat_report = outcome.get("combat_report") if isinstance(outcome.get("combat_report"), dict) else None
        if combat_report is not None:
            _rep_outcome = str(combat_report.get("outcome") or "").strip()
            if _rep_outcome and _rep_outcome != "ongoing" and not outcome.get("_combat_ended_event_persisted"):
                try:
                    from mechanics.combat.bridge import emit_combat_event
                    from mechanics.narrative.scene.events import CombatEndedEvent

                    _ev_report = dict(combat_report)
                    _ev_report["mode"] = "combat_contextual"
                    _dead_ev = list(outcome.get("_dead_enemies") or ())
                    if not _dead_ev:
                        _dead_ev = [
                            {"name": e.get("name")}
                            for e in (combat_report.get("enemies") or ())
                            if isinstance(e, dict) and e.get("status") == "defeated" and e.get("name")
                        ]
                    if _dead_ev:
                        _ev_report.setdefault("defeated_enemies", _dead_ev)
                        _ev_report.setdefault("killed_enemies", _dead_ev)
                    _ev_report["b17_already_neutralized"] = bool(outcome.get("_b17_neutralized"))
                    _ev_report["evidence_already_extracted"] = bool(outcome.get("_pocket_evidence_extracted"))
                    if outcome.get("_combat_max_noise_level"):
                        _ev_report["_combat_max_noise_level"] = int(outcome["_combat_max_noise_level"])
                    if isinstance(outcome.get("_combat_stealth_state"), dict):
                        _ev_report["_combat_stealth_state"] = dict(outcome["_combat_stealth_state"])
                    if isinstance(outcome.get("_combat_wear_events"), list) and outcome["_combat_wear_events"]:
                        _ev_report["_combat_wear_events"] = [dict(ev) for ev in outcome["_combat_wear_events"] if isinstance(ev, dict)]
                        if outcome.get("_combat_wear_persisted"):
                            _ev_report["_combat_wear_persisted"] = True
                    for _pc_key in (
                        "_combat_enemies_snapshot",
                        "_combat_non_lethal_ko",
                        "_combat_was_provoked",
                        "_combat_is_self_defense",
                        "_combat_is_face_concealed",
                        "_combat_pre_ext_day",
                        "_combat_pre_ext_minute",
                        "_combat_origin_location",
                    ):
                        if _pc_key in outcome and outcome[_pc_key] is not None:
                            _ev_report[_pc_key] = outcome[_pc_key]
                    if isinstance(combat_report.get("extraction"), dict):
                        _ext_copy = dict(combat_report["extraction"])
                        _ext_copy["medical_excuse_filed"] = False
                        _ext_copy["threat_clock_delta"] = 0
                        _ev_report["extraction"] = _ext_copy
                    if isinstance(_ev_report.get("world_impacts"), list):
                        _preview_hook3_prefixes = (
                            "witness_",
                            "peerpulse_",
                            "threat_clock_up_",
                            "threat_clock_down_",
                            "medical_excuse_",
                        )
                        _ev_report["world_impacts"] = [
                            _wi
                            for _wi in _ev_report["world_impacts"]
                            if not (
                                isinstance(_wi, dict)
                                and _wi.get("source") == "world_bridge"
                                and any(str(_wi.get("id") or "").startswith(_p) for _p in _preview_hook3_prefixes)
                            )
                        ]
                    _ev_report.setdefault(
                        "current_location",
                        str(
                            (combat_report.get("extraction") or {}).get("from_location")
                            or (combat_report.get("retreat") or {}).get("from_location")
                            or outcome.get("location")
                            or session.get("current_location")
                            or ""
                        ),
                    )
                    _dead_ev_names_low = {
                        str((de.get("name") if isinstance(de, dict) else de) or "").strip().lower()
                        for de in _dead_ev
                        if str((de.get("name") if isinstance(de, dict) else de) or "").strip()
                    }
                    _raw_witness_npcs = outcome.get("npcs_present")
                    if _raw_witness_npcs is None:
                        _raw_witness_npcs = session.get("current_npcs")
                    _surviving_witnesses = [
                        npc
                        for npc in (_raw_witness_npcs or ())
                        if isinstance(npc, dict)
                        and str(npc.get("name") or "").strip().lower() not in _dead_ev_names_low
                        and not npc.get("is_summon")
                    ]
                    _battle_node_id = str(
                        outcome.get("_combat_origin_node_id")
                        or (snapshot.get("pre_turn") or {}).get("current_node_id")
                        or session.get("current_node_id")
                        or outcome.get("current_node_id")
                        or ""
                    )
                    _party_uids_ev = [
                        int((p_e[0] if isinstance(p_e, (tuple, list)) and p_e else p_e)["user_id"])
                        for p_e in (party or ())
                        if isinstance((p_e[0] if isinstance(p_e, (tuple, list)) and p_e else p_e), dict)
                        and (p_e[0] if isinstance(p_e, (tuple, list)) and p_e else p_e).get("user_id") is not None
                    ]
                    emit_combat_event(
                        CombatEndedEvent(
                            session_id=int(session_id),
                            turn=int(target_turn),
                            outcome=_rep_outcome,
                            combat_report=_ev_report,
                            location_node_id=_battle_node_id,
                            party_uids=_party_uids_ev,
                            surviving_witnesses=_surviving_witnesses,
                            persist_db=True,
                        )
                    )
                    if isinstance(_ev_report.get("world_impacts"), list):
                        combat_report["world_impacts"] = list(_ev_report["world_impacts"])
                    if isinstance(_ev_report.get("extraction"), dict) and isinstance(combat_report.get("extraction"), dict):
                        combat_report["extraction"]["medical_excuse_filed"] = bool(
                            _ev_report["extraction"].get("medical_excuse_filed")
                        )
                        combat_report["extraction"]["threat_clock_delta"] = int(
                            _ev_report["extraction"].get("threat_clock_delta") or 0
                        )
                    if _ev_report.get("evidence_recovered"):
                        _rew_mut = combat_report.setdefault("rewards", {})
                        if isinstance(_rew_mut, dict):
                            _clues_mut = list(_rew_mut.get("clues_recovered") or ())
                            _seen_clue_low = {
                                str(c.get("title") or "").strip().lower()
                                for c in _clues_mut
                                if isinstance(c, dict) and str(c.get("title") or "").strip()
                            }
                            for _ev_cl in _ev_report["evidence_recovered"]:
                                if isinstance(_ev_cl, dict) and _ev_cl.get("title"):
                                    _ct = str(_ev_cl["title"]).strip()
                                    if _ct.lower() not in _seen_clue_low:
                                        _seen_clue_low.add(_ct.lower())
                                        _clues_mut.append({"title": _ct})
                            _rew_mut["clues_recovered"] = _clues_mut
                    outcome["_combat_ended_event_persisted"] = True
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _ce_err:
                    log.warning("CombatEndedEvent persistence failed for session %s: %s", session_id, _ce_err)
            history_entry["combat_report"] = copy.deepcopy(combat_report)
        if outcome.get("_enemy_attack_notice"):
            history_entry["enemy_attack_notice"] = outcome["_enemy_attack_notice"]
        if outcome.get("intimate_update"):
            history_entry["intimate_update"] = outcome["intimate_update"]
        if outcome.get("_refractory_recovered_notice"):
            history_entry["_refractory_recovered_notice"] = outcome["_refractory_recovered_notice"]
        if outcome.get("threat_clock_tick"):
            history_entry["threat_clock_tick"] = outcome["threat_clock_tick"]

        has_dialogue = bool(outcome.get("dialogue_partners") or outcome.get("dialogue_partner"))
        dyn_limit = 6 if has_dialogue else 4
        built_hist = game_engine.push_history(raw_hist_pre, history_entry, limit=dyn_limit)
        _epoch_to_save = outcome.pop("_prompt_epoch", None) if isinstance(outcome, dict) else None
        _beat_inputs_to_save = outcome.pop("_beat_inputs", None) if isinstance(outcome, dict) else None
        _outcome_directive_to_save = str(outcome.pop("_outcome_directive", "") or "").strip() if isinstance(outcome, dict) else ""
        _choice_focus_directive_to_save = str(outcome.pop("_choice_focus_directive", "") or "").strip() if isinstance(outcome, dict) else ""
        _outcome_inputs_to_save = outcome.pop("_outcome_inputs", None) if isinstance(outcome, dict) else None
        _outcome_res_to_save = outcome.pop("_outcome_resolution", None) if isinstance(outcome, dict) else None
        _is_retry_turn_sf = bool(
            (isinstance(session, dict) and (session.get("_is_retry") or session.get("is_retry")))
            or (isinstance(outcome, dict) and (outcome.get("_is_retry") or outcome.get("is_retry")))
            or (
                _outcome_res_to_save.get("is_retry")
                if isinstance(_outcome_res_to_save, dict)
                else getattr(_outcome_res_to_save, "is_retry", False)
            )
        )
        _scene_friction_to_save: Optional[Dict[str, Any]] = None
        if not _is_retry_turn_sf:
            if _outcome_res_to_save is not None:
                _nfs_obj = (
                    _outcome_res_to_save.get("next_friction_state")
                    if isinstance(_outcome_res_to_save, dict)
                    else getattr(_outcome_res_to_save, "next_friction_state", None)
                )
                if _nfs_obj is not None:
                    if isinstance(_nfs_obj, dict):
                        _scene_friction_to_save = {
                            "location_key": str(_nfs_obj.get("location_key") or ""),
                            "count": int(_nfs_obj.get("count") or 0),
                            "last_trigger_turn": int(_nfs_obj.get("last_trigger_turn") or 0),
                            "threat_clock_ticked_locations": [
                                str(x) for x in (_nfs_obj.get("threat_clock_ticked_locations") or ())
                            ],
                        }
                    else:
                        _scene_friction_to_save = {
                            "location_key": str(getattr(_nfs_obj, "location_key", "") or ""),
                            "count": int(getattr(_nfs_obj, "count", 0) or 0),
                            "last_trigger_turn": int(getattr(_nfs_obj, "last_trigger_turn", 0) or 0),
                            "threat_clock_ticked_locations": [
                                str(x) for x in (getattr(_nfs_obj, "threat_clock_ticked_locations", ()) or ())
                            ],
                        }
            elif isinstance(session, dict) and isinstance(session.get("scene_friction"), dict):
                _sf_sess_cur = session["scene_friction"]
                _scene_friction_to_save = {
                    "location_key": str(_sf_sess_cur.get("location_key") or ""),
                    "count": int(_sf_sess_cur.get("count") or 0),
                    "last_trigger_turn": int(_sf_sess_cur.get("last_trigger_turn") or 0),
                    "threat_clock_ticked_locations": [
                        str(x) for x in (_sf_sess_cur.get("threat_clock_ticked_locations") or ())
                    ],
                }
        _pending_cal_obs = outcome.pop("_pending_calendar_last_observed", None) if isinstance(outcome, dict) else None
        _pending_toast_raw = outcome.pop("_pending_season_arrival_toast", None) if isinstance(outcome, dict) else None
        _pending_disc_omens = outcome.pop("_pending_discovered_omens", None) if isinstance(outcome, dict) else None
        _is_silent_p2 = bool(outcome.pop("_is_silent_phase2_seed", False)) if isinstance(outcome, dict) else False
        _cal_transition_cue_snap = (
            str(outcome.pop("_calendar_transition_cue", "") or "").strip()
            if isinstance(outcome, dict)
            else ""
        )
        _season_toast_holder[0] = dict(_pending_toast_raw) if isinstance(_pending_toast_raw, dict) else None

        if isinstance(f_sess, dict):
            f_sess["history"] = built_hist
            f_sess["turn_count"] = target_turn
            f_sess["world_pulse"] = wp_payload
            if combat_report is not None:
                f_sess["latest_combat_report"] = copy.deepcopy(combat_report)
            if isinstance(_epoch_to_save, dict):
                f_sess["prompt_epoch"] = _epoch_to_save
            if isinstance(_scene_friction_to_save, dict):
                f_sess["scene_friction"] = copy.deepcopy(_scene_friction_to_save)
            if isinstance(session, dict) and isinstance(_scene_friction_to_save, dict):
                session["scene_friction"] = copy.deepcopy(_scene_friction_to_save)
            if _prewarm_next_ch_to_save is not None:
                f_sess["_last_prewarmed_chapter"] = _prewarm_next_ch_to_save

        snapshot["status"] = "completed"
        snapshot["applied"] = {
            "character_outcomes": outcome.get("character_outcomes", []),
            "items_gained": items_gained_local,
            "xp_gained": dict(xp_by_u),
            "location": outcome.get("location", ""),
            "current_node_id": outcome.get("current_node_id") or (f_sess or {}).get("current_node_id", ""),
            "focal_point": (
                outcome["focal_point"]
                if "focal_point" in outcome and outcome["focal_point"] is not None
                else (f_sess or {}).get("focal_point", "")
            ),
            "npcs_present": (
                outcome.get("npcs_present")
                if outcome.get("npcs_present") is not None
                else list((f_sess or {}).get("current_npcs") or [])
            ),
            "nearby_enemies": (
                outcome.get("nearby_enemies")
                if outcome.get("nearby_enemies") is not None
                else list((f_sess or {}).get("nearby_enemies") or [])
            ),
            "deceased_characters": outcome.get("deceased_characters", []),
            "dead_enemies": outcome.get("dead_enemies", []),
            "time_info": outcome.get("_time_info", {}),
            "sleep_info": outcome.get("_sleep_info"),
            "calendar_transition_cue": _cal_transition_cue_snap,
            "season_arrival_toast": dict(_season_toast_holder[0]) if isinstance(_season_toast_holder[0], dict) else None,
            "quest_updates": outcome.get("quest_updates", []),
            "relationship_updates": outcome.get("relationship_updates", []),
            "social_feedback_pills": list(outcome.get("social_feedback_pills") or []),
            "active_dialogue_mood": outcome.get("active_dialogue_mood"),
            "dialogue_partner": (
                outcome.get("dialogue_partner")
                if "dialogue_partner" in outcome
                else (f_sess or {}).get("dialogue_partner")
            ),
            "dialogue_partners": outcome.get("dialogue_partners", []),
            "cast_state": outcome.get("_staged_cast_state") or (f_sess or {}).get("cast_state"),
            "intimate_update": outcome.get("intimate_update"),
            "_physical_state": outcome.get("_physical_state"),
            "_refractory_recovered_notice": outcome.get("_refractory_recovered_notice"),
            "event_pity_counter": float((f_sess or {}).get("event_pity_counter") or 0.0),
            "rumor_pity_counter": float((f_sess or {}).get("rumor_pity_counter") or 0.0),
            "minor_event_pity_counter": float((f_sess or {}).get("minor_event_pity_counter") or 0.0),
            "beat_inputs": dict(_beat_inputs_to_save) if isinstance(_beat_inputs_to_save, dict) else {},
            "outcome_directive": _outcome_directive_to_save,
            "choice_focus_directive": _choice_focus_directive_to_save,
            "outcome_inputs": dict(_outcome_inputs_to_save) if isinstance(_outcome_inputs_to_save, dict) else {},
            "scene_friction": (
                copy.deepcopy(_scene_friction_to_save)
                if isinstance(_scene_friction_to_save, dict)
                else copy.deepcopy((f_sess or session or {}).get("scene_friction") or {})
            ),
        }
        if outcome.get("_chapter_bridge_directive"):
            snapshot["chapter_bridge_directive"] = outcome["_chapter_bridge_directive"]
        if isinstance(f_sess, dict):
            f_sess["last_turn_snapshot"] = snapshot

        final_extra: Dict[str, Any] = {}
        if _committed_bday_gift_ids:
            _prev_bg_rows = (
                _merged_sess_extra.get("_birthday_gift_turn_rows")
                or (_pre_extra_dict.get("_birthday_gift_turn_rows") if isinstance(_pre_extra_dict, dict) else None)
                or (db_meta_cal.get("_birthday_gift_turn_rows") if isinstance(db_meta_cal, dict) else None)
                or []
            )
            _bg_rows = [dict(r) for r in _prev_bg_rows if isinstance(r, dict)]
            _bg_rows.append({"turn": int(target_turn), "item_ids": _committed_bday_gift_ids})
            final_extra["_birthday_gift_turn_rows"] = _bg_rows[-30:]
        if isinstance(_epoch_to_save, dict):
            final_extra["prompt_epoch"] = _epoch_to_save
        if isinstance(_scene_friction_to_save, dict):
            final_extra["scene_friction"] = copy.deepcopy(_scene_friction_to_save)
        if combat_report is not None:
            final_extra["latest_combat_report"] = copy.deepcopy(combat_report)
        if _prewarm_next_ch_to_save is not None:
            final_extra["_last_prewarmed_chapter"] = _prewarm_next_ch_to_save
        final_sess_fields: Dict[str, Any] = dict(_merged_sess_kwargs)
        final_sess_fields["history_json"] = json.dumps(built_hist, default=str)
        final_sess_fields["turn_count"] = target_turn

        from mechanics.phone import scenario_has_smartphone as _cal_has_phone

        _has_phone_cal = _cal_has_phone(str((f_sess or session or {}).get("scenario") or ""))
        pre_append_omens = [
            str(x).strip()
            for x in (base_cal_state.get("discovered_omens") or ())
            if str(x).strip()
        ]
        if isinstance(_pending_cal_obs, dict) and _pending_cal_obs:
            base_cal_state["last_observed"] = dict(_pending_cal_obs)
            cal_state_changed = True
        if _pending_disc_omens:
            existing_omens = list(pre_append_omens)
            seen_omens = set(existing_omens)
            for omen_id in _pending_disc_omens:
                clean_oid = str(omen_id or "").strip()
                if clean_oid and clean_oid not in seen_omens:
                    existing_omens.append(clean_oid)
                    seen_omens.add(clean_oid)
                    cal_state_changed = True
            base_cal_state["discovered_omens"] = existing_omens

        if (
            isinstance(_festival_memory_signals, dict)
            and not _is_sim_turn_res
            and not _is_des_turn_res
            and not _is_des_exit_res
        ):
            try:
                from mechanics.system.calendar_context import capture_session_festival_memories

                mem_sess = dict(db_meta_cal) if isinstance(db_meta_cal, dict) else {}
                if isinstance(f_sess, dict):
                    for _mk, _mv in f_sess.items():
                        if _mk != "calendar_state":
                            mem_sess[_mk] = _mv
                mem_sess["id"] = session_id
                mem_sess["calendar_state"] = dict(base_cal_state)
                next_mem_cal, mem_mutated = capture_session_festival_memories(
                    session_id,
                    mem_sess,
                    base_cal_state,
                    interacted_npcs=_festival_memory_signals.get("interacted_npcs") or (),
                    party_companions=_festival_memory_signals.get("party_companions") or (),
                    gifted_npcs=_festival_memory_signals.get("gifted_npcs") or (),
                    commitment_npcs=_festival_memory_signals.get("commitment_npcs") or (),
                    present_npcs=_festival_memory_signals.get("present_npcs") or (),
                    completed_bounties=_festival_memory_signals.get("completed_bounties") or (),
                    location=str(_festival_memory_signals.get("location") or ""),
                )
                if mem_mutated and isinstance(next_mem_cal, dict):
                    base_cal_state = next_mem_cal
                    cal_state_changed = True
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _fmem_err:
                log.debug("Festival memory capture skipped in finalize_core: %s", _fmem_err)

        if _has_phone_cal and not _is_sim_turn_res and not _is_des_turn_res:
            try:
                from mechanics.phone.festival_reactivity import dispatch_festival_phone_reactivity

                sess_for_phone = dict(db_meta_cal) if isinstance(db_meta_cal, dict) else {}
                if isinstance(session, dict):
                    for _pk, _pv in session.items():
                        if _pk != "calendar_state":
                            sess_for_phone[_pk] = _pv
                if isinstance(f_sess, dict):
                    for _pk, _pv in f_sess.items():
                        if _pk != "calendar_state":
                            sess_for_phone[_pk] = _pv
                sess_for_phone["id"] = session_id
                phone_cal_state = dict(base_cal_state)
                if _pending_disc_omens:
                    phone_cal_state["discovered_omens"] = list(pre_append_omens)
                sess_for_phone["calendar_state"] = dict(phone_cal_state)
                phone_res = dispatch_festival_phone_reactivity(
                    session_id,
                    sess_for_phone,
                    cal_state=phone_cal_state,
                    is_silent_seed=_is_silent_p2,
                    persist_calendar_state=False,
                    turn_number=target_turn,
                )
                if phone_res.get("sent_festival_phone"):
                    base_cal_state["sent_festival_phone"] = dict(phone_res["sent_festival_phone"])
                if phone_res.get("player_birthday_awarded"):
                    merged_bday_aw = dict(base_cal_state.get("player_birthday_awarded") or {})
                    merged_bday_aw.update(dict(phone_res["player_birthday_awarded"]))
                    base_cal_state["player_birthday_awarded"] = merged_bday_aw
                if (
                    phone_res.get("feed_posted")
                    or phone_res.get("dm_sent")
                    or phone_res.get("player_birthday_dm_sent")
                ):
                    cal_state_changed = True
                    _fp_gids = [int(x) for x in (phone_res.get("gossip_row_ids") or ()) if int(x or 0) > 0]
                    _fp_mids = [int(x) for x in (phone_res.get("message_row_ids") or ()) if int(x or 0) > 0]
                    if _fp_gids or _fp_mids:
                        _live_meta_fp = db.get_session_meta(session_id) or {}
                        _fp_rows: List[Dict[str, Any]] = []
                        _seen_fp_keys: set[Any] = set()
                        for _fp_src in (
                            _pre_extra_dict.get("_festival_phone_turn_rows") if isinstance(_pre_extra_dict, dict) else None,
                            db_meta_cal.get("_festival_phone_turn_rows") if isinstance(db_meta_cal, dict) else None,
                            _merged_sess_extra.get("_festival_phone_turn_rows"),
                            _live_meta_fp.get("_festival_phone_turn_rows") if isinstance(_live_meta_fp, dict) else None,
                            [{"turn": int(target_turn), "gossip_ids": _fp_gids, "message_ids": _fp_mids}],
                        ):
                            if not isinstance(_fp_src, (list, tuple)):
                                continue
                            for _r in _fp_src:
                                if not isinstance(_r, dict):
                                    continue
                                try:
                                    _rk_turn = int(_r.get("turn") or 0)
                                    _rk_g = tuple(int(x) for x in (_r.get("gossip_ids") or ()) if int(x or 0) > 0)
                                    _rk_m = tuple(int(x) for x in (_r.get("message_ids") or ()) if int(x or 0) > 0)
                                except (TypeError, ValueError):
                                    continue
                                _rk = (_rk_turn, _rk_g, _rk_m)
                                if _rk in _seen_fp_keys:
                                    continue
                                _seen_fp_keys.add(_rk)
                                _fp_rows.append(dict(_r))
                        final_extra["_festival_phone_turn_rows"] = _fp_rows[-30:]
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _fph_err:
                log.debug("Festival phone reactivity skipped in finalize_core: %s", _fph_err)

        if cal_state_changed and not _is_des_exit_res:
            final_sess_fields["calendar_state"] = base_cal_state
            if isinstance(f_sess, dict):
                f_sess["calendar_state"] = dict(base_cal_state)
            if isinstance(session, dict):
                session["calendar_state"] = dict(base_cal_state)
        if isinstance(outcome, dict) and outcome.get("_combat_acoustic_dirty") and isinstance(outcome.get("_combat_stealth_state"), dict):
            final_sess_fields["stealth_state"] = copy.deepcopy(outcome["_combat_stealth_state"])
            if isinstance(f_sess, dict):
                f_sess["stealth_state"] = copy.deepcopy(outcome["_combat_stealth_state"])
            if isinstance(session, dict):
                session["stealth_state"] = copy.deepcopy(outcome["_combat_stealth_state"])
        if isinstance(outcome, dict) and "_next_combat_round" in outcome:
            final_extra["combat_round"] = outcome["_next_combat_round"]
        combined_final_extra = {**_merged_sess_extra, **final_extra}
        if combined_final_extra:
            final_sess_fields["extra"] = combined_final_extra
        if _callable_accepts_kwarg(db.set_turn_snapshot, "extra_fields"):
            _sts_kwargs: Dict[str, Any] = {"extra_fields": final_sess_fields}
            if _pre_extra_dict is not None and _callable_accepts_kwarg(db.set_turn_snapshot, "preloaded_extra"):
                _sts_kwargs["preloaded_extra"] = _pre_extra_dict
            _snap_ret = db.set_turn_snapshot(session_id, snapshot, **_sts_kwargs)
        else:
            db.update_session(session_id, **final_sess_fields)
            _snap_ret = db.set_turn_snapshot(session_id, snapshot)
        _post_snap_extra = _snap_ret if isinstance(_snap_ret, dict) else None

        try:
            db.prune_session_turn_snapshots(uow_conn, session_id)
        except Exception as _prune_err:
            log.warning("Turn snapshot prune failed for session %s: %s", session_id, _prune_err)

        try:
            db.save_turn_outcome_log(session_id, target_turn, history_entry)
        except Exception as _outcome_log_err:
            log.warning("save_turn_outcome_log failed for session %s turn %s: %s", session_id, target_turn, _outcome_log_err)

        committed_scene_local: Optional[Tuple[str, str, List[Dict[str, Any]], bool, List[Any], Any]] = None
        _fin_scene_fn = _get_turn_service()._finalize_and_save_scene
        _fin_is_default = (
            _fin_scene_fn is _finalize_and_save_scene
            or getattr(_fin_scene_fn, "__wrapped__", None) is _finalize_and_save_scene
            or getattr(_fin_scene_fn, "__func__", None) is _finalize_and_save_scene
        )
        if (
            isinstance(outcome, dict)
            and not outcome.get("_is_fallback_narrative")
            and _fin_is_default
        ):
            _lead_for_scene_in_uow = (
                dict(n_char)
                if n_char
                else (dict(party[0][0]) if party and party[0] else None)
            )
            committed_scene_local = _commit_scene_in_active_uow(
                session_id=session_id,
                session_obj=f_sess or session,
                outcome=outcome,
                lead_char=_lead_for_scene_in_uow,
                history=built_hist,
                mode=mode,
                is_retry=False,
                preloaded_extra=_post_snap_extra,
            )

        return (
            items_gained_local,
            f_sess,
            n_char,
            built_hist,
            xp_l_gained,
            lvls_l_gained,
            xp_by_u,
            levels_by_u,
            prewarm_args,
            committed_scene_local,
        )

    def _post_llm_hook(res_outcome: Any, active_uow_conn: Any, post_deferred_writes: list) -> None:
        nonlocal _hook_db_commit_ms
        t_hook = time.perf_counter()
        _hook_result[0] = _apply_and_finalize_core(
            res_outcome,
            active_uow_conn,
            post_deferred_writes=post_deferred_writes,
        )
        _hook_db_commit_ms += (time.perf_counter() - t_hook) * 1000.0

    def _apply_and_finalize_fallback_sync(res_outcome: Any) -> Tuple[
        Dict[Any, List[str]],
        Optional[Dict[str, Any]],
        Optional[Dict[str, Any]],
        List[Any],
        int,
        List[int],
        Dict[Any, int],
        Dict[Any, List[int]],
        Optional[Tuple[int, int]],
        Optional[Tuple[str, str, List[Dict[str, Any]], bool, List[Any], Any]],
    ]:
        with db.UnitOfWork() as uow_conn:
            res_tuple = _apply_and_finalize_core(res_outcome, uow_conn, post_deferred_writes=None)
        try:
            db.maybe_run_wal_maintenance()
        except Exception as _wal_err:
            log.warning("WAL maintenance check failed for session %s: %s", session_id, _wal_err)
        return res_tuple

    outcome: Any = None
    committed_scene: Optional[Tuple[str, str, List[Dict[str, Any]], bool, List[Any], Any]] = None
    try:
        if _callable_accepts_kwarg(game_engine.resolve_turn, "post_llm_hook"):
            resolve_kwargs["post_llm_hook"] = _post_llm_hook
        outcome = await game_engine.resolve_turn(
            session,
            party,
            actions,
            **resolve_kwargs,
        )
        if isinstance(outcome, dict) and isinstance(session, dict) and "stealth_state" not in outcome:
            outcome["stealth_state"] = session.get("stealth_state")

        if _hook_result[0] is not None:
            _phase_timer.add_ms("db_commit_ms", _hook_db_commit_ms)
            (
                items_gained,
                fresh_session,
                new_char,
                new_hist,
                xp_gained,
                levels_gained,
                xp_by_user,
                levels_by_user,
                prewarm_args,
                committed_scene,
            ) = _hook_result[0]
        else:
            with _phase_timer.measure("db_commit_ms"):
                (
                    items_gained,
                    fresh_session,
                    new_char,
                    new_hist,
                    xp_gained,
                    levels_gained,
                    xp_by_user,
                    levels_by_user,
                    prewarm_args,
                    committed_scene,
                ) = await _get_turn_service()._await_uninterruptible(
                    adb(_apply_and_finalize_fallback_sync, outcome), reraise_cancel=True
                )
        if prewarm_args is not None:
            pw_cur_ch, pw_next_ch = prewarm_args
            from game_engine.quests.quest_lifecycle import prewarm_chapter_ahead
            with active_turn_timer(None):
                pw_task = task_supervisor.spawn(
                    prewarm_chapter_ahead(
                        session_id=session_id,
                        current_chapter=pw_cur_ch,
                        target_chapter=pw_next_ch,
                    ),
                    name=f"prewarm_chapter_{session_id}_{pw_next_ch}",
                    drain_on_shutdown=True,
                )
            _BACKGROUND_TASKS.add(pw_task)
            pw_task.add_done_callback(_BACKGROUND_TASKS.discard)
    except BaseException as post_err:
        await _get_turn_service()._await_uninterruptible(_rollback_turn_failure(post_err), reraise_cancel=False)
        raise

    def _finalize_memory_sync(final_hist: list, final_outcome: dict) -> None:
        from mechanics.combat.simulation_room import COMBAT_SIM_INTENT, is_session_in_combat_sim
        from mechanics.intimacy.desire_room import DESIRE_ROOM_INTENT, is_session_in_desire_room
        if is_session_in_combat_sim(session) or any(
            isinstance(_ma, dict) and str(_ma.get("intent") or "").strip().lower() == COMBAT_SIM_INTENT
            for _ma in (actions or [])
        ) or is_session_in_desire_room(session) or any(
            isinstance(_ma, dict) and str(_ma.get("intent") or "").strip().lower() == DESIRE_ROOM_INTENT
            for _ma in (actions or [])
        ):
            return
        try:
            from mechanics.system.memory.digest import is_arc_boundary_event
            _arc_boundary = is_arc_boundary_event(
                session if isinstance(session, dict) else {},
                actions,
                final_outcome if isinstance(final_outcome, dict) else {},
            )
            _present_npc_names = [
                n_nm for npc in ((final_outcome or {}).get("npcs_present") or outcome.get("npcs_present") or [])
                for n_nm in [game_engine._get_npc_name(npc)]
                if n_nm and n_nm.lower() != "none"
            ]
            _active_qids = [
                str(qu.get("quest_id") or qu.get("title") or "").strip()
                for qu in ((final_outcome or {}).get("quest_updates") or outcome.get("quest_updates") or [])
                if isinstance(qu, dict) and (qu.get("quest_id") or qu.get("title"))
            ]
            db.finalize_turn_memory(
                session_id,
                target_turn,
                final_hist,
                _present_npc_names,
                str((final_outcome or {}).get("location") or outcome.get("location") or session.get("current_location") or ""),
                _active_qids,
                _arc_boundary,
            )
        except Exception as _mem_err:
            log.warning("Post-turn finalize_turn_memory failed for session %s: %s", session_id, _mem_err)

    async def _run_finalize_memory_after_prose(final_hist: list, final_outcome: dict) -> None:
        await adb(_finalize_memory_sync, final_hist, final_outcome)

    lead_char_for_scene = dict(new_char) if new_char else (dict(party[0][0]) if party and party[0] else None)
    from mechanics.world.locations import is_anomalous_realty_scenario, build_realty_payload

    if outcome.get("_is_fallback_narrative"):
        if outcome.get("fallback_reason") == "models_unavailable":
            snapshot["fallback_reason"] = "models_unavailable"
            await adb(db.set_turn_snapshot, session_id, snapshot)
            log.info(
                "Skipping auto-recovery narration pass for session %s because models are unavailable.",
                session_id,
            )
        else:
            log.info(f"Auto-recovery triggered for session {session_id} due to empty prose.")
            retry_committed = False
            turn_advanced = False
            try:
                recovered_response = await _get_turn_service().retry_narration(
                    session_id,
                    user_id,
                    stream_callback=stream_callback,
                    autosave_periodic=bool(autosave_periodic),
                )
                retry_committed = True
                if mode in ("turn", "multi"):
                    await _get_turn_service()._await_uninterruptible(
                        adb(db.advance_turn, session_id),
                        reraise_cancel=False,
                    )
                    turn_advanced = True
                recovered_hist = list((recovered_response.session or {}).get("history") or new_hist)
                await _run_finalize_memory_after_prose(recovered_hist, recovered_response.outcome)
                refreshed_sess = await adb(db.get_session, session_id)
                if isinstance(refreshed_sess, dict):
                    refreshed_sess["world_pulse"] = await adb(_build_wp_payload, session_id)
                    try:
                        if is_anomalous_realty_scenario(str(refreshed_sess.get("scenario") or "")):
                            refreshed_sess["realty"] = await adb(build_realty_payload, session_id, user_id)
                    except Exception:
                        pass
                    recovered_response.session = refreshed_sess
                recovered_response.actions = actions
                recovered_response.items_gained_by_user = items_gained
                recovered_response.xp_gained = xp_gained
                recovered_response.levels_gained = levels_gained
                recovered_response.xp_by_user = xp_by_user
                recovered_response.levels_by_user = levels_by_user
                recovered_response.season_arrival_toast = _season_toast_holder[0]
                return recovered_response
            except asyncio.CancelledError:
                if not retry_committed:
                    await _get_turn_service()._await_uninterruptible(
                        _get_turn_service()._finalize_and_save_scene(
                            session_id=session_id,
                            session_obj=fresh_session,
                            outcome=outcome,
                            lead_char=lead_char_for_scene,
                            history=new_hist,
                            mode=mode,
                            is_retry=False,
                        ),
                        reraise_cancel=False,
                    )
                elif mode in ("turn", "multi") and not turn_advanced:
                    await _get_turn_service()._await_uninterruptible(
                        adb(db.advance_turn, session_id),
                        reraise_cancel=False,
                    )
                raise
            except Exception as e:
                log.warning("Auto-recovery narration pass failed: %s", e)
                snapshot["fallback_reason"] = "empty_prose"
                await adb(db.set_turn_snapshot, session_id, snapshot)
                outcome["fallback_reason"] = "empty_prose"

    if (
        committed_scene is not None
        and isinstance(outcome, dict)
        and not outcome.get("_is_fallback_narrative")
        and not outcome.get("_anatomy_retry_done")
        and snapshot.get("status") == "completed"
    ):
        _prose_for_anat = "\n".join(
            str(outcome.get(k) or "")
            for k in ("outcome_narrative", "next_narrative", "narrative")
        )
        _npcs_for_anat = (
            outcome.get("npcs_present")
            or (fresh_session.get("current_npcs") if isinstance(fresh_session, dict) else None)
            or []
        )
        _party_npcs_for_anat = (
            fresh_session.get("party_npcs")
            if isinstance(fresh_session, dict) and isinstance(fresh_session.get("party_npcs"), list)
            else []
        )
        from mechanics.world.venues.mobility import get_session_dialogue_partners as _get_anat_dps
        _anat_dps = _get_anat_dps(fresh_session) if isinstance(fresh_session, dict) else []
        _anat_violations = game_engine.detect_beastfolk_anatomy_mismatch(
            _prose_for_anat,
            list(_npcs_for_anat) + list(_party_npcs_for_anat),
            party=party,
            dialogue_partners=_anat_dps,
        )
        if _anat_violations:
            log.info(
                "Triggering bounded beastfolk anatomy retry for session %s: %s",
                session_id,
                "; ".join(_anat_violations),
            )
            try:
                snapshot["anatomy_correction_directive"] = " ".join(_anat_violations)
                await adb(db.set_turn_snapshot, session_id, snapshot)
                recovered_response = await _get_turn_service().retry_narration(
                    session_id,
                    user_id,
                    stream_callback=stream_callback,
                    autosave_periodic=bool(autosave_periodic),
                )
                if isinstance(recovered_response.outcome, dict):
                    recovered_response.outcome["_anatomy_retry_done"] = True
                recovered_hist = list((recovered_response.session or {}).get("history") or new_hist)
                await _run_finalize_memory_after_prose(recovered_hist, recovered_response.outcome)
                refreshed_sess = await adb(db.get_session, session_id)
                if isinstance(refreshed_sess, dict):
                    refreshed_sess["world_pulse"] = await adb(_build_wp_payload, session_id)
                    try:
                        if is_anomalous_realty_scenario(str(refreshed_sess.get("scenario") or "")):
                            refreshed_sess["realty"] = await adb(build_realty_payload, session_id, user_id)
                    except Exception:
                        pass
                    recovered_response.session = refreshed_sess
                recovered_response.actions = actions
                recovered_response.items_gained_by_user = items_gained
                recovered_response.xp_gained = xp_gained
                recovered_response.levels_gained = levels_gained
                recovered_response.xp_by_user = xp_by_user
                recovered_response.levels_by_user = levels_by_user
                recovered_response.season_arrival_toast = _season_toast_holder[0]
                return recovered_response
            except (NameError, UnboundLocalError, ImportError, asyncio.CancelledError):
                raise
            except Exception as _anat_err:
                log.warning("Bounded anatomy correction retry failed (keeping committed turn): %s", _anat_err)

    if (
        committed_scene is not None
        and isinstance(outcome, dict)
        and not outcome.get("_is_fallback_narrative")
        and not outcome.get("_anatomy_retry_done")
        and not outcome.get("_stationary_drift_retry_done")
        and snapshot.get("status") == "completed"
    ):
        _sd_old_loc = str(outcome.get("_old_location") or "").strip()
        _sd_new_loc = str(outcome.get("location") or "").strip()
        _sd_old_nid = str(outcome.get("_old_node_id") or "").strip()
        _sd_new_nid = str(outcome.get("current_node_id") or "").strip()
        _sd_is_move = bool(
            (_sd_old_loc and _sd_new_loc and _sd_old_loc.lower() != _sd_new_loc.lower())
            or (_sd_old_nid and _sd_new_nid and _sd_old_nid != _sd_new_nid)
            or any(
                isinstance(a, dict)
                and (
                    is_movement_intent(a.get("intent"))
                    or a.get("target_node_id")
                    or a.get("target_location")
                )
                for a in (actions or [])
            )
        )
        if not _sd_is_move and _sd_new_loc:
            _sd_cur_low = _sd_new_loc.lower()
            _sd_interior_kws = (
                "vestibule", "lobby", "office", "room", "classroom", "lab", "archive",
                "library", "dorm", "bedroom", "suite", "corridor", "hallway", "reception",
                "canteen", "armory", "bay", "clinic", "ward",
            )
            _sd_is_interior = any(k in _sd_cur_low for k in _sd_interior_kws)
            _sd_prose_raw = "\n".join(
                str(outcome.get(k) or "")
                for k in ("outcome_narrative", "next_narrative", "narrative")
            )
            _sd_prose_unq = re.sub(r'["“][^"”]*["”]', " ", _sd_prose_raw)
            _sd_exit_re = re.compile(
                r"\b(?:doors?\s+(?:hiss|swing|slide|creak|part|push|burst)?\s*open\s+onto|"
                r"step(?:s|ped|ping)?\s+out(?:side)?\s+(?:onto|into)|"
                r"walk(?:s|ed|ing)?\s+out(?:side)?\s+(?:onto|into)|"
                r"exit(?:s|ed|ing)?\s+(?:onto|into)\s+the\s+(?:street|bazaar|market|plaza|alley|district))\b",
                re.IGNORECASE,
            )
            _sd_drift_reason = ""
            if _sd_is_interior and _sd_exit_re.search(_sd_prose_unq):
                _sd_exit_m = _sd_exit_re.search(_sd_prose_unq)
                _sd_after = _sd_prose_unq[_sd_exit_m.start():_sd_exit_m.end() + 90].lower() if _sd_exit_m else ""
                _sd_outdoor_kws = ("bazaar", "street", "city center", "district", "alley", "plaza", "market", "cordon", "avenue", "boulevard", "sidewalk")
                if any(ok in _sd_after and ok not in _sd_cur_low for ok in _sd_outdoor_kws):
                    _sd_drift_reason = (
                        f"Narration exited enclosed location '{_sd_new_loc}' into an outdoor street/bazaar/district even though no movement occurred."
                    )
            if not _sd_drift_reason and session_id and _sd_exit_re.search(_sd_prose_unq):
                try:
                    _sd_nodes = await adb(db.get_session_world_nodes, session_id)
                    _sd_cur_parts = {p.strip().lower() for p in _sd_new_loc.split("➔") if p.strip()}
                    for _wn in (_sd_nodes or []):
                        _wn_nm = str((_wn or {}).get("name") or "").strip()
                        if len(_wn_nm) >= 6 and _wn_nm.lower() not in _sd_cur_parts and _wn_nm.lower() not in _sd_cur_low:
                            _wn_pos = _sd_prose_unq.lower().find(_wn_nm.lower())
                            if _wn_pos >= 0:
                                _sd_ctx_win = _sd_prose_unq[max(0, _wn_pos - 60):_wn_pos + len(_wn_nm) + 10]
                                if _sd_exit_re.search(_sd_ctx_win):
                                    _sd_drift_reason = (
                                        f"Narration transitioned into '{_wn_nm}' while locked inside '{_sd_new_loc}' on a non-movement turn."
                                    )
                                    break
                except Exception:
                    pass
            if _sd_drift_reason:
                log.info("Triggering bounded stationary location retry for session %s: %s", session_id, _sd_drift_reason)
                try:
                    snapshot["stationary_location_correction_directive"] = _sd_drift_reason
                    await adb(db.set_turn_snapshot, session_id, snapshot)
                    recovered_sd = await _get_turn_service().retry_narration(
                        session_id,
                        user_id,
                        stream_callback=stream_callback,
                        autosave_periodic=bool(autosave_periodic),
                    )
                    if isinstance(recovered_sd.outcome, dict):
                        recovered_sd.outcome["_stationary_drift_retry_done"] = True
                    recovered_sd_hist = list((recovered_sd.session or {}).get("history") or new_hist)
                    await _run_finalize_memory_after_prose(recovered_sd_hist, recovered_sd.outcome)
                    refreshed_sess_sd = await adb(db.get_session, session_id)
                    if isinstance(refreshed_sess_sd, dict):
                        refreshed_sess_sd["world_pulse"] = await adb(_build_wp_payload, session_id)
                        try:
                            if is_anomalous_realty_scenario(str(refreshed_sess_sd.get("scenario") or "")):
                                refreshed_sess_sd["realty"] = await adb(build_realty_payload, session_id, user_id)
                        except Exception:
                            pass
                        recovered_sd.session = refreshed_sess_sd
                    recovered_sd.actions = actions
                    recovered_sd.items_gained_by_user = items_gained
                    recovered_sd.xp_gained = xp_gained
                    recovered_sd.levels_gained = levels_gained
                    recovered_sd.xp_by_user = xp_by_user
                    recovered_sd.levels_by_user = levels_by_user
                    recovered_sd.season_arrival_toast = _season_toast_holder[0]
                    return recovered_sd
                except (NameError, UnboundLocalError, ImportError, asyncio.CancelledError):
                    raise
                except Exception as _sd_err:
                    log.warning("Bounded stationary drift retry failed (keeping committed turn): %s", _sd_err)

    if committed_scene is not None:
        scene_title, next_narrative, cleaned_choices, _healed_exit_fin, _pre_labels_fin, _eff_partner_log = committed_scene
        if _healed_exit_fin:
            log.warning(
                "Healed missing dialogue exit choice in _finalize_and_save_scene "
                "(session_id=%s, partner=%r, hybrid_built=%r, pre_labels=%r)",
                session_id,
                _eff_partner_log,
                outcome.get("_hybrid_choices_built") if isinstance(outcome, dict) else None,
                _pre_labels_fin,
            )
        try:
            from services.examine_service import invalidate_examine_cache as _inv_ex_fin
            _inv_ex_fin(int(session_id))
        except Exception:
            pass
    else:
        with _phase_timer.measure("db_commit_ms"):
            scene_title, next_narrative, cleaned_choices = await _get_turn_service()._await_uninterruptible(
                _get_turn_service()._finalize_and_save_scene(
                    session_id=session_id,
                    session_obj=fresh_session,
                    outcome=outcome,
                    lead_char=lead_char_for_scene,
                    history=new_hist,
                    mode=mode,
                    is_retry=False,
                ),
                reraise_cancel=False,
            )

    _final_post_realm_id: Optional[str] = None

    def _finalize_memory_and_load_final_session_sync() -> Optional[Dict[str, Any]]:
        nonlocal _final_post_realm_id
        _finalize_memory_sync(new_hist, outcome)
        try:
            scen_hint = str((fresh_session or {}).get("scenario") or "")
            if not scen_hint:
                _s_hint_row = db.get_session_meta(session_id)
                scen_hint = str((_s_hint_row or {}).get("scenario") or "")
            if is_anomalous_realty_scenario(scen_hint):
                if not any(p.get("is_starter") for p in db.get_player_properties(session_id)):
                    db.grant_or_relocate_starter_quarters(session_id)
        except Exception:
            pass
        with db.ReadUnitOfWork():
            s_row = db.get_session(session_id)
            if not isinstance(s_row, dict):
                return None
            s_row["world_pulse"] = fresh_session.get("world_pulse") if isinstance(fresh_session, dict) else None
            try:
                if is_anomalous_realty_scenario(str(s_row.get("scenario") or "")):
                    s_row["realty"] = build_realty_payload(session_id, user_id, persist_db=False)
            except Exception:
                pass
            _final_post_realm_id = _resolve_session_realm_id_safe(session_id, s_row, outcome)
            return s_row

    with _phase_timer.measure("db_commit_ms"):
        refreshed_base_sess = await _get_turn_service()._await_uninterruptible(
            adb(_finalize_memory_and_load_final_session_sync),
            reraise_cancel=False,
        )
    if not isinstance(refreshed_base_sess, dict):
        refreshed_base_sess = fresh_session

    with _phase_timer.measure("db_commit_ms"):
        await adb(
            _maybe_save_auto_checkpoint_sync,
            session_id,
            user_id,
            snapshot.get("pre_turn") or {},
            refreshed_base_sess,
            outcome,
            autosave_periodic=bool(autosave_periodic),
            post_realm_id=_final_post_realm_id,
        )

    _ctx_timings = getattr(turn_ctx, "phase_timings", None)
    if isinstance(_ctx_timings, dict):
        _phase_timer.add_ms("mechanics_ms", float(_ctx_timings.get("mechanics_ms", 0.0) or 0.0))
        _phase_timer.add_ms("prompt_build_ms", float(_ctx_timings.get("prompt_build_ms", 0.0) or 0.0))
        _phase_timer.add_ms("llm_ttft_ms", float(_ctx_timings.get("llm_ttft_ms", 0.0) or 0.0))
        _phase_timer.add_ms("llm_stream_ms", float(_ctx_timings.get("llm_stream_ms", 0.0) or 0.0))
        _post_tot = float(_ctx_timings.get("post_process_total_ms", 0.0) or 0.0)
        _phase_timer.add_ms("post_process_ms", max(0.0, _post_tot - _hook_db_commit_ms))
    if _owns_phase_timer:
        _phase_timer.commit()

    return TurnResponse(
        success=True,
        session=refreshed_base_sess,
        outcome=outcome,
        action=action,
        actions=actions,
        items_gained_by_user=items_gained,
        xp_gained=xp_gained,
        levels_gained=levels_gained,
        xp_by_user=xp_by_user,
        levels_by_user=levels_by_user,
        new_char=new_char,
        scene_persisted=True,
        scene_title=scene_title,
        next_narrative=next_narrative,
        cleaned_choices=cleaned_choices,
        season_arrival_toast=_season_toast_holder[0],
        combat_report=outcome.get("combat_report") if isinstance(outcome, dict) and isinstance(outcome.get("combat_report"), dict) else None,
    )


async def retry_narration(
    session_id: int,
    user_id: int,
    stream_callback=None,
    autosave_periodic: bool = True,
) -> TurnResponse:
    """Runs the lightweight narration pass for a retry, updating only prose and choices while freezing cast & spatial state (D13)."""
    session = await adb(db.get_session, session_id)
    if not session:
        raise ValueError(f"Session {session_id} not found")

    try:
        await adb(game_engine.heal_session_quests_on_load, session_id)
    except Exception as _heal_err:
        log.debug("heal_session_quests_on_load failed (non-fatal): %s", _heal_err)

    snapshot = await adb(db.get_turn_snapshot, session_id)
    if not snapshot or snapshot.get("status") != "completed":
        raise ValueError("No completed snapshot available to retry")

    attempt = snapshot.get("retry_attempts", 0) + 1

    from game_engine.turn.narration import run_narration_pass

    # Narration pass (cast_events on retry output are strictly ignored per D13)
    new_outcome = await run_narration_pass(session, snapshot, attempt=attempt, stream_callback=stream_callback)
    if isinstance(snapshot, dict):
        snapshot.pop("anatomy_correction_directive", None)
    if isinstance(new_outcome, dict):
        new_outcome.pop("cast_events", None)

    # 1. Update the DB history directly like resolve_action does
    raw_hist = list(session.get("history") or [])
    if raw_hist and isinstance(raw_hist[-1], dict) and raw_hist[-1].get("type") == "action":
        last_entry = dict(raw_hist[-1])
        new_outcome_narr = (new_outcome.get("outcome_narrative") or "").strip()
        new_next_narr = (new_outcome.get("next_narrative") or "").strip()

        # Check if previous outcome_narrative was an emergency fallback
        prev_outcome = str(last_entry.get("outcome_narrative") or "")
        is_prev_fallback = (
            bool(last_entry.get("is_fallback") or last_entry.get("_is_fallback_narrative"))
            or any(ph in prev_outcome.lower() for ph in (
                "deliberate intent",
                "carefully observe",
                "temporary fallback",
                "threads of fate shimmer",
                "fallback generation",
            ))
        )

        if new_outcome_narr:
            last_entry["outcome_narrative"] = new_outcome_narr
            last_entry["narrative"] = new_outcome_narr
            last_entry.pop("is_fallback", None)
            last_entry.pop("_is_fallback_narrative", None)
            if not new_next_narr and is_prev_fallback:
                split_out, split_nxt = game_engine.split_outcome_and_next_paragraphs(
                    new_outcome_narr, new_next_narr
                )
                if split_nxt:
                    last_entry["outcome_narrative"] = split_out
                    last_entry["narrative"] = split_out
                    last_entry["next_narrative"] = split_nxt
                    new_next_narr = split_nxt
                else:
                    last_entry["next_narrative"] = ""
        elif new_next_narr:
            last_entry["outcome_narrative"] = ""
            last_entry["narrative"] = new_next_narr
            last_entry.pop("is_fallback", None)
            last_entry.pop("_is_fallback_narrative", None)
        elif not new_outcome_narr and not new_next_narr and isinstance(new_outcome, dict):
            new_outcome["_is_fallback_narrative"] = True

        if new_next_narr:
            last_entry["next_narrative"] = new_next_narr
        if new_outcome.get("scene_title"):
            last_entry["scene_title"] = new_outcome["scene_title"]
        raw_hist[-1] = last_entry

    async def _commit_retry_result():
        def _commit_retry_tx():
            with db.UnitOfWork() as uow_conn:
                if raw_hist and isinstance(raw_hist[-1], dict) and raw_hist[-1].get("type") == "action":
                    db.update_session(session_id, history_json=json.dumps(raw_hist, default=str))
                    try:
                        with db.savepoint(uow_conn, "sp_retry_resync_digest"):
                            db.resync_latest_digest_turn(session_id, raw_hist)
                    except Exception as _resync_err:
                        log.warning("resync_latest_digest_turn during retry_narration failed (non-fatal): %s", _resync_err)
                    try:
                        with db.savepoint(uow_conn, "sp_retry_resync_outcome_log"):
                            latest_turn_num = int(
                                raw_hist[-1].get("turn_number")
                                or snapshot.get("turn_number")
                                or session.get("turn_count")
                                or len(raw_hist)
                                or 1
                            )
                            db.update_turn_outcome_log_narrative(session_id, latest_turn_num, raw_hist[-1])
                    except Exception as _resync_ol_err:
                        log.warning("update_turn_outcome_log_narrative during retry_narration failed (non-fatal): %s", _resync_ol_err)

                snapshot["retry_attempts"] = attempt
                snapshot["fallback_reason"] = None
                db.set_turn_snapshot(session_id, snapshot)

                s_row = db.get_session(session_id)
                ch_row = db.get_character(user_id, session_id=session_id)
                if isinstance(s_row, dict):
                    from mechanics.world.events.engine import build_client_world_pulse_payload as _build_wp_retry
                    s_row["world_pulse"] = _build_wp_retry(session_id)
                return s_row, ch_row

        fresh_s, n_char = await adb(_commit_retry_tx)

        applied_state = dict(snapshot.get("applied", {}))
        merged = dict(applied_state)
        merged.pop("_hybrid_choices_built", None)
        for k in ("outcome_narrative", "next_narrative", "scene_title", "next_choices", "choices", "_is_fallback_narrative"):
            if k in new_outcome:
                merged[k] = new_outcome[k]
        for frozen_k in ("location", "current_node_id", "focal_point", "npcs_present", "dialogue_partner", "dialogue_partners"):
            if frozen_k in applied_state:
                merged[frozen_k] = applied_state[frozen_k]

        from mechanics.combat.simulation_room import (
            COMBAT_SIM_INTENT,
            COMBAT_SIM_SUB_INTENTS,
            is_session_in_combat_sim as _is_in_sim_retry,
        )
        from mechanics.intimacy.desire_room import (
            DESIRE_ROOM_INTENT,
            DESIRE_ROOM_SUB_INTENTS,
            is_session_in_desire_room as _is_in_des_retry,
        )
        _in_sim_r = _is_in_sim_retry(fresh_s)
        _in_des_r = _is_in_des_retry(fresh_s)

        def _strip_inactive_retry_choices(items: list) -> list:
            out_r = []
            for ch in (items or []):
                if not isinstance(ch, dict):
                    continue
                ch_i = str(ch.get("intent") or "").strip().lower()
                ch_s = str(ch.get("sub_intent") or "").strip().lower()
                if not _in_sim_r and (ch.get("is_combat_sim_choice") or ch_i == COMBAT_SIM_INTENT or ch_s in COMBAT_SIM_SUB_INTENTS):
                    continue
                if not _in_des_r and (ch.get("is_desire_room_choice") or ch_i == DESIRE_ROOM_INTENT or ch_s in DESIRE_ROOM_SUB_INTENTS):
                    continue
                out_r.append(ch)
            return out_r

        raw_retry_choices = _strip_inactive_retry_choices(
            list(merged.get("next_choices") or merged.get("choices") or [])
        )
        merged["next_choices"] = list(raw_retry_choices)
        merged["choices"] = list(raw_retry_choices)
        if raw_retry_choices and hasattr(game_engine, "build_hybrid_turn_choices"):
            try:
                retry_party = [(dict(n_char), [])] if isinstance(n_char, dict) and n_char else None
                retry_hybrid_kwargs: Dict[str, Any] = {
                    "session": fresh_s,
                    "party": retry_party,
                    "result": merged,
                }
                if _callable_accepts_kwarg(game_engine.build_hybrid_turn_choices, "actions"):
                    retry_hybrid_kwargs["actions"] = snapshot.get("actions")
                if _callable_accepts_kwarg(game_engine.build_hybrid_turn_choices, "pre_turn_dialogue_partners"):
                    retry_hybrid_kwargs["pre_turn_dialogue_partners"] = (
                        snapshot.get("pre_turn") or {}
                    ).get("dialogue_partners")
                rebuilt_choices = await adb(
                    game_engine.build_hybrid_turn_choices,
                    raw_retry_choices,
                    **retry_hybrid_kwargs,
                )
                if rebuilt_choices:
                    try:
                        from mechanics.stealth import inject_covert_exploration_choices as _inject_stealth_retry
                        _r_dps = merged.get("dialogue_partners")
                        if not isinstance(_r_dps, list):
                            _r_dp_single = merged.get("dialogue_partner")
                            _r_dps = (
                                [_r_dp_single]
                                if isinstance(_r_dp_single, str) and _r_dp_single.strip()
                                else []
                            )
                        _sess_for_stealth_retry = dict(fresh_s) if isinstance(fresh_s, dict) else {}
                        _sess_for_stealth_retry["dialogue_partners"] = list(_r_dps)
                        _sess_for_stealth_retry["dialogue_partner"] = _r_dps[0] if _r_dps else None
                        rebuilt_choices = _inject_stealth_retry(rebuilt_choices, _sess_for_stealth_retry)
                    except Exception as _st_r_err:
                        log.warning(
                            "inject_covert_exploration_choices during retry_narration failed (non-fatal): %s",
                            _st_r_err,
                        )
                rebuilt_choices = _strip_inactive_retry_choices(list(rebuilt_choices or []))
                if rebuilt_choices:
                    merged["next_choices"] = rebuilt_choices
                    merged["choices"] = rebuilt_choices
                    merged["_hybrid_choices_built"] = True
            except Exception as e:
                log.warning("build_hybrid_turn_choices during retry_narration failed (non-fatal): %s", e)

        retry_hist = list((fresh_s or {}).get("history") or raw_hist)
        s_title, nxt_narr, cl_choices = await _get_turn_service()._finalize_and_save_scene(
            session_id=session_id,
            session_obj=fresh_s,
            outcome=merged,
            lead_char=dict(n_char) if n_char else None,
            history=retry_hist,
            mode=snapshot.get("mode"),
            is_retry=True,
        )
        return fresh_s, n_char, merged, s_title, nxt_narr, cl_choices

    fresh_session, new_char, merged_outcome, scene_title, next_narrative, cleaned_choices = await _get_turn_service()._await_uninterruptible(
        _commit_retry_result(), reraise_cancel=False
    )
    saved_retry_session = await adb(db.get_session, session_id)
    if isinstance(saved_retry_session, dict):
        saved_retry_session["world_pulse"] = fresh_session.get("world_pulse") if isinstance(fresh_session, dict) else None
    else:
        saved_retry_session = fresh_session

    _prev_ac = snapshot.get("auto_checkpoint") if isinstance(snapshot.get("auto_checkpoint"), dict) else {}
    _forced_ac = (
        (str(_prev_ac["trigger"]), str(_prev_ac.get("label") or ""))
        if _prev_ac.get("trigger")
        else None
    )
    _retry_pre = snapshot.get("pre_turn") if isinstance(snapshot.get("pre_turn"), dict) else {}
    _eff_periodic_retry = bool(autosave_periodic and _retry_pre.get("autosave_periodic", True))
    await adb(
        _maybe_save_auto_checkpoint_sync,
        session_id,
        user_id,
        _retry_pre,
        saved_retry_session,
        merged_outcome,
        autosave_periodic=_eff_periodic_retry,
        forced_trigger=_forced_ac,
    )

    action = snapshot.get("actions", [{}])[0]
    return TurnResponse(
        success=True,
        session=saved_retry_session,
        outcome=merged_outcome,
        action=action,
        items_gained_by_user={},
        xp_gained=0,
        levels_gained=[],
        new_char=new_char,
        scene_persisted=True,
        scene_title=scene_title,
        next_narrative=next_narrative,
        cleaned_choices=cleaned_choices,
        season_arrival_toast=None,
        combat_report=(
            saved_retry_session.get("latest_combat_report")
            if isinstance(saved_retry_session, dict) and isinstance(saved_retry_session.get("latest_combat_report"), dict)
            else None
        ),
    )
