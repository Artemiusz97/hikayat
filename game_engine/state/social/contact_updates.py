"""Per-NPC scene tracking, fallback affinity deltas, and relationship update preparation.

Belongs here: scene NPC roster tracking, deterministic social affinity delta calculation, v50 metering, and Tier-1 disclosures.
Does not belong here: milestone romance promotion, sibling ripples, or pre-turn commitments/factions.
"""
from __future__ import annotations

import logging
import re
import sqlite3
from typing import Any

import db
import game_engine
from content import namegen, scenario_data
from content.scenario_data import is_mechanic_enabled

from ..helpers import get_combined_narrative, is_check_success
from ..reducers import _resolve_current_turn_1based
from .helpers import (
    _NpcRelUpdatePrep,
    _SocialPostTurnContext,
    _is_child_npc_for_social,
    _promote_roster_npc_to_contact,
    _resolve_player_social_impression_bonus,
)

log = logging.getLogger(__name__)


def _get_or_load_social_seasonal_ctx(ctx: _SocialPostTurnContext) -> dict[str, Any]:
    if not ctx._seasonal_context_loaded:
        ctx._seasonal_context_loaded = True
        sid_val = int(ctx.session_id or 0)
        if sid_val > 0 and isinstance(ctx.session, dict):
            try:
                from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

                ctx.seasonal_context = resolve_session_seasonal_mechanics_context(
                    sid_val,
                    ctx.session,
                    present_npcs=ctx.all_scene_npcs or ctx.session.get("current_npcs"),
                    party=ctx.party,
                    in_combat=bool(ctx.session.get("in_combat")),
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                ctx.seasonal_context = {}
        else:
            ctx.seasonal_context = {}
    return ctx.seasonal_context or {}


def track_scene_npcs_and_fallback_affinity(ctx: _SocialPostTurnContext) -> None:
    """Track present scene NPCs in `world_roster` and append fallback social affinity deltas."""
    session_id = ctx.session_id
    session = ctx.session
    party = ctx.party
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    # Track present scene NPCs in Step 1 world_roster and only promote to contacts when qualified
    party_names: set[str] = set()
    all_scene_npcs: list[Any] = []
    _quest_linked_lows: set[str] = set()
    _sc_slot: tuple[str, str, str] | None = None
    _closed_world_sess = False
    if session_id:
        try:
            for _q in (db.get_session_quests(session_id, status="active", resolve_schedule=False) or []):
                if not isinstance(_q, dict):
                    continue
                for _qk in ("giver_name", "target_npc", "quest_giver"):
                    _qv = str(_q.get(_qk) or "").strip().lower()
                    if _qv:
                        _quest_linked_lows.add(_qv)
                for _wp in (_q.get("waypoints") or []):
                    if isinstance(_wp, dict) and not _wp.get("completed"):
                        for _wk in ("target_npc", "npc_name", "target_entity"):
                            _wv = str(_wp.get(_wk) or "").strip().lower()
                            if _wv:
                                _quest_linked_lows.add(_wv)
        except Exception:
            pass
        try:
            from mechanics.world.presence.schedule_blocks import get_time_block_key, is_weekend
            _sc_day = max(1, int((session or {}).get("current_day") or 1))
            _sc_min = int((session or {}).get("current_minute") if (session or {}).get("current_minute") is not None else 480)
            _sc_loc = str(outcome.get("location") or (session or {}).get("current_location") or "")
            _sc_dk = "weekend" if is_weekend(_sc_day) else "weekday"
            _sc_bk = get_time_block_key(_sc_min)
            if _sc_bk and _sc_loc:
                _sc_slot = (_sc_dk, _sc_bk, _sc_loc)
        except Exception:
            _sc_slot = None

    from mechanics.narrative.scene.intent import (
        IntentCategory,
        is_contact_exchange_action,
        resolve_action_intent,
    )
    if is_mechanic_enabled(scen_key, "contact_list") or is_mechanic_enabled(scen_key, "relationship_meter"):
        enemy_list = game_engine.get_active_enemies(outcome) or game_engine.get_active_enemies(session)
        enemy_names = {game_engine._get_npc_name(e).lower() for e in enemy_list if e}
        _cbt_res_sc = outcome.get("_combat_result") if isinstance(outcome, dict) and isinstance(outcome.get("_combat_result"), dict) else {}
        for _el_k in ("dead_enemies", "surrendered_enemies"):
            for _en_nm in (_cbt_res_sc.get(_el_k) or ()):
                if isinstance(_en_nm, str) and _en_nm.strip():
                    enemy_names.add(_en_nm.strip().lower())
        party_names = set()
        for c in (party or []):
            if isinstance(c, (list, tuple)) and c and isinstance(c[0], dict) and c[0].get("name"):
                party_names.add(str(c[0]["name"]).strip().lower())
            elif isinstance(c, dict) and c.get("name"):
                party_names.add(str(c["name"]).strip().lower())

        all_scene_npcs = list(outcome.get("npcs_present") or (session.get("current_npcs", []) if session else []))
        for ent in (outcome.get("new_entities") or []):
            if isinstance(ent, dict) and ent.get("type", "person").lower() == "person":
                all_scene_npcs.append(ent)

        from mechanics.world.venues.mobility import get_session_dialogue_partners
        active_partners = get_session_dialogue_partners(outcome)
        raw_scene_narrative = get_combined_narrative(outcome)
        _sc_turn_num = _resolve_current_turn_1based(session, outcome)
        _wr_by_low: dict = {}
        try:
            for _wr in (db.get_world_roster(session_id, include_legacy_rosters=False) or []):
                if isinstance(_wr, dict) and _wr.get("name"):
                    _wr_by_low[str(_wr["name"]).strip().lower()] = _wr
        except Exception:
            _wr_by_low = {}
        try:
            _closed_world_sess = bool(_wr_by_low or (db.get_session_world_nodes(session_id) or []))
        except Exception:
            _closed_world_sess = bool(_wr_by_low)

        _preloaded_contacts_sc = db.get_contacts(session_id, first_char_id, resolve_relations=False, ensure_scene=False) if session_id else []
        _preloaded_c_by_low: dict[str, dict[str, Any]] = {}
        for _pc_row in (_preloaded_contacts_sc or []):
            if isinstance(_pc_row, dict):
                _pc_nm = str(_pc_row.get("name") or "").strip().lower()
                _pc_nid = str(_pc_row.get("npc_id") or "").strip().lower()
                if _pc_nm and _pc_nm not in _preloaded_c_by_low:
                    _preloaded_c_by_low[_pc_nm] = _pc_row
                if _pc_nid and _pc_nid not in _preloaded_c_by_low:
                    _preloaded_c_by_low[_pc_nid] = _pc_row
        _dirty_contact_lows_sc: set[str] = set()
        existing_ru_names = {
            str(ru.get("npc_name") or ru.get("name") or "").lower().strip()
            for ru in (outcome.get("relationship_updates") or [])
            if isinstance(ru, dict)
        }

        _deferred_roster_writes: list[tuple[str, Any]] = []
        for npc in all_scene_npcs:
            n_name = game_engine._get_npc_name(npc)
            if not n_name or n_name.lower() == "none" or n_name.lower() in enemy_names or n_name.lower() in party_names:
                continue

            if namegen.is_collective_entity_name(n_name):
                continue
            disp = str(npc.get("disposition", "")).lower() if isinstance(npc, dict) else ""
            is_dialogue = game_engine.is_dialogue_partner(n_name, active_partners) or game_engine.is_dialogue_partner(n_name, [str(a.get("label", "")) for a in (actions or [])])
            if namegen.is_generic_role_name(n_name) and not is_dialogue and disp not in ("friendly", "companion", "ally"):
                continue

            n_low_sc = n_name.lower().strip()
            n_slug_sc = n_low_sc.replace(" ", "_")
            if isinstance(npc, dict) and npc.get("pending_enemy_promotion"):
                engaged_pending = (
                    is_dialogue
                    or n_low_sc in existing_ru_names
                    or any(
                        str(a.get("target_npc") or a.get("target_name") or "").strip().lower() == n_low_sc
                        for a in (actions or ())
                        if isinstance(a, dict)
                    )
                )
                if not engaged_pending:
                    continue
                is_ce_pending = (
                    n_low_sc in party_names
                    or any(
                        is_check_success(a)
                        and str(a.get("target_npc") or a.get("target_name") or "").strip().lower() == n_low_sc
                        and is_contact_exchange_action(str(a.get("label") or a.get("custom_action_text") or ""))
                        for a in (actions or ())
                        if isinstance(a, dict)
                    )
                )
                from .enemy_promotion import promote_enemy_to_npc as _promote_pending_npc
                _promote_pending_npc(
                    session_id,
                    npc.get("_pending_promotion_enemy") or npc,
                    session if isinstance(session, dict) else {},
                    outcome_kind=str(npc.get("promotion_outcome") or "spared"),
                    turn_number=_sc_turn_num,
                    add_to_contacts=is_ce_pending,
                )
                npc.pop("pending_enemy_promotion", None)
                npc.pop("_pending_promotion_enemy", None)
                continue
            if n_low_sc in _dirty_contact_lows_sc:
                existing_c = db.get_contact(session_id, n_name, first_char_id, resolve_relations=False)
            else:
                existing_c = _preloaded_c_by_low.get(n_low_sc) or _preloaded_c_by_low.get(n_slug_sc)
                if existing_c is None and session_id:
                    existing_c = db.get_contact(session_id, n_name, first_char_id, resolve_relations=False)
            wr_entry = _wr_by_low.get(n_low_sc) or (
                db.get_world_roster_npc(session_id, n_name, include_legacy_rosters=True) if session_id else None
            )
            if not existing_c and not wr_entry and namegen.is_generic_enemy_name_v2(n_name):
                continue

            n_role = (npc.get("role") if isinstance(npc, dict) else "") or (wr_entry.get("role") if wr_entry else "") or ""
            n_desc = (npc.get("description") if isinstance(npc, dict) else "") or ""
            n_srt = (npc.get("social_role_type") if isinstance(npc, dict) else "") or ""
            promoted_parent = None
            if session_id:
                try:
                    import mechanics.characters.genealogy as genealogy
                    promoted_parent = genealogy.maybe_promote_scene_parent(session_id, n_name)
                    if promoted_parent:
                        existing_c = db.get_contact(session_id, n_name, first_char_id, resolve_relations=False) or existing_c
                except Exception:
                    promoted_parent = None

            is_promoted_parent = bool(
                promoted_parent
                or (existing_c and (existing_c.get("household_role") in ("father", "mother") or (existing_c.get("basic_info") or {}).get("is_adult_family")))
            )
            import mechanics.social.relationships.relationships_engine as relationships
            is_eligible_sc = is_promoted_parent or relationships.is_contact_eligible(
                name=npc if isinstance(npc, dict) else n_name,
                role=n_role,
                description=n_desc,
                scenario=scen_key,
                session_id=session_id,
                social_role_type=n_srt,
            )
            if not is_eligible_sc:
                if wr_entry and session_id:
                    _wr_key_inelig = wr_entry.get("npc_id") or n_name
                    if ctx.deferred_tail_writes is not None:
                        ctx.deferred_tail_writes.append((
                            "callable",
                            lambda _sid=session_id, _wk=_wr_key_inelig, _sl=_sc_slot, _tn=_sc_turn_num: db.record_world_roster_interaction(
                                _sid,
                                _wk,
                                delta_score=0,
                                discovered_slot=_sl,
                                met_in_person=True,
                                turn_number=_tn,
                            ),
                        ))
                    else:
                        db.record_world_roster_interaction(
                            session_id,
                            _wr_key_inelig,
                            delta_score=0,
                            discovered_slot=_sc_slot,
                            met_in_person=True,
                            turn_number=_sc_turn_num,
                        )
                continue

            is_party = n_low_sc in party_names
            has_q_link = n_low_sc in _quest_linked_lows
            should_prom_sc, promo_reason_sc = relationships.should_promote_roster_npc_to_contact(
                wr_entry or existing_c or (npc if isinstance(npc, dict) else {"name": n_name}),
                affinity=max(
                    int((existing_c or {}).get("relationship_score") or 0),
                    int((wr_entry or {}).get("affinity_score") or 0),
                ),
                has_quest_link=has_q_link,
                in_party=is_party,
                is_family=is_promoted_parent,
                scenario=scen_key,
                session_id=session_id,
            )

            n_traits = (npc.get("traits") if isinstance(npc, dict) else []) or []
            n_prefs = (npc.get("preferences") if isinstance(npc, dict) else []) or []
            n_race = (npc.get("race") if isinstance(npc, dict) else "") or ""
            n_gender = (npc.get("gender") if isinstance(npc, dict) else "") or ""
            n_app = (npc.get("appearance") if isinstance(npc, dict) else {}) or {}

            basic_info = {"met_in_person": True}
            if isinstance(npc, dict):
                import mechanics.characters.rosters.roster_tags as _rt_sc

                _sc_ag = _rt_sc.normalize_age_group(npc.get("age_group"))
                if not _sc_ag and npc.get("age") not in (None, "", "None", "Unknown"):
                    _sc_ag = _rt_sc.age_group_from_numeric_age(npc.get("age"), race=n_race)
                if _sc_ag:
                    basic_info["age_group"] = _sc_ag
                for k in ("role", "occupation", "description", "faction", "club", "club_role", "grade", "clique", "age", "location", "mannerisms", "motivation", "disposition"):
                    val = npc.get(k)
                    if val not in (None, "", "None", "Unknown", [], {}):
                        basic_info[k] = val
            if scenario_data.is_anomalous_incursions_scenario(scen_key):
                try:
                    from mechanics.characters.rosters.anomalous_npc_tags import classify_anomalous_npc_tag
                    t_tag = classify_anomalous_npc_tag(npc if isinstance(npc, dict) else {"name": n_name, "role": n_role, "description": n_desc}, session_id=session_id, scen_key=scen_key)
                    basic_info["anomalous_npc_tag"] = t_tag
                    basic_info["is_special_agent"] = (t_tag == "special_agent")
                except Exception:
                    pass

            _wr_promoted_sc = False
            if existing_c:
                c_binfo_sc = existing_c.get("basic_info") if isinstance(existing_c.get("basic_info"), dict) else {}
                c_prom_turn = existing_c.get("promoted_from_roster_turn") or c_binfo_sc.get("promoted_from_roster_turn")
                needs_wr_prom = bool(
                    wr_entry
                    and (str(wr_entry.get("tier_status") or "").lower() != "promoted" or c_prom_turn is None)
                    and should_prom_sc
                )
                if needs_wr_prom and wr_entry:
                    _prom_has_info = bool(
                        is_promoted_parent
                        or c_binfo_sc.get("has_contact_info") is True
                        or c_binfo_sc.get("exchanged_contact")
                        or c_binfo_sc.get("added_via_peerpulse")
                        or (wr_entry.get("basic_info") or {}).get("has_contact_info") is True
                        or (wr_entry.get("basic_info") or {}).get("exchanged_contact")
                        or (wr_entry.get("basic_info") or {}).get("added_via_peerpulse")
                    )
                    if ctx.deferred_tail_writes is not None:
                        _op_fn = (
                            lambda _sid=session_id,
                            _fc=first_char_id,
                            _nn=n_name,
                            _wr=wr_entry,
                            _pr=promo_reason_sc or "scene",
                            _hi=_prom_has_info,
                            _tn=_sc_turn_num,
                            _bi=dict(basic_info),
                            _tr=list(n_traits),
                            _pf=list(n_prefs),
                            _rc=n_race,
                            _gd=n_gender,
                            _ap=dict(n_app) if isinstance(n_app, dict) else n_app,
                            _nt=raw_scene_narrative,
                            _sl=_sc_slot: _promote_roster_npc_to_contact(
                                _sid,
                                _fc,
                                _nn,
                                _wr,
                                reason=_pr,
                                has_contact_info=_hi,
                                turn_num=_tn,
                                rel_binfo=_bi,
                                traits=_tr,
                                prefs=_pf,
                                race=_rc,
                                gender=_gd,
                                appearance=_ap,
                                narrative_text=_nt,
                                discovered_slot=_sl,
                            )
                        )
                        ctx.pending_passive_ops.append((n_low_sc, _op_fn))
                    else:
                        _promote_roster_npc_to_contact(
                            session_id,
                            first_char_id,
                            n_name,
                            wr_entry,
                            reason=promo_reason_sc or "scene",
                            has_contact_info=_prom_has_info,
                            turn_num=_sc_turn_num,
                            rel_binfo=basic_info,
                            traits=n_traits,
                            prefs=n_prefs,
                            race=n_race,
                            gender=n_gender,
                            appearance=n_app,
                            narrative_text=raw_scene_narrative,
                            discovered_slot=_sc_slot,
                        )
                        _dirty_contact_lows_sc.add(n_low_sc)
                    _wr_promoted_sc = True
                elif is_party or is_promoted_parent or relationships.is_unlocked_contact(existing_c, party_names):
                    if ctx.deferred_tail_writes is not None:
                        _op_fn = (
                            lambda _sid=session_id,
                            _fc=first_char_id,
                            _nid=existing_c.get("npc_id") or n_name,
                            _cn=existing_c.get("name") or n_name,
                            _bi=dict(basic_info) if basic_info else None,
                            _tr=list(n_traits),
                            _pf=list(n_prefs),
                            _rc=n_race,
                            _gd=n_gender,
                            _ap=dict(n_app) if isinstance(n_app, dict) and n_app else (n_app if n_app else None),
                            _nt=raw_scene_narrative: db.upsert_contact(
                                session_id=_sid,
                                character_id=_fc,
                                npc_id=_nid,
                                name=_cn,
                                basic_info=_bi,
                                delta_score=0,
                                track="platonic",
                                new_traits=_tr,
                                new_preferences=_pf,
                                race=_rc,
                                gender=_gd,
                                appearance=_ap,
                                narrative_text=_nt,
                            )
                        )
                        ctx.pending_passive_ops.append((n_low_sc, _op_fn))
                    else:
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=first_char_id,
                            npc_id=existing_c.get("npc_id") or n_name,
                            name=existing_c.get("name") or n_name,
                            basic_info=basic_info if basic_info else None,
                            delta_score=0,
                            track="platonic",
                            new_traits=n_traits,
                            new_preferences=n_prefs,
                            race=n_race,
                            gender=n_gender,
                            appearance=n_app if n_app else None,
                            narrative_text=raw_scene_narrative,
                        )
                        _dirty_contact_lows_sc.add(n_low_sc)
            elif should_prom_sc:
                if wr_entry:
                    _promote_roster_npc_to_contact(
                        session_id,
                        first_char_id,
                        n_name,
                        wr_entry,
                        reason=promo_reason_sc or "scene",
                        has_contact_info=bool(
                            is_promoted_parent
                            or (wr_entry.get("basic_info") or {}).get("has_contact_info") is True
                            or (wr_entry.get("basic_info") or {}).get("exchanged_contact")
                            or (wr_entry.get("basic_info") or {}).get("added_via_peerpulse")
                        ),
                        turn_num=_sc_turn_num,
                        rel_binfo=basic_info,
                        traits=n_traits,
                        prefs=n_prefs,
                        race=n_race,
                        gender=n_gender,
                        appearance=n_app,
                        narrative_text=raw_scene_narrative,
                        discovered_slot=_sc_slot,
                    )
                    _dirty_contact_lows_sc.add(n_low_sc)
                    _wr_promoted_sc = True
                else:
                    db.upsert_contact(
                        session_id=session_id,
                        character_id=first_char_id,
                        npc_id=n_name,
                        name=n_name,
                        basic_info=basic_info if basic_info else None,
                        delta_score=0,
                        track="platonic",
                        new_traits=n_traits,
                        new_preferences=n_prefs,
                        race=n_race,
                        gender=n_gender,
                        appearance=n_app if n_app else None,
                        narrative_text=raw_scene_narrative,
                    )
                    _dirty_contact_lows_sc.add(n_low_sc)
            elif wr_entry:
                # Keep Step 1 world_roster NPC in Known Characters (Lorebook), NOT in contacts
                wr_bi = wr_entry.get("basic_info") if isinstance(wr_entry.get("basic_info"), dict) else {}
                lore_desc_sc = str(basic_info.get("description") or wr_bi.get("description") or "").strip()
                lore_traits_sc = n_traits if n_traits else list(wr_entry.get("traits") or [])
                lore_man_sc = str(basic_info.get("mannerisms") or wr_bi.get("mannerisms") or "").strip()
                lore_race_sc = n_race or str(wr_entry.get("race") or wr_bi.get("race") or "").strip()
                lore_app_sc = n_app if n_app else (wr_entry.get("appearance") if isinstance(wr_entry.get("appearance"), dict) else {})
                lore_gender_sc = n_gender or str(wr_entry.get("gender") or wr_bi.get("gender") or "").strip()
                if ctx.deferred_tail_writes is not None:
                    ctx.deferred_tail_writes.append((
                        "callable",
                        lambda _sid=session_id,
                        _nm=n_name,
                        _desc=lore_desc_sc,
                        _tr=list(lore_traits_sc),
                        _man=lore_man_sc,
                        _rc=lore_race_sc,
                        _app=(dict(lore_app_sc) if isinstance(lore_app_sc, dict) else lore_app_sc),
                        _gd=lore_gender_sc: db.upsert_lorebook_entity(
                            session_id=_sid,
                            entity_type="person",
                            name=_nm,
                            description=_desc,
                            traits=_tr,
                            mannerisms=_man,
                            race=_rc,
                            appearance=_app,
                            gender=_gd,
                        ),
                    ))
                else:
                    db.upsert_lorebook_entity(
                        session_id=session_id,
                        entity_type="person",
                        name=n_name,
                        description=lore_desc_sc,
                        traits=lore_traits_sc,
                        mannerisms=lore_man_sc,
                        race=lore_race_sc,
                        appearance=lore_app_sc,
                        gender=lore_gender_sc,
                    )
            if wr_entry and session_id and not _wr_promoted_sc:
                _wr_key_end = wr_entry.get("npc_id") or n_name
                if ctx.deferred_tail_writes is not None:
                    _deferred_roster_writes.append((
                        "callable",
                        lambda _sid=session_id, _wk=_wr_key_end, _sl=_sc_slot, _tn=_sc_turn_num: db.record_world_roster_interaction(
                            _sid,
                            _wk,
                            delta_score=0,
                            discovered_slot=_sl,
                            met_in_person=True,
                            turn_number=_tn,
                        ),
                    ))
                else:
                    db.record_world_roster_interaction(
                        session_id,
                        _wr_key_end,
                        delta_score=0,
                        discovered_slot=_sc_slot,
                        met_in_person=True,
                        turn_number=_sc_turn_num,
                    )

        if _deferred_roster_writes and ctx.deferred_tail_writes is not None:
            ctx.deferred_tail_writes.extend(_deferred_roster_writes)

        # Deterministic Social Check & Dialogue Partner Affinity Fallback:

        for a in (actions or []):
            label = str(a.get("label", ""))
            label_low = label.lower()
            _fb_parsed = resolve_action_intent(a)
            if (
                _fb_parsed.category == IntentCategory.PHONE_CONTACT_EXCHANGE
                or is_contact_exchange_action(label)
                or (any(kw in label_low for kw in ("contact info", "phone number", "line id")) and any(kw in label_low for kw in ("ask", "exchange", "request", "add")))
            ):
                # Already handled deterministically (+8 / -1) in the PHONE_CONTACT_EXCHANGE block above.
                continue
            stat = str(a.get("stat", "NONE")).upper()
            a_check = a.get("check")
            tier = "success"
            if a_check:
                if hasattr(a_check, "tier") and a_check.tier is not None:
                    tier = str(a_check.tier).lower()
                elif isinstance(a_check, dict):
                    tier = str(a_check.get("tier", "success")).lower()
            overall_check_success = is_check_success(a_check, default_if_none=True)

            from mechanics.narrative.scene.intent import is_dialogue_exit_action
            is_exit = is_dialogue_exit_action(a)
            if is_exit:
                continue

            target_npcs = []
            import mechanics.social.relationships.relationships_engine as relationships
            for npc in all_scene_npcs:
                n_name = game_engine._get_npc_name(npc)
                if not n_name or n_name.lower() == "none" or n_name.lower() in party_names or n_name.lower() in enemy_names:
                    continue
                n_role = (npc.get("role") if isinstance(npc, dict) else "") or ""
                n_desc = (npc.get("description") if isinstance(npc, dict) else "") or ""
                if not relationships.is_contact_eligible(name=npc if isinstance(npc, dict) else n_name, role=n_role, description=n_desc, scenario=scen_key, session_id=session_id):
                    continue
                if game_engine.is_dialogue_partner(n_name, [label]) or n_name.lower() in label_low:
                    if n_name not in target_npcs:
                        target_npcs.append(n_name)

            if not target_npcs and active_partners:
                patron_names_low = {
                    game_engine._get_npc_name(n).strip().lower()
                    for n in all_scene_npcs
                    if isinstance(n, dict) and (n.get("is_patron_entity") or n.get("is_astral_communion"))
                }
                for ap in active_partners:
                    if str(ap or "").strip().lower() in patron_names_low:
                        continue
                    if not relationships.is_contact_eligible(name=ap, scenario=scen_key, session_id=session_id):
                        continue
                    if game_engine.is_dialogue_partner(ap, [label]) or ap.lower() in label_low:
                        if ap not in target_npcs:
                            target_npcs.append(ap)
                if not target_npcs:
                    target_npcs.extend([
                        ap for ap in active_partners
                        if str(ap or "").strip().lower() not in patron_names_low
                        and relationships.is_contact_eligible(name=ap, scenario=scen_key, session_id=session_id)
                    ])

            ctx.all_scene_npcs = all_scene_npcs
            for t_npc in target_npcs:
                t_low = t_npc.lower().strip()
                if namegen.is_collective_entity_name(t_npc):
                    continue
                if not any(game_engine.is_dialogue_partner(t_npc, [ru_name]) for ru_name in existing_ru_names):
                    t_contact = db.get_contact(session_id, t_npc, first_char_id, resolve_relations=False) if (session_id and first_char_id) else None
                    t_scene_npc = next((n for n in (all_scene_npcs or []) if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == t_low), None)
                    from mechanics.social.relationships.affinity_engine import calculate_social_affinity_delta
                    _imp_b, _imp_r = _resolve_player_social_impression_bonus(
                        session,
                        party,
                        target_npc_name=t_npc,
                        seasonal_ctx=_get_or_load_social_seasonal_ctx(ctx),
                    )
                    fb_delta, fb_reasons, _ = calculate_social_affinity_delta(
                        action=a,
                        npc_name=t_npc,
                        contact_data=t_contact or {},
                        scene_npc_data=t_scene_npc or {},
                        is_target_npc=True,
                        outcome_narrative=raw_scene_narrative,
                        social_impression_bonus=_imp_b,
                        social_impression_reason=_imp_r,
                    )

                    if "relationship_updates" not in outcome or not isinstance(outcome["relationship_updates"], list):
                        outcome["relationship_updates"] = []
                    outcome["relationship_updates"].append({
                        "npc_name": t_npc,
                        "delta_score": fb_delta,
                        "track": "platonic",
                        "reasons": fb_reasons,
                    })
                    existing_ru_names.add(t_low)
    ctx.party_names = party_names
    ctx.all_scene_npcs = all_scene_npcs
    ctx.quest_linked_lows = _quest_linked_lows
    ctx.sc_slot = _sc_slot
    ctx.closed_world_sess = _closed_world_sess


