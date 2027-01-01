"""Deterministic `current_want` selector, natural turn-mode detectors, and granular dossier discovery payloads."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import re
from typing import Any

from mechanics.characters.persona.core import is_female_gender
from mechanics.intimacy import (
    ACT_PREFERENCE_REGISTRY,
    DESIRE_AND_KINK_REGISTRY,
    FEMALE_EXCLUDED_ACT_IDS,
    INTIMATE_PREFERENCE_CATALOG,
    TURN_OFF_VS_ACT_LIKE_CONFLICTS,
    TURN_OFF_VS_FETISH_CONFLICTS,
    normalize_dynamic_id,
    normalize_openness_tier,
    resolve_preference_id,
    sanitize_sensitive_spots_for_species,
    strip_internal_item_tags,
)
from mechanics.intimacy.generation import _turn_off_matches_key
from mechanics.intimacy.logic import partition_sensitivities_and_turn_ons

from .constants import (
    ASK_PARTNER_DESIRE_RE,
    ASK_PARTNER_DESIRE_SUB_INTENTS,
    BENIGN_ASK_OR_YIELD_RE,
    PLAYER_YIELDED_RE,
    PLAYER_YIELDED_SUB_INTENTS,
    STAGE_CODES,
    STAGE_KEY_TO_CODE,
    STAGE_ORDER,
    SUPPRESSING_COMPOSURE_STATES,
    parse_json_mapping,
)

# ---------------------------------------------------------------------------
# Stage Mapping Catalogs for Desires, Kinks & Acts
# ---------------------------------------------------------------------------

_DESIRE_STAGE_SPEC: dict[str, tuple[tuple[str, ...], str, str]] = {
    _sp.id: (_sp.stages, _sp.default_stage, _sp.sub_intent)
    for _sp in INTIMATE_PREFERENCE_CATALOG.values()
    if _sp.domain == "touch_foreplay"
}

_KINK_STAGE_SPEC: dict[str, tuple[tuple[str, ...], str, str]] = {
    _sp.id: (_sp.stages, _sp.default_stage, _sp.sub_intent)
    for _sp in INTIMATE_PREFERENCE_CATALOG.values()
    if _sp.is_kink
}
# Legacy aliases for direct lookups
_KINK_STAGE_SPEC.setdefault("praise_kink", _KINK_STAGE_SPEC["kink_praise"])
_KINK_STAGE_SPEC.setdefault("edging", _KINK_STAGE_SPEC["kink_edging_denial"])
_KINK_STAGE_SPEC.setdefault("dirty_talk", _KINK_STAGE_SPEC["kink_dirty_talk"])
_KINK_STAGE_SPEC.setdefault("public_thrill", _KINK_STAGE_SPEC["kink_public_thrill"])
_KINK_STAGE_SPEC.setdefault("aftercare", (INTIMATE_PREFERENCE_CATALOG["tender_aftercare"].stages, INTIMATE_PREFERENCE_CATALOG["tender_aftercare"].default_stage, "aftercare"))

_ACT_STAGE_SPEC: dict[str, tuple[tuple[str, ...], str, str]] = {
    _sp.id: (_sp.stages, _sp.default_stage, _sp.sub_intent)
    for _sp in INTIMATE_PREFERENCE_CATALOG.values()
    if _sp.domain == "acts_positions" or _sp.id in ("taking_charge", "slow_sensual", "fast_urgent", "prolonged_teasing", "firm_rough_play", "yielding_control")
}
_ACT_STAGE_SPEC.setdefault("rough_handling", _ACT_STAGE_SPEC["firm_rough_play"])

_EARLY_SPOT_CUES: tuple[str, ...] = (
    "ear", "earlobe", "jawline", "jaw", "neck", "nape", "collarbone", "clavicle",
    "wrist", "palm", "tufted ear", "soft ear", "inner ear", "horn", "antler",
    "crown", "fur along", "feathered nape", "gills",
)

_S2_PRIVATE_SPOT_CUES: tuple[str, ...] = (
    "throat", "shoulder", "back of neck", "waist", "lower back",
)

_DEEP_SPOT_CUES: tuple[str, ...] = (
    "thigh", "hip", "spine", "stomach", "navel", "rib", "underbust", "chest",
    "sternum", "torso", "tail", "underbelly", "flank", "wing", "knee", "foot", "feet",
)

_TURN_OFF_EXTRA_KEYWORDS: dict[str, tuple[str, ...]] = {
    "anal": ("anal", "backdoor", "pegging"),
    "rushed impatience": ("fast", "urgent", "urgency", "rush", "impatient"),
    "clumsy / careless rough handling": ("rough", "spank", "shibari", "restraint", "collar", "pin", "grab"),
    "overly aggressive biting or pinching": ("biting", "bite", "nibbl", "marking"),
    "crude degradation": ("rough", "facial", "dirty talk", "collar"),
    "lack of discretion": ("public thrill", "mirror", "exhibition", "caught"),
}

_S0_FALLBACK_WANTS: dict[str, tuple[str, str, str]] = {
    "curiosity": ("Wants to ask a personal question and learn more about you", "S0", ""),
    "companionship": ("Wants to share a warm laugh and talk over what happened today", "S0", ""),
    "confiding": ("Wants to open up quietly about what has been weighing on their mind", "S0", "confide"),
    "restless_activity": ("Wants to take a short walk or grab a bite together nearby", "S0", ""),
    "romantic_spark": ("Wants to test the waters with playful flirting and closer eye contact", "S1", ""),
}


def _build_s0_player_choice_label(
    s0_drive: str,
    npc_name: str,
    *,
    subj_p: str,
    obj_p: str,
    poss_p: str,
) -> str:
    """Return a player-perspective choice label for an S0 NPC social cue."""
    want_verb = "want" if subj_p == "they" else "wants"
    labels = {
        "curiosity": f"Open up and share something personal with {npc_name}",
        "companionship": f"Share a light laugh with {npc_name} and trade notes on the day",
        "confiding": f"Invite {npc_name} to share what has been weighing on {poss_p} mind",
        "restless_activity": f"Ask {npc_name} if {subj_p} {want_verb} to take a quick breather together",
        "romantic_spark": f"Match {npc_name}'s playful warmth and lean into the spark",
    }
    return labels.get(s0_drive, f"Respond warmly to {npc_name}")

_STAGE_FALLBACK_WANTS: dict[str, tuple[str, str, str, str]] = {
    "S1": ("s1_warm_closeness", "romantic", "Hold hands and linger closer together", ""),
    "S2": ("s2_charged_kiss", "romantic", "Share a deep, lingering kiss and pull flush together", "kiss"),
    "S3": ("s3_early_undress", "foreplay", "Loosen outer layers and trace slow hands along warm skin", "foreplay"),
    "S4": ("s4_intimate_foreplay", "foreplay", "Build breathless foreplay with unhurried hands and lips", "foreplay"),
    "S5": ("s5_shared_intercourse", "intercourse", "Move directly into active intercourse together", "intercourse"),
    "S6": ("s6_tender_aftercare", "aftercare", "Rest tangled together in quiet, affectionate closeness", "aftercare"),
}

_WANT_DESC_BY_ACT: dict[str, str] = {
    "giving_oral": "Go down on you and savor every reaction",
    "receiving_oral": "Feel your mouth and tongue on them",
    "swallowing": "Take every drop of your cum on their tongue",
    "facial": "Take your cum across their face",
    "missionary": "Fuck face-to-face chest-to-chest, locking eyes",
    "cowgirl_riding": "Climb onto your lap and ride you at their own pace",
    "from_behind": "Get on their hands and knees and take it from behind",
    "spooning": "Lie on their side against your chest while you fuck slowly",
    "taking_charge": "Take firm physical control and guide every beat",
    "slow_sensual": "Keep every touch slow, deep, and unhurried",
    "fast_urgent": "Pick up a hard, urgent pace together",
    "prolonged_teasing": "Draw out the teasing buildup right to the edge",
    "rough_handling": "Feel firm, gripping hands holding them tight",
    "giving_anal": "Take the lead in slow, deep anal sex",
    "receiving_anal": "Open up slowly to deep, patient anal sex",
    "self_pleasure": "Touch themselves slowly while you watch every reaction",
}

_BROKEN_ACT_PREFIX_RE = re.compile(
    r"^(?:receiving|giving)\s+(?:oral|anal)\s+intimacy\s*[—–-]\s*",
    re.I,
)


def _partner_pronouns(gender_or_contact: Any) -> tuple[str, str, str]:
    """Return `(subj, obj, poss)` pronouns for a partner gender string or contact mapping."""
    if isinstance(gender_or_contact, Mapping):
        raw = str(
            gender_or_contact.get("gender")
            or (gender_or_contact.get("basic_info") or {}).get("gender")
            or (gender_or_contact.get("appearance") or {}).get("gender")
            or ""
        )
    else:
        raw = str(gender_or_contact or "")
    low = raw.strip().lower()
    if "male" in low and "female" not in low:
        return ("he", "him", "his")
    if "female" in low or "woman" in low or "girl" in low:
        return ("she", "her", "her")
    return ("they", "them", "their")


def _build_npc_perspective_act_want_label(
    act_id: str,
    act_name: str,
    *,
    obj_p: str,
    poss_p: str,
) -> str:
    """Return an unambiguous NPC-perspective description for Z3 `[PARTNER CURRENT WANT]`."""
    templates: dict[str, str] = {
        "giving_oral": f"Wants to go down on you and take {poss_p} time savoring every reaction",
        "receiving_oral": f"Wants you to go down on {obj_p} — feel your lips and tongue teasing {obj_p} slowly",
        "swallowing": f"Wants to take every drop of your release on {poss_p} tongue",
        "facial": f"Wants to feel your warm finish across {poss_p} flushed skin",
        "missionary": "Wants to lock eyes chest-to-chest in deep, intimate closeness",
        "cowgirl_riding": f"Wants to climb into your lap and set {poss_p} own rhythm above you",
        "from_behind": f"Wants to arch {poss_p} back and feel you hold {poss_p} hips from behind",
        "spooning": "Wants to curl tight against your chest in warm, wrapped closeness",
        "taking_charge": "Wants to take firm physical control and guide every beat",
        "slow_sensual": "Wants to keep every touch slow, deep, and unhurried",
        "fast_urgent": "Wants to pick up a breathless, urgent rhythm together",
        "prolonged_teasing": "Wants to draw out the teasing buildup right to the edge",
        "rough_handling": f"Wants to feel firm, gripping hands holding {obj_p} tight",
        "giving_anal": "Wants to take the lead in slow, deep backdoor intimacy",
        "receiving_anal": "Wants to open up slowly to deep, patient backdoor intimacy",
        "self_pleasure": f"Wants to touch {obj_p}self slowly while you watch closely",
    }
    if act_id in templates:
        return templates[act_id]
    desc_lbl = _WANT_DESC_BY_ACT.get(act_id) or act_name
    return desc_lbl


def _adapt_neutral_pronouns(text: str, subj_p: str, obj_p: str, poss_p: str) -> str:
    """Replace generic `their`/`them` placeholders when a partner's gender is known."""
    if not text or subj_p == "they":
        return text
    out = re.sub(r"\btheir\b", poss_p, text)
    out = re.sub(r"\bTheir\b", poss_p.capitalize(), out)
    out = re.sub(r"\bthem\b", obj_p, out)
    out = re.sub(r"\bThem\b", obj_p.capitalize(), out)
    return out


