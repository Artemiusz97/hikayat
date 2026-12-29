"""Cross-mode physical continuity helpers for player aliases, posture shifts, gear/garments, holding lifecycle, and conditions.

Belongs here: deterministic posture/holding/accessory action parsing (backed by Layer-1 5-locale lexicon),
Desire Room smart accessory filter, nested-facility same-building checks, 3-way holding classification,
unified weather/hygiene condition reconciliation, and conservative 2nd-person prose safety nets.
Does not belong here: SQLite persistence (`garments_db.py`) or LLM prompt formatting (`prompt_builder.py`).
"""
from __future__ import annotations

import functools
import re
from typing import Any, Dict, Iterable, Mapping, Optional, Set, Tuple

import db
from content.data_paths import (
    load_physical_continuity_lexicon,
    register_catalog_cache_clear_hook,
)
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
    r"\b(?:don'?t|do\s+not|never|without|refuse\s+to|won'?t|can'?t|cannot|not\s+to|avoid|instead\s+of|"
    r"nie|bez|jangan|tidak|nicht|ohne)\s+|(?:不要|别|没有|不)",
    re.IGNORECASE,
)
_CONDITIONAL_RE = re.compile(
    r"\b(?:if\s+you|whether\s+to|could\s+you|should\s+you|want\s+to|might\s+want|ready\s+to|"
    r"jeśli|gdyby|czy|jika|kalau|wenn|falls|ob)\b|(?:如果|是否|要不要)",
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


def _compile_word_union(tokens: Iterable[str]) -> re.Pattern[str]:
    """Compile a Unicode-safe phrase/word union pattern (handles Latin word boundaries and CJK substrings)."""
    latin_parts: list[str] = []
    cjk_parts: list[str] = []
    for raw in tokens:
        t = str(raw or "").strip()
        if not t:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in t):
            cjk_parts.append(re.escape(t))
        else:
            latin_parts.append(t if ("\\" in t or "(" in t) else re.escape(t))
    branches: list[str] = []
    if latin_parts:
        branches.append(r"\b(?:" + "|".join(latin_parts) + r")\b")
    if cjk_parts:
        branches.append("(?:" + "|".join(cjk_parts) + ")")
    if not branches:
        return re.compile(r"(?!x)x")
    return re.compile("|".join(branches), re.IGNORECASE)


def _compile_plain_noun_union(tokens: Iterable[str]) -> re.Pattern[str]:
    latin_parts: list[str] = []
    cjk_parts: list[str] = []
    for raw in tokens:
        t = str(raw or "").strip()
        if not t:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in t):
            cjk_parts.append(re.escape(t))
        else:
            latin_parts.append(re.escape(t))
    branches: list[str] = []
    if latin_parts:
        branches.append(r"\b(?:" + "|".join(latin_parts) + r")\b")
    if cjk_parts:
        branches.append("(?:" + "|".join(cjk_parts) + ")")
    if not branches:
        return re.compile(r"(?!x)x")
    return re.compile("|".join(branches), re.IGNORECASE)


