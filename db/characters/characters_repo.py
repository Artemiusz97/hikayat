from __future__ import annotations
import db
import logging
import json
import sqlite3
import time
from typing import Any, Callable, Optional
from content import character_data as cd
from mechanics.attributes import resolve_apex_stat
from mechanics.system.text_bounds import (
    CLASS_DESC_MAX,
    CUSTOM_GENDER_MAX,
    CUSTOM_RACE_MAX,
    HERO_NAME_MAX,
    MAX_CHARACTERS_PER_USER,
    RACE_DESC_MAX,
    WEAPON_DESC_MAX,
)
from ..core import *
from ..core import _delete_session_records
log = logging.getLogger(__name__)

def create_character(user_id: int, name: str, char_class: str = "Adventurer", class_description: str = "",
                     stats: dict = None, gold: int = cd.STARTING_GOLD, pending_stat_points: int = 0,
                     gender: str = "Male", scenario: str = "fantasy",
                     race: str = "human", race_description: str = "", appearance: dict = None,
                     attribute: str | None = None, combat_archetype: str | None = None,
                     ability_medium: str | None = None,
                     innate_spells: list[str] | None = None) -> dict:
    if stats is None:
        stats = {s: cd.BASE_STAT_VALUE for s in cd.STATS}
    existing = get_user_characters(user_id)
    if len(existing) >= MAX_CHARACTERS_PER_USER:
        raise ValueError(f"Character creation limit reached (maximum {MAX_CHARACTERS_PER_USER} characters allowed per user).")
    from mechanics.system.input_sanitizer import sanitize_character_name, sanitize_prompt_lore
    from mechanics.characters.races import normalize_race
    from mechanics.intimacy import normalize_appearance
    from mechanics.world.calendar import sanitize_player_birthday
    from content.scenario_data import is_anomalous_incursions_scenario
    name = sanitize_character_name(name, max_len=HERO_NAME_MAX, fallback="Adventurer")
    char_class = sanitize_character_name(char_class or "Adventurer", max_len=60, fallback="Adventurer")
    class_description = sanitize_prompt_lore(class_description or "", max_len=CLASS_DESC_MAX)
    gender = sanitize_character_name(gender or "Male", max_len=CUSTOM_GENDER_MAX, fallback="Male")
    race = sanitize_character_name(race or "human", max_len=CUSTOM_RACE_MAX, fallback="human")
    race_description = sanitize_prompt_lore(race_description or "", max_len=RACE_DESC_MAX)
    norm_race = normalize_race(race, scen_key=scenario, seed=name) if race else "human"
    hp = cd.derive_hp(stats["END"], level=1)
    mp = cd.derive_mp(stats["END"], stats.get("INT", cd.BASE_STAT_VALUE), level=1)

    is_anom = is_anomalous_incursions_scenario(scenario)
    attr_val = str(attribute).strip().lower() if (is_anom and attribute) else None
    arch_val = str(combat_archetype).strip().lower() if (is_anom and combat_archetype) else None
    med_val = str(ability_medium).strip().lower() if (is_anom and ability_medium) else None

    app_dict = dict(appearance or {})
    is_male = any(kw in str(gender).lower() for kw in ("male", "man", "boy")) and "female" not in str(gender).lower()
    if is_male:
        app_dict.pop("breast_size", None)
        if not app_dict.get("penis_size"):
            app_dict["penis_size"] = "Average"
    else:
        app_dict.pop("penis_size", None)
        if not app_dict.get("breast_size"):
            app_dict["breast_size"] = "Modest B-Cup"
    norm_app = normalize_appearance(app_dict, gender=gender, race=norm_race, scen_key=scenario, desc=class_description)
    if app_dict.get("origin_mode"):
        norm_app["origin_mode"] = app_dict["origin_mode"]
    if app_dict.get("student_grade"):
        norm_app["student_grade"] = app_dict["student_grade"]
    if app_dict.get("age_group"):
        norm_app["age_group"] = str(app_dict["age_group"])
    bday_norm = sanitize_player_birthday(
        app_dict.get("birthday_season"),
        app_dict.get("birthday_day"),
        app_dict.get("birthday_origin_season_length"),
        strict=False,
    )
    if bday_norm:
        norm_app.update(bday_norm)
    app_json = json.dumps(norm_app)

    resolved_innate_spells: list[str] | None = list(innate_spells) if innate_spells is not None else None
    if resolved_innate_spells is None and is_anom and attr_val and arch_val and med_val:
        try:
            from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids
            resolved_innate_spells = list(build_awakened_kit_ids(attr_val, arch_val, med_val))
        except Exception as e:
            log.warning("Failed resolving innate 3-axis spells in create_character for user %s: %s", user_id, e)

    with UnitOfWork() as conn:
        char_count = conn.execute(
            "SELECT COUNT(*) FROM characters WHERE user_id=?",
            (user_id,),
        ).fetchone()[0]
        if int(char_count or 0) >= MAX_CHARACTERS_PER_USER:
            raise ValueError(f"Character creation limit reached (maximum {MAX_CHARACTERS_PER_USER} characters allowed per user).")
        conn.execute("UPDATE characters SET is_active=0 WHERE user_id=?", (user_id,))
        cur = conn.execute(
            """INSERT INTO characters
               (user_id, is_active, name, char_class, class_description, gender, scenario, race, race_description, str_, per_, end_, cha, int_, agi, luk,
                hp, max_hp, temp_hp, mp, max_mp, level, xp, pending_stat_points, gold, status_effects,
                skill_progress, active_session_id, appearance_json, attribute, combat_archetype, ability_medium, created_at)
               VALUES (?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,1,0,?,?,'[]','{}',NULL,?,?,?,?,?)""",
            (user_id, name, char_class, class_description, gender, scenario, norm_race, race_description,
             stats["STR"], stats["PER"], stats["END"], stats["CHA"], stats["INT"], stats["AGI"], stats["LUK"],
             hp, hp, mp, mp, pending_stat_points, gold, app_json, attr_val, arch_val, med_val, time.time()),
        )
        char_id = cur.lastrowid
        if resolved_innate_spells is not None:
            db.call_with_supported_kwargs(
                db.set_skill_progress,
                user_id,
                {
                    "innate_spells": resolved_innate_spells,
                    "equipped_granted_spells": [],
                    "empowered_granted_spells": [],
                },
                character_id=char_id,
            )
            db.call_with_supported_kwargs(
                db.set_learned_spells,
                user_id,
                resolved_innate_spells,
                character_id=char_id,
            )
    return get_character_by_id(char_id)

