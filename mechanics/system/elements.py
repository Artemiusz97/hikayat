"""Canonical elemental & damage taxonomy, symmetric aliases, genre skins, wards, and combat reactions.

Shared Layer-2 primitive module under ``mechanics/system/`` with zero imports from
``combat/``, ``items/``, ``magic/``, ``world/``, ``db/``, ``services/``, ``api/``, or ``fastapi``.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

CANONICAL_CHANNELS: tuple[str, ...] = ("physical", "ballistic", "explosive", "energy")
PRIMAL_ELEMENTS: tuple[str, ...] = ("fire", "water", "wind", "earth")
REFINED_ELEMENTS: tuple[str, ...] = ("ice", "electric", "bio")
METAPHYSICAL_ELEMENTS: tuple[str, ...] = ("arcane", "holy", "dark", "psychic")
CANONICAL_ELEMENTS: tuple[str, ...] = PRIMAL_ELEMENTS + REFINED_ELEMENTS + METAPHYSICAL_ELEMENTS
ALL_CANONICAL_DAMAGE_TYPES: tuple[str, ...] = CANONICAL_CHANNELS + CANONICAL_ELEMENTS
CANONICAL_ENCHANT_THEMES: tuple[str, ...] = CANONICAL_ELEMENTS + ("defense", "agility")

_ANOMALOUS_NATIVE_ELEMENTS: frozenset[str] = frozenset({
    "fire", "water", "wind", "earth", "ice", "electric", "bio", "physical", "aether",
    "holy", "dark", "psychic",
})
_ANOMALOUS_AETHER_GROUP: frozenset[str] = frozenset({"arcane"})
_ANOMALOUS_GEAR_9_ELEMENTS: frozenset[str] = frozenset({
    "fire", "water", "wind", "earth", "ice", "electric", "bio", "physical", "aether",
})
_ANOMALOUS_GEAR_AETHER_GROUP: frozenset[str] = frozenset({"arcane", "holy", "dark", "psychic"})
_ANOMALOUS_PHYSICAL_GROUP: frozenset[str] = frozenset({"physical", "ballistic", "explosive", "energy"})

GROUPED_WARD_CLUSTERS: dict[str, tuple[str, ...]] = {
    "thermal_ward": ("fire", "ice"),
    "storm_ward": ("wind", "electric"),
    "terra_ward": ("earth", "water"),
    "hazard_ward": ("bio",),
    "astral_ward": ("arcane", "holy", "dark", "psychic"),
}

THEME_SYNONYMS: dict[str, str] = {
    "shock": "electric",
    "lightning": "electric",
    "arc": "electric",
    "poison": "bio",
    "venom": "bio",
    "toxic": "bio",
    "acid": "bio",
    "frost": "ice",
    "flame": "fire",
    "aether": "arcane",
    "shadow": "dark",
    "radiant": "holy",
    "psionic": "psychic",
    "mental": "psychic",
    "mind": "psychic",
    "cognito": "psychic",
    "neural": "psychic",
}

ELEMENT_SIGNATURE_AILMENTS: dict[str, str] = {
    "fire": "Burned",
    "water": "Soaked",
    "wind": "Disoriented",
    "earth": "Staggered",
    "ice": "Chilled",
    "electric": "Shocked",
    "bio": "Poisoned",
    "arcane": "Disrupted",
    "holy": "Exposed",
    "dark": "Weakened",
    "psychic": "Confused",
}

# Canonical equivalence groups derived once into symmetric alias sets and canonical lookup maps.
# Physical melee sub-forms (slash/thrust/blunt) keep separate alias sets below so armor/weakness
# checks never conflate slash vs. thrust vs. blunt, while resolve_canonical_element() maps all of
# them onto the canonical "physical" channel.
_EQUIVALENCE_GROUPS: dict[str, tuple[str, ...]] = {
    "fire": ("fire", "flame", "burn", "heat"),
    "water": ("water", "aqua", "hydro", "tidal", "ocean", "torrent", "rain"),
    "wind": ("wind", "air", "gale", "tempest", "aero", "zephyr", "cyclone", "breeze", "thunder"),
    "earth": ("earth", "stone", "rock", "terra", "geomantic", "boulder", "ground"),
    "ice": ("ice", "cold", "frost", "chill", "cryo"),
    "electric": ("electric", "shock", "lightning", "electricity", "arc", "emp"),
    "bio": ("bio", "poison", "toxic", "venom", "acid", "corrosive", "spore"),
    "arcane": ("arcane", "aether", "magical", "sorcery", "force", "hume", "rift"),
    "holy": ("holy", "radiant", "divine", "sacred", "light"),
    "dark": ("dark", "shadow", "necrotic", "void", "umbral", "evil"),
    "psychic": ("psychic", "psionic", "mental", "mind", "cognito", "neural"),
    "energy": ("energy", "plasma", "laser", "ion"),
    "ballistic": ("ballistic", "ranged", "shot", "bullet", "arrow", "bolt"),
    "explosive": ("explosive", "blast", "concussive"),
    "physical": ("physical",),
}

_PHYSICAL_SUBFORM_GROUPS: dict[str, tuple[str, ...]] = {
    "slash": ("slash", "slashing", "hack"),
    "thrust": ("thrust", "pierce", "piercing", "stabbing"),
    "blunt": ("blunt", "strike", "crush", "crushing", "slam", "bludgeoning"),
}

_ALIAS_TO_CANONICAL: dict[str, str] = {}
DAMAGE_TYPE_ALIASES: dict[str, set[str]] = {}

for _canon, _members in _EQUIVALENCE_GROUPS.items():
    _member_set = set(_members)
    for _member in _members:
        _ALIAS_TO_CANONICAL[_member] = _canon
        DAMAGE_TYPE_ALIASES[_member] = set(_member_set)

for _subform, _members in _PHYSICAL_SUBFORM_GROUPS.items():
    _member_set = set(_members)
    for _member in _members:
        _ALIAS_TO_CANONICAL[_member] = "physical"
        DAMAGE_TYPE_ALIASES[_member] = set(_member_set)

_PSYCHIC_AFFINITIES: dict[str, float] = {
    "magic_robe": 0.70,
    "plate": 1.00,
    "power_armor": 1.00,
    "composite": 1.00,
    "ceramic": 1.00,
    "chainmail": 1.00,
    "kevlar": 1.00,
    "leather": 1.00,
    "unarmored": 1.00,
    "clothes": 1.00,
}

_ELECTRIC_AFFINITIES: dict[str, float] = {
    "plate": 1.40,
    "chainmail": 1.30,
    "magic_robe": 0.60,
    "power_armor": 1.30,
    "unarmored": 1.10,
}

_BIO_AFFINITIES: dict[str, float] = {
    "plate": 0.70,
    "power_armor": 0.50,
    "unarmored": 1.40,
    "clothes": 1.40,
    "magic_robe": 1.00,
}

_ARCANE_AFFINITIES: dict[str, float] = {
    "magic_robe": 0.60,
    "leather": 1.00,
    "chainmail": 1.00,
    "plate": 1.10,
    "unarmored": 1.20,
}

_RANGED_AFFINITIES: dict[str, float] = {
    "kevlar": 0.70,
    "plate": 0.75,
    "composite": 0.70,
    "magic_robe": 1.30,
    "unarmored": 1.30,
    "clothes": 1.30,
    "chainmail": 0.80,
    "leather": 0.90,
}

TYPE_AFFINITIES: dict[str, dict[str, float]] = {
    "slash": {
        "plate": 0.70, "chainmail": 0.70, "ceramic": 0.75, "composite": 0.75,
        "magic_robe": 1.30, "unarmored": 1.30, "clothes": 1.30, "leather": 1.00, "kevlar": 1.00,
    },
    "thrust": {
        "chainmail": 1.30, "leather": 1.15, "plate": 0.80, "composite": 0.80,
        "magic_robe": 1.20, "unarmored": 1.20, "clothes": 1.20, "ceramic": 0.85,
    },
    "hack": {
        "plate": 1.20, "chainmail": 1.30, "leather": 1.10, "composite": 1.10,
        "magic_robe": 1.15, "unarmored": 1.20, "clothes": 1.20,
    },
    "blunt": {
        "plate": 1.20, "chainmail": 1.30, "ceramic": 1.25, "composite": 1.15,
        "magic_robe": 1.00, "unarmored": 1.10, "clothes": 1.10, "leather": 1.10,
    },
    "physical": {
        "plate": 0.85, "chainmail": 0.90, "ceramic": 0.85, "composite": 0.85,
        "power_armor": 0.80, "kevlar": 0.95, "leather": 1.00,
        "magic_robe": 1.20, "unarmored": 1.20, "clothes": 1.20,
    },
    "ranged": dict(_RANGED_AFFINITIES),
    "ballistic": dict(_RANGED_AFFINITIES),
    "explosive": {
        "power_armor": 0.80, "composite": 0.75, "unarmored": 1.40,
        "magic_robe": 1.40, "clothes": 1.40, "leather": 1.25,
    },
    "magical": dict(_ARCANE_AFFINITIES),
    "arcane": dict(_ARCANE_AFFINITIES),
    "shock": dict(_ELECTRIC_AFFINITIES),
    "lightning": dict(_ELECTRIC_AFFINITIES),
    "electric": dict(_ELECTRIC_AFFINITIES),
    "fire": {
        "leather": 1.25, "magic_robe": 0.60, "unarmored": 1.30, "clothes": 1.30, "plate": 0.90,
    },
    "ice": {
        "leather": 0.85, "magic_robe": 0.65, "plate": 1.20, "unarmored": 1.20,
    },
    "water": {
        "magic_robe": 0.70, "plate": 1.10, "unarmored": 1.10,
    },
    "earth": {
        "magic_robe": 1.10, "plate": 0.80, "chainmail": 0.90, "unarmored": 1.20,
    },
    "wind": {
        "magic_robe": 0.70, "plate": 0.80, "leather": 1.10, "unarmored": 1.20,
    },
    "poison": dict(_BIO_AFFINITIES),
    "bio": dict(_BIO_AFFINITIES),
    "holy": {
        "magic_robe": 0.60, "unarmored": 1.10, "plate": 0.90,
    },
    "dark": {
        "magic_robe": 0.60, "plate": 1.20, "unarmored": 1.20,
    },
    "psychic": dict(_PSYCHIC_AFFINITIES),
    "energy": {
        "power_armor": 0.80, "composite": 0.80, "magic_robe": 0.70, "ceramic": 0.80,
    },
    "aether": {
        "magic_robe": 0.85, "plate": 1.15, "power_armor": 1.15, "unarmored": 1.15,
    },
}

_STATUS_BRACKET_RE = re.compile(r"\s*\[.*?\]")
_SOAKED_ALIASES: frozenset[str] = frozenset({"soaked", "drenched", "wet"})
_BURNED_ALIASES: frozenset[str] = frozenset({"burn", "burned", "ignite", "ignited"})
_POISONED_ALIASES: frozenset[str] = frozenset({"poison", "poisoned", "venom"})
_FROZEN_ALIASES: frozenset[str] = frozenset({"frozen", "deep freeze"})
_CHILLED_ALIASES: frozenset[str] = frozenset({"chilled", "cryo chill", "marrow frost"})

_GENRE_DISPLAY_SKINS: dict[str, dict[str, str]] = {
    "electric": {
        "fantasy": "elements.lightning",
        "steampunk": "elements.lightning",
        "anomalous_incursions": "elements.electric",
        "sci_fi": "elements.arc_emp",
        "cyberpunk": "elements.arc_emp",
        "post_apoc": "elements.arc_emp",
    },
    "bio": {
        "fantasy": "elements.poison",
        "steampunk": "elements.poison",
        "anomalous_incursions": "elements.bio",
        "sci_fi": "elements.toxin",
        "cyberpunk": "elements.toxin",
        "post_apoc": "elements.toxin",
    },
    "arcane": {
        "anomalous_incursions": "elements.aether",
        "default": "elements.arcane",
    },
    "psychic": {
        "anomalous_incursions": "elements.cognito",
        "cyberpunk": "elements.neural",
        "sci_fi": "elements.neural",
        "default": "elements.psychic",
    },
    "ice": {
        "fantasy": "elements.frost",
        "steampunk": "elements.frost",
        "anomalous_incursions": "elements.ice",
        "sci_fi": "elements.cryo",
        "cyberpunk": "elements.cryo",
        "post_apoc": "elements.cryo",
    },
    "wind": {
        "default": "elements.wind",
    },
}


def resolve_canonical_element(raw: str | None) -> str:
    """Resolve any damage/element alias onto one of the 15 canonical keys."""
    if raw is None:
        return "physical"
    cleaned = str(raw).strip().lower()
    if not cleaned:
        return "physical"
    return _ALIAS_TO_CANONICAL.get(cleaned, cleaned)


def resolve_attack_subtype(raw: str | None) -> str | None:
    """Resolve physical weapon attack sub-form preserving slash/hack/thrust/blunt matchups."""
    if raw is None:
        return None
    cleaned = str(raw).strip().lower()
    if not cleaned:
        return None
    if cleaned == "hack":
        return "hack"
    for subform, members in _PHYSICAL_SUBFORM_GROUPS.items():
        if cleaned in members:
            return subform
    return None


def get_damage_type_aliases(dmg_type: str) -> set[str]:
    """Return a symmetric copy of equivalent damage/attack type names."""
    if not dmg_type:
        return set()
    dt = str(dmg_type).strip().lower()
    if not dt:
        return set()
    return set(DAMAGE_TYPE_ALIASES.get(dt, {dt}))


def matches_damage_type(tag_list: Sequence[str], *incoming_types: str) -> bool:
    """Return True if any incoming damage/attack type matches any tag in tag_list via symmetric aliases."""
    if not tag_list:
        return False
    target_tags = {str(t).strip().lower() for t in tag_list if t}
    if not target_tags:
        return False
    for inc in incoming_types:
        if not inc:
            continue
        if target_tags & get_damage_type_aliases(inc):
            return True
    return False


def is_elemental_type(dmg_type: str) -> bool:
    """Return True for the 11 Primal/Refined/Metaphysical elements plus tech channel 'energy'."""
    if not dmg_type:
        return False
    canon = resolve_canonical_element(dmg_type)
    return canon in CANONICAL_ELEMENTS or canon == "energy"


def is_elemental_or_metaphysical(dmg_type: str) -> bool:
    """Return True strictly for the 11 Primal/Refined/Metaphysical elements using the magic_dt baseline."""
    if not dmg_type:
        return False
    return resolve_canonical_element(dmg_type) in CANONICAL_ELEMENTS


def map_element_to_anomalous_domain(dmg_type: str) -> str:
    """Bridge canonical damage/element keys onto Anomalous Incursions' 12-attribute domain keys."""
    canon = resolve_canonical_element(dmg_type)
    if canon in _ANOMALOUS_AETHER_GROUP:
        return "aether"
    if canon in _ANOMALOUS_PHYSICAL_GROUP:
        return "physical"
    if canon in _ANOMALOUS_NATIVE_ELEMENTS:
        return canon
    return canon


