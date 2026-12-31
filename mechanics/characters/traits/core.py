from __future__ import annotations
"""
Trait evaluation algorithms, DC modifiers, behavioral prompt formatting, and NPC assignment.
"""
import hashlib
import random
import re
from typing import Dict, Any, Iterable, List, Optional, Tuple, Set

from .data import (
    TRAIT_REGISTRY,
    SOCIAL_TEMPERAMENT_TRAITS,
    DRIVE_QUIRK_TRAITS,
    DEPRIORITIZED_ROLL_TRAITS,
    GROUNDED_FOOD_LIKES,
    GROUNDED_FOOD_DISLIKES,
    GROUNDED_DRINK_LIKES,
    GROUNDED_DRINK_DISLIKES,
    GROUNDED_GIFT_LIKES,
    GROUNDED_GIFT_DISLIKES,
    SOCIAL_STANCES_LIKES,
    SOCIAL_STANCES_DISLIKES,
)

def get_social_stance_badge(stance_text: str, is_dislike: bool = False) -> str:
    """Returns the custom, tailored badge for any behavioral stance."""
    s_low = str(stance_text or "").lower()

    if not is_dislike:
        # 1. Exact label match first
        for s_data in SOCIAL_STANCES_LIKES.values():
            if s_data["label"].lower() in s_low or s_low in s_data["label"].lower() or s_data["id"] == s_low:
                return s_data["badge"]
        # 2. Word-boundary trigger match
        for s_data in SOCIAL_STANCES_LIKES.values():
            if any(re.search(r'\b' + re.escape(tr) + r'\b', s_low) for tr in s_data["triggers"]):
                return s_data["badge"]
        return "+2 Affinity on matching dialogue actions"
    else:
        # 1. Exact label match first
        for s_data in SOCIAL_STANCES_DISLIKES.values():
            if s_data["label"].lower() in s_low or s_low in s_data["label"].lower() or s_data["id"] == s_low:
                return s_data["badge"]
        # 2. Word-boundary trigger match
        for s_data in SOCIAL_STANCES_DISLIKES.values():
            if any(re.search(r'\b' + re.escape(tr) + r'\b', s_low) for tr in s_data["triggers"]):
                return s_data["badge"]
        return "-3 Penalty on opposing or dismissive dialogue"


def is_gift_item(text: str) -> bool:
    """Checks if a preference string represents a tangible physical gift item (food, drink, craft, shop item)
    rather than an abstract behavioral preference (e.g. Attention, Validation, Control, Honesty)."""
    if not text or not isinstance(text, str):
        return False
    t_clean = re.sub(r'^(likes|dislikes|prefers|loves|enjoys|hates|fears)\s+', '', text.strip(), flags=re.IGNORECASE).strip()
    t_low = t_clean.lower()

    # 1. Exact match against known grounded foods, drinks & gifts
    known_physical_items = {
        item.lower().replace("dislikes ", "").replace("likes ", "").strip()
        for item in (GROUNDED_FOOD_LIKES + GROUNDED_DRINK_LIKES + GROUNDED_GIFT_LIKES + GROUNDED_FOOD_DISLIKES + GROUNDED_DRINK_DISLIKES + GROUNDED_GIFT_DISLIKES)
    }
    if t_low in known_physical_items:
        return True

    # 2. Abstract behavioral keywords that must NEVER be classified as gifts
    abstract_keywords = {
        "attention", "control", "independence", "logistics", "validation", "feedback",
        "precision", "work", "execution", "behavior", "dishonesty", "honesty", "soldering",
        "interruptions", "focusing", "slacking", "praise", "teasing", "listening", "planning",
        "curiosity", "surprises", "composure", "wit", "punctuality", "quiet", "training",
        "loyalty", "notes", "order", "discipline", "etiquette", "commanded", "flattery",
        "underestimated", "prying", "inquisitiveness", "carelessness", "arrogance", "bragging",
        "commitments", "drama", "sloppiness", "excuses", "files", "yelling", "chaos",
        "unpreparedness", "tactics", "bullies", "power outages", "being", "slacking off"
    }
    if any(ak in t_low for ak in abstract_keywords):
        return False

    # 3. Tangible physical item keywords
    physical_item_keywords = {
        "coffee", "latte", "tea", "boba", "cider", "ale", "wine", "beer", "mead", "soda", "ramune",
        "smoothie", "espresso", "juice", "cordial", "fizz",
        "cake", "tart", "roll", "melon pan", "pan", "bento",
        "sandwich", "drink", "parfait", "chocolate", "pastry", "pastries", "pie",
        "cookie", "cookies", "snack", "snacks", "food", "dessert", "desserts", "candy",
        "pen", "stationery", "keychain", "plush", "pendant", "amulet", "music box", "candle",
        "record", "sketchbook", "novelty", "novelties", "perfume", "accessories", "accessory",
        "knick-knacks", "plushie", "badge", "figurine", "scarf", "ribbon", "box", "set",
        "blouse", "shirt", "sweater", "cardigan", "jacket", "coat", "dress", "skirt", "slacks",
        "lingerie", "corset", "bracelet", "necklace", "locket", "ring", "watch", "hairpin", "earrings", "choker"
    }
    return any(pk in t_low for pk in physical_item_keywords)


