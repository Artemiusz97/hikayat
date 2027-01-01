"""Excitement meter step engine, status key derivation, and partner demand rolls.

Belongs here: turn-level player/partner meter updates, climax & refractory state transitions, and demand rolls.
Does not belong here: choice blueprint templates (`blueprints.py`), choice validation (`choice_guards.py`), or DB schemas (`db/`).
"""
from __future__ import annotations

import copy
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

import db
from mechanics.social.drives.constants import STAGE_KEY_MAP, STAGE_ORDER
from mechanics.social.drives.wants import normalize_stage_code

from .classifier import (
    _actor_has_aroused,
    _normalize_partner_pronouns,
    classify_intimate_act,
    get_actor_endurance,
    is_actively_targeted_in_action,
    is_name_in_turn,
    scope_text_to_partner,
)
from .constants import (
    ALL_GENITAL_KEYWORDS,
    AROUSED_DECAY_PER_TURN,
    BASE_DECAY_PER_TURN,
    DEMAND_BASE_RATES,
    INTIMATE_DECAY_GRACE_TURNS,
    LEGACY_DEMAND_BASE_RATES,
    OPENNESS_MODIFIERS,
    SENSUAL_MAINTENANCE_KEYWORDS,
    matches_boundary,
    sanitize_scunthorpe_text,
)
from .aroused import (
    clear_actor_aroused_sources,
    drop_partner_aroused_stacks,
    extract_partner_arousal_sources,
    get_partner_aroused_stack_count,
    retain_top_partner_aroused_stacks,
    tick_and_apply_partner_aroused_sources,
)
from .modifiers import (
    calculate_tug_of_war_excitement_delta,
    detect_targeted_anatomy_parts,
    evaluate_anatomy_excitement_modifiers,
    evaluate_preference_excitement_modifiers,
)
from .refractory_display import is_in_refractory_cooldown


def derive_excitement_status_key(status: str, meter: int = 0) -> str:
    """Maps a raw excitement status label and meter value to a canonical 5-language i18n key."""
    st_low = str(status or "").strip().lower()
    if st_low:
        if "climaxed (spent)" in st_low:
            return "climaxed_spent"
        if "climaxed (hypersensitive)" in st_low:
            return "climaxed_hypersensitive"
        if "climax reached" in st_low or "climax" in st_low:
            return "climax_reached"
        if "turned off" in st_low or "recoiling" in st_low:
            return "turned_off_recoiling"
        if "aftershocks" in st_low:
            return "aftershocks"
        if "cooling down" in st_low:
            return "cooling_down"
        if "cooled down" in st_low:
            return "cooled_down"
        if "lingering heat" in st_low:
            return "lingering_heat"
        if "catching breath" in st_low:
            return "catching_breath"
        if "watching with arousal" in st_low:
            return "watching_with_arousal"
        if "on the brink" in st_low or "edging" in st_low:
            return "on_the_brink"
        if "deepening pleasure" in st_low:
            return "deepening_pleasure"
        if "rising pleasure" in st_low:
            return "rising_pleasure"
        if "stirring" in st_low:
            return "stirring"
        if "maintaining rhythm" in st_low:
            return "maintaining_rhythm"
        if "sensual warmth" in st_low:
            return "sensual_warmth"
        if "arousal building" in st_low:
            return "arousal_building"
        if "warming up" in st_low:
            return "warming_up"

    m_val = int(meter or 0)
    if m_val >= 100:
        return "climax_reached"
    if m_val >= 75:
        return "on_the_brink"
    if m_val >= 50:
        return "deepening_pleasure"
    if m_val >= 25:
        return "rising_pleasure"
    if m_val > 0:
        return "stirring"
    return "warming_up"


def _resolve_drive_state_name(
    drive_state: Optional[Any],
    partner_contact: Optional[Dict[str, Any]] = None,
) -> str:
    """Extract normalized NPC drive state ('neutral', 'wants_romance', 'lustful', 'afterglow')."""
    if isinstance(drive_state, str) and drive_state.strip():
        return drive_state.strip().lower()
    if isinstance(drive_state, dict):
        st = str(drive_state.get("state") or "").strip().lower()
        if st:
            return st
    if isinstance(partner_contact, dict):
        raw = partner_contact.get("drive_state")
        if isinstance(raw, str) and raw.strip():
            return raw.strip().lower()
        if isinstance(raw, dict):
            st = str(raw.get("state") or "").strip().lower()
            if st:
                return st
        vis = str(partner_contact.get("visible_drive_state") or "").strip().lower()
        if vis:
            return vis
    return "neutral"


def roll_partner_demand(
    partner_contact: Dict[str, Any],
    *,
    has_bystanders: bool = False,
    session_id: Optional[Any] = None,
    turn_number: Optional[int] = None,
    partner_id: Optional[str] = None,
    drive_state: Optional[Any] = None,
) -> bool:
    """
    Computes whether an unsatisfied partner demands manual or oral stimulation
    based on their intimate dynamic, erotic openness, active drive state, and Hidden Fire contrast.
    When (session_id, turn_number, partner_id) context is supplied, hashes deterministically
    via MD5 instead of consuming global random state.
    """
    from mechanics.intimacy.constants import OPENNESS_HIDDEN_FIRE_DEMAND_BONUS
    from mechanics.intimacy.logic import (
        compute_with_you_comfort,
        normalize_dynamic_id,
        normalize_openness_tier,
        resolve_openness_contrast,
    )

    appr = partner_contact.get("appearance", {}) if isinstance(partner_contact, dict) else {}
    dyn = str(appr.get("intimate_dynamic") or appr.get("dynamic") or "").lower()
    openness = str(appr.get("erotic_openness") or appr.get("openness") or "").lower()
    op_tier = normalize_openness_tier(openness or "moderate")

    # Determine base chance via canonical ID first, falling back to legacy substring aliases
    dyn_id = normalize_dynamic_id(dyn, default="")
    base_rate = DEMAND_BASE_RATES.get(dyn_id) if dyn_id else None
    if base_rate is None:
        base_rate = 0.30
        for k, rate in LEGACY_DEMAND_BASE_RATES.items():
            if k in dyn:
                base_rate = rate
                break

    # Determine openness modifier
    mod = OPENNESS_MODIFIERS.get(op_tier, 0.0)
    if mod == 0.0 and openness:
        for k, m in OPENNESS_MODIFIERS.items():
            if k in openness:
                mod = m
                break

    # Hidden Fire demand boost once private and comfortable
    hf_bonus = 0.0
    if isinstance(partner_contact, dict) and not has_bystanders:
        rel_score = int(partner_contact.get("relationship_score", partner_contact.get("score", 0)) or 0)
        rel_track = str(partner_contact.get("relationship_track") or partner_contact.get("track") or "platonic")
        shared_cnt = int(
            (partner_contact.get("shared_intimacy_stats") or {}).get("shared_encounters")
            or len(partner_contact.get("gameplay_intimate_events") or [])
            or 0
        )
        is_host = str(partner_contact.get("disposition") or "").strip().lower() == "hostile"
        comf = compute_with_you_comfort(
            op_tier,
            relationship_score=rel_score,
            relationship_track=rel_track,
            shared_intimate_count=shared_cnt,
            is_hostile=is_host,
        )
        cont = resolve_openness_contrast(
            op_tier,
            appr.get("intimate_demeanor") or "",
            dyn,
            intercourse_experience=str(appr.get("intercourse_experience") or ""),
            shared_intimate_count=shared_cnt,
            comfort_stage=comf["stage"],
        )
        if cont["archetype"] == "hidden_fire" and cont["mechanical_active"]:
            hf_bonus = OPENNESS_HIDDEN_FIRE_DEMAND_BONUS

    drive_name = _resolve_drive_state_name(drive_state, partner_contact)
    drive_bonus = 0.22 if drive_name == "lustful" else (0.05 if drive_name == "wants_romance" else 0.0)

    final_chance = max(0.05, min(0.95, base_rate + mod + hf_bonus + drive_bonus))
    if session_id is not None or turn_number is not None or partner_id is not None:
        eff_pid = str(
            partner_id
            or (
                (partner_contact.get("npc_id") or partner_contact.get("name"))
                if isinstance(partner_contact, dict)
                else ""
            )
            or "partner"
        ).strip().lower()
        seed_str = f"partner_demand:{session_id}:{turn_number}:{eff_pid}"
        digest = hashlib.md5(seed_str.encode("utf-8")).hexdigest()
        roll_val = (int(digest[:8], 16) % 10000) / 10000.0
        return roll_val < final_chance
    import random
    return random.random() < final_chance


_SATISFACTION_DYNAMIC_BASE: Dict[str, float] = {
    "voracious": 0.70,
    "commanding": 0.55,
    "provocateur": 0.50,
    "reciprocal": 0.35,
    "devoted": 0.30,
    "surrendering": 0.25,
    "unhurried": 0.15,
}

_SATISFACTION_OPENNESS_MOD: Dict[str, float] = {
    "shameless": 0.20,
    "bold": 0.10,
    "moderate": 0.0,
    "prude": -0.18,
}

_SATISFACTION_DEMEANOR_MOD: Dict[str, float] = {
    "ardent": 0.12,
    "sultry": 0.08,
    "candid": 0.06,
    "witty": 0.02,
    "composed": -0.05,
    "tender": -0.06,
    "bashful": -0.10,
}


def _actor_or_contact_is_exhausted(
    partner_contact: Optional[Dict[str, Any]] = None,
    actor_data: Optional[Dict[str, Any]] = None,
) -> bool:
    """Return True if partner contact or excitement actor carries an Exhausted status effect."""
    for src in (partner_contact, actor_data):
        if not isinstance(src, dict):
            continue
        raw_effs = src.get("status_effects")
        if isinstance(raw_effs, list):
            for eff in raw_effs:
                eff_txt = eff.get("name", "") if isinstance(eff, dict) else str(eff or "")
                if "exhausted" in eff_txt.lower():
                    return True
        elif isinstance(raw_effs, str) and "exhausted" in raw_effs.lower():
            return True
    return False


def compute_post_climax_reset_meter(
    partner_contact: Optional[Dict[str, Any]],
    actor_data: Optional[Dict[str, Any]] = None,
) -> int:
    """Compute axis- and status-scaled hypersensitive Round 2 reset meter clamped to [20, 35]."""
    from mechanics.intimacy.logic import (
        normalize_demeanor_id,
        normalize_dynamic_id,
        normalize_openness_tier,
    )

    c_dict = partner_contact if isinstance(partner_contact, dict) else {}
    appr = c_dict.get("appearance") if isinstance(c_dict.get("appearance"), dict) else {}
    dyn_id = normalize_dynamic_id(
        appr.get("intimate_dynamic") or appr.get("dynamic") or c_dict.get("intimate_dynamic") or "",
        default="",
    )
    op_tier = normalize_openness_tier(
        appr.get("erotic_openness") or appr.get("openness") or c_dict.get("erotic_openness") or "moderate"
    )
    dem_id = normalize_demeanor_id(
        appr.get("intimate_demeanor") or appr.get("demeanor") or c_dict.get("intimate_demeanor") or "",
        default="",
    )

    meter = 30
    if dyn_id == "voracious" or dem_id == "ardent" or op_tier == "shameless":
        meter += 5
    if dyn_id == "unhurried" or dem_id == "bashful":
        meter -= 5
    if _actor_or_contact_is_exhausted(c_dict, actor_data):
        meter -= 5 if meter < 30 else 10
    return max(20, min(35, int(meter)))


