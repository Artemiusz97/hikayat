from __future__ import annotations

import json
import hmac
import os
import re
import unicodedata
from typing import Any, Mapping, Optional, Sequence
from fastapi import APIRouter, Body, HTTPException, Request
from ..security import (
    check_auth_rate_limit,
    check_llm_rate_limit,
    is_direct_localhost_origin,
    is_share_mode_active,
    is_strict_auth_context,
    issue_actor_token,
    require_authenticated_user,
    verify_optional_strict_actor,
    verify_session_participant,
    verify_user_access,
)

import db
from db import adb
from content import scenario_data
from content import scenario_variants
from content import character_data as cd
from mechanics.system.text_bounds import (
    CLASS_DESC_MAX,
    CUSTOM_GENDER_MAX,
    CUSTOM_RACE_MAX,
    HERO_NAME_MAX,
    RACE_DESC_MAX,
    WEAPON_DESC_MAX,
)
from ..deps import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    LoginAuthRequest,
    ProfileUpdateRequest,
    RegisterAuthRequest,
    UpgradeGuestRequest,
    distributed_adventure_lock,
    distributed_user_lock,
    logger,
    manager,
    GuestAuthRequest,
    CharacterCreateRequest,
    PreviewGearRequest,
    RegenerateGearRequest,
    CharacterSwitchRequest,
    SpendStatPointRequest,
    RespecAttributesRequest,
    CharacterAppearanceUpdateRequest,
    PinSpellsRequest,
    AwakeningReattuneRequest,
)





async def _default_generate_class_starter_equipment(
    char_class: str,
    scenario: str = "fantasy",
    stats: Optional[dict] = None,
    class_description: str = "",
    gender: str = "Male",
    race: str = "Human",
    force_dynamic: bool = False,
    *,
    is_child: bool = False,
    **kwargs,
) -> dict:
    """Generates starter equipment loadout with optional LLM dynamic generation and graceful fallback."""
    from mechanics.items.equipment.slots import is_undergarment_slots_enabled

    eff_scen = scenario or "fantasy"
    undergarments_allowed = is_undergarment_slots_enabled(eff_scen, is_child=bool(is_child))
    raw_fac = str(kwargs.get("starting_faction") or "").strip()
    if not raw_fac and scenario_data.is_anomalous_incursions_scenario(eff_scen):
        from mechanics.items.anomalous_gear import infer_anomalous_faction_from_class
        raw_fac = infer_anomalous_faction_from_class(char_class) or "public_agency"
    starting_faction = raw_fac or "public_agency"
    if force_dynamic or (class_description and len(class_description.strip()) > 3):
        try:
            import game_engine
            if hasattr(game_engine, "generate_custom_starter_gear"):
                res = await game_engine.generate_custom_starter_gear(
                    char_class=char_class,
                    class_description=class_description or "",
                    scenario=eff_scen,
                    gender=gender or "Male",
                    race=race or "Human",
                    is_child=bool(is_child),
                )
                if isinstance(res, dict) and res:
                    if scenario_data.is_anomalous_incursions_scenario(eff_scen):
                        from mechanics.items.anomalous_gear import apply_anomalous_faction_starter_theme
                        res = apply_anomalous_faction_starter_theme(
                            res,
                            scenario=eff_scen,
                            starting_faction=starting_faction,
                            gender=gender or "Male",
                            race=race or "Human",
                            char_class=char_class,
                        )
                    return res
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e:
            logger.warning(f"Dynamic starter gear generation fallback: {e}")

    try:
        return cd.generate_starter_equipment_loadout(
            scenario=eff_scen,
            char_class=char_class or "Warrior",
            gender=gender or "Male",
            race=race or "Human",
            tier=3,
            starting_faction=starting_faction,
            is_nsfw=undergarments_allowed,
            is_child=bool(is_child),
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as e:
        logger.warning(f"Standard starter equipment loadout fallback: {e}")
        return {}


async def _invoke_starter_equipment_generator(
    chosen_class: str,
    scen_key: str,
    stats: dict,
    class_description: str = "",
    gender: str = "Male",
    race: str = "Human",
    starting_faction: str = "public_agency",
    force_dynamic: bool = False,
    *,
    is_child: bool = False,
) -> dict:
    from mechanics.items.equipment.slots import is_undergarment_slots_enabled

    undergarments_allowed = is_undergarment_slots_enabled(scen_key, is_child=bool(is_child))
    try:
        res = await _default_generate_class_starter_equipment(
            chosen_class,
            scen_key,
            stats=stats,
            class_description=class_description,
            gender=gender,
            race=race,
            starting_faction=starting_faction,
            force_dynamic=force_dynamic,
            is_child=bool(is_child),
        )
        if isinstance(res, dict):
            return res
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as e:
        logger.warning(f"Starter equipment generator failed, falling back: {e}")
        try:
            return cd.generate_starter_equipment_loadout(
                scenario=scen_key,
                char_class=chosen_class,
                gender=gender,
                race=race,
                tier=3,
                starting_faction=starting_faction,
                is_nsfw=undergarments_allowed,
                is_child=bool(is_child),
            )
        except Exception:
            pass
    return {}


_CANONICAL_SLOT_ITEM_TYPES = {
    "Main Weapon": "Weapon",
    "Off-Hand Weapon": "Weapon",
    "Weapon": "Weapon",
    "Shield": "Shield",
    "Outer Top": "Clothing",
    "Inner Top": "Clothing",
    "Bottom": "Clothing",
    "Top": "Clothing",
    "Armor": "Armor",
    "Head": "Headwear",
    "Face": "Facewear",
    "Gloves": "Gloves",
    "Shoes": "Shoes",
    "Bra": "Bra",
    "Underwear": "Underwear",
}


def _resolve_slot_item_type(slot: str, raw_type: Optional[str] = None) -> str:
    """Maps any canonical 18-slot or legacy slot name to its canonical item_type."""
    if slot in _CANONICAL_SLOT_ITEM_TYPES:
        return _CANONICAL_SLOT_ITEM_TYPES[slot]
    if slot.startswith("Accessory"):
        return "Accessory"
    return raw_type or "Armor"


def _normalize_loadout_dict(
    loadout: dict,
    *,
    scenario: str = "",
    gender: str = "Male",
    is_child: bool = False,
) -> dict:
    """Normalizes any starter gear dictionary into canonical 18-slot -> {name, description, effect, slot_cost, item_type}."""
    if not isinstance(loadout, dict):
        return {}
    from mechanics.characters.persona.core import is_male_gender
    from mechanics.items.equipment.slots import is_undergarment_slots_enabled, normalize_slot_alias

    eff_male = is_male_gender(gender)
    ug_allowed = is_undergarment_slots_enabled(scenario, is_child=bool(is_child)) if scenario else True

    normalized: dict = {}
    for raw_slot, item_data in loadout.items():
        if not item_data:
            continue
        hint = (
            item_data
            if isinstance(item_data, dict)
            else {"name": item_data[0], "description": item_data[1] if len(item_data) > 1 else ""}
            if isinstance(item_data, (list, tuple)) and item_data
            else {"name": str(item_data)}
        )
        slot = normalize_slot_alias(
            str(raw_slot or ""),
            hint,
            scenario=scenario or "fantasy",
            gender=gender,
            is_child=bool(is_child),
        )
        if not slot or slot not in cd.EQUIPMENT_SLOTS:
            continue
        if scenario and slot in ("Bra", "Underwear"):
            if not ug_allowed or (slot == "Bra" and eff_male):
                continue
        if raw_slot != slot and slot in normalized:
            continue

        canonical_type = _resolve_slot_item_type(slot)
        if isinstance(item_data, dict):
            it_name = str(item_data.get("name") or "").strip()
            if not it_name:
                continue
            meta = item_data.get("metadata") or {}
            desc = item_data.get("description") or (meta.get("description") if isinstance(meta, dict) else "") or ""
            if not desc and isinstance(meta, dict):
                arch = str(meta.get("archetype") or "").replace("_", " ").title()
                tier_name = str(meta.get("tier_name") or "Standard")
                mods = meta.get("stat_modifiers") or {}
                mod_parts = [f"{k.upper().replace('_', ' ')} +{v}" for k, v in list(mods.items())[:3] if v]
                if mod_parts:
                    desc = f"{tier_name} {arch} ({', '.join(mod_parts)})".strip()
                elif arch:
                    desc = f"{tier_name} {arch} gear."
            raw_eff = str(item_data.get("effect") or "")
            if not desc and raw_eff and not raw_eff.startswith("["):
                desc = raw_eff
            it_effect = raw_eff or desc or "Starter gear"
            it_cost = int(item_data.get("slot_cost", 1) or 1)
            normalized[slot] = {
                "name": it_name,
                "description": desc or "Class-tailored starter equipment.",
                "effect": it_effect,
                "slot_cost": it_cost,
                "item_type": canonical_type,
            }
        elif isinstance(item_data, (list, tuple)) and len(item_data) >= 1:
            it_name = str(item_data[0] or "").strip()
            if not it_name:
                continue
            desc = str(item_data[1]).strip() if len(item_data) >= 2 and item_data[1] else "Class starter gear."
            it_cost = int(item_data[2]) if len(item_data) >= 3 and isinstance(item_data[2], (int, float)) else 1
            normalized[slot] = {
                "name": it_name,
                "description": desc,
                "effect": desc,
                "slot_cost": it_cost,
                "item_type": canonical_type,
            }
        elif isinstance(item_data, str) and item_data.strip():
            normalized[slot] = {
                "name": item_data.strip(),
                "description": "Starter gear",
                "effect": "Starter gear",
                "slot_cost": 1,
                "item_type": canonical_type,
            }
    return normalized


def rebuild_verified_client_starter_loadout(
    raw_loadout: Optional[dict],
    scenario: str,
    char_class: str = "Adventurer",
    gender: str = "Male",
    race: str = "Human",
    starting_faction: str = "public_agency",
    class_description: str = "",
    weapon_description: str = "",
    weapon_archetype_override: str = "",
    is_custom_weapon: bool = False,
    *,
    is_child: bool = False,
) -> dict:
    """Rebuilds untrusted HTTP client starter_loadout entries using authoritative server Tier-3 generators.

    Canonicalizes all 18 slots, discards client stat overrides, validates scenario/age/gender
    undergarment gates, enforces 1H off-hand and coverage locks, and clamps slot_cost to 1..3.
    """
    if not isinstance(raw_loadout, dict) or not raw_loadout:
        return {}

    import random
    from content.scenario_data import is_non_combat_scenario, is_school_scenario
    from mechanics.characters.persona.core import is_male_gender
    from mechanics.system.input_sanitizer import sanitize_character_name, sanitize_prompt_lore
    from mechanics.items.envelope import serialize_item
    from mechanics.items.equipment import parse_equipment_metadata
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
    from mechanics.items.weapons import WEAPON_ARCHETYPES, build_custom_weapon_item, generate_random_equipment as gen_weapon
    from mechanics.items.armors import ARMOR_ARCHETYPES, generate_random_equipment as gen_armor
    from mechanics.items.clothing import can_equip_item_in_scenario, generate_random_clothing
    from mechanics.items.headwear import generate_random_equipment as gen_headwear
    from mechanics.items.facewear import generate_random_equipment as gen_facewear
    from mechanics.items.gloves import generate_random_equipment as gen_gloves
    from mechanics.items.shoes import generate_random_equipment as gen_shoes
    from mechanics.items.shields import generate_random_equipment as gen_shield
    from mechanics.items.accessories import generate_random_equipment as gen_acc
    from mechanics.items.undergarments import BRA_ARCHETYPES, generate_random_undergarment

    eff_male = is_male_gender(gender)
    undergarments_allowed = is_undergarment_slots_enabled(scenario, is_child=bool(is_child))
    is_non_combat = is_non_combat_scenario(scenario)
    is_school = is_non_combat and (is_school_scenario(scenario) or any(k in str(scenario).lower() for k in ("school", "academy")))

    clean_class_desc = sanitize_prompt_lore(class_description or "", max_len=CLASS_DESC_MAX)
    clean_w_desc_arg = sanitize_prompt_lore(weapon_description or "", max_len=WEAPON_DESC_MAX)
    clean_w_arch = sanitize_character_name(weapon_archetype_override or "", max_len=40, fallback="").lower()
    if clean_w_arch == "auto":
        clean_w_arch = ""

    baseline = {}
    try:
        baseline = cd.generate_starter_equipment_loadout(
            scenario=scenario,
            char_class=char_class,
            gender=gender,
            race=race,
            tier=3,
            starting_faction=starting_faction,
            class_description=clean_class_desc,
            is_nsfw=undergarments_allowed,
            is_child=bool(is_child),
        ) or {}
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        baseline = {}

    one_hand_archs = [k for k, v in WEAPON_ARCHETYPES.items() if v.get("handedness") == "1H"]
    non_clothes_armors = [a for a in ARMOR_ARCHETYPES if a != "clothes"]

    def _gen_oh(_nm: str) -> dict:
        arch = random.choice(one_hand_archs) if one_hand_archs else "dagger"
        return gen_weapon(scenario=scenario, slot="Off-Hand Weapon", tier=3, archetype=arch, name=_nm)

    def _gen_ar(_nm: str) -> dict:
        arch = random.choice(non_clothes_armors) if non_clothes_armors else "leather"
        return gen_armor(scenario=scenario, slot="Armor", tier=3, archetype=arch)

    slot_gens: dict[str, Any] = {
        "Main Weapon": lambda nm: gen_weapon(scenario=scenario, slot="Main Weapon", tier=3, name=nm),
        "Off-Hand Weapon": _gen_oh,
        "Head": lambda _nm: gen_headwear(scenario=scenario, slot="Head", tier=3, archetype=None),
        "Face": lambda _nm: gen_facewear(scenario=scenario, slot="Face", tier=3, archetype=None),
        "Armor": _gen_ar,
        "Outer Top": lambda _nm: generate_random_clothing(scenario=scenario, slot="Outer Top", tier=3, gender=gender, race=race, is_nsfw=undergarments_allowed),
        "Inner Top": lambda _nm: generate_random_clothing(scenario=scenario, slot="Inner Top", tier=3, gender=gender, race=race, is_nsfw=undergarments_allowed),
        "Bottom": lambda _nm: generate_random_clothing(scenario=scenario, slot="Bottom", tier=3, gender=gender, race=race, is_nsfw=undergarments_allowed),
        "Gloves": lambda _nm: gen_gloves(scenario=scenario, slot="Gloves", tier=3, archetype=None),
        "Shoes": lambda _nm: gen_shoes(scenario=scenario, slot="Shoes", tier=3, archetype=None),
        "Shield": lambda _nm: gen_shield(scenario=scenario, slot="Shield", tier=3, archetype=None),
        "Accessory 1": lambda _nm: gen_acc(scenario=scenario, slot="Accessory 1", tier=3),
        "Accessory 2": lambda _nm: gen_acc(scenario=scenario, slot="Accessory 2", tier=3),
        "Accessory 3": lambda _nm: gen_acc(scenario=scenario, slot="Accessory 3", tier=3),
        "Accessory 4": lambda _nm: gen_acc(scenario=scenario, slot="Accessory 4", tier=3),
        "Accessory 5": lambda _nm: gen_acc(scenario=scenario, slot="Accessory 5", tier=3),
    }

    # Normalize incoming slots first (and honor explicit legacy "Weapon" override if custom weapon requested)
    canonical_input: dict[str, Any] = {}
    for raw_slot, item_data in raw_loadout.items():
        if not item_data:
            continue
        hint = (
            item_data
            if isinstance(item_data, dict)
            else {"name": item_data[0], "description": item_data[1] if len(item_data) > 1 else ""}
            if isinstance(item_data, (list, tuple)) and item_data
            else {"name": str(item_data)}
        )
        slot = normalize_slot_alias(
            str(raw_slot or ""),
            hint,
            scenario=scenario,
            gender=gender,
            is_child=bool(is_child),
        )
        if not slot or slot not in cd.EQUIPMENT_SLOTS:
            continue
        if slot == "Main Weapon" and raw_slot == "Weapon" and "Main Weapon" in canonical_input and not is_custom_weapon:
            continue
        canonical_input[slot] = item_data

    verified: dict = {}
    for slot, item_data in canonical_input.items():
        if is_non_combat and slot in ("Main Weapon", "Off-Hand Weapon", "Shield", "Armor"):
            continue
        if is_school and slot in ("Head", "Face", "Gloves"):
            continue
        if slot in ("Bra", "Underwear"):
            if not undergarments_allowed:
                continue
            if slot == "Bra" and eff_male:
                continue

        canonical_type = _resolve_slot_item_type(slot)
        raw_name = ""
        raw_desc = ""
        raw_cost = 1
        if isinstance(item_data, dict):
            raw_name = str(item_data.get("name") or "")
            raw_desc = str(item_data.get("description") or "")
            if not raw_desc:
                raw_eff = str(item_data.get("effect") or "")
                if raw_eff and not raw_eff.lstrip().startswith("["):
                    raw_desc = raw_eff
            try:
                raw_cost = int(item_data.get("slot_cost", 1) or 1)
            except (TypeError, ValueError):
                raw_cost = 1
        elif isinstance(item_data, (list, tuple)) and len(item_data) >= 1:
            raw_name = str(item_data[0] or "")
            if len(item_data) >= 2 and item_data[1] and not str(item_data[1]).lstrip().startswith("["):
                raw_desc = str(item_data[1])
            if len(item_data) >= 3:
                try:
                    raw_cost = int(item_data[2])
                except (TypeError, ValueError):
                    raw_cost = 1
        elif isinstance(item_data, str):
            raw_name = item_data

        clean_name = sanitize_character_name(raw_name, max_len=80, fallback="")
        if not clean_name:
            continue
        clean_desc = sanitize_prompt_lore(raw_desc, max_len=WEAPON_DESC_MAX)
        safe_cost = max(1, min(3, raw_cost))

        base_entry = baseline.get(slot)
        base_item = dict(base_entry) if isinstance(base_entry, dict) else None
        eff_slot_desc = (clean_w_desc_arg or clean_desc) if slot == "Main Weapon" else clean_desc

        if slot in ("Bra", "Underwear"):
            try:
                ug_arch = random.choice(list(BRA_ARCHETYPES.keys())) if slot == "Bra" else None
                cand = generate_random_undergarment(
                    scenario=scenario,
                    slot=slot,
                    tier=3,
                    archetype=ug_arch,
                    gender=gender,
                    is_nsfw=True,
                    is_child=bool(is_child),
                )
                if isinstance(cand, dict):
                    base_item = cand
                else:
                    continue
            except Exception:
                continue
        elif slot == "Main Weapon" and (is_custom_weapon or clean_w_desc_arg or clean_w_arch):
            try:
                cand = build_custom_weapon_item(
                    clean_name,
                    description=eff_slot_desc,
                    scenario=scenario,
                    archetype_override=clean_w_arch or None,
                    tier=3,
                    preserve_exact_name=True,
                )
                if isinstance(cand, dict):
                    base_item = cand
            except Exception:
                pass
        elif slot in ("Main Weapon", "Off-Hand Weapon") or not base_item or not isinstance(base_item.get("metadata"), dict):
            gen_fn = slot_gens.get(slot)
            if gen_fn:
                try:
                    cand = gen_fn(clean_name)
                    if isinstance(cand, dict):
                        base_item = cand
                except Exception:
                    pass

        if isinstance(base_item, dict):
            meta = dict(base_item.get("metadata") or {})
            if not meta:
                meta = parse_equipment_metadata({"name": clean_name, "item_type": canonical_type, "slot": slot})
            meta["name"] = clean_name
            meta["tier"] = 3
            meta["slot"] = slot
            meta["item_type"] = canonical_type
            if slot == "Off-Hand Weapon":
                meta["handedness"] = "1H"
            if eff_slot_desc:
                meta["description"] = eff_slot_desc
            built_item = {
                "name": clean_name,
                "description": eff_slot_desc or str(meta.get("description") or "Starter gear"),
                "effect": serialize_item(meta),
                "slot_cost": safe_cost,
                "item_type": canonical_type,
                "metadata": meta,
            }
        else:
            meta = parse_equipment_metadata({"name": clean_name, "item_type": canonical_type, "slot": slot})
            meta["name"] = clean_name
            meta["tier"] = 3
            meta["slot"] = slot
            meta["item_type"] = canonical_type
            if slot == "Off-Hand Weapon":
                meta["handedness"] = "1H"
            if eff_slot_desc:
                meta["description"] = eff_slot_desc
            built_item = {
                "name": clean_name,
                "description": eff_slot_desc or "Starter gear",
                "effect": serialize_item(meta),
                "slot_cost": safe_cost,
                "item_type": canonical_type,
                "metadata": meta,
            }

        if not can_equip_item_in_scenario(built_item, slot, scenario, gender=gender, is_child=bool(is_child))[0]:
            continue
        verified[slot] = built_item

    # Enforce 18-slot conflict invariants on verified dict
    if "Main Weapon" in verified and _get_weapon_handedness(verified["Main Weapon"]) == "2H":
        verified.pop("Off-Hand Weapon", None)
        verified.pop("Shield", None)
    if "Off-Hand Weapon" in verified and "Shield" in verified:
        verified.pop("Shield", None)
    if "Armor" in verified and derive_armor_coverage(verified["Armor"]) == "full_suit":
        verified.pop("Outer Top", None)
        if _is_sealed_helmet_armor(verified["Armor"]):
            verified.pop("Head", None)
            verified.pop("Face", None)
    if "Head" in verified and is_enclosed_headwear(verified["Head"]):
        verified.pop("Face", None)
    if ("Inner Top" in verified and is_full_body_garment(verified["Inner Top"])) or (
        "Outer Top" in verified and is_full_body_garment(verified["Outer Top"])
    ):
        verified.pop("Bottom", None)
    if "Bra" in verified and is_full_undergarment_set(verified["Bra"]):
        verified.pop("Underwear", None)

    return verified


_EQUIP_CANONICAL_ORDER = (
    "Main Weapon",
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


async def _equip_starter_loadout_dict(
    user_id: int,
    loadout: dict,
    skip_weapon: bool = False,
    *,
    scenario: str = "",
    gender: str = "Male",
    is_child: bool = False,
):
    if not isinstance(loadout, dict):
        return
    from content.scenario_data import is_non_combat_scenario, is_school_scenario
    from mechanics.characters.persona.core import is_male_gender
    from mechanics.items.clothing import can_equip_item_in_scenario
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

    eff_scen = scenario or "fantasy"
    eff_male = is_male_gender(gender)
    ug_allowed = is_undergarment_slots_enabled(eff_scen, is_child=bool(is_child)) if scenario else True
    is_non_combat = is_non_combat_scenario(eff_scen) if scenario else False
    is_school = is_non_combat and (is_school_scenario(eff_scen) or any(k in str(eff_scen).lower() for k in ("school", "academy")))

    canonical_items: dict[str, tuple[str, str, str, int, dict]] = {}
    for raw_slot, item_data in loadout.items():
        if not item_data:
            continue
        hint = (
            item_data
            if isinstance(item_data, dict)
            else {"name": item_data[0], "description": item_data[1] if len(item_data) > 1 else ""}
            if isinstance(item_data, (list, tuple)) and item_data
            else {"name": str(item_data)}
        )
        slot = normalize_slot_alias(
            str(raw_slot or ""),
            hint,
            scenario=eff_scen,
            gender=gender,
            is_child=bool(is_child),
        )
        if not slot or slot not in cd.EQUIPMENT_SLOTS:
            continue
        if raw_slot != slot and slot in canonical_items:
            continue

        canonical_type = _resolve_slot_item_type(slot)
        if isinstance(item_data, dict):
            it_name = (item_data.get("name") or "").strip()
            it_type = canonical_type
            it_effect = item_data.get("effect") or item_data.get("description") or "Starter gear"
            it_cost = int(item_data.get("slot_cost", 1) or 1)
            cand_dict = dict(item_data)
            cand_dict.setdefault("item_type", it_type)
            cand_dict.setdefault("slot", slot)
        elif isinstance(item_data, (list, tuple)) and len(item_data) >= 1:
            it_name = str(item_data[0] or "").strip()
            it_type = canonical_type
            it_effect = str(item_data[1]).strip() if len(item_data) >= 2 and item_data[1] else "Starter gear"
            it_cost = int(item_data[2]) if len(item_data) >= 3 and isinstance(item_data[2], (int, float)) else 1
            cand_dict = {"name": it_name, "item_type": it_type, "slot": slot, "effect": it_effect}
        else:
            it_name = str(item_data).strip()
            it_type = canonical_type
            it_effect = "Starter gear"
            it_cost = 1
            cand_dict = {"name": it_name, "item_type": it_type, "slot": slot, "effect": it_effect}
        if not it_name:
            continue
        canonical_items[slot] = (it_name, it_type, it_effect, it_cost, cand_dict)

    main_is_2h = False
    if skip_weapon:
        try:
            existing_eq = await adb(db.get_equipment, user_id)
            if isinstance(existing_eq, dict) and existing_eq.get("Main Weapon"):
                main_is_2h = _get_weapon_handedness(existing_eq["Main Weapon"]) == "2H"
        except Exception:
            main_is_2h = False

    has_offhand_weapon = False
    has_full_suit_armor = False
    has_sealed_helmet_armor = False
    has_enclosed_head = False
    has_full_body_top = False
    has_full_ug_set = False

    for slot in _EQUIP_CANONICAL_ORDER:
        if slot not in canonical_items:
            continue
        if skip_weapon and slot == "Main Weapon":
            continue
        if is_non_combat and slot in ("Main Weapon", "Off-Hand Weapon", "Shield", "Armor"):
            continue
        if is_school and slot in ("Head", "Face", "Gloves"):
            continue
        if scenario and slot in ("Bra", "Underwear"):
            if not ug_allowed or (slot == "Bra" and eff_male):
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
        if slot == "Underwear" and has_full_ug_set:
            continue

        it_name, it_type, it_effect, it_cost, cand_dict = canonical_items[slot]
        if slot == "Off-Hand Weapon" and _get_weapon_handedness(cand_dict) == "2H":
            continue
        if not can_equip_item_in_scenario(cand_dict, slot, eff_scen, gender=gender, is_child=bool(is_child))[0]:
            continue

        item_id = await adb(
            db.add_item,
            user_id,
            it_name,
            item_type=it_type,
            effect=it_effect,
            slot_cost=it_cost,
            force=True,
        )
        try:
            await adb(db.equip_item, user_id, item_id, slot)
            if slot == "Main Weapon":
                main_is_2h = _get_weapon_handedness(cand_dict) == "2H"
            elif slot == "Off-Hand Weapon":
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
        except ValueError as equip_err:
            logger.warning("Starter gear item %r skipped for slot %s: %s", it_name, slot, equip_err)
            if item_id:
                try:
                    await adb(db.remove_item, user_id, item_id)
                except Exception:
                    pass


def _build_starting_weapon_effect(weapon_name: str, weapon_desc: str, scen_key: str) -> str:
    try:
        import mechanics.items.equipment as eq_mod
        if hasattr(eq_mod, "classify_weapon_profile") and hasattr(eq_mod, "format_gear_effect_string"):
            prof = eq_mod.classify_weapon_profile(weapon_name, weapon_desc or "", scenario=scen_key)
            return eq_mod.format_gear_effect_string(prof, description=weapon_desc or "Starting weapon")
    except Exception:
        pass
    try:
        from mechanics.items.weapons import generate_random_equipment as gen_weapon
        from mechanics.items.envelope import serialize_item
        w_item = gen_weapon(scenario=scen_key, slot="Weapon", tier=3, name=weapon_name)
        if isinstance(w_item, dict) and w_item.get("metadata"):
            meta = dict(w_item["metadata"])
            if weapon_desc:
                meta["description"] = weapon_desc
            return serialize_item(meta)
        if isinstance(w_item, dict) and w_item.get("effect"):
            return w_item["effect"]
    except Exception:
        pass
    return weapon_desc.strip() if (weapon_desc and weapon_desc.strip()) else "Starting weapon"


router = APIRouter()


_INVITE_CODE_ERR = "Invalid or missing server invite code."
_DISALLOWED_UNICODE_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})
_DUMMY_PASSWORD_HASH: Optional[str] = None