# -----------------------------------------------------------------------------
# CORE REGISTRY FUNCTIONS
# -----------------------------------------------------------------------------

def get_trait(trait_name: str) -> Optional[Dict[str, Any]]:
    """Retrieves trait definition by ID or label, supporting aliases."""
    if not trait_name or not isinstance(trait_name, str):
        return None
    key = trait_name.strip().lower()
    if key in TRAIT_REGISTRY:
        return TRAIT_REGISTRY[key]
    # Check labels
    for t in TRAIT_REGISTRY.values():
        if t["label"].lower() == key:
            return t
    return None


def normalize_traits(raw_traits: list) -> List[str]:
    """Normalizes an incoming list of trait strings to canonical capitalized labels, pruning any mutually incompatible traits."""
    if not isinstance(raw_traits, list):
        return ["Diligent", "Warm"]
    out = []
    forbidden: Set[str] = set()
    for item in raw_traits:
        if not isinstance(item, str) or not item.strip():
            continue
        item_clean = item.strip()
        t_def = get_trait(item_clean)
        if t_def and t_def["id"] not in forbidden:
            out.append(t_def["label"])
            forbidden.add(t_def["id"])
            forbidden.update(t_def.get("incompatible_with", set()))
        elif not t_def and len(item_clean.split()) <= 4:
            cap = item_clean.title()
            if cap not in out:
                out.append(cap)
    if not out:
        return ["Diligent", "Warm"]
    return out[:3]


def _pick_weighted_trait(
    rng: random.Random,
    pool: Tuple[str, ...] | List[str],
    *,
    forbidden: Set[str],
    priority_set: Set[str],
    deprioritized: frozenset[str] = DEPRIORITIZED_ROLL_TRAITS,
) -> Optional[str]:
    """Deterministically picks one compatible trait from pool using role-priority and deprioritization weights."""
    candidates: List[str] = []
    weights: List[float] = []
    for tid in pool:
        if tid in forbidden or tid not in TRAIT_REGISTRY:
            continue
        w = 1.0
        if tid in priority_set:
            w *= 3.0
        if tid in deprioritized:
            w *= 0.25
        candidates.append(tid)
        weights.append(w)
    if not candidates:
        return None
    return rng.choices(candidates, weights=weights, k=1)[0]


def assign_npc_traits(seed_str: str, count: int = 3, role: str = "", race: str = "") -> List[str]:
    """
    Deterministically assigns 1 Social Temperament trait + (count - 1) compatible Drive/Quirk traits
    based on NPC seed, role, and race. Strictly prunes incompatible traits to guarantee zero
    contradictory combinations and down-weights legacy overlapping traits.
    """
    combined = (str(seed_str or "") + "_" + str(role or "") + "_" + str(race or "")).lower()
    hash_val = int(hashlib.md5(combined.encode("utf-8")).hexdigest(), 16) if combined else 42
    rng = random.Random(hash_val)
    target_count = max(1, min(count, 3))

    priority_traits: List[str] = []
    role_low = str(role or "").lower()
    if any(k in role_low for k in ["council", "president", "secretary", "captain", "lead", "officer"]):
        priority_traits.extend(["diligent", "proud", "ambitious", "perfectionist", "commanding", "diplomatic"])
    elif any(k in role_low for k in ["esport", "gamer", "gaming", "arcade", "streamer"]):
        priority_traits.extend(["competitive", "eccentric", "playful", "diligent", "outgoing"])
    elif any(k in role_low for k in ["athlete", "sports", "track", "gym", "swim"]):
        priority_traits.extend(["competitive", "outgoing", "warm", "diligent"])
    elif any(k in role_low for k in ["tech", "science", "robot", "engineer", "tinker", "inventor"]):
        priority_traits.extend(["scholarly", "diligent", "eccentric", "perfectionist", "reserved"])
    elif any(k in role_low for k in ["delinquent", "rebel", "gang", "street"]):
        priority_traits.extend(["delinquent", "blunt", "proud", "mischievous"])
    elif any(k in role_low for k in ["artist", "music", "idol", "drama", "actor"]):
        priority_traits.extend(["flirtatious", "playful", "eccentric", "warm", "outgoing"])
    elif any(k in role_low for k in ["librarian", "archivist", "scholar", "research"]):
        priority_traits.extend(["reserved", "scholarly", "diligent", "perceptive"])
    elif any(k in role_low for k in ["merchant", "shop", "vendor", "bartender", "innkeep"]):
        priority_traits.extend(["outgoing", "easygoing", "diplomatic", "ambitious", "perceptive"])

    priority_set = {pt for pt in priority_traits if pt in TRAIT_REGISTRY}
    chosen: List[str] = []
    forbidden: Set[str] = set()

    def _forbid_trait(tid: str) -> None:
        forbidden.add(tid)
        forbidden.update(TRAIT_REGISTRY[tid].get("incompatible_with", set()))
        for other_id, other_data in TRAIT_REGISTRY.items():
            if tid in other_data.get("incompatible_with", set()):
                forbidden.add(other_id)

    # Slot 1: guaranteed Social Temperament anchor
    temp_id = _pick_weighted_trait(
        rng,
        SOCIAL_TEMPERAMENT_TRAITS,
        forbidden=forbidden,
        priority_set=priority_set,
    )
    if temp_id is not None:
        chosen.append(TRAIT_REGISTRY[temp_id]["label"])
        _forbid_trait(temp_id)

    # Remaining slots: compatible Drive/Quirk traits (deprioritized traits at 0.25 weight)
    while len(chosen) < target_count:
        next_id = _pick_weighted_trait(
            rng,
            DRIVE_QUIRK_TRAITS,
            forbidden=forbidden,
            priority_set=priority_set,
        )
        if next_id is None:
            next_id = _pick_weighted_trait(
                rng,
                list(TRAIT_REGISTRY.keys()),
                forbidden=forbidden,
                priority_set=priority_set,
            )
        if next_id is None:
            break
        chosen.append(TRAIT_REGISTRY[next_id]["label"])
        _forbid_trait(next_id)

    return chosen


