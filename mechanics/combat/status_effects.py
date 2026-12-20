"""mechanics/combat/status_effects.py

First-class status effect lifecycle engine for Hikayat Phase 3 Combat Evolution.
Handles typed StatusEffectInstance normalization, intensity stacking on DoTs,
non-stacking hard crowd-control guardrails, defensive gear immunities, and turn timer ticks.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

from .types import StatusEffectInstance

STATUS_STUDY_FATIGUE = "Study Fatigue"
STATUS_MENTAL_BURNOUT = "Mental Burnout"
STATUS_REFRESHED_MIND = "Refreshed Mind"

CLASSROOM_EFFORT_STATUS_TAGS: Set[str] = {
    STATUS_STUDY_FATIGUE.lower(),
    STATUS_MENTAL_BURNOUT.lower(),
    STATUS_REFRESHED_MIND.lower(),
}
CLASSROOM_EFFORT_DURATION_MINUTES = 180

# Set of hard crowd-control conditions that must never stack intensity (duration refresh only)
HARD_CC_NAMES: Set[str] = {
    "stunned", "stun", "prone", "staggered", "incapacitated",
    "paralyzed", "frozen", "asleep", "sleep", "unconscious"
}

# Base potencies and classifications for damage-over-time conditions
DOT_CONFIG: Dict[str, Tuple[float, float]] = {
    # tag: (base_potency, default_duration)
    "poison": (10.0, 3.0),
    "venom": (10.0, 3.0),
    "burn": (8.0, 3.0),
    "ignite": (8.0, 3.0),
    "bleed": (6.0, 3.0),
    "acid": (7.0, 3.0),
    "corrosive": (7.0, 3.0),
}

# Intensity multipliers: +50% per stack above stack 1
INTENSITY_MULTIPLIERS: Dict[int, float] = {
    1: 1.0,
    2: 1.5,
    3: 2.0,
}

# Tag keywords for non-combat / persistent conditions
NON_COMBAT_KEYWORDS: Set[str] = {
    "sensitive", "flustered", "breathless", "exhausted", "recovering",
    "rested", "drunk", "full", "smitten", "heartbroken", "aroused",
    "study fatigue", "mental burnout", "refreshed mind",
}


def normalize_status_effect(
    raw: Union[str, Dict[str, Any], StatusEffectInstance],
    source: str = ""
) -> StatusEffectInstance:
    """Converts a raw string or dictionary into a normalized StatusEffectInstance.

    Args:
        raw: Raw status effect tag (e.g. 'Poisoned [2 turns]') or dictionary.
        source: Entity or spell identifier that inflicted this condition.

    Returns:
        Structured StatusEffectInstance conforming to canonical schema.
    """
    if isinstance(raw, dict):
        raw_name = str(raw.get("name", "")).strip() or "Unknown"
        metadata = dict(raw.get("metadata") or {})
        if "[" in raw_name:
            metadata.setdefault("raw_tag", raw_name)
        clean_dict_name = re.sub(r"\s*\[.*?\]", "", raw_name).strip()
        name = clean_dict_name or raw_name
        category = raw.get("category", "combat")
        duration_type = raw.get("duration_type", "turns")
        rem_raw = raw.get("remaining_duration")
        if rem_raw is None:
            rem_raw = raw.get("duration", 2)
        remaining = int(rem_raw) if rem_raw is not None else 2

        max_dur_raw = raw.get("max_duration")
        max_duration = int(max_dur_raw) if max_dur_raw is not None else max(1, remaining)

        int_raw = raw.get("intensity_stacks")
        intensity = max(1, min(3, int(int_raw) if int_raw is not None else 1))

        pot_raw = raw.get("potency")
        potency = float(pot_raw) if pot_raw is not None else 0.0

        src = str(raw.get("source") or source or "").strip()

        # Auto-compute potency if not explicitly set for DoTs
        if potency == 0.0:
            name_lower = name.lower()
            for k, (base_p, _) in DOT_CONFIG.items():
                if k in name_lower:
                    potency = base_p
                    break

        return StatusEffectInstance(
            name=name,
            category=category,
            duration_type=duration_type,
            remaining_duration=remaining,
            max_duration=max_duration,
            duration=remaining,
            intensity_stacks=intensity,
            potency=potency,
            source=src,
            metadata=metadata,
        )

    # Legacy string normalization path
    raw_str = str(raw).strip()
    name_str = raw_str
    remaining_duration = 2
    max_duration = 2
    duration_type = "turns"
    category = "combat"

    eff_lower = raw_str.lower()
    turn_match = None

    # Minute-based tags (e.g. "Refractory Recovery [15 min]")
    min_match = re.search(r"\[(\d+)\s*(?:min|m)\]", raw_str, re.IGNORECASE)
    if min_match:
        remaining_duration = int(min_match.group(1))
        max_duration = remaining_duration
        duration_type = "minutes"
        category = "social" if "refractory" not in eff_lower else "intimate"
        name_str = raw_str[:min_match.start()].strip()
    else:
        # Turn-based tags (e.g. "Poisoned [3 turns]")
        turn_match = re.search(r"\[(\d+)\s*turns?\]", raw_str, re.IGNORECASE)
        if turn_match:
            remaining_duration = int(turn_match.group(1))
            max_duration = remaining_duration
            duration_type = "turns"
            name_str = raw_str[:turn_match.start()].strip()
        elif any(k in eff_lower for k in NON_COMBAT_KEYWORDS):
            category = "social" if "aroused" not in eff_lower else "intimate"
            if "study fatigue" in eff_lower or "refreshed mind" in eff_lower:
                duration_type = "minutes"
                remaining_duration = CLASSROOM_EFFORT_DURATION_MINUTES
                max_duration = CLASSROOM_EFFORT_DURATION_MINUTES
            else:
                duration_type = "permanent"
                remaining_duration = -1
                max_duration = -1

        # Strip any internal modifier brackets (e.g. [+6 DT, +30% Block] or [-10% ACC]) from name_str
        clean_name = re.sub(r"\s*\[.*?\]", "", name_str).strip()
        if clean_name:
            name_str = clean_name

    # Base potency for recognized DoT types
    potency = 0.0
    for k, (base_p, default_dur) in DOT_CONFIG.items():
        if k in eff_lower:
            potency = base_p
            if duration_type == "turns" and not turn_match:
                remaining_duration = int(default_dur)
                max_duration = int(default_dur)
            break

    # Stagger metadata & bracket modifier preservation for attribute parsing
    metadata: Dict[str, Any] = {}
    if "[" in raw_str:
        metadata["raw_tag"] = raw_str
    if "stagger" in eff_lower:
        metadata["stagger_vulnerable"] = True
        metadata["damage_taken_mult"] = 1.25

    return StatusEffectInstance(
        name=name_str or raw_str,
        category=category,  # type: ignore[arg-type]
        duration_type=duration_type,  # type: ignore[arg-type]
        remaining_duration=remaining_duration,
        max_duration=max_duration,
        duration=remaining_duration,
        intensity_stacks=1,
        potency=potency,
        source=source,
        metadata=metadata,
    )


def normalize_status_list(effects: Any, source: str = "") -> List[StatusEffectInstance]:
    """Converts a raw status container (list, JSON str, dict, or mixed) into clean StatusEffectInstance items."""
    if not effects:
        return []
    raw_items: List[Any]
    if isinstance(effects, str):
        s = effects.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                raw_items = parsed if isinstance(parsed, list) else [parsed]
            except Exception:
                raw_items = [s]
        else:
            raw_items = [s]
    elif isinstance(effects, dict):
        raw_items = [effects]
    elif isinstance(effects, (list, tuple, set)):
        raw_items = list(effects)
    else:
        return []

    normalized: List[StatusEffectInstance] = []
    for item in raw_items:
        if item is None:
            continue
        if isinstance(item, str) and not item.strip():
            continue
        if isinstance(item, dict) and not str(item.get("name", "")).strip():
            continue
        normalized.append(normalize_status_effect(item, source=source))
    return normalized


MAX_ACTIVE_STATUS_EFFECTS = 6


def _evict_oldest_status_if_full(effects_list: List[Any], max_count: int = MAX_ACTIVE_STATUS_EFFECTS) -> None:
    """Keep active status effects bounded to `max_count` by evicting oldest expendable turn-based tags."""
    while len(effects_list) >= max_count:
        evict_idx = -1
        for i, item in enumerate(effects_list):
            inst = normalize_status_effect(item)
            nm_low = inst["name"].lower()
            if inst.get("duration_type") == "turns" and not any(
                prot in nm_low for prot in ("enraged", "breached", "staggered", "stunned", "paralyzed", "frozen", "asleep")
            ):
                evict_idx = i
                break
        if evict_idx < 0:
            for i, item in enumerate(effects_list):
                inst = normalize_status_effect(item)
                if inst.get("duration_type") == "turns" and "enraged" not in inst["name"].lower():
                    evict_idx = i
                    break
        if evict_idx < 0:
            evict_idx = 0
        effects_list.pop(evict_idx)


def apply_status_effect(
    entity: Dict[str, Any],
    effect: Union[str, Dict[str, Any], StatusEffectInstance],
    source: str = "",
    target_attrs: Optional[Dict[str, Any]] = None,
    combat_log: Optional[List[str]] = None,
) -> bool:
    """Applies a status effect to an entity with immunity checks and stacking rules.

    Stacking rules:
      - DoTs & Stat Debuffs: Refreshes duration to max, increments intensity_stacks (+1, max 3).
      - Hard CC: Refreshes duration to max, keeps intensity_stacks locked at 1.
      - Other effects: Refreshes duration.

    Args:
        entity: The target combatant or character dict.
        effect: String tag or StatusEffectInstance dict.
        source: Attacker or spell source tag.
        target_attrs: Attributes dict containing gear tags / immunity flags.
        combat_log: Optional narrative action log.

    Returns:
        True if successfully applied, False if repelled by immunity.
    """
    if not isinstance(entity, dict):
        return False

    instance = normalize_status_effect(effect, source=source)
    name_lower = instance["name"].lower()

    # Defensive gear immunity checks (Hazmat / Gas Mask against toxic hazards)
    attrs = target_attrs or {}
    target_tags: Set[str] = set(attrs.get("tags", [])) | set(attrs.get("gear_tags", []))
    for existing in entity.get("status_effects", []):
        if isinstance(existing, dict):
            target_tags.update(existing.get("name", "").lower().split())
        elif isinstance(existing, str):
            target_tags.update(existing.lower().split())

    is_toxic = any(k in name_lower for k in ("poison", "toxic", "acid", "corros", "gas", "suffocat", "chemical", "radiation", "fallout"))
    if is_toxic:
        hazmat_active = any(t in target_tags for t in ("hazmat", "gas_mask", "gas_immune", "environmental_isolation", "sealed_environment"))
        if hazmat_active:
            target_name = entity.get("name", "The target")
            if combat_log is not None:
                combat_log.append(f"🛡️ **{target_name}**'s sealed Hazmat gear repelled the toxic hazard (*{instance['name']}*)!")
            return False

    # Ensure status_effects list exists
    effects_list = entity.get("status_effects")
    if not isinstance(effects_list, list):
        effects_list = []
        entity["status_effects"] = effects_list

    # Search for matching existing condition
    for idx, existing in enumerate(effects_list):
        existing_inst = normalize_status_effect(existing)
        if existing_inst["name"].lower() == name_lower:
            # Refresh duration to maximum
            refreshed_duration = max(existing_inst["remaining_duration"], instance["max_duration"])
            existing_inst["remaining_duration"] = refreshed_duration
            existing_inst["duration"] = refreshed_duration
            existing_inst["max_duration"] = max(existing_inst["max_duration"], instance["max_duration"])

            is_hard_cc = any(cc in name_lower for cc in HARD_CC_NAMES)
            if is_hard_cc:
                # CC intensity stacks remain locked at 1
                existing_inst["intensity_stacks"] = 1
            else:
                # DoT / debuff intensity increments up to 3 stacks (+50% per stack)
                cur_stacks = existing_inst.get("intensity_stacks", 1)
                existing_inst["intensity_stacks"] = min(3, cur_stacks + 1)

            # Preserve or update metadata
            if instance.get("metadata"):
                existing_inst.setdefault("metadata", {}).update(instance["metadata"])

            effects_list[idx] = existing_inst
            return True

    # New condition: enforce max active status cap before appending normalized instance
    _evict_oldest_status_if_full(effects_list, MAX_ACTIVE_STATUS_EFFECTS)
    effects_list.append(instance)
    return True


def tick_status_instance_timers(
    entity: Dict[str, Any],
    non_lethal_mode: bool = False,
    *,
    is_wet: bool = False,
    weather_archetype: str = "",
) -> Dict[str, Any]:
    """Ticks turn timers on active status effects and applies DoT damage.

    Calculates DoT damage based on potency and intensity stacks:
      - 1 stack:  1.0x potency
      - 2 stacks: 1.5x potency
      - 3 stacks: 2.0x potency

    Damage is deducted from temp_hp first, then hp (clamped at 0, or 1 HP when
    non_lethal_mode, sparring, or requires_non_lethal_subdue is active).
    Combat turn timers decrement by 1. Effects reaching 0 turns are expired.
    Non-combat, minute-based, and permanent conditions are preserved.

    Returns:
        The mutated entity dict.
    """
    raw_effects = entity.get("status_effects")
    if not raw_effects:
        return entity

    if isinstance(raw_effects, str):
        try:
            effects = json.loads(raw_effects) if raw_effects.strip().startswith("[") else [raw_effects]
        except Exception:
            effects = [raw_effects]
    else:
        effects = list(raw_effects)

    new_effects: List[Any] = []
    total_dot = 0.0
    rain_quench = bool(
        is_wet
        or bool(entity.get("is_wet"))
        or str(weather_archetype or "").strip().lower() in ("heavy_rain", "thunderstorm")
    )

    for eff in effects:
        inst = normalize_status_effect(eff)
        name_lower = inst["name"].lower()
        eff_lower = eff.lower() if isinstance(eff, str) else name_lower
        is_fire_burn = ("burn" in name_lower or "ignite" in name_lower) and not (
            "corrosive" in name_lower or "acid" in name_lower
        )
        quenched_this_effect = bool(rain_quench and is_fire_burn)
        timer_step = 2 if quenched_this_effect else 1

        # Check for DoT damage accumulation
        if inst["potency"] > 0.0:
            stacks = inst.get("intensity_stacks", 1)
            mult = INTENSITY_MULTIPLIERS.get(stacks, 1.0 + 0.5 * (stacks - 1))
            potency_tick = inst["potency"] * (0.5 if quenched_this_effect else 1.0)
            total_dot += potency_tick * mult

        # Check if timer tag already exists on raw string: "Stunned [2 turns]"
        if isinstance(eff, str):
            # 1. Social / Intimate tags that must NOT be managed by combat turn tick:
            # Aroused is managed exclusively by intimate excitement decay and physical state reducer
            if "aroused" in eff_lower:
                new_effects.append(eff)
                continue

            # 2. Minute-based tags (Refractory Recovery [X min], Satisfied [X min], etc.)
            if re.search(r"\[\d+\s*(?:min|m)\]", eff, re.IGNORECASE) or any(k in eff_lower for k in ("refractory", "satisfied")):
                new_effects.append(eff)
                continue

            # 3. Check for existing turn bracket
            match = re.search(r"\s*\[(\d+)\s*turns?\]$", eff, re.IGNORECASE)
            if match:
                turns = int(match.group(1)) - timer_step
                base = eff[:match.start()].strip()
                if turns > 0:
                    new_effects.append(f"{base} [{turns} turn{'s' if turns != 1 else ''}]")
            else:
                # Non-combat or persistent condition checks: do not attach turn timers to social/exploration traits
                if any(k in eff_lower for k in NON_COMBAT_KEYWORDS):
                    new_effects.append(eff)
                else:
                    # New combat effect without timer - attach default 2-turn timer (or 1 if quenched by rain)
                    init_turns = 1 if quenched_this_effect else 2
                    new_effects.append(f"{eff} [{init_turns} turn{'s' if init_turns != 1 else ''}]")
            continue

        # Dict instance handling
        if inst["name"].lower() == "aroused":
            new_effects.append(inst)
            continue

        # Social / Intimate / Minute tags do not tick down on combat turns
        if inst["category"] in ("social", "intimate") or inst["duration_type"] in ("minutes", "permanent"):
            new_effects.append(inst)
            continue

        # Decrement turn duration for dict instances
        remaining = inst["remaining_duration"] - timer_step
        if remaining > 0:
            inst["remaining_duration"] = remaining
            inst["duration"] = remaining
            if isinstance(eff, dict):
                eff["remaining_duration"] = remaining
                eff["duration"] = remaining
            new_effects.append(inst)
        # If remaining <= 0: effect has expired, do not append to new_effects

    # Apply aggregated DoT damage
    dmg_int = int(round(total_dot))
    if dmg_int > 0:
        temp = int(entity.get("temp_hp") or 0)
        actual = dmg_int
        if temp > 0:
            if temp >= dmg_int:
                entity["temp_hp"] = temp - dmg_int
                actual = 0
            else:
                actual = dmg_int - temp
                entity["temp_hp"] = 0
        cur_hp = int(entity.get("hp") or 0)
        requires_dot_mercy = bool(
            non_lethal_mode
            or entity.get("sparring")
            or entity.get("is_subdued_ready")
            or entity.get("is_subdued")
            or entity.get("requires_non_lethal_subdue")
        )
        if requires_dot_mercy and cur_hp > 0:
            new_hp = max(1, cur_hp - actual)
            entity["hp"] = new_hp
            if new_hp == 1 and (cur_hp - actual) < 1:
                entity["is_subdued_ready"] = True
        else:
            entity["hp"] = max(0, cur_hp - actual)

    entity["status_effects"] = new_effects
    return entity


def format_status_badge(
    effect: Union[str, Dict[str, Any], StatusEffectInstance],
    include_duration: bool = False,
) -> str:
    """Formats a player-facing status badge string without raw numerical stat leakage."""
    inst = normalize_status_effect(effect)
    clean_name = re.sub(r"\s*\[.*?\]", "", inst["name"]).strip() or inst["name"]
    stacks = inst.get("intensity_stacks", 1)
    stack_suffix = f" x{stacks}" if stacks > 1 else ""
    dur_suffix = ""
    if include_duration and inst.get("duration_type") == "turns":
        rem = int(inst.get("remaining_duration", 0) or 0)
        if rem > 0:
            dur_suffix = f" ({rem}t)"
    elif include_duration and inst.get("duration_type") == "minutes":
        rem = int(inst.get("remaining_duration", 0) or 0)
        if rem > 0:
            dur_suffix = f" ({rem}m)"
    return f"[{clean_name}{stack_suffix}{dur_suffix}]"


def get_status_stat_modifiers(entity: Dict[str, Any]) -> Dict[str, float]:
    """Calculates active stat, damage, and accuracy modifiers from status effects."""
    mods: Dict[str, float] = {
        "damage_taken_mult": 1.0,
        "damage_dealt_mult": 1.0,
        "accuracy_mult": 1.0,
        "accuracy_bonus": 0.0,
    }
    effects = entity.get("status_effects", [])
    if not isinstance(effects, list):
        return mods

    for eff in effects:
        if eff is None or (isinstance(eff, str) and not eff.strip()):
            continue
        inst = normalize_status_effect(eff)
        name_lower = inst["name"].lower()
        if "stagger" in name_lower:
            mods["damage_taken_mult"] *= 1.25
        if "weakened" in name_lower or "enfeebled" in name_lower:
            mods["damage_dealt_mult"] *= 0.8
        if "demoralized" in name_lower:
            mods["damage_dealt_mult"] *= 0.85
        if "enraged" in name_lower:
            mods["damage_dealt_mult"] *= 1.30
        if "blinded" in name_lower:
            mods["accuracy_mult"] *= 0.6
        if "weakpoint analyzed" in name_lower:
            mods["accuracy_bonus"] += 15.0
        if "swarmed" in name_lower:
            mods["accuracy_bonus"] -= 10.0
        if "exposed" in name_lower:
            mods["damage_taken_mult"] *= 1.15
        if any(k in name_lower for k in ("cryo_chill", "cryo chill", "deep_freeze", "deep freeze", "marrow_frost", "marrow frost", "chilled")):
            mods["accuracy_bonus"] -= 8.0
            mods["damage_dealt_mult"] *= 0.92
        if "dread_chill" in name_lower or "dread chill" in name_lower:
            mods["damage_dealt_mult"] *= 0.90
        if "emp_static" in name_lower or "emp static" in name_lower:
            mods["accuracy_bonus"] -= 10.0
            mods["damage_dealt_mult"] *= 0.90
        if any(k in name_lower for k in ("smog_irritation", "smog irritation", "radiation_glare", "radiation glare")):
            mods["accuracy_bonus"] -= 10.0
        if "radiation_sickness" in name_lower or "radiation sickness" in name_lower:
            mods["damage_taken_mult"] *= 1.10
            mods["damage_dealt_mult"] *= 0.92

    return mods


def _coerce_status_entries(raw: Any) -> List[Any]:
    """Coerces a raw status container (list, tuple, set, JSON string, or single str) into a list."""
    if not raw:
        return []
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return []
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                return list(parsed) if isinstance(parsed, list) else [parsed]
            except Exception:
                return [s]
        return [s]
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, (list, tuple, set)):
        return list(raw)
    return []


def _extract_status_name(item: Any) -> str:
    """Extracts clean status tag name without bracket modifiers or duration suffixes."""
    if isinstance(item, dict):
        raw_name = str(item.get("name") or (item.get("metadata") or {}).get("raw_tag") or "").strip()
    else:
        raw_name = str(item or "").strip()
    if not raw_name:
        return ""
    clean = re.sub(r"\s*\[.*?\]", "", raw_name).strip()
    return clean or raw_name


def _build_classroom_status_instance(
    tag_name: str,
    *,
    now_minute: int,
    duration_minutes: Optional[int],
) -> StatusEffectInstance:
    """Constructs a canonical StatusEffectInstance for classroom effort tags."""
    cur_min = int(now_minute)
    if duration_minutes is not None:
        dur = int(duration_minutes)
        return StatusEffectInstance(
            name=tag_name,
            category="social",
            duration_type="minutes",
            remaining_duration=dur,
            max_duration=dur,
            duration=dur,
            intensity_stacks=1,
            potency=0.0,
            source="classroom_effort",
            metadata={
                "raw_tag": f"{tag_name} [{dur} min]",
                "applied_at_minute": cur_min,
                "expires_at_minute": cur_min + dur,
            },
        )
    return StatusEffectInstance(
        name=tag_name,
        category="social",
        duration_type="permanent",
        remaining_duration=-1,
        max_duration=-1,
        duration=-1,
        intensity_stacks=1,
        potency=0.0,
        source="classroom_effort",
        metadata={
            "raw_tag": tag_name,
            "applied_at_minute": cur_min,
            "clears_on": "rest_sleep",
        },
    )


def apply_classroom_effort_status(
    status_effects: List[Any],
    effort: str,
    now_minute: int,
) -> Dict[str, Any]:
    """Applies classroom effort status transitions without colliding with sleep-deprivation tags.

    Rules:
      - ``"extra"`` (first time): applies ``Study Fatigue`` [180 min] (`expires_at_minute = now_minute + 180`).
      - ``"extra"`` (when ``Study Fatigue`` or ``Mental Burnout`` is present): upgrades to ``Mental Burnout``
        (persists until ``rest_sleep`` clears it).
      - ``"daydream"``: replaces ``Study Fatigue`` with ``Refreshed Mind`` [180 min], clears mild
        ``"Fatigued"`` (never touching ``"Exhausted"`` / ``"Delirious"`` / ``"Mental Burnout"``),
        and signals ``hp_mp_restore_pct = 0.15``.
    """
    entries = _coerce_status_entries(status_effects)
    effort_low = str(effort or "").strip().lower()
    cur_min = int(now_minute)

    if effort_low == "extra":
        existing_low = {_extract_status_name(e).lower() for e in entries}
        has_study_fatigue = STATUS_STUDY_FATIGUE.lower() in existing_low
        has_burnout = STATUS_MENTAL_BURNOUT.lower() in existing_low
        drop_tags = {
            STATUS_STUDY_FATIGUE.lower(),
            STATUS_MENTAL_BURNOUT.lower(),
            STATUS_REFRESHED_MIND.lower(),
        }
        updated = [e for e in entries if _extract_status_name(e).lower() not in drop_tags]
        if has_study_fatigue or has_burnout:
            updated.append(
                _build_classroom_status_instance(
                    STATUS_MENTAL_BURNOUT,
                    now_minute=cur_min,
                    duration_minutes=None,
                )
            )
            return {
                "status_effects": updated,
                "hp_mp_restore_pct": 0.0,
                "cleared_fatigued": False,
                "applied_tag": STATUS_MENTAL_BURNOUT,
            }
        updated.append(
            _build_classroom_status_instance(
                STATUS_STUDY_FATIGUE,
                now_minute=cur_min,
                duration_minutes=CLASSROOM_EFFORT_DURATION_MINUTES,
            )
        )
        return {
            "status_effects": updated,
            "hp_mp_restore_pct": 0.0,
            "cleared_fatigued": False,
            "applied_tag": STATUS_STUDY_FATIGUE,
        }

    if effort_low == "daydream":
        cleared_fatigued = False
        updated: List[Any] = []
        drop_tags = {STATUS_STUDY_FATIGUE.lower(), STATUS_REFRESHED_MIND.lower()}
        for e in entries:
            nm_low = _extract_status_name(e).lower()
            if nm_low == "fatigued":
                cleared_fatigued = True
                continue
            if nm_low in drop_tags:
                continue
            updated.append(e)
        updated.append(
            _build_classroom_status_instance(
                STATUS_REFRESHED_MIND,
                now_minute=cur_min,
                duration_minutes=CLASSROOM_EFFORT_DURATION_MINUTES,
            )
        )
        return {
            "status_effects": updated,
            "hp_mp_restore_pct": 0.15,
            "cleared_fatigued": cleared_fatigued,
            "applied_tag": STATUS_REFRESHED_MIND,
        }

    return {
        "status_effects": list(entries),
        "hp_mp_restore_pct": 0.0,
        "cleared_fatigued": False,
        "applied_tag": None,
    }


def expire_timed_status_effects(status_effects: Sequence[Any], now_minute: int) -> List[Any]:
    """Removes minute-timed status instances whose ``metadata['expires_at_minute'] <= now_minute``."""
    cur_min = int(now_minute)
    kept: List[Any] = []
    for entry in _coerce_status_entries(status_effects):
        if isinstance(entry, dict):
            meta = entry.get("metadata")
            exp_val = meta.get("expires_at_minute") if isinstance(meta, dict) else None
            if exp_val is not None:
                try:
                    if int(exp_val) <= cur_min:
                        continue
                except (TypeError, ValueError):
                    pass
        kept.append(entry)
    return kept


def clear_classroom_fatigue_statuses(
    status_effects: Sequence[Any],
    *,
    reason: str = "rest_sleep",
) -> Dict[str, Any]:
    """Clears classroom effort status tags for recovery actions.

    - Cafeteria/vending food, nurse visit, and nap clear ``Study Fatigue`` cleanly while
      leaving ``Mental Burnout`` intact.
    - Full sleep (``sleep``, ``rest_sleep``, ``overnight``, ``rest_until_morning``) clears
      both ``Study Fatigue`` and ``Mental Burnout``.
    """
    reason_low = str(reason or "rest_sleep").strip().lower()
    if reason_low in ("sleep", "rest_sleep", "overnight", "rest_until_morning"):
        clear_targets = {STATUS_STUDY_FATIGUE.lower(), STATUS_MENTAL_BURNOUT.lower()}
    else:
        clear_targets = {STATUS_STUDY_FATIGUE.lower()}

    kept: List[Any] = []
    cleared_tags: List[str] = []
    for entry in _coerce_status_entries(status_effects):
        nm = _extract_status_name(entry)
        if nm.lower() in clear_targets:
            cleared_tags.append(nm)
            continue
        kept.append(entry)
    return {
        "status_effects": kept,
        "cleared_tags": cleared_tags,
    }


def get_status_spell_mp_cost_delta(status_effects: Any) -> int:
    """Returns extra spell MP cost (+2) when Study Fatigue or Mental Burnout is active."""
    entries = _coerce_status_entries(status_effects)
    for entry in entries:
        nm_low = _extract_status_name(entry).lower()
        if nm_low in (STATUS_STUDY_FATIGUE.lower(), STATUS_MENTAL_BURNOUT.lower()):
            return 2
    return 0
