from __future__ import annotations
"""
Static reference data: stats, classes, weapons, spells, and progression
constants. Tweak freely -- this is the "content" layer, separate from
engine logic.
"""
from typing import Any, Sequence

# ------------------------------------------------------------------ stats
# A SPECIAL-style seven-stat system. Each stat has both a narrative/GM-level
# effect (described here so it can be fed to the LLM as guidance) and, where
# practical, a concrete numeric hook implemented in code (see db.py /
# skill_check.py / game_engine.py for where each is actually wired in).
STATS = ["STR", "PER", "END", "CHA", "INT", "AGI", "LUK"]

STAT_NAMES = {
    "STR": "Strength", "PER": "Perception", "END": "Endurance",
    "CHA": "Charisma", "INT": "Intelligence", "AGI": "Agility", "LUK": "Luck",
}

STAT_EMOJI = {
    "STR": "💪", "PER": "👁️", "END": "🛡️", "CHA": "🗣️",
    "INT": "🧠", "AGI": "🏹", "LUK": "🍀", "ITEM": "🎒"
}

STAT_EFFECTS = {
    "STR": "Melee/unarmed damage, inventory capacity (+3 slots per point, base 30), "
           "and the success rate of Strength-based actions.",
    "PER": "Ranged weapon accuracy, chance to notice hidden details, and the "
           "success rate of Perception-based actions.",
    "END": "Total HP (base 200, +100/pt) and HP regen (+1/pt), minor Mana (+5/pt) and Mana regen (+1/4 pts), and the "
           "success rate of Endurance-based actions.",
    "CHA": "Enemy morale in combat, success at talking your way out of "
           "trouble, and the success rate of Charisma-based actions.",
    "INT": "Total Mana (base 50, +20/pt) and Mana regen (+1/2 pts), XP gained per action, magic proficiency, "
           "overall effectiveness against enemies, and the success rate of Intelligence-based actions.",
    "AGI": "How often enemies miss you, your attack rate/initiative, and the "
           "success rate of Agility-based actions.",
    "LUK": "Critical hit chance, chance of enemy mishaps, chance of finding "
           "extra loot, how far events swing (very good to very bad), and "
           "the success rate of Luck-based actions.",
}

# Point-buy: every stat starts at BASE_STAT_VALUE, and the player has
# POINT_BUY_POOL extra points to invest across the seven stats however they
# like. Going over the pool is a hard error -- no character gets created.
BASE_STAT_VALUE = 1
POINT_BUY_POOL = 5

# Hard ceiling on any single normal stat. Enforced at character creation
# (point-buy) and at level-up (spending a pending stat point). A single
# character may permanently ascend one stat to APEX_STAT_VALUE (11) at
# Level >= APEX_MIN_LEVEL for APEX_POINT_COST pending points.
MAX_STAT_VALUE = 10
APEX_STAT_VALUE = 11
APEX_POINT_COST = 2
APEX_MIN_LEVEL = 15

import re
import json
import logging
import unicodedata

from content.data_paths import (
    CLASS_TEMPLATES_DIR,
    CLASS_WEAPON_LOCALES_PATH,
    STARTING_WEAPONS_PATH,
    load_class_templates_catalog,
    register_catalog_cache_clear_hook,
)

log = logging.getLogger(__name__)

_class_templates_cache: dict | None = None
_starting_weapons_cache: dict | None = None
_class_weapon_locales_cache: dict | None = None
_ICON_REGEX_CACHE: dict[tuple[str, ...], re.Pattern[str]] = {}


def _clear_character_data_caches() -> None:
    global _class_templates_cache, _starting_weapons_cache, _class_weapon_locales_cache
    _class_templates_cache = None
    _starting_weapons_cache = None
    _class_weapon_locales_cache = None


register_catalog_cache_clear_hook(_clear_character_data_caches)


def load_class_templates(*, reload: bool = False) -> dict[str, dict]:
    global _class_templates_cache
    if reload:
        load_class_templates_catalog.cache_clear()
        _class_templates_cache = None
    elif _class_templates_cache is not None:
        return _class_templates_cache

    if not CLASS_TEMPLATES_DIR.is_dir():
        log.warning("class templates directory not found at %s", CLASS_TEMPLATES_DIR)
        return {}

    try:
        data = load_class_templates_catalog()
        _class_templates_cache = data
        return data
    except Exception as exc:
        log.error("Failed to load class templates from %s: %s", CLASS_TEMPLATES_DIR, exc)
        return {}


def load_starting_weapons(*, reload: bool = False) -> dict[str, list[str]]:
    global _starting_weapons_cache
    if _starting_weapons_cache is not None and not reload:
        return _starting_weapons_cache

    if not STARTING_WEAPONS_PATH.is_file():
        log.warning("starting_weapons.json not found at %s", STARTING_WEAPONS_PATH)
        return {}

    try:
        data = json.loads(STARTING_WEAPONS_PATH.read_text(encoding="utf-8"))
        _starting_weapons_cache = data
        return data
    except Exception as exc:
        log.error("Failed to load starting_weapons.json: %s", exc)
        return {}


def load_class_weapon_locales(*, reload: bool = False) -> dict[str, Any]:
    global _class_weapon_locales_cache
    if _class_weapon_locales_cache is not None and not reload:
        return _class_weapon_locales_cache
    if not CLASS_WEAPON_LOCALES_PATH.is_file():
        _class_weapon_locales_cache = {}
        return _class_weapon_locales_cache
    try:
        data = json.loads(CLASS_WEAPON_LOCALES_PATH.read_text(encoding="utf-8"))
        _class_weapon_locales_cache = data if isinstance(data, dict) else {}
        return _class_weapon_locales_cache
    except Exception as exc:
        log.error("Failed to load class_weapon_locales.json: %s", exc)
        return {}


