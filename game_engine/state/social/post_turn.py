"""Post-turn social and milestone reducer orchestrator (`_reduce_social_and_milestones`).

Belongs here: staged pre-turn social commit, epistemic/sandbox resolution, escort/phone/recruitment actions, perspective filtering, and orchestration of contact updates and milestones.
Does not belong here: SQLite schema definitions (`db/`) or pre-turn directive emission (`pre_turn.py`).
"""
from __future__ import annotations

import json
import logging
from typing import Any

import db
import game_engine
from content import namegen, scenario_data
from content.scenario_data import is_mechanic_enabled
from mechanics.social.factions.hierarchy import prune_stale_etiquette_strikes

from ..helpers import get_combined_narrative, is_check_success
from ..reducers import _resolve_current_turn_1based
from . import contact_updates, milestones_ripples
from .helpers import _SocialPostTurnContext, _is_child_npc_for_social

log = logging.getLogger(__name__)


def _commit_staged_pre_turn_social(ctx: _SocialPostTurnContext) -> None:
    """Commit staged pre-turn disclosures, commitment ops, etiquette strikes, and Clear-the-Air gates."""
    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    first_char_id = ctx.first_char_id
    # Commit staged pre-turn social disclosures & commitment operations atomically (D3)
    _pre_social = (outcome.get("_pre_turn_social") if isinstance(outcome, dict) else None) or {}
    if session_id and isinstance(_pre_social, dict):
        for disc in (_pre_social.get("disclosed_appearances") or []):
            if not isinstance(disc, dict):
                continue
            try:
                d_npc_id = str(disc.get("npc_id") or "")
                d_name = str(disc.get("name") or "")
                d_app = disc.get("appearance")
                if d_npc_id and d_name and isinstance(d_app, dict):
                    db.upsert_contact(
                        session_id=session_id,
                        npc_id=d_npc_id,
                        name=d_name,
                        character_id=first_char_id,
                        delta_score=0,
                        appearance=d_app,
                    )
                    db.upsert_contact(
                        session_id=session_id,
                        npc_id=d_npc_id,
                        name=d_name,
                        character_id=0,
                        delta_score=0,
                        appearance=d_app,
                    )
            except Exception as _disc_err:
                log.warning("Failed committing staged disclosure: %s", _disc_err)

        staged_cm_ops = _pre_social.get("staged_commitment_ops") or []
        if staged_cm_ops:
            try:
                from db.sessions.memory import add_commitment
                from mechanics.system.commitments_engine import fulfill_commitment, flake_commitment, create_rendezvous
                for cm_op in staged_cm_ops:
                    if not isinstance(cm_op, dict):
                        continue
                    op_kind = cm_op.get("op")
                    if op_kind == "fulfill":
                        g_uid = int(cm_op.get("gold_deduct_uid") or 0)
                        g_amt = int(cm_op.get("gold_deduct_amount") or 0)
                        if g_uid and g_amt > 0:
                            c_char = db.get_character(g_uid, session_id=session_id) or {}
                            new_g = max(0, int(c_char.get("gold") or 0) - g_amt)
                            db.update_character_fields(g_uid, session_id=session_id, gold=new_g)
                        fulfill_commitment(session_id, int(cm_op["cid"]), current_turn=int(cm_op.get("turn") or 1))
                    elif op_kind == "flake":
                        flake_commitment(
                            session_id,
                            int(cm_op["cid"]),
                            reason=str(cm_op.get("reason") or "broken promise"),
                            current_turn=int(cm_op.get("turn") or 1),
                        )
                    elif op_kind == "create_rendezvous":
                        create_rendezvous(**(cm_op.get("kwargs") or {}))
                    elif op_kind == "add_commitment":
                        add_commitment(**(cm_op.get("kwargs") or {}))
            except Exception as _cm_err:
                log.warning("Failed committing staged commitment ops: %s", _cm_err)

        staged_strikes = _pre_social.get("staged_etiquette_strikes") or {}
        if staged_strikes and isinstance(staged_strikes, dict):
            try:
                # Always merge against the DB row (never a possibly stale in-memory copy, e.g. after a
                # Clear-the-Air reset wrote the DB but not the caller's session dict).
                fresh_s = db.get_session(session_id) or {}
                existing_es = dict(fresh_s.get("etiquette_strikes") or {})
                merged_es = prune_stale_etiquette_strikes(existing_es, staged_strikes)
                db.update_session(session_id, extra={"etiquette_strikes": merged_es or None})
                if isinstance(session, dict):
                    session["etiquette_strikes"] = merged_es
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _es_err:
                log.warning("Failed committing staged etiquette strikes: %s", _es_err)

        staged_cta_ops = _pre_social.get("staged_clear_the_air_ops") or []
        if staged_cta_ops:
            _cta_turn = int(
                (outcome.get("_target_turn") if isinstance(outcome, dict) else 0)
                or (session.get("turn_count") if isinstance(session, dict) else 0)
                or 1
            )
            for cta_op in staged_cta_ops:
                if not isinstance(cta_op, dict) or not cta_op.get("npc_name"):
                    continue
                try:
                    db.set_clear_the_air_gate(
                        session_id,
                        str(cta_op["npc_name"]),
                        reason=str(cta_op.get("reason") or "etiquette_breach"),
                        turn_updated=_cta_turn,
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _cta_err:
                    log.warning("Failed committing staged etiquette Clear-the-Air gate: %s", _cta_err)

        etq_aff_deltas = _pre_social.get("etiquette_affinity_deltas") or {}
        if etq_aff_deltas and isinstance(etq_aff_deltas, dict):
            for _etq_npc, _etq_d in etq_aff_deltas.items():
                if not _etq_npc or not int(_etq_d or 0):
                    continue
                try:
                    db.upsert_contact(
                        session_id=session_id,
                        npc_id=str(_etq_npc).strip().lower().replace(" ", "_"),
                        name=str(_etq_npc).strip(),
                        character_id=first_char_id,
                        delta_score=int(_etq_d),
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as _ead_err:
                    log.debug("Failed applying etiquette affinity delta for %s: %s", _etq_npc, _ead_err)

        staged_cal_gifts = _pre_social.get("staged_calendar_gift_claims") or {}
        if staged_cal_gifts and isinstance(staged_cal_gifts, dict):
            try:
                from mechanics.system.calendar_context import prune_claimed_gift_bonuses
                from mechanics.world.calendar import (
                    normalize_season_length,
                    parse_calendar_state,
                    resolve_calendar_date,
                )

                fresh_meta_cal = db.get_session_meta(session_id) or {}
                fresh_cal_state = parse_calendar_state(fresh_meta_cal.get("calendar_state"))
                cal_curr_day = max(
                    1,
                    int(
                        fresh_meta_cal.get("current_day")
                        or (session.get("current_day") if isinstance(session, dict) else 1)
                        or 1
                    ),
                )
                cal_slen = normalize_season_length(
                    fresh_meta_cal.get("season_length")
                    if "season_length" in fresh_meta_cal
                    else (session.get("season_length") if isinstance(session, dict) else None)
                )
                cal_date_now = resolve_calendar_date(cal_curr_day, season_length=cal_slen, calendar_state=fresh_cal_state)
                pruned_claims = prune_claimed_gift_bonuses(
                    fresh_cal_state.get("claimed_gift_bonuses"),
                    int(cal_date_now["year"]),
                )
                for _ck, _cv in staged_cal_gifts.items():
                    if _ck and isinstance(_cv, dict):
                        pruned_claims[str(_ck)] = dict(_cv)
                fresh_cal_state["claimed_gift_bonuses"] = pruned_claims
                db.update_session(session_id, calendar_state=fresh_cal_state)
                if isinstance(session, dict):
                    session["calendar_state"] = dict(fresh_cal_state)
                    session.setdefault("_turn_claimed_gift_bonuses", {}).update(staged_cal_gifts)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _cg_commit_err:
                log.warning("Failed committing staged calendar gift claims: %s", _cg_commit_err)

        witness_det = _pre_social.get("witness_detection") if isinstance(_pre_social, dict) else None
        eye_mem = witness_det.get("eyewitness_memory") if isinstance(witness_det, dict) else None
        if isinstance(eye_mem, dict) and eye_mem.get("npc_name") and eye_mem.get("memory_fact"):
            try:
                db.add_npc_memory(
                    session_id,
                    str(eye_mem["npc_name"]),
                    turn_index=int(eye_mem.get("turn_index") or 1),
                    memory_fact=str(eye_mem["memory_fact"]),
                    importance=int(eye_mem.get("importance") or 3),
                    emotional_tone=str(eye_mem.get("emotional_tone") or "shocked"),
                    open_thread=str(eye_mem.get("open_thread") or ""),
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _eye_err:
                log.debug("Failed persisting eyewitness memory: %s", _eye_err)



def _commit_overhear_beat(ctx: _SocialPostTurnContext) -> None:
    """Persist last_overhear_turn and mark any overheard epistemic fact player-aware inside the active UoW."""
    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    if not session_id or not isinstance(outcome, dict) or outcome.get("is_fallback"):
        return
    ob = outcome.get("_overhear_beat")
    if not isinstance(ob, dict) or not ob.get("speakers"):
        return
    try:
        combined_nar = get_combined_narrative(outcome).lower()
        speakers_clean = [str(s or "").strip().lower() for s in (ob.get("speakers") or ()) if str(s or "").strip()]
        speaker_hit = False
        for sp in speakers_clean:
            if sp in combined_nar:
                speaker_hit = True
                break
            first_tok = (sp.split() or [""])[0]
            if len(first_tok) >= 3 and first_tok in combined_nar:
                speaker_hit = True
                break
        if not speaker_hit:
            return
        surfaced_fact_key = str(ob.get("surfaced_fact_key") or "").strip()
        source_actor_key = str(ob.get("source_actor_key") or "").strip().lower()
        topic_ok = True
        if surfaced_fact_key:
            _stop = {"the", "and", "for", "with", "that", "this", "from", "about", "into", "over", "their", "have", "been", "were", "was", "are"}
            topic_words = [
                w for w in re.findall(r"[^\W\d_]{4,}", str(ob.get("topic_summary") or "").lower(), flags=re.UNICODE)
                if w not in _stop
            ]
            if topic_words:
                topic_ok = any(w in combined_nar for w in topic_words)
            if not topic_ok:
                return
        target_turn = int(
            outcome.get("_target_turn")
            or (session.get("turn_count") if isinstance(session, dict) else 0)
            or 1
        )
        db.update_session(session_id, extra={"last_overhear_turn": target_turn})
        if isinstance(session, dict):
            session["last_overhear_turn"] = target_turn
        if surfaced_fact_key and topic_ok:
            db.upsert_epistemic_knowledge(
                session_id,
                surfaced_fact_key,
                "player",
                confidence="rumor",
                containment_state="active",
                source_actor_key=source_actor_key,
                acquisition_channel="overheard",
                hop_count=1,
                player_aware=1,
                turn=target_turn,
            )
            if source_actor_key:
                db.upsert_epistemic_knowledge(
                    session_id,
                    surfaced_fact_key,
                    source_actor_key,
                    player_aware=1,
                    turn=target_turn,
                )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _oh_err:
        log.warning("Failed committing ambient overhear beat: %s", _oh_err)


def _commit_epistemic_and_sandbox_actions(ctx: _SocialPostTurnContext) -> None:
    """Resolve staged or inline epistemic containment and D9 social sandbox actions."""
    session_id = ctx.session_id
    session = ctx.session
    party = ctx.party
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    _pre_social = (outcome.get("_pre_turn_social") if isinstance(outcome, dict) else None) or {}
    # Commit staged or inline epistemic containment actions (hush_bribe, confide, deny, proof, etc.)
    _containment_sub_set = {
        "hush_bribe",
        "threaten_silence",
        "confide",
        "deny",
        "present_proof",
        "destroy_proof",
        "discretion_request",
        "use_leverage",
        "warn_target",
    }
    _raw_c_ops = list((_pre_social.get("containment_ops") if isinstance(_pre_social, dict) else None) or [])
    if not _raw_c_ops and actions:
        for _a_c in actions:
            if not isinstance(_a_c, dict):
                continue
            _c_int = str(_a_c.get("intent") or "").strip().lower()
            _c_sub = str(_a_c.get("sub_intent") or "").strip().lower()
            if _c_int == "epistemic_containment" or _c_sub in _containment_sub_set:
                _raw_c_ops.append(_a_c)
    if session_id and _raw_c_ops:
        try:
            from mechanics.social.epistemic.epistemic_engine import resolve_containment_or_epistemic_action
            from mechanics.social.relationships import relationship_graph as _rg_soc
            _c_contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
            _c_turn = int(
                (outcome.get("_target_turn") if isinstance(outcome, dict) else 0)
                or (session.get("turn_count") if isinstance(session, dict) else 0)
                or 1
            )
            _lead_c = (party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party else {})) or {}
            _lead_uid_c = int(_lead_c.get("user_id") or (session.get("host_user_id") if isinstance(session, dict) else 0) or 0)
            for _cop in _raw_c_ops:
                if not isinstance(_cop, dict):
                    continue
                _sub = str(_cop.get("action_subtype") or _cop.get("sub_intent") or "discretion_request").strip().lower()
                _fkey = str(_cop.get("fact_key") or "").strip()
                _tgt_npc = str(_cop.get("target_npc") or _cop.get("target_actor_key") or "").strip()
                _tgt_k = _tgt_npc.lower().replace(" ", "_")
                if not _tgt_k:
                    continue
                _h_gold = max(0, int(_cop.get("hush_gold") or _cop.get("gold_spent") or 0))
                if _sub == "hush_bribe" and _h_gold > 0:
                    _u_id_pay = int(_cop.get("user_id") or _lead_uid_c or 0)
                    _ch_pay = db.get_character(_u_id_pay, session_id=session_id) if _u_id_pay else None
                    _cur_g = int((_ch_pay or {}).get("gold") or 0)
                    if _u_id_pay and _cur_g >= _h_gold:
                        db.update_character_fields(_u_id_pay, gold=_cur_g - _h_gold, session_id=session_id)
                        if isinstance(_lead_c, dict) and int(_lead_c.get("user_id") or 0) == _u_id_pay:
                            _lead_c["gold"] = _cur_g - _h_gold
                _c_ties = _rg_soc.get_ties(session_id, _tgt_k) or []
                _ep_res = resolve_containment_or_epistemic_action(
                    session_id,
                    session if isinstance(session, dict) else {},
                    _sub,
                    _fkey,
                    _tgt_k,
                    _cop.get("check"),
                    _c_turn,
                    alibi_claim=str(_cop.get("alibi_claim") or ""),
                    alibi_witness_key=str(_cop.get("alibi_witness_key") or ""),
                    proof_artifact_ref=str(_cop.get("proof_artifact_ref") or ""),
                    gold_spent=_h_gold,
                    social_ties=_c_ties,
                    contacts=_c_contacts,
                )
                _t_delta = int(_ep_res.get("trust_delta") or 0)
                if _t_delta != 0 and _tgt_npc:
                    db.upsert_contact(
                        session_id=session_id,
                        npc_id=_tgt_k,
                        name=_tgt_npc,
                        character_id=first_char_id,
                        delta_score=_t_delta,
                    )
        except Exception as _ep_err:
            log.warning("Failed committing epistemic containment action: %s", _ep_err)

    # Resolve lone-witness scandal `hush_secret` actions
    if session_id and actions:
        _hush_acts = [
            _ha for _ha in actions
            if isinstance(_ha, dict)
            and (
                str(_ha.get("sub_intent") or "").strip().lower() == "hush_secret"
                or str(_ha.get("topic_id") or "").strip().startswith("utility:hush_secret:")
            )
        ]
        if _hush_acts:
            try:
                from mechanics.phone.gossip_feed import queue_scandal_gossip_post as _queue_sc_gossip
                from mechanics.social.relationships import relationship_graph as _rg_hush
                from mechanics.social.relationships.scandal import (
                    evaluate_witness_scandal_reaction as _eval_w_sc_react,
                    resolve_hush_attempt as _resolve_hush,
                )

                _h_day = max(1, int((session.get("current_day") if isinstance(session, dict) else 1) or 1))
                _h_turn = int(
                    (outcome.get("_target_turn") if isinstance(outcome, dict) else 0)
                    or (session.get("turn_count") if isinstance(session, dict) else 0)
                    or 1
                )
                _h_lang = str((session.get("language") if isinstance(session, dict) else "en") or "en").strip().lower().split("-")[0][:2] or "en"
                _h_loc = str((outcome.get("location") if isinstance(outcome, dict) else "") or (session.get("current_location") if isinstance(session, dict) else "") or "")
                _h_lead_char = (party[0][0] if party and isinstance(party[0], (tuple, list)) else (party[0] if party else {})) or {}
                _h_player_name = str(_h_lead_char.get("name") or "Player").strip() or "Player"
                _h_factions = db.get_factions(int(session_id)) or []
                _h_ties = [dict(r) for r in (db.get_session_active_social_ties(int(session_id)) or [])]

                for _ha in _hush_acts:
                    _w_raw = str(_ha.get("target_npc") or "").strip()
                    _w_key = _rg_hush.canonical_person_key(_w_raw) if _w_raw else ""
                    _p_key_hint = str(_ha.get("scandal_partner_key") or "").strip().lower()
                    if not _p_key_hint and str(_ha.get("topic_id") or "").startswith("utility:hush_secret:"):
                        _p_key_hint = str(_ha["topic_id"]).split("utility:hush_secret:", 1)[1].strip().lower()
                    _chk = _ha.get("check")
                    if isinstance(_chk, dict):
                        _chk_tier = str(_chk.get("tier") or ("success" if _chk.get("succeeded") else "fail"))
                    elif _chk is not None:
                        _chk_tier = str(getattr(_chk, "tier", "") or ("success" if getattr(_chk, "succeeded", False) else "fail"))
                    else:
                        _chk_tier = str(_ha.get("tier") or ("success" if _ha.get("success") else "fail"))

                    _target_tie = None
                    _target_meta: dict = {}
                    _target_partner_k = ""
                    for _tr in _h_ties:
                        if str(_tr.get("visibility") or "").strip().lower() != "witnessed":
                            continue
                        _pa = str(_tr.get("person_a_key") or "").strip().lower()
                        _pb = str(_tr.get("person_b_key") or "").strip().lower()
                        if "player" not in (_pa, _pb):
                            continue
                        _pk = _pb if _pa == "player" else _pa
                        if _p_key_hint and _pk != _p_key_hint:
                            continue
                        _rm = _tr.get("metadata_json")
                        _pm = json.loads(_rm) if isinstance(_rm, str) and _rm.strip() else (_rm if isinstance(_rm, dict) else {})
                        if not str(_pm.get("scandal_type") or "").strip():
                            continue
                        _ws = {str(w).strip().lower() for w in (_pm.get("witnessed_by") or ()) if str(w).strip()}
                        _hs = {str(h).strip().lower() for h in (_pm.get("hushed_by") or ()) if str(h).strip()}
                        if _w_key and _w_key not in (_ws - _hs):
                            continue
                        _target_tie = _tr
                        _target_meta = dict(_pm)
                        _target_partner_k = _pk
                        if not _w_key and (_ws - _hs):
                            _w_key = sorted(_ws - _hs)[0]
                        break
                    if _target_tie is None or not _target_partner_k:
                        continue

                    _h_res = _resolve_hush(
                        _target_meta,
                        _w_key,
                        _chk_tier,
                        current_day=_h_day,
                        current_turn=_h_turn,
                    )
                    _rg_hush.update_tie_scandal_state(
                        int(session_id),
                        "player",
                        _target_partner_k,
                        visibility=_h_res["visibility"],
                        metadata=_h_res["metadata"],
                        turn=_h_turn,
                    )
                    if _h_res["backlash"] and _h_res["exposed"]:
                        _sc_type_h = str(_target_meta.get("scandal_type") or "")
                        _p_ct = db.get_contact(int(session_id), _target_partner_k, first_char_id) or {}
                        _p_disp = str(_p_ct.get("name") or _target_partner_k.replace("_", " ").title()).strip()
                        _w_ct = db.get_contact(int(session_id), _w_key, first_char_id) or {"name": _w_raw or _w_key.replace("_", " ").title()}
                        _w_disp = str(_w_ct.get("name") or _w_raw or _w_key.replace("_", " ").title()).strip()
                        _queue_sc_gossip(
                            int(session_id),
                            _sc_type_h,
                            _h_player_name,
                            _p_disp,
                            _w_disp,
                            _h_loc,
                            language=_h_lang,
                        )
                        _react_h = _eval_w_sc_react(_w_ct, _sc_type_h, "exposed", is_hot=True)
                        _aff_dh = int(_react_h.get("affinity_delta") or 0)
                        if _aff_dh != 0 and _w_disp:
                            db.update_relationship_score(int(session_id), _w_disp, _aff_dh, character_id=first_char_id)
                        _frep_dh = int(_react_h.get("faction_rep_delta") or 0)
                        if _frep_dh != 0 and _h_factions:
                            _pc_fid_h = str(_h_lead_char.get("faction_id") or "").strip().lower()
                            _tf_h = next(
                                (
                                    fr for fr in _h_factions
                                    if str(fr.get("id") or fr.get("faction_id") or "").strip().lower() == _pc_fid_h
                                    or str(fr.get("name") or "").strip().lower() == _pc_fid_h
                                ),
                                _h_factions[0] if _sc_type_h in ("authority_taboo", "rival_faction_taboo") else None,
                            )
                            if isinstance(_tf_h, dict) and _tf_h.get("name"):
                                db.upsert_faction(int(session_id), name=str(_tf_h["name"]), delta_score=_frep_dh)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _hush_err:
                log.warning("Failed resolving hush_secret action: %s", _hush_err)

    # D9 Social Sandbox actions (wingman_matchmake, mediate_feud, stir_rivalry, win_over_partner)
    _sandbox_sub_set = {"wingman_matchmake", "mediate_feud", "stir_rivalry", "win_over_partner"}
    if session_id and actions:
        try:
            from mechanics.social.relationships import relationship_graph as _rg_sb
            from mechanics.world.presence.npc_autonomy import is_npc_romance_shielded as _sb_is_shielded
            _sb_turn = int(
                (outcome.get("_target_turn") if isinstance(outcome, dict) else 0)
                or (session.get("turn_count") if isinstance(session, dict) else 0)
                or 1
            )
            for _sa in actions:
                if not isinstance(_sa, dict):
                    continue
                _sb_sub = str(_sa.get("sub_intent") or "").strip().lower()
                if _sb_sub not in _sandbox_sub_set:
                    continue
                _sb_st = str(_sa.get("stat") or "NONE").upper()
                if not is_check_success(_sa.get("check"), default_if_none=(_sb_st in ("NONE", "FREE"))):
                    continue
                _tgt_raw = str(_sa.get("target_npc") or "").strip()
                _subj_raw = str(_sa.get("subject_npc") or _sa.get("other_npc") or "").strip()
                _tgt_k = _rg_sb.canonical_person_key(_tgt_raw) if _tgt_raw else ""
                _subj_k = _rg_sb.canonical_person_key(_subj_raw) if _subj_raw else ""
                if not _tgt_k or not _subj_k or _tgt_k == _subj_k:
                    continue
                _sb_contacts = ()
                if _sb_sub in ("wingman_matchmake", "win_over_partner"):
                    _sb_contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or ()
                    _sb_scene = (session.get("current_npcs") or []) if isinstance(session, dict) else []
                    _sb_child_hit = False
                    for _cand_nm in (_tgt_raw, _subj_raw):
                        _cand_low = _cand_nm.strip().lower()
                        if not _cand_low:
                            continue
                        _c_hit = next(
                            (
                                c for c in _sb_contacts
                                if isinstance(c, dict)
                                and (
                                    str(c.get("name") or "").strip().lower() == _cand_low
                                    or str(c.get("npc_id") or "").strip().lower() == _cand_low.replace(" ", "_")
                                )
                            ),
                            None,
                        )
                        _s_hit = next(
                            (
                                n for n in _sb_scene
                                if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == _cand_low
                            ),
                            None,
                        )
                        _r_hit = db.get_world_roster_npc(session_id, _cand_nm)
                        if _is_child_npc_for_social(contact=_c_hit, entity=_s_hit, roster_entry=_r_hit, scen_key=scen_key):
                            _sb_child_hit = True
                            break
                    if _sb_child_hit:
                        continue
                _pair_ties = _rg_sb.get_ties(session_id, _tgt_k) or []
                if _sb_sub == "wingman_matchmake":
                    _rg_sb.record_tie_nudge(session_id, _tgt_k, _subj_k, "affection", 0.8, turn=_sb_turn)
                elif _sb_sub == "mediate_feud":
                    _rg_sb.record_tie_nudge(session_id, _tgt_k, _subj_k, "rivalry", -0.8, turn=_sb_turn)
                    _rg_sb.record_tie_nudge(session_id, _tgt_k, _subj_k, "friendship", 0.6, turn=_sb_turn)
                elif _sb_sub == "stir_rivalry":
                    _rg_sb.record_tie_nudge(session_id, _tgt_k, _subj_k, "rivalry", 0.9, turn=_sb_turn)
                elif _sb_sub == "win_over_partner":
                    if _sb_is_shielded(_tgt_k, contacts=_sb_contacts, player_ties=_pair_ties):
                        continue
                    _rg_sb.record_tie_nudge(session_id, _tgt_k, _subj_k, "rivalry", 0.7, turn=_sb_turn)
                    db.upsert_contact(
                        session_id=session_id,
                        npc_id=_tgt_k,
                        name=_tgt_raw,
                        character_id=first_char_id,
                        delta_score=4,
                    )
        except Exception as _sb_err:
            log.warning("Failed committing social sandbox action: %s", _sb_err)



def _process_escorts_phone_and_recruitment(ctx: _SocialPostTurnContext) -> None:
    """Handle social escort dismissal, phone number exchange, and party companion recruitment."""
    from game_engine.core import matches_keyword_boundary

    session_id = ctx.session_id
    session = ctx.session
    party = ctx.party
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    first_char_name = ctx.first_char_name
    # Process Party Companion / Social Escort Recruitment & Dismissal
    from mechanics.narrative.scene.intent import (
        resolve_action_intent,
        IntentCategory,
        is_contact_exchange_action,
    )
    is_combat_scen = is_mechanic_enabled(scen_key, "tactical_combat")
    from mechanics.narrative.scene.intent import is_escort_dismissal_action

    if not is_combat_scen:
        for a in (actions or []):
            a_label = str(a.get("label", ""))
            if is_escort_dismissal_action(a_label):
                curr_party = db.get_session_party_npcs(session_id)
                for p in curr_party:
                    if p.get("role") in ("Companion", "Friend", "Date", "Study Partner", "Classmate"):
                        db.remove_session_party_npc(session_id, p.get("name", ""))

    # Contact Request / Explicit Addition (Phone, Correspondence, Spirit Relay)
    from localization import get_contact_exchange_keywords
    from mechanics.phone import resolve_contact_exchange_mode

    ce_keywords = get_contact_exchange_keywords()
    for a in (actions or []):
        a_label = str(a.get("label", ""))
        a_parsed = resolve_action_intent(a)
        is_contact_req = (
            a_parsed.category == IntentCategory.PHONE_CONTACT_EXCHANGE
            or is_contact_exchange_action(a_label)
            or any(kw in a_label.lower() for kw in ce_keywords)
        )
        if is_contact_req:
            a_check = a.get("check")
            is_success = is_check_success(a_check, default_if_none=False)
            target_npc_name = a.get("target_npc") or a.get("combat_target") or a_parsed.target_entity
            if not target_npc_name:
                curr_npcs = session.get("current_npcs", []) if session else []
                for npc in curr_npcs:
                    n_name = game_engine._get_npc_name(npc)
                    if n_name and n_name.lower() != "none" and n_name.lower() in a_label.lower():
                        target_npc_name = n_name
                        break
            if not target_npc_name:
                from mechanics.world.venues.mobility import get_session_dialogue_partners
                dps = get_session_dialogue_partners(session)
                if dps:
                    target_npc_name = dps[0]

            if target_npc_name and any(
                isinstance(_an, dict)
                and (_an.get("is_anomalous_entity") or _an.get("non_hostile_anomaly"))
                and str(_an.get("name") or "").strip().lower() == str(target_npc_name).strip().lower()
                for _an in (session.get("current_npcs") or [])
            ):
                # Anomalous entities never exchange contact details or join Contacts
                target_npc_name = None

            if target_npc_name:
                ex_turn_num = _resolve_current_turn_1based(session, outcome)
                existing_c = db.get_contact(session_id, target_npc_name, first_char_id)
                wr_c = db.get_world_roster_npc(session_id, target_npc_name, include_legacy_rosters=False)
                if is_success:
                    ce_mode = resolve_contact_exchange_mode(
                        scen_key, partner_record=existing_c or wr_c, session=session
                    )
                    if ce_mode == "spirit_relay":
                        ex_mem = f"{target_npc_name} attuned their Spirit Relay with {first_char_name}."
                    elif ce_mode == "correspondence":
                        ex_mem = f"{target_npc_name} shared correspondence details with {first_char_name} and joined their Contacts."
                    else:
                        ex_mem = f"{target_npc_name} gave {first_char_name} their phone number and exchanged Line contact info."
                    if wr_c:
                        db.record_world_roster_interaction(
                            session_id,
                            wr_c.get("npc_id") or target_npc_name,
                            delta_score=8,
                            met_in_person=True,
                            turn_number=ex_turn_num,
                        )
                        promoted_c = db.promote_world_roster_to_contact(
                            session_id,
                            first_char_id,
                            wr_c.get("name") or target_npc_name,
                            reason="exchanged_contact",
                            has_contact_info=True,
                            turn_number=ex_turn_num,
                            narrative_text=get_combined_narrative(outcome),
                            scenario=scen_key,
                        )
                        ref_c = db.get_contact(session_id, target_npc_name, first_char_id) or promoted_c or existing_c
                        b_info = dict((ref_c or {}).get("basic_info") or {})
                        b_info["contact_added"] = True
                        b_info["is_contact"] = True
                        b_info["exchanged_contact"] = True
                        b_info["met_in_person"] = True
                        b_info["has_contact_info"] = True
                        if ce_mode == "spirit_relay":
                            b_info["spirit_relay_unlocked"] = True
                        b_info.pop("offscreen_ripple_only", None)
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=first_char_id,
                            npc_id=(ref_c or {}).get("npc_id") or target_npc_name,
                            name=(ref_c or {}).get("name") or target_npc_name,
                            basic_info=b_info,
                            delta_score=0,
                            track="platonic",
                            new_general_memory=ex_mem,
                        )
                    else:
                        b_info = dict(existing_c.get("basic_info") or {}) if existing_c else {}
                        b_info["contact_added"] = True
                        b_info["is_contact"] = True
                        b_info["exchanged_contact"] = True
                        b_info["met_in_person"] = True
                        b_info["has_contact_info"] = True
                        if ce_mode == "spirit_relay":
                            b_info["spirit_relay_unlocked"] = True
                        b_info.pop("offscreen_ripple_only", None)
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=first_char_id,
                            npc_id=target_npc_name,
                            name=target_npc_name,
                            basic_info=b_info,
                            delta_score=8,
                            track="platonic",
                            new_general_memory=ex_mem,
                        )
                else:
                    db.set_contact_request_cooldown(session_id, target_npc_name, hours=24, until_next_day=True)
                    if existing_c:
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=first_char_id,
                            npc_id=target_npc_name,
                            name=target_npc_name,
                            delta_score=-1,
                            new_general_memory=f"{target_npc_name} declined to share their contact info with {first_char_name} for now."
                        )
                    elif wr_c:
                        db.record_world_roster_interaction(
                            session_id,
                            wr_c.get("npc_id") or target_npc_name,
                            delta_score=-1,
                            met_in_person=True,
                            turn_number=ex_turn_num,
                        )

    for a in (actions or []):
        a_label = str(a.get("label", ""))
        a_parsed = resolve_action_intent(a)
        is_recruit = is_combat_scen and a_parsed.category == IntentCategory.PARTY_RECRUIT
        if is_recruit:
            a_check = a.get("check")
            is_success = is_check_success(a_check, default_if_none=False)

            # Identify target NPC from label or dialogue_partners or current_npcs
            target_npc_name = None
            curr_npcs = session.get("current_npcs", []) if session else []
            for npc in curr_npcs:
                n_name = game_engine._get_npc_name(npc)
                if n_name and n_name.lower() != "none" and (
                    matches_keyword_boundary(a_label.lower(), n_name.lower())
                    or (a_parsed.target_entity and n_name.lower() == a_parsed.target_entity.lower())
                    or (str(a.get("target_npc", "")).lower().strip() == n_name.lower())
                ):
                    target_npc_name = n_name
                    break
            if not target_npc_name and a_parsed.target_entity:
                target_npc_name = a_parsed.target_entity
            if not target_npc_name:
                from mechanics.world.venues.mobility import get_session_dialogue_partners
                dps = get_session_dialogue_partners(session)
                if dps:
                    target_npc_name = dps[0]

            if target_npc_name:
                # Merchants and active hostile combat enemies cannot be recruited
                lore_ent = next((p for p in db.get_lorebook(session_id).get("person", []) if p.get("name", "").lower() == target_npc_name.lower()), {})
                t_role = str(lore_ent.get("role") or lore_ent.get("occupation") or "").lower()
                if any(m in t_role for m in ("merchant", "shopkeeper", "vendor", "apothecary")):
                    continue
                enemy_list = game_engine.get_active_enemies(session) or []
                if any(game_engine._get_npc_name(e).lower() == target_npc_name.lower() for e in enemy_list if e):
                    continue
                from mechanics.social.relationships.relationships_engine import get_recruitment_cost
                contact_c = db.get_contact(session_id, target_npc_name, first_char_id)
                current_affinity = contact_c.get("relationship_score", 0) if contact_c else 0
                party_level = max(1, party[0][0].get("level", 1)) if (party and party[0]) else 1
                rec_cost = get_recruitment_cost(current_affinity, party_level)

                is_money_recruit = any(kw in a_label.lower() for kw in ("pay", "hire", "gold", "coin", "bribe", "contract", "salary", "wage", "money"))
                user_id = party[0][0]["user_id"] if (party and party[0]) else 0
                lead_cid = party[0][0].get("id") if (party and party[0] and isinstance(party[0][0], dict)) else None
                char_data = (
                    (db.get_character_by_id(lead_cid) if lead_cid else None)
                    or (db.get_character(user_id, session_id=session_id) if user_id else None)
                )
                char_gold = char_data.get("gold", 0) if char_data else 0

                anom_extra_comp: dict = {}
                if scenario_data.is_anomalous_incursions_scenario(scen_key):
                    from mechanics.characters.rosters.agent_roster import evaluate_anomalous_companion_recruitment
                    scene_ent = next(
                        (n for n in curr_npcs if isinstance(n, dict) and game_engine._get_npc_name(n).lower() == target_npc_name.lower()),
                        {},
                    )
                    cand_entity = dict(lore_ent or {})
                    if isinstance(scene_ent, dict):
                        cand_entity.update(scene_ent)
                    if isinstance(contact_c, dict):
                        cand_entity.update(contact_c)
                    cand_entity["name"] = target_npc_name
                    eval_res = evaluate_anomalous_companion_recruitment(
                        session or {"id": session_id, "scenario": scen_key},
                        user_id,
                        cand_entity,
                        current_affinity,
                        party_level,
                    )
                    if not eval_res.get("allowed"):
                        if eval_res.get("is_civilian_blocked"):
                            outcome["_civilian_recruit_blocked_notice"] = eval_res.get("reason")
                        else:
                            outcome["_companion_recruit_blocked_notice"] = eval_res.get("reason")
                            db.set_recruitment_cooldown(session_id, target_npc_name, turns=3)
                        continue
                    rec_cost = int(eval_res.get("cost", 0) or 0)
                    if rec_cost == 0:
                        # Free requisition / Friend standing in Anomalous Incursions succeeds if allowed (or skill check passed)
                        is_money_recruit = False
                        is_success = True
                    else:
                        is_money_recruit = True
                    is_fk_rec = eval_res.get("anomalous_npc_tag") == "folklore_villager"
                    anom_extra_comp = {
                        "anomalous_npc_tag": "folklore_villager" if is_fk_rec else "special_agent",
                        "is_special_agent": not is_fk_rec,
                        "is_folklore_villager": is_fk_rec,
                        "is_beast_companion": bool(eval_res.get("is_beast_companion")),
                        "folklore_village": eval_res.get("folklore_village", ""),
                        "spells": eval_res.get("innate_abilities", []),
                        "agent_tier": eval_res.get("agent_tier", 1),
                        "rank_title": eval_res.get("rank_title", ""),
                        "agent_class": eval_res.get("agent_class", ""),
                        "faction_id": eval_res.get("faction_id", ""),
                        "faction_name": eval_res.get("faction_name", ""),
                        "innate_abilities": eval_res.get("innate_abilities", []),
                        "hp": eval_res.get("hp", 130),
                        "max_hp": eval_res.get("max_hp", 130),
                        "mp": eval_res.get("mp", 60),
                        "max_mp": eval_res.get("max_mp", 60),
                        "level": eval_res.get("level", party_level),
                        "stats": eval_res.get("stats", {}),
                        "weapon_profile": eval_res.get("weapon_profile", {}),
                    }

                can_afford = (char_gold >= rec_cost)
                recruitment_succeeded = can_afford if is_money_recruit else is_success

                if recruitment_succeeded:
                    if is_money_recruit and rec_cost > 0 and user_id:
                        db.apply_hp_mp_delta(user_id, gold_delta=-rec_cost)
                    party_npcs = db.get_session_party_npcs(session_id)
                    if 1 + len(party_npcs) < 4:
                        rec_contact = db.get_contact(session_id, target_npc_name) or {}
                        rec_bi = rec_contact.get("basic_info") if isinstance(rec_contact.get("basic_info"), dict) else {}
                        rec_intrinsic = rec_bi.get("intrinsic_profile") if isinstance(rec_bi.get("intrinsic_profile"), dict) else {}
                        if anom_extra_comp:
                            comp_lvl = int(anom_extra_comp.get("level") or party_level)
                            comp_hp = anom_extra_comp.get("hp") or 100
                            comp_mp = anom_extra_comp.get("mp") or 100
                            comp_max_hp = anom_extra_comp.get("max_hp", comp_hp)
                            comp_max_mp = anom_extra_comp.get("max_mp", comp_mp)
                            non_anom_extra: dict[str, Any] = {}
                        else:
                            from mechanics.attributes import compute_role_vitals, generate_npc_intrinsic_profile

                            comp_lvl = max(1, int(rec_bi.get("level") or rec_intrinsic.get("intrinsic_level") or party_level))
                            if not rec_intrinsic:
                                rec_intrinsic = generate_npc_intrinsic_profile(
                                    str(rec_contact.get("npc_id") or target_npc_name),
                                    world_seed=db.get_session_world_seed(session_id) if session_id else 0,
                                    role=str(rec_bi.get("role") or "Companion"),
                                    scenario=scen_key,
                                    override_level=comp_lvl,
                                )
                            rec_stats = (
                                dict(rec_bi["combat_stats"])
                                if isinstance(rec_bi.get("combat_stats"), dict) and rec_bi["combat_stats"]
                                else dict(rec_intrinsic.get("stats") or {})
                            )
                            calc_chp, calc_cmp = compute_role_vitals(
                                comp_lvl,
                                rec_stats,
                                role_tier="standard",
                                is_mundane=not is_combat_scen,
                            )
                            comp_max_hp = max(1, int(rec_bi.get("max_hp") or calc_chp))
                            comp_hp = comp_max_hp
                            comp_max_mp = 0 if not is_combat_scen else max(0, int(calc_cmp if rec_bi.get("max_mp") is None else rec_bi.get("max_mp")))
                            comp_mp = comp_max_mp
                            non_anom_extra = {
                                "stats": rec_stats,
                                "intrinsic_profile": rec_intrinsic,
                            }
                            if isinstance(rec_bi.get("equipped_items"), dict) and rec_bi["equipped_items"]:
                                non_anom_extra["equipped_items"] = dict(rec_bi["equipped_items"])
                        from mechanics.world.locations import resolve_companion_origin_location
                        origin_loc = resolve_companion_origin_location(session_id, session.get("current_location", "") if session else "", scen_key)
                        
                        lore_ent = next((p for p in db.get_lorebook(session_id).get("person", []) if p.get("name", "").lower() == target_npc_name.lower()), {})
                        role_desc = lore_ent.get("description", "Companion") or "Companion"
                        role_clean = anom_extra_comp.get("agent_class") or "Companion"
                        if not anom_extra_comp.get("agent_class"):
                            if is_combat_scen:
                                for cand in ["Scout", "Warrior", "Mage", "Cleric", "Rogue", "Paladin", "Archer", "Guard", "Scholar", "Alchemist", "Knight", "Assassin", "Mercenary"]:
                                    if cand.lower() in role_desc.lower() or cand.lower() in target_npc_name.lower():
                                        role_clean = cand
                                        break
                            else:
                                role_clean = "Friend"
                            
                        companion_data = {
                            "name": target_npc_name,
                            "role": role_clean,
                            "level": comp_lvl,
                            "hp": comp_hp,
                            "max_hp": comp_max_hp,
                            "mp": comp_mp,
                            "max_mp": comp_max_mp,
                            "status_effects": [],
                            "origin_location": origin_loc,
                            "race": lore_ent.get("race") or "",
                            "appearance": lore_ent.get("appearance_json", {}),
                            "recruited_turn": int((session or {}).get("_target_turn") or db.get_effective_session_turn(session_id)),
                            **non_anom_extra,
                            **anom_extra_comp,
                        }
                        db.add_session_party_npc(session_id, companion_data)
                        try:
                            db.record_npc_social_milestone(
                                session_id,
                                target_npc_name,
                                flag="recruited_party",
                                turn_updated=int((session or {}).get("_target_turn") or db.get_effective_session_turn(session_id)),
                            )
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception as _rec_ms_err:
                            log.debug("Failed recording recruited_party milestone for %s: %s", target_npc_name, _rec_ms_err)
                        
                        new_curr_npcs = [n for n in curr_npcs if (n.get("name", "") if isinstance(n, dict) else str(n)).lower() != target_npc_name.lower()]
                        db.update_session_npcs(session_id, new_curr_npcs)
                        
                        rec_binfo = None
                        if anom_extra_comp.get("anomalous_npc_tag") == "special_agent":
                            rec_binfo = {
                                "anomalous_npc_tag": "special_agent",
                                "is_special_agent": True,
                                "agent_tier": anom_extra_comp.get("agent_tier", 1),
                                "rank_title": anom_extra_comp.get("rank_title", ""),
                                "agent_class": anom_extra_comp.get("agent_class", ""),
                                "faction_id": anom_extra_comp.get("faction_id", ""),
                                "faction": anom_extra_comp.get("faction_name", ""),
                                "innate_abilities": anom_extra_comp.get("innate_abilities", []),
                            }
                        elif anom_extra_comp.get("anomalous_npc_tag") == "folklore_villager":
                            rec_binfo = {
                                "anomalous_npc_tag": "folklore_villager",
                                "is_special_agent": False,
                                "is_folklore_villager": True,
                                "folklore_village": anom_extra_comp.get("folklore_village", ""),
                                "agent_tier": anom_extra_comp.get("agent_tier", 3),
                                "rank_title": anom_extra_comp.get("rank_title", ""),
                                "innate_abilities": anom_extra_comp.get("innate_abilities", []),
                            }
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=first_char_id,
                            npc_id=target_npc_name,
                            name=target_npc_name,
                            basic_info=rec_binfo,
                            delta_score=5,
                            track="platonic"
                        )
                else:
                    if not is_money_recruit:
                        db.set_recruitment_cooldown(session_id, target_npc_name, hours=24, until_next_day=True)
                    else:
                        db.set_recruitment_cooldown(session_id, target_npc_name, turns=3)



