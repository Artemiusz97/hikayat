from __future__ import annotations

"""Pure Layer-2 deterministic intrinsic NPC profile generator and 3-stage Fog-of-War.

Belongs here:
- Fixed world-intrinsic NPC Level (`1-50`) and Core Attributes (`1-10`) derived
  deterministically from `sha256(f"{world_seed}:{npc_id}")` across 4 world signals.
- Balanced stat budget allocation across role archetypes, age/longevity, craft/secret
  depth, trait micro-nudges, and ~5% prodigy outliers.
- Hidden-awakened cover masking and 3-stage Dossier Fog-of-War visibility resolver.

Does not belong here: SQLite access (`db/`), turn orchestration (`services/`),
API delivery (`api/`), `content.character_data`, or `mechanics/characters/rosters/`.
"""

from functools import lru_cache
import hashlib
import random
import re
from typing import Any, Collection, Mapping, Sequence

from .apex import build_qualitative_actor_cue
from .constants import (
    ATTRIBUTE_GROUPS,
    BASE_STAT_VALUE,
    CORE_ATTRIBUTES,
    MAX_LEVEL,
    MAX_STAT_VALUE,
    ROLE_VITAL_SCALARS,
)

_DEFAULT_LONG_LIVED_RACE_TOKENS: tuple[str, ...] = (
    "elf",
    "dark_elf",
    "drow",
    "angel",
    "orang_bunian",
    "bunian",
    "kitsune",
    "dragon",
    "vampire",
    "demon",
    "fae",
    "fairy",
    "spirit",
    "immortal",
    "ghoul",
    "al_ghul",
)

_LEVEL_STATURE_BANDS: tuple[tuple[int, str], ...] = (
    (3, "Untested"),
    (8, "Seasoned"),
    (14, "Veteran"),
    (24, "Formidable"),
    (39, "Legendary"),
    (999, "Mythic"),
)

_DIGIT_RE = re.compile(r"\d+")
_JSON_TAG_RE = re.compile(r"\[[A-Z0-9_]*JSON\]", re.IGNORECASE)

_ARCHETYPE_WEIGHTS: dict[str, dict[str, float]] = {
    "academic_leader": {"STR": 0.30, "PER": 3.60, "END": 0.60, "CHA": 4.00, "INT": 4.20, "AGI": 0.35, "LUK": 0.90},
    "academic_staff": {"STR": 0.40, "PER": 3.10, "END": 0.80, "CHA": 3.00, "INT": 3.80, "AGI": 0.50, "LUK": 0.90},
    "investigator": {"STR": 0.90, "PER": 3.80, "END": 1.30, "CHA": 1.80, "INT": 3.40, "AGI": 1.70, "LUK": 1.10},
    "martial_enforcer": {"STR": 3.40, "PER": 1.80, "END": 3.30, "CHA": 1.10, "INT": 0.90, "AGI": 2.70, "LUK": 1.00},
    "social_broker": {"STR": 0.50, "PER": 2.70, "END": 0.90, "CHA": 4.00, "INT": 2.60, "AGI": 0.80, "LUK": 1.80},
    "stealth_rogue": {"STR": 1.20, "PER": 2.90, "END": 1.10, "CHA": 1.40, "INT": 1.20, "AGI": 3.80, "LUK": 2.60},
    "arcane_scholar": {"STR": 0.40, "PER": 2.80, "END": 1.00, "CHA": 2.00, "INT": 4.20, "AGI": 0.80, "LUK": 1.30},
    "special_agent": {"STR": 2.00, "PER": 2.90, "END": 2.20, "CHA": 1.80, "INT": 2.50, "AGI": 2.80, "LUK": 1.30},
    "elder_sage": {"STR": 0.40, "PER": 3.20, "END": 0.90, "CHA": 3.10, "INT": 3.60, "AGI": 0.50, "LUK": 1.20},
    "balanced": {"STR": 1.30, "PER": 1.40, "END": 1.30, "CHA": 1.40, "INT": 1.40, "AGI": 1.30, "LUK": 1.20},
}