def apply_adventure_loadout(
    user_id: int,
    scenario: str,
    char_class: str,
    class_description: str = "",
    weapon_name: str = "",
    weapon_description: str = "",
    gear_map: dict | None = None,
    starting_items: list | None = None,
    attribute: str | None = None,
    combat_archetype: str | None = None,
    ability_medium: str | None = None,
    *,
    weapon_archetype_override: str | None = None,
    character_id: int | None = None,
    session_id: int | None = None,
    is_child: bool | None = None,
) -> dict:
    """Applies a scenario-specific class, weapon, and generated 18-slot starting equipment
    to the target character at adventure start. Clears previous temporary equipment
    so the character gets a fresh scenario-tailored loadout."""
    char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if not char:
        raise ValueError("No active character found for user.")
    char_id = char["id"]

    from mechanics.characters.persona.core import is_male_gender
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.items.clothing import can_equip_item_in_scenario
    from mechanics.items.envelope import serialize_item
    from mechanics.items.equipment.slots import (
        _get_weapon_handedness,
        _is_sealed_helmet_armor,
        derive_armor_coverage,
        is_enclosed_headwear,
        is_full_body_garment,
        is_full_undergarment_set,
        is_undergarment_slots_enabled,
        normalize_slot_alias,
    )
    from mechanics.items.weapons import (
        WEAPON_ARCHETYPES,
        build_custom_weapon_item,
        generate_random_equipment as gen_weapon,
    )
    from mechanics.system.input_sanitizer import sanitize_character_name, sanitize_prompt_lore
    from content.scenario_data import is_non_combat_scenario, is_anomalous_incursions_scenario

    char_class = sanitize_character_name(char_class or "Adventurer", max_len=60, fallback="Adventurer")
    class_description = sanitize_prompt_lore(class_description or "", max_len=CLASS_DESC_MAX)
    weapon_name = sanitize_character_name(weapon_name or "", max_len=80, fallback="")
    weapon_description = sanitize_prompt_lore(weapon_description or "", max_len=WEAPON_DESC_MAX)
    is_non_combat = is_non_combat_scenario(scenario)
    is_anomalous = is_anomalous_incursions_scenario(scenario)

    eff_gender = str(char.get("gender") or "Male")
    eff_male = is_male_gender(eff_gender)
    eff_sid = session_id or char.get("active_session_id")
    sess_meta = db.get_session_meta(int(eff_sid)) if eff_sid else None
    eff_is_child = bool(is_child) if is_child is not None else is_child_player_profile(sess_meta, char)
    undergarments_allowed = is_undergarment_slots_enabled(scenario, is_child=eff_is_child)

    eff_attr = (str(attribute).strip().lower() if attribute else char.get("attribute")) if is_anomalous else None
    eff_arch = (str(combat_archetype).strip().lower() if combat_archetype else char.get("combat_archetype")) if is_anomalous else None
    eff_med = (str(ability_medium).strip().lower() if ability_medium else char.get("ability_medium")) if is_anomalous else None

    clean_arch_override = sanitize_character_name(weapon_archetype_override or "", max_len=40, fallback="").lower()
    if clean_arch_override == "auto":
        clean_arch_override = ""

    _SLOT_DEFAULT_TYPES = {
        "Main Weapon": "Weapon",
        "Off-Hand Weapon": "Weapon",
        "Shield": "Shield",
        "Armor": "Armor",
        "Head": "Headwear",
        "Face": "Facewear",
        "Outer Top": "Clothing",
        "Inner Top": "Clothing",
        "Bottom": "Clothing",
        "Gloves": "Gloves",
        "Shoes": "Shoes",
        "Bra": "Bra",
        "Underwear": "Underwear",
        "Accessory 1": "Accessory",
        "Accessory 2": "Accessory",
        "Accessory 3": "Accessory",
        "Accessory 4": "Accessory",
        "Accessory 5": "Accessory",
    }
    _EQUIP_ORDER = (
        "Off-Hand Weapon",
        "Shield",
        "Armor",
        "Head",
        "Face",
        "Inner Top",
        "Outer Top",
        "Bottom",
        "Gloves",
        "Shoes",
        "Bra",
        "Underwear",
        "Accessory 1",
        "Accessory 2",
        "Accessory 3",
        "Accessory 4",
        "Accessory 5",
    )

    with UnitOfWork() as conn:
        # Clear existing inventory/equipment for this character
        conn.execute(
            "DELETE FROM inventory WHERE character_id=? OR (character_id IS NULL AND user_id=?)",
            (char_id, user_id)
        )
        # Update character's scenario, class, description, and 3-axis resonance (NULL for non-anomalous)
        conn.execute(
            """UPDATE characters
               SET scenario=?, char_class=?, class_description=?, gold=?, hp=max_hp, mp=max_mp, status_effects='[]',
                   attribute=?, combat_archetype=?, ability_medium=?
               WHERE id=?""",
            (scenario, char_class, class_description, cd.STARTING_GOLD, eff_attr, eff_arch, eff_med, char_id)
        )

        # 0. Seed 5 Fixed Innate Special Abilities for Anomalous Incursions before equipping gear
        if is_anomalous:
            innate_spells: list[str] = []
            try:
                if eff_attr and eff_arch and eff_med:
                    try:
                        from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids
                        innate_spells = list(build_awakened_kit_ids(eff_attr, eff_arch, eff_med))
                    except ImportError:
                        innate_spells = []
                if not innate_spells:
                    from mechanics.magic.spells.kits import get_anomalous_starting_innate_abilities
                    innate_spells = list(get_anomalous_starting_innate_abilities(char_class, scenario, class_description))
            except (NameError, UnboundLocalError):
                raise
            except Exception as e:
                log.warning(f"Failed resolving innate anomalous spells for user {user_id}: {e}")
            fresh_char = get_character_by_id(char_id) or char
            progress = db.get_skill_progress(fresh_char)
            progress["innate_spells"] = list(innate_spells)
            progress["equipped_granted_spells"] = []
            progress["empowered_granted_spells"] = []
            db.set_skill_progress(user_id, progress, char=fresh_char, character_id=char_id, session_id=session_id)
            db.set_learned_spells(user_id, list(innate_spells), char=fresh_char, character_id=char_id, session_id=session_id)

        # 1. Starting items / carried items
        if starting_items:
            raw_envelope_prefixes = ("[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]", "[CONSUMABLE_JSON]")
            for raw_entry in starting_items:
                if isinstance(raw_entry, dict):
                    item_name = sanitize_character_name(str(raw_entry.get("name") or ""), max_len=80, fallback="")
                    item_type = sanitize_character_name(str(raw_entry.get("item_type") or "Potion"), max_len=40, fallback="Potion")
                    raw_eff = str(raw_entry.get("effect") or raw_entry.get("description") or "")
                    effect = raw_eff if raw_eff.lstrip().startswith(raw_envelope_prefixes) else sanitize_prompt_lore(raw_eff, max_len=500)
                    try:
                        slot_cost = max(1, min(3, int(raw_entry.get("slot_cost", 1) or 1)))
                    except (TypeError, ValueError):
                        slot_cost = 1
                elif isinstance(raw_entry, (tuple, list)) and len(raw_entry) >= 4:
                    item_name = sanitize_character_name(str(raw_entry[0] or ""), max_len=80, fallback="")
                    item_type = sanitize_character_name(str(raw_entry[1] or "Potion"), max_len=40, fallback="Potion")
                    raw_eff = str(raw_entry[2] or "")
                    effect = raw_eff if raw_eff.lstrip().startswith(raw_envelope_prefixes) else sanitize_prompt_lore(raw_eff, max_len=500)
                    try:
                        slot_cost = max(1, min(3, int(raw_entry[3] or 1)))
                    except (TypeError, ValueError):
                        slot_cost = 1
                else:
                    continue
                if not item_name or item_type in ("Weapon", "Armor", "Shield"):
                    continue
                item_id = db.add_item(user_id, item_name, item_type, effect, slot_cost, character_id=char_id, session_id=session_id)
                default_slot = cd.DEFAULT_EQUIP_SLOT_FOR_ITEM_TYPE.get(item_type)
                if default_slot and item_id:
                    try:
                        db.equip_item(user_id, item_id, default_slot, character_id=char_id, session_id=session_id)
                    except ValueError as equip_err:
                        log.warning("Starter item %r could not be equipped to %s for user %s: %s", item_name, default_slot, user_id, equip_err)

        # Canonicalize incoming gear_map slots through normalize_slot_alias
        canonical_gear: dict[str, Any] = {}
        if isinstance(gear_map, dict):
            for raw_slot, raw_val in gear_map.items():
                if not raw_val:
                    continue
                hint = (
                    raw_val
                    if isinstance(raw_val, dict)
                    else {"name": raw_val[0], "description": raw_val[1] if len(raw_val) > 1 else ""}
                    if isinstance(raw_val, (tuple, list)) and raw_val
                    else {"name": str(raw_val)}
                )
                norm_slot = normalize_slot_alias(
                    str(raw_slot or ""),
                    hint,
                    scenario=scenario,
                    gender=eff_gender,
                    is_child=eff_is_child,
                )
                if not norm_slot or norm_slot not in _SLOT_DEFAULT_TYPES:
                    continue
                # Preserve explicit canonical keys over legacy duplicates
                if norm_slot == raw_slot or norm_slot not in canonical_gear:
                    canonical_gear[norm_slot] = raw_val

        # 2. Main Weapon first (determines 2H lock for Off-Hand Weapon / Shield)
        main_is_2h = False
        if not is_non_combat:
            main_entry = canonical_gear.get("Main Weapon")
            equipped_weapon = False
            preset_main_w_name = ""
            if isinstance(main_entry, dict):
                raw_w_eff = str(main_entry.get("effect") or "")
                entry_w_name = sanitize_character_name(str(main_entry.get("name") or ""), max_len=80, fallback="")
                has_serialized_weapon = raw_w_eff.lstrip().startswith(("[GEAR_JSON]", "[ITEM_JSON]"))
                if entry_w_name and has_serialized_weapon and (not weapon_name or entry_w_name.lower() == weapon_name.strip().lower()):
                    try:
                        w_cost = max(1, min(3, int(main_entry.get("slot_cost", 1) or 1)))
                    except (TypeError, ValueError):
                        w_cost = 1
                    w_dict = dict(main_entry)
                    w_dict["name"] = entry_w_name
                    w_dict["item_type"] = "Weapon"
                    w_dict["slot"] = "Main Weapon"
                    w_id = db.add_item(user_id, entry_w_name, "Weapon", raw_w_eff, w_cost, character_id=char_id, session_id=session_id)
                    if w_id:
                        try:
                            db.equip_item(user_id, w_id, "Main Weapon", character_id=char_id, session_id=session_id)
                            equipped_weapon = True
                            main_is_2h = _get_weapon_handedness(w_dict) == "2H"
                        except ValueError:
                            db.remove_item(user_id, w_id, character_id=char_id, session_id=session_id)
                elif entry_w_name:
                    preset_main_w_name = entry_w_name
            elif isinstance(main_entry, (tuple, list)) and main_entry:
                preset_main_w_name = sanitize_character_name(str(main_entry[0] or ""), max_len=80, fallback="")
            elif isinstance(main_entry, str):
                preset_main_w_name = sanitize_character_name(main_entry, max_len=80, fallback="")

            if not equipped_weapon:
                target_w_name = weapon_name or preset_main_w_name or f"{char_class or 'Adventurer'} Starter Weapon"
                if weapon_name or weapon_description or clean_arch_override:
                    w_item = build_custom_weapon_item(
                        target_w_name,
                        description=weapon_description,
                        scenario=scenario,
                        archetype_override=clean_arch_override or None,
                        tier=3,
                        preserve_exact_name=True,
                    )
                else:
                    w_item = gen_weapon(scenario=scenario, slot="Main Weapon", tier=3, name=target_w_name)
                main_is_2h = _get_weapon_handedness(w_item) == "2H"
                weapon_id = db.add_item(user_id, w_item["name"], "Weapon", w_item["effect"], w_item.get("slot_cost", 1), character_id=char_id, session_id=session_id)
                if weapon_id:
                    try:
                        db.equip_item(user_id, weapon_id, "Main Weapon", character_id=char_id, session_id=session_id)
                    except ValueError as equip_err:
                        log.warning("Starter weapon %r could not be equipped for user %s: %s", w_item.get("name"), user_id, equip_err)

        # 3. Remaining canonical 18-slot gear with strict gates & conflict awareness
        has_offhand_weapon = False
        has_full_suit_armor = False
        has_sealed_helmet_armor = False
        has_enclosed_head = False
        has_full_body_top = False
        has_full_ug_set = False
        one_hand_archs = [k for k, v in WEAPON_ARCHETYPES.items() if v.get("handedness") == "1H"]

        for slot in _EQUIP_ORDER:
            entry = canonical_gear.get(slot)
            if not entry:
                continue
            if is_non_combat and slot in ("Off-Hand Weapon", "Shield", "Armor"):
                continue
            if slot in ("Bra", "Underwear"):
                if not undergarments_allowed:
                    continue
                if slot == "Bra" and eff_male:
                    continue
                if slot == "Underwear" and has_full_ug_set:
                    continue
            if slot == "Off-Hand Weapon" and main_is_2h:
                continue
            if slot == "Shield" and (main_is_2h or has_offhand_weapon):
                continue
            if slot == "Outer Top" and has_full_suit_armor:
                continue
            if slot == "Head" and has_sealed_helmet_armor:
                continue
            if slot == "Face" and (has_enclosed_head or has_sealed_helmet_armor):
                continue
            if slot == "Bottom" and has_full_body_top:
                continue

            default_type = _SLOT_DEFAULT_TYPES[slot]
            cand_dict: dict[str, Any]
            if isinstance(entry, dict):
                gear_name = sanitize_character_name(str(entry.get("name") or ""), max_len=80, fallback="")
                if not gear_name:
                    continue
                gear_type = sanitize_character_name(str(entry.get("item_type") or default_type), max_len=40, fallback=default_type)
                raw_gear_eff = str(entry.get("effect") or entry.get("description") or "")
                if raw_gear_eff.lstrip().startswith(("[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]")):
                    gear_effect = raw_gear_eff
                elif slot in ("Outer Top", "Inner Top", "Bottom"):
                    raw_meta = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
                    desc_clean = sanitize_prompt_lore(raw_gear_eff, max_len=500)
                    c_payload_dict: dict[str, Any] = {
                        **raw_meta,
                        "name": gear_name,
                        "item_type": gear_type,
                        "slot": slot,
                    }
                    if desc_clean and not c_payload_dict.get("description"):
                        c_payload_dict["description"] = desc_clean
                    if is_non_combat:
                        c_payload_dict["is_narrative"] = True
                    gear_effect = serialize_item(c_payload_dict)
                else:
                    gear_effect = sanitize_prompt_lore(raw_gear_eff, max_len=500)
                try:
                    gear_slot_cost = max(1, min(3, int(entry.get("slot_cost", 1) or 1)))
                except (TypeError, ValueError):
                    gear_slot_cost = 1
                cand_dict = dict(entry)
                cand_dict["name"] = gear_name
                cand_dict["item_type"] = gear_type
                cand_dict["slot"] = slot
                cand_dict["effect"] = gear_effect
            elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
                gear_name = sanitize_character_name(str(entry[0] or ""), max_len=80, fallback="")
                if not gear_name:
                    continue
                gear_type = default_type
                raw_gear_eff = str(entry[1] or "")
                try:
                    gear_slot_cost = max(1, min(3, int(entry[2]) if len(entry) > 2 else 1))
                except (TypeError, ValueError):
                    gear_slot_cost = 1
                if slot == "Off-Hand Weapon":
                    if _get_weapon_handedness({"name": gear_name, "description": raw_gear_eff, "effect": raw_gear_eff, "item_type": "Weapon"}) != "1H":
                        continue
                    oh_w = gen_weapon(
                        scenario=scenario,
                        slot="Off-Hand Weapon",
                        tier=3,
                        archetype=one_hand_archs[0] if one_hand_archs else "dagger",
                        name=gear_name,
                    )
                    oh_meta = dict(oh_w.get("metadata") or {})
                    oh_meta["handedness"] = "1H"
                    oh_meta["slot"] = "Off-Hand Weapon"
                    if raw_gear_eff and not raw_gear_eff.lstrip().startswith("["):
                        oh_meta["description"] = sanitize_prompt_lore(raw_gear_eff, max_len=500)
                    gear_effect = serialize_item(oh_meta)
                    cand_dict = dict(oh_w)
                    cand_dict["effect"] = gear_effect
                    cand_dict["metadata"] = oh_meta
                else:
                    if raw_gear_eff.lstrip().startswith(("[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]")):
                        gear_effect = raw_gear_eff
                    elif slot in ("Outer Top", "Inner Top", "Bottom"):
                        desc_clean = sanitize_prompt_lore(raw_gear_eff, max_len=500)
                        c_payload: dict[str, Any] = {
                            "name": gear_name,
                            "item_type": gear_type,
                            "slot": slot,
                            "description": desc_clean,
                        }
                        if is_non_combat:
                            c_payload["is_narrative"] = True
                        gear_effect = serialize_item(c_payload)
                    else:
                        gear_effect = sanitize_prompt_lore(raw_gear_eff, max_len=500)
                    cand_dict = {
                        "name": gear_name,
                        "item_type": gear_type,
                        "slot": slot,
                        "effect": gear_effect,
                        "slot_cost": gear_slot_cost,
                    }
            else:
                continue

            if slot == "Off-Hand Weapon" and _get_weapon_handedness(cand_dict) != "1H":
                continue

            if not can_equip_item_in_scenario(cand_dict, slot, scenario, gender=eff_gender, is_child=eff_is_child)[0]:
                continue

            gear_id = db.add_item(user_id, gear_name, gear_type, gear_effect, gear_slot_cost, character_id=char_id, session_id=session_id)
            if gear_id:
                try:
                    db.equip_item(user_id, gear_id, slot, character_id=char_id, session_id=session_id)
                    if slot == "Off-Hand Weapon":
                        has_offhand_weapon = True
                    elif slot == "Armor" and derive_armor_coverage(cand_dict) == "full_suit":
                        has_full_suit_armor = True
                        if _is_sealed_helmet_armor(cand_dict):
                            has_sealed_helmet_armor = True
                    elif slot == "Head" and is_enclosed_headwear(cand_dict):
                        has_enclosed_head = True
                    elif slot in ("Inner Top", "Outer Top") and is_full_body_garment(cand_dict):
                        has_full_body_top = True
                    elif slot == "Bra" and is_full_undergarment_set(cand_dict):
                        has_full_ug_set = True
                except ValueError:
                    db.remove_item(user_id, gear_id, character_id=char_id, session_id=session_id)

        if is_anomalous:
            try:
                from mechanics.items.anomalous_gear import sync_equipped_anomalous_spells
                sync_equipped_anomalous_spells(user_id, character_id=char_id, session_id=session_id)
            except sqlite3.Error:
                raise
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as e:
                log.warning(f"Failed syncing anomalous spells after loadout for user {user_id}: {e}")

        return get_character_by_id(char_id)

