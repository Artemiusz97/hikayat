"""Option A enemy gear synthesis, anti-double-dip normalization, mundane filter, and WYSIWYG loot.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
(Transitive `db` import inside `mechanics/items/consumables/metadata.py` is accepted per spec §1.4.)
"""
from __future__ import annotations

import copy
import random
import re
from typing import Any, Mapping, Sequence

from content.scenario_data import is_magic_enabled_scenario
from mechanics.attributes import scale_virtual_loadout
from mechanics.combat.loadouts import is_mundane_combat_scenario
from mechanics.enemies.catalog import resolve_enemy_genre_family
from mechanics.enemies.stats import resolve_role_legacy_archetype
from mechanics.enemies.taxonomy import compute_size_locomotion_modifiers
from mechanics.items.consumables.generators import generate_random_consumable
from mechanics.items.consumables.metadata import parse_consumable_metadata
from mechanics.items.consumables.synthesizer import synthesize_consumable
from mechanics.items.synthesizer import synthesize_equipment, synthesize_weapon
from mechanics.items.synthesizer.matrices import NON_COMBAT_PROP_SPECS, WEAPON_TRAIT_SPECS
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

_MASS_RANK: dict[str, int] = {"light": 1, "medium": 2, "heavy": 3}

_MUNDANE_MODERN_FAMILIES: frozenset[str] = frozenset({"highschool", "slice_of_life"})
_MUNDANE_MODERN_ALLOWED_WEAPONS: frozenset[str] = frozenset({
    "bat",
    "baton",
    "improvised",
    "fist_weapon",
    *NON_COMBAT_PROP_SPECS.keys(),
})
_MUNDANE_HIGHSCHOOL_PREFERRED_WEAPONS: tuple[str, ...] = (
    "bat",
    "baton",
    "improvised",
    "tennis_racket",
    "lacrosse_stick",
    "umbrella",
    "wooden_ruler",
)
_MUNDANE_MODERN_ALLOWED_ARMORS: frozenset[str] = frozenset({"clothes", "leather"})

_BANNED_MUNDANE_WEAPON_SUBSTRINGS: tuple[str, ...] = (
    "pistol",
    "rifle",
    "shotgun",
    "revolver",
    "submachine",
    "machinegun",
    "musket",
    "railgun",
    "flamethrower",
    "explosive",
    "katana",
    "dagger",
    "sword",
    "greatsword",
    "blade",
    "axe",
    "cleaver",
    "spear",
    "polearm",
    "pollaxe",
    "bow",
    "crossbow",
    "rapier",
    "whip",
    "warhammer",
    "wand",
    "staff",
    "gun",
    "knife",
)

_SAFE_MUNDANE_CONSUMABLE_ARCHETYPES: tuple[str, ...] = (
    "burst_heal",
    "coagulant_salve",
    "caffeine_brew",
    "herbal_tea",
    "chilled_refresh",
    "warm_comfort",
    "sweet_comfort",
    "hearty_meal",
    "trail_ration",
)

_CONSUMABLE_ROLE_TO_FAMILY: dict[str, str] = {
    "potion": "healing",
    "remedy": "healing",
    "elixir": "buff",
    "throwable": "throwable",
    "food": "food",
    "drink": "drink",
}

_FALLBACK_ARCHETYPE_BY_FAMILY: dict[str, tuple[str, ...]] = {
    "healing": ("burst_heal", "coagulant_salve"),
    "buff": ("fury_elixir", "ironhide_elixir", "reflex_stim"),
    "throwable": ("incendiary_bomb", "smoke_bomb", "cryo_flask", "flashbang"),
    "food": ("hearty_meal", "trail_ration", "sweet_comfort"),
    "drink": ("caffeine_brew", "herbal_tea", "chilled_refresh"),
}

_TAG_LEAK_RE: re.Pattern[str] = re.compile(r"\[[A-Z_]+_JSON\]")
_WEAPON_SCALE_MIN: float = 0.85
_WEAPON_SCALE_MAX: float = 1.20
_ARMOR_SCALE_CAP: float = 1.25
_MAX_ENEMY_AP: float = 0.50


def _clean_display_name(raw: Any) -> str | None:
    text = _TAG_LEAK_RE.sub("", str(raw or "")).strip()
    return " ".join(text.split()) or None


def _resolve_gear_mode(chassis: Mapping[str, Any]) -> str:
    """Resolve `gear_mode` canonically from `combat_chassis.gear_mode` (Ruling 6)."""
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    phys = chassis.get("physiology") if isinstance(chassis.get("physiology"), Mapping) else {}
    raw = cc.get("gear_mode") or chassis.get("gear_mode") or phys.get("gear_mode") or "armed"
    mode = str(raw).strip().lower()
    return mode if mode in ("armed", "hybrid", "anatomical") else "armed"