def localize_class_template(class_name: str, class_info: dict, lang: str | None = None) -> dict:
    """Returns a non-mutating copy of `class_info` enriched with `display_name`, localized `description`,
    and `starter_gear_localized` while preserving canonical `starter_gear` for deterministic loadout equips."""
    if not isinstance(class_info, dict):
        return {}
    from content.scenario_data import normalize_locale_code
    code = normalize_locale_code(lang)
    out = dict(class_info)
    out["canonical_name"] = class_name
    out["canonical_description"] = str(class_info.get("description") or "")
    out.setdefault("display_name", class_name)
    if code == "en":
        return out

    companion = load_class_weapon_locales()
    cls_loc = (class_info.get("locales") or {}).get(code)
    if not isinstance(cls_loc, dict):
        cls_loc = ((companion.get("classes") or {}).get(class_name) or {}).get(code)

    if isinstance(cls_loc, dict):
        if cls_loc.get("display_name"):
            out["display_name"] = cls_loc["display_name"]
        if cls_loc.get("description"):
            out["description"] = cls_loc["description"]

    gear_catalog = companion.get("gear_items") or {}
    loc_gear_map = (cls_loc.get("starter_gear") if isinstance(cls_loc, dict) else None) or {}
    raw_gear = class_info.get("starter_gear") or {}
    localized_gear_slots: dict[str, Any] = {}
    for slot, g_entry in raw_gear.items():
        if isinstance(g_entry, (list, tuple)) and len(g_entry) >= 2 and g_entry[0]:
            orig_name = str(g_entry[0])
            orig_desc = str(g_entry[1])
            cost = int(g_entry[2]) if len(g_entry) >= 3 else 1
            slot_override = loc_gear_map.get(slot)
            if isinstance(slot_override, (list, tuple)) and len(slot_override) >= 2 and slot_override[0]:
                localized_gear_slots[slot] = [str(slot_override[0]), str(slot_override[1]), cost]
            else:
                cat_hit = (gear_catalog.get(orig_name) or {}).get(code)
                if isinstance(cat_hit, (list, tuple)) and len(cat_hit) >= 2 and cat_hit[0]:
                    localized_gear_slots[slot] = [str(cat_hit[0]), str(cat_hit[1]), cost]
                else:
                    localized_gear_slots[slot] = [orig_name, orig_desc, cost]
        else:
            localized_gear_slots[slot] = None

    if localized_gear_slots:
        out["starter_gear_localized"] = localized_gear_slots
    return out


def get_localized_starting_weapons_map(weapons: list[str] | None = None, lang: str | None = None) -> dict[str, str]:
    """Returns `{canonical_weapon_name: localized_display_label}` for UI dropdowns."""
    from content.scenario_data import normalize_locale_code
    code = normalize_locale_code(lang)
    w_list = weapons if weapons is not None else get_all_starting_weapons()
    if code == "en":
        return {str(w): str(w) for w in w_list if isinstance(w, str)}
    wpn_catalog = (load_class_weapon_locales().get("starting_weapons") or {})
    result: dict[str, str] = {}
    for w in w_list:
        w_name = w.get("name") if isinstance(w, dict) else str(w)
        if not w_name:
            continue
        hit = (wpn_catalog.get(w_name) or {}).get(code)
        result[w_name] = str(hit) if hit else w_name
    return result


TAG_TO_TEMPLATE_KEY = {
    "space": "sci_fi",
    "scifi": "sci_fi",
    "sci_fi": "sci_fi",
    "dark_fantasy": "dark_fantasy",
    "isekai": "isekai_fantasy",
    "isekai_fantasy": "isekai_fantasy",
    "highschool": "high_school_drama",
    "high_school": "high_school_drama",
    "high_school_drama": "high_school_drama",
    "slice_of_life": "slice_of_life",
    "postapoc": "nuclear_post_apocalypse",
    "post_apoc": "nuclear_post_apocalypse",
    "post_apocalypse": "nuclear_post_apocalypse",
    "nuclear_post_apocalypse": "nuclear_post_apocalypse",
    "cyberpunk": "cyberpunk",
    "steampunk": "steampunk",
    "fantasy": "fantasy",
    "urban_fantasy": "urban_fantasy",
    "modern": "urban_fantasy",
    "urban_anomalies": "anomalous_incursions",
    "anomalous_incursions": "anomalous_incursions",
    "nsfw_gore_anomalous_incursions": "anomalous_incursions",
    "furry_anomalous_incursions": "anomalous_incursions",
    "nsfw_furry_gore_anomalous_incursions": "anomalous_incursions",
}


def _resolve_template_scenario_key(scenario: str | None, target_dict: dict) -> str:
    if not scenario or str(scenario).strip().lower() in ("", "none", "null", "undefined"):
        return "fantasy"
    if scenario in target_dict:
        return scenario
    mapped = TAG_TO_TEMPLATE_KEY.get(scenario)
    if mapped and mapped in target_dict:
        return mapped
    try:
        from content.scenario_data import get_scenario
        scen_info = get_scenario(scenario)
        base = scen_info.get("base_scenario")
        if base and base in target_dict:
            return base
        if base and TAG_TO_TEMPLATE_KEY.get(base) in target_dict:
            return TAG_TO_TEMPLATE_KEY[base]
        tags = scen_info.get("tags") or []
        for tag in tags:
            if tag in target_dict:
                return tag
            mapped_tag = TAG_TO_TEMPLATE_KEY.get(tag)
            if mapped_tag and mapped_tag in target_dict:
                return mapped_tag
    except Exception:
        pass
    return "fantasy"


def get_all_class_templates() -> dict[str, dict]:
    """Returns a merged dictionary of all class templates across all genres."""
    templates = load_class_templates()
    all_classes = {}
    for scen_key, class_dict in templates.items():
        if isinstance(class_dict, dict):
            all_classes.update(class_dict)
    try:
        from mechanics.items.anomalous_gear import get_all_anomalous_faction_classes
        all_classes.update(get_all_anomalous_faction_classes())
    except Exception:
        pass
    return all_classes


def get_class_templates(scenario: str | None = None, starting_faction: str | None = None) -> dict[str, dict]:
    if not scenario or str(scenario).strip().lower() in ("", "none", "null", "undefined", "all"):
        return get_all_class_templates()
    try:
        from content.scenario_data import is_anomalous_incursions_scenario, is_anomalous_high_school_scenario
        if is_anomalous_incursions_scenario(scenario):
            from mechanics.items.anomalous_gear import get_anomalous_faction_classes
            default_fac = "student_freelancer" if is_anomalous_high_school_scenario(scenario) else "public_agency"
            return get_anomalous_faction_classes(starting_faction or default_fac)
    except Exception:
        pass
    templates = load_class_templates()
    key = _resolve_template_scenario_key(scenario, templates)
    return templates.get(key, get_all_class_templates())


def get_all_starting_weapons() -> list[str]:
    """Returns a deduplicated list of all starting weapons across all genres."""
    weapons_dict = load_starting_weapons()
    all_weapons = []
    seen = set()
    for weapon_list in weapons_dict.values():
        if isinstance(weapon_list, list):
            for w in weapon_list:
                if w not in seen:
                    seen.add(w)
                    all_weapons.append(w)
    try:
        from mechanics.items.anomalous_gear import ANOMALOUS_FACTION_WEAPONS
        for w_list in ANOMALOUS_FACTION_WEAPONS.values():
            for w in w_list:
                if w not in seen:
                    seen.add(w)
                    all_weapons.append(w)
    except Exception:
        pass
    return all_weapons or ["Runic Sword", "Arcane Staff", "Elven Bow", "Silver Dagger"]


