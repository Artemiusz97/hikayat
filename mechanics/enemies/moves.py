"""Procedural 3-5 slot enemy move kits, Boss telegraphs, and role-driven Phase-2 shift specs.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import random
from typing import Any, Mapping, Sequence

from content.scenario_data import is_magic_enabled_scenario
from mechanics.combat.loadouts import is_mundane_combat_scenario
from mechanics.enemies.catalog import get_affix, resolve_enemy_genre_family
from mechanics.magic.spells.catalog import CORE_SPELLS
from mechanics.magic.spells.procedural import generate_procedural_spell
from mechanics.magic.spells.registry import SPELL_REGISTRY
from mechanics.system.elements import (
    ALL_CANONICAL_DAMAGE_TYPES,
    CANONICAL_ELEMENTS,
    ELEMENT_SIGNATURE_AILMENTS,
    resolve_attack_subtype,
    resolve_canonical_element,
)

_CANONICAL_15: frozenset[str] = frozenset(ALL_CANONICAL_DAMAGE_TYPES)
_MUNDANE_CHANNELS: frozenset[str] = frozenset({"physical", "ballistic", "explosive"})
_VALID_ATTACK_SUBTYPES: frozenset[str] = frozenset({"slash", "thrust", "blunt", "hack", "strike", "ranged"})

_ROLE_TO_ART: dict[str, str] = {
    "caster": "conduit",
    "support": "bastion",
    "controller": "noetics",
}

_ELEMENT_MOVE_ADJECTIVES: dict[str, str] = {
    "fire": "Cinder",
    "water": "Tidal",
    "wind": "Gale",
    "earth": "Stone",
    "ice": "Glacial",
    "electric": "Voltaic",
    "bio": "Venom",
    "arcane": "Aether",
    "holy": "Radiant",
    "dark": "Umbral",
    "psychic": "Psionic",
    "physical": "Iron",
    "ballistic": "Piercing",
    "explosive": "Concussive",
    "energy": "Plasma",
}

_ROLE_SUPREME_NOUNS: dict[str, str] = {
    "skirmisher": "Flurry-Sever",
    "brute": "Shatter-Cleave",
    "marksman": "Barrage-Volley",
    "vanguard": "Bastion-Crash",
    "stalker": "Execution-Lunge",
    "caster": "Tempest-Ruin",
    "support": "War-Chorus",
    "swarmer": "Stampede-Surge",
    "controller": "Mind-Fracture",
    "brawler": "Championship Takedown",
}

_ROLE_VETERAN_MOVES: dict[str, dict[str, Any]] = {
    "skirmisher": {
        "id": "vet_whirl_feint",
        "name": "Veteran Feint-Cut",
        "category": "attack",
        "intent_code": "ambush",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.25,
        "damage_type": "physical",
        "target_type": "single_enemy",
        "status_ailment": "Exposed [1 turn]",
    },
    "brute": {
        "id": "vet_overpower_cleave",
        "name": "Overpowering Cleave",
        "category": "attack",
        "intent_code": "heavy",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.38,
        "damage_type": "physical",
        "target_type": "single_enemy",
        "status_ailment": "Staggered [1 turn]",
    },
    "marksman": {
        "id": "vet_pinned_shot",
        "name": "Pinning Deadeye Shot",
        "category": "attack",
        "intent_code": "heavy",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.30,
        "damage_type": "ballistic",
        "target_type": "single_enemy",
        "status_ailment": "Exposed [2 turns]",
    },
    "vanguard": {
        "id": "vet_phalanx_guard",
        "name": "Phalanx Counter-Stance",
        "category": "defend",
        "intent_code": "defensive",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 0.0,
        "damage_type": "physical",
        "target_type": "self",
        "status_ailment": "Fortified [2 turns]",
    },
    "stalker": {
        "id": "vet_vital_lunge",
        "name": "Vital-Point Lunge",
        "category": "attack",
        "intent_code": "ambush",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.35,
        "damage_type": "physical",
        "target_type": "single_enemy",
        "status_ailment": "Bleeding [2 turns]",
    },
    "support": {
        "id": "vet_pack_rally",
        "name": "Pack Rally Call",
        "category": "support",
        "intent_code": "defensive",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 0.0,
        "damage_type": "physical",
        "target_type": "all_allies",
        "status_ailment": "Fortified [2 turns]",
    },
    "swarmer": {
        "id": "vet_swarm_frenzy",
        "name": "Swarm Frenzy",
        "category": "attack",
        "intent_code": "swarm",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.18,
        "damage_type": "physical",
        "target_type": "single_enemy",
        "status_ailment": "Swarmed [2 turns]",
    },
    "brawler": {
        "id": "vet_corner_takedown",
        "name": "Heavy Shoulder Check",
        "category": "attack",
        "intent_code": "heavy",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.25,
        "damage_type": "physical",
        "target_type": "single_enemy",
        "status_ailment": "Staggered [1 turn]",
    },
    "caster": {
        "id": "vet_focus_surge",
        "name": "Elemental Surge",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 14,
        "cooldown": 3,
        "damage_mult": 1.35,
        "damage_type": "arcane",
        "target_type": "single_enemy",
    },
    "controller": {
        "id": "vet_mind_static",
        "name": "Cognitive Static",
        "category": "debuff",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 3,
        "damage_mult": 1.05,
        "damage_type": "psychic",
        "target_type": "single_enemy",
        "status_ailment": "Confused [1 turn]",
    },
}

_AFFIX_MOVE_TEMPLATES: dict[str, dict[str, Any]] = {
    "Volatile": {"name": "Volatile Detonation", "category": "attack", "intent_code": "heavy", "damage_type": "explosive", "damage_mult": 1.35, "status_ailment": "Burned [2 turns]"},
    "Overclocked": {"name": "Overclocked Arc Surge", "category": "attack", "intent_code": "magic", "damage_type": "electric", "damage_mult": 1.30, "status_ailment": "Shocked [2 turns]"},
    "Vampiric": {"name": "Vampiric Siphon", "category": "spell", "intent_code": "magic", "damage_type": "dark", "damage_mult": 1.22, "status_ailment": "Weakened [2 turns]"},
    "Phasing": {"name": "Phase-Step Strike", "category": "attack", "intent_code": "ambush", "damage_type": "arcane", "damage_mult": 1.25, "status_ailment": "Exposed [1 turn]"},
    "Corrosive": {"name": "Corrosive Spray", "category": "attack", "intent_code": "basic", "damage_type": "bio", "damage_mult": 1.18, "status_ailment": "Poisoned [2 turns]"},
    "Grounded": {"name": "Seismic Brace", "category": "attack", "intent_code": "defensive", "damage_type": "earth", "damage_mult": 1.20, "status_ailment": "Staggered [1 turn]"},
    "Hydro-Shielded": {"name": "Pressurized Vent", "category": "attack", "intent_code": "defensive", "damage_type": "water", "damage_mult": 1.18, "status_ailment": "Soaked [2 turns]"},
    "Tempest-Wreathed": {"name": "Squall Lash", "category": "attack", "intent_code": "ambush", "damage_type": "wind", "damage_mult": 1.22, "status_ailment": "Disoriented [1 turn]"},
    "Frostbitten": {"name": "Glacial Burst", "category": "spell", "intent_code": "magic", "damage_type": "ice", "damage_mult": 1.28, "status_ailment": "Chilled [2 turns]"},
    "Voltaic": {"name": "Voltaic Discharge", "category": "spell", "intent_code": "magic", "damage_type": "electric", "damage_mult": 1.28, "status_ailment": "Shocked [2 turns]"},
    "Venom-Gorged": {"name": "Venomous Burst", "category": "attack", "intent_code": "basic", "damage_type": "bio", "damage_mult": 1.22, "status_ailment": "Poisoned [2 turns]"},
    "Umbral": {"name": "Umbral Shroud Strike", "category": "spell", "intent_code": "ambush", "damage_type": "dark", "damage_mult": 1.25, "status_ailment": "Blinded [1 turn]"},
    "Sanctified": {"name": "Sanctified Flare", "category": "spell", "intent_code": "magic", "damage_type": "holy", "damage_mult": 1.25, "status_ailment": "Exposed [2 turns]"},
    "Mind-Warped": {"name": "Neural Feedback", "category": "debuff", "intent_code": "magic", "damage_type": "psychic", "damage_mult": 1.10, "status_ailment": "Confused [2 turns]"},
    "Cinder-Clad": {"name": "Cinder Wave", "category": "attack", "intent_code": "heavy", "damage_type": "fire", "damage_mult": 1.28, "status_ailment": "Burned [2 turns]"},
    "Aether-Bound": {"name": "Aether Pulse", "category": "spell", "intent_code": "magic", "damage_type": "arcane", "damage_mult": 1.28, "status_ailment": "Disrupted [2 turns]"},
    "Berserking": {"name": "Reckless Flurry", "category": "attack", "intent_code": "heavy", "damage_type": "physical", "damage_mult": 1.40, "status_ailment": None},
    "Armored-Plated": {"name": "Ironclad Ram", "category": "attack", "intent_code": "defensive", "damage_type": "physical", "damage_mult": 1.22, "status_ailment": "Staggered [1 turn]"},
    "Regenerating": {"name": "Cellular Surge", "category": "heal", "intent_code": "defensive", "damage_type": "physical", "damage_mult": 0.0, "target_type": "self", "heal_pct": 0.12},
    "Thorns-Carapace": {"name": "Spine Retaliation", "category": "attack", "intent_code": "defensive", "damage_type": "physical", "damage_mult": 1.18, "status_ailment": "Bleeding [2 turns]"},
    "Siphoning": {"name": "Drain Pulse", "category": "debuff", "intent_code": "magic", "damage_type": "arcane", "damage_mult": 1.12, "status_ailment": "Weakened [2 turns]"},
    "Iron-Willed": {"name": "Steadfast Advance", "category": "defend", "intent_code": "defensive", "damage_type": "physical", "damage_mult": 0.0, "target_type": "self", "status_ailment": "Fortified [2 turns]"},
    "Chem-Frenzied": {"name": "Overdrive Thrash", "category": "attack", "intent_code": "heavy", "damage_type": "physical", "damage_mult": 1.35, "status_ailment": "Staggered [1 turn]"},
    "Tactician": {"name": "Tactician's Rally", "category": "support", "intent_code": "defensive", "damage_type": "physical", "damage_mult": 0.0, "target_type": "all_allies", "status_ailment": "Fortified [2 turns]"},
}


def _canon_damage_type(raw: Any, fallback: str = "physical", *, is_mundane: bool = False) -> str:
    token = str(raw or "").strip().lower()
    if token == "kinetic":
        canon = "physical"
    elif token:
        canon = resolve_canonical_element(token)
    else:
        canon = ""
    if canon not in _CANONICAL_15:
        canon = fallback if fallback in _CANONICAL_15 else "physical"
    if is_mundane and canon not in _MUNDANE_CHANNELS:
        return "physical"
    return canon


def _resolve_magic_context(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    scenario: str,
) -> tuple[str, bool, bool, bool]:
    genre_family = resolve_enemy_genre_family(scenario)
    is_mundane = is_mundane_combat_scenario(scenario) or is_mundane_combat_scenario(genre_family)
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    species_allow_magic = cc.get("allow_magic", chassis.get("allow_magic"))
    magic_enabled = (
        is_magic_enabled_scenario(scenario)
        and not is_mundane
        and (species_allow_magic is not False)
    )
    role_is_caster = bool(role.get("is_caster")) or (
        magic_enabled and bool(role.get("is_caster_when_magic_allowed"))
    )
    return genre_family, is_mundane, magic_enabled, role_is_caster


def _normalize_attack_subtype(raw_types: Sequence[Any] | None, *, fallback: str = "blunt") -> str:
    for item in raw_types or ():
        tok = str(item or "").strip().lower()
        if not tok or tok == "utility":
            continue
        sub = resolve_attack_subtype(tok)
        if sub in _VALID_ATTACK_SUBTYPES:
            return sub
        if tok in _VALID_ATTACK_SUBTYPES:
            return tok
    return fallback


def _pick_effective_element(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    *,
    locked_element: str | None,
    affixes: Sequence[str],
    is_mundane: bool,
) -> str:
    if is_mundane:
        role_id = str(role.get("role_id") or "").strip().lower()
        return "ballistic" if role_id == "marksman" else "physical"
    if locked_element:
        return _canon_damage_type(locked_element, "physical", is_mundane=False)
    for raw_aff in affixes or ():
        aff_meta = get_affix(str(raw_aff))
        elem = str((aff_meta or {}).get("element") or "").strip().lower()
        if elem in CANONICAL_ELEMENTS:
            return elem
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    for mv in cc.get("signature_moves") or ():
        if isinstance(mv, Mapping):
            dt = _canon_damage_type(mv.get("damage_type"), "physical", is_mundane=False)
            if dt in CANONICAL_ELEMENTS:
                return dt
    role_id = str(role.get("role_id") or "").strip().lower()
    if role_id == "controller":
        return "psychic"
    if role_id == "caster":
        return "arcane"
    if role_id == "support":
        return "holy"
    if role_id == "marksman":
        return "ballistic"
    return "physical"


def _build_slot1_primary(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    loadout: Mapping[str, Any],
    *,
    canon_locked: str | None,
    is_mundane: bool,
    magic_enabled: bool,
) -> dict[str, Any]:
    role_id = str(role.get("role_id") or "skirmisher").strip().lower()
    wp = loadout.get("weapon_profile") if isinstance(loadout.get("weapon_profile"), Mapping) else {}
    raw_name = str(wp.get("name") or chassis.get("display_name") or "Weapon").strip()
    range_band = str(wp.get("range_band") or "melee").strip().lower()
    raw_attack_types = wp.get("attack_types") if isinstance(wp.get("attack_types"), Sequence) and not isinstance(wp.get("attack_types"), (str, bytes)) else ()

    if magic_enabled and role_id in ("caster", "controller"):
        elem = canon_locked or ("psychic" if role_id == "controller" else _canon_damage_type(wp.get("primary_type"), "arcane"))
        adj = _ELEMENT_MOVE_ADJECTIVES.get(elem, "Arcane")
        return {
            "id": f"cantrip_{elem}",
            "name": f"{adj} Cantrip",
            "category": "spell",
            "intent_code": "magic",
            "mana_cost": 0,
            "cooldown": 0,
            "damage_mult": 0.95,
            "damage_type": elem,
            "attack_subtype": "ranged",
            "range_band": "ranged",
            "target_type": "single_enemy",
            "status_ailment": None,
        }

    # Ensure highschool/slice_of_life brawlers with attack_types=["utility"] get a clean physical melee strike.
    raw_primary = str(wp.get("primary_type") or "physical")
    if is_mundane:
        damage_type = "ballistic" if (range_band == "ranged" and raw_primary == "ballistic") else "physical"
    elif canon_locked:
        damage_type = canon_locked
    else:
        damage_type = _canon_damage_type(raw_primary, "physical", is_mundane=False)

    non_utility = [t for t in raw_attack_types if str(t or "").strip().lower() not in ("", "utility")]
    if non_utility:
        attack_subtype = _normalize_attack_subtype(non_utility, fallback="blunt")
    elif range_band == "ranged" and damage_type == "ballistic":
        attack_subtype = "ranged"
    else:
        attack_subtype = "blunt"

    strike_label = "Shot" if attack_subtype == "ranged" else "Strike"
    move_name = raw_name if strike_label.lower() in raw_name.lower() else f"{raw_name} {strike_label}"
    return {
        "id": "primary_strike",
        "name": move_name,
        "category": "attack",
        "intent_code": "basic",
        "mana_cost": 0,
        "cooldown": 0,
        "damage_mult": 1.0,
        "damage_type": damage_type,
        "attack_subtype": attack_subtype,
        "range_band": range_band,
        "target_type": "single_enemy",
        "status_ailment": None,
    }


def _normalize_move_entry(
    raw: Mapping[str, Any],
    *,
    canon_locked: str | None,
    is_mundane: bool,
    magic_enabled: bool,
    fallback_id: str,
) -> dict[str, Any]:
    category = str(raw.get("category") or "attack").strip().lower()
    is_offensive = category in ("attack", "spell", "debuff")
    raw_dt = raw.get("damage_type") or "physical"
    if canon_locked and not is_mundane and is_offensive:
        damage_type = canon_locked
    else:
        damage_type = _canon_damage_type(raw_dt, "physical", is_mundane=is_mundane)

    mana_cost = max(0, int(raw.get("mana_cost", 0) or 0))
    if is_mundane:
        mana_cost = 0
        if category == "spell":
            category = "attack"
    elif not magic_enabled and bool(raw.get("requires_magic")):
        mana_cost = 0
        if category == "spell":
            category = "attack"

    move: dict[str, Any] = {
        "id": str(raw.get("id") or fallback_id),
        "name": str(raw.get("name") or fallback_id.replace("_", " ").title()),
        "category": category,
        "intent_code": str(raw.get("intent_code") or ("magic" if category == "spell" else "basic")),
        "mana_cost": mana_cost,
        "cooldown": max(0, int(raw.get("cooldown", 2) or 0)),
        "damage_mult": float(raw.get("damage_mult", 1.0) or 0.0),
        "damage_type": damage_type,
        "target_type": str(raw.get("target_type") or "single_enemy"),
        "status_ailment": raw.get("status_ailment"),
    }
    if raw.get("attack_subtype"):
        sub = str(raw["attack_subtype"]).strip().lower()
        move["attack_subtype"] = "blunt" if sub == "utility" else sub
    if raw.get("spell_id"):
        move["spell_id"] = str(raw["spell_id"])
    if raw.get("heal_amount"):
        move["heal_amount"] = int(raw["heal_amount"])
    if raw.get("heal_pct"):
        move["heal_pct"] = float(raw["heal_pct"])
    return move


def _select_spell_move(
    role_id: str,
    tier_rank: int,
    *,
    scenario: str,
    genre_family: str,
    canon_locked: str | None,
    picker: random.Random,
    exclude_ids: set[str],
    allow_procedural_roll: bool = True,
) -> dict[str, Any]:
    spell_tier = 3 if tier_rank <= 2 else (2 if tier_rank == 3 else 1)
    want_disc = "support" if role_id == "support" else ("curse" if role_id == "controller" else "attack")
    art = _ROLE_TO_ART.get(role_id, "conduit")

    candidates: list[dict[str, Any]] = []
    source_pool = SPELL_REGISTRY if genre_family == "anomalous_incursions" else CORE_SPELLS
    for sid, sp in source_pool.items():
        if sid in exclude_ids or not isinstance(sp, Mapping):
            continue
        if str(sid).startswith(("awk_", "spirit_summon_", "pact_")):
            continue
        if sp.get("anomalous_only") and genre_family != "anomalous_incursions":
            continue
        disc = str(sp.get("discipline") or "attack").strip().lower()
        if want_disc == "support":
            if int(sp.get("heal_amount", 0) or 0) <= 0 and disc != "support":
                continue
        elif disc != want_disc:
            continue
        sp_elem = _canon_damage_type(sp.get("damage_type"), "arcane", is_mundane=False)
        if canon_locked and want_disc == "attack" and sp_elem != canon_locked:
            continue
        sp_tier = int(sp.get("tier") or 3)
        if sp_tier < spell_tier:
            continue
        candidates.append(dict(sp))

    chosen: dict[str, Any] | None = None
    if candidates and (not allow_procedural_roll or picker.random() < 0.70 or canon_locked):
        # Prefer closest matching tier, then healing spells for support.
        candidates.sort(key=lambda s: (
            abs(int(s.get("tier") or 3) - spell_tier),
            0 if (want_disc == "support" and int(s.get("heal_amount", 0) or 0) > 0) else 1,
            str(s.get("id") or ""),
        ))
        top_slice = candidates[: min(4, len(candidates))]
        chosen = picker.choice(top_slice)
    else:
        proc_elem = canon_locked if (canon_locked and canon_locked in CANONICAL_ELEMENTS) else (
            "holy" if role_id == "support" else ("psychic" if role_id == "controller" else "arcane")
        )
        chosen = generate_procedural_spell(
            scenario=scenario,
            tier=spell_tier,
            art=art,
            element=proc_elem,
            seed=picker.getrandbits(32),
        )

    disc = str(chosen.get("discipline") or "attack").strip().lower()
    heal_amt = int(chosen.get("heal_amount", 0) or 0)
    is_heal = heal_amt > 0
    is_support = disc == "support" or is_heal
    category = "heal" if is_heal else ("support" if is_support else ("debuff" if disc == "curse" else "spell"))
    raw_tt = str(chosen.get("target_type") or "single").strip().lower()
    if is_support:
        target_type = "all_allies" if chosen.get("aoe_party") else "single_ally"
    elif raw_tt == "aoe":
        target_type = "aoe_enemy"
    else:
        target_type = "single_enemy"

    damage_type = (
        canon_locked
        if (canon_locked and not is_support)
        else _canon_damage_type(chosen.get("damage_type"), "arcane", is_mundane=False)
    )
    power_mult = 0.0 if is_support else float(chosen.get("power_mult", 1.2) or 1.2)
    return {
        "id": str(chosen.get("id") or f"spell_{role_id}"),
        "spell_id": str(chosen.get("id") or f"spell_{role_id}"),
        "name": str(chosen.get("name") or "Arcane Spell"),
        "category": category,
        "intent_code": "defensive" if is_support else "magic",
        "mana_cost": max(4, int(chosen.get("mp_cost", 10) or 10)),
        "cooldown": 2 if not is_support else 3,
        "damage_mult": round(power_mult, 2),
        "damage_type": damage_type,
        "heal_amount": heal_amt,
        "target_type": target_type,
        "status_ailment": chosen.get("status_ailment"),
    }


def _select_role_tactical_move(
    role: Mapping[str, Any],
    loadout: Mapping[str, Any],
    tier_rank: int,
    *,
    scenario: str,
    genre_family: str,
    is_mundane: bool,
    magic_enabled: bool,
    role_is_caster: bool,
    canon_locked: str | None,
    exclude_ids: set[str],
    picker: random.Random,
) -> dict[str, Any]:
    role_id = str(role.get("role_id") or "skirmisher").strip().lower()
    if magic_enabled and (role_id in ("caster", "support", "controller") or role_is_caster):
        return _select_spell_move(
            role_id,
            tier_rank,
            scenario=scenario,
            genre_family=genre_family,
            canon_locked=canon_locked,
            picker=picker,
            exclude_ids=exclude_ids,
        )

    equipped = loadout.get("equipped_items") if isinstance(loadout.get("equipped_items"), Mapping) else {}
    wp = loadout.get("weapon_profile") if isinstance(loadout.get("weapon_profile"), Mapping) else {}
    ap = loadout.get("armor_profile") if isinstance(loadout.get("armor_profile"), Mapping) else {}
    has_shield = bool(equipped.get("offhand")) or int(ap.get("block_chance", 0) or 0) > 0
    is_ranged = str(wp.get("range_band") or "melee").strip().lower() == "ranged"

    mundane_skills = list(role.get("tactical_skills_mundane") or ())
    default_skills = list(role.get("tactical_skills") or ())

    candidate_pools = (mundane_skills, default_skills) if (not magic_enabled and mundane_skills) else (default_skills, mundane_skills)
    valid: list[Mapping[str, Any]] = []
    for pool in candidate_pools:
        for sk in pool:
            if not isinstance(sk, Mapping):
                continue
            if sk.get("requires_magic") and not magic_enabled:
                continue
            if sk.get("requires_shield") and not has_shield:
                continue
            if sk.get("requires_ranged") and not is_ranged:
                continue
            if is_mundane and int(sk.get("mana_cost", 0) or 0) > 0:
                continue
            valid.append(sk)
        if valid:
            break

    if valid:
        chosen = valid[0]
        return _normalize_move_entry(
            chosen,
            canon_locked=canon_locked,
            is_mundane=is_mundane,
            magic_enabled=magic_enabled,
            fallback_id=f"role_{role_id}_tactic",
        )

    if role_id == "support":
        return {
            "id": "role_field_patch",
            "name": "Quick Bandage & Rally",
            "category": "heal",
            "intent_code": "defensive",
            "mana_cost": 0,
            "cooldown": 3,
            "damage_mult": 0.0,
            "damage_type": "physical",
            "target_type": "single_ally",
            "status_ailment": "Fortified [1 turn]",
        }
    return {
        "id": f"role_{role_id}_guard",
        "name": "Defensive Stance",
        "category": "defend",
        "intent_code": "defensive",
        "mana_cost": 0,
        "cooldown": 2,
        "damage_mult": 0.0,
        "damage_type": "physical",
        "target_type": "self",
        "status_ailment": "Fortified [1 turn]",
    }


def _build_affix_or_veteran_move(
    role_id: str,
    tier_rank: int,
    *,
    scenario: str,
    genre_family: str,
    affixes: Sequence[str],
    canon_locked: str | None,
    is_mundane: bool,
    magic_enabled: bool,
    exclude_ids: set[str],
    picker: random.Random,
) -> dict[str, Any]:
    for raw_aff in affixes or ():
        aff_meta = get_affix(str(raw_aff))
        aff_key = str((aff_meta or {}).get("affix_id") or raw_aff)
        tpl = _AFFIX_MOVE_TEMPLATES.get(aff_key)
        if not tpl:
            continue
        move_id = f"affix_{aff_key.lower().replace('-', '_')}"
        if move_id in exclude_ids:
            continue
        if is_mundane and not bool((aff_meta or {}).get("allow_mundane", False)):
            continue
        raw_entry: dict[str, Any] = {
            "id": move_id,
            "mana_cost": 0 if is_mundane or tpl.get("category") != "spell" else 10,
            "cooldown": 3,
            "target_type": tpl.get("target_type", "single_enemy"),
            **tpl,
        }
        return _normalize_move_entry(
            raw_entry,
            canon_locked=canon_locked,
            is_mundane=is_mundane,
            magic_enabled=magic_enabled,
            fallback_id=move_id,
        )

    if magic_enabled and role_id in ("caster", "support", "controller"):
        return _select_spell_move(
            role_id,
            tier_rank,
            scenario=scenario,
            genre_family=genre_family,
            canon_locked=canon_locked,
            picker=picker,
            exclude_ids=exclude_ids,
            allow_procedural_roll=True,
        )

    vet = _ROLE_VETERAN_MOVES.get(role_id, _ROLE_VETERAN_MOVES["skirmisher"])
    return _normalize_move_entry(
        vet,
        canon_locked=canon_locked,
        is_mundane=is_mundane,
        magic_enabled=magic_enabled,
        fallback_id=str(vet["id"]),
    )


def build_enemy_move_kit(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    loadout: Mapping[str, Any],
    level: int,
    tier_rank: int,
    *,
    scenario: str = "fantasy",
    affixes: Sequence[str] = (),
    locked_element: str | None = None,
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Assemble a 3-5 slot canonical-element enemy combat_loadout kit."""
    _ = level  # Reserved for tier/level-scaled move metadata.
    picker = rng if rng is not None else random.Random()
    eff_tier = max(1, min(5, int(tier_rank or 2)))
    role_id = str(role.get("role_id") or "skirmisher").strip().lower()
    genre_family, is_mundane, magic_enabled, role_is_caster = _resolve_magic_context(chassis, role, scenario)
    canon_locked = (
        _canon_damage_type(locked_element, "physical", is_mundane=False)
        if (locked_element and not is_mundane)
        else None
    )

    kit: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _append(move: dict[str, Any]) -> None:
        mid = str(move.get("id") or f"move_{len(kit) + 1}")
        if mid in seen_ids:
            mid = f"{mid}_{len(kit) + 1}"
            move = dict(move, id=mid)
        seen_ids.add(mid)
        kit.append(move)

    # Slot 1: Primary weapon/anatomical strike or 0-MP cantrip.
    _append(
        _build_slot1_primary(
            chassis,
            role,
            loadout,
            canon_locked=canon_locked,
            is_mundane=is_mundane,
            magic_enabled=magic_enabled,
        )
    )

    # Slot 2: Species signature move.
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    sig_moves = [m for m in (cc.get("signature_moves") or ()) if isinstance(m, Mapping)]
    if sig_moves:
        _append(
            _normalize_move_entry(
                sig_moves[0],
                canon_locked=canon_locked,
                is_mundane=is_mundane,
                magic_enabled=magic_enabled,
                fallback_id="species_signature",
            )
        )
    else:
        sp_label = str(chassis.get("display_name") or "Foe").strip()
        _append(
            _normalize_move_entry(
                {
                    "id": "species_signature",
                    "name": f"{sp_label} Gambit",
                    "category": "attack",
                    "intent_code": "heavy",
                    "mana_cost": 0,
                    "cooldown": 3,
                    "damage_mult": 1.15,
                    "damage_type": canon_locked or "physical",
                    "target_type": "single_enemy",
                },
                canon_locked=canon_locked,
                is_mundane=is_mundane,
                magic_enabled=magic_enabled,
                fallback_id="species_signature",
            )
        )

    # Slot 3: Role tactical skill or real spell from SPELL_REGISTRY / procedural generator.
    _append(
        _select_role_tactical_move(
            role,
            loadout,
            eff_tier,
            scenario=scenario,
            genre_family=genre_family,
            is_mundane=is_mundane,
            magic_enabled=magic_enabled,
            role_is_caster=role_is_caster,
            canon_locked=canon_locked,
            exclude_ids=seen_ids,
            picker=picker,
        )
    )

    # Slot 4 (Tier 3+): Affix-powered or veteran secondary move.
    if eff_tier >= 3:
        _append(
            _build_affix_or_veteran_move(
                role_id,
                eff_tier,
                scenario=scenario,
                genre_family=genre_family,
                affixes=affixes,
                canon_locked=canon_locked,
                is_mundane=is_mundane,
                magic_enabled=magic_enabled,
                exclude_ids=seen_ids,
                picker=picker,
            )
        )

    # Slot 5 (Tier 4+ Boss/Miniboss): Themed signature finisher inside 3..5 bounds.
    if eff_tier >= 4 and len(kit) < 5:
        tele = build_boss_telegraph_spec(
            chassis,
            role,
            eff_tier,
            locked_element=canon_locked,
            name=str(chassis.get("display_name") or "Boss"),
        )
        if tele:
            _append({
                "id": "boss_supreme_telegraph",
                "name": tele["supreme_skill_name"],
                "category": "spell" if (magic_enabled and role_id in ("caster", "controller")) else "attack",
                "intent_code": "magic" if (magic_enabled and role_id in ("caster", "controller")) else "heavy",
                "mana_cost": 0,
                "cooldown": 3,
                "damage_mult": float(tele["damage_mult"]),
                "damage_type": _canon_damage_type(tele["damage_type"], "physical", is_mundane=is_mundane),
                "target_type": "aoe_enemy" if tele["aoe_splash"] else "single_enemy",
                "status_ailment": tele["status_ailment"],
            })

    # Safety floor/ceiling: always 3..5 entries with 1-indexed slots.
    while len(kit) < 3:
        _append({
            "id": f"tactical_feint_{len(kit) + 1}",
            "name": "Guarded Strike",
            "category": "attack",
            "intent_code": "basic",
            "mana_cost": 0,
            "cooldown": 1,
            "damage_mult": 1.0,
            "damage_type": canon_locked or "physical",
            "target_type": "single_enemy",
            "status_ailment": None,
        })

    trimmed = kit[:5]
    for idx, mv in enumerate(trimmed):
        mv["slot"] = idx + 1
    return trimmed