_TRAIT_STAT_NUDGES: dict[str, dict[str, int]] = {
    "cunning": {"INT": 1, "PER": 1},
    "strategic": {"INT": 1, "PER": 1},
    "scholarly": {"INT": 1, "END": -1},
    "methodical": {"INT": 1, "PER": 1},
    "perceptive": {"PER": 1},
    "perfectionist": {"INT": 1, "PER": 1},
    "shy": {"CHA": -1, "PER": 1},
    "reserved": {"CHA": -1, "PER": 1},
    "guarded": {"PER": 1, "END": 1},
    "stoic": {"END": 1},
    "athletic": {"STR": 1, "AGI": 1},
    "competitive": {"STR": 1, "AGI": 1},
    "delinquent": {"STR": 1, "AGI": 1, "INT": -1},
    "commanding": {"CHA": 1, "STR": 1},
    "diplomatic": {"CHA": 1, "INT": 1},
    "outgoing": {"CHA": 1},
    "warm": {"CHA": 1},
    "flirtatious": {"CHA": 1, "AGI": 1},
    "playful": {"CHA": 1, "LUK": 1},
    "mischievous": {"AGI": 1, "LUK": 1},
    "protective": {"END": 1, "STR": 1},
    "honorable": {"END": 1, "CHA": 1},
    "ambitious": {"CHA": 1, "INT": 1},
    "blunt": {"STR": 1, "CHA": -1},
    "cynical": {"PER": 1, "CHA": -1},
    "anxious": {"PER": 1, "END": -1},
    "hesitant": {"PER": 1, "CHA": -1},
    "eccentric": {"INT": 1, "LUK": 1},
    "diligent": {"END": 1, "INT": 1},
    "earnest": {"CHA": 1, "END": 1},
    "easygoing": {"LUK": 1, "CHA": 1},
    "devoted": {"END": 1, "CHA": 1},
    "idealistic": {"CHA": 1},
    "appreciative": {"CHA": 1},
}

_LEADER_ROLE_TOKENS: tuple[str, ...] = (
    "principal",
    "vice principal",
    "vice-principal",
    "headmaster",
    "headmistress",
    "dean",
    "guildmaster",
    "guild master",
    "syndicate boss",
    "crime boss",
    "director",
    "sovereign",
    "archmage",
    "arch-mage",
    "high priest",
    "mayor",
    "superintendent",
    "king",
    "queen",
    "emperor",
    "empress",
    "grandmaster",
    "grand master",
)

_FACULTY_DETECTIVE_TOKENS: tuple[str, ...] = (
    "faculty",
    "teacher",
    "professor",
    "instructor",
    "coach",
    "counselor",
    "librarian",
    "nurse",
    "doctor",
    "surgeon",
    "club president",
    "student council president",
    "council president",
    "detective",
    "investigator",
    "inspector",
    "captain",
    "commander",
    "warden",
    "sensei",
    "mentor",
)

_SENIOR_COP_TOKENS: tuple[str, ...] = (
    "beat cop",
    "police",
    "patrol",
    "cop",
    "sheriff",
    "security",
    "guard",
    "bouncer",
    "senior",
    "veteran",
    "operative",
    "mercenary",
    "knight",
    "soldier",
    "paladin",
    "assassin",
    "hunter",
    "enforcer",
    "bodyguard",
    "experienced merchant",
    "quartermaster",
)

_SKILLED_JUNIOR_TOKENS: tuple[str, ...] = (
    "sophomore",
    "junior",
    "clerk",
    "shopkeeper",
    "storekeeper",
    "merchant",
    "proprietor",
    "artisan",
    "blacksmith",
    "armorer",
    "apothecary",
    "pharmacist",
    "barista",
    "bartender",
    "barkeep",
    "vendor",
    "chef",
    "cook",
    "mechanic",
    "engineer",
    "medic",
    "paramedic",
    "journalist",
    "reporter",
    "courier",
    "priest",
    "shrine",
    "acolyte",
)