@functools.lru_cache(maxsize=1)
def _get_compiled_lexicon() -> Dict[str, Any]:
    raw = load_physical_continuity_lexicon() or {}

    posture_patterns: list[tuple[str, re.Pattern[str]]] = []
    raw_postures = raw.get("posture_patterns") or {}
    for canon_pos in ("standing", "crouching", "kneeling", "seated", "lying", "leaning"):
        pats = raw_postures.get(canon_pos) or []
        if pats:
            posture_patterns.append((canon_pos, _compile_word_union(pats)))

    slot_keywords: dict[str, tuple[str, ...]] = {}
    slot_patterns: dict[str, re.Pattern[str]] = {}
    for slot, kws in (raw.get("slot_keywords") or {}).items():
        clean_kws = tuple(str(k).strip().lower() for k in (kws or ()) if str(k).strip())
        slot_keywords[slot] = clean_kws
        slot_patterns[slot] = _compile_plain_noun_union(clean_kws)

    weapon_nouns = tuple(str(w).strip().lower() for w in (raw.get("weapon_nouns") or ()) if str(w).strip())
    portable_nouns = tuple(str(w).strip().lower() for w in (raw.get("portable_prop_nouns") or ()) if str(w).strip())
    umbrella_nouns = tuple(str(w).strip().lower() for w in (raw.get("umbrella_nouns") or ()) if str(w).strip())
    verb_groups = raw.get("verb_groups") or {}

    sp_markers = raw.get("second_person_subject_markers") or [r"\byou(?:r|rs|rself)?\b"]
    sp_pattern = re.compile("|".join(f"(?:{p})" for p in sp_markers), re.IGNORECASE)

    wash_venue_tokens = tuple(
        str(t).strip().lower() for t in (raw.get("wash_venue_tokens") or ()) if str(t).strip()
    )
    rain_arches = frozenset(
        str(t).strip().lower() for t in (raw.get("rain_weather_archetypes") or ("light_rain", "heavy_rain", "thunderstorm", "blizzard")) if str(t).strip()
    )
    keep_umb_phrases = tuple(
        str(t).strip().lower() for t in (raw.get("keep_umbrella_indoor_phrases") or ()) if str(t).strip()
    )

    return {
        "raw": raw,
        "posture_patterns": tuple(posture_patterns),
        "slot_keywords": slot_keywords,
        "slot_patterns": slot_patterns,
        "weapon_nouns": weapon_nouns,
        "weapon_re": _compile_plain_noun_union(weapon_nouns),
        "portable_nouns": portable_nouns,
        "portable_re": _compile_plain_noun_union(portable_nouns),
        "umbrella_nouns": umbrella_nouns,
        "umbrella_re": _compile_plain_noun_union(umbrella_nouns),
        "remove_re": _compile_word_union(verb_groups.get("remove") or ()),
        "don_re": _compile_word_union(verb_groups.get("don") or ()),
        "stow_re": _compile_word_union(verb_groups.get("stow") or ()),
        "draw_re": _compile_word_union(verb_groups.get("draw") or ()),
        "wash_re": _compile_word_union(verb_groups.get("wash_clean") or ()),
        "second_person_re": sp_pattern,
        "wash_venue_tokens": wash_venue_tokens,
        "rain_weather_archetypes": rain_arches,
        "keep_umbrella_indoor_phrases": keep_umb_phrases,
    }


register_catalog_cache_clear_hook(_get_compiled_lexicon.cache_clear)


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


def is_umbrella_item(text: Any) -> bool:
    """Return True when text references an umbrella/parasol across all 5 locales."""
    clean = str(text or "").strip()
    if not clean:
        return False
    return bool(_get_compiled_lexicon()["umbrella_re"].search(clean))


def _item_tokens(item_name: str | None) -> Set[str]:
    if not item_name:
        return set()
    return {
        tok for tok in re.findall(r"[a-z0-9]+", str(item_name).lower())
        if len(tok) >= 4 and tok not in ("with", "from", "your", "issue", "bureau", "standard", "worn", "leather", "iron", "steel")
    }


def classify_holding_kind(
    holding: Any,
    *,
    equipped_weapon: str | None = None,
    room_props: Iterable[str] = (),
) -> str:
    """Classify a `holding` string into `'empty' | 'room_prop' | 'portable_prop' | 'weapon'`."""
    if normalize_holding_is_empty(holding):
        return "empty"
    raw = str(holding or "").strip()
    low = raw.lower()
    props_low = {str(p).strip().lower() for p in (room_props or ()) if str(p).strip()}
    if low in props_low:
        return "room_prop"
    lex = _get_compiled_lexicon()
    eq_low = str(equipped_weapon or "").strip().lower()
    if eq_low and (low == eq_low or eq_low in low):
        return "weapon"
    if lex["weapon_re"].search(raw):
        return "weapon"
    if lex["umbrella_re"].search(raw) or lex["portable_re"].search(raw):
        return "portable_prop"
    return "weapon"


