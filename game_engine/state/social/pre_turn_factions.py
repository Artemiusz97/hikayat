"""Deterministic pre-turn faction discovery, promotion trials, and hierarchy etiquette resolution.

Belongs here: pre-turn faction endorsements/hostility checks and intent-fair hierarchy etiquette escalation.
Does not belong here: SQLite persistence (`db/`) or commitment/disclosure handling (`pre_turn.py`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

import db

log = logging.getLogger(__name__)


@dataclass
class _PreTurnFactionsResult:
    """Outputs emitted by deterministic pre-turn faction and etiquette resolution."""

    faction_updates: list[dict[str, Any]] = field(default_factory=list)
    faction_promotion_result: str = ""
    directives: list[str] = field(default_factory=list)
    staged_etiquette_strikes: dict[str, int] = field(default_factory=dict)
    staged_clear_the_air_ops: list[dict[str, Any]] = field(default_factory=list)
    forced_dialogue_exit_npcs: list[str] = field(default_factory=list)
    etiquette_breach_turn: bool = False
    etiquette_affinity_deltas: dict[str, int] = field(default_factory=dict)


def resolve_pre_turn_factions_and_etiquette(
    *,
    session: dict[str, Any],
    session_id: int,
    player_char: dict[str, Any],
    player_name: str,
    first_char_id: int,
    norm_actions: list[dict[str, Any]],
    first_action: dict[str, Any],
    act_label: str,
    act_low: str,
    combined_act_low: str,
    is_success: bool,
    primary_target: str,
    affinity_deltas: dict[str, int],
) -> _PreTurnFactionsResult:
    """Resolve pre-turn faction promotions, contact endorsements, direct faction acts, and etiquette strikes."""
    # Deterministic Pre-Turn Faction Discovery, Endorsements, Direct Faction Actions & Promotion Trials
    faction_updates: list[dict[str, Any]] = []
    faction_promotion_result: str = ""
    directives: list[str] = []
    staged_etiquette_strikes: dict[str, int] = {}
    staged_clear_the_air_ops: list[dict[str, Any]] = []
    forced_dialogue_exit_npcs: list[str] = []
    etiquette_breach_turn: bool = False
    etiquette_affinity_deltas: dict[str, int] = {}
    etiquette_faction_updates: list[dict[str, Any]] = []
    if session_id:
        try:
            # 1. Resolve Pending Faction Promotion Trial deterministically from skill check
            pending_promo = session.get("pending_promotion")
            if isinstance(pending_promo, dict) and pending_promo.get("faction_id"):
                from mechanics.combat import is_in_combat
                is_setup_turn = (
                    "initiates promotion trial" in act_low
                    or "faction promotion trial directive" in act_low
                )
                has_trial_check = (
                    first_action.get("check") is not None
                    or str(first_action.get("stat") or "NONE").upper() not in ("NONE", "FREE", "")
                )
                if not is_setup_turn and has_trial_check and not is_in_combat(session):
                    p_fid = str(pending_promo.get("faction_id") or "").strip()
                    p_rank = int(pending_promo.get("target_rank") or 1)
                    p_tmpl = str(pending_promo.get("template") or "guild")
                    from mechanics.social.factions.factions_engine import get_rank_title
                    p_title = get_rank_title(p_tmpl, p_rank)
                    if is_success:
                        faction_promotion_result = "success"
                        directives.append(
                            f"[MANDATORY FACTION PROMOTION COMPLETE]: {player_name} succeeded in the promotion trial for '{p_fid}' and has been promoted to Rank {p_rank} ({p_title})! Narrate the formal recognition and promotion ceremony."
                        )
                    else:
                        faction_promotion_result = "failed"
                        directives.append(
                            f"[FACTION PROMOTION TRIAL FAILED]: {player_name} fell short in the promotion trial for '{p_fid}' (Rank {p_rank}: {p_title}). Narrate why the trial was not passed yet."
                        )

            # 2. Deterministic Faction Discovery & Milestone Endorsements from Contact Interactions
            for npc_name, aff_delta in affinity_deltas.items():
                c_row = db.get_contact(session_id, npc_name, first_char_id, resolve_relations=False) or db.get_contact(session_id, npc_name.lower().replace(" ", "_"), resolve_relations=False)
                if not c_row:
                    continue
                b_info = c_row.get("basic_info") or {}
                c_fac = str(
                    b_info.get("faction")
                    or b_info.get("faction_affiliation")
                    or b_info.get("club")
                    or c_row.get("faction")
                    or ""
                ).strip()
                if not c_fac or c_fac.lower() in ("none", "unaligned", ""):
                    continue
                old_sc = int(c_row.get("relationship_score", c_row.get("score", 0)) or 0)
                new_sc = old_sc + int(aff_delta or 0)
                existing_fac_row = db.get_faction(session_id, c_fac)

                if old_sc < 30 and new_sc >= 30:
                    faction_updates.append({
                        "faction_name": c_fac,
                        "delta_score": 5,
                        "notes": f"Milestone endorsement from {npc_name} (Reached Friend status).",
                        "_pre_turn_resolved": True,
                    })
                    directives.append(
                        f"[STAGE DIRECTION — FACTION ENDORSEMENT]: Reaching Friend status with {npc_name} earned +5 Reputation with '{c_fac}'."
                    )
                elif aff_delta <= -5:
                    faction_updates.append({
                        "faction_name": c_fac,
                        "delta_score": -2,
                        "notes": f"Friction with affiliated member {npc_name}.",
                        "_pre_turn_resolved": True,
                    })
                elif not existing_fac_row:
                    faction_updates.append({
                        "faction_name": c_fac,
                        "delta_score": 0,
                        "notes": f"Introduced via {npc_name}.",
                        "_pre_turn_resolved": True,
                    })

            # 3. Direct Non-Contact Faction Actions (Supportive +3 / Hostile Sabotage -5)
            if combined_act_low:
                known_factions = db.get_factions(session_id) or []
                already_updated_fnames = {str(f.get("faction_name") or "").lower() for f in faction_updates}
                _fac_support_kws = ("help ", "assist ", "defend ", "protect ", "support ", "reinforce ", "aid ", "donate ", "deliver to ", "rescue ")
                _fac_hostile_kws = ("sabotage ", "attack ", "raid ", "steal from ", "rob ", "ambush ", "destroy ", "vandalize ", "betray ", "infiltrate ", "disrupt ")
                for kf in known_factions:
                    kf_name = str(kf.get("name") or "").strip()
                    if not kf_name or kf_name.lower() in already_updated_fnames:
                        continue
                    if kf_name.lower() in combined_act_low:
                        if any(kw in combined_act_low for kw in _fac_hostile_kws):
                            faction_updates.append({
                                "faction_name": kf_name,
                                "delta_score": -5,
                                "notes": f"Direct hostile action against {kf_name}: {act_label[:80]}",
                                "_pre_turn_resolved": True,
                            })
                            already_updated_fnames.add(kf_name.lower())
                            directives.append(
                                f"[STAGE DIRECTION — FACTION HOSTILITY]: {player_name}'s action against '{kf_name}' incurred -5 Reputation."
                            )
                        elif is_success and any(kw in combined_act_low for kw in _fac_support_kws):
                            faction_updates.append({
                                "faction_name": kf_name,
                                "delta_score": 3,
                                "notes": f"Direct support for {kf_name}: {act_label[:80]}",
                                "_pre_turn_resolved": True,
                            })
                            already_updated_fnames.add(kf_name.lower())
                            directives.append(
                                f"[STAGE DIRECTION — FACTION SUPPORT]: {player_name}'s assistance earned +3 Reputation with '{kf_name}'."
                            )
        except Exception as e:
            log.warning("Pre-turn faction resolution error: %s", e)

    # Deterministic Pre-Turn Hierarchy Etiquette Escalation (Intent-Fair: neutral=0, respectful=+1, breach=Strike 1/2)
    # prepare.py already attaches `_etiquette_eval` for each submitted action; DB reads here are lazy and
    # batched so neutral / pre-evaluated turns cost zero queries. Combat turns never evaluate etiquette.
    try:
        from mechanics.social.factions.hierarchy import (
            classify_player_etiquette_intent as _st_classify_etq,
            resolve_deference_protocol as _st_resolve_proto,
        )
        from mechanics.social.relationships.relationships_engine import is_contact_eligible as _st_is_eligible

        _etq_candidates: List[tuple] = []
        if not session.get("nearby_enemies"):
            for _a_etq in norm_actions:
                _ev_pre = _a_etq.get("_etiquette_eval") if isinstance(_a_etq.get("_etiquette_eval"), dict) else None
                if _ev_pre is not None and str(_ev_pre.get("verdict") or "neutral") == "neutral":
                    continue
                _a_lbl = str(_a_etq.get("label") or _a_etq.get("action") or "").strip()
                _tgt_nm_e = str((_ev_pre or {}).get("target_npc") or _a_etq.get("target_npc") or primary_target or "").strip()
                if _tgt_nm_e and (_ev_pre is not None or _a_lbl):
                    _etq_candidates.append((_a_lbl, _ev_pre, _tgt_nm_e))

        _etq_cache: Dict[str, Any] = {}

        def _etq_prime_all() -> None:
            if not session_id:
                _etq_cache.setdefault("factions", list(session.get("_cached_factions") or []))
                _etq_cache.setdefault("lore", [])
                _etq_cache.setdefault("contacts", {})
                return

            def _do_prime() -> None:
                _etq_cache["factions"] = list(session.get("_cached_factions") or (db.get_factions(session_id) or []))
                _etq_cache["lore"] = list((db.get_lorebook(session_id) or {}).get("person") or [])
                _c_map: Dict[str, Dict[str, Any]] = {}
                for _c_r in (db.get_contacts(session_id, character_id=first_char_id, resolve_relations=False, ensure_scene=False) or []):
                    if isinstance(_c_r, dict):
                        for _ck in (_c_r.get("name"), _c_r.get("npc_id")):
                            if _ck:
                                _c_map[str(_ck).strip().lower()] = _c_r
                _etq_cache["contacts"] = _c_map

            if db.is_in_uow():
                _do_prime()
            else:
                with db.ReadUnitOfWork():
                    _do_prime()

        def _etq_data(key: str) -> Any:
            if key not in _etq_cache:
                _etq_prime_all()
            return _etq_cache[key]

        _etq_stage = session.get("pre_turn_stage_npcs") or session.get("current_npcs") or []
        _etq_lang = str(session.get("narration_language") or session.get("language") or "en")
        _etq_day = int(session.get("current_day") or 1)
        _etq_scen = str(session.get("scenario") or "fantasy")
        _etq_strikes_cur = dict(session.get("etiquette_strikes") or {}) if isinstance(session.get("etiquette_strikes"), dict) else {}
        _etq_bumped_keys: Set[str] = set()

        for _a_lbl, _ev_etq, _tgt_nm_e in _etq_candidates:
            _tgt_low_e = _tgt_nm_e.lower()
            _c_row_e = _etq_data("contacts").get(_tgt_low_e) or _etq_data("contacts").get(_tgt_low_e.replace(" ", "_"))
            _st_ent_e = next((n for n in _etq_stage if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == _tgt_low_e), {})
            _lr_ent_e = next((l for l in _etq_data("lore") if isinstance(l, dict) and str(l.get("name", "")).strip().lower() == _tgt_low_e), {})
            _merged_e = dict(_lr_ent_e)
            _merged_e.update(_st_ent_e)
            if isinstance(_c_row_e, dict):
                for _ck_e in ("relationship_score", "track", "basic_info", "gender", "unlocked_traits"):
                    if _c_row_e.get(_ck_e) is not None and not _merged_e.get(_ck_e):
                        _merged_e[_ck_e] = _c_row_e[_ck_e]
            if not _merged_e.get("name"):
                _merged_e["name"] = _tgt_nm_e

            if _ev_etq is None:
                _bys_e = [
                    n for n in _etq_stage
                    if isinstance(n, dict) and n.get("name") and str(n.get("name")).strip().lower() != _tgt_low_e
                ]
                try:
                    from mechanics.social.relationships import relationship_graph as _rg_etq
                    _ties_etq = (_rg_etq.get_ties(session_id, _tgt_low_e.replace(" ", "_")) or []) if session_id else []
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _ties_etq = []
                _proto_st = _st_resolve_proto(
                    player_char,
                    _merged_e,
                    session=session,
                    factions=_etq_data("factions"),
                    relationship=_c_row_e or _merged_e,
                    social_ties=_ties_etq,
                    bystanders=_bys_e,
                    location=str(session.get("current_location") or ""),
                    is_private=not bool(_bys_e),
                    language=_etq_lang,
                    narrative_style=str(session.get("narrative_style") or ""),
                    is_speaker_player=True,
                    is_target_player=False,
                )
                _ev_etq = _st_classify_etq(_a_lbl, _proto_st, language=_etq_lang)

            if not isinstance(_ev_etq, dict):
                continue
            _verdict = str(_ev_etq.get("verdict") or "neutral")
            if _verdict == "neutral":
                continue

            _t_bi = _merged_e.get("basic_info") if isinstance(_merged_e.get("basic_info"), dict) else {}
            _t_role = str(_merged_e.get("role") or _t_bi.get("role") or "")
            _t_srt = str(_merged_e.get("social_role_type") or _t_bi.get("social_role_type") or "")
            _t_eligible = bool(
                _st_is_eligible(name=_merged_e, role=_t_role, scenario=_etq_scen, session_id=session_id, social_role_type=_t_srt)
            )
            _t_fac = str(_t_bi.get("faction") or _t_bi.get("faction_affiliation") or _merged_e.get("faction") or "").strip()
            if not _t_fac and _verdict == "breach":
                for _kf_e in _etq_data("factions"):
                    if not isinstance(_kf_e, dict):
                        continue
                    _fid_e = str(_kf_e.get("faction_id") or "")
                    if _fid_e and _fid_e == str(_t_bi.get("faction_id") or _merged_e.get("faction_id") or ""):
                        _t_fac = str(_kf_e.get("name") or _fid_e)
                        break
                    for _lr_e in (_kf_e.get("leadership_roster") or []):
                        if isinstance(_lr_e, dict) and str(_lr_e.get("name") or "").strip().lower() == _tgt_low_e:
                            _t_fac = str(_kf_e.get("name") or _fid_e)
                            break
                    if _t_fac:
                        break

            if _verdict == "respectful":
                directives.append(
                    f"[PRE-TURN ETIQUETTE GOODWILL]: {_tgt_nm_e} notes {player_name}'s proper respect and formal address, answering with warmer regard."
                )
                if _t_eligible:
                    etiquette_affinity_deltas[_tgt_nm_e] = etiquette_affinity_deltas.get(_tgt_nm_e, 0) + 1
            elif _verdict == "breach":
                etiquette_breach_turn = True
                _s_key_e = f"{_etq_day}:{_tgt_low_e}"
                if _s_key_e in _etq_bumped_keys:
                    # At most one strike per NPC per turn: multiple breaches in one turn never skip the Strike 1 warning.
                    continue
                _etq_bumped_keys.add(_s_key_e)
                _cur_strk = int(staged_etiquette_strikes.get(_s_key_e, _etq_strikes_cur.get(_s_key_e, 0)) or 0) + 1
                _t_tier_e = int(_ev_etq.get("target_tier") or 3)
                if _cur_strk == 1:
                    staged_etiquette_strikes[_s_key_e] = 1
                    _pen_1 = -5 if _t_tier_e >= 5 else -3
                    if _t_eligible:
                        etiquette_affinity_deltas[_tgt_nm_e] = etiquette_affinity_deltas.get(_tgt_nm_e, 0) + _pen_1
                    if _t_fac:
                        etiquette_faction_updates.append({
                            "faction_name": _t_fac,
                            "delta_score": -3,
                            "notes": f"Etiquette breach (Strike 1) toward {_tgt_nm_e}.",
                            "_pre_turn_resolved": True,
                        })
                    directives.append(
                        f"[PRE-TURN ETIQUETTE BREACH — STRIKE 1]: {_tgt_nm_e} visibly bristles at {player_name}'s breach of protocol and delivers a sharp formal reprimand (warning only — keep dialogue open)."
                    )
                else:
                    staged_etiquette_strikes[_s_key_e] = 2
                    if _t_eligible:
                        etiquette_affinity_deltas[_tgt_nm_e] = etiquette_affinity_deltas.get(_tgt_nm_e, 0) - 6
                    if _t_fac:
                        etiquette_faction_updates.append({
                            "faction_name": _t_fac,
                            "delta_score": -5,
                            "notes": f"Repeated etiquette breach (Strike 2) toward {_tgt_nm_e}.",
                            "_pre_turn_resolved": True,
                        })
                    staged_clear_the_air_ops.append({"npc_name": _tgt_nm_e, "reason": "etiquette_breach"})
                    if _tgt_nm_e not in forced_dialogue_exit_npcs:
                        forced_dialogue_exit_npcs.append(_tgt_nm_e)
                    directives.append(
                        f"[PRE-TURN ETIQUETTE BREACH — STRIKE 2 (AUDIENCE TERMINATED)]: {_tgt_nm_e} coldly terminates the audience and dismisses {player_name} from their presence. "
                        f"Transition cleanly back to Open Exploration so the player can later make formal amends via Clear the Air (NEVER kill, arrest-softlock, or fail quests)."
                    )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _etq_pre_err:
        log.debug("Pre-turn etiquette escalation skipped: %s", _etq_pre_err)

    if etiquette_faction_updates:
        faction_updates.extend(etiquette_faction_updates)
    return _PreTurnFactionsResult(
        faction_updates=faction_updates,
        faction_promotion_result=faction_promotion_result,
        directives=directives,
        staged_etiquette_strikes=staged_etiquette_strikes,
        staged_clear_the_air_ops=staged_clear_the_air_ops,
        forced_dialogue_exit_npcs=forced_dialogue_exit_npcs,
        etiquette_breach_turn=etiquette_breach_turn,
        etiquette_affinity_deltas=etiquette_affinity_deltas,
    )