_CIVILIAN_SOCIAL_TOKENS: tuple[str, ...] = (
    "principal",
    "vice principal",
    "vice-principal",
    "headmaster",
    "headmistress",
    "dean",
    "faculty",
    "teacher",
    "professor",
    "instructor",
    "coach",
    "counselor",
    "librarian",
    "nurse",
    "doctor",
    "surgeon",
    "student",
    "freshman",
    "sophomore",
    "junior",
    "senior",
    "classmate",
    "pedestrian",
    "bystander",
    "civilian",
    "citizen",
    "resident",
    "neighbor",
    "clerk",
    "shopkeeper",
    "storekeeper",
    "merchant",
    "proprietor",
    "janitor",
    "custodian",
    "caretaker",
    "barista",
    "bartender",
    "chef",
    "cook",
    "villager",
    "child",
    "kid",
)

_COMBATANT_ROLE_TOKENS: tuple[str, ...] = (
    "guildmaster",
    "syndicate boss",
    "crime boss",
    "archmage",
    "knight",
    "paladin",
    "soldier",
    "mercenary",
    "assassin",
    "hunter",
    "bounty hunter",
    "warrior",
    "fighter",
    "mage",
    "wizard",
    "sorcerer",
    "bandit",
    "raider",
    "warden",
    "exorcist",
)

_CHILD_ROLE_TOKENS: tuple[str, ...] = (
    "child",
    "elementary",
    "middle school",
    "toddler",
    "kid",
)


def _seeded_rng(world_seed: int, npc_id: str, salt: str = "") -> random.Random:
    seed_str = f"{int(world_seed)}:{str(npc_id or '')}:{salt}"
    digest = hashlib.sha256(seed_str.encode("utf-8", errors="ignore")).digest()
    return random.Random(int.from_bytes(digest[:16], "big"))


def _resolve_stature_band(level: int) -> str:
    lvl = max(1, int(level or 1))
    for max_lvl, band in _LEVEL_STATURE_BANDS:
        if lvl <= max_lvl:
            return band
    return "Mythic"


@lru_cache(maxsize=64)
def _compile_token_pattern(tokens: tuple[str, ...]) -> re.Pattern[str]:
    parts: list[str] = []
    for raw_tok in tokens:
        tok = str(raw_tok or "").strip().lower()
        if not tok:
            continue
        words = tok.split()
        if len(words) > 1:
            parts.append(r"\b" + r"\s+".join(re.escape(word) for word in words) + r"\b")
        else:
            parts.append(r"\b" + re.escape(tok) + r"\b")
    if not parts:
        return re.compile(r"(?!)")
    return re.compile("|".join(parts))


def _has_any_token(text: str, tokens: Sequence[str]) -> bool:
    if not text or not tokens:
        return False
    pattern = _compile_token_pattern(tuple(tokens))
    return bool(pattern.search(text))


def _is_long_lived_race(race: str, long_lived_race_tokens: Collection[str] | None) -> bool:
    race_norm = str(race or "human").strip().lower().replace("-", "_").replace(" ", "_")
    if not race_norm:
        return False
    tokens = long_lived_race_tokens if long_lived_race_tokens is not None else _DEFAULT_LONG_LIVED_RACE_TOKENS
    for raw_tok in tokens:
        tok = str(raw_tok or "").strip().lower().replace("-", "_").replace(" ", "_")
        if tok and (tok == race_norm or tok in race_norm):
            return True
    return False


