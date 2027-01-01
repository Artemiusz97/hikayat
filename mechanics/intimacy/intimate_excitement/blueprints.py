"""Hybrid guided intimate choice blueprint generator for single and multiple partners.

Belongs here: situation-, posture-, preference-, and excitement-aware choice templates for pre-turn guides and cleaner fallbacks.
Does not belong here: choice contradiction filtering (`choice_guards.py`), excitement calculation (`engine.py`), or UI formatting.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import db
from mechanics.intimacy.logic import (
    normalize_demeanor_id,
    normalize_dynamic_id,
    normalize_openness_tier,
)
from mechanics.intimacy.preferences import resolve_preference_id as _res_pid_bp

from .choice_guards import _clean_spot_phrase
from .constants import (
    MANUAL_GIVE_INDICATORS,
    MANUAL_RECEIVE_INDICATORS,
    ORAL_GIVE_INDICATORS,
    ORAL_RECEIVE_INDICATORS,
    matches_boundary,
)


def _extract_discovered_list(disc: Dict[str, Any], key: str) -> List[str]:
    """Extracts and strips parenthetical annotations from a discovered preference field."""
    val = disc.get(key)
    if not val:
        return []
    if isinstance(val, (list, tuple, set)):
        items = [str(x).strip() for x in val if str(x).strip()]
    else:
        items = [x.strip() for x in str(val).split(",") if x.strip()]
    return [re.sub(r"\([^)]*\)", "", x).strip() for x in items if x and x.lower() not in ("none", "unknown", "none (vanilla)")]


def _get_partner_pronouns(p_dict: Dict[str, Any], def_gender: str = "Female") -> Tuple[str, str, str]:
    """Returns (possessive, object, subject) pronouns for an intimate partner dict."""
    gen = str(p_dict.get("gender") or def_gender).lower()
    is_m = "male" in gen and "female" not in gen
    return ("his" if is_m else "her", "him" if is_m else "her", "he" if is_m else "she")


def _stamp_intimate_choice(
    c: Dict[str, Any],
    default_partner: str,
    act_nm: str,
    ex_lbl: str,
    partner_actors: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Stamps intent, sub_intent, ends_dialogue, and target_npc onto a generated choice blueprint."""
    c["_server_stamped"] = True
    lbl = c.get("label", "")
    lbl_low = lbl.lower()
    sub_existing = str(c.get("sub_intent") or "").strip().lower()
    if sub_existing in ("ask_partner_desire", "slow_down", "player_yielded", "undress_partner", "undress_self"):
        c["intent"] = c.get("intent") or ("intimate_act" if sub_existing in ("undress_partner", "undress_self") else "affection_touch")
        c["ends_dialogue"] = False
        c.setdefault("target_npc", default_partner)
        return c
    if c.get("_accept_active_bid") or c.get("accept_active_bid") or c.get("_free_bid") or c.get("free_bid"):
        c["intent"] = c.get("intent") or "intimate_act"
        c["ends_dialogue"] = bool(c.get("ends_dialogue", False))
        c.setdefault("target_npc", default_partner)
        if not sub_existing:
            if any(w in lbl_low for w in ("anal", "pegging", "rear", "anus")):
                c["sub_intent"] = "anal_receive" if any(w in lbl_low for w in ("pegs", "takes you", "into your rear")) else "anal_give"
            elif any(w in lbl_low for w in ("oral", "tongue", "lick", "suck", "mouth")):
                if any(p in lbl_low for p in ("mouth around", "pleasures you with", "go down on you", "take you in", "in her mouth", "in his mouth", "in their mouth")):
                    c["sub_intent"] = "oral_receive"
                elif act_nm == "oral_mutual":
                    c["sub_intent"] = "oral_mutual"
                else:
                    c["sub_intent"] = "oral_give"
        return c
    if sub_existing == "round_two" or c.get("round_two"):
        c["intent"] = "intimate_act"
        c["ends_dialogue"] = False
        c["sub_intent"] = "round_two"
        c.setdefault("target_npc", default_partner)
        return c
    if lbl == ex_lbl or c.get("ends_dialogue") or (
        c.get("stat") in ("NONE", "FREE")
        and any(kw in lbl_low for kw in ("ease back", "step back", "withdraw", "catch your breath", "rest together", "leave"))
    ):
        c["intent"] = "dialogue_exit"
        c["ends_dialogue"] = True
        c["sub_intent"] = "aftercare" if "aftercare" in lbl_low else ""
        c["target_npc"] = default_partner
    elif "aftercare" in lbl_low:
        c["intent"] = "affection_touch"
        c["ends_dialogue"] = False
        c["sub_intent"] = "aftercare"
        c["target_npc"] = default_partner
    else:
        c["intent"] = "intimate_act"
        c["ends_dialogue"] = False
        if c.get("pref_ids") and sub_existing and sub_existing != "none":
            c["sub_intent"] = sub_existing
        elif any(w in lbl_low for w in ("anal", "pegging", "rear", "anus")):
            c["sub_intent"] = "anal_receive" if any(w in lbl_low for w in ("pegs", "takes you", "into your rear")) else "anal_give"
        elif any(w in lbl_low for w in ("touch yourself", "touch herself", "touch himself", "self-pleasure", "self pleasure", "masturbat")):
            if any(w in lbl_low for w in ("mutual", "together", "each other")):
                c["sub_intent"] = "self_pleasure_mutual"
            elif any(w in lbl_low for w in ("touch yourself", "pleasure yourself", "stroke yourself")):
                c["sub_intent"] = "self_pleasure_player"
            else:
                c["sub_intent"] = "self_pleasure_partner"
        elif any(w in lbl_low for w in (
            "thrust", "drive deeper", "penetrat", "intercourse", "ride his", "ride her",
            "deeper angle", "deeper intimacy", "more intimate position", "escalate from manual",
            "shift positions", "rising passion", "drive toward your own release",
        )):
            c["sub_intent"] = "intercourse"
        elif any(w in lbl_low for w in ("oral", "tongue", "lick", "suck", "mouth", "taste her", "taste him", "eat her out", "eat him out")):
            has_oral_give = matches_boundary(lbl_low, ORAL_GIVE_INDICATORS) or any(
                p in lbl_low for p in ("your lips and tongue", "your tongue", "your mouth", "taste her", "taste him", "taste them", "between her thighs", "between his thighs")
            )
            has_oral_recv = matches_boundary(lbl_low, ORAL_RECEIVE_INDICATORS) or any(
                p in lbl_low for p in ("mouth around", "pleasures you with", "her mouth", "his mouth", "go down on you", "take you in")
            )
            if has_oral_give and has_oral_recv:
                c["sub_intent"] = "oral_mutual"
            elif has_oral_give and not has_oral_recv:
                c["sub_intent"] = "oral_give"
            elif has_oral_recv and not has_oral_give:
                c["sub_intent"] = "oral_receive"
            elif act_nm == "oral_receive":
                c["sub_intent"] = "oral_receive"
            elif act_nm == "oral_mutual":
                c["sub_intent"] = "oral_mutual"
            else:
                c["sub_intent"] = "oral_give"
        elif any(w in lbl_low for w in ("finger", "hand")):
            has_man_give = matches_boundary(lbl_low, MANUAL_GIVE_INDICATORS)
            has_man_recv = matches_boundary(lbl_low, MANUAL_RECEIVE_INDICATORS) or "strokes you" in lbl_low
            if has_man_give and not has_man_recv:
                c["sub_intent"] = "manual_give"
            elif has_man_recv and not has_man_give:
                c["sub_intent"] = "manual_receive"
            elif act_nm == "manual_receive":
                c["sub_intent"] = "manual_receive"
            else:
                c["sub_intent"] = "manual_give"
        elif "kiss" in lbl_low:
            c["sub_intent"] = "kiss"
        else:
            c["sub_intent"] = act_nm if act_nm in ("kiss", "foreplay", "manual_give", "manual_receive", "oral_give", "oral_receive", "oral_mutual", "intercourse", "anal_give", "anal_receive", "aftercare") else "foreplay"

        # Check if an individual partner is specifically addressed in label (Decision A5)
        matched_p = None
        if partner_actors:
            for pa in partner_actors:
                pa_name = str(pa.get("name") or "").strip()
                if pa_name and (pa_name.lower() in lbl_low or (pa_name.split() and len(pa_name.split()[0]) >= 3 and pa_name.split()[0].lower() in lbl_low)):
                    matched_p = pa_name
                    break
        c["target_npc"] = matched_p or default_partner
    return c


