"""Explicit 33-trait, 7-dynamic, 7-demeanor, and 4-openness soft weight tables for unified intimate preferences."""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

from .catalog import PreferenceSpec

PREFERENCE_TAGS: Tuple[str, ...] = (
    "tender",
    "sensory",
    "vocal",
    "dominant",
    "submissive",
    "playful",
    "intense",
    "oral",
    "penetrative",
    "manual",
    "anal",
    "kink_soft",
    "kink_moderate",
    "kink_intense",
    "exhibition",
    "devoted",
    "pace_slow",
    "pace_fast",
    "aftercare",
    "dignity",
    "discretion",
    "hygiene",
    "emotional",
    "stamina",
)

# All 33 canonical traits (1:1 parity with TRAIT_OPENNESS_WEIGHTS in mechanics/intimacy/logic.py)
TRAIT_PREF_TAG_WEIGHTS: Dict[str, Dict[str, float]] = {
    "diligent":      {"devoted": 0.6, "aftercare": 0.5, "hygiene": 0.6, "dignity": 0.5, "pace_slow": 0.4},
    "guarded":       {"discretion": 0.9, "dignity": 0.6, "pace_slow": 0.6, "emotional": 0.5, "exhibition": -0.4},
    "playful":       {"playful": 1.1, "kink_moderate": 0.4, "oral": 0.3, "sensory": 0.4, "pace_fast": 0.3},
    "proud":         {"dominant": 0.9, "dignity": 1.0, "kink_intense": 0.3, "submissive": -0.2},
    "gentle":        {"tender": 1.1, "emotional": 0.8, "aftercare": 0.9, "pace_slow": 0.8, "intense": -0.3},
    "blunt":         {"vocal": 0.7, "dominant": 0.5, "intense": 0.5, "pace_fast": 0.4, "stamina": 0.4},
    "ambitious":     {"dominant": 0.8, "stamina": 0.7, "intense": 0.5, "kink_intense": 0.3},
    "delinquent":    {"intense": 0.9, "pace_fast": 0.7, "exhibition": 0.6, "kink_intense": 0.5, "playful": 0.4},
    "scholarly":     {"sensory": 0.6, "pace_slow": 0.5, "discretion": 0.6, "dignity": 0.5, "kink_soft": 0.3},
    "warm":          {"tender": 0.9, "emotional": 0.9, "aftercare": 0.8, "devoted": 0.7, "oral": 0.3},
    "cynical":       {"playful": 0.5, "dominant": 0.5, "dignity": 0.6, "discretion": 0.5, "emotional": 0.2},
    "competitive":   {"dominant": 0.7, "stamina": 0.9, "pace_fast": 0.7, "intense": 0.6},
    "stoic":         {"dignity": 0.8, "discretion": 0.7, "pace_slow": 0.4, "sensory": 0.4, "vocal": -0.2},
    "perfectionist": {"hygiene": 0.9, "dignity": 0.7, "devoted": 0.5, "pace_slow": 0.4, "oral": 0.3},
    "flirtatious":   {"playful": 1.0, "vocal": 0.7, "exhibition": 0.7, "kink_moderate": 0.6, "oral": 0.4},
    "mischievous":   {"playful": 1.1, "exhibition": 0.5, "kink_moderate": 0.5, "sensory": 0.4, "anal": 0.2},
    "hesitant":      {"submissive": 0.8, "tender": 0.8, "pace_slow": 0.8, "emotional": 0.6, "discretion": 0.7},
    "idealistic":    {"emotional": 1.0, "tender": 0.8, "aftercare": 0.8, "kink_soft": 0.6, "dignity": 0.5},
    "eccentric":     {"kink_moderate": 0.7, "sensory": 0.7, "playful": 0.6, "exhibition": 0.5, "anal": 0.3},
    "devoted":       {"devoted": 1.1, "aftercare": 0.9, "emotional": 0.9, "oral": 0.6, "manual": 0.5},
    "earnest":       {"emotional": 0.9, "tender": 0.7, "devoted": 0.6, "hygiene": 0.4, "dignity": 0.5},
    "anxious":       {"submissive": 0.6, "aftercare": 0.9, "tender": 0.8, "discretion": 0.7, "kink_soft": 0.5},
    "appreciative":  {"vocal": 0.7, "kink_soft": 0.6, "tender": 0.6, "sensory": 0.6, "aftercare": 0.5},
    "methodical":    {"pace_slow": 0.7, "manual": 0.6, "hygiene": 0.7, "devoted": 0.5, "sensory": 0.5},
    "commanding":    {"dominant": 1.1, "dignity": 0.7, "vocal": 0.6, "kink_intense": 0.4, "stamina": 0.5},
    "perceptive":    {"sensory": 0.8, "manual": 0.5, "oral": 0.4, "emotional": 0.5, "playful": 0.4},
    "protective":    {"dominant": 0.5, "devoted": 0.8, "aftercare": 0.9, "tender": 0.7, "emotional": 0.6},
    "honorable":     {"dignity": 1.0, "emotional": 0.6, "aftercare": 0.6, "discretion": 0.5, "devoted": 0.5},
    "strategic":     {"dominant": 0.7, "pace_slow": 0.4, "sensory": 0.5, "discretion": 0.5, "kink_moderate": 0.4},
    "diplomatic":    {"emotional": 0.6, "tender": 0.6, "devoted": 0.5, "manual": 0.4, "dignity": 0.5},
    "outgoing":      {"playful": 0.7, "vocal": 0.7, "exhibition": 0.6, "stamina": 0.5, "pace_fast": 0.4},
    "reserved":      {"discretion": 1.0, "pace_slow": 0.7, "tender": 0.7, "emotional": 0.6, "exhibition": -0.4},
    "easygoing":     {"playful": 0.6, "tender": 0.5, "sensory": 0.5, "penetrative": 0.4, "oral": 0.4},
}

