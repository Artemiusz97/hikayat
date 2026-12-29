from __future__ import annotations
"""
Deterministic Stealth Formulas.

Computes opposed stealth ratings (Player Agility/Luck vs Sentry Perception),
armor noise penalties, companion interference, environmental lighting concealment,
and sensory separation for optical invisibility.
"""
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import json
import random
import re

from mechanics.attributes import generate_npc_intrinsic_profile
from mechanics.characters.rosters.roster_tags import (
    LONG_LIVED_RACE_TOKENS,
    derive_age_group,
    normalize_age_group,
)
from mechanics.system.skill_check import CheckResult
from content import character_data as cd
from mechanics.items.mods import resolve_item_mod_bonuses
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


def _extract_item_stealth_meta(item: Mapping[str, Any]) -> Dict[str, Any]:
    """Extracts structured equipment metadata safely for stealth profile resolution."""
    from mechanics.items.equipment.metadata import parse_equipment_metadata

    has_envelope = bool(item.get("effect")) or bool(item.get("metadata"))
    if not has_envelope and any(
        k in item for k in ("components", "stealth_profile", "projectile_type", "archetype", "traits")
    ):
        return dict(item)
    return parse_equipment_metadata(dict(item)) or {}


def _resolve_stealth_profile(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
) -> Optional[Mapping[str, Any]]:
    """Returns structured stealth_profile from parsed metadata or direct item mapping."""
    stealth_prof = meta.get("stealth_profile")
    if isinstance(stealth_prof, Mapping):
        return stealth_prof
    raw_prof = item.get("stealth_profile")
    return raw_prof if isinstance(raw_prof, Mapping) else None


def _extract_item_flat_tags(
    item: Dict[str, Any],
    *,
    meta: Optional[Mapping[str, Any]] = None,
) -> Tuple[List[str], str, str]:
    """Extracts normalized lowercase tags, slot, and item_type from an item and its [GEAR_JSON] metadata."""
    resolved_meta: Dict[str, Any] = dict(meta) if isinstance(meta, Mapping) else {}
    if not resolved_meta:
        try:
            resolved_meta = _extract_item_stealth_meta(item)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            resolved_meta = {}

    slot = str(item.get("slot") or resolved_meta.get("slot") or "").lower()
    item_type = str(item.get("item_type") or resolved_meta.get("item_type") or resolved_meta.get("category") or "").lower()

    flat_tags: List[str] = []
    for raw_tags in (item.get("tags"), resolved_meta.get("tags")):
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
        val = resolved_meta.get(meta_key) or item.get(meta_key)
        if isinstance(val, str) and val.strip():
            flat_tags.append(val.strip().lower())

    return flat_tags, slot, item_type


_WEAPON_CARRY_BULK_NOISE: Dict[str, int] = {
    "light": 0,
    "medium": 4,
    "heavy": 10,
}
_WEAPON_SLOTS: frozenset[str] = frozenset({
    "main weapon",
    "off-hand weapon",
    "main_weapon",
    "off_hand_weapon",
    "weapon",
})
_WEAPON_DAMAGE_MODELS: frozenset[str] = frozenset({
    "melee_mult",
    "projectile_flat",
    "draw_hybrid",
    "catalyst",
    "narrative",
})