def infer_want_sub_intent(want: Mapping[str, Any] | None) -> str:
    """Resolve the player-perspective `sub_intent` for a want or `active_bid` dict."""
    if not isinstance(want, Mapping):
        return ""
    explicit = str(want.get("sub_intent") or "").strip().lower()
    if explicit:
        return explicit
    wid = str(want.get("want_id") or "").strip().lower()
    if wid.startswith("act_"):
        aid = wid[4:]
        spec = _ACT_STAGE_SPEC.get(aid)
        if spec:
            return spec[2]
    raw_lbl = str(want.get("want_label") or "").strip().lower()
    if raw_lbl.startswith("receiving oral intimacy"):
        return "oral_give"
    if raw_lbl.startswith("giving oral intimacy"):
        return "oral_receive"
    if raw_lbl.startswith("receiving anal intimacy"):
        return "anal_give"
    if raw_lbl.startswith("giving anal intimacy"):
        return "anal_receive"
    return ""


def format_want_choice_label(
    want: Mapping[str, Any] | None,
    partner_name: str,
    *,
    partner_gender: str = "",
    last_act: str = "",
    player_bottom_worn: bool = False,
    partner_bottom_worn: bool = False,
) -> str:
    """Format a want or `active_bid` dict into an unambiguous, player-perspective choice label."""
    if not isinstance(want, Mapping):
        return f"Follow {partner_name or 'your partner'}'s lead right now"
    p_name = str(partner_name or want.get("npc_name") or "your partner").strip() or "your partner"
    subj_p, obj_p, poss_p = _partner_pronouns(partner_gender)
    act_norm = str(last_act or "").strip().lower()
    wid = str(want.get("want_id") or "").strip().lower()
    raw_lbl = str(want.get("want_label") or "").strip()

    act_id = wid[4:] if wid.startswith("act_") else ""
    if not act_id and raw_lbl:
        raw_low = raw_lbl.lower()
        if raw_low.startswith("receiving oral intimacy"):
            act_id = "receiving_oral"
        elif raw_low.startswith("giving oral intimacy"):
            act_id = "giving_oral"
        elif raw_low.startswith("receiving anal intimacy"):
            act_id = "receiving_anal"
        elif raw_low.startswith("giving anal intimacy"):
            act_id = "giving_anal"

    if act_id == "receiving_oral":
        if act_norm == "oral_receive":
            base = f"Rise back, trade places with {p_name}, and lower your lips and tongue to {obj_p}"
        elif act_norm == "oral_give":
            base = f"Keep teasing {p_name} slowly with your lips and tongue"
        else:
            base = f"Go down on {p_name} and tease {obj_p} slowly with your lips and tongue"
        if partner_bottom_worn and act_norm != "oral_give":
            return f"Pull aside {p_name}'s lower garments and {base[0].lower() + base[1:]}"
        return base

    if act_id == "giving_oral":
        if act_norm == "oral_give":
            if player_bottom_worn:
                return f"Rise from between {p_name}'s thighs, trade places, and let {obj_p} pull down your bottoms to take you in {poss_p} mouth"
            return f"Rise from between {p_name}'s thighs, lean back, and let {obj_p} take you in {poss_p} mouth"
        if act_norm == "oral_receive":
            return f"Lean back and let {p_name} keep pleasing you with {poss_p} mouth"
        if player_bottom_worn:
            return f"Let {p_name} pull down your bottoms and go down on you"
        return f"Lean back and let {p_name} go down on you"

    if act_id == "swallowing":
        if act_norm == "oral_give":
            return f"Shift places with {p_name} and let {obj_p} take your release in {poss_p} mouth"
        return f"Let {p_name} stay close and take your release in {poss_p} mouth"

    if act_id == "facial":
        if act_norm == "oral_give":
            return f"Shift places with {p_name} and finish across {poss_p} flushed face"
        return f"Let {p_name} draw close so you can finish across {poss_p} flushed face"

    if act_id == "missionary":
        if act_norm in ("oral_give", "oral_receive"):
            base = f"Rise up, settle between {p_name}'s thighs chest-to-chest, and guide yourself in slowly"
        elif act_norm in ("penetrative", "intercourse"):
            return f"Stay chest-to-chest with {p_name}, locking eyes in a deep, steady rhythm"
        else:
            base = f"Ease between {p_name}'s thighs chest-to-chest and guide yourself in slowly"
        if player_bottom_worn or partner_bottom_worn:
            return f"Pull aside blocking lower clothes, then {base[0].lower() + base[1:]}"
        return base

    if act_id == "cowgirl_riding":
        if act_norm in ("oral_give", "oral_receive"):
            base = f"Sit back and pull {p_name} onto your lap to ride you and set {poss_p} rhythm"
        else:
            base = f"Guide {p_name} into your lap to climb above you and set {poss_p} own rhythm"
        if player_bottom_worn or partner_bottom_worn:
            return f"Pull down blocking lower clothes and {base[0].lower() + base[1:]}"
        return base

    if act_id == "from_behind":
        if act_norm in ("oral_give", "oral_receive"):
            base = f"Help {p_name} turn onto {poss_p} hands and knees, hold {poss_p} hips, and ease in from behind"
        else:
            base = f"Turn {p_name} gently, hold {poss_p} hips, and take {obj_p} from behind"
        if player_bottom_worn or partner_bottom_worn:
            return f"Pull aside blocking lower clothes, then {base[0].lower() + base[1:]}"
        return base

    if act_id == "spooning":
        return f"Pull {p_name} flush against your chest on your sides and hold {obj_p} close"

    if act_id == "self_pleasure":
        if partner_bottom_worn:
            return f"Invite {p_name} to slip aside {poss_p} lower clothes and touch {obj_p}self slowly while you watch"
        return f"Invite {p_name} to touch {obj_p}self slowly while you watch closely"

    if act_id == "giving_anal":
        if player_bottom_worn:
            return f"Pull down your bottoms and let {p_name} take the lead in slow, deep backdoor intimacy"
        return f"Let {p_name} take the lead in slow, deep backdoor intimacy"

    if act_id == "receiving_anal":
        if partner_bottom_worn or player_bottom_worn:
            return f"Pull aside blocking lower clothes and ease {p_name} gently into slow, deep backdoor intimacy"
        return f"Ease {p_name} gently into slow, deep backdoor intimacy"

    if act_id == "rough_handling":
        return f"Take a firmer grip on {p_name} and hold {obj_p} tight against you"
    if act_id == "taking_charge":
        return f"Let {p_name} take firm physical control and guide the pace"
    if act_id == "slow_sensual":
        return f"Keep every touch on {p_name} slow, deep, and unhurried"
    if act_id == "fast_urgent":
        return f"Pick up a breathless, urgent rhythm with {p_name}"
    if act_id == "prolonged_teasing":
        return f"Draw out the teasing buildup with {p_name} right to the edge"

    _cat_cid = resolve_preference_id(act_id or wid) or resolve_preference_id(
        re.sub(r"^(?:desire_|kink_|act_)", "", wid)
    )
    if _cat_cid and _cat_cid in INTIMATE_PREFERENCE_CATALOG:
        _cat_sp = INTIMATE_PREFERENCE_CATALOG[_cat_cid]
        if _cat_sp.choice_template:
            return _cat_sp.choice_template.format(name=p_name, obj=obj_p, poss=poss_p, subj=subj_p)

    explicit_choice = str(want.get("choice_label") or "").strip()
    if explicit_choice:
        return _adapt_neutral_pronouns(explicit_choice, subj_p, obj_p, poss_p)

    cleaned = _BROKEN_ACT_PREFIX_RE.sub("", raw_lbl).strip()
    if cleaned:
        return _adapt_neutral_pronouns(cleaned, subj_p, obj_p, poss_p)
    return f"Follow {p_name}'s lead right now"