def evaluate_partner_satisfaction(
    partner_contact: Optional[Dict[str, Any]],
    *,
    climaxes_count: int,
    is_male_partner: bool = False,
    has_bystanders: bool = False,
    session_id: Optional[Any] = None,
    turn_number: Optional[int] = None,
    partner_id: Optional[str] = None,
    drive_state: Optional[Any] = None,
    is_exhausted: bool = False,
    endurance: Optional[int] = None,
    forced_zero_climax_unsatisfied: bool = False,
) -> Dict[str, Any]:
    """Deterministically evaluate post-climax Satisfied vs Not Satisfied using all 3 intimate axes, diminishing returns, and Exhausted."""
    from mechanics.intimacy.logic import (
        compute_with_you_comfort,
        normalize_demeanor_id,
        normalize_dynamic_id,
        normalize_openness_tier,
        resolve_openness_contrast,
    )

    c_dict = partner_contact if isinstance(partner_contact, dict) else {}
    cnt = max(0, int(climaxes_count or 0))
    eff_exhausted = bool(is_exhausted or _actor_or_contact_is_exhausted(c_dict))
    if forced_zero_climax_unsatisfied or cnt <= 0:
        return {
            "satisfaction_state": "not_satisfied",
            "wants_more_chance": 1.0,
            "wants_more": True,
            "triggered_discoveries": [],
        }
    if is_male_partner:
        return {
            "satisfaction_state": "satisfied",
            "wants_more_chance": 0.0,
            "wants_more": False,
            "triggered_discoveries": [],
        }
    if cnt >= 4 or (eff_exhausted and cnt >= 3):
        return {
            "satisfaction_state": "satisfied",
            "wants_more_chance": 0.0,
            "wants_more": False,
            "triggered_discoveries": [],
        }

    appr = c_dict.get("appearance") if isinstance(c_dict.get("appearance"), dict) else {}
    raw_dyn = str(appr.get("intimate_dynamic") or appr.get("dynamic") or c_dict.get("intimate_dynamic") or "").strip()
    raw_op = str(appr.get("erotic_openness") or appr.get("openness") or c_dict.get("erotic_openness") or "").strip()
    raw_dem = str(appr.get("intimate_demeanor") or appr.get("demeanor") or c_dict.get("intimate_demeanor") or "").strip()

    dyn_id = normalize_dynamic_id(raw_dyn, default="reciprocal")
    op_tier = normalize_openness_tier(raw_op or "moderate")
    dem_id = normalize_demeanor_id(raw_dem, default="")

    base_chance = _SATISFACTION_DYNAMIC_BASE.get(dyn_id, 0.35)
    op_mod = _SATISFACTION_OPENNESS_MOD.get(op_tier, 0.0)
    dem_mod = _SATISFACTION_DEMEANOR_MOD.get(dem_id, 0.0)

    hf_bonus = 0.0
    if not has_bystanders and c_dict:
        rel_score = int(c_dict.get("relationship_score", c_dict.get("score", 0)) or 0)
        rel_track = str(c_dict.get("relationship_track") or c_dict.get("track") or "platonic")
        shared_cnt = int(
            (c_dict.get("shared_intimacy_stats") or {}).get("shared_encounters")
            or len(c_dict.get("gameplay_intimate_events") or [])
            or 0
        )
        is_host = str(c_dict.get("disposition") or "").strip().lower() == "hostile"
        comf = compute_with_you_comfort(
            op_tier,
            relationship_score=rel_score,
            relationship_track=rel_track,
            shared_intimate_count=shared_cnt,
            is_hostile=is_host,
        )
        cont = resolve_openness_contrast(
            op_tier,
            raw_dem,
            raw_dyn,
            intercourse_experience=str(appr.get("intercourse_experience") or ""),
            shared_intimate_count=shared_cnt,
            comfort_stage=comf["stage"],
        )
        if cont.get("archetype") == "hidden_fire" and cont.get("mechanical_active"):
            hf_bonus = 0.20

    drive_name = _resolve_drive_state_name(drive_state, c_dict)
    drive_mod = 0.12 if drive_name == "lustful" else (0.03 if drive_name == "wants_romance" else 0.0)
    eff_end = int(endurance if endurance is not None else get_actor_endurance(c_dict, is_player=False))
    end_mod = max(-0.08, min(0.10, (eff_end - 5) * 0.02))
    diminishing = 0.25 * max(0, cnt - 1)
    exhausted_pen = 0.25 if eff_exhausted else 0.0

    chance = max(
        0.05,
        min(0.95, base_chance + op_mod + hf_bonus + dem_mod + drive_mod + end_mod - diminishing - exhausted_pen),
    )

    eff_pid = str(partner_id or c_dict.get("npc_id") or c_dict.get("name") or "partner").strip().lower()
    seed_str = f"partner_satisfaction:{session_id}:{turn_number}:{eff_pid}:c{cnt}"
    digest = hashlib.md5(seed_str.encode("utf-8")).hexdigest()
    roll_val = (int(digest[:8], 16) % 10000) / 10000.0
    wants_more = roll_val < chance

    discoveries: List[Dict[str, str]] = []
    if wants_more and c_dict:
        npc_nm = str(c_dict.get("name") or partner_id or "").strip()
        if npc_nm:
            ip = c_dict.get("intimate_profile") if isinstance(c_dict.get("intimate_profile"), dict) else {}
            disc_flags = ip.get("disclosure_flags") if isinstance(ip.get("disclosure_flags"), dict) else {}
            if raw_dyn and not appr.get("intimate_dynamic_revealed") and not disc_flags.get("intimate_dynamic_revealed"):
                discoveries.append({
                    "npc_name": npc_nm,
                    "fact_category": "intimate_dynamic",
                    "fact_key": f"intimate_dynamic:{dyn_id}",
                    "fact_value": dyn_id,
                })
            if raw_op and not appr.get("openness_revealed") and not disc_flags.get("openness_revealed"):
                discoveries.append({
                    "npc_name": npc_nm,
                    "fact_category": "openness",
                    "fact_key": f"openness:{op_tier}",
                    "fact_value": op_tier,
                })

    return {
        "satisfaction_state": "not_satisfied" if wants_more else "satisfied",
        "wants_more_chance": round(chance, 4),
        "wants_more": wants_more,
        "triggered_discoveries": discoveries,
    }


_SLOW_DOWN_STAGE_LADDER: Dict[str, str] = {
    "S6": "S0",
    "S5": "S3",
    "S4": "S2",
    "S3": "S1",
    "S2": "S1",
    "S1": "S0",
    "S0": "S0",
}

_WARMUP_BASE_DELTAS: Dict[str, int] = {
    "S1": 5,
    "S2": 7,
    "S3": 9,
    "S4": 7,
}


def default_intimacy_flow() -> Dict[str, Any]:
    """Return a clean default `physical_state['intimacy_flow']` payload at S0 Social."""
    return {
        "stage": "S0",
        "stage_key": STAGE_KEY_MAP["S0"],
        "romantic_heat": 0,
        "round_number": 1,
        "last_spotlight_npc": "",
        "last_s0_bid_turn": 0,
        "active_bid": None,
        "partner_stages": {},
        "refused_dislikes": {},
    }


def resolve_partner_stage_transition(
    current_stage: str,
    target_stage: str,
    *,
    act_type: str = "",
    is_explicit_switch: bool = False,
) -> str:
    """Resolve reversible per-partner stage transition (S3 <-> S4 <-> S5, plus asymmetric S6) with flicker guard."""
    cur = normalize_stage_code(current_stage, default="S0")
    tgt = normalize_stage_code(target_stage, default=cur)
    act_l = str(act_type or "").strip().lower()
    if tgt == "S6":
        return "S6"
    if tgt == "S0":
        return "S0"
    if (
        not is_explicit_switch
        and cur in ("S4", "S5")
        and act_l in ("", "none", "foreplay_nongenital")
        and tgt in ("S1", "S2", "S3")
    ):
        return cur
    return tgt


def _sync_aggregate_partner_stages(
    flow: Dict[str, Any],
    exc_actors: Dict[str, Any],
    partner_names: List[str],
    *,
    fallback_stage: Optional[str] = None,
) -> str:
    """Mirror per-partner stages onto `excitement['actors']` and return the aggregate flow stage."""
    raw_p_stages = flow.get("partner_stages")
    had_existing = isinstance(raw_p_stages, dict) and bool(raw_p_stages)
    p_stages: Dict[str, Any] = {}
    if isinstance(raw_p_stages, dict):
        for pk, pv in raw_p_stages.items():
            pk_l = str(pk or "").strip().lower()
            if pk_l:
                p_stages[pk_l] = pv
    flow["partner_stages"] = p_stages
    active_non_s6: List[str] = []
    any_s6 = False
    for nm in partner_names:
        if not nm:
            continue
        nm_l = str(nm).strip().lower()
        if nm_l in p_stages and str(p_stages[nm_l] or "").strip():
            st = normalize_stage_code(p_stages[nm_l], default="S0")
        else:
            actor_st = ""
            for ak, av in exc_actors.items():
                if isinstance(av, dict) and str(ak).strip().lower() == nm_l:
                    cand = normalize_stage_code(av.get("stage") or "", default="")
                    if cand and cand != "S0":
                        actor_st = cand
                    break
            if actor_st:
                st = actor_st
            elif fallback_stage is not None:
                st = normalize_stage_code(fallback_stage, default="S0")
            elif not had_existing:
                st = normalize_stage_code(flow.get("stage") or "S0", default="S0")
            else:
                st = "S1"
        p_stages[nm_l] = st
        for ak, av in exc_actors.items():
            if isinstance(av, dict) and str(ak).strip().lower() == nm_l:
                av["stage"] = st
                av["stage_key"] = STAGE_KEY_MAP.get(st, "social")
                break
        if st == "S6":
            any_s6 = True
        elif st != "S0":
            active_non_s6.append(st)
    if active_non_s6:
        agg = max(active_non_s6, key=lambda s: STAGE_ORDER.get(s, 0))
    elif any_s6:
        agg = "S6"
    else:
        agg = normalize_stage_code(flow.get("stage") or "S0", default="S0")
    flow["stage"] = agg
    flow["stage_key"] = STAGE_KEY_MAP.get(agg, "social")
    return agg


def compute_stage_warmup_delta(
    stage: str,
    current_meter: int,
    *,
    sensitive_spot_matched: bool = False,
    desire_matched: bool = False,
    is_genital: bool = False,
) -> int:
    """Genital-only excitement rule: non-genital warm-up adds 0 meter (earns partner Aroused stacks instead)."""
    stage_code = normalize_stage_code(stage, default="S0")
    cur = max(0, min(100, int(current_meter or 0)))
    if not is_genital or stage_code not in ("S4", "S5"):
        return 0
    raw_uncapped = 14 + (4 if sensitive_spot_matched else 0) + (2 if desire_matched else 0)
    return max(0, min(100 - cur, raw_uncapped))


def apply_s3_garment_loosening(cloth: Dict[str, Any]) -> None:
    """Loosen outerwear and top layers for S3 Early Intimacy while keeping lower garments intact."""
    if not isinstance(cloth, dict):
        return
    for slot, target_s in (("outerwear", "Removed"), ("top", "Disheveled")):
        raw_slot = cloth.get(slot)
        if isinstance(raw_slot, dict):
            cur_s = str(raw_slot.get("state") or "").strip().lower()
            if cur_s and cur_s not in ("none", "removed", "stripped", "disheveled", "displaced"):
                raw_slot["state"] = target_s.lower()
        elif isinstance(raw_slot, str) and raw_slot.strip():
            cur_s = raw_slot.strip().lower()
            if not any(k in cur_s for k in ("none", "n/a", "off", "removed", "stripped", "displaced", "disheveled")):
                cloth[slot] = target_s


def is_in_dialogue_movement(
    actions: Optional[List[Any]],
    has_active_dialogue: bool,
) -> bool:
    """Return True when actions represent movement while staying in active dialogue without redressing/ending dialogue."""
    if not has_active_dialogue or not actions:
        return False
    is_move = False
    for a in actions:
        if not isinstance(a, dict):
            continue
        r_int = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), dict) else {}
        s_int = str(r_int.get("sub_intent") or a.get("sub_intent") or "").strip().lower()
        m_int = str(r_int.get("intent") or a.get("intent") or "").strip().lower()
        if (
            a.get("ends_dialogue")
            or r_int.get("ends_dialogue")
            or s_int in ("redress", "aftercare")
            or m_int in ("redress", "dialogue_exit")
        ):
            return False
        act_text = f"{a.get('label', '')} {a.get('action', '')} {a.get('text', '')}".lower()
        if any(
            w in act_text
            for w in (
                "redress", "get dressed", "put on clothes", "don clothes",
                "withdraw", "pull away", "step back", "step away",
                "break contact", "break away", "leave the bed", "leave the room",
                "part ways", "goodbye", "farewell", "walk away", "turn away",
            )
        ):
            return False
        if m_int in ("movement", "travel"):
            is_move = True
    return is_move


def reconcile_flow_on_redress_or_move(
    phys_state: Dict[str, Any],
    *,
    preserve_warm_stage: bool,
) -> None:
    """Preserve S1/S2 (stepping S3-S6 -> S2) on in-dialogue movement, or reset intimacy_flow to S0 otherwise."""
    if not isinstance(phys_state, dict):
        return
    flow_raw = phys_state.get("intimacy_flow")
    if isinstance(flow_raw, dict):
        cur_st = normalize_stage_code(flow_raw.get("stage"), default="S0")
        if preserve_warm_stage:
            target_st = "S2" if cur_st in ("S3", "S4", "S5", "S6") else (cur_st if cur_st in ("S1", "S2") else "S0")
        else:
            target_st = "S0"
        next_flow = transition_intimacy_stage(flow_raw, target_st)
        if target_st == "S0":
            next_flow["romantic_heat"] = 0
            next_flow["active_bid"] = None
            next_flow["partner_stages"] = {}
            next_flow["refused_dislikes"] = {}
        phys_state["intimacy_flow"] = next_flow
        exc = phys_state.get("excitement")
        if isinstance(exc, dict):
            exc["active"] = False
            exc["bar_visible"] = target_st in ("S1", "S2")
            exc["stage"] = target_st
            exc["stage_key"] = next_flow["stage_key"]
    elif isinstance(phys_state.get("excitement"), dict):
        phys_state["excitement"]["active"] = False


_S3_ESCALATION_CUES: Tuple[str, ...] = (
    "unbutton",
    "undress",
    "undressing",
    "strip off",
    "unclasp bra",
    "remove bra",
    "under her bra",
    "under his shirt",
    "under her shirt",
    "straddle",
    "straddling",
    "fondle breast",
    "fondle breasts",
    "cup breast",
    "cup breasts",
    "nipple",
    "nipples",
    "panties",
    "heavy petting",
    "inner thigh",
    "inner thighs",
)

_S2_ESCALATION_CUES: Tuple[str, ...] = (
    "kiss",
    "kissing",
    "embrace",
    "embracing",
    "kiss her neck",
    "kiss his neck",
    "kiss her lips",
    "kiss his lips",
    "collarbone",
    "pull flush",
)


def is_partner_romantically_receptive(
    partner_contact: Optional[Dict[str, Any]],
    *,
    action_dict: Optional[Dict[str, Any]] = None,
) -> bool:
    """Return True when a partner is receptive to verbal flirting entering S1 Soft Romance."""
    if isinstance(action_dict, dict) and (
        action_dict.get("accept_active_bid") or action_dict.get("_accept_active_bid")
    ):
        return True
    if not isinstance(partner_contact, dict):
        return False
    track = str(
        partner_contact.get("relationship_track")
        or partner_contact.get("track")
        or (partner_contact.get("relations") or {}).get("track")
        or ""
    ).strip().lower()
    if track == "romantic":
        return True
    try:
        score = int(
            partner_contact.get("relationship_score")
            if partner_contact.get("relationship_score") is not None
            else (partner_contact.get("score") or partner_contact.get("affinity_score") or 0)
        )
    except (TypeError, ValueError):
        score = 0
    if score >= 25:
        return True
    drive_name = _resolve_drive_state_name(None, partner_contact)
    return drive_name in ("wants_romance", "lustful")


