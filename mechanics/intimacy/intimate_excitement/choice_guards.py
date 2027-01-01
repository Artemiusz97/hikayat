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


_GENERIC_GARMENT_LABELS = frozenset({
    "clothed", "worn", "on", "dressed", "yes", "true", "default",
    "disheveled", "rumpled", "messy", "loosened",
})

_UNBLOCKED_GARMENT_STATES = (
    "none", "n/a", "commando", "bra-less", "braless", "free", "bare", "naked",
    "off", "removed", "stripped", "displaced", "pulled down", "pulled aside",
    "pushed aside", "aside", "lowered",
)

_ACT_READABLE_DESC: Dict[str, str] = {
    "oral_give": "player giving oral to partner",
    "oral_receive": "partner giving oral to player",
    "oral_mutual": "mutual oral intimacy",
    "manual_give": "player stimulating partner by hand",
    "manual_receive": "partner stimulating player by hand",
    "manual_mutual": "mutual manual intimacy",
    "penetrative": "penetrative intercourse",
    "intercourse": "penetrative intercourse",
    "anal_give": "player giving anal intimacy",
    "anal_receive": "partner giving anal intimacy to player",
    "anal_mutual": "mutual anal intimacy",
    "self_pleasure_player": "player touching themselves",
    "self_pleasure_partner": "partner touching themselves while watched",
    "self_pleasure_mutual": "mutual self-pleasure while watching each other",
}

_POSITION_TRANSITION_VERBS = (
    "rise", "sit up", "pull back", "trade places", "switch", "swap", "shift",
    "lean back", "guide her head", "guide his head", "guide their head",
    "draw her up", "draw him up", "lift ", "move ", "reposition", "climb",
    "roll ", "turn ",
)


def determine_clothing_exposure_roles(act_type: str) -> tuple[bool, bool]:
    """Return `(expose_player_lower, expose_partner_lower)` for an intimate act code."""
    act_norm = str(act_type or "").strip().lower()
    if act_norm in ("oral_give", "manual_give", "self_pleasure_partner"):
        return (False, True)
    if act_norm in ("oral_receive", "manual_receive", "self_pleasure_player"):
        return (True, False)
    if act_norm in (
        "penetrative", "intercourse", "anal_give", "anal_receive",
        "anal_mutual", "oral_mutual", "manual_mutual", "self_pleasure_mutual",
    ):
        return (True, True)
    return (False, False)


def _strip_worn_wrapper(label: str) -> str:
    txt = str(label or "").strip()
    m = re.match(r"^(?:worn|clothed|on)\s*\((.+)\)\s*$", txt, flags=re.I)
    if m:
        return m.group(1).strip()
    return txt