# ---------------------------------------------------------------------------
# Public Turn-Mode Detectors
# ---------------------------------------------------------------------------

def detect_ask_partner_desire(action_text: str, sub_intent: str = "") -> bool:
    """Return True when player asks what the partner wants/craves without benign shop/combat false positives."""
    sub_low = str(sub_intent or "").strip().lower()
    if sub_low in ASK_PARTNER_DESIRE_SUB_INTENTS:
        return True
    text = str(action_text or "").strip()
    if not text:
        return False
    if BENIGN_ASK_OR_YIELD_RE.search(text):
        return False
    return bool(ASK_PARTNER_DESIRE_RE.search(text))


def detect_player_yielding(action_text: str, sub_intent: str = "") -> bool:
    """Return True when player yields the lead to the partner without benign navigation/combat false positives."""
    sub_low = str(sub_intent or "").strip().lower()
    if sub_low in PLAYER_YIELDED_SUB_INTENTS:
        return True
    text = str(action_text or "").strip()
    if not text:
        return False
    if BENIGN_ASK_OR_YIELD_RE.search(text):
        return False
    return bool(PLAYER_YIELDED_RE.search(text))


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def normalize_stage_code(stage: Any, default: str = "S0") -> str:
    """Normalize a stage code ('S0'..'S6') or stage key ('soft_romance', etc.) to canonical 'S0'..'S6'."""
    raw = str(stage or "").strip()
    if not raw:
        return default
    up = raw.upper()
    if up in STAGE_CODES:
        return up
    low = raw.lower()
    if low in STAGE_KEY_TO_CODE:
        return STAGE_KEY_TO_CODE[low]
    return default