def is_tailed_race(race: str) -> bool:
    r = str(race or "").strip().lower()
    if not r:
        return False
    if r in ("human", "elf", "dwarf", "gnome", "halfling", "orc", "half-elf", "android", "synth", "cyborg", "clone"):
        return False
    tailed_keywords = (
        "beast", "furry", "anthro", "hybrid", "tail", "cat", "dog", "wolf", "fox", "fennec",
        "kitsune", "tiger", "lion", "cheetah", "leopard", "felid", "feline", "canid", "canine",
        "rabbit", "bunny", "mouse", "rat", "dragon", "lizard", "reptil", "snake", "scaly"
    )
    return any(k in r for k in tailed_keywords)


def get_starting_weapons(scenario: str | None = None, starting_faction: str | None = None) -> list[str]:
    weapons = load_starting_weapons()
    if not scenario or scenario == "all":
        return get_all_starting_weapons()
    try:
        from content.scenario_data import is_non_combat_scenario, is_anomalous_incursions_scenario, is_anomalous_high_school_scenario
        if is_non_combat_scenario(scenario):
            return []
        if is_anomalous_incursions_scenario(scenario):
            from mechanics.items.anomalous_gear import get_anomalous_faction_weapons
            default_fac = "student_freelancer" if is_anomalous_high_school_scenario(scenario) else "public_agency"
            return get_anomalous_faction_weapons(starting_faction or default_fac)
    except Exception:
        pass
    if scenario in weapons:
        return weapons[scenario]
    mapped = TAG_TO_TEMPLATE_KEY.get(scenario)
    if mapped and mapped in weapons:
        return weapons[mapped]
    try:
        from content.scenario_data import get_scenario
        scen_info = get_scenario(scenario)
        base = scen_info.get("base_scenario")
        if base and base in weapons:
            return weapons[base]
        if base and TAG_TO_TEMPLATE_KEY.get(base) in weapons:
            return weapons[TAG_TO_TEMPLATE_KEY[base]]
        tags = scen_info.get("tags") or []
        combined = []
        for tag in tags:
            if tag in weapons:
                combined.extend(weapons[tag])
            else:
                mapped_tag = TAG_TO_TEMPLATE_KEY.get(tag)
                if mapped_tag and mapped_tag in weapons:
                    combined.extend(weapons[mapped_tag])
        if combined:
            return list(dict.fromkeys(combined))
    except Exception:
        pass
    return weapons.get("fantasy", ["Runic Sword", "Arcane Staff", "Elven Bow", "Silver Dagger"])