def is_wash_or_bath_action(action_text: str) -> bool:
    """Return True when action_text contains a 5-locale wash/shower/bath/clean-up cue."""
    clean = _strip_quotes(action_text).strip()
    if not clean:
        return False
    return bool(_get_compiled_lexicon()["wash_re"].search(clean))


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


def _climb_to_facility_id(session_id: int, start_nid: str, *, max_hops: int = 4) -> str:
    cur_id = str(start_nid or "").strip()
    visited: set[str] = set()
    hops = 0
    while cur_id and cur_id not in visited and hops <= max_hops:
        visited.add(cur_id)
        hops += 1
        node = db.get_world_node(session_id, cur_id)
        if not isinstance(node, Mapping):
            break
        n_type = str(node.get("node_type") or "").strip().upper()
        if n_type == "FACILITY":
            return str(node.get("node_id") or cur_id).strip()
        cur_id = str(node.get("parent_id") or "").strip()
    return ""


def are_locations_same_building(
    session_id: int,
    old_node_id: str = "",
    new_node_id: str = "",
    old_loc: str = "",
    new_loc: str = "",
    *,
    nodes_by_id: Mapping[str, Any] | None = None,
) -> bool:
    """Return True when two locations belong to the same enclosing FACILITY (supports depth-3 nested rooms)."""
    old_nid = str(old_node_id or "").strip()
    new_nid = str(new_node_id or "").strip()
    if old_nid and new_nid and old_nid == new_nid:
        return True
    if old_nid and new_nid:
        if isinstance(nodes_by_id, Mapping) and old_nid in nodes_by_id and new_nid in nodes_by_id:
            from mechanics.world.locations.room_tree import get_owning_facility_in_memory

            old_fac = get_owning_facility_in_memory(old_nid, nodes_by_id)
            new_fac = get_owning_facility_in_memory(new_nid, nodes_by_id)
            if isinstance(old_fac, Mapping) and isinstance(new_fac, Mapping):
                of_id = str(old_fac.get("node_id") or "").strip()
                nf_id = str(new_fac.get("node_id") or "").strip()
                if of_id and nf_id:
                    return of_id == nf_id
            old_n = nodes_by_id.get(old_nid) or {}
            new_n = nodes_by_id.get(new_nid) or {}
            op = str(old_n.get("parent_id") or "").strip()
            np = str(new_n.get("parent_id") or "").strip()
            return bool((op and op == np) or op == new_nid or np == old_nid)
        if session_id:
            try:
                old_fac_id = _climb_to_facility_id(session_id, old_nid)
                new_fac_id = _climb_to_facility_id(session_id, new_nid)
                if old_fac_id and new_fac_id:
                    return old_fac_id == new_fac_id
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
    lex = _get_compiled_lexicon()
    for canon_pos, pat in lex["posture_patterns"]:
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


