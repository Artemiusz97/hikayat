from __future__ import annotations

"""Pure Layer-2 Attribute Breakpoints (`4 / 7 / 10`), Tier-11 Apex, and Build Cues.

Belongs here:
- Canonical `BREAKPOINT_SPECS` for all 21 `4/7/10` breakpoints and 7 `11` Apex capstones
  (both combat and `isNonCombat` everyday/social/academic equivalents).
- Strict actor-role passive evaluation (`player`, `companion`, `enemy`).
- Player-only Tier-11 Apex gating and per-stat allocation preview.
- Aptitude build title resolution and zero-digit qualitative LLM/Dossier cues.

Does not belong here: SQLite access (`db/`), turn orchestration (`services/`),
API delivery (`api/`), or `content.character_data` imports.
"""

from typing import Any, Mapping

from .constants import (
    APEX_MIN_LEVEL,
    APEX_POINT_COST,
    APEX_STAT_VALUE,
    APEX_TITLES,
    APTITUDE_BUILD_TITLES,
    BASE_STAT_VALUE,
    CORE_ATTRIBUTES,
    MAX_STAT_VALUE,
    STAT_COLUMN_MAP,
)
from .vitals import derive_hp, derive_mp, derive_regen

_STAT_LEVEL_BANDS: tuple[tuple[int, str], ...] = (
    (3, "Untested"),
    (8, "Seasoned"),
    (14, "Veteran"),
    (24, "Formidable"),
    (39, "Legendary"),
    (999, "Mythic"),
)

_QUALITATIVE_STRENGTH_PHRASES: dict[str, tuple[str, str]] = {
    "STR": ("immense physical might", "solid physical strength"),
    "AGI": ("blurring agility", "quick reflexes"),
    "END": ("unyielding stamina", "steady endurance"),
    "INT": ("razor-sharp intellect", "keen intellect"),
    "PER": ("hawk-eyed perception", "attentive senses"),
    "CHA": ("commanding presence", "winning charm"),
    "LUK": ("uncanny fortune", "lucky instincts"),
}


def _spec(
    stat: str,
    tier: int,
    title: str,
    combat_effects: dict[str, Any],
    non_combat_effects: dict[str, Any],
) -> dict[str, Any]:
    spec_id = f"{stat.lower()}_{tier}"
    return {
        "id": spec_id,
        "stat": stat,
        "tier": tier,
        "title": title,
        "is_apex": tier == APEX_STAT_VALUE,
        "combat_effects": combat_effects,
        "non_combat_effects": non_combat_effects,
        "summary_key": f"attr.breakpoint.{spec_id}.combat",
        "non_combat_summary_key": f"attr.breakpoint.{spec_id}.non_combat",
    }


