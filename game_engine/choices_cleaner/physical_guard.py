"""Universal post-turn physical, clothing, and posture continuity guard for player choices.

Belongs here: dropping choices repeating already-completed weapon/garment/posture actions
and sanitizing obvious stale modifiers (e.g. 'gloved palm' -> 'bare palm') when gloves are removed.
Does not belong here: SQLite persistence (`db/`) or intimate excitement progression (`mechanics/intimacy/`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Mapping, Set

from mechanics.characters.physical_state import (
    STATE_NONE,
    STATE_REMOVED,
    extract_base_posture,
    find_player_actor_key,
    normalize_garment_state,
    normalize_holding_is_empty,
)

_STALE_GLOVE_MODIFIER_RE = re.compile(
    r"\b(gloved)\s+(palms?|hands?|fingers?|thumbs?|knuckles?|grip)\b",
    re.IGNORECASE,
)

_STOW_WEAPON_CHOICE_RE = re.compile(
    r"\b(?:set\s+(?:the|your|my)?\s*[a-z\- ]{0,25}\s*(?:pistol|gun|revolver|handgun|rifle|shotgun|sidearm|firearm|sword|blade|dagger|knife|katana|weapon)\s*(?:aside|down)|"
    r"(?:put|lay)\s+(?:the|your|my)?\s*[a-z\- ]{0,25}\s*(?:pistol|gun|revolver|handgun|rifle|shotgun|sidearm|firearm|sword|blade|dagger|knife|katana|weapon)\s*(?:aside|down|away)|"
    r"(?:holster|sheathe|stow)\s+(?:the|your|my)?\s*[a-z\- ]{0,25}\s*(?:pistol|gun|revolver|handgun|rifle|shotgun|sidearm|firearm|sword|blade|dagger|knife|katana|weapon))\b",
    re.IGNORECASE,
)

_REMOVE_VERB_RE = r"(?:peel\s+off|take\s+off|pull\s+off|slip\s+off|slip\s+out\s+of|kick\s+off|strip\s+off|remove|shed|discard|work\s+(?:the|your|my)?\s*[a-z\- ]{0,20}\s*(?:off|loose))"

_REMOVE_SLOT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("gloves", re.compile(rf"\b{_REMOVE_VERB_RE}\b[^.!?]{{0,30}}\b(?:gloves?|gauntlets?|mitts?|mittens?)\b", re.IGNORECASE)),
    ("footwear", re.compile(rf"\b{_REMOVE_VERB_RE}\b[^.!?]{{0,30}}\b(?:boots?|shoes?|sneakers?|heels?|sandals?|socks?|stockings?|slippers?)\b", re.IGNORECASE)),
    ("head", re.compile(rf"\b{_REMOVE_VERB_RE}\b[^.!?]{{0,30}}\b(?:helmets?|hats?|caps?|hoods?|helm|beanie|beret|circlet)\b", re.IGNORECASE)),
    ("face", re.compile(rf"\b{_REMOVE_VERB_RE}\b[^.!?]{{0,30}}\b(?:masks?|visors?|goggles?|respirator|glasses|spectacles|blindfold)\b", re.IGNORECASE)),
    ("outerwear", re.compile(rf"\b{_REMOVE_VERB_RE}\b[^.!?]{{0,30}}\b(?:coats?|jackets?|cloaks?|overcoats?|blazers?|hoodies?|cardigans?|robes?|haori|cape)\b", re.IGNORECASE)),
    ("top", re.compile(rf"\b{_REMOVE_VERB_RE}\s+(?:your|my)\s+(?:[a-z\- ]{{0,18}}\s)?(?:shirts?|blouses?|tops?|tunics?|yukatas?|kimonos?|dress)\b", re.IGNORECASE)),
    ("bottom", re.compile(rf"\b{_REMOVE_VERB_RE}\s+(?:your|my)\s+(?:[a-z\- ]{{0,18}}\s)?(?:pants|trousers|slacks|skirts?|shorts|jeans|leggings|bottoms)\b", re.IGNORECASE)),
    ("under_top", re.compile(rf"\b(?:unhook|unclasp|{_REMOVE_VERB_RE})\s+(?:your|my)\s+(?:[a-z\- ]{{0,18}}\s)?(?:bra|bralette|bustier|corset)\b", re.IGNORECASE)),
    ("under_bottom", re.compile(rf"\b(?:{_REMOVE_VERB_RE}|slide\s+down|pull\s+down)\s+(?:your|my)\s+(?:[a-z\- ]{{0,18}}\s)?(?:panties|underwear|briefs|boxers|thong)\b", re.IGNORECASE)),
)

_PARTNER_PRONOUN_RE = re.compile(r"\b(?:her|his|their)\s+(?:[a-z\- ]{0,18}\s)?(?:gloves?|boots?|shoes?|coat|jacket|shirt|blouse|top|dress|skirt|pants|trousers|bra|panties|underwear|briefs|boxers)\b", re.IGNORECASE)
_SELF_PRONOUN_RE = re.compile(r"\b(?:your|my|the)\s+(?:[a-z\- ]{0,18}\s)?(?:gloves?|gauntlets?|boots?|shoes?|helmet|hat|cap|hood|mask|visor|glasses|coat|jacket|cloak)\b", re.IGNORECASE)

_REDUNDANT_STAND_RE = re.compile(
    r"^\s*(?:stand\s+(?:back\s+)?up|get\s+(?:back\s+)?up|rise\s+to\s+your\s+feet|get\s+to\s+your\s+feet|climb\s+to\s+your\s+feet)\b",
    re.IGNORECASE,
)
_REDUNDANT_SIT_RE = re.compile(
    r"^\s*(?:sit\s+(?:back\s+)?down|take\s+a\s+seat)\b",
    re.IGNORECASE,
)
_REDUNDANT_KNEEL_RE = re.compile(
    r"^\s*(?:kneel(?:\s+down)?|drop\s+to\s+your\s+knees|get\s+on\s+your\s+knees)\b",
    re.IGNORECASE,
)


def _replace_gloved_match(match: re.Match[str]) -> str:
    adj = match.group(1)
    noun = match.group(2)
    repl = "Bare" if adj[0].isupper() else "bare"
    return f"{repl} {noun}"


def _extract_removed_slots(actor: Mapping[str, Any]) -> Set[str]:
    removed: Set[str] = set()
    cloth = actor.get("clothing") if isinstance(actor.get("clothing"), Mapping) else {}
    for slot, val in cloth.items():
        if val is None:
            continue
        if isinstance(val, Mapping):
            st_raw = str(val.get("state") or "")
        else:
            st_raw = str(val)
        if normalize_garment_state(st_raw) in (STATE_REMOVED, STATE_NONE):
            removed.add(str(slot).strip().lower())
    posture = str(actor.get("posture") or "")
    if re.search(r"\b(?:bare\s+hands?|free\s+of\s+gloves?)\b", posture, re.IGNORECASE):
        removed.add("gloves")
    return removed


def _is_redundant_or_contradictory_choice(
    label: str,
    *,
    holding_empty: bool,
    removed_slots: Set[str],
    base_posture: str,
) -> bool:
    if not label:
        return False
    if holding_empty and _STOW_WEAPON_CHOICE_RE.search(label):
        return True
    has_partner_obj = bool(_PARTNER_PRONOUN_RE.search(label)) and not bool(_SELF_PRONOUN_RE.search(label))
    if not has_partner_obj:
        for slot, pat in _REMOVE_SLOT_PATTERNS:
            if slot in removed_slots and pat.search(label):
                return True
    low = label.lower()
    moving_to_prop = any(k in low for k in ("walk to", "head to", "move to", "step over to", "cross to", "across the", "beside the"))
    if not moving_to_prop:
        if base_posture == "standing" and _REDUNDANT_STAND_RE.search(label):
            return True
        if base_posture == "seated" and _REDUNDANT_SIT_RE.search(label):
            return True
        if base_posture == "kneeling" and _REDUNDANT_KNEEL_RE.search(label):
            return True
    return False


def filter_and_sanitize_physical_choices(
    choices: list[Any],
    phys_state: Mapping[str, Any] | None,
    *,
    party: list | None = None,
    session_id: int = 0,
) -> list[Any]:
    """Drop physically contradictory/redundant choices and rewrite stale glove modifiers."""
    if not choices or not isinstance(choices, list) or not isinstance(phys_state, Mapping):
        return choices
    actors = phys_state.get("actors")
    if not isinstance(actors, Mapping) or not actors:
        return choices
    p_key = find_player_actor_key(dict(actors), party=party, session_id=session_id)
    if not p_key or not isinstance(actors.get(p_key), Mapping):
        return choices
    player_act = actors[p_key]
    holding_empty = normalize_holding_is_empty(player_act.get("holding"))
    removed_slots = _extract_removed_slots(player_act)
    base_posture = extract_base_posture(player_act.get("posture"))
    gloves_removed = "gloves" in removed_slots

    kept: list[Any] = []
    dropped_substantive: list[Any] = []
    substantive_kept = 0
    for c in choices:
        if not isinstance(c, dict):
            kept.append(c)
            continue
        is_exit = bool(
            c.get("ends_dialogue")
            or str(c.get("intent") or "").strip().lower() == "dialogue_exit"
            or c.get("quest_resolution_action")
            or c.get("_python_verified_quest")
        )
        raw_lbl = str(c.get("label") or c.get("text") or "")
        if is_exit:
            if gloves_removed and _STALE_GLOVE_MODIFIER_RE.search(raw_lbl):
                c_up = dict(c)
                c_up["label"] = _STALE_GLOVE_MODIFIER_RE.sub(_replace_gloved_match, raw_lbl)
                kept.append(c_up)
            else:
                kept.append(c)
            continue

        new_lbl = (
            _STALE_GLOVE_MODIFIER_RE.sub(_replace_gloved_match, raw_lbl)
            if gloves_removed and _STALE_GLOVE_MODIFIER_RE.search(raw_lbl)
            else raw_lbl
        )
        c_copy: Dict[str, Any] = dict(c) if new_lbl != raw_lbl else c
        if new_lbl != raw_lbl:
            c_copy["label"] = new_lbl
            if "text" in c_copy:
                c_copy["text"] = _STALE_GLOVE_MODIFIER_RE.sub(_replace_gloved_match, str(c_copy["text"]))

        if _is_redundant_or_contradictory_choice(
            new_lbl,
            holding_empty=holding_empty,
            removed_slots=removed_slots,
            base_posture=base_posture,
        ):
            dropped_substantive.append(c_copy)
            continue
        kept.append(c_copy)
        substantive_kept += 1

    # Never leave the player with zero substantive choices if originals existed
    if substantive_kept == 0 and dropped_substantive:
        return kept + dropped_substantive[:1]
    return kept