def _get_dummy_password_hash() -> str:
    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = db.hash_password("hikayat-dummy-timing-guard")
    return _DUMMY_PASSWORD_HASH


def _has_disallowed_unicode(text: str) -> bool:
    return any(unicodedata.category(ch) in _DISALLOWED_UNICODE_CATEGORIES for ch in text)


def _validate_username(username: Any) -> str:
    clean = unicodedata.normalize("NFKC", str(username or "")).strip()
    if len(clean) < 2 or len(clean) > 32:
        raise HTTPException(status_code=400, detail="Username must be between 2 and 32 characters.")
    if any(ch.isspace() or ord(ch) < 32 for ch in clean) or _has_disallowed_unicode(clean):
        raise HTTPException(
            status_code=400,
            detail="Username cannot contain whitespace or control/invisible characters.",
        )
    return clean


def _validate_display_name(raw: Any, *, fallback: str = "", allow_empty: bool = False) -> str:
    clean = unicodedata.normalize("NFKC", str(raw or "")).strip()
    if not clean:
        if allow_empty:
            return fallback
        raise HTTPException(status_code=400, detail="Display name must be between 1 and 64 characters.")
    if _has_disallowed_unicode(clean) or any(ord(ch) < 32 for ch in clean):
        raise HTTPException(
            status_code=400,
            detail="Display name cannot contain control or invisible formatting characters.",
        )
    if len(clean) > 64:
        raise HTTPException(status_code=400, detail="Display name must be at most 64 characters.")
    return clean


def _validate_password(password: Any) -> str:
    raw = password if isinstance(password, str) else ""
    if len(raw) < 4 or len(raw) > 256:
        raise HTTPException(status_code=400, detail="Password must be between 4 and 256 characters.")
    return raw


def _check_server_invite_code(invite_code: Optional[str]) -> None:
    expected = (os.getenv("HIKAYAT_INVITE_CODE") or "").strip()
    if not expected:
        return
    provided = str(invite_code or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail=_INVITE_CODE_ERR)


def _format_auth_user(
    user_row: dict[str, Any],
    *,
    char: Optional[dict[str, Any]] = None,
    include_token: bool = False,
) -> dict[str, Any]:
    uid = int(user_row["id"])
    tok_ver = int(user_row.get("token_version") or 1)
    is_guest = bool(int(user_row.get("is_guest") or 0))
    is_admin = bool(int(user_row.get("is_admin") or 0)) and not is_guest
    payload: dict[str, Any] = {
        "user_id": uid,
        "user_id_str": str(uid),
        "username": user_row.get("username") or user_row.get("display_name") or f"Guest-{uid}",
        "display_name": user_row.get("display_name") or user_row.get("username") or f"Guest-{uid}",
        "is_guest": is_guest,
        "is_admin": is_admin,
        "token_version": tok_ver,
        "has_character": char is not None,
        "character_name": char["name"] if char else None,
    }
    if include_token:
        payload["auth_token"] = issue_actor_token(uid, token_version=tok_ver)
    return payload


@router.get("/api/auth/config")
async def get_auth_config():
    """Return server authentication capabilities (`invite_required`, `is_share_mode`)."""
    expected_invite = (os.getenv("HIKAYAT_INVITE_CODE") or "").strip()
    return {
        "invite_required": bool(expected_invite),
        "is_share_mode": is_share_mode_active(),
    }


@router.post("/api/auth/register")
async def auth_register(req: RegisterAuthRequest, request: Request = None):
    """Register a new local web account with scrypt password hashing."""
    check_auth_rate_limit(request, bucket="register", limit=10, window_seconds=60.0)
    clean_username = _validate_username(req.username)
    clean_password = _validate_password(req.password)
    clean_display = _validate_display_name(req.display_name, fallback=clean_username, allow_empty=True)
    _check_server_invite_code(req.invite_code)
    allow_auto_admin = is_direct_localhost_origin(request)
    try:
        user_row = await adb(
            db.create_user,
            clean_username,
            clean_password,
            display_name=clean_display,
            auto_admin_if_first=allow_auto_admin,
        )
    except ValueError as exc:
        msg = str(exc)
        status = 409 if "already taken" in msg.lower() else 400
        raise HTTPException(status_code=status, detail=msg) from exc
    return _format_auth_user(user_row, include_token=True)


