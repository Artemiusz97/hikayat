"""Hybrid guided intimate choice blueprint generator for single and multiple partners.

Belongs here: situation-, posture-, preference-, and excitement-aware choice templates for pre-turn guides and cleaner fallbacks.
Does not belong here: choice contradiction filtering (`choice_guards.py`), excitement calculation (`engine.py`), or UI formatting.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .choice_guards import _clean_spot_phrase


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
    lbl = c.get("label", "")
    lbl_low = lbl.lower()
    if c.get("stat") in ("NONE", "FREE") or lbl == ex_lbl:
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
        if any(w in lbl_low for w in ("anal", "pegging", "rear", "anus")):
            c["sub_intent"] = "anal_receive" if any(w in lbl_low for w in ("pegs", "takes you", "into your rear")) else "anal_give"
        elif any(w in lbl_low for w in (
            "thrust", "drive deeper", "penetrat", "intercourse", "ride his", "ride her",
            "deeper angle", "deeper intimacy", "more intimate position", "escalate from manual",
            "shift positions", "rising passion", "drive toward your own release",
        )):
            c["sub_intent"] = "intercourse"
        elif any(w in lbl_low for w in ("oral", "tongue", "lick", "suck", "mouth")):
            if act_nm == "oral_receive" or "mouth around" in lbl_low or "pleasures you with" in lbl_low:
                c["sub_intent"] = "oral_receive"
            elif act_nm == "oral_mutual":
                c["sub_intent"] = "oral_mutual"
            else:
                c["sub_intent"] = "oral_give"
        elif any(w in lbl_low for w in ("finger", "hand")):
            if act_nm == "manual_receive" or "strokes you" in lbl_low:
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

        # Slot 4: Shared Exit / Natural Pause
        exit_label = f"Ease back gently, pause to catch your breath, and hold {all_p_names_str} close"
        choices = [
            {"label": slot1_lbl, "stat": slot1_stat, "requirement": 6, "mp_cost": 0, "is_fallback": False},
            {"label": slot2_lbl, "stat": slot2_stat, "requirement": 6, "mp_cost": 0, "is_fallback": False},
            slot3,
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]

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
) -> Dict[str, Any]:
    """Builds choice blueprints for single-partner (1-on-1) intimate encounters."""
    p_gender_low = str(partner_gender or "Female").lower()
    is_male_p = "male" in p_gender_low and "female" not in p_gender_low
    p_poss = "his" if is_male_p else "her"
    p_obj = "him" if is_male_p else "her"
    p_subj = "he" if is_male_p else "she"

    # 1. Post-Premature Finish Negotiation
    if player_climaxed and premature_finish:
        if partner_demanded:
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
            hold_opt = {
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
        slot1_lbl = (
            f"Hold {p_name} steady by the hips and lick tenderly through {p_poss} trembling aftershocks"
            if partner_climaxed
            else f"Hold {p_name} by the hips and deepen the teasing rhythm of your tongue"
        )
        slot2_lbl = f"Caress {p_name}'s {spot_phrase} while maintaining steady oral stimulation"
        if partner_meter >= 70:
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
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]
    # 3. Oral Receive (Partner performing oral on player)
    elif act_norm == "oral_receive":
        slot1_lbl = f"Steady your breathing and guide {p_name}'s head as {p_subj} deepens {p_poss} oral pace"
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
        slot1_lbl = (
            f"Stroke {p_name} gently with your fingers through {p_poss} trembling aftershocks"
            if partner_climaxed
            else f"Curl your fingers with a steady, attentive pace to build {p_name}'s pleasure"
        )
        slot2_lbl = f"Kiss and caress {p_name}'s {spot_phrase} while teasing {p_obj} with your hand"
        if partner_meter >= 70:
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
        slot1_lbl = f"Hold {p_name}'s gaze and lean into the steady rhythm of {p_poss} hand"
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
        slot1_lbl = (
            (
                f"Hold {p_name} close as {p_subj} catches {p_poss} breath through {p_poss} climax aftershocks"
                if is_male_p
                else f"Maintain a steady, deep rhythm and hold {p_name} through {p_poss} climax aftershocks"
            )
            if partner_climaxed
            else f"Maintain a steady, deep rhythm and lock eyes with {p_name}"
        )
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
            {"label": exit_label, "stat": "NONE", "requirement": 0, "mp_cost": 0, "is_fallback": False},
        ]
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

    if dislikes_receiving_oral:
        for _c in choices:
            if "tongue" in _c["label"].lower() and "edge" in _c["label"].lower():
                _c["label"] = f"Use gentle, attentive fingers along {p_name}'s {spot_phrase} to bring {p_obj} closer"

    guide_lines = [
        "- HYBRID CHOICE BLUEPRINTS (Adapt these situational archetypes to the exact intimate act, partner reactions, and postures for `next_choices` — NEVER mix in quest objectives, clues, or investigation props, and NEVER prefix with ⭐, 🎯, or ⚡):"
    ]
    if disc:
        cue_parts = []
        if first_desire_cue:
            cue_parts.append(f"discovered desires/kinks ({first_desire_cue})")
        if disc_likes_low:
            cue_parts.append(f"liked acts ({disc_likes_low})")
        if disc_dislikes_low:
            cue_parts.append(f"EXCLUDE disliked acts ({disc_dislikes_low})")
        if cue_parts:
            guide_lines.append("  * Discovered Preference Guidance: " + "; ".join(cue_parts) + ".")
    for idx, c in enumerate(choices, 1):
        _stamp_intimate_choice(c, p_name, act_norm, exit_label, partner_actors=partner_actors)
        stat_tag = "FREE" if c["stat"] in ("NONE", "FREE") else c["stat"]
        guide_lines.append(f"  {idx}. [{stat_tag}] \"{c['label']}\"")

    return {
        "choices": choices,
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
        return _build_multipartner_blueprints(
            p_name=p_name,
            act_norm=act_norm,
            player_meter=player_meter,
            player_climaxed=player_climaxed,
            premature_finish=premature_finish,
            sensitive_spots=sensitive_spots,
            partner_actors=partner_actors,
            partner_gender=partner_gender,
        )

    return _build_single_partner_blueprints(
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
    )
