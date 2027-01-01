"""Step 6 intimate contact inference, excitement meter synchronization, climax primacy, and refractory status updates.

Belongs here: `reduce_physical_intimacy_step` and its private stage/status helpers extracted from `_reduce_physical_state_and_memories`.
Does not belong here: combat focus exclusion, wardrobe transitions, or post-turn choice reconciliation (`physical_transitions.py`, `physical_pipeline.py`).
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import db
from content import scenario_data
from mechanics.characters.physical_state import (
    detect_intimate_disengagement,
    enforce_anatomical_barriers_on_act,
    find_player_actor_key,
    is_erotic_intimate_contact,
    match_actor_key,
)
from mechanics.intimacy.intimate_excitement import (
    calculate_refractory_duration,
    check_and_resolve_refractory_clock,
    classify_intimate_act,
    compute_excitement_step,
    format_partner_recovery_status_tag,
    format_refractory_status_tag,
    infer_stage_from_action,
    is_in_dialogue_movement,
    is_in_refractory_cooldown,
    is_partner_romantically_receptive,
    reconcile_flow_on_redress_or_move,
    resolve_scene_position,
    sync_actor_postures_from_scene_position,
    transition_intimacy_stage,
)
from mechanics.social.drives.constants import STAGE_KEY_MAP, STAGE_ORDER
from mechanics.social.drives.wants import normalize_stage_code
from mechanics.world.presence.schedule_blocks import get_time_block_key
from mechanics.world.venues.mobility import get_session_dialogue_partners

from ..helpers import is_check_success
from .physical_transitions import _PhysicalReductionContext, _extract_char_uid

log = logging.getLogger(__name__)

_ALL_INTIMATE_STATUS_KWS: Tuple[str, ...] = ("aroused", "breathless", "spent", "refractory", "satisfied", "put off", "hypersensitive")
_PREMATURE_FINISH_STATUS_KWS: Tuple[str, ...] = ("aroused", "breathless", "spent", "refractory", "put off", "hypersensitive")
_DISENGAGE_AROUSED_KWS: Tuple[str, ...] = ("aroused", "breathless", "put off", "hypersensitive")


def _parse_status_effects(raw: Any) -> List[Any]:
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, list) else list(parsed or [])
        except Exception:
            return [raw] if raw else []
    return list(raw or [])


def _strip_status_effects(
    effs: Any,
    keywords: Tuple[str, ...] = _ALL_INTIMATE_STATUS_KWS,
) -> List[Any]:
    return [
        s
        for s in (effs or [])
        if s and s not in ("[]", "{}", '""', "''") and not any(k in str(s).lower() for k in keywords)
    ]


def _sync_char_outcome_status(
    outcome: dict[str, Any],
    char_name: str,
    new_effs_list: list[Any],
) -> None:
    c_low_sync = str(char_name).lower().strip()
    for co_item in (outcome.get("character_outcomes") or []):
        if isinstance(co_item, dict) and str(co_item.get("name", "")).lower().strip() == c_low_sync:
            co_item["status_effects"] = list(new_effs_list)


def _sync_companion_party_status(
    pctx: _PhysicalReductionContext,
    partner_name: str,
    new_effs_list: list[Any],
) -> None:
    if not partner_name:
        return
    p_name_low = str(partner_name).lower().strip()
    p_first = (p_name_low.split() or [""])[0]
    s_dict = pctx.session or (db.get_session(pctx.session_id) if pctx.session_id else {}) or {}
    for entry in (pctx.party or [])[1:]:
        comp_c = entry[0] if isinstance(entry, (tuple, list)) else entry
        if isinstance(comp_c, dict):
            c_name = str(comp_c.get("name", "")).lower().strip()
            c_first = (c_name.split() or [""])[0]
            if c_name == p_name_low or (len(p_first) >= 3 and c_first == p_first) or (p_name_low in c_name or c_name in p_name_low):
                comp_uid = _extract_char_uid(entry, s_dict)
                if comp_uid:
                    try:
                        db.set_status_effects(
                            comp_uid,
                            list(new_effs_list),
                            session_id=pctx.session_id,
                            character_id=comp_c.get("id"),
                        )
                    except Exception:
                        pass
                comp_c["status_effects"] = list(new_effs_list)
                _sync_char_outcome_status(pctx.outcome, comp_c.get("name", partner_name), new_effs_list)


def _ensure_refractory_clock_active(
    sess_dict: dict[str, Any],
    updated_phys: dict[str, Any],
    endurance: int,
) -> Tuple[bool, int]:
    in_refr, refr_mins = is_in_refractory_cooldown(sess_dict, updated_phys)
    if not in_refr:
        exc = updated_phys.setdefault("excitement", {})
        cd_dur = calculate_refractory_duration(int(endurance))
        exc["refractory_until_minute"] = (sess_dict.get("current_day", 1) * 1440) + sess_dict.get("current_minute", 480) + cd_dur
        exc["cooldown_notified"] = False
        in_refr, refr_mins = True, cd_dur
    return in_refr, refr_mins


def _populate_refractory_partners(
    updated_phys: dict[str, Any],
    prev_climax: dict[str, Any],
    fallback_targets: List[str],
) -> None:
    exc = updated_phys["excitement"]
    if exc.get("player_in_refractory") is None:
        exc["player_in_refractory"] = bool(prev_climax.get("player_climaxed", False))
    refr_p = exc.setdefault("refractory_partners", {})
    prev_map = prev_climax.get("partner_climaxes")
    if isinstance(prev_map, dict) and prev_map:
        for pk, pv in prev_map.items():
            if pv:
                refr_p[pk] = True
    elif prev_climax.get("partner_climaxed") and fallback_targets:
        for tgt in fallback_targets:
            if tgt:
                refr_p[tgt] = True


def _clear_active_excitement_flags(
    updated_phys: dict[str, Any],
    *,
    clear_group_flags: bool = False,
) -> None:
    exc = updated_phys["excitement"]
    exc["active"] = False
    exc["last_act"] = "none"
    exc["premature_finish"] = False
    exc["partner_demanded"] = False
    exc["unsatisfied_partner"] = ""
    exc["unsatisfied_partners"] = []
    if clear_group_flags:
        exc["simultaneous_partner_climax"] = False
        exc["mutual_group_climax"] = False


def _enforce_intimacy_garment_barriers(
    pctx: _PhysicalReductionContext,
    partner_contacts: list[dict[str, Any]],
    barrier_cue: str,
    *,
    include_player: bool,
    include_partner: bool = True,
) -> None:
    if not isinstance(pctx.updated_phys.get("actors"), dict):
        return
    try:
        actors = pctx.updated_phys["actors"]
        if include_player:
            p_bar_k = find_player_actor_key(actors, party=pctx.party, session_id=pctx.session_id) or match_actor_key(pctx.player_name, actors)
            if p_bar_k and p_bar_k in actors and isinstance(actors[p_bar_k], dict):
                p_cl = actors[p_bar_k].get("clothing") or {}
                if isinstance(p_cl, dict):
                    actors[p_bar_k]["clothing"] = enforce_anatomical_barriers_on_act(p_cl, barrier_cue)
        if include_partner:
            target_partner_names = [c.get("name") for c in (partner_contacts or []) if isinstance(c, dict) and c.get("name")] or ([pctx.partner] if pctx.partner else [])
            for tp_nm in target_partner_names:
                tp_k = match_actor_key(tp_nm, actors)
                if tp_k and tp_k in actors and isinstance(actors[tp_k], dict):
                    tp_cl = actors[tp_k].get("clothing") or {}
                    if isinstance(tp_cl, dict):
                        actors[tp_k]["clothing"] = enforce_anatomical_barriers_on_act(tp_cl, barrier_cue)
    except Exception:
        pass


def _apply_aftercare_postures_and_contact(
    updated_phys: dict[str, Any],
    player_name: str,
    partner_contacts: list[dict[str, Any]],
    target_p: str,
    *,
    is_partial: bool = False,
) -> None:
    if is_partial and partner_contacts:
        actors = updated_phys.get("actors", {})
        for pc_item in partner_contacts:
            pn = pc_item.get("name", "")
            mk = match_actor_key(pn, actors) if pn else None
            if mk and mk in actors:
                actors[mk]["posture"] = f"Resting against {player_name} in quiet aftercare"
        return
    if partner_contacts and len(partner_contacts) >= 2:
        p_names_list = [c.get("name", "") for c in partner_contacts if c.get("name")]
        p_names_str = " and ".join(p_names_list)
        hold_str = f"both {p_names_str}" if len(p_names_list) == 2 else f"all of {p_names_str}"
        updated_phys["intimate_contact"] = f"Cuddling / aftercare with {p_names_str}"
        actors = updated_phys.get("actors", {})
        c_matched = match_actor_key(player_name, actors) if player_name else None
        if c_matched and c_matched in actors:
            actors[c_matched]["posture"] = f"Resting in aftercare, holding {hold_str}"
        for pc_item in partner_contacts:
            pn = pc_item.get("name", "")
            mk = match_actor_key(pn, actors) if pn else None
            if mk and mk in actors:
                actors[mk]["posture"] = f"Resting against {player_name} in shared aftercare"
    else:
        updated_phys["intimate_contact"] = f"Cuddling / aftercare with {target_p}"


def _tick_aroused_status_list(effs: List[Any]) -> Tuple[List[Any], int]:
    new_effs: List[Any] = []
    next_t = 0
    for s in effs:
        if not s or s in ("[]", "{}", '""', "''"):
            continue
        s_str = str(s)
        s_low = s_str.lower()
        if "aroused" in s_low:
            m_ar = re.search(r"\[(\d+)\s*turns?\]", s_str, re.IGNORECASE)
            cur_t = int(m_ar.group(1)) if m_ar else 1
            next_t = max(0, cur_t - 1)
            if next_t > 0:
                m_mul = re.search(r"×(\d+)", s_str)
                mul_part = f" ×{m_mul.group(1)}" if m_mul else ""
                new_effs.append(f"Aroused{mul_part} [{next_t} turn{'s' if next_t != 1 else ''}]")
        elif "put off" in s_low:
            m_po = re.search(r"\[(\d+)\s*turns?\]", s_str, re.IGNORECASE)
            cur_po = int(m_po.group(1)) if m_po else 1
            next_po = max(0, cur_po - 1)
            if next_po > 0:
                new_effs.append(f"Put Off [{next_po} turn{'s' if next_po != 1 else ''}]")
        else:
            new_effs.append(s)
    return new_effs, next_t


def _clear_intimate_contact_with_refractory(
    pctx: _PhysicalReductionContext,
    p_char: Any,
    prev_climax: dict[str, Any],
    fallback_targets: List[str],
    *,
    clear_group_flags: bool,
    preserve_warm_stage: bool = False,
) -> None:
    pctx.updated_phys["intimate_contact"] = "none"
    exc = pctx.updated_phys.get("excitement")
    if isinstance(exc, dict):
        had_any_climax = bool(
            prev_climax.get("player_climaxed")
            or prev_climax.get("partner_climaxed")
            or any((prev_climax.get("partner_climaxes") or {}).values())
        )
        if had_any_climax and not exc.get("refractory_until_minute"):
            sess_local = pctx.session or (db.get_session(pctx.session_id) if pctx.session_id else {}) or {}
            p_end = int((p_char.get("end_") or p_char.get("endurance") or 10) if isinstance(p_char, dict) else 10)
            cd_dur = calculate_refractory_duration(p_end)
            exc["refractory_until_minute"] = (sess_local.get("current_day", 1) * 1440) + sess_local.get("current_minute", 480) + cd_dur
            exc["cooldown_notified"] = False
        if exc.get("refractory_until_minute"):
            _populate_refractory_partners(pctx.updated_phys, prev_climax, fallback_targets)
        _clear_active_excitement_flags(pctx.updated_phys, clear_group_flags=clear_group_flags)
    reconcile_flow_on_redress_or_move(pctx.updated_phys, preserve_warm_stage=preserve_warm_stage)
    pctx.updated_phys["climax_state"] = {"partner_climaxed": False, "player_climaxed": False, "partner_climaxes": {}}


def _clear_party_and_contacts_recovery(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    *,
    contact_check_kws: Tuple[str, ...],
    only_party_if_present: bool = False,
) -> None:
    for entry in (pctx.party or []):
        ch_lead = entry[0] if isinstance(entry, (tuple, list)) else entry
        u_lead = _extract_char_uid(entry, sess_dict)
        if not u_lead:
            continue
        char_rec = db.get_character(u_lead, session_id=pctx.session_id, include_overrides=False)
        cur_effs = _parse_status_effects(char_rec.get("status_effects") if char_rec else [])
        if only_party_if_present and not any(k in str(s).lower() for s in cur_effs for k in _ALL_INTIMATE_STATUS_KWS):
            continue
        cur_effs = _strip_status_effects(cur_effs)
        db.set_status_effects(u_lead, cur_effs, session_id=pctx.session_id, character_id=char_rec.get("id") if char_rec else None)
        if isinstance(ch_lead, dict):
            ch_lead["status_effects"] = cur_effs
        _sync_char_outcome_status(
            pctx.outcome,
            ch_lead.get("name", pctx.player_name) if isinstance(ch_lead, dict) else pctx.player_name,
            cur_effs,
        )
    all_c_list = db.get_contacts(pctx.session_id, resolve_relations=False) or [] if pctx.session_id else []
    for c_full in all_c_list:
        if isinstance(c_full, dict) and c_full.get("name"):
            c_effs = c_full.get("status_effects") or []
            if any(k in str(s).lower() for s in c_effs for k in contact_check_kws):
                c_id = c_full.get("npc_id") or c_full.get("contact_id") or str(c_full.get("name")).lower().replace(" ", "_")
                cleaned = _strip_status_effects(c_effs)
                db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, cleaned)
                _sync_companion_party_status(pctx, c_full.get("name"), cleaned)


def _apply_lead_player_refractory_tag(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    refr_tag: str,
    *,
    strip_kws: Tuple[str, ...] = _ALL_INTIMATE_STATUS_KWS,
    should_append: bool = True,
) -> None:
    party_list = pctx.party or []
    lead_entry = party_list[0] if party_list else None
    lead_c = lead_entry[0] if isinstance(lead_entry, (tuple, list)) else lead_entry
    u_id = _extract_char_uid(lead_entry, sess_dict)
    if not u_id:
        return
    char_rec = db.get_character(u_id, session_id=pctx.session_id)
    cur_effs = _strip_status_effects(_parse_status_effects(char_rec.get("status_effects") if char_rec else []), strip_kws)
    if should_append:
        cur_effs.append(refr_tag)
    db.set_status_effects(u_id, cur_effs, session_id=pctx.session_id, character_id=char_rec.get("id") if char_rec else None)
    if isinstance(lead_c, dict):
        lead_c["status_effects"] = cur_effs
    _sync_char_outcome_status(pctx.outcome, pctx.player_name, cur_effs)


def _transform_aroused_list(
    effs: List[Any],
    aroused_lbl: Optional[str],
    *,
    add_if_missing: bool,
    clean_empty: bool = False,
) -> List[Any]:
    has_aroused = any("aroused" in str(s).lower() for s in effs)
    if aroused_lbl and (add_if_missing or has_aroused):
        if not has_aroused:
            return list(effs) + [aroused_lbl]
        if clean_empty:
            return [aroused_lbl if "aroused" in str(s).lower() else s for s in effs if s and s not in ("[]", "{}", '""', "''")]
        return [aroused_lbl if "aroused" in str(s).lower() else s for s in effs]
    if clean_empty:
        return [s for s in effs if s and s not in ("[]", "{}", '""', "''") and "aroused" not in str(s).lower()]
    return [s for s in effs if "aroused" not in str(s).lower()]


def _resolve_arousal_turns_tag(actor_name: str, exc_actors_map: dict[str, Any], *, default_turns: int) -> Optional[str]:
    act_k = match_actor_key(actor_name, exc_actors_map) if actor_name and exc_actors_map else None
    actor_st = exc_actors_map.get(act_k or actor_name) if (exc_actors_map and (act_k or actor_name)) else None
    if isinstance(actor_st, dict) and isinstance(actor_st.get("aroused_sources"), list):
        sources = [e for e in actor_st["aroused_sources"] if isinstance(e, dict) and int(e.get("turns") or 0) > 0]
        if not sources:
            return None
        stacks = len(sources)
        max_t = max(int(e.get("turns") or 0) for e in sources)
        mul_part = f" ×{stacks}" if stacks > 1 else ""
        return f"Aroused{mul_part} [{max_t} turn{'s' if max_t != 1 else ''}]"
    if isinstance(actor_st, dict) and "aroused_turns" in actor_st:
        turns = int(actor_st.get("aroused_turns", 0) or 0)
    else:
        turns = default_turns
    return f"Aroused [{turns} turn{'s' if turns != 1 else ''}]" if turns > 0 else None


def _sync_partner_climax_aftershock_posture(
    player_name: str,
    actors: dict[str, Any],
    partner_contacts: list[dict[str, Any]],
    p_name_item: str,
    m_key: str,
) -> None:
    posture_str = str(actors[m_key].get("posture", "")).lower()
    other_names = [c.get("name", "") for c in partner_contacts if c.get("name") and c.get("name") != p_name_item]
    if any(k in posture_str for k in ("sleeping", "asleep", "lying down spent", "resting side by side", "resting close beside", "post-coital", "standing", "")):
        if other_names:
            actors[m_key]["posture"] = f"Trembling from aftershocks beside {player_name} and {' and '.join(other_names)}"
        else:
            actors[m_key]["posture"] = f"Trembling from aftershocks in {player_name}'s embrace"


def _apply_contact_recovery_status(
    pctx: _PhysicalReductionContext,
    pc_item: dict[str, Any],
    refr_mins: int,
    *,
    did_climax: bool,
    exc_dict: Optional[dict[str, Any]] = None,
    ignore_db_errors: bool = False,
) -> None:
    pc_name = str(pc_item.get("name") or "").strip()
    p_gen = (pc_item.get("appearance") or {}).get("gender") or pc_item.get("gender") or "Female"
    p_rec_tag = format_partner_recovery_status_tag(refr_mins, p_gen)
    npc_effs = _strip_status_effects(pc_item.get("status_effects") or [])
    if did_climax:
        npc_effs.append(p_rec_tag)
        target_exc = exc_dict if exc_dict is not None else pctx.updated_phys.setdefault("excitement", {})
        target_exc.setdefault("refractory_partners", {})[pc_name] = True
    pc_item["status_effects"] = npc_effs
    c_id = pc_item.get("npc_id") or pc_item.get("contact_id") or str(pc_item.get("name")).lower().replace(" ", "_")
    if ignore_db_errors:
        try:
            db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, npc_effs)
        except Exception:
            pass
    else:
        db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, npc_effs)
    _sync_companion_party_status(pctx, pc_name, npc_effs)


def _refresh_party_refractory_countdown(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    refr_mins: int,
    pl_in_refr: bool,
    refr_map: dict[str, Any],
    *,
    nonlead_default_gender: str,
    fallback_player_name: bool,
) -> None:
    party_list = pctx.party or []
    lead_user_id = (party_list[0][0]["user_id"] if isinstance(party_list[0], (tuple, list)) else party_list[0].get("user_id")) if party_list else None
    for entry in party_list:
        ch_lead = entry[0] if isinstance(entry, (tuple, list)) else entry
        u_lead = _extract_char_uid(entry, sess_dict)
        if not u_lead:
            continue
        char_rec = db.get_character(u_lead, session_id=pctx.session_id, include_overrides=False)
        cur_effs = _strip_status_effects(_parse_status_effects(char_rec.get("status_effects") if char_rec else []))
        is_lead = (u_lead == lead_user_id)
        ch_name = ch_lead.get("name", "") if isinstance(ch_lead, dict) else ""
        m_k = match_actor_key(ch_name, refr_map) if refr_map else ""
        ch_in_refr = pl_in_refr if is_lead else bool(refr_map.get(m_k or ch_name, False))
        if ch_in_refr:
            ch_gen = (char_rec.get("gender") if char_rec else None) or (
                ch_lead.get("gender") if isinstance(ch_lead, dict) else ("Male" if is_lead else nonlead_default_gender)
            )
            cur_effs.append(format_partner_recovery_status_tag(refr_mins, ch_gen))
        db.set_status_effects(u_lead, cur_effs, session_id=pctx.session_id, character_id=char_rec.get("id") if char_rec else None)
        if isinstance(ch_lead, dict):
            ch_lead["status_effects"] = cur_effs
        _sync_char_outcome_status(pctx.outcome, (ch_name or pctx.player_name) if fallback_player_name else ch_name, cur_effs)


def _sync_partner_contacts_arousal(
    pctx: _PhysicalReductionContext,
    partner_contacts: list[dict[str, Any]],
    partner_contact: Optional[dict[str, Any]],
    exc_actors_map: dict[str, Any],
    *,
    default_turns: int,
    add_if_missing: bool,
    all_cooled: bool = False,
) -> None:
    exc_root = (pctx.updated_phys.get("excitement") or {}) if isinstance(pctx.updated_phys, dict) else {}
    in_s6 = str(exc_root.get("stage") or "").strip().upper() == "S6"
    for pc_item in (partner_contacts or ([partner_contact] if partner_contact else [])):
        if not isinstance(pc_item, dict):
            continue
        cur_npc_effs = list(pc_item.get("status_effects") or [])
        if not all_cooled and not in_s6 and any("satisfied" in str(s).lower() or "refractory" in str(s).lower() for s in cur_npc_effs):
            continue
        p_nm = str(pc_item.get("name") or "").strip()
        act_k = match_actor_key(p_nm, exc_actors_map) if p_nm and exc_actors_map else None
        actor_st = exc_actors_map.get(act_k or p_nm) if (exc_actors_map and (act_k or p_nm)) else None
        if all_cooled or in_s6:
            next_effs = _strip_status_effects(cur_npc_effs, ("aroused", "put off", "hypersensitive"))
        else:
            n_ar_lbl = _resolve_arousal_turns_tag(p_nm, exc_actors_map, default_turns=default_turns)
            next_effs = _transform_aroused_list(
                cur_npc_effs,
                n_ar_lbl,
                add_if_missing=bool(n_ar_lbl) and (add_if_missing or (isinstance(actor_st, dict) and bool(actor_st.get("aroused_sources")))),
                clean_empty=True,
            )
            # Sync Put Off [Nt]
            next_effs = [s for s in next_effs if "put off" not in str(s).lower()]
            po_t = int((actor_st or {}).get("put_off_turns", 0) or 0) if isinstance(actor_st, dict) else 0
            if po_t > 0:
                next_effs.append(f"Put Off [{po_t} turn{'s' if po_t != 1 else ''}]")
            # Sync Hypersensitive (female partners post-climax while active in S3-S5)
            next_effs = [s for s in next_effs if "hypersensitive" not in str(s).lower()]
            p_gen_low = str((pc_item.get("appearance") or {}).get("gender") or pc_item.get("gender") or "female").lower()
            is_fem_p = ("male" not in p_gen_low) or ("female" in p_gen_low)
            if is_fem_p and isinstance(actor_st, dict) and int(actor_st.get("climaxes_count", 0) or 0) >= 1 and str(exc_root.get("stage") or "").upper() in ("S3", "S4", "S5"):
                next_effs.append("Hypersensitive")
        pc_item["status_effects"] = next_effs
        if p_nm:
            c_id = pc_item.get("npc_id") or pc_item.get("contact_id") or p_nm.lower().replace(" ", "_")
            try:
                db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, pc_item["status_effects"])
            except Exception:
                pass
            _sync_companion_party_status(pctx, p_nm, pc_item["status_effects"])


def _resolve_intimacy_actors_and_disengagement(
    pctx: _PhysicalReductionContext,
) -> Tuple[Any, dict[str, Any], bool, bool, bool]:
    dps = get_session_dialogue_partners(pctx.session)
    if not dps and pctx.outcome.get("dialogue_partners"):
        dps = [p for p in pctx.outcome["dialogue_partners"] if p]
    partner = dps[0] if dps else ""
    if not partner and pctx.outcome.get("dialogue_partner"):
        partner = pctx.outcome["dialogue_partner"]
    if not partner:
        for rel in (pctx.outcome.get("relationship_updates") or []):
            if isinstance(rel, dict) and (rel.get("npc_name") or rel.get("name")):
                partner = str(rel.get("npc_name") or rel.get("name")).strip()
                break
    if not partner and isinstance(pctx.current_phys, dict):
        prev_ic_str = str(pctx.current_phys.get("intimate_contact") or "")
        if " with " in prev_ic_str and prev_ic_str.lower() != "none":
            raw_ic_p = prev_ic_str.split(" with ")[-1].split("(")[0].strip()
            split_ic_p = [
                sp.strip()
                for chunk in raw_ic_p.split(",")
                for sp in chunk.split(" and ")
                if sp.strip() and sp.strip().lower() != "partner"
            ]
            if split_ic_p:
                partner = split_ic_p[0]
                if not dps and len(split_ic_p) >= 2:
                    dps = split_ic_p
            else:
                partner = raw_ic_p

    player_name = "Hero"
    p_char = None
    if pctx.party and isinstance(pctx.party, list) and pctx.party[0]:
        p_char = pctx.party[0][0] if isinstance(pctx.party[0], (tuple, list)) else pctx.party[0]
        if isinstance(p_char, dict) and p_char.get("name"):
            player_name = p_char["name"]

    pctx.dps = dps
    pctx.partner = partner
    pctx.player_name = player_name

    prev_climax_on_disengage = dict(
        (pctx.current_phys.get("climax_state") if isinstance(pctx.current_phys, dict) else None)
        or pctx.updated_phys.get("climax_state")
        or {}
    )

    act_sub_intent_res = _extract_action_sub_intent(pctx.actions)
    is_slow_down_act = act_sub_intent_res == "slow_down"
    flow_marker_pre = (
        bool(pctx.updated_phys["intimacy_flow"].pop("_pre_turn_slow_down_applied", False))
        if isinstance(pctx.updated_phys.get("intimacy_flow"), dict)
        else False
    )
    pre_slow_applied = bool(
        (isinstance(pctx.pre_intimate_dict, dict) and pctx.pre_intimate_dict.get("slow_down_applied"))
        or any(isinstance(a, dict) and a.get("_pre_turn_slow_down_applied") for a in (pctx.actions or []))
        or flow_marker_pre
    )
    is_disengagement = False if is_slow_down_act else detect_intimate_disengagement(pctx.actions)
    if is_slow_down_act and not pre_slow_applied and isinstance(pctx.updated_phys.get("intimacy_flow"), dict):
        sd_flow = transition_intimacy_stage(pctx.updated_phys["intimacy_flow"], "slow_down")
        pctx.updated_phys["intimacy_flow"] = sd_flow
        sd_stage = sd_flow["stage"]
        if sd_stage in ("S0", "S1", "S2"):
            pctx.updated_phys["intimate_contact"] = "none"
        exc_sd = pctx.updated_phys.setdefault("excitement", {})
        if isinstance(exc_sd, dict):
            exc_sd["bar_visible"] = sd_stage in ("S1", "S2", "S3", "S4", "S5", "S6")
            exc_sd["active"] = sd_stage in ("S3", "S4", "S5")
            exc_sd["stage"] = sd_stage
            exc_sd["stage_key"] = sd_flow["stage_key"]
    act_text_raw = " ".join(((a.get("label") or "") if isinstance(a, dict) else str(a)).lower() for a in (pctx.actions or []))
    is_explicit_withdrawal = any(
        k in act_text_raw
        for k in (
            "withdraw", "pull away", "step back", "step away",
            "break contact", "break away", "leave the bed", "leave the room", "get dressed",
            "part ways", "goodbye", "farewell", "walk away", "turn away",
        )
    )
    is_aftercare_act = (
        act_sub_intent_res == "aftercare"
        or (
            any(
                k in act_text_raw
                for k in (
                    "aftercare", "post-climax warmth", "quiet post-climax",
                    "wrapped securely in your arms", "catch your breath against",
                    "promise to make it up to",
                )
            )
            and not is_explicit_withdrawal
        )
    )

    _aftercare_rejected_pt = bool(
        (isinstance(pctx.pre_intimate_dict, dict) and pctx.pre_intimate_dict.get("aftercare_rejected_by_unsatisfied"))
        or any(isinstance(a, dict) and a.get("_aftercare_rejected_by_unsatisfied") for a in (pctx.actions or []))
    )
    if _aftercare_rejected_pt:
        is_disengagement = False
        is_aftercare_act = False

    if is_disengagement and not is_aftercare_act:
        preserve_warm = is_in_dialogue_movement(pctx.actions, bool(get_session_dialogue_partners(pctx.session)))
        if not preserve_warm and pctx.session_id:
            _prev_exc_wd = (pctx.current_phys.get("excitement") if isinstance(pctx.current_phys, dict) else None) or {}
            _wd_actors = _prev_exc_wd.get("actors") if isinstance(_prev_exc_wd.get("actors"), dict) else {}
            _wd_sat_map = _prev_exc_wd.get("partner_satisfaction") if isinstance(_prev_exc_wd.get("partner_satisfaction"), dict) else {}
            _wd_contacts = db.get_contacts(pctx.session_id, resolve_relations=False) or []
            _wd_exc_active = bool(_prev_exc_wd.get("active")) or str(_prev_exc_wd.get("stage") or "") in ("S3", "S4", "S5")
            _wd_abrupt_disc: list[tuple[str, list[dict[str, str]]]] = []
            from mechanics.intimacy.preferences import normalize_intimate_preferences as _norm_wd_prefs
            for _wd_name in (dps or ([partner] if partner else [])):
                if not _wd_name:
                    continue
                _wd_low = str(_wd_name).strip().lower()
                _wd_act = next(
                    (v for k, v in _wd_actors.items() if isinstance(v, dict) and str(k).strip().lower() == _wd_low),
                    {},
                )
                _wd_sat = str(_wd_act.get("satisfaction_state") or _wd_sat_map.get(_wd_name) or "").strip().lower()
                _wd_clim_cnt = int(_wd_act.get("climaxes_count", 0) or 0)
                _wd_c = next(
                    (c for c in _wd_contacts if isinstance(c, dict) and str(c.get("name") or "").strip().lower() == _wd_low),
                    {},
                )
                _wd_app = _wd_c.get("appearance") if isinstance(_wd_c.get("appearance"), dict) else {}
                _wd_nid = str(_wd_c.get("npc_id") or _wd_name)
                _wd_dyn = str(_wd_app.get("intimate_dynamic") or _wd_app.get("dynamic") or "").strip().lower()
                _wd_prefs = _norm_wd_prefs(_wd_app)
                _wd_hit_aftercare = (
                    "ignoring_aftercare" in (_wd_prefs.get("dislikes") or [])
                    and (_wd_sat == "not_satisfied" or _wd_exc_active)
                )
                _wd_pen = 0
                if _wd_sat == "not_satisfied" and _wd_clim_cnt == 0:
                    _wd_pen += -2 if any(k in _wd_dyn for k in ("voracious", "commanding")) else -1
                if _wd_hit_aftercare:
                    _wd_pen += -1
                    _wd_abrupt_disc.append((
                        _wd_name,
                        [{"fact_category": "turn_off", "fact_key": "turn_off:ignoring_aftercare", "fact_value": "Leaving abruptly without aftercare"}],
                    ))
                if _wd_pen < 0:
                    try:
                        db.update_relationship_score(pctx.session_id, _wd_nid, _wd_pen, character_id=pctx.first_char_id)
                        _wd_lbl = (
                            f"{_wd_name}: skipped aftercare ({_wd_pen})"
                            if (_wd_hit_aftercare and not (_wd_sat == "not_satisfied" and _wd_clim_cnt == 0))
                            else f"{_wd_name}: left unsatisfied ({_wd_pen})"
                        )
                        pctx.outcome.setdefault("social_feedback_pills", []).append({
                            "type": "affinity",
                            "label": _wd_lbl,
                            "delta": _wd_pen,
                            "npc_name": _wd_name,
                        })
                    except Exception as _wd_err:
                        log.debug("Could not apply unsatisfied hard-exit dip for %s: %s", _wd_name, _wd_err)
            if _wd_abrupt_disc and scenario_data.is_nsfw_scenario(pctx.scen_key):
                _wd_turn = int((pctx.session or {}).get("_target_turn") or (int((pctx.session or {}).get("turn_count") or 0) + 1))
                for _wnm, _wrecs in _wd_abrupt_disc:
                    try:
                        db.record_contact_dossier_discoveries(
                            int(pctx.session_id),
                            _wnm,
                            _wrecs,
                            discovered_turn=_wd_turn,
                            primary_character_id=int(pctx.lead_char_pk or pctx.first_char_id or 0),
                            discovery_source="intimacy",
                        )
                    except (sqlite3.Error, ValueError, TypeError) as _wd_disc_err:
                        log.warning("Aftercare limit discovery write failed: %s", _wd_disc_err)
        _clear_intimate_contact_with_refractory(
            pctx,
            p_char,
            prev_climax_on_disengage,
            [partner] if partner else [],
            clear_group_flags=True,
            preserve_warm_stage=preserve_warm,
        )

    # Collect in-person phone acknowledgment names (flushed at end of reduce_physical_intimacy_step so UoW cache stays warm)
    pending_in_person_ts_npcs: list[str] = []
    seen_ts_keys: set[str] = set()
    def _queue_in_person_ts(raw_actor: Any) -> None:
        nm_str = str(raw_actor.get("name") or raw_actor.get("npc_id") or "").strip() if isinstance(raw_actor, dict) else str(raw_actor or "").strip()
        if not nm_str:
            return
        k_low = nm_str.lower()
        if k_low not in seen_ts_keys:
            seen_ts_keys.add(k_low)
            pending_in_person_ts_npcs.append(nm_str)

    for dp in (dps or []):
        _queue_in_person_ts(dp)
    outcome_dps = pctx.outcome.get("dialogue_partners") or ([pctx.outcome["dialogue_partner"]] if pctx.outcome.get("dialogue_partner") else [])
    for odp in outcome_dps:
        if odp:
            _queue_in_person_ts(odp)
    for rel in (pctx.outcome.get("relationship_updates", []) or []):
        if isinstance(rel, dict) and rel.get("npc_name"):
            _queue_in_person_ts(rel["npc_name"])

    partner_switched_clear = False
    if dps and pctx.updated_phys.get("intimate_contact") not in ("none", ""):
        curr_ic = pctx.updated_phys["intimate_contact"].lower()
        if " with " in curr_ic:
            ic_target_raw = curr_ic.split(" with ")[-1].split("(")[0].strip().rstrip(")")
            ic_targets = [x.strip() for x in re.split(r",|\band\b", ic_target_raw) if x.strip()] or ([ic_target_raw] if ic_target_raw else [])
            dp_matches_ic = any(
                dp.lower() in ic_p or ic_p in dp.lower()
                or ((dp.lower().split() or [""])[0] == (ic_p.split() or [""])[0] and len((ic_p.split() or [""])[0]) >= 3)
                for dp in dps
                for ic_p in ic_targets
            )
            if ic_targets and not dp_matches_ic:
                act_text_sw = " ".join(((a.get("label") or "") if isinstance(a, dict) else str(a)).lower() for a in (pctx.actions or []))
                if not any(ic_p in act_text_sw or ((ic_p.split() or [""])[0] in act_text_sw and len((ic_p.split() or [""])[0]) >= 3) for ic_p in ic_targets):
                    _clear_intimate_contact_with_refractory(pctx, p_char, prev_climax_on_disengage, ic_targets, clear_group_flags=False)
                    partner_switched_clear = True

    return p_char, prev_climax_on_disengage, is_disengagement, is_aftercare_act, partner_switched_clear, pending_in_person_ts_npcs


def _resolve_active_turn_refractory_clock(pctx: _PhysicalReductionContext, sess_dict: dict[str, Any]) -> None:
    is_recovered, toast_notice = check_and_resolve_refractory_clock(sess_dict, pctx.updated_phys)
    if is_recovered:
        if toast_notice:
            pctx.outcome["_refractory_recovered_notice"] = toast_notice
        try:
            _clear_party_and_contacts_recovery(pctx, sess_dict, contact_check_kws=("refractory", "satisfied", "spent"))
        except Exception as e:
            log.debug("Could not clear refractory status on clock recovery: %s", e)
    else:
        try:
            in_refr_tick, refr_mins_tick = is_in_refractory_cooldown(sess_dict, pctx.updated_phys)
            if in_refr_tick and refr_mins_tick > 0:
                exc_tick = pctx.updated_phys.get("excitement") or {}
                pl_in_refr_tick = (
                    bool(exc_tick.get("player_in_refractory"))
                    if exc_tick.get("player_in_refractory") is not None
                    else bool((pctx.updated_phys.get("climax_state") or {}).get("player_climaxed", False))
                )
                refr_p_tick = exc_tick.get("refractory_partners") if isinstance(exc_tick.get("refractory_partners"), dict) else {}
                _refresh_party_refractory_countdown(
                    pctx, sess_dict, refr_mins_tick, pl_in_refr_tick, refr_p_tick,
                    nonlead_default_gender="Female", fallback_player_name=True,
                )
                for c_full in (db.get_contacts(pctx.session_id, resolve_relations=False) or [] if pctx.session_id else []):
                    if isinstance(c_full, dict) and c_full.get("name"):
                        c_effs = c_full.get("status_effects") or []
                        c_name_t = c_full.get("name", "")
                        m_k_t = match_actor_key(c_name_t, refr_p_tick) if refr_p_tick else ""
                        if bool(refr_p_tick.get(m_k_t or c_name_t, False)) or any(k in str(s).lower() for s in c_effs for k in ("refractory", "satisfied")):
                            c_id = c_full.get("npc_id") or c_full.get("contact_id") or str(c_name_t).lower().replace(" ", "_")
                            p_gen_t = (c_full.get("appearance") or {}).get("gender") or c_full.get("gender") or "Female"
                            c_effs = _strip_status_effects(c_effs) + [format_partner_recovery_status_tag(refr_mins_tick, p_gen_t)]
                            db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, c_effs)
                            _sync_companion_party_status(pctx, c_name_t, c_effs)
        except Exception as e:
            log.debug("Could not refresh refractory countdown on turn: %s", e)


def _resolve_disengagement_refractory_clock(pctx: _PhysicalReductionContext, prev_climax_on_disengage: dict[str, Any]) -> None:
    sess_for_clock = pctx.session or (db.get_session(pctx.session_id) if pctx.session_id else {}) or {}
    is_recovered, toast_notice = check_and_resolve_refractory_clock(sess_for_clock, pctx.updated_phys)
    if is_recovered:
        if toast_notice:
            pctx.outcome["_refractory_recovered_notice"] = toast_notice
        try:
            _clear_party_and_contacts_recovery(pctx, sess_for_clock, contact_check_kws=_ALL_INTIMATE_STATUS_KWS)
        except Exception as e:
            log.debug("Could not clear refractory status on disengagement recovery: %s", e)
        return

    try:
        in_refr_dis, refr_mins_dis = is_in_refractory_cooldown(sess_for_clock, pctx.updated_phys)
        if in_refr_dis and refr_mins_dis > 0:
            exc_dis = pctx.updated_phys.get("excitement") or {}
            pl_climaxed_dis = (
                bool(exc_dis.get("player_in_refractory"))
                if exc_dis.get("player_in_refractory") is not None
                else bool(prev_climax_on_disengage.get("player_climaxed") or (pctx.updated_phys.get("climax_state") or {}).get("player_climaxed"))
            )
            p_clim_map_dis = {**(prev_climax_on_disengage.get("partner_climaxes") or {}), **(exc_dis.get("refractory_partners") or {})}
            _refresh_party_refractory_countdown(
                pctx, sess_for_clock, refr_mins_dis, pl_climaxed_dis, p_clim_map_dis,
                nonlead_default_gender="Male", fallback_player_name=False,
            )
            for c_full in (db.get_contacts(pctx.session_id, resolve_relations=False) or [] if pctx.session_id else []):
                if isinstance(c_full, dict) and c_full.get("name"):
                    c_effs = c_full.get("status_effects") or []
                    c_name_dis = c_full.get("name", "")
                    m_k_dis = match_actor_key(c_name_dis, p_clim_map_dis) if p_clim_map_dis else ""
                    c_climaxed_dis = bool(p_clim_map_dis.get(m_k_dis or c_name_dis, False))
                    if c_climaxed_dis or any(k in str(s).lower() for s in c_effs for k in ("refractory", "satisfied", "spent")):
                        c_id = c_full.get("npc_id") or c_full.get("contact_id") or str(c_full.get("name")).lower().replace(" ", "_")
                        p_gen = (c_full.get("appearance") or {}).get("gender") or c_full.get("gender") or "Female"
                        c_effs = _strip_status_effects(c_effs) + [format_partner_recovery_status_tag(refr_mins_dis, p_gen)]
                        db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, c_effs)
                    elif any(k in str(s).lower() for s in c_effs for k in _DISENGAGE_AROUSED_KWS):
                        c_id = c_full.get("npc_id") or c_full.get("contact_id") or str(c_full.get("name")).lower().replace(" ", "_")
                        db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, _strip_status_effects(c_effs, _DISENGAGE_AROUSED_KWS))
        else:
            _clear_party_and_contacts_recovery(pctx, sess_for_clock, contact_check_kws=_ALL_INTIMATE_STATUS_KWS, only_party_if_present=True)
    except Exception as e:
        log.debug("Could not update refractory status on disengagement turn: %s", e)


def _pre_infer_milestone_and_resolve_partners(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    act_text: str,
    action_succeeded: bool,
) -> Tuple[List[dict[str, Any]], Optional[dict[str, Any]]]:
    if pctx.updated_phys.get("intimate_contact") in ("none", "", None) and action_succeeded:
        rel_updates_list = pctx.outcome.get("relationship_updates", []) or []
        rel_milestone_npcs = [
            str(r.get("npc_name")).strip()
            for r in rel_updates_list
            if isinstance(r, dict) and r.get("milestone_event") and r.get("npc_name")
        ]
        npc_to_player_act = {
            "oral_receive": "oral give",
            "oral_give": "oral receive",
            "manual_receive": "manual give",
            "manual_give": "manual receive",
            "anal_receive": "anal give",
            "anal_give": "anal receive",
            "anal": "anal give",
            "intercourse": "intercourse",
        }
        for rel in rel_updates_list:
            if isinstance(rel, dict) and rel.get("milestone_event"):
                m_ev = str(rel["milestone_event"]).lower().strip()
                if len(pctx.dps) >= 2 and (
                    len(rel_milestone_npcs) >= 2
                    or sum(1 for d in pctx.dps if d.lower() in act_text or (d.lower().split() or [""])[0] in act_text) >= 2
                ):
                    npc_target = " and ".join(pctx.dps)
                else:
                    npc_target = rel.get("npc_name") or pctx.partner or "partner"
                if not pctx.partner and npc_target != "partner":
                    pctx.partner = pctx.dps[0] if pctx.dps else npc_target
                if m_ev in ("first_kiss", "kiss"):
                    pctx.updated_phys["intimate_contact"] = f"Kissing / embrace with {npc_target}"
                    break
                elif m_ev in ("oral_give", "oral_receive", "intercourse", "manual_give", "manual_receive", "anal_give", "anal_receive", "anal"):
                    ic_act_label = npc_to_player_act.get(m_ev, m_ev.replace("_", " "))
                    pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {npc_target} ({ic_act_label})"
                    break
                elif m_ev in ("cuddle", "cuddling", "embrace", "embracing"):
                    pctx.updated_phys["intimate_contact"] = f"Cuddling / embrace with {npc_target}"
                    break

    all_contacts: List[dict[str, Any]] = []
    if pctx.session_id:
        try:
            all_contacts = db.get_contacts(pctx.session_id, resolve_relations=False) or []
        except Exception:
            all_contacts = []

    partner_contacts: List[dict[str, Any]] = []
    cur_npcs = [n for n in (sess_dict.get("current_npcs") or []) if isinstance(n, dict)]
    for dp_name in (pctx.dps or ([pctx.partner] if pctx.partner else [])):
        if not dp_name:
            continue
        dp_low = dp_name.lower().strip()
        dp_first = (dp_low.split() or [""])[0]
        c_match = next((c for c in all_contacts if c.get("name", "").lower().strip() == dp_low), None)
        if not c_match and len(dp_first) >= 3:
            c_match = next((c for c in all_contacts if (c.get("name", "").lower().strip().split() or [""])[0] == dp_first), None)
        if not c_match:
            c_match = next((n for n in cur_npcs if n.get("name", "").lower().strip() == dp_low), None)
        if not c_match and len(dp_first) >= 3:
            c_match = next((n for n in cur_npcs if (n.get("name", "").lower().strip().split() or [""])[0] == dp_first), None)
        c_match = ({**c_match, "name": dp_name} if c_match.get("name", "").lower().strip() != dp_low else c_match) if c_match else {"name": dp_name}
        partner_contacts.append(c_match)

    partner_contact = partner_contacts[0] if partner_contacts else None
    if not partner_contact and pctx.partner:
        partner_contact = {"name": pctx.partner}
    return partner_contacts, partner_contact


def _extract_action_sub_intent(actions: list[Any] | None) -> str:
    for a in (actions or []):
        if isinstance(a, dict):
            r_int = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), dict) else {}
            sub = str(r_int.get("sub_intent") or a.get("sub_intent") or "").strip().lower()
            if sub:
                return sub
    return ""


def _persist_afterglow_drive_states(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    targets: list[dict[str, Any]],
) -> None:
    if not pctx.session_id:
        return
    curr_day = int((sess_dict or {}).get("current_day") or 1)
    curr_min = int(480 if (sess_dict or {}).get("current_minute") is None else (sess_dict or {}).get("current_minute"))
    block_key = str((sess_dict or {}).get("block_key") or get_time_block_key(curr_min) or "afternoon")
    turn_num = int((sess_dict or {}).get("turn_count") or 0)
    for pc_item in targets:
        if not isinstance(pc_item, dict):
            continue
        raw_id = pc_item.get("npc_id") or pc_item.get("npc_key") or pc_item.get("name") or ""
        nid = db.canon_social_npc_id(str(raw_id))
        if not nid:
            continue
        try:
            cur_ds = db.get_npc_drive_state(pctx.session_id, nid) or {}
            cur_ds["state"] = "afterglow"
            cur_ds["day"] = curr_day
            cur_ds["block_key"] = block_key
            cur_ds["heat"] = min(int(cur_ds.get("heat") or 0), 20)
            db.upsert_npc_drive_state(pctx.session_id, nid, cur_ds, turn_updated=turn_num)
        except sqlite3.Error as exc_err:
            log.debug("Could not persist afterglow drive state for %s: %s", nid, exc_err)


def _enter_s6_aftercare_and_afterglow(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    partner_contacts: list[dict[str, Any]],
    partner_contact: Optional[dict[str, Any]],
) -> None:
    """Transition intimacy_flow to S6 Aftercare and persist partner Afterglow drive states."""
    if isinstance(pctx.updated_phys.get("intimacy_flow"), dict):
        pctx.updated_phys["intimacy_flow"] = transition_intimacy_stage(
            pctx.updated_phys["intimacy_flow"],
            "S6",
        )
    exc = pctx.updated_phys.setdefault("excitement", {})
    if isinstance(exc, dict):
        exc["bar_visible"] = True
        exc["active"] = False
        exc["stage"] = "S6"
        exc["stage_key"] = STAGE_KEY_MAP["S6"]
    if isinstance(pctx.outcome.get("intimate_update"), dict):
        pctx.outcome["intimate_update"]["bar_visible"] = True
        pctx.outcome["intimate_update"]["active"] = False
        pctx.outcome["intimate_update"]["stage"] = "S6"
        pctx.outcome["intimate_update"]["stage_key"] = STAGE_KEY_MAP["S6"]

    _persist_afterglow_drive_states(
        pctx,
        sess_dict,
        partner_contacts or ([partner_contact] if partner_contact else []),
    )


def _apply_aftercare_transition(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    partner_contacts: list[dict[str, Any]],
    partner_contact: Optional[dict[str, Any]],
    player_dict: dict[str, Any],
    is_female_player: bool,
    target_p: str,
) -> None:
    _all_pc_ac = list(partner_contacts or ([partner_contact] if partner_contact else []))
    _pre_pt_targets = {
        str(t).strip().lower()
        for t in ((pctx.pre_intimate_dict or {}).get("partial_aftercare_targets") or [])
        if str(t).strip()
    }
    _flow_ac = pctx.updated_phys.get("intimacy_flow") if isinstance(pctx.updated_phys.get("intimacy_flow"), dict) else {}
    _p_stages_ac = _flow_ac.get("partner_stages") if isinstance(_flow_ac.get("partner_stages"), dict) else {}
    _targeted_pcs = [
        pc for pc in _all_pc_ac
        if isinstance(pc, dict) and str(pc.get("name") or "").strip().lower() in _pre_pt_targets
    ]
    _rem_active_stages = [
        normalize_stage_code(st, default="S0")
        for pk, st in _p_stages_ac.items()
        if str(pk).strip().lower() not in _pre_pt_targets
        and normalize_stage_code(st, default="S0") in ("S1", "S2", "S3", "S4", "S5")
    ]
    _is_partial_ac = bool(
        _targeted_pcs
        and len(_targeted_pcs) < len(_all_pc_ac)
        and _rem_active_stages
    )
    if _is_partial_ac:
        _apply_aftercare_postures_and_contact(
            pctx.updated_phys,
            pctx.player_name,
            _targeted_pcs,
            ", ".join(str(c.get("name") or "").strip() for c in _targeted_pcs if c.get("name")),
            is_partial=True,
        )
        _max_rem_stage = max(
            _rem_active_stages,
            key=lambda s: STAGE_ORDER.get(s, 0),
        )
        _flow_ac["stage"] = _max_rem_stage
        _flow_ac["stage_key"] = STAGE_KEY_MAP.get(_max_rem_stage, _flow_ac.get("stage_key"))
        exc_part = pctx.updated_phys.setdefault("excitement", {})
        if isinstance(exc_part, dict):
            exc_part["active"] = True
            exc_part["bar_visible"] = True
            exc_part["stage"] = _max_rem_stage
            exc_part["stage_key"] = STAGE_KEY_MAP.get(_max_rem_stage, exc_part.get("stage_key"))
        if isinstance(pctx.outcome.get("intimate_update"), dict):
            pctx.outcome["intimate_update"]["active"] = True
            pctx.outcome["intimate_update"]["bar_visible"] = True
            pctx.outcome["intimate_update"]["stage"] = _max_rem_stage
            pctx.outcome["intimate_update"]["stage_key"] = STAGE_KEY_MAP.get(
                _max_rem_stage,
                pctx.outcome["intimate_update"].get("stage_key"),
            )
        _persist_afterglow_drive_states(pctx, sess_dict, _targeted_pcs)
        try:
            was_premature_ac = bool((pctx.updated_phys.get("excitement") or {}).get("premature_finish"))
            unsat_partners_ac = {
                str(x).lower().strip()
                for x in ((pctx.updated_phys.get("excitement") or {}).get("unsatisfied_partners") or [])
                if x
            }
            if (pctx.updated_phys.get("excitement") or {}).get("unsatisfied_partner"):
                unsat_partners_ac.add(str(pctx.updated_phys["excitement"]["unsatisfied_partner"]).lower().strip())
            climax_st_ac = pctx.updated_phys.get("climax_state") or {}
            pl_clim_ac = bool(climax_st_ac.get("player_climaxed", False))
            pt_clim_ac = bool(climax_st_ac.get("partner_climaxed", False))
            pt_map_ac = climax_st_ac.get("partner_climaxes") if isinstance(climax_st_ac.get("partner_climaxes"), dict) else {}
            in_refr, refr_mins = is_in_refractory_cooldown(sess_dict, pctx.updated_phys)
            if not in_refr and (pl_clim_ac or pt_clim_ac):
                p_end_ac = int(player_dict.get("end_") or player_dict.get("endurance") or 10) if isinstance(player_dict, dict) else 10
                in_refr, refr_mins = _ensure_refractory_clock_active(sess_dict, pctx.updated_phys, p_end_ac)
            if in_refr and refr_mins > 0:
                exc_ac = pctx.updated_phys.setdefault("excitement", {})
                for pc_item in _targeted_pcs:
                    if isinstance(pc_item, dict) and pc_item.get("name"):
                        pc_name_ac = str(pc_item.get("name")).strip()
                        pc_name_low_ac = pc_name_ac.lower()
                        if pc_name_low_ac in unsat_partners_ac or (was_premature_ac and not pt_clim_ac):
                            p_did_climax_ac = False
                        elif pt_map_ac:
                            m_k_ac = match_actor_key(pc_name_ac, pt_map_ac)
                            p_did_climax_ac = bool(pt_map_ac.get(m_k_ac or pc_name_ac, False))
                        else:
                            p_did_climax_ac = pt_clim_ac or (not pl_clim_ac and not was_premature_ac)
                        _apply_contact_recovery_status(pctx, pc_item, refr_mins, did_climax=p_did_climax_ac, exc_dict=exc_ac)
        except Exception as e:
            log.debug("Could not apply partial aftercare recovery status: %s", e)
        return

    _apply_aftercare_postures_and_contact(pctx.updated_phys, pctx.player_name, partner_contacts, target_p)
    was_premature_ac = bool((pctx.updated_phys.get("excitement") or {}).get("premature_finish"))
    unsat_partners_ac = {str(x).lower().strip() for x in ((pctx.updated_phys.get("excitement") or {}).get("unsatisfied_partners") or []) if x}
    if (pctx.updated_phys.get("excitement") or {}).get("unsatisfied_partner"):
        unsat_partners_ac.add(str(pctx.updated_phys["excitement"]["unsatisfied_partner"]).lower().strip())
    if "excitement" in pctx.updated_phys and isinstance(pctx.updated_phys["excitement"], dict):
        _clear_active_excitement_flags(pctx.updated_phys, clear_group_flags=False)
    _enter_s6_aftercare_and_afterglow(pctx, sess_dict, partner_contacts, partner_contact)
    try:
        climax_st_ac = pctx.updated_phys.get("climax_state") or {}
        pl_clim_ac = bool(climax_st_ac.get("player_climaxed", False))
        pt_clim_ac = bool(climax_st_ac.get("partner_climaxed", False))
        pt_map_ac = climax_st_ac.get("partner_climaxes") if isinstance(climax_st_ac.get("partner_climaxes"), dict) else {}
        in_refr, refr_mins = is_in_refractory_cooldown(sess_dict, pctx.updated_phys)
        if not in_refr and (pl_clim_ac or pt_clim_ac):
            p_end_ac = int(player_dict.get("end_") or player_dict.get("endurance") or 10) if isinstance(player_dict, dict) else 10
            in_refr, refr_mins = _ensure_refractory_clock_active(sess_dict, pctx.updated_phys, p_end_ac)
        if in_refr and refr_mins > 0:
            exc_ac = pctx.updated_phys.setdefault("excitement", {})
            if exc_ac.get("player_in_refractory") is not None:
                pl_did_climax_ac = bool(exc_ac.get("player_in_refractory")) or pl_clim_ac
            else:
                pl_did_climax_ac = pl_clim_ac or (not pt_clim_ac)
            exc_ac["player_in_refractory"] = pl_did_climax_ac
            p_gender = "Female" if is_female_player else "Male"
            p_refr_tag = format_partner_recovery_status_tag(refr_mins, p_gender)
            _apply_lead_player_refractory_tag(pctx, sess_dict, format_partner_recovery_status_tag(refr_mins, p_gender), should_append=pl_did_climax_ac)

            # Partner recovery tag (e.g. Satisfied [25 min] or Refractory Recovery [25 min])
            for pc_item in (partner_contacts or ([partner_contact] if partner_contact else [])):
                if isinstance(pc_item, dict) and pc_item.get("name"):
                    pc_name_ac = str(pc_item.get("name")).strip()
                    pc_name_low_ac = pc_name_ac.lower()
                    if pc_name_low_ac in unsat_partners_ac or (was_premature_ac and not pt_clim_ac):
                        p_did_climax_ac = False
                    elif pt_map_ac:
                        m_k_ac = match_actor_key(pc_name_ac, pt_map_ac)
                        p_did_climax_ac = bool(pt_map_ac.get(m_k_ac or pc_name_ac, False))
                    else:
                        p_did_climax_ac = pt_clim_ac or (not pl_clim_ac and not was_premature_ac)
                    _apply_contact_recovery_status(pctx, pc_item, refr_mins, did_climax=p_did_climax_ac, exc_dict=exc_ac)
    except Exception as e:
        log.debug("Could not apply aftercare recovery status: %s", e)


def _record_intimacy_dossier_discoveries(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    excitement_res: dict[str, Any],
    partner_contacts: list[dict[str, Any]],
    partner_contact: Optional[dict[str, Any]],
) -> None:
    if not pctx.session_id:
        return
    _src_sess_disc = sess_dict or pctx.session or {}
    _turn_disc = int(
        _src_sess_disc.get("_target_turn")
        or (int(_src_sess_disc.get("turn_count") or 0) + 1)
    )
    _cid_disc = int(pctx.lead_char_pk or pctx.first_char_id or 0)
    def _add_rec(
        bucket: Dict[str, List[Dict[str, str]]],
        seen: set[tuple[str, str]],
        npc_name: str,
        cat: str,
        key: str,
        val: str,
    ) -> None:
        if (npc_name.lower(), key) in seen:
            return
        seen.add((npc_name.lower(), key))
        bucket.setdefault(npc_name, []).append({
            "fact_category": cat,
            "fact_key": key,
            "fact_value": val,
        })

    _t_prefs = excitement_res.get("triggered_body_preferences") or []
    if _t_prefs:
        _by_npc: Dict[str, List[Dict[str, str]]] = {}
        _seen_pairs: set[tuple[str, str]] = set()
        for _tp in _t_prefs:
            if not isinstance(_tp, dict):
                continue
            _npc_id_str = str(_tp.get("npc_name") or pctx.partner or "").strip()
            _fkey = str(_tp.get("fact_key") or "").strip().lower()
            _fval = str(_tp.get("fact_value") or "").strip()
            if _npc_id_str and (_fkey or _fval):
                _add_rec(_by_npc, _seen_pairs, _npc_id_str, "body_pref", _fkey or f"body_pref:{_fval.lower()}", _fval)
        for _npc_id_str, _recs in _by_npc.items():
            try:
                db.record_contact_dossier_discoveries(
                    int(pctx.session_id),
                    _npc_id_str,
                    _recs,
                    discovered_turn=_turn_disc,
                    primary_character_id=_cid_disc,
                    discovery_source="intimacy",
                )
            except (sqlite3.Error, ValueError, TypeError) as _disc_err:
                log.warning("Body preference discovery write failed: %s", _disc_err)

    if not scenario_data.is_nsfw_scenario(pctx.scen_key):
        return

    _int_by_npc: dict[str, list[dict[str, str]]] = {}
    _seen_int_pairs: set[tuple[str, str]] = set()
    for _tid in (excitement_res.get("triggered_intimate_discoveries") or []):
        if not isinstance(_tid, dict):
            continue
        _tnpc = str(_tid.get("npc_name") or pctx.partner or "").strip()
        _tcat = str(_tid.get("fact_category") or "").strip()
        _tkey = str(_tid.get("fact_key") or "").strip().lower()
        _tval = str(_tid.get("fact_value") or "").strip()
        if _tnpc and _tcat and _tval:
            _add_rec(_int_by_npc, _seen_int_pairs, _tnpc, _tcat, _tkey or f"{_tcat}:{_tval.lower()}", _tval)

    # Detect exposed/displaced undergarments on partners (openness requires explicit inquiry/disclosure)
    _actors_u = pctx.updated_phys.get("actors") or {}
    _disp_kws = ("displaced", "disheveled", "removed", "stripped", "pulled aside", "exposed", "bare")
    for _pc_u in (partner_contacts or ([partner_contact] if partner_contact else [])):
        if not isinstance(_pc_u, dict) or not _pc_u.get("name"):
            continue
        _unm = str(_pc_u["name"]).strip()
        _umk = match_actor_key(_unm, _actors_u)
        _ucl = (_actors_u.get(_umk) or {}).get("clothing") if _umk and isinstance(_actors_u.get(_umk), dict) else None
        if not isinstance(_ucl, dict):
            continue
        for _slot_k, _ug_lbl in (("under_top", "bra"), ("under_bottom", "underwear")):
            if any(k in str(_ucl.get(_slot_k) or "").lower() for k in _disp_kws):
                _add_rec(_int_by_npc, _seen_int_pairs, _unm, "undergarment", f"undergarment:{_ug_lbl}", _ug_lbl)

    _newly_unlocked_all: List[Dict[str, str]] = []
    for _tnpc, _irecs in _int_by_npc.items():
        try:
            _prev_rows = db.get_contact_dossier_discoveries(int(pctx.session_id), _cid_disc, _tnpc) or []
            _prev_keys = {str(r.get("fact_key") or "").lower() for r in _prev_rows}
            _fresh = [r for r in _irecs if str(r.get("fact_key") or "").lower() not in _prev_keys]
            if _fresh:
                db.record_contact_dossier_discoveries(
                    int(pctx.session_id),
                    _tnpc,
                    _fresh,
                    discovered_turn=_turn_disc,
                    primary_character_id=_cid_disc,
                    discovery_source="intimacy",
                )
                _newly_unlocked_all.extend(_fresh)
        except (sqlite3.Error, ValueError, TypeError) as _disc_err:
            log.warning("Intimate dossier discovery write failed: %s", _disc_err)
    if _newly_unlocked_all:
        try:
            from mechanics.social.relationships.consequences import build_intimate_discovery_pills

            _sess_lang = str((sess_dict or pctx.session or {}).get("language") or "en")
            _int_pills = build_intimate_discovery_pills(_newly_unlocked_all, lang=_sess_lang)
            if _int_pills:
                pctx.outcome.setdefault("social_feedback_pills", []).extend(_int_pills)
        except Exception:
            pass

    _cf_list = excitement_res.get("curious_fulfilled") or []
    if _cf_list:
        import localization as _loc_cf
        from mechanics.social.conversation import locales as _soc_loc

        _sess_lang_cf = str((sess_dict or pctx.session or {}).get("language") or "en")
        _seen_cf: set[str] = set()
        for _cf in _cf_list:
            if not isinstance(_cf, dict):
                continue
            _cf_pid = str(_cf.get("pref_id") or "").strip()
            _cf_raw = str(_cf.get("label") or _cf_pid).strip()
            _cf_key = _cf_pid or _cf_raw.lower()
            if not _cf_key or _cf_key in _seen_cf:
                continue
            _seen_cf.add(_cf_key)
            _cf_disp = _loc_cf.translate_intimate_preference(_cf_pid, _sess_lang_cf) if _cf_pid else _cf_raw
            _cf_partner = str(_cf.get("partner") or "").strip()
            _cf_detail = f"{_cf_partner} — {_cf_disp}" if _cf_partner else _cf_disp
            pctx.outcome.setdefault("social_feedback_pills", []).append(
                _soc_loc.format_feedback_pill("curious_fulfilled", _cf_detail, lang=_sess_lang_cf)
            )


def _sync_excitement_arousal_statuses(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    excitement_res: Optional[dict[str, Any]],
    partner_contacts: list[dict[str, Any]],
    partner_contact: Optional[dict[str, Any]],
    is_female_player: bool,
    is_genital_act: bool,
) -> None:
    is_stimulating_turn = bool(
        excitement_res
        and excitement_res.get("active", True)
        and (
            excitement_res.get("player_stimulated")
            or excitement_res.get("any_partner_stimulated")
            or excitement_res.get("is_sensual_action")
            or is_genital_act
            or (excitement_res.get("player_delta", 0) > 0)
            or (excitement_res.get("partner_delta", 0) > 0)
        )
        and not excitement_res.get("all_cooled_down")
    )

    party_list = pctx.party or []
    lead_entry = party_list[0] if party_list else None
    lead_c = lead_entry[0] if isinstance(lead_entry, (tuple, list)) else lead_entry
    u_id = _extract_char_uid(lead_entry, sess_dict)
    p_name_low = pctx.player_name.lower().strip()

    if is_stimulating_turn:
        in_refr_p, refr_mins_p = is_in_refractory_cooldown(sess_dict, pctx.updated_phys)
        exc_curr_st = pctx.updated_phys.get("excitement") or {}
        pl_clim_flag = (
            bool(exc_curr_st.get("player_in_refractory"))
            if exc_curr_st.get("player_in_refractory") is not None
            else (bool((pctx.updated_phys.get("climax_state") or {}).get("player_climaxed", False)) or bool(excitement_res and excitement_res.get("player_climaxed")))
        )
        pl_gender_str = "Female" if is_female_player else "Male"
        exc_actors_stim = (pctx.updated_phys.get("excitement") or {}).get("actors") or {}

        # Player is a blank slate: never gains Aroused status (only Refractory Recovery if male spent)
        if u_id:
            try:
                char_record = (
                    lead_c
                    if (
                        isinstance(lead_c, dict)
                        and "status_effects" in lead_c
                        and (not lead_c.get("user_id") or int(lead_c["user_id"]) == int(u_id))
                    )
                    else db.get_character(u_id, session_id=pctx.session_id, include_overrides=False)
                )
                c_effs = _parse_status_effects(char_record.get("status_effects") if char_record else [])
                if in_refr_p and refr_mins_p > 0 and pl_clim_flag:
                    c_effs = _strip_status_effects(c_effs)
                    c_effs.append(format_partner_recovery_status_tag(refr_mins_p, pl_gender_str))
                else:
                    c_effs = _transform_aroused_list(c_effs, None, add_if_missing=False, clean_empty=True)
                db.set_status_effects(u_id, c_effs, session_id=pctx.session_id, character_id=char_record.get("id") if char_record else None)
                if isinstance(lead_c, dict):
                    lead_c["status_effects"] = c_effs
            except Exception as e:
                log.debug("Could not synchronize player status effects: %s", e)

        for co_item in (pctx.outcome.get("character_outcomes") or []):
            if isinstance(co_item, dict) and str(co_item.get("name", "")).lower().strip() == p_name_low:
                co_effs = list(co_item.get("status_effects") or [])
                if in_refr_p and refr_mins_p > 0 and pl_clim_flag:
                    co_effs = _strip_status_effects(co_effs)
                    co_effs.append(format_partner_recovery_status_tag(refr_mins_p, pl_gender_str))
                else:
                    co_effs = _transform_aroused_list(co_effs, None, add_if_missing=False, clean_empty=True)
                co_item["status_effects"] = co_effs

        _sync_partner_contacts_arousal(pctx, partner_contacts, partner_contact, exc_actors_stim, default_turns=0, add_if_missing=False)
    elif excitement_res:
        all_cooled = bool(excitement_res.get("all_cooled_down"))
        exc_actors_map = (pctx.updated_phys.get("excitement") or {}).get("actors") or {}

        # Always clear any stale Aroused tag on the player
        if u_id:
            try:
                char_record = (
                    lead_c
                    if (
                        isinstance(lead_c, dict)
                        and "status_effects" in lead_c
                        and (not lead_c.get("user_id") or int(lead_c["user_id"]) == int(u_id))
                    )
                    else db.get_character(u_id, session_id=pctx.session_id, include_overrides=False)
                )
                c_effs = _transform_aroused_list(
                    _parse_status_effects(char_record.get("status_effects") if char_record else []),
                    None, add_if_missing=False, clean_empty=True,
                )
                db.set_status_effects(u_id, c_effs, session_id=pctx.session_id, character_id=char_record.get("id") if char_record else None)
                if isinstance(lead_c, dict):
                    lead_c["status_effects"] = c_effs
            except Exception as e:
                log.debug("Could not clear player Aroused status: %s", e)

        for co_item in (pctx.outcome.get("character_outcomes") or []):
            if isinstance(co_item, dict) and str(co_item.get("name", "")).lower().strip() == p_name_low:
                co_item["status_effects"] = _transform_aroused_list(list(co_item.get("status_effects") or []), None, add_if_missing=False, clean_empty=True)

        _sync_partner_contacts_arousal(pctx, partner_contacts, partner_contact, exc_actors_map, default_turns=0, add_if_missing=False, all_cooled=all_cooled)
    else:
        # Tick down lingering Aroused [N turns] when excitement engine is inactive
        if u_id:
            try:
                char_record = (
                    lead_c
                    if (
                        isinstance(lead_c, dict)
                        and "status_effects" in lead_c
                        and (not lead_c.get("user_id") or int(lead_c["user_id"]) == int(u_id))
                    )
                    else db.get_character(u_id, session_id=pctx.session_id, include_overrides=False)
                )
                c_effs = _parse_status_effects(char_record.get("status_effects") if char_record else [])
                if any("aroused" in str(s).lower() or "put off" in str(s).lower() for s in c_effs):
                    new_c_effs, next_aroused_t = _tick_aroused_status_list(c_effs)
                    db.set_status_effects(u_id, new_c_effs, session_id=pctx.session_id, character_id=char_record.get("id") if char_record else None)
                    if isinstance(lead_c, dict):
                        lead_c["status_effects"] = new_c_effs
                    _sync_char_outcome_status(pctx.outcome, pctx.player_name, new_c_effs)
                    exc_actors_map = (pctx.updated_phys.get("excitement") or {}).get("actors") or {}
                    p_act_k = match_actor_key(pctx.player_name, exc_actors_map) if pctx.player_name else None
                    if p_act_k and isinstance(exc_actors_map.get(p_act_k), dict):
                        exc_actors_map[p_act_k]["aroused_turns"] = next_aroused_t
            except Exception as e:
                log.debug("Could not tick down inactive Aroused status: %s", e)
        if pctx.session_id:
            try:
                exc_actors_map = (pctx.updated_phys.get("excitement") or {}).get("actors") or {}
                for c_full in (db.get_contacts(pctx.session_id, resolve_relations=False) or []):
                    if isinstance(c_full, dict) and c_full.get("name"):
                        c_effs = list(c_full.get("status_effects") or [])
                        if any("aroused" in str(s).lower() or "put off" in str(s).lower() for s in c_effs):
                            new_npc_effs, next_npc_t = _tick_aroused_status_list(c_effs)
                            c_id = c_full.get("npc_id") or c_full.get("contact_id") or str(c_full.get("name")).lower().replace(" ", "_")
                            db.update_contact_status_effects(pctx.session_id, c_id, pctx.first_char_id, new_npc_effs)
                            _sync_companion_party_status(pctx, c_full.get("name"), new_npc_effs)
                            n_act_k = match_actor_key(c_full.get("name", ""), exc_actors_map)
                            if n_act_k and isinstance(exc_actors_map.get(n_act_k), dict):
                                exc_actors_map[n_act_k]["aroused_turns"] = next_npc_t
            except Exception as e:
                log.debug("Could not tick down inactive NPC Aroused status: %s", e)


def _apply_climax_primacy_and_postures(
    pctx: _PhysicalReductionContext,
    sess_dict: dict[str, Any],
    act_class: dict[str, Any],
    excitement_res: Optional[dict[str, Any]],
    phys_up_dict: dict[str, Any],
    partner_contacts: list[dict[str, Any]],
    partner_contact: Optional[dict[str, Any]],
    player_dict: dict[str, Any],
    is_female_player: bool,
    target_p: str,
    prev_ic: str,
    was_erotic: bool,
    is_erotic: bool,
    is_genital_act: bool,
) -> None:
    if excitement_res:
        has_player_climax = bool(excitement_res.get("player_climaxed"))
        has_partner_climax = bool(excitement_res.get("partner_climaxed"))
    else:
        has_player_climax = bool(phys_up_dict.get("player_climaxed") is True)
        has_partner_climax = bool(phys_up_dict.get("partner_climaxed") is True)

    partner_climaxes_res = (excitement_res.get("partner_climaxes") if excitement_res else None) or {}
    all_partners_climaxed = (
        bool(partner_climaxes_res and all(bool(v) for v in partner_climaxes_res.values()))
        if partner_climaxes_res
        else bool(has_partner_climax)
    )

    target_label = (" and ".join(c.get("name", "") for c in partner_contacts if c.get("name"))) if (partner_contacts and len(partner_contacts) >= 2) else target_p
    _eff_act_type = act_class["act_type"]
    if _eff_act_type in ("", "none", "foreplay_nongenital"):
        _exc_last = str((pctx.updated_phys.get("excitement") or {}).get("last_act") or "").strip().lower()
        if _exc_last not in ("", "none", "foreplay_nongenital"):
            _eff_act_type = _exc_last
    _ongoing_act_label = (
        _eff_act_type.replace("_", " ")
        if _eff_act_type in (
            "oral_give", "oral_receive", "oral_mutual",
            "manual_give", "manual_receive",
            "anal_give", "anal_receive",
        )
        else "intercourse"
    )

    if has_player_climax:
        if is_female_player and not all_partners_climaxed:
            # Female multi-climax while at least one partner is still ongoing: drops to 35% hypersensitive baseline; ongoing rhythm
            pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({_ongoing_act_label} - player reached climax, hypersensitive ongoing)"
            pctx.updated_phys["climax_state"] = {"partner_climaxed": bool(has_partner_climax), "player_climaxed": True}
            if excitement_res and excitement_res.get("partner_climaxes"):
                pctx.updated_phys["climax_state"]["partner_climaxes"] = dict(excitement_res["partner_climaxes"])
            if excitement_res:
                pctx.outcome["intimate_update"]["female_multiorgasmic"] = True
        elif (not is_female_player) and excitement_res and excitement_res.get("premature_finish"):
            # Male anatomy climax: physical penetration ceases, partner unsatisfied (< 100%)
            pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} (player reached climax spent, partner unsatisfied)"
            pctx.updated_phys["climax_state"] = {"partner_climaxed": bool(has_partner_climax), "player_climaxed": True}
            if excitement_res and excitement_res.get("partner_climaxes"):
                pctx.updated_phys["climax_state"]["partner_climaxes"] = dict(excitement_res["partner_climaxes"])
            try:
                p_end_pf = int(player_dict.get("end_") or player_dict.get("endurance") or 10) if isinstance(player_dict, dict) else 10
                in_refr, refr_mins = _ensure_refractory_clock_active(sess_dict, pctx.updated_phys, p_end_pf)
                if in_refr and refr_mins > 0:
                    pctx.updated_phys.setdefault("excitement", {})["player_in_refractory"] = True
                    _apply_lead_player_refractory_tag(pctx, sess_dict, format_refractory_status_tag(refr_mins), strip_kws=_PREMATURE_FINISH_STATUS_KWS)
            except Exception as e:
                log.debug("Could not apply premature finish refractory tag: %s", e)
            if has_partner_climax:
                actors = pctx.updated_phys.get("actors", {})
                partner_climaxes_map = excitement_res.get("partner_climaxes") or {}
                in_refr_pf, refr_mins_pf = is_in_refractory_cooldown(sess_dict, pctx.updated_phys)
                for pc_item in (partner_contacts or ([{"name": target_p}] if target_p else [])):
                    p_name_item = pc_item.get("name", "")
                    if not p_name_item:
                        continue
                    m_key = match_actor_key(p_name_item, actors)
                    p_clim_k = match_actor_key(p_name_item, partner_climaxes_map) if partner_climaxes_map else ""
                    p_clim = bool(partner_climaxes_map.get(p_clim_k or p_name_item, False)) if partner_climaxes_map else has_partner_climax
                    if m_key in actors and p_clim:
                        _sync_partner_climax_aftershock_posture(pctx.player_name, actors, partner_contacts, p_name_item, m_key)
                    if p_clim and in_refr_pf and refr_mins_pf > 0 and isinstance(pc_item, dict):
                        _apply_contact_recovery_status(pctx, pc_item, refr_mins_pf, did_climax=True, ignore_db_errors=True)
        else:
            # Mutual climax or partner was already satisfied -> aftercare
            _apply_aftercare_postures_and_contact(pctx.updated_phys, pctx.player_name, partner_contacts, target_p)
            pctx.updated_phys["climax_state"] = {"partner_climaxed": True, "player_climaxed": True}
            if excitement_res and excitement_res.get("partner_climaxes"):
                pctx.updated_phys["climax_state"]["partner_climaxes"] = dict(excitement_res["partner_climaxes"])
            if "excitement" in pctx.updated_phys:
                _clear_active_excitement_flags(pctx.updated_phys, clear_group_flags=False)
            if all_partners_climaxed:
                _enter_s6_aftercare_and_afterglow(pctx, sess_dict, partner_contacts, partner_contact)
            try:
                p_end_mc = int(player_dict.get("end_") or player_dict.get("endurance") or 10) if isinstance(player_dict, dict) else 10
                in_refr, refr_mins = _ensure_refractory_clock_active(sess_dict, pctx.updated_phys, p_end_mc)
                if in_refr and refr_mins > 0:
                    exc_mc = pctx.updated_phys.setdefault("excitement", {})
                    exc_mc["player_in_refractory"] = True
                    _apply_lead_player_refractory_tag(pctx, sess_dict, format_partner_recovery_status_tag(refr_mins, "Female" if is_female_player else "Male"))
                    for pc_item in (partner_contacts or ([partner_contact] if partner_contact else [])):
                        if isinstance(pc_item, dict) and pc_item.get("name"):
                            pc_name_mc = str(pc_item.get("name")).strip()
                            m_k_mc = match_actor_key(pc_name_mc, partner_climaxes_res) if partner_climaxes_res else ""
                            p_did_clim_mc = bool(partner_climaxes_res.get(m_k_mc or pc_name_mc, True)) if partner_climaxes_res else True
                            _apply_contact_recovery_status(pctx, pc_item, refr_mins, did_climax=p_did_clim_mc, exc_dict=exc_mc)
            except Exception as e:
                log.debug("Could not apply mutual climax recovery status: %s", e)
    elif (was_erotic or is_erotic or is_genital_act) and has_partner_climax and not has_player_climax:
        # Partner reached climax, but player is still going! (Player Climax Primacy)
        pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({_ongoing_act_label} - partner reached climax, ongoing for player)"
        pctx.updated_phys["climax_state"] = {"partner_climaxed": True, "player_climaxed": False}
        if excitement_res and excitement_res.get("partner_climaxes"):
            pctx.updated_phys["climax_state"]["partner_climaxes"] = dict(excitement_res["partner_climaxes"])
        actors = pctx.updated_phys.get("actors", {})
        c_matched = match_actor_key(pctx.player_name, actors) if pctx.player_name else None
        partner_climaxes_map = (excitement_res.get("partner_climaxes") if excitement_res else None) or {}

        for pc_item in (partner_contacts or ([{"name": target_p}] if target_p else [])):
            p_name_item = pc_item.get("name", "")
            if not p_name_item:
                continue
            m_key = match_actor_key(p_name_item, actors)
            p_clim_k = match_actor_key(p_name_item, partner_climaxes_map) if partner_climaxes_map else ""
            p_clim = bool(partner_climaxes_map.get(p_clim_k or p_name_item, False)) if partner_climaxes_map else has_partner_climax
            if m_key in actors:
                if p_clim:
                    _sync_partner_climax_aftershock_posture(pctx.player_name, actors, partner_contacts, p_name_item, m_key)
                elif has_partner_climax or has_player_climax:
                    posture_str = str(actors[m_key].get("posture", "")).lower()
                    if any(k in posture_str for k in ("sleeping", "asleep", "standing", "")):
                        actors[m_key]["posture"] = f"Resting close beside {pctx.player_name} with flushed warmth"
            if p_clim and isinstance(pc_item, dict) and ("status_effects" in pc_item or pc_item.get("contact_id") or pc_item.get("npc_id")):
                p_gen = (pc_item.get("appearance") or {}).get("gender") or pc_item.get("gender") or "Female"
                if str(p_gen).strip().lower() in ("male", "m"):
                    try:
                        sess_for_clock = pctx.session or (db.get_session(pctx.session_id) if pctx.session_id else {}) or {}
                        p_end_mp = (pc_item.get("stats") or {}).get("endurance") or pc_item.get("endurance") or 10
                        in_refr_p, refr_mins_p = _ensure_refractory_clock_active(sess_for_clock, pctx.updated_phys, int(p_end_mp))
                        if in_refr_p and refr_mins_p > 0:
                            exc_mp = pctx.updated_phys.setdefault("excitement", {})
                            exc_mp.setdefault("player_in_refractory", False)
                            _apply_contact_recovery_status(pctx, pc_item, refr_mins_p, did_climax=True, exc_dict=exc_mp)
                    except Exception as e:
                        log.debug("Could not apply unilateral male partner refractory status: %s", e)
        if c_matched and c_matched in actors:
            c_posture_str = str(actors[c_matched].get("posture", "")).lower()
            if any(k in c_posture_str for k in ("sleeping", "asleep", "lying down spent", "resting side by side")):
                act_t = act_class.get("act_type", "")
                posture_map = {
                    "oral_give": f"Kneeling between {target_p}'s thighs, maintaining oral rhythm",
                    "oral_receive": f"Leaning back, receiving oral pleasure from {target_p}",
                    "oral_mutual": f"Engaged intimately with {target_p} in mutual oral rhythm",
                    "manual_give": f"Maintaining manual rhythm with {target_p}",
                    "manual_receive": f"Resting close, receiving manual pleasure from {target_p}",
                }
                if act_t in posture_map:
                    actors[c_matched]["posture"] = posture_map[act_t]
                elif is_female_player and act_t in ("penetrative", "anal_give", "anal_receive"):
                    actors[c_matched]["posture"] = f"Maintaining rhythm with {target_p}"
                else:
                    actors[c_matched]["posture"] = f"Maintaining rhythm inside {target_p}"
    elif was_erotic and not has_player_climax:
        # Ongoing intercourse where neither climaxed this turn
        if pctx.updated_phys.get("intimate_contact") in ("none", "", None) or any(k in str(pctx.updated_phys.get("intimate_contact", "")).lower() for k in ("cuddle", "cuddling", "sleeping", "aftercare", "lying down")):
            pctx.updated_phys["intimate_contact"] = prev_ic
            if isinstance(pctx.current_phys, dict) and pctx.current_phys.get("climax_state"):
                pctx.updated_phys["climax_state"] = dict(pctx.current_phys["climax_state"])


def _apply_non_genital_contact_fallback(
    pctx: _PhysicalReductionContext,
    action_succeeded: bool,
) -> None:
    if pctx.updated_phys.get("intimate_contact") == "none" and pctx.partner and action_succeeded:
        for a in (pctx.actions or []):
            a_label = ((a.get("label") or "") if isinstance(a, dict) else str(a)).lower()
            fb_target = (
                " and ".join(pctx.dps)
                if (
                    len(pctx.dps) >= 2
                    and (
                        "both" in a_label
                        or sum(1 for d in pctx.dps if d.lower() in a_label or (d.lower().split() or [""])[0] in a_label) >= 2
                    )
                )
                else pctx.partner
            )
            if any(k in a_label for k in ("kiss", "kissing", "peck on")):
                pctx.updated_phys["intimate_contact"] = f"Kissing with {fb_target}"
                break
            elif any(k in a_label for k in ("hold hands", "holding hands", "take her hand", "take his hand", "clasps hands", "holding her hand", "holding his hand")):
                pctx.updated_phys["intimate_contact"] = f"Holding hands with {fb_target}"
                break
            elif any(k in a_label for k in ("cuddle", "cuddling", "embrace", "embracing", "hold close", "holding close")):
                pctx.updated_phys["intimate_contact"] = f"Cuddling / embrace with {fb_target}"
                break


_QUOTED_SPEECH_RE = re.compile(r'["“”][^"“”]{0,400}["“”]')


def reconcile_post_narration_intimate_shifts(
    pctx: _PhysicalReductionContext,
    narrative_text: str,
    partner_contacts: list[dict[str, Any]],
    *,
    meta_pose_actors: set[str],
) -> bool:
    """Reconcile proactive partner-initiated act, position, posture, and clothing shifts narrated in prose."""
    if not narrative_text or not str(narrative_text).strip():
        return False
    flow_d = pctx.updated_phys.get("intimacy_flow") if isinstance(pctx.updated_phys.get("intimacy_flow"), dict) else None
    cur_stage = normalize_stage_code(flow_d.get("stage"), default="S0") if flow_d else "S0"
    cur_ic = str(pctx.updated_phys.get("intimate_contact") or "").lower()
    if cur_stage not in ("S2", "S3", "S4", "S5") and not is_erotic_intimate_contact(cur_ic) and not any(
        k in cur_ic for k in ("kiss", "foreplay", "cuddle", "embrace")
    ):
        return False
    stripped_prose = _QUOTED_SPEECH_RE.sub(" ", str(narrative_text))
    if not stripped_prose.strip():
        return False

    exc_d = pctx.updated_phys.setdefault("excitement", {})
    prev_last_act = str(exc_d.get("last_act") or "").strip().lower()
    partner_list = partner_contacts or ([{"name": pctx.partner}] if pctx.partner else [])
    if not partner_list:
        return False

    best_act = ""
    best_partner = ""
    for pc_item in partner_list:
        if not isinstance(pc_item, dict):
            continue
        pn = str(pc_item.get("name") or pctx.partner or "").strip()
        if not pn:
            continue
        cls_nar = classify_intimate_act(
            action_str="",
            intimate_contact_str=cur_ic if is_erotic_intimate_contact(cur_ic) else f"Kissing with {pn}",
            player_name=pctx.player_name,
            partner_name=pn,
            partner_contact=pc_item,
            narrative_str=stripped_prose,
            allow_narrative_promotion=True,
        )
        cand_act = str(cls_nar.get("act_type") or "").strip().lower()
        if cand_act not in ("", "none", "foreplay_nongenital"):
            best_act = cand_act
            best_partner = pn
            break

    if not best_act or best_act == prev_last_act:
        return False

    from mechanics.intimacy.intimate_excitement import determine_clothing_exposure_roles

    exc_d["last_act"] = best_act
    exc_d["active"] = True
    exc_d["bar_visible"] = True
    target_stage = "S5" if best_act in ("penetrative", "anal_give", "anal_receive") else "S4"
    if flow_d is not None and STAGE_ORDER.get(target_stage, 0) > STAGE_ORDER.get(cur_stage, 0):
        flow_d = transition_intimacy_stage(flow_d, target_stage, reason="custom_action")
        pctx.updated_phys["intimacy_flow"] = flow_d
        exc_d["stage"] = flow_d["stage"]
        exc_d["stage_key"] = flow_d["stage_key"]
    elif flow_d is not None:
        exc_d["stage"] = cur_stage
        exc_d["stage_key"] = STAGE_KEY_MAP.get(cur_stage, "foreplay")

    act_label = "intercourse" if best_act == "penetrative" else best_act.replace("_", " ")
    target_label = (" and ".join(c.get("name", "") for c in partner_contacts if c.get("name"))) if len(partner_contacts) >= 2 else (best_partner or pctx.partner or "partner")
    if "partner reached climax" in cur_ic:
        pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({act_label} - partner reached climax, ongoing for player)"
    else:
        pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({act_label})"

    new_pos = resolve_scene_position(
        best_act,
        stripped_prose,
        prev_position=str(pctx.updated_phys.get("scene_position") or ""),
    )
    if new_pos:
        pctx.updated_phys["scene_position"] = new_pos
        if isinstance(pctx.updated_phys.get("intimacy_flow"), dict):
            pctx.updated_phys["intimacy_flow"]["scene_position"] = new_pos
        actors = pctx.updated_phys.get("actors") if isinstance(pctx.updated_phys.get("actors"), dict) else {}
        if actors:
            p_key = find_player_actor_key(actors, party=pctx.party, session_id=pctx.session_id) or match_actor_key(pctx.player_name, actors)
            n_key = match_actor_key(best_partner or pctx.partner, actors)
            sync_actor_postures_from_scene_position(
                pctx.updated_phys,
                new_pos,
                player_key=p_key,
                partner_key=n_key,
                contact_surface=str(pctx.updated_phys.get("contact_surface") or (flow_d or {}).get("contact_surface") or ""),
                respect_meta_actors=meta_pose_actors,
            )

    expose_p, expose_n = determine_clothing_exposure_roles(best_act)
    if not (expose_p or expose_n):
        expose_p, expose_n = (True, True)
    _enforce_intimacy_garment_barriers(
        pctx,
        partner_contacts,
        f"{act_label} {stripped_prose}".strip(),
        include_player=expose_p,
        include_partner=expose_n,
    )
    if isinstance(pctx.outcome.get("intimate_update"), dict):
        pctx.outcome["intimate_update"]["act_type"] = best_act
        pctx.outcome["intimate_update"]["active"] = True
        pctx.outcome["intimate_update"]["bar_visible"] = True
        if isinstance(pctx.updated_phys.get("intimacy_flow"), dict):
            pctx.outcome["intimate_update"]["stage"] = pctx.updated_phys["intimacy_flow"]["stage"]
            pctx.outcome["intimate_update"]["stage_key"] = pctx.updated_phys["intimacy_flow"]["stage_key"]
    return True


def _resolve_active_intimacy_turn(
    pctx: _PhysicalReductionContext,
    p_char: Any,
    is_aftercare_act: bool,
    partner_switched_clear: bool,
) -> None:
    act_text = " ".join(((a.get("label") or "") if isinstance(a, dict) else str(a)).lower() for a in (pctx.actions or []))
    narrative_text = f"{pctx.outcome.get('outcome_narrative', '')} {pctx.outcome.get('next_narrative', '')}"

    prev_ic = "none" if partner_switched_clear else (pctx.current_phys.get("intimate_contact", "none") if isinstance(pctx.current_phys, dict) else "none")
    was_erotic = False if partner_switched_clear else is_erotic_intimate_contact(prev_ic)

    phys_up_dict = pctx.outcome.get("physical_updates") or pctx.outcome.get("physical_state_updates") or {}
    if hasattr(phys_up_dict, "model_dump"):
        phys_up_dict = phys_up_dict.model_dump()
    elif not isinstance(phys_up_dict, dict):
        phys_up_dict = {}

    sess_dict = pctx.session or (db.get_session(pctx.session_id) if pctx.session_id else {}) or {}

    action_succeeded = True
    for a in (pctx.actions or []):
        if isinstance(a, dict):
            if a.get("success") is False or not is_check_success(a.get("check"), default_if_none=True):
                action_succeeded = False
                break

    # Start from verified prior climax_state and resolve refractory clock recovery BEFORE excitement step
    prev_climax_st = {} if partner_switched_clear else ((pctx.current_phys.get("climax_state") if isinstance(pctx.current_phys, dict) else None) or {})
    prev_p_climaxes = prev_climax_st.get("partner_climaxes") if isinstance(prev_climax_st, dict) else None
    pctx.updated_phys["climax_state"] = {
        "partner_climaxed": bool(prev_climax_st.get("partner_climaxed", False)),
        "player_climaxed": bool(prev_climax_st.get("player_climaxed", False)),
        "partner_climaxes": dict(prev_p_climaxes) if isinstance(prev_p_climaxes, dict) else {},
    }
    _resolve_active_turn_refractory_clock(pctx, sess_dict)

    partner_contacts, partner_contact = _pre_infer_milestone_and_resolve_partners(pctx, sess_dict, act_text, action_succeeded)
    curr_ic = pctx.updated_phys.get("intimate_contact", "none")
    is_erotic = is_erotic_intimate_contact(curr_ic)

    player_dict = p_char if isinstance(p_char, dict) else {"name": pctx.player_name}
    p_gender = str(player_dict.get("gender", "Male")).lower()
    is_female_player = "female" in p_gender or "woman" in p_gender

    target_p = pctx.partner or "partner"
    is_aftercare_transition = bool(
        is_aftercare_act
        or any(
            k in act_text
            for k in (
                "in sweet aftercare",
                "in tender aftercare",
                "in aftercare",
                "post-climax warmth",
                "quiet post-climax",
                "wrapped securely in your arms",
                "catch your breath against",
            )
        )
        or (action_succeeded and "promise to make it up to" in act_text)
    )

    act_sub_intent = _extract_action_sub_intent(pctx.actions)
    if act_sub_intent == "slow_down":
        return

    _act_intent_pi = ""
    _act_cat_pi = ""
    _act_dict_pi: Optional[dict[str, Any]] = None
    for _a_pi in (pctx.actions or []):
        if isinstance(_a_pi, dict):
            _ri_pi = _a_pi.get("resolved_intent") if isinstance(_a_pi.get("resolved_intent"), dict) else {}
            _act_intent_pi = str(_ri_pi.get("intent") or _a_pi.get("intent") or "").strip().lower()
            _act_cat_pi = str(_ri_pi.get("category") or _a_pi.get("category") or "").strip().lower()
            _act_dict_pi = _a_pi
            break

    has_flow_pre = isinstance(pctx.updated_phys.get("intimacy_flow"), dict)
    flow_stage_pre = normalize_stage_code(pctx.updated_phys["intimacy_flow"].get("stage"), default="S0") if has_flow_pre else "S0"
    _allow_nar_promo = bool(was_erotic or is_erotic or flow_stage_pre != "S0")

    if any(isinstance(a, dict) and a.get("_aftercare_rejected_by_unsatisfied") for a in (pctx.actions or [])) or (
        isinstance(pctx.pre_intimate_dict, dict) and pctx.pre_intimate_dict.get("aftercare_rejected_by_unsatisfied")
    ):
        return

    if is_aftercare_transition:
        _apply_aftercare_transition(pctx, sess_dict, partner_contacts, partner_contact, player_dict, is_female_player, target_p)
    else:
        act_class = classify_intimate_act(
            action_str=act_text if (was_erotic or is_erotic or action_succeeded) else "",
            intimate_contact_str=curr_ic,
            player_name=pctx.player_name,
            partner_name=pctx.partner,
            partner_contact=partner_contact,
            narrative_str=narrative_text if _allow_nar_promo else "",
            allow_narrative_promotion=_allow_nar_promo,
        )
        if partner_contacts and len(partner_contacts) >= 2 and act_class["act_type"] in ("none", "foreplay_nongenital"):
            for extra_pc in partner_contacts[1:]:
                extra_name = extra_pc.get("name") or ""
                if not extra_name:
                    continue
                extra_class = classify_intimate_act(
                    action_str=act_text if (was_erotic or is_erotic or action_succeeded) else "",
                    intimate_contact_str=curr_ic,
                    player_name=pctx.player_name,
                    partner_name=extra_name,
                    partner_contact=extra_pc,
                    narrative_str=narrative_text if _allow_nar_promo else "",
                    allow_narrative_promotion=_allow_nar_promo,
                )
                if extra_class["act_type"] not in ("none", "foreplay_nongenital"):
                    act_class = extra_class
                    break
                elif act_class["act_type"] == "none" and extra_class["act_type"] != "none":
                    act_class = extra_class

        is_genital_act = (
            act_class["act_type"] not in ("none", "foreplay_nongenital")
            and (was_erotic or is_erotic or action_succeeded)
        )
        has_flow = isinstance(pctx.updated_phys.get("intimacy_flow"), dict)
        flow_stage = normalize_stage_code(pctx.updated_phys["intimacy_flow"].get("stage"), default="S0") if has_flow else "S0"
        _partner_receptive_pi = is_partner_romantically_receptive(partner_contact, action_dict=_act_dict_pi)
        if has_flow and action_succeeded and (
            _allow_nar_promo
            or is_genital_act
            or act_class["act_type"] == "foreplay_nongenital"
            or _act_intent_pi in ("intimate_act", "affection_touch", "romantic_confession")
            or _act_cat_pi in ("flirt_chemistry", "lewd_explicit")
            or act_sub_intent in ("kiss", "foreplay", "flirt", "flirt_chemistry", "romantic_warm")
        ):
            inferred_st = infer_stage_from_action(
                act_class["act_type"],
                act_text,
                act_sub_intent,
                current_stage=flow_stage,
                action_intent=_act_intent_pi,
                action_category=_act_cat_pi,
                partner_receptive=_partner_receptive_pi,
            )
            if STAGE_ORDER.get(inferred_st, 0) > STAGE_ORDER.get(flow_stage, 0):
                pctx.updated_phys["intimacy_flow"] = transition_intimacy_stage(
                    pctx.updated_phys["intimacy_flow"],
                    inferred_st,
                    reason="custom_action",
                )
                flow_stage = pctx.updated_phys["intimacy_flow"]["stage"]

        in_s1_s2_warmup = bool(has_flow and flow_stage in ("S1", "S2") and not is_genital_act)
        prev_exc_dict = pctx.updated_phys.get("excitement") or {}
        prev_exc_active = bool(prev_exc_dict.get("active", False))
        prev_bar_visible = bool(prev_exc_dict.get("bar_visible", False))
        should_run_excitement = (
            was_erotic
            or is_erotic
            or is_genital_act
            or prev_exc_active
            or prev_bar_visible
            or (has_flow and flow_stage in ("S1", "S2", "S3", "S4", "S5"))
        ) and partner_contact

        is_s3_physical_act = bool(
            has_flow
            and flow_stage == "S3"
            and not is_genital_act
            and act_class["act_type"] not in ("none", "")
            and act_sub_intent not in ("ask_partner_desire", "player_yielded", "none", "talk", "small_talk", "slow_down", "aftercare", "redress")
        )
        act_label = "intercourse" if act_class["act_type"] == "penetrative" else act_class["act_type"].replace("_", " ")
        # Invariant 9 (A4): Auto-displace blocking garments when physical genital/chest intimacy succeeds (never in S1-S2)
        if not in_s1_s2_warmup and action_succeeded and (
            is_genital_act
            or any(k in act_text for k in ("suck breast", "fondle breast", "grope breast", "kiss breast", "lick nipple", "suck nipple", "tease nipple"))
        ):
            from mechanics.intimacy.intimate_excitement import determine_clothing_exposure_roles

            barrier_cue = f"{act_label} {act_text}".strip()
            if is_genital_act:
                expose_p, expose_n = determine_clothing_exposure_roles(act_class.get("act_type", ""))
                if not (expose_p or expose_n):
                    expose_p, expose_n = (True, True)
            else:
                expose_p, expose_n = (False, True)
            _enforce_intimacy_garment_barriers(
                pctx,
                partner_contacts,
                barrier_cue,
                include_player=expose_p,
                include_partner=expose_n,
            )
        elif (
            is_s3_physical_act
            and action_succeeded
            and not in_s1_s2_warmup
            and not (isinstance(pctx.pre_intimate_dict, dict) and pctx.pre_intimate_dict.get("newly_displaced_by_actor"))
            and any(k in act_text for k in ("unbutton", "unfasten", "loosen", "undress", "strip", "slip off", "pull off", "take off", "peel off"))
        ):
            from mechanics.intimacy.intimate_excitement import apply_s3_garment_loosening

            actors_s3 = pctx.updated_phys.get("actors") if isinstance(pctx.updated_phys.get("actors"), dict) else {}
            if actors_s3:
                target_names_s3 = [c.get("name") for c in (partner_contacts or []) if isinstance(c, dict) and c.get("name")] or ([pctx.partner] if pctx.partner else [])
                for t_nm_s3 in target_names_s3:
                    t_k_s3 = match_actor_key(t_nm_s3, actors_s3)
                    if t_k_s3 in actors_s3 and isinstance(actors_s3[t_k_s3], dict) and isinstance(actors_s3[t_k_s3].get("clothing"), dict):
                        apply_s3_garment_loosening(actors_s3[t_k_s3]["clothing"])

        prev_ic_low = str(prev_ic).lower()
        if in_s1_s2_warmup:
            pctx.updated_phys["intimate_contact"] = "none"
        elif is_genital_act and (
            pctx.updated_phys.get("intimate_contact") in ("none", "", None)
            or any(k in str(pctx.updated_phys.get("intimate_contact", "")).lower() for k in ("kissing", "cuddling", "holding hands"))
            or (
                pctx.updated_phys.get("intimate_contact") == prev_ic
                and act_label not in prev_ic_low
                and any(
                    old_act in prev_ic_low
                    for old_act in (
                        "oral give", "oral receive", "oral mutual", "mutual oral", "69",
                        "manual give", "manual receive", "anal give", "anal receive", "intercourse",
                    )
                )
            )
        ):
            target_label = (" and ".join(c.get("name", "") for c in partner_contacts if c.get("name"))) if (partner_contacts and len(partner_contacts) >= 2) else target_p
            if "partner reached climax" in prev_ic_low:
                pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({act_label} - partner reached climax, ongoing for player)"
            else:
                pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({act_label})"
            _new_sp_pi = resolve_scene_position(
                act_class["act_type"],
                act_text,
                prev_position=str(pctx.updated_phys.get("scene_position") or ""),
            )
            if _new_sp_pi:
                pctx.updated_phys["scene_position"] = _new_sp_pi
                if isinstance(pctx.updated_phys.get("intimacy_flow"), dict):
                    pctx.updated_phys["intimacy_flow"]["scene_position"] = _new_sp_pi
        elif is_s3_physical_act and action_succeeded and pctx.updated_phys.get("intimate_contact") in ("none", "", None):
            target_label = (" and ".join(c.get("name", "") for c in partner_contacts if c.get("name"))) if (partner_contacts and len(partner_contacts) >= 2) else target_p
            pctx.updated_phys["intimate_contact"] = f"Foreplay with {target_label}"

        _int_check_margin = None
        _int_check_tier = ""
        for _act_m in (pctx.actions or []):
            if not isinstance(_act_m, dict):
                continue
            _mc = _act_m.get("check")
            if isinstance(_mc, dict):
                if _mc.get("tier") and not _int_check_tier:
                    _int_check_tier = str(_mc["tier"]).strip().lower()
                if _mc.get("roll") is not None and _mc.get("requirement") is not None:
                    _int_check_margin = int(_mc["roll"]) - int(_mc["requirement"])
                    break
            elif _mc is not None:
                if getattr(_mc, "tier", None) and not _int_check_tier:
                    _int_check_tier = str(getattr(_mc, "tier")).strip().lower()
                if getattr(_mc, "roll", None) is not None and getattr(_mc, "requirement", None) is not None:
                    _int_check_margin = int(getattr(_mc, "roll")) - int(getattr(_mc, "requirement"))
                    break

        excitement_res = (
            (pctx.outcome.get("_pre_turn_excitement_res") if isinstance(pctx.outcome, dict) else None)
            or pctx.pre_intimate_dict.get("excitement_res")
            or sess_dict.get("_pre_turn_excitement_res")
        )
        if excitement_res is None and should_run_excitement:
            _pl_red_nm = str((player_dict or {}).get("name") or "").strip().lower()
            _active_p_red = {str(pctx.partner or "").strip().lower()}
            for _pc_r in (partner_contacts or []):
                if isinstance(_pc_r, dict) and _pc_r.get("name"):
                    _active_p_red.add(str(_pc_r["name"]).strip().lower())
            _room_npcs_red = (sess_dict or {}).get("npcs_present") or (sess_dict or {}).get("current_npcs") or []
            _red_has_bystanders = any(
                (isinstance(_rn, dict) and str(_rn.get("name") or "").strip().lower() not in _active_p_red and str(_rn.get("name") or "").strip().lower() != _pl_red_nm)
                or (isinstance(_rn, str) and _rn.strip().lower() not in _active_p_red and _rn.strip().lower() != _pl_red_nm)
                for _rn in (_room_npcs_red if isinstance(_room_npcs_red, list) else [])
            )
            _fallback_pref_ids = None
            for _act_pf in (pctx.actions or []):
                if isinstance(_act_pf, dict):
                    _raw_pf = _act_pf.get("pref_ids") or _act_pf.get("choice_pref_ids")
                    if isinstance(_raw_pf, (list, tuple)) and _raw_pf:
                        _fallback_pref_ids = [str(x).strip() for x in _raw_pf if str(x or "").strip()]
                        break
            _solo_mode_fb = bool((pctx.updated_phys.get("excitement") or {}).get("solo_mode"))
            excitement_res = compute_excitement_step(
                physical_state=pctx.updated_phys,
                action_str=act_text,
                player_char=player_dict,
                partner_contact=partner_contact,
                session=sess_dict,
                narrative_str=narrative_text,
                partner_contacts=partner_contacts,
                sub_intent=act_sub_intent or None,
                action_check_margin=_int_check_margin,
                action_succeeded=action_succeeded,
                check_tier=_int_check_tier,
                solo_mode=_solo_mode_fb,
                has_bystanders=_red_has_bystanders,
                scene_position=str(pctx.updated_phys.get("scene_position") or ""),
                choice_pref_ids=_fallback_pref_ids,
                is_round_two=(act_sub_intent == "round_two"),
                is_abrupt_exit=False,
            )

        if excitement_res:
            pctx.outcome["intimate_update"] = excitement_res
            if has_flow and excitement_res.get("stage"):
                res_st = normalize_stage_code(excitement_res["stage"], default=flow_stage)
                res_act_pi = str(excitement_res.get("act_type") or "").strip().lower()
                is_explicit_switch_pi = res_act_pi not in ("", "none", "foreplay_nongenital")
                if res_st != flow_stage and (is_explicit_switch_pi or STAGE_ORDER.get(res_st, 0) > STAGE_ORDER.get(flow_stage, 0)):
                    pctx.updated_phys["intimacy_flow"] = transition_intimacy_stage(
                        pctx.updated_phys["intimacy_flow"],
                        res_st,
                        reason="custom_action" if not is_explicit_switch_pi else "",
                    )
                    flow_stage = pctx.updated_phys["intimacy_flow"]["stage"]
                    in_s1_s2_warmup = bool(flow_stage in ("S1", "S2") and not is_genital_act)
            _ref_aff_map = excitement_res.get("refusal_affinity_deltas")
            if isinstance(_ref_aff_map, dict) and _ref_aff_map and pctx.session_id:
                from mechanics.intimacy.desire_room.lifecycle import is_session_in_desire_room as _is_dr_ref
                if not _is_dr_ref(sess_dict):
                    _ref_contacts_low = {
                        str(c.get("name") or "").strip().lower(): c
                        for c in (partner_contacts or [])
                        if isinstance(c, dict) and c.get("name")
                    }
                    for _rn_aff, _r_delta in _ref_aff_map.items():
                        if _r_delta:
                            _rc_match = _ref_contacts_low.get(str(_rn_aff or "").strip().lower())
                            _rn_id = str((_rc_match or {}).get("npc_id") or _rn_aff)
                            try:
                                db.update_relationship_score(
                                    pctx.session_id,
                                    _rn_id,
                                    int(_r_delta),
                                    character_id=pctx.first_char_id,
                                )
                                pctx.outcome.setdefault("social_feedback_pills", []).append({
                                    "type": "affinity",
                                    "npc": str(_rn_aff),
                                    "delta": int(_r_delta),
                                    "label": f"{_rn_aff}: uncomfortable ({int(_r_delta)})",
                                })
                            except Exception:
                                pass
            _record_intimacy_dossier_discoveries(pctx, sess_dict, excitement_res, partner_contacts, partner_contact)
            if (
                excitement_res.get("act_type") not in ("", "none", "foreplay_nongenital", None)
                and act_class["act_type"] in ("none", "foreplay_nongenital")
                and (was_erotic or is_erotic or action_succeeded)
            ):
                act_class["act_type"] = excitement_res["act_type"]
                is_genital_act = True
                in_s1_s2_warmup = False
                act_label = "intercourse" if act_class["act_type"] == "penetrative" else act_class["act_type"].replace("_", " ")
                # Invariant 9 (A4): Auto-displace blocking garments if excitement_res upgraded act_type
                if action_succeeded:
                    _enforce_intimacy_garment_barriers(pctx, partner_contacts, f"{act_label} {act_text}".strip(), include_player=True)
                if pctx.updated_phys.get("intimate_contact") in ("none", "", None) or any(
                    k in str(pctx.updated_phys.get("intimate_contact", "")).lower() for k in ("kissing", "cuddling", "holding hands")
                ):
                    target_label = (" and ".join(c.get("name", "") for c in partner_contacts if c.get("name"))) if (partner_contacts and len(partner_contacts) >= 2) else target_p
                    pctx.updated_phys["intimate_contact"] = f"Intimate encounter with {target_label} ({act_label})"

            if excitement_res.get("all_cooled_down"):
                pctx.updated_phys["intimate_contact"] = "none"
                if "excitement" in pctx.updated_phys and isinstance(pctx.updated_phys["excitement"], dict):
                    pctx.updated_phys["excitement"]["active"] = False
                    pctx.updated_phys["excitement"]["last_act"] = "none"

        _sync_excitement_arousal_statuses(pctx, sess_dict, excitement_res, partner_contacts, partner_contact, is_female_player, is_genital_act)
        reconcile_post_narration_intimate_shifts(
            pctx,
            narrative_text,
            partner_contacts,
            meta_pose_actors=pctx.meta_pose_actors,
        )
        _apply_climax_primacy_and_postures(
            pctx, sess_dict, act_class, excitement_res, phys_up_dict, partner_contacts, partner_contact,
            player_dict, is_female_player, target_p, prev_ic, was_erotic, is_erotic, is_genital_act,
        )

    post_flow = pctx.updated_phys.get("intimacy_flow")
    post_stage = normalize_stage_code(post_flow.get("stage"), default="S0") if isinstance(post_flow, dict) else "S0"
    _skip_ng_fallback = (
        (isinstance(post_flow, dict) and post_stage in ("S1", "S2", "S6"))
        or act_sub_intent in ("ask_partner_desire", "player_yielded")
    )
    if not _skip_ng_fallback:
        _apply_non_genital_contact_fallback(pctx, action_succeeded)


def reduce_physical_intimacy_step(pctx: _PhysicalReductionContext) -> None:
    """Resolve Step 6 automatic intimate contact inference, excitement, climax primacy, and disengagement."""
    pctx.dps = []
    pctx.partner = ""
    pctx.player_name = "Hero"
    if pctx.is_combat:
        return

    p_char, prev_climax_on_disengage, is_disengagement, is_aftercare_act, partner_switched_clear, pending_in_person_ts_npcs = _resolve_intimacy_actors_and_disengagement(pctx)
    try:
        if not is_disengagement or is_aftercare_act:
            _resolve_active_intimacy_turn(pctx, p_char, is_aftercare_act, partner_switched_clear)
        else:
            _resolve_disengagement_refractory_clock(pctx, prev_climax_on_disengage)
    finally:
        if pending_in_person_ts_npcs:
            if getattr(pctx, "defer_in_person_ts", False):
                pctx.pending_in_person_ts_npcs.extend(pending_in_person_ts_npcs)
            else:
                for _ts_npc in pending_in_person_ts_npcs:
                    db.update_contact_in_person_timestamp(pctx.session_id, _ts_npc)