def _pick_archetype(
    role_low: str,
    *,
    is_elder_or_long_lived: bool,
    is_special_agent: bool,
    is_unique_proprietor: bool,
) -> str:
    if is_special_agent:
        if _has_any_token(role_low, ("mage", "ritual", "caster", "psion", "technomancer", "analyst")):
            return "arcane_scholar"
        if _has_any_token(role_low, ("sniper", "recon", "investigator", "scout")):
            return "investigator"
        if _has_any_token(role_low, ("vanguard", "breacher", "enforcer", "brawler", "knight")):
            return "martial_enforcer"
        return "special_agent"

    if _has_any_token(role_low, ("principal", "headmaster", "headmistress", "dean", "superintendent", "counselor")):
        return "academic_leader"
    if _has_any_token(role_low, ("faculty", "teacher", "professor", "librarian", "scholar", "honor student", "bookworm")):
        return "academic_staff"
    if _has_any_token(role_low, ("detective", "investigator", "inspector", "journalist", "reporter", "scout")):
        return "investigator"
    if _has_any_token(role_low, ("archmage", "mage", "wizard", "sorcerer", "occult", "priest", "doctor", "surgeon", "scientist", "hacker", "netrunner", "engineer")):
        return "arcane_scholar"
    if _has_any_token(role_low, ("assassin", "rogue", "thief", "smuggler", "stalker", "delinquent")):
        return "stealth_rogue"
    if _has_any_token(role_low, ("beat cop", "police", "cop", "patrol", "guard", "bouncer", "soldier", "knight", "paladin", "warrior", "athlete", "coach", "boxer", "mercenary")):
        return "martial_enforcer"
    if is_unique_proprietor or _has_any_token(
        role_low,
        ("merchant", "shopkeeper", "storekeeper", "proprietor", "mayor", "guildmaster", "fixer", "broker", "bartender", "barista", "council", "politician"),
    ):
        return "social_broker"
    if is_elder_or_long_lived:
        return "elder_sage"
    return "balanced"


def _resolve_role_tier(
    *,
    role_low: str,
    agent_tier: int,
    entity_type: str,
    is_hidden_awakened: bool,
    is_anomalous_entity: bool,
    scenario_low: str,
) -> str:
    if agent_tier >= 1 or is_hidden_awakened:
        return "special_agent"

    entity_norm = str(entity_type or "civilian").strip().lower()
    if entity_norm in ROLE_VITAL_SCALARS and entity_norm != "civilian":
        return entity_norm

    if is_anomalous_entity:
        if _has_any_token(role_low, ("sovereign", "boss", "director", "emperor", "queen", "king")):
            return "boss"
        if _has_any_token(role_low, _LEADER_ROLE_TOKENS):
            return "elite"
        return "standard"

    if _has_any_token(role_low, _CIVILIAN_SOCIAL_TOKENS):
        return "civilian"

    if _has_any_token(role_low, _COMBATANT_ROLE_TOKENS):
        if scenario_low in ("high_school_drama", "slice_of_life"):
            return "civilian"
        if _has_any_token(role_low, ("syndicate boss", "crime boss", "guildmaster", "archmage")):
            return "elite"
        return "standard"

    return "civilian"


def _compute_signal_a_range(
    *,
    role_low: str,
    grade_low: str,
    faction_rank: int,
    agent_tier: int,
    age_group_low: str,
    entity_norm: str,
    is_anomalous_entity: bool,
    is_folklore_local: bool,
) -> tuple[str, int, int]:
    """Return `(tier_band_name, min_lvl, max_lvl)` before Signal B/C/D adjustments."""
    if age_group_low == "child" or _has_any_token(role_low, _CHILD_ROLE_TOKENS):
        return ("child", 1, 3)

    if agent_tier >= 1:
        tier_ranges = {
            1: ("skilled_junior_t1", 5, 11),
            2: ("senior_cop_t2", 12, 18),
            3: ("faculty_detective_t3", 20, 28),
            4: ("leader_director_t4_5", 30, 38),
        }
        return tier_ranges.get(agent_tier, ("leader_director_t4_5", 34, 44))

    if entity_norm == "boss":
        return ("leader_director_t4_5", 34, 44)
    if entity_norm == "miniboss":
        return ("faculty_detective_t3", 24, 32)
    if entity_norm == "elite":
        return ("senior_cop_t2", 16, 24)
    if entity_norm == "special_agent":
        return ("senior_cop_t2", 12, 18)

    if _has_any_token(role_low, _LEADER_ROLE_TOKENS) or faction_rank >= 4:
        return ("leader_director_t4_5", 32, 42)

    if _has_any_token(role_low, _FACULTY_DETECTIVE_TOKENS) or faction_rank == 3:
        return ("faculty_detective_t3", 20, 27)

    if (
        _has_any_token(role_low, _SENIOR_COP_TOKENS)
        or grade_low == "senior"
        or faction_rank == 2
        or is_anomalous_entity
    ):
        return ("senior_cop_t2", 12, 18)

    if (
        _has_any_token(role_low, _SKILLED_JUNIOR_TOKENS)
        or grade_low in ("sophomore", "junior")
        or faction_rank == 1
        or is_folklore_local
    ):
        return ("skilled_junior_t1", 5, 10)

    return ("peer_freshman_pedestrian", 1, 5)