def calculate_armor_noise(
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
) -> Tuple[int, int]:
    """
    Computes acoustic noise penalty and stealth bonus from equipped items.
    Reads structured stealth_profile before falling back to keyword scanning.
    Weapon carry bulk noise (light: 0, medium: 4, heavy: 10) stays separate from firing noise.
    Unequipped backpack items (equipped=0/False) are ignored.
    Returns:
        (noise_penalty, stealth_bonus)
        - noise_penalty is a positive number subtracting from Stealth Rating (capped at 50).
        - stealth_bonus is a positive number adding to Stealth Rating (capped at 35).
    """
    active_items = filter_equipped_stealth_items(equipped_items)
    if not active_items:
        return 0, 0

    noise_penalty = 0
    stealth_bonus = 0

    for item in active_items:
        meta = _extract_item_stealth_meta(item)
        stealth_prof = _resolve_stealth_profile(item, meta)
        mod_b = resolve_item_mod_bonuses(meta)
        mod_stealth = mod_b["stealth"]
        if isinstance(stealth_prof, Mapping):
            slot_low = str(item.get("slot") or meta.get("slot") or "").strip().lower()
            item_type_low = str(
                item.get("item_type") or meta.get("item_type") or meta.get("category") or ""
            ).strip().lower()
            traits = meta.get("traits") if isinstance(meta.get("traits"), Mapping) else (
                item.get("traits") if isinstance(item.get("traits"), Mapping) else {}
            )
            damage_model = str(
                meta.get("damage_model") or item.get("damage_model") or traits.get("damage_model") or ""
            ).strip().lower()
            family_low = str(traits.get("family") or "").strip().lower()
            is_weapon = (
                slot_low in _WEAPON_SLOTS
                or item_type_low == "weapon"
                or damage_model in _WEAPON_DAMAGE_MODELS
            )
            raw_prof_noise = int(stealth_prof.get("noise", 0) or 0)
            raw_prof_conc = int(stealth_prof.get("concealment", 0) or 0)
            if is_weapon:
                if damage_model == "narrative" or family_low == "prop":
                    item_noise = 0
                else:
                    mass_low = str(
                        meta.get("mass")
                        or traits.get("mass")
                        or item.get("mass")
                        or item.get("weight_class")
                        or ""
                    ).strip().lower()
                    if mass_low in _WEAPON_CARRY_BULK_NOISE:
                        base_item_noise = _WEAPON_CARRY_BULK_NOISE[mass_low]
                    else:
                        base_item_noise = max(0, min(10, raw_prof_noise))
                    item_noise = max(0, base_item_noise + int(mod_stealth["noise_delta"]))
            else:
                item_noise = max(0, raw_prof_noise + int(mod_stealth["noise_delta"]))

            noise_penalty += item_noise
            stealth_bonus += (
                raw_prof_conc
                + int(mod_stealth["concealment_delta"])
                + int(mod_stealth["stealth_bonus"])
            )
            stat_mods = meta.get("stat_modifiers") if isinstance(meta.get("stat_modifiers"), Mapping) else (
                item.get("stat_modifiers") if isinstance(item.get("stat_modifiers"), Mapping) else {}
            )
            if isinstance(stat_mods, Mapping):
                stealth_bonus += int(stat_mods.get("stealth", 0) or 0) + int(
                    stat_mods.get("stealth_bonus", 0) or 0
                )
            continue

        name = str(item.get("name") or "").lower()
        flat_tags, slot, item_type = _extract_item_flat_tags(item, meta=meta)

        # Legacy keyword fallback for items without stealth_profile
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

        base_noise = 0
        if is_heavy and (slot in ("armor", "top", "bottom", "outerwear", "shield", "shoes", "footwear", "head") or "armor" in item_type or not slot):
            base_noise = 25
        elif is_medium and (slot in ("armor", "top", "bottom", "outerwear") or "armor" in item_type):
            base_noise = 10

        base_stealth = 15 if is_stealthy else 0
        noise_penalty += max(0, base_noise + int(mod_stealth["noise_delta"]))
        stealth_bonus += (
            base_stealth
            + int(mod_stealth["concealment_delta"])
            + int(mod_stealth["stealth_bonus"])
        )

    # Cap noise penalty and bonus to prevent runaway extreme outliers
    noise_penalty = max(0, min(50, noise_penalty))
    stealth_bonus = max(0, min(35, stealth_bonus))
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


_COVERT_NON_ATTACK_TYPES: frozenset[str] = frozenset({
    "creep",
    "sneak",
    "hide",
    "move",
    "distract",
    "lockpick",
    "pickpocket",
    "observe",
    "wait",
})
_ATTACK_INTENT_RE = re.compile(
    r"\b(?:attack(?:s|ed|ing)?|strike(?:s|ing)?|shoot(?:s|ing)?|fire(?:s|d|ing)?|"
    r"open\s+fire|blast(?:s|ed|ing)?|stab(?:s|bed|bing)?|slash(?:es|ed|ing)?|"
    r"thrust(?:s|ing)?|swing(?:s|ing)?|snipe(?:s|d|ing)?|discharge(?:s|d|ing)?)\b"
)
_NON_WEAPON_LOUD_RE = re.compile(
    r"\b(?:explod(?:e|es|ed|ing)|explosion|detonat(?:e|es|ed|ing)|bomb|"
    r"shout(?:s|ed|ing)?|roar(?:s|ed|ing)?|scream(?:s|ed|ing)?|fireball|thunder)\b"
)


_STATUS_CONCEAL_CAP = 20