def infer_stage_from_action(
    act_type: str,
    action_str: str,
    sub_intent: str = "",
    *,
    current_stage: str = "S0",
    refractory_soft_gated: bool = False,
    action_intent: str = "",
    action_category: str = "",
    partner_receptive: bool = True,
) -> str:
    """Map a classified act/sub_intent to its target S1-S5 stage for custom-action promotion."""
    cur_code = normalize_stage_code(current_stage, default="S0")
    sub_low = str(sub_intent or "").strip().lower()
    act_low = str(action_str or "").strip().lower()
    intent_low = str(action_intent or "").strip().lower()
    cat_low = str(action_category or "").strip().lower()
    if sub_low in (
        "slow_down",
        "aftercare",
        "redress",
        "none",
        "talk",
        "small_talk",
        "ask_partner_desire",
        "player_yielded",
        "confide",
        "deduce_clues",
        "explore",
        "use_item",
        "eavesdrop",
        "hide",
        "lockpick",
        "pickpocket",
        "gamble",
        "discretion_request",
        "hush_bribe",
        "threaten_silence",
        "deny",
        "present_proof",
        "destroy_proof",
        "use_leverage",
        "warn_target",
    ):
        return cur_code
    if act_type in ("penetrative", "anal_give", "anal_receive") and not refractory_soft_gated:
        return "S5"
    if act_type in (
        "oral_give", "oral_receive", "oral_mutual",
        "manual_give", "manual_receive",
        "self_pleasure_player", "self_pleasure_partner", "self_pleasure_mutual",
    ) or refractory_soft_gated:
        return "S4"
    if act_type == "foreplay_nongenital" or sub_low in ("foreplay", "kiss", "flirt", "flirt_chemistry", "romantic_warm"):
        has_s3_physical = matches_boundary(act_low, _S3_ESCALATION_CUES)
        has_s2_physical = (sub_low == "kiss") or matches_boundary(act_low, _S2_ESCALATION_CUES)
        is_verbal_only = (
            (intent_low == "dialogue_init" or cat_low in ("flirt_chemistry", "lewd_explicit"))
            and not has_s3_physical
            and not has_s2_physical
        )
        if is_verbal_only:
            if cur_code == "S0" and not partner_receptive:
                return "S0"
            return "S1" if cur_code == "S0" else cur_code
        if has_s3_physical:
            return "S3"
        if has_s2_physical:
            return "S2"
        if cur_code == "S0" and not partner_receptive and intent_low not in ("affection_touch", "intimate_act", "romantic_confession"):
            return "S0"
        return "S1"
    return cur_code


def transition_intimacy_stage(
    flow: Optional[Dict[str, Any]],
    target_stage: str,
    *,
    reason: str = "",
) -> Dict[str, Any]:
    """Advance, set, or gently step down (`slow_down`: S5->S3, S4->S2, S3->S1, S2->S1, S1->S0) an intimacy_flow dict."""
    out = default_intimacy_flow()
    if isinstance(flow, dict):
        for k, v in flow.items():
            out[k] = copy.deepcopy(v) if isinstance(v, (dict, list)) else v
    cur_stage = normalize_stage_code(out.get("stage"), default="S0")
    target_low = str(target_stage or "").strip().lower()
    reason_low = str(reason or "").strip().lower()

    if target_low == "slow_down" or reason_low == "slow_down":
        next_stage = _SLOW_DOWN_STAGE_LADDER.get(cur_stage, "S0")
        out["active_bid"] = None
        if isinstance(out.get("partner_stages"), dict):
            out["partner_stages"] = {
                pk: _SLOW_DOWN_STAGE_LADDER.get(normalize_stage_code(pv, default=cur_stage), "S0")
                for pk, pv in out["partner_stages"].items()
            }
    elif target_low == "round_two" or reason_low == "round_two":
        next_stage = "S3" if target_low in ("round_two", "") else normalize_stage_code(target_stage, default="S3")
        out["round_number"] = max(1, int(out.get("round_number") or 1)) + 1
        out["active_bid"] = None
        if isinstance(out.get("partner_stages"), dict):
            out["partner_stages"] = {pk: next_stage for pk in out["partner_stages"]}
    else:
        cand_stage = normalize_stage_code(target_stage, default=cur_stage)
        if reason_low in ("custom_action", "promote", "auto_promote", "escalate"):
            next_stage = (
                cand_stage
                if STAGE_ORDER.get(cand_stage, 0) > STAGE_ORDER.get(cur_stage, 0)
                else cur_stage
            )
        else:
            next_stage = cand_stage
        if next_stage in ("S0", "S6"):
            out["active_bid"] = None
            if isinstance(out.get("partner_stages"), dict):
                out["partner_stages"] = {pk: next_stage for pk in out["partner_stages"]}

    out["stage"] = next_stage
    out["stage_key"] = STAGE_KEY_MAP.get(next_stage, "social")
    return out


def calculate_refractory_duration(player_endurance: int) -> int:
    """Calculates in-game minutes required for male physical refractory recovery."""
    safe_end = max(1, min(10, player_endurance))
    # END 10 -> 20 mins; END 5 -> 40 mins; END 2 -> 52 mins
    return max(20, 60 - (safe_end * 4))


def _extract_initial_aroused_turns(char_dict: Any) -> int:
    """Reads initial aroused duration from character status_effects list."""
    init_aroused = 0
    raw_st = char_dict.get("status_effects") if isinstance(char_dict, dict) else None
    if isinstance(raw_st, list):
        for s_item in raw_st:
            if isinstance(s_item, str) and "aroused" in s_item.lower():
                m_ar = re.search(r"\[(\d+)\s*turns?\]", s_item, re.IGNORECASE)
                init_aroused = int(m_ar.group(1)) if m_ar else 3
                break
    return init_aroused


def _find_or_create_excitement_actor(
    actors: Dict[str, Any],
    name: str,
    char_dict: Any,
    is_player: bool,
) -> Tuple[str, Dict[str, Any]]:
    """Matches an existing excitement actor entry by exact/first/substring name or creates one."""
    clean_name = str(name).strip().strip("*_`\"' ")
    matched_k = None
    # 1. Exact or stripped match
    for k in actors:
        if str(k).strip().strip("*_`\"' ").lower() == clean_name.lower():
            matched_k = k
            break
    # 2. First name match
    if not matched_k:
        n_first = (clean_name.lower().split() or [""])[0]
        if len(n_first) >= 3:
            for k in actors:
                k_first = (str(k).strip().strip("*_`\"' ").lower().split() or [""])[0]
                if k_first == n_first:
                    matched_k = k
                    break
    # 3. Substring match
    if not matched_k:
        for k in actors:
            k_clean = str(k).strip().strip("*_`\"' ").lower()
            if (len(clean_name) >= 3 and clean_name.lower() in k_clean) or (
                len(k_clean) >= 3 and k_clean in clean_name.lower()
            ):
                matched_k = k
                break

    if matched_k:
        if matched_k != clean_name:
            actors[clean_name] = actors.pop(matched_k)
            matched_k = clean_name
        act_entry = actors[matched_k]
        if "endurance" not in act_entry:
            act_entry["endurance"] = get_actor_endurance(char_dict, is_player=is_player)
        if "climaxes_count" not in act_entry:
            act_entry["climaxes_count"] = 0
        if "just_climaxed" not in act_entry:
            act_entry["just_climaxed"] = False
        if "satisfaction_state" not in act_entry:
            act_entry["satisfaction_state"] = ""
        if "max" not in act_entry:
            act_entry["max"] = 100
        if "status" not in act_entry:
            act_entry["status"] = "Warming Up"
        if "idle_turns" not in act_entry:
            act_entry["idle_turns"] = 0
        if "aroused_turns" not in act_entry:
            act_entry["aroused_turns"] = 0 if is_player else _extract_initial_aroused_turns(char_dict)
        if "aroused_sources" not in act_entry:
            act_entry["aroused_sources"] = []
        if "aroused_stacks" not in act_entry:
            act_entry["aroused_stacks"] = len(act_entry["aroused_sources"])
        if "put_off_turns" not in act_entry:
            act_entry["put_off_turns"] = 0
        if is_player:
            clear_actor_aroused_sources(act_entry)
        return matched_k, act_entry

    actors[clean_name] = {
        "meter": 0,
        "max": 100,
        "delta": 0,
        "endurance": get_actor_endurance(char_dict, is_player=is_player),
        "climaxes_count": 0,
        "just_climaxed": False,
        "satisfaction_state": "",
        "status": "Warming Up",
        "idle_turns": 0,
        "aroused_turns": 0 if is_player else _extract_initial_aroused_turns(char_dict),
        "aroused_sources": [],
        "aroused_stacks": 0,
        "put_off_turns": 0,
    }
    return clean_name, actors[clean_name]


def _resolve_excitement_actors(
    actors: Dict[str, Any],
    player_name: str,
    player_char: Dict[str, Any],
    partner_contact: Optional[Dict[str, Any]],
    partner_contacts: Optional[List[Dict[str, Any]]],
    session: Optional[Dict[str, Any]],
    *,
    solo_mode: bool = False,
) -> Tuple[str, Dict[str, Any], List[Tuple[str, Dict[str, Any], Dict[str, Any]]]]:
    """Assembles active partner contacts, resolves actor meter dicts, and prunes absent actors."""
    p_key, p_data = _find_or_create_excitement_actor(actors, player_name, player_char, is_player=True)
    if solo_mode:
        for stale_k in list(actors.keys()):
            if stale_k != p_key:
                actors.pop(stale_k, None)
        return p_key, p_data, []

    contacts_list: List[Dict[str, Any]] = []
    if partner_contacts:
        contacts_list = [c for c in partner_contacts if isinstance(c, dict) and c.get("name")]
    if not contacts_list and partner_contact and isinstance(partner_contact, dict):
        contacts_list = [partner_contact]

    if session and isinstance(session, dict):
        from mechanics.world.venues.mobility import get_session_dialogue_partners
        sess_dps = get_session_dialogue_partners(session)
        known_names = {str(c.get("name", "")).strip().lower() for c in contacts_list}
        for dp in sess_dps:
            if dp and str(dp).strip().lower() not in known_names:
                contacts_list.append({"name": str(dp).strip()})
                known_names.add(str(dp).strip().lower())

    if not contacts_list:
        contacts_list = [{"name": "Partner"}]

    partner_actor_tuples: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
    for pc in contacts_list:
        p_raw = str(pc.get("name") or "Partner").strip()
        n_k, n_d = _find_or_create_excitement_actor(actors, p_raw, pc, is_player=False)
        partner_actor_tuples.append((n_k, n_d, pc))

    # Prune only truly absent actors (preserving all active partners in this encounter)
    valid_keys = {p_key} | {t[0] for t in partner_actor_tuples}
    for stale_k in list(actors.keys()):
        if stale_k not in valid_keys:
            actors.pop(stale_k, None)

    return p_key, p_data, partner_actor_tuples


def _flatten_pref_text(val: Any) -> str:
    """Normalizes string or list/tuple preference fields to a lowercase comma-joined string."""
    if isinstance(val, (list, tuple)):
        return ", ".join(str(x) for x in val).lower()
    return str(val).lower()


def _is_male_contact(contact: Any) -> bool:
    """Returns True when an NPC contact dict identifies strictly as male."""
    raw_gender = (
        contact.get("gender") or (contact.get("appearance") or {}).get("gender") or "Female"
        if isinstance(contact, dict)
        else "Female"
    )
    gender = str(raw_gender).lower()
    return "male" in gender and "female" not in gender


