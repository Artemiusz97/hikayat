"""Intimate action classification, pronoun normalization, and partner-scoped text analysis.

Belongs here: actor endurance lookup, partner name/target scoping, and `classify_intimate_act`.
Does not belong here: excitement delta computation (`modifiers.py`) or choice blueprint generation (`blueprints.py`).
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional

from .constants import (
    ALL_GENITAL_KEYWORDS,
    ANAL_DETECTION_KEYWORDS,
    ANAL_PENETRATIVE_KEYWORDS,
    ANAL_RECEIVE_INDICATORS,
    EXPLICIT_ORAL_TRIGGERS,
    INTIMATE_DISENGAGEMENT_KEYWORDS,
    INTIMATE_INTENT_KEYWORDS,
    MANUAL_GIVE_INDICATORS,
    MANUAL_KEYWORDS,
    MANUAL_RECEIVE_INDICATORS,
    MOUTH_KISS_KEYWORDS,
    NON_GENITAL_BODY_PARTS,
    ORAL_GIVE_INDICATORS,
    ORAL_KEYWORDS,
    ORAL_RECEIVE_INDICATORS,
    PENETRATIVE_EXCLUSIVE_VERBS,
    PENETRATIVE_KEYWORDS,
    SELF_PLEASURE_KEYWORDS,
    SELF_PLEASURE_MUTUAL_INDICATORS,
    SELF_PLEASURE_PARTNER_INDICATORS,
    SELF_PLEASURE_PLAYER_INDICATORS,
    matches_boundary,
    sanitize_scunthorpe_text,
)


def get_actor_endurance(actor: Dict[str, Any], is_player: bool = False) -> int:
    """Computes actor's intimate endurance rating (1 to 10)."""
    if is_player:
        end_val = actor.get("end_", actor.get("END", 5))
        try:
            return max(1, min(10, int(end_val)))
        except (ValueError, TypeError):
            return 5

    # Derive NPC intimate endurance deterministically
    base = 5
    appr = actor.get("appearance", {}) if isinstance(actor, dict) else {}
    if not isinstance(appr, dict):
        appr = {}

    physique = str(appr.get("physique") or "").lower()
    dyn = str(appr.get("intimate_dynamic") or appr.get("dynamic") or "").lower()
    traits = [str(t).lower() for t in (actor.get("traits") or [])]

    # Physique impact
    if any(k in physique for k in ("athletic", "muscular", "toned", "tall", "beastfolk")):
        base += 2
    elif any(k in physique for k in ("stocky", "burly", "sturdy")):
        base += 1
    elif any(k in physique for k in ("slim", "petite", "frail", "slender", "soft")):
        base -= 1

    # Dynamic impact
    if any(k in dyn for k in ("dominant", "proactive", "insatiable")):
        base += 2
    elif any(k in dyn for k in ("receptive", "yielding", "gentle", "submissive")):
        base -= 2

    # Traits impact
    if any(k in traits for k in ("athletic", "tough", "resilient", "determined", "competitive")):
        base += 1
    elif any(k in traits for k in ("sensitive", "frail", "delicate", "shy", "timid")):
        base -= 1

    # Deterministic seed hash based on name for natural variety
    name = str(actor.get("name", "npc")).lower()
    h = int(hashlib.md5(name.encode("utf-8")).hexdigest()[:4], 16)
    variance = (h % 3) - 1  # -1, 0, or +1

    return max(1, min(10, base + variance))


def _actor_has_aroused(char_dict: Optional[Dict[str, Any]] = None, actor_data: Optional[Dict[str, Any]] = None) -> bool:
    """Checks if a partner character or actor entry currently has active Aroused stacks/status."""
    if actor_data:
        if isinstance(actor_data.get("aroused_sources"), list) and len(actor_data["aroused_sources"]) > 0:
            return True
        if actor_data.get("aroused") is True or int(actor_data.get("aroused_turns", 0) or 0) > 0:
            return True
        raw_eff = actor_data.get("status_effects")
        if isinstance(raw_eff, list):
            for e in raw_eff:
                if isinstance(e, str) and "aroused" in e.lower():
                    return True
                elif isinstance(e, dict) and "aroused" in str(e.get("name", "")).lower():
                    return True
        elif isinstance(raw_eff, str) and "aroused" in raw_eff.lower():
            return True

    if char_dict:
        raw_eff = char_dict.get("status_effects")
        if isinstance(raw_eff, list):
            for e in raw_eff:
                if isinstance(e, str) and "aroused" in e.lower():
                    return True
                elif isinstance(e, dict) and "aroused" in str(e.get("name", "")).lower():
                    return True
        elif isinstance(raw_eff, str) and "aroused" in raw_eff.lower():
            return True
        if char_dict.get("aroused") is True or int(char_dict.get("aroused_turns", 0) or 0) > 0:
            return True

    return False


