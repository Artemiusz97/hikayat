"""Unified enemy generator, coordinated encounter pack builder, and custom LLM enemy hydrator.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import random
import re
from typing import Any, Mapping, Sequence

from content.data_paths import load_enemies_catalog
from content.namegen.enemy_names import generate_enemy_name, is_generic_enemy_name_v2
from localization import translate_affix
from mechanics.combat.loadouts import is_mundane_combat_scenario
from mechanics.enemies.catalog import (
    get_affix,
    get_pack_templates,
    get_role,
    get_species,
    list_species_for_genre,
    resolve_enemy_genre_family,
)
from mechanics.enemies.equipment import (
    build_carried_consumable_cues,
    synthesize_enemy_loadout,
)
from mechanics.enemies.moves import (
    build_boss_phase2_shift_spec,
    build_boss_telegraph_spec,
    build_enemy_move_kit,
)
from mechanics.enemies.npc_bridge import attach_npc_identity
from mechanics.enemies.stats import (
    build_unified_enemy_stats,
    compute_unified_enemy_vitals,
    resolve_role_legacy_archetype,
)
from mechanics.enemies.taxonomy import (
    classify_custom_enemy_spec,
    compose_enemy_appearance,
    compute_size_locomotion_modifiers,
    is_incorporeal_combatant,
    resolve_canonical_affinities,
    resolve_species_chassis,
    roll_canonical_affixes,
)
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

_SEMANTIC_TIERS: dict[int, str] = {
    1: "minion",
    2: "standard",
    3: "elite",
    4: "miniboss",
    5: "boss",
}
_TAG_LEAK_RE: re.Pattern[str] = re.compile(r"\[[A-Z_]+_JSON\]")
_SUFFIX_DISAMBIG_RE: re.Pattern[str] = re.compile(r"\s+(?:#?\d+|[A-Z])$")
_DEFAULT_ZERO_MP_FAMILIES: frozenset[str] = frozenset({"highschool", "slice_of_life", "postapoc"})


def _time_window_from_minute(current_minute: int) -> str:
    tod = int(current_minute or 0) % 1440
    if tod >= 1200 or tod < 360:
        return "night"
    if 1080 <= tod < 1200:
        return "dusk"
    if 360 <= tod < 480:
        return "dawn"
    return "day"


def _compute_threat_gap_tier(enemy_level: int, player_level: int | None) -> str | None:
    if player_level is None:
        return None
    diff = int(enemy_level or 1) - int(player_level or 1)
    if diff >= 8:
        return "overwhelming"
    if diff >= 4:
        return "formidable"
    return None


def _is_zero_mp_family(genre_family: str, scenario: str) -> bool:
    meta = load_enemies_catalog().get("meta") or {}
    zero_mp = {str(x).strip().lower() for x in (meta.get("zero_mp_genre_families") or _DEFAULT_ZERO_MP_FAMILIES)}
    return (
        genre_family in zero_mp
        or is_mundane_combat_scenario(scenario)
        or is_mundane_combat_scenario(genre_family)
    )


def _pick_weighted_species(
    species_list: Sequence[dict[str, Any]],
    *,
    biome: str,
    current_minute: int,
    weather: str,
    season: str,
    picker: random.Random,
) -> dict[str, Any]:
    if not species_list:
        raise ValueError("No species configured for scenario")
    biome_low = str(biome or "").strip().lower()
    weather_low = str(weather or "").strip().lower()
    season_low = str(season or "").strip().lower()
    tod_window = _time_window_from_minute(current_minute)

    weights: list[float] = []
    for sp in species_list:
        nature = sp.get("nature") if isinstance(sp.get("nature"), Mapping) else {}
        w = 1.0
        biomes = {str(b).strip().lower() for b in (nature.get("biomes") or ())}
        if biome_low and (biome_low in biomes or any(b in biome_low for b in biomes)):
            w *= 2.5
        act = str(nature.get("activity_window") or "any").strip().lower()
        if act == "any":
            w *= 1.0
        elif act == "nocturnal" and tod_window == "night":
            w *= 1.8
        elif act == "diurnal" and tod_window == "day":
            w *= 1.6
        elif act == tod_window:
            w *= 1.6
        weathers = {str(x).strip().lower() for x in (nature.get("weather_affinity") or ())}
        if weather_low and (weather_low in weathers or "any" in weathers):
            w *= 1.4
        seasons = {str(x).strip().lower() for x in (nature.get("seasonal_tags") or ())}
        if season_low and (season_low in seasons or "any" in seasons):
            w *= 1.3
        weights.append(w)
    return picker.choices(list(species_list), weights=weights, k=1)[0]


def _pick_role_from_chassis(chassis: Mapping[str, Any], *, is_zero_mp: bool, picker: random.Random) -> str:
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    allowed = cc.get("allowed_roles") if isinstance(cc.get("allowed_roles"), Mapping) else {}
    candidates: list[tuple[str, float]] = []
    for rid, raw_w in allowed.items():
        rkey = str(rid).strip().lower()
        if is_zero_mp and rkey in ("caster", "controller"):
            continue
        candidates.append((rkey, max(0.1, float(raw_w or 1.0))))
    if not candidates:
        return "brawler" if is_zero_mp else "skirmisher"
    rids = [c[0] for c in candidates]
    weights = [c[1] for c in candidates]
    return picker.choices(rids, weights=weights, k=1)[0]


def _resolve_locked_element(
    elemental_infusion: str | None,
    affixes: Sequence[str],
    *,
    is_zero_mp: bool,
) -> str | None:
    if is_zero_mp:
        return None
    if elemental_infusion:
        canon = resolve_canonical_element(elemental_infusion)
        if canon in CANONICAL_ELEMENTS:
            return canon
    for raw_aff in affixes or ():
        aff_meta = get_affix(str(raw_aff))
        elem = str((aff_meta or {}).get("element") or "").strip().lower()
        if elem in CANONICAL_ELEMENTS:
            return elem
    return None


def _roll_tier_rank(picker: random.Random) -> int:
    roll = picker.random()
    if roll < 0.05:
        return 4
    if roll < 0.20:
        return 3
    if roll < 0.60:
        return 2
    return 1


def _localize_species_label(species: Mapping[str, Any], language: str) -> str:
    lang = (language or "en").lower().strip()[:2]
    locales = species.get("locales") if isinstance(species.get("locales"), Mapping) else {}
    entry = locales.get(lang) or locales.get("en")
    if isinstance(entry, Mapping):
        val = str(entry.get("name") or "").strip()
        if val:
            return val
    return str(species.get("display_name") or species.get("species_id") or "Foe").strip()


def _localize_role_label(role: Mapping[str, Any], language: str) -> str:
    lang = (language or "en").lower().strip()[:2]
    locales = role.get("locales") if isinstance(role.get("locales"), Mapping) else {}
    entry = locales.get(lang) or locales.get("en")
    if isinstance(entry, Mapping):
        val = str(entry.get("name") or "").strip()
        if val:
            return val
    return str(role.get("display_name") or role.get("role_id") or "Skirmisher").strip()


def generate_enemy(
    scenario: str = "fantasy",
    *,
    location: str = "",
    biome: str = "",
    chapter: int = 1,
    exact_level: int | None = None,
    exact_tier: int | None = None,
    species_id: str | None = None,
    role_id: str | None = None,
    custom_name: str | None = None,
    custom_archetype: str = "",
    language: str = "en",
    player_level: int | None = None,
    current_minute: int = 720,
    weather: str = "",
    season: str = "",
    rng: random.Random | None = None,
    elemental_infusion: str | None = None,
    is_unclassified_fallback: bool | None = None,
) -> dict[str, Any]:
    """Generate a unified v5.0 enemy dictionary backed by `content/json/enemies/` catalogs."""
    picker = rng if rng is not None else random.Random()
    genre_family = resolve_enemy_genre_family(scenario)
    is_zero_mp = _is_zero_mp_family(genre_family, scenario)
    eff_biome = str(biome or location or "").strip()

    fallback_flag = bool(is_unclassified_fallback) if is_unclassified_fallback is not None else False
    inferred_role_id: str | None = None
    inferred_infusion: str | None = elemental_infusion

    species_data: dict[str, Any] | None = None
    if species_id:
        species_data = get_species(species_id)
    if species_data is None and (custom_name or custom_archetype):
        cls = classify_custom_enemy_spec(str(custom_name or ""), str(custom_archetype or ""), scenario)
        species_data = get_species(cls["species_id"])
        inferred_role_id = cls["role_id"]
        if inferred_infusion is None:
            inferred_infusion = cls.get("elemental_infusion")
        if is_unclassified_fallback is None:
            fallback_flag = bool(cls["is_unclassified_fallback"])
    if species_data is None:
        pool = list_species_for_genre(genre_family) or list_species_for_genre("fantasy")
        species_data = _pick_weighted_species(
            pool,
            biome=eff_biome,
            current_minute=current_minute,
            weather=weather,
            season=season,
            picker=picker,
        )

    chassis = resolve_species_chassis(species_data)
    chosen_role_id = (
        str(role_id).strip().lower()
        if role_id
        else (inferred_role_id or _pick_role_from_chassis(chassis, is_zero_mp=is_zero_mp, picker=picker))
    )
    role = get_role(chosen_role_id)
    resolved_role_id = str(role.get("role_id") or "skirmisher").strip().lower()

    level = max(1, int(exact_level)) if exact_level is not None else max(1, int(chapter or 1) + picker.randint(0, 1))
    tier_rank = max(1, min(5, int(exact_tier))) if exact_tier is not None else _roll_tier_rank(picker)
    tier_name = _SEMANTIC_TIERS.get(tier_rank, "standard")

    affixes = roll_canonical_affixes(tier_rank, chassis, is_mundane=is_zero_mp, rng=picker)
    locked_elem = _resolve_locked_element(inferred_infusion, affixes, is_zero_mp=is_zero_mp)
    affinities = resolve_canonical_affinities(chassis, elemental_infusion=locked_elem, affixes=affixes)

    stats = build_unified_enemy_stats(chassis, role, level, tier_rank, rng=picker)
    max_hp, max_mp = compute_unified_enemy_vitals(
        chassis,
        stats,
        level,
        tier_rank,
        is_mundane=is_zero_mp,
        rng=picker,
    )
    loadout = synthesize_enemy_loadout(
        chassis,
        role,
        level,
        tier_rank,
        scenario=scenario,
        locked_element=locked_elem,
        rng=picker,
    )
    combat_loadout = build_enemy_move_kit(
        chassis,
        role,
        loadout,
        level,
        tier_rank,
        scenario=scenario,
        affixes=affixes,
        locked_element=locked_elem,
        rng=picker,
    )

    name_info = generate_enemy_name(
        species_data,
        role,
        tier_rank,
        affixes=affixes,
        scenario=scenario,
        biome=eff_biome,
        language=language,
        rng=picker,
    )
    clean_custom = _TAG_LEAK_RE.sub("", str(custom_name or "")).strip()
    if clean_custom:
        display_name = " ".join(clean_custom.split())
        base_name = display_name
        is_proper = not is_generic_enemy_name_v2(display_name)
    else:
        display_name = str(name_info["display_name"])
        base_name = str(name_info["base_name"])
        is_proper = bool(name_info["is_proper_named"])

    telegraph_spec = build_boss_telegraph_spec(
        chassis,
        role,
        tier_rank,
        locked_element=locked_elem,
        name=display_name,
    )
    phase2_spec = build_boss_phase2_shift_spec(
        chassis,
        role,
        tier_rank,
        locked_element=locked_elem,
    )

    appearance_cue = compose_enemy_appearance(
        chassis,
        loadout["equipped_items"],
        affixes,
        rng=picker,
    )
    localized_affixes = [translate_affix(a, language) for a in affixes]
    consumable_cues = build_carried_consumable_cues(loadout["carried_consumables"])
    size_loco_mods = compute_size_locomotion_modifiers(chassis)

    opening_intent = str(combat_loadout[0]["intent_code"]) if combat_loadout else "basic"
    enemy: dict[str, Any] = {
        "name": display_name,
        "base_name": base_name,
        "title": str(name_info.get("title") or ""),
        "clan_or_tag": str(name_info.get("clan_or_tag") or ""),
        "is_proper_named": is_proper,
        "species_id": str(chassis["species_id"]),
        "species_label": _localize_species_label(species_data, language),
        "role_id": resolved_role_id,
        "role_label": _localize_role_label(role, language),
        "archetype": resolve_role_legacy_archetype(role, is_mundane=is_zero_mp),
        "genre_family": genre_family,
        "lineage_id": str(chassis["lineage_id"]),
        "category": list(chassis["categories"]),
        "categories": list(chassis["categories"]),
        "form": str(chassis["form"]),
        "physicality": str(chassis["physicality"]),
        "is_incorporeal": is_incorporeal_combatant(chassis),
        "essence": str(chassis["essence"]),
        "gear_mode": str(chassis["gear_mode"]),
        "level": level,
        "tier": tier_name,
        "tier_rank": tier_rank,
        "is_boss": tier_rank >= 4,
        "stats": stats,
        "hp": max_hp,
        "max_hp": max_hp,
        "mp": max_mp,
        "max_mp": max_mp,
        "equipped_items": loadout["equipped_items"],
        "weapon_profile": loadout["weapon_profile"],
        "armor_profile": loadout["armor_profile"],
        "carried_consumables": loadout["carried_consumables"],
        "salvage_drops": loadout["salvage_drops"],
        "visible_gear": loadout["visible_gear"],
        "carried_consumable_cues": consumable_cues,
        "combat_loadout": combat_loadout,
        "skill_cooldowns": {},
        "status_effects": [],
        "_observed_moves": [],
        "affixes": affixes,
        "localized_affixes": localized_affixes,
        "element": locked_elem,
        "weaknesses": list(affinities["weaknesses"]),
        "resistances": list(affinities["resistances"]),
        "immunities": list(affinities["immunities"]),
        "revealed_weaknesses": [],
        "revealed_resistances": [],
        "revealed_immunities": [],
        "status_immunities": list(chassis["status_immunities"]),
        "size_class": str(chassis["size_class"]),
        "locomotion": str(chassis["locomotion"]),
        "size_locomotion_modifiers": size_loco_mods,
        "morale_profile": dict(chassis["morale_profile"]),
        "cognition": dict(chassis["cognition"]),
        "nature": dict(chassis["nature"]),
        "physiology": dict(chassis["physiology"]),
        "appearance_cue": appearance_cue,
        "intent": None,
        "intent_code": opening_intent,
        "threat_gap_tier": _compute_threat_gap_tier(level, player_level),
        "is_unclassified_fallback": fallback_flag,
    }

    if genre_family == "anomalous_incursions" and chassis["lineage_id"] in ("humanoid", "cyborg"):
        enemy["is_human_operative"] = True

    if telegraph_spec is not None:
        enemy["supreme_skill_name"] = telegraph_spec["supreme_skill_name"]
        enemy["supreme_skill_label"] = telegraph_spec["supreme_skill_label"]
        enemy["supreme_skill_spec"] = telegraph_spec
    if phase2_spec is not None:
        enemy["phase2_shift_spec"] = phase2_spec
    attach_npc_identity(enemy, chassis, rng=picker)
    return enemy


def _select_pack_template(
    templates: Sequence[dict[str, Any]],
    *,
    pack_id: str | None,
    biome: str,
    party_level: int,
    current_minute: int,
    weather: str,
    picker: random.Random,
) -> dict[str, Any] | None:
    if not templates:
        return None
    if pack_id:
        for tpl in templates:
            if str(tpl.get("pack_id") or "") == pack_id:
                return tpl
    biome_low = str(biome or "").strip().lower()
    weather_low = str(weather or "").strip().lower()
    tod = _time_window_from_minute(current_minute)

    weights: list[float] = []
    for tpl in templates:
        w = 1.0
        min_lvl = int(tpl.get("min_level", 1) or 1)
        if min_lvl <= party_level + 2:
            w *= 1.8
        else:
            w *= 0.25
        biomes = {str(b).strip().lower() for b in (tpl.get("biomes") or ())}
        if biome_low and (biome_low in biomes or any(b in biome_low for b in biomes)):
            w *= 2.5
        windows = {str(x).strip().lower() for x in (tpl.get("activity_windows") or ("any",))}
        if tod in windows or "any" in windows:
            w *= 1.4
        weathers = {str(x).strip().lower() for x in (tpl.get("weather_tags") or ("any",))}
        if weather_low and (weather_low in weathers or "any" in weathers):
            w *= 1.3
        weights.append(w)
    return picker.choices(list(templates), weights=weights, k=1)[0]


def _disambiguate_pack_names(pack: list[dict[str, Any]]) -> None:
    counts: dict[str, int] = {}
    for enemy in pack:
        if enemy.get("is_proper_named"):
            continue
        base = _SUFFIX_DISAMBIG_RE.sub("", str(enemy.get("name") or "")).strip()
        counts[base.lower()] = counts.get(base.lower(), 0) + 1
    seen_idx: dict[str, int] = {}
    for enemy in pack:
        if enemy.get("is_proper_named"):
            continue
        base = _SUFFIX_DISAMBIG_RE.sub("", str(enemy.get("name") or "")).strip()
        key = base.lower()
        if counts.get(key, 0) > 1:
            seen_idx[key] = seen_idx.get(key, 0) + 1
            enemy["name"] = f"{base} #{seen_idx[key]}"


def generate_coordinated_pack(
    scenario: str = "fantasy",
    *,
    pack_id: str | None = None,
    biome: str = "",
    party_level: int = 1,
    party_size: int = 1,
    chapter: int = 1,
    language: str = "en",
    current_minute: int = 720,
    weather: str = "",
    season: str = "",
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Generate a coordinated encounter pack (>=2 cohesive foes) using `packs.json` templates."""
    picker = rng if rng is not None else random.Random()
    templates = get_pack_templates(scenario)
    tpl = _select_pack_template(
        templates,
        pack_id=pack_id,
        biome=biome,
        party_level=max(1, int(party_level or 1)),
        current_minute=current_minute,
        weather=weather,
        picker=picker,
    )

    pack: list[dict[str, Any]] = []
    if tpl is None:
        count = min(4, max(2, int(party_size or 1) + 1))
        for idx in range(count):
            foe = generate_enemy(
                scenario,
                biome=biome,
                chapter=chapter,
                exact_level=max(1, int(party_level or chapter or 1)),
                exact_tier=2 if idx == 0 else 1,
                language=language,
                player_level=party_level,
                current_minute=current_minute,
                weather=weather,
                season=season,
                rng=picker,
            )
            foe["is_pack_leader"] = idx == 0
            pack.append(foe)
    else:
        max_total = min(5, max(2, int(party_size or 1) + 2))
        resolved_pack_id = str(tpl.get("pack_id") or "")
        doctrine = str(tpl.get("morale_doctrine") or "cautious")
        slots = list(tpl.get("slots") or ())
        for slot in slots:
            if not isinstance(slot, Mapping):
                continue
            min_c = max(0, int(slot.get("min_count", 0) or 0))
            max_c = max(min_c, int(slot.get("max_count", min_c) or min_c))
            count = picker.randint(min_c, max_c)
            for _ in range(count):
                if len(pack) >= max_total:
                    break
                tier_hint = max(1, min(5, int(slot.get("tier_hint", 2) or 2)))
                foe_level = max(1, int(party_level or chapter or 1) + (1 if tier_hint >= 3 else 0))
                foe = generate_enemy(
                    scenario,
                    biome=biome,
                    chapter=chapter,
                    exact_level=foe_level,
                    exact_tier=tier_hint,
                    species_id=str(slot.get("species_id") or "") or None,
                    role_id=str(slot.get("role_id") or "") or None,
                    language=language,
                    player_level=party_level,
                    current_minute=current_minute,
                    weather=weather,
                    season=season,
                    rng=picker,
                )
                foe["pack_id"] = resolved_pack_id
                foe["pack_morale_doctrine"] = doctrine
                foe["is_pack_leader"] = bool(slot.get("is_leader"))
                pack.append(foe)
        # Ensure at least 2 cohesive packmates even on minimal optional rolls.
        while len(pack) < 2 and slots:
            lead_slot = slots[0]
            foe = generate_enemy(
                scenario,
                biome=biome,
                chapter=chapter,
                exact_level=max(1, int(party_level or chapter or 1)),
                exact_tier=max(1, int(lead_slot.get("tier_hint", 1) or 1)),
                species_id=str(lead_slot.get("species_id") or "") or None,
                role_id=str(lead_slot.get("role_id") or "") or None,
                language=language,
                player_level=party_level,
                current_minute=current_minute,
                weather=weather,
                season=season,
                rng=picker,
            )
            foe["pack_id"] = resolved_pack_id
            foe["pack_morale_doctrine"] = doctrine
            foe["is_pack_leader"] = False
            pack.append(foe)

    if pack and not any(m.get("is_pack_leader") for m in pack):
        leader = max(pack, key=lambda m: int(m.get("tier_rank", 1) or 1))
        leader["is_pack_leader"] = True

    if len(pack) >= 2:
        pack_hp_mult = 0.88 if len(pack) == 2 else 0.75
        for foe in pack:
            scaled_hp = max(25, int(round(int(foe.get("max_hp") or 50) * pack_hp_mult)))
            foe["max_hp"] = scaled_hp
            foe["hp"] = scaled_hp

    _disambiguate_pack_names(pack)
    return pack