def compute_npc_stat_budget(level: int) -> int:
    """Return total attribute point budget for an NPC of `level` across all 7 stats."""
    lvl = max(1, int(level or 1))
    return 12 + round((lvl - 1) * 0.75)


def _allocate_stats_to_budget(
    *,
    budget: int,
    archetype: str,
    traits: Sequence[str],
    is_elder_or_long_lived: bool,
    prodigy_focus_stats: Sequence[str],
    rng: random.Random,
) -> dict[str, int]:
    """Distribute `budget` deterministically into `1..10` across `CORE_ATTRIBUTES`."""
    stats: dict[str, int] = {stat: BASE_STAT_VALUE for stat in CORE_ATTRIBUTES}
    base_weights = dict(_ARCHETYPE_WEIGHTS.get(archetype, _ARCHETYPE_WEIGHTS["balanced"]))

    if is_elder_or_long_lived:
        for mental_stat in ("INT", "PER", "CHA"):
            base_weights[mental_stat] += 1.60
        for phys_stat in ("STR", "AGI"):
            base_weights[phys_stat] = max(0.20, base_weights[phys_stat] * 0.45)

    nudge_totals: dict[str, int] = {stat: 0 for stat in CORE_ATTRIBUTES}
    for raw_trait in traits:
        t_key = str(raw_trait or "").strip().lower()
        nudge = _TRAIT_STAT_NUDGES.get(t_key)
        if nudge:
            for stat, delta in nudge.items():
                if stat in nudge_totals:
                    nudge_totals[stat] += int(delta)
                    base_weights[stat] = max(0.15, base_weights[stat] + delta * 0.65)

    for focus_stat in prodigy_focus_stats:
        if focus_stat in base_weights:
            base_weights[focus_stat] += 4.50

    jittered_weights = {
        stat: max(0.15, base_weights[stat] * rng.uniform(0.88, 1.12))
        for stat in CORE_ATTRIBUTES
    }

    target_total = max(7, min(7 * MAX_STAT_VALUE, int(budget)))
    remaining = target_total - 7

    for _ in range(remaining):
        eligible = [stat for stat in CORE_ATTRIBUTES if stats[stat] < MAX_STAT_VALUE]
        if not eligible:
            break
        weights = [jittered_weights[stat] for stat in eligible]
        chosen = rng.choices(eligible, weights=weights, k=1)[0]
        stats[chosen] += 1

    # Apply balanced 1-point trait swaps within the exact same budget
    positives = [s for s in CORE_ATTRIBUTES if nudge_totals[s] > 0 and stats[s] < MAX_STAT_VALUE]
    negatives = [s for s in CORE_ATTRIBUTES if nudge_totals[s] < 0 and stats[s] > BASE_STAT_VALUE]
    for pos_stat in positives:
        if not negatives:
            break
        donor = negatives.pop(0)
        if stats[donor] > BASE_STAT_VALUE and stats[pos_stat] < MAX_STAT_VALUE:
            stats[donor] -= 1
            stats[pos_stat] += 1

    return stats


