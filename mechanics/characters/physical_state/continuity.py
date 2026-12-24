"""Cross-mode physical continuity helpers for player aliases, posture shifts, gear/garments, and prose fallbacks.

Belongs here: deterministic posture/holding/accessory action parsing, Desire Room smart accessory filter,
same-building checks, holding/posture normalization, and conservative 2nd-person prose safety nets.
Does not belong here: SQLite persistence (`garments_db.py`) or LLM prompt formatting (`prompt_builder.py`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Mapping, Optional, Set, Tuple

import db
from .defaults import (
    SLOT_FACE,
    SLOT_FOOTWEAR,
    SLOT_GLOVES,
    SLOT_HEAD,
    SLOT_OUTERWEAR,
    STATE_NONE,
    STATE_REMOVED,
    STATE_WORN,
)
from .garments_db import (
    _match_actor_key,
    find_player_actor_key,
    normalize_garment_state,
)

PLAYER_ALIAS_TOKENS: frozenset[str] = frozenset(
    {"player", "you", "user", "protagonist", "pc", "me"}
)

ACCESSORY_AND_OUTERWEAR_SLOTS: tuple[str, ...] = (
    SLOT_GLOVES,
    SLOT_HEAD,
    SLOT_FACE,
    SLOT_OUTERWEAR,
    SLOT_FOOTWEAR,
)

EMPTY_HOLDING_VALUES: frozenset[str] = frozenset(
    {
        "",
        "none",
        "empty",
        "empty hands",
        "dropped / empty hands",
        "hands free",
        "unarmed",
        "nothing",
    }
)

GENERIC_STANDING_POSTURES: frozenset[str] = frozenset(
    {
        "",
        "standing",
        "standing alert",
        "standing nearby",
        "standing / arriving in new area",
        "standing alert with party",
    }
)

_QUOTED_SPEECH_RE = re.compile(r'"[^"]*"|\u201c[^\u201d]*\u201d')
_NEGATED_VERB_PREFIX_RE = re.compile(
    r"\b(?:don'?t|do\s+not|never|without|refuse\s+to|won'?t|can'?t|cannot|not\s+to|avoid|instead\s+of)\s+",
    re.IGNORECASE,
)
_CONDITIONAL_RE = re.compile(
    r"\b(?:if\s+you|whether\s+to|could\s+you|should\s+you|want\s+to|might\s+want|ready\s+to)\b",
    re.IGNORECASE,
)

# 5-locale posture-shift regexes (en, pl, ms, de, zh)
_POSTURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "standing",
        re.compile(
            r"\b(?:stand\s+(?:back\s+)?up|get\s+(?:back\s+)?up|rise\s+to\s+(?:your|my|his|her|their)\s+feet|"
            r"get\s+to\s+(?:your|my|his|her|their)\s+feet|climb\s+to\s+(?:your|my|his|her|their)\s+feet|"
            r"push\s+(?:yourself|myself)\s+up|step\s+upright|wsta\u0144|wstaj\u0119|wstaje|"
            r"berdiri|bangun|aufstehen|steh\s+auf|stehe\s+auf)\b|"
            r"(?:\u7ad9\u8d77\u6765|\u8d77\u8eab|\u7ad9\u8d77\u8eab)",
            re.IGNORECASE,
        ),
    ),
    (
        "crouching",
        re.compile(
            r"\b(?:crouch(?:\s+down|\s+low)?|duck\s+(?:behind|down|low)|drop\s+into\s+cover|"
            r"take\s+cover|hunker\s+down|kucnij|kucam|mencangkung|tunduk|"
            r"in\s+die\s+hocke|ducken|ducke\s+mich)\b|"
            r"(?:\u8e72\u4e0b|\u8eb2\u5230)",
            re.IGNORECASE,
        ),
    ),
    (
        "kneeling",
        re.compile(
            r"\b(?:kneel(?:\s+down)?|drop\s+to\s+(?:your|my)\s+knees|get\s+on\s+(?:your|my)\s+knees|"
            r"ukl\u0119knij|kl\u0119kam|melutut|berlutut|knien|knie\s+nieder)\b|"
            r"(?:\u8dea\u4e0b)",
            re.IGNORECASE,
        ),
    ),
    (
        "seated",
        re.compile(
            r"\b(?:sit\s+(?:back\s+)?down|take\s+a\s+seat|settle\s+into\s+the\s+(?:chair|booth|seat|sofa|couch)|"
            r"perch\s+on|usi\u0105d\u017a|siadam|duduk|hinsetzen|setz\s+dich|setze\s+mich)\b|"
            r"(?:\u5750\u4e0b)",
            re.IGNORECASE,
        ),
    ),
    (
        "lying",
        re.compile(
            r"\b(?:lie\s+(?:back\s+)?down|lay\s+(?:back\s+)?down|stretch\s+out\s+on|"
            r"po\u0142\u00f3\u017c\s+si\u0119|baring|hinlegen|lege\s+mich\s+hin)\b|"
            r"(?:\u8eba\u4e0b)",
            re.IGNORECASE,
        ),
    ),
    (
        "leaning",
        re.compile(
            r"\b(?:lean\s+against|opieraj\s+si\u0119|oprzyj\s+si\u0119|bersandar|anlehnen)\b|"
            r"(?:\u9760\u5728)",
            re.IGNORECASE,
        ),
    ),
)

_SLOT_KEYWORDS: dict[str, tuple[str, ...]] = {
    SLOT_GLOVES: ("gloves", "glove", "gauntlets", "gauntlet", "mitts", "mittens"),
    SLOT_HEAD: ("helmet", "hat", "cap", "hood", "helm", "beanie", "beret", "circlet", "headgear"),
    SLOT_FACE: ("mask", "visor", "goggles", "respirator", "glasses", "spectacles", "blindfold", "eyewear"),
    SLOT_FOOTWEAR: ("boots", "boot", "shoes", "shoe", "sneakers", "heels", "sandals", "socks", "stockings", "slippers"),
    SLOT_OUTERWEAR: ("coat", "jacket", "cloak", "overcoat", "blazer", "hoodie", "cardigan", "robe", "haori", "cape", "sweater", "vest", "armor"),
}

_WEAPON_NOUNS: tuple[str, ...] = (
    "pistol", "gun", "revolver", "handgun", "rifle", "shotgun", "firearm", "sidearm",
    "sword", "blade", "dagger", "knife", "rapier", "katana", "sabre", "saber",
    "spear", "halberd", "axe", "mace", "hammer", "staff", "wand", "bow", "crossbow", "weapon",
)

_REMOVE_VERBS_RE = re.compile(
    r"\b(?:take\s+off|remove|peel\s+off|slip\s+off|slip\s+out\s+of|pull\s+off|kick\s+off|"
    r"work\s+(?:the|your|my|his|her)?\s*[a-z\- ]{0,24}\s*(?:loose|off)|"
    r"shed|unfasten|strip\s+off|discard|set\s+aside|drop|lower)\b",
    re.IGNORECASE,
)
_DON_VERBS_RE = re.compile(
    r"\b(?:put\s+(?:back\s+)?on|pull\s+(?:back\s+)?on|slip\s+(?:back\s+)?on|"
    r"put\s+(?:the|your|my)?\s*[a-z\- ]{0,24}\s*back\s+on|"
    r"slip\s+(?:the|your|my)?\s*[a-z\- ]{0,24}\s*back\s+on|"
    r"pull\s+up|don|wear|equip|fasten\s+back|lace\s+up)\b",
    re.IGNORECASE,
)
_STOW_VERBS_RE = re.compile(
    r"\b(?:set\s+(?:the|your|my)?\s*[a-z\- ]{0,30}\s*(?:aside|down)|"
    r"put\s+(?:the|your|my)?\s*[a-z\- ]{0,30}\s*(?:down|away|aside)|"
    r"lay\s+(?:the|your|my)?\s*[a-z\- ]{0,30}\s*(?:aside|down)|"
    r"holster|sheathe|stow|unequip|lower|drop)\b",
    re.IGNORECASE,
)
_DRAW_VERBS_RE = re.compile(
    r"\b(?:draw|unholster|unsheathe|pull\s+out|aim|ready|brandish|raise|level|cock|grip)\b",
    re.IGNORECASE,
)

_COSMETIC_EYEWEAR_KEYWORDS: tuple[str, ...] = (
    "glasses", "spectacles", "reading glasses", "monocle", "frames", "eyewear",
)
_TACTICAL_FACE_KEYWORDS: tuple[str, ...] = (
    "mask", "visor", "respirator", "goggles", "bandana", "gas mask", "helm", "veil", "blindfold",
)
_HAIR_ACCESSORY_KEYWORDS: tuple[str, ...] = (
    "ribbon", "hairpin", "bow", "clip", "barrette", "scrunchie", "hairband",
    "headband", "flower", "tiara", "ornament", "comb", "kanzashi", "hair tie",
)
_TACTICAL_HEAD_KEYWORDS: tuple[str, ...] = (
    "helmet", "hat", "cap", "hood", "helm", "beanie", "beret", "visor", "hard hat", "crown", "headgear",
)


def _strip_quotes(text: str) -> str:
    return _QUOTED_SPEECH_RE.sub(" ", str(text or ""))


def _is_negated_match(text: str, start_idx: int) -> bool:
    prefix = text[max(0, start_idx - 22) : start_idx]
    return bool(_NEGATED_VERB_PREFIX_RE.search(prefix))


def normalize_holding_is_empty(holding: Any) -> bool:
    """Return True when a `holding` field represents empty/unarmed hands."""
    low = str(holding or "").strip().lower()
    if low in EMPTY_HOLDING_VALUES:
        return True
    if low.startswith("dropped") or "empty hand" in low:
        return True
    return False


def extract_base_posture(posture: Any) -> str:
    """Map free-text actor posture strings into a normalized base posture token."""
    low = str(posture or "").strip().lower()
    if not low:
        return "standing"
    if any(k in low for k in ("deceased", "dead", "motionless")):
        return "dead"
    if any(k in low for k in ("downed", "unconscious", "incapacitated")):
        return "downed"
    if any(k in low for k in ("kneel", "on knees", "on your knees")):
        return "kneeling"
    if any(k in low for k in ("crouch", "duck", "hunker", "in cover", "behind cover")):
        return "crouching"
    if any(k in low for k in ("sit", "seated", "perch")):
        return "seated"
    if any(k in low for k in ("lying", "prone", "supine", "reclin", "sprawl", "flat on bed", "resting in aftercare", "resting close beside", "resting against")):
        return "lying"
    if "lean" in low:
        return "leaning"
    if any(k in low for k in ("stand", "upright", "on your feet", "arriving")):
        return "standing"
    return "standing"


def is_default_standing_posture(posture: Any) -> bool:
    """Return True for blank or generic standing postures that do not warrant a HUD chip."""
    low = str(posture or "").strip().lower()
    return low in GENERIC_STANDING_POSTURES


def resolve_canonical_actor_key(
    name: str,
    actors: Mapping[str, Any] | None,
    party: list | None = None,
    session_id: int = 0,
) -> str:
    """Resolve `player`/`you`/`user` aliases strictly to the real player actor key when available."""
    raw = str(name or "").strip()
    if not raw:
        return raw
    actors_dict = dict(actors) if isinstance(actors, Mapping) else {}
    if raw.lower() in PLAYER_ALIAS_TOKENS:
        if actors_dict:
            found = find_player_actor_key(actors_dict, party=party, session_id=session_id)
            if found and found in actors_dict:
                return found
        if party and isinstance(party, list):
            for entry in party:
                char = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
                if isinstance(char, dict) and str(char.get("name") or "").strip():
                    c_name = str(char["name"]).strip()
                    if actors_dict:
                        mk = _match_actor_key(c_name, actors_dict)
                        return mk if mk in actors_dict else c_name
                    return c_name
    if actors_dict:
        return _match_actor_key(raw, actors_dict)
    return raw


def is_tactical_or_outdoor_accessory(slot: str, item_name: str = "") -> bool:
    """Smart Desire Room accessory filter: removes tactical/outdoor gear while keeping glasses & hairpins."""
    s_low = str(slot or "").strip().lower()
    if s_low in (SLOT_GLOVES, SLOT_FOOTWEAR):
        return True
    nm_low = str(item_name or "").strip().lower()
    if s_low == SLOT_FACE:
        if any(k in nm_low for k in _TACTICAL_FACE_KEYWORDS):
            return True
        if any(k in nm_low for k in _COSMETIC_EYEWEAR_KEYWORDS):
            return False
        return bool(nm_low and nm_low not in ("none", "n/a", "removed"))
    if s_low == SLOT_HEAD:
        if any(k in nm_low for k in _TACTICAL_HEAD_KEYWORDS):
            return True
        if any(k in nm_low for k in _HAIR_ACCESSORY_KEYWORDS):
            return False
        return bool(nm_low and nm_low not in ("none", "n/a", "removed"))
    return False


def are_locations_same_building(
    session_id: int,
    old_node_id: str = "",
    new_node_id: str = "",
    old_loc: str = "",
    new_loc: str = "",
) -> bool:
    """Return True when two locations are sibling ROOMs inside the same enclosing FACILITY."""
    old_nid = str(old_node_id or "").strip()
    new_nid = str(new_node_id or "").strip()
    if old_nid and new_nid and old_nid == new_nid:
        return True
    if session_id and old_nid and new_nid:
        try:
            old_node = db.get_world_node(session_id, old_nid)
            new_node = db.get_world_node(session_id, new_nid)
            if isinstance(old_node, Mapping) and isinstance(new_node, Mapping):
                old_parent = str(old_node.get("parent_id") or "").strip()
                new_parent = str(new_node.get("parent_id") or "").strip()
                old_type = str(old_node.get("node_type") or "").strip().upper()
                new_type = str(new_node.get("node_type") or "").strip().upper()
                if old_type == "ROOM" and new_type == "ROOM" and old_parent and old_parent == new_parent:
                    return True
                if old_type == "ROOM" and old_parent == new_nid:
                    return True
                if new_type == "ROOM" and new_parent == old_nid:
                    return True
                return False
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    old_parts = [p.strip().lower() for p in str(old_loc or "").replace("->", "➔").split("➔") if p.strip()]
    new_parts = [p.strip().lower() for p in str(new_loc or "").replace("->", "➔").split("➔") if p.strip()]
    if len(old_parts) >= 3 and len(new_parts) >= 3:
        return old_parts[:2] == new_parts[:2]
    return False


def resolve_posture_shift_from_action(
    action_text: str,
    *,
    is_stealth: bool = False,
    anchor_label: str = "",
) -> Optional[Tuple[str, str]]:
    """Detect explicit 5-locale posture shifts from a player action string."""
    clean = _strip_quotes(action_text).strip()
    if not clean:
        if is_stealth:
            lbl = f"Crouching behind {anchor_label}" if anchor_label else "Crouching"
            return ("crouching", lbl)
        return None
    for canon_pos, pat in _POSTURE_PATTERNS:
        m = pat.search(clean)
        if m and not _is_negated_match(clean, m.start()):
            if canon_pos == "crouching" and anchor_label:
                return ("crouching", f"Crouching behind {anchor_label}")
            if canon_pos == "standing":
                return ("standing", "Standing")
            return (canon_pos, canon_pos.capitalize())
    if is_stealth:
        lbl = f"Crouching behind {anchor_label}" if anchor_label else "Crouching"
        return ("crouching", lbl)
    return None


def _item_tokens(item_name: str | None) -> Set[str]:
    if not item_name:
        return set()
    return {
        tok for tok in re.findall(r"[a-z0-9]+", str(item_name).lower())
        if len(tok) >= 4 and tok not in ("with", "from", "your", "issue", "bureau", "standard", "worn", "leather", "iron", "steel")
    }


def _matches_slot_keyword(text_low: str, slot: str, current_val: str = "", canon_val: str = "") -> bool:
    for kw in _SLOT_KEYWORDS.get(slot, ()):
        if re.search(rf"\b{re.escape(kw)}\b", text_low):
            return True
    for tok in _item_tokens(current_val) | _item_tokens(canon_val):
        if tok in text_low:
            return True
    return False


def resolve_gear_and_garment_action(
    action_text: str,
    current_holding: str = "",
    clothing: Mapping[str, Any] | None = None,
    canonical_outfit: Mapping[str, Any] | None = None,
    equipped_weapon: str | None = None,
) -> Dict[str, Any]:
    """Deterministically detect weapon stow/draw and accessory/outerwear remove/re-don actions."""
    clean = _strip_quotes(action_text).strip()
    low = clean.lower()
    result: Dict[str, Any] = {"clothing_updates": {}, "holding": None}
    if not clean:
        return result

    cloth_map = dict(clothing or {})
    canon_map = dict(canonical_outfit or {})

    # 1. Accessory / outerwear remove or re-don (child-safe across all modes)
    m_rem = _REMOVE_VERBS_RE.search(clean)
    m_don = _DON_VERBS_RE.search(clean)
    rem_ok = bool(m_rem and not _is_negated_match(clean, m_rem.start()))
    don_ok = bool(m_don and not _is_negated_match(clean, m_don.start()))

    for slot in ACCESSORY_AND_OUTERWEAR_SLOTS:
        cur_v = str(cloth_map.get(slot) or "")
        can_v = str(canon_map.get(slot) or "")
        if not _matches_slot_keyword(low, slot, cur_v, can_v):
            continue
        cur_norm = normalize_garment_state(cur_v) if cur_v else STATE_NONE
        if don_ok and not rem_ok:
            if cur_norm in (STATE_REMOVED, STATE_NONE) and (can_v and normalize_garment_state(can_v) != STATE_NONE):
                result["clothing_updates"][slot] = can_v
            elif cur_norm == STATE_REMOVED:
                result["clothing_updates"][slot] = STATE_WORN
        elif rem_ok:
            if slot == SLOT_HEAD and re.search(r"\bhood\b", low) and "lower" in low:
                result["clothing_updates"][slot] = "Removed"
            elif cur_v and cur_norm not in (STATE_REMOVED, STATE_NONE):
                result["clothing_updates"][slot] = "Removed"

    # 2. Weapon stow vs draw
    hold_tokens = _item_tokens(current_holding)
    eq_tokens = _item_tokens(equipped_weapon)
    mentions_weapon = any(re.search(rf"\b{re.escape(w)}\b", low) for w in _WEAPON_NOUNS)
    mentions_held = bool(hold_tokens and any(t in low for t in hold_tokens))
    mentions_eq = bool(eq_tokens and any(t in low for t in eq_tokens))

    m_stow = _STOW_VERBS_RE.search(clean)
    m_draw = _DRAW_VERBS_RE.search(clean)
    stow_ok = bool(m_stow and not _is_negated_match(clean, m_stow.start()))
    draw_ok = bool(m_draw and not _is_negated_match(clean, m_draw.start()))

    if stow_ok and (mentions_weapon or mentions_held) and not normalize_holding_is_empty(current_holding):
        result["holding"] = "Empty hands"
    elif draw_ok and (mentions_weapon or mentions_eq) and equipped_weapon and not stow_ok:
        result["holding"] = str(equipped_weapon)

    return result


def infer_prose_self_physical_transitions(
    outcome_narrative: str,
    next_narrative: str,
    player_actor: Mapping[str, Any] | None,
    equipped_weapon: str | None = None,
    *,
    meta_set_posture: bool = False,
    meta_set_holding: bool = False,
    meta_cloth_slots: Set[str] | None = None,
) -> Dict[str, Any]:
    """Conservative 2nd-person non-quoted prose fallback when @@META omits unambiguous self-transitions."""
    out: Dict[str, Any] = {"clothing_updates": {}, "holding": None, "posture": None}
    if not isinstance(player_actor, Mapping):
        return out
    seen_cloth = set(meta_cloth_slots or set())
    prose = _strip_quotes(f"{outcome_narrative or ''}\n{next_narrative or ''}")
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if s.strip()]
    cloth_map = dict(player_actor.get("clothing") or {}) if isinstance(player_actor.get("clothing"), Mapping) else {}
    cur_hold = str(player_actor.get("holding") or "")
    cur_posture = str(player_actor.get("posture") or "")
    hold_tokens = _item_tokens(cur_hold) | _item_tokens(equipped_weapon)

    second_person_sents = [
        s for s in sentences
        if re.search(r"\b(?:you|your)\b", s, re.IGNORECASE) and not _CONDITIONAL_RE.search(s)
    ]

    # 1. Glove removal detected from player's own posture OR unambiguous 2nd-person prose
    if SLOT_GLOVES not in seen_cloth:
        g_val = str(cloth_map.get(SLOT_GLOVES) or "")
        if g_val and normalize_garment_state(g_val) not in (STATE_REMOVED, STATE_NONE):
            if re.search(r"\b(?:bare\s+hands?|free\s+of\s+gloves?)\b", cur_posture, re.IGNORECASE):
                out["clothing_updates"][SLOT_GLOVES] = "Removed"
            else:
                for s in second_person_sents:
                    if re.search(
                        r"\byou\b[^.!?]{0,70}\b(?:work|peel|pull|slip|slide|take|tug|strip)\b[^.!?]{0,40}\bgloves?\b[^.!?]{0,20}\b(?:off|loose|free)\b|"
                        r"\byour\s+bare\s+(?:hands?|fingers?|palms?)\s+emerge\b|"
                        r"\bbare\s+hands?\s+(?:now\s+)?free\s+of\s+gloves?\b",
                        s,
                        re.IGNORECASE,
                    ):
                        out["clothing_updates"][SLOT_GLOVES] = "Removed"
                        break

    # 2. Other accessory/outerwear unambiguous removal
    for slot in (SLOT_HEAD, SLOT_FACE, SLOT_FOOTWEAR, SLOT_OUTERWEAR):
        if slot in seen_cloth or slot in out["clothing_updates"]:
            continue
        cur_v = str(cloth_map.get(slot) or "")
        if not cur_v or normalize_garment_state(cur_v) in (STATE_REMOVED, STATE_NONE):
            continue
        kws = "|".join(re.escape(k) for k in _SLOT_KEYWORDS[slot])
        pat = re.compile(
            rf"\byou\b[^.!?]{{0,50}}\b(?:take|pull|slip|kick|peel|shed|strip)\s+(?:off\s+(?:your|the)\s+(?:{kws})|(?:your|the)\s+(?:{kws})\s+off)\b",
            re.IGNORECASE,
        )
        if any(pat.search(s) for s in second_person_sents):
            out["clothing_updates"][slot] = "Removed"

    # 3. Weapon stow/set aside in 2nd-person prose
    if not meta_set_holding and not normalize_holding_is_empty(cur_hold):
        w_kws = "|".join(re.escape(w) for w in (_WEAPON_NOUNS + tuple(hold_tokens)))
        w_pat = re.compile(
            rf"\byou\b[^.!?]{{0,45}}\b(?:let|set|place|rest|lay|holster|sheathe|stow)\b[^.!?]{{0,35}}\b(?:{w_kws})\b[^.!?]{{0,25}}\b(?:aside|down|rest|away|on\s+the|beside|holster|sheath)\b|"
            rf"\byou\s+(?:holster|sheathe|stow)\s+(?:your|the)\s+(?:{w_kws})\b",
            re.IGNORECASE,
        )
        if any(w_pat.search(s) for s in second_person_sents):
            out["holding"] = "Empty hands"

    # 4. Unambiguous standing-up in 2nd-person prose
    if not meta_set_posture and extract_base_posture(cur_posture) != "standing":
        stand_pat = re.compile(
            r"\byou\s+(?:stand\s+(?:back\s+)?up|rise\s+to\s+your\s+feet|get\s+to\s+your\s+feet|climb\s+to\s+your\s+feet|push\s+yourself\s+up\s+to\s+stand)\b",
            re.IGNORECASE,
        )
        if any(stand_pat.search(s) for s in second_person_sents):
            out["posture"] = "Standing"

    return out