def _filter_and_deduplicate_relationship_updates(ctx: _SocialPostTurnContext) -> None:
    """Enforce witness presence, contact eligibility, and multi-token deduplication on `relationship_updates`."""
    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    all_scene_npcs = ctx.all_scene_npcs
    party_names = ctx.party_names
    # Strip any relationship updates for non-eligible NPCs (e.g. teachers/clerks/parents) or invalid names, and filter by witness presence
    import mechanics.social.relationships.relationships_engine as relationships

    # Perspective Filtering: Only NPCs present in this turn can receive relationship updates or memories.
    # Enforce only when we have reliable NPC-presence information from the outcome or session.
    raw_npcs_present = outcome.get("npcs_present")
    if raw_npcs_present is not None:
        # LLM explicitly provided the list — always enforce against this list
        enforce_perspective = True
        present_npc_names = {game_engine._get_npc_name(n).lower() for n in (raw_npcs_present or []) if game_engine._get_npc_name(n)}
    else:
        # Key was omitted by LLM — fall back to session's known current NPCs if available
        session_npcs = (session.get("current_npcs") or []) if session else []
        if session_npcs:
            enforce_perspective = True
            present_npc_names = {game_engine._get_npc_name(n).lower() for n in session_npcs if game_engine._get_npc_name(n)}
        else:
            # No reliable presence data at all — skip enforcement to avoid dropping legitimate updates
            enforce_perspective = False
            present_npc_names = set()
    # Also include freshly spawned new_entities — they are physically present even if not in npcs_present
    for ent in (outcome.get("new_entities") or []):
        if isinstance(ent, dict) and ent.get("type", "person").lower() == "person":
            ent_name = game_engine._get_npc_name(ent)
            if ent_name:
                present_npc_names.add(ent_name.lower())
                
    # CRITICAL: Always include active party companions. The LLM often omits them from npcs_present
    # because it thinks of them as "party" rather than "NPCs". They are always physically present.
    if party_names:
        present_npc_names.update(party_names)



    cleaned_rel_updates = []
    seen_rel_map = {}
    for rel in (outcome.get("relationship_updates") or []):
        if not isinstance(rel, dict):
            continue
        # Clean up malformed or escaped JSON keys in rel dict
        clean_rel = {}
        for k, v in rel.items():
            k_str = str(k).strip()
            if '"' in k_str or len(k_str) > 60:
                continue
            clean_rel[k_str] = v
        rel = clean_rel

        r_name = str(rel.get("npc_name") or rel.get("name") or "").strip()
        if not namegen.is_valid_entity_name(r_name) or namegen.is_collective_entity_name(r_name):
            continue
            
        if enforce_perspective and r_name.lower() not in present_npc_names:
            log.warning(f"Perspective Filter triggered: Dropping relationship update for {r_name} because they were not present in the scene.")
            continue
            
        r_role = rel.get("role", "")
        r_desc = rel.get("description", "")
        r_srt = rel.get("social_role_type", "")
        r_grade = rel.get("grade", "")
        r_age_group = rel.get("age_group", "")
        if not r_role or not r_desc or not r_srt or not r_grade or not r_age_group:
            for npc in (all_scene_npcs or []):
                if isinstance(npc, dict) and str(npc.get("name", "")).strip().lower() == str(r_name).strip().lower():
                    n_bi_rel = npc.get("basic_info") if isinstance(npc.get("basic_info"), dict) else {}
                    r_role = r_role or npc.get("role", "") or n_bi_rel.get("role", "")
                    r_desc = r_desc or npc.get("description", "") or n_bi_rel.get("description", "")
                    r_srt = r_srt or npc.get("social_role_type", "") or n_bi_rel.get("social_role_type", "")
                    r_grade = r_grade or npc.get("grade", "") or n_bi_rel.get("grade", "")
                    r_age_group = r_age_group or npc.get("age_group", "") or n_bi_rel.get("age_group", "")
                    break
        existing_r_c = db.get_contact(session_id, r_name, first_char_id) if session_id else None
        is_r_promoted_parent = bool(
            existing_r_c
            and (
                existing_r_c.get("household_role") in ("father", "mother")
                or (existing_r_c.get("basic_info") or {}).get("is_adult_family")
            )
        )
        if r_name and not is_r_promoted_parent and not relationships.is_contact_eligible(name=r_name, role=r_role, description=r_desc, scenario=scen_key, session_id=session_id, social_role_type=r_srt, grade=r_grade, age_group=r_age_group):
            continue

        r_key = r_name.lower()
        r_first = (r_key.split() or [""])[0]
        r_given = namegen.extract_first_and_last_name(r_name)[0].lower().strip()
        r_tokens = {t for t in (r_first, r_given) if len(t) >= 3 and t not in namegen.NAME_PARTICLES_AND_HONORIFICS}
        matched_k = None
        for k in seen_rel_map:
            if k == r_key:
                matched_k = k
                break
            k_first = (k.split() or [""])[0]
            k_given = namegen.extract_first_and_last_name(k)[0].lower().strip()
            k_tokens = {t for t in (k_first, k_given) if len(t) >= 3 and t not in namegen.NAME_PARTICLES_AND_HONORIFICS}
            if r_tokens & k_tokens:
                matched_k = k
                break

        if matched_k:
            existing = seen_rel_map[matched_k]
            # Merge traits
            for trait in (rel.get("new_traits") or []):
                ex_traits = existing.setdefault("new_traits", [])
                if trait and trait not in ex_traits:
                    ex_traits.append(trait)
            # Merge preferences
            for pref in (rel.get("new_preferences") or []):
                ex_prefs = existing.setdefault("new_preferences", [])
                if pref and pref not in ex_prefs:
                    ex_prefs.append(pref)
            # Merge revealed attributes
            rev_attrs = rel.get("revealed_attributes") or []
            if rev_attrs:
                ex_attrs = existing.setdefault("revealed_attributes", [])
                for a in (rev_attrs if isinstance(rev_attrs, list) else [rev_attrs]):
                    if a and a not in ex_attrs:
                        ex_attrs.append(a)
            # Merge boolean revealed flags
            for k, v in rel.items():
                if str(k).endswith("_revealed") and v is True:
                    existing[k] = True
            # Merge track / milestone / memory
            if rel.get("track") == "romantic":
                existing["track"] = "romantic"
            if rel.get("milestone_event") and not existing.get("milestone_event"):
                existing["milestone_event"] = rel["milestone_event"]
            if rel.get("memory_summary") and not existing.get("memory_summary"):
                existing["memory_summary"] = rel["memory_summary"]
            continue

        seen_rel_map[r_key] = rel
        cleaned_rel_updates.append(rel)
    outcome["relationship_updates"] = cleaned_rel_updates
    ctx.present_npc_names = present_npc_names



