"""Romantic/intimate milestone evaluation, contact persistence, sibling ripples, and affair discovery.

Belongs here: post-turn intent extraction, milestone & intimacy ledger transitions, tie formation/breakups, sibling ripples, and v50 finalization.
Does not belong here: pre-turn commitments/factions or SQLite schema definitions.
"""
from __future__ import annotations

import logging
from typing import Any

import db
import game_engine
from content import namegen

from ..helpers import get_combined_narrative, is_check_success
from ..reducers import _evaluate_npc_milestones, _resolve_current_turn_1based
from .helpers import (
    _NpcRelUpdatePrep,
    _SocialPostTurnContext,
    _is_child_npc_for_social,
    _promote_roster_npc_to_contact,
)

log = logging.getLogger(__name__)

AFFINITY_XP_TIERS: tuple[int, ...] = (50, 100, 150, 200)
AFFINITY_TIER_XP_AMOUNT: int = 120
DOSSIER_STAGE_XP: dict[int, int] = {1: 40, 2: 65}


def _parse_basic_info_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        import json

        try:
            parsed = json.loads(raw)
            return dict(parsed) if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def _extract_effective_per(player_char: dict[str, Any] | None) -> int:
    if not isinstance(player_char, dict):
        return 1
    stats_m = player_char.get("stats") if isinstance(player_char.get("stats"), dict) else {}
    for src in (player_char, stats_m):
        for key in ("per_", "PER", "per"):
            val = src.get(key)
            if val is not None:
                try:
                    return max(1, int(val))
                except (TypeError, ValueError):
                    pass
    return 1


def evaluate_social_milestone_xp(
    session_id: int,
    contact: dict[str, Any] | None,
    *,
    player_char: dict[str, Any] | None = None,
    session: dict[str, Any] | None = None,
    first_char_id: int = 0,
    per_examined: bool = False,
    combat_scanned: bool = False,
    is_in_party: bool = False,
    same_faction: bool = False,
) -> dict[str, Any]:
    """Award one-time idempotent Affinity-tier (+120 XP) and Dossier Stage 1/2 (+40/+65 XP) milestones."""
    from mechanics.attributes import resolve_npc_dossier_visibility

    empty = {
        "affinity_xp": 0,
        "dossier_xp": 0,
        "total_xp": 0,
        "new_affinity_tiers": [],
        "new_dossier_stages": [],
        "dossier_attr_stage": 0,
        "levels_gained": [],
    }
    if not session_id or not isinstance(contact, dict):
        return empty

    npc_id = str(contact.get("npc_id") or contact.get("name") or "").strip()
    npc_name = str(contact.get("name") or npc_id).strip()
    if not npc_id:
        return empty

    binfo = _parse_basic_info_dict(
        contact.get("basic_info") if contact.get("basic_info") is not None else contact.get("basic_info_json")
    )
    score = int(contact.get("relationship_score") or 0)

    awarded_tiers: set[int] = set()
    for raw_t in (binfo.get("affinity_xp_tiers_awarded") or ()):
        try:
            awarded_tiers.add(int(raw_t))
        except (TypeError, ValueError):
            pass
    new_tiers = [t for t in AFFINITY_XP_TIERS if score >= t and t not in awarded_tiers]
    affinity_xp = len(new_tiers) * AFFINITY_TIER_XP_AMOUNT

    eff_char_id = int(
        (player_char.get("id") if isinstance(player_char, dict) else 0)
        or first_char_id
        or 0
    )
    resolved_char = player_char if isinstance(player_char, dict) else (
        db.get_character_by_id(eff_char_id) if eff_char_id else None
    )
    player_per = _extract_effective_per(resolved_char)
    eff_scen = str((session or {}).get("scenario") or "fantasy")

    prev_stage = 0
    try:
        prev_stage = max(0, min(2, int(binfo.get("dossier_attr_stage") or 0)))
    except (TypeError, ValueError):
        prev_stage = 0
    awarded_stages: set[int] = set()
    for raw_s in (binfo.get("dossier_xp_stages_awarded") or ()):
        try:
            awarded_stages.add(int(raw_s))
        except (TypeError, ValueError):
            pass

    intr_prof = db.resolve_npc_intrinsic_profile(
        int(session_id), contact, scenario=eff_scen, persist=False
    )
    # Never pass debug_reveal=True into XP evaluation so debug flags cannot farm XP.
    vis = resolve_npc_dossier_visibility(
        intr_prof,
        affinity=score,
        dossier_stage=prev_stage,
        is_in_party=bool(is_in_party),
        same_faction=bool(same_faction),
        player_per=player_per,
        per_examined=bool(per_examined),
        combat_scanned=bool(combat_scanned),
        debug_reveal=False,
    )
    new_stage = max(prev_stage, int(vis.get("stage") or 0))
    new_stages = [s for s in (1, 2) if new_stage >= s and s not in awarded_stages]
    dossier_xp = sum(DOSSIER_STAGE_XP[s] for s in new_stages)
    total_xp = affinity_xp + dossier_xp

    levels_gained: list[int] = []
    if new_tiers or new_stages or new_stage > prev_stage:
        updated_tiers = sorted(awarded_tiers | set(new_tiers))
        updated_stages = sorted(awarded_stages | set(new_stages))
        patch_info: dict[str, Any] = {}
        if updated_tiers:
            patch_info["affinity_xp_tiers_awarded"] = updated_tiers
        if new_stage > 0:
            patch_info["dossier_attr_stage"] = int(new_stage)
        if updated_stages:
            patch_info["dossier_xp_stages_awarded"] = updated_stages
        persisted = True
        if patch_info:
            persisted = db.upsert_contact(
                session_id=int(session_id),
                character_id=eff_char_id,
                npc_id=npc_id,
                name=npc_name,
                basic_info=patch_info,
            )
        user_id = int(
            (resolved_char.get("user_id") if isinstance(resolved_char, dict) else 0)
            or (session.get("host_user_id") if isinstance(session, dict) else 0)
            or 0
        )
        if total_xp > 0 and user_id and bool(persisted):
            # Do not pass a potentially stale `char` snapshot so multiple NPCs in one turn accumulate cleanly.
            levels_gained = list(
                db.add_xp(
                    user_id,
                    total_xp,
                    session_id=int(session_id),
                    character_id=eff_char_id or None,
                )
                or []
            )

    return {
        "affinity_xp": int(affinity_xp),
        "dossier_xp": int(dossier_xp),
        "total_xp": int(total_xp),
        "new_affinity_tiers": new_tiers,
        "new_dossier_stages": new_stages,
        "dossier_attr_stage": int(new_stage),
        "levels_gained": levels_gained,
    }