def _top_two_keys(stats: Mapping[str, int]) -> list[str]:
    ranked = sorted(
        CORE_ATTRIBUTES,
        key=lambda stat: (-int(stats.get(stat, BASE_STAT_VALUE)), CORE_ATTRIBUTES.index(stat)),
    )
    return [ranked[0], ranked[1]]


def _sanitize_cue(text: str) -> str:
    cleaned = _JSON_TAG_RE.sub("", str(text or ""))
    cleaned = _DIGIT_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned or "Composed figure of unreadable bearing."


def generate_npc_intrinsic_profile(
    npc_id: str,
    *,
    world_seed: int = 0,
    role: str = "",
    grade: str = "",
    faction_rank: int = 0,
    agent_tier: int = 0,
    age_group: str = "young_adult",
    race: str = "human",
    traits: Sequence[str] = (),
    is_unique_proprietor: bool = False,
    has_hidden_secret: bool = False,
    is_hidden_awakened: bool = False,
    is_anomalous_entity: bool = False,
    is_folklore_local: bool = False,
    entity_type: str = "civilian",
    scenario: str = "fantasy",
    override_level: int | None = None,
    long_lived_race_tokens: Collection[str] | None = None,
) -> dict[str, Any]:
    """Deterministically generate a fixed Level (`1-50`) and Core Attribute (`1-10`) NPC profile."""
    rng_lvl = _seeded_rng(world_seed, npc_id, "level")
    rng_prodigy = _seeded_rng(world_seed, npc_id, "prodigy")
    rng_stats = _seeded_rng(world_seed, npc_id, "stats")
    rng_cover = _seeded_rng(world_seed, npc_id, "cover")

    role_low = str(role or "").strip().lower()
    grade_low = str(grade or "").strip().lower()
    age_low = str(age_group or "young_adult").strip().lower()
    entity_norm = str(entity_type or "civilian").strip().lower()
    scenario_low = str(scenario or "fantasy").strip().lower()
    tier_int = max(0, int(agent_tier or 0))
    frank_int = max(0, int(faction_rank or 0))

    long_lived = _is_long_lived_race(race, long_lived_race_tokens)
    is_elder_or_long_lived = age_low == "elder" or long_lived
    is_child = age_low == "child" or _has_any_token(role_low, _CHILD_ROLE_TOKENS)

    band_name, base_lo, base_hi = _compute_signal_a_range(
        role_low=role_low,
        grade_low=grade_low,
        faction_rank=frank_int,
        agent_tier=tier_int,
        age_group_low=age_low,
        entity_norm=entity_norm,
        is_anomalous_entity=bool(is_anomalous_entity),
        is_folklore_local=bool(is_folklore_local),
    )
    signal_a_lvl = rng_lvl.randint(base_lo, base_hi)

    # Signal B: Age & longevity experience bonus
    signal_b_bonus = 0
    if not is_child:
        if age_low == "adult":
            signal_b_bonus += rng_lvl.randint(1, 3)
        elif age_low == "middle_aged":
            signal_b_bonus += rng_lvl.randint(2, 4)
        elif age_low == "elder":
            signal_b_bonus += rng_lvl.randint(4, 8)
        if long_lived:
            signal_b_bonus += rng_lvl.randint(4, 10)
        if age_low == "elder" and long_lived:
            signal_b_bonus = min(10, signal_b_bonus)

    # Cap non-elder institutional roles inside their canonical standing ceiling when not boosted
    if band_name in ("senior_cop_t2", "faculty_detective_t3", "leader_director_t4_5") and not is_elder_or_long_lived:
        band_cap = {
            "senior_cop_t2": 20,
            "faculty_detective_t3": 30,
            "leader_director_t4_5": 46,
        }[band_name]
        cover_base_lvl = min(band_cap, signal_a_lvl + signal_b_bonus)
    else:
        cover_base_lvl = signal_a_lvl + signal_b_bonus

    # Signal C: Craft mastery & hidden depth
    if is_unique_proprietor and not is_child:
        cover_base_lvl += rng_lvl.randint(4, 8)

    hidden_level_masked = bool(has_hidden_secret or is_hidden_awakened)
    hidden_bonus = rng_lvl.randint(6, 12) if (hidden_level_masked and not is_child) else 0

    # Signal D: ~5% deterministic prodigy outlier
    is_prodigy = rng_prodigy.random() < 0.05
    prodigy_bonus = rng_prodigy.randint(6, 10) if (is_prodigy and not is_child) else 0

    raw_level = cover_base_lvl + hidden_bonus + prodigy_bonus
    if is_elder_or_long_lived and not hidden_level_masked and not is_prodigy and not is_anomalous_entity:
        raw_level = min(48, raw_level)

    if override_level is not None:
        intrinsic_level = max(1, min(MAX_LEVEL, int(override_level)))
    elif is_child:
        intrinsic_level = max(1, min(3, raw_level))
    else:
        intrinsic_level = max(1, min(MAX_LEVEL, raw_level))

    role_tier = _resolve_role_tier(
        role_low=role_low,
        agent_tier=tier_int,
        entity_type=entity_norm,
        is_hidden_awakened=bool(is_hidden_awakened),
        is_anomalous_entity=bool(is_anomalous_entity),
        scenario_low=scenario_low,
    )

    archetype = _pick_archetype(
        role_low,
        is_elder_or_long_lived=is_elder_or_long_lived,
        is_special_agent=(role_tier == "special_agent"),
        is_unique_proprietor=bool(is_unique_proprietor),
    )

    prodigy_focus: list[str] = []
    if is_prodigy:
        arch_w = _ARCHETYPE_WEIGHTS.get(archetype, _ARCHETYPE_WEIGHTS["balanced"])
        focus_count = rng_prodigy.choice((1, 2))
        candidates = list(CORE_ATTRIBUTES)
        cand_weights = [arch_w[s] for s in candidates]
        first = rng_prodigy.choices(candidates, weights=cand_weights, k=1)[0]
        prodigy_focus.append(first)
        if focus_count == 2:
            rem = [s for s in candidates if s != first]
            rem_w = [arch_w[s] for s in rem]
            prodigy_focus.append(rng_prodigy.choices(rem, weights=rem_w, k=1)[0])

    budget = compute_npc_stat_budget(intrinsic_level)
    stats = _allocate_stats_to_budget(
        budget=budget,
        archetype=archetype,
        traits=traits,
        is_elder_or_long_lived=is_elder_or_long_lived,
        prodigy_focus_stats=prodigy_focus,
        rng=rng_stats,
    )
    stature_band = _resolve_stature_band(intrinsic_level)
    top_two_stats = _top_two_keys(stats)

    if hidden_level_masked:
        cover_max = 3 if is_child else MAX_LEVEL
        cover_level = max(1, min(cover_max, cover_base_lvl))
        if not is_child and cover_level >= intrinsic_level:
            cover_level = max(1, intrinsic_level - 6)
        cover_archetype = _pick_archetype(
            role_low,
            is_elder_or_long_lived=is_elder_or_long_lived,
            is_special_agent=False,
            is_unique_proprietor=bool(is_unique_proprietor),
        )
        cover_budget = compute_npc_stat_budget(cover_level)
        cover_stats = _allocate_stats_to_budget(
            budget=cover_budget,
            archetype=cover_archetype,
            traits=traits,
            is_elder_or_long_lived=is_elder_or_long_lived,
            prodigy_focus_stats=(),
            rng=rng_cover,
        )
        cover_stature_band = _resolve_stature_band(cover_level)
    else:
        cover_level = intrinsic_level
        cover_stature_band = stature_band
        cover_stats = dict(stats)

    return {
        "version": 1,
        "intrinsic_level": int(intrinsic_level),
        "stats": stats,
        "role_tier": role_tier,
        "is_prodigy": bool(is_prodigy),
        "stature_band": stature_band,
        "top_two_stats": top_two_stats,
        "hidden_level_masked": bool(hidden_level_masked),
        "cover_level": int(cover_level),
        "cover_stature_band": cover_stature_band,
        "cover_stats": cover_stats,
    }


