"""Garment state normalization, clothing summary badges, and SQLite actor state persistence.

Belongs here: actor key matching, slot/state normalization, and UoW-safe `actor_physical_state` CRUD.
Does not belong here: raw connection commits (`db/core/`), default seeding (`defaults.py`), or prompts (`prompt_builder.py`).
"""
from __future__ import annotations

import copy
import json
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional

import db
from mechanics.characters.persona.core import is_male_gender
from .defaults import (
    COMPOSURE_COMPOSED,
    SLOT_BOTTOM,
    SLOT_FACE,
    SLOT_FOOTWEAR,
    SLOT_GLOVES,
    SLOT_HEAD,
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
    VALID_COMPOSURE_STATES,
    VALID_GARMENT_STATES,
    _get_connection,
)


_ACTOR_WS_HYPHEN_RE = re.compile(r'[\s_\-]+')
_ACTOR_NON_ALNUM_RE = re.compile(r'[^a-z0-9]')
_ACTOR_CANON_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _match_actor_key(name: str, actors: dict) -> str:
    """Finds matching actor key in actors dict handling case, cultural given/surnames, markdown decorations, slugification, and titles."""
    n_raw = str(name).strip().strip("*_`\"' ")
    if not n_raw:
        return name
    n_clean = n_raw.lower()
    n_norm = _ACTOR_WS_HYPHEN_RE.sub(' ', n_clean).strip()
    n_alphanum = _ACTOR_NON_ALNUM_RE.sub('', n_clean)

    # 1. Exact case-insensitive match
    for k in actors:
        if str(k).strip().strip("*_`\"' ").lower() == n_clean:
            return k

    # 2. Normalized space/hyphen/underscore or alphanumeric match
    for k in actors:
        k_clean = str(k).strip().strip("*_`\"' ").lower()
        k_norm = _ACTOR_WS_HYPHEN_RE.sub(' ', k_clean).strip()
        if k_norm == n_norm:
            return k
        if n_alphanum and _ACTOR_NON_ALNUM_RE.sub('', k_clean) == n_alphanum:
            return k

    # 3. Cultural person-token match (disambiguated across actor keys; never matches bare 'ms.', 'dr.', 'chef', or shared surnames)
    from content import namegen
    actor_keys_list = [str(k).strip().strip("*_`\"' ") for k in actors]
    n_toks = namegen.get_unique_person_tokens(n_norm, peer_names=actor_keys_list, min_len=2)
    if n_toks:
        token_matches = []
        for k in actors:
            k_stripped = str(k).strip().strip("*_`\"' ")
            k_toks = namegen.get_unique_person_tokens(k_stripped, peer_names=actor_keys_list, min_len=2)
            if n_toks & k_toks:
                token_matches.append(k)
        if len(token_matches) == 1:
            return token_matches[0]

    # 4. Word-boundary substring match (excluding bare honorifics/particles)
    if n_norm.rstrip(".") not in namegen.NAME_PARTICLES_AND_HONORIFICS:
        sub_matches = []
        for k in actors:
            k_clean = str(k).strip().strip("*_`\"' ").lower()
            k_norm = _ACTOR_WS_HYPHEN_RE.sub(' ', k_clean).strip()
            if k_norm.rstrip(".") in namegen.NAME_PARTICLES_AND_HONORIFICS:
                continue
            if (len(n_norm) >= 3 and re.search(rf'\b{re.escape(n_norm)}\b', k_norm)) or (
                len(k_norm) >= 3 and re.search(rf'\b{re.escape(k_norm)}\b', n_norm)
            ):
                sub_matches.append(k)
        if len(sub_matches) == 1:
            return sub_matches[0]

    return name


match_actor_key = _match_actor_key


def actor_key_matches(name: str, candidate: str) -> bool:
    """Return True strictly when *name* resolves to the existing *candidate* key (safe boolean check)."""
    cand = str(candidate or "").strip()
    if not cand or not str(name or "").strip():
        return False
    return _match_actor_key(name, {cand: True}) == cand


def _canonical_clothing_slot(slot_name: str) -> str:
    s = str(slot_name).strip().lower().replace("-", "_").replace(" ", "_")
    if s in ("outerwear", "outer", "outer_top", "cloak", "coat", "overcoat", "blazer", "cape", "robe", "cuirass", "armor_plate"):
        return SLOT_OUTERWEAR
    if s in ("top", "inner_top", "upper", "shirt", "blouse", "tunic", "chest", "torso", "sweater", "vest", "dress"):
        return SLOT_TOP
    if s in ("bottom", "lower", "pants", "skirt", "trousers", "legs", "jeans", "breeches", "shorts"):
        return SLOT_BOTTOM
    if s in ("under_top", "undertop", "bra", "brassiere", "corset", "binder", "bralette"):
        return SLOT_UNDER_TOP
    if s in ("under_bottom", "underbottom", "underwear", "panties", "boxers", "briefs", "thong", "drawers", "loincloth"):
        return SLOT_UNDER_BOTTOM
    if s in ("footwear", "feet", "shoes", "boots", "heels", "sneakers", "socks", "stockings"):
        return SLOT_FOOTWEAR
    if s in ("head", "helmet", "headwear", "hat", "cap", "hood", "circlet"):
        return SLOT_HEAD
    if s in ("face", "facewear", "eyewear", "glasses", "goggles", "visor", "mask", "monocle", "respirator"):
        return SLOT_FACE
    if s in ("gloves", "handwear", "gauntlets", "mitts"):
        return SLOT_GLOVES
    return s


_GARMENT_NONE_RE = re.compile(r"\b(?:none|bra-?less|commando|freeball)\b|\bn/a\b", re.I)
_GARMENT_REMOVED_RE = re.compile(
    r"\b(?:removed|stripped|dropped|bare|nude|taken?\s+off)\b"
    r"|(?<![a-z0-9]-)\boff\b(?!\s*(?:-|\s)\s*(?:shoulder|white|duty|hand|color|colour))",
    re.I,
)
_GARMENT_DISPLACED_RE = re.compile(
    r"\b(?:displaced|pulled\s+aside|pulled\s+down|lifted|lowered|pushed\s+aside|hooked\s+up|hiked\s+up)\b"
    r"|(?<!button-)(?<!button\s)\bdown\b(?!\s*(?:jacket|coat|vest|parka|shirt|collar))"
    r"|\baside\b",
    re.I,
)
_GARMENT_DISHEVELED_RE = re.compile(
    r"\b(?:disheveled|unbuttoned|loosened|untucked|askew|unzipped|torn|unhook(?:ed)?|unclasp(?:ed)?|undone)\b"
    r"|\bopen\b(?!\s*(?:-|\s)\s*(?:cardigan|front|back|toe|weave|collar|neck|blazer|coat|jacket))",
    re.I,
)
_GARMENT_WORN_RE = re.compile(r"\b(?:worn|clothed|fastened|intact)\b|\bon\b", re.I)