def _roll_tier_axes(
    level: int,
    tier_rank: int,
    *,
    is_mundane: bool,
    magic_enabled: bool,
    rng: random.Random,
) -> tuple[str, str]:
    eff_tier = max(1, min(5, int(tier_rank or 2)))
    allow_magic = bool(magic_enabled) and not bool(is_mundane)
    if eff_tier == 1:
        return (rng.choice(("crude", "standard")), "none")
    if eff_tier == 2:
        q_tier = rng.choice(("standard", "fine"))
        e_tier = "minor" if (allow_magic and level >= 10 and rng.random() < 0.15) else "none"
        return (q_tier, e_tier)
    if eff_tier == 3:
        q_tier = rng.choice(("fine", "masterwork"))
        e_tier = "none" if not allow_magic else rng.choice(("minor", "major"))
        return (q_tier, e_tier)
    return ("masterwork", "none" if not allow_magic else rng.choice(("major", "mythic")))


def _filter_by_mass(candidates: Sequence[str], max_mass: str) -> list[str]:
    cap = _MASS_RANK.get(str(max_mass or "heavy").strip().lower(), 3)
    kept: list[str] = []
    for arch in candidates:
        spec = WEAPON_TRAIT_SPECS.get(arch) or NON_COMBAT_PROP_SPECS.get(arch)
        if not spec:
            continue
        if _MASS_RANK.get(str(spec.get("mass") or "medium").lower(), 2) <= cap:
            kept.append(arch)
    return kept


def _is_banned_mundane_name(name: str) -> bool:
    low = str(name or "").strip().lower()
    return any(term in low for term in _BANNED_MUNDANE_WEAPON_SUBSTRINGS)


def _select_weapon_archetype(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    *,
    is_mundane: bool,
    magic_enabled: bool,
    is_mundane_modern: bool,
    allow_lethal_modern: bool,
    rng: random.Random,
) -> str:
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    wc = cc.get("weapon_constraints") if isinstance(cc.get("weapon_constraints"), Mapping) else {}
    role_is_caster = magic_enabled and (
        bool(role.get("is_caster")) or bool(role.get("is_caster_when_magic_allowed"))
    )

    allowed_raw = list(wc.get("allowed_archetypes") or ())
    caster_raw = list(wc.get("caster_archetypes") or ())
    role_prefs = [str(w).strip().lower() for w in (role.get("preferred_weapon_families") or ())]
    allowed = [str(w).strip().lower() for w in allowed_raw]
    caster_allowed = [str(w).strip().lower() for w in caster_raw] if magic_enabled else []

    if is_mundane_modern and not allow_lethal_modern:
        base_pool = [a for a in allowed if a in _MUNDANE_MODERN_ALLOWED_WEAPONS]
        preferred = [a for a in base_pool if a in role_prefs]
        pool = preferred or base_pool or list(_MUNDANE_HIGHSCHOOL_PREFERRED_WEAPONS)
        pool = [a for a in pool if not _is_banned_mundane_name(a)]
        return str(rng.choice(pool or ["improvised"]))

    pool = []
    if role_is_caster and caster_allowed:
        pool = [a for a in caster_allowed if a in role_prefs] or list(caster_allowed)
    if not pool:
        species_pool = allowed + (caster_allowed if magic_enabled else [])
        if not magic_enabled:
            species_pool = [a for a in species_pool if a not in ("wand", "staff")]
        if allow_lethal_modern and is_mundane_modern:
            species_pool = species_pool or role_prefs or ["pistol", "dagger", "bat"]
        filtered_prefs = role_prefs if magic_enabled else [a for a in role_prefs if a not in ("wand", "staff")]
        pool = [a for a in species_pool if a in filtered_prefs] or species_pool or filtered_prefs or ["shortsword"]

    size_max_mass = str(compute_size_locomotion_modifiers(chassis).get("max_weapon_mass") or "heavy")
    sp_max_mass = str(wc.get("max_mass") or "heavy").strip().lower()
    eff_max_mass = size_max_mass if _MASS_RANK.get(size_max_mass, 3) < _MASS_RANK.get(sp_max_mass, 3) else sp_max_mass
    mass_filtered = _filter_by_mass(pool, eff_max_mass)
    final_pool = mass_filtered or pool
    if not magic_enabled:
        final_pool = [a for a in final_pool if a not in ("wand", "staff")] or ["improvised"]
    return str(rng.choice(final_pool))