def resolve_npc_dossier_visibility(
    profile: Mapping[str, Any],
    *,
    affinity: int = 0,
    dossier_stage: int = 0,
    is_in_party: bool = False,
    same_faction: bool = False,
    player_per: int = 1,
    per_examined: bool = False,
    combat_scanned: bool = False,
    debug_reveal: bool = False,
    secret_revealed: bool = False,
    player_has_hidden_stature_flag: bool = False,
) -> dict[str, Any]:
    """Resolve 3-stage Fog-of-War Dossier visibility and hidden-awakened masking."""
    stage = max(0, min(2, int(dossier_stage or 0)))
    aff_val = int(affinity or 0)
    per_val = int(player_per or 1)

    if debug_reveal or is_in_party or same_faction or combat_scanned or aff_val >= 50:
        stage = 2
    elif aff_val >= 15 or per_examined or per_val >= 7:
        stage = max(stage, 1)

    profile_masked = bool(profile.get("hidden_level_masked"))
    debug_unmasked = bool(profile_masked and debug_reveal and not secret_revealed)
    is_masked_secret = bool(profile_masked and not secret_revealed and not debug_reveal)
    hidden_stature_sensed = bool(is_masked_secret and player_has_hidden_stature_flag)

    if is_masked_secret:
        shown_level = max(1, int(profile.get("cover_level") or profile.get("intrinsic_level") or 1))
        raw_stats = profile.get("cover_stats") or profile.get("stats") or {}
        shown_role_tier = "civilian"
    else:
        shown_level = max(1, int(profile.get("intrinsic_level") or 1))
        raw_stats = profile.get("stats") or {}
        shown_role_tier = str(profile.get("role_tier") or "civilian")

    shown_stats: dict[str, int] = {
        stat: max(BASE_STAT_VALUE, min(MAX_STAT_VALUE, int(raw_stats.get(stat, BASE_STAT_VALUE))))
        for stat in CORE_ATTRIBUTES
    }
    top_two_keys = _top_two_keys(shown_stats)
    raw_cue = build_qualitative_actor_cue(
        shown_stats,
        shown_level,
        is_player=False,
    )
    stature_cue = _sanitize_cue(raw_cue)

    if stage == 0:
        return {
            "stage": 0,
            "level": None,
            "stature_cue": stature_cue,
            "top_two_stats": None,
            "stats": None,
            "groups": None,
            "role_tier": None,
            "is_masked_secret": is_masked_secret,
            "debug_unmasked": debug_unmasked,
            "hidden_stature_sensed": hidden_stature_sensed,
        }

    top_two_dict = {stat: shown_stats[stat] for stat in top_two_keys}
    if stage == 1:
        return {
            "stage": 1,
            "level": shown_level,
            "stature_cue": stature_cue,
            "top_two_stats": top_two_dict,
            "stats": None,
            "groups": None,
            "role_tier": None,
            "is_masked_secret": is_masked_secret,
            "debug_unmasked": debug_unmasked,
            "hidden_stature_sensed": hidden_stature_sensed,
        }

    groups = {
        group_name: {stat: shown_stats[stat] for stat in group_stats}
        for group_name, group_stats in ATTRIBUTE_GROUPS.items()
    }
    return {
        "stage": 2,
        "level": shown_level,
        "stature_cue": stature_cue,
        "top_two_stats": top_two_dict,
        "stats": shown_stats,
        "groups": groups,
        "role_tier": shown_role_tier,
        "is_masked_secret": is_masked_secret,
        "debug_unmasked": debug_unmasked,
        "hidden_stature_sensed": hidden_stature_sensed,
    }


__all__ = [
    "build_qualitative_actor_cue",
    "compute_npc_stat_budget",
    "generate_npc_intrinsic_profile",
    "resolve_npc_dossier_visibility",
]