def build_boss_telegraph_spec(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    tier_rank: int,
    *,
    locked_element: str | None = None,
    name: str = "Boss",
) -> dict[str, Any] | None:
    """Build a themed non-generic Boss telegraph specification for `tier_rank >= 4`."""
    eff_tier = int(tier_rank or 1)
    if eff_tier < 4:
        return None
    genre_family = str(chassis.get("genre_family") or "fantasy").strip().lower()
    is_mundane = is_mundane_combat_scenario(genre_family)
    elem = _pick_effective_element(
        chassis,
        role,
        locked_element=locked_element,
        affixes=(),
        is_mundane=is_mundane,
    )
    role_id = str(role.get("role_id") or "brute").strip().lower()
    sp_display = str(chassis.get("display_name") or name or "Sovereign").strip()
    adj = _ELEMENT_MOVE_ADJECTIVES.get(elem, "Iron")
    noun = _ROLE_SUPREME_NOUNS.get(role_id, "Dominion Break")
    skill_name = f"{adj} {sp_display} {noun}".strip()
    if "cataclysmic onslaught" in skill_name.lower() or skill_name == f"{name}'s Cataclysmic Onslaught":
        skill_name = f"{sp_display} Sovereign Breaker"

    sig_ailment = ELEMENT_SIGNATURE_AILMENTS.get(elem)
    status_ailment = f"{sig_ailment} [2 turns]" if sig_ailment else "Staggered [1 turn]"
    return {
        "supreme_skill_name": skill_name,
        "supreme_skill_label": f"charging {skill_name}",
        "name": skill_name,
        "damage_type": _canon_damage_type(elem, "physical", is_mundane=is_mundane),
        "damage_mult": 1.85 if eff_tier == 4 else 2.15,
        "status_ailment": status_ailment,
        "aoe_splash": bool(eff_tier >= 5 or role_id in ("caster", "controller", "swarmer")),
        "trigger_hp_pct": 0.50,
    }