def get_starter_gear_by_class(
    scenario: str = "fantasy",
    char_class: str = "",
    gender: str = "Male",
    race: str = "Human",
    is_nsfw: bool | None = None,
    is_child: bool = False,
) -> dict:
    scen_classes = get_class_templates(scenario)
    class_info = scen_classes.get(char_class)
    if not class_info:
        try:
            from mechanics.items.anomalous_gear import get_all_anomalous_faction_classes
            class_info = get_all_anomalous_faction_classes().get(char_class)
        except Exception:
            pass
    if not class_info:
        raw_templates = load_class_templates()
        key = _resolve_template_scenario_key(scenario, raw_templates)
        class_info = (raw_templates.get(scenario) or {}).get(char_class) or (raw_templates.get(key) or {}).get(char_class)
    if not class_info:
        all_templates = get_all_class_templates()
        class_info = all_templates.get(char_class)
    if not class_info:
        # Fallback to fantasy if class not found in given scenario
        scen_classes = get_class_templates("fantasy")
        class_info = scen_classes.get(char_class, {})

    raw_gear = class_info.get("starter_gear", {})
    gear_map: dict[str, Any] = {}
    is_male = str(gender or "").strip().lower() == "male"
    is_female = str(gender or "").strip().lower() == "female"
    has_tail = is_tailed_race(race)

    from mechanics.characters.persona.core import is_male_gender
    from mechanics.items.equipment.slots import (
        derive_armor_coverage,
        is_enclosed_headwear,
        is_undergarment_slots_enabled,
        normalize_slot_alias,
    )

    eff_male = is_male or is_male_gender(gender)

    for raw_slot, entry in raw_gear.items():
        slot = normalize_slot_alias(
            raw_slot,
            {"name": entry[0], "description": entry[1]} if isinstance(entry, (list, tuple)) and len(entry) >= 2 else None,
            scenario=scenario,
            gender=gender,
            is_child=bool(is_child),
        )
        if not slot:
            continue
        if entry and isinstance(entry, (list, tuple)) and len(entry) >= 3:
            item_name = str(entry[0])
            item_desc = str(entry[1])
            cost = int(entry[2])

            # Handle slash alternatives like "Pencil Skirt / Smart Slacks" or "Pleated Plaid Skirt / Dark Trousers"
            if " / " in item_name:
                parts = [p.strip() for p in item_name.split(" / ")]
                if len(parts) == 2:
                    female_part, male_part = parts[0], parts[1]
                    if eff_male:
                        item_name = male_part
                    elif is_female:
                        item_name = female_part
                    else:
                        item_name = male_part

            # Gender-specific adjustments
            if eff_male:
                if "skirt" in item_name.lower():
                    if "enchanted robe" in item_name.lower():
                        item_name = "Enchanted Robe Trousers"
                    elif "ashen" in item_name.lower():
                        item_name = "Ashen Trousers"
                    elif "pleated" in item_name.lower():
                        item_name = "Pleated Uniform Slacks"
                    elif "pencil" in item_name.lower():
                        item_name = "Tailored Uniform Slacks"
                    else:
                        item_name = item_name.replace("Skirt", "Trousers").replace("skirt", "trousers")
                if "dress" in item_name.lower():
                    item_name = item_name.replace("Dress", "Tunic").replace("dress", "tunic")

            # Race-specific adjustments (tail-slots for tailed species, no tail-slots for tailless)
            if has_tail:
                if slot in ("Bottom", "Armor") and "tail" not in item_name.lower():
                    item_name = f"Tail-Slotted {item_name}"
            else:
                if "tail-slotted" in item_name.lower():
                    item_name = item_name.replace("Tail-Slotted ", "").replace("tail-slotted ", "").replace("Tail-slotted ", "")

            gear_map[slot] = (item_name, item_desc, cost)
        else:
            gear_map.setdefault(slot, None)

    gear_map.pop("Weapon", None)
    gear_map.pop("Top", None)
    gear_map.pop("Lingerie", None)

    from content.scenario_data import is_non_combat_scenario, is_school_scenario
    if is_non_combat_scenario(scenario):
        from mechanics.items.clothing import can_equip_item_in_scenario
        gear_map["Main Weapon"] = None
        gear_map["Off-Hand Weapon"] = None
        gear_map["Shield"] = None
        gear_map["Armor"] = None
        is_school = is_school_scenario(scenario) or any(k in str(scenario).lower() for k in ("school", "academy"))
        if is_school:
            gear_map["Head"] = None
            gear_map["Face"] = None
            gear_map["Gloves"] = None
        else:
            for slot_name in ("Head", "Face", "Gloves", "Outer Top"):
                slot_entry = gear_map.get(slot_name)
                if slot_entry and not can_equip_item_in_scenario(
                    {"name": slot_entry[0], "description": slot_entry[1], "slot": slot_name},
                    slot_name,
                    scenario,
                    gender=gender,
                    is_child=bool(is_child),
                )[0]:
                    gear_map[slot_name] = None

        inner_entry = gear_map.get("Inner Top")
        if not inner_entry or not can_equip_item_in_scenario(
            {"name": inner_entry[0], "description": inner_entry[1], "slot": "Inner Top"},
            "Inner Top",
            scenario,
            gender=gender,
            is_child=bool(is_child),
        )[0]:
            gear_map["Inner Top"] = (
                ("Crisp White Academy Shirt", "Clean buttoned white dress shirt worn underneath school outerwear.", 1)
                if is_school
                else ("Casual Cotton Shirt", "Comfortable everyday shirt.", 1)
            )
        if is_school and not gear_map.get("Outer Top"):
            gear_map["Outer Top"] = ("School Uniform Blazer", "Standard academy uniform blazer.", 1)

        bottom_entry = gear_map.get("Bottom")
        if not bottom_entry or not can_equip_item_in_scenario(
            {"name": bottom_entry[0], "description": bottom_entry[1], "slot": "Bottom"},
            "Bottom",
            scenario,
            gender=gender,
            is_child=bool(is_child),
        )[0]:
            if is_school:
                bottom_name = "School Uniform Slacks" if eff_male else "School Uniform Skirt"
                gear_map["Bottom"] = (bottom_name, "Standard academy uniform wear.", 1)
            else:
                gear_map["Bottom"] = ("Casual Trousers", "Comfortable everyday trousers.", 1)

        shoe_entry = gear_map.get("Shoes")
        if not shoe_entry or not can_equip_item_in_scenario(
            {"name": shoe_entry[0], "description": shoe_entry[1], "slot": "Shoes"},
            "Shoes",
            scenario,
            gender=gender,
            is_child=bool(is_child),
        )[0]:
            gear_map["Shoes"] = (
                ("Standard School Loafers", "Polished uniform loafers suitable for daily academy wear.", 1)
                if is_school
                else ("Comfortable Sneakers", "Flexible and comfortable everyday walking sneakers.", 1)
            )
    else:
        head_entry = gear_map.get("Head")
        if head_entry and is_enclosed_headwear({"name": head_entry[0], "description": head_entry[1], "item_type": "Headwear", "slot": "Head"}):
            gear_map["Face"] = None
        armor_entry = gear_map.get("Armor")
        if armor_entry and derive_armor_coverage({"name": armor_entry[0], "description": armor_entry[1], "item_type": "Armor", "slot": "Armor"}) == "full_suit":
            gear_map["Outer Top"] = None
        if gear_map.get("Off-Hand Weapon") is not None:
            gear_map["Shield"] = None

    # Undergarments (Bra / Underwear): strict §6.3 scenario/NSFW/age/gender matrix
    undergarments_allowed = is_undergarment_slots_enabled(scenario, is_child=bool(is_child))
    if is_nsfw is False:
        undergarments_allowed = False

    if not undergarments_allowed:
        gear_map["Bra"] = None
        gear_map["Underwear"] = None
    else:
        import random as _rand
        from mechanics.items.undergarments import BRA_ARCHETYPES, generate_random_undergarment
        if not gear_map.get("Underwear"):
            uw = generate_random_undergarment(
                scenario=scenario, slot="Underwear", tier=3, gender=gender, is_nsfw=True, is_child=bool(is_child)
            )
            gear_map["Underwear"] = (
                (str(uw["name"]), str(uw.get("description") or "Simple underwear."), int(uw.get("slot_cost") or 1))
                if isinstance(uw, dict) and uw.get("name")
                else None
            )
        if eff_male:
            gear_map["Bra"] = None
        elif not gear_map.get("Bra"):
            bra_arch = _rand.choice(list(BRA_ARCHETYPES.keys()))
            bra = generate_random_undergarment(
                scenario=scenario, slot="Bra", tier=3, archetype=bra_arch, gender=gender, is_nsfw=True, is_child=bool(is_child)
            )
            gear_map["Bra"] = (
                (str(bra["name"]), str(bra.get("description") or "Comfortable bra."), int(bra.get("slot_cost") or 1))
                if isinstance(bra, dict) and bra.get("name")
                else None
            )

    return gear_map


def get_starting_items(scenario: str = "fantasy", char_class: str = "", starting_faction: str = "") -> list:
    raw_templates = load_class_templates()
    key = _resolve_template_scenario_key(scenario, raw_templates)
    class_info = (raw_templates.get(scenario) or {}).get(char_class) or (raw_templates.get(key) or {}).get(char_class)
    if not class_info:
        scen_classes = get_class_templates(scenario)
        class_info = scen_classes.get(char_class)
    if not class_info:
        try:
            from mechanics.items.anomalous_gear import get_all_anomalous_faction_classes
            class_info = get_all_anomalous_faction_classes().get(char_class)
        except Exception:
            pass
    if not class_info:
        all_templates = get_all_class_templates()
        class_info = all_templates.get(char_class)
    if not class_info:
        scen_classes = get_class_templates("fantasy")
        class_info = scen_classes.get(char_class, {})

    raw_items = class_info.get("starting_items", []) if isinstance(class_info, dict) else []
    items = []
    for entry in raw_items:
        if isinstance(entry, (list, tuple)) and len(entry) >= 4:
            items.append((entry[0], entry[1], entry[2], int(entry[3])))
    if items:
        return items

    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        if is_anomalous_incursions_scenario(scenario):
            from mechanics.items.anomalous_gear import (
                get_anomalous_faction_starting_items,
                infer_anomalous_faction_from_class,
            )
            eff_fac = starting_faction or infer_anomalous_faction_from_class(char_class) or "public_agency"
            return list(get_anomalous_faction_starting_items(scenario, eff_fac))
    except Exception:
        pass
    return CUSTOM_CLASS_STARTING_ITEMS



CUSTOM_CLASS_STARTING_ITEMS = [
    ("Traveler's Pack", "Quest", "A worn satchel with the basics for the road.", 1),
]

# ------------------------------------------------------------------- gender
# Standard options offered during character creation (a player can also pick "Custom" to
# type their own free-text gender identity instead).
# Purely a profile/flavor field -- like equipment, it has zero mechanical
# effect anywhere in the engine.
GENDER_OPTIONS = ["Male", "Female"]