def _coerce_statuses_for_stealth(raw: Any) -> List[Any]:
    if not raw:
        return []
    if isinstance(raw, Mapping):
        raw = raw.get("status_effects")
    if isinstance(raw, str):
        s_val = raw.strip()
        if not s_val:
            return []
        if s_val.startswith("["):
            try:
                parsed = json.loads(s_val)
                return list(parsed) if isinstance(parsed, list) else [parsed]
            except (ValueError, TypeError):
                return [s_val]
        return [p.strip() for p in s_val.split(",") if p.strip()]
    if isinstance(raw, (list, tuple, set)):
        return list(raw)
    return []


def _aggregate_status_stealth_modifiers(actor_or_statuses: Any) -> Tuple[int, int]:
    """Return `(noise_delta, capped_conceal_bonus)` from active status effects."""
    from mechanics.combat.status_effects import extract_status_effect_modifiers

    entries = _coerce_statuses_for_stealth(actor_or_statuses)
    if not entries:
        return (0, 0)
    noise_delta = 0
    conceal_bonus = 0
    for eff in entries:
        parsed = extract_status_effect_modifiers(eff)
        noise_delta += int(parsed.get("stealth_noise_delta") or 0)
        conceal_bonus += int(parsed.get("stealth_conceal_bonus") or 0)
    return (noise_delta, max(0, min(_STATUS_CONCEAL_CAP, conceal_bonus)))


def _has_active_status_name(entity_or_statuses: Any, *names: str) -> bool:
    targets = {n.strip().lower() for n in names if n and n.strip()}
    if not targets:
        return False
    for eff in _coerce_statuses_for_stealth(entity_or_statuses):
        if isinstance(eff, Mapping):
            raw_nm = str(eff.get("name") or (eff.get("metadata") or {}).get("raw_tag") or "").strip()
        else:
            raw_nm = str(eff or "").strip()
        clean = re.sub(r"\s*\[.*?\]", "", raw_nm).strip().lower()
        if clean in targets:
            return True
    return False


def is_npc_asleep_for_witness(npc_or_statuses: Any) -> bool:
    """Return True when an NPC bears `Asleep`/`Sleep` and skips passive witness detection."""
    return _has_active_status_name(npc_or_statuses, "asleep", "sleep")