def extract_player_social_intents(ctx: _SocialPostTurnContext) -> None:
    """Resolve turn-level romantic/intimate/confession/affection/gift flags onto `ctx`."""
    from game_engine.core import (
        PLAYER_INTERCOURSE_ACTION_KEYWORDS,
        PLAYER_INTIMATE_ACTION_KEYWORDS,
        PLAYER_ORAL_ACTION_KEYWORDS,
        PLAYER_ROMANTIC_ACTION_KEYWORDS,
        matches_keyword_boundary,
    )
    from mechanics.narrative.scene.intent import IntentCategory, IntentContext, resolve_action_intent
    from mechanics.social.relationships.relationships_engine import is_romantic_confession_intent
    from mechanics.world.venues.mobility import get_session_dialogue_partners

    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    # Determine if overall player action check was successful
    overall_check_success = True
    for a in actions:
        a_check = a.get("check")
        if a_check:
            if not is_check_success(a_check, default_if_none=True):
                overall_check_success = False

    # Check player action intent
    is_player_romantic_action = False
    is_player_intimate_action = False
    is_player_oral_action = False
    is_player_intercourse_action = False
    is_player_confession_action = False
    is_player_affection_action = False
    affection_target_npc = None
    gift_target_npc = None
    gift_item_name = None
    confession_target_npc = None
    for a in actions:
        a_lbl = str(a.get("label", ""))
        a_chk = a.get("check")
        chk_ok = is_check_success(a_chk, default_if_none=True)
        
        sess = session or {}
        _sess_dps = get_session_dialogue_partners(sess)
        ctx_a = IntentContext(
            dialogue_partner=_sess_dps[0] if _sess_dps else "",
            dialogue_partners=_sess_dps,
            current_zone=sess.get("current_location", ""),
            present_npcs=[game_engine._get_npc_name(n) for n in (sess.get("current_npcs") or []) if n],
            scenario=scen_key
        )
        parsed_a = resolve_action_intent(a, ctx_a)

        _primary_dp = _sess_dps[0] if _sess_dps else None
        # Check Layer 1, 2, 3 confession intent
        is_conf = (a.get("intent") == "romantic_confession") or (parsed_a.category == IntentCategory.ROMANTIC_CONFESSION) or is_romantic_confession_intent(a_lbl)
        if is_conf:
            target_cand = a.get("target_npc") or parsed_a.target_entity or _primary_dp
            confession_target_npc = target_cand
            if chk_ok:
                is_player_confession_action = True
                is_player_romantic_action = True
            else:
                # Failed confession check -> 3-turn cooldown to prevent repetitive spam
                if session_id and target_cand:
                    db.set_confession_cooldown(session_id, target_cand, turns=3)

        # Check Affection Touch intent
        if parsed_a.category == IntentCategory.AFFECTION_TOUCH:
            affection_target_npc = a.get("target_npc") or parsed_a.target_entity or _primary_dp
            if chk_ok:
                is_player_affection_action = True
                is_player_romantic_action = True

        # Check Gift Offer intent
        if parsed_a.category == IntentCategory.GIFT_OFFER or a.get("sub_intent") == "gift_offer":
            gift_target_npc = a.get("target_npc") or parsed_a.target_entity or _primary_dp
            gift_item_name = parsed_a.sub_target or parsed_a.metadata.get("item_name", "Gift")

        # Check Intimate Act intent
        a_sub = str(a.get("sub_intent") or parsed_a.sub_target or "").lower()
        if parsed_a.category == IntentCategory.INTIMATE_ACT or a_sub in ("intercourse", "oral_give", "oral_receive", "anal_give", "anal_receive"):
            if chk_ok:
                is_player_intimate_action = True
                if a_sub == "intercourse":
                    is_player_intercourse_action = True
                elif a_sub in ("oral_give", "oral_receive"):
                    is_player_oral_action = True
                elif a_sub in ("anal_give", "anal_receive"):
                    is_player_intimate_action = True

        if chk_ok:
            if matches_keyword_boundary(a_lbl, PLAYER_ROMANTIC_ACTION_KEYWORDS, allow_negated=False) or is_conf:
                is_player_romantic_action = True
            if matches_keyword_boundary(a_lbl, PLAYER_INTIMATE_ACTION_KEYWORDS, allow_negated=False):
                is_player_intimate_action = True
            is_oral_act = matches_keyword_boundary(a_lbl, PLAYER_ORAL_ACTION_KEYWORDS, allow_negated=False) or (a_sub in ("oral_give", "oral_receive"))
            if is_oral_act:
                is_player_oral_action = True
                is_player_intimate_action = True
            is_anal_act = (a_sub in ("anal_give", "anal_receive")) or matches_keyword_boundary(a_lbl, ("anal", "ass", "pegged", "pegging", "backdoor"), allow_negated=False)
            if is_anal_act:
                is_player_intimate_action = True
            has_explicit_penetration = matches_keyword_boundary(a_lbl, ("dick", "cock", "shaft", "penis", "have sex", "make love", "penetrate", "fuck", "creampie", "breed"), allow_negated=False)
            if matches_keyword_boundary(a_lbl, PLAYER_INTERCOURSE_ACTION_KEYWORDS, allow_negated=False) or a_sub == "intercourse":
                if (not is_oral_act and not is_anal_act) or (has_explicit_penetration and not is_anal_act):
                    is_player_intercourse_action = True

    # Process explicit relationship updates from LLM outcome
    ctx.narrative_text = get_combined_narrative(outcome)
    _pre_intimate_info = (outcome.get("_pre_turn_intimacy") if isinstance(outcome, dict) else None) or {}
    _pre_act_classified = str((_pre_intimate_info.get("action_classified") or {}).get("act_type") or "").lower()
    _has_pre_turn_pipeline = isinstance(outcome, dict) and (
        outcome.get("_pre_turn_social") is not None or outcome.get("_pre_turn_intimacy") is not None
    )
    _block_prose_milestone_scrape = bool(
        _has_pre_turn_pipeline
        and _pre_act_classified in ("", "none", "foreplay_nongenital")
        and not (is_player_intercourse_action or is_player_oral_action or is_player_intimate_action)
    )
    if _block_prose_milestone_scrape:
        # Pre-turn deterministic pipeline verified this turn is NOT an explicit sexual act;
        # do not allow LLM narrative metaphors to trigger false virginity/experience milestones.
        combined_check_text = " ".join(str(a.get("label", "")) for a in actions).lower()
    else:
        combined_check_text = (
            " ".join(str(a.get("label", "")) for a in actions) + " " + ctx.narrative_text
        ).lower()
    _v50_turn_num = _resolve_current_turn_1based(session, outcome)
    ctx.overall_check_success = overall_check_success
    ctx.is_player_romantic_action = is_player_romantic_action
    ctx.is_player_intimate_action = is_player_intimate_action
    ctx.is_player_oral_action = is_player_oral_action
    ctx.is_player_intercourse_action = is_player_intercourse_action
    ctx.is_player_confession_action = is_player_confession_action
    ctx.is_player_affection_action = is_player_affection_action
    ctx.affection_target_npc = affection_target_npc
    ctx.gift_target_npc = gift_target_npc
    ctx.gift_item_name = gift_item_name
    ctx.confession_target_npc = confession_target_npc
    ctx.combined_check_text = combined_check_text
    ctx.v50_turn_num = _v50_turn_num