def map_element_to_anomalous_stability(dmg_type: str) -> str:
    """Map an incoming damage type onto its Anomalous Stability Weakness shred attribute."""
    return map_element_to_anomalous_domain(dmg_type)


def resolve_theme_key(raw: str | None) -> str | None:
    """Resolve a canonical enchantment theme or legacy synonym onto ``CANONICAL_ENCHANT_THEMES``."""
    if not raw:
        return None
    key = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    if not key:
        return None
    mapped = THEME_SYNONYMS.get(key, key)
    return mapped if mapped in CANONICAL_ENCHANT_THEMES else None


def resolve_anomalous_element_key(raw: str | None) -> str | None:
    """Resolve an element, theme, or alias onto one of the 9 Anomalous gear domain elements."""
    if not raw:
        return None
    key = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    if not key:
        return None
    if key in _ANOMALOUS_GEAR_9_ELEMENTS:
        return key
    theme_mapped = THEME_SYNONYMS.get(key, key)
    canon = resolve_canonical_element(theme_mapped)
    if canon in _ANOMALOUS_GEAR_AETHER_GROUP:
        return "aether"
    mapped = map_element_to_anomalous_domain(theme_mapped)
    return mapped if mapped in _ANOMALOUS_GEAR_9_ELEMENTS else None


