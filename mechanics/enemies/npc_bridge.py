"""Bidirectional lightweight `npc_capable` Enemy <-> NPC bridge and opposed social helper.

Pure Layer-2 module: zero direct imports from `db/`, `services/`, `api/`, or `fastapi`.
"""
from __future__ import annotations

import copy
import hashlib
import random
import re
from typing import Any, Mapping

from mechanics.attributes import compute_role_vitals, scale_virtual_loadout
from mechanics.attributes.checks import (
    compute_difference_chance,
    compute_opposed_social_target,
)
from mechanics.attributes.constants import BASE_STAT_VALUE, CORE_ATTRIBUTES, MAX_STAT_VALUE
from mechanics.attributes.npc_profiles import generate_npc_intrinsic_profile
from mechanics.combat.loadouts import is_mundane_combat_scenario
from mechanics.enemies.catalog import (
    get_role,
    map_legacy_archetype_to_role,
    resolve_enemy_genre_family,
)
from mechanics.enemies.equipment import (
    _normalize_armor_dts,
    _normalize_weapon_bonuses,
)
from mechanics.enemies.moves import build_enemy_move_kit
from mechanics.enemies.stats import resolve_role_legacy_archetype, resolve_role_tier
from mechanics.enemies.taxonomy import (
    is_incorporeal_combatant,
    resolve_canonical_affinities,
)
from mechanics.system.elements import resolve_canonical_element

VALID_PROMOTION_OUTCOMES: frozenset[str] = frozenset({
    "spared",
    "surrendered",
    "pacified",
    "befriended",
    "recruited",
})

_RESPECTFUL_OUTCOMES: frozenset[str] = frozenset({"pacified", "befriended", "recruited"})
_INITIAL_SCORE_BY_OUTCOME: dict[str, int] = {
    "spared": 5,
    "surrendered": 0,
    "pacified": 12,
    "befriended": 25,
    "recruited": 35,
}
_NON_FRIENDLY_MORALE_BANDS: frozenset[str] = frozenset({"mindless", "fanatical"})
_ANOMALY_TAXONOMY_CATEGORIES: frozenset[str] = frozenset({
    "anomaly",
    "cognitohazard",
    "spatial_warp",
    "bio_aberration",
    "cursed_relic",
    "spectral_echo",
})
_FOLKLORE_NON_VAULT_OUTCOMES: frozenset[str] = frozenset({
    "spared",
    "pacified",
    "befriended",
    "recruited",
})
_NON_HUMANOID_BODY_PLANS: frozenset[str] = frozenset({
    "quadruped",
    "serpentine",
    "arachnid",
    "avian",
    "swarm",
    "amorphous",
    "ooze",
    "insectoid",
    "aquatic",
})
_TAG_LEAK_RE: re.Pattern[str] = re.compile(r"\[[A-Z_]+_JSON\]", re.IGNORECASE)
_SLUG_RE: re.Pattern[str] = re.compile(r"[^a-z0-9]+")

_TEMPERAMENT_TRAITS: dict[str, str] = {
    "opportunistic": "Opportunistic",
    "territorial": "Territorial",
    "aggressive": "Aggressive",
    "protective": "Protective",
    "disciplined": "Disciplined",
    "paranoid": "Guarded",
    "predatory": "Calculating",
    "stoic": "Stoic",
    "zealous": "Devoted",
    "curious": "Curious",
}

_INTELLECT_TRAITS: dict[str, str] = {
    "mastermind": "Strategic",
    "disciplined": "Methodical",
    "cunning": "Cunning",
}

_FALLBACK_TRAITS: tuple[str, ...] = (
    "Pragmatic",
    "Wary",
    "Proud",
    "Resourceful",
    "Guarded",
    "Mercenary",
)


def _clean_text(raw: Any) -> str:
    text = _TAG_LEAK_RE.sub("", str(raw or "")).strip()
    return " ".join(text.split())


def _slugify_npc_id(name: str) -> str:
    slug = _SLUG_RE.sub("_", str(name or "").strip().lower()).strip("_")
    return f"enemy_npc_{slug or 'unnamed'}"


def _deterministic_rng(enemy: Mapping[str, Any], chassis: Mapping[str, Any]) -> random.Random:
    seed_key = "|".join((
        str(enemy.get("world_seed") or 0),
        str(enemy.get("name") or enemy.get("display_name") or ""),
        str(enemy.get("species_id") or chassis.get("species_id") or ""),
        str(enemy.get("tier_rank") or 1),
    ))
    digest = hashlib.sha256(seed_key.encode("utf-8", errors="ignore")).digest()
    return random.Random(int.from_bytes(digest[:16], "big"))


def _get_npc_capable_default(chassis: Mapping[str, Any]) -> str:
    cc = chassis.get("combat_chassis") if isinstance(chassis.get("combat_chassis"), Mapping) else {}
    raw = cc.get("npc_capable_default") or chassis.get("npc_capable_default") or "never"
    return str(raw).strip().lower()


def _get_sapience(enemy: Mapping[str, Any], chassis: Mapping[str, Any]) -> str:
    e_cog = enemy.get("cognition") if isinstance(enemy.get("cognition"), Mapping) else {}
    c_cog = chassis.get("cognition") if isinstance(chassis.get("cognition"), Mapping) else {}
    raw = e_cog.get("sapience") or c_cog.get("sapience") or enemy.get("sapience") or chassis.get("sapience") or ""
    return str(raw).strip().lower()