def calculate_action_noise(
    action_type: str = "creep",
    custom_text: str = "",
    *,
    weather_modifiers: Optional[Mapping[str, Any]] = None,
    weapon_meta: Optional[Mapping[str, Any]] = None,
    actor_statuses: Optional[Any] = None,
) -> int:
    """
    Returns acoustic sound footprint for the action being attempted.
    Uses weapon_meta['stealth_profile']['noise'] for combat/firing actions when present.
    Higher noise alerts sentries more rapidly on failure.
    """
    act_type_low = str(action_type or "").strip().lower()
    act = (act_type_low + " " + str(custom_text or "")).lower()
    base_noise = 0
    is_firearm_action = bool(re.search(r"\b(?:gunshot|gunfire|firearm|pistol|rifle|shotgun|gun|shoot(?:s|ing)?)\b", act))
    if _NOISE_50_RE.search(act):
        base_noise = 50
    elif act_type_low in ("magic", "spell") or _NOISE_25_RE.search(act) or _NOISE_25_MAGIC_RE.search(act):
        base_noise = 25
    elif _NOISE_10_RE.search(act):
        base_noise = 10
    elif _NOISE_0_DISTRACT_RE.search(act):
        base_noise = 0  # Sound thrown away from player

    if isinstance(weapon_meta, Mapping):
        w_parsed = _extract_item_stealth_meta(weapon_meta)
        proj_probe = str(w_parsed.get("projectile_type") or weapon_meta.get("projectile_type") or "").strip().lower()
        if proj_probe in ("pistol_round", "rifle_round", "scatter_shot", "high_caliber_round", "shell"):
            is_firearm_action = True
        w_stealth = _resolve_stealth_profile(weapon_meta, w_parsed)
        if isinstance(w_stealth, Mapping):
            is_covert_only = (
                act_type_low in _COVERT_NON_ATTACK_TYPES
                and not _ATTACK_INTENT_RE.search(str(custom_text or "").lower())
            )
            if not is_covert_only and act_type_low not in ("magic", "spell"):
                mod_b = resolve_item_mod_bonuses(w_parsed)
                mod_stealth = mod_b.get("stealth") if isinstance(mod_b.get("stealth"), Mapping) else {}
                func_traits = {str(t or "").strip().lower() for t in (mod_b.get("functional_traits") or ())}
                is_suppressed = bool(mod_stealth.get("suppressed")) or ("suppressed" in func_traits)
                if is_suppressed:
                    from mechanics.items.mods import MOD_CATALOG
                    from mechanics.items.synthesizer.matrices import PROJECTILE_BASE_PROFILES

                    proj_type = str(w_parsed.get("projectile_type") or weapon_meta.get("projectile_type") or "").strip().lower()
                    w_arch = str(w_parsed.get("archetype") or weapon_meta.get("archetype") or "").strip().lower()
                    is_heavy_firearm = (
                        proj_type in ("rifle_round", "scatter_shot", "high_caliber_round")
                        or w_arch in ("rifle", "carbine", "shotgun", "sniper")
                    )
                    default_sup = 18 if is_heavy_firearm else 12
                    p_prof = PROJECTILE_BASE_PROFILES.get(proj_type, {})
                    if not isinstance(p_prof, Mapping):
                        p_prof = {}
                    snap_base = int(p_prof.get("suppressed_noise", default_sup) or default_sup)
                    non_sup_delta = 0
                    for rec in (mod_b.get("mods") or ()):
                        if not isinstance(rec, Mapping):
                            continue
                        mod_id = str(rec.get("mod_id") or "")
                        cat_entry = MOD_CATALOG.get(mod_id)
                        raw_deltas = rec.get("deltas")
                        if isinstance(raw_deltas, Mapping):
                            deltas: Mapping[str, Any] = raw_deltas
                        elif isinstance(cat_entry, Mapping) and isinstance(cat_entry.get("deltas"), Mapping):
                            deltas = cat_entry["deltas"]
                        else:
                            deltas = {}
                        if deltas.get("suppressed") or mod_id == "sound_suppressor":
                            continue
                        try:
                            non_sup_delta += int(deltas.get("noise_delta", 0) or 0)
                        except (TypeError, ValueError):
                            pass
                    wpn_noise = max(4, snap_base + non_sup_delta)
                    is_firearm_action = True
                else:
                    try:
                        mod_noise_delta = int(mod_stealth.get("noise_delta", 0) or 0)
                    except (TypeError, ValueError):
                        mod_noise_delta = 0
                    wpn_noise = max(0, int(w_stealth.get("noise", 0) or 0) + mod_noise_delta)
                if _NON_WEAPON_LOUD_RE.search(act):
                    base_noise = max(base_noise, wpn_noise)
                else:
                    base_noise = wpn_noise

    noise_floor = 4 if (is_firearm_action and base_noise > 0) else 0
    if actor_statuses is not None:
        status_noise_delta, _ = _aggregate_status_stealth_modifiers(actor_statuses)
        base_noise = max(noise_floor, base_noise + status_noise_delta)

    if base_noise > 0 and isinstance(weather_modifiers, Mapping):
        ac_mult = min(1.0, max(0.5, float(weather_modifiers.get("acoustic_noise_mult", 1.0) or 1.0)))
        return max(noise_floor, int(round(base_noise * ac_mult)))
    return max(noise_floor, base_noise)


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


def _has_chassis_stealth_metadata(entity: Mapping[str, Any]) -> bool:
    return any(
        isinstance(entity.get(k), Mapping) and entity.get(k)
        for k in ("nature", "cognition", "physiology", "appearance_profile")
    ) or bool(entity.get("lineage_id") or entity.get("locomotion") or entity.get("species_id"))


def _apply_chassis_per_mod(
    base_per: int,
    entity: Mapping[str, Any],
    *,
    current_minute: int = 720,
    is_dim_light: bool = False,
) -> int:
    if not _has_chassis_stealth_metadata(entity):
        return max(1, int(base_per))
    from mechanics.enemies.taxonomy import compute_chassis_stealth_modifiers

    mods = compute_chassis_stealth_modifiers(
        entity,
        current_minute=current_minute,
        is_dim_light=is_dim_light,
    )
    return max(1, int(base_per) + int(mods.get("per_mod") or 0))


