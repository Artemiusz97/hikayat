"""Anatomical barrier enforcement, canonical wardrobe resolution, and venue privacy/shower checks.

Belongs here: genital/chest garment barrier gating, exposure classification, wardrobe redressing, and shower room refresh.
Does not belong here: SQLite physical_state CRUD (`garments_db.py`) or gift transitions (`transitions_gifts.py`).
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple, Union

import db
from mechanics.characters.persona.core import is_male_gender
from .defaults import (
    ALL_GARMENT_SLOTS,
    COMPOSURE_COMPOSED,
    SLOT_BOTTOM,
    SLOT_FOOTWEAR,
    SLOT_LAYER_DEPTHS,
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_UNDER_TOP,
    STATE_DISHEVELED,
    STATE_DISPLACED,
    STATE_NONE,
    STATE_REMOVED,
    STATE_WORN,
    _extract_gifted_wardrobe,
    _infer_initial_undergarments_state,
)
from .garments_db import (
    _canonical_clothing_slot,
    apply_garment_transition,
    find_player_actor_key,
    normalize_garment_state,
    sync_state_dict_to_db,
)


# -----------------------------------------------------------------------------
# Garment FSM, Invariants, & Physical Mechanics
# -----------------------------------------------------------------------------

GENITAL_INTIMACY_KEYWORDS = (
    "oral", "intercourse", "sex", "penetrat", "manual", "handjob", "fingering",
    "blowjob", "cunnilingus", "straddle", "grind", "ride", "thrust", "inside",
    "groin", "penis", "vagina", "clit", "pussy", "cock", "fondle groin"
)

TRUE_PRIVATE_SUITE_KEYWORDS = (
    "bedroom", "private room", "bedchamber", "dorm", "quarters", "personal room",
    "private bath", "safehouse", "love hotel", "mirrored velvet suite",
    "rooftop jacuzzi suite", "private karaoke", "karaoke booth",
    "velvet basement salon",
)

DISCREET_DOWNGRADED_NODE_IDS: frozenset[str] = frozenset({
    "sub_cloth_fitting",
    "sub_brand_fitting",
    "sub_club_vip",
    "sub_couture_fitting",
    "sub_jazz_vip_booth",
    "sub_pipe_pool_booth",
})

_DISCREET_OVERRIDE_KEYWORDS = (
    "curtained fitting", "fitting room", "fitting lounge", "fitting suite",
    "vip booth", "mezzanine vip",
)

_PUBLIC_THRESHOLD_KEYWORDS = (
    "lobby", "front desk", "reception", "porch", "entryway", "vestibule",
    "hallway", "corridor", "courtyard", "check-in",
)

_PRIVATE_OVERNIGHT_KEYWORDS = (
    "love hotel", "mirrored luxury suite", "mirrored velvet suite",
    "rooftop jacuzzi suite", "inn room", "guest room", "guest cottage",
    "stateroom", "captain's cabin", "crew quarters", "private alcove",
    "velvet basement salon", "private karaoke", "karaoke booth",
    "hydrotherapy suite", "dressing suite",
)

_PRIVATE_EXACT_NODE_IDS: frozenset[str] = frozenset({
    "sub_love_hotel_mirrored",
    "sub_love_hotel_jacuzzi",
    "loc_nsfw_faction_hq",
    "sub_player_bedroom",
    "sub_agency_res_unit",
    "desire_room_alcove",
    "desire_room_sanctum",
    "loc_athletics_hydro_room",
    "loc_drama_dressing_room",
})

_PRIVATE_NODE_ID_PREFIXES: tuple[str, ...] = (
    "sub_npc_bed_",
    "sub_npc_res_hh_",
    "sub_agency_unit_",
    "sub_temple_cell_",
    "sub_hotel_",
)
_UNIT_CONTAINER_PRIVACY_PREFIXES: tuple[str, ...] = (
    "sub_agency_unit_",
    "sub_temple_cell_",
    "sub_npc_res_hh_",
)


def _matches_private_node_id_prefix(low_nid: str) -> bool:
    """Match private node ID prefixes while letting materialized <unit_id>__* children read their own tier."""
    if not low_nid.startswith(_PRIVATE_NODE_ID_PREFIXES):
        return False
    if "__" in low_nid and low_nid.startswith(_UNIT_CONTAINER_PRIVACY_PREFIXES):
        return False
    return True

_SECLUDED_PARENT_SUB_KEYWORDS = (
    "secluded", "booth", "alcove", "balcony", "corner", "quiet",
)

_PRIVATE_SUITE_ALL_KEYWORDS: tuple[str, ...] = TRUE_PRIVATE_SUITE_KEYWORDS + _PRIVATE_OVERNIGHT_KEYWORDS
_PRIVATE_SUITE_MATCH_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(re.escape(k) for k in sorted(_PRIVATE_SUITE_ALL_KEYWORDS, key=len, reverse=True))
    + r")(?![a-z0-9])",
    re.IGNORECASE,
)

DISCREET_SECLUDED_KEYWORDS = (
    "empty classroom", "under-stairwell", "behind gym storage", "equipment storage cage",
    "gardening tool shed", "behind vending machine", "service alley",
    "backstage prop loft", "soundproof recording booth", "clock tower belfry",
    "derelict stage wings", "pedestrian underpass", "overgrown azalea thicket",
    "secluded sea-cave", "under-pier pilings", "back-dune driftwood",
    "secluded pine cabin", "enclosed wooden boathouse", "wooded trail gazebo",
    "deep blossom alcove", "mossy cedar clearing", "shaded willow bank",
    "fitting room", "curtained fitting", "fitting lounge", "fitting suite",
    "vip booth", "mezzanine vip", "corner booth", "secluded corner", "snooker booth",
)

PRIVATE_VENUE_KEYWORDS = (
    "bedroom", "private room", "bedchamber", "chamber", "dorm", "quarters",
    "private bath", "bathhouse", "bathroom", "shower", "locker & shower",
    "tent", "secluded", "quiet spot", "isolated", "hideaway", "sanctuary",
    "secret", "personal room",
) + TRUE_PRIVATE_SUITE_KEYWORDS + DISCREET_SECLUDED_KEYWORDS


CHEST_INTIMACY_KEYWORDS = (
    "suck breast", "fondle breast", "grope breast", "kiss breast", "lick nipple",
    "suck nipple", "tease nipple", "cup breast", "bare chest", "expose breast",
)


def enforce_anatomical_barriers_on_act(clothing_dict: Dict[str, Any], act_name_or_label: str) -> Dict[str, Any]:
    """
    Invariant 9: Anatomical Barrier Guard for Genital & Chest Intimacy.
    When genital or chest intimacy succeeds, blocking worn outer / undergarment
    layers auto-shift to 'displaced' (pulled aside / lowered) if not already removed.
    """
    cloth = dict(clothing_dict or {})
    act_low = str(act_name_or_label or "").lower()

    if any(kw in act_low for kw in GENITAL_INTIMACY_KEYWORDS):
        bot_st = normalize_garment_state(str(cloth.get(SLOT_BOTTOM, "")))
        if bot_st == STATE_WORN:
            cloth = apply_garment_transition(cloth, SLOT_BOTTOM, STATE_DISPLACED)

        ubot_st = normalize_garment_state(str(cloth.get(SLOT_UNDER_BOTTOM, "")))
        if ubot_st == STATE_WORN:
            cloth = apply_garment_transition(cloth, SLOT_UNDER_BOTTOM, STATE_DISPLACED)

    is_chest_act = any(kw in act_low for kw in CHEST_INTIMACY_KEYWORDS) or (
        any(n in act_low for n in ("breast", "nipple", "bosom"))
        and any(v in act_low for v in ("kiss", "suck", "lick", "fondle", "grope", "cup", "tease", "caress", "touch", "expose", "bare"))
    )
    if is_chest_act:
        outer_st = normalize_garment_state(str(cloth.get(SLOT_OUTERWEAR, "")))
        if outer_st == STATE_WORN:
            cloth = apply_garment_transition(cloth, SLOT_OUTERWEAR, STATE_DISPLACED)

        top_st = normalize_garment_state(str(cloth.get(SLOT_TOP, "")))
        if top_st == STATE_WORN:
            cloth = apply_garment_transition(cloth, SLOT_TOP, STATE_DISPLACED)

        utop_st = normalize_garment_state(str(cloth.get(SLOT_UNDER_TOP, "")))
        if utop_st == STATE_WORN:
            cloth = apply_garment_transition(cloth, SLOT_UNDER_TOP, STATE_DISPLACED)

    return cloth


def is_actor_restrained(actor_state: Dict[str, Any]) -> bool:
    """Returns True if actor is bound, tied, handcuffed, or tethered as restrained."""
    if not actor_state or not isinstance(actor_state, dict):
        return False
    if actor_state.get("tether_type") == "restrained":
        return True
    t = str(actor_state.get("tether") or "").lower()
    return any(kw in t for kw in ("restrained", "bound", "tied", "shackled", "handcuffed", "pinned down"))


def can_actor_travel_or_dual_wield(actor_state: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Invariant 12: Restrained actors cannot travel or dual-wield weapons.
    """
    if is_actor_restrained(actor_state):
        return False, "Actor is restrained and cannot travel or wield two-handed/dual weapons."
    return True, ""