def _get_morale_band(enemy: Mapping[str, Any], chassis: Mapping[str, Any]) -> str:
    e_nat = enemy.get("nature") if isinstance(enemy.get("nature"), Mapping) else {}
    c_nat = chassis.get("nature") if isinstance(chassis.get("nature"), Mapping) else {}
    raw = enemy.get("morale_profile")
    if raw is None:
        raw = e_nat.get("morale_profile")
    if raw is None:
        raw = chassis.get("morale_profile")
    if raw is None:
        raw = c_nat.get("morale_profile")
    if isinstance(raw, Mapping):
        return str(raw.get("band") or "cautious").strip().lower()
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower()
    return "cautious"


def _build_traits(
    enemy: Mapping[str, Any],
    chassis: Mapping[str, Any],
    rng: random.Random,
) -> list[str]:
    traits: list[str] = []
    seen: set[str] = set()

    def _add(label: str) -> None:
        clean = _clean_text(label)
        if clean and clean.lower() not in seen and len(traits) < 3:
            seen.add(clean.lower())
            traits.append(clean)

    e_nat = enemy.get("nature") if isinstance(enemy.get("nature"), Mapping) else {}
    c_nat = chassis.get("nature") if isinstance(chassis.get("nature"), Mapping) else {}
    temp = str(e_nat.get("temperament") or c_nat.get("temperament") or "").strip().lower()
    if temp in _TEMPERAMENT_TRAITS:
        _add(_TEMPERAMENT_TRAITS[temp])

    e_cog = enemy.get("cognition") if isinstance(enemy.get("cognition"), Mapping) else {}
    c_cog = chassis.get("cognition") if isinstance(chassis.get("cognition"), Mapping) else {}
    intel = str(e_cog.get("tactical_intellect") or c_cog.get("tactical_intellect") or "").strip().lower()
    if intel in _INTELLECT_TRAITS:
        _add(_INTELLECT_TRAITS[intel])

    if len(traits) < 2:
        _add(rng.choice(_FALLBACK_TRAITS))
    if len(traits) < 2:
        _add("Guarded")
    return traits


def _build_motivation(
    enemy: Mapping[str, Any],
    chassis: Mapping[str, Any],
    race_label: str,
) -> str:
    clan = _clean_text(enemy.get("clan_or_tag") or enemy.get("faction"))
    role_label = _clean_text(enemy.get("role_label") or enemy.get("role_id") or "")
    e_nat = enemy.get("nature") if isinstance(enemy.get("nature"), Mapping) else {}
    c_nat = chassis.get("nature") if isinstance(chassis.get("nature"), Mapping) else {}
    social = str(e_nat.get("social_structure") or c_nat.get("social_structure") or "solitary").strip().lower()
    if clan:
        return f"Protect standing within {clan} and survive to fight another day"
    if social in ("warband", "pack", "crew", "syndicate", "cult"):
        role_phrase = f"{role_label.lower()} " if role_label else ""
        return f"Keep their {role_phrase}{social} intact and secure their claim"
    return f"Survive on their own terms as a pragmatic {race_label}"


def _build_mannerism(
    enemy: Mapping[str, Any],
    chassis: Mapping[str, Any],
    rng: random.Random,
) -> str:
    app = chassis.get("appearance_profile") if isinstance(chassis.get("appearance_profile"), Mapping) else {}
    tells = [_clean_text(t) for t in (app.get("sensory_tells") or ()) if _clean_text(t)]
    if tells:
        return rng.choice(tells)
    vgear = enemy.get("visible_gear") if isinstance(enemy.get("visible_gear"), Mapping) else {}
    weapon_name = _clean_text(vgear.get("weapon"))
    if weapon_name:
        return f"shifts grip on {weapon_name} while silently sizing up the exits"
    return "watches from a guarded stance, measuring every word"


def _build_outfit_summary(
    enemy: Mapping[str, Any],
    chassis: Mapping[str, Any],
) -> str:
    vgear = enemy.get("visible_gear") if isinstance(enemy.get("visible_gear"), Mapping) else {}
    armor_name = _clean_text(vgear.get("armor"))
    weapon_name = _clean_text(vgear.get("weapon"))
    if armor_name and weapon_name:
        return f"{armor_name}, carrying {weapon_name}"
    if armor_name:
        return armor_name
    app_cue = _clean_text(enemy.get("appearance_cue"))
    if app_cue:
        return app_cue[:140]
    app = chassis.get("appearance_profile") if isinstance(chassis.get("appearance_profile"), Mapping) else {}
    surfaces = [_clean_text(s) for s in (app.get("surfaces") or ()) if _clean_text(s)]
    if surfaces:
        return f"weather-worn travel gear over {surfaces[0]}"
    return "travel-worn field attire"


def _clean_visible_gear(enemy: Mapping[str, Any]) -> dict[str, str | None]:
    raw_vg = enemy.get("visible_gear") if isinstance(enemy.get("visible_gear"), Mapping) else {}
    eq = enemy.get("equipped_items") if isinstance(enemy.get("equipped_items"), Mapping) else {}

    def _pick(vg_key: str, eq_slot: str) -> str | None:
        val = _clean_text(raw_vg.get(vg_key))
        if val:
            return val
        item = eq.get(eq_slot)
        if isinstance(item, Mapping):
            name = _clean_text(item.get("name"))
            return name or None
        return None

    offhand = _pick("offhand", "Off-Hand Weapon") or _pick("offhand", "Shield")
    return {
        "weapon": _pick("weapon", "Main Weapon"),
        "offhand": offhand,
        "armor": _pick("armor", "Armor"),
    }