def _split_clean_list(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, (list, tuple, set)):
        parts = [str(x or "").strip() for x in raw]
    else:
        parts = [x.strip() for x in str(raw).split(",")]
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        cleaned = strip_internal_item_tags(part)
        low = str(cleaned or "").strip().lower()
        if not low or low in ("none", "none (vanilla)", "vanilla", "unknown", "n/a", "null"):
            continue
        if low not in seen:
            seen.add(low)
            out.append(str(cleaned).strip())
    return out


def _slugify(val: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(val or "").strip().lower()).strip("_")


def _hydrate_app_with_unified_prefs(app: Mapping[str, Any], *, gender: str = "") -> dict[str, Any]:
    """Mirror canonical `intimate_preferences` into missing legacy keys without mutating callers."""
    merged = dict(app or {})
    if not isinstance(merged.get("intimate_preferences"), Mapping):
        return merged
    from mechanics.intimacy.preferences import normalize_intimate_preferences, project_preferences_to_legacy_fields

    mirror = project_preferences_to_legacy_fields(
        normalize_intimate_preferences(merged, gender=gender)
    )
    for k, v in mirror.items():
        if v and not str(merged.get(k) or "").strip():
            merged[k] = v
    return merged


def _extract_excluded_act_ids_and_terms(
    app: Mapping[str, Any],
    *,
    npc_gender: str,
    player_char: Mapping[str, Any],
    openness: str,
) -> tuple[set[str], set[str], set[str]]:
    app = _hydrate_app_with_unified_prefs(app, gender=npc_gender)
    act_dislikes = _split_clean_list(app.get("act_dislikes") or app.get("disliked_acts"))
    turn_offs = _split_clean_list(
        app.get("turn_offs") or app.get("aversions") or app.get("dislikes_intimate")
    )
    dislikes_blob = ", ".join(act_dislikes).lower()
    turn_offs_blob = ", ".join(turn_offs).lower()

    excluded_act_ids: set[str] = set()
    for item in ACT_PREFERENCE_REGISTRY:
        aid = item["id"]
        aname = item["name"].lower()
        if aid in dislikes_blob or aname in dislikes_blob:
            excluded_act_ids.add(aid)
        for dl in act_dislikes:
            dl_low = dl.lower()
            if dl_low == aid or dl_low == aname or (len(dl_low) >= 4 and dl_low in aname):
                excluded_act_ids.add(aid)

    for to_name, conflict_ids in TURN_OFF_VS_ACT_LIKE_CONFLICTS.items():
        if _turn_off_matches_key(to_name, turn_offs_blob):
            excluded_act_ids.update(conflict_ids)

    excluded_fetishes: set[str] = set()
    for to_name, f_set in TURN_OFF_VS_FETISH_CONFLICTS.items():
        if _turn_off_matches_key(to_name, turn_offs_blob):
            excluded_fetishes.update(f.lower() for f in f_set)

    blocked_terms: set[str] = set()
    for dl in act_dislikes:
        blocked_terms.add(dl.lower())
        if "anal" in dl.lower():
            excluded_act_ids.update({"giving_anal", "receiving_anal"})
            blocked_terms.update({"anal", "backdoor", "pegging"})
    for to_item in turn_offs:
        tl = to_item.lower()
        blocked_terms.add(tl)
        for trigger_key, kws in _TURN_OFF_EXTRA_KEYWORDS.items():
            if trigger_key in tl:
                blocked_terms.update(kws)

    npc_is_f = is_female_gender(npc_gender)
    if npc_is_f:
        excluded_act_ids.update(FEMALE_EXCLUDED_ACT_IDS)

    p_app = parse_json_mapping(player_char.get("appearance") or player_char.get("appearance_json"))
    p_gender = str(player_char.get("gender") or p_app.get("gender") or "").strip().lower()
    p_is_f = is_female_gender(p_gender)
    p_has_penis = bool(
        str(p_app.get("penis_size") or player_char.get("penis_size") or "").strip().lower()
        not in ("", "none", "unknown", "null", "false", "0")
    )
    if p_is_f and not p_has_penis:
        excluded_act_ids.update({"receiving_anal", "swallowing", "facial"})
        if npc_is_f:
            excluded_act_ids.update({"missionary", "cowgirl_riding", "from_behind"})

    return excluded_act_ids, excluded_fetishes, blocked_terms


