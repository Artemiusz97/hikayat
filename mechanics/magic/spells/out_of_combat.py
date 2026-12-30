"""Layer-2 Out-of-Combat Spell Casting Engine & Exploit Guards.

Supports Arcane, Steampunk, Tech Protocol, Awakened Warden/Catalyst/Vanguard/Breaker,
and equipped Relic spells outside combat. Enforces:
- 3-Pip Ultimates, 0-MP Awakened basics, and 0-MP Pacts blocked OOC.
- ``clarity_t3_st`` / ``mana_tide_t2_st`` locked to ``"standard"`` Cast Mode, blocked at
  full MP, and gated by a 60-minute cooldown (``last_ooc_meditation_minute``).
- ``aegis_ward_t3_st`` & wards use ``max(current_temp_hp, new_ward)`` ceiling.
- ``elemental_imbue_t3_st`` lasts 60 in-game minutes OOC (defaulting to catalyst element
  in ``arcane``/``steampunk``, or ``"electric"`` in ``tech_protocol``).
- Hybrid Catalyst ``Resonance Scan``: reveals hidden weaknesses immediately when an
  anomaly is present, OR primes ``resonance_scan_until_minute = now + 60`` when clear
  (blocked if already active).
- Strictly qualitative, zero-number stage directions for the Narrator LLM.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Mapping, Sequence

from mechanics.combat.attributes import calculate_combat_attributes
from mechanics.combat.status_effects import (
    CLEANSEABLE_NEGATIVE_SOCIAL_NAMES,
    is_weapon_coating_status,
    lookup_status_registry_entry,
    normalize_status_effect,
)
from mechanics.items.consumables.effects import compute_abs_minute_day0
from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

from .arts import canonicalize_art, resolve_spell_system_mode
from .catalog import CAST_MODES, canonicalize_spell_id
from .kits import compute_effective_spell_mp_cost

OOC_MEDITATION_COOLDOWN_MINUTES = 60
OOC_IMBUE_DURATION_MINUTES = 60
OOC_RESONANCE_SCAN_MINUTES = 60

_NEGATIVE_STATUS_TOKENS: tuple[str, ...] = (
    "bleed", "poison", "burn", "ignite", "stun", "weak", "blind",
    "chill", "frost", "froz", "curse", "disrupt", "slow", "expos",
    "crippl", "shaken", "disorient", "confus", "corrod", "demoraliz",
    "stagger", "paralyz", "swarm", "enfeebl", "petrif", "prone",
    "incapacitat", "asleep", "sleep", "fatigue", "burnout", "sickness",
)


def _strip_digits(text: str) -> str:
    cleaned = re.sub(r"\d+", "", str(text or ""))
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _parse_skill_progress(char: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(char, Mapping):
        return {}
    raw = char.get("skill_progress")
    if isinstance(raw, Mapping):
        return copy.deepcopy(dict(raw))
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _write_skill_progress(char: dict[str, Any], progress: dict[str, Any]) -> None:
    if isinstance(char.get("skill_progress"), str):
        char["skill_progress"] = json.dumps(progress)
    else:
        char["skill_progress"] = progress


def _resolve_now_minutes(session: Mapping[str, Any] | None) -> tuple[int, int, int]:
    cur_day = max(1, int((session or {}).get("current_day") or 1))
    raw_min = (session or {}).get("current_minute")
    cur_min = int(480 if raw_min is None else raw_min) % 1440
    now_day0 = compute_abs_minute_day0(cur_day, cur_min)
    return cur_day, cur_min, now_day0


def _is_scan_buff_active(until_raw: Any, session: Mapping[str, Any] | None) -> bool:
    """Return True when a Resonance Scan expiry timestamp is active against canonical day0 time.

    New scans store `compute_abs_minute_day0(day, minute) + 60`. Legacy 1-based timestamps
    (`day * 1440 + minute`) remain compatible while strictly above 1-based `now_day1`.
    """
    try:
        until_val = int(until_raw)
    except (TypeError, ValueError):
        return False
    if until_val <= 0:
        return False
    cur_day, cur_min, now_day0 = _resolve_now_minutes(session)
    if until_val <= now_day0:
        return False
    if until_val < 1440:
        return True
    now_day1 = (cur_day * 1440) + cur_min
    if until_val > now_day1:
        return True
    return until_val <= (now_day0 + OOC_RESONANCE_SCAN_MINUTES)


def is_resonance_scan_active(
    session: Mapping[str, Any] | None,
    char: Mapping[str, Any] | None = None,
) -> bool:
    """Return True when an OOC Resonance Scan prime is active on `session`, `session['extra']`, or `char`."""
    candidates: list[Any] = []
    if isinstance(session, Mapping):
        candidates.append(session.get("resonance_scan_until_minute"))
        raw_extra = session.get("extra")
        if isinstance(raw_extra, Mapping):
            candidates.append(raw_extra.get("resonance_scan_until_minute"))
        elif isinstance(raw_extra, str) and raw_extra.strip():
            try:
                parsed_extra = json.loads(raw_extra)
                if isinstance(parsed_extra, Mapping):
                    candidates.append(parsed_extra.get("resonance_scan_until_minute"))
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
    if isinstance(char, Mapping):
        candidates.append(char.get("resonance_scan_until_minute"))
        progress = _parse_skill_progress(char)
        candidates.append(progress.get("resonance_scan_until_minute"))
    return any(_is_scan_buff_active(val, session) for val in candidates)


def _is_meditation_on_cooldown(last_raw: Any, session: Mapping[str, Any] | None) -> bool:
    if last_raw is None:
        return False
    try:
        last_val = int(last_raw)
    except (TypeError, ValueError):
        return False
    if last_val < 0:
        return False
    cur_day, cur_min, now_day0 = _resolve_now_minutes(session)
    if 0 <= (now_day0 - last_val) < OOC_MEDITATION_COOLDOWN_MINUTES:
        return True
    if last_val >= 1440:
        now_day1 = (cur_day * 1440) + cur_min
        return 0 <= (now_day1 - last_val) < OOC_MEDITATION_COOLDOWN_MINUTES
    return False


def _normalize_cast_mode(raw_mode: str | None, spell_def: Mapping[str, Any]) -> str:
    canon_id = canonicalize_spell_id(str(spell_def.get("id") or "").strip())
    if (
        str(spell_def.get("cast_mode_locked") or "").strip().lower() == "standard"
        or canon_id in ("clarity_t3_st", "mana_tide_t2_st")
    ):
        return "standard"
    mode = str(raw_mode or "standard").strip().lower()
    if mode in ("quick_pulse", "quick"):
        return "snap"
    if mode == "overdrive":
        return "overcast"
    return mode if mode in CAST_MODES else "standard"


def _effective_ooc_runes(spell_def: Mapping[str, Any], progress: Mapping[str, Any]) -> list[str]:
    raw_id = str(spell_def.get("id") or "").strip()
    canon_id = canonicalize_spell_id(raw_id)
    inscribed = progress.get("inscribed_spell_runes")
    if isinstance(inscribed, Mapping):
        for k in (canon_id, raw_id):
            if k and isinstance(inscribed.get(k), (list, tuple)):
                return [str(r).strip().lower() for r in inscribed[k] if str(r or "").strip()]
    raw_r = list(spell_def.get("runes") or ()) + list(spell_def.get("affixes") or ())
    seen: list[str] = []
    for r in raw_r:
        r_low = str(r or "").strip().lower()
        if r_low and r_low not in seen:
            seen.append(r_low)
    return seen


def _is_negative_status(eff: Any) -> bool:
    inst = normalize_status_effect(eff)
    nm = inst["name"].strip().lower()
    if nm in CLEANSEABLE_NEGATIVE_SOCIAL_NAMES:
        return True
    reg = lookup_status_registry_entry(nm)
    if reg is not None:
        return str(reg.get("category") or "") in ("debuff", "dot", "cc")
    cat = str(inst.get("category") or "").strip().lower()
    if cat in ("buff", "stance"):
        return False
    if cat in ("debuff", "dot", "cc"):
        return True
    return any(tok in nm for tok in _NEGATIVE_STATUS_TOKENS)


def _strip_negative_statuses(actor: dict[str, Any], *, all_negative: bool = False) -> list[str]:
    raw_status = actor.get("status_effects")
    if isinstance(raw_status, str):
        try:
            parsed = json.loads(raw_status)
            effects = parsed if isinstance(parsed, list) else [raw_status]
        except Exception:
            effects = [raw_status] if raw_status.strip() else []
    elif isinstance(raw_status, list):
        effects = list(raw_status)
    else:
        return []

    kept: list[Any] = []
    removed: list[str] = []
    for eff in effects:
        if (all_negative or not removed) and _is_negative_status(eff):
            removed.append(normalize_status_effect(eff)["name"])
            continue
        kept.append(eff)
    if removed:
        actor["status_effects"] = json.dumps(kept) if isinstance(raw_status, str) else kept
    return removed


def _coerce_actor_statuses(actor: Mapping[str, Any]) -> list[Any]:
    raw_status = actor.get("status_effects")
    if isinstance(raw_status, str):
        try:
            parsed = json.loads(raw_status)
            return list(parsed) if isinstance(parsed, list) else ([raw_status] if raw_status.strip() else [])
        except Exception:
            return [raw_status] if raw_status.strip() else []
    if isinstance(raw_status, list):
        return list(raw_status)
    return []


def _append_status(actor: dict[str, Any], entry: Any) -> None:
    raw_status = actor.get("status_effects")
    effects = _coerce_actor_statuses(actor)

    if isinstance(entry, Mapping):
        nm_low = str(entry.get("name") or "").strip().lower()
        effects = [
            e for e in effects
            if not (isinstance(e, Mapping) and str(e.get("name") or "").strip().lower() == nm_low)
        ]
    effects.append(entry)
    actor["status_effects"] = json.dumps(effects) if isinstance(raw_status, str) else effects


def _compute_ooc_hybrid_heal(spell: Mapping[str, Any], target_max_hp: int, caster_matk: float) -> int:
    raw_floor = int(spell.get("heal_amount") or 0)
    try:
        tier_num = int(spell.get("tier") or 0)
    except (TypeError, ValueError):
        tier_num = 0
    if tier_num == 1 or raw_floor >= 100:
        floor_hp, hp_pct, matk_mult = max(150, raw_floor), 0.50, 1.5
    elif tier_num == 2 or raw_floor >= 50:
        floor_hp, hp_pct, matk_mult = max(65, raw_floor), 0.30, 1.0
    else:
        floor_hp, hp_pct, matk_mult = max(25, raw_floor), 0.15, 0.6
    scaled = int(round(hp_pct * max(0, int(target_max_hp or 0)) + matk_mult * max(0.0, float(caster_matk or 0.0))))
    return max(floor_hp, scaled)


def _find_visible_anomalies(session: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(session, Mapping):
        return []
    found: list[dict[str, Any]] = []
    for key in ("nearby_enemies", "scene_anomalies", "anomalies", "active_anomalies"):
        raw = session.get(key)
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, dict) and int(entry.get("hp", 1) or 0) > 0:
                    found.append(entry)
    if not found and isinstance(session.get("current_npcs"), list):
        for npc in session["current_npcs"]:
            if isinstance(npc, dict) and (
                npc.get("is_anomaly")
                or npc.get("is_hostile")
                or npc.get("hidden_weakness")
                or npc.get("weaknesses")
            ):
                found.append(npc)
    return found


def _blocked_result(
    *,
    spell_id: str,
    spell_name: str,
    cast_mode: str,
    reason: str,
    progress: dict[str, Any],
    char_name: str,
) -> dict[str, Any]:
    clean_name = _strip_digits(spell_name) or "the spell"
    clean_actor = _strip_digits(char_name) or "Caster"
    clean_reason = _strip_digits(reason)
    return {
        "ok": False,
        "blocked": True,
        "reason": reason,
        "spell_id": spell_id,
        "spell_name": spell_name,
        "cast_mode": cast_mode,
        "mp_spent": 0,
        "mp_gained": 0,
        "mp_delta": 0,
        "hp_healed_by_target": {},
        "temp_hp": 0,
        "temp_hp_by_target": {},
        "cleansed_by_target": {},
        "imbue_element": None,
        "imbue_duration_minutes": 0,
        "expires_at_minute": None,
        "scan_mode": None,
        "revealed_weaknesses": [],
        "resonance_scan_until_minute": None,
        "stage_direction": (
            f"[STAGE DIRECTION — SPELL BLOCKED]: {clean_actor} attempted to channel {clean_name}, "
            f"but the invocation could not take hold ({clean_reason}). No energy was expended."
        ),
        "skill_progress": progress,
        "target_updates": [],
    }


def resolve_ooc_spell_cast(
    *,
    session: dict[str, Any] | None,
    char: dict[str, Any],
    spell_def: Mapping[str, Any],
    cast_mode: str = "standard",
    ally_target: str | None = None,
    imbue_element: str | None = None,
    party_companions: Sequence[Any] = (),
) -> dict[str, Any]:
    """Deterministically resolve an Out-of-Combat spell cast with full exploit guards."""
    progress = _parse_skill_progress(char)
    char_name = str(char.get("name") or "Caster")
    if not isinstance(spell_def, Mapping):
        return _blocked_result(
            spell_id="",
            spell_name="Unknown Spell",
            cast_mode="standard",
            reason="Spell definition not found.",
            progress=progress,
            char_name=char_name,
        )

    raw_sid = str(spell_def.get("id") or "").strip()
    canon_sid = canonicalize_spell_id(raw_sid) or raw_sid
    spell_name = str(spell_def.get("name") or canon_sid or "Spell")
    eff_mode = _normalize_cast_mode(cast_mode, spell_def)

    # 1. Combat-only blocks: 3-Pip Ultimates, 0-MP Awakened basics, 0-MP Entity Pacts
    if bool(spell_def.get("is_ultimate")) and int(spell_def.get("pip_cost", 0) or 0) > 0:
        return _blocked_result(
            spell_id=canon_sid,
            spell_name=spell_name,
            cast_mode=eff_mode,
            reason="Signature Ultimates require combat resonance and cannot be cast out of combat.",
            progress=progress,
            char_name=char_name,
        )
    if bool(spell_def.get("is_pact_skill")) or raw_sid.startswith("pact_"):
        return _blocked_result(
            spell_id=canon_sid,
            spell_name=spell_name,
            cast_mode=eff_mode,
            reason="Entity Pact invocations are restricted to active combat encounters.",
            progress=progress,
            char_name=char_name,
        )
    if bool(spell_def.get("is_basic_strike")) or raw_sid.startswith("awk_basic_"):
        return _blocked_result(
            spell_id=canon_sid,
            spell_name=spell_name,
            cast_mode=eff_mode,
            reason="Basic Resonance strikes are combat-only actions.",
            progress=progress,
            char_name=char_name,
        )

    scen_in = (
        session
        if isinstance(session, Mapping) and (session.get("scenario") is not None or session.get("tags") is not None)
        else (char.get("scenario") or "fantasy")
    )
    scen_str = str(scen_in.get("scenario") or "fantasy") if isinstance(scen_in, Mapping) else str(scen_in or "fantasy")
    spell_sys_mode = resolve_spell_system_mode(scen_in)
    if spell_sys_mode == "none":
        return _blocked_result(
            spell_id=canon_sid,
            spell_name=spell_name,
            cast_mode=eff_mode,
            reason="Magic is not available in this scenario.",
            progress=progress,
            char_name=char_name,
        )

    eff_runes = _effective_ooc_runes(spell_def, progress)
    eff_spell = dict(spell_def, affixes=list(eff_runes), runes=list(eff_runes))

    raw_inv = char.get("inventory") if isinstance(char.get("inventory"), (list, tuple)) else ()
    inventory = [
        it for it in raw_inv
        if isinstance(it, Mapping)
        and (it.get("equipped") or it.get("is_equipped") or ("equipped" not in it and "is_equipped" not in it))
    ]
    sess_id_raw = session.get("id") if isinstance(session, Mapping) else None
    player_attrs = calculate_combat_attributes(
        char,
        inventory,
        scenario=scen_str,
        allow_non_combat=True,
        session_id=sess_id_raw,
    )

    mp_cost = compute_effective_spell_mp_cost(
        eff_spell,
        player_attrs=player_attrs,
        status_effects=char.get("status_effects"),
        cast_mode=eff_mode,
        is_basic_strike=False,
    )

    cur_mp = max(0, int(char.get("mp") or 0))
    max_mp = max(0, int(player_attrs.get("effective_max_mp") if player_attrs.get("effective_max_mp") is not None else (char.get("max_mp") or 0)))
    cur_hp = max(0, int(char.get("hp") or 0))
    max_hp = max(1, int(player_attrs.get("effective_max_hp") or char.get("max_hp") or 100))
    _, _, now_abs = _resolve_now_minutes(session)

    # 2. MP-recovery spells (clarity_t3_st, mana_tide_t2_st): Standard-locked, full-MP & 60m cooldown guards
    mp_amount = int(eff_spell.get("mp_amount") or 0)
    if mp_amount > 0 or canon_sid in ("clarity_t3_st", "mana_tide_t2_st"):
        eff_mode = "standard"
        if cur_mp >= max_mp:
            return _blocked_result(
                spell_id=canon_sid,
                spell_name=spell_name,
                cast_mode="standard",
                reason="Your MP reserves are already at full capacity.",
                progress=progress,
                char_name=char_name,
            )
        if _is_meditation_on_cooldown(progress.get("last_ooc_meditation_minute"), session):
            return _blocked_result(
                spell_id=canon_sid,
                spell_name=spell_name,
                cast_mode="standard",
                reason="Arcane meditation requires recovery before channeling again.",
                progress=progress,
                char_name=char_name,
            )
        emp_mult = 1.20 if ("empowered" in eff_runes and not eff_spell.get("empowered_baked")) else 1.0
        mp_gain = max(1, int(round(mp_amount * emp_mult)))
        new_mp = min(max_mp, cur_mp + mp_gain)
        actual_gain = max(0, new_mp - cur_mp)
        char["mp"] = new_mp
        progress["last_ooc_meditation_minute"] = now_abs
        cleansed = _strip_negative_statuses(char, all_negative=False) if "cleansing" in eff_runes else []
        _write_skill_progress(char, progress)
        clean_actor = _strip_digits(char_name) or "Caster"
        clean_spell = _strip_digits(spell_name) or "Meditation"
        return {
            "ok": True,
            "blocked": False,
            "reason": "",
            "spell_id": canon_sid,
            "spell_name": spell_name,
            "cast_mode": "standard",
            "mp_spent": 0,
            "mp_gained": actual_gain,
            "mp_delta": actual_gain,
            "hp_healed_by_target": {},
            "temp_hp": int(char.get("temp_hp") or 0),
            "temp_hp_by_target": {},
            "cleansed_by_target": {char_name: cleansed} if cleansed else {},
            "imbue_element": None,
            "imbue_duration_minutes": 0,
            "expires_at_minute": None,
            "scan_mode": None,
            "revealed_weaknesses": [],
            "resonance_scan_until_minute": None,
            "stage_direction": (
                f"[STAGE DIRECTION — MEDITATION]: {clean_actor} centers their breathing and channels "
                f"{clean_spell}, replenishing their arcane reserves. Narrate the quiet restoration qualitatively "
                f"without citing numbers."
            ),
            "skill_progress": progress,
            "actor_status_effects": _coerce_actor_statuses(char),
            "target_updates": [
                {
                    "name": char_name,
                    "is_player": True,
                    "user_id": char.get("user_id"),
                    "mp": new_mp,
                    "mp_delta": actual_gain,
                }
            ],
        }

    # 3. Hybrid Catalyst OOC Resonance Scan
    is_catalyst_ooc = bool(
        (
            bool(eff_spell.get("is_awakened_innate"))
            and str(eff_spell.get("combat_archetype") or char.get("combat_archetype") or "").strip().lower() == "catalyst"
        )
        or str(eff_spell.get("ooc_action") or "").strip().lower() == "resonance_scan"
        or canon_sid == "resonance_scan"
    )
    if is_catalyst_ooc:
        visible_anomalies = _find_visible_anomalies(session)
        if not visible_anomalies:
            if is_resonance_scan_active(session, char):
                return _blocked_result(
                    spell_id=canon_sid,
                    spell_name=spell_name,
                    cast_mode=eff_mode,
                    reason="Resonance Scan is already primed and active.",
                    progress=progress,
                    char_name=char_name,
                )

        if mp_cost > 0 and cur_mp < mp_cost:
            return _blocked_result(
                spell_id=canon_sid,
                spell_name=spell_name,
                cast_mode=eff_mode,
                reason="Not enough MP to channel Resonance Scan.",
                progress=progress,
                char_name=char_name,
            )

        char["mp"] = max(0, cur_mp - mp_cost)
        clean_actor = _strip_digits(char_name) or "Agent"

        if visible_anomalies:
            revealed_all: list[str] = []
            for foe in visible_anomalies:
                hidden = foe.get("hidden_weakness")
                base_w = list(foe.get("weaknesses") or [])
                rev_w = list(foe.get("revealed_weaknesses") or [])
                disc_w = list(foe.get("discovered_weaknesses") or [])
                merged = list(dict.fromkeys([*rev_w, *disc_w, *base_w, *([hidden] if hidden else [])]))
                foe["revealed_weaknesses"] = merged
                foe["discovered_weaknesses"] = list(merged)
                if hidden:
                    foe["hidden_weakness"] = None
                    foe["hidden_weakness_revealed"] = True
                foe["_bestiary_analyzed"] = True
                for w in merged:
                    if w and str(w) not in revealed_all:
                        revealed_all.append(str(w))
            _write_skill_progress(char, progress)
            weak_desc = ", ".join(_strip_digits(str(w)).title() for w in revealed_all) or "resonant"
            return {
                "ok": True,
                "blocked": False,
                "reason": "",
                "spell_id": canon_sid,
                "spell_name": spell_name,
                "cast_mode": eff_mode,
                "mp_spent": mp_cost,
                "mp_gained": 0,
                "mp_delta": -mp_cost,
                "hp_healed_by_target": {},
                "temp_hp": int(char.get("temp_hp") or 0),
                "temp_hp_by_target": {},
                "cleansed_by_target": {},
                "imbue_element": None,
                "imbue_duration_minutes": 0,
                "expires_at_minute": None,
                "scan_mode": "immediate_reveal",
                "revealed_weaknesses": revealed_all,
                "revealed_enemies": [dict(e) for e in visible_anomalies],
                "resonance_scan_until_minute": None,
                "stage_direction": (
                    f"[STAGE DIRECTION — RESONANCE SCAN]: {clean_actor} sweeps the nearby anomaly with a "
                    f"focused Resonance Scan, exposing its structural vulnerabilities ({weak_desc}). "
                    f"Narrate the qualitative sensory tell without citing numbers."
                ),
                "skill_progress": progress,
                "actor_status_effects": _coerce_actor_statuses(char),
                "target_updates": [],
            }

        until_minute = now_abs + OOC_RESONANCE_SCAN_MINUTES
        progress["resonance_scan_until_minute"] = until_minute
        _write_skill_progress(char, progress)
        if isinstance(session, dict):
            session["resonance_scan_until_minute"] = until_minute
        return {
            "ok": True,
            "blocked": False,
            "reason": "",
            "spell_id": canon_sid,
            "spell_name": spell_name,
            "cast_mode": eff_mode,
            "mp_spent": mp_cost,
            "mp_gained": 0,
            "mp_delta": -mp_cost,
            "hp_healed_by_target": {},
            "temp_hp": int(char.get("temp_hp") or 0),
            "temp_hp_by_target": {},
            "cleansed_by_target": {},
            "imbue_element": None,
            "imbue_duration_minutes": 0,
            "expires_at_minute": until_minute,
            "scan_mode": "primed_buff",
            "revealed_weaknesses": [],
            "resonance_scan_until_minute": until_minute,
            "stage_direction": (
                f"[STAGE DIRECTION — RESONANCE SCAN PRIMED]: {clean_actor} attunes their sensory field "
                f"with a quiet Resonance Scan, priming heightened anomalous detection for the next encounter. "
                f"Narrate the subtle awareness without citing numbers."
            ),
            "skill_progress": progress,
            "target_updates": [],
        }

    # 4. General MP Affordability Check
    if mp_cost > 0 and cur_mp < mp_cost:
        return _blocked_result(
            spell_id=canon_sid,
            spell_name=spell_name,
            cast_mode=eff_mode,
            reason="Not enough MP to cast this spell.",
            progress=progress,
            char_name=char_name,
        )

    char["mp"] = max(0, cur_mp - mp_cost)

    cm_spec = CAST_MODES.get(eff_mode) or CAST_MODES["standard"]
    cm_heal_mult = float(cm_spec.get("heal_mult", 1.0) or 1.0)
    cm_barrier_mult = float(cm_spec.get("barrier_mult", 1.0) or 1.0)
    emp_mult = 1.20 if ("empowered" in eff_runes and not eff_spell.get("empowered_baked")) else 1.0
    spell_potency_bonus = max(0.0, float(player_attrs.get("spell_status_potency", 0.0) or 0.0))
    caster_matk = float(player_attrs.get("matk", 20) or 20) * (1.0 + spell_potency_bonus)

    # 5. Resolve Support / Companion Targets
    companions_clean: list[dict[str, Any]] = [
        c for c in (party_companions or ())
        if isinstance(c, dict) and c is not char and int(c.get("hp", 1) or 0) > 0 and not c.get("is_summon")
    ]
    all_targets_pool: list[dict[str, Any]] = [char, *companions_clean]
    is_aoe_party = bool(
        eff_spell.get("aoe_party")
        or eff_spell.get("heals_party_pct")
        or eff_spell.get("party_heal_amount")
        or eff_spell.get("party_temp_hp_shield")
    )
    if is_aoe_party:
        resolved_targets = list(all_targets_pool)
    else:
        req_ally = str(ally_target or "").strip().lower()
        picked = None
        if req_ally:
            picked = next(
                (
                    t for t in all_targets_pool
                    if str(t.get("name") or "").strip().lower() == req_ally
                    or (t.get("id") is not None and str(t.get("id")).strip().lower() == req_ally)
                    or (t.get("user_id") is not None and str(t.get("user_id")).strip().lower() == req_ally)
                ),
                None,
            )
        resolved_targets = [picked or char]

    hp_healed_by_target: dict[str, int] = {}
    temp_hp_by_target: dict[str, int] = {}
    cleansed_by_target: dict[str, list[str]] = {}
    imbued_elem_out: str | None = None
    imbue_minutes_out = 0
    expires_at_out: int | None = None

    # 6. Elemental Imbue (60m OOC)
    if eff_spell.get("imbue_turns") or canon_sid == "elemental_imbue_t3_st":
        raw_imb = str(imbue_element or "").strip().lower()
        if raw_imb and resolve_canonical_element(raw_imb) in CANONICAL_ELEMENTS:
            imbued_elem_out = resolve_canonical_element(raw_imb)
        elif spell_sys_mode == "tech_protocol":
            imbued_elem_out = "electric"
        else:
            cat_elems = list(player_attrs.get("catalyst_elements") or ())
            if cat_elems:
                imbued_elem_out = resolve_canonical_element(str(cat_elems[0]))
            elif char.get("catalyst_imbue_element"):
                imbued_elem_out = resolve_canonical_element(str(char["catalyst_imbue_element"]))
            else:
                imbued_elem_out = resolve_canonical_element(str(eff_spell.get("default_imbue_element") or "arcane"))
        imbue_minutes_out = OOC_IMBUE_DURATION_MINUTES
        expires_at_out = now_abs + OOC_IMBUE_DURATION_MINUTES
        for tgt in resolved_targets:
            raw_st = tgt.get("status_effects")
            kept_st = [s for s in _coerce_actor_statuses(tgt) if not is_weapon_coating_status(s)]
            tgt["status_effects"] = json.dumps(kept_st) if isinstance(raw_st, str) else kept_st
            tgt["weapon_coating"] = {
                "element": imbued_elem_out,
                "expires_at_minute": expires_at_out,
                "duration_minutes": OOC_IMBUE_DURATION_MINUTES,
                "convert_pct": 1.0,
            }
            tgt["catalyst_imbue_element"] = imbued_elem_out
            _append_status(
                tgt,
                {
                    "name": f"{imbued_elem_out.title()} Imbue",
                    "category": "buff",
                    "duration_type": "minutes",
                    "remaining_duration": OOC_IMBUE_DURATION_MINUTES,
                    "max_duration": OOC_IMBUE_DURATION_MINUTES,
                    "duration": OOC_IMBUE_DURATION_MINUTES,
                    "consumable_slot": "coating",
                    "metadata": {
                        "expires_at_minute": expires_at_out,
                        "duration_minutes": OOC_IMBUE_DURATION_MINUTES,
                        "abs_minute_epoch": "day0",
                        "element": imbued_elem_out,
                        "is_weapon_coating": True,
                        "consumable_slot": "coating",
                    },
                },
            )

    # 7. Bastion / Warden / Support Healing, Wards (max() ceiling), and Cleansing
    discipline = str(eff_spell.get("discipline") or "attack").strip().lower()
    is_support = discipline == "support" or str(eff_spell.get("target_type") or "").strip().lower() == "support"
    shield_mult = 1.0
    if spell_sys_mode == "anomalous":
        from mechanics.combat.awakened_resonance import evaluate_tier_passives

        t_mods = (
            evaluate_tier_passives(
                char,
                max(1, int(char.get("tier") or char.get("level") or 1)),
            ).get("modifiers")
            or {}
        )
        shield_mult = float(t_mods.get("shield_strength_mult", 1.0) or 1.0)

    raw_ward = int(
        eff_spell.get("temp_hp_shield")
        or eff_spell.get("temp_hp")
        or eff_spell.get("party_temp_hp_shield")
        or 0
    )
    if raw_ward > 0 and is_support:
        scaled_ward = max(1, int(round(raw_ward * emp_mult * cm_barrier_mult * shield_mult)))
        for tgt in resolved_targets:
            t_nm = str(tgt.get("name") or "Target")
            old_thp = int(tgt.get("temp_hp") or 0)
            new_thp = max(old_thp, scaled_ward)
            tgt["temp_hp"] = new_thp
            temp_hp_by_target[t_nm] = new_thp
        if "twinned" in eff_runes and not is_aoe_party and companions_clean:
            sec = next((c for c in companions_clean if c is not resolved_targets[0]), None)
            if sec is not None:
                sec_nm = str(sec.get("name") or "Ally")
                echo_ward = max(1, int(round(scaled_ward * 0.50)))
                sec["temp_hp"] = max(int(sec.get("temp_hp") or 0), echo_ward)
                temp_hp_by_target[sec_nm] = int(sec["temp_hp"])
    elif eff_spell.get("grants_temp_hp_pct") or eff_spell.get("self_temp_hp_pct"):
        pct_v = float(eff_spell.get("grants_temp_hp_pct") or eff_spell.get("self_temp_hp_pct") or 0.10)
        for tgt in (resolved_targets if eff_spell.get("grants_temp_hp_pct") else [char]):
            t_nm = str(tgt.get("name") or "Target")
            t_max = max_hp if tgt is char else max(1, int(tgt.get("max_hp") or max_hp))
            scaled_ward = max(4, int(round(t_max * pct_v * emp_mult * cm_barrier_mult * shield_mult)))
            tgt["temp_hp"] = max(int(tgt.get("temp_hp") or 0), scaled_ward)
            temp_hp_by_target[t_nm] = int(tgt["temp_hp"])
    elif "warded" in eff_runes:
        sp_tier = max(1, min(3, int(eff_spell.get("tier") or 3)))
        tier_base = 15 if sp_tier == 3 else (25 if sp_tier == 2 else 40)
        scaled_ward = max(1, int(round(tier_base * emp_mult * cm_barrier_mult * shield_mult)))
        char["temp_hp"] = max(int(char.get("temp_hp") or 0), scaled_ward)
        temp_hp_by_target[char_name] = int(char["temp_hp"])

    if is_support and ("heal_amount" in eff_spell or eff_spell.get("party_heal_amount") or eff_spell.get("heal_self_pct") or eff_spell.get("heals_party_pct")):
        last_heal = 0
        for tgt in resolved_targets:
            t_nm = str(tgt.get("name") or "Target")
            t_hp = max(0, int(tgt.get("hp") or 0))
            t_max = max_hp if tgt is char else max(1, int(tgt.get("max_hp") or 100))
            if eff_spell.get("heals_party_pct") or eff_spell.get("heal_self_pct"):
                hp_pct = float(eff_spell.get("heals_party_pct") or eff_spell.get("heal_self_pct") or 0.25)
                heal_val = max(4, int(round(t_max * hp_pct * emp_mult * cm_heal_mult)))
            else:
                heal_spec = dict(eff_spell)
                if "heal_amount" not in heal_spec:
                    heal_spec["heal_amount"] = int(eff_spell.get("party_heal_amount") or 0)
                heal_val = max(1, int(round(_compute_ooc_hybrid_heal(heal_spec, t_max, caster_matk) * emp_mult * cm_heal_mult)))
            last_heal = heal_val
            tgt["hp"] = min(t_max, t_hp + heal_val)
            gained = max(0, int(tgt["hp"]) - t_hp)
            if gained > 0:
                hp_healed_by_target[t_nm] = hp_healed_by_target.get(t_nm, 0) + gained
        if "twinned" in eff_runes and not is_aoe_party and last_heal > 0 and companions_clean:
            sec = next((c for c in companions_clean if c is not resolved_targets[0]), None)
            if sec is not None:
                sec_nm = str(sec.get("name") or "Ally")
                sec_hp = max(0, int(sec.get("hp") or 0))
                sec_max = max(1, int(sec.get("max_hp") or 100))
                echo_h = max(1, int(round(last_heal * 0.50)))
                sec["hp"] = min(sec_max, sec_hp + echo_h)
                gained_sec = max(0, int(sec["hp"]) - sec_hp)
                if gained_sec > 0:
                    hp_healed_by_target[sec_nm] = hp_healed_by_target.get(sec_nm, 0) + gained_sec

    if eff_spell.get("cleanses_party"):
        for tgt in resolved_targets:
            rem = _strip_negative_statuses(tgt, all_negative=True)
            if rem:
                cleansed_by_target[str(tgt.get("name") or "Target")] = rem
    elif eff_spell.get("cleanses") or eff_spell.get("cleanses_debuff") or "cleansing" in eff_runes:
        c_targets = resolved_targets if is_support else [char]
        for tgt in c_targets:
            rem = _strip_negative_statuses(tgt, all_negative=False)
            if rem:
                cleansed_by_target[str(tgt.get("name") or "Target")] = rem

    _write_skill_progress(char, progress)

    # 8. Build strictly qualitative, zero-number stage direction for Narrator LLM
    clean_actor = _strip_digits(char_name) or "Caster"
    clean_spell = _strip_digits(spell_name) or "arcane art"
    art_id = canonicalize_art(eff_spell.get("art") or eff_spell.get("school"))
    elem_name = _strip_digits(str(eff_spell.get("canonical_element") or eff_spell.get("damage_type") or "arcane")).title()
    mode_label = _strip_digits(str(cm_spec.get("anomalous_label" if spell_sys_mode == "anomalous" else "label") or "Standard"))
    target_names = ", ".join(_strip_digits(str(t.get("name") or "")) for t in resolved_targets if t.get("name")) or clean_actor

    if imbued_elem_out:
        clean_imb = _strip_digits(imbued_elem_out).title()
        stage_direction = (
            f"[STAGE DIRECTION — ELEMENTAL IMBUE]: {clean_actor} invokes {clean_spell} ({mode_label}), "
            f"infusing {target_names}'s armament and focus with shimmering {clean_imb} resonance. "
            f"Narrate the elemental aura qualitatively without citing numbers."
        )
    elif temp_hp_by_target and hp_healed_by_target:
        stage_direction = (
            f"[STAGE DIRECTION — WARD & TRIAGE]: {clean_actor} channels {clean_spell} ({mode_label}) "
            f"for {target_names}, mending wounds and weaving a protective barrier. "
            f"Narrate the restoration and ward qualitatively without citing numbers."
        )
    elif temp_hp_by_target:
        stage_direction = (
            f"[STAGE DIRECTION — WARD CONJURED]: {clean_actor} weaves {clean_spell} ({mode_label}) "
            f"around {target_names}, raising a shimmering protective barrier. "
            f"Narrate the ward qualitatively without citing numbers."
        )
    elif hp_healed_by_target:
        stage_direction = (
            f"[STAGE DIRECTION — HEALING SPELL]: {clean_actor} casts {clean_spell} ({mode_label}) "
            f"to mend {target_names}'s injuries. Narrate the soothing recovery qualitatively without citing numbers."
        )
    elif cleansed_by_target:
        stage_direction = (
            f"[STAGE DIRECTION — PURIFICATION]: {clean_actor} channels {clean_spell} ({mode_label}), "
            f"sweeping lingering afflictions away from {target_names}. Narrate the cleanse qualitatively without citing numbers."
        )
    else:
        is_silent_tag = "discreetly" if eff_spell.get("is_silent") else "visibly"
        stage_direction = (
            f"[STAGE DIRECTION — SPELL CAST]: {clean_actor} {is_silent_tag} invokes {clean_spell} "
            f"({art_id.title()}, {elem_name}, {mode_label}) outside combat. "
            f"Narrate the environmental or narrative effect qualitatively without citing numbers."
        )

    target_updates = [
        {
            "name": str(t.get("name") or "Target"),
            "is_player": t is char,
            "user_id": t.get("user_id"),
            "id": t.get("id"),
            "hp": int(t["hp"]) if t.get("hp") is not None else None,
            "temp_hp": int(t.get("temp_hp") or 0),
            "hp_healed": hp_healed_by_target.get(str(t.get("name") or ""), 0),
            "status_effects": _coerce_actor_statuses(t),
            "cleansed": list(cleansed_by_target.get(str(t.get("name") or ""), [])),
            "weapon_coating": copy.deepcopy(t["weapon_coating"]) if isinstance(t.get("weapon_coating"), Mapping) else None,
            "catalyst_imbue_element": t.get("catalyst_imbue_element"),
        }
        for t in resolved_targets
    ]

    return {
        "ok": True,
        "blocked": False,
        "reason": "",
        "spell_id": canon_sid,
        "spell_name": spell_name,
        "cast_mode": eff_mode,
        "mp_spent": mp_cost,
        "mp_gained": 0,
        "mp_delta": -mp_cost,
        "hp_healed_by_target": hp_healed_by_target,
        "temp_hp": int(char.get("temp_hp") or 0),
        "temp_hp_by_target": temp_hp_by_target,
        "cleansed_by_target": cleansed_by_target,
        "imbue_element": imbued_elem_out,
        "imbue_duration_minutes": imbue_minutes_out,
        "expires_at_minute": expires_at_out,
        "scan_mode": None,
        "revealed_weaknesses": [],
        "resonance_scan_until_minute": None,
        "stage_direction": stage_direction,
        "skill_progress": progress,
        "actor_status_effects": _coerce_actor_statuses(char),
        "target_updates": target_updates,
    }


__all__ = [
    "OOC_IMBUE_DURATION_MINUTES",
    "OOC_MEDITATION_COOLDOWN_MINUTES",
    "OOC_RESONANCE_SCAN_MINUTES",
    "is_resonance_scan_active",
    "resolve_ooc_spell_cast",
]