def apply_npc_milestones_persistence_and_ripples(
    ctx: _SocialPostTurnContext,
    prep: _NpcRelUpdatePrep,
) -> None:
    """Evaluate NPC milestones, D6 romance guard, contact/roster persistence, ties, and sibling ripples."""
    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    first_char_name = ctx.first_char_name
    _sc_slot = ctx.sc_slot
    _quest_linked_lows = ctx.quest_linked_lows
    _closed_world_sess = ctx.closed_world_sess
    party_names = ctx.party_names
    processed_npcs = ctx.processed_npcs
    narrative_text = ctx.narrative_text
    combined_check_text = ctx.combined_check_text
    overall_check_success = ctx.overall_check_success
    is_player_romantic_action = ctx.is_player_romantic_action
    is_player_intimate_action = ctx.is_player_intimate_action
    is_player_oral_action = ctx.is_player_oral_action
    is_player_intercourse_action = ctx.is_player_intercourse_action
    is_player_confession_action = ctx.is_player_confession_action
    is_player_affection_action = ctx.is_player_affection_action
    affection_target_npc = ctx.affection_target_npc
    gift_target_npc = ctx.gift_target_npc
    gift_item_name = ctx.gift_item_name
    confession_target_npc = ctx.confession_target_npc

    rel = prep.rel
    npc_name = prep.npc_name
    n_low = prep.n_low
    contact = prep.contact
    existing_wr = prep.existing_wr
    delta = prep.delta
    is_child_target = prep.is_child_target
    traits = prep.traits
    prefs = prep.prefs
    track = prep.track
    existing_track = prep.existing_track
    intercourse_exp = prep.intercourse_exp
    oral_exp = prep.oral_exp
    milestone_ev = prep.milestone_ev
    custom_summary = prep.custom_summary
    is_confession_target_npc = prep.is_confession_target_npc
    app_dict = prep.app_dict
    new_mem: str | None = None

    single_update = len(outcome.get("relationship_updates", [])) == 1
    raw_contact_score = int(
        contact.get("relationship_score", 0)
        if contact
        else ((existing_wr or {}).get("affinity_score") or 0)
    )
    from mechanics.intimacy import is_romantic_milestone_str
    if is_child_target:
        new_mem = (
            custom_summary.strip()
            if (
                isinstance(custom_summary, str)
                and custom_summary.strip()
                and not is_romantic_milestone_str(custom_summary)
            )
            else None
        )
        track = "platonic"
        is_intimate_act = False
        confession_too_early = False
        resolved_milestone_ev = ""
        from mechanics.intimacy.appearance import _CHILD_STRIPPED_INTIMATE_KEYS
        for _ck_child in _CHILD_STRIPPED_INTIMATE_KEYS:
            app_dict.pop(_ck_child, None)
        app_dict.pop("openness", None)
        app_dict.pop("intimate_memories", None)
    else:
        (
            new_mem,
            current_intercourse,
            current_oral,
            current_manual,
            track,
            is_intimate_act,
            delta_boost,
        ) = _evaluate_npc_milestones(
            npc_name=npc_name,
            app_dict=app_dict,
            track=track,
            milestone_ev=milestone_ev,
            custom_summary=custom_summary,
            intercourse_exp=intercourse_exp,
            oral_exp=oral_exp,
            actions=actions,
            narrative_text="",
            overall_check_success=overall_check_success,
            is_player_romantic_action=is_player_romantic_action,
            is_player_intimate_action=is_player_intimate_action,
            is_player_oral_action=is_player_oral_action,
            is_player_intercourse_action=is_player_intercourse_action,
            is_player_confession_action=is_player_confession_action,
            is_player_affection_action=is_player_affection_action,
            affection_target_npc=affection_target_npc,
            gift_target_npc=gift_target_npc,
            gift_item_name=gift_item_name,
            confession_target_npc=confession_target_npc,
            first_char_name=first_char_name,
            session=session,
            single_update=single_update,
            combined_check_text=combined_check_text,
            current_score=raw_contact_score,
        )
        confession_too_early = bool(app_dict.pop("_confession_too_early", False))
        accepted_bid_rom = bool(app_dict.pop("_accepted_bid_romantic_promotion", False))
        resolved_milestone_ev = str(app_dict.pop("_resolved_milestone_event", "") or "").strip()
        if confession_too_early:
            delta = 2
            track = existing_track
            new_mem = None
            resolved_milestone_ev = ""
        elif delta_boost and delta == 0:
            delta = delta_boost

        # Strict romance track guard (D6): Cold player confessions/dates require pre-turn score >= 100;
        # accepting an NPC's proactive confession/date bid unlocks romantic track at score >= 80.
        if track == "romantic" and existing_track != "romantic":
            has_rom_promotion = (
                (is_player_confession_action and is_confession_target_npc and overall_check_success)
                or (resolved_milestone_ev in ("confession", "date") and overall_check_success)
            )
            min_rom_score = 80 if (accepted_bid_rom and not is_child_target) else 100
            if confession_too_early or not has_rom_promotion or raw_contact_score < min_rom_score:
                track = existing_track

        app_dict["intercourse_experience"] = current_intercourse
        app_dict["oral_experience"] = current_oral
        app_dict["manual_experience"] = current_manual

    # Synchronize computed deterministic affinity delta with outcome object
    rel["delta_score"] = delta

    processed_npcs.add(npc_name.lower().strip())
    if contact and contact.get("name"):
        processed_npcs.add(contact["name"].lower().strip())
    npc_given_tok = namegen.get_given_name(npc_name).lower().strip() if npc_name else ""
    if npc_given_tok and len(npc_given_tok) >= 2 and npc_given_tok not in namegen.NAME_PARTICLES_AND_HONORIFICS:
        # Only add bare given name if no other contact shares it
        processed_npcs.add(f"__given__:{npc_given_tok}")

    rel_binfo = {}
    for k in ("role", "description", "faction", "club", "club_role", "grade", "race", "gender"):
        val = rel.get(k)
        if val not in (None, "", "None", "Unknown", [], {}):
            rel_binfo[k] = val

    rel_race = rel.get("race", "")
    rel_gender = rel.get("gender", "")
    if not rel_race and contact and contact.get("race"):
        rel_race = contact.get("race")
    if not rel_gender and contact and contact.get("gender"):
        rel_gender = contact.get("gender")

    rom_mem = new_mem if (not is_child_target and new_mem and is_romantic_milestone_str(new_mem)) else None
    gen_mem = new_mem if (new_mem and not is_romantic_milestone_str(new_mem)) else None
    if not gen_mem and custom_summary and not (rom_mem and rom_mem == custom_summary):
        if not is_romantic_milestone_str(custom_summary):
            gen_mem = custom_summary.strip()
        elif not is_child_target and not rom_mem and not confession_too_early:
            rom_mem = custom_summary.strip()

    from mechanics.social.relationships.relationships_engine import is_contact_eligible, should_promote_roster_npc_to_contact
    is_c_promoted_parent = bool(
        contact
        and (
            contact.get("household_role") in ("father", "mother")
            or (contact.get("basic_info") or {}).get("is_adult_family")
        )
    )
    if not is_c_promoted_parent and not is_contact_eligible(name=npc_name, role=rel_binfo.get("role", ""), description=rel_binfo.get("description", ""), scenario=scen_key, session_id=session_id):
        if existing_wr and session_id:
            db.record_world_roster_interaction(
                session_id,
                existing_wr.get("npc_id") or npc_name,
                delta_score=0,
                discovered_slot=_sc_slot,
                met_in_person=True,
                turn_number=_resolve_current_turn_1based(session, outcome),
            )
        m_val = rel.get("mannerisms") or (app_dict.get("mannerisms") if isinstance(app_dict, dict) else "") or ""
        db.upsert_lorebook_entity(
            session_id=session_id,
            entity_type="person",
            name=npc_name,
            description=rel_binfo.get("description", ""),
            traits=traits,
            mannerisms=m_val,
            race=rel_race,
            appearance=app_dict if app_dict else {},
            gender=rel_gender,
        )
        return

    turn_num = _resolve_current_turn_1based(session, outcome)
    upserted = None
    if existing_wr is not None and session_id:
        c_binfo_wr = (
            dict(contact.get("basic_info") or {})
            if isinstance(contact, dict) and isinstance(contact.get("basic_info"), dict)
            else {}
        )
        c_score_now = int(contact.get("relationship_score") or 0) if contact else 0
        wr_score_now = int(existing_wr.get("affinity_score") or 0)
        roster_delta = (
            (max(c_score_now, wr_score_now) + delta) - wr_score_now
            if contact is not None
            else delta
        )
        upd_wr = db.record_world_roster_interaction(
            session_id,
            existing_wr.get("npc_id") or npc_name,
            delta_score=roster_delta,
            discovered_slot=_sc_slot,
            met_in_person=True,
            turn_number=turn_num,
        ) or existing_wr
        m_val_wr = rel.get("mannerisms") or (app_dict.get("mannerisms") if isinstance(app_dict, dict) else "") or ""
        db.upsert_lorebook_entity(
            session_id=session_id,
            entity_type="person",
            name=upd_wr.get("name") or npc_name,
            description=rel_binfo.get("description", ""),
            traits=traits,
            mannerisms=m_val_wr,
            race=rel_race,
            appearance=app_dict if app_dict else {},
            gender=rel_gender,
        )
        wr_binfo = dict(upd_wr.get("basic_info") or {})
        has_prom_turn = bool(
            contact
            and (contact.get("promoted_from_roster_turn") is not None or c_binfo_wr.get("promoted_from_roster_turn") is not None)
        )
        if contact is not None and str(upd_wr.get("tier_status") or "").lower() == "promoted" and has_prom_turn:
            upserted = db.upsert_contact(
                session_id=session_id,
                character_id=first_char_id,
                npc_id=contact.get("npc_id") or npc_name,
                name=contact.get("name") or npc_name,
                basic_info=rel_binfo if rel_binfo else None,
                delta_score=delta,
                track=track,
                new_traits=traits,
                new_preferences=prefs,
                race=rel_race,
                gender=rel_gender,
                appearance=app_dict if app_dict else None,
                new_memory=rom_mem,
                new_general_memory=gen_mem,
                narrative_text=narrative_text,
            )
        else:
            has_q_link = (n_low in _quest_linked_lows) or bool(rel.get("has_quest_link"))
            is_p_member = n_low in party_names
            is_fam_wr = bool(
                rel.get("is_adult_family")
                or wr_binfo.get("is_adult_family")
                or wr_binfo.get("cohabiting_family") is True
                or c_binfo_wr.get("is_adult_family")
                or c_binfo_wr.get("cohabiting_family") is True
                or str(upd_wr.get("origin") or "").lower() == "household"
            )
            exch_wr = bool(
                rel.get("exchanged_contact")
                or wr_binfo.get("exchanged_contact")
                or wr_binfo.get("has_contact_info") is True
                or c_binfo_wr.get("exchanged_contact")
                or c_binfo_wr.get("has_contact_info") is True
            )
            peer_wr = bool(
                rel.get("added_via_peerpulse")
                or wr_binfo.get("added_via_peerpulse")
                or c_binfo_wr.get("added_via_peerpulse")
            )
            do_promote, promo_reason = should_promote_roster_npc_to_contact(
                upd_wr,
                affinity=int(upd_wr.get("affinity_score") or 0),
                exchanged_contact=exch_wr,
                added_via_peerpulse=peer_wr,
                has_quest_link=has_q_link,
                in_party=is_p_member,
                is_family=is_fam_wr,
                scenario=scen_key,
                session_id=session_id,
            )
            if do_promote:
                has_ci = bool(
                    is_fam_wr
                    or exch_wr
                    or peer_wr
                    or wr_binfo.get("has_contact_info") is True
                    or c_binfo_wr.get("has_contact_info") is True
                )
                upserted = _promote_roster_npc_to_contact(
                    session_id,
                    first_char_id,
                    npc_name,
                    upd_wr,
                    reason=promo_reason or "affinity",
                    has_contact_info=has_ci,
                    turn_num=turn_num,
                    rel_binfo=rel_binfo,
                    track=track,
                    traits=traits,
                    prefs=prefs,
                    race=rel_race,
                    gender=rel_gender,
                    appearance=app_dict,
                    rom_mem=rom_mem,
                    gen_mem=gen_mem,
                    narrative_text=narrative_text,
                )
            elif contact is not None:
                upserted = db.upsert_contact(
                    session_id=session_id,
                    character_id=first_char_id,
                    npc_id=contact.get("npc_id") or npc_name,
                    name=contact.get("name") or npc_name,
                    basic_info=rel_binfo if rel_binfo else None,
                    delta_score=delta,
                    track=track,
                    new_traits=traits,
                    new_preferences=prefs,
                    race=rel_race,
                    gender=rel_gender,
                    appearance=app_dict if app_dict else None,
                    new_memory=rom_mem,
                    new_general_memory=gen_mem,
                    narrative_text=narrative_text,
                )
    elif contact is None and _closed_world_sess and session_id:
        probe_dict = {
            "name": npc_name,
            "role": rel_binfo.get("role", ""),
            "description": rel_binfo.get("description", ""),
            "affinity_score": delta,
            "has_quest_link": (n_low in _quest_linked_lows) or bool(rel.get("has_quest_link")),
        }
        do_prom_fallback, _ = should_promote_roster_npc_to_contact(
            probe_dict,
            affinity=delta,
            has_quest_link=bool(probe_dict["has_quest_link"]),
            in_party=(n_low in party_names),
            scenario=scen_key,
            session_id=session_id,
        )
        if do_prom_fallback:
            upserted = db.upsert_contact(
                session_id=session_id,
                character_id=first_char_id,
                npc_id=npc_name,
                name=npc_name,
                basic_info=rel_binfo if rel_binfo else None,
                delta_score=delta,
                track=track,
                new_traits=traits,
                new_preferences=prefs,
                race=rel_race,
                gender=rel_gender,
                appearance=app_dict if app_dict else None,
                new_memory=rom_mem,
                new_general_memory=gen_mem,
                narrative_text=narrative_text,
            )
        else:
            m_val_fb = rel.get("mannerisms") or (app_dict.get("mannerisms") if isinstance(app_dict, dict) else "") or ""
            db.upsert_lorebook_entity(
                session_id=session_id,
                entity_type="person",
                name=npc_name,
                description=rel_binfo.get("description", ""),
                traits=traits,
                mannerisms=m_val_fb,
                race=rel_race,
                appearance=app_dict if app_dict else {},
                gender=rel_gender,
            )
    else:
        upserted = db.upsert_contact(
            session_id=session_id,
            character_id=first_char_id,
            npc_id=npc_name,
            name=npc_name,
            basic_info=rel_binfo if rel_binfo else None,
            delta_score=delta,
            track=track,
            new_traits=traits,
            new_preferences=prefs,
            race=rel_race,
            gender=rel_gender,
            appearance=app_dict if app_dict else None,
            new_memory=rom_mem,
            new_general_memory=gen_mem,
            narrative_text=narrative_text,
        )

    cur_day_val = int((session or {}).get("current_day") or 1)
    cur_loc_val = str(outcome.get("location") or (session or {}).get("current_location") or "")

    if not is_child_target and session_id and resolved_milestone_ev and upserted:
        try:
            from mechanics.intimacy.ledger import (
                is_physical_milestone_event,
                record_intimate_turn_encounter,
            )
            u_dict = upserted if isinstance(upserted, dict) else {}
            _rec_mem, _ = record_intimate_turn_encounter(
                session_id=session_id,
                character_id=str(u_dict.get("npc_id") or (contact or {}).get("npc_id") or npc_name),
                character_name=str(u_dict.get("name") or npc_name),
                character_gender=str(u_dict.get("gender") or rel_gender or "female"),
                partner_id="player",
                partner_name=first_char_name,
                milestone_event=resolved_milestone_ev,
                turn_number=turn_num,
                day_number=cur_day_val,
                location=cur_loc_val,
                custom_summary=rom_mem or gen_mem or None,
            )
            if isinstance(outcome, dict) and _rec_mem is not None and is_physical_milestone_event(resolved_milestone_ev):
                outcome["_physical_intimate_event_recorded"] = True
                outcome["_intimate_event_recorded"] = True
        except Exception as _led_err:
            log.warning("Failed to record intimate turn encounter for %s: %s", npc_name, _led_err)

    from mechanics.intimacy.desire_room import is_session_in_desire_room

    _in_des_ripples = is_session_in_desire_room(session, session_id=session_id)
    if not is_child_target and not _in_des_ripples and session_id and track == "romantic" and existing_track != "romantic":
        try:
            import mechanics.social.relationships.relationship_graph as rg
            from mechanics.social.relationships.scandal import classify_pair_scandal as _classify_pair_sc
            u_dict = upserted if isinstance(upserted, dict) else {}
            c_npc_id = str(u_dict.get("npc_id") or (contact or {}).get("npc_id") or npc_name)
            c_key = rg.canonical_person_key(c_npc_id)
            _kin_rel = rg.get_kinship_relation(session_id, "player", c_key)
            _is_player_init = bool(ctx.is_player_romantic_action or ctx.is_player_intimate_action or ctx.is_player_confession_action or ctx.is_player_intercourse_action or ctx.is_player_oral_action)
            if _kin_rel == "sibling" and not _is_player_init:
                db.update_contact_track(session_id, c_npc_id, existing_track or "platonic", character_id=first_char_id)
            else:
                _sc_factions = db.get_factions(session_id) or []
                _sc_ties = [dict(r) for r in (db.get_session_active_social_ties(session_id) or [])]
                _lead_pc = {"name": first_char_name}
                if isinstance(session, dict) and session.get("host_user_id"):
                    _lead_pc = db.get_character(int(session["host_user_id"]), session_id=session_id) or _lead_pc
                _sc_info = _classify_pair_sc(
                    session,
                    _lead_pc,
                    u_dict or contact or {"name": npc_name},
                    factions=_sc_factions,
                    social_ties=_sc_ties,
                    kinship_relation=_kin_rel,
                )
                cur_player_p = rg.get_current_partner(session_id, "player")
                player_has_other_partner = bool(cur_player_p and cur_player_p.get("person_key") != c_key)
                if not player_has_other_partner:
                    rg.end_tie(session_id, "player", c_key, rg.TIETYPE_AFFAIR, turn=turn_num, reason="promoted_to_dating", materialize=False)
                _tie_kwargs: dict = {
                    "closeness": 80,
                    "turn": turn_num,
                    "origin": "gameplay",
                    "supersede": not player_has_other_partner,
                    "allow_player_sibling_taboo": bool(_kin_rel == "sibling" and _is_player_init),
                }
                if _sc_info and _sc_info.get("scandal_type"):
                    _tie_kwargs["visibility"] = "secret"
                    _tie_kwargs["metadata"] = {
                        "scandal_type": str(_sc_info["scandal_type"]),
                        "witnessed_by": [],
                        "hushed_by": [],
                    }
                rg.form_tie(
                    session_id,
                    "player",
                    c_key,
                    rg.TIETYPE_DATING,
                    **_tie_kwargs,
                )
                rg.materialize_and_save_relations(session_id, c_npc_id)
        except Exception as _tie_err:
            log.warning("Failed to form romantic tie for %s: %s", npc_name, _tie_err)

    updated_contact = db.get_contact(session_id, npc_name, first_char_id)
    if updated_contact and session_id:
        _p0_ms = ctx.party[0][0] if (ctx.party and isinstance(ctx.party[0], (tuple, list)) and ctx.party[0] and isinstance(ctx.party[0][0], dict)) else (ctx.party[0] if (ctx.party and isinstance(ctx.party[0], dict)) else None)
        _npc_low_ms = npc_name.lower().strip()
        _per_examined_ms = any(
            is_check_success(a.get("check"), default_if_none=False)
            and (
                str(a.get("prop_action") or "").strip().lower() in ("examine", "inspect", "investigate")
                or str(a.get("intent") or "").strip().lower() in ("examine", "investigate")
                or str(a.get("stat") or "").strip().upper() == "PER"
            )
            and (
                _npc_low_ms in str(a.get("label") or "").lower()
                or _npc_low_ms == str(a.get("target_npc") or "").strip().lower()
            )
            for a in (actions or ())
            if isinstance(a, dict)
        )
        evaluate_social_milestone_xp(
            session_id,
            updated_contact,
            player_char=_p0_ms,
            session=session,
            first_char_id=first_char_id,
            per_examined=_per_examined_ms,
            is_in_party=(n_low in party_names),
        )
        updated_contact = db.get_contact(session_id, npc_name, first_char_id)
    # Breakup handling: If affinity plunges into negative territory (< 0), demote romantic track to platonic
    if updated_contact and str(updated_contact.get("track", "")).lower() == "romantic" and updated_contact.get("relationship_score", 0) < 0:
        db.update_contact_track(session_id, npc_name, "platonic", character_id=first_char_id)
        try:
            import mechanics.social.relationships.relationship_graph as rg
            npc_key = rg.canonical_person_key(updated_contact.get("npc_id") or npc_name)
            rg.end_all_romantic_ties(session_id, "player", npc_key, turn=turn_num, reason="affinity_collapse")
            c_npc_id = updated_contact.get("npc_id") or npc_name
            rg.materialize_and_save_relations(session_id, c_npc_id)
        except Exception as e:
            up_rels = updated_contact.get("relations") or {}
            up_rels["romance"] = {"status": "Single", "current_partner": None}
            db.update_contact_relations(session_id, npc_name, up_rels, character_id=first_char_id)

        db.upsert_contact(
            session_id=session_id,
            character_id=first_char_id,
            npc_id=npc_name,
            name=npc_name,
            new_general_memory=f"{first_char_name} and {npc_name} broke up due to falling relationship affinity."
        )

    # Phase 2: Cross-Sibling Affinity & Milestone Ripples (Dual-Scope)
    if _in_des_ripples:
        return

    sibling_name = None
    if "school" in scen_key:
        try:
            s_roster = db.get_school_roster(session_id)
            for s_ent in s_roster:
                if s_ent.get("name", "").lower() == npc_name.lower() and s_ent.get("sibling_name"):
                    sibling_name = s_ent.get("sibling_name")
                    break
        except Exception:
            pass

    if not sibling_name and contact:
        try:
            c_rels = contact.get("relations") or {}
            for fam in c_rels.get("family", []):
                rel_lbl_low = str(fam.get("relation", "")).lower()
                if any(k in rel_lbl_low for k in ("brother", "sister", "sibling", "twin")):
                    sib_g = "female" if "sister" in rel_lbl_low else ("male" if "brother" in rel_lbl_low else "")
                    sibling_name = fam.get("name") or namegen.format_cultural_full_name(
                        str(fam.get("first_name", "")).strip(),
                        str(fam.get("surname", "")).strip(),
                        gender=sib_g,
                        deterministic_seed=f"sib_fallback_{npc_name}",
                    ).strip()
                    if sibling_name:
                        break
        except Exception:
            pass

    if sibling_name and sibling_name.lower() != npc_name.lower():
        existing_sib_c = db.get_contact(session_id, sibling_name, first_char_id)
        sib_binfo = None if existing_sib_c else {"offscreen_ripple_only": True}
        # 1. Severe Hostility Ripple (delta <= -5 ripples as -2 protective friction)
        if delta <= -5:
            db.update_relationship_score(session_id, sibling_name, -2, character_id=first_char_id)
            db.upsert_contact(
                session_id=session_id,
                character_id=first_char_id,
                npc_id=sibling_name,
                name=sibling_name,
                basic_info=sib_binfo,
                new_general_memory=f"{first_char_name} was hostile towards my sibling {npc_name}."
            )
        # 2. Romantic Milestone Ripple (accepted confession / dating awareness)
        elif not is_child_target and track == "romantic" and existing_track != "romantic" and overall_check_success and delta > 0:
            db.upsert_contact(
                session_id=session_id,
                character_id=first_char_id,
                npc_id=sibling_name,
                name=sibling_name,
                basic_info=sib_binfo,
                new_general_memory=f"{first_char_name} and {npc_name} started dating."
            )