def _safe_int(val: Any, default: int | None = None) -> int | None:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    raw = str(val).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        try:
            return int(float(raw))
        except (TypeError, ValueError):
            return default


def hydrate_custom_llm_enemy(
    raw_spec: Mapping[str, Any],
    scenario: str = "fantasy",
    *,
    party_level: int = 1,
    language: str = "en",
) -> dict[str, Any]:
    """Classify and hydrate a custom/LLM-authored enemy spec onto canonical v5.0 structures."""
    raw_name = _TAG_LEAK_RE.sub("", str(raw_spec.get("name") or raw_spec.get("display_name") or "")).strip()
    raw_arch = str(raw_spec.get("archetype") or raw_spec.get("role") or raw_spec.get("role_id") or "").strip()
    cls = classify_custom_enemy_spec(raw_name, raw_arch, scenario)

    raw_lvl = raw_spec.get("exact_level") if raw_spec.get("exact_level") is not None else raw_spec.get("level")
    parsed_lvl = _safe_int(raw_lvl)
    parsed_party_lvl = _safe_int(party_level, 1) or 1
    exact_level = max(1, parsed_lvl) if parsed_lvl is not None else max(1, parsed_party_lvl)
    raw_tier = raw_spec.get("exact_tier") if raw_spec.get("exact_tier") is not None else raw_spec.get("tier_rank")
    parsed_tier = _safe_int(raw_tier)
    exact_tier = max(1, min(5, parsed_tier)) if parsed_tier is not None else None
    parsed_chapter = max(1, _safe_int(raw_spec.get("chapter"), 1) or 1)
    seed = raw_spec.get("seed")
    picker = random.Random(seed) if seed is not None else random.Random(f"{scenario}:{raw_name}:{raw_arch}:{exact_level}")

    enemy = generate_enemy(
        scenario,
        location=str(raw_spec.get("location") or ""),
        biome=str(raw_spec.get("biome") or ""),
        chapter=parsed_chapter,
        exact_level=exact_level,
        exact_tier=exact_tier,
        species_id=cls["species_id"],
        role_id=cls["role_id"],
        custom_name=raw_name or None,
        custom_archetype=raw_arch,
        language=language,
        player_level=party_level,
        rng=picker,
        elemental_infusion=cls.get("elemental_infusion"),
        is_unclassified_fallback=bool(cls["is_unclassified_fallback"]),
    )
    enemy["is_unclassified_fallback"] = bool(cls["is_unclassified_fallback"])
    return enemy


__all__ = [
    "generate_coordinated_pack",
    "generate_enemy",
    "hydrate_custom_llm_enemy",
]
