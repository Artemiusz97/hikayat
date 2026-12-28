"""Unified Schema v2 consumable synthesizer, context-aware loot roller, and compatibility helpers.

Pure Layer-2 module (zero imports from ``db/``, ``services/``, ``api/``, or ``fastapi``).
"""
from __future__ import annotations

import copy
import random
import re
from typing import Any, Mapping, Sequence

from mechanics.system.elements import (
    CANONICAL_ELEMENTS,
    GROUPED_WARD_CLUSTERS,
    resolve_canonical_element,
)

from .catalog import (
    CONSUMABLE_ARCHETYPES,
    GENRE_SKIN_TABLES,
    MAGIC_BLOCKED_COATING_ELEMENTS,
    SECONDARY_TRAIT_POOL,
    TECH_COATING_ELEMENTS,
    _ELEMENT_DISPLAY_NAMES,
    _WARD_DISPLAY_NAMES,
)
from .metadata import (
    POTION_SCALING,
    normalize_consumable_scenario,
    parse_consumable_metadata,
    serialize_consumable_metadata,
)

_TACTICAL_RECOVERY_ARCHETYPES: tuple[str, ...] = (
    "burst_heal",
    "burst_mana",
    "rejuvenation_draught",
    "targeted_antidote",
    "coagulant_salve",
    "panacea_elixir",
    "fury_elixir",
    "arcane_surge_elixir",
    "ironhide_elixir",
    "reflex_stim",
    "precision_tonic",
    "aegis_barrier_phial",
    "regeneration_salve",
    "elemental_ward_tonic",
    "lucidity_stabilizer",
    "shadow_veil_draught",
    "weapon_coating",
    "incendiary_bomb",
    "cryo_flask",
    "arc_emp_grenade",
    "caustic_acid_flask",
    "consecrated_salt_bomb",
    "concussion_charge",
    "smoke_bomb",
    "flashbang",
)

_NON_COMBAT_EXPLORE_UTILITY_ARCHETYPES: tuple[str, ...] = (
    "burst_heal",
    "burst_mana",
    "targeted_antidote",
    "coagulant_salve",
    "panacea_elixir",
    "lucidity_stabilizer",
    "shadow_veil_draught",
)

_FOOD_DROP_ARCHETYPES: tuple[str, ...] = (
    "hearty_meal",
    "spiced_dish",
    "sweet_comfort",
    "fresh_delicate",
    "trail_ration",
)

_DRINK_DROP_ARCHETYPES: tuple[str, ...] = (
    "caffeine_brew",
    "herbal_tea",
    "chilled_refresh",
    "warm_comfort",
)

_COVERT_COMBAT_DROP_ARCHETYPES: tuple[str, ...] = (
    "blade_venom",
    "covert_toxin",
    "sleeping_draught",
    "truth_serum",
)

_AD_HOC_DIGITAL_KWS: tuple[str, ...] = ("photo", "selfie", "video", "snapshot", "recording", "clip")

_AD_HOC_COVERT_AND_NARRATIVE_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("blade venom", "weapon venom", "venom oil", "poison oil"), "blade_venom"),
    (("covert toxin", "nightshade drops", "belladonna drops", "lethal drops", "poison vial"), "covert_toxin"),
    (("sleeping draught", "sedative", "tranquil", "chloroform", "drowsy vial"), "sleeping_draught"),
    (("truth serum", "candor draught", "veritas"), "truth_serum"),
    (("aphrodisiac", "love potion"), "aphrodisiac_elixir"),
    (("pheromone",), "pheromone_perfume"),
    (("massage oil",), "warming_massage_oil"),
)

_AD_HOC_THROWABLE_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("smoke bomb", "smoke canister", "screening smoke"), "smoke_bomb"),
    (("flashbang", "flash grenade", "strobe"), "flashbang"),
    (("incendiary", "firebomb", "molotov", "dragonfire flask", "thermite"), "incendiary_bomb"),
    (("cryo", "frost bomb", "liquid nitrogen"), "cryo_flask"),
    (("emp", "arc grenade", "shock grenade"), "arc_emp_grenade"),
    (("acid flask", "caustic", "vitriol", "corrosive"), "caustic_acid_flask"),
    (("salt bomb", "consecrated salt"), "consecrated_salt_bomb"),
    (("concussion", "frag", "shockwave"), "concussion_charge"),
)

_AD_HOC_COATING_ELEMENT_KWS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("fire", "flame", "pyro", "thermo"), "fire"),
    (("frost", "ice", "cryo"), "ice"),
    (("shock", "electric", "lightning", "arc", "volt"), "electric"),
    (("venom", "poison", "acid", "bio", "corrosive", "toxic"), "bio"),
    (("holy", "sacred", "radiant", "blessed"), "holy"),
    (("dark", "shadow", "umbral", "void"), "dark"),
    (("psychic", "psionic", "mind", "neural"), "psychic"),
    (("water", "tidal", "aqua"), "water"),
    (("earth", "stone", "terra"), "earth"),
    (("wind", "gale", "zephyr"), "wind"),
    (("aether", "arcane", "runic"), "arcane"),
)


def _format_buff_summary(buffs: Mapping[str, Any]) -> list[str]:
    parts: list[str] = []
    for k, v in buffs.items():
        if k == "atk_pct":
            parts.append(f"+{int(round(float(v) * 100))}% ATK")
        elif k == "matk_mult":
            parts.append(f"+{int(round(float(v) * 100))}% MATK")
        elif k == "dr":
            parts.append(f"+{int(round(float(v) * 100))}% DR")
        elif k == "dt":
            parts.append(f"+{int(v)} DT")
        elif k == "eva":
            parts.append(f"+{int(v)}% EVA")
        elif k == "max_hp_bonus_pct":
            parts.append(f"+{int(round(float(v) * 100))}% Max HP")
        elif k == "hp_regen":
            parts.append(f"+{int(v)} HP/r")
        elif k == "mp_regen":
            parts.append(f"+{int(v)} MP/r")
        elif k == "init_mod":
            parts.append(f"{int(v):+d} INIT")
        elif k == "acc_flat":
            parts.append(f"{int(v):+d} ACC")
        elif k == "macc_flat":
            parts.append(f"{int(v):+d} MACC")
        elif k == "crit_flat":
            parts.append(f"+{int(v)}% Crit")
        elif k == "vibe_bonus":
            parts.append(f"+{int(v)} Vibe")
        elif k == "stealth_noise_delta":
            parts.append(f"{int(v)} Noise")
        elif k == "stealth_conceal_bonus":
            parts.append(f"+{int(v)} Conceal")
        elif k == "interrogation_dc_mod":
            parts.append(f"{int(v)} Interrogation DC")
        elif k == "flirty_dc_mod":
            parts.append(f"{int(v)} Flirty DC")
        elif k == "tactile_excitement_mult":
            parts.append(f"+{int(round(float(v) * 100))}% Tactile")
        else:
            try:
                num = int(v)
                parts.append(f"{num:+d} {k.upper()}")
            except (TypeError, ValueError):
                parts.append(f"{k}: {v}")
    return parts


