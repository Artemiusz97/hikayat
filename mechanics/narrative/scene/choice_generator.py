from __future__ import annotations
from typing import Optional
"""
Code-Driven Dynamic Combat Choice Generator.
Generates 4 non-repetitive combat choices based on:
 - Slot 1: Equipped weapon + primary attack stat
 - Slot 2: Monster weakness exploit (lowest monster stat)
 - Slot 3: Class ability / magic spell
 - Slot 4: Defensive / utility action
Formats: <EMOJI> <STAT> <PCT>% <action text>  (max 100 chars)
"""
import db
import json
from mechanics.combat import calculate_opposed_dc

STAT_ICONS = {
    "STR": "💪",
    "AGI": "⚡",
    "PER": "👁️",
    "INT": "🧠",
    "END": "🛡️",
    "CHA": "🗣️",
    "LUK": "🍀",
}

# Action-type icons (varied, contextual)
ATTACK_ICONS = {
    "melee":   ["🗡️", "⚔️", "🪃", "🔨", "🪓", "🏋️"],
    "ranged":  ["🏹", "🔫", "💥", "🎯", "🪃"],
    "magic":   ["🔮", "✨", "⚡", "🌀", "💫", "🌙", "🔥", "❄️", "🌊", "☄️"],
    "exploit": ["⚡", "🎯", "🔍", "💡", "🌀", "🕳️"],
    "defend":  ["🛡️", "🦺", "🤸", "🙈", "🫷"],
    "taunt":   ["🗣️", "😤", "👊", "📢", "🎭"],
    "social":  ["📚", "💬", "🤝", "📋", "🎭"],
}

# Scenario-flavored class ability templates
# Keys are substrings that may appear in char_class (case-insensitive)
CLASS_ABILITY_TEMPLATES = {
    # Fantasy
    "mage":       ("INT", "magic",   "{weapon_or_ability}: Channel arcane pulse against {enemy}"),
    "wizard":     ("INT", "magic",   "{weapon_or_ability}: Release a spell burst targeting {enemy}"),
    "sorcerer":   ("INT", "magic",   "{weapon_or_ability}: Unleash raw sorcerous energy on {enemy}"),
    "warlock":    ("INT", "magic",   "{weapon_or_ability}: Invoke eldritch hex against {enemy}"),
    "druid":      ("INT", "magic",   "{weapon_or_ability}: Summon natural force against {enemy}"),
    "cleric":     ("CHA", "magic",   "{weapon_or_ability}: Call divine smite on {enemy}"),
    "paladin":    ("STR", "melee",   "{weapon_or_ability}: Deliver a holy power strike on {enemy}"),
    "ranger":     ("PER", "ranged",  "{weapon_or_ability}: Track and fire on {enemy}'s weak spot"),
    "rogue":      ("AGI", "melee",   "{weapon_or_ability}: Strike from shadow — blade through {enemy}"),
    "assassin":   ("AGI", "melee",   "{weapon_or_ability}: Target vital point on {enemy}"),
    "warrior":    ("STR", "melee",   "{weapon_or_ability}: Execute a power strike on {enemy}"),
    "knight":     ("END", "melee",   "{weapon_or_ability}: Charge into {enemy} with shield raised"),
    "bard":       ("CHA", "taunt",   "{weapon_or_ability}: Taunt {enemy} with a cutting verse"),
    "monk":       ("AGI", "melee",   "{weapon_or_ability}: Deliver rapid strikes on {enemy}"),
    # Sci-fi / Cyberpunk
    "netrunner":  ("INT", "magic",   "{weapon_or_ability}: Inject neural glitch into {enemy}"),
    "techie":     ("INT", "exploit", "{weapon_or_ability}: Exploit {enemy}'s system firmware"),
    "solo":       ("STR", "melee",   "{weapon_or_ability}: Execute full-auto assault on {enemy}"),
    "fixer":      ("CHA", "taunt",   "{weapon_or_ability}: Bluff and goad {enemy} into error"),
    "hacker":     ("INT", "exploit", "{weapon_or_ability}: Disable {enemy}'s targeting subsystem"),
    "cyborg":     ("STR", "melee",   "{weapon_or_ability}: Unleash chrome-fist barrage on {enemy}"),
    "merc":       ("PER", "ranged",  "{weapon_or_ability}: Fire precision volley on {enemy}"),
    # Post-apoc
    "scavenger":  ("LUK", "exploit", "{weapon_or_ability}: Improvise a trap using scrap vs {enemy}"),
    "raider":     ("STR", "melee",   "{weapon_or_ability}: Brutal charge into {enemy}"),
    "mutant":     ("END", "melee",   "{weapon_or_ability}: Tank through {enemy}'s strikes"),
    # High school
    "student":    ("INT", "social",  "{weapon_or_ability}: Cite rulebook to outmaneuver {enemy}"),
    "athlete":    ("STR", "melee",   "{weapon_or_ability}: Tackle and overpower {enemy}"),
    "debater":    ("CHA", "taunt",   "{weapon_or_ability}: Rhetorically dismantle {enemy}"),
    "rep":        ("CHA", "social",  "{weapon_or_ability}: Rally bystanders against {enemy}"),
}

# Generic fallback ability templates per scenario
SCENARIO_FALLBACK_ABILITIES = {
    "fantasy":   ("INT", "magic",   "Elemental Strike: Force arcane energy into {enemy}"),
    "scifi":     ("INT", "exploit", "System Breach: Exploit {enemy}'s hardware vulnerability"),
    "cyberpunk": ("INT", "exploit", "Neural Spike: Jam {enemy}'s targeting uplink"),
    "highschool":("CHA", "social",  "Appeal to Authority: Call for intervention against {enemy}"),
    "postapoc":  ("LUK", "exploit", "Scrap Trap: Improvise debris into a weapon against {enemy}"),
}

DEFENSIVE_TEMPLATES = [
    ("END", "defend", "Brace for Impact: Absorb {enemy}'s next strike through endurance"),
    ("AGI", "defend", "Tactical Dodge: Sidestep {enemy}'s attack and reposition"),
    ("PER", "defend", "Read the Stance: Analyze {enemy}'s movement to anticipate attack"),
    ("CHA", "taunt",  "Provoke and Parry: Taunt {enemy} to break its focus"),
    ("LUK", "defend", "Desperate Gamble: Attempt a risky counter-movement on {enemy}"),
]

WEAPON_ATTACK_TEMPLATES = {
    # Weapon type -> (stat, action_type, template)
    "sword":     ("STR", "melee",   "{weapon} slash across {enemy}'s guard"),
    "blade":     ("STR", "melee",   "{weapon} cut through {enemy}'s exposed side"),
    "dagger":    ("AGI", "melee",   "{weapon} swift stab targeting {enemy}'s gap"),
    "knife":     ("AGI", "melee",   "{weapon} thrust into {enemy}'s blind spot"),
    "staff":     ("INT", "magic",   "{weapon} channel focused power into {enemy}"),
    "wand":      ("INT", "magic",   "{weapon} focus arcane bolt at {enemy}"),
    "bow":       ("PER", "ranged",  "{weapon} fire aimed shot at {enemy}'s weak point"),
    "gun":       ("PER", "ranged",  "{weapon} precision shot at {enemy}'s core"),
    "rifle":     ("PER", "ranged",  "{weapon} burst fire targeting {enemy}"),
    "revolver":  ("PER", "ranged",  "{weapon} precision shot at {enemy}'s core"),
    "pistol":    ("PER", "ranged",  "{weapon} quick-draw shot at {enemy}"),
    "axe":       ("STR", "melee",   "{weapon} overhead cleave into {enemy}"),
    "hammer":    ("STR", "melee",   "{weapon} smash down on {enemy}"),
    "spear":     ("STR", "melee",   "{weapon} thrust through {enemy}'s guard"),
    "shield":    ("END", "defend",  "{weapon} shield slam into {enemy}"),
    "tome":      ("INT", "magic",   "{weapon} read incantation unleashing power on {enemy}"),
    "focus":     ("INT", "magic",   "{weapon} amplify arcane charge against {enemy}"),
    "fists":     ("STR", "melee",   "Bare-fisted strike directly into {enemy}"),
    "gauntlet":  ("STR", "melee",   "{weapon} reinforced fist crash into {enemy}"),
    "blade rifle": ("PER", "ranged", "{weapon} fire precision shot on {enemy}"),
    "carbine":   ("PER", "ranged",  "{weapon} rapid burst at {enemy}"),
    "katana":    ("AGI", "melee",   "{weapon} iaido draw-cut against {enemy}"),
    "rulebook":  ("INT", "social",  "{weapon} cite regulation to challenge {enemy}"),
    "textbook":  ("INT", "social",  "{weapon} reference to intellectually overwhelm {enemy}"),
}

