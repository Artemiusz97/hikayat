"""Full-parity Anomalous Blueprint & Canonical Folklore enemy bridge.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`,
and zero top-level imports from `mechanics.world` or `mechanics.combat` to prevent
circular import cycles across packages.
"""
from __future__ import annotations

import copy
import hashlib
import math
import random
import re
from typing import Any, Mapping, Sequence

from content.namegen.enemy_names import generate_enemy_name
from localization import translate_affix
from mechanics.attributes import compute_role_vitals, scale_virtual_loadout
from mechanics.attributes.constants import MAX_STAT_VALUE
from mechanics.enemies.catalog import (
    get_role,
    map_legacy_archetype_to_role,
    resolve_enemy_genre_family,
)
from mechanics.enemies.equipment import (
    _normalize_armor_dts,
    _normalize_weapon_bonuses,
    build_visible_gear_summary,
)
from mechanics.enemies.moves import (
    build_boss_phase2_shift_spec,
    build_boss_telegraph_spec,
    build_enemy_move_kit,
)
from mechanics.enemies.npc_bridge import attach_npc_identity
from mechanics.enemies.stats import (
    MIN_ENEMY_HP,
    build_unified_enemy_stats,
    resolve_role_tier,
)
from mechanics.enemies.taxonomy import (
    derive_chassis_status_immunities,
    is_incorporeal_combatant,
)
from mechanics.system.elements import (
    ALL_CANONICAL_DAMAGE_TYPES,
    resolve_attack_subtype,
    resolve_canonical_element,
)

_CANONICAL_15: frozenset[str] = frozenset(ALL_CANONICAL_DAMAGE_TYPES)
_VALID_ARCHETYPES: frozenset[str] = frozenset({"Caster", "Brute", "Void Swarm", "Stalker"})
_MIN_HP_SCALE: float = 0.75
_MAX_HP_SCALE: float = 1.30
_MIN_FLOOR_PCT_SAME_DAY: float = 0.30
_NON_LETHAL_SUBDUE_MULT: float = 0.72

_SEMANTIC_TIERS: dict[int, str] = {
    1: "minion",
    2: "standard",
    3: "elite",
    4: "miniboss",
    5: "boss",
}

_ARCHETYPE_TO_ROLE: dict[str, str] = {
    "Caster": "caster",
    "Brute": "brute",
    "Void Swarm": "swarmer",
    "Stalker": "stalker",
}

_CASTER_FORMS: frozenset[str] = frozenset({
    "memetic_sensory_hazard",
    "possessed_media_device",
    "spectral_apparition",
    "astral_polyhedron",
    "phantom_procession",
    "acoustic_dead_zone",
    "illusory_market_mirage",
    "chromatic_bleed_rift",
    "mirror_corridor_fracture",
    "endless_book_scroll",
    "clockwork_astrolabe",
    "spatial_geometry_loop",
    "localized_weather_anomaly",
    "temporal_echo_zone",
    "gravity_hume_distortion",
})

_BRUTE_FORMS: frozenset[str] = frozenset({
    "cursed_vehicle",
    "anatomical_amalgam",
    "architectural_fixture",
    "skeletal_leviathan",
    "anomalous_vending_kiosk",
    "threshold_warden",
})

_SWARM_FORMS: frozenset[str] = frozenset({"parasitic_colony", "origami_effigy"})

_FOLKLORE_WEAPON_PROFILES: dict[str, dict[str, Any]] = {
    "folk_kuchisake_onna": {
        "name": "Tailor's Shears",
        "archetype": "dagger",
        "handedness": "1H",
        "attack_types": ["slash", "thrust"],
        "range_band": "melee",
        "crit_bonus": 8,
        "armor_penetration": 0.15,
        "on_hit_debuffs": ["Bleeding [2 turns]"],
        "multiplier": 1.08,
    },
    "folk_dullahan": {
        "name": "Spine-Whip",
        "archetype": "whip",
        "handedness": "1H",
        "attack_types": ["slash", "blunt"],
        "range_band": "reach",
        "crit_bonus": 6,
        "armor_penetration": 0.12,
        "on_hit_debuffs": ["Staggered [1 turn]"],
        "multiplier": 1.12,
    },
    "folk_oni": {
        "name": "Iron Kanabo",
        "archetype": "mace",
        "handedness": "2H",
        "attack_types": ["blunt"],
        "range_band": "melee",
        "crit_bonus": 5,
        "armor_penetration": 0.15,
        "on_hit_debuffs": ["Staggered [1 turn]"],
        "multiplier": 1.15,
    },
    "folk_tengu": {
        "name": "Tengu Blade-Fan",
        "archetype": "shortsword",
        "handedness": "1H",
        "attack_types": ["slash"],
        "range_band": "reach",
        "crit_bonus": 6,
        "armor_penetration": 0.10,
        "on_hit_debuffs": ["Disoriented [1 turn]"],
        "multiplier": 1.08,
    },
    "folk_heibai_watch": {
        "name": "Soul-Shackle Staff",
        "archetype": "staff",
        "handedness": "2H",
        "attack_types": ["blunt"],
        "range_band": "reach",
        "crit_bonus": 4,
        "armor_penetration": 0.10,
        "on_hit_debuffs": ["Weakened [2 turns]"],
        "multiplier": 1.05,
    },
    "folk_el_silbon": {
        "name": "Bone-Sack Flail",
        "archetype": "mace",
        "handedness": "1H",
        "attack_types": ["blunt"],
        "range_band": "melee",
        "crit_bonus": 5,
        "armor_penetration": 0.12,
        "on_hit_debuffs": ["Bleeding [2 turns]"],
        "multiplier": 1.08,
    },
    "folk_hantu_raya": {
        "name": "Phantom Iron Club",
        "archetype": "mace",
        "handedness": "2H",
        "attack_types": ["blunt"],
        "range_band": "melee",
        "crit_bonus": 4,
        "armor_penetration": 0.12,
        "on_hit_debuffs": ["Staggered [1 turn]"],
        "multiplier": 1.12,
    },
}