BREAKPOINT_SPECS: dict[str, dict[int, dict[str, Any]]] = {
    "STR": {
        4: _spec(
            "STR",
            4,
            "Firm Grip",
            combat_effects={"stagger_shred_pct": 0.05, "carry_slots_bonus": 5},
            non_combat_effects={
                "carry_slots_bonus": 5,
                "check_edges": {"athletics": 1, "pe": 1},
            },
        ),
        7: _spec(
            "STR",
            7,
            "Crushing Force",
            combat_effects={"heavy_damage_mult_bonus": 0.10, "knockdown_res_pct": 0.10},
            non_combat_effects={
                "physical_fatigue_mult": 0.85,
                "check_edges": {"physical_club": 1, "bold": 1},
            },
        ),
        10: _spec(
            "STR",
            10,
            "Juggernaut",
            combat_effects={
                "heavy_unarmed_ap_bonus": 0.10,
                "stagger_res_pct": 0.15,
                "carry_slots_bonus": 10,
            },
            non_combat_effects={
                "carry_slots_bonus": 10,
                "mundane_labor_effortless": True,
                "check_edges": {"physical_presence": 1},
            },
        ),
        11: _spec(
            "STR",
            11,
            APEX_TITLES["STR"],
            combat_effects={
                "heavy_unarmed_ap_bonus": 0.15,
                "stagger_on_crit": True,
                "check_edges": {"intimidate": 2, "bold": 2},
            },
            non_combat_effects={
                "physical_challenge_dominance": True,
                "check_edges": {"athletics": 2, "bold": 2, "physical_presence": 2, "intimidate": 2},
            },
        ),
    },
    "AGI": {
        4: _spec(
            "AGI",
            4,
            "Quick Step",
            combat_effects={"init_flat": 6, "eva": 4},
            non_combat_effects={
                "stealth_noise_delta": -4,
                "check_edges": {"nimble_banter": 1, "timing": 1},
            },
        ),
        7: _spec(
            "AGI",
            7,
            "Blur",
            combat_effects={"offhand_followup_chance": 0.08, "stealth_bonus": 10},
            non_combat_effects={
                "stealth_bonus": 10,
                "check_edges": {"quick_escape": 1, "curfew_evasion": 1, "flee": 1},
            },
        ),
        10: _spec(
            "AGI",
            10,
            "Slipstream",
            combat_effects={"init_flat": 12, "first_dodge_counter_crit_pct": 0.10},
            non_combat_effects={
                "banter_social_energy_mult": 0.90,
                "effortless_timing": True,
            },
        ),
        11: _spec(
            "AGI",
            11,
            APEX_TITLES["AGI"],
            combat_effects={
                "round1_init_flat": 35,
                "eva": 10,
                "offhand_followup_chance": 0.15,
                "check_edges": {"stealth": 2, "flee": 2},
            },
            non_combat_effects={
                "awkward_scene_disengage": True,
                "check_edges": {"stealth": 2, "curfew_evasion": 2, "disengagement": 2, "flee": 2},
            },
        ),
    },
    "END": {
        4: _spec(
            "END",
            4,
            "Iron Lungs",
            combat_effects={"dt_flat": 2, "hazard_res_pct": 0.10},
            non_combat_effects={
                "study_fatigue_duration_mult": 0.75,
                "study_fatigue_penalty_cap": -6,
                "weather_discomfort_mult": 0.75,
            },
        ),
        7: _spec(
            "END",
            7,
            "Second Wind",
            combat_effects={
                "hp_regen_per_point_above_6": 1,
                "hp_regen_floor": 4,
                "study_fatigue_penalty_reduction_pct": 0.03,
            },
            non_combat_effects={
                "study_fatigue_duration_mult": 0.50,
                "study_fatigue_penalty_cap": -4,
                "check_edges": {"composure": 1, "pushback": 1},
            },
        ),
        10: _spec(
            "END",
            10,
            "Bastion",
            combat_effects={
                "stun_res_pct": 0.10,
                "knockdown_res_pct": 0.10,
                "damage_taken_mult": 0.95,
            },
            non_combat_effects={
                "study_fatigue_burnout_immune": True,
                "social_energy_bonus": 15,
            },
        ),
        11: _spec(
            "END",
            11,
            APEX_TITLES["END"],
            combat_effects={
                "grit_once_per_combat": True,
                "grit_dt_bonus": 6,
                "weather_exposure_immune": True,
                "study_fatigue_duration_mult": 0.50,
            },
            non_combat_effects={
                "weather_exposure_immune": True,
                "study_fatigue_burnout_immune": True,
                "study_fatigue_penalty_immune": True,
                "study_fatigue_penalty_cap": 0,
                "study_fatigue_duration_mult": 0.0,
                "social_energy_bonus": 25,
                "check_edges": {"composure": 2, "anti_coercion": 2},
            },
        ),
    },
    "INT": {
        4: _spec(
            "INT",
            4,
            "Sharp Focus",
            combat_effects={
                "mp_regen_bonus": 1,
                "spell_potency_pct": 0.05,
                "status_potency_pct": 0.05,
            },
            non_combat_effects={"academic_gain_mult": 1.10},
        ),
        7: _spec(
            "INT",
            7,
            "Insightful",
            combat_effects={
                "spell_mp_flat_reduction": 1,
                "check_edges": {"clue": 1, "research": 1, "exam": 1},
            },
            non_combat_effects={
                "study_efficiency_bonus": True,
                "check_edges": {"clue": 1, "research": 1, "exam": 1},
            },
        ),
        10: _spec(
            "INT",
            10,
            "Arcane Savant",
            combat_effects={"spell_crit_chance": 0.08, "reaction_burst_bonus_pct": 0.20},
            non_combat_effects={"academic_gain_mult": 1.20, "examine_extra_insight": True},
        ),
        11: _spec(
            "INT",
            11,
            APEX_TITLES["INT"],
            combat_effects={
                "spell_mp_pct_reduction": 0.15,
                "spell_potency_pct": 0.15,
                "status_potency_pct": 0.15,
                "magic_dr_pct": 0.10,
                "check_edges": {"academic": 2, "clue": 2, "deduction": 2},
            },
            non_combat_effects={
                "auto_spot_contradictions": True,
                "exam_mastery": True,
                "check_edges": {"academic": 2, "debate": 2, "clue": 2, "deduction": 2},
            },
        ),
    },
    "PER": {
        4: _spec(
            "PER",
            4,
            "Keen Eye",
            combat_effects={"acc": 4, "crit_damage": 0.05},
            non_combat_effects={"check_edges": {"detail": 1, "examine": 1}},
        ),
        7: _spec(
            "PER",
            7,
            "Analytical Gaze",
            combat_effects={
                "auto_dossier_stage1": True,
                "auto_scan_weaknesses": 1,
                "ap_bonus": 0.05,
            },
            non_combat_effects={
                "auto_dossier_stage1": True,
                "check_edges": {"lie_detect": 1, "call_bluff": 1},
            },
        ),
        10: _spec(
            "PER",
            10,
            "Hawk Sight",
            combat_effects={
                "ap_bonus": 0.10,
                "crit_damage": 0.10,
                "blinded_glancing_immune": True,
            },
            non_combat_effects={
                "early_mood_shift_read": True,
                "check_edges": {"vibe_read": 1, "read_intent": 1},
            },
        ),
        11: _spec(
            "PER",
            11,
            APEX_TITLES["PER"],
            combat_effects={
                "auto_scan_all_weaknesses": True,
                "crit_damage": 0.15,
                "ap_bonus": 0.10,
                "check_edges": {"PER": 2, "lie_detect": 2, "detail": 2, "call_bluff": 2},
            },
            non_combat_effects={
                "passive_hidden_stature_flag": True,
                "effortless_motive_read": True,
                "check_edges": {"PER": 2, "read_intent": 2, "lie_detect": 2, "call_bluff": 2},
            },
        ),
    },
    "CHA": {
        4: _spec(
            "CHA",
            4,
            "Rallying Voice",
            combat_effects={"companion_atk_mult_bonus": 0.05, "solo_parley_bonus_pct": 0.04},
            non_combat_effects={"daily_hangout_affinity_bonus": 1, "store_discount_pct": 5},
        ),
        7: _spec(
            "CHA",
            7,
            "Trusted Lead",
            combat_effects={
                "companion_acc_bonus": 6,
                "synergy_damage_bonus_pct": 0.10,
                "solo_demoralize_res_pct": 0.10,
            },
            non_combat_effects={
                "social_drain_mult": 0.90,
                "check_edges": {"persuade": 1, "charm": 1, "bluff": 1},
            },
        ),
        10: _spec(
            "CHA",
            10,
            "Commanding Presence",
            combat_effects={"parley_dc_reduction": 1, "store_discount_pct": 8},
            non_combat_effects={
                "store_discount_pct": 8,
                "leadership_dc_reduction": 1,
                "clear_the_air_dc_reduction": 1,
            },
        ),
        11: _spec(
            "CHA",
            11,
            APEX_TITLES["CHA"],
            combat_effects={
                "companion_atk_mult_bonus": 0.15,
                "synergy_cap_bonus": 1,
                "solo_round1_enemy_atk_mult": 0.90,
                "parley_max_tier": 3,
                "store_discount_pct": 15,
                "check_edges": {"social": 2, "barter": 2, "persuade": 2, "charm": 2, "bluff": 2},
            },
            non_combat_effects={
                "store_discount_pct": 15,
                "social_drain_mult": 0.80,
                "effortless_crowd_rapport": True,
                "check_edges": {
                    "social": 2,
                    "barter": 2,
                    "leadership": 2,
                    "persuade": 2,
                    "charm": 2,
                },
            },
        ),
    },
    "LUK": {
        4: _spec(
            "LUK",
            4,
            "Charmed",
            combat_effects={"crit_chance": 0.04, "uncommon_loot_weight_bonus": 0.10},
            non_combat_effects={"rare_find_bonus": 0.05},
        ),
        7: _spec(
            "LUK",
            7,
            "Serendipity",
            combat_effects={"serendipity_once_per_combat": True},
            non_combat_effects={
                "non_combat_crit_fail_soften": 0.15,
                "part_time_payout_mult_bonus": 0.10,
            },
        ),
        10: _spec(
            "LUK",
            10,
            "Fortunate",
            combat_effects={"crit_chance": 0.06, "rare_loot_weight_bonus": 0.20},
            non_combat_effects={"rare_find_bonus": 0.15, "awkward_slip_recovery": True},
        ),
        11: _spec(
            "LUK",
            11,
            APEX_TITLES["LUK"],
            combat_effects={
                "fate_touched_once_per_combat": True,
                "mythic_loot_weight_bonus": 0.25,
                "check_edges": {"LUK": 2, "wildcard": 2},
            },
            non_combat_effects={
                "zero_crit_fail_at_50_pct_odds": True,
                "rare_find_bonus": 0.25,
                "check_edges": {"LUK": 2, "wildcard": 2},
            },
        ),
    },
}