def _build_multipartner_blueprints(
    p_name: str,
    act_norm: str,
    player_meter: int,
    player_climaxed: bool,
    premature_finish: bool,
    sensitive_spots: Any,
    partner_actors: List[Dict[str, Any]],
    partner_gender: str,
    partner_satisfaction_map: Optional[Dict[str, str]] = None,
    player_gender: str = "Male",
    player_has_penis: Optional[bool] = None,
) -> Dict[str, Any]:
    """Builds choice blueprints for multi-partner encounters (2 or more active partners)."""
    pA = partner_actors[0]
    pB = partner_actors[1]
    pA_name = str(pA.get("name") or p_name or "Partner A").strip()
    pB_name = str(pB.get("name") or "Partner B").strip()
    pA_climaxed = bool(pA.get("climaxed", False))
    pB_climaxed = bool(pB.get("climaxed", False))
    pA_spot = _clean_spot_phrase(pA.get("spots") or pA.get("sensitive_spots") or sensitive_spots)
    pB_spot = _clean_spot_phrase(pB.get("spots") or pB.get("sensitive_spots"))

    pA_poss, _, pA_subj = _get_partner_pronouns(pA, partner_gender)
    pB_poss, pB_obj, _ = _get_partner_pronouns(pB, partner_gender)

    all_p_names = [str(p.get("name")).strip() for p in partner_actors if p.get("name")]
    if len(all_p_names) == 2:
        all_p_names_str = f"both {all_p_names[0]} and {all_p_names[1]}"
        all_p_names_flat = f"{all_p_names[0]} and {all_p_names[1]}"
    elif len(all_p_names) > 2:
        all_p_names_str = f"all of {', '.join(all_p_names[:-1])}, and {all_p_names[-1]}"
        all_p_names_flat = f"{', '.join(all_p_names[:-1])}, and {all_p_names[-1]}"
    else:
        all_p_names_str = pA_name
        all_p_names_flat = pA_name

    # Case A: Post-Premature Finish with Multiple Partners
    if player_climaxed and premature_finish:
        unsat_actors = [p for p in partner_actors if not p.get("climaxed")]
        uA = unsat_actors[0] if unsat_actors else pA
        uB = unsat_actors[1] if len(unsat_actors) > 1 else (unsat_actors[0] if unsat_actors else pB)
        uA_name = str(uA.get("name") or pA_name).strip()
        uB_name = str(uB.get("name") or pB_name).strip()
        uA_poss, _, _ = _get_partner_pronouns(uA, partner_gender)

        if len(unsat_actors) == 1:
            choices = [
                {
                    "label": f"Use your fingers to stroke and please {uA_name} toward {uA_poss} climax",
                    "stat": "AGI",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Kneel close and use your tongue passionately to bring {uA_name} over the edge",
                    "stat": "CHA",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Hold {all_p_names_str} close, apologizing breathlessly and promising to satisfy {uA_name}",
                    "stat": "END",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Step back gently, excuse yourself, and catch your breath with {all_p_names_flat}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
            ]
        else:
            choices = [
                {
                    "label": f"Use your fingers to stroke and please {uA_name} toward {uA_poss} climax",
                    "stat": "AGI",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Kneel close and use your tongue passionately to bring {uB_name} over the edge",
                    "stat": "CHA",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Hold {all_p_names_str} close, apologizing breathlessly and promising to satisfy them",
                    "stat": "END",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Step back gently, excuse yourself, and catch your breath with {all_p_names_flat}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
            ]
        exit_label = choices[-1]["label"]
    # Case B: Post-Climax Aftercare / All Satisfied
    elif player_climaxed and not premature_finish:
        exit_label = f"Rest together in aftercare, excuse yourself gently, and catch your breath with {all_p_names_flat}"
        choices = [
            {
                "label": f"Hold {pA_name} close in tender aftercare and trace gentle circles along {pA_poss} {pA_spot}",
                "stat": "CHA",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": f"Brush {pB_name}'s hair back, kiss {pB_obj} softly, and share quiet post-climax warmth",
                "stat": "PER",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": f"Keep {all_p_names_str} wrapped securely in your arms in sweet aftercare",
                "stat": "END",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": exit_label,
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "is_fallback": False,
            },
        ]
    # Case C: Active Multi-Partner Intimate Encounter
    else:
        # Slot 1: Partner A Focus
        if act_norm == "oral_give":
            slot1_lbl = (
                f"Hold {pA_name} steady by the hips and lick tenderly through {pA_poss} trembling aftershocks"
                if pA_climaxed
                else f"Hold {pA_name} by the hips and deepen the teasing rhythm of your tongue"
            )
            slot1_stat = "AGI"
        elif act_norm == "manual_give":
            slot1_lbl = (
                f"Stroke {pA_name} gently with your fingers through {pA_poss} trembling aftershocks"
                if pA_climaxed
                else f"Curl your fingers with a steady, attentive pace to build {pA_name}'s pleasure"
            )
            slot1_stat = "AGI"
        elif act_norm in ("penetrative", "anal_give", "anal_receive"):
            slot1_lbl = (
                (
                    f"Hold {pA_name} close as {pA_subj} catches {pA_poss} breath through {pA_poss} climax aftershocks"
                    if pA_poss == "his"
                    else f"Maintain a steady, deep rhythm and hold {pA_name} through {pA_poss} climax aftershocks"
                )
                if pA_climaxed
                else f"Maintain a steady, deep rhythm and lock eyes with {pA_name}"
            )
            slot1_stat = "END"
        elif act_norm == "oral_receive":
            slot1_lbl = f"Steady your breathing and guide {pA_name}'s head as {pA_subj} deepens {pA_poss} oral pace"
            slot1_stat = "END"
        elif act_norm == "manual_receive":
            slot1_lbl = f"Hold {pA_name}'s gaze and lean into the steady rhythm of {pA_poss} hand"
            slot1_stat = "END"
        elif act_norm == "oral_mutual":
            slot1_lbl = (
                f"Ease your oral pace, licking tenderly as {pA_name} recovers through {pA_poss} climax"
                if pA_climaxed
                else f"Match {pA_name}'s oral rhythm with eager, unwavering focus"
            )
            slot1_stat = "AGI"
        else:
            slot1_lbl = f"Deepen your kiss and caress {pA_name}'s {pA_spot} with lingering warmth"
            slot1_stat = "CHA"

        # Slot 2: Partner B Focus / Transition Focus
        if act_norm == "oral_give":
            slot2_lbl = (
                f"Shift your attention to {pB_name}, caressing {pB_poss} {pB_spot} through {pB_poss} trembling aftershocks"
                if pB_climaxed
                else f"Shift your attention to {pB_name}, caressing {pB_poss} {pB_spot} while tasting {pB_obj} intimately"
            )
            slot2_stat = "PER"
        elif act_norm == "manual_give":
            slot2_lbl = (
                f"Reach with your other hand to stroke {pB_name} tenderly between {pB_poss} thighs through {pB_poss} aftershocks"
                if pB_climaxed
                else f"Reach with your other hand to stroke {pB_name} intimately between {pB_poss} thighs"
            )
            slot2_stat = "CHA"
        elif act_norm in ("penetrative", "anal_give", "anal_receive"):
            slot2_lbl = (
                f"Draw {pB_name} into your embrace, kissing {pB_obj} passionately as {pA_name} recovers through {pA_poss} aftershocks"
                if pA_climaxed
                else f"Draw {pB_name} into your embrace, kissing {pB_obj} passionately while maintaining rhythm with {pA_name}"
            )
            slot2_stat = "CHA"
        elif act_norm == "oral_receive":
            slot2_lbl = (
                f"Pull {pB_name} close with your free arm, sharing breathless kisses as {pA_name} rests against you"
                if pA_climaxed
                else f"Pull {pB_name} close with your free arm, kissing {pB_poss} lips as {pA_name} pleasures you with {pA_poss} mouth"
            )
            slot2_stat = "CHA"
        elif act_norm == "manual_receive":
            slot2_lbl = (
                f"Turn to {pB_name}, trailing breathless kisses along {pB_poss} neck as {pA_name} rests against you"
                if pA_climaxed
                else f"Turn to {pB_name}, trailing breathless kisses along {pB_poss} neck and {pB_spot} as {pA_name} strokes you"
            )
            slot2_stat = "CHA"
        elif act_norm == "oral_mutual":
            slot2_lbl = (
                f"Reach with your hands to caress {pB_name}'s {pB_spot} through {pB_poss} aftershocks"
                if pB_climaxed
                else f"Reach with your hands to caress {pB_name}'s {pB_spot} while staying close to {pA_name}"
            )
            slot2_stat = "CHA"
        else:
            slot2_lbl = (
                f"Slide your hands to caress {pB_name}'s {pB_spot} and hold {pB_obj} close through {pB_poss} aftershocks"
                if pB_climaxed
                else f"Slide your hands to caress {pB_name}'s {pB_spot} and draw {pB_obj} into the kiss"
            )
            slot2_stat = "AGI"

        # Slot 3: Climax Push (for highest unclimaxed partner) or Coordinated Dual Intimacy
        unclimaxed_partners = [p for p in partner_actors if not p.get("climaxed")]
        top_unclimaxed = max(unclimaxed_partners, key=lambda p: int(p.get("meter", 0) or 0)) if unclimaxed_partners else None
        high_unclimaxed = [p for p in unclimaxed_partners if int(p.get("meter", 0) or 0) >= 70]
        if len(high_unclimaxed) >= 2:
            dual_climax_lbl = (
                f"Coordinate your touch between both {pA_name} and {pB_name}, bringing them both to the edge together into climax"
                if len(all_p_names) == 2
                else f"Coordinate your touch among {all_p_names_flat}, bringing everyone to the edge together into climax"
            )
            slot3 = {
                "label": dual_climax_lbl,
                "stat": "CHA",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        elif top_unclimaxed and int(top_unclimaxed.get("meter", 0) or 0) >= 70:
            top_u_name = str(top_unclimaxed.get("name") or pA_name).strip()
            _, top_u_obj, _ = _get_partner_pronouns(top_unclimaxed, partner_gender)
            slot3 = {
                "label": f"Focus your rhythm relentlessly on {top_u_name} to push {top_u_obj} over the edge into climax",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        elif player_meter >= 70:
            slot3 = {
                "label": f"Hold {all_p_names_str} close as you drive toward your own release",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        else:
            slot3 = {
                "label": f"Pull {all_p_names_str} tight against you, coordinating your touch between them in rising passion",
                "stat": "STR",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }

        # Slot 4: Shared Exit / Natural Pause (plus skill-checked Aftercare when ALL partners climaxed)
        all_p_climaxed_mp = all(bool(p.get("climaxed")) for p in partner_actors)
        exit_label = f"Ease back gently, pause to catch your breath, and hold {all_p_names_str} close"
        choices = [
            {"label": slot1_lbl, "stat": slot1_stat, "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": slot2_stat, "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
        ]
        if all_p_climaxed_mp and not player_climaxed:
            _sat_m_low = {str(k).strip().lower(): str(v).strip().lower() for k, v in (partner_satisfaction_map or {}).items()}
            _any_unsat_mp = any(
                _sat_m_low.get(str(p.get("name") or "").strip().lower(), "") == "not_satisfied"
                for p in partner_actors
            )
            choices.append({
                "label": (
                    f"Try to calm {all_p_names_flat} and proceed to tender aftercare"
                    if _any_unsat_mp
                    else f"Ease back and proceed to tender aftercare with {all_p_names_flat}"
                ),
                "stat": "CHA",
                "requirement": 7 if _any_unsat_mp else 5,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "aftercare",
                "intent": "affection_touch",
                "ends_dialogue": False,
            })
        choices.append({"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False})

    coord_target = f"among {all_p_names_flat}" if len(all_p_names) > 2 else f"between {pA_name} and {pB_name}"
    guide_lines = [
        f"- MULTI-PARTNER HYBRID CHOICE BLUEPRINTS (Coordinate choices {coord_target} in `next_choices` — NEVER mix in quest objectives, clues, or investigation props, and NEVER prefix with ⭐, 🎯, or ⚡):",
    ]
    for idx, c in enumerate(choices, 1):
        _stamp_intimate_choice(c, all_p_names_flat, act_norm, exit_label, partner_actors=partner_actors)
        stat_tag = "FREE" if c["stat"] in ("NONE", "FREE") else c["stat"]
        guide_lines.append(f"  {idx}. [{stat_tag}] \"{c['label']}\"")

    return {
        "choices": choices,
        "exit_label": exit_label,
        "guide_lines": guide_lines,
    }


def _build_single_partner_blueprints(
    p_name: str,
    act_norm: str,
    spot_phrase: str,
    high_excitement: bool,
    player_meter: int,
    partner_meter: int,
    partner_climaxed: bool,
    player_climaxed: bool,
    premature_finish: bool,
    partner_demanded: bool,
    partner_actors: Optional[List[Dict[str, Any]]],
    partner_gender: str,
    disc: Dict[str, Any],
    disc_likes_low: str,
    disc_dislikes_low: str,
    prefers_receiving_oral: bool,
    dislikes_receiving_oral: bool,
    prefers_slow: bool,
    dislikes_rough: bool,
    first_desire_cue: str,
    openness_profile: Optional[Dict[str, Any]],
    player_bottom_worn: bool = False,
    partner_bottom_worn: bool = False,
    demeanor: str = "",
    dynamic: str = "",
    scene_position: str = "",
    contact_surface: str = "",
    player_worn_garments: Optional[Dict[str, str]] = None,
    partner_worn_garments: Optional[Dict[str, str]] = None,
    recent_choice_labels: Optional[List[str]] = None,
    partner_satisfaction: str = "",
    partner_satisfaction_map: Optional[Dict[str, str]] = None,
    player_gender: str = "Male",
    player_has_penis: Optional[bool] = None,
) -> Dict[str, Any]:
    """Builds choice blueprints for single-partner (1-on-1) intimate encounters."""
    p_gender_low = str(partner_gender or "Female").lower()
    is_male_p = "male" in p_gender_low and "female" not in p_gender_low
    p_poss = "his" if is_male_p else "her"
    p_obj = "him" if is_male_p else "her"
    p_subj = "he" if is_male_p else "she"
    pl_g_low = str(player_gender or "Male").lower()
    is_female_pl = "female" in pl_g_low or "woman" in pl_g_low
    can_penetrate_p = bool(player_has_penis) if player_has_penis is not None else (not is_female_pl)
    eff_p_sat = str(partner_satisfaction or "").strip().lower()
    if not eff_p_sat and isinstance(partner_satisfaction_map, dict):
        eff_p_sat = str(partner_satisfaction_map.get(p_name) or "").strip().lower()
        if not eff_p_sat:
            _pn_l_sat = str(p_name or "").strip().lower()
            for _sk_bp, _sv_bp in partner_satisfaction_map.items():
                if str(_sk_bp).strip().lower() == _pn_l_sat:
                    eff_p_sat = str(_sv_bp or "").strip().lower()
                    break
    _aftercare_dc_sp = 7 if eff_p_sat == "not_satisfied" else 5
    _aftercare_choice_sp = {
        "label": (
            f"Try to calm {p_name} and proceed to tender aftercare"
            if eff_p_sat == "not_satisfied"
            else f"Ease back and proceed to tender aftercare with {p_name}"
        ),
        "stat": "CHA",
        "requirement": _aftercare_dc_sp,
        "mp_cost": 0,
        "is_fallback": False,
        "sub_intent": "aftercare",
        "intent": "affection_touch",
        "ends_dialogue": False,
    }

    # 1. Post-Premature Finish / Unsatisfied Partner Negotiation
    if player_climaxed and (premature_finish or eff_p_sat == "not_satisfied"):
        if is_female_pl and eff_p_sat == "not_satisfied":
            choices = [
                {
                    "label": f"Catch your breath and continue right into another round with {p_name}",
                    "stat": "END",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                    "round_two": True,
                    "sub_intent": "round_two",
                },
                {
                    "label": f"Use your hands and mouth tenderly to satisfy {p_name}",
                    "stat": "AGI",
                    "requirement": 6,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                dict(_aftercare_choice_sp),
                {
                    "label": f"Step back gently, excuse yourself, and catch your breath with {p_name}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
            ]
        elif partner_demanded or eff_p_sat == "not_satisfied":
            finger_opt = {
                "label": f"Use your fingers to stroke and please {p_name} toward {p_poss} climax",
                "stat": "AGI",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
            oral_opt = {
                "label": f"Kneel close and use your tongue passionately to bring {p_name} over the edge",
                "stat": "CHA",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
            hold_opt = dict(_aftercare_choice_sp) if eff_p_sat == "not_satisfied" else {
                "label": f"Apologize breathlessly, hold {p_name} close, and promise to make it up to {p_obj}",
                "stat": "END",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
            exit_opt = {
                "label": f"Step back gently, excuse yourself, and catch your breath with {p_name}",
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "is_fallback": False,
            }
            if dislikes_receiving_oral:
                choices = [
                    finger_opt,
                    {
                        "label": f"Caress {p_name}'s {spot_phrase} with tender fingers to keep {p_poss} arousal warm",
                        "stat": "CHA",
                        "requirement": 6,
                        "mp_cost": 0,
                        "is_fallback": False,
                    },
                    hold_opt,
                    exit_opt,
                ]
            elif prefers_receiving_oral:
                choices = [oral_opt, finger_opt, hold_opt, exit_opt]
            else:
                choices = [finger_opt, oral_opt, hold_opt, exit_opt]
        else:
            choices = [
                {
                    "label": (
                        f"Kneel close and please {p_name} warmly with your tongue"
                        if prefers_receiving_oral and not dislikes_receiving_oral
                        else f"Notice {p_name}'s flushed longing and tenderly use your hands to please {p_obj}"
                    ),
                    "stat": "AGI",
                    "requirement": 5,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Kiss {p_name} softly and hold {p_obj} tight against your chest in sweet aftercare",
                    "stat": "CHA",
                    "requirement": 5,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
                {
                    "label": f"Step back gently, excuse yourself, and catch your breath with {p_name}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "is_fallback": False,
                },
            ]
        exit_label = choices[-1]["label"]
    # 1.5. Post-Climax Aftercare / Refractory Rest (Player spent & partner satisfied)
    elif player_climaxed and not premature_finish:
        exit_label = f"Rest together in aftercare, excuse yourself gently, and catch your breath with {p_name}"
        choices = [
            {
                "label": f"Hold {p_name} close in tender aftercare and trace gentle circles along {p_poss} {spot_phrase}",
                "stat": "CHA",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": f"Brush {p_name}'s hair back, kiss {p_obj} softly, and share quiet post-climax warmth",
                "stat": "PER",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": f"Catch your breath against {p_name} and keep {p_obj} wrapped securely in your arms",
                "stat": "END",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": exit_label,
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "is_fallback": False,
            },
        ]
    # 2. Oral Give (Player kneeling / performing oral on partner)
    elif act_norm == "oral_give":
        if partner_climaxed:
            slot1_lbl = f"Hold {p_name} steady by the hips and lick tenderly through {p_poss} trembling aftershocks"
        elif partner_bottom_worn:
            slot1_lbl = f"Pull aside {p_name}'s lower garments and deepen the teasing rhythm of your tongue"
        else:
            slot1_lbl = f"Hold {p_name} by the hips and deepen the teasing rhythm of your tongue"
        slot2_lbl = f"Caress {p_name}'s {spot_phrase} while maintaining steady oral stimulation"
        if partner_climaxed and not player_climaxed:
            slot3 = {
                "label": (
                    f"Rise and continue intercourse slowly with {p_name} through {p_poss} trembling aftershocks"
                    if can_penetrate_p and not is_male_p
                    else f"Rise and continue pleasuring {p_name} gently with your hands and mouth"
                ),
                "stat": "END",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "intercourse" if can_penetrate_p and not is_male_p else "foreplay",
            }
        elif partner_meter >= 70:
            slot3 = {
                "label": f"Focus your tongue relentlessly on {p_name}'s core to push {p_obj} over the edge",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        else:
            slot3 = {
                "label": f"Rise from your knees, kiss up {p_name}'s body, and shift positions to take the lead",
                "stat": "STR",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
        exit_label = f"Ease back gently, pause to catch your breath, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "AGI", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "PER", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
        ]
        if partner_climaxed and not player_climaxed:
            choices.append(dict(_aftercare_choice_sp))
        choices.append({"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False})
    # 3. Oral Receive (Partner performing oral on player)
    elif act_norm == "oral_receive":
        slot1_lbl = (
            f"Unfasten and pull down your bottoms, letting {p_name} deepen {p_poss} oral pace"
            if player_bottom_worn
            else f"Steady your breathing and guide {p_name}'s head as {p_subj} deepens {p_poss} oral pace"
        )
        slot2_lbl = f"Caress {p_name}'s {spot_phrase} and whisper breathless praise as {p_subj} pleasures you with {p_poss} mouth"
        if player_meter >= 70:
            slot3 = {
                "label": f"Grip {p_name}'s shoulders and let yourself reach climax from {p_poss} mouth",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        else:
            slot3 = {
                "label": f"Draw {p_name} up into your arms to kiss {p_obj} deeply and transition positions",
                "stat": "STR",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
        exit_label = f"Ease back gently, pause to catch your breath, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "END", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "CHA", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]
    # 4. Oral Mutual (69)
    elif act_norm == "oral_mutual":
        slot1_lbl = (
            f"Ease your oral pace, licking tenderly as {p_name} recovers through {p_poss} climax"
            if partner_climaxed
            else f"Match {p_name}'s oral rhythm with eager, unwavering focus"
        )
        slot2_lbl = f"Grip {p_name}'s hips and caress {p_poss} {spot_phrase} as you pleasure each other with your mouths"
        if partner_climaxed:
            slot3 = {
                "label": f"Hold {p_name} close as you push over the edge into your own release from {p_poss} mouth",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        elif high_excitement:
            slot3 = {
                "label": f"Deepen your oral pace to drive both yourself and {p_name} toward climax",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        else:
            slot3 = {
                "label": f"Shift positions with {p_name} to transition into direct embrace and deeper intimacy",
                "stat": "STR",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
        exit_label = f"Ease back gently, pause to catch your breath, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "AGI", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "PER", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]
    # 5. Manual Give (Player stimulating partner with fingers/hands)
    elif act_norm == "manual_give":
        if partner_climaxed:
            slot1_lbl = f"Stroke {p_name} gently with your fingers through {p_poss} trembling aftershocks"
        elif partner_bottom_worn:
            slot1_lbl = f"Slide {p_name}'s lower garments aside and curl your fingers with a steady, attentive pace"
        else:
            slot1_lbl = f"Curl your fingers with a steady, attentive pace to build {p_name}'s pleasure"
        slot2_lbl = f"Kiss and caress {p_name}'s {spot_phrase} while teasing {p_obj} with your hand"
        if partner_climaxed and not player_climaxed:
            slot3 = {
                "label": (
                    f"Move to continue intercourse slowly with {p_name} through {p_poss} trembling aftershocks"
                    if can_penetrate_p and not is_male_p
                    else f"Continue pleasuring {p_name} gently with your hands and mouth"
                ),
                "stat": "END",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "intercourse" if can_penetrate_p and not is_male_p else "foreplay",
            }
        elif partner_meter >= 70:
            slot3 = {
                "label": f"Quicken your fingers' rhythm to push {p_name} over the edge into climax",
                "stat": "AGI",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        else:
            slot3 = {
                "label": f"Draw {p_name} closer to escalate from manual teasing into deeper intimacy",
                "stat": "STR",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
        exit_label = f"Ease back gently, pause to catch your breath, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "AGI", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "CHA", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]
    # 6. Manual Receive (Partner stimulating player with hands/fingers)
    elif act_norm == "manual_receive":
        slot1_lbl = (
            f"Pull down your bottoms and lean into the steady rhythm of {p_name}'s hand"
            if player_bottom_worn
            else f"Hold {p_name}'s gaze and lean into the steady rhythm of {p_poss} hand"
        )
        slot2_lbl = f"Caress {p_name}'s {spot_phrase} and whisper encouragement as {p_subj} strokes you"
        if player_meter >= 70:
            slot3 = {
                "label": f"Surrender to the building tension and reach climax in {p_name}'s hand",
                "stat": "END",
                "requirement": 7,
                "mp_cost": 0,
                "is_fallback": False,
            }
        else:
            slot3 = {
                "label": f"Pull {p_name} close to kiss {p_obj} deeply and take the physical lead",
                "stat": "STR",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            }
        exit_label = f"Ease back gently, pause to catch your breath, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "END", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "CHA", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]
    # 7. Penetrative Intercourse (Vaginal or Anal)
    elif act_norm in ("penetrative", "anal_give", "anal_receive"):
        if partner_climaxed:
            if is_male_p:
                slot1_lbl = f"Hold {p_name} close and continue pleasuring {p_obj} with your hands as {p_subj} catches {p_poss} breath through {p_poss} climax aftershocks"
            elif can_penetrate_p:
                slot1_lbl = f"Continue intercourse with a steady, deep rhythm and hold {p_name} through {p_poss} climax aftershocks"
            else:
                slot1_lbl = f"Continue pleasuring {p_name} gently with your hands and mouth through {p_poss} climax aftershocks"
        elif player_bottom_worn or partner_bottom_worn:
            slot1_lbl = f"Pull aside blocking lower clothes, maintain a steady rhythm, and lock eyes with {p_name}"
        else:
            slot1_lbl = f"Maintain a steady, deep rhythm and lock eyes with {p_name}"
        slot2_lbl = f"Caress {p_name}'s {spot_phrase} and whisper breathless praise as you quicken your pace"
        if partner_climaxed:
            if is_male_p and act_norm != "anal_give":
                slot3_lbl = f"Guide {p_name}'s touch and push over the edge into your own release in {p_name}'s arms"
            else:
                slot3_lbl = f"Shift position to drive deeper and push over the edge into your own release in {p_name}'s arms"
        elif high_excitement:
            slot3_lbl = f"Shift position to drive deeper and push over the edge with {p_name}"
        else:
            slot3_lbl = f"Shift position for a deeper angle and build the heat with {p_name}"
        exit_label = f"Slow your rhythm, gently withdraw, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "END", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "CHA", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot3_lbl, "stat": "STR", "requirement": 7, "mp_cost": 0, "is_fallback": False},
        ]
        if partner_climaxed and not player_climaxed:
            choices.append(dict(_aftercare_choice_sp))
        choices.append({"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False})
    # 8. Non-Genital Foreplay / Kissing / Touching Body
    else:
        desire_hook = f", indulging {first_desire_cue}" if first_desire_cue else ""
        op_prof = openness_profile if isinstance(openness_profile, dict) else {}
        op_tier_bp = str(op_prof.get("tier") or "").lower()
        op_comfort_bp = str(op_prof.get("comfort_stage") or "guarded").lower()
        op_contrast_bp = str(op_prof.get("contrast_archetype") or "").lower()
        needs_gentle_warmup_bp = bool(
            partner_meter < 40
            and (
                (op_tier_bp == "prude" and op_comfort_bp in ("guarded", "warming_up"))
                or (op_contrast_bp == "all_talk_tease" and op_prof.get("bluff_crack_active"))
            )
        )
        is_daring_bp = bool(
            (op_tier_bp in ("bold", "shameless") and not op_prof.get("bluff_crack_active"))
            or (op_contrast_bp == "hidden_fire" and op_prof.get("hidden_fire_active"))
        )
        slot1_lbl = f"Deepen your kiss and caress {p_name}'s {spot_phrase} with lingering warmth{desire_hook}"
        if needs_gentle_warmup_bp:
            slot2_lbl = f"Speak softly and tease {p_name}'s {spot_phrase} with gentle, unhurried reassurance to ease {p_poss} nerves"
            slot3_lbl = f"Check in tenderly with {p_name} as you draw {p_obj} closer at {p_poss} own comfort pace"
        elif prefers_slow or dislikes_rough:
            slot2_lbl = f"Take an unhurried, sensual pace as your hands tease {p_name} gently to build {p_poss} arousal"
            slot3_lbl = f"Draw {p_name} closer and guide {p_obj} into a more intimate position"
        elif is_daring_bp:
            slot2_lbl = f"Whisper daring encouragement as your hands slide boldly over {p_name} to stoke {p_poss} heat"
            slot3_lbl = f"Draw {p_name} flush against you and steer {p_obj} eagerly into deeper intimacy"
        else:
            slot2_lbl = f"Slide your hands lower to tease {p_name} more intimately and build {p_poss} arousal"
            slot3_lbl = f"Draw {p_name} closer and guide {p_obj} into a more intimate position"
        exit_label = f"Ease back gently, pause to catch your breath, and hold {p_name} close"
        choices = [
            {"label": slot1_lbl, "stat": "CHA", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": "AGI", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot3_lbl, "stat": "STR", "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]

    if (
        partner_climaxed
        and not player_climaxed
        and not premature_finish
        and not any(str(c.get("sub_intent") or "").lower() == "aftercare" for c in choices)
    ):
        choices.insert(max(0, len(choices) - 1), dict(_aftercare_choice_sp))

    if dislikes_receiving_oral:
        for _c in choices:
            if "tongue" in _c["label"].lower() and "edge" in _c["label"].lower():
                _c["label"] = f"Use gentle, attentive fingers along {p_name}'s {spot_phrase} to bring {p_obj} closer"

    # Catalog-driven avoidance of discovered dislikes/hard limits & 1 stamped discovered like/kink blueprint
    from mechanics.intimacy.preferences import INTIMATE_PREFERENCE_CATALOG, resolve_preference_id

    _disc_dis_ids = {
        resolve_preference_id(x) for x in _extract_discovered_list(disc, "act_dislikes") + _extract_discovered_list(disc, "turn_offs")
    }
    _disc_dis_ids.discard("")
    if _disc_dis_ids:
        for _c in choices:
            _cl_l = str(_c.get("label") or "").lower()
            for _did in _disc_dis_ids:
                _dsp = INTIMATE_PREFERENCE_CATALOG.get(_did)
                if _dsp and _dsp.keywords and any(kw.lower() in _cl_l for kw in _dsp.keywords if len(kw) >= 5):
                    _c["label"] = f"Hold {p_name} close and focus attentively on {p_poss} {spot_phrase}"
                    _c.pop("pref_ids", None)
                    break

    _disc_like_cands: List[str] = []
    for _raw_lk in _extract_discovered_list(disc, "kinks") + _extract_discovered_list(disc, "act_likes") + _extract_discovered_list(disc, "desires"):
        _lid = resolve_preference_id(_raw_lk)
        if _lid and _lid not in _disc_dis_ids and _lid not in _disc_like_cands:
            _disc_like_cands.append(_lid)
    if _disc_like_cands and not premature_finish and not player_climaxed:
        _act_to_stage_bp = {
            "foreplay_nongenital": "S3",
            "manual_give": "S4",
            "manual_receive": "S4",
            "oral_give": "S4",
            "oral_receive": "S4",
            "oral_mutual": "S4",
            "penetrative": "S5",
            "anal_give": "S5",
            "anal_receive": "S5",
        }
        _est_stage_bp = _act_to_stage_bp.get(act_norm, "S3")
        for _lid in _disc_like_cands:
            _lsp = INTIMATE_PREFERENCE_CATALOG.get(_lid)
            if not _lsp or _est_stage_bp not in _lsp.stages:
                continue
            _pref_lbl = _lsp.choice_template.format(name=p_name, obj=p_obj, poss=p_poss, subj=p_subj)
            if not any(_pref_lbl.lower() == str(c.get("label") or "").lower() for c in choices):
                if len(choices) >= 3:
                    choices[1] = {
                        "label": _pref_lbl,
                        "stat": "CHA" if _lsp.is_kink or _lsp.domain == "touch_foreplay" else "END",
                        "requirement": 5,
                        "mp_cost": 0,
                        "is_fallback": False,
                        "pref_ids": [_lid],
                        "sub_intent": _lsp.sub_intent or act_norm,
                    }
                break

    # Personality & soft DC alignment across all S3-S6 branches
    dem_id = normalize_demeanor_id(demeanor, default="") if demeanor else ""
    dyn_id = normalize_dynamic_id(dynamic, default="") if dynamic else ""
    op_prof_all = openness_profile if isinstance(openness_profile, dict) else {}
    op_tier_all = str(op_prof_all.get("tier") or "").lower()
    is_bluff_cracked_all = bool(op_prof_all.get("bluff_crack_active"))
    for _c in choices:
        if _c.get("stat") in ("NONE", "FREE") or int(_c.get("requirement") or 0) <= 0:
            continue
        _cl = str(_c.get("label") or "").lower()
        dc_val = int(_c.get("requirement") or 6)
        if (op_tier_all in ("prude", "shy") or dem_id in ("bashful", "coy", "reserved") or is_bluff_cracked_all) and any(
            k in _cl for k in ("gentle", "softly", "tender", "unhurried", "reassur", "slow")
        ):
            dc_val -= 1
        elif dyn_id in ("commanding", "voracious") and any(
            k in _cl for k in ("yield", "lead", "guide your", "control", "surrender")
        ):
            dc_val -= 1
        elif dem_id in ("sultry", "teasing", "playful") and any(
            k in _cl for k in ("teas", "edge", "play", "whisper", "praise")
        ):
            dc_val -= 1
        _c["requirement"] = max(4, min(9, dc_val))

    def _build_dynamic_slot_guide() -> List[str]:
        g_lines = [
            "- HYBRID CHOICE BLUEPRINTS (Dynamic-First Slot Intent Contracts — author 3-4 vivid, scene-specific choices in `next_choices`; NEVER copy boilerplate verbatim, NEVER mix in quest objectives/clues/investigation props, and NEVER prefix with ⭐, 🎯, or ⚡):"
        ]
        ctx_bits = [f"act={act_norm}"]
        if scene_position:
            ctx_bits.append(f"position={scene_position}")
        if contact_surface:
            ctx_bits.append(f"surface={contact_surface}")
        if dem_id or dyn_id:
            ctx_bits.append(f"personality={dem_id or 'balanced'}/{dyn_id or 'reciprocal'}")
        p_worn = partner_worn_garments if isinstance(partner_worn_garments, dict) else {}
        pc_worn = player_worn_garments if isinstance(player_worn_garments, dict) else {}
        if p_worn:
            ctx_bits.append(f"{p_name}_worn={', '.join(p_worn.values())}")
        if pc_worn:
            ctx_bits.append(f"player_worn={', '.join(pc_worn.values())}")
        g_lines.append("  * Live Spatial & Clothing State: " + " | ".join(ctx_bits))
        if disc:
            cue_parts = []
            if first_desire_cue:
                cue_parts.append(f"discovered desires/kinks ({first_desire_cue})")
            if disc_likes_low:
                cue_parts.append(f"liked acts ({disc_likes_low})")
            if disc_dislikes_low:
                cue_parts.append(f"EXCLUDE disliked acts ({disc_dislikes_low})")
            if cue_parts:
                g_lines.append("  * Discovered Preference Guidance: " + "; ".join(cue_parts) + ".")
        exc_band = "low buildup/teasing" if max(player_meter, partner_meter) < 40 else (
            "deepening rhythm" if max(player_meter, partner_meter) < 75 else "near brink/finishing"
        )
        g_lines.append(f"  * Slot 1 (Direct Beat Response): Respond directly to {p_name}'s last reaction or bid using current posture and clothing.")
        g_lines.append(f"  * Slot 2 (Deepen/Vary Current Act — {exc_band}): Stay inside {act_norm}; incorporate {spot_phrase}{' on the ' + contact_surface if contact_surface else ''}.")
        if p_worn or pc_worn or partner_bottom_worn or player_bottom_worn:
            sample_item = next(iter(p_worn.values()), next(iter(pc_worn.values()), "blocking clothes"))
            g_lines.append(f"  * Slot 3 (Tactile Undress or Transition): Name and remove/pull aside '{sample_item}' (sub_intent='undress_partner'/'undress_self') OR bundle pulling it down before switching acts with an explicit transition verb.")
        else:
            g_lines.append("  * Slot 3 (Explicit Position Shift): Use a clear repositioning verb (rise, roll, turn, trade places) to shift position cleanly — never teleport.")
        pers_hint = (
            f"let {p_name} take control/yield"
            if dyn_id in ("commanding", "voracious")
            else (
                f"gentle coaxing/reassurance past {p_poss} blush"
                if (op_tier_all in ("prude", "shy") or dem_id in ("bashful", "coy") or is_bluff_cracked_all)
                else (
                    f"playful teasing/edging to make {p_obj} ask"
                    if dem_id in ("sultry", "teasing", "playful")
                    else f"tender praise and attentive guidance matching {p_poss} mood"
                )
            )
        )
        g_lines.append(f"  * Slot 4 (Personality-Colored Move): Tone matches {p_name}'s demeanor ({pers_hint}).")
        g_lines.append("  * Slot 5 [FREE] (Pacing/Exit Anchor): 1 natural pause, check-in, or ease-back choice (`NONE | 0`).")
        if recent_choice_labels:
            trimmed = [str(r).strip() for r in recent_choice_labels[-2:] if str(r).strip()]
            if trimmed:
                g_lines.append("  * Avoid repeating recent choices: " + " | ".join(f'"{r[:60]}"' for r in trimmed))
        return g_lines

    for c in choices:
        _stamp_intimate_choice(c, p_name, act_norm, exit_label, partner_actors=partner_actors)
    guide_lines = _build_dynamic_slot_guide()

    return {
        "choices": choices,
        "exit_label": exit_label,
        "guide_lines": guide_lines,
    }


def target_intimate_slots(
    stage: str = "S3",
    partner_count: int = 1,
    has_round_two: bool = False,
    unlocked_variations: int | bool | list | tuple | set | dict = 0,
) -> int:
    """Returns context-adaptive S3-S6 intimate choice slot count (4-5 for 1-on-1, up to 6 for multi-partner / Round 2 / branched variations)."""
    stage_norm = str(stage or "S3").strip().upper()
    p_cnt = max(1, int(partner_count or 1))
    if isinstance(unlocked_variations, bool):
        n_var = 2 if unlocked_variations else 0
    elif isinstance(unlocked_variations, (list, tuple, set, dict)):
        n_var = len(unlocked_variations)
    else:
        try:
            n_var = max(0, int(unlocked_variations or 0))
        except (TypeError, ValueError):
            n_var = 0

    slots = 5 if stage_norm in ("S3", "S4", "S5") else 4
    if stage_norm == "S6" and n_var >= 1:
        slots = 5
    if p_cnt >= 2 or has_round_two or n_var >= 2:
        slots = 6
    return max(4, min(6, slots))


def _append_unique_tokens(raw_val: Any, dest: List[str], seen_low: set[str]) -> None:
    """Extracts cleaned variation strings from list/str values into dest without duplicates."""
    if not raw_val:
        return
    if isinstance(raw_val, (list, tuple, set)):
        items = [str(x).strip() for x in raw_val if str(x).strip()]
    else:
        items = [x.strip() for x in str(raw_val).split(",") if x.strip()]
    for item in items:
        clean_it = re.sub(r"\([^)]*\)", "", item).strip()
        lk = clean_it.lower()
        if clean_it and lk not in ("none", "unknown", "none (vanilla)") and lk not in seen_low:
            seen_low.add(lk)
            dest.append(clean_it)


def resolve_live_intimate_ladder_flags(
    *,
    phys_st: Optional[Dict[str, Any]] = None,
    climax_st: Optional[Dict[str, Any]] = None,
    flow_st: Optional[Dict[str, Any]] = None,
    active_bid: Optional[Dict[str, Any]] = None,
    partners_list: Optional[List[str]] = None,
    contacts_list: Optional[List[Dict[str, Any]]] = None,
    drive_states_by_npc: Optional[Dict[str, Dict[str, Any]]] = None,
    session_id: int = 0,
    character_id: int = 0,
    player_in_refractory: bool = False,
    allow_round_two_override: Optional[bool] = None,
    unlocked_variations_override: Any = None,
) -> Tuple[bool, List[str], int, Dict[str, Any]]:
    """Resolves live (allow_round_two, unlocked_variations, var_count_hint, discovered_intimate) from session and contact state."""
    p_st = phys_st if isinstance(phys_st, dict) else {}
    c_st = climax_st if isinstance(climax_st, dict) else (p_st.get("climax_state") if isinstance(p_st.get("climax_state"), dict) else {})
    f_st = flow_st if isinstance(flow_st, dict) else (p_st.get("intimacy_flow") if isinstance(p_st.get("intimacy_flow"), dict) else {})
    bid = active_bid if isinstance(active_bid, dict) else (f_st.get("active_bid") if isinstance(f_st.get("active_bid"), dict) else None)
    ic_low = str(p_st.get("intimate_contact") or "").lower()
    stage_u = str(f_st.get("stage") or "S0").strip().upper()
    partners = [str(p).strip() for p in (partners_list or []) if str(p).strip()]
    p_lows = {p.lower() for p in partners}

    matched_contacts: List[Dict[str, Any]] = []
    for c_rec in (contacts_list or []):
        if not isinstance(c_rec, dict):
            continue
        c_nm = str(c_rec.get("name") or "").strip().lower()
        if not p_lows or c_nm in p_lows or any(c_nm.startswith(pl.split()[0]) for pl in p_lows if pl and len(pl.split()[0]) >= 3):
            matched_contacts.append(c_rec)

    if allow_round_two_override is not None:
        allow_round_two = bool(allow_round_two_override)
    else:
        allow_round_two = bool(
            (bid and str(bid.get("bid_type") or "").strip().lower() == "round_two")
            or f_st.get("allow_round_two")
            or c_st.get("allow_round_two")
        )
        if not allow_round_two and (stage_u == "S6" or "aftercare" in ic_low) and not player_in_refractory:
            # Check drive_state.round_two_ready or voracious/shameless on active partners
            for p_nm in partners:
                d_st: Dict[str, Any] = {}
                if isinstance(drive_states_by_npc, dict):
                    d_st = drive_states_by_npc.get(p_nm) or drive_states_by_npc.get(p_nm.lower()) or {}
                elif session_id > 0:
                    try:
                        d_st = db.get_npc_drive_state(int(session_id), p_nm) or {}
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        d_st = {}
                if isinstance(d_st, dict) and d_st.get("round_two_ready"):
                    allow_round_two = True
                    break
            if not allow_round_two:
                for c_rec in matched_contacts:
                    ip = c_rec.get("intimate_profile") if isinstance(c_rec.get("intimate_profile"), dict) else {}
                    app = c_rec.get("appearance") if isinstance(c_rec.get("appearance"), dict) else {}
                    basic = c_rec.get("basic_info") if isinstance(c_rec.get("basic_info"), dict) else {}
                    dyn_raw = (
                        ip.get("intimate_dynamic")
                        or app.get("intimate_dynamic")
                        or basic.get("intimate_dynamic")
                        or c_rec.get("intimate_dynamic")
                        or ip.get("dynamic")
                        or app.get("dynamic")
                        or basic.get("dynamic")
                        or c_rec.get("dynamic")
                    )
                    open_raw = (
                        ip.get("erotic_openness")
                        or app.get("erotic_openness")
                        or basic.get("erotic_openness")
                        or c_rec.get("erotic_openness")
                        or ip.get("openness")
                        or app.get("openness")
                        or basic.get("openness")
                        or c_rec.get("openness")
                    )
                    if normalize_dynamic_id(dyn_raw, default="") == "voracious" or normalize_openness_tier(open_raw, default="moderate") == "shameless":
                        allow_round_two = True
                        break

    vars_list: List[str] = []
    seen_vars: set[str] = set()
    disc_kinks: List[str] = []
    seen_kinks: set[str] = set()
    disc_likes: List[str] = []
    seen_likes: set[str] = set()
    disc_desires: List[str] = []
    seen_desires: set[str] = set()

    if unlocked_variations_override is not None:
        if isinstance(unlocked_variations_override, (list, tuple, set)):
            _append_unique_tokens(unlocked_variations_override, vars_list, seen_vars)
    else:
        for c_rec in matched_contacts:
            ip = c_rec.get("intimate_profile") if isinstance(c_rec.get("intimate_profile"), dict) else {}
            app = c_rec.get("appearance") if isinstance(c_rec.get("appearance"), dict) else {}
            disc_flags = ip.get("disclosure_flags") if isinstance(ip.get("disclosure_flags"), dict) else {}

            # 1. Explicit known_kinks & revealed_preferences on contact / intimate_profile
            for raw_k in (c_rec.get("known_kinks"), ip.get("known_kinks")):
                _append_unique_tokens(raw_k, vars_list, seen_vars)
                _append_unique_tokens(raw_k, disc_kinks, seen_kinks)

            for rp_src in (c_rec.get("revealed_preferences"), ip.get("revealed_preferences")):
                if isinstance(rp_src, dict):
                    for rk_name in ("kinks", "fetishes", "desires", "act_likes", "turn_ons", "sensitive_spots"):
                        _append_unique_tokens(rp_src.get(rk_name), vars_list, seen_vars)
                    _append_unique_tokens(rp_src.get("act_likes"), disc_likes, seen_likes)
                    _append_unique_tokens(rp_src.get("desires") or rp_src.get("turn_ons"), disc_desires, seen_desires)
                    _append_unique_tokens(rp_src.get("kinks") or rp_src.get("fetishes"), disc_kinks, seen_kinks)
                elif rp_src:
                    _append_unique_tokens(rp_src, vars_list, seen_vars)

            # 2. Revealed flags on appearance / intimate_profile
            intimate_unlocked = bool(ip.get("intimate_unlocked") or app.get("intimate_unlocked"))
            if intimate_unlocked or disc_flags.get("fetishes_revealed") or app.get("fetishes_revealed"):
                _append_unique_tokens(app.get("fetishes") or ip.get("fetishes"), vars_list, seen_vars)
                _append_unique_tokens(app.get("fetishes") or ip.get("fetishes"), disc_kinks, seen_kinks)
            if intimate_unlocked or disc_flags.get("turn_ons_revealed") or app.get("turn_ons_revealed"):
                _append_unique_tokens(app.get("turn_ons") or app.get("desires_and_kinks") or ip.get("desires"), vars_list, seen_vars)
                _append_unique_tokens(app.get("turn_ons") or app.get("desires_and_kinks") or ip.get("desires"), disc_desires, seen_desires)
            if intimate_unlocked or disc_flags.get("act_likes_revealed") or app.get("act_likes_revealed"):
                _append_unique_tokens(ip.get("act_likes") or app.get("act_likes"), vars_list, seen_vars)
                _append_unique_tokens(ip.get("act_likes") or app.get("act_likes"), disc_likes, seen_likes)
            if intimate_unlocked or disc_flags.get("act_preferences_revealed") or app.get("act_preferences_revealed"):
                _append_unique_tokens(ip.get("act_likes") or app.get("act_likes"), vars_list, seen_vars)
                _append_unique_tokens(ip.get("act_likes") or app.get("act_likes"), disc_likes, seen_likes)

        if session_id > 0 and partners:
            try:
                disc_batch = db.get_contact_dossier_discoveries_batch(
                    int(session_id),
                    int(character_id or 0),
                    npc_ids=partners,
                )
                if isinstance(disc_batch, dict):
                    for row_list in disc_batch.values():
                        if not isinstance(row_list, list):
                            continue
                        for row in row_list:
                            if not isinstance(row, dict):
                                continue
                            f_cat = str(row.get("fact_category") or "").strip().lower()
                            f_val = row.get("fact_value")
                            if f_cat in ("kink", "kinks", "fetish", "fetishes"):
                                _append_unique_tokens(f_val, vars_list, seen_vars)
                                _append_unique_tokens(f_val, disc_kinks, seen_kinks)
                            elif f_cat in ("desire", "desires", "turn_on", "turn_ons"):
                                _append_unique_tokens(f_val, vars_list, seen_vars)
                                _append_unique_tokens(f_val, disc_desires, seen_desires)
                            elif f_cat in ("act_pref", "act_prefs", "act_like", "act_likes", "intimacy"):
                                _append_unique_tokens(f_val, vars_list, seen_vars)
                                _append_unique_tokens(f_val, disc_likes, seen_likes)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass

        for uv_raw in (c_st.get("unlocked_variations"), p_st.get("unlocked_variations")):
            if isinstance(uv_raw, (list, tuple, set)):
                _append_unique_tokens(uv_raw, vars_list, seen_vars)

        if bid and str(bid.get("want_id") or "").strip():
            _append_unique_tokens(bid["want_id"], vars_list, seen_vars)

    int_hint = 0
    if isinstance(unlocked_variations_override, int) and not isinstance(unlocked_variations_override, bool):
        int_hint = max(0, int(unlocked_variations_override))
    else:
        for uv_raw in (c_st.get("unlocked_variations"), p_st.get("unlocked_variations")):
            if isinstance(uv_raw, int) and not isinstance(uv_raw, bool):
                int_hint = max(int_hint, uv_raw)

    eff_count = max(len(vars_list), int_hint)
    discovered_payload: Dict[str, Any] = {}
    if disc_kinks:
        discovered_payload["kinks"] = disc_kinks
    if disc_desires:
        discovered_payload["desires"] = disc_desires
    if disc_likes:
        discovered_payload["act_likes"] = disc_likes

    return allow_round_two, vars_list, eff_count, discovered_payload


def merge_intimate_substantive_with_blueprints(
    substantive_choices: List[Dict[str, Any]],
    bp_body: List[Dict[str, Any]],
    target_sub_slots: int,
) -> List[Dict[str, Any]]:
    """Merges substantive choices with blueprint Slot 1 bid, Round 2, Ask Partner, and Slow Down anchors cleanly inside target_sub_slots."""
    eff_sub = max(3, int(target_sub_slots or 3))

    def _tail_kind(x: Dict[str, Any]) -> str:
        sub_l = str(x.get("sub_intent") or "").strip().lower()
        if x.get("round_two") or sub_l == "round_two":
            return "round_two"
        if sub_l in ("ask_partner_desire", "ask_desire", "partner_desire"):
            return "ask_partner_desire"
        if sub_l == "slow_down":
            return "slow_down"
        return ""

    slot1: Optional[Dict[str, Any]] = None
    for src in substantive_choices:
        if src.get("_accept_active_bid") or src.get("accept_active_bid"):
            slot1 = dict(src)
            break
    if slot1 is None:
        for fb in bp_body:
            if fb.get("_accept_active_bid") or fb.get("accept_active_bid"):
                slot1 = dict(fb)
                break

    found_anchors: Dict[str, Dict[str, Any]] = {}
    for src in list(substantive_choices) + list(bp_body):
        kind = _tail_kind(src)
        if kind and kind not in found_anchors:
            found_anchors[kind] = dict(src)

    tail_order = ("round_two", "ask_partner_desire", "slow_down")
    if len(substantive_choices) >= 2:
        # Dynamic-first merging: preserve 3-4 fresh LLM choices while keeping Round 2 and Ask Partner whenever budget allows
        tail_anchors = []
        if "round_two" in found_anchors:
            tail_anchors.append(found_anchors["round_two"])
        if "ask_partner_desire" in found_anchors:
            rem_after_ask = eff_sub - (1 if slot1 else 0) - (len(tail_anchors) + 1)
            if (
                len(substantive_choices) < 3
                or any(_tail_kind(x) == "ask_partner_desire" for x in substantive_choices)
                or rem_after_ask >= min(len(substantive_choices), 3)
            ):
                tail_anchors.append(found_anchors["ask_partner_desire"])
    else:
        tail_anchors = [found_anchors[k] for k in tail_order if k in found_anchors]

    reserved_labels = {
        str(x.get("label") or "").strip().lower()
        for x in (([slot1] if slot1 else []) + tail_anchors)
        if str(x.get("label") or "").strip()
    }
    middle: List[Dict[str, Any]] = []
    seen_mid = set(reserved_labels)
    for src in list(substantive_choices) + list(bp_body):
        if _tail_kind(src) or src.get("_accept_active_bid") or src.get("accept_active_bid"):
            continue
        lk = str(src.get("label") or "").strip().lower()
        if lk and lk not in seen_mid:
            seen_mid.add(lk)
            middle.append(dict(src))

    mid_budget = max(0, eff_sub - (1 if slot1 else 0) - len(tail_anchors))
    out: List[Dict[str, Any]] = []
    if slot1:
        out.append(slot1)
    out.extend(middle[:mid_budget])
    out.extend(tail_anchors)
    return out[:eff_sub]


def _enrich_and_scale_intimate_choices(
    base_res: Dict[str, Any],
    *,
    p_name: str,
    act_norm: str,
    spot_phrase: str,
    player_climaxed: bool,
    premature_finish: bool,
    partner_actors: Optional[List[Dict[str, Any]]],
    partner_gender: str,
    stage: str,
    active_bid: Optional[Dict[str, Any]],
    current_want: Optional[Dict[str, Any]],
    allow_round_two: bool,
    unlocked_variations: Any,
    player_bottom_worn: bool = False,
    partner_bottom_worn: bool = False,
    demeanor: str = "",
    dynamic: str = "",
    scene_position: str = "",
    contact_surface: str = "",
    player_worn_garments: Optional[Dict[str, str]] = None,
    partner_worn_garments: Optional[Dict[str, str]] = None,
    recent_choice_labels: Optional[List[str]] = None,
    openness_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Applies S3-S6 context-adaptive 4-6 slot ladder (Slot 1 bid/want, Round 2, Ask Partner, variations) without breaking legacy 4-slot callers."""
    raw_choices = [dict(c) for c in (base_res.get("choices") or [])]
    exit_label = str(base_res.get("exit_label") or "")
    if not raw_choices:
        return base_res

    stage_u = str(stage or "").strip().upper()
    if stage_u not in ("S3", "S4", "S5", "S6"):
        if player_climaxed and not premature_finish:
            stage_u = "S6"
        elif act_norm in ("penetrative", "anal_give", "anal_receive"):
            stage_u = "S5"
        elif act_norm in ("oral_give", "oral_receive", "oral_mutual", "manual_give", "manual_receive"):
            stage_u = "S4"
        else:
            stage_u = "S3"

    multi_p = bool(partner_actors and len(partner_actors) >= 2)
    p_count = len(partner_actors) if multi_p else 1
    slot_target = target_intimate_slots(
        stage_u,
        partner_count=p_count,
        has_round_two=bool(allow_round_two),
        unlocked_variations=unlocked_variations,
    )

    p_gender_low = str(partner_gender or "Female").lower()
    if "male" in p_gender_low and "female" not in p_gender_low:
        p_subj, p_obj, p_poss = "he", "him", "his"
    else:
        p_subj, p_obj, p_poss = "she", "her", "her"

    all_p_names = [str(pa.get("name")).strip() for pa in (partner_actors or []) if pa.get("name")]
    if multi_p and len(all_p_names) >= 2:
        ask_target_label = f"{all_p_names[0]} and {all_p_names[1]}" if len(all_p_names) == 2 else ", ".join(all_p_names)
        ask_choice = {
            "label": f"Ask {ask_target_label} what they want next",
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "is_fallback": False,
            "sub_intent": "ask_partner_desire",
            "intent": "affection_touch",
            "ends_dialogue": False,
        }
    else:
        ask_choice = {
            "label": f"Ask {p_name} what {p_subj} wants next",
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "is_fallback": False,
            "sub_intent": "ask_partner_desire",
            "intent": "affection_touch",
            "ends_dialogue": False,
        }

    exit_choice = dict(raw_choices[-1])
    body_choices = [dict(c) for c in raw_choices[:-1]]

    from mechanics.social.drives.wants import format_want_choice_label, infer_want_sub_intent

    # Slot 1: Direct response to active_bid or current_want
    slot1: Optional[Dict[str, Any]] = None
    if isinstance(active_bid, dict) and (active_bid.get("want_label") or active_bid.get("choice_label") or active_bid.get("want_id") or active_bid.get("bid_type")):
        bid_wid = str(active_bid.get("want_id") or "").strip().lower()
        bid_raw_lbl = str(active_bid.get("want_label") or "").strip()
        bid_sub_intent = infer_want_sub_intent(active_bid)
        needs_reformat = bool(
            bid_wid.startswith("act_")
            or active_bid.get("choice_label")
            or bid_raw_lbl.lower().startswith((
                "receiving oral intimacy", "giving oral intimacy",
                "receiving anal intimacy", "giving anal intimacy",
            ))
        )
        if needs_reformat:
            bid_lbl = format_want_choice_label(
                active_bid,
                p_name,
                partner_gender=partner_gender,
                last_act=act_norm,
                player_bottom_worn=player_bottom_worn,
                partner_bottom_worn=partner_bottom_worn,
            )
        else:
            bid_lbl = bid_raw_lbl or f"Follow {p_name}'s lead right now"
        is_free_bid = bool(
            active_bid.get("bid_type") in ("ask_partner_desire", "player_yielded", "aftercare")
            or stage_u == "S6"
        )
        _bid_wid_raw = str(active_bid.get("want_id") or "").strip().lower()
        _bid_pid = _res_pid_bp(_bid_wid_raw) or _res_pid_bp(
            re.sub(r"^(?:act_|desire_|kink_)", "", _bid_wid_raw)
        )
        slot1 = {
            "label": bid_lbl,
            "stat": "NONE" if is_free_bid else "CHA",
            "requirement": 0 if is_free_bid else 5,
            "mp_cost": 0,
            "is_fallback": False,
            "_accept_active_bid": True,
            "accept_active_bid": True,
            "_free_bid": is_free_bid,
            "free_bid": is_free_bid,
            "bid_type": str(active_bid.get("bid_type") or ""),
            "stage_target": str(active_bid.get("stage_target") or ""),
            "want_id": str(active_bid.get("want_id") or ""),
            "want_category": str(active_bid.get("want_category") or ""),
            "sub_intent": bid_sub_intent,
            "intent": "intimate_act",
            "ends_dialogue": False,
            **({"pref_ids": [_bid_pid]} if _bid_pid else {}),
        }
    elif isinstance(current_want, dict) and str(current_want.get("choice_label") or current_want.get("want_label") or "").strip():
        cw_wid = str(current_want.get("want_id") or "").strip().lower()
        cw_raw_lbl = str(current_want.get("want_label") or "").strip()
        cw_sub_intent = infer_want_sub_intent(current_want)
        cw_needs_reformat = bool(
            cw_wid.startswith("act_")
            or current_want.get("choice_label")
            or cw_raw_lbl.lower().startswith((
                "receiving oral intimacy", "giving oral intimacy",
                "receiving anal intimacy", "giving anal intimacy",
            ))
        )
        cw_lbl = (
            format_want_choice_label(
                current_want,
                p_name,
                partner_gender=partner_gender,
                last_act=act_norm,
                player_bottom_worn=player_bottom_worn,
                partner_bottom_worn=partner_bottom_worn,
            )
            if cw_needs_reformat
            else cw_raw_lbl
        )
        _cw_pid = _res_pid_bp(cw_wid) or _res_pid_bp(
            re.sub(r"^(?:act_|desire_|kink_)", "", cw_wid)
        )
        slot1 = {
            "label": cw_lbl,
            "stat": "CHA",
            "requirement": 5,
            "mp_cost": 0,
            "is_fallback": False,
            "want_id": str(current_want.get("want_id") or ""),
            "want_category": str(current_want.get("want_category") or ""),
            "sub_intent": cw_sub_intent,
            "intent": "intimate_act",
            "ends_dialogue": False,
            **({"pref_ids": [_cw_pid]} if _cw_pid else {}),
        }

    # Remove duplicate labels vs slot1 / ask_choice
    seen_low = set()
    if slot1:
        seen_low.add(slot1["label"].strip().lower())
    seen_low.add(ask_choice["label"].strip().lower())
    filtered_body: List[Dict[str, Any]] = []
    for bc in body_choices:
        lk = str(bc.get("label") or "").strip().lower()
        if lk and lk not in seen_low:
            seen_low.add(lk)
            filtered_body.append(bc)

    # Round 2 spark option in S6 when allow_round_two is enabled
    round_two_choice: Optional[Dict[str, Any]] = None
    if allow_round_two and (stage_u == "S6" or (player_climaxed and not premature_finish)):
        round_two_choice = {
            "label": f"Ignite a second wind and pull {p_name} back in for Round 2",
            "stat": "END",
            "requirement": 6,
            "mp_cost": 0,
            "is_fallback": False,
            "round_two": True,
            "sub_intent": "round_two",
            "intent": "intimate_act",
            "ends_dialogue": False,
        }
        seen_low.add(round_two_choice["label"].strip().lower())

    # Extra stage/partner variations when scaling to 5-6 slots
    extra_vars: List[Dict[str, Any]] = []
    if multi_p and len(all_p_names) >= 2:
        pA_n, pB_n = all_p_names[0], all_p_names[1]
        extra_vars.extend([
            {
                "label": f"Keep both {pA_n} and {pB_n} trembling in sync with alternating caresses",
                "stat": "AGI",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            },
            {
                "label": f"Pull {pB_n} close while guiding {pA_n}'s rhythm beside you",
                "stat": "CHA",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
            },
        ])
    elif stage_u == "S6":
        extra_vars.append({
            "label": f"Murmur warm affection against {p_name}'s skin while {p_poss} pulse slows",
            "stat": "CHA",
            "requirement": 5,
            "mp_cost": 0,
            "is_fallback": False,
            "sub_intent": "aftercare",
        })
    elif stage_u == "S5":
        extra_vars.append({
            "label": f"Shift your hips for a closer angle and watch {p_name}'s breath hitch",
            "stat": "AGI",
            "requirement": 6,
            "mp_cost": 0,
            "is_fallback": False,
        })
    elif stage_u == "S4":
        if act_norm == "oral_give":
            swap_lbl = (
                f"Rise from between {p_name}'s thighs, trade places, and let {p_obj} pull down your bottoms to take you in {p_poss} mouth"
                if player_bottom_worn
                else f"Rise from between {p_name}'s thighs, lean back, and let {p_obj} take you in {p_poss} mouth"
            )
            extra_vars.append({
                "label": swap_lbl,
                "stat": "CHA",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "oral_receive",
            })
        elif act_norm == "oral_receive":
            swap_lbl = (
                f"Pull back gently, pull aside {p_name}'s lower garments, and trade places to go down on {p_obj}"
                if partner_bottom_worn
                else f"Pull back gently, trade places with {p_name}, and lower your lips and tongue to {p_obj}"
            )
            extra_vars.append({
                "label": swap_lbl,
                "stat": "CHA",
                "requirement": 6,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "oral_give",
            })
        extra_vars.append({
            "label": f"Vary your pace along {p_name}'s {spot_phrase} to build aching tension",
            "stat": "PER",
            "requirement": 6,
            "mp_cost": 0,
            "is_fallback": False,
        })
    else:
        extra_vars.append({
            "label": f"Trace {p_name}'s {spot_phrase} slowly to tease {p_obj} into wanting more",
            "stat": "PER",
            "requirement": 6,
            "mp_cost": 0,
            "is_fallback": False,
        })

    if not multi_p:
        dem_id_e = normalize_demeanor_id(demeanor, default="") if demeanor else ""
        dyn_id_e = normalize_dynamic_id(dynamic, default="") if dynamic else ""
        op_prof_e = openness_profile if isinstance(openness_profile, dict) else {}
        op_tier_e = str(op_prof_e.get("tier") or "").lower()
        p_worn_map = partner_worn_garments if isinstance(partner_worn_garments, dict) else {}
        pc_worn_map = player_worn_garments if isinstance(player_worn_garments, dict) else {}
        if stage_u in ("S3", "S4") and p_worn_map:
            _p_slot_k, _p_item = next(iter(p_worn_map.items()))
            extra_vars.append({
                "label": f"Slip off {p_name}'s {_p_item} slowly and kiss the skin underneath",
                "stat": "AGI",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "undress_partner",
            })
        elif stage_u in ("S3", "S4") and pc_worn_map and player_bottom_worn:
            _pc_item = pc_worn_map.get("bottom") or pc_worn_map.get("under_bottom") or "bottoms"
            extra_vars.append({
                "label": f"Unfasten and slide off your {_pc_item} while holding {p_name}'s gaze",
                "stat": "CHA",
                "requirement": 5,
                "mp_cost": 0,
                "is_fallback": False,
                "sub_intent": "undress_self",
            })
        if stage_u in ("S3", "S4", "S5"):
            if dyn_id_e in ("commanding", "voracious"):
                extra_vars.append({
                    "label": f"Yield control and let {p_name} guide your pace and position",
                    "stat": "CHA",
                    "requirement": 4,
                    "mp_cost": 0,
                    "is_fallback": False,
                    "sub_intent": "player_yielded",
                })
            elif op_tier_e in ("prude", "shy") or dem_id_e in ("bashful", "coy") or bool(op_prof_e.get("bluff_crack_active")):
                extra_vars.append({
                    "label": f"Hold {p_name}'s gaze and coax {p_obj} softly past {p_poss} blush",
                    "stat": "CHA",
                    "requirement": 4,
                    "mp_cost": 0,
                    "is_fallback": False,
                })
            elif dem_id_e in ("sultry", "teasing", "playful"):
                extra_vars.append({
                    "label": f"Tease {p_name} right up to the edge and make {p_obj} ask for more",
                    "stat": "CHA",
                    "requirement": 5,
                    "mp_cost": 0,
                    "is_fallback": False,
                })

    for ev in extra_vars:
        ek = str(ev.get("label") or "").strip().lower()
        if ek and ek not in seen_low:
            seen_low.add(ek)
            filtered_body.append(ev)

    slow_down_choice: Optional[Dict[str, Any]] = None
    if stage_u in ("S3", "S4", "S5"):
        slow_down_choice = {
            "label": "Slow down and catch your breath",
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "is_fallback": False,
            "sub_intent": "slow_down",
            "intent": "affection_touch",
            "ends_dialogue": False,
            "_free_bid": True,
        }
        seen_low.add(slow_down_choice["label"].strip().lower())

    # Also keep post-climax skill-checked aftercare when unlocked (single or all partners climaxed)
    _keep_aftercare_bp = next(
        (dict(c) for c in body_choices if str(c.get("sub_intent") or "").lower() == "aftercare" and c.get("stat") not in ("NONE", "FREE")),
        None,
    )
    if _keep_aftercare_bp:
        filtered_body = [c for c in filtered_body if str(c.get("sub_intent") or "").lower() != "aftercare" or c.get("stat") in ("NONE", "FREE")]

    non_exit_budget = max(3, slot_target - 1)
    core_candidates = ([slot1] if slot1 else []) + list(filtered_body)
    priority_tails = [
        t for t in (_keep_aftercare_bp, round_two_choice) if t is not None
    ]
    optional_tails = [
        t for t in (ask_choice, slow_down_choice) if t is not None
    ]
    min_core_keep = min(len(core_candidates), 3 if _keep_aftercare_bp else 2)
    chosen_tails = list(priority_tails[: max(0, non_exit_budget - min_core_keep)])
    for opt_t in optional_tails:
        if len(chosen_tails) + min_core_keep < non_exit_budget:
            chosen_tails.append(opt_t)
    core_budget = max(0, non_exit_budget - len(chosen_tails))
    assembled: List[Dict[str, Any]] = []
    assembled.extend(core_candidates[:core_budget])
    assembled.extend(chosen_tails)
    assembled.append(exit_choice)

    default_target = " and ".join(all_p_names) if (multi_p and all_p_names) else p_name
    for c in assembled:
        _stamp_intimate_choice(c, default_target, act_norm, exit_label, partner_actors=partner_actors)

    guide_lines = list(base_res.get("guide_lines") or [])
    if not guide_lines:
        guide_lines = [
            "- HYBRID CHOICE BLUEPRINTS (Dynamic-First Slot Intent Contracts — adapt to the exact intimate act, partner reactions, clothing, and postures for `next_choices`):"
        ]
    if slot1:
        guide_lines.insert(1, f"  * Active Bid (Slot 1): \"{slot1['label']}\"")

    return {
        "choices": assembled,
        "exit_label": exit_label,
        "guide_lines": guide_lines,
    }


def build_intimate_choice_blueprints(
    partner_name: str,
    last_act: str = "foreplay_nongenital",
    player_posture: str = "",
    partner_posture: str = "",
    player_meter: int = 0,
    partner_meter: int = 0,
    partner_climaxed: bool = False,
    player_climaxed: bool = False,
    premature_finish: bool = False,
    partner_demanded: bool = True,
    sensitive_spots: Any = None,
    partner_actors: Optional[List[Dict[str, Any]]] = None,
    partner_gender: str = "Female",
    discovered_intimate: Optional[Dict[str, Any]] = None,
    openness_profile: Optional[Dict[str, Any]] = None,
    *,
    stage: str = "",
    active_bid: Optional[Dict[str, Any]] = None,
    current_want: Optional[Dict[str, Any]] = None,
    allow_round_two: bool = False,
    unlocked_variations: Any = 0,
    player_bottom_worn: bool = False,
    partner_bottom_worn: bool = False,
    demeanor: str = "",
    dynamic: str = "",
    scene_position: str = "",
    contact_surface: str = "",
    player_worn_garments: Optional[Dict[str, str]] = None,
    partner_worn_garments: Optional[Dict[str, str]] = None,
    recent_choice_labels: Optional[List[str]] = None,
    partner_satisfaction: str = "",
    partner_satisfaction_map: Optional[Dict[str, str]] = None,
    player_gender: str = "Male",
    player_has_penis: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Builds Act-, Posture-, Sensitive-Spot-, Preference-, and Meter-Aware choice blueprints for the
    Hybrid Guided Intimate System. Supports single or multiple partners:
      - Used by `format_physical_state_prompt` to guide the LLM before generation.
      - Used by `clean_choices_impl` as the state-accurate fallback safety net.
    """
    p_name = partner_name or "Partner"
    act_norm = str(last_act or "foreplay_nongenital").lower()
    is_kneeling = "kneel" in str(player_posture or "").lower() or act_norm == "oral_give"
    disc = discovered_intimate if isinstance(discovered_intimate, dict) else {}
    eff_spots = sensitive_spots or disc.get("sensitive_spots")
    spot_phrase = _clean_spot_phrase(eff_spots, is_kneeling=is_kneeling)
    high_excitement = (player_meter >= 70 or partner_meter >= 70)

    disc_desires = _extract_discovered_list(disc, "desires") + _extract_discovered_list(disc, "kinks")
    disc_likes_low = ", ".join(_extract_discovered_list(disc, "act_likes")).lower()
    disc_dislikes_low = ", ".join(_extract_discovered_list(disc, "act_dislikes")).lower()
    prefers_receiving_oral = ("receiving oral" in disc_likes_low or "receiving_oral" in disc_likes_low)
    dislikes_receiving_oral = ("receiving oral" in disc_dislikes_low or "receiving_oral" in disc_dislikes_low)
    prefers_slow = ("slow & sensual" in disc_likes_low or "slow_sensual" in disc_likes_low)
    dislikes_rough = ("rough handling" in disc_dislikes_low or "rough_handling" in disc_dislikes_low)
    first_desire_cue = disc_desires[0].lower() if disc_desires else ""

    if partner_actors and len(partner_actors) >= 2:
        res = _build_multipartner_blueprints(
            p_name=p_name,
            act_norm=act_norm,
            player_meter=player_meter,
            player_climaxed=player_climaxed,
            premature_finish=premature_finish,
            sensitive_spots=sensitive_spots,
            partner_actors=partner_actors,
            partner_gender=partner_gender,
            partner_satisfaction_map=partner_satisfaction_map,
            player_gender=player_gender,
            player_has_penis=player_has_penis,
        )
    else:
        res = _build_single_partner_blueprints(
            p_name=p_name,
            act_norm=act_norm,
            spot_phrase=spot_phrase,
            high_excitement=high_excitement,
            player_meter=player_meter,
            partner_meter=partner_meter,
            partner_climaxed=partner_climaxed,
            player_climaxed=player_climaxed,
            premature_finish=premature_finish,
            partner_demanded=partner_demanded,
            partner_actors=partner_actors,
            partner_gender=partner_gender,
            disc=disc,
            disc_likes_low=disc_likes_low,
            disc_dislikes_low=disc_dislikes_low,
            prefers_receiving_oral=prefers_receiving_oral,
            dislikes_receiving_oral=dislikes_receiving_oral,
            prefers_slow=prefers_slow,
            dislikes_rough=dislikes_rough,
            first_desire_cue=first_desire_cue,
            openness_profile=openness_profile,
            player_bottom_worn=player_bottom_worn,
            partner_bottom_worn=partner_bottom_worn,
            demeanor=demeanor,
            dynamic=dynamic,
            scene_position=scene_position,
            contact_surface=contact_surface,
            player_worn_garments=player_worn_garments,
            partner_worn_garments=partner_worn_garments,
            recent_choice_labels=recent_choice_labels,
            partner_satisfaction=partner_satisfaction,
            partner_satisfaction_map=partner_satisfaction_map,
            player_gender=player_gender,
            player_has_penis=player_has_penis,
        )

    stage_u = str(stage or "").strip().upper()
    if (
        stage_u in ("S3", "S4", "S5", "S6")
        or active_bid is not None
        or current_want is not None
        or allow_round_two
        or unlocked_variations
    ):
        return _enrich_and_scale_intimate_choices(
            res,
            p_name=p_name,
            act_norm=act_norm,
            spot_phrase=spot_phrase,
            player_climaxed=player_climaxed,
            premature_finish=premature_finish,
            partner_actors=partner_actors,
            partner_gender=partner_gender,
            stage=stage_u,
            active_bid=active_bid,
            current_want=current_want,
            allow_round_two=allow_round_two,
            unlocked_variations=unlocked_variations,
            player_bottom_worn=player_bottom_worn,
            partner_bottom_worn=partner_bottom_worn,
            demeanor=demeanor,
            dynamic=dynamic,
            scene_position=scene_position,
            contact_surface=contact_surface,
            player_worn_garments=player_worn_garments,
            partner_worn_garments=partner_worn_garments,
            recent_choice_labels=recent_choice_labels,
            openness_profile=openness_profile,
        )
    return res