def _record_turn_social_milestones(ctx: _SocialPostTurnContext) -> None:
    """Persist milestone_flags_json entries for completed Dates and completed NPC/story quests."""
    session_id = ctx.session_id
    if not session_id:
        return
    outcome = ctx.outcome if isinstance(ctx.outcome, dict) else {}
    turn_num = _resolve_current_turn_1based(ctx.session, outcome)

    # 1. Completed appointments / Dates flagged on outcome
    completed_appts = list(outcome.get("_completed_appointment_npc_ids") or ())
    if completed_appts:
        for raw_appt_npc in completed_appts:
            appt_nm = str(raw_appt_npc or "").strip()
            if not appt_nm:
                continue
            try:
                db.record_npc_social_milestone(session_id, appt_nm, flag="completed_date", turn_updated=turn_num)
                c_appt = db.get_contact(session_id, appt_nm, ctx.first_char_id)
                trk = str((c_appt or {}).get("track") or (c_appt or {}).get("relationship_track") or "").strip().lower()
                if trk in ("romantic", "romance", "dating", "lover", "lovers", "partner", "spouse", "engaged"):
                    db.record_npc_social_milestone(
                        session_id, appt_nm, flag="completed_date_after_confession", turn_updated=turn_num
                    )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _appt_ms_err:
                log.debug("Failed recording completed_date milestone for %s: %s", appt_nm, _appt_ms_err)

    # 2. Completed NPC / story quests
    reward_notices = [
        rn for rn in (outcome.get("_quest_reward_notices") or ())
        if isinstance(rn, dict) and rn.get("claimed", True)
    ]
    pre_q_done = (
        (outcome.get("_pre_turn_quests") or {}).get("completed_quests")
        if isinstance(outcome.get("_pre_turn_quests"), dict)
        else ()
    )
    extra_done_qids = [
        str(q).strip()
        for q in (list(outcome.get("completed_quests") or ()) + list(pre_q_done or ()))
        if str(q or "").strip()
    ]
    if not reward_notices and not extra_done_qids:
        return

    try:
        from game_engine.npcs.cast_planner import _matches_name_boundary

        all_quests = db.get_quests(session_id) or []
        quests_by_id = {
            str(q.get("quest_id") or "").strip(): q
            for q in all_quests
            if isinstance(q, dict) and str(q.get("quest_id") or "").strip()
        }
        contacts = db.get_contacts(session_id, ctx.first_char_id, resolve_relations=False, ensure_scene=False) or []
        candidate_names: list[str] = []
        seen_cand_low: set[str] = set()

        def _add_cand(raw_nm: Any) -> None:
            clean = str(raw_nm or "").strip()
            if not clean:
                return
            low = clean.lower()
            if low not in seen_cand_low:
                seen_cand_low.add(low)
                candidate_names.append(clean)

        for c_row in contacts:
            if isinstance(c_row, dict):
                _add_cand(c_row.get("name"))
        for sn in (ctx.all_scene_npcs or ()):
            _add_cand(sn.get("name") if isinstance(sn, dict) else sn)

        seen_qids: set[str] = set()
        quest_entries: list[dict[str, Any]] = []
        for rn in reward_notices:
            qid = str(rn.get("quest_id") or "").strip()
            if qid:
                seen_qids.add(qid)
            q_row = dict(quests_by_id.get(qid) or {})
            q_row.update({k: v for k, v in rn.items() if v not in (None, "")})
            quest_entries.append(q_row)
        for qid in extra_done_qids:
            if qid in seen_qids:
                continue
            seen_qids.add(qid)
            q_row = quests_by_id.get(qid)
            if isinstance(q_row, dict):
                quest_entries.append(dict(q_row))

        for q_ent in quest_entries:
            q_type_low = str(q_ent.get("quest_type") or "").strip().lower()
            is_story = bool(q_ent.get("is_story_quest") or q_type_low in ("story quest", "main quest", "story", "main"))
            matched_npcs: set[str] = set()
            for field_k in ("client_npc", "giver_name", "quest_giver", "npc_name", "target_npc", "contact_npc", "companion_npc"):
                val = str(q_ent.get(field_k) or "").strip()
                if val:
                    matched_npcs.add(val)
            inv_list = q_ent.get("involved_npcs")
            if isinstance(inv_list, (list, tuple)):
                for item in inv_list:
                    clean_i = str(item or "").strip()
                    if clean_i:
                        matched_npcs.add(clean_i)

            text_parts = [
                str(q_ent.get("title") or ""),
                str(q_ent.get("objective") or ""),
                str(q_ent.get("description") or ""),
            ]
            for so in (q_ent.get("sub_objectives") or ()):
                if isinstance(so, dict):
                    text_parts.append(str(so.get("text") or so.get("title") or ""))
                else:
                    text_parts.append(str(so or ""))
            quest_blob = " ".join(p for p in text_parts if p).strip()
            if quest_blob:
                for cand in candidate_names:
                    if _matches_name_boundary(cand, quest_blob):
                        matched_npcs.add(cand)

            for npc_nm in matched_npcs:
                db.record_npc_social_milestone(session_id, npc_nm, flag="completed_npc_quest", turn_updated=turn_num)
                if is_story:
                    db.record_npc_social_milestone(session_id, npc_nm, flag="completed_story_quest", turn_updated=turn_num)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _q_ms_err:
        log.debug("Failed recording quest completion milestones: %s", _q_ms_err)