def _safe_int(val: Any, default: int = BASE_STAT_VALUE) -> int:
    try:
        if isinstance(val, float):
            return int(round(val))
        return int(val)
    except (TypeError, ValueError):
        return int(default)


def _has_direct_stat_keys(mapping: Mapping[str, Any]) -> bool:
    for stat in CORE_ATTRIBUTES:
        col = STAT_COLUMN_MAP[stat]
        if stat in mapping or stat.lower() in mapping or col in mapping:
            return True
    return False


def _read_single_stat(src: Mapping[str, Any], stat: str, default: int = BASE_STAT_VALUE) -> int:
    col = STAT_COLUMN_MAP[stat]
    for key in (stat, col, stat.lower()):
        val = src.get(key)
        if val is not None:
            return _safe_int(val, default)
    return int(default)


def _extract_stat_map(
    stats: Mapping[str, Any] | None,
    *,
    prefer_key: str | None = None,
) -> dict[str, int]:
    """Extract normalized 7-stat mapping from flat, DB-column, nested, or envelope dicts."""
    if not isinstance(stats, Mapping):
        return {stat: BASE_STAT_VALUE for stat in CORE_ATTRIBUTES}

    source: Mapping[str, Any] | None = None
    if prefer_key and isinstance(stats.get(prefer_key), Mapping):
        source = stats[prefer_key]
    elif _has_direct_stat_keys(stats):
        source = stats
    elif isinstance(stats.get("stats"), Mapping):
        source = stats["stats"]

    if source is not None:
        return {stat: max(1, _read_single_stat(source, stat)) for stat in CORE_ATTRIBUTES}

    if prefer_key == "effective" and isinstance(stats.get("base"), Mapping):
        base_src = stats["base"]
        deltas = stats.get("deltas") if isinstance(stats.get("deltas"), Mapping) else None
        gear_d = stats.get("gear_deltas") if isinstance(stats.get("gear_deltas"), Mapping) else None
        status_d = stats.get("status_deltas") if isinstance(stats.get("status_deltas"), Mapping) else None
        out: dict[str, int] = {}
        for stat in CORE_ATTRIBUTES:
            val = _read_single_stat(base_src, stat)
            if deltas is not None:
                val += _safe_int(deltas.get(stat, 0), 0)
            else:
                if gear_d is not None:
                    val += _safe_int(gear_d.get(stat, 0), 0)
                if status_d is not None:
                    val += _safe_int(status_d.get(stat, 0), 0)
            out[stat] = max(1, val)
        return out

    return {stat: BASE_STAT_VALUE for stat in CORE_ATTRIBUTES}