def is_private_venue(location_or_name: Union[str, Dict[str, Any]]) -> bool:
    """Returns True if location is considered private/secluded where exposure is safe."""
    if isinstance(location_or_name, dict):
        loc_type = str(location_or_name.get("type", "")).lower()
        if loc_type in ("private", "residence", "dormitory", "bedroom", "bathroom"):
            return True
        loc_tags = [str(t).lower() for t in location_or_name.get("tags", [])]
        if any(t in ("private", "secluded", "indoor_private") for t in loc_tags):
            return True
        name = str(location_or_name.get("name", "")).lower()
    else:
        name = str(location_or_name or "").lower()
    return any(kw in name for kw in PRIVATE_VENUE_KEYWORDS)


def check_venue_indecency_exposure(
    clothing_dict: Dict[str, Any],
    location_or_name: Union[str, Dict[str, Any]],
    gender: str = "female"
) -> Dict[str, Any]:
    """
    Invariant 4: Evaluates clothing exposure against the venue type.
    Exposed states in non-private venues return requires_reaction=True and gossip_topic.
    """
    cloth = clothing_dict or {}
    top_st = normalize_garment_state(str(cloth.get("top", "")))
    bot_st = normalize_garment_state(str(cloth.get("bottom", "")))
    u_top_st = normalize_garment_state(str(cloth.get("under_top", "")))
    u_bot_st = normalize_garment_state(str(cloth.get("under_bottom", "")))

    is_male = is_male_gender(gender)

    top_exposed = top_st in (STATE_REMOVED, STATE_NONE, STATE_DISPLACED) and (is_male or u_top_st in (STATE_REMOVED, STATE_NONE, STATE_DISPLACED))
    bottom_exposed = bot_st in (STATE_REMOVED, STATE_NONE, STATE_DISPLACED) and u_bot_st in (STATE_REMOVED, STATE_NONE, STATE_DISPLACED)
    underwear_only = (
        top_st in (STATE_REMOVED, STATE_NONE)
        and bot_st in (STATE_REMOVED, STATE_NONE)
        and (u_top_st in (STATE_WORN, STATE_DISHEVELED) or is_male)
        and u_bot_st in (STATE_WORN, STATE_DISHEVELED)
    )
    fully_naked = (
        top_st in (STATE_REMOVED, STATE_NONE)
        and bot_st in (STATE_REMOVED, STATE_NONE)
        and u_top_st in (STATE_REMOVED, STATE_NONE)
        and u_bot_st in (STATE_REMOVED, STATE_NONE)
    )

    is_exposed = fully_naked or bottom_exposed or (top_exposed and not is_male) or underwear_only
    private = is_private_venue(location_or_name)
    top_val = str(cloth.get("top", ""))
    bot_val = str(cloth.get("bottom", ""))
    flags_str = str(cloth.get("social_flags", [])).lower()
    is_provocative = (
        "[provocative]" in top_val.lower()
        or "[provocative]" in bot_val.lower()
        or "[dress_code_violation]" in top_val.lower()
        or "[dress_code_violation]" in bot_val.lower()
        or "provocative" in flags_str
        or "dress_code_violation" in flags_str
    )
    if not is_exposed:
        if is_provocative and not private:
            return {
                "is_exposed": False,
                "is_provocative": True,
                "requires_reaction": True,
                "exposure_type": "provocative_attire",
                "is_private_venue": private,
                "gossip_topic": "#DressCodeViolation",
            }
        return {"is_exposed": False, "is_provocative": is_provocative, "requires_reaction": False, "exposure_type": "none", "is_private_venue": private}

    exposure_type = "fully_naked" if fully_naked else ("bottomless" if bottom_exposed else ("underwear_only" if underwear_only else "topless"))

    return {
        "is_exposed": True,
        "is_provocative": is_provocative,
        "exposure_type": exposure_type,
        "is_private_venue": private,
        "requires_reaction": not private,
        "gossip_topic": "#Scandal" if fully_naked or bottom_exposed else "#Indecency",
    }


