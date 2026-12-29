"""Excitement delta calculation and preference/anatomy modifier evaluation.

Belongs here: endurance curve math, desire/kink/openness modifiers, and body-part/stature anatomy modifiers.
Does not belong here: actor state tracking (`engine.py`), choice guards (`choice_guards.py`), or DB queries (`db/`).
"""
from __future__ import annotations

import hashlib
import json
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
) -> Dict[str, Any]:
    """Evaluates Desires, Active Kinks, Liked/Disliked Acts, Openness pacing/privacy/multi-partner, Giving/Service reward, and discovery emission."""
    from mechanics.intimacy.constants import (
        ACT_DISLIKE_EXCITEMENT_MULT,
        ACT_LIKE_EXCITEMENT_MULT,
        COMBINED_INTIMATE_MULT_MAX,
        COMBINED_INTIMATE_MULT_MIN,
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
    )
    from mechanics.intimacy.logic import (
        compute_with_you_comfort,
        match_act_preferences,
        match_desires_and_kinks,
        match_sensitive_spots,
        normalize_openness_tier,
        resolve_openness_contrast,
    )

    n_char = partner_contact if isinstance(partner_contact, dict) else {}
    n_app = _coerce_app_dict(n_char)
    cl = partner_classification if isinstance(partner_classification, dict) else {}
    npc_name = str(n_char.get("name") or "").strip()

    type_l = str(act_type or "").strip().lower()
    sub_l = str(sub_intent or "").strip().lower()
    act_l = str(action_str or "").lower()

    turn_off_hit = bool(cl.get("turn_off_triggered"))
    discoveries: List[Dict[str, str]] = []

    if turn_off_hit:
        raw_to = str(n_app.get("turn_offs") or "").strip()
        if npc_name and raw_to and raw_to.lower() not in ("none", "unknown"):
            from mechanics.intimacy.constants import TURN_OFF_DETECTION_REGISTRY
            matched_to = None
            for reg in TURN_OFF_DETECTION_REGISTRY:
                if reg["name"].lower() in raw_to.lower() and any(
                    (kw in act_l) if " " in kw else bool(re.search(r'\b' + re.escape(kw) + r'\b', act_l))
                    for kw in reg["keywords"]
                ):
                    matched_to = reg["name"]
                    break
            if not matched_to:
                matched_to = [x.strip() for x in raw_to.split(",") if x.strip()][0]
            discoveries.append({
                "npc_name": npc_name,
                "fact_category": "turn_off",
                "fact_key": f"turn_off:{matched_to.lower()}",
                "fact_value": matched_to,
            })
        return {
            "player_multiplier": 1.0,
            "partner_multiplier": 1.0,
            "matched_desires": [],
            "matched_kinks": [],
            "matched_liked_acts": [],
            "matched_disliked_acts": [],
            "giving_service_reward": False,
            "discoveries": discoveries,
        }

    # Spots discovery if matched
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

    matched_desires, matched_kinks = match_desires_and_kinks(
        act_l,
        n_app.get("desires_and_kinks") or n_app.get("turn_ons"),
        n_app.get("fetishes"),
    )
    matched_liked_acts, matched_disliked_acts = match_act_preferences(
        act_l,
        n_app.get("act_likes"),
        n_app.get("act_dislikes"),
        sub_intent=sub_l,
        act_type=type_l,
    )

    partner_mult = 1.0
    player_mult = 1.0

    if matched_desires:
        partner_mult *= DESIRE_EXCITEMENT_MULT
        if npc_name:
            for d_item in matched_desires[:2]:
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "desire",
                    "fact_key": f"desire:{d_item.lower()}",
                    "fact_value": d_item,
                })

    if matched_kinks:
        partner_mult *= KINK_EXCITEMENT_MULT
        if npc_name:
            for k_item in matched_kinks[:1]:
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "kink",
                    "fact_key": f"kink:{k_item.lower()}",
                    "fact_value": k_item,
                })

    if matched_liked_acts:
        partner_mult *= ACT_LIKE_EXCITEMENT_MULT
        if npc_name:
            for a_item in matched_liked_acts[:2]:
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "act_pref",
                    "fact_key": f"act_pref:{a_item.lower()}",
                    "fact_value": a_item,
                })

    if matched_disliked_acts:
        partner_mult *= ACT_DISLIKE_EXCITEMENT_MULT
        if npc_name:
            for a_item in matched_disliked_acts[:2]:
                discoveries.append({
                    "npc_name": npc_name,
                    "fact_category": "act_pref",
                    "fact_key": f"act_pref:{a_item.lower()}",
                    "fact_value": a_item,
                })

    # Giving / Service-Oriented Dual Reward
    act_likes_str = str(n_app.get("act_likes") or "").lower()
    dyn_str = str(n_app.get("intimate_dynamic") or n_app.get("dynamic") or "").lower()
    eff_act = sub_l or type_l
    giving_service_reward = False
    if eff_act in ("oral_receive", "manual_receive"):
        if "service" in dyn_str or (eff_act == "oral_receive" and ("giving oral" in act_likes_str or "giving_oral" in act_likes_str)):
            giving_service_reward = True
            player_mult *= GIVING_SERVICE_PLAYER_MULT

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
            pref_blob = f"{n_app.get('fetishes') or ''} {n_app.get('desires_and_kinks') or ''} {n_app.get('turn_ons') or ''}".lower()
            has_public_thrill = any(k in pref_blob for k in ("public", "exhibition", "risk of being caught", "voyeur"))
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
        "giving_service_reward": giving_service_reward,
        "openness_cue": openness_cue,
        "multipartner_cue": multipartner_cue,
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

        from mechanics.intimacy.logic import evaluate_height_preference

        p_height_app = dict(p_app)
        if p_char.get("stature") and not p_height_app.get("stature"):
            p_height_app["stature"] = p_char.get("stature")
        n_height_app = dict(n_app)
        if n_char.get("stature") and not n_height_app.get("stature"):
            n_height_app["stature"] = n_char.get("stature")
        if "body_likes" in n_char and n_char.get("body_likes") is not None and "body_likes" not in n_height_app:
            n_height_app["body_likes"] = n_char.get("body_likes")
        if "body_dislikes" in n_char and n_char.get("body_dislikes") is not None and "body_dislikes" not in n_height_app:
            n_height_app["body_dislikes"] = n_char.get("body_dislikes")
        if "height_pref_seeded" in n_char and n_char.get("height_pref_seeded") is not None and "height_pref_seeded" not in n_height_app:
            n_height_app["height_pref_seeded"] = n_char.get("height_pref_seeded")
        if n_char.get("desc") and "desc" not in n_height_app:
            n_height_app["desc"] = n_char.get("desc")

        h_eval = evaluate_height_preference(
            p_height_app,
            n_height_app,
            npc_gender=n_gender_l,
            npc_race=npc_race,
            npc_name=npc_name,
            player_race=player_race,
        )
        height_mult = float(h_eval.get("excitement_mult", 1.0))
        h_tp = h_eval.get("triggered_pref")
        if isinstance(h_tp, dict) and h_tp.get("fact_key"):
            triggered_prefs.append(h_tp)

    n_combined = max(ANATOMY_COMBINED_MULT_MIN, min(ANATOMY_COMBINED_MULT_MAX, n_pp_mult * bb_mult * ass_mult * height_mult))
    p_combined = max(ANATOMY_COMBINED_MULT_MIN, min(ANATOMY_COMBINED_MULT_MAX, p_pp_mult))

    return {
        "player_multiplier": round(p_combined, 4),
        "partner_multiplier": round(n_combined, 4),
        "pp_player_mult": p_pp_mult,
        "pp_partner_mult": n_pp_mult,
        "bb_mult": bb_mult,
        "ass_mult": ass_mult,
        "height_mult": height_mult,
        "penetrator_side": penetrator_side,
        "penetrator_pp_tier": penetrator_pp_tier,
        "triggered_preferences": triggered_prefs,
    }