def _default_combat_mods() -> dict[str, Any]:
    return {
        "dt_flat": 0,
        "init_flat": 0,
        "round1_init_flat": 0,
        "eva": 0,
        "acc": 0,
        "stealth_bonus": 0,
        "carry_slots_bonus": 0,
        "stagger_shred_pct": 0.0,
        "heavy_damage_mult_bonus": 0.0,
        "heavy_unarmed_ap_bonus": 0.0,
        "ap_bonus": 0.0,
        "crit_chance": 0.0,
        "crit_damage": 0.0,
        "spell_crit_chance": 0.0,
        "spell_potency_pct": 0.0,
        "status_potency_pct": 0.0,
        "reaction_burst_bonus_pct": 0.0,
        "spell_mp_flat_reduction": 0,
        "spell_mp_pct_reduction": 0.0,
        "magic_dr_pct": 0.0,
        "damage_taken_mult": 1.0,
        "hp_regen_bonus": 0,
        "hp_regen_floor": 0,
        "mp_regen_bonus": 0,
        "offhand_followup_chance": 0.0,
        "first_dodge_counter_crit_pct": 0.0,
        "knockdown_res_pct": 0.0,
        "stagger_res_pct": 0.0,
        "stun_res_pct": 0.0,
        "hazard_res_pct": 0.0,
        "solo_demoralize_res_pct": 0.0,
        "blinded_glancing_immune": False,
        "weather_exposure_immune": False,
        "stagger_on_crit": False,
        "grit_once_per_combat": False,
        "grit_dt_bonus": 0,
        "serendipity_once_per_combat": False,
        "fate_touched_once_per_combat": False,
        "auto_dossier_stage1": False,
        "auto_scan_weaknesses": 0,
        "auto_scan_all_weaknesses": False,
        "companion_atk_mult_bonus": 0.0,
        "companion_acc_bonus": 0,
        "synergy_damage_bonus_pct": 0.0,
        "synergy_cap_bonus": 0,
        "solo_parley_bonus_pct": 0.0,
        "solo_round1_enemy_atk_mult": 1.0,
        "parley_dc_reduction": 0,
        "parley_max_tier": 0,
        "store_discount_pct": 0,
        "uncommon_loot_weight_bonus": 0.0,
        "rare_loot_weight_bonus": 0.0,
        "mythic_loot_weight_bonus": 0.0,
        "study_fatigue_duration_mult": 1.0,
        "study_fatigue_penalty_reduction_pct": 0.0,
    }


def _default_non_combat_mods() -> dict[str, Any]:
    return {
        "carry_slots_bonus": 0,
        "stealth_noise_delta": 0,
        "stealth_bonus": 0,
        "banter_social_energy_mult": 1.0,
        "effortless_timing": False,
        "awkward_scene_disengage": False,
        "physical_fatigue_mult": 1.0,
        "mundane_labor_effortless": False,
        "physical_challenge_dominance": False,
        "study_fatigue_duration_mult": 1.0,
        "study_fatigue_penalty_cap": -10,
        "study_fatigue_burnout_immune": False,
        "study_fatigue_penalty_immune": False,
        "weather_discomfort_mult": 1.0,
        "weather_exposure_immune": False,
        "social_energy_bonus": 0,
        "academic_gain_mult": 1.0,
        "study_efficiency_bonus": False,
        "examine_extra_insight": False,
        "auto_spot_contradictions": False,
        "exam_mastery": False,
        "auto_dossier_stage1": False,
        "early_mood_shift_read": False,
        "passive_hidden_stature_flag": False,
        "effortless_motive_read": False,
        "daily_hangout_affinity_bonus": 0,
        "store_discount_pct": 0,
        "social_drain_mult": 1.0,
        "leadership_dc_reduction": 0,
        "clear_the_air_dc_reduction": 0,
        "effortless_crowd_rapport": False,
        "rare_find_bonus": 0.0,
        "non_combat_crit_fail_soften": 0.0,
        "part_time_payout_mult_bonus": 0.0,
        "awkward_slip_recovery": False,
        "zero_crit_fail_at_50_pct_odds": False,
    }