def build_boss_phase2_shift_spec(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    tier_rank: int,
    *,
    locked_element: str | None = None,
) -> dict[str, Any] | None:
    """Build a role-driven Boss Phase-2 shift spec triggered once at <=50% HP for `tier_rank >= 4`."""
    eff_tier = int(tier_rank or 1)
    if eff_tier < 4:
        return None
    genre_family = str(chassis.get("genre_family") or "fantasy").strip().lower()
    is_mundane = is_mundane_combat_scenario(genre_family)
    role_id = str(role.get("role_id") or "brute").strip().lower()
    elem = _pick_effective_element(
        chassis,
        role,
        locked_element=locked_element,
        affixes=(),
        is_mundane=is_mundane,
    )
    sp_id = str(chassis.get("species_id") or "fantasy_goblin")
    sp_label = str(chassis.get("display_name") or "Boss").strip()

    if role_id in ("support", "swarmer"):
        summon_count = 1 if eff_tier == 4 else 2
        return {
            "shift_kind": "summon_minions",
            "trigger_hp_pct": 0.50,
            "one_time": True,
            "summon_count": summon_count,
            "max_living_enemies": 5,
            "summon_species_id": sp_id,
            "summon_role_id": "swarmer" if role_id == "swarmer" else "skirmisher",
            "reinforcement_flag": "is_phase2_reinforcement",
            "damage_type": _canon_damage_type(elem, "physical", is_mundane=is_mundane),
            "label": f"{sp_label} calls {summon_count} reinforcements!",
        }

    if role_id in ("caster", "controller"):
        aura_elem = elem if elem in CANONICAL_ELEMENTS else "arcane"
        adj = _ELEMENT_MOVE_ADJECTIVES.get(aura_elem, "Arcane")
        # Avoid DoT fallback matching on "venom" in status_effects.STATUS_REGISTRY.
        aura_adj = "Blighted" if aura_elem == "bio" else adj
        return {
            "shift_kind": "elemental_overcharge",
            "trigger_hp_pct": 0.50,
            "one_time": True,
            "element": aura_elem,
            "damage_type": aura_elem,
            "damage_mult_bonus": 0.20,
            "aura_status": f"{aura_adj} Overcharge [+15% MATK] [3 turns]",
            "label": f"{sp_label} triggers {aura_adj} Overcharge!",
        }

    if role_id in ("vanguard", "marksman"):
        return {
            "shift_kind": "fortified_stance",
            "trigger_hp_pct": 0.50,
            "one_time": True,
            "damage_type": _canon_damage_type(elem, "physical", is_mundane=is_mundane),
            "status_effect": "Fortified [+25% DEF] [+10% ATK] [3 turns]",
            "label": f"{sp_label} locks into a Fortified stance!",
        }

    return {
        "shift_kind": "enraged_stance",
        "trigger_hp_pct": 0.50,
        "one_time": True,
        "damage_type": _canon_damage_type(elem, "physical", is_mundane=is_mundane),
        "status_effect": "Enraged [+15% ATK] [-10% EVA] [+0% DMG] [3 turns]",
        "label": f"{sp_label} enters an Enraged frenzy!",
    }


__all__ = [
    "build_boss_phase2_shift_spec",
    "build_boss_telegraph_spec",
    "build_enemy_move_kit",
]