def resolve_canonical_wardrobe(
    char_or_npc: Dict[str, Any],
    scen_key: str = "fantasy",
    session_id: int = 0,
    preset_key: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Invariant 3: Three-Tier Deterministic Wardrobe Resolution.
    Resolves wardrobe from contact appearance, inventory gear, or scenario baseline.
    Returns 6-slot dictionary with slot item names and states.
    """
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
            app = {}

    _raw_race_chk = str(char_or_npc.get("race") or (char_or_npc.get("basic_info") or {}).get("race") or app.get("kitsune_form") or app.get("ghoul_form") or "").strip().lower()
    if _raw_race_chk in ("kitsune:myobu_fox", "ghoul:canid"):
        return {
            slot: {
                "slot": slot,
                "state": STATE_NONE,
                "item_name": "",
                "layer_depth": int(SLOT_LAYER_DEPTHS.get(slot, 2)),
            }
            for slot in ALL_GARMENT_SLOTS
        }
    if preset_key:
        try:
            from mechanics.characters.wardrobe.catalog import build_npc_wardrobe_presets

            bundle = build_npc_wardrobe_presets(char_or_npc, scen_key=scen_key, session_id=session_id)
            chosen_slots = (
                bundle["presets"].get(preset_key)
                or bundle["activity_kits"].get(preset_key)
                or bundle["presets"]["duty"]
            )
            p_outer = str(chosen_slots.get(SLOT_OUTERWEAR) or "").strip()
            p_utop = str(chosen_slots.get(SLOT_UNDER_TOP) or STATE_NONE)
            p_ubot = str(chosen_slots.get(SLOT_UNDER_BOTTOM) or STATE_NONE)
            return {
                SLOT_OUTERWEAR: {
                    "slot": SLOT_OUTERWEAR,
                    "state": STATE_NONE if p_outer.lower() in ("", "none") else STATE_WORN,
                    "item_name": "" if p_outer.lower() == "none" else p_outer,
                    "layer_depth": 3,
                },
                SLOT_TOP: {
                    "slot": SLOT_TOP,
                    "state": STATE_WORN,
                    "item_name": str(chosen_slots.get(SLOT_TOP) or "Clothed"),
                    "layer_depth": 2,
                },
                SLOT_BOTTOM: {
                    "slot": SLOT_BOTTOM,
                    "state": STATE_WORN,
                    "item_name": str(chosen_slots.get(SLOT_BOTTOM) or "Clothed"),
                    "layer_depth": 2,
                },
                SLOT_UNDER_TOP: {
                    "slot": SLOT_UNDER_TOP,
                    "state": STATE_NONE if "none" in p_utop.lower() else STATE_WORN,
                    "item_name": p_utop if "worn (" in p_utop.lower() else "",
                    "layer_depth": 1,
                },
                SLOT_UNDER_BOTTOM: {
                    "slot": SLOT_UNDER_BOTTOM,
                    "state": STATE_NONE if "none" in p_ubot.lower() else STATE_WORN,
                    "item_name": p_ubot if "worn (" in p_ubot.lower() else "",
                    "layer_depth": 1,
                },
                SLOT_FOOTWEAR: {
                    "slot": SLOT_FOOTWEAR,
                    "state": STATE_WORN,
                    "item_name": str(chosen_slots.get(SLOT_FOOTWEAR) or "Boots"),
                    "layer_depth": 1,
                },
            }
        except Exception:
            pass

    attire_desc = str(app.get("attire") or "")
    u_top, u_bot = _infer_initial_undergarments_state(char_or_npc, scen_key, session_id)

    # Inventory scan
    inv = char_or_npc.get("inventory") or []
    eq_outer = ""
    eq_top = ""
    eq_bot = ""
    eq_foot = ""
    if isinstance(inv, list):
        for it in inv:
            if not isinstance(it, dict):
                continue
            slot = str(it.get("slot") or "").lower()
            name = str(it.get("name") or "")
            if slot in ("outerwear", "outer top", "cloak", "robe"):
                eq_outer = name
            elif slot in ("top", "inner top", "armor"):
                eq_top = name
            elif slot == "bottom":
                eq_bot = name
            elif slot in ("footwear", "boots", "shoes"):
                eq_foot = name

    # Apply any player-gifted wearable garments (`Top`, `Bottom`, `Outerwear`, `Accessory`)
    gifted = _extract_gifted_wardrobe(char_or_npc, session_id=session_id)
    if gifted:
        if not eq_outer and gifted.get("Outerwear"):
            eq_outer = str(gifted["Outerwear"])
        if not eq_top and gifted.get("Top"):
            eq_top = str(gifted["Top"])
        if not eq_bot and gifted.get("Bottom"):
            eq_bot = str(gifted["Bottom"])
        if not eq_foot and gifted.get("Footwear"):
            eq_foot = str(gifted["Footwear"])

    # Fallback to attire description parsing if inventory empty
    if attire_desc:
        if not eq_top:
            eq_top = attire_desc
        if not eq_bot:
            eq_bot = attire_desc

    if gifted.get("Accessory") and eq_top and str(gifted["Accessory"]) not in eq_top:
        eq_top = f"{eq_top} (wearing {gifted['Accessory']})"

    if not eq_top and not eq_bot and not attire_desc and any(
        char_or_npc.get(k) for k in ("role", "clique", "faction_id", "club", "grade", "social_role_type", "is_student", "is_special_agent")
    ):
        try:
            from mechanics.characters.wardrobe.catalog import build_npc_wardrobe_presets

            duty_fb = build_npc_wardrobe_presets(char_or_npc, scen_key=scen_key, session_id=session_id)["presets"]["duty"]
            eq_outer = eq_outer or ("" if str(duty_fb.get(SLOT_OUTERWEAR, "")).lower() == "none" else str(duty_fb.get(SLOT_OUTERWEAR) or ""))
            eq_top = str(duty_fb.get(SLOT_TOP) or "Clothed")
            eq_bot = str(duty_fb.get(SLOT_BOTTOM) or "Clothed")
            eq_foot = eq_foot or str(duty_fb.get(SLOT_FOOTWEAR) or "Boots")
        except Exception:
            pass

    top_name = eq_top or "Clothed"
    bot_name = eq_bot or "Clothed"
    foot_name = eq_foot or "Boots"
    outer_name = eq_outer or ""

    wardrobe = {
        SLOT_OUTERWEAR: {
            "slot": SLOT_OUTERWEAR,
            "state": STATE_WORN if outer_name else STATE_NONE,
            "item_name": outer_name,
            "layer_depth": 3,
        },
        SLOT_TOP: {
            "slot": SLOT_TOP,
            "state": STATE_WORN,
            "item_name": top_name,
            "layer_depth": 2,
        },
        SLOT_BOTTOM: {
            "slot": SLOT_BOTTOM,
            "state": STATE_WORN,
            "item_name": bot_name,
            "layer_depth": 2,
        },
        SLOT_UNDER_TOP: {
            "slot": SLOT_UNDER_TOP,
            "state": STATE_NONE if "none" in u_top.lower() else STATE_WORN,
            "item_name": u_top if "worn (" in u_top.lower() else "",
            "layer_depth": 1,
        },
        SLOT_UNDER_BOTTOM: {
            "slot": SLOT_UNDER_BOTTOM,
            "state": STATE_NONE if "none" in u_bot.lower() else STATE_WORN,
            "item_name": u_bot if "worn (" in u_bot.lower() else "",
            "layer_depth": 1,
        },
        SLOT_FOOTWEAR: {
            "slot": SLOT_FOOTWEAR,
            "state": STATE_WORN,
            "item_name": foot_name,
            "layer_depth": 1,
        },
    }
    return wardrobe


def redress_actor_to_canonical(
    clothing_dict: Dict[str, Any],
    canonical_outfit: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Invariant 2 & 3: Contextual Redressing.
    Restores garment slots from canonical wardrobe snapshot without reverting to generic 'Clothed'.
    """
    cloth = dict(clothing_dict or {})
    if not canonical_outfit:
        cloth[SLOT_TOP] = STATE_WORN
        cloth[SLOT_BOTTOM] = STATE_WORN
        cloth[SLOT_FOOTWEAR] = STATE_WORN
        if "none" not in str(cloth.get(SLOT_UNDER_TOP, "")).lower():
            cloth[SLOT_UNDER_TOP] = STATE_WORN
        if "none" not in str(cloth.get(SLOT_UNDER_BOTTOM, "")).lower():
            cloth[SLOT_UNDER_BOTTOM] = STATE_WORN
        return cloth

    for slot, data in canonical_outfit.items():
        c_slot = _canonical_clothing_slot(slot)
        if isinstance(data, dict):
            st = data.get("state", STATE_WORN)
            nm = data.get("item_name", "")
        else:
            raw_s = str(data or "")
            st = normalize_garment_state(raw_s)
            m = re.search(r"\((.*?)\)", raw_s)
            nm = m.group(1).strip() if m else ""
            if not nm and st == STATE_WORN and raw_s.lower() not in (STATE_WORN, "clothed"):
                nm = raw_s
        if st == STATE_NONE and nm and str(nm).strip().lower().startswith("none"):
            cloth[c_slot] = nm
        else:
            cloth[c_slot] = f"{st} ({nm})" if nm and st != STATE_WORN else (nm or st)

    return cloth


def is_shower_or_locker_location(location_str: str = "", node_id: str = "") -> bool:
    """Returns True if the node or location is an athletic Locker & Shower Room."""
    probe = f"{node_id} {location_str}".lower()
    return any(k in probe for k in (
        "loc_male_shower_room", "loc_female_shower_room",
        "men's locker & shower", "women's locker & shower",
        "locker & shower room", "tiled shower stalls", "wooden locker benches",
    ))


def classify_venue_privacy_tier(
    location_str: str = "",
    node_id: str = "",
    session_id: int = 0,
    *,
    node: Optional[Dict[str, Any]] = None,
    state_meta: Optional[Dict[str, Any]] = None,
) -> str:
    """Classify a room/location into one of 3 canonical privacy tiers: 'private' | 'discreet' | 'public'."""
    eff_node = node if isinstance(node, dict) else None
    eff_nid = str(node_id or (eff_node.get("node_id") if eff_node else "") or "").strip()
    if eff_node is None and session_id and (eff_nid or location_str):
        try:
            lookup_nid = eff_nid or (db.resolve_node_id_from_location(session_id, location_str) or "")
            if lookup_nid:
                eff_nid = str(lookup_nid).strip()
                fetched = db.get_world_node(session_id, eff_nid)
                if isinstance(fetched, dict):
                    eff_node = fetched
        except Exception:
            pass

    eff_meta: Dict[str, Any] = {}
    if isinstance(state_meta, dict):
        eff_meta = state_meta
    elif eff_node and eff_node.get("state_json"):
        raw_sj = eff_node["state_json"]
        if isinstance(raw_sj, dict):
            eff_meta = raw_sj
        elif isinstance(raw_sj, str) and raw_sj.strip().startswith("{"):
            try:
                parsed = json.loads(raw_sj)
                if isinstance(parsed, dict):
                    eff_meta = parsed
            except Exception:
                eff_meta = {}

    low_nid = eff_nid.lower()
    node_name = str((eff_node or {}).get("name") or "")
    probe = f"{eff_nid} {location_str} {node_name}".lower()
    node_type_up = str((eff_node or {}).get("node_type") or "").strip().upper()
    eff_space_role = (
        str((eff_node or {}).get("space_role") or eff_meta.get("space_role") or "").strip().lower()
        if (not node_type_up or node_type_up == "ROOM")
        else ""
    )
    priv_lvl = str((eff_node or {}).get("privacy_level") or eff_meta.get("privacy_level") or "").strip().lower()
    is_alcove_discreet = (
        eff_space_role == "alcove"
        and priv_lvl != "private"
        and not bool(eff_meta.get("is_private_intimate"))
    )

    # Rule A: Downgraded fitting rooms & VIP booths (highest precedence over legacy DB flags)
    if low_nid in DISCREET_DOWNGRADED_NODE_IDS or any(k in probe for k in _DISCREET_OVERRIDE_KEYWORDS):
        return "discreet"

    # Rule B: Public threshold exclusion (lobbies, porches, corridors never misclassify as private)
    is_meta_discreet = bool(eff_meta.get("is_discreet") or (eff_node or {}).get("is_discreet"))
    if any(k in probe for k in _PUBLIC_THRESHOLD_KEYWORDS) and not is_meta_discreet and not is_alcove_discreet:
        return "public"

    # Rule C: True 'private' tier (0% witness risk)
    # Strip 'headquarters'/'quartermaster' before keyword matching so HQ rooms never misclassify as private 'quarters'.
    # For materialized unit children, match suite keywords strictly against the leaf room name so parent unit
    # titles (e.g. legacy "Shared Residence Quarters") never coerce living rooms/kitchens/patios to 'private'.
    is_unit_child_privacy_room = (
        "__" in low_nid
        and (
            low_nid.startswith(_UNIT_CONTAINER_PRIVACY_PREFIXES)
            or low_nid.startswith("sub_npc_res_")
        )
    )
    priv_src = (
        (node_name or location_str.rsplit("➔", 1)[-1].strip()).lower()
        if is_unit_child_privacy_room
        else probe
    )
    priv_probe = re.sub(r"\b(?:headquarters|quartermaster|quarterstaff)\b", "", priv_src)
    if (
        low_nid in _PRIVATE_EXACT_NODE_IDS
        or low_nid.startswith(("sub_love_hotel_mirrored__", "sub_love_hotel_jacuzzi__"))
        or _matches_private_node_id_prefix(low_nid)
        or low_nid.endswith("_bedroom")
        or bool(eff_meta.get("is_private_intimate"))
        or priv_lvl == "private"
        or bool(_PRIVATE_SUITE_MATCH_RE.search(priv_probe))
    ):
        return "private"

    parent_node_cached: Optional[Dict[str, Any]] = None
    parent_node_loaded = False
    if eff_nid and session_id and (eff_node or {}).get("parent_id"):
        try:
            fetched_parent = db.get_world_node(session_id, str(eff_node["parent_id"]))
            parent_node_loaded = True
            if isinstance(fetched_parent, dict):
                parent_node_cached = fetched_parent
        except Exception:
            parent_node_loaded = True
            parent_node_cached = None

    if isinstance(parent_node_cached, dict) and str(parent_node_cached.get("node_type") or "").upper() == "ROOM":
        anc_cursor: Optional[Dict[str, Any]] = parent_node_cached
        seen_anc_ids: set[str] = {eff_nid}
        for _ in range(4):
            if not isinstance(anc_cursor, dict):
                break
            anc_id = str(anc_cursor.get("node_id") or "").strip()
            if not anc_id or anc_id in seen_anc_ids:
                break
            seen_anc_ids.add(anc_id)
            if str(anc_cursor.get("node_type") or "").upper() != "ROOM":
                break
            anc_raw_sj = anc_cursor.get("state_json")
            anc_st: dict[str, Any] = {}
            if isinstance(anc_raw_sj, dict):
                anc_st = anc_raw_sj
            elif isinstance(anc_raw_sj, str) and anc_raw_sj.strip().startswith("{"):
                try:
                    parsed_anc = json.loads(anc_raw_sj)
                    if isinstance(parsed_anc, dict):
                        anc_st = parsed_anc
                except Exception:
                    anc_st = {}
            anc_role = str(anc_cursor.get("space_role") or anc_st.get("space_role") or "room").strip().lower()
            if anc_role in ("unit", "wing"):
                if anc_id.lower() in ("sub_love_hotel_mirrored", "sub_love_hotel_jacuzzi") or bool(anc_st.get("suite_fee")):
                    return "private"
                break
            next_pid = str(anc_cursor.get("parent_id") or "").strip()
            if not next_pid or next_pid in seen_anc_ids:
                break
            try:
                next_anc = db.get_world_node(session_id, next_pid)
                anc_cursor = next_anc if isinstance(next_anc, dict) else None
            except Exception:
                break

    # Rule D: 'discreet' tier (secluded booths/alcoves/wings inside wider facilities)
    is_nested_secluded = False
    if session_id and eff_node and eff_node.get("parent_id") and any(k in probe for k in _SECLUDED_PARENT_SUB_KEYWORDS):
        try:
            p_node = parent_node_cached if parent_node_loaded else db.get_world_node(session_id, str(eff_node["parent_id"]))
            is_nested_secluded = bool(p_node and str(p_node.get("node_type") or "").upper() == "ROOM")
        except Exception:
            is_nested_secluded = False
    if (
        is_meta_discreet
        or is_alcove_discreet
        or priv_lvl in ("discreet", "semi_private")
        or any(k in probe for k in DISCREET_SECLUDED_KEYWORDS)
        or is_nested_secluded
    ):
        return "discreet"

    return "public"


def is_private_intimate_venue(
    location_str: str = "",
    node_id: str = "",
    session_id: int = 0,
    player_gender: str = "",
    is_undressing_or_showering_only: bool = False,
) -> bool:
    """
    Returns True when the room guarantees 0% passerby/witness exposure risk:
    - Personal bedrooms, private baths, Love Hotel suites (`sub_love_hotel_mirrored`, `sub_love_hotel_jacuzzi`),
      Private Karaoke Booths, Velvet Basement Salon (`loc_nsfw_faction_hq`),
      or any world_node flagged `"is_private_intimate": true` (excluding downgraded discreet booths/fitting rooms).
    - Also returns True when undressing/washing inside the player's own-gender Shower Room.
    """
    probe = f"{node_id} {location_str}".lower()
    if is_undressing_or_showering_only and is_shower_or_locker_location(location_str, node_id):
        g_low = str(player_gender or "").strip().lower()
        is_female_room = any(k in probe for k in ("loc_female_shower_room", "women's locker", "sub_female_"))
        is_male_room = (not is_female_room) and any(k in probe for k in ("loc_male_shower_room", "men's locker", "sub_male_"))
        if (is_male_room and g_low == "male") or (is_female_room and g_low == "female"):
            return True
    return classify_venue_privacy_tier(
        location_str=location_str,
        node_id=node_id,
        session_id=session_id,
    ) == "private"


def is_discreet_venue(location_str: str = "", node_id: str = "", session_id: int = 0) -> bool:
    """Returns True if the room classifies as a 'discreet' secluded spot (8% thrill risk)."""
    return classify_venue_privacy_tier(
        location_str=location_str,
        node_id=node_id,
        session_id=session_id,
    ) == "discreet"


def stage_shower_room_actors(
    state: Dict[str, Any],
    session_id: int = 0,
    location_str: str = "",
    node_id: str = "",
    npc_records: Optional[List[Dict[str, Any]]] = None,
    seed: int = 0,
) -> Dict[str, Any]:
    """
    Stages scheduled/ambient athletes inside `Men's` / `Women's Locker & Shower Room`
    with `is_wet=1`, damp hair, and towel-wrapped or mid-change physical states.
    """
    if not isinstance(state, dict) or not is_shower_or_locker_location(location_str, node_id):
        return state
    actors = dict(state.get("actors") or {})
    records = list(npc_records or [])
    changed = False
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict) or not rec.get("name"):
            continue
        n_name = str(rec["name"]).strip()
        n_gender = str(rec.get("gender") or "female").strip().lower()
        is_male = (n_gender == "male")
        variant = (sum(ord(c) for c in f"{session_id}:{n_name}:{seed}") + idx) % 3
        if variant == 0:
            cloth = {
                SLOT_OUTERWEAR: "none",
                SLOT_TOP: "displaced (Wrapped bath towel)" if not is_male else "removed",
                SLOT_BOTTOM: "displaced (Wrapped bath towel)",
                SLOT_UNDER_TOP: "None (N/A)" if is_male else "removed",
                SLOT_UNDER_BOTTOM: "removed",
                SLOT_FOOTWEAR: "Shower slippers",
            }
            posture = "Standing by wooden locker bench drying damp hair with a towel"
        elif variant == 1:
            cloth = {
                SLOT_OUTERWEAR: "none",
                SLOT_TOP: "removed" if is_male else "disheveled (Unbuttoned athletic jersey)",
                SLOT_BOTTOM: "Athletic shorts",
                SLOT_UNDER_TOP: "None (N/A)" if is_male else "Worn (Sports bra)",
                SLOT_UNDER_BOTTOM: "Worn",
                SLOT_FOOTWEAR: "Sneakers",
            }
            posture = "Mid-change beside an open athletic locker"
        else:
            cloth = {
                SLOT_OUTERWEAR: "none",
                SLOT_TOP: "Damp practice tee",
                SLOT_BOTTOM: "Track warm-up pants",
                SLOT_UNDER_TOP: "None (N/A)" if is_male else "Worn",
                SLOT_UNDER_BOTTOM: "Worn",
                SLOT_FOOTWEAR: "Sneakers",
            }
            posture = "Towel slung around neck after rinsing off in the shower stalls"

        existing = dict(actors.get(n_name) or {})
        existing.update({
            "actor_type": "npc",
            "posture": posture,
            "holding": existing.get("holding") or "Gym towel",
            "clothing": cloth,
            "stance": "Relaxed",
            "composure": COMPOSURE_COMPOSED,
            "is_wet": 1,
            "is_bloodied": 0,
        })
        if "canonical_outfit" not in existing:
            w = resolve_canonical_wardrobe(rec, session_id=session_id)
            existing["canonical_outfit"] = {
                SLOT_OUTERWEAR: w[SLOT_OUTERWEAR]["item_name"] or "none",
                SLOT_TOP: w[SLOT_TOP]["item_name"] or "Clothed",
                SLOT_BOTTOM: w[SLOT_BOTTOM]["item_name"] or "Clothed",
                SLOT_UNDER_TOP: "None (N/A)" if is_male else "Worn",
                SLOT_UNDER_BOTTOM: "Worn",
                SLOT_FOOTWEAR: "Worn",
            }
        actors[n_name] = existing
        changed = True

    if changed:
        state["actors"] = actors
        if session_id:
            try:
                db.update_session_physical_state(session_id, state)
                sync_state_dict_to_db(session_id, state)
            except Exception:
                pass
    return state