DYNAMIC_PREF_TAG_WEIGHTS: Dict[str, Dict[str, float]] = {
    "commanding":   {"dominant": 1.3, "vocal": 0.6, "intense": 0.6, "kink_intense": 0.5, "pace_fast": 0.4},
    "provocateur":  {"playful": 1.2, "exhibition": 0.7, "kink_moderate": 0.6, "oral": 0.4, "intense": 0.4},
    "surrendering": {"submissive": 1.3, "tender": 0.6, "sensory": 0.6, "kink_soft": 0.5, "kink_moderate": 0.4},
    "voracious":    {"stamina": 1.3, "intense": 1.0, "pace_fast": 0.9, "penetrative": 0.6, "oral": 0.5, "anal": 0.4},
    "unhurried":    {"pace_slow": 1.3, "tender": 1.0, "emotional": 0.8, "aftercare": 0.9, "sensory": 0.6},
    "devoted":      {"devoted": 1.3, "oral": 0.8, "manual": 0.7, "aftercare": 0.8, "kink_soft": 0.6},
    "reciprocal":   {"emotional": 0.7, "manual": 0.5, "oral": 0.5, "penetrative": 0.5, "sensory": 0.5},
}

DEMEANOR_PREF_TAG_WEIGHTS: Dict[str, Dict[str, float]] = {
    "witty":    {"playful": 1.0, "vocal": 0.5, "sensory": 0.4},
    "tender":   {"tender": 1.0, "emotional": 0.9, "aftercare": 0.8, "pace_slow": 0.5},
    "composed": {"dignity": 0.9, "discretion": 0.7, "pace_slow": 0.5, "hygiene": 0.5},
    "ardent":   {"vocal": 0.9, "intense": 0.9, "pace_fast": 0.7, "stamina": 0.6},
    "candid":   {"dominant": 0.5, "vocal": 0.6, "stamina": 0.5, "penetrative": 0.4},
    "bashful":  {"submissive": 0.7, "tender": 0.7, "discretion": 0.7, "kink_soft": 0.5},
    "sultry":   {"sensory": 0.9, "exhibition": 0.6, "kink_moderate": 0.5, "oral": 0.5},
}

OPENNESS_PREF_TAG_WEIGHTS: Dict[str, Dict[str, float]] = {
    "prude":     {"tender": 0.8, "emotional": 0.8, "discretion": 0.9, "hygiene": 0.6, "pace_slow": 0.7, "kink_soft": 0.5, "anal": -0.6},
    "moderate":  {"emotional": 0.4, "sensory": 0.4, "hygiene": 0.4, "kink_soft": 0.3, "kink_moderate": 0.3},
    "bold":      {"playful": 0.5, "intense": 0.5, "exhibition": 0.5, "kink_moderate": 0.6, "kink_intense": 0.4, "oral": 0.4},
    "shameless": {"intense": 0.8, "exhibition": 0.9, "kink_intense": 0.8, "stamina": 0.7, "anal": 0.5, "oral": 0.5},
}