# ------------------------------------------------------------------ equipment
# Canonical 18-slot equipment roster. Each slot holds at most one item;
# visibility, dynamic locks, auto-swap conflicts, and legacy slot aliases are
# governed by Layer-2 `mechanics/items/equipment/slots.py`.
EQUIPMENT_SLOTS = [
    "Main Weapon",      # 🗡️ Primary weapon (1H, Versatile, or 2H; or narrative prop)
    "Off-Hand Weapon",  # ⚔️ Secondary 1H weapon for dual-wielding
    "Shield",           # 🛡️ Off-hand defensive shield
    "Armor",            # 🥋 Dedicated body armor slot (concealable, standard, full_suit)
    "Head",             # 🪖 Headwear — helmets, hoods, caps, hats, crowns, circlets
    "Face",             # 🥽 Facewear — glasses, goggles, visors, monocles, masks
    "Outer Top",        # 🧥 Outer apparel — jackets, blazers, coats, hoodies, cloaks
    "Inner Top",        # 👕 Inner apparel — shirts, blouses, tunics, dresses, robes
    "Bottom",           # 👖 Lower apparel — trousers, skirts, shorts, leggings
    "Gloves",           # 🧤 Handwear — civilian gloves and combat gauntlets
    "Shoes",            # 👢 Footwear — shoes, boots, sandals, greaves
    "Bra",              # 👙 NSFW-only, non-child, non-male upper undergarments & sets
    "Underwear",        # 🩲 NSFW-only, non-child lower undergarments
    "Accessory 1",
    "Accessory 2",
    "Accessory 3",
    "Accessory 4",
    "Accessory 5",
]

EQUIPMENT_SLOT_EMOJI = {
    "Main Weapon": "🗡️",
    "Off-Hand Weapon": "⚔️",
    "Shield": "🛡️",
    "Armor": "🥋",
    "Head": "🪖",
    "Face": "🥽",
    "Outer Top": "🧥",
    "Inner Top": "👕",
    "Bottom": "👖",
    "Gloves": "🧤",
    "Shoes": "👢",
    "Bra": "👙",
    "Underwear": "🩲",
    "Accessory 1": "💍",
    "Accessory 2": "📿",
    "Accessory 3": "💍",
    "Accessory 4": "📿",
    "Accessory 5": "💍",
}

DEFAULT_EQUIP_SLOT_FOR_ITEM_TYPE = {
    "Main Weapon": "Main Weapon",
    "Weapon": "Main Weapon",
    "Off-Hand Weapon": "Off-Hand Weapon",
    "Shield": "Shield",
    "Armor": "Armor",
    "Head": "Head",
    "Helmet": "Head",
    "Headwear": "Head",
    "Face": "Face",
    "Facewear": "Face",
    "Eyewear": "Face",
    "Mask": "Face",
    "Outer Top": "Outer Top",
    "Outerwear": "Outer Top",
    "Inner Top": "Inner Top",
    "Clothing": "Inner Top",
    "Top": "Inner Top",
    "Bottom": "Bottom",
    "Gloves": "Gloves",
    "Handwear": "Gloves",
    "Shoes": "Shoes",
    "Footwear": "Shoes",
    "Boots": "Shoes",
    "Bra": "Bra",
    "Underwear": "Underwear",
    "Accessory": "Accessory 1",
}


def _matches_icon_keyword(text: str, keywords: Sequence[str] | str) -> bool:
    """Layer-1 stdlib word-boundary / CJK / `*wildcard` matcher mirroring `game_engine.text.matching`."""
    if not text or not keywords:
        return False
    if isinstance(keywords, str):
        keywords = (keywords,)
    norm_text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text))).strip()
    if not norm_text:
        return False
    cleaned = [k.strip() for k in keywords if k and str(k).strip()]
    sorted_kws = tuple(sorted(set(cleaned), key=len, reverse=True))
    rx = _ICON_REGEX_CACHE.get(sorted_kws)
    if rx is None:
        cjk_phrases: list[str] = []
        word_phrases: list[str] = []
        for kw in sorted_kws:
            if any(0x4E00 <= ord(c) <= 0x9FFF for c in kw):
                cjk_phrases.append(r"\s*".join(re.escape(t) for t in kw.split()))
            elif kw.startswith("*"):
                suffix = kw[1:].strip()
                if suffix:
                    word_phrases.append(r"\w*" + re.escape(suffix))
            else:
                word_phrases.append(r"\s+".join(re.escape(t) for t in kw.split()))
        parts: list[str] = []
        if word_phrases:
            parts.append(r"\b(?:" + "|".join(word_phrases) + r")\b")
        if cjk_phrases:
            parts.append(r"(?:" + "|".join(cjk_phrases) + r")")
        rx = re.compile("|".join(parts) if parts else r"$^", re.IGNORECASE)
        _ICON_REGEX_CACHE[sorted_kws] = rx
    return bool(rx.search(norm_text))