def extract_blocking_garment_label(
    raw_val: Any,
    slot: str,
    canonical_outfit: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Return the human-readable blocking garment name if `slot` is still worn, else `None`."""
    item_name = ""
    state_str = ""
    if isinstance(raw_val, dict):
        state_str = str(raw_val.get("state") or "").strip().lower()
        item_name = str(raw_val.get("item_name") or raw_val.get("item") or raw_val.get("name") or "").strip()
        if state_str and any(tok in state_str for tok in _UNBLOCKED_GARMENT_STATES):
            return None
        if not state_str and not item_name:
            return None
        raw_check = state_str or item_name.lower()
    elif isinstance(raw_val, str):
        stripped = raw_val.strip()
        if not stripped:
            return None
        raw_check = stripped.lower()
        item_name = stripped
    else:
        return None

    if any(tok in raw_check for tok in _UNBLOCKED_GARMENT_STATES):
        return None

    clean_name = _strip_worn_wrapper(item_name)
    if not clean_name or clean_name.lower() in _GENERIC_GARMENT_LABELS:
        canon_val = ""
        if isinstance(canonical_outfit, dict):
            raw_canon = canonical_outfit.get(slot)
            if isinstance(raw_canon, dict):
                canon_val = str(raw_canon.get("item_name") or raw_canon.get("item") or raw_canon.get("name") or "").strip()
            elif isinstance(raw_canon, str):
                canon_val = raw_canon.strip()
        canon_clean = _strip_worn_wrapper(canon_val)
        if (
            canon_clean
            and canon_clean.lower() not in _GENERIC_GARMENT_LABELS
            and not any(tok in canon_clean.lower() for tok in _UNBLOCKED_GARMENT_STATES)
        ):
            return canon_clean
        return {
            "outerwear": "outerwear",
            "top": "top",
            "under_top": "bra",
            "bottom": "pants/bottoms",
            "under_bottom": "underwear",
        }.get(slot, "clothing")

    if any(tok in clean_name.lower() for tok in _UNBLOCKED_GARMENT_STATES):
        return None
    return clean_name


def has_blocking_lower_garment(
    clothing: Optional[Dict[str, Any]],
    canonical_outfit: Optional[Dict[str, Any]] = None,
) -> bool:
    """Return True if an actor still has a worn `bottom` or `under_bottom` garment."""
    if not isinstance(clothing, dict):
        return False
    return bool(
        extract_blocking_garment_label(clothing.get("bottom"), "bottom", canonical_outfit)
        or extract_blocking_garment_label(clothing.get("under_bottom"), "under_bottom", canonical_outfit)
    )


def format_clothing_barrier_directive(newly_displaced_by_actor: Dict[str, List[str]]) -> str:
    """Build a Zone-3 directive mandating narration of newly displaced garments before bare contact."""
    parts: List[str] = []
    for actor_name, items in (newly_displaced_by_actor or {}).items():
        clean_items = [str(it).strip() for it in (items or []) if str(it).strip()]
        if actor_name and clean_items:
            parts.append(f"{actor_name}: {', '.join(clean_items)}")
    if not parts:
        return ""
    return (
        "[CLOTHING BARRIER & UNDRESSING DIRECTIVE]: The following garments were STILL WORN prior to this action "
        f"({'; '.join(parts)}). You MUST explicitly narrate unfastening, pulling down, lifting, pushing aside, or removing "
        "these specific garments FIRST before any bare-skin, oral, manual-genital, or penetrative contact occurs. "
        "Never skip straight to bare contact as if they were already off, and never invent underwear for any actor who is Commando or bare."
    )


def format_clothing_redress_directive(restored_by_actor: Dict[str, List[str]]) -> str:
    """Build a Zone-3 directive mandating narration of garments being straightened or put back on."""
    parts: List[str] = []
    for actor_name, items in (restored_by_actor or {}).items():
        clean_items = [str(it).strip() for it in (items or []) if str(it).strip()]
        if actor_name and clean_items:
            parts.append(f"{actor_name}: {', '.join(clean_items)}")
    if not parts:
        return ""
    return (
        "[CLOTHING CHANGE DIRECTIVE — REDRESSING]: The following garments are being straightened or put back on "
        f"({'; '.join(parts)}). You MUST explicitly describe each character adjusting, fastening, or putting those specific garments back on."
    )


def format_micro_spatial_transition_directive(
    prev_act: str,
    new_act: str,
    player_name: str,
    partner_name: str,
    prev_player_posture: str = "",
    prev_partner_posture: str = "",
) -> str:
    """Build a Zone-3 directive requiring explicit physical repositioning when intimate acts switch."""
    prev_desc = _ACT_READABLE_DESC.get(str(prev_act or "").strip().lower(), str(prev_act or "").replace("_", " "))
    new_desc = _ACT_READABLE_DESC.get(str(new_act or "").strip().lower(), str(new_act or "").replace("_", " "))
    posture_bits: List[str] = []
    if prev_player_posture:
        posture_bits.append(f"{player_name} was {prev_player_posture}")
    if prev_partner_posture:
        posture_bits.append(f"{partner_name} was {prev_partner_posture}")
    posture_ctx = f" ({'; '.join(posture_bits)})" if posture_bits else ""
    return (
        f"[MICRO-SPATIAL & POSTURE TRANSITION DIRECTIVE]: The scene is shifting from '{prev_desc}'{posture_ctx} "
        f"to '{new_desc}'. You MUST narrate the intermediate physical repositioning step-by-step "
        "(lifting up, pulling back, rolling, or trading who is kneeling vs reclining) BEFORE beginning the new act. "
        "Do NOT instantaneously teleport characters between giving/receiving roles or opposite positions."
    )


_SURFACE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("silk futon", "silk futon"),
    ("futon", "futon"),
    ("canopy bed", "canopy bed"),
    ("plush bed", "plush bed"),
    ("bed", "bed"),
    ("banquette", "velvet banquette"),
    ("chaise", "velvet chaise"),
    ("bath", "steaming bath edge"),
    ("onsen", "steaming bath edge"),
    ("tatami", "tatami"),
    ("couch", "couch"),
    ("sofa", "sofa"),
    ("desk", "desk"),
    ("bench", "bench"),
    ("table", "table"),
    ("wall", "wall"),
)

_OUTER_UNDRESS_WORDS = ("coat", "jacket", "cardigan", "obi", "robe", "haori", "blazer", "sweater", "cloak", "hoodie", "outerwear")
_TOP_UNDRESS_WORDS = ("shirt", "blouse", "top", "yukata", "dress", "tunic", "kimono", "bodice", "camisole", "tank")
_UNDER_TOP_UNDRESS_WORDS = ("bra", "bustier", "corset", "bralette")
_BOTTOM_UNDRESS_WORDS = ("pants", "slacks", "trousers", "skirt", "shorts", "jeans", "bottoms", "leggings", "hakama")
_UNDER_BOTTOM_UNDRESS_WORDS = ("panties", "briefs", "underwear", "boxers", "thong", "knickers", "lingerie")
_GLOVES_UNDRESS_WORDS = ("gloves", "glove", "gauntlets", "gauntlet", "mitts", "mittens")
_FOOTWEAR_UNDRESS_WORDS = ("boots", "boot", "shoes", "shoe", "sneakers", "heels", "sandals", "socks", "stockings", "slippers")
_HEAD_UNDRESS_WORDS = ("helmet", "hat", "cap", "hood", "helm", "beanie", "beret", "circlet", "headgear")
_FACE_UNDRESS_WORDS = ("mask", "visor", "goggles", "respirator", "glasses", "spectacles", "blindfold")
_FULL_STRIP_PHRASES = ("strip everything", "strip completely", "strip bare", "strip naked", "all clothes", "undress completely", "naked", "nude")


SCENE_POSITION_POSTURE_MAP: Dict[str, tuple[str, str]] = {
    "oral_give_kneeling": ("Kneeling between thighs", "Lying on back"),
    "oral_receive_kneeling": ("Lying on back", "Kneeling between thighs"),
    "oral_69": ("Lying head-to-foot", "Lying head-to-foot"),
    "manual_give": ("Leaning close beside partner", "Lying on back"),
    "manual_receive": ("Lying on back", "Leaning close beside partner"),
    "missionary": ("Leaning over partner", "Lying on back"),
    "cowgirl": ("Lying on back", "Straddling lap"),
    "from_behind": ("Kneeling behind partner", "On hands and knees"),
    "spooning": ("Lying on side behind partner", "Lying on side pressed back"),
    "anal_from_behind": ("Kneeling behind partner", "On hands and knees"),
    "seated_lap": ("Seated upright", "Straddling lap"),
    "reclining_foreplay": ("Reclining close", "Reclining close"),
    "embrace_standing": ("Standing close", "Standing close"),
    "aftercare_cuddle": ("Resting in embrace", "Resting close in embrace"),
}

_SURFACE_BEARING_POSITIONS = frozenset({
    "oral_give_kneeling",
    "oral_receive_kneeling",
    "oral_69",
    "manual_give",
    "manual_receive",
    "missionary",
    "cowgirl",
    "from_behind",
    "spooning",
    "anal_from_behind",
    "reclining_foreplay",
    "aftercare_cuddle",
})


def sync_actor_postures_from_scene_position(
    physical_state: Dict[str, Any],
    scene_position: str,
    *,
    player_key: str,
    partner_key: str,
    contact_surface: str = "",
    respect_meta_actors: Optional[set[str]] = None,
) -> None:
    """Sync primary player and partner postures from canonical `scene_position`, preserving `@@META pose:` overrides."""
    if not isinstance(physical_state, dict):
        return
    pos_key = str(scene_position or "").strip().lower()
    pair = SCENE_POSITION_POSTURE_MAP.get(pos_key)
    if pair is None:
        return
    actors = physical_state.get("actors")
    if not isinstance(actors, dict):
        return
    skip_low = {str(k or "").strip().lower() for k in (respect_meta_actors or set()) if str(k or "").strip()}
    surface = str(contact_surface or "").strip()
    append_surface = bool(surface and pos_key in _SURFACE_BEARING_POSITIONS)

    def _apply_one(actor_key: str, base_posture: str) -> None:
        if not actor_key:
            return
        if actor_key.strip().lower() in skip_low:
            return
        entry = actors.get(actor_key)
        if not isinstance(entry, dict):
            return
        # Check entry key or display name against respect_meta_actors
        entry_name_low = str(entry.get("actor_name") or entry.get("name") or "").strip().lower()
        if entry_name_low and entry_name_low in skip_low:
            return
        entry["posture"] = f"{base_posture} on {surface}" if append_surface else base_posture
        entry["posture_qualifier"] = ""

    _apply_one(str(player_key or ""), pair[0])
    _apply_one(str(partner_key or ""), pair[1])


def resolve_scene_position(
    act_type: str,
    action_str: str = "",
    prev_position: str = "",
) -> str:
    """Resolve a canonical micro-spatial `scene_position` key from act type and action text."""
    act_norm = str(act_type or "").strip().lower()
    txt = str(action_str or "").strip().lower().replace("_", " ")
    if act_norm in ("none", "foreplay_nongenital", ""):
        from mechanics.characters.physical_state.continuity import resolve_posture_shift_from_action

        ps = resolve_posture_shift_from_action(action_str)
        if ps is not None:
            canon_pos = ps[0]
            if canon_pos == "standing":
                return "embrace_standing"
            if canon_pos == "seated":
                return "seated_lap" if "lap" in txt else ""
            if canon_pos == "lying":
                return "reclining_foreplay"
            if canon_pos == "kneeling":
                return prev_position if "oral" in str(prev_position or "") else ""
    if any(k in txt for k in ("69", "mutual oral")):
        return "oral_69"
    if act_norm == "oral_mutual":
        return "oral_69"
    if act_norm == "oral_give":
        return "oral_give_kneeling"
    if act_norm == "oral_receive":
        return "oral_receive_kneeling"
    if act_norm == "manual_give":
        return "manual_give"
    if act_norm == "manual_receive":
        return "manual_receive"
    if act_norm in ("anal_give", "anal_receive"):
        return "anal_from_behind" if ("behind" in txt or "doggy" in txt or not prev_position) else prev_position
    if act_norm in ("penetrative", "intercourse"):
        if any(k in txt for k in ("cowgirl", "ride", "riding", "on top", "above you")):
            return "cowgirl"
        if any(k in txt for k in ("from behind", "doggy", "hands and knees", "bent over")):
            return "from_behind"
        if any(k in txt for k in ("spoon", "from the side", "on your side")):
            return "spooning"
        if any(k in txt for k in ("missionary", "chest-to-chest", "chest to chest", "between her thighs", "between his thighs")):
            return "missionary"
        if prev_position in ("missionary", "cowgirl", "from_behind", "spooning"):
            return prev_position
        return "missionary"
    if act_norm in ("aftercare", "cuddle"):
        return "aftercare_cuddle"
    if any(k in txt for k in ("onto your lap", "into your lap", "in your lap", "straddl")):
        return "seated_lap"
    if any(k in txt for k in ("lie back", "lay down", "on the bed", "on the futon", "supine", "reclin")):
        return "reclining_foreplay"
    if act_norm == "foreplay_nongenital":
        if prev_position in ("seated_lap", "reclining_foreplay", "embrace_standing"):
            return prev_position
        return "embrace_standing"
    return str(prev_position or "")


def resolve_contact_surface(
    location: str = "",
    focal_point: str = "",
    props: Optional[Dict[str, Any]] = None,
    prev_surface: str = "",
) -> str:
    """Resolve a concise grounded contact surface label from scene location, focal point, or props."""
    primary_hay = f"{focal_point or ''} {location or ''}".lower()
    for needle, label in _SURFACE_PATTERNS:
        if needle in primary_hay:
            return label
    if isinstance(props, dict) and props:
        prop_hay = " ".join(str(k or "") for k in props.keys()).lower()
        for needle, label in _SURFACE_PATTERNS:
            if needle in prop_hay:
                return label
    return str(prev_surface or "")


def extract_worn_garment_summary(
    clothing: Optional[Dict[str, Any]],
    canonical_outfit: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Return `{slot: readable_garment_name}` for still-worn layers (omitting Commando/Bra-less/Removed/Displaced)."""
    out: Dict[str, str] = {}
    if not isinstance(clothing, dict):
        return out
    for slot in ("outerwear", "top", "bottom", "under_top", "under_bottom"):
        lbl = extract_blocking_garment_label(clothing.get(slot), slot, canonical_outfit)
        if lbl:
            out[slot] = lbl
    return out


def _set_garment_slot_state(clothing: Dict[str, Any], slot: str, target_state: str) -> None:
    raw = clothing.get(slot)
    if isinstance(raw, dict):
        clothing[slot] = {**raw, "state": target_state.lower()}
    else:
        clothing[slot] = target_state


def apply_layered_undress_action(
    clothing: Dict[str, Any],
    canonical_outfit: Optional[Dict[str, Any]],
    action_str: str,
) -> List[str]:
    """Apply smart layer-aware undressing onto `clothing`, returning exact garment labels changed."""
    if not isinstance(clothing, dict):
        return []
    txt = str(action_str or "").strip().lower()
    changed: List[str] = []

    def _peel_slot(slot: str, state: str = "Removed") -> bool:
        lbl = extract_blocking_garment_label(clothing.get(slot), slot, canonical_outfit)
        if not lbl:
            return False
        _set_garment_slot_state(clothing, slot, state)
        changed.append(lbl)
        return True

    if any(p in txt for p in _FULL_STRIP_PHRASES):
        for s_name, s_state in (
            ("outerwear", "Removed"),
            ("top", "Removed"),
            ("under_top", "Removed"),
            ("bottom", "Removed"),
            ("under_bottom", "Removed"),
        ):
            _peel_slot(s_name, s_state)
        return changed

    names_both = any(k in txt for k in ("both", "layers", "and underwear", "and panties", "and briefs", "and bra"))
    names_gloves = any(re.search(rf"\b{re.escape(w)}\b", txt) for w in _GLOVES_UNDRESS_WORDS)
    names_footwear = any(re.search(rf"\b{re.escape(w)}\b", txt) for w in _FOOTWEAR_UNDRESS_WORDS)
    names_head = any(re.search(rf"\b{re.escape(w)}\b", txt) for w in _HEAD_UNDRESS_WORDS)
    names_face = any(re.search(rf"\b{re.escape(w)}\b", txt) for w in _FACE_UNDRESS_WORDS)
    names_outer = any(k in txt for k in _OUTER_UNDRESS_WORDS)
    names_top = any(k in txt for k in _TOP_UNDRESS_WORDS)
    names_under_top = any(k in txt for k in _UNDER_TOP_UNDRESS_WORDS)
    names_bottom = any(k in txt for k in _BOTTOM_UNDRESS_WORDS)
    names_under_bottom = any(k in txt for k in _UNDER_BOTTOM_UNDRESS_WORDS)

    if (names_gloves or names_footwear or names_head or names_face) and not (
        names_outer or names_top or names_under_top or names_bottom or names_under_bottom
    ):
        if names_gloves:
            _peel_slot("gloves", "Removed")
        if names_footwear:
            _peel_slot("footwear", "Removed")
        if names_head:
            _peel_slot("head", "Removed")
        if names_face:
            _peel_slot("face", "Removed")
        return changed

    if names_outer and not (names_bottom or names_under_bottom):
        if not _peel_slot("outerwear", "Removed"):
            _peel_slot("top", "Removed")
        if names_both or names_under_top:
            _peel_slot("under_top", "Removed")
        return changed

    if names_top or names_under_top:
        if names_top or not extract_blocking_garment_label(clothing.get("under_top"), "under_top", canonical_outfit):
            peeled_top = _peel_slot("top", "Removed")
            if not peeled_top and names_under_top:
                _peel_slot("under_top", "Removed")
            elif peeled_top and (names_both or names_under_top):
                _peel_slot("under_top", "Removed")
        else:
            _peel_slot("under_top", "Removed")
        if names_bottom or names_under_bottom:
            _peel_slot("bottom", "Displaced")
            if names_both or names_under_bottom:
                _peel_slot("under_bottom", "Displaced")
        return changed

    if names_bottom or names_under_bottom:
        bottom_worn = extract_blocking_garment_label(clothing.get("bottom"), "bottom", canonical_outfit)
        if bottom_worn:
            _peel_slot("bottom", "Displaced")
            if names_both or names_under_bottom:
                _peel_slot("under_bottom", "Displaced")
        else:
            _peel_slot("under_bottom", "Displaced")
        return changed

    # Default outer-to-inner peel: 1 outermost blocking layer so lingerie/underwear is revealed first
    for s_name, s_state in (
        ("outerwear", "Removed"),
        ("top", "Removed"),
        ("bottom", "Displaced"),
        ("under_top", "Removed"),
        ("under_bottom", "Displaced"),
    ):
        if _peel_slot(s_name, s_state):
            break
    return changed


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

    # 1b. Contradiction: Mouth-to-mouth lip kiss during active giving/mutual oral without repositioning upward
    if act_norm in ("oral_give", "oral_mutual"):
        has_upward_move = any(
            k in lbl for k in ("rise", "climb", "crawl", "move up", "pull up", "come up", "lift")
        )
        if not has_upward_move and any(
            p in lbl for p in (
                "deepen your kiss",
                "deepen the kiss",
                "kiss her lips",
                "kiss his lips",
                "kiss their lips",
                "kiss on her lips",
                "kiss on his lips",
                "kiss on their lips",
                "kiss her mouth",
                "kiss his mouth",
                "french kiss",
            )
        ):
            return True

    # 2. Contradiction: Assumes partner has already climaxed ("through her tremors / aftershocks") when she hasn't
    # or assumes aftercare before the player character has reached climax
    is_aftercare_claim = any(
        p in lbl for p in ("aftercare", "post-coital", "post-climax")
    )
    player_finished = bool(player_climaxed or player_spent or player_meter >= 100)
    all_partners_finished_here = bool(
        (partner_climaxes and isinstance(partner_climaxes, dict) and len(partner_climaxes) > 0 and all(partner_climaxes.values()))
        or (not partner_climaxes and partner_climaxed)
    )
    if is_aftercare_claim and not (player_finished or all_partners_finished_here):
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

    # 6. Contradiction: Self-contradictory act label mixing opposing oral directions
    _says_receiving_oral_lbl = "receiving oral" in lbl
    _says_giving_oral_lbl = "giving oral" in lbl
    _has_player_giving_oral_cue = any(
        p in lbl
        for p in (
            "your lips and tongue", "go down on her", "go down on him", "go down on them",
            "taste her", "taste him", "taste them", "lick her", "lick him", "lick them",
        )
    )
    _has_player_receiving_oral_cue = any(
        p in lbl
        for p in (
            "her mouth on you", "his mouth on you", "their mouth on you",
            "suck you", "go down on you", "her mouth around you", "his mouth around you",
        )
    )
    if (_says_receiving_oral_lbl and _has_player_giving_oral_cue) or (
        _says_giving_oral_lbl and _has_player_receiving_oral_cue
    ):
        return True

    # 7. Contradiction: Unmediated oral directionality teleport without a physical transition verb
    has_transition_verb = any(tv in lbl for tv in _POSITION_TRANSITION_VERBS)
    if not has_transition_verb:
        if act_norm == "oral_give" and any(
            p in lbl
            for p in (
                "receiving oral", "her mouth around you", "his mouth around you",
                "their mouth around you", "her tongue working you", "his tongue working you",
                "keep thrusting into her mouth", "keep thrusting into his mouth",
                "feel her mouth working you", "feel his mouth working you",
            )
        ):
            return True
        if act_norm == "oral_receive" and any(
            p in lbl
            for p in (
                "keep licking her", "keep licking him", "keep licking them",
                "continue tasting her", "continue tasting him", "continue tasting them",
                "keep working her with your tongue", "keep working him with your tongue",
                "between her thighs", "between his thighs",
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