RACE_PREF_ID_BONUSES: Dict[str, Tuple[str, ...]] = {
    "fox":     ("kink_petplay", "hair_stroking", "gentle_nibbling"),
    "cat":     ("kink_petplay", "light_nails", "neck_kisses"),
    "wolf":    ("kink_petplay", "kink_biting_marking", "warm_embraces"),
    "beast":   ("kink_petplay", "partner_scent", "warm_embraces"),
    "neko":    ("kink_petplay", "hair_stroking", "ear_whispering"),
    "kitsune": ("kink_petplay", "prolonged_teasing", "kink_lingerie"),
    "rabbit":  ("kink_petplay", "multiple_rounds", "ear_whispering"),
    "bunny":   ("kink_petplay", "multiple_rounds", "ear_whispering"),
    "anthro":  ("kink_petplay", "partner_scent"),
    "succub":  ("kink_dirty_talk", "multiple_rounds", "swallowing", "kink_latex_leather"),
    "incub":   ("kink_dirty_talk", "multiple_rounds", "standing_wall", "kink_latex_leather"),
    "dragon":  ("kink_biting_marking", "taking_charge", "firm_rough_play"),
    "demon":   ("kink_biting_marking", "kink_collaring", "kink_impact_spanking"),
    "elf":     ("slow_sensual", "kink_massage_oil", "collarbone_kisses"),
}


GENDER_PREF_TAG_WEIGHTS: Dict[str, Dict[str, float]] = {
    "female": {
        "emotional": 0.35,
        "sensory": 0.35,
        "aftercare": 0.35,
        "tender": 0.30,
        "pace_slow": 0.25,
    },
    "male": {
        "stamina": 0.35,
        "penetrative": 0.35,
        "pace_fast": 0.30,
        "oral": 0.25,
        "manual": 0.25,
    },
    "neutral": {},
}

GENDER_PREF_ID_BONUSES: Dict[str, Tuple[str, ...]] = {
    "female": (
        "neck_kisses",
        "collarbone_kisses",
        "cowgirl_riding",
        "missionary",
        "seated_lap",
        "receiving_oral",
        "kink_lingerie",
        "kink_praise",
        "tender_aftercare",
    ),
    "male": (
        "from_behind",
        "standing_wall",
        "giving_oral",
        "chest_breast_play",
        "multiple_rounds",
        "internal_finish",
        "body_finish",
        "taking_charge",
    ),
    "neutral": (),
}

_KINK_TIER_OPENNESS_MULT: Dict[str, Dict[str, float]] = {
    "prude":     {"soft": 1.65, "moderate": 0.42, "intense": 0.14},
    "moderate":  {"soft": 1.20, "moderate": 1.10, "intense": 0.35},
    "bold":      {"soft": 0.75, "moderate": 1.25, "intense": 1.15},
    "shameless": {"soft": 0.45, "moderate": 1.10, "intense": 1.65},
}


def _norm_gender_bucket(gender: str) -> str:
    from mechanics.characters.persona.core import is_female_gender, is_male_gender

    g = str(gender or "").strip()
    if not g:
        return "neutral"
    if is_female_gender(g):
        return "female"
    if is_male_gender(g):
        return "male"
    return "neutral"


def compute_preference_tag_weights(
    traits: Optional[Iterable[str]] = None,
    demeanor: str = "",
    dynamic: str = "",
    openness: str = "moderate",
    gender: str = "",
) -> Dict[str, float]:
    """Combine 33-trait, demeanor, dynamic, openness, and soft gender weights into one semantic tag map."""
    weights: Dict[str, float] = {tag: 0.0 for tag in PREFERENCE_TAGS}

    for raw_t in (traits or ()):
        tid = str(raw_t or "").strip().lower()
        row = TRAIT_PREF_TAG_WEIGHTS.get(tid)
        if row:
            for tag, w in row.items():
                weights[tag] = weights.get(tag, 0.0) + w

    dem_key = str(demeanor or "").strip().lower().split("—", 1)[0].split("(", 1)[0].strip()
    if dem_key in DEMEANOR_PREF_TAG_WEIGHTS:
        for tag, w in DEMEANOR_PREF_TAG_WEIGHTS[dem_key].items():
            weights[tag] = weights.get(tag, 0.0) + w

    dyn_key = str(dynamic or "").strip().lower().split("—", 1)[0].split("(", 1)[0].strip()
    if dyn_key in DYNAMIC_PREF_TAG_WEIGHTS:
        for tag, w in DYNAMIC_PREF_TAG_WEIGHTS[dyn_key].items():
            weights[tag] = weights.get(tag, 0.0) + w

    op_key = str(openness or "moderate").strip().lower()
    if op_key in OPENNESS_PREF_TAG_WEIGHTS:
        for tag, w in OPENNESS_PREF_TAG_WEIGHTS[op_key].items():
            weights[tag] = weights.get(tag, 0.0) + w

    g_bucket = _norm_gender_bucket(gender)
    for tag, w in GENDER_PREF_TAG_WEIGHTS.get(g_bucket, {}).items():
        weights[tag] = weights.get(tag, 0.0) + w

    return weights


