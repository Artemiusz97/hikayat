from __future__ import annotations
"""
Deterministic Stealth Formulas.

Computes opposed stealth ratings (Player Agility/Luck vs Sentry Perception),
armor noise penalties, companion interference, environmental lighting concealment,
and sensory separation for optical invisibility.
"""
from typing import Any, Dict, List, Mapping, Optional, Tuple
import json
import random
import re

from mechanics.system.skill_check import CheckResult
from content import character_data as cd
from mechanics.stealth.alert_tracker import ALERT_UNAWARE, ALERT_SUSPICIOUS, ALERT_SEARCHING, ALERT_DETECTED


def filter_equipped_stealth_items(items: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """
    Filters an inventory/gear list down to equipped items only.
    Items coming from SQLite inventory rows include an explicit 'equipped' flag (0/1 or bool);
    synthetic item dicts without an 'equipped' key (e.g. db.get_equipment values or unit fixtures)
    are treated as equipped.
    """
    if not items:
        return []
    equipped: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if "equipped" in item and not bool(item.get("equipped")):
            continue
        equipped.append(item)
    return equipped


def _extract_item_flat_tags(item: Dict[str, Any]) -> Tuple[List[str], str, str]:
    """Extracts normalized lowercase tags, slot, and item_type from an item and its [GEAR_JSON] metadata."""
    meta: Dict[str, Any] = {}
    try:
        from mechanics.items.equipment.metadata import parse_equipment_metadata
        meta = parse_equipment_metadata(item) or {}
    except Exception:
        meta = {}

    slot = str(item.get("slot") or meta.get("slot") or "").lower()
    item_type = str(item.get("item_type") or meta.get("item_type") or meta.get("category") or "").lower()

    flat_tags: List[str] = []
    for raw_tags in (item.get("tags"), meta.get("tags")):
        if isinstance(raw_tags, str) and raw_tags.strip().startswith(("{", "[")):
            try:
                raw_tags = json.loads(raw_tags)
            except Exception:
                pass
        if isinstance(raw_tags, dict):
            for v in raw_tags.values():
                if isinstance(v, list):
                    flat_tags.extend([str(x).lower() for x in v])
                elif isinstance(v, str):
                    flat_tags.append(v.lower())
        elif isinstance(raw_tags, list):
            flat_tags.extend([str(x).lower() for x in raw_tags])
        elif isinstance(raw_tags, str) and raw_tags.strip():
            flat_tags.append(raw_tags.strip().lower())

    for meta_key in ("armor_class", "weight_class", "weight", "archetype"):
        val = meta.get(meta_key) or item.get(meta_key)
        if isinstance(val, str) and val.strip():
            flat_tags.append(val.strip().lower())

    return flat_tags, slot, item_type


def calculate_armor_noise(
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> Tuple[int, int]:
    """
    Computes acoustic noise penalty and stealth bonus from equipped items.
    Unequipped backpack items (equipped=0/False) are ignored.
    Returns:
        (noise_penalty, stealth_bonus)
        - noise_penalty is a positive number subtracting from Stealth Rating.
        - stealth_bonus is a positive number adding to Stealth Rating.
    """
    active_items = filter_equipped_stealth_items(equipped_items)
    if not active_items:
        return 0, 0

    noise_penalty = 0
    stealth_bonus = 0

    for item in active_items:
        name = str(item.get("name") or "").lower()
        flat_tags, slot, item_type = _extract_item_flat_tags(item)

        # Check armor class & weight
        is_heavy = (
            "heavy" in flat_tags
            or "plate" in flat_tags
            or "power_armor" in flat_tags
            or any(kw in name for kw in ("plate", "greathelm", "sabatons", "tower shield", "iron boots", "greaves"))
        )
        is_medium = (
            "medium" in flat_tags
            or any(kw in name for kw in ("chainmail", "scale", "brigandine", "boiled leather", "studded"))
        )
        is_stealthy = (
            any(t in flat_tags for t in ("stealth", "silent_step", "muffled", "shadow", "camouflage", "camo"))
            or any(kw in name for kw in ("shadow silk", "muffled", "silent", "stalker", "camo", "wraith-hide", "rogue"))
        )

        if is_heavy and (slot in ("armor", "top", "bottom", "outerwear", "shield", "shoes", "footwear", "head") or "armor" in item_type or not slot):
            noise_penalty += 25
        elif is_medium and (slot in ("armor", "top", "bottom", "outerwear") or "armor" in item_type):
            noise_penalty += 10

        if is_stealthy:
            stealth_bonus += 15

    # Cap noise penalty and bonus to prevent runaway extreme outliers
    noise_penalty = min(50, noise_penalty)
    stealth_bonus = min(35, stealth_bonus)
    if isinstance(weather_modifiers, Mapping) and noise_penalty > 0:
        ac_mult = min(1.0, max(0.5, float(weather_modifiers.get("acoustic_noise_mult", 1.0) or 1.0)))
        noise_penalty = int(round(noise_penalty * ac_mult))

    return noise_penalty, stealth_bonus


def calculate_companion_noise_penalty(
    party: Optional[List[Any]] = None,
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> int:
    """
    Computes party noise interference when moving in a group.
    Player acts as lead scout; noisy companions add a flat -10 to -15 penalty.
    """
    if not party or len(party) <= 1:
        return 0

    has_heavy_companion = False
    for comp in party[1:]:
        comp_char = comp[0] if isinstance(comp, (list, tuple)) and comp else comp
        if not isinstance(comp_char, dict):
            continue

        # Check companion's equipped gear or tags (keep unattenuated for heavy-armor classification)
        c_inv = comp[1] if isinstance(comp, (list, tuple)) and len(comp) > 1 and isinstance(comp[1], list) else []
        c_penalty, _ = calculate_armor_noise(c_inv)
        if c_penalty >= 20:
            has_heavy_companion = True
            break

        # Check companion's archetype across SQLite and NPC dict schemas
        c_desc = str(comp_char.get("description") or comp_char.get("class_description") or "").lower()
        c_class = str(
            comp_char.get("char_class")
            or comp_char.get("class")
            or comp_char.get("role")
            or ""
        ).lower()
        if any(kw in c_desc or kw in c_class for kw in ("paladin", "knight", "tank", "heavy", "golem", "iron", "juggernaut")):
            has_heavy_companion = True
            break

    base_pen = 15 if has_heavy_companion else 5
    if isinstance(weather_modifiers, Mapping):
        ac_mult = min(1.0, max(0.5, float(weather_modifiers.get("acoustic_noise_mult", 1.0) or 1.0)))
        return int(round(base_pen * ac_mult))
    return base_pen


def calculate_lighting_modifier(
    current_minute: Optional[int] = None,
    environment: str = "",
    *,
    season: Optional[str] = None,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> int:
    """
    Calculates concealment from ambient light, shadows, and time-of-day.
    Positive value adds to Stealth Rating (makes hiding easier).
    Negative value subtracts from Stealth Rating (bright visibility).
    """
    env_lower = str(environment or "").lower()
    dark_tokens = (
        ("pitch black", "deep darkness", "dark cave", "smoke")
        if isinstance(weather_modifiers, Mapping)
        else ("pitch black", "deep darkness", "dark cave", "fog", "heavy fog", "smoke")
    )
    if any(k in env_lower for k in dark_tokens):
        base_light = 25
    elif current_minute is None:
        base_light = 0
    else:
        try:
            from mechanics.system.time_engine import get_time_of_day_phase
            phase_tuple = (
                get_time_of_day_phase(current_minute, season=season)
                if season
                else get_time_of_day_phase(current_minute)
            )
            phase_name = phase_tuple[0] if isinstance(phase_tuple, (tuple, list)) and phase_tuple else ""
        except Exception:
            phase_name = "Afternoon"

        if phase_name in ("Midnight", "Night"):
            base_light = 20
        elif phase_name in ("Evening", "Early Morning"):
            base_light = 10
        elif phase_name in ("Morning", "Afternoon"):
            base_light = -15
        else:
            base_light = 0

    vis_delta = (
        int(weather_modifiers.get("visibility_stealth_delta") or 0)
        if isinstance(weather_modifiers, Mapping)
        else 0
    )
    return base_light + vis_delta


_NOISE_50_RE = re.compile(
    r"\b(?:gunshot|gunfire|firearm|explod(?:e|es|ed|ing)|explosion|detonat(?:e|es|ed|ing)|"
    r"bomb|shout(?:s|ed|ing)?|roar(?:s|ed|ing)?|scream(?:s|ed|ing)?|shoot(?:s|ing)?|"
    r"open\s+fire|fire\s+a\s+shot|fire\s+(?:the|a|my|your)\s+(?:pistol|rifle|shotgun|gun)|"
    r"shotgun\s+blast)\b"
)
_NOISE_25_RE = re.compile(
    r"\b(?:fireball|thunder|smash(?:es|ed|ing)?|breach(?:es|ed|ing)?|"
    r"blast(?:s|ed|ing)?|shatter(?:s|ed|ing)?|kick\s+(?:down|in)|batter(?:s|ed|ing)?|force\s+open)\b"
)
_NOISE_25_MAGIC_RE = re.compile(
    r"\b(?:cast(?:s|ing)?|unleash(?:es|ed|ing)?|channel(?:s|ed|ing)?|conjur(?:e|es|ed|ing))\b.*"
    r"\b(?:magic(?:al)?|spells?|fireball|lightning|bolt|curse|hex|incantation|cantrip|arcane)\b|"
    r"\bcast(?:s|ing)?\s+(?:a\s+|the\s+|my\s+|your\s+)?(?:spell|fireball|lightning|curse|hex|cantrip|incantation)\b|"
    r"\bmagic(?:al)?\s+(?:bolt|blast|missile|beam|burst|explosion)\b"
)
_NOISE_10_RE = re.compile(
    r"\b(?:sprint(?:s|ed|ing)?|run(?:s|ning)?|kick(?:s|ed|ing)?|takedown|melee|attack(?:s|ed|ing)?|strike(?:s|ing)?)\b"
)
_NOISE_0_DISTRACT_RE = re.compile(
    r"\b(?:distract(?:s|ed|ing)?|throw\s+stone|stone|pebble)\b"
)


def calculate_action_noise(
    action_type: str = "creep",
    custom_text: str = "",
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> int:
    """
    Returns acoustic sound footprint for the action being attempted.
    Higher noise alerts sentries more rapidly on failure.
    """
    act_type_low = str(action_type or "").strip().lower()
    act = (act_type_low + " " + str(custom_text or "")).lower()
    base_noise = 0
    if _NOISE_50_RE.search(act):
        base_noise = 50
    elif act_type_low in ("magic", "spell") or _NOISE_25_RE.search(act) or _NOISE_25_MAGIC_RE.search(act):
        base_noise = 25
    elif _NOISE_10_RE.search(act):
        base_noise = 10
    elif _NOISE_0_DISTRACT_RE.search(act):
        base_noise = 0  # Sound thrown away from player

    if base_noise > 0 and isinstance(weather_modifiers, Mapping):
        ac_mult = min(1.0, max(0.5, float(weather_modifiers.get("acoustic_noise_mult", 1.0) or 1.0)))
        return int(round(base_noise * ac_mult))
    return base_noise


def _extract_actor_stat(actor_stats: Dict[str, Any], upper_key: str, lower_key: str, db_col: str, default: int) -> int:
    if not isinstance(actor_stats, dict):
        return default
    nested = actor_stats.get("stats") if isinstance(actor_stats.get("stats"), dict) else {}
    for src in (actor_stats, nested):
        for k in (upper_key, lower_key, db_col):
            if k in src and src[k] is not None:
                try:
                    return int(src[k])
                except (TypeError, ValueError):
                    pass
    return default


STEALTH_ENV_SWING_CAP = 20


def calculate_opposed_stealth_odds(
    actor_stats: Dict[str, Any],
    target_per: int = 3,
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    current_minute: Optional[int] = None,
    party: Optional[List[Any]] = None,
    alert_stage: str = ALERT_UNAWARE,
    is_invisible: bool = False,
    environment: str = "",
    action_noise: int = 0,
    dc_modifier: int = 0,
    crowd_density: str = "",
    action_is_overt: bool = False,
    cover_bonus: int = 0,
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
    season: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Computes deterministic success chance for an opposed stealth contest.
    
    Returns:
        dict with odds, stealth_rating, perception_rating, dc_equivalent, modifiers
    """
    agi = _extract_actor_stat(actor_stats, "AGI", "agi", "agi_", cd.BASE_STAT_VALUE)
    luk = _extract_actor_stat(actor_stats, "LUK", "luk", "luk", cd.BASE_STAT_VALUE)
    sentry_per = max(1, int(target_per or 3))

    armor_noise, gear_stealth_bonus = calculate_armor_noise(equipped_items, weather_modifiers=weather_modifiers)
    companion_penalty = calculate_companion_noise_penalty(party, weather_modifiers=weather_modifiers)
    lighting_mod = calculate_lighting_modifier(
        current_minute,
        environment=environment,
        season=season,
        weather_modifiers=weather_modifiers,
    )

    # Invisibility / Optical Camo grants 100% visual concealment:
    # Negates daylight visibility penalties and adds massive optical cover (+40),
    # but armor clank and action noise still apply!
    if is_invisible:
        optical_concealment = max(40, lighting_mod + 40)
    else:
        optical_concealment = lighting_mod

    # Alert stage vigilance modifier
    alert_vigilance = 0
    if alert_stage == ALERT_SUSPICIOUS:
        alert_vigilance = 15  # Guard is actively looking
    elif alert_stage == ALERT_SEARCHING:
        alert_vigilance = 30  # Sweeping with torches / lanterns
    elif alert_stage == ALERT_DETECTED:
        alert_vigilance = 50

    snow_tracks_active = bool(isinstance(weather_modifiers, Mapping) and weather_modifiers.get("snow_tracks_active"))
    tracking_dc_delta = int(weather_modifiers.get("tracking_dc_delta") or 0) if snow_tracks_active else 0
    if snow_tracks_active and tracking_dc_delta < 0 and alert_stage in (ALERT_SUSPICIOUS, ALERT_SEARCHING, ALERT_DETECTED):
        alert_vigilance += abs(tracking_dc_delta) * 3

    dc_mod_penalty = int(dc_modifier or 0) * 5
    norm_density = str(crowd_density or "").strip().lower()
    crowd_mod = 0
    if norm_density == "bustling":
        crowd_mod = -4 if action_is_overt else 4
    elif norm_density == "packed":
        crowd_mod = -6 if action_is_overt else 6
    weather_crowd_blend = (
        int(weather_modifiers.get("crowd_blend_bonus") or 0)
        if (isinstance(weather_modifiers, Mapping) and not action_is_overt)
        else 0
    )
    crowd_mod += weather_crowd_blend

    safe_cover_bonus = max(0, int(cover_bonus or 0))
    cover_rating = safe_cover_bonus * 4

    # Cross-engine environmental cap: dynamic weather visibility + crowd - event/festival DC swing stays in
    # [-20, +20]. Base time-of-day lighting and invisibility's optical bonus are kept separate (never clamped).
    weather_vis_delta = (
        int(weather_modifiers.get("visibility_stealth_delta") or 0)
        if isinstance(weather_modifiers, Mapping)
        else 0
    )
    env_raw = weather_vis_delta + crowd_mod - dc_mod_penalty
    env_capped = max(-STEALTH_ENV_SWING_CAP, min(STEALTH_ENV_SWING_CAP, env_raw))
    env_cap_adjust = env_capped - env_raw

    # Net ratings
    stealth_rating = (
        (agi * 10)
        + (luk * 2)
        + gear_stealth_bonus
        + cover_rating
        - armor_noise
        + optical_concealment
        + crowd_mod
        - companion_penalty
        - action_noise
        - dc_mod_penalty
        + env_cap_adjust
    )
    perception_rating = (sentry_per * 10) + alert_vigilance

    diff = stealth_rating - perception_rating
    # Center at 50% for equal ratings; scale 2.5% per point of rating difference
    raw_chance = 50 + int(round(diff * 2.5))
    success_pct = max(5, min(95, raw_chance))

    # Virtual DC equivalent (for compatibility with standard skill_check reporting)
    virtual_dc = max(4, int(round(10 - (diff / 10))))

    return {
        "success_chance": success_pct,
        "virtual_dc": virtual_dc,
        "stealth_rating": stealth_rating,
        "perception_rating": perception_rating,
        "armor_noise": armor_noise,
        "gear_stealth_bonus": gear_stealth_bonus,
        "cover_bonus": safe_cover_bonus,
        "cover_rating": cover_rating,
        "companion_penalty": companion_penalty,
        "companion_noise_penalty": companion_penalty,
        "lighting_mod": lighting_mod,
        "crowd_density": norm_density,
        "crowd_modifier": crowd_mod,
        "weather_crowd_blend": weather_crowd_blend,
        "snow_tracks_active": snow_tracks_active,
        "tracking_dc_delta": tracking_dc_delta,
        "weather_stealth_modifiers": dict(weather_modifiers) if isinstance(weather_modifiers, Mapping) else None,
        "is_invisible": is_invisible,
        "optical_concealment": optical_concealment,
        "alert_vigilance": alert_vigilance,
        "dc_modifier": int(dc_modifier or 0),
        "environment_swing": env_capped,
        "environment_cap_adjust": env_cap_adjust,
        "diff": diff,
    }


def resolve_opposed_stealth_check(
    actor_stats: Dict[str, Any],
    target_per: int = 3,
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    current_minute: Optional[int] = None,
    party: Optional[List[Any]] = None,
    alert_stage: str = ALERT_UNAWARE,
    is_invisible: bool = False,
    environment: str = "",
    action_noise: int = 0,
    luck: int = 3,
    check_mode: str = "off",
    dc_modifier: int = 0,
    crowd_density: str = "",
    action_is_overt: bool = False,
    cover_bonus: int = 0,
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
    season: Optional[str] = None,
) -> Tuple[CheckResult, Dict[str, Any]]:
    """
    Executes an opposed stealth roll and returns the canonical (CheckResult, odds_meta).
    """
    odds = calculate_opposed_stealth_odds(
        actor_stats=actor_stats,
        target_per=target_per,
        equipped_items=equipped_items,
        current_minute=current_minute,
        party=party,
        alert_stage=alert_stage,
        is_invisible=is_invisible,
        environment=environment,
        action_noise=action_noise,
        dc_modifier=dc_modifier,
        crowd_density=crowd_density,
        action_is_overt=action_is_overt,
        cover_bonus=cover_bonus,
        weather_modifiers=weather_modifiers,
        season=season,
    )

    chance = odds["success_chance"]
    dc = odds["virtual_dc"]

    if check_mode == "always_success":
        result = CheckResult(chance=100, roll=50.0, tier="success", tier_label="Success", succeeded=True, requirement=dc)
        return result, odds
    if check_mode == "always_fail":
        result = CheckResult(chance=0, roll=50.0, tier="fail", tier_label="Failure", succeeded=False, requirement=dc)
        return result, odds
    if check_mode == "always_crit_success":
        result = CheckResult(chance=100, roll=99.0, tier="crit_success", tier_label="Critical Success", succeeded=True, requirement=dc)
        return result, odds
    if check_mode == "always_crit_fail":
        result = CheckResult(chance=0, roll=1.0, tier="crit_fail", tier_label="Critical Failure", succeeded=False, requirement=dc)
        return result, odds

    from mechanics.system.skill_check import compute_effective_crit_slivers

    crit_success_pct, crit_fail_pct = compute_effective_crit_slivers(chance, luck)

    roll = random.uniform(0, 100)

    if roll < crit_fail_pct:
        result = CheckResult(chance=chance, roll=roll, tier="crit_fail", tier_label="Critical Failure", succeeded=False, requirement=dc)
        return result, odds
    if roll > 100 - crit_success_pct:
        result = CheckResult(chance=chance, roll=roll, tier="crit_success", tier_label="Critical Success", succeeded=True, requirement=dc)
        return result, odds

    band = max(0.001, 100 - crit_fail_pct - crit_success_pct)
    rescaled = (roll - crit_fail_pct) / band * 100

    if rescaled <= chance:
        result = CheckResult(chance=chance, roll=roll, tier="success", tier_label="Success", succeeded=True, requirement=dc)
    else:
        result = CheckResult(chance=chance, roll=roll, tier="fail", tier_label="Failure", succeeded=False, requirement=dc)

    return result, odds
