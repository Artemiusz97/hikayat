from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional

from mechanics.system.elements import (
    ALL_CANONICAL_DAMAGE_TYPES,
    CANONICAL_ELEMENTS,
    resolve_canonical_element,
)

from .arts import resolve_spell_system_mode
from .catalog import CAST_MODES, canonicalize_spell_id
from .registry import get_spell

def _matches_theme(words: tuple[str, ...], text: str) -> bool:
    """Matches keywords against text, enforcing word boundaries for short words (<=3 chars)."""
    for w in words:
        if len(w) <= 3:
            if re.search(rf"\b{re.escape(w)}\b", text):
                return True
        else:
            if w in text:
                return True
    return False

def get_anomalous_starting_innate_abilities(
    char_class: str = "",
    scenario: str = "anomalous_incursions",
    class_description: str = "",
    seed: Any = None,
) -> List[str]:
    """
    Returns strictly 5 Fixed Innate Special Abilities (4 tactical Tier 3/2 abilities
    + 1 high-cost Tier 1 Signature Ultimate) for the Anomalous Incursions scenario.
    New abilities cannot be learned from spellbooks; additional spells only come
    from equipping anomalous items with embedded granted_spell metadata.
    """
    cls_text = f"{str(char_class or '')} {str(class_description or '')}".lower()

    # 1. Eastern Exorcist / Shrine / Monastic / Ward-Master
    if _matches_theme(("exorcist", "shrine", "monk", "monastic", "miko", "onmyoji", "priest", "cleric", "paladin", "holy", "ward", "talisman", "seal"), cls_text):
        return [
            "sacred_ofuda_purge_t3_st",
            "reality_anchor_ward_t3_st",
            "cellular_resuscitate_t3_st",
            "summon_shikigami_hounds_t2_st",
            "heavenly_seal_exorcism_t1_st",
        ]

    # 2. Occult / Cult / Ritualist / Esoteric / Shadow / Blood
    if _matches_theme(("cult", "occult", "ritual", "warlock", "necro", "blood", "shadow", "dark", "void", "esoteric", "whisper"), cls_text):
        return [
            "cognito_suppress_t3_st",
            "spatial_vector_dart_t3_st",
            "entropy_siphon_t2_st",
            "resonance_cascade_t2_aoe",
            "ouroboros_event_horizon_t1_aoe",
        ]

    # 3. Psychic / Esper / Investigator / Containment / Analyst / Tactician
    if _matches_theme(("psychic", "esper", "telekinetic", "investigator", "detective", "analyst", "research", "scholar", "containment", "mage", "caster"), cls_text):
        return [
            "spatial_vector_dart_t3_st",
            "cognito_suppress_t3_st",
            "reality_anchor_ward_t3_st",
            "telekinetic_crush_t2_st",
            "singularity_collapse_t1_aoe",
        ]

    # 4. Vanguard / Enforcer / Operative / Striker / Mercenary / Default Field Agent
    return [
        "spatial_vector_dart_t3_st",
        "reality_anchor_ward_t3_st",
        "cellular_resuscitate_t3_st",
        "resonance_cascade_t2_aoe",
        "zero_point_rupture_t1_st",
    ]