EXPLOIT_DESCRIPTIONS = {
    "STR": ["physical guard", "brute posture", "exposed stance"],
    "AGI": ["sluggish movement", "slow reflexes", "clumsy recovery", "predictable footing"],
    "END": ["compromised armor", "brittle defense", "exhaustion", "weakened frame"],
    "INT": ["predictable pattern", "blind routine", "tactical blunder", "command loop"],
    "PER": ["sensory blind spot", "tunnel vision", "narrow focus", "unseen flank"],
    "CHA": ["unstable focus", "shaken morale", "hesitation", "erratic response"],
    "LUK": ["unfavorable positioning", "awkward footing", "overextended guard"],
}

EXPLOIT_TEMPLATES = [
    "Target exposed opening — {enemy}'s {weakness_phrase} leaves it vulnerable",
    "Exploit {enemy}'s {weakness_phrase} with precision",
    "Strike vulnerable opening — capitalize on {enemy}'s {weakness_phrase}",
    "Probe {enemy}'s defenses and exploit its {weakness_phrase}",
]

def _dc_to_pct(dc: int) -> int:
    """Convert DC (2-12) to success percentage."""
    pct = (21 - dc) * 5
    return max(5, min(95, pct))

def _get_stat_val(char: dict, stat_name: str) -> int:
    """Get player stat value from character dict using DB naming convention."""
    key = f"{stat_name.lower()}_" if stat_name in ("STR", "PER", "END", "INT") else stat_name.lower()
    return int(char.get(key, 5))

def _classify_hand_weapon(meta: dict) -> tuple[str, str, str, str]:
    """Return (kind, attack_type, native_stat, choice_type) for one weapon metadata dict."""
    atk_types = [str(t or "").strip().lower() for t in (meta.get("attack_types") or [])]
    if any(t in ("ranged", "firearm") for t in atk_types):
        return ("ranged", "ranged", "PER", "RANGED_ATTACK")
    if "magic_channel" in atk_types:
        return ("magic", "magical", "INT", "MAGIC_SPELL")
    pri_type = atk_types[0] if atk_types else "slash"
    native_stat = "AGI" if pri_type == "thrust" else "STR"
    choice_type = "MELEE_BLUNT" if pri_type in ("blunt", "club") else "MELEE_SLASHING_PIERCING"
    return ("melee", pri_type, native_stat, choice_type)