@router.post("/api/auth/login")
async def auth_login(req: LoginAuthRequest, request: Request = None):
    """Authenticate an existing registered local user and return a signed actor token."""
    check_auth_rate_limit(request, bucket="login", limit=15, window_seconds=60.0)
    clean_username = unicodedata.normalize("NFKC", str(req.username or "")).strip()
    raw_password = req.password if isinstance(req.password, str) else ""
    if not clean_username or not raw_password:
        raise HTTPException(status_code=400, detail="Username and password are required.")
    if len(raw_password) > 256:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    user_row = await adb(db.get_user_by_username, clean_username)
    if user_row is None or int(user_row.get("is_guest") or 0) != 0:
        await adb(db.verify_password, raw_password, _get_dummy_password_hash())
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    if not await adb(db.verify_password, raw_password, str(user_row.get("password_hash") or "")):
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    uid = int(user_row["id"])
    char = await adb(db.get_character, uid)
    return _format_auth_user(user_row, char=char, include_token=True)


@router.post("/api/auth/guest")
async def auth_guest(req: Optional[GuestAuthRequest] = Body(default=None), request: Request = None):
    """Create a persistent guest `users` row for instant browser play."""
    check_auth_rate_limit(request, bucket="guest", limit=30, window_seconds=60.0)
    raw_name = ((req.display_name or req.guest_name or "").strip()) if req is not None else ""
    user_row = await adb(db.create_guest_user, raw_name)
    return _format_auth_user(user_row, include_token=True)


@router.get("/api/auth/me")
async def auth_me(request: Request = None):
    """Return the authenticated user's profile and active character metadata."""
    user_row = await require_authenticated_user(request)
    uid = int(user_row["id"])
    char = await adb(db.get_character, uid)
    return _format_auth_user(user_row, char=char, include_token=False)


@router.post("/api/auth/upgrade-guest")
async def auth_upgrade_guest(req: UpgradeGuestRequest, request: Request = None):
    """Atomically promote a signed-in guest account to a full password-protected account."""
    check_auth_rate_limit(request, bucket="upgrade_guest", limit=15, window_seconds=60.0)
    user_row = await require_authenticated_user(request)
    uid = int(user_row["id"])
    if req.user_id is not None and int(req.user_id) != uid:
        raise HTTPException(status_code=403, detail="Cannot upgrade another user's account.")
    if int(user_row.get("is_guest") or 0) != 1:
        raise HTTPException(status_code=400, detail="Only guest accounts can be upgraded.")
    _check_server_invite_code(req.invite_code)
    clean_username = _validate_username(req.username)
    clean_password = _validate_password(req.password)
    clean_display: Optional[str] = None
    if req.display_name is not None and str(req.display_name).strip():
        clean_display = _validate_display_name(req.display_name, allow_empty=False)
    allow_auto_admin = is_direct_localhost_origin(request)
    try:
        upgraded = await adb(
            db.upgrade_guest_user,
            uid,
            clean_username,
            clean_password,
            display_name=clean_display,
            auto_admin_if_first=allow_auto_admin,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        msg = str(exc)
        status = 409 if "already taken" in msg.lower() else 400
        raise HTTPException(status_code=status, detail=msg) from exc
    char = await adb(db.get_character, uid)
    return {"success": True, **_format_auth_user(upgraded, char=char, include_token=True)}


@router.patch("/api/auth/profile")
async def auth_update_profile(req: ProfileUpdateRequest, request: Request = None):
    """Update the authenticated user's display name."""
    user_row = await require_authenticated_user(request)
    uid = int(user_row["id"])
    clean_display = _validate_display_name(req.display_name, allow_empty=False)
    updated = await adb(db.update_user_display_name, uid, clean_display)
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found.")
    char = await adb(db.get_character, uid)
    return {"success": True, **_format_auth_user(updated, char=char, include_token=False)}


@router.post("/api/auth/change-password")
async def auth_change_password(req: ChangePasswordRequest, request: Request = None):
    """Verify current password, rotate password hash + `token_version`, and return a fresh token."""
    check_auth_rate_limit(request, bucket="change_password", limit=15, window_seconds=60.0)
    user_row = await require_authenticated_user(request)
    uid = int(user_row["id"])
    if int(user_row.get("is_guest") or 0) != 0:
        raise HTTPException(status_code=400, detail="Guest accounts must upgrade before changing password.")
    if (
        not isinstance(req.current_password, str)
        or len(req.current_password) > 256
        or not await adb(db.verify_password, req.current_password, str(user_row.get("password_hash") or ""))
    ):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    clean_new = _validate_password(req.new_password)
    updated = await adb(db.update_user_password, uid, clean_new)
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found.")
    char = await adb(db.get_character, uid)
    return {"success": True, **_format_auth_user(updated, char=char, include_token=True)}


@router.delete("/api/auth/account")
async def auth_delete_account(
    req: Optional[DeleteAccountRequest] = Body(default=None),
    request: Request = None,
):
    """Delete the authenticated user account and all personal records permanently."""
    check_auth_rate_limit(request, bucket="delete_account", limit=15, window_seconds=60.0)
    user_row = await require_authenticated_user(request)
    uid = int(user_row["id"])
    is_guest = int(user_row.get("is_guest") or 0) != 0
    if not is_guest:
        pw = req.password if req is not None else None
        if (
            not isinstance(pw, str)
            or len(pw) > 256
            or not await adb(db.verify_password, pw, str(user_row.get("password_hash") or ""))
        ):
            raise HTTPException(status_code=401, detail="Valid password is required to delete your account.")

    session_ids = await adb(db.get_user_session_ids, uid)
    async with distributed_adventure_lock(uid, session_ids):
        result = await adb(db.delete_user_account, uid)

    for sid in session_ids:
        await manager.disconnect_user(
            sid,
            uid,
            event_type="ACCOUNT_DELETED",
            reason="Account deleted.",
            close_code=1000,
        )

    return {"success": True, **result}


async def _resolve_request_ui_lang(lang: Optional[str] = None, user_id: Optional[int] = None) -> str:
    if lang and str(lang).strip():
        return scenario_data.normalize_locale_code(lang)
    if user_id:
        try:
            st = await adb(db.get_settings, int(user_id))
            if isinstance(st, dict) and st.get("ui_language"):
                return scenario_data.normalize_locale_code(st["ui_language"])
        except Exception:
            pass
    return "en"


@router.get("/api/scenarios")
async def get_scenarios(lang: Optional[str] = None, user_id: Optional[int] = None):
    """Returns available scenario templates, localized when `lang` or `user_id` specifies a non-English UI locale."""
    try:
        eff_lang = await _resolve_request_ui_lang(lang, user_id)
        scenarios = scenario_data.get_localized_scenarios(eff_lang) if eff_lang != "en" else scenario_data.load_scenarios()
        scenario_list = [
            {
                "key": k,
                "name": v.get("display_name") or v.get("name", k),
                "display_name": v.get("display_name") or v.get("name", k),
                "dropdown_label": scenario_data.get_scenario_dropdown_label(v, lang=eff_lang),
                "emoji": v.get("emoji", "🗺️"),
                "tags": v.get("tags", []),
                "description": v.get("description", ""),
                "family_root": scenario_variants.get_scenario_family_root(k),
                "variant_label": scenario_variants.get_variant_label(k, eff_lang),
                "variant_tags": scenario_variants.get_variant_tags(k),
            }
            for k, v in (scenarios.items() if isinstance(scenarios, dict) else [])
            if not k.startswith("custom_combinator_")
        ]
        return {"scenarios": scenarios, "scenario_list": scenario_list}
    except Exception as e:
        logger.error(f"Error loading scenarios: {e}")
        return {
            "scenarios": {"fantasy": {"name": "Realms of Myth & Magic", "display_name": "Realms of Myth & Magic", "description": "High fantasy realm"}},
            "scenario_list": [{"key": "fantasy", "name": "Realms of Myth & Magic", "display_name": "Realms of Myth & Magic", "dropdown_label": "Realms of Myth & Magic [Fantasy]", "emoji": "⚔️", "description": "High fantasy realm"}],
        }


@router.get("/api/genres")
async def get_genres(lang: Optional[str] = None, user_id: Optional[int] = None):
    """Returns available genres dictionary with separated core genres and modifiers."""
    try:
        eff_lang = await _resolve_request_ui_lang(lang, user_id)
        genres = scenario_data.get_localized_genres(eff_lang) if eff_lang != "en" else scenario_data.load_genres()
        core_genres = [{"key": k, **v} for k, v in genres.items() if v.get("category") == "genre"]
        modifiers = [{"key": k, **v} for k, v in genres.items() if v.get("category") == "modifier"]
        genre_list = [{"key": k, **v} for k, v in genres.items()]
        return {"genres": genres, "settings": core_genres, "modifiers": modifiers, "genre_list": genre_list}
    except Exception as e:
        logger.error(f"Error loading genres: {e}")
        return {"genres": {}, "settings": [], "modifiers": [], "genre_list": []}


@router.get("/api/class-templates")
async def get_class_templates(
    request: Request,
    scenario: Optional[str] = None,
    tags: Optional[str] = None,
    starting_faction: Optional[str] = None,
    lang: Optional[str] = None,
    user_id: Optional[int] = None,
    character_id: Optional[int] = None,
    is_child: Optional[bool] = None,
):
    """Returns preset class options and starting weapons, supporting custom multi-tag scenarios and all-genre browsing."""
    eff_is_child = bool(is_child)
    if character_id is not None:
        char_row = await adb(db.get_character_by_id, int(character_id))
        if not char_row:
            raise HTTPException(status_code=404, detail="Character not found")
        char_owner_id = int(char_row.get("user_id") or 0)
        if char_owner_id <= 0:
            raise HTTPException(status_code=403, detail="Forbidden: character ownership cannot be verified")
        canonical_owner_id = await verify_user_access(request, char_owner_id)
        if user_id is not None:
            canonical_req_uid = int(await adb(db.resolve_canonical_user_id, int(user_id)) or int(user_id))
            if canonical_req_uid != canonical_owner_id:
                raise HTTPException(status_code=403, detail="Forbidden: character belongs to another user")
        from mechanics.characters.rosters.origin_mode import is_child_player_profile
        owner_settings = await adb(db.get_user_settings, canonical_owner_id)
        eff_is_child = bool(is_child) or bool(
            is_child_player_profile(
                {"player_age_group": (owner_settings or {}).get("player_age_group")},
                char_row,
            )
        )

    raw_templates = cd.load_class_templates()
    all_classes = {}
    for s_key, cls_dict in raw_templates.items():
        if isinstance(cls_dict, dict):
            for c_name, c_info in cls_dict.items():
                if isinstance(c_info, dict):
                    all_classes[c_name] = {**c_info, "source_scenario": s_key}
    try:
        from mechanics.items.anomalous_gear import get_all_anomalous_faction_classes
        all_classes.update(get_all_anomalous_faction_classes())
    except Exception:
        pass

    all_starting_weapons = cd.get_all_starting_weapons()
    resolved_scenario = scenario or "fantasy"
    is_anom = scenario_data.is_anomalous_incursions_scenario(resolved_scenario)
    faction_classes = {}
    faction_starting_weapons = {}

    if is_anom:
        from mechanics.items.anomalous_gear import (
            ANOMALOUS_FACTION_CLASSES,
            ANOMALOUS_FACTION_WEAPONS,
            get_anomalous_faction_classes,
            get_anomalous_faction_weapons,
        )
        norm_fac = starting_faction or "public_agency"
        classes = {
            c_name: {**c_info, "source_scenario": resolved_scenario, "faction": norm_fac}
            for c_name, c_info in get_anomalous_faction_classes(norm_fac).items()
        }
        starting_weapons = get_anomalous_faction_weapons(norm_fac)
        faction_classes = {
            f_key: {
                c_name: {**c_info, "source_scenario": resolved_scenario, "faction": f_key}
                for c_name, c_info in f_classes.items()
            }
            for f_key, f_classes in ANOMALOUS_FACTION_CLASSES.items()
            if scenario_data.is_anomalous_high_school_scenario(resolved_scenario) or f_key != "student_freelancer"
        }
        faction_starting_weapons = {
            f_key: wpns
            for f_key, wpns in ANOMALOUS_FACTION_WEAPONS.items()
            if scenario_data.is_anomalous_high_school_scenario(resolved_scenario) or f_key != "student_freelancer"
        }
    elif not scenario or scenario == "all":
        classes = all_classes
        starting_weapons = all_starting_weapons
    elif scenario == "custom" or (tags and tags.strip()):
        raw_tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]
        valid_tags = scenario_data.resolve_tag_keys(raw_tag_list) if raw_tag_list else ["fantasy"]
        resolved_scenario = scenario_data.resolve_scenario_or_custom_key(valid_tags)

        matched_scen_keys = []
        for t in valid_tags:
            t_key = None
            if t in raw_templates:
                t_key = t
            elif cd.TAG_TO_TEMPLATE_KEY.get(t) in raw_templates:
                t_key = cd.TAG_TO_TEMPLATE_KEY[t]
            else:
                resolved_t = cd._resolve_template_scenario_key(t, raw_templates)
                if resolved_t in raw_templates and (resolved_t != "fantasy" or t == "fantasy"):
                    t_key = resolved_t
            if t_key and t_key not in matched_scen_keys:
                matched_scen_keys.append(t_key)

        if not matched_scen_keys:
            fallback_key = cd._resolve_template_scenario_key(resolved_scenario, raw_templates)
            matched_scen_keys.append(fallback_key)

        classes = {}
        starting_weapons = []
        seen_weapons = set()
        for m_key in matched_scen_keys:
            for c_name, c_info in (raw_templates.get(m_key) or {}).items():
                if isinstance(c_info, dict) and c_name not in classes:
                    classes[c_name] = {**c_info, "source_scenario": m_key}
            for w in cd.get_starting_weapons(m_key):
                w_name = w.get("name") if isinstance(w, dict) else w
                if w_name and w_name not in seen_weapons:
                    seen_weapons.add(w_name)
                    starting_weapons.append(w)

        if not classes:
            classes = all_classes
        if not starting_weapons:
            starting_weapons = all_starting_weapons
    else:
        target_key = cd._resolve_template_scenario_key(scenario, raw_templates)
        raw_scen_classes = cd.get_class_templates(scenario)
        classes = {
            c_name: ({**c_info, "source_scenario": target_key} if isinstance(c_info, dict) else c_info)
            for c_name, c_info in (raw_scen_classes or {}).items()
        }
        starting_weapons = cd.get_starting_weapons(scenario)

    is_non_combat = scenario_data.is_non_combat_scenario(resolved_scenario)
    if is_non_combat:
        starting_weapons = []

    race_options = [
        "Human", "Elf", "Dwarf", "Dark Elf", "Orc", "Goblin", "Gnome", "Halfling",
        "Beastfolk / Anthro", "Half-Beast / Hybrid", "Cyborg", "Android / Synth",
        "Mutant", "Alien", "Dragonkin", "Angel", "Demon", "Tiefling"
    ]
    is_anom_tpl = scenario_data.is_anomalous_incursions_scenario(resolved_scenario)
    anom_attrs: list[str] = []
    anom_archs: list[str] = []
    anom_meds: list[str] = []
    med_synergy: dict[str, list[str]] = {}
    if is_anom_tpl:
        from mechanics.magic.spells.awakened_kits import (
            ANOMALOUS_ATTRIBUTES,
            COMBAT_ARCHETYPES,
            ABILITY_MEDIUMS,
            MEDIUM_STAT_SYNERGY,
        )
        anom_attrs = list(ANOMALOUS_ATTRIBUTES)
        anom_archs = list(COMBAT_ARCHETYPES)
        anom_meds = list(ABILITY_MEDIUMS)
        med_synergy = {k: list(v) for k, v in MEDIUM_STAT_SYNERGY.items()}

    eff_lang = await _resolve_request_ui_lang(lang, user_id)
    if eff_lang != "en":
        classes = {
            c_n: cd.localize_class_template(c_n, c_i, eff_lang) if isinstance(c_i, dict) else c_i
            for c_n, c_i in classes.items()
        }
        all_classes = {
            c_n: cd.localize_class_template(c_n, c_i, eff_lang) if isinstance(c_i, dict) else c_i
            for c_n, c_i in all_classes.items()
        }
        faction_classes = {
            f_k: {
                c_n: cd.localize_class_template(c_n, c_i, eff_lang) if isinstance(c_i, dict) else c_i
                for c_n, c_i in f_cls.items()
            }
            for f_k, f_cls in faction_classes.items()
        }
    starting_weapons_localized = cd.get_localized_starting_weapons_map(all_starting_weapons, eff_lang)
    from mechanics.items.weapons import get_weapon_archetype_options
    weapon_archetype_options = get_weapon_archetype_options()
    hook_target_scen = (
        "all"
        if (not scenario or scenario == "all") and not (tags and tags.strip())
        else resolved_scenario
    )
    starting_hooks = scenario_data.list_starting_hooks(
        hook_target_scen,
        tags=tags,
        faction_key=starting_faction,
        lang=eff_lang,
        is_child=eff_is_child,
    )
    faction_starting_hooks = (
        scenario_data.list_faction_starting_hooks(
            resolved_scenario,
            lang=eff_lang,
            is_child=eff_is_child,
        )
        if is_anom
        else {}
    )

    return {
        "classes": classes,
        "starting_weapons": starting_weapons,
        "starting_weapons_localized": starting_weapons_localized,
        "faction_classes": faction_classes,
        "faction_starting_weapons": faction_starting_weapons,
        "starting_hooks": starting_hooks,
        "faction_starting_hooks": faction_starting_hooks,
        "weapon_archetype_options": weapon_archetype_options,
        "is_non_combat": is_non_combat,
        "is_anomalous_incursions": is_anom_tpl,
        "is_anomalous_high_school": scenario_data.is_anomalous_high_school_scenario(resolved_scenario),
        "student_grades": ["Freshman", "Sophomore", "Junior", "Senior"] if scenario_data.is_anomalous_high_school_scenario(resolved_scenario) else [],
        "anomalous_attributes": anom_attrs,
        "combat_archetypes": anom_archs,
        "ability_mediums": anom_meds,
        "medium_stat_synergy": med_synergy,
        "all_classes": all_classes,
        "all_starting_weapons": all_starting_weapons,
        "resolved_scenario": resolved_scenario,
        "gender_options": cd.GENDER_OPTIONS,
        "race_options": race_options,
        "equipment_slots": cd.EQUIPMENT_SLOTS,
        "stat_names": cd.STAT_NAMES,
        "stat_effects": cd.STAT_EFFECTS,
        "base_stat_value": cd.BASE_STAT_VALUE,
        "point_buy_pool": cd.POINT_BUY_POOL,
        "max_total_points": len(cd.STATS) * cd.BASE_STAT_VALUE + cd.POINT_BUY_POOL,
    }