def normalize_garment_state(state_str: str) -> str:
    """Normalizes arbitrary free-text state string into one of the 5 discrete FSM states using word-boundary guards."""
    if not state_str:
        return STATE_WORN
    s = str(state_str).lower().strip()
    if s in VALID_GARMENT_STATES:
        return s
    if _GARMENT_NONE_RE.search(s):
        return STATE_NONE
    if _GARMENT_REMOVED_RE.search(s):
        return STATE_REMOVED
    if _GARMENT_DISPLACED_RE.search(s):
        return STATE_DISPLACED
    if _GARMENT_DISHEVELED_RE.search(s):
        return STATE_DISHEVELED
    if _GARMENT_WORN_RE.search(s):
        return STATE_WORN
    return STATE_WORN


def apply_garment_transition(
    clothing_dict: Dict[str, Any],
    slot: str,
    target_state: str,
    item_name: Optional[str] = None
) -> Dict[str, Any]:
    """
    Applies garment state transition enforcing the Auto-Cascading Physical Hierarchy (Invariant 1):
    - If under_top transitions to 'displaced' or 'removed':
      any overlying 'top' or 'outerwear' in 'worn' state automatically cascades to 'disheveled'.
    - If under_bottom transitions to 'displaced' or 'removed':
      any overlying 'bottom' or 'outerwear' in 'worn' state automatically cascades to 'disheveled'.
    """
    cloth = dict(clothing_dict or {})
    canon_slot = _canonical_clothing_slot(slot)
    norm_st = normalize_garment_state(target_state)

    # Preserve Commando / Bra-less non-existence guard
    curr_val = str(cloth.get(canon_slot, "")).lower()
    if norm_st in (STATE_DISPLACED, STATE_REMOVED) and "none" in curr_val:
        return cloth

    if item_name:
        cloth[canon_slot] = norm_st if norm_st == STATE_WORN else f"{norm_st} ({item_name})"
    else:
        cloth[canon_slot] = target_state

    # Auto-Cascading Rule (Invariant 1)
    if norm_st in (STATE_DISPLACED, STATE_REMOVED):
        if canon_slot == SLOT_UNDER_TOP:
            top_st = normalize_garment_state(str(cloth.get(SLOT_TOP, "")))
            if top_st == STATE_WORN:
                orig_top = cloth.get(SLOT_TOP, "Clothed")
                cloth[SLOT_TOP] = f"Disheveled ({orig_top})" if orig_top not in (STATE_WORN, "Clothed", "clothed") else "Disheveled"
            outer_st = normalize_garment_state(str(cloth.get(SLOT_OUTERWEAR, "")))
            if outer_st == STATE_WORN:
                orig_outer = cloth.get(SLOT_OUTERWEAR, "Worn")
                cloth[SLOT_OUTERWEAR] = f"Disheveled ({orig_outer})" if orig_outer != STATE_WORN else "Disheveled"
        elif canon_slot == SLOT_UNDER_BOTTOM:
            bot_st = normalize_garment_state(str(cloth.get(SLOT_BOTTOM, "")))
            if bot_st == STATE_WORN:
                orig_bot = cloth.get(SLOT_BOTTOM, "Clothed")
                cloth[SLOT_BOTTOM] = f"Disheveled ({orig_bot})" if orig_bot not in (STATE_WORN, "Clothed", "clothed") else "Disheveled"
            outer_st = normalize_garment_state(str(cloth.get(SLOT_OUTERWEAR, "")))
            if outer_st == STATE_WORN:
                orig_outer = cloth.get(SLOT_OUTERWEAR, "Worn")
                cloth[SLOT_OUTERWEAR] = f"Disheveled ({orig_outer})" if orig_outer != STATE_WORN else "Disheveled"

    return cloth


def compute_clothing_summary_badge(clothing_dict: Optional[Dict[str, Any]], gender: str = "Female") -> str:
    """
    Synthesizes current actor clothing layers into an intuitive, UI-friendly status badge:
      - Fully Naked 🔞 (everything off)
      - Underwear Only 👙 / 🩲 (outer top and bottom off, underwear worn)
      - Topless 🍈 / Shirtless 👕 (top off, bottom on)
      - Bottomless 🍑 (bottom off, top on)
      - Disheveled 👔 (any layer disheveled/pulled aside, or missing undergarment while outer layers are on)
      - Fully Clothed 👕 (all standard clothing on)
    """
    if not clothing_dict or not isinstance(clothing_dict, dict):
        return "Fully Clothed 👕"

    gen = str(gender or "Female").lower()
    is_male = is_male_gender(gen)

    top = str(clothing_dict.get("top", "clothed") or "clothed").strip().lower()
    bot = str(clothing_dict.get("bottom", "clothed") or "clothed").strip().lower()
    u_top = str(clothing_dict.get("under_top", "worn") or "worn").strip().lower()
    u_bot = str(clothing_dict.get("under_bottom", "worn") or "worn").strip().lower()

    def _is_off(val: str) -> bool:
        st = normalize_garment_state(val)
        return st in (STATE_REMOVED, STATE_NONE)

    def _is_disheveled(val: str) -> bool:
        st = normalize_garment_state(val)
        return st in (STATE_DISHEVELED, STATE_DISPLACED) or "exposed" in val

    top_off = _is_off(top)
    bot_off = _is_off(bot)
    u_top_off = _is_off(u_top)
    u_bot_off = _is_off(u_bot)

    # 1. Fully Naked: Both outer top/bottom off, and undergarments off
    # Note: For male characters, under_top is naturally None (N/A)
    if top_off and bot_off and (u_top_off or is_male) and u_bot_off:
        return "Fully Naked 🔞"

    # 2. Underwear Only: Outer top and bottom off, but at least one undergarment worn
    if top_off and bot_off:
        return "Underwear Only 🩲" if is_male else "Underwear Only 👙"

    # 3. Topless / Shirtless: Top is off, but bottom is not completely off
    if top_off and not bot_off:
        return "Shirtless 👕" if is_male else "Topless 🍈"

    # 4. Bottomless: Bottom is off, but top is not completely off
    if bot_off and not top_off:
        return "Bottomless 🍑"

    # 5. Disheveled: Any layer is disheveled/displaced/pulled down/unbuttoned, or an undergarment was actively removed mid-scene
    # Note: Natural 'none' (bra-less / commando) under intact worn outer clothing remains 'Fully Clothed 👕'!
    has_disheveled_layer = _is_disheveled(top) or _is_disheveled(bot) or _is_disheveled(u_top) or _is_disheveled(u_bot)
    u_top_removed = normalize_garment_state(u_top) == STATE_REMOVED and not is_male
    u_bot_removed = normalize_garment_state(u_bot) == STATE_REMOVED
    if has_disheveled_layer or u_top_removed or u_bot_removed:
        return "Disheveled 👔"

    # 6. Default: Fully Clothed
    return "Fully Clothed 👕"


def is_actor_fully_clothed(clothing_dict: Optional[Dict[str, Any]], gender: str = "Female") -> bool:
    """Return True if an actor's clothing summary badge is Fully Clothed (no removed/displaced/disheveled outer layers)."""
    badge = compute_clothing_summary_badge(clothing_dict, gender=gender)
    return badge.startswith("Fully Clothed")