def generate_categorized_combat_actions(
    party: list,
    monster: dict,
    location: str = "area",
    scenario: str = "fantasy",
    session: Optional[dict] = None,
    *,
    deferred_writes: Optional[list] = None,
) -> dict:
    """
    Generates structured, categorized combat actions:
    - attacks: list of basic weapon / unarmed strikes using ACC - EVA %
    - magic: list of spells with MACC - EVA % and MP costs
    - tactics: list of tactical/environmental/social skill checks (PER, STR/AGI, CHA, END)
    - flee: flee attempt action (AGI check)
    """
    if not party:
        return {"attacks": [], "magic": [], "tactics": [], "flee": None, "flat_choices": [], "weapon_name": "Fists"}

    char, inventory = (party[0] if isinstance(party[0], tuple) else (party[0], []))
    if not isinstance(char, dict):
        return {"attacks": [], "magic": [], "tactics": [], "flee": None, "flat_choices": [], "weapon_name": "Fists"}

    monster_stats = monster.get("stats", {})
    monster_name = monster.get("name", "Enemy")
    player_luk = _get_stat_val(char, "LUK")

    from mechanics.combat.attributes import calculate_combat_attributes
    from mechanics.items.equipment import parse_equipment_metadata

    equipped_items = [item for item in inventory if isinstance(item, dict) and item.get("equipped")] if inventory else []
    _cg_sid = int(session["id"]) if isinstance(session, dict) and session.get("id") else None
    p_attrs = calculate_combat_attributes(char, equipped_items, allow_non_combat=True, session_id=_cg_sid)
    m_attrs = calculate_combat_attributes(monster_stats)

    acc_val = p_attrs.get("acc", 66)
    macc_val = p_attrs.get("macc", 66)
    m_eva = m_attrs.get("eva", 11)

    hit_pct = max(10, min(100, acc_val - m_eva))
    m_hit_pct = max(10, min(100, macc_val - m_eva))

    from mechanics.items.equipment.slots import compute_slot_states, normalize_slot_alias

    equipment_by_slot: dict[str, dict] = {}
    for item in equipped_items:
        raw_slot = str(item.get("slot") or "").strip()
        type_check = (item.get("item_type") or "").lower()
        meta_check = parse_equipment_metadata(item)
        if raw_slot == "Shield" and (
            type_check == "weapon"
            or "multiplier" in meta_check
            or meta_check.get("slot") in ("Weapon", "Main Weapon", "Off-Hand Weapon")
        ):
            target_slot = "Off-Hand Weapon"
        elif raw_slot == "Shield" or type_check == "shield":
            target_slot = "Shield"
        elif raw_slot in ("Main Weapon", "Weapon"):
            target_slot = "Main Weapon"
        elif raw_slot == "Off-Hand Weapon":
            target_slot = "Off-Hand Weapon"
        else:
            target_slot = normalize_slot_alias(raw_slot, item=item)
            if (
                target_slot == "Main Weapon"
                and "Main Weapon" in equipment_by_slot
                and "Off-Hand Weapon" not in equipment_by_slot
                and type_check == "weapon"
            ):
                target_slot = "Off-Hand Weapon"
        if target_slot and target_slot not in equipment_by_slot:
            equipment_by_slot[target_slot] = item

    _, combat_stance = compute_slot_states(equipment_by_slot)
    main_weapon_item = equipment_by_slot.get("Main Weapon")
    offhand_item = equipment_by_slot.get("Off-Hand Weapon")
    is_offhand_only = combat_stance == "offhand_only" and offhand_item is not None
    weapon_item = offhand_item if is_offhand_only else main_weapon_item

    weapon_meta = parse_equipment_metadata(weapon_item) if weapon_item else {}
    weapon_name = weapon_meta.get("name") or (weapon_item.get("name") if weapon_item else "Fists")
    attack_types = weapon_meta.get("attack_types", ["blunt" if not weapon_item else "slash"])

    offhand_meta = parse_equipment_metadata(offhand_item) if offhand_item else {}
    offhand_name = offhand_meta.get("name") or (offhand_item.get("name") if offhand_item else "Offhand")
    is_dual_wield = combat_stance == "dual_wield" and main_weapon_item is not None and offhand_item is not None

    # 1. ATTACKS CATEGORY
    attacks = []
    if not weapon_item:
        attacks.append({
            "label": f"👊 Unarmed Punch ({hit_pct}% • STR)",
            "stat": "STR",
            "requirement": 0,
            "hit_chance": hit_pct,
            "mp_cost": 0,
            "choice_type": "MELEE_SLASHING_PIERCING",
            "attack_type": "blunt",
            "action_category": "attack"
        })
        attacks.append({
            "label": f"🥋 Roundhouse Kick ({max(10, hit_pct - 10)}% • AGI)",
            "stat": "AGI",
            "requirement": 0,
            "hit_chance": max(10, hit_pct - 10),
            "mp_cost": 0,
            "choice_type": "MELEE_BLUNT",
            "attack_type": "blunt",
            "action_category": "attack"
        })
        attacks.append({
            "label": f"🤼 Grapple & Takedown ({max(10, hit_pct - 5)}% • STR)",
            "stat": "STR",
            "requirement": 0,
            "hit_chance": max(10, hit_pct - 5),
            "mp_cost": 0,
            "choice_type": "MELEE_BLUNT",
            "attack_type": "blunt",
            "action_category": "attack"
        })
    elif is_dual_wield:
        main_kind, main_atk_type, main_stat, main_choice_type = _classify_hand_weapon(weapon_meta)
        off_kind, off_atk_type, off_stat, off_choice_type = _classify_hand_weapon(offhand_meta)

        if main_kind == "ranged" and off_kind == "ranged":
            attacks.append({
                "label": f"🔫 Dual Barrage with {weapon_name} & {offhand_name} ({hit_pct}% • PER)",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                "dual_wield": True,
                "stance": "dual_wield",
                "label_detail": f"Dual-wield barrage with {weapon_name} & {offhand_name}: +15% flurry damage",
            })
            attacks.append({
                "label": f"🎯 Lead Shot with {weapon_name} ({min(100, hit_pct + 4)}% • PER)",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": min(100, hit_pct + 4),
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                "label_detail": f"Primary ranged shot using {weapon_name}",
            })
            attacks.append({
                "label": f"🎯 Off-Hand Shot with {offhand_name} ({min(100, hit_pct + 4)}% • PER)",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": min(100, hit_pct + 4),
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                "weapon_slot": "Off-Hand Weapon",
                "label_detail": f"Secondary ranged shot using {offhand_name}",
            })
        elif main_kind == "melee" and off_kind == "melee":
            attacks.append({
                "label": f"⚔️ Dual Flurry with {weapon_name} & {offhand_name} ({hit_pct}% • AGI)",
                "stat": "AGI",
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": main_atk_type,
                "action_category": "attack",
                "dual_wield": True,
                "stance": "dual_wield",
                "label_detail": f"Dual-wield flurry with {weapon_name} & {offhand_name}: +15% flurry damage",
            })
            attacks.append({
                "label": f"🗡️ Off-Hand Strike with {offhand_name} ({min(100, hit_pct + 4)}% • AGI)",
                "stat": "AGI",
                "requirement": 0,
                "hit_chance": min(100, hit_pct + 4),
                "mp_cost": 0,
                "choice_type": off_choice_type,
                "attack_type": off_atk_type,
                "action_category": "attack",
                "weapon_slot": "Off-Hand Weapon",
                "label_detail": f"Quick secondary attack using {offhand_name}",
            })
            attacks.append({
                "label": f"🗡️ Lead Strike with {weapon_name} ({hit_pct}% • {main_stat})",
                "stat": main_stat,
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": main_choice_type,
                "attack_type": main_atk_type,
                "action_category": "attack",
                "label_detail": f"Primary lead strike with {weapon_name}",
            })
        else:
            flurry_stat = "PER" if main_kind == "ranged" else ("INT" if main_kind == "magic" and off_kind == "magic" else "AGI")
            attacks.append({
                "label": f"⚔️ Dual Flurry with {weapon_name} & {offhand_name} ({hit_pct}% • {flurry_stat})",
                "stat": flurry_stat,
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": main_choice_type,
                "attack_type": main_atk_type,
                "action_category": "attack",
                "dual_wield": True,
                "stance": "dual_wield",
                "label_detail": f"Combined dual-wield flurry with {weapon_name} & {offhand_name}: +15% flurry damage",
            })
            lead_title = "Lead Shot" if main_kind == "ranged" else ("Lead Arcane Cast" if main_kind == "magic" else "Lead Strike")
            lead_icon = "🎯" if main_kind == "ranged" else ("🔮" if main_kind == "magic" else "🗡️")
            attacks.append({
                "label": f"{lead_icon} {lead_title} with {weapon_name} ({hit_pct}% • {main_stat})",
                "stat": main_stat,
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": main_choice_type,
                "attack_type": main_atk_type,
                "action_category": "attack",
                "label_detail": f"Primary attack using {weapon_name}",
            })
            off_action_stat = "AGI" if off_kind == "melee" else off_stat
            off_title = "Off-Hand Shot" if off_kind == "ranged" else ("Off-Hand Arcane Cast" if off_kind == "magic" else "Off-Hand Strike")
            off_icon = "🎯" if off_kind == "ranged" else ("🔮" if off_kind == "magic" else "🗡️")
            attacks.append({
                "label": f"{off_icon} {off_title} with {offhand_name} ({min(100, hit_pct + 4)}% • {off_action_stat})",
                "stat": off_action_stat,
                "requirement": 0,
                "hit_chance": min(100, hit_pct + 4),
                "mp_cost": 0,
                "choice_type": off_choice_type,
                "attack_type": off_atk_type,
                "action_category": "attack",
                "weapon_slot": "Off-Hand Weapon",
                "label_detail": f"Quick secondary attack using {offhand_name}",
            })
    else:
        # Slot-driven stance only: versatile_2h activates strictly when off-hand slots are empty.
        is_slot_versatile_2h = combat_stance == "versatile_2h"
        slot_extra: dict = {"weapon_slot": "Off-Hand Weapon"} if is_offhand_only else {}
        stance_extra: dict = (
            {"stance": "2H", "label_detail": "Two-handed grip (empty off-hand): +15% dmg & +4% crit"}
            if is_slot_versatile_2h
            else {}
        )
        grip_suffix = " (2H)" if is_slot_versatile_2h else ""

        if "slash" in attack_types:
            attacks.append({
                "label": f"{'⚔️' if is_slot_versatile_2h else '🗡️'} Slash{grip_suffix} with {weapon_name} ({hit_pct}% • STR)",
                "stat": "STR",
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": "slash",
                "action_category": "attack",
                **stance_extra,
                **slot_extra,
            })
        if "thrust" in attack_types:
            attacks.append({
                "label": f"{'⚔️' if is_slot_versatile_2h else '🔱'} Thrust{grip_suffix} with {weapon_name} ({min(100, hit_pct + 5)}% • AGI)",
                "stat": "AGI",
                "requirement": 0,
                "hit_chance": min(100, hit_pct + 5),
                "mp_cost": 0,
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": "thrust",
                "action_category": "attack",
                **stance_extra,
                **slot_extra,
            })
        if "hack" in attack_types:
            attacks.append({
                "label": f"{'⚔️' if is_slot_versatile_2h else '🪓'} Cleave{grip_suffix if is_slot_versatile_2h else ' / Hack'} with {weapon_name} ({hit_pct}% • STR)",
                "stat": "STR",
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": "hack",
                "action_category": "attack",
                **stance_extra,
                **slot_extra,
            })
        if "blunt" in attack_types or "club" in attack_types:
            attacks.append({
                "label": f"{'⚔️' if is_slot_versatile_2h else '🔨'} Strike{grip_suffix if is_slot_versatile_2h else ' / Sweep'} with {weapon_name} ({hit_pct}% • STR)",
                "stat": "STR",
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": "MELEE_BLUNT",
                "attack_type": "blunt",
                "action_category": "attack",
                **stance_extra,
                **slot_extra,
            })
        if "magic_channel" in attack_types:
            attacks.append({
                "label": f"🔮 Arcane Burst with {weapon_name} ({hit_pct}% • INT)",
                "stat": "INT",
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "choice_type": "MAGIC_SPELL",
                "attack_type": "magical",
                "action_category": "attack",
                **slot_extra,
            })
        if "ranged" in attack_types or "firearm" in attack_types:
            attacks.append({
                "label": f"🎯 Aimed Shot with {weapon_name} ({min(100, hit_pct + 5)}% • PER)",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": min(100, hit_pct + 5),
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                **slot_extra,
            })
            attacks.append({
                "label": f"⚡ Quick Shot with {weapon_name} ({max(10, hit_pct - 10)}% • AGI)",
                "stat": "AGI",
                "requirement": 0,
                "hit_chance": max(10, hit_pct - 10),
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                **slot_extra,
            })

        if len(attacks) < 2:
            attacks.append({
                "label": f"💥 Heavy Power Strike ({max(10, hit_pct - 10)}% • STR)",
                "stat": "STR",
                "requirement": 0,
                "hit_chance": max(10, hit_pct - 10),
                "mp_cost": 0,
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": attack_types[0] if attack_types else "slash",
                "action_category": "attack",
                **stance_extra,
                **slot_extra,
            })

    # Flanking Backstab from Shadows
    from mechanics.stealth import is_actor_combat_vanished
    is_vanished = bool(
        char.get("combat_vanished")
        or (isinstance(session, dict) and is_actor_combat_vanished(session, char.get("user_id")))
        or any("Hidden in Shadows" in str(s) for s in char.get("status_effects", []))
    )
    if is_vanished:
        attacks.insert(0, {
            "label": f"🗡️ Flanking Backstab / Critical Snipe ({min(100, hit_pct + 15)}% • AGI)",
            "stat": "AGI",
            "requirement": 0,
            "hit_chance": min(100, hit_pct + 15),
            "mp_cost": 0,
            "choice_type": "MELEE_SLASHING_PIERCING",
            "attack_type": "pierce",
            "action_category": "attack",
            "stance": "stealth",
            "label_detail": "Strike from unseen angle: +50% surprise damage, 50% armor pierce, and high critical rate"
        })

    from content.scenario_data import is_anomalous_incursions_scenario
    is_anom_combat = is_anomalous_incursions_scenario(scenario or "")
    if is_anom_combat:
        from mechanics.magic.spells.awakened_kits import (
            get_awakened_basic_strike,
            normalize_anomalous_attribute,
        )
        from mechanics.combat.awakened_resonance import resolve_medium_scaling_stat

        locked_attr = normalize_anomalous_attribute(char.get("attribute") or "physical", fallback="physical")
        locked_med = str(char.get("ability_medium") or "direct_manifestation").strip().lower()
        basic_strike = get_awakened_basic_strike(
            locked_attr,
            locked_med,
            equipped_weapon=weapon_meta if weapon_item else None,
        )
        basic_stat, _, _ = resolve_medium_scaling_stat(
            char,
            locked_med,
            equipped_weapon=weapon_meta if weapon_item else None,
        )
        attacks.insert(
            0,
            {
                "label": f"{basic_strike['emoji']} {basic_strike['name']} ({hit_pct}% • 0 MP • +1 Pip)",
                "stat": basic_stat,
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "pip_gain": 1,
                "stability_shred": 12,
                "is_awakened_basic": True,
                "awakened_basic_id": basic_strike["id"],
                "damage_type": basic_strike["damage_type"],
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": attack_types[0] if attack_types else "slash",
                "action_category": "attack",
                "label_detail": f"0 MP Awakened Basic Strike: shreds 12 Stability and generates +1 Resonance Pip ({basic_strike['attack_attribute'].title()})",
            },
        )

    # 2. MAGIC & SPELLS / AWAKENED ABILITIES CATEGORY
    magic = []
    from mechanics.magic.spells import (
        format_spell_choice_label,
        get_active_spirit_court_summon_spell_ids,
        get_spell,
        get_starter_spells,
    )
    from mechanics.magic.spells.awakened_kits import get_actor_spell as _get_actor_spell_safe
    user_id = char.get("user_id")
    eff_sid_mc = int(session["id"]) if isinstance(session, dict) and session.get("id") else None
    learned_spells = list(db.get_learned_spells(user_id, char=char, session_id=eff_sid_mc) if user_id else [])
    if isinstance(session, dict) and session.get("id"):
        for _sc_sid in get_active_spirit_court_summon_spell_ids(int(session["id"])):
            if _sc_sid not in learned_spells:
                learned_spells.append(_sc_sid)
    skill_prog = db.get_skill_progress(char) if char else {}
    if is_anom_combat:
        from mechanics.combat.awakened_resonance import get_actor_resonance_pips
        ult_pips = get_actor_resonance_pips(session, user_id)
    else:
        ult_pips = 0

    # If character has no learned spells yet, populate starter spell kit scaled by INT
    if not learned_spells:
        int_val = _get_stat_val(char, "INT")
        class_desc = char.get("class_description", "")
        learned_spells = get_starter_spells(scenario or "fantasy", char.get("char_class", ""), int_stat=int_val, class_description=class_desc)
        if user_id:
            _ls_char = dict(char) if isinstance(char, dict) else None
            if isinstance(char, dict):
                char["learned_spells"] = json.dumps(learned_spells)
            if deferred_writes is not None:
                _ls_uid = user_id
                _ls_spells = list(learned_spells)
                _ls_sid = eff_sid_mc
                deferred_writes.append(
                    lambda _u=_ls_uid, _sp=_ls_spells, _ch=_ls_char, _sid=_ls_sid: db.set_learned_spells(
                        _u, _sp, char=_ch, session_id=_sid
                    )
                )
            else:
                db.set_learned_spells(user_id, learned_spells, char=char, session_id=eff_sid_mc)

    for spell_id in learned_spells:
        spell = _get_actor_spell_safe(spell_id, skill_prog) or get_spell(spell_id)
        if not spell:
            continue
        disc = spell.get("discipline", "attack")
        target_type = spell.get("target_type", "single")
        acc_mod = spell.get("acc_mod", 0)

        # Determine hit chance based on target archetype
        if target_type in ("support", "summon"):
            hit_chance = 100
        elif target_type == "chain":
            hit_chance = min(100, m_hit_pct + abs(acc_mod))  # +10 homing
        elif target_type == "aoe":
            hit_chance = max(10, m_hit_pct + acc_mod)        # -5 blast spread
        else:
            hit_chance = m_hit_pct

        if is_anom_combat:
            from mechanics.combat.awakened_resonance import resolve_medium_scaling_stat as _res_stat
            if disc in ("support",):
                stat_type = "END"
            else:
                stat_type, _, _ = _res_stat(
                    char,
                    str(spell.get("medium") or char.get("ability_medium") or "direct_manifestation"),
                    equipped_weapon=weapon_meta if weapon_item else None,
                )
        else:
            stat_type = "INT" if disc not in ("support",) else "END"

        is_ult = bool(spell.get("is_ultimate") or spell.get("slot_tier") == "ultimate")
        if is_ult and is_anom_combat:
            mp_cost_val = 0
            pip_cost_val = int(spell.get("pip_cost", 3) or 3)
            can_afford = ult_pips >= pip_cost_val
            filled = min(pip_cost_val, max(0, ult_pips))
            dots = ("●" * filled) + ("○" * max(0, pip_cost_val - filled))
            pip_status = "3/3 Pips • READY" if can_afford else f"{dots} {ult_pips}/{pip_cost_val} Pips"
            label = f"{spell.get('emoji', '🌟')} {spell['name']} ({hit_chance}% • {pip_status} • 0 MP)"
        else:
            mp_cost_val = int(spell.get("mp_cost", 0) or 0)
            pip_cost_val = 0
            can_afford = int(char.get("mp", 0) or 0) >= mp_cost_val
            emp_suffix = " [+20% Relic Sync]" if spell.get("duplicate_empowered") else ""
            label = format_spell_choice_label(spell, hit_chance, char.get("mp", 0)) + emp_suffix

        magic.append({
            "label": label,
            "stat": stat_type,
            "requirement": 0,
            "hit_chance": hit_chance,
            "mp_cost": mp_cost_val,
            "pip_cost": pip_cost_val,
            "is_ultimate": is_ult,
            "can_afford": can_afford,
            "slot_tier": spell.get("slot_tier", ""),
            "duplicate_empowered": bool(spell.get("duplicate_empowered")),
            "spell_id": spell["id"],
            "choice_type": "MAGIC_SPELL",
            "action_category": "magic",
            "is_chain": target_type == "chain",
            "discipline": disc,
            "label_detail": spell.get("description", ""),
        })

    # 2b. ENTITY CONTRACTS & DEVIL PACTS (0-MP Invocations)
    active_pacts = []
    if is_anom_combat and user_id:
        try:
            from mechanics.magic.pacts import (
                build_pact_spell_def,
                compute_pact_cast_costs,
                get_patron_by_id,
            )
            sess_id_cg = int(session.get("id") or 0) if isinstance(session, dict) else 0
            active_pacts = list(char.get("active_pacts") or [])
            if not active_pacts and sess_id_cg:
                active_pacts = db.get_player_active_pacts(sess_id_cg, int(user_id))
            contained_cg = list((session.get("contained_anomalies_log") if isinstance(session, dict) else None) or [])
            lang_cg = str((session.get("narration_language") or session.get("language") or "en") if isinstance(session, dict) else "en")
            for p_row in active_pacts:
                if not isinstance(p_row, dict):
                    continue
                patron_cg = get_patron_by_id(
                    str(p_row.get("patron_id") or ""),
                    scenario_or_key=scenario or "anomalous_incursions",
                    lang=lang_cg,
                    contained_records=contained_cg,
                )
                if not patron_cg:
                    continue
                p_tier = int(p_row.get("tier") or 1)
                sp_pact = build_pact_spell_def(patron_cg, p_tier)
                cost_info = compute_pact_cast_costs(char, p_row, patron_cg)
                p_disc = sp_pact.get("discipline", "attack")
                p_ttype = sp_pact.get("target_type", "single")
                if p_ttype in ("support", "summon") or sp_pact.get("unavoidable"):
                    p_hit = 100
                elif p_ttype == "chain":
                    p_hit = min(100, m_hit_pct + 10)
                elif p_ttype == "aoe":
                    p_hit = max(15, m_hit_pct - 5)
                else:
                    p_hit = m_hit_pct
                p_stat = str(sp_pact.get("stat") or ("END" if p_disc == "support" else "INT")).upper()
                toll_parts = ["0 MP"]
                if cost_info["hp_cost"] > 0:
                    toll_parts.append(f"-{cost_info['hp_cost']} HP")
                if cost_info["credit_cost"] > 0:
                    toll_parts.append(f"-{cost_info['credit_cost']} Cr")
                if cost_info["charges_remaining"] >= 0:
                    toll_parts.append(f"{cost_info['charges_remaining']}/{cost_info['charges_max']} Charges")
                overdraw_badge = " • ⚠️ LETHAL OVERDRAW" if cost_info["is_lethal_overdraw"] else ""
                p_lbl = f"{sp_pact.get('emoji', '🩸')} {sp_pact['name']} ({p_hit}% • {' • '.join(toll_parts)}{overdraw_badge})"
                magic.append({
                    "label": p_lbl,
                    "stat": p_stat,
                    "requirement": 0,
                    "hit_chance": p_hit,
                    "mp_cost": 0,
                    "pip_cost": 0,
                    "is_ultimate": False,
                    "is_pact_skill": True,
                    "patron_id": patron_cg["patron_id"],
                    "patron_name": patron_cg["canonical_name"],
                    "contract_key": p_row.get("contract_key", ""),
                    "pact_tier": p_tier,
                    "pact_hp_cost": cost_info["hp_cost"],
                    "pact_credit_cost": cost_info["credit_cost"],
                    "pact_charges_remaining": cost_info["charges_remaining"],
                    "is_lethal_overdraw": cost_info["is_lethal_overdraw"],
                    "can_afford": cost_info["can_invoke"],
                    "blocked_reason": cost_info["blocked_reason"],
                    "spell_id": sp_pact["id"],
                    "choice_type": "MAGIC_SPELL",
                    "action_category": "magic",
                    "is_chain": p_ttype == "chain",
                    "discipline": p_disc,
                    "label_detail": sp_pact.get("description", ""),
                })
        except Exception:
            pass


    # 3. TACTICS & ENVIRONMENT CATEGORY
    tactics = []
    p_per = _get_stat_val(char, "PER")
    m_per = monster_stats.get("PER", 3)
    dc_per = calculate_opposed_dc(p_per, m_per, player_luk)
    pct_per = _dc_to_pct(dc_per)
    tactics.append({
        "label": f"👁️ Scan Weakpoint ({pct_per}% • PER)",
        "stat": "PER",
        "requirement": dc_per,
        "hit_chance": pct_per,
        "mp_cost": 0,
        "choice_type": "WEAKNESS_EXPLOIT",
        "action_category": "tactics"
    })

    p_str = _get_stat_val(char, "STR")
    m_agi = monster_stats.get("AGI", 3)
    dc_env = calculate_opposed_dc(p_str, m_agi, player_luk)
    pct_env = _dc_to_pct(dc_env)
    tactics.append({
        "label": f"🪑 Use Environment Hazard ({pct_env}% • STR)",
        "stat": "STR",
        "requirement": dc_env,
        "hit_chance": pct_env,
        "mp_cost": 0,
        "choice_type": "ENVIRONMENTAL_TRAP",
        "action_category": "tactics"
    })

    p_cha = _get_stat_val(char, "CHA")
    m_cha = monster_stats.get("CHA", 3)
    dc_cha = calculate_opposed_dc(p_cha, m_cha, player_luk)
    pct_cha = _dc_to_pct(dc_cha)
    tactics.append({
        "label": f"🗣️ Intimidate & Taunt ({pct_cha}% • CHA)",
        "stat": "CHA",
        "requirement": dc_cha,
        "hit_chance": pct_cha,
        "mp_cost": 0,
        "choice_type": "DIPLOMACY_TAUNT",
        "action_category": "tactics"
    })

    p_end = _get_stat_val(char, "END")
    m_str = monster_stats.get("STR", 3)
    dc_end = calculate_opposed_dc(p_end, m_str, player_luk)
    pct_end = _dc_to_pct(dc_end)
    tactics.append({
        "label": f"🛡️ Defensive Guard & Brace ({pct_end}% • END)",
        "stat": "END",
        "requirement": dc_end,
        "hit_chance": pct_end,
        "mp_cost": 0,
        "choice_type": "DEFENSIVE_GUARD",
        "action_category": "tactics"
    })

    # AGI Tactic: Vanish into Shadows (only if not already vanished)
    if not is_vanished:
        dc_vanish = calculate_opposed_dc(_get_stat_val(char, "AGI"), m_per, player_luk)
        pct_vanish = _dc_to_pct(dc_vanish)
        tactics.append({
            "label": f"💨 Vanish into Shadows ({pct_vanish}% • AGI)",
            "stat": "AGI",
            "requirement": dc_vanish,
            "hit_chance": pct_vanish,
            "mp_cost": 0,
            "choice_type": "STEALTH_VANISH",
            "action_category": "tactics",
            "label_detail": "Slip into shadows: sheds enemy aggro onto companions and primes Flanking Backstab (+50% dmg)"
        })

    _kin_match = None
    if is_anom_combat and active_pacts:
        try:
            from mechanics.magic.pacts import evaluate_kin_authority
            _kin_match = evaluate_kin_authority(active_pacts, monster, scenario_or_key=scenario or "anomalous_incursions")
            if _kin_match and _kin_match.get("matched"):
                monster["dossier_revealed"] = True
                if isinstance(monster.get("anomaly_blueprint"), dict):
                    monster["anomaly_blueprint"]["dossier_revealed"] = True
        except Exception:
            _kin_match = None

    # Non-Hostile Agitated Entity Containment Tactics (Persuade/Calm at any HP + Subdue at <= 35% HP)
    if monster.get("requires_non_lethal_subdue") or monster.get("is_anomalous_manifestation"):
        m_cur_hp = int(monster.get("hp", 10) or 10)
        m_max_hp = max(1, int(monster.get("max_hp", 40) or 40))
        sub_pct = float(monster.get("subdue_threshold_pct") or (0.50 if (not monster.get("requires_non_lethal_subdue") and str(monster.get("sapience") or "").lower() == "instinctual") else 0.35))
        persuade_dc = 6 if (m_cur_hp <= max(1, int(m_max_hp * 0.50)) or monster.get("taboo_exploited")) else 8
        persuade_pct = _dc_to_pct(persuade_dc)
        _mon_sap = str(monster.get("sapience") or "sapient").lower()
        _mon_bp = monster.get("anomaly_blueprint") if isinstance(monster.get("anomaly_blueprint"), dict) else {}
        _mon_dossier_rev = bool(monster.get("dossier_revealed") or _mon_bp.get("dossier_revealed"))
        _is_compulsive_rite = _mon_sap == "compulsive" and _mon_dossier_rev and not monster.get("requires_non_lethal_subdue")
        if monster.get("requires_non_lethal_subdue") or _mon_sap == "sapient" or _is_compulsive_rite: tactics.insert(0, {
            "label": (
                f"🗣️ Enact Counter-Rite / Calm {monster_name}"
                if _is_compulsive_rite
                else f"🗣️ Persuade / Calm {monster_name} (De-escalate)"
            ),
            "stat": "CHA",
            "requirement": persuade_dc,
            "hit_chance": persuade_pct,
            "mp_cost": 0,
            "choice_type": "DIPLOMACY_TAUNT",
            "action_category": "tactics",
            "intent": "anomalous_incursion_action",
            "incursion_action": "combat_persuade",
            "incursion_id": monster.get("incursion_id", ""),
            "quest_id": monster.get("linked_quest_id", ""),
            "label_detail": "Non-lethally calm and contain the agitated entity alive without dealing lethal damage",
        })
        is_breached_subdue = bool(monster.get("is_breached") or monster.get("taboo_exploited") or monster.get("taboo_seal_unlocked"))
        bp_mon = monster.get("anomaly_blueprint") if isinstance(monster.get("anomaly_blueprint"), dict) else {}
        taboo_mon = monster.get("taboo") if isinstance(monster.get("taboo"), dict) else (bp_mon.get("taboo") if isinstance(bp_mon.get("taboo"), dict) else {})
        if (
            taboo_mon
            and not monster.get("taboo_exploited")
            and (monster.get("dossier_revealed") or bp_mon.get("dossier_revealed"))
        ):
            tb_stats = [str(s).upper() for s in (taboo_mon.get("exploit_stats") or []) if s]
            tb_stat = tb_stats[0] if tb_stats else "INT"
            tb_dc = 6
            tactics.insert(0, {
                "label": f"🔓 Exploit Taboo: {taboo_mon.get('name') or 'Containment Protocol'} ({tb_stat})",
                "stat": tb_stat,
                "requirement": tb_dc,
                "hit_chance": _dc_to_pct(tb_dc),
                "mp_cost": 0,
                "is_taboo_exploit": True,
                "choice_type": "WEAKNESS_EXPLOIT",
                "action_category": "tactics",
                "intent": "anomalous_incursion_action",
                "incursion_action": "exploit_taboo",
                "incursion_id": monster.get("incursion_id", ""),
                "quest_id": monster.get("linked_quest_id", ""),
                "label_detail": str(taboo_mon.get("containment_protocol") or "Exploit verified taboo to unlock non-lethal containment"),
            })
        try:
            from mechanics.world.folklore.folklore_mechanics import find_matching_offering_in_inventory, get_enemy_tether_state
            ts_mon = get_enemy_tether_state(monster)
            if ts_mon and not ts_mon.get("sealed") and not monster.get("tether_sealed"):
                if (
                    monster.get("tether_reformed_once")
                    or ts_mon.get("reformed_once")
                    or monster.get("dossier_revealed")
                    or bp_mon.get("dossier_revealed")
                ):
                    vessel_nm = str(ts_mon.get("vessel_name") or "Binding Vessel")
                    sev_stat = str(ts_mon.get("sever_stat") or "INT")
                    tactics.insert(0, {
                        "label": f"🏺 Sever/Seal {vessel_nm} ({monster_name})",
                        "stat": sev_stat,
                        "requirement": 7,
                        "hit_chance": _dc_to_pct(7),
                        "mp_cost": 0,
                        "choice_type": "WEAKNESS_EXPLOIT",
                        "action_category": "tactics",
                        "intent": "anomalous_incursion_action",
                        "incursion_action": "sever_tether",
                        "incursion_id": monster.get("incursion_id", ""),
                        "quest_id": monster.get("linked_quest_id", ""),
                        "label_detail": f"Sever or seal {vessel_nm} so {monster_name} cannot reform at 1 HP",
                    })
            lead_uid_cg = char.get("user_id") if isinstance(char, dict) else None
            off_match = find_matching_offering_in_inventory(lead_uid_cg, bp_mon or monster) if lead_uid_cg else None
            if off_match:
                tactics.insert(0, {
                    "label": f"🎁 Folklore Counter-Rite: Present {off_match['item_name']} ({monster_name})",
                    "stat": "INT",
                    "requirement": 5,
                    "hit_chance": _dc_to_pct(5),
                    "mp_cost": 0,
                    "choice_type": "DIPLOMACY_TAUNT",
                    "action_category": "tactics",
                    "intent": "anomalous_incursion_action",
                    "incursion_action": "folklore_offering_rite",
                    "offering_item_name": off_match["item_name"],
                    "incursion_id": monster.get("incursion_id", ""),
                    "quest_id": monster.get("linked_quest_id", ""),
                    "label_detail": f"Present {off_match['item_name']} to appease and pacify {monster_name}",
                })
        except Exception:
            pass
        if m_cur_hp > 0 and (m_cur_hp <= max(1, int(m_max_hp * sub_pct)) or is_breached_subdue or m_cur_hp == 1):
            subdue_reason = "ANOMALY BREACHED!" if is_breached_subdue else "<= 35% HP"
            tactics.insert(0, {
                "label": f"🛡️ Subdue & Contain {monster_name}" + (" [BREACH OPEN]" if is_breached_subdue else ""),
                "stat": "FREE",
                "requirement": 0,
                "hit_chance": 100,
                "mp_cost": 0,
                "is_subdue_contain": True,
                "subdue_highlighted": True,
                "choice_type": "DEFENSIVE_GUARD",
                "action_category": "tactics",
                "intent": "anomalous_incursion_action",
                "incursion_action": "subdue",
                "incursion_id": monster.get("incursion_id", ""),
                "quest_id": monster.get("linked_quest_id", ""),
                "label_detail": f"Safely capture and seal the weakened entity ({subdue_reason}) alive",
            })

    if is_anom_combat:
        if _kin_match and _kin_match.get("matched") and not monster.get("is_pact_exorcism_boss") and not monster.get("sparring"):
            _kin_dc = 3
            _kin_pct = min(98, _dc_to_pct(_kin_dc) + 40)
            tactics.insert(0, {
                "label": f"👑 Invoke Patron Authority: Pacify {monster_name} ({_kin_pct}% • CHA)",
                "stat": "CHA",
                "requirement": _kin_dc,
                "hit_chance": _kin_pct,
                "mp_cost": 0,
                "choice_type": "DIPLOMACY_TAUNT",
                "action_category": "tactics",
                "intent": "anomalous_incursion_action",
                "incursion_action": "invoke_patron_authority",
                "incursion_id": monster.get("incursion_id", ""),
                "quest_id": monster.get("linked_quest_id", ""),
                "label_detail": f"Command {monster_name} to stand down via {_kin_match.get('patron_name', 'Patron')} Kin Authority (+40% Pacify & Dossier Unsealed)",
            })
        _surr_hp = int(monster.get("hp", 0) or 0)
        _surr_max = max(1, int(monster.get("max_hp", 100) or 100))
        _surr_bp = monster.get("anomaly_blueprint") if isinstance(monster.get("anomaly_blueprint"), dict) else {}
        _surr_sap = str(monster.get("sapience") or _surr_bp.get("sapience") or "").strip().lower()
        if (
            0 < _surr_hp <= max(1, int(_surr_max * 0.15))
            and (_surr_sap == "sapient" or bool(monster.get("codex_id") or _surr_bp.get("codex_id")))
            and not monster.get("is_pact_exorcism_boss")
            and not monster.get("sparring")
            and not monster.get("is_human_npc")
        ):
            tactics.insert(0, {
                "label": f"🩸 Accept Entity Covenant: Bind {monster_name} (Forfeit Bounty)",
                "stat": "FREE",
                "requirement": 0,
                "hit_chance": 100,
                "mp_cost": 0,
                "choice_type": "DIPLOMACY_TAUNT",
                "action_category": "tactics",
                "intent": "anomalous_incursion_action",
                "incursion_action": "accept_boss_pact_surrender",
                "incursion_id": monster.get("incursion_id", ""),
                "quest_id": monster.get("linked_quest_id", ""),
                "label_detail": f"Spare the critically weakened {monster_name} (<= 15% HP) to forge a Tier I Entity Contract immediately, forfeiting its kill bounty cash",
            })

    # 4. FLEE CATEGORY
    p_agi = _get_stat_val(char, "AGI")
    dc_flee = calculate_opposed_dc(p_agi, m_agi, player_luk)
    pct_flee = _dc_to_pct(dc_flee)
    flee_action = {
        "label": f"🏃 Disengage & Flee ({pct_flee}% • AGI)",
        "stat": "AGI",
        "requirement": dc_flee,
        "hit_chance": pct_flee,
        "mp_cost": 0,
        "choice_type": "EVADE_TACTICAL_FLEE",
        "action_category": "flee"
    }

    # Ensure all actions have target_entity, intent, sub_intent, and target_npc
    for act in attacks:
        if act:
            act.setdefault("intent", "general_action")
            act.setdefault("sub_intent", "combat_attack")
            act.setdefault("target_npc", monster_name)
            act.setdefault("target_entity", monster_name)
    for act in magic:
        if act:
            act.setdefault("intent", "general_action")
            act.setdefault("sub_intent", "combat_magic")
            act.setdefault("target_npc", monster_name)
            act.setdefault("target_entity", monster_name)
    for act in tactics:
        if act:
            act.setdefault("intent", "general_action")
            act.setdefault("sub_intent", "combat_tactic")
            act.setdefault("target_npc", monster_name)
            act.setdefault("target_entity", monster_name)
    if flee_action:
        flee_action.setdefault("intent", "movement")
        flee_action.setdefault("sub_intent", "combat_flee")
        flee_action.setdefault("target_npc", monster_name)
        flee_action.setdefault("target_entity", monster_name)

    return {
        "attacks": attacks,
        "magic": magic,
        "tactics": tactics,
        "flee": flee_action,
        "weapon_name": weapon_name,
        "combat_stance": combat_stance,
    }


