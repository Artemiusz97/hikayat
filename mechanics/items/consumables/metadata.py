from __future__ import annotations
import copy
import json
import re
import time
from typing import Any, Dict, List, Mapping, Optional
import db
from mechanics.system.elements import resolve_canonical_element

# -----------------------------------------------------------------------------
# PROCEDURAL TAXONOMY & EFFECT SCALING
# -----------------------------------------------------------------------------

POTION_PURPOSE_TAGS = ["health", "mana", "buff", "debuff", "cure", "throwable", "utility"]

POTION_EFFECT_TAGS = [
    "healing", "mana_restore", "attack_buff", "defense_buff", "resistance_buff", "evasion_buff", "charisma_buff",
    "cure_poison", "cure_bleed", "cure_burn", "cleanse_all", "explosive_fire", "corrosive_acid",
    "toxic_cloud", "paralyze", "sleep", "smoke_bomb", "flashbang", "weapon_coating"
]

FOOD_TASTE_TAGS = [
    "savory", "sweet", "spicy", "seafood", "vegetarian",
    "comfort", "bakery", "meat", "crispy", "hearty", "luxury"
]

FOOD_EFFECT_TAGS = [
    "healing", "mana_restore", "attack_buff", "defense_buff", "resistance_buff", "charisma_buff", "cleanse_all", "morale_boost"
]

DRINK_TASTE_TAGS = [
    "caffeine", "tea", "coffee", "boba", "juice", "soda",
    "dairy", "alcohol", "smoothie", "infused_water",
    "citrus", "sweet", "bitter", "creamy", "refreshing",
    "spiced", "fizzy", "herbal", "chilled", "warm"
]

DRINK_EFFECT_TAGS = [
    "healing", "mana_restore", "attack_buff", "defense_buff", "resistance_buff", "evasion_buff", "charisma_buff", "cleanse_all", "morale_boost"
]

POTION_SCALING = {
    "healing": {3: 35, 2: 75, 1: 150},
    "mana_restore": {3: 20, 2: 45, 1: 80},
    "attack_buff": {3: 0.15, 2: 0.25, 1: 0.40},   # +15% / +25% / +40% ATK Multiplier
    "defense_buff": {3: 4, 2: 8, 1: 14},           # +4 / +8 / +14 Flat DT (Damage Threshold)
    "resistance_buff": {3: 0.10, 2: 0.20, 1: 0.35}, # +10% / +20% / +35% DR (Damage Resistance)
    "evasion_buff": {3: 8, 2: 15, 1: 22},          # +8% / +15% / +22% EVA
    "charisma_buff": {3: 2, 2: 4, 1: 6},
    "explosive_fire": {3: 35, 2: 60, 1: 100},
    "corrosive_acid": {3: 35, 2: 60, 1: 100},
}

HYBRID_RESTORE_SPECS: Dict[int, tuple[int, float]] = {
    1: (150, 0.65),
    2: (75, 0.38),
    3: (35, 0.20),
}

# (hp_floor, hp_pct, mp_floor, mp_pct) keyed by role and tier (1=Supreme, 2=Potent, 3=Minor)
ROLE_HYBRID_RESTORE_SPECS: Dict[str, Dict[int, tuple[int, float, int, float]]] = {
    "potion": {
        1: (150, 0.65, 80, 0.65),
        2: (75, 0.38, 45, 0.38),
        3: (35, 0.20, 20, 0.20),
    },
    "remedy": {
        1: (150, 0.65, 80, 0.65),
        2: (75, 0.38, 45, 0.38),
        3: (35, 0.20, 20, 0.20),
    },
    "elixir": {
        1: (150, 0.65, 80, 0.65),
        2: (75, 0.38, 45, 0.38),
        3: (35, 0.20, 20, 0.20),
    },
    "food": {
        1: (70, 0.28, 35, 0.18),
        2: (35, 0.16, 18, 0.10),
        3: (15, 0.08, 8, 0.05),
    },
    "drink": {
        1: (45, 0.18, 75, 0.42),
        2: (22, 0.10, 38, 0.24),
        3: (10, 0.05, 18, 0.12),
    },
}

_COATING_ELEMENT_ALIASES: Dict[str, str] = {
    "fire": "fire",
    "flame": "fire",
    "flames": "fire",
    "pyro": "fire",
    "frost": "ice",
    "ice": "ice",
    "cryo": "ice",
    "cold": "ice",
    "shock": "electric",
    "electric": "electric",
    "lightning": "electric",
    "volt": "electric",
    "arc": "electric",
    "thunder": "electric",
    "poison": "bio",
    "venom": "bio",
    "acid": "bio",
    "corrosive": "bio",
    "bio": "bio",
    "toxic": "bio",
    "holy": "holy",
    "radiant": "holy",
    "dark": "dark",
    "shadow": "dark",
    "water": "water",
    "earth": "earth",
    "wind": "wind",
    "aether": "arcane",
    "arcane": "arcane",
    "psychic": "psychic",
    "psionic": "psychic",
    "mental": "psychic",
    "mind": "psychic",
    "cognito": "psychic",
    "neural": "psychic",
}

_COATING_NAME_RE = re.compile(
    r"\b(fire|flame|flames|pyro|frost|ice|cryo|shock|electric|lightning|volt|poison|venom|acid|corrosive|bio|toxic|holy|radiant|dark|shadow|water|earth|wind|aether|arcane|psychic|psionic)\s+(?:weapon\s+)?(?:coating|oil|resin|infusion|varnish)\b"
    r"|\boil\s+of\s+(flames?|fire|frost|ice|lightning|shock|venom|poison|acid)\b",
    re.IGNORECASE,
)


def _safe_int(value: Any, default: int = 0) -> int:
    """Safely coerce numeric or string values to int, handling None, '', and malformed inputs."""
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return default
        try:
            return int(stripped)
        except ValueError:
            try:
                return int(float(stripped))
            except (TypeError, ValueError):
                return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _canonicalize_consumable_element(raw_elem: Any) -> Optional[str]:
    cleaned = str(raw_elem or "").strip().lower()
    if not cleaned:
        return None
    mapped = _COATING_ELEMENT_ALIASES.get(cleaned, cleaned)
    return resolve_canonical_element(mapped)


def get_hybrid_restore_spec(
    tier: int,
    *,
    role: str = "potion",
    resource: str = "hp",
) -> tuple[int, float]:
    """Return `(flat_floor, pct_of_max)` for a consumable tier (1=Supreme, 2=Potent, 3=Minor) and role."""
    try:
        t_val = int(tier)
    except (TypeError, ValueError):
        t_val = 3
    if t_val < 1:
        t_val = 1
    elif t_val > 3:
        t_val = 3
    role_key = str(role or "potion").strip().lower()
    role_table = ROLE_HYBRID_RESTORE_SPECS.get(role_key) or ROLE_HYBRID_RESTORE_SPECS["potion"]
    hp_floor, hp_pct, mp_floor, mp_pct = role_table.get(t_val, (35, 0.20, 20, 0.20))
    if str(resource or "hp").strip().lower() == "mp":
        return (mp_floor, mp_pct)
    return (hp_floor, hp_pct)


def compute_consumable_restore(
    tier: int,
    target_max: int,
    *,
    role: str = "potion",
    resource: str = "hp",
) -> int:
    """Compute role-aware hybrid restore: e.g. Potion T3 max(35, 20%) HP, Food T3 max(15, 8%) HP."""
    floor_val, pct = get_hybrid_restore_spec(tier, role=role, resource=resource)
    safe_max = max(0, int(target_max or 0))
    return max(floor_val, int(round(pct * safe_max)))