@router.post("/api/character/preview-gear")
async def preview_character_gear(req: PreviewGearRequest, request: Request = None):
    """Generates or retrieves a preview of starting equipment for Character Creation Studio without requiring an existing DB character."""
    from mechanics.system.input_sanitizer import sanitize_character_name, sanitize_prompt_lore
    from mechanics.items.weapons import build_custom_weapon_item, summarize_weapon_profile

    chosen_class = sanitize_character_name(req.char_class or "Warrior", max_len=60, fallback="Warrior")
    clean_class_desc = sanitize_prompt_lore(req.class_description or "", max_len=CLASS_DESC_MAX)
    scen_key = req.scenario or "fantasy"
    if scen_key == "custom" or req.tags:
        scen_key = scenario_data.resolve_scenario_or_custom_key(req.tags or "fantasy")

    gender = req.gender or "Male"
    race = req.race or "Human"
    weapon_name = sanitize_character_name(req.starting_weapon or "", max_len=80, fallback="")
    clean_weapon_desc = sanitize_prompt_lore(req.weapon_description or "", max_len=WEAPON_DESC_MAX)
    clean_arch_override = sanitize_character_name(req.weapon_archetype_override or "", max_len=40, fallback="").lower()
    if clean_arch_override == "auto":
        clean_arch_override = ""
    starting_faction = (req.starting_faction or "").strip()
    if scenario_data.is_anomalous_high_school_scenario(scen_key) and (
        getattr(req, "origin_mode", "") == "student" or starting_faction in ("student_freelancer", "student")
    ):
        starting_faction = "student_freelancer"

    from mechanics.characters.persona.core import is_male_gender
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.items.equipment.slots import is_undergarment_slots_enabled

    is_non_combat = scenario_data.is_non_combat_scenario(scen_key)
    is_anomalous = scenario_data.is_anomalous_incursions_scenario(scen_key)
    is_child_preview = is_child_player_profile(None, {"age_group": getattr(req, "age_group", None)})
    undergarments_allowed = is_undergarment_slots_enabled(scen_key, is_child=is_child_preview)
    if is_non_combat:
        weapon_name = ""
        clean_weapon_desc = ""
        clean_arch_override = ""

    all_templates = cd.get_all_class_templates()
    is_preset_class = chosen_class in all_templates

    raw_loadout: dict = {}
    used_ai_gear = False
    if req.use_ai_custom_gear:
        actor_uid = await verify_optional_strict_actor(request)
        if actor_uid is None and is_strict_auth_context(request):
            raise HTTPException(status_code=401, detail="Authentication required or invalid actor token.")
        check_llm_rate_limit(
            request,
            actor_uid or 0,
            bucket="utility_llm",
            capacity=4.0,
            refill_per_sec=0.2,
        )
        try:
            import game_engine
            if hasattr(game_engine, "generate_custom_starter_gear"):
                ai_res = await game_engine.generate_custom_starter_gear(
                    char_class=chosen_class,
                    class_description=clean_class_desc,
                    scenario=scen_key,
                    gender=gender,
                    race=race,
                    weapon_name=weapon_name,
                    is_child=is_child_preview,
                )
                if isinstance(ai_res, dict) and ai_res:
                    if is_anomalous:
                        from mechanics.items.anomalous_gear import apply_anomalous_faction_starter_theme
                        ai_res = apply_anomalous_faction_starter_theme(
                            ai_res,
                            scenario=scen_key,
                            starting_faction=starting_faction or "public_agency",
                            gender=gender,
                            race=race,
                            char_class=chosen_class,
                        )
                    raw_loadout = ai_res
                    used_ai_gear = True
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as e:
            logger.warning(f"Preview AI custom starter gear fallback: {e}")

    if not raw_loadout:
        if (
            not req.force_dynamic
            and is_preset_class
            and not is_anomalous
            and not clean_class_desc
            and not clean_weapon_desc
            and not clean_arch_override
        ):
            raw_loadout = cd.get_starter_gear_by_class(
                scen_key,
                chosen_class,
                gender=gender,
                race=race,
                is_nsfw=undergarments_allowed,
                is_child=is_child_preview,
            )
        else:
            try:
                raw_loadout = cd.generate_starter_equipment_loadout(
                    scenario=scen_key,
                    char_class=chosen_class,
                    gender=gender,
                    race=race,
                    weapon_name=weapon_name,
                    tier=3,
                    starting_faction=starting_faction or "public_agency",
                    class_description=clean_class_desc,
                    weapon_description=clean_weapon_desc,
                    weapon_archetype_override=clean_arch_override,
                    is_nsfw=undergarments_allowed,
                    is_child=is_child_preview,
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as e:
                logger.warning(f"Preview procedural loadout fallback: {e}")
                if is_preset_class:
                    raw_loadout = cd.get_starter_gear_by_class(
                        scen_key,
                        chosen_class,
                        gender=gender,
                        race=race,
                        is_nsfw=undergarments_allowed,
                        is_child=is_child_preview,
                    )

    if not is_non_combat and isinstance(raw_loadout, dict):
        has_custom_w = bool(clean_weapon_desc or clean_arch_override)
        existing_w = raw_loadout.get("Main Weapon") or raw_loadout.get("Weapon")
        existing_w_name = (
            str(existing_w.get("name") or "").strip()
            if isinstance(existing_w, dict)
            else str(existing_w or "").strip()
        )
        if weapon_name and (not existing_w or existing_w_name.lower() != weapon_name.lower() or has_custom_w):
            built_w = build_custom_weapon_item(
                weapon_name,
                description=clean_weapon_desc,
                scenario=scen_key,
                archetype_override=clean_arch_override or None,
                tier=3,
                preserve_exact_name=True,
            )
            built_w["slot"] = "Main Weapon"
            raw_loadout["Main Weapon"] = built_w
            raw_loadout.pop("Weapon", None)
        elif used_ai_gear and (weapon_name or has_custom_w):
            eff_w_name = weapon_name or existing_w_name or "Custom Weapon"
            built_w = build_custom_weapon_item(
                eff_w_name,
                description=clean_weapon_desc,
                scenario=scen_key,
                archetype_override=clean_arch_override or None,
                tier=3,
                preserve_exact_name=True,
            )
            built_w["slot"] = "Main Weapon"
            raw_loadout["Main Weapon"] = built_w
            raw_loadout.pop("Weapon", None)

    if is_non_combat and isinstance(raw_loadout, dict):
        raw_loadout.pop("Main Weapon", None)
        raw_loadout.pop("Weapon", None)
        raw_loadout.pop("Off-Hand Weapon", None)
        raw_loadout.pop("Shield", None)
        raw_loadout.pop("Armor", None)
    main_w_item = (raw_loadout.get("Main Weapon") or raw_loadout.get("Weapon")) if isinstance(raw_loadout, dict) else None
    weapon_profile = (
        summarize_weapon_profile(main_w_item)
        if (not is_non_combat and main_w_item)
        else None
    )
    normalized = _normalize_loadout_dict(raw_loadout, scenario=scen_key, gender=gender, is_child=is_child_preview)
    if is_non_combat and isinstance(normalized, dict):
        from mechanics.items.clothing import can_equip_item_in_scenario
        normalized.pop("Main Weapon", None)
        normalized.pop("Off-Hand Weapon", None)
        normalized.pop("Shield", None)
        normalized.pop("Armor", None)
        is_school = scenario_data.is_school_scenario(scen_key)
        if is_school:
            normalized.pop("Head", None)
            normalized.pop("Face", None)
            normalized.pop("Gloves", None)
        else:
            for slot in ("Head", "Face", "Gloves", "Outer Top"):
                item = normalized.get(slot)
                if item and not can_equip_item_in_scenario(item, slot, scen_key, gender=gender, is_child=is_child_preview)[0]:
                    normalized.pop(slot, None)

        if not normalized.get("Inner Top"):
            normalized["Inner Top"] = (
                {
                    "name": "Crisp White Academy Shirt",
                    "description": "Clean buttoned white dress shirt worn underneath school outerwear.",
                    "effect": "Clean buttoned white dress shirt worn underneath school outerwear.",
                    "slot_cost": 1,
                    "item_type": "Clothing",
                }
                if is_school
                else {
                    "name": "Casual Cotton Shirt",
                    "description": "Comfortable everyday shirt.",
                    "effect": "Comfortable everyday shirt.",
                    "slot_cost": 1,
                    "item_type": "Clothing",
                }
            )
        if is_school and not normalized.get("Outer Top"):
            normalized["Outer Top"] = {
                "name": "School Uniform Blazer",
                "description": "Standard academy uniform blazer.",
                "effect": "Standard academy uniform blazer.",
                "slot_cost": 1,
                "item_type": "Clothing",
            }

        shoes_item = normalized.get("Shoes")
        if not shoes_item or not can_equip_item_in_scenario(shoes_item, "Shoes", scen_key, gender=gender, is_child=is_child_preview)[0]:
            normalized["Shoes"] = (
                {
                    "name": "Standard School Loafers",
                    "description": "Polished uniform loafers suitable for daily academy wear.",
                    "effect": "Polished uniform loafers suitable for daily academy wear.",
                    "slot_cost": 1,
                    "item_type": "Shoes",
                }
                if is_school
                else {
                    "name": "Comfortable Sneakers",
                    "description": "Flexible and comfortable everyday walking sneakers.",
                    "effect": "Flexible and comfortable everyday walking sneakers.",
                    "slot_cost": 1,
                    "item_type": "Shoes",
                }
            )

    if isinstance(normalized, dict):
        if not undergarments_allowed:
            normalized.pop("Bra", None)
            normalized.pop("Underwear", None)
        elif is_male_gender(gender):
            normalized.pop("Bra", None)
    starting_items = [
        {"name": item[0], "item_type": item[1], "effect": item[2], "description": item[2], "slot_cost": item[3]}
        for item in (cd.get_starting_items(scen_key, chosen_class, starting_faction=starting_faction or "public_agency") or [])
        if isinstance(item, (list, tuple)) and len(item) >= 4
    ]
    return {
        "success": True,
        "scenario": scen_key,
        "loadout": normalized,
        "starting_items": starting_items,
        "weapon_profile": weapon_profile,
    }


def _resolve_validated_player_age_group(
    raw_val: Optional[str],
    *,
    allow_default: bool = True,
) -> Optional[str]:
    """Validates and normalizes a player age_group against PLAYER_SELECTABLE_AGE_GROUPS."""
    from mechanics.characters.rosters.roster_tags import (
        AGE_GROUP_YOUNG_ADULT,
        PLAYER_SELECTABLE_AGE_GROUPS,
        normalize_age_group,
    )

    if raw_val is None or not str(raw_val).strip():
        return AGE_GROUP_YOUNG_ADULT if allow_default else None
    norm = normalize_age_group(raw_val)
    if norm not in PLAYER_SELECTABLE_AGE_GROUPS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid age_group '{raw_val}'. "
                f"Allowed values: {', '.join(PLAYER_SELECTABLE_AGE_GROUPS)}."
            ),
        )
    return norm


_SAFE_HUB_TOKEN_RE = re.compile(
    r"\b(?:sanctuary|residential|medical|inn|clinic|hospital|infirmary|shrine|temple|dojo|counselor|faction[\s_]?hq|nsfw[\s_]?faction[\s_]?hq)\b",
    re.IGNORECASE,
)


def _is_respec_safe_hub(
    session: Optional[Mapping[str, Any]],
    current_node: Optional[Mapping[str, Any]],
    *,
    has_world_nodes: Optional[bool] = None,
    is_residential_safe: Optional[bool] = None,
) -> bool:
    """Return True when the character is at a curated safe hub or a legacy/session-less state."""
    if not isinstance(session, Mapping) or not session.get("id"):
        return True

    if current_node is None:
        if has_world_nodes is False:
            return True
        if has_world_nodes is None and not str(session.get("current_node_id") or "").strip():
            return True
        if is_residential_safe is True:
            return True
        if has_world_nodes is None and _SAFE_HUB_TOKEN_RE.search(str(session.get("current_location") or "")):
            return True
        return False

    raw_state = current_node.get("state_json") if "state_json" in current_node else current_node.get("state")
    state_dict: dict[str, Any] = {}
    if isinstance(raw_state, Mapping):
        state_dict = dict(raw_state)
    elif isinstance(raw_state, str) and raw_state.strip():
        try:
            parsed_st = json.loads(raw_state)
            if isinstance(parsed_st, Mapping):
                state_dict = dict(parsed_st)
        except (TypeError, ValueError, json.JSONDecodeError):
            state_dict = {}

    is_sanctuary_exempt = bool(
        state_dict.get("safe_sanctuary_exempt") or current_node.get("safe_sanctuary_exempt")
    )
    if is_sanctuary_exempt:
        return True

    if is_residential_safe is True:
        return True

    if bool(current_node.get("is_transit_hub")):
        return False

    cat_low = str(current_node.get("category") or "").strip().lower()
    ntype_low = str(current_node.get("node_type") or "").strip().lower()
    if cat_low == "residential" or ntype_low == "residential" or bool(state_dict.get("is_faction_hq")):
        return True

    node_id_low = str(current_node.get("node_id") or "").strip().lower()
    name_low = str(current_node.get("name") or "").strip().lower()
    if node_id_low in ("loc_player_house", "sub_player_bedroom") or "player's house" in name_low:
        return True

    corpus_parts = [
        cat_low,
        ntype_low,
        node_id_low.replace("_", " "),
        name_low,
        str(current_node.get("atmosphere") or ""),
        " ".join(str(v) for v in state_dict.values() if isinstance(v, str)),
    ]
    return bool(_SAFE_HUB_TOKEN_RE.search(" ".join(corpus_parts)))


