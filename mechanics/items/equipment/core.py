from __future__ import annotations
"""
Procedural equipment generation, card formatting, spellbook generation, and item enrichment.
"""
import json
import re
from typing import Dict, Any, Optional

from .tables import *
from .metadata import *
from mechanics.items.envelope import serialize_item

def generate_random_equipment(
    scenario: str = "fantasy",
    slot: str = "Main Weapon",
    tier: Optional[int] = None,
    private_agency_bonus: bool = False,
    force_anomalous: Optional[bool] = None,
    force_granted_spell: Optional[bool] = None,
    quality_tier: Optional[str] = None,
    enchantment_tier: Optional[str] = None,
    level: int = 1,
    archetype: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a Schema v2 procedural equipment item via `synthesizer.synthesize_equipment`."""
    from mechanics.items.anomalous_gear import (
        apply_anomalous_incursions_gear_rules,
        is_anomalous_scenario,
    )
    from mechanics.items.equipment.metadata import (
        canonicalize_enchantment_tier,
        canonicalize_quality_tier,
        roll_enchantment_tier,
        roll_quality_tier,
    )
    from mechanics.items.equipment.tables import LEGACY_TIER_TO_DUAL_AXIS, derive_legacy_tier
    from mechanics.items.synthesizer import synthesize_equipment, wrap_metadata_as_item

    is_anom_scen = is_anomalous_scenario(scenario)
    out_slot = "Main Weapon" if slot == "Weapon" else ("Inner Top" if slot == "Top" else slot)

    if tier in (1, 2, 3) and (not quality_tier or not enchantment_tier):
        def_q, def_e = LEGACY_TIER_TO_DUAL_AXIS.get(tier, ("standard", "none"))
        q_tier = canonicalize_quality_tier(quality_tier or def_q)
        e_tier = canonicalize_enchantment_tier(enchantment_tier or def_e)
    else:
        q_tier = canonicalize_quality_tier(quality_tier) if quality_tier else roll_quality_tier(level=level)
        e_tier = (
            canonicalize_enchantment_tier(enchantment_tier)
            if enchantment_tier
            else roll_enchantment_tier(level=level, scenario=scenario)
        )

    if is_anom_scen and force_anomalous is False:
        e_tier = "none"
    elif is_anom_scen and force_anomalous is True and e_tier == "none":
        e_tier = "mythic" if tier == 1 else ("major" if tier == 2 else "minor")

    metadata = synthesize_equipment(
        out_slot,
        scenario=scenario,
        quality_tier=q_tier,
        enchantment_tier=e_tier,
        level=level,
        archetype=archetype,
        is_nsfw=True,
        is_child=False,
    )
    if metadata is None:
        raise ValueError(f"Slot '{out_slot}' is not enabled for scenario '{scenario}'.")

    res_item = wrap_metadata_as_item(metadata, use_gear_prefix=True)
    if is_anom_scen and (force_anomalous is not None or force_granted_spell is not None or private_agency_bonus):
        saved_v2 = {
            k: metadata[k]
            for k in (
                "schema_version", "components", "stealth_profile", "thermal_profile",
                "social_profile", "utility_tags", "quality_tier", "enchantment_tier",
                "custom_name_locked",
            )
            if k in metadata
        }
        item_tier = tier if tier in (1, 2, 3) else derive_legacy_tier(q_tier, e_tier)
        res_item = apply_anomalous_incursions_gear_rules(
            res_item,
            scenario=scenario,
            slot=metadata.get("slot") or out_slot,
            tier=item_tier,
            private_agency_bonus=private_agency_bonus,
            force_anomalous=force_anomalous,
            force_granted_spell=force_granted_spell,
        )
        res_item["metadata"].update(saved_v2)
        item_type_low = str(res_item["metadata"].get("item_type") or res_item.get("item_type") or "").strip().lower()
        slot_low = str(res_item["metadata"].get("slot") or res_item.get("slot") or "").strip().lower()
        traits_map = res_item["metadata"].get("traits") if isinstance(res_item["metadata"].get("traits"), dict) else {}
        arch_low = str(res_item["metadata"].get("archetype") or res_item.get("archetype") or "").strip().lower()
        is_bag_item = (
            str(traits_map.get("family") or "").strip().lower() == "bag"
            or arch_low in NON_COMBAT_SHIELD_ARCHETYPES
        )
        if (
            is_bag_item
            or item_type_low in ("clothing", "accessory", "bra", "underwear", "lingerie")
            or slot_low in ("outer top", "inner top", "top", "bottom", "bra", "underwear", "lingerie")
            or slot_low.startswith("accessory")
        ):
            res_item["metadata"]["base_dt"] = 0
            res_item["metadata"]["dt"] = 0
            if "dt_contribution" in res_item["metadata"]:
                res_item["metadata"]["dt_contribution"] = 0
            res_item["metadata"]["type_dt"] = {}
            if is_bag_item:
                res_item["metadata"]["block_chance"] = 0
        res_item["effect"] = build_equipment_effect_str(res_item["metadata"])
    return res_item


def format_equipment_card(metadata: Dict[str, Any]) -> str:
    """Generates an aesthetic, formatted text card for /inventory inspect."""
    tier = metadata.get("tier", 3)
    tier_emoji = TIER_EMOJIS.get(tier, "⚪")
    tier_name = metadata.get("tier_name", TIER_NAMES.get(tier, "Standard"))
    name = metadata.get("name", "Equipment")
    slot = metadata.get("slot", "Item")
    archetype = metadata.get("archetype", "gear").replace("_", " ").title()

    lines = [f"{tier_emoji} **{name}** ({tier_name})", f"**Slot:** {slot} • **Archetype:** {archetype}"]

    if "handedness" in metadata:
        mass = metadata.get("mass", "medium").title()
        hand = metadata.get("handedness", "1H")
        lines.append(f"**Mass:** {mass} • **Handedness:** {hand}")

    if "projectile_type" in metadata:
        lines.append(f"**Ammo/Projectile:** {metadata['projectile_type'].replace('_', ' ').title()}")

    if "attack_types" in metadata:
        profiles = metadata.get("attack_profiles", {})
        if profiles and len(profiles) > 1:
            prof_parts = [
                f"{atype.title()}: {p['multiplier']}x ({p['damage_type'].title()})"
                for atype, p in profiles.items()
            ]
            lines.append(f"**Attack Modes:** {' • '.join(prof_parts)}")
        else:
            mult = metadata.get("multiplier", 1.0)
            atk_types = ", ".join(t.title() for t in metadata["attack_types"])
            lines.append(f"**Attack Modes:** {mult}x ({atk_types})")

    if "protection_types" in metadata:
        prot_types = ", ".join(t.title() for t in metadata["protection_types"])
        arm_type = metadata.get("armor_type", "light").title()
        base_dt = metadata.get("base_dt", 0)
        lines.append(f"**Armor Class:** {arm_type} (Base DT: {base_dt}) • **Protects:** {prot_types}")

    if "block_chance" in metadata and metadata.get("block_chance", 0) > 0:
        lines.append(f"**Block Chance:** {metadata['block_chance']}%")

    stats = metadata.get("stat_modifiers", {})
    stat_parts = []
    
    # Core Vitals & Combat Multiplier Stats
    if "atk_pct" in stats:
        stat_parts.append(f"⚔️ ATK +{int(round(stats['atk_pct']*100))}%")
    elif "atk" in stats:
        pct = f" (+{int(stats['atk_pct']*100)}%)" if "atk_pct" in stats else ""
        sign = "+" if stats["atk"] >= 0 else ""
        stat_parts.append(f"⚔️ ATK {sign}{stats['atk']}{pct}")
    if "matk_pct" in stats:
        stat_parts.append(f"🔮 MATK +{int(round(stats['matk_pct']*100))}%")
    elif "matk" in stats:
        pct = f" (+{int(stats['matk_pct']*100)}%)" if "matk_pct" in stats else ""
        sign = "+" if stats["matk"] >= 0 else ""
        stat_parts.append(f"🔮 MATK {sign}{stats['matk']}{pct}")
    if "def" in stats:
        pct = f" (+{int(stats['def_pct']*100)}%)" if "def_pct" in stats else ""
        sign = "+" if stats["def"] >= 0 else ""
        stat_parts.append(f"🛡️ DEF {sign}{stats['def']}{pct}")
    if "mdef" in stats:
        pct = f" (+{int(stats['mdef_pct']*100)}%)" if "mdef_pct" in stats else ""
        sign = "+" if stats["mdef"] >= 0 else ""
        stat_parts.append(f"✨ MDEF {sign}{stats['mdef']}{pct}")
    if "acc" in stats:
        sign = "+" if stats["acc"] >= 0 else ""
        stat_parts.append(f"🎯 ACC {sign}{stats['acc']}%")
    if "macc" in stats:
        sign = "+" if stats["macc"] >= 0 else ""
        stat_parts.append(f"💫 MACC {sign}{stats['macc']}%")
    if "eva" in stats:
        sign = "+" if stats["eva"] >= 0 else ""
        stat_parts.append(f"💨 EVA {sign}{stats['eva']}%")
    if "crit" in stats:
        sign = "+" if stats["crit"] >= 0 else ""
        stat_parts.append(f"🌟 CRIT {sign}{stats['crit']}%")

    # Elemental Flat Attack Bonuses
    elem_icons = {
        "fire": "🔥", "shock": "⚡", "ice": "❄️", "poison": "🧪",
        "holy": "✨", "dark": "🌑", "earth": "🪨", "water": "🌊",
        "wind": "🌪️", "energy": "⚡"
    }
    for elem, icon in elem_icons.items():
        atk_key = f"{elem}_atk"
        atk_val = float(stats.get(atk_key) or 0)
        if atk_val > 0:
            stat_parts.append(f"{icon} {elem.title()} ATK +{int(atk_val) if atk_val.is_integer() else atk_val}")

    # Elemental Conversion
    for elem in ("fire", "shock", "ice", "poison", "holy", "dark", "earth", "water", "wind", "energy"):
        conv_key = f"{elem}_convert"
        if conv_key in stats:
            stat_parts.append(f"✨ {elem.title()} Conversion +{int(round(stats[conv_key]*100))}%")

    # DT & Armor Affixes
    if "dt_bonus" in stats:
        stat_parts.append(f"🛡️ Hardened Plating +{stats['dt_bonus']} DT")
    elif metadata.get("base_dt", 0) > 0 and metadata.get("item_type") in ("Shield", "Accessory"):
        stat_parts.append(f"🛡️ DT +{metadata['base_dt']}")
    if "magic_dt" in stats:
        stat_parts.append(f"🔮 Arcane Warding +{stats['magic_dt']} Magic DT")

    # Ballistic / Projectile Armor Affixes
    if "ballistic_weave" in stats:
        stat_parts.append(f"🛡️ Ballistic Weave +{stats['ballistic_weave']} DT")
    if "ceramic_insert" in stats:
        stat_parts.append(f"🪨 Ceramic Plating +{stats['ceramic_insert']} DT")
    if "anti_puncture" in stats:
        stat_parts.append(f"🗡️ Anti-Puncture +{stats['anti_puncture']} DT")
    if "ablative_coating" in stats:
        stat_parts.append(f"✨ Ablative Coating +{stats['ablative_coating']} DT")

    # Resistances (Damage Resistance DR%)
    if "physical_res" in stats:
        stat_parts.append(f"🪨 Kinetic Dampening +{stats['physical_res']}% Physical DR")
    if "energy_res" in stats:
        stat_parts.append(f"⚡ Energy Dissipation +{stats['energy_res']}% Energy DR")
    if "fire_res" in stats:
        stat_parts.append(f"🔥 Fire Res +{stats['fire_res']}%")
    if "shock_res" in stats:
        stat_parts.append(f"⚡ Shock Res +{stats['shock_res']}%")
    if "ice_res" in stats:
        stat_parts.append(f"❄️ Ice Res +{stats['ice_res']}%")
    if "poison_res" in stats:
        stat_parts.append(f"🧪 Poison Res +{stats['poison_res']}%")
    if "holy_res" in stats:
        stat_parts.append(f"✨ Holy Res +{stats['holy_res']}%")
    if "dark_res" in stats:
        stat_parts.append(f"🌑 Dark Res +{stats['dark_res']}%")
    if "earth_res" in stats:
        stat_parts.append(f"🪨 Earth Res +{stats['earth_res']}%")
    if "water_res" in stats:
        stat_parts.append(f"🌊 Water Res +{stats['water_res']}%")
    if "wind_res" in stats:
        stat_parts.append(f"🌪️ Wind Res +{stats['wind_res']}%")
    if "omni_res" in stats:
        stat_parts.append(f"🌈 Omni-Res +{stats['omni_res']}%")

    # Vitals & Regeneration
    if "max_hp" in stats:
        stat_parts.append(f"❤️ Max HP +{stats['max_hp']}")
    if "max_mp" in stats:
        stat_parts.append(f"💙 Max MP +{stats['max_mp']}")
    if "hp_regen" in stats:
        stat_parts.append(f"💚 HP Regen +{stats['hp_regen']}/rnd")
    if "mp_regen" in stats:
        stat_parts.append(f"💙 MP Regen +{stats['mp_regen']}/rnd")

    if metadata.get("is_cosmetic") or not stats:
        lines.append("🎨 **Type:** Cosmetic & Narrative Flair *(No combat stats in slice-of-life / non-combat scenarios)*")
    elif stat_parts:
        lines.append("**Stats:** " + " | ".join(stat_parts))

    if metadata.get("handedness") == "2H":
        lines.append("⚠️ *Two-Handed: Cannot be used with a shield.*")
    elif metadata.get("handedness") == "Versatile":
        lines.append("🔄 *Versatile: +15% Damage Multiplier & +4% Crit when two-handed (no shield).*")
    granted_sp = metadata.get("granted_spell")
    if isinstance(granted_sp, dict) and granted_sp.get("name"):
        lines.append(f"✨ **Grants Ability (While Equipped):** {granted_sp['name']} ({granted_sp.get('mp_cost', 10)} MP)")

    return "\n".join(lines)


def generate_spellbook_item(spell_id: Optional[str] = None, scenario: str = "fantasy", tier: int = 3) -> dict:
    """Generates a consumable spellbook / grimoire item that teaches a specific or procedurally generated spell."""
    from content import scenario_data
    if scenario_data.is_anomalous_incursions_scenario(scenario):
        from mechanics.items.consumables.generators import generate_procedural_potion
        return generate_procedural_potion(tier=tier, genre="anomalous_incursions")
    from mechanics.magic.spells import get_spell, register_spell
    if not spell_id:
        from mechanics.magic.spells import generate_procedural_spellbook_item
        item = generate_procedural_spellbook_item(scenario=scenario, tier=tier)
        # Register spell in active registry
        if "spell_data" in item.get("metadata", {}):
            register_spell(item["metadata"]["spell_data"])
        return item

    spell = get_spell(spell_id)
    if not spell:
        spell = {
            "id": spell_id, "name": "Ancient Spell", "tier": tier,
            "discipline": "attack", "damage_type": "magical"
        }

    tier = spell.get("tier", tier)
    tier_prefix = "Grimoire" if tier == 1 else ("Tome" if tier == 2 else "Spellbook")
    name = f"{tier_prefix}: {spell['name']}"
    slot_cost = 1

    metadata = {
        "item_type": "Spellbook",
        "spell_id": spell_id,
        "spell_name": spell["name"],
        "discipline": spell.get("discipline", "attack"),
        "school": spell.get("school", "Evocation"),
        "tier": tier,
        "damage_type": spell.get("damage_type", "magical"),
        "is_spellbook": True,
        "tags": spell.get("tags", [spell.get("school", "Evocation"), f"Tier {tier}"])
    }

    effect_str = f"[SPELLBOOK_JSON]{json.dumps(metadata)}"
    return {
        "name": name,
        "item_type": "Spellbook",
        "slot": None,
        "effect": effect_str,
        "metadata": metadata,
        "slot_cost": slot_cost
    }


def enrich_equipment_item(item: dict, scenario: str = "fantasy") -> dict:
    """
    Enriches a merchant or plain equipment item dict with serialized [ITEM_JSON] metadata,
    appropriate archetype stats, multipliers, type DT, tags, and affixes if missing.
    Returns the enriched item dict.
    """
    if not item or not isinstance(item, dict):
        return item

    # If it already has [ITEM_JSON], [GEAR_JSON], or [SPELLBOOK_JSON], ensure metadata is set and return
    effect_raw = str(item.get("effect") or "")
    if effect_raw.startswith("[ITEM_JSON]") or effect_raw.startswith("[GEAR_JSON]") or effect_raw.startswith("[SPELLBOOK_JSON]"):
        if "metadata" not in item:
            item["metadata"] = parse_equipment_metadata(item)
        return item

    from mechanics.items import parse_item_tier

    # 1. Determine tier
    tier = item.get("tier")
    if not tier or tier not in (1, 2, 3):
        tier = parse_item_tier(item)
    item["tier"] = tier

    # 2. Determine slot and item_type
    slot = item.get("slot")
    item_type = item.get("item_type", "Item")
    name = str(item.get("name", "")).strip()
    name_lower = name.lower()
    desc_lower = str(item.get("description", "")).lower()

    if not slot:
        itype_low = item_type.lower()
        outer_re = re.compile(
            r"\b(?:jacket|blazer|coat|trenchcoat|overcoat|greatcoat|labcoat|"
            r"peacoat|surcoat|duster|hoodie|cardigan|cloak|cape|mantle|shawl|"
            r"vest|waistcoat|tailcoat|anorak|parka|raincoat|poncho|haori|"
            r"outerwear|letterman|windbreaker)\b",
            re.IGNORECASE,
        )
        face_re = re.compile(
            r"\b(?:ar_glasses|tech_visor|gas_mask|sunglasses|eyeglasses|mask|"
            r"visor|glasses|goggles|monocle|respirator|eyewear|spectacles|lorgnette)\b",
            re.IGNORECASE,
        )
        head_helmet_re = re.compile(
            r"\b(?:greathelm|armet|sallet|bascinet|helmet|helm|coif|kabuto|"
            r"casque|cap|hat|hood|circlet|iron\s+visor|sealed\s+visor)\b",
            re.IGNORECASE,
        )
        item_meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        item_arch = str(item.get("archetype") or item_meta.get("archetype") or "").strip().lower()
        is_enclosed_helm = bool(item.get("enclosed") or item_meta.get("enclosed")) or item_arch in ("full_greathelm", "open_helm")
        is_head_helmet = is_enclosed_helm or bool(head_helmet_re.search(name_lower))
        is_facewear_name = (not is_head_helmet) and bool(face_re.search(name_lower))
        if itype_low in ("weapon", "main weapon"):
            slot = "Main Weapon"
        elif itype_low in ("off-hand weapon", "offhand weapon"):
            slot = "Off-Hand Weapon"
        elif itype_low in ("shield",):
            slot = "Shield"
        elif itype_low in ("armor", "cuirass", "plate", "body_armor"):
            slot = "Armor"
        elif itype_low in ("face", "facewear", "eyewear", "mask"):
            slot = "Face"
        elif itype_low in ("head", "headwear", "helmet"):
            slot = "Face" if is_facewear_name else "Head"
        elif itype_low in ("gloves", "handwear", "gauntlets"):
            slot = "Gloves"
        elif itype_low in ("shoes", "footwear", "boots"):
            slot = "Shoes"
        elif itype_low in ("outer top", "outerwear"):
            slot = "Outer Top"
        elif itype_low in ("inner top", "top"):
            slot = "Outer Top" if (outer_re.search(name_lower) or outer_re.search(desc_lower)) else "Inner Top"
        elif itype_low in ("bottom",):
            slot = "Bottom"
        elif itype_low in ("bra",):
            slot = "Bra"
        elif itype_low in ("underwear",):
            slot = "Underwear"
        elif itype_low in ("clothing",):
            if any(w in name_lower or w in desc_lower for w in ["pants", "trouser", "skirt", "short", "jeans", "slack"]):
                slot = "Bottom"
            elif outer_re.search(name_lower) or outer_re.search(desc_lower):
                slot = "Outer Top"
            else:
                slot = "Inner Top"
        elif itype_low in ("accessory", "ring", "amulet", "necklace", "talisman", "trinket"):
            slot = "Accessory 1"
        else:
            # Heuristics based on name keywords (check helmet/cap exclusions before facewear)
            if any(w in name_lower for w in ["shield", "buckler", "aegis", "bulwark"]):
                slot = "Shield"
                item_type = "Shield"
            elif is_head_helmet:
                slot = "Head"
                item_type = "Headwear"
            elif is_facewear_name:
                slot = "Face"
                item_type = "Facewear"
            elif any(w in name_lower for w in ["glove", "gauntlet", "mitt", "wraps"]):
                slot = "Gloves"
                item_type = "Gloves"
            elif any(w in name_lower for w in ["boot", "shoe", "greaves", "sneaker", "sandal"]):
                slot = "Shoes"
                item_type = "Shoes"
            elif any(w in name_lower for w in ["pants", "trouser", "skirt", "shorts", "jeans"]):
                slot = "Bottom"
                item_type = "Clothing"
            elif outer_re.search(name_lower):
                slot = "Outer Top"
                item_type = "Clothing"
            elif any(w in name_lower for w in ["shirt", "blouse", "robe", "tunic", "sweater", "dress", "jumpsuit", "undershirt"]):
                slot = "Inner Top"
                item_type = "Clothing"
            elif any(w in name_lower for w in ["plate", "cuirass", "mail", "kevlar", "hauberk", "power armor", "combat armor"]):
                slot = "Armor"
                item_type = "Armor"
            elif any(w in name_lower for w in ["ring", "amulet", "pendant", "necklace", "charm", "talisman", "bracelet", "earring"]):
                slot = "Accessory 1"
                item_type = "Accessory"
            else:
                slot = "Main Weapon"
                item_type = "Weapon"

    item["slot"] = slot
    item["item_type"] = item_type

    # Parse metadata using parse_equipment_metadata
    metadata = parse_equipment_metadata(item)
    metadata["name"] = name
    metadata["tier"] = tier
    metadata["tier_name"] = TIER_NAMES.get(tier, "Standard")
    metadata["slot"] = slot
    metadata["item_type"] = item_type

    effect_str = serialize_item(metadata)
    item["effect"] = effect_str
    item["metadata"] = metadata
    return item