def generate_procedural_scene_choices(scenario: str = "fantasy", location: str = "", char: dict = None) -> list[dict]:
    """Synthesizes 4 rich, distinct scenario-appropriate tactical choices
    when an LLM fails to return choices, ensuring no turn is left empty."""
    scen_key = str(scenario or "fantasy").lower()

    TEMPLATES = {
        "highschool": [
            ("INT", "Review student council records and notes for clues", 6),
            ("PER", "Search the surrounding area carefully for evidence", 5),
            ("CHA", "Initiate a conversation to learn more details", 5),
            ("AGI", "Check the hallway and monitor movement nearby", 4),
        ],
        "slice_of_life": [
            ("CHA", "Greet those nearby and strike up a casual conversation", 5),
            ("PER", "Take in the surroundings and notice subtle details", 4),
            ("INT", "Check your daily schedule and organize your tasks", 5),
            ("AGI", "Stroll through the area to see what is happening", 4),
        ],
        "cyberpunk": [
            ("INT", "Scan local datalinks and breach subnet security", 7),
            ("PER", "Inspect surveillance angles and optical feeds", 5),
            ("CHA", "Interrogate local contacts for actionable intel", 6),
            ("AGI", "Maneuver quietly into an advantageous position", 5),
        ],
        "fantasy": [
            ("INT", "Analyze ambient magical resonance in the room", 6),
            ("PER", "Search the chamber for hidden compartments or runes", 5),
            ("CHA", "Converse with companions to assess the next move", 5),
            ("STR", "Exert force to breach or test the heavy doorway", 6),
        ],
        "scifi": [
            ("INT", "Access the console terminal to run diagnostics", 6),
            ("PER", "Scan atmospheric readings and sensor arrays", 5),
            ("CHA", "Open comms channel to hail nearby entities", 5),
            ("AGI", "Reposition along the primary corridor defensively", 5),
        ],
        "steampunk": [
            ("INT", "Examine pressure gauges and pneumatic valves", 6),
            ("PER", "Investigate aetheric residue and steam vents", 5),
            ("CHA", "Negotiate with the station crew and tinkers", 5),
            ("AGI", "Navigate across the elevated catwalks and pipes", 5),
        ],
        "postapoc": [
            ("INT", "Examine old world blueprints and machinery", 6),
            ("PER", "Scout the ruins for salvageable supplies and tracks", 5),
            ("LUK", "Scavenge debris in search of useful tools", 4),
            ("AGI", "Move quietly across the rubble avoiding noise", 5),
        ],
    }

    norm_key = scen_key.replace("-", "_")
    options = None
    if any(k in norm_key for k in ("high_school", "highschool", "school", "academy")):
        options = TEMPLATES["highschool"]
    elif any(k in norm_key for k in ("slice_of_life", "sliceoflife", "sol")):
        options = TEMPLATES["slice_of_life"]
    elif any(k in norm_key for k in ("cyberpunk", "cyber")):
        options = TEMPLATES["cyberpunk"]
    elif any(k in norm_key for k in ("sci_fi", "scifi", "space")):
        options = TEMPLATES["scifi"]
    elif any(k in norm_key for k in ("steampunk", "steam")):
        options = TEMPLATES["steampunk"]
    elif any(k in norm_key for k in ("post_apoc", "postapoc", "apocalypse", "nuclear")):
        options = TEMPLATES["postapoc"]
    elif any(k in norm_key for k in ("fantasy", "isekai")):
        options = TEMPLATES["fantasy"]
    else:
        options = TEMPLATES.get(scen_key)
        if not options:
            for k in TEMPLATES:
                if k.replace("_", "") in norm_key.replace("_", ""):
                    options = TEMPLATES[k]
                    break
        if not options:
            options = TEMPLATES["fantasy"]

    choices = []
    for stat, label, req in options:
        intent = "investigate_clue" if stat in ("INT", "PER") else ("dialogue_init" if stat == "CHA" else "area_scout")
        choices.append({
            "label": label,
            "stat": stat,
            "requirement": req,
            "mp_cost": 0,
            "intent": intent,
            "sub_intent": "",
            "target_npc": "",
            "is_fallback": True,
        })
    return choices


