"""Pure Layer-2 Equipment Slot Engine: canonical groups, gating, locks, auto-swap, uniqueness, and migration."""
from __future__ import annotations

import importlib
import importlib.util
import json
import re
import sys
from typing import Any, Mapping, Sequence

from content.character_data import EQUIPMENT_SLOTS
from content.scenario_data import is_non_combat_scenario, is_nsfw_scenario
from mechanics.characters.persona.core import is_male_gender
from mechanics.items.envelope import extract_item_envelope
from mechanics.items.seasonal_badges import is_passive_pack_item
from mechanics.items.tags import is_narrative_item

SLOT_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("combat_hands", ("Main Weapon", "Off-Hand Weapon", "Shield")),
    ("apparel_armor", ("Head", "Face", "Outer Top", "Inner Top", "Armor", "Bottom", "Gloves", "Shoes")),
    ("undergarments", ("Bra", "Underwear")),
    ("accessories", ("Accessory 1", "Accessory 2", "Accessory 3", "Accessory 4", "Accessory 5")),
)

COMBAT_STANCE_LABELS: dict[str, str] = {
    "dual_wield": "Dual-Wield",
    "weapon_and_shield": "Weapon & Shield",
    "two_handed": "Two-Handed",
    "versatile_2h": "Versatile 2H",
    "versatile_braced": "Two-Handed Braced Grip",
    "finesse_1h": "Finesse 1H",
    "offhand_only": "Off-Hand Only",
    "shield_only": "Shield Only",
    "unarmed": "Unarmed",
}

_ACCESSORY_SLOTS: tuple[str, ...] = (
    "Accessory 1",
    "Accessory 2",
    "Accessory 3",
    "Accessory 4",
    "Accessory 5",
)
_PASSIVE_PACK_TAGS: frozenset[str] = frozenset({"umbrella_passive", "parasol_passive", "warmer_passive"})
_NON_EQUIPPABLE_TYPES: frozenset[str] = frozenset({
    "potion", "food", "drink", "consumable", "spellbook",
    "key item", "key_item", "digital", "quest", "gift",
    "material", "currency", "tool",
})
_WEAPON_TYPES: frozenset[str] = frozenset({
    "weapon", "main weapon", "off-hand weapon", "melee", "ranged",
    "catalyst", "staff", "wand", "sword", "dagger", "bow",
    "gun", "firearm", "axe", "mace", "spear", "hammer",
})
_SHIELD_TYPES: frozenset[str] = frozenset({"shield", "buckler"})
_CANONICAL_SLOT_SET: frozenset[str] = frozenset(EQUIPMENT_SLOTS)

_FALLBACK_OUTER_TOPS: frozenset[str] = frozenset({
    "jacket", "blazer", "hoodie", "cardigan", "school_vest", "waistcoat",
    "tailcoat", "duster_coat", "shawl", "leather_jacket", "techwear_anorak",
    "holo_jacket", "trenchcoat", "cloak", "raincoat", "haori", "overcoat",
    "coat", "parka", "cape", "mantle", "poncho",
})
_FALLBACK_BOTTOMS: frozenset[str] = frozenset({
    "micro_pleated_skirt", "trousers", "skirt", "shorts", "slacks", "jeans",
    "breeches", "bustle_skirt", "culottes", "bloomers", "cargo_pants",
    "sweatpants", "leggings", "kilt", "techwear_joggers", "syn_leather_pants",
})
_FALLBACK_FACEWEAR_ARCHETYPES: frozenset[str] = frozenset({
    "ar_glasses", "tech_visor", "gas_mask", "monocle", "reading_glasses",
    "sunglasses", "steampunk_goggles", "cloth_mask", "masquerade_mask",
    "cyber_optics", "respirator_half_mask", "tactical_eyewear",
    "goggles", "visor", "mask", "eyewear", "glasses", "respirator",
})
_FALLBACK_NON_COMBAT_FACEWEAR: frozenset[str] = frozenset({
    "ar_glasses", "monocle", "reading_glasses", "sunglasses",
    "steampunk_goggles", "cloth_mask", "masquerade_mask", "glasses", "eyewear",
})
_COMBAT_FACEWEAR_ARCHETYPES: frozenset[str] = frozenset({
    "tech_visor", "gas_mask", "respirator_half_mask", "cyber_optics", "tactical_eyewear",
})
_FALLBACK_LINGERIE_SET_ARCHETYPES: frozenset[str] = frozenset({
    "lingerie_set", "teddy", "babydoll", "bodysuit_lingerie", "corset_set",
})
_FALLBACK_NON_COMBAT_SHIELD_ARCHETYPES: frozenset[str] = frozenset({
    "school_satchel", "canvas_backpack", "tote_bag", "binder_folder",
})
_CONCEALABLE_ARMOR_ARCHETYPES: frozenset[str] = frozenset({
    "kevlar", "magic_robe", "concealed_carrier", "clothes",
})
_FULL_SUIT_ARMOR_ARCHETYPES: frozenset[str] = frozenset({
    "power_armor", "exosuit", "containment_suit",
})
_ENCLOSED_HEADWEAR_ARCHETYPES: frozenset[str] = frozenset({"full_greathelm"})
_FULL_BODY_ARCHETYPES: frozenset[str] = frozenset({
    "dress", "jumpsuit", "full_bodysuit", "kimono", "yukata", "gown",
})
_UNIQUE_ACCESSORY_ARCHETYPES: frozenset[str] = frozenset({
    "pocket_watch", "chatelaine", "neural_jack_plug", "holo_badge",
    "data_cuff", "smartwatch", "enamel_badge", "earbuds",
    "belt_buckle", "cravat_pin", "talisman", "amulet",
})
_ORNAMENTAL_ACCESSORY_ARCHETYPES: frozenset[str] = frozenset({
    "ring", "bracelet", "earring", "charm_keychain", "school_ribbon", "choker",
})