def _classify_turn_partners(
    partner_actor_tuples: List[Tuple[str, Dict[str, Any], Dict[str, Any]]],
    action_str: str,
    narrative_str: str,
    curr_ic: str,
    curr_ic_low: str,
    prev_last_act_str: str,
    player_name: str,
    sub_intent: Optional[str],
    target_npc: Optional[str],
) -> Tuple[Dict[str, bool], bool, Dict[str, str], Dict[str, Dict[str, Any]], str]:
    """Computes target scoping and per-partner intimate act classifications."""
    act_low = (action_str or "").lower()
    nar_low = (narrative_str or "").lower()
    turn_low = f"{act_low} {nar_low}"

    raw_named_in_act = {
        t[0]: is_name_in_turn(t[0], act_low)
        for t in partner_actor_tuples
    }
    active_named_in_act = {
        t[0]: is_actively_targeted_in_action(t[0], act_low)
        for t in partner_actor_tuples
    }
    named_in_act = active_named_in_act if any(active_named_in_act.values()) else raw_named_in_act
    any_named_in_act = any(named_in_act.values())

    scoped_acts: Dict[str, str] = {}
    act_has_genital_or_cont: Dict[str, bool] = {}
    for n_k, _, pc in partner_actor_tuples:
        is_targeted = named_in_act[n_k] if any_named_in_act else True
        other_names = [t[0] for t in partner_actor_tuples if t[0] != n_k]
        s_act = (
            scope_text_to_partner(action_str, n_k, other_names)
            if (action_str and is_targeted and other_names)
            else (action_str if is_targeted else "")
        )
        scoped_acts[n_k] = s_act
        if s_act:
            s_norm = _normalize_partner_pronouns(s_act.lower(), n_k, pc)
            s_clean = f"{sanitize_scunthorpe_text(s_act.lower())} {sanitize_scunthorpe_text(s_norm)}".strip()
            has_g = matches_boundary(s_clean, ALL_GENITAL_KEYWORDS)
            has_c = any(
                cue in s_clean
                for cue in (
                    "rhythm", "pace", "deeper", "deepen", "angle", "shift position",
                    "transition positions", "build the heat", "build her pleasure",
                    "build his pleasure", "build their pleasure", "over the edge",
                    "to the edge", "into climax", "toward climax", "reach climax",
                    "toward your own release", "into your own release",
                    "coordinating your touch", "coordinate your touch", "rising passion",
                    "aftershocks", "relentless",
                )
            ) or (
                ("oral mutual" in curr_ic_low or "mutual oral" in curr_ic_low or "69" in curr_ic_low or prev_last_act_str == "oral_mutual")
                and "staying close to" in s_clean
            )
            act_has_genital_or_cont[n_k] = bool(has_g or has_c)
        else:
            act_has_genital_or_cont[n_k] = False

    any_act_genital_or_cont = any(act_has_genital_or_cont.values())

    partner_classifications: Dict[str, Dict[str, Any]] = {}
    if sub_intent:
        _ACT_MAP = {
            "intercourse": "penetrative",
            "oral_give": "oral_give",
            "oral_receive": "oral_receive",
            "oral_mutual": "oral_mutual",
            "manual_give": "manual_give",
            "manual_receive": "manual_receive",
            "manual_mutual": "manual_give",
            "anal_give": "anal_give",
            "anal_receive": "anal_receive",
            "anal_mutual": "anal_give",
            "self_pleasure_player": "self_pleasure_player",
            "self_pleasure_partner": "self_pleasure_partner",
            "self_pleasure_mutual": "self_pleasure_mutual",
            "round_two": "foreplay_nongenital",
            "kiss": "foreplay_nongenital",
            "foreplay": "foreplay_nongenital",
            "flirt": "foreplay_nongenital",
            "flirt_chemistry": "foreplay_nongenital",
            "romantic_warm": "foreplay_nongenital",
            "ask_partner_desire": "none",
            "player_yielded": "none",
            "slow_down": "none",
            "aftercare": "none",
            "redress": "none",
            "none": "none",
        }
        mapped_type = _ACT_MAP.get(sub_intent, "none")
        target_tokens = [t.strip().lower() for t in (target_npc or "").split(",") if t.strip()]

        for n_k, _, pc in partner_actor_tuples:
            is_targeted = any(t in n_k.lower() or n_k.lower() in t for t in target_tokens) if target_tokens else True
            if is_targeted:
                appr = pc.get("appearance", {}) if isinstance(pc, dict) else {}
                turn_offs_str = _flatten_pref_text(appr.get("turn_offs") or "")
                turn_off_hit = False
                if turn_offs_str and turn_offs_str not in ("none", "unknown", ""):
                    from mechanics.intimacy.logic import is_turn_off_triggered
                    likes_str = _flatten_pref_text(appr.get("act_likes") or appr.get("desires_and_kinks") or "")
                    act_clean = (action_str or "").lower()
                    if ("anal" in sub_intent and ("anal" in turn_offs_str or "backdoor" in turn_offs_str)) or is_turn_off_triggered(act_clean, turn_offs_str, likes_str):
                        turn_off_hit = True

                spot_matched = False
                matched_spot = None
                if not turn_off_hit and (sub_intent != "none"):
                    from mechanics.intimacy.logic import match_sensitive_spots
                    act_spot_text = (action_str or "").lower()
                    if "anal" in sub_intent:
                        likes_str_s = _flatten_pref_text(appr.get("act_likes") or appr.get("desires_and_kinks") or "")
                        if "anal" in likes_str_s or "backdoor" in likes_str_s:
                            spot_matched = True
                            matched_spot = "Anal Intimacy"
                    if not spot_matched:
                        m_spots = match_sensitive_spots(act_spot_text, appr.get("sensitive_spots"))
                        if m_spots:
                            spot_matched = True
                            matched_spot = m_spots[0]

                p_cl = {
                    "act_type": mapped_type,
                    "player_stimulated": sub_intent in (
                        "intercourse", "oral_receive", "oral_mutual",
                        "manual_receive", "manual_mutual",
                        "anal_receive", "anal_mutual",
                        "self_pleasure_player", "self_pleasure_mutual",
                    ),
                    "partner_stimulated": sub_intent in (
                        "intercourse", "oral_give", "oral_mutual",
                        "manual_give", "manual_mutual",
                        "anal_give", "anal_mutual",
                        "self_pleasure_partner", "self_pleasure_mutual",
                    ),
                    "sensitive_spot_matched": spot_matched,
                    "matched_spot": matched_spot,
                    "turn_off_triggered": turn_off_hit,
                    "disliked_act_ids": [],
                    "behavioral_dislike_ids": [],
                }
            else:
                p_cl = {
                    "act_type": "none",
                    "player_stimulated": False,
                    "partner_stimulated": False,
                    "sensitive_spot_matched": False,
                    "matched_spot": None,
                    "turn_off_triggered": False,
                    "disliked_act_ids": [],
                    "behavioral_dislike_ids": [],
                }
            partner_classifications[n_k] = p_cl
    else:
        for n_k, _, pc in partner_actor_tuples:
            is_targeted = named_in_act[n_k] if any_named_in_act else True
            is_in_nar = is_name_in_turn(n_k, turn_low)
            other_names = [t[0] for t in partner_actor_tuples if t[0] != n_k]
            restrict_to_scoped_act = (
                len(partner_actor_tuples) > 1
                and any_act_genital_or_cont
                and not act_has_genital_or_cont.get(n_k, False)
            )
            scoped_nar = (
                ""
                if restrict_to_scoped_act
                else (
                    scope_text_to_partner(narrative_str, n_k, other_names)
                    if (narrative_str and is_in_nar and is_targeted and other_names)
                    else (narrative_str if (is_in_nar and is_targeted) else "")
                )
            )
            p_cl = classify_intimate_act(
                action_str=scoped_acts[n_k],
                intimate_contact_str="" if restrict_to_scoped_act else (curr_ic if is_targeted else ""),
                player_name=player_name,
                partner_name=n_k,
                partner_contact=pc,
                narrative_str=scoped_nar,
            )
            if any_named_in_act and not is_targeted:
                p_cl["partner_stimulated"] = False
                p_cl["player_stimulated"] = False

            partner_classifications[n_k] = p_cl

    partner_name = partner_actor_tuples[0][0]
    primary_class = partner_classifications[partner_name]

    # Resolve dominant intimate act across participants
    act_type = primary_class["act_type"]
    if act_type in ("none", "foreplay_nongenital"):
        for cl in partner_classifications.values():
            if cl["act_type"] not in ("none", "foreplay_nongenital"):
                act_type = cl["act_type"]
                break

    return named_in_act, any_named_in_act, scoped_acts, partner_classifications, act_type


def _evaluate_partner_turn_modifiers(
    partner_actor_tuples: List[Tuple[str, Dict[str, Any], Dict[str, Any]]],
    partner_classifications: Dict[str, Dict[str, Any]],
    named_in_act: Dict[str, bool],
    any_named_in_act: bool,
    scoped_acts: Dict[str, str],
    player_char: Dict[str, Any],
    action_str: str,
    act_type: str,
    sub_intent: Optional[str],
    refractory_downgraded: bool,
    targeted_parts_turn: set[str],
    relationship_score: Optional[int],
    relationship_track: Optional[str],
    shared_intimate_count: Optional[int],
    is_hostile: Optional[bool],
    eff_has_bystanders: bool,
    eff_partner_count: int,
    *,
    scene_position: str = "",
    choice_pref_ids: Optional[List[str]] = None,
    is_round_two: bool = False,
    is_abrupt_exit: bool = False,
    partner_satisfaction_map: Optional[Dict[str, str]] = None,
    check_tier: str = "success",
) -> Tuple[
    Dict[str, Dict[str, Any]],
    Dict[str, Dict[str, Any]],
    List[Dict[str, Any]],
    List[Dict[str, str]],
    float,
    float,
]:
    """Evaluates per-partner anatomy/preference multipliers and aggregates player multipliers."""
    partner_anatomy_mods: Dict[str, Dict[str, Any]] = {}
    partner_pref_mods: Dict[str, Dict[str, Any]] = {}
    triggered_body_preferences: List[Dict[str, Any]] = []
    triggered_intimate_discoveries: List[Dict[str, str]] = []

    for n_k_a, n_d_a, pc_a in partner_actor_tuples:
        cl_a = partner_classifications[n_k_a]
        is_explicit_untargeted = any_named_in_act and not named_in_act.get(n_k_a, False)
        scoped_act_a = "" if is_explicit_untargeted else (scoped_acts.get(n_k_a) or action_str)
        partner_targeted_parts = (
            set()
            if is_explicit_untargeted
            else (
                detect_targeted_anatomy_parts(scoped_act_a, act_type=act_type, sub_intent=sub_intent or "")
                if scoped_act_a != action_str
                else targeted_parts_turn
            )
        )
        anat_res = evaluate_anatomy_excitement_modifiers(
            player_char=player_char,
            partner_contact=pc_a,
            act_type=act_type,
            action_str=scoped_act_a,
            sub_intent=sub_intent or "",
            partner_classification=cl_a,
            refractory_downgraded=refractory_downgraded,
            targeted_parts=partner_targeted_parts,
        )
        partner_anatomy_mods[n_k_a] = anat_res
        if not is_explicit_untargeted:
            for tp in anat_res.get("triggered_preferences") or []:
                triggered_body_preferences.append(tp)

        if is_explicit_untargeted:
            pref_res = {
                "player_multiplier": 1.0,
                "partner_multiplier": 1.0,
                "matched_desires": [],
                "matched_kinks": [],
                "matched_liked_acts": [],
                "matched_disliked_acts": [],
                "giving_service_reward": False,
                "openness_cue": "",
                "multipartner_cue": "",
                "discoveries": [],
            }
        else:
            pc_dict = pc_a if isinstance(pc_a, dict) else {}
            eff_score_a = int(relationship_score if relationship_score is not None else (pc_dict.get("relationship_score", pc_dict.get("score", 0)) or 0))
            eff_track_a = str(relationship_track if relationship_track is not None else (pc_dict.get("relationship_track") or pc_dict.get("track") or "platonic"))
            eff_shared_a = int(
                shared_intimate_count
                if shared_intimate_count is not None
                else ((pc_dict.get("shared_intimacy_stats") or {}).get("shared_encounters") or len(pc_dict.get("gameplay_intimate_events") or []) or 0)
            )
            eff_hostile_a = bool(is_hostile if is_hostile is not None else (str(pc_dict.get("disposition") or "").strip().lower() == "hostile"))
            _sat_a = str((partner_satisfaction_map or {}).get(n_k_a) or "").strip().lower()
            pref_res = evaluate_preference_excitement_modifiers(
                partner_contact=pc_a,
                act_type=cl_a.get("act_type") or act_type,
                action_str=scoped_act_a,
                sub_intent=sub_intent or "",
                partner_classification=cl_a,
                relationship_score=eff_score_a,
                relationship_track=eff_track_a,
                shared_intimate_count=eff_shared_a,
                is_hostile=eff_hostile_a,
                has_bystanders=eff_has_bystanders,
                partner_count=eff_partner_count,
                partner_current_excitement=int(n_d_a.get("meter", 0) or 0),
                player_char=player_char,
                scene_position=scene_position,
                choice_pref_ids=choice_pref_ids,
                is_round_two=is_round_two,
                is_abrupt_exit=is_abrupt_exit,
                partner_satisfaction=_sat_a,
                check_tier=check_tier,
            )
        partner_pref_mods[n_k_a] = pref_res
        for disc_rec in pref_res.get("discoveries") or []:
            triggered_intimate_discoveries.append(disc_rec)

    p_anat_cands: List[float] = []
    p_pref_cands: List[float] = []
    for n_k_a, _, _ in partner_actor_tuples:
        cl_a = partner_classifications[n_k_a]
        if cl_a.get("player_stimulated"):
            cand_pm = float(partner_anatomy_mods[n_k_a].get("player_multiplier", 1.0))
            if cand_pm != 1.0:
                p_anat_cands.append(cand_pm)
            cand_pref = float(partner_pref_mods[n_k_a].get("player_multiplier", 1.0))
            if cand_pref != 1.0:
                p_pref_cands.append(cand_pref)
    p_anatomy_mult = round(sum(p_anat_cands) / len(p_anat_cands), 4) if p_anat_cands else 1.0
    p_pref_mult = round(sum(p_pref_cands) / len(p_pref_cands), 4) if p_pref_cands else 1.0

    return (
        partner_anatomy_mods,
        partner_pref_mods,
        triggered_body_preferences,
        triggered_intimate_discoveries,
        p_anatomy_mult,
        p_pref_mult,
    )