def _resolve_session_respec_safe_hub(
    session: Optional[Mapping[str, Any]],
    session_id: Optional[int],
) -> bool:
    """Resolve current safe-hub eligibility for an active session inside a ReadUnitOfWork."""
    if not session_id or not isinstance(session, Mapping):
        return _is_respec_safe_hub(session, None)

    from mechanics.world.locations.residences import is_residential_safe_zone

    all_nodes = db.get_session_world_nodes(int(session_id)) or []
    has_nodes = bool(all_nodes)
    curr_nid = str(session.get("current_node_id") or "").strip()
    curr_node = db.get_world_node(int(session_id), curr_nid) if curr_nid else None
    is_res_safe = (
        is_residential_safe_zone(
            int(session_id),
            node_id=curr_nid,
            location_str=str(session.get("current_location") or ""),
            session=session,
            world_node=curr_node,
            world_node_loaded=bool(curr_node),
        )
        if has_nodes
        else True
    )
    return _is_respec_safe_hub(
        session,
        curr_node,
        has_world_nodes=has_nodes,
        is_residential_safe=is_res_safe,
    )


def _populate_character_attribute_fields(
    d: dict[str, Any],
    *,
    session: Optional[Mapping[str, Any]] = None,
    base_stats_override: Optional[Mapping[str, int]] = None,
    effective_stats: Optional[Mapping[str, int]] = None,
    used_slots: Optional[int] = None,
    capacity: Optional[int] = None,
    in_safe_hub: Optional[bool] = None,
) -> dict[str, Any]:
    """Populate Core Attributes grouping, breakpoints, Apex, aptitude title, preview, and respec info."""
    from mechanics.attributes import (
        ATTRIBUTE_GROUPS,
        CORE_ATTRIBUTES,
        STAT_COLUMN_MAP,
        compute_allocation_preview,
        evaluate_attribute_passives,
        resolve_aptitude_build_title,
        xp_needed_for_level,
    )
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room

    if isinstance(base_stats_override, Mapping) and all(s in base_stats_override for s in CORE_ATTRIBUTES):
        base_stats = {s: max(1, int(base_stats_override[s] or 1)) for s in CORE_ATTRIBUTES}
    else:
        base_stats = {
            s: max(1, int(d.get(STAT_COLUMN_MAP[s]) or 1))
            for s in CORE_ATTRIBUTES
        }
        if d.get("_spirit_court_bonuses_applied") and isinstance(d.get("_spirit_court_stat_bonuses"), Mapping):
            sc_app = d["_spirit_court_stat_bonuses"]
            for s in CORE_ATTRIBUTES:
                base_stats[s] = max(1, base_stats[s] - int(sc_app.get(s, 0) or 0))

    if isinstance(effective_stats, Mapping) and all(s in effective_stats for s in CORE_ATTRIBUTES):
        eff_stats = {s: max(1, int(effective_stats[s] or 1)) for s in CORE_ATTRIBUTES}
    elif isinstance(d.get("special_modifiers"), Mapping) and isinstance(d["special_modifiers"].get("effective"), Mapping):
        raw_eff = d["special_modifiers"]["effective"]
        eff_stats = {s: max(1, int(raw_eff.get(s, base_stats[s]) or 1)) for s in CORE_ATTRIBUTES}
    else:
        eff_stats = dict(base_stats)

    scen_val = str(
        d.get("scenario")
        or (session.get("scenario") if isinstance(session, Mapping) else None)
        or "fantasy"
    )
    is_non_combat = scenario_data.is_non_combat_scenario(scen_val)
    passives = evaluate_attribute_passives(
        eff_stats,
        base_stats,
        actor_role="player",
        is_non_combat=is_non_combat,
    )
    apex_stat = passives.get("apex_stat")
    level = max(1, int(d.get("level") or 1))
    pending = max(0, int(d.get("pending_stat_points") or 0))
    alloc_preview = compute_allocation_preview(
        base_stats,
        eff_stats,
        level,
        pending,
        role_tier="player",
        is_non_combat=is_non_combat,
    )
    apex_eligible_stats = [
        s
        for s in CORE_ATTRIBUTES
        if alloc_preview.get(s, {}).get("is_apex_step") and alloc_preview.get(s, {}).get("eligible")
    ]

    if used_slots is not None and capacity is not None:
        is_over_cap = bool(int(used_slots) > int(capacity))
    elif "used_inventory_slots" in d and "inventory_capacity" in d:
        is_over_cap = bool(int(d.get("used_inventory_slots") or 0) > int(d.get("inventory_capacity") or 0))
    else:
        is_over_cap = bool(d.get("is_over_capacity", False))

    raw_sp = d.get("skill_progress")
    skill_prog: dict[str, Any] = {}
    if isinstance(raw_sp, Mapping):
        skill_prog = dict(raw_sp)
    elif isinstance(raw_sp, str) and raw_sp.strip():
        try:
            parsed_sp = json.loads(raw_sp)
            if isinstance(parsed_sp, Mapping):
                skill_prog = dict(parsed_sp)
        except (TypeError, ValueError, json.JSONDecodeError):
            skill_prog = {}

    respec_count = max(0, int(skill_prog.get("respec_count") or 0))
    is_free = respec_count == 0
    if is_free:
        gold_cost = 0
    elif is_non_combat:
        gold_cost = min(120, 10 + level * 3)
    else:
        gold_cost = min(500, 50 + level * 15)

    eff_in_safe_hub = (
        bool(in_safe_hub)
        if in_safe_hub is not None
        else _is_respec_safe_hub(session, None)
    )
    blocked_reason: Optional[str] = None
    if isinstance(session, Mapping) and is_session_in_combat_sim(dict(session)):
        blocked_reason = "in_combat_sim"
    elif isinstance(session, Mapping) and is_session_in_desire_room(dict(session)):
        blocked_reason = "in_desire_room"
    elif isinstance(session, Mapping) and session.get("nearby_enemies"):
        blocked_reason = "in_combat"
    elif not eff_in_safe_hub:
        blocked_reason = "not_in_safe_hub"
    elif max(0, int(d.get("gold") or 0)) < gold_cost:
        blocked_reason = "insufficient_gold"

    d["core_attributes"] = {grp: list(stats) for grp, stats in ATTRIBUTE_GROUPS.items()}
    d["breakpoints"] = list(passives.get("active_breakpoints") or [])
    d["apex_stat"] = apex_stat
    d["apex_eligible_stats"] = apex_eligible_stats
    d["aptitude_title"] = resolve_aptitude_build_title(base_stats, apex_stat=apex_stat)
    d["xp_for_next_level"] = xp_needed_for_level(level)
    d["is_over_capacity"] = is_over_cap
    d["allocation_preview"] = alloc_preview
    d["respec_info"] = {
        "is_free": is_free,
        "gold_cost": gold_cost,
        "time_minutes": 60,
        "in_safe_hub": eff_in_safe_hub,
        "blocked_reason": blocked_reason,
    }
    return d


