"""
media/intimate_sdxl.py
Cohesive SDXL / Illustrious Danbooru tag builders for intimate scenes:
- Preference normalizers (`explicit` vs `suggestive`, `pov` vs `duo`)
- 6-slot garment-state -> Danbooru tag mapper (never leaks raw `"displaced"`)
- Tiered arousal / climax / aftercare / demeanor expression tags
- Desire Room 5-theme + alcove & grounded contact-surface scenery tags
- Unified 1-on-1 (POV / Duo with PC) & multi-partner intimate scene block composer
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

_RAW_STATE_TOKENS: frozenset[str] = frozenset(
    {
        "displaced",
        "disheveled",
        "undone",
        "pulled down",
        "pulled_down",
        "stripped",
        "pushed aside",
        "pushed_aside",
        "lifted",
        "off",
        "removed",
        "none",
        "clothed",
        "worn",
        "n/a",
        "na",
        "bare",
        "undressed",
        "unfastened",
        "unzipped",
        "open",
    }
)

_DISPLACED_TOKENS: tuple[str, ...] = (
    "displaced",
    "pulled down",
    "pulled_down",
    "pushed aside",
    "pushed_aside",
    "aside",
    "undone",
    "unfastened",
    "unzipped",
    "lifted",
    "pulled",
    "slipped",
    "loosened",
    "open",
)

_REMOVED_TOKENS: tuple[str, ...] = ("off", "removed", "stripped", "undressed")
_DISHEVELED_TOKENS: tuple[str, ...] = ("disheveled", "messy", "rumpled", "askew", "half-off", "half off")

_SKIRT_LIKE_WORDS: tuple[str, ...] = ("skirt", "dress", "yukata", "kimono", "hakama", "robe", "gown", "sarong", "kebaya")
_PANTS_LIKE_WORDS: tuple[str, ...] = ("pants", "slacks", "trousers", "jeans", "shorts", "leggings", "joggers", "sweatpants", "chinos")

_DEMEANOR_EXPRESSION_MAP: Dict[str, str] = {
    "sultry": "seductive smile, bedroom eyes",
    "bashful": "shy, embarrassed blush, looking away",
    "ardent": "passionate, eager expression",
    "composed": "composed gaze, subtle blush",
    "tender": "gentle gaze, affectionate",
    "witty": "teasing smile",
    "candid": "direct gaze, honest expression",
}

_DESIRE_ROOM_THEME_TAGS: Dict[str, str] = {
    "normal": "cozy private bedroom, rumpled plush bed, warm amber bedside lamp, curtains, full-length mirror, soft pillows",
    "succubus": "opulent crimson boudoir, silk canopy bed, velvet drapes, glowing rose-gold lanterns, candelabras, satin sheets",
    "moon": "moonlit silver-white sanctuary, floating translucent silk curtains, glowing crescent moonlight, pale petals, starlight",
    "japanese": "traditional japanese ryokan suite, tatami mats, shoji screens, silk futon, warm andon lanterns, steaming wooden onsen bath",
    "lounge": "dimly lit luxury velvet lounge, plush velvet banquettes, warm amber mood lighting, intimate bar glow",
}

_ALCOVE_TAGS = "secluded curtained velvet alcove, velvet chaise, drawn heavy drapes, dim warm lantern"

_SURFACE_SDXL_MAP: tuple[tuple[str, str], ...] = (
    ("silk futon", "on futon, silk bedding"),
    ("futon", "on futon, bedding"),
    ("canopy bed", "on bed, canopy bed, rumpled sheets"),
    ("plush bed", "on bed, rumpled sheets, pillows"),
    ("bed", "on bed, rumpled sheets"),
    ("velvet chaise", "on couch, velvet chaise, plush cushions"),
    ("velvet banquette", "on couch, velvet cushions"),
    ("chaise", "on couch, plush cushions"),
    ("banquette", "on couch, plush cushions"),
    ("couch", "on couch, plush cushions"),
    ("sofa", "on couch, plush cushions"),
    ("steaming bath edge", "hot spring, steam, bath edge"),
    ("onsen", "hot spring, steam, bath edge"),
    ("bath", "hot spring, steam, bath edge"),
    ("tatami", "on tatami"),
    ("desk", "against desk"),
    ("table", "against desk"),
    ("bench", "on bench"),
    ("wall", "against wall"),
)

_SUGGESTIVE_NEGATIVES = "explicit, genitals, penis, pussy, nipples, cum, penetration"

_PRESET_TAGS: Dict[str, str] = {
    "activity:sport": "tracksuit, athletic sportswear, running shorts",
    "activity:swim": "swimwear",
    "activity:bath": "bath towel wrapped around body, bare shoulders",
    "activity:dojo": "martial arts gi, hakama",
    "activity:tactical": "tactical coat, combat harness",
    "sleepwear": "pajamas, loungewear",
}


def normalize_sdxl_intimate_explicitness(val: Any) -> str:
    """Normalize SDXL explicitness setting to `'explicit'` (default) or `'suggestive'`."""
    if str(val or "").strip().lower() == "suggestive":
        return "suggestive"
    return "explicit"


def normalize_sdxl_intimate_framing(val: Any) -> str:
    """Normalize SDXL 1-on-1 framing setting to `'pov'` (default) or `'duo'`."""
    if str(val or "").strip().lower() == "duo":
        return "duo"
    return "pov"


def _is_male(gender: str) -> bool:
    g_low = str(gender or "").strip().lower()
    return g_low in ("male", "m", "man", "boy")


def _clean_tag(tag: str) -> str:
    return str(tag or "").strip().strip(",").strip(".").strip().lower()


def _append_unique(target: List[str], tag: str) -> None:
    ct = _clean_tag(tag)
    if ct and ct not in target:
        target.append(ct)


def _strip_garment_markers(text: str) -> str:
    cleaned = str(text or "")
    for marker in (
        "[provocative]",
        "[dress_code_violation]",
        "(displaced)",
        "(disheveled)",
        "(pulled down)",
        "(pushed aside)",
        "(undone)",
        "(lifted)",
        "(removed)",
        "(off)",
        "(worn)",
        "(clothed)",
        "(bare)",
        "(unfastened)",
    ):
        cleaned = cleaned.replace(marker, " ").replace(marker.title(), " ").replace(marker.upper(), " ")
    # Also strip trailing state suffixes like ": Displaced" or " - displaced"
    for sep in (":", " - ", " — "):
        if sep in cleaned:
            head, tail = cleaned.rsplit(sep, 1)
            if tail.strip().lower() in _RAW_STATE_TOKENS or any(tok in tail.strip().lower() for tok in _DISPLACED_TOKENS + _REMOVED_TOKENS + _DISHEVELED_TOKENS):
                cleaned = head
    return " ".join(cleaned.split()).strip(" ,.-:()")


def _extract_slot_name_and_state(
    raw_val: Any,
    canonical_outfit: Optional[Mapping[str, Any]],
    slot: str,
) -> Tuple[str, str]:
    """Return `(clean_garment_name, state_low)` for a clothing slot value (str or dict)."""
    state_low = ""
    raw_name = ""
    if isinstance(raw_val, Mapping):
        raw_name = str(raw_val.get("item_name") or raw_val.get("item") or raw_val.get("name") or "").strip()
        state_low = str(raw_val.get("state") or raw_val.get("status") or "").strip().lower()
    elif raw_val is not None:
        s_val = str(raw_val).strip()
        s_low = s_val.lower()
        raw_name = s_val
        state_low = s_low

    clean_name = _strip_garment_markers(raw_name)
    if clean_name.lower() in _RAW_STATE_TOKENS or any(tok == clean_name.lower() for tok in _DISPLACED_TOKENS + _REMOVED_TOKENS + _DISHEVELED_TOKENS):
        clean_name = ""

    # Fallback garment name from canonical_outfit when slot only held a state token
    if not clean_name and isinstance(canonical_outfit, Mapping):
        canon_raw = canonical_outfit.get(slot)
        if isinstance(canon_raw, Mapping):
            canon_name = str(canon_raw.get("item_name") or canon_raw.get("item") or canon_raw.get("name") or "").strip()
        else:
            canon_name = str(canon_raw or "").strip()
        canon_clean = _strip_garment_markers(canon_name)
        if canon_clean and canon_clean.lower() not in _RAW_STATE_TOKENS:
            clean_name = canon_clean

    # Check if raw string contained state keywords even alongside garment name
    if isinstance(raw_val, str) and not state_low:
        state_low = raw_val.strip().lower()
    elif isinstance(raw_val, str):
        state_low = f"{state_low} {raw_val.strip().lower()}".strip()

    return clean_name, state_low


def _slot_is_removed(state_low: str) -> bool:
    if not state_low:
        return False
    if state_low in _REMOVED_TOKENS:
        return True
    return any(f"({t})" in state_low or state_low.endswith(f" {t}") or state_low.startswith(f"{t} ") for t in _REMOVED_TOKENS)


def _slot_is_displaced(state_low: str) -> bool:
    if not state_low:
        return False
    return any(tok in state_low for tok in _DISPLACED_TOKENS)


def _slot_is_disheveled(state_low: str) -> bool:
    if not state_low:
        return False
    return any(tok in state_low for tok in _DISHEVELED_TOKENS)


def _slot_is_commando_or_none(raw_val: Any, state_low: str, keyword: str) -> bool:
    raw_low = str(raw_val or "").strip().lower()
    if "n/a" in raw_low or "n/a" in state_low:
        return False
    if keyword in raw_low or keyword in state_low:
        return True
    if raw_low in ("none", "removed", "off", "bare") or state_low in ("none", "removed", "off", "bare"):
        return True
    return False


_ACCESSORY_REMOVED_NEG_MAP: dict[str, tuple[str, ...]] = {
    "gloves": ("gloves",),
    "head": ("helmet", "hat", "hood", "headwear"),
    "face": ("mask", "respirator", "goggles", "visor"),
    "footwear": ("shoes", "boots", "footwear"),
    "outerwear": ("coat", "jacket", "cloak"),
}

_EYEWEAR_CANON_WORDS: tuple[str, ...] = ("glasses", "spectacles", "monocle", "eyewear")


def format_accessory_slot_sdxl_tags(
    clothing_state: Mapping[str, Any] | Dict[str, Any],
    *,
    canonical_outfit: Optional[Mapping[str, Any]] = None,
    include_outerwear_pos: bool = False,
) -> Tuple[List[str], List[str]]:
    """Emit worn tags and removal negative tags for accessory/outerwear slots (`gloves`, `head`, `face`, `footwear`, `outerwear`)."""
    pos: List[str] = []
    neg: List[str] = []
    if not isinstance(clothing_state, Mapping):
        return pos, neg
    canon = canonical_outfit if isinstance(canonical_outfit, Mapping) else {}
    for slot in ("gloves", "head", "face", "footwear", "outerwear"):
        raw_val = clothing_state.get(slot)
        if raw_val is None and slot not in canon:
            continue
        item_name, st_low = _extract_slot_name_and_state(raw_val, canonical_outfit, slot)
        raw_st = (
            str(raw_val.get("state") or raw_val.get("status") or "").strip().lower()
            if isinstance(raw_val, Mapping)
            else str(raw_val or "").strip().lower()
        )
        explicitly_removed = _slot_is_removed(raw_st) or raw_st.startswith("removed")
        if explicitly_removed:
            if slot == "face":
                c_low = str(canon.get("face") or item_name or "").lower()
                if any(w in c_low for w in _EYEWEAR_CANON_WORDS):
                    _append_unique(neg, "glasses")
                else:
                    for nt in _ACCESSORY_REMOVED_NEG_MAP["face"]:
                        _append_unique(neg, nt)
            else:
                for nt in _ACCESSORY_REMOVED_NEG_MAP.get(slot, ()):
                    _append_unique(neg, nt)
            continue
        if slot == "outerwear" and not include_outerwear_pos:
            continue
        if slot == "footwear":
            continue
        if item_name and st_low not in ("none", "removed", "off", "n/a", "worn", "clothed"):
            _append_unique(pos, item_name)
    return pos, neg


def format_intimate_clothing_sdxl_tags(
    clothing_state: Mapping[str, Any] | None,
    canonical_outfit: Mapping[str, Any] | None = None,
    *,
    gender: str = "",
    active_preset: str = "",
    intimate_context: bool = False,
) -> Tuple[List[str], List[str]]:
    """Convert 6-slot wardrobe state into clean Danbooru tags and matching negatives.

    Never emits raw engine state tokens (`displaced`, `disheveled`, `undone`, `pulled down`, etc.).
    """
    pos: List[str] = []
    neg: List[str] = []
    if not isinstance(clothing_state, Mapping) or not clothing_state:
        return pos, neg

    preset = str(active_preset or "").strip().lower()
    is_male = _is_male(gender)
    is_water_kit = preset in ("activity:swim", "activity:bath")

    outer_name, outer_st = _extract_slot_name_and_state(clothing_state.get("outerwear"), canonical_outfit, "outerwear")
    top_name, top_st = _extract_slot_name_and_state(clothing_state.get("top"), canonical_outfit, "top")
    bot_name, bot_st = _extract_slot_name_and_state(clothing_state.get("bottom"), canonical_outfit, "bottom")
    utop_name, utop_st = _extract_slot_name_and_state(clothing_state.get("under_top"), canonical_outfit, "under_top")
    ubot_name, ubot_st = _extract_slot_name_and_state(clothing_state.get("under_bottom"), canonical_outfit, "under_bottom")
    foot_name, foot_st = _extract_slot_name_and_state(clothing_state.get("footwear"), canonical_outfit, "footwear")

    top_removed = _slot_is_removed(top_st) or top_st in ("none", "bare", "topless")
    bot_removed = _slot_is_removed(bot_st) or bot_st in ("none", "bare", "bottomless")
    outer_removed = _slot_is_removed(outer_st) or outer_st in ("none", "")
    foot_removed = _slot_is_removed(foot_st) or foot_st in ("none", "")

    top_disp = _slot_is_displaced(top_st)
    bot_disp = _slot_is_displaced(bot_st)
    top_dish = _slot_is_disheveled(top_st)
    bot_dish = _slot_is_disheveled(bot_st)

    is_commando = (not is_water_kit) and _slot_is_commando_or_none(clothing_state.get("under_bottom"), ubot_st, "commando")
    is_braless = (not is_male) and (not is_water_kit) and _slot_is_commando_or_none(clothing_state.get("under_top"), utop_st, "bra-less")
    if (not is_male) and (not is_water_kit) and not is_braless:
        raw_utop_low = str(clothing_state.get("under_top") or "").strip().lower()
        if "braless" in raw_utop_low:
            is_braless = True

    utop_removed = is_braless or _slot_is_removed(utop_st) or ("n/a" in utop_st) or (utop_st in ("", "none") and is_male)
    ubot_removed = is_commando or _slot_is_removed(ubot_st) or ("n/a" in ubot_st)
    utop_disp = (not utop_removed) and _slot_is_displaced(utop_st)
    ubot_disp = (not ubot_removed) and _slot_is_displaced(ubot_st)

    fully_nude = top_removed and bot_removed and (is_male or utop_removed) and ubot_removed

    if preset in _PRESET_TAGS and not fully_nude and not (top_removed and bot_removed):
        for t in _PRESET_TAGS[preset].split(","):
            _append_unique(pos, t)

    if fully_nude:
        _append_unique(pos, "nude")
        _append_unique(pos, "completely nude")
        _append_unique(neg, "fully clothed")
    elif top_removed and bot_removed:
        _append_unique(pos, "undressed")
        if is_male or utop_removed:
            _append_unique(pos, "topless")
            _append_unique(pos, "bare chest" if is_male else "breasts")
        elif utop_name:
            _append_unique(pos, utop_name)
        if not ubot_removed:
            if ubot_disp:
                _append_unique(pos, "underwear pull" if is_male else "panties aside")
            elif ubot_name:
                _append_unique(pos, ubot_name)
            else:
                _append_unique(pos, "underwear" if is_male else "panties")
    else:
        # Outerwear
        if outer_name and not outer_removed and not _slot_is_displaced(outer_st):
            _append_unique(pos, outer_name)
        elif outer_name and _slot_is_displaced(outer_st):
            _append_unique(pos, f"open {outer_name}")

        # Top
        if top_removed:
            _append_unique(pos, "topless")
            if is_male:
                _append_unique(pos, "bare chest")
            elif utop_removed:
                _append_unique(pos, "breasts")
            elif utop_disp:
                _append_unique(pos, "bra pull")
                _append_unique(pos, "bra lift")
            elif utop_name:
                _append_unique(pos, utop_name)
            else:
                _append_unique(pos, "bra")
        elif top_disp or top_dish:
            if top_name:
                _append_unique(pos, top_name)
            _append_unique(pos, "clothes pull")
            _append_unique(pos, "open clothes")
            _append_unique(pos, "disheveled clothes")
        elif top_name:
            _append_unique(pos, top_name)

        # Bottom
        if bot_removed:
            _append_unique(pos, "bottomless")
            if not ubot_removed:
                if ubot_disp:
                    _append_unique(pos, "underwear pull" if is_male else "panties aside")
                elif ubot_name:
                    _append_unique(pos, ubot_name)
                else:
                    _append_unique(pos, "underwear" if is_male else "panties")
        elif bot_disp or bot_dish:
            b_low = bot_name.lower()
            is_skirt_like = any(w in b_low for w in _SKIRT_LIKE_WORDS)
            is_pants_like = any(w in b_low for w in _PANTS_LIKE_WORDS)
            if bot_name:
                _append_unique(pos, bot_name)
            if is_skirt_like:
                _append_unique(pos, "skirt lift")
                _append_unique(pos, "lifted skirt")
            elif is_pants_like:
                _append_unique(pos, "pants pull")
                _append_unique(pos, "pulled down pants")
                _append_unique(pos, "unfastened pants")
            else:
                _append_unique(pos, "clothes lift")
                _append_unique(pos, "clothes pull")
        elif bot_name:
            _append_unique(pos, bot_name)

    # Undergarment explicit displacement/absence tags in intimate context
    if intimate_context or top_removed or bot_removed or top_disp or bot_disp or ubot_disp or utop_disp:
        if is_commando:
            _append_unique(pos, "no underwear" if is_male else "no panties")
            if is_male:
                _append_unique(neg, "underwear")
            else:
                _append_unique(neg, "panties")
                _append_unique(neg, "underwear")
        elif ubot_disp:
            _append_unique(pos, "underwear pull" if is_male else "panties aside")

        if (not is_male) and (not is_water_kit):
            if is_braless:
                _append_unique(pos, "no bra")
                _append_unique(neg, "bra")
            elif utop_disp:
                _append_unique(pos, "bra pull")
                _append_unique(pos, "bra lift")

    if foot_name and not foot_removed and not fully_nude:
        _append_unique(pos, foot_name)

    acc_pos, acc_neg = format_accessory_slot_sdxl_tags(
        clothing_state,
        canonical_outfit=canonical_outfit,
        include_outerwear_pos=False,
    )
    for ap in acc_pos:
        _append_unique(pos, ap)
    for an in acc_neg:
        _append_unique(neg, an)

    return pos, neg


def format_intimate_expression_sdxl_tags(
    meter: int = 0,
    *,
    climaxed: bool = False,
    stage: str = "",
    demeanor: str = "",
    turn_off: bool = False,
) -> str:
    """Return tiered Danbooru expression tags driven by arousal meter, climax, stage, and demeanor."""
    if turn_off:
        return "flustered, pulling back, guarded expression, tense"

    st_up = str(stage or "").strip().upper()
    if st_up == "S6":
        base = "afterglow, relaxed smile, soft eyes, flushed cheeks, serene, warm expression"
    else:
        try:
            m_val = int(meter or 0)
        except (TypeError, ValueError):
            m_val = 0
        if climaxed or m_val >= 100:
            base = "climax, trembling, arched back, heavy blush, tears of pleasure, open mouth, eyes rolling, ecstatic, sweat, aroused"
        elif m_val >= 75:
            base = "heavy blush, flushed face, panting, parted lips, half-closed eyes, intense gaze, sweat, breathless, aroused"
        elif m_val >= 40:
            base = "blushing, flushed cheeks, parted lips, half-closed eyes, heavy breathing, aroused"
        else:
            base = "light blush, soft gaze, parted lips, tender expression, aroused"

    dem_tag = _DEMEANOR_EXPRESSION_MAP.get(str(demeanor or "").strip().lower(), "")
    if dem_tag and not climaxed and st_up != "S6":
        return f"{base}, {dem_tag}"
    return base


def format_desire_room_and_surface_sdxl_tags(
    location: str = "",
    node_id: str = "",
    desire_room_state: Mapping[str, Any] | None = None,
    contact_surface: str = "",
) -> str:
    """Return Desire Room 5-theme/alcove scenery tags plus grounded contact surface tags."""
    tags: List[str] = []
    d_state = desire_room_state if isinstance(desire_room_state, Mapping) else {}
    theme = str(d_state.get("theme") or "").strip().lower()
    active_venue = str(d_state.get("active_venue") or "").strip().lower()
    nid_low = str(node_id or "").strip().lower()

    if active_venue == "alcove" or nid_low == "room_debug_desire_alcove":
        for t in _ALCOVE_TAGS.split(","):
            _append_unique(tags, t)
    elif theme in _DESIRE_ROOM_THEME_TAGS:
        for t in _DESIRE_ROOM_THEME_TAGS[theme].split(","):
            _append_unique(tags, t)
    elif nid_low == "room_debug_desire_lounge":
        for t in _DESIRE_ROOM_THEME_TAGS["lounge"].split(","):
            _append_unique(tags, t)

    surf_hay = str(contact_surface or "").strip().lower()
    if not surf_hay and location:
        loc_low = str(location).strip().lower()
        for needle, _ in _SURFACE_SDXL_MAP:
            if needle in loc_low:
                surf_hay = needle
                break
    if surf_hay:
        for needle, sdxl_surf in _SURFACE_SDXL_MAP:
            if needle in surf_hay:
                for t in sdxl_surf.split(","):
                    _append_unique(tags, t)
                break

    return ", ".join(tags)


def _extract_profile_demeanor(profile: Mapping[str, Any] | None) -> str:
    if not isinstance(profile, Mapping):
        return ""
    for direct_k in ("demeanor", "intimate_demeanor"):
        val = str(profile.get(direct_k) or "").strip().lower()
        if val:
            return val
    for nested_k in ("intimacy_profile", "intimacy_personality", "basic_info"):
        nested = profile.get(nested_k)
        if isinstance(nested, Mapping):
            for k in ("demeanor", "intimate_demeanor"):
                val = str(nested.get(k) or "").strip().lower()
                if val:
                    return val
    return ""


def _resolve_partner_exc_stats(
    profile: Mapping[str, Any],
    actor_entry: Mapping[str, Any],
    excitement_state: Mapping[str, Any],
    climax_state: Mapping[str, Any],
) -> Tuple[int, bool]:
    name = str(profile.get("name") or actor_entry.get("name") or "").strip().lower()
    exc_actors = excitement_state.get("actors") if isinstance(excitement_state.get("actors"), Mapping) else {}
    meter = 0
    climaxed = False
    for ek, ev in exc_actors.items():
        if not isinstance(ev, Mapping):
            continue
        ek_low = str(ek or "").strip().lower()
        if name and (ek_low == name or name in ek_low or ek_low in name):
            try:
                meter = int(ev.get("meter", 0) or 0)
            except (TypeError, ValueError):
                meter = 0
            climaxed = bool(ev.get("climaxed") or int(ev.get("climaxes_count", 0) or 0) > 0)
            break
    if not climaxed:
        p_clim = climax_state.get("partner_climaxes") if isinstance(climax_state.get("partner_climaxes"), Mapping) else {}
        for ck, cv in p_clim.items():
            ck_low = str(ck or "").strip().lower()
            if name and (ck_low == name or name in ck_low or ck_low in name):
                if cv:
                    climaxed = True
                break
    return meter, climaxed


def _pair_orientation_tag(pc_is_male: bool, p_is_male: bool) -> str:
    if pc_is_male != p_is_male:
        return "hetero"
    if pc_is_male and p_is_male:
        return "yaoi"
    return "yuri"


def _build_explicit_act_tags(
    act_norm: str,
    pos_norm: str,
    stage_up: str,
    action_low: str,
    *,
    is_pov: bool,
    pc_is_male: bool,
    p_is_male: bool,
    is_group: bool,
    has_observer: bool = True,
) -> Tuple[str, str, bool]:
    """Return `(scene_action_tags, primary_pose_tag, allow_pov_hand)` for explicit mode."""
    pair_tag = _pair_orientation_tag(pc_is_male, p_is_male)
    is_undress = act_norm in ("undress_partner", "undress_self") or any(
        k in action_low for k in ("undress", "strip", "pull down", "unbutton", "peel off", "slip off", "unfasten")
    )

    if stage_up == "S6" or act_norm in ("aftercare", "cuddle"):
        return "nsfw, sensual, after sex, cuddling, lying together, tousled hair, rumpled sheets, warm afterglow", "lying together, relaxed embrace", False
    if is_undress:
        t = "nsfw, sensual, undressing, clothes pull, peeling off clothes, teasing, bare skin"
        return (f"{t}, pov" if is_pov else t), "undressing, reaching out, teasing pose", is_pov
    if act_norm == "self_pleasure_player":
        t = (
            "nsfw, explicit, masturbation, touching self, flushed skin"
            if has_observer
            else "nsfw, explicit, masturbation, solo, touching self, flushed skin"
        )
        pose_sp = "watching closely, flushed, leaning back" if has_observer else "reclining, touching self, flushed"
        return (f"{t}, pov" if is_pov else t), pose_sp, is_pov
    if act_norm == "self_pleasure_partner":
        t = f"nsfw, explicit, {'male masturbation' if p_is_male else 'female masturbation'}, touching self, legs apart, looking at viewer"
        return (f"pov, {t}" if is_pov else t), "reclining, touching self, looking at viewer", False
    if act_norm == "self_pleasure_mutual":
        t = f"nsfw, explicit, {pair_tag}, mutual masturbation, watching each other"
        return (f"{t}, pov" if is_pov else t), "reclining close, touching self, looking at viewer", False
    if act_norm == "oral_mutual" or pos_norm == "oral_69":
        return f"nsfw, explicit, {pair_tag}, 69, mutual oral, lying down, intertwined bodies", "lying down, intertwined", is_pov
    if act_norm == "oral_give" or pos_norm == "oral_give_kneeling":
        if p_is_male:
            t = f"nsfw, explicit, {pair_tag}, fellatio, oral"
            return (f"{t}, pov" if is_pov else f"{t}, kneeling between legs"), "reclining, looking down at viewer", is_pov
        t = f"nsfw, explicit, {pair_tag}, cunnilingus, oral, legs apart, reclining"
        return (f"{t}, looking down at viewer, pov" if is_pov else f"{t}, kneeling between legs"), "reclining, legs apart, looking down", is_pov
    if act_norm == "oral_receive" or pos_norm == "oral_receive_kneeling":
        if pc_is_male:
            t = f"nsfw, explicit, {pair_tag}, fellatio, oral, kneeling, looking up at viewer"
            return (f"pov, {t}, pov crotch" if is_pov else t), "kneeling, looking up at viewer", is_pov
        t = f"nsfw, explicit, {pair_tag}, cunnilingus, oral, kneeling, looking up at viewer"
        return (f"pov, {t}" if is_pov else t), "kneeling, looking up at viewer", is_pov
    if act_norm == "manual_give" or pos_norm == "manual_give":
        if p_is_male:
            return f"nsfw, explicit, {pair_tag}, handjob, manual stimulation", "leaning close, breathless", is_pov
        return f"nsfw, explicit, {pair_tag}, fingering, manual stimulation, legs apart, reclining", "reclining, legs apart", is_pov
    if act_norm == "manual_receive" or pos_norm == "manual_receive":
        if pc_is_male:
            t = f"nsfw, explicit, {pair_tag}, handjob, kneeling, looking at viewer"
            return (f"{t}, pov" if is_pov else t), "kneeling, looking at viewer", is_pov
        t = f"nsfw, explicit, {pair_tag}, fingering, looking at viewer"
        return (f"{t}, pov" if is_pov else t), "leaning close, looking at viewer", is_pov
    if act_norm in ("anal_give", "anal_receive") or pos_norm == "anal_from_behind":
        return f"nsfw, explicit, {pair_tag}, anal, from behind, on all fours, looking back", "on all fours, looking back", is_pov
    if act_norm in ("penetrative", "intercourse") or stage_up == "S5":
        if pos_norm == "cowgirl":
            return f"nsfw, explicit, {pair_tag}, sex, cowgirl position, straddling, riding, looking down at viewer", "straddling, leaning forward, looking down", is_pov
        if pos_norm == "from_behind":
            return f"nsfw, explicit, {pair_tag}, sex, doggystyle, from behind, on all fours, looking back", "on all fours, looking back", is_pov
        if pos_norm == "spooning":
            return f"nsfw, explicit, {pair_tag}, sex, spooning, lying on side, close embrace", "lying on side, close embrace", False
        return f"nsfw, explicit, {pair_tag}, sex, missionary, lying on back, legs apart, looking at viewer", "lying on back, legs apart, looking at viewer", is_pov
    if is_group and stage_up in ("S4", "S5"):
        return f"nsfw, explicit, group intimacy, close bodies, caressing", "leaning close, intertwined", is_pov
    return "nsfw, sensual, sensual embrace, caressing, kissing, close intimacy, flushed skin", "embracing closely, leaning in", is_pov


def _build_suggestive_act_tags(
    act_norm: str,
    pos_norm: str,
    stage_up: str,
    action_low: str,
    *,
    is_pov: bool,
) -> Tuple[str, str, bool]:
    """Return `(scene_action_tags, primary_pose_tag, allow_pov_hand)` with zero explicit genital/sex tags."""
    base = "romantic intimacy, sensual mood, close-up, artistic shadows, flushed skin, breathless"
    is_undress = act_norm in ("undress_partner", "undress_self") or any(
        k in action_low for k in ("undress", "strip", "pull down", "unbutton", "peel off", "slip off", "unfasten")
    )
    if stage_up == "S6" or act_norm in ("aftercare", "cuddle"):
        return f"{base}, tangled sheets, cuddling, afterglow", "lying together, relaxed embrace", False
    if is_undress:
        return f"{base}, slipped strap, off-shoulder, teasing pose", "reaching out, teasing pose", is_pov
    if act_norm in ("self_pleasure_player", "self_pleasure_partner", "self_pleasure_mutual"):
        return f"{base}, parted lips, hand on thigh, suggestive pose", "reclining, flushed, looking at viewer", False
    if act_norm == "oral_receive" or pos_norm == "oral_receive_kneeling":
        return f"{base}, kneeling close, looking up, suggestive angle", "kneeling close, looking up", is_pov
    if act_norm == "oral_give" or pos_norm == "oral_give_kneeling":
        return f"{base}, reclining back, arched back, gripped sheets", "reclining back, arched back", is_pov
    if pos_norm == "cowgirl":
        return f"{base}, straddling, leaning down, intimate embrace", "straddling, leaning down", is_pov
    if pos_norm in ("from_behind", "anal_from_behind"):
        return f"{base}, embracing from behind, warm lighting", "looking back over shoulder", is_pov
    if pos_norm == "spooning":
        return f"{base}, lying on side, close embrace, warm lighting", "lying on side, close embrace", False
    return f"{base}, passionate embrace", "leaning close, embracing", is_pov


def compose_intimate_scene_sdxl_block(
    *,
    explicitness: str,
    framing: str,
    act_type: str,
    scene_position: str,
    contact_surface: str,
    stage: str,
    climax_state: Mapping[str, Any],
    excitement_state: Mapping[str, Any],
    partner_profiles: List[Dict[str, Any]],
    partner_actors: List[Dict[str, Any]],
    player_char: Mapping[str, Any] | None = None,
    player_actor: Mapping[str, Any] | None = None,
    action_label: str = "",
    desire_room_state: Mapping[str, Any] | None = None,
    location: str = "",
    node_id: str = "",
) -> Dict[str, Any]:
    """Compose mode, count tag, act/position tags, camera framing, expressions, poses, and negatives."""
    exp_mode = normalize_sdxl_intimate_explicitness(explicitness)
    frame_mode = normalize_sdxl_intimate_framing(framing)
    act_norm = str(act_type or "").strip().lower()
    pos_norm = str(scene_position or "").strip().lower()
    stage_up = str(stage or "").strip().upper()
    action_low = str(action_label or "").strip().lower()
    turn_off = False

    pc_gender = str((player_char or {}).get("gender") or (player_actor or {}).get("gender") or "male")
    pc_is_male = _is_male(pc_gender)

    partners = partner_profiles or []
    p_actors = partner_actors or []
    is_group = len(partners) >= 2

    if is_group:
        mode = "group"
        orientation = "wide"
        g_list = [_is_male(str(p.get("gender") or "female")) for p in partners[:2]]
        if all(not gm for gm in g_list):
            count_base = "2girls"
        elif all(gm for gm in g_list):
            count_base = "2boys"
        else:
            count_base = "1boy, 1girl"
        if frame_mode == "duo":
            count_tag = f"{count_base}, {'1boy' if pc_is_male else '1girl'}, threesome"
        else:
            count_tag = f"{count_base}, pov"
        is_pov = frame_mode == "pov"
    elif frame_mode == "duo":
        mode = "duo_with_pc"
        orientation = "wide"
        p0_is_male = _is_male(str(partners[0].get("gender") or "female")) if partners else False
        if pc_is_male != p0_is_male:
            count_tag = "1boy, 1girl, couple"
        elif pc_is_male:
            count_tag = "2boys, couple"
        else:
            count_tag = "2girls, couple"
        is_pov = False
    else:
        mode = "pov"
        orientation = "portrait"
        p0_is_male = _is_male(str(partners[0].get("gender") or "female")) if partners else False
        count_tag = "1boy, pov" if p0_is_male else "1girl, pov"
        is_pov = True

    p0_male_eff = _is_male(str(partners[0].get("gender") or "female")) if partners else False
    if exp_mode == "suggestive":
        scene_action_tags, primary_pose, allow_pov_hand = _build_suggestive_act_tags(
            act_norm, pos_norm, stage_up, action_low, is_pov=is_pov,
        )
    else:
        scene_action_tags, primary_pose, allow_pov_hand = _build_explicit_act_tags(
            act_norm,
            pos_norm,
            stage_up,
            action_low,
            is_pov=is_pov,
            pc_is_male=pc_is_male,
            p_is_male=p0_male_eff,
            is_group=is_group,
            has_observer=bool(partners),
        )

    if is_pov and not is_group:
        camera_tags = "first-person view, intimate framing, close-up, shallow depth of field, warm bokeh, dramatic cinematic lighting, key visual"
    elif is_group:
        camera_tags = "intimate group composition, wide shot, close proximity, shallow depth of field, warm cinematic lighting, key visual"
    else:
        camera_tags = "couple framing, side angle, medium shot, shallow depth of field, warm cinematic lighting, key visual"

    partner_expressions: List[str] = []
    partner_poses: List[str] = []
    for idx, prof in enumerate(partners[:2]):
        act_e = p_actors[idx] if idx < len(p_actors) and isinstance(p_actors[idx], Mapping) else {}
        meter, clim = _resolve_partner_exc_stats(prof, act_e, excitement_state or {}, climax_state or {})
        dem = _extract_profile_demeanor(prof)
        partner_expressions.append(
            format_intimate_expression_sdxl_tags(
                meter,
                climaxed=clim,
                stage=stage_up,
                demeanor=dem,
                turn_off=turn_off,
            )
        )
        if idx == 0:
            partner_poses.append(primary_pose)
        else:
            if stage_up == "S6" or act_norm in ("aftercare", "cuddle"):
                partner_poses.append("lying close, cuddling, relaxed posture")
            elif pos_norm in ("oral_receive_kneeling", "manual_receive"):
                partner_poses.append("kneeling close beside, caressing, looking at viewer")
            else:
                partner_poses.append("leaning close, embracing, hands caressing")

    extra_negative_tags: List[str] = []
    if exp_mode == "suggestive":
        for tok in _SUGGESTIVE_NEGATIVES.split(","):
            _append_unique(extra_negative_tags, tok)

    desire_surface_tags = format_desire_room_and_surface_sdxl_tags(
        location=location,
        node_id=node_id,
        desire_room_state=desire_room_state,
        contact_surface=contact_surface,
    )

    return {
        "mode": mode,
        "orientation": orientation,
        "count_tag": count_tag,
        "scene_action_tags": scene_action_tags,
        "camera_tags": camera_tags,
        "partner_expressions": partner_expressions,
        "partner_poses": partner_poses,
        "allow_pov_hand": bool(allow_pov_hand and is_pov and stage_up in ("S3", "S4", "S5")),
        "extra_negative_tags": extra_negative_tags,
        "desire_surface_tags": desire_surface_tags,
    }


__all__ = [
    "normalize_sdxl_intimate_explicitness",
    "normalize_sdxl_intimate_framing",
    "format_accessory_slot_sdxl_tags",
    "format_intimate_clothing_sdxl_tags",
    "format_intimate_expression_sdxl_tags",
    "format_desire_room_and_surface_sdxl_tags",
    "compose_intimate_scene_sdxl_block",
]