def resolve_apex_stat(
    base_stats: Mapping[str, Any] | None,
    *,
    strict: bool = False,
) -> str | None:
    """Return the single base stat `>= 11`, else `None`.

    Raises `ValueError` only when `strict=True` and multiple stats are `>= 11`.
    """
    if not isinstance(base_stats, Mapping):
        return None
    stat_map = _extract_stat_map(base_stats, prefer_key="base")
    apex_matches = [stat for stat in CORE_ATTRIBUTES if stat_map[stat] >= APEX_STAT_VALUE]
    if not apex_matches:
        return None
    if strict and len(apex_matches) > 1:
        raise ValueError(f"Multiple Tier-11 Apex stats detected: {', '.join(apex_matches)}")
    return apex_matches[0]


def _apply_combat_spec(
    combat_mods: dict[str, Any],
    spec: Mapping[str, Any],
    eff_map: Mapping[str, int],
    *,
    is_solo: bool,
) -> None:
    eff = spec["combat_effects"]
    stat = spec["stat"]
    tier = spec["tier"]

    if stat == "CHA":
        if is_solo:
            combat_mods["solo_parley_bonus_pct"] += float(eff.get("solo_parley_bonus_pct", 0.0))
            combat_mods["solo_demoralize_res_pct"] += float(eff.get("solo_demoralize_res_pct", 0.0))
            if "solo_round1_enemy_atk_mult" in eff:
                combat_mods["solo_round1_enemy_atk_mult"] = min(
                    combat_mods["solo_round1_enemy_atk_mult"],
                    float(eff["solo_round1_enemy_atk_mult"]),
                )
        else:
            combat_mods["companion_atk_mult_bonus"] += float(eff.get("companion_atk_mult_bonus", 0.0))
            combat_mods["companion_acc_bonus"] += int(eff.get("companion_acc_bonus", 0))
            combat_mods["synergy_damage_bonus_pct"] += float(eff.get("synergy_damage_bonus_pct", 0.0))
            combat_mods["synergy_cap_bonus"] += int(eff.get("synergy_cap_bonus", 0))

    if stat == "END" and tier == 7:
        combat_mods["hp_regen_bonus"] += max(0, eff_map["END"] - 6)
        combat_mods["hp_regen_floor"] = max(combat_mods["hp_regen_floor"], int(eff.get("hp_regen_floor", 4)))

    _ADDITIVE_INT_KEYS = (
        "dt_flat",
        "init_flat",
        "round1_init_flat",
        "eva",
        "acc",
        "stealth_bonus",
        "spell_mp_flat_reduction",
        "mp_regen_bonus",
        "grit_dt_bonus",
        "auto_scan_weaknesses",
        "parley_dc_reduction",
    )
    for key in _ADDITIVE_INT_KEYS:
        if key in eff:
            combat_mods[key] += int(eff[key])

    _ADDITIVE_FLOAT_KEYS = (
        "stagger_shred_pct",
        "heavy_damage_mult_bonus",
        "heavy_unarmed_ap_bonus",
        "ap_bonus",
        "crit_chance",
        "crit_damage",
        "spell_crit_chance",
        "spell_potency_pct",
        "status_potency_pct",
        "reaction_burst_bonus_pct",
        "spell_mp_pct_reduction",
        "magic_dr_pct",
        "offhand_followup_chance",
        "first_dodge_counter_crit_pct",
        "knockdown_res_pct",
        "stagger_res_pct",
        "stun_res_pct",
        "hazard_res_pct",
        "uncommon_loot_weight_bonus",
        "rare_loot_weight_bonus",
        "mythic_loot_weight_bonus",
        "study_fatigue_penalty_reduction_pct",
    )
    for key in _ADDITIVE_FLOAT_KEYS:
        if key in eff:
            combat_mods[key] += float(eff[key])

    if "damage_taken_mult" in eff:
        combat_mods["damage_taken_mult"] *= float(eff["damage_taken_mult"])
    if "study_fatigue_duration_mult" in eff:
        combat_mods["study_fatigue_duration_mult"] = min(
            combat_mods["study_fatigue_duration_mult"],
            float(eff["study_fatigue_duration_mult"]),
        )
    if "carry_slots_bonus" in eff:
        combat_mods["carry_slots_bonus"] = max(
            combat_mods["carry_slots_bonus"], int(eff["carry_slots_bonus"])
        )
    if "store_discount_pct" in eff:
        combat_mods["store_discount_pct"] = max(combat_mods["store_discount_pct"], int(eff["store_discount_pct"]))
    if "parley_max_tier" in eff:
        combat_mods["parley_max_tier"] = max(combat_mods["parley_max_tier"], int(eff["parley_max_tier"]))

    _BOOL_OR_KEYS = (
        "blinded_glancing_immune",
        "weather_exposure_immune",
        "stagger_on_crit",
        "grit_once_per_combat",
        "serendipity_once_per_combat",
        "fate_touched_once_per_combat",
        "auto_dossier_stage1",
        "auto_scan_all_weaknesses",
    )
    for key in _BOOL_OR_KEYS:
        if eff.get(key):
            combat_mods[key] = True