def _select_armor_archetype(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    *,
    is_mundane_modern: bool,
    allow_lethal_modern: bool,
    rng: random.Random,
) -> str:
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    ac = cc.get("armor_constraints") if isinstance(cc.get("armor_constraints"), Mapping) else {}
    allowed = [str(a).strip().lower() for a in (ac.get("allowed_archetypes") or ())]
    role_prefs = [str(a).strip().lower() for a in (role.get("preferred_armor_classes") or ())]

    if is_mundane_modern and not allow_lethal_modern:
        safe = [a for a in allowed if a in _MUNDANE_MODERN_ALLOWED_ARMORS]
        preferred = [a for a in safe if a in role_prefs]
        return str(rng.choice(preferred or safe or ["clothes"]))

    pool = [a for a in allowed if a in role_prefs] or allowed or role_prefs or ["leather"]
    return str(rng.choice(pool))


def _normalize_weapon_bonuses(
    wp: dict[str, Any],
    target: Mapping[str, Any],
    *,
    raw_multiplier: float = 1.0,
    raw_ap: float = 0.0,
) -> None:
    target_eff = int(target.get("atk_bonus", 0) or 0) or int(target.get("matk_bonus", 0) or 0)
    target_ap = float(target.get("armor_penetration", 0.0) or 0.0)
    scale = max(_WEAPON_SCALE_MIN, min(_WEAPON_SCALE_MAX, float(raw_multiplier or 1.0)))
    scaled_eff = int(round(target_eff * scale)) if target_eff > 0 else 0
    if str(wp.get("damage_model") or "melee_mult").strip().lower() == "catalyst":
        wp["atk_bonus"] = 0
        wp["matk_bonus"] = scaled_eff
    else:
        wp["atk_bonus"] = scaled_eff
        wp["matk_bonus"] = 0
    wp["armor_penetration"] = round(min(_MAX_ENEMY_AP, max(target_ap, float(raw_ap or 0.0))), 4)
    wp["armor_pen"] = wp["armor_penetration"]


def _normalize_armor_dts(
    ap: dict[str, Any],
    target: Mapping[str, Any],
    *,
    raw_base_dt: int = 0,
    raw_base_magic_dt: int = 0,
) -> None:
    target_dt = max(0, int(target.get("base_dt", 0) or 0))
    target_mdt = max(0, int(target.get("base_magic_dt", 0) or 0))
    dt_cap = int(round(target_dt * _ARMOR_SCALE_CAP))
    mdt_cap = int(round(target_mdt * _ARMOR_SCALE_CAP))
    ap["base_dt"] = min(dt_cap, max(target_dt, int(raw_base_dt or 0)))
    ap["base_magic_dt"] = min(mdt_cap, max(target_mdt, int(raw_base_magic_dt or 0)))


def _sync_locked_attack_profiles(profiles: Any, locked_elem: str, pct: float) -> None:
    if not isinstance(profiles, dict):
        return
    for mode, prof in profiles.items():
        if not isinstance(prof, dict):
            continue
        mode_low = str(mode).strip().lower()
        prof_dm = str(prof.get("damage_model") or "").strip().lower()
        if mode_low == "blunt" and prof_dm == "melee_mult" and pct >= 1.0:
            prof["damage_type"] = "physical"
        elif pct >= 1.0:
            prof["damage_type"] = locked_elem
        elif str(prof.get("damage_type") or "").strip().lower() not in ("physical", "ballistic", "explosive", "energy"):
            prof["damage_type"] = locked_elem


def _enforce_locked_element(
    wp: dict[str, Any],
    weapon_item: dict[str, Any] | None,
    locked_elem: str,
) -> None:
    raw_pct = wp.get("elem_convert_pct") or (weapon_item or {}).get("elem_convert_pct")
    if wp.get("damage_model") == "catalyst" or (weapon_item and weapon_item.get("damage_model") == "catalyst"):
        pct = 1.0
    elif raw_pct is not None:
        try:
            pct = max(0.15, min(1.0, float(raw_pct)))
        except (TypeError, ValueError):
            pct = 0.30
    else:
        pct = 0.30

    wp["element"] = locked_elem
    wp["elem_convert_type"] = locked_elem
    wp["elem_convert_pct"] = pct
    wp["elemental_conversion"] = {"element": locked_elem, "pct": pct}
    base_phys = "physical"
    raw_dtypes = wp.get("damage_types")
    if isinstance(raw_dtypes, Mapping):
        for k in raw_dtypes:
            if k in ("physical", "ballistic", "explosive", "energy"):
                base_phys = str(k)
                break
    wp["damage_types"] = {locked_elem: 1.0} if pct >= 1.0 else {base_phys: round(1.0 - pct, 2), locked_elem: pct}
    wp["primary_type"] = locked_elem if pct >= 1.0 else next(iter(wp["damage_types"]), "physical")
    _sync_locked_attack_profiles(wp.get("attack_profiles"), locked_elem, pct)

    if isinstance(weapon_item, dict):
        weapon_item["element"] = locked_elem
        weapon_item["elem_convert_type"] = locked_elem
        weapon_item["elem_convert_pct"] = pct
        weapon_item["damage_types"] = dict(wp["damage_types"])
        _sync_locked_attack_profiles(weapon_item.get("attack_profiles"), locked_elem, pct)