def scan_active_contacts_for_milestones(ctx: _SocialPostTurnContext) -> None:
    """Scan unprocessed active session contacts explicitly targeted by player social/intimate acts."""
    from game_engine.core import matches_keyword_boundary
    from mechanics.social.relationships.relationships_engine import is_romantic_confession_intent

    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    first_char_name = ctx.first_char_name
    overall_check_success = ctx.overall_check_success
    is_player_romantic_action = ctx.is_player_romantic_action
    is_player_intimate_action = ctx.is_player_intimate_action
    is_player_oral_action = ctx.is_player_oral_action
    is_player_intercourse_action = ctx.is_player_intercourse_action
    is_player_confession_action = ctx.is_player_confession_action
    is_player_affection_action = ctx.is_player_affection_action
    affection_target_npc = ctx.affection_target_npc
    gift_target_npc = ctx.gift_target_npc
    gift_item_name = ctx.gift_item_name
    confession_target_npc = ctx.confession_target_npc
    processed_npcs = ctx.processed_npcs
    combined_check_text = ctx.combined_check_text
    # Automated Deterministic Milestone Scanner for active session contacts (strictly scoped to target NPC)
    if overall_check_success and (is_player_romantic_action or is_player_intimate_action or is_player_intercourse_action or is_player_oral_action):
        session_contacts = db.get_contacts(session_id, first_char_id, resolve_relations=False, ensure_scene=False)
        contact_peer_names = [sc.get("name", "") for sc in session_contacts if sc.get("name")]
        given_counts: dict[str, int] = {}
        for sc_nm in contact_peer_names:
            gv = namegen.get_given_name(sc_nm).lower().strip()
            if gv:
                given_counts[gv] = given_counts.get(gv, 0) + 1
        conf_toks = namegen.get_unique_person_tokens(confession_target_npc, peer_names=contact_peer_names, min_len=2) if confession_target_npc else set()
        for c in session_contacts:
            if _is_child_npc_for_social(contact=c, scen_key=scen_key):
                continue
            c_name = c.get("name", "")
            c_name_lower = c_name.lower().strip() if c_name else ""
            c_given = namegen.get_given_name(c_name).lower().strip() if c_name else ""
            c_toks = namegen.get_unique_person_tokens(c_name, peer_names=contact_peer_names, min_len=2) if c_name else set()
            
            is_processed = (c_name_lower in processed_npcs) or (
                bool(c_given) and given_counts.get(c_given, 0) == 1 and f"__given__:{c_given}" in processed_npcs
            )
            # Must be the explicit target of action or dialogue partner
            is_target = any(
                (
                    c_name_lower in str(a.get("label", "")).lower()
                    or any(matches_keyword_boundary(str(a.get("label", "")).lower(), tok) for tok in c_toks if len(tok) >= 2)
                    or str(a.get("target_npc") or "").lower().strip() == c_name_lower
                    or str(a.get("target_npc") or "").lower().strip() in c_toks
                )
                for a in actions
            ) or bool(session and game_engine.is_dialogue_partner(c_name, session=session)) or bool(
                confession_target_npc and (c_name_lower == confession_target_npc.lower().strip() or bool(c_toks & conf_toks))
            )
            
            if c_name and not is_processed and is_target:
                app_dict = dict(c.get("appearance", {}))
                orig_track = c.get("track", "platonic")
                orig_app = dict(app_dict)
                raw_c_score = int(c.get("relationship_score", 0) or 0)

                (
                    new_mem,
                    current_intercourse,
                    current_oral,
                    current_manual,
                    track,
                    is_intimate_act,
                    _delta_boost,
                ) = _evaluate_npc_milestones(
                    npc_name=c_name,
                    app_dict=app_dict,
                    track=orig_track,
                    milestone_ev="",
                    custom_summary=None,
                    intercourse_exp="",
                    oral_exp="",
                    actions=actions,
                    narrative_text="",
                    overall_check_success=overall_check_success,
                    is_player_romantic_action=is_player_romantic_action,
                    is_player_intimate_action=is_player_intimate_action,
                    is_player_oral_action=is_player_oral_action,
                    is_player_intercourse_action=is_player_intercourse_action,
                    is_player_confession_action=is_player_confession_action,
                    is_player_affection_action=is_player_affection_action,
                    affection_target_npc=affection_target_npc,
                    gift_target_npc=gift_target_npc,
                    gift_item_name=gift_item_name,
                    confession_target_npc=confession_target_npc,
                    first_char_name=first_char_name,
                    session=session,
                    single_update=False,
                    combined_check_text=combined_check_text,
                    current_score=raw_c_score,
                )

                is_conf_target = (
                    bool(confession_target_npc and (c_name_lower == confession_target_npc.lower().strip() or bool(c_toks & conf_toks)))
                    or any(
                        (is_romantic_confession_intent(str(a.get("label", ""))) or a.get("intent") == "romantic_confession")
                        and (
                            c_name_lower in str(a.get("label", "")).lower()
                            or any(matches_keyword_boundary(str(a.get("label", "")).lower(), tok) for tok in c_toks if len(tok) >= 2)
                        )
                        for a in (actions or [])
                    )
                    or (not confession_target_npc and is_target)
                )

                scan_confession_early = bool(app_dict.pop("_confession_too_early", False))
                accepted_bid_rom_scan = bool(app_dict.pop("_accepted_bid_romantic_promotion", False))
                resolved_scan_ev = str(app_dict.pop("_resolved_milestone_event", "") or "").strip()
                scan_delta = 2 if scan_confession_early else 0
                if scan_confession_early:
                    track = orig_track
                    new_mem = None
                    resolved_scan_ev = ""

                if track == "romantic" and orig_track != "romantic":
                    has_rom_scan = (
                        (is_player_confession_action and is_conf_target and overall_check_success)
                        or (resolved_scan_ev in ("confession", "date") and overall_check_success)
                    )
                    scan_is_child = _is_child_npc_for_social(contact=c, scen_key=scen_key)
                    min_rom_score = 80 if (accepted_bid_rom_scan and not scan_is_child) else 100
                    if scan_confession_early or not has_rom_scan or raw_c_score < min_rom_score:
                        track = orig_track

                app_dict["intercourse_experience"] = current_intercourse
                app_dict["oral_experience"] = current_oral
                app_dict["manual_experience"] = current_manual

                changed = bool(new_mem) or (track != orig_track) or (app_dict != orig_app) or bool(resolved_scan_ev) or scan_delta != 0

                if changed:
                    from mechanics.intimacy import is_romantic_milestone_str
                    rom_mem = new_mem if (new_mem and is_romantic_milestone_str(new_mem)) else None
                    gen_mem = new_mem if (new_mem and not is_romantic_milestone_str(new_mem)) else None
                    upserted_scan = db.upsert_contact(
                        session_id=session_id,
                        character_id=first_char_id,
                        npc_id=c_name,
                        name=c_name,
                        delta_score=scan_delta,
                        track=track,
                        appearance=app_dict,
                        new_memory=rom_mem,
                        new_general_memory=gen_mem,
                    )
                    turn_num_scan = _resolve_current_turn_1based(session, outcome)
                    if session_id and resolved_scan_ev:
                        try:
                            from mechanics.intimacy.ledger import (
                                is_physical_milestone_event,
                                record_intimate_turn_encounter,
                            )
                            u_sc = upserted_scan if isinstance(upserted_scan, dict) else {}
                            _rec_mem_sc, _ = record_intimate_turn_encounter(
                                session_id=session_id,
                                character_id=str(u_sc.get("npc_id") or c.get("npc_id") or c_name),
                                character_name=str(u_sc.get("name") or c_name),
                                character_gender=str(u_sc.get("gender") or c.get("gender") or "female"),
                                partner_id="player",
                                partner_name=first_char_name,
                                milestone_event=resolved_scan_ev,
                                turn_number=turn_num_scan,
                                day_number=int((session or {}).get("current_day") or 1),
                                location=str(outcome.get("location") or (session or {}).get("current_location") or ""),
                                custom_summary=rom_mem or gen_mem or None,
                            )
                            if isinstance(outcome, dict) and _rec_mem_sc is not None and is_physical_milestone_event(resolved_scan_ev):
                                outcome["_physical_intimate_event_recorded"] = True
                                outcome["_intimate_event_recorded"] = True
                        except Exception as _led_err2:
                            log.warning("Failed to record scanned intimate encounter for %s: %s", c_name, _led_err2)
                    if session_id and track == "romantic" and orig_track != "romantic":
                        try:
                            import mechanics.social.relationships.relationship_graph as rg
                            from mechanics.social.relationships.scandal import classify_pair_scandal as _classify_pair_sc2
                            c_npc_id = str((upserted_scan or {}).get("npc_id") or c.get("npc_id") or c_name)
                            c_key_sc = rg.canonical_person_key(c_npc_id)
                            _kin_rel2 = rg.get_kinship_relation(session_id, "player", c_key_sc)
                            _is_p_init2 = bool(is_player_romantic_action or is_player_intimate_action or is_player_confession_action or is_player_intercourse_action or is_player_oral_action)
                            if _kin_rel2 == "sibling" and not _is_p_init2:
                                db.update_contact_track(session_id, c_npc_id, orig_track or "platonic", character_id=first_char_id)
                            else:
                                _sc_fac2 = db.get_factions(session_id) or []
                                _sc_ties2 = [dict(r) for r in (db.get_session_active_social_ties(session_id) or [])]
                                _lead_pc2 = {"name": first_char_name}
                                if isinstance(session, dict) and session.get("host_user_id"):
                                    _lead_pc2 = db.get_character(int(session["host_user_id"]), session_id=session_id) or _lead_pc2
                                _sc_info2 = _classify_pair_sc2(
                                    session,
                                    _lead_pc2,
                                    (upserted_scan or c),
                                    factions=_sc_fac2,
                                    social_ties=_sc_ties2,
                                    kinship_relation=_kin_rel2,
                                )
                                _tie_kw2: dict = {
                                    "closeness": 80,
                                    "turn": turn_num_scan,
                                    "origin": "gameplay",
                                    "supersede": False,
                                    "allow_player_sibling_taboo": bool(_kin_rel2 == "sibling" and _is_p_init2),
                                }
                                if _sc_info2 and _sc_info2.get("scandal_type"):
                                    _tie_kw2["visibility"] = "secret"
                                    _tie_kw2["metadata"] = {
                                        "scandal_type": str(_sc_info2["scandal_type"]),
                                        "witnessed_by": [],
                                        "hushed_by": [],
                                    }
                                rg.form_tie(
                                    session_id,
                                    "player",
                                    c_key_sc,
                                    rg.TIETYPE_DATING,
                                    **_tie_kw2,
                                )
                                rg.materialize_and_save_relations(session_id, c_npc_id)
                        except Exception:
                            pass



