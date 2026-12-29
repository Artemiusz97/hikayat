from __future__ import annotations

import random
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from mechanics.attributes import (
    compute_encounter_target_level,
    compute_role_vitals,
)
from .loadouts import (
    TIER_RANK_TO_ROLE,
    build_combatant_stat_sheet,
    ensure_combatant_loadout,
    is_mundane_combat_scenario,
)
from .enemy_profiles import (
    GENERIC_ENEMY_KEYWORDS,
    SCENARIO_ENEMIES,
    SCENARIO_ENEMY_TEMPLATES,
    _resolve_enemy_scenario_key,
    get_enemy_armor_profile,  # static-check: ignore[unused-import]
    get_enemy_weapon_profile,  # static-check: ignore[unused-import]
    get_scaled_enemy_loadout,  # static-check: ignore[unused-import]
    is_anomalous_danger_zone,  # static-check: ignore[unused-import]
    should_allow_random_encounter,  # static-check: ignore[unused-import]
)

# Scenario Archetype Stat Rules
# ARCHETYPE_RULES is canonicalized in mechanics.combat.loadouts and re-exported above.
# SCENARIO_ENEMY_TEMPLATES / GENERIC_ENEMY_KEYWORDS are canonicalized in enemy_profiles.py.

def is_generic_enemy_name(name: Any) -> bool:
    """Detects if an enemy name (or enemy dict) is a generic troop/monster type rather than proper-named."""
    if isinstance(name, dict):
        if name.get("is_proper_named") is True:
            return False
        if name.get("is_proper_named") is False:
            return True
        name = name.get("name") or name.get("base_name") or ""
    if not name or not isinstance(name, str):
        return True

    try:
        from content.namegen.enemy_names import is_generic_enemy_name_v2

        if is_generic_enemy_name_v2(name):
            return True
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    clean = re.sub(r'\s+(?:#?\d+|[A-Z])$', '', name.strip()).lower()
    words = clean.split()

    for pool in SCENARIO_ENEMIES.values():
        for item in pool:
            if clean == item[0].lower() or item[0].lower() in clean:
                return True

    if any(w in GENERIC_ENEMY_KEYWORDS for w in words):
        return True

    return False


def disambiguate_enemy_list(enemies: list) -> list:
    """Ensures unique named characters are never duplicated, while multiple generic enemies
    of the same type receive clean numbered suffixes (e.g. 'Mountain Raider #1', 'Mountain Raider #2')."""
    if not isinstance(enemies, list):
        return []

    def get_base_name(n: str) -> str:
        return re.sub(r'\s+(?:#?\d+|[A-Z])$', '', str(n).strip())

    name_counts = {}
    for raw_m in enemies:
        if not isinstance(raw_m, dict) or not raw_m.get("name"):
            continue
        base = get_base_name(raw_m["name"])
        name_counts[base.lower()] = name_counts.get(base.lower(), 0) + 1

    cleaned = []
    seen_unique_names = set()
    type_indices = {}

    for raw_m in enemies:
        if not isinstance(raw_m, dict) or not raw_m.get("name"):
            continue
        m = dict(raw_m)
        raw_name = m["name"]
        base = get_base_name(raw_name)
        base_lower = base.lower()

        is_generic = is_generic_enemy_name(m if "is_proper_named" in m else base)

        if not is_generic:
            if base_lower in seen_unique_names:
                continue
            seen_unique_names.add(base_lower)
            m["name"] = base
            cleaned.append(m)
        else:
            type_indices[base_lower] = type_indices.get(base_lower, 0) + 1
            if name_counts[base_lower] > 1:
                idx = type_indices[base_lower]
                m["name"] = f"{base} #{idx}"
            else:
                m["name"] = base
            cleaned.append(m)

    return cleaned


def build_enemy_stat_sheet(
    level: int,
    archetype_name: str = None,
    custom_primary: list = None,
    custom_forbidden: list = None,
    exact_extra_points: int = None,
    role_tier: str = "standard",
) -> dict:
    return build_combatant_stat_sheet(
        level=level,
        archetype_name=archetype_name,
        role_tier=role_tier,
        custom_primary=custom_primary,
        custom_forbidden=custom_forbidden,
        exact_extra_points=exact_extra_points,
    )

build_monster_stat_sheet = build_enemy_stat_sheet

def build_companion_stat_sheet(level: int, archetype_name: str = None) -> dict:
    return build_combatant_stat_sheet(
        level=level,
        archetype_name=archetype_name,
        role_tier="companion",
    )