def _normalize_partner_pronouns(
    text: str,
    partner_name: str,
    partner_contact: Optional[Dict[str, Any]] = None
) -> str:
    """
    Produces a copy of `text` with partner name references normalized to gendered
    pronouns ('her'/'his' for possessives, 'her'/'him' for objects) so keyword tuples
    like 'lick her core', 'guide her head', 'focus your tongue on her core' match
    seamlessly when the player or LLM uses the NPC's name (e.g. "Mia Yamada's core").
    """
    if not text or not partner_name:
        return ""
    p_clean = str(partner_name).strip().strip("*_`\"' ").lower()
    if not p_clean or p_clean == "partner":
        return ""
    gender = ""
    if isinstance(partner_contact, dict):
        gender = str(partner_contact.get("gender") or "").lower()
        if not gender and isinstance(partner_contact.get("appearance"), dict):
            gender = str(partner_contact["appearance"].get("gender") or "").lower()
    t_low = text.lower()
    is_male = gender in ("male", "man", "boy", "m") or (
        not gender and bool(re.search(r"\b(he|him|his)\b", t_low)) and not bool(re.search(r"\b(she|her|hers)\b", t_low))
    )
    poss_pronoun = "his" if is_male else "her"
    obj_pronoun = "him" if is_male else "her"

    from content import namegen
    names_to_replace = [p_clean]
    first_name = (p_clean.split() or [""])[0]
    given_name = namegen.extract_first_and_last_name(partner_name)[0].lower().strip()
    for fn in (first_name, given_name):
        if fn and len(fn) >= 3 and fn != p_clean and fn not in namegen.NAME_PARTICLES_AND_HONORIFICS and fn not in names_to_replace:
            names_to_replace.append(fn)

    if not any(n in t_low for n in names_to_replace):
        return t_low

    norm = t_low
    for n in names_to_replace:
        esc = re.escape(n)
        norm = re.sub(rf"\b{esc}'s\b", poss_pronoun, norm)
        norm = re.sub(rf"\b{esc}\b", obj_pronoun, norm)

    # Collapse coordinate partner phrases (e.g. "finger kana and her" -> "finger her",
    # "stroke her and elena with your fingers" -> "stroke her with your fingers")
    # so pronoun-bound keyword tuples match for every partner in a coordinate list.
    _coord_stop = r"(?!you\b|your\b|yours\b|yourself\b|kiss\b|touch\b|caress\b|lick\b|suck\b|stroke\b|rub\b|hold\b|pull\b|draw\b|tease\b|press\b|slide\b|thrust\b|sink\b|guide\b|bring\b|make\b|take\b|give\b|use\b|keep\b|let\b|leave\b)[a-z]+(?:'s)?"
    norm_coord = re.sub(
        rf"\b(?:both\s+)?({obj_pronoun}|{poss_pronoun})\s+and\s+{_coord_stop}\b",
        r"\1",
        norm,
    )
    norm_coord = re.sub(
        rf"\b(?:both\s+)?{_coord_stop}\s+and\s+({obj_pronoun}|{poss_pronoun})\b",
        r"\1",
        norm_coord,
    )
    if norm_coord != norm:
        return f"{norm} {norm_coord}"
    return norm


def is_name_in_turn(name_str: str, text: str) -> bool:
    """Checks whether `name_str` (full name or >=3 char first/given name) appears in `text` on word boundaries."""
    if not name_str or not text:
        return False
    clean_n = str(name_str).strip().strip("*_`\"' ").lower()
    if not clean_n:
        return False
    if re.search(rf"\b{re.escape(clean_n)}\b", text, re.IGNORECASE):
        return True
    from content import namegen
    first_n = (clean_n.split() or [""])[0]
    given_n = namegen.extract_first_and_last_name(clean_n)[0].lower().strip()
    for fn in {first_n, given_n}:
        if len(fn) >= 3 and fn not in namegen.NAME_PARTICLES_AND_HONORIFICS and re.search(rf"\b{re.escape(fn)}\b", text, re.IGNORECASE):
            return True
    return False