def _apply_non_combat_spec(non_combat_mods: dict[str, Any], spec: Mapping[str, Any]) -> None:
    eff = spec["non_combat_effects"]

    # Tier-replacing "best value" caps/overrides (not additive across tiers)
    if "carry_slots_bonus" in eff:
        non_combat_mods["carry_slots_bonus"] = max(
            non_combat_mods["carry_slots_bonus"], int(eff["carry_slots_bonus"])
        )
    if "study_fatigue_duration_mult" in eff:
        non_combat_mods["study_fatigue_duration_mult"] = min(
            non_combat_mods["study_fatigue_duration_mult"],
            float(eff["study_fatigue_duration_mult"]),
        )
    if "study_fatigue_penalty_cap" in eff:
        non_combat_mods["study_fatigue_penalty_cap"] = max(
            non_combat_mods["study_fatigue_penalty_cap"],
            int(eff["study_fatigue_penalty_cap"]),
        )
    if "academic_gain_mult" in eff:
        non_combat_mods["academic_gain_mult"] = max(
            non_combat_mods["academic_gain_mult"],
            float(eff["academic_gain_mult"]),
        )
    if "social_energy_bonus" in eff:
        non_combat_mods["social_energy_bonus"] = max(
            non_combat_mods["social_energy_bonus"],
            int(eff["social_energy_bonus"]),
        )
    if "store_discount_pct" in eff:
        non_combat_mods["store_discount_pct"] = max(
            non_combat_mods["store_discount_pct"],
            int(eff["store_discount_pct"]),
        )
    if "social_drain_mult" in eff:
        non_combat_mods["social_drain_mult"] = min(
            non_combat_mods["social_drain_mult"],
            float(eff["social_drain_mult"]),
        )
    if "rare_find_bonus" in eff:
        non_combat_mods["rare_find_bonus"] = max(
            non_combat_mods["rare_find_bonus"],
            float(eff["rare_find_bonus"]),
        )
    if "banter_social_energy_mult" in eff:
        non_combat_mods["banter_social_energy_mult"] = min(
            non_combat_mods["banter_social_energy_mult"],
            float(eff["banter_social_energy_mult"]),
        )
    if "physical_fatigue_mult" in eff:
        non_combat_mods["physical_fatigue_mult"] = min(
            non_combat_mods["physical_fatigue_mult"],
            float(eff["physical_fatigue_mult"]),
        )
    if "weather_discomfort_mult" in eff:
        non_combat_mods["weather_discomfort_mult"] = min(
            non_combat_mods["weather_discomfort_mult"],
            float(eff["weather_discomfort_mult"]),
        )

    for key in ("stealth_noise_delta", "stealth_bonus", "daily_hangout_affinity_bonus",
                "leadership_dc_reduction", "clear_the_air_dc_reduction"):
        if key in eff:
            non_combat_mods[key] += int(eff[key])

    for key in ("non_combat_crit_fail_soften", "part_time_payout_mult_bonus"):
        if key in eff:
            non_combat_mods[key] += float(eff[key])

    for key in (
        "effortless_timing",
        "awkward_scene_disengage",
        "mundane_labor_effortless",
        "physical_challenge_dominance",
        "study_fatigue_burnout_immune",
        "study_fatigue_penalty_immune",
        "weather_exposure_immune",
        "study_efficiency_bonus",
        "examine_extra_insight",
        "auto_spot_contradictions",
        "exam_mastery",
        "auto_dossier_stage1",
        "early_mood_shift_read",
        "passive_hidden_stature_flag",
        "effortless_motive_read",
        "effortless_crowd_rapport",
        "awkward_slip_recovery",
        "zero_crit_fail_at_50_pct_odds",
    ):
        if eff.get(key):
            non_combat_mods[key] = True