_FORM_NATURAL_WEAPONS: dict[str, tuple[str, list[str], str]] = {
    "humanoid_doppelganger": ("Mimic Talons", ["slash"], "melee"),
    "spectral_apparition": ("Spectral Grasp", ["slash"], "reach"),
    "cryptid_therian": ("Rending Claws", ["slash", "thrust"], "melee"),
    "folklore_chimera": ("Chimeric Fangs", ["thrust", "blunt"], "melee"),
    "parasitic_colony": ("Swarm Mandibles", ["thrust"], "melee"),
    "anatomical_amalgam": ("Sinew Lash", ["blunt"], "reach"),
    "porcelain_automaton": ("Cracked Porcelain Fist", ["blunt"], "melee"),
    "shadow_silhouette": ("Umbral Tendril", ["slash"], "reach"),
    "mimic_flora": ("Barbed Vine Whip", ["slash", "thrust"], "reach"),
    "origami_effigy": ("Razor Paper Fold", ["slash"], "melee"),
    "acoustic_predator": ("Concussive Shriek", ["blunt"], "ranged"),
    "threshold_warden": ("Warden's Grasp", ["blunt"], "reach"),
    "skeletal_leviathan": ("Ossified Jaw", ["thrust", "blunt"], "reach"),
    "astral_polyhedron": ("Refracted Facet Beam", ["thrust"], "ranged"),
    "cursed_vehicle": ("Spectral Bumper Ram", ["blunt"], "melee"),
    "haunted_furniture": ("Splintered Drawer Slam", ["blunt"], "melee"),
    "possessed_media_device": ("Static Feedback Arc", ["blunt"], "ranged"),
    "impossible_weapon_relic": ("Phantom Edge", ["slash", "thrust"], "melee"),
    "architectural_fixture": ("Masonry Crush", ["blunt"], "reach"),
    "cursed_garment_mask": ("Suffocating Fold", ["blunt"], "melee"),
    "anomalous_vending_kiosk": ("Pressurized Can Volley", ["blunt"], "ranged"),
    "sealed_apothecary_vessel": ("Cursed Vapor Jet", ["blunt"], "ranged"),
    "endless_book_scroll": ("Binding Ribbon Lash", ["slash"], "reach"),
    "clockwork_astrolabe": ("Pendulum Arc Sweep", ["slash"], "reach"),
    "spatial_geometry_loop": ("Euclidean Shear", ["slash"], "ranged"),
    "memetic_sensory_hazard": ("Cognito Spike", ["thrust"], "ranged"),
    "localized_weather_anomaly": ("Squall Lash", ["blunt"], "ranged"),
    "temporal_echo_zone": ("Chronal Snap", ["slash"], "ranged"),
    "gravity_hume_distortion": ("Vector Crush", ["blunt"], "ranged"),
    "phantom_procession": ("Procession Surge", ["blunt"], "reach"),
    "acoustic_dead_zone": ("Silence Implosion", ["blunt"], "ranged"),
    "illusory_market_mirage": ("False-Coin Barrage", ["thrust"], "ranged"),
    "chromatic_bleed_rift": ("Spectrum Sear", ["slash"], "ranged"),
    "mirror_corridor_fracture": ("Glass-Shard Volley", ["slash", "thrust"], "ranged"),
}

_FOLKLORE_SIGNATURE_MOVES: dict[str, dict[str, Any]] = {
    "folk_kuchisake_onna": {
        "id": "ear_to_ear_snip",
        "name": "Ear-to-Ear Snip",
        "category": "attack",
        "intent_code": "ambush",
        "mana_cost": 0,
        "cooldown": 2,
        "damage_mult": 1.28,
        "damage_type": "physical",
        "attack_subtype": "slash",
        "target_type": "single_enemy",
        "status_ailment": "Bleeding [2 turns]",
    },
    "folk_dullahan": {
        "id": "dullahan_spine_lash",
        "name": "Spine-Whip Decree",
        "category": "attack",
        "intent_code": "heavy",
        "mana_cost": 10,
        "cooldown": 3,
        "damage_mult": 1.32,
        "damage_type": "dark",
        "attack_subtype": "slash",
        "target_type": "single_enemy",
        "status_ailment": "Staggered [1 turn]",
    },
    "folk_la_llorona": {
        "id": "llorona_wailing_flood",
        "name": "Wailing Flood",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 3,
        "damage_mult": 1.25,
        "damage_type": "water",
        "target_type": "aoe_enemy",
        "status_ailment": "Soaked [2 turns]",
    },
    "folk_el_silbon": {
        "id": "silbon_distant_whistle",
        "name": "Distant Whistle",
        "category": "attack",
        "intent_code": "ambush",
        "mana_cost": 0,
        "cooldown": 3,
        "damage_mult": 1.24,
        "damage_type": "wind",
        "target_type": "single_enemy",
        "status_ailment": "Disoriented [2 turns]",
    },
    "folk_yuki_onna": {
        "id": "yuki_whiteout_breath",
        "name": "Whiteout Breath",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 14,
        "cooldown": 3,
        "damage_mult": 1.28,
        "damage_type": "ice",
        "target_type": "aoe_enemy",
        "status_ailment": "Chilled [2 turns]",
    },
    "folk_penanggalan": {
        "id": "penang_tendril_drain",
        "name": "Detached Tendril Drain",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 2,
        "damage_mult": 1.22,
        "damage_type": "bio",
        "target_type": "single_enemy",
        "status_ailment": "Poisoned [2 turns]",
    },
    "folk_pontianak": {
        "id": "pontianak_banshee_wail",
        "name": "Midnight Shriek",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 3,
        "damage_mult": 1.24,
        "damage_type": "wind",
        "target_type": "aoe_enemy",
        "status_ailment": "Disoriented [1 turn]",
    },
    "folk_kitsune": {
        "id": "kitsune_foxfire",
        "name": "Foxfire Mirage",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 2,
        "damage_mult": 1.24,
        "damage_type": "fire",
        "target_type": "single_enemy",
        "status_ailment": "Burned [2 turns]",
    },
    "folk_huli_jing": {
        "id": "huli_nine_tail_charm",
        "name": "Nine-Tail Charm",
        "category": "debuff",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 3,
        "damage_mult": 1.12,
        "damage_type": "psychic",
        "target_type": "single_enemy",
        "status_ailment": "Confused [2 turns]",
    },
    "folk_aka_manto": {
        "id": "aka_manto_verdict",
        "name": "Red-or-Blue Verdict",
        "category": "attack",
        "intent_code": "ambush",
        "mana_cost": 10,
        "cooldown": 3,
        "damage_mult": 1.26,
        "damage_type": "dark",
        "target_type": "single_enemy",
        "status_ailment": "Bleeding [2 turns]",
    },
    "folk_mothman": {
        "id": "mothman_prophetic_static",
        "name": "Prophetic Static",
        "category": "spell",
        "intent_code": "magic",
        "mana_cost": 12,
        "cooldown": 3,
        "damage_mult": 1.24,
        "damage_type": "electric",
        "target_type": "aoe_enemy",
        "status_ailment": "Shocked [2 turns]",
    },
}

