from __future__ import annotations
from typing import Any, Mapping, Optional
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
from mechanics.combat import ACTION_PRIORITY, calculate_opposed_dc, compute_hit_chance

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
    dmg_model = str(meta.get("damage_model") or "").strip().lower()
    if any(t in ("ranged", "firearm") for t in atk_types) or dmg_model in ("projectile_flat", "draw_hybrid"):
        return ("ranged", "ranged", "PER", "RANGED_ATTACK")
    if "magic_channel" in atk_types:
        return ("magic", "magical", "INT", "MAGIC_SPELL")
    pri_type = atk_types[0] if atk_types else "slash"
    native_stat = "AGI" if pri_type == "thrust" else "STR"
    choice_type = "MELEE_BLUNT" if pri_type in ("blunt", "club") else "MELEE_SLASHING_PIERCING"
    return ("melee", pri_type, native_stat, choice_type)


_REACH_WEAPON_ARCHETYPES: frozenset[str] = frozenset({
    "spear", "halberd", "pike", "glaive", "polearm", "lance", "trident",
    "whip", "quarterstaff", "staff", "naginata", "scythe",
})
_RANGED_WEAPON_ARCHETYPES: frozenset[str] = frozenset({
    "bow", "crossbow", "gun", "firearm", "pistol", "revolver", "rifle",
    "carbine", "shotgun", "smg", "sniper", "blaster", "cannon", "blade rifle",
    "slingshot", "thrown",
})
_FIREARM_ARCHETYPES: frozenset[str] = frozenset({
    "gun", "firearm", "pistol", "revolver", "rifle", "carbine", "shotgun",
    "smg", "sniper", "blade rifle",
})


def _build_equipped_weapon_summary(
    weapon_item: Optional[dict[str, Any]],
    weapon_meta: dict[str, Any],
    weapon_name: str,
    *,
    offhand_name: Optional[str] = None,
    is_dual_wield: bool = False,
) -> dict[str, Any]:
    """Build compact header summary metadata for the actor's equipped weapon(s)."""
    if not weapon_item:
        return {
            "name": "Fists",
            "range_band": "melee",
            "icon": "👊",
            "dual_wield_name": None,
        }

    atk_types = [str(t or "").strip().lower() for t in (weapon_meta.get("attack_types") or [])]
    arch = str(weapon_meta.get("archetype") or "").strip().lower()
    name_low = str(weapon_name or "").strip().lower()
    explicit_band = str(weapon_meta.get("range_band") or "").strip().lower()

    if explicit_band in ("melee", "reach", "ranged"):
        range_band = explicit_band
    elif any(t in ("ranged", "firearm") for t in atk_types) or arch in _RANGED_WEAPON_ARCHETYPES:
        range_band = "ranged"
    elif (
        arch in _REACH_WEAPON_ARCHETYPES
        or any(tok in name_low for tok in ("spear", "halberd", "pike", "glaive", "polearm", "lance", "whip", "staff"))
    ):
        range_band = "reach"
    elif "magic_channel" in atk_types and not any(t in ("slash", "thrust", "hack", "blunt", "club") for t in atk_types):
        range_band = "ranged"
    else:
        range_band = "melee"

    if range_band == "ranged":
        if arch in _FIREARM_ARCHETYPES or any(tok in name_low for tok in ("pistol", "revolver", "rifle", "gun", "carbine", "shotgun")):
            icon = "🔫"
        elif "magic_channel" in atk_types:
            icon = "🔮"
        else:
            icon = "🏹"
    elif range_band == "reach":
        if "magic_channel" in atk_types or "staff" in arch or "staff" in name_low:
            icon = "🪄"
        else:
            icon = "🔱"
    else:
        if "axe" in arch or "axe" in name_low:
            icon = "🪓"
        elif any(k in arch or k in name_low for k in ("hammer", "mace", "club", "maul")):
            icon = "🔨"
        elif any(k in arch or k in name_low for k in ("dagger", "knife", "dirk")):
            icon = "🗡️"
        elif "magic_channel" in atk_types:
            icon = "🪄"
        else:
            icon = "⚔️"

    return {
        "name": weapon_name,
        "range_band": range_band,
        "icon": icon,
        "dual_wield_name": offhand_name if is_dual_wield and offhand_name else None,
    }


def _sync_deck_card_fields(
    card: dict[str, Any],
    *,
    default_detail: str = "",
    default_tags: Optional[list[str]] = None,
    default_priority: int = ACTION_PRIORITY["standard"],
) -> dict[str, Any]:
    """Ensure every deck card carries consistent description, label_detail, tactical_tags, and action_priority."""
    detail = str(card.get("label_detail") or card.get("description") or default_detail or card.get("label") or "").strip()
    card["label_detail"] = detail
    card["description"] = detail
    tags = card.get("tactical_tags")
    if not isinstance(tags, list):
        card["tactical_tags"] = list(default_tags or [])
    else:
        seen_tags: set[str] = set()
        deduped_tags: list[Any] = []
        for raw_tag in tags:
            tag_key = str(raw_tag or "").strip().lower()
            if not tag_key or tag_key in seen_tags:
                continue
            seen_tags.add(tag_key)
            deduped_tags.append(raw_tag)
        card["tactical_tags"] = deduped_tags
    if "action_priority" not in card or card["action_priority"] is None:
        card["action_priority"] = int(default_priority)
    return card


def extract_boss_overcast_telegraph(monster: Mapping[str, Any] | None) -> Optional[dict[str, Any]]:
    """Extract normalized Elite/Boss Overcast telegraph metadata from an enemy dict, if present."""
    if not isinstance(monster, Mapping):
        return None
    tel_oc = monster.get("telegraphed_overcast")
    if isinstance(tel_oc, Mapping) and tel_oc:
        return {
            "skill_name": str(tel_oc.get("skill_name") or "Arcane Overcast"),
            "cast_mode": str(tel_oc.get("cast_mode") or "overcast"),
            "init_priority": int(tel_oc.get("init_priority", -25) or -25),
            "damage_mult": float(tel_oc.get("damage_mult", 1.40) or 1.40),
        }
    tel_sk = monster.get("telegraphed_skill")
    if isinstance(tel_sk, Mapping) and (tel_sk.get("is_overcast") or tel_sk.get("cast_mode") == "overcast"):
        return {
            "skill_name": str(tel_sk.get("skill_name") or tel_sk.get("name") or "Arcane Overcast"),
            "cast_mode": "overcast",
            "init_priority": int(tel_sk.get("init_priority", -25) or -25),
            "damage_mult": float(tel_sk.get("damage_mult", 1.40) or 1.40),
        }
    return None