# =====================================================================
# AFFIX ENGINE & DYNAMIC TAXONOMY (Phase 1)
# =====================================================================

AFFIX_REGISTRY = {
    "Volatile": {
        "type": "prefix",
        "allowed_essences": ["arcane", "alchemical", "energy", "irradiated", "cybernetic", "clockwork"],
        "forbidden_categories": ["water_elemental", "ice_beast"],
        "forbidden_weaknesses": ["fire"],
        "grants_resistances": ["fire", "explosive"],
        "grants_weaknesses": ["ice"]
    },
    "Overclocked": {
        "type": "prefix",
        "allowed_categories": ["robot", "android", "construct", "cyborg"],
        "allowed_essences": ["technological", "cybernetic", "clockwork", "steam_powered", "pneumatic"],
        "grants_resistances": ["shock"],
        "grants_weaknesses": ["acid"]
    },
    "Vampiric": {
        "type": "prefix",
        "allowed_forms": ["corporeal", "swarm"],
        "forbidden_categories": ["robot", "android", "construct", "golem"],
        "grants_resistances": ["dark", "poison"],
        "grants_weaknesses": ["holy", "fire"]
    },
    "Phasing": {
        "type": "prefix",
        "allowed_essences": ["arcane", "occult", "technological", "psionic"],
        "grants_resistances": ["physical", "slashing", "bludgeoning", "stabbing"],
        "grants_weaknesses": ["magical", "energy", "shock"]
    },
    "Corrosive": {
        "type": "prefix",
        "allowed_categories": ["mutant", "beast", "aberration", "alien"],
        "allowed_essences": ["biological", "irradiated", "alchemical"],
        "grants_resistances": ["acid", "poison"],
        "grants_weaknesses": ["fire"]
    },
    "Grounded": {
        "type": "prefix",
        "allowed_categories": ["construct", "golem", "beast", "mutant"],
        "allowed_forms": ["corporeal"],
        "grants_resistances": ["earth", "shock"],
        "grants_weaknesses": ["water"]
    },
    "Hydro-Shielded": {
        "type": "prefix",
        "allowed_categories": ["robot", "construct", "android"],
        "allowed_forms": ["corporeal"],
        "allowed_essences": ["alchemical", "steam_powered", "technological"],
        "grants_resistances": ["fire", "water"],
        "grants_weaknesses": ["shock", "ice"]
    },
    "Tempest-Wreathed": {
        "type": "prefix",
        "allowed_categories": ["beast", "humanoid", "demon"],
        "allowed_forms": ["corporeal"],
        "allowed_essences": ["arcane", "primal", "occult"],
        "grants_resistances": ["wind", "ranged"],
        "grants_weaknesses": ["earth"]
    }
}

def derive_taxonomy_weaknesses(categories: list, form: str, essence: str) -> tuple[list, list, list]:
    """Returns (resistances, weaknesses, immunities) based on taxonomy tags."""
    resistances, weaknesses, immunities = [], [], []
    
    if form in ("incorporeal", "ethereal"):
        immunities.extend(["bleed", "poison"])
        resistances.extend(["physical", "slashing", "bludgeoning", "stabbing"])
        weaknesses.extend(["magical", "energy", "holy"])
    elif form == "swarm":
        resistances.extend(["stabbing", "ballistic", "piercing"])
        weaknesses.extend(["fire", "explosive", "aoe"])
        
    for cat in categories:
        if cat in ("construct", "robot", "golem", "android"):
            immunities.extend(["poison", "bleed", "mental"])
            weaknesses.extend(["shock", "acid", "water"])
            resistances.extend(["slashing", "piercing", "stabbing", "wind"])
        elif cat in ("undead", "demon"):
            immunities.extend(["poison", "dark"])
            weaknesses.extend(["holy", "fire"])
            resistances.extend(["cold"])
        elif cat in ("beast", "mutant"):
            weaknesses.extend(["fire"])
            resistances.extend(["earth"])
        elif cat in ("plant",):
            weaknesses.extend(["fire", "slashing"])
            resistances.extend(["water", "earth", "bludgeoning"])
        elif cat in ("aquatic", "marine"):
            weaknesses.extend(["shock", "ice"])
            resistances.extend(["water", "fire"])
        elif cat == "cognitohazard":
            resistances.extend(["physical", "ballistic"])
            weaknesses.extend(["holy", "shock", "magical"])
        elif cat == "spatial_warp":
            resistances.extend(["ranged", "ballistic", "wind"])
            weaknesses.extend(["earth", "ice", "holy"])
        elif cat == "bio_aberration":
            resistances.extend(["poison", "bludgeoning"])
            weaknesses.extend(["fire", "slashing"])
        elif cat == "cursed_relic":
            immunities.extend(["poison", "bleed"])
            resistances.extend(["slashing", "piercing"])
            weaknesses.extend(["holy", "bludgeoning", "shock"])
        elif cat == "spectral_echo":
            immunities.extend(["bleed", "poison"])
            resistances.extend(["physical", "slashing"])
            weaknesses.extend(["holy", "fire", "magical"])
            
    if essence in ("technological", "cybernetic"):
        weaknesses.extend(["shock"])
    elif essence in ("irradiated", "chem_fueled"):
        resistances.extend(["poison", "acid"])
        
    return list(set(resistances)), list(set(weaknesses)), list(set(immunities))