def _apply_partner_excitement_updates(
    partner_actor_tuples: List[Tuple[str, Dict[str, Any], Dict[str, Any]]],
    partner_classifications: Dict[str, Dict[str, Any]],
    partner_pref_mods: Dict[str, Dict[str, Any]],
    partner_anatomy_mods: Dict[str, Dict[str, Any]],
    partner_climaxes: Dict[str, bool],
    named_in_act: Dict[str, bool],
    any_named_in_act: bool,
    action_str: str,
    action_check_margin: Optional[int],
    action_succeeded: bool,
    act_type: str,
    refractory_downgraded: bool,
    is_sensual_action: bool,
    ev_arousal_mult: float,
    has_flow: bool = False,
    flow_stage: str = "S0",
    is_warmup_beat: bool = False,
    session: Optional[Dict[str, Any]] = None,
    has_bystanders: bool = False,
    partner_satisfaction_map: Optional[Dict[str, str]] = None,
    satisfaction_discoveries: Optional[List[Dict[str, str]]] = None,
    allow_clumsy_transition: bool = False,
    allow_clumsy_delta: bool = False,
    check_tier: str = "success",
    flow_ref: Optional[Dict[str, Any]] = None,
    sub_intent: Optional[str] = None,
    scoped_acts: Optional[Dict[str, str]] = None,
    newly_displaced_actors: Optional[set[str]] = None,
) -> Tuple[List[str], bool, Dict[str, int]]:
    """Updates each partner's excitement delta, meter, distinct-act Aroused stacks, multi-climax reset, 5-tier dislike reaction, satisfaction roll, and status label."""
    newly_climaxed_partners: List[str] = []
    any_turn_off_terminated = False
    refusal_affinity_deltas: Dict[str, int] = {}
    curr_turn = int((session or {}).get("turn_count") or len((session or {}).get("history") or []) or 0)
    sess_id_val = (session or {}).get("id") if isinstance(session, dict) else None
    from mechanics.intimacy.constants import (
        EXPLICIT_FINISHER_THRESHOLD,
        TURN_OFF_EXCITEMENT_DROP,
    )
    from mechanics.intimacy.logic import normalize_dynamic_id

    _EXPLICIT_ACTS_FOR_VOYEUR = frozenset(
        {
            "penetrative",
            "anal_give",
            "anal_receive",
            "oral_give",
            "oral_receive",
            "oral_mutual",
            "manual_give",
            "manual_receive",
            "self_pleasure_player",
            "self_pleasure_partner",
            "self_pleasure_mutual",
        }
    )

    for n_k, n_d, pc in partner_actor_tuples:
        cl = partner_classifications[n_k]
        pref_mod_n = partner_pref_mods.get(n_k, {})
        p_already_climaxed = bool(partner_climaxes.get(n_k, False))
        is_targeted_p = named_in_act.get(n_k, False) if any_named_in_act else True
        is_female_npc = not _is_male_contact(pc)
        male_npc_spent = (not is_female_npc) and p_already_climaxed
        was_reset_this_turn = False
        _dis_ids_n = list(pref_mod_n.get("matched_dislike_ids") or cl.get("disliked_act_ids") or [])
        _beh_ids_n = list(pref_mod_n.get("matched_behavioral_dislike_ids") or cl.get("behavioral_dislike_ids") or [])
        _has_any_dislike_n = bool(_dis_ids_n or _beh_ids_n or cl.get("turn_off_triggered"))
        _has_beh_dislike_n = bool(_beh_ids_n or cl.get("turn_off_triggered"))
        _is_pyrrhic_n = (check_tier == "partial_success")
        _is_crit_fail_n = (check_tier == "crit_fail")
        _is_fail_n = (check_tier == "fail")

        # Female multi-climax reset on continuing intimate turns (never on refused dislike fails)
        is_continuing_intimate_turn = bool(
            (cl.get("partner_stimulated") or act_type not in ("none", "") or allow_clumsy_transition)
            and not (_has_any_dislike_n and (_is_fail_n or _is_crit_fail_n))
        )
        if (
            is_female_npc
            and is_continuing_intimate_turn
            and (p_already_climaxed or int(n_d.get("climaxes_count", 0) or 0) > 0)
            and (int(n_d.get("meter", 0) or 0) >= 100 or bool(n_d.get("just_climaxed")))
        ):
            n_d["meter"] = compute_post_climax_reset_meter(pc, n_d)
            n_d["just_climaxed"] = False
            n_d["idle_turns"] = 0
            was_reset_this_turn = True
        else:
            n_d["just_climaxed"] = False

        n_delta = 0
        _n_app = pc.get("appearance") if isinstance(pc, dict) and isinstance(pc.get("appearance"), dict) else {}
        _n_dyn = normalize_dynamic_id(_n_app.get("intimate_dynamic") or _n_app.get("dynamic") or "", default="")
        _harsher_refusal = _n_dyn in ("commanding", "provocateur") or str(_n_app.get("intimate_demeanor") or "").strip().lower() == "composed"
        _is_genital_turn_n = act_type in _EXPLICIT_ACTS_FOR_VOYEUR
        _is_watching_explicit_n = (
            not male_npc_spent
            and not cl.get("partner_stimulated")
            and _is_genital_turn_n
            and (
                act_type == "self_pleasure_player"
                or (len(partner_actor_tuples) > 1 and not is_targeted_p)
            )
        )
        _partner_giving_service_n = (
            not male_npc_spent
            and is_targeted_p
            and (action_succeeded or _is_pyrrhic_n)
            and act_type in ("oral_receive", "manual_receive")
        )
        _newly_displaced_n = bool(
            newly_displaced_actors
            and (n_k.strip().lower() in newly_displaced_actors or any(n_k.strip().lower() in x for x in newly_displaced_actors))
        )
        _scoped_act_n = (scoped_acts or {}).get(n_k) if (scoped_acts and is_targeted_p) else (action_str if is_targeted_p else "")
        _dislike_refused_n = bool(_has_any_dislike_n and (_is_fail_n or _is_crit_fail_n))

        if _dislike_refused_n:
            cur_m = int(n_d.get("meter", 0) or 0)
            drop_amt = 25 if _is_crit_fail_n else (TURN_OFF_EXCITEMENT_DROP if _has_beh_dislike_n else 12)
            n_delta = -min(cur_m, drop_amt)
            n_d["turn_off_strikes"] = int(n_d.get("turn_off_strikes", 0) or 0) + 1
            n_d["idle_turns"] = n_d.get("idle_turns", 0) + 1
            drop_partner_aroused_stacks(n_d, 2 if _is_crit_fail_n else 1)
            n_d["put_off_turns"] = 2
            ref_cnt = 1
            if isinstance(flow_ref, dict):
                ref_map = flow_ref.setdefault("refused_dislikes", {})
                if isinstance(ref_map, dict):
                    p_ref = ref_map.setdefault(n_k.strip().lower(), {})
                    keys_to_bump = _dis_ids_n or _beh_ids_n or ["turn_off"]
                    for rk in keys_to_bump:
                        p_ref[rk] = int(p_ref.get(rk, 0) or 0) + 1
                        ref_cnt = max(ref_cnt, p_ref[rk])
            if _is_crit_fail_n:
                base_aff = -4 if _harsher_refusal else -3
                refusal_affinity_deltas[n_k] = max(-6, base_aff - min(2, ref_cnt - 1))
            else:
                refusal_affinity_deltas[n_k] = -min(3, ref_cnt)
        else:
            if int(n_d.get("put_off_turns", 0) or 0) > 0:
                n_d["put_off_turns"] = max(0, int(n_d.get("put_off_turns", 0) or 0) - 1)
            if not male_npc_spent:
                _det_sources = extract_partner_arousal_sources(
                    action_str=_scoped_act_n or "",
                    act_type=act_type,
                    sub_intent=sub_intent or "",
                    is_targeted=is_targeted_p,
                    is_genital_turn=_is_genital_turn_n,
                    newly_displaced=_newly_displaced_n,
                    sensitive_spot_matched=bool(cl.get("sensitive_spot_matched")),
                    matched_kink_or_desire=bool(
                        pref_mod_n.get("matched_desires")
                        or pref_mod_n.get("matched_kinks")
                        or pref_mod_n.get("curious_fulfilled")
                    ),
                    partner_giving_service=_partner_giving_service_n,
                    is_watching_explicit=_is_watching_explicit_n,
                )
                tick_and_apply_partner_aroused_sources(
                    n_d,
                    _det_sources,
                    allow_earn=bool(action_succeeded or _is_pyrrhic_n),
                )

            if _has_any_dislike_n and _is_pyrrhic_n:
                cur_m = int(n_d.get("meter", 0) or 0)
                n_delta = -min(cur_m, 5) if _has_beh_dislike_n else 0
                refusal_affinity_deltas[n_k] = -1
            elif _is_crit_fail_n and not _has_any_dislike_n:
                cur_m = int(n_d.get("meter", 0) or 0)
                n_delta = -min(cur_m, 15)
                refusal_affinity_deltas[n_k] = -1
            elif not action_succeeded and not (allow_clumsy_delta and cl.get("partner_stimulated")):
                n_delta = 0
            elif cl["partner_stimulated"] and not male_npc_spent:
                n_d["idle_turns"] = 0
                n_anat_mult = float(partner_anatomy_mods.get(n_k, {}).get("partner_multiplier", 1.0))
                n_pref_mult = float(pref_mod_n.get("partner_multiplier", 1.0))
                if is_female_npc and int(n_d.get("climaxes_count", 0) or 0) >= 1:
                    n_pref_mult *= 1.10
                raw_n_delta = calculate_tug_of_war_excitement_delta(
                    is_player=False,
                    endurance=n_d.get("endurance", 5),
                    act_type=act_type,
                    aroused_stacks=get_partner_aroused_stack_count(n_d),
                    sensitive_spot_bonus=bool(cl.get("sensitive_spot_matched")),
                    event_arousal_multiplier=ev_arousal_mult,
                    anatomy_multiplier=n_anat_mult,
                    preference_multiplier=n_pref_mult,
                    refractory_downgraded=refractory_downgraded,
                )
                n_delta = (
                    max(5, int(round(raw_n_delta * 0.5)))
                    if (_is_pyrrhic_n or (not action_succeeded and allow_clumsy_delta))
                    else raw_n_delta
                )
            elif is_sensual_action and (is_targeted_p or not any_named_in_act):
                n_d["idle_turns"] = 0
                n_delta = 0
            elif _is_watching_explicit_n or _partner_giving_service_n:
                # Non-genital watching / giving service maintains arousal stacks without adding genital meter
                n_d["idle_turns"] = 0
                n_delta = 0
            else:
                if male_npc_spent:
                    n_delta = 0
                elif n_d.get("meter", 0) > 0:
                    n_d["idle_turns"] = n_d.get("idle_turns", 0) + 1
                    if n_d["idle_turns"] <= INTIMATE_DECAY_GRACE_TURNS:
                        n_delta = 0
                    else:
                        n_has_aroused = get_partner_aroused_stack_count(n_d) > 0 or _actor_has_aroused(pc, n_d)
                        n_decay = AROUSED_DECAY_PER_TURN if n_has_aroused else BASE_DECAY_PER_TURN
                        n_delta = -min(n_d.get("meter", 0), n_decay)
                else:
                    n_delta = 0

        # Multi-climax reset to 35% hypersensitive baseline if already peaked earlier (female anatomy)
        # Male anatomy stays spent at 100%
        if male_npc_spent:
            n_delta = 0
            n_d["delta"] = 0
            n_d["meter"] = 100
            n_d["status"] = "💥 Climaxed (Spent)"
            clear_actor_aroused_sources(n_d)
        else:
            if p_already_climaxed and n_d["meter"] >= 100 and cl["partner_stimulated"]:
                if is_female_npc:
                    n_d["meter"] = 35

            n_d["delta"] = n_delta
            n_d["meter"] = max(0, min(100, n_d["meter"] + n_delta))

            # Partner climax check: strictly gauge-driven (>= 100% or >= 85% on explicit finisher phrase)
            act_low = str(action_str or "").lower()
            explicit_partner_finisher = any(
                p in act_low for p in (
                    "over the edge", "to climax", "into climax", "reach climax", "reaches climax",
                    "toward her climax", "toward his climax", "toward their climax",
                    "until she climaxes", "until he climaxes", "until they climax",
                    "make her cum", "make him cum", "finish together", "climax together"
                )
            )
            partner_newly_climaxed = False
            if act_type != "foreplay_nongenital" and not male_npc_spent:
                if cl["partner_stimulated"] and (n_d["meter"] >= 100 or (n_d["meter"] >= EXPLICIT_FINISHER_THRESHOLD and explicit_partner_finisher)):
                    partner_newly_climaxed = True
                elif n_delta > 0 and n_d["meter"] >= 100 and (not p_already_climaxed or is_female_npc):
                    partner_newly_climaxed = True

            if partner_newly_climaxed:
                partner_climaxes[n_k] = True
                n_d["meter"] = 100
                n_d["climaxes_count"] = int(n_d.get("climaxes_count", 0) or 0) + 1
                n_d["just_climaxed"] = True
                n_d["status"] = "💥 Climax Reached!"
                if is_female_npc:
                    retain_top_partner_aroused_stacks(n_d, keep=2)
                else:
                    clear_actor_aroused_sources(n_d)
                sat_res = evaluate_partner_satisfaction(
                    pc,
                    climaxes_count=n_d["climaxes_count"],
                    is_male_partner=not is_female_npc,
                    has_bystanders=has_bystanders,
                    session_id=sess_id_val,
                    turn_number=curr_turn,
                    partner_id=str(pc.get("npc_id") or n_k),
                    drive_state=(pc.get("drive_state") if isinstance(pc, dict) else None),
                    is_exhausted=_actor_or_contact_is_exhausted(pc, n_d),
                    endurance=n_d.get("endurance"),
                )
                n_d["satisfaction_state"] = sat_res["satisfaction_state"]
                if isinstance(partner_satisfaction_map, dict):
                    partner_satisfaction_map[n_k] = sat_res["satisfaction_state"]
                if satisfaction_discoveries is not None and sat_res.get("triggered_discoveries"):
                    satisfaction_discoveries.extend(sat_res["triggered_discoveries"])
                newly_climaxed_partners.append(n_k)
            elif _dislike_refused_n:
                n_d["status"] = "Turned Off / Recoiling ⚠️"
            elif was_reset_this_turn and (not action_succeeded or n_delta == 0):
                n_d["status"] = "💥 Climaxed (Hypersensitive)"
            elif p_already_climaxed and not cl["partner_stimulated"] and n_d.get("idle_turns", 0) == 0 and not male_npc_spent:
                n_d["status"] = "Trembling from Aftershocks 🔥"
            elif n_delta < 0:
                rate_lbl = 5 if abs(n_delta) == 5 or (n_delta < 0 and (get_partner_aroused_stack_count(n_d) > 0 or _actor_has_aroused(pc, n_d))) else 10
                n_d["status"] = f"Cooling Down ⏳ (-{rate_lbl}%)" if n_d["meter"] > 0 else "Cooled Down"
            elif n_d.get("idle_turns", 0) == 1 and n_d["meter"] > 0 and not cl["partner_stimulated"] and not is_sensual_action:
                n_d["status"] = "Lingering Heat 🔥"
            elif n_d.get("idle_turns", 0) == 2 and n_d["meter"] > 0 and not cl["partner_stimulated"] and not is_sensual_action:
                n_d["status"] = "Catching Breath 💨"
            elif _is_watching_explicit_n and n_d.get("idle_turns", 0) == 0 and not male_npc_spent:
                n_d["status"] = "Watching with Arousal"
            elif n_d["meter"] >= 75:
                n_d["status"] = "On the Brink 🔥"
            elif n_d["meter"] >= 50:
                n_d["status"] = "Deepening Pleasure"
            elif n_d["meter"] >= 25:
                n_d["status"] = "Rising Pleasure"
            elif n_d["meter"] > 0:
                n_d["status"] = "Stirring"
            elif n_d.get("idle_turns", 0) >= 3:
                n_d["status"] = "Cooled Down"
            else:
                n_d["status"] = "Warming Up"

    return newly_climaxed_partners, any_turn_off_terminated, refusal_affinity_deltas