def is_actively_targeted_in_action(name_str: str, text: str) -> bool:
    """
    Returns True if `name_str` is actively targeted in `text` (ignoring passive
    subordinate spectator/recovery clauses such as 'while Kana watches/rests/recovers'
    or 'staying close to Kana').
    """
    if not is_name_in_turn(name_str, text):
        return False
    from content import namegen
    clean_n = str(name_str).strip().strip("*_`\"' ").lower()
    first_n = (clean_n.split() or [""])[0]
    given_n = namegen.extract_first_and_last_name(clean_n)[0].lower().strip()
    patterns = [re.escape(clean_n)]
    for fn in (first_n, given_n):
        if len(fn) >= 3 and fn != clean_n and fn not in namegen.NAME_PARTICLES_AND_HONORIFICS and re.escape(fn) not in patterns:
            patterns.append(re.escape(fn))
    n_pat = "(?:" + "|".join(patterns) + ")"
    stripped = re.sub(
        rf"\b(?:as|while)\s+{n_pat}(?:'s|\s+\w+)?\s+(?:recovers|rests|watches|waits|catches|lies|sits|sleeps|breathes|trembles|shudders)\b[^,.;]*",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    stripped = re.sub(
        rf"\b(?:resting|lying|sitting|kneeling)\s+(?:beside|against|near|next\s+to)\s+{n_pat}\b",
        " ",
        stripped,
        flags=re.IGNORECASE,
    )
    stripped = re.sub(
        rf"\bbeside\s+{n_pat}\b",
        " ",
        stripped,
        flags=re.IGNORECASE,
    )
    return is_name_in_turn(name_str, stripped)


def scope_text_to_partner(text: str, target_partner: str, other_partners: List[str]) -> str:
    """
    In multi-partner encounters, filters out clauses from `text` that explicitly
    target ONLY an `other_partner` (e.g. 'while maintaining rhythm with Kana' when
    evaluating Elena), while preserving coordinate multi-partner clauses (e.g.
    'both Kana and Elena') and clauses addressing `target_partner`.
    """
    if not text or not other_partners:
        return text
    if not any(is_name_in_turn(op, text) for op in other_partners):
        return text

    from content import namegen
    raw_clauses = re.split(
        r"(?<=[.!?;])\s+|\b(?:while|as|whereas)\b",
        text,
        flags=re.IGNORECASE,
    )
    all_p = [target_partner] + list(other_partners)
    p_tokens = []
    for pn in all_p:
        cn = str(pn).strip().strip("*_`\"' ").lower()
        if cn:
            p_tokens.append(re.escape(cn))
            fn = (cn.split() or [""])[0]
            gn = namegen.extract_first_and_last_name(cn)[0].lower().strip()
            for tok in (fn, gn):
                if len(tok) >= 3 and tok != cn and tok not in namegen.NAME_PARTICLES_AND_HONORIFICS and re.escape(tok) not in p_tokens:
                    p_tokens.append(re.escape(tok))
    p_union = "(?:" + "|".join(p_tokens) + ")(?:'s)?" if p_tokens else ""

    clauses: List[str] = []
    for rc in raw_clauses:
        rc_str = rc.strip()
        if not rc_str:
            continue
        has_t = is_name_in_turn(target_partner, rc_str)
        has_o = any(is_name_in_turn(op, rc_str) for op in other_partners)
        if has_t and has_o and p_union:
            is_coord = bool(
                re.search(
                    rf"\b{p_union}\s*(?:,\s*{p_union}\s*)*(?:,\s*)?\b(?:and|or)\s+(?:both\s+)?{p_union}\b",
                    rc_str,
                    flags=re.IGNORECASE,
                )
                or re.search(
                    r"\b(?:between|both|among)\b[^.!?;]*\b(?:and|&)\b",
                    rc_str,
                    flags=re.IGNORECASE,
                )
            )
            if not is_coord:
                sub_parts = [sp.strip() for sp in re.split(r",\s+|\s+\band\b\s+", rc_str, flags=re.IGNORECASE) if sp.strip()]
                if len(sub_parts) > 1 and any(
                    is_name_in_turn(target_partner, sp) != any(is_name_in_turn(op, sp) for op in other_partners)
                    for sp in sub_parts
                ):
                    clauses.extend(sub_parts)
                    continue
        clauses.append(rc_str)

    kept: List[str] = []
    current_owner: Optional[str] = None
    for cl_str in clauses:
        has_t = is_name_in_turn(target_partner, cl_str)
        has_o = any(is_name_in_turn(op, cl_str) for op in other_partners)
        if has_t:
            kept.append(cl_str)
            current_owner = "target"
        elif has_o:
            current_owner = "other"
        else:
            if current_owner != "other":
                kept.append(cl_str)

    return " ".join(kept).strip() if kept else text


def classify_intimate_act(
    action_str: str,
    intimate_contact_str: str = "",
    player_name: str = "Player",
    partner_name: str = "Partner",
    partner_contact: Optional[Dict[str, Any]] = None,
    narrative_str: str = "",
    *,
    allow_narrative_promotion: bool = True,
) -> Dict[str, Any]:
    """
    Classifies an intimate action to determine act type, directionality, and sensitive spot matches.

    Returns:
        {
            "act_type": "penetrative" | "anal_give" | "anal_receive" | "oral_give" | "oral_receive"
                        | "oral_mutual" | "manual_give" | "manual_receive" | "foreplay_nongenital" | "none",
            "player_stimulated": bool,
            "partner_stimulated": bool,
            "sensitive_spot_matched": bool,
            "matched_spot": str
        }
    """
    from mechanics.characters.physical_state import is_erotic_intimate_contact
    from .constants import EXPLICIT_AFFECTION_VERBS, PHYSICAL_TOUCH_VERBS

    eff_narrative_str = (
        narrative_str
        if (allow_narrative_promotion or is_erotic_intimate_contact(intimate_contact_str))
        else ""
    )
    turn_raw = f"{action_str or ''} {eff_narrative_str or ''}".lower().strip()
    if not turn_raw:
        turn_raw = (intimate_contact_str or "").lower().strip()
    p_name_low = player_name.lower().strip()
    partner_low = partner_name.lower().strip()
    ic_low = (intimate_contact_str or "").lower().strip()

    res = {
        "act_type": "none",
        "player_stimulated": False,
        "partner_stimulated": False,
        "sensitive_spot_matched": False,
        "matched_spot": "",
        "turn_off_triggered": False,
        "disliked_act_ids": [],
        "behavioral_dislike_ids": [],
    }

    if not turn_raw:
        return res

    turn_norm = _normalize_partner_pronouns(turn_raw, partner_name, partner_contact)
    clean_text = f"{sanitize_scunthorpe_text(turn_raw)} {sanitize_scunthorpe_text(turn_norm)}".strip()

    act_raw = (action_str or "").lower().strip()
    act_norm_str = _normalize_partner_pronouns(act_raw, partner_name, partner_contact)
    act_only = f"{sanitize_scunthorpe_text(act_raw)} {sanitize_scunthorpe_text(act_norm_str)}".strip()

    # 0. Action Disengagement & Intent Gate
    if action_str:
        has_act_genital = matches_boundary(act_only, ALL_GENITAL_KEYWORDS)
        if not has_act_genital:
            # If the player chose an explicit disengagement, withdrawal, or combat action
            if any(kw in act_only for kw in INTIMATE_DISENGAGEMENT_KEYWORDS):
                has_continuation = any(
                    cue in act_only
                    for cue in (
                        "flip", "hands and knees", "harder", "from behind", "thrust", "drive",
                        "pound", "deep", "deeper", "behind", "position", "positions", "turn her",
                        "turn him", "over the edge", "finish", "cum", "spill", "pleasure", "take her",
                        "taking her", "take him", "taking him"
                    )
                )
                is_prop_retrieval = bool(re.search(r"\bpull(?:ed)?\s+out\s+(?:a|an|the|that|this|her|his|my|some|your)?\s*(?:paper|script|page|note|clue|item|weapon|coin|book|letter|phone|device|wallet|card|key|sheet)\b", act_only))
                if not (has_continuation or is_prop_retrieval):
                    return res
            # If not currently in an ongoing intimate contact, innocent actions cannot be made intimate by background narrative
            if not is_erotic_intimate_contact(intimate_contact_str):
                has_explicit_affection = bool(
                    matches_boundary(act_only, MOUTH_KISS_KEYWORDS)
                    or matches_boundary(act_only, EXPLICIT_AFFECTION_VERBS)
                    or matches_boundary(act_only, INTIMATE_INTENT_KEYWORDS)
                )
                has_partner_ref = bool(
                    (partner_low and partner_low in act_raw)
                    or matches_boundary(act_raw, ("her", "she", "hers", "him", "his", "them", "their"))
                    or has_explicit_affection
                )
                has_paired_touch = bool(
                    matches_boundary(act_only, PHYSICAL_TOUCH_VERBS)
                    and matches_boundary(act_only, NON_GENITAL_BODY_PARTS)
                )
                has_act_intimate = has_partner_ref and (has_explicit_affection or has_paired_touch)
                if not has_act_intimate:
                    return res

    # Check for mouth kissing (non-genital) to avoid false oral triggers:
    # E.g. "Kiss Kana softly on the mouth", "Kiss her lips" without lap/groin/cock/clit/suction/etc.
    is_mouth_kiss = matches_boundary(clean_text, MOUTH_KISS_KEYWORDS)
    has_explicit_oral_trigger = matches_boundary(clean_text, EXPLICIT_ORAL_TRIGGERS)
    is_foreplay_only = False
    if is_mouth_kiss and not has_explicit_oral_trigger and not matches_boundary(clean_text, PENETRATIVE_KEYWORDS) and not matches_boundary(clean_text, MANUAL_KEYWORDS):
        res["act_type"] = "foreplay_nongenital"
        is_foreplay_only = True

    has_active_continuation_cue = any(
        cue in clean_text
        for cue in (
            "rhythm", "pace", "deeper", "deepen", "angle", "shift position",
            "transition positions", "build the heat", "build her pleasure",
            "build his pleasure", "build their pleasure", "over the edge",
            "to the edge", "into climax", "toward climax", "reach climax",
            "toward your own release", "into your own release",
            "coordinating your touch", "coordinate your touch", "rising passion",
            "aftershocks", "relentless", "from behind", "hands and knees",
            "taking her", "taking him", "take her", "take him", "harder", "flip her", "flip him"
        )
    ) or (("mutual oral" in ic_low or "oral mutual" in ic_low or "69" in ic_low) and "staying close to" in clean_text)
    has_ongoing_genital_ic = (
        "player reached climax spent" not in ic_low
        and any(
            g_ic in ic_low
            for g_ic in (
                "intercourse", "oral give", "oral receive", "oral mutual", "mutual oral", "69",
                "manual give", "manual receive", "anal give", "anal receive",
            )
        )
    )

    # If text explicitly only mentions non-genital parts and verbs without any genital keywords
    has_genital_kw = matches_boundary(clean_text, ALL_GENITAL_KEYWORDS)
    if not is_foreplay_only and not has_genital_kw and not (has_ongoing_genital_ic and has_active_continuation_cue):
        has_explicit_aff_clean = matches_boundary(clean_text, EXPLICIT_AFFECTION_VERBS)
        has_paired_touch_clean = (
            matches_boundary(clean_text, PHYSICAL_TOUCH_VERBS)
            and matches_boundary(clean_text, NON_GENITAL_BODY_PARTS)
        )
        if has_explicit_aff_clean or has_paired_touch_clean:
            res["act_type"] = "foreplay_nongenital"
            is_foreplay_only = True

    # Prioritize explicit player action category over narrative recaps of previous turns
    _pen_verb_target_re = re.compile(
        r"\b(?:push|press|ease|slip|sink|slide|thrust|drive|bury|move)\w*\s+(?:in(?:to|side)?|deeper\s+into)\s+(?:her|him|them)\b",
        re.IGNORECASE,
    )
    _pen_stroke_re = re.compile(
        r"\b(?:shallow|slow|deep|steady|short)\s+(?:,?\s*(?:shallow|slow|deep|steady|short)\s+)*(?:strokes?|thrusts?)\b",
        re.IGNORECASE,
    )
    _pen_body_ctx_re = re.compile(
        r"\b(?:hips?|thighs?|stretch(?:es|ed|ing)?|opens?\s+around|opening\s+around|inside|slick\s+heat|warmth|wetness|entrance)\b",
        re.IGNORECASE,
    )
    _pen_excluded_tool_re = re.compile(r"\b(?:finger|fingers|fingering|hand|hands|palm|tongue|mouth|lips)\b", re.IGNORECASE)
    _has_pen_regex_act = bool(
        act_only
        and not _pen_excluded_tool_re.search(act_only)
        and (
            _pen_verb_target_re.search(act_only)
            or (_pen_stroke_re.search(act_only) and _pen_body_ctx_re.search(act_only))
        )
    )
    _has_pen_regex_clean = bool(
        not _pen_excluded_tool_re.search(act_only or clean_text)
        and (
            _pen_verb_target_re.search(clean_text)
            or (_pen_stroke_re.search(clean_text) and _pen_body_ctx_re.search(clean_text))
        )
    )
    act_is_penetrative_only = bool(
        act_only
        and (matches_boundary(act_only, PENETRATIVE_KEYWORDS) or _has_pen_regex_act)
        and not matches_boundary(act_only, ORAL_KEYWORDS)
        and not matches_boundary(act_only, MANUAL_KEYWORDS)
    )
    act_is_manual_only = bool(
        act_only
        and matches_boundary(act_only, MANUAL_KEYWORDS)
        and not matches_boundary(act_only, ORAL_KEYWORDS)
        and not matches_boundary(act_only, PENETRATIVE_EXCLUSIVE_VERBS)
    )

    act_lbl = clean_text

    if not is_foreplay_only:
        # 1.5. Check Self-Pleasure (player solo/exhibition, partner, or mutual)
        if (
            not act_is_penetrative_only
            and not act_is_manual_only
            and not (act_only and matches_boundary(act_only, ORAL_KEYWORDS))
            and matches_boundary(clean_text, SELF_PLEASURE_KEYWORDS)
        ):
            if matches_boundary(clean_text, SELF_PLEASURE_MUTUAL_INDICATORS):
                res["act_type"] = "self_pleasure_mutual"
                res["player_stimulated"] = True
                res["partner_stimulated"] = True
            elif matches_boundary(clean_text, SELF_PLEASURE_PARTNER_INDICATORS) and not (
                act_only and matches_boundary(act_only, SELF_PLEASURE_PLAYER_INDICATORS)
            ):
                res["act_type"] = "self_pleasure_partner"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            else:
                res["act_type"] = "self_pleasure_player"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
        # 2. Check Oral
        elif (
            not act_is_penetrative_only
            and not act_is_manual_only
            and matches_boundary(clean_text, ORAL_KEYWORDS)
            and (has_explicit_oral_trigger or not is_mouth_kiss)
        ):
            # Determine directionality: oral_give vs oral_receive vs oral_mutual
            # Prioritize explicit player action intent first before checking narrative prose
            _partner_mouth_on_player = bool(
                re.search(
                    r"\b(?:her|his|their)\s+(?:lips|mouth|tongue)\b.{0,30}\b(?:on|around|over|along|working)\s+(?:you|your)\b",
                    act_only,
                )
            )
            _player_mouth_on_partner = bool(
                act_only
                and re.search(
                    r"\byour\s+(?:lips|mouth|tongue)(?:\s+and\s+(?:lips|mouth|tongue))?\b",
                    act_only,
                )
                and re.search(
                    r"\b(?:her|him|them|teas\w*|lick\w*|suck\w*|tast\w*|fold\w*|clit\w*|slit|center|shaft|cock|pussy|thigh\w*|core)\b",
                    act_only,
                )
                and not _partner_mouth_on_player
                and not re.search(r"\byour\s+(?:lips|mouth|tongue)\b.{0,15}\baround\s+your\b", act_only)
            )
            if (
                "69" in act_lbl
                or "mutual" in act_lbl
                or "each other's mouth" in act_lbl
                or "each other with your mouths" in act_lbl
                or "match her oral rhythm" in act_lbl
                or "match his oral rhythm" in act_lbl
                or "maintaining your oral rhythm" in act_lbl
                or ("both yourself and" in act_lbl and "oral" in act_lbl)
            ):
                res["act_type"] = "oral_mutual"
                res["player_stimulated"] = True
                res["partner_stimulated"] = True
            elif (
                (act_only and matches_boundary(act_only, ORAL_GIVE_INDICATORS) and not matches_boundary(act_only, ORAL_RECEIVE_INDICATORS))
                or (_player_mouth_on_partner and not (act_only and matches_boundary(act_only, ORAL_RECEIVE_INDICATORS)))
            ):
                res["act_type"] = "oral_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            elif act_only and matches_boundary(act_only, ORAL_RECEIVE_INDICATORS) and not matches_boundary(act_only, ORAL_GIVE_INDICATORS):
                res["act_type"] = "oral_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
            elif matches_boundary(act_lbl, ORAL_GIVE_INDICATORS) and not matches_boundary(act_lbl, ORAL_RECEIVE_INDICATORS):
                res["act_type"] = "oral_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            elif matches_boundary(act_lbl, ORAL_RECEIVE_INDICATORS):
                res["act_type"] = "oral_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
            elif matches_boundary(act_lbl, ORAL_GIVE_INDICATORS):
                res["act_type"] = "oral_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            else:
                _ic_suggests_oral_give = (
                    any(
                        k in ic_low
                        for k in (
                            "oral_give", "oral give", "cunnilingus",
                            "between her thighs", "between his thighs", "between their thighs",
                        )
                    )
                    and not any(k in ic_low for k in ("oral_receive", "oral receive"))
                )
                _player_oral_cue = (
                    any(k in act_only for k in ("your tongue", "your lips", "your mouth"))
                    and not _partner_mouth_on_player
                )
                if (
                    f"on {partner_low}" in act_lbl
                    or f"taste {partner_low}" in act_lbl
                    or f"eat {partner_low}" in act_lbl
                    or f"eating {partner_low}" in act_lbl
                    or f"lick {partner_low}" in act_lbl
                    or f"licking {partner_low}" in act_lbl
                    or "her out" in act_lbl
                    or "him out" in act_lbl
                    or "them out" in act_lbl
                    or "into your mouth" in act_lbl
                    or _ic_suggests_oral_give
                    or _player_oral_cue
                ):
                    res["act_type"] = "oral_give"
                    res["player_stimulated"] = False
                    res["partner_stimulated"] = True
                else:
                    # Default oral fallback: if action was directed toward partner's mouth/lap
                    res["act_type"] = "oral_receive"
                    res["player_stimulated"] = True
                    res["partner_stimulated"] = False

        # 3. Check Manual (fingering / handjob)
        elif (
            not act_is_penetrative_only
            and matches_boundary(clean_text, MANUAL_KEYWORDS)
            and (act_is_manual_only or not matches_boundary(clean_text, PENETRATIVE_EXCLUSIVE_VERBS))
        ):
            if act_only and matches_boundary(act_only, MANUAL_RECEIVE_INDICATORS):
                res["act_type"] = "manual_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
            elif act_only and matches_boundary(act_only, MANUAL_GIVE_INDICATORS):
                res["act_type"] = "manual_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            elif matches_boundary(act_lbl, MANUAL_RECEIVE_INDICATORS) and not matches_boundary(act_lbl, MANUAL_GIVE_INDICATORS):
                res["act_type"] = "manual_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
            else:
                res["act_type"] = "manual_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True

        # 4. Check Penetrative Intercourse (Vaginal or Anal)
        elif matches_boundary(clean_text, PENETRATIVE_KEYWORDS) or _has_pen_regex_clean:
            has_vaginal_override = matches_boundary(clean_text, ("vagina", "pussy", "slit", "folds", "clit", "cunnilingus"))
            is_anal_penetrative = (
                matches_boundary(clean_text, ANAL_PENETRATIVE_KEYWORDS)
                or matches_boundary(clean_text, ("anal", "anally", "rear", "anus", "backdoor", "pegging", "peg"))
                or (not has_vaginal_override and ("anal give" in ic_low or "anal receive" in ic_low))
            )
            if is_anal_penetrative:
                if (
                    (act_only and matches_boundary(act_only, ANAL_RECEIVE_INDICATORS))
                    or matches_boundary(act_lbl, ANAL_RECEIVE_INDICATORS)
                    or ("anal receive" in ic_low and not matches_boundary(clean_text, ANAL_PENETRATIVE_KEYWORDS))
                ):
                    res["act_type"] = "anal_receive"
                else:
                    res["act_type"] = "anal_give"
            else:
                res["act_type"] = "penetrative"
            res["player_stimulated"] = True
            res["partner_stimulated"] = True

        # 4b. Ongoing Genital Act Continuity on Adapted Continuation Choices
        elif has_ongoing_genital_ic and has_active_continuation_cue:
            if "oral mutual" in ic_low or "mutual oral" in ic_low or "69" in ic_low:
                res["act_type"] = "oral_mutual"
                res["player_stimulated"] = True
                res["partner_stimulated"] = True
            elif "oral give" in ic_low:
                res["act_type"] = "oral_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            elif "oral receive" in ic_low:
                res["act_type"] = "oral_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
            elif "manual give" in ic_low:
                res["act_type"] = "manual_give"
                res["player_stimulated"] = False
                res["partner_stimulated"] = True
            elif "manual receive" in ic_low:
                res["act_type"] = "manual_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = False
            elif "anal receive" in ic_low:
                res["act_type"] = "anal_receive"
                res["player_stimulated"] = True
                res["partner_stimulated"] = True
            elif "anal give" in ic_low:
                res["act_type"] = "anal_give"
                res["player_stimulated"] = True
                res["partner_stimulated"] = True
            else:
                res["act_type"] = "penetrative"
                res["player_stimulated"] = True
                res["partner_stimulated"] = True

    # 5. Check Turn-Offs & Anal Preferences & Sensitive Spots bonus
    if partner_contact:
        appr = partner_contact.get("appearance", {}) if isinstance(partner_contact, dict) else {}
        if not isinstance(appr, dict):
            appr = {}
        is_anal_act = (
            res["act_type"] in ("anal_give", "anal_receive")
            or matches_boundary(clean_text, ANAL_DETECTION_KEYWORDS)
        )
        turn_offs_val = appr.get("turn_offs") or ""
        turn_offs_str = (
            ", ".join(str(x) for x in turn_offs_val).lower()
            if isinstance(turn_offs_val, (list, tuple))
            else str(turn_offs_val).lower()
        )
        from mechanics.intimacy.preferences import evaluate_turn_preferences, normalize_intimate_preferences
        u_prefs_cl = normalize_intimate_preferences(appr)
        has_dislikes = bool(
            u_prefs_cl.get("dislikes")
            or u_prefs_cl.get("custom_turn_offs")
            or (turn_offs_str and turn_offs_str not in ("none", "unknown", ""))
        )
        if has_dislikes:
            from mechanics.intimacy.logic import is_turn_off_triggered
            likes_val = appr.get("act_likes") or appr.get("desires_and_kinks") or ""
            likes_str = (
                ", ".join(str(x) for x in likes_val).lower()
                if isinstance(likes_val, (list, tuple))
                else str(likes_val).lower()
            )
            # Prioritize evaluating explicit player action choices over generated narrative prose for dislikes
            target_to_text = act_only if act_only else clean_text
            ev_cl = evaluate_turn_preferences(
                appr,
                action_text=target_to_text,
                act_type=res["act_type"],
            )
            _dis_ids_cl = list(ev_cl.get("matched_dislike_ids") or [])
            _beh_ids_cl = list(ev_cl.get("matched_behavioral_dislike_ids") or [])
            _canon_anal_dislikes = {
                x for x in (u_prefs_cl.get("dislikes") or [])
                if x in ("receiving_anal", "giving_anal")
            }
            if is_anal_act and not _canon_anal_dislikes and (
                "anal" in turn_offs_str
                or "backdoor" in turn_offs_str
            ):
                _anal_dir_id = "giving_anal" if res["act_type"] == "anal_receive" else "receiving_anal"
                if _anal_dir_id not in _dis_ids_cl:
                    _dis_ids_cl.append(_anal_dir_id)
            if _dis_ids_cl or _beh_ids_cl or ev_cl["custom_turn_off_hits"] or (turn_offs_str and is_turn_off_triggered(target_to_text, turn_offs_str, likes_str)):
                res["disliked_act_ids"] = _dis_ids_cl
                res["behavioral_dislike_ids"] = _beh_ids_cl
                # Streamlined non-hard-stop model: turn_off_triggered only flags behavioral turn-offs
                # and no longer blankets out partner_stimulated on passed checks.
                if _beh_ids_cl or ev_cl["custom_turn_off_hits"] or (turn_offs_str and is_turn_off_triggered(target_to_text, turn_offs_str, likes_str)):
                    res["turn_off_triggered"] = True

        if is_anal_act and not res.get("turn_off_triggered") and res["partner_stimulated"]:
            likes_val = appr.get("act_likes") or appr.get("desires_and_kinks") or ""
            likes_str = (
                ", ".join(str(x) for x in likes_val).lower()
                if isinstance(likes_val, (list, tuple))
                else str(likes_val).lower()
            )
            if "anal" in likes_str or "backdoor" in likes_str:
                res["sensitive_spot_matched"] = True
                res["matched_spot"] = "Anal Intimacy"

    if (res["partner_stimulated"] or res["act_type"] == "foreplay_nongenital") and partner_contact and not res.get("turn_off_triggered"):
        appr = partner_contact.get("appearance", {}) if isinstance(partner_contact, dict) else {}
        from mechanics.intimacy.logic import (
            match_desires_and_kinks,
            match_sensitive_spots,
        )
        target_spot_text = act_only if action_str else clean_text
        if not res["sensitive_spot_matched"]:
            matched_spots = match_sensitive_spots(target_spot_text, appr.get("sensitive_spots"))
            if matched_spots:
                res["sensitive_spot_matched"] = True
                res["matched_spot"] = matched_spots[0]
        m_desires, m_kinks = match_desires_and_kinks(
            target_spot_text,
            appr.get("desires_and_kinks") or appr.get("turn_ons"),
            appr.get("fetishes"),
        )
        res["matched_desires"] = m_desires
        res["matched_kinks"] = m_kinks

    return res