def roll_enemy_affixes(tier_rank: int, categories: list, form: str, essence: str, base_weaknesses: list) -> list:
    if tier_rank <= 2:
        return []
    
    num_affixes = 1 if tier_rank == 3 else (2 if tier_rank >= 4 else 0)
    valid_affixes = []
    
    for affix_name, affix_data in AFFIX_REGISTRY.items():
        if affix_data.get("allowed_essences") and essence not in affix_data["allowed_essences"]:
            continue
        if affix_data.get("allowed_forms") and form not in affix_data["allowed_forms"]:
            continue
        if affix_data.get("allowed_categories") and not any(c in affix_data["allowed_categories"] for c in categories):
            continue
        if affix_data.get("forbidden_categories") and any(c in affix_data["forbidden_categories"] for c in categories):
            continue
        if affix_data.get("forbidden_weaknesses") and any(w in affix_data["forbidden_weaknesses"] for w in base_weaknesses):
            continue
            
        valid_affixes.append(affix_name)
        
    if not valid_affixes:
        return []
        
    random.shuffle(valid_affixes)
    return valid_affixes[:num_affixes]

# =====================================================================
# ENCOUNTER GENERATION & TIER SCALING
# =====================================================================

def roll_encounter_difficulty() -> tuple[int, float]:
    roll = random.random()
    if roll < 0.40:
        return random.randint(-3, -2), 0.75
    elif roll < 0.95:
        return random.randint(-1, 1), 1.0
    else:
        return random.randint(3, 5), 2.25


def infer_taxonomy_from_archetype(archetype: str, scenario: str = "fantasy") -> tuple[list, str, str]:
    """Infers fallback category, form, and essence when custom enemies lack explicit templates."""
    arch = (archetype or "").strip()
    scen = (scenario or "fantasy").lower()

    if arch in ("Security Drone", "Heavy Mech", "Heavy Borg"):
        return ["construct", "robot"], "corporeal", "technological"
    if arch == "Cognitohazard Caster":
        return ["aberration", "incorporeal", "cognitohazard", "spectral_echo"], "incorporeal", "psionic"
    if arch == "Spatial Stalker":
        return ["aberration", "spatial_warp"], "corporeal", "eldritch"
    if arch == "Bio-Horror Brute":
        return ["aberration", "demon", "bio_aberration"], "corporeal", "biological"
    if arch == "Cursed Construct":
        return ["construct", "cursed_relic"], "corporeal", "occult"
    if arch in ("Netrunner Spec-Op", "Chrome Cyberhound"):
        return ["humanoid" if "Netrunner" in arch else "beast", "cybernetic"], "corporeal", "cybernetic"
    if arch in ("Corporate Operative", "Campus Bully", "Rival Debater", "Hall Monitor", "Gossip Monger", "Scrap-Scavenger"):
        return ["humanoid"], "corporeal", "mundane"
    if arch in ("Psionic Alien",):
        return ["alien"], "corporeal", "psionic"
    if arch in ("Rad-Mutant", "Toxic Abomination"):
        return ["mutant", "abomination"], "corporeal", "irradiated"
    if arch in ("Feral Beast",):
        return ["beast"], "corporeal", "mundane"
    if arch in ("Void Swarm",):
        return ["voidborn"], "swarm", "eldritch"
    if arch in ("Caster",):
        return ["humanoid"], "corporeal", "arcane"
    if arch in ("Stalker", "Skirmisher", "Guardian", "Brute"):
        if scen in ("scifi", "cyberpunk"):
            return ["humanoid"], "corporeal", "cybernetic"
        elif scen in ("steampunk",):
            return ["construct", "automaton"] if "mech" in arch.lower() else ["humanoid"], "corporeal", "clockwork"
        elif scen in ("dark_fantasy",):
            return ["undead"], "corporeal", "occult"
        else:
            return ["humanoid"], "corporeal", "mundane"

    return ["humanoid"], "corporeal", "mundane"