def check_immediate_secret_affair_discovery(ctx: _SocialPostTurnContext) -> None:
    """Check immediate co-located secret affair discovery and trigger breakup penalty if caught."""
    from mechanics.intimacy.desire_room import is_session_in_desire_room

    session_id = ctx.session_id
    session = ctx.session
    if is_session_in_desire_room(session, session_id=session_id):
        return
    outcome = ctx.outcome
    first_char_id = ctx.first_char_id
    first_char_name = ctx.first_char_name
    present_npc_names = ctx.present_npc_names
    is_player_romantic_action = ctx.is_player_romantic_action
    is_player_intimate_action = ctx.is_player_intimate_action
    is_player_intercourse_action = ctx.is_player_intercourse_action
    is_player_oral_action = ctx.is_player_oral_action
    # Phase 2.4 (A2): Immediate Secret Affair Discovery when Primary Partner is Co-Located
    if session_id and present_npc_names:
        try:
            import mechanics.social.relationships.relationship_graph as rg
            primary_partner = rg.get_current_partner(session_id, "player")
            if primary_partner:
                prim_key = str(primary_partner.get("person_key") or "")
                prim_disp = str(primary_partner.get("display_name") or prim_key.replace("_", " ").title()).strip()
                prim_npc_id = rg.resolve_npc_id_for_person(session_id, prim_key) or prim_disp
                prim_in_scene = (
                    prim_disp.lower() in present_npc_names
                    or prim_key.replace("_", " ") in present_npc_names
                    or prim_npc_id.lower().replace("_", " ") in present_npc_names
                )
                if prim_in_scene:
                    affair_ties = rg.get_secret_affairs(session_id, "player") or []
                    caught_affair_name = ""
                    # Check 1: Active secret affair partner co-located during intimate/romantic action
                    if is_player_romantic_action or is_player_intimate_action or is_player_intercourse_action or is_player_oral_action:
                        for af in affair_ties:
                            af_key = str(af.get("person_key") or "")
                            af_disp = str(af.get("display_name") or af_key.replace("_", " ").title()).strip()
                            if af_key != prim_key and (
                                af_disp.lower() in present_npc_names
                                or af_key.replace("_", " ") in present_npc_names
                            ):
                                caught_affair_name = af_disp
                                break
                    # Check 2: Intimate ledger event recorded this turn with someone other than primary partner
                    if not caught_affair_name:
                        turn_num_now = _resolve_current_turn_1based(session, outcome)
                        with db.get_conn() as _conn:
                            cheat_row = _conn.execute(
                                """SELECT character_id FROM intimate_events
                                   WHERE session_id = ? AND turn_number = ? AND event_origin = 'gameplay'
                                     AND partner_id = 'player'
                                     AND act_type IN ('intercourse', 'oral', 'manual', 'anal', 'kiss', 'confession', 'date')""",
                                (session_id, turn_num_now),
                            ).fetchone()
                        if cheat_row:
                            ch_key = rg.canonical_person_key(cheat_row["character_id"])
                            if ch_key and ch_key != prim_key:
                                ch_person = rg.get_person_by_key(session_id, ch_key)
                                caught_affair_name = str((ch_person or {}).get("display_name") or ch_key.replace("_", " ").title())

                    if caught_affair_name:
                        turn_num_now = _resolve_current_turn_1based(session, outcome)
                        db.update_relationship_score(session_id, prim_npc_id, -40, character_id=first_char_id)
                        db.update_contact_track(session_id, prim_npc_id, "platonic", character_id=first_char_id)
                        rg.end_all_romantic_ties(session_id, "player", prim_key, turn=turn_num_now, reason="caught_cheating")
                        rg.materialize_and_save_relations(session_id, prim_npc_id)
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=first_char_id,
                            npc_id=prim_npc_id,
                            name=prim_disp,
                            track="platonic",
                            new_general_memory=f"Caught {first_char_name} cheating in person with {caught_affair_name} and angrily ended their relationship.",
                        )
                        notices = outcome.setdefault("system_notices", [])
                        if isinstance(notices, list):
                            notices.append(f"💔 {prim_disp} caught {first_char_name} with {caught_affair_name}! (-40 Affinity, Relationship Ended)")
        except Exception as _affair_err:
            log.warning("Immediate affair discovery check failed: %s", _affair_err)



