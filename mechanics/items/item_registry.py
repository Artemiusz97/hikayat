from __future__ import annotations

from mechanics.items.weapons import (
    WEAPON_ARCHETYPES,
    NON_COMBAT_WEAPON_ARCHETYPES,
    build_custom_weapon_item,
    generate_random_equipment as _gen_weapon,
    format_equipment_card as _fmt_weapon,
)
from mechanics.items.armors import (
    ARMOR_ARCHETYPES,
    generate_random_equipment as _gen_armor,
    format_equipment_card as _fmt_armor,
)
from mechanics.characters.persona.core import is_male_gender
from mechanics.items.clothing import (
    CLOTHING_INNER_TOPS,
    CLOTHING_OUTER_TOPS,
    CLOTHING_TOPS,
    CLOTHING_BOTTOMS,
    can_equip_armor_in_scenario,
    can_equip_item_in_scenario,
    generate_random_clothing as _gen_clothing,
    format_clothing_card as _fmt_clothing,
    is_clothing_slot,
)
from mechanics.items.equipment.slots import (
    _get_weapon_handedness,
    _is_sealed_helmet_armor,
    derive_armor_coverage,
    is_enclosed_headwear,
    is_full_body_garment,
    is_undergarment_slots_enabled,
)
from mechanics.items.facewear import (
    FACEWEAR_ARCHETYPES,
    NON_COMBAT_FACEWEAR_ARCHETYPES,
    generate_random_equipment as _gen_facewear,
    format_equipment_card as _fmt_facewear,
)
from mechanics.items.undergarments import (
    BRA_ARCHETYPES,
    UNDERWEAR_ARCHETYPES,
    LINGERIE_SET_ARCHETYPES,
    generate_random_undergarment as _gen_undergarment,
    format_undergarment_card as _fmt_undergarment,
)
from mechanics.items.shields import (
    SHIELD_ARCHETYPES,
    NON_COMBAT_SHIELD_ARCHETYPES,
    generate_random_equipment as _gen_shield,
    format_equipment_card as _fmt_shield,
)
from mechanics.items.gloves import (
    GLOVE_ARCHETYPES,
    generate_random_equipment as _gen_gloves,
    format_equipment_card as _fmt_gloves,
)
from mechanics.items.shoes import (
    SHOE_ARCHETYPES,
    generate_random_equipment as _gen_shoes,
    format_equipment_card as _fmt_shoes,
)
from mechanics.items.headwear import (
    HEADWEAR_ARCHETYPES,
    NON_COMBAT_HEADWEAR_ARCHETYPES,
    generate_random_equipment as _gen_headwear,
    format_equipment_card as _fmt_headwear,
)
from mechanics.items.accessories import (
    ACCESSORY_ARCHETYPES,
    NON_COMBAT_ACCESSORY_ARCHETYPES,
    generate_random_equipment as _gen_acc,
    format_equipment_card as _fmt_acc,
)
from mechanics.items.tags import (
    get_flat_tag_list,
    is_narrative_item,
    make_narrative_metadata,
)
from mechanics.items.envelope import serialize_item
from mechanics.items.anomalous_gear import (
    is_anomalous_scenario,
    apply_anomalous_incursions_gear_rules,
    apply_anomalous_faction_starter_theme,
    infer_anomalous_faction_from_class,
)

def generate_random_equipment(
    scenario="fantasy",
    slot="Weapon",
    tier=None,
    archetype=None,
    name=None,
    private_agency_bonus: bool = False,
    force_anomalous=None,
    force_granted_spell=None,
    gender="Female",
    is_nsfw: bool = True,
    is_child: bool = False,
):
    import random as _rand

    is_anom = is_anomalous_scenario(scenario)
    slot_str = str(slot or "Weapon")
    slot_lower = slot_str.strip().lower()

    if slot_lower in ("bra", "underwear", "lingerie"):
        target_ug = "Bra" if slot_lower == "bra" else "Underwear"
        item = _gen_undergarment(
            scenario=scenario,
            slot=target_ug,
            tier=tier,
            archetype=archetype,
            gender=gender,
            is_nsfw=is_nsfw,
            is_child=is_child,
        )
        if item is None:
            return None
    elif is_clothing_slot(slot_str):
        target_cloth = slot_str if slot_str in ("Outer Top", "Inner Top", "Bottom", "Top") else "Inner Top"
        item = _gen_clothing(scenario, target_cloth, tier, archetype=archetype, gender=gender, is_nsfw=bool(is_nsfw))
    elif slot_lower in ("weapon", "main weapon", "main_weapon"):
        w_slot = "Main Weapon" if slot_lower in ("main weapon", "main_weapon") else "Weapon"
        return _gen_weapon(
            scenario,
            w_slot,
            tier,
            archetype=archetype,
            name=name,
            private_agency_bonus=private_agency_bonus,
            force_anomalous=force_anomalous,
            force_granted_spell=force_granted_spell,
        )
    elif slot_lower in ("off-hand weapon", "off_hand_weapon", "off-hand", "offhand"):
        one_hand_archs = [k for k, v in WEAPON_ARCHETYPES.items() if v.get("handedness") == "1H"]
        oh_arch = archetype if archetype in one_hand_archs else (_rand.choice(one_hand_archs) if one_hand_archs else "dagger")
        return _gen_weapon(
            scenario,
            "Off-Hand Weapon",
            tier,
            archetype=oh_arch,
            name=name,
            private_agency_bonus=private_agency_bonus,
            force_anomalous=force_anomalous,
            force_granted_spell=force_granted_spell,
        )
    elif slot_lower in ("face", "facewear", "eyewear", "mask", "goggles"):
        item = _gen_facewear(scenario=scenario, slot="Face", tier=tier, archetype=archetype)
    elif slot_lower in ("head", "headwear", "helmet"):
        item = _gen_headwear(scenario, "Head", tier, archetype=archetype)
    elif slot_lower in ("gloves", "glove", "hands", "gauntlets"):
        item = _gen_gloves(scenario, "Gloves", tier, archetype=archetype)
    elif slot_lower in ("shoes", "boots", "feet", "footwear"):
        item = _gen_shoes(scenario, "Shoes", tier, archetype=archetype)
    elif slot_lower in ("armor", "body", "chest"):
        if not can_equip_armor_in_scenario(scenario) and not is_anom:
            item = _gen_clothing(scenario, "Outer Top", tier, gender=gender, is_nsfw=bool(is_nsfw))
        else:
            non_clothes_archs = [a for a in ARMOR_ARCHETYPES if a != "clothes"]
            eff_arch = archetype if (archetype and archetype != "clothes") else _rand.choice(non_clothes_archs)
            item = _gen_armor(scenario, "Armor", tier, archetype=eff_arch)
    elif slot_lower == "shield":
        item = _gen_shield(scenario, "Shield", tier, archetype=archetype)
    elif slot_lower.startswith("accessory") or slot_lower in ("ring", "amulet", "necklace", "trinket"):
        item = _gen_acc(scenario, slot_str if slot_str.startswith("Accessory") else "Accessory 1", tier)
    else:
        return _gen_weapon(
            scenario,
            "Main Weapon",
            tier,
            archetype=archetype,
            name=name,
            private_agency_bonus=private_agency_bonus,
            force_anomalous=force_anomalous,
            force_granted_spell=force_granted_spell,
        )

    if is_anom and isinstance(item, dict):
        item = apply_anomalous_incursions_gear_rules(
            item,
            scenario=scenario,
            slot=item.get("slot") or slot_str,
            tier=item.get("metadata", {}).get("tier", tier or 3),
            private_agency_bonus=private_agency_bonus,
            force_anomalous=force_anomalous,
            force_granted_spell=force_granted_spell,
        )
    return item


