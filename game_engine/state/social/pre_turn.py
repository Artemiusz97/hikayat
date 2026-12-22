"""Deterministic pre-turn social affinity, disclosure, commitment, and witness resolution.

Belongs here: pre-LLM partner affinity calculation, D6 romantic gate, canonical disclosures, commitment resolution, containment/outfit prep, and orchestration.
Does not belong here: post-turn milestone reduction (`post_turn.py`) or SQLite persistence (`db/`).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import db
from content import namegen, scenario_data
from game_engine.text.matching import matches_keyword_boundary

from ..helpers import is_check_success
from ..reducers import _resolve_current_turn_1based
from .helpers import _is_child_npc_for_social, _resolve_player_social_impression_bonus
from .pre_turn_factions import resolve_pre_turn_factions_and_etiquette

log = logging.getLogger(__name__)


def _resolve_partner_affinity_and_disclosures(
    *,
    session: dict[str, Any],
    session_id: int,
    party: list[Any] | None,
    player_name: str,
    first_char_id: int,
    norm_actions: list[dict[str, Any]],
    first_action: dict[str, Any],
    sess_dps: list[str],
    primary_target: str,
    explicit_action_targets: set[str],
    persist_db: bool,
    affinity_deltas: dict[str, int],
    directives: list[str],
    revealed_attributes: list[str],
    disclosed_appearances: list[dict[str, Any]],
    calculate_social_affinity_delta: Any,
    is_romantic_confession_intent: Any,
    staged_calendar_gift_claims: dict[str, Any] | None = None,
) -> None:
    """Compute per-partner deterministic affinity deltas, D6 gates, and canonical disclosures."""
    _cached_social_seasonal_ctx: dict[str, Any] | None = None
    _loaded_social_seasonal_ctx = False
    _cached_player_inv_pre: list[Any] | None = None
    _loaded_player_inv_pre = False
    for npc_name in sess_dps:
        scen_str_soc = str(session.get("scenario") or "fantasy")
        try:
            from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory
            from mechanics.social.relationships.relationships_engine import get_scenario_recruitment_phrasing
            for a_chk in norm_actions:
                lbl_chk = str(a_chk.get("label") or a_chk.get("action") or "")
                cls_chk = classify_action_intent(lbl_chk)
                is_rec_attempt = (
                    a_chk.get("intent") == "party_recruit"
                    or cls_chk.category == IntentCategory.PARTY_RECRUIT
                    or any(
                        k in lbl_chk.lower()
                        for k in (
                            "join my party", "join your party", "join our party", "join the party",
                            "permanent companion", "recruit into", "come fight with me", "join my squad",
                            "join your field team", "join your retinue", "travel with your retinue",
                            "travel with your group", "run with your team", "join your crew",
                            "partner up and join", "team up and join", "team up and travel",
                        )
                    )
                )
                if is_rec_attempt:
                    rec_phr = get_scenario_recruitment_phrasing(scen_str_soc, npc_name=npc_name, player_name=player_name)
                    if scenario_data.is_anomalous_incursions_scenario(scen_str_soc):
                        from mechanics.characters.rosters.anomalous_npc_tags import classify_anomalous_npc_tag, TAG_CIVILIAN
                        c_ent = next(
                            (n for n in (session.get("current_npcs") or []) if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == npc_name.lower()),
                            {"name": npc_name},
                        )
                        if classify_anomalous_npc_tag(c_ent, session_id=session_id, scen_key=scen_str_soc) == TAG_CIVILIAN:
                            directives.append(
                                f"[STAGE DIRECTION — CIVILIAN RECRUITMENT BLOCKED]: {npc_name} is an unawakened Civilian with zero mana reserves and no barrier training. "
                                f"They must decline joining {player_name}'s active field team (explaining naturally in-character that entering anomalous zones without mana would get an ordinary civilian killed), though they remain friendly/willing to stay in touch as a personal Contact."
                            )
                            break
                    directives.append(
                        f"[STAGE DIRECTION — NATURAL TEAM-UP / RECRUITMENT DIALOGUE ({npc_name})]: "
                        f"{player_name} is asking {npc_name} to team up and join their {rec_phr['group_noun']}. "
                        f"{rec_phr['narration_guidance']}"
                    )
                    break
        except Exception:
            pass
        contact = None
        if session_id:
            try:
                contact = db.get_contact(session_id, npc_name, first_char_id)
            except Exception:
                contact = None
        if not contact:
            contact = {
                "name": npc_name,
                "npc_id": npc_name.lower().replace(" ", "_"),
                "appearance": {},
                "relationship_score": 0,
            }

        n_low = npc_name.lower().strip()
        n_toks = namegen.get_unique_person_tokens(npc_name, peer_names=sess_dps, min_len=2)
        if explicit_action_targets:
            is_target = bool(
                n_low in explicit_action_targets
                or bool(n_toks & explicit_action_targets)
            )
        else:
            is_target = True

        npc_action = first_action
        for a_item in norm_actions:
            a_tgt = str(a_item.get("target_npc") or a_item.get("combat_target") or "").lower().strip()
            a_lbl_low = str(a_item.get("label") or a_item.get("action") or "").lower()
            if (
                a_tgt == n_low
                or a_tgt in n_toks
                or matches_keyword_boundary(a_lbl_low, n_low)
                or any(matches_keyword_boundary(a_lbl_low, tok) for tok in n_toks if len(tok) >= 2)
            ):
                npc_action = a_item
                break

        npc_act_label = str(npc_action.get("label") or npc_action.get("action") or "")
        npc_act_low = npc_act_label.lower()
        npc_act_success = is_check_success(npc_action.get("check"), default_if_none=True)

        # Deterministic affinity delta calculation
        from mechanics.social.conversation.conversation_choices import (
            resolve_partner_conversation_profile as _pre_res_prof,
            get_partner_conversation_budget_state as _pre_get_bstate,
            is_non_quest_social_turn_action as _pre_is_nq_social,
        )
        _pre_prof = _pre_res_prof(session, npc_name, party=party)
        _pre_bstate = _pre_get_bstate(session, _pre_prof)
        _npc_eval_act = dict(npc_action)
        if _pre_prof.get("is_private_meetup"):
            _npc_eval_act["is_private_meetup"] = True
        if not _loaded_social_seasonal_ctx:
            _loaded_social_seasonal_ctx = True
            if session_id and isinstance(session, dict):
                try:
                    from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

                    _cached_social_seasonal_ctx = resolve_session_seasonal_mechanics_context(
                        int(session_id),
                        session,
                        present_npcs=session.get("current_npcs"),
                        party=party,
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _cached_social_seasonal_ctx = {}
            else:
                _cached_social_seasonal_ctx = {}
        _imp_b, _imp_r = _resolve_player_social_impression_bonus(
            session,
            party,
            target_npc_name=npc_name,
            seasonal_ctx=_cached_social_seasonal_ctx or {},
        )
        _pre_intent_low = str(npc_action.get("intent") or "").lower().strip()
        _pre_sub_low = str(npc_action.get("sub_intent") or "").lower().strip()
        _gifted_meta_pre = None
        try:
            from mechanics.narrative.scene.intent import (
                IntentCategory as _GiftIntentPreCat,
                classify_action_intent as _classify_gift_pre_intent,
            )
            from mechanics.social.relationships.affinity_engine import resolve_owned_gift_item_metadata

            _is_gift_pre = bool(
                _pre_intent_low == "gift_offer"
                or _pre_sub_low == "gift_offer"
                or bool(_npc_eval_act.get("item_name"))
                or (npc_act_label and _classify_gift_pre_intent(npc_act_label).category == _GiftIntentPreCat.GIFT_OFFER)
            )
            _staged_inv_pre = {
                str(x).strip().lower()
                for x in ((session or {}).get("_staged_inventory_gift_targets") or ())
                if str(x).strip()
            }
            _pre_c_id = str((contact or {}).get("npc_id") or "").strip().lower()
            _pre_c_slug = re.sub(r"[\s_]+", "_", n_low) if n_low else ""
            _pre_already_staged = bool(
                n_low in _staged_inv_pre
                or (_pre_c_slug and _pre_c_slug in _staged_inv_pre)
                or (_pre_c_id and (_pre_c_id in _staged_inv_pre or _pre_c_id.replace("_", " ") in _staged_inv_pre))
            )
            if _is_gift_pre and is_target and not _pre_already_staged:
                if not _loaded_player_inv_pre:
                    _loaded_player_inv_pre = True
                    if party and isinstance(party[0], (tuple, list)) and len(party[0]) > 1 and isinstance(party[0][1], list):
                        _cached_player_inv_pre = party[0][1]
                    elif first_char_id or (party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict)):
                        _p0 = party[0][0] if (party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict)) else (party[0] if (party and isinstance(party[0], dict)) else {})
                        _p0_uid = int(_p0.get("user_id") or 0)
                        if _p0_uid:
                            _p0_char_arg = (
                                _p0
                                if (_p0 and _p0.get("id"))
                                else ({"id": first_char_id} if first_char_id else None)
                            )
                            _cached_player_inv_pre = db.get_inventory(
                                _p0_uid,
                                char=_p0_char_arg,
                                session_id=session_id or None,
                            )
                _gifted_meta_pre = resolve_owned_gift_item_metadata(_cached_player_inv_pre, _npc_eval_act)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _gifted_meta_pre = None
        _is_valentine_btn = bool(
            is_target and str(_npc_eval_act.get("hs_event_action") or "").startswith("valentine_")
        )
        if _is_valentine_btn:
            # `resolve_valentine_chocolate_action` owns the authoritative affinity delta.
            delta = 0
            reasons = []
            breakdown = {}
        else:
            delta, reasons, breakdown = calculate_social_affinity_delta(
                action=_npc_eval_act,
                npc_name=npc_name,
                contact_data=contact,
                is_target_npc=is_target,
                social_impression_bonus=_imp_b,
                social_impression_reason=_imp_r,
                gifted_item_meta=_gifted_meta_pre,
            )
        if is_target and not _is_valentine_btn and isinstance(session, dict):
            from mechanics.intimacy.valentine_events import apply_valentine_pending_affinity_multiplier

            delta, _val_consumed = apply_valentine_pending_affinity_multiplier(
                session,
                npc_name,
                delta,
                reasons,
                persist_db=bool(persist_db and session.get("id") and not db.is_in_readonly_uow()),
            )
        if is_target and session_id and first_char_id and delta > 0 and _pre_intent_low not in ("romantic_confession", "gift_offer", "intimate_act"):
            try:
                from mechanics.social.conversation import pacing as _pre_pacing
                _cur_d_pre = int(session.get("current_day", 1) or 1)
                _d_row = db.get_character_social_daily(session_id, first_char_id, npc_name, current_day=_cur_d_pre)
                _cap_lim = _pre_pacing.DAILY_DIGESTION_CAP_DATE if _pre_prof.get("is_private_meetup") else _pre_pacing.DAILY_DIGESTION_CAP_STANDARD
                if int((_d_row or {}).get("daily_affinity_earned") or 0) >= _cap_lim:
                    delta = 0
                    directives.append(
                        f"[STAGE DIRECTION — DAILY BOND SETTLING]: {npc_name} enjoys talking with {player_name} and answers naturally, though their closeness for today has reached a warm, comfortable plateau."
                    )
            except Exception:
                pass
        if (
            is_target
            and not npc_action.get("is_cruel")
            and (
                _pre_sub_low in ("slow_down", "decline_bid", "decline_relocate", "keep_friendly")
                or bool(npc_action.get("_is_bid_decline"))
            )
            and delta < 0
        ):
            delta = 0
        if (
            is_target
            and int(_pre_bstate.get("remaining_budget", 3)) <= 0
            and _pre_is_nq_social(npc_action, was_already_partner=True)
            and _pre_intent_low not in ("romantic_confession", "date_invite", "phone_contact_exchange", "gift_offer", "intimate_act")
            and _pre_sub_low not in ("ask_partner_desire", "player_yielded", "relocate_private", "relocate_discreet", "date_invite", "slow_down")
            and not bool(npc_action.get("_accept_active_bid") or npc_action.get("accept_active_bid"))
        ):
            npc_action["_post_budget_zero_affinity"] = True
            if delta > 0:
                delta = 0
            directives.append(
                f"[STAGE DIRECTION — CONVERSATION WRAPPING UP]: {npc_name} replies politely and briefly while naturally signaling they need to get back to what they were doing."
            )

        # D6: Score < 100 Confession / Romantic Date Gate (cold player >= 100; accepted NPC bid >= 80)
        npc_intent = str(npc_action.get("intent") or "").lower().strip()
        npc_sub = str(npc_action.get("sub_intent") or "").lower().strip()
        is_accepted_bid_pre = bool(npc_action.get("_accept_active_bid") or npc_action.get("accept_active_bid"))
        is_rom_gate_act = (
            npc_intent in ("romantic_confession", "date_invite")
            or npc_sub in ("confession", "romantic_confession", "date", "date_invite")
            or is_romantic_confession_intent(npc_act_label)
        )
        min_rom_gate_score = 80 if is_accepted_bid_pre else 100
        c_track = str(contact.get("track") or "platonic").strip().lower()
        c_score = int(contact.get("relationship_score", contact.get("score", 0)) or 0)
        is_child_pre = _is_child_npc_for_social(contact=contact, scen_key=str(session.get("scenario") or "fantasy"))
        if is_child_pre and is_target and is_rom_gate_act:
            delta = 0
            directives.append(
                f"[STAGE DIRECTION — STRICTLY PLATONIC BOUNDARY]: {npc_name} is a child; keep the interaction completely friendly, wholesome, and strictly platonic."
            )
        elif is_target and npc_act_success and is_rom_gate_act and c_track != "romantic" and c_score < min_rom_gate_score:
            delta = 2
            directives.append(
                f"[STAGE DIRECTION — CONFESSION TOO EARLY]: {npc_name} is genuinely flattered by {player_name}'s romantic feelings (+2 platonic affinity), gently explains they aren't ready to start dating yet, and remains on the platonic track."
            )
        elif is_target and npc_act_success and is_rom_gate_act and is_accepted_bid_pre and c_track != "romantic" and c_score >= 80:
            directives.append(
                f"[STAGE DIRECTION — MUTUAL ROMANTIC CONFESSION]: {npc_name} warmly receives {player_name}'s acceptance and embraces taking things into a real romance together."
            )

        try:
            from mechanics.narrative.scene.intent import (
                IntentCategory as _GiftIntentCategory,
                classify_action_intent as _classify_gift_action_intent,
            )
            _is_gift_dialogue = bool(
                _pre_intent_low == "gift_offer"
                or npc_sub == "gift_offer"
                or (npc_act_label and _classify_gift_action_intent(npc_act_label).category == _GiftIntentCategory.GIFT_OFFER)
            )
            _staged_inv_targets = {
                str(x).strip().lower()
                for x in ((session or {}).get("_staged_inventory_gift_targets") or ())
                if str(x).strip()
            }
            _c_npc_id_pre = str((contact or {}).get("npc_id") or "").strip().lower()
            _c_slug_pre = re.sub(r"[\s_]+", "_", n_low) if n_low else ""
            _already_staged_gift = bool(
                n_low in _staged_inv_targets
                or (_c_slug_pre and _c_slug_pre in _staged_inv_targets)
                or (_c_npc_id_pre and (_c_npc_id_pre in _staged_inv_targets or _c_npc_id_pre.replace("_", " ") in _staged_inv_targets))
            )
            if (
                session_id
                and is_target
                and _is_gift_dialogue
                and not breakdown.get("hit_disliked_gift")
                and not _already_staged_gift
            ):
                from mechanics.system.calendar_context import claim_calendar_gift_bonus_for_session

                _cal_gift = claim_calendar_gift_bonus_for_session(
                    int(session_id),
                    session,
                    npc_name,
                    is_disliked=False,
                    persist_db=persist_db,
                    staged_claims=staged_calendar_gift_claims,
                )
                _cal_b = int(_cal_gift.get("bonus") or 0)
                if _cal_b > 0:
                    delta += _cal_b
                    if _cal_gift.get("reason") == "birthday":
                        reasons.append(f"Birthday Gift Bonus (+{_cal_b})")
                        directives.append(
                            f"[STAGE DIRECTION — BIRTHDAY GIFT]: Today is {npc_name}'s birthday; weave their genuine surprise and warm gratitude into the scene naturally."
                        )
                    else:
                        _hol_name = str(_cal_gift.get("holiday_title") or "Festival").strip()
                        reasons.append(f"{_hol_name} Gift Bonus (+{_cal_b})")
                        directives.append(
                            f"[STAGE DIRECTION — FESTIVAL GIFT]: Your gift fits the spirit of {_hol_name}; let {npc_name} respond with heightened seasonal warmth and appreciation."
                        )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _cg_err:
            log.debug("Calendar gift bonus evaluation skipped in pre-turn for %s: %s", npc_name, _cg_err)

        affinity_deltas[npc_name] = delta

        # Disclosure inquiry checks if action succeeded
        if npc_act_success and npc_act_label and is_target:
            app_dict = dict(contact.get("appearance") or {})
            a_tgt_cur = str(npc_action.get("target_npc") or "").lower().strip()
            npc_mentioned = (
                (npc_name.lower() in npc_act_low)
                or any(matches_keyword_boundary(npc_act_low, tok) for tok in n_toks if len(tok) >= 2)
                or (a_tgt_cur and (a_tgt_cur == n_low or a_tgt_cur in n_toks))
                or (not explicit_action_targets and npc_name == primary_target)
            )

            if npc_mentioned:
                revealed_for_npc = []
                from mechanics.social.drives import detect_ask_partner_desire as _pre_detect_ask_desire
                _is_single_want_ask = _pre_detect_ask_desire(npc_act_label, _pre_sub_low)
                if not is_child_pre and not _is_single_want_ask:
                    _asked_spots = any(kw in npc_act_low for kw in ("sensitive spot", "erogenous", "touch where", "tickle"))
                    _asked_turnons = any(kw in npc_act_low for kw in ("turn on", "turn-on", "turns her on", "turns him on", "arousal trigger", "desires"))
                    _asked_fetishes = any(kw in npc_act_low for kw in ("fetish", "kink", "fantasy", "roleplay in bed", "bondage"))
                    _asked_acts = any(kw in npc_act_low for kw in ("like in bed", "preferred position", "bedroom preference", "likes oral", "dislikes in bed", "act dislike", "act preference", "turn off", "turn-off"))
                    _asked_ic = any(kw in npc_act_low for kw in ("virgin", "virginity", "first time", "experienced", "past partner"))
                    _asked_oral = any(kw in npc_act_low for kw in ("done oral", "received oral", "oral experience"))
                    _asked_manual = any(kw in npc_act_low for kw in ("manual intimacy", "manual experience", "handjob", "fingering"))
                    _asked_demeanor = any(kw in npc_act_low for kw in ("bedroom demeanor", "intimate demeanor", "demeanor in bed"))
                    _asked_dynamic = any(kw in npc_act_low for kw in ("intimate dynamic", "dynamic in bed", "dominant or submissive"))
                    _asked_openness = any(kw in npc_act_low for kw in ("erotic openness", "intimate openness", "openness in bed", "how adventurous"))
                    _asked_any_intimate = any((
                        _asked_spots, _asked_turnons, _asked_fetishes, _asked_acts,
                        _asked_ic, _asked_oral, _asked_manual, _asked_demeanor,
                        _asked_dynamic, _asked_openness,
                    ))
                    _can_disclose_intimate = True
                    if _asked_any_intimate:
                        from mechanics.intimacy import compute_with_you_comfort, normalize_openness_tier
                        _pre_raw_op = app_dict.get("erotic_openness") or app_dict.get("openness") or "moderate"
                        _pre_tier = normalize_openness_tier(_pre_raw_op)
                        _pre_score = int(contact.get("relationship_score", 0) or 0)
                        _pre_shared = len(contact.get("gameplay_intimate_events") or [])
                        _pre_comfort = compute_with_you_comfort(
                            _pre_tier,
                            relationship_score=_pre_score,
                            relationship_track=str(contact.get("track") or "platonic"),
                            shared_intimate_count=_pre_shared,
                            is_hostile=(str(contact.get("disposition") or "").strip().lower() == "hostile"),
                            for_dm_or_inquiry=True,
                        )
                        if _pre_tier == "prude":
                            _can_disclose_intimate = bool(
                                _pre_comfort.get("stage") in ("warming_up", "trusting_private") and _pre_score >= 40
                            )
                        elif _pre_tier == "moderate":
                            _can_disclose_intimate = bool(_pre_score >= 15 or _pre_shared > 0)
                        else:
                            _can_disclose_intimate = bool(_pre_score >= -15)
                        if not _can_disclose_intimate:
                            directives.append(
                                f"[GUARDED INTIMATE BOUNDARY]: {npc_name} is unwilling to share intimate details at their current openness/comfort level and deflects or sets a polite boundary."
                            )

                    if _asked_any_intimate and _can_disclose_intimate:
                        if _asked_spots:
                            app_dict["sensitive_spots_revealed"] = True
                            revealed_for_npc.append("sensitive_spots")
                        if _asked_turnons:
                            app_dict["turn_ons_revealed"] = True
                            revealed_for_npc.append("turn_ons")
                        if _asked_fetishes:
                            app_dict["fetishes_revealed"] = True
                            revealed_for_npc.append("fetishes")
                        if _asked_acts:
                            app_dict["act_preferences_revealed"] = True
                            if any(kw in npc_act_low for kw in ("turn off", "turn-off")):
                                app_dict["turn_offs_revealed"] = True
                                revealed_for_npc.append("turn_offs")
                            revealed_for_npc.append("act_likes")
                        if _asked_ic:
                            app_dict["intercourse_revealed"] = True
                            revealed_for_npc.append("intercourse_experience")
                        if _asked_oral:
                            app_dict["oral_revealed"] = True
                            revealed_for_npc.append("oral_experience")
                        if _asked_manual:
                            app_dict["manual_revealed"] = True
                            revealed_for_npc.append("manual_experience")
                        if _asked_demeanor:
                            app_dict["demeanor_revealed"] = True
                            revealed_for_npc.append("intimate_demeanor")
                        if _asked_dynamic:
                            app_dict["dynamic_revealed"] = True
                            revealed_for_npc.append("intimate_dynamic")
                        if _asked_openness:
                            app_dict["openness_revealed"] = True
                            revealed_for_npc.append("erotic_openness")
                if any(kw in npc_act_low for kw in ("observe", "watch closely", "study expression", "study her expression", "study his expression", "notice body language", "watch body language", "scrutinize", "gauge reaction")):
                    app_dict["mannerisms_revealed"] = True
                    revealed_for_npc.append("mannerisms")

                if revealed_for_npc:
                    revealed_attributes.extend(revealed_for_npc)
                    scen_key = str(session.get("scenario") or "fantasy")
                    if not is_child_pre and any(not app_dict.get(rk) for rk in revealed_for_npc):
                        try:
                            from mechanics.intimacy import normalize_appearance
                            app_dict = normalize_appearance(
                                app_dict,
                                gender=str(contact.get("gender") or ""),
                                race=str(contact.get("race") or "human"),
                                desc=npc_name,
                                scen_key=scen_key,
                                traits=contact.get("unlocked_traits") or [],
                                role=str((contact.get("basic_info") or {}).get("role") or ""),
                            )
                        except Exception:
                            pass
                    if session_id:
                        c_id = contact.get("npc_id") or npc_name.lower().replace(" ", "_")
                        if persist_db:
                            try:
                                db.upsert_contact(
                                    session_id=session_id,
                                    npc_id=c_id,
                                    name=npc_name,
                                    character_id=first_char_id,
                                    delta_score=0,
                                    appearance=app_dict,
                                )
                                db.upsert_contact(
                                    session_id=session_id,
                                    npc_id=c_id,
                                    name=npc_name,
                                    character_id=0,
                                    delta_score=0,
                                    appearance=app_dict,
                                )
                            except Exception:
                                pass
                        else:
                            disclosed_appearances.append({
                                "npc_id": c_id,
                                "name": npc_name,
                                "appearance": dict(app_dict),
                            })

                    # Format mandatory disclosure directives
                    for r_key in set(revealed_for_npc):
                        r_val = app_dict.get(r_key)
                        if r_val:
                            clean_val = str(r_val).strip()
                            clean_tag = r_key.replace("_", " ")
                            directives.append(
                                f"[MANDATORY CANONICAL DISCLOSURE]: {npc_name} reveals their canonical {clean_tag}: '{clean_val}'. Weave this exact truth into their dialogue/reaction."
                            )


def _resolve_pre_turn_commitments(
    *,
    session: dict[str, Any],
    session_id: int,
    player_char: dict[str, Any],
    player_name: str,
    act_label: str,
    act_low: str,
    combined_act_low: str,
    first_action: dict[str, Any],
    is_success: bool,
    sess_dps: list[str],
    primary_target: str,
    persist_db: bool,
    directives: list[str],
    staged_commitment_ops: list[dict[str, Any]],
) -> tuple[list[int], list[int], list[dict[str, Any]]]:
    """Resolve pre-turn commitment fulfillment, breakage, rendezvous, and new pledges."""
    # Deterministic commitment fulfillment, breakage & immediate creation resolution (Hybrid A3)
    fulfilled_commitments: list[int] = []
    broken_commitments: list[int] = []
    created_commitments: list[dict] = []
    if session_id and combined_act_low:
        try:
            from db.sessions.memory import get_active_commitments, add_commitment
            from mechanics.system.commitments_engine import fulfill_commitment, flake_commitment, create_rendezvous
            active_commits = get_active_commitments(session_id) or []
            _fulfill_kws = ("fulfill", "keep promise", "kept promise", "repay", "pay back", "deliver", "hand over", "return the", "honor pact")
            _break_kws = ("break promise", "broke promise", "betray", "refuse to pay", "expose secret", "spill secret", "tell secret", "renounce pact")
            is_unverified_custom = bool(first_action.get("is_custom") or first_action.get("source") == "custom")
            turn_num_pre = _resolve_current_turn_1based(session)
            player_uid_pre = int(player_char.get("user_id") or session.get("host_user_id") or 0)
            player_gold_pre = int(player_char.get("gold") or 0)
            player_inv_names: set[str] | None = None

            c_scene_npcs = session.get("current_npcs") or []
            present_names = [
                (n.get("name") if isinstance(n, dict) else str(n)).strip()
                for n in c_scene_npcs
                if (isinstance(n, dict) and n.get("name")) or (isinstance(n, str) and n.strip())
            ]
            target_npcs = [str(p).strip() for p in sess_dps if p]

            for cm in active_commits:
                cid = cm.get("id")
                if not cid or str(cm.get("commitment_type") or "") == "rendezvous":
                    continue
                c_src = str(cm.get("source_entity") or "").strip().lower()
                c_tgt = str(cm.get("target_entity") or "").strip().lower()
                c_desc = str(cm.get("description") or "").strip()
                c_npc_raw = c_tgt if c_src in ("player", player_name.lower(), player_name.lower().replace(" ", "_"), "") else c_src
                c_npc = c_npc_raw.replace("_", " ").strip()
                c_npc_first = (c_npc.split() or [""])[0]
                npc_in_scene = any(
                    c_npc == tn.lower().replace("_", " ").strip()
                    or (len(c_npc_first) >= 3 and c_npc_first == (tn.lower().replace("_", " ").split() or [""])[0])
                    for tn in (target_npcs + present_names)
                )
                if not npc_in_scene and c_npc and c_npc not in combined_act_low and (len(c_npc_first) < 3 or c_npc_first not in combined_act_low):
                    continue

                raw_meta = cm.get("metadata_json") or cm.get("metadata") or "{}"
                try:
                    cm_meta = json.loads(raw_meta) if isinstance(raw_meta, str) else (raw_meta or {})
                except Exception:
                    cm_meta = {}
                req_gold = int(cm_meta.get("gold_amount") or 0)
                req_item = str(cm_meta.get("item_name") or "").strip().lower()

                if is_success and any(kw in combined_act_low for kw in _fulfill_kws):
                    can_fulfill_pre = True
                    deduct_gold_for_cm = 0
                    if req_gold > 0:
                        if player_gold_pre < req_gold:
                            can_fulfill_pre = False
                            directives.append(
                                f"[COMMITMENT UNFULFILLED — INSUFFICIENT GOLD]: {player_name} attempted to repay '{c_desc}', but only has {player_gold_pre}g (requires {req_gold}g)."
                            )
                        elif player_uid_pre:
                            player_gold_pre -= req_gold
                            player_char["gold"] = player_gold_pre
                            deduct_gold_for_cm = req_gold
                            if persist_db:
                                db.update_character_fields(player_uid_pre, gold=player_gold_pre)
                    elif req_item:
                        if player_inv_names is None:
                            inv_rows = db.get_inventory(player_uid_pre) if player_uid_pre else []
                            player_inv_names = {str(it.get("item_name") or it.get("name") or "").strip().lower() for it in (inv_rows or [])}
                        if not any(req_item in iname or iname in req_item for iname in player_inv_names if iname):
                            can_fulfill_pre = False
                            directives.append(
                                f"[COMMITMENT UNFULFILLED — MISSING ITEM]: {player_name} attempted to fulfill '{c_desc}', but does not possess '{cm_meta.get('item_name')}'."
                            )
                    elif is_unverified_custom:
                        can_fulfill_pre = False
                        directives.append(
                            f"[ACTIVE COMMITMENT VERIFICATION]: Active commitment #{cid} ('{c_desc}') with {c_npc.title() or 'the NPC'}. Include {cid} in fulfilled_commitments ONLY if genuinely completed in this scene."
                        )

                    if can_fulfill_pre:
                        if persist_db:
                            fulfill_commitment(session_id, int(cid), current_turn=turn_num_pre)
                        else:
                            staged_commitment_ops.append({
                                "op": "fulfill",
                                "cid": int(cid),
                                "turn": turn_num_pre,
                                "gold_deduct_uid": player_uid_pre if deduct_gold_for_cm > 0 else 0,
                                "gold_deduct_amount": deduct_gold_for_cm,
                            })
                        fulfilled_commitments.append(int(cid))
                        directives.append(
                            f"[MANDATORY COMMITMENT FULFILLED]: The commitment '{c_desc}' with {c_npc.title() or 'the NPC'} has been fulfilled! Acknowledge this in the narrative."
                        )
                elif any(kw in combined_act_low for kw in _break_kws) and not is_unverified_custom:
                    if persist_db:
                        flake_commitment(session_id, int(cid), reason="broken promise", current_turn=turn_num_pre)
                    else:
                        staged_commitment_ops.append({
                            "op": "flake",
                            "cid": int(cid),
                            "reason": "broken promise",
                            "turn": turn_num_pre,
                        })
                    broken_commitments.append(int(cid))
                    directives.append(
                        f"[MANDATORY COMMITMENT BROKEN]: The commitment '{c_desc}' with {c_npc.title() or 'the NPC'} has been broken! Reflect their reaction in the narrative."
                    )

            # Immediate Pre-Turn Commitment Creation (Promises, Pacts, Debts, Secrets, and In-Person Rendezvous)
            if is_success and not fulfilled_commitments and not broken_commitments:
                commit_partner = primary_target or (present_names[0] if present_names else "")
                _meet_m = re.search(
                    r"\b(?:meet(?:\s+up)?(?:\s+with\s+[a-z'\-]+)?|rendezvous|hang\s+out|go\s+on\s+a\s+date)\b.*?\bat\s+(?:the\s+)?([A-Z][A-Za-z0-9 '\-➔]{2,45})",
                    act_label,
                )
                if _meet_m and commit_partner and not is_unverified_custom:
                    meet_loc = _meet_m.group(1).strip().rstrip(".,!?")
                    cur_d, cur_m, _ = db.get_session_time(session_id)
                    start_m = min(1380, ((cur_m + 60) // 15) * 15)
                    end_m = (start_m + 120) % 1440
                    end_d = cur_d + 1 if end_m < start_m else cur_d
                    rv_kwargs = {
                        "session_id": session_id,
                        "participants": [commit_partner],
                        "location": meet_loc,
                        "day": cur_d,
                        "start_minute": start_m,
                        "end_minute": end_m,
                        "end_day": end_d,
                        "purpose": "date" if "date" in act_low else "hangout",
                        "is_confidential": ("secret" in act_low or "private" in act_low),
                        "source_channel": "in_person",
                        "current_turn": turn_num_pre,
                    }
                    if persist_db:
                        rv_res = create_rendezvous(**rv_kwargs)
                        if rv_res and rv_res.get("commitment_id"):
                            created_commitments.append(rv_res)
                            directives.append(
                                f"[MANDATORY RENDEZVOUS SCHEDULED]: {player_name} and {commit_partner} agreed in person to meet at '{meet_loc}'."
                            )
                    else:
                        staged_commitment_ops.append({"op": "create_rendezvous", "kwargs": rv_kwargs})
                        created_commitments.append({"location": meet_loc, "participants": [commit_partner], "_staged": True})
                        directives.append(
                            f"[MANDATORY RENDEZVOUS SCHEDULED]: {player_name} and {commit_partner} agreed in person to meet at '{meet_loc}'."
                        )
                else:
                    _create_map = [
                        ("pact", ("swear a pact", "forge a pact", "make a pact", "seal a pact", "blood oath")),
                        ("secret", ("swear secrecy", "keep secret", "keep her secret", "keep his secret", "keep their secret", "never tell anyone")),
                        ("debt", ("owe you", "promise to repay", "borrow gold", "in your debt")),
                        ("promise", ("promise to", "i promise", "swear to", "vow to", "give my word", "agree to help")),
                    ]
                    matched_ctype = None
                    for ctype, kws in _create_map:
                        if any(kw in act_low for kw in kws):
                            matched_ctype = ctype
                            break
                    if matched_ctype and commit_partner:
                        clean_desc = act_label.strip().rstrip(".")
                        already_exists = any(
                            str(cm.get("target_entity") or "").strip().lower() == commit_partner.lower()
                            and str(cm.get("description") or "").strip().lower() == clean_desc.lower()
                            for cm in active_commits
                        )
                        if not already_exists:
                            turn_num = _resolve_current_turn_1based(session)
                            cm_kwargs = {
                                "session_id": session_id,
                                "source_entity": "player",
                                "target_entity": commit_partner,
                                "commitment_type": matched_ctype,
                                "description": clean_desc,
                                "turn_number": turn_num,
                            }
                            if persist_db:
                                new_cm = add_commitment(**cm_kwargs)
                                if new_cm:
                                    created_commitments.append(new_cm)
                                    directives.append(
                                        f"[MANDATORY NEW COMMITMENT RECORDED]: {player_name} made a binding {matched_ctype} with {commit_partner}: '{clean_desc}'. Have {commit_partner} acknowledge this pledge."
                                    )
                            else:
                                staged_commitment_ops.append({"op": "add_commitment", "kwargs": cm_kwargs})
                                created_commitments.append({**cm_kwargs, "_staged": True})
                                directives.append(
                                    f"[MANDATORY NEW COMMITMENT RECORDED]: {player_name} made a binding {matched_ctype} with {commit_partner}: '{clean_desc}'. Have {commit_partner} acknowledge this pledge."
                                )
        except Exception as e:
            log.warning("Commitment resolution error: %s", e)
    return fulfilled_commitments, broken_commitments, created_commitments


def _collect_containment_and_outfit_requests(
    *,
    session: dict[str, Any],
    session_id: int,
    player_name: str,
    first_char_id: int,
    norm_actions: list[dict[str, Any]],
    sess_dps: list[str],
    primary_target: str,
    directives: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collect epistemic containment operations and wardrobe outfit-request evaluations."""
    containment_ops: list[dict[str, Any]] = []
    _ep_subs = {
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
    for _a_ep in norm_actions:
        _a_int = str(_a_ep.get("intent") or "").strip().lower()
        _a_sub = str(_a_ep.get("sub_intent") or "").strip().lower()
        if _a_int == "epistemic_containment" or _a_sub in _ep_subs:
            _sub_use = _a_sub if _a_sub in _ep_subs else "discretion_request"
            _tgt_ep = str(_a_ep.get("target_npc") or primary_target or "").strip()
            _fk_ep = str(_a_ep.get("fact_key") or "").strip()
            containment_ops.append({
                "action_subtype": _sub_use,
                "fact_key": _fk_ep,
                "target_npc": _tgt_ep,
                "check": _a_ep.get("check"),
                "alibi_claim": str(_a_ep.get("alibi_claim") or ""),
                "alibi_witness_key": str(_a_ep.get("alibi_witness_key") or ""),
                "proof_artifact_ref": str(_a_ep.get("proof_artifact_ref") or ""),
                "hush_gold": int(_a_ep.get("hush_gold") or 0),
                "user_id": int(_a_ep.get("user_id") or 0),
            })
            if _tgt_ep:
                directives.append(
                    f"[STAGE DIRECTION — EPISTEMIC CONTAINMENT]: {player_name} attempts `{_sub_use}` with {_tgt_ep} "
                    f"(Outcome: {'PASSED' if is_check_success(_a_ep.get('check'), default_if_none=True) else 'FAILED'})."
                )

    pending_outfit_requests: list[dict[str, Any]] = []
    try:
        from mechanics.characters.wardrobe.requests import detect_outfit_request_intent, evaluate_outfit_request_compliance

        _req_scen = str(session.get("scenario") or "fantasy")
        _req_day = int(session.get("current_day", 1) or 1)
        _req_min = int(session.get("current_minute") if session.get("current_minute") is not None else 480)
        _req_turn = int(session.get("turn_count") or 0) + 1
        _seen_req_targets: set[str] = set()
        for _a_req in norm_actions:
            _a_req_txt = str(_a_req.get("label") or _a_req.get("action") or _a_req.get("text") or "").strip()
            _req_intent = detect_outfit_request_intent(_a_req_txt)
            if not _req_intent.get("detected"):
                continue
            _req_tgt = str(_a_req.get("target_npc") or primary_target or (sess_dps[0] if sess_dps else "")).strip()
            if not _req_tgt or _req_tgt.lower() in _seen_req_targets:
                continue
            _seen_req_targets.add(_req_tgt.lower())
            _req_contact = db.get_contact(session_id, _req_tgt, first_char_id) if session_id else None
            if not isinstance(_req_contact, dict) and session_id and session.get("character_id"):
                _req_contact = db.get_contact(session_id, _req_tgt, int(session.get("character_id") or 0))
            if not isinstance(_req_contact, dict) and session_id:
                try:
                    _req_contact = db.get_world_roster_npc(session_id, _req_tgt)
                except Exception:
                    _req_contact = None
            if not isinstance(_req_contact, dict):
                _req_contact = {"name": _req_tgt}
            _phys_sess = (session.get("_physical_state") or session.get("physical_state") or {}) if isinstance(session, dict) else {}
            if not _phys_sess and session_id:
                try:
                    _phys_sess = db.get_session_physical_state(session_id) or {}
                except Exception:
                    _phys_sess = {}
            _phys_actors = (_phys_sess.get("actors") or {}) if isinstance(_phys_sess, dict) else {}
            _live_act = next(
                (
                    v
                    for k, v in _phys_actors.items()
                    if isinstance(v, dict) and str(v.get("actor_name") or k).strip().lower() == _req_tgt.lower()
                ),
                {},
            )
            _req_eval = evaluate_outfit_request_compliance(
                _req_contact,
                _req_intent,
                scen_key=_req_scen,
                session=session,
                location_str=str(session.get("current_location") or ""),
                node_id=str(session.get("current_node_id") or ""),
                current_day=_req_day,
                current_minute=_req_min,
                relationship=_req_contact,
                current_turn=_req_turn,
                is_dm=False,
                current_clothing=_live_act.get("clothing") if isinstance(_live_act, dict) else None,
            )
            if _req_eval.get("directive_text"):
                directives.append(_req_eval["directive_text"])
            if _req_eval.get("pending_request_payload") or _req_eval.get("clothing_override"):
                pending_outfit_requests.append(
                    {
                        "npc_name": _req_tgt,
                        "pending_request": _req_eval.get("pending_request_payload"),
                        "clothing_override": _req_eval.get("clothing_override"),
                        "requested_preset": _req_intent.get("requested_preset"),
                        "is_violation": bool(_req_eval.get("dress_code_violation")),
                    }
                )
    except Exception:
        pass
    return containment_ops, pending_outfit_requests


def resolve_pre_turn_social_and_disclosures(
    session: dict[str, Any],
    party: list[Any] | None = None,
    actions: list[Any] | None = None,
    new_dialogue_partners: list[str] | None = None,
    persist_db: bool = True,
) -> dict[str, Any]:
    """
    Deterministic pre-turn social affinity, canonical disclosure, and witness resolution engine.
    Runs BEFORE the Narrator LLM on social/dialogue turns:
    1. Evaluates active dialogue partners across all co-op actions and computes deterministic affinity deltas.
    2. Enforces D6 (< 100 Confession/Date Gate) with +2 flattered platonic affinity and stage direction.
    3. Checks successful disclosure inquiries and PER observations (staged when persist_db=False for D3).
    4. Evaluates witness detection and queues 0ms procedural gossip feed posts.
    """
    from mechanics.social.relationships.affinity_engine import calculate_social_affinity_delta
    from mechanics.social.relationships.relationships_engine import is_romantic_confession_intent
    from mechanics.phone.social_graph import evaluate_pre_turn_witness_detection
    from mechanics.world.venues.mobility import get_session_dialogue_partners

    session_id = session.get("id") or 0
    player_char = session.get("player_character")
    if not player_char and party:
        first_entry = party[0]
        player_char = first_entry[0] if isinstance(first_entry, (tuple, list)) else first_entry
    if not isinstance(player_char, dict):
        player_char = {}

    player_name = str(player_char.get("name") or "Player").strip()
    first_char_id = player_char.get("id") or player_char.get("user_id") or 1

    norm_actions: list[dict[str, Any]] = [
        (a if isinstance(a, dict) else {"label": str(a)})
        for a in (actions or [])
        if a is not None
    ]
    first_action = norm_actions[0] if norm_actions else {}
    act_label = str(first_action.get("label") or first_action.get("action") or "")
    act_low = act_label.lower()
    is_success = is_check_success(first_action.get("check"), default_if_none=True)
    combined_act_low = " ".join(str(a.get("label") or a.get("action") or "").lower() for a in norm_actions)

    sess_dps = list(get_session_dialogue_partners(session))
    if new_dialogue_partners:
        for ndp in new_dialogue_partners:
            if ndp and ndp not in sess_dps:
                sess_dps.append(ndp)
    if not sess_dps and session.get("dialogue_partner"):
        sess_dps.append(session["dialogue_partner"])

    for a_item in norm_actions:
        act_tgt = str(a_item.get("target_npc") or "").strip()
        if act_tgt and act_tgt not in sess_dps:
            sess_dps.append(act_tgt)

    if not sess_dps and combined_act_low:
        c_npcs = session.get("current_npcs") or []
        if isinstance(c_npcs, list):
            for cn in c_npcs:
                n_name = cn.get("name") if isinstance(cn, dict) else str(cn)
                if n_name and len(n_name) >= 3 and n_name.lower() in combined_act_low and n_name not in sess_dps:
                    sess_dps.append(n_name)

    primary_target = sess_dps[0] if sess_dps else ""

    affinity_deltas: dict[str, int] = {}
    directives: list[str] = []
    revealed_attributes: list[str] = []
    disclosed_appearances: list[dict[str, Any]] = []
    staged_commitment_ops: list[dict[str, Any]] = []
    staged_calendar_gift_claims: dict[str, Any] = {}

    # Check whether any co-op action explicitly addresses or targets specific NPC(s) (D15)
    explicit_action_targets = set()
    for a_item in norm_actions:
        a_tgt = str(a_item.get("target_npc") or a_item.get("combat_target") or "").lower().strip()
        if a_tgt:
            explicit_action_targets.add(a_tgt)
        a_lbl_low = str(a_item.get("label") or a_item.get("action") or "").lower()
        for dp in sess_dps:
            dp_low = dp.lower().strip()
            dp_toks = namegen.get_unique_person_tokens(dp, peer_names=sess_dps, min_len=2)
            if matches_keyword_boundary(a_lbl_low, dp_low) or any(matches_keyword_boundary(a_lbl_low, tok) for tok in dp_toks if len(tok) >= 2):
                explicit_action_targets.add(dp_low)

    _resolve_partner_affinity_and_disclosures(
        session=session,
        session_id=session_id,
        party=party,
        player_name=player_name,
        first_char_id=first_char_id,
        norm_actions=norm_actions,
        first_action=first_action,
        sess_dps=sess_dps,
        primary_target=primary_target,
        explicit_action_targets=explicit_action_targets,
        persist_db=persist_db,
        affinity_deltas=affinity_deltas,
        directives=directives,
        revealed_attributes=revealed_attributes,
        disclosed_appearances=disclosed_appearances,
        calculate_social_affinity_delta=calculate_social_affinity_delta,
        is_romantic_confession_intent=is_romantic_confession_intent,
        staged_calendar_gift_claims=staged_calendar_gift_claims,
    )

    fulfilled_commitments, broken_commitments, created_commitments = _resolve_pre_turn_commitments(
        session=session,
        session_id=session_id,
        player_char=player_char,
        player_name=player_name,
        act_label=act_label,
        act_low=act_low,
        combined_act_low=combined_act_low,
        first_action=first_action,
        is_success=is_success,
        sess_dps=sess_dps,
        primary_target=primary_target,
        persist_db=persist_db,
        directives=directives,
        staged_commitment_ops=staged_commitment_ops,
    )

    factions_res = resolve_pre_turn_factions_and_etiquette(
        session=session,
        session_id=session_id,
        player_char=player_char,
        player_name=player_name,
        first_char_id=first_char_id,
        norm_actions=norm_actions,
        first_action=first_action,
        act_label=act_label,
        act_low=act_low,
        combined_act_low=combined_act_low,
        is_success=is_success,
        primary_target=primary_target,
        affinity_deltas=affinity_deltas,
    )
    if factions_res.directives:
        directives.extend(factions_res.directives)

    containment_ops, pending_outfit_requests = _collect_containment_and_outfit_requests(
        session=session,
        session_id=session_id,
        player_name=player_name,
        first_char_id=first_char_id,
        norm_actions=norm_actions,
        sess_dps=sess_dps,
        primary_target=primary_target,
        directives=directives,
    )

    # Deterministic witness detection
    witness_res = evaluate_pre_turn_witness_detection(
        session=session,
        actions=actions or [],
        player_name=player_name,
        target_npc=primary_target,
        location_str=session.get("current_location", ""),
    )
    if (witness_res.get("witness_spotted") or witness_res.get("sightline_warning")) and witness_res.get("directive"):
        directives.append(witness_res["directive"])

    res = {
        "affinity_deltas": affinity_deltas,
        "revealed_attributes": revealed_attributes,
        "disclosed_appearances": disclosed_appearances,
        "staged_commitment_ops": staged_commitment_ops,
        "fulfilled_commitments": fulfilled_commitments,
        "broken_commitments": broken_commitments,
        "created_commitments": created_commitments,
        "faction_updates": factions_res.faction_updates,
        "faction_promotion_result": factions_res.faction_promotion_result,
        "directives": directives,
        "witness_detection": witness_res,
        "containment_ops": containment_ops,
        "pending_outfit_requests": pending_outfit_requests,
        "staged_etiquette_strikes": factions_res.staged_etiquette_strikes,
        "staged_clear_the_air_ops": factions_res.staged_clear_the_air_ops,
        "forced_dialogue_exit_npcs": factions_res.forced_dialogue_exit_npcs,
        "etiquette_breach_turn": factions_res.etiquette_breach_turn,
        "etiquette_affinity_deltas": factions_res.etiquette_affinity_deltas,
        "staged_calendar_gift_claims": staged_calendar_gift_claims,
    }
    session["_pre_turn_social_res"] = res
    return res