def get_item_icon(name: str, item_type: str = "", effect: str = "", slot: str = "") -> str:
    from localization import ICON_KEYWORDS

    name_lower = (name or "").lower()
    type_lower = (item_type or "").lower()
    effect_lower = (effect or "").lower()
    slot_str = str(slot or "")

    # 0. Digital Media Items (Photos, Videos, Selfies)
    if "intimate video" in name_lower or ("video" in name_lower and ("nsfw" in name_lower or "intimate" in name_lower or "nsfw" in effect_lower or "intimate" in effect_lower)):
        return "🔞"
    if "intimate photo" in name_lower or ("photo" in name_lower and ("nsfw" in name_lower or "intimate" in name_lower or "nsfw" in effect_lower or "intimate" in effect_lower)):
        return "🔞"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["digital_video"]) or ("[digital_json]" in effect_lower and "video" in effect_lower):
        return "📹"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["digital_photo"]) or ("[digital_json]" in effect_lower and "photo" in effect_lower):
        return "📸"
    if "digital" in type_lower or "[digital_json]" in effect_lower:
        return "💾"

    # 1. Accessories (Rings, Amulets, Bracelets, Necklaces, etc.)
    if "accessory" in slot_str.lower() or _matches_icon_keyword(name_lower, ICON_KEYWORDS["accessories"]) or "accessory" in type_lower:
        if _matches_icon_keyword(name_lower, ICON_KEYWORDS["amulet"]):
            return "📿"
        return "💍"

    # 2. Specific Name Keywords (Weapons, Tools, Gear)
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["phone"]):
        return "📱"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["backpack"]):
        return "🎒"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["wand"]):
        return "🪄"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["grimoire"]):
        return "📖"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["bow"]):
        return "🏹"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["gun"]):
        return "🔫"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["dagger"]):
        return "🗡️"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["axe"]):
        return "🪓"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["hammer"]):
        return "🔨"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["spear"]):
        return "🔱"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["whip"]):
        return "🦯"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["sword"]):
        return "⚔️"

    # 3. Clothing / Armor / Headwear / Undergarments Name Keywords
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["crown"]):
        return "👑"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["glasses"]):
        return "👓"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["facewear"]):
        return "🥽"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["top_hat"]):
        return "🎩"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["helm"]):
        return "🪖"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["cap"]):
        return "🧢"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["bra"]):
        return "👙"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["underwear"]):
        return "🩲"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["boots"]):
        return "👢"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["gloves"]):
        return "🧤"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["pants"]):
        return "👖"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["outerwear"]):
        return "🧥"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["armor"]):
        return "👕"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["shield"]):
        return "🛡️"

    # 4. Equipment Slot / Type Fallbacks
    if slot_str in ("Main Weapon", "Weapon") or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_main_weapon"]) or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_weapon"]):
        return "⚔️"
    if slot_str == "Off-Hand Weapon" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_off_hand_weapon"]):
        return "🗡️"
    if slot_str == "Shield" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_shield"]):
        return "🛡️"
    if slot_str == "Head" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_head"]):
        return "🪖"
    if slot_str == "Face" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_face"]):
        return "🥽"
    if slot_str == "Bottom" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_bottom"]):
        return "👖"
    if slot_str == "Gloves" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_gloves"]):
        return "🧤"
    if slot_str == "Shoes" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_shoes"]):
        return "👢"
    if slot_str == "Outer Top" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_outer_top"]):
        return "🧥"
    if slot_str in ("Inner Top", "Top") or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_inner_top"]) or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_top"]):
        return "👕"
    if slot_str == "Bra" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_bra"]):
        return "👙"
    if slot_str == "Underwear" or _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_underwear"]):
        return "🩲"
    if _matches_icon_keyword(type_lower, ICON_KEYWORDS["slot_armor"]):
        return "👕"

    # 5. Consumables & Quest Items
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["boba"]):
        return "🧋"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["coffee"]):
        return "☕"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["tea"]):
        return "🍵"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["wine"]):
        return "🍷"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["beer"]):
        return "🍺"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["drink"]) or _matches_icon_keyword(type_lower, ICON_KEYWORDS["drink"]):
        return "🥤"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["food"]) or _matches_icon_keyword(type_lower, ICON_KEYWORDS["food"]):
        return "🍱"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["health"]) or _matches_icon_keyword(effect_lower, ICON_KEYWORDS["health"]):
        return "❤️"
    if _matches_icon_keyword(name_lower, ICON_KEYWORDS["mana"]):
        return "💙"
    if _matches_icon_keyword(type_lower, ICON_KEYWORDS["potion"]) or _matches_icon_keyword(name_lower, ICON_KEYWORDS["potion"]):
        return "🧪"
    if _matches_icon_keyword(type_lower, ICON_KEYWORDS["quest"]) or _matches_icon_keyword(name_lower, ICON_KEYWORDS["quest"]):
        return "📜"

    return "📦"


def format_item_with_icon(name: str, item_type: str = "", effect: str = "", slot: str = "") -> str:
    icon = get_item_icon(name, item_type, effect, slot)
    return f"{icon} {name}"

WEAPON_CLASSES = {
    "Light": "PER/AGI-scaled: daggers, shortswords, bows.",
    "Heavy": "STR-scaled: greatswords, warhammers, halberds. High risk/reward.",
    "Magical Implement": "INT-scaled: staves, wands, grimoires. Reduces spell MP cost.",
}

SPELL_SCHOOLS = {
    "Evocation": {"stat": "INT", "flavor": "Destructive elemental magic: Fireball, Lightning Bolt."},
    "Restoration": {"stat": "END", "flavor": "Healing and protection: Mend Wounds, Magic Shield."},
    "Illusion": {"stat": "CHA", "flavor": "Mind and environment manipulation: Invisibility, Charm."},
}

STARTING_GOLD = 15

# ------------------------------------------------------------- progression
MAX_LEVEL = 50

# XP awarded per action outcome tier.
# Under Fail-Forward, failure and catastrophe provide meaningful experience
# as characters learn from friction and adversity.
XP_REWARDS = {
    "crit_success": 35,
    "success": 25,
    "fail": 15,
    "crit_fail": 20,
}
XP_PER_LEVEL = 100          # legacy compatibility constant; canonical curve is xp_needed_for_level()


def xp_needed_for_level(level: int) -> int:
    """Delegate canonical brisk Level 1-50 XP curve to `mechanics.attributes`."""
    from mechanics.attributes import xp_needed_for_level as _xp_needed

    return _xp_needed(level)


def xp_multiplier(intelligence: int) -> float:
    """XP gain is uniform across all builds (INT XP tax removed)."""
    _ = intelligence
    return 1.0


# NOTE: stats may ONLY increase via a pending stat point earned from leveling
# up (see db.add_xp / db.spend_stat_point). There is intentionally no passive
# "use a stat and it trains up on its own" mechanic -- one used to exist here
# (TRAINING_GAIN_ON_SUCCESS/FAILURE + training_threshold()) and has been
# removed so leveling is the single source of stat growth.


# ------------------------------------------------------------- derived stats
def derive_hp(endurance: int, level: int = 1) -> int:
    from mechanics.attributes import derive_hp as _derive_hp

    return _derive_hp(endurance, level)


def derive_mp(endurance: int, intelligence: int | None = None, level: int = 1) -> int:
    from mechanics.attributes import derive_mp as _derive_mp

    return _derive_mp(endurance, intelligence, level)


calculate_max_hp = derive_hp
calculate_max_mp = derive_mp


def hp_regen(endurance: int) -> int:
    from mechanics.attributes import derive_regen as _derive_regen

    return _derive_regen(endurance, 1)[0]


def mp_regen(endurance: int, intelligence: int = 1) -> int:
    from mechanics.attributes import derive_regen as _derive_regen

    return _derive_regen(endurance, intelligence)[1]


def inventory_capacity(strength: int, bonus_slots: int = 0) -> int:
    return 30 + int(strength) * 3 + max(0, int(bonus_slots or 0))


def crit_chances(luck: int) -> tuple[float, float]:
    """Returns (crit_success_pct, crit_fail_pct), both flat chances applied
    on top of the normal skill-vs-requirement roll. Luck raises the ceiling
    and lowers the floor."""
    crit_success = min(15.0, 3.0 + luck * 0.6)
    crit_fail = max(0.5, 3.0 - luck * 0.4)
    return crit_success, crit_fail


def derive_combat_attributes(
    str_: int = 1, per_: int = 1, end_: int = 1,
    cha: int = 1, int_: int = 1, agi: int = 1, luk: int = 1
) -> dict:
    """Computes base combat attributes directly from individual SPECIAL values."""
    from mechanics.combat.attributes import calculate_combat_attributes
    return calculate_combat_attributes({
        "str_": str_, "per_": per_, "end_": end_,
        "cha": cha, "int_": int_, "agi": agi, "luk": luk
    })