def _normalize_genre_skin_bucket(scenario: dict[str, Any] | str | None) -> str:
    if isinstance(scenario, Mapping):
        raw = str(
            scenario.get("key")
            or scenario.get("id")
            or scenario.get("genre")
            or scenario.get("scenario")
            or ""
        ).strip().lower()
    else:
        raw = str(scenario or "").strip().lower()
    if "anomalous" in raw:
        return "anomalous_incursions"
    if "cyber" in raw:
        return "cyberpunk"
    if any(tok in raw for tok in ("sci_fi", "scifi", "space")):
        return "sci_fi"
    if any(tok in raw for tok in ("post_apoc", "nuclear", "wasteland", "fallout")):
        return "post_apoc"
    if any(tok in raw for tok in ("steampunk", "clockwork", "victorian")):
        return "steampunk"
    return "fantasy"


def get_element_display_key(canonical_elem: str, scenario: dict[str, Any] | str | None) -> str:
    """Return the genre-aware localization key suffix for a canonical element or damage channel."""
    canon = resolve_canonical_element(canonical_elem)
    bucket = _normalize_genre_skin_bucket(scenario)
    skins = _GENRE_DISPLAY_SKINS.get(canon)
    if skins:
        return skins.get(bucket) or skins.get("default") or f"elements.{canon}"
    return f"elements.{canon}"