def _load_character_effective_special_modifiers(
    canonical_id: int,
    ch: dict[str, Any],
    eff_sid: Optional[int],
    sess: Optional[dict[str, Any]],
    items: Sequence[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Load equipped gear, Spirit Court bonuses, and weather/festival context to compute effective stats."""
    from mechanics.combat.attributes import compute_effective_special_modifiers

    eq_map = db.get_equipment(canonical_id, char=ch, session_id=eff_sid)
    equipped_list = [item for item in eq_map.values() if item] if isinstance(eq_map, Mapping) else None
    sc_bon: dict[str, int] = {}
    wx_mods: dict[str, Any] = {}
    fest_cha = 0
    if eff_sid:
        try:
            from mechanics.magic.spells.spirit_court_perks import get_spirit_court_stat_bonuses
            from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

            sc_bon = dict(get_spirit_court_stat_bonuses(int(eff_sid)) or {})
            if isinstance(sess, dict):
                s3_ctx = resolve_session_seasonal_mechanics_context(
                    int(eff_sid),
                    sess,
                    user_id=canonical_id,
                    equipped_items=equipped_list or (),
                    inventory_items=items or (),
                    actor_char=ch,
                )
                p_comf = s3_ctx.get("player_comfort") or {}
                wx_mods = dict(p_comf.get("check_modifiers") or {})
                fest_cha = 0
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    spec_mods = compute_effective_special_modifiers(
        ch,
        equipped_list,
        weather_check_modifiers=wx_mods,
        festival_cha_bonus=fest_cha,
        spirit_court_bonuses=sc_bon,
    )
    return spec_mods, sc_bon


def _format_character_dict(
    char: dict | None,
    *,
    session: dict | None = None,
    in_safe_hub: Optional[bool] = None,
    used_slots: Optional[int] = None,
    capacity: Optional[int] = None,
    base_stats_override: Optional[Mapping[str, int]] = None,
    effective_stats: Optional[Mapping[str, int]] = None,
) -> dict | None:
    if not char:
        return None
    d = dict(char)
    if "user_id" in d and d["user_id"] is not None:
        d["user_id_str"] = str(d["user_id"])
        try:
            d["user_id"] = int(d["user_id"])
        except (ValueError, TypeError):
            pass
    if d.get("scenario"):
        d["scenario_display_name"] = scenario_data.get_scenario_display_name(d["scenario"])

    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
    from mechanics.characters.rosters.roster_tags import (
        AGE_GROUP_YOUNG_ADULT,
        PLAYER_ADULT_AGE_GROUPS,
        PLAYER_SELECTABLE_AGE_GROUPS,
        normalize_age_group,
    )

    raw_age_src = (
        d["appearance"].get("age_group")
        if isinstance(d.get("appearance"), dict) and d["appearance"].get("age_group")
        else d.get("age_group")
    )
    norm_age_src = normalize_age_group(raw_age_src)
    eff_age_group = (
        norm_age_src
        if norm_age_src in PLAYER_SELECTABLE_AGE_GROUPS
        else AGE_GROUP_YOUNG_ADULT
    )
    sess_ctx = dict(session) if isinstance(session, dict) else {"scenario": d.get("scenario", "fantasy")}
    if not sess_ctx.get("scenario") and d.get("scenario"):
        sess_ctx["scenario"] = d["scenario"]
    age_profile = resolve_player_age_profile(sess_ctx, d)
    is_age_locked = bool(age_profile.get("age_locked_by_scenario"))
    is_adult_field_agent = bool(age_profile.get("is_adult_field_agent"))
    if is_adult_field_agent and eff_age_group not in PLAYER_ADULT_AGE_GROUPS:
        eff_age_group = str(age_profile.get("age_group") or AGE_GROUP_YOUNG_ADULT)
    d["age_locked_by_scenario"] = is_age_locked
    d["age_group"] = str(age_profile.get("age_group") or eff_age_group) if is_age_locked else eff_age_group

    if isinstance(d.get("appearance"), dict):
        from mechanics.intimacy import (
            classify_asset_size_tier,
            fuse_asset_size_and_texture,
            heal_asset_texture_for_context,
            heal_character_rear_appearance,
            normalize_asset_texture,
            normalize_stature_tier,
        )
        from mechanics.characters.persona import heal_physique_for_context
        app_copy = dict(d["appearance"])
        app_copy["age_group"] = eff_age_group
        if app_copy.get("stature"):
            app_copy["stature"] = normalize_stature_tier(str(app_copy["stature"]))
        if app_copy.get("physique"):
            norm_p = heal_physique_for_context(
                str(app_copy["physique"]),
                gender=str(d.get("gender", "")),
                stature=str(app_copy.get("stature") or "average"),
                race=str(d.get("race", "human")),
            )
            if norm_p:
                app_copy["physique"] = norm_p
        is_m = any(kw in str(d.get("gender", "")).lower() for kw in ("male", "man", "boy")) and "female" not in str(d.get("gender", "")).lower()
        eff_g = "male" if is_m else "female"
        sz_key = "penis_size" if is_m else "breast_size"
        raw_sz = str(app_copy.get(sz_key) or "")
        sz_tier = classify_asset_size_tier(raw_sz, eff_g) if raw_sz else "average"
        old_tex = str(app_copy.get("asset_texture") or "")
        healed_tex = ""
        if old_tex:
            healed_tex = heal_asset_texture_for_context(old_tex, gender=eff_g, size_tier=sz_tier)
            if healed_tex:
                app_copy["asset_texture"] = healed_tex
        if raw_sz and ((healed_tex and old_tex != healed_tex) or " & " in raw_sz):
            tex_for_fuse = healed_tex or normalize_asset_texture(raw_sz, gender=eff_g, size_tier=sz_tier)
            if tex_for_fuse:
                app_copy[sz_key] = fuse_asset_size_and_texture(raw_sz, tex_for_fuse, gender=eff_g)

        heal_character_rear_appearance(app_copy, race=str(d.get("race") or ""))
        d["appearance"] = app_copy

    from mechanics.world.calendar import extract_character_birthday

    bday_meta = extract_character_birthday(d)
    d["birthday"] = bday_meta
    d["birthday_season"] = bday_meta["birthday_season"] if bday_meta else None
    d["birthday_day"] = bday_meta["birthday_day"] if bday_meta else None
    d["birthday_origin_season_length"] = (
        bday_meta["birthday_origin_season_length"] if bday_meta else None
    )
    _populate_character_attribute_fields(
        d,
        session=sess_ctx if isinstance(session, dict) else session,
        base_stats_override=base_stats_override,
        effective_stats=effective_stats,
        used_slots=used_slots,
        capacity=capacity,
        in_safe_hub=in_safe_hub,
    )
    return d


@router.get("/api/characters/{user_id}")
async def get_user_characters(user_id: int, request: Request = None):
    """Fetches all characters for a given user (up to 6 maximum)."""
    await verify_user_access(request, user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)
    chars = await adb(db.get_user_characters, canonical_id)
    return {"characters": [_format_character_dict(c) for c in chars], "max_limit": 6}


@router.post("/api/character/switch")
async def switch_character(req: CharacterSwitchRequest, request: Request = None):
    """Switches active character for a user by character_id."""
    await verify_user_access(request, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)
    char = await adb(db.switch_character, canonical_id, req.character_id)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")
    return {"success": True, "active_character": _format_character_dict(char)}


@router.delete("/api/character/{user_id}/{character_id}")
async def delete_character_endpoint(user_id: int, character_id: int, request: Request = None):
    """Deletes a specific character by character_id and returns updated character roster."""
    await verify_user_access(request, user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)

    lock_sids = await adb(db.get_character_session_ids, character_id, canonical_id)
    async with distributed_adventure_lock(canonical_id, lock_sids):
        deleted = await adb(db.delete_character_by_id, canonical_id, character_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Character not found")
    chars = await adb(db.get_user_characters, canonical_id)
    active = await adb(db.get_character, canonical_id)
    return {
        "success": True,
        "characters": [_format_character_dict(c) for c in chars],
        "active_character": _format_character_dict(active),
    }


@router.get("/api/character/{user_id}")
async def get_character(user_id: int, session_id: Optional[int] = None, request: Request = None):
    """Fetches full character sheet, stats, HP/MP, level, and unspent stat points."""
    await verify_user_access(request, user_id)
    verified_session = None
    if session_id is not None:
        verified_session, _ = await verify_session_participant(request, int(session_id), user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)
    char = await adb(db.get_character, canonical_id, session_id=int(session_id) if session_id is not None else None)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")

    active_sid = int(session_id) if session_id is not None else None
    active_session = verified_session
    if active_sid is None:
        try:
            active_sid = await adb(db.get_active_session_id_for_user, canonical_id)
            if not active_sid and char.get("active_session_id"):
                active_sid = int(char["active_session_id"])
            if active_sid:
                active_session = await adb(db.get_session, int(active_sid))
        except Exception:
            active_sid = None
            active_session = None

    char_dict = _format_character_dict(char, session=active_session)
    phys_st = None
    try:
        if active_sid:
            phys_st = await adb(db.get_session_physical_state, active_sid)
            if isinstance(phys_st, dict):
                from mechanics.characters.physical_state import compute_clothing_summary_badge, match_actor_key, find_player_actor_key
                phys_actors = phys_st.get("actors", {}) or {}
                matched_key = find_player_actor_key(phys_actors, party=[(char_dict, [])], session_id=active_sid) or match_actor_key(char_dict.get("name", ""), phys_actors)
                p_data = phys_actors.get(matched_key) or {}
                char_dict["clothing_status"] = compute_clothing_summary_badge(p_data.get("clothing"), gender=char_dict.get("gender", "Male"))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    char_dict.setdefault("clothing_status", "Fully Clothed 👕")
    def _load_inv_and_eq():
        with db.ReadUnitOfWork():
            _cap = db.get_character_inventory_capacity(canonical_id, char_dict, active_sid)
            _items = db.get_inventory(canonical_id, char_dict, session_id=active_sid)
            _eq = db.get_equipment(canonical_id, char=char_dict, session_id=active_sid)
            return _cap, _items, _eq

    capacity, items, equipment = await adb(_load_inv_and_eq)
    used_slots = db.compute_inventory_used_slots(items)
    char_dict["is_over_capacity"] = bool(used_slots > capacity)
    equipped_list = [item for item in equipment.values() if item] if equipment else None
    from content.scenario_data import is_non_combat_scenario
    from mechanics.combat.attributes import compute_effective_special_modifiers
    from mechanics.combat.awakened_resonance import evaluate_tier_passives
    from mechanics.combat.status_effects import (
        hydrate_weapon_coating,
        is_weapon_coating_status,
        normalize_status_effect,
    )
    from mechanics.magic.spells import (
        canonicalize_art,
        canonicalize_spell_id,
        get_spell_canonical_element,
        is_resonance_scan_active,
    )
    from mechanics.magic.spells.awakened_kits import get_actor_spell

    char_scen = char_dict.get("scenario", "fantasy")
    is_non_combat = is_non_combat_scenario(char_scen)
    known_sids = list(await adb(db.get_learned_spells, canonical_id, char=char, session_id=active_sid))
    _sc_bonuses: dict = {}
    _wx_check_mods: dict = {}
    _fest_cha_bonus = 0
    _in_safe_hub: Optional[bool] = None
    if active_sid:
        try:
            def _load_char_session_modifiers() -> tuple[dict, list, dict, int, bool]:
                from mechanics.magic.spells.spirit_court_perks import (
                    get_active_spirit_court_summon_spell_ids,
                    get_spirit_court_stat_bonuses,
                )
                from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

                with db.ReadUnitOfWork():
                    sc_bon = dict(get_spirit_court_stat_bonuses(int(active_sid)) or {})
                    sc_sids = list(get_active_spirit_court_summon_spell_ids(int(active_sid)) or ())
                    wx_mods: dict = {}
                    fest_cha = 0
                    safe_hub = True
                    if isinstance(active_session, dict):
                        s3_ctx = resolve_session_seasonal_mechanics_context(
                            int(active_sid),
                            active_session,
                            user_id=canonical_id,
                            equipped_items=equipped_list or (),
                            inventory_items=items or (),
                            physical_state=phys_st if isinstance(phys_st, dict) else {},
                            actor_char=char_dict,
                        )
                        p_comf = s3_ctx.get("player_comfort") or {}
                        wx_mods = dict(p_comf.get("check_modifiers") or {})
                        fest_cha = 0
                        safe_hub = _resolve_session_respec_safe_hub(active_session, int(active_sid))
                    return sc_bon, sc_sids, wx_mods, fest_cha, safe_hub

            _sc_bonuses, _sc_sids, _wx_check_mods, _fest_cha_bonus, _in_safe_hub = await adb(_load_char_session_modifiers)
            if _sc_bonuses:
                char_dict["spirit_court_stat_bonuses"] = _sc_bonuses
            for _sc_sid in _sc_sids:
                if _sc_sid not in known_sids:
                    known_sids.append(_sc_sid)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    special_modifiers = compute_effective_special_modifiers(
        char_dict,
        equipped_list,
        weather_check_modifiers=_wx_check_mods,
        festival_cha_bonus=_fest_cha_bonus,
        spirit_court_bonuses=_sc_bonuses,
    )
    combat_attrs = await adb(cd.calculate_combat_attributes, char_dict, equipped_list, session_id=active_sid)
    char_dict["special_modifiers"] = special_modifiers
    _populate_character_attribute_fields(
        char_dict,
        session=active_session,
        base_stats_override=special_modifiers.get("base"),
        effective_stats=special_modifiers.get("effective"),
        used_slots=used_slots,
        capacity=capacity,
        in_safe_hub=_in_safe_hub,
    )
    if isinstance(combat_attrs, dict):
        combat_attrs["special_modifiers"] = special_modifiers
        combat_attrs["breakpoints"] = list(char_dict.get("breakpoints") or [])
        combat_attrs["apex_stat"] = char_dict.get("apex_stat")
        combat_attrs["aptitude_title"] = char_dict.get("aptitude_title")
    skill_prog = db.get_skill_progress(char_dict)
    raw_pinned = skill_prog.get("pinned_spells") if isinstance(skill_prog.get("pinned_spells"), list) else []
    pinned_spells: list[str] = []
    pinned_seen: set[str] = set()
    for p_sid in raw_pinned:
        c_p = canonicalize_spell_id(str(p_sid or "").strip())
        if c_p and c_p not in pinned_seen:
            pinned_seen.add(c_p)
            pinned_spells.append(c_p)

    inscribed_map = skill_prog.get("inscribed_spell_runes") if isinstance(skill_prog.get("inscribed_spell_runes"), dict) else {}
    known_spells = []
    for sid in known_sids:
        sp = get_actor_spell(sid, skill_prog)
        if not sp:
            continue
        sp_copy = dict(sp)
        canon_sid = canonicalize_spell_id(str(sp_copy.get("id") or sid))
        raw_sid = str(sid or "").strip()
        resolved_runes: list[str] | None = None
        for rk in (canon_sid, raw_sid):
            if rk and rk in inscribed_map and isinstance(inscribed_map.get(rk), (list, tuple, set)):
                resolved_runes = [str(r).strip().lower() for r in inscribed_map[rk] if str(r or "").strip()]
                break
        if resolved_runes is None:
            raw_r = sp_copy.get("runes") if isinstance(sp_copy.get("runes"), (list, tuple, set)) else (sp_copy.get("affixes") or ())
            resolved_runes = list(dict.fromkeys(str(r).strip().lower() for r in raw_r if str(r or "").strip()))
        sp_copy["runes"] = resolved_runes
        sp_copy["affixes"] = list(resolved_runes)
        sp_copy["art"] = canonicalize_art(sp_copy.get("art") or sp_copy.get("school"))
        sp_copy["element"] = get_spell_canonical_element(sp_copy)
        sp_copy["is_pinned"] = canon_sid in pinned_seen
        known_spells.append(sp_copy)

    macc_pct = int(round(float((combat_attrs or {}).get("macc", 66) or 66)))
    spell_crit_pct = round(float((combat_attrs or {}).get("spell_crit_chance", 0) or 0), 1)
    raw_char_statuses = char_dict.get("status_effects")
    if isinstance(raw_char_statuses, str):
        stripped_statuses = raw_char_statuses.strip()
        if stripped_statuses:
            try:
                loaded_statuses = json.loads(stripped_statuses)
                if isinstance(loaded_statuses, list):
                    parsed_char_statuses = list(loaded_statuses)
                elif isinstance(loaded_statuses, dict):
                    parsed_char_statuses = (
                        [loaded_statuses]
                        if "name" in loaded_statuses
                        else list(loaded_statuses.values())
                    )
                else:
                    parsed_char_statuses = [stripped_statuses]
            except (TypeError, ValueError):
                parsed_char_statuses = [stripped_statuses]
        else:
            parsed_char_statuses = []
    elif isinstance(raw_char_statuses, dict):
        parsed_char_statuses = (
            [raw_char_statuses]
            if "name" in raw_char_statuses
            else list(raw_char_statuses.values())
        )
    elif isinstance(raw_char_statuses, (list, tuple, set)):
        parsed_char_statuses = list(raw_char_statuses)
    else:
        parsed_char_statuses = []

    is_anom_char = bool(
        scenario_data.is_anomalous_incursions_scenario(char_scen)
        or (char_dict.get("attribute") and char_dict.get("combat_archetype"))
    )
    active_keystones: list[dict[str, str]] = []
    medium_loop_state: dict[str, Any] | None = None
    can_reattune_legacy_aether = False
    if is_anom_char:
        tp = evaluate_tier_passives(char_dict, int(char_dict.get("tier") or char_dict.get("level") or 1))
        active_keystones = [
            {"id": str(pid), "name": str(pname)}
            for pid, pname in zip(tp.get("active_passive_ids") or (), tp.get("active_passive_names") or ())
        ]
        eff_med = str(char_dict.get("ability_medium") or "direct_manifestation").strip().lower()
        res_focus = int(
            skill_prog.get("resonance_focus")
            or ((active_session or {}).get("_resonance_focus") or {}).get(str(canonical_id), 0)
            or 0
        ) if isinstance(active_session, dict) else int(skill_prog.get("resonance_focus") or 0)
        construct_info = None
        if isinstance(active_session, dict):
            for c_npc in list(active_session.get("current_npcs") or ()) + list(active_session.get("party_npcs") or ()):
                if isinstance(c_npc, dict) and c_npc.get("is_summon") and int(c_npc.get("hp", 0) or 0) > 0:
                    construct_info = {
                        "name": str(c_npc.get("name") or "Construct"),
                        "hp": int(c_npc.get("hp", 0) or 0),
                        "max_hp": max(1, int(c_npc.get("max_hp", 1) or 1)),
                    }
                    break
        imbue_turns = 0
        somatic_overdrive_turns = 0
        saw_minute_coating = False
        for st_entry in parsed_char_statuses:
            norm_st = normalize_status_effect(st_entry)
            st_name_low = str(norm_st.get("name") or "").strip().lower()
            st_dur_type = str(norm_st.get("duration_type") or "turns").strip().lower()
            st_rem = int(norm_st.get("remaining_duration") or 0)
            is_coat = bool(
                is_weapon_coating_status(st_entry)
                or "imbue" in st_name_low
                or "coating" in st_name_low
            )
            if is_coat:
                if st_dur_type == "minutes":
                    saw_minute_coating = True
                elif st_rem > 0:
                    imbue_turns = max(imbue_turns, st_rem)
            if "somatic overdrive" in st_name_low and st_dur_type != "minutes" and st_rem > 0:
                somatic_overdrive_turns = max(somatic_overdrive_turns, st_rem)
        if imbue_turns <= 0 and not saw_minute_coating:
            coating_payload = hydrate_weapon_coating(
                {"status_effects": parsed_char_statuses, "weapon_coating": char_dict.get("weapon_coating")}
            )
            if isinstance(coating_payload, dict) and coating_payload.get("expires_at_minute") is None:
                imbue_turns = max(0, int(coating_payload.get("rounds") or 0))
        if imbue_turns <= 0:
            imbue_turns = max(0, int(skill_prog.get("ordnance_imbue_turns") or 0))
        if somatic_overdrive_turns <= 0:
            somatic_overdrive_turns = max(
                0,
                int(skill_prog.get("somatic_overdrive_turns") or skill_prog.get("somatic_buff_turns") or 0),
            )
        medium_loop_state = {
            "ability_medium": eff_med,
            "resonance_focus": max(0, min(3, res_focus)),
            "imbue_turns": imbue_turns,
            "somatic_overdrive_turns": somatic_overdrive_turns,
            "construct": construct_info,
            "resonance_scan_active": bool(is_resonance_scan_active(active_session, char_dict)) if isinstance(active_session, dict) else False,
        }
        can_reattune_legacy_aether = bool(
            str(char_dict.get("attribute") or "").strip().lower() == "aether"
            and not bool(skill_prog.get("legacy_aether_reattuned"))
        )

    from mechanics.items.consumables.effects import project_active_consumable_buffs

    proj_day = int((active_session or {}).get("current_day") or 1) if isinstance(active_session, dict) else 1
    proj_min = int((active_session or {}).get("current_minute") or 0) if isinstance(active_session, dict) else 0
    active_consumable_buffs = project_active_consumable_buffs(
        parsed_char_statuses,
        current_day=proj_day,
        current_minute=proj_min,
    )

    return {
        "character": char_dict,
        "combat_attributes": combat_attrs,
        "special_modifiers": special_modifiers,
        "macc_pct": macc_pct,
        "spell_crit_pct": spell_crit_pct,
        "is_non_combat": is_non_combat,
        "learned_spells": known_spells,
        "pinned_spells": pinned_spells,
        "active_consumable_buffs": active_consumable_buffs,
        "active_keystones": active_keystones,
        "medium_loop_state": medium_loop_state,
        "can_reattune_legacy_aether": can_reattune_legacy_aether,
        "inventory_capacity": capacity,
        "used_inventory_slots": used_slots,
        "equipment": equipment,
        "stat_names": cd.STAT_NAMES,
        "stat_effects": cd.STAT_EFFECTS
    }


@router.post("/api/character/{user_id}/spells/pin")
async def pin_character_spells(user_id: int, req: PinSpellsRequest, request: Request = None):
    """Updates the character's pinned spell IDs (canonicalized and deduplicated) in skill_progress."""
    await verify_user_access(request, user_id)
    if req.session_id is not None:
        await verify_session_participant(request, int(req.session_id), user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)

    def _pin_sync() -> list[str]:
        with db.UnitOfWork():
            char = (
                db.get_character_by_id(int(req.character_id), include_overrides=False)
                if req.character_id is not None
                else db.get_character(canonical_id, session_id=req.session_id, include_overrides=False)
            )
            if not char or int(char.get("user_id") or 0) != int(canonical_id):
                raise LookupError("Character not found")
            return db.set_pinned_spells(
                canonical_id,
                list(req.pinned_spells or ()),
                char=char,
                character_id=int(char["id"]),
                session_id=req.session_id,
            )

    try:
        pinned = await adb(_pin_sync)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"success": True, "pinned_spells": pinned}


@router.post("/api/character/{user_id}/awakening/reattune")
async def reattune_legacy_aether_awakening(
    user_id: int,
    req: AwakeningReattuneRequest,
    request: Request = None,
):
    """One-time optional Awakening Re-Attunement for legacy 'aether' agents to stay aether or switch to holy/dark/psychic."""
    await verify_user_access(request, user_id)
    if req.session_id is not None:
        await verify_session_participant(request, int(req.session_id), user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, user_id)
    target_attr = str(req.attribute or "").strip().lower()
    if target_attr not in ("aether", "holy", "dark", "psychic"):
        raise HTTPException(
            status_code=400,
            detail="Legacy Awakening Re-Attunement only supports 'aether', 'holy', 'dark', or 'psychic'.",
        )

    def _reattune_sync() -> dict[str, Any]:
        from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids
        from mechanics.magic.spells.catalog import canonicalize_spell_id

        with db.UnitOfWork():
            char = (
                db.get_character_by_id(int(req.character_id), include_overrides=False)
                if req.character_id is not None
                else db.get_character(canonical_id, session_id=req.session_id, include_overrides=False)
            )
            if not char or int(char.get("user_id") or 0) != int(canonical_id):
                raise LookupError("Character not found")
            if str(char.get("attribute") or "").strip().lower() != "aether":
                raise ValueError("Only legacy 'aether' Awakened agents are eligible for Awakening Re-Attunement.")

            skill_prog = db.get_skill_progress(char)
            if bool(skill_prog.get("legacy_aether_reattuned")):
                raise ValueError("Legacy Awakening Re-Attunement has already been completed for this character.")

            arch = str(char.get("combat_archetype") or "vanguard").strip().lower()
            med = str(char.get("ability_medium") or "direct_manifestation").strip().lower()
            old_kit = list(build_awakened_kit_ids("aether", arch, med))
            new_kit = list(build_awakened_kit_ids(target_attr, arch, med))
            old_kit_set = set(old_kit)
            kit_remap = {old_kit[i]: new_kit[i] for i in range(min(len(old_kit), len(new_kit)))}

            existing_learned = list(
                db.get_learned_spells(
                    canonical_id,
                    char=char,
                    character_id=int(char["id"]),
                    session_id=req.session_id,
                )
            )
            preserved_non_kit = [
                sid
                for sid in existing_learned
                if sid not in old_kit_set and not str(sid).startswith("awk_")
            ]
            updated_learned: list[str] = []
            seen_l: set[str] = set()
            for sid in list(new_kit) + preserved_non_kit:
                c_sid = canonicalize_spell_id(sid)
                if c_sid and c_sid not in seen_l:
                    seen_l.add(c_sid)
                    updated_learned.append(c_sid)

            if isinstance(skill_prog.get("pinned_spells"), list):
                remapped_pins: list[str] = []
                seen_p: set[str] = set()
                for p_sid in skill_prog["pinned_spells"]:
                    c_p = canonicalize_spell_id(str(p_sid or "").strip())
                    mapped_p = kit_remap.get(c_p, c_p)
                    if mapped_p and mapped_p not in seen_p:
                        seen_p.add(mapped_p)
                        remapped_pins.append(mapped_p)
                skill_prog["pinned_spells"] = remapped_pins

            skill_prog["innate_spells"] = list(new_kit)
            skill_prog["legacy_aether_reattuned"] = True

            db.update_character_fields(
                canonical_id,
                session_id=req.session_id,
                character_id=int(char["id"]),
                attribute=target_attr,
                learned_spells=json.dumps(updated_learned),
                skill_progress=json.dumps(skill_prog),
            )
            db.invalidate_uow_cache()
            refreshed = db.get_character_by_id(int(char["id"])) or char
            return {
                "success": True,
                "attribute": target_attr,
                "innate_spells": new_kit,
                "learned_spells": db.get_learned_spells(
                    canonical_id,
                    char=refreshed,
                    character_id=int(char["id"]),
                    session_id=req.session_id,
                ),
                "can_reattune_legacy_aether": False,
                "character": _format_character_dict(refreshed),
            }

    try:
        return await adb(_reattune_sync)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/character/create")
async def create_character(req: CharacterCreateRequest, request: Request = None):
    """Creates a new character in SQLite database."""
    await verify_user_access(request, req.user_id)
    total_stats = req.str_val + req.per + req.end + req.cha + req.int_val + req.agi + req.luk
    if total_stats > 12:
        raise HTTPException(status_code=400, detail="Stat allocation exceeds maximum allowed points!")

    stats = {
        "STR": req.str_val,
        "PER": req.per,
        "END": req.end,
        "CHA": req.cha,
        "INT": req.int_val,
        "AGI": req.agi,
        "LUK": req.luk
    }
    chosen_class = (req.class_name or req.char_class or "Warrior").strip()
    scen_key = req.scenario or "fantasy"
    if scen_key == "custom" or req.tags:
        scen_key = scenario_data.resolve_scenario_or_custom_key(req.tags or "fantasy")

    leftover_points = max(0, 12 - total_stats)
    try:
        user_id = await adb(db.resolve_canonical_user_id, req.user_id)
        async with distributed_user_lock(user_id):
            appearance_payload = dict(req.appearance or {})
            raw_req_age = req.age_group if req.age_group is not None else appearance_payload.get("age_group")
            appearance_payload["age_group"] = _resolve_validated_player_age_group(
                raw_req_age,
                allow_default=True,
            )
            is_req_m = any(kw in str(req.gender or "Male").lower() for kw in ("male", "man", "boy")) and "female" not in str(req.gender or "Male").lower()
            if is_req_m:
                if req.penis_size:
                    appearance_payload["penis_size"] = req.penis_size
                appearance_payload.pop("breast_size", None)
            else:
                if req.breast_size:
                    appearance_payload["breast_size"] = req.breast_size
                appearance_payload.pop("penis_size", None)
            if req.asset_texture:
                appearance_payload["asset_texture"] = req.asset_texture
            if getattr(req, "rear_size", None):
                appearance_payload["rear_size"] = req.rear_size
            if getattr(req, "rear_texture", None):
                appearance_payload["rear_texture"] = req.rear_texture
            if getattr(req, "stature", None) and str(req.stature).strip().lower() not in ("auto", "__auto__"):
                appearance_payload["stature"] = str(req.stature).strip()
            if getattr(req, "physique", None) and str(req.physique).strip().lower() not in ("auto", "__auto__"):
                appearance_payload["physique"] = str(req.physique).strip()
            if getattr(req, "origin_mode", None):
                appearance_payload["origin_mode"] = str(req.origin_mode).strip().lower()
            if getattr(req, "student_grade", None):
                appearance_payload["student_grade"] = str(req.student_grade).strip()

            raw_b_season = (
                req.birthday_season
                if getattr(req, "birthday_season", None) is not None
                else appearance_payload.get("birthday_season")
            )
            raw_b_day = (
                req.birthday_day
                if getattr(req, "birthday_day", None) is not None
                else appearance_payload.get("birthday_day")
            )
            raw_b_orig_slen = (
                req.birthday_origin_season_length
                if getattr(req, "birthday_origin_season_length", None) is not None
                else appearance_payload.get("birthday_origin_season_length")
            )
            if raw_b_season is not None or raw_b_day is not None or raw_b_orig_slen is not None:
                from mechanics.world.calendar import sanitize_player_birthday

                try:
                    bday_valid = sanitize_player_birthday(
                        raw_b_season,
                        raw_b_day,
                        raw_b_orig_slen,
                        strict=True,
                    )
                except ValueError as b_exc:
                    raise HTTPException(status_code=422, detail=str(b_exc)) from b_exc
                if bday_valid:
                    appearance_payload.update(bday_valid)
                else:
                    appearance_payload.pop("birthday_season", None)
                    appearance_payload.pop("birthday_day", None)
                    appearance_payload.pop("birthday_origin_season_length", None)

            from mechanics.system.input_sanitizer import sanitize_character_name, sanitize_prompt_lore
            clean_gender = sanitize_character_name(req.gender or "Male", max_len=CUSTOM_GENDER_MAX, fallback="Male")
            clean_race = sanitize_character_name(req.race or "Human", max_len=CUSTOM_RACE_MAX, fallback="Human")
            clean_race_desc = sanitize_prompt_lore(req.race_description or "", max_len=RACE_DESC_MAX)
            clean_class_desc = sanitize_prompt_lore(req.class_description or "", max_len=CLASS_DESC_MAX)
            chosen_class = sanitize_character_name(chosen_class, max_len=60, fallback="Warrior")

            await adb(
                db.create_character,
                user_id=user_id,
                name=sanitize_character_name(req.name, max_len=HERO_NAME_MAX, fallback="Adventurer"),
                char_class=chosen_class,
                class_description=clean_class_desc,
                stats=stats,
                pending_stat_points=leftover_points,
                gender=clean_gender,
                scenario=scen_key,
                race=clean_race,
                race_description=clean_race_desc,
                appearance=appearance_payload if appearance_payload else None,
                attribute=req.attribute,
                combat_archetype=req.combat_archetype,
                ability_medium=req.ability_medium,
            )

            from mechanics.characters.rosters.origin_mode import is_child_player_profile
            is_child_create = is_child_player_profile(None, {"appearance": appearance_payload})
            req_starting_fac = str(getattr(req, "starting_faction", "") or "public_agency").strip()
            if scenario_data.is_anomalous_high_school_scenario(scen_key) and (
                getattr(req, "origin_mode", "") == "student" or req_starting_fac in ("student_freelancer", "student")
            ):
                req_starting_fac = "student_freelancer"
            if isinstance(req.starter_loadout, dict) and len(req.starter_loadout) > 0:
                clean_start_w_desc_for_build = sanitize_prompt_lore(req.starting_weapon_description or "", max_len=WEAPON_DESC_MAX)
                starter_loadout = await adb(
                    rebuild_verified_client_starter_loadout,
                    req.starter_loadout,
                    scen_key,
                    chosen_class,
                    clean_gender,
                    clean_race,
                    req_starting_fac,
                    class_description=clean_class_desc,
                    weapon_description=clean_start_w_desc_for_build,
                    is_custom_weapon=bool(req.starting_weapon or clean_start_w_desc_for_build),
                    is_child=is_child_create,
                )
            else:
                starter_loadout = await _invoke_starter_equipment_generator(
                    chosen_class,
                    scen_key,
                    stats=stats,
                    class_description=clean_class_desc,
                    gender=clean_gender,
                    race=clean_race,
                    starting_faction=req_starting_fac,
                    force_dynamic=False,
                    is_child=is_child_create,
                )
            is_non_combat = scenario_data.is_non_combat_scenario(scen_key)
            is_anomalous_create = scenario_data.is_anomalous_incursions_scenario(scen_key)
            need_override_weapon = not is_non_combat and bool(
                req.starting_weapon or not (starter_loadout.get("Main Weapon") or starter_loadout.get("Weapon"))
            )
            if need_override_weapon:
                clean_start_w = sanitize_character_name(req.starting_weapon or "", max_len=80, fallback="")
                clean_start_w_desc = sanitize_prompt_lore(req.starting_weapon_description or "", max_len=WEAPON_DESC_MAX)
                if is_anomalous_create:
                    from mechanics.items.anomalous_gear import get_anomalous_faction_weapons
                    fac_w = get_anomalous_faction_weapons(req_starting_fac)
                    default_anom_w = fac_w[0] if fac_w else "Bureau Issue Service Pistol"
                    starting_weapon = clean_start_w or default_anom_w
                else:
                    starting_weapon = clean_start_w or "Rusty Sword"
                if is_anomalous_create:
                    from mechanics.items.weapons import generate_random_equipment as _gen_anom_w
                    w_obj = await adb(_gen_anom_w, scenario=scen_key, slot="Main Weapon", tier=3, name=starting_weapon)
                    w_name_final = w_obj.get("name", starting_weapon) if isinstance(w_obj, dict) else starting_weapon
                    weapon_effect = (w_obj.get("effect") if isinstance(w_obj, dict) else None) or _build_starting_weapon_effect(
                        starting_weapon, clean_start_w_desc, scen_key
                    )
                else:
                    w_name_final = starting_weapon
                    weapon_effect = _build_starting_weapon_effect(
                        starting_weapon,
                        clean_start_w_desc,
                        scen_key,
                    )
                weapon_id = await adb(
                    db.add_item,
                    user_id,
                    w_name_final,
                    item_type="Weapon",
                    effect=weapon_effect,
                    slot_cost=1,
                    force=True,
                )
                try:
                    await adb(db.equip_item, user_id, weapon_id, "Main Weapon")
                except ValueError as w_err:
                    logger.warning("Custom starting weapon %r skipped: %s", w_name_final, w_err)
                    if weapon_id:
                        await adb(db.remove_item, user_id, weapon_id)

            await _equip_starter_loadout_dict(
                user_id,
                starter_loadout,
                skip_weapon=need_override_weapon or is_non_combat,
                scenario=scen_key,
                gender=clean_gender,
                is_child=is_child_create,
            )

            if is_anomalous_create:
                # Ensure starting consumables & 5 Innate Special Abilities are present immediately on character creation
                try:
                    s_items = await adb(cd.get_starting_items, scen_key, chosen_class, req_starting_fac)
                    for s_it in (s_items or []):
                        if isinstance(s_it, (list, tuple)) and len(s_it) >= 4:
                            await adb(db.add_item, user_id, s_it[0], item_type=s_it[1], effect=s_it[2], slot_cost=int(s_it[3] or 1), force=True)
                except Exception:
                    pass
                try:
                    from mechanics.magic.spells.kits import get_anomalous_starting_innate_abilities
                    from mechanics.magic.spells.awakened_kits import build_awakened_kit_ids
                    from mechanics.items.anomalous_gear import sync_equipped_anomalous_spells
                    ch_cur = await adb(db.get_character, user_id)
                    prog = db.get_skill_progress(ch_cur) if ch_cur else {}
                    if not prog.get("innate_spells"):
                        c_attr = (ch_cur or {}).get("attribute") or getattr(req, "attribute", None)
                        c_arch = (ch_cur or {}).get("combat_archetype") or getattr(req, "combat_archetype", None)
                        c_med = (ch_cur or {}).get("ability_medium") or getattr(req, "ability_medium", None)
                        if c_attr and c_arch and c_med:
                            innate_ids = list(build_awakened_kit_ids(c_attr, c_arch, c_med))
                        else:
                            innate_ids = await adb(
                                get_anomalous_starting_innate_abilities,
                                chosen_class,
                                scen_key,
                                req.class_description or "",
                            )
                        if innate_ids and isinstance(innate_ids, list):
                            prog["innate_spells"] = list(innate_ids)
                            await adb(db.set_skill_progress, user_id, prog)
                            cur_learned = await adb(db.get_learned_spells, user_id) or []
                            merged = list(dict.fromkeys(list(innate_ids) + list(cur_learned)))
                            await adb(db.set_learned_spells, user_id, merged)
                    await adb(sync_equipped_anomalous_spells, user_id)
                except Exception as e:
                    logger.warning(f"Failed setting anomalous innate spells for user {user_id}: {e}")

            created = await adb(db.get_character, user_id)
        return {"success": True, "character": _format_character_dict(created), "resolved_scenario": scen_key}
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating character: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/character/regenerate-gear")
async def regenerate_character_gear(req: RegenerateGearRequest, request: Request = None):
    """Regenerates and equips a fresh class-tailored starter outfit for the active character."""
    await verify_user_access(request, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)
    char = await adb(db.get_character, canonical_id)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")

    char_dict = dict(char)
    stats = {
        "STR": char_dict.get("str_", 1),
        "PER": char_dict.get("per_", 1),
        "END": char_dict.get("end_", 1),
        "CHA": char_dict.get("cha", 1),
        "INT": char_dict.get("int_", 1),
        "AGI": char_dict.get("agi", 1),
        "LUK": char_dict.get("luk", 1),
    }
    chosen_class = char_dict.get("char_class") or "Warrior"
    scen_key = char_dict.get("scenario") or "fantasy"
    class_desc = char_dict.get("class_description") or ""
    gender = char_dict.get("gender") or "Male"

    resolved_faction = (req.starting_faction or "").strip()
    if not resolved_faction and scenario_data.is_anomalous_incursions_scenario(scen_key):
        active_sid = char_dict.get("active_session_id")
        if active_sid:
            try:
                from mechanics.social.factions.factions_engine import get_anomalous_faction_state
                f_state = await adb(get_anomalous_faction_state, int(active_sid), canonical_id)
                cand_fac = str(f_state.get("faction_archetype_key") or "").strip()
                if cand_fac in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction", "freelancer"):
                    resolved_faction = cand_fac
            except Exception:
                pass
        if not resolved_faction:
            from mechanics.items.anomalous_gear import infer_anomalous_faction_from_class
            resolved_faction = infer_anomalous_faction_from_class(chosen_class) or "public_agency"

    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    is_child_regen = is_child_player_profile(None, char_dict)
    loadout = await _invoke_starter_equipment_generator(
        chosen_class,
        scen_key,
        stats=stats,
        class_description=class_desc,
        gender=gender,
        race=char_dict.get("race") or "Human",
        starting_faction=resolved_faction or "public_agency",
        force_dynamic=True,
        is_child=is_child_regen,
    )
    # Remove old equipped starter items so inventory does not fill with orphaned gear
    try:
        old_eq = await adb(db.get_equipment, canonical_id)
        for _slot_k, old_it in (old_eq or {}).items():
            if isinstance(old_it, dict) and old_it.get("id"):
                await adb(db.remove_item, canonical_id, int(old_it["id"]))
    except Exception:
        pass
    await _equip_starter_loadout_dict(
        canonical_id,
        loadout,
        skip_weapon=False,
        scenario=scen_key,
        gender=gender,
        is_child=is_child_regen,
    )

    updated_char = await adb(db.get_character, canonical_id)
    updated_equipment = await adb(db.get_equipment, canonical_id)
    return {
        "success": True,
        "character": _format_character_dict(updated_char) if updated_char else _format_character_dict(char_dict),
        "equipment": updated_equipment,
    }


@router.post("/api/character/allocate")
async def spend_stat_point(req: SpendStatPointRequest, request: Request = None):
    """Allocates 1 pending stat point into a stat (or 2 points for Tier-11 Apex with confirm_apex=True)."""
    await verify_user_access(request, req.user_id)
    if req.session_id is not None:
        await verify_session_participant(request, int(req.session_id), req.user_id)
    stat = req.stat.upper()
    if stat not in cd.STATS:
        raise HTTPException(status_code=400, detail="Invalid stat name")

    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)
    from mechanics.attributes import APEX_MIN_LEVEL, APEX_POINT_COST

    def _resolve_alloc_target() -> tuple[dict | None, Optional[int]]:
        with db.ReadUnitOfWork():
            ch = (
                db.get_character_by_id(int(req.character_id))
                if req.character_id is not None
                else db.get_character(canonical_id, session_id=req.session_id)
            )
            if not ch or int(ch.get("user_id") or 0) != int(canonical_id):
                return None, None
            eff_sid = (
                int(req.session_id)
                if req.session_id is not None
                else (int(ch["active_session_id"]) if ch.get("active_session_id") else None)
            )
            return ch, eff_sid

    target_char, eff_sid = await adb(_resolve_alloc_target)
    if not target_char:
        raise HTTPException(status_code=404, detail="Character not found")
    if req.session_id is None and eff_sid is not None:
        await verify_session_participant(request, int(eff_sid), user_id=canonical_id)

    async with distributed_adventure_lock(canonical_id, session_ids=eff_sid):
        res = await adb(
            db.spend_stat_point,
            canonical_id,
            stat,
            session_id=eff_sid,
            character_id=int(target_char["id"]),
            confirm_apex=bool(req.confirm_apex),
        )
        if res == "not_found":
            raise HTTPException(status_code=404, detail="Character not found")
        if res == "no_points":
            raise HTTPException(status_code=400, detail="No unspent stat points available")
        if res == "capped":
            raise HTTPException(status_code=400, detail=f"{stat} is already at maximum level")
        if res == "apex_confirm_required":
            raise HTTPException(
                status_code=400,
                detail="Tier-11 Apex ascension requires explicit confirmation (confirm_apex=true)",
            )
        if res == "apex_level_locked":
            raise HTTPException(
                status_code=400,
                detail=f"Tier-11 Apex ascension requires Level {APEX_MIN_LEVEL} or higher",
            )
        if res == "apex_insufficient_points":
            raise HTTPException(
                status_code=400,
                detail=f"Tier-11 Apex ascension requires {APEX_POINT_COST} unspent attribute points",
            )
        if res == "apex_already_claimed":
            raise HTTPException(
                status_code=400,
                detail="Another attribute has already claimed this character's single Tier-11 Apex capstone",
            )

        def _load_after_allocate() -> tuple[dict | None, dict | None, Optional[int], Optional[int], Optional[bool], Optional[dict]]:
            with db.ReadUnitOfWork():
                ch = db.get_character_by_id(int(target_char["id"]))
                if not ch or int(ch.get("user_id") or 0) != int(canonical_id):
                    return None, None, None, None, None, None
                sess = db.get_session(eff_sid) if eff_sid else None
                items_a = db.get_inventory(canonical_id, ch, session_id=eff_sid)
                used_a = db.compute_inventory_used_slots(items_a)
                cap_a = db.get_character_inventory_capacity(canonical_id, ch, eff_sid)
                safe_hub_a = _resolve_session_respec_safe_hub(sess, eff_sid) if sess is not None else None
                spec_a, sc_a = _load_character_effective_special_modifiers(canonical_id, ch, eff_sid, sess, items_a)
                if sc_a:
                    ch["spirit_court_stat_bonuses"] = sc_a
                ch["special_modifiers"] = spec_a
                return ch, sess, used_a, cap_a, safe_hub_a, spec_a

        char, active_sess, used_a, cap_a, safe_hub_a, spec_a = await adb(_load_after_allocate)
    if not char:
        raise HTTPException(status_code=404, detail="Character not found")
    return {
        "success": True,
        "character": _format_character_dict(
            char,
            session=active_sess,
            in_safe_hub=safe_hub_a,
            used_slots=used_a,
            capacity=cap_a,
            base_stats_override=(spec_a.get("base") if isinstance(spec_a, dict) else None),
            effective_stats=(spec_a.get("effective") if isinstance(spec_a, dict) else None),
        ),
    }