def _matches_slot_keyword(text_low: str, slot: str, current_val: str = "", canon_val: str = "") -> bool:
    lex = _get_compiled_lexicon()
    pat = lex["slot_patterns"].get(slot)
    if pat and pat.search(text_low):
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
    """Deterministically detect 5-locale weapon/prop stow/draw and accessory/outerwear remove/re-don actions."""
    clean = _strip_quotes(action_text).strip()
    low = clean.lower()
    result: Dict[str, Any] = {"clothing_updates": {}, "holding": None}
    if not clean:
        return result

    lex = _get_compiled_lexicon()
    cloth_map = dict(clothing or {})
    canon_map = dict(canonical_outfit or {})

    # 1. Accessory / outerwear remove or re-don (child-safe across all modes)
    m_rem = lex["remove_re"].search(clean)
    m_don = lex["don_re"].search(clean)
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
            if slot == SLOT_HEAD and re.search(r"\bhood\b|kaptur|kapuze|兜帽", low) and re.search(r"\blower\b|opuść|senken|放下", low):
                result["clothing_updates"][slot] = "Removed"
            elif cur_v and cur_norm not in (STATE_REMOVED, STATE_NONE):
                result["clothing_updates"][slot] = "Removed"

    # 2. Weapon / portable prop stow vs draw
    hold_tokens = _item_tokens(current_holding)
    eq_tokens = _item_tokens(equipped_weapon)
    mentions_weapon = bool(lex["weapon_re"].search(clean))
    mentions_portable = bool(lex["portable_re"].search(clean) or lex["umbrella_re"].search(clean))
    mentions_held = bool(hold_tokens and any(t in low for t in hold_tokens))
    mentions_eq = bool(eq_tokens and any(t in low for t in eq_tokens))

    m_stow = lex["stow_re"].search(clean)
    m_draw = lex["draw_re"].search(clean)
    stow_ok = bool(m_stow and not _is_negated_match(clean, m_stow.start()))
    draw_ok = bool(m_draw and not _is_negated_match(clean, m_draw.start()))

    if stow_ok and (mentions_weapon or mentions_held or mentions_portable) and not normalize_holding_is_empty(current_holding):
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
    """Conservative 5-locale 2nd-person non-quoted prose fallback when @@META omits unambiguous self-transitions."""
    out: Dict[str, Any] = {"clothing_updates": {}, "holding": None, "posture": None}
    if not isinstance(player_actor, Mapping):
        return out
    lex = _get_compiled_lexicon()
    seen_cloth = set(meta_cloth_slots or set())
    prose = _strip_quotes(f"{outcome_narrative or ''}\n{next_narrative or ''}")
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s*|\n+", prose) if s.strip()]
    cloth_map = dict(player_actor.get("clothing") or {}) if isinstance(player_actor.get("clothing"), Mapping) else {}
    cur_hold = str(player_actor.get("holding") or "")
    cur_posture = str(player_actor.get("posture") or "")
    hold_tokens = _item_tokens(cur_hold) | _item_tokens(equipped_weapon)

    second_person_sents = [
        s for s in sentences
        if lex["second_person_re"].search(s) and not _CONDITIONAL_RE.search(s)
    ]

    # 1. Glove removal detected from player's own posture OR unambiguous 2nd-person prose
    if SLOT_GLOVES not in seen_cloth:
        g_val = str(cloth_map.get(SLOT_GLOVES) or "")
        if g_val and normalize_garment_state(g_val) not in (STATE_REMOVED, STATE_NONE):
            if re.search(r"\b(?:bare\s+hands?|free\s+of\s+gloves?|gołymi\s+dłońmi|tangan\s+kosong|bloße[n]?\s+hände[n]?)\b|光着手|赤手", cur_posture, re.IGNORECASE):
                out["clothing_updates"][SLOT_GLOVES] = "Removed"
            else:
                g_pat = lex["slot_patterns"].get(SLOT_GLOVES)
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
                    m_rem_g = lex["remove_re"].search(s)
                    if m_rem_g and not _is_negated_match(s, m_rem_g.start()) and g_pat and g_pat.search(s):
                        out["clothing_updates"][SLOT_GLOVES] = "Removed"
                        break

    # 2. Other accessory/outerwear unambiguous removal across 5 locales
    for slot in (SLOT_HEAD, SLOT_FACE, SLOT_FOOTWEAR, SLOT_OUTERWEAR):
        if slot in seen_cloth or slot in out["clothing_updates"]:
            continue
        cur_v = str(cloth_map.get(slot) or "")
        if not cur_v or normalize_garment_state(cur_v) in (STATE_REMOVED, STATE_NONE):
            continue
        s_pat = lex["slot_patterns"].get(slot)
        if not s_pat:
            continue
        for s in second_person_sents:
            m_rem_s = lex["remove_re"].search(s)
            if m_rem_s and not _is_negated_match(s, m_rem_s.start()) and s_pat.search(s):
                # Require English remove verbs to explicitly say 'off'/'remove'/'peel'/'shed'/'strip' (avoid 'drop'/'lower')
                if m_rem_s.group(0).strip().lower() in ("drop", "lower", "set aside"):
                    continue
                out["clothing_updates"][slot] = "Removed"
                break

    # 3. Weapon / held item stow or set aside in 2nd-person prose
    if not meta_set_holding and not normalize_holding_is_empty(cur_hold):
        w_kws = list(lex["weapon_nouns"]) + list(hold_tokens)
        w_pat = _compile_plain_noun_union(w_kws)
        for s in second_person_sents:
            m_st = lex["stow_re"].search(s)
            if m_st and not _is_negated_match(s, m_st.start()) and (w_pat.search(s) or lex["weapon_re"].search(s)):
                out["holding"] = "Empty hands"
                break
            if re.search(
                r"\byou\b[^.!?]{0,45}\b(?:let|set|place|rest|lay|holster|sheathe|stow)\b[^.!?]{0,35}(?:aside|down|rest|away|on\s+the|beside|holster|sheath)\b",
                s,
                re.IGNORECASE,
            ) and w_pat.search(s):
                out["holding"] = "Empty hands"
                break

    # 4. Unambiguous standing-up in 2nd-person prose
    if not meta_set_posture and extract_base_posture(cur_posture) != "standing":
        stand_pat = next((p for nm, p in lex["posture_patterns"] if nm == "standing"), None)
        if stand_pat:
            for s in second_person_sents:
                m_sd = stand_pat.search(s)
                if m_sd and not _is_negated_match(s, m_sd.start()):
                    out["posture"] = "Standing"
                    break

    return out