def apply_player_shower_refresh(
    session_id: int,
    party: Optional[list] = None,
    action_text: str = "",
    location_str: str = "",
    node_id: str = "",
    player_gender: str = "",
) -> Dict[str, Any]:
    """
    Functional wash-up / shower composure reset:
    When the player showers or washes up in their own-gender Shower Room (or a private bath /
    bedroom / Love Hotel Jacuzzi Suite), resets player `composure` from `disheveled` /
    `exhausted` / `flustered` / `shaken` back to `COMPOSURE_COMPOSED`, clears `is_bloodied`,
    and restores fresh equipped attire.
    """
    act_low = str(action_text or "").lower()
    wash_cues = ("shower", "wash up", "rinse off", "freshen up", "wash off", "take a bath", "clean up")
    if not any(cue in act_low for cue in wash_cues):
        return {"refreshed": False}

    probe = f"{node_id} {location_str}".lower()
    in_own_shower = False
    if is_shower_or_locker_location(location_str, node_id):
        g_low = str(player_gender or "").strip().lower()
        is_female_room = any(k in probe for k in ("loc_female_shower_room", "women's locker", "sub_female_"))
        is_male_room = (not is_female_room) and any(k in probe for k in ("loc_male_shower_room", "men's locker", "sub_male_"))
        if not g_low or (is_male_room and g_low == "male") or (is_female_room and g_low == "female"):
            in_own_shower = True

    _PRIVATE_BATH_TOKENS = (
        "bedroom", "private bath", "jacuzzi", "bathhouse", "onsen", "restroom",
        "bathroom", "washroom", "ensuite_bath", "spa_bath", "hinoki_bath",
        "bath_spring", "mirrored shower", "soaking bath",
    )
    in_private_bath = any(k in probe for k in _PRIVATE_BATH_TOKENS)
    if not (in_own_shower or in_private_bath) and session_id and node_id:
        try:
            b_node = db.get_world_node(session_id, node_id)
            if isinstance(b_node, dict) and b_node.get("name"):
                probe = f"{probe} {str(b_node['name']).lower()}"
                in_private_bath = any(k in probe for k in _PRIVATE_BATH_TOKENS)
        except Exception:
            pass
    if not (in_own_shower or in_private_bath):
        return {"refreshed": False}

    state = db.get_session_physical_state(session_id) if session_id else {}
    if not isinstance(state, dict) or not state.get("actors"):
        return {"refreshed": False}

    from .transitions_gifts import restore_equipped_outfit

    state = restore_equipped_outfit(state, party or [], session_id=session_id)
    actors = state.get("actors") or {}
    p_key = find_player_actor_key(actors, party=party, session_id=session_id)
    if not p_key or p_key not in actors:
        return {"refreshed": False}

    old_comp = str(actors[p_key].get("composure") or COMPOSURE_COMPOSED)
    actors[p_key]["composure"] = COMPOSURE_COMPOSED
    actors[p_key]["is_bloodied"] = 0
    actors[p_key]["is_wet"] = 0
    actors[p_key]["in_refractory"] = 0
    actors[p_key]["posture"] = "Freshly showered and composed"
    state["actors"] = actors
    if session_id:
        try:
            db.update_session_physical_state(session_id, state)
            sync_state_dict_to_db(session_id, state)
        except Exception:
            pass
    return {
        "refreshed": True,
        "actor": p_key,
        "old_composure": old_comp,
        "new_composure": COMPOSURE_COMPOSED,
    }
