"""Core garment/composure constants, dialogue cues, and default actor physical state seeding.

Belongs here: canonical layer/state constants, disengagement cue detection, and session physical state initialization.
Does not belong here: SQLite persistence (`garments_db.py`) or venue exposure checks (`venues_barriers.py`).
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import logging
import re
import sqlite3
from typing import Any, Dict, Optional

import db
from mechanics.characters.persona.core import is_male_gender


log = logging.getLogger(__name__)

SLOT_OUTERWEAR = "outerwear"
SLOT_TOP = "top"
SLOT_BOTTOM = "bottom"
SLOT_UNDER_TOP = "under_top"
SLOT_UNDER_BOTTOM = "under_bottom"
SLOT_FOOTWEAR = "footwear"

ALL_GARMENT_SLOTS = (
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_BOTTOM,
    SLOT_UNDER_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_FOOTWEAR,
)

SLOT_LAYER_DEPTHS = {
    SLOT_OUTERWEAR: 3,
    SLOT_TOP: 2,
    SLOT_BOTTOM: 2,
    SLOT_UNDER_TOP: 1,
    SLOT_UNDER_BOTTOM: 1,
    SLOT_FOOTWEAR: 1,
}

STATE_WORN = "worn"
STATE_DISHEVELED = "disheveled"
STATE_DISPLACED = "displaced"
STATE_REMOVED = "removed"
STATE_NONE = "none"

VALID_GARMENT_STATES = {
    STATE_WORN,
    STATE_DISHEVELED,
    STATE_DISPLACED,
    STATE_REMOVED,
    STATE_NONE,
}

COMPOSURE_COMPOSED = "composed"
COMPOSURE_FLUSTERED = "flustered"
COMPOSURE_DISHEVELED = "disheveled"
COMPOSURE_EXHAUSTED = "exhausted"

VALID_COMPOSURE_STATES = {
    COMPOSURE_COMPOSED,
    COMPOSURE_FLUSTERED,
    COMPOSURE_DISHEVELED,
    COMPOSURE_EXHAUSTED,
}

STANDARD_POSTURES = {
    "standing",
    "sitting",
    "kneeling",
    "prone",
    "supine",
    "pinned",
    "straddling",
    "downed",
    "resting",
    "embracing",
}

@contextmanager
def _get_connection(conn: Optional[sqlite3.Connection] = None):
    if conn is not None:
        yield conn
    else:
        with db.get_conn() as c:
            yield c

EROTIC_CONTACT_KEYWORDS = (
    "kiss", "oral", "intercourse", "manual", "anal", "undress", "naked",
    "straddle", "intimate encounter", "bedroom", "touching body", "groping",
    "caress", "fondle", "strip", "breast", "groin", "penis", "vagina", "clit",
    "making love", "sex", "foreplay", "thrusting", "riding", "penetrat"
)


INTIMATE_DISENGAGEMENT_KEYWORDS = (
    "step back", "step away", "pull back", "pull away", "let go", "break contact",
    "break the kiss", "break away", "excuse myself", "excuse yourself", "leave the room", "part ways",
    "goodbye", "farewell", "walk away", "turn away", "head out", "disengage",
    "pull out", "pulled out", "withdraw", "withdrew", "stop", "slow down and rest",
    "gently withdraw", "ease back", "pause to catch your breath", "pause to catch my breath",
    "catch your breath", "catch my breath", "ease into aftercare", "ease into tender aftercare",
    "settle into aftercare", "rest together", "help them get dressed", "help her get dressed",
    "help him get dressed", "get dressed", "leave the bed", "conclude"
)

_NEGATED_STOP_RE = re.compile(
    r"\b(?:don'?t|do\s+not|never|without|refuse\s+to|can'?t|cannot|won'?t)\s+stop(?:ping)?\b"
    r"|\b(?:non-?stop|unstoppable)\b",
    re.I,
)

_STOP_WORD_RE = re.compile(r"\bstop\b", re.I)
_PULL_OUT_ITEM_RE = re.compile(
    r"\bpull(?:ed)?\s+out\s+(?:a|an|the|that|this|her|his|my|some|your)?\s*(?:paper|script|page|note|clue|item|weapon|coin|book|letter|phone|device|wallet|card|key|sheet)\b",
    re.I
)

_AMBIGUOUS_DISENGAGE_PHRASES = (
    "pull back", "pull out", "pulled out", "withdraw", "withdrew", "ease back", "let go"
)

_ACTIVE_CONTINUATION_CUES = (
    "finish", "cum", "spill", "release", "orgasm", "climax", "thrust", "drive",
    "pound", "ride", "stroke", "hair", "hips", "tease", "tip", "deep inside",
    "fuck", "fucking", "aftershocks", "harder", "from behind", "hands and knees",
    "flip", "deeper", "pleasure", "shudder", "grind", "grinding", "slide", "sliding"
)

_EXPLICIT_DISENGAGE_CUES = (
    "step back", "step away", "pull away", "break contact", "break the kiss", "break away",
    "excuse myself", "excuse yourself", "leave the room", "part ways", "goodbye", "farewell",
    "walk away", "turn away", "head out", "disengage", "slow down and rest", "gently withdraw",
    "catch your breath", "catch my breath", "ease into aftercare", "ease into tender aftercare",
    "settle into aftercare", "rest together", "get dressed", "leave the bed", "conclude"
)


def detect_intimate_disengagement(actions: list) -> bool:
    """Detects if player choices indicate intent to withdraw, slow down, or conclude intimacy."""
    if not actions:
        return False
    for a in actions:
        if isinstance(a, dict):
            r_int = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), dict) else {}
            s_int = str(r_int.get("sub_intent") or a.get("sub_intent") or "").lower().strip()
            m_int = str(r_int.get("intent") or a.get("intent") or "").lower().strip()
            if a.get("ends_dialogue") or r_int.get("ends_dialogue") or s_int in ("aftercare", "redress") or m_int in ("dialogue_exit", "movement"):
                return True
        lbl = ((a.get("label") or "") if isinstance(a, dict) else str(a)).lower()
        if not lbl:
            continue
        if any(kw in lbl for kw in _EXPLICIT_DISENGAGE_CUES):
            return True
        clean_lbl = _NEGATED_STOP_RE.sub(" ", lbl)
        if _STOP_WORD_RE.search(clean_lbl):
            return True
        if any(kw in clean_lbl for kw in _AMBIGUOUS_DISENGAGE_PHRASES):
            # Pulling out a physical item/prop is an inventory/investigative action, not intimate withdrawal
            if _PULL_OUT_ITEM_RE.search(clean_lbl):
                continue
            if not any(cue in clean_lbl for cue in _ACTIVE_CONTINUATION_CUES):
                return True
    return False


def is_erotic_intimate_contact(intimate_contact: str) -> bool:
    """Returns True if intimate_contact string indicates an active sensual/erotic encounter."""
    if not intimate_contact or str(intimate_contact).strip().lower() in ("none", ""):
        return False
    ic_low = str(intimate_contact).lower()
    if "aftercare" in ic_low:
        return False
    return any(kw in ic_low for kw in EROTIC_CONTACT_KEYWORDS)


def is_session_in_erotic_dialogue(session: Any) -> bool:
    """Returns True when a session is flagged or physically in an active erotic scene."""
    if not isinstance(session, dict):
        return False
    if session.get("_in_active_erotic_dlg"):
        return True
    phys = session.get("physical_state")
    if isinstance(phys, str):
        try:
            phys = json.loads(phys)
        except Exception:
            phys = {}
    if not isinstance(phys, dict):
        return False
    return is_erotic_intimate_contact(str(phys.get("intimate_contact") or ""))


def _extract_gifted_wardrobe(char_or_npc: dict, session_id: int = 0) -> Dict[str, str]:
    """Extracts any player-gifted wearable garments (`Top`, `Bottom`, `Outerwear`, `Accessory`, `Lingerie`) from an NPC's `basic_info`."""
    if not isinstance(char_or_npc, dict):
        return {}
    basic = char_or_npc.get("basic_info")
    if isinstance(basic, str):
        try:
            basic = json.loads(basic)
        except Exception:
            basic = {}
    if not isinstance(basic, dict):
        basic = {}
    gw = basic.get("gifted_wardrobe")
    if not gw and session_id and char_or_npc.get("name"):
        try:
            contact = db.get_contact(session_id, char_or_npc["name"])
            if contact and isinstance(contact.get("basic_info"), dict):
                gw = contact["basic_info"].get("gifted_wardrobe")
        except Exception:
            gw = None
    return dict(gw) if isinstance(gw, dict) else {}