_OUTER_TOP_RE = re.compile(
    r"\b(?:jacket|blazer|coat|trenchcoat|overcoat|greatcoat|labcoat|"
    r"peacoat|surcoat|duster|hoodie|cardigan|cloak|cape|mantle|shawl|"
    r"vest|waistcoat|tailcoat|anorak|parka|raincoat|poncho|haori|"
    r"outerwear|letterman|windbreaker)\b",
    re.IGNORECASE,
)
_BOTTOM_RE = re.compile(
    r"\b(?:trousers|pants|slacks|jeans|skirt|shorts|breeches|culottes|"
    r"bloomers|sweatpants|leggings|tights|kilt|joggers|hakama|chinos|"
    r"capris|bottoms|uniform\s+denim)\b",
    re.IGNORECASE,
)
_FACEWEAR_RE = re.compile(
    r"\b(?:ar glasses|ar_glasses|tech visor|tech_visor|gas mask|gas_mask|"
    r"monocle|eyeglasses|reading glasses|sunglasses|goggles|half-mask|"
    r"half mask|respirator|masquerade mask|cloth mask|face mask|"
    r"cyber optics|tactical eyewear|spectacles|lorgnette|visor)\b",
    re.IGNORECASE,
)
_HELMET_EXCLUDE_RE = re.compile(
    r"\b(?:greathelm|armet|sallet|bascinet|helm|helmet|coif|kabuto|cap|hat|hood|circlet|casque|iron\s+visor|sealed\s+visor)\b",
    re.IGNORECASE,
)
_ENCLOSED_HEAD_KEYWORDS: tuple[str, ...] = (
    "greathelm", "full helm", "full-helm", "full-face", "full face",
    "sealed helm", "sealed helmet", "visored armet", "enclosed helm",
    "power helmet", "space helmet", "diving helmet", "iron visor", "sealed visor",
)
_FULL_BODY_EXCLUDE_RE = re.compile(
    r"\b(?:dress shirt|dress shoes|dress pants|dress trousers|dress uniform|"
    r"dress boots|dress socks|dress gloves|headdress)\b",
    re.IGNORECASE,
)
_FULL_BODY_RE = re.compile(
    r"\b(?:jumpsuit|catsuit|full bodysuit|kimono|yukata|full robe|gown|sundress|dress)\b",
    re.IGNORECASE,
)
_FULL_UNDERGARMENT_SET_KEYWORDS: tuple[str, ...] = (
    "lingerie set", "two-piece lingerie", "2-piece lingerie",
    "matching lingerie", "underwear set", "bra and panty", "bra & panty",
    "bra and panties", "bra & panties", "teddy", "babydoll", "bodysuit lingerie",
)
_CHOKER_RE = re.compile(r"\bchoker\b", re.IGNORECASE)
_BRA_RE = re.compile(r"\b(?:bra|bras|bralette|bustier|bandeau|chemise|negligee)\b", re.IGNORECASE)
_BODICE_RE = re.compile(r"\bbodice\b", re.IGNORECASE)
_UNDERWEAR_RE = re.compile(
    r"\b(?:underwear|panties|panty|briefs|boxers|boxer|thong|boyshorts|knickers|underpants|g-string|g string)\b",
    re.IGNORECASE,
)
_ORNAMENTAL_NAME_RE = re.compile(
    r"\b(?:ring|band|signet|bracelet|bangle|torc|earring|earrings|keychain|ribbon|choker)\b",
    re.IGNORECASE,
)
_GADGET_NAME_RE = re.compile(
    r"\b(?:watch|pager|badge|cuff|earbud|earbuds|plug|buckle|pin|talisman|amulet|"
    r"pendant|medallion|chatelaine|device|scanner|sensor|tracker|communicator|radio|beacon|smartwatch)\b",
    re.IGNORECASE,
)
_COMBAT_HEAD_KEYWORDS: tuple[str, ...] = (
    "helm", "greathelm", "sallet", "bascinet", "armet", "kabuto",
    "tactical visor", "gas mask", "combat helmet", "ballistic",
    "faceplate", "coif", "war helm",
)
_COMBAT_FACE_KEYWORDS: tuple[str, ...] = (
    "gas mask", "tech visor", "tactical visor", "respirator",
    "cyber optics", "tactical eyewear", "ballistic goggles", "combat visor",
)
_COMBAT_GLOVE_KEYWORDS: tuple[str, ...] = (
    "gauntlet", "cestus", "plated glove", "armored glove",
    "steel mitt", "iron cestus", "power fist", "spiked glove",
)
_COMBAT_SHOE_KEYWORDS: tuple[str, ...] = (
    "sabaton", "greave", "combat boot", "war boot", "iron boot", "steel boot",
    "spiked boot", "plated boot", "armored boot", "tactical boot", "trench boot",
    "steel-toe", "steel toe", "steel-cap", "steel-plated", "iron-tip", "iron-toed",
    "magnetic boot", "grav-anchor", "combat high-top",
)

__all__ = [
    "SLOT_GROUPS",
    "COMBAT_STANCE_LABELS",
    "is_undergarment_slots_enabled",
    "normalize_slot_alias",
    "compute_visible_slots",
    "classify_item_valid_slots",
    "compute_slot_states",
    "resolve_equip_conflicts",
    "validate_accessory_uniqueness",
    "migrate_legacy_slot_for_item",
    "migrate_legacy_slot_name",
    "derive_armor_coverage",
    "is_enclosed_headwear",
    "is_full_body_garment",
    "is_full_undergarment_set",
]


def _load_optional_attr(module_name: str, attr_name: str) -> Any:
    """Import an optional Hikayat module attribute without raising/swallowing ImportError."""
    mod = sys.modules.get(module_name)
    if mod is None:
        if importlib.util.find_spec(module_name) is None:
            return None
        mod = importlib.import_module(module_name)
    return getattr(mod, attr_name, None)


def _get_outer_top_archetypes() -> frozenset[str]:
    loaded = _load_optional_attr("mechanics.items.clothing", "CLOTHING_OUTER_TOPS")
    if isinstance(loaded, Mapping) and loaded:
        return frozenset(str(k).strip().lower() for k in loaded.keys())
    return _FALLBACK_OUTER_TOPS


def _get_bottom_archetypes() -> frozenset[str]:
    loaded = _load_optional_attr("mechanics.items.clothing", "CLOTHING_BOTTOMS")
    if isinstance(loaded, Mapping) and loaded:
        return frozenset(str(k).strip().lower() for k in loaded.keys()) | _FALLBACK_BOTTOMS
    return _FALLBACK_BOTTOMS


def _get_facewear_archetypes() -> frozenset[str]:
    loaded = _load_optional_attr("mechanics.items.facewear", "FACEWEAR_ARCHETYPES")
    if isinstance(loaded, Mapping) and loaded:
        return frozenset(str(k).strip().lower() for k in loaded.keys()) | _FALLBACK_FACEWEAR_ARCHETYPES
    return _FALLBACK_FACEWEAR_ARCHETYPES


def _get_non_combat_facewear_archetypes() -> frozenset[str]:
    loaded = _load_optional_attr("mechanics.items.facewear", "NON_COMBAT_FACEWEAR_ARCHETYPES")
    if isinstance(loaded, Mapping) and loaded:
        return frozenset(str(k).strip().lower() for k in loaded.keys())
    return _FALLBACK_NON_COMBAT_FACEWEAR


def _get_lingerie_set_archetypes() -> frozenset[str]:
    loaded = _load_optional_attr("mechanics.items.undergarments", "LINGERIE_SET_ARCHETYPES")
    if isinstance(loaded, Mapping) and loaded:
        return frozenset(str(k).strip().lower() for k in loaded.keys()) | _FALLBACK_LINGERIE_SET_ARCHETYPES
    return _FALLBACK_LINGERIE_SET_ARCHETYPES


def _get_non_combat_shield_archetypes() -> frozenset[str]:
    loaded = _load_optional_attr("mechanics.items.shields", "NON_COMBAT_SHIELD_ARCHETYPES")
    if isinstance(loaded, Mapping) and loaded:
        return frozenset(str(k).strip().lower() for k in loaded.keys()) | _FALLBACK_NON_COMBAT_SHIELD_ARCHETYPES
    return _FALLBACK_NON_COMBAT_SHIELD_ARCHETYPES