_RACE_FAMILY_STOUT_STRONG: frozenset[str] = frozenset({
    "dwarf", "orc", "oni", "troll", "ogre", "giant", "minotaur",
    "bear", "wolf", "lupine", "tiger", "lion", "dragon", "draconic",
    "drake", "lizard", "reptile", "saurian",
})
_RACE_FAMILY_ELVEN_CELESTIAL: frozenset[str] = frozenset({
    "elf", "elven", "high_elf", "dark_elf", "drow",
    "bunian", "orang_bunian", "angel", "celestial", "sylph",
})
_RACE_FAMILY_FELINE_VULPINE: frozenset[str] = frozenset({
    "cat", "neko", "feline", "fox", "kitsune", "vulpine", "fennec",
})
_RACE_FAMILY_SMALL_FOLK: frozenset[str] = frozenset({
    "rabbit", "bunny", "mouse", "rat", "hamster", "squirrel", "fairy", "pixie",
})
_RACE_FAMILY_AQUATIC_AVIAN: frozenset[str] = frozenset({
    "merfolk", "siren", "shark", "fish", "bird", "avian", "harpy", "tengu", "owl", "raven",
})

_PICKY_UP_TRAITS: frozenset[str] = frozenset({
    "blunt", "cynical", "guarded", "perfectionist", "stoic", "proud",
    "commanding", "methodical", "reserved",
})
_PICKY_DOWN_TRAITS: frozenset[str] = frozenset({
    "warm", "easygoing", "playful", "appreciative", "gentle", "outgoing",
    "earnest", "flirtatious", "devoted",
})

_FOOD_DISLIKE_CONFLICTS: Dict[str, Tuple[str, ...]] = {
    "Dislikes Overly Sweet Desserts": (
        "Matcha Melon Pan", "Strawberry Parfait", "Sweet Cinnamon Roll",
        "Triple-Layer Berry Celebration Cake", "Glazed Honey Apple Tart",
        "Iced Brown Sugar Boba Latte", "Golden Supreme Milk Tea",
        "Fizzy Marble Ramune Soda", "Honey Citrus Jasmine Green Tea",
    ),
    "Dislikes Bitter Coffee": (
        "Chilled Canned Black Coffee", "Vanilla Bean Nitro Cold Brew",
        "Iced Brown Sugar Boba Latte",
    ),
    "Dislikes Raw Seafood": ("Crispy Salted Fish Skewer",),
    "Dislikes Strong Alcohol": (
        "Aged Dwarven Fire Ale", "Vintage Elven Sun-Nectar Wine", "Tavern Mug of Spiced Cider",
    ),
    "Dislikes Sugary Sodas": ("Fizzy Marble Ramune Soda", "Neon Spark Energy Fizz"),
    "Dislikes Artificial Energy Drinks": ("Neon Spark Energy Fizz",),
    "Dislikes Greasy Street Food": (
        "Crispy Pork Cutlet Sandwich", "Special Tonkatsu Bento Box", "Crispy Salted Fish Skewer",
    ),
}

_STANCE_CONFLICTS: Dict[str, Tuple[str, ...]] = {
    "direct_candor": ("dishonesty_deceit",),
    "playful_wit": ("cynical_mockery", "public_embarrassment"),
    "playful_flirtation": ("over_familiarity", "public_embarrassment"),
    "emotional_empathy": ("bullying_cruelty", "manufactured_melodrama"),
    "boundary_respect": ("invasive_prying", "over_familiarity"),
    "courageous_defense": ("bullying_cruelty", "underhanded_tactics"),
    "unconditional_loyalty": ("dishonesty_deceit", "underhanded_tactics"),
    "rebellious_independence": ("micromanagement", "rigid_dogmatism"),
    "creative_eccentricity": ("rigid_dogmatism",),
    "diplomatic_grace": ("condescension", "public_embarrassment"),
    "athletic_rivalry": ("slacking_flakiness", "reckless_gambles"),
    "subtle_tact": ("invasive_prying", "over_familiarity"),
    "authentic_humility": ("arrogant_boasting", "entitled_ingratitude"),
    "sincere_gratitude": ("entitled_ingratitude", "sycophancy_flattery"),
}