def should_attach_npc_identity(
    enemy: Mapping[str, Any],
    chassis: Mapping[str, Any],
) -> bool:
    """Return True strictly when a sapient enemy qualifies for a compact `npc_identity` block."""
    if not isinstance(enemy, Mapping) or not isinstance(chassis, Mapping):
        return False
    if enemy.get("is_promoted_from_npc"):
        return False
    form = str(enemy.get("form") or chassis.get("form") or "corporeal").strip().lower()
    if form == "swarm":
        return False
    if _get_sapience(enemy, chassis) != "sapient":
        return False

    npc_default = _get_npc_capable_default(chassis)
    tier_rank = int(enemy.get("tier_rank", 1) or 1)
    is_folklore_or_sapient_anomaly = bool(
        enemy.get("is_canonical_folklore")
        or enemy.get("anomalous_sapient_entity")
        or chassis.get("is_canonical_folklore")
    )
    if is_folklore_or_sapient_anomaly:
        return True
    if tier_rank >= 3 and npc_default in ("elite_plus", "always"):
        return True
    if npc_default == "always":
        return True
    if enemy.get("is_proper_named") or enemy.get("is_story_opponent"):
        return True
    return False


def attach_npc_identity(
    enemy: dict[str, Any],
    chassis: Mapping[str, Any],
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Attach a lightweight `npc_identity` and deterministic `intrinsic_profile` (zero 18-slot bloat)."""
    if not should_attach_npc_identity(enemy, chassis):
        enemy["npc_capable"] = False
        return enemy

    picker = rng if rng is not None else _deterministic_rng(enemy, chassis)
    existing = enemy.get("npc_identity") if isinstance(enemy.get("npc_identity"), Mapping) else {}
    display_name = _clean_text(enemy.get("name") or enemy.get("display_name") or chassis.get("display_name") or "Adversary")
    npc_id = _clean_text(existing.get("npc_id")) or _slugify_npc_id(display_name)
    gender = _clean_text(existing.get("gender") or enemy.get("gender")).lower()
    if gender not in ("male", "female", "nonbinary", "other"):
        gender = picker.choice(("female", "male"))

    race_label = _clean_text(existing.get("race") or enemy.get("species_label") or chassis.get("display_name") or "Human")
    role_label = _clean_text(enemy.get("role_label") or enemy.get("role_id") or enemy.get("archetype") or "Combatant")
    tier_name = str(enemy.get("tier") or "elite").strip().lower()
    scenario = str(enemy.get("genre_family") or chassis.get("genre_family") or "fantasy").strip().lower()
    traits = list(existing.get("personality_traits") or _build_traits(enemy, chassis, picker))
    motivation = _clean_text(existing.get("motivation")) or _build_motivation(enemy, chassis, race_label)
    mannerism = _clean_text(existing.get("mannerism")) or _build_mannerism(enemy, chassis, picker)
    outfit_summary = _clean_text(existing.get("outfit_summary")) or _build_outfit_summary(enemy, chassis)
    morale_band = _get_morale_band(enemy, chassis)

    raw_override_lvl = enemy.get("level")
    override_level: int | None = None
    if raw_override_lvl is not None:
        try:
            override_level = max(1, int(raw_override_lvl))
        except (TypeError, ValueError):
            override_level = None

    intrinsic_profile = (
        copy.deepcopy(dict(existing["intrinsic_profile"]))
        if isinstance(existing.get("intrinsic_profile"), Mapping) and existing.get("intrinsic_profile")
        else generate_npc_intrinsic_profile(
            npc_id,
            world_seed=int(enemy.get("world_seed") or 0),
            role=role_label,
            age_group=str(enemy.get("age_group") or "young_adult"),
            race=race_label,
            traits=traits,
            is_anomalous_entity=bool(enemy.get("is_supernatural_anomaly") or enemy.get("anomaly_blueprint")),
            is_folklore_local=bool(enemy.get("is_canonical_folklore")),
            entity_type=tier_name,
            scenario=scenario,
            override_level=override_level,
        )
    )

    if isinstance(enemy.get("stats"), Mapping) and enemy["stats"]:
        aligned_stats = dict(intrinsic_profile.get("stats") or {})
        for _sk in CORE_ATTRIBUTES:
            _sv = enemy["stats"].get(_sk, enemy["stats"].get(_sk.lower()))
            if _sv is not None:
                try:
                    aligned_stats[_sk] = max(BASE_STAT_VALUE, min(MAX_STAT_VALUE, int(_sv)))
                except (TypeError, ValueError):
                    pass
        intrinsic_profile["stats"] = aligned_stats

    can_be_befriended = bool(
        existing["can_be_befriended"]
        if "can_be_befriended" in existing
        else (morale_band not in _NON_FRIENDLY_MORALE_BANDS)
    )
    can_be_recruited = bool(
        existing["can_be_recruited"]
        if "can_be_recruited" in existing
        else enemy.get("can_be_recruited", chassis.get("can_be_recruited", False))
    )

    enemy["npc_capable"] = True
    enemy["npc_identity"] = {
        "npc_id": npc_id,
        "gender": gender,
        "race": race_label,
        "personality_traits": traits,
        "motivation": motivation,
        "mannerism": mannerism,
        "outfit_summary": outfit_summary,
        "can_be_befriended": can_be_befriended,
        "can_be_recruited": can_be_recruited,
        "intrinsic_profile": intrinsic_profile,
    }
    return enemy


def compute_npc_capable_parley_mod(total_morale_bonus: float) -> int:
    """Convert morale-parley leverage bonus into `clamp(-4, +4, -round(total_bonus / 15))`."""
    raw = -int(round(float(total_morale_bonus or 0.0) / 15.0))
    return max(-4, min(4, raw))


def compute_npc_capable_parley_check(
    player_stats: Mapping[str, Any],
    enemy: Mapping[str, Any],
    total_morale_bonus: float,
    *,
    category: str = "persuade",
    approach_stat: str = "CHA",
    check_mode: str = "off",
    extra_social_mod: int = 0,
) -> dict[str, Any]:
    """Evaluate an opposed mid-combat social target and percentage for an `npc_capable` enemy."""
    clamped_morale_mod = compute_npc_capable_parley_mod(total_morale_bonus)
    extra_mod = int(extra_social_mod or 0)
    raw_social_mod = clamped_morale_mod + extra_mod
    ident = enemy.get("npc_identity") if isinstance(enemy.get("npc_identity"), Mapping) else {}
    intrinsic = ident.get("intrinsic_profile") if isinstance(ident.get("intrinsic_profile"), Mapping) else {}
    npc_stats: Mapping[str, Any] = (
        intrinsic.get("stats")
        if isinstance(intrinsic.get("stats"), Mapping) and intrinsic.get("stats")
        else (enemy.get("stats") if isinstance(enemy.get("stats"), Mapping) else {})
    )
    target = compute_opposed_social_target(
        category,
        npc_stats,
        approach_stat=approach_stat,
        raw_social_mod=clamped_morale_mod,
    )
    effective_target = max(1, min(14, int(target["effective_target"]) + extra_mod))
    stat_key = str(approach_stat or "CHA").strip().upper()
    if stat_key == "LUCK":
        stat_key = "LUK"
    eff_player_stat = int(
        player_stats.get(stat_key)
        or player_stats.get(stat_key.lower())
        or BASE_STAT_VALUE
    )
    chance = compute_difference_chance(
        eff_player_stat,
        effective_target,
        check_mode=check_mode,
    )
    return {
        "raw_social_mod": raw_social_mod,
        "effective_target": int(effective_target),
        "npc_defending_stat": int(target["npc_defending_stat"]),
        "chance": int(chance),
    }


def _resolve_promotion_sapience(
    enemy: Mapping[str, Any],
    ident: Mapping[str, Any],
) -> str | None:
    cognition = enemy.get("cognition") if isinstance(enemy.get("cognition"), Mapping) else {}
    for raw in (cognition.get("sapience"), enemy.get("sapience"), ident.get("sapience")):
        if raw is not None and str(raw).strip():
            return str(raw).strip().lower()
    return None


def _collect_enemy_categories(enemy: Mapping[str, Any]) -> set[str]:
    cats: set[str] = set()
    for key in ("category", "categories"):
        raw = enemy.get(key)
        if isinstance(raw, str) and raw.strip():
            cats.add(raw.strip().lower())
        elif isinstance(raw, (list, tuple, set, frozenset)):
            for item in raw:
                text = str(item or "").strip().lower()
                if text:
                    cats.add(text)
    return cats


def _has_anomaly_promotion_marker(enemy: Mapping[str, Any]) -> bool:
    if (
        enemy.get("incursion_id")
        or enemy.get("breach_id")
        or enemy.get("category_tag")
        or enemy.get("requires_non_lethal_subdue")
        or enemy.get("is_supernatural_anomaly")
        or enemy.get("is_anomalous_manifestation")
        or enemy.get("anomaly_type")
        or enemy.get("anomaly_blueprint")
    ):
        return True
    return bool(_collect_enemy_categories(enemy) & _ANOMALY_TAXONOMY_CATEGORIES)


def build_npc_promotion_payload(
    enemy: Mapping[str, Any],
    *,
    outcome_kind: str = "spared",
    scenario: str = "",
) -> dict[str, Any] | None:
    """Validate strict non-Vault promotion guards and assemble compact NPC persistence data."""
    if not isinstance(enemy, Mapping):
        return None
    if not enemy.get("npc_capable"):
        return None
    ident = enemy.get("npc_identity")
    if not isinstance(ident, Mapping) or not ident:
        return None
    norm_outcome = str(outcome_kind or "").strip().lower()
    if norm_outcome not in VALID_PROMOTION_OUTCOMES:
        return None
    if (
        enemy.get("non_lethal_ko")
        or enemy.get("contained_via_parley")
        or enemy.get("is_combat_sim_enemy")
        or enemy.get("is_sparring_monster")
        or enemy.get("is_promoted_from_npc")
    ):
        return None

    sapience = _resolve_promotion_sapience(enemy, ident)
    if sapience is not None and sapience != "sapient":
        return None

    has_anomaly_marker = _has_anomaly_promotion_marker(enemy)
    if has_anomaly_marker:
        is_eligible_folklore = (
            bool(enemy.get("is_canonical_folklore"))
            and sapience == "sapient"
            and not enemy.get("contained_via_parley")
            and not enemy.get("requires_non_lethal_subdue")
            and not enemy.get("incursion_id")
            and not enemy.get("breach_id")
            and norm_outcome in _FOLKLORE_NON_VAULT_OUTCOMES
        )
        if not is_eligible_folklore:
            return None

    raw_name = _clean_text(enemy.get("name") or enemy.get("display_name"))
    if not raw_name:
        return None

    gender = _clean_text(ident.get("gender") or enemy.get("gender")).lower()
    race = _clean_text(ident.get("race") or enemy.get("species_label") or "Human")
    role = _clean_text(enemy.get("role_label") or enemy.get("role_id") or enemy.get("archetype") or "Former Adversary")
    age_group = _clean_text(ident.get("age_group") or enemy.get("age_group") or "adult").lower()

    # Smart proper naming: keep proper-named elites/bosses verbatim; rename generic foes.
    from content.namegen import generate_person_name, is_generic_enemy_name_v2

    eff_scen = _clean_text(scenario or enemy.get("scenario") or enemy.get("genre_family") or "fantasy")
    has_proper_prefix = "," in raw_name and not is_generic_enemy_name_v2(raw_name.split(",", 1)[0].strip())
    is_generic_name = (
        enemy.get("is_proper_named") is not True
        and not has_proper_prefix
        and is_generic_enemy_name_v2({"name": raw_name, "is_proper_named": enemy.get("is_proper_named")})
    )
    previous_enemy_title = _clean_text(enemy.get("previous_enemy_title"))
    _preserved_orig_name = _clean_text(enemy.get("original_enemy_name"))
    _preserved_role_lbl = _clean_text(enemy.get("role_label"))
    if is_generic_name:
        det_rng = _deterministic_rng(enemy, {})
        gen_name = _clean_text(generate_person_name(scenario=eff_scen, gender=gender, rng=det_rng))
        name = gen_name or raw_name
        previous_enemy_title = previous_enemy_title or raw_name
        role_hint = _clean_text(enemy.get("species_label") or previous_enemy_title or raw_name)
        role = _preserved_role_lbl or (role_hint if role_hint.lower().startswith("former ") else f"Former {role_hint}")
        npc_id = _slugify_npc_id(name)
    else:
        name = raw_name
        if _preserved_role_lbl:
            role = _preserved_role_lbl
        npc_id = _clean_text(ident.get("npc_id")) or _slugify_npc_id(name)
    _orig_enemy_out = _preserved_orig_name or raw_name
    disposition = "respectful" if norm_outcome in _RESPECTFUL_OUTCOMES else "wary"
    initial_score = _INITIAL_SCORE_BY_OUTCOME.get(norm_outcome, 0)
    traits = [_clean_text(t) for t in (ident.get("personality_traits") or ()) if _clean_text(t)]
    motivation = _clean_text(ident.get("motivation"))
    mannerism = _clean_text(ident.get("mannerism"))
    outfit_summary = _clean_text(ident.get("outfit_summary")) or "travel-worn field attire"
    visible_gear = _clean_visible_gear(enemy)
    intrinsic_profile = (
        copy.deepcopy(dict(ident["intrinsic_profile"]))
        if isinstance(ident.get("intrinsic_profile"), Mapping)
        else {}
    )
    if isinstance(enemy.get("stats"), Mapping) and enemy["stats"]:
        aligned_stats = dict(intrinsic_profile.get("stats") or {})
        for _sk in CORE_ATTRIBUTES:
            _sv = enemy["stats"].get(_sk, enemy["stats"].get(_sk.lower()))
            if _sv is not None:
                try:
                    aligned_stats[_sk] = max(BASE_STAT_VALUE, min(MAX_STAT_VALUE, int(_sv)))
                except (TypeError, ValueError):
                    pass
        intrinsic_profile["stats"] = aligned_stats

    can_be_befriended = bool(ident.get("can_be_befriended", True))
    can_be_recruited = bool(ident.get("can_be_recruited", False))
    faction = _clean_text(enemy.get("faction") or enemy.get("clan_or_tag"))
    species_id = _clean_text(enemy.get("species_id"))
    physiology = enemy.get("physiology") if isinstance(enemy.get("physiology"), Mapping) else {}
    body_plan = str(physiology.get("body_plan") or enemy.get("body_plan") or "").strip().lower()
    is_beast = body_plan in _NON_HUMANOID_BODY_PLANS

    combat_stats = (
        {
            sk: max(BASE_STAT_VALUE, min(MAX_STAT_VALUE, int(enemy["stats"].get(sk, enemy["stats"].get(sk.lower(), 3)))))
            for sk in CORE_ATTRIBUTES
            if enemy["stats"].get(sk, enemy["stats"].get(sk.lower())) is not None
        }
        if isinstance(enemy.get("stats"), Mapping) and enemy["stats"]
        else None
    )
    saved_equipped = (
        copy.deepcopy(dict(enemy["equipped_items"]))
        if isinstance(enemy.get("equipped_items"), Mapping) and enemy["equipped_items"]
        else None
    )
    basic_info: dict[str, Any] = {
        "role": role,
        "race": race,
        "age_group": age_group,
        "personality_traits": traits,
        "motivation": motivation,
        "mannerism": mannerism,
        "outfit_summary": outfit_summary,
        "visible_gear": visible_gear,
        "intrinsic_profile": intrinsic_profile,
        "promoted_from_enemy": True,
        "promotion_outcome": norm_outcome,
        "previous_enemy_title": previous_enemy_title,
        "original_enemy_name": _orig_enemy_out,
        "can_be_befriended": can_be_befriended,
        "can_be_recruited": can_be_recruited,
        "species_id": species_id,
        "faction": faction,
    }
    if combat_stats:
        basic_info["combat_stats"] = combat_stats
    if saved_equipped:
        basic_info["equipped_items"] = saved_equipped
    if enemy.get("level") is not None:
        basic_info["level"] = max(1, int(enemy["level"] or 1))
    if enemy.get("max_hp") is not None:
        basic_info["max_hp"] = max(1, int(enemy["max_hp"] or 1))
    if enemy.get("max_mp") is not None:
        basic_info["max_mp"] = max(0, int(enemy["max_mp"] or 0))

    scene_npc: dict[str, Any] = {
        "name": name,
        "npc_id": npc_id,
        "role": role,
        "race": race,
        "gender": gender,
        "age_group": age_group,
        "disposition": disposition,
        "status": "yielded",
        "state": disposition,
        "personality_traits": traits,
        "motivation": motivation,
        "mannerism": mannerism,
        "outfit_summary": outfit_summary,
        "visible_gear": visible_gear,
        "promoted_from_enemy": True,
        "promotion_outcome": norm_outcome,
        "previous_enemy_title": previous_enemy_title,
        "original_enemy_name": _orig_enemy_out,
        "can_be_befriended": can_be_befriended,
        "can_be_recruited": can_be_recruited,
        "species_id": species_id,
    }

    return {
        "npc_id": npc_id,
        "name": name,
        "original_enemy_name": _orig_enemy_out,
        "previous_enemy_title": previous_enemy_title,
        "gender": gender,
        "race": race,
        "role": role,
        "age_group": age_group,
        "disposition": disposition,
        "initial_score": initial_score,
        "outcome_kind": norm_outcome,
        "personality_traits": traits,
        "motivation": motivation,
        "mannerism": mannerism,
        "outfit_summary": outfit_summary,
        "visible_gear": visible_gear,
        "intrinsic_profile": intrinsic_profile,
        "can_be_befriended": can_be_befriended,
        "can_be_recruited": can_be_recruited,
        "faction": faction,
        "species_id": species_id,
        "is_canonical_folklore": bool(enemy.get("is_canonical_folklore")),
        "is_supernatural_anomaly": bool(enemy.get("is_supernatural_anomaly")),
        "is_beast": is_beast,
        "basic_info": basic_info,
        "scene_npc": scene_npc,
        "notice": f"🤝 {name} stood down and can now be found in your Contacts / Codex.",
    }


def _extract_npc_stats(npc: Mapping[str, Any]) -> dict[str, int]:
    basic_info = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    intrinsic = basic_info.get("intrinsic_profile") if isinstance(basic_info.get("intrinsic_profile"), Mapping) else {}
    sources: list[Mapping[str, Any]] = []
    if isinstance(npc.get("stats"), Mapping):
        sources.append(npc["stats"])
    if isinstance(basic_info.get("combat_stats"), Mapping):
        sources.append(basic_info["combat_stats"])
    if isinstance(intrinsic.get("stats"), Mapping):
        sources.append(intrinsic["stats"])
    sources.append(npc)

    out: dict[str, int] = {}
    for stat in CORE_ATTRIBUTES:
        val: int | None = None
        for src in sources:
            for key in (stat, stat.lower()):
                raw = src.get(key)
                if raw is not None:
                    try:
                        val = int(raw)
                        break
                    except (TypeError, ValueError):
                        pass
            if val is not None:
                break
        if val is None and stat == "AGI":
            for src in sources:
                raw_dex = src.get("DEX") if src.get("DEX") is not None else src.get("dex")
                if raw_dex is not None:
                    try:
                        val = int(raw_dex)
                        break
                    except (TypeError, ValueError):
                        pass
        out[stat] = max(BASE_STAT_VALUE, min(MAX_STAT_VALUE, int(val if val is not None else 3)))
    return out


def _derive_tactical_intellect(stats: Mapping[str, int], role_id: str) -> str:
    score = max(int(stats.get("INT", 3)), int(stats.get("PER", 3)))
    if role_id in ("controller", "caster") and score >= 7:
        return "mastermind"
    if score >= 8:
        return "mastermind"
    if score >= 6:
        return "disciplined"
    if score >= 4:
        return "cunning"
    return "feral"


def _project_npc_combat_loadout(
    equipped_items: Mapping[str, Any],
    *,
    target: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    raw_main = equipped_items.get("Main Weapon")
    main_w = raw_main if isinstance(raw_main, Mapping) else {}
    raw_armor = equipped_items.get("Armor")
    armor = raw_armor if isinstance(raw_armor, Mapping) else {}
    raw_shield = equipped_items.get("Shield")
    shield = raw_shield if isinstance(raw_shield, Mapping) else {}
    raw_off = equipped_items.get("Off-Hand Weapon")
    off_w = raw_off if isinstance(raw_off, Mapping) else {}

    dtypes = dict(main_w.get("damage_types")) if isinstance(main_w.get("damage_types"), Mapping) else {"physical": 1.0}
    primary_type = resolve_canonical_element(next(iter(dtypes.keys()), "physical"))
    weapon_profile: dict[str, Any] = {
        "name": _clean_text(main_w.get("name")) or "Unarmed Strike",
        "archetype": str(main_w.get("archetype") or ("shortsword" if main_w else "fist_weapon")),
        "handedness": str(main_w.get("handedness") or "1H"),
        "attack_types": list(main_w.get("attack_types") or ("blunt",)),
        "attack_profiles": copy.deepcopy(dict(main_w.get("attack_profiles") or {})),
        "damage_types": dtypes,
        "damage_model": str(main_w.get("damage_model") or "melee_mult"),
        "primary_type": primary_type,
        "range_band": str(main_w.get("range_band") or "melee"),
        "crit_bonus": int(main_w.get("crit_bonus", 0) or 0),
        "tags": copy.deepcopy(main_w.get("tags") or {}),
        "on_hit_debuffs": list(main_w.get("on_hit_debuffs") or ()),
        "atk_bonus": int(main_w.get("atk_bonus", 0) or 0),
        "matk_bonus": int(main_w.get("matk_bonus", 0) or 0),
        "armor_penetration": float(main_w.get("armor_penetration", 0.0) or 0.0),
        "is_natural": not bool(main_w),
    }
    if main_w.get("projectile_type"):
        weapon_profile["projectile_type"] = main_w["projectile_type"]

    raw_elem_conv = main_w.get("elemental_conversion")
    conv_type = main_w.get("elem_convert_type") or main_w.get("element")
    conv_pct = main_w.get("elem_convert_pct")
    if isinstance(raw_elem_conv, Mapping):
        if not conv_type:
            conv_type = raw_elem_conv.get("element")
        if conv_pct is None:
            conv_pct = raw_elem_conv.get("pct")
    if conv_type:
        canon_conv = resolve_canonical_element(str(conv_type))
        if isinstance(conv_pct, bool) or conv_pct is None or str(conv_pct).strip() == "":
            pct_val = 0.30
        else:
            try:
                pct_val = float(conv_pct)
            except (TypeError, ValueError):
                pct_val = 0.30
        weapon_profile["element"] = canon_conv
        weapon_profile["elem_convert_type"] = canon_conv
        weapon_profile["elem_convert_pct"] = pct_val
        weapon_profile["elemental_conversion"] = {"element": canon_conv, "pct": pct_val}

    if isinstance(target, Mapping):
        _normalize_weapon_bonuses(
            weapon_profile,
            target,
            raw_multiplier=float(main_w.get("multiplier", 1.0) or 1.0),
            raw_ap=float(main_w.get("armor_penetration", 0.0) or 0.0),
        )

    armor_profile: dict[str, Any] = {
        "name": _clean_text(armor.get("name")) or "Everyday Attire",
        "armor_type": str(armor.get("armor_type") or "clothes"),
        "armor_class": str(armor.get("armor_type") or "clothes").replace("_", " ").title(),
        "protection_types": list(armor.get("protection_types") or ("physical",)),
        "dt_model": "additive_v2",
        "type_dt": dict(armor.get("type_dt") or {}),
        "base_dt": int(armor.get("base_dt", 0) or 0),
        "base_magic_dt": int(armor.get("base_magic_dt", 0) or 0),
        "block_chance": int(shield.get("block_chance", 0) or 0),
        "eva_bonus": int(armor.get("base_eva", 0) or 0),
        "is_natural": not bool(armor),
    }
    if isinstance(target, Mapping):
        _normalize_armor_dts(
            armor_profile,
            target,
            raw_base_dt=int(armor.get("base_dt", 0) or 0),
            raw_base_magic_dt=int(armor.get("base_magic_dt", 0) or 0),
        )

    visible_gear: dict[str, str | None] = {
        "weapon": _clean_text(main_w.get("name")) or None,
        "offhand": _clean_text(off_w.get("name") or shield.get("name")) or None,
        "armor": _clean_text(armor.get("name")) or None,
    }
    return {
        "weapon_profile": weapon_profile,
        "armor_profile": armor_profile,
        "equipped_items": copy.deepcopy(dict(equipped_items)),
        "visible_gear": visible_gear,
        "carried_consumables": [],
    }


def adapt_hostile_npc_for_combat(
    npc: Mapping[str, Any],
    scenario: str = "fantasy",
) -> dict[str, Any]:
    """Symmetrically adapt an existing NPC into a hostile combatant while preserving identity & 18-slot gear."""
    genre_family = resolve_enemy_genre_family(scenario)
    is_mundane = is_mundane_combat_scenario(scenario) or is_mundane_combat_scenario(genre_family)
    basic_info = npc.get("basic_info") if isinstance(npc.get("basic_info"), Mapping) else {}
    intrinsic = basic_info.get("intrinsic_profile") if isinstance(basic_info.get("intrinsic_profile"), Mapping) else {}

    name = _clean_text(npc.get("name") or "Hostile Acquaintance")
    npc_id = _clean_text(npc.get("npc_id")) or _slugify_npc_id(name)
    role_text = _clean_text(npc.get("role") or basic_info.get("role") or npc.get("archetype") or "Skirmisher")
    role_id = map_legacy_archetype_to_role(role_text)
    role = get_role(role_id) or {"role_id": role_id, "display_name": role_text, "ai_profile": {}}

    raw_lvl = npc.get("level") if npc.get("level") is not None else (basic_info.get("level") if basic_info.get("level") is not None else intrinsic.get("intrinsic_level"))
    level = max(1, int(raw_lvl or 1))
    tier_rank = 4 if level >= 24 else (3 if level >= 12 else 2)
    role_tier = resolve_role_tier(tier_rank)
    stats = _extract_npc_stats(npc)
    tactical_intellect = _derive_tactical_intellect(stats, role_id)

    calc_hp, calc_mp = compute_role_vitals(level, stats, role_tier=role_tier, is_mundane=is_mundane)
    raw_max_hp = npc.get("max_hp") if npc.get("max_hp") is not None else basic_info.get("max_hp")
    max_hp = max(1, int(raw_max_hp or calc_hp))
    cur_hp = max(0, min(max_hp, int(npc.get("hp", max_hp) if npc.get("hp") is not None else max_hp)))
    raw_max_mp = npc.get("max_mp") if npc.get("max_mp") is not None else basic_info.get("max_mp")
    max_mp = 0 if is_mundane else max(0, int(calc_mp if raw_max_mp is None else raw_max_mp))
    cur_mp = 0 if is_mundane else max(0, min(max_mp, int(npc.get("mp", max_mp) if npc.get("mp") is not None else max_mp)))

    legacy_arch = resolve_role_legacy_archetype(role, is_mundane=is_mundane)
    target = scale_virtual_loadout(legacy_arch, level, tier_rank)
    raw_eq = (
        npc.get("equipped_items")
        if isinstance(npc.get("equipped_items"), Mapping) and npc.get("equipped_items")
        else (
            basic_info.get("equipped_items")
            if isinstance(basic_info.get("equipped_items"), Mapping)
            else {}
        )
    )
    loadout = _project_npc_combat_loadout(raw_eq, target=target)

    is_supernatural = bool(npc.get("is_supernatural_anomaly") or npc.get("is_anomalous_entity"))
    raw_form = str(npc.get("form") or npc.get("physicality") or "corporeal").strip().lower()
    is_incorp = is_incorporeal_combatant({"form": raw_form, "physicality": npc.get("physicality")})
    categories = list(npc.get("categories") or npc.get("category") or (["anomaly"] if is_supernatural else ["humanoid"]))
    synth_chassis: dict[str, Any] = {
        "species_id": "",
        "display_name": _clean_text(npc.get("race") or "Human") or "Human",
        "genre_family": genre_family,
        "lineage_id": "spirit" if is_incorp else "humanoid",
        "categories": categories,
        "form": "incorporeal" if is_incorp else "corporeal",
        "physicality": "non_corporeal" if is_incorp else "corporeal",
        "essence": str(npc.get("essence") or ("occult" if is_supernatural else "mundane")),
        "cognition": {
            "sapience": "sapient",
            "communication": "fluent",
            "tactical_intellect": tactical_intellect,
        },
        "combat_chassis": {
            "gear_mode": "armed",
            "canonical_resistances": [],
            "canonical_weaknesses": [],
            "canonical_immunities": [],
            "signature_moves": [],
        },
        "lineage_resistances": [],
        "lineage_weaknesses": [],
        "lineage_immunities": [],
        "species_resistances": [],
        "species_weaknesses": [],
        "species_immunities": [],
    }
    affinities = resolve_canonical_affinities(synth_chassis)
    combat_loadout = build_enemy_move_kit(
        synth_chassis,
        role,
        loadout,
        level,
        tier_rank,
        scenario=scenario,
        affixes=(),
        locked_element=None,
    )

    return {
        "name": name,
        "display_name": name,
        "base_name": name,
        "npc_id": npc_id,
        "gender": _clean_text(npc.get("gender")).lower(),
        "race": _clean_text(npc.get("race") or "Human") or "Human",
        "role": role_text,
        "role_id": role_id,
        "role_label": _clean_text(role.get("display_name") or role_text) or role_text,
        "archetype": resolve_role_legacy_archetype(role, is_mundane=is_mundane),
        "age_group": _clean_text(npc.get("age_group") or basic_info.get("age_group") or "adult").lower(),
        "basic_info": copy.deepcopy(dict(basic_info)),
        "appearance": copy.deepcopy(dict(npc["appearance"])) if isinstance(npc.get("appearance"), Mapping) else {},
        "genre_family": genre_family,
        "level": level,
        "tier": "miniboss" if tier_rank == 4 else ("elite" if tier_rank == 3 else "standard"),
        "tier_rank": tier_rank,
        "is_boss": tier_rank >= 4,
        "is_proper_named": True,
        "is_promoted_from_npc": True,
        "is_supernatural_anomaly": is_supernatural,
        "npc_capable": False,
        "stats": stats,
        "hp": cur_hp,
        "max_hp": max_hp,
        "mp": cur_mp,
        "max_mp": max_mp,
        "tactical_intellect": tactical_intellect,
        "equipped_items": loadout["equipped_items"],
        "weapon_profile": loadout["weapon_profile"],
        "armor_profile": loadout["armor_profile"],
        "visible_gear": loadout["visible_gear"],
        "carried_consumables": [],
        "combat_loadout": combat_loadout,
        "skill_cooldowns": {},
        "status_effects": [],
        "_observed_moves": [],
        "weaknesses": list(affinities["weaknesses"]),
        "resistances": list(affinities["resistances"]),
        "immunities": list(affinities["immunities"]),
        "revealed_weaknesses": [],
        "revealed_resistances": [],
        "revealed_immunities": [],
        "category": list(categories),
        "categories": list(categories),
        "form": synth_chassis["form"],
        "physicality": synth_chassis["physicality"],
        "is_incorporeal": is_incorp,
        "cognition": dict(synth_chassis["cognition"]),
        "morale_profile": {"band": "disciplined" if level >= 6 else "cautious", "can_surrender": True},
    }


__all__ = [
    "VALID_PROMOTION_OUTCOMES",
    "adapt_hostile_npc_for_combat",
    "attach_npc_identity",
    "build_npc_promotion_payload",
    "compute_npc_capable_parley_check",
    "compute_npc_capable_parley_mod",
    "should_attach_npc_identity",
]