def finalize_v50_social_turn_state(ctx: _SocialPostTurnContext, *, snapshot_db: bool = True) -> None:
    """Finalize v50 social turn state, ambient pills, and mood payload on outcome."""
    session_id = ctx.session_id
    session = ctx.session
    outcome = ctx.outcome
    actions = ctx.actions
    party = ctx.party
    first_char_id = ctx.first_char_id
    all_scene_npcs = ctx.all_scene_npcs
    _v50_handled_npcs = ctx.v50_handled_npcs
    _v50_pills = ctx.v50_pills
    _v50_latest_mood = ctx.v50_latest_mood
    _v50_turn_num = ctx.v50_turn_num
    is_player_intimate_action = ctx.is_player_intimate_action
    is_player_intercourse_action = ctx.is_player_intercourse_action
    is_player_oral_action = ctx.is_player_oral_action
    if session_id:
        try:
            from mechanics.social.relationships import consequences as _v50_fin_conseq
            _v50_fin_conseq.finalize_v50_social_turn(
                session_id=session_id,
                character_id=first_char_id,
                outcome=outcome,
                session=session,
                actions=actions,
                party=party,
                all_scene_npcs=all_scene_npcs,
                handled_npc_ids=_v50_handled_npcs,
                accumulated_pills=_v50_pills,
                latest_mood=_v50_latest_mood,
                is_intimate_turn=bool(is_player_intimate_action or is_player_intercourse_action or is_player_oral_action),
                turn_number=_v50_turn_num,
                snapshot_db=snapshot_db,
            )
        except Exception as _v50_fin_err:
            log.warning("v50 social turn finalization failed: %s", _v50_fin_err)