def score_preference_candidates(
    candidates: Iterable[PreferenceSpec],
    tag_weights: Dict[str, float],
    *,
    race: str = "",
    gender: str = "",
    openness: str = "moderate",
    is_virgin: Optional[bool] = None,
    for_polarity: str = "like",
    max_top_prob: float = 0.35,
    min_bucket: float = 0.012,
) -> Dict[str, float]:
    """Score candidate specs into normalized probabilities with soft axis/gender skews and a Gap-Moe floor.

    - Soft openness/experience multipliers bias distributions without hard-gating personality profiles.
    - For 'like' / 'kink' / 'hard_limit' dealbreakers, positive tag alignment boosts score.
    - For soft 'dislike', negative tag alignment (anti-affinity) boosts score.
    """
    cand_list: List[PreferenceSpec] = list(candidates)
    if not cand_list:
        return {}

    race_l = str(race or "").strip().lower()
    race_bonus_ids: set[str] = set()
    if race_l and for_polarity in ("like", "kink"):
        for r_tok, pids in RACE_PREF_ID_BONUSES.items():
            if r_tok in race_l:
                race_bonus_ids.update(pids)

    g_bucket = _norm_gender_bucket(gender)
    gender_bonus_ids = set(GENDER_PREF_ID_BONUSES.get(g_bucket, ())) if for_polarity in ("like", "kink") else set()
    op_key = str(openness or "moderate").strip().lower()
    if op_key not in _KINK_TIER_OPENNESS_MULT:
        op_key = "moderate"

    raw_scores: Dict[str, float] = {}
    for sp in cand_list:
        tag_sum = sum(float(tag_weights.get(tag, 0.0)) for tag in sp.affinity_tags)
        if for_polarity == "dislike":
            if sp.domain == "dealbreakers":
                score = 1.0 + (0.85 * tag_sum)
                if op_key == "prude" and (sp.min_openness == "moderate" or sp.prude_virgin_excluded):
                    score *= 1.35
                elif op_key == "shameless" and "discretion" in sp.affinity_tags:
                    score *= 0.65
            else:
                # Prefer disliking items misaligned with the character's trait profile
                score = 1.0 - (0.65 * tag_sum)
                if op_key == "prude" and (sp.min_openness == "moderate" or sp.prude_virgin_excluded):
                    score *= 1.35
        else:
            score = 1.0 + (0.85 * tag_sum)
            if sp.id in race_bonus_ids:
                score += 1.5
            if sp.id in gender_bonus_ids:
                score += 0.40
            if for_polarity == "kink":
                tier_mult = _KINK_TIER_OPENNESS_MULT[op_key].get(sp.kink_tier or "moderate", 1.0)
                score *= tier_mult
            elif for_polarity == "like":
                if op_key == "prude":
                    if is_virgin and sp.prude_virgin_excluded:
                        score *= 0.22
                    elif sp.min_openness == "moderate":
                        score *= 0.38
                elif op_key == "moderate" and sp.min_openness == "bold":
                    score *= 0.55
                elif op_key == "bold" and sp.min_openness == "moderate":
                    score *= 1.20
                elif op_key == "shameless" and sp.min_openness == "moderate":
                    score *= 1.35
            elif for_polarity == "hard_limit":
                if op_key == "prude" and (sp.min_openness == "moderate" or sp.prude_virgin_excluded):
                    score *= 1.35
                elif op_key == "shameless" and sp.domain == "dealbreakers" and "discretion" in sp.affinity_tags:
                    score *= 0.65
        raw_scores[sp.id] = max(0.08, score)

    total = sum(raw_scores.values())
    if total <= 0.0:
        u = 1.0 / len(cand_list)
        return {sp.id: u for sp in cand_list}

    probs = {pid: max(min_bucket, val / total) for pid, val in raw_scores.items()}
    norm = sum(probs.values())
    probs = {pid: val / norm for pid, val in probs.items()}

    # Apply Gap-Moe top-probability cap so no single item monopolizes the cast
    if len(probs) >= 4 and max_top_prob < 1.0:
        for _ in range(3):
            over = [pid for pid, p in probs.items() if p > max_top_prob]
            if not over:
                break
            under = [pid for pid in probs if pid not in over]
            if not under:
                break
            excess = sum(probs[pid] - max_top_prob for pid in over)
            for pid in over:
                probs[pid] = max_top_prob
            under_sum = sum(probs[pid] for pid in under)
            if under_sum > 0.0:
                for pid in under:
                    probs[pid] += excess * (probs[pid] / under_sum)
            else:
                share = excess / len(under)
                for pid in under:
                    probs[pid] += share
        norm2 = sum(probs.values())
        probs = {pid: val / norm2 for pid, val in probs.items()}

    return probs