def evaluate_attribute_passives(
    effective_stats: Mapping[str, Any],
    base_stats: Mapping[str, Any] | None = None,
    *,
    actor_role: str = "player",
    is_non_combat: bool = False,
    is_solo: bool = False,
) -> dict[str, Any]:
    """Evaluate active `4/7/10` breakpoints and player-only Tier-11 Apex passives.

    Scoping:
    - `player`: `4/7/10` AND `11` Apex evaluate strictly from `base_stats`.
    - `companion`: `4/7/10` evaluate strictly from `base_stats`, `apex_stat = None`.
    - `enemy` (or any other role): empty breakpoints, `apex_stat = None`, zeroed mods.
    """
    role_norm = str(actor_role or "player").strip().lower()
    combat_mods = _default_combat_mods()
    non_combat_mods = _default_non_combat_mods()
    check_edges: dict[str, int] = {}

    if role_norm not in ("player", "companion"):
        return {
            "actor_role": role_norm,
            "is_non_combat": bool(is_non_combat),
            "apex_stat": None,
            "active_breakpoints": [],
            "combat_mods": combat_mods,
            "non_combat_mods": non_combat_mods,
            "check_edges": check_edges,
        }

    eff_map = _extract_stat_map(effective_stats, prefer_key="effective")
    base_map = (
        _extract_stat_map(base_stats, prefer_key="base")
        if base_stats is not None
        else _extract_stat_map(effective_stats, prefer_key="base")
    )
    apex_stat: str | None = resolve_apex_stat(base_stats) if role_norm == "player" else None

    active_breakpoints: list[dict[str, Any]] = []
    for stat in CORE_ATTRIBUTES:
        bp_val = base_map[stat]
        for tier in (4, 7, 10):
            if bp_val >= tier:
                active_breakpoints.append(BREAKPOINT_SPECS[stat][tier])
        if apex_stat == stat:
            active_breakpoints.append(BREAKPOINT_SPECS[stat][APEX_STAT_VALUE])

    for spec in active_breakpoints:
        _apply_non_combat_spec(non_combat_mods, spec)
        if not is_non_combat:
            _apply_combat_spec(combat_mods, spec, eff_map, is_solo=is_solo)
            edge_src = spec["combat_effects"].get("check_edges")
        else:
            edge_src = spec["non_combat_effects"].get("check_edges")
        if isinstance(edge_src, Mapping):
            for edge_key, edge_val in edge_src.items():
                check_edges[edge_key] = check_edges.get(edge_key, 0) + int(edge_val)

    return {
        "actor_role": role_norm,
        "is_non_combat": bool(is_non_combat),
        "apex_stat": apex_stat,
        "active_breakpoints": active_breakpoints,
        "combat_mods": combat_mods,
        "non_combat_mods": non_combat_mods,
        "check_edges": check_edges,
    }


def resolve_aptitude_build_title(
    effective_stats: Mapping[str, Any],
    apex_stat: str | None = None,
) -> dict[str, Any]:
    """Resolve the Apex title or top-2 hybrid archetype title (`Generalist` on flat spreads)."""
    if apex_stat:
        norm_apex = str(apex_stat).strip().upper()
        if norm_apex in APEX_TITLES:
            return {
                "key": f"apex_{norm_apex.lower()}",
                "label": APEX_TITLES[norm_apex],
                "is_apex": True,
            }

    eff_map = _extract_stat_map(effective_stats, prefer_key="effective")
    values = list(eff_map.values())
    max_val = max(values)
    at_max = [stat for stat in CORE_ATTRIBUTES if eff_map[stat] == max_val]
    if len(set(values)) == 1 or len(at_max) >= 3:
        return {"key": "generalist", "label": "Generalist", "is_apex": False}

    ranked = sorted(CORE_ATTRIBUTES, key=lambda stat: (-eff_map[stat], CORE_ATTRIBUTES.index(stat)))
    top1, top2 = ranked[0], ranked[1]
    label = APTITUDE_BUILD_TITLES.get((top1, top2), "Generalist")
    key = label.lower().replace(" ", "_").replace("-", "_")
    return {"key": key, "label": label, "is_apex": False}


def _compute_step_deltas(
    stat: str,
    base_map: Mapping[str, int],
    eff_map: Mapping[str, int],
    level: int,
    *,
    role_tier: str,
    is_non_combat: bool,
    is_apex_step: bool,
) -> dict[str, Any]:
    lvl = max(1, int(level or 1))
    next_base = dict(base_map)
    next_base[stat] = next_base[stat] + 1
    next_eff = dict(eff_map)
    next_eff[stat] = next_eff[stat] + 1

    cur_hp = derive_hp(eff_map["END"], lvl)
    next_hp = derive_hp(next_eff["END"], lvl)
    cur_mp = derive_mp(eff_map["END"], eff_map["INT"], lvl)
    next_mp = derive_mp(next_eff["END"], next_eff["INT"], lvl)
    cur_hp_reg, cur_mp_reg = derive_regen(eff_map["END"], eff_map["INT"])
    next_hp_reg, next_mp_reg = derive_regen(next_eff["END"], next_eff["INT"])

    deltas: dict[str, Any] = {
        "hp_delta": next_hp - cur_hp,
        "mp_delta": next_mp - cur_mp,
        "hp_regen_delta": next_hp_reg - cur_hp_reg,
        "mp_regen_delta": next_mp_reg - cur_mp_reg,
        "check_chance_delta": 8,
    }

    before_passives = evaluate_attribute_passives(
        eff_map, base_map, actor_role=role_tier, is_non_combat=is_non_combat
    )
    after_passives = evaluate_attribute_passives(
        next_eff,
        next_base,
        actor_role=role_tier,
        is_non_combat=is_non_combat,
    )
    mod_key = "non_combat_mods" if is_non_combat else "combat_mods"
    before_mods = before_passives[mod_key]
    after_mods = after_passives[mod_key]
    for k, after_v in after_mods.items():
        before_v = before_mods.get(k)
        if isinstance(after_v, bool):
            if after_v != before_v:
                deltas[k] = after_v
        elif isinstance(after_v, (int, float)) and isinstance(before_v, (int, float)):
            diff = round(after_v - before_v, 4)
            if diff != 0:
                deltas[f"{k}_delta"] = diff
    return deltas