def _project_real_weapon_profile(
    weapon_item: dict[str, Any],
    target: Mapping[str, Any],
    *,
    locked_elem: str | None = None,
) -> dict[str, Any]:
    raw_dtypes = weapon_item.get("damage_types")
    dtypes = dict(raw_dtypes) if isinstance(raw_dtypes, Mapping) else {"physical": 1.0}
    primary_type = next(iter(dtypes.keys()), "physical")

    wp: dict[str, Any] = {
        "name": _clean_display_name(weapon_item.get("name")) or "Weapon",
        "archetype": str(weapon_item.get("archetype") or "improvised"),
        "handedness": str(weapon_item.get("handedness") or "1H"),
        "attack_types": list(weapon_item.get("attack_types") or ("blunt",)),
        "attack_profiles": copy.deepcopy(dict(weapon_item.get("attack_profiles") or {})),
        "damage_types": dtypes,
        "damage_model": str(weapon_item.get("damage_model") or "melee_mult"),
        "primary_type": str(primary_type),
        "range_band": str(weapon_item.get("range_band") or "melee"),
        "crit_bonus": int(weapon_item.get("crit_bonus", 0) or 0),
        "tags": copy.deepcopy(weapon_item.get("tags") or {}),
        "on_hit_debuffs": list(weapon_item.get("on_hit_debuffs") or ()),
        "is_natural": False,
    }
    if weapon_item.get("projectile_type"):
        wp["projectile_type"] = weapon_item["projectile_type"]
    if weapon_item.get("projectile_damage") is not None:
        wp["projectile_damage"] = int(weapon_item["projectile_damage"])

    conv_type = weapon_item.get("elem_convert_type") or weapon_item.get("element")
    conv_pct = weapon_item.get("elem_convert_pct")
    if conv_type:
        canon_conv = resolve_canonical_element(str(conv_type))
        pct_val = float(conv_pct) if conv_pct is not None else 0.30
        wp["element"] = canon_conv
        wp["elem_convert_type"] = canon_conv
        wp["elem_convert_pct"] = pct_val
        wp["elemental_conversion"] = {"element": canon_conv, "pct": pct_val}

    if locked_elem:
        _enforce_locked_element(wp, weapon_item, locked_elem)

    raw_mult = float(weapon_item.get("multiplier", 1.0) or 1.0)
    if wp["damage_model"] in ("draw_hybrid", "projectile_flat") and abs(raw_mult - 1.0) < 1e-6:
        _q_tier_mult_map = {
            "crude": 0.85,
            "standard": 1.0,
            "fine": 1.15,
            "masterwork": 1.30,
            "relic": 1.30,
        }
        q_scale = _q_tier_mult_map.get(str(weapon_item.get("quality_tier") or "standard").strip().lower(), 1.0)
        raw_mult = q_scale
        if isinstance(wp.get("attack_profiles"), dict):
            for _prof in wp["attack_profiles"].values():
                if (
                    isinstance(_prof, dict)
                    and str(_prof.get("damage_model") or wp["damage_model"]).strip().lower() in ("draw_hybrid", "projectile_flat")
                    and abs(float(_prof.get("multiplier", 1.0) or 1.0) - 1.0) < 1e-6
                ):
                    _prof["multiplier"] = q_scale

    _normalize_weapon_bonuses(
        wp,
        target,
        raw_multiplier=raw_mult,
        raw_ap=float(weapon_item.get("armor_penetration", 0.0) or 0.0),
    )
    return wp


