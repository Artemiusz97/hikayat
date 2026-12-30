"""Pre-turn deterministic intimacy resolution, garment displacement, and narrator directives.

Belongs here: pre-LLM action classification, clothing layer displacement, pre-turn excitement step, and stage directives.
Does not belong here: FastAPI route handling (`api/`) or direct LLM calls (`llm_client/`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import db

from .choice_guards import (
    apply_layered_undress_action,
    determine_clothing_exposure_roles,
    extract_blocking_garment_label,
    format_clothing_barrier_directive,
    format_clothing_redress_directive,
    format_micro_spatial_transition_directive,
    infer_last_act_from_state,
    resolve_contact_surface,
    resolve_scene_position,
    sync_actor_postures_from_scene_position,
)
from .classifier import classify_intimate_act
from .engine import (
    compute_excitement_step,
    compute_post_climax_reset_meter,
    infer_stage_from_action,
    is_partner_romantically_receptive,
    transition_intimacy_stage,
)
from .refractory_display import is_in_refractory_cooldown
from mechanics.social.drives.constants import STAGE_KEY_MAP, STAGE_ORDER
from mechanics.social.drives.wants import normalize_stage_code


def _build_climax_directives(
    player_name: str,
    excitement_res: Dict[str, Any],
    physical_state: Dict[str, Any],
    *,
    male_refr_active: bool = False,
) -> List[str]:
    """Build qualitative, zero-digit climax directives (unified for mutual climax, distinct for repeat peaks)."""
    if not isinstance(excitement_res, dict):
        return []
    out: List[str] = []
    pl_new_clim = (
        bool(excitement_res["player_newly_climaxed"])
        if "player_newly_climaxed" in excitement_res
        else bool(excitement_res.get("player_climaxed"))
    )
    pl_active_clim = bool(pl_new_clim and not male_refr_active)
    newly_c_partners = (
        list(excitement_res["newly_climaxed_partners"])
        if "newly_climaxed_partners" in excitement_res
        else (
            [k for k, v in (excitement_res.get("partner_climaxes") or {}).items() if v]
            if excitement_res.get("partner_climaxed")
            else []
        )
    )
    exc_actors = (
        (physical_state.get("excitement") or {}).get("actors")
        if isinstance(physical_state, dict) and isinstance(physical_state.get("excitement"), dict)
        else {}
    ) or {}
    repeat_partners: List[str] = []
    for nm in newly_c_partners:
        nm_low = str(nm or "").strip().lower()
        for ak, av in exc_actors.items():
            if isinstance(av, dict) and str(ak or "").strip().lower() == nm_low:
                if int(av.get("climaxes_count", 0) or 0) >= 2:
                    repeat_partners.append(nm)
                break
    repeat_note = ""
    if repeat_partners:
        rep_str = ", ".join(repeat_partners)
        repeat_note = (
            f" Emphasize that {rep_str} is swept over a sharper, hypersensitive repeat peak built atop lingering aftershocks."
        )

    if pl_active_clim and newly_c_partners:
        p_clim_str = ", ".join(newly_c_partners)
        out.append(
            f"[MANDATORY MUTUAL CLIMAX DIRECTIVE]: Both {player_name} and {p_clim_str} have deterministically reached climax together in this beat. "
            f"Narrate BOTH {player_name}'s release AND {p_clim_str}'s peak vividly and authentically—never omit the player character's climax.{repeat_note}"
        )
    elif pl_active_clim:
        out.append(
            f"[MANDATORY CLIMAX DIRECTIVE]: Player character {player_name} has deterministically reached climax. "
            f"Narrate {player_name}'s peak and release vividly and authentically."
        )
    elif newly_c_partners:
        p_clim_str = ", ".join(newly_c_partners)
        out.append(
            f"[MANDATORY CLIMAX DIRECTIVE]: {p_clim_str} has deterministically reached climax. "
            f"Narrate their peak and release vividly and authentically.{repeat_note}"
        )

    if newly_c_partners:
        sat_map_res = excitement_res.get("partner_satisfaction") or {}
        unsat_new_names = [
            nm for nm in newly_c_partners
            if str(sat_map_res.get(nm) or "").strip().lower() == "not_satisfied"
        ]
        if unsat_new_names:
            out.append(
                f"[PARTNER POST-CLIMAX DEMAND CUE]: {', '.join(unsat_new_names)} is NOT satisfied yet despite climaxing—show breathless hunger, lingering impatience, and a clear urge to keep going for another round."
            )
    return out


def resolve_pre_turn_intimacy_and_clothing(
    session: Dict[str, Any],
    party: Optional[List[Any]] = None,
    actions: Optional[List[Any]] = None,
    new_partners: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Deterministic pre-turn intimacy and clothing resolution engine.
    Runs BEFORE the Narrator LLM on intimate/social turns:
    1. Classifies the player's action via classify_intimate_act.
    2. Displaces/removes blocking clothing layers (bottom, under_bottom, top, under_top)
       for participating actors in session['physical_state'].
    3. Computes the excitement step pre-turn and caches the result in session['_pre_turn_excitement_res'].
    4. Generates [MANDATORY CLIMAX DIRECTIVE] instructions when meters peak so narrative matches state 100%.
    """
    from mechanics.characters.physical_state import (
        detect_intimate_disengagement,
        is_erotic_intimate_contact,
    )

    player_char = session.get("player_character")
    if not player_char and party:
        first_party = party[0]
        player_char = first_party[0] if isinstance(first_party, (tuple, list)) else first_party
    if not isinstance(player_char, dict):
        player_char = {}

    # Select active intimate/redress/disengage action across all co-op actions (D15)
    selected_act_dict: Dict[str, Any] = {}
    action_str = ""
    _INTIMATE_SUB_SET = {
        "intercourse", "oral_give", "oral_receive", "oral_mutual",
        "manual_give", "manual_receive", "manual_mutual",
        "anal_give", "anal_receive", "anal_mutual",
        "kiss", "foreplay", "aftercare", "redress", "slow_down", "round_two",
    }
    _ROMANTIC_WARM_SUB_SET = {"flirt", "flirt_chemistry", "romantic_warm"}
    for _cand_a in (actions or []):
        if isinstance(_cand_a, dict):
            _cr = _cand_a.get("resolved_intent") if isinstance(_cand_a.get("resolved_intent"), dict) else {}
            _cs = str(_cr.get("sub_intent") or _cand_a.get("sub_intent") or "").lower().strip()
            _ci = str(_cr.get("intent") or _cand_a.get("intent") or "").lower().strip()
            if _cs in _INTIMATE_SUB_SET or _ci in ("intimate_act", "dialogue_exit") or _cand_a.get("ends_dialogue") or _cr.get("ends_dialogue"):
                selected_act_dict = _cand_a
                action_str = str(_cand_a.get("label") or _cand_a.get("action") or "")
                if isinstance(_cand_a.get("char"), dict) and _cand_a["char"].get("name"):
                    player_char = _cand_a["char"]
                break
    if not selected_act_dict:
        for _cand_a in (actions or []):
            if isinstance(_cand_a, dict):
                _cr = _cand_a.get("resolved_intent") if isinstance(_cand_a.get("resolved_intent"), dict) else {}
                _cs = str(_cr.get("sub_intent") or _cand_a.get("sub_intent") or "").lower().strip()
                if _cs in _ROMANTIC_WARM_SUB_SET:
                    selected_act_dict = _cand_a
                    action_str = str(_cand_a.get("label") or _cand_a.get("action") or "")
                    if isinstance(_cand_a.get("char"), dict) and _cand_a["char"].get("name"):
                        player_char = _cand_a["char"]
                    break
    if not selected_act_dict and actions:
        first_act = actions[0]
        if isinstance(first_act, dict):
            selected_act_dict = first_act
            action_str = str(first_act.get("label") or first_act.get("action") or "")
            if isinstance(first_act.get("char"), dict) and first_act["char"].get("name"):
                player_char = first_act["char"]
        else:
            action_str = str(first_act or "")

    player_name = str(player_char.get("name") or "Player").strip()

    session_id = session.get("id") or 0
    physical_state = session.get("_physical_state") or session.get("physical_state")
    if not isinstance(physical_state, dict) or not physical_state:
        if session_id:
            try:
                physical_state = db.get_session_physical_state(session_id) or {}
            except Exception:
                physical_state = {}
        else:
            physical_state = {}
    session["physical_state"] = physical_state
    session["_physical_state"] = physical_state

    is_check_success = True
    is_crit_fail = False
    is_partial_success = False
    if selected_act_dict and selected_act_dict.get("check"):
        chk = selected_act_dict["check"]
        tier = getattr(chk, "tier", None) if not isinstance(chk, dict) else chk.get("tier")
        succeeded_flag = getattr(chk, "succeeded", None) if not isinstance(chk, dict) else chk.get("succeeded")
        tier_low = str(tier or "").strip().lower()
        if tier_low == "crit_fail":
            is_crit_fail = True
            is_check_success = False
        elif tier_low == "fail" or succeeded_flag is False:
            is_check_success = False
        elif tier_low == "partial_success":
            is_partial_success = True
    elif selected_act_dict and selected_act_dict.get("success") is False:
        is_check_success = False

    if bool(selected_act_dict.get("_child_romance_blocked")) or bool((session or {}).get("_child_romance_blocked")):
        is_check_success = False
        return {
            "action_classified": {
                "act_type": "none",
                "player_stimulated": False,
                "partner_stimulated": False,
                "target_partner": str((selected_act_dict.get("target_npc") or "") or (session.get("dialogue_partner") or "Partner")),
            },
            "excitement_res": None,
            "physical_state": physical_state,
            "directives": [],
            "child_romance_blocked": True,
        }

    from mechanics.world.venues.mobility import get_session_dialogue_partners
    sess_dps = list(get_session_dialogue_partners(session))
    if new_partners:
        for np in new_partners:
            if np and np not in sess_dps:
                sess_dps.append(np)

    partner_name = sess_dps[0] if sess_dps else (session.get("dialogue_partner") or "Partner")

    partner_contacts: List[Dict[str, Any]] = []
    target_names = sess_dps or [partner_name]
    for p in target_names:
        c = None
        if session_id:
            try:
                c = db.get_contact(session_id, p)
            except Exception:
                c = None
        if not c:
            c = {"name": p}
        partner_contacts.append(c)

    primary_contact = partner_contacts[0] if partner_contacts else {"name": partner_name}

    r_intent = selected_act_dict.get("resolved_intent") if isinstance(selected_act_dict.get("resolved_intent"), dict) else {}
    sub_intent = str(r_intent.get("sub_intent") or selected_act_dict.get("sub_intent") or "").lower().strip()
    target_npc = str(r_intent.get("target_npc") or selected_act_dict.get("target_npc") or "").strip()
    orig_sub_intent = sub_intent

    directives: List[str] = []

    # Male Refractory Soft-Gate: penetrative intercourse/anal_give during active refractory downgrades to foreplay
    p_gender_low = str(player_char.get("gender") or player_char.get("sex") or "male").lower()
    is_female_pl = "female" in p_gender_low or "woman" in p_gender_low or "girl" in p_gender_low
    in_refr_now, _ = is_in_refractory_cooldown(session or {}, physical_state)
    excit_now = physical_state.get("excitement") if isinstance(physical_state.get("excitement"), dict) else {}
    climax_now = physical_state.get("climax_state") if isinstance(physical_state.get("climax_state"), dict) else {}
    male_refr_active = (
        not is_female_pl
        and in_refr_now
        and bool(
            excit_now.get("player_in_refractory")
            or climax_now.get("player_climaxed")
            or excit_now.get("refractory_until_turn")
            or physical_state.get("refractory_until_turn")
        )
    )
    refractory_soft_gated = False
    if male_refr_active and is_check_success and sub_intent in ("intercourse", "anal_give"):
        refractory_soft_gated = True
        sub_intent = "foreplay"
        if selected_act_dict:
            selected_act_dict["sub_intent"] = "foreplay"
            selected_act_dict["_refractory_downgraded_from"] = orig_sub_intent
            if isinstance(selected_act_dict.get("resolved_intent"), dict):
                selected_act_dict["resolved_intent"]["sub_intent"] = "foreplay"
        t_lbl = target_npc or partner_name
        directives.append(
            f"[STAGE DIRECTION — REFRACTORY LIMIT]: {player_name} is still in post-climax refractory recovery and cannot perform penetrative intercourse yet; narrate shifting seamlessly into tender hands/lips foreplay to pleasure {t_lbl} instead."
        )

    is_round_two_act = (
        sub_intent == "round_two"
        or bool(selected_act_dict.get("round_two"))
        or str(selected_act_dict.get("bid_type") or "").strip().lower() == "round_two"
    )
    if is_round_two_act:
        from mechanics.characters.physical_state import find_player_actor_key, match_actor_key

        if selected_act_dict:
            selected_act_dict["_pre_turn_round_two_applied"] = True
        _r2_prev_surf = str(
            physical_state.get("contact_surface")
            or (physical_state.get("intimacy_flow") or {}).get("contact_surface")
            or ""
        ).strip()
        _r2_actors_map = physical_state.get("actors") if isinstance(physical_state.get("actors"), dict) else {}
        _r2_target_stage = "S3"
        r2_flow = transition_intimacy_stage(physical_state.get("intimacy_flow"), "round_two")
        r2_flow["romantic_heat"] = 80
        r2_flow["active_bid"] = None
        r2_flow["scene_position"] = "reclining_foreplay"
        if _r2_prev_surf:
            r2_flow["contact_surface"] = _r2_prev_surf
            physical_state["contact_surface"] = _r2_prev_surf
        r2_flow["_pre_turn_round_two_applied"] = True
        physical_state["intimacy_flow"] = r2_flow
        physical_state["scene_position"] = "reclining_foreplay"
        target_label = target_npc or partner_name or "your partner"
        physical_state["climax_state"] = {
            "player_climaxed": False,
            "partner_climaxed": False,
            "partner_climaxes": {str(n): False for n in (target_names or []) if str(n).strip()},
        }
        physical_state["refractory_until_minute"] = None
        physical_state["refractory_until_turn"] = 0
        physical_state["intimate_contact"] = f"early intimacy with {target_label}"

        exc_r2 = physical_state.setdefault("excitement", {})
        exc_r2["bar_visible"] = True
        exc_r2["active"] = True
        exc_r2["stage"] = "S3"
        exc_r2["stage_key"] = STAGE_KEY_MAP.get("S3", "early_intimacy")
        exc_r2["player_in_refractory"] = False
        exc_r2["refractory_until_minute"] = None
        exc_r2["refractory_until_turn"] = 0
        exc_r2["refractory_partners"] = {}
        exc_r2["cooldown_notified"] = False
        exc_r2["premature_finish"] = False
        exc_r2["partner_demanded"] = False
        exc_r2["unsatisfied_partner"] = ""
        exc_r2["unsatisfied_partners"] = []
        exc_r2["partner_satisfaction"] = {}
        exc_r2_actors = exc_r2.setdefault("actors", {})
        _r2_seen_keys: set[str] = set()
        _r2_contact_by_low = {
            str(c.get("name") or "").strip().lower(): c
            for c in partner_contacts
            if isinstance(c, dict) and c.get("name")
        }
        for a_key in list(exc_r2_actors.keys()) + [n for n in ([player_name] + list(target_names or [])) if n]:
            if not (isinstance(a_key, str) and a_key.strip()):
                continue
            a_low_r2 = a_key.strip().lower()
            if a_low_r2 in _r2_seen_keys:
                continue
            _r2_seen_keys.add(a_low_r2)
            prev_r2_entry = exc_r2_actors.get(a_key) if isinstance(exc_r2_actors.get(a_key), dict) else {}
            prev_c_cnt = int(prev_r2_entry.get("climaxes_count", 0) or 0)
            matched_c_r2 = _r2_contact_by_low.get(a_low_r2)
            if matched_c_r2 is not None:
                c_gen_r2 = str(matched_c_r2.get("gender") or (matched_c_r2.get("appearance") or {}).get("gender") or "female").lower()
                is_fem_r2 = "male" not in c_gen_r2 or "female" in c_gen_r2
                r2_meter = compute_post_climax_reset_meter(matched_c_r2, prev_r2_entry) if is_fem_r2 else 30
            else:
                r2_meter = 30
            exc_r2_actors[a_key] = {
                **prev_r2_entry,
                "meter": r2_meter,
                "delta": 0,
                "idle_turns": 0,
                "climaxes_count": prev_c_cnt,
                "just_climaxed": False,
                "satisfaction_state": "",
                "status": "Arousal Building",
            }

        for av in _r2_actors_map.values():
            if isinstance(av, dict):
                av["in_refractory"] = False
                av["composure"] = "flustered"
        if _r2_actors_map:
            _r2_p_key = find_player_actor_key(_r2_actors_map, party=party, session_id=session_id) or match_actor_key(player_name, _r2_actors_map)
            _r2_n_key = match_actor_key(target_label, _r2_actors_map)
            sync_actor_postures_from_scene_position(
                physical_state,
                "reclining_foreplay",
                player_key=_r2_p_key,
                partner_key=_r2_n_key,
                contact_surface=_r2_prev_surf,
            )

        try:
            from mechanics.social.drives.wants import select_current_want
            _r2_drive = (
                primary_contact.get("drive_state")
                if isinstance(primary_contact.get("drive_state"), dict)
                else {"state": "lustful"}
            )
            _r2_want = select_current_want(
                primary_contact,
                stage=_r2_target_stage,
                drive_state=_r2_drive,
                player_char=player_char,
                session_id=int(session_id or 0),
                turn_number=int((session or {}).get("turn_count") or 0) + 1,
                is_private_venue_now=True,
                last_act="foreplay_nongenital",
                partner_meter=int((exc_r2_actors.get(partner_name) or {}).get("meter", 30) or 30),
                player_meter=int((exc_r2_actors.get(player_name) or {}).get("meter", 30) or 30),
            )
            if isinstance(_r2_want, dict) and _r2_want.get("want_id"):
                r2_flow["active_bid"] = {
                    "npc_name": target_label,
                    "want_id": _r2_want.get("want_id"),
                    "want_label": _r2_want.get("want_label"),
                    "sub_intent": _r2_want.get("sub_intent") or "",
                    "bid_type": "round_two_momentum",
                }
        except Exception:
            pass

        def _strip_refr_badges(badges: Any) -> Any:
            if not isinstance(badges, list):
                return badges
            return [b for b in badges if not str(b).lower().startswith(("refractory recovery", "satisfied"))]

        if isinstance(player_char, dict) and isinstance(player_char.get("status_effects"), list):
            player_char["status_effects"] = _strip_refr_badges(player_char["status_effects"])
        for p_item in party or []:
            p_obj = p_item[0] if isinstance(p_item, (tuple, list)) and p_item else p_item
            if isinstance(p_obj, dict) and isinstance(p_obj.get("status_effects"), list):
                p_obj["status_effects"] = _strip_refr_badges(p_obj["status_effects"])
        for n_item in (session.get("current_npcs") or []) if isinstance(session, dict) else []:
            if isinstance(n_item, dict) and isinstance(n_item.get("status_effects"), list):
                n_item["status_effects"] = _strip_refr_badges(n_item["status_effects"])

        _r2_p_entry = exc_r2_actors.get(player_name) or {}
        _r2_n_entry = exc_r2_actors.get(target_label) or exc_r2_actors.get(partner_name) or {}
        _r2_pm_list = [
            {
                "name": str(n),
                "meter": int((exc_r2_actors.get(n) or {}).get("meter", 30) or 30),
                "delta": 0,
                "status": "Arousal Building",
                "status_key": "arousal_building",
                "climaxed": False,
            }
            for n in (target_names or [target_label])
            if str(n).strip()
        ]
        _r2_exc_res: Dict[str, Any] = {
            "active": True,
            "bar_visible": True,
            "stage": _r2_target_stage,
            "stage_key": exc_r2["stage_key"],
            "act_type": "foreplay_nongenital",
            "player_name": player_name,
            "partner_name": target_label,
            "player_meter": int(_r2_p_entry.get("meter", 30) or 30),
            "partner_meter": int(_r2_n_entry.get("meter", 30) or 30),
            "player_delta": 0,
            "partner_delta": 0,
            "partner_meters": _r2_pm_list,
            "player_climaxed": False,
            "player_newly_climaxed": False,
            "partner_climaxed": False,
            "newly_climaxed_partners": [],
            "partner_climaxes": {str(n): False for n in (target_names or [target_label]) if str(n).strip()},
            "actors": exc_r2_actors,
        }
        if isinstance(session, dict):
            session["_pre_turn_excitement_res"] = _r2_exc_res

        directives.append(
            f"[STAGE DIRECTION — ROUND 2]: Refractory fatigue lifts as heat surges back; narrate launching eagerly into a second round of heated intimacy with {target_label}."
        )
        return {
            "action_classified": {
                "act_type": "foreplay_nongenital",
                "player_stimulated": True,
                "partner_stimulated": True,
                "target_partner": target_label,
            },
            "excitement_res": _r2_exc_res,
            "physical_state": physical_state,
            "directives": directives,
            "round_two_applied": True,
        }

    if sub_intent == "slow_down":
        if selected_act_dict:
            selected_act_dict["_pre_turn_slow_down_applied"] = True
        has_flow_sd = isinstance(physical_state.get("intimacy_flow"), dict)
        if has_flow_sd:
            from mechanics.intimacy.desire_room import is_session_in_desire_room

            sd_flow = transition_intimacy_stage(physical_state["intimacy_flow"], "slow_down")
            if is_session_in_desire_room(session) and sd_flow.get("stage") == "S0":
                sd_flow["stage"] = "S1"
                sd_flow["stage_key"] = STAGE_KEY_MAP.get("S1", "soft_romance")
            sd_flow["_pre_turn_slow_down_applied"] = True
            physical_state["intimacy_flow"] = sd_flow
            sd_stage = sd_flow["stage"]
            if sd_stage in ("S0", "S1", "S2"):
                physical_state["intimate_contact"] = "none"
            exc_sd = physical_state.setdefault("excitement", {})
            exc_sd["bar_visible"] = sd_stage in ("S1", "S2", "S3", "S4", "S5", "S6")
            exc_sd["active"] = sd_stage in ("S3", "S4", "S5")
            exc_sd["stage"] = sd_stage
            exc_sd["stage_key"] = sd_flow["stage_key"]
        return {
            "action_classified": {"act_type": "none", "player_stimulated": False, "partner_stimulated": False, "target_partner": target_npc or partner_name},
            "excitement_res": None,
            "physical_state": physical_state,
            "directives": directives,
            "slow_down_applied": True,
        }

    if isinstance(physical_state.get("intimacy_flow"), dict):
        physical_state["intimacy_flow"].pop("_pre_turn_slow_down_applied", None)

    if sub_intent:
        _ACT_MAP = {
            "intercourse": "penetrative",
            "oral_give": "oral_give",
            "oral_receive": "oral_receive",
            "oral_mutual": "oral_mutual",
            "manual_give": "manual_give",
            "manual_receive": "manual_receive",
            "manual_mutual": "manual_give",
            "anal_give": "anal_give",
            "anal_receive": "anal_receive",
            "anal_mutual": "anal_give",
            "round_two": "foreplay_nongenital",
            "kiss": "foreplay_nongenital",
            "foreplay": "foreplay_nongenital",
            "flirt": "foreplay_nongenital",
            "flirt_chemistry": "foreplay_nongenital",
            "romantic_warm": "foreplay_nongenital",
            "ask_partner_desire": "none",
            "player_yielded": "none",
            "slow_down": "none",
            "aftercare": "none",
            "redress": "none",
            "undress_partner": "undress_partner",
            "undress_self": "undress_self",
            "none": "none",
        }
        act_type = _ACT_MAP.get(sub_intent, "none")
        act_class = {
            "act_type": act_type,
            "player_stimulated": (not refractory_soft_gated) and sub_intent in ("intercourse", "oral_receive", "oral_mutual", "manual_receive", "manual_mutual", "anal_receive", "anal_mutual"),
            "partner_stimulated": refractory_soft_gated or sub_intent in ("intercourse", "oral_give", "oral_mutual", "manual_give", "manual_mutual", "anal_give", "anal_mutual"),
            "target_partner": target_npc or partner_name,
        }
    else:
        act_class = classify_intimate_act(
            action_str=action_str,
            intimate_contact_str=str(physical_state.get("intimate_contact") or ""),
            player_name=player_name,
            partner_name=partner_name,
            partner_contact=primary_contact,
        )
        act_type = act_class.get("act_type", "none")

    _UNDRESS_ACTION_VERBS = (
        "undress", "unfasten", "pull down", "slip off", "untie", "unbutton", "unzip",
        "remove her", "remove his", "remove your", "strip",
        "peel off", "take off", "pull off", "slip out of",
    )
    _NON_INTIMATE_ACC_WORDS = (
        "glove", "gloves", "gauntlet", "gauntlets", "boot", "boots", "shoe", "shoes",
        "hat", "helmet", "cap", "hood", "mask", "visor", "glasses", "spectacles",
        "coat", "jacket", "cloak", "overcoat",
    )
    _act_u_probe = str(action_str or "").lower()
    _has_core_undress_word = any(
        w in _act_u_probe
        for w in ("shirt", "blouse", "top", "dress", "yukata", "kimono", "pants", "skirt", "trousers", "shorts", "bra", "panties", "underwear", "briefs", "boxers", "lingerie", "naked", "nude", "undress")
    )
    _is_pure_accessory_removal = bool(
        any(w in _act_u_probe for w in _NON_INTIMATE_ACC_WORDS) and not _has_core_undress_word
    )
    is_dedicated_undress = bool(
        sub_intent in ("undress_partner", "undress_self")
        or act_type in ("undress_partner", "undress_self")
        or (
            act_type in ("none", "foreplay_nongenital")
            and any(uv in _act_u_probe for uv in _UNDRESS_ACTION_VERBS)
        )
    )
    if is_dedicated_undress and act_type in ("none", "foreplay_nongenital"):
        _act_low_u = _act_u_probe
        act_type = "undress_self" if any(k in _act_low_u for k in ("your ", "my ", "own ")) and not any(k in _act_low_u for k in ("her ", "his ", "their ", partner_name.lower())) else "undress_partner"
        act_class["act_type"] = act_type

    is_genital_or_escalated = act_type in (
        "oral_give", "oral_receive", "oral_mutual", "manual_give",
        "manual_receive", "penetrative", "anal_give", "anal_receive"
    )

    was_already_erotic = is_erotic_intimate_contact(physical_state.get("intimate_contact", ""))
    has_flow = isinstance(physical_state.get("intimacy_flow"), dict)
    flow_stage = normalize_stage_code(physical_state["intimacy_flow"].get("stage"), default="S0") if has_flow else "S0"
    _act_lbl_low_pt = str(action_str or "").lower()
    _is_hard_withdrawal_pt = bool(
        selected_act_dict.get("ends_dialogue")
        or r_intent.get("ends_dialogue")
        or any(
            kw in _act_lbl_low_pt
            for kw in ("step back", "get dressed", "leave the room", "leave the bed", "part ways", "walk away", "turn away", "goodbye", "farewell")
        )
    )
    _is_custom_aftercare_pt = bool(
        not _is_hard_withdrawal_pt
        and (was_already_erotic or (has_flow and flow_stage in ("S3", "S4", "S5")))
        and any(
            kw in _act_lbl_low_pt
            for kw in ("aftercare", "pull out and cuddle", "stop and hold", "ease back and cuddle", "wrap up and cuddle", "cuddle instead")
        )
    )
    _is_aftercare_req_pt = bool(not _is_hard_withdrawal_pt and (sub_intent == "aftercare" or _is_custom_aftercare_pt))
    if _is_aftercare_req_pt:
        _exc_ac_pt = physical_state.get("excitement") if isinstance(physical_state.get("excitement"), dict) else {}
        _exc_ac_actors = _exc_ac_pt.get("actors") if isinstance(_exc_ac_pt.get("actors"), dict) else {}
        _sat_ac_map = _exc_ac_pt.get("partner_satisfaction") if isinstance(_exc_ac_pt.get("partner_satisfaction"), dict) else {}
        _unsat_ac_names: List[str] = []
        for _pc_ac in partner_contacts:
            _pn_ac = str(_pc_ac.get("name") or "").strip()
            if not _pn_ac:
                continue
            _pn_low_ac = _pn_ac.lower()
            _sv_ac = ""
            for _ak_ac, _av_ac in _exc_ac_actors.items():
                if isinstance(_av_ac, dict) and str(_ak_ac).strip().lower() == _pn_low_ac:
                    _sv_ac = str(_av_ac.get("satisfaction_state") or "").strip().lower()
                    break
            if not _sv_ac:
                for _sk_ac, _sv_raw in _sat_ac_map.items():
                    if str(_sk_ac).strip().lower() == _pn_low_ac:
                        _sv_ac = str(_sv_raw or "").strip().lower()
                        break
            if _sv_ac == "not_satisfied":
                _unsat_ac_names.append(_pn_ac)
        if _unsat_ac_names:
            if not is_check_success or is_partial_success:
                for _pc_ac in partner_contacts:
                    _pn_ac = str(_pc_ac.get("name") or "").strip()
                    if _pn_ac not in _unsat_ac_names:
                        continue
                    _g_ac = str(_pc_ac.get("gender") or (_pc_ac.get("appearance") or {}).get("gender") or "female").lower()
                    _is_fem_ac = "male" not in _g_ac or "female" in _g_ac
                    for _ak_ac, _av_ac in _exc_ac_actors.items():
                        if isinstance(_av_ac, dict) and str(_ak_ac).strip().lower() == _pn_ac.lower():
                            if _is_fem_ac and (int(_av_ac.get("meter", 0) or 0) >= 100 or bool(_av_ac.get("just_climaxed"))):
                                _av_ac["meter"] = compute_post_climax_reset_meter(_pc_ac, _av_ac)
                            _av_ac["just_climaxed"] = False
                            _av_ac["status"] = "💥 Climaxed (Hypersensitive)"
                            break
                if isinstance(_exc_ac_pt, dict):
                    _exc_ac_pt["active"] = True
                    _exc_ac_pt["bar_visible"] = True
                    _exc_ac_pt["partner_demanded"] = True
                    _exc_ac_pt["unsatisfied_partner"] = _unsat_ac_names[0]
                    _exc_ac_pt["unsatisfied_partners"] = list(_unsat_ac_names)
                if selected_act_dict:
                    selected_act_dict["_aftercare_rejected_by_unsatisfied"] = True
                directives.append(
                    f"[STAGE DIRECTION — PARTNER DEMANDS MORE]: {', '.join(_unsat_ac_names)} refuses to let the moment end yet—they are still unsatisfied and pull you back in, demanding another round or that you finish them first."
                )
                return {
                    "action_classified": act_class,
                    "excitement_res": None,
                    "physical_state": physical_state,
                    "directives": directives,
                    "aftercare_rejected_by_unsatisfied": True,
                }
            elif has_flow:
                physical_state["intimacy_flow"]["allow_round_two"] = True
                sub_intent = "aftercare"
        else:
            sub_intent = "aftercare"
            if not is_check_success and not is_crit_fail:
                directives.append(
                    "[STAGE DIRECTION — WARM AFTERCARE]: The wind-down is slightly clumsy or breathless, yet warm and consensual—ease gently into tender post-climax aftercare."
                )

    is_explicit_disengage = bool(
        _is_hard_withdrawal_pt
        or _is_aftercare_req_pt
        or detect_intimate_disengagement(actions or [])
    )

    _turn_off_pre = bool(act_class.get("turn_off_triggered"))
    if not is_check_success and not is_crit_fail and sub_intent and not _turn_off_pre:
        _to_probe = classify_intimate_act(
            action_str=action_str,
            intimate_contact_str=str(physical_state.get("intimate_contact") or ""),
            player_name=player_name,
            partner_name=partner_name,
            partner_contact=primary_contact,
        )
        _turn_off_pre = bool(_to_probe.get("turn_off_triggered"))
    _is_hostile_pre = str(primary_contact.get("disposition") or "").strip().lower() == "hostile"
    allow_clumsy_transition = bool(
        (not is_check_success)
        and (not is_crit_fail)
        and (not _turn_off_pre)
        and (not _is_hostile_pre)
        and (not is_explicit_disengage)
        and sub_intent not in ("aftercare", "redress", "slow_down", "ask_partner_desire", "player_yielded")
        and is_genital_or_escalated
        and (was_already_erotic or (has_flow and flow_stage in ("S3", "S4", "S5")))
    )
    if allow_clumsy_transition:
        directives.append(
            "[STAGE DIRECTION — CLUMSY TRANSITION]: The move into this position/act succeeds awkwardly rather than failing outright—keep the physical transition real (no bouncing back to the prior act) while narrating a fumbling, breathless, slightly clumsy moment with humor or tenderness."
        )

    _act_intent_low = str(r_intent.get("intent") or selected_act_dict.get("intent") or "").lower().strip()
    _act_cat_low = str(r_intent.get("category") or selected_act_dict.get("category") or "").lower().strip()
    _partner_receptive_pre = is_partner_romantically_receptive(primary_contact, action_dict=selected_act_dict)
    if has_flow and (is_check_success or allow_clumsy_transition) and not is_explicit_disengage and sub_intent not in ("aftercare", "redress", "slow_down", "ask_partner_desire", "player_yielded"):
        inferred_target = infer_stage_from_action(
            act_type,
            action_str,
            sub_intent,
            current_stage=flow_stage,
            refractory_soft_gated=refractory_soft_gated,
            action_intent=_act_intent_low,
            action_category=_act_cat_low,
            partner_receptive=_partner_receptive_pre,
        )
        if STAGE_ORDER.get(inferred_target, 0) > STAGE_ORDER.get(flow_stage, 0):
            physical_state["intimacy_flow"] = transition_intimacy_stage(
                physical_state["intimacy_flow"],
                inferred_target,
                reason="custom_action",
            )
            flow_stage = physical_state["intimacy_flow"]["stage"]

    # Snapshot previous act, spatial state, and actor postures before mutating state for transition detection
    _prev_exc = physical_state.get("excitement") if isinstance(physical_state.get("excitement"), dict) else {}
    _prev_active = bool(_prev_exc.get("active"))
    _prev_ic_str = str(physical_state.get("intimate_contact") or "")
    _prev_act = str(_prev_exc.get("last_act") or "").strip().lower()
    if (not _prev_act or _prev_act in ("none", "foreplay_nongenital")) and _prev_ic_str.lower() not in ("", "none"):
        _prev_act = infer_last_act_from_state(physical_state)
    _prev_scene_pos = str(
        physical_state.get("scene_position")
        or (physical_state.get("intimacy_flow") or {}).get("scene_position")
        or ""
    )
    _prev_surface = str(
        physical_state.get("contact_surface")
        or (physical_state.get("intimacy_flow") or {}).get("contact_surface")
        or ""
    )
    _prev_actors = physical_state.get("actors") if isinstance(physical_state.get("actors"), dict) else {}
    _prev_player_posture = ""
    _prev_partner_posture = ""
    for _ak_p, _av_p in _prev_actors.items():
        if not isinstance(_av_p, dict):
            continue
        _ak_l = str(_ak_p).lower()
        if player_name and (player_name.lower() in _ak_l or _ak_l in player_name.lower()):
            _prev_player_posture = str(_av_p.get("posture") or "")
        elif partner_name and (partner_name.lower() in _ak_l or _ak_l in partner_name.lower()):
            _prev_partner_posture = str(_av_p.get("posture") or "")

    in_s1_s2_warmup = bool(has_flow and flow_stage in ("S1", "S2") and not is_genital_or_escalated and not is_dedicated_undress)

    # Displace clothing for participating actors when check succeeds (explicit undress or physical barrier only; never silent S3 loosening)
    from mechanics.characters.physical_state import find_player_actor_key, match_actor_key, normalize_garment_state, STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED
    newly_displaced_by_actor: Dict[str, List[str]] = {}
    if is_dedicated_undress and is_check_success and not is_explicit_disengage:
        if has_flow and flow_stage in ("S0", "S1", "S2") and not _is_pure_accessory_removal:
            physical_state["intimacy_flow"] = transition_intimacy_stage(
                physical_state["intimacy_flow"], "S3", reason="undress_action"
            )
            flow_stage = physical_state["intimacy_flow"]["stage"]
        actors_dict_u = physical_state.setdefault("actors", {})
        _p_actor_k_u = find_player_actor_key(actors_dict_u, party=party, session_id=session_id)
        _act_u_low = str(action_str or "").lower()
        if "both" in _act_u_low or "each other" in _act_u_low:
            _undress_targets = [player_name, partner_name]
        elif act_type == "undress_self":
            _undress_targets = [player_name]
        else:
            _undress_targets = [t.strip() for t in target_npc.split(",") if t.strip()] if target_npc else [partner_name]
        for u_name in _undress_targets:
            if not u_name:
                continue
            is_pl_u = bool(player_name and u_name.strip().lower() == player_name.strip().lower())
            if is_pl_u and _p_actor_k_u and _p_actor_k_u in actors_dict_u:
                u_key = _p_actor_k_u
            else:
                _m_u = match_actor_key(u_name, actors_dict_u)
                u_key = _m_u if _m_u in actors_dict_u else None
            if not u_key:
                continue
            u_data = actors_dict_u[u_key]
            u_cloth = u_data.setdefault("clothing", {
                "top": "Clothed", "bottom": "Clothed", "under_top": "Worn", "under_bottom": "Worn"
            })
            u_canon = u_data.get("canonical_outfit") if isinstance(u_data.get("canonical_outfit"), dict) else None
            peeled = apply_layered_undress_action(u_cloth, u_canon, action_str)
            if peeled:
                newly_displaced_by_actor.setdefault(u_name, []).extend(peeled)
    elif is_genital_or_escalated and (is_check_success or allow_clumsy_transition) and not in_s1_s2_warmup:
        actors_dict = physical_state.setdefault("actors", {})
        _p_actor_k = find_player_actor_key(actors_dict, party=party, session_id=session_id)
        if target_npc:
            target_list = [t.strip() for t in target_npc.split(",") if t.strip()]
            participating_names = [player_name] + target_list
        else:
            participating_names = [player_name, partner_name]

        expose_player_lower, expose_partner_lower = determine_clothing_exposure_roles(act_type)
        if not (expose_player_lower or expose_partner_lower):
            expose_player_lower, expose_partner_lower = (True, True)

        for p_n in participating_names:
            if not p_n:
                continue
            is_player_name = bool(player_name and p_n.lower() == player_name.lower())
            if is_player_name and _p_actor_k and _p_actor_k in actors_dict:
                matched_k = _p_actor_k
            else:
                _m_k = match_actor_key(p_n, actors_dict)
                matched_k = _m_k if _m_k in actors_dict else None
            if not matched_k:
                matched_k = "player" if is_player_name else p_n
                actors_dict[matched_k] = {
                    "actor_type": "player" if is_player_name else "npc",
                    "clothing": {"top": "Clothed", "bottom": "Clothed", "under_top": "Worn", "under_bottom": "Worn"}
                }
            actor_data = actors_dict[matched_k]
            is_player_actor = bool(
                is_player_name
                or str(actor_data.get("actor_type") or "").lower() in ("pc", "player")
            )
            cloth = actor_data.setdefault("clothing", {
                "top": "Clothed", "bottom": "Clothed", "under_top": "Worn", "under_bottom": "Worn"
            })
            actor_data["posture_qualifier"] = ""
            should_expose_lower = expose_player_lower if is_player_actor else expose_partner_lower
            if should_expose_lower:
                canon_outfit = actor_data.get("canonical_outfit") if isinstance(actor_data.get("canonical_outfit"), dict) else None
                for slot in ("bottom", "under_bottom"):
                    blocking_lbl = extract_blocking_garment_label(cloth.get(slot), slot, canon_outfit)
                    if blocking_lbl is None:
                        continue
                    newly_displaced_by_actor.setdefault(p_n, []).append(blocking_lbl)
                    cloth[slot] = "Displaced"
            if act_type in ("penetrative", "anal_give", "anal_receive", "oral_mutual"):
                canon_outfit_t = actor_data.get("canonical_outfit") if isinstance(actor_data.get("canonical_outfit"), dict) else None
                for slot in ("top", "under_top"):
                    curr_val = str(cloth.get(slot, "")).strip().lower()
                    if not curr_val or any(k in curr_val for k in ("none", "n/a", "off", "removed", "stripped", "displaced", "disheveled")):
                        continue
                    top_lbl = extract_blocking_garment_label(cloth.get(slot), slot, canon_outfit_t)
                    if top_lbl:
                        newly_displaced_by_actor.setdefault(p_n, []).append(top_lbl)
                    cloth[slot] = "Disheveled"

    if newly_displaced_by_actor:
        _barrier_dir = format_clothing_barrier_directive(newly_displaced_by_actor)
        if _barrier_dir:
            directives.append(_barrier_dir)

    _SPECIFIC_ACTS = {
        "oral_give", "oral_receive", "oral_mutual",
        "manual_give", "manual_receive",
        "penetrative", "anal_give", "anal_receive",
    }
    if (
        (is_check_success or allow_clumsy_transition)
        and _prev_act in _SPECIFIC_ACTS
        and act_type in _SPECIFIC_ACTS
        and act_type != _prev_act
        and (_prev_active or _prev_ic_str.lower() not in ("", "none"))
    ):
        directives.append(
            format_micro_spatial_transition_directive(
                _prev_act,
                act_type,
                player_name,
                partner_name,
                _prev_player_posture,
                _prev_partner_posture,
            )
        )

    if sub_intent == "redress":
        from mechanics.characters.physical_state import redress_actor_to_canonical
        physical_state["intimate_contact"] = "none"
        physical_state["scene_position"] = ""
        physical_state["contact_surface"] = ""
        if has_flow:
            physical_state["intimacy_flow"] = transition_intimacy_stage(physical_state["intimacy_flow"], "S0")
            physical_state["intimacy_flow"]["scene_position"] = ""
            physical_state["intimacy_flow"]["contact_surface"] = ""
            flow_stage = "S0"
        if isinstance(physical_state.get("excitement"), dict):
            physical_state["excitement"]["active"] = False
            if has_flow:
                physical_state["excitement"]["bar_visible"] = False
                physical_state["excitement"]["stage"] = "S0"
                physical_state["excitement"]["stage_key"] = STAGE_KEY_MAP["S0"]
        actors_dict = physical_state.get("actors") if isinstance(physical_state.get("actors"), dict) else {}
        restored_by_actor: Dict[str, List[str]] = {}
        for _ak, _adata in actors_dict.items():
            if isinstance(_adata, dict) and isinstance(_adata.get("clothing"), dict):
                _canon_r = _adata.get("canonical_outfit") if isinstance(_adata.get("canonical_outfit"), dict) else {}
                _restored_items: List[str] = []
                for _sl_r, _val_r in _adata["clothing"].items():
                    if normalize_garment_state(str(_val_r or "")) in (STATE_REMOVED, STATE_DISPLACED, STATE_DISHEVELED):
                        _g_lbl = str(_canon_r.get(_sl_r) or _sl_r).strip()
                        if _g_lbl and _g_lbl.lower() not in ("none", "n/a", "worn", "clothed"):
                            _restored_items.append(_g_lbl)
                _adata["clothing"] = redress_actor_to_canonical(_adata["clothing"], _adata.get("canonical_outfit"))
                if _restored_items:
                    _disp_ak = player_name if str(_ak).lower() in ("player", "you", "user") else str(_ak)
                    restored_by_actor[_disp_ak] = _restored_items
        _redress_dir = format_clothing_redress_directive(restored_by_actor)
        if _redress_dir:
            directives.append(_redress_dir)
        physical_state["dropped_clothing"] = []
    elif is_explicit_disengage:
        physical_state["intimate_contact"] = "none"
        if sub_intent == "aftercare":
            new_pos = "aftercare_cuddle"
            new_surf = resolve_contact_surface(
                str(session.get("current_location") or ""),
                str(session.get("focal_point") or ""),
                physical_state.get("props") if isinstance(physical_state.get("props"), dict) else None,
                prev_surface=_prev_surface,
            )
            physical_state["scene_position"] = new_pos
            physical_state["contact_surface"] = new_surf
        else:
            physical_state["scene_position"] = ""
            physical_state["contact_surface"] = ""
        if has_flow:
            target_dis_st = "S6" if sub_intent == "aftercare" else "S0"
            physical_state["intimacy_flow"] = transition_intimacy_stage(physical_state["intimacy_flow"], target_dis_st)
            physical_state["intimacy_flow"]["scene_position"] = physical_state["scene_position"]
            physical_state["intimacy_flow"]["contact_surface"] = physical_state["contact_surface"]
            flow_stage = target_dis_st
        if isinstance(physical_state.get("excitement"), dict):
            physical_state["excitement"]["active"] = False
            if has_flow:
                physical_state["excitement"]["bar_visible"] = flow_stage == "S6"
                physical_state["excitement"]["stage"] = flow_stage
                physical_state["excitement"]["stage_key"] = STAGE_KEY_MAP[flow_stage]
    elif in_s1_s2_warmup:
        physical_state["intimate_contact"] = "none"
    elif (is_check_success or allow_clumsy_transition) and (is_genital_or_escalated or refractory_soft_gated):
        t_str = target_npc or partner_name
        _eff_ic_act = "intercourse" if (sub_intent or act_type) == "penetrative" else (sub_intent or act_type)
        _prev_ic_l_pt = str(physical_state.get("intimate_contact") or "").lower()
        if "partner reached climax" in _prev_ic_l_pt or (climax_now.get("partner_climaxed") and not climax_now.get("player_climaxed")):
            physical_state["intimate_contact"] = f"Intimate encounter with {t_str} ({_eff_ic_act.replace('_', ' ')} - partner reached climax, ongoing for player)"
        else:
            physical_state["intimate_contact"] = f"{_eff_ic_act} with {t_str}"
    elif is_check_success and has_flow and flow_stage == "S3" and act_type not in ("none", ""):
        t_str = target_npc or partner_name
        physical_state["intimate_contact"] = f"Foreplay with {t_str}"
    elif not is_check_success and not was_already_erotic:
        physical_state["intimate_contact"] = "none"

    from mechanics.characters.physical_state.continuity import resolve_posture_shift_from_action

    _posture_shift = (
        resolve_posture_shift_from_action(action_str)
        if is_check_success and not is_explicit_disengage and sub_intent != "redress"
        else None
    )
    if _posture_shift is not None and _posture_shift[0] == "standing" and (has_flow and flow_stage in ("S1", "S2", "S3", "S4", "S5") or was_already_erotic):
        _p_actors_ps = physical_state.setdefault("actors", {})
        _p_key_ps = find_player_actor_key(_p_actors_ps, party=party, session_id=session_id)
        if _p_key_ps and isinstance(_p_actors_ps.get(_p_key_ps), dict):
            _surf_lbl = str(_prev_surface or "").strip()
            _p_actors_ps[_p_key_ps]["posture"] = f"Standing beside {_surf_lbl}" if _surf_lbl else "Standing"
        if isinstance(physical_state.get("excitement"), dict) and physical_state["excitement"].get("last_act") in ("oral_give", "oral_receive"):
            physical_state["excitement"]["last_act"] = "foreplay_nongenital"

    if not is_explicit_disengage and sub_intent != "redress" and (is_check_success or allow_clumsy_transition) and (
        is_genital_or_escalated or (is_dedicated_undress and not _is_pure_accessory_removal) or act_type == "foreplay_nongenital" or bool(_posture_shift)
    ):
        resolved_pos = resolve_scene_position(act_type, action_str, prev_position=_prev_scene_pos)
        resolved_surf = resolve_contact_surface(
            str(session.get("current_location") or ""),
            str(session.get("focal_point") or ""),
            physical_state.get("props") if isinstance(physical_state.get("props"), dict) else None,
            prev_surface=_prev_surface,
        )
        if resolved_pos:
            physical_state["scene_position"] = resolved_pos
            if has_flow:
                physical_state["intimacy_flow"]["scene_position"] = resolved_pos
        if resolved_surf:
            physical_state["contact_surface"] = resolved_surf
            if has_flow:
                physical_state["intimacy_flow"]["contact_surface"] = resolved_surf
        if resolved_pos and not (_posture_shift is not None and _posture_shift[0] == "standing"):
            _p_actors_sync = physical_state.get("actors") if isinstance(physical_state.get("actors"), dict) else {}
            if _p_actors_sync:
                _p_key_sync = find_player_actor_key(_p_actors_sync, party=party, session_id=session_id) or match_actor_key(player_name, _p_actors_sync)
                _n_target_sync = (target_npc.split(",")[0].strip() if target_npc else "") or partner_name
                _n_key_sync = match_actor_key(_n_target_sync, _p_actors_sync)
                sync_actor_postures_from_scene_position(
                    physical_state,
                    resolved_pos,
                    player_key=_p_key_sync,
                    partner_key=_n_key_sync,
                    contact_surface=str(resolved_surf or _prev_surface or ""),
                )

    is_erotic = (
        is_erotic_intimate_contact(physical_state.get("intimate_contact", ""))
        or ((act_type not in ("none", "") or refractory_soft_gated) and (is_check_success or allow_clumsy_transition))
    )
    should_step_excitement = is_erotic or (
        has_flow
        and flow_stage in ("S1", "S2", "S3", "S4", "S5")
        and (is_check_success or allow_clumsy_transition)
        and not is_explicit_disengage
        and sub_intent not in ("aftercare", "redress", "slow_down")
    )
    excitement_res = None

    if should_step_excitement:
        _pre_margin = None
        if selected_act_dict and isinstance(selected_act_dict.get("check"), dict):
            _chk_d = selected_act_dict["check"]
            if _chk_d.get("roll") is not None and _chk_d.get("requirement") is not None:
                _pre_margin = int(_chk_d["roll"]) - int(_chk_d["requirement"])
        elif selected_act_dict and selected_act_dict.get("check") is not None:
            _chk_o = selected_act_dict["check"]
            if getattr(_chk_o, "roll", None) is not None and getattr(_chk_o, "requirement", None) is not None:
                _pre_margin = int(getattr(_chk_o, "roll")) - int(getattr(_chk_o, "requirement"))
        excitement_res = compute_excitement_step(
            physical_state=physical_state,
            action_str=action_str,
            player_char=player_char,
            partner_contact=primary_contact,
            session=session,
            narrative_str="",
            partner_contacts=partner_contacts,
            sub_intent=orig_sub_intent if refractory_soft_gated else (sub_intent or None),
            target_npc=target_npc or None,
            action_check_margin=_pre_margin,
            action_succeeded=is_check_success,
            allow_clumsy_transition=allow_clumsy_transition,
        )
        session["_pre_turn_excitement_res"] = excitement_res
        if excitement_res and excitement_res.get("turn_off_terminated"):
            physical_state["intimate_contact"] = "none"
            if isinstance(physical_state.get("excitement"), dict):
                physical_state["excitement"]["active"] = False
                physical_state["excitement"]["last_act"] = "none"

        if excitement_res:
            # Qualitative zero-number anatomy reaction cues
            anat_mods_map = excitement_res.get("anatomy_modifiers") or {}
            for _n_k, _amod in anat_mods_map.items():
                _pside = _amod.get("penetrator_side")
                _ptier = _amod.get("penetrator_pp_tier")
                if _pside == "player" and _ptier in ("large", "huge"):
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {player_name}'s generous thickness fills and stretches {_n_k} snugly; weave sensations of heavy fullness and breath-stealing depth into {_n_k}'s reaction."
                    )
                elif _pside == "player" and _ptier in ("flat", "small"):
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {player_name}'s compact size glides with gentle, tight friction that invites unhurried closeness and steady, attentive rhythm to satisfy {_n_k}."
                    )
                elif _pside == "partner" and _ptier in ("large", "huge"):
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_n_k}'s thick proportions press deeply into {player_name}; highlight intense stretching fullness and overwhelming sensation."
                    )
                elif _pside == "partner" and _ptier in ("flat", "small"):
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_n_k}'s modest size moves smoothly with light, focused contact rather than overwhelming depth."
                    )

            seen_cue_pairs: set[tuple[str, str, str]] = set()
            for _tpref in excitement_res.get("triggered_body_preferences") or []:
                _npc_nm = str(_tpref.get("npc_name") or partner_name).strip()
                _sent = str(_tpref.get("sentiment") or "").strip()
                _part = str(_tpref.get("part") or "").strip()
                _pair = (_npc_nm, _sent, _part)
                if not _npc_nm or _pair in seen_cue_pairs:
                    continue
                seen_cue_pairs.add(_pair)
                if _part == "bb" and _sent == "like":
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_npc_nm} is visibly captivated by {player_name}'s bust contours—show lingering admiring glances, ragged breath, or eager cradling."
                    )
                elif _part == "bb" and _sent == "dislike":
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_npc_nm} shows understated or mild response toward {player_name}'s chest, naturally gravitating to other caresses without discourtesy."
                    )
                elif _part == "ass" and _sent == "like":
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_npc_nm} is clearly thrilled by {player_name}'s rear silhouette—weave appreciative grips, heated focus, or eager rhythm into the moment."
                    )
                elif _part == "ass" and _sent == "dislike":
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_npc_nm} reacts more neutrally to {player_name}'s rear contours, letting attention drift naturally toward other intimate focal points."
                    )
                elif _part == "height" and _sent == "like":
                    _gap = int(_tpref.get("gap") or 1)
                    _scale_phrase = (
                        "dramatic height contrast"
                        if _gap >= 2
                        else "noticeable height difference"
                    )
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_npc_nm} is visibly charmed and stirred by the {_scale_phrase} with {player_name}—weave subtle posture awareness, upturned or downward gazes, and natural physical closeness into {_npc_nm}'s reaction."
                    )
                elif _part == "height" and _sent == "dislike":
                    directives.append(
                        f"[ANATOMY REACTION CUE]: {_npc_nm} finds the height pairing slightly awkward to align at first, gently adjusting posture and angle for comfort without discourtesy."
                    )

            # Qualitative zero-number preference, kink, and turn-off cues
            pref_mods_map = excitement_res.get("preference_modifiers") or {}
            for _p_nm, _pmod in pref_mods_map.items():
                if _pmod.get("matched_kinks"):
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: Indulging {_p_nm}'s active kink ({', '.join(_pmod['matched_kinks'])}) sends an electric shiver of thrilled surrender through them."
                    )
                if _pmod.get("matched_desires"):
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: Touching upon {_p_nm}'s desire ({', '.join(_pmod['matched_desires'])}) sparks ragged breath and eager closeness."
                    )
                if _pmod.get("matched_liked_acts"):
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: {_p_nm} enthusiastically melts into a preferred act ({', '.join(_pmod['matched_liked_acts'])})."
                    )
                if _pmod.get("matched_disliked_acts"):
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: {_p_nm} stiffens slightly through a disliked act ({', '.join(_pmod['matched_disliked_acts'])}), enduring it with muted enthusiasm."
                    )
                if _pmod.get("giving_service_reward"):
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: {_p_nm} visibly thrills with devoted warmth as they focus on pleasing {player_name}."
                    )
                _ocue = str(_pmod.get("openness_cue") or "").strip()
                if _ocue == "warmup_rushed":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: {_p_nm} tenses and flusters at the sudden rush before catching their breath—slower reassurance will win deeper response."
                    )
                elif _ocue == "tender_warmup":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: {_p_nm}'s guard melts visibly under patient, tender warm-up and gentle reassurance."
                    )
                elif _ocue == "hidden_fire_unleashed":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: Behind closed doors and trusting you, {_p_nm}'s modest veil slips—their hidden intensity takes over fiercely."
                    )
                elif _ocue == "bystander_hesitation":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: Aware of nearby strangers, {_p_nm} stays self-conscious and restrained rather than letting go."
                    )
                elif _ocue == "bystander_thrill":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: The nearness of unsuspecting onlookers sparks an audacious thrill through {_p_nm}."
                    )
                _mcue = str(_pmod.get("multipartner_cue") or "").strip()
                if _mcue == "bold_group":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: {_p_nm} leans eagerly into the shared group heat without hesitation."
                    )
                elif _mcue == "shy_group":
                    directives.append(
                        f"[PREFERENCE & SYNERGY CUE]: Sharing the moment with multiple partners leaves {_p_nm} shyly flustered and seeking reassurance."
                    )
            if excitement_res.get("turn_off_terminated"):
                directives.append(
                    "[TURN-OFF TERMINATION DIRECTIVE]: A partner's tolerance snapped after hitting their turn-off; they abruptly pull away, put a firm stop to the intimate encounter, and refuse to continue."
                )

            directives.extend(
                _build_climax_directives(
                    player_name,
                    excitement_res,
                    physical_state,
                    male_refr_active=male_refr_active,
                )
            )

    return {
        "action_classified": act_class,
        "excitement_res": excitement_res,
        "physical_state": physical_state,
        "directives": directives,
        "newly_displaced_garments": newly_displaced_by_actor,
    }