def _resolve_visible_enemy_weaknesses(monster: Mapping[str, Any] | None) -> set[str]:
    """Return canonicalized visible/discovered enemy weaknesses without leaking hidden weaknesses."""
    if not isinstance(monster, Mapping):
        return set()
    from mechanics.magic.spells.awakened_kits import normalize_anomalous_attribute
    from mechanics.system.elements import resolve_canonical_element

    hidden_w = str(monster.get("hidden_weakness") or "").strip().lower()
    hidden_rev = bool(monster.get("hidden_weakness_revealed"))
    raw_list = (
        monster.get("revealed_weaknesses")
        if isinstance(monster.get("revealed_weaknesses"), (list, tuple))
        else (monster.get("weaknesses") or ())
    )
    out: set[str] = set()
    for w in raw_list:
        w_str = str(w or "").strip().lower()
        if not w_str or w_str == "?":
            continue
        if hidden_w and w_str == hidden_w and not hidden_rev and not isinstance(monster.get("revealed_weaknesses"), (list, tuple)):
            continue
        canon_w = resolve_canonical_element(w_str)
        if canon_w:
            out.add(canon_w)
        anom_w = normalize_anomalous_attribute(w_str, fallback="")
        if anom_w:
            out.add(anom_w)
        out.add(w_str)
    return out


def _resolve_catalyst_elements_set(
    p_attrs: Mapping[str, Any] | None,
    char: Mapping[str, Any] | None,
    *,
    spell_mode: str,
) -> set[str]:
    """Return canonical catalyst/imbue element set matching ``player_spells.py`` resonance rules."""
    if spell_mode in ("tech_protocol", "none"):
        return set()
    from mechanics.combat.status_effects import hydrate_weapon_coating
    from mechanics.system.elements import resolve_canonical_element

    elems: set[str] = set()
    if isinstance(p_attrs, Mapping):
        for raw_ce in (p_attrs.get("catalyst_elements") or ()):
            canon_ce = resolve_canonical_element(str(raw_ce))
            if canon_ce:
                elems.add(canon_ce)
    if isinstance(char, Mapping):
        active_coat = hydrate_weapon_coating(dict(char))
        if isinstance(active_coat, Mapping) and int(active_coat.get("rounds", 0) or 0) > 0 and active_coat.get("element"):
            if (isinstance(p_attrs, Mapping) and p_attrs.get("has_magic_channel")) or elems:
                canon_imb = resolve_canonical_element(str(active_coat["element"]))
                if canon_imb:
                    elems.add(canon_imb)
        if char.get("catalyst_imbue_element"):
            canon_ci = resolve_canonical_element(str(char["catalyst_imbue_element"]))
            if canon_ci:
                elems.add(canon_ci)
    return elems


def _resolve_actor_spell_runes(
    spell: Mapping[str, Any],
    raw_id: str,
    skill_prog: Mapping[str, Any] | None,
) -> list[str]:
    """Resolve per-actor runes using authoritative ``inscribed_spell_runes`` replacement when present."""
    from mechanics.magic.spells.catalog import canonicalize_spell_id

    canon_id = canonicalize_spell_id(str(spell.get("id") or raw_id or "").strip())
    raw_clean = str(raw_id or "").strip()
    if isinstance(skill_prog, Mapping):
        inscribed = skill_prog.get("inscribed_spell_runes")
        if isinstance(inscribed, Mapping):
            for key in (canon_id, raw_clean):
                if key and key in inscribed and isinstance(inscribed.get(key), (list, tuple, set)):
                    return [str(r).strip().lower() for r in inscribed[key] if str(r or "").strip()]

    raw_r = spell.get("runes") if isinstance(spell.get("runes"), (list, tuple, set)) else (spell.get("affixes") or ())
    seen: list[str] = []
    for r in raw_r:
        r_low = str(r or "").strip().lower()
        if r_low and r_low not in seen:
            seen.append(r_low)
    return seen