_FORM_SIGNATURE_MOVES: dict[str, dict[str, Any]] = {
    "humanoid_doppelganger": {"id": "form_uncanny_lunge", "name": "Uncanny Lunge", "category": "attack", "intent_code": "ambush", "damage_mult": 1.20, "status_ailment": "Exposed [1 turn]"},
    "spectral_apparition": {"id": "form_chill_phase", "name": "Phase-Chill Reach", "category": "spell", "intent_code": "magic", "damage_mult": 1.18, "status_ailment": "Weakened [2 turns]"},
    "cryptid_therian": {"id": "form_feral_pounce", "name": "Feral Pounce", "category": "attack", "intent_code": "ambush", "damage_mult": 1.22, "status_ailment": "Bleeding [2 turns]"},
    "folklore_chimera": {"id": "form_rending_snap", "name": "Rending Snap", "category": "attack", "intent_code": "heavy", "damage_mult": 1.24, "status_ailment": "Bleeding [1 turn]"},
    "parasitic_colony": {"id": "form_brood_engulf", "name": "Brood Engulf", "category": "attack", "intent_code": "swarm", "damage_mult": 1.14, "status_ailment": "Swarmed [2 turns]"},
    "anatomical_amalgam": {"id": "form_flailing_surge", "name": "Amalgam Crush", "category": "attack", "intent_code": "heavy", "damage_mult": 1.26, "status_ailment": "Staggered [1 turn]"},
    "porcelain_automaton": {"id": "form_kiln_slam", "name": "Kiln-Cracked Slam", "category": "attack", "intent_code": "defensive", "damage_mult": 1.18, "status_ailment": "Staggered [1 turn]"},
    "shadow_silhouette": {"id": "form_dusk_skewer", "name": "Shadow Skewer", "category": "attack", "intent_code": "ambush", "damage_mult": 1.20, "status_ailment": "Blinded [1 turn]"},
    "mimic_flora": {"id": "form_snare_tendril", "name": "Snaring Tendril", "category": "attack", "intent_code": "basic", "damage_mult": 1.16, "status_ailment": "Slowed [2 turns]"},
    "origami_effigy": {"id": "form_paper_flurry", "name": "Paper-Edge Flurry", "category": "attack", "intent_code": "swarm", "damage_mult": 1.15, "status_ailment": "Bleeding [2 turns]"},
    "acoustic_predator": {"id": "form_dissonant_echo", "name": "Dissonant Echo", "category": "spell", "intent_code": "magic", "damage_mult": 1.18, "status_ailment": "Disoriented [2 turns]"},
    "threshold_warden": {"id": "form_gate_rebuke", "name": "Threshold Rebuke", "category": "attack", "intent_code": "heavy", "damage_mult": 1.22, "status_ailment": "Staggered [1 turn]"},
    "skeletal_leviathan": {"id": "form_marrow_sweep", "name": "Marrow Sweep", "category": "attack", "intent_code": "heavy", "damage_mult": 1.25, "status_ailment": "Staggered [1 turn]"},
    "astral_polyhedron": {"id": "form_prism_pulse", "name": "Prismatic Pulse", "category": "spell", "intent_code": "magic", "damage_mult": 1.22, "status_ailment": "Disrupted [2 turns]"},
    "cursed_vehicle": {"id": "form_headlight_charge", "name": "High-Beam Charge", "category": "attack", "intent_code": "heavy", "damage_mult": 1.28, "status_ailment": "Blinded [1 turn]"},
    "haunted_furniture": {"id": "form_slam_trap", "name": "Shutter Slam", "category": "attack", "intent_code": "heavy", "damage_mult": 1.16, "status_ailment": "Staggered [1 turn]"},
    "possessed_media_device": {"id": "form_signal_burst", "name": "Broadcast Static", "category": "debuff", "intent_code": "magic", "damage_mult": 1.12, "status_ailment": "Confused [1 turn]"},
    "impossible_weapon_relic": {"id": "form_relic_draw", "name": "Self-Drawn Slash", "category": "attack", "intent_code": "ambush", "damage_mult": 1.24, "status_ailment": "Bleeding [2 turns]"},
    "architectural_fixture": {"id": "form_collapse_drop", "name": "Keystone Drop", "category": "attack", "intent_code": "heavy", "damage_mult": 1.26, "status_ailment": "Staggered [1 turn]"},
    "cursed_garment_mask": {"id": "form_binding_drape", "name": "Binding Drape", "category": "debuff", "intent_code": "ambush", "damage_mult": 1.14, "status_ailment": "Blinded [2 turns]"},
    "anomalous_vending_kiosk": {"id": "form_vend_salvo", "name": "Malfunction Salvo", "category": "attack", "intent_code": "basic", "damage_mult": 1.16, "status_ailment": "Soaked [2 turns]"},
    "sealed_apothecary_vessel": {"id": "form_uncorked_fume", "name": "Uncorked Vapor", "category": "spell", "intent_code": "magic", "damage_mult": 1.18, "status_ailment": "Poisoned [2 turns]"},
    "endless_book_scroll": {"id": "form_verse_bind", "name": "Infinite Verse", "category": "debuff", "intent_code": "magic", "damage_mult": 1.12, "status_ailment": "Confused [2 turns]"},
    "clockwork_astrolabe": {"id": "form_orbit_shear", "name": "Orbital Shear", "category": "spell", "intent_code": "magic", "damage_mult": 1.20, "status_ailment": "Disoriented [1 turn]"},
    "spatial_geometry_loop": {"id": "form_non_euclidean_fold", "name": "Non-Euclidean Fold", "category": "spell", "intent_code": "magic", "damage_mult": 1.22, "status_ailment": "Disoriented [2 turns]"},
    "memetic_sensory_hazard": {"id": "form_cognito_flare", "name": "Cognito Flare", "category": "debuff", "intent_code": "magic", "damage_mult": 1.15, "status_ailment": "Confused [2 turns]"},
    "localized_weather_anomaly": {"id": "form_squall_burst", "name": "Micro-Squall", "category": "spell", "intent_code": "magic", "damage_mult": 1.20, "status_ailment": "Soaked [2 turns]"},
    "temporal_echo_zone": {"id": "form_rewind_lash", "name": "Rewind Lash", "category": "spell", "intent_code": "magic", "damage_mult": 1.18, "status_ailment": "Slowed [2 turns]"},
    "gravity_hume_distortion": {"id": "form_well_crush", "name": "Hume-Well Crush", "category": "spell", "intent_code": "magic", "damage_mult": 1.24, "status_ailment": "Staggered [1 turn]"},
    "phantom_procession": {"id": "form_march_toll", "name": "Procession Toll", "category": "spell", "intent_code": "magic", "damage_mult": 1.18, "status_ailment": "Weakened [2 turns]"},
    "acoustic_dead_zone": {"id": "form_hush_pulse", "name": "Null-Sound Pulse", "category": "debuff", "intent_code": "magic", "damage_mult": 1.14, "status_ailment": "Disrupted [2 turns]"},
    "illusory_market_mirage": {"id": "form_mirage_toll", "name": "Mirage Toll", "category": "debuff", "intent_code": "magic", "damage_mult": 1.15, "status_ailment": "Confused [1 turn]"},
    "chromatic_bleed_rift": {"id": "form_hue_seep", "name": "Chromatic Seep", "category": "spell", "intent_code": "magic", "damage_mult": 1.20, "status_ailment": "Blinded [1 turn]"},
    "mirror_corridor_fracture": {"id": "form_shard_echo", "name": "Mirror-Shard Echo", "category": "spell", "intent_code": "magic", "damage_mult": 1.20, "status_ailment": "Exposed [2 turns]"},
}

_LEAK_TAG_RE: re.Pattern[str] = re.compile(r"\[[A-Z_]+_JSON\]|\b(?:HP|MP|DT|ATK|MATK|DC)\b|\d+")
_DISALLOWED_ATK_TAGS: frozenset[str] = frozenset({"slash", "thrust", "blunt", "hack", "strike", "ranged"})