def calculate_combat_attributes(
    character: dict,
    equipped_items: list | None = None,
    scenario: str | None = None,
    allow_non_combat: bool = False,
    session_id: int | None = None,
) -> dict:
    """Convenience alias delegating to mechanics.combat.attributes.calculate_combat_attributes."""
    from mechanics.combat.attributes import calculate_combat_attributes as _calc
    return _calc(
        character,
        equipped_items,
        scenario=scenario,
        allow_non_combat=allow_non_combat,
        session_id=session_id,
    )


def generate_equipment(scenario: str = "fantasy", slot: str = "Weapon", tier: int | None = None, archetype: str | None = None, name: str | None = None) -> dict:
    """Convenience alias delegating to mechanics.items.generate_random_equipment."""
    from mechanics.items import generate_random_equipment
    return generate_random_equipment(scenario, slot, tier, archetype=archetype, name=name)


def generate_starting_weapons(scenario: str = "fantasy", count: int = 6) -> list[dict]:
    """Generates procedural starting weapons using the new weapon generation system."""
    from mechanics.items.weapons import generate_starting_weapons as _gen_w
    return _gen_w(scenario=scenario, count=count)


def generate_starter_equipment_loadout(
    scenario: str = "fantasy",
    char_class: str = "",
    gender: str = "Male",
    race: str = "Human",
    weapon_name: str = "",
    tier: int = 3,
    starting_faction: str = "",
    class_description: str = "",
    weapon_description: str = "",
    weapon_archetype_override: str = "",
    is_nsfw: bool | None = None,
    allow_revealing: bool = False,
    is_child: bool = False,
) -> dict:
    """Convenience alias delegating to mechanics.items.generate_starter_equipment_loadout."""
    from mechanics.items import generate_starter_equipment_loadout as _gen_loadout
    return _gen_loadout(
        scenario=scenario,
        char_class=char_class,
        gender=gender,
        race=race,
        weapon_name=weapon_name,
        tier=tier,
        starting_faction=starting_faction,
        class_description=class_description,
        weapon_description=weapon_description,
        weapon_archetype_override=weapon_archetype_override,
        is_nsfw=is_nsfw,
        allow_revealing=allow_revealing,
        is_child=is_child,
    )


def format_equipment_card(metadata: dict) -> str:
    """Convenience alias delegating to mechanics.items.format_equipment_card."""
    from mechanics.items import format_equipment_card as _fmt
    return _fmt(metadata)


def parse_equipment_metadata(item: dict) -> dict:
    """Convenience alias delegating to mechanics.items.equipment.parse_equipment_metadata."""
    from mechanics.items.equipment import parse_equipment_metadata as _parse
    return _parse(item)


def reconcile_character_outcomes(char: dict, outcome: dict, is_non_combat: bool = False, allow_mp_loss: bool = True, allow_gold_loss: bool = True) -> dict:
    """Deterministically validates and bounds HP/MP/Gold deltas and status effects reported by LLM or engine."""
    c_lvl = max(1, int(char.get("level") or 1))
    max_hp = char.get("max_hp", derive_hp(char.get("end_", 1), c_lvl))
    _raw_max_mp = char.get("max_mp")
    max_mp = _raw_max_mp if _raw_max_mp is not None else derive_mp(char.get("end_") or 1, char.get("int_") or 1, c_lvl)
    
    current_hp = char.get("hp", max_hp)
    current_mp = char.get("mp", max_mp)
    current_gold = char.get("gold", 0)

    hp_change = int(outcome.get("hp_change", 0) or 0)
    if is_non_combat and hp_change < 0:
        hp_change = 0
    mp_change = int(outcome.get("mp_change", 0) or 0)
    if is_non_combat and not allow_mp_loss and mp_change < 0:
        mp_change = 0
    gold_change = int(outcome.get("gold_change", 0) or 0)
    if is_non_combat and not allow_gold_loss and gold_change < 0:
        gold_change = 0

    new_hp = max(0, min(max_hp, current_hp + hp_change))
    new_mp = max(0, min(max_mp, current_mp + mp_change))
    new_gold = max(0, current_gold + gold_change)

    return {
        "new_hp": new_hp,
        "new_mp": new_mp,
        "new_gold": new_gold,
        "actual_hp_delta": hp_change if hp_change < 0 else (new_hp - current_hp),
        "actual_mp_delta": mp_change if mp_change < 0 else (new_mp - current_mp),
        "actual_gold_delta": new_gold - current_gold,
    }


ATTENDANCE_STATUS_TAGS = {
    "present", "absent", "nearby", "here", "away", "in scene", "on stage",
    "active partner", "bystander", "none", "null", "unknown"
}