def flush_or_defer_passive_contact_ops(ctx: _SocialPostTurnContext) -> None:
    """Flush passive existing-contact refreshes now only for NPCs surviving relationship filtering; defer the rest."""
    if not ctx.pending_passive_ops:
        return
    surviving_ru_names = {
        str(ru.get("npc_name") or ru.get("name") or "").lower().strip()
        for ru in (ctx.outcome.get("relationship_updates") or [])
        if isinstance(ru, dict)
    }
    ops = list(ctx.pending_passive_ops)
    ctx.pending_passive_ops.clear()
    for op_low, op_fn in ops:
        if op_low in surviving_ru_names or ctx.deferred_tail_writes is None:
            op_fn()
        else:
            ctx.deferred_tail_writes.append(("callable", op_fn))



def prepare_npc_relationship_update(
    ctx: _SocialPostTurnContext,
    idx: int,
    rel: Any,
) -> _NpcRelUpdatePrep | None:
    """Compute per-NPC deterministic affinity delta, v50 metering, disclosures, and dossier discoveries."""
    if not isinstance(rel, dict):
        return None
    from game_engine.core import matches_keyword_boundary
    from mechanics.social.relationships.relationships_engine import is_romantic_confession_intent

    session_id = ctx.session_id
    session = ctx.session
    party = ctx.party
    outcome = ctx.outcome
    actions = ctx.actions
    scen_key = ctx.scen_key
    first_char_id = ctx.first_char_id
    all_scene_npcs = ctx.all_scene_npcs
    narrative_text = ctx.narrative_text
    overall_check_success = ctx.overall_check_success
    is_player_intimate_action = ctx.is_player_intimate_action
    is_player_oral_action = ctx.is_player_oral_action
    is_player_intercourse_action = ctx.is_player_intercourse_action
    is_player_confession_action = ctx.is_player_confession_action
    affection_target_npc = ctx.affection_target_npc
    gift_target_npc = ctx.gift_target_npc
    gift_item_name = ctx.gift_item_name
    confession_target_npc = ctx.confession_target_npc
    _v50_handled_npcs = ctx.v50_handled_npcs
    _v50_pills = ctx.v50_pills
    _v50_latest_mood: dict[str, Any] | None = None
    _v50_turn_num = ctx.v50_turn_num

    rel = {str(k).strip(): v for k, v in rel.items()}
    outcome["relationship_updates"][idx] = rel
    npc_name = rel.get("npc_name") or rel.get("name")
    if not (npc_name and namegen.is_valid_entity_name(npc_name)):
        return None

    n_low = npc_name.lower().strip()
    n_first = (n_low.split() or [""])[0]
    n_given = namegen.extract_first_and_last_name(npc_name)[0].lower().strip()
    n_tokens = {t for t in (n_first, n_given) if len(t) >= 3 and t not in namegen.NAME_PARTICLES_AND_HONORIFICS}

    # Check whether any action explicitly names or targets specific character(s)
    action_explicit_targets = set()
    for a in (actions or []):
        t_npc = str(a.get("target_npc") or a.get("combat_target") or "").lower().strip()
        if t_npc:
            action_explicit_targets.add(t_npc)
        lbl_low = str(a.get("label") or a.get("text") or "").lower()
        for sn in (all_scene_npcs or []):
            sn_name = str(sn.get("name") if isinstance(sn, dict) else sn).lower().strip()
            sn_first = (sn_name.split() or [""])[0]
            if sn_name and (matches_keyword_boundary(lbl_low, sn_name) or (len(sn_first) >= 3 and matches_keyword_boundary(lbl_low, sn_first))):
                action_explicit_targets.add(sn_name)

    is_directly_addressed = any(
        (matches_keyword_boundary(str(a.get("label", "")).lower(), n_low) or any(matches_keyword_boundary(str(a.get("label", "")).lower(), tok) for tok in n_tokens))
        or (str(a.get("target_npc", "")).lower().strip() in ({n_low} | n_tokens))
        for a in (actions or [])
    )

    is_special_target = bool(
        (confession_target_npc and (n_low == confession_target_npc.lower().strip() or bool(n_tokens & {(confession_target_npc.lower().split() or [""])[0], namegen.extract_first_and_last_name(confession_target_npc)[0].lower().strip()})))
        or (affection_target_npc and (n_low == affection_target_npc.lower().strip() or bool(n_tokens & {(affection_target_npc.lower().split() or [""])[0], namegen.extract_first_and_last_name(affection_target_npc)[0].lower().strip()})))
        or (gift_target_npc and (n_low == gift_target_npc.lower().strip() or bool(n_tokens & {(gift_target_npc.lower().split() or [""])[0], namegen.extract_first_and_last_name(gift_target_npc)[0].lower().strip()})))
    )

    # Determine whether npc_name is an active participant / target of the player's action
    if action_explicit_targets:
        is_target_npc = is_directly_addressed or is_special_target
    else:
        is_target_npc = (
            is_directly_addressed
            or bool(session and game_engine.is_dialogue_partner(npc_name, session=session))
            or is_special_target
        )

    # Determine whether player's action towards this NPC was hostile
    hostile_keywords = (
        "attack", "punch", "strike", "slap", "shove", "kick", "stab", "shoot",
        "insult", "mock", "belittle", "humiliate", "threaten", "intimidate",
        "steal", "rob", "pickpocket", "poison", "betray"
    )
    is_hostile_action = any(
        matches_keyword_boundary(str(a.get("label", "")).lower(), hostile_keywords, allow_negated=False)
        for a in (actions or [])
        if (matches_keyword_boundary(str(a.get("label", "")).lower(), n_low) or (len(n_first) >= 3 and matches_keyword_boundary(str(a.get("label", "")).lower(), n_first)) or str(a.get("target_npc", "")).lower().strip() in (n_low, n_first))
    )

    # Find matching action for check evaluation
    primary_action = None
    for a in (actions or []):
        if matches_keyword_boundary(str(a.get("label", "")).lower(), n_low) or (len(n_first) >= 3 and matches_keyword_boundary(str(a.get("label", "")).lower(), n_first)) or str(a.get("target_npc", "")).lower().strip() in (n_low, n_first):
            primary_action = a
            break
    if not primary_action and actions:
        primary_action = actions[0]

    contact = db.get_contact(session_id, npc_name, first_char_id, resolve_relations=False) if session_id else None
    existing_wr = (
        db.get_world_roster_npc(session_id, npc_name, include_legacy_rosters=True)
        if session_id
        else None
    )
    target_scene_npc = None
    for npc in (all_scene_npcs or []):
        if isinstance(npc, dict) and str(npc.get("name", "")).strip().lower() == n_low:
            target_scene_npc = npc
            break

    if contact:
        eval_contact = dict(contact)
    elif existing_wr:
        eval_contact = dict(existing_wr)
        eval_contact["relationship_score"] = int(existing_wr.get("affinity_score") or 0)
    else:
        eval_contact = {}
    if rel.get("new_traits"):
        eval_contact["traits"] = list(eval_contact.get("unlocked_traits") or eval_contact.get("traits") or []) + list(rel["new_traits"])
    if rel.get("new_preferences"):
        eval_contact["preferences"] = list(eval_contact.get("preferences") or []) + list(rel["new_preferences"])

    eval_action = dict(primary_action) if primary_action else {}
    if gift_item_name and not eval_action.get("item_name"):
        eval_action["item_name"] = gift_item_name
    if rel.get("delta_score") is not None:
        eval_action["suggested_delta"] = rel.get("delta_score")
    if rel.get("interaction_tone") is not None:
        eval_action["interaction_tone"] = rel.get("interaction_tone")
    if rel.get("trait_alignment") is not None:
        eval_action["trait_alignment"] = rel.get("trait_alignment")

    if (not actions or rel.get("_pre_turn_resolved")) and rel.get("delta_score") is not None:
        delta = int(rel.get("delta_score"))
        aff_reasons = ["Pre-turn deterministic social resolution"] if rel.get("_pre_turn_resolved") else ["Direct outcome update"]
        aff_breakdown = {"base_delta": delta}
    else:
        from mechanics.social.relationships.affinity_engine import (
            calculate_social_affinity_delta,
            resolve_owned_gift_item_metadata,
        )
        from mechanics.social.conversation.conversation_choices import (
            resolve_partner_conversation_profile,
            get_partner_conversation_budget_state,
            is_non_quest_social_turn_action,
        )
        from mechanics.narrative.scene.intent import is_gift_offer_action as _post_check_gift_offer

        _post_prof = resolve_partner_conversation_profile(session, npc_name, party=party, current_npcs=all_scene_npcs)
        _post_bstate = get_partner_conversation_budget_state(session, _post_prof)
        if _post_prof.get("is_private_meetup"):
            eval_action["is_private_meetup"] = True
        _imp_b, _imp_r = _resolve_player_social_impression_bonus(
            session,
            party,
            target_npc_name=npc_name,
            seasonal_ctx=_get_or_load_social_seasonal_ctx(ctx),
        )
        _eval_int = str(eval_action.get("intent") or "").lower().strip()
        _post_sub_low = str(eval_action.get("sub_intent") or "").lower().strip()
        _post_lbl_str = str(eval_action.get("label") or eval_action.get("action") or "")
        _inv_targets_chk = {
            str(x).strip().lower()
            for x in ((session or {}).get("_staged_inventory_gift_targets") or ())
            if str(x).strip()
        }
        _cid_chk = str((contact or {}).get("npc_id") or "").strip().lower()
        _cslug_chk = re.sub(r"[\s_]+", "_", n_low) if n_low else ""
        _already_staged_chk = bool(
            n_low in _inv_targets_chk
            or (_cslug_chk and _cslug_chk in _inv_targets_chk)
            or (_cid_chk and (_cid_chk in _inv_targets_chk or _cid_chk.replace("_", " ") in _inv_targets_chk))
        )
        _is_gift_eval_post = bool(
            _eval_int == "gift_offer"
            or _post_sub_low == "gift_offer"
            or bool(eval_action.get("item_name"))
            or (_post_lbl_str and _post_check_gift_offer(_post_lbl_str))
        )
        _gifted_meta_post = None
        if is_target_npc and _is_gift_eval_post and not _already_staged_chk:
            if not ctx._player_inventory_loaded:
                ctx._player_inventory_loaded = True
                if party and isinstance(party[0], (tuple, list)) and len(party[0]) > 1 and isinstance(party[0][1], list):
                    ctx.cached_player_inventory = party[0][1]
                else:
                    _p0 = party[0][0] if (party and isinstance(party[0], (tuple, list)) and isinstance(party[0][0], dict)) else (party[0] if (party and isinstance(party[0], dict)) else {})
                    _p0_uid = int(_p0.get("user_id") or 0)
                    if _p0_uid:
                        _p0_char_arg = (
                            _p0
                            if (_p0 and _p0.get("id"))
                            else ({"id": first_char_id} if first_char_id else None)
                        )
                        ctx.cached_player_inventory = db.get_inventory(
                            _p0_uid,
                            char=_p0_char_arg,
                            session_id=session_id or None,
                        )
            _gifted_meta_post = resolve_owned_gift_item_metadata(
                ctx.cached_player_inventory,
                eval_action,
                gift_name=str(gift_item_name or ""),
            )
        delta, aff_reasons, aff_breakdown = calculate_social_affinity_delta(
            action=eval_action,
            npc_name=npc_name,
            contact_data=eval_contact,
            scene_npc_data=target_scene_npc or {},
            is_target_npc=is_target_npc,
            outcome_narrative=narrative_text,
            social_impression_bonus=_imp_b,
            social_impression_reason=_imp_r,
            gifted_item_meta=_gifted_meta_post,
        )
        if (
            delta > 0
            and (
                eval_action.get("_post_budget_zero_affinity")
                or (
                    not eval_action.get("_within_social_budget")
                    and int(_post_bstate.get("remaining_budget", 3)) <= 0
                    and is_non_quest_social_turn_action(eval_action, was_already_partner=True)
                )
            )
            and _eval_int not in ("romantic_confession", "phone_contact_exchange", "gift_offer", "intimate_act")
        ):
            delta = 0
            aff_reasons.append("Daily small-talk budget exhausted (0)")
        if session_id and is_target_npc and not aff_breakdown.get("hit_disliked_gift"):
            try:
                from mechanics.narrative.scene.intent import is_gift_offer_action as _post_is_gift_offer

                _act_sub_post = str(eval_action.get("sub_intent") or "").lower().strip()
                _act_lbl_post = str(eval_action.get("label") or eval_action.get("action") or "")
                _is_gift_post = bool(
                    _eval_int == "gift_offer"
                    or _act_sub_post == "gift_offer"
                    or (_act_lbl_post and _post_is_gift_offer(_act_lbl_post))
                )
                _inv_targets_post = {
                    str(x).strip().lower()
                    for x in ((session or {}).get("_staged_inventory_gift_targets") or ())
                    if str(x).strip()
                }
                _c_npc_id_post = str((contact or {}).get("npc_id") or "").strip().lower()
                _c_slug_post = re.sub(r"[\s_]+", "_", n_low) if n_low else ""
                _already_staged_post = bool(
                    n_low in _inv_targets_post
                    or (_c_slug_post and _c_slug_post in _inv_targets_post)
                    or (_c_npc_id_post and (_c_npc_id_post in _inv_targets_post or _c_npc_id_post.replace("_", " ") in _inv_targets_post))
                )
                if _is_gift_post and not _already_staged_post:
                    from mechanics.system.calendar_context import claim_calendar_gift_bonus_for_session

                    _post_cal_gift = claim_calendar_gift_bonus_for_session(
                        int(session_id),
                        session,
                        npc_name,
                        is_disliked=False,
                        persist_db=True,
                    )
                    _post_cg_b = int(_post_cal_gift.get("bonus") or 0)
                    if _post_cg_b > 0:
                        delta += _post_cg_b
                        aff_reasons.append(
                            f"Birthday Gift Bonus (+{_post_cg_b})"
                            if _post_cal_gift.get("reason") == "birthday"
                            else f"{_post_cal_gift.get('holiday_title') or 'Festival'} Gift Bonus (+{_post_cg_b})"
                        )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _post_cg_err:
                log.debug("Post-turn calendar gift bonus skipped for %s: %s", npc_name, _post_cg_err)
    if session_id and delta > 0 and is_target_npc:
        try:
            from mechanics.world.events.spirit_realm_events import get_drifting_lanterns_affinity_bonus
            _lantern_b = get_drifting_lanterns_affinity_bonus(
                session_id, str((session or {}).get("current_node_id") or "")
            )
            if _lantern_b > 0:
                delta += _lantern_b
                aff_reasons.append(f"Tide of Drifting Lanterns (+{_lantern_b})")
        except Exception:
            pass
    rel["delta_score"] = delta
    rel["reasons"] = aff_reasons
    log.info("Deterministic Social Affinity for %s: delta=%d, breakdown=%s, reasons=%s", npc_name, delta, aff_breakdown, aff_reasons)
    if session_id and is_target_npc:
        try:
            from mechanics.social.relationships import consequences as _v50_conseq
            _v50_res = _v50_conseq.apply_v50_social_turn_for_npc(
                session_id=session_id,
                character_id=first_char_id,
                npc_name=npc_name,
                raw_delta=delta,
                action=primary_action,
                session=session,
                outcome=outcome,
                party=party,
                all_scene_npcs=all_scene_npcs,
                target_scene_npc=target_scene_npc,
                already_cushioned=bool(rel.get("_pre_turn_resolved") or aff_breakdown.get("cha_cushioned")),
                is_gift=bool(gift_target_npc and n_low == str(gift_target_npc).lower().strip()),
                gift_item_name=str(gift_item_name or ""),
                is_confession=bool(is_player_confession_action),
                is_intimate_turn=bool(is_player_intimate_action or is_player_intercourse_action or is_player_oral_action),
                turn_number=_v50_turn_num,
                contact_eligible=True,
            )
            delta = int(_v50_res.get("delta", delta))
            rel["delta_score"] = delta
            _v50_handled_npcs.add(db.canon_social_npc_id(npc_name))
            _v50_pills.extend(_v50_res.get("pills") or [])
            if _v50_res.get("mood_payload"):
                _v50_latest_mood = _v50_res["mood_payload"]
        except Exception as _v50_err:
            log.warning("v50 social turn metering failed for %s: %s", npc_name, _v50_err)

    if session_id and is_target_npc and isinstance(session, dict):
        try:
            from mechanics.characters.physical_state import canonical_actor_key
            from mechanics.social.conversation.pacing import apply_composure_delta

            _s_comp = _get_or_load_social_seasonal_ctx(ctx)
            _duo_comp = _s_comp.get("duo_umbrella") or {}
            if (
                _duo_comp.get("shared")
                and not _s_comp.get("is_indoor")
                and not _s_comp.get("is_temporal_stasis")
            ):
                _npc_ck = canonical_actor_key(npc_name)
                _sh_names = {
                    canonical_actor_key(str(_duo_comp.get("sheltered_npc_name") or "")),
                    canonical_actor_key(str(_duo_comp.get("sheltered_npc_key") or "")),
                }
                if _npc_ck and _npc_ck in _sh_names:
                    _comp_day = max(1, int((session or {}).get("current_day") or 1))
                    _raw_cm = (session or {}).get("current_minute")
                    _comp_min = int(480 if _raw_cm is None else _raw_cm)
                    apply_composure_delta(
                        int(session_id),
                        npc_name,
                        delta=1,
                        current_day=_comp_day,
                        current_minute=_comp_min,
                        scenario=scen_key,
                        turn_updated=int(_v50_turn_num or 0),
                    )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _duo_comp_err:
            log.debug("Duo umbrella composure nudge skipped for %s: %s", npc_name, _duo_comp_err)

    is_child_target = _is_child_npc_for_social(
        contact=contact,
        entity=target_scene_npc if isinstance(target_scene_npc, dict) else None,
        roster_entry=existing_wr,
        rel=rel,
        scen_key=scen_key,
    )

    traits = rel.get("new_traits", []) or []
    prefs = rel.get("new_preferences", []) or []
    track = str(rel.get("track", "")).strip().lower()
    intercourse_exp = rel.get("intercourse_experience", "")
    oral_exp = rel.get("oral_experience", "")
    intimate_rev = rel.get("intimate_revealed", False)
    milestone_ev = str(rel.get("milestone_event", "")).lower().strip()
    custom_summary = rel.get("memory_summary") or rel.get("new_memory") or rel.get("memory")

    if is_child_target:
        track = "platonic"
        intercourse_exp = ""
        oral_exp = ""
        intimate_rev = False
        if milestone_ev in (
            "first_kiss", "kiss", "date", "confession",
            "oral_give", "oral_receive", "intercourse",
            "manual", "anal", "intimacy",
        ):
            milestone_ev = ""

    existing_track = (str(contact.get("track") or "").strip().lower() if contact else "") or "platonic"

    is_confession_target_npc = (
        bool(confession_target_npc and (n_low == confession_target_npc.lower().strip() or n_first == (confession_target_npc.lower().split() or [""])[0]))
        or any(
            (is_romantic_confession_intent(str(a.get("label", ""))) or a.get("intent") == "romantic_confession")
            and (n_low in str(a.get("label", "")).lower() or (len(n_first) >= 3 and bool(re.search(rf"\b{re.escape(n_first)}\b", str(a.get("label", "")).lower()))))
            for a in (actions or [])
        )
        or (not confession_target_npc and is_target_npc)
    )

    # Strict romance track guard: Intimacy, casual inquiry, or flirting alone
    # must NEVER promote 'platonic' track to 'romantic' without an explicit
    # romantic confession/proposal or date milestone event at score >= 100.
    has_date_intent = (
        milestone_ev in ("confession", "date")
        or any(
            str(a.get("sub_intent") or "").lower().strip() in ("confession", "romantic_confession", "date")
            and is_check_success(a.get("check"), default_if_none=True)
            for a in (actions or [])
            if isinstance(a, dict)
        )
    )
    if is_child_target:
        track = "platonic"
    elif track == "romantic" and existing_track != "romantic":
        # Let _evaluate_npc_milestones be the sole promoter from non-romantic -> romantic (enforcing D6 score >= 100)
        track = existing_track
    elif not track:
        track = existing_track

    app_dict = dict(contact.get("appearance", {})) if (contact and contact.get("appearance")) else {}
    new_mem = None

    # Tier 1 Structured Intimate Disclosure Processing
    revealed_attrs = rel.get("revealed_attributes", []) or []
    if isinstance(revealed_attrs, str):
        revealed_attrs = [revealed_attrs]
    revealed_set = {str(a).lower().strip() for a in revealed_attrs if a}

    if overall_check_success and not is_child_target:
        if "sensitive_spots" in revealed_set or rel.get("sensitive_spots_revealed"):
            app_dict["sensitive_spots_revealed"] = True
        if "turn_ons" in revealed_set or rel.get("turn_ons_revealed"):
            app_dict["turn_ons_revealed"] = True
        if "turn_offs" in revealed_set or rel.get("turn_offs_revealed"):
            app_dict["turn_offs_revealed"] = True
        if "fetishes" in revealed_set or rel.get("fetishes_revealed"):
            app_dict["fetishes_revealed"] = True
        if "act_preferences" in revealed_set or rel.get("act_preferences_revealed") or "preferred_acts" in revealed_set:
            app_dict["act_preferences_revealed"] = True
        if ("demeanor" in revealed_set or "intimate_demeanor" in revealed_set) or rel.get("demeanor_revealed"):
            app_dict["demeanor_revealed"] = True
        if ("dynamic" in revealed_set or "intimate_dynamic" in revealed_set) or rel.get("dynamic_revealed"):
            app_dict["dynamic_revealed"] = True
        if ("openness" in revealed_set or "erotic_openness" in revealed_set) or rel.get("openness_revealed"):
            app_dict["openness_revealed"] = True
        if "intercourse" in revealed_set or rel.get("intercourse_revealed"):
            app_dict["intercourse_revealed"] = True
        if "oral" in revealed_set or rel.get("oral_revealed"):
            app_dict["oral_revealed"] = True
        if "manual" in revealed_set or rel.get("manual_revealed"):
            app_dict["manual_revealed"] = True
        if "anal" in revealed_set or rel.get("anal_revealed"):
            app_dict["anal_revealed"] = True
        if "all_intimate" in revealed_set or "intimate_profile" in revealed_set or intimate_rev:
            app_dict["intimate_revealed"] = True

    if rel.get("mannerisms_revealed"):
        app_dict["mannerisms_revealed"] = True

    if not is_child_target:
        # Custom intimate attribute strings if provided (strict validation; never overwrite established canon)
        from mechanics.characters.persona import is_valid_persona_attribute_string
        if is_valid_persona_attribute_string(rel.get("new_sensitive_spots")):
            if not is_valid_persona_attribute_string(app_dict.get("sensitive_spots")):
                app_dict["sensitive_spots"] = str(rel.get("new_sensitive_spots")).strip()
        if is_valid_persona_attribute_string(rel.get("new_turn_ons")):
            if not is_valid_persona_attribute_string(app_dict.get("turn_ons")):
                app_dict["turn_ons"] = str(rel.get("new_turn_ons")).strip()
        if is_valid_persona_attribute_string(rel.get("new_fetishes")):
            if not is_valid_persona_attribute_string(app_dict.get("fetishes")):
                app_dict["fetishes"] = str(rel.get("new_fetishes")).strip()
        if is_valid_persona_attribute_string(rel.get("new_act_likes")):
            if not is_valid_persona_attribute_string(app_dict.get("act_likes")):
                app_dict["act_likes"] = str(rel.get("new_act_likes")).strip()
        if is_valid_persona_attribute_string(rel.get("new_act_dislikes")):
            if not is_valid_persona_attribute_string(app_dict.get("act_dislikes")):
                app_dict["act_dislikes"] = str(rel.get("new_act_dislikes")).strip()
        if is_valid_persona_attribute_string(rel.get("new_demeanor")):
            if not is_valid_persona_attribute_string(app_dict.get("intimate_demeanor")):
                app_dict["intimate_demeanor"] = str(rel.get("new_demeanor")).strip()
        if is_valid_persona_attribute_string(rel.get("new_dynamic")):
            if not is_valid_persona_attribute_string(app_dict.get("intimate_dynamic")):
                app_dict["intimate_dynamic"] = str(rel.get("new_dynamic")).strip()
        if is_valid_persona_attribute_string(rel.get("new_openness")):
            if not is_valid_persona_attribute_string(app_dict.get("erotic_openness")):
                app_dict["erotic_openness"] = str(rel.get("new_openness")).strip()

    # Check player actions for successful intimate / personal inquiry targeting this NPC (no prose scraping)
    npc_toks = namegen.get_unique_person_tokens(npc_name, min_len=2) if npc_name else set()
    for a in actions:
        a_check = a.get("check")
        is_success = is_check_success(a_check, default_if_none=False)

        if is_success:
            a_label = str(a.get("label", "")).lower()
            a_tgt_low = str(a.get("target_npc") or "").lower().strip()
            npc_mentioned = (
                (npc_name.lower() in a_label)
                or any(matches_keyword_boundary(a_label, tok) for tok in npc_toks if len(tok) >= 2)
                or (a_tgt_low and (a_tgt_low == npc_name.lower() or a_tgt_low in npc_toks))
                or (is_target_npc and not action_explicit_targets)
            )
            if npc_mentioned:
                if not is_child_target:
                    _disc_recs: list[dict[str, str]] = []
                    from mechanics.intimacy import (
                        compute_with_you_comfort,
                        normalize_openness_tier,
                    )

                    _inq_app = app_dict or (
                        eval_contact.get("appearance")
                        if isinstance(eval_contact.get("appearance"), dict)
                        else {}
                    )
                    _inq_raw_op = _inq_app.get("erotic_openness") or _inq_app.get("openness") or "moderate"
                    _inq_tier = normalize_openness_tier(_inq_raw_op)
                    _inq_is_prude = (_inq_tier == "prude")
                    _inq_comfort = compute_with_you_comfort(
                        _inq_tier,
                        relationship_score=int(eval_contact.get("relationship_score", 0) or 0),
                        relationship_track=str(existing_track or "platonic"),
                        shared_intimate_count=len(eval_contact.get("gameplay_intimate_events") or []),
                        is_hostile=(
                            str(
                                eval_contact.get("disposition")
                                or (target_scene_npc or {}).get("disposition")
                                or ""
                            ).strip().lower()
                            == "hostile"
                        ),
                        for_dm_or_inquiry=True,
                    )
                    _inq_can_explicit = (not _inq_is_prude) or (_inq_comfort["stage"] in ("warming_up", "trusting_private"))
                    if _inq_can_explicit and any(kw in a_label for kw in ("sensitive spot", "erogenous", "touch where", "tickle")):
                        for _sp_i in [x.strip() for x in str(app_dict.get("sensitive_spots") or "").split(",") if x.strip()][:1]:
                            _sp_clean = re.sub(r'\([^)]*\)', '', _sp_i).strip()
                            if _sp_clean and _sp_clean.lower() not in ("none", "unknown"):
                                _disc_recs.append({"fact_category": "sensitive_spot", "fact_key": f"sensitive_spot:{_sp_clean.lower()}", "fact_value": _sp_clean})
                    if _inq_can_explicit and any(kw in a_label for kw in ("turn on", "turn-on", "turns her on", "turns him on", "arousal trigger", "desires")):
                        for _ds_i in [x.strip() for x in str(app_dict.get("desires_and_kinks") or app_dict.get("turn_ons") or "").split(",") if x.strip()][:1]:
                            _ds_clean = re.sub(r'\([^)]*\)', '', _ds_i).strip()
                            if _ds_clean and _ds_clean.lower() not in ("none", "unknown", "none (vanilla)"):
                                _disc_recs.append({"fact_category": "desire", "fact_key": f"desire:{_ds_clean.lower()}", "fact_value": _ds_clean})
                    if _inq_can_explicit and any(kw in a_label for kw in ("fetish", "kink", "fantasy", "roleplay in bed", "bondage")):
                        _fet_v = str(app_dict.get("fetishes") or "").strip()
                        if _fet_v and _fet_v.lower() not in ("none", "unknown", "none (vanilla)"):
                            _disc_recs.append({"fact_category": "kink", "fact_key": f"kink:{_fet_v.lower()}", "fact_value": _fet_v})
                    if _inq_can_explicit and any(kw in a_label for kw in ("like in bed", "preferred position", "bedroom preference", "likes oral", "dislikes in bed", "act dislike", "act preference", "turn off", "turn-off")):
                        for _al_i in [x.strip() for x in str(app_dict.get("act_likes") or "").split(",") if x.strip()][:1]:
                            if _al_i and _al_i.lower() not in ("none", "unknown"):
                                _disc_recs.append({"fact_category": "act_pref", "fact_key": f"act_pref:{_al_i.lower()}", "fact_value": _al_i})
                        for _to_i in [x.strip() for x in str(app_dict.get("turn_offs") or "").split(",") if x.strip()][:1]:
                            if _to_i and _to_i.lower() not in ("none", "unknown"):
                                _disc_recs.append({"fact_category": "turn_off", "fact_key": f"turn_off:{_to_i.lower()}", "fact_value": _to_i})
                    if _inq_can_explicit and any(kw in a_label for kw in ("bedroom demeanor", "intimate demeanor", "demeanor in bed")):
                        app_dict["demeanor_revealed"] = True
                        rel["demeanor_revealed"] = True
                    if _inq_can_explicit and any(kw in a_label for kw in ("intimate dynamic", "dynamic in bed", "dominant or submissive")):
                        app_dict["dynamic_revealed"] = True
                        rel["dynamic_revealed"] = True
                    if _inq_can_explicit and any(kw in a_label for kw in ("erotic openness", "intimate openness", "openness in bed", "how adventurous")):
                        _raw_inq_op = app_dict.get("erotic_openness") or app_dict.get("openness")
                        if _raw_inq_op:
                            _op_t_inq = normalize_openness_tier(_raw_inq_op)
                            _disc_recs.append({"fact_category": "openness", "fact_key": f"openness:{_op_t_inq}", "fact_value": _op_t_inq})
                    if _disc_recs and session_id:
                        try:
                            _seen_d_k: set[str] = set()
                            _dedup_d: list[dict[str, str]] = []
                            for _dr in _disc_recs:
                                if _dr["fact_key"] not in _seen_d_k:
                                    _seen_d_k.add(_dr["fact_key"])
                                    _dedup_d.append(_dr)
                            db.record_contact_dossier_discoveries(
                                int(session_id),
                                npc_name,
                                _dedup_d[:2],
                                discovered_turn=int((session or {}).get("_target_turn") or (int((session or {}).get("turn_count") or 0) + 1)),
                                primary_character_id=int(first_char_id or 0),
                                discovery_source="dialogue",
                            )
                        except (sqlite3.Error, ValueError, TypeError) as _disc_err:
                            log.warning("Dialogue dossier discovery write failed: %s", _disc_err)
                if any(kw in a_label for kw in ("observe", "watch closely", "study expression", "study her expression", "study his expression", "notice body language", "watch body language", "scrutinize", "gauge reaction")):
                    app_dict["mannerisms_revealed"] = True
                    rel["mannerisms_revealed"] = True
    if session_id and is_target_npc and overall_check_success:
        try:
            from mechanics.social.relationships.consequences import extract_natural_dialogue_discoveries
            _nat_contact = dict(eval_contact or {})
            if app_dict:
                _nat_contact["appearance"] = dict(app_dict)
            _nat_action_txt = str((primary_action or {}).get("label") or "")
            _nat_discs = extract_natural_dialogue_discoveries(
                int(session_id),
                int(first_char_id or 0),
                npc_name,
                contact_obj=_nat_contact,
                narrative_text=str(narrative_text or ""),
                rel_update=rel,
                action_text=_nat_action_txt,
                check_succeeded=bool(overall_check_success),
                scenario=scen_key,
                turn_number=int(_v50_turn_num or 0),
            )
            if _nat_discs:
                from mechanics.social.conversation import locales as _nat_loc
                _nat_lang = str((session or {}).get("language") or "en")
                _cat_pill = {
                    "like": "like_unlocked",
                    "dislike": "dislike_unlocked",
                    "sensitive_spot": "sensitive_spot_unlocked",
                    "desire": "desire_unlocked",
                    "kink": "kink_unlocked",
                    "turn_off": "turn_off_unlocked",
                    "act_pref": "act_pref_unlocked",
                    "openness": "openness_unlocked",
                }
                for _nd in _nat_discs[:2]:
                    _pk = _cat_pill.get(str(_nd.get("fact_category") or ""), "trait_unlocked")
                    _v50_pills.append(
                        _nat_loc.build_turn_feedback_pill_payload(
                            _pk, detail=str(_nd.get("fact_value") or ""), lang=_nat_lang, tone="positive"
                        )
                    )
        except Exception as _nat_err:
            log.debug("Natural dialogue discovery extraction skipped for %s: %s", npc_name, _nat_err)
    if _v50_latest_mood is not None:
        ctx.v50_latest_mood = _v50_latest_mood
    return _NpcRelUpdatePrep(
        rel=rel,
        npc_name=npc_name,
        n_low=n_low,
        contact=contact,
        existing_wr=existing_wr,
        delta=delta,
        is_child_target=is_child_target,
        traits=traits,
        prefs=prefs,
        track=track,
        existing_track=existing_track,
        intercourse_exp=intercourse_exp,
        oral_exp=oral_exp,
        milestone_ev=milestone_ev,
        custom_summary=custom_summary,
        is_confession_target_npc=is_confession_target_npc,
        app_dict=app_dict,
    )