def _extract_status_entries(active_statuses: Sequence[Any]) -> list[tuple[str, str]]:
    parsed: list[tuple[str, str]] = []
    for entry in active_statuses or ():
        if isinstance(entry, Mapping):
            raw_name = str(entry.get("name") or (entry.get("metadata") or {}).get("raw_tag") or "").strip()
            src = str(entry.get("source") or "").strip().lower()
        else:
            raw_name = str(entry or "").strip()
            src = ""
        if not raw_name:
            continue
        clean = _STATUS_BRACKET_RE.sub("", raw_name).strip().lower().replace("_", " ")
        clean = re.sub(r"\s+", " ", clean)
        if clean:
            parsed.append((clean, src))
    return parsed


def resolve_elemental_status_reaction(
    active_statuses: Sequence[Any],
    incoming_damage_type: str,
    hit_damage: int,
    *,
    attack_subtype: str | None = None,
    weather_applies_wet: bool = False,
) -> dict[str, Any] | None:
    """Resolve at most one deterministic elemental status reaction for a landing hit."""
    entries = _extract_status_entries(active_statuses)
    canon_elem = resolve_canonical_element(incoming_damage_type)
    eff_subtype = resolve_attack_subtype(attack_subtype) or resolve_attack_subtype(incoming_damage_type)
    dmg = max(0, int(hit_damage or 0))

    soaked_matches = [item for item in entries if item[0] in _SOAKED_ALIASES]
    has_soaked = bool(soaked_matches) or bool(weather_applies_wet)
    weather_preserves_soaked = bool(weather_applies_wet) or (
        bool(soaked_matches) and all(src == "weather" for _, src in soaked_matches)
    )

    if has_soaked and canon_elem == "electric":
        return {
            "reaction_id": "conductive_surge",
            "bonus_damage": int(round(dmg * 0.25)),
            "bonus_stability_shred_pct": 0.0,
            "apply_status": "Staggered [1 turn]",
            "consume_status": None if weather_preserves_soaked else "Soaked",
            "preserve_if_weather": True,
            "log_key": "combat.reaction.conductive_surge",
        }

    if has_soaked and canon_elem == "ice":
        return {
            "reaction_id": "flash_freeze",
            "bonus_damage": 0,
            "bonus_stability_shred_pct": 0.0,
            "apply_status": "Frozen [1 turn]",
            "consume_status": None if weather_preserves_soaked else "Soaked",
            "preserve_if_weather": True,
            "log_key": "combat.reaction.flash_freeze",
        }

    has_burned = any(name in _BURNED_ALIASES for name, _ in entries)
    if has_burned and canon_elem == "water":
        return {
            "reaction_id": "steam_burst",
            "bonus_damage": 0,
            "bonus_stability_shred_pct": 0.0,
            "apply_status": "Disoriented [1 turn]",
            "consume_status": "Burned",
            "preserve_if_weather": False,
            "log_key": "combat.reaction.steam_burst",
        }

    has_poisoned = any(name in _POISONED_ALIASES for name, _ in entries)
    if has_poisoned and canon_elem == "fire":
        return {
            "reaction_id": "volatile_ignite",
            "bonus_damage": max(4, round(dmg * 0.15)),
            "bonus_stability_shred_pct": 0.0,
            "apply_status": "Burned [2 turns]",
            "consume_status": "Poisoned",
            "preserve_if_weather": False,
            "log_key": "combat.reaction.volatile_ignite",
        }

    has_frozen = any(name in _FROZEN_ALIASES for name, _ in entries)
    has_chilled = any(name in _CHILLED_ALIASES for name, _ in entries)
    if (has_frozen or has_chilled) and (canon_elem == "earth" or eff_subtype == "blunt"):
        return {
            "reaction_id": "shatter",
            "bonus_damage": int(round(dmg * 0.25)),
            "bonus_stability_shred_pct": 0.20,
            "apply_status": None,
            "consume_status": "Frozen" if has_frozen else "Chilled",
            "preserve_if_weather": False,
            "log_key": "combat.reaction.shatter",
        }

    return None


__all__ = [
    "ALL_CANONICAL_DAMAGE_TYPES",
    "CANONICAL_CHANNELS",
    "CANONICAL_ELEMENTS",
    "CANONICAL_ENCHANT_THEMES",
    "DAMAGE_TYPE_ALIASES",
    "ELEMENT_SIGNATURE_AILMENTS",
    "GROUPED_WARD_CLUSTERS",
    "METAPHYSICAL_ELEMENTS",
    "PRIMAL_ELEMENTS",
    "REFINED_ELEMENTS",
    "THEME_SYNONYMS",
    "TYPE_AFFINITIES",
    "get_damage_type_aliases",
    "get_element_display_key",
    "is_elemental_or_metaphysical",
    "is_elemental_type",
    "map_element_to_anomalous_domain",
    "map_element_to_anomalous_stability",
    "matches_damage_type",
    "resolve_anomalous_element_key",
    "resolve_attack_subtype",
    "resolve_canonical_element",
    "resolve_elemental_status_reaction",
    "resolve_theme_key",
]