def classify_race_preference_family(race: str) -> str:
    """Map a character race string into a coarse preference-bias family."""
    r_low = str(race or "").strip().lower().replace("-", "_")
    if not r_low:
        return "human_standard"
    if re.match(r"^(?:half[_\s]|hybrid[:_\s]|demi[_\s]|beastkin)", r_low) and "elf" not in r_low:
        return "human_standard"
    tokens = set(re.findall(r"[a-z]+", r_low.replace(":", " ").replace("_", " ")))
    if tokens & _RACE_FAMILY_ELVEN_CELESTIAL or "high_elf" in r_low or "dark_elf" in r_low or "orang_bunian" in r_low:
        return "elven_celestial"
    if tokens & _RACE_FAMILY_STOUT_STRONG:
        return "stout_strong"
    if tokens & _RACE_FAMILY_FELINE_VULPINE:
        return "feline_vulpine"
    if tokens & _RACE_FAMILY_SMALL_FOLK:
        return "small_folk"
    if tokens & _RACE_FAMILY_AQUATIC_AVIAN:
        return "aquatic_avian"
    return "human_standard"


def compute_trait_pickiness_bias(trait_ids: Iterable[str]) -> float:
    """Compute a bounded dislike-tendency offset (-0.18..+0.22) from canonical trait IDs or labels."""
    bias = 0.0
    for raw in trait_ids or ():
        t_def = get_trait(str(raw or ""))
        tid = t_def["id"] if t_def else str(raw or "").strip().lower().replace(" ", "_")
        if tid in _PICKY_UP_TRAITS:
            bias += 0.07
        elif tid in _PICKY_DOWN_TRAITS:
            bias -= 0.06
    return max(-0.18, min(0.22, bias))


def roll_asymmetric_like_dislike_counts(
    rng: random.Random,
    *,
    max_total: int = 2,
    picky_bias: float = 0.0,
    zero_dislikes: bool = False,
    min_likes: int = 0,
) -> Tuple[int, int]:
    """Roll asymmetric `(n_likes, n_dislikes)` totaling `1..max_total` without forcing symmetric `(1, 1)`."""
    cap = max(1, int(max_total))
    if cap == 1:
        total = 1
    elif cap == 2:
        total = 1 if rng.random() < 0.55 else 2
    else:
        total = rng.randint(1, cap)
    if zero_dislikes:
        return (total, 0)
    if total == 1:
        if min_likes >= 1:
            return (1, 0)
        p_like = max(0.35, min(0.88, 0.68 - picky_bias))
        return (1, 0) if rng.random() < p_like else (0, 1)
    if total == 2:
        w_20 = max(0.10, 0.38 - picky_bias)
        w_11 = 0.44
        w_02 = max(0.06, 0.18 + picky_bias)
        n_likes, n_dislikes = rng.choices([(2, 0), (1, 1), (0, 2)], weights=[w_20, w_11, w_02], k=1)[0]
        if min_likes >= 1 and n_likes < min_likes:
            n_likes = min(total, min_likes)
            n_dislikes = max(0, total - n_likes)
        return (n_likes, n_dislikes)
    p_like = max(0.35, min(0.88, 0.64 - picky_bias))
    n_likes = sum(1 for _ in range(total) if rng.random() < p_like)
    if min_likes >= 1 and n_likes < min_likes:
        n_likes = min(total, min_likes)
    return (n_likes, total - n_likes)


def _weighted_pick_unique_items(
    rng: random.Random,
    candidates: List[str],
    weights: Dict[str, float],
    count: int,
    *,
    blocked: Optional[Set[str]] = None,
) -> List[str]:
    if count <= 0:
        return []
    excl = set(blocked or ())
    pool = [c for c in candidates if c not in excl]
    chosen: List[str] = []
    while pool and len(chosen) < count:
        w_list = [max(0.05, float(weights.get(cid, 1.0))) for cid in pool]
        picked = rng.choices(pool, weights=w_list, k=1)[0]
        chosen.append(picked)
        pool.remove(picked)
    return chosen


def _normalize_gender_bucket(gender: str) -> str:
    g_low = str(gender or "").strip().lower()
    if not g_low:
        return "neutral"
    tokens = set(re.findall(r"[a-z]+", g_low))
    male_t = {"male", "man", "boy", "lord", "he", "him", "his", "m", "masculine", "guy", "sir", "mr"}
    fem_t = {"female", "woman", "girl", "lady", "she", "her", "hers", "f", "fem", "feminine", "ms", "mrs", "miss"}
    is_m = bool(tokens & male_t) and not bool(tokens & fem_t)
    is_f = bool(tokens & fem_t) and not bool(tokens & male_t)
    if is_f:
        return "female"
    if is_m:
        return "male"
    return "neutral"