def build_spell_deck_card(
    spell: Mapping[str, Any],
    *,
    raw_spell_id: str,
    char: Mapping[str, Any],
    p_attrs: Mapping[str, Any],
    m_eva: float,
    m_hit_pct: int,
    macc_val: float,
    monster: Mapping[str, Any] | None = None,
    ult_pips: int = 0,
    is_anom_combat: bool = False,
    spell_mode: str = "arcane",
    weapon_meta: Mapping[str, Any] | None = None,
    weapon_item: Mapping[str, Any] | None = None,
    visible_weaknesses: set[str] | None = None,
    catalyst_elems: set[str] | None = None,
    skill_prog: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a fully enriched Combat Deck spell card shared by ``choice_generator`` and ``enrichment``."""
    from mechanics.magic.spells import (
        canonicalize_art,
        canonicalize_spell_id,
        compute_effective_spell_mp_cost,
        format_spell_choice_label,
        get_spell_canonical_element,
    )
    from mechanics.magic.spells.awakened_kits import normalize_anomalous_attribute
    from mechanics.magic.spells.registry import _default_spell_init_priority
    from mechanics.system.elements import resolve_canonical_element

    disc = str(spell.get("discipline") or "attack").strip().lower()
    target_type = str(spell.get("target_type") or "single").strip().lower()
    acc_mod = int(spell.get("acc_mod", 0) or 0)
    is_auto_spell = target_type in ("support", "summon") or bool(spell.get("auto_hit"))

    if is_auto_spell:
        hit_chance = compute_hit_chance(macc_val, m_eva, auto_hit=True)
    elif target_type == "chain":
        hit_chance = compute_hit_chance(macc_val, m_eva, stance_acc_mod=abs(acc_mod))
    elif target_type == "aoe":
        hit_chance = compute_hit_chance(macc_val, m_eva, stance_acc_mod=acc_mod)
    else:
        hit_chance = m_hit_pct

    if is_anom_combat:
        from mechanics.combat.awakened_resonance import resolve_medium_scaling_stat as _res_stat

        if disc == "support":
            stat_type = "END"
        else:
            stat_type, _, _ = _res_stat(
                dict(char),
                str(spell.get("medium") or char.get("ability_medium") or "direct_manifestation"),
                equipped_weapon=dict(weapon_meta) if (weapon_item and isinstance(weapon_meta, Mapping)) else None,
            )
    else:
        stat_type = "INT" if disc != "support" else "END"

    is_ult = bool(spell.get("is_ultimate") or spell.get("slot_tier") == "ultimate")
    canon_id = canonicalize_spell_id(str(spell.get("id") or raw_spell_id or "").strip())
    resolved_runes = _resolve_actor_spell_runes(spell, raw_spell_id, skill_prog)

    if is_ult and is_anom_combat:
        mp_cost_val = 0
        pip_cost_val = int(spell.get("pip_cost", 3) or 3)
        can_afford = ult_pips >= pip_cost_val
        filled = min(pip_cost_val, max(0, ult_pips))
        dots = ("●" * filled) + ("○" * max(0, pip_cost_val - filled))
        pip_status = "3/3 Pips • READY" if can_afford else f"{dots} {ult_pips}/{pip_cost_val} Pips"
        label = f"{spell.get('emoji', '🌟')} {spell['name']} ({pip_status} • 0 MP)"
    else:
        spell_for_cost = dict(spell)
        spell_for_cost["runes"] = resolved_runes
        spell_for_cost["affixes"] = resolved_runes
        mp_cost_val = compute_effective_spell_mp_cost(
            spell_for_cost,
            player_attrs=p_attrs,
            status_effects=char.get("status_effects"),
            cast_mode="standard",
        )
        pip_cost_val = 0
        can_afford = int(char.get("mp", 0) or 0) >= mp_cost_val
        emp_suffix = " [+20% Relic Sync]" if spell.get("duplicate_empowered") else ""
        disp_spell = dict(spell, mp_cost=mp_cost_val) if mp_cost_val != int(spell.get("mp_cost", 0) or 0) else spell
        label = format_spell_choice_label(dict(disp_spell), hit_chance, char.get("mp", 0)) + emp_suffix

    art_id = canonicalize_art(spell.get("art") or spell.get("school"))
    dmg_type = str(spell.get("damage_type") or spell.get("source_element") or "magical").strip().lower()
    elem_canon = get_spell_canonical_element(spell) or resolve_canonical_element(dmg_type)
    tier_val = max(1, min(3, int(spell.get("tier") or 3)))
    init_prio = int(spell.get("init_priority", _default_spell_init_priority(dict(spell))))
    is_silent = bool(spell.get("is_silent", False))
    aoe_party = bool(spell.get("aoe_party", False))
    locked_raw = str(spell.get("cast_mode_locked") or "").strip().lower()
    if not locked_raw and canon_id in ("clarity_t3_st", "mana_tide_t2_st"):
        locked_raw = "standard"
    cast_mode_locked = locked_raw or None

    cat_set = catalyst_elems if catalyst_elems is not None else _resolve_catalyst_elements_set(p_attrs, char, spell_mode=spell_mode)
    vis_weak = visible_weaknesses if visible_weaknesses is not None else _resolve_visible_enemy_weaknesses(monster)

    is_relic_sp = bool(
        (spell.get("is_equipment_granted") or spell.get("source_element"))
        and not (spell.get("is_awakened_innate") or spell.get("is_pact_skill") or spell.get("is_basic_strike"))
    )
    p_attr = normalize_anomalous_attribute(char.get("attribute") or "", fallback="") if is_anom_combat else ""
    relic_attr = (
        normalize_anomalous_attribute(str(spell.get("source_element") or dmg_type or elem_canon), fallback="")
        if (is_anom_combat and is_relic_sp)
        else ""
    )
    relic_harmony = bool(is_anom_combat and is_relic_sp and relic_attr and p_attr and relic_attr == p_attr)
    catalyst_resonance = bool(spell_mode != "tech_protocol" and elem_canon and elem_canon in cat_set)
    resonance_active = bool(catalyst_resonance or relic_harmony)

    norm_dmg_anom = normalize_anomalous_attribute(dmg_type, fallback="")
    weakness_coverage = bool(
        vis_weak
        and (disc != "support" or int(spell.get("stability_shred") or 0) > 0)
        and (
            (elem_canon and elem_canon in vis_weak)
            or (dmg_type and dmg_type in vis_weak)
            or (norm_dmg_anom and norm_dmg_anom in vis_weak)
        )
    )

    sp_tags = [disc.title()]
    if target_type in ("aoe", "chain", "support", "summon"):
        sp_tags.append(target_type.upper() if target_type == "aoe" else target_type.title())
    if is_ult:
        sp_tags.append("Ultimate")
    else:
        sp_tags.append(f"{mp_cost_val} MP")
    if is_auto_spell:
        sp_tags.append("AUTO")
    sp_detail = str(spell.get("description") or f"Cast {spell.get('name', raw_spell_id)}").strip()

    spell_card: dict[str, Any] = {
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
        "spell_id": canon_id or str(spell.get("id") or raw_spell_id),
        "art": art_id,
        "element": elem_canon,
        "damage_type": dmg_type,
        "tier": tier_val,
        "runes": resolved_runes,
        "resonance_active": resonance_active,
        "init_priority": init_prio,
        "is_silent": is_silent,
        "aoe_party": aoe_party,
        "target_type": target_type,
        "relic_harmony": relic_harmony,
        "weakness_coverage": weakness_coverage,
        "cast_mode_locked": cast_mode_locked,
        "choice_type": "MAGIC_SPELL",
        "action_category": "magic",
        "action_priority": init_prio,
        "is_chain": target_type == "chain",
        "discipline": disc,
        "tactical_tags": sp_tags,
        "label_detail": sp_detail,
    }
    if is_auto_spell:
        spell_card["auto_hit"] = True
    return _sync_deck_card_fields(spell_card, default_priority=init_prio)


def _resolve_stance_grip_info(combat_stance: str, weapon_meta: Mapping[str, Any] | None) -> tuple[str, list[str]]:
    """Return (grip_detail_suffix, stance_tags) for the active weapon grip/stance."""
    meta = weapon_meta if isinstance(weapon_meta, Mapping) else {}
    main_schema_ver = int(meta.get("schema_version", 1) or 1)
    if combat_stance == "versatile_2h" or (combat_stance == "two_handed" and main_schema_ver < 2):
        return " with two-handed grip (+20% dmg, +10% AP, -4 INIT)", ["2H", "+20% Dmg", "+10% AP"]
    if combat_stance == "two_handed":
        return " with two-handed grip", ["2H"]
    if combat_stance == "versatile_braced":
        return " with braced two-handed grip (+10% ACC, +6% Crit)", ["Braced", "+10% ACC", "+6% Crit"]
    return "", []


def _emit_weapon_attack_cards(
    *,
    weapon_item: Optional[dict[str, Any]],
    weapon_meta: dict[str, Any],
    weapon_name: str,
    attack_types: list[str],
    offhand_meta: dict[str, Any],
    offhand_name: str,
    combat_stance: str,
    is_dual_wield: bool,
    is_offhand_only: bool,
    acc_val: float,
    m_eva: float,
) -> list[dict[str, Any]]:
    """Emit crisp, short-labeled physical/weapon attack cards with unified hit_chance and action_priority."""
    attacks: list[dict[str, Any]] = []
    base_hit = compute_hit_chance(acc_val, m_eva)

    if not weapon_item:
        attacks.append({
            "label": "👊 Unarmed Punch",
            "stat": "STR",
            "requirement": 0,
            "hit_chance": base_hit,
            "mp_cost": 0,
            "choice_type": "MELEE_SLASHING_PIERCING",
            "attack_type": "blunt",
            "action_category": "attack",
            "action_priority": ACTION_PRIORITY["standard"],
            "tactical_tags": ["Melee", "Blunt"],
            "label_detail": "Direct bare-knuckle strike to the target",
        })
        attacks.append({
            "label": "🥋 Roundhouse Kick",
            "stat": "AGI",
            "requirement": 0,
            "hit_chance": compute_hit_chance(acc_val, m_eva, stance_acc_mod=-10),
            "mp_cost": 0,
            "choice_type": "MELEE_BLUNT",
            "attack_type": "blunt",
            "action_category": "attack",
            "action_priority": ACTION_PRIORITY["standard"],
            "tactical_tags": ["Melee", "Blunt", "-10% Hit"],
            "label_detail": "Sweeping high kick trading accuracy for force (-10% hit)",
        })
        attacks.append({
            "label": "🤼 Grapple & Takedown",
            "stat": "STR",
            "requirement": 0,
            "hit_chance": compute_hit_chance(acc_val, m_eva, stance_acc_mod=-5),
            "mp_cost": 0,
            "choice_type": "MELEE_BLUNT",
            "attack_type": "blunt",
            "action_category": "attack",
            "action_priority": ACTION_PRIORITY["standard"],
            "tactical_tags": ["Melee", "Grapple", "-5% Hit"],
            "label_detail": "Close-quarters clinch and takedown attempt (-5% hit)",
        })
        return [_sync_deck_card_fields(c) for c in attacks]

    if is_dual_wield:
        main_kind, main_atk_type, main_stat, main_choice_type = _classify_hand_weapon(weapon_meta)
        off_kind, off_atk_type, off_stat, off_choice_type = _classify_hand_weapon(offhand_meta)
        offhand_hit = compute_hit_chance(acc_val, m_eva, stance_acc_mod=4)

        if main_kind == "ranged" and off_kind == "ranged":
            attacks.append({
                "label": "🔫 Dual Barrage",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": compute_hit_chance(acc_val, m_eva, stance_acc_mod=0),
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                "dual_wield": True,
                "stance": "dual_wield",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Ranged", "Dual-Wield", "+4 INIT", "15% Follow-Up"],
                "label_detail": f"Dual-wield barrage with {weapon_name} & {offhand_name} (+4 INIT, -5 ACC, 15% off-hand follow-up)",
            })
            attacks.append({
                "label": "🎯 Lead Shot",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": offhand_hit,
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Ranged", "+4% Hit"],
                "label_detail": f"Primary ranged shot using {weapon_name} (+4% hit)",
            })
            attacks.append({
                "label": "🎯 Off-Hand Shot",
                "stat": "PER",
                "requirement": 0,
                "hit_chance": offhand_hit,
                "mp_cost": 0,
                "choice_type": "RANGED_ATTACK",
                "attack_type": "ranged",
                "action_category": "attack",
                "weapon_slot": "Off-Hand Weapon",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Ranged", "Off-Hand", "+4% Hit"],
                "label_detail": f"Secondary ranged shot using {offhand_name} (+4% hit)",
            })
        elif main_kind == "melee" and off_kind == "melee":
            attacks.append({
                "label": "⚔️ Dual Flurry",
                "stat": "AGI",
                "requirement": 0,
                "hit_chance": base_hit,
                "mp_cost": 0,
                "choice_type": "MELEE_SLASHING_PIERCING",
                "attack_type": main_atk_type,
                "action_category": "attack",
                "dual_wield": True,
                "stance": "dual_wield",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Melee", "Dual-Wield", "+4 INIT", "15% Follow-Up"],
                "label_detail": f"Dual-wield flurry with {weapon_name} & {offhand_name} (+4 INIT, -5 ACC, 15% off-hand follow-up)",
            })
            attacks.append({
                "label": "🗡️ Off-Hand Strike",
                "stat": "AGI",
                "requirement": 0,
                "hit_chance": offhand_hit,
                "mp_cost": 0,
                "choice_type": off_choice_type,
                "attack_type": off_atk_type,
                "action_category": "attack",
                "weapon_slot": "Off-Hand Weapon",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Melee", "Off-Hand", "+4% Hit"],
                "label_detail": f"Quick secondary attack using {offhand_name} (+4% hit)",
            })
            attacks.append({
                "label": "🗡️ Lead Strike",
                "stat": main_stat,
                "requirement": 0,
                "hit_chance": base_hit,
                "mp_cost": 0,
                "choice_type": main_choice_type,
                "attack_type": main_atk_type,
                "action_category": "attack",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Melee", main_atk_type.title()],
                "label_detail": f"Primary lead strike with {weapon_name}",
            })
        else:
            flurry_stat = "PER" if main_kind == "ranged" else ("INT" if main_kind == "magic" and off_kind == "magic" else "AGI")
            attacks.append({
                "label": "⚔️ Dual Flurry",
                "stat": flurry_stat,
                "requirement": 0,
                "hit_chance": base_hit,
                "mp_cost": 0,
                "choice_type": main_choice_type,
                "attack_type": main_atk_type,
                "action_category": "attack",
                "dual_wield": True,
                "stance": "dual_wield",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Dual-Wield", "+4 INIT", "15% Follow-Up"],
                "label_detail": f"Combined dual-wield flurry with {weapon_name} & {offhand_name} (+4 INIT, -5 ACC, 15% off-hand follow-up)",
            })
            lead_title = "Lead Shot" if main_kind == "ranged" else ("Lead Arcane Cast" if main_kind == "magic" else "Lead Strike")
            lead_icon = "🎯" if main_kind == "ranged" else ("🔮" if main_kind == "magic" else "🗡️")
            attacks.append({
                "label": f"{lead_icon} {lead_title}",
                "stat": main_stat,
                "requirement": 0,
                "hit_chance": base_hit,
                "mp_cost": 0,
                "choice_type": main_choice_type,
                "attack_type": main_atk_type,
                "action_category": "attack",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": [main_kind.title()],
                "label_detail": f"Primary attack using {weapon_name}",
            })
            off_action_stat = "AGI" if off_kind == "melee" else off_stat
            off_title = "Off-Hand Shot" if off_kind == "ranged" else ("Off-Hand Arcane Cast" if off_kind == "magic" else "Off-Hand Strike")
            off_icon = "🎯" if off_kind == "ranged" else ("🔮" if off_kind == "magic" else "🗡️")
            attacks.append({
                "label": f"{off_icon} {off_title}",
                "stat": off_action_stat,
                "requirement": 0,
                "hit_chance": offhand_hit,
                "mp_cost": 0,
                "choice_type": off_choice_type,
                "attack_type": off_atk_type,
                "action_category": "attack",
                "weapon_slot": "Off-Hand Weapon",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": [off_kind.title(), "Off-Hand", "+4% Hit"],
                "label_detail": f"Quick secondary attack using {offhand_name} (+4% hit)",
            })
        return [_sync_deck_card_fields(c) for c in attacks]

    from mechanics.items.weapons import get_weapon_attack_profiles

    is_slot_versatile_2h = combat_stance == "versatile_2h"
    is_slot_versatile_braced = combat_stance == "versatile_braced"
    slot_extra: dict[str, Any] = {"weapon_slot": "Off-Hand Weapon"} if is_offhand_only else {}
    stance_extra: dict[str, Any] = (
        {"stance": "2H"}
        if is_slot_versatile_2h
        else ({"stance": "braced"} if is_slot_versatile_braced else {})
    )
    grip_detail, grip_tags = _resolve_stance_grip_info(combat_stance, weapon_meta)

    profile_meta = dict(weapon_meta or {})
    if attack_types and "attack_types" not in profile_meta:
        profile_meta["attack_types"] = list(attack_types)
    profiles = get_weapon_attack_profiles(profile_meta)

    has_pure_magic = "magic_channel" in attack_types and not any(t in ("slash", "thrust", "hack", "blunt", "club", "ranged", "firearm") for t in attack_types)
    if has_pure_magic:
        attacks.append({
            "label": "🔮 Arcane Burst",
            "stat": "INT",
            "requirement": 0,
            "hit_chance": base_hit,
            "mp_cost": 0,
            "choice_type": "MAGIC_SPELL",
            "attack_type": "magical",
            "action_category": "attack",
            "action_priority": ACTION_PRIORITY["standard"],
            "tactical_tags": ["Arcane", "Channel"],
            "label_detail": f"Channel focused arcane burst through {weapon_name}",
            **slot_extra,
        })
    else:
        for prof in profiles:
            p_id = str(prof["id"])
            p_label = "Braced Aimed Shot" if (is_slot_versatile_braced and p_id == "aimed_shot") else str(prof["label"])
            p_prio = int(prof["init_priority"])
            p_acc = int(prof["acc_mod"])
            p_mult = float(prof["dmg_mult"])
            p_ap = float(prof["ap_bonus"])
            p_crit = int(prof.get("crit_bonus", 0) or 0)
            p_crit_st = prof.get("on_crit_status")
            p_atk_t = str(prof["attack_type"])
            p_band = str(prof["range_band"]).title()

            icon = "⚡" if p_id in ("quick", "snap_shot") else ("🎯" if p_id == "aimed_shot" else ("💥" if p_id == "heavy" else ("🔫" if p_band == "Ranged" else "⚔️")))
            tags = [p_band]
            if p_atk_t.strip().lower() != p_band.strip().lower():
                tags.append(p_atk_t.title())
            if p_prio != 0:
                tags.append(f"{p_prio:+d} INIT")
            if p_acc != 0:
                tags.append(f"{p_acc:+d}% Hit")
            if p_mult != 1.0:
                tags.append(f"{p_mult:.2f}x Dmg")
            if p_ap > 0.0:
                tags.append(f"+{int(round(p_ap * 100))}% AP")
            if p_crit > 0:
                tags.append(f"+{p_crit}% Crit")
            if p_crit_st:
                tags.append(f"Crit: {p_crit_st}")
            tags.extend(grip_tags)

            detail_bits = [f"{p_label} with {weapon_name}"]
            mod_bits = []
            if p_prio != 0:
                mod_bits.append(f"{p_prio:+d} INIT")
            if p_acc != 0:
                mod_bits.append(f"{p_acc:+d} ACC")
            if p_mult != 1.0:
                mod_bits.append(f"{p_mult:.2f}x dmg")
            if p_ap > 0.0:
                mod_bits.append(f"+{int(round(p_ap * 100))}% AP")
            if p_crit > 0:
                mod_bits.append(f"+{p_crit}% crit")
            if p_crit_st:
                mod_bits.append(f"{p_crit_st} on crit")
            if mod_bits:
                detail_bits.append(f"({', '.join(mod_bits)})")
            detail_str = " ".join(detail_bits) + grip_detail

            card: dict[str, Any] = {
                "label": f"{icon} {p_label}",
                "stat": str(prof["stat"]),
                "requirement": 0,
                "hit_chance": compute_hit_chance(acc_val, m_eva, stance_acc_mod=p_acc),
                "mp_cost": 0,
                "choice_type": str(prof["choice_type"]),
                "attack_type": p_atk_t,
                "action_category": "attack",
                "profile_id": p_id,
                "dmg_mult": p_mult,
                "ap_bonus": p_ap,
                "acc_mod": p_acc,
                "crit_bonus": p_crit,
                "action_priority": p_prio,
                "tactical_tags": tags,
                "label_detail": detail_str,
                **stance_extra,
                **slot_extra,
            }
            if p_crit_st:
                card["on_crit_status"] = str(p_crit_st)
            if p_id in ("quick", "snap_shot"):
                card["stance"] = "quick"
            elif p_id == "heavy":
                card["intent_code"] = "heavy"
            attacks.append(card)

        if "magic_channel" in attack_types:
            attacks.append({
                "label": "🔮 Arcane Burst",
                "stat": "INT",
                "requirement": 0,
                "hit_chance": base_hit,
                "mp_cost": 0,
                "choice_type": "MAGIC_SPELL",
                "attack_type": "magical",
                "action_category": "attack",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["Arcane", "Channel"],
                "label_detail": f"Channel focused arcane burst through {weapon_name}",
                **slot_extra,
            })

    return [_sync_deck_card_fields(c) for c in attacks]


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
        return {
            "attacks": [],
            "magic": [],
            "tactics": [],
            "flee": None,
            "flat_choices": [],
            "weapon_name": "Fists",
            "equipped_weapon_summary": _build_equipped_weapon_summary(None, {}, "Fists"),
        }

    char, inventory = (party[0] if isinstance(party[0], tuple) else (party[0], []))
    if not isinstance(char, dict):
        return {
            "attacks": [],
            "magic": [],
            "tactics": [],
            "flee": None,
            "flat_choices": [],
            "weapon_name": "Fists",
            "equipped_weapon_summary": _build_equipped_weapon_summary(None, {}, "Fists"),
        }

    monster_stats = monster.get("stats", {})
    monster_name = monster.get("name", "Enemy")
    player_luk = _get_stat_val(char, "LUK")

    from mechanics.combat.attributes import build_equipment_by_slot, calculate_combat_attributes
    from mechanics.items.equipment import parse_equipment_metadata

    equipped_items = [item for item in inventory if isinstance(item, dict) and item.get("equipped")] if inventory else []
    _cg_sid = int(session["id"]) if isinstance(session, dict) and session.get("id") else None
    p_attrs = calculate_combat_attributes(char, equipped_items, allow_non_combat=True, session_id=_cg_sid)
    m_attrs = calculate_combat_attributes(monster_stats)

    acc_val = p_attrs.get("acc", 66)
    macc_val = p_attrs.get("macc", 66)
    m_eva = m_attrs.get("eva", 11)

    hit_pct = compute_hit_chance(acc_val, m_eva)
    m_hit_pct = compute_hit_chance(macc_val, m_eva)

    from mechanics.items.equipment.slots import compute_slot_states

    equipment_by_slot = build_equipment_by_slot(equipped_items, parse_equipment_metadata)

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
    equipped_weapon_summary = _build_equipped_weapon_summary(
        weapon_item,
        weapon_meta,
        weapon_name,
        offhand_name=offhand_name,
        is_dual_wield=is_dual_wield,
    )

    # 1. ATTACKS CATEGORY (strictly physical/weapon/unarmed attacks)
    attacks = _emit_weapon_attack_cards(
        weapon_item=weapon_item,
        weapon_meta=weapon_meta,
        weapon_name=weapon_name,
        attack_types=attack_types,
        offhand_meta=offhand_meta,
        offhand_name=offhand_name,
        combat_stance=combat_stance,
        is_dual_wield=is_dual_wield,
        is_offhand_only=is_offhand_only,
        acc_val=acc_val,
        m_eva=m_eva,
    )

    # Flanking Backstab from Shadows
    from mechanics.stealth import is_actor_combat_vanished
    is_vanished = bool(
        char.get("combat_vanished")
        or (isinstance(session, dict) and is_actor_combat_vanished(session, char.get("user_id")))
        or any("Hidden in Shadows" in str(s) for s in char.get("status_effects", []))
    )
    if is_vanished:
        attacks.insert(0, _sync_deck_card_fields({
            "label": "🗡️ Flanking Backstab / Critical Snipe",
            "stat": "AGI",
            "requirement": 0,
            "hit_chance": compute_hit_chance(acc_val, m_eva, stance_acc_mod=15),
            "mp_cost": 0,
            "choice_type": "MELEE_SLASHING_PIERCING",
            "attack_type": "pierce",
            "action_category": "attack",
            "stance": "stealth",
            "action_priority": ACTION_PRIORITY["standard"],
            "tactical_tags": ["Stealth", "+50% Dmg", "50% AP", "+15% Hit"],
            "label_detail": "Strike from unseen angle: +50% surprise damage, 50% armor pierce, and high critical rate",
        }))

    from content.scenario_data import is_anomalous_incursions_scenario
    is_anom_combat = is_anomalous_incursions_scenario(scenario or "")

    # 2. MAGIC & SPELLS / AWAKENED ABILITIES CATEGORY
    magic = []
    from mechanics.magic.spells import (
        canonicalize_art,
        canonicalize_spell_id,
        get_active_spirit_court_summon_spell_ids,
        get_spell,
        get_spell_canonical_element,
        get_starter_spells,
        resolve_spell_system_mode,
    )
    from mechanics.magic.spells.awakened_kits import get_actor_spell as _get_actor_spell_safe

    spell_mode = resolve_spell_system_mode(session if isinstance(session, dict) else (scenario or "fantasy"))
    visible_weaknesses = _resolve_visible_enemy_weaknesses(monster)
    catalyst_elems = _resolve_catalyst_elements_set(p_attrs, char, spell_mode=spell_mode)
    user_id = char.get("user_id")
    eff_sid_mc = int(session["id"]) if isinstance(session, dict) and session.get("id") else None
    skill_prog = db.get_skill_progress(char) if char else {}
    if is_anom_combat:
        from mechanics.combat.awakened_resonance import get_actor_resonance_pips
        ult_pips = get_actor_resonance_pips(session, user_id)
    else:
        ult_pips = 0

    if spell_mode != "none":
        learned_spells = list(db.get_learned_spells(user_id, char=char, session_id=eff_sid_mc) if user_id else [])
        if isinstance(session, dict) and session.get("id"):
            for _sc_sid in get_active_spirit_court_summon_spell_ids(int(session["id"])):
                if _sc_sid not in learned_spells:
                    learned_spells.append(_sc_sid)

        # If character has no learned spells yet, populate starter spell kit scaled by INT
        if not learned_spells:
            int_val = _get_stat_val(char, "INT")
            class_desc = char.get("class_description", "")
            learned_spells = get_starter_spells(
                scenario or "fantasy",
                char.get("char_class", ""),
                int_stat=int_val,
                class_description=class_desc,
            )
            if user_id and learned_spells:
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

        seen_deck_sids: set[str] = set()
        for spell_id in learned_spells:
            canon_sid = canonicalize_spell_id(str(spell_id or "").strip())
            if not canon_sid or canon_sid in seen_deck_sids:
                continue
            spell = _get_actor_spell_safe(spell_id, skill_prog) or get_spell(spell_id)
            if not spell:
                continue
            seen_deck_sids.add(canon_sid)
            magic.append(
                build_spell_deck_card(
                    spell,
                    raw_spell_id=str(spell_id),
                    char=char,
                    p_attrs=p_attrs,
                    m_eva=m_eva,
                    m_hit_pct=m_hit_pct,
                    macc_val=macc_val,
                    monster=monster,
                    ult_pips=ult_pips,
                    is_anom_combat=is_anom_combat,
                    spell_mode=spell_mode,
                    weapon_meta=weapon_meta,
                    weapon_item=weapon_item,
                    visible_weaknesses=visible_weaknesses,
                    catalyst_elems=catalyst_elems,
                    skill_prog=skill_prog,
                )
            )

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
                p_is_auto = p_ttype in ("support", "summon") or bool(sp_pact.get("unavoidable"))
                if p_is_auto:
                    p_hit = compute_hit_chance(macc_val, m_eva, auto_hit=True)
                elif p_ttype == "chain":
                    p_hit = compute_hit_chance(macc_val, m_eva, stance_acc_mod=10)
                elif p_ttype == "aoe":
                    p_hit = compute_hit_chance(macc_val, m_eva, stance_acc_mod=-5)
                else:
                    p_hit = m_hit_pct
                p_stat = str(sp_pact.get("stat") or ("END" if p_disc == "support" else "INT")).upper()
                toll_parts = ["0 MP"]
                if cost_info["hp_cost"] > 0:
                    toll_parts.append(f"-{cost_info['hp_cost']} HP")
                if cost_info["credit_cost"] > 0:
                    toll_parts.append(f"-{cost_info['credit_cost']} Cr")
                charges_max = int(cost_info.get("charges_max", cost_info.get("daily_charges_max", 0)) or 0)
                charges_rem = int(
                    cost_info["charges_remaining"]
                    if "charges_remaining" in cost_info
                    else (
                        max(0, charges_max - int(cost_info.get("daily_charges_used", 0) or 0))
                        if charges_max > 0
                        else -1
                    )
                )
                if charges_rem >= 0:
                    toll_parts.append(f"{charges_rem}/{charges_max} Charges")
                overdraw_badge = " • ⚠️ LETHAL OVERDRAW" if cost_info["is_lethal_overdraw"] else ""
                p_lbl = f"{sp_pact.get('emoji', '🩸')} {sp_pact['name']} ({' • '.join(toll_parts)}{overdraw_badge})"
                pact_tags = ["Pact", "0 MP"]
                if p_is_auto:
                    pact_tags.append("AUTO")
                if cost_info["is_lethal_overdraw"]:
                    pact_tags.append("Lethal Overdraw")
                pact_detail = str(sp_pact.get("description") or f"Invoke {sp_pact.get('name', 'Pact')}").strip()
                p_dmg_t = str(sp_pact.get("damage_type") or "aether").strip().lower()
                p_elem = get_spell_canonical_element(sp_pact) or "arcane"
                pact_card: dict[str, Any] = {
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
                    "pact_charges_remaining": charges_rem,
                    "is_lethal_overdraw": cost_info["is_lethal_overdraw"],
                    "can_afford": cost_info["can_invoke"],
                    "blocked_reason": cost_info["blocked_reason"],
                    "spell_id": sp_pact["id"],
                    "art": canonicalize_art(sp_pact.get("art") or sp_pact.get("school")),
                    "element": p_elem,
                    "damage_type": p_dmg_t,
                    "tier": int(sp_pact.get("tier") or 2),
                    "runes": [],
                    "resonance_active": False,
                    "init_priority": ACTION_PRIORITY["standard"],
                    "is_silent": False,
                    "aoe_party": bool(sp_pact.get("aoe_party", False)),
                    "target_type": p_ttype,
                    "relic_harmony": False,
                    "weakness_coverage": bool(visible_weaknesses and (p_elem in visible_weaknesses or p_dmg_t in visible_weaknesses)),
                    "cast_mode_locked": "standard",
                    "choice_type": "MAGIC_SPELL",
                    "action_category": "magic",
                    "action_priority": ACTION_PRIORITY["standard"],
                    "is_chain": p_ttype == "chain",
                    "discipline": p_disc,
                    "tactical_tags": pact_tags,
                    "label_detail": pact_detail,
                }
                if p_is_auto:
                    pact_card["auto_hit"] = True
                magic.append(_sync_deck_card_fields(pact_card))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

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
        basic_detail = (
            f"0 MP Awakened Basic Strike: shreds 12 Stability and generates +1 Resonance Pip "
            f"({basic_strike['attack_attribute'].title()})"
        )
        basic_dmg_t = str(basic_strike["damage_type"]).strip().lower()
        basic_elem = get_spell_canonical_element(basic_strike) or basic_dmg_t
        magic.insert(
            0,
            _sync_deck_card_fields({
                "label": f"{basic_strike['emoji']} {basic_strike['name']} (0 MP • +1 Pip)",
                "stat": basic_stat,
                "requirement": 0,
                "hit_chance": hit_pct,
                "mp_cost": 0,
                "pip_cost": 0,
                "pip_gain": 1,
                "can_afford": True,
                "stability_shred": 12,
                "is_basic_strike": True,
                "is_awakened_basic": True,
                "awakened_basic_id": basic_strike["id"],
                "spell_id": basic_strike["id"],
                "art": "conduit",
                "element": basic_elem,
                "damage_type": basic_dmg_t,
                "tier": 3,
                "runes": [],
                "resonance_active": False,
                "init_priority": ACTION_PRIORITY["standard"],
                "is_silent": False,
                "aoe_party": False,
                "target_type": "single",
                "relic_harmony": False,
                "weakness_coverage": bool(
                    visible_weaknesses
                    and (basic_dmg_t in visible_weaknesses or basic_elem in visible_weaknesses or locked_attr in visible_weaknesses)
                ),
                "cast_mode_locked": "standard",
                "choice_type": "MAGIC_SPELL",
                "action_category": "magic",
                "action_priority": ACTION_PRIORITY["standard"],
                "tactical_tags": ["0 MP", "+1 Pip", "12 Shred"],
                "label_detail": basic_detail,
            }),
        )

    # 3. TACTICS & ENVIRONMENT CATEGORY
    tactics = []
    p_per = _get_stat_val(char, "PER")
    m_per = monster_stats.get("PER", 3)
    dc_per = calculate_opposed_dc(p_per, m_per, player_luk)
    pct_per = _dc_to_pct(dc_per)
    tactics.append(_sync_deck_card_fields({
        "label": "👁️ Scan Weakpoint",
        "stat": "PER",
        "requirement": dc_per,
        "hit_chance": pct_per,
        "mp_cost": 0,
        "choice_type": "WEAKNESS_EXPLOIT",
        "action_category": "tactics",
        "action_priority": ACTION_PRIORITY["standard"],
        "tactical_tags": ["Intel", "+15% ACC"],
        "label_detail": "Analyze target defenses to expose weaknesses, resistances, and gain +15% ACC",
    }))

    p_str = _get_stat_val(char, "STR")
    m_agi = monster_stats.get("AGI", 3)
    dc_env = calculate_opposed_dc(p_str, m_agi, player_luk)
    pct_env = _dc_to_pct(dc_env)
    tactics.append(_sync_deck_card_fields({
        "label": "🪑 Use Environment Hazard",
        "stat": "STR",
        "requirement": dc_env,
        "hit_chance": pct_env,
        "mp_cost": 0,
        "choice_type": "ENVIRONMENTAL_TRAP",
        "action_category": "tactics",
        "action_priority": ACTION_PRIORITY["standard"],
        "tactical_tags": ["Hazard", "Control"],
        "label_detail": "Exploit nearby terrain or objects to trigger an environmental hazard",
    }))

    p_cha = _get_stat_val(char, "CHA")
    m_cha = monster_stats.get("CHA", 3)
    dc_cha = calculate_opposed_dc(p_cha, m_cha, player_luk)
    pct_cha = _dc_to_pct(dc_cha)
    tactics.append(_sync_deck_card_fields({
        "label": "🗣️ Intimidate & Taunt",
        "stat": "CHA",
        "requirement": dc_cha,
        "hit_chance": pct_cha,
        "mp_cost": 0,
        "choice_type": "DIPLOMACY_TAUNT",
        "action_category": "tactics",
        "action_priority": ACTION_PRIORITY["parley"],
        "tactical_tags": ["Taunt", "Parley", "-ATK"],
        "label_detail": "Provoke and demoralize the enemy (-15% to -25% ATK) while drawing aggro",
    }))

    g_dt = 6 + int(p_attrs.get("shield_defend_dt_bonus", 0) or 0)
    g_blk = 30 + int(p_attrs.get("shield_defend_block_bonus", 0) or 0)
    from localization import get_combat_bridge_label
    from mechanics.combat.bridges.spatial_bridge import (
        _resolve_active_actor_cover_bonus,
        compute_break_free_chance,
        compute_combat_vanish_odds,
        is_session_realm_locked_down,
        resolve_actor_posture_state,
        resolve_best_room_cover_prop,
    )

    _cg_lang = str((session or {}).get("narration_language") or (session or {}).get("language") or "en").strip().lower()[:2] or "en"
    _already_in_cover = False
    _best_cover_prop = None
    if isinstance(session, dict):
        _cg_cov_bonus, _ = _resolve_active_actor_cover_bonus(session, char)
        _already_in_cover = bool(_cg_cov_bonus > 0)
        if not _already_in_cover:
            _best_cover_prop = resolve_best_room_cover_prop(session, user_id=user_id)

    _guard_card: dict[str, Any] = {
        "label": "🛡️ Defensive Guard & Brace",
        "stat": "END",
        "requirement": 0,
        "auto_hit": True,
        "hit_chance": 100,
        "mp_cost": 0,
        "choice_type": "DEFENSIVE_GUARD",
        "action_category": "tactics",
        "action_priority": ACTION_PRIORITY["defend"],
        "tactical_tags": ["AUTO", "+80 Priority", f"+{g_dt} DT", f"+{g_blk}% Block"],
        "label_detail": f"Brace defensively (+{g_dt} DT, +{g_blk}% Block, +15% MP focus; guaranteed AUTO, +80 priority)",
    }
    if _best_cover_prop is not None:
        _cov_tier_lbl = get_combat_bridge_label(
            "mod.cover_heavy" if _best_cover_prop["cover_tier"] == "heavy" else "mod.cover_light",
            _cg_lang,
        )
        _guard_card["label"] = f"🛡️ {get_combat_bridge_label('mod.brace_take_cover', _cg_lang, prop=_best_cover_prop['name'])}"
        _guard_card["cover_prop_name"] = _best_cover_prop["name"]
        _guard_card["cover_prop_slug"] = _best_cover_prop["slug"]
        _guard_card["cover_bonus"] = int(_best_cover_prop["cover_bonus"])
        _guard_card["cover_tier"] = _best_cover_prop["cover_tier"]
        _guard_card["target_prop_slug"] = _best_cover_prop["slug"]
        _guard_card["grants_cover"] = True
        _guard_card["tactical_tags"] = ["AUTO", "+80 Priority", _cov_tier_lbl, f"+{g_dt} DT", f"+{g_blk}% Block"]
        _guard_card["label_detail"] = (
            f"Take {_cov_tier_lbl} behind {_best_cover_prop['name']} and brace (+{g_dt} DT, +{g_blk}% Block, +15% MP focus; AUTO, +80 priority)"
        )
    tactics.append(_sync_deck_card_fields(_guard_card))

    # Restrained posture locks offensive slots and surfaces Break Free
    _posture_cg = resolve_actor_posture_state(session if isinstance(session, dict) else None, char)
    if _posture_cg.get("is_restrained"):
        for _off_card in attacks:
            if isinstance(_off_card, dict):
                _off_card["disabled"] = True
                _off_card["locked_by_restraint"] = True
        for _mag_card in magic:
            if isinstance(_mag_card, dict) and str(_mag_card.get("discipline") or "attack").lower() not in ("heal", "support", "buff", "shield", "cleanse"):
                _mag_card["disabled"] = True
                _mag_card["locked_by_restraint"] = True
        _esc_stat = "STR" if _get_stat_val(char, "STR") >= _get_stat_val(char, "AGI") else "AGI"
        _esc_dc = calculate_opposed_dc(_get_stat_val(char, _esc_stat), monster_stats.get("STR", 3), player_luk)
        _esc_pct = compute_break_free_chance(char, monster)
        tactics.insert(0, _sync_deck_card_fields({
            "label": f"⛓️ {get_combat_bridge_label('mod.break_free', _cg_lang)}",
            "stat": _esc_stat,
            "requirement": _esc_dc,
            "hit_chance": _esc_pct,
            "mp_cost": 0,
            "choice_type": "REPOSITION",
            "combat_tactical_archetype": "break_free",
            "sub_intent": "break_free",
            "is_break_free": True,
            "action_category": "tactics",
            "action_priority": ACTION_PRIORITY["quick"],
            "tactical_tags": ["Break Free", "+20 Priority"],
            "label_detail": "Break out of restraints to unlock offensive actions and clear the Initiative/EVA penalty",
        }))

    # AGI Tactic: Vanish into Shadows (only if not already vanished)
    if not is_vanished:
        dc_vanish = calculate_opposed_dc(_get_stat_val(char, "AGI"), m_per, player_luk)
        _van_odds_cg = compute_combat_vanish_odds(
            session if isinstance(session, dict) else None,
            char,
            monster,
            equipped_items=equipped_items,
        )
        pct_vanish = int(_van_odds_cg["success_chance"])
        tactics.append(_sync_deck_card_fields({
            "label": "💨 Vanish into Shadows",
            "stat": "AGI",
            "requirement": dc_vanish,
            "hit_chance": pct_vanish,
            "mp_cost": 0,
            "choice_type": "STEALTH_VANISH",
            "action_category": "tactics",
            "action_priority": ACTION_PRIORITY["vanish"],
            "tactical_tags": ["Stealth", "+20 Priority", "+50% Next Hit"],
            "label_detail": "Slip into shadows: sheds enemy aggro onto companions and primes Flanking Backstab (+50% dmg)",
        }))

    _kin_match = None
    if is_anom_combat and active_pacts:
        try:
            from mechanics.magic.pacts import evaluate_kin_authority
            _kin_match = evaluate_kin_authority(active_pacts, monster, scenario_or_key=scenario or "anomalous_incursions")
            if _kin_match and _kin_match.get("matched"):
                monster["dossier_revealed"] = True
                if isinstance(monster.get("anomaly_blueprint"), dict):
                    monster["anomaly_blueprint"]["dossier_revealed"] = True
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _kin_match = None

    if is_anom_combat and isinstance(session, dict):
        from mechanics.combat.simulation_room import is_session_in_combat_sim
        from mechanics.intimacy.desire_room import is_session_in_desire_room
        if not is_session_in_combat_sim(session) and not is_session_in_desire_room(session):
            try:
                from mechanics.magic.pacts import build_deaths_door_combat_choice
                _dd_choice = build_deaths_door_combat_choice(
                    char,
                    session,
                    active_pacts,
                    scenario_or_key=scenario or "anomalous_incursions",
                )
                if _dd_choice:
                    tactics.append(_sync_deck_card_fields(_dd_choice))
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass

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
                "label": f"👑 Invoke Patron Authority: Pacify {monster_name}",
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
    flee_action = _sync_deck_card_fields({
        "label": "🏃 Disengage & Flee",
        "stat": "AGI",
        "requirement": dc_flee,
        "hit_chance": pct_flee,
        "mp_cost": 0,
        "choice_type": "EVADE_TACTICAL_FLEE",
        "action_category": "flee",
        "action_priority": ACTION_PRIORITY["flee"],
        "tactical_tags": ["Flee", "+20 Priority"],
        "label_detail": "Attempt to disengage from combat and retreat to safety",
    })
    if is_session_realm_locked_down(session if isinstance(session, dict) else None):
        flee_action["lockdown_blocked"] = True
        flee_action["disabled"] = True

    # Ensure all actions have target_entity, intent, sub_intent, target_npc, and synced metadata
    for act in attacks:
        if act:
            act.setdefault("intent", "general_action")
            act.setdefault("sub_intent", "combat_attack")
            act.setdefault("target_npc", monster_name)
            act.setdefault("target_entity", monster_name)
            _sync_deck_card_fields(act)
    for act in magic:
        if act:
            act.setdefault("intent", "general_action")
            act.setdefault("sub_intent", "combat_magic")
            act.setdefault("target_npc", monster_name)
            act.setdefault("target_entity", monster_name)
            _sync_deck_card_fields(act)
    for act in tactics:
        if act:
            act.setdefault("intent", "general_action")
            act.setdefault("sub_intent", "combat_tactic")
            act.setdefault("target_npc", monster_name)
            act.setdefault("target_entity", monster_name)
            t_ctype = str(act.get("choice_type") or "").upper()
            t_prio = (
                ACTION_PRIORITY["defend"]
                if t_ctype == "DEFENSIVE_GUARD"
                else (ACTION_PRIORITY["parley"] if t_ctype == "DIPLOMACY_TAUNT" else ACTION_PRIORITY["standard"])
            )
            if act.get("requirement") == 0 and act.get("hit_chance") == 100:
                act.setdefault("auto_hit", True)
            _sync_deck_card_fields(
                act,
                default_tags=["Containment"] if act.get("incursion_action") else ["Tactic"],
                default_priority=t_prio,
            )
    if flee_action:
        flee_action.setdefault("intent", "movement")
        flee_action.setdefault("sub_intent", "combat_flee")
        flee_action.setdefault("target_npc", monster_name)
        flee_action.setdefault("target_entity", monster_name)

    _, stance_tags = _resolve_stance_grip_info(combat_stance, weapon_meta) if weapon_item else ("", [])

    return {
        "attacks": attacks,
        "magic": magic,
        "tactics": tactics,
        "flee": flee_action,
        "weapon_name": weapon_name,
        "combat_stance": combat_stance,
        "stance_tags": list(stance_tags),
        "equipped_weapon_summary": equipped_weapon_summary,
        "boss_overcast_telegraph": extract_boss_overcast_telegraph(monster),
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

