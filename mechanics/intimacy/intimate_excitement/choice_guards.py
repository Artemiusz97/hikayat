"""Intimate choice label predicates, contradiction guards, and state-based act inference.

Belongs here: intimate choice/exit keyword catalogs, action label detection, contradiction checks, and state inference.
Does not belong here: choice blueprint template generation (`blueprints.py`) or excitement step mutation (`engine.py`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .classifier import classify_intimate_act
from .constants import matches_boundary, sanitize_scunthorpe_text


INTIMATE_CHOICE_KEYWORDS = (
    # Penetrative & Rhythm
    "rhythm", "pace", "climax", "orgasm", "release", "thrust", "thrusts", "thrusting",
    "finish", "deeper", "hips", "pelvis", "ride", "riding", "straddle", "edge",
    "inside", "enter", "penetrate", "sheath", "hilt", "breed",
    # Oral Intimacy
    "lick", "licking", "tongue", "suck", "sucking", "suction", "taste", "tasting",
    "eat", "eating", "mouth", "lips", "lap", "kneel", "knees", "cunnilingus",
    "fellatio", "blowjob", "throat", "swallow", "crown",
    # Manual Intimacy
    "stroke", "stroking", "finger", "fingers", "fingering", "hand", "hands",
    "palm", "rub", "rubbing", "pump", "pumping", "circle", "circling", "handjob",
    "touch", "touching",
    # Anal Intimacy
    "rear", "anus", "anal", "anally", "backdoor", "rim", "rimming", "peg", "pegging",
    # Foreplay, Anatomy & Sensual Actions
    "praise", "dirty talk", "whisper", "caress", "caressing", "fondle", "fondling",
    "massage", "massaging", "squeeze", "cup", "tease", "teasing", "kiss", "kissing",
    "embrace", "hold", "pull close", "draw close", "undress", "strip", "clit",
    "core", "folds", "entrance", "shaft", "length", "cock", "pussy", "slit",
    "groin", "thighs", "legs", "breasts", "boobs", "chest", "nipples", "neck",
    "nape", "collarbone", "ear", "ears", "spine", "back", "shoulder", "shoulders",
    "waist", "stomach", "belly", "tail", "fur", "skin", "body", "pleasure",
    "please", "arousal", "intimate", "position", "shift", "guide", "continue"
)

# Narrow, unambiguous intimate vocabulary for classifying an action label as intimate
# OUTSIDE an active encounter (e.g. social/non-combat HP-damage gating). The broad
# INTIMATE_CHOICE_KEYWORDS list above contains generic words ("chest", "hand", "back",
# "hold", "enter", "edge", "eat", "ear") that, when substring-matched, misclassify
# physical/combat actions like "Disarm the chest trap" or "Search the room" as social.
UNAMBIGUOUS_INTIMATE_LABEL_KEYWORDS = (
    "kiss", "kisses", "kissing", "caress", "caresses", "caressing", "fondle", "fondling",
    "cuddle", "cuddling", "embrace", "embracing", "undress", "undressing", "make love",
    "making love", "seduce", "seducing", "foreplay", "climax", "orgasm",
    "cunnilingus", "fellatio", "blowjob", "handjob", "fingering", "rimming", "pegging",
    "clit", "pussy", "cock", "nipples", "breasts", "boobs", "groin", "anal", "anally",
    "intimate", "intimately", "arousal", "dirty talk", "pull close", "draw close",
    "hold her close", "hold him close", "hold them close",
    "fuck", "fucking", "fucked", "aftershocks", "aftercare", "thrusting",
    "straddle", "straddling", "mating press", "cowgirl", "missionary", "breed", "breeding", "creampie",
)


def is_intimate_action_label(label: str) -> bool:
    """Boundary-matched, Scunthorpe-sanitized check for unambiguously intimate action labels."""
    if not label:
        return False
    return matches_boundary(sanitize_scunthorpe_text(str(label).lower()), UNAMBIGUOUS_INTIMATE_LABEL_KEYWORDS)

INTIMATE_EXIT_KEYWORDS = (
    "slow your rhythm, gently withdraw",
    "gently withdraw, and hold",
    "ease back gently, pause",
    "pause to catch your breath",
    "step back gently, excuse yourself",
    "catch your breath with",
    "rest together in aftercare",
    "hold close in aftercare",
)


def _clean_spot_phrase(sensitive_spots: Any, is_kneeling: bool = False) -> str:
    """Extracts a clean, natural body-part phrase from sensitive_spots for choice blueprints."""
    spots_list: List[str] = []
    if isinstance(sensitive_spots, str):
        spots_list = [s.strip() for s in sensitive_spots.split(",") if s.strip()]
    elif isinstance(sensitive_spots, (list, tuple)):
        spots_list = [str(s).strip() for s in sensitive_spots if str(s).strip()]

    cleaned_spots: List[str] = []
    for s in spots_list:
        s_clean = re.sub(r"\([^)]*\)", "", s).strip().lower()
        if s_clean:
            cleaned_spots.append(s_clean)

    if cleaned_spots:
        if is_kneeling:
            for cs in cleaned_spots:
                if any(k in cs for k in ("thigh", "hip", "tail", "spine", "back", "waist", "leg", "flank")):
                    return cs
        return cleaned_spots[0]

    return "hips and thighs" if is_kneeling else "neck and shoulders"


def has_state_contradiction_in_choice(
    label: str,
    last_act: str = "",
    partner_climaxed: bool = False,
    player_meter: int = 0,
    partner_meter: int = 0,
    player_posture: str = "",
    player_spent: bool = False,
    partner_climaxes: Optional[Dict[str, bool]] = None,
    player_climaxed: bool = False,
) -> bool:
    """
    Returns True if a choice label contradicts the current intimate act, climax state,
    excitement meter threshold, physical posture, or male refractory state.
    Supports per-partner climax evaluation when partner_climaxes map is provided.
    Strictly gates aftercare choices behind player climax.
    """
    lbl = str(label or "").lower()
    if not lbl:
        return False

    act_norm = str(last_act or "").lower()
    is_penetrative_act = act_norm in ("penetrative", "anal_give", "anal_receive") and not player_spent
    is_transition_to_pen = (
        any(
            k in lbl for k in (
                "rise from your knees", "guide her onto", "guide him onto", "position yourself to",
                "transition to", "move to enter", "line yourself up", "straddle and lower"
            )
        )
        and not player_spent
    )

    # 0. Contradiction: Male player is physically spent / in refractory cooldown but choice assumes penetrative intercourse
    if player_spent:
        if re.search(
            r"\b(?:"
            r"thrust(?:ing|s)?|"
            r"drive\s+deeper|"
            r"keep\s+thrusting|"
            r"maintain\s+(?:a\s+)?(?:steady,?\s+)?(?:deep\s+)?rhythm|"
            r"slow\s+your\s+rhythm,?\s+gently\s+withdraw|"
            r"gently\s+withdraw|"
            r"bury\s+yourself\s+deeper|"
            r"hilt\s+inside|"
            r"finish\s+inside|"
            r"spill\s+(?:deep\s+)?inside|"
            r"penetrat(?:e|ing|ion)|"
            r"(?:lift|pull|guide|heave)\s+(?:.*?\s+)?onto\s+(?:your\s+)?lap|"
            r"take\s+(?:.*?\s+)?from\s+behind|"
            r"another\s+round|"
            r"resume\s+(?:intercourse|lovemaking)|"
            r"straddle\s+and\s+lower|"
            r"move\s+to\s+enter|"
            r"enter\s+(?:her|him|them)"
            r")\b",
            lbl,
            re.IGNORECASE,
        ):
            return True

    # 0b. Contradiction: Both player and partner have climaxed / all satisfied, but choice attempts to escalate intimacy or start another round
    player_finished = bool(player_climaxed or player_spent or player_meter >= 100)
    all_partners_finished = bool(
        partner_climaxed
        or (partner_climaxes and isinstance(partner_climaxes, dict) and len(partner_climaxes) > 0 and all(partner_climaxes.values()))
    )
    if player_finished and all_partners_finished:
        if any(
            p in lbl for p in (
                "thrust", "deeper", "penetrate", "enter", "finger", "fingers",
                "tongue", "fellatio", "cunnilingus", "undress", "strip",
                "another round", "resume", "straddle", "pump"
            )
        ):
            return True

    # 1. Contradiction: Assumes ongoing penetration when currently in oral, manual, or foreplay
    if not is_penetrative_act and not is_transition_to_pen:
        if any(
            p in lbl for p in (
                "maintain a steady, deep rhythm",
                "drive deeper",
                "thrust deeper",
                "gently withdraw",
                "slow your rhythm, gently withdraw",
                "bury yourself deeper",
                "hilt inside",
            )
        ):
            return True

    # 2. Contradiction: Assumes partner has already climaxed ("through her tremors / aftershocks") when she hasn't
    # or assumes aftercare before the player character has reached climax
    is_aftercare_claim = any(
        p in lbl for p in ("aftercare", "post-coital", "post-climax")
    )
    player_finished = bool(player_climaxed or player_spent or player_meter >= 100)
    if is_aftercare_claim and not player_finished:
        return True

    is_climax_aftershock_claim = any(
        p in lbl for p in (
            "through her tremors",
            "through his tremors",
            "through her aftershocks",
            "through his aftershocks",
            "through her climax",
            "through his climax",
            "through their tremors",
            "through their aftershocks",
        )
    )
    if is_climax_aftershock_claim:
        if partner_climaxes and isinstance(partner_climaxes, dict):
            # When multiple partners are named, determine which partner is experiencing the aftershocks/recovery
            specific_aftermath_p = None
            for p_name in partner_climaxes:
                p_first = p_name.lower().split()[0]
                p_esc = rf"(?:{re.escape(p_name.lower())}|{re.escape(p_first)})" if len(p_first) >= 3 else re.escape(p_name.lower())
                if (
                    re.search(rf"\b(?:as|while)\s+{p_esc}\s+(?:recovers|rests|trembles|breathes)\b", lbl)
                    or re.search(rf"\b{p_esc}'?s?\s+(?:aftershocks|tremors|climax|aftermath)\b", lbl)
                    or re.search(rf"\b(?:with|hold|guide)\s+{p_esc}\s+through\b", lbl)
                    or re.search(rf"\bthrough\s+{p_esc}'?s?\b", lbl)
                ):
                    specific_aftermath_p = p_name
                    break

            if specific_aftermath_p:
                if not partner_climaxes.get(specific_aftermath_p, False):
                    return True
            else:
                mentioned_partners = [
                    p_name for p_name in partner_climaxes
                    if (p_name.lower() in lbl) or (len(p_name.lower().split()[0]) >= 3 and p_name.lower().split()[0] in lbl)
                ]
                if mentioned_partners:
                    if not any(partner_climaxes.get(p, False) for p in mentioned_partners):
                        return True
                elif not partner_climaxed:
                    return True
        elif not partner_climaxed:
            return True

    # 3. Contradiction: Assumes immediate mutual climax when both meters are still low (< 65%)
    if max(player_meter, partner_meter) < 65 and not partner_climaxed:
        if any(
            p in lbl for p in (
                "push over the edge together",
                "reach climax together",
                "climax together with",
                "finish inside",
                "spill deep inside",
            )
        ):
            return True

    # 4. Contradiction: Whispering into ear while kneeling between thighs without rising
    is_kneeling = "kneel" in str(player_posture or "").lower() or act_norm == "oral_give"
    if is_kneeling and not any(k in lbl for k in ("rise", "stand", "pull yourself up", "kiss up")):
        if "into " in lbl and "ear" in lbl and "quicken your pace" in lbl:
            return True

    # 5. Contradiction: Splices quest, bounty, clue, or document investigation props into an active intimate encounter
    if any(
        p in lbl for p in (
            "study the handwriting",
            "doctored script",
            "water-stained paper",
            "wedged by the bench",
            "examine the clue",
            "inspect the clue",
            "inspect the evidence",
            "examine the evidence",
            "search for clues",
            "check the ledger",
            "inspect the ledger",
            "read the document",
            "study the document",
            "investigate the ",
            "bounty target",
            "caseboard",
        )
    ) or bool(
        re.search(
            r"\b(?:pull\s+out|reach\s+for|smooth|examine|inspect|study|read|analyze|decipher)\b.*\b(?:paper|script|page|ledger|document|clue|evidence|handwriting|note|scroll|dossier|manifest|logbook)\b",
            lbl,
        )
    ):
        return True

    return False


def infer_last_act_from_state(phys_state: Optional[Dict[str, Any]], action_str: str = "") -> str:
    """
    Infers the current intimate act from `action_str` (if transitioning acts this turn),
    `phys_state['excitement']['last_act']` (when the encounter is active), or falls back
    to inspecting `intimate_contact` and actor postures.
    """
    if not isinstance(phys_state, dict):
        if action_str:
            cls_act = classify_intimate_act(action_str).get("act_type", "none")
            if cls_act not in ("", "none"):
                return cls_act
        return "foreplay_nongenital"

    ic_only = str(phys_state.get("intimate_contact") or "").lower()
    if action_str:
        cand_partners: List[str] = []
        exc_d = phys_state.get("excitement")
        if isinstance(exc_d, dict):
            for cp in (exc_d.get("current_partners") or []):
                if cp and str(cp).strip() not in cand_partners:
                    cand_partners.append(str(cp).strip())
            for ak in (exc_d.get("actors") or {}):
                if ak and str(ak).strip() not in cand_partners:
                    cand_partners.append(str(ak).strip())
        for ak in (phys_state.get("actors") or {}):
            if ak and str(ak).strip() not in cand_partners:
                cand_partners.append(str(ak).strip())
        if " with " in ic_only:
            rec_p = str(phys_state.get("intimate_contact") or "").split(" with ", 1)[1].split("(")[0].strip()
            for chunk in rec_p.split(","):
                for sp in chunk.split(" and "):
                    if sp.strip() and sp.strip().lower() != "partner" and sp.strip() not in cand_partners:
                        cand_partners.append(sp.strip())
        for p_cand in (cand_partners or ["Partner"]):
            cls_act = classify_intimate_act(action_str, intimate_contact_str=ic_only, partner_name=p_cand).get("act_type", "none")
            if cls_act not in ("", "none", "foreplay_nongenital"):
                return cls_act

    if any(k in ic_only for k in ("kissing", "cuddling", "aftercare", "holding hands")) and not any(
        k in ic_only for k in ("oral", "manual", "anal", "intercourse", "intimate encounter")
    ):
        return "foreplay_nongenital"

    exc_st = phys_state.get("excitement")
    explicit_act = ""
    if isinstance(exc_st, dict) and exc_st.get("active", True) is not False:
        explicit_act = str(exc_st.get("last_act") or "").strip().lower()
        if explicit_act and explicit_act not in ("none", "foreplay_nongenital"):
            return explicit_act

    parts = [ic_only]
    actors = phys_state.get("actors")
    if isinstance(actors, dict):
        for a_data in actors.values():
            if isinstance(a_data, dict):
                parts.append(str(a_data.get("posture") or "").lower())
    combined = " ".join(parts)

    if "oral mutual" in combined or "69" in combined:
        return "oral_mutual"
    if any(k in combined for k in ("oral give", "cunnilingus", "between her thighs", "between his thighs", "between their thighs", "kneeling between")):
        return "oral_give"
    if any(k in combined for k in ("oral receive", "fellatio", "blowjob")):
        return "oral_receive"
    if any(k in combined for k in ("manual give", "fingering")):
        return "manual_give"
    if any(k in combined for k in ("manual receive", "handjob")):
        return "manual_receive"
    if "anal give" in combined:
        return "anal_give"
    if "anal receive" in combined:
        return "anal_receive"
    if any(
        k in combined
        for k in (
            "intercourse",
            "penetrative",
            "penetration",
            "inside ",
            "maintaining rhythm",
            "straddling",
            "riding",
            "missionary",
            "doggy",
            "mating press",
            "cowgirl",
            "thrusting",
        )
    ):
        return "penetrative"
    return explicit_act if explicit_act and explicit_act != "none" else "foreplay_nongenital"