def _resolve_climaxes_and_refractory(
    curr_excitement: Dict[str, Any],
    climax_st: Dict[str, Any],
    partner_climaxes: Dict[str, bool],
    partner_actor_tuples: List[Tuple[str, Dict[str, Any], Dict[str, Any]]],
    newly_climaxed_partners: List[str],
    primary_contact: Dict[str, Any],
    partner_name: str,
    player_char: Dict[str, Any],
    p_data: Dict[str, Any],
    p_delta: int,
    session: Optional[Dict[str, Any]],
    action_str: str,
    act_type: str,
    is_female_player: bool,
    male_spent: bool,
    player_stimulated: bool,
    is_sensual_action: bool,
    eff_has_bystanders: bool,
) -> Tuple[bool, bool, bool]:
    """Resolves player climax transitions, partner demand rolls, and refractory timers."""
    act_low = str(action_str or "").lower()
    explicit_player_finisher = any(
        p in act_low for p in (
            "finish inside", "pull out and finish", "spills inside", "release inside",
            "toward your own release", "into your own release", "finish together",
            "climax together", "reach your climax", "reach my climax"
        )
    )

    curr_turn = int((session or {}).get("turn_count") or len((session or {}).get("history") or []) or 0)
    sess_id_val = (session or {}).get("id") if isinstance(session, dict) else None
    player_newly_climaxed = False

    # Check Player Climax
    from mechanics.intimacy.constants import EXPLICIT_FINISHER_THRESHOLD
    if male_spent:
        p_data["status"] = "💥 Climaxed (Spent)"
        p_data["just_climaxed"] = False
    elif (p_data["meter"] >= 100 or (p_data["meter"] >= EXPLICIT_FINISHER_THRESHOLD and explicit_player_finisher)) and player_stimulated and act_type != "foreplay_nongenital":
        player_newly_climaxed = True
        climax_st["player_climaxed"] = True
        p_data["climaxes_count"] = int(p_data.get("climaxes_count", 0) or 0) + 1
        p_data["just_climaxed"] = True

        sat_map = curr_excitement.setdefault("partner_satisfaction", {})
        zero_climax_partners = [
            t[0] for t in partner_actor_tuples
            if not partner_climaxes.get(t[0], False) and int(t[1].get("climaxes_count", 0) or 0) <= 0
        ]
        for z_nm in zero_climax_partners:
            for t in partner_actor_tuples:
                if t[0] == z_nm:
                    t[1]["satisfaction_state"] = "not_satisfied"
                    sat_map[z_nm] = "not_satisfied"
                    break

        if is_female_player:
            # Female multi-climax: drops to warm hypersensitive baseline
            p_data["meter"] = 35
            p_data["status"] = "💥 Climaxed (Hypersensitive)"
            unsat_female_pc = [
                t[0] for t in partner_actor_tuples
                if t[0] in zero_climax_partners or str(t[1].get("satisfaction_state") or sat_map.get(t[0]) or "") == "not_satisfied"
            ]
            if unsat_female_pc:
                curr_excitement["partner_demanded"] = True
                curr_excitement["unsatisfied_partner"] = unsat_female_pc[0]
                curr_excitement["unsatisfied_partners"] = unsat_female_pc
        else:
            # Male refractory stop
            p_data["meter"] = 100
            p_data["status"] = "💥 Climaxed (Spent)"
            unsatisfied = [
                t[0] for t in partner_actor_tuples
                if not partner_climaxes.get(t[0], False) and t[1]["meter"] < 100
            ]
            still_hungry = [
                t[0] for t in partner_actor_tuples
                if str(t[1].get("satisfaction_state") or sat_map.get(t[0]) or "") == "not_satisfied"
            ]
            if unsatisfied:
                curr_excitement["premature_finish"] = True
                unsatisfied_tuples = [t for t in partner_actor_tuples if t[0] in unsatisfied]
                if unsatisfied_tuples:
                    curr_excitement["partner_demanded"] = any(
                        roll_partner_demand(
                            t[2],
                            has_bystanders=eff_has_bystanders,
                            session_id=sess_id_val,
                            turn_number=curr_turn,
                            partner_id=str(t[2].get("npc_id") or t[0]),
                            drive_state=(t[2].get("drive_state") if isinstance(t[2], dict) else None),
                        )
                        for t in unsatisfied_tuples
                    )
                else:
                    curr_excitement["partner_demanded"] = roll_partner_demand(
                        primary_contact,
                        has_bystanders=eff_has_bystanders,
                        session_id=sess_id_val,
                        turn_number=curr_turn,
                        partner_id=str((primary_contact.get("npc_id") if isinstance(primary_contact, dict) else "") or partner_name),
                        drive_state=(primary_contact.get("drive_state") if isinstance(primary_contact, dict) else None),
                    )
                all_unsat = list(dict.fromkeys(unsatisfied + still_hungry))
                curr_excitement["unsatisfied_partner"] = all_unsat[0]
                curr_excitement["unsatisfied_partners"] = all_unsat
            elif still_hungry:
                curr_excitement["premature_finish"] = False
                curr_excitement["partner_demanded"] = True
                curr_excitement["unsatisfied_partner"] = still_hungry[0]
                curr_excitement["unsatisfied_partners"] = still_hungry
            else:
                curr_excitement["premature_finish"] = False
                curr_excitement["partner_demanded"] = False
                curr_excitement["unsatisfied_partner"] = ""
                curr_excitement["unsatisfied_partners"] = []

            cooldown_dur = calculate_refractory_duration(p_data.get("endurance", 10))
            curr_day = (session or {}).get("current_day", 1)
            curr_min = (session or {}).get("current_minute", 480)
            target_abs = (curr_day * 1440) + curr_min + cooldown_dur
            curr_excitement["refractory_until_minute"] = target_abs
            curr_excitement["refractory_until_turn"] = curr_turn + 3
            curr_excitement["cooldown_notified"] = False
            curr_excitement["player_in_refractory"] = True
    elif p_delta < 0:
        p_data["just_climaxed"] = False
        p_rate_lbl = 5 if abs(p_delta) == 5 else 10
        p_data["status"] = f"Cooling Down ⏳ (-{p_rate_lbl}%)" if p_data["meter"] > 0 else "Cooled Down"
    elif p_data.get("idle_turns", 0) == 1 and p_data["meter"] > 0 and not player_stimulated and not is_sensual_action:
        p_data["just_climaxed"] = False
        p_data["status"] = "Lingering Heat 🔥"
    elif p_data.get("idle_turns", 0) == 2 and p_data["meter"] > 0 and not player_stimulated and not is_sensual_action:
        p_data["just_climaxed"] = False
        p_data["status"] = "Catching Breath 💨"
    elif p_data["meter"] >= 75:
        p_data["just_climaxed"] = False
        p_data["status"] = "On the Brink 🔥"
    elif p_data["meter"] >= 50:
        p_data["just_climaxed"] = False
        p_data["status"] = "Deepening Pleasure"
    elif p_data["meter"] >= 25:
        p_data["just_climaxed"] = False
        p_data["status"] = "Rising Pleasure"
    elif p_data["meter"] > 0:
        p_data["just_climaxed"] = False
        p_data["status"] = "Stirring"
    elif p_data.get("idle_turns", 0) >= 3:
        p_data["just_climaxed"] = False
        p_data["status"] = "Cooled Down"
    else:
        p_data["just_climaxed"] = False
        p_data["status"] = "Warming Up"

    any_male_partner_climaxed = any(
        t[0] in newly_climaxed_partners and _is_male_contact(t[2])
        for t in partner_actor_tuples
    )
    all_partners_climaxed = bool(
        partner_actor_tuples and all(partner_climaxes.get(t[0], False) for t in partner_actor_tuples)
    )
    both_climaxed_now = bool(climax_st.get("player_climaxed") and all_partners_climaxed)
    refr_partners_map = curr_excitement.setdefault("refractory_partners", {})
    if both_climaxed_now:
        curr_excitement["player_in_refractory"] = True
        for t in partner_actor_tuples:
            if partner_climaxes.get(t[0], False):
                refr_partners_map[t[0]] = True
    elif any_male_partner_climaxed:
        curr_excitement.setdefault("player_in_refractory", False)
        for t in partner_actor_tuples:
            if t[0] in newly_climaxed_partners and _is_male_contact(t[2]):
                refr_partners_map[t[0]] = True
    if (both_climaxed_now or any_male_partner_climaxed) and not curr_excitement.get("refractory_until_minute"):
        p_end = (primary_contact.get("stats") or {}).get("endurance") or primary_contact.get("endurance") or 10 if isinstance(primary_contact, dict) else 10
        cooldown_dur = calculate_refractory_duration(p_end)
        curr_day = (session or {}).get("current_day", 1)
        curr_min = (session or {}).get("current_minute", 480)
        target_abs = (curr_day * 1440) + curr_min + cooldown_dur
        curr_excitement["refractory_until_minute"] = target_abs
        curr_excitement["cooldown_notified"] = False

    mutual_group_climax = (
        player_newly_climaxed
        and len(partner_actor_tuples) >= 2
        and (len(newly_climaxed_partners) >= 2 or (len(newly_climaxed_partners) >= 1 and all(partner_climaxes.values())))
    )
    curr_excitement["mutual_group_climax"] = mutual_group_climax

    return player_newly_climaxed, all_partners_climaxed, mutual_group_climax