def _project_real_armor_profile(
    armor_item: Mapping[str, Any],
    shield_item: Mapping[str, Any] | None,
    target: Mapping[str, Any],
) -> dict[str, Any]:
    block_chance = int((shield_item or {}).get("block_chance", 0) or 0)
    ap: dict[str, Any] = {
        "name": _clean_display_name(armor_item.get("name")) or "Armor",
        "armor_type": str(armor_item.get("armor_type") or "light"),
        "armor_class": str(armor_item.get("armor_type") or "light").replace("_", " ").title(),
        "protection_types": list(armor_item.get("protection_types") or ("physical",)),
        "dt_model": "additive_v2",
        "type_dt": dict(armor_item.get("type_dt") or {}),
        "block_chance": block_chance,
        "eva_bonus": int(armor_item.get("base_eva", 0) or 0),
        "is_natural": False,
    }
    _normalize_armor_dts(
        ap,
        target,
        raw_base_dt=int(armor_item.get("base_dt", 0) or 0),
        raw_base_magic_dt=int(armor_item.get("base_magic_dt", 0) or 0),
    )
    return ap


def _build_natural_weapon_profile(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    target: Mapping[str, Any],
    *,
    magic_enabled: bool,
    locked_elem: str | None,
    rng: random.Random,
) -> dict[str, Any]:
    anat = chassis.get("anatomical_profile") if isinstance(chassis.get("anatomical_profile"), Mapping) else {}
    nat_weapons = anat.get("natural_weapons") or ()
    chosen = dict(rng.choice(list(nat_weapons))) if nat_weapons else {
        "name": "Natural Strike",
        "attack_types": ["blunt"],
        "damage_types": {"physical": 1.0},
        "range_band": "melee",
        "crit_bonus": 0,
        "armor_penetration": 0.0,
    }
    dtypes = dict(chosen.get("damage_types") or {"physical": 1.0})
    primary_type = str(next(iter(dtypes.keys()), "physical"))
    role_is_caster = magic_enabled and (
        bool(role.get("is_caster")) or bool(role.get("is_caster_when_magic_allowed"))
    )
    is_magic_nat = resolve_canonical_element(primary_type) in CANONICAL_ELEMENTS
    damage_model = "catalyst" if (role_is_caster and is_magic_nat) else "melee_mult"
    wp: dict[str, Any] = {
        "name": _clean_display_name(chosen.get("name")) or "Natural Strike",
        "archetype": "natural",
        "handedness": "1H",
        "attack_types": list(chosen.get("attack_types") or ("blunt",)),
        "attack_profiles": {},
        "damage_types": dtypes,
        "damage_model": damage_model,
        "primary_type": primary_type,
        "range_band": str(chosen.get("range_band") or "melee"),
        "crit_bonus": int(chosen.get("crit_bonus", 0) or 0),
        "tags": {"natural": True},
        "on_hit_debuffs": [chosen["on_hit_status"]] if chosen.get("on_hit_status") else [],
        "is_natural": True,
    }
    if locked_elem:
        _enforce_locked_element(wp, None, locked_elem)
    _normalize_weapon_bonuses(
        wp,
        target,
        raw_multiplier=1.0,
        raw_ap=float(chosen.get("armor_penetration", 0.0) or 0.0),
    )
    return wp


def _build_natural_armor_profile(
    chassis: Mapping[str, Any],
    target: Mapping[str, Any],
) -> dict[str, Any]:
    anat = chassis.get("anatomical_profile") if isinstance(chassis.get("anatomical_profile"), Mapping) else {}
    nat_armor = anat.get("natural_armor") if isinstance(anat.get("natural_armor"), Mapping) else {}
    armor_type = str(nat_armor.get("armor_type") or "unarmored")
    ap: dict[str, Any] = {
        "name": _clean_display_name(nat_armor.get("name")) or "Natural Hide",
        "armor_type": armor_type,
        "armor_class": armor_type.replace("_", " ").title(),
        "protection_types": list(nat_armor.get("protection_types") or ("physical",)),
        "dt_model": "additive_v2",
        "type_dt": dict(nat_armor.get("type_dt") or {}),
        "block_chance": int(nat_armor.get("block_chance", 0) or 0),
        "eva_bonus": int(nat_armor.get("eva_bonus", 0) or 0),
        "is_natural": True,
    }
    _normalize_armor_dts(
        ap,
        target,
        raw_base_dt=int(nat_armor.get("base_dt", 0) or 0),
        raw_base_magic_dt=int(nat_armor.get("base_magic_dt", 0) or 0),
    )
    return ap


def _is_blocked_consumable(cand: Mapping[str, Any]) -> bool:
    meta = parse_consumable_metadata(cand) or {}
    arch_id = str(cand.get("archetype_id") or meta.get("archetype_id") or "").strip().lower()
    if arch_id == "alcohol_spirit":
        return True
    if cand.get("requires_nsfw") or meta.get("requires_nsfw"):
        return True
    if cand.get("is_alcohol") or meta.get("is_alcohol"):
        return True
    return False