def _infer_initial_undergarments_state(char_or_npc: dict, scen_key: str = "fantasy",
                                       session_id: int = 0) -> tuple[str, str]:
    """Infers initial under_top and under_bottom state from character appearance/undergarments and gifted lingerie."""
    app = char_or_npc.get("appearance") or {}
    if not app and session_id and char_or_npc.get("name"):
        try:
            contact = db.get_contact(session_id, char_or_npc["name"])
            if contact and contact.get("appearance"):
                app = contact["appearance"]
        except Exception:
            app = {}

    if isinstance(app, str):
        try:
            app = json.loads(app)
        except Exception:
            app_str = app.lower()
            app = {}
            if any(k in app_str for k in ("bra-less", "braless", "no bra", "without bra")):
                app["bra"] = "none"
            if any(k in app_str for k in ("commando", "no panties", "no underwear", "freeball")):
                app["underwear"] = "none"

    under = app.get("undergarments") or {}
    if isinstance(under, str):
        under = {"underwear": under}

    gifted = _extract_gifted_wardrobe(char_or_npc, session_id=session_id)
    gifted_lingerie = str(gifted.get("Lingerie") or "").strip()

    gender = str(char_or_npc.get("gender") or app.get("gender") or "female").lower()
    is_male = is_male_gender(gender)

    bra_val = gifted_lingerie or str(under.get("bra") or app.get("bra") or "").strip()
    und_val = gifted_lingerie or str(under.get("underwear") or app.get("underwear") or "").strip()

    if is_male:
        u_top = "None (N/A)"
        if und_val and any(k in und_val.lower() for k in ("none", "commando", "freeball")):
            u_bot = "None (Commando)"
        elif und_val:
            u_bot = f"Worn ({und_val})"
        else:
            u_bot = "Worn"
    else:
        if bra_val and any(k in bra_val.lower() for k in ("none", "bra-less", "commando", "free")):
            u_top = "None (Bra-less)"
        elif bra_val:
            u_top = f"Worn ({bra_val})"
        else:
            u_top = "Worn"

        if und_val and any(k in und_val.lower() for k in ("none", "commando")):
            u_bot = "None (Commando)"
        elif und_val:
            u_bot = f"Worn ({und_val})"
        else:
            u_bot = "Worn"

    return (u_top, u_bot)