def _is_carry_bag_item(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    """Return True for carry-bag items (family=='bag', non-combat shield bag archetype, or carry_bonus tag)."""
    traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else item.get("traits")
    if isinstance(traits, Mapping) and str(traits.get("family") or "").strip().lower() == "bag":
        return True
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    if arch in _get_non_combat_shield_archetypes():
        return True
    util_tags = meta.get("utility_tags")
    if not isinstance(util_tags, (list, tuple, set)):
        util_tags = item.get("utility_tags")
    if isinstance(util_tags, (list, tuple, set)):
        if any(str(t or "").strip().lower().startswith("carry_bonus:") for t in util_tags):
            return True
    return False


def _resolve_meta(
    item: Mapping[str, Any] | None,
    meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if isinstance(meta, Mapping) and meta:
        return dict(meta)
    if not isinstance(item, Mapping):
        return {}
    parsed = extract_item_envelope(item, normalize=False)
    if parsed:
        return dict(parsed)
    return dict(item)


def _extract_tag_tokens(raw: Any) -> set[str]:
    tokens: set[str] = set()
    src = raw
    if isinstance(src, str) and src.strip().startswith(("{", "[")):
        try:
            src = json.loads(src)
        except (ValueError, TypeError):
            pass
    if isinstance(src, Mapping):
        for val in src.values():
            if isinstance(val, (list, tuple, set)):
                tokens.update(str(v).strip().lower() for v in val if str(v).strip())
            elif isinstance(val, str) and val.strip():
                tokens.add(val.strip().lower())
    elif isinstance(src, (list, tuple, set)):
        tokens.update(str(v).strip().lower() for v in src if str(v).strip())
    elif isinstance(src, str) and src.strip():
        tokens.add(src.strip().lower())
    return tokens


def _collect_tags(item: Mapping[str, Any] | None, meta: Mapping[str, Any]) -> set[str]:
    tags: set[str] = set()
    for holder in (item, meta):
        if not isinstance(holder, Mapping):
            continue
        tags |= _extract_tag_tokens(holder.get("tags"))
        tags |= _extract_tag_tokens(holder.get("special_traits"))
    return tags


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _item_display_name(item: Mapping[str, Any] | None) -> str:
    if not isinstance(item, Mapping):
        return ""
    meta = _resolve_meta(item)
    return str(item.get("name") or meta.get("name") or "").strip()


def _normalize_item_name(item: Mapping[str, Any]) -> str:
    return re.sub(r"\s+", " ", _item_display_name(item).lower()).strip()


def _item_identity_key(item: Mapping[str, Any] | None) -> str | None:
    if not isinstance(item, Mapping):
        return None
    raw_id = item.get("id")
    if raw_id is None or str(raw_id).strip() == "":
        return None
    return str(raw_id).strip()


def _is_pact_locked(row: Mapping[str, Any]) -> bool:
    meta = _resolve_meta(row)
    for val in (row.get("is_pact_locked"), meta.get("is_pact_locked")):
        if isinstance(val, bool):
            if val:
                return True
            continue
        if isinstance(val, (int, float)):
            if int(val) != 0:
                return True
            continue
        if isinstance(val, str) and val.strip().lower() in ("1", "true", "yes"):
            return True
    return False


def _is_passive_pack(item: Mapping[str, Any], meta: Mapping[str, Any], tags: set[str]) -> bool:
    if meta:
        return is_passive_pack_item(item, eq_meta=meta)
    return bool(tags & _PASSIVE_PACK_TAGS)


def _get_weapon_handedness(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> str:
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    raw = str(m.get("handedness") or item_map.get("handedness") or "").strip().lower()
    if raw in ("2h", "two-handed", "two_handed", "two handed"):
        return "2H"
    if raw == "versatile":
        return "Versatile"
    if raw in ("1h", "one-handed", "one_handed", "one handed"):
        return "1H"

    tags = _collect_tags(item_map, m)
    if tags & {"2h", "two-handed", "two_handed"}:
        return "2H"
    if "versatile" in tags:
        return "Versatile"
    if tags & {"1h", "one-handed", "one_handed"}:
        return "1H"

    name_low = _item_display_name(item_map).lower()
    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if any(k in name_low for k in ("breaching maul", "breaching sledgehammer")):
        return "1H"
    if arch == "longsword" or re.search(r"\blongsword\b", name_low):
        return "2H"
    if arch in ("bastard_sword", "warhammer") or re.search(r"\b(?:bastard[\s_-]+sword|warhammer)\b", name_low):
        return "Versatile"

    two_handed_arch = {
        str(k).strip().lower()
        for k in (_load_optional_attr("localization", "TWO_HANDED_ARCHETYPES") or ())
        if str(k).strip() and str(k).strip().lower() != "warhammer"
    }
    if arch and arch in two_handed_arch:
        return "2H"

    two_handed_kws = _load_optional_attr("localization", "TWO_HANDED_KEYWORDS") or ()
    for raw_kw in two_handed_kws:
        kw = str(raw_kw).strip().lower()
        if not kw or kw == "warhammer":
            continue
        if any(0x4E00 <= ord(c) <= 0x9FFF for c in kw):
            if kw in name_low:
                return "2H"
        elif re.search(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", name_low):
            return "2H"
    return "1H"


def _get_weapon_mass(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> str:
    """Resolve weapon mass tier ('light', 'medium', 'heavy', or '') from metadata/traits/archetype."""
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    traits = m.get("traits") if isinstance(m.get("traits"), Mapping) else {}
    raw_mass = str(
        m.get("mass")
        or item_map.get("mass")
        or traits.get("mass")
        or ""
    ).strip().lower()
    if raw_mass in ("light", "medium", "heavy"):
        return raw_mass
    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if arch:
        for attr_name in ("WEAPON_ARCHETYPES", "NON_COMBAT_WEAPON_ARCHETYPES"):
            loaded = _load_optional_attr("mechanics.items.weapons", attr_name)
            if isinstance(loaded, Mapping) and isinstance(loaded.get(arch), Mapping):
                arch_mass = str(loaded[arch].get("mass") or "").strip().lower()
                if arch_mass in ("light", "medium", "heavy"):
                    return arch_mass
    return ""


_RANGED_WEAPON_ARCHETYPES_FALLBACK: frozenset[str] = frozenset({
    "pistol", "revolver", "submachinegun", "bow", "crossbow", "rifle",
    "shotgun", "machinegun", "musket", "railgun", "flamethrower",
    "explosive", "throwing",
})


def _is_ranged_weapon(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> bool:
    """Return True for projectile/ranged weapons (excluding pure melee or arcane catalysts)."""
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    traits = m.get("traits") if isinstance(m.get("traits"), Mapping) else {}
    dmg_model = str(m.get("damage_model") or traits.get("damage_model") or "").strip().lower()
    if dmg_model in ("projectile_flat", "draw_hybrid"):
        return True
    if dmg_model in ("melee_mult", "catalyst", "narrative"):
        return False
    if m.get("projectile_type") or traits.get("projectile_type"):
        return True
    atk_types = m.get("attack_types") or traits.get("attack_modes") or ()
    if isinstance(atk_types, (list, tuple, set)):
        atk_low = {str(t or "").strip().lower() for t in atk_types}
        if atk_low & {"ranged", "firearm"}:
            return True
    family = str(traits.get("family") or "").strip().lower()
    if family in ("firearm", "crossbow", "bow", "energy_weapon", "explosive", "thrown"):
        return True
    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if arch:
        loaded = _load_optional_attr("mechanics.items.weapons", "WEAPON_ARCHETYPES")
        if isinstance(loaded, Mapping) and isinstance(loaded.get(arch), Mapping):
            arch_data = loaded[arch]
            if arch_data.get("projectile_type"):
                return True
            arch_atks = {str(t or "").strip().lower() for t in (arch_data.get("attack_types") or ())}
            if arch_atks & {"ranged", "firearm"}:
                return True
        if arch in _RANGED_WEAPON_ARCHETYPES_FALLBACK:
            return True
    return False


def _is_offhand_eligible_weapon(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> bool:
    """Return True for 1H weapons and light Versatile weapons (pistols/compact SMGs)."""
    handedness = _get_weapon_handedness(item, meta)
    if handedness == "1H":
        return True
    if handedness == "Versatile":
        return _get_weapon_mass(item, meta) == "light"
    return False


def _is_weapon_item(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    if raw_itype in _WEAPON_TYPES:
        return True
    if raw_slot in ("weapon", "main weapon", "off-hand weapon") and raw_itype not in _SHIELD_TYPES:
        return True
    return False


def _is_choker_item(item: Mapping[str, Any], meta: Mapping[str, Any], tags: set[str]) -> bool:
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    name_low = str(meta.get("name") or item.get("name") or "").strip().lower()
    raw_id = str(meta.get("id") or item.get("id") or "").strip().lower()
    return arch == "choker" or "choker" in tags or bool(_CHOKER_RE.search(name_low)) or "choker" in raw_id


def _is_lingerie_item(item: Mapping[str, Any], meta: Mapping[str, Any], tags: set[str]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    return raw_itype == "lingerie" or raw_slot == "lingerie" or "lingerie" in tags


def _is_underwear_item(item: Mapping[str, Any], meta: Mapping[str, Any], tags: set[str]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    name_low = str(meta.get("name") or item.get("name") or "").strip().lower()
    if raw_itype == "underwear" or raw_slot == "underwear" or "underwear" in tags:
        return True
    if arch in {"briefs", "boxers", "panties", "thong", "boyshorts", "underwear"}:
        return True
    return bool(_UNDERWEAR_RE.search(name_low))


def _is_bra_item(item: Mapping[str, Any], meta: Mapping[str, Any], tags: set[str]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    name_low = str(meta.get("name") or item.get("name") or "").strip().lower()
    if raw_itype == "bra" or raw_slot == "bra" or "bra" in tags:
        return True
    if arch in {"bra", "bralette", "bustier", "sports_bra", "lace_bra"}:
        return True
    if _is_lingerie_item(item, meta, tags) and _BODICE_RE.search(name_low):
        return True
    return bool(_BRA_RE.search(name_low))


def _classify_undergarment_kind(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    tags: set[str],
) -> str | None:
    """Return 'choker' | 'bra' | 'underwear' | None for an item (respecting lingerie-only bodice)."""
    raw_slot_low = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    raw_itype_low = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    is_lingerie = _is_lingerie_item(item, meta, tags)

    if _is_choker_item(item, meta, tags) and (
        is_lingerie or raw_itype_low == "accessory" or raw_slot_low in ("lingerie", "top")
    ):
        return "choker"
    if raw_slot_low == "bra" or raw_itype_low == "bra" or is_full_undergarment_set(item, meta) or _is_bra_item(item, meta, tags):
        return "bra"
    if raw_slot_low == "underwear" or raw_itype_low == "underwear" or _is_underwear_item(item, meta, tags):
        return "underwear"
    if is_lingerie:
        return "bra"
    return None


def _is_facewear_item(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    if raw_itype in ("face", "facewear", "eyewear", "mask") or raw_slot in ("face", "facewear", "eyewear", "mask"):
        return True
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    if arch and arch in _get_facewear_archetypes():
        return True
    if arch in (
        "full_greathelm", "open_helm", "formal_hat", "top_hat", "cloth_hood",
        "cap", "circlet", "bonnet", "bowler_hat", "fascinator", "beanie", "beret", "bandana",
    ):
        return False
    if meta.get("enclosed") is True or item.get("enclosed") is True:
        return False
    name_low = str(meta.get("name") or item.get("name") or "").strip().lower()
    if not name_low:
        return False
    if _HELMET_EXCLUDE_RE.search(name_low):
        return False
    return bool(_FACEWEAR_RE.search(name_low))


def _is_outer_top_item(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    if raw_slot in ("outer top", "outer_top", "outerwear") or raw_itype in ("outer top", "outer_top", "outerwear"):
        return True
    tags = _collect_tags(item, meta)
    if "outerwear" in tags or "outer_top" in tags:
        return True
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    if arch and arch in _get_outer_top_archetypes():
        return True
    if arch and arch not in ("unknown", ""):
        return False
    name_low = str(meta.get("name") or item.get("name") or "").strip().lower()
    return bool(_OUTER_TOP_RE.search(name_low))


def _is_bottom_item(item: Mapping[str, Any], meta: Mapping[str, Any]) -> bool:
    raw_itype = str(meta.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(meta.get("slot") or item.get("slot") or "").strip().lower()
    if raw_slot == "bottom" or raw_itype == "bottom":
        return True
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    if arch and arch in _get_bottom_archetypes():
        return True
    name_low = str(meta.get("name") or item.get("name") or "").strip().lower()
    return bool(_BOTTOM_RE.search(name_low))


def _is_sealed_helmet_armor(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> bool:
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    for val in (m.get("sealed_helmet"), item_map.get("sealed_helmet")):
        if isinstance(val, bool):
            return val
    tags = _collect_tags(item_map, m)
    return bool(tags & {"sealed_suit", "sealed_helmet"})


def _is_combat_wearable_for_slot(item: Mapping[str, Any], meta: Mapping[str, Any], slot: str) -> bool:
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    base_dt = _safe_int(meta.get("base_dt", item.get("base_dt", 0)), 0)
    armor_type = str(meta.get("armor_type") or item.get("armor_type") or "").strip().lower()
    name_low = _item_display_name(item).lower()

    if slot == "Head":
        non_combat = _load_optional_attr("mechanics.items.headwear", "NON_COMBAT_HEADWEAR_ARCHETYPES")
        if arch and arch != "unknown" and isinstance(non_combat, Mapping):
            return (arch not in non_combat) or base_dt > 0 or armor_type in ("medium", "heavy")
        return base_dt > 0 or armor_type in ("medium", "heavy") or any(k in name_low for k in _COMBAT_HEAD_KEYWORDS)

    if slot == "Face":
        non_combat_face = _get_non_combat_facewear_archetypes()
        if arch and arch != "unknown":
            if arch in _COMBAT_FACEWEAR_ARCHETYPES or arch not in non_combat_face:
                return True
            return base_dt > 0 or armor_type in ("medium", "heavy")
        return base_dt > 0 or armor_type in ("medium", "heavy") or any(k in name_low for k in _COMBAT_FACE_KEYWORDS)

    if slot == "Gloves":
        non_combat_gloves = _load_optional_attr("mechanics.items.gloves", "NON_COMBAT_GLOVE_ARCHETYPES")
        if arch and arch != "unknown" and isinstance(non_combat_gloves, Mapping):
            return (arch not in non_combat_gloves) or armor_type == "heavy" or base_dt > 0
        return base_dt > 0 or armor_type == "heavy" or any(k in name_low for k in _COMBAT_GLOVE_KEYWORDS)

    if slot == "Shoes":
        non_combat_shoes = _load_optional_attr("mechanics.items.shoes", "NON_COMBAT_SHOE_ARCHETYPES")
        if arch and arch != "unknown" and isinstance(non_combat_shoes, Mapping):
            return (arch not in non_combat_shoes) or armor_type == "heavy" or base_dt > 0
        return base_dt > 0 or armor_type == "heavy" or any(k in name_low for k in _COMBAT_SHOE_KEYWORDS)

    return False


def _has_narrative_weapon(
    equipment: Mapping[str, Any] | None,
    inventory: Sequence[Mapping[str, Any]] | None,
) -> bool:
    candidates: list[Mapping[str, Any]] = []
    if isinstance(equipment, Mapping):
        for val in equipment.values():
            if isinstance(val, Mapping) and val:
                candidates.append(val)
    if isinstance(inventory, Sequence) and not isinstance(inventory, (str, bytes)):
        for row in inventory:
            if isinstance(row, Mapping) and row:
                candidates.append(row)
    for row in candidates:
        meta = _resolve_meta(row)
        if _is_weapon_item(row, meta) and (is_narrative_item(dict(row)) or is_narrative_item(meta)):
            return True
    return False


def _locks_emitted_by(slot: str, item: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return all `(locked_slot, reason)` pairs created by placing `item` in `slot`."""
    item_name = _item_display_name(item) or slot
    out: list[tuple[str, str]] = []
    if slot == "Main Weapon":
        if _get_weapon_handedness(item) == "2H":
            reason = f"Locked by two-handed {item_name}"
            out.append(("Off-Hand Weapon", reason))
            out.append(("Shield", reason))
    elif slot == "Shield":
        out.append(("Off-Hand Weapon", f"Locked by {item_name}"))
    elif slot == "Off-Hand Weapon":
        out.append(("Shield", f"Locked by {item_name}"))
    elif slot == "Head":
        if is_enclosed_headwear(item):
            out.append(("Face", f"Locked by enclosed {item_name}"))
    elif slot == "Armor":
        if derive_armor_coverage(item) == "full_suit":
            out.append(("Outer Top", f"Locked by full-suit {item_name}"))
            if _is_sealed_helmet_armor(item):
                sealed_reason = f"Locked by sealed {item_name}"
                out.append(("Head", sealed_reason))
                out.append(("Face", sealed_reason))
    elif slot == "Inner Top":
        if is_full_body_garment(item):
            out.append(("Bottom", f"Locked by full-body {item_name}"))
    elif slot == "Bra":
        if is_full_undergarment_set(item):
            out.append(("Underwear", f"Locked by {item_name}"))
    return out


def _get_equipped_item(equipment: Mapping[str, Any], slot: str) -> Mapping[str, Any] | None:
    raw = equipment.get(slot)
    if isinstance(raw, Mapping) and raw:
        return raw
    return None


def _extract_granted_spell_id(item: Mapping[str, Any], meta: Mapping[str, Any]) -> str:
    for holder in (meta, item):
        sp = holder.get("granted_spell")
        if isinstance(sp, Mapping):
            sp_id = str(sp.get("id") or "").strip().lower()
            if sp_id:
                return sp_id
    return ""


def _is_unique_accessory(item: Mapping[str, Any], meta: Mapping[str, Any], tags: set[str]) -> bool:
    is_anom = bool(item.get("is_anomalous") or meta.get("is_anomalous"))
    spell_id = _extract_granted_spell_id(item, meta)
    unique_flag = bool(item.get("unique_equip") or meta.get("unique_equip") or ("unique_equip" in tags))
    if is_anom or spell_id or unique_flag:
        return True
    arch = str(meta.get("archetype") or item.get("archetype") or "").strip().lower()
    if arch in _UNIQUE_ACCESSORY_ARCHETYPES:
        return True
    if arch in _ORNAMENTAL_ACCESSORY_ARCHETYPES:
        return False
    name_low = _normalize_item_name(item)
    if _GADGET_NAME_RE.search(name_low):
        return True
    if _ORNAMENTAL_NAME_RE.search(name_low):
        return False
    return True


def is_undergarment_slots_enabled(scenario: str, is_child: bool = False) -> bool:
    """Return True iff the scenario is NSFW and the character is not a child profile."""
    return bool(is_nsfw_scenario(scenario)) and not bool(is_child)


def derive_armor_coverage(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> str:
    """Return armor coverage tier: 'concealable', 'standard', or 'full_suit'."""
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    raw_cov = str(m.get("coverage") or item_map.get("coverage") or "").strip().lower()
    if raw_cov in ("concealable", "standard", "full_suit"):
        return raw_cov

    tags = _collect_tags(item_map, m)
    if "full_suit" in tags or "sealed_suit" in tags:
        return "full_suit"
    if "concealable" in tags:
        return "concealable"

    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if arch in _FULL_SUIT_ARMOR_ARCHETYPES:
        return "full_suit"
    if arch in _CONCEALABLE_ARMOR_ARCHETYPES:
        return "concealable"

    armor_type = str(m.get("armor_type") or item_map.get("armor_type") or "").strip().lower()
    if armor_type == "power_armor":
        return "full_suit"
    if armor_type == "unarmored":
        return "concealable"

    name_low = _item_display_name(item_map).lower()
    if any(k in name_low for k in ("power armor", "exosuit", "containment suit")):
        return "full_suit"
    if any(k in name_low for k in ("kevlar", "magic robe", "spell-robe", "concealed")):
        return "concealable"
    return "standard"


def is_enclosed_headwear(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> bool:
    """Return True when headwear encloses the face and locks the Face slot."""
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    for val in (m.get("enclosed"), item_map.get("enclosed")):
        if isinstance(val, bool):
            return val
    tags = _collect_tags(item_map, m)
    if "enclosed" in tags:
        return True
    if "open_face" in tags:
        return False
    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if arch in _ENCLOSED_HEADWEAR_ARCHETYPES:
        return True
    name_low = _item_display_name(item_map).lower()
    return any(k in name_low for k in _ENCLOSED_HEAD_KEYWORDS)


def is_full_body_garment(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> bool:
    """Return True when an Inner Top garment covers both upper and lower body (locks Bottom)."""
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    for val in (m.get("full_body"), item_map.get("full_body")):
        if isinstance(val, bool):
            return val
    tags = _collect_tags(item_map, m)
    if "full_body" in tags:
        return True
    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if arch in _FULL_BODY_ARCHETYPES:
        return True
    name_low = _item_display_name(item_map).lower()
    if not name_low or _FULL_BODY_EXCLUDE_RE.search(name_low):
        return False
    return bool(_FULL_BODY_RE.search(name_low))


def is_full_undergarment_set(item: Mapping[str, Any], meta: Mapping[str, Any] | None = None) -> bool:
    """Return True when a Bra/lingerie item is a 2-piece set that also locks Underwear."""
    item_map = item if isinstance(item, Mapping) else {}
    m = _resolve_meta(item_map, meta)
    for val in (m.get("full_undergarment_set"), item_map.get("full_undergarment_set")):
        if isinstance(val, bool):
            return val
    tags = _collect_tags(item_map, m)
    if "full_undergarment_set" in tags or "lingerie_set" in tags:
        return True
    arch = str(m.get("archetype") or item_map.get("archetype") or "").strip().lower()
    if arch in _get_lingerie_set_archetypes():
        return True
    name_low = _item_display_name(item_map).lower()
    return any(k in name_low for k in _FULL_UNDERGARMENT_SET_KEYWORDS)


def migrate_legacy_slot_for_item(
    item: Mapping[str, Any],
    *,
    scenario: str = "fantasy",
    gender: str = "Male",
    is_child: bool = False,
) -> tuple[str | None, bool]:
    """Map an item (legacy or canonical) to `(canonical_slot_or_none, keep_equipped)`."""
    if not isinstance(item, Mapping):
        return (None, False)
    m = _resolve_meta(item)
    tags = _collect_tags(item, m)
    is_equipped = bool(item.get("equipped") or item.get("is_equipped"))

    if not is_equipped and _is_passive_pack(item, m, tags):
        return (None, False)

    raw_slot = str(m.get("slot") or item.get("slot") or "").strip()
    raw_slot_low = raw_slot.lower()
    raw_itype_low = str(m.get("item_type") or item.get("item_type") or "").strip().lower()

    if raw_itype_low in _NON_EQUIPPABLE_TYPES:
        return (None, False)

    undergarments_on = is_undergarment_slots_enabled(scenario, is_child=is_child)
    is_male = is_male_gender(gender)
    ug_kind = _classify_undergarment_kind(item, m, tags)

    def _route_undergarment(kind: str) -> tuple[str | None, bool]:
        if kind == "choker":
            return ("Accessory 1", True)
        if kind == "underwear":
            return ("Underwear", True) if undergarments_on else (None, False)
        if undergarments_on and not is_male:
            return ("Bra", True)
        return (None, False)

    if raw_slot_low in ("lingerie", "bra", "underwear"):
        return _route_undergarment(ug_kind or raw_slot_low)

    if raw_slot_low in ("weapon", "main weapon", "main_weapon"):
        return ("Main Weapon", True)
    if raw_slot_low in ("off-hand weapon", "off_hand_weapon", "offhand weapon", "offhand"):
        if is_equipped and _is_weapon_item(item, m) and not _is_offhand_eligible_weapon(item, m):
            return ("Main Weapon", False)
        return ("Off-Hand Weapon", True)
    if raw_slot_low == "shield":
        if _is_weapon_item(item, m):
            if is_equipped and not _is_offhand_eligible_weapon(item, m):
                return ("Main Weapon", False)
            return ("Off-Hand Weapon", True)
        if _is_carry_bag_item(item, m) and is_non_combat_scenario(scenario):
            return ("Accessory 1", True)
        return ("Shield", True)
    if raw_slot_low in ("outerwear", "outer top", "outer_top"):
        return ("Outer Top", True)
    if raw_slot_low in ("inner top", "inner_top"):
        if ug_kind in ("bra", "underwear"):
            return _route_undergarment(ug_kind)
        return ("Inner Top", True)
    if raw_slot_low == "top":
        if ug_kind is not None:
            return _route_undergarment(ug_kind)
        if _is_outer_top_item(item, m):
            return ("Outer Top", True)
        return ("Inner Top", True)
    if raw_slot_low == "bottom":
        if ug_kind == "underwear":
            return _route_undergarment(ug_kind)
        return ("Bottom", True)
    if raw_slot_low == "armor":
        return ("Armor", True)
    if raw_slot_low in ("face", "facewear", "eyewear", "mask"):
        return ("Face", True)
    if raw_slot_low in ("head", "helmet", "headwear"):
        if _is_facewear_item(item, m):
            return ("Face", True)
        return ("Head", True)
    if raw_slot_low in ("gloves", "handwear"):
        return ("Gloves", True)
    if raw_slot_low in ("shoes", "footwear", "boots"):
        return ("Shoes", True)
    if raw_slot_low == "accessory":
        if _is_facewear_item(item, m):
            return ("Face", True)
        return ("Accessory 1", True)
    if raw_slot in _ACCESSORY_SLOTS:
        if _is_facewear_item(item, m):
            return ("Face", True)
        return (raw_slot, True)

    if raw_slot:
        return (None, False)

    # Empty slot fallback: classify from item_type and archetype
    if ug_kind is not None:
        return _route_undergarment(ug_kind)
    if raw_itype_low in _WEAPON_TYPES:
        return ("Main Weapon", True)
    if raw_itype_low in _SHIELD_TYPES:
        if _is_carry_bag_item(item, m) and is_non_combat_scenario(scenario):
            return ("Accessory 1", True)
        return ("Shield", True)
    if raw_itype_low == "armor":
        return ("Armor", True)
    if raw_itype_low in ("face", "facewear", "eyewear", "mask") or _is_facewear_item(item, m):
        return ("Face", True)
    if raw_itype_low in ("head", "helmet", "headwear"):
        return ("Head", True)
    if raw_itype_low in ("outerwear", "outer top", "outer_top"):
        return ("Outer Top", True)
    if raw_itype_low in ("inner top", "inner_top"):
        return ("Inner Top", True)
    if raw_itype_low == "bottom":
        return ("Bottom", True)
    if raw_itype_low in ("clothing", "top"):
        if _is_outer_top_item(item, m):
            return ("Outer Top", True)
        if _is_bottom_item(item, m):
            return ("Bottom", True)
        return ("Inner Top", True)
    if raw_itype_low in ("gloves", "handwear"):
        return ("Gloves", True)
    if raw_itype_low in ("shoes", "footwear", "boots"):
        return ("Shoes", True)
    if raw_itype_low == "accessory":
        return ("Accessory 1", True)
    return (None, False)


def migrate_legacy_slot_name(
    raw_slot_or_item: str | Mapping[str, Any] | None,
    item: Mapping[str, Any] | None = None,
    *,
    scenario: str = "fantasy",
    gender: str = "Male",
    is_child: bool = False,
) -> str | None:
    """Return the canonical slot name (or None) for either a slot string (+ optional item) or an item mapping."""
    if isinstance(raw_slot_or_item, Mapping):
        slot_name, _ = migrate_legacy_slot_for_item(
            raw_slot_or_item,
            scenario=scenario,
            gender=gender,
            is_child=is_child,
        )
        return slot_name

    merged: dict[str, Any] = dict(item) if isinstance(item, Mapping) else {}
    if raw_slot_or_item is not None and str(raw_slot_or_item).strip():
        clean_slot = str(raw_slot_or_item).strip()
        merged["slot"] = clean_slot
        if isinstance(merged.get("metadata"), Mapping):
            meta_copy = dict(merged["metadata"])
            meta_copy["slot"] = clean_slot
            merged["metadata"] = meta_copy
    slot_name, _ = migrate_legacy_slot_for_item(
        merged,
        scenario=scenario,
        gender=gender,
        is_child=is_child,
    )
    return slot_name


def normalize_slot_alias(
    raw_slot: str | None,
    item: Mapping[str, Any] | None = None,
    *,
    scenario: str = "fantasy",
    gender: str = "Male",
    is_child: bool = False,
) -> str:
    """Resolve a canonical or legacy slot alias to a canonical `EQUIPMENT_SLOTS` name, or '' if invalid."""
    alias_item: Mapping[str, Any] | None = None
    if isinstance(item, Mapping):
        alias_item = {k: v for k, v in item.items() if k not in ("equipped", "is_equipped")}
    resolved = migrate_legacy_slot_name(
        raw_slot,
        item=alias_item,
        scenario=scenario,
        gender=gender,
        is_child=is_child,
    )
    if resolved and resolved in _CANONICAL_SLOT_SET:
        return resolved
    return ""


def compute_visible_slots(
    scenario: str,
    gender: str = "Male",
    is_child: bool = False,
    equipment: Mapping[str, Any] | None = None,
    inventory: Sequence[Mapping[str, Any]] | None = None,
) -> list[str]:
    """Return canonically ordered visible equipment slots for the given scenario, gender, age, and gear."""
    non_combat = bool(is_non_combat_scenario(scenario))
    undergarments_on = is_undergarment_slots_enabled(scenario, is_child=is_child)
    is_male = is_male_gender(gender)
    has_prop_weapon = _has_narrative_weapon(equipment, inventory) if non_combat else False

    visible: list[str] = []
    for slot in EQUIPMENT_SLOTS:
        if slot == "Main Weapon":
            if not non_combat or has_prop_weapon:
                visible.append(slot)
        elif slot in ("Off-Hand Weapon", "Shield", "Armor"):
            if not non_combat:
                visible.append(slot)
        elif slot == "Bra":
            if undergarments_on and not is_male:
                visible.append(slot)
        elif slot == "Underwear":
            if undergarments_on:
                visible.append(slot)
        else:
            visible.append(slot)
    return visible


def classify_item_valid_slots(
    item: Mapping[str, Any],
    eq_meta: Mapping[str, Any] | None = None,
    *,
    scenario: str | None = None,
    gender: str = "Male",
    is_child: bool = False,
) -> list[str]:
    """Return ordered canonical slots where `item` may be equipped under the given gating context."""
    if not isinstance(item, Mapping):
        return []
    m = _resolve_meta(item, eq_meta)
    tags = _collect_tags(item, m)
    is_equipped = bool(item.get("equipped") or item.get("is_equipped"))

    if not is_equipped and _is_passive_pack(item, m, tags):
        return []

    raw_itype = str(m.get("item_type") or item.get("item_type") or "").strip().lower()
    raw_slot = str(m.get("slot") or item.get("slot") or "").strip()
    raw_slot_low = raw_slot.lower()

    if raw_itype in _NON_EQUIPPABLE_TYPES:
        return []
    if raw_itype == "misc" and not raw_slot and not str(m.get("archetype") or item.get("archetype") or "").strip():
        return []

    has_scenario = scenario is not None and str(scenario).strip() != ""
    non_combat = bool(is_non_combat_scenario(scenario)) if has_scenario else False
    undergarments_on = is_undergarment_slots_enabled(scenario or "", is_child=is_child)
    is_male = is_male_gender(gender)

    candidates: list[str] = []
    ug_kind = _classify_undergarment_kind(item, m, tags)
    if ug_kind == "choker":
        candidates = list(_ACCESSORY_SLOTS)
    elif ug_kind == "bra":
        if not (undergarments_on and not is_male):
            return []
        candidates = ["Bra"]
    elif ug_kind == "underwear":
        if not undergarments_on:
            return []
        candidates = ["Underwear"]
    elif _is_weapon_item(item, m):
        candidates = ["Main Weapon", "Off-Hand Weapon"] if _is_offhand_eligible_weapon(item, m) else ["Main Weapon"]
    elif _is_carry_bag_item(item, m):
        candidates = list(_ACCESSORY_SLOTS) if non_combat else ["Shield", *_ACCESSORY_SLOTS]
    elif raw_itype in _SHIELD_TYPES or raw_slot_low == "shield":
        candidates = ["Shield"]
    elif raw_itype == "armor" or raw_slot_low == "armor":
        candidates = ["Armor"]
    elif _is_facewear_item(item, m):
        candidates = ["Face"]
    elif raw_itype in ("head", "helmet", "headwear") or raw_slot_low in ("head", "helmet", "headwear"):
        candidates = ["Head"]
    elif raw_itype in ("gloves", "handwear") or raw_slot_low in ("gloves", "handwear"):
        candidates = ["Gloves"]
    elif raw_itype in ("shoes", "footwear", "boots") or raw_slot_low in ("shoes", "footwear", "boots"):
        candidates = ["Shoes"]
    elif raw_slot_low == "bottom" or raw_itype == "bottom":
        candidates = ["Bottom"]
    elif raw_slot_low in ("outer top", "outer_top", "outerwear") or raw_itype in ("outer top", "outer_top", "outerwear"):
        candidates = ["Outer Top"]
    elif raw_slot_low in ("inner top", "inner_top") or raw_itype in ("inner top", "inner_top"):
        candidates = ["Inner Top"]
    elif raw_slot_low == "top" or raw_itype in ("clothing", "top"):
        if _is_outer_top_item(item, m):
            candidates = ["Outer Top"]
        elif _is_bottom_item(item, m):
            candidates = ["Bottom"]
        else:
            candidates = ["Inner Top"]
    elif raw_itype == "accessory" or raw_slot_low == "accessory" or raw_slot in _ACCESSORY_SLOTS:
        candidates = list(_ACCESSORY_SLOTS)
    else:
        return []

    if not non_combat:
        return candidates

    is_narr = is_narrative_item(dict(item)) or is_narrative_item(m)
    filtered: list[str] = []
    for slot in candidates:
        if slot in ("Armor", "Shield", "Off-Hand Weapon"):
            continue
        if slot == "Main Weapon":
            if is_narr:
                filtered.append(slot)
            continue
        if slot in ("Head", "Face", "Gloves", "Shoes") and _is_combat_wearable_for_slot(item, m, slot):
            continue
        filtered.append(slot)
    return filtered


def _compute_all_locks(equipment: Mapping[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """Return mapping `locked_slot -> [(blocker_slot, reason), ...]` in deterministic priority order."""
    all_locks: dict[str, list[tuple[str, str]]] = {}
    for slot in EQUIPMENT_SLOTS:
        occ = _get_equipped_item(equipment, slot)
        if occ is None:
            continue
        for target_slot, reason in _locks_emitted_by(slot, occ):
            all_locks.setdefault(target_slot, []).append((slot, reason))
    return all_locks


def compute_slot_states(
    equipment: Mapping[str, Any],
    visible_slots: Sequence[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Compute per-slot occupancy/lock state and the active combat stance."""
    eq_map = equipment if isinstance(equipment, Mapping) else {}
    target_slots = list(visible_slots) if visible_slots is not None else list(EQUIPMENT_SLOTS)
    all_locks = _compute_all_locks(eq_map)

    slot_states: dict[str, dict[str, Any]] = {}
    for slot in target_slots:
        occ = _get_equipped_item(eq_map, slot)
        blockers = all_locks.get(slot)
        primary_blocker = blockers[0][0] if blockers else None
        primary_reason = blockers[0][1] if blockers else None
        if occ is not None:
            slot_states[slot] = {
                "status": "occupied",
                "locked_by": primary_blocker,
                "lock_reason": primary_reason,
                "item_name": _item_display_name(occ) or None,
            }
        elif primary_blocker is not None:
            slot_states[slot] = {
                "status": "locked",
                "locked_by": primary_blocker,
                "lock_reason": primary_reason,
                "item_name": None,
            }
        else:
            slot_states[slot] = {
                "status": "empty",
                "locked_by": None,
                "lock_reason": None,
                "item_name": None,
            }

    main_wpn = _get_equipped_item(eq_map, "Main Weapon")
    offhand_wpn = _get_equipped_item(eq_map, "Off-Hand Weapon")
    shield_item = _get_equipped_item(eq_map, "Shield")
    main_hand = _get_weapon_handedness(main_wpn) if main_wpn is not None else None

    if main_wpn is not None and offhand_wpn is not None:
        combat_stance = "dual_wield"
    elif main_wpn is not None and shield_item is not None:
        combat_stance = "weapon_and_shield"
    elif main_wpn is not None and main_hand == "2H":
        combat_stance = "two_handed"
    elif main_wpn is not None and main_hand == "Versatile":
        combat_stance = "versatile_braced" if _is_ranged_weapon(main_wpn) else "versatile_2h"
    elif main_wpn is not None:
        combat_stance = "finesse_1h"
    elif offhand_wpn is not None:
        combat_stance = "offhand_only"
    elif shield_item is not None:
        combat_stance = "shield_only"
    else:
        combat_stance = "unarmed"

    return slot_states, combat_stance


def resolve_equip_conflicts(
    equipment: Mapping[str, Any],
    target_slot: str,
    candidate_item: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Return all currently equipped rows displaced by equipping `candidate_item` into `target_slot`.

    Raises `ValueError` naming the item if any displaced row is pact-locked.
    """
    eq_map = equipment if isinstance(equipment, Mapping) else {}
    cand_id = _item_identity_key(candidate_item)
    displaced_slots: list[str] = []

    def _mark_displaced(slot: str) -> None:
        if slot in displaced_slots:
            return
        occ = _get_equipped_item(eq_map, slot)
        if occ is None:
            return
        occ_id = _item_identity_key(occ)
        if cand_id is not None and occ_id == cand_id:
            return
        displaced_slots.append(slot)

    # 1. Direct replacement in target slot
    _mark_displaced(target_slot)

    # 2. Any currently equipped item locking target slot
    all_locks = _compute_all_locks(eq_map)
    for blocker_slot, _ in all_locks.get(target_slot, ()):
        _mark_displaced(blocker_slot)

    # 3. Any slot newly locked by candidate_item in target_slot
    for newly_locked_slot, _ in _locks_emitted_by(target_slot, candidate_item):
        _mark_displaced(newly_locked_slot)

    displaced_rows: list[dict[str, Any]] = []
    for slot in displaced_slots:
        row = dict(eq_map[slot])
        if _is_pact_locked(row):
            name = _item_display_name(row) or slot
            raise ValueError(f"Cannot displace pact-bound item '{name}' from {slot}.")
        displaced_rows.append(row)
    return displaced_rows


def validate_accessory_uniqueness(
    equipment: Mapping[str, Any],
    target_slot: str,
    candidate_item: Mapping[str, Any],
) -> None:
    """Reject equipping a duplicate unique gadget, anomalous relic, or spell accessory across Accessory 1..5."""
    if target_slot not in _ACCESSORY_SLOTS or not isinstance(equipment, Mapping):
        return
    if not isinstance(candidate_item, Mapping):
        return

    cand_id = _item_identity_key(candidate_item)
    cand_name = _item_display_name(candidate_item)
    cand_name_norm = _normalize_item_name(candidate_item)
    cand_meta = _resolve_meta(candidate_item)
    cand_tags = _collect_tags(candidate_item, cand_meta)
    cand_arch = str(cand_meta.get("archetype") or candidate_item.get("archetype") or "").strip().lower()
    cand_spell_id = _extract_granted_spell_id(candidate_item, cand_meta)
    cand_is_anom = bool(candidate_item.get("is_anomalous") or cand_meta.get("is_anomalous"))
    cand_is_unique = _is_unique_accessory(candidate_item, cand_meta, cand_tags)

    for slot in _ACCESSORY_SLOTS:
        if slot == target_slot:
            continue
        other = _get_equipped_item(equipment, slot)
        if other is None:
            continue
        other_id = _item_identity_key(other)
        if cand_id is not None and other_id == cand_id:
            continue

        other_meta = _resolve_meta(other)
        other_tags = _collect_tags(other, other_meta)
        other_arch = str(other_meta.get("archetype") or other.get("archetype") or "").strip().lower()
        other_spell_id = _extract_granted_spell_id(other, other_meta)
        other_name_norm = _normalize_item_name(other)
        other_is_anom = bool(other.get("is_anomalous") or other_meta.get("is_anomalous"))
        other_is_unique = _is_unique_accessory(other, other_meta, other_tags)

        if cand_spell_id and other_spell_id and cand_spell_id == other_spell_id:
            raise ValueError(
                f"Cannot equip duplicate spell-granting accessory '{cand_name}' "
                f"(same granted spell '{cand_spell_id}' already equipped in {slot})."
            )
        if (cand_is_unique or other_is_unique) and cand_name_norm and cand_name_norm == other_name_norm:
            if cand_is_unique and other_is_unique or cand_is_anom or other_is_anom:
                raise ValueError(
                    f"Cannot equip duplicate unique accessory '{cand_name}' (already equipped in {slot})."
                )
        if cand_arch in _UNIQUE_ACCESSORY_ARCHETYPES and cand_arch == other_arch:
            raise ValueError(
                f"Cannot equip duplicate '{cand_arch}' gadget '{cand_name}' (already equipped in {slot})."
            )