def is_distraction_blocked_by_chassis(
    targets: Optional[Sequence[Mapping[str, Any]]],
    *,
    is_social_bluff: bool = False,
    current_minute: int = 720,
    is_dim_light: bool = False,
) -> bool:
    """Return True when a verbal/social distraction is blocked by `mindless` chassis cognition.

    Physical noise distractions (`is_social_bluff=False`) are never blocked by sapience immunity.
    """
    if not is_social_bluff or not targets:
        return False
    from mechanics.enemies.taxonomy import compute_chassis_stealth_modifiers

    any_checked = False
    for tgt in targets:
        if not isinstance(tgt, Mapping):
            continue
        any_checked = True
        mods = compute_chassis_stealth_modifiers(
            tgt,
            current_minute=current_minute,
            is_dim_light=is_dim_light,
        )
        if not mods.get("immune_to_social_distraction"):
            return False
    return any_checked


def _extract_intrinsic_per_from_entity(
    entity: Mapping[str, Any],
    *,
    world_seed: int = 0,
    scenario: str = "fantasy",
    current_minute: int = 720,
    is_dim_light: bool = False,
) -> int:
    """Resolve an NPC/sentry's explicit or procedural intrinsic `PER` (`1-10`) plus chassis modifiers."""
    t_stats = entity.get("stats") if isinstance(entity.get("stats"), Mapping) else entity
    for k in ("PER", "per", "per_"):
        if k in t_stats and t_stats[k] is not None:
            try:
                return _apply_chassis_per_mod(
                    max(1, int(t_stats[k])),
                    entity,
                    current_minute=current_minute,
                    is_dim_light=is_dim_light,
                )
            except (TypeError, ValueError):
                pass

    raw_basic = entity.get("basic_info")
    basic: Mapping[str, Any] = {}
    if isinstance(raw_basic, Mapping):
        basic = raw_basic
    elif isinstance(entity.get("basic_info_json"), str) and entity.get("basic_info_json"):
        try:
            parsed = json.loads(str(entity["basic_info_json"]))
            if isinstance(parsed, Mapping):
                basic = parsed
        except Exception:
            basic = {}

    ip = basic.get("intrinsic_profile")
    if isinstance(ip, Mapping) and isinstance(ip.get("stats"), Mapping) and ip["stats"].get("PER") is not None:
        try:
            return max(1, int(ip["stats"]["PER"]))
        except (TypeError, ValueError):
            pass

    name = str(entity.get("name") or "").strip()
    npc_id = str(entity.get("npc_id") or name or "sentry").strip().lower().replace(" ", "_")
    role = str(entity.get("role") or entity.get("occupation") or basic.get("role") or basic.get("occupation") or "").strip()
    grade = str(entity.get("grade") or basic.get("grade") or "").strip()
    faction_rank = int(entity.get("faction_rank") or basic.get("faction_rank") or 0)
    agent_tier = int(entity.get("agent_tier") or basic.get("agent_tier") or 0)
    race = str(entity.get("race") or basic.get("race") or "human").strip() or "human"
    age_group = normalize_age_group(entity.get("age_group") or basic.get("age_group")) or derive_age_group(
        grade=grade,
        role=role,
        social_role_type=str(entity.get("social_role_type") or basic.get("social_role_type") or ""),
        scen_key=scenario,
        agent_tier=agent_tier,
    )
    raw_traits = entity.get("traits") or entity.get("unlocked_traits") or basic.get("traits") or ()
    traits = tuple(str(t).strip() for t in raw_traits if str(t or "").strip()) if isinstance(raw_traits, Sequence) and not isinstance(raw_traits, (str, bytes)) else ()
    raw_override = entity.get("override_level") or basic.get("override_level")
    override_level = int(raw_override) if raw_override is not None else None
    tag_low = str(entity.get("anomalous_npc_tag") or basic.get("anomalous_npc_tag") or "").strip().lower()
    entity_type = str(
        entity.get("entity_type")
        or basic.get("entity_type")
        or ("special_agent" if (agent_tier > 0 or tag_low == "special_agent") else "civilian")
    ).strip().lower()
    if entity_type not in ("civilian", "special_agent", "minion", "standard", "elite", "miniboss", "boss"):
        entity_type = "special_agent" if agent_tier > 0 else "civilian"

    prof = generate_npc_intrinsic_profile(
        npc_id,
        world_seed=int(world_seed or 0),
        role=role,
        grade=grade,
        faction_rank=faction_rank,
        agent_tier=agent_tier,
        age_group=age_group,
        race=race,
        traits=traits,
        is_unique_proprietor=bool(entity.get("is_unique_proprietor") or basic.get("is_unique_proprietor")),
        has_hidden_secret=bool(entity.get("has_hidden_secret") or basic.get("hidden_secret") or basic.get("has_hidden_secret")),
        is_hidden_awakened=bool(entity.get("is_hidden_awakened") or basic.get("hidden_awakened") or basic.get("is_hidden_awakened")),
        is_anomalous_entity=bool(entity.get("is_anomalous_entity") or basic.get("is_anomalous_entity") or tag_low == "anomaly_entity"),
        is_folklore_local=bool(entity.get("is_folklore_local") or basic.get("is_folklore_local") or tag_low == "folklore_local"),
        entity_type=entity_type,
        scenario=scenario,
        override_level=override_level,
        long_lived_race_tokens=LONG_LIVED_RACE_TOKENS,
    )
    return _apply_chassis_per_mod(
        max(1, int((prof.get("stats") or {}).get("PER", 3) or 3)),
        entity,
        current_minute=current_minute,
        is_dim_light=is_dim_light,
    )