def resolve_tactical_consumable_profile(item: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve tactical Quick-Belt hooks: cure_status, Smoke Bomb, Flashbang, and 3-round weapon coatings."""
    meta = parse_consumable_metadata(item) or {}
    name_low = str(item.get("name") or "").strip().lower()
    raw_eff = str(item.get("effect") or "").strip()
    eff_low = "" if raw_eff.startswith("[") else raw_eff.lower()
    probe = f"{name_low} {eff_low}".strip()

    purpose_tags = {str(t).strip().lower() for t in (meta.get("purpose_tags") or ())}
    effect_tags = {str(t).strip().lower() for t in (meta.get("effect_tags") or ())}
    raw_tags = meta.get("tags") or item.get("tags") or ()
    flat_tags: set[str] = set()
    if isinstance(raw_tags, (list, tuple, set)):
        flat_tags = {str(t).strip().lower() for t in raw_tags if str(t).strip()}
    elif isinstance(raw_tags, dict):
        for v in raw_tags.values():
            if isinstance(v, (list, tuple, set)):
                flat_tags.update(str(x).strip().lower() for x in v if str(x).strip())
            elif isinstance(v, str) and v.strip():
                flat_tags.add(v.strip().lower())
    all_tags = purpose_tags | effect_tags | flat_tags
    tactical_meta = str(meta.get("tactical_kind") or item.get("tactical_kind") or "").strip().lower()

    is_smoke_bomb = bool(
        tactical_meta == "smoke_bomb"
        or "smoke_bomb" in all_tags
        or "smoke bomb" in probe
    )
    is_flashbang = bool(
        tactical_meta == "flashbang"
        or "flashbang" in all_tags
        or "flashbang" in probe
    )

    coating_spec: Optional[Dict[str, Any]] = None
    raw_coat = meta.get("weapon_coating") or item.get("weapon_coating")
    raw_coat_elem = str(
        meta.get("coating_element")
        or meta.get("coat_element")
        or item.get("coating_element")
        or item.get("coat_element")
        or (raw_coat.get("element") if isinstance(raw_coat, dict) else (raw_coat if isinstance(raw_coat, str) else ""))
        or ""
    ).strip().lower()
    if not raw_coat_elem:
        for tg in effect_tags | flat_tags:
            if tg.startswith("coat_") or tg.startswith("coating_"):
                cand = tg.split("_", 1)[1].strip().lower()
                if cand in _COATING_ELEMENT_ALIASES:
                    raw_coat_elem = cand
                    break
    if not raw_coat_elem and (
        tactical_meta == "weapon_coating"
        or "weapon_coating" in all_tags
        or meta.get("elem_convert_type")
    ):
        raw_coat_elem = str(meta.get("elem_convert_type") or "").strip().lower()
    if not raw_coat_elem:
        m_coat = _COATING_NAME_RE.search(name_low)
        if m_coat:
            raw_coat_elem = str(m_coat.group(1) or m_coat.group(2) or "").strip().lower()
    if raw_coat_elem:
        canon_elem = _canonicalize_consumable_element(raw_coat_elem) or raw_coat_elem
        rounds_raw = raw_coat.get("rounds", 3) if isinstance(raw_coat, dict) else meta.get("coating_rounds", 3)
        pct_raw = raw_coat.get("convert_pct", 1.0) if isinstance(raw_coat, dict) else meta.get("elem_convert_pct", 1.0)
        try:
            coat_rounds = max(1, int(rounds_raw or 3))
        except (TypeError, ValueError):
            coat_rounds = 3
        try:
            coat_pct = max(0.1, min(1.0, float(pct_raw if pct_raw is not None else 1.0)))
        except (TypeError, ValueError):
            coat_pct = 1.0
        coating_spec = {
            "element": canon_elem,
            "rounds": coat_rounds,
            "convert_pct": coat_pct,
        }

    cure_list = [str(c).strip() for c in (meta.get("cure_status") or ()) if str(c).strip()]
    cure_low = {c.lower() for c in cure_list}
    if "cure_poison" in effect_tags and "poisoned" not in cure_low:
        cure_list.append("Poisoned")
        cure_low.add("poisoned")
    if "cure_bleed" in effect_tags and "bleeding" not in cure_low:
        cure_list.append("Bleeding")
        cure_low.add("bleeding")
    if "cure_burn" in effect_tags and "burned" not in cure_low:
        cure_list.append("Burned")
        cure_low.add("burned")
    if "cleanse_all" in effect_tags and not cure_list:
        cure_list.append("all")

    inflict_list = [str(s).strip() for s in (meta.get("inflict_status") or ()) if str(s).strip()]
    inflict_low = {s.lower() for s in inflict_list}
    tactical_kind: Optional[str] = None
    vanish_eva_bonus = 0
    if is_smoke_bomb:
        tactical_kind = "smoke_bomb"
        vanish_eva_bonus = _safe_int(meta.get("vanish_eva_bonus"), 20) or 20
    elif is_flashbang:
        tactical_kind = "flashbang"
        for req_st in ("Blinded", "Staggered"):
            if req_st.lower() not in inflict_low:
                inflict_list.append(req_st)
                inflict_low.add(req_st.lower())
    elif coating_spec is not None:
        tactical_kind = "weapon_coating"

    return {
        "tactical_kind": tactical_kind,
        "vanish_eva_bonus": vanish_eva_bonus,
        "weapon_coating": coating_spec,
        "cure_status": cure_list,
        "inflict_status": inflict_list,
    }

FOOD_SCALING = {
    "healing": {3: 15, 2: 40, 1: 90},
    "mana_restore": {3: 10, 2: 25, 1: 50},
    "attack_buff": {3: 0.08, 2: 0.15, 1: 0.25},   # +8% / +15% / +25% ATK Multiplier
    "defense_buff": {3: 2, 2: 4, 1: 8},           # +2 / +4 / +8 Flat DT
    "resistance_buff": {3: 0.05, 2: 0.10, 1: 0.18}, # +5% / +10% / +18% DR
    "charisma_buff": {3: 1, 2: 3, 1: 6},
}

DRINK_SCALING = {
    "healing": {3: 10, 2: 25, 1: 60},             # Drinks heal moderately less HP than heavy food
    "mana_restore": {3: 18, 2: 38, 1: 75},        # Drinks restore substantially more MP (hydration/caffeine)
    "attack_buff": {3: 0.08, 2: 0.15, 1: 0.25},   # Alcohol/stimulant damage boosts
    "defense_buff": {3: 2, 2: 4, 1: 8},           # Warm tonics / fortified broths
    "resistance_buff": {3: 0.05, 2: 0.10, 1: 0.18},
    "evasion_buff": {3: 6, 2: 12, 1: 18},         # Agility & reflex sips
    "charisma_buff": {3: 2, 2: 4, 1: 6},          # Social drinks & teas enhance charm
}


def serialize_consumable_metadata(meta: Dict[str, Any]) -> str:
    """Serializes consumable metadata into [CONSUMABLE_JSON]{...} format."""
    return f"[CONSUMABLE_JSON]{json.dumps(meta, separators=(',', ':'))}"


def parse_consumable_metadata(item: Mapping[str, Any] | Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extracts structured consumable metadata if present without mutating the source item."""
    if not isinstance(item, Mapping):
        return None
    effect = item.get("effect") or ""
    if isinstance(effect, str) and effect.startswith("[CONSUMABLE_JSON]"):
        try:
            raw_json = effect[len("[CONSUMABLE_JSON]"):]
            loaded = json.loads(raw_json)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            return None
    # Check direct dictionary properties
    if any(k in item for k in ("schema_version", "archetype_id", "consumable_role", "purpose_tags", "effect_tags", "taste_tags")):
        return dict(item)
    return None


_FOOD_MINUTE_DURATIONS: Dict[int, int] = {3: 90, 2: 180, 1: 300}
_DRINK_MINUTE_DURATIONS: Dict[int, int] = {3: 60, 2: 120, 1: 240}
_NARRATIVE_MINUTE_DURATIONS: Dict[int, int] = {3: 60, 2: 120, 1: 180}

_COOLING_WORD_RE = re.compile(r"\b(?:iced|chilled|cooling|mint|sorbet|gelato|slush|kakigori)\b", re.IGNORECASE)
_WARMING_WORD_RE = re.compile(r"\b(?:warm|warming|spicy|hot|ginger|chili|broth|ramen|stew|cocoa|mulled)\b", re.IGNORECASE)

_COVERT_NARRATIVE_MAP: tuple[tuple[str, str], ...] = (
    ("truth_serum", "truth_serum"),
    ("truth serum", "truth_serum"),
    ("sleeping_draught", "sleeping_draught"),
    ("sleeping draught", "sleeping_draught"),
    ("sedative", "sleeping_draught"),
    ("tranquil", "sleeping_draught"),
    ("chloroform", "sleeping_draught"),
    ("covert_toxin", "covert_toxin"),
    ("covert toxin", "covert_toxin"),
    ("blade_venom", "blade_venom"),
    ("blade venom", "blade_venom"),
)

_AURA_NARRATIVE_MAP: tuple[tuple[str, str], ...] = (
    ("aphrodisiac_elixir", "aphrodisiac_elixir"),
    ("aphrodisiac", "aphrodisiac_elixir"),
    ("love potion", "aphrodisiac_elixir"),
    ("pheromone_perfume", "pheromone_perfume"),
    ("pheromone", "pheromone_perfume"),
    ("warming_massage_oil", "warming_massage_oil"),
    ("massage_oil", "warming_massage_oil"),
    ("massage oil", "warming_massage_oil"),
)


def _flatten_consumable_tags(raw_tags: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(raw_tags, (list, tuple, set)):
        out.update(str(t).strip().lower() for t in raw_tags if str(t).strip())
    elif isinstance(raw_tags, Mapping):
        for val in raw_tags.values():
            if isinstance(val, (list, tuple, set)):
                out.update(str(x).strip().lower() for x in val if str(x).strip())
            elif isinstance(val, str) and val.strip():
                out.add(val.strip().lower())
    return out


def _infer_thermal_effect(norm: Mapping[str, Any], item_dict: Mapping[str, Any], all_tags: set[str], probe: str) -> Optional[str]:
    explicit = str(norm.get("thermal_effect") or item_dict.get("thermal_effect") or "").strip().lower()
    if explicit in ("cooling", "warming", "drying"):
        return explicit
    if bool(norm.get("clears_wet") or item_dict.get("clears_wet")) or "clears_wet" in all_tags or "towel" in probe:
        return "drying"
    if (
        all_tags & {"cooling", "chilled", "iced", "kakigori"}
        or "cooling mint" in probe
        or bool(_COOLING_WORD_RE.search(probe))
    ):
        return "cooling"
    if (
        all_tags & {"warming", "warm", "spicy", "hot"}
        or any(phrase in probe for phrase in ("mulled wine", "hearth cocoa", "onsen milk", "hand-warmer", "hand warmer", "hot soup"))
        or bool(_WARMING_WORD_RE.search(probe))
    ):
        return "warming"
    return None


def normalize_consumable_metadata(
    meta: Mapping[str, Any] | None,
    item: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Non-destructive Schema v1 -> v2 self-healer for consumables, Food, Drink, and legacy entries."""
    norm: dict[str, Any] = copy.deepcopy(dict(meta)) if isinstance(meta, Mapping) else {}
    item_dict: dict[str, Any] = dict(item) if isinstance(item, Mapping) else {}

    name = str(norm.get("name") or item_dict.get("name") or "").strip()
    item_type = str(norm.get("item_type") or item_dict.get("item_type") or item_dict.get("type") or "").strip()
    item_type_low = item_type.lower()
    raw_eff = str(item_dict.get("effect") or item_dict.get("description") or "").strip()
    eff_text = "" if raw_eff.startswith("[") else raw_eff

    raw_tier = norm.get("tier") if norm.get("tier") not in (None, "") else item_dict.get("tier")
    if raw_tier in (None, ""):
        raw_tier = parse_item_tier(item_dict)
    tier = max(1, min(3, _safe_int(raw_tier, 3)))

    hp_restore = _safe_int(norm.get("hp_restore"), _safe_int(item_dict.get("hp_restore"), 0))
    mp_restore = _safe_int(norm.get("mp_restore"), _safe_int(item_dict.get("mp_restore"), 0))
    damage = _safe_int(norm.get("damage"), _safe_int(item_dict.get("damage"), 0))

    raw_buffs = norm.get("buffs") if isinstance(norm.get("buffs"), Mapping) else item_dict.get("buffs")
    buffs: dict[str, Any] = copy.deepcopy(dict(raw_buffs)) if isinstance(raw_buffs, Mapping) else {}

    cure_status = [str(c).strip() for c in (norm.get("cure_status") or item_dict.get("cure_status") or ()) if str(c).strip()]
    purpose_tags = [str(t).strip() for t in (norm.get("purpose_tags") or item_dict.get("purpose_tags") or ()) if str(t).strip()]
    effect_tags = [str(t).strip() for t in (norm.get("effect_tags") or item_dict.get("effect_tags") or ()) if str(t).strip()]
    taste_tags = [str(t).strip() for t in (norm.get("taste_tags") or item_dict.get("taste_tags") or ()) if str(t).strip()]

    purpose_low = {t.lower() for t in purpose_tags}
    effect_low = {t.lower() for t in effect_tags}
    taste_low = {t.lower() for t in taste_tags}
    all_tags = purpose_low | effect_low | taste_low | _flatten_consumable_tags(norm.get("tags")) | _flatten_consumable_tags(item_dict.get("tags"))

    tactical_kind = str(norm.get("tactical_kind") or item_dict.get("tactical_kind") or "").strip().lower()
    narrative_effect = str(norm.get("narrative_effect") or item_dict.get("narrative_effect") or "").strip().lower()
    probe = f"{name} {eff_text} {narrative_effect}".strip().lower()

    if not narrative_effect:
        for token, canonical_narr in _COVERT_NARRATIVE_MAP + _AURA_NARRATIVE_MAP:
            if token in probe:
                narrative_effect = canonical_narr
                break

    role = str(norm.get("consumable_role") or "").strip().lower()
    if not role:
        if (
            damage > 0
            or "throwable" in purpose_low
            or tactical_kind in ("smoke_bomb", "flashbang")
            or bool({"explosive_fire", "corrosive_acid", "toxic_cloud", "smoke_bomb", "flashbang"} & effect_low)
            or item_type_low == "throwable"
        ):
            role = "throwable"
        elif (
            tactical_kind == "weapon_coating"
            or norm.get("weapon_coating") is not None
            or item_dict.get("weapon_coating") is not None
            or "weapon_coating" in effect_low
            or bool(norm.get("coating_element") or item_dict.get("coating_element"))
        ):
            role = "coating"
        elif narrative_effect in ("truth_serum", "sleeping_draught", "covert_toxin", "blade_venom") or any(
            kw in probe for kw in ("truth serum", "sleeping draught", "sedative", "tranquil", "chloroform", "covert toxin", "blade venom")
        ):
            role = "covert"
        elif narrative_effect in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil") or any(
            kw in probe for kw in ("aphrodisiac", "love potion", "pheromone", "massage oil")
        ):
            role = "narrative"
        elif item_type_low == "food" or "sustenance" in purpose_low:
            role = "food"
        elif item_type_low == "drink" or "hydration" in purpose_low or "beverage" in purpose_low:
            role = "drink"
        elif item_type_low == "remedy" or (bool(cure_status) and hp_restore == 0 and mp_restore == 0 and not buffs):
            role = "remedy"
        elif item_type_low == "elixir" or (bool(buffs) and hp_restore == 0 and mp_restore == 0):
            role = "elixir"
        elif item_type_low == "tactical":
            role = "tactical"
        else:
            role = "potion"

    if "combat_usable" in norm and norm.get("combat_usable") is not None:
        combat_usable = bool(norm["combat_usable"])
    elif role in ("food", "drink", "narrative"):
        combat_usable = False
    elif role == "covert":
        combat_usable = bool(
            narrative_effect == "blade_venom"
            or tactical_kind in ("weapon_coating", "smoke_bomb", "flashbang")
            or damage > 0
            or "throwable" in purpose_low
        )
    else:
        combat_usable = True

    if "buff_slot" in norm:
        raw_slot = norm.get("buff_slot")
        buff_slot: Optional[str] = str(raw_slot).strip().lower() if raw_slot else None
    else:
        if role == "food":
            buff_slot = "meal"
        elif role == "drink":
            buff_slot = "drink"
        elif role == "elixir":
            buff_slot = "elixir"
        elif role == "coating":
            buff_slot = "coating"
        elif role == "narrative":
            buff_slot = "narrative"
        elif role == "covert" and (narrative_effect == "blade_venom" or tactical_kind == "weapon_coating"):
            buff_slot = "coating"
        elif role == "potion" and buffs:
            buff_slot = "elixir"
        else:
            buff_slot = None

    if "duration_type" in norm and norm.get("duration_type") is not None:
        duration_type: Optional[str] = str(norm["duration_type"]).strip().lower() or None
        duration_value = _safe_int(norm.get("duration_value"), 0)
    else:
        if role == "food":
            duration_type = "minutes"
            duration_value = _FOOD_MINUTE_DURATIONS[tier]
        elif role == "drink":
            duration_type = "minutes"
            duration_value = _DRINK_MINUTE_DURATIONS[tier]
        elif buff_slot in ("elixir", "coating") or role in ("elixir", "coating"):
            duration_type = "turns"
            raw_wc_dur = (
                norm["weapon_coating"].get("rounds")
                if isinstance(norm.get("weapon_coating"), Mapping)
                else None
            )
            dur_seed = (
                norm.get("coating_rounds")
                if norm.get("coating_rounds") not in (None, "")
                else (
                    item_dict.get("coating_rounds")
                    if item_dict.get("coating_rounds") not in (None, "")
                    else raw_wc_dur
                )
            )
            duration_value = max(1, _safe_int(dur_seed, 3))
        elif role == "narrative" and buff_slot == "narrative":
            duration_type = "minutes"
            duration_value = _NARRATIVE_MINUTE_DURATIONS[tier]
        else:
            duration_type = None
            duration_value = 0

    if norm.get("element"):
        norm["element"] = _canonicalize_consumable_element(norm.get("element"))
    if norm.get("damage_type"):
        norm["damage_type"] = _canonicalize_consumable_element(norm.get("damage_type"))
    if norm.get("coating_element"):
        norm["coating_element"] = _canonicalize_consumable_element(norm.get("coating_element"))

    raw_wc_src = norm.get("weapon_coating") if norm.get("weapon_coating") is not None else item_dict.get("weapon_coating")
    has_legacy_coating_keys = bool(
        norm.get("coating_element")
        or norm.get("coat_element")
        or item_dict.get("coating_element")
        or item_dict.get("coat_element")
        or norm.get("coating_rounds") not in (None, "")
        or item_dict.get("coating_rounds") not in (None, "")
        or isinstance(raw_wc_src, Mapping)
        or (isinstance(raw_wc_src, str) and raw_wc_src.strip())
    )
    if isinstance(raw_wc_src, Mapping):
        wc_copy: dict[str, Any] = copy.deepcopy(dict(raw_wc_src))
    elif isinstance(raw_wc_src, str) and raw_wc_src.strip():
        wc_copy = {"element": raw_wc_src.strip()}
    else:
        wc_copy = {}

    if role == "coating" or buff_slot == "coating" or tactical_kind == "weapon_coating" or has_legacy_coating_keys:
        raw_coat_elem = (
            wc_copy.get("element")
            or norm.get("element")
            or norm.get("coating_element")
            or norm.get("coat_element")
            or item_dict.get("coating_element")
            or item_dict.get("coat_element")
            or norm.get("elem_convert_type")
            or item_dict.get("elem_convert_type")
        )
        canon_coat_elem = _canonicalize_consumable_element(raw_coat_elem) if raw_coat_elem else None
        if canon_coat_elem:
            wc_copy["element"] = canon_coat_elem
            if not norm.get("element"):
                norm["element"] = canon_coat_elem
            if norm.get("coating_element"):
                norm["coating_element"] = canon_coat_elem
        if "rounds" not in wc_copy or wc_copy.get("rounds") in (None, ""):
            raw_rounds = (
                norm.get("coating_rounds")
                if norm.get("coating_rounds") not in (None, "")
                else (
                    item_dict.get("coating_rounds")
                    if item_dict.get("coating_rounds") not in (None, "")
                    else (duration_value if duration_type == "turns" and duration_value > 0 else 3)
                )
            )
            wc_copy["rounds"] = max(1, _safe_int(raw_rounds, 3))
        else:
            wc_copy["rounds"] = max(1, _safe_int(wc_copy.get("rounds"), 3))
        if "convert_pct" not in wc_copy or wc_copy.get("convert_pct") in (None, ""):
            raw_pct = (
                norm.get("elem_convert_pct")
                if norm.get("elem_convert_pct") not in (None, "")
                else item_dict.get("elem_convert_pct")
            )
            try:
                wc_copy["convert_pct"] = max(0.1, min(1.0, float(raw_pct if raw_pct is not None else 1.0)))
            except (TypeError, ValueError):
                wc_copy["convert_pct"] = 1.0
        if wc_copy.get("element") or isinstance(raw_wc_src, Mapping) or has_legacy_coating_keys:
            norm["weapon_coating"] = wc_copy

    thermal_effect = _infer_thermal_effect(norm, item_dict, all_tags, probe)

    norm["schema_version"] = 2
    norm["tier"] = tier
    norm["consumable_role"] = role
    norm["combat_usable"] = combat_usable
    norm["buff_slot"] = buff_slot
    norm["duration_type"] = duration_type
    norm["duration_value"] = duration_value
    if narrative_effect and not norm.get("narrative_effect"):
        norm["narrative_effect"] = narrative_effect
    if thermal_effect is not None:
        norm["thermal_effect"] = thermal_effect
    elif "thermal_effect" not in norm:
        norm["thermal_effect"] = None
    return norm


def serialize_digital_item_metadata(meta: Dict[str, Any]) -> str:
    """Serializes digital media metadata into [DIGITAL_JSON]{...} format."""
    return f"[DIGITAL_JSON]{json.dumps(meta, separators=(',', ':'))}"


def parse_digital_item_metadata(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extracts structured digital media metadata if present."""
    effect = item.get("effect") or ""
    if isinstance(effect, str) and effect.startswith("[DIGITAL_JSON]"):
        try:
            raw_json = effect[len("[DIGITAL_JSON]"):]
            return json.loads(raw_json)
        except Exception:
            return None
    if isinstance(item, dict) and item.get("media_type"):
        return item
    return None


def is_digital_item(item: Dict[str, Any]) -> bool:
    """Returns True if the item is a digital media collectible (photo, video, document)."""
    if not item or not isinstance(item, dict):
        return False
    effect = str(item.get("effect") or "")
    if effect.startswith("[DIGITAL_JSON]"):
        return True
    meta = parse_digital_item_metadata(item)
    if meta:
        return True
    item_type = (item.get("item_type") or "").lower()
    name = (item.get("name") or "").lower()
    if "digital" in item_type or item.get("slot_cost", 1) == 0:
        if any(w in name for w in ["photo", "selfie", "video", "snapshot", "clip", "recording"]):
            return True
    return False


def create_digital_media_item(
    user_id: int,
    contact_name: str,
    media_type: str,
    caption: str,
    subject: str = "",
    tags: Optional[List[str]] = None,
    *,
    contact_npc_id: str = "",
    image_url: str = "",
    image_status: str = "idle",
    session_id: Optional[int] = None,
    character_id: Optional[int] = None,
) -> Optional[int]:
    """
    Creates a collectible digital photo or video in the player's inventory.
    media_type: 'photo', 'nsfw_photo', 'video', 'nsfw_video'
    Takes 0 inventory slots and is tagged as ['misc', 'digital'].
    """
    tag_list = list(tags or ["misc", "digital"])
    if "misc" not in tag_list:
        tag_list.append("misc")
    if "digital" not in tag_list:
        tag_list.append("digital")

    # Clean caption of enclosing brackets / headers
    caption_clean = caption.strip().lstrip("[").rstrip("]").strip()
    for prefix in [
        "Attached Intimate Video:", "Attached Video:",
        "Attached Intimate Photo:", "Attached Photo:",
        "Intimate Video:", "Video:", "Intimate Photo:", "Photo:"
    ]:
        if caption_clean.startswith(prefix):
            caption_clean = caption_clean[len(prefix):].strip()

    # Generate title
    subj_label = f" ({subject.strip()})" if subject and subject.strip() else ""
    if media_type in ("nsfw_video", "intimate_video"):
        item_name = f"🔞 Intimate Video: {contact_name}{subj_label}"
    elif media_type in ("video",):
        item_name = f"📹 Video: {contact_name}{subj_label}"
    elif media_type in ("nsfw_photo", "intimate_photo"):
        item_name = f"🔞 Intimate Photo: {contact_name}{subj_label}"
    else:
        item_name = f"📸 Photo: {contact_name}{subj_label}"

    resolved_status = str(image_status or ("ready" if image_url else "idle"))
    meta = {
        "tags": tag_list,
        "media_type": media_type,
        "contact_name": contact_name,
        "contact_npc_id": str(contact_npc_id or "").strip(),
        "caption": caption_clean,
        "timestamp": time.time(),
        "image_url": str(image_url or ""),
        "image_status": resolved_status,
    }
    if session_id:
        try:
            clean_sid = int(session_id)
            if clean_sid > 0:
                meta["session_id"] = clean_sid
        except (TypeError, ValueError):
            pass
    effect_str = serialize_digital_item_metadata(meta)
    return db.add_item(
        user_id,
        item_name,
        item_type="Misc",
        effect=effect_str,
        slot_cost=0,
        force=True,
        character_id=character_id,
        session_id=session_id,
    )


def update_digital_media_image(
    item_id: int,
    user_id: int | None = None,
    *,
    image_url: Optional[str] = None,
    image_status: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Updates image_url and/or image_status inside a digital media item's [DIGITAL_JSON] metadata."""
    item = db.get_inventory_item_by_id(item_id, user_id=user_id)
    if not item or not is_digital_item(item):
        return None
    meta = dict(parse_digital_item_metadata(item) or {})
    if not meta:
        meta = {
            "tags": ["misc", "digital"],
            "media_type": "photo",
            "contact_name": "Subject",
            "caption": str(item.get("effect") or item.get("name") or ""),
            "timestamp": time.time(),
        }
    if image_url is not None:
        meta["image_url"] = str(image_url)
    if image_status is not None:
        meta["image_status"] = str(image_status)
    elif image_url:
        meta["image_status"] = "ready"
    effect_str = serialize_digital_item_metadata(meta)
    updated = db.update_inventory_item_effect(item_id, effect_str, user_id=user_id)
    if not updated:
        return None
    return {
        "id": item["id"],
        "name": item.get("name", ""),
        "contact_name": meta.get("contact_name") or "Subject",
        "contact_npc_id": meta.get("contact_npc_id") or "",
        "media_type": meta.get("media_type") or "photo",
        "caption": meta.get("caption") or "",
        "timestamp": meta.get("timestamp"),
        "tags": meta.get("tags") or [],
        "image_url": meta.get("image_url") or "",
        "image_status": meta.get("image_status") or ("ready" if meta.get("image_url") else "idle"),
    }


# -----------------------------------------------------------------------------
# DYNAMIC GENRE-BASED NAMING ENGINE
# -----------------------------------------------------------------------------

def normalize_consumable_scenario(genre: str) -> str:
    """Normalizes genre/scenario string to canonical consumable genre key."""
    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        if is_anomalous_incursions_scenario(genre):
            return "anomalous_incursions"
    except Exception:
        pass
    scen = str(genre or "fantasy").lower().strip()
    if any(w in scen for w in ("anomalous_incursions", "urban_anomalies")):
        return "anomalous_incursions"
    if any(w in scen for w in ("steampunk", "clockwork", "victorian", "aether", "boiler")):
        return "steampunk"
    if any(w in scen for w in ("apocalypse", "apocalyptic", "wasteland", "fallout", "rad", "nuclear")):
        return "post_apocalyptic"
    if any(w in scen for w in ("dark_fantasy", "grim", "gothic", "eldritch", "curse", "blood", "horror")):
        return "dark_fantasy"
    if any(w in scen for w in ("cyber", "sci_fi", "scifi", "tech", "space", "future", "corporate")):
        return "cyberpunk"
    if any(w in scen for w in ("school", "drama", "modern", "slice", "academy")):
        return "high_school"
    return "fantasy"




def parse_item_tier(item: Dict[str, Any]) -> int:
    """
    Returns item tier (1: Legendary/Gourmet/Supreme, 2: Superior/Potent/Hearty, 3: Standard/Minor/Lesser).
    """
    # Direct tag check
    if isinstance(item, dict):
        if "tier" in item and isinstance(item["tier"], int) and item["tier"] in (1, 2, 3):
            return item["tier"]
        meta = parse_consumable_metadata(item)
        if meta and "tier" in meta:
            return meta["tier"]

    name = (item.get("name") or "").lower()
    desc = (item.get("description") or item.get("effect") or "").lower()
    combined = f"{name} {desc}"

    # Tier 1 indicators
    t1_keywords = [
        "supreme", "legendary", "mythic", "gourmet", "feast", "ambrosia", "immortality",
        "rebirth", "titan", "dragon", "primordial", "archmage", "divine", "relic", "masterwork",
        "celestial", "elixir of full restore", "music box", "designer outfit"
    ]
    if any(k in combined for k in t1_keywords) or "[tier 1]" in combined or "👑" in combined:
        return 1

    # Tier 2 indicators
    t2_keywords = [
        "potent", "greater", "superior", "hearty", "bento", "delicacy", "fine", "enchanted",
        "elixir of", "haste", "iron skin", "ogre strength", "restorative salve", "roast",
        "stew", "concoction", "silk scarf", "scented candle", "artisanal"
    ]
    if any(k in combined for k in t2_keywords) or "[tier 2]" in combined or "🔷" in combined:
        return 2

    # Default to Tier 3 (Standard / Minor)
    return 3


def is_key_item(item: Dict[str, Any]) -> bool:
    """
    Returns True if the item is a plot-critical Key Item, Quest item, quest-locked MacGuffin, or narrative artifact.
    """
    if not item or not isinstance(item, dict):
        return False
    if bool(item.get("is_quest_locked")):
        return True
    item_type = (item.get("item_type") or "").strip().lower()
    if item_type in ("key item", "quest", "quest item", "narrative artifact", "narrative"):
        return True
    effect = str(item.get("effect") or "").lower()
    if effect.startswith("important narrative item:") or "narrative artifact" in effect or '"is_key_item": true' in effect or '"is_key_item":true' in effect:
        return True
    return False


def is_giftable_item(item: Dict[str, Any]) -> bool:
    """
    Returns True if the item is suitable as a gift for an NPC or companion.
    """
    item_type = (item.get("item_type") or "").lower()
    name = (item.get("name") or "").lower()

    if item_type in (
        "gift", "food", "drink", "consumable", "accessory", "clothing",
        "top", "bottom", "outerwear", "lingerie", "shoes", "gloves", "head", "headwear", "item", "novelty"
    ):
        return True
    gift_keywords = [
        "parfait", "latte", "coffee", "tea", "boba", "cider", "ale", "wine", "soda", "ramune", "smoothie",
        "cake", "bento", "stew", "roast", "apple", "bread",
        "plushie", "charm", "keychain", "music box", "scarf", "ribbon", "perfume", "lingerie", "corset",
        "chocolate", "snack", "candy", "flower", "bouquet", "gift", "pendant", "ring", "amulet",
        "locket", "bracelet", "necklace", "watch", "hairpin", "blouse", "sweater", "cardigan", "dress", "skirt"
    ]
    return any(k in name for k in gift_keywords)


def parse_item_effect(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Parses item metadata into structured gameplay values across 3 tiers.
    Reads explicit tags directly when present.
    """
    # 0. Check digital media items
    if is_digital_item(item):
        d_meta = parse_digital_item_metadata(item) or {}
        return {
            "tier": 3,
            "hp_restore": 0,
            "mp_restore": 0,
            "damage": 0,
            "cure_status": [],
            "inflict_status": [],
            "buffs": {},
            "category": "digital",
            "media_type": d_meta.get("media_type", "photo"),
            "caption": d_meta.get("caption", ""),
            "contact_name": d_meta.get("contact_name", "")
        }

    # 0.5 Check Key Items / Narrative Artifacts
    if is_key_item(item):
        return {
            "tier": 1,
            "hp_restore": 0,
            "mp_restore": 0,
            "damage": 0,
            "cure_status": [],
            "inflict_status": [],
            "buffs": {},
            "category": "key_item"
        }

    # 1. Check structured consumable metadata
    tactical = resolve_tactical_consumable_profile(item)
    raw_meta = parse_consumable_metadata(item)
    if raw_meta:
        norm = normalize_consumable_metadata(raw_meta, item)
        tier = _safe_int(norm.get("tier"), 3)
        hp_val = _safe_int(norm.get("hp_restore"), 0)
        mp_val = _safe_int(norm.get("mp_restore"), 0)
        dmg_val = _safe_int(norm.get("damage"), 0)
        eff_tags_low = {str(t).strip().lower() for t in (norm.get("effect_tags") or ())}
        role = str(norm.get("consumable_role") or "potion").strip().lower()
        cat = "utility"
        if (
            dmg_val > 0
            or role == "throwable"
            or "throwable" in norm.get("purpose_tags", [])
            or tactical["tactical_kind"] in ("smoke_bomb", "flashbang")
        ):
            cat = "throwable"
        elif norm.get("buffs") or tactical["tactical_kind"] == "weapon_coating" or role in ("elixir", "coating"):
            cat = "buff"
        elif mp_val > 0 and hp_val == 0:
            cat = "mana"
        elif hp_val > 0 or tactical["cure_status"]:
            cat = "healing"

        buffs_dict = dict(norm.get("buffs") or {})
        hybrid_restore = bool(
            hp_val > 0 or mp_val > 0 or "healing" in eff_tags_low or "mana_restore" in eff_tags_low
        )
        is_combat_eligible = bool(norm.get("combat_usable", True))
        qb_eligible = bool(
            is_combat_eligible
            and (
                hybrid_restore
                or dmg_val > 0
                or buffs_dict
                or tactical["cure_status"]
                or tactical["inflict_status"]
                or tactical["tactical_kind"] is not None
                or _safe_int(norm.get("temp_hp"), 0) > 0
                or bool(norm.get("ward_cluster"))
                or bool(norm.get("status_res"))
            )
        )

        return {
            "schema_version": 2,
            "tier": tier,
            "consumable_role": role,
            "combat_usable": is_combat_eligible,
            "buff_slot": norm.get("buff_slot"),
            "duration_type": norm.get("duration_type"),
            "duration_value": norm.get("duration_value"),
            "thermal_effect": norm.get("thermal_effect"),
            "narrative_effect": norm.get("narrative_effect"),
            "archetype_id": norm.get("archetype_id"),
            "element": norm.get("element"),
            "damage_type": norm.get("damage_type"),
            "hp_restore": hp_val,
            "mp_restore": mp_val,
            "damage": dmg_val,
            "cure_status": list(tactical["cure_status"]),
            "inflict_status": list(tactical["inflict_status"]),
            "buffs": buffs_dict,
            "category": cat,
            "tactical_kind": tactical["tactical_kind"],
            "vanish_eva_bonus": tactical["vanish_eva_bonus"],
            "weapon_coating": tactical["weapon_coating"],
            "hybrid_restore": hybrid_restore,
            "action_priority": 100 if qb_eligible else 0,
        }

    # 2. Minimal default fallback for unknown un-encoded items
    fb_norm = normalize_consumable_metadata(None, item)
    fb_kind = tactical["tactical_kind"]
    fb_cat = "throwable" if fb_kind in ("smoke_bomb", "flashbang") else ("buff" if fb_kind == "weapon_coating" else "utility")
    fb_qb = bool(fb_norm.get("combat_usable")) and (fb_kind is not None or bool(tactical["cure_status"]))
    return {
        "schema_version": 2,
        "tier": parse_item_tier(item),
        "consumable_role": fb_norm.get("consumable_role"),
        "combat_usable": bool(fb_norm.get("combat_usable")),
        "buff_slot": fb_norm.get("buff_slot"),
        "duration_type": fb_norm.get("duration_type"),
        "duration_value": fb_norm.get("duration_value"),
        "thermal_effect": fb_norm.get("thermal_effect"),
        "narrative_effect": fb_norm.get("narrative_effect"),
        "hp_restore": 0,
        "mp_restore": 0,
        "damage": 0,
        "cure_status": list(tactical["cure_status"]),
        "inflict_status": list(tactical["inflict_status"]),
        "buffs": {},
        "category": fb_cat,
        "tactical_kind": fb_kind,
        "vanish_eva_bonus": tactical["vanish_eva_bonus"],
        "weapon_coating": tactical["weapon_coating"],
        "hybrid_restore": False,
        "action_priority": 100 if fb_qb else 0,
    }


_HOSTILE_COVERT_KEYWORDS = (
    "sleep",
    "sleeping",
    "sedative",
    "tranquil",
    "poison",
    "toxin",
    "venom",
    "paralyz",
    "chloroform",
    "aphrodisiac",
    "love potion",
    "truth serum",
    "drugged",
    "spiked",
    "smoke bomb",
    "flashbang",
    "grenade",
    "acid flask",
    "firebomb",
)

_NARRATIVE_CONSUMABLE_KEYWORDS = (
    "tea",
    "coffee",
    "latte",
    "boba",
    "wine",
    "ale",
    "beer",
    "sake",
    "cider",
    "whiskey",
    "cocktail",
    "snack",
    "bento",
    "meal",
    "cake",
    "chocolate",
    "candy",
    "perfume",
    "incense",
    "aphrodisiac",
    "draught",
    "sedative",
    "sleeping",
    "love potion",
    "truth serum",
    "pheromone",
)

_NON_CONSUMABLE_TYPES = {
    "weapon",
    "armor",
    "shield",
    "accessory",
    "helmet",
    "head",
    "headwear",
    "boots",
    "shoes",
    "gloves",
    "ring",
    "amulet",
    "cloak",
    "clothing",
    "top",
    "bottom",
    "outerwear",
    "lingerie",
    "bra",
    "underwear",
    "misc",
    "gift",
    "novelty",
    "key item",
    "quest",
    "quest item",
    "narrative artifact",
    "narrative",
    "spellbook",
}

_CONSUMABLE_TYPES = {
    "potion",
    "consumable",
    "food",
    "drink",
    "remedy",
    "tonic",
    "scroll",
    "elixir",
    "throwable",
    "tactical",
    "coating",
    "venom",
    "oil",
}

_NON_COMBAT_QUICK_BELT_ROLES = frozenset({"food", "drink", "narrative"})
_OOC_COVERT_NARRATIVE_EFFECTS = frozenset({
    "covert_toxin",
    "sleeping_draught",
    "truth_serum",
    "sedative",
    "aphrodisiac",
    "aphrodisiac_elixir",
    "pheromone",
    "pheromone_perfume",
    "massage_oil",
    "warming_massage_oil",
})
_COMBAT_QUICK_BELT_ROLES = frozenset({"potion", "remedy", "elixir", "coating", "throwable", "tactical"})


_EXPLICIT_CONSUMABLE_NAME_KWS = (
    "potion",
    "elixir",
    "tonic",
    "draught",
    "remedy",
    "aphrodisiac",
    "sedative",
    "venom",
    "coating",
    "bomb",
    "grenade",
    "flashbang",
)


def _is_obviously_non_consumable_item(item_dict: Mapping[str, Any]) -> bool:
    if bool(item_dict.get("equipped")) or is_key_item(dict(item_dict)) or is_digital_item(dict(item_dict)):
        return True
    item_type_low = str(item_dict.get("item_type") or item_dict.get("type") or "").strip().lower()
    eff_raw = str(item_dict.get("effect") or "").strip()
    if item_type_low == "spellbook" or eff_raw.startswith("[SPELLBOOK_JSON]"):
        return True
    if eff_raw.startswith(("[GEAR_JSON]", "[ITEM_JSON]")) and item_type_low not in _CONSUMABLE_TYPES:
        return True
    if item_type_low and item_type_low not in _CONSUMABLE_TYPES:
        if parse_consumable_metadata(item_dict) is not None:
            return False
        if item_type_low in _NON_CONSUMABLE_TYPES and item_type_low != "misc":
            return True
        name_low = str(item_dict.get("name") or "").strip().lower()
        if not any(kw in name_low for kw in _EXPLICIT_CONSUMABLE_NAME_KWS):
            return True
    return False


def is_combat_quick_belt_consumable(item: Mapping[str, Any]) -> bool:
    """Option 1 Quick-Belt gate: True only for combat-usable potions, remedies, elixirs, coatings, blade venom, and throwables."""
    if not isinstance(item, Mapping):
        return False
    if _is_obviously_non_consumable_item(item):
        return False
    norm = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    role = str(norm.get("consumable_role") or "").strip().lower()
    narr_eff = str(norm.get("narrative_effect") or "").strip().lower()
    if role in _NON_COMBAT_QUICK_BELT_ROLES:
        return False
    if narr_eff in _OOC_COVERT_NARRATIVE_EFFECTS:
        return False
    if norm.get("combat_usable") is False:
        return False
    if role in _COMBAT_QUICK_BELT_ROLES:
        return True
    if role == "covert":
        return bool(
            narr_eff == "blade_venom"
            or str(norm.get("tactical_kind") or "").strip().lower() in ("weapon_coating", "smoke_bomb", "flashbang")
        )
    return False


def can_share_consumable(item: Mapping[str, Any]) -> bool:
    """Return True when the item is a shareable Food or Drink consumable."""
    if not isinstance(item, Mapping):
        return False
    if _is_obviously_non_consumable_item(item):
        return False
    norm = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    return str(norm.get("consumable_role") or "").strip().lower() in ("food", "drink")


def canonicalize_quick_belt_pin_key(item: Mapping[str, Any]) -> str:
    """Return canonical Quick-Belt pin key: `archetype_id` when present, else normalized `name|item_type`."""
    if not isinstance(item, Mapping):
        return ""
    meta = parse_consumable_metadata(item) or {}
    arch_id = str(item.get("archetype_id") or meta.get("archetype_id") or "").strip().lower()
    if arch_id:
        return arch_id
    norm_name = " ".join(str(item.get("name") or "").strip().lower().split())
    norm_type = " ".join(str(item.get("item_type") or item.get("type") or "").strip().lower().split())
    if not norm_name and not norm_type:
        return ""
    return f"{norm_name}|{norm_type}"


_BENIGN_INFLICT_STATUSES = frozenset({
    "scent-masked",
    "pheromone aura",
    "relaxed & warm",
})

_COVERT_NARRATIVE_EFFECTS = frozenset({
    "truth_serum",
    "sleeping_draught",
    "covert_toxin",
    "blade_venom",
    "aphrodisiac_elixir",
})


def is_hostile_or_covert_consumable(item: Dict[str, Any]) -> bool:
    """Returns True if using this consumable on an NPC is hostile, harmful, sedative, or covert."""
    if not item or not isinstance(item, dict):
        return False
    if bool(item.get("equipped")) or is_key_item(item) or is_digital_item(item):
        return False

    parsed = parse_item_effect(item)
    meta = parse_consumable_metadata(item) or {}
    role = str(meta.get("consumable_role") or parsed.get("consumable_role") or "").strip().lower()
    arch_id = str(meta.get("archetype_id") or parsed.get("archetype_id") or "").strip().lower()
    narr_eff = str(meta.get("narrative_effect") or parsed.get("narrative_effect") or "").strip().lower()
    purpose_tags = [str(p).lower() for p in (meta.get("purpose_tags") or [])]
    effect_tags = [str(e).lower() for e in (meta.get("effect_tags") or [])]

    if int(parsed.get("damage", 0) or 0) > 0:
        return True
    if any(str(s).strip().lower() not in _BENIGN_INFLICT_STATUSES for s in (parsed.get("inflict_status") or ())):
        return True
    if role == "covert" or narr_eff in _COVERT_NARRATIVE_EFFECTS:
        return True
    if "throwable" in purpose_tags or "debuff" in purpose_tags or "covert" in purpose_tags:
        return True
    if any(t in {"explosive_fire", "corrosive_acid", "toxic_cloud", "paralyze", "sleep"} for t in effect_tags):
        return True

    # Standard elemental weapon coatings (e.g. Venom-Bio Weapon Oil) are benign combat buffs, not covert poisons.
    if arch_id == "weapon_coating" and not narr_eff:
        return False

    eff_text = str(meta.get("effect_desc") or "") if meta else str(item.get("effect", ""))
    combined = f"{item.get('name', '')} {eff_text} {item.get('description', '')}".lower()
    # Ignore cure/antidote phrases such as "Antidote for Poison" or "Cleanses Poisoned, Corroded, Acid".
    combined = re.sub(r"\b(?:cure[sd]?|cleans(?:e|es|ed)|antidote\s+for)\s+[^.;\n]+", " ", combined)
    return any(kw in combined for kw in _HOSTILE_COVERT_KEYWORDS)


def classify_consumable_usage_mode(item: Dict[str, Any]) -> str:
    """
    Classifies an inventory item's out-of-combat consumable usage mode:
      - 'non_consumable': weapons, armor, key items, digital media, spellbooks, gifts
      - 'throwable': offensive/damage consumables (always consumes a turn / combat throw)
      - 'mechanical': pure HP/MP/cure/combat stat buffs (instant Quick Use on self/party)
      - 'narrative': social/story consumables with zero mechanical combat delta (always consumes a turn)
      - 'hybrid': both mechanical stats and narrative/social effects (prompts Quick Use vs Use in Story)
    """
    if not item or not isinstance(item, dict):
        return "non_consumable"

    item_type = str(item.get("item_type") or item.get("type") or "").strip().lower()
    name_low = str(item.get("name") or "").strip().lower()
    eff_raw = str(item.get("effect") or "").strip()
    eff_low = eff_raw.lower()

    if is_key_item(item) or is_digital_item(item):
        return "non_consumable"
    from mechanics.items.seasonal_badges import can_item_dry_wet

    if can_item_dry_wet(item):
        return "mechanical"
    if (
        item_type == "spellbook"
        or eff_raw.startswith("[SPELLBOOK_JSON]")
        or any(name_low.startswith(p) for p in ("spellbook:", "grimoire:", "tome:", "datapad:", "schematic:"))
    ):
        return "non_consumable"
    if eff_raw.startswith(("[GEAR_JSON]", "[ITEM_JSON]")) and item_type not in _CONSUMABLE_TYPES:
        return "non_consumable"
    if item_type in _NON_CONSUMABLE_TYPES and item_type not in _CONSUMABLE_TYPES:
        # Fallback for misc items explicitly described as potions/tonics/elixirs
        if not any(kw in name_low for kw in ("potion", "elixir", "tonic", "draught", "remedy", "aphrodisiac", "sedative")):
            return "non_consumable"

    meta = parse_consumable_metadata(item) or {}
    parsed = parse_item_effect(item)
    purpose_tags = [str(p).lower() for p in (meta.get("purpose_tags") or [])]
    effect_tags = [str(e).lower() for e in (meta.get("effect_tags") or [])]
    taste_tags = [str(t).lower() for t in (meta.get("taste_tags") or [])]

    if (
        int(parsed.get("damage", 0) or 0) > 0
        or "throwable" in purpose_tags
        or parsed.get("tactical_kind") in ("smoke_bomb", "flashbang")
        or any(t in {"explosive_fire", "corrosive_acid", "toxic_cloud", "smoke_bomb", "flashbang"} for t in effect_tags)
    ):
        return "throwable"

    meta_tags = {
        str(t).strip().lower()
        for t in (list(meta.get("tags") or ()) + list(item.get("tags") or ()))
        if str(t).strip()
    }
    mystery_kind = str(meta.get("mystery_kind") or item.get("mystery_kind") or "").strip().lower()
    probe_text = f"{name_low} {eff_low}"
    is_omikuji_slip = "omikuji" in probe_text or "omikuji" in meta_tags
    is_mystery_festival = (
        mystery_kind in {"angpao", "painted_renewal_egg"}
        or "angpao" in name_low
        or "renewal egg" in name_low
    )
    clears_weather_flag = (
        bool(meta.get("clears_wet") or meta.get("clears_thermal") or item.get("clears_wet") or item.get("clears_thermal"))
        or bool({"clears_wet", "clears_thermal"} & meta_tags)
        or any(
            kw in probe_text
            for kw in (
                "kakigori",
                "mulled wine",
                "onsen milk",
                "hand-warmer",
                "hand warmer",
                "hearth cocoa",
                "cooling mint",
                "scent-suppressant",
                "scent suppressant",
            )
        )
    )

    buffs = parsed.get("buffs") if isinstance(parsed.get("buffs"), dict) else {}
    mech_buff_keys = {"atk_pct", "dr", "dt", "eva", "atk", "def", "mdef", "matk", "str", "agi", "end", "per", "int", "luk"}
    has_mech = bool(
        int(parsed.get("hp_restore", 0) or 0) > 0
        or int(parsed.get("mp_restore", 0) or 0) > 0
        or bool(parsed.get("cure_status"))
        or parsed.get("tactical_kind") == "weapon_coating"
        or any(k in buffs for k in mech_buff_keys)
        or is_mystery_festival
        or is_omikuji_slip
        or clears_weather_flag
    )
    if not has_mech and eff_raw and not eff_raw.startswith("["):
        if re.search(r"(?:heal|restor(?:e|es)|\+|cure)\w*\s*\d*\s*(?:hp|mp|health|mana|poison|bleed|burn)", eff_low):
            has_mech = True

    has_narrative = bool(
        taste_tags
        or item_type in {"food", "drink"}
        or "morale_boost" in effect_tags
        or "charisma_buff" in effect_tags
        or "cha" in buffs
        or "alcohol" in taste_tags
        or is_hostile_or_covert_consumable(item)
        or any(kw in f"{name_low} {eff_low}" for kw in _NARRATIVE_CONSUMABLE_KEYWORDS)
    )

    if not has_mech and not has_narrative:
        if item_type in _CONSUMABLE_TYPES or any(
            kw in name_low for kw in ("potion", "elixir", "tonic", "draught", "remedy", "snack", "bread", "ration", "tea", "perfume")
        ):
            return "narrative"
        return "non_consumable"

    if has_mech and has_narrative:
        return "hybrid"
    if has_mech:
        return "mechanical"
    return "narrative"