def _reduce_social_and_milestones(
    session_id: int,
    session: dict[str, Any],
    party: list[Any],
    outcome: dict[str, Any],
    actions: list[Any],
    scen_key: str,
    items_gained_by_user: dict[str, Any],
    first_char_id: int,
    first_char_name: str,
    *,
    snapshot_db: bool = True,
    deferred_tail_writes: list[Any] | None = None,
) -> None:
    """Extracted Phase 2B Reducer for Relationships, Milestones, and Escorts."""
    from mechanics.intimacy.desire_room import is_session_in_desire_room

    _in_des_social = is_session_in_desire_room(session, session_id=session_id)
    if not _in_des_social:
        db.decrement_recruitment_cooldowns(session_id)
        db.decrement_confession_cooldowns(session_id)
        db.decrement_contact_request_cooldowns(session_id)

    ctx = _SocialPostTurnContext(
        session_id=session_id,
        session=session,
        party=party,
        outcome=outcome,
        actions=actions,
        scen_key=scen_key,
        items_gained_by_user=items_gained_by_user,
        first_char_id=first_char_id,
        first_char_name=first_char_name,
        deferred_tail_writes=deferred_tail_writes,
        narrative_text=(
            str(outcome.get("outcome_narrative", ""))
            + " "
            + str(outcome.get("next_narrative", ""))
            + " "
            + str(outcome.get("narrative", ""))
        ).lower(),
    )

    _commit_staged_pre_turn_social(ctx)
    _commit_epistemic_and_sandbox_actions(ctx)
    _commit_overhear_beat(ctx)
    if not _in_des_social:
        _process_escorts_phone_and_recruitment(ctx)
        contact_updates.track_scene_npcs_and_fallback_affinity(ctx)
    _filter_and_deduplicate_relationship_updates(ctx)
    contact_updates.flush_or_defer_passive_contact_ops(ctx)
    milestones_ripples.extract_player_social_intents(ctx)

    for idx, rel in enumerate(ctx.outcome.get("relationship_updates", []) or []):
        prep = contact_updates.prepare_npc_relationship_update(ctx, idx, rel)
        if prep is not None:
            milestones_ripples.apply_npc_milestones_persistence_and_ripples(ctx, prep)

    if not _in_des_social:
        milestones_ripples.scan_active_contacts_for_milestones(ctx)
        milestones_ripples.check_immediate_secret_affair_discovery(ctx)
        _record_turn_social_milestones(ctx)
    milestones_ripples.finalize_v50_social_turn_state(ctx, snapshot_db=snapshot_db)