def assign_npc_preferences(
    seed_str: str,
    traits: List[str] = None,
    role: str = "",
    race: str = "",
    gender: str = "",
) -> Tuple[List[str], List[str]]:
    """Deterministically assign asymmetric 1-2 preferences per category (food/drink, gift, social stance).

    Influenced by regular traits, gender, and race family, with conflict guards and a guaranteed
    liked physical food/drink/gift item so merchant gifting always has at least one valid target.
    """
    trait_list = [str(t) for t in (traits or []) if str(t).strip()]
    trait_ids: Set[str] = set()
    for t_label in trait_list:
        t_def = get_trait(t_label)
        trait_ids.add(t_def["id"] if t_def else t_label.strip().lower().replace(" ", "_"))
    race_fam = classify_race_preference_family(race)
    g_bucket = _normalize_gender_bucket(gender)
    picky_bias = compute_trait_pickiness_bias(trait_ids)

    combined = f"pref_v2|{seed_str or ''}|{role or ''}|{race or ''}|{g_bucket}|{' '.join(sorted(trait_ids))}".lower()
    hash_val = int(hashlib.md5(combined.encode("utf-8", errors="ignore")).hexdigest()[:16], 16)
    rng = random.Random(hash_val)

    # 1. Food & Drink (1-2 total across like + dislike)
    food_likes_pool = list(GROUNDED_FOOD_LIKES) + list(GROUNDED_DRINK_LIKES)
    food_dis_pool = list(GROUNDED_FOOD_DISLIKES) + list(GROUNDED_DRINK_DISLIKES)
    fl_w: Dict[str, float] = {item: 1.0 for item in food_likes_pool}
    fd_w: Dict[str, float] = {item: 1.0 for item in food_dis_pool}

    if race_fam == "stout_strong":
        for k in ("Roast Boar Stew with Dumplings", "Grand Dragonfire Banquet Platter", "Special Tonkatsu Bento Box", "Aged Dwarven Fire Ale", "Tavern Mug of Spiced Cider"):
            if k in fl_w:
                fl_w[k] += 2.2
        fd_w["Dislikes Bland Energy Bars"] += 1.5
        fd_w["Dislikes Lukewarm Drinks"] += 1.2
    elif race_fam == "feline_vulpine":
        for k in ("Crispy Salted Fish Skewer", "Matcha Melon Pan", "Strawberry Parfait", "Iced Brown Sugar Boba Latte", "Honey Citrus Jasmine Green Tea"):
            if k in fl_w:
                fl_w[k] += 2.2
        fd_w["Dislikes Spicy Food"] += 1.4
        fd_w["Dislikes Bitter Coffee"] += 1.0
    elif race_fam == "elven_celestial":
        for k in ("Vintage Elven Sun-Nectar Wine", "Honey Citrus Jasmine Green Tea", "Glazed Honey Apple Tart", "Triple-Layer Berry Celebration Cake"):
            if k in fl_w:
                fl_w[k] += 2.2
        fd_w["Dislikes Greasy Street Food"] += 1.8
        fd_w["Dislikes Artificial Energy Drinks"] += 1.4
    elif race_fam == "small_folk":
        for k in ("Strawberry Parfait", "Sweet Cinnamon Roll", "Triple-Layer Berry Celebration Cake", "Fizzy Marble Ramune Soda", "Golden Supreme Milk Tea"):
            if k in fl_w:
                fl_w[k] += 2.1
        fd_w["Dislikes Spicy Food"] += 1.5
        fd_w["Dislikes Strong Alcohol"] += 1.6
    elif race_fam == "aquatic_avian":
        for k in ("Crispy Salted Fish Skewer", "Honey Citrus Jasmine Green Tea", "Fizzy Marble Ramune Soda", "Glazed Honey Apple Tart"):
            if k in fl_w:
                fl_w[k] += 2.0
        fd_w["Dislikes Bland Energy Bars"] += 1.2

    if trait_ids & {"diligent", "methodical", "scholarly", "perfectionist", "strategic"}:
        for k in ("Chilled Canned Black Coffee", "Vanilla Bean Nitro Cold Brew", "Honey Citrus Jasmine Green Tea"):
            fl_w[k] += 1.8
        fd_w["Dislikes Overly Sweet Desserts"] += 1.0
        fd_w["Dislikes Stale Vending Machine Snacks"] += 1.1
    if trait_ids & {"playful", "warm", "easygoing", "mischievous", "flirtatious"}:
        for k in ("Strawberry Parfait", "Iced Brown Sugar Boba Latte", "Fizzy Marble Ramune Soda", "Sweet Cinnamon Roll", "Golden Supreme Milk Tea"):
            fl_w[k] += 1.6
        fd_w["Dislikes Bitter Coffee"] += 1.0
    if trait_ids & {"blunt", "stoic", "honorable", "delinquent", "competitive"}:
        for k in ("Special Tonkatsu Bento Box", "Crispy Pork Cutlet Sandwich", "Roast Boar Stew with Dumplings", "Aged Dwarven Fire Ale", "Neon Spark Energy Fizz"):
            fl_w[k] += 1.5
        fd_w["Dislikes Overly Sweet Desserts"] += 0.9

    if g_bucket == "male":
        for k in ("Special Tonkatsu Bento Box", "Crispy Pork Cutlet Sandwich", "Roast Boar Stew with Dumplings", "Chilled Canned Black Coffee", "Aged Dwarven Fire Ale"):
            fl_w[k] += 0.8
    elif g_bucket == "female":
        for k in ("Strawberry Parfait", "Iced Brown Sugar Boba Latte", "Honey Citrus Jasmine Green Tea", "Matcha Melon Pan", "Glazed Honey Apple Tart"):
            fl_w[k] += 0.8

    n_food_likes, n_food_dis = roll_asymmetric_like_dislike_counts(rng, max_total=2, picky_bias=picky_bias)
    picked_food_likes = _weighted_pick_unique_items(rng, food_likes_pool, fl_w, n_food_likes)
    blocked_food_dis: Set[str] = set()
    for dis_label, conflicting_likes in _FOOD_DISLIKE_CONFLICTS.items():
        if any(cl in picked_food_likes for cl in conflicting_likes):
            blocked_food_dis.add(dis_label)
    picked_food_dis = _weighted_pick_unique_items(rng, food_dis_pool, fd_w, n_food_dis, blocked=blocked_food_dis)

    # 2. Gift Item (1-2 total; guarantee >=1 liked gift if food rolled 0 likes so gifting always works)
    gift_likes_pool = list(GROUNDED_GIFT_LIKES)
    gift_dis_pool = list(GROUNDED_GIFT_DISLIKES)
    gl_w: Dict[str, float] = {item: 1.0 for item in gift_likes_pool}
    gd_w: Dict[str, float] = {item: 1.0 for item in gift_dis_pool}

    if race_fam == "elven_celestial":
        for k in ("Silver Starlight Pendant", "Antique Music Box", "Scented Jasmine Candle"):
            gl_w[k] += 2.0
        gd_w["Dislikes Cheap Plastic Novelties"] += 1.6
    elif race_fam in ("feline_vulpine", "small_folk"):
        for k in ("Fluffy Animal Plush Keychain", "Lucky Shrine Amulet", "Antique Music Box"):
            gl_w[k] += 2.0
    elif race_fam == "stout_strong":
        for k in ("Handcrafted Fountain Pen", "Lucky Shrine Amulet", "Vintage Vinyl Record"):
            gl_w[k] += 1.4
        gd_w["Dislikes Gaudy Accessories"] += 1.4

    if trait_ids & {"scholarly", "methodical", "diligent", "perfectionist", "strategic"}:
        for k in ("Handcrafted Fountain Pen", "Premium Stationery Set", "Artisan Sketchbook"):
            gl_w[k] += 2.0
        gd_w["Dislikes Cluttered Knick-Knacks"] += 1.6
    if trait_ids & {"warm", "gentle", "devoted", "appreciative", "earnest"}:
        for k in ("Lucky Shrine Amulet", "Scented Jasmine Candle", "Fluffy Animal Plush Keychain"):
            gl_w[k] += 1.6
    if trait_ids & {"eccentric", "playful", "outgoing", "flirtatious"}:
        for k in ("Vintage Vinyl Record", "Artisan Sketchbook", "Silver Starlight Pendant"):
            gl_w[k] += 1.5
    if g_bucket == "female":
        for k in ("Scented Jasmine Candle", "Fluffy Animal Plush Keychain", "Silver Starlight Pendant"):
            gl_w[k] += 0.7
    elif g_bucket == "male":
        for k in ("Vintage Vinyl Record", "Handcrafted Fountain Pen", "Premium Stationery Set"):
            gl_w[k] += 0.7

    min_gift_likes = 1 if not picked_food_likes else 0
    n_gift_likes, n_gift_dis = roll_asymmetric_like_dislike_counts(
        rng, max_total=2, picky_bias=picky_bias, min_likes=min_gift_likes
    )
    picked_gift_likes = _weighted_pick_unique_items(rng, gift_likes_pool, gl_w, n_gift_likes)
    picked_gift_dis = _weighted_pick_unique_items(rng, gift_dis_pool, gd_w, n_gift_dis)

    # 3. Social Stances (1-2 total across like + dislike)
    sl_ids = list(SOCIAL_STANCES_LIKES.keys())
    sd_ids = list(SOCIAL_STANCES_DISLIKES.keys())
    sl_w: Dict[str, float] = {sid: 1.0 for sid in sl_ids}
    sd_w: Dict[str, float] = {sid: 1.0 for sid in sd_ids}

    stance_like_affinities: Dict[str, Tuple[str, ...]] = {
        "tactical_depth": ("diligent", "scholarly", "methodical", "perceptive", "strategic"),
        "playful_wit": ("playful", "mischievous", "outgoing", "easygoing"),
        "emotional_empathy": ("warm", "gentle", "anxious", "hesitant", "appreciative"),
        "direct_candor": ("blunt", "stoic", "honorable", "cynical"),
        "strategic_initiative": ("ambitious", "strategic", "commanding", "competitive"),
        "sincere_gratitude": ("proud", "appreciative", "earnest"),
        "playful_flirtation": ("flirtatious", "outgoing", "playful"),
        "courageous_defense": ("devoted", "protective", "honorable", "proud"),
        "unconditional_loyalty": ("devoted", "honorable", "earnest", "protective"),
        "boundary_respect": ("guarded", "reserved", "anxious", "hesitant"),
        "rebellious_independence": ("delinquent", "mischievous", "eccentric"),
        "creative_eccentricity": ("eccentric", "playful", "perceptive"),
        "diplomatic_grace": ("diplomatic", "reserved", "perfectionist", "commanding"),
        "athletic_rivalry": ("competitive", "delinquent", "proud", "outgoing"),
        "subtle_tact": ("perceptive", "reserved", "guarded", "diplomatic"),
        "authentic_humility": ("earnest", "gentle", "honorable", "appreciative"),
    }
    stance_dislike_affinities: Dict[str, Tuple[str, ...]] = {
        "condescension": ("proud", "delinquent", "competitive", "ambitious"),
        "micromanagement": ("proud", "delinquent", "easygoing", "eccentric"),
        "dishonesty_deceit": ("blunt", "stoic", "honorable", "earnest", "perceptive"),
        "sycophancy_flattery": ("blunt", "stoic", "honorable", "cynical"),
        "invasive_prying": ("guarded", "hesitant", "anxious", "reserved"),
        "slacking_flakiness": ("diligent", "perfectionist", "methodical", "commanding"),
        "bullying_cruelty": ("gentle", "protective", "honorable", "warm", "devoted"),
        "arrogant_boasting": ("honorable", "blunt", "reserved", "cynical"),
        "manufactured_melodrama": ("stoic", "blunt", "cynical", "methodical"),
        "cynical_mockery": ("earnest", "idealistic", "warm", "gentle", "appreciative"),
        "rigid_dogmatism": ("eccentric", "delinquent", "mischievous", "playful"),
        "public_embarrassment": ("reserved", "anxious", "hesitant", "guarded", "diplomatic"),
        "underhanded_tactics": ("honorable", "protective", "devoted", "earnest"),
        "over_familiarity": ("guarded", "reserved", "stoic", "anxious", "hesitant"),
        "reckless_gambles": ("strategic", "methodical", "diligent", "protective", "perfectionist"),
        "entitled_ingratitude": ("appreciative", "devoted", "warm", "honorable"),
    }
    for sid, tset in stance_like_affinities.items():
        if sid in sl_w:
            sl_w[sid] += 2.2 * len(trait_ids & set(tset))
    for sid, tset in stance_dislike_affinities.items():
        if sid in sd_w:
            sd_w[sid] += 2.4 * len(trait_ids & set(tset))

    if race_fam == "stout_strong":
        sl_w["courageous_defense"] += 1.0
        sl_w["athletic_rivalry"] += 0.9
        sd_w["underhanded_tactics"] += 1.0
    elif race_fam == "elven_celestial":
        sl_w["diplomatic_grace"] += 1.0
        sd_w["arrogant_boasting"] += 0.8
    elif race_fam == "feline_vulpine":
        sl_w["playful_wit"] += 0.9
        sd_w["micromanagement"] += 0.9

    if g_bucket == "female":
        sl_w["emotional_empathy"] += 0.5
        sd_w["over_familiarity"] += 0.5
    elif g_bucket == "male":
        sl_w["direct_candor"] += 0.5
        sd_w["condescension"] += 0.5

    n_st_likes, n_st_dis = roll_asymmetric_like_dislike_counts(rng, max_total=2, picky_bias=picky_bias)
    picked_sl_ids = _weighted_pick_unique_items(rng, sl_ids, sl_w, n_st_likes)
    blocked_sd_ids: Set[str] = set()
    for l_id in picked_sl_ids:
        blocked_sd_ids.update(_STANCE_CONFLICTS.get(l_id, ()))
    picked_sd_ids = _weighted_pick_unique_items(rng, sd_ids, sd_w, n_st_dis, blocked=blocked_sd_ids)

    likes = (
        [f"Likes {x}" for x in picked_food_likes]
        + [f"Likes {x}" for x in picked_gift_likes]
        + [SOCIAL_STANCES_LIKES[sid]["label"] for sid in picked_sl_ids]
    )
    dislikes = (
        list(picked_food_dis)
        + list(picked_gift_dis)
        + [SOCIAL_STANCES_DISLIKES[sid]["label"] for sid in picked_sd_ids]
    )
    return likes, dislikes