def _resolve_coating_element(
    raw_element: str | None,
    *,
    magic_enabled: bool,
    rng_obj: Any,
) -> str:
    if raw_element is not None:
        cleaned = str(raw_element).strip().lower()
        resolved = resolve_canonical_element(cleaned)
        if not resolved or resolved not in CANONICAL_ELEMENTS:
            raise ValueError(f"Unsupported weapon coating element: {raw_element!r}")
        if not magic_enabled and resolved in MAGIC_BLOCKED_COATING_ELEMENTS:
            raise ValueError(f"Magical element {resolved!r} is disabled for weapon coatings in this scenario.")
        if not magic_enabled and resolved not in TECH_COATING_ELEMENTS:
            raise ValueError(f"Element {resolved!r} is not in tech coating subset {TECH_COATING_ELEMENTS}.")
        return resolved

    pool = CANONICAL_ELEMENTS if magic_enabled else TECH_COATING_ELEMENTS
    return str(rng_obj.choice(pool))


def _apply_secondary_trait(
    trait_spec: Mapping[str, Any],
    *,
    buffs: dict[str, Any],
    mp_restore: int,
    ward_cluster: str | None,
    ward_pct: float,
    thermal_effect: str | None,
    morale_boost: bool,
    social_affinity_bonus: int,
    effect_tags: list[str],
    rng_obj: Any,
) -> tuple[int, str | None, float, str | None, bool, int]:
    for b_key, b_val in (trait_spec.get("buffs") or {}).items():
        if b_key in buffs and isinstance(buffs[b_key], (int, float)) and isinstance(b_val, (int, float)):
            buffs[b_key] = round(buffs[b_key] + b_val, 4) if isinstance(b_val, float) else buffs[b_key] + b_val
        else:
            buffs[b_key] = b_val

    if trait_spec.get("instant_mp"):
        mp_restore += int(trait_spec["instant_mp"])

    if trait_spec.get("ward_pct"):
        if not ward_cluster:
            ward_cluster = str(rng_obj.choice(tuple(GROUPED_WARD_CLUSTERS.keys())))
        ward_pct = round(ward_pct + float(trait_spec["ward_pct"]), 4)

    if trait_spec.get("thermal_effect") and not thermal_effect:
        thermal_effect = str(trait_spec["thermal_effect"])

    if trait_spec.get("morale_boost"):
        morale_boost = True

    if trait_spec.get("social_affinity_bonus"):
        social_affinity_bonus += int(trait_spec["social_affinity_bonus"])

    if trait_spec.get("cure_random_dot") and "cure_dot_trace" not in effect_tags:
        effect_tags.append("cure_dot_trace")

    return mp_restore, ward_cluster, ward_pct, thermal_effect, morale_boost, social_affinity_bonus


def _skin_archetype_name(
    archetype_id: str,
    *,
    scen: str,
    tier: int,
    element: str | None,
    ward_cluster: str | None,
    taste_tags: Sequence[str],
    rng_obj: Any,
) -> str:
    table = GENRE_SKIN_TABLES.get(scen) or GENRE_SKIN_TABLES["fantasy"]
    arch_names = table.get("archetypes") or {}
    base_template = str(arch_names.get(archetype_id) or archetype_id.replace("_", " ").title())

    # Allow taste-aware variation for generic food/drink calls
    if archetype_id in ("hearty_meal", "spiced_dish", "sweet_comfort", "fresh_delicate") and taste_tags:
        food_skins = table.get("food_taste_skins") or {}
        for tg in taste_tags:
            if tg in food_skins and tier == 3:
                base_template = str(food_skins[tg])
                break
    elif archetype_id in ("caffeine_brew", "herbal_tea", "chilled_refresh", "warm_comfort", "alcohol_spirit") and taste_tags:
        drink_skins = table.get("drink_taste_skins") or {}
        for tg in taste_tags:
            if tg in drink_skins and tier == 3:
                base_template = str(drink_skins[tg])
                break

    if "{element}" in base_template:
        elem_label = _ELEMENT_DISPLAY_NAMES.get(str(element or "fire"), str(element or "Elemental").title())
        base_template = base_template.replace("{element}", elem_label)
    if "{ward}" in base_template:
        ward_label = _WARD_DISPLAY_NAMES.get(str(ward_cluster or "astral_ward"), "Elemental Ward")
        base_template = base_template.replace("{ward}", ward_label)

    if tier in (1, 2):
        prefixes = (table.get("tier_prefixes") or {}).get(tier) or []
        if prefixes:
            prefix = str(rng_obj.choice(prefixes))
            if not base_template.lower().startswith(prefix.lower()):
                return f"{prefix} {base_template}"
    return base_template


def _build_effect_desc(
    *,
    hp_restore: int,
    mp_restore: int,
    temp_hp: int,
    buffs: Mapping[str, Any],
    ward_cluster: str | None,
    ward_pct: float,
    status_res: Mapping[str, int],
    cure_status: Sequence[str],
    damage: int,
    damage_type: str | None,
    inflict_status: Sequence[str],
    weapon_coating: Mapping[str, Any] | None,
    duration_type: str | None,
    duration_value: int,
    thermal_effect: str | None,
    study_fatigue_shield: bool,
    morale_boost: bool,
    secondary_label: str | None,
) -> str:
    parts: list[str] = []
    if hp_restore > 0:
        parts.append(f"Restores {hp_restore} HP")
    if mp_restore > 0:
        parts.append(f"Restores {mp_restore} MP")
    if temp_hp > 0:
        parts.append(f"Grants {temp_hp} Barrier Shield")
    if weapon_coating:
        elem_lbl = str(weapon_coating.get("element") or "").title()
        rds = int(weapon_coating.get("rounds") or 3)
        proc = float(weapon_coating.get("proc_chance") or 0.0)
        if proc > 0:
            parts.append(f"{elem_lbl} Coating ({rds}r, {int(round(proc * 100))}% proc)")
        else:
            parts.append(f"{elem_lbl} Coating ({rds}r)")
    if buffs:
        b_list = _format_buff_summary(buffs)
        dur_suffix = ""
        if duration_type == "minutes" and duration_value > 0:
            dur_suffix = f" ({duration_value}m)"
        elif duration_type == "turns" and duration_value > 0:
            dur_suffix = f" ({duration_value}t)"
        parts.append(f"Buffs{dur_suffix}: {', '.join(b_list)}")
    if ward_cluster and ward_pct > 0:
        w_lbl = _WARD_DISPLAY_NAMES.get(ward_cluster, ward_cluster)
        parts.append(f"+{int(round(ward_pct * 100))}% {w_lbl}")
    if status_res:
        max_res = max(int(v) for v in status_res.values())
        parts.append(f"+{max_res}% Status Resist")
    if cure_status:
        c_str = "all hostile ailments" if "all" in cure_status else ", ".join(cure_status)
        parts.append(f"Cleanses {c_str}")
    if damage > 0:
        dt_lbl = f" {damage_type}" if damage_type else ""
        parts.append(f"Deals {damage}{dt_lbl} damage")
    if inflict_status:
        parts.append(f"Inflicts {', '.join(inflict_status)}")
    if thermal_effect:
        parts.append(f"Thermal: {thermal_effect.title()}")
    if study_fatigue_shield:
        parts.append("Shields Study Fatigue")
    if morale_boost:
        parts.append("Boosts Morale")
    if secondary_label:
        parts.append(f"Trait: {secondary_label}")
    return " • ".join(parts) if parts else "Consumable effect."