CANONICAL_INTENT_CODES = {
    "heavy": [
        "winding up a heavy swing", "preparing a devastating crush",
        "overcharging weapons", "lashing out with mutated tendrils",
        "heavy", "crush", "overcharging", "tendrils"
    ],
    "magic": [
        "channeling a massive spell", "drawing arcane energy",
        "preparing a burst", "broadcasting a cognitohazardous frequency",
        "spell", "arcane", "burst", "cognitohazardous", "channeling", "magic"
    ],
    "ambush": [
        "preparing to ambush", "fading into shadows", "targeting the weak",
        "folding spatial vectors for a blink-strike", "ambush", "shadows",
        "blink-strike", "spatial vectors"
    ],
    "defensive": [
        "assuming a defensive posture", "shielding allies", "preparing a counter",
        "hardening its cursed exterior", "defensive", "shielding", "counter",
        "hardening", "analyzing targets", "shifting stance"
    ],
    "swarm": [
        "preparing to swarm", "multiplying rapidly", "swarm", "multiplying"
    ],
    "basic": [
        "preparing next strike", "basic strike", "attacking"
    ]
}


def get_intent_code(intent_label: str) -> str:
    """Deterministically extracts canonical intent_code token from an intent label."""
    if not intent_label:
        return "basic"
    lbl = str(intent_label).lower().strip()
    for code, keywords in CANONICAL_INTENT_CODES.items():
        if any(kw in lbl for kw in keywords):
            return code
    return "basic"


def roll_enemy_intent(archetype: str) -> str:
    """Generates an initial or round-based telegraphed combat intent based on archetype."""
    arch = (archetype or "Brute").strip()
    intents = ["Preparing next strike", "Analyzing targets", "Shifting stance"]
    if arch in ("Stalker", "Assassin", "Dark Elf Assassin", "Spatial Stalker"):
        intents = ["Preparing to Ambush", "Fading into shadows", "Targeting the weak", "Folding spatial vectors for a blink-strike"]
    elif arch in ("Caster", "Psionic Alien", "Netrunner Spec-Op", "Cognitohazard Caster"):
        intents = ["Channeling a massive spell", "Drawing arcane energy", "Preparing a burst", "Broadcasting a cognitohazardous frequency"]
    elif arch in ("Brute", "Heavy Mech", "Heavy Borg", "Bio-Horror Brute"):
        intents = ["Winding up a heavy swing", "Preparing a devastating crush", "Overcharging weapons", "Lashing out with mutated tendrils"]
    elif arch in ("Guardian", "Corrupted Treant", "Cursed Construct"):
        intents = ["Assuming a defensive posture", "Shielding allies", "Preparing a counter", "Hardening its cursed exterior"]
    elif arch == "Void Swarm":
        intents = ["Preparing to swarm", "Multiplying rapidly"]
    return random.choice(intents)


def _resolve_enemy_seasonal_inputs(
    *,
    session_id: Optional[int] = None,
    season: Optional[str] = None,
    weather_archetype: Optional[str] = None,
    active_festival_ids: Optional[Sequence[str]] = None,
) -> Tuple[Optional[str], str, Tuple[str, ...]]:
    if season is not None and str(season).strip():
        return (
            str(season).strip().lower(),
            str(weather_archetype or "clear").strip().lower() or "clear",
            tuple(str(f).strip() for f in (active_festival_ids or ()) if str(f).strip()),
        )
    if not session_id:
        return None, "clear", ()
    try:
        import db
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import normalize_season_length, resolve_current_weather

        sess = db.get_session_meta(int(session_id)) or db.get_session(int(session_id))
        if not isinstance(sess, dict) or not sess:
            return None, "clear", ()
        f_ctx = resolve_session_festival_context(int(session_id), session=sess, include_birthdays=False)
        if f_ctx.get("is_temporal_stasis"):
            return None, "clear", ()
        cal_date = f_ctx.get("calendar_date") or {}
        eff_season = str(cal_date.get("season") or "spring").strip().lower()
        bundle = f_ctx.get("festival_bundle") or {}
        eff_fests = tuple(
            str(ev["id"]).strip()
            for ev in (bundle.get("all_events") or ())
            if isinstance(ev, dict) and ev.get("id") and not ev.get("is_masked_omen")
        )
        eff_w = weather_archetype
        if not eff_w:
            from mechanics.world.calendar import is_scene_sheltered_or_indoor

            curr_nid = str(sess.get("current_node_id") or "").strip()
            curr_node = db.get_world_node(int(session_id), curr_nid) if curr_nid else None
            if is_scene_sheltered_or_indoor(
                sess,
                current_node=curr_node,
                location=str(sess.get("current_location") or sess.get("location") or ""),
            ):
                eff_w = "clear"
            else:
                w_res = resolve_current_weather(
                    int(session_id),
                    int(sess.get("current_day") or 1),
                    int(480 if sess.get("current_minute") is None else sess.get("current_minute")),
                    season_length=normalize_season_length(sess.get("season_length")),
                    calendar_state=sess.get("calendar_state") or sess.get("calendar_state_json"),
                    scenario_key=str(sess.get("scenario") or "fantasy"),
                )
                eff_w = str(((w_res.get("active") if isinstance(w_res.get("active"), dict) else {}) or {}).get("archetype") or "clear")
        return eff_season, str(eff_w or "clear").strip().lower(), eff_fests
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None, "clear", ()


