"""mechanics/combat/status_effects.py

First-class status effect lifecycle engine for Hikayat Phase 3 Combat Evolution.
Handles typed StatusEffectInstance normalization, intensity stacking on DoTs,
non-stacking hard crowd-control guardrails, defensive gear immunities, and turn timer ticks.
"""
from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple, Union

from mechanics.system.elements import (
    GROUPED_WARD_CLUSTERS,
    matches_damage_type,
    resolve_canonical_element,
)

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
    "paralyzed", "frozen", "asleep", "sleep", "unconscious", "petrified",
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
    "study fatigue", "mental burnout", "refreshed mind", "extracted",
}

COMBAT_STATUS_CATEGORIES: frozenset[str] = frozenset({
    "combat", "buff", "debuff", "cc", "dot", "stance",
})
NON_COMBAT_STATUS_CATEGORIES: frozenset[str] = frozenset({
    "social", "intimate", "weather", "composure", "hazard", "meal", "drink",
})

_NON_COMBAT_PRESERVE_KEYWORDS: Tuple[str, ...] = (
    "soaked", "drenched", "wet", "composure", "refractory", "satisfied", "extracted",
)

_STATUS_SPECIAL_TAG_RE = re.compile(r"\[([+-]?\d+)\s*(STR|PER|END|CHA|INT|AGI|LUK)\]", re.IGNORECASE)
_TAG_DT_POS_RE = re.compile(r"\[\+(\d+)\s*DT\]", re.IGNORECASE)
_TAG_DT_NEG_RE = re.compile(r"\[-(\d+)\s*DT\]", re.IGNORECASE)
_TAG_DT_PCT_NEG_RE = re.compile(r"\[-(\d+)%\s*DT\]", re.IGNORECASE)
_TAG_DR_PCT_RE = re.compile(r"\[([+-]?)(\d+)%\s*DR\]", re.IGNORECASE)
_TAG_ATK_PCT_RE = re.compile(r"\[([+-]?)(\d+)%\s*ATK\]", re.IGNORECASE)
_TAG_MATK_PCT_RE = re.compile(r"\[([+-]?)(\d+)%\s*MATK\]", re.IGNORECASE)
_TAG_EVA_RE = re.compile(r"\[([+-]?)(\d+)%?\s*EVA\]", re.IGNORECASE)
_TAG_ACC_RE = re.compile(r"\[([+-]?)(\d+)%?\s*ACC\]", re.IGNORECASE)
_TAG_INIT_RE = re.compile(r"\[([+-]?)(\d+)\s*INIT\]", re.IGNORECASE)
_TAG_CRIT_RE = re.compile(r"\[([+-]?)(\d+(?:\.\d+)?)%?\s*CRIT\]", re.IGNORECASE)
_TAG_BLOCK_RE = re.compile(r"\[([+-]?)(\d+)%?\s*BLOCK\]", re.IGNORECASE)
_TAG_DEF_PCT_RE = re.compile(r"\[([+-]?)(\d+)%\s*DEF\]", re.IGNORECASE)
_TAG_DMG_PCT_RE = re.compile(r"\[([+-]?)(\d+)%\s*DMG\]", re.IGNORECASE)
_TAG_DOT_RE = re.compile(r"\[(\d+(?:\.\d+)?)\s*DOT\]", re.IGNORECASE)