def _apply_debug_stat_override(
    char: dict | None,
    *,
    settings: dict | None = None,
    session_id: int | None = None,
    active_pacts: list[dict] | None = None,
    active_grudges: list[dict] | None = None,
    pact_modifier_fn: Callable[..., dict] | None = None,
) -> dict | None:
    if not char:
        return char
    user_id = char.get("user_id")
    if not user_id:
        return char

    # Retroactively clean up existing bloated status effects in active sessions
    raw_status = char.get("status_effects")
    if isinstance(raw_status, str):
        try:
            parsed_status = json.loads(raw_status)
        except Exception:
            parsed_status = []
    else:
        parsed_status = raw_status or []
        
    cleaned_status = cd.sanitize_status_effects(parsed_status)
    # Overwrite the dict's status_effects so it heals itself on the next turn save
    char["status_effects"] = json.dumps(cleaned_status)

    raw_app = char.get("appearance_json")
    app_dict = {}
    if isinstance(raw_app, str) and raw_app.strip():
        try:
            app_dict = json.loads(raw_app)
        except Exception:
            app_dict = {}
    elif isinstance(raw_app, dict):
        app_dict = dict(raw_app)

    if not app_dict:
        from mechanics.intimacy import normalize_appearance
        is_m = any(kw in str(char.get("gender", "")).lower() for kw in ("male", "man", "boy")) and "female" not in str(char.get("gender", "")).lower()
        default_app = {"penis_size": "Average"} if is_m else {"breast_size": "Modest B-Cup"}
        app_dict = normalize_appearance(default_app, gender=char.get("gender", ""), race=char.get("race", "human"), scen_key=char.get("scenario", "fantasy"))
    else:
        from mechanics.intimacy import (
            classify_asset_size_tier,
            fuse_asset_size_and_texture,
            heal_asset_texture_for_context,
            heal_character_rear_appearance,
            normalize_asset_texture,
            normalize_stature_tier,
        )
        from mechanics.characters.persona import heal_physique_for_context
        if app_dict.get("stature"):
            app_dict["stature"] = normalize_stature_tier(str(app_dict["stature"]))
        if app_dict.get("physique"):
            norm_p = heal_physique_for_context(
                str(app_dict["physique"]),
                gender=str(char.get("gender", "")),
                stature=str(app_dict.get("stature") or "average"),
                race=str(char.get("race", "human")),
            )
            if norm_p:
                app_dict["physique"] = norm_p
        is_m = any(kw in str(char.get("gender", "")).lower() for kw in ("male", "man", "boy")) and "female" not in str(char.get("gender", "")).lower()
        eff_g = "male" if is_m else "female"
        sz_key = "penis_size" if is_m else "breast_size"
        raw_sz = str(app_dict.get(sz_key) or "")
        sz_tier = classify_asset_size_tier(raw_sz, eff_g) if raw_sz else "average"
        old_tex = str(app_dict.get("asset_texture") or "")
        healed_tex = ""
        if old_tex:
            healed_tex = heal_asset_texture_for_context(old_tex, gender=eff_g, size_tier=sz_tier)
            if healed_tex:
                app_dict["asset_texture"] = healed_tex
        if raw_sz and ((healed_tex and old_tex != healed_tex) or " & " in raw_sz):
            tex_for_fuse = healed_tex or normalize_asset_texture(raw_sz, gender=eff_g, size_tier=sz_tier)
            if tex_for_fuse:
                app_dict[sz_key] = fuse_asset_size_and_texture(raw_sz, tex_for_fuse, gender=eff_g)

        heal_character_rear_appearance(app_dict, race=str(char.get("race") or ""))
    char["appearance"] = app_dict

    # Preserve unmodified SQLite base stats, max_hp & max_mp before Pact or Debug projection
    char.setdefault(
        "_base_stats",
        {s: int(char.get(STAT_COLUMN[s]) or 1) for s in cd.STATS if STAT_COLUMN.get(s)},
    )
    char.setdefault("_base_max_hp", int(char.get("max_hp") or 100))
    _fallback_max_mp = cd.derive_mp(
        int(char.get("end_") or 1),
        int(char.get("int_") or 1),
        int(char.get("level") or 1),
    )
    if char.get("max_mp") is None:
        char["max_mp"] = _fallback_max_mp
        if char.get("mp") is None:
            char["mp"] = _fallback_max_mp
    char.setdefault("_base_max_mp", int(char.get("max_mp") if char.get("max_mp") is not None else _fallback_max_mp))

    if settings is None:
        settings = db.get_settings(user_id)
    stat_mode = settings.get("debug_stat_mode", "off")
    if stat_mode == "max":
        apex_stat = resolve_apex_stat(char.get("_base_stats") or char)
        for s in cd.STATS:
            col = STAT_COLUMN.get(s)
            if col:
                char[col] = cd.APEX_STAT_VALUE if apex_stat == s else cd.MAX_STAT_VALUE
    elif stat_mode == "min":
        for s in cd.STATS:
            col = STAT_COLUMN.get(s)
            if col:
                char[col] = cd.BASE_STAT_VALUE
    else:
        eff_sid = session_id or char.get("active_session_id")
        if active_pacts is not None or eff_sid:
            try:
                pacts = (
                    active_pacts
                    if active_pacts is not None
                    else db.get_player_active_pacts(int(eff_sid), int(user_id), character_id=char.get("id"))
                )
                grudges = (
                    active_grudges
                    if active_grudges is not None
                    else (db.get_session_active_grudges(int(eff_sid), holder_id=int(user_id)) if eff_sid else [])
                )
                if pacts or grudges:
                    mod_fn = pact_modifier_fn
                    if mod_fn is None:
                        from mechanics.magic.pacts.appraisal import apply_active_pact_modifiers
                        mod_fn = apply_active_pact_modifiers
                    char = mod_fn(char, pacts, active_grudges=grudges)
            except Exception:
                pass
    return char

def apply_stat_mode(user_id: int, mode: str):
    db.update_settings(user_id, debug_stat_mode=mode)
    return db.get_character(user_id)

def update_character_appearance(character_id: int, appearance_dict: dict) -> dict | None:
    char = get_character_by_id(character_id)
    if not char:
        return None
    from mechanics.intimacy import (
        normalize_appearance,
        strip_asset_texture_from_size,
        strip_rear_texture_from_size,
    )
    from mechanics.world.calendar import sanitize_player_birthday
    existing_app = dict(char.get("appearance") or {})
    char_gen = char.get("gender", "male")
    is_char_male = any(kw in str(char_gen).lower() for kw in ("male", "man", "boy")) and "female" not in str(char_gen).lower()
    raw_upd = dict(appearance_dict or {})
    clear_bday = bool(raw_upd.pop("clear_birthday", False))
    for k, v in raw_upd.items():
        if v is None:
            continue
        if k in ("stature", "physique", "rear_size") and str(v).strip().lower() in ("", "auto", "__auto__"):
            existing_app.pop(k, None)
            if k == "stature":
                existing_app.pop("height", None)
        elif k == "asset_texture" and str(v).strip().lower() in ("", "auto", "__auto__"):
            existing_app.pop("asset_texture", None)
            if existing_app.get("breast_size"):
                stripped_b = strip_asset_texture_from_size(str(existing_app["breast_size"]), gender="female")
                if stripped_b:
                    existing_app["breast_size"] = stripped_b
            if existing_app.get("penis_size"):
                stripped_p = strip_asset_texture_from_size(str(existing_app["penis_size"]), gender="male")
                if stripped_p:
                    existing_app["penis_size"] = stripped_p
        elif k == "rear_texture" and str(v).strip().lower() in ("", "auto", "__auto__"):
            existing_app.pop("rear_texture", None)
            if existing_app.get("rear_size"):
                stripped_r = strip_rear_texture_from_size(str(existing_app["rear_size"]))
                if stripped_r:
                    existing_app["rear_size"] = stripped_r
        else:
            existing_app[k] = v
    if is_char_male:
        existing_app.pop("breast_size", None)
    else:
        existing_app.pop("penis_size", None)
    if clear_bday or (
        "birthday_season" in raw_upd
        and str(raw_upd.get("birthday_season") or "").strip().lower() in ("", "none", "null", "clear", "unset")
    ):
        existing_app.pop("birthday_season", None)
        existing_app.pop("birthday_day", None)
        existing_app.pop("birthday_origin_season_length", None)
    norm_app = normalize_appearance(
        existing_app,
        gender=char_gen,
        race=char.get("race", "human"),
        scen_key=char.get("scenario", "fantasy"),
        desc=char.get("class_description", "")
    )
    if existing_app.get("origin_mode"):
        norm_app["origin_mode"] = existing_app["origin_mode"]
    if existing_app.get("student_grade"):
        norm_app["student_grade"] = existing_app["student_grade"]
    bday_norm_upd = sanitize_player_birthday(
        existing_app.get("birthday_season"),
        existing_app.get("birthday_day"),
        existing_app.get("birthday_origin_season_length"),
        strict=False,
    )
    if bday_norm_upd:
        norm_app.update(bday_norm_upd)
    else:
        norm_app.pop("birthday_season", None)
        norm_app.pop("birthday_day", None)
        norm_app.pop("birthday_origin_season_length", None)
    with get_conn() as conn:
        conn.execute(
            "UPDATE characters SET appearance_json=? WHERE id=?",
            (json.dumps(norm_app), character_id)
        )
    return get_character_by_id(character_id)

def _seed_character_cache_aliases(
    res: Optional[dict[str, Any]],
    *,
    session_id: Optional[int] = None,
    settings: Optional[dict[str, Any]] = None,
    conn: Any = None,
) -> None:
    """Seeds canonical character UoW cache keys across `get_character` and `get_character_by_id`."""
    if settings is not None or not isinstance(res, dict) or not res.get("id"):
        return
    cid = int(res["id"])
    uid = int(res["user_id"]) if res.get("user_id") is not None else 0
    active_sid = int(res["active_session_id"]) if res.get("active_session_id") else None
    eff_sid = int(session_id) if session_id is not None else active_sid
    snap = uow_fast_copy(res)
    if session_id is None or active_sid == int(session_id):
        uow_cache_set(("character_by_id", cid), snap, conn=conn)
    if uid:
        uow_cache_set(("canonical_user_id", uid), uid, conn=conn)
        if eff_sid is not None:
            uow_cache_set(("character", uid, eff_sid, None), snap, conn=conn)
        if res.get("is_active"):
            uow_cache_set(("character", uid, None, None), snap, conn=conn)