def _pick_weighted_enemy_template(
    pool: List[Dict[str, Any]],
    *,
    scenario_lower: str,
    eff_season: Optional[str],
    eff_weather_arch: str,
) -> Dict[str, Any]:
    if not eff_season or not pool:
        return random.choice(pool)
    from mechanics.world.calendar import compute_enemy_seasonal_weight

    weights = [
        compute_enemy_seasonal_weight(
            tmpl,
            season=eff_season,
            weather_archetype=eff_weather_arch,
            scenario_family=scenario_lower,
        )
        for tmpl in pool
    ]
    return random.choices(pool, weights=weights, k=1)[0]


def _compute_threat_gap_tier(enemy_level: int, player_level: Optional[int]) -> Optional[str]:
    if player_level is None:
        return None
    diff = int(enemy_level or 1) - int(player_level or 1)
    if diff >= 8:
        return "overwhelming"
    if diff >= 4:
        return "formidable"
    return None


def _is_npc_companion_member(member: Any) -> bool:
    if not isinstance(member, dict):
        return False
    if member.get("_is_party_npc") or member.get("is_summon") or member.get("is_autonomous_construct"):
        return True
    e_type = str(member.get("entity_type") or "").strip().lower()
    return e_type in ("companion", "party_npc", "construct", "summon")