def _is_term_blocked(text: str, blocked_terms: set[str]) -> bool:
    low = str(text or "").strip().lower()
    if not low or not blocked_terms:
        return False
    for term in blocked_terms:
        if not term:
            continue
        if len(term) <= 4:
            if re.search(rf"\b{re.escape(term)}\b", low):
                return True
        elif term in low:
            return True
    return False


def _spot_allowed_for_stage(spot_clean: str, stage_code: str, *, is_private_venue_now: bool) -> bool:
    low = spot_clean.lower()
    idx = STAGE_ORDER.get(stage_code, 0)
    if idx >= 3:
        return True
    if any(cue in low for cue in _DEEP_SPOT_CUES):
        if "thigh" in low or "underbust" in low or "chest" in low or "sternum" in low or "navel" in low or "stomach" in low:
            return idx >= 3 or (idx == 2 and is_private_venue_now)
        return idx >= 2 and is_private_venue_now
    if any(cue in low for cue in _S2_PRIVATE_SPOT_CUES):
        return idx >= 2 or (idx == 1 and is_private_venue_now)
    if any(cue in low for cue in _EARLY_SPOT_CUES):
        return idx >= 1 or is_private_venue_now
    return idx >= 2


def _build_want_payload(
    *,
    want_id: str,
    want_category: str,
    want_label: str,
    target_stage: str,
    sub_intent: str,
    discovery_fact_category: str = "",
    discovery_fact_value: str = "",
    choice_label: str = "",
) -> dict[str, Any]:
    cat = str(discovery_fact_category or "").strip().lower()
    val = str(discovery_fact_value or "").strip()
    key = f"{cat}:{val.lower()}" if (cat and val) else ""
    payload = {
        "want_id": want_id,
        "want_category": want_category,
        "want_label": want_label,
        "target_stage": target_stage,
        "sub_intent": sub_intent,
        "discovery_fact_category": cat,
        "discovery_fact_key": key,
        "discovery_fact_value": val,
    }
    if choice_label:
        payload["choice_label"] = choice_label
    return payload