def get_starter_spells(
    scenario: str = "fantasy",
    char_class: str = "",
    int_stat: int = 5,
    class_description: str = "",
) -> List[str]:
    """
    Returns an INT-scaled, thematically tailored starter package of spells.
    Respects ``resolve_spell_system_mode(scenario)``:
    - ``"anomalous"``: returns strictly 5 Fixed Innate Special Abilities.
    - ``"none"``: returns ``[]``.
    - ``"tech_protocol"``: uses class-aware budgets (full INT-scaled for tech/psion/medic classes;
      0-2 tactical scripts for martial classes).
    - ``"arcane"``: uses INT-scaled canonical starter pools.
    """
    mode = resolve_spell_system_mode(scenario)
    if mode == "anomalous":
        return get_anomalous_starting_innate_abilities(char_class, scenario, class_description)
    if mode == "none":
        return []

    scen = str(scenario or "fantasy").lower()
    cls_text = f"{str(char_class or '')} {str(class_description or '')}".lower()
    int_val = max(1, int(int_stat or 5))

    theme_t3: List[str] = []
    theme_t2: List[str] = []
    theme_t1: List[str] = []

    if mode == "tech_protocol":
        is_tech_caster = _matches_theme(
            (
                "hacker", "netrunner", "techie", "psion", "medic", "engineer",
                "cyber", "tech", "drone", "mage", "caster", "scholar",
                "analyst", "doctor", "surgeon", "scientist", "splicer", "esper",
            ),
            cls_text,
        )
        if not is_tech_caster:
            if int_val <= 3:
                return []
            t3_count = 1 if int_val <= 6 else 2
            t2_count = 0
            t1_count = 0
            theme_t3 = ["spark_jolt_t3_st", "aegis_ward_t3_st", "zephyr_step_t3_st"]
        else:
            t3_count = min(7, max(3, 3 + (int_val // 2)))
            t2_count = max(0, (int_val - 3) // 2)
            t1_count = 1 if int_val >= 10 else 0
            if _matches_theme(("medic", "doctor", "surgeon", "healer", "support"), cls_text):
                theme_t3 = [
                    "mend_t3_st", "purify_ward_t3_st", "aegis_ward_t3_st",
                    "spark_jolt_t3_st", "deploy_micro_drones_t3_st", "corrode_armor_t3_st", "clarity_t3_st",
                ]
                theme_t2 = ["sanctuary_pulse_t2_aoe", "greater_heal_t2_st", "chain_lightning_t2_chain"]
                theme_t1 = ["divine_restoration_t1_st", "thunder_gods_wrath_t1_aoe"]
            elif _matches_theme(("psion", "esper", "psychic", "neural"), cls_text):
                theme_t3 = [
                    "mind_spike_t3_st", "phantom_veil_t3_st", "spark_jolt_t3_st",
                    "weaken_t3_st", "clarity_t3_st", "aegis_ward_t3_st", "mend_t3_st",
                ]
                theme_t2 = ["synapse_cascade_t2_chain", "foresight_lens_t2_st", "hex_of_torpor_t2_st"]
                theme_t1 = ["psionic_collapse_t1_aoe", "void_singularity_t1_st"]
            else:
                theme_t3 = [
                    "spark_jolt_t3_st", "deploy_micro_drones_t3_st", "corrode_armor_t3_st",
                    "clarity_t3_st", "mind_spike_t3_st", "aegis_ward_t3_st", "weaken_t3_st",
                ]
                theme_t2 = ["chain_lightning_t2_chain", "synapse_cascade_t2_chain", "foresight_lens_t2_st", "haste_surge_t2_st"]
                theme_t1 = ["thunder_gods_wrath_t1_aoe", "void_singularity_t1_st"]
    else:
        # "arcane" mode (including steampunk & fantasy variants)
        t3_count = min(7, max(3, 3 + (int_val // 2)))
        t2_count = max(0, (int_val - 3) // 2)
        t1_count = 1 if int_val >= 10 else 0

        # 1. Necromancy / Shadow / Death
        if _matches_theme(("necro", "death", "shadow", "undead", "blood", "lich", "warlock", "dark"), cls_text):
            theme_t3 = ["shadow_bolt_t3_st", "venom_dart_t3_st", "raise_skeletons_t3_st", "weaken_t3_st", "dark_mist_t3_aoe", "arcane_dart_t3_st", "mend_t3_st"]
            theme_t2 = ["nether_grasp_t2_aoe", "summon_ghoul_pack_t2_st", "hex_of_torpor_t2_st", "siphon_blight_t2_st", "venomous_cloud_t2_aoe"]
            theme_t1 = ["awaken_bone_colossus_t1_st", "total_debilitation_t1_st", "void_singularity_t1_st"]

        # 2. Druid / Nature / Beastmaster / Shaman
        elif _matches_theme(("druid", "nature", "beast", "shaman", "ranger", "hunter", "wild", "wolf"), cls_text):
            theme_t3 = ["call_spirit_wolves_t3_st", "stone_spike_t3_st", "gale_blade_t3_st", "mend_t3_st", "slow_t3_st", "water_jet_t3_st", "spark_jolt_t3_st"]
            theme_t2 = ["summon_dire_bear_t2_st", "earthquake_t2_aoe", "chain_lightning_t2_chain", "greater_heal_t2_st"]
            theme_t1 = ["wrath_of_nature_hydra_t1_st", "meteor_drop_t1_st"]

        # 3. Holy / Cleric / Paladin / Radiant / Inquisitor
        elif _matches_theme(("cleric", "priest", "paladin", "holy", "radiant", "templar", "inquisitor", "angel"), cls_text):
            theme_t3 = ["radiant_spark_t3_st", "purify_ward_t3_st", "guardian_wisp_t3_st", "mend_t3_st", "aegis_ward_t3_st", "conjure_blade_t3_st", "clarity_t3_st"]
            theme_t2 = ["divine_radiance_t2_aoe", "summon_celestial_sentinel_t2_st", "greater_heal_t2_st", "sanctuary_pulse_t2_aoe", "empower_surge_t2_st"]
            theme_t1 = ["heavens_judgement_t1_st", "divine_restoration_t1_st"]

        # 4. Pyromancer / Fire
        elif _matches_theme(("pyro", "fire", "flame", "cinder", "blaze", "magma", "ember"), cls_text):
            theme_t3 = ["firebolt_t3_st", "conjure_flame_imps_t3_st", "elemental_imbue_t3_st", "mend_t3_st", "weaken_t3_st", "arcane_dart_t3_st", "spark_jolt_t3_st"]
            theme_t2 = ["ignition_nova_t2_aoe", "empower_surge_t2_st", "chain_lightning_t2_chain"]
            theme_t1 = ["hellfire_inferno_t1_aoe", "overwhelming_might_t1_st"]

        # 5. Cryomancer / Frost / Ice
        elif _matches_theme(("cryo", "frost", "ice", "glacial", "winter", "cold", "blizzard"), cls_text):
            theme_t3 = ["ice_shard_t3_st", "slow_t3_st", "mend_t3_st", "aegis_ward_t3_st", "arcane_dart_t3_st", "water_jet_t3_st", "elemental_imbue_t3_st"]
            theme_t2 = ["blizzard_storm_t2_aoe", "diamond_shell_t2_st", "tidal_wave_t2_aoe"]
            theme_t1 = ["absolute_zero_t1_st", "invulnerable_bastion_t1_st"]

        # 5a. Geomancer / Earth / Terra / Stone
        elif _matches_theme(("geomancer", "earth", "terra", "stone", "rock", "seismic", "tectonic"), cls_text):
            theme_t3 = ["stone_spike_t3_st", "aegis_ward_t3_st", "mend_t3_st", "slow_t3_st", "spark_jolt_t3_st", "conjure_blade_t3_st", "elemental_imbue_t3_st"]
            theme_t2 = ["earthquake_t2_aoe", "diamond_shell_t2_st", "empower_surge_t2_st", "blade_tempest_t2_aoe"]
            theme_t1 = ["meteor_drop_t1_st", "invulnerable_bastion_t1_st"]

        # 5b. Hydromancer / Water / Ocean / Tide
        elif _matches_theme(("hydromancer", "water", "aqua", "ocean", "tide", "marine", "torrent"), cls_text):
            theme_t3 = ["water_jet_t3_st", "mend_t3_st", "slow_t3_st", "aegis_ward_t3_st", "ice_shard_t3_st", "purify_ward_t3_st", "elemental_imbue_t3_st"]
            theme_t2 = ["tidal_wave_t2_aoe", "greater_heal_t2_st", "empower_surge_t2_st", "sanctuary_pulse_t2_aoe"]
            theme_t1 = ["leviathan_maelstrom_t1_aoe", "divine_restoration_t1_st"]

        # 5c. Aeromancer / Wind / Tempest / Sky / Gale
        elif _matches_theme(("aeromancer", "wind", "tempest", "gale", "air", "sky", "cyclone", "zephyr"), cls_text):
            theme_t3 = ["gale_blade_t3_st", "zephyr_step_t3_st", "spark_jolt_t3_st", "clarity_t3_st", "mend_t3_st", "elemental_imbue_t3_st", "phantom_veil_t3_st"]
            theme_t2 = ["vortex_cyclone_t2_aoe", "haste_surge_t2_st", "empower_surge_t2_st", "chain_lightning_t2_chain"]
            theme_t1 = ["sky_ripping_hurricane_t1_aoe", "thunder_gods_wrath_t1_aoe"]

        # 6. Steampunk / Clockwork / Aether / Alchemical
        elif _matches_theme(("steampunk", "clockwork", "victorian"), scen) or _matches_theme(("steam", "clockwork", "alchemist", "inventor", "mechanic", "machinist", "tinkerer", "artificer", "aether"), cls_text):
            theme_t3 = ["spark_jolt_t3_st", "corrode_armor_t3_st", "deploy_micro_drones_t3_st", "aegis_ward_t3_st", "clarity_t3_st", "conjure_blade_t3_st", "elemental_imbue_t3_st"]
            theme_t2 = ["chain_lightning_t2_chain", "blade_tempest_t2_aoe", "venomous_cloud_t2_aoe", "haste_surge_t2_st"]
            theme_t1 = ["thousand_swords_t1_aoe", "thunder_gods_wrath_t1_aoe"]

        # 7. Psion / Psychic / Illusionist / Diviner / Oracle
        elif _matches_theme(("psion", "psychic", "illusion", "divin", "oracle", "mesmer", "mind", "enchanter"), cls_text):
            theme_t3 = ["mind_spike_t3_st", "phantom_veil_t3_st", "dark_mist_t3_aoe", "arcane_dart_t3_st", "weaken_t3_st", "clarity_t3_st", "mend_t3_st"]
            theme_t2 = ["synapse_cascade_t2_chain", "foresight_lens_t2_st", "hex_of_torpor_t2_st", "mana_tide_t2_st"]
            theme_t1 = ["psionic_collapse_t1_aoe", "astral_beam_t1_st"]

        # 8. Dark Fantasy / Grimdark / Blight
        elif _matches_theme(("dark_fantasy", "grimdark"), scen) or _matches_theme(("mutant", "blight", "corrupted", "plague", "raider"), cls_text):
            theme_t3 = ["venom_dart_t3_st", "shadow_bolt_t3_st", "raise_skeletons_t3_st", "corrode_armor_t3_st", "weaken_t3_st", "dark_mist_t3_aoe", "mend_t3_st"]
            theme_t2 = ["venomous_cloud_t2_aoe", "summon_ghoul_pack_t2_st", "siphon_blight_t2_st", "hex_of_torpor_t2_st"]
            theme_t1 = ["deathblight_needle_t1_st", "total_debilitation_t1_st", "awaken_bone_colossus_t1_st"]

        # 9. Rogue / Assassin / Shadowblade
        elif _matches_theme(("rogue", "assassin", "thief", "ninja", "blade", "stalker"), cls_text):
            theme_t3 = ["venom_dart_t3_st", "shadow_bolt_t3_st", "phantom_veil_t3_st", "zephyr_step_t3_st", "corrode_armor_t3_st", "mend_t3_st", "arcane_dart_t3_st"]
            theme_t2 = ["nether_grasp_t2_aoe", "siphon_blight_t2_st", "haste_surge_t2_st", "foresight_lens_t2_st"]
            theme_t1 = ["total_debilitation_t1_st", "astral_beam_t1_st"]

        # 10. Standard Mage / Wizard / Sorcerer / Default
        else:
            theme_t3 = ["firebolt_t3_st", "arcane_dart_t3_st", "mend_t3_st", "weaken_t3_st", "spark_jolt_t3_st", "conjure_flame_imps_t3_st", "elemental_imbue_t3_st"]
            theme_t2 = ["arcane_barrage_t2_aoe", "ignition_nova_t2_aoe", "chain_lightning_t2_chain", "greater_heal_t2_st"]
            theme_t1 = ["astral_beam_t1_st", "hellfire_inferno_t1_aoe"]

    # Assemble spells matching exact budget
    selected: List[str] = []

    # Add Tier 3 spells
    for sp_id in theme_t3:
        if sp_id not in selected and len([s for s in selected if get_spell(s) and get_spell(s).get("tier") == 3]) < t3_count:
            selected.append(sp_id)

    # Add Tier 2 spells
    for sp_id in theme_t2:
        if sp_id not in selected and len([s for s in selected if get_spell(s) and get_spell(s).get("tier") == 2]) < t2_count:
            selected.append(sp_id)

    # Add Tier 1 spells
    if t1_count > 0:
        for sp_id in theme_t1:
            if sp_id not in selected:
                selected.append(sp_id)
                break

    # Fallback to ensure starter budget if candidate pool was small
    fallback_pool = ["firebolt_t3_st", "arcane_dart_t3_st", "conjure_blade_t3_st", "mend_t3_st", "weaken_t3_st"]
    for sp_id in fallback_pool:
        if len(selected) < t3_count and sp_id not in selected:
            selected.append(sp_id)

    return selected


def compute_effective_spell_mp_cost(
    spell: Mapping[str, Any],
    *,
    player_attrs: Mapping[str, Any] | None = None,
    status_effects: Any = None,
    cast_mode: str = "standard",
    is_basic_strike: bool = False,
) -> int:
    """Compute effective spell MP cost through the unified 5-step pipeline.

    1. Base ``spell["mp_cost"]`` (0-MP basics, 3-pip Ultimates, and 0-MP Pacts stay 0 before status).
    2. Cast Mode MP multiplier (``snap`` 0.75x / ``standard`` 1.00x / ``overcast`` 1.50x;
       ``clarity_t3_st``, ``mana_tide_t2_st``, and ``cast_mode_locked == "standard"`` lock to ``"standard"``).
    3. ``quickened`` rune ``-25%`` (skipped when ``quickened_baked`` is truthy).
    4. Tier-mapped catalyst ``mp_discount`` + ungated ``sig_mp_extra`` (floor 1 if > 0).
    5. ``get_status_spell_mp_cost_delta(status_effects)`` (e.g., ``Study Fatigue`` +2 MP).
    """
    if not isinstance(spell, Mapping):
        return 0
    sp_id = canonicalize_spell_id(str(spell.get("id") or "").strip())
    if is_basic_strike or bool(spell.get("is_basic_strike")) or sp_id.startswith("awk_basic_"):
        return 0
    if bool(spell.get("is_ultimate")) and int(spell.get("pip_cost", 0) or 0) > 0:
        return 0
    if bool(spell.get("is_pact_skill")):
        return 0

    try:
        base_mp = max(0, int(spell.get("mp_cost", 0) or 0))
    except (TypeError, ValueError):
        base_mp = 0

    is_locked_standard = (
        str(spell.get("cast_mode_locked") or "").strip().lower() == "standard"
        or sp_id in ("clarity_t3_st", "mana_tide_t2_st")
    )
    mode_key = "standard" if is_locked_standard else str(cast_mode or "standard").strip().lower()
    mode_spec = CAST_MODES.get(mode_key) or CAST_MODES["standard"]
    mp_mult = float(mode_spec.get("mp_mult", 1.0) or 1.0)
    eff_mp = max(1, int(round(base_mp * mp_mult))) if base_mp > 0 else 0

    raw_affixes = spell.get("affixes") if isinstance(spell.get("affixes"), (list, tuple, set)) else ()
    raw_runes = spell.get("runes") if isinstance(spell.get("runes"), (list, tuple, set)) else ()
    affixes = {str(a or "").strip().lower() for a in raw_affixes} | {
        str(r or "").strip().lower() for r in raw_runes
    }
    if "quickened" in affixes and not bool(spell.get("quickened_baked")) and eff_mp > 0:
        eff_mp = max(1, int(round(eff_mp * 0.75)))

    if eff_mp > 0 and isinstance(player_attrs, Mapping):
        try:
            sp_tier = int(spell.get("tier") or 3)
        except (TypeError, ValueError):
            sp_tier = 3
        discounts = player_attrs.get("spell_mp_discount_by_tier")
        if isinstance(discounts, Mapping):
            tier_discount = int(discounts.get(sp_tier, discounts.get(str(sp_tier), 0)) or 0)
        else:
            tier_discount = int(
                player_attrs.get("spell_mp_discount_extra", player_attrs.get("sig_mp_extra", 0)) or 0
            )
        if tier_discount > 0:
            eff_mp = max(1, eff_mp - tier_discount)
        sp_mp_pct_red = min(0.50, max(0.0, float(player_attrs.get("spell_mp_pct_reduction", 0.0) or 0.0)))
        if eff_mp > 0 and sp_mp_pct_red > 0.0:
            eff_mp = max(1, int(round(eff_mp * (1.0 - sp_mp_pct_red))))

    if status_effects is not None:
        from mechanics.combat.status_effects import get_status_spell_mp_cost_delta

        eff_mp += max(0, int(get_status_spell_mp_cost_delta(status_effects) or 0))

    return max(0, int(eff_mp))


def resolve_dual_element_weapon_layering(
    base_dmg: int,
    native_elem: str | None,
    imbue_elem: str | None,
) -> list[tuple[str, int, float]]:
    """Resolve elemental weapon layering packets `(element, damage, weight)` for imbued hits.

    - Plain physical weapon -> ``[(imbue_elem, base_dmg, 1.0)]``
    - Off-match elemental weapon -> ``[(native_elem, 70%, 1.0), (imbue_elem, 30%, 1.0)]``
    - Matching elemental weapon -> ``[(native_elem, round(base_dmg * 1.12), 1.0)]``
    """
    dmg = max(0, int(base_dmg or 0))
    canon_native = resolve_canonical_element(native_elem) if native_elem else ""
    canon_imbue = resolve_canonical_element(imbue_elem) if imbue_elem else ""

    if not imbue_elem or canon_imbue not in CANONICAL_ELEMENTS:
        out_elem = canon_native if canon_native in ALL_CANONICAL_DAMAGE_TYPES else "physical"
        return [(out_elem, dmg, 1.0)]

    if not native_elem or canon_native not in CANONICAL_ELEMENTS:
        return [(canon_imbue, dmg, 1.0)]

    if canon_native == canon_imbue:
        amp_dmg = int(round(dmg * 1.12)) if dmg > 0 else 0
        return [(canon_native, amp_dmg, 1.0)]

    primary_dmg = int(round(dmg * 0.70))
    secondary_dmg = max(0, dmg - primary_dmg)
    return [(canon_native, primary_dmg, 1.0), (canon_imbue, secondary_dmg, 1.0)]


def calculate_spell_damage(
    caster_matk: int,
    spell: Dict[str, Any],
    affinity_multiplier: float = 1.0,
    defender_attrs: Optional[Dict[str, Any]] = None,
    armor_type_dt: Optional[Dict[str, Any]] = None,
    armor_base_dt: int = 0,
    sunder_pct: float = 0.0,
    armor_base_magic_dt: Optional[int] = None,
    caster_level: int = 1,
) -> int:
    """
    Computes outgoing spell damage using the Unified additive_v2 FNV DR -> DT -> Floor pipeline.

    Raw = MATK * spell.power_mult * affinity_multiplier (TYPE_AFFINITIES matchup)

    Physical/ballistic/explosive/energy resolve against base_dt + delta + innate_phys_dt;
    all 11 Primal/Refined/Metaphysical elements resolve against base_magic_dt + delta + innate_magic_dt.
    """
    from mechanics.combat.formulas import _lookup_gear_dr, _lookup_type_dt_delta, matches_damage_type
    from mechanics.system.elements import is_elemental_or_metaphysical

    spell_runes = {
        str(x or "").strip().lower()
        for x in (list(spell.get("affixes") or ()) + list(spell.get("runes") or ()))
    }
    power_mult = float(spell.get("power_mult", 1.0))
    if spell.get("duplicate_empowered"):
        power_mult *= 1.20
    if "empowered" in spell_runes and not spell.get("empowered_baked"):
        power_mult *= 1.20
    damage_type = str(spell.get("damage_type") or "magical")
    raw_damage = max(1.0, float(caster_matk) * power_mult * affinity_multiplier * 0.75)

    def_attrs = defender_attrs or {}
    is_resistant = False

    # Check taxonomy immunities, resistances, and weaknesses
    if def_attrs:
        if (
            str(def_attrs.get("physicality") or "").strip().lower() == "non_corporeal"
            and resolve_canonical_element(damage_type) in ("physical", "ballistic")
        ):
            return 0
        target_immunities = def_attrs.get("immunities", [])
        target_resistances = def_attrs.get("resistances", [])
        target_weaknesses = def_attrs.get("weaknesses", [])

        if matches_damage_type(target_immunities, damage_type):
            return 0
        if matches_damage_type(target_resistances, damage_type):
            raw_damage *= 0.5
            is_resistant = True
        if matches_damage_type(target_weaknesses, damage_type):
            raw_damage *= 1.5

    # Check for sundering affix/rune in spell metadata if not explicitly passed, capped <= 0.75
    eff_sunder = max(0.0, float(sunder_pct or 0.0))
    if eff_sunder <= 0.0 and "sundering" in spell_runes:
        eff_sunder = 0.35
    sunder_pct = min(0.75, eff_sunder)

    # ── Unified additive_v2 FNV DR -> DT -> Floor ────────────────────────────
    is_elem = is_elemental_or_metaphysical(damage_type)
    pierces_dt = bool(spell.get("pierces_dt"))
    innate_magic_dr = float(def_attrs.get("innate_magic_dr", 0.0) or 0.0)
    magic_dr_bonus = float(def_attrs.get("magic_dr_bonus", 0.0) or 0.0)
    dr_cap = float(def_attrs.get("max_dr_cap", 0.85) or 0.85)
    gear_dr = def_attrs.get("gear_dr") or {}
    ch_gear_dr = _lookup_gear_dr(gear_dr, damage_type)
    if is_elem:
        raw_dr = ch_gear_dr + innate_magic_dr + magic_dr_bonus
        total_dr = max(-0.50, min(dr_cap, (raw_dr * (1.0 - sunder_pct)) if raw_dr > 0 else raw_dr))
    else:
        raw_dr = ch_gear_dr
        total_dr = max(-0.50, min(dr_cap, (raw_dr * (1.0 - sunder_pct)) if raw_dr > 0 else raw_dr))
    damage_after_dr = raw_damage * (1.0 - total_dr)

    if pierces_dt:
        gear_dt = 0
        innate_dt = int(def_attrs.get("innate_magic_dt", 0) or 0) if is_elem else int(def_attrs.get("innate_phys_dt", 0) or 0)
    else:
        eff_type_dt = armor_type_dt if armor_type_dt is not None else (def_attrs.get("type_dt") or {})
        delta_dt = _lookup_type_dt_delta(eff_type_dt, damage_type)
        if is_elem:
            eff_base_magic_dt = (
                int(def_attrs["base_magic_dt"])
                if "base_magic_dt" in def_attrs
                else int(armor_base_magic_dt or 0)
            )
            gear_dt = max(0, eff_base_magic_dt + delta_dt)
            innate_dt = int(def_attrs.get("innate_magic_dt", 0) or 0)
        else:
            eff_base_dt = (
                int(def_attrs["base_dt"])
                if "base_dt" in def_attrs
                else int(armor_base_dt or 0)
            )
            gear_dt = max(0, eff_base_dt + delta_dt)
            innate_dt = int(def_attrs.get("innate_phys_dt", 0) or 0)
    effective_dt = (gear_dt + innate_dt) * (1.0 - sunder_pct)
    penetrating = damage_after_dr - effective_dt

    # Step 3: Floor & Level-Unified Power Scaling
    floor_damage = raw_damage * (0.30 if is_resistant else 0.20)
    net_after_dt = max(floor_damage, penetrating)
    eff_level = max(1, int(caster_level or 1))
    scaled_damage = max(6.0, net_after_dt * 0.72 + (eff_level * 2.1))
    return max(1, int(round(scaled_damage)))



def format_spell_choice_label(spell: Dict[str, Any], hit_chance: int, player_mp: int) -> str:
    """Formats an aesthetic, informative label for combat spell choices."""
    emoji = spell.get("emoji", "🔮")
    name = spell.get("name", "Spell")
    mp_cost = spell.get("mp_cost", 0)
    if spell.get("is_ultimate") and int(spell.get("pip_cost", 0) or 0) > 0:
        pips = int(spell.get("pip_cost", 3))
        scope = "AOE" if spell.get("target_type") == "aoe" else "ST"
        return f"{emoji} {name} ({pips} Pips • {scope})"
    discipline = spell.get("discipline", "attack")
    target_type = spell.get("target_type", "single")
    crit_bonus = spell.get("crit_bonus", 0.0)

    if discipline == "attack":
        if target_type == "chain":
            return f"{emoji} {name} ({mp_cost} MP • Chain)"
        elif target_type == "aoe":
            return f"{emoji} {name} ({mp_cost} MP • AOE)"
        elif crit_bonus >= 0.12:
            crit_pct = int(crit_bonus * 100)
            return f"{emoji} {name} ({mp_cost} MP • +{crit_pct}% Crit)"
        else:
            return f"{emoji} {name} ({mp_cost} MP • ST)"
    elif discipline == "support":
        if "heal_amount" in spell:
            return f"{emoji} {name} (+{spell['heal_amount']} HP • {mp_cost} MP)"
        elif "mp_amount" in spell:
            return f"{emoji} {name} (+{spell['mp_amount']} MP • Free)"
        else:
            buff_pct = int(spell.get("buff_pct", 0.15) * 100)
            return f"{emoji} {name} (+{buff_pct}% {spell.get('stat_target', 'DEF')} • {mp_cost} MP)"
    elif discipline == "summon":
        count = spell.get("summon_count", 1)
        dur = spell.get("summon_duration", 3)
        return f"{emoji} {name} ({count}x • {dur}t • {mp_cost} MP)"
    else:  # Curse / hybrid debuff
        debuff_pct = int(spell.get("debuff_pct", 0.15) * 100)
        scope = "Chain" if target_type == "chain" else ("AOE" if target_type == "aoe" else "ST")
        return f"{emoji} {name} (-{debuff_pct}% {spell.get('stat_target', 'ATK')} • {mp_cost} MP • {scope})"