def _roll_consumables(
    chassis: Mapping[str, Any],
    level: int,
    tier_rank: int,
    *,
    scenario: str,
    genre_family: str,
    is_mundane_modern: bool,
    allow_lethal_modern: bool,
    rng: random.Random,
) -> list[dict[str, Any]]:
    eff_tier = max(1, min(5, int(tier_rank or 2)))
    if eff_tier <= 1:
        return []
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    policy = cc.get("consumable_policy") if isinstance(cc.get("consumable_policy"), Mapping) else {}
    min_tier = int(policy.get("min_tier", 2) or 2)
    families = [str(f).strip().lower() for f in (policy.get("families") or ()) if str(f).strip()]
    if not families or eff_tier < min_tier:
        return []

    if eff_tier == 2:
        chance = max(0.0, min(1.0, float(policy.get("chance_t2", 0.25))))
        count = 1 if rng.random() < chance else 0
    elif eff_tier == 3:
        count = 1
    else:
        count = rng.choice((1, 2))
    if count <= 0:
        return []

    is_child = genre_family == "highschool"
    restrict_safe = is_mundane_modern and not allow_lethal_modern
    item_tier = 1 if level >= 10 else (2 if level >= 5 else 3)
    out: list[dict[str, Any]] = []
    for _ in range(count):
        picked: dict[str, Any] | None = None
        for _attempt in range(8):
            cand = generate_random_consumable(
                scenario=scenario,
                party_level=level,
                context="combat",
                is_nsfw=False,
                is_child=is_child,
                rng=rng,
            )
            if _is_blocked_consumable(cand):
                continue
            arch_id = str(cand.get("archetype_id") or "")
            if restrict_safe:
                if arch_id in _SAFE_MUNDANE_CONSUMABLE_ARCHETYPES:
                    picked = cand
                    break
                continue
            fam = _CONSUMABLE_ROLE_TO_FAMILY.get(str(cand.get("consumable_role") or "").lower())
            if fam and fam in families:
                picked = cand
                break
        if picked is None:
            if restrict_safe:
                fallback_arch = str(rng.choice(_SAFE_MUNDANE_CONSUMABLE_ARCHETYPES))
            else:
                fam_choice = str(rng.choice(families))
                fallback_pool = _FALLBACK_ARCHETYPE_BY_FAMILY.get(fam_choice, ("burst_heal",))
                fallback_arch = str(rng.choice(fallback_pool))
            picked = synthesize_consumable(
                fallback_arch,
                tier=item_tier,
                genre=scenario,
                is_nsfw=False,
                is_child=is_child,
                rng=rng,
            )
        out.append(picked)
    return out


def build_visible_gear_summary(
    equipped_items: Mapping[str, Any] | None,
    weapon_profile: Mapping[str, Any] | None,
    armor_profile: Mapping[str, Any] | None,
) -> dict[str, str | None]:
    """Return clean display names for `weapon`, `offhand`, and `armor` (zero tags/stats)."""
    eq = equipped_items if isinstance(equipped_items, Mapping) else {}
    wp = weapon_profile if isinstance(weapon_profile, Mapping) else {}
    ap = armor_profile if isinstance(armor_profile, Mapping) else {}

    def _slot_name(slot_keys: tuple[str, ...], fallback: Any = None) -> str | None:
        for key in slot_keys:
            val = eq.get(key)
            if isinstance(val, Mapping):
                cleaned = _clean_display_name(val.get("name"))
                if cleaned:
                    return cleaned
            elif isinstance(val, str):
                cleaned = _clean_display_name(val)
                if cleaned:
                    return cleaned
        return _clean_display_name(fallback)

    return {
        "weapon": _slot_name(("weapon", "main_weapon"), wp.get("name")),
        "offhand": _slot_name(("offhand", "off_hand"), None),
        "armor": _slot_name(("armor",), ap.get("name")),
    }


def build_carried_consumable_cues(carried_consumables: Sequence[Mapping[str, Any]] | None) -> list[str]:
    """Return qualitative enemy consumable badges without raw item JSON, names, or integers."""
    cues: list[str] = []
    for item in carried_consumables or ():
        if not isinstance(item, Mapping) or item.get("_consumed"):
            continue
        role = str(item.get("consumable_role") or item.get("item_type") or "").strip().lower()
        sub = str(item.get("sub_role") or "").strip().lower()
        if role in ("throwable",):
            cues.append("Carrying Flask")
        elif role in ("remedy",):
            cues.append("Carrying Remedy")
        elif role in ("potion",) or "recovery" in sub or "heal" in sub:
            cues.append("Carrying Tonic")
        elif role in ("elixir",):
            cues.append("Carrying Stim")
        elif role in ("coating", "covert"):
            cues.append("Carrying Vial")
        elif role in ("food",):
            cues.append("Carrying Ration")
        elif role in ("drink",):
            cues.append("Carrying Drink")
        else:
            cues.append("Carrying Supply")
    return cues