def generate_trait_anchored_mannerisms(
    traits: List[str],
    race: str = "human",
    seed_str: str = ""
) -> List[str]:
    """
    Synthesizes 2-3 distinct mannerisms by combining:
    1. Signature physical habits from assigned traits.
    2. Biological race mannerisms (tail swish, ear twitches, posture).
    """
    combined = (str(seed_str or "") + "_" + str(race or "") + "_" + " ".join(str(t) for t in (traits or []))).lower()
    hash_val = int(hashlib.md5(combined.encode("utf-8")).hexdigest(), 16) if combined else 99

    mannerisms: List[str] = []

    # 1. Trait mannerism
    for t_name in traits:
        t_def = get_trait(t_name)
        if t_def and t_def.get("mannerisms"):
            m_list = t_def["mannerisms"]
            chosen_m = m_list[hash_val % len(m_list)]
            if chosen_m not in mannerisms:
                mannerisms.append(chosen_m)
            if len(mannerisms) >= 2:
                break

    # 2. Race mannerism
    race_low = str(race or "").lower()
    if any(k in race_low for k in ["fox", "kitsune", "vulpine"]):
        fox_quirks = [
            "Fluffy fox tail swishes in rhythmic, expressive beats while speaking",
            "Fox ears twitch forward alertly to catch subtle changes in tone",
            "Smirks with a sly, playful tilt of the head"
        ]
        chosen_r = fox_quirks[hash_val % len(fox_quirks)]
        if chosen_r not in mannerisms:
            mannerisms.append(chosen_r)
    elif any(k in race_low for k in ["cat", "neko", "feline"]):
        cat_quirks = [
            "Cat ears tilt back slightly when assessing unexpected remarks",
            "Tail tip flicks with subtle, calculating curiosity",
            "Stretches shoulders with graceful, feline fluidity"
        ]
        chosen_r = cat_quirks[hash_val % len(cat_quirks)]
        if chosen_r not in mannerisms:
            mannerisms.append(chosen_r)
    elif any(k in race_low for k in ["wolf", "lupine", "canine"]):
        wolf_quirks = [
            "Wolf ears prick upward with sharp, direct attentiveness",
            "Maintains a bold, unwavering stare while squaring shoulders",
            "Tail wags with controlled, measured poise when pleased"
        ]
        chosen_r = wolf_quirks[hash_val % len(wolf_quirks)]
        if chosen_r not in mannerisms:
            mannerisms.append(chosen_r)
    elif any(k in race_low for k in ["dragon", "draconic"]):
        dragon_quirks = [
            "Draconic tail sways with heavy, regal authority",
            "Exhales a warm, measured breath while maintaining proud posture",
            "Gold-flecked eyes narrow with sharp, predatory focus"
        ]
        chosen_r = dragon_quirks[hash_val % len(dragon_quirks)]
        if chosen_r not in mannerisms:
            mannerisms.append(chosen_r)
    elif any(k in race_low for k in ["elf", "elven"]):
        elf_quirks = [
            "Long elven ears tilt with refined, aristocratic attentiveness",
            "Maintains pristine, effortless posture with fingers loosely clasped",
            "Speaks with poised, melodic cadence"
        ]
        chosen_r = elf_quirks[hash_val % len(elf_quirks)]
        if chosen_r not in mannerisms:
            mannerisms.append(chosen_r)

    # Fallback if still under 2
    if len(mannerisms) < 2:
        general_quirks = [
            "Maintains engaged, thoughtful eye contact while listening",
            "Gestures naturally with open hands when explaining points",
            "Offers an authentic, grounded smile during pleasant exchanges"
        ]
        for g in general_quirks:
            if g not in mannerisms:
                mannerisms.append(g)
            if len(mannerisms) >= 2:
                break

    return mannerisms[:3]