def generate_scenario_enemy(scenario: str, location: str, chapter: int, custom_name: str = None,
                            custom_archetype: str = None, custom_primary: list = None, custom_forbidden: list = None,
                            exact_tier: int = None, exact_extra_points: int = None,
                            exact_level: int = None,
                            language: str = "en",
                            current_minute: int = 1200,
                            season: Optional[str] = None,
                            weather_archetype: Optional[str] = None,
                            session_id: Optional[int] = None,
                            active_festival_ids: Optional[Sequence[str]] = None,
                            player_level: Optional[int] = None) -> dict:
    from mechanics.enemies.packs import generate_enemy as _generate_unified_enemy

    scenario_lower = _resolve_enemy_scenario_key(scenario)
    eff_season, eff_weather_arch, eff_fests = _resolve_enemy_seasonal_inputs(
        session_id=session_id,
        season=season,
        weather_archetype=weather_archetype,
        active_festival_ids=active_festival_ids,
    )

    is_anom_scen = scenario_lower == "anomalous_incursions"
    _anom_human_op_tokens = (
        "cult",
        "syndicate",
        "operative",
        "hunter",
        "mercenary",
        "enforcer",
        "zealot",
        "smuggler",
        "scribe",
        "netrunner",
        "exorcist",
        "arsonist",
        "contractor",
        "fanatic",
    )
    if is_anom_scen:
        name_check = str(custom_name or "").strip().lower()
        arch_check = str(custom_archetype or "").strip()
        is_explicit_human_op = bool(
            name_check and any(k in name_check for k in _anom_human_op_tokens)
        ) or (arch_check == "Corporate Operative")
    else:
        is_explicit_human_op = False

    if not is_anom_scen or is_explicit_human_op:
        enemy_dict = _generate_unified_enemy(
            scenario_lower,
            location=str(location or ""),
            biome=str(location or ""),
            chapter=max(1, int(chapter or 1)),
            exact_level=exact_level,
            exact_tier=exact_tier,
            custom_name=custom_name,
            custom_archetype=str(custom_archetype or ""),
            language=language,
            player_level=player_level,
            current_minute=current_minute,
            weather=str(eff_weather_arch or ""),
            season=str(eff_season or ""),
        )
        if custom_primary or custom_forbidden or exact_extra_points is not None:
            role_tier = TIER_RANK_TO_ROLE.get(int(enemy_dict.get("tier_rank", 2) or 2), "standard")
            stat_sheet = build_enemy_stat_sheet(
                int(enemy_dict.get("level", 1) or 1),
                str(enemy_dict.get("archetype") or "Brute"),
                custom_primary,
                custom_forbidden,
                exact_extra_points=exact_extra_points,
                role_tier=role_tier,
            )
            base_hp, max_mp = compute_role_vitals(
                int(enemy_dict.get("level", 1) or 1),
                stat_sheet,
                role_tier=role_tier,
                is_mundane=is_mundane_combat_scenario(scenario_lower),
            )
            enemy_dict["stats"] = stat_sheet
            enemy_dict["max_hp"] = max(40, int(round(base_hp)))
            enemy_dict["hp"] = enemy_dict["max_hp"]
            enemy_dict["max_mp"] = max_mp
            enemy_dict["mp"] = max_mp
        if is_explicit_human_op:
            from mechanics.world.anomalies.anomaly_engine import ANOMALOUS_ELEMENTS

            elem_pick = random.choice(list(ANOMALOUS_ELEMENTS))
            enemy_dict["is_human_operative"] = True
            enemy_dict["physicality"] = "corporeal"
            enemy_dict["sapience"] = "sapient"
            enemy_dict["equipped_anomalous_element"] = elem_pick
            enemy_dict["element"] = elem_pick
        if not enemy_dict.get("combat_loadout"):
            ensure_combatant_loadout(enemy_dict, scenario_key=scenario_lower)
        return enemy_dict

    # Anomalous Incursions supernatural blueprint path (unified base enemy + blueprint overlay).
    template = None
    if custom_name:
        name = custom_name
        arch_name = custom_archetype or "Brute"
        for pool in SCENARIO_ENEMY_TEMPLATES.values():
            for t in pool:
                if t["name"].lower() == name.lower():
                    template = t
                    break
            if template:
                break
    else:
        pool = SCENARIO_ENEMY_TEMPLATES.get(scenario_lower, SCENARIO_ENEMY_TEMPLATES["fantasy"])
        template = _pick_weighted_enemy_template(
            pool,
            scenario_lower=scenario_lower,
            eff_season=eff_season,
            eff_weather_arch=eff_weather_arch,
        )
        name, arch_name = template["name"], template["archetype"]
        try:
            from content import namegen

            anom_tags = [c for c in (template.get("category") or []) if c in ("cognitohazard", "spatial_warp", "bio_aberration", "cursed_relic", "spectral_echo")]
            cat_tag = anom_tags[0] if anom_tags else "spatial_warp"
            name = namegen.generate_anomalous_entity_name(category_tag=cat_tag)
        except Exception:
            pass

    if custom_archetype:
        arch_name = custom_archetype

    if template:
        category = template["category"]
        form = template["form"]
        essence = template["essence"]
    else:
        category, form, essence = infer_taxonomy_from_archetype(arch_name, scenario_lower)

    level = max(1, int(exact_level)) if exact_level is not None else max(1, chapter + random.randint(0, 1))
    if exact_tier is not None:
        tier_rank = exact_tier
    else:
        roll = random.random()
        if roll < 0.05:
            tier_rank = 4
        elif roll < 0.20:
            tier_rank = 3
        elif roll < 0.60:
            tier_rank = 2
        else:
            tier_rank = 1

    enemy_dict = _generate_unified_enemy(
        scenario_lower,
        location=str(location or ""),
        biome=str(location or ""),
        chapter=max(1, int(chapter or 1)),
        exact_level=level,
        exact_tier=tier_rank,
        custom_name=name,
        custom_archetype=arch_name,
        language=language,
        player_level=player_level,
        current_minute=current_minute,
        weather=str(eff_weather_arch or ""),
        season=str(eff_season or ""),
    )
    enemy_dict["category"] = list(category)
    enemy_dict["categories"] = list(category)
    enemy_dict["form"] = form
    enemy_dict["essence"] = essence
    if custom_primary or custom_forbidden or exact_extra_points is not None:
        role_tier = TIER_RANK_TO_ROLE.get(int(tier_rank or 2), "standard")
        enemy_dict["stats"] = build_enemy_stat_sheet(
            level, arch_name, custom_primary, custom_forbidden, exact_extra_points=exact_extra_points, role_tier=role_tier
        )
    name_low = str(custom_name or name or "").lower()
    is_human_op = (
        any(k in name_low for k in _anom_human_op_tokens)
        or (arch_name in ("Corporate Operative",) and "aberration" not in (category or []))
    )
    if is_human_op:
        from mechanics.world.anomalies.anomaly_engine import ANOMALOUS_ELEMENTS

        elem_pick = random.choice(list(ANOMALOUS_ELEMENTS))
        enemy_dict["is_human_operative"] = True
        enemy_dict["physicality"] = "corporeal"
        enemy_dict["sapience"] = "sapient"
        enemy_dict["equipped_anomalous_element"] = elem_pick
        enemy_dict["element"] = elem_pick
    else:
        try:
            from mechanics.world.anomalies.anomaly_engine import (
                generate_anomaly_blueprint,
                instantiate_enemy_from_blueprint,
            )

            pool_names = {str(t.get("name", "")).lower() for t in SCENARIO_ENEMY_TEMPLATES.get("anomalous_incursions", [])}
            preserve_custom = bool(custom_name and str(custom_name).strip().lower() not in pool_names)
            bp = generate_anomaly_blueprint(
                location_str=str(location or ""),
                current_minute=current_minute,
                disposition="hostile",
                tier_rank=tier_rank,
                scen_key=str(scenario or "anomalous_incursions"),
                force_procedural=preserve_custom,
                session_id=session_id,
                season=eff_season,
                weather_archetype=eff_weather_arch,
                active_festival_ids=eff_fests,
                seed_key=f"wild:{tier_rank}:{enemy_dict['name']}:{random.getrandbits(32)}",
            )
            if preserve_custom:
                bp["name"] = enemy_dict["name"]
                bp["canonical_name"] = enemy_dict["name"]
                bp["entity_name"] = enemy_dict["name"]
                bp["codex_id"] = ""
                bp["is_canonical_folklore"] = False
            enemy_dict = instantiate_enemy_from_blueprint(
                bp,
                level=level,
                tier_rank=tier_rank,
                base_enemy=enemy_dict,
                scenario=scenario_lower,
                language=language,
            )
        except Exception:
            pass

    if not enemy_dict.get("combat_loadout"):
        ensure_combatant_loadout(enemy_dict, scenario_key=scenario_lower)
    return enemy_dict