def _infer_class_archetype_profile(char_class: str, class_description: str = "", scenario: str = "fantasy") -> dict:
    """Infers cohesive per-slot archetype choices across all 18 canonical equipment slots."""
    import random as _rand
    cls = (str(char_class or "") + " " + str(class_description or "")).lower()
    scen = str(scenario or "fantasy").lower()

    def _has(*kws):
        return any(k in cls for k in kws)

    def _scen(*kws):
        return any(k in scen for k in kws)

    profile: dict = {}

    # ── Non-Combat High School Scenarios ──────────────────────────────────
    if _scen("high_school", "school", "academy") and not _scen("anomalous"):
        profile["armor"] = None
        profile["shield"] = None
        profile["off_hand_weapon"] = None
        profile["head"] = None
        profile["face"] = None
        profile["gloves"] = None
        if _has("delinquent", "rebel"):
            profile["inner_top_archetype"] = "casual_shirt"
            profile["outer_top_archetype"] = _rand.choice(["jacket", "hoodie"])
            profile["bottom_archetype"] = _rand.choice(["trousers", "slacks"])
            profile["shoes"] = "light_sneakers"
        elif _has("athlete", "varsity", "runner", "sports", "gym") and not _has("esport", "e-sport", "gamer", "gaming"):
            profile["inner_top_archetype"] = _rand.choice(["tank_top", "casual_shirt"])
            profile["outer_top_archetype"] = _rand.choice(["jacket", "hoodie"])
            profile["bottom_archetype"] = _rand.choice(["shorts", "sweatpants"])
            profile["shoes"] = "light_sneakers"
        elif _has("bookworm", "honor", "student", "journalist", "organizer", "prodigy"):
            profile["inner_top_archetype"] = _rand.choice(["school_uniform_top", "blouse"])
            profile["outer_top_archetype"] = _rand.choice(["blazer", "cardigan", "waistcoat"])
            profile["bottom_archetype"] = _rand.choice(["slacks", "trousers", "skirt"])
            profile["shoes"] = "formal_shoes"
        else:
            profile["inner_top_archetype"] = _rand.choice(["school_uniform_top", "blouse", "casual_shirt"])
            profile["outer_top_archetype"] = _rand.choice(["blazer", "cardigan", "school_vest", "waistcoat"])
            profile["bottom_archetype"] = _rand.choice(["slacks", "trousers", "skirt"])
            profile["shoes"] = _rand.choice(["light_sneakers", "formal_shoes"])
        profile["accessory"] = "smartwatch"
        profile["accessory_2"] = "school_ribbon"
        return profile

    # ── Non-Combat Slice-of-Life / Civilian Scenarios ─────────────────────
    if _scen("slice_of_life"):
        profile["armor"] = None
        profile["shield"] = None
        profile["off_hand_weapon"] = None
        profile["head"] = _rand.choice(["cap", "beanie", None])
        profile["face"] = _rand.choice(["sunglasses", "reading_glasses", None])
        profile["inner_top_archetype"] = _rand.choice(["casual_shirt", "blouse", "tank_top"])
        profile["outer_top_archetype"] = _rand.choice(["jacket", "cardigan", "hoodie", None])
        profile["bottom_archetype"] = _rand.choice(["jeans", "trousers", "cargo_pants", "skirt"])
        profile["gloves"] = None
        profile["shoes"] = "light_sneakers"
        profile["accessory"] = _rand.choice(["smartwatch", "bracelet", "ring"])
        return profile

    # ── 1. Heavy Fighter / Tank / Knight / Paladin ────────────────────────────
    if _has("paladin", "knight", "crusader", "guardian", "templar", "tank", "warden",
            "sentinel", "shieldbearer", "iron", "fortress", "vanguard"):
        profile["head"] = _rand.choice(["full_greathelm", "open_helm"])
        profile["face"] = None
        profile["armor"] = _rand.choice(["plate", "chainmail"])
        profile["inner_top_archetype"] = "tunic"
        profile["outer_top_archetype"] = None
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = "heavy_gauntlets"
        profile["shoes"] = "heavy_greaves"
        profile["shield"] = _rand.choice(["tower_shield", "heater_shield"])
        profile["accessory"] = _rand.choice(["amulet", "ring"])

    # ── 2. Mage / Wizard / Sorcerer / Archmage / Spellcaster ─────────────────
    elif _has("mage", "wizard", "sorcerer", "archmage", "spellcast", "warlock",
              "witch", "enchanter", "conjurer", "elementalist", "occultist",
              "necromancer", "lich", "spellblade"):
        profile["head"] = _rand.choice(["circlet", "cloth_hood"])
        profile["face"] = _rand.choice(["monocle", None])
        profile["armor"] = None
        profile["inner_top_archetype"] = "tunic"
        profile["outer_top_archetype"] = "cloak"
        profile["bottom_archetype"] = "skirt" if "female" in cls else "trousers"
        profile["gloves"] = _rand.choice(["arcane_gloves", "precision_gloves", None])
        profile["shoes"] = _rand.choice(["stealth_boots", "sandals"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["amulet", "talisman"])

    # ── 3. Rogue / Assassin / Thief / Ninja / Spy (Dual-Wield 1H) ────────────
    elif _has("rogue", "assassin", "thief", "ninja", "shadowblade", "stalker",
              "infiltrator", "spy", "cutpurse", "pickpocket", "bandit",
              "shadow", "ghost", "phantom"):
        profile["head"] = _rand.choice(["cloth_hood", None])
        profile["face"] = _rand.choice(["cloth_mask", "masquerade_mask", None])
        profile["armor"] = "leather"
        profile["inner_top_archetype"] = "undershirt"
        profile["outer_top_archetype"] = _rand.choice(["jacket", "hoodie", "cloak"])
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = "fingerless_gloves"
        profile["shoes"] = "stealth_boots"
        profile["off_hand_weapon"] = _rand.choice(["dagger", "shortsword"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["ring", "talisman"])

    # ── 4. Ranger / Hunter / Archer / Scout ──────────────────────────────────
    elif _has("ranger", "hunter", "archer", "scout", "tracker", "marksman",
              "sniper", "bowman", "huntress", "pathfinder", "forester"):
        profile["head"] = _rand.choice(["cap", "cloth_hood"])
        profile["face"] = None
        profile["armor"] = _rand.choice(["leather", "kevlar"])
        profile["inner_top_archetype"] = "tunic"
        profile["outer_top_archetype"] = _rand.choice(["cloak", "jacket", None])
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = "leather_gloves"
        profile["shoes"] = _rand.choice(["combat_boots", "riding_boots"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["ring", "amulet"])

    # ── 5. Brawler / Monk / Warrior / Berserker ──────────────────────────────
    elif _has("brawler", "monk", "fighter", "warrior", "berserker", "gladiator",
              "pugilist", "barbarian", "martial", "unarmed", "fist", "boxer",
              "wrestler", "bruiser"):
        profile["head"] = _rand.choice(["cloth_hood", "cap", "open_helm", None])
        profile["armor"] = _rand.choice(["leather", "chainmail", None])
        profile["inner_top_archetype"] = _rand.choice(["tunic", "tank_top"])
        profile["outer_top_archetype"] = _rand.choice(["jacket", None])
        profile["bottom_archetype"] = _rand.choice(["trousers", "shorts"])
        profile["gloves"] = "cloth_wraps"
        profile["shoes"] = _rand.choice(["sandals", "combat_boots"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["bracelet", "amulet"])

    # ── 6. Cleric / Priest / Healer / Druid / Shaman ─────────────────────────
    elif _has("cleric", "priest", "healer", "druid", "shaman", "oracle",
              "prophet", "divine", "holy", "blessed", "bishop", "cardinal"):
        profile["head"] = _rand.choice(["circlet", "formal_hat", "cloth_hood"])
        profile["armor"] = _rand.choice(["chainmail", "magic_robe", None])
        profile["inner_top_archetype"] = "tunic"
        profile["outer_top_archetype"] = _rand.choice(["cloak", "shawl", None])
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = _rand.choice(["precision_gloves", "arcane_gloves"])
        profile["shoes"] = _rand.choice(["sandals", "combat_boots"])
        profile["shield"] = _rand.choice(["heater_shield", None])
        profile["accessory"] = _rand.choice(["amulet", "talisman"])

    # ── 7. Bard / Performer / Entertainer / Jester ───────────────────────────
    elif _has("bard", "performer", "entertainer", "jester", "minstrel",
              "dancer", "singer", "musician", "actor", "comedian"):
        profile["head"] = _rand.choice(["formal_hat", "cap"])
        profile["armor"] = _rand.choice(["leather", None])
        profile["inner_top_archetype"] = _rand.choice(["blouse", "tunic"])
        profile["outer_top_archetype"] = _rand.choice(["jacket", "waistcoat", "cloak"])
        profile["bottom_archetype"] = _rand.choice(["trousers", "skirt"])
        profile["gloves"] = _rand.choice(["formal_gloves", "fingerless_gloves"])
        profile["shoes"] = "formal_shoes"
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["ring", "amulet"])

    # ── 8. Merchant / Noble / Diplomat ───────────────────────────────────────
    elif _has("merchant", "trader", "noble", "aristocrat", "diplomat", "clerk",
              "banker", "baron", "lord", "lady", "chancellor", "magistrate",
              "politician", "negotiator"):
        profile["head"] = _rand.choice(["formal_hat", "top_hat", "fascinator", "bonnet", "beret"])
        profile["face"] = _rand.choice(["monocle", "reading_glasses", None])
        profile["armor"] = None
        profile["inner_top_archetype"] = _rand.choice(["blouse", "casual_shirt"])
        profile["outer_top_archetype"] = _rand.choice(["tailcoat", "waistcoat", "blazer"])
        profile["bottom_archetype"] = _rand.choice(["slacks", "trousers", "breeches", "bustle_skirt"])
        profile["gloves"] = _rand.choice(["formal_gloves", "lace_mitts"])
        profile["shoes"] = _rand.choice(["oxfords", "high_heels", "formal_shoes"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["pocket_watch", "monocle", "cravat_pin", "choker", "ring"])

    # ── 9. Sci-Fi / Tech / Cyborg / Netrunner ────────────────────────────────
    elif _scen("cyber", "sci_fi", "scifi", "space") or _has(
            "engineer", "netrunner", "cyborg", "techie", "hacker", "pilot",
            "drone", "mechanist", "roboticist", "astro", "smuggler", "samurai"):
        profile["head"] = _rand.choice(["cap", "beanie", None])
        profile["face"] = _rand.choice(["tech_visor", "ar_glasses", "cyber_optics", "respirator_half_mask"])
        profile["armor"] = _rand.choice(["kevlar", "ceramic", "leather", None])
        profile["inner_top_archetype"] = _rand.choice(["bodysuit_top", "undershirt", "tank_top"])
        profile["outer_top_archetype"] = _rand.choice(["techwear_anorak", "holo_jacket", "jacket", "hoodie"])
        profile["bottom_archetype"] = _rand.choice(["techwear_joggers", "syn_leather_pants", "cargo_pants", "trousers"])
        profile["gloves"] = _rand.choice(["tactical_touch_gloves", "haptic_gloves", "precision_gloves", "insulated_gloves"])
        profile["shoes"] = _rand.choice(["mag_sneakers", "combat_boots", "light_sneakers"])
        if _has("samurai", "smuggler", "gunslinger"):
            profile["off_hand_weapon"] = _rand.choice(["dagger", "pistol"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["neural_jack_plug", "data_cuff", "holo_badge", "bracelet"])

    # ── 10. Alchemist / Artificer / Steampunk Inventor ───────────────────────
    elif _scen("steam", "steampunk") or _has(
            "alchemist", "artificer", "inventor", "tinkerer", "machinist",
            "clockwork", "aether", "chrono", "steam", "gunslinger"):
        profile["head"] = _rand.choice(["top_hat", "bowler_hat", "cap", None])
        profile["face"] = _rand.choice(["steampunk_goggles", "monocle"])
        profile["armor"] = _rand.choice(["leather", "kevlar", None])
        profile["inner_top_archetype"] = _rand.choice(["blouse", "casual_shirt", "corset"])
        profile["outer_top_archetype"] = _rand.choice(["waistcoat", "duster_coat", "jacket"])
        profile["bottom_archetype"] = _rand.choice(["breeches", "bustle_skirt", "trousers", "culottes"])
        profile["gloves"] = _rand.choice(["insulated_gloves", "leather_gloves", "lace_mitts"])
        profile["shoes"] = _rand.choice(["oxfords", "spats_boots", "combat_boots"])
        if _has("gunslinger", "privateer"):
            profile["off_hand_weapon"] = _rand.choice(["pistol", "revolver", "dagger"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["pocket_watch", "chatelaine", "cravat_pin", "monocle"])

    # ── 11. Post-Apocalyptic / Scavenger / Wasteland ─────────────────────────
    elif _scen("nuclear_post_apocalypse", "apocalypse", "wasteland") or _has(
            "scavenger", "raider", "mutant", "survivor", "wastelander", "drifter"):
        profile["head"] = _rand.choice(["cloth_hood", "cap", None])
        profile["face"] = _rand.choice(["gas_mask", "respirator_half_mask", "sunglasses"])
        profile["armor"] = _rand.choice(["leather", "kevlar", "lamellar"])
        profile["inner_top_archetype"] = "undershirt"
        profile["outer_top_archetype"] = _rand.choice(["duster_coat", "jacket", "hoodie"])
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = _rand.choice(["fingerless_gloves", "leather_gloves"])
        profile["shoes"] = _rand.choice(["combat_boots", "hazard_boots"])
        if _has("gunslinger", "drifter"):
            profile["off_hand_weapon"] = "dagger"
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["talisman", "bracelet"])

    # ── 12. Pirate / Swashbuckler / Sailor ───────────────────────────────────
    elif _has("pirate", "sailor", "captain", "swashbuckler", "corsair",
              "buccaneer", "privateer", "sea", "naval"):
        profile["head"] = _rand.choice(["formal_hat", "cap", "cloth_hood"])
        profile["armor"] = "leather"
        profile["inner_top_archetype"] = _rand.choice(["casual_shirt", "tunic"])
        profile["outer_top_archetype"] = _rand.choice(["jacket", "trenchcoat"])
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = _rand.choice(["fingerless_gloves", "leather_gloves"])
        profile["shoes"] = "riding_boots"
        profile["off_hand_weapon"] = _rand.choice(["dagger", "pistol", None])
        profile["shield"] = None if profile.get("off_hand_weapon") else _rand.choice(["buckler", None])
        profile["accessory"] = _rand.choice(["ring", "bracelet"])

    # ── 13. Academic / Scholar / Medical / Detective ─────────────────────────
    elif _has("scholar", "academic", "student", "researcher", "professor",
              "librarian", "scribe", "archivist", "intellectual", "doctor",
              "surgeon", "medic", "physician", "nurse", "detective",
              "investigator", "inspector", "lawyer", "attorney", "scientist"):
        profile["head"] = _rand.choice(["cap", "circlet", "formal_hat", None])
        profile["face"] = _rand.choice(["reading_glasses", "ar_glasses", "monocle", None])
        profile["armor"] = "kevlar" if _scen("anomalous") else None
        profile["inner_top_archetype"] = _rand.choice(["school_uniform_top", "blouse", "casual_shirt"])
        profile["outer_top_archetype"] = _rand.choice(["blazer", "duster_coat", "jacket", "trenchcoat"])
        profile["bottom_archetype"] = _rand.choice(["slacks", "trousers"])
        profile["gloves"] = _rand.choice(["precision_gloves", "leather_gloves", None])
        profile["shoes"] = _rand.choice(["formal_shoes", "oxfords"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["ring", "amulet", "pocket_watch", "monocle"])

    # ── 14. Culinary / Hospitality / Service / Domestic ──────────────────────
    elif _has("chef", "cook", "baker", "butcher", "brewer", "food", "culinary",
              "taco", "pizza", "ramen", "sushi", "barista", "butler", "maid",
              "waiter", "waitress", "bartender", "sommelier", "patissier"):
        profile["head"] = _rand.choice(["cap", "formal_hat", "beret", None])
        profile["armor"] = None
        profile["inner_top_archetype"] = _rand.choice(["casual_shirt", "blouse", "tunic"])
        profile["outer_top_archetype"] = _rand.choice(["waistcoat", "cardigan", None])
        profile["bottom_archetype"] = _rand.choice(["trousers", "slacks", "skirt"])
        profile["gloves"] = _rand.choice(["insulated_gloves", "formal_gloves", None])
        profile["shoes"] = _rand.choice(["combat_boots", "oxfords", "formal_shoes"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["ring", "bracelet", "pocket_watch"])

    # ── 15. Athlete / Sports / Gym ────────────────────────────────────────────
    elif _has("athlete", "coach", "sport", "gym", "runner", "swimmer",
              "cyclist", "trainer", "jock", "varsity"):
        profile["head"] = "cap"
        profile["armor"] = None
        profile["inner_top_archetype"] = _rand.choice(["tank_top", "casual_shirt"])
        profile["outer_top_archetype"] = _rand.choice(["hoodie", "jacket"])
        profile["bottom_archetype"] = _rand.choice(["shorts", "trousers"])
        profile["gloves"] = None
        profile["shoes"] = "light_sneakers"
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["bracelet", "ring"])

    # ── 16. Artisan / Crafter / Laborer / Outdoors ───────────────────────────
    elif _has("blacksmith", "smith", "miner", "carpenter", "mason", "farmer",
              "rancher", "angler", "fisherman", "lumberjack", "gardener",
              "florist", "courier", "delivery", "driver", "janitor", "custodian"):
        profile["head"] = _rand.choice(["cap", "beanie", "cloth_hood"])
        profile["armor"] = _rand.choice(["leather", None])
        profile["inner_top_archetype"] = _rand.choice(["tunic", "casual_shirt"])
        profile["outer_top_archetype"] = _rand.choice(["jacket", "waistcoat", None])
        profile["bottom_archetype"] = _rand.choice(["cargo_pants", "trousers"])
        profile["gloves"] = _rand.choice(["leather_gloves", "insulated_gloves", "fingerless_gloves"])
        profile["shoes"] = _rand.choice(["combat_boots", "hazard_boots", "light_sneakers"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["bracelet", "talisman", "ring"])

    # ── 17. Casual / Streamer / Satirical / Wacky Custom Professions ─────────
    elif _has("streamer", "influencer", "youtuber", "gamer", "otaku", "neet",
              "couch", "potato", "slacker", "tourist", "vacation", "hobby",
              "idol", "celebrity", "clown", "mime", "mascot", "salaryman"):
        profile["head"] = _rand.choice(["beanie", "cap", None])
        profile["face"] = _rand.choice(["ar_glasses", "sunglasses", None])
        profile["armor"] = None
        profile["inner_top_archetype"] = "casual_shirt"
        profile["outer_top_archetype"] = _rand.choice(["hoodie", "jacket", "cardigan"])
        profile["bottom_archetype"] = _rand.choice(["sweatpants", "shorts", "trousers"])
        profile["gloves"] = _rand.choice(["fingerless_gloves", None])
        profile["shoes"] = _rand.choice(["light_sneakers", "sandals"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["bracelet", "ring", "holo_badge"])

    # ── 18. Dark / Cursed / Undead / Horror ──────────────────────────────────
    elif _has("death", "undead", "vampire", "reaper", "cursed", "plague",
              "horror", "eldritch", "abyssal", "voidwalker", "doomgiver"):
        profile["head"] = _rand.choice(["cloth_hood", "full_greathelm"])
        if profile["head"] != "full_greathelm":
            profile["face"] = _rand.choice(["cloth_mask", "masquerade_mask", None])
        profile["armor"] = _rand.choice(["leather", "chainmail", "magic_robe"])
        profile["inner_top_archetype"] = "undershirt"
        profile["outer_top_archetype"] = _rand.choice(["cloak", "trenchcoat", "hoodie"])
        profile["bottom_archetype"] = "trousers"
        profile["gloves"] = _rand.choice(["fingerless_gloves", "cloth_wraps"])
        profile["shoes"] = _rand.choice(["stealth_boots", "combat_boots"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["talisman", "amulet"])

    # ── Fallback: balanced mid-tier to avoid wild mismatches ─────────────────
    else:
        profile["head"] = _rand.choice(["cap", "cloth_hood", "open_helm"])
        profile["armor"] = _rand.choice(["leather", "chainmail", None])
        profile["inner_top_archetype"] = _rand.choice(["tunic", "casual_shirt"])
        profile["outer_top_archetype"] = _rand.choice(["jacket", "cloak", None])
        profile["bottom_archetype"] = _rand.choice(["trousers", "jeans"])
        profile["gloves"] = _rand.choice(["leather_gloves", "fingerless_gloves", None])
        profile["shoes"] = _rand.choice(["combat_boots", "riding_boots", "light_sneakers"])
        profile["shield"] = None
        profile["accessory"] = _rand.choice(["ring", "amulet", "bracelet"])

    # Ensure procedural combat/anomalous profiles never omit both Armor and Outer Top
    if profile.get("armor") is None and not profile.get("outer_top_archetype"):
        if _scen("anomalous"):
            profile["armor"] = "kevlar"
            profile["outer_top_archetype"] = _rand.choice(["jacket", "trenchcoat"])
        else:
            profile["outer_top_archetype"] = _rand.choice(["jacket", "cloak"])

    return profile


def _is_preset_starting_weapon(weapon_name: str) -> bool:
    clean = str(weapon_name or "").strip().lower()
    if not clean:
        return False
    try:
        from content.character_data import get_all_starting_weapons, get_all_class_templates
        if clean in {str(w).strip().lower() for w in get_all_starting_weapons()}:
            return True
        for cls_spec in get_all_class_templates().values():
            if isinstance(cls_spec, dict):
                sg = cls_spec.get("starter_gear") or {}
                w_entry = sg.get("Main Weapon") or sg.get("Weapon")
                if isinstance(w_entry, (list, tuple)) and w_entry and str(w_entry[0]).strip().lower() == clean:
                    return True
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return False


def generate_starter_equipment_loadout(
    scenario: str = "fantasy",
    char_class: str = "",
    gender: str = "Male",
    race: str = "Human",
    weapon_name: str = "",
    tier: int = 3,
    archetype_profile: dict | None = None,
    starting_faction: str = "",
    is_nsfw: bool | None = None,
    allow_revealing: bool = False,
    class_description: str = "",
    weapon_description: str = "",
    weapon_archetype_override: str = "",
    is_child: bool = False,
) -> dict:
    """Generates a complete starting equipment loadout for the canonical 18-slot system."""
    import random
    loadout: dict = {}
    eff_male = is_male_gender(gender)
    undergarments_allowed = is_undergarment_slots_enabled(scenario, is_child=bool(is_child)) and (is_nsfw is not False)
    clothing_nsfw = bool(undergarments_allowed)

    if archetype_profile is None:
        archetype_profile = _infer_class_archetype_profile(char_class, class_description, scenario)

    from content.scenario_data import is_non_combat_scenario, is_school_scenario
    from content.character_data import is_tailed_race
    is_non_combat = is_non_combat_scenario(scenario)
    is_school = is_non_combat and (is_school_scenario(scenario) or any(x in str(scenario).lower() for x in ("school", "academy")))
    has_tail = is_tailed_race(race)

    clean_w_name = str(weapon_name or "").strip()
    clean_w_desc = str(weapon_description or "").strip()
    clean_w_arch = str(weapon_archetype_override or "").strip()
    has_arch_override = bool(clean_w_arch and clean_w_arch.lower() != "auto")
    use_custom_weapon = bool(
        clean_w_desc
        or has_arch_override
        or (clean_w_name and not _is_preset_starting_weapon(clean_w_name))
    )

    # 1. Main Weapon (& optional 1H Off-Hand Weapon)
    is_2h = False
    if is_non_combat and not clean_w_name and not clean_w_desc and not has_arch_override:
        pass
    else:
        if use_custom_weapon:
            eff_w_name = clean_w_name or (clean_w_arch.replace("_", " ").title() if has_arch_override else "Custom Weapon")
            weapon = build_custom_weapon_item(
                eff_w_name,
                description=clean_w_desc,
                scenario=scenario,
                archetype_override=clean_w_arch or None,
                tier=3,
                preserve_exact_name=True,
            )
        elif clean_w_name:
            weapon = _gen_weapon(scenario, "Main Weapon", tier=tier, name=clean_w_name)
        else:
            weapon = _gen_weapon(scenario, "Main Weapon", tier=tier)
            if archetype_profile.get("off_hand_weapon") and _get_weapon_handedness(weapon) == "2H":
                for _ in range(12):
                    candidate_w = _gen_weapon(scenario, "Main Weapon", tier=tier)
                    if _get_weapon_handedness(candidate_w) != "2H":
                        weapon = candidate_w
                        break
                if _get_weapon_handedness(weapon) == "2H":
                    one_hand_archs = [k for k, v in WEAPON_ARCHETYPES.items() if v.get("handedness") == "1H"]
                    if one_hand_archs:
                        weapon = _gen_weapon(scenario, "Main Weapon", tier=tier, archetype=random.choice(one_hand_archs))
        weapon["slot"] = "Main Weapon"
        if isinstance(weapon.get("metadata"), dict):
            weapon["metadata"]["slot"] = "Main Weapon"
            weapon["effect"] = serialize_item(weapon["metadata"])
        loadout["Main Weapon"] = weapon
        is_2h = _get_weapon_handedness(weapon) == "2H"

    # 2. Combat Body Armor (for combat-eligible scenarios only; never roll "clothes")
    can_wear_combat_armor = can_equip_armor_in_scenario(scenario)
    armor_is_full_suit = False
    armor_has_sealed_helmet = False
    if can_wear_combat_armor:
        armor_arch = archetype_profile.get("armor", "UNSET")
        if armor_arch == "clothes":
            armor_arch = None
        if armor_arch == "UNSET":
            non_clothes_archs = [a for a in ARMOR_ARCHETYPES if a != "clothes"]
            armor_item = _gen_armor(scenario, "Armor", tier=tier, archetype=random.choice(non_clothes_archs))
            loadout["Armor"] = armor_item
            armor_is_full_suit = derive_armor_coverage(armor_item) == "full_suit"
            armor_has_sealed_helmet = armor_is_full_suit and _is_sealed_helmet_armor(armor_item)
        elif armor_arch is not None:
            armor_item = _gen_armor(scenario, "Armor", tier=tier, archetype=armor_arch)
            loadout["Armor"] = armor_item
            armor_is_full_suit = derive_armor_coverage(armor_item) == "full_suit"
            armor_has_sealed_helmet = armor_is_full_suit and _is_sealed_helmet_armor(armor_item)

    # 3. Layered Clothing: Inner Top, optional Outer Top, and Bottom
    inner_arch = archetype_profile.get("inner_top_archetype") or archetype_profile.get("top_archetype")
    if inner_arch in CLOTHING_OUTER_TOPS and inner_arch not in CLOTHING_INNER_TOPS:
        # Caller passed an outer-top archetype in legacy top_archetype; promote to outer & pick an inner shirt
        if "outer_top_archetype" not in archetype_profile:
            archetype_profile = dict(archetype_profile)
            archetype_profile["outer_top_archetype"] = inner_arch
        inner_arch = "school_uniform_top" if is_school else "casual_shirt"

    inner_top = _gen_clothing(
        scenario, "Inner Top", tier=tier, archetype=inner_arch, gender=gender, race=race,
        allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
    )
    if inner_arch:
        for _ in range(5):
            if inner_top.get("metadata", {}).get("archetype") == inner_arch:
                break
            inner_top = _gen_clothing(
                scenario, "Inner Top", tier=tier, archetype=inner_arch, gender=gender, race=race,
                allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
            )
    loadout["Inner Top"] = inner_top

    outer_arch = archetype_profile.get("outer_top_archetype")
    if is_school and not outer_arch:
        outer_arch = "blazer"
    if not armor_is_full_suit and outer_arch:
        outer_top = _gen_clothing(
            scenario, "Outer Top", tier=tier, archetype=outer_arch, gender=gender, race=race,
            allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
        )
        for _ in range(5):
            if outer_top.get("metadata", {}).get("archetype") == outer_arch:
                break
            outer_top = _gen_clothing(
                scenario, "Outer Top", tier=tier, archetype=outer_arch, gender=gender, race=race,
                allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
            )
        if not is_non_combat or can_equip_item_in_scenario(outer_top, "Outer Top", scenario, gender=gender, is_child=bool(is_child))[0]:
            loadout["Outer Top"] = outer_top

    bottom_arch = archetype_profile.get("bottom_archetype")
    bottom = _gen_clothing(
        scenario, "Bottom", tier=tier, archetype=bottom_arch, gender=gender, race=race,
        allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
    )
    if bottom_arch:
        for _ in range(5):
            if bottom.get("metadata", {}).get("archetype") == bottom_arch:
                break
            bottom = _gen_clothing(
                scenario, "Bottom", tier=tier, archetype=bottom_arch, gender=gender, race=race,
                allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
            )

    if eff_male:
        b_meta = bottom.get("metadata", {})
        if b_meta.get("archetype") in ("skirt", "micro_pleated_skirt") or "skirt" in bottom.get("name", "").lower():
            for _ in range(10):
                bottom = _gen_clothing(
                    scenario, "Bottom", tier=tier, archetype="trousers", gender=gender, race=race,
                    allow_revealing=allow_revealing, is_nsfw=clothing_nsfw,
                )
                if bottom.get("metadata", {}).get("archetype") not in ("skirt", "micro_pleated_skirt") and "skirt" not in bottom.get("name", "").lower():
                    break
    if not is_full_body_garment(inner_top) and not (loadout.get("Outer Top") and is_full_body_garment(loadout["Outer Top"])):
        loadout["Bottom"] = bottom

    # 4. Headwear & Facewear (omitted for high school starting characters or sealed helmet armor; Face omitted if enclosed Head)
    head_is_enclosed = False
    if not is_school and not armor_has_sealed_helmet:
        head_arch = archetype_profile.get("head")
        if head_arch is not None or "head" not in archetype_profile:
            head_item = _gen_headwear(scenario, "Head", tier=tier, archetype=head_arch if head_arch else None)
            if not is_non_combat or can_equip_item_in_scenario(head_item, "Head", scenario, gender=gender, is_child=bool(is_child))[0]:
                loadout["Head"] = head_item
                head_is_enclosed = is_enclosed_headwear(head_item)

        face_arch = archetype_profile.get("face")
        if face_arch and not head_is_enclosed:
            eff_face_arch = face_arch
            if is_non_combat and face_arch not in NON_COMBAT_FACEWEAR_ARCHETYPES:
                eff_face_arch = random.choice(list(NON_COMBAT_FACEWEAR_ARCHETYPES.keys()))
            face_item = _gen_facewear(scenario=scenario, slot="Face", tier=tier, archetype=eff_face_arch)
            if not is_non_combat or can_equip_item_in_scenario(face_item, "Face", scenario, gender=gender, is_child=bool(is_child))[0]:
                loadout["Face"] = face_item

    # 5. Gloves (omitted for high school starting characters)
    if not is_school:
        glove_arch = archetype_profile.get("gloves", "UNSET")
        if glove_arch == "UNSET":
            glove_item = _gen_gloves(scenario, "Gloves", tier=tier)
            if not is_non_combat or can_equip_item_in_scenario(glove_item, "Gloves", scenario, gender=gender, is_child=bool(is_child))[0]:
                loadout["Gloves"] = glove_item
        elif glove_arch is not None:
            glove_item = _gen_gloves(scenario, "Gloves", tier=tier, archetype=glove_arch)
            if not is_non_combat or can_equip_item_in_scenario(glove_item, "Gloves", scenario, gender=gender, is_child=bool(is_child))[0]:
                loadout["Gloves"] = glove_item

    # 6. Shoes / Footwear
    shoe_arch = archetype_profile.get("shoes")
    loadout["Shoes"] = _gen_shoes(scenario, "Shoes", tier=tier, archetype=shoe_arch if shoe_arch else None)

    # 7. Off-Hand Weapon (strictly 1H) OR Shield — only when Main Weapon is 1H/Versatile in combat scenarios
    oh_arch = archetype_profile.get("off_hand_weapon")
    shield_arch = archetype_profile.get("shield", "UNSET")
    if not is_2h and not is_non_combat and "Main Weapon" in loadout:
        if oh_arch and (shield_arch is None or shield_arch == "UNSET"):
            one_hand_archs = [k for k, v in WEAPON_ARCHETYPES.items() if v.get("handedness") == "1H"]
            safe_oh = oh_arch if oh_arch in one_hand_archs else (random.choice(one_hand_archs) if one_hand_archs else "dagger")
            loadout["Off-Hand Weapon"] = _gen_weapon(scenario, "Off-Hand Weapon", tier=tier, archetype=safe_oh)
        elif can_wear_combat_armor:
            if shield_arch == "UNSET":
                cls_lower = (char_class or "").lower()
                shield_likely = any(k in cls_lower for k in (
                    "paladin", "knight", "warrior", "guardian", "fighter", "cleric", "crusader", "vanguard"
                ))
                if shield_likely and random.random() < 0.65:
                    loadout["Shield"] = _gen_shield(scenario, "Shield", tier=tier)
            elif shield_arch is not None:
                loadout["Shield"] = _gen_shield(scenario, "Shield", tier=tier, archetype=shield_arch)

    # 8. Accessories (In High School, both Accessory 1 and Accessory 2 are guaranteed)
    acc_arch = archetype_profile.get("accessory") if archetype_profile else None
    acc1 = _gen_acc(scenario, "Accessory 1", tier=tier, archetype=acc_arch if acc_arch else None)
    loadout["Accessory 1"] = acc1

    if is_school or random.random() < 0.50:
        acc1_meta = (acc1.get("metadata") if isinstance(acc1, dict) else {}) or {}
        acc1_arch = acc1_meta.get("archetype") or (acc1.get("archetype") if isinstance(acc1, dict) else None)
        acc1_name = acc1.get("name", "") if isinstance(acc1, dict) else ""
        acc2 = None
        candidate = None
        for _ in range(5):
            candidate = _gen_acc(scenario, "Accessory 2", tier=tier)
            c_meta = candidate.get("metadata") or {}
            c_arch = c_meta.get("archetype") or candidate.get("archetype")
            if c_arch != acc1_arch and candidate.get("name") != acc1_name:
                acc2 = candidate
                break
        loadout["Accessory 2"] = acc2 or candidate

    # 9. NSFW Undergarments (Bra / Underwear): strict §6.3 + Review Focus #4
    if undergarments_allowed:
        uw = _gen_undergarment(
            scenario=scenario,
            slot="Underwear",
            tier=3,
            gender=gender,
            is_nsfw=True,
            is_child=bool(is_child),
        )
        if uw is not None:
            loadout["Underwear"] = uw
        if not eff_male:
            bra = _gen_undergarment(
                scenario=scenario,
                slot="Bra",
                tier=3,
                archetype=random.choice(list(BRA_ARCHETYPES.keys())),
                gender=gender,
                is_nsfw=True,
                is_child=bool(is_child),
            )
            if bra is not None:
                loadout["Bra"] = bra

    # Race-specific adjustments (tail-slots for tailed species, no tail-slots for tailless)
    if has_tail:
        for slot, item in loadout.items():
            if not isinstance(item, dict):
                continue
            if slot in ("Bottom", "Armor") and "tail" not in item.get("name", "").lower():
                item["name"] = f"Tail-Slotted {item['name']}"
                if "metadata" in item and isinstance(item["metadata"], dict):
                    item["metadata"]["name"] = item["name"]
                    flags = item["metadata"].setdefault("social_flags", [])
                    if "tail_slotted" not in flags:
                        flags.append("tail_slotted")
                    item["effect"] = serialize_item(item["metadata"])
    else:
        for slot, item in loadout.items():
            if not isinstance(item, dict):
                continue
            if "tail-slotted" in item.get("name", "").lower():
                item["name"] = item["name"].replace("Tail-Slotted ", "").replace("tail-slotted ", "").replace("Tail-slotted ", "")
                if "metadata" in item and isinstance(item["metadata"], dict):
                    item["metadata"]["name"] = item["name"]
                    item["effect"] = serialize_item(item["metadata"])

    if is_non_combat:
        for slot, item in loadout.items():
            if isinstance(item, dict) and "metadata" in item and isinstance(item["metadata"], dict):
                item["metadata"] = make_narrative_metadata(item["metadata"])
                item["effect"] = serialize_item(item["metadata"])

    if is_anomalous_scenario(scenario):
        resolved_fac = starting_faction or infer_anomalous_faction_from_class(char_class) or "public_agency"
        saved_custom_weapon = loadout.get("Main Weapon") if use_custom_weapon else None
        loadout = apply_anomalous_faction_starter_theme(
            loadout,
            scenario=scenario,
            starting_faction=resolved_fac,
            gender=gender,
            race=race,
            char_class=char_class,
            starting_weapon=weapon_name,
        )
        if saved_custom_weapon is not None:
            loadout["Main Weapon"] = saved_custom_weapon

    return loadout


def format_equipment_card(metadata: dict) -> str:
    if is_narrative_item(metadata):
        item_name = metadata.get("name", "Equipment")
        item_type = metadata.get("item_type", "Equipment")
        slot = metadata.get("slot", "")
        tier = metadata.get("tier", 3)
        arch = metadata.get("archetype", "").replace("_", " ").title()
        hand = metadata.get("handedness", "1H")
        lines = [
            f"**{item_name}** (Tier {tier})",
            f"**Slot:** {slot} • **Type:** {item_type} ({arch})",
            f"🏷️ **Category:** Narrative Equipment (Cosmetic / Roleplay)",
            f"📖 **Usage:** Flavor, Story & Social Actions (No Combat Stats)"
        ]
        if hand == "2H":
            lines.append("⚠️ *Two-Handed: Held with both hands.*")
        tags = get_flat_tag_list(metadata)
        if tags:
            tag_badges = " ".join(f"`#{t}`" for t in tags[:6])
            lines.append(f"🏷️ **Tags:** {tag_badges}")
        soc = metadata.get("social_modifiers", {})
        if soc:
            soc_parts = [f"`{val:+d} {stat.upper()}`" for stat, val in soc.items() if val]
            if soc_parts:
                lines.append(f"✨ **Social Presence:** {' '.join(soc_parts)}")
        return "\n".join(lines)

    item_type = metadata.get("item_type", "")
    slot = metadata.get("slot", "")
    arch = metadata.get("archetype", "")

    if item_type in ("Bra", "Underwear", "Lingerie") or slot in ("Bra", "Underwear", "Lingerie") or arch in BRA_ARCHETYPES or arch in UNDERWEAR_ARCHETYPES or arch in LINGERIE_SET_ARCHETYPES:
        return _fmt_undergarment(metadata)
    elif item_type == "Clothing" or arch in CLOTHING_TOPS or arch in CLOTHING_BOTTOMS or is_clothing_slot(slot):
        return _fmt_clothing(metadata)
    elif item_type == "Facewear" or slot == "Face" or arch in FACEWEAR_ARCHETYPES or arch in NON_COMBAT_FACEWEAR_ARCHETYPES:
        return _fmt_facewear(metadata)
    elif item_type == "Weapon" or slot in ("Weapon", "Main Weapon", "Off-Hand Weapon") or arch in WEAPON_ARCHETYPES or arch in NON_COMBAT_WEAPON_ARCHETYPES:
        return _fmt_weapon(metadata)
    elif item_type == "Headwear" or slot == "Head" or arch in HEADWEAR_ARCHETYPES or arch in NON_COMBAT_HEADWEAR_ARCHETYPES:
        return _fmt_headwear(metadata)
    elif item_type == "Gloves" or slot == "Gloves" or arch in GLOVE_ARCHETYPES:
        return _fmt_gloves(metadata)
    elif item_type == "Shoes" or slot == "Shoes" or arch in SHOE_ARCHETYPES:
        return _fmt_shoes(metadata)
    elif item_type == "Armor" or slot == "Armor" or arch in ARMOR_ARCHETYPES:
        return _fmt_armor(metadata)
    elif item_type == "Shield" or slot == "Shield" or arch in SHIELD_ARCHETYPES or arch in NON_COMBAT_SHIELD_ARCHETYPES:
        return _fmt_shield(metadata)
    elif item_type == "Accessory" or slot.startswith("Accessory") or arch in ACCESSORY_ARCHETYPES or arch in NON_COMBAT_ACCESSORY_ARCHETYPES:
        return _fmt_acc(metadata)
    else:
        return _fmt_weapon(metadata)

def enrich_equipment_item(item: dict, scenario: str = "fantasy") -> dict:
    from mechanics.items.equipment import enrich_equipment_item as _enrich
    return _enrich(item, scenario)


def format_clean_item_summary(item: dict, fallback: str = "") -> str:
    """Extract a player-safe summary from an item dict without leaking raw [ITEM_JSON]/[CONSUMABLE_JSON] tags."""
    import json as _json

    if not isinstance(item, dict):
        return fallback or "Item"
    raw_eff = str(item.get("effect") or item.get("description") or "").strip()
    for prefix in ("[CONSUMABLE_JSON]", "[ITEM_JSON]", "[GEAR_JSON]", "[SPELLBOOK_JSON]", "[DIGITAL_JSON]"):
        if raw_eff.startswith(prefix):
            try:
                meta = _json.loads(raw_eff[len(prefix):])
                if isinstance(meta, dict):
                    summary = (
                        meta.get("description")
                        or meta.get("desc")
                        or meta.get("effect_desc")
                        or meta.get("caption")
                        or (f"Teaches {meta['spell_name']}" if meta.get("spell_name") else "")
                    )
                    if summary:
                        return str(summary).strip()
            except Exception:
                pass
            return fallback or f"Type: {item.get('item_type', 'Item')}"
    return raw_eff or fallback or f"Type: {item.get('item_type', 'Item')}"
