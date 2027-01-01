"""Excitement delta calculation and preference/anatomy modifier evaluation.

Belongs here: endurance curve math, desire/kink/openness modifiers, and body-part/stature anatomy modifiers.
Does not belong here: actor state tracking (`engine.py`), choice guards (`choice_guards.py`), or DB queries (`db/`).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Dict, List, Optional


def extract_tactile_excitement_multiplier(status_effects: Any) -> float:
    """Extract active tactile excitement multiplier (e.g. Relaxed & Warm massage oil) as >= 1.0."""
    from mechanics.combat.status_effects import extract_status_effect_modifiers

    raw_list = status_effects
    if isinstance(raw_list, str):
        s_raw = raw_list.strip()
        if s_raw.startswith("["):
            try:
                raw_list = json.loads(s_raw)
            except (ValueError, TypeError):
                raw_list = [p.strip() for p in s_raw.split(",") if p.strip()]
        elif s_raw:
            raw_list = [p.strip() for p in s_raw.split(",") if p.strip()]
        else:
            raw_list = []
    if not isinstance(raw_list, (list, tuple, set)):
        return 1.0

    best_mult = 1.0
    for eff in raw_list:
        mods = extract_status_effect_modifiers(eff)
        raw_tactile = float(mods.get("tactile_excitement_mult") or 0.0)
        if raw_tactile <= 0.0 and mods.get("name") == "relaxed & warm":
            raw_tactile = 0.10
        if raw_tactile > 0.0:
            cand = (1.0 + raw_tactile) if raw_tactile < 1.0 else raw_tactile
            if cand > best_mult:
                best_mult = cand
    return round(best_mult, 4)


def calculate_excitement_delta(
    base_stim: int,
    endurance: int,
    sensitive_spot_bonus: bool = False,
    event_arousal_multiplier: float = 1.0,
    anatomy_multiplier: float = 1.0,
    preference_multiplier: float = 1.0,
    tactile_multiplier: float = 1.0,
) -> int:
    """Calculates single-turn excitement delta scaled inversely by endurance and combined anatomy/preference modifiers."""
    if base_stim <= 0:
        return 0
    from mechanics.intimacy.constants import (
        ANATOMY_COMBINED_MULT_MAX,
        ANATOMY_COMBINED_MULT_MIN,
        COMBINED_INTIMATE_MULT_MAX,
        COMBINED_INTIMATE_MULT_MIN,
    )
    safe_end = max(1, min(10, endurance))
    multiplier = 10.0 / (5.0 + safe_end)
    safe_ev = max(0.5, min(2.0, float(event_arousal_multiplier or 1.0)))
    safe_anat = max(
        ANATOMY_COMBINED_MULT_MIN,
        min(ANATOMY_COMBINED_MULT_MAX, float(anatomy_multiplier if anatomy_multiplier is not None else 1.0)),
    )
    safe_pref = max(0.5, min(2.0, float(preference_multiplier if preference_multiplier is not None else 1.0)))
    safe_tactile = max(0.5, min(2.0, float(tactile_multiplier if tactile_multiplier is not None else 1.0)))
    if abs(safe_pref - 1.0) > 1e-6 or abs(safe_tactile - 1.0) > 1e-6:
        combined_mult = max(
            COMBINED_INTIMATE_MULT_MIN,
            min(COMBINED_INTIMATE_MULT_MAX, safe_anat * safe_pref * safe_tactile),
        )
    else:
        combined_mult = safe_anat
    raw_delta = int(round(base_stim * multiplier * safe_ev * combined_mult))
    if sensitive_spot_bonus:
        raw_delta += 6  # +6% flat bonus for targeting revealed sensitive spot (strictly x1.00)
    return max(5, min(35, raw_delta))


_SOFT_STIM_ACT_TYPES = frozenset(
    {
        "manual_give",
        "manual_receive",
        "self_pleasure_player",
        "self_pleasure_partner",
        "self_pleasure_mutual",
    }
)


def calculate_tug_of_war_excitement_delta(
    *,
    is_player: bool,
    endurance: int,
    act_type: str = "penetrative",
    aroused_stacks: int = 0,
    sensitive_spot_bonus: bool = False,
    event_arousal_multiplier: float = 1.0,
    anatomy_multiplier: float = 1.0,
    preference_multiplier: float = 1.0,
    tactile_multiplier: float = 1.0,
    refractory_downgraded: bool = False,
) -> int:
    """Compute tug-of-war genital-only excitement delta per turn.

    - Player baseline: `ceil(100 / (2 + END))` (`END 1 = 3t / 34%`, `END 5 = 7t / 15%`, `END 10 = 12t / 9%`);
      blank slate (ignores `aroused_stacks`).
    - Partner cold baseline: `100 / (5 + END)` (`END 1 = 6t / 17%`, `END 5 = 10t / 10%`, `END 10 = 15t / 7%`);
      scales with partner `aroused_stacks` (`+15%/stack`, up to `+60%` at `×4`).
    - Manual / self-pleasure / refractory-downgraded acts run at `0.85×`.
    """
    from mechanics.intimacy.constants import (
        ANATOMY_COMBINED_MULT_MAX,
        ANATOMY_COMBINED_MULT_MIN,
        AROUSED_STACK_BONUS_PER_STACK,
        AROUSED_STACK_MAX,
        COMBINED_INTIMATE_MULT_MAX,
        COMBINED_INTIMATE_MULT_MIN,
    )

    safe_end = max(1, min(10, int(endurance or 5)))
    type_l = str(act_type or "").strip().lower()
    act_factor = 0.85 if (refractory_downgraded or type_l in _SOFT_STIM_ACT_TYPES) else 1.0
    safe_ev = max(0.5, min(2.0, float(event_arousal_multiplier or 1.0)))
    safe_anat = max(
        ANATOMY_COMBINED_MULT_MIN,
        min(ANATOMY_COMBINED_MULT_MAX, float(anatomy_multiplier if anatomy_multiplier is not None else 1.0)),
    )
    safe_pref = max(0.5, min(2.0, float(preference_multiplier if preference_multiplier is not None else 1.0)))
    safe_tactile = max(0.5, min(2.0, float(tactile_multiplier if tactile_multiplier is not None else 1.0)))

    if is_player:
        base_rate = float(math.ceil(100.0 / (2.0 + safe_end)))
        aroused_mult = 1.0
    else:
        base_rate = 100.0 / (5.0 + safe_end)
        safe_stacks = max(0, min(AROUSED_STACK_MAX, int(aroused_stacks or 0)))
        aroused_mult = 1.0 + (AROUSED_STACK_BONUS_PER_STACK * safe_stacks)

    combined_mult = max(
        COMBINED_INTIMATE_MULT_MIN,
        min(COMBINED_INTIMATE_MULT_MAX, safe_anat * safe_pref * safe_tactile * aroused_mult),
    )
    raw_delta = int(round(base_rate * act_factor * safe_ev * combined_mult))
    if sensitive_spot_bonus and not is_player:
        raw_delta += 6
    return max(5, min(35, raw_delta))


def evaluate_preference_excitement_modifiers(
    partner_contact: Optional[Dict[str, Any]],
    act_type: str,
    action_str: str = "",
    sub_intent: str = "",
    partner_classification: Optional[Dict[str, Any]] = None,
    *,
    relationship_score: int = 0,
    relationship_track: str = "platonic",
    shared_intimate_count: int = 0,
    is_hostile: bool = False,
    has_bystanders: bool = False,
    partner_count: int = 1,
    partner_current_excitement: int = 0,
    player_char: Optional[Dict[str, Any]] = None,
    scene_position: str = "",
    choice_pref_ids: Optional[List[str]] = None,
    is_round_two: bool = False,
    is_abrupt_exit: bool = False,
    partner_satisfaction: str = "",
    attentive_matches: int = 0,
    check_tier: str = "success",
) -> Dict[str, Any]:
    """Evaluates unified Intimate Preferences, 5-tier outcomes (never hard-stopping), Curious Firsts, Openness pacing/privacy/multi-partner, Giving/Service reward, resonance cues, and discovery emission."""
    from mechanics.intimacy.constants import (
        ACT_DISLIKE_EXCITEMENT_MULT,
        ACT_LIKE_EXCITEMENT_MULT,
        COMBINED_INTIMATE_MULT_MAX,
        COMBINED_INTIMATE_MULT_MIN,
        CRIT_SUCCESS_EXCITEMENT_MULT,
        CURIOUS_FIRST_EXCITEMENT_MULT,
        DESIRE_EXCITEMENT_MULT,
        GIVING_SERVICE_PLAYER_MULT,
        KINK_EXCITEMENT_MULT,
        OPENNESS_BOLD_MOMENTUM_MULT,
        OPENNESS_BYSTANDER_DAMPEN_MULT,
        OPENNESS_BYSTANDER_THRILL_MULT,
        OPENNESS_HIDDEN_FIRE_MULT,
        OPENNESS_MULTIPARTNER_BOLD_MULT,
        OPENNESS_MULTIPARTNER_SHY_MULT,
        OPENNESS_RUSHED_AROUSAL_THRESHOLD,
        OPENNESS_RUSHED_WARMUP_MULT,
        OPENNESS_TENDER_FOREPLAY_MULT,
        PARTNER_VORACIOUS_PLAYER_MULT,
    )
    from mechanics.intimacy.logic import (
        compute_with_you_comfort,
        match_sensitive_spots,
        normalize_openness_tier,
        resolve_openness_contrast,
    )
    from mechanics.intimacy.preferences import (
        INTIMATE_PREFERENCE_CATALOG,
        evaluate_turn_preferences,
        ids_to_names,
        normalize_intimate_preferences,
        resolve_preference_id,
    )

    n_char = partner_contact if isinstance(partner_contact, dict) else {}
    n_app = _coerce_app_dict(n_char)
    cl = partner_classification if isinstance(partner_classification, dict) else {}
    npc_name = str(n_char.get("name") or "").strip()

    type_l = str(act_type or "").strip().lower()
    sub_l = str(sub_intent or "").strip().lower()
    act_l = str(action_str or "").lower()
    tier_norm = str(check_tier or "success").strip().lower()
    if tier_norm == "critical_success":
        tier_norm = "crit_success"
    elif tier_norm == "critical_failure":
        tier_norm = "crit_fail"
    elif tier_norm == "failure":
        tier_norm = "fail"
    elif tier_norm == "mixed_success":
        tier_norm = "partial_success"

    discoveries: List[Dict[str, str]] = []
    resonance_events: List[Dict[str, str]] = []

    eval_res = evaluate_turn_preferences(
        n_app,
        action_text=act_l,
        scene_position=scene_position,
        sub_intent=sub_l,
        act_type=type_l,
        status_effects=n_char.get("status_effects") or (player_char or {}).get("status_effects"),
        has_bystanders=has_bystanders,
        is_active_intimacy=(type_l != "none"),
        is_round_two=is_round_two,
        is_abrupt_exit=is_abrupt_exit,
        partner_satisfaction=partner_satisfaction,
        choice_pref_ids=choice_pref_ids,
    )

    matched_dislike_ids_pre = list(eval_res.get("matched_dislike_ids") or [])
    matched_beh_ids_pre = list(eval_res.get("matched_behavioral_dislike_ids") or [])
    custom_to_hits_pre = list(eval_res.get("custom_turn_off_hits") or [])
    has_behavioral_hit = bool(cl.get("turn_off_triggered") or matched_beh_ids_pre or custom_to_hits_pre)
    has_any_dislike_hit = bool(matched_dislike_ids_pre or has_behavioral_hit)
    dislike_won_over = False

    # Fail / crit_fail on a dislike: emit discovery + dislike resonance (never hard_limit, never stops scene)
    if has_any_dislike_hit and tier_norm in ("fail", "crit_fail"):
        dis_names_f = ids_to_names(matched_dislike_ids_pre) + custom_to_hits_pre
        if not dis_names_f:
            raw_to = str(n_app.get("turn_offs") or n_app.get("act_dislikes") or "").strip()
            if raw_to and raw_to.lower() not in ("none", "unknown"):
                first_to = [x.strip() for x in raw_to.split(",") if x.strip()][0]
                dis_names_f.append(first_to)
                cand_id = resolve_preference_id(first_to)
                if cand_id and cand_id not in matched_dislike_ids_pre:
                    matched_dislike_ids_pre.append(cand_id)
        if npc_name and dis_names_f:
            for idx, d_nm in enumerate(dis_names_f[:2]):
                d_id = matched_dislike_ids_pre[idx] if idx < len(matched_dislike_ids_pre) else resolve_preference_id(d_nm)
                sp_d = INTIMATE_PREFERENCE_CATALOG.get(d_id)
                cat_d = "turn_off" if (sp_d and sp_d.domain == "dealbreakers") or (d_nm in custom_to_hits_pre) else "act_pref"
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": cat_d,
                    "fact_key": f"{cat_d}:{d_id or d_nm.lower()}",
                    "fact_value": d_nm,
                })
                resonance_events.append({
                    "kind": "dislike",
                    "pref_id": d_id,
                    "label": d_nm,
                    "partner": npc_name,
                })
        return {
            "player_multiplier": 1.0,
            "partner_multiplier": 1.0,
            "matched_desires": [],
            "matched_kinks": [],
            "matched_liked_acts": [],
            "matched_disliked_acts": dis_names_f,
            "matched_dislike_ids": matched_dislike_ids_pre,
            "matched_behavioral_dislike_ids": matched_beh_ids_pre,
            "matched_hard_limits": [],
            "dislike_won_over": False,
            "curious_fulfilled": [],
            "giving_service_reward": False,
            "resonance_events": resonance_events,
            "discoveries": discoveries,
        }

    # Spots discovery + resonance if matched
    matched_spots = match_sensitive_spots(act_l, n_app.get("sensitive_spots"))
    if cl.get("sensitive_spot_matched") and cl.get("matched_spot") and cl["matched_spot"] != "Anal Intimacy":
        raw_sp = re.sub(r'\([^)]*\)', '', str(cl["matched_spot"])).strip()
        if npc_name and raw_sp:
            discoveries.append({
                "npc_name": npc_name,
                "fact_category": "sensitive_spot",
                "fact_key": f"sensitive_spot:{raw_sp.lower()}",
                "fact_value": raw_sp,
            })
            resonance_events.append({
                "kind": "spot",
                "pref_id": "",
                "label": raw_sp,
                "partner": npc_name,
            })
    elif matched_spots and npc_name:
        for ms in matched_spots[:1]:
            raw_sp = re.sub(r'\([^)]*\)', '', ms).strip()
            if raw_sp:
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "sensitive_spot",
                    "fact_key": f"sensitive_spot:{raw_sp.lower()}",
                    "fact_value": raw_sp,
                })
                resonance_events.append({
                    "kind": "spot",
                    "pref_id": "",
                    "label": raw_sp,
                    "partner": npc_name,
                })

    matched_touch_ids = list(eval_res["matched_touch_pacing_ids"])
    matched_act_ids = list(eval_res["matched_act_like_ids"])
    matched_kink_ids = list(eval_res["matched_kink_ids"])
    matched_dislike_ids = list(matched_dislike_ids_pre)
    curious_ids = list(eval_res["matched_curious_ids"]) if tier_norm not in ("fail", "crit_fail") else []

    matched_desires = ids_to_names(matched_touch_ids) + list(eval_res["custom_like_hits"])
    matched_kinks = ids_to_names(matched_kink_ids)
    matched_liked_acts = ids_to_names(matched_act_ids)
    matched_disliked_acts = ids_to_names(matched_dislike_ids) + custom_to_hits_pre
    curious_names = ids_to_names(curious_ids)

    partner_mult = 1.0
    player_mult = 1.0

    if matched_desires:
        partner_mult *= DESIRE_EXCITEMENT_MULT
        if npc_name:
            for idx, d_item in enumerate(matched_desires[:2]):
                d_id = matched_touch_ids[idx] if idx < len(matched_touch_ids) else resolve_preference_id(d_item)
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "desire",
                    "fact_key": f"desire:{d_id or d_item.lower()}",
                    "fact_value": d_item,
                })
                resonance_events.append({
                    "kind": "like",
                    "pref_id": d_id,
                    "label": d_item,
                    "partner": npc_name,
                })

    if matched_kinks:
        partner_mult *= KINK_EXCITEMENT_MULT
        if npc_name:
            for idx, k_item in enumerate(matched_kinks[:1]):
                k_id = matched_kink_ids[idx] if idx < len(matched_kink_ids) else resolve_preference_id(k_item)
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "kink",
                    "fact_key": f"kink:{k_id or k_item.lower()}",
                    "fact_value": k_item,
                })
                resonance_events.append({
                    "kind": "kink",
                    "pref_id": k_id,
                    "label": k_item,
                    "partner": npc_name,
                })

    if matched_liked_acts:
        partner_mult *= ACT_LIKE_EXCITEMENT_MULT
        if npc_name:
            for idx, a_item in enumerate(matched_liked_acts[:2]):
                a_id = matched_act_ids[idx] if idx < len(matched_act_ids) else resolve_preference_id(a_item)
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "act_pref",
                    "fact_key": f"act_pref:{a_id or a_item.lower()}",
                    "fact_value": a_item,
                })
                if a_id and a_id in curious_ids:
                    resonance_events.append({
                        "kind": "curious_first",
                        "pref_id": a_id,
                        "label": a_item,
                        "partner": npc_name,
                    })
                else:
                    resonance_events.append({
                        "kind": "like",
                        "pref_id": a_id,
                        "label": a_item,
                        "partner": npc_name,
                    })

    if curious_ids:
        partner_mult *= CURIOUS_FIRST_EXCITEMENT_MULT

    if matched_disliked_acts:
        if tier_norm == "crit_success":
            # Won over in the moment: waive dislike penalty to 1.0x (dislike still logged on dossier)
            dislike_won_over = True
        else:
            partner_mult *= ACT_DISLIKE_EXCITEMENT_MULT
        if npc_name:
            for idx, a_item in enumerate(matched_disliked_acts[:2]):
                a_id = matched_dislike_ids[idx] if idx < len(matched_dislike_ids) else resolve_preference_id(a_item)
                sp_d = INTIMATE_PREFERENCE_CATALOG.get(a_id)
                cat_d = (
                    "turn_off"
                    if (sp_d and sp_d.domain == "dealbreakers") or (a_item in custom_to_hits_pre)
                    else ("act_pref" if (not sp_d or sp_d.domain == "acts_positions") else "desire")
                )
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": cat_d,
                    "fact_key": f"{cat_d}:{a_id or a_item.lower()}",
                    "fact_value": a_item,
                })
                resonance_events.append({
                    "kind": "dislike",
                    "pref_id": a_id,
                    "label": a_item,
                    "partner": npc_name,
                })
    elif tier_norm == "crit_success":
        partner_mult *= CRIT_SUCCESS_EXCITEMENT_MULT

    # Giving / Service-Oriented Dual Reward (oral_receive & manual_receive + giving_oral/manual_giving/devoted)
    u_prefs = normalize_intimate_preferences(n_app)
    u_likes_set = set(u_prefs.get("likes") or [])
    dyn_str = str(n_app.get("intimate_dynamic") or n_app.get("dynamic") or "").lower()
    eff_act = sub_l or type_l
    giving_service_reward = False
    if eff_act in ("oral_receive", "manual_receive"):
        if (
            "service" in dyn_str
            or "devoted" in dyn_str
            or (eff_act == "oral_receive" and "giving_oral" in u_likes_set)
            or (eff_act == "manual_receive" and "manual_giving" in u_likes_set)
        ):
            giving_service_reward = True
            player_mult *= GIVING_SERVICE_PLAYER_MULT
    if "voracious" in dyn_str and eff_act in (
        "intercourse",
        "penetrative",
        "oral_receive",
        "manual_receive",
        "oral_mutual",
        "anal_receive",
    ):
        player_mult *= PARTNER_VORACIOUS_PLAYER_MULT

    # Openness + With-You Comfort + Gap-Moe Contrast + Bystander + Multi-Partner Scaling
    openness_cue = ""
    multipartner_cue = ""
    raw_open_ev = n_app.get("erotic_openness") or n_app.get("openness")
    if raw_open_ev not in (None, ""):
        op_tier = normalize_openness_tier(raw_open_ev)
        dem_ev = str(n_app.get("intimate_demeanor") or n_char.get("demeanor") or "")
        dyn_ev = str(n_app.get("intimate_dynamic") or n_app.get("dynamic") or "")
        ic_ev = str(n_app.get("intercourse_experience") or n_app.get("predetermined_intercourse") or "")
        eff_score = int(relationship_score or n_char.get("relationship_score", n_char.get("score", 0)) or 0)
        eff_track = str(relationship_track if relationship_track != "platonic" else (n_char.get("relationship_track") or n_char.get("track") or "platonic"))
        eff_shared = int(shared_intimate_count or (n_char.get("shared_intimacy_stats") or {}).get("shared_encounters") or len(n_char.get("gameplay_intimate_events") or []) or 0)
        eff_hostile = bool(is_hostile or str(n_char.get("disposition") or "").strip().lower() == "hostile")

        pre_comf = compute_with_you_comfort(
            op_tier,
            relationship_score=eff_score,
            relationship_track=eff_track,
            shared_intimate_count=eff_shared,
            is_hostile=eff_hostile,
            attentive_matches=attentive_matches,
        )
        contrast_ev = resolve_openness_contrast(
            op_tier,
            dem_ev,
            dyn_ev,
            intercourse_experience=ic_ev,
            shared_intimate_count=eff_shared,
            comfort_stage=pre_comf["stage"],
        )
        comf_ev = compute_with_you_comfort(
            op_tier,
            relationship_score=eff_score,
            relationship_track=eff_track,
            shared_intimate_count=eff_shared,
            is_hostile=eff_hostile,
            contrast_archetype=contrast_ev["archetype"],
            bluff_crack_active=contrast_ev["bluff_crack_active"],
            attentive_matches=attentive_matches,
        )

        needs_warmup = (
            (op_tier == "prude" and comf_ev["stage"] in ("guarded", "warming_up"))
            or (contrast_ev["archetype"] == "all_talk_tease" and contrast_ev["bluff_crack_active"])
        )
        is_explicit_fast = type_l in ("penetrative", "anal_give", "anal_receive") or any(
            k in act_l for k in ("rush", "hurry", "force", "slam", "shove", "straight inside", "skip foreplay", "thrust", "penetrat")
        )
        is_tender_foreplay = (type_l == "foreplay_nongenital" and not is_explicit_fast) or any(
            k in act_l for k in ("gentle", "gently", "slow", "slowly", "tender", "tenderly", "reassur", "warm up", "caress", "kiss")
        )
        if needs_warmup:
            if is_explicit_fast and int(partner_current_excitement or 0) < OPENNESS_RUSHED_AROUSAL_THRESHOLD:
                partner_mult *= OPENNESS_RUSHED_WARMUP_MULT
                openness_cue = "warmup_rushed"
            elif is_tender_foreplay:
                partner_mult *= OPENNESS_TENDER_FOREPLAY_MULT
                openness_cue = "tender_warmup"

        if op_tier in ("bold", "shameless") and not (contrast_ev["archetype"] == "all_talk_tease" and contrast_ev["bluff_crack_active"]):
            if any(k in act_l for k in ("teas", "dirty", "urgent", "passion", "bold", "claim", "deep", "eager", "hard", "fast")):
                partner_mult *= OPENNESS_BOLD_MOMENTUM_MULT
        if contrast_ev["archetype"] == "hidden_fire" and contrast_ev["mechanical_active"] and not has_bystanders:
            partner_mult *= OPENNESS_HIDDEN_FIRE_MULT
            if not openness_cue:
                openness_cue = "hidden_fire_unleashed"

        if has_bystanders:
            has_public_thrill = (
                u_prefs.get("signature_kink") in ("kink_public_thrill", "kink_mirror_exhibition", "kink_mutual_voyeurism")
                or any(k in f"{n_app.get('fetishes') or ''} {n_app.get('desires_and_kinks') or ''} {n_app.get('turn_ons') or ''}".lower() for k in ("public", "exhibition", "risk of being caught", "voyeur"))
            )
            if op_tier in ("prude", "moderate") and not has_public_thrill:
                partner_mult *= OPENNESS_BYSTANDER_DAMPEN_MULT
                openness_cue = "bystander_hesitation"
            elif op_tier == "shameless" or (op_tier == "bold" and has_public_thrill):
                partner_mult *= OPENNESS_BYSTANDER_THRILL_MULT
                openness_cue = "bystander_thrill"

        if int(partner_count or 1) >= 2:
            if op_tier in ("bold", "shameless"):
                partner_mult *= OPENNESS_MULTIPARTNER_BOLD_MULT
                multipartner_cue = "bold_group"
            elif op_tier == "prude" or (op_tier == "moderate" and comf_ev["stage"] == "guarded"):
                if comf_ev["stage"] != "trusting_private":
                    partner_mult *= OPENNESS_MULTIPARTNER_SHY_MULT
                    multipartner_cue = "shy_group"

    partner_tactile_mult = extract_tactile_excitement_multiplier(n_char.get("status_effects"))
    player_tactile_mult = extract_tactile_excitement_multiplier((player_char or {}).get("status_effects"))
    if type_l != "none":
        if partner_tactile_mult > 1.0:
            partner_mult *= partner_tactile_mult
        if player_tactile_mult > 1.0:
            player_mult *= player_tactile_mult

    partner_mult = max(COMBINED_INTIMATE_MULT_MIN, min(COMBINED_INTIMATE_MULT_MAX, partner_mult))
    player_mult = max(COMBINED_INTIMATE_MULT_MIN, min(COMBINED_INTIMATE_MULT_MAX, player_mult))

    return {
        "player_multiplier": round(player_mult, 4),
        "partner_multiplier": round(partner_mult, 4),
        "tactile_excitement_mult": round(partner_tactile_mult, 4),
        "matched_desires": matched_desires,
        "matched_kinks": matched_kinks,
        "matched_liked_acts": matched_liked_acts,
        "matched_disliked_acts": matched_disliked_acts,
        "matched_dislike_ids": matched_dislike_ids,
        "matched_behavioral_dislike_ids": matched_beh_ids_pre,
        "matched_hard_limits": [],
        "dislike_won_over": dislike_won_over,
        "curious_fulfilled": curious_names,
        "curious_fulfilled_ids": curious_ids,
        "giving_service_reward": giving_service_reward,
        "openness_cue": openness_cue,
        "multipartner_cue": multipartner_cue,
        "resonance_events": resonance_events,
        "discoveries": discoveries,
    }


def _coerce_app_dict(entity: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(entity, dict):
        return {}
    app = entity.get("appearance")
    if isinstance(app, str):
        try:
            parsed = json.loads(app)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return dict(app) if isinstance(app, dict) else {}


def _clean_anatomy_raw(val: Any) -> str:
    s = str(val or "").strip()
    if s.lower() in ("", "none", "unknown", "null", "n/a", "false", "0"):
        return ""
    return s


def _size_tier_to_pref_bucket(tier: str) -> Optional[str]:
    t = str(tier or "").strip().lower()
    if t in ("flat", "small"):
        return "smaller"
    if t in ("large", "huge"):
        return "bigger"
    return None


def detect_targeted_anatomy_parts(
    action_str: str,
    act_type: str = "",
    sub_intent: str = "",
) -> set[str]:
    """Detects whether the turn directly targets breasts ('bb') or rear/anal ('ass')."""
    targeted: set[str] = set()
    act_l = str(action_str or "").lower()
    sub_l = str(sub_intent or "").strip().lower()
    type_l = str(act_type or "").strip().lower()

    if re.search(
        r"\b(breasts?|bust|cleavage|nipples?|boobs?|tits?|titties|titjob|paizuri|underbust|bosom|(?<!treasure )chest)\b",
        act_l,
    ):
        targeted.add("bb")

    if (
        type_l in ("anal_give", "anal_receive")
        or sub_l in ("anal_give", "anal_receive", "anal_mutual")
        or re.search(
            r"\b(ass|asshole|arse|rear|rear\s+entry|butt|butts|buttocks?|butt[\s\-]?cheeks?|ass[\s\-]?cheeks?|booty|glutes?|spank|spanks|spanking|backdoor|anal|anally|pegging|doggy|doggy[\s\-]?style|from\s+behind)\b",
            act_l,
        )
    ):
        targeted.add("ass")

    return targeted


def evaluate_anatomy_excitement_modifiers(
    player_char: Optional[Dict[str, Any]],
    partner_contact: Optional[Dict[str, Any]],
    act_type: str,
    action_str: str = "",
    sub_intent: str = "",
    partner_classification: Optional[Dict[str, Any]] = None,
    refractory_downgraded: bool = False,
    targeted_parts: Optional[set[str]] = None,
) -> Dict[str, Any]:
    """Evaluates PP penetrative multiplier (bidirectional) and NPC BB/Ass size preferences (ambient + targeted)."""
    from mechanics.intimacy.constants import (
        ANATOMY_COMBINED_MULT_MAX,
        ANATOMY_COMBINED_MULT_MIN,
        BODY_PREF_AMBIENT_DISLIKE_MULT,
        BODY_PREF_AMBIENT_LIKE_MULT,
        BODY_PREF_TARGETED_DISLIKE_MULT,
        BODY_PREF_TARGETED_LIKE_MULT,
        PP_PENETRATIVE_MULTIPLIERS,
    )
    from mechanics.intimacy.appearance import (
        classify_asset_size_tier,
        classify_rear_size_tier,
        is_feral_rear_excluded,
    )
    from mechanics.intimacy.generation import (
        generate_dynamic_body_preferences,
        normalize_body_preferences,
    )

    p_char = player_char if isinstance(player_char, dict) else {}
    n_char = partner_contact if isinstance(partner_contact, dict) else {}
    p_app = _coerce_app_dict(p_char)
    n_app = _coerce_app_dict(n_char)
    cl = partner_classification if isinstance(partner_classification, dict) else {}

    p_gender_l = str(p_char.get("gender") or p_app.get("gender") or "").strip().lower()
    n_gender_l = str(n_char.get("gender") or n_app.get("gender") or "").strip().lower()
    from mechanics.characters.persona.core import is_female_gender, is_male_gender

    p_is_male = is_male_gender(p_gender_l)
    p_is_female = is_female_gender(p_gender_l)
    n_is_male = is_male_gender(n_gender_l)
    n_is_female = is_female_gender(n_gender_l)

    raw_p_pp = _clean_anatomy_raw(p_char.get("penis_size") or p_app.get("penis_size"))
    raw_n_pp = _clean_anatomy_raw(n_char.get("penis_size") or n_app.get("penis_size"))
    p_has_pp = bool(raw_p_pp) or (p_is_male and not p_is_female)
    n_has_pp = bool(raw_n_pp) or (n_is_male and not n_is_female)

    p_pp_tier = classify_asset_size_tier(raw_p_pp, "male") if raw_p_pp else "average"
    n_pp_tier = classify_asset_size_tier(raw_n_pp, "male") if raw_n_pp else "average"

    type_l = str(act_type or "").strip().lower()
    act_l = str(action_str or "").lower()
    targets = targeted_parts if targeted_parts is not None else detect_targeted_anatomy_parts(action_str, type_l, sub_intent)

    # 1. Bidirectional PP penetrative multiplier (strictly penetrative / anal_give / anal_receive only)
    p_pp_mult = 1.0
    n_pp_mult = 1.0
    penetrator_side: Optional[str] = None
    penetrator_pp_tier = "average"

    if (not refractory_downgraded) and type_l in ("penetrative", "anal_give", "anal_receive"):
        if type_l == "anal_give":
            if p_has_pp:
                n_pp_mult = PP_PENETRATIVE_MULTIPLIERS.get(p_pp_tier, 1.0)
                penetrator_side = "player"
                penetrator_pp_tier = p_pp_tier
        elif type_l == "anal_receive":
            if n_has_pp:
                p_pp_mult = PP_PENETRATIVE_MULTIPLIERS.get(n_pp_tier, 1.0)
                penetrator_side = "partner"
                penetrator_pp_tier = n_pp_tier
        else:
            if p_has_pp and not n_has_pp:
                n_pp_mult = PP_PENETRATIVE_MULTIPLIERS.get(p_pp_tier, 1.0)
                penetrator_side = "player"
                penetrator_pp_tier = p_pp_tier
            elif n_has_pp and not p_has_pp:
                p_pp_mult = PP_PENETRATIVE_MULTIPLIERS.get(n_pp_tier, 1.0)
                penetrator_side = "partner"
                penetrator_pp_tier = n_pp_tier
            elif p_has_pp and n_has_pp:
                if any(cue in act_l for cue in ("inside you", "inside me", "into you", "into me", "fucks you", "fucks me", "takes you", "rides his", "ride him")):
                    p_pp_mult = PP_PENETRATIVE_MULTIPLIERS.get(n_pp_tier, 1.0)
                    penetrator_side = "partner"
                    penetrator_pp_tier = n_pp_tier
                else:
                    n_pp_mult = PP_PENETRATIVE_MULTIPLIERS.get(p_pp_tier, 1.0)
                    penetrator_side = "player"
                    penetrator_pp_tier = p_pp_tier

    # 2. Player BB & Ass size buckets (strict guard: male without breast_size -> None, feral myobu_fox -> skip rear)
    player_race = str(p_char.get("race") or p_app.get("race") or "").strip().lower()
    npc_race = str(n_char.get("race") or n_app.get("race") or "").strip().lower()

    raw_p_bb = _clean_anatomy_raw(p_char.get("breast_size") or p_app.get("breast_size"))
    bb_bucket = _size_tier_to_pref_bucket(classify_asset_size_tier(raw_p_bb, "female")) if raw_p_bb else None

    raw_p_rear = _clean_anatomy_raw(p_char.get("rear_size") or p_app.get("rear_size"))
    if raw_p_rear and not is_feral_rear_excluded(player_race) and not is_feral_rear_excluded(npc_race):
        ass_bucket = _size_tier_to_pref_bucket(classify_rear_size_tier(raw_p_rear))
    else:
        ass_bucket = None

    # 3. NPC BB & Ass preferences (preserve explicit []; lazy-seed only real legacy contact records)
    has_pref_keys = (
        ("body_likes" in n_app and n_app["body_likes"] is not None)
        or ("body_dislikes" in n_app and n_app["body_dislikes"] is not None)
        or ("body_likes" in n_char and n_char["body_likes"] is not None)
        or ("body_dislikes" in n_char and n_char["body_dislikes"] is not None)
    )
    if has_pref_keys:
        npc_likes, npc_dislikes = normalize_body_preferences(
            n_char.get("body_likes") if "body_likes" in n_char else n_app.get("body_likes"),
            n_char.get("body_dislikes") if "body_dislikes" in n_char else n_app.get("body_dislikes"),
        )
    elif n_app and not is_feral_rear_excluded(npc_race):
        seed_str = f"{n_char.get('desc', '')}_{npc_race}_{n_char.get('name', '')}".encode("utf-8")
        h_val = int(hashlib.md5(seed_str).hexdigest(), 16)
        seeded = generate_dynamic_body_preferences(h_val)
        npc_likes = list(seeded.get("body_likes") or [])
        npc_dislikes = list(seeded.get("body_dislikes") or [])
    else:
        npc_likes, npc_dislikes = [], []

    bb_mult = 1.0
    ass_mult = 1.0
    height_mult = 1.0
    physique_mult = 1.0
    triggered_prefs: List[Dict[str, Any]] = []
    partner_active = bool(cl.get("partner_stimulated", True)) and not bool(cl.get("turn_off_triggered", False))
    npc_name = str(n_char.get("name") or "").strip()

    if partner_active:
        if bb_bucket is not None:
            bb_key = f"{bb_bucket}_bb"
            bb_targeted = "bb" in targets
            if bb_key in npc_likes:
                bb_mult = BODY_PREF_TARGETED_LIKE_MULT if bb_targeted else BODY_PREF_AMBIENT_LIKE_MULT
                triggered_prefs.append({
                    "npc_name": npc_name,
                    "fact_category": "body_pref",
                    "fact_key": f"body_pref:{bb_key}",
                    "fact_value": bb_key,
                    "sentiment": "like",
                    "part": "bb",
                    "targeted": bb_targeted,
                })
            elif bb_key in npc_dislikes:
                bb_mult = BODY_PREF_TARGETED_DISLIKE_MULT if bb_targeted else BODY_PREF_AMBIENT_DISLIKE_MULT
                triggered_prefs.append({
                    "npc_name": npc_name,
                    "fact_category": "body_pref",
                    "fact_key": f"body_pref:{bb_key}",
                    "fact_value": bb_key,
                    "sentiment": "dislike",
                    "part": "bb",
                    "targeted": bb_targeted,
                })

        if ass_bucket is not None:
            ass_key = f"{ass_bucket}_ass"
            ass_targeted = "ass" in targets
            if ass_key in npc_likes:
                ass_mult = BODY_PREF_TARGETED_LIKE_MULT if ass_targeted else BODY_PREF_AMBIENT_LIKE_MULT
                triggered_prefs.append({
                    "npc_name": npc_name,
                    "fact_category": "body_pref",
                    "fact_key": f"body_pref:{ass_key}",
                    "fact_value": ass_key,
                    "sentiment": "like",
                    "part": "ass",
                    "targeted": ass_targeted,
                })
            elif ass_key in npc_dislikes:
                ass_mult = BODY_PREF_TARGETED_DISLIKE_MULT if ass_targeted else BODY_PREF_AMBIENT_DISLIKE_MULT
                triggered_prefs.append({
                    "npc_name": npc_name,
                    "fact_category": "body_pref",
                    "fact_key": f"body_pref:{ass_key}",
                    "fact_value": ass_key,
                    "sentiment": "dislike",
                    "part": "ass",
                    "targeted": ass_targeted,
                })

        from mechanics.intimacy.logic import evaluate_height_preference, evaluate_physique_preference

        p_height_app = dict(p_app)
        if p_char.get("stature") and not p_height_app.get("stature"):
            p_height_app["stature"] = p_char.get("stature")
        if p_char.get("physique") and not p_height_app.get("physique"):
            p_height_app["physique"] = p_char.get("physique")
        n_height_app = dict(n_app)
        if n_char.get("stature") and not n_height_app.get("stature"):
            n_height_app["stature"] = n_char.get("stature")
        if "body_likes" in n_char and n_char.get("body_likes") is not None and "body_likes" not in n_height_app:
            n_height_app["body_likes"] = n_char.get("body_likes")
        if "body_dislikes" in n_char and n_char.get("body_dislikes") is not None and "body_dislikes" not in n_height_app:
            n_height_app["body_dislikes"] = n_char.get("body_dislikes")
        if "height_pref_seeded" in n_char and n_char.get("height_pref_seeded") is not None and "height_pref_seeded" not in n_height_app:
            n_height_app["height_pref_seeded"] = n_char.get("height_pref_seeded")
        if "physique_pref_seeded" in n_char and n_char.get("physique_pref_seeded") is not None and "physique_pref_seeded" not in n_height_app:
            n_height_app["physique_pref_seeded"] = n_char.get("physique_pref_seeded")
        if n_char.get("desc") and "desc" not in n_height_app:
            n_height_app["desc"] = n_char.get("desc")
        npc_traits_mod = n_char.get("unlocked_traits") or n_char.get("traits")

        h_eval = evaluate_height_preference(
            p_height_app,
            n_height_app,
            npc_gender=n_gender_l,
            npc_race=npc_race,
            npc_name=npc_name,
            player_race=player_race,
            npc_traits=npc_traits_mod,
        )
        height_mult = float(h_eval.get("excitement_mult", 1.0))
        h_tp = h_eval.get("triggered_pref")
        if isinstance(h_tp, dict) and h_tp.get("fact_key"):
            triggered_prefs.append(h_tp)

        p_eval = evaluate_physique_preference(
            p_height_app,
            n_height_app,
            npc_gender=n_gender_l,
            npc_race=npc_race,
            npc_name=npc_name,
            player_race=player_race,
            npc_traits=npc_traits_mod,
        )
        physique_mult = float(p_eval.get("excitement_mult", 1.0))
        p_tp = p_eval.get("triggered_pref")
        if isinstance(p_tp, dict) and p_tp.get("fact_key"):
            triggered_prefs.append(p_tp)

    n_combined = max(
        ANATOMY_COMBINED_MULT_MIN,
        min(ANATOMY_COMBINED_MULT_MAX, n_pp_mult * bb_mult * ass_mult * height_mult * physique_mult),
    )
    p_combined = max(ANATOMY_COMBINED_MULT_MIN, min(ANATOMY_COMBINED_MULT_MAX, p_pp_mult))

    return {
        "player_multiplier": round(p_combined, 4),
        "partner_multiplier": round(n_combined, 4),
        "pp_player_mult": p_pp_mult,
        "pp_partner_mult": n_pp_mult,
        "bb_mult": bb_mult,
        "ass_mult": ass_mult,
        "height_mult": height_mult,
        "physique_mult": physique_mult,
        "penetrator_side": penetrator_side,
        "penetrator_pp_tier": penetrator_pp_tier,
        "triggered_preferences": triggered_prefs,
    }