def _stable_seed(seed_str: str) -> int:
    digest = hashlib.sha256(str(seed_str or "hikayat_anomaly").encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def _canon_elem(raw: Any, fallback: str = "arcane") -> str:
    tok = str(raw or "").strip().lower()
    if not tok:
        return fallback if fallback in _CANONICAL_15 else "arcane"
    if tok == "kinetic":
        return "physical"
    canon = resolve_canonical_element(tok)
    if canon in _CANONICAL_15:
        return canon
    return fallback if fallback in _CANONICAL_15 else "arcane"


def _canon_elem_list(items: Sequence[Any] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items or ():
        tok = str(raw or "").strip().lower()
        if not tok:
            continue
        canon = _canon_elem(tok, fallback="")
        if canon and canon in _CANONICAL_15 and canon not in seen:
            seen.add(canon)
            out.append(canon)
    return out


def _canon_attack_types(raw_types: Sequence[Any] | None, *, fallback: str = "blunt") -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_types or ():
        sub = resolve_attack_subtype(str(raw or "").strip().lower())
        tok = sub if sub in _DISALLOWED_ATK_TAGS else str(raw or "").strip().lower()
        if tok and tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out or [fallback]


def _resolve_archetype(anom_type: str, anom_form: str, combat_prof: Mapping[str, Any]) -> str:
    raw_arch = str(combat_prof.get("archetype") or "").strip()
    if raw_arch in _VALID_ARCHETYPES:
        return raw_arch
    if anom_type == "phenomenon" or anom_form in _CASTER_FORMS:
        return "Caster"
    if anom_form in _BRUTE_FORMS:
        return "Brute"
    if anom_form in _SWARM_FORMS:
        return "Void Swarm"
    return "Stalker"


def _resolve_damage_type_for_attack(
    *,
    prim_elem: str,
    off_elem: str | None,
    is_incorporeal: bool,
) -> str:
    if off_elem:
        return _canon_elem(off_elem, fallback=prim_elem)
    if is_incorporeal:
        return prim_elem
    return "physical"


def _sanitize_appearance_cue(
    blueprint: Mapping[str, Any],
    visible_gear: Mapping[str, str | None],
    *,
    form_label: str,
) -> str:
    raw_parts: list[str] = []
    app = str(blueprint.get("appearance") or "").strip()
    if app:
        raw_parts.append(app)
    elif form_label:
        raw_parts.append(f"Uncanny {form_label.lower()} manifestation")

    weapon_nm = visible_gear.get("weapon")
    if weapon_nm and weapon_nm.lower() not in " ".join(raw_parts).lower():
        raw_parts.append(f"bearing {weapon_nm}")

    omen = str(blueprint.get("sensory_omen") or "").strip()
    if omen and not app:
        raw_parts.append(omen)

    taboo_rule = str(blueprint.get("taboo_rule") or "").strip()
    combined = " — ".join(raw_parts)
    if taboo_rule and taboo_rule in combined:
        combined = combined.replace(taboo_rule, "")
    cleaned = _LEAK_TAG_RE.sub("", combined)
    cleaned = " ".join(cleaned.split()).strip(" —-,.")
    return cleaned[:220] or f"Uncanny {form_label.lower()} presence"


def _build_anomaly_chassis(
    bp_inst: Mapping[str, Any],
    *,
    anom_type: str,
    anom_form: str,
    form_label: str,
    role_id: str,
    is_incorporeal: bool,
    sapience: str,
    prim_elem: str,
    off_elem: str | None,
    genre_family: str,
    gear_mode: str,
    sig_move: dict[str, Any],
) -> dict[str, Any]:
    codex_id = str(bp_inst.get("codex_id") or "").strip()
    disp_name = str(bp_inst.get("canonical_name") or bp_inst.get("name") or form_label or "Anomaly").strip()
    species_id = codex_id or f"anomaly_{anom_form}"
    lineage_id = "spirit" if is_incorporeal else ("swarm" if anom_form in _SWARM_FORMS else "aberration")
    norm_sap = "sapient" if sapience == "sapient" else ("mindless" if sapience in ("non_sapient", "mindless") else sapience)
    can_surrender = sapience == "sapient"
    morale_band = "mindless" if norm_sap == "mindless" else ("cautious" if can_surrender else "fanatical")
    form_canon = "incorporeal" if is_incorporeal else ("swarm" if anom_form in _SWARM_FORMS else "corporeal")
    phys_canon = "non_corporeal" if is_incorporeal else "corporeal"
    locomotion = "phasing" if is_incorporeal else "bipedal"
    size_class = "large" if anom_form in _BRUTE_FORMS else ("tiny" if anom_form in _SWARM_FORMS else "medium")
    atk_elem = _resolve_damage_type_for_attack(prim_elem=prim_elem, off_elem=off_elem, is_incorporeal=is_incorporeal)
    nat_name, nat_types, nat_band = _FORM_NATURAL_WEAPONS.get(
        anom_form,
        (f"{form_label} Strike", ["blunt"], "melee"),
    )
    chassis: dict[str, Any] = {
        "species_id": species_id,
        "display_name": disp_name,
        "genre_family": genre_family,
        "is_canonical_folklore": bool(bp_inst.get("is_canonical_folklore")),
        "lineage_id": lineage_id,
        "categories": ["aberration", anom_type, phys_canon],
        "form": form_canon,
        "physicality": phys_canon,
        "size_class": size_class,
        "locomotion": locomotion,
        "essence": "ethereal" if is_incorporeal else "anomalous",
        "gear_mode": gear_mode,
        "name_culture": "eldritch_anomaly",
        "physiology": {
            "lineage": lineage_id,
            "body_plan": "humanoid" if anom_form in ("humanoid_doppelganger", "threshold_warden") else "aberration",
            "physicality": phys_canon,
            "size_class": size_class,
            "locomotion": locomotion,
            "essence": "ethereal" if is_incorporeal else "anomalous",
        },
        "nature": {
            "temperament": str(bp_inst.get("temperament") or "volatile"),
            "activity_window": "nocturnal",
            "social_structure": "solitary",
            "morale_profile": {"band": morale_band, "can_surrender": can_surrender},
        },
        "cognition": {
            "sapience": norm_sap,
            "communication": "speech" if sapience == "sapient" else "none",
            "tactical_intellect": "mastermind" if (sapience == "sapient" and role_id == "caster") else ("cunning" if sapience == "sapient" else "feral"),
        },
        "morale_profile": {"band": morale_band, "can_surrender": can_surrender},
        "combat_chassis": {
            "gear_mode": gear_mode,
            "allow_magic": True,
            "npc_capable_default": "always" if sapience == "sapient" else "never",
            "stat_bias": {},
            "allowed_roles": {role_id: 100},
            "signature_moves": [sig_move],
        },
        "anatomical_profile": {
            "natural_weapons": [{
                "name": nat_name,
                "attack_types": _canon_attack_types(nat_types),
                "damage_types": {atk_elem: 1.0},
                "range_band": nat_band,
                "crit_bonus": 0,
                "armor_penetration": 0.0,
            }],
            "natural_armor": {
                "name": "Ethereal Shroud" if is_incorporeal else f"{form_label} Carapace",
                "armor_type": "magic_robe" if is_incorporeal else "unarmored",
                "base_dt": 0,
                "base_magic_dt": 0,
                "type_dt": {},
                "block_chance": 0,
                "eva_bonus": 0,
            },
        },
        "salvage_drops": [],
    }
    chassis["status_immunities"] = derive_chassis_status_immunities(chassis)
    return chassis


def _build_anomaly_signature_move(
    *,
    codex_id: str,
    anom_form: str,
    form_label: str,
    prim_elem: str,
    off_elem: str | None,
    is_incorporeal: bool,
) -> dict[str, Any]:
    if codex_id and codex_id in _FOLKLORE_SIGNATURE_MOVES:
        mv = copy.deepcopy(_FOLKLORE_SIGNATURE_MOVES[codex_id])
        mv["damage_type"] = _canon_elem(mv.get("damage_type"), fallback=prim_elem)
        return mv

    atk_elem = _resolve_damage_type_for_attack(prim_elem=prim_elem, off_elem=off_elem, is_incorporeal=is_incorporeal)
    tpl = _FORM_SIGNATURE_MOVES.get(anom_form)
    if tpl:
        is_spell = str(tpl.get("category")) in ("spell", "debuff")
        return {
            "id": str(tpl["id"]),
            "name": str(tpl["name"]),
            "category": str(tpl["category"]),
            "intent_code": str(tpl["intent_code"]),
            "mana_cost": 10 if is_spell else 0,
            "cooldown": 3,
            "damage_mult": float(tpl.get("damage_mult", 1.18)),
            "damage_type": prim_elem if is_spell else atk_elem,
            "target_type": "single_enemy",
            "status_ailment": tpl.get("status_ailment"),
        }

    return {
        "id": f"form_{anom_form}_surge",
        "name": f"{form_label} Surge",
        "category": "spell" if is_incorporeal else "attack",
        "intent_code": "magic" if is_incorporeal else "heavy",
        "mana_cost": 10 if is_incorporeal else 0,
        "cooldown": 3,
        "damage_mult": 1.20,
        "damage_type": atk_elem,
        "target_type": "single_enemy",
        "status_ailment": None,
    }


def _build_anomaly_loadout(
    bp_inst: Mapping[str, Any],
    *,
    codex_id: str,
    anom_form: str,
    form_label: str,
    archetype: str,
    level: int,
    tier_rank: int,
    prim_elem: str,
    off_elem: str | None,
    is_incorporeal: bool,
) -> tuple[str, dict[str, Any]]:
    target = scale_virtual_loadout(archetype, level, tier_rank=tier_rank)
    atk_elem = _resolve_damage_type_for_attack(prim_elem=prim_elem, off_elem=off_elem, is_incorporeal=is_incorporeal)
    is_caster = archetype == "Caster"

    folklore_wpn = _FOLKLORE_WEAPON_PROFILES.get(codex_id)
    raw_relic = bp_inst.get("relic_gear_profile")
    relic = dict(raw_relic) if isinstance(raw_relic, Mapping) and raw_relic.get("display_name") else None
    relic_slot = str((relic or {}).get("slot") or "").strip()
    relic_is_weapon = bool(relic and (relic_slot == "Main Weapon" or relic.get("weapon_archetype")))

    equipped_items: dict[str, dict[str, Any]] = {}
    gear_mode = "anatomical"

    if relic_is_weapon and relic is not None:
        gear_mode = "hybrid"
        rel_elem = _canon_elem(relic.get("element") or atk_elem, fallback=atk_elem)
        rel_name = str(relic["display_name"]).strip()
        rel_arch = str(relic.get("weapon_archetype") or "dagger").strip().lower()
        rel_types = _canon_attack_types(["slash", "thrust"] if rel_arch in ("dagger", "sword", "shortsword") else ["blunt"])
        weapon_profile: dict[str, Any] = {
            "name": rel_name,
            "archetype": rel_arch,
            "handedness": "1H",
            "attack_types": rel_types,
            "attack_profiles": {},
            "damage_types": {rel_elem: 1.0},
            "damage_model": "catalyst" if (is_caster and rel_elem != "physical") else "melee_mult",
            "primary_type": rel_elem,
            "range_band": "melee",
            "crit_bonus": 6,
            "tags": {"anomalous": True, "relic": True},
            "on_hit_debuffs": [],
            "is_natural": False,
        }
        _normalize_weapon_bonuses(weapon_profile, target, raw_multiplier=1.10, raw_ap=0.12)
        equipped_items["weapon"] = {
            "name": rel_name,
            "item_type": "Weapon",
            "slot": "Main Weapon",
            "archetype": rel_arch,
            "damage_types": dict(weapon_profile["damage_types"]),
            "element": rel_elem,
        }
    elif folklore_wpn is not None:
        gear_mode = "hybrid"
        w_name = str(folklore_wpn["name"])
        w_types = _canon_attack_types(folklore_wpn.get("attack_types"))
        w_elem = _canon_elem(off_elem or ("physical" if not is_incorporeal else prim_elem), fallback=atk_elem)
        weapon_profile = {
            "name": w_name,
            "archetype": str(folklore_wpn.get("archetype") or "dagger"),
            "handedness": str(folklore_wpn.get("handedness") or "1H"),
            "attack_types": w_types,
            "attack_profiles": {},
            "damage_types": {w_elem: 1.0},
            "damage_model": "catalyst" if (is_caster and w_elem != "physical") else "melee_mult",
            "primary_type": w_elem,
            "range_band": str(folklore_wpn.get("range_band") or "melee"),
            "crit_bonus": int(folklore_wpn.get("crit_bonus", 0) or 0),
            "tags": {"anomalous": True},
            "on_hit_debuffs": list(folklore_wpn.get("on_hit_debuffs") or ()),
            "is_natural": False,
        }
        _normalize_weapon_bonuses(
            weapon_profile,
            target,
            raw_multiplier=float(folklore_wpn.get("multiplier", 1.05) or 1.05),
            raw_ap=float(folklore_wpn.get("armor_penetration", 0.0) or 0.0),
        )
        equipped_items["weapon"] = {
            "name": w_name,
            "item_type": "Weapon",
            "slot": "Main Weapon",
            "archetype": weapon_profile["archetype"],
            "damage_types": dict(weapon_profile["damage_types"]),
        }
    else:
        nat_name, nat_types, nat_band = _FORM_NATURAL_WEAPONS.get(
            anom_form,
            (f"{form_label} Manifestation", ["blunt"], "melee"),
        )
        weapon_profile = {
            "name": nat_name,
            "archetype": "natural",
            "handedness": "1H",
            "attack_types": _canon_attack_types(nat_types),
            "attack_profiles": {},
            "damage_types": {atk_elem: 1.0},
            "damage_model": "catalyst" if (is_caster and atk_elem != "physical") else "melee_mult",
            "primary_type": atk_elem,
            "range_band": nat_band,
            "crit_bonus": 0,
            "tags": {"natural": True, "anomalous": True},
            "on_hit_debuffs": [],
            "is_natural": True,
        }
        _normalize_weapon_bonuses(weapon_profile, target, raw_multiplier=1.0, raw_ap=0.0)

    armor_is_natural = True
    armor_name = "Ethereal Shroud" if is_incorporeal else f"{form_label} Hide"
    armor_type = "magic_robe" if is_incorporeal else "unarmored"
    block_chance = 0
    if relic is not None and not relic_is_weapon:
        gear_mode = "hybrid"
        rel_name = str(relic["display_name"]).strip()
        slot_key = "offhand" if relic_slot == "Shield" else ("armor" if relic_slot == "Armor" else "relic")
        equipped_items[slot_key] = {
            "name": rel_name,
            "item_type": relic_slot or "Accessory",
            "slot": relic_slot or "Accessory 1",
            "element": _canon_elem(relic.get("element") or prim_elem, fallback=prim_elem),
        }
        if relic_slot == "Armor":
            armor_is_natural = False
            armor_name = rel_name
            armor_type = "composite"
        elif relic_slot == "Shield":
            block_chance = 15

    armor_profile: dict[str, Any] = {
        "name": armor_name,
        "armor_type": armor_type,
        "armor_class": armor_type.replace("_", " ").title(),
        "protection_types": [prim_elem] if is_incorporeal else ["physical"],
        "dt_model": "additive_v2",
        "type_dt": {},
        "block_chance": block_chance,
        "eva_bonus": 0,
        "is_natural": armor_is_natural,
    }
    _normalize_armor_dts(armor_profile, target, raw_base_dt=0, raw_base_magic_dt=0)

    visible_gear = build_visible_gear_summary(equipped_items, weapon_profile, armor_profile)
    loadout = {
        "equipped_items": equipped_items,
        "weapon_profile": weapon_profile,
        "armor_profile": armor_profile,
        "carried_consumables": [],
        "salvage_drops": [],
        "visible_gear": visible_gear,
    }
    return gear_mode, loadout


def capture_singular_folklore_state(
    enemy: Mapping[str, Any],
    *,
    current_day: int,
) -> dict[str, Any] | None:
    """Capture continuity state for a `singular` canonical folklore enemy, or `None` otherwise."""
    if not isinstance(enemy, Mapping):
        return None
    bp = enemy.get("anomaly_blueprint") if isinstance(enemy.get("anomaly_blueprint"), Mapping) else {}
    codex_id = str(enemy.get("codex_id") or bp.get("codex_id") or "").strip()
    uniqueness = str(enemy.get("uniqueness") or bp.get("uniqueness") or "").strip().lower()
    if not codex_id or uniqueness != "singular":
        return None

    max_hp = max(1, int(enemy.get("max_hp") or 1))
    raw_hp = enemy.get("hp")
    rem_hp = max(1, min(max_hp, int(raw_hp if raw_hp is not None else max_hp)))
    disguise = bp.get("disguise_state") if isinstance(bp.get("disguise_state"), Mapping) else None
    is_unmasked = bool(
        enemy.get("unmasked")
        or enemy.get("dossier_revealed")
        or (disguise is not None and not disguise.get("is_disguised"))
    )
    return {
        "codex_id": codex_id,
        "last_day": int(current_day or 1),
        "remaining_hp": rem_hp,
        "max_hp": max_hp,
        "level": max(1, int(enemy.get("level") or 1)),
        "stats": {
            str(k): max(1, min(MAX_STAT_VALUE, int(v)))
            for k, v in (enemy.get("stats") or {}).items()
            if isinstance(v, (int, float))
        },
        "combat_loadout": copy.deepcopy(list(enemy.get("combat_loadout") or ())),
        "observed_moves": list(dict.fromkeys(str(m) for m in (enemy.get("_observed_moves") or ()) if str(m).strip())),
        "revealed_weaknesses": _canon_elem_list(enemy.get("revealed_weaknesses")),
        "unmasked": is_unmasked,
    }


def restore_singular_folklore_state(
    enemy: dict[str, Any],
    state: Mapping[str, Any],
    *,
    current_day: int,
) -> dict[str, Any]:
    """Restore a `singular` folklore enemy's continuity state with same-day >=30% HP floor."""
    if not isinstance(enemy, dict) or not isinstance(state, Mapping):
        return enemy

    if state.get("level") is not None:
        enemy["level"] = max(1, int(state["level"]))
    if isinstance(state.get("stats"), Mapping) and state["stats"]:
        enemy["stats"] = {
            str(k): max(1, min(MAX_STAT_VALUE, int(v)))
            for k, v in state["stats"].items()
            if isinstance(v, (int, float))
        }
    if isinstance(state.get("combat_loadout"), list) and state["combat_loadout"]:
        enemy["combat_loadout"] = copy.deepcopy(state["combat_loadout"])

    merged_moves = list(dict.fromkeys(
        str(m) for m in (*list(enemy.get("_observed_moves") or ()), *list(state.get("observed_moves") or ()))
        if str(m).strip()
    ))
    enemy["_observed_moves"] = merged_moves

    merged_rev = _canon_elem_list(
        (*list(enemy.get("revealed_weaknesses") or ()), *list(state.get("revealed_weaknesses") or ()))
    )
    enemy["revealed_weaknesses"] = merged_rev

    if state.get("unmasked"):
        enemy["unmasked"] = True
        bp = enemy.get("anomaly_blueprint")
        if isinstance(bp, dict) and isinstance(bp.get("disguise_state"), dict):
            ds_copy = dict(bp["disguise_state"])
            ds_copy["is_disguised"] = False
            bp_copy = dict(bp)
            bp_copy["disguise_state"] = ds_copy
            enemy["anomaly_blueprint"] = bp_copy

    max_hp = max(1, int(state.get("max_hp") or enemy.get("max_hp") or 1))
    enemy["max_hp"] = max_hp
    last_day = int(state.get("last_day") or 0)
    if int(current_day or 1) == last_day:
        hp_floor = max(1, int(math.ceil(max_hp * _MIN_FLOOR_PCT_SAME_DAY)))
        rem_hp = int(state.get("remaining_hp", max_hp) if state.get("remaining_hp") is not None else max_hp)
        enemy["hp"] = max(hp_floor, min(max_hp, rem_hp))
    else:
        enemy["hp"] = max_hp
        enemy["mp"] = max(0, int(enemy.get("max_mp") or 0))
    return enemy


def instantiate_unified_anomaly_enemy(
    blueprint: Mapping[str, Any],
    *,
    level: int = 1,
    tier_rank: int = 2,
    scenario: str = "anomalous_incursions",
    language: str = "en",
    current_day: int = 1,
    singular_states: Mapping[str, Any] | None = None,
    rng: random.Random | None = None,
    requires_non_lethal_subdue: bool = False,
    incursion_id: str = "",
    linked_quest_id: str = "",
    linked_sub_obj_id: Any = None,
    is_story_quest: bool = False,
    base_enemy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Instantiate an `AnomalyBlueprint` onto full v5.0 enemy stats, Option A gear, moves, and identity."""
    bp_inst = copy.deepcopy(dict(blueprint or {}))
    t_rank = max(1, min(5, int(tier_rank if tier_rank is not None else (bp_inst.get("tier_rank") or 2))))
    lvl = max(1, int(level or 1))
    codex_id = str(bp_inst.get("codex_id") or "").strip()
    blueprint_id = str(bp_inst.get("blueprint_id") or codex_id or bp_inst.get("name") or "anomaly")
    picker = (
        rng
        if rng is not None
        else random.Random(_stable_seed(f"canonical_folklore:{codex_id}:{lvl}:{t_rank}" if codex_id else f"anomaly:{blueprint_id}:{lvl}:{t_rank}"))
    )

    anom_type = str(bp_inst.get("type") or "entity").strip().lower()
    anom_form = str(bp_inst.get("form") or "spectral_apparition").strip().lower()
    form_label = str(bp_inst.get("form_label") or anom_form.replace("_", " ").title()).strip()
    is_incorporeal = is_incorporeal_combatant(bp_inst)
    physicality = "non_corporeal" if is_incorporeal else "corporeal"
    sapience = str(bp_inst.get("sapience") or "instinctual").strip().lower()
    born_disp = str(bp_inst.get("disposition") or "hostile").strip().lower()
    prim_elem = _canon_elem(bp_inst.get("primary_element") or bp_inst.get("element"), fallback="arcane")
    off_elem = _canon_elem(bp_inst.get("offensive_element"), fallback=prim_elem) if bp_inst.get("offensive_element") else None
    genre_family = resolve_enemy_genre_family(scenario)

    combat_prof = bp_inst.get("combat_profile") if isinstance(bp_inst.get("combat_profile"), Mapping) else {}
    archetype = _resolve_archetype(anom_type, anom_form, combat_prof)
    role_id = _ARCHETYPE_TO_ROLE.get(archetype) or map_legacy_archetype_to_role(archetype)
    role = get_role(role_id)

    gear_mode, loadout = _build_anomaly_loadout(
        bp_inst,
        codex_id=codex_id,
        anom_form=anom_form,
        form_label=form_label,
        archetype=archetype,
        level=lvl,
        tier_rank=t_rank,
        prim_elem=prim_elem,
        off_elem=off_elem,
        is_incorporeal=is_incorporeal,
    )
    sig_move = _build_anomaly_signature_move(
        codex_id=codex_id,
        anom_form=anom_form,
        form_label=form_label,
        prim_elem=prim_elem,
        off_elem=off_elem,
        is_incorporeal=is_incorporeal,
    )
    chassis = _build_anomaly_chassis(
        bp_inst,
        anom_type=anom_type,
        anom_form=anom_form,
        form_label=form_label,
        role_id=role_id,
        is_incorporeal=is_incorporeal,
        sapience=sapience,
        prim_elem=prim_elem,
        off_elem=off_elem,
        genre_family=genre_family,
        gear_mode=gear_mode,
        sig_move=sig_move,
    )

    stats = build_unified_enemy_stats(chassis, role, lvl, t_rank, rng=picker)
    raw_weights = combat_prof.get("stat_weights")
    if isinstance(raw_weights, Mapping):
        for sk, mult in raw_weights.items():
            key_up = str(sk or "").strip().upper()
            if key_up in stats and isinstance(mult, (int, float)):
                stats[key_up] = max(1, min(MAX_STAT_VALUE, int(round(stats[key_up] * float(mult)))))

    role_tier = resolve_role_tier(t_rank)
    base_hp, base_mp = compute_role_vitals(lvl, stats, role_tier=role_tier, is_mundane=False)
    try:
        raw_hp_scale = float(combat_prof.get("hp_scale", 1.0) or 1.0)
    except (TypeError, ValueError):
        raw_hp_scale = 1.0
    hp_scale = max(_MIN_HP_SCALE, min(_MAX_HP_SCALE, raw_hp_scale))
    max_hp = max(MIN_ENEMY_HP, int(round(base_hp * hp_scale)))
    if requires_non_lethal_subdue:
        max_hp = max(MIN_ENEMY_HP, int(round(max_hp * _NON_LETHAL_SUBDUE_MULT)))
    max_mp = max(0, int(base_mp))

    immunities = _canon_elem_list(bp_inst.get("immunities"))
    if is_incorporeal:
        for phys_ch in ("physical", "ballistic"):
            if phys_ch not in immunities:
                immunities.append(phys_ch)
    resistances = [r for r in _canon_elem_list(bp_inst.get("resistances")) if r not in immunities]
    weaknesses = [w for w in _canon_elem_list(bp_inst.get("weaknesses")) if w not in immunities and w not in resistances]

    affixes: list[str] = ["Phasing"] if is_incorporeal else []
    kit_elem = prim_elem if (is_incorporeal or role_id in ("caster", "controller", "support")) else (off_elem or prim_elem)
    combat_loadout = build_enemy_move_kit(
        chassis,
        role,
        loadout,
        lvl,
        t_rank,
        scenario=scenario,
        affixes=affixes,
        locked_element=kit_elem,
        rng=picker,
    )
    for mv in combat_loadout:
        mv["damage_type"] = _canon_elem(mv.get("damage_type"), fallback=kit_elem)

    name_info = generate_enemy_name(
        chassis,
        role,
        t_rank,
        affixes=affixes,
        scenario=scenario,
        language=language,
        is_proper_named=True if bp_inst.get("is_canonical_folklore") else None,
        rng=picker,
    )
    bp_name = str(bp_inst.get("name") or bp_inst.get("canonical_name") or bp_inst.get("entity_name") or "").strip()
    display_name = bp_name or str(name_info["display_name"])

    telegraph_spec = build_boss_telegraph_spec(
        chassis,
        role,
        t_rank,
        locked_element=prim_elem,
        name=display_name,
    )
    phase2_spec = build_boss_phase2_shift_spec(
        chassis,
        role,
        t_rank,
        locked_element=prim_elem,
    )

    if isinstance(bp_inst.get("disguise_state"), dict) and bp_inst["disguise_state"].get("is_disguised"):
        ds_copy = dict(bp_inst["disguise_state"])
        ds_copy["is_disguised"] = False
        bp_inst["disguise_state"] = ds_copy

    subdue_pct = 0.50 if sapience == "instinctual" else 0.35
    taboo_obj = bp_inst.get("taboo") if isinstance(bp_inst.get("taboo"), Mapping) else {
        "key": bp_inst.get("taboo_id", ""),
        "taboo_id": bp_inst.get("taboo_id", ""),
        "name": bp_inst.get("taboo_name", ""),
        "taboo_rule": bp_inst.get("taboo_rule", ""),
        "containment_protocol": bp_inst.get("containment_protocol", ""),
        "exploit_stats": list(bp_inst.get("exploit_stats") or []),
        "violate_stats": list(bp_inst.get("violate_stats") or []),
        "violate_elements": list(bp_inst.get("violate_elements") or []),
        "exploit_keywords": list(bp_inst.get("exploit_keywords") or []),
    }
    tether_state = dict(bp_inst["tether_state"]) if isinstance(bp_inst.get("tether_state"), Mapping) else None
    appearance_cue = _sanitize_appearance_cue(bp_inst, loadout["visible_gear"], form_label=form_label)

    enemy_dict: dict[str, Any] = dict(base_enemy) if isinstance(base_enemy, Mapping) else {}
    enemy_dict.update({
        "name": display_name,
        "base_name": bp_name or str(name_info["base_name"]),
        "title": str(bp_inst.get("subtitle") or name_info.get("title") or ""),
        "clan_or_tag": str(name_info.get("clan_or_tag") or ""),
        "is_proper_named": bool(bp_inst.get("is_canonical_folklore") or name_info.get("is_proper_named")),
        "codex_id": codex_id,
        "is_canonical_folklore": bool(bp_inst.get("is_canonical_folklore")),
        "uniqueness": str(bp_inst.get("uniqueness") or "species"),
        "species_id": str(chassis["species_id"]),
        "species_label": form_label,
        "role_id": role_id,
        "role_label": str(role.get("display_name") or archetype),
        "archetype": archetype,
        "genre_family": genre_family,
        "lineage_id": str(chassis["lineage_id"]),
        "level": lvl,
        "tier": _SEMANTIC_TIERS.get(t_rank, "standard"),
        "tier_rank": t_rank,
        "is_boss": t_rank >= 4,
        "is_elite": t_rank == 3,
        "is_minion": t_rank == 1,
        "hp": max_hp,
        "max_hp": max_hp,
        "mp": max_mp,
        "max_mp": max_mp,
        "stats": stats,
        "category": ["aberration", anom_type, physicality],
        "categories": ["aberration", anom_type, physicality],
        "form": str(chassis["form"]),
        "anomaly_form": anom_form,
        "physicality": physicality,
        "is_incorporeal": is_incorporeal,
        "essence": "ethereal" if is_incorporeal else "anomalous",
        "gear_mode": gear_mode,
        "is_supernatural_anomaly": True,
        "is_anomalous_manifestation": True,
        "anomalous_sapient_entity": sapience == "sapient",
        "anomaly_blueprint": bp_inst,
        "blueprint_id": bp_inst.get("blueprint_id", ""),
        "anomaly_type": anom_type,
        "sapience": sapience,
        "temperament": str(bp_inst.get("temperament") or ""),
        "born_disposition": born_disp,
        "element": prim_elem,
        "primary_element": prim_elem,
        "offensive_element": off_elem,
        "weaknesses": weaknesses,
        "resistances": resistances,
        "immunities": immunities,
        "revealed_resistances": [],
        "revealed_immunities": [],
        "status_immunities": list(chassis["status_immunities"]),
        "affixes": affixes,
        "localized_affixes": [translate_affix(a, language) for a in affixes],
        "equipped_items": loadout["equipped_items"],
        "weapon_profile": loadout["weapon_profile"],
        "armor_profile": loadout["armor_profile"],
        "carried_consumables": loadout["carried_consumables"],
        "carried_consumable_cues": [],
        "salvage_drops": loadout["salvage_drops"],
        "visible_gear": loadout["visible_gear"],
        "combat_loadout": combat_loadout,
        "skill_cooldowns": {},
        "_observed_moves": [],
        "size_class": str(chassis["size_class"]),
        "locomotion": str(chassis["locomotion"]),
        "morale_profile": dict(chassis["morale_profile"]),
        "cognition": dict(chassis["cognition"]),
        "nature": dict(chassis["nature"]),
        "physiology": dict(chassis["physiology"]),
        "appearance_cue": appearance_cue,
        "taboo": dict(taboo_obj),
        "taboo_id": bp_inst.get("taboo_id", ""),
        "taboo_name": bp_inst.get("taboo_name", ""),
        "taboo_rule": bp_inst.get("taboo_rule", ""),
        "containment_protocol": bp_inst.get("containment_protocol", ""),
        "taboo_exploited": False,
        "tether_state": tether_state,
        "tether_reformed_once": bool((tether_state or {}).get("reformed_once")),
        "tether_sealed": bool((tether_state or {}).get("sealed")),
        "appeasement_tags": list(bp_inst.get("appeasement_tags") or ()),
        "dossier_revealed": bool(bp_inst.get("dossier_revealed")),
        "category_tag": bp_inst.get("category_tag", "spatial_warp"),
        "requires_non_lethal_subdue": bool(requires_non_lethal_subdue),
        "subdue_threshold_pct": subdue_pct,
        "incursion_id": incursion_id or str(enemy_dict.get("incursion_id") or ""),
        "breach_id": incursion_id or str(enemy_dict.get("breach_id") or ""),
        "linked_quest_id": linked_quest_id or str(enemy_dict.get("linked_quest_id") or ""),
        "linked_sub_obj_id": linked_sub_obj_id if linked_sub_obj_id is not None else enemy_dict.get("linked_sub_obj_id"),
        "is_story_quest": bool(is_story_quest or enemy_dict.get("is_story_quest")),
        "intent": f"Manifesting {form_label} ({prim_elem.title()} resonance)",
        "intent_code": str(combat_loadout[0]["intent_code"]) if combat_loadout else "basic",
        "status_effects": list(enemy_dict.get("status_effects") or ()),
    })

    if telegraph_spec is not None:
        enemy_dict["supreme_skill_name"] = telegraph_spec["supreme_skill_name"]
        enemy_dict["supreme_skill_label"] = telegraph_spec["supreme_skill_label"]
        enemy_dict["supreme_skill_spec"] = telegraph_spec
    if phase2_spec is not None:
        enemy_dict["phase2_shift_spec"] = phase2_spec

    attach_npc_identity(enemy_dict, chassis, rng=picker)

    # Omit revealed_weaknesses / hidden_weakness until after stability init + collision cleanup.
    enemy_dict.pop("revealed_weaknesses", None)
    enemy_dict.pop("hidden_weakness", None)

    # Deferred import breaks any top-level mechanics.enemies <-> mechanics.combat cycle.
    from mechanics.combat.awakened_resonance import ANOMALOUS_ATTRIBUTES, init_enemy_stability_profile

    pre_init_weaknesses = _canon_elem_list(enemy_dict.get("weaknesses"))
    init_enemy_stability_profile(enemy_dict, rng=picker)
    # Re-canonicalize weaknesses onto the 15-type damage wheel without colliding with immunities/resistances.
    clean_w = [
        w for w in dict.fromkeys([*pre_init_weaknesses, *_canon_elem_list(enemy_dict.get("weaknesses"))])
        if w not in immunities and w not in resistances
    ]
    want_count = 4 if t_rank >= 3 else 3
    if len(clean_w) < want_count:
        fallback_pool = _canon_elem_list(ANOMALOUS_ATTRIBUTES)
        available = [c for c in fallback_pool if c not in clean_w and c not in immunities and c not in resistances]
        while len(clean_w) < want_count and available:
            pick = picker.choice(available)
            clean_w.append(pick)
            available.remove(pick)
    enemy_dict["weaknesses"] = clean_w
    if t_rank >= 3 and len(clean_w) >= 2:
        enemy_dict["hidden_weakness"] = clean_w[-1]
        enemy_dict["revealed_weaknesses"] = list(clean_w[:-1])
    else:
        enemy_dict["hidden_weakness"] = None
        enemy_dict["revealed_weaknesses"] = list(clean_w)

    if (
        isinstance(singular_states, Mapping)
        and codex_id
        and str(bp_inst.get("uniqueness") or "").strip().lower() == "singular"
        and codex_id in singular_states
    ):
        restore_singular_folklore_state(enemy_dict, singular_states[codex_id], current_day=current_day)

    return enemy_dict


__all__ = [
    "capture_singular_folklore_state",
    "instantiate_unified_anomaly_enemy",
    "restore_singular_folklore_state",
]