def _has_substantive_per_metadata(entity: Mapping[str, Any]) -> bool:
    """True when `entity` has explicit `PER` or profile metadata (not just a sparse name/id stub)."""
    t_stats = entity.get("stats") if isinstance(entity.get("stats"), Mapping) else entity
    for k in ("PER", "per", "per_"):
        if k in t_stats and t_stats[k] is not None:
            return True

    for key in ("role", "occupation", "grade"):
        if str(entity.get(key) or "").strip():
            return True
    if entity.get("override_level") is not None:
        return True
    if int(entity.get("agent_tier") or 0) > 0 or int(entity.get("faction_rank") or 0) > 0:
        return True

    raw_basic = entity.get("basic_info")
    basic: Mapping[str, Any] = {}
    if isinstance(raw_basic, Mapping):
        basic = raw_basic
    elif isinstance(entity.get("basic_info_json"), str) and entity.get("basic_info_json"):
        try:
            parsed = json.loads(str(entity["basic_info_json"]))
            if isinstance(parsed, Mapping):
                basic = parsed
        except Exception:
            basic = {}

    if isinstance(basic.get("intrinsic_profile"), Mapping) and basic["intrinsic_profile"].get("stats"):
        return True
    for key in ("role", "occupation", "grade"):
        if str(basic.get(key) or "").strip():
            return True
    if basic.get("override_level") is not None:
        return True
    if int(basic.get("agent_tier") or 0) > 0 or int(basic.get("faction_rank") or 0) > 0:
        return True

    return False


def resolve_highest_npc_per(
    present_npcs: Optional[Sequence[Mapping[str, Any]]] = None,
    *,
    target_entity: Optional[Mapping[str, Any]] = None,
    session: Optional[Mapping[str, Any]] = None,
    default_per: int = 3,
    current_minute: Optional[int] = None,
    is_dim_light: bool = False,
) -> int:
    """Resolve the highest intrinsic `PER` among present NPCs, enemies, or `target_entity`."""
    world_seed = int(session.get("world_seed") or session.get("id") or 0) if isinstance(session, Mapping) else 0
    scenario = str(session.get("scenario") or "fantasy") if isinstance(session, Mapping) else "fantasy"
    if current_minute is None:
        raw_min = session.get("current_minute") if isinstance(session, Mapping) else None
        eff_minute = int(720 if raw_min is None else raw_min)
    else:
        eff_minute = int(current_minute)

    if isinstance(target_entity, Mapping) and _has_substantive_per_metadata(target_entity):
        return _extract_intrinsic_per_from_entity(
            target_entity,
            world_seed=world_seed,
            scenario=scenario,
            current_minute=eff_minute,
            is_dim_light=is_dim_light,
        )

    candidates: List[Mapping[str, Any]] = []
    if present_npcs is not None:
        candidates.extend(c for c in present_npcs if isinstance(c, Mapping))
    elif isinstance(session, Mapping):
        for raw_e in (session.get("nearby_enemies") or session.get("monsters") or ()):
            if isinstance(raw_e, Mapping) and int(raw_e.get("hp", 1) or 0) > 0:
                candidates.append(raw_e)
        for raw_n in (session.get("current_npcs") or ()):
            if isinstance(raw_n, Mapping):
                candidates.append(raw_n)

    if isinstance(target_entity, Mapping) and candidates:
        t_low = str(target_entity.get("name") or target_entity.get("npc_id") or "").strip().lower()
        if t_low:
            matched = next(
                (
                    c for c in candidates
                    if t_low in str(c.get("name") or "").strip().lower()
                    or (str(c.get("name") or "").strip().lower() and str(c.get("name") or "").strip().lower() in t_low)
                    or t_low == str(c.get("npc_id") or "").strip().lower()
                ),
                None,
            )
            if matched is not None:
                return _extract_intrinsic_per_from_entity(
                    matched,
                    world_seed=world_seed,
                    scenario=scenario,
                    current_minute=eff_minute,
                    is_dim_light=is_dim_light,
                )

    if not candidates:
        if isinstance(target_entity, Mapping) and (target_entity.get("name") or target_entity.get("npc_id")):
            return _extract_intrinsic_per_from_entity(
                target_entity,
                world_seed=world_seed,
                scenario=scenario,
                current_minute=eff_minute,
                is_dim_light=is_dim_light,
            )
        return max(1, int(default_per or 3))

    return max(
        _extract_intrinsic_per_from_entity(
            cand,
            world_seed=world_seed,
            scenario=scenario,
            current_minute=eff_minute,
            is_dim_light=is_dim_light,
        )
        for cand in candidates
    )