def get_scenario_dialogue_fallbacks(
    partner_name: str,
    scenario: str = "fantasy",
    present_bystanders: list = None,
    location: str = "",
    char: dict = None,
    affinity_score: int = 0,
    relationship_track: str = "platonic",
    is_private_meetup: bool = False,
) -> list[dict]:
    """Generates rich, scenario-appropriate conversational and social interaction fallback choices
    addressing the active dialogue partner, present room bystanders, and immediate setting."""
    partner = str(partner_name or "your companion").strip()
    scen_key = str(scenario or "fantasy").lower().replace("-", "_")
    warm_social = bool(is_private_meetup or affinity_score >= 50 or str(relationship_track).lower() == "romantic")

    # 1. Partner-focused conversational templates per scenario genre (Stranger-safe by default)
    TEMPLATES = {
        "highschool": [
            (
                "CHA",
                f"Playfully comment on {partner}'s reaction and joke about the situation"
                if warm_social
                else f"Ask {partner} directly about their role on campus and current activities",
                6,
            ),
            ("INT", f"Ask {partner} about upcoming classes, homeroom duties, or campus rumors", 6),
            ("PER", f"Notice {partner}'s expression and ask what is on their mind", 5),
        ],
        "slice_of_life": [
            (
                "CHA",
                f"Share a lighthearted observation and tease {partner} casually"
                if warm_social
                else f"Ask {partner} politely about their routine around the neighborhood",
                5,
            ),
            ("INT", f"Ask {partner} about their schedule, plans, and what they are working on", 5),
            ("PER", f"Pay close attention to {partner}'s mood and ask how their day is going", 5),
        ],
        "cyberpunk": [
            (
                "CHA",
                f"Exchange street-smart banter and probe {partner} with casual swagger"
                if warm_social
                else f"Question {partner} directly about local crew activity and sector conditions",
                6,
            ),
            ("INT", f"Inquire into local network rumors, fixer jobs, and street alerts with {partner}", 6),
            ("PER", f"Read {partner}'s body language and gauge their nervous cyber-ticks", 5),
        ],
        "scifi": [
            (
                "CHA",
                f"Exchange casual banter over comms and compare notes with {partner}"
                if warm_social
                else f"Ask {partner} for a status update on their current assignment",
                5,
            ),
            ("INT", f"Query {partner} regarding sensor logs, sector news, and station diagnostics", 6),
            ("PER", f"Monitor {partner}'s vital telemetry and ask how they are holding up", 5),
        ],
        "steampunk": [
            (
                "CHA",
                f"Share a wry observation and converse casually with {partner}"
                if warm_social
                else f"Ask {partner} about their craft and current work in the district",
                5,
            ),
            ("INT", f"Inquire with {partner} about local inventor guilds, patents, and aetheric currents", 6),
            ("PER", f"Assess {partner}'s demeanor amidst the steam pressure and machinery hum", 5),
        ],
        "postapoc": [
            (
                "CHA",
                f"Share a brief bit of dry wasteland humor with {partner}"
                if warm_social
                else f"Ask {partner} directly about settlement conditions and patrol status",
                5,
            ),
            ("INT", f"Inquire into supply routes, safe havens, and local scav reports with {partner}", 6),
            ("PER", f"Gauge {partner}'s fatigue and check if they have spotted any threats", 5),
        ],
        "fantasy": [
            (
                "CHA",
                f"Share friendly banter and discuss the journey with {partner}"
                if warm_social
                else f"Ask {partner} about recent bounties, travelers, and trouble along the road",
                5,
            ),
            ("INT", f"Inquire into local lore, guild contracts, and background details with {partner}", 6),
            ("PER", f"Observe {partner}'s demeanor and assess their readiness for what lies ahead", 5),
        ],
    }

    if any(k in scen_key for k in ("high_school", "highschool", "school", "academy")):
        options = TEMPLATES["highschool"]
    elif any(k in scen_key for k in ("slice_of_life", "sliceoflife", "sol")):
        options = TEMPLATES["slice_of_life"]
    elif any(k in scen_key for k in ("cyberpunk", "cyber")):
        options = TEMPLATES["cyberpunk"]
    elif any(k in scen_key for k in ("sci_fi", "scifi", "space")):
        options = TEMPLATES["scifi"]
    elif any(k in scen_key for k in ("steampunk", "steam")):
        options = TEMPLATES["steampunk"]
    elif any(k in scen_key for k in ("post_apoc", "postapoc", "apocalypse", "nuclear")):
        options = TEMPLATES["postapoc"]
    else:
        options = TEMPLATES.get(scen_key, TEMPLATES["fantasy"])

    choices = []
    for stat, label, req in options:
        choices.append({
            "label": label,
            "stat": stat,
            "requirement": req,
            "mp_cost": 0,
            "intent": "dialogue_init",
            "sub_intent": "",
            "target_npc": partner,
            "is_fallback": False,
            "_deterministic_supplement": True,
        })

    # 2. Add lightweight engagement options with other present room bystanders if available
    if present_bystanders and isinstance(present_bystanders, list):
        import game_engine
        added_bystanders = 0
        for b in present_bystanders:
            b_name = game_engine._get_npc_name(b) if hasattr(game_engine, "_get_npc_name") else (b.get("name") if isinstance(b, dict) else str(b))
            if not b_name or b_name.lower() in ("none", partner.lower()):
                continue
            b_role = (b.get("role") if isinstance(b, dict) else "") or ""
            b_role_low = b_role.lower()

            if any(k in scen_key for k in ("high_school", "highschool", "school", "academy")):
                if any(cr in b_role_low for cr in ("rep", "council", "president", "lead")):
                    b_label = f"Approach {b_name} ({b_role}) to check morning announcements or roll call"
                    b_stat = "INT"
                    b_req = 6
                else:
                    b_label = f"Wave over to {b_name} and greet them before the bell rings"
                    b_stat = "CHA"
                    b_req = 5
            elif any(k in scen_key for k in ("slice_of_life", "sliceoflife", "sol")):
                b_label = f"Give a friendly wave to {b_name} and see how they are doing"
                b_stat = "CHA"
                b_req = 5
            elif any(k in scen_key for k in ("cyberpunk", "cyber")):
                b_label = f"Nod in {b_name}'s direction and assess what angle they are working"
                b_stat = "PER"
                b_req = 5
            else:
                b_label = f"Acknowledge {b_name} nearby with a respectful nod and casual greeting"
                b_stat = "CHA"
                b_req = 5

            choices.append({
                "label": b_label,
                "stat": b_stat,
                "requirement": b_req,
                "mp_cost": 0,
                "intent": "dialogue_init",
                "sub_intent": "",
                "target_npc": b_name,
                "is_fallback": False,
                "_deterministic_supplement": True,
            })
            added_bystanders += 1
            if added_bystanders >= 2:
                break

    # 3. Ambient room/desk activity fallback if location indicates a homeroom / study desk / room
    loc_low = str(location or "").lower()
    if any(k in scen_key for k in ("high_school", "highschool", "school", "academy")):
        if "desk" in loc_low or "room 201" in loc_low or "homeroom" in loc_low or "classroom" in loc_low:
            choices.append({
                "label": "Take your seat at your desk and organize your study materials",
                "stat": "PER",
                "requirement": 5,
                "mp_cost": 0,
                "intent": "general_action",
                "sub_intent": "",
                "target_npc": "",
                "is_fallback": False,
                "_deterministic_supplement": True,
            })

    return choices

