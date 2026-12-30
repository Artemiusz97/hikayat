"""Lineage inheritance, canonical taxonomy, stealth/locomotion hooks, appearance, and legacy hydration.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import copy
import functools
import random
import re
from typing import Any, Mapping, Sequence

from content.data_paths import load_enemies_catalog, register_catalog_cache_clear_hook
from mechanics.enemies.catalog import (
    get_affix,
    get_lineage,
    get_role,
    list_species_for_genre,
    map_legacy_archetype_to_role,
    resolve_enemy_genre_family,
)
from mechanics.system.elements import (
    ALL_CANONICAL_DAMAGE_TYPES,
    resolve_attack_subtype,
    resolve_canonical_element,
)

_CANONICAL_DAMAGE_SET: frozenset[str] = frozenset(ALL_CANONICAL_DAMAGE_TYPES)
_MAGICAL_ELEMENTS: frozenset[str] = frozenset({"arcane", "holy", "dark", "psychic"})
_MAGICAL_ESSENCES: frozenset[str] = frozenset({"arcane", "primal", "occult", "divine", "psionic"})

_INCORPOREAL_VALUES: frozenset[str] = frozenset({
    "non_corporeal",
    "non-corporeal",
    "noncorporeal",
    "incorporeal",
    "ethereal",
    "intangible",
})

_NON_SURRENDER_BANDS: frozenset[str] = frozenset({"mindless", "fanatical"})

_STATUS_IMMUNE_CONSTRUCT_TAGS: frozenset[str] = frozenset({"construct", "robot", "golem", "android"})

_SIZE_MODIFIERS: dict[str, dict[str, Any]] = {
    "tiny": {
        "eva_bonus": 10,
        "poise_bonus": -20,
        "knockdown_resist": -0.30,
        "can_cleave": False,
        "max_weapon_mass": "light",
    },
    "small": {
        "eva_bonus": 5,
        "poise_bonus": -10,
        "knockdown_resist": -0.15,
        "can_cleave": False,
        "max_weapon_mass": "medium",
    },
    "medium": {
        "eva_bonus": 0,
        "poise_bonus": 0,
        "knockdown_resist": 0.0,
        "can_cleave": False,
        "max_weapon_mass": "heavy",
    },
    "large": {
        "eva_bonus": -4,
        "poise_bonus": 20,
        "knockdown_resist": 0.25,
        "can_cleave": True,
        "max_weapon_mass": "heavy",
    },
    "huge": {
        "eva_bonus": -8,
        "poise_bonus": 40,
        "knockdown_resist": 0.50,
        "can_cleave": True,
        "max_weapon_mass": "heavy",
    },
}

_CATEGORY_BASE_AFFINITIES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    # category -> (resistances, weaknesses, immunities)
    "construct": (("physical", "wind"), ("electric", "bio", "water"), ("psychic",)),
    "robot": (("physical", "bio", "wind"), ("electric", "water"), ("psychic",)),
    "golem": (("physical", "wind"), ("electric", "bio", "water"), ("psychic",)),
    "android": (("physical", "bio", "wind"), ("electric", "water"), ("psychic",)),
    "undead": (("ice", "dark"), ("holy", "fire"), ("bio",)),
    "demon": (("fire", "dark"), ("holy", "ice"), ("bio",)),
    "beast": (("earth",), ("fire",), ()),
    "mutant": (("earth",), ("fire",), ()),
    "plant": (("water", "earth"), ("fire",), ()),
    "aquatic": (("water", "fire"), ("electric", "ice"), ()),
    "marine": (("water", "fire"), ("electric", "ice"), ()),
    "cognitohazard": (("physical", "ballistic"), ("holy", "electric", "arcane"), ()),
    "spatial_warp": (("ballistic", "wind"), ("earth", "ice", "holy"), ()),
    "bio_aberration": (("bio",), ("fire",), ()),
    "cursed_relic": (("physical",), ("holy", "electric"), ()),
    "spectral_echo": (("physical",), ("holy", "fire", "arcane"), ()),
}

_ELEMENT_OPPOSITIONS: dict[str, str] = {
    "fire": "water",
    "water": "electric",
    "ice": "fire",
    "electric": "earth",
    "wind": "earth",
    "earth": "water",
    "bio": "fire",
    "holy": "dark",
    "dark": "holy",
    "arcane": "psychic",
    "psychic": "dark",
}

_ROLE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("marksman", ("archer", "sniper", "gunner", "rifleman", "marksman", "bowman", "crossbowman", "shooter", "sharpshooter", "ranger", "turret")),
    ("controller", ("netrunner", "hacker", "psionic", "psychic", "mesmer", "controller", "disruptor", "oracle", "siren")),
    ("caster", ("shaman", "mage", "wizard", "sorcerer", "warlock", "witch", "hag", "pyromancer", "cryomancer", "necromancer", "caster", "druid", "arcanist", "cultist", "exorcist", "occultist", "chemist")),
    ("support", ("medic", "cleric", "priest", "healer", "alchemist", "scribe", "apothecary", "support", "bard", "banneret")),
    ("stalker", ("assassin", "rogue", "stalker", "ninja", "samurai", "shadowblade", "lurker", "cutthroat", "hunter", "ambusher", "reaper")),
    ("vanguard", ("knight", "shieldbearer", "warden", "sentinel", "paladin", "guardian", "vanguard", "tank", "mech", "automaton", "golem", "prefect", "monitor", "bouncer", "inquisitor")),
    ("swarmer", ("swarm", "swarmer", "parasite", "locust", "roach", "brood", "hive")),
    ("brute", ("chief", "warboss", "brute", "juggernaut", "berserker", "ogre", "troll", "colossus", "smasher", "heavy", "borg", "abomination", "rotter", "marauder", "champion", "titan", "bruiser")),
    ("brawler", ("bully", "brawler", "debater", "scrapper", "thug", "punk", "hustler", "boxer", "delinquent")),
    ("skirmisher", ("skirmisher", "raider", "bandit", "scout", "corsair", "pirate", "scavenger", "ganger", "zealot", "fanatic", "smuggler", "runner")),
)

_INFUSION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ice", ("frost", "cryo", "ice", "glacier", "blizzard", "chill", "cold")),
    ("fire", ("flame", "fire", "pyro", "cinder", "ember", "inferno", "magma", "scorched", "ash")),
    ("electric", ("volt", "voltaic", "storm", "lightning", "shock", "arc", "electric", "galvanic", "thunder", "emp")),
    ("bio", ("venom", "toxic", "plague", "acid", "corrosive", "blight", "poison", "spore", "bio")),
    ("dark", ("shadow", "void", "umbral", "dark", "necrotic", "abyssal", "nightmare")),
    ("holy", ("holy", "radiant", "sacred", "divine", "solar", "sanctified", "blessed")),
    ("arcane", ("arcane", "aether", "astral", "rune", "eldritch", "mystic")),
    ("water", ("aqua", "hydro", "tidal", "water", "mire", "brine")),
    ("wind", ("gale", "tempest", "wind", "aero", "cyclone", "zephyr")),
    ("earth", ("stone", "terra", "earth", "rock", "obsidian", "crystal")),
    ("psychic", ("psychic", "psionic", "neural", "mind", "cognito")),
)

_KEEN_SENSE_TOKENS: tuple[str, ...] = (
    "optic", "optical", "sensor", "scanner", "infrared", "thermal",
    "night vision", "night_vision", "keen", "echoloc", "lidar", "radar",
)
_SLUGGISH_TOKENS: tuple[str, ...] = ("sluggish", "dim_sighted", "dim-sighted", "blind", "nearsighted")

_GENRE_PREFIX_TOKENS: tuple[str, ...] = (
    "anomalous_", "anom_", "dark_fantasy_", "isekai_", "slice_of_life_",
    "slice_", "highschool_", "steampunk_", "cyberpunk_", "postapoc_",
    "sci_fi_", "fantasy_",
)

_NON_STAT_LEAK_RE: re.Pattern[str] = re.compile(r"\[[A-Z_]+_JSON\]|\b(?:HP|MP|DT|ATK|MATK|DC)\b|\d+")


def _dedupe_preserve(items: Sequence[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        text = str(raw or "").strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def _extract_categories(source: Mapping[str, Any]) -> list[str]:
    """Safely extract lowercase taxonomy categories from list/tuple/set or bare-string fields."""
    for key in ("categories", "category"):
        raw = source.get(key)
        if not raw:
            continue
        if isinstance(raw, str):
            token = raw.strip().lower()
            if token:
                return [token]
        elif isinstance(raw, (list, tuple, set, frozenset)):
            vals = [str(c).strip().lower() for c in raw if str(c or "").strip()]
            if vals:
                return vals
    return []


def _canonicalize_elements(items: Sequence[Any] | None) -> set[str]:
    if not items:
        return set()
    resolved: set[str] = set()
    for raw in items:
        token = str(raw or "").strip().lower()
        if not token:
            continue
        canon = resolve_canonical_element(token)
        if canon in _CANONICAL_DAMAGE_SET:
            resolved.add(canon)
    return resolved


def _normalize_morale_profile(raw: Any, sapience: str) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        band = str(raw.get("band") or "").strip().lower() or (
            "mindless" if sapience == "mindless" else "cautious"
        )
        can_surrender = bool(raw.get("can_surrender")) if "can_surrender" in raw else (
            band not in _NON_SURRENDER_BANDS
        )
        return {"band": band, "can_surrender": can_surrender}
    if isinstance(raw, str) and raw.strip():
        band = raw.strip().lower()
        return {"band": band, "can_surrender": band not in _NON_SURRENDER_BANDS}
    default_band = "mindless" if sapience == "mindless" else "cautious"
    return {"band": default_band, "can_surrender": default_band not in _NON_SURRENDER_BANDS}


def _lock_form_physicality(form: str | None, physicality: str | None) -> tuple[str, str]:
    form_low = str(form or "").strip().lower()
    phys_low = str(physicality or "").strip().lower()
    if form_low in _INCORPOREAL_VALUES or phys_low in _INCORPOREAL_VALUES:
        return "incorporeal", "non_corporeal"
    if form_low == "swarm":
        return "swarm", "corporeal"
    return "corporeal", "corporeal"


def _compute_affinities_internal(
    *,
    lineage_res: set[str],
    lineage_weak: set[str],
    lineage_imm: set[str],
    species_res: set[str],
    species_weak: set[str],
    species_imm: set[str],
    categories: Sequence[str],
    form: str,
    essence: str,
    elemental_infusion: str | None = None,
    affixes: Sequence[str] = (),
) -> dict[str, list[str]]:
    # Step 1: Lineage baseline.
    res: set[str] = set(lineage_res)
    weak: set[str] = set(lineage_weak)
    imm: set[str] = set(lineage_imm)

    # Step 2: Form rules.
    form_low = str(form or "").strip().lower()
    if form_low in _INCORPOREAL_VALUES:
        res.add("physical")
        weak.update(("holy", "arcane", "energy"))
    elif form_low == "swarm":
        res.update(("physical", "ballistic"))
        weak.update(("fire", "explosive"))

    # Step 3: Taxonomy category baseline.
    for raw_cat in categories:
        cat_low = str(raw_cat or "").strip().lower()
        cat_entry = _CATEGORY_BASE_AFFINITIES.get(cat_low)
        if cat_entry:
            c_res, c_weak, c_imm = cat_entry
            res.update(c_res)
            weak.update(c_weak)
            imm.update(c_imm)

    # Step 4: Essence baseline.
    ess_low = str(essence or "").strip().lower()
    if ess_low in ("technological", "cybernetic"):
        weak.add("electric")
    elif ess_low in ("irradiated", "chem_fueled"):
        res.add("bio")

    # Step 5: Species canonical overrides win explicitly against contradictory lineage/category baselines.
    # Enforce immunity > resistance > weakness within the species' own declared sets first.
    clean_sp_imm = set(species_imm)
    clean_sp_res = set(species_res) - clean_sp_imm
    clean_sp_weak = set(species_weak) - clean_sp_imm - clean_sp_res

    for elem in clean_sp_weak:
        imm.discard(elem)
        res.discard(elem)
        weak.add(elem)
    for elem in clean_sp_res:
        imm.discard(elem)
        weak.discard(elem)
        res.add(elem)
    for elem in clean_sp_imm:
        res.discard(elem)
        weak.discard(elem)
        imm.add(elem)

    # Step 6: Elemental infusion.
    if elemental_infusion:
        inf_elem = resolve_canonical_element(elemental_infusion)
        if inf_elem in _CANONICAL_DAMAGE_SET:
            if inf_elem not in imm:
                weak.discard(inf_elem)
                res.add(inf_elem)
            opp = _ELEMENT_OPPOSITIONS.get(inf_elem)
            if opp and opp not in imm and opp not in res:
                weak.add(opp)

    # Step 7: Affix grants.
    for raw_affix in affixes or ():
        affix_data = get_affix(str(raw_affix))
        if not affix_data:
            continue
        imm.update(_canonicalize_elements(affix_data.get("grants_immunities")))
        res.update(_canonicalize_elements(affix_data.get("grants_resistances")))
        weak.update(_canonicalize_elements(affix_data.get("grants_weaknesses")))

    # Final precedence invariant: immunity > resistance > weakness.
    res -= imm
    weak -= imm
    weak -= res
    return {
        "resistances": sorted(res),
        "weaknesses": sorted(weak),
        "immunities": sorted(imm),
    }


def is_incorporeal_combatant(target: Mapping[str, Any] | None) -> bool:
    """Single canonical predicate identifying genuinely incorporeal/non-corporeal combatants."""
    if not isinstance(target, Mapping) or not target:
        return False
    phys_dict = target.get("physiology")
    physiology: Mapping[str, Any] = phys_dict if isinstance(phys_dict, Mapping) else {}
    attrs_dict = target.get("attributes")
    attrs: Mapping[str, Any] = attrs_dict if isinstance(attrs_dict, Mapping) else {}

    phys_val = str(
        target.get("physicality")
        or physiology.get("physicality")
        or attrs.get("physicality")
        or ""
    ).strip().lower()
    if phys_val in _INCORPOREAL_VALUES:
        return True

    form_val = str(
        target.get("form")
        or physiology.get("form")
        or ""
    ).strip().lower()
    if form_val in _INCORPOREAL_VALUES:
        return True

    if bool(target.get("is_incorporeal")):
        return True

    raw_tags = target.get("tags")
    if isinstance(raw_tags, (list, tuple, set, frozenset)):
        for tag in raw_tags:
            if str(tag or "").strip().lower() in _INCORPOREAL_VALUES:
                return True
    return False


def derive_chassis_status_immunities(chassis: Mapping[str, Any]) -> list[str]:
    """Derive deterministic status immunities from lineage, incorporeality, and sapience."""
    phys_raw = chassis.get("physiology")
    physiology: Mapping[str, Any] = phys_raw if isinstance(phys_raw, Mapping) else {}
    cog_raw = chassis.get("cognition")
    cognition: Mapping[str, Any] = cog_raw if isinstance(cog_raw, Mapping) else {}

    lineage_id = str(physiology.get("lineage") or chassis.get("lineage_id") or "").strip().lower()
    sapience = str(cognition.get("sapience") or "").strip().lower()
    categories = set(_extract_categories(chassis))

    immunities: list[str] = list(chassis.get("status_immunities") or ())
    if lineage_id:
        lineage = get_lineage(lineage_id)
        immunities.extend(str(s) for s in (lineage.get("status_immunities") or ()))

    if (
        lineage_id in _STATUS_IMMUNE_CONSTRUCT_TAGS
        or bool(categories & _STATUS_IMMUNE_CONSTRUCT_TAGS)
        or is_incorporeal_combatant(chassis)
        or lineage_id == "undead"
        or "undead" in categories
    ):
        immunities.extend(("Bleeding", "Poisoned"))

    if sapience == "mindless":
        immunities.extend(("Demoralized", "Confused", "Verbal Parley"))

    return sorted(_dedupe_preserve(immunities))


def resolve_species_chassis(species: Mapping[str, Any]) -> dict[str, Any]:
    """Resolve a species dict onto a unified 5-pillar chassis inheriting `_lineages.json` defaults."""
    raw_phys = species.get("physiology") if isinstance(species.get("physiology"), Mapping) else {}
    raw_nature = species.get("nature") if isinstance(species.get("nature"), Mapping) else {}
    raw_cog = species.get("cognition") if isinstance(species.get("cognition"), Mapping) else {}
    raw_app = species.get("appearance_profile") if isinstance(species.get("appearance_profile"), Mapping) else {}
    raw_cc = species.get("combat_chassis") if isinstance(species.get("combat_chassis"), Mapping) else {}

    lineage_id = str(raw_phys.get("lineage") or species.get("lineage_id") or species.get("lineage") or "humanoid").strip().lower()
    lineage = get_lineage(lineage_id)
    resolved_lineage_id = str(lineage.get("lineage_id") or lineage_id).strip().lower()

    # Respect explicit species physicality overrides against incorporeal lineage defaults,
    # while keeping non-incorporeal lineage forms (e.g., "swarm") intact.
    explicit_phys = str(raw_phys.get("physicality") or species.get("physicality") or "").strip().lower()
    explicit_form = str(raw_phys.get("form") or species.get("form") or "").strip().lower()
    default_form = str(lineage.get("default_form") or "corporeal").strip().lower()
    if explicit_form:
        candidate_form = explicit_form
    elif explicit_phys == "corporeal" and default_form in _INCORPOREAL_VALUES:
        candidate_form = "corporeal"
    else:
        candidate_form = default_form

    candidate_phys = explicit_phys or str(lineage.get("default_physicality") or "corporeal").strip().lower()
    form, physicality = _lock_form_physicality(candidate_form, candidate_phys)

    size_class = str(
        raw_phys.get("size_class") or species.get("size_class") or lineage.get("default_size_class") or "medium"
    ).strip().lower()
    if size_class not in _SIZE_MODIFIERS:
        size_class = "medium"

    locomotion = str(
        raw_phys.get("locomotion") or species.get("locomotion") or lineage.get("default_locomotion") or "bipedal"
    ).strip().lower()
    body_plan = str(raw_phys.get("body_plan") or species.get("body_plan") or "humanoid").strip().lower()
    essence = str(raw_phys.get("essence") or species.get("essence") or "mundane").strip().lower()

    physiology: dict[str, Any] = dict(raw_phys)
    physiology.update({
        "lineage": resolved_lineage_id,
        "body_plan": body_plan,
        "physicality": physicality,
        "form": form,
        "size_class": size_class,
        "locomotion": locomotion,
        "essence": essence,
    })

    sapience = str(raw_cog.get("sapience") or ("sapient" if lineage.get("can_be_sapient") else "instinctual")).strip().lower()
    cognition: dict[str, Any] = dict(raw_cog)
    cognition.setdefault("sapience", sapience)
    cognition.setdefault("communication", "direct_speech" if sapience == "sapient" else "silent")
    cognition.setdefault("tactical_intellect", "disciplined" if sapience == "sapient" else "feral")

    morale_profile = _normalize_morale_profile(raw_nature.get("morale_profile"), sapience)
    nature: dict[str, Any] = dict(raw_nature)
    nature["morale_profile"] = morale_profile
    nature.setdefault("temperament", "territorial")
    nature.setdefault("activity_window", "any")
    nature.setdefault("biomes", [])

    # Ruling 6: combat_chassis.gear_mode is canonical; accept physiology.gear_mode fallback.
    raw_gear_mode = raw_cc.get("gear_mode") or raw_phys.get("gear_mode")
    if not raw_gear_mode:
        has_anat = isinstance(species.get("anatomical_profile"), Mapping)
        has_weapon_c = isinstance(raw_cc.get("weapon_constraints"), Mapping)
        raw_gear_mode = "anatomical" if (has_anat and not has_weapon_c) else "armed"
    gear_mode = str(raw_gear_mode).strip().lower()

    combat_chassis: dict[str, Any] = copy.deepcopy(dict(raw_cc))
    combat_chassis["gear_mode"] = gear_mode

    categories_list: list[str] = [str(c).strip().lower() for c in (lineage.get("taxonomy_categories") or ()) if c]
    categories_list.extend(_extract_categories(species))
    categories_list.extend(_extract_categories(raw_phys))
    if form == "incorporeal":
        categories_list.append("incorporeal")
    if form == "swarm":
        categories_list.append("swarm")
    categories = _dedupe_preserve(categories_list)

    lineage_res = _canonicalize_elements(lineage.get("base_resistances"))
    lineage_weak = _canonicalize_elements(lineage.get("base_weaknesses"))
    lineage_imm = _canonicalize_elements(lineage.get("base_immunities"))
    species_res = _canonicalize_elements(raw_cc.get("canonical_resistances"))
    species_weak = _canonicalize_elements(raw_cc.get("canonical_weaknesses"))
    species_imm = _canonicalize_elements(raw_cc.get("canonical_immunities"))

    base_affinities = _compute_affinities_internal(
        lineage_res=lineage_res,
        lineage_weak=lineage_weak,
        lineage_imm=lineage_imm,
        species_res=species_res,
        species_weak=species_weak,
        species_imm=species_imm,
        categories=categories,
        form=form,
        essence=essence,
    )

    salvage_drops: list[dict[str, Any]] = []
    seen_salvage: set[str] = set()
    for source_list in (raw_cc.get("salvage_drops") or (), lineage.get("salvage_drops") or ()):
        for drop in source_list:
            if not isinstance(drop, Mapping):
                continue
            dname = str(drop.get("name") or "").strip().lower()
            if dname and dname in seen_salvage:
                continue
            if dname:
                seen_salvage.add(dname)
            salvage_drops.append(copy.deepcopy(dict(drop)))

    sp_id = str(species.get("species_id") or species.get("id") or "").strip()
    resolved: dict[str, Any] = {
        "species_id": sp_id,
        "id": sp_id,
        "display_name": str(species.get("display_name") or species.get("name") or sp_id or "Unknown Foe").strip(),
        "genre_family": str(species.get("genre_family") or "fantasy").strip().lower(),
        "locales": copy.deepcopy(dict(species["locales"])) if isinstance(species.get("locales"), Mapping) else {},
        "name_culture": str(species.get("name_culture") or "").strip(),
        "legacy_template_names": list(species.get("legacy_template_names") or ()),
        "physiology": physiology,
        "nature": nature,
        "cognition": cognition,
        "appearance_profile": copy.deepcopy(dict(raw_app)),
        "combat_chassis": combat_chassis,
        "anatomical_profile": copy.deepcopy(dict(species["anatomical_profile"]))
        if isinstance(species.get("anatomical_profile"), Mapping)
        else None,
        "lineage_id": resolved_lineage_id,
        "categories": categories,
        "category": list(categories),
        "form": form,
        "physicality": physicality,
        "essence": essence,
        "size_class": size_class,
        "locomotion": locomotion,
        "body_plan": body_plan,
        "gear_mode": gear_mode,
        "morale_profile": morale_profile,
        "allow_magic": combat_chassis.get("allow_magic"),
        "lineage_resistances": sorted(lineage_res),
        "lineage_weaknesses": sorted(lineage_weak),
        "lineage_immunities": sorted(lineage_imm),
        "species_resistances": sorted(species_res),
        "species_weaknesses": sorted(species_weak),
        "species_immunities": sorted(species_imm),
        "resistances": list(base_affinities["resistances"]),
        "weaknesses": list(base_affinities["weaknesses"]),
        "immunities": list(base_affinities["immunities"]),
        "salvage_drops": salvage_drops,
    }
    resolved["status_immunities"] = derive_chassis_status_immunities(resolved)
    return resolved


def resolve_canonical_affinities(
    chassis: Mapping[str, Any],
    *,
    elemental_infusion: str | None = None,
    affixes: Sequence[str] = (),
) -> dict[str, list[str]]:
    """Run the 7-step canonical 15-type affinity merge with species overrides and immunity precedence."""
    if "lineage_resistances" in chassis or "species_resistances" in chassis:
        lineage_res = _canonicalize_elements(chassis.get("lineage_resistances"))
        lineage_weak = _canonicalize_elements(chassis.get("lineage_weaknesses"))
        lineage_imm = _canonicalize_elements(chassis.get("lineage_immunities"))
        species_res = _canonicalize_elements(chassis.get("species_resistances"))
        species_weak = _canonicalize_elements(chassis.get("species_weaknesses"))
        species_imm = _canonicalize_elements(chassis.get("species_immunities"))
        categories = _extract_categories(chassis)
        form = str(chassis.get("form") or "corporeal")
        essence = str(chassis.get("essence") or "mundane")
    else:
        resolved = resolve_species_chassis(chassis)
        lineage_res = _canonicalize_elements(resolved.get("lineage_resistances"))
        lineage_weak = _canonicalize_elements(resolved.get("lineage_weaknesses"))
        lineage_imm = _canonicalize_elements(resolved.get("lineage_immunities"))
        species_res = _canonicalize_elements(resolved.get("species_resistances"))
        species_weak = _canonicalize_elements(resolved.get("species_weaknesses"))
        species_imm = _canonicalize_elements(resolved.get("species_immunities"))
        categories = list(resolved.get("categories") or ())
        form = str(resolved.get("form") or "corporeal")
        essence = str(resolved.get("essence") or "mundane")

    return _compute_affinities_internal(
        lineage_res=lineage_res,
        lineage_weak=lineage_weak,
        lineage_imm=lineage_imm,
        species_res=species_res,
        species_weak=species_weak,
        species_imm=species_imm,
        categories=categories,
        form=form,
        essence=essence,
        elemental_infusion=elemental_infusion,
        affixes=affixes,
    )


def compute_size_locomotion_modifiers(chassis: Mapping[str, Any]) -> dict[str, Any]:
    """Return passive size_class and locomotion combat modifiers with zero melee soft-locks."""
    phys_raw = chassis.get("physiology")
    physiology: Mapping[str, Any] = phys_raw if isinstance(phys_raw, Mapping) else {}

    size_class = str(physiology.get("size_class") or chassis.get("size_class") or "medium").strip().lower()
    locomotion = str(physiology.get("locomotion") or chassis.get("locomotion") or "bipedal").strip().lower()

    size_mod = _SIZE_MODIFIERS.get(size_class, _SIZE_MODIFIERS["medium"])
    melee_eva_bonus = 0
    rain_eva_bonus = 0
    ground_trap_immune = False
    ignore_soaked = False
    ignore_cover = False
    ambush_ranged_cover_resist = False
    ranged_ambush_dt_bonus = 0
    vulnerability_mults: dict[str, float] = {}

    if locomotion in ("winged", "hovering"):
        melee_eva_bonus = 6
        ground_trap_immune = True
        vulnerability_mults = {
            "ranged": 1.15,
            "ballistic": 1.15,
            "wind": 1.15,
            "electric": 1.15,
        }
    elif locomotion == "aquatic":
        ignore_soaked = True
        rain_eva_bonus = 10
    elif locomotion == "phasing":
        ignore_cover = True
    elif locomotion == "burrowing":
        ambush_ranged_cover_resist = True
        ranged_ambush_dt_bonus = 4

    return {
        "size_class": size_class if size_class in _SIZE_MODIFIERS else "medium",
        "locomotion": locomotion,
        "melee_hit_blocked": False,
        "eva_bonus": int(size_mod["eva_bonus"]),
        "melee_eva_bonus": melee_eva_bonus,
        "rain_eva_bonus": rain_eva_bonus,
        "poise_bonus": int(size_mod["poise_bonus"]),
        "knockdown_resist": float(size_mod["knockdown_resist"]),
        "can_cleave": bool(size_mod["can_cleave"]),
        "max_weapon_mass": str(size_mod["max_weapon_mass"]),
        "ground_trap_immune": ground_trap_immune,
        "ignore_soaked": ignore_soaked,
        "ignore_cover": ignore_cover,
        "ambush_ranged_cover_resist": ambush_ranged_cover_resist,
        "ranged_ambush_dt_bonus": ranged_ambush_dt_bonus,
        "vulnerability_mults": vulnerability_mults,
    }


def compute_chassis_stealth_modifiers(
    enemy: Mapping[str, Any],
    *,
    current_minute: int = 720,
    is_dim_light: bool = False,
) -> dict[str, Any]:
    """Return bounded sentry `per_mod` (-1..+2) and social-distraction immunity from chassis traits."""
    nature = enemy.get("nature") if isinstance(enemy.get("nature"), Mapping) else {}
    cognition = enemy.get("cognition") if isinstance(enemy.get("cognition"), Mapping) else {}
    physiology = enemy.get("physiology") if isinstance(enemy.get("physiology"), Mapping) else {}
    appearance = enemy.get("appearance_profile") if isinstance(enemy.get("appearance_profile"), Mapping) else {}

    tod = int(current_minute or 0) % 1440
    is_night = tod >= 1200 or tod < 360
    low_light = bool(is_dim_light) or is_night

    activity_window = str(nature.get("activity_window") or "").strip().lower()
    sapience = str(cognition.get("sapience") or "").strip().lower()
    lineage = str(physiology.get("lineage") or enemy.get("lineage_id") or "").strip().lower()
    locomotion = str(physiology.get("locomotion") or enemy.get("locomotion") or "").strip().lower()

    text_chunks: list[str] = []
    for container in (cognition, nature, physiology, appearance, enemy):
        for key in ("traits", "senses", "features", "sensory_tells"):
            val = container.get(key)
            if isinstance(val, (list, tuple, set)):
                text_chunks.extend(str(x).lower() for x in val if x)
            elif isinstance(val, str) and val.strip():
                text_chunks.append(val.strip().lower())
    haystack = " ".join(text_chunks)

    has_sensor_or_keen = (
        lineage == "robot"
        or any(tok in haystack for tok in _KEEN_SENSE_TOKENS)
    )
    is_sluggish = (
        locomotion == "sessile"
        or any(tok in haystack for tok in _SLUGGISH_TOKENS)
    )

    per_mod = 0
    if low_light:
        if activity_window == "nocturnal":
            per_mod += 1
        elif activity_window == "dusk" and is_dim_light:
            per_mod += 1
        elif activity_window == "diurnal" and not has_sensor_or_keen:
            per_mod -= 1
        if has_sensor_or_keen:
            per_mod += 1
    if is_sluggish and not has_sensor_or_keen and activity_window != "nocturnal":
        per_mod -= 1

    per_mod = max(-1, min(2, per_mod))
    return {
        "per_mod": per_mod,
        "immune_to_social_distraction": sapience == "mindless",
    }


def _clean_qualitative_text(text: str) -> str:
    cleaned = _NON_STAT_LEAK_RE.sub("", text)
    return " ".join(cleaned.split()).strip(" ,;.")


def _extract_gear_name(raw_item: Any) -> str:
    if isinstance(raw_item, Mapping):
        return str(raw_item.get("name") or raw_item.get("display_name") or "").strip()
    if isinstance(raw_item, str):
        return raw_item.strip()
    return ""


def compose_enemy_appearance(
    chassis: Mapping[str, Any],
    equipped_items: Mapping[str, Any] | None = None,
    affixes: Sequence[str] = (),
    *,
    rng: random.Random | None = None,
) -> str:
    """Compose a distinct qualitative specimen silhouette with visible gear and affix aura (zero stat leaks)."""
    picker = rng if rng is not None else random.Random()
    app = chassis.get("appearance_profile") if isinstance(chassis.get("appearance_profile"), Mapping) else {}

    def _pick(key: str) -> str:
        pool = app.get(key)
        if isinstance(pool, Sequence) and not isinstance(pool, (str, bytes)) and pool:
            return _clean_qualitative_text(str(picker.choice(list(pool))))
        return ""

    parts: list[str] = []
    build = _pick("builds")
    surface = _pick("surfaces")
    feature = _pick("features")
    tell = _pick("sensory_tells")

    body_bits = [b for b in (build, surface) if b]
    if body_bits:
        parts.append(", ".join(body_bits))
    if feature:
        parts.append(f"with {feature}")
    if tell:
        parts.append(f"({tell})")

    gear_phrases: list[str] = []
    if isinstance(equipped_items, Mapping):
        weapon_name = _clean_qualitative_text(_extract_gear_name(equipped_items.get("weapon") or equipped_items.get("main_weapon")))
        offhand_name = _clean_qualitative_text(_extract_gear_name(equipped_items.get("offhand") or equipped_items.get("off_hand")))
        armor_name = _clean_qualitative_text(_extract_gear_name(equipped_items.get("armor")))
        if weapon_name:
            gear_phrases.append(f"wielding {weapon_name}")
        if offhand_name:
            gear_phrases.append(f"carrying {offhand_name}")
        if armor_name:
            gear_phrases.append(f"wearing {armor_name}")
    if gear_phrases:
        parts.append(", ".join(gear_phrases))

    aura_phrases: list[str] = []
    for raw_affix in affixes or ():
        affix_data = get_affix(str(raw_affix))
        cue = _clean_qualitative_text(str((affix_data or {}).get("visual_cue") or ""))
        if cue:
            aura_phrases.append(cue)
    if aura_phrases:
        parts.append("; ".join(aura_phrases))

    if not parts:
        fallback_name = _clean_qualitative_text(str(chassis.get("display_name") or chassis.get("species_id") or "foe"))
        return fallback_name or "shadowy figure"

    sentence = ", ".join(parts).strip(" ,;")
    return sentence[0].upper() + sentence[1:] + "." if sentence else "Shadowy figure."


def roll_canonical_affixes(
    tier_rank: int,
    chassis: Mapping[str, Any],
    *,
    is_mundane: bool = False,
    rng: random.Random | None = None,
) -> list[str]:
    """Roll tier-appropriate compatible affixes from `affixes.json`."""
    eff_tier = int(tier_rank or 1)
    if eff_tier <= 2:
        return []
    count = 1 if eff_tier == 3 else 2
    picker = rng if rng is not None else random.Random()

    phys_raw = chassis.get("physiology")
    physiology: Mapping[str, Any] = phys_raw if isinstance(phys_raw, Mapping) else {}
    cc_raw = chassis.get("combat_chassis")
    cc: Mapping[str, Any] = cc_raw if isinstance(cc_raw, Mapping) else {}

    no_magic = (chassis.get("allow_magic") is False) or (cc.get("allow_magic") is False)
    essence = str(chassis.get("essence") or physiology.get("essence") or "mundane").strip().lower()
    form = str(chassis.get("form") or physiology.get("form") or "corporeal").strip().lower()
    categories = set(_extract_categories(chassis))
    weaknesses = _canonicalize_elements(chassis.get("weaknesses") or cc.get("canonical_weaknesses"))

    affixes = load_enemies_catalog().get("affixes") or {}
    eligible: list[str] = []
    for affix_id, meta in affixes.items():
        if not isinstance(meta, Mapping):
            continue
        is_affix_mundane = bool(meta.get("allow_mundane", False))
        allowed_ess = {str(x).strip().lower() for x in (meta.get("allowed_essences") or ()) if x}
        if is_mundane and not is_affix_mundane:
            continue
        if not is_mundane and no_magic and not is_affix_mundane:
            affix_elem = str(meta.get("element") or "").strip().lower()
            if affix_elem in _MAGICAL_ELEMENTS:
                continue
            if allowed_ess and allowed_ess <= _MAGICAL_ESSENCES:
                continue
        if allowed_ess and essence not in allowed_ess:
            continue
        allowed_forms = {str(x).strip().lower() for x in (meta.get("allowed_forms") or ()) if x}
        if allowed_forms and form not in allowed_forms:
            continue
        allowed_cats = {str(x).strip().lower() for x in (meta.get("allowed_categories") or ()) if x}
        if allowed_cats and not (categories & allowed_cats):
            continue
        forbidden_cats = {str(x).strip().lower() for x in (meta.get("forbidden_categories") or ()) if x}
        if forbidden_cats and (categories & forbidden_cats):
            continue
        forbidden_weak = _canonicalize_elements(meta.get("forbidden_weaknesses"))
        if forbidden_weak and (weaknesses & forbidden_weak):
            continue
        eligible.append(str(affix_id))

    if not eligible:
        return []
    return picker.sample(eligible, min(count, len(eligible)))


def _strip_genre_prefix(species_id: str) -> str:
    low = species_id.lower().strip()
    for prefix in _GENRE_PREFIX_TOKENS:
        if low.startswith(prefix):
            return low[len(prefix):]
    return low


def _build_phrase_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    if " " not in term and "-" not in term and len(term) >= 3 and not term.endswith("s"):
        return re.compile(rf"\b{escaped}(?:s|es)?\b")
    return re.compile(rf"\b{escaped}\b")


@functools.lru_cache(maxsize=1)
def _build_species_match_index() -> dict[str, tuple[tuple[str, re.Pattern[str], str], ...]]:
    """Build per-genre word-boundary match patterns sorted longest-phrase-first."""
    cat = load_enemies_catalog()
    species_by_genre = cat.get("species_by_genre") or {}
    index: dict[str, tuple[tuple[str, re.Pattern[str], str], ...]] = {}

    for genre_key, species_list in species_by_genre.items():
        entries: list[tuple[str, re.Pattern[str], str]] = []
        seen_pairs: set[tuple[str, str]] = set()
        for sp in species_list:
            sp_id = str(sp.get("species_id") or sp.get("id") or "").strip()
            if not sp_id:
                continue
            raw_terms: list[str] = []
            for field in (sp.get("display_name"), (sp.get("locales") or {}).get("en", {}).get("name") if isinstance((sp.get("locales") or {}).get("en"), Mapping) else None):
                if field:
                    raw_terms.append(str(field))
            for legacy_name in sp.get("legacy_template_names") or ():
                if legacy_name:
                    raw_terms.append(str(legacy_name))
            short_stem = _strip_genre_prefix(sp_id).replace("_", " ").strip()
            if short_stem:
                raw_terms.append(short_stem)

            for raw_term in raw_terms:
                cleaned = " ".join(raw_term.lower().strip().split())
                if len(cleaned) < 3:
                    continue
                for variant in {cleaned, cleaned.replace("-", " ")}:
                    if len(variant) < 3 or (variant, sp_id) in seen_pairs:
                        continue
                    seen_pairs.add((variant, sp_id))
                    entries.append((variant, _build_phrase_pattern(variant), sp_id))

        entries.sort(key=lambda item: (-len(item[0]), -item[0].count(" "), item[2]))
        index[str(genre_key)] = tuple(entries)
    return index


def _clear_taxonomy_caches() -> None:
    _build_species_match_index.cache_clear()


register_catalog_cache_clear_hook(_clear_taxonomy_caches)


def _match_species_in_pool(
    haystack: str,
    entries: Sequence[tuple[str, re.Pattern[str], str]],
) -> str | None:
    for _term, pattern, sp_id in entries:
        if pattern.search(haystack):
            return sp_id
    return None


def _pick_default_role_for_species(species: Mapping[str, Any] | None) -> str:
    if not species:
        return "skirmisher"
    cc = species.get("combat_chassis") if isinstance(species.get("combat_chassis"), Mapping) else {}
    allowed = cc.get("allowed_roles")
    if isinstance(allowed, Mapping) and allowed:
        return max(allowed.items(), key=lambda item: (float(item[1] or 0), str(item[0])))[0]
    return "skirmisher"


def classify_custom_enemy_spec(
    custom_name: str,
    custom_archetype: str = "",
    scenario: str = "fantasy",
) -> dict[str, Any]:
    """Classify a custom/LLM enemy name into canonical species, role, and optional elemental infusion."""
    haystack = " ".join(
        f"{custom_name or ''} {custom_archetype or ''}".lower().replace("_", " ").split()
    )
    genre_family = resolve_enemy_genre_family(scenario)
    index = _build_species_match_index()
    species_by_id = load_enemies_catalog().get("species_by_id") or {}

    matched_species_id = _match_species_in_pool(haystack, index.get(genre_family, ()))
    is_fallback = False
    if matched_species_id is None:
        for other_genre in sorted(index):
            if other_genre == genre_family:
                continue
            matched_species_id = _match_species_in_pool(haystack, index[other_genre])
            if matched_species_id is not None:
                break

    if matched_species_id is None:
        is_fallback = True
        genre_species = list_species_for_genre(genre_family)
        humanoid_fallback = (
            next(
                (
                    sp for sp in genre_species
                    if str((sp.get("physiology") or {}).get("lineage") or "").lower() == "humanoid"
                    and str((sp.get("physiology") or {}).get("physicality") or "corporeal").lower() == "corporeal"
                    and str((sp.get("physiology") or {}).get("size_class") or "medium").lower() == "medium"
                ),
                None,
            )
            or next(
                (
                    sp for sp in genre_species
                    if str((sp.get("physiology") or {}).get("lineage") or "").lower() == "humanoid"
                    and str((sp.get("physiology") or {}).get("physicality") or "corporeal").lower() == "corporeal"
                ),
                None,
            )
            or next(
                (
                    sp for sp in genre_species
                    if str((sp.get("physiology") or {}).get("lineage") or "").lower() == "humanoid"
                ),
                genre_species[0] if genre_species else None,
            )
        )
        matched_species_id = str((humanoid_fallback or {}).get("species_id") or "fantasy_bandit")

    matched_species = species_by_id.get(matched_species_id)
    matched_genre_family = str((matched_species or {}).get("genre_family") or genre_family)

    # Role classification via word-boundary keywords, then legacy archetype bridge, then species default.
    role_id: str | None = None
    for candidate_role, keywords in _ROLE_KEYWORDS:
        if any(_build_phrase_pattern(kw).search(haystack) for kw in keywords):
            role_id = candidate_role
            break
    if role_id is None and str(custom_archetype or "").strip():
        norm_arch = " ".join(
            str(custom_archetype).strip().lower().replace("-", " ").replace("_", " ").split()
        )
        mapped = map_legacy_archetype_to_role(custom_archetype)
        if mapped != "skirmisher" or norm_arch == "skirmisher":
            role_id = mapped
    if role_id is None:
        role_id = _pick_default_role_for_species(matched_species)

    # Elemental infusion via word-boundary keywords routed through elements.py.
    elemental_infusion: str | None = None
    for canon_elem, keywords in _INFUSION_KEYWORDS:
        if any(_build_phrase_pattern(kw).search(haystack) for kw in keywords):
            elemental_infusion = resolve_canonical_element(canon_elem)
            break

    return {
        "species_id": matched_species_id,
        "genre_family": matched_genre_family,
        "role_id": role_id,
        "elemental_infusion": elemental_infusion,
        "is_unclassified_fallback": is_fallback,
    }


def _canonicalize_affinity_field(raw_list: Any) -> list[str]:
    if not isinstance(raw_list, (list, tuple, set, frozenset)):
        return []
    out: set[str] = set()
    for item in raw_list:
        token = str(item or "").strip().lower()
        if not token:
            continue
        if token == "kinetic":
            out.add("physical")
            continue
        subtype = resolve_attack_subtype(token)
        if subtype:
            out.add(subtype)
            continue
        canon = resolve_canonical_element(token)
        if canon in _CANONICAL_DAMAGE_SET:
            out.add(canon)
    return sorted(out)


def hydrate_legacy_enemy(
    enemy: Mapping[str, Any],
    scenario: str = "fantasy",
) -> dict[str, Any]:
    """Non-destructively upgrade a pre-overhaul enemy dict without mutating HP or injecting gear."""
    hydrated: dict[str, Any] = copy.deepcopy(dict(enemy))
    name = str(hydrated.get("name") or "")
    archetype = str(hydrated.get("archetype") or "")

    for field in (
        "weaknesses",
        "resistances",
        "immunities",
        "revealed_weaknesses",
        "revealed_resistances",
        "revealed_immunities",
    ):
        if field in hydrated:
            hydrated[field] = _canonicalize_affinity_field(hydrated.get(field))

    raw_phys = hydrated.get("physiology")
    physiology: dict[str, Any] = dict(raw_phys) if isinstance(raw_phys, Mapping) else {}
    raw_nature = hydrated.get("nature")
    nature: dict[str, Any] = dict(raw_nature) if isinstance(raw_nature, Mapping) else {}
    raw_cog = hydrated.get("cognition")
    cognition: dict[str, Any] = dict(raw_cog) if isinstance(raw_cog, Mapping) else {}

    form, physicality = _lock_form_physicality(
        hydrated.get("form") or physiology.get("form"),
        hydrated.get("physicality") or physiology.get("physicality"),
    )
    hydrated["form"] = form
    hydrated["physicality"] = physicality
    physiology["form"] = form
    physiology["physicality"] = physicality

    if not hydrated.get("species_id") or not hydrated.get("role_id"):
        cls = classify_custom_enemy_spec(name, archetype, scenario)
        if not hydrated.get("species_id"):
            hydrated["species_id"] = cls["species_id"]
        if not hydrated.get("role_id"):
            hydrated["role_id"] = cls["role_id"]
        hydrated.setdefault("is_unclassified_fallback", cls["is_unclassified_fallback"])

    role_data = get_role(str(hydrated.get("role_id") or "skirmisher"))
    hydrated.setdefault("role_id", str(role_data.get("role_id") or "skirmisher"))

    size_class = str(hydrated.get("size_class") or physiology.get("size_class") or "medium").strip().lower()
    if size_class not in _SIZE_MODIFIERS:
        size_class = "medium"
    locomotion = str(hydrated.get("locomotion") or physiology.get("locomotion") or "bipedal").strip().lower()
    body_plan = str(hydrated.get("body_plan") or physiology.get("body_plan") or "humanoid").strip().lower()
    physiology.setdefault("size_class", size_class)
    physiology.setdefault("locomotion", locomotion)
    physiology.setdefault("body_plan", body_plan)
    physiology.setdefault("lineage", str(hydrated.get("lineage_id") or "humanoid").strip().lower())
    hydrated.setdefault("size_class", size_class)
    hydrated.setdefault("locomotion", locomotion)
    hydrated.setdefault("body_plan", body_plan)

    sapience = str(cognition.get("sapience") or "sapient").strip().lower()
    cognition.setdefault("sapience", sapience)
    cognition.setdefault("communication", "direct_speech" if sapience == "sapient" else "silent")
    cognition.setdefault("tactical_intellect", "cunning" if sapience == "sapient" else "feral")

    morale_profile = _normalize_morale_profile(
        hydrated.get("morale_profile") or nature.get("morale_profile"),
        sapience,
    )
    nature["morale_profile"] = morale_profile
    nature.setdefault("activity_window", "any")
    hydrated["morale_profile"] = morale_profile

    cc = hydrated.get("combat_chassis") if isinstance(hydrated.get("combat_chassis"), Mapping) else {}
    hydrated.setdefault("gear_mode", str(cc.get("gear_mode") or physiology.get("gear_mode") or "armed").strip().lower())

    hydrated["physiology"] = physiology
    hydrated["nature"] = nature
    hydrated["cognition"] = cognition

    if "status_immunities" not in hydrated:
        hydrated["status_immunities"] = derive_chassis_status_immunities(hydrated)

    # Track when a pre-overhaul dict lacked loot fields so fallback spoils remain allowed.
    if (
        "gear_mode" not in enemy
        and "equipped_items" not in enemy
        and "carried_consumables" not in enemy
        and "salvage_drops" not in enemy
    ):
        hydrated["_legacy_hydrated"] = True

    # Safe structural defaults without injecting surprise gear.
    hydrated.setdefault("combat_loadout", [])
    hydrated.setdefault("skill_cooldowns", {})
    hydrated.setdefault("carried_consumables", [])

    if isinstance(hydrated.get("affixes"), list):
        canon_affixes: list[str] = []
        for raw_aff in hydrated["affixes"]:
            aff_data = get_affix(str(raw_aff))
            canon_affixes.append(str(aff_data["affix_id"]) if aff_data else str(raw_aff))
        hydrated["affixes"] = canon_affixes

    return hydrated


__all__ = [
    "classify_custom_enemy_spec",
    "compose_enemy_appearance",
    "compute_chassis_stealth_modifiers",
    "compute_size_locomotion_modifiers",
    "derive_chassis_status_immunities",
    "hydrate_legacy_enemy",
    "is_incorporeal_combatant",
    "resolve_canonical_affinities",
    "resolve_species_chassis",
    "roll_canonical_affixes",
]