def init_default_physical_state(session_id: int, party: list, scen_key: str = "fantasy",
                                opening_scene: dict = None, initial_actor_override: dict = None) -> dict:
    from .transitions_gifts import merge_physical_state_updates
    from .venues_barriers import resolve_canonical_wardrobe

    if hasattr(opening_scene, "model_dump"):
        opening_scene = opening_scene.model_dump()

    actors: Dict[str, Any] = {}

    # Initialize party members
    for idx, entry in enumerate(party):
        char = entry[0] if isinstance(entry, (tuple, list)) else entry
        if not isinstance(char, dict):
            continue
        c_name = char.get("name", "Hero")
        equipped_weapon = "Empty hands"
        inv = entry[1] if isinstance(entry, (tuple, list)) and len(entry) > 1 else []
        char_with_inv = dict(char)
        if inv and "inventory" not in char_with_inv:
            char_with_inv["inventory"] = inv
        wardrobe = resolve_canonical_wardrobe(char_with_inv, scen_key=scen_key, session_id=session_id)

        equipped_outerwear = wardrobe[SLOT_OUTERWEAR]["item_name"] or "none"
        equipped_top = wardrobe[SLOT_TOP]["item_name"] or "Clothed"
        equipped_bottom = wardrobe[SLOT_BOTTOM]["item_name"] or "Clothed"
        equipped_footwear = wardrobe[SLOT_FOOTWEAR]["item_name"] if inv and any(isinstance(i, dict) and i.get("slot") in ("Shoes", "Footwear") for i in inv) else "Worn"
        main_w = None
        off_w = None
        if isinstance(inv, list):
            for item in inv:
                if not isinstance(item, dict):
                    continue
                s = item.get("slot")
                n = item.get("name")
                if s in ("Weapon", "Mainhand", "Main Hand") and n:
                    main_w = n
                elif s in ("Shield", "Offhand", "Off-hand", "Off Hand") and n:
                    off_w = n
                elif s == "Top" and n:
                    equipped_top = n
                elif s == "Armor" and n:
                    equipped_outerwear = n
                    if equipped_top == "Clothed":
                        equipped_top = n
                elif s == "Bottom" and n:
                    equipped_bottom = n
                elif s in ("Shoes", "Footwear") and n:
                    equipped_footwear = n

        if main_w and off_w:
            equipped_weapon = f"{main_w} & {off_w}"
        elif main_w:
            equipped_weapon = main_w
        elif off_w:
            equipped_weapon = off_w

        u_top, u_bot = _infer_initial_undergarments_state(char, scen_key, session_id=session_id)
        canon_snap = {
            SLOT_OUTERWEAR: equipped_outerwear,
            SLOT_TOP: equipped_top,
            SLOT_BOTTOM: equipped_bottom,
            SLOT_UNDER_TOP: u_top,
            SLOT_UNDER_BOTTOM: u_bot,
            SLOT_FOOTWEAR: equipped_footwear,
        }
        actor_dict: Dict[str, Any] = {
            "actor_type": "player" if idx == 0 else "npc",
            "posture": "Standing alert",
            "holding": equipped_weapon,
            "clothing": dict(canon_snap),
            "canonical_outfit": dict(canon_snap),
            "stance": "Ready",
            "composure": COMPOSURE_COMPOSED,
            "is_wet": False,
            "is_bloodied": False,
            "climax_count": 0,
            "in_refractory": False,
        }
        if initial_actor_override and isinstance(initial_actor_override, dict):
            for ok, ov in initial_actor_override.items():
                if ok == "clothing" and isinstance(ov, dict):
                    actor_dict["clothing"].update(ov)
                elif ov is not None:
                    actor_dict[ok] = ov
        actors[c_name] = actor_dict

    # Initialize NPCs present in opening scene
    if opening_scene and isinstance(opening_scene, dict):
        npcs = opening_scene.get("npcs_present") or opening_scene.get("new_entities") or []
        if isinstance(npcs, list):
            for n in npcs[:4]:
                if isinstance(n, dict) and n.get("name"):
                    n_name = n["name"]
                    n_active_preset = ""
                    n_wmeta: Dict[str, Any] = {}
                    n_canon = None
                    if any(
                        n.get(k) for k in ("role", "clique", "faction_id", "club", "grade", "social_role_type", "is_student", "is_special_agent")
                    ):
                        try:
                            from mechanics.characters.wardrobe.resolver import resolve_actor_wardrobe_state

                            s_row = db.get_session(session_id) if session_id else None
                            rw = resolve_actor_wardrobe_state(
                                n,
                                session=s_row if isinstance(s_row, dict) else {"id": session_id, "scenario_key": scen_key},
                                scen_key=scen_key,
                                is_colocated_with_player=True,
                            )
                            n_canon = dict(rw["clothing"])
                            n_active_preset = str(rw.get("active_outfit_preset") or "")
                            n_wmeta = dict(rw.get("wardrobe_meta") or {})
                        except Exception:
                            n_canon = None
                    if n_canon is None:
                        npc_wardrobe = resolve_canonical_wardrobe(n, scen_key=scen_key, session_id=session_id)
                        u_top, u_bot = _infer_initial_undergarments_state(n, scen_key, session_id=session_id)
                        n_top = npc_wardrobe[SLOT_TOP]["item_name"] or "Clothed"
                        n_bot = npc_wardrobe[SLOT_BOTTOM]["item_name"] or "Clothed"
                        n_out = npc_wardrobe[SLOT_OUTERWEAR]["item_name"] or "none"
                        n_canon = {
                            SLOT_OUTERWEAR: n_out,
                            SLOT_TOP: n_top,
                            SLOT_BOTTOM: n_bot,
                            SLOT_UNDER_TOP: u_top,
                            SLOT_UNDER_BOTTOM: u_bot,
                            SLOT_FOOTWEAR: npc_wardrobe[SLOT_FOOTWEAR]["item_name"] or "Worn",
                        }
                    actors[n_name] = {
                        "actor_type": "npc",
                        "posture": "Standing nearby",
                        "holding": "Empty hands",
                        "clothing": dict(n_canon),
                        "canonical_outfit": dict(n_canon),
                        "active_outfit_preset": n_active_preset,
                        "wardrobe_meta": n_wmeta,
                        "stance": "Neutral",
                        "composure": COMPOSURE_COMPOSED,
                        "is_wet": False,
                        "is_bloodied": False,
                        "climax_count": 0,
                        "in_refractory": False,
                    }

    props: Dict[str, str] = {}
    if opening_scene and isinstance(opening_scene, dict):
        raw_props = opening_scene.get("props") or opening_scene.get("interactive_props") or []
        if isinstance(raw_props, list):
            for p in raw_props:
                if isinstance(p, dict) and p.get("name"):
                    props[p["name"]] = p.get("state", "Present")
                elif isinstance(p, str) and p.strip():
                    props[p.strip()] = "Present"
        elif isinstance(raw_props, dict):
            for k, v in raw_props.items():
                props[str(k)[:60]] = str(v)[:100]

    state = {
        "actors": actors,
        "props": props,
        "intimate_contact": "none",
        "combat_focus": "none",
        "dropped_items": [],
        "climax_state": {"partner_climaxed": False, "player_climaxed": False},
    }
    # If opening scene specified physical_updates (e.g. in-media-res crisis postures/props), merge them
    if opening_scene and isinstance(opening_scene, dict):
        phys_up = opening_scene.get("physical_updates")
        if phys_up:
            state = merge_physical_state_updates(state, phys_up, party=party, scen_key=scen_key)

    if session_id:
        db.update_session_physical_state(session_id, state)
    return state