def extract_enemy_loot_candidates(dead_enemy: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Extract WYSIWYG equipment, unconsumed consumables, and salvage drops from a defeated foe."""
    equipment: list[dict[str, Any]] = []
    raw_eq = dead_enemy.get("equipped_items")
    eq_iter = raw_eq.values() if isinstance(raw_eq, Mapping) else (raw_eq if isinstance(raw_eq, Sequence) and not isinstance(raw_eq, (str, bytes)) else ())
    for item in eq_iter:
        if not isinstance(item, Mapping):
            continue
        if item.get("_consumed") or item.get("_dropped") or item.get("is_natural"):
            continue
        if str(item.get("item_type") or "").strip().lower() == "natural":
            continue
        if not str(item.get("name") or "").strip():
            continue
        equipment.append(copy.deepcopy(dict(item)))

    consumables: list[dict[str, Any]] = []
    for item in dead_enemy.get("carried_consumables") or ():
        if not isinstance(item, Mapping) or item.get("_consumed"):
            continue
        if not str(item.get("name") or "").strip():
            continue
        consumables.append(copy.deepcopy(dict(item)))

    salvage: list[dict[str, Any]] = []
    salv_genre = resolve_enemy_genre_family(str(dead_enemy.get("scenario") or dead_enemy.get("genre_family") or "fantasy"))
    for item in dead_enemy.get("salvage_drops") or ():
        if not isinstance(item, Mapping) or item.get("_consumed"):
            continue
        item_name = str(item.get("name") or "").strip()
        if not item_name:
            continue
        item_copy = copy.deepcopy(dict(item))
        if (
            str(item_copy.get("item_type") or "").strip().lower() == "consumable"
            and not str(item_copy.get("effect") or "").strip()
            and not str(item_copy.get("description") or "").strip()
        ):
            val_tier = int(item_copy.get("value_tier") or 1)
            cons_tier = max(1, min(3, 4 - val_tier))
            synth = synthesize_consumable(
                "trail_ration",
                tier=cons_tier,
                genre=salv_genre,
                name_override=item_name,
                allow_secondary_roll=False,
            )
            item_copy["effect"] = synth.get("effect") or ""
            item_copy["description"] = synth.get("description") or ""
            item_copy.setdefault("slot_cost", 1)
        salvage.append(item_copy)

    return {"equipment": equipment, "consumables": consumables, "salvage": salvage}


def synthesize_enemy_loadout(
    chassis: Mapping[str, Any],
    role: Mapping[str, Any],
    level: int,
    tier_rank: int,
    *,
    scenario: str = "fantasy",
    locked_element: str | None = None,
    allow_lethal_modern: bool = False,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Synthesize Option A combat-slot gear, anti-double-dip profiles, consumables, and salvage."""
    picker = rng if rng is not None else random.Random()
    lvl = max(1, int(level or 1))
    eff_tier = max(1, min(5, int(tier_rank or 2)))
    genre_family = resolve_enemy_genre_family(scenario)
    is_mundane = is_mundane_combat_scenario(scenario) or is_mundane_combat_scenario(genre_family)
    is_mundane_modern = genre_family in _MUNDANE_MODERN_FAMILIES
    cc_root = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    species_allow_magic = cc_root.get("allow_magic", chassis.get("allow_magic"))
    magic_enabled = (
        is_magic_enabled_scenario(scenario)
        and not is_mundane
        and (species_allow_magic is not False)
    )
    canon_locked = resolve_canonical_element(locked_element) if (locked_element and not is_mundane) else None

    legacy_arch = resolve_role_legacy_archetype(role, is_mundane=is_mundane)
    target = scale_virtual_loadout(legacy_arch, lvl, tier_rank=eff_tier)
    gear_mode = _resolve_gear_mode(chassis)
    q_tier, e_tier = _roll_tier_axes(lvl, eff_tier, is_mundane=is_mundane, magic_enabled=magic_enabled, rng=picker)

    equipped_items: dict[str, dict[str, Any]] = {}
    carried_consumables: list[dict[str, Any]] = []
    salvage_drops: list[dict[str, Any]] = [
        copy.deepcopy(dict(d)) for d in (chassis.get("salvage_drops") or ()) if isinstance(d, Mapping)
    ]

    if gear_mode == "anatomical":
        weapon_profile = _build_natural_weapon_profile(
            chassis,
            role,
            target,
            magic_enabled=magic_enabled,
            locked_elem=canon_locked,
            rng=picker,
        )
        armor_profile = _build_natural_armor_profile(chassis, target)
    else:
        weapon_arch = _select_weapon_archetype(
            chassis,
            role,
            is_mundane=is_mundane,
            magic_enabled=magic_enabled,
            is_mundane_modern=is_mundane_modern,
            allow_lethal_modern=allow_lethal_modern,
            rng=picker,
        )
        if canon_locked:
            weapon_item = synthesize_weapon(
                weapon_arch,
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier=e_tier,
                enchantment_theme=canon_locked,
                element_override=canon_locked,
                slot="Main Weapon",
                rng=picker,
            )
        else:
            weapon_item = synthesize_equipment(
                "Main Weapon",
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier=e_tier,
                level=lvl,
                archetype=weapon_arch,
                rng=picker,
            ) or synthesize_weapon(
                "improvised",
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier="none",
                slot="Main Weapon",
                rng=picker,
            )
        if is_mundane_modern and not allow_lethal_modern and _is_banned_mundane_name(str(weapon_item.get("name") or "")):
            weapon_item = synthesize_weapon(
                "improvised",
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier="none",
                custom_name="Wooden Practice Bat",
                custom_name_locked=True,
                slot="Main Weapon",
                rng=picker,
            )
        equipped_items["weapon"] = weapon_item
        weapon_profile = _project_real_weapon_profile(weapon_item, target, locked_elem=canon_locked)

        shield_item: dict[str, Any] | None = None
        cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
        ac = cc.get("armor_constraints") if isinstance(cc.get("armor_constraints"), Mapping) else {}
        can_shield = (
            gear_mode == "armed"
            and bool(ac.get("allow_shield"))
            and bool(role.get("allow_shield"))
            and str(weapon_item.get("handedness") or "1H") != "2H"
            and not (is_mundane_modern and not allow_lethal_modern)
        )
        if can_shield:
            shield_item = synthesize_equipment(
                "Shield",
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier=e_tier,
                level=lvl,
                enchantment_theme=canon_locked,
                rng=picker,
            )
            if shield_item:
                equipped_items["offhand"] = shield_item

        if gear_mode == "hybrid":
            armor_profile = _build_natural_armor_profile(chassis, target)
        else:
            armor_arch = _select_armor_archetype(
                chassis,
                role,
                is_mundane_modern=is_mundane_modern,
                allow_lethal_modern=allow_lethal_modern,
                rng=picker,
            )
            armor_item = synthesize_equipment(
                "Armor",
                scenario=scenario,
                quality_tier=q_tier,
                enchantment_tier=e_tier,
                level=lvl,
                archetype=armor_arch,
                enchantment_theme=canon_locked,
                rng=picker,
            )
            if armor_item is None:
                from mechanics.items.equipment.metadata import build_equipment_effect_str

                armor_meta_fb: dict[str, Any] = {
                    "schema_version": 2,
                    "name": "Padded Jacket",
                    "item_type": "Armor",
                    "slot": "Armor",
                    "armor_type": "light",
                    "protection_types": ["physical"],
                    "dt_model": "additive_v2",
                    "base_dt": 2,
                    "base_magic_dt": 0,
                    "type_dt": {},
                    "quality_tier": q_tier,
                    "enchantment_tier": "none",
                }
                armor_item = {
                    **armor_meta_fb,
                    "slot_cost": 1,
                    "effect": build_equipment_effect_str(armor_meta_fb),
                }
            equipped_items["armor"] = armor_item
            armor_profile = _project_real_armor_profile(armor_item, shield_item, target)

        carried_consumables = _roll_consumables(
            chassis,
            lvl,
            eff_tier,
            scenario=scenario,
            genre_family=genre_family,
            is_mundane_modern=is_mundane_modern,
            allow_lethal_modern=allow_lethal_modern,
            rng=picker,
        )

    visible_gear = build_visible_gear_summary(equipped_items, weapon_profile, armor_profile)
    return {
        "equipped_items": equipped_items,
        "weapon_profile": weapon_profile,
        "armor_profile": armor_profile,
        "carried_consumables": carried_consumables,
        "salvage_drops": salvage_drops,
        "visible_gear": visible_gear,
    }


__all__ = [
    "build_carried_consumable_cues",
    "build_visible_gear_summary",
    "extract_enemy_loot_candidates",
    "synthesize_enemy_loadout",
]