def synthesize_consumable(
    archetype_id: str,
    *,
    tier: int = 3,
    genre: str = "fantasy",
    element: str | None = None,
    ward_cluster: str | None = None,
    taste_tags: list[str] | None = None,
    secondary_trait: str | None = None,
    allow_secondary_roll: bool = True,
    is_nsfw: bool = False,
    is_child: bool = False,
    rng: random.Random | None = None,
    name_override: str | None = None,
    extra_meta: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Synthesize a Schema v2 consumable item from a canonical archetype and 7-genre skin."""
    spec = CONSUMABLE_ARCHETYPES.get(archetype_id)
    if spec is None:
        raise ValueError(f"Unknown consumable archetype: {archetype_id!r}")

    if spec.get("requires_nsfw") and (not is_nsfw or is_child):
        raise ValueError(f"NSFW consumable {archetype_id!r} requires is_nsfw=True and is_child=False.")
    if spec.get("is_alcohol") and is_child:
        raise ValueError(f"Alcoholic consumable {archetype_id!r} is strictly blocked when is_child=True.")
    if spec.get("requires_adult") and is_child:
        raise ValueError(f"Adult/covert consumable {archetype_id!r} is strictly blocked when is_child=True.")

    from content.scenario_data import is_magic_enabled_scenario
    from mechanics.economy.merchant.pricing_factions import calculate_balanced_price

    rng_obj: Any = rng if rng is not None else random
    clean_tier = max(1, min(3, int(tier or 3)))
    scen = normalize_consumable_scenario(genre)
    magic_probe: Any = {"post_apocalyptic": "nuclear_post_apocalypse", "high_school": "high_school_drama"}.get(
        str(genre or "").strip().lower(),
        genre,
    )
    magic_enabled = is_magic_enabled_scenario(magic_probe)
    role = str(spec["consumable_role"])
    item_type = str(spec["item_type"])

    resolved_elem: str | None = spec.get("element")
    damage_type: str | None = spec.get("damage_type") or resolved_elem
    weapon_coating: dict[str, Any] | None = None

    if archetype_id == "weapon_coating":
        resolved_elem = _resolve_coating_element(element, magic_enabled=magic_enabled, rng_obj=rng_obj)
        damage_type = resolved_elem
        rounds = int(spec["coating_rounds"][clean_tier])
        proc_chance = float(spec["coating_proc_chance"][clean_tier])
        weapon_coating = {
            "element": resolved_elem,
            "rounds": rounds,
            "convert_pct": float(spec.get("coating_convert_pct", 1.0)),
            "proc_chance": proc_chance,
        }
    elif archetype_id == "blade_venom":
        resolved_elem = "bio"
        damage_type = "bio"
        rounds = int(spec["coating_rounds"][clean_tier])
        proc_chance = float(spec["coating_proc_chance"][clean_tier])
        weapon_coating = {
            "element": "bio",
            "rounds": rounds,
            "convert_pct": float(spec.get("coating_convert_pct", 1.0)),
            "proc_chance": proc_chance,
            "inflict_status": "Poisoned",
        }
    elif archetype_id == "consecrated_salt_bomb":
        if element is not None:
            resolved_elem = resolve_canonical_element(str(element).strip().lower()) or "holy"
            damage_type = resolved_elem
        elif not magic_enabled and scen in ("cyberpunk", "post_apocalyptic"):
            resolved_elem = "electric"
            damage_type = "electric"
    elif element is not None:
        resolved_elem = resolve_canonical_element(str(element).strip().lower()) or resolved_elem
        if damage_type is None:
            damage_type = resolved_elem

    resolved_ward: str | None = spec.get("ward_cluster")
    if archetype_id == "elemental_ward_tonic":
        if ward_cluster is not None:
            cand_ward = str(ward_cluster).strip().lower()
            if cand_ward not in GROUPED_WARD_CLUSTERS:
                raise ValueError(f"Unknown ward_cluster: {ward_cluster!r}")
            resolved_ward = cand_ward
        else:
            resolved_ward = str(rng_obj.choice(tuple(GROUPED_WARD_CLUSTERS.keys())))

    hp_restore = int((spec.get("hp_restore") or {}).get(clean_tier, 0))
    mp_restore = int((spec.get("mp_restore") or {}).get(clean_tier, 0))
    temp_hp = int((spec.get("temp_hp") or {}).get(clean_tier, 0))
    damage = int((spec.get("damage") or {}).get(clean_tier, 0))
    ward_pct = float((spec.get("ward_pct") or {}).get(clean_tier, 0.0))
    duration_type: str | None = spec.get("duration_type")
    duration_value = int((spec.get("duration_value") or {}).get(clean_tier, 0))

    raw_tier_buffs = (spec.get("buffs") or {}).get(clean_tier) or {}
    buffs: dict[str, Any] = copy.deepcopy(dict(raw_tier_buffs))
    status_res: dict[str, int] = dict((spec.get("status_res") or {}).get(clean_tier) or {})
    cure_status: list[str] = list(spec.get("cure_status") or ())

    by_tier_inflict = spec.get("inflict_status_by_tier")
    if isinstance(by_tier_inflict, Mapping):
        inflict_status = list(by_tier_inflict.get(clean_tier) or ())
    else:
        inflict_status = list(spec.get("inflict_status") or ())

    thermal_effect: str | None = spec.get("thermal_effect")
    morale_boost = bool(spec.get("morale_boost", False))
    study_fatigue_shield = bool(spec.get("study_fatigue_shield", False))
    social_affinity_bonus = int(spec.get("social_affinity_bonus", 0))

    resolved_tastes = [str(t).strip().lower() for t in (taste_tags or spec.get("default_taste") or ()) if str(t).strip()]
    if archetype_id == "caffeine_brew" and any(t in ("chilled", "iced") for t in resolved_tastes) and not thermal_effect:
        thermal_effect = "cooling"
    if archetype_id == "herbal_tea" and any(t in ("chilled", "iced") for t in resolved_tastes):
        thermal_effect = "cooling"

    purpose_tags: list[str] = list(spec.get("purpose_tags") or ())
    effect_tags: list[str] = list(spec.get("effect_tags") or ())

    # Secondary trait roll (Spec §3.8: T3 0%, T2 35%, T1 100%)
    trait_pool = SECONDARY_TRAIT_POOL.get(role)
    chosen_trait_spec: dict[str, Any] | None = None
    if secondary_trait is not None:
        matched = next((t for t in (trait_pool or ()) if t["id"] == secondary_trait), None)
        if matched is None:
            raise ValueError(f"Secondary trait {secondary_trait!r} is incompatible with role {role!r}.")
        chosen_trait_spec = copy.deepcopy(matched)
    elif allow_secondary_roll and trait_pool:
        if clean_tier == 1 or (clean_tier == 2 and rng_obj.random() < 0.35):
            chosen_trait_spec = copy.deepcopy(rng_obj.choice(trait_pool))

    chosen_trait_id: str | None = None
    chosen_trait_label: str | None = None
    if chosen_trait_spec is not None:
        chosen_trait_id = str(chosen_trait_spec["id"])
        chosen_trait_label = str(chosen_trait_spec["label"])
        mp_restore, resolved_ward, ward_pct, thermal_effect, morale_boost, social_affinity_bonus = (
            _apply_secondary_trait(
                chosen_trait_spec,
                buffs=buffs,
                mp_restore=mp_restore,
                ward_cluster=resolved_ward,
                ward_pct=ward_pct,
                thermal_effect=thermal_effect,
                morale_boost=morale_boost,
                social_affinity_bonus=social_affinity_bonus,
                effect_tags=effect_tags,
                rng_obj=rng_obj,
            )
        )

    name = name_override.strip() if name_override and name_override.strip() else _skin_archetype_name(
        archetype_id,
        scen=scen,
        tier=clean_tier,
        element=resolved_elem,
        ward_cluster=resolved_ward,
        taste_tags=resolved_tastes,
        rng_obj=rng_obj,
    )

    effect_desc = _build_effect_desc(
        hp_restore=hp_restore,
        mp_restore=mp_restore,
        temp_hp=temp_hp,
        buffs=buffs,
        ward_cluster=resolved_ward,
        ward_pct=ward_pct,
        status_res=status_res,
        cure_status=cure_status,
        damage=damage,
        damage_type=damage_type,
        inflict_status=inflict_status,
        weapon_coating=weapon_coating,
        duration_type=duration_type,
        duration_value=duration_value,
        thermal_effect=thermal_effect,
        study_fatigue_shield=study_fatigue_shield,
        morale_boost=morale_boost,
        secondary_label=chosen_trait_label,
    )

    meta: dict[str, Any] = {
        "schema_version": 2,
        "archetype_id": archetype_id,
        "item_type": item_type,
        "consumable_role": role,
        "sub_role": spec.get("sub_role"),
        "tier": clean_tier,
        "combat_usable": bool(spec.get("combat_usable", True)),
        "buff_slot": spec.get("buff_slot"),
        "duration_type": duration_type,
        "duration_value": duration_value,
        "hp_restore": hp_restore,
        "mp_restore": mp_restore,
        "temp_hp": temp_hp,
        "buffs": buffs,
        "ward_cluster": resolved_ward,
        "ward_pct": ward_pct,
        "status_res": status_res,
        "cure_status": cure_status,
        "inflict_status": inflict_status,
        "damage": damage,
        "damage_type": damage_type,
        "element": resolved_elem,
        "delivery": spec.get("delivery", "ingest"),
        "tactical_kind": spec.get("tactical_kind"),
        "weapon_coating": weapon_coating,
        "narrative_effect": spec.get("narrative_effect"),
        "thermal_effect": thermal_effect,
        "morale_boost": morale_boost,
        "study_fatigue_shield": study_fatigue_shield,
        "is_alcohol": bool(spec.get("is_alcohol", False)),
        "requires_nsfw": bool(spec.get("requires_nsfw", False)),
        "secondary_trait": chosen_trait_id,
        "taste_tags": resolved_tastes,
        "purpose_tags": purpose_tags,
        "effect_tags": effect_tags,
        "social_affinity_bonus": social_affinity_bonus,
        "effect_desc": effect_desc,
    }

    if "ooc_minutes" in spec:
        meta["ooc_minutes"] = int(spec["ooc_minutes"][clean_tier])
    if "vanish_eva_bonus" in spec:
        meta["vanish_eva_bonus"] = int(spec["vanish_eva_bonus"][clean_tier])
    if "temp_hp_pct" in spec:
        meta["temp_hp_pct"] = float(spec["temp_hp_pct"][clean_tier])
    if "excitement_boost" in spec:
        meta["excitement_boost"] = int(spec["excitement_boost"][clean_tier])
    if "alcohol_stages" in spec:
        meta["alcohol_stages"] = copy.deepcopy(spec["alcohol_stages"])
    if "restore_scale" in spec:
        meta["restore_scale"] = float(spec["restore_scale"])
    if extra_meta:
        meta.update(dict(extra_meta))

    price = int(calculate_balanced_price(item_type, name, clean_tier, genre, metadata=meta))
    qty = rng_obj.randint(1, 4) if role in ("food", "drink") else rng_obj.randint(1, 3)

    tags_payload: dict[str, Any] = {
        "consumable_type": role,
        "delivery": meta["delivery"],
        "purpose": purpose_tags,
        "effects": effect_tags,
        "taste": resolved_tastes,
    }
    if role in ("food", "drink"):
        tags_payload["social_flags"] = ["giftable", "shareable"]
    if damage_type:
        tags_payload["damage_types"] = [damage_type]

    return {
        "name": name,
        "item_type": item_type,
        "schema_version": 2,
        "archetype_id": archetype_id,
        "consumable_role": role,
        "combat_usable": meta["combat_usable"],
        "buff_slot": meta["buff_slot"],
        "secondary_trait": chosen_trait_id,
        "element": resolved_elem,
        "tier": clean_tier,
        "price": max(1, price),
        "quantity": qty,
        "purpose_tags": purpose_tags,
        "taste_tags": resolved_tastes,
        "effect_tags": effect_tags,
        "hp_restore": hp_restore,
        "mp_restore": mp_restore,
        "buffs": buffs,
        "cure_status": cure_status,
        "inflict_status": inflict_status,
        "damage": damage,
        "tags": tags_payload,
        "effect": serialize_consumable_metadata(meta),
        "description": f"{effect_desc}.",
    }


def generate_random_consumable(
    scenario: str = "fantasy",
    party_level: int = 1,
    *,
    context: str = "explore",
    is_nsfw: bool = False,
    is_child: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a context-aware Schema v2 consumable drop (never drops NSFW items)."""
    from content.scenario_data import is_non_combat_scenario

    rng_obj: Any = rng if rng is not None else random
    tier = 1 if party_level >= 10 else (2 if party_level >= 5 else 3)
    non_combat = is_non_combat_scenario(scenario)
    ctx = str(context or "explore").strip().lower()

    food_pool = list(_FOOD_DROP_ARCHETYPES)
    drink_pool = list(_DRINK_DROP_ARCHETYPES)
    if tier in (1, 2):
        food_pool.append("gourmet_feast")
        drink_pool.append("ceremonial_elixir")
    if not is_child:
        drink_pool.append("alcohol_spirit")

    if ctx == "combat" and not non_combat:
        roll = rng_obj.random()
        if roll < 0.75:
            pool = _TACTICAL_RECOVERY_ARCHETYPES
        elif roll < 0.90:
            pool = tuple(food_pool + drink_pool)
        else:
            pool = ("blade_venom",) if is_child else _COVERT_COMBAT_DROP_ARCHETYPES
        chosen_id = str(rng_obj.choice(pool))
    else:
        roll = rng_obj.random()
        if roll < 0.45:
            chosen_id = str(rng_obj.choice(food_pool + drink_pool))
        elif non_combat:
            chosen_id = str(rng_obj.choice(_NON_COMBAT_EXPLORE_UTILITY_ARCHETYPES))
        else:
            chosen_id = str(rng_obj.choice(_TACTICAL_RECOVERY_ARCHETYPES))

    return synthesize_consumable(
        chosen_id,
        tier=tier,
        genre=scenario,
        is_nsfw=bool(is_nsfw),
        is_child=bool(is_child),
        rng=rng_obj,
    )


def generate_potion_name(
    genre: str,
    tier: int,
    effect_tags: list[str],
    purpose_tags: list[str],
) -> str:
    """Compatibility wrapper generating a genre-skinned potion/throwable name."""
    scen = normalize_consumable_scenario(genre)
    clean_tier = max(1, min(3, int(tier or 3)))
    arch_id = _infer_potion_archetype(effect_tags or (), purpose_tags or ())
    return _skin_archetype_name(
        arch_id,
        scen=scen,
        tier=clean_tier,
        element="fire" if "weapon_coating" in (effect_tags or ()) else None,
        ward_cluster="astral_ward",
        taste_tags=(),
        rng_obj=random,
    )


def generate_food_name(
    genre: str,
    tier: int,
    taste_tags: list[str],
    effect_tags: list[str],
) -> str:
    """Compatibility wrapper generating a genre-skinned food name."""
    scen = normalize_consumable_scenario(genre)
    clean_tier = max(1, min(3, int(tier or 3)))
    arch_id = _infer_food_archetype(taste_tags or (), effect_tags or (), clean_tier)
    return _skin_archetype_name(
        arch_id,
        scen=scen,
        tier=clean_tier,
        element=None,
        ward_cluster=None,
        taste_tags=taste_tags or (),
        rng_obj=random,
    )


def generate_drink_name(
    genre: str,
    tier: int,
    taste_tags: list[str],
    effect_tags: list[str],
) -> str:
    """Compatibility wrapper generating a genre-skinned drink name."""
    scen = normalize_consumable_scenario(genre)
    clean_tier = max(1, min(3, int(tier or 3)))
    arch_id = _infer_drink_archetype(taste_tags or (), effect_tags or (), clean_tier)
    return _skin_archetype_name(
        arch_id,
        scen=scen,
        tier=clean_tier,
        element=None,
        ward_cluster=None,
        taste_tags=taste_tags or (),
        rng_obj=random,
    )


def _infer_potion_archetype(effect_tags: Sequence[str], purpose_tags: Sequence[str] = ()) -> str:
    tags = {str(t).strip().lower() for t in effect_tags if str(t).strip()}
    ptags = {str(t).strip().lower() for t in purpose_tags if str(t).strip()}
    if "explosive_fire" in tags:
        return "incendiary_bomb"
    if "corrosive_acid" in tags:
        return "caustic_acid_flask"
    if "smoke_bomb" in tags:
        return "smoke_bomb"
    if "flashbang" in tags:
        return "flashbang"
    if "weapon_coating" in tags:
        return "weapon_coating"
    if "toxic_cloud" in tags:
        return "caustic_acid_flask" if "throwable" in ptags else "covert_toxin"
    if "cleanse_all" in tags:
        return "panacea_elixir"
    if "cure_poison" in tags:
        return "targeted_antidote"
    if "cure_bleed" in tags or "cure_burn" in tags:
        return "coagulant_salve"
    if "healing" in tags and ("mana_restore" in tags or "mana_restoration" in tags or "mana_recovery" in tags):
        return "rejuvenation_draught"
    if "healing" in tags:
        return "burst_heal"
    if "mana_restore" in tags or "mana_restoration" in tags or "mana_recovery" in tags:
        return "burst_mana"
    if "attack_buff" in tags:
        return "fury_elixir"
    if "defense_buff" in tags or "resistance_buff" in tags:
        return "ironhide_elixir"
    if "evasion_buff" in tags:
        return "reflex_stim"
    if "charisma_buff" in tags:
        return "lucidity_stabilizer"
    return "burst_heal"


def _infer_food_archetype(taste_tags: Sequence[str], effect_tags: Sequence[str], tier: int) -> str:
    t_low = {str(t).strip().lower() for t in taste_tags if str(t).strip()}
    e_low = {str(e).strip().lower() for e in effect_tags if str(e).strip()}
    if ("luxury" in t_low or "gourmet" in t_low) and tier in (1, 2):
        return "gourmet_feast"
    if "spicy" in t_low or "attack_buff" in e_low:
        return "spiced_dish"
    if "sweet" in t_low or "bakery" in t_low or "morale_boost" in e_low or "charisma_buff" in e_low:
        return "sweet_comfort"
    if "seafood" in t_low or "vegetarian" in t_low or "crispy" in t_low or "evasion_buff" in e_low:
        return "fresh_delicate"
    if "ration" in t_low:
        return "trail_ration"
    return "hearty_meal"


def _infer_drink_archetype(taste_tags: Sequence[str], effect_tags: Sequence[str], tier: int) -> str:
    t_low = {str(t).strip().lower() for t in taste_tags if str(t).strip()}
    e_low = {str(e).strip().lower() for e in effect_tags if str(e).strip()}
    if "alcohol" in t_low:
        return "alcohol_spirit"
    if "ceremonial" in t_low and tier in (1, 2):
        return "ceremonial_elixir"
    if "caffeine" in t_low or "coffee" in t_low:
        return "caffeine_brew"
    if "tea" in t_low or "herbal" in t_low:
        return "herbal_tea"
    if "warm" in t_low or "dairy" in t_low:
        return "warm_comfort"
    if "chilled" in t_low or "soda" in t_low or "fizzy" in t_low or "juice" in t_low or "citrus" in t_low or "smoothie" in t_low:
        return "chilled_refresh"
    if "evasion_buff" in e_low:
        return "chilled_refresh"
    return "caffeine_brew"


def generate_procedural_potion(
    tier: int = 3,
    effect_tags: list[str] | None = None,
    genre: str = "fantasy",
) -> dict[str, Any]:
    """Compatibility wrapper generating a Schema v2 tactical potion/elixir/remedy/throwable."""
    clean_tier = max(1, min(3, int(tier or 3)))
    if effect_tags is None:
        arch_id = random.choice([
            "burst_heal",
            "burst_mana",
            "rejuvenation_draught",
            "targeted_antidote",
            "panacea_elixir",
            "fury_elixir",
            "ironhide_elixir",
            "reflex_stim",
            "incendiary_bomb",
            "caustic_acid_flask",
        ])
        return synthesize_consumable(arch_id, tier=clean_tier, genre=genre)

    normalized_tags = ["mana_restore" if t in ("mana_restoration", "mana_recovery") else t for t in effect_tags]
    arch_id = _infer_potion_archetype(normalized_tags)
    extra_buffs: dict[str, Any] = {}
    if "attack_buff" in normalized_tags and arch_id != "fury_elixir":
        extra_buffs["atk_pct"] = POTION_SCALING["attack_buff"][clean_tier]
    if "defense_buff" in normalized_tags and arch_id != "ironhide_elixir":
        extra_buffs["dt"] = POTION_SCALING["defense_buff"][clean_tier]
    if "evasion_buff" in normalized_tags and arch_id != "reflex_stim":
        extra_buffs["eva"] = POTION_SCALING["evasion_buff"][clean_tier]

    item = synthesize_consumable(arch_id, tier=clean_tier, genre=genre)
    if extra_buffs:
        item["buffs"].update(extra_buffs)
        meta = parse_consumable_metadata(item) or {}
        meta_buffs = dict(meta.get("buffs") or {})
        meta_buffs.update(extra_buffs)
        meta["buffs"] = meta_buffs
        if not meta.get("duration_type"):
            meta["duration_type"] = "turns"
        if not meta.get("duration_value"):
            meta["duration_value"] = 3
        if not meta.get("buff_slot"):
            meta["buff_slot"] = "elixir"
            item["buff_slot"] = "elixir"
        extra_desc = ", ".join(_format_buff_summary(extra_buffs))
        if extra_desc:
            base_desc = str(meta.get("effect_desc") or "").strip()
            meta["effect_desc"] = f"{base_desc} • Grants {extra_desc}" if base_desc else f"Grants {extra_desc}"
            item["description"] = f"{meta['effect_desc']}."
        item["effect"] = serialize_consumable_metadata(meta)
    return item


def generate_procedural_food(
    tier: int = 3,
    taste_tags: list[str] | None = None,
    effect_tags: list[str] | None = None,
    genre: str = "fantasy",
) -> dict[str, Any]:
    """Compatibility wrapper generating a Schema v2 food item."""
    clean_tier = max(1, min(3, int(tier or 3)))
    eff = list(effect_tags or ())
    if taste_tags is None:
        pool = list(_FOOD_DROP_ARCHETYPES)
        if clean_tier in (1, 2):
            pool.append("gourmet_feast")
        arch_id = random.choice(pool)
    else:
        arch_id = _infer_food_archetype(taste_tags, eff, clean_tier)
    return synthesize_consumable(arch_id, tier=clean_tier, genre=genre, taste_tags=taste_tags)


def generate_procedural_drink(
    tier: int = 3,
    taste_tags: list[str] | None = None,
    effect_tags: list[str] | None = None,
    genre: str = "fantasy",
) -> dict[str, Any]:
    """Compatibility wrapper generating a Schema v2 drink item."""
    clean_tier = max(1, min(3, int(tier or 3)))
    eff = list(effect_tags or ())
    if taste_tags is None:
        pool = list(_DRINK_DROP_ARCHETYPES)
        if clean_tier in (1, 2):
            pool.append("ceremonial_elixir")
        arch_id = random.choice(pool)
    else:
        arch_id = _infer_drink_archetype(taste_tags, eff, clean_tier)
    return synthesize_consumable(arch_id, tier=clean_tier, genre=genre, taste_tags=taste_tags)


def _infer_ad_hoc_tier(name_low: str) -> int:
    if any(w in name_low for w in ("legendary", "mythic", "ancient", "celestial", "demonic", "divine", "relic", "godly", "prismatic", "supreme")):
        return 1
    if any(w in name_low for w in ("masterwork", "enchanted", "superior", "fine", "reinforced", "sharp", "glowing", "runic", "blessed", "refined", "sturdy", "expert", "high-grade", "potent", "greater")):
        return 2
    return 3


def _enrich_ad_hoc_consumable_result(item: dict[str, Any], raw_name: str, tier: int) -> dict[str, Any]:
    return {
        "name": raw_name,
        "item_type": item["item_type"],
        "effect": item["effect"],
        "slot": None,
        "slot_cost": 1,
        "tier": tier,
        "archetype_id": item["archetype_id"],
        "consumable_role": item["consumable_role"],
        "combat_usable": bool(item.get("combat_usable", True)),
        "schema_version": 2,
    }


def classify_and_enrich_ad_hoc_item(
    item_name: str,
    scenario_key: str = "fantasy",
    *,
    is_nsfw: bool = False,
    is_child: bool = False,
) -> dict[str, Any]:
    """Classify an ad-hoc item name and enrich it with Schema v2 consumable or equipment metadata."""
    raw_name = (item_name or "Item").strip()
    name_low = raw_name.lower()
    tier = _infer_ad_hoc_tier(name_low)

    from mechanics.phone import scenario_has_smartphone

    if scenario_has_smartphone(scenario_key) and any(k in name_low for k in _AD_HOC_DIGITAL_KWS):
        return {
            "name": raw_name,
            "item_type": "Digital Media",
            "effect": f'[DIGITAL_JSON]{{"media_type": "photo", "caption": "{raw_name}"}}',
            "slot": None,
            "slot_cost": 0,
            "tier": tier,
        }

    # 1. Covert & narrative vials first (before generic potion keywords)
    for kws, arch_id in _AD_HOC_COVERT_AND_NARRATIVE_MAP:
        if any(k in name_low for k in kws):
            arch_spec = CONSUMABLE_ARCHETYPES[arch_id]
            if arch_spec.get("requires_nsfw") and (not is_nsfw or is_child):
                return {
                    "name": raw_name,
                    "item_type": "Item",
                    "effect": f"Scented novelty bottle: {raw_name}",
                    "slot": None,
                    "slot_cost": 1,
                    "tier": tier,
                }
            if arch_spec.get("requires_adult") and is_child:
                return {
                    "name": raw_name,
                    "item_type": "Item",
                    "effect": f"Sealed bottle: {raw_name}",
                    "slot": None,
                    "slot_cost": 1,
                    "tier": tier,
                }
            synth = synthesize_consumable(
                arch_id,
                tier=tier,
                genre=scenario_key,
                is_nsfw=is_nsfw,
                is_child=is_child,
                name_override=raw_name,
            )
            return _enrich_ad_hoc_consumable_result(synth, raw_name, tier)

    # 2. Tactical throwables
    for kws, arch_id in _AD_HOC_THROWABLE_MAP:
        if any(k in name_low for k in kws):
            synth = synthesize_consumable(arch_id, tier=tier, genre=scenario_key, name_override=raw_name)
            return _enrich_ad_hoc_consumable_result(synth, raw_name, tier)

    # 3. Weapon coatings
    if any(k in name_low for k in ("weapon coating", "blade coating", "coating", "oil of ", "blade oil", "flame oil", "frost oil", "shock oil", "holy oil")):
        coat_elem: str | None = None
        for kws, cand_elem in _AD_HOC_COATING_ELEMENT_KWS:
            if any(k in name_low for k in kws):
                coat_elem = cand_elem
                break
        try:
            synth = synthesize_consumable(
                "weapon_coating",
                tier=tier,
                genre=scenario_key,
                element=coat_elem,
                name_override=raw_name,
            )
        except ValueError:
            synth = synthesize_consumable(
                "weapon_coating",
                tier=tier,
                genre=scenario_key,
                element="fire",
                name_override=raw_name,
            )
        return _enrich_ad_hoc_consumable_result(synth, raw_name, tier)

    # 4. Drinks & Beverages (specific drink phrases and word-bounded drink keywords before generic 'brew'/'tonic' potion keywords)
    explicit_potion_kws = (
        "potion", "elixir", "draught", "tincture", "vial of", "serum",
        "flask of", "salve", "remedy", "inhaler", "stim", "stimpak", "injector", "ampoule",
        "smelling salts", "rad-away", "rad-x", "chems", "phial", "antidote", "panacea", "medkit",
    )
    drink_phrases = (
        "cold brew", "herbal brew", "tonic water", "gin and tonic", "vodka tonic",
        "rum and coke", "iced coffee", "iced tea", "green tea", "black tea",
        "milk tea", "bubble tea", "hot cocoa", "hot chocolate", "apple cider",
        "matcha latte", "sparkling water", "mineral water",
    )
    drink_kws = (
        "tea", "coffee", "latte", "boba", "cider", "ale", "wine", "beer", "mead", "juice",
        "soda", "ramune", "smoothie", "espresso", "water", "beverage", "cocktail", "cordial",
        "fizz", "hydrator", "absinthe", "bourbon", "whiskey", "vodka", "moonshine", "seltzer",
        "stout", "gin", "rum", "liqueur", "lager", "matcha", "cocoa", "highball",
    )
    has_explicit_potion_kw = any(k in name_low for k in explicit_potion_kws)
    has_drink_phrase = any(p in name_low for p in drink_phrases)
    has_drink_kw = any(re.search(rf"\b{re.escape(k)}\b", name_low) for k in drink_kws)
    if (has_drink_phrase or has_drink_kw) and not has_explicit_potion_kw:
        if any(re.search(rf"\b{re.escape(w)}\b", name_low) for w in ("wine", "ale", "beer", "mead", "cocktail", "scotch", "absinthe", "bourbon", "whiskey", "vodka", "moonshine", "stout", "gin", "rum", "liqueur", "lager", "highball")):
            arch_id = "chilled_refresh" if is_child else "alcohol_spirit"
            taste = ["chilled", "refreshing"] if is_child else ["alcohol"]
        elif any(w in name_low for w in ("coffee", "espresso", "caff", "cold brew")):
            arch_id = "caffeine_brew"
            taste = ["coffee", "caffeine"]
        elif any(w in name_low for w in ("tea", "matcha", "oolong", "jasmine", "herbal")):
            arch_id = "herbal_tea"
            taste = ["tea", "herbal"]
        elif any(w in name_low for w in ("cocoa", "warm", "hot", "milk")):
            arch_id = "warm_comfort"
            taste = ["warm", "sweet"]
        else:
            arch_id = "chilled_refresh"
            taste = ["fizzy"] if any(w in name_low for w in ("soda", "fizz", "ramune", "seltzer")) else ["citrus" if any(w in name_low for w in ("juice", "citrus", "orange", "lemon")) else "refreshing"]
        synth = synthesize_consumable(arch_id, tier=tier, genre=scenario_key, taste_tags=taste, is_child=is_child, name_override=raw_name)
        return _enrich_ad_hoc_consumable_result(synth, raw_name, tier)

    # 5. Potions, remedies, elixirs, wards
    potion_kws = explicit_potion_kws + ("brew", "tonic")
    if any(k in name_low for k in potion_kws):
        arch_id = "burst_heal"
        if any(w in name_low for w in ("panacea", "cleanse", "purify", "rad-away")):
            arch_id = "panacea_elixir"
        elif any(w in name_low for w in ("antidote", "antitoxin", "cure poison")):
            arch_id = "targeted_antidote"
        elif any(w in name_low for w in ("coagulant", "bandage", "hemostatic")):
            arch_id = "coagulant_salve"
        elif any(w in name_low for w in ("rejuvenation", "dual stim")):
            arch_id = "rejuvenation_draught"
        elif any(w in name_low for w in ("mana", "spirit", "ether", "mind", "intellect", "stabilizer", "bio-cell")):
            arch_id = "burst_mana"
        elif any(w in name_low for w in ("lucidity", "sanity", "cognitohazard")):
            arch_id = "lucidity_stabilizer"
        elif any(w in name_low for w in ("shadow", "stealth", "scent-mask")):
            arch_id = "shadow_veil_draught"
        elif any(w in name_low for w in ("ward", "rad-x")):
            arch_id = "elemental_ward_tonic"
        elif any(w in name_low for w in ("barrier", "aegis")):
            arch_id = "aegis_barrier_phial"
        elif any(w in name_low for w in ("regen", "trollblood")):
            arch_id = "regeneration_salve"
        elif any(w in name_low for w in ("precision", "hawkeye", "accuracy")):
            arch_id = "precision_tonic"
        elif any(w in name_low for w in ("arcane", "surge", "matk")):
            arch_id = "arcane_surge_elixir"
        elif any(w in name_low for w in ("strength", "might", "power", "attack", "fury", "berserk")):
            arch_id = "fury_elixir"
        elif any(w in name_low for w in ("iron", "stone", "defense", "shield", "armor", "hume", "plating")):
            arch_id = "ironhide_elixir"
        elif any(w in name_low for w in ("speed", "swift", "agility", "evasion", "haste", "reflex")):
            arch_id = "reflex_stim"
        synth = synthesize_consumable(arch_id, tier=tier, genre=scenario_key, name_override=raw_name)
        return _enrich_ad_hoc_consumable_result(synth, raw_name, tier)

    # 6. Solid Foods
    food_kws = (
        "bento", "lunch", "snack", "bread", "apple", "sandwich", "soup", "curry", "pie",
        "cake", "cookie", "chocolate", "ramen", "burger", "rice", "onigiri", "pastry",
        "candy", "biscuit", "meat", "roast", "fruit", "dumpling", "steak", "tart",
        "melon pan", "roll", "skewer", "jerky", "hardtack", "loaf", "sausage", "porridge",
        "ration", "feast",
    )
    if any(k in name_low for k in food_kws):
        if any(w in name_low for w in ("feast", "wagyu", "banquet", "omakase", "kaiseki")) and tier in (1, 2):
            arch_id = "gourmet_feast"
            taste = ["savory", "luxury"]
        elif any(w in name_low for w in ("spicy", "curry", "pepper", "chili", "kimchi")):
            arch_id = "spiced_dish"
            taste = ["spicy", "savory"]
        elif any(w in name_low for w in ("sweet", "cake", "cookie", "chocolate", "pie", "candy", "tart", "melon pan")):
            arch_id = "sweet_comfort"
            taste = ["sweet", "bakery"]
        elif any(w in name_low for w in ("ration", "hardtack", "jerky")):
            arch_id = "trail_ration"
            taste = ["savory", "comfort"]
        elif any(w in name_low for w in ("salad", "fish", "salmon", "trout", "sashimi", "onigiri", "avocado")):
            arch_id = "fresh_delicate"
            taste = ["seafood" if any(w in name_low for w in ("fish", "salmon", "trout", "sashimi")) else "vegetarian"]
        else:
            arch_id = "hearty_meal"
            taste = ["savory", "comfort"]
        synth = synthesize_consumable(arch_id, tier=tier, genre=scenario_key, taste_tags=taste, name_override=raw_name)
        return _enrich_ad_hoc_consumable_result(synth, raw_name, tier)

    # 7. Key Items
    key_kws = ("key", "keycard", "pass", "note", "letter", "envelope", "scroll", "tome", "diary", "journal", "map", "token", "student id", "permit", "cipher", "blueprint", "document", "badge", "certificate", "sample", "reagent", "calculator", "evidence", "ledger", "manifest", "report")
    if any(k in name_low for k in key_kws) and not any(w in name_low for w in ("ring", "necklace", "amulet")):
        return {
            "name": raw_name,
            "item_type": "Key Item",
            "effect": f"Important narrative item: {raw_name}",
            "slot": None,
            "slot_cost": 0,
            "tier": tier,
        }

    # 8. Equipment (Weapons, Armors, Shields, Accessories)
    from mechanics.items.equipment import build_equipment_effect_str, parse_equipment_metadata

    weapon_kws = ("sword", "blade", "dagger", "knife", "axe", "mace", "bow", "crossbow", "staff", "wand", "spear", "halberd", "rapier", "hammer", "pistol", "revolver", "rifle", "shotgun", "katana", "shinai", "bokken", "baton", "club", "lance", "scythe", "greatsword", "bat", "baseball bat", "fountain pen", "pepper spray", "taser", "racket", "paddle")
    shield_kws = ("shield", "buckler", "aegis", "targe", "pavise")
    accessory_kws = ("ring", "amulet", "necklace", "charm", "earring", "bracelet", "pendant", "badge", "ribbon", "watch", "glasses", "pin", "scarf", "hairpin", "locket", "band", "brooch", "talisman")
    top_kws = ("armor", "tunic", "jacket", "coat", "robe", "shirt", "blazer", "uniform", "vest", "cloak", "hoodie", "cardigan", "hauberk", "cuirass", "mail")
    bottom_kws = ("pants", "trousers", "skirt", "jeans", "shorts", "slacks", "leggings", "greaves")
    gloves_kws = ("gloves", "gauntlets", "mitts", "bracers")
    shoes_kws = ("boots", "shoes", "sneakers", "loafers", "sandals", "oxford", "oxfords", "heels", "slippers")

    slot: str | None = None
    item_type: str | None = None
    if any(k in name_low for k in weapon_kws):
        item_type = "Weapon"
        slot = "Weapon"
    elif any(k in name_low for k in shield_kws):
        item_type = "Shield"
        slot = "Shield"
    elif any(k in name_low for k in accessory_kws):
        item_type = "Accessory"
        slot = "Accessory"
    elif any(k in name_low for k in top_kws):
        item_type = "Armor"
        slot = "Top"
    elif any(k in name_low for k in bottom_kws):
        item_type = "Armor"
        slot = "Bottom"
    elif any(k in name_low for k in gloves_kws):
        item_type = "Armor"
        slot = "Gloves"
    elif any(k in name_low for k in shoes_kws):
        item_type = "Armor"
        slot = "Shoes"

    if item_type and slot:
        dummy_item = {"name": raw_name, "item_type": item_type, "slot": slot}
        meta = parse_equipment_metadata(dummy_item)
        meta["tier"] = tier
        meta["tier_name"] = {1: "Legendary", 2: "Enchanted", 3: "Standard"}.get(tier, "Standard")
        meta["slot"] = slot
        meta["item_type"] = item_type
        if tier == 2:
            for s_key in meta.get("stat_modifiers", {}):
                meta["stat_modifiers"][s_key] = int(meta["stat_modifiers"][s_key] * 1.5) + 3
        elif tier == 1:
            for s_key in meta.get("stat_modifiers", {}):
                meta["stat_modifiers"][s_key] = int(meta["stat_modifiers"][s_key] * 2.2) + 8

        from content.scenario_data import is_non_combat_scenario
        from mechanics.items.tags import make_narrative_metadata

        if is_non_combat_scenario(scenario_key):
            meta = make_narrative_metadata(meta)

        effect_str = build_equipment_effect_str(meta)
        enriched_item: dict[str, Any] = {
            "name": raw_name,
            "item_type": item_type,
            "effect": effect_str,
            "slot": slot,
            "slot_cost": 1,
            "tier": tier,
            "metadata": meta,
            "is_narrative": meta.get("is_narrative", False),
        }
        try:
            from mechanics.items.anomalous_gear import apply_anomalous_incursions_gear_rules, is_anomalous_scenario

            if is_anomalous_scenario(scenario_key):
                enriched_item = apply_anomalous_incursions_gear_rules(
                    enriched_item,
                    scenario=scenario_key,
                    slot=slot,
                    tier=tier,
                    force_anomalous=True if "[anomalous]" in raw_name.lower() else None,
                )
        except Exception:
            pass
        return enriched_item

    return {
        "name": raw_name,
        "item_type": "Item",
        "effect": f"Gained during adventure: {raw_name}",
        "slot": None,
        "slot_cost": 1,
        "tier": tier,
    }


__all__ = [
    "synthesize_consumable",
    "generate_random_consumable",
    "generate_potion_name",
    "generate_food_name",
    "generate_drink_name",
    "generate_procedural_potion",
    "generate_procedural_food",
    "generate_procedural_drink",
    "classify_and_enrich_ad_hoc_item",
]
