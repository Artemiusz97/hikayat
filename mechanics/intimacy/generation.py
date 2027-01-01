from __future__ import annotations
from .constants import *
from .logic import normalize_dynamic_id
import re
from collections.abc import Iterable, Mapping
from typing import Dict, Any, List, Optional, Tuple
from mechanics.characters.persona.core import *


def _classify_dynamic_bucket(dynamic: str) -> str:
    """Maps canonical or legacy intimate dynamic labels to a synergy bucket."""
    dyn_id = normalize_dynamic_id(dynamic, default="")
    if dyn_id:
        return dyn_id
    dyn_l = str(dynamic or "").lower()
    if any(kw in dyn_l for kw in ("receptive", "surrender", "yielding", "submissive")):
        return "surrendering"
    if any(kw in dyn_l for kw in ("dominant", "proactive")):
        return "commanding"
    if any(kw in dyn_l for kw in ("insatiable", "high-drive", "voracious")):
        return "voracious"
    if any(kw in dyn_l for kw in ("switch", "brat")):
        return "provocateur"
    if "service" in dyn_l:
        return "devoted"
    return ""

def generate_dynamic_turn_ons_and_spots(hash_val: int, race: str = "", dynamic: str = "") -> tuple[str, str]:
    """Dynamically generates separate Sensitive Spots (Physical) and Turn-Ons (Action)."""
    race_l = str(race or "").lower()

    # 1. Physical Spots Pool
    phys_pool = list(TURN_ON_PHYSICAL_HUMANOID_ITEMS)
    if any(kw in race_l for kw in ("fox", "beast", "wolf", "cat", "neko", "kitsune", "anthro", "rabbit", "bunny", "canine", "feline", "tanuki", "raccoon", "bear", "lion", "tiger", "cheetah", "fennec", "mouse", "rat", "rodent", "ferret", "badger", "weasel", "hybrid", "half_beast", "halfbeast", "demi_human", "beastkin")):
        phys_pool = [x for x in phys_pool if "earlobe" not in x.lower()]
        phys_pool = list(TURN_ON_MAMMALIAN_BEASTFOLK_ITEMS) + phys_pool
    if any(kw in race_l for kw in ("horn", "antler", "deer", "goat", "ram", "bull", "minotaur", "demon", "devil", "tiefling", "oni", "dragon", "drake", "qilin", "sheep", "satyr", "faun")):
        phys_pool = list(TURN_ON_HORNED_ITEMS) + phys_pool
    if any(kw in race_l for kw in ("wing", "avian", "bird", "harpy", "angel", "bat", "dragon", "pegasus", "gryphon", "griffin", "succubus", "seraph")):
        phys_pool = list(TURN_ON_WINGED_ITEMS) + phys_pool
    if any(kw in race_l for kw in ("scale", "scaly", "naga", "snake", "reptile", "dragon", "lizard", "mermaid", "siren", "aquatic", "fish")):
        phys_pool = list(TURN_ON_SCALY_AQUATIC_ITEMS) + phys_pool

    phys_count = 1 + ((hash_val // 13) % 2)  # 1 to 2
    chosen_phys = []
    for i in range(phys_count):
        idx = ((hash_val // (17 + i * 7)) + i * 5) % len(phys_pool)
        item = phys_pool.pop(idx % len(phys_pool))
        chosen_phys.append(f"{item} (Physical)")

    # 2. Action Triggers Pool
    act_count = 1 + ((hash_val // 29) % 2)  # 1 to 2
    act_pool = list(TURN_ON_ACTION_ITEMS)
    synergistic_turns = []
    dyn_bucket = _classify_dynamic_bucket(dynamic)
    if dyn_bucket in ("surrendering", "unhurried"):
        synergistic_turns = ["Being pinned gently", "Dominant whispers", "Hair stroking & gentle pulling", "Breath against sensitive skin"]
    elif dyn_bucket == "commanding":
        synergistic_turns = ["Soft breathless moans", "Passionate urgency", "Gentle physical worship", "Playful teasing"]
    elif dyn_bucket == "voracious":
        synergistic_turns = ["Passionate urgency", "Breath against sensitive skin", "Sudden warm embraces", "Intimate eye contact"]
    elif dyn_bucket in ("provocateur", "reciprocal"):
        synergistic_turns = ["Playful teasing", "Light nails along skin", "Gentle nibbling & biting", "Teasing kisses on collarbone"]
    elif dyn_bucket == "devoted":
        synergistic_turns = ["Gentle physical worship", "Intimate eye contact", "Slow undressing"]

    for st in reversed(synergistic_turns):
        if st in act_pool:
            act_pool.remove(st)
            act_pool.insert(0, st)

    chosen_act = []
    for i in range(act_count):
        if i == 0 and synergistic_turns and (((hash_val // 19) % 100) < 75):
            syn_idx = (hash_val // 31) % len(synergistic_turns)
            picked = synergistic_turns[syn_idx]
            if picked in act_pool:
                act_pool.remove(picked)
                chosen_act.append(f"{picked} (Action)")
                continue
        idx = ((hash_val // (31 + i * 11)) + i * 3) % len(act_pool)
        item = act_pool.pop(idx % len(act_pool))
        chosen_act.append(f"{item} (Action)")

    return ", ".join(chosen_phys), ", ".join(chosen_act)

def generate_dynamic_turn_ons(hash_val: int, race: str = "", dynamic: str = "") -> str:
    """Dynamically generates 1-2 Physical items and 1-2 Action items, tagged cleanly with (Physical) and (Action)."""
    phys, act = generate_dynamic_turn_ons_and_spots(hash_val, race=race, dynamic=dynamic)
    return ", ".join([p for p in (phys, act) if p])

def tag_turn_on_items(turn_ons_str: str, race: str = "") -> str:
    """Ensures each item in a turn-ons string is properly tagged as (Physical) or (Action)."""
    if not turn_ons_str or str(turn_ons_str).strip().lower() in ("none", "unknown", "n/a", ""):
        return ""
    items = [x.strip() for x in str(turn_ons_str).split(",") if x.strip()]
    tagged = []

    physical_cues = (
        "ear", "tail", "neck", "nape", "thigh", "waist", "collarbone", "spine", "back", "chest", "sternum",
        "breast", "horn", "antler", "wing", "feather", "scale", "rib", "foot", "feet", "palm", "wrist",
        "jawline", "throat", "belly", "stomach", "hip", "underbust", "flank", "arm", "knee", "navel",
        "shoulder", "crest", "fur", "paw", "joint", "root", "crown", "dorsal", "gill", "skin"
    )
    for it in items:
        if re.search(r'\(\s*action\s*\)', it, flags=re.I):
            c = re.sub(r'\s*\(\s*action\s*\)', '', it, flags=re.I).strip()
            tagged.append(f"{c} (Action)")
        elif re.search(r'\(\s*physical\s*\)', it, flags=re.I):
            c = re.sub(r'\s*\(\s*physical\s*\)', '', it, flags=re.I).strip()
            tagged.append(f"{c} (Physical)")
        else:
            c = it.strip()
            it_l = c.lower()
            if any(cue in it_l for cue in physical_cues):
                tagged.append(f"{c} (Physical)")
            else:
                tagged.append(f"{c} (Action)")
    return ", ".join(tagged)

def _openness_tier(openness: str) -> str:
    o = str(openness or "").strip().lower()
    if any(k in o for k in ("prude", "modest", "chaste", "guarded")):
        return "prude"
    if any(k in o for k in ("shameless", "lewd", "pervert", "hedonist")):
        return "shameless"
    if any(k in o for k in ("bold", "uninhibited")):
        return "bold"
    return "moderate"


def _is_female_gender(gender: str) -> bool:
    return is_female_gender(gender)


_TURN_OFF_GENERIC_WORDS = frozenset({
    "during", "intimacy", "feeling", "careless", "handling", "overly",
    "lack", "purely", "without", "their", "against", "play",
})


def _turn_off_matches_key(to_name: str, to_lower: str) -> bool:
    if not to_name or not to_lower:
        return False
    tn_l = to_name.lower()
    if tn_l in to_lower:
        return True
    dist_words = [
        w for w in re.split(r'[\s/&,\-]+', tn_l)
        if len(w) >= 4 and w not in _TURN_OFF_GENERIC_WORDS
    ]
    if not dist_words:
        return False
    return any(re.search(r'\b' + re.escape(w) + r'\b', to_lower) for w in dist_words)


def _act_tokens_to_ids(raw_acts: Any) -> set[str]:
    if not raw_acts:
        return set()
    if isinstance(raw_acts, (list, tuple, set)):
        parts = [str(p or "").strip().lower() for p in raw_acts if str(p or "").strip()]
    else:
        parts = [p.strip().lower() for p in str(raw_acts).split(",") if p.strip()]
    out: set[str] = set()
    for p in parts:
        for item in ACT_PREFERENCE_REGISTRY:
            if p == item["id"] or p == item["name"].lower() or item["name"].lower() in p or item["id"] in p:
                out.add(item["id"])
    return out


from .preferences import (
    INTIMATE_PREFERENCE_CATALOG,
    project_preferences_to_legacy_fields,
    resolve_preference_id,
    roll_unified_intimate_preferences,
)


def _split_override_ids(raw: Any) -> Optional[List[str]]:
    if raw is None:
        return None
    if isinstance(raw, (list, tuple, set)):
        parts = [str(x).strip() for x in raw if str(x or "").strip()]
    else:
        s = str(raw).strip()
        if not s or s.lower() in ("none", "none (vanilla)", "unknown"):
            return []
        parts = [x.strip() for x in s.split(",") if x.strip()]
    out: List[str] = []
    for p in parts:
        cid = resolve_preference_id(p)
        if cid and cid not in out:
            out.append(cid)
    return out


def generate_dynamic_fetish(
    hash_val: int,
    race: str = "",
    dynamic: str = "",
    openness: str = "",
    turn_offs: str = "",
    demeanor: str = "",
    traits: List[str] = None,
) -> str:
    """Generates at most 1 signature kink scaled by openness & 33 traits, filtered for conflicts."""
    hl_override = _split_override_ids(turn_offs) if str(turn_offs or "").strip() else None
    rolled = roll_unified_intimate_preferences(
        hash_val,
        race=race,
        dynamic=dynamic,
        demeanor=demeanor,
        openness=openness or "moderate",
        traits=traits,
        hard_limits_override=hl_override,
    )
    sk = rolled.get("signature_kink") or ""
    if sk and sk in INTIMATE_PREFERENCE_CATALOG:
        return INTIMATE_PREFERENCE_CATALOG[sk].name
    return "None (Vanilla)"


def generate_dynamic_turn_offs(
    hash_val: int,
    dynamic: str = "",
    openness: str = "",
    traits: List[str] = None,
    fetishes: str = "",
    act_likes: str = "",
    demeanor: str = "",
) -> str:
    """Deterministically rolls 1-2 character-appropriate Turn-Offs/Hard Limits via unified trait weights."""
    sk_override = None
    if fetishes and str(fetishes).strip().lower() not in ("none", "none (vanilla)", "unknown"):
        sk_override = resolve_preference_id(fetishes) or None
    likes_override = _split_override_ids(act_likes) if str(act_likes or "").strip() else None
    rolled = roll_unified_intimate_preferences(
        hash_val,
        dynamic=dynamic,
        demeanor=demeanor,
        openness=openness or "moderate",
        traits=traits,
        signature_kink_override=sk_override,
        likes_override=likes_override,
    )
    proj = project_preferences_to_legacy_fields(rolled)
    return proj["turn_offs"]


def generate_dynamic_desires_and_turn_offs(
    hash_val: int,
    race: str = "",
    dynamic: str = "",
    openness: str = "moderate",
    traits: List[str] = None,
    fetish_override: Optional[str] = None,
    turn_offs_override: Optional[str] = None,
    demeanor: str = "",
) -> tuple[str, str, str]:
    """Generates Sensitive Spots, Desires & Kinks, and Turn-Offs via the unified salted preference engine."""
    phys_str, _ = generate_dynamic_turn_ons_and_spots(hash_val, race=race, dynamic=dynamic)
    hl_ov = _split_override_ids(turn_offs_override) if turn_offs_override is not None else None
    sk_ov = (
        ""
        if (fetish_override is not None and str(fetish_override).strip().lower() in ("", "none", "none (vanilla)", "unknown"))
        else (resolve_preference_id(fetish_override) if fetish_override is not None else None)
    )
    rolled = roll_unified_intimate_preferences(
        hash_val,
        race=race,
        dynamic=dynamic,
        demeanor=demeanor,
        openness=openness,
        traits=traits,
        hard_limits_override=hl_ov,
        signature_kink_override=sk_ov,
    )
    proj = project_preferences_to_legacy_fields(rolled)
    turn_offs_str = turn_offs_override if turn_offs_override is not None else proj["turn_offs"]
    return phys_str, proj["desires_and_kinks"], turn_offs_str


def generate_dynamic_act_preferences(
    hash_val: int,
    dynamic: str = "",
    demeanor: str = "",
    openness: str = "",
    gender: str = "",
    is_virgin: Optional[bool] = None,
    turn_offs: str = "",
    traits: List[str] = None,
    race: str = "",
) -> Dict[str, str]:
    """Deterministically rolls 1-2 act/position Likes and 1-2 soft Dislikes via unified trait & demeanor weights."""
    hl_ov = _split_override_ids(turn_offs) if str(turn_offs or "").strip() else None
    rolled = roll_unified_intimate_preferences(
        hash_val,
        race=race,
        gender=gender,
        dynamic=dynamic,
        demeanor=demeanor,
        openness=openness or "moderate",
        traits=traits,
        is_virgin=is_virgin,
        hard_limits_override=hl_ov,
    )
    proj = project_preferences_to_legacy_fields(rolled)
    likes_str = ", ".join(
        INTIMATE_PREFERENCE_CATALOG[pid].name
        for pid in rolled["likes"]
        if pid in INTIMATE_PREFERENCE_CATALOG and INTIMATE_PREFERENCE_CATALOG[pid].domain == "acts_positions"
    )
    if not likes_str:
        likes_str = proj["act_likes"]
    dislikes_str = proj["act_dislikes"]
    return {
        "likes": likes_str,
        "dislikes": dislikes_str,
        "act_likes": likes_str,
        "act_dislikes": dislikes_str,
    }


PARTNER_CONTEXT_LABELS: Dict[str, str] = {
    "ex_partner": "Ex-Partner",
    "current_partner": "Current Partner",
    "fwb": "FWB",
    "casual_hookup": "Casual Hookup",
    "secret_affair": "Secret Affair",
}
CASUAL_PARTNER_CONTEXTS: frozenset[str] = frozenset({"fwb", "casual_hookup"})


def extract_partner_context(
    partner_role: str = "",
    narrative_summary: str = "",
    is_secret_affair: bool = False,
) -> str:
    """Extracts normalized partner context from `partner_role` / `narrative_summary`."""
    if is_secret_affair:
        return "secret_affair"
    combined = f"{partner_role or ''} {narrative_summary or ''}".lower()
    if "secret affair" in combined or "behind partner's back" in combined:
        return "secret_affair"
    if "casual hookup" in combined or "hookup" in combined or "one-night" in combined or "fling" in combined:
        return "casual_hookup"
    if (
        "friends with benefits" in combined
        or "friends-with-benefits" in combined
        or re.search(r"\bfwb\b", combined)
    ):
        return "fwb"
    if "current partner" in combined or "current relationship" in combined:
        return "current_partner"
    return "ex_partner"


def is_casual_past_partner_role(
    partner_role: str = "",
    narrative_summary: str = "",
    is_secret_affair: bool = False,
) -> bool:
    """True when a past history entry represents FWB / Casual Hookup rather than a romantic ex."""
    return extract_partner_context(partner_role, narrative_summary, is_secret_affair) in CASUAL_PARTNER_CONTEXTS


def strip_partner_context_from_role(partner_role: str = "") -> str:
    """Strips appended partner context tags from `partner_role` for display in `social_persons`."""
    raw = str(partner_role or "").strip()
    for suffix in (
        "Secret Affair",
        "Casual Hookup",
        "Current Partner",
        "Ex-Partner",
        "FWB",
    ):
        raw = re.sub(rf"\s*,\s*{re.escape(suffix)}\b", "", raw, flags=re.IGNORECASE).strip()
    return raw or "Former Acquaintance"


def _roll_openness_base_experience(hash_val: int, openness: str = "moderate") -> tuple[bool, str, str]:
    """Determines `(has_any_experience, intercourse_state, tier)` grounded in openness tier."""
    h_int = abs(int(hash_val or 0))
    tier = _openness_tier(openness)
    any_rates = {"prude": 13, "moderate": 30, "bold": 30, "shameless": 80}
    ic_shares = {"prude": 77, "moderate": 80, "bold": 80, "shameless": 90}
    has_any = (h_int % 100) < any_rates.get(tier, 30)
    if not has_any:
        return (False, "virgin", tier)
    ic_roll = (h_int * 37 + 13) % 100
    ic_val = "non_virgin" if ic_roll < ic_shares.get(tier, 80) else "virgin"
    return (True, ic_val, tier)


def generate_dynamic_intimate_experience(
    hash_val: int,
    openness: str = "moderate",
    gender: str = "",
    *,
    act_likes: Any = "",
    act_dislikes: Any = "",
    turn_offs: str = "",
    dynamic: str = "",
    intercourse_override: str = "",
    has_experience_override: Optional[bool] = None,
) -> Dict[str, str]:
    """
    Computes openness-grounded 4-track experience (Intercourse, Oral, Manual, Anal),
    ensuring inexperienced NPCs remain clean across all tracks and experienced Bold/Shameless
    NPCs progress coherently across intercourse, oral, and manual acts without manual-only anomalies.
    """
    h_int = abs(int(hash_val or 0))
    base_has_exp, base_ic, tier = _roll_openness_base_experience(h_int, openness)

    anal_rates = {"prude": 3, "moderate": 10, "bold": 10, "shameless": 28}
    anal_rate = anal_rates.get(tier, 10)

    liked_ids = _act_tokens_to_ids(act_likes)
    disliked_ids = _act_tokens_to_ids(act_dislikes)
    to_l = str(turn_offs or "").lower()
    is_service = _classify_dynamic_bucket(dynamic) == "devoted"
    is_female = _is_female_gender(gender)

    likes_oral_give = bool(liked_ids & {"giving_oral", "swallowing"})
    likes_oral_rec = bool(liked_ids & {"receiving_oral", "facial"})
    dislikes_oral = bool(disliked_ids & {"giving_oral", "receiving_oral"}) and not (likes_oral_give or likes_oral_rec)

    if intercourse_override == "non_virgin":
        intercourse_val = "non_virgin"
        has_any_exp = True
    elif intercourse_override == "virgin":
        intercourse_val = "virgin"
        has_any_exp = base_has_exp if has_experience_override is None else bool(has_experience_override)
    else:
        has_any_exp = base_has_exp if has_experience_override is None else bool(has_experience_override)
        intercourse_val = base_ic if has_any_exp else "virgin"

    if not has_any_exp and intercourse_val == "virgin":
        return {
            "intercourse": "virgin",
            "oral": "inexperienced",
            "manual": "inexperienced",
            "anal": "inexperienced",
        }

    # Shameless technical-virgin cannot occur if oral is disliked (would leave manual-only)
    if tier == "shameless" and intercourse_val == "virgin" and dislikes_oral:
        intercourse_val = "non_virgin"

    is_non_virgin = intercourse_val == "non_virgin"

    # 2. Oral Intimacy Track
    if is_non_virgin:
        if tier == "shameless":
            oral_rate = 92 if (likes_oral_give or likes_oral_rec or is_service) else 88
        elif tier == "bold":
            oral_rate = 86 if (likes_oral_give or likes_oral_rec or is_service) else 76
        elif tier == "moderate":
            oral_rate = 82 if (likes_oral_give or likes_oral_rec or is_service) else 65
        else:
            oral_rate = 78 if (likes_oral_give or likes_oral_rec or is_service) else 52
        if dislikes_oral and tier != "shameless":
            oral_rate = 12
        elif dislikes_oral:
            oral_rate = 25
    else:
        if tier == "shameless":
            oral_rate = 100
        elif tier == "bold":
            oral_rate = 0 if dislikes_oral else 92
        elif tier == "moderate":
            oral_rate = 20 if dislikes_oral else (80 if (likes_oral_give or likes_oral_rec) else 62)
        else:
            oral_rate = 10 if dislikes_oral else (75 if (likes_oral_give or likes_oral_rec) else 50)

    roll_oral = (h_int // 7) % 100
    if roll_oral < oral_rate:
        sub_oral = (h_int // 11) % 100
        if (likes_oral_give or is_service) and not likes_oral_rec:
            oral_val = "has_done_and_received_oral" if sub_oral >= 70 else "has_done_oral"
        elif likes_oral_rec and not likes_oral_give:
            oral_val = "has_done_and_received_oral" if sub_oral >= 70 else "has_received_oral"
        elif tier in ("shameless", "bold"):
            if sub_oral < 25:
                oral_val = "has_done_oral"
            elif sub_oral < 50:
                oral_val = "has_received_oral"
            else:
                oral_val = "has_done_and_received_oral"
        elif sub_oral < 40:
            oral_val = "has_done_oral"
        elif sub_oral < 80:
            oral_val = "has_received_oral"
        else:
            oral_val = "has_done_and_received_oral"
    else:
        oral_val = "inexperienced"

    # 3. Manual Intimacy Track
    if is_non_virgin:
        if tier == "shameless":
            manual_rate = 92
        elif tier == "bold":
            manual_rate = 85
        else:
            manual_rate = 85 if (is_service or "prolonged_teasing" in liked_ids) else 72
    else:
        if tier in ("shameless", "bold"):
            manual_rate = 100
        else:
            manual_rate = 82 if (is_service or "prolonged_teasing" in liked_ids) else 72

    roll_manual = (h_int // 13) % 100
    if roll_manual < manual_rate:
        sub_man = (h_int // 17) % 100
        if is_service:
            manual_val = "has_done_and_received_manual" if sub_man >= 65 else "has_done_manual"
        elif tier in ("shameless", "bold"):
            if sub_man < 22:
                manual_val = "has_done_manual"
            elif sub_man < 44:
                manual_val = "has_received_manual"
            else:
                manual_val = "has_done_and_received_manual"
        elif sub_man < 40:
            manual_val = "has_done_manual"
        elif sub_man < 80:
            manual_val = "has_received_manual"
        else:
            manual_val = "has_done_and_received_manual"
    else:
        manual_val = "inexperienced"

    # Guarantee experienced virgins have coherent foreplay (and shameless always have oral+manual if virgin)
    if has_any_exp and not is_non_virgin:
        if tier == "shameless":
            if oral_val == "inexperienced":
                oral_val = "has_done_and_received_oral"
            if manual_val == "inexperienced":
                manual_val = "has_done_and_received_manual"
        elif oral_val == "inexperienced" and manual_val == "inexperienced":
            if not dislikes_oral and (h_int % 2 == 0):
                oral_val = "has_done_and_received_oral" if tier == "bold" else "has_received_oral"
            else:
                manual_val = "has_done_and_received_manual" if tier == "bold" else "has_received_manual"

    # 4. Anal Intimacy Track
    anal_aversion = ("anal" in to_l) or ("backdoor" in to_l)
    likes_anal_give = ("giving_anal" in liked_ids) and not is_female
    likes_anal_rec = "receiving_anal" in liked_ids
    dislikes_anal = bool(disliked_ids & {"giving_anal", "receiving_anal"}) and not (likes_anal_give or likes_anal_rec)

    if anal_aversion or dislikes_anal or (tier == "prude" and not is_non_virgin):
        eff_anal_rate = 0
    elif likes_anal_give or likes_anal_rec:
        eff_anal_rate = 62 if is_non_virgin else max(anal_rate + 12, 22)
    elif is_non_virgin:
        eff_anal_rate = anal_rate + 8
    else:
        eff_anal_rate = max(0, anal_rate - 6)

    roll_anal = (h_int // 19) % 100
    if roll_anal < eff_anal_rate:
        if is_female:
            anal_val = "has_received_anal"
        elif likes_anal_give and not likes_anal_rec:
            sub_anal = (h_int // 23) % 100
            anal_val = "has_done_and_received_anal" if sub_anal >= 75 else "has_done_anal"
        elif likes_anal_rec and not likes_anal_give:
            sub_anal = (h_int // 23) % 100
            anal_val = "has_done_and_received_anal" if sub_anal >= 75 else "has_received_anal"
        else:
            sub_anal = (h_int // 23) % 100
            if sub_anal < 40:
                anal_val = "has_done_anal"
            elif sub_anal < 80:
                anal_val = "has_received_anal"
            else:
                anal_val = "has_done_and_received_anal"
    else:
        anal_val = "inexperienced"

    return {
        "intercourse": intercourse_val,
        "oral": oral_val,
        "manual": manual_val,
        "anal": anal_val,
    }


def normalize_body_preferences(
    raw_likes: Any = None,
    raw_dislikes: Any = None,
) -> tuple[List[str], List[str]]:
    """Normalizes BB/Ass, Height, and Physique body preferences into canonical keys.

    Enforces <=1 each for BB, Ass, and Height, and <=2 total across likes+dislikes for Physique,
    with zero contradictory overlap on the same key/axis.
    """
    valid_keys = set(BODY_PREFERENCE_KEYS)
    alias_map = {
        "smaller_bb": "smaller_bb",
        "small_bb": "smaller_bb",
        "likes_smaller_bb": "smaller_bb",
        "dislikes_smaller_bb": "smaller_bb",
        "bigger_bb": "bigger_bb",
        "big_bb": "bigger_bb",
        "large_bb": "bigger_bb",
        "likes_bigger_bb": "bigger_bb",
        "dislikes_bigger_bb": "bigger_bb",
        "smaller_ass": "smaller_ass",
        "small_ass": "smaller_ass",
        "smaller_rear": "smaller_ass",
        "likes_smaller_ass": "smaller_ass",
        "dislikes_smaller_ass": "smaller_ass",
        "bigger_ass": "bigger_ass",
        "big_ass": "bigger_ass",
        "large_ass": "bigger_ass",
        "bigger_rear": "bigger_ass",
        "likes_bigger_ass": "bigger_ass",
        "dislikes_bigger_ass": "bigger_ass",
        "taller_partner": "taller_partner",
        "taller": "taller_partner",
        "tall_partner": "taller_partner",
        "likes_taller": "taller_partner",
        "likes_taller_partner": "taller_partner",
        "dislikes_taller": "taller_partner",
        "dislikes_taller_partner": "taller_partner",
        "shorter_partner": "shorter_partner",
        "shorter": "shorter_partner",
        "short_partner": "shorter_partner",
        "likes_shorter": "shorter_partner",
        "likes_shorter_partner": "shorter_partner",
        "dislikes_shorter": "shorter_partner",
        "dislikes_shorter_partner": "shorter_partner",
    }
    for _p_tier in ("slim", "athletic", "muscular", "voluptuous", "stocky", "chubby"):
        _canon_p = f"physique_{_p_tier}"
        for _pfx in ("", "physique_", "likes_", "dislikes_", "likes_physique_", "dislikes_physique_"):
            for _sfx in ("", "_build", "_builds"):
                alias_map[f"{_pfx}{_p_tier}{_sfx}"] = _canon_p

    def _coerce_items(raw: Any) -> List[str]:
        if raw is None:
            return []
        if isinstance(raw, str):
            parts = [p.strip().lower().replace(" ", "_") for p in raw.split(",") if p.strip()]
        elif isinstance(raw, (list, tuple, set)):
            parts = [str(p or "").strip().lower().replace(" ", "_") for p in raw if str(p or "").strip()]
        else:
            return []
        out: List[str] = []
        for p in parts:
            canon = alias_map.get(p, p)
            if canon in valid_keys and canon not in out:
                out.append(canon)
        return out

    seen_bb = False
    seen_ass = False
    seen_height = False
    seen_physiques: set[str] = set()
    clean_likes: List[str] = []
    clean_dislikes: List[str] = []

    for item in _coerce_items(raw_likes):
        if item.endswith("_bb"):
            if seen_bb:
                continue
            seen_bb = True
        elif item.endswith("_ass"):
            if seen_ass:
                continue
            seen_ass = True
        elif item in ("taller_partner", "shorter_partner"):
            if seen_height:
                continue
            seen_height = True
        elif item in PHYSIQUE_PREFERENCE_KEYS:
            if item in seen_physiques or len(seen_physiques) >= 2:
                continue
            seen_physiques.add(item)
        clean_likes.append(item)

    for item in _coerce_items(raw_dislikes):
        if item.endswith("_bb"):
            if seen_bb:
                continue
            seen_bb = True
        elif item.endswith("_ass"):
            if seen_ass:
                continue
            seen_ass = True
        elif item in ("taller_partner", "shorter_partner"):
            if seen_height:
                continue
            seen_height = True
        elif item in PHYSIQUE_PREFERENCE_KEYS:
            if item in seen_physiques or len(seen_physiques) >= 2:
                continue
            seen_physiques.add(item)
        clean_dislikes.append(item)

    return clean_likes, clean_dislikes


def _extract_body_pref_trait_ids(traits: Any) -> set[str]:
    from mechanics.characters.traits import get_trait

    out: set[str] = set()
    if not traits:
        return out
    seq = [p.strip() for p in traits.split(",")] if isinstance(traits, str) else list(traits)
    for raw in seq:
        s = str((raw.get("id") or raw.get("name") or raw.get("label")) if isinstance(raw, Mapping) else raw or "").strip()
        if not s:
            continue
        t_def = get_trait(s)
        out.add(t_def["id"] if t_def else s.lower().replace(" ", "_"))
    return out


def _compute_body_pref_dislike_shift(hash_val: int, trait_ids: set[str], *, extra_bias: float = 0.0) -> Tuple[bool, float]:
    """Compute a shared per-character pickiness roll and dislike-tendency offset for coherent body preferences."""
    from mechanics.characters.traits import compute_trait_pickiness_bias
    from .preferences.generator import salted_pref_hash

    h_abs = abs(int(hash_val or 0))
    t_bias = compute_trait_pickiness_bias(trait_ids) + extra_bias
    picky_roll = salted_pref_hash(h_abs, "body_pickiness") % 100
    is_selective = picky_roll < max(8, min(32, int(round(18 + t_bias * 35))))
    return is_selective, t_bias


def generate_dynamic_height_preference(
    hash_val: int,
    gender: str = "",
    stature: str = "average",
    race: str = "",
    traits: Any = None,
    *,
    zero_dislikes: bool = False,
) -> Dict[str, List[str]]:
    """Deterministically roll 1 relative height preference influenced by gender, regular traits, and race.

    - Female favors taller_partner; Male favors shorter_partner; Non-binary is balanced.
    - Towering NPCs suppress taller_partner; Miniature NPCs suppress shorter_partner.
    - Feral kitsune:myobu_fox returns empty lists.
    """
    import random as _rand_ht
    from mechanics.characters.traits import classify_race_preference_family
    from .appearance import is_feral_rear_excluded, normalize_stature_tier
    from .preferences.generator import salted_pref_hash

    if is_feral_rear_excluded(race):
        return {"body_likes": [], "body_dislikes": []}

    g_low = str(gender or "").strip().lower()
    is_male = is_male_gender(g_low)
    is_fem = is_female_gender(g_low)
    trait_ids = _extract_body_pref_trait_ids(traits)
    race_fam = classify_race_preference_family(race)
    h_abs = abs(int(hash_val or 0))
    is_selective, t_bias = _compute_body_pref_dislike_shift(h_abs, trait_ids)

    if is_fem:
        w = {"lt": 58.0, "ls": 10.0, "ds": 24.0, "dt": 8.0}
    elif is_male:
        w = {"lt": 12.0, "ls": 56.0, "ds": 8.0, "dt": 24.0}
    else:
        w = {"lt": 35.0, "ls": 35.0, "ds": 15.0, "dt": 15.0}

    # Regular trait shifts
    shorter_tilt = len(trait_ids & {"protective", "commanding", "proud", "competitive", "delinquent", "honorable"})
    taller_tilt = len(trait_ids & {"gentle", "anxious", "hesitant", "devoted", "warm", "appreciative"})
    if shorter_tilt:
        w["ls"] += 7.0 * shorter_tilt
        w["dt"] += 3.5 * shorter_tilt
    if taller_tilt:
        w["lt"] += 7.0 * taller_tilt
        w["ds"] += 3.5 * taller_tilt

    # Race family shifts
    if race_fam in ("small_folk", "feline_vulpine", "elven_celestial"):
        w["lt"] += 6.0
        w["ds"] += 2.5
    elif race_fam == "stout_strong":
        if is_fem:
            w["lt"] += 5.0
            w["ds"] += 2.0
        else:
            w["ls"] += 6.0
            w["dt"] += 2.5

    # Polarity shift (coherent pickiness without inverting gender direction)
    if zero_dislikes:
        w["ds"] = 0.0
        w["dt"] = 0.0
    elif is_selective:
        w["lt"] *= 0.25
        w["ls"] *= 0.25
        w["ds"] *= 2.4
        w["dt"] *= 2.4
    elif t_bias > 0:
        w["ds"] *= (1.0 + t_bias)
        w["dt"] *= (1.0 + t_bias)
    elif t_bias < 0:
        w["lt"] *= (1.0 - t_bias)
        w["ls"] *= (1.0 - t_bias)

    # Extreme stature guards
    norm_stat = normalize_stature_tier(str(stature or "average"))
    if norm_stat == "towering":
        w["lt"] = 0.0
        w["dt"] = 0.0
    elif norm_stat == "miniature":
        w["ls"] = 0.0
        w["ds"] = 0.0

    pool = [k for k, val in w.items() if val > 0.0]
    if not pool:
        return {"body_likes": [], "body_dislikes": []}

    rng = _rand_ht.Random(salted_pref_hash(h_abs, "height_pref_v2"))
    picked = rng.choices(pool, weights=[w[k] for k in pool], k=1)[0]
    if picked == "lt":
        return {"body_likes": ["taller_partner"], "body_dislikes": []}
    if picked == "ls":
        return {"body_likes": ["shorter_partner"], "body_dislikes": []}
    if picked == "dt":
        return {"body_likes": [], "body_dislikes": ["taller_partner"]}
    return {"body_likes": [], "body_dislikes": ["shorter_partner"]}


def generate_dynamic_physique_preference(
    hash_val: int,
    gender: str = "",
    stature: str = "average",
    race: str = "",
    traits: Any = None,
    *,
    zero_dislikes: bool = False,
) -> Dict[str, List[str]]:
    """Deterministically roll 1-2 physique preferences across the 6 non-average tiers.

    Influenced by gender, regular traits, and race family, with zero overlap between likes
    and dislikes and asymmetric polarity (never forcing both a like and a dislike).
    """
    import random as _rand_ph
    from mechanics.characters.traits import classify_race_preference_family, roll_asymmetric_like_dislike_counts
    from .appearance import is_feral_rear_excluded
    from .preferences.generator import salted_pref_hash

    if is_feral_rear_excluded(race):
        return {"body_likes": [], "body_dislikes": []}

    _ = stature  # reserved for future build-contrast tuning
    g_low = str(gender or "").strip().lower()
    is_male = is_male_gender(g_low)
    is_fem = is_female_gender(g_low)
    trait_ids = _extract_body_pref_trait_ids(traits)
    race_fam = classify_race_preference_family(race)
    h_abs = abs(int(hash_val or 0))
    is_selective, t_bias = _compute_body_pref_dislike_shift(h_abs, trait_ids)

    if is_fem:
        like_w = {
            "physique_athletic": 2.4,
            "physique_muscular": 2.0,
            "physique_slim": 1.6,
            "physique_stocky": 1.3,
            "physique_voluptuous": 0.9,
            "physique_chubby": 0.8,
        }
    elif is_male:
        like_w = {
            "physique_voluptuous": 2.4,
            "physique_slim": 2.1,
            "physique_athletic": 1.8,
            "physique_chubby": 1.0,
            "physique_stocky": 0.8,
            "physique_muscular": 0.7,
        }
    else:
        like_w = {k: 1.5 for k in PHYSIQUE_PREFERENCE_KEYS}

    if trait_ids & {"competitive", "protective", "honorable", "commanding", "proud", "delinquent"}:
        like_w["physique_athletic"] += 1.2
        like_w["physique_muscular"] += 1.3
        like_w["physique_stocky"] += 0.8
    if trait_ids & {"warm", "gentle", "easygoing", "devoted", "appreciative"}:
        like_w["physique_chubby"] += 1.1
        like_w["physique_voluptuous"] += 1.0
        like_w["physique_stocky"] += 0.7
    if trait_ids & {"scholarly", "reserved", "methodical", "perceptive", "perfectionist", "diplomatic"}:
        like_w["physique_slim"] += 1.2
        like_w["physique_athletic"] += 0.9
    if trait_ids & {"flirtatious", "playful", "outgoing", "mischievous"}:
        like_w["physique_voluptuous"] += 1.1
        like_w["physique_athletic"] += 0.9
        like_w["physique_muscular"] += 0.7

    if race_fam == "stout_strong":
        like_w["physique_muscular"] += 1.3
        like_w["physique_stocky"] += 1.3
        like_w["physique_athletic"] += 0.8
    elif race_fam == "elven_celestial":
        like_w["physique_slim"] += 1.5
        like_w["physique_athletic"] += 1.0
    elif race_fam == "feline_vulpine":
        like_w["physique_slim"] += 1.2
        like_w["physique_athletic"] += 1.1
        like_w["physique_voluptuous"] += 0.9
    elif race_fam == "small_folk":
        like_w["physique_stocky"] += 0.9
        like_w["physique_muscular"] += 0.8
        like_w["physique_chubby"] += 1.0

    max_lw = max(like_w.values()) + 0.6
    dis_w = {k: max(0.35, max_lw - like_w[k]) for k in PHYSIQUE_PREFERENCE_KEYS}

    rng = _rand_ph.Random(salted_pref_hash(h_abs, "physique_pref_v1"))
    eff_bias = t_bias + (0.42 if is_selective else 0.0)
    n_likes, n_dis = roll_asymmetric_like_dislike_counts(
        rng,
        max_total=2,
        picky_bias=eff_bias,
        zero_dislikes=zero_dislikes,
    )
    if is_selective and not zero_dislikes:
        if rng.random() < 0.78:
            n_dis = n_likes + n_dis
            n_likes = 0

    def _pick_k(pool_keys: List[str], w_map: Dict[str, float], k_cnt: int) -> List[str]:
        rem = list(pool_keys)
        out: List[str] = []
        while rem and len(out) < k_cnt:
            chosen = rng.choices(rem, weights=[max(0.05, w_map[c]) for c in rem], k=1)[0]
            out.append(chosen)
            rem.remove(chosen)
        return out

    likes = _pick_k(list(PHYSIQUE_PREFERENCE_KEYS), like_w, n_likes)
    rem_for_dis = [k for k in PHYSIQUE_PREFERENCE_KEYS if k not in likes]
    dislikes = _pick_k(rem_for_dis, dis_w, n_dis)
    return {"body_likes": likes, "body_dislikes": dislikes}


def generate_dynamic_body_preferences(
    hash_val: int,
    *,
    gender: str = "",
    stature: str = "average",
    race: str = "",
    traits: Any = None,
    openness: str = "moderate",
    demeanor: str = "",
    dynamic: str = "",
    include_height: bool = False,
    include_physique: bool = False,
    ensure_at_least_one: bool = True,
    zero_dislikes: bool = False,
) -> Dict[str, List[str]]:
    """Deterministically roll BB, Ass, and optional Height & Physique preferences.

    Skewed by gender, regular traits, race family, and the 3 intimate axes.
    Uses shared per-character pickiness coherence so selective characters naturally lean
    dislike across axes while positive characters lean like.
    """
    from .appearance import is_feral_rear_excluded
    from .preferences.generator import salted_pref_hash

    if is_feral_rear_excluded(race):
        return {"body_likes": [], "body_dislikes": []}

    h_abs = abs(int(hash_val or 0))
    g_low = str(gender or "").strip().lower()
    is_fem = is_female_gender(g_low)
    is_male = is_male_gender(g_low)
    trait_ids = _extract_body_pref_trait_ids(traits)

    op_low = str(openness or "moderate").strip().lower()
    if any(k in op_low for k in ("prude", "modest", "chaste", "guarded")):
        op_key = "prude"
    elif any(k in op_low for k in ("shameless", "lewd", "pervert", "hedonist")):
        op_key = "shameless"
    elif any(k in op_low for k in ("bold", "uninhibited")):
        op_key = "bold"
    else:
        op_key = "moderate"
    dyn_key = str(dynamic or "").strip().lower().split("—", 1)[0].split("(", 1)[0].strip()
    dem_key = str(demeanor or "").strip().lower().split("—", 1)[0].split("(", 1)[0].strip()

    like_boost = 0
    if op_key in ("bold", "shameless"):
        like_boost += 7
    if dyn_key == "voracious":
        like_boost += 6
    if dem_key in ("sultry", "ardent"):
        like_boost += 5

    dislike_boost = 0
    if op_key == "prude":
        dislike_boost += 4
    if dem_key == "composed":
        dislike_boost += 5
    if dyn_key == "provocateur":
        dislike_boost += 4
    if op_key == "shameless":
        dislike_boost = max(0, dislike_boost - 3)

    is_selective, _ = _compute_body_pref_dislike_shift(
        h_abs, trait_ids, extra_bias=(dislike_boost - like_boost) * 0.015
    )

    likes: List[str] = []
    dislikes: List[str] = []

    # BB axis
    bb_like_pct = (30 if is_male else (22 if is_fem else 26)) + like_boost
    bb_dis_pct = (12 if is_male else (10 if is_fem else 11)) + dislike_boost
    if is_selective and not zero_dislikes:
        bb_like_pct = max(4, bb_like_pct // 4)
        bb_dis_pct = min(65, bb_dis_pct * 3)
    bb_big_share = 68 if is_male else (45 if is_fem else 52)
    bb_roll = salted_pref_hash(h_abs, "body_bb") % 100
    if bb_roll < bb_like_pct:
        pick_big = (salted_pref_hash(h_abs, "body_bb_dir") % 100) < bb_big_share
        likes.append("bigger_bb" if pick_big else "smaller_bb")
    elif not zero_dislikes and bb_roll < bb_like_pct + bb_dis_pct:
        pick_big = (salted_pref_hash(h_abs, "body_bb_dis_dir") % 100) < (100 - bb_big_share)
        dislikes.append("bigger_bb" if pick_big else "smaller_bb")

    # Ass axis
    ass_like_pct = (30 if is_male else (24 if is_fem else 26)) + like_boost
    ass_dis_pct = (12 if is_male else (10 if is_fem else 11)) + dislike_boost
    if is_selective and not zero_dislikes:
        ass_like_pct = max(4, ass_like_pct // 4)
        ass_dis_pct = min(65, ass_dis_pct * 3)
    ass_big_share = 66 if is_male else (52 if is_fem else 55)
    ass_roll = salted_pref_hash(h_abs, "body_ass") % 100
    if ass_roll < ass_like_pct:
        pick_big = (salted_pref_hash(h_abs, "body_ass_dir") % 100) < ass_big_share
        likes.append("bigger_ass" if pick_big else "smaller_ass")
    elif not zero_dislikes and ass_roll < ass_like_pct + ass_dis_pct:
        pick_big = (salted_pref_hash(h_abs, "body_ass_dis_dir") % 100) < (100 - ass_big_share)
        dislikes.append("bigger_ass" if pick_big else "smaller_ass")

    if include_height:
        ht_res = generate_dynamic_height_preference(
            h_abs,
            gender=gender,
            stature=stature,
            race=race,
            traits=traits,
            zero_dislikes=zero_dislikes,
        )
        likes.extend(ht_res.get("body_likes") or [])
        dislikes.extend(ht_res.get("body_dislikes") or [])

    if include_physique:
        ph_res = generate_dynamic_physique_preference(
            h_abs,
            gender=gender,
            stature=stature,
            race=race,
            traits=traits,
            zero_dislikes=zero_dislikes,
        )
        likes.extend(ph_res.get("body_likes") or [])
        dislikes.extend(ph_res.get("body_dislikes") or [])

    if zero_dislikes:
        dislikes = []

    if ensure_at_least_one and not likes and not dislikes:
        axis_weights: List[Tuple[str, int]] = [
            ("bb", 40 if is_male else (28 if is_fem else 34)),
            ("ass", 40 if is_male else (30 if is_fem else 34)),
        ]
        total_w = sum(w for _, w in axis_weights)
        r_ax = salted_pref_hash(h_abs, "body_ensure_axis") % total_w
        chosen_axis = axis_weights[0][0]
        acc = 0
        for ax_name, ax_w in axis_weights:
            acc += ax_w
            if r_ax < acc:
                chosen_axis = ax_name
                break
        like_prob = 100 if zero_dislikes else (20 if is_selective else max(55, min(88, 74 + like_boost - dislike_boost)))
        is_like_pick = (salted_pref_hash(h_abs, "body_ensure_pol") % 100) < like_prob
        if chosen_axis == "bb":
            big_s = bb_big_share if is_like_pick else (100 - bb_big_share)
            tok = "bigger_bb" if (salted_pref_hash(h_abs, "body_ensure_dir") % 100) < big_s else "smaller_bb"
        else:
            big_s = ass_big_share if is_like_pick else (100 - ass_big_share)
            tok = "bigger_ass" if (salted_pref_hash(h_abs, "body_ensure_dir") % 100) < big_s else "smaller_ass"
        if is_like_pick:
            likes.append(tok)
        else:
            dislikes.append(tok)

    clean_likes, clean_dislikes = normalize_body_preferences(likes, dislikes)
    return {"body_likes": clean_likes, "body_dislikes": clean_dislikes}


def generate_dynamic_intimate_attributes(
    hash_val: int,
    race: str = "",
    gender: str = "",
    dynamic: str = "",
    openness: str = "moderate",
    traits: List[str] = None,
    *,
    demeanor: str = "",
    stature: str = "average",
    act_likes_override: str = "",
    fetishes_override: str = "",
    is_virgin_override: Optional[bool] = None,
) -> Dict[str, Any]:
    """Dynamically generates coherent sensitive spots, unified intimate_preferences, mirrored legacy fields, 4-track experience, body preferences, and undergarments."""
    has_any_exp, intercourse_val, _ = _roll_openness_base_experience(hash_val, openness)
    if is_virgin_override is True:
        intercourse_val = "virgin"
        has_any_exp = False
    elif is_virgin_override is False:
        intercourse_val = "non_virgin"
        has_any_exp = True
    phys_str, _ = generate_dynamic_turn_ons_and_spots(hash_val, race=race, dynamic=dynamic)

    sk_ov = (
        resolve_preference_id(fetishes_override)
        if (fetishes_override and str(fetishes_override).strip().lower() not in ("none", "none (vanilla)", "unknown"))
        else None
    )
    likes_ov = _split_override_ids(act_likes_override) if str(act_likes_override or "").strip() else None

    unified_prefs = roll_unified_intimate_preferences(
        hash_val,
        race=race,
        gender=gender,
        dynamic=dynamic,
        demeanor=demeanor,
        openness=openness,
        traits=traits,
        is_virgin=(intercourse_val == "virgin"),
        signature_kink_override=sk_ov,
        likes_override=likes_ov,
    )
    projected = project_preferences_to_legacy_fields(unified_prefs)

    experience = generate_dynamic_intimate_experience(
        hash_val,
        openness=openness,
        gender=gender,
        act_likes=projected["act_likes"],
        act_dislikes=projected["act_dislikes"],
        turn_offs=projected["turn_offs"],
        dynamic=dynamic,
        intercourse_override=intercourse_val,
        has_experience_override=has_any_exp,
    )
    undergarments = generate_procedural_undergarments(gender=gender, openness=openness, dynamic=dynamic, hash_val=hash_val)
    body_prefs = generate_dynamic_body_preferences(
        hash_val,
        gender=gender,
        stature=stature,
        race=race,
        traits=traits,
        openness=openness,
        demeanor=demeanor,
        dynamic=dynamic,
        include_height=True,
        include_physique=True,
        ensure_at_least_one=True,
    )

    return {
        "sensitive_spots": phys_str,
        "intimate_preferences": unified_prefs,
        "turn_ons": projected["turn_ons"],
        "turn_offs": projected["turn_offs"],
        "desires_and_kinks": projected["desires_and_kinks"],
        "combined_turn_ons": projected["combined_turn_ons"],
        "fetishes": projected["fetishes"],
        "act_likes": projected["act_likes"],
        "act_dislikes": projected["act_dislikes"],
        "intercourse": experience["intercourse"],
        "oral": experience["oral"],
        "manual": experience["manual"],
        "anal": experience["anal"],
        "undergarments": undergarments,
        "body_likes": body_prefs["body_likes"],
        "body_dislikes": body_prefs["body_dislikes"],
    }

def generate_intimate_synergy_tip(name: str, discovered: Dict[str, Any], info_level: int = 1) -> Dict[str, str]:
    """Generates an actionable intimate synergy helper tip based on discovered intimate traits."""
    spots = discovered.get("turn_ons") or discovered.get("sensitive_spots")
    likes = discovered.get("act_likes")
    fetish = discovered.get("fetishes")
    dynamic = discovered.get("dynamic")
    demeanor = discovered.get("demeanor")

    if spots or likes or fetish or dynamic or demeanor:
        trigger_parts = []
        if spots:
            clean_s = ", ".join([x.replace("(Physical)", "").replace("(Action)", "").strip() for x in str(spots).split(",") if x.strip()])
            trigger_parts.append(f"{clean_s.lower()}")
        if likes:
            trigger_parts.append(f"initiating {likes.lower()}")

        trigger_phrase = " or ".join(trigger_parts) if trigger_parts else "their intimate turn-ons"
        dyn_phrase = f"matches their {dynamic} dynamic" if dynamic else (f"appeals to their {demeanor} nature" if demeanor else "pleases them deeply")

        msg = (
            f"✨ **Active Synergy (+2 to +4 Bonus)**: Choices that target {name}'s {trigger_phrase} "
            f"directly {dyn_phrase}, granting a **+2 to +4 bonus** to check resolution during intimate and romantic scenes."
        )
        if fetish and fetish not in ("None", "None (Vanilla)"):
            msg += f" Indulging their kink (*{fetish}*) grants a massive affinity surge."
        turn_offs = discovered.get("turn_offs")
        if turn_offs and turn_offs not in ("None", "Unknown", ""):
            msg += f" ⚠️ **Turn-Off Warning**: Triggering their aversions (*{turn_offs}*) causes an immediate DC penalty (+5) and severe affinity loss."

        return {
            "name": "💡 Active Intimate Synergy & Modifiers",
            "value": msg
        }
    else:
        return {
            "name": "🔒 Intimate Synergy",
            "value": (
                f"*Synergy triggers are undiscovered. Reaching Level 3/3 Disclosure or unlocking intimate "
                f"encounters with {name} will reveal actions that grant a **+2 to +4 bonus** during intimate choices.*"
            )
        }

def generate_past_partner_role(scenario: str = "fantasy", hash_val: int = 0) -> str:
    """Dynamically rolls a setting-appropriate role for past partners from namegen_data.json."""
    try:
        from content.namegen import generate_role
        return generate_role(scenario=scenario, hash_val=hash_val)
    except Exception:
        return "Former Classmate"

def generate_past_partner_name(scenario: str = "fantasy", partner_gender: str = "male", hash_val: int = 0) -> str:
    """Dynamically generates a past partner name from namegen according to scenario, gender, and cultural rules."""
    try:
        from content import namegen
        return namegen.generate_person_name(scenario=scenario, gender=partner_gender, seed=hash_val if hash_val else None)
    except Exception:
        is_female = ("female" in partner_gender.lower() or "woman" in partner_gender.lower() or "girl" in partner_gender.lower())
        return "Elena Vance" if is_female else "Julian Vance" 

def compute_past_history_seed(name: str, race: str = "", session_seed: str = "") -> str:
    """Computes canonical deterministic seed string for past intimate history & ex-partner generation."""
    name_str = str(name or "npc").strip() or "npc"
    race_str = str(race or "human").strip() or "human"
    sess_str = str(session_seed if session_seed not in (None, "") else 0)
    return f"{name_str}_{race_str}_{sess_str}"


def resolve_non_player_existing_partner(
    relations: Any,
    *,
    basic_info: Any = None,
    npc_id: str = "",
    is_desire_room_partner: bool = False,
    player_names: Optional[Iterable[str]] = None,
) -> tuple[bool, str, str]:
    """
    Return `(True, name, role)` ONLY when the NPC has an active NON-PLAYER NPC
    current partner in `relations`. Never treats `track == 'romantic'` or a
    player-partnered / Desire Room NPC as having a background NPC partner.
    """
    nid_low = str(npc_id or "").strip().lower()
    bi = basic_info if isinstance(basic_info, Mapping) else {}
    if is_desire_room_partner or nid_low.startswith("desire_") or bool(bi.get("is_desire_room_partner")):
        return (False, "", "")
    if not isinstance(relations, Mapping):
        return (False, "", "")
    rom = relations.get("romance") if isinstance(relations.get("romance"), Mapping) else {}
    cp = rom.get("current_partner") or relations.get("current_partner")
    if not cp:
        return (False, "", "")
    if isinstance(cp, Mapping):
        cp_name = str(cp.get("name") or "").strip()
        cp_id = str(cp.get("npc_id") or cp.get("person_key") or cp.get("id") or "").strip().lower()
        cp_role = str(cp.get("role") or "").strip()
    else:
        cp_name = str(cp).strip()
        cp_id = cp_name.lower().replace(" ", "_")
        cp_role = ""
    if not cp_name:
        return (False, "", "")
    player_tokens = {"player", "pc", "you", "the player"}
    for raw_pn in (player_names or ()):
        pn = str(raw_pn or "").strip().lower()
        if pn:
            player_tokens.add(pn)
            player_tokens.add(pn.replace(" ", "_"))
    if (
        cp_id in player_tokens
        or cp_id.startswith("player:")
        or cp_name.lower() in player_tokens
    ):
        return (False, "", "")
    return (True, cp_name, cp_role)


_STALE_CURR_PARTNER_PHRASE_RE = re.compile(r"\bwith\s+current\s+partner\s+", re.IGNORECASE)
_STALE_CURR_PARTNER_TAG_RE = re.compile(r",\s*Current\s+Partner\)", re.IGNORECASE)
_STALE_SECRET_AFFAIR_PHRASE_RE = re.compile(r"\bin\s+a\s+secret\s+affair\s+with\s+", re.IGNORECASE)
_STALE_SECRET_AFFAIR_TAG_RE = re.compile(r",\s*Secret\s+Affair\)", re.IGNORECASE)


def sanitize_past_history_against_player_partner(entries: List[str]) -> List[str]:
    """Normalize stale NPC 'Current Partner' / 'Secret Affair' labels into 'Ex-Partner' when no non-player partner exists."""
    cleaned: List[str] = []
    for raw in (entries or []):
        s = str(raw or "")
        if s:
            s = _STALE_CURR_PARTNER_PHRASE_RE.sub("during a past relationship with ", s)
            s = _STALE_CURR_PARTNER_TAG_RE.sub(", Ex-Partner)", s)
            s = _STALE_SECRET_AFFAIR_PHRASE_RE.sub("during a past fling with ", s)
            s = _STALE_SECRET_AFFAIR_TAG_RE.sub(", Ex-Partner)", s)
        cleaned.append(s)
    return cleaned


def generate_past_intimate_history(
    hash_val: int = 0,
    race: str = "",
    gender: str = "",
    scenario: str = "fantasy",
    openness: str = "moderate",
    intercourse: str = "",
    oral: str = "",
    manual: str = "",
    anal: str = "",
    has_existing_partner: bool = False,
    act_likes: Any = "",
    preferred_ex_partners: Optional[List[Dict[str, Any]]] = None,
    existing_partner_name: str = "",
    existing_partner_role: str = "",
    age_group: str = "",
    traits: Optional[List[Any]] = None,
    intimate_dynamic: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Generates a structured past intimate history record with 4-tier scaling across
    Prude (1 partner, 1-4 times), Moderate (1-3 partners, 2-6 times),
    Bold (1-3 partners, 4-10 times), and Shameless (3-6 partners, 6-18 times + affair chance).
    STRICT SAFEGUARD: If purely virgin and inexperienced across all tracks, returns None.
    """
    i_state = (intercourse or "virgin").strip().lower()
    o_state = (oral or "inexperienced").strip().lower()
    m_state = (manual or "inexperienced").strip().lower()
    a_state = (anal or "inexperienced").strip().lower()

    if i_state in ("virgin", "unknown", "") and o_state in ("inexperienced", "unknown", "none", "") and m_state in ("inexperienced", "unknown", "none", "") and a_state in ("inexperienced", "unknown", "none", ""):
        return None
    if str(age_group or "").strip().lower() == "child":
        return None

    from mechanics.social.relationships.partner_demographics import roll_partner_demographic_and_role
    eff_subj_age_group = str(age_group or "").strip().lower() or "young_adult"

    raw_g = str(gender or "").strip().lower()
    is_char_male = is_male_gender(raw_g)
    is_char_female = is_female_gender(raw_g)

    # Biological gender invariant for anal intimacy:
    # Female characters can only receive anal intimacy. They can never give / perform anal.
    if is_char_female and a_state in ("has_done_anal", "has_done_and_received_anal"):
        a_state = "has_received_anal"

    open_tier = _openness_tier(openness)
    is_shameless = open_tier == "shameless"
    is_prude = open_tier == "prude"
    is_bold = open_tier == "bold"
    h_int = abs(int(hash_val or 0))

    # 4-Tier Past Partner Scaling grounded in openness
    if is_prude:
        partner_count = 1
        base_enc_min, base_enc_max = 1, 4
    elif is_shameless:
        partner_count = 3 + ((h_int // 19) % 4)  # 3 to 6
        base_enc_min, base_enc_max = 6, 18
    elif is_bold:
        partner_count = 1 + ((h_int // 19) % 3)  # 1 to 3
        base_enc_min, base_enc_max = 4, 10
    else:
        partner_count = 1 + ((h_int // 19) % 3)  # 1 to 3
        base_enc_min, base_enc_max = 2, 6

    # Secret affair ONLY when NPC actually has an existing partner
    has_affair = is_shameless and bool(has_existing_partner) and partner_count >= 2 and (((h_int // 31) % 100) < 70)

    entries = []
    partners_data = []
    structured_events = []
    romantic_ex_assigned = 0

    for p_idx in range(partner_count):
        p_hash = h_int + p_idx * 79 + 17

        # Partner gender determination:
        # Females have male partners.
        # Males: if engaging in received anal (or mutual anal), the partner must be male (M/M).
        # Otherwise default partner is female.
        if is_char_female:
            partner_gender = "male"
        else:
            if a_state in ("has_received_anal", "has_done_and_received_anal"):
                partner_gender = "male"
            else:
                partner_gender = "female"

        if preferred_ex_partners and p_idx < len(preferred_ex_partners) and isinstance(preferred_ex_partners[p_idx], dict):
            pref_p = preferred_ex_partners[p_idx]
            partner_name = str(pref_p.get("name") or "").strip() or generate_past_partner_name(scenario=scenario, partner_gender=partner_gender, hash_val=p_hash)
            role = strip_partner_context_from_role(str(pref_p.get("role") or "").strip() or generate_past_partner_role(scenario=scenario, hash_val=p_hash))
            rolled_demo = None
            partner_age_group = str(pref_p.get("age_group") or "").strip().lower()
        else:
            rolled_demo = roll_partner_demographic_and_role(
                eff_subj_age_group,
                openness=openness,
                traits=list(traits or ()),
                intimate_dynamic=intimate_dynamic,
                partner_context="secret_affair" if (has_affair and p_idx >= 1) else "ex_partner",
                scenario=scenario,
                hash_val=p_hash,
            )
            partner_name = generate_past_partner_name(scenario=scenario, partner_gender=partner_gender, hash_val=p_hash)
            role = strip_partner_context_from_role(
                (rolled_demo["role"] if rolled_demo else "") or generate_past_partner_role(scenario=scenario, hash_val=p_hash)
            )
            partner_age_group = (rolled_demo["age_group"] if rolled_demo else eff_subj_age_group)

        is_this_affair = has_affair and p_idx >= 1
        if is_this_affair:
            partner_context = "secret_affair"
        elif preferred_ex_partners and p_idx < len(preferred_ex_partners) and isinstance(preferred_ex_partners[p_idx], dict):
            partner_context = str(preferred_ex_partners[p_idx].get("partner_context") or "ex_partner").strip().lower()
            if partner_context not in PARTNER_CONTEXT_LABELS:
                partner_context = "ex_partner"
        elif is_prude:
            ctx_roll = (p_hash // 29) % 100
            if ctx_roll < 5 and not has_existing_partner:
                partner_context = "fwb" if ctx_roll < 3 else "casual_hookup"
            elif has_existing_partner:
                partner_context = "current_partner"
            else:
                partner_context = "ex_partner"
        elif is_shameless:
            if p_idx == 0 and has_existing_partner and ((p_hash // 41) % 100) < 35:
                partner_context = "current_partner"
            else:
                ctx_roll = (p_hash // 29) % 100
                if ctx_roll < 75 or romantic_ex_assigned >= 2:
                    partner_context = "fwb" if ((p_hash // 13) % 2 == 0) else "casual_hookup"
                else:
                    partner_context = "ex_partner"
                    romantic_ex_assigned += 1
        elif is_bold:
            if p_idx == 0 and has_existing_partner and ((p_hash // 41) % 100) < 50:
                partner_context = "current_partner"
            else:
                ctx_roll = (p_hash // 29) % 100
                if ctx_roll < 32:
                    partner_context = "fwb" if ((p_hash // 13) % 2 == 0) else "casual_hookup"
                else:
                    partner_context = "ex_partner"
                    romantic_ex_assigned += 1
        else:  # moderate
            if p_idx == 0 and has_existing_partner and ((p_hash // 41) % 100) < 55:
                partner_context = "current_partner"
            else:
                ctx_roll = (p_hash // 29) % 100
                if ctx_roll < 18:
                    partner_context = "fwb" if ((p_hash // 13) % 2 == 0) else "casual_hookup"
                else:
                    partner_context = "ex_partner"
                    romantic_ex_assigned += 1

        if partner_context == "current_partner" and existing_partner_name:
            partner_name = str(existing_partner_name).strip()
            clean_ep_role = strip_partner_context_from_role(str(existing_partner_role or "").strip())
            if clean_ep_role:
                role = clean_ep_role

        eff_min = base_enc_min
        eff_max = base_enc_max
        if is_prude and partner_context in CASUAL_PARTNER_CONTEXTS:
            eff_min, eff_max = 1, 2
        elif partner_context == "casual_hookup":
            eff_min = max(1, base_enc_min // 2)
            eff_max = max(eff_min + 1, min(base_enc_max, 5 if is_shameless else 3))

        enc_range = max(1, eff_max - eff_min + 1)
        count = eff_min + (p_hash % enc_range)
        count_str = "1 time" if count == 1 else f"{count} times"

        ctx_label = PARTNER_CONTEXT_LABELS[partner_context]
        role_label = f"{role}, {ctx_label}"

        liked_ids_ph = _act_tokens_to_ids(act_likes)
        has_intercourse = (i_state == "non_virgin") and (
            p_idx == 0 or is_shameless or (o_state == "inexperienced" and m_state == "inexperienced" and a_state == "inexperienced") or (p_hash % 2 == 0)
        )
        oral_favored_ph = bool(liked_ids_ph & {"giving_oral", "receiving_oral", "swallowing", "facial"})
        anal_favored_ph = bool(liked_ids_ph & {"giving_anal", "receiving_anal"})
        has_oral = (o_state != "inexperienced") and (
            p_idx == 0 or partner_count <= 2 or is_shameless or oral_favored_ph or ((p_hash // 3) % 100) < 75
        )
        has_manual = (m_state != "inexperienced") and (
            p_idx == 0 or partner_count <= 2 or is_shameless or ((p_hash // 5) % 100) < 75
        )
        has_anal = (a_state != "inexperienced") and (
            p_idx == 0 or partner_count <= 2 or anal_favored_ph or ((p_hash // 7) % 100) < 60
        )

        # Ensure every partner has at least 1 active structured act
        if not (has_intercourse or has_oral or has_manual or has_anal):
            if i_state == "non_virgin":
                has_intercourse = True
            elif o_state != "inexperienced":
                has_oral = True
            elif a_state != "inexperienced":
                has_anal = True
            else:
                has_manual = True

        ic_count = count
        ic_str = "1 time" if ic_count == 1 else f"{ic_count} times"

        o_count = eff_min + ((p_hash // 7) % enc_range)
        o_str = "1 time" if o_count == 1 else f"{o_count} times"

        m_count = eff_min + ((p_hash // 11) % enc_range)
        m_str = "1 time" if m_count == 1 else f"{m_count} times"

        a_count = eff_min + ((p_hash // 13) % enc_range)
        a_str = "1 time" if a_count == 1 else f"{a_count} times"

        oral_act = ""
        oral_participle = ""
        if has_oral:
            if o_state == "has_done_oral":
                oral_act = f"performed oral ({o_str})"
                oral_participle = f"performing oral ({o_str})"
            elif o_state == "has_received_oral":
                oral_act = f"received oral ({o_str})"
                oral_participle = f"receiving oral ({o_str})"
            else:
                oral_act = f"performed & received oral ({o_str})"
                oral_participle = f"performing & receiving oral ({o_str})"

        manual_act = ""
        manual_participle = ""
        if has_manual:
            if m_state == "has_done_manual":
                manual_act = f"manually stimulated partner ({m_str})"
                manual_participle = f"manually stimulating partner ({m_str})"
            elif m_state == "has_received_manual":
                manual_act = f"received manual stimulation ({m_str})"
                manual_participle = f"receiving manual stimulation ({m_str})"
            else:
                manual_act = f"mutual manual foreplay ({m_str})"
                manual_participle = f"engaging in mutual manual foreplay ({m_str})"

        anal_act = ""
        anal_participle = ""
        if has_anal:
            if is_char_female or a_state == "has_received_anal":
                anal_act = f"received anal ({a_str})"
                anal_participle = f"receiving anal ({a_str})"
            elif a_state == "has_done_anal":
                anal_act = f"performed anal ({a_str})"
                anal_participle = f"performing anal ({a_str})"
            else:
                anal_act = f"engaged in anal intimacy ({a_str})"
                anal_participle = f"engaging in anal intimacy ({a_str})"

        # Collect structured events for this partner
        partner_ev_start = len(structured_events)
        if has_intercourse:
            structured_events.append({
                "act_type": "intercourse",
                "direction": "mutual",
                "count": ic_count,
                "partner_name": partner_name,
                "partner_role": role_label,
                "partner_context": partner_context,
                "is_secret_affair": is_this_affair,
                "is_physical": True,
                "partner_gender": partner_gender,
                "turn_number": 0,
                "event_origin": "past_history"
            })
        if has_oral:
            o_dir = "give" if o_state == "has_done_oral" else ("receive" if o_state == "has_received_oral" else "mutual")
            structured_events.append({
                "act_type": "oral",
                "direction": o_dir,
                "count": o_count,
                "partner_name": partner_name,
                "partner_role": role_label,
                "partner_context": partner_context,
                "is_secret_affair": is_this_affair,
                "is_physical": True,
                "partner_gender": partner_gender,
                "turn_number": 0,
                "event_origin": "past_history"
            })
        if has_manual:
            m_dir = "give" if m_state == "has_done_manual" else ("receive" if m_state == "has_received_manual" else "mutual")
            structured_events.append({
                "act_type": "manual",
                "direction": m_dir,
                "count": m_count,
                "partner_name": partner_name,
                "partner_role": role_label,
                "partner_context": partner_context,
                "is_secret_affair": is_this_affair,
                "is_physical": True,
                "partner_gender": partner_gender,
                "turn_number": 0,
                "event_origin": "past_history"
            })
        if has_anal:
            if is_char_female:
                a_dir = "receive"
            elif a_state == "has_done_anal":
                a_dir = "give"
            elif a_state == "has_received_anal":
                a_dir = "receive"
            else:
                a_dir = "mutual"
            structured_events.append({
                "act_type": "anal",
                "direction": a_dir,
                "count": a_count,
                "partner_name": partner_name,
                "partner_role": role_label,
                "partner_context": partner_context,
                "is_secret_affair": is_this_affair,
                "is_physical": True,
                "partner_gender": partner_gender,
                "turn_number": 0,
                "event_origin": "past_history"
            })

        _ctx_phrase_map = {
            "ex_partner": "during a past relationship with",
            "current_partner": "with current partner",
            "fwb": "in a FWB arrangement with",
            "casual_hookup": "in a casual hookup with",
        }
        _ctx_prep = _ctx_phrase_map.get(partner_context, "during a past relationship with")

        # Multi-act synthesis
        if has_intercourse and has_oral and has_manual and has_anal:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}), {oral_participle}, {manual_participle} & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time), {oral_act}, {manual_act} and {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}), {oral_act}, {manual_act} & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse and has_oral and has_anal:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}), {oral_participle} & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time), {oral_act} and {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}), {oral_act} & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse and has_oral and has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}), {oral_participle} & {manual_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time), {oral_act} and {manual_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}), {oral_act} & {manual_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse and has_anal and has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}), {manual_participle} & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time), {manual_act} and {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}), {manual_act} & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse and has_oral:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}) & {oral_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time) and {oral_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}) & {oral_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse and has_anal:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}) & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time) and {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}) & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse and has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}) & {manual_participle} with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity & had intercourse (1 time) and {manual_act} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse ({ic_str}) & {manual_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_intercourse:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by having intercourse ({ic_str}) with '{partner_name}' ({role_label}) behind partner's back"
            elif ic_count == 1 and p_idx == 0 and partner_context in ("ex_partner", "current_partner"):
                entry = f"Past History: Lost virginity and had intercourse 1 time with '{partner_name}' ({role_label})"
            else:
                entry = f"Past History: Had intercourse {count_str} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_oral and has_anal and has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) through {oral_participle}, {manual_participle} & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            else:
                entry = f"Past History: Engaged in {oral_act}, {manual_act} & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_oral and has_anal:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) by {oral_participle} & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            else:
                entry = f"Past History: Engaged in {oral_act} & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_oral and has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) through {oral_participle} & {manual_participle} with '{partner_name}' ({role_label}) behind partner's back"
            else:
                entry = f"Past History: Engaged in {oral_act} & {manual_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_anal and has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) through {manual_participle} & {anal_participle} with '{partner_name}' ({role_label}) behind partner's back"
            else:
                entry = f"Past History: Engaged in {manual_act} & {anal_act} {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_oral:
            if o_state == "has_done_oral":
                if is_this_affair:
                    entry = f"Past History: Secret affair ({count_str}) by performing oral ({count_str}) with '{partner_name}' ({role_label}) behind partner's back"
                else:
                    entry = f"Past History: Performed oral {count_str} {_ctx_prep} '{partner_name}' ({role_label})"
            elif o_state == "has_received_oral":
                if is_this_affair:
                    entry = f"Past History: Secret affair ({count_str}) by receiving oral ({count_str}) from '{partner_name}' ({role_label}) behind partner's back"
                else:
                    entry = f"Past History: Received oral {count_str} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                if is_this_affair:
                    entry = f"Past History: Secret affair ({count_str}) through mutual oral intimacy ({count_str}) with '{partner_name}' ({role_label}) behind partner's back"
                else:
                    entry = f"Past History: Engaged in mutual oral intimacy ({count_str}) {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_anal:
            if is_char_female or a_state == "has_received_anal":
                if is_this_affair:
                    entry = f"Past History: Secret affair ({count_str}) by receiving anal ({count_str}) from '{partner_name}' ({role_label}) behind partner's back"
                else:
                    entry = f"Past History: Received anal {count_str} {_ctx_prep} '{partner_name}' ({role_label})"
            elif a_state == "has_done_anal":
                if is_this_affair:
                    entry = f"Past History: Secret affair ({count_str}) by performing anal ({count_str}) with '{partner_name}' ({role_label}) behind partner's back"
                else:
                    entry = f"Past History: Performed anal {count_str} {_ctx_prep} '{partner_name}' ({role_label})"
            else:
                if is_this_affair:
                    entry = f"Past History: Secret affair ({count_str}) through anal intimacy ({count_str}) with '{partner_name}' ({role_label}) behind partner's back"
                else:
                    entry = f"Past History: Engaged in anal intimacy ({count_str}) {_ctx_prep} '{partner_name}' ({role_label})"
        elif has_manual:
            if is_this_affair:
                entry = f"Past History: Secret affair ({count_str}) through manual intimacy with '{partner_name}' ({role_label}) behind partner's back"
            elif m_state == "has_done_manual":
                entry = f"Past History: Manually stimulated '{partner_name}' ({role_label}) {count_str}"
            elif m_state == "has_received_manual":
                entry = f"Past History: Received manual stimulation from '{partner_name}' ({role_label}) {count_str}"
            else:
                entry = f"Past History: Mutual manual petting & foreplay ({count_str}) {_ctx_prep} '{partner_name}' ({role_label})"
        else:
            entry = f"Past History: Prior intimate encounter ({count_str}) {_ctx_prep} '{partner_name}' ({role_label})"

        for _ev_added in structured_events[partner_ev_start:]:
            _ev_added["narrative_summary"] = entry
            if partner_age_group:
                _ev_added["partner_age_group"] = partner_age_group

        entries.append(entry)
        partners_data.append({
            "partner_name": partner_name,
            "partner_role": role_label,
            "partner_context": partner_context,
            "partner_age_group": partner_age_group,
            "count": count,
            "is_affair": is_this_affair
        })

    return {
        "entry": "\n".join(entries),
        "entries": entries,
        "events": structured_events,
        "partner_count": partner_count,
        "partner_name": partners_data[0]["partner_name"] if partners_data else "",
        "partner_role": partners_data[0]["partner_role"] if partners_data else "",
        "act_type": i_state,
        "count": partners_data[0]["count"] if partners_data else 1,
        "partners": partners_data
    }


def persist_generated_past_history(
    session_id: int,
    character_id: str,
    history_dict: Optional[Dict[str, Any]],
    character_gender: str = "",
    conn: Optional[Any] = None,
    character_name: str = "",
) -> int:
    """
    Inserts all events from a generated past history dict into intimate_events table
    and synchronizes romantic ex_partner entries into social_ties when present.
    Guarantees no duplicate past events are created if they already exist for (session_id, character_id).
    """
    if not history_dict or not session_id or not character_id:
        return 0
    from .ledger import record_intimate_event, get_intimate_events
    existing = get_intimate_events(session_id, character_id, origin="past_history", conn=conn)
    if existing:
        return 0

    events = history_dict.get("events") or []
    inserted = 0
    ex_to_sync: list[tuple[str, str]] = []
    seen_ex_lows: set[str] = set()
    for ev in events:
        p_nm = ev.get("partner_name", "Past Partner")
        p_rl = ev.get("partner_role", "Former Classmate")
        n_sum = ev.get("narrative_summary", "")
        is_sec = bool(ev.get("is_secret_affair", False))
        record_intimate_event(
            session_id=session_id,
            character_id=character_id,
            partner_name=p_nm,
            act_type=ev.get("act_type", "intercourse"),
            direction=ev.get("direction", "mutual"),
            partner_id=None,
            partner_role=p_rl,
            turn_number=0,
            event_origin="past_history",
            is_physical=bool(ev.get("is_physical", True)),
            count=ev.get("count", 1),
            climax_count=0,
            is_secret_affair=is_sec,
            narrative_summary=n_sum,
            character_gender=character_gender,
            partner_gender=ev.get("partner_gender", ""),
            is_reciprocal=False,
            conn=conn
        )
        inserted += 1
        if p_nm and p_nm.lower().strip() not in seen_ex_lows and extract_partner_context(p_rl, n_sum, is_sec) == "ex_partner":
            seen_ex_lows.add(p_nm.lower().strip())
            ex_to_sync.append((p_nm.strip(), strip_partner_context_from_role(p_rl)))

    if ex_to_sync:
        try:
            import time as _time_ex
            from mechanics.social.relationships.relationship_graph import (
                TIETYPE_DATING,
                canonical_pair,
                canonical_person_key,
                get_current_partner,
                get_or_create_person,
            )
            import db as _db_ex
            _use_conn = conn
            with (_db_ex.get_conn() if _use_conn is None else __import__("contextlib").nullcontext(_use_conn)) as _c_ex:
                _tbl = _c_ex.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='social_ties'"
                ).fetchone()
                if _tbl:
                    _c_key_ex = canonical_person_key(character_name or str(character_id))
                    _row_p = _c_ex.execute(
                        "SELECT person_key FROM social_persons WHERE session_id = ? AND (person_key = ? OR contact_npc_id = ?) LIMIT 1",
                        (session_id, _c_key_ex, str(character_id)),
                    ).fetchone()
                    if _row_p:
                        _c_key_ex = _row_p["person_key"]
                    elif character_name:
                        get_or_create_person(
                            session_id,
                            character_name,
                            person_key=_c_key_ex,
                            gender=character_gender,
                            origin="contact",
                            contact_npc_id=str(character_id),
                            conn=_c_ex,
                        )
                    _cur_p_ex = get_current_partner(session_id, _c_key_ex, conn=_c_ex)
                    _now_ex = _time_ex.time()
                    for _enm, _erl in ex_to_sync:
                        if _enm.lower() in ("player", "you"):
                            continue
                        _ek = canonical_person_key(_enm)
                        if _cur_p_ex and _cur_p_ex.get("person_key") == _ek:
                            continue
                        get_or_create_person(
                            session_id,
                            _enm,
                            person_key=_ek,
                            role=_erl or "Former Lover",
                            origin="procedural",
                            conn=_c_ex,
                        )
                        _ea, _eb = canonical_pair(_c_key_ex, _ek, is_directed=False)
                        _exists_ex = _c_ex.execute(
                            """SELECT id FROM social_ties
                               WHERE session_id = ? AND person_a_key = ? AND person_b_key = ?
                                 AND tie_type = ? AND status = 'ended'""",
                            (session_id, _ea, _eb, TIETYPE_DATING),
                        ).fetchone()
                        if not _exists_ex:
                            _c_ex.execute(
                                """INSERT INTO social_ties
                                   (session_id, person_a_key, person_b_key, tie_type, is_directed, status,
                                    closeness, visibility, origin, started_turn, ended_turn, end_reason,
                                    metadata_json, created_at, updated_at)
                                   VALUES (?, ?, ?, ?, 0, 'ended', 50, 'public', 'procedural', 0, 0, 'past_relationship', '{}', ?, ?)""",
                                (session_id, _ea, _eb, TIETYPE_DATING, _now_ex, _now_ex),
                            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    return inserted