def _score_candidate(
    cand: dict[str, Any],
    *,
    stage_code: str,
    drive: str,
    dynamic: str,
    openness: str,
    recent_ids: set[str],
    session_id: int,
    turn_number: int,
    npc_key: str,
) -> tuple[int, float, int]:
    is_fresh = 1 if cand["want_id"] not in recent_ids else 0
    score = float(cand.pop("_base_score", 10.0))

    if cand["target_stage"] == stage_code:
        score += 6.0
    elif STAGE_ORDER.get(cand["target_stage"], 0) == STAGE_ORDER.get(stage_code, 0) + 1:
        score += 4.5 if drive == "lustful" else 2.5

    wid = cand["want_id"]
    if dynamic == "devoted" and any(k in wid for k in ("giving_oral", "physical_worship", "massage_oils", "slow_sensual")):
        score += 5.0
    elif dynamic == "commanding" and any(k in wid for k in ("taking_charge", "pinned_gently", "dominant_whispers", "cowgirl_riding", "from_behind")):
        score += 5.0
    elif dynamic == "provocateur" and any(k in wid for k in ("playful_teasing", "prolonged_teasing", "edging", "public_thrill", "light_nails")):
        score += 5.0
    elif dynamic == "surrendering" and any(k in wid for k in ("receiving_oral", "pinned_gently", "gentle_dom_sub", "praise_kink", "neck_kisses")):
        score += 5.0
    elif dynamic == "voracious" and any(k in wid for k in ("fast_urgent", "passionate_urgency", "swallowing", "edging", "cowgirl_riding")):
        score += 5.0
    elif dynamic == "unhurried" and any(k in wid for k in ("slow_sensual", "forehead_rests", "hand_holding", "spooning", "aftercare")):
        score += 5.0
    elif dynamic == "reciprocal" and any(k in wid for k in ("giving_oral", "receiving_oral", "missionary", "eye_contact")):
        score += 3.5

    if openness == "prude" and any(k in wid for k in ("hand_holding", "forehead_rests", "eye_contact", "slow_sensual", "missionary")):
        score += 3.0
    elif openness in ("bold", "shameless") and cand["want_category"] in ("kink", "act_pref"):
        score += 2.0

    digest = hashlib.md5(f"want:{session_id}:{turn_number}:{npc_key}:{wid}".encode("utf-8")).hexdigest()
    tie = int(digest[:8], 16)
    return (is_fresh, score, tie)


# ---------------------------------------------------------------------------
# Public Concrete `current_want` Selector
# ---------------------------------------------------------------------------