def compute_excitement_step(
    physical_state: Dict[str, Any],
    action_str: str,
    player_char: Dict[str, Any],
    partner_contact: Optional[Dict[str, Any]] = None,
    session: Optional[Dict[str, Any]] = None,
    narrative_str: str = "",
    partner_contacts: Optional[List[Dict[str, Any]]] = None,
    sub_intent: Optional[str] = None,
    target_npc: Optional[str] = None,
    action_check_margin: Optional[int] = None,
    has_bystanders: Optional[bool] = None,
    partner_count: Optional[int] = None,
    relationship_score: Optional[int] = None,
    relationship_track: Optional[str] = None,
    shared_intimate_count: Optional[int] = None,
    is_hostile: Optional[bool] = None,
    action_succeeded: bool = True,
    allow_clumsy_transition: bool = False,
    scene_position: str = "",
    choice_pref_ids: Optional[List[str]] = None,
    is_round_two: bool = False,
    is_abrupt_exit: bool = False,
    check_tier: str = "",
    solo_mode: bool = False,
) -> Dict[str, Any]:
    """
    Executes a turn step on the intimate excitement meters.
    Updates and mutates physical_state["excitement"] dynamically.
    Supports solo private-room play and single/multiple simultaneous partners with per-partner stages.
    """
    player_name = str(player_char.get("name", "Player"))
    player_gender = str(player_char.get("gender", "Male")).lower()
    is_female_player = "female" in player_gender or "woman" in player_gender

    raw_tier_in = str(check_tier or ("success" if action_succeeded else "fail")).strip().lower()
    if raw_tier_in == "critical_success":
        eff_check_tier = "crit_success"
    elif raw_tier_in == "critical_failure":
        eff_check_tier = "crit_fail"
    elif raw_tier_in == "mixed_success":
        eff_check_tier = "partial_success"
    elif raw_tier_in == "failure":
        eff_check_tier = "fail"
    elif raw_tier_in in ("crit_success", "success", "partial_success", "fail", "crit_fail"):
        eff_check_tier = raw_tier_in
    else:
        eff_check_tier = "success" if action_succeeded else "fail"
    eff_succeeded = eff_check_tier in ("crit_success", "success")

    curr_excitement = physical_state.setdefault("excitement", {})
    actors = curr_excitement.setdefault("actors", {})
    if not actors and isinstance(physical_state.get("actors"), dict):
        for k, v in physical_state["actors"].items():
            if isinstance(v, dict) and "meter" in v:
                actors[k] = dict(v)

    player_name, p_data, partner_actor_tuples = _resolve_excitement_actors(
        actors, player_name, player_char, partner_contact, partner_contacts, session, solo_mode=solo_mode
    )
    curr_excitement["solo_mode"] = bool(solo_mode)
    curr_ic = str(physical_state.get("intimate_contact", ""))
    curr_ic_low = curr_ic.lower()
    prev_last_act_str = str(curr_excitement.get("last_act") or "").strip().lower()

    if solo_mode or not partner_actor_tuples:
        primary_n_data: Dict[str, Any] = {"meter": 0, "delta": 0, "status": "Warming Up", "status_key": "warming_up"}
        primary_contact: Dict[str, Any] = {}
        partner_name = ""
        curr_excitement["current_partner"] = ""
        curr_excitement["current_partners"] = []
        named_in_act: Dict[str, bool] = {}
        any_named_in_act = False
        scoped_acts: Dict[str, str] = {}
        partner_classifications: Dict[str, Dict[str, Any]] = {}
        if str(sub_intent or "").strip().lower() == "self_pleasure_player":
            act_type = "self_pleasure_player"
        else:
            _solo_cls = classify_intimate_act(
                action_str=action_str,
                intimate_contact_str="",
                player_name=player_name,
                partner_name="",
                narrative_str=narrative_str,
            )
            act_type = str(_solo_cls.get("act_type") or "none") if isinstance(_solo_cls, dict) else "none"
    else:
        _, primary_n_data, primary_contact = partner_actor_tuples[0]
        partner_name = partner_actor_tuples[0][0]
        curr_excitement["current_partner"] = partner_name
        curr_excitement["current_partners"] = [t[0] for t in partner_actor_tuples]
        named_in_act, any_named_in_act, scoped_acts, partner_classifications, act_type = _classify_turn_partners(
            partner_actor_tuples,
            action_str,
            narrative_str,
            curr_ic,
            curr_ic_low,
            prev_last_act_str,
            player_name,
            sub_intent,
            target_npc,
        )

    # Climax state tracking
    climax_st = physical_state.setdefault("climax_state", {"partner_climaxed": False, "player_climaxed": False})
    partner_climaxes = climax_st.setdefault("partner_climaxes", {})
    if "partner_climaxed" in climax_st and not partner_climaxes:
        partner_climaxes[partner_name] = bool(climax_st["partner_climaxed"])
    for t in partner_actor_tuples:
        partner_climaxes.setdefault(t[0], False)

    in_refr, _ = is_in_refractory_cooldown(session or {}, physical_state)
    refr_partners_existing = curr_excitement.get("refractory_partners") if isinstance(curr_excitement.get("refractory_partners"), dict) else {}

    flow_raw = physical_state.get("intimacy_flow")
    has_flow = isinstance(flow_raw, dict)
    flow_stage = normalize_stage_code(flow_raw.get("stage"), default="S0") if has_flow else "S0"
    in_staged_flow = bool(has_flow and flow_stage in ("S1", "S2", "S3", "S4", "S5", "S6"))

    if curr_excitement.get("active") is False and not curr_excitement.get("premature_finish", False) and not in_staged_flow:
        keep_pl_climaxed = bool(in_refr and curr_excitement.get("player_in_refractory") and not is_female_player)
        climax_st["player_climaxed"] = keep_pl_climaxed
        for k in partner_climaxes:
            partner_climaxes[k] = bool(in_refr and refr_partners_existing.get(k, False))
        climax_st["partner_climaxed"] = any(partner_climaxes.values())
        p_data["meter"] = 100 if keep_pl_climaxed else 0
        p_data["delta"] = 0
        p_data["idle_turns"] = 0
        p_data["status"] = "💥 Climaxed (Spent)" if keep_pl_climaxed else "Warming Up"
        for t in partner_actor_tuples:
            t[1]["meter"] = 0
            t[1]["delta"] = 0
            t[1]["idle_turns"] = 0
            t[1]["turn_off_strikes"] = 0
            t[1]["just_climaxed"] = False
            t[1]["satisfaction_state"] = ""
            t[1]["status"] = "Warming Up"
            t[1]["put_off_turns"] = 0
            clear_actor_aroused_sources(t[1])
        curr_excitement["partner_satisfaction"] = {}
        curr_excitement["turn_off_terminated"] = False

    act_low = (action_str or "").lower()
    _check_scoped = (
        False
        if flow_stage in ("S0", "S1")
        else any(matches_boundary(s.lower(), SENSUAL_MAINTENANCE_KEYWORDS) for s in scoped_acts.values() if s)
    )
    is_sensual_action = bool(
        (matches_boundary(act_low, SENSUAL_MAINTENANCE_KEYWORDS) or _check_scoped)
        and not any(neg in act_low for neg in ("without touching", "without kissing", "step away", "look away", "silently without", "awkward"))
    )

    player_already_climaxed = bool(climax_st.get("player_climaxed"))
    if curr_excitement.get("player_in_refractory") is not None:
        player_in_refr = bool(in_refr and curr_excitement.get("player_in_refractory"))
    else:
        player_in_refr = bool(in_refr and (player_already_climaxed or "ongoing for player" not in curr_ic_low))
    male_spent = (not is_female_player) and (player_already_climaxed or player_in_refr)
    refractory_downgraded = bool(
        male_spent and (
            sub_intent in ("intercourse", "anal_give")
            or act_type in ("penetrative", "anal_give")
        )
    )
    effective_sub_intent = "foreplay" if refractory_downgraded else (sub_intent or "")
    if refractory_downgraded:
        act_type = "foreplay_nongenital"

    is_clumsy_act_switch = bool(
        (allow_clumsy_transition or eff_check_tier == "partial_success")
        and act_type not in ("", "none", "foreplay_nongenital")
    )
    if not eff_succeeded and eff_check_tier != "partial_success" and not is_clumsy_act_switch:
        for _cl_sup in partner_classifications.values():
            _cl_sup["player_stimulated"] = False
            _cl_sup["partner_stimulated"] = False

    sub_low_step = str(sub_intent or "").strip().lower()
    is_genital_act = act_type not in ("none", "foreplay_nongenital")
    any_dislike_refused_pre = (
        eff_check_tier in ("fail", "crit_fail")
        and any(
            cl.get("turn_off_triggered") or cl.get("disliked_act_ids") or cl.get("behavioral_dislike_ids")
            for cl in partner_classifications.values()
        )
    )
    can_advance_stage = bool(
        (eff_succeeded or eff_check_tier == "partial_success" or allow_clumsy_transition)
        and not any_dislike_refused_pre
    )
    if has_flow and can_advance_stage and not refractory_downgraded and sub_low_step not in ("slow_down", "aftercare", "redress"):
        _tgt_stage_step = (
            "S5"
            if act_type in ("penetrative", "anal_give", "anal_receive")
            else ("S4" if is_genital_act else "")
        )
        if _tgt_stage_step:
            if solo_mode or not partner_actor_tuples:
                flow_raw = transition_intimacy_stage(flow_raw, _tgt_stage_step)
                physical_state["intimacy_flow"] = flow_raw
                flow_stage = flow_raw["stage"]
            else:
                raw_p_stages_step = flow_raw.get("partner_stages")
                had_existing_step = isinstance(raw_p_stages_step, dict) and bool(raw_p_stages_step)
                p_stages_step: Dict[str, Any] = {}
                if isinstance(raw_p_stages_step, dict):
                    for _psk, _psv in raw_p_stages_step.items():
                        _psk_l = str(_psk or "").strip().lower()
                        if _psk_l:
                            p_stages_step[_psk_l] = _psv
                flow_raw["partner_stages"] = p_stages_step
                prev_flow_stage_step = flow_stage
                _fallback_step_st = "S1" if had_existing_step else prev_flow_stage_step
                _struct_tgt_toks = [t.strip().lower() for t in str(target_npc or "").split(",") if t.strip()]
                _struct_tgt_match: Dict[str, bool] = {}
                if _struct_tgt_toks and not any(t in ("all", "both", "everyone") for t in _struct_tgt_toks):
                    _all_pn_low_st = [t[0].strip().lower() for t in partner_actor_tuples if t[0]]
                    _matched_st_lows: set[str] = set()
                    for _st_tok in _struct_tgt_toks:
                        if _st_tok in _all_pn_low_st:
                            _matched_st_lows.add(_st_tok)
                        elif len(_st_tok) >= 3:
                            _fm_st = [pn for pn in _all_pn_low_st if (pn.split() or [""])[0] == _st_tok]
                            if len(_fm_st) == 1:
                                _matched_st_lows.add(_fm_st[0])
                    if _matched_st_lows:
                        for _pn_m, _, _ in partner_actor_tuples:
                            _struct_tgt_match[_pn_m] = _pn_m.strip().lower() in _matched_st_lows
                _has_struct_tgt = bool(_struct_tgt_match)
                for _pn_st, _, _ in partner_actor_tuples:
                    _pn_st_l = _pn_st.strip().lower()
                    if _has_struct_tgt:
                        _is_tgt_st = _struct_tgt_match.get(_pn_st, False)
                    else:
                        _is_tgt_st = named_in_act.get(_pn_st, False) if any_named_in_act else True
                    if _pn_st_l in p_stages_step and str(p_stages_step[_pn_st_l] or "").strip():
                        _cur_p_st = normalize_stage_code(p_stages_step[_pn_st_l], default="S0")
                    else:
                        _actor_step_st = ""
                        for _ak_s, _av_s in actors.items():
                            if isinstance(_av_s, dict) and str(_ak_s).strip().lower() == _pn_st_l:
                                _cand_s = normalize_stage_code(_av_s.get("stage") or "", default="")
                                if _cand_s and _cand_s != "S0":
                                    _actor_step_st = _cand_s
                                break
                        _cur_p_st = _actor_step_st or _fallback_step_st
                    if _is_tgt_st:
                        _explicit_sw = bool(is_genital_act or sub_low_step in ("foreplay", "kiss"))
                        p_stages_step[_pn_st_l] = resolve_partner_stage_transition(
                            _cur_p_st, _tgt_stage_step, act_type=act_type, is_explicit_switch=_explicit_sw
                        )
                    elif _cur_p_st == "S5" and _tgt_stage_step in ("S4", "S5") and _cur_p_st != "S6":
                        p_stages_step[_pn_st_l] = "S3"
                    else:
                        p_stages_step[_pn_st_l] = _cur_p_st
                flow_stage = _sync_aggregate_partner_stages(
                    flow_raw,
                    actors,
                    [t[0] for t in partner_actor_tuples],
                    fallback_stage=_fallback_step_st,
                )
                physical_state["intimacy_flow"] = flow_raw

    is_warmup_beat = bool(
        has_flow
        and flow_stage in ("S1", "S2", "S3", "S4")
        and eff_succeeded
        and not is_genital_act
        and sub_low_step not in ("aftercare", "redress", "slow_down", "none", "talk", "small_talk", "ask_partner_desire", "player_yielded")
        and (
            act_type == "foreplay_nongenital"
            or is_sensual_action
            or sub_low_step in ("flirt", "flirt_chemistry", "kiss", "foreplay", "romantic_warm", "bid_accepted")
        )
    )

    player_stimulated = (
        bool(
            (eff_succeeded or eff_check_tier == "partial_success" or is_clumsy_act_switch)
            and act_type != "none"
            and not any_dislike_refused_pre
        )
        if (solo_mode or act_type == "self_pleasure_player")
        else any(cl["player_stimulated"] for cl in partner_classifications.values())
    )
    _ev_arousal_mult = 1.0
    if isinstance(session, dict) and session.get("id"):
        try:
            from mechanics.world.events.modifiers import compute_arousal_event_multiplier
            _snap_ev = session.get("_world_events_snapshot") or db.get_world_events_snapshot(int(session["id"]))
            _ev_arousal_mult = compute_arousal_event_multiplier(_snap_ev, location_node_id=str(session.get("current_node_id") or ""))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _ev_arousal_mult = 1.0
        try:
            from content.scenario_data import is_nsfw_scenario
            from mechanics.characters.rosters.roster_tags import is_child_record
            from mechanics.system.calendar_context import resolve_session_festival_context

            _scen_ar = str(session.get("scenario") or "fantasy")
            _child_blocked_ar = bool(session.get("_has_child_romance_block"))
            if not _child_blocked_ar:
                for _t_ar in partner_actor_tuples:
                    _c_ar = _t_ar[2] if len(_t_ar) > 2 else None
                    if isinstance(_c_ar, dict) and is_child_record(_c_ar, scen_key=_scen_ar):
                        _child_blocked_ar = True
                        break
            if not _child_blocked_ar:
                for _npc_ar in (session.get("npcs_present") or session.get("current_npcs") or ()):
                    if isinstance(_npc_ar, dict) and is_child_record(_npc_ar, scen_key=_scen_ar):
                        _child_blocked_ar = True
                        break
            if is_nsfw_scenario(_scen_ar) and not _child_blocked_ar:
                _fest_ar_ctx = resolve_session_festival_context(
                    int(session["id"]),
                    session,
                    strip_nsfw=False,
                    include_birthdays=False,
                )
                if not _fest_ar_ctx["is_temporal_stasis"]:
                    _fest_mult = float((_fest_ar_ctx["festival_bundle"] or {}).get("arousal_multiplier", 1.0) or 1.0)
                    _ev_arousal_mult = float(_ev_arousal_mult) * _fest_mult
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
        _ev_arousal_mult = max(0.5, min(2.0, float(_ev_arousal_mult)))
    any_partner_stimulated_now = any(cl.get("partner_stimulated") for cl in partner_classifications.values())
    targeted_parts_turn = detect_targeted_anatomy_parts(action_str, act_type=act_type, sub_intent=sub_intent or "")
    eff_partner_count = int(partner_count or len(partner_actor_tuples) or 1)
    if has_bystanders is None:
        _pl_nm_l = player_name.strip().lower()
        _active_partner_names_l = {str(t[0] or "").strip().lower() for t in partner_actor_tuples if t[0]}
        _room_chars = (session.get("npcs_present") or session.get("current_npcs") or []) if isinstance(session, dict) else []
        eff_has_bystanders = any(
            (isinstance(rc, dict) and str(rc.get("name") or "").strip().lower() not in _active_partner_names_l and str(rc.get("name") or "").strip().lower() != _pl_nm_l)
            or (isinstance(rc, str) and rc.strip().lower() not in _active_partner_names_l and rc.strip().lower() != _pl_nm_l)
            for rc in (_room_chars if isinstance(_room_chars, list) else [])
        )
    else:
        eff_has_bystanders = bool(has_bystanders)

    (
        partner_anatomy_mods,
        partner_pref_mods,
        triggered_body_preferences,
        triggered_intimate_discoveries,
        p_anatomy_mult,
        p_pref_mult,
    ) = _evaluate_partner_turn_modifiers(
        partner_actor_tuples,
        partner_classifications,
        named_in_act,
        any_named_in_act,
        scoped_acts,
        player_char,
        action_str,
        act_type,
        sub_intent,
        refractory_downgraded,
        targeted_parts_turn,
        relationship_score,
        relationship_track,
        shared_intimate_count,
        is_hostile,
        eff_has_bystanders,
        eff_partner_count,
        scene_position=(scene_position or str(physical_state.get("scene_position") or "")),
        choice_pref_ids=choice_pref_ids,
        is_round_two=(is_round_two or str(sub_intent or "").strip().lower() == "round_two"),
        is_abrupt_exit=is_abrupt_exit,
        partner_satisfaction_map=(curr_excitement.get("partner_satisfaction") if isinstance(curr_excitement.get("partner_satisfaction"), dict) else None),
        check_tier=eff_check_tier,
    )

    p_delta = 0
    clear_actor_aroused_sources(p_data)
    any_dislike_step = any(
        (pref_mod_p.get("matched_dislike_ids") or pref_mod_p.get("matched_behavioral_dislike_ids") or partner_classifications.get(pn_p, {}).get("turn_off_triggered"))
        for pn_p, pref_mod_p in partner_pref_mods.items()
    )
    any_turn_off_step = any_dislike_step and eff_check_tier in ("fail", "crit_fail")
    if eff_check_tier == "crit_fail" and not solo_mode:
        cur_pm = int(p_data.get("meter", 0) or 0)
        p_delta = -min(cur_pm, 25 if any_dislike_step else 15)
    elif eff_check_tier == "fail" and any_dislike_step and not solo_mode:
        cur_pm = int(p_data.get("meter", 0) or 0)
        p_delta = -min(cur_pm, 12)
    elif not eff_succeeded and eff_check_tier != "partial_success" and not (is_clumsy_act_switch and player_stimulated and not any_turn_off_step):
        p_delta = 0
    elif male_spent:
        p_delta = 0
    elif player_stimulated:
        p_data["idle_turns"] = 0
        raw_p_delta = calculate_tug_of_war_excitement_delta(
            is_player=True,
            endurance=p_data.get("endurance", 5),
            act_type=act_type,
            event_arousal_multiplier=_ev_arousal_mult,
            anatomy_multiplier=p_anatomy_mult,
            preference_multiplier=p_pref_mult,
            refractory_downgraded=refractory_downgraded,
        )
        if any_dislike_step and eff_check_tier == "partial_success":
            p_delta = 0
        elif eff_check_tier == "partial_success" or (not eff_succeeded and is_clumsy_act_switch):
            p_delta = max(5, int(round(raw_p_delta * 0.5)))
        else:
            p_delta = raw_p_delta
    elif is_sensual_action:
        p_data["idle_turns"] = 0
        p_delta = 0
    else:
        # Non-stimulating action for player: check grace period and gradual decay (player has no Aroused stacks)
        if p_data.get("meter", 0) > 0:
            p_data["idle_turns"] = p_data.get("idle_turns", 0) + 1
            if p_data["idle_turns"] <= INTIMATE_DECAY_GRACE_TURNS:
                p_delta = 0
            else:
                p_delta = -min(p_data.get("meter", 0), BASE_DECAY_PER_TURN)
        else:
            p_delta = 0

    p_data["delta"] = p_delta
    p_data["meter"] = max(0, min(100, p_data.get("meter", 0) + p_delta))

    partner_satisfaction_map = curr_excitement.setdefault("partner_satisfaction", {})
    if not isinstance(partner_satisfaction_map, dict):
        partner_satisfaction_map = {}
        curr_excitement["partner_satisfaction"] = partner_satisfaction_map
    newly_displaced_actors_step = (
        {str(x).strip().lower() for x in (session.get("_newly_displaced_actors") or []) if str(x or "").strip()}
        if isinstance(session, dict)
        else set()
    )
    newly_climaxed_partners, _, refusal_affinity_deltas = _apply_partner_excitement_updates(
        partner_actor_tuples,
        partner_classifications,
        partner_pref_mods,
        partner_anatomy_mods,
        partner_climaxes,
        named_in_act,
        any_named_in_act,
        action_str,
        action_check_margin,
        eff_succeeded,
        act_type,
        refractory_downgraded,
        is_sensual_action,
        _ev_arousal_mult,
        has_flow=has_flow,
        flow_stage=flow_stage,
        is_warmup_beat=is_warmup_beat,
        session=session,
        has_bystanders=eff_has_bystanders,
        partner_satisfaction_map=partner_satisfaction_map,
        satisfaction_discoveries=triggered_intimate_discoveries,
        allow_clumsy_transition=(allow_clumsy_transition or eff_check_tier == "partial_success"),
        allow_clumsy_delta=is_clumsy_act_switch,
        check_tier=eff_check_tier,
        flow_ref=(flow_raw if has_flow else None),
        sub_intent=sub_intent,
        scoped_acts=scoped_acts,
        newly_displaced_actors=newly_displaced_actors_step,
    )
    any_turn_off_terminated = False

    # Re-evaluate unsatisfied partners dynamically if premature finish was active
    if curr_excitement.get("premature_finish"):
        still_unsatisfied = [
            t[0] for t in partner_actor_tuples
            if not partner_climaxes.get(t[0], False) and t[1]["meter"] < 100
        ]
        if not still_unsatisfied:
            curr_excitement["premature_finish"] = False
            curr_excitement["partner_demanded"] = False
            curr_excitement["unsatisfied_partner"] = ""
            curr_excitement["unsatisfied_partners"] = []
        else:
            curr_excitement["unsatisfied_partner"] = still_unsatisfied[0]
            curr_excitement["unsatisfied_partners"] = still_unsatisfied

    # Synchronize aggregate partner climax state
    climax_st["partner_climaxed"] = any(partner_climaxes.values())
    curr_excitement["all_partners_climaxed"] = all(partner_climaxes.values())
    simultaneous_partner_climax = (
        len(partner_actor_tuples) >= 2 and
        len(newly_climaxed_partners) >= 2
    )
    curr_excitement["simultaneous_partner_climax"] = simultaneous_partner_climax

    prev_last_act = str(curr_excitement.get("last_act") or "").strip().lower()
    curr_ic_low = str(physical_state.get("intimate_contact") or "").lower()
    if has_flow:
        eff_stage = flow_stage
        eff_stage_key = STAGE_KEY_MAP.get(eff_stage, "social")
        if eff_stage == "S0":
            legacy_erotic = bool(is_genital_act or (curr_ic_low not in ("", "none") and "aftercare" not in curr_ic_low))
            eff_active = bool(legacy_erotic and not any_turn_off_terminated)
            eff_bar_visible = bool(eff_active)
        else:
            eff_bar_visible = eff_stage in ("S1", "S2", "S3", "S4", "S5", "S6")
            eff_active = bool(eff_stage in ("S3", "S4", "S5") and not any_turn_off_terminated)
        curr_excitement["bar_visible"] = eff_bar_visible
        curr_excitement["active"] = eff_active
        curr_excitement["stage"] = eff_stage
        curr_excitement["stage_key"] = eff_stage_key
    else:
        eff_active = not any_turn_off_terminated
        eff_stage = (
            "S5"
            if act_type in ("penetrative", "anal_give", "anal_receive")
            else ("S4" if is_genital_act else "S3")
        )
        eff_stage_key = STAGE_KEY_MAP.get(eff_stage, "early_intimacy")
        eff_bar_visible = True
        curr_excitement["active"] = True
        curr_excitement["bar_visible"] = True
    from mechanics.characters.physical_state.continuity import resolve_posture_shift_from_action

    _ps_eng = resolve_posture_shift_from_action(action_str)
    _stood_up_from_oral = bool(
        _ps_eng is not None
        and _ps_eng[0] == "standing"
        and prev_last_act in ("oral_give", "oral_receive")
    )
    if _stood_up_from_oral:
        curr_excitement["last_act"] = "foreplay_nongenital"
    elif allow_clumsy_transition and is_genital_act and not any_turn_off_step:
        curr_excitement["last_act"] = act_type
    elif (not action_succeeded) and (not allow_clumsy_transition) and prev_last_act not in ("", "none"):
        curr_excitement["last_act"] = prev_last_act
    elif (
        act_type in ("none", "foreplay_nongenital")
        and prev_last_act not in ("", "none", "foreplay_nongenital")
        and curr_ic_low not in ("", "none")
        and not any(k in curr_ic_low for k in ("kissing", "cuddling", "aftercare", "holding hands"))
    ):
        curr_excitement["last_act"] = prev_last_act
    elif has_flow and eff_stage in ("S1", "S2") and not is_genital_act:
        curr_excitement["last_act"] = "foreplay_nongenital" if is_warmup_beat else "none"
    else:
        curr_excitement["last_act"] = act_type

    any_spot_matched = any(cl.get("sensitive_spot_matched") for cl in partner_classifications.values())
    matched_spots = [
        f"{n_k}: {cl['matched_spot']}" if len(partner_classifications) > 1 else str(cl["matched_spot"])
        for n_k, cl in partner_classifications.items()
        if cl.get("sensitive_spot_matched") and cl.get("matched_spot")
    ]
    matched_spot_val = ", ".join(matched_spots) if matched_spots else None
    curr_excitement["sensitive_spot_hit"] = matched_spot_val or ""

    player_newly_climaxed, all_partners_climaxed, mutual_group_climax = _resolve_climaxes_and_refractory(
        curr_excitement,
        climax_st,
        partner_climaxes,
        partner_actor_tuples,
        newly_climaxed_partners,
        primary_contact,
        partner_name,
        player_char,
        p_data,
        p_delta,
        session,
        action_str,
        act_type,
        is_female_player,
        male_spent,
        player_stimulated,
        is_sensual_action,
        eff_has_bystanders,
    )

    all_cooled_down = bool(
        p_data.get("meter", 0) == 0
        and all(t[1].get("meter", 0) == 0 for t in partner_actor_tuples)
        and (p_data.get("idle_turns", 0) >= 3 or all(t[1].get("idle_turns", 0) >= 3 for t in partner_actor_tuples))
    )
    curr_excitement["all_cooled_down"] = all_cooled_down

    p_data["status_key"] = derive_excitement_status_key(p_data.get("status", ""), p_data.get("meter", 0))
    for _, n_d, _ in partner_actor_tuples:
        n_d["status_key"] = derive_excitement_status_key(n_d.get("status", ""), n_d.get("meter", 0))

    partner_meters_list = [
        {
            "name": t[0],
            "meter": t[1]["meter"],
            "delta": t[1].get("delta", 0),
            "status": t[1].get("status", "Warming Up"),
            "status_key": t[1]["status_key"],
            "climaxed": bool(partner_climaxes.get(t[0], False)),
            "climaxes_count": int(t[1].get("climaxes_count", 0) or 0),
            "just_climaxed": bool(t[1].get("just_climaxed", False)),
            "satisfaction_state": str(t[1].get("satisfaction_state") or partner_satisfaction_map.get(t[0]) or ""),
            "turn_off_triggered": bool(partner_classifications.get(t[0], {}).get("turn_off_triggered", False)),
            "idle_turns": t[1].get("idle_turns", 0),
            "aroused_sources": list(t[1].get("aroused_sources") or []),
            "aroused_stacks": len(t[1].get("aroused_sources") or []),
            "put_off_turns": int(t[1].get("put_off_turns", 0) or 0),
        }
        for t in partner_actor_tuples
    ]

    any_turn_off_triggered = bool(any(cl.get("turn_off_triggered") for cl in partner_classifications.values()))
    turn_off_partners_list = [n_k for n_k, cl in partner_classifications.items() if cl.get("turn_off_triggered")]
    hypersensitive_recoil = bool(player_newly_climaxed and is_female_player)
    curr_excitement["turn_off_terminated"] = any_turn_off_terminated

    # Collect bounded qualitative resonance events (prioritized, max 3, zero digits)
    _RESONANCE_PRIORITY = {
        "dislike": 0,
        "curious_first": 1,
        "kink": 2,
        "spot": 3,
        "like": 4,
    }
    _raw_res_events: List[Dict[str, str]] = []
    _seen_res_keys: set[tuple[str, str, str]] = set()
    for _p_nm_r, _pmod_r in partner_pref_mods.items():
        for _rev in (_pmod_r.get("resonance_events") or []):
            if not isinstance(_rev, dict):
                continue
            _rk = (
                str(_rev.get("kind") or ""),
                str(_rev.get("pref_id") or _rev.get("label") or "").lower(),
                str(_rev.get("partner") or _p_nm_r).lower(),
            )
            if _rk not in _seen_res_keys:
                _seen_res_keys.add(_rk)
                _raw_res_events.append({
                    "kind": str(_rev.get("kind") or "like"),
                    "pref_id": str(_rev.get("pref_id") or ""),
                    "label": str(_rev.get("label") or ""),
                    "partner": str(_rev.get("partner") or _p_nm_r),
                })
    _raw_res_events.sort(key=lambda e: _RESONANCE_PRIORITY.get(e["kind"], 99))
    _top_resonance = _raw_res_events[:3]
    curr_excitement["last_resonance"] = _top_resonance

    curious_fulfilled_all: List[Dict[str, str]] = []
    for _p_nm_cf, _pmod_cf in partner_pref_mods.items():
        _cf_ids = list(_pmod_cf.get("curious_fulfilled_ids") or [])
        for _idx_cf, _cf_lbl in enumerate(_pmod_cf.get("curious_fulfilled") or []):
            curious_fulfilled_all.append({
                "partner": _p_nm_cf,
                "pref_id": _cf_ids[_idx_cf] if _idx_cf < len(_cf_ids) else "",
                "label": str(_cf_lbl),
            })

    ret_active = (
        bool(curr_excitement.get("active", False)) and not any_turn_off_terminated
        if has_flow
        else (not any_turn_off_terminated)
    )

    return {
        "active": ret_active,
        "bar_visible": bool(curr_excitement.get("bar_visible", ret_active)),
        "stage": eff_stage,
        "stage_key": eff_stage_key,
        "act_type": act_type,
        "player_meter": p_data["meter"],
        "player_delta": p_delta,
        "player_status": p_data.get("status", "Warming Up"),
        "player_status_key": p_data["status_key"],
        "partner_meter": primary_n_data["meter"],
        "partner_delta": primary_n_data["delta"],
        "partner_status": primary_n_data.get("status", "Warming Up"),
        "partner_status_key": primary_n_data["status_key"],
        "sensitive_spot_matched": any_spot_matched,
        "matched_spot": matched_spot_val,
        "partner_climaxed": climax_st.get("partner_climaxed", False),
        "player_climaxed": climax_st.get("player_climaxed", False),
        "newly_climaxed_partners": list(newly_climaxed_partners),
        "player_newly_climaxed": bool(player_newly_climaxed),
        "player_climaxes_count": int(p_data.get("climaxes_count", 0) or 0),
        "partner_satisfaction": dict(partner_satisfaction_map),
        "premature_finish": curr_excitement.get("premature_finish", False),
        "partner_demanded": curr_excitement.get("partner_demanded", False),
        "unsatisfied_partner": curr_excitement.get("unsatisfied_partner", ""),
        "unsatisfied_partners": curr_excitement.get("unsatisfied_partners", []),
        "player_name": player_name,
        "partner_name": partner_name,
        "actors": actors,
        "partner_meters": partner_meters_list,
        "partner_climaxes": partner_climaxes,
        "all_partners_climaxed": all_partners_climaxed,
        "player_in_refractory": curr_excitement.get("player_in_refractory", False),
        "refractory_partners": dict(curr_excitement.get("refractory_partners") or {}),
        "simultaneous_partner_climax": simultaneous_partner_climax,
        "mutual_group_climax": mutual_group_climax,
        "all_cooled_down": all_cooled_down,
        "player_idle_turns": p_data.get("idle_turns", 0),
        "player_stimulated": bool(player_stimulated),
        "is_sensual_action": bool(is_sensual_action),
        "any_partner_stimulated": bool(any(cl.get("partner_stimulated") for cl in partner_classifications.values())),
        "refractory_downgraded": bool(refractory_downgraded),
        "effective_sub_intent": effective_sub_intent,
        "anatomy_modifiers": partner_anatomy_mods,
        "preference_modifiers": partner_pref_mods,
        "triggered_body_preferences": triggered_body_preferences,
        "triggered_intimate_discoveries": triggered_intimate_discoveries,
        "turn_off_triggered": any_turn_off_triggered,
        "turn_off_partners": turn_off_partners_list,
        "turn_off_terminated": False,
        "hypersensitive_recoil": hypersensitive_recoil,
        "last_resonance": _top_resonance,
        "curious_fulfilled": curious_fulfilled_all,
        "check_tier": eff_check_tier,
        "solo_mode": bool(solo_mode),
        "partner_stages": dict((flow_raw or {}).get("partner_stages") or {}) if has_flow else {},
        "refusal_affinity_deltas": dict(refusal_affinity_deltas),
        "dislike_won_over": any(bool(pm.get("dislike_won_over")) for pm in partner_pref_mods.values()),
    }