@router.post("/api/character/respec")
async def respec_character_endpoint(req: RespecAttributesRequest, request: Request = None):
    """Resets non-Apex Core Attributes at a safe hub, preserving Tier-11 Apex and advancing session time +60m."""
    await verify_user_access(request, req.user_id)
    verified_session = None
    if req.session_id is not None:
        verified_session, _ = await verify_session_participant(request, int(req.session_id), req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)

    def _resolve_target_char_and_sid() -> tuple[dict | None, Optional[int]]:
        with db.ReadUnitOfWork():
            ch = (
                db.get_character_by_id(int(req.character_id))
                if req.character_id is not None
                else db.get_character(canonical_id, session_id=req.session_id)
            )
            if not ch or int(ch.get("user_id") or 0) != int(canonical_id):
                return None, None
            eff_sid = (
                int(req.session_id)
                if req.session_id is not None
                else (
                    int(ch["active_session_id"])
                    if ch.get("active_session_id")
                    else db.get_active_session_id_for_user(canonical_id)
                )
            )
            return ch, (int(eff_sid) if eff_sid else None)

    target_char, eff_sid = await adb(_resolve_target_char_and_sid)
    if not target_char:
        raise HTTPException(status_code=404, detail="Character not found")
    if req.session_id is None and eff_sid is not None:
        verified_session, _ = await verify_session_participant(request, int(eff_sid), user_id=canonical_id)

    async with distributed_adventure_lock(canonical_id, session_ids=eff_sid):
        def _execute_respec() -> tuple[dict[str, Any], dict | None, dict | None, Optional[dict], int, int, Optional[dict]]:
            from mechanics.combat.simulation_room import is_session_in_combat_sim
            from mechanics.intimacy.desire_room import is_session_in_desire_room
            from mechanics.system.time_engine import advance_time

            with db.ReadUnitOfWork():
                sess = verified_session or (db.get_session(eff_sid) if eff_sid else None)
                if isinstance(sess, dict):
                    if is_session_in_combat_sim(sess):
                        raise ValueError("Cannot retrain attributes inside the Combat Simulation Room")
                    if is_session_in_desire_room(sess):
                        raise ValueError("Cannot retrain attributes inside the Room of Desires")
                    if sess.get("nearby_enemies"):
                        raise ValueError("Cannot retrain attributes during active combat")

                    if eff_sid and not _resolve_session_respec_safe_hub(sess, eff_sid):
                        raise ValueError(
                            "Attributes can only be retrained at a safe hub (home, clinic, shrine, dojo, counselor, or faction HQ)"
                        )

            is_nc = scenario_data.is_non_combat_scenario(str(target_char.get("scenario") or "fantasy"))
            with db.UnitOfWork():
                respec_out = db.respec_character_attributes(
                    canonical_id,
                    session_id=eff_sid,
                    character_id=int(target_char["id"]),
                    is_non_combat_scenario=is_nc,
                )
                if not respec_out.get("success"):
                    err_code = str(respec_out.get("error") or "respec_failed")
                    err_messages = {
                        "in_combat_sim": "Cannot retrain attributes inside the Combat Simulation Room",
                        "in_desire_room": "Cannot retrain attributes inside the Room of Desires",
                        "in_combat": "Cannot retrain attributes during active combat",
                        "insufficient_gold": f"Insufficient gold (requires {int(respec_out.get('gold_cost') or 0)}G)",
                        "character_not_found": "Character not found",
                    }
                    raise ValueError(err_messages.get(err_code, err_code))

                session_time_payload: Optional[dict] = None
                adv_mins = int(respec_out.get("time_advance_minutes") or 60)
                if eff_sid and adv_mins > 0:
                    advance_time(eff_sid, adv_mins, party_uids=[canonical_id])
                    c_day, c_min, c_awake = db.get_session_time(eff_sid)
                    session_time_payload = {
                        "current_day": int(c_day),
                        "current_minute": int(c_min),
                        "consecutive_days_awake": int(c_awake),
                        "formatted_time": f"{int(c_min) // 60:02d}:{int(c_min) % 60:02d}",
                    }

                updated_ch = db.get_character_by_id(int(target_char["id"])) or db.get_character(
                    canonical_id, session_id=eff_sid
                )
                updated_sess = db.get_session(eff_sid) if eff_sid else None
                items_r = db.get_inventory(canonical_id, updated_ch, session_id=eff_sid) if updated_ch else []
                used_r = db.compute_inventory_used_slots(items_r)
                cap_r = (
                    db.get_character_inventory_capacity(canonical_id, updated_ch, eff_sid)
                    if updated_ch
                    else 0
                )
                spec_r: Optional[dict] = None
                if updated_ch:
                    spec_r, sc_r = _load_character_effective_special_modifiers(
                        canonical_id, updated_ch, eff_sid, updated_sess, items_r
                    )
                    if sc_r:
                        updated_ch["spirit_court_stat_bonuses"] = sc_r
                    updated_ch["special_modifiers"] = spec_r
            return respec_out, updated_ch, updated_sess, session_time_payload, used_r, cap_r, spec_r

        try:
            respec_out, updated_ch, updated_sess, session_time_payload, used_r, cap_r, spec_r = await adb(_execute_respec)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    formatted_char = _format_character_dict(
        updated_ch,
        session=updated_sess,
        in_safe_hub=True,
        used_slots=used_r,
        capacity=cap_r,
        base_stats_override=(spec_r.get("base") if isinstance(spec_r, dict) else None),
        effective_stats=(spec_r.get("effective") if isinstance(spec_r, dict) else None),
    )
    return {
        "success": True,
        "character": formatted_char,
        "session_time": session_time_payload,
        "respec": respec_out,
    }