def select_current_want(
    contact: dict[str, Any],
    *,
    stage: str,
    drive_state: dict[str, Any],
    player_char: dict[str, Any],
    session_id: int,
    turn_number: int,
    is_private_venue_now: bool = False,
    recent_want_ids: list[str] | None = None,
    exclude_acts: Iterable[str] | None = None,
    last_act: str = "",
    partner_meter: int = 0,
    player_meter: int = 0,
    player_bottom_worn: bool = False,
    partner_bottom_worn: bool = False,
    partner_just_climaxed: bool = False,
    partner_climaxed: bool = False,
    partner_satisfaction: str = "",
) -> dict[str, Any]:
    """Select one concrete, stage-matched want grounded in profile items with single-item dossier metadata."""
    c_dict = dict(contact) if isinstance(contact, Mapping) else {}
    p_char = dict(player_char) if isinstance(player_char, Mapping) else {}
    d_state = dict(drive_state) if isinstance(drive_state, Mapping) else {}
    basic = parse_json_mapping(c_dict.get("basic_info") or c_dict.get("basic_info_json"))
    app = parse_json_mapping(c_dict.get("appearance") or c_dict.get("appearance_json"))

    stage_code = normalize_stage_code(stage, default="S0")
    drive = str(d_state.get("state") or "neutral").strip().lower()
    s0_drive = str(d_state.get("s0_drive") or "companionship").strip().lower()
    if s0_drive not in _S0_FALLBACK_WANTS:
        s0_drive = "companionship"

    npc_name = str(c_dict.get("name") or "Partner").strip()
    npc_key = _slugify(str(c_dict.get("npc_id") or c_dict.get("npc_key") or npc_name)) or "partner"
    npc_gender = str(c_dict.get("gender") or basic.get("gender") or app.get("gender") or "").strip()
    app = _hydrate_app_with_unified_prefs(app, gender=npc_gender)
    subj_p, obj_p, poss_p = _partner_pronouns(npc_gender)
    npc_race = str(c_dict.get("race") or basic.get("race") or app.get("race") or "human").strip()
    distinctive = str(app.get("distinctive_features") or c_dict.get("distinctive_features") or "").strip()

    openness = normalize_openness_tier(app.get("erotic_openness") or app.get("openness") or c_dict.get("openness") or "moderate")
    dynamic = normalize_dynamic_id(app.get("intimate_dynamic") or app.get("dynamic") or "", default="reciprocal")

    disposition = str(c_dict.get("disposition") or basic.get("disposition") or "").strip().lower()
    comp_state = str(c_dict.get("composure_state") or "").strip().lower()
    clear_air = int(c_dict.get("clear_the_air_required") or 0) == 1
    if disposition == "hostile" or clear_air or comp_state in SUPPRESSING_COMPOSURE_STATES:
        return _build_want_payload(
            want_id="guarded_space",
            want_category="social",
            want_label="Keep a cautious distance until the air clears between you",
            target_stage="S0",
            sub_intent="",
        )

    recent_ids = {str(x).strip() for x in (recent_want_ids or []) if str(x).strip()}
    excluded_acts, excluded_fets, blocked_terms = _extract_excluded_act_ids_and_terms(
        app, npc_gender=npc_gender, player_char=p_char, openness=openness
    )
    if exclude_acts:
        excluded_acts = set(excluded_acts) | {
            str(a).strip().lower() for a in exclude_acts if str(a or "").strip()
        }

    candidates: list[dict[str, Any]] = []

    # In S0 neutral everyday mode, keep wants grounded in S0 social drives (no premature dossier spoilers)
    if stage_code == "S0" and drive not in ("wants_romance", "lustful"):
        lbl, tgt, sub = _S0_FALLBACK_WANTS[s0_drive]
        return _build_want_payload(
            want_id=f"s0_{s0_drive}",
            want_category="social",
            want_label=lbl,
            target_stage=tgt,
            sub_intent=sub,
            choice_label=_build_s0_player_choice_label(
                s0_drive,
                npc_name,
                subj_p=subj_p,
                obj_p=obj_p,
                poss_p=poss_p,
            ),
        )

    effective_stage = "S1" if (stage_code == "S0" and drive in ("wants_romance", "lustful")) else stage_code

    # Arousal-aware momentum: at >=75% during a partner-stimulating act, lock onto finishing instead of switching positions
    _act_norm_m = str(last_act or "").strip().lower()
    if (
        effective_stage in ("S4", "S5")
        and int(partner_meter or 0) >= 75
        and not partner_just_climaxed
        and not (partner_climaxed and int(partner_meter or 0) >= 100)
        and _act_norm_m in ("oral_give", "manual_give", "penetrative", "intercourse", "anal_give", "oral_mutual")
        and not disposition == "hostile"
    ):
        _mom_sub = "intercourse" if _act_norm_m == "penetrative" else _act_norm_m
        return _build_want_payload(
            want_id=f"momentum_{_act_norm_m}",
            want_category="momentum",
            want_label=f"Begs you not to stop — keep going right like that to push {obj_p} over the edge",
            target_stage=effective_stage,
            sub_intent=_mom_sub,
            choice_label=f"Keep your rhythm steady on {npc_name} and push {obj_p} over the edge",
        )

    _KINK_WANT_ID_COMPAT = {"kink_massage_oil": "kink_massage_oils"}

    def _make_kink_candidate(k_reg: Mapping[str, Any]) -> dict[str, Any] | None:
        k_stages, k_tgt, k_sub = _KINK_STAGE_SPEC.get(k_reg["id"], (("S3", "S4"), "S3", "foreplay"))
        if effective_stage not in k_stages:
            return None
        tgt_st = effective_stage if (effective_stage == "S6" or STAGE_ORDER[effective_stage] >= 3) else k_tgt
        sub_int = "aftercare" if tgt_st == "S6" else k_sub
        _kid_raw = str(k_reg["id"])
        _k_want_id = _KINK_WANT_ID_COMPAT.get(_kid_raw) or (_kid_raw if _kid_raw.startswith("kink_") else f"kink_{_kid_raw}")
        c_item = _build_want_payload(
            want_id=_k_want_id,
            want_category="kink",
            want_label=k_reg["name"],
            target_stage=tgt_st,
            sub_intent=sub_int,
            discovery_fact_category="kink",
            discovery_fact_value=k_reg["name"],
        )
        c_item["_base_score"] = 13.5
        return c_item

    # 1. Sensitive Spots (sanitized to biological species & stage privacy; never leaked into S6 Aftercare)
    if effective_stage != "S6":
        raw_spots_list = _split_clean_list(app.get("sensitive_spots") or app.get("erogenous_zones"))
        sanitized_spots_str = sanitize_sensitive_spots_for_species(
            ", ".join(raw_spots_list), race=npc_race, distinctive_features=distinctive
        )
        for spot_clean in _split_clean_list(sanitized_spots_str):
            if _is_term_blocked(spot_clean, blocked_terms):
                continue
            if not _spot_allowed_for_stage(spot_clean, effective_stage, is_private_venue_now=is_private_venue_now):
                continue
            tgt = effective_stage if effective_stage in ("S1", "S2", "S3", "S4") else "S4"
            sub = "kiss" if effective_stage == "S2" else ("foreplay" if STAGE_ORDER[effective_stage] >= 3 else "")
            c_item = _build_want_payload(
                want_id=f"spot_{_slugify(spot_clean)}",
                want_category="sensitive_spot",
                want_label=f"Trace slow touches and kisses along {poss_p} {spot_clean.lower()}",
                target_stage=tgt,
                sub_intent=sub,
                discovery_fact_category="sensitive_spot",
                discovery_fact_value=spot_clean,
                choice_label=f"Trace slow touches and kisses along {poss_p} {spot_clean.lower()}",
            )
            c_item["_base_score"] = 14.0 if effective_stage in ("S1", "S2", "S3") else 11.5
            candidates.append(c_item)

    # 2. Desires & Turn-Ons (partitioned cleanly from physical spots)
    raw_desires = _split_clean_list(app.get("desires_and_kinks") or app.get("turn_ons"))
    _, act_turn_str = partition_sensitivities_and_turn_ons("", ", ".join(raw_desires), race=npc_race)
    desire_items = _split_clean_list(act_turn_str) or raw_desires
    desire_by_name = {r["name"].lower(): r for r in DESIRE_AND_KINK_REGISTRY if r["kind"] == "desire"}
    kink_by_name = {r["name"].lower(): r for r in DESIRE_AND_KINK_REGISTRY if r["kind"] == "kink"}

    for d_clean in desire_items:
        d_low = d_clean.lower()
        if _is_term_blocked(d_clean, blocked_terms) or d_low in excluded_fets:
            continue
        if d_low in kink_by_name:
            k_cand = _make_kink_candidate(kink_by_name[d_low])
            if k_cand is not None:
                candidates.append(k_cand)
            continue

        d_reg = desire_by_name.get(d_low)
        if d_reg:
            d_stages, d_tgt, d_sub = _DESIRE_STAGE_SPEC.get(d_reg["id"], (("S2", "S3"), "S2", ""))
            if effective_stage not in d_stages:
                continue
            d_id = f"desire_{d_reg['id']}"
            d_val = d_reg["name"]
        else:
            if effective_stage not in ("S2", "S3", "S4"):
                continue
            d_id = f"desire_{_slugify(d_clean)}"
            d_tgt = effective_stage
            d_sub = "foreplay" if STAGE_ORDER[effective_stage] >= 3 else ""
            d_val = d_clean

        tgt_st = effective_stage if effective_stage in ("S1", "S2", "S3", "S4", "S5", "S6") else d_tgt
        sub_int = "aftercare" if tgt_st == "S6" else d_sub
        c_item = _build_want_payload(
            want_id=d_id,
            want_category="desire",
            want_label=d_val,
            target_stage=tgt_st,
            sub_intent=sub_int,
            discovery_fact_category="desire",
            discovery_fact_value=d_val,
        )
        c_item["_base_score"] = 14.5 if effective_stage in ("S1", "S2") else 12.5
        candidates.append(c_item)

    # 3. Fetishes / Kinks
    for k_clean in _split_clean_list(app.get("fetishes") or app.get("kinks")):
        k_low = k_clean.lower()
        if _is_term_blocked(k_clean, blocked_terms) or k_low in excluded_fets:
            continue
        k_reg = kink_by_name.get(k_low)
        if k_reg:
            k_cand = _make_kink_candidate(k_reg)
            if k_cand is not None:
                candidates.append(k_cand)
            continue
        if effective_stage not in ("S3", "S4"):
            continue
        c_item = _build_want_payload(
            want_id=f"kink_{_slugify(k_clean)}",
            want_category="kink",
            want_label=k_clean,
            target_stage=effective_stage,
            sub_intent="foreplay",
            discovery_fact_category="kink",
            discovery_fact_value=k_clean,
        )
        c_item["_base_score"] = 13.5
        candidates.append(c_item)

    # 4. Act Preferences (`act_likes` strictly excluding `act_dislikes`, `turn_offs`, & anatomy exclusions)
    act_by_name = {r["name"].lower(): r for r in ACT_PREFERENCE_REGISTRY}
    act_by_id = {r["id"].lower(): r for r in ACT_PREFERENCE_REGISTRY}
    for a_clean in _split_clean_list(app.get("act_likes") or app.get("favorite_acts")):
        a_low = a_clean.lower()
        a_reg = act_by_id.get(a_low) or act_by_name.get(a_low)
        if a_reg is None:
            for item in ACT_PREFERENCE_REGISTRY:
                if item["name"].lower() in a_low or item["id"] in a_low:
                    a_reg = item
                    break
        if a_reg is None:
            continue
        aid = a_reg["id"]
        if aid in excluded_acts or _is_term_blocked(a_reg["name"], blocked_terms):
            continue
        if aid == "self_pleasure" and effective_stage == "S2" and openness not in ("bold", "shameless"):
            continue
        a_stages, a_tgt, a_sub = _ACT_STAGE_SPEC.get(aid, (("S4", "S5"), "S4", "foreplay"))
        if effective_stage not in a_stages:
            continue
        tgt_st = effective_stage if effective_stage in a_stages else a_tgt
        eff_sub = "aftercare" if tgt_st == "S6" else ("kiss" if (tgt_st == "S2" and aid != "self_pleasure") else a_sub)
        if aid in ("slow_sensual", "fast_urgent", "taking_charge", "rough_handling", "firm_rough_play") and tgt_st == "S5":
            eff_sub = "intercourse"
        _want_act_id = "rough_handling" if aid == "firm_rough_play" else aid
        if aid == "giving_oral" and player_bottom_worn:
            want_lbl = "Wants to unfasten and pull down your bottoms to go down on you"
        else:
            want_lbl = _build_npc_perspective_act_want_label(aid, a_reg["name"], obj_p=obj_p, poss_p=poss_p)
        choice_lbl = format_want_choice_label(
            {"want_id": f"act_{_want_act_id}", "want_label": want_lbl, "sub_intent": eff_sub},
            npc_name,
            partner_gender=npc_gender,
            last_act=_act_norm_m,
            player_bottom_worn=player_bottom_worn,
            partner_bottom_worn=partner_bottom_worn,
        )
        c_item = _build_want_payload(
            want_id=f"act_{_want_act_id}",
            want_category="act_pref",
            want_label=want_lbl,
            target_stage=tgt_st,
            sub_intent=eff_sub,
            discovery_fact_category="act_pref",
            discovery_fact_value=a_reg["name"],
            choice_label=choice_lbl,
        )
        _sp_boost = 4.5 if (aid == "self_pleasure" and (partner_satisfaction == "not_satisfied" or partner_climaxed or (effective_stage == "S2" and openness in ("bold", "shameless")))) else 0.0
        c_item["_base_score"] = (16.0 if effective_stage in ("S4", "S5") else 13.0) + _sp_boost
        candidates.append(c_item)

    if candidates:
        best = max(
            candidates,
            key=lambda cand: _score_candidate(
                cand,
                stage_code=effective_stage,
                drive=drive,
                dynamic=dynamic,
                openness=openness,
                recent_ids=recent_ids,
                session_id=session_id,
                turn_number=turn_number,
                npc_key=npc_key,
            ),
        )
        best.pop("_base_score", None)
        return best

    # 5. Safe stage-appropriate fallback (no fake discovery metadata)
    fb_id, fb_cat, fb_lbl, fb_sub = _STAGE_FALLBACK_WANTS.get(
        effective_stage, _STAGE_FALLBACK_WANTS["S1"]
    )
    return _build_want_payload(
        want_id=fb_id,
        want_category=fb_cat,
        want_label=fb_lbl,
        target_stage=effective_stage,
        sub_intent=fb_sub,
        choice_label=_adapt_neutral_pronouns(fb_lbl, subj_p, obj_p, poss_p),
    )