_CORE_GARMENT_SLOTS: tuple[str, ...] = ("outerwear", "top", "under_top", "bottom", "under_bottom")
_ACCESSORY_GARMENT_SLOTS: tuple[str, ...] = ("footwear", "head", "face", "gloves")
_DEFAULT_SLOT_FALLBACK_NAMES: dict[str, str] = {
    "outerwear": "Outerwear",
    "top": "Top",
    "under_top": "Bra",
    "bottom": "Bottom",
    "under_bottom": "Underwear",
    "footwear": "Footwear",
    "head": "Headwear",
    "face": "Facewear",
    "gloves": "Gloves",
}
_GENERIC_GARMENT_WORDS = frozenset({
    "clothed", "worn", "on", "dressed", "yes", "true", "default",
    "disheveled", "displaced", "removed", "stripped", "off",
    "none", "n/a", "commando", "bra-less", "braless", "free", "bare", "naked",
})


_STATE_PREFIX_PARENS_RE = re.compile(
    r"^(?:removed|stripped|disheveled|displaced|pulled aside|pulled down|unbuttoned|unhooked|off|worn|clothed|on|none)\s*\((.*)\)$",
    re.IGNORECASE,
)
_TRAILING_PARENS_STATE_RE = re.compile(
    r"\s*\((?:removed|stripped|disheveled|displaced|pulled aside|pulled down|unbuttoned|unhooked|off)\)$",
    re.IGNORECASE,
)
_LEADING_STATE_TOKEN_RE = re.compile(
    r"^(?:removed|stripped|disheveled|displaced|pulled aside|pulled down|unbuttoned|unhooked)\s*(?:[:/\-]\s*|\s+)",
    re.IGNORECASE,
)
_LEADING_OFF_TOKEN_RE = re.compile(r"^off(?:\s*[:/]\s*|\s+)", re.IGNORECASE)
_TRAILING_STATE_TOKEN_RE = re.compile(
    r"(?:\s*[:/\-]\s*|\s+)(?:removed|stripped|disheveled|displaced|pulled aside|pulled down|unbuttoned|unhooked)$",
    re.IGNORECASE,
)
_TRAILING_OFF_TOKEN_RE = re.compile(r"(?:\s*[:/]\s*|\s+-\s+|\s+)off$", re.IGNORECASE)
_NA_TOKEN_RE = re.compile(r"(?<![a-z0-9])n/a(?![a-z0-9])", re.IGNORECASE)
_CANON_EMPTY_GARMENT_RE = re.compile(
    r"(?<![a-z0-9])(?:none|n/a|commando|bra-?less)(?![a-z0-9])",
    re.IGNORECASE,
)


def _strip_garment_state_affixes(text: str) -> str:
    cand = str(text or "").strip()
    if not cand:
        return ""
    for _ in range(2):
        prev = cand
        cand = _LEADING_STATE_TOKEN_RE.sub("", cand)
        cand = _LEADING_OFF_TOKEN_RE.sub("", cand)
        cand = _TRAILING_PARENS_STATE_RE.sub("", cand)
        cand = _TRAILING_STATE_TOKEN_RE.sub("", cand)
        cand = _TRAILING_OFF_TOKEN_RE.sub("", cand)
        cand = cand.strip(" -:/")
        if cand == prev:
            break
    return cand


def _resolve_garment_display_name(raw_val: Any, slot: str, canonical_outfit: Optional[Dict[str, Any]] = None) -> str:
    cand = ""
    if isinstance(raw_val, dict):
        cand = str(raw_val.get("item_name") or raw_val.get("item") or raw_val.get("name") or "").strip()
    elif isinstance(raw_val, str):
        txt = raw_val.strip()
        m = _STATE_PREFIX_PARENS_RE.match(txt)
        cand = m.group(1).strip() if m else txt
    stripped = _strip_garment_state_affixes(cand)
    if stripped:
        cand = stripped
    cand_low = cand.lower()
    if not cand or cand_low in _GENERIC_GARMENT_WORDS:
        if isinstance(canonical_outfit, dict):
            cv = canonical_outfit.get(slot)
            if isinstance(cv, dict):
                cv = cv.get("item_name") or cv.get("item") or cv.get("name") or ""
            cv_s = str(cv or "").strip()
            if cv_s and cv_s.lower() not in _GENERIC_GARMENT_WORDS and not _CANON_EMPTY_GARMENT_RE.search(cv_s):
                return cv_s
        return _DEFAULT_SLOT_FALLBACK_NAMES.get(slot, slot.replace("_", " ").title())
    return cand


def extract_tracked_garment_items(
    clothing_dict: Optional[Dict[str, Any]],
    canonical_outfit: Optional[Dict[str, Any]] = None,
    gender: str = "Female",
) -> Dict[str, Any]:
    """Extract named garment items and 4-state statuses (`worn`/`disheveled`/`displaced`/`removed`) for intimate tracking."""
    c_dict = clothing_dict if isinstance(clothing_dict, dict) else {}
    canon = canonical_outfit if isinstance(canonical_outfit, dict) else {}
    is_male = is_male_gender(str(gender or "Female"))

    items: list[dict[str, str]] = []
    commando = False
    braless = False

    def _slot_raw_str(val: Any) -> str:
        if isinstance(val, dict):
            return f"{val.get('state') or ''} {val.get('item_name') or ''}".strip().lower()
        return str(val or "").strip().lower()

    for slot in _CORE_GARMENT_SLOTS:
        if slot == "under_top" and is_male:
            continue
        raw = c_dict.get(slot)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            # Check canonical outfit for commando/braless hints
            c_raw = _slot_raw_str(canon.get(slot))
            if slot == "under_bottom" and any(k in c_raw for k in ("commando", "none", "freeball")):
                commando = True
                items.append({"slot": slot, "name": _DEFAULT_SLOT_FALLBACK_NAMES[slot], "state": "none"})
            elif slot == "under_top" and any(k in c_raw for k in ("bra-less", "braless", "none")):
                braless = True
                items.append({"slot": slot, "name": _DEFAULT_SLOT_FALLBACK_NAMES[slot], "state": "none"})
            continue
        raw_low = _slot_raw_str(raw)
        if slot == "under_bottom" and any(k in raw_low for k in ("commando", "freeball")):
            commando = True
            items.append({"slot": slot, "name": _DEFAULT_SLOT_FALLBACK_NAMES[slot], "state": "none"})
            continue
        if slot == "under_top" and any(k in raw_low for k in ("bra-less", "braless")):
            braless = True
            items.append({"slot": slot, "name": _DEFAULT_SLOT_FALLBACK_NAMES[slot], "state": "none"})
            continue
        if _NA_TOKEN_RE.search(raw_low):
            continue
        st = normalize_garment_state(raw.get("state", STATE_WORN) if isinstance(raw, dict) else raw)
        if st == STATE_NONE:
            if slot == "under_bottom":
                commando = True
                items.append({"slot": slot, "name": _DEFAULT_SLOT_FALLBACK_NAMES[slot], "state": "none"})
            elif slot == "under_top" and not is_male:
                braless = True
                items.append({"slot": slot, "name": _DEFAULT_SLOT_FALLBACK_NAMES[slot], "state": "none"})
            continue
        if st not in (STATE_WORN, STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED):
            st = STATE_WORN
        name = _resolve_garment_display_name(raw, slot, canon)
        items.append({"slot": slot, "name": name, "state": st})

    # Include accessories ONLY when actively changed/removed (keep list tight)
    for slot in _ACCESSORY_GARMENT_SLOTS:
        raw = c_dict.get(slot)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        st = normalize_garment_state(raw.get("state", STATE_WORN) if isinstance(raw, dict) else raw)
        if st in (STATE_DISHEVELED, STATE_DISPLACED, STATE_REMOVED):
            name = _resolve_garment_display_name(raw, slot, canon)
            items.append({"slot": slot, "name": name, "state": st})

    return {
        "items": items,
        "commando": commando,
        "braless": braless,
        "is_fully_clothed": is_actor_fully_clothed(c_dict, gender=gender),
    }


