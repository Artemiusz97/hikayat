from __future__ import annotations
"""
Combat formulas, DC calculation, damage modifiers, and status effect logic.
"""
from typing import Any, Mapping, Optional, Union
import random

def calculate_opposed_dc(player_stat_val: int, enemy_stat_val: int, player_luk: int = 5) -> int:
    """Calculates dynamic DC requirement (2-12) based on Player Stat vs Enemy Stat."""
    luk_bonus = max(0, (player_luk - 5) // 2)
    diff = enemy_stat_val - player_stat_val
    base_dc = 6 + diff - luk_bonus
    return max(2, min(12, base_dc))


def compute_hit_chance(
    attacker_acc: float,
    defender_eva: float,
    *,
    stance_acc_mod: float = 0.0,
    cover_eva_delta: float = 0.0,
    status_acc_bonus: float = 0.0,
    auto_hit: bool = False,
) -> int:
    """Compute unified combat hit chance clamped to [15, 95], or 100 when auto_hit is True."""
    if auto_hit:
        return 100
    raw = 20.0 + float(attacker_acc) - float(defender_eva) + float(stance_acc_mod) + float(cover_eva_delta) + float(status_acc_bonus)
    return max(15, min(95, int(round(raw))))


def compute_crit_chance(
    attacker_luk: int,
    *,
    weapon_crit_bonus: float = 0.0,
    status_crit_bonus: float = 0.0,
) -> int:
    """Compute unified combat crit chance clamped to [5, 50]."""
    raw = 5.0 + float(attacker_luk) * 1.5 + float(weapon_crit_bonus) + float(status_crit_bonus)
    return max(5, min(50, int(round(raw))))


def resolve_attack_roll(
    hit_chance: int,
    crit_chance: int,
    *,
    rng: random.Random | None = None,
    auto_hit: bool = False,
) -> dict[str, Any]:
    """Resolve a two-stage attack roll (hit/crit_fail check, then separate crit check on hit)."""
    _rng = rng if rng is not None else random
    eff_hit = 100 if auto_hit else max(0, min(100, int(hit_chance)))
    eff_crit = max(0, min(100, int(crit_chance)))
    if auto_hit:
        roll = 1
        hit = True
    else:
        roll = int(_rng.randint(1, 100))
        if roll >= 96:
            return {
                "tier": "crit_fail",
                "hit": False,
                "roll": roll,
                "crit_roll": None,
                "hit_chance": eff_hit,
                "crit_chance": eff_crit,
            }
        if roll > eff_hit:
            return {
                "tier": "fail",
                "hit": False,
                "roll": roll,
                "crit_roll": None,
                "hit_chance": eff_hit,
                "crit_chance": eff_crit,
            }
        hit = True
    crit_roll = int(_rng.randint(1, 100))
    tier = "crit_success" if crit_roll <= eff_crit else "success"
    return {
        "tier": tier,
        "hit": hit,
        "roll": roll,
        "crit_roll": crit_roll,
        "hit_chance": eff_hit,
        "crit_chance": eff_crit,
    }

TYPE_AFFINITIES: dict[str, dict[str, float]] = {
    "slash": {
        "plate": 0.70, "chainmail": 0.70, "ceramic": 0.75, "composite": 0.75,
        "magic_robe": 1.30, "unarmored": 1.30, "clothes": 1.30, "leather": 1.00, "kevlar": 1.00
    },
    "thrust": {
        "chainmail": 1.30, "leather": 1.15, "plate": 0.80, "composite": 0.80,
        "magic_robe": 1.20, "unarmored": 1.20, "clothes": 1.20, "ceramic": 0.85
    },
    "hack": {
        "plate": 1.20, "chainmail": 1.30, "leather": 1.10, "composite": 1.10,
        "magic_robe": 1.15, "unarmored": 1.20, "clothes": 1.20
    },
    "blunt": {
        "plate": 1.20, "chainmail": 1.30, "ceramic": 1.25, "composite": 1.15,
        "magic_robe": 1.00, "unarmored": 1.10, "clothes": 1.10, "leather": 1.10
    },
    "ranged": {
        "kevlar": 0.70, "plate": 0.75, "composite": 0.70,
        "magic_robe": 1.30, "unarmored": 1.30, "clothes": 1.30, "chainmail": 0.80, "leather": 0.90
    },
    "explosive": {
        "power_armor": 0.80, "composite": 0.75, "unarmored": 1.40,
        "magic_robe": 1.40, "clothes": 1.40, "leather": 1.25
    },
    "magical": {
        "magic_robe": 0.60, "leather": 1.00, "chainmail": 1.00, "plate": 1.10, "unarmored": 1.20
    },
    "shock": {
        "plate": 1.40, "chainmail": 1.30, "magic_robe": 0.60, "power_armor": 1.30, "unarmored": 1.10
    },
    "lightning": {
        "plate": 1.40, "chainmail": 1.30, "magic_robe": 0.60, "power_armor": 1.30, "unarmored": 1.10
    },
    "fire": {
        "leather": 1.25, "magic_robe": 0.60, "unarmored": 1.30, "clothes": 1.30, "plate": 0.90
    },
    "ice": {
        "leather": 0.85, "magic_robe": 0.65, "plate": 1.20, "unarmored": 1.20
    },
    "water": {
        "magic_robe": 0.70, "plate": 1.10, "unarmored": 1.10
    },
    "earth": {
        "magic_robe": 1.10, "plate": 0.80, "chainmail": 0.90, "unarmored": 1.20
    },
    "wind": {
        "magic_robe": 0.70, "plate": 0.80, "leather": 1.10, "unarmored": 1.20
    },
    "poison": {
        "plate": 0.70, "power_armor": 0.50, "unarmored": 1.40, "clothes": 1.40, "magic_robe": 1.00
    },
    "holy": {
        "magic_robe": 0.60, "unarmored": 1.10, "plate": 0.90
    },
    "dark": {
        "magic_robe": 0.60, "plate": 1.20, "unarmored": 1.20
    },
    "energy": {
        "power_armor": 0.80, "composite": 0.80, "magic_robe": 0.70, "ceramic": 0.80
    },
    "electric": {
        "plate": 1.40, "chainmail": 1.30, "magic_robe": 0.60, "power_armor": 1.30, "unarmored": 1.10
    },
    "bio": {
        "plate": 0.70, "power_armor": 0.50, "unarmored": 1.40, "clothes": 1.40, "magic_robe": 1.00
    },
    "aether": {
        "magic_robe": 0.85, "plate": 1.15, "power_armor": 1.15, "unarmored": 1.15
    }
}

DAMAGE_TYPE_ALIASES: dict[str, set[str]] = {
    "slash": {"slash", "slashing", "hack"},
    "slashing": {"slash", "slashing", "hack"},
    "hack": {"slash", "slashing", "hack"},
    "thrust": {"thrust", "pierce", "piercing", "stabbing"},
    "pierce": {"thrust", "pierce", "piercing", "stabbing"},
    "piercing": {"thrust", "pierce", "piercing", "stabbing"},
    "stabbing": {"thrust", "pierce", "piercing", "stabbing"},
    "blunt": {"blunt", "strike", "crush", "crushing", "slam", "bludgeoning"},
    "bludgeoning": {"blunt", "strike", "crush", "crushing", "slam", "bludgeoning"},
    "ranged": {"ranged", "ballistic", "shot", "bullet", "arrow"},
    "ballistic": {"ranged", "ballistic", "shot", "bullet", "arrow"},
    "fire": {"fire", "flame", "burn", "heat"},
    "ice": {"ice", "cold", "frost", "chill"},
    "cold": {"ice", "cold", "frost", "chill"},
    "frost": {"ice", "cold", "frost", "chill"},
    "shock": {"shock", "lightning", "electric", "electricity"},
    "lightning": {"shock", "lightning", "electric", "electricity"},
    "electric": {"shock", "lightning", "electric", "electricity"},
    "bio": {"bio", "poison", "toxic", "venom", "acid", "corrosive"},
    "poison": {"bio", "poison", "toxic", "venom", "acid", "corrosive"},
    "acid": {"bio", "poison", "toxic", "venom", "acid", "corrosive"},
    "aether": {"aether", "hume", "rift"},
    "holy": {"holy", "radiant", "divine", "sacred"},
    "dark": {"dark", "shadow", "necrotic", "void", "evil"},
    "energy": {"energy", "plasma", "laser"},
    "water": {"water", "aqua", "hydro", "tidal", "ocean", "torrent", "rain"},
    "aqua": {"water", "aqua", "hydro", "tidal", "ocean", "torrent", "rain"},
    "earth": {"earth", "stone", "rock", "terra", "geomantic", "boulder", "ground"},
    "stone": {"earth", "stone", "rock", "terra", "geomantic", "boulder", "ground"},
    "terra": {"earth", "stone", "rock", "terra", "geomantic", "boulder", "ground"},
    "wind": {"wind", "air", "gale", "tempest", "aero", "zephyr", "cyclone", "breeze"},
    "air": {"wind", "air", "gale", "tempest", "aero", "zephyr", "cyclone", "breeze"},
    "gale": {"wind", "air", "gale", "tempest", "aero", "zephyr", "cyclone", "breeze"},
    "physical": {"physical"},
    "magical": {"magical", "arcane", "sorcery"}
}

def get_damage_type_aliases(dmg_type: str) -> set[str]:
    """Returns a set of canonical and equivalent damage/attack type names."""
    if not dmg_type:
        return set()
    dt = str(dmg_type).strip().lower()
    return DAMAGE_TYPE_ALIASES.get(dt, {dt})

def matches_damage_type(tag_list: list, *incoming_types: str) -> bool:
    """Checks if any incoming damage/attack type matches any tag in tag_list, accounting for aliases."""
    if not tag_list:
        return False
    target_tags = {str(t).strip().lower() for t in tag_list if t}
    for inc in incoming_types:
        if not inc:
            continue
        aliases = get_damage_type_aliases(inc)
        if target_tags & aliases:
            return True
    return False


def get_attack_type_multiplier(attack_types: list[str], armor_meta: dict) -> float:
    """Calculates tactical matchup multiplier for physical attack types (slash, thrust, blunt, ranged) vs armor."""
    armor_type = armor_meta.get("armor_type", "medium").lower()
    mults = []
    for atk_t in attack_types:
        atk_key = atk_t.lower()
        if atk_key in TYPE_AFFINITIES and armor_type in TYPE_AFFINITIES[atk_key]:
            mults.append(TYPE_AFFINITIES[atk_key][armor_type])
    return (sum(mults) / len(mults)) if mults else 1.0


_SEASONAL_CANONICAL_ELEMENTS: dict[str, str] = {
    "fire": "fire", "flame": "fire", "burn": "fire", "heat": "fire",
    "water": "water", "aqua": "water", "hydro": "water", "tidal": "water", "ocean": "water", "torrent": "water", "rain": "water",
    "ice": "ice", "cold": "ice", "frost": "ice", "chill": "ice",
    "electric": "electric", "electricity": "electric", "shock": "electric", "lightning": "electric",
    "wind": "wind", "air": "wind", "gale": "wind", "tempest": "wind", "aero": "wind", "zephyr": "wind", "cyclone": "wind", "breeze": "wind",
    "earth": "earth", "stone": "earth", "rock": "earth", "terra": "earth", "geomantic": "earth", "boulder": "earth", "ground": "earth",
    "bio": "bio", "poison": "bio", "toxic": "bio", "venom": "bio", "acid": "bio", "corrosive": "bio",
    "aether": "aether", "hume": "aether", "rift": "aether",
}


def is_combat_target_wet(target_obj: Optional[Mapping[str, Any]], ctx: Optional[Mapping[str, Any]]) -> bool:
    """Return True if target combatant is wet via state, status effect, or unprotected rain exposure."""
    if isinstance(target_obj, Mapping):
        if target_obj.get("is_wet"):
            return True
        for st in target_obj.get("status_effects") or ():
            s_low = (
                str(st.get("name") or "").lower()
                if isinstance(st, Mapping)
                else str(st or "").lower()
            )
            if any(k in s_low for k in ("soaked", "drenched", "wet")):
                return True

    sess = (ctx or {}).get("session") if isinstance(ctx, Mapping) else None
    if isinstance(target_obj, Mapping) and isinstance(sess, Mapping):
        phys = sess.get("physical_state")
        actors = phys.get("actors") if isinstance(phys, Mapping) else None
        if isinstance(actors, Mapping):
            t_name = str(target_obj.get("name") or target_obj.get("character_name") or "").strip()
            if t_name:
                from mechanics.characters.physical_state import match_actor_key

                mk = match_actor_key(t_name, dict(actors))
                if mk in actors and isinstance(actors[mk], Mapping) and "is_wet" in actors[mk]:
                    return bool(actors[mk].get("is_wet"))

    mods = (ctx or {}).get("seasonal_combat_modifiers") if isinstance(ctx, Mapping) else None
    if not (isinstance(mods, Mapping) and mods.get("is_active") and mods.get("weather_applies_wet")):
        return False

    if isinstance(target_obj, Mapping):
        if target_obj.get("is_wet") is False:
            return False
        from mechanics.world.calendar import inspect_actor_weather_readiness

        t_rd = inspect_actor_weather_readiness(
            target_obj.get("equipped") or target_obj.get("equipment") or (),
            target_obj.get("inventory") or target_obj.get("inventory_items") or (),
            target_obj.get("physical_state") if isinstance(target_obj.get("physical_state"), Mapping) else None,
        )
        if t_rd.get("rainproof") or t_rd.get("has_umbrella") or t_rd.get("rad_sealed"):
            return False
    return True


def get_seasonal_weather_damage_mult(
    damage_type: str,
    seasonal_combat_mods: Optional[Mapping[str, Any]],
    *,
    target_is_wet: bool = False,
) -> float:
    """Resolve symmetric weather/site elemental multiplier and wet-target electric boost."""
    if not isinstance(seasonal_combat_mods, Mapping):
        return 1.0
    suppressed = str(seasonal_combat_mods.get("suppressed_reason") or "").strip()
    if suppressed in ("non_combat", "stasis"):
        return 1.0
    raw_dt = str(damage_type or "").strip().lower()
    if not raw_dt:
        return 1.0
    canon_el = _SEASONAL_CANONICAL_ELEMENTS.get(raw_dt, raw_dt)
    dmg_mults = seasonal_combat_mods.get("element_damage_mults")
    mult = 1.0
    if isinstance(dmg_mults, Mapping):
        try:
            mult = float(dmg_mults.get(canon_el, 1.0) or 1.0)
        except (TypeError, ValueError):
            mult = 1.0
    if canon_el == "electric" and target_is_wet and bool(seasonal_combat_mods.get("is_active")):
        wet_mult = seasonal_combat_mods.get("wet_electric_damage_mult_if_wet")
        if wet_mult is None or float(wet_mult or 1.0) <= 1.0:
            wet_mult = seasonal_combat_mods.get("wet_electric_damage_mult", 1.0)
        try:
            mult *= max(1.0, float(wet_mult or 1.0))
        except (TypeError, ValueError):
            pass
    return round(max(0.5, min(2.0, mult)), 4)


def get_elemental_multiplier(
    damage_types: dict[str, float],
    armor_meta: dict,
    defender_attrs: Optional[dict] = None
) -> float:
    """
    Returns the TYPE_AFFINITIES matchup multiplier for elemental/energy vs armor class.

    NOTE: Resistance (DR%) from *_res affixes is no longer applied here.
    It is now consumed in the unified FNV DR→DT→Floor pipeline inside _apply_dt().
    This function only returns the base affinity multiplier (e.g. shock vs plate = 1.4×).
    """
    armor_type = armor_meta.get("armor_type", "medium").lower() if armor_meta else "medium"
    mults = []
    for dmg_t in damage_types:
        dmg_key = dmg_t.lower()
        base_m = TYPE_AFFINITIES.get(dmg_key, {}).get(armor_type, 1.0)
        mults.append(base_m)
    return (sum(mults) / len(mults)) if mults else 1.0



def _resolve_base_weapon_ap(weapon_meta: Mapping[str, Any]) -> float:
    """Resolve weapon base armor penetration with archetype fallback for legacy items."""
    if "armor_penetration" in weapon_meta and weapon_meta.get("armor_penetration") is not None:
        return float(weapon_meta.get("armor_penetration") or 0.0)
    if "armor_piercing" in weapon_meta and weapon_meta.get("armor_piercing") is not None:
        return float(weapon_meta.get("armor_piercing") or 0.0)
    stat_mods = weapon_meta.get("stat_modifiers")
    if isinstance(stat_mods, Mapping) and stat_mods.get("armor_penetration") is not None:
        return float(stat_mods.get("armor_penetration") or 0.0)
    arch = str(weapon_meta.get("archetype") or "").strip().lower()
    if arch:
        from mechanics.items.weapons import WEAPON_ARCHETYPES
        arch_data = WEAPON_ARCHETYPES.get(arch)
        if arch_data:
            return float(arch_data.get("armor_penetration", 0.0) or 0.0)
    return 0.0


def try_inflict_status(
    target: dict,
    target_attrs: dict,
    status_str: Union[str, dict],
    combat_log: Optional[list] = None,
    rng: Optional[random.Random] = None,
) -> bool:
    """Inflicts a status effect on the target, checking for defensive gear tag immunities
    (e.g. Hazmat / gas_mask repelling toxic, corrosive, acid, poison, or radiation hazards).
    Supports both legacy strings and structured StatusEffectInstance dicts with stacking rules.
    Returns True if applied, False if repelled.
    """
    from .status_effects import apply_status_effect
    return apply_status_effect(target, status_str, target_attrs=target_attrs, combat_log=combat_log, rng=rng)


def hydrate_enemy_dt_attrs(
    enemy_attrs: dict[str, Any],
    enemy_armor: Mapping[str, Any],
) -> dict[str, Any]:
    """Hydrate enemy defender_attrs with armor-profile DT before calculate_tactical_damage."""
    enemy_attrs["base_dt"] = int(enemy_armor.get("base_dt", 0) or 0)
    raw_type_dt = enemy_armor.get("type_dt")
    enemy_attrs["type_dt"] = dict(raw_type_dt) if isinstance(raw_type_dt, Mapping) else {}
    return enemy_attrs


def calculate_tactical_damage(
    attacker_attrs: dict,
    defender_attrs: dict,
    weapon_meta: dict,
    armor_meta: dict,
    tier: str = "success",
    attacker_level: int = 1,
    defender_max_hp: int = 100,
    is_enemy_attacker: bool = False,
    attack_type: Optional[str] = None,
    stance: Optional[str] = None,
    seasonal_combat_mods: Optional[Mapping[str, Any]] = None,
    target_is_wet: bool = False,
) -> dict:
    """
    Unified 4-Phase Combat Resolution:
    1. Hit Check & Tier Scaling
    2. Shield Block Check
    3. Core ATK vs DEF & MATK vs MDEF base calculation
    4. Tactical Type Matchup (Attack Types vs Armor Class)
    5. Armor Penetration & Reactive Tag Synergies
    """
    if tier in ("crit_fail", "fail", "failure"):
        return {"damage": 0, "base_damage": 0, "blocked": False, "hit": False, "matchup_mult": 1.0, "details": "Miss"}

    attacker_level = int(attacker_level or 1)

    atk = attacker_attrs.get("atk", 22)
    matk = attacker_attrs.get("matk", 22)
    def_ = defender_attrs.get("def", 22)
    mdef = defender_attrs.get("mdef", 22)
    block_chance = defender_attrs.get("block_chance", 0)

    # Collect tags from attacker and defender
    attacker_tags = set(attacker_attrs.get("tags", [])) | set(attacker_attrs.get("gear_tags", []))
    defender_tags = set(defender_attrs.get("tags", [])) | set(defender_attrs.get("gear_tags", []))
    w_tags = weapon_meta.get("tags", {})
    if isinstance(w_tags, dict):
        for v in w_tags.values():
            if isinstance(v, list):
                for x in v: attacker_tags.add(str(x).lower())
            elif isinstance(v, str):
                attacker_tags.add(v.lower())
    elif isinstance(w_tags, list):
        for x in w_tags: attacker_tags.add(str(x).lower())
    for t in weapon_meta.get("special_traits", []):
        attacker_tags.add(str(t).lower())

    # Tag Synergy: Precision / Optics (negates enemy evasion buffs, reduces glancing penalty)
    has_precision = any(t in attacker_tags for t in ("precision", "optics", "hud", "smart_link"))

    # Resolve active attack profile
    profiles = weapon_meta.get("attack_profiles") or {}
    all_attack_types = weapon_meta.get("attack_types", ["slash"])
    active_type = attack_type if attack_type in all_attack_types else (all_attack_types[0] if all_attack_types else "slash")
    
    profile = profiles.get(active_type)
    if profile:
        chosen_dmg_type = profile.get("damage_type", "physical")
        profile_mult = profile.get("multiplier", 1.0)
    else:
        chosen_dmg_type = list(weapon_meta.get("damage_types", {"physical": 1.0}).keys())[0]
        profile_mult = weapon_meta.get("multiplier", 1.0)

    # Tag Synergy: Brawler / Unarmed (+25% strike damage with fist/wraps/unarmed)
    w_arch = str(weapon_meta.get("archetype", "")).lower()
    is_unarmed_weapon = w_arch in ("unarmed", "fists", "cloth_wraps", "brass_knuckles", "fist") or "unarmed" in attacker_tags
    has_brawler = "brawler" in attacker_tags
    brawler_synergy_active = False
    if is_unarmed_weapon and has_brawler:
        profile_mult *= 1.25
        brawler_synergy_active = True

    is_magical = chosen_dmg_type in (
        "magical", "energy", "fire", "shock", "electric", "ice",
        "holy", "dark", "poison", "bio", "acid", "water", "earth", "wind", "aether",
    )
    phys_mult = get_attack_type_multiplier([active_type], armor_meta)
    elem_mult = get_elemental_multiplier({chosen_dmg_type: 1.0}, armor_meta, defender_attrs)

    target_immunities = defender_attrs.get("immunities", [])
    target_resistances = defender_attrs.get("resistances", [])
    target_weaknesses = defender_attrs.get("weaknesses", [])

    # Check for elemental conversion or Anomalous elemental weapon channel early
    convert_pct = float(weapon_meta.get("elem_convert_pct", 0.0))
    convert_type = weapon_meta.get("elem_convert_type")
    if convert_pct <= 0:
        stat_mods = weapon_meta.get("stat_modifiers", {})
        for sm_k, sm_v in stat_mods.items():
            if sm_k.endswith("_convert") and float(sm_v) > 0:
                convert_type = sm_k.split("_")[0]
                convert_pct = float(sm_v)
                break
    anom_w_elem = str(weapon_meta.get("anomalous_element") or "").strip().lower()
    if anom_w_elem and anom_w_elem not in ("physical", "ballistic", "none") and convert_pct <= 0 and not is_magical:
        convert_type = anom_w_elem
        convert_pct = 0.65

    is_non_corporeal = (
        str(defender_attrs.get("physicality") or "").strip().lower() == "non_corporeal"
        or "non_corporeal" in defender_tags
    )
    has_non_phys_conv = bool(
        convert_pct > 0
        and convert_type
        and str(convert_type).lower() not in ("physical", "ballistic", "ranged", "slash", "slashing", "hack", "thrust", "pierce", "piercing", "stabbing", "blunt", "bludgeoning")
    )

    match_swing_type = "" if is_magical else active_type
    phys_portion_immune = False
    elem_portion_immune = False
    if has_non_phys_conv and not is_magical:
        phys_portion_immune = bool(
            is_non_corporeal
            or convert_pct >= 1.0
            or matches_damage_type(target_immunities, chosen_dmg_type, match_swing_type)
        )
        elem_portion_immune = bool(matches_damage_type(target_immunities, str(convert_type)))
        is_immune = elem_portion_immune if convert_pct >= 1.0 else (phys_portion_immune and elem_portion_immune)
    elif is_non_corporeal and not is_magical:
        is_immune = True
    else:
        is_immune = matches_damage_type(target_immunities, chosen_dmg_type, match_swing_type)

    if matches_damage_type(target_resistances, chosen_dmg_type, match_swing_type):
        phys_mult *= 0.5
        elem_mult *= 0.5
    if matches_damage_type(target_weaknesses, chosen_dmg_type, match_swing_type):
        phys_mult *= 1.5
        elem_mult *= 1.5

    # Elemental Amplification from Anomalous Wearable Passives
    attacker_elem_amp: dict = attacker_attrs.get("elemental_amp") or {}
    if isinstance(attacker_elem_amp, dict) and attacker_elem_amp:
        for amp_k, amp_v in attacker_elem_amp.items():
            if matches_damage_type([amp_k], chosen_dmg_type):
                elem_mult *= (1.0 + max(0.0, float(amp_v or 0.0)))

    eff_seasonal_mods = (
        seasonal_combat_mods
        if isinstance(seasonal_combat_mods, Mapping)
        else attacker_attrs.get("_seasonal_combat_mods")
    )
    if isinstance(eff_seasonal_mods, Mapping):
        w_mult = get_seasonal_weather_damage_mult(
            chosen_dmg_type,
            eff_seasonal_mods,
            target_is_wet=bool(target_is_wet or defender_attrs.get("is_wet")),
        )
        if is_magical:
            elem_mult *= w_mult
        elif w_mult != 1.0 and str(chosen_dmg_type).lower() not in (
            "physical", "ballistic", "ranged", "slash", "slashing",
            "hack", "thrust", "pierce", "piercing", "stabbing", "blunt", "bludgeoning",
        ):
            phys_mult *= w_mult

    # Projectile type resolution
    all_attack_types_low = [str(t or "").strip().lower() for t in (all_attack_types or ())]
    proj_type = (
        weapon_meta.get("projectile_type")
        if (active_type == "ranged" or (active_type is None and "ranged" in all_attack_types_low))
        else None
    )

    # FNV Damage Threshold Resolution (from aggregated defender_attrs; fallback to armor_meta only for legacy callers)
    base_dt = int(defender_attrs["base_dt"]) if "base_dt" in defender_attrs else int(armor_meta.get("base_dt", 0) or 0)
    type_dt_map = (
        defender_attrs["type_dt"]
        if "type_dt" in defender_attrs and isinstance(defender_attrs["type_dt"], dict)
        else (armor_meta.get("type_dt") or {})
    )

    # Pull innate DT and DR values from defender attributes
    innate_phys_dt = defender_attrs.get("innate_phys_dt", 0)
    innate_magic_dt = defender_attrs.get("innate_magic_dt", 0)
    innate_magic_dr = defender_attrs.get("innate_magic_dr", 0.0)
    gear_dr: dict = defender_attrs.get("gear_dr", {})

    def _apply_dt(
        raw: float,
        damage_type: str,
        active_proj: Optional[str] = None,
        dt_scale: float = 1.0,
    ) -> tuple[float, bool]:
        """
        Unified FNV DR → DT → Floor pipeline with Armor Penetration.
        Armor Penetration is strictly capped at 75% maximum (0.75).
        """
        # Step 1: Resolve total DR for this damage channel
        is_elem = damage_type in (
            "magical", "fire", "shock", "electric", "ice", "poison", "bio",
            "holy", "dark", "energy", "acid", "water", "earth", "wind", "aether",
        )
        if is_elem:
            ch_gear_dr = gear_dr.get(damage_type, 0.0)
            total_dr = max(-0.25, min(0.85, ch_gear_dr + innate_magic_dr))
        else:
            ch_gear_dr = gear_dr.get(damage_type, gear_dr.get("physical", 0.0))
            total_dr = max(-0.25, min(0.85, ch_gear_dr))
        damage_after_dr = raw * (1.0 - total_dr)

        # Step 2: Resolve effective DT (gear armor + innate SPECIAL)
        if active_proj and active_proj in type_dt_map:
            gear_dt = type_dt_map[active_proj]
        else:
            gear_dt = type_dt_map.get(damage_type, base_dt)

        if is_elem:
            effective_dt = (gear_dt + innate_magic_dt) * dt_scale
        else:
            effective_dt = (gear_dt + innate_phys_dt) * dt_scale

        # Armor Penetration resolution (strictly capped at 75% max = 0.75)
        raw_ap = _resolve_base_weapon_ap(weapon_meta)
        if not is_enemy_attacker:
            raw_ap += float(attacker_attrs.get("style_ap_bonus", 0.0) or 0.0)
        ap_ratio = min(0.75, max(0.0, raw_ap))
        if ap_ratio > 0:
            effective_dt = max(0.0, effective_dt * (1.0 - ap_ratio))

        # Step 3: Apply DT with bleed-through floor (30% if precision, 20% standard)
        penetrating = damage_after_dr - effective_dt
        floor_damage = raw * (0.30 if has_precision else 0.20)
        is_glancing = penetrating <= floor_damage
        return max(floor_damage, penetrating), is_glancing

    is_ambush = False
    is_backstab = False
    is_versatile_2h = False
    is_dual_wield = False

    def _resolve_converted_elem_mult(conv_type: str) -> float:
        mult = get_elemental_multiplier({conv_type: 1.0}, armor_meta, defender_attrs)
        if matches_damage_type(target_resistances, conv_type):
            mult *= 0.5
        if matches_damage_type(target_weaknesses, conv_type):
            mult *= 1.5
        if isinstance(attacker_elem_amp, dict):
            for amp_k, amp_v in attacker_elem_amp.items():
                if matches_damage_type([amp_k], conv_type):
                    mult *= (1.0 + max(0.0, float(amp_v or 0.0)))
        if isinstance(eff_seasonal_mods, Mapping):
            mult *= get_seasonal_weather_damage_mult(
                conv_type,
                eff_seasonal_mods,
                target_is_wet=bool(target_is_wet or defender_attrs.get("is_wet")),
            )
        return mult

    # Symmetric ATK/MATK vs DT/DR resolution (independent of defender max_hp)
    strike_stat = matk if is_magical else atk
    base_w_mult = max(0.1, float(weapon_meta.get("multiplier", 1.0)))
    adjusted_stat = float(strike_stat) * (profile_mult / base_w_mult)

    if convert_pct > 0 and convert_type:
        eff_convert_pct = min(1.0, max(0.0, convert_pct))
        phys_portion = max(0.0, 1.0 - eff_convert_pct)
        if is_non_corporeal and not is_magical or phys_portion <= 0.0 or phys_portion_immune:
            net_phys, is_glancing_p = 0.0, True
        else:
            raw_phys = max(1.0, adjusted_stat * phys_portion * phys_mult)
            net_phys, is_glancing_p = _apply_dt(raw_phys, chosen_dmg_type, active_proj=proj_type, dt_scale=phys_portion)

        if elem_portion_immune:
            net_elem, is_glancing_e = 0.0, True
        else:
            elem_mult_conv = _resolve_converted_elem_mult(str(convert_type))
            raw_elem = max(1.0, adjusted_stat * eff_convert_pct * elem_mult_conv)
            net_elem, is_glancing_e = _apply_dt(raw_elem, convert_type, dt_scale=eff_convert_pct)

        net_after_dt = net_phys + net_elem
        is_glancing = is_glancing_p and is_glancing_e
    else:
        raw_attack = max(2.0, adjusted_stat * (elem_mult if is_magical else phys_mult))
        net_after_dt, is_glancing = _apply_dt(raw_attack, chosen_dmg_type, active_proj=proj_type)

    base_dmg = max(6.0, net_after_dt * 0.72 + (attacker_level * 2.1))

    if not is_enemy_attacker:
        # Modern Combat Stances (Offensive, Defensive, 2H, Dual-Wield, Stealth)
        if stance in ("offensive", "aggressive"):
            base_dmg *= 1.20
        elif stance in ("defensive", "cautious"):
            base_dmg *= 0.85

        # Versatile 2H and Dual-Wield +15% scaling is applied once via weapon_mult in attributes.py.
        is_versatile_2h = (stance == "2H")
        is_dual_wield = (stance == "dual_wield")

        # Stealth Ambush & Flanking Backstab (+50% damage & surprise round)
        has_stealth = any(t in attacker_tags for t in ("stealth", "silent_step"))
        turn_one = attacker_attrs.get("combat_turn", 1) <= 1
        is_combat_vanished = bool(attacker_attrs.get("combat_vanished") or stance == "stealth")
        is_ambush = bool(attacker_attrs.get("is_ambush") or (has_stealth and turn_one) or is_combat_vanished)
        is_backstab = bool(is_combat_vanished or attacker_attrs.get("is_backstab"))
        if is_ambush or is_backstab:
            base_dmg *= 1.50

    effective_matchup = elem_mult if is_magical else phys_mult

    if tier == "crit_success":
        tier_mult = random.uniform(1.35, 1.60)
    elif tier == "success":
        tier_mult = random.uniform(0.90, 1.10)
    elif tier in ("fail", "failure"):
        tier_mult = 0.0
    else:
        tier_mult = 1.0

    final_dmg = base_dmg * tier_mult

    is_blocked = False
    can_block = not ((is_ambush or is_backstab) and not is_enemy_attacker)
    if block_chance > 0 and tier != "crit_success" and can_block:
        if random.randint(1, 100) <= block_chance:
            is_blocked = True
            block_red = max(0.0, min(0.75, float(defender_attrs.get("block_reduction", 0.40) or 0.40)))
            final_dmg *= (1.0 - block_red)  # Shield absorbs 40% of damage

    final_damage_int = max(1 if tier in ("success", "crit_success") else 0, int(round(final_dmg)))

    if is_immune:
        final_damage_int = 0
        effective_matchup = 0.0

    # Tag Synergy: Tank / Stomp counter-stagger on block or glancing blow (25% chance)
    has_tank = any(t in defender_tags for t in ("tank", "stomp", "heavy", "fortress"))
    stagger_inflicted = False
    if has_tank and (is_blocked or is_glancing) and tier != "crit_fail":
        if random.random() < 0.25:
            stagger_inflicted = True

    raw_ap = _resolve_base_weapon_ap(weapon_meta)
    if not is_enemy_attacker:
        raw_ap += float(attacker_attrs.get("style_ap_bonus", 0.0) or 0.0)
    if (is_ambush or is_backstab) and not is_enemy_attacker:
        raw_ap = max(0.50, raw_ap)
    final_ap = min(0.75, max(0.0, raw_ap))

    return {
        "damage": final_damage_int,
        "base_damage": int(round(base_dmg)),
        "blocked": is_blocked,
        "hit": True,
        "matchup_mult": effective_matchup,
        "glancing_strike": is_glancing,
        "ap_ratio": final_ap,
        "brawler_synergy": brawler_synergy_active,
        "ambush_strike": (is_ambush and not is_backstab) if not is_enemy_attacker else False,
        "flanking_backstab": is_backstab if not is_enemy_attacker else False,
        "versatile_2h": is_versatile_2h if not is_enemy_attacker else False,
        "dual_wield": (stance == "dual_wield") if not is_enemy_attacker else False,
        "stagger_inflicted": stagger_inflicted,
        "details": f"{final_damage_int} dmg (Matchup: {effective_matchup:.2f}x)"
    }



def calculate_turn_damage(action: dict, player_stats: dict, monster_stats: dict) -> tuple[int, int]:
    """Resolves opposed turn damage using tactical calculation."""
    res = calculate_tactical_damage(
        player_stats,
        monster_stats,
        weapon_meta={},
        armor_meta={},
        tier="success"
    )
    enemy_damage = res["damage"]
    player_damage = max(0, int(monster_stats.get("ATK", 10) * 0.5))
    return max(0, enemy_damage), max(0, player_damage)

def tick_status_timers(
    entity: dict,
    non_lethal_mode: bool = False,
    *,
    is_wet: bool = False,
    weather_archetype: str = "",
) -> dict:
    """Hybrid Status Effect Timer System & DoT Lifecycle.
    Decrements turn timers on any status effect (both StatusEffectInstance dicts and '<effect> [N turns]' strings).
    Applies DoT damage (Burn, Poison, Bleed) with intensity stacking and removes effects when timer reaches 0.
    Attaches timers to new un-timed effects (default 2 turns).
    Mutates entity['status_effects'] in-place and returns it.
    """
    from .status_effects import tick_status_instance_timers
    return tick_status_instance_timers(
        entity,
        non_lethal_mode=non_lethal_mode,
        is_wet=is_wet,
        weather_archetype=weather_archetype,
    )