def format_trait_behavioral_prompt(traits: List[str], partner_name: str = "the character") -> str:
    """
    Synthesizes active traits into clear, actionable behavioral rules for LLM prompt injection.
    """
    if not traits:
        return ""

    speech_rules = []
    body_rules = []
    badge_summaries = []

    for t_name in traits:
        t_def = get_trait(t_name)
        if not t_def:
            continue
        badge_summaries.append(f"{t_def['label']} ({t_def['badge']})")
        speech_rules.append(f"• {t_def['label']} Voice: {t_def['speech_style']}")
        for m in t_def.get("mannerisms", [])[:2]:
            if m not in body_rules:
                body_rules.append(m)

    if not speech_rules:
        return ""

    lines = [
        f"- 🎭 CHARACTER TRAITS & BEHAVIORAL ANCHORS (Talking to {partner_name}):",
        f"  * Active Traits: {', '.join(badge_summaries)}",
        f"  * Dialogue Voice & Speech Mandates:",
    ]
    for sr in speech_rules:
        lines.append(f"    {sr}")
    
    if body_rules:
        lines.append(f"  * Physical Body Language Mandates: Weave their established physical mannerisms naturally into dialogue tags (e.g. {'; '.join(body_rules[:2])}).")

    return "\n".join(lines) + "\n"


def get_combined_dc_modifiers(traits: List[str]) -> Dict[str, int]:
    """Combines skill check DC modifiers across all active traits for an NPC."""
    mods = {"STR": 0, "AGI": 0, "END": 0, "INT": 0, "PER": 0, "CHA": 0, "LUK": 0}
    for t_name in traits:
        t_def = get_trait(t_name)
        if t_def and "dc_modifiers" in t_def:
            for stat, delta in t_def["dc_modifiers"].items():
                if stat in mods:
                    mods[stat] += delta
    return mods