# -----------------------------------------------------------------------------
# Normalized Relational Data Access & FSM Helpers
# -----------------------------------------------------------------------------

def canonical_actor_key(name: str) -> str:
    """Normalizes an actor name into a deterministic slug for DB indexing."""
    if not name or not str(name).strip():
        return "player"
    s = str(name).strip().lower()
    if s in ("player", "you", "user"):
        return "player"
    slug = _ACTOR_CANON_SLUG_RE.sub("_", s).strip("_")
    return slug or "actor"


def find_player_actor_key(actors: dict, party: list = None, session_id: int = 0) -> Optional[str]:
    """Deterministically resolves the dictionary key corresponding to the human player in an actors map."""
    if not actors or not isinstance(actors, dict):
        return None

    # 1a. Fast O(N) exact/normalized key match on "player", "you", "user" before full fuzzy token matching
    exact_map: dict[str, Any] = {}
    for k in actors:
        k_low = str(k).strip().strip("*_`\"' ").lower()
        if k_low not in exact_map:
            exact_map[k_low] = k
        k_norm = _ACTOR_WS_HYPHEN_RE.sub(" ", k_low).strip()
        if k_norm not in exact_map:
            exact_map[k_norm] = k
    for cand in ("player", "you", "user"):
        if cand in exact_map:
            return exact_map[cand]

    # 2. Check party (exact first, then fuzzy _match_actor_key)
    if party and isinstance(party, list):
        for entry in party:
            char = entry[0] if isinstance(entry, (tuple, list)) else entry
            if isinstance(char, dict) and char.get("name"):
                matched = _match_actor_key(char["name"], actors)
                if matched in actors:
                    return matched

    # 3. Check DB if session_id provided
    if session_id:
        try:
            with _get_connection() as conn:
                row = conn.execute(
                    "SELECT actor_name, canonical_key FROM actor_physical_states WHERE session_id=? AND (actor_type='player' OR canonical_key='player')",
                    (session_id,)
                ).fetchone()
                if row:
                    matched = _match_actor_key(row["actor_name"], actors)
                    if matched in actors:
                        return matched
        except Exception:
            pass

    # 1b. Fuzzy fallback on "player", "you", "user" (e.g. "Player (Hero)")
    for cand in ("player", "you", "user"):
        matched = _match_actor_key(cand, actors)
        if matched in actors:
            return matched

    # 4. Fallback: if only one actor exists, it is the player
    if len(actors) == 1:
        return next(iter(actors))

    return None