def _build_live_equipped_for_weather(
    inv_items: list[dict[str, Any]],
    actor_entry: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Filter out inventory outerwear/accessories that are explicitly Removed in live physical state."""
    cloth = actor_entry.get("clothing") if isinstance(actor_entry.get("clothing"), Mapping) else {}
    removed_inv_slots: set[str] = set()
    slot_map = (
        (SLOT_OUTERWEAR, ("outer top", "outerwear", "armor")),
        (SLOT_HEAD, ("head",)),
        (SLOT_FACE, ("face",)),
        (SLOT_GLOVES, ("gloves",)),
        (SLOT_FOOTWEAR, ("shoes", "footwear")),
    )
    for g_slot, inv_names in slot_map:
        g_val = cloth.get(g_slot)
        st_raw = g_val.get("state") if isinstance(g_val, Mapping) else g_val
        if st_raw and normalize_garment_state(str(st_raw)) in (STATE_REMOVED, STATE_NONE):
            removed_inv_slots.update(inv_names)
    live_eq: list[dict[str, Any]] = []
    for it in inv_items:
        if not isinstance(it, Mapping):
            continue
        if "equipped" in it and not bool(it.get("equipped")):
            continue
        if str(it.get("slot") or "").strip().lower() in removed_inv_slots:
            continue
        live_eq.append(dict(it))
    return live_eq


def _has_keep_umbrella_indoor_intent(actions: list | None) -> bool:
    if not actions:
        return False
    phrases = _get_compiled_lexicon()["keep_umbrella_indoor_phrases"]
    for a in actions:
        txt = str((a.get("custom_action_text") or a.get("label") or a.get("action") or "") if isinstance(a, Mapping) else a).lower()
        if any(p in txt for p in phrases):
            return True
    return False


def reconcile_actor_conditions(
    phys_state: dict[str, Any],
    *,
    session: Mapping[str, Any] | None = None,
    party: list | None = None,
    actions: list | None = None,
    is_combat: bool = False,
    location_str: str = "",
    node_id: str = "",
    old_day: int = 1,
    old_min: int = 480,
    new_day: int = 1,
    new_min: int = 480,
    skip_minutes: int = 0,
    sleep_mode: str = "",
    calendar_ctx: Any = None,
    nodes_by_id: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Unified deterministic weather wetness, drying, and wash/sleep bloodied reconciliation (zero extra SQL when ctx preloaded)."""
    if not isinstance(phys_state, dict):
        return phys_state
    actors = phys_state.get("actors")
    if not isinstance(actors, dict) or not actors:
        return phys_state

    lex = _get_compiled_lexicon()
    eff_loc = str(location_str or (session or {}).get("current_location") or "").strip()
    eff_nid = str(node_id or (session or {}).get("current_node_id") or "").strip()
    cur_node = nodes_by_id.get(eff_nid) if (isinstance(nodes_by_id, Mapping) and eff_nid) else None

    from mechanics.world.calendar import (
        evaluate_duo_umbrella_sharing,
        inspect_actor_weather_readiness,
        is_scene_sheltered_or_indoor,
        resolve_current_weather,
    )

    is_indoor = bool(
        is_scene_sheltered_or_indoor(
            session,
            current_node=cur_node if isinstance(cur_node, Mapping) else None,
            location=eff_loc,
        )
    )

    weather_arch = ""
    if calendar_ctx is not None:
        if isinstance(calendar_ctx, Mapping):
            weather_arch = str(calendar_ctx.get("weather_archetype") or "").strip().lower()
        else:
            weather_arch = str(getattr(calendar_ctx, "weather_archetype", "") or "").strip().lower()
    if not weather_arch and isinstance(session, Mapping):
        w_cur = session.get("weather") or session.get("current_weather")
        if isinstance(w_cur, Mapping):
            weather_arch = str(w_cur.get("archetype") or w_cur.get("key") or "").strip().lower()
        elif isinstance(w_cur, str) and w_cur.strip():
            weather_arch = w_cur.strip().lower()
        elif session.get("calendar_state") or session.get("extra_json"):
            try:
                w_res = resolve_current_weather(
                    int(session.get("id") or 0),
                    int(new_day or 1),
                    int(new_min if new_min is not None else 480),
                    calendar_state=session.get("calendar_state"),
                    scenario_key=str(session.get("scenario") or "fantasy"),
                    is_indoor=is_indoor,
                    include_forecast=False,
                )
                if isinstance(w_res, Mapping):
                    weather_arch = str(w_res.get("archetype") or "").strip().lower()
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                weather_arch = ""

    is_rain = bool(weather_arch in lex["rain_weather_archetypes"])
    elapsed_min = max(0, max(int(skip_minutes or 0), ((int(new_day) - int(old_day)) * 1440) + (int(new_min) - int(old_min))))

    # Detect 5-locale wash/bath/clean-up action in a wash-capable venue
    succeeded_texts: list[str] = []
    for a in (actions or []):
        if isinstance(a, Mapping):
            if a.get("success") is False:
                continue
            chk = a.get("check")
            if chk is not None and hasattr(chk, "succeeded") and not bool(chk.succeeded):
                continue
            txt = str(a.get("custom_action_text") or a.get("label") or a.get("action") or a.get("text") or "").strip()
            if txt:
                succeeded_texts.append(txt)
        elif isinstance(a, str) and a.strip():
            succeeded_texts.append(a.strip())

    venue_probe = f"{eff_nid} {eff_loc} {str((cur_node or {}).get('name') or '')}".lower()
    in_wash_venue = any(tok in venue_probe for tok in lex["wash_venue_tokens"])
    wash_cue_hit = bool(in_wash_venue and any(is_wash_or_bath_action(t) for t in succeeded_texts))
    is_sleep_rest = str(sleep_mode or "").strip().lower() in ("sleep", "nap")

    # Resolve player readiness & optional duo-umbrella protection
    sess_id = int((session or {}).get("id") or 0)
    p_key = find_player_actor_key(actors, party=party, session_id=sess_id)
    p_inv: list[dict[str, Any]] = []
    if party and isinstance(party, list) and party[0]:
        raw_inv = party[0][1] if isinstance(party[0], (tuple, list)) and len(party[0]) > 1 else []
        if isinstance(raw_inv, list):
            p_inv = [it for it in raw_inv if isinstance(it, dict)]

    p_act = actors.get(p_key) if (p_key and isinstance(actors.get(p_key), dict)) else {}
    p_live_eq = _build_live_equipped_for_weather(p_inv, p_act)
    p_readiness = inspect_actor_weather_readiness(p_live_eq, p_inv, p_act)
    if is_umbrella_item(p_act.get("holding")):
        p_readiness["has_umbrella"] = True
        p_readiness["rainproof"] = True

    p_rainproof = bool(
        p_readiness.get("rainproof")
        or p_readiness.get("has_umbrella")
        or p_readiness.get("rad_sealed")
        or p_readiness.get("has_climate_sealed")
    )

    # Check duo umbrella sharing for exactly 1 unprotected companion present in scene
    sheltered_npc_low = ""
    if not is_indoor and is_rain and not is_combat and bool(p_readiness.get("has_umbrella")):
        companions_list: list[dict[str, Any]] = []
        for a_name, a_data in actors.items():
            if a_name == p_key or not isinstance(a_data, dict):
                continue
            if str(a_data.get("stance") or "").lower() in ("dead", "incapacitated"):
                continue
            c_rd = inspect_actor_weather_readiness([], [], a_data)
            if is_umbrella_item(a_data.get("holding")):
                c_rd["has_umbrella"] = True
                c_rd["rainproof"] = True
            companions_list.append({
                "name": a_name,
                "npc_key": a_name.lower(),
                "readiness": c_rd,
                "rainproof": bool(c_rd.get("rainproof") or c_rd.get("has_umbrella") or c_rd.get("rad_sealed")),
            })
        share_res = evaluate_duo_umbrella_sharing(
            weather_archetype=weather_arch,
            is_indoor=False,
            in_combat=is_combat,
            player_readiness=p_readiness,
            colocated_companions=companions_list,
        )
        if share_res.get("shared"):
            sheltered_npc_low = str(share_res.get("sheltered_npc_name") or share_res.get("sheltered_npc_key") or "").strip().lower()

    for a_name, a_data in actors.items():
        if not isinstance(a_data, dict):
            continue
        is_player = (a_name == p_key)
        if not is_indoor and is_rain:
            if is_player:
                protected = p_rainproof
            elif sheltered_npc_low and a_name.strip().lower() == sheltered_npc_low:
                protected = True
            else:
                a_rd = inspect_actor_weather_readiness([], [], a_data)
                if is_umbrella_item(a_data.get("holding")):
                    a_rd["has_umbrella"] = True
                    a_rd["rainproof"] = True
                protected = bool(a_rd.get("rainproof") or a_rd.get("has_umbrella") or a_rd.get("rad_sealed") or a_rd.get("has_climate_sealed"))
            if not protected:
                a_data["is_wet"] = 1
                a_data.pop("dry_accum_min", None)
        elif is_indoor and a_data.get("is_wet"):
            dry_min = int(a_data.get("dry_accum_min") or 0) + elapsed_min
            if dry_min >= 30 or is_sleep_rest or wash_cue_hit:
                a_data["is_wet"] = 0
                a_data.pop("dry_accum_min", None)
            else:
                a_data["dry_accum_min"] = dry_min
        elif (is_sleep_rest or wash_cue_hit) and a_data.get("is_wet"):
            a_data["is_wet"] = 0
            a_data.pop("dry_accum_min", None)

        if not is_combat and a_data.get("is_bloodied") and (is_sleep_rest or wash_cue_hit):
            a_data["is_bloodied"] = 0

    return phys_state


__all__ = [
    "ACCESSORY_AND_OUTERWEAR_SLOTS",
    "EMPTY_HOLDING_VALUES",
    "GENERIC_STANDING_POSTURES",
    "PLAYER_ALIAS_TOKENS",
    "are_locations_same_building",
    "classify_holding_kind",
    "extract_base_posture",
    "infer_prose_self_physical_transitions",
    "is_default_standing_posture",
    "is_tactical_or_outdoor_accessory",
    "is_umbrella_item",
    "is_wash_or_bath_action",
    "normalize_holding_is_empty",
    "reconcile_actor_conditions",
    "resolve_canonical_actor_key",
    "resolve_gear_and_garment_action",
    "resolve_posture_shift_from_action",
]