def compute_allocation_preview(
    base_stats: Mapping[str, Any],
    effective_stats: Mapping[str, Any],
    level: int,
    pending_points: int,
    *,
    role_tier: str = "player",
    is_non_combat: bool = False,
) -> dict[str, dict[str, Any]]:
    """Return per-stat level-up allocation eligibility, cost, Apex blocks, and deltas."""
    base_map = _extract_stat_map(base_stats, prefer_key="base")
    eff_map = _extract_stat_map(effective_stats, prefer_key="effective")
    lvl = max(1, int(level or 1))
    pts = max(0, int(pending_points or 0))
    role_norm = str(role_tier or "player").strip().lower()
    existing_apex = resolve_apex_stat(base_map) if role_norm == "player" else None

    preview: dict[str, dict[str, Any]] = {}
    for stat in CORE_ATTRIBUTES:
        cur_base = base_map[stat]

        if cur_base >= APEX_STAT_VALUE:
            preview[stat] = {
                "cost": 0,
                "eligible": False,
                "is_apex_step": False,
                "blocked_reason": "max_apex_reached",
                "deltas": {},
                "unlocks_breakpoint": None,
            }
            continue

        is_apex_step = cur_base == MAX_STAT_VALUE
        if is_apex_step:
            cost = APEX_POINT_COST
            if role_norm != "player":
                eligible, blocked_reason = False, "apex_player_only"
            elif existing_apex is not None:
                eligible, blocked_reason = False, "apex_already_claimed"
            elif lvl < APEX_MIN_LEVEL:
                eligible, blocked_reason = False, "apex_level_locked"
            elif pts < APEX_POINT_COST:
                eligible, blocked_reason = False, "apex_insufficient_points"
            else:
                eligible, blocked_reason = True, None
        else:
            cost = 1
            if pts < 1:
                eligible, blocked_reason = False, "insufficient_points"
            else:
                eligible, blocked_reason = True, None

        next_base = cur_base + 1
        if is_apex_step and role_norm == "player":
            unlocks_bp: dict[str, Any] | None = BREAKPOINT_SPECS[stat][APEX_STAT_VALUE]
        elif not is_apex_step and next_base in (4, 7, 10) and role_norm in ("player", "companion"):
            unlocks_bp = BREAKPOINT_SPECS[stat][next_base]
        else:
            unlocks_bp = None

        deltas = _compute_step_deltas(
            stat,
            base_map,
            eff_map,
            lvl,
            role_tier=role_norm,
            is_non_combat=is_non_combat,
            is_apex_step=is_apex_step,
        )
        preview[stat] = {
            "cost": cost,
            "eligible": eligible,
            "is_apex_step": is_apex_step,
            "blocked_reason": blocked_reason,
            "deltas": deltas,
            "unlocks_breakpoint": unlocks_bp,
        }
    return preview


def build_qualitative_actor_cue(
    stats: Mapping[str, Any],
    level: int,
    *,
    apex_stat: str | None = None,
    is_player: bool = True,
    role_label: str = "",
) -> str:
    """Build a zero-digit qualitative stature and aptitude phrase for LLM prompts/dossiers."""
    lvl = max(1, int(level or 1))
    band = "Mythic"
    for max_lvl, band_name in _STAT_LEVEL_BANDS:
        if lvl <= max_lvl:
            band = band_name
            break

    eff_map = _extract_stat_map(stats, prefer_key="effective")
    resolved_apex = apex_stat if is_player else None
    title_info = resolve_aptitude_build_title(eff_map, apex_stat=resolved_apex)
    title_label = title_info["label"]

    raw_role = "".join(ch for ch in str(role_label or "") if not ch.isdigit())
    clean_role = " ".join(raw_role.split())
    prefix = f"{clean_role} ({band} {title_label})" if clean_role else f"{band} {title_label}"

    if title_info["key"] == "generalist":
        return f"{prefix}, balanced across physical and mental fundamentals."

    ranked = sorted(CORE_ATTRIBUTES, key=lambda stat: (-eff_map[stat], CORE_ATTRIBUTES.index(stat)))
    primary = ranked[0]
    secondary = ranked[1]
    primary_phrase = (
        _QUALITATIVE_STRENGTH_PHRASES[primary][0]
        if title_info["is_apex"] or eff_map[primary] >= 7
        else _QUALITATIVE_STRENGTH_PHRASES[primary][1]
    )
    secondary_phrase = _QUALITATIVE_STRENGTH_PHRASES[secondary][1]
    return f"{prefix}, marked by {primary_phrase} and {secondary_phrase}."