def get_actor_physical_state(session_id: int, actor_name: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    """Returns normalized physical state dict for an actor including garments."""
    if not session_id or not actor_name:
        return None
    c_key = canonical_actor_key(actor_name)
    a_low = str(actor_name).strip().lower()
    if db.is_in_uow():
        bk_key = ("actor_phys_states_by_key", int(session_id))
        hit_bk, bk_map = db.uow_cache_get(bk_key, conn=conn)
        if not hit_bk and conn is None:
            get_all_actor_physical_states(session_id, conn=conn)
            hit_bk, bk_map = db.uow_cache_get(bk_key, conn=conn)
        if hit_bk and isinstance(bk_map, dict):
            found = bk_map.get(c_key) or bk_map.get(c_key.lower()) or bk_map.get(a_low)
            return db.uow_fast_copy(found) if found is not None else None
    with _get_connection(conn) as c:
        row = c.execute(
            "SELECT * FROM actor_physical_states WHERE session_id=? AND (canonical_key=? OR actor_name=? COLLATE NOCASE)",
            (session_id, c_key, str(actor_name).strip())
        ).fetchone()

        if not row:
            return None

        res = dict(row)
        g_rows = c.execute(
            "SELECT slot, state, item_name, layer_depth FROM actor_garments WHERE session_id=? AND actor_key=? ORDER BY layer_depth DESC, slot ASC",
            (session_id, res["canonical_key"])
        ).fetchall()

        clothing = {}
        garments_list = []
        for g in g_rows:
            g_dict = dict(g)
            garments_list.append(g_dict)
            st = g_dict["state"]
            nm = g_dict.get("item_name")
            if st == STATE_WORN:
                clothing[g_dict["slot"]] = nm if nm else STATE_WORN
            elif st == STATE_NONE and nm and str(nm).strip().lower().startswith("none"):
                clothing[g_dict["slot"]] = nm
            elif nm:
                clothing[g_dict["slot"]] = f"{st} ({nm})"
            else:
                clothing[g_dict["slot"]] = st

        res["clothing"] = clothing
        res["garments"] = garments_list
        try:
            res["canonical_outfit"] = json.loads(res.get("canonical_outfit_json") or "{}")
        except Exception:
            res["canonical_outfit"] = {}
        try:
            res["wardrobe_meta"] = json.loads(res.get("wardrobe_meta_json") or "{}")
        except Exception:
            res["wardrobe_meta"] = {}
        res["active_outfit_preset"] = str(res.get("active_outfit_preset") or "")
        return res


def _load_raw_actor_physical_states(
    session_id: int, conn: Optional[sqlite3.Connection] = None
) -> List[Dict[str, Any]]:
    """Canonical UoW-cached loader for all actor_physical_states rows in `session_id`."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_actor_physical_states", sid)
    hit, cached = db.uow_cache_get(cache_key, conn=conn)
    if hit:
        return db.uow_fast_copy(cached)
    with _get_connection(conn) as c:
        rows = c.execute(
            "SELECT * FROM actor_physical_states WHERE session_id=? ORDER BY id ASC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        db.uow_cache_set(cache_key, db.uow_fast_copy(res), conn=c)
        return res


def _load_raw_actor_garments(
    session_id: int, conn: Optional[sqlite3.Connection] = None
) -> List[Dict[str, Any]]:
    """Canonical UoW-cached loader for all actor_garments rows in `session_id`."""
    if not session_id:
        return []
    sid = int(session_id)
    cache_key = ("raw_actor_garments", sid)
    hit, cached = db.uow_cache_get(cache_key, conn=conn)
    if hit:
        return db.uow_fast_copy(cached)
    with _get_connection(conn) as c:
        rows = c.execute(
            "SELECT * FROM actor_garments WHERE session_id=? ORDER BY id ASC",
            (sid,),
        ).fetchall()
        res = [dict(r) for r in rows]
        db.uow_cache_set(cache_key, db.uow_fast_copy(res), conn=c)
        return res


def get_all_actor_physical_states(session_id: int, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    """Returns all normalized actor physical states for a session."""
    if not session_id:
        return []
    cache_key = ("all_actor_phys_states", int(session_id))
    hit, cached = db.uow_cache_get(cache_key, conn=conn)
    if hit:
        return db.uow_fast_copy(cached)
    with _get_connection(conn) as c:
        rows = _load_raw_actor_physical_states(session_id, conn=c)

        if not rows:
            db.uow_cache_set(cache_key, [], conn=c)
            db.uow_cache_set(("actor_phys_states_by_key", int(session_id)), {}, conn=c)
            return []

        all_garments_raw = sorted(
            _load_raw_actor_garments(session_id, conn=c),
            key=lambda g: (-int(g.get("layer_depth") or 0), str(g.get("slot") or "")),
        )

        from collections import defaultdict
        garments_by_actor: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for g in all_garments_raw:
            ak = str(g.get("actor_key") or "").strip()
            g_dict = {
                "slot": g.get("slot"),
                "state": g.get("state"),
                "item_name": g.get("item_name"),
                "layer_depth": g.get("layer_depth"),
            }
            garments_by_actor[ak].append(g_dict)
            ak_lower = ak.lower()
            if ak_lower != ak:
                garments_by_actor[ak_lower].append(g_dict)

        result = []
        for r in rows:
            res = dict(r)
            c_key = str(res.get("canonical_key") or "").strip()
            actor_garments = garments_by_actor.get(c_key) or garments_by_actor.get(c_key.lower(), [])
            clothing = {}
            garments_list = []
            for g_dict in actor_garments:
                garments_list.append(g_dict)
                st = g_dict["state"]
                nm = g_dict.get("item_name")
                if st == STATE_WORN:
                    clothing[g_dict["slot"]] = nm if nm else STATE_WORN
                elif st == STATE_NONE and nm and str(nm).strip().lower().startswith("none"):
                    clothing[g_dict["slot"]] = nm
                elif nm:
                    clothing[g_dict["slot"]] = f"{st} ({nm})"
                else:
                    clothing[g_dict["slot"]] = st
            res["clothing"] = clothing
            res["garments"] = garments_list
            try:
                res["canonical_outfit"] = json.loads(res.get("canonical_outfit_json") or "{}")
            except Exception:
                res["canonical_outfit"] = {}
            try:
                res["wardrobe_meta"] = json.loads(res.get("wardrobe_meta_json") or "{}")
            except Exception:
                res["wardrobe_meta"] = {}
            res["active_outfit_preset"] = str(res.get("active_outfit_preset") or "")
            result.append(res)
        snap_res = db.uow_fast_copy(result)
        snap_by_key: dict[str, Dict[str, Any]] = {}
        for item in snap_res:
            ck_item = str(item.get("canonical_key") or "").strip()
            nm_item = str(item.get("actor_name") or "").strip().lower()
            if ck_item and ck_item not in snap_by_key:
                snap_by_key[ck_item] = item
            if ck_item and ck_item.lower() not in snap_by_key:
                snap_by_key[ck_item.lower()] = item
            if nm_item and nm_item not in snap_by_key:
                snap_by_key[nm_item] = item
        db.uow_cache_set(cache_key, snap_res, conn=c)
        db.uow_cache_set(("actor_phys_states_by_key", int(session_id)), snap_by_key, conn=c)
        return result


def get_actor_garments(session_id: int, actor_key: str, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    """Returns garments for a specific actor in a session."""
    if not session_id or not actor_key:
        return []
    c_key = canonical_actor_key(actor_key)
    raw_garments = _load_raw_actor_garments(session_id, conn=conn)
    matched = [
        {
            "slot": g.get("slot"),
            "state": g.get("state"),
            "item_name": g.get("item_name"),
            "layer_depth": g.get("layer_depth"),
        }
        for g in raw_garments
        if g.get("actor_key") in (actor_key, c_key)
    ]
    matched.sort(key=lambda g: (-int(g.get("layer_depth") or 0), str(g.get("slot") or "")))
    return matched


def _exec_batch_actor_upserts(c: sqlite3.Connection, actor_rows: list[tuple[Any, ...]]) -> None:
    if not actor_rows:
        return
    for idx in range(0, len(actor_rows), 30):
        chunk = actor_rows[idx : idx + 30]
        placeholders = ", ".join("(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)" for _ in chunk)
        flat_params = [v for row_t in chunk for v in row_t]
        c.execute(
            f"""
            INSERT INTO actor_physical_states (
                session_id, actor_name, canonical_key, actor_type, posture, posture_qualifier,
                relative_target, relative_relation, holding, stance, tether_type, tether_partner,
                composure, is_wet, is_bloodied, climax_count, in_refractory, canonical_outfit_json,
                active_outfit_preset, wardrobe_meta_json, created_at, updated_at
            ) VALUES {placeholders}
            ON CONFLICT(session_id, canonical_key) DO UPDATE SET
                actor_name=excluded.actor_name,
                actor_type=excluded.actor_type,
                posture=excluded.posture,
                posture_qualifier=excluded.posture_qualifier,
                relative_target=excluded.relative_target,
                relative_relation=excluded.relative_relation,
                holding=excluded.holding,
                stance=excluded.stance,
                tether_type=excluded.tether_type,
                tether_partner=excluded.tether_partner,
                composure=excluded.composure,
                is_wet=excluded.is_wet,
                is_bloodied=excluded.is_bloodied,
                climax_count=excluded.climax_count,
                in_refractory=excluded.in_refractory,
                canonical_outfit_json=excluded.canonical_outfit_json,
                active_outfit_preset=excluded.active_outfit_preset,
                wardrobe_meta_json=excluded.wardrobe_meta_json,
                updated_at=excluded.updated_at
            """,
            flat_params,
        )


def _exec_batch_garment_upserts(c: sqlite3.Connection, garment_rows: list[tuple[Any, ...]]) -> None:
    if not garment_rows:
        return
    for idx in range(0, len(garment_rows), 100):
        chunk = garment_rows[idx : idx + 100]
        placeholders = ", ".join("(?, ?, ?, ?, ?, ?, ?)" for _ in chunk)
        flat_params = [v for row_t in chunk for v in row_t]
        c.execute(
            f"""
            INSERT INTO actor_garments (
                session_id, actor_key, slot, state, item_name, layer_depth, updated_at
            ) VALUES {placeholders}
            ON CONFLICT(session_id, actor_key, slot) DO UPDATE SET
                state=excluded.state,
                item_name=excluded.item_name,
                layer_depth=excluded.layer_depth,
                updated_at=excluded.updated_at
            """,
            flat_params,
        )


def _prepare_actor_physical_state_writes(
    c: sqlite3.Connection,
    session_id: int,
    actor_name: str,
    state_data: Dict[str, Any],
    garments: Optional[Dict[str, Any]] = None,
    *,
    now: float,
    preloaded_existing_row: Optional[Dict[str, Any]] = None,
    preloaded_existing_garments: Optional[Dict[str, Dict[str, Any]]] = None,
    existing_loaded: bool = False,
    skip_if_unchanged: bool = False,
) -> tuple[Optional[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Computes pending `(actor_row_or_None, garment_rows)` for normalized physical state upsert."""
    state_data = state_data if isinstance(state_data, dict) else {}
    c_key = canonical_actor_key(actor_name)
    if existing_loaded:
        ex = dict(preloaded_existing_row) if isinstance(preloaded_existing_row, dict) else {}
    else:
        existing_row = c.execute(
            "SELECT * FROM actor_physical_states WHERE session_id=? AND canonical_key=?",
            (session_id, c_key),
        ).fetchone()
        ex = dict(existing_row) if existing_row else {}

    actor_type = state_data.get("actor_type") or ex.get("actor_type")
    if not actor_type:
        if c_key == "player":
            actor_type = "player"
        else:
            import db as _db_phys
            p_names_key = ("session_player_char_names", int(session_id))
            hit_pn, cached_pn = _db_phys.uow_cache_get(p_names_key, conn=c)
            if hit_pn and isinstance(cached_pn, (frozenset, set)):
                p_names = cached_pn
            else:
                p_rows = c.execute(
                    """SELECT LOWER(ch.name) FROM characters ch
                       JOIN sessions s ON (s.character_id = ch.id OR ch.active_session_id = s.id OR s.host_user_id = ch.user_id)
                       WHERE s.id = ?""",
                    (session_id,),
                ).fetchall()
                p_names = frozenset(str(r[0] or "").strip() for r in p_rows if r and r[0])
                _db_phys.uow_cache_set(p_names_key, p_names, conn=c)
            actor_type = "player" if str(actor_name).strip().lower() in p_names else "npc"

    posture = state_data["posture"] if "posture" in state_data and state_data["posture"] is not None else ex.get("posture", "standing")
    posture_qualifier = (
        state_data["posture_qualifier"]
        if "posture_qualifier" in state_data and state_data["posture_qualifier"] is not None
        else ex.get("posture_qualifier", "")
    )
    if "relative_target" in state_data or "relative_position" in state_data:
        relative_target = state_data.get("relative_target") or state_data.get("relative_position") or ""
    else:
        relative_target = ex.get("relative_target", "")
    relative_relation = (
        state_data["relative_relation"]
        if "relative_relation" in state_data and state_data["relative_relation"] is not None
        else ex.get("relative_relation", "")
    )
    holding = state_data["holding"] if "holding" in state_data and state_data["holding"] is not None else ex.get("holding", "Empty hands")
    stance = state_data["stance"] if "stance" in state_data and state_data["stance"] is not None else ex.get("stance", "Neutral")

    if "tether_type" in state_data or "tether" in state_data:
        raw_tether = str(state_data.get("tether") or state_data.get("tether_partner") or "")
        tether_type = state_data.get("tether_type") or (
            "restrained" if any(k in raw_tether.lower() for k in ("restrain", "bound", "tied", "shackled", "handcuffed", "pinned down")) else "none"
        )
    else:
        tether_type = ex.get("tether_type", "none")

    if "tether" in state_data and state_data.get("tether"):
        tether_partner = str(state_data["tether"])
    elif "tether_partner" in state_data:
        tether_partner = str(state_data.get("tether_partner") or "")
    elif "tether" in state_data:
        tether_partner = ""
    else:
        tether_partner = ex.get("tether_partner", "")

    if "composure" in state_data and state_data["composure"] is not None:
        composure = state_data["composure"]
    elif isinstance(state_data.get("status_effects"), list):
        inferred_comp = None
        for se in state_data["status_effects"]:
            se_low = str(se or "").strip().lower()
            for vc in VALID_COMPOSURE_STATES:
                if vc != COMPOSURE_COMPOSED and vc in se_low:
                    inferred_comp = vc
                    break
            if inferred_comp:
                break
        composure = inferred_comp or ex.get("composure", COMPOSURE_COMPOSED)
    else:
        composure = ex.get("composure", COMPOSURE_COMPOSED)
    is_wet = (1 if state_data.get("is_wet") else 0) if "is_wet" in state_data else int(ex.get("is_wet") or 0)
    is_bloodied = (1 if state_data.get("is_bloodied") else 0) if "is_bloodied" in state_data else int(ex.get("is_bloodied") or 0)
    climax_count = int(state_data.get("climax_count") or 0) if "climax_count" in state_data else int(ex.get("climax_count") or 0)
    in_refractory = (1 if state_data.get("in_refractory") else 0) if "in_refractory" in state_data else int(ex.get("in_refractory") or 0)

    outfit_raw = state_data.get("canonical_outfit_json") or state_data.get("canonical_outfit")
    if outfit_raw:
        canonical_outfit_json = json.dumps(outfit_raw) if isinstance(outfit_raw, dict) else str(outfit_raw)
    else:
        canonical_outfit_json = ex.get("canonical_outfit_json") or "{}"

    active_outfit_preset = (
        str(state_data["active_outfit_preset"])
        if "active_outfit_preset" in state_data and state_data["active_outfit_preset"] is not None
        else str(ex.get("active_outfit_preset") or "")
    )
    wmeta_raw = state_data.get("wardrobe_meta_json") or state_data.get("wardrobe_meta")
    if wmeta_raw is not None:
        wardrobe_meta_json = json.dumps(wmeta_raw) if isinstance(wmeta_raw, dict) else str(wmeta_raw)
    else:
        wardrobe_meta_json = ex.get("wardrobe_meta_json") or "{}"

    if existing_loaded:
        existing_garments_map = (
            {str(k): dict(v) for k, v in preloaded_existing_garments.items()}
            if isinstance(preloaded_existing_garments, dict)
            else {}
        )
    else:
        existing_garments_rows = c.execute(
            "SELECT slot, state, item_name, layer_depth FROM actor_garments WHERE session_id=? AND actor_key=?",
            (session_id, c_key),
        ).fetchall()
        existing_garments_map = {str(r["slot"]): dict(r) for r in existing_garments_rows}

    resolved_garment_rows: list[tuple[str, str, str, int]] = []
    if garments is not None and isinstance(garments, dict):
        for raw_slot, g_info in garments.items():
            slot = _canonical_clothing_slot(raw_slot)
            prev_g = existing_garments_map.get(slot) or {}
            if isinstance(g_info, dict):
                st = normalize_garment_state(str(g_info.get("state", STATE_WORN)))
                item_name = str(g_info["item_name"]) if "item_name" in g_info and g_info["item_name"] is not None else str(prev_g.get("item_name") or "")
                layer_depth = int(g_info.get("layer_depth", prev_g.get("layer_depth", SLOT_LAYER_DEPTHS.get(slot, 2))))
            else:
                raw_str = str(g_info or "")
                raw_strip = raw_str.strip()
                st = normalize_garment_state(raw_str)
                if st == STATE_NONE and raw_strip.lower().startswith("none ("):
                    item_name = raw_strip
                else:
                    m = _STATE_PREFIX_PARENS_RE.match(raw_strip)
                    item_name = m.group(1).strip() if m else ""
                if not item_name and st != STATE_WORN:
                    cand_nm = _strip_garment_state_affixes(raw_strip)
                    if (
                        cand_nm
                        and cand_nm.lower() not in VALID_GARMENT_STATES
                        and cand_nm.lower() not in _GENERIC_GARMENT_WORDS
                    ):
                        item_name = cand_nm
                if not item_name and st == STATE_WORN and raw_strip.lower() not in (STATE_WORN, "clothed", "on"):
                    item_name = raw_strip
                if not item_name and st != STATE_NONE and prev_g.get("item_name"):
                    item_name = str(prev_g["item_name"])
                layer_depth = int(prev_g.get("layer_depth", SLOT_LAYER_DEPTHS.get(slot, 2)))
            resolved_garment_rows.append((slot, st, item_name, layer_depth))

    # Auto-snapshot initial canonical outfit if none exists yet and worn named garments are provided
    if canonical_outfit_json in ("", "{}") and resolved_garment_rows:
        snap_outfit = {}
        for slot, st, item_name, _ in resolved_garment_rows:
            if st == STATE_NONE:
                snap_outfit[slot] = STATE_NONE
            elif item_name and item_name.lower() not in ("clothed", "worn"):
                snap_outfit[slot] = item_name
        if snap_outfit:
            canonical_outfit_json = json.dumps(snap_outfit)

    actor_unchanged = bool(
        skip_if_unchanged
        and ex
        and (
            ex.get("actor_name"),
            ex.get("actor_type"),
            ex.get("posture"),
            ex.get("posture_qualifier"),
            ex.get("relative_target"),
            ex.get("relative_relation"),
            ex.get("holding"),
            ex.get("stance"),
            ex.get("tether_type"),
            ex.get("tether_partner"),
            ex.get("composure"),
            int(ex.get("is_wet") or 0),
            int(ex.get("is_bloodied") or 0),
            int(ex.get("climax_count") or 0),
            int(ex.get("in_refractory") or 0),
            ex.get("canonical_outfit_json"),
            ex.get("active_outfit_preset"),
            ex.get("wardrobe_meta_json"),
        ) == (
            actor_name,
            actor_type,
            posture,
            posture_qualifier,
            relative_target,
            relative_relation,
            holding,
            stance,
            tether_type,
            tether_partner,
            composure,
            is_wet,
            is_bloodied,
            climax_count,
            in_refractory,
            canonical_outfit_json,
            active_outfit_preset,
            wardrobe_meta_json,
        )
    )
    actor_row: Optional[tuple[Any, ...]] = None
    if not actor_unchanged:
        actor_row = (
            session_id, actor_name, c_key, actor_type, posture, posture_qualifier,
            relative_target, relative_relation, holding, stance, tether_type, tether_partner,
            composure, is_wet, is_bloodied, climax_count, in_refractory, canonical_outfit_json,
            active_outfit_preset, wardrobe_meta_json, now, now,
        )

    garment_params: list[tuple[Any, ...]] = []
    for slot, st, item_name, layer_depth in resolved_garment_rows:
        if skip_if_unchanged:
            prev_g = existing_garments_map.get(slot)
            if (
                prev_g is not None
                and str(prev_g.get("state") or "") == str(st or "")
                and str(prev_g.get("item_name") or "") == str(item_name or "")
                and int(prev_g.get("layer_depth") or 0) == int(layer_depth)
            ):
                continue
        garment_params.append((session_id, c_key, slot, st, item_name, layer_depth, now))
    return actor_row, garment_params


def upsert_actor_physical_state(
    session_id: int,
    actor_name: str,
    state_data: Dict[str, Any],
    garments: Optional[Dict[str, Any]] = None,
    conn: Optional[sqlite3.Connection] = None,
    *,
    preloaded_existing_row: Optional[Dict[str, Any]] = None,
    preloaded_existing_garments: Optional[Dict[str, Dict[str, Any]]] = None,
    existing_loaded: bool = False,
    skip_if_unchanged: bool = False,
) -> None:
    """Upserts normalized actor physical state and garment layers while preserving omitted fields."""
    if not session_id or not actor_name:
        return
    now = time.time()
    with _get_connection(conn) as c:
        actor_row, garment_rows = _prepare_actor_physical_state_writes(
            c,
            session_id,
            actor_name,
            state_data,
            garments=garments,
            now=now,
            preloaded_existing_row=preloaded_existing_row,
            preloaded_existing_garments=preloaded_existing_garments,
            existing_loaded=existing_loaded,
            skip_if_unchanged=skip_if_unchanged,
        )
        if actor_row is not None:
            _exec_batch_actor_upserts(c, [actor_row])
        if garment_rows:
            _exec_batch_garment_upserts(c, garment_rows)


def sync_state_dict_to_db(
    session_id: int,
    state_dict: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
    *,
    preloaded_actors: Optional[list[dict[str, Any]]] = None,
    preloaded_garments: Optional[list[dict[str, Any]]] = None,
) -> bool:
    """Synchronizes full physical_state dictionary to normalized database tables."""
    if not session_id or not isinstance(state_dict, dict):
        return False
    actors = state_dict.get("actors")
    if actors is None or not isinstance(actors, dict):
        return False
    with _get_connection(conn) as c:
        tc_before = c.total_changes
        actor_rows_src = (
            preloaded_actors
            if preloaded_actors is not None
            else _load_raw_actor_physical_states(session_id, conn=c)
        )
        existing_actors = {
            str(r["canonical_key"]): r
            for r in actor_rows_src
            if r.get("canonical_key") is not None
        }
        garment_rows_src = (
            preloaded_garments
            if preloaded_garments is not None
            else _load_raw_actor_garments(session_id, conn=c)
        )
        existing_garments_by_actor: dict[str, dict[str, dict[str, Any]]] = {}
        for gr in garment_rows_src:
            ak = str(gr.get("actor_key") or "").strip()
            slot_k = str(gr.get("slot") or "")
            existing_garments_by_actor.setdefault(ak, {})[slot_k] = {
                "slot": gr.get("slot"),
                "state": gr.get("state"),
                "item_name": gr.get("item_name"),
                "layer_depth": gr.get("layer_depth"),
            }

        current_keys = []
        now = time.time()
        actor_rows_batch: list[tuple[Any, ...]] = []
        garment_rows_batch: list[tuple[Any, ...]] = []
        for actor_name, a_data in actors.items():
            if isinstance(a_data, dict):
                norm_a = dict(a_data)
                if "tether" not in norm_a and "tether_partner" not in norm_a:
                    norm_a["tether_type"] = "none"
                    norm_a["tether_partner"] = ""
                if "relative_position" not in norm_a and "relative_target" not in norm_a:
                    norm_a["relative_target"] = ""
                garments = norm_a.get("clothing") if "clothing" in norm_a else None
                ck = canonical_actor_key(actor_name)
                a_row, g_rows = _prepare_actor_physical_state_writes(
                    c,
                    session_id,
                    actor_name,
                    norm_a,
                    garments=garments,
                    now=now,
                    preloaded_existing_row=existing_actors.get(ck),
                    preloaded_existing_garments=existing_garments_by_actor.get(ck),
                    existing_loaded=True,
                    skip_if_unchanged=True,
                )
                if a_row is not None:
                    actor_rows_batch.append(a_row)
                if g_rows:
                    garment_rows_batch.extend(g_rows)
                current_keys.append(ck)
        if actor_rows_batch:
            _exec_batch_actor_upserts(c, actor_rows_batch)
        if garment_rows_batch:
            _exec_batch_garment_upserts(c, garment_rows_batch)
        if current_keys:
            current_key_set = set(current_keys)
            stale_actor_keys = set(existing_actors.keys()) - current_key_set
            stale_garment_keys = set(existing_garments_by_actor.keys()) - current_key_set
            if stale_actor_keys:
                placeholders = ",".join("?" for _ in current_keys)
                c.execute(f"DELETE FROM actor_physical_states WHERE session_id=? AND canonical_key NOT IN ({placeholders})", [session_id] + current_keys)
            if stale_garment_keys:
                placeholders = ",".join("?" for _ in current_keys)
                c.execute(f"DELETE FROM actor_garments WHERE session_id=? AND actor_key NOT IN ({placeholders})", [session_id] + current_keys)
        else:
            if existing_actors:
                c.execute("DELETE FROM actor_physical_states WHERE session_id=?", (session_id,))
            if existing_garments_by_actor:
                c.execute("DELETE FROM actor_garments WHERE session_id=?", (session_id,))
        return bool(c.total_changes != tc_before)


def materialize_session_physical_state(session_id: int, conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """
    Invariant 7: Normalized Read Projection.
    Reads actor state & garments exclusively from actor_physical_states + actor_garments,
    and merges scene-level room metadata (props, intimate_contact, combat_focus, dropped_items, climax_state).
    """
    if not session_id:
        return {}
    cache_key = ("phys_state", int(session_id))
    hit, cached = db.uow_cache_get(cache_key, conn=conn)
    if hit:
        return db.uow_fast_copy(cached)
    with _get_connection(conn) as c:
        ps_key = ("session_physical_state_json", int(session_id))
        hit_ps, raw_phys_val = db.uow_cache_get(ps_key, conn=c)
        if not hit_ps:
            existing_json_row = c.execute("SELECT physical_state_json FROM sessions WHERE id=?", (session_id,)).fetchone()
            raw_phys_val = (existing_json_row["physical_state_json"] if existing_json_row else None) or "{}"
            db.uow_cache_set(ps_key, raw_phys_val, conn=c)
        existing_data = {}
        if raw_phys_val:
            try:
                parsed = json.loads(raw_phys_val)
                if isinstance(parsed, dict):
                    existing_data = parsed
            except Exception:
                existing_data = {}

        actors_list = get_all_actor_physical_states(session_id, conn=c)
        if not actors_list and not existing_data:
            db.uow_cache_set(cache_key, {}, conn=c)
            return {}

        actors_dict = {}
        _actor_actions = existing_data.get("actor_actions") if isinstance(existing_data.get("actor_actions"), dict) else {}
        for a in actors_list:
            a_name = a["actor_name"]
            actor_entry = {
                "actor_type": a.get("actor_type") or "npc",
                "posture": a["posture"],
                "holding": a["holding"],
                "stance": a["stance"],
                "composure": a["composure"],
                "is_wet": bool(a["is_wet"]),
                "is_bloodied": bool(a["is_bloodied"]),
                "climax_count": a["climax_count"],
                "in_refractory": bool(a["in_refractory"]),
                "clothing": a.get("clothing") or {},
                "tether_type": a.get("tether_type") or "none",
                "tether_partner": a.get("tether_partner") or "",
            }
            _ca = _actor_actions.get(canonical_actor_key(a_name))
            if _ca:
                actor_entry["current_action"] = str(_ca)
            if a.get("relative_target"):
                actor_entry["relative_position"] = a["relative_target"]
            if a.get("tether_partner"):
                actor_entry["tether"] = a["tether_partner"]
            if a.get("canonical_outfit"):
                actor_entry["canonical_outfit"] = a["canonical_outfit"]
            if a.get("active_outfit_preset"):
                actor_entry["active_outfit_preset"] = str(a["active_outfit_preset"])
            if a.get("wardrobe_meta"):
                actor_entry["wardrobe_meta"] = a["wardrobe_meta"]
            actors_dict[a_name] = actor_entry

        res = {
            "actors": actors_dict,
            "props": existing_data.get("props") or {},
            "intimate_contact": existing_data.get("intimate_contact", "none"),
            "combat_focus": existing_data.get("combat_focus", "none"),
            "dropped_items": existing_data.get("dropped_items") or [],
            "climax_state": existing_data.get("climax_state") or {"partner_climaxed": False, "player_climaxed": False, "partner_climaxes": {}},
        }
        if "excitement" in existing_data:
            res["excitement"] = existing_data["excitement"]
        if "intimacy_flow" in existing_data and isinstance(existing_data["intimacy_flow"], dict):
            res["intimacy_flow"] = copy.deepcopy(existing_data["intimacy_flow"])
        _flow_meta = res.get("intimacy_flow") if isinstance(res.get("intimacy_flow"), dict) else {}
        if existing_data.get("scene_position") or _flow_meta.get("scene_position"):
            res["scene_position"] = str(existing_data.get("scene_position") or _flow_meta.get("scene_position") or "")
        if existing_data.get("contact_surface") or _flow_meta.get("contact_surface"):
            res["contact_surface"] = str(existing_data.get("contact_surface") or _flow_meta.get("contact_surface") or "")
        if "room_layout" in existing_data:
            res["room_layout"] = existing_data["room_layout"]
        if "dropped_item_meta" in existing_data and isinstance(existing_data["dropped_item_meta"], dict):
            res["dropped_item_meta"] = existing_data["dropped_item_meta"]
        if "pockets_emptied" in existing_data and isinstance(existing_data["pockets_emptied"], list):
            res["pockets_emptied"] = existing_data["pockets_emptied"]

        db.uow_cache_set(cache_key, db.uow_fast_copy(res), conn=c)
        return res


def ensure_lazy_migration(session_id: int, legacy_state: Optional[Dict[str, Any]] = None, conn: Optional[sqlite3.Connection] = None) -> None:
    """
    Invariant 6: Transparent Lazy Migration.
    If actor_physical_states has 0 rows for a session, hydrates from sessions.physical_state_json.
    """
    if not session_id:
        return
    with _get_connection(conn) as c:
        cnt_row = c.execute("SELECT COUNT(*) FROM actor_physical_states WHERE session_id=?", (session_id,)).fetchone()
        if cnt_row and cnt_row[0] > 0:
            return

        state = legacy_state
        if state is None:
            row = c.execute("SELECT physical_state_json FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row and row["physical_state_json"]:
                try:
                    state = json.loads(row["physical_state_json"])
                except Exception:
                    state = None

        if isinstance(state, dict) and state.get("actors"):
            sync_state_dict_to_db(session_id, state, conn=c)