# Static layer-safe mirror of localized activity badge labels (en, pl, ms, de, zh)
# so activity tags never duplicate as RPG status_effects badges.
ACTIVITY_STATUS_TAGS = frozenset({
    "studying", "uczy się", "belajar", "lernt", "学习中",
    "taking notes", "robi notatki", "mencatat nota", "macht notizen", "做笔记",
    "lecturing", "prowadzi wykład", "mengajar", "hält vortrag", "讲课中",
    "grading papers", "sprawdza prace", "menyemak tugasan", "korrigiert arbeiten", "批改作业",
    "reading", "czyta", "membaca", "liest", "阅读中",
    "researching", "szuka informacji", "menyelidik", "recherchiert", "查阅资料",
    "training", "trenuje", "berlatih", "trainiert", "训练中",
    "warming up", "rozgrzewa się", "memanaskan badan", "wärmt sich auf", "热身中",
    "sketching", "szkicuje", "melakar", "skizziert", "素描中",
    "practicing", "ćwiczy", "probt", "排练中",
    "eating", "je posiłek", "sedang makan", "isst", "用餐中",
    "having a drink", "pije napój", "minum", "trinkt etwas", "小酌休息",
    "checking phone", "sprawdza telefon", "melihat telefon", "schaut aufs handy", "看手机",
    "looking at the sky", "patrzy w dal", "meninjau pemandangan", "blickt hinaus", "远眺",
    "tending patients", "opiekuje się chorymi", "merawat pesakit", "versorgt patienten", "照料伤患",
    "on patrol", "patroluje", "meronda", "patrouilliert", "巡逻中",
    "tending counter", "obsługuje ladę", "menjaga kaunter", "bedient den tresen", "照看柜台",
    "minding stall", "pilnuje straganu", "menjaga gerai", "führt den stand", "看守摊位",
    "praying", "modli się", "berdoa", "betet", "祈祷中",
    "brewing", "warzy mikstury", "membancuh ramuan", "braut", "调配中",
    "coding at terminal", "pracuje przy terminalu", "menggodam terminal", "am terminal", "终端操作",
    "monitoring sensors", "monitoruje odczyty", "memantau pengesan", "überwacht sensoren", "监控读数",
    "tinkering", "majsterkuje", "membaiki peralatan", "tüftelt", "修理器械",
    "cooking", "gotuje", "memasak", "kocht", "烹饪中",
    "relaxing", "odpoczywa", "berehat", "ruht sich aus", "休息中",
    "hanging out", "spędza czas", "melepak", "verbringt zeit", "闲聊聚会",
    "chatting", "rozmawia", "berbual", "plaudert", "交谈中",
    "talking", "bercakap", "spricht",
    "packing up", "pakuje rzeczy", "mengemas barang", "packt ein", "收拾物品",
    "waiting for you", "czeka na ciebie", "menunggu anda", "wartet auf dich", "在等你",
    "checking time", "sprawdza czas", "melihat masa", "schaut auf die uhr", "查看时间",
    "bracing for threat", "gotowy na zagrożenie", "bersedia hadapi ancaman", "macht sich gefechtsbereit", "戒备迎敌",
    "taking cover", "kryje się", "berlindung", "geht in deckung", "寻找掩护",
    "scanning anomaly", "skanuje anomalię", "mengimbas anomali", "scannt anomalie", "扫描异常",
    "on high alert", "w pełnej gotowości", "berwaspada tinggi", "in höchster alarmbereitschaft", "高度戒备",
    "coordinating", "koordynuje działania", "menyelaras tindakan", "koordiniert", "协调行动",
    "keeping watch", "stoi na straży", "berkawal", "hält wache", "放哨警戒",
    "investigating", "bada sprawę", "menyiasat", "ermittelt", "调查中",
    "in transit", "w drodze", "dalam perjalanan", "unterwegs", "通勤途中",
    "enjoying festival", "świętuje festiwal", "menyertai perayaan", "feiert das fest", "欢度节庆",
    "prepping for festival", "przygotowania do festiwalu", "bersiap untuk perayaan", "bereitet fest vor", "筹备节庆",
    "sheltering from storm", "chroni się przed burzą", "berteduh daripada ribut", "sucht schutz vor sturm", "避雨躲避暴风",
    "celebrating birthday", "obchodzi urodziny", "meraikan hari jadi", "feiert geburtstag", "庆祝生日",
})

_NON_CONDITION_STATUS_TAGS = ATTENDANCE_STATUS_TAGS | ACTIVITY_STATUS_TAGS

_EXEMPT_STATUS_CATEGORIES: frozenset[str] = frozenset({
    "meal", "drink", "social", "intimate", "weather",
})
_EXEMPT_CONSUMABLE_SLOTS: frozenset[str] = frozenset({
    "meal", "drink", "elixir", "coating", "narrative",
})
_EXEMPT_STATUS_NAMES: frozenset[str] = frozenset({
    "study fatigue", "mental burnout", "refreshed mind",
    "well-fed", "refreshed", "focused", "tipsy", "drunk",
    "drowsy", "loosened", "relaxed & warm", "scent-masked", "pheromone aura",
})
_COATING_STATUS_RE = re.compile(r"^[a-z]+\s+(?:coating|imbue)$", re.IGNORECASE)


def _is_slot_exempt_status(eff: Any) -> bool:
    """Return True if a status entry is exempt from sanitize_status_effects()'s `max_count` cap."""
    if isinstance(eff, dict):
        cat_low = str(eff.get("category") or "").strip().lower()
        if cat_low in _EXEMPT_STATUS_CATEGORIES:
            return True
        if str(eff.get("duration_type") or "").strip().lower() == "minutes":
            return True
        meta = eff.get("metadata") if isinstance(eff.get("metadata"), dict) else {}
        if meta.get("expires_at_minute") is not None:
            return True
        if str(meta.get("consumable_slot") or "").strip().lower() in _EXEMPT_CONSUMABLE_SLOTS:
            return True
        if bool(meta.get("is_weapon_coating")):
            return True
        clean_name = re.sub(r"\s*\[.*?\]", "", str(eff.get("name") or "")).strip().lower()
        if "aroused" in clean_name or clean_name in _EXEMPT_STATUS_NAMES:
            return True
        if _COATING_STATUS_RE.match(clean_name):
            return True
        return False
    if isinstance(eff, str):
        clean_s = re.sub(r"\s*\[.*?\]", "", eff).strip().lower()
        if "aroused" in clean_s or clean_s in _EXEMPT_STATUS_NAMES:
            return True
        if re.search(r"\[\d+\s*(?:min|m)\]", eff, re.IGNORECASE):
            return True
        if _COATING_STATUS_RE.match(clean_s):
            return True
    return False


def sanitize_status_effects(effects: list, max_words: int = 3, max_count: int = 4) -> list:
    """Filters out bloated narrative status-effect logs and caps transient status length.

    Slotted consumable, minute-timed, meal/drink/social/intimate/weather, weapon coating,
    classroom effort, and Aroused statuses are exempt from `max_count`.
    """
    if not isinstance(effects, list):
        return []
    cleaned: list = []
    for eff in effects:
        if isinstance(eff, dict):
            name = str(eff.get("name", "")).strip()
            if not name:
                continue
            if name.endswith('.') or ',' in name or name in ("[]", "{}", '""', "''"):
                continue
            if name.lower() in _NON_CONDITION_STATUS_TAGS:
                continue
            base_s = re.sub(r"\s*\[.*?\]", "", name).strip()
            if len([w for w in base_s.split() if w != "/"]) > max_words:
                continue
            # Deduplicate by name (case-insensitive)
            if any(
                (c.get("name", "").lower() if isinstance(c, dict) else c.lower()) == name.lower()
                for c in cleaned
            ):
                continue
            cleaned.append(eff)
            continue

        if not isinstance(eff, str):
            continue
        s = eff.strip()
        if not s:
            continue
        # Reject entries that end in a period (sentence) or contain a comma (list)
        if s.endswith('.') or ',' in s or s in ("[]", "{}", '""', "''"):
            continue
        # Reject non-condition attendance, scene-presence, or activity tags
        if s.lower() in _NON_CONDITION_STATUS_TAGS:
            continue
        # Reject entries with more than max_words words (ignoring modifier/duration brackets)
        base_s = re.sub(r"\s*\[.*?\]", "", s).strip()
        if len([w for w in base_s.split() if w != "/"]) > max_words:
            continue
        # Deduplicate (case-insensitive)
        if any(
            (c.get("name", "").lower() if isinstance(c, dict) else c.lower()) == s.lower()
            for c in cleaned
        ):
            continue
        cleaned.append(s)

    result: list = []
    regular_kept = 0
    for entry in cleaned:
        if _is_slot_exempt_status(entry):
            result.append(entry)
        elif regular_kept < max_count:
            result.append(entry)
            regular_kept += 1
    return result