def get_character(
    user_id: int,
    session_id: int | None = None,
    *,
    settings: dict | None = None,
    include_overrides: bool = True,
):
    user_id = resolve_canonical_user_id(user_id)
    eff_mode = None if settings is None else str(settings.get("debug_stat_mode", "off"))
    cache_key = (
        "character",
        int(user_id),
        int(session_id) if session_id is not None else None,
        eff_mode,
    )
    if not include_overrides and settings is None:
        hit_full, cached_full = uow_cache_get(cache_key)
        if hit_full:
            return uow_fast_copy(cached_full)
        raw_cache_key = (
            "character_raw",
            int(user_id),
            int(session_id) if session_id is not None else None,
        )
        hit_raw, cached_raw = uow_cache_get(raw_cache_key)
        if hit_raw:
            return uow_fast_copy(cached_raw)
    else:
        hit, cached = uow_cache_get(cache_key)
        if hit:
            return uow_fast_copy(cached)
    with get_conn() as conn:
        row = None
        if session_id is not None:
            row = conn.execute(
                """SELECT c.*
                   FROM characters c
                   JOIN sessions s ON s.character_id = c.id
                   WHERE s.id = ? AND c.user_id = ?
                   LIMIT 1""",
                (int(session_id), user_id),
            ).fetchone()
            if not row:
                row = conn.execute(
                    """SELECT * FROM characters
                       WHERE user_id = ? AND active_session_id = ?
                       ORDER BY is_active DESC, id DESC
                       LIMIT 1""",
                    (user_id, int(session_id)),
                ).fetchone()
            if row:
                if not include_overrides and settings is None:
                    res_raw = dict(row)
                    uow_cache_set(
                        ("character_raw", int(user_id), int(session_id)),
                        res_raw,
                        conn=conn,
                        copy_value=True,
                    )
                    return res_raw
                res = _apply_debug_stat_override(dict(row), settings=settings, session_id=int(session_id))
                uow_cache_set(cache_key, res, conn=conn, copy_value=True)
                _seed_character_cache_aliases(res, session_id=int(session_id), settings=settings, conn=conn)
                return res
        row = conn.execute("SELECT * FROM characters WHERE user_id=? AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if not row:
            row = conn.execute("SELECT * FROM characters WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
            if row and not is_in_readonly_uow():
                conn.execute("UPDATE characters SET is_active=1 WHERE id=?", (row["id"],))
        if not include_overrides and settings is None:
            res_raw = dict(row) if row else None
            uow_cache_set(
                ("character_raw", int(user_id), int(session_id) if session_id is not None else None),
                res_raw,
                conn=conn,
                copy_value=True,
            )
            return res_raw
        res = _apply_debug_stat_override(dict(row), settings=settings, session_id=session_id) if row else None
        uow_cache_set(cache_key, res, conn=conn, copy_value=True)
        _seed_character_cache_aliases(res, session_id=session_id, settings=settings, conn=conn)
        return res

def get_session_player_character(session_id_or_session: int | dict | None) -> dict | None:
    """Retrieves the active player character associated with a session."""
    if not session_id_or_session:
        return None
    session_id = None
    character_id = None
    host_user_id = None
    if isinstance(session_id_or_session, dict):
        session_id = session_id_or_session.get("id")
        character_id = session_id_or_session.get("character_id")
        host_user_id = session_id_or_session.get("host_user_id")
    elif isinstance(session_id_or_session, (int, float)):
        session_id = int(session_id_or_session)

    if character_id:
        char = get_character_by_id(character_id)
        if char:
            return char

    if session_id:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT c.* FROM characters c JOIN sessions s ON (s.character_id = c.id OR c.active_session_id = s.id) WHERE s.id = ? LIMIT 1",
                (session_id,)
            ).fetchone()
            if row:
                return _apply_debug_stat_override(dict(row))

    if host_user_id:
        char = get_character(host_user_id)
        if char:
            return char

    if session_id:
        with get_conn() as conn:
            s_row = conn.execute("SELECT character_id, host_user_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if s_row:
                if s_row["character_id"]:
                    c = get_character_by_id(s_row["character_id"])
                    if c:
                        return c
                if s_row["host_user_id"]:
                    c = get_character(s_row["host_user_id"])
                    if c:
                        return c
    return None

def get_session_player_gender(session_id_or_session: int | dict | str | None) -> str:
    """Returns the canonical gender string of the player character in a session, or empty string.

    Optimized with fast in-memory extraction and single-query indexed projection,
    handling NULL character_id and active_session_id links safely.
    """
    if not session_id_or_session:
        return ""

    # Fast in-memory check if dictionary
    if isinstance(session_id_or_session, dict):
        for k in ("player_gender", "character_gender", "gender"):
            val = session_id_or_session.get(k)
            if val and str(val).strip():
                return str(val).strip()
        char_obj = session_id_or_session.get("character")
        if isinstance(char_obj, dict) and char_obj.get("gender"):
            return str(char_obj["gender"]).strip()
        session_id = session_id_or_session.get("id")
    else:
        try:
            session_id = int(session_id_or_session)
        except (ValueError, TypeError):
            session_id = None

    if session_id:
        try:
            with get_conn() as conn:
                row = conn.execute(
                    "SELECT c.gender FROM characters c "
                    "JOIN sessions s ON (s.character_id = c.id OR c.active_session_id = s.id) "
                    "WHERE s.id = ? AND c.gender IS NOT NULL AND c.gender != '' LIMIT 1",
                    (session_id,)
                ).fetchone()
                if row and row["gender"]:
                    return str(row["gender"]).strip()

                # Fallback to host user active character
                row2 = conn.execute(
                    "SELECT c.gender FROM characters c "
                    "JOIN sessions s ON s.host_user_id = c.user_id "
                    "WHERE s.id = ? AND c.is_active = 1 AND c.gender IS NOT NULL AND c.gender != '' LIMIT 1",
                    (session_id,)
                ).fetchone()
                if row2 and row2["gender"]:
                    return str(row2["gender"]).strip()
        except Exception as exc:
            log.debug("Failed fast resolution of character gender for session %s: %s", session_id, exc)

    # Safe fallback to full object resolution
    char = get_session_player_character(session_id_or_session)
    if char and char.get("gender"):
        return str(char["gender"]).strip()
    return ""

def get_character_by_id(character_id: int, *, include_overrides: bool = True):
    cid = int(character_id or 0)
    if cid:
        hit, cached = uow_cache_get(("character_by_id", cid))
        if hit:
            return uow_fast_copy(cached)
        if not include_overrides:
            hit_raw, cached_raw = uow_cache_get(("character_by_id_raw", cid))
            if hit_raw:
                return uow_fast_copy(cached_raw)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM characters WHERE id=?", (character_id,)).fetchone()
        if not include_overrides:
            res_raw = dict(row) if row else None
            if cid:
                uow_cache_set(("character_by_id_raw", cid), res_raw, conn=conn, copy_value=True)
            return res_raw
        res = _apply_debug_stat_override(dict(row)) if row else None
        if cid:
            uow_cache_set(("character_by_id", cid), res, conn=conn, copy_value=True)
            _seed_character_cache_aliases(res, conn=conn)
        return res

def get_user_characters(user_id: int) -> list[dict]:
    user_id = resolve_canonical_user_id(user_id)
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM characters WHERE user_id=? ORDER BY id ASC", (user_id,)).fetchall()
        if not rows:
            return []
        s_row = conn.execute("SELECT * FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
        settings = dict(s_row) if s_row else {}
        sids = sorted({int(r["active_session_id"]) for r in rows if r["active_session_id"]})
        pacts_by_sid: dict[int, list[dict]] = {}
        grudges_by_sid: dict[int, list[dict]] = {}
        if sids and settings.get("debug_stat_mode", "off") not in ("max", "min"):
            from .contracts import _ensure_contracts_v52_tables, _hydrate_contract_row
            _ensure_contracts_v52_tables(conn)
            sids_json = json.dumps(sids)
            uid_str = str(int(user_id))
            p_rows = conn.execute(
                """SELECT * FROM session_entity_contracts
                   WHERE session_id IN (SELECT value FROM json_each(?))
                     AND holder_type = 'player'
                     AND holder_id = ?
                     AND status = 'active'
                   ORDER BY id ASC""",
                (sids_json, uid_str),
            ).fetchall()
            for pr in p_rows:
                hd = _hydrate_contract_row(pr)
                pacts_by_sid.setdefault(int(hd["session_id"]), []).append(hd)
            g_rows = conn.execute(
                """SELECT * FROM session_contract_grudges
                   WHERE session_id IN (SELECT value FROM json_each(?))
                     AND holder_id = ?
                     AND status = 'active'""",
                (sids_json, uid_str),
            ).fetchall()
            for gr in g_rows:
                gd = dict(gr)
                grudges_by_sid.setdefault(int(gd["session_id"]), []).append(gd)
    out: list[dict] = []
    for r in rows:
        rd = dict(r)
        r_sid = int(rd["active_session_id"]) if rd.get("active_session_id") else None
        cid = rd.get("id")
        char_pacts = (
            [
                p
                for p in pacts_by_sid.get(r_sid, [])
                if p.get("character_id") in (None, 0, cid)
            ]
            if r_sid is not None
            else []
        )
        out.append(
            _apply_debug_stat_override(
                rd,
                settings=settings,
                session_id=r_sid,
                active_pacts=char_pacts,
                active_grudges=grudges_by_sid.get(r_sid, []) if r_sid is not None else [],
            )
        )
    return out

def switch_character(user_id: int, character_id_or_name) -> dict | None:
    chars = get_user_characters(user_id)
    if not chars:
        return None

    target = None
    if isinstance(character_id_or_name, int):
        target = next((c for c in chars if c["id"] == character_id_or_name), None)
    else:
        name_str = str(character_id_or_name).strip().lower()
        target = next((c for c in chars if c["name"].lower() == name_str), None)

    if not target:
        return None

    with UnitOfWork() as conn:
        conn.execute("UPDATE characters SET is_active=0 WHERE user_id=?", (user_id,))
        conn.execute("UPDATE characters SET is_active=1 WHERE id=?", (target["id"],))
    return get_character_by_id(target["id"])

def set_character_active_session(character_id: int, session_id: int | None) -> bool:
    """Updates the active session ID for a character (Invariant 3)."""
    if not character_id:
        return False
    with get_conn() as conn:
        cur = conn.execute("UPDATE characters SET active_session_id=? WHERE id=?", (session_id, character_id))
        return cur.rowcount > 0

def delete_character(user_id: int, character_id: int = None) -> bool:
    with UnitOfWork() as conn:
        if character_id is None:
            char = db.get_character(user_id)
            if not char:
                return False
            target_id = char["id"]
            was_active = True
        else:
            char = get_character_by_id(character_id)
            if not char or char["user_id"] != user_id:
                return False
            target_id = char["id"]
            was_active = bool(char.get("is_active"))

        active_sess_id = char.get("active_session_id")
        owned_sess_rows = conn.execute(
            "SELECT id FROM sessions WHERE character_id=?",
            (target_id,),
        ).fetchall()
        candidate_sids = {int(r["id"]) for r in owned_sess_rows if r and r["id"]}
        if active_sess_id:
            candidate_sids.add(int(active_sess_id))

        conn.execute("DELETE FROM inventory WHERE character_id=?", (target_id,))
        conn.execute("DELETE FROM adventure_saves WHERE character_id=?", (target_id,))
        conn.execute("DELETE FROM characters WHERE id=?", (target_id,))

        remaining = conn.execute("SELECT id FROM characters WHERE user_id=? ORDER BY id DESC", (user_id,)).fetchall()
        if not remaining:
            user_sessions = conn.execute("SELECT session_id FROM session_members WHERE user_id=?", (user_id,)).fetchall()
            for us in user_sessions:
                if us and us["session_id"]:
                    candidate_sids.add(int(us["session_id"]))
            conn.execute("DELETE FROM inventory WHERE user_id=?", (user_id,))
            conn.execute("DELETE FROM user_settings WHERE user_id=?", (user_id,))
        elif was_active:
            conn.execute("UPDATE characters SET is_active=1 WHERE id=?", (remaining[0]["id"],))

        for sid in sorted(candidate_sids):
            same_user_other_char = conn.execute(
                "SELECT id FROM characters WHERE user_id=? AND active_session_id=? ORDER BY id DESC LIMIT 1",
                (user_id, sid),
            ).fetchone()
            other_member_rows = conn.execute(
                "SELECT user_id FROM session_members WHERE session_id=? AND user_id!=? ORDER BY COALESCE(joined_at, 0) ASC, rowid ASC",
                (sid, user_id),
            ).fetchall()
            other_uids = [int(r["user_id"]) for r in other_member_rows if r and r["user_id"] is not None]
            if not other_uids:
                other_active_rows = conn.execute(
                    "SELECT user_id FROM characters WHERE active_session_id=? AND user_id!=? ORDER BY id ASC",
                    (sid, user_id),
                ).fetchall()
                other_uids = [int(r["user_id"]) for r in other_active_rows if r and r["user_id"] is not None]

            if same_user_other_char:
                same_other_cid = int(same_user_other_char["id"])
                conn.execute(
                    "UPDATE OR IGNORE contacts SET character_id=? WHERE session_id=? AND character_id=?",
                    (same_other_cid, sid, target_id),
                )
                conn.execute(
                    """UPDATE world_events
                       SET implicated_contact_id = (
                           SELECT c_keep.id FROM contacts c_old
                           JOIN contacts c_keep
                             ON c_keep.session_id = c_old.session_id
                            AND c_keep.npc_id = c_old.npc_id
                            AND c_keep.character_id = ?
                           WHERE c_old.id = world_events.implicated_contact_id
                             AND c_old.session_id = ?
                             AND c_old.character_id = ?
                           LIMIT 1
                       )
                       WHERE session_id = ?
                         AND implicated_contact_id IN (
                             SELECT id FROM contacts WHERE session_id = ? AND character_id = ?
                         )""",
                    (same_other_cid, sid, target_id, sid, sid, target_id),
                )
                conn.execute(
                    "UPDATE sessions SET character_id=?, updated_at=? WHERE id=? AND character_id=?",
                    (same_other_cid, time.time(), sid, target_id),
                )
                continue

            if not other_uids:
                conn.execute("DELETE FROM session_members WHERE session_id=?", (sid,))
                _delete_session_records(conn, sid)
            else:
                conn.execute("DELETE FROM session_members WHERE session_id=? AND user_id=?", (sid, user_id))
                sess_row = conn.execute(
                    "SELECT host_user_id, character_id, turn_order, current_turn_index, pending_picks_json FROM sessions WHERE id=?",
                    (sid,),
                ).fetchone()
                if sess_row:
                    try:
                        raw_order = json.loads(sess_row["turn_order"] or "[]")
                    except Exception:
                        raw_order = []
                    clean_old = [int(u) for u in raw_order if u is not None]
                    old_idx = int(sess_row["current_turn_index"] or 0)
                    old_active_uid = clean_old[old_idx % len(clean_old)] if clean_old else None
                    new_order = [u for u in clean_old if u != int(user_id)]
                    if not new_order:
                        new_order = list(dict.fromkeys(other_uids))
                    if not new_order:
                        new_turn_idx = 0
                    elif old_active_uid is not None and old_active_uid in new_order:
                        new_turn_idx = new_order.index(old_active_uid)
                    else:
                        norm_old_idx = (old_idx % len(clean_old)) if clean_old else 0
                        new_turn_idx = norm_old_idx % len(new_order)

                    try:
                        picks = json.loads(sess_row["pending_picks_json"] or "{}")
                        if not isinstance(picks, dict):
                            picks = {}
                    except Exception:
                        picks = {}
                    picks.pop(str(user_id), None)

                    new_host_uid = sess_row["host_user_id"]
                    new_char_id = sess_row["character_id"]
                    if new_host_uid is None or int(new_host_uid) == int(user_id):
                        new_host_uid = int(other_uids[0])
                    if (
                        new_char_id is None
                        or int(new_char_id) == int(target_id)
                        or (sess_row["host_user_id"] is not None and int(sess_row["host_user_id"]) == int(user_id))
                    ):
                        lookup_uid = int(new_host_uid) if new_host_uid is not None else int(other_uids[0])
                        host_char = (
                            conn.execute(
                                "SELECT id FROM characters WHERE user_id=? AND active_session_id=? ORDER BY id DESC LIMIT 1",
                                (lookup_uid, sid),
                            ).fetchone()
                            or conn.execute(
                                "SELECT id FROM characters WHERE user_id=? AND is_active=1 ORDER BY id DESC LIMIT 1",
                                (lookup_uid,),
                            ).fetchone()
                            or conn.execute(
                                "SELECT id FROM characters WHERE user_id=? ORDER BY id DESC LIMIT 1",
                                (lookup_uid,),
                            ).fetchone()
                        )
                        new_char_id = int(host_char["id"]) if host_char else None

                    if new_char_id is not None:
                        conn.execute(
                            "UPDATE OR IGNORE contacts SET character_id=? WHERE session_id=? AND character_id=?",
                            (new_char_id, sid, target_id),
                        )
                        conn.execute(
                            """UPDATE world_events
                               SET implicated_contact_id = (
                                   SELECT c_keep.id FROM contacts c_old
                                   JOIN contacts c_keep
                                     ON c_keep.session_id = c_old.session_id
                                    AND c_keep.npc_id = c_old.npc_id
                                    AND c_keep.character_id = ?
                                   WHERE c_old.id = world_events.implicated_contact_id
                                     AND c_old.session_id = ?
                                     AND c_old.character_id = ?
                                   LIMIT 1
                               )
                               WHERE session_id = ?
                                 AND implicated_contact_id IN (
                                     SELECT id FROM contacts WHERE session_id = ? AND character_id = ?
                                 )""",
                            (new_char_id, sid, target_id, sid, sid, target_id),
                        )

                    conn.execute(
                        """UPDATE sessions
                           SET host_user_id=?, character_id=?, turn_order=?, current_turn_index=?, pending_picks_json=?, updated_at=?
                           WHERE id=?""",
                        (
                            new_host_uid,
                            new_char_id,
                            json.dumps(new_order),
                            new_turn_idx,
                            json.dumps(picks),
                            time.time(),
                            sid,
                        ),
                    )

        conn.execute("DELETE FROM contacts WHERE character_id=?", (target_id,))
        if not remaining:
            conn.execute("DELETE FROM session_members WHERE user_id=?", (user_id,))
        return True

def update_character_fields(
    user_id: int,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
    **fields,
):
    if not fields:
        return
    direct_char_id = int(character_id) if (character_id and "name" not in fields) else None
    if direct_char_id is not None:
        target_char_id = direct_char_id
    else:
        char = get_character_by_id(character_id, include_overrides=False) if character_id else None
        if not char:
            char = db.get_character(user_id, session_id=session_id, include_overrides=False)
        if not char:
            return
        target_char_id = int(char["id"])
        from mechanics.system.input_sanitizer import sanitize_character_name
        if "name" in fields and fields["name"] is not None:
            fields["name"] = sanitize_character_name(str(fields["name"]), max_len=HERO_NAME_MAX, fallback=char.get("name") or "Adventurer")
    from mechanics.system.input_sanitizer import sanitize_character_name, sanitize_prompt_lore
    if "char_class" in fields and fields["char_class"] is not None:
        fields["char_class"] = sanitize_character_name(str(fields["char_class"]), max_len=60, fallback="Adventurer")
    if "gender" in fields and fields["gender"] is not None:
        fields["gender"] = sanitize_character_name(str(fields["gender"]), max_len=CUSTOM_GENDER_MAX, fallback="Male")
    if "race" in fields and fields["race"] is not None:
        fields["race"] = sanitize_character_name(str(fields["race"]), max_len=CUSTOM_RACE_MAX, fallback="human")
    if "class_description" in fields and fields["class_description"] is not None:
        fields["class_description"] = sanitize_prompt_lore(str(fields["class_description"]), max_len=CLASS_DESC_MAX)
    if "race_description" in fields and fields["race_description"] is not None:
        fields["race_description"] = sanitize_prompt_lore(str(fields["race_description"]), max_len=RACE_DESC_MAX)
    cols = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as conn:
        cur = conn.execute(
            f"UPDATE characters SET {cols} WHERE id=?",
            (*fields.values(), target_char_id),
        )
        if direct_char_id is not None and cur.rowcount == 0:
            if conn.execute("SELECT 1 FROM characters WHERE id=?", (direct_char_id,)).fetchone() is None:
                fallback_char = db.get_character(user_id, session_id=session_id, include_overrides=False)
                if fallback_char and fallback_char.get("id"):
                    conn.execute(
                        f"UPDATE characters SET {cols} WHERE id=?",
                        (*fields.values(), int(fallback_char["id"])),
                    )

def apply_hp_mp_delta(
    user_id: int,
    hp_delta: int = 0,
    mp_delta: int = 0,
    gold_delta: int = 0,
    temp_hp_delta: int = 0,
    *,
    character_id: int | None = None,
    session_id: int | None = None,
    char: dict | None = None,
    effective_max_hp: int | None = None,
    effective_max_mp: int | None = None,
):
    if not (isinstance(char, dict) and char.get("id")):
        char = None
        if character_id:
            cached_c = get_character_by_id(int(character_id))
            if isinstance(cached_c, dict) and (
                session_id is None or cached_c.get("active_session_id") == int(session_id)
            ):
                char = cached_c
            else:
                with get_conn() as conn:
                    row = conn.execute("SELECT * FROM characters WHERE id=?", (int(character_id),)).fetchone()
                    char = _apply_debug_stat_override(dict(row), session_id=session_id) if row else None
        if not char:
            char = db.get_character(user_id, session_id=session_id)
    if not char:
        return None
    
    current_temp_hp = char.get("temp_hp", 0)
    current_hp = char.get("hp", 0)
    _c_lvl_fb = max(1, int(char.get("level") or 1))
    _raw_char_max_hp = char.get("max_hp")
    _fallback_max_hp = cd.derive_hp(int(char.get("end_") or 1), _c_lvl_fb)
    cap_max_hp = int(effective_max_hp) if effective_max_hp is not None else int(_raw_char_max_hp if _raw_char_max_hp is not None else _fallback_max_hp)
    _raw_char_max_mp = char.get("max_mp")
    _fallback_max_mp = cd.derive_mp(int(char.get("end_") or 1), int(char.get("int_") or 1), _c_lvl_fb)
    cap_max_mp = int(effective_max_mp) if effective_max_mp is not None else int(_raw_char_max_mp if _raw_char_max_mp is not None else _fallback_max_mp)
    
    # Handle damage absorption through Temp HP
    if hp_delta < 0:
        damage = abs(hp_delta)
        if current_temp_hp >= damage:
            new_temp_hp = current_temp_hp - damage
            new_hp = current_hp
        else:
            remaining_damage = damage - current_temp_hp
            new_temp_hp = 0
            new_hp = max(0, min(cap_max_hp, current_hp - remaining_damage))
    else:
        # Healing only applies to base HP, never Temp HP
        new_temp_hp = current_temp_hp
        new_hp = max(0, min(cap_max_hp, current_hp + hp_delta))
        
    # Apply explicit temp HP buffs/drains
    if temp_hp_delta != 0:
        if temp_hp_delta > 0:
            new_temp_hp = max(current_temp_hp, temp_hp_delta)
        else:
            new_temp_hp = max(0, new_temp_hp + temp_hp_delta)
        
    new_mp = max(0, min(cap_max_mp, char.get("mp", 0) + mp_delta))
    new_gold = max(0, char.get("gold", 0) + gold_delta)
    if (
        new_hp == current_hp
        and new_temp_hp == current_temp_hp
        and new_mp == char.get("mp", 0)
        and new_gold == char.get("gold", 0)
    ):
        return dict(char)
    if character_id or session_id is not None:
        with get_conn() as conn:
            conn.execute(
                "UPDATE characters SET hp=?, temp_hp=?, mp=?, gold=? WHERE id=?",
                (new_hp, new_temp_hp, new_mp, new_gold, int(char["id"])),
            )
            return {**char, "hp": new_hp, "temp_hp": new_temp_hp, "mp": new_mp, "gold": new_gold}
    db.update_character_fields(user_id, hp=new_hp, temp_hp=new_temp_hp, mp=new_mp, gold=new_gold)
    return {**char, "hp": new_hp, "temp_hp": new_temp_hp, "mp": new_mp, "gold": new_gold}

def apply_turn_regen(
    user_id: int,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
    char: dict | None = None,
    effective_max_hp: int | None = None,
    effective_max_mp: int | None = None,
):
    """Passive HP/MP regen tied to effective Endurance/Intelligence and END 7 / INT 4 breakpoints."""
    if not (isinstance(char, dict) and char.get("id")):
        char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if not char or char.get("hp", 0) <= 0:
        return None
    eff_end = max(1, int(char.get("end_") or 1))
    eff_int = max(1, int(char.get("int_") or 1))
    hp_delta = cd.hp_regen(eff_end)
    mp_delta = cd.mp_regen(eff_end, eff_int)
    resolved_cap_hp = effective_max_hp
    resolved_cap_mp = effective_max_mp
    try:
        from mechanics.attributes import evaluate_attribute_passives
        from mechanics.combat.attributes import compute_actor_effective_caps, compute_effective_special_modifiers

        eq_list_rg: list[dict] = []
        raw_eq_rg = char.get("equipped_items")
        if isinstance(raw_eq_rg, list):
            eq_list_rg = [it for it in raw_eq_rg if isinstance(it, dict)]
        elif user_id:
            eq_map_rg = db.get_equipment(user_id, char=char, session_id=session_id) or {}
            eq_list_rg = [v for v in eq_map_rg.values() if isinstance(v, dict)]
        spec_rg = compute_effective_special_modifiers(char, eq_list_rg)
        eff_stats_rg = spec_rg.get("effective") or {}
        base_stats_rg = char.get("_base_stats") if isinstance(char.get("_base_stats"), dict) else (spec_rg.get("base") or {})
        eff_end = max(1, int(eff_stats_rg.get("END", eff_end) or eff_end))
        eff_int = max(1, int(eff_stats_rg.get("INT", eff_int) or eff_int))
        hp_delta = cd.hp_regen(eff_end)
        mp_delta = cd.mp_regen(eff_end, eff_int)
        bp_rg = evaluate_attribute_passives(eff_stats_rg, base_stats_rg, actor_role="player", is_non_combat=False)["combat_mods"]
        hp_delta += int(bp_rg.get("hp_regen_bonus", 0) or 0)
        if int(bp_rg.get("hp_regen_floor", 0) or 0) > 0:
            hp_delta = max(hp_delta, int(bp_rg["hp_regen_floor"]))
        mp_delta += int(bp_rg.get("mp_regen_bonus", 0) or 0)
        if resolved_cap_hp is None or resolved_cap_mp is None:
            c_hp, c_mp = compute_actor_effective_caps(
                char,
                eq_list_rg,
                scenario=str(char.get("scenario") or ""),
                session_id=session_id,
            )
            if resolved_cap_hp is None:
                resolved_cap_hp = c_hp
            if resolved_cap_mp is None:
                resolved_cap_mp = c_mp
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return db.apply_hp_mp_delta(
        user_id,
        hp_delta=hp_delta,
        mp_delta=mp_delta,
        character_id=char.get("id"),
        session_id=session_id,
        char=char,
        effective_max_hp=resolved_cap_hp,
        effective_max_mp=resolved_cap_mp,
    )

def set_status_effects(
    user_id: int,
    effects: list,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
):
    new_se = json.dumps(effects, default=str)
    if character_id:
        cid_int = int(character_id)
        hit_c, cached_c = uow_cache_get(("character_by_id", cid_int))
        if hit_c and isinstance(cached_c, dict):
            cur_raw_c = cached_c.get("status_effects")
            cur_cmp_c = (
                json.dumps(cur_raw_c, default=str)
                if isinstance(cur_raw_c, list)
                else (cur_raw_c if isinstance(cur_raw_c, str) and cur_raw_c != "" else "[]")
            )
            if cur_cmp_c == new_se:
                return
            with get_conn() as conn:
                conn.execute("UPDATE characters SET status_effects=? WHERE id=?", (new_se, cid_int))
            return
        with get_conn() as conn:
            cur = conn.execute(
                "UPDATE characters SET status_effects=? WHERE id=? AND COALESCE(NULLIF(status_effects, ''), '[]') != ?",
                (new_se, cid_int, new_se),
            )
            if cur.rowcount > 0:
                return
            if conn.execute("SELECT 1 FROM characters WHERE id=?", (cid_int,)).fetchone() is not None:
                return
    char = db.get_character(user_id, session_id=session_id, include_overrides=False)
    if not char:
        return
    cur_raw = char.get("status_effects")
    cur_cmp = cur_raw if isinstance(cur_raw, str) and cur_raw != "" else "[]"
    if cur_cmp == new_se:
        return
    with get_conn() as conn:
        conn.execute(
            "UPDATE characters SET status_effects=? WHERE id=? AND COALESCE(NULLIF(status_effects, ''), '[]') != ?",
            (new_se, int(char["id"]), new_se),
        )

def get_status_effects(
    user_id: int,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
) -> list:
    char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if not char:
        return []
    raw = char.get("status_effects")
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except Exception:
            return []
    return raw if isinstance(raw, list) else []

def remove_status_effect(
    user_id: int,
    effect_name: str,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
):
    effects = get_status_effects(user_id, session_id=session_id, character_id=character_id)
    target = str(effect_name).strip().lower()
    new_effects = [e for e in effects if (e.get("name", "").lower() if isinstance(e, dict) else str(e).lower()) != target]
    set_status_effects(user_id, new_effects, session_id=session_id, character_id=character_id)

def add_status_effect(
    user_id: int,
    effect: str | dict,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
):
    effects = get_status_effects(user_id, session_id=session_id, character_id=character_id)
    eff_str = effect if isinstance(effect, str) else effect.get("name", str(effect))
    if not any((e if isinstance(e, str) else e.get("name", "")) == eff_str for e in effects):
        effects.append(effect)
        set_status_effects(user_id, effects, session_id=session_id, character_id=character_id)

get_active_character = get_character

def heal_full(user_id: int, *, session_id: int | None = None, character_id: int | None = None):
    char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if char:
        db.update_character_fields(
            user_id,
            session_id=session_id,
            character_id=char.get("id"),
            hp=char["max_hp"],
            mp=char["max_mp"],
        )

def set_hp_to_one(user_id: int, *, session_id: int | None = None, character_id: int | None = None):
    char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if char:
        db.update_character_fields(user_id, session_id=session_id, character_id=char.get("id"), hp=1)

def bump_stat(
    user_id: int,
    stat: str,
    amount: int = 1,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
    allow_apex: bool = False,
):
    """Increase a stat and recompute any derived values that depend on it
    (max HP from END + level, max MP from END + INT + level, inventory capacity
    is computed live from STR so nothing to store there). Clamps to
    cd.MAX_STAT_VALUE unless `allow_apex=True` (reserved for sanctioned Tier-11
    ascension via spend_stat_point), and never demotes an existing Apex 11."""
    char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if not char:
        return
    target_cid = char["id"]
    col = STAT_COLUMN[stat]
    char_level = max(1, int(char.get("level") or 1))
    base_stats = char.get("_base_stats") or {}
    base_val = int(base_stats.get(stat, char[col]))
    max_cap = cd.APEX_STAT_VALUE if allow_apex else cd.MAX_STAT_VALUE
    if amount >= 0 and base_val >= max_cap:
        return
    new_value = min(max_cap, base_val + amount)
    if new_value == base_val:
        return
    db.update_character_fields(user_id, session_id=session_id, character_id=target_cid, **{col: new_value})

    if stat in ("END", "INT"):
        base_end = new_value if stat == "END" else int(base_stats.get("END", char.get("end_", 1)) or 1)
        base_int = new_value if stat == "INT" else int(base_stats.get("INT", char.get("int_", 1)) or 1)
        old_max_mp = int(char.get("_base_max_mp") if char.get("_base_max_mp") is not None else (char.get("max_mp") or 0))
        new_max_mp = cd.derive_mp(base_end, base_int, char_level)
        mp_gain = new_max_mp - old_max_mp
        cur_mp = int(char.get("mp") if char.get("mp") is not None else new_max_mp)
        new_mp = max(0, min(new_max_mp, cur_mp + mp_gain))
        if stat == "END":
            old_base_max_hp = int(char.get("_base_max_hp") or char["max_hp"])
            new_base_max_hp = cd.derive_hp(new_value, char_level)
            hp_gain = new_base_max_hp - old_base_max_hp
            eff_char = get_character_by_id(target_cid) or db.get_character(user_id, session_id=session_id)
            eff_cap_hp = int(eff_char["max_hp"]) if eff_char else new_base_max_hp
            db.update_character_fields(
                user_id,
                session_id=session_id,
                character_id=target_cid,
                max_hp=new_base_max_hp,
                max_mp=new_max_mp,
                hp=min(eff_cap_hp, max(0, char["hp"] + hp_gain)),
                mp=new_mp,
            )
        else:
            db.update_character_fields(
                user_id,
                session_id=session_id,
                character_id=target_cid,
                max_mp=new_max_mp,
                mp=new_mp,
            )

def spend_stat_point(
    user_id: int,
    stat: str,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
    confirm_apex: bool = False,
) -> str:
    """Spend pending stat points on `stat` (1 point up to 10; 2 points for the
    single permanent player Tier-11 Apex ascension at Level >= APEX_MIN_LEVEL).
    Returns one of:
      "ok"                       -- point(s) spent, stat increased
      "no_points"                -- character missing or has no pending stat points
      "capped"                   -- stat is already at cd.APEX_STAT_VALUE (11)
      "apex_level_locked"        -- 10 -> 11 requires level >= APEX_MIN_LEVEL
      "apex_insufficient_points" -- 10 -> 11 requires >= APEX_POINT_COST pending points
      "apex_confirm_required"    -- 10 -> 11 requires confirm_apex=True
      "apex_already_claimed"     -- another attribute is already at Tier-11 Apex
      "not_found"                -- character_id was specified but does not exist for user_id
    """
    stat_key = str(stat or "").strip().upper()
    col = STAT_COLUMN[stat_key]

    with UnitOfWork() as conn:
        canon_uid = resolve_canonical_user_id(user_id)
        raw_row = None
        if character_id is not None:
            raw_row = conn.execute(
                "SELECT * FROM characters WHERE id=? AND user_id=?",
                (int(character_id), canon_uid),
            ).fetchone()
            if not raw_row:
                return "not_found"
        if not raw_row and session_id is not None:
            raw_row = conn.execute(
                """SELECT c.*
                   FROM characters c
                   JOIN sessions s ON s.character_id = c.id
                   WHERE s.id = ? AND c.user_id = ?
                   LIMIT 1""",
                (int(session_id), canon_uid),
            ).fetchone()
            if not raw_row:
                raw_row = conn.execute(
                    """SELECT * FROM characters
                       WHERE user_id = ? AND active_session_id = ?
                       ORDER BY is_active DESC, id DESC
                       LIMIT 1""",
                    (canon_uid, int(session_id)),
                ).fetchone()
        if not raw_row:
            raw_row = conn.execute(
                "SELECT * FROM characters WHERE user_id=? ORDER BY is_active DESC, id DESC LIMIT 1",
                (canon_uid,),
            ).fetchone()
        if not raw_row:
            return "no_points"

        char_raw = dict(raw_row)
        target_cid = int(char_raw["id"])
        pending = max(0, int(char_raw.get("pending_stat_points") or 0))
        level = max(1, int(char_raw.get("level") or 1))
        raw_stats = {s: max(cd.BASE_STAT_VALUE, int(char_raw.get(STAT_COLUMN[s]) or cd.BASE_STAT_VALUE)) for s in cd.STATS}
        base_val = raw_stats[stat_key]

        if base_val >= cd.APEX_STAT_VALUE:
            return "capped"

        is_apex_step = base_val == cd.MAX_STAT_VALUE
        if is_apex_step:
            existing_apex = resolve_apex_stat(raw_stats)
            if existing_apex is not None:
                return "apex_already_claimed"
            if level < cd.APEX_MIN_LEVEL:
                return "apex_level_locked"
            if pending < cd.APEX_POINT_COST:
                return "apex_insufficient_points"
            if not confirm_apex:
                return "apex_confirm_required"
            cost = cd.APEX_POINT_COST
            new_value = cd.APEX_STAT_VALUE
        else:
            if pending <= 0:
                return "no_points"
            cost = 1
            new_value = base_val + 1

        set_parts: list[str] = [f"{col} = ?", "pending_stat_points = ?"]
        params: list[Any] = [new_value, pending - cost]

        if is_apex_step:
            prog = db.get_skill_progress(char_raw)
            prog["apex_stat"] = stat_key
            set_parts.append("skill_progress = ?")
            params.append(json.dumps(prog))

        if stat_key in ("END", "INT"):
            base_end = new_value if stat_key == "END" else raw_stats["END"]
            base_int = new_value if stat_key == "INT" else raw_stats["INT"]
            old_max_mp = int(char_raw["max_mp"]) if char_raw.get("max_mp") is not None else cd.derive_mp(raw_stats["END"], raw_stats["INT"], level)
            new_max_mp = cd.derive_mp(base_end, base_int, level)
            mp_gain = new_max_mp - old_max_mp
            cur_mp = int(char_raw["mp"]) if char_raw.get("mp") is not None else old_max_mp
            eff_sid = session_id if session_id is not None else char_raw.get("active_session_id")
            eq_rows_sp = conn.execute(
                "SELECT * FROM inventory WHERE (character_id = ? OR (character_id IS NULL AND user_id = ?)) AND equipped = 1",
                (target_cid, int(char_raw["user_id"])),
            ).fetchall()
            eq_dicts_sp = [dict(r) for r in (eq_rows_sp or ())]
            new_max_hp_for_cap = int(char_raw["max_hp"]) if char_raw.get("max_hp") is not None else cd.derive_hp(raw_stats["END"], level)
            if stat_key == "END":
                new_max_hp_for_cap = cd.derive_hp(base_end, level)
            eff_base_hp_for_cap = new_max_hp_for_cap
            if eff_sid and stat_key == "END":
                hp_lock_pct = _compute_character_hp_lock_pct(
                    conn,
                    int(eff_sid),
                    int(char_raw["user_id"]),
                    target_cid,
                )
                if hp_lock_pct > 0.0:
                    eff_base_hp_for_cap = max(10, int(round(new_max_hp_for_cap * (1.0 - hp_lock_pct))))
            from mechanics.combat.attributes import compute_actor_effective_caps
            _upd_char_sp = {
                **char_raw,
                "end_": base_end,
                "int_": base_int,
                "max_hp": eff_base_hp_for_cap,
                "max_mp": new_max_mp,
            }
            eff_cap_hp_sp, eff_cap_mp_sp = compute_actor_effective_caps(
                _upd_char_sp,
                eq_dicts_sp,
                scenario=str(char_raw.get("scenario") or ""),
                session_id=int(eff_sid) if eff_sid else None,
            )
            new_mp = max(0, min(eff_cap_mp_sp, cur_mp + mp_gain))
            set_parts.extend(["max_mp = ?", "mp = ?"])
            params.extend([new_max_mp, new_mp])

            if stat_key == "END":
                old_max_hp = int(char_raw["max_hp"]) if char_raw.get("max_hp") is not None else cd.derive_hp(raw_stats["END"], level)
                new_max_hp = new_max_hp_for_cap
                hp_gain = new_max_hp - old_max_hp
                cur_hp = int(char_raw.get("hp") or 0)
                new_hp = min(eff_cap_hp_sp, max(0, cur_hp + hp_gain))
                set_parts.extend(["max_hp = ?", "hp = ?"])
                params.extend([new_max_hp, new_hp])

        params.append(target_cid)
        conn.execute(
            f"UPDATE characters SET {', '.join(set_parts)} WHERE id = ?",
            tuple(params),
        )
        invalidate_uow_cache()
        return "ok"


def _compute_character_hp_lock_pct(
    conn: sqlite3.Connection,
    session_id: int,
    user_id: int,
    character_id: int,
) -> float:
    """Sum active pact `% Max HP` leases and Soul Scar penalties clamped to `[0.0, 0.75]`."""
    pacts = db.get_player_active_pacts(session_id, user_id, character_id=character_id, conn=conn)
    grudges = db.get_session_active_grudges(session_id, holder_id=user_id, conn=conn)
    scar_count = sum(
        1 for g in (grudges or [])
        if isinstance(g, dict) and bool(g.get("soul_scar_active")) and str(g.get("status") or "active") == "active"
    )
    total_lock = 0.10 * scar_count
    for row in pacts or []:
        if not isinstance(row, dict) or str(row.get("status") or "active") != "active":
            continue
        if row.get("character_id") not in (None, 0, character_id):
            continue
        raw_meta = row.get("metadata_json") if "metadata_json" in row else row.get("metadata")
        if isinstance(raw_meta, str):
            try:
                raw_meta = json.loads(raw_meta)
            except (TypeError, ValueError, json.JSONDecodeError):
                raw_meta = {}
        if isinstance(raw_meta, dict):
            total_lock += float(raw_meta.get("max_hp_lock_pct") or 0.0)
    return max(0.0, min(0.75, total_lock))


def respec_character_attributes(
    user_id: int,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
    is_non_combat_scenario: bool = False,
    allow_free: bool = True,
) -> dict[str, Any]:
    """Atomically resets non-Apex Core Attributes down to permanent Entity Pact floors,
    keeping any allocated Tier-11 Apex stat locked at 11 and refunding remaining career
    points into `pending_stat_points`. Never deletes inventory items even when over capacity."""
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room

    def _fail(err: str, *, gold_cost: int = 0, locked_apex: str | None = None, respec_count: int = 0) -> dict[str, Any]:
        return {
            "success": False,
            "error": err,
            "gold_cost": gold_cost,
            "time_advance_minutes": 0,
            "refunded_points": 0,
            "locked_apex_stat": locked_apex,
            "is_over_capacity": False,
            "respec_count": respec_count,
        }

    with UnitOfWork() as conn:
        canon_uid = resolve_canonical_user_id(user_id)
        raw_row = None
        if character_id is not None:
            raw_row = conn.execute(
                "SELECT * FROM characters WHERE id=? AND user_id=?",
                (int(character_id), canon_uid),
            ).fetchone()
            if not raw_row:
                return _fail("character_not_found")
        if not raw_row and session_id is not None:
            raw_row = conn.execute(
                """SELECT c.*
                   FROM characters c
                   JOIN sessions s ON s.character_id = c.id
                   WHERE s.id = ? AND c.user_id = ?
                   LIMIT 1""",
                (int(session_id), canon_uid),
            ).fetchone()
            if not raw_row:
                raw_row = conn.execute(
                    """SELECT * FROM characters
                       WHERE user_id = ? AND active_session_id = ?
                       ORDER BY is_active DESC, id DESC
                       LIMIT 1""",
                    (canon_uid, int(session_id)),
                ).fetchone()
        if not raw_row:
            raw_row = conn.execute(
                "SELECT * FROM characters WHERE user_id=? ORDER BY is_active DESC, id DESC LIMIT 1",
                (canon_uid,),
            ).fetchone()
        if not raw_row:
            return _fail("character_not_found")

        char_raw = dict(raw_row)
        cid = int(char_raw["id"])
        owner_uid = int(char_raw["user_id"])
        level = max(1, int(char_raw.get("level") or 1))
        gold = max(0, int(char_raw.get("gold") or 0))
        prog = db.get_skill_progress(char_raw)
        respec_count = max(0, int(prog.get("respec_count") or 0))
        raw_stats = {s: max(cd.BASE_STAT_VALUE, int(char_raw.get(STAT_COLUMN[s]) or cd.BASE_STAT_VALUE)) for s in cd.STATS}
        locked_apex_stat = resolve_apex_stat(raw_stats)

        eff_sid_raw = session_id if session_id is not None else char_raw.get("active_session_id")
        eff_sid = int(eff_sid_raw) if eff_sid_raw else None
        if eff_sid:
            sess_meta = db.get_session_meta(eff_sid)
            if isinstance(sess_meta, dict):
                if is_session_in_combat_sim(sess_meta):
                    return _fail("in_combat_sim", locked_apex=locked_apex_stat, respec_count=respec_count)
                if is_session_in_desire_room(sess_meta):
                    return _fail("in_desire_room", locked_apex=locked_apex_stat, respec_count=respec_count)
                if sess_meta.get("nearby_enemies"):
                    return _fail("in_combat", locked_apex=locked_apex_stat, respec_count=respec_count)

        if allow_free and respec_count == 0:
            gold_cost = 0
        elif is_non_combat_scenario:
            gold_cost = min(120, 10 + level * 3)
        else:
            gold_cost = min(500, 50 + level * 15)

        if gold < gold_cost:
            return _fail(
                "insufficient_gold",
                gold_cost=gold_cost,
                locked_apex=locked_apex_stat,
                respec_count=respec_count,
            )

        # Compute permanent Entity Pact negative stat lock floors (cannot drop below base 1 - total_perm_delta)
        char_pacts: list[dict[str, Any]] = []
        total_perm_pact_delta: dict[str, int] = {}
        hp_lock_pct = 0.0
        if eff_sid:
            active_pacts = db.get_player_active_pacts(eff_sid, owner_uid, character_id=cid, conn=conn)
            for row in active_pacts or []:
                if not isinstance(row, dict) or str(row.get("status") or "active") != "active":
                    continue
                if row.get("character_id") not in (None, 0, cid):
                    continue
                char_pacts.append(row)
                raw_sl = row.get("stat_locks_json") if "stat_locks_json" in row else row.get("stat_locks")
                if isinstance(raw_sl, str):
                    try:
                        raw_sl = json.loads(raw_sl)
                    except (TypeError, ValueError, json.JSONDecodeError):
                        raw_sl = {}
                if isinstance(raw_sl, dict):
                    for st, delta in raw_sl.items():
                        d_int = int(delta or 0)
                        if d_int < 0:
                            st_u = str(st).strip().upper()
                            total_perm_pact_delta[st_u] = total_perm_pact_delta.get(st_u, 0) + d_int
            hp_lock_pct = _compute_character_hp_lock_pct(conn, eff_sid, owner_uid, cid)

        min_floor: dict[str, int] = {
            s: max(cd.BASE_STAT_VALUE, cd.BASE_STAT_VALUE - total_perm_pact_delta.get(s, 0))
            for s in cd.STATS
        }
        new_stats: dict[str, int] = {}
        reserved_above_base = 0
        for s in cd.STATS:
            if s == locked_apex_stat:
                new_stats[s] = cd.APEX_STAT_VALUE
                reserved_above_base += (cd.MAX_STAT_VALUE - cd.BASE_STAT_VALUE) + cd.APEX_POINT_COST
            else:
                new_stats[s] = min_floor[s]
                reserved_above_base += max(0, new_stats[s] - cd.BASE_STAT_VALUE)

        total_pool = cd.POINT_BUY_POOL + max(0, level - 1)
        refunded_points = max(0, total_pool - reserved_above_base)

        new_max_hp = cd.derive_hp(new_stats["END"], level)
        new_max_mp = cd.derive_mp(new_stats["END"], new_stats["INT"], level)
        eff_cap_hp = (
            max(10, int(round(new_max_hp * (1.0 - hp_lock_pct))))
            if hp_lock_pct > 0.0
            else new_max_hp
        )
        old_hp = max(0, int(char_raw.get("hp") or 0))
        old_mp = max(0, int(char_raw["mp"]) if char_raw.get("mp") is not None else new_max_mp)
        eq_rows_rs = conn.execute(
            "SELECT * FROM inventory WHERE (character_id = ? OR (character_id IS NULL AND user_id = ?)) AND equipped = 1",
            (cid, int(char_raw["user_id"])),
        ).fetchall()
        eq_dicts_rs = [dict(r) for r in (eq_rows_rs or ())]
        from mechanics.combat.attributes import compute_actor_effective_caps
        _upd_char_rs = {
            **char_raw,
            "str_": new_stats["STR"],
            "per_": new_stats["PER"],
            "end_": new_stats["END"],
            "cha": new_stats["CHA"],
            "int_": new_stats["INT"],
            "agi": new_stats["AGI"],
            "luk": new_stats["LUK"],
            "max_hp": eff_cap_hp,
            "max_mp": new_max_mp,
        }
        eff_rs_hp, eff_rs_mp = compute_actor_effective_caps(
            _upd_char_rs,
            eq_dicts_rs,
            scenario=str(char_raw.get("scenario") or ""),
            session_id=int(eff_sid) if eff_sid else None,
        )
        new_hp = min(eff_rs_hp, old_hp)
        new_mp = min(eff_rs_mp, old_mp)
        new_gold = gold - gold_cost
        new_respec_count = respec_count + 1
        prog["respec_count"] = new_respec_count
        if locked_apex_stat:
            prog["apex_stat"] = locked_apex_stat

        conn.execute(
            """UPDATE characters
               SET str_ = ?, per_ = ?, end_ = ?, cha = ?, int_ = ?, agi = ?, luk = ?,
                   pending_stat_points = ?, max_hp = ?, max_mp = ?, hp = ?, mp = ?,
                   gold = ?, skill_progress = ?
               WHERE id = ?""",
            (
                new_stats["STR"],
                new_stats["PER"],
                new_stats["END"],
                new_stats["CHA"],
                new_stats["INT"],
                new_stats["AGI"],
                new_stats["LUK"],
                refunded_points,
                new_max_hp,
                new_max_mp,
                new_hp,
                new_mp,
                new_gold,
                json.dumps(prog),
                cid,
            ),
        )
        invalidate_uow_cache()

        updated_raw_char = {
            **char_raw,
            **{STAT_COLUMN[s]: new_stats[s] for s in cd.STATS},
            "pending_stat_points": refunded_points,
            "max_hp": new_max_hp,
            "max_mp": new_max_mp,
            "hp": new_hp,
            "mp": new_mp,
            "gold": new_gold,
            "skill_progress": json.dumps(prog),
        }
        cap_char = updated_raw_char
        if char_pacts:
            from mechanics.magic.pacts.appraisal import apply_active_pact_modifiers
            cap_char = apply_active_pact_modifiers(updated_raw_char, char_pacts) or updated_raw_char
        used = db.used_slots(owner_uid, char=updated_raw_char, character_id=cid, session_id=eff_sid)
        cap = db.get_character_inventory_capacity(owner_uid, char=cap_char, session_id=eff_sid, conn=conn)
        is_over_capacity = bool(used > cap)

        return {
            "success": True,
            "error": None,
            "gold_cost": gold_cost,
            "time_advance_minutes": 60,
            "refunded_points": refunded_points,
            "locked_apex_stat": locked_apex_stat,
            "is_over_capacity": is_over_capacity,
            "respec_count": new_respec_count,
        }


def add_xp(
    user_id: int,
    amount: int,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
    char: dict | None = None,
):
    """Adds XP using the canonical brisk Level 1-50 curve (uniform multiplier across builds),
    hands out level-up stat points, and grows max_hp/max_mp + current hp/mp by the exact
    level-up delta. Returns the list of new levels reached (empty if none)."""
    if not (isinstance(char, dict) and char.get("id")):
        char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if not char:
        return []
    old_level = max(1, int(char["level"] or 1))
    if old_level >= cd.MAX_LEVEL:
        return []

    scaled = round(amount * cd.xp_multiplier(char["int_"]))
    if scaled <= 0:
        return []
    xp = int(char["xp"] or 0) + scaled
    level = old_level
    pending = int(char["pending_stat_points"] or 0)
    levels_gained: list[int] = []

    needed = cd.xp_needed_for_level(level)
    while xp >= needed and level < cd.MAX_LEVEL:
        xp -= needed
        level += 1
        pending += 1
        levels_gained.append(level)
        needed = cd.xp_needed_for_level(level)

    if level >= cd.MAX_LEVEL:
        xp = 0  # no XP grinding needed/shown past the cap

    update_kwargs: dict[str, Any] = {
        "xp": xp,
        "level": level,
        "pending_stat_points": pending,
    }
    if levels_gained:
        base_stats = char.get("_base_stats") or {}
        base_end = max(1, int(base_stats.get("END", char.get("end_", 1)) or 1))
        base_int = max(1, int(base_stats.get("INT", char.get("int_", 1)) or 1))
        old_max_hp = int(
            char.get("_base_max_hp")
            if char.get("_base_max_hp") is not None
            else (char.get("max_hp") or cd.derive_hp(base_end, old_level))
        )
        new_max_hp = cd.derive_hp(base_end, level)
        hp_gain = max(0, new_max_hp - old_max_hp)
        pact_lock = float(char.get("pact_max_hp_lock_pct") or 0.0)
        eff_cap_hp = (
            max(10, int(round(new_max_hp * (1.0 - max(0.0, min(0.75, pact_lock))))))
            if pact_lock > 0.0
            else new_max_hp
        )
        old_max_mp = int(
            char.get("_base_max_mp")
            if char.get("_base_max_mp") is not None
            else (char.get("max_mp") if char.get("max_mp") is not None else cd.derive_mp(base_end, base_int, old_level))
        )
        new_max_mp = cd.derive_mp(base_end, base_int, level)
        mp_gain = max(0, new_max_mp - old_max_mp)
        cur_hp = int(char.get("hp") or 0)
        cur_mp = int(char.get("mp") if char.get("mp") is not None else old_max_mp)
        update_kwargs["max_hp"] = new_max_hp
        update_kwargs["max_mp"] = new_max_mp
        update_kwargs["hp"] = min(eff_cap_hp, max(0, cur_hp + hp_gain))
        update_kwargs["mp"] = max(0, min(new_max_mp, cur_mp + mp_gain))

    db.update_character_fields(
        user_id,
        session_id=session_id,
        character_id=char["id"],
        **update_kwargs,
    )
    return levels_gained


def update_character_stats(
    user_id: int,
    stats: dict,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
):
    char = (get_character_by_id(character_id) if character_id else None) or db.get_character(user_id, session_id=session_id)
    if not char:
        return
    base_stats = char.get("_base_stats") or {}
    str_val = int(stats.get('str') or stats.get('STR') or base_stats.get('STR', char.get('str_', 1)))
    per_val = int(stats.get('per') or stats.get('PER') or base_stats.get('PER', char.get('per_', 1)))
    end_val = int(stats.get('end') or stats.get('END') or base_stats.get('END', char.get('end_', 1)))
    cha_val = int(stats.get('cha') or stats.get('CHA') or base_stats.get('CHA', char.get('cha', 1)))
    int_val = int(stats.get('int') or stats.get('INT') or base_stats.get('INT', char.get('int_', 1)))
    agi_val = int(stats.get('agi') or stats.get('AGI') or base_stats.get('AGI', char.get('agi', 1)))
    luk_val = int(stats.get('luk') or stats.get('LUK') or base_stats.get('LUK', char.get('luk', 1)))
    
    c_lvl = max(1, int(char.get("level") or 1))
    max_hp = int(stats.get('max_hp')) if stats.get('max_hp') is not None else cd.calculate_max_hp(end_val, c_lvl)
    max_mp = int(stats.get('max_mana') or stats.get('max_mp')) if (stats.get('max_mana') is not None or stats.get('max_mp') is not None) else cd.calculate_max_mp(end_val, int_val, c_lvl)
    current_hp = int(char.get('hp') if char.get('hp') is not None else max_hp)
    current_mp = int(char.get('mp') if char.get('mp') is not None else max_mp)
    hp_val = int(stats.get('hp')) if stats.get('hp') is not None else min(current_hp, max_hp)
    mp_val = int(stats.get('mana') or stats.get('mp')) if (stats.get('mana') is not None or stats.get('mp') is not None) else min(current_mp, max_mp)
    
    db.update_character_fields(
        user_id,
        session_id=session_id,
        character_id=char["id"],
        str_=str_val,
        per_=per_val,
        end_=end_val,
        cha=cha_val,
        int_=int_val,
        agi=agi_val,
        luk=luk_val,
        max_hp=max_hp,
        hp=hp_val,
        max_mp=max_mp,
        mp=mp_val
    )


def delete_character_by_id(user_id: int, character_id: int) -> bool:
    return delete_character(user_id, character_id)


def resolve_canonical_user_id(user_id: Any) -> int:
    """Normalizes a user_id to its canonical integer (0 if missing/invalid)."""
    if isinstance(user_id, bool) or not user_id:
        return 0
    try:
        return int(str(user_id).strip())
    except (ValueError, TypeError):
        return 0


def get_character_3axis(
    user_id: int,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
) -> dict[str, Optional[str]]:
    """Returns the character's 3-axis awakened resonance fields (all None for non-anomalous characters)."""
    char = (get_character_by_id(character_id) if character_id else None) or get_character(user_id, session_id=session_id)
    if not char:
        return {"attribute": None, "combat_archetype": None, "ability_medium": None}
    return {
        "attribute": char.get("attribute") or None,
        "combat_archetype": char.get("combat_archetype") or None,
        "ability_medium": char.get("ability_medium") or None,
    }


def set_character_3axis(
    user_id: int,
    attribute: Optional[str] = None,
    combat_archetype: Optional[str] = None,
    ability_medium: Optional[str] = None,
    *,
    session_id: int | None = None,
    character_id: int | None = None,
) -> bool:
    """Updates the character's 3-axis awakened resonance columns."""
    char = (get_character_by_id(character_id) if character_id else None) or get_character(user_id, session_id=session_id)
    if not char:
        return False
    attr_val = str(attribute).strip().lower() if attribute else None
    arch_val = str(combat_archetype).strip().lower() if combat_archetype else None
    med_val = str(ability_medium).strip().lower() if ability_medium else None
    with get_conn() as conn:
        conn.execute(
            """UPDATE characters
               SET attribute = ?, combat_archetype = ?, ability_medium = ?
               WHERE id = ?""",
            (attr_val, arch_val, med_val, char["id"]),
        )
    if attr_val and arch_val and med_val:
        try:
            from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids
            from mechanics.items.anomalous_gear import sync_equipped_anomalous_spells
            refreshed = get_character_by_id(char["id"]) or get_character(user_id, session_id=session_id)
            prog = db.get_skill_progress(refreshed)
            innate = list(build_awakened_kit_ids(attr_val, arch_val, med_val))
            prog["innate_spells"] = innate
            db.set_skill_progress(user_id, prog, char=refreshed, character_id=char["id"], session_id=session_id)
            db.set_learned_spells(
                user_id,
                innate + [s for s in (prog.get("equipped_granted_spells") or []) if s not in innate],
                char=refreshed,
                character_id=char["id"],
                session_id=session_id,
            )
            sync_equipped_anomalous_spells(user_id, char=refreshed, character_id=char["id"], session_id=session_id)
        except Exception as e:
            log.warning("Failed re-syncing innate 3-axis spells in set_character_3axis for user %s: %s", user_id, e)
    return True


def get_raw_character_stats(char_id: int) -> dict[str, int]:
    """Fetch un-overridden base stat columns for a character row."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT str_, per_, end_, cha, int_, agi, luk FROM characters WHERE id=?",
            (int(char_id),),
        ).fetchone()
        return dict(row) if row else {}


def get_character_session_ids(character_id: int, user_id: int) -> list[int]:
    """Collect sorted unique session IDs referencing this character."""
    with get_conn() as conn:
        c_row = conn.execute(
            "SELECT active_session_id FROM characters WHERE id=? AND user_id=?",
            (int(character_id), int(user_id)),
        ).fetchone()
        s_rows = conn.execute(
            "SELECT id FROM sessions WHERE character_id=?",
            (int(character_id),),
        ).fetchall()
        sids = {int(r["id"]) for r in s_rows if r and r["id"]}
        if c_row and c_row["active_session_id"]:
            sids.add(int(c_row["active_session_id"]))
        return sorted(sids)


def _coerce_status_effects_list(raw_val: Any) -> list:
    if isinstance(raw_val, list):
        return raw_val
    if isinstance(raw_val, str):
        try:
            parsed = json.loads(raw_val)
            return parsed if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            return []
    return list(raw_val) if isinstance(raw_val, (tuple, set)) else []


def batch_load_party_characters(
    missing_uids: list[int],
    *,
    session_id: int | None = None,
) -> dict[int, dict[str, Any]]:
    """Batch-load missing party member characters with debug overrides and parsed status effects."""
    if not missing_uids:
        return {}
    raw_uids: list[int] = []
    for u in missing_uids:
        if u:
            try:
                raw_uids.append(int(u))
            except (TypeError, ValueError):
                continue
    if not raw_uids:
        return {}
    loaded: dict[int, dict[str, Any]] = {}
    unique_raw_uids = list(dict.fromkeys(raw_uids))

    with get_conn() as conn:
        req_to_canon: dict[int, int] = {u: u for u in unique_raw_uids}
        canon_uids = list(unique_raw_uids)
        uids_json = json.dumps(canon_uids)

        sess_char_id = -1
        if session_id is not None:
            s_row = conn.execute(
                "SELECT character_id FROM sessions WHERE id = ?",
                (int(session_id),),
            ).fetchone()
            if s_row and s_row["character_id"] is not None:
                sess_char_id = int(s_row["character_id"])
        eff_sid = int(session_id) if session_id else -1
        rows = conn.execute(
            """SELECT * FROM characters
               WHERE user_id IN (SELECT value FROM json_each(?))
               ORDER BY
                   CASE
                       WHEN id = ? THEN 0
                       WHEN (? > 0 AND active_session_id = ?) THEN 1
                       WHEN is_active = 1 THEN 2
                       ELSE 3
                   END ASC,
                   is_active DESC,
                   id DESC""",
            (uids_json, sess_char_id, eff_sid, eff_sid),
        ).fetchall()
        s_rows = conn.execute(
            "SELECT * FROM user_settings WHERE user_id IN (SELECT value FROM json_each(?))",
            (uids_json,),
        ).fetchall()
        pacts_by_uid: dict[str, list[dict]] = {}
        grudges_by_uid: dict[str, list[dict]] = {}
        if session_id is not None:
            from .contracts import get_session_active_grudges, get_session_pacts_batch
            pacts_by_uid = get_session_pacts_batch(int(session_id), holder_type="player", conn=conn)
            for gr in get_session_active_grudges(int(session_id), conn=conn):
                grudges_by_uid.setdefault(str(gr.get("holder_id") or ""), []).append(gr)

    settings_by_uid = {
        int(sr["user_id"]): dict(sr)
        for sr in s_rows
        if sr and sr["user_id"] is not None
    }
    best_by_canon: dict[int, Any] = {}
    for r in rows:
        cu = int(r["user_id"])
        if cu not in best_by_canon:
            best_by_canon[cu] = r
    for req_uid, canon_uid in req_to_canon.items():
        chosen = best_by_canon.get(canon_uid)
        if chosen is not None:
            raw_eff = chosen["status_effects"] if "status_effects" in chosen.keys() else None
            hydrated = _apply_debug_stat_override(
                dict(chosen),
                settings=settings_by_uid.get(canon_uid, {}),
                session_id=session_id,
                active_pacts=pacts_by_uid.get(str(canon_uid), []) if session_id is not None else None,
                active_grudges=grudges_by_uid.get(str(canon_uid), []) if session_id is not None else None,
            )
            if hydrated is not None:
                hydrated["status_effects"] = _coerce_status_effects_list(raw_eff)
                loaded[req_uid] = hydrated
                uow_cache_set(("canonical_user_id", int(req_uid)), int(canon_uid))
    return loaded


_SIM_CHAR_SNAPSHOT_COLS: tuple[str, ...] = (
    "user_id",
    "name",
    "str_",
    "per_",
    "end_",
    "cha",
    "int_",
    "agi",
    "luk",
    "hp",
    "max_hp",
    "temp_hp",
    "mp",
    "max_mp",
    "level",
    "xp",
    "pending_stat_points",
    "gold",
    "status_effects",
    "skill_progress",
    "learned_spells",
    "days_adventured",
    "appearance_json",
)


def snapshot_character_sim_state(
    character_id: int,
    *,
    conn: Any = None,
) -> dict[str, Any] | None:
    """Capture raw DB character state and inventory bypassing debug_stat_mode overlays."""
    cid = int(character_id or 0)
    if cid <= 0:
        return None

    def _run(c: Any) -> dict[str, Any] | None:
        cols_sql = ", ".join(_SIM_CHAR_SNAPSHOT_COLS)
        row = c.execute(
            f"SELECT {cols_sql} FROM characters WHERE id = ?",
            (cid,),
        ).fetchone()
        if not row:
            return None
        inv_rows = c.execute(
            """SELECT name, item_type, equipped, effect, slot_cost, slot,
                      is_quest_locked, linked_quest_id, is_pact_locked, linked_contract_key
               FROM inventory
               WHERE character_id = ?
               ORDER BY id ASC""",
            (cid,),
        ).fetchall()
        return {
            "character": {col: row[col] for col in _SIM_CHAR_SNAPSHOT_COLS},
            "inventory": [dict(r) for r in inv_rows],
        }

    if conn is not None:
        return _run(conn)
    with get_conn() as c:
        return _run(c)


def restore_character_sim_state(
    character_id: int,
    snapshot: dict[str, Any],
    *,
    conn: Any = None,
) -> bool:
    """Restore raw DB character progression, vitals, stats, spells, and inventory from a sim snapshot."""
    cid = int(character_id or 0)
    if cid <= 0 or not isinstance(snapshot, dict):
        return False
    char_snap = snapshot.get("character")
    if not isinstance(char_snap, dict):
        return False
    inv_snap = snapshot.get("inventory")
    if not isinstance(inv_snap, list):
        inv_snap = []

    update_cols = [c for c in _SIM_CHAR_SNAPSHOT_COLS if c not in ("user_id", "name") and c in char_snap]

    def _run(c: Any) -> bool:
        target_row = c.execute("SELECT id, user_id FROM characters WHERE id = ?", (cid,)).fetchone()
        if not target_row:
            return False
        target_uid = int(target_row["user_id"])
        if update_cols:
            set_sql = ", ".join(f"{col} = ?" for col in update_cols)
            vals = [char_snap[col] for col in update_cols]
            vals.append(cid)
            c.execute(f"UPDATE characters SET {set_sql} WHERE id = ?", vals)
        c.execute("DELETE FROM inventory WHERE character_id = ?", (cid,))
        for item in inv_snap:
            if not isinstance(item, dict):
                continue
            c.execute(
                """INSERT INTO inventory (
                       user_id, character_id, name, item_type, equipped, effect,
                       slot_cost, slot, is_quest_locked, linked_quest_id,
                       is_pact_locked, linked_contract_key
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    target_uid,
                    cid,
                    str(item.get("name") or ""),
                    str(item.get("item_type") or "misc"),
                    int(item.get("equipped") or 0),
                    str(item.get("effect") or ""),
                    int(item.get("slot_cost") if item.get("slot_cost") is not None else 1),
                    item.get("slot"),
                    int(item.get("is_quest_locked") or 0),
                    str(item.get("linked_quest_id") or ""),
                    int(item.get("is_pact_locked") or 0),
                    str(item.get("linked_contract_key") or ""),
                ),
            )
        from ..core.connection import invalidate_uow_cache
        invalidate_uow_cache()
        return True

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


def restore_character_vitals_full(
    character_id: int,
    *,
    conn: Any = None,
) -> bool:
    """Restore a character's HP, MP, temp_hp, and status effects to full healthy state."""
    cid = int(character_id or 0)
    if cid <= 0:
        return False

    def _run(c: Any) -> bool:
        cur = c.execute(
            "UPDATE characters SET hp = max_hp, mp = max_mp, temp_hp = 0, status_effects = '[]' WHERE id = ?",
            (cid,),
        )
        from ..core.connection import invalidate_uow_cache
        invalidate_uow_cache()
        return bool(cur.rowcount and cur.rowcount > 0)

    if conn is not None:
        return _run(conn)
    with UnitOfWork() as c:
        return _run(c)