@router.post("/api/character/appearance")
async def update_character_appearance(req: CharacterAppearanceUpdateRequest, request: Request = None):
    """Updates appearance attributes (breast_size, penis_size, asset_texture, etc.) for the character."""
    await verify_user_access(request, req.user_id)
    canonical_id = await adb(db.resolve_canonical_user_id, req.user_id)
    char = await adb(db.get_character, canonical_id)
    if req.character_id is not None:
        target_char = await adb(db.get_character_by_id, int(req.character_id))
        if not target_char:
            raise HTTPException(status_code=404, detail="Character not found")
        if int(target_char.get("user_id") or 0) != int(canonical_id):
            raise HTTPException(status_code=403, detail="Forbidden: character belongs to another user")
    else:
        if not char:
            raise HTTPException(status_code=404, detail="Character not found")
        target_char = char

    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
    from mechanics.characters.rosters.roster_tags import (
        PLAYER_ADULT_AGE_GROUPS,
        normalize_age_group,
    )

    is_active_char = bool(char and int(target_char["id"]) == int(char["id"])) or bool(target_char.get("is_active"))
    eff_sid = target_char.get("active_session_id")
    if not eff_sid and is_active_char:
        eff_sid = await adb(db.get_active_session_id_for_user, canonical_id)
    eff_sid_int = int(eff_sid) if eff_sid else None

    async with distributed_adventure_lock(canonical_id, session_ids=eff_sid_int):
        active_session = await adb(db.get_session, eff_sid_int) if eff_sid_int else None
        sess_ctx = dict(active_session) if isinstance(active_session, dict) else {"scenario": target_char.get("scenario", "fantasy")}
        if not sess_ctx.get("scenario") and target_char.get("scenario"):
            sess_ctx["scenario"] = target_char["scenario"]
        age_profile = resolve_player_age_profile(sess_ctx, target_char)

        appearance_update = dict(req.appearance or {})
        raw_age = req.age_group if req.age_group is not None else appearance_update.get("age_group")
        if raw_age is not None:
            validated_age = _resolve_validated_player_age_group(raw_age, allow_default=False)
            if age_profile.get("age_locked_by_scenario"):
                cur_stored_age = normalize_age_group(
                    (target_char.get("appearance") or {}).get("age_group")
                    if isinstance(target_char.get("appearance"), dict)
                    else target_char.get("age_group")
                )
                if req.age_group is not None or (validated_age is not None and validated_age != cur_stored_age):
                    raise HTTPException(
                        status_code=400,
                        detail="Age Group is locked to Teen in the active school scenario.",
                    )
                appearance_update.pop("age_group", None)
            elif age_profile.get("is_adult_field_agent") and validated_age not in PLAYER_ADULT_AGE_GROUPS:
                raise HTTPException(
                    status_code=400,
                    detail="Age Group must be an adult tier for an Adult Field Agent session.",
                )
            elif validated_age is not None:
                appearance_update["age_group"] = validated_age
            else:
                appearance_update.pop("age_group", None)
        char_gen = target_char.get("gender", "male")
        is_char_m = any(kw in str(char_gen).lower() for kw in ("male", "man", "boy")) and "female" not in str(char_gen).lower()
        if is_char_m:
            if req.penis_size is not None:
                appearance_update["penis_size"] = req.penis_size
            appearance_update.pop("breast_size", None)
        else:
            if req.breast_size is not None:
                appearance_update["breast_size"] = req.breast_size
            appearance_update.pop("penis_size", None)
        if req.asset_texture is not None:
            appearance_update["asset_texture"] = req.asset_texture
        if getattr(req, "rear_size", None) is not None:
            appearance_update["rear_size"] = req.rear_size
        if getattr(req, "rear_texture", None) is not None:
            appearance_update["rear_texture"] = req.rear_texture
        if getattr(req, "stature", None) is not None:
            appearance_update["stature"] = str(req.stature).strip()
        if getattr(req, "physique", None) is not None:
            appearance_update["physique"] = str(req.physique).strip()

        raw_b_season = (
            req.birthday_season
            if getattr(req, "birthday_season", None) is not None
            else appearance_update.get("birthday_season")
        )
        raw_b_day = (
            req.birthday_day
            if getattr(req, "birthday_day", None) is not None
            else appearance_update.get("birthday_day")
        )
        raw_b_orig_slen = (
            req.birthday_origin_season_length
            if getattr(req, "birthday_origin_season_length", None) is not None
            else appearance_update.get("birthday_origin_season_length")
        )
        birthday_mutated = bool(
            getattr(req, "clear_birthday", False)
            or raw_b_season is not None
            or raw_b_day is not None
            or raw_b_orig_slen is not None
        )
        if getattr(req, "clear_birthday", False) or (
            raw_b_season is not None and str(raw_b_season).strip().lower() in ("", "none", "null", "clear", "unset")
        ):
            appearance_update["clear_birthday"] = True
            appearance_update.pop("birthday_season", None)
            appearance_update.pop("birthday_day", None)
            appearance_update.pop("birthday_origin_season_length", None)
        elif raw_b_season is not None or raw_b_day is not None or raw_b_orig_slen is not None:
            from mechanics.world.calendar import (
                DEFAULT_SEASON_LENGTH,
                normalize_season_length,
                sanitize_player_birthday,
            )

            if raw_b_season is None and isinstance(target_char.get("appearance"), dict):
                raw_b_season = target_char["appearance"].get("birthday_season")
            if raw_b_day is None and isinstance(target_char.get("appearance"), dict):
                raw_b_day = target_char["appearance"].get("birthday_day")
            if raw_b_orig_slen is None and isinstance(target_char.get("appearance"), dict):
                raw_b_orig_slen = target_char["appearance"].get("birthday_origin_season_length")
            eff_def_slen = normalize_season_length(
                (active_session or {}).get("season_length") or DEFAULT_SEASON_LENGTH
            )
            try:
                bday_valid = sanitize_player_birthday(
                    raw_b_season,
                    raw_b_day,
                    raw_b_orig_slen,
                    default_season_length=eff_def_slen,
                    strict=True,
                )
            except ValueError as b_exc:
                raise HTTPException(status_code=422, detail=str(b_exc)) from b_exc
            if bday_valid:
                appearance_update.update(bday_valid)
            else:
                appearance_update["clear_birthday"] = True

        target_char_id = int(target_char["id"])
        updated = await adb(db.update_character_appearance, target_char_id, appearance_update)
        if not updated:
            raise HTTPException(status_code=404, detail="Character not found or update failed")
        if eff_sid_int:
            refreshed_sess = await adb(db.get_session, eff_sid_int)
            if isinstance(refreshed_sess, dict):
                active_session = refreshed_sess

        formatted_updated = _format_character_dict(updated, session=active_session)
        response_payload: dict[str, Any] = {
            "success": True,
            "character": formatted_updated,
            "appearance": (formatted_updated or {}).get("appearance", {}),
        }
        if birthday_mutated and isinstance(active_session, dict):
            from mechanics.world.calendar import (
                normalize_season_length,
                parse_calendar_state,
                resolve_calendar_date,
            )
            from .adventure import enrich_session_for_client

            cal_st = parse_calendar_state(
                active_session.get("calendar_state")
                if isinstance(active_session.get("calendar_state"), dict)
                else active_session.get("calendar_state_json")
            )
            cal_date = resolve_calendar_date(
                max(1, int(active_session.get("current_day") or 1)),
                season_length=normalize_season_length(active_session.get("season_length")),
                calendar_state=cal_st,
            )
            awarded_map = (
                cal_st.get("player_birthday_awarded")
                if isinstance(cal_st.get("player_birthday_awarded"), dict)
                else {}
            )
            curr_yr = int(cal_date.get("year") or 1)
            response_payload["birthday_perks_claimed_this_year"] = bool(
                any(awarded_map.get(f"{curr_yr}:{canonical_id}:{ch}") for ch in ("dm", "treat", "gift"))
            )
            enriched_sess = await adb(
                enrich_session_for_client,
                dict(active_session),
                canonical_id,
                read_only=True,
            )
            response_payload["session"] = enriched_sess
    return response_payload