def _reg_entry(
    *,
    category: str = "debuff",
    atk_mult: float = 0.0,
    matk_mult: float = 0.0,
    dt_flat: int = 0,
    dr_add: float = 0.0,
    eva_flat: int = 0,
    acc_flat: int = 0,
    init_flat: int = 0,
    crit_flat: float = 0.0,
    damage_taken_mult: float = 1.0,
    damage_dealt_mult: float = 1.0,
    mp_cost_add: int = 0,
    skip_turn: bool = False,
    dot_base: float = 0.0,
    dot_type: str = "",
    hard_cc: bool = False,
    block_add: int = 0,
    special_deltas: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    return {
        "atk_mult": atk_mult,
        "matk_mult": matk_mult,
        "dt_flat": dt_flat,
        "dr_add": dr_add,
        "eva_flat": eva_flat,
        "acc_flat": acc_flat,
        "init_flat": init_flat,
        "crit_flat": crit_flat,
        "damage_taken_mult": damage_taken_mult,
        "damage_dealt_mult": damage_dealt_mult,
        "mp_cost_add": mp_cost_add,
        "skip_turn": skip_turn,
        "dot_base": dot_base,
        "dot_type": dot_type,
        "category": category,
        "hard_cc": hard_cc,
        "block_add": block_add,
        "special_deltas": dict(special_deltas) if special_deltas else {},
    }


STATUS_REGISTRY: Dict[str, Dict[str, Any]] = {
    # Buffs
    "fortified": _reg_entry(category="buff", dt_flat=6, dr_add=0.08),
    "invulnerable": _reg_entry(category="buff", dt_flat=18, dr_add=0.35, damage_taken_mult=0.50),
    "empowered": _reg_entry(category="buff", atk_mult=0.20, matk_mult=0.20),
    "haste": _reg_entry(category="buff", init_flat=25, eva_flat=10),
    "enraged": _reg_entry(category="buff", damage_dealt_mult=1.30),
    "braced": _reg_entry(category="buff", dt_flat=4),
    "defensive posture": _reg_entry(category="buff", dt_flat=6),
    "weakpoint analyzed": _reg_entry(category="buff", acc_flat=15),
    "mirage decoy": _reg_entry(category="buff"),
    # Stances
    "defending": _reg_entry(category="stance", dt_flat=10, dr_add=0.20, block_add=10, damage_taken_mult=0.70),
    # Debuffs
    "slowed": _reg_entry(category="debuff", init_flat=-25, eva_flat=-10),
    "grounded": _reg_entry(category="debuff", init_flat=-15, eva_flat=-10),
    "crippled": _reg_entry(category="debuff", init_flat=-20, damage_dealt_mult=0.85),
    "weakened": _reg_entry(category="debuff", damage_dealt_mult=0.80),
    "enfeebled": _reg_entry(category="debuff", damage_dealt_mult=0.80),
    "demoralized": _reg_entry(category="debuff", damage_dealt_mult=0.85),
    "exposed": _reg_entry(category="debuff", damage_taken_mult=1.15),
    "weakness implant": _reg_entry(category="debuff", damage_taken_mult=1.20),
    "disrupted": _reg_entry(category="debuff", acc_flat=-12, mp_cost_add=2, damage_dealt_mult=0.90),
    "disoriented": _reg_entry(category="debuff", acc_flat=-8, eva_flat=-8),
    "shaken": _reg_entry(category="debuff", damage_dealt_mult=0.90),
    "confused": _reg_entry(category="debuff", acc_flat=-10, eva_flat=-8, crit_flat=-6, hard_cc=False),
    "soaked": _reg_entry(category="weather"),
    "shocked": _reg_entry(category="debuff", init_flat=-10, acc_flat=-8, damage_taken_mult=1.10),
    "blinded": _reg_entry(category="debuff", acc_flat=-20),
    "swarmed": _reg_entry(category="debuff", acc_flat=-10),
    "chilled": _reg_entry(category="debuff", acc_flat=-8, damage_dealt_mult=0.92, init_flat=-10),
    "cryo chill": _reg_entry(category="debuff", acc_flat=-8, damage_dealt_mult=0.92, init_flat=-10),
    "deep freeze": _reg_entry(category="debuff", acc_flat=-8, damage_dealt_mult=0.92, init_flat=-15),
    "marrow frost": _reg_entry(category="debuff", acc_flat=-8, damage_dealt_mult=0.92, init_flat=-10),
    "dread chill": _reg_entry(category="debuff", damage_dealt_mult=0.90),
    "emp static": _reg_entry(category="debuff", acc_flat=-10, damage_dealt_mult=0.90),
    "smog irritation": _reg_entry(category="debuff", acc_flat=-10),
    "radiation glare": _reg_entry(category="debuff", acc_flat=-10),
    "radiation sickness": _reg_entry(category="debuff", damage_taken_mult=1.10, damage_dealt_mult=0.92),
    # Hard CC
    "stunned": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "stun": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "staggered": _reg_entry(category="cc", damage_taken_mult=1.25, hard_cc=True),
    "prone": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "restrained": _reg_entry(category="cc", hard_cc=True),
    "paralyzed": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "frozen": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "asleep": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "sleep": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "unconscious": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "incapacitated": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "petrified": _reg_entry(category="cc", skip_turn=True, hard_cc=True),
    "surprised": _reg_entry(category="cc", init_flat=-100, skip_turn=True, hard_cc=True),
    # DoTs
    "burn": _reg_entry(category="dot", dot_base=8.0, dot_type="burn"),
    "burned": _reg_entry(category="dot", dot_base=8.0, dot_type="burn"),
    "ignite": _reg_entry(category="dot", dot_base=8.0, dot_type="burn"),
    "ignited": _reg_entry(category="dot", dot_base=8.0, dot_type="burn"),
    "poison": _reg_entry(category="dot", dot_base=10.0, dot_type="poison"),
    "poisoned": _reg_entry(category="dot", dot_base=10.0, dot_type="poison"),
    "venom": _reg_entry(category="dot", dot_base=10.0, dot_type="poison"),
    "bleed": _reg_entry(category="dot", dot_base=6.0, dot_type="bleed"),
    "bleeding": _reg_entry(category="dot", dot_base=6.0, dot_type="bleed"),
    "acid": _reg_entry(category="dot", dot_base=7.0, dot_type="acid"),
    "corrosive": _reg_entry(category="dot", dot_base=7.0, dot_type="acid"),
    # Non-combat social conditions
    "study fatigue": _reg_entry(category="social", acc_flat=-10, mp_cost_add=2),
    "mental burnout": _reg_entry(category="social", acc_flat=-10, mp_cost_add=2),
    "refreshed mind": _reg_entry(category="social", eva_flat=10),
    "extracted / recovering": _reg_entry(category="social"),
    # Consumable, Meal, Drink, Covert & Narrative conditions
    "drowsy": _reg_entry(category="debuff", acc_flat=-15, init_flat=-20, special_deltas={"PER": -2}),
    "loosened": _reg_entry(category="social"),
    "well-fed": _reg_entry(category="meal"),
    "refreshed": _reg_entry(category="drink"),
    "focused": _reg_entry(category="drink"),
    "tipsy": _reg_entry(category="drink"),
    "drunk": _reg_entry(category="drink"),
    "relaxed & warm": _reg_entry(category="intimate"),
    "scent-masked": _reg_entry(category="buff"),
    "pheromone aura": _reg_entry(category="social"),
}


_STATUS_FALLBACK_NEG_PREFIX_RE = re.compile(
    r"(?:^|[\s(/])(?:anti[-\s]*|non[-\s]*|not\s+|no\s+|un[-\s]*|counter[-\s]*|cure\s+|remove\s+|resist\s+|immune\s+to\s+)$",
    re.IGNORECASE,
)
_STATUS_FALLBACK_QUALIFIER_SUFFIX_RE = re.compile(
    r"^(?:\s*[-:/]?\s*)(?:resist(?:ance|ant)?|immun(?:e|ity)|ward|tonic|elixir|potion|salve|antidote|water|ration|food|tea|soup|pack|kit|flask|pill|capsule|vial|serum|balm|cream|spray|gel|meal|drink|snack|brew|cure|relief|protection|shield|guard|proof)\b",
    re.IGNORECASE,
)


def lookup_status_registry_entry(name: str) -> Optional[Dict[str, Any]]:
    """Look up a canonical STATUS_REGISTRY entry by clean or bracketed status name.

    Fallback word-boundary matching rejects negation, resistance, and consumable/item qualifiers
    so tags like 'Poison Resistance', 'Anti-Poison Tonic', or 'Frozen Ration' never false-match.
    """
    raw = str(name or "").strip()
    if not raw:
        return None
    cleaned = re.sub(r"\s*\[.*?\]", "", raw).strip().lower().replace("_", " ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if cleaned in STATUS_REGISTRY:
        return STATUS_REGISTRY[cleaned]
    no_parens = re.sub(r"\s*\(.*?\)", "", cleaned).strip()
    if no_parens and no_parens in STATUS_REGISTRY:
        return STATUS_REGISTRY[no_parens]
    for key in sorted(STATUS_REGISTRY.keys(), key=len, reverse=True):
        if len(key) < 5:
            continue
        for match in re.finditer(rf"\b{re.escape(key)}\b", cleaned):
            prefix = cleaned[:match.start()]
            suffix = cleaned[match.end():]
            if _STATUS_FALLBACK_NEG_PREFIX_RE.search(prefix):
                continue
            if _STATUS_FALLBACK_QUALIFIER_SUFFIX_RE.match(suffix):
                continue
            return STATUS_REGISTRY[key]
    return None


def compute_hybrid_dot_potency(
    dot_type: str,
    applier_power: float,
    target_max_hp: int,
) -> float:
    """Compute hybrid DoT tick potency: max(base_flat, round(0.20 * applier_power + 0.03 * target_max_hp))."""
    key = str(dot_type or "").strip().lower()
    base_flat = 0.0
    if key in DOT_CONFIG:
        base_flat = float(DOT_CONFIG[key][0])
    else:
        reg = lookup_status_registry_entry(key)
        if reg is not None and float(reg.get("dot_base", 0.0) or 0.0) > 0.0:
            base_flat = float(reg["dot_base"])
        else:
            for cfg_k, (cfg_base, _) in DOT_CONFIG.items():
                if cfg_k in key:
                    base_flat = float(cfg_base)
                    break
    scaled = float(round(0.20 * max(0.0, float(applier_power or 0.0)) + 0.03 * max(0, int(target_max_hp or 0))))
    return float(max(base_flat, scaled))


def _signed_number(sign: str, num_str: str) -> float:
    val = float(num_str)
    return -val if sign == "-" else val


def _safe_status_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return int(val) if isinstance(val, bool) else default
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped:
            return default
        try:
            return int(stripped)
        except ValueError:
            try:
                return int(float(stripped))
            except (TypeError, ValueError):
                return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _safe_status_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(val) if isinstance(val, bool) else default
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped:
            return default
        try:
            return float(stripped)
        except ValueError:
            return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


_STATUS_MOD_SPECIAL_KEYS: Dict[str, str] = {
    "str": "STR", "str_": "STR", "per": "PER", "per_": "PER",
    "end": "END", "end_": "END", "cha": "CHA", "int": "INT",
    "int_": "INT", "agi": "AGI", "luk": "LUK", "luck": "LUK",
}


def extract_status_effect_modifiers(effect: Any) -> Dict[str, Any]:
    """Extract canonical STATUS_REGISTRY modifiers, structured metadata.modifiers, and bracket fallback (no double-counting)."""
    if isinstance(effect, Mapping):
        meta = effect.get("metadata") if isinstance(effect.get("metadata"), Mapping) else {}
        raw_tag = str(meta.get("raw_tag") or effect.get("name") or "").strip()
        name_src = str(effect.get("name") or raw_tag).strip()
        struct_mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
    else:
        meta = {}
        raw_tag = str(effect or "").strip()
        name_src = raw_tag
        struct_mods = {}

    clean_name = re.sub(r"\s*\[.*?\]", "", name_src).strip().lower()
    reg = lookup_status_registry_entry(clean_name or raw_tag)
    reg_special = dict(reg.get("special_deltas") or {}) if reg else {}
    out: Dict[str, Any] = {
        "name": clean_name,
        "registry_matched": reg is not None,
        "atk_mult": float(reg["atk_mult"]) if reg else 0.0,
        "matk_mult": float(reg["matk_mult"]) if reg else 0.0,
        "dt_flat": int(reg["dt_flat"]) if reg else 0,
        "dt_degrade_pct": 0.0,
        "dr_add": float(reg["dr_add"]) if reg else 0.0,
        "eva_flat": int(reg["eva_flat"]) if reg else 0,
        "acc_flat": int(reg["acc_flat"]) if reg else 0,
        "macc_flat": 0,
        "init_flat": int(reg["init_flat"]) if reg else 0,
        "crit_flat": float(reg["crit_flat"]) if reg else 0.0,
        "block_add": int(reg["block_add"]) if reg else 0,
        "damage_taken_mult": float(reg["damage_taken_mult"]) if reg else 1.0,
        "damage_dealt_mult": float(reg["damage_dealt_mult"]) if reg else 1.0,
        "mp_cost_add": int(reg["mp_cost_add"]) if reg else 0,
        "skip_turn": bool(reg["skip_turn"]) if reg else False,
        "has_acc_bracket": False,
        "special_deltas": reg_special,
        "max_hp_bonus": 0,
        "max_hp_bonus_pct": 0.0,
        "max_mp_bonus": 0,
        "max_mp_bonus_pct": 0.0,
        "hp_regen": 0,
        "mp_regen": 0,
        "elem_dr": {},
        "status_res": {},
        "stealth_noise_delta": 0,
        "stealth_conceal_bonus": 0,
        "thermal_effect": str(meta.get("thermal_effect") or "").strip().lower() or None,
        "morale_boost": False,
        "study_fatigue_shield": False,
        "social_dc_mod": 0,
        "flirty_dc_mod": 0,
        "interrogation_dc_mod": 0,
        "vibe_bonus": 0,
        "tactile_excitement_mult": 0.0,
    }

    structured_keys: Set[str] = set()
    if struct_mods:
        float_fields = (
            ("atk_mult", ("atk_mult", "atk_pct")),
            ("matk_mult", ("matk_mult", "matk_pct")),
            ("dt_degrade_pct", ("dt_degrade_pct",)),
            ("dr_add", ("dr_add", "dr")),
            ("crit_flat", ("crit_flat", "crit")),
            ("max_hp_bonus_pct", ("max_hp_bonus_pct",)),
            ("max_mp_bonus_pct", ("max_mp_bonus_pct",)),
            ("tactile_excitement_mult", ("tactile_excitement_mult",)),
        )
        for dest, aliases in float_fields:
            for ak in aliases:
                if ak in struct_mods:
                    out[dest] = _safe_status_float(struct_mods.get(ak), 0.0)
                    structured_keys.add(dest)
                    break

        int_fields = (
            ("dt_flat", ("dt_flat", "dt")),
            ("eva_flat", ("eva_flat", "eva")),
            ("acc_flat", ("acc_flat", "acc")),
            ("macc_flat", ("macc_flat", "macc")),
            ("init_flat", ("init_flat", "init_mod")),
            ("block_add", ("block_add",)),
            ("max_hp_bonus", ("max_hp_bonus",)),
            ("max_mp_bonus", ("max_mp_bonus",)),
            ("hp_regen", ("hp_regen",)),
            ("mp_regen", ("mp_regen",)),
            ("stealth_noise_delta", ("stealth_noise_delta",)),
            ("stealth_conceal_bonus", ("stealth_conceal_bonus",)),
            ("social_dc_mod", ("social_dc_mod",)),
            ("flirty_dc_mod", ("flirty_dc_mod",)),
            ("interrogation_dc_mod", ("interrogation_dc_mod",)),
            ("vibe_bonus", ("vibe_bonus",)),
        )
        for dest, aliases in int_fields:
            for ak in aliases:
                if ak in struct_mods:
                    out[dest] = _safe_status_int(struct_mods.get(ak), 0)
                    structured_keys.add(dest)
                    break

        if "thermal_effect" in struct_mods:
            te_val = str(struct_mods.get("thermal_effect") or "").strip().lower()
            out["thermal_effect"] = te_val if te_val in ("warming", "cooling", "drying") else None
        if "morale_boost" in struct_mods:
            out["morale_boost"] = bool(struct_mods.get("morale_boost"))
        if "study_fatigue_shield" in struct_mods:
            out["study_fatigue_shield"] = bool(struct_mods.get("study_fatigue_shield"))

        sp_struct = struct_mods.get("special_deltas")
        flat_sp_found: Dict[str, int] = {}
        if isinstance(sp_struct, Mapping):
            for sp_k, sp_v in sp_struct.items():
                mapped_k = _STATUS_MOD_SPECIAL_KEYS.get(str(sp_k or "").strip().lower())
                if mapped_k:
                    iv = _safe_status_int(sp_v, 0)
                    if iv != 0:
                        flat_sp_found[mapped_k] = flat_sp_found.get(mapped_k, 0) + iv
            out["special_deltas"] = flat_sp_found
            structured_keys.add("special_deltas")
        else:
            for sp_k, sp_v in struct_mods.items():
                mapped_k = _STATUS_MOD_SPECIAL_KEYS.get(str(sp_k or "").strip().lower())
                if mapped_k:
                    iv = _safe_status_int(sp_v, 0)
                    if iv != 0:
                        flat_sp_found[mapped_k] = flat_sp_found.get(mapped_k, 0) + iv
            if flat_sp_found:
                out["special_deltas"] = flat_sp_found
                structured_keys.add("special_deltas")

        raw_elem_dr = struct_mods.get("elem_dr")
        if isinstance(raw_elem_dr, Mapping):
            expanded_elem_dr: Dict[str, float] = {}
            for e_k, e_v in raw_elem_dr.items():
                ek_low = str(e_k or "").strip().lower()
                if not ek_low:
                    continue
                fv = _safe_status_float(e_v, 0.0)
                if fv == 0.0:
                    continue
                if abs(fv) > 1.0:
                    fv = fv / 100.0
                if ek_low in GROUPED_WARD_CLUSTERS:
                    for member_el in GROUPED_WARD_CLUSTERS[ek_low]:
                        expanded_elem_dr[member_el] = round(expanded_elem_dr.get(member_el, 0.0) + fv, 4)
                else:
                    canon_el = resolve_canonical_element(ek_low)
                    expanded_elem_dr[canon_el] = round(expanded_elem_dr.get(canon_el, 0.0) + fv, 4)
            out["elem_dr"] = expanded_elem_dr

        raw_sr = struct_mods.get("status_res")
        if isinstance(raw_sr, Mapping):
            parsed_sr: Dict[str, int] = {}
            for sr_k, sr_v in raw_sr.items():
                sk_low = str(sr_k or "").strip().lower()
                sv_i = _safe_status_int(sr_v, 0)
                if sk_low and sv_i > 0:
                    parsed_sr[sk_low] = sv_i
            out["status_res"] = parsed_sr

    if raw_tag:
        if "dt_flat" not in structured_keys:
            dt_pos = _TAG_DT_POS_RE.search(raw_tag)
            dt_neg = _TAG_DT_NEG_RE.search(raw_tag)
            if dt_pos or dt_neg:
                out["dt_flat"] = (int(dt_pos.group(1)) if dt_pos else 0) - (int(dt_neg.group(1)) if dt_neg else 0)

        if "dt_degrade_pct" not in structured_keys:
            dt_pct = _TAG_DT_PCT_NEG_RE.search(raw_tag)
            if dt_pct:
                out["dt_degrade_pct"] = int(dt_pct.group(1)) / 100.0

        dr_m = _TAG_DR_PCT_RE.search(raw_tag)
        if "dr_add" not in structured_keys and dr_m:
            out["dr_add"] = _signed_number(dr_m.group(1), dr_m.group(2)) / 100.0

        atk_m = _TAG_ATK_PCT_RE.search(raw_tag)
        matk_m = _TAG_MATK_PCT_RE.search(raw_tag)
        if "atk_mult" not in structured_keys and atk_m:
            atk_val = _signed_number(atk_m.group(1), atk_m.group(2)) / 100.0
            out["atk_mult"] = atk_val
            if atk_val < 0.0 and out["damage_dealt_mult"] < 1.0:
                out["damage_dealt_mult"] = 1.0
            if (
                "matk_mult" not in structured_keys
                and not matk_m
                and (atk_val < 0.0 or (reg is not None and float(reg.get("matk_mult", 0.0) or 0.0) != 0.0))
            ):
                out["matk_mult"] = atk_val

        if "matk_mult" not in structured_keys and matk_m:
            out["matk_mult"] = _signed_number(matk_m.group(1), matk_m.group(2)) / 100.0

        dmg_m = _TAG_DMG_PCT_RE.search(raw_tag)
        if dmg_m:
            out["damage_dealt_mult"] = max(0.1, round(1.0 + (_signed_number(dmg_m.group(1), dmg_m.group(2)) / 100.0), 4))
            if "atk_mult" not in structured_keys and not atk_m:
                out["atk_mult"] = 0.0
            if "matk_mult" not in structured_keys and not matk_m:
                out["matk_mult"] = 0.0

        def_m = _TAG_DEF_PCT_RE.search(raw_tag)
        if def_m and not dr_m and "dr_add" not in structured_keys and "dt_flat" not in structured_keys:
            dt_pos_chk = _TAG_DT_POS_RE.search(raw_tag)
            dt_neg_chk = _TAG_DT_NEG_RE.search(raw_tag)
            if not dt_pos_chk and not dt_neg_chk:
                def_val = _signed_number(def_m.group(1), def_m.group(2)) / 100.0
                if def_val >= 0.0:
                    out["dr_add"] = round(def_val, 4)
                    out["dt_flat"] = 0
                    out["damage_taken_mult"] = 1.0
                else:
                    out["damage_taken_mult"] = round(1.0 + abs(def_val), 4)

        if "eva_flat" not in structured_keys:
            eva_m = _TAG_EVA_RE.search(raw_tag)
            if eva_m:
                out["eva_flat"] = int(round(_signed_number(eva_m.group(1), eva_m.group(2))))

        if "acc_flat" not in structured_keys:
            acc_m = _TAG_ACC_RE.search(raw_tag)
            if acc_m:
                out["acc_flat"] = int(round(_signed_number(acc_m.group(1), acc_m.group(2))))
                out["has_acc_bracket"] = True

        if "init_flat" not in structured_keys:
            init_m = _TAG_INIT_RE.search(raw_tag)
            if init_m:
                out["init_flat"] = int(round(_signed_number(init_m.group(1), init_m.group(2))))

        if "crit_flat" not in structured_keys:
            crit_m = _TAG_CRIT_RE.search(raw_tag)
            if crit_m:
                out["crit_flat"] = _signed_number(crit_m.group(1), crit_m.group(2))

        if "block_add" not in structured_keys:
            block_m = _TAG_BLOCK_RE.search(raw_tag)
            if block_m:
                out["block_add"] = int(round(_signed_number(block_m.group(1), block_m.group(2))))

        if "special_deltas" not in structured_keys:
            special_deltas: Dict[str, int] = dict(out["special_deltas"])
            for sp_match in _STATUS_SPECIAL_TAG_RE.finditer(raw_tag):
                sp_key = str(sp_match.group(2) or "").upper()
                special_deltas[sp_key] = special_deltas.get(sp_key, 0) + int(sp_match.group(1))
            out["special_deltas"] = special_deltas

    return out


def _is_boss_or_miniboss(target: Mapping[str, Any]) -> bool:
    if bool(target.get("is_boss")):
        return True
    try:
        return int(target.get("tier_rank") or 0) >= 4
    except (TypeError, ValueError):
        return False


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
        reg_entry = lookup_status_registry_entry(name)
        explicit_cat = raw.get("category")
        category = explicit_cat if explicit_cat is not None else (reg_entry["category"] if reg_entry else "combat")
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

        # Auto-compute potency from bracket/metadata if not explicitly set for DoTs
        if potency == 0.0:
            meta_dot = metadata.get("dot_damage")
            if meta_dot is not None:
                try:
                    potency = float(meta_dot)
                except (TypeError, ValueError):
                    potency = 0.0
        if potency == 0.0:
            tag_for_dot = str(metadata.get("raw_tag") or raw_name or "")
            dot_m_dict = _TAG_DOT_RE.search(tag_for_dot)
            if dot_m_dict:
                potency = float(dot_m_dict.group(1))
        if potency == 0.0:
            if reg_entry and float(reg_entry["dot_base"]) > 0.0:
                potency = float(reg_entry["dot_base"])
            else:
                name_lower = name.lower()
                for k, (base_p, _) in DOT_CONFIG.items():
                    if k in name_lower:
                        potency = base_p
                        break

        if reg_entry and float(reg_entry["damage_taken_mult"]) != 1.0:
            metadata.setdefault("damage_taken_mult", float(reg_entry["damage_taken_mult"]))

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

    # Base potency & canonical category for recognized DoT / STATUS_REGISTRY types
    reg_str_entry = lookup_status_registry_entry(name_str)
    if category == "combat" and reg_str_entry is not None:
        category = str(reg_str_entry["category"])

    dot_tag_m = _TAG_DOT_RE.search(raw_str)
    if dot_tag_m:
        potency = float(dot_tag_m.group(1))
    else:
        potency = float(reg_str_entry["dot_base"]) if (reg_str_entry and float(reg_str_entry["dot_base"]) > 0.0) else 0.0
    for k, (base_p, default_dur) in DOT_CONFIG.items():
        if k in eff_lower:
            if potency == 0.0:
                potency = base_p
            if duration_type == "turns" and not turn_match:
                remaining_duration = int(default_dur)
                max_duration = int(default_dur)
            break

    # Stagger metadata & bracket modifier preservation for attribute parsing
    metadata: Dict[str, Any] = {}
    if "[" in raw_str:
        metadata["raw_tag"] = raw_str
    if reg_str_entry and float(reg_str_entry["damage_taken_mult"]) != 1.0:
        metadata.setdefault("damage_taken_mult", float(reg_str_entry["damage_taken_mult"]))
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


_PROTECTED_SLOTTED_CATEGORIES: frozenset[str] = frozenset({
    "meal", "drink", "social", "intimate", "weather",
})
_PROTECTED_CONSUMABLE_SLOTS: frozenset[str] = frozenset({
    "meal", "drink", "elixir", "coating", "narrative",
})


def _is_eviction_exempt_status(item: Any) -> bool:
    """Return True if a status entry must never be evicted by combat debuff cap enforcement."""
    if is_weapon_coating_status(item):
        return True
    inst = normalize_status_effect(item)
    cat_low = str(inst.get("category") or "").strip().lower()
    dur_type = str(inst.get("duration_type") or "").strip().lower()
    nm_low = str(inst.get("name") or "").strip().lower()
    if cat_low in _PROTECTED_SLOTTED_CATEGORIES or dur_type == "minutes":
        return True
    if "aroused" in nm_low or nm_low in CLASSROOM_EFFORT_STATUS_TAGS:
        return True
    if isinstance(item, Mapping):
        meta = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
        if meta.get("expires_at_minute") is not None:
            return True
        if str(meta.get("consumable_slot") or "").strip().lower() in _PROTECTED_CONSUMABLE_SLOTS:
            return True
    return False


def _evict_oldest_status_if_full(effects_list: List[Any], max_count: int = MAX_ACTIVE_STATUS_EFFECTS) -> None:
    """Keep transient active status effects bounded to `max_count` without evicting slotted/OOC/minute-timed/coating/aroused tags."""
    while len(effects_list) >= max_count:
        evict_idx = -1
        for i, item in enumerate(effects_list):
            if _is_eviction_exempt_status(item):
                continue
            inst = normalize_status_effect(item)
            nm_low = inst["name"].lower()
            if inst.get("duration_type") == "turns" and not any(
                prot in nm_low for prot in ("enraged", "breached", "staggered", "stunned", "paralyzed", "frozen", "asleep")
            ):
                evict_idx = i
                break
        if evict_idx < 0:
            for i, item in enumerate(effects_list):
                if _is_eviction_exempt_status(item):
                    continue
                inst = normalize_status_effect(item)
                if inst.get("duration_type") == "turns" and "enraged" not in inst["name"].lower():
                    evict_idx = i
                    break
        if evict_idx < 0:
            for i, item in enumerate(effects_list):
                if not _is_eviction_exempt_status(item):
                    evict_idx = i
                    break
        if evict_idx < 0:
            return
        effects_list.pop(evict_idx)


_STATUS_RESIST_CAP = 0.80


def _resolve_status_resist_ratio(
    attrs: Mapping[str, Any],
    key: str,
    *,
    status_res: Optional[Mapping[str, Any]] = None,
    entity: Optional[Mapping[str, Any]] = None,
) -> float:
    """Resolve stun_res/knockdown_res/hazard_res from explicit status_res arg, nested status_res, or top-level keys."""
    if isinstance(status_res, Mapping) and key in status_res and status_res.get(key) is not None:
        try:
            return max(0.0, min(_STATUS_RESIST_CAP, float(status_res.get(key) or 0.0) / 100.0))
        except (TypeError, ValueError):
            return 0.0
    candidates: List[float] = []
    sources: List[Mapping[str, Any]] = []
    if isinstance(attrs.get("status_res"), Mapping):
        sources.append(attrs["status_res"])
    sources.append(attrs)
    if isinstance(entity, Mapping):
        if isinstance(entity.get("status_res"), Mapping):
            sources.append(entity["status_res"])
        sources.append(entity)
    for src in sources:
        if key in src and src.get(key) is not None:
            try:
                candidates.append(float(src.get(key) or 0.0))
            except (TypeError, ValueError):
                continue
    pct = max(candidates) if candidates else 0.0
    return max(0.0, min(_STATUS_RESIST_CAP, pct / 100.0))


def apply_status_effect(
    entity: Dict[str, Any],
    effect: Union[str, Dict[str, Any], StatusEffectInstance],
    source: str = "",
    target_attrs: Optional[Dict[str, Any]] = None,
    combat_log: Optional[List[str]] = None,
    rng: Optional[random.Random] = None,
    *,
    status_res: Optional[Mapping[str, Any]] = None,
    source_attrs: Optional[Mapping[str, Any]] = None,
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
    immunities_raw = attrs.get("immunities") if "immunities" in attrs else entity.get("immunities")
    if isinstance(immunities_raw, (list, tuple, set)) and immunities_raw:
        imm_list = [str(x).strip() for x in immunities_raw if str(x or "").strip()]
        if imm_list:
            status_channel = ""
            if any(k in name_lower for k in ("poison", "venom", "toxic", "acid", "corros")):
                status_channel = "bio"
            elif any(k in name_lower for k in ("burn", "ignit")):
                status_channel = "fire"
            elif any(k in name_lower for k in ("chill", "frost", "froz")):
                status_channel = "ice"
            elif "shock" in name_lower:
                status_channel = "electric"
            elif any(k in name_lower for k in ("soaked", "wet")):
                status_channel = "water"
            elif "disrupt" in name_lower:
                status_channel = "arcane"
            elif "confus" in name_lower:
                status_channel = "psychic"
            imm_low_set = {x.lower() for x in imm_list}
            is_status_immune = (
                name_lower in imm_low_set
                or matches_damage_type(imm_list, name_lower)
                or (bool(status_channel) and matches_damage_type(imm_list, status_channel))
            )
            if is_status_immune:
                target_name = entity.get("name", "The target")
                if combat_log is not None:
                    combat_log.append(f"🛡️ **{target_name}** is immune to *{instance['name']}*!")
                return False

    target_tags: Set[str] = set(attrs.get("tags", [])) | set(attrs.get("gear_tags", []))
    for existing in entity.get("status_effects", []):
        if isinstance(existing, dict):
            target_tags.update(existing.get("name", "").lower().split())
        elif isinstance(existing, str):
            target_tags.update(existing.lower().split())

    checked_res_keys: Set[str] = set()
    is_toxic = any(k in name_lower for k in ("poison", "toxic", "acid", "corros", "gas", "suffocat", "chemical", "radiation", "fallout"))
    if is_toxic:
        checked_res_keys.add("hazard_res")
        hazmat_active = bool(attrs.get("gas_immune")) or any(
            t in target_tags for t in ("hazmat", "gas_mask", "gas_immune", "environmental_isolation", "sealed_environment")
        )
        if hazmat_active:
            target_name = entity.get("name", "The target")
            if combat_log is not None:
                combat_log.append(f"🛡️ **{target_name}**'s sealed Hazmat gear repelled the toxic hazard (*{instance['name']}*)!")
            return False
        hazard_resist = _resolve_status_resist_ratio(attrs, "hazard_res", status_res=status_res, entity=entity)
        if hazard_resist > 0.0:
            _rng = rng if rng is not None else random
            if _rng.random() < hazard_resist:
                target_name = entity.get("name", "The target")
                if combat_log is not None:
                    combat_log.append(f"🛡️ **{target_name}**'s protective gear resisted the hazard (*{instance['name']}*)!")
                return False

    if "blind" in name_lower:
        if bool(attrs.get("blind_immune")) or "blind_immune" in target_tags:
            target_name = entity.get("name", "The target")
            if combat_log is not None:
                combat_log.append(f"🛡️ **{target_name}**'s protective eyewear prevented blindness (*{instance['name']}*)!")
            return False

    if "stun" in name_lower or "paralyz" in name_lower:
        checked_res_keys.add("stun_res")
        stun_resist = _resolve_status_resist_ratio(attrs, "stun_res", status_res=status_res, entity=entity)
        if stun_resist > 0.0:
            _rng = rng if rng is not None else random
            if _rng.random() < stun_resist:
                target_name = entity.get("name", "The target")
                if combat_log is not None:
                    combat_log.append(f"🛡️ **{target_name}**'s headgear resisted the stun (*{instance['name']}*)!")
                return False

    if any(k in name_lower for k in ("prone", "knockdown", "crippl")):
        checked_res_keys.add("knockdown_res")
        kd_resist = _resolve_status_resist_ratio(attrs, "knockdown_res", status_res=status_res, entity=entity)
        if kd_resist > 0.0:
            _rng = rng if rng is not None else random
            if _rng.random() < kd_resist:
                target_name = entity.get("name", "The target")
                if combat_log is not None:
                    combat_log.append(f"🛡️ **{target_name}**'s footing resisted the knockdown (*{instance['name']}*)!")
                return False

    # Generic named status resistance lookup (capped at _STATUS_RESIST_CAP = 0.80)
    name_norm = re.sub(r"[^a-z0-9]+", "_", name_lower).strip("_")
    generic_keys: List[str] = []
    for cand in (name_lower, name_norm, f"{name_norm}_res"):
        if cand and cand not in checked_res_keys and cand not in generic_keys:
            generic_keys.append(cand)
    if generic_keys:
        named_resist = max(
            _resolve_status_resist_ratio(attrs, k, status_res=status_res, entity=entity)
            for k in generic_keys
        )
        if named_resist > 0.0:
            _rng = rng if rng is not None else random
            if _rng.random() < named_resist:
                target_name = entity.get("name", "The target")
                if combat_log is not None:
                    combat_log.append(f"🛡️ **{target_name}**'s ward resisted (*{instance['name']}*)!")
                return False

    # Heavy armor stagger resistance (-25% stagger chance by default)
    if "stagger" in name_lower:
        stagger_resist = max(0.0, min(0.75, float(attrs.get("stagger_resist", 0.0) or 0.0)))
        if stagger_resist > 0.0:
            _rng = rng if rng is not None else random
            if _rng.random() < stagger_resist:
                target_name = entity.get("name", "The target")
                if combat_log is not None:
                    combat_log.append(f"🛡️ **{target_name}**'s heavy armor resisted the stagger!")
                return False

    # Hostile-only status_duration extension (category in debuff/dot/cc; Hard CC max +1t; cap 5t)
    # and generic DoT status_potency_pct scaling when not already pre-scaled by player_spells.py.
    reg_eff = lookup_status_registry_entry(name_lower)
    is_hard_cc_eff = any(cc in name_lower for cc in HARD_CC_NAMES) or bool(reg_eff and reg_eff.get("hard_cc"))
    if isinstance(source_attrs, Mapping):
        if source not in ("player_spell", "curse_spell", "curse_twinned") and float(instance.get("potency") or 0.0) > 0.0:
            st_pot_bonus = max(0.0, float(source_attrs.get("status_potency_pct", 0.0) or 0.0))
            if st_pot_bonus > 0.0:
                scaled_pot = float(instance["potency"]) * (1.0 + st_pot_bonus)
                instance["potency"] = round(scaled_pot, 2)
                if isinstance(instance.get("metadata"), dict) and instance["metadata"].get("dot_damage"):
                    instance["metadata"]["dot_damage"] = max(1, int(round(scaled_pot)))
        try:
            raw_sd = max(0, min(2, int(source_attrs.get("status_duration", 0) or 0)))
        except (TypeError, ValueError):
            raw_sd = 0
        eff_cat = str((reg_eff.get("category") if reg_eff else None) or instance.get("category") or "").strip().lower()
        if (
            raw_sd > 0
            and eff_cat in ("debuff", "dot", "cc")
            and not is_weapon_coating_status(instance)
            and instance.get("duration_type") == "turns"
            and int(instance.get("max_duration", 0) or 0) > 0
        ):
            bonus_turns = min(1, raw_sd) if is_hard_cc_eff else min(2, raw_sd)
            base_dur = max(1, int(instance["max_duration"]))
            extended_dur = max(base_dur, min(5, base_dur + bonus_turns))
            instance["remaining_duration"] = extended_dur
            instance["duration"] = extended_dur
            instance["max_duration"] = extended_dur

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

            reg_cc = lookup_status_registry_entry(name_lower)
            is_hard_cc = any(cc in name_lower for cc in HARD_CC_NAMES) or bool(reg_cc and reg_cc.get("hard_cc"))
            if is_hard_cc:
                # CC intensity stacks remain locked at 1
                existing_inst["intensity_stacks"] = 1
            else:
                # DoT / debuff intensity increments up to 3 stacks (+50% per stack)
                cur_stacks = existing_inst.get("intensity_stacks", 1)
                existing_inst["intensity_stacks"] = min(3, cur_stacks + 1)

            # Preserve or update metadata and scaled DoT potency
            if float(instance.get("potency") or 0.0) > 0.0:
                existing_inst["potency"] = max(float(existing_inst.get("potency") or 0.0), float(instance["potency"]))
            if instance.get("metadata"):
                existing_inst.setdefault("metadata", {}).update(instance["metadata"])

            effects_list[idx] = existing_inst
            return True

    # New condition: enforce max active status cap before appending normalized instance
    _evict_oldest_status_if_full(effects_list, MAX_ACTIVE_STATUS_EFFECTS)
    effects_list.append(instance)
    return True


def _apply_dot_damage_to_entity(
    entity: Dict[str, Any],
    dmg_int: int,
    *,
    non_lethal_mode: bool = False,
    pre_lethal_hook: Optional[Any] = None,
    combat_log: Optional[List[str]] = None,
    apex_state: Optional[Dict[str, Any]] = None,
    target_attrs: Optional[Mapping[str, Any]] = None,
) -> int:
    if dmg_int <= 0:
        return 0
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
        floor_hp = 0
        if cur_hp > 0 and (cur_hp - actual) <= 0 and pre_lethal_hook is not None:
            hook_res = pre_lethal_hook(entity, actual, None)
            if isinstance(hook_res, dict):
                if hook_res.get("damage") is not None:
                    actual = max(0, int(hook_res["damage"]))
                if hook_res.get("floor_hp") is not None:
                    floor_hp = max(0, int(hook_res["floor_hp"]))
                if hook_res.get("message") and combat_log is not None:
                    combat_log.append(str(hook_res["message"]))
            elif isinstance(hook_res, (int, float)) and not isinstance(hook_res, bool):
                actual = max(0, int(hook_res))
        if (
            cur_hp > 0
            and (cur_hp - actual) <= 0
            and floor_hp <= 0
            and isinstance(apex_state, dict)
            and not apex_state.get("unbreakable_used")
            and not entity.get("_is_party_npc")
            and not entity.get("is_enemy")
            and not entity.get("is_monster")
            and not entity.get("is_summon")
            and (str(entity.get("entity_type") or "").lower() == "player" or entity.get("user_id") is not None)
        ):
            _end_ub = int(entity.get("end_", (entity.get("stats") or {}).get("END", 0)) or 0)
            has_unbreakable = (
                bool(target_attrs.get("has_unbreakable_grit"))
                if isinstance(target_attrs, Mapping)
                else _end_ub >= 11
            )
            if has_unbreakable:
                apex_state["unbreakable_used"] = True
                floor_hp = 1
                apply_status_effect(entity, "Unbreakable Grit [+6 DT] [1 turn]", source="apex_unbreakable")
                if combat_log is not None:
                    t_name_ub = entity.get("name", "Hero")
                    combat_log.append(
                        f"🔥 **UNBREAKABLE!** **{t_name_ub}** refused to fall — clinging to **1 HP** with **+6 DT**!"
                    )
        entity["hp"] = max(floor_hp, cur_hp - actual)
    return dmg_int


def _cap_dot_for_target(target: Mapping[str, Any], total_dot: float) -> int:
    dmg_int = int(round(total_dot))
    if dmg_int <= 0:
        return 0
    if _is_boss_or_miniboss(target):
        raw_max_hp = target.get("max_hp")
        max_hp = int(raw_max_hp) if raw_max_hp is not None else max(1, int(target.get("hp") or 1))
        cap = max(1, int(round(max_hp * 0.08)))
        dmg_int = min(dmg_int, cap)
    return dmg_int


def tick_dot_damage(
    target: Dict[str, Any],
    *,
    non_lethal_mode: bool = False,
    is_wet: bool = False,
    weather_archetype: str = "",
    apply_damage: bool = True,
) -> int:
    """Compute (and optionally apply) one round of stacked DoT tick damage on `target`.

    Applies 1.0x / 1.5x / 2.0x intensity stack multipliers and caps total per-tick DoT
    damage at 8% of target max_hp for bosses/minibosses (is_boss or tier_rank >= 4).
    """
    if not isinstance(target, dict):
        return 0
    raw_effects = target.get("status_effects")
    if not raw_effects:
        return 0
    effects = _coerce_status_entries(raw_effects)
    rain_quench = bool(
        is_wet
        or bool(target.get("is_wet"))
        or str(weather_archetype or "").strip().lower() in ("heavy_rain", "thunderstorm")
    )
    total_dot = 0.0
    for eff in effects:
        inst = normalize_status_effect(eff)
        if inst["potency"] <= 0.0:
            continue
        name_lower = inst["name"].lower()
        is_fire_burn = ("burn" in name_lower or "ignite" in name_lower) and not (
            "corrosive" in name_lower or "acid" in name_lower
        )
        quenched_this_effect = bool(rain_quench and is_fire_burn)
        stacks = inst.get("intensity_stacks", 1)
        mult = INTENSITY_MULTIPLIERS.get(stacks, 1.0 + 0.5 * (stacks - 1))
        potency_tick = inst["potency"] * (0.5 if quenched_this_effect else 1.0)
        total_dot += potency_tick * mult

    dmg_int = _cap_dot_for_target(target, total_dot)
    if apply_damage and dmg_int > 0:
        _apply_dot_damage_to_entity(target, dmg_int, non_lethal_mode=non_lethal_mode)
    return dmg_int


_WEAPON_COATING_ELEMENT_ALIASES: Dict[str, str] = {
    alias: resolve_canonical_element(alias)
    for alias in (
        "fire", "flame", "flames", "pyro", "burn", "heat",
        "water", "aqua", "hydro", "tidal",
        "wind", "air", "gale", "tempest", "aero", "zephyr",
        "earth", "stone", "rock", "terra",
        "frost", "ice", "cryo", "cold", "chill",
        "shock", "electric", "lightning", "electricity", "volt", "arc", "emp", "thunder",
        "poison", "venom", "toxic", "acid", "corrosive", "bio", "spore",
        "holy", "radiant", "divine", "sacred", "light",
        "dark", "shadow", "necrotic", "void", "umbral",
        "aether", "arcane", "magical", "hume", "rift",
        "psychic", "psionic", "mental", "mind", "cognito", "neural",
    )
}

_WEAPON_COATING_TAG_RE = re.compile(
    r"^([a-z]+)\s+(?:coating|imbue)(?:\s+\[(\d+)%\])?(?:\s+\[(\d+)\s*turns?\])?$",
    re.IGNORECASE,
)


def parse_weapon_coating_from_statuses(status_effects: Any) -> Optional[Dict[str, Any]]:
    """Parse an active `<Elem> Coating [N turns]` or `<Elem> Imbue` status into a weapon coating dict."""
    if not status_effects:
        return None
    entries = _coerce_status_entries(status_effects)
    for entry in reversed(entries):
        meta: Mapping[str, Any] = {}
        if isinstance(entry, Mapping):
            meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
            raw_label = str(meta.get("raw_tag") or entry.get("name") or "").strip()
            dur_type_low = str(entry.get("duration_type") or "").strip().lower()
            fallback_rounds = None if dur_type_low == "minutes" else entry.get("remaining_duration")
        else:
            raw_label = str(entry or "").strip()
            fallback_rounds = None
        raw_elem = ""
        pct_raw = None
        turns_raw = None
        if raw_label:
            match = _WEAPON_COATING_TAG_RE.match(raw_label)
            if match:
                raw_elem = str(match.group(1) or "").strip().lower()
                pct_raw = match.group(2)
                turns_raw = match.group(3)
        if not raw_elem and (meta.get("is_weapon_coating") or str(meta.get("consumable_slot") or "").lower() == "coating") and meta.get("element"):
            raw_elem = str(meta.get("element") or "").strip().lower()
        if not raw_elem:
            continue
        canon_elem = resolve_canonical_element(_WEAPON_COATING_ELEMENT_ALIASES.get(raw_elem, raw_elem))
        if fallback_rounds is not None:
            rounds = _safe_status_int(fallback_rounds, _safe_status_int(turns_raw, 3))
        elif turns_raw is not None:
            rounds = _safe_status_int(turns_raw, 3)
        else:
            rounds = _safe_status_int(meta.get("rounds"), 3)
        if rounds <= 0:
            continue
        if pct_raw is not None:
            pct = max(0.1, min(1.0, int(pct_raw) / 100.0))
        else:
            pct = max(0.1, min(1.0, _safe_status_float(meta.get("convert_pct"), 1.0)))
        out: Dict[str, Any] = {
            "element": canon_elem,
            "rounds": rounds,
            "convert_pct": pct,
        }
        if meta.get("proc_chance") is not None:
            out["proc_chance"] = max(0.0, min(1.0, _safe_status_float(meta.get("proc_chance"), 0.0)))
        if meta.get("expires_at_minute") is not None:
            out["expires_at_minute"] = meta.get("expires_at_minute")
        return out
    return None


def is_weapon_coating_status(entry: Any) -> bool:
    """Return True if a status entry represents an active elemental weapon coating or imbue tag."""
    if isinstance(entry, Mapping):
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
        if meta.get("is_weapon_coating") or str(meta.get("consumable_slot") or "").strip().lower() == "coating":
            return True
        raw_label = str(meta.get("raw_tag") or entry.get("name") or "").strip()
    else:
        raw_label = str(entry or "").strip()
    return bool(raw_label and _WEAPON_COATING_TAG_RE.match(raw_label))


def hydrate_weapon_coating(actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Ensure `actor['weapon_coating']` is hydrated from persisted `<Elem> Coating` / `<Elem> Imbue` tags."""
    if not isinstance(actor, dict):
        return None
    existing = actor.get("weapon_coating")
    if isinstance(existing, dict) and existing.get("element"):
        if int(existing.get("rounds", 0) or 0) > 0:
            return existing
        if existing.get("expires_at_minute") is not None:
            hydrated = {**existing, "rounds": 3}
            actor["weapon_coating"] = hydrated
            return hydrated
    parsed = parse_weapon_coating_from_statuses(actor.get("status_effects"))
    if parsed is not None:
        actor["weapon_coating"] = parsed
        return parsed
    actor.pop("weapon_coating", None)
    return None


_HOSTILE_STATUS_CATEGORIES: frozenset[str] = frozenset({"debuff", "dot", "cc"})
CLEANSEABLE_NEGATIVE_SOCIAL_NAMES: frozenset[str] = frozenset({"study fatigue", "mental burnout"})


def clear_hostile_statuses(
    entity: Dict[str, Any],
    *,
    targets: Optional[Sequence[str]] = None,
) -> List[str]:
    """Remove hostile statuses (debuff, dot, cc — or explicit `targets`) while preserving buffs, meals, drinks, coatings, and social/intimate tags."""
    if not isinstance(entity, dict):
        return []
    entries = _coerce_status_entries(entity.get("status_effects"))
    target_low = {str(t).strip().lower() for t in (targets or ()) if str(t).strip()}
    clear_all_hostile = not target_low or "all" in target_low

    kept: List[Any] = []
    cleared: List[str] = []
    for entry in entries:
        inst = normalize_status_effect(entry)
        name_clean = inst["name"]
        name_lower = name_clean.lower()
        cat_low = str(inst.get("category") or "").strip().lower()
        is_coating = is_weapon_coating_status(entry)

        if clear_all_hostile:
            if not is_coating and (cat_low in _HOSTILE_STATUS_CATEGORIES or name_lower in CLEANSEABLE_NEGATIVE_SOCIAL_NAMES):
                cleared.append(name_clean)
                continue
        else:
            matched_target = any(
                (t_key == name_lower or (len(t_key) >= 4 and t_key in name_lower and not _STATUS_FALLBACK_QUALIFIER_SUFFIX_RE.match(name_lower[name_lower.find(t_key) + len(t_key):])))
                for t_key in target_low
            )
            if matched_target and not is_coating:
                cleared.append(name_clean)
                continue
        kept.append(entry)

    entity["status_effects"] = kept
    return cleared


def clear_combat_statuses(entity: Dict[str, Any]) -> List[str]:
    """Remove combat-scoped statuses (buff, debuff, cc, dot, stance, combat) while preserving non-combat tags."""
    if not isinstance(entity, dict):
        return []
    entries = _coerce_status_entries(entity.get("status_effects"))
    kept: List[Any] = []
    cleared: List[str] = []
    for entry in entries:
        inst = normalize_status_effect(entry)
        name_clean = inst["name"]
        name_lower = name_clean.lower()
        cat_low = str(inst.get("category") or "").strip().lower()
        dur_type = str(inst.get("duration_type") or "").strip().lower()

        is_non_combat = (
            cat_low in NON_COMBAT_STATUS_CATEGORIES
            or dur_type == "minutes"
            or any(k in name_lower for k in NON_COMBAT_KEYWORDS)
            or any(k in name_lower for k in _NON_COMBAT_PRESERVE_KEYWORDS)
        )
        if not is_non_combat and cat_low in COMBAT_STATUS_CATEGORIES:
            cleared.append(name_clean)
            continue
        kept.append(entry)
    entity["status_effects"] = kept
    return cleared


def tick_status_instance_timers(
    entity: Dict[str, Any],
    non_lethal_mode: bool = False,
    *,
    is_wet: bool = False,
    weather_archetype: str = "",
    pre_lethal_hook: Optional[Any] = None,
    combat_log: Optional[List[str]] = None,
    apex_state: Optional[Dict[str, Any]] = None,
    target_attrs: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Ticks turn timers on active status effects and applies DoT damage.

    Calculates DoT damage based on potency and intensity stacks:
      - 1 stack:  1.0x potency
      - 2 stacks: 1.5x potency
      - 3 stacks: 2.0x potency

    Caps total DoT damage per tick at 8% of max_hp for bosses/minibosses (is_boss or tier_rank >= 4).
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

        # Social / Intimate / Meal / Drink / Weather / Minute tags do not tick down on combat turns
        if inst["category"] in ("social", "intimate", "meal", "drink", "weather") or inst["duration_type"] in ("minutes", "permanent"):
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

    # Apply aggregated DoT damage with boss/miniboss 8% cap and optional pre-lethal hook
    dmg_int = _cap_dot_for_target(entity, total_dot)
    _apply_dot_damage_to_entity(
        entity,
        dmg_int,
        non_lethal_mode=non_lethal_mode,
        pre_lethal_hook=pre_lethal_hook,
        combat_log=combat_log,
        apex_state=apex_state,
        target_attrs=target_attrs,
    )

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
        "atk_mult": 0.0,
        "matk_mult": 0.0,
        "dt_flat": 0.0,
        "dr_add": 0.0,
        "eva_flat": 0.0,
        "acc_flat": 0.0,
        "init_flat": 0.0,
        "crit_flat": 0.0,
        "block_add": 0.0,
        "mp_cost_add": 0.0,
        "skip_turn": 0.0,
    }
    effects = entity.get("status_effects", [])
    if not isinstance(effects, list):
        return mods

    for eff in effects:
        if eff is None or (isinstance(eff, str) and not eff.strip()):
            continue
        parsed = extract_status_effect_modifiers(eff)
        name_lower = parsed["name"]
        mods["damage_taken_mult"] *= float(parsed["damage_taken_mult"])
        mods["damage_dealt_mult"] *= float(parsed["damage_dealt_mult"])
        mods["atk_mult"] += float(parsed["atk_mult"])
        mods["matk_mult"] += float(parsed["matk_mult"])
        mods["dt_flat"] += float(parsed["dt_flat"])
        mods["dr_add"] += float(parsed["dr_add"])
        mods["eva_flat"] += float(parsed["eva_flat"])
        mods["acc_flat"] += float(parsed["acc_flat"])
        mods["init_flat"] += float(parsed["init_flat"])
        mods["crit_flat"] += float(parsed["crit_flat"])
        mods["block_add"] += float(parsed["block_add"])
        mods["mp_cost_add"] += float(parsed["mp_cost_add"])
        if parsed["skip_turn"]:
            mods["skip_turn"] = 1.0
        # Single-owner accuracy routing (prevents double-counting with attributes.py / player_turn.py):
        # - blinded penalty is owned by accuracy_mult=0.6 (Task 4 unifies turn hit math)
        # - explicit [±N ACC] bracket tags and Study Fatigue/Mental Burnout are owned by attributes.py
        # - unbracketed STATUS_REGISTRY acc_flat entries are owned by accuracy_bonus here
        if parsed.get("registry_matched") and "blinded" in name_lower and not parsed.get("has_acc_bracket"):
            mods["accuracy_mult"] *= 0.6
        elif (
            parsed["acc_flat"]
            and not parsed.get("has_acc_bracket")
            and name_lower not in ("study fatigue", "mental burnout")
        ):
            mods["accuracy_bonus"] += float(parsed["acc_flat"])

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
    *,
    duration_mult: float = 1.0,
    burnout_immune: bool = False,
) -> Dict[str, Any]:
    """Applies classroom effort status transitions without colliding with sleep-deprivation tags.

    Rules:
      - ``"extra"`` (first time): applies ``Study Fatigue`` [180 min * duration_mult].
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
        if has_burnout or (has_study_fatigue and not burnout_immune):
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
        eff_mult = max(0.0, float(duration_mult))
        if eff_mult <= 0.0:
            return {
                "status_effects": updated,
                "hp_mp_restore_pct": 0.0,
                "cleared_fatigued": False,
                "applied_tag": None,
            }
        eff_duration = max(1, int(round(CLASSROOM_EFFORT_DURATION_MINUTES * eff_mult)))
        updated.append(
            _build_classroom_status_instance(
                STATUS_STUDY_FATIGUE,
                now_minute=cur_min,
                duration_minutes=eff_duration,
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
