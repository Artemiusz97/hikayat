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
SLOT_HEAD = "head"
SLOT_FACE = "face"
SLOT_GLOVES = "gloves"

ALL_GARMENT_SLOTS = (
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_BOTTOM,
    SLOT_UNDER_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_FOOTWEAR,
)

OPTIONAL_ACCESSORY_GARMENT_SLOTS = (
    SLOT_HEAD,
    SLOT_FACE,
    SLOT_GLOVES,
)

SLOT_LAYER_DEPTHS = {
    SLOT_OUTERWEAR: 3,
    SLOT_TOP: 2,
    SLOT_BOTTOM: 2,
    SLOT_HEAD: 2,
    SLOT_FACE: 2,
    SLOT_GLOVES: 2,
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
            if a.get("ends_dialogue") or r_int.get("ends_dialogue") or s_int in ("aftercare", "redress", "desire_room_exit") or m_int in ("dialogue_exit", "movement"):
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
            contact = db.get_contact(session_id, char_or_npc["name"], resolve_relations=False)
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
            contact = db.get_contact(session_id, char_or_npc["name"], resolve_relations=False)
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


_EXPLICIT_NONE_UNDER_RE = re.compile(
    r"\b(?:none|bra-?less|commando|freeball)\b|\bn/a\b",
    re.I,
)
_MID_SCENE_REMOVAL_RE = re.compile(
    r"\b(?:removed|stripped|displaced|pulled|disheveled|unbuttoned|undone|unclasped)\b",
    re.I,
)


def _preserve_explicit_none_undergarment(
    val: Any,
    slot: str,
    *,
    is_male: bool = False,
) -> Optional[str]:
    """Return canonical explicit unequipped label when `val` denotes Bra-less/Commando/None, else None."""
    if val is None:
        return None
    raw = str(val).strip()
    if not raw or _MID_SCENE_REMOVAL_RE.search(raw):
        return None
    if _EXPLICIT_NONE_UNDER_RE.search(raw):
        if slot == SLOT_UNDER_TOP:
            return "None (N/A)" if is_male else "None (Bra-less)"
        return "None (Commando)"
    return None


def _extract_equipped_garment_snapshot(
    inv: Any,
    *,
    fallback_outerwear: str = "none",
    fallback_top: str = "Clothed",
    fallback_bottom: str = "Clothed",
    fallback_footwear: str = "Worn",
    is_male: bool = False,
    undergarments_enabled: bool = False,
) -> Dict[str, Any]:
    """Extract equipped 18-slot holding/garment values from inventory rows (skipping unequipped rows)."""
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.items.equipment.slots import (
        derive_armor_coverage,
        is_full_body_garment,
        is_full_undergarment_set,
    )

    main_w: Optional[dict[str, Any]] = None
    off_w: Optional[dict[str, Any]] = None
    shield: Optional[dict[str, Any]] = None
    arm: Optional[dict[str, Any]] = None
    outer_top: Optional[dict[str, Any]] = None
    inner_top: Optional[dict[str, Any]] = None
    bot: Optional[dict[str, Any]] = None
    head: Optional[dict[str, Any]] = None
    face: Optional[dict[str, Any]] = None
    gloves: Optional[dict[str, Any]] = None
    shoes: Optional[dict[str, Any]] = None
    bra: Optional[dict[str, Any]] = None
    underwear: Optional[dict[str, Any]] = None

    if isinstance(inv, list):
        for item in inv:
            if not isinstance(item, dict):
                continue
            if "equipped" in item and not bool(item.get("equipped")):
                continue
            s = str(item.get("slot") or "").strip()
            n = str(item.get("name") or "").strip()
            if not s or not n:
                continue
            if s in ("Main Weapon", "Weapon", "Mainhand", "Main Hand"):
                main_w = item
            elif s in ("Off-Hand Weapon", "Offhand", "Off-hand", "Off Hand"):
                off_w = item
            elif s == "Shield":
                shield = item
            elif s == "Armor":
                arm = item
            elif s in ("Outer Top", "Outerwear"):
                outer_top = item
            elif s in ("Inner Top", "Top"):
                inner_top = item
            elif s == "Bottom":
                bot = item
            elif s == "Head":
                head = item
            elif s == "Face":
                face = item
            elif s == "Gloves":
                gloves = item
            elif s in ("Shoes", "Footwear"):
                shoes = item
            elif s == "Bra":
                bra = item
            elif s == "Underwear":
                underwear = item

    held_names = [
        str(it["name"])
        for it in (main_w, off_w, shield)
        if isinstance(it, dict) and it.get("name")
    ]
    holding = " & ".join(held_names) if held_names else ""

    arm_meta = parse_equipment_metadata(arm) if isinstance(arm, dict) else {}
    inner_top_meta = parse_equipment_metadata(inner_top) if isinstance(inner_top, dict) else {}
    bra_meta = parse_equipment_metadata(bra) if isinstance(bra, dict) else {}

    equipped_outerwear = fallback_outerwear
    if arm is not None and derive_armor_coverage(arm, arm_meta) != "concealable":
        arm_name = str(arm.get("name") or "")
        if outer_top is not None:
            equipped_outerwear = f"{outer_top.get('name', '')} over {arm_name}"
        else:
            equipped_outerwear = arm_name
    elif outer_top is not None:
        equipped_outerwear = str(outer_top.get("name") or "")
    elif arm is not None:
        equipped_outerwear = str(arm.get("name") or "")

    equipped_top = str(inner_top.get("name") or "") if inner_top is not None else fallback_top
    if inner_top is None and arm is not None and equipped_top == "Clothed":
        equipped_top = str(arm.get("name") or "")

    if inner_top is not None and is_full_body_garment(inner_top, inner_top_meta):
        equipped_bottom = f"Covered ({inner_top.get('name', '')})"
    elif bot is not None:
        equipped_bottom = str(bot.get("name") or "")
    else:
        equipped_bottom = fallback_bottom

    equipped_footwear = str(shoes.get("name") or "") if shoes is not None else fallback_footwear

    optional_garments: Dict[str, str] = {}
    if head is not None:
        optional_garments[SLOT_HEAD] = str(head.get("name") or "")
    if face is not None:
        optional_garments[SLOT_FACE] = str(face.get("name") or "")
    if gloves is not None:
        optional_garments[SLOT_GLOVES] = str(gloves.get("name") or "")

    eq_under_top: Optional[str] = None
    eq_under_bottom: Optional[str] = None
    if undergarments_enabled:
        bra_is_set = bool(bra is not None and is_full_undergarment_set(bra, bra_meta))
        if bra is not None and not is_male:
            eq_under_top = str(bra.get("name") or "")
            if bra_is_set:
                eq_under_bottom = str(bra.get("name") or "")
        if underwear is not None:
            eq_under_bottom = str(underwear.get("name") or "")

    return {
        "holding": holding,
        "outerwear": equipped_outerwear,
        "top": equipped_top,
        "bottom": equipped_bottom,
        "footwear": equipped_footwear,
        "optional": optional_garments,
        "under_top": eq_under_top,
        "under_bottom": eq_under_bottom,
    }


_PORTABLE_PROP_KEYWORDS = (
    "dropped",
    "floor",
    "ground",
    "loose",
    "discarded",
    "left behind",
    "improvised",
)


def resolve_node_canonical_props(
    session_id: int,
    node_id: str,
    scen_key: str = "fantasy",
) -> set[str]:
    """Return lowercased canonical prop names seeded for *node_id*, or empty set if unavailable."""
    if not session_id or not node_id:
        return set()
    try:
        from mechanics.world.locations.seeds import get_detailed_node_props
        raw_props = get_detailed_node_props(int(session_id), str(node_id), scenario_key=str(scen_key or "fantasy"))
        out: set[str] = set()
        for rp in (raw_props or []):
            nm = str((rp.get("name") if isinstance(rp, dict) else rp) or "").strip().lower()
            if nm:
                out.add(nm)
        return out
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return set()


def is_prop_allowed_for_node(
    prop_name: str,
    prop_state: str,
    allowed_room_props: set[str] | list[str] | None,
) -> bool:
    """Allow a prop if no canonical node prop list exists, it matches a canonical room prop, or it is a portable/dropped item."""
    if not allowed_room_props:
        return True
    p_low = re.sub(r"\s*\[(?:GEAR|ITEM|CONSUMABLE|SPELLBOOK|DIGITAL)_JSON:.*$", "", str(prop_name or ""), flags=re.IGNORECASE).strip().lower()
    if not p_low:
        return False
    s_low = str(prop_state or "").strip().lower()
    if any(kw in s_low for kw in _PORTABLE_PROP_KEYWORDS):
        return True
    for cp in allowed_room_props:
        cp_low = str(cp or "").strip().lower()
        if not cp_low:
            continue
        if p_low == cp_low or (len(p_low) >= 4 and p_low in cp_low) or (len(cp_low) >= 4 and cp_low in p_low):
            return True
    return False


def init_default_physical_state(
    session_id: int,
    party: list,
    scen_key: str = "fantasy",
    opening_scene: dict = None,
    initial_actor_override: dict = None,
    *,
    session: Optional[dict] = None,
) -> dict:
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.items.equipment.slots import is_undergarment_slots_enabled
    from .garments_db import get_actor_physical_state
    from .transitions_gifts import merge_physical_state_updates
    from .venues_barriers import resolve_canonical_wardrobe

    if hasattr(opening_scene, "model_dump"):
        opening_scene = opening_scene.model_dump()

    actors: Dict[str, Any] = {}
    sess_row = session if isinstance(session, dict) else None
    eff_scen = scen_key
    if sess_row is None and session_id:
        try:
            sess_row = db.get_session_meta(session_id)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            sess_row = None
    if isinstance(sess_row, dict) and scen_key == "fantasy" and sess_row.get("scenario"):
        eff_scen = str(sess_row["scenario"])

    # Initialize party members
    for idx, entry in enumerate(party):
        char = entry[0] if isinstance(entry, (tuple, list)) else entry
        if not isinstance(char, dict):
            continue
        c_name = char.get("name", "Hero")
        inv = entry[1] if isinstance(entry, (tuple, list)) and len(entry) > 1 else []
        char_with_inv = dict(char)
        if inv and "inventory" not in char_with_inv:
            char_with_inv["inventory"] = inv
        wardrobe = resolve_canonical_wardrobe(char_with_inv, scen_key=eff_scen, session_id=session_id)

        fb_outerwear = wardrobe[SLOT_OUTERWEAR]["item_name"] or "none"
        fb_top = wardrobe[SLOT_TOP]["item_name"] or "Clothed"
        fb_bottom = wardrobe[SLOT_BOTTOM]["item_name"] or "Clothed"
        has_eq_shoes = isinstance(inv, list) and any(
            isinstance(i, dict)
            and i.get("slot") in ("Shoes", "Footwear")
            and ("equipped" not in i or bool(i.get("equipped")))
            for i in inv
        )
        fb_footwear = wardrobe[SLOT_FOOTWEAR]["item_name"] if has_eq_shoes else "Worn"
        char_app = char.get("appearance") if isinstance(char.get("appearance"), dict) else {}
        is_male_char = is_male_gender(str(char.get("gender") or char_app.get("gender") or ""))
        eff_sess_ctx = sess_row if isinstance(sess_row, dict) else {"scenario": eff_scen}
        undergarments_on = is_undergarment_slots_enabled(
            eff_scen,
            is_child=is_child_player_profile(eff_sess_ctx, char),
        )
        snap = _extract_equipped_garment_snapshot(
            inv,
            fallback_outerwear=fb_outerwear,
            fallback_top=fb_top,
            fallback_bottom=fb_bottom,
            fallback_footwear=fb_footwear,
            is_male=is_male_char,
            undergarments_enabled=undergarments_on,
        )
        equipped_weapon = "Empty hands"
        if isinstance(opening_scene, dict) and (
            opening_scene.get("in_combat") or opening_scene.get("nearby_enemies")
        ):
            equipped_weapon = snap["holding"] or "Empty hands"

        u_top_def, u_bot_def = _infer_initial_undergarments_state(char, eff_scen, session_id=session_id)
        existing_cloth: Dict[str, Any] = {}
        if session_id and (snap["under_top"] is None or snap["under_bottom"] is None):
            try:
                existing_act = get_actor_physical_state(session_id, c_name)
                if isinstance(existing_act, dict) and isinstance(existing_act.get("clothing"), dict):
                    existing_cloth = existing_act["clothing"]
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                existing_cloth = {}
        u_top = (
            snap["under_top"]
            if snap["under_top"] is not None
            else (
                _preserve_explicit_none_undergarment(existing_cloth.get(SLOT_UNDER_TOP), SLOT_UNDER_TOP, is_male=is_male_char)
                or u_top_def
            )
        )
        u_bot = (
            snap["under_bottom"]
            if snap["under_bottom"] is not None
            else (
                _preserve_explicit_none_undergarment(existing_cloth.get(SLOT_UNDER_BOTTOM), SLOT_UNDER_BOTTOM, is_male=is_male_char)
                or u_bot_def
            )
        )
        canon_snap: Dict[str, Any] = {
            SLOT_OUTERWEAR: snap["outerwear"],
            SLOT_TOP: snap["top"],
            SLOT_BOTTOM: snap["bottom"],
            SLOT_UNDER_TOP: u_top,
            SLOT_UNDER_BOTTOM: u_bot,
            SLOT_FOOTWEAR: snap["footwear"],
        }
        for opt_slot, opt_name in snap["optional"].items():
            canon_snap[opt_slot] = opt_name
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

                            rw = resolve_actor_wardrobe_state(
                                n,
                                session=sess_row if isinstance(sess_row, dict) else {"id": session_id, "scenario_key": eff_scen},
                                scen_key=eff_scen,
                                is_colocated_with_player=True,
                            )
                            n_canon = dict(rw["clothing"])
                            n_active_preset = str(rw.get("active_outfit_preset") or "")
                            n_wmeta = dict(rw.get("wardrobe_meta") or {})
                        except Exception:
                            n_canon = None
                    if n_canon is None:
                        npc_wardrobe = resolve_canonical_wardrobe(n, scen_key=eff_scen, session_id=session_id)
                        u_top, u_bot = _infer_initial_undergarments_state(n, eff_scen, session_id=session_id)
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
    _init_node_id = str(
        (opening_scene.get("current_node_id") if isinstance(opening_scene, dict) else "")
        or (sess_row.get("current_node_id") if isinstance(sess_row, dict) else "")
        or ""
    ).strip()
    _init_allowed_props = resolve_node_canonical_props(session_id, _init_node_id, eff_scen) if (_init_node_id and session_id) else set()
    if opening_scene and isinstance(opening_scene, dict):
        raw_props = opening_scene.get("props") or opening_scene.get("interactive_props") or []
        if isinstance(raw_props, list):
            for p in raw_props:
                if isinstance(p, dict) and p.get("name"):
                    p_nm = str(p["name"])
                    p_st = str(p.get("state", "Present"))
                    if is_prop_allowed_for_node(p_nm, p_st, _init_allowed_props or None):
                        props[p_nm] = p_st
                elif isinstance(p, str) and p.strip():
                    p_nm = p.strip()
                    if is_prop_allowed_for_node(p_nm, "Present", _init_allowed_props or None):
                        props[p_nm] = "Present"
        elif isinstance(raw_props, dict):
            for k, v in raw_props.items():
                p_nm = str(k)[:60]
                p_st = str(v)[:100]
                if is_prop_allowed_for_node(p_nm, p_st, _init_allowed_props or None):
                    props[p_nm] = p_st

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
            state = merge_physical_state_updates(
                state,
                phys_up,
                party=party,
                scen_key=eff_scen,
                allowed_room_props=_init_allowed_props or None,
            )

    if session_id:
        db.update_session_physical_state(session_id, state)
    return state
