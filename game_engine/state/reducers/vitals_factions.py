"""Character vitals/inventory reductions and faction discovery/promotion tracking.

Belongs here: `_reduce_vitals_and_inventory` and `_reduce_factions`.
Does not belong here: quest/waypoint progression (`milestones_quests.py`), physical/intimate state transitions (`physical_*.py`), or SQLite table schemas (`db/`).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import db
from content import scenario_data
from mechanics.narrative.scene.outcome_resolver import (
    compute_hazard_damage,
    is_physical_hazard_action,
)
from mechanics.social.factions.factions_engine import (
    generate_procedural_leadership_roster,
    get_rank_title,
    guess_hierarchy_template,
    promote_player_in_roster,
)

from ..helpers import is_check_success
from .milestones_quests import _status_effect_text

log = logging.getLogger(__name__)


def _reduce_vitals_and_inventory(session_id: int, session: dict, party: list, outcome: dict, mp_already_spent: dict, scen_key: str, is_combat: bool, items_gained_by_user: dict, actions: list | None = None, deferred_regen_targets: list | None = None, deferred_tail_writes: list | None = None):
    """Deterministic Reducer for Character HP/MP, Gold Closed-Loop, Consumables, Status Effects, and Loot."""
    from mechanics.phone import scenario_has_smartphone
    from mechanics.intimacy.intimate_excitement import is_intimate_action_label

    if isinstance(mp_already_spent, bool) or mp_already_spent is None:
        mp_already_spent = {}

    pre_vit = (outcome.get("_pre_turn_vitals") if isinstance(outcome, dict) else None) or {}
    _combat_vitals_auth = bool(
        isinstance(outcome, dict)
        and (outcome.get("_combat_vitals_authoritative") or outcome.get("_combat_vitals_committed"))
    )

    # ── Commit staged pre-turn consumable removals, pickpocket penalties & physical state (D3) ──
    already_removed_consumable_names_by_uid: dict[int, list[str]] = {}
    for c_it in (pre_vit.get("consumed_items") or []):
        if isinstance(c_it, dict) and c_it.get("_persisted_in_db"):
            a_uid_c = int(c_it.get("actor_user_id") or c_it.get("user_id") or 0)
            if a_uid_c and c_it.get("item_name"):
                already_removed_consumable_names_by_uid.setdefault(a_uid_c, []).append(
                    str(c_it["item_name"]).strip().lower()
                )

    _can_defer_consumable_rem = deferred_tail_writes is not None and not (
        isinstance(outcome, dict) and (outcome.get("fulfilled_commitments") or outcome.get("epistemic_signal"))
    )
    for rem in (pre_vit.get("staged_consumable_removals") or []):
        if not isinstance(rem, dict):
            continue
        r_uid = int(rem.get("user_id") or 0)
        r_id = rem.get("item_id")
        r_name = str(rem.get("item_name") or "").strip()
        if r_uid:
            if _can_defer_consumable_rem:
                _rm_char: dict | None = None
                for _p_entry_rm in (party or ()):
                    if isinstance(_p_entry_rm, (tuple, list)) and len(_p_entry_rm) >= 2:
                        _pc_rm, _pinv_rm = _p_entry_rm[0], _p_entry_rm[1]
                        if (
                            isinstance(_pc_rm, dict)
                            and _pc_rm.get("user_id") is not None
                            and int(_pc_rm["user_id"]) == r_uid
                        ):
                            _rm_char = dict(_pc_rm)
                            if isinstance(_pinv_rm, list):
                                _r_name_low = r_name.lower()
                                for _idx_rm, _it_rm in enumerate(_pinv_rm):
                                    if not isinstance(_it_rm, dict):
                                        continue
                                    if r_id and _it_rm.get("id") is not None and int(_it_rm["id"]) == int(r_id):
                                        _pinv_rm.pop(_idx_rm)
                                        break
                                    if _r_name_low and str(_it_rm.get("name") or _it_rm.get("item_name") or "").strip().lower() == _r_name_low:
                                        _pinv_rm.pop(_idx_rm)
                                        break
                            break
                if r_id:
                    deferred_tail_writes.append(
                        ("callable", lambda _u=r_uid, _iid=int(r_id), _ch=_rm_char, _sid=session_id: db.remove_item(_u, _iid, char=_ch, session_id=_sid))
                    )
                elif r_name:
                    deferred_tail_writes.append(
                        ("callable", lambda _u=r_uid, _nm=r_name, _ch=_rm_char, _sid=session_id: db.remove_item_by_name(_u, _nm, char=_ch, session_id=_sid))
                    )
            else:
                if r_id:
                    db.remove_item(r_uid, int(r_id))
                elif r_name:
                    db.remove_item_by_name(r_uid, r_name)
            if r_name:
                already_removed_consumable_names_by_uid.setdefault(r_uid, []).append(r_name.lower())

    for xfer in (pre_vit.get("staged_item_transfers") or []):
        if not isinstance(xfer, dict):
            continue
        f_uid = int(xfer.get("from_user_id") or 0)
        t_uid = int(xfer.get("to_user_id") or 0)
        x_id = xfer.get("item_id")
        x_name = str(xfer.get("item_name") or "").strip()
        if not xfer.get("_persisted_in_db") and f_uid and t_uid and x_id is not None:
            try:
                db.transfer_item_between_users(f_uid, t_uid, int(x_id), allow_quest_locked=True)
            except Exception as _xf_err:
                log.warning("Failed staged_item_transfers commit: %s", _xf_err)
        if f_uid and x_name:
            already_removed_consumable_names_by_uid.setdefault(f_uid, []).append(x_name.lower())

    for g_it in (pre_vit.get("staged_npc_gifts") or []):
        if not isinstance(g_it, dict):
            continue
        g_uid = int(g_it.get("user_id") or 0)
        g_item = g_it.get("item") if isinstance(g_it.get("item"), dict) else {}
        g_name = str(g_item.get("name") or "").strip()
        g_target = str(g_it.get("target_name") or "").strip()
        if not g_it.get("_persisted_in_db") and g_uid and g_item and g_target:
            try:
                from mechanics.items.consumables import evaluate_gift_reaction
                evaluate_gift_reaction(g_uid, g_item, g_target, session=session)
            except Exception as _gf_err:
                log.warning("Failed staged_npc_gifts commit: %s", _gf_err)
        if g_uid and g_name:
            already_removed_consumable_names_by_uid.setdefault(g_uid, []).append(g_name.lower())

    for u_it in (pre_vit.get("staged_npc_item_uses") or []):
        if not isinstance(u_it, dict):
            continue
        u_uid = int(u_it.get("user_id") or 0)
        u_item = u_it.get("item") if isinstance(u_it.get("item"), dict) else {}
        u_name = str(u_item.get("name") or "").strip()
        u_ttype = str(u_it.get("target_type") or "npc").strip()
        u_target = str(u_it.get("target_name") or "").strip()
        if not u_it.get("_persisted_in_db") and u_uid and u_item and u_target:
            try:
                from mechanics.items.consumables import apply_item_to_target
                apply_item_to_target(u_uid, u_item, u_ttype, u_target, session=session, mode="use")
            except Exception as _nu_err:
                log.warning("Failed staged_npc_item_uses commit: %s", _nu_err)
        if u_uid and u_name:
            already_removed_consumable_names_by_uid.setdefault(u_uid, []).append(u_name.lower())

    for hf in (pre_vit.get("staged_hostile_item_failures") or []):
        if not isinstance(hf, dict):
            continue
        h_npc = str(hf.get("npc_name") or "").strip()
        h_delta = int(hf.get("delta_score", -15) or -15)
        h_spike = int(hf.get("alert_spike", 35) or 35)
        h_item_nm = str(hf.get("item_name") or "substance").strip()
        if session_id and h_npc:
            if not hf.get("_persisted_in_db"):
                try:
                    db.update_relationship_score(session_id, h_npc, delta_score=h_delta)
                except Exception:
                    pass
            try:
                turn_idx_hf = int((session or {}).get("turn_count") or len((session or {}).get("history") or []) or 0)
                db.add_npc_memory(
                    session_id,
                    h_npc,
                    turn_idx_hf,
                    f"Caught an attempt to administer '{h_item_nm}'!",
                    sentiment_delta=-5,
                    importance=2,
                )
            except Exception:
                pass
        if isinstance(session, dict) and h_spike > 0:
            try:
                from mechanics.stealth import get_session_stealth_state, set_session_stealth_state, get_alert_stage
                st_cur = get_session_stealth_state(session)
                new_meter = max(0, min(100, int(st_cur.get("detection_meter") or 0) + h_spike))
                st_cur["detection_meter"] = new_meter
                st_cur["alert_level"] = get_alert_stage(new_meter)
                set_session_stealth_state(session, st_cur)
                if session_id:
                    db.update_session(session_id, stealth_state=session["stealth_state"])
            except Exception:
                pass

    if session_id:
        for pen in (pre_vit.get("staged_pickpocket_penalties") or []):
            if isinstance(pen, dict) and pen.get("npc_name"):
                try:
                    db.update_relationship_score(
                        session_id,
                        str(pen["npc_name"]),
                        delta_score=int(pen.get("delta_score", -15) or -15),
                    )
                except Exception:
                    pass
        if isinstance(pre_vit.get("staged_physical_state"), dict):
            try:
                if isinstance(session, dict):
                    session["physical_state"] = pre_vit["staged_physical_state"]
                db.update_session_physical_state(session_id, pre_vit["staged_physical_state"])
            except Exception:
                pass

    name_to_char = {char["name"].lower(): char for char, _ in party if isinstance(char, dict) and char.get("name")}
    name_to_inv = {char["name"].lower(): inv for char, inv in party if isinstance(char, dict) and char.get("name")}
    raw_cos = list((outcome.get("character_outcomes") if isinstance(outcome, dict) else None) or [])

    # Merge any deterministic pre-turn actor outcomes omitted by LLM (D15)
    seen_co_names = {
        str(c.get("name", "")).strip().lower()
        for c in raw_cos
        if isinstance(c, dict) and c.get("name")
    }
    for pv_co in (pre_vit.get("character_outcomes") or []):
        if isinstance(pv_co, dict) and pv_co.get("name"):
            pv_nm = str(pv_co["name"]).strip().lower()
            if pv_nm not in seen_co_names:
                raw_cos.append(dict(pv_co))
                seen_co_names.add(pv_nm)

    def _action_belongs_to_char(act_dict: dict, ch_dict: dict) -> bool:
        if len(party) <= 1:
            return True
        a_uid = act_dict.get("user_id") or ((act_dict.get("char") or {}).get("user_id") if isinstance(act_dict.get("char"), dict) else None)
        if a_uid is not None and ch_dict.get("user_id") is not None:
            try:
                return int(a_uid) == int(ch_dict["user_id"])
            except (ValueError, TypeError):
                pass
        a_nm = str(
            ((act_dict.get("char") or {}).get("name") if isinstance(act_dict.get("char"), dict) else "")
            or act_dict.get("character_name")
            or ""
        ).strip().lower()
        if a_nm and ch_dict.get("name"):
            return a_nm == str(ch_dict["name"]).strip().lower()
        return ch_dict == party[0][0]

    def _is_status_expired_against_clock(entry: dict, now_abs_0b: int, now_abs_1b: int) -> bool:
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        exp_m = meta.get("expires_at_minute")
        if exp_m is None:
            return False
        try:
            exp_i = int(exp_m)
        except (TypeError, ValueError):
            return False
        if meta.get("abs_minute_epoch") == "day0":
            return exp_i <= now_abs_0b
        cmp_now = now_abs_1b if exp_i >= 1440 else now_abs_0b
        return exp_i <= cmp_now

    def _is_ward_status_expired(ch_dict: dict) -> bool:
        if not isinstance(ch_dict, dict):
            return False
        raw_st = ch_dict.get("status_effects")
        if isinstance(raw_st, str):
            try:
                parsed_st = json.loads(raw_st)
                st_list = parsed_st if isinstance(parsed_st, list) else []
            except Exception:
                st_list = []
        elif isinstance(raw_st, list):
            st_list = raw_st
        else:
            st_list = []
        cur_day = max(1, int((session or {}).get("current_day") or 1)) if isinstance(session, dict) else 1
        cur_min = int((session or {}).get("current_minute") or 0) % 1440 if isinstance(session, dict) else 0
        now_abs_w = (cur_day * 1440) + cur_min
        now_abs_alt = ((cur_day - 1) * 1440) + cur_min
        for st_entry in st_list:
            if not isinstance(st_entry, dict):
                continue
            meta = st_entry.get("metadata") if isinstance(st_entry.get("metadata"), dict) else {}
            nm_low = str(st_entry.get("name") or "").strip().lower()
            is_ward_tag = bool(
                meta.get("is_ward")
                or any(tok in nm_low for tok in ("ward", "aegis", "barrier", "bastion", "shell", "shield"))
            )
            if not is_ward_tag:
                continue
            if _is_status_expired_against_clock(st_entry, now_abs_alt, now_abs_w):
                return True
        return False

    _time_op_turn = (
        outcome.get("_staged_time_op")
        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_time_op"), dict)
        else {}
    )
    _time_info_turn = (
        outcome.get("_time_info")
        if isinstance(outcome, dict) and isinstance(outcome.get("_time_info"), dict)
        else {}
    )
    _sleep_info_turn = (
        outcome.get("_sleep_info")
        if isinstance(outcome, dict) and isinstance(outcome.get("_sleep_info"), dict)
        else {}
    )
    _is_rest_or_sleep_turn = bool(
        _sleep_info_turn
        or str(_time_op_turn.get("op") or "").strip().lower() in ("sleep", "nap", "rest")
        or any(
            isinstance(_a, dict)
            and (
                str(_a.get("intent") or "").strip().lower() == "rest_sleep"
                or str(_a.get("action_category") or "").strip().lower() == "rest"
                or str(_a.get("sleep_mode") or "").strip().lower() in ("sleep", "nap")
            )
            for _a in (actions or ())
        )
    )
    _skip_mins_turn = max(
        int(_time_op_turn.get("delta_minutes") or 0),
        int(_time_info_turn.get("minutes_elapsed") or 0),
        int((outcome.get("skip_minutes") or outcome.get("minutes_elapsed") or 0) if isinstance(outcome, dict) else 0),
        max(
            (int(_a.get("skip_minutes") or _a.get("wait_minutes") or 0) for _a in (actions or ()) if isinstance(_a, dict)),
            default=0,
        ),
    )
    _is_long_timeskip_turn = _skip_mins_turn >= 60
    _is_explicit_ward_expiry = bool(
        isinstance(outcome, dict) and (outcome.get("_ward_expired") or outcome.get("expire_temp_hp"))
    )

    # Synthesize fallback entry for actors with unspent MP costs, authorized OOC wards/heals, or expiring wards
    for char_entry, _ in party:
        if not isinstance(char_entry, dict) or not char_entry.get("name"):
            continue
        c_nm_low = str(char_entry["name"]).strip().lower()
        if c_nm_low in seen_co_names:
            continue
        c_uid = char_entry.get("user_id")
        spent_for_c = int(mp_already_spent.get(c_uid, 0) or 0)
        act_mp_for_c = sum(
            int(a.get("mp_spent") or 0)
            for a in (actions or [])
            if isinstance(a, dict) and not a.get("_mp_already_deducted") and _action_belongs_to_char(a, char_entry)
        )
        auth_ooc_thp = int((pre_vit.get("authorized_temp_hp_by_user") or {}).get(c_uid, 0) or 0)
        auth_ooc_hp = int((pre_vit.get("authorized_ooc_hp_by_user") or {}).get(c_uid, 0) or 0)
        auth_ooc_mp = int((pre_vit.get("consumable_mp_by_user") or {}).get(c_uid, 0) or 0)
        auth_mp_pen = int((pre_vit.get("authorized_mp_penalty_by_user") or {}).get(c_uid, 0) or 0)
        has_staged_ooc_status = bool(
            not pre_vit.get("_persisted_pre_turn")
            and isinstance(pre_vit.get("staged_ooc_status_effects"), dict)
            and c_uid in pre_vit["staged_ooc_status_effects"]
        )
        needs_temp_hp_expire = (
            (not is_combat)
            and (not _combat_vitals_auth)
            and int(char_entry.get("temp_hp", 0) or 0) > 0
            and (
                _is_rest_or_sleep_turn
                or _is_long_timeskip_turn
                or _is_explicit_ward_expiry
                or _is_ward_status_expired(char_entry)
            )
        )
        if (
            max(0, act_mp_for_c - spent_for_c) > 0
            or auth_mp_pen > 0
            or needs_temp_hp_expire
            or has_staged_ooc_status
            or (not pre_vit.get("_persisted_pre_turn") and (auth_ooc_thp > 0 or auth_ooc_hp > 0 or auth_ooc_mp > 0))
        ):
            raw_cos.append({"name": char_entry["name"], "hp_change": 0, "mp_change": 0, "gold_change": 0})
            seen_co_names.add(c_nm_low)

    for co in raw_cos:
      if not isinstance(co, dict):
          continue
      char = name_to_char.get(str(co.get("name", "")).lower())
      if not char:
          continue
      user_id = char["user_id"]
      char_actions = [a for a in (actions or []) if isinstance(a, dict) and _action_belongs_to_char(a, char)]

      try:
          hp_delta = int(co.get("hp_change", 0))
      except (ValueError, TypeError):
          hp_delta = 0

      spent = int(mp_already_spent.get(user_id, 0) or 0)
      act_mp_cost = sum(
          int(a.get("mp_spent") or 0)
          for a in char_actions
          if not a.get("_mp_already_deducted")
      )
      unspent_mp_cost = max(0, act_mp_cost - spent)
      try:
          raw_mp = int(co.get("mp_change", 0))
      except (ValueError, TypeError):
          raw_mp = 0

      if is_combat:
          if raw_mp < 0:
              mp_delta = min(0, raw_mp + spent)
          elif raw_mp == 0 and unspent_mp_cost > 0:
              mp_delta = -unspent_mp_cost
          else:
              mp_delta = raw_mp
      else:
          consumable_mp_gain = (
              0
              if pre_vit.get("_persisted_pre_turn")
              else int((pre_vit.get("consumable_mp_by_user") or {}).get(user_id, 0) or 0)
          )
          auth_mp_pen_u = int((pre_vit.get("authorized_mp_penalty_by_user") or {}).get(user_id, 0) or 0)
          pos_mp = consumable_mp_gain if consumable_mp_gain > 0 else max(0, raw_mp)
          mp_delta = pos_mp - unspent_mp_cost - auth_mp_pen_u

      try:
          gold_delta = int(co.get("gold_change", 0))
      except (ValueError, TypeError):
          gold_delta = 0
      if gold_delta > 0 and scenario_data.is_non_combat_scenario(scen_key):
          _pt_blob = " ".join(
              str((a or {}).get("label") or (a or {}).get("custom_action_text") or (a or {}).get("action_category") or "")
              for a in (char_actions or ())
              if isinstance(a, dict)
          ).lower()
          if any(tok in _pt_blob for tok in ("part-time", "part time", "shift", "allowance", "pocket money", "wage", "stipend", "odd job")):
              try:
                  from mechanics.attributes import evaluate_attribute_passives
                  from mechanics.combat.attributes import compute_effective_special_modifiers

                  _pt_inv = name_to_inv.get(str(char.get("name") or "").lower())
                  _pt_eq = [dict(i) for i in (_pt_inv or ()) if isinstance(i, dict) and (i.get("equipped") or i.get("is_equipped"))]
                  _pt_spec = compute_effective_special_modifiers(char, _pt_eq)
                  _pt_eff = _pt_spec.get("effective") or {}
                  _pt_base = char.get("_base_stats") if isinstance(char.get("_base_stats"), dict) else (_pt_spec.get("base") or {})
                  _pt_bonus = float(
                      evaluate_attribute_passives(_pt_eff, _pt_base, actor_role="player", is_non_combat=True)["non_combat_mods"].get(
                          "part_time_payout_mult_bonus", 0.0
                      ) or 0.0
                  )
                  if _pt_bonus > 0.0:
                      gold_delta = max(gold_delta, int(round(gold_delta * (1.0 + _pt_bonus))))
              except (NameError, UnboundLocalError, ImportError):
                  raise
              except Exception:
                  pass

      try:
          temp_hp_delta = int(co.get("temp_hp_change", 0))
      except (ValueError, TypeError):
          temp_hp_delta = 0

      if not is_combat:
          if pre_vit.get("_persisted_pre_turn") and hp_delta > 0:
              already_healed = int((pre_vit.get("consumable_hp_by_user") or {}).get(user_id, 0) or 0)
              if already_healed > 0:
                  hp_delta = max(0, hp_delta - already_healed)
          elif not pre_vit.get("_persisted_pre_turn"):
              ooc_hp_gain = int((pre_vit.get("authorized_ooc_hp_by_user") or {}).get(user_id, 0) or 0)
              if ooc_hp_gain > 0:
                  hp_delta = max(hp_delta, ooc_hp_gain)

          if scenario_data.is_non_combat_scenario(scen_key):
              if hp_delta < 0:
                  hp_delta = 0
          else:
              auth_hazard_dmg = int((pre_vit.get("authorized_hazard_dmg_by_user") or {}).get(user_id, 0) or 0)
              if auth_hazard_dmg == 0 and int(pre_vit.get("hp_delta", 0) or 0) < 0 and len(party) <= 1:
                  auth_hazard_dmg = int(pre_vit.get("hp_delta", 0) or 0)
              if auth_hazard_dmg == 0 and char_actions:
                  for a in char_actions:
                      c = a.get("check")
                      succ = is_check_success(c, default_if_none=True)
                      tier_str = str(
                          getattr(c, "tier", None)
                          or (c.get("tier") if isinstance(c, dict) else "")
                          or ("" if succ else "fail")
                      ).strip().lower().replace("-", "_").replace(" ", "_")
                      st = str(a.get("stat") or "").upper()
                      a_int = str(a.get("intent") or a.get("action_category") or "").lower()
                      a_lbl = str(a.get("label") or a.get("action") or "")
                      is_soc = (
                          a_int in ("dialogue", "disclosure_inquiry", "affection", "social_invite", "romantic_confession", "party_recruit", "social", "intimate")
                          or st == "CHA"
                          or is_intimate_action_label(a_lbl)
                      )
                      if (
                          tier_str in ("partial_success", "pyrrhic_success", "mixed_success", "fail", "failure", "crit_fail", "critical_failure", "critical_fail")
                          and is_physical_hazard_action(
                              st,
                              a_lbl,
                              is_combat_capable=True,
                              is_social_or_non_physical=is_soc,
                              intent=a_int,
                          )
                      ):
                          raw_req = a.get("requirement")
                          if raw_req is None and c is not None:
                              raw_req = getattr(c, "requirement", None) if not isinstance(c, dict) else c.get("requirement")
                          try:
                              req_val = max(1, int(raw_req)) if raw_req is not None else 10
                          except (TypeError, ValueError):
                              req_val = 10
                          raw_cur_hp = char.get("hp")
                          try:
                              cur_hp_val = int(raw_cur_hp) if raw_cur_hp is not None else None
                          except (TypeError, ValueError):
                              cur_hp_val = None
                          _vf_hz_max_hp = int(char.get("max_hp", 100) or 100)
                          _vf_hz_res_pct = 0.0
                          try:
                              from mechanics.combat.attributes import (
                                  calculate_combat_attributes as _calc_vf_hz_attrs,
                                  compute_actor_effective_caps as _comp_vf_hz_caps,
                              )

                              _vf_hz_inv = name_to_inv.get(str(char.get("name") or "").lower()) or ()
                              _vf_hz_eq = [it for it in _vf_hz_inv if isinstance(it, dict) and it.get("equipped")]
                              _vf_hz_max_hp, _ = _comp_vf_hz_caps(char, _vf_hz_eq, scenario=scen_key, session_id=session_id or None)
                              _vf_hz_attrs = _calc_vf_hz_attrs(char, _vf_hz_eq, scenario=scen_key, allow_non_combat=True, session_id=session_id or None)
                              _vf_hz_res_pct = max(0.0, min(0.75, float(_vf_hz_attrs.get("hazard_res", 0) or 0) / 100.0))
                          except (NameError, UnboundLocalError, ImportError):
                              raise
                          except Exception:
                              pass
                          auth_hazard_dmg -= compute_hazard_damage(
                              req_val,
                              tier_str,
                              _vf_hz_max_hp,
                              current_hp=cur_hp_val,
                              is_combat_capable=True,
                              is_social_or_non_physical=is_soc,
                              hazard_res_pct=_vf_hz_res_pct,
                          )
              if hp_delta < 0:
                  hp_delta = auth_hazard_dmg if auth_hazard_dmg < 0 else 0
              elif auth_hazard_dmg < 0:
                  hp_delta = (hp_delta + auth_hazard_dmg) if hp_delta > 0 else auth_hazard_dmg

      # Currency Closed Loop + Gamble Wager Rule (D7)
      if gold_delta < 0:
          auth_spend = 0
          if not pre_vit.get("_persisted_pre_turn"):
              auth_spend = int((pre_vit.get("authorized_gold_spend_by_user") or {}).get(user_id, 0) or 0)
          if auth_spend <= 0 and char_actions:
              for a in char_actions:
                  raw_sp = int(a.get("gold_spent") or 0)
                  if raw_sp > 0:
                      if a.get("_gold_already_deducted") or a.get("_gold_spend_blocked_on_fail"):
                          continue
                      a_sub = str(a.get("sub_intent") or "").lower()
                      a_int = str(a.get("intent") or "").lower()
                      is_gamble = a_sub == "gamble" or a_int == "gamble"
                      if is_check_success(a.get("check"), default_if_none=True) or is_gamble:
                          auth_spend += raw_sp
          if auth_spend <= 0 and isinstance(outcome, dict):
              auth_spend = max(0, int(outcome.get("_authorized_gold_spend", 0) or 0))
          gold_delta = -auth_spend if auth_spend > 0 else 0
      elif gold_delta > 0:
          auth_gain = int((pre_vit.get("authorized_gold_gain_by_user") or {}).get(user_id, 0) or 0)
          if auth_gain <= 0 and len(party) <= 1:
              auth_gain = max(0, int(pre_vit.get("gold_delta", 0) or 0))
          if auth_gain <= 0 and isinstance(outcome, dict):
              auth_gain = int(outcome.get("_combat_gold", 0) or outcome.get("_authorized_gold_gain", 0) or 0)
          if auth_gain <= 0 and char_actions:
              for a in char_actions:
                  if a.get("sub_intent") == "pickpocket" and is_check_success(a.get("check"), default_if_none=True):
                      auth_gain = 25
          gold_delta = max(0, auth_gain)

      # Non-combat Temp HP: preserve OOC wards across ordinary turns; expire ONLY on rest/sleep, time-skip >= 60m, or explicit status expiry
      if not is_combat and not _combat_vitals_auth:
          auth_thp = int((pre_vit.get("authorized_temp_hp_by_user") or {}).get(user_id, 0) or 0)
          if not pre_vit.get("_persisted_pre_turn") and auth_thp > 0:
              temp_hp_delta = max(temp_hp_delta, auth_thp)
          _should_expire_ward = (
              _is_rest_or_sleep_turn
              or _is_long_timeskip_turn
              or _is_explicit_ward_expiry
              or _is_ward_status_expired(char)
          )
          if _should_expire_ward and int(char.get("temp_hp", 0) or 0) > 0 and temp_hp_delta <= 0:
              temp_hp_delta = -int(char.get("temp_hp", 0) or 0)
          elif temp_hp_delta < 0:
              temp_hp_delta = 0

      if _combat_vitals_auth:
          _hp_delta_for_tail = 0
          _mp_delta_for_tail = 0
          _temp_hp_delta_for_tail = 0
      else:
          _hp_delta_for_tail = hp_delta
          _mp_delta_for_tail = mp_delta
          _temp_hp_delta_for_tail = temp_hp_delta
      _gold_delta_for_tail = gold_delta

      gained = co.get("items_gained", []) or []
      is_game_turn = bool(session_id and session)
      if is_game_turn:
          auth_loot_names = set()
          for itm in (outcome.get("_authorized_loot", []) or []):
              auth_loot_names.add(str(itm).strip().lower())
          for itm in (outcome.get("_pre_turn_loot", []) or []):
              auth_loot_names.add(str(itm).strip().lower())
          for itm in (outcome.get("_combat_loot", []) or []):
              auth_loot_names.add(str(itm).strip().lower())
          for itm in (pre_vit.get("loot_items_rolled", []) or []):
              auth_loot_names.add(str(itm).strip().lower())
          for rn in (outcome.get("_quest_reward_notices", []) or []):
              if isinstance(rn, dict) and rn.get("item"):
                  auth_loot_names.add(str(rn["item"]).strip().lower())

          _media_capture_kws = (
              "photo", "selfie", "picture", "snap", "camera",
              "record", "video", "film", "screenshot", "photograph",
          )
          _media_acts = char_actions if char_actions else (actions or [])
          _has_media_capture_intent = bool(isinstance(outcome, dict) and outcome.get("_pre_turn_media_captured"))
          if not _has_media_capture_intent and _media_acts:
              for _ma in _media_acts:
                  if not isinstance(_ma, dict):
                      continue
                  _ma_int = str(_ma.get("intent") or "").lower()
                  _ma_sub = str(_ma.get("sub_intent") or "").lower()
                  _ma_txt = f"{_ma.get('label') or ''} {_ma.get('custom_action_text') or ''} {_ma.get('text') or ''}".lower()
                  if (
                      _ma_int in ("media_capture", "capture_media", "take_photo", "record_video")
                      or _ma_sub in ("media_capture", "photo", "selfie", "video", "record")
                      or any(_kw in _ma_txt for _kw in _media_capture_kws)
                  ):
                      _has_media_capture_intent = True
                      break

          _media_gained_this_turn = 0
          filtered_gained = []
          for itm in gained:
              itm_low = str(itm).strip().lower()
              is_media = any(k in itm_low for k in ("photo", "selfie", "video", "snapshot", "recording", "clip"))
              if is_media and scenario_has_smartphone(scen_key):
                  if _has_media_capture_intent and _media_gained_this_turn < 1:
                      filtered_gained.append(itm)
                      _media_gained_this_turn += 1
              elif any(al in itm_low or itm_low in al for al in auth_loot_names):
                  filtered_gained.append(itm)
          gained = filtered_gained

      # Check preserved floor-drop metadata (D20) when picking up dropped items
      p_state_meta_holder = (
          (session.get("physical_state") if isinstance(session, dict) else None)
          or (db.get_session_physical_state(session_id) if session_id else None)
          or {}
      )
      dropped_meta_map = (
          p_state_meta_holder.get("dropped_item_meta")
          if isinstance(p_state_meta_holder, dict) and isinstance(p_state_meta_holder.get("dropped_item_meta"), dict)
          else {}
      )
      auth_loot_meta = (
          outcome.get("_authorized_loot_meta")
          if isinstance(outcome, dict) and isinstance(outcome.get("_authorized_loot_meta"), dict)
          else {}
      )

      for item_name in gained:
          overflow_meta = None
          is_media = any(k in item_name.lower() for k in ("photo", "selfie", "video", "snapshot", "recording", "clip"))
          if is_media and scenario_has_smartphone(scen_key):
              from mechanics.items import create_digital_media_item
              m_type = "video" if "video" in item_name.lower() or "clip" in item_name.lower() else "photo"
              caption = outcome.get("outcome_narrative", "").split("\n")[0][:250] or item_name
              added_id = create_digital_media_item(
                  user_id,
                  item_name,
                  m_type,
                  caption,
                  subject=session.get("current_location", "Local Area"),
                  tags=["misc", "digital", "story"],
                  session_id=session_id,
                  character_id=char.get("id") if isinstance(char, dict) else None,
              )
              gain_lbl = item_name
          else:
              itm_meta_key = str(item_name).strip().lower()
              restored_meta = (dropped_meta_map.pop(itm_meta_key, None) if isinstance(dropped_meta_map, dict) else None) or auth_loot_meta.get(itm_meta_key)
              if isinstance(restored_meta, dict) and restored_meta.get("name"):
                  gain_lbl = str(restored_meta["name"])
                  overflow_meta = {
                      "name": gain_lbl,
                      "item_type": str(restored_meta.get("item_type") or "Misc"),
                      "effect": str(restored_meta.get("effect") or ""),
                      "slot_cost": int(restored_meta.get("slot_cost", 1) if restored_meta.get("slot_cost") is not None else 1),
                  }
                  added_id = db.add_item(
                      user_id=user_id,
                      name=gain_lbl,
                      item_type=overflow_meta["item_type"],
                      effect=overflow_meta["effect"],
                      slot_cost=overflow_meta["slot_cost"],
                  )
                  if added_id is not None and session_id and isinstance(p_state_meta_holder, dict):
                      try:
                          db.update_session_physical_state(session_id, p_state_meta_holder)
                      except Exception:
                          pass
              else:
                  from mechanics.items import classify_and_enrich_ad_hoc_item
                  enriched = classify_and_enrich_ad_hoc_item(item_name, scen_key)
                  gain_lbl = enriched["name"]
                  overflow_meta = {
                      "name": gain_lbl,
                      "item_type": str(enriched.get("item_type") or "Misc"),
                      "effect": str(enriched.get("effect") or ""),
                      "slot_cost": int(enriched.get("slot_cost", 1) if enriched.get("slot_cost") is not None else 1),
                  }
                  added_id = db.add_item(
                      user_id=user_id,
                      name=enriched["name"],
                      item_type=enriched["item_type"],
                      effect=enriched["effect"],
                      slot_cost=enriched.get("slot_cost", 1)
                  )
          if added_id is not None:
              items_gained_by_user.setdefault(user_id, []).append(gain_lbl)
          else:
              p_state = (db.get_session_physical_state(session_id) if session_id else None) or (
                  session.get("physical_state") if isinstance(session, dict) else {}
              ) or {}
              dropped_items = p_state.setdefault("dropped_items", [])
              if gain_lbl not in dropped_items:
                  dropped_items.append(gain_lbl)
              if len(dropped_items) > 10:
                  del dropped_items[:-10]
              if isinstance(overflow_meta, dict) and overflow_meta.get("name"):
                  p_state.setdefault("dropped_item_meta", {})[gain_lbl.lower()] = overflow_meta
              if isinstance(session, dict):
                  session["physical_state"] = p_state
              if session_id:
                  try:
                      db.update_session_physical_state(session_id, p_state)
                  except Exception:
                      pass
              items_gained_by_user.setdefault(user_id, []).append(f"{gain_lbl} (Lost: Inventory Full! Dropped to ground)")

      lost_items = co.get("items_lost", []) or []
      auth_lost = set()
      already_removed_for_user = list(already_removed_consumable_names_by_uid.get(user_id, []))
      for itm in (pre_vit.get("consumed_items", []) or outcome.get("_pre_turn_consumed", []) or []):
          if isinstance(itm, dict):
              nm_c = str(itm.get("item_name", "")).strip().lower()
              if nm_c and nm_c not in already_removed_for_user:
                  auth_lost.add(nm_c)
          else:
              nm_c = str(itm).strip().lower()
              if nm_c and nm_c not in already_removed_for_user:
                  auth_lost.add(nm_c)
      for itm in (pre_vit.get("gifted_items", []) or outcome.get("_pre_turn_gifted", []) or []):
          if isinstance(itm, dict):
              auth_lost.add(str(itm.get("item_name", "")).strip().lower())
          else:
              auth_lost.add(str(itm).strip().lower())
      for itm in (outcome.get("_authorized_items_lost", []) or []):
          auth_lost.add(str(itm).strip().lower())

      filtered_lost = []
      for itm in lost_items:
          itm_low = str(itm).strip().lower()
          if itm_low in already_removed_for_user:
              already_removed_for_user.remove(itm_low)
              continue
          if any(al in itm_low or itm_low in al for al in auth_lost):
              filtered_lost.append(itm)
      lost_items = filtered_lost

      for item_name in lost_items:
          db.remove_item_by_name(user_id, item_name)
  
      status_raw = co.get("status_effects", []) or []
      if not isinstance(status_raw, list):
          status_raw = [status_raw] if status_raw else []

      # Preserve active timed status effects on character (like Aroused [N turns] or timed Imbue dicts)
      char_status = char.get("status_effects", []) if isinstance(char, dict) else []
      if isinstance(char_status, str):
          try:
              char_status = json.loads(char_status)
          except Exception:
              char_status = [char_status] if char_status else []
      elif not isinstance(char_status, list):
          char_status = []

      staged_ooc_st_map = pre_vit.get("staged_ooc_status_effects") if isinstance(pre_vit.get("staged_ooc_status_effects"), dict) else {}
      staged_ooc_cl_map = pre_vit.get("staged_ooc_cleansed_by_user") if isinstance(pre_vit.get("staged_ooc_cleansed_by_user"), dict) else {}
      if not pre_vit.get("_persisted_pre_turn") and user_id in staged_ooc_st_map and isinstance(staged_ooc_st_map[user_id], list):
          char_status = list(staged_ooc_st_map[user_id])
          cleansed_names = set(staged_ooc_cl_map.get(user_id) or ())
          if cleansed_names:
              status_raw = [
                  s for s in status_raw
                  if _status_effect_text(s).strip().lower() not in cleansed_names
              ]
          for ooc_s in char_status:
              if isinstance(ooc_s, dict):
                  ooc_nm = str(ooc_s.get("name") or "").strip().lower()
                  if ooc_nm:
                      status_raw = [
                          s for s in status_raw
                          if not (
                              (isinstance(s, dict) and str(s.get("name") or "").strip().lower() == ooc_nm)
                              or (isinstance(s, str) and ooc_nm in s.lower())
                          )
                      ]
                      status_raw.append(ooc_s)
              elif isinstance(ooc_s, str) and ooc_s.strip():
                  if not any(ooc_s.strip().lower() == _status_effect_text(s).strip().lower() for s in status_raw):
                      status_raw.append(ooc_s)

      _persistent_ooc_cats = ("meal", "drink", "social", "intimate", "weather")
      _persistent_slots = ("meal", "drink", "elixir", "coating", "narrative")
      _had_meal_or_drink_before = False
      for cs in char_status:
          if isinstance(cs, dict):
              cs_meta = cs.get("metadata") if isinstance(cs.get("metadata"), dict) else {}
              cs_cat = str(cs.get("category") or "").strip().lower()
              cs_slot = str(cs_meta.get("consumable_slot") or "").strip().lower()
              if cs_cat in ("meal", "drink") or cs_slot in ("meal", "drink"):
                  _had_meal_or_drink_before = True
              if (
                  cs_meta.get("expires_at_minute") is not None
                  or cs_cat in _persistent_ooc_cats
                  or cs_slot in _persistent_slots
                  or bool(cs_meta.get("is_weapon_coating"))
              ):
                  cs_nm = re.sub(r"\s*\[.*?\]", "", str(cs.get("name") or "")).strip().lower()
                  if cs_nm and not any(
                      (
                          isinstance(s, dict)
                          and re.sub(r"\s*\[.*?\]", "", str(s.get("name") or "")).strip().lower() == cs_nm
                      )
                      for s in status_raw
                  ):
                      status_raw = [
                          s for s in status_raw
                          if not (
                              isinstance(s, str)
                              and re.sub(r"\s*\[.*?\]", "", s).strip().lower() == cs_nm
                          )
                      ]
                      status_raw.append(cs)
          elif isinstance(cs, str) and cs.strip():
              if re.search(r"\[\d+\s*(?:turns?|min)\]", cs, re.IGNORECASE):
                  base_name = re.sub(r"\s*\[\d+\s*(?:turns?|min)\]", "", cs).strip().lower()
                  if not any(base_name in _status_effect_text(s).lower() for s in status_raw):
                      status_raw.append(cs)

      from content.character_data import sanitize_status_effects
      cleaned_status = sanitize_status_effects(status_raw)
      _had_meal_or_drink_expired = False
      if isinstance(session, dict) and (session.get("current_day") is not None or session.get("current_minute") is not None):
          _st_day = max(1, int(session.get("current_day") or 1))
          _st_min = int(session.get("current_minute") or 0) % 1440
          _st_now_abs_1b = (_st_day * 1440) + _st_min
          _st_now_abs_0b = ((_st_day - 1) * 1440) + _st_min
          _non_expired: list[Any] = []
          for _cs_entry in cleaned_status:
              if isinstance(_cs_entry, dict) and _is_status_expired_against_clock(_cs_entry, _st_now_abs_0b, _st_now_abs_1b):
                  _em = _cs_entry.get("metadata") if isinstance(_cs_entry.get("metadata"), dict) else {}
                  _ec = str(_cs_entry.get("category") or "").strip().lower()
                  _es = str(_em.get("consumable_slot") or "").strip().lower()
                  if _ec in ("meal", "drink") or _es in ("meal", "drink"):
                      _had_meal_or_drink_expired = True
                  continue
              _non_expired.append(_cs_entry)
          cleaned_status = _non_expired

      _explicit_sleep_mode = str(
          _sleep_info_turn.get("sleep_mode")
          or _sleep_info_turn.get("mode")
          or _time_op_turn.get("sleep_mode")
          or ""
      ).strip().lower()
      _action_sleep_modes = [
          str(_a.get("sleep_mode") or "").strip().lower()
          for _a in (actions or ())
          if isinstance(_a, dict) and str(_a.get("sleep_mode") or "").strip()
      ]
      _is_full_sleep_turn = bool(
          _explicit_sleep_mode == "sleep"
          or (
              not _explicit_sleep_mode
              and (
                  "sleep" in _action_sleep_modes
                  or (not _action_sleep_modes and str(_time_op_turn.get("op") or "").strip().lower() == "sleep")
              )
          )
      )
      if _is_full_sleep_turn:
          _full_sleep_clear_names = {"tipsy", "drunk", "drowsy", "study fatigue", "mental burnout", "aroused"}
          cleaned_status = [
              _s for _s in cleaned_status
              if re.sub(r"\s*\[.*?\]", "", _status_effect_text(_s)).strip().lower() not in _full_sleep_clear_names
          ]

      if not is_combat:
          # Category- and expiry-aware OOC retention: preserve Meals, Drinks, social/intimate/weather,
          # Aroused, and future-expiry statuses; purge turn-only combat buffs/stances.
          _ooc_kept: list[Any] = []
          for _s in cleaned_status:
              if isinstance(_s, dict):
                  _s_meta = _s.get("metadata") if isinstance(_s.get("metadata"), dict) else {}
                  _s_cat = str(_s.get("category") or "").strip().lower()
                  _s_name_low = str(_s.get("name") or "").strip().lower()
                  _s_dur_type = str(_s.get("duration_type") or "").strip().lower()
                  if _s_meta.get("expires_at_minute") is not None:
                      _ooc_kept.append(_s)
                      continue
                  if _s_cat in _persistent_ooc_cats or "aroused" in _s_name_low:
                      _ooc_kept.append(_s)
                      continue
                  if _s_dur_type == "turns" and _s_cat in ("buff", "stance", "combat", ""):
                      continue
                  _s_txt = _status_effect_text(_s)
                  if any(k in _s_txt for k in ("Iron Skin", "Aegis Warding", "Combat Booster", "Quickstep", "DT]", "DR]", "% ATK]", "% EVA]")):
                      continue
                  _ooc_kept.append(_s)
              else:
                  _s_txt = _status_effect_text(_s)
                  if (
                      not any(k in _s_txt for k in ("Iron Skin", "Aegis Warding", "Combat Booster", "Quickstep", "DT]", "DR]", "% ATK]", "% EVA]"))
                      and not (re.search(r"\[\d+\s*(?:turns?|min|turn)\]", _s_txt, re.IGNORECASE) and "aroused" not in _s_txt.lower())
                  ):
                      _ooc_kept.append(_s)
          cleaned_status = _ooc_kept

      _has_meal_or_drink_now = any(
          isinstance(_s, dict)
          and (
              str(_s.get("category") or "").strip().lower() in ("meal", "drink")
              or str((_s.get("metadata") or {}).get("consumable_slot") or "").strip().lower() in ("meal", "drink")
          )
          for _s in cleaned_status
      )
      _meal_or_drink_dropped = _had_meal_or_drink_expired or (_had_meal_or_drink_before and not _has_meal_or_drink_now)

      # Refractory & Climax Cleanse: If in refractory recovery or spent, purge lingering Aroused and Breathless
      try:
          from mechanics.intimacy.intimate_excitement import is_in_refractory_cooldown, format_partner_recovery_status_tag
          sess_row = session if isinstance(session, dict) and session else (db.get_session(session_id) if session_id else {})
          p_state = (db.get_session_physical_state(session_id) if session_id else None) or (sess_row.get("physical_state") if isinstance(sess_row, dict) else {})
          in_refr_check, refr_mins_check = is_in_refractory_cooldown(sess_row or {}, p_state or {})
          p_exc = (p_state or {}).get("excitement") if isinstance(p_state, dict) else {}
          p_climax_st = (p_state or {}).get("climax_state") if isinstance(p_state, dict) else {}
          lead_user_id = (party[0][0]["user_id"] if isinstance(party[0], (tuple, list)) else party[0].get("user_id")) if party else None
          is_lead_player = (user_id == lead_user_id) if lead_user_id is not None else True
          if is_lead_player:
              if isinstance(p_exc, dict) and p_exc.get("player_in_refractory") is not None:
                  char_climaxed_flag = bool(p_exc.get("player_in_refractory"))
              else:
                  char_climaxed_flag = p_climax_st.get("player_climaxed", True) if isinstance(p_climax_st, dict) and p_climax_st else True
          else:
              part_climax_map = {
                  **(p_climax_st.get("partner_climaxes") or {}),
                  **(p_exc.get("refractory_partners") or {})
              }
              c_name = char.get("name", "") if isinstance(char, dict) else ""
              from mechanics.characters.physical_state import match_actor_key
              m_k = match_actor_key(c_name, part_climax_map) if part_climax_map else ""
              char_climaxed_flag = bool(part_climax_map.get(m_k or c_name, False) or p_climax_st.get("partner_climaxed", False))

          if in_refr_check and refr_mins_check > 0 and char_climaxed_flag:
              char_gen = char.get("gender", "Male") if isinstance(char, dict) else "Male"
              refr_tag = format_partner_recovery_status_tag(refr_mins_check, char_gen)
              cleaned_status = [
                  s for s in cleaned_status
                  if not any(k in _status_effect_text(s).lower() for k in ("aroused", "breathless", "spent"))
                  and not any(k in _status_effect_text(s).lower() for k in ("refractory", "satisfied"))
              ]
              cleaned_status.append(refr_tag)
          else:
              cleaned_status = [
                  s for s in cleaned_status
                  if not any(k in _status_effect_text(s).lower() for k in ("refractory", "satisfied"))
              ]
      except Exception:
          pass

      if any(k in _status_effect_text(s).lower() for s in (status_raw or []) + (cleaned_status or []) for k in ("recovering", "exhausted")):
          # Character was revived or recovering from party defeat: purge trauma/combat debuffs and turn counters
          cleaned_status = [
              s for s in cleaned_status
              if not any(k in _status_effect_text(s).lower() for k in ("bleed", "poison", "burn", "torn", "scorched", "stun", "frozen", "shock", "bruised"))
              and not re.search(r"\[\d+\s*turns?\]", _status_effect_text(s), re.IGNORECASE)
          ]
          if not any("exhausted" in _status_effect_text(s).lower() or "recovering" in _status_effect_text(s).lower() for s in cleaned_status):
              cleaned_status.append("Exhausted / Recovering")
      _pre_soc_chk = (outcome.get("_pre_turn_social") if isinstance(outcome, dict) else None) or (
          session.get("_pre_turn_social_res") if isinstance(session, dict) else None
      ) or {}
      _has_delayed_gold_deduct = isinstance(_pre_soc_chk, dict) and (
          any(
              isinstance(_op, dict) and int(_op.get("gold_deduct_amount") or 0) > 0
              for _op in (_pre_soc_chk.get("staged_commitment_ops") or [])
          )
          or any(
              isinstance(_op, dict)
              and str(_op.get("action_subtype") or _op.get("sub_intent") or "").strip().lower() == "hush_bribe"
              and int(_op.get("hush_gold") or _op.get("gold_spent") or 0) > 0
              for _op in (_pre_soc_chk.get("epistemic_actions") or [])
          )
      )
      def _status_has_max_cap_modifier(entry: Any) -> bool:
          if not isinstance(entry, dict):
              return False
          meta_c = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
          mods_c = meta_c.get("modifiers") if isinstance(meta_c.get("modifiers"), dict) else {}
          return any(
              mods_c.get(k) not in (None, 0, 0.0, "")
              for k in ("max_hp_bonus", "max_hp_bonus_pct", "max_mp_bonus", "max_mp_bonus_pct")
          )

      _has_max_cap_modifier_now = any(_status_has_max_cap_modifier(_s) for _s in cleaned_status)
      _eq_for_clamp: list[dict] = []
      if isinstance(char, dict):
          _party_inv = name_to_inv.get(str(char.get("name") or "").lower())
          if isinstance(_party_inv, (list, tuple)) and _party_inv:
              _eq_for_clamp = [v for v in _party_inv if isinstance(v, dict) and v.get("equipped")]
          elif user_id and session_id:
              _eq_map = db.call_with_supported_kwargs(
                  db.get_equipment,
                  user_id,
                  char=char,
                  session_id=session_id,
              ) or {}
              _eq_for_clamp = [v for v in _eq_map.values() if isinstance(v, dict)]
      _needs_effective_cap = bool(
          _meal_or_drink_dropped or _has_meal_or_drink_now or _has_max_cap_modifier_now or _eq_for_clamp
      )
      _eff_cap_hp_clamp: int | None = None
      _eff_cap_mp_clamp: int | None = None
      if _needs_effective_cap and isinstance(char, dict):
          try:
              from mechanics.combat.attributes import compute_actor_effective_caps

              _eff_cap_hp_clamp, _eff_cap_mp_clamp = compute_actor_effective_caps(
                  {**char, "status_effects": list(cleaned_status)},
                  _eq_for_clamp,
                  scenario=scen_key,
                  session_id=session_id,
              )
          except (NameError, UnboundLocalError, ImportError):
              raise
          except Exception:
              _eff_cap_hp_clamp = max(1, int(char.get("max_hp") or 1))
              _eff_cap_mp_clamp = max(0, int(char.get("max_mp") or 0))

      _can_defer_vitals = (
          deferred_tail_writes is not None
          and not _combat_vitals_auth
          and not _needs_effective_cap
          and not scenario_data.is_anomalous_incursions_scenario(scen_key)
          and not _has_delayed_gold_deduct
          and not any(
              isinstance(_va, dict) and str(_va.get("intent") or "").strip().lower() == "party_recruit"
              for _va in (actions or ())
          )
      )
      _did_defer_vitals = False
      if _can_defer_vitals and isinstance(char, dict) and char.get("id"):
          _cur_thp_v = int(char.get("temp_hp", 0) or 0)
          _cur_hp_v = int(char.get("hp", 0) or 0)
          _cur_max_hp_v = int(char.get("max_hp", 100) or 100)
          _cur_mp_v = int(char.get("mp", 0) or 0)
          _cur_max_mp_v = int(char.get("max_mp", 50) or 50)
          _cur_gold_v = int(char.get("gold", 0) or 0)
          if _hp_delta_for_tail < 0:
              _dmg_v = abs(_hp_delta_for_tail)
              if _cur_thp_v >= _dmg_v:
                  _proj_thp = _cur_thp_v - _dmg_v
                  _proj_hp = _cur_hp_v
              else:
                  _rem_v = _dmg_v - _cur_thp_v
                  _proj_thp = 0
                  _proj_hp = max(0, min(_cur_max_hp_v, _cur_hp_v - _rem_v))
          else:
              _proj_thp = _cur_thp_v
              _proj_hp = max(0, min(_cur_max_hp_v, _cur_hp_v + _hp_delta_for_tail))
          if _temp_hp_delta_for_tail != 0:
              if _temp_hp_delta_for_tail > 0:
                  _proj_thp = max(_cur_thp_v, _temp_hp_delta_for_tail)
              else:
                  _proj_thp = max(0, _proj_thp + _temp_hp_delta_for_tail)
          _proj_mp = max(0, min(_cur_max_mp_v, _cur_mp_v + _mp_delta_for_tail))
          _proj_gold = max(0, _cur_gold_v + _gold_delta_for_tail)
          if _proj_hp > 0:
              _did_defer_vitals = True
              _pre_char_copy = dict(char)
              char["status_effects"] = list(cleaned_status)
              char["hp"] = _proj_hp
              char["temp_hp"] = _proj_thp
              char["mp"] = _proj_mp
              char["gold"] = _proj_gold
              co["status_effects"] = list(cleaned_status)
              deferred_tail_writes.append(
                  ("vitals_status", (user_id, list(cleaned_status), session_id, char.get("id")))
              )
              if (
                  (_proj_hp, _proj_thp, _proj_mp, _proj_gold) != (_cur_hp_v, _cur_thp_v, _cur_mp_v, _cur_gold_v)
                  or any(_d != 0 for _d in (_hp_delta_for_tail, _mp_delta_for_tail, _gold_delta_for_tail, _temp_hp_delta_for_tail))
              ):
                  deferred_tail_writes.append((
                      "vitals_hp_mp",
                      (
                          user_id,
                          _hp_delta_for_tail,
                          _mp_delta_for_tail,
                          _gold_delta_for_tail,
                          _temp_hp_delta_for_tail,
                          session_id,
                          char.get("id"),
                          _pre_char_copy,
                      ),
                  ))
      _char_alive_for_regen = True
      if not _did_defer_vitals:
          db.set_status_effects(user_id, cleaned_status, session_id=session_id, character_id=char.get("id"))
          if isinstance(char, dict):
              char["status_effects"] = list(cleaned_status)
          co["status_effects"] = list(cleaned_status)
          updated_vit_char = db.apply_hp_mp_delta(
              user_id,
              _hp_delta_for_tail,
              _mp_delta_for_tail,
              _gold_delta_for_tail,
              _temp_hp_delta_for_tail,
              character_id=char.get("id"),
              session_id=session_id,
              effective_max_hp=_eff_cap_hp_clamp,
              effective_max_mp=_eff_cap_mp_clamp,
          )
          if isinstance(char, dict) and isinstance(updated_vit_char, dict):
              _vit_sync_keys = ("gold",) if _combat_vitals_auth else ("hp", "mp", "gold", "temp_hp")
              for _vk in _vit_sync_keys:
                  if _vk in updated_vit_char:
                      char[_vk] = updated_vit_char[_vk]
          _char_alive_for_regen = bool(
              isinstance(updated_vit_char, dict) and int(updated_vit_char.get("hp", 0) or 0) > 0
          )
      if not is_combat and not _combat_vitals_auth and _char_alive_for_regen:
          if _needs_effective_cap:
              _regen_char = db.call_with_supported_kwargs(
                  db.apply_turn_regen,
                  user_id,
                  session_id=session_id,
                  character_id=char.get("id"),
                  char=char,
                  effective_max_hp=_eff_cap_hp_clamp,
                  effective_max_mp=_eff_cap_mp_clamp,
              )
              if isinstance(char, dict) and isinstance(_regen_char, dict):
                  for _vk in ("hp", "mp", "gold", "temp_hp"):
                      if _vk in _regen_char:
                          char[_vk] = _regen_char[_vk]
          elif deferred_regen_targets is not None:
              deferred_regen_targets.append((user_id, session_id, char.get("id")))
          else:
              db.apply_turn_regen(user_id, session_id=session_id, character_id=char.get("id"))

def _reduce_factions(session_id: int, session: dict, outcome: dict, party: list, first_char_id: int):
    """Extracted Phase 2B Reducer for Faction Discoveries and Promotions."""
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    if is_session_in_combat_sim(session) or is_session_in_desire_room(session):
        return
    from content.scenario_data import is_mechanic_enabled
    _faction_scen_key = session.get("scenario", "fantasy") if session else "fantasy"
    from mechanics.social.factions.factions_engine import infer_default_hq_location
  
    faction_updates_list = [
        dict(f) for f in (outcome.get("faction_updates", []) or [])
        if isinstance(f, dict)
    ]
  
    # Auto-detect faction discovery when player interacts with an affiliated contact
    for ru in outcome.get("relationship_updates", []) or []:
        if not isinstance(ru, dict):
            continue
        c_name = str(ru.get("name") or ru.get("npc_name") or "").strip()
        if not c_name:
            continue
        c = db.get_contact(session_id, c_name, first_char_id) or db.get_contact(session_id, c_name.lower().replace(" ", "_"))
        if c:
            b = c.get("basic_info") or {}
            c_fac = str(b.get("faction") or b.get("faction_affiliation") or b.get("club") or c.get("faction") or "").strip()
            if c_fac and c_fac.lower() not in ("none", "unaligned", ""):
                existing_fnames = [str(f.get("faction_name") or f.get("name") or "").lower() for f in faction_updates_list]
                if c_fac.lower() in existing_fnames:
                    continue
                old_score = int(c.get("relationship_score", c.get("score", 0)) or 0)
                ru_delta = int(ru.get("delta_score", 0) or 0)
                new_score = old_score + ru_delta
  
                # One-time Friend milestone endorsement (+5 Rep when crossing 30 Affinity)
                if old_score < 30 and new_score >= 30:
                    if c_fac.lower() not in existing_fnames:
                        faction_updates_list.append({
                            "faction_name": c_fac,
                            "delta_score": 5,
                            "notes": f"Milestone endorsement from {c_name} (Reached Friend status)."
                        })
                elif not db.get_faction(session_id, c_fac):
                    # Auto-discover unseeded faction at Neutral 0 Rep
                    if c_fac.lower() not in existing_fnames:
                        faction_updates_list.append({
                            "faction_name": c_fac,
                            "delta_score": 0,
                            "notes": f"Introduced via {c_name}."
                        })
  
    newly_discovered_factions = []
  
    for fac in faction_updates_list:
        fname = fac.get("faction_name") or fac.get("name")
        if not fname:
            continue
        delta = int(fac.get("delta_score") or 0)
        # Clamp delta to -20/+20 to prevent LLM exploits
        delta = max(-20, min(20, delta))
  
        proper_template = guess_hierarchy_template(fname, _faction_scen_key)
        faction_row = db.get_faction(session_id, fname)
        is_brand_new = (faction_row is None)
        if is_brand_new and scenario_data.is_anomalous_incursions_scenario(_faction_scen_key):
            continue
  
        if faction_row:
            current_tmpl = faction_row.get("hierarchy_template")
            if current_tmpl == "guild" and proper_template != "guild":
                template = proper_template
            else:
                template = current_tmpl or proper_template
            hq_loc = faction_row.get("hq_location_id") or infer_default_hq_location(fname, _faction_scen_key)
        else:
            template = proper_template
            hq_loc = fac.get("hq_location_id") or infer_default_hq_location(fname, _faction_scen_key)
  
        # Provision dedicated Tier 2 HQ location and Tier 3 sub-areas in SQLite
        from mechanics.world.locations import provision_faction_hq_tier2_location
        hq_loc = provision_faction_hq_tier2_location(session_id, fname, _faction_scen_key, hq_loc)
  
        if is_brand_new:
            newly_discovered_factions.append({
                "name": fname,
                "hq": hq_loc,
                "template": template
            })
  
        upserted = db.upsert_faction(
            session_id=session_id,
            name=fname,
            delta_score=delta,
            notes=fac.get("notes", ""),
            hierarchy_template=template,
            category=template,
            hq_location_id=hq_loc,
        )
        # Lazy leadership roster generation on first discovery or roster upgrade
        faction_row = db.get_faction(session_id, upserted.get("faction_id", fname))
        if faction_row:
            existing_roster = faction_row.get("leadership_roster") or []
            if not existing_roster:
                roster = generate_procedural_leadership_roster(fname, template, _faction_scen_key)
                db.upsert_faction(
                    session_id=session_id,
                    name=fname,
                    delta_score=0,
                    hierarchy_template=template,
                    leadership_roster=roster,
                    category=template,
                    hq_location_id=hq_loc,
                )
            elif faction_row.get("hierarchy_template") != template or (existing_roster and existing_roster[0].get("title") == "Guildmaster" and template != "guild"):
                # Update existing roster titles to match new template
                for r in existing_roster:
                    r["title"] = get_rank_title(template, r.get("rank", 1))
                db.upsert_faction(
                    session_id=session_id,
                    name=fname,
                    delta_score=0,
                    hierarchy_template=template,
                    leadership_roster=existing_roster,
                    category=template,
                )
        # -----------------------------------------------------------------------
        # Diplomatic Ripple: propagate reputation changes to rivals and allies.
        # Guarded by `_is_ripple=True` on secondary updates to prevent cascades.
        # -----------------------------------------------------------------------
        if delta != 0 and not fac.get("_is_ripple"):
            # Re-fetch the freshest faction row (post-upsert) to get allies/rivals
            updated_fac_row = db.get_faction(session_id, fname)
            if updated_fac_row:
                rival_ids  = updated_fac_row.get("rival_faction_ids", []) or []
                ally_ids   = updated_fac_row.get("allied_faction_ids", []) or []
  
                if delta > 0:
                    # Gain with A → lose with rivals (30%), gain with allies (30%)
                    rival_delta = -max(1, round(abs(delta) * 0.30))
                    ally_delta  =  max(1, round(abs(delta) * 0.30))
                else:
                    # Lose with A → gain small amount with rivals (20%)
                    rival_delta = max(1, round(abs(delta) * 0.20))
                    ally_delta  = 0   # suffering doesn't automatically help allies
  
                for rid in rival_ids:
                    rival = db.get_faction(session_id, rid)
                    if rival:
                        db.upsert_faction(
                            session_id=session_id,
                            name=rival["name"],
                            delta_score=rival_delta,
                        )
  
                for aid in ally_ids:
                    ally = db.get_faction(session_id, aid)
                    if ally and ally_delta != 0:
                        db.upsert_faction(
                            session_id=session_id,
                            name=ally["name"],
                            delta_score=ally_delta,
                        )
  
    outcome["faction_updates"] = faction_updates_list
    if newly_discovered_factions:
        outcome["_newly_discovered_factions"] = newly_discovered_factions
    if session_id and faction_updates_list:
        for _fu in faction_updates_list:
            _fu_id = str((_fu or {}).get("faction_id") or "").strip().lower()
            if not _fu_id:
                _fu_nm = str((_fu or {}).get("faction_name") or (_fu or {}).get("name") or "").strip()
                if _fu_nm:
                    _fu_row = db.get_faction(int(session_id), _fu_nm)
                    _fu_id = str((_fu_row or {}).get("faction_id") or "").strip().lower()
            if _fu_id in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul"):
                from mechanics.world.locations.spirit_realm.folklore_spirit_realm import maybe_grant_spirit_guest_cottage
                _fu_vk = (
                    "kitsune"
                    if _fu_id == "faction_spirit_kitsune"
                    else ("bunian" if _fu_id == "faction_spirit_bunian" else "ghoul")
                )
                maybe_grant_spirit_guest_cottage(int(session_id), _fu_vk)
  
    if session_id and is_mechanic_enabled(_faction_scen_key, "faction_reputation"):
        try:
            from mechanics.social.factions.factions_engine import sync_faction_rosters_with_contacts
            sync_faction_rosters_with_contacts(session_id)
        except Exception:
            pass
  
    # Handle faction promotion result from pre-turn engine or LLM
    faction_promotion_result = outcome.get("faction_promotion_result", "")
    if faction_promotion_result == "success" and not scenario_data.is_anomalous_incursions_scenario(_faction_scen_key):
        # Pull pending promotion info from session state (set when trial was initiated)
        pending = (session or {}).get("pending_promotion", {})
        if pending:
            promo_faction_id = pending.get("faction_id", "")
            promo_target_rank = int(pending.get("target_rank") or 1)
            promo_player_name = pending.get("player_name", "")
            promo_template = pending.get("template", "default")
            if promo_faction_id and promo_player_name and first_char_id:
                faction_row = db.get_faction(session_id, promo_faction_id)
                if faction_row:
                    roster = faction_row.get("leadership_roster", [])
                    promo_day = int((session or {}).get("current_day") or 1)
                    promo_turn = max(1, int((session or {}).get("turn_count") or 1))
                    promote_player_in_roster(
                        roster,
                        promo_player_name,
                        promo_target_rank,
                        promo_template,
                        session_id=session_id,
                        faction_id=promo_faction_id,
                        current_day=promo_day,
                        turn_number=promo_turn,
                        scen_key=_faction_scen_key,
                    )
                    new_title = get_rank_title(promo_template, promo_target_rank)
                    db.set_character_faction_membership(first_char_id, promo_faction_id, promo_target_rank, new_title)
            if isinstance(session, dict):
                session["pending_promotion"] = None
            db.update_session(session_id, extra={"pending_promotion": None})
    elif faction_promotion_result == "failed":
        if (session or {}).get("pending_promotion"):
            if isinstance(session, dict):
                session["pending_promotion"] = None
            db.update_session(session_id, extra={"pending_promotion": None})