generate_scenario_monster = generate_scenario_enemy


def generate_balanced_encounter(
    party_members: list,
    scenario: str,
    location: str,
    chapter: int,
    language: str = "en",
    current_minute: int = 1200,
    season: Optional[str] = None,
    weather_archetype: Optional[str] = None,
    session_id: Optional[int] = None,
    active_festival_ids: Optional[Sequence[str]] = None,
    exact_extra_points: Optional[int] = None,
) -> tuple[list, float]:
    if not party_members:
        party_members = [{"level": 1, "str_": 2, "per_": 2, "end_": 2, "cha": 1, "int_": 2, "agi": 2, "luk": 1}]

    unwrapped_members: List[Dict[str, Any]] = []
    for p in party_members:
        p_obj = p[0] if isinstance(p, (tuple, list)) and p else p
        if isinstance(p_obj, dict):
            unwrapped_members.append(p_obj)
    if not unwrapped_members:
        unwrapped_members = [{"level": 1, "str_": 2, "per_": 2, "end_": 2, "cha": 1, "int_": 2, "agi": 2, "luk": 1}]

    human_members = [p for p in unwrapped_members if not _is_npc_companion_member(p)]
    level_basis = human_members if human_members else unwrapped_members
    party_avg_level = max(
        1,
        int(round(sum(max(1, int(p.get("level", 1) or 1)) for p in level_basis) / len(level_basis))),
    )

    level_modifier, xp_multiplier = roll_encounter_difficulty()

    party_size = len(unwrapped_members)
    roll = random.random()
    if party_size == 1:
        if roll < 0.35: count = 1
        elif roll < 0.70: count = 2
        elif roll < 0.90: count = 3
        else: count = 4
    elif party_size == 2:
        if roll < 0.20: count = 1
        elif roll < 0.60: count = 2
        elif roll < 0.90: count = 3
        else: count = 4
    else:
        if roll < 0.15: count = 2
        elif roll < 0.60: count = 3
        else: count = 4

    scenario_lower = _resolve_enemy_scenario_key(scenario)
    eff_season_enc, eff_weather_enc, eff_fests_enc = _resolve_enemy_seasonal_inputs(
        session_id=session_id,
        season=season,
        weather_archetype=weather_archetype,
        active_festival_ids=active_festival_ids,
    )
    if scenario_lower != "anomalous_incursions" and exact_extra_points is None and count >= 2:
        from mechanics.enemies.packs import generate_coordinated_pack

        target_lvl = compute_encounter_target_level(
            party_avg_level,
            chapter,
            tier_rank=2,
            level_modifier=level_modifier,
        )
        pack = generate_coordinated_pack(
            scenario_lower,
            biome=str(location or ""),
            party_level=target_lvl,
            party_size=party_size,
            chapter=chapter,
            language=language,
            current_minute=current_minute,
            weather=str(eff_weather_enc or ""),
            season=str(eff_season_enc or ""),
        )
        pack = pack[:max(2, count)]
        for foe in pack:
            foe["xp_multiplier"] = xp_multiplier
            foe["threat_gap_tier"] = _compute_threat_gap_tier(int(foe.get("level", target_lvl) or target_lvl), party_avg_level)
        return disambiguate_enemy_list(pack), xp_multiplier

    pool = SCENARIO_ENEMY_TEMPLATES.get(scenario_lower, SCENARIO_ENEMY_TEMPLATES["fantasy"])
    enemies = []

    for i in range(count):
        template = _pick_weighted_enemy_template(
            pool,
            scenario_lower=scenario_lower,
            eff_season=eff_season_enc,
            eff_weather_arch=eff_weather_enc,
        )

        base_name = template["name"]
        arch_name = template["archetype"]
        category = template["category"]

        if count == 1: tier_rank = 3
        elif count == 2: tier_rank = 2
        elif count >= 3 and i == 0: tier_rank = 3
        else: tier_rank = 1

        enemy_level = compute_encounter_target_level(
            party_avg_level,
            chapter,
            tier_rank=tier_rank,
            level_modifier=level_modifier,
        )
        if tier_rank == 3 and enemy_level >= 18:
            tier_rank = 4

        e_obj = generate_scenario_enemy(
            scenario=scenario_lower, location=location, chapter=chapter,
            custom_name=base_name, custom_archetype=arch_name,
            exact_tier=tier_rank,
            exact_extra_points=exact_extra_points,
            exact_level=enemy_level,
            language=language,
            current_minute=current_minute,
            season=eff_season_enc,
            weather_archetype=eff_weather_enc,
            session_id=session_id,
            active_festival_ids=eff_fests_enc,
            player_level=party_avg_level,
        )
        if scenario_lower == "anomalous_incursions" and not e_obj.get("anomaly_blueprint") and not e_obj.get("is_human_operative"):
            try:
                from content import namegen
                anom_tags = [c for c in (category or []) if c in ("cognitohazard", "spatial_warp", "bio_aberration", "cursed_relic", "spectral_echo")]
                cat_tag = anom_tags[0] if anom_tags else "spatial_warp"
                e_obj["name"] = namegen.generate_anomalous_entity_name(category_tag=cat_tag)
            except Exception:
                pass
        
        # Fix name disambiguation 
        final_base = e_obj["name"]
        idx = 1
        while any(m["name"] == final_base for m in enemies):
            idx += 1
            final_base = f"{e_obj['name']} #{idx}"
        e_obj["name"] = final_base
        
        if count >= 2:
            pack_hp_mult = 0.88 if count == 2 else 0.75
            scaled_hp = max(25, int(round(int(e_obj.get("max_hp") or 50) * pack_hp_mult)))
            e_obj["max_hp"] = scaled_hp
            e_obj["hp"] = scaled_hp
        e_obj["xp_multiplier"] = xp_multiplier
        e_obj["threat_gap_tier"] = _compute_threat_gap_tier(enemy_level, party_avg_level)
        enemies.append(e_obj)

    return enemies, xp_multiplier


def resolve_party_member_actions(companions: list, enemies: list) -> str:
    if not companions: return ""
    instructions = []
    for comp in companions:
        name = comp.get("name", "Companion")
        arch = comp.get("archetype", "Companion")
        instructions.append(f"- {name} ({arch}): Automatically takes an appropriate tactical action to assist the player (e.g. attacking, defending, or supporting).")
    return "\n".join(instructions)