def calculate_opposed_stealth_odds(
    actor_stats: Dict[str, Any],
    target_per: Optional[int] = None,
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
    target_statuses: Optional[Any] = None,
    session: Optional[Mapping[str, Any]] = None,
    present_npcs: Optional[Sequence[Mapping[str, Any]]] = None,
    target_entity: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes deterministic success chance for an opposed stealth contest.
    
    Returns:
        dict with odds, stealth_rating, perception_rating, dc_equivalent, modifiers
    """
    agi = _extract_actor_stat(actor_stats, "AGI", "agi", "agi_", cd.BASE_STAT_VALUE)
    luk = _extract_actor_stat(actor_stats, "LUK", "luk", "luk", cd.BASE_STAT_VALUE)
    if target_per is not None:
        sentry_per = max(1, int(target_per or 3))
    else:
        sentry_per = resolve_highest_npc_per(
            present_npcs,
            target_entity=target_entity,
            session=session,
            default_per=3,
            current_minute=current_minute,
        )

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

    has_low_light = False
    if lighting_mod > 0 and equipped_items:
        for eq_item in equipped_items:
            if not isinstance(eq_item, Mapping):
                continue
            eq_meta = _extract_item_stealth_meta(eq_item)
            eq_mod_b = resolve_item_mod_bonuses(eq_meta)
            if any(str(t or "").strip().lower() == "low_light_mitigation" for t in (eq_mod_b.get("functional_traits") or ())):
                has_low_light = True
                break
    low_light_bonus = 5 if (has_low_light and lighting_mod > 0) else 0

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

    # Status concealment bonus (capped at +20) and sentry Drowsy (-2) / Asleep witness skip
    _, status_conceal_bonus = _aggregate_status_stealth_modifiers(actor_stats)
    bp_stealth_bonus = 0
    bp_stealth_noise_delta = 0
    bp_stealth_edge = 0
    if isinstance(actor_stats, Mapping):
        bp_stealth_bonus = int(actor_stats.get("_bp_stealth_bonus", 0) or 0)
        bp_stealth_noise_delta = int(actor_stats.get("_bp_stealth_noise_delta", 0) or 0)
        bp_stealth_edge = int(actor_stats.get("_bp_stealth_edge", 0) or 0)
    eff_action_noise = max(0, int(action_noise or 0) + bp_stealth_noise_delta)
    eff_agi = agi + bp_stealth_edge
    target_asleep = is_npc_asleep_for_witness(target_statuses)
    drowsy_penalty = 2 if (not target_asleep and _has_active_status_name(target_statuses, "drowsy")) else 0

    # Net ratings
    stealth_rating = (
        (eff_agi * 10)
        + (luk * 2)
        + gear_stealth_bonus
        + bp_stealth_bonus
        + status_conceal_bonus
        + cover_rating
        - armor_noise
        + optical_concealment
        + low_light_bonus
        + crowd_mod
        - companion_penalty
        - eff_action_noise
        - dc_mod_penalty
        + env_cap_adjust
    )
    if target_asleep:
        perception_rating = 0
        diff = stealth_rating
        success_pct = 95
    else:
        perception_rating = max(0, (sentry_per * 10) + alert_vigilance - drowsy_penalty)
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
        "status_conceal_bonus": status_conceal_bonus,
        "drowsy_detection_penalty": -drowsy_penalty if drowsy_penalty else 0,
        "target_asleep": target_asleep,
        "passive_witness_skipped": target_asleep,
        "cover_bonus": safe_cover_bonus,
        "cover_rating": cover_rating,
        "companion_penalty": companion_penalty,
        "companion_noise_penalty": companion_penalty,
        "lighting_mod": lighting_mod,
        "low_light_bonus": low_light_bonus,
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
    target_per: Optional[int] = None,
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
    target_statuses: Optional[Any] = None,
    session: Optional[Mapping[str, Any]] = None,
    present_npcs: Optional[Sequence[Mapping[str, Any]]] = None,
    target_entity: Optional[Mapping[str, Any]] = None,
    allow_pyrrhic: bool = False,
    zero_crit_fail_at_50: bool = False,
    crit_fail_soften_chance: float = 0.0,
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
        target_statuses=target_statuses,
        session=session,
        present_npcs=present_npcs,
        target_entity=target_entity,
    )

    chance = odds["success_chance"]
    dc = odds["virtual_dc"]
    eff_mode = "off" if (check_mode == "always_pyrrhic_success" and not allow_pyrrhic) else check_mode

    if eff_mode == "always_success":
        result = CheckResult(chance=100, roll=50.0, tier="success", tier_label="Success", succeeded=True, requirement=dc)
        return result, odds
    if eff_mode == "always_fail":
        result = CheckResult(chance=0, roll=50.0, tier="fail", tier_label="Failure", succeeded=False, requirement=dc)
        return result, odds
    if eff_mode == "always_crit_success":
        result = CheckResult(chance=100, roll=99.0, tier="crit_success", tier_label="Critical Success", succeeded=True, requirement=dc)
        return result, odds
    if eff_mode == "always_crit_fail":
        result = CheckResult(chance=0, roll=1.0, tier="crit_fail", tier_label="Critical Failure", succeeded=False, requirement=dc)
        return result, odds
    if eff_mode == "always_pyrrhic_success":
        result = CheckResult(
            chance=chance,
            roll=50.0,
            tier="partial_success",
            tier_label="Pyrrhic Success",
            succeeded=True,
            requirement=dc,
            pyrrhic_eligible=True,
        )
        return result, odds

    from mechanics.system.skill_check import (
        PYRRHIC_MIN_CHANCE,
        classify_middle_band_roll,
        compute_effective_crit_slivers,
    )

    pyrrhic_eligible = bool(allow_pyrrhic and chance >= PYRRHIC_MIN_CHANCE and chance < 100)
    crit_success_pct, crit_fail_pct = compute_effective_crit_slivers(
        chance,
        luck,
        eff_mode,
        allow_pyrrhic=allow_pyrrhic,
        zero_crit_fail_at_50=bool(zero_crit_fail_at_50),
    )

    roll = random.uniform(0, 100)

    if roll < crit_fail_pct:
        soften_ch = max(0.0, min(1.0, float(crit_fail_soften_chance or 0.0)))
        if soften_ch > 0.0 and random.random() < soften_ch:
            result = CheckResult(
                chance=chance,
                roll=roll,
                tier="fail",
                tier_label="Failure",
                succeeded=False,
                requirement=dc,
                softened_by_luck=True,
                pyrrhic_eligible=pyrrhic_eligible,
            )
            return result, odds
        result = CheckResult(
            chance=chance,
            roll=roll,
            tier="crit_fail",
            tier_label="Critical Failure",
            succeeded=False,
            requirement=dc,
            pyrrhic_eligible=pyrrhic_eligible,
        )
        return result, odds
    if roll > 100 - crit_success_pct:
        result = CheckResult(
            chance=chance,
            roll=roll,
            tier="crit_success",
            tier_label="Critical Success",
            succeeded=True,
            requirement=dc,
            pyrrhic_eligible=pyrrhic_eligible,
        )
        return result, odds

    band = max(0.001, 100 - crit_fail_pct - crit_success_pct)
    rescaled = (roll - crit_fail_pct) / band * 100

    tier, tier_label, succeeded = classify_middle_band_roll(
        rescaled,
        chance,
        allow_pyrrhic=allow_pyrrhic,
    )
    result = CheckResult(
        chance=chance,
        roll=roll,
        tier=tier,
        tier_label=tier_label,
        succeeded=succeeded,
        requirement=dc,
        pyrrhic_eligible=pyrrhic_eligible,
    )

    return result, odds
