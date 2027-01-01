"""Phase 5 Hybrid Turn Choice Slot Builder (combat override, priority buttons, 3-band dialogue, utilities)."""
from __future__ import annotations

from contextlib import nullcontext
from typing import Any, Iterable

import db
import game_engine
from .ordering import (
    _append_utility_free_actions,
    _sanitize_choice_labels,
    _scale_open_exploration_choices,
    order_choices_canonically,
)
from .pipeline import clean_choices_impl
from .stems import _strip_leading_emojis, deduplicate_redundant_choices, truncate_choice_label


def _to_choice_dict(item: Any, default_stat: str = "NONE", default_req: int = 0) -> dict:
    if hasattr(item, "to_dict"):
        d = item.to_dict()
    elif isinstance(item, dict):
        d = dict(item)
    else:
        d = {"label": str(item), "stat": default_stat, "requirement": default_req, "mp_cost": 0}
    d.setdefault("stat", default_stat)
    d.setdefault("requirement", default_req)
    d.setdefault("mp_cost", 0)
    d["_priority_slot"] = True
    d["_server_stamped"] = True
    return d


def _build_active_combat_override(
    *,
    active_monsters: list,
    party: list | None,
    lead_char: dict | None,
    eff_loc: str,
    scen_key: str,
    session: dict,
    new_partners: list,
    eff_npcs: list,
    session_id: int | None,
    eff_departed: list,
    deferred_writes: list | None = None,
) -> list[dict] | None:
    """Generate 100% Python tactical combat buttons when hostile monsters are active."""
    from mechanics.narrative.scene.choice_generator import generate_categorized_combat_actions

    cat = generate_categorized_combat_actions(
        party=party or ([(lead_char, [])] if isinstance(lead_char, dict) else []),
        monster=active_monsters[0],
        location=eff_loc or "area",
        scenario=scen_key,
        session=session,
        deferred_writes=deferred_writes,
    )
    enemy_target_name = (
        str(active_monsters[0].get("name") or "Enemy").strip()
        if isinstance(active_monsters[0], dict)
        else "Enemy"
    )
    code_choices = []
    for a in cat.get("attacks", []):
        if isinstance(a, dict):
            d = dict(a)
            d.setdefault("sub_intent", "combat_attack")
            d.setdefault("combat_target", enemy_target_name)
            d["_server_stamped"] = True
            d["_combat_deck_card"] = True
            code_choices.append(d)
    for m in cat.get("magic", []):
        if isinstance(m, dict):
            d = dict(m)
            d.setdefault("sub_intent", "combat_magic")
            d.setdefault("combat_target", enemy_target_name)
            d["_server_stamped"] = True
            d["_combat_deck_card"] = True
            code_choices.append(d)
    for t in cat.get("tactics", []):
        if isinstance(t, dict):
            d = dict(t)
            d.setdefault("sub_intent", "combat_tactic")
            d.setdefault("combat_target", enemy_target_name)
            d["_server_stamped"] = True
            d["_combat_deck_card"] = True
            code_choices.append(d)
    if isinstance(cat.get("flee"), dict):
        f_d = dict(cat["flee"])
        f_d.setdefault("sub_intent", "combat_flee")
        f_d.setdefault("combat_target", enemy_target_name)
        f_d["_server_stamped"] = True
        f_d["_combat_deck_card"] = True
        code_choices.append(f_d)
    if not code_choices:
        return None
    return clean_choices_impl(
        None,
        code_choices,
        scenario=scen_key,
        location=eff_loc,
        char=lead_char,
        dialogue_partner=new_partners,
        current_npcs=eff_npcs,
        session_id=session_id,
        departed_npcs=eff_departed,
        session=session,
    )


_CHAPTER_BRIDGE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "debrief": "Debrief with {npc} about what just happened",
        "advance": "Follow the emerging lead",
        "advance_with_teaser": "Follow the lead: {teaser}",
    },
    "pl": {
        "debrief": "Porozmawiaj z {npc} o tym, co właśnie się stało",
        "advance": "Podążaj za nowym tropem",
        "advance_with_teaser": "Sprawdź trop: {teaser}",
    },
    "ms": {
        "debrief": "Bincang dengan {npc} tentang apa yang baru berlaku",
        "advance": "Ikuti petunjuk yang muncul",
        "advance_with_teaser": "Ikuti petunjuk: {teaser}",
    },
    "de": {
        "debrief": "Sprich mit {npc} über das gerade Geschehene",
        "advance": "Der neuen Spur folgen",
        "advance_with_teaser": "Spur folgen: {teaser}",
    },
    "zh": {
        "debrief": "与{npc}复盘刚才发生的事",
        "advance": "追查浮现的新线索",
        "advance_with_teaser": "追查线索：{teaser}",
    },
}


def _read_bridge_field(session: dict, key: str, default: Any = None) -> Any:
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = session.get("extra")
    if isinstance(extra, dict) and key in extra and extra.get(key) is not None:
        return extra.get(key)
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        import json as _json_cb

        try:
            parsed = _json_cb.loads(raw_extra)
            if isinstance(parsed, dict) and key in parsed and parsed.get(key) is not None:
                return parsed.get(key)
        except (TypeError, ValueError):
            return default
    return default


def _collect_chapter_bridge_buttons(
    session: dict,
    eff_npcs: list,
    new_partners: list,
) -> list[dict]:
    """Return at most 2 localized anchor buttons during `chapter_aftermath`."""
    phase = str(_read_bridge_field(session, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    bridge = _read_bridge_field(session, "chapter_bridge", None)
    if phase != "chapter_aftermath" or not isinstance(bridge, dict):
        return []
    lang = str(
        session.get("narration_language")
        or session.get("ui_language")
        or session.get("language")
        or "en"
    ).strip().lower()[:2]
    tbl = _CHAPTER_BRIDGE_LABELS.get(lang, _CHAPTER_BRIDGE_LABELS["en"])
    out: list[dict] = []

    present_names: list[str] = []
    for raw_n in list(new_partners or []) + list(eff_npcs or []):
        nm = str(raw_n.get("name") if isinstance(raw_n, dict) else raw_n or "").strip()
        if nm and nm.lower() not in ("none", "null", "unknown") and nm not in present_names:
            present_names.append(nm)

    if present_names and not bool(bridge.get("debrief_done")):
        ally = present_names[0]
        out.append(
            {
                "label": tbl["debrief"].format(npc=ally),
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "chapter_bridge_debrief",
                "contract_type": "chapter_bridge_debrief",
                "target_npc": ally,
                "_priority_slot": True,
                "_server_stamped": True,
                "_deterministic_supplement": True,
            }
        )

    teaser = str(bridge.get("inciting_teaser") or "").strip()
    if teaser and len(teaser) <= 48:
        adv_label = tbl["advance_with_teaser"].format(teaser=teaser)
    else:
        adv_label = tbl["advance"]
    out.append(
        {
            "label": adv_label,
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "chapter_bridge_advance",
            "contract_type": "chapter_bridge_advance",
            "_priority_slot": True,
            "_server_stamped": True,
            "_deterministic_supplement": True,
        }
    )
    return out[:2]


def _collect_priority_engine_buttons(
    *,
    raw_choices: list | None,
    cleaned: list[dict],
    stage_info: dict,
    schedule_transition_choice: Any,
    schedule_stay_choice: Any,
    new_partners: list,
    session_id: int | None,
    eff_node_id: Any,
    session: dict,
    actions: list | None,
    in_active_dialogue_turn: bool,
    scen_key: str,
    party: list | None,
) -> tuple[list[dict], list[dict], bool]:
    """Assemble priority buttons (Access Gate, Schedule, Privacy Nudge, Caseboard Deduce, Smartphone Contact)."""
    from mechanics.narrative.quests.clues import evaluate_clue_deduction
    from mechanics.social.relationships.relationships_engine import (
        calculate_contact_exchange_dc,
        can_player_dm_contact,
        is_contact_eligible,
    )
    from localization import format_contact_exchange_label, get_contact_exchange_keywords
    from mechanics.phone import resolve_contact_exchange_mode, scenario_supports_contact_exchange
    from mechanics.world.locations.relocation import (
        build_discreet_relocation_choice,
        build_private_relocation_choice,
    )

    priority_buttons: list[dict] = []
    for rc in raw_choices or []:
        if isinstance(rc, dict) and rc.get("_priority_slot") and len(priority_buttons) < 2:
            d_rc = dict(rc)
            d_rc["_server_stamped"] = True
            priority_buttons.append(d_rc)

    active_gate = stage_info.get("access_gate", {}) if isinstance(stage_info, dict) else {}
    has_access_barrier = bool(active_gate.get("gated") and active_gate.get("barrier_choices"))
    if has_access_barrier:
        for bc in active_gate["barrier_choices"][:2]:
            bc_dict = _to_choice_dict(bc)
            bc_dict["_access_barrier"] = True
            priority_buttons.append(bc_dict)
    else:
        if schedule_transition_choice is not None:
            priority_buttons.append(_to_choice_dict(schedule_transition_choice, "NONE", 0))
        if schedule_stay_choice is not None and len(priority_buttons) < 2:
            priority_buttons.append(_to_choice_dict(schedule_stay_choice, "CHA", 11))
        if new_partners and session_id and eff_node_id:
            try:
                _phys_h = (session or {}).get("physical_state") if isinstance((session or {}).get("physical_state"), dict) else {}
                _flow_h = _phys_h.get("intimacy_flow") if isinstance(_phys_h.get("intimacy_flow"), dict) else {}
                _active_bid_h = _flow_h.get("active_bid") if isinstance(_flow_h.get("active_bid"), dict) else None
                _ab_type_h = str((_active_bid_h or {}).get("bid_type") or "").strip().lower()
                _has_bid_disc = _ab_type_h == "relocate_discreet" or any(
                    isinstance(_c, dict) and _c.get("_accept_active_bid") and str(_c.get("bid_type") or "").lower() == "relocate_discreet"
                    for _c in (list(raw_choices or []) + list(cleaned or []))
                )
                _has_bid_priv = _ab_type_h == "relocate_private" or any(
                    isinstance(_c, dict) and _c.get("_accept_active_bid") and str(_c.get("bid_type") or "").lower() == "relocate_private"
                    for _c in (list(raw_choices or []) + list(cleaned or []))
                )

                disc_choice = (
                    None
                    if _has_bid_disc
                    else build_discreet_relocation_choice(
                        session_id,
                        eff_node_id,
                        new_partners[0],
                        session,
                        actions=actions,
                        sub_intent="privacy_nudge",
                    )
                )
                has_discreet_opt = bool(disc_choice or _has_bid_disc)
                priv_choice = (
                    None
                    if _has_bid_priv
                    else build_private_relocation_choice(
                        session_id,
                        eff_node_id,
                        new_partners[0],
                        session,
                        actions=actions,
                        partner_names=list(new_partners),
                        party=party,
                        has_nearby_discreet=has_discreet_opt,
                    )
                )
                for _reloc_ch in (disc_choice, priv_choice):
                    if not _reloc_ch:
                        continue
                    ch_stat = getattr(_reloc_ch, "stat", "CHA") or "CHA"
                    ch_req = int(getattr(_reloc_ch, "requirement", 8) or 8)
                    reloc_dict = _to_choice_dict(_reloc_ch, ch_stat, ch_req)
                    reloc_dict["_priority_slot"] = False
                    reloc_dict["_band"] = 2
                    reloc_dict["_privacy_nudge"] = True
                    reloc_dict["is_privacy_nudge"] = True
                    if in_active_dialogue_turn:
                        priority_buttons.append(reloc_dict)
                    else:
                        cleaned.append(reloc_dict)
            except Exception:
                pass

    # 4b. Caseboard Deductive Synthesis Choice
    if session_id and not in_active_dialogue_turn and len(priority_buttons) < 2:
        try:
            attempted_deduce_this_turn = any(
                isinstance(a, dict) and str(a.get("sub_intent") or "").lower() == "deduce_clues"
                for a in (actions or [])
            )
            if not attempted_deduce_this_turn:
                open_clues = [
                    c
                    for c in (db.get_session_clues(session_id, is_verified=0) or [])
                    if isinstance(c, dict)
                    and not c.get("is_consumed")
                    and c.get("category") != "deduction"
                ]
                if len(open_clues) >= 2:
                    found_pair = None
                    for i in range(len(open_clues)):
                        for j in range(i + 1, len(open_clues)):
                            ca, cb = open_clues[i], open_clues[j]
                            is_valid, _, _ = evaluate_clue_deduction(ca, cb, scen_key=scen_key)
                            if is_valid:
                                found_pair = (ca, cb)
                                break
                        if found_pair:
                            break
                    if found_pair:
                        ca, cb = found_pair
                        t_a = str(ca.get("title") or "Lead A")[:35]
                        t_b = str(cb.get("title") or "Lead B")[:35]
                        priority_buttons.append(
                            {
                                "label": f"🧩 [Synthesize Leads] Cross-reference '{t_a}' & '{t_b}'",
                                "stat": "INT",
                                "requirement": 6,
                                "mp_cost": 0,
                                "intent": "investigate_clue",
                                "sub_intent": "deduce_clues",
                                "clue_pair_ids": [ca["id"], cb["id"]],
                                "_priority_slot": True,
                                "_server_stamped": True,
                            }
                        )
        except Exception:
            pass

    # Explicit Contact Addition Priority Button (Phone, Correspondence, or Spirit Relay)
    if scenario_supports_contact_exchange(scen_key) and in_active_dialogue_turn:
        try:
            eff_lang = (
                str(
                    (session or {}).get("narration_language")
                    or (session or {}).get("ui_language")
                    or (session or {}).get("language")
                    or ""
                )
                .strip()
                .lower()[:2]
            )
            if not eff_lang and isinstance(session, dict) and session.get("host_user_id"):
                eff_lang = (
                    str((db.get_settings(session["host_user_id"]) or {}).get("ui_language") or "en")
                    .strip()
                    .lower()[:2]
                )
            if not eff_lang:
                eff_lang = "en"
            ce_keywords = get_contact_exchange_keywords()

            def _matches_ce_choice(choice_obj: Any, p_low: str, p_first_tok: str, allow_single: bool = False) -> bool:
                c_lbl = str(choice_obj.get("label", "") if isinstance(choice_obj, dict) else choice_obj).lower()
                c_intent = str(choice_obj.get("intent", "") if isinstance(choice_obj, dict) else "").lower()
                has_kw = c_intent == "phone_contact_exchange" or any(kw in c_lbl for kw in ce_keywords)
                if not has_kw:
                    return False
                c_target = str(choice_obj.get("target_npc", "") if isinstance(choice_obj, dict) else "").lower().strip()
                return bool(
                    (c_target and (c_target in p_low or p_low in c_target))
                    or p_low in c_lbl
                    or (p_first_tok and p_first_tok in c_lbl)
                    or allow_single
                )

            party_names_lower = {
                str(p[0].get("name", "")).strip().lower()
                if isinstance(p, (tuple, list))
                else str(p.get("name", "")).strip().lower()
                for p in (party or [])
                if p
            }
            lore_people = db.get_lorebook(session_id).get("person", []) if session_id else []
            scene_npcs_for_c = session.get("current_npcs") or stage_info.get("stage_npcs") or []
            for partner in new_partners:
                if not partner:
                    continue
                p_lower = partner.lower().strip()
                p_first = p_lower.split()[0] if p_lower else ""

                existing_c = db.get_contact(session_id, partner) if session_id else None
                b_info_c = (
                    (existing_c.get("basic_info") or {})
                    if isinstance(existing_c, dict) and isinstance(existing_c.get("basic_info"), dict)
                    else {}
                )
                lore_ent = next(
                    (p for p in lore_people if p.get("name", "").lower() == p_lower), {}
                )
                scene_ent = next(
                    (
                        n
                        for n in scene_npcs_for_c
                        if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == p_lower
                    ),
                    {},
                )
                t_role = str(
                    lore_ent.get("role")
                    or lore_ent.get("occupation")
                    or b_info_c.get("role")
                    or b_info_c.get("occupation")
                    or scene_ent.get("role")
                    or ""
                ).lower()
                t_desc = str(
                    lore_ent.get("description") or b_info_c.get("description") or scene_ent.get("description") or ""
                ).lower()
                t_grade = str(lore_ent.get("grade") or b_info_c.get("grade") or scene_ent.get("grade") or "")
                t_srt = str(
                    lore_ent.get("social_role_type")
                    or b_info_c.get("social_role_type")
                    or scene_ent.get("social_role_type")
                    or ""
                )
                t_age = str(
                    lore_ent.get("age_group")
                    or b_info_c.get("age_group")
                    or scene_ent.get("age_group")
                    or ""
                )
                if not is_contact_eligible(
                    name=partner,
                    role=t_role,
                    grade=t_grade,
                    description=t_desc,
                    scenario=scen_key,
                    social_role_type=t_srt,
                    age_group=t_age,
                    session_id=session_id,
                    preloaded_session=session,
                ):
                    continue
                if can_player_dm_contact(
                    existing_c,
                    party_names_lower,
                    scenario=scen_key,
                    preloaded_session=session,
                ):
                    continue

                attempted_this_turn = False
                attempt_failed = False
                for a in actions or []:
                    if not isinstance(a, dict):
                        continue
                    a_lbl = str(a.get("label") or a.get("text") or "").lower()
                    a_intent = str(a.get("intent") or "").lower()
                    t_npc = str(a.get("target_npc") or "").lower().strip()
                    is_contact_act = a_intent == "phone_contact_exchange" or any(
                        kw in a_lbl for kw in ce_keywords
                    )
                    if is_contact_act:
                        matches = (
                            (
                                t_npc
                                and (
                                    t_npc in p_lower
                                    or p_lower in t_npc
                                    or (p_first and t_npc in p_first)
                                )
                            )
                            or (p_lower in a_lbl or (p_first and p_first in a_lbl))
                            or (not t_npc and len(new_partners) == 1)
                        )
                        if matches:
                            attempted_this_turn = True
                            chk = a.get("check")
                            tier = getattr(chk, "tier", None) or (
                                chk.get("tier") if isinstance(chk, dict) else None
                            )
                            if tier in ("fail", "crit_fail"):
                                attempt_failed = True
                            break

                if attempted_this_turn:
                    if attempt_failed and session_id:
                        db.set_contact_request_cooldown(
                            session_id, partner, hours=24, until_next_day=True
                        )
                    cleaned = [
                        c
                        for c in cleaned
                        if not _matches_ce_choice(
                            c, p_lower, p_first, allow_single=(len(new_partners) == 1)
                        )
                    ]
                    continue

                cd = db.get_contact_request_cooldown(session_id, partner) if session_id else 0
                if cd > 0:
                    cleaned = [
                        c
                        for c in cleaned
                        if not _matches_ce_choice(
                            c, p_lower, p_first, allow_single=(len(new_partners) == 1)
                        )
                    ]
                else:
                    already_has = any(
                        _matches_ce_choice(c, p_lower, p_first, allow_single=False)
                        for c in (priority_buttons + cleaned)
                    )
                    if not already_has:
                        wr_ent = (
                            db.get_world_roster_npc(
                                session_id, partner, include_legacy_rosters=False
                            )
                            if (not existing_c and session_id)
                            else None
                        )
                        partner_rec = existing_c or wr_ent or lore_ent or scene_ent
                        dc = calculate_contact_exchange_dc(
                            existing_c or wr_ent or lore_ent, scenario=scen_key
                        )
                        ce_mode = resolve_contact_exchange_mode(
                            scen_key, partner_record=partner_rec, session=session
                        )
                        priority_buttons.append(
                            {
                                "label": format_contact_exchange_label(
                                    partner, mode=ce_mode, language=eff_lang
                                ),
                                "stat": "CHA",
                                "requirement": dc,
                                "mp_cost": 0,
                                "intent": "phone_contact_exchange",
                                "target_npc": partner,
                                "_priority_slot": True,
                            }
                        )
        except Exception:
            pass

    return priority_buttons, cleaned, has_access_barrier


def build_hybrid_turn_choices(
    raw_choices: list,
    session: dict,
    party: list = None,
    result: dict = None,
    actions: list = None,
    stage_info: dict = None,
    schedule_transition_choice: Any = None,
    schedule_stay_choice: Any = None,
    *,
    deferred_writes: list | None = None,
    pre_turn_dialogue_partners: Iterable[str] | None = None,
) -> list[dict]:
    """Single-pass deterministic Hybrid Choice Slot Builder (Phase 5)."""
    session_dict = session if isinstance(session, dict) else {}
    with (db.ReadUnitOfWork() if session_dict.get("id") else nullcontext()):
        return _build_hybrid_turn_choices_impl(
            raw_choices,
            session_dict,
            party=party,
            result=result,
            actions=actions,
            stage_info=stage_info,
            schedule_transition_choice=schedule_transition_choice,
            schedule_stay_choice=schedule_stay_choice,
            deferred_writes=deferred_writes,
            pre_turn_dialogue_partners=pre_turn_dialogue_partners,
        )


def _build_hybrid_turn_choices_impl(
    raw_choices: list,
    session: dict,
    party: list = None,
    result: dict = None,
    actions: list = None,
    stage_info: dict = None,
    schedule_transition_choice: Any = None,
    schedule_stay_choice: Any = None,
    *,
    deferred_writes: list | None = None,
    pre_turn_dialogue_partners: Iterable[str] | None = None,
) -> list[dict]:
    from mechanics.social.conversation.conversation_choices import (
        enforce_conversation_choice_bands,
        pin_dialogue_exit_last,
    )
    from mechanics.characters.physical_state import (
        _match_actor_key,
        detect_intimate_disengagement,
        is_erotic_intimate_contact,
    )
    from mechanics.world.waypoints import tag_and_enrich_quest_choices

    session = session if isinstance(session, dict) else {}
    result = result if isinstance(result, dict) else {}
    stage_info = stage_info if isinstance(stage_info, dict) else {}
    session_id = session.get("id")
    scen_key = session.get("scenario", "fantasy")

    lead_char = None
    if party and isinstance(party, list) and party[0]:
        lead_char = party[0][0] if isinstance(party[0], (tuple, list)) else party[0]
    elif (
        actions
        and isinstance(actions, list)
        and isinstance(actions[0], dict)
        and isinstance(actions[0].get("char"), dict)
    ):
        lead_char = actions[0]["char"]

    eff_loc = (
        result.get("location")
        or stage_info.get("effective_location")
        or session.get("current_location", "")
    )
    eff_node_id = (
        result.get("current_node_id")
        or stage_info.get("effective_node_id")
        or session.get("current_node_id")
    )
    eff_npcs = (
        result.get("npcs_present")
        if result.get("npcs_present") is not None
        else (stage_info.get("stage_npcs") or session.get("current_npcs") or [])
    )
    new_partners = (
        result.get("dialogue_partners")
        if result.get("dialogue_partners") is not None
        else (
            stage_info.get("new_partners")
            if stage_info.get("new_partners") is not None
            else (session.get("dialogue_partners") or [])
        )
    )
    if isinstance(new_partners, str):
        new_partners = [new_partners] if new_partners.strip() else []
    eff_departed = (
        result.get("departed_characters")
        or result.get("npc_departures")
        or stage_info.get("schedule_departed_npcs")
        or []
    )

    _is_exiting_desire = any(
        isinstance(a, dict) and str(a.get("sub_intent") or "").strip().lower() == "desire_room_exit"
        for a in (actions or [])
    )
    _is_exiting_sim = any(
        isinstance(a, dict) and str(a.get("sub_intent") or "").strip().lower() == "combat_sim_exit"
        for a in (actions or [])
    )

    # 1. Active Combat Override
    active_monsters = game_engine.get_active_enemies(result) or game_engine.get_active_enemies(
        session
    )
    if active_monsters and not _is_exiting_sim and not _is_exiting_desire:
        combat_override = _build_active_combat_override(
            active_monsters=active_monsters,
            party=party,
            lead_char=lead_char,
            eff_loc=eff_loc,
            scen_key=scen_key,
            session=session,
            new_partners=new_partners,
            eff_npcs=eff_npcs,
            session_id=session_id,
            eff_departed=eff_departed,
            deferred_writes=deferred_writes,
        )
        if combat_override:
            return combat_override

    # 2. Check Physical State for Intimacy, Clothing Redress, and Tether Restraints
    phys = (
        result.get("_physical_state")
        or session.get("_physical_state")
        or session.get("physical_state")
        or (db.get_session_physical_state(session_id) if session_id else None)
        or {}
    )
    result["_physical_state"] = phys
    actors = phys.get("actors", {}) if isinstance(phys, dict) else {}
    ic_str = str(phys.get("intimate_contact", "") if isinstance(phys, dict) else "")
    flow_st = phys.get("intimacy_flow") if isinstance(phys, dict) and isinstance(phys.get("intimacy_flow"), dict) else {}
    flow_stage = str(flow_st.get("stage") or "S0").strip().upper()
    non_slowdown_actions = [
        a
        for a in (actions or [])
        if not (
            isinstance(a, dict)
            and not a.get("ends_dialogue")
            and str(
                (a.get("resolved_intent") or {}).get("sub_intent")
                if isinstance(a.get("resolved_intent"), dict)
                else a.get("sub_intent") or ""
            )
            .strip()
            .lower()
            == "slow_down"
        )
    ]
    in_active_intimate_turn = bool(
        not _is_exiting_desire
        and not detect_intimate_disengagement(non_slowdown_actions)
        and (
            flow_stage in ("S3", "S4", "S5", "S6")
            or is_erotic_intimate_contact(ic_str)
            or "aftercare" in ic_str.lower()
        )
    )
    if _is_exiting_desire:
        new_partners = []
    in_active_dialogue_turn = bool(new_partners)

    # 2a. Grappled / Restrained Override
    carrying_tether = None
    if not in_active_intimate_turn and isinstance(lead_char, dict) and lead_char.get("name"):
        m_key = _match_actor_key(lead_char["name"], actors)
        if m_key in actors:
            lead_phys = actors[m_key]
            tether = str(lead_phys.get("tether", "")).strip()
            if tether and tether.lower() not in ("none", "false", ""):
                if any(w in tether.lower() for w in ("carry", "holding", "carrying")):
                    carrying_tether = tether
                else:
                    return [
                        {
                            "label": f"Struggle with all your might to break free from: {tether}",
                            "stat": "STR",
                            "requirement": 14,
                            "mp_cost": 0,
                        },
                        {
                            "label": f"Attempt a swift maneuver to slip out of: {tether}",
                            "stat": "AGI",
                            "requirement": 14,
                            "mp_cost": 0,
                        },
                    ]

    # 3. Single-pass clean & enrich of raw LLM choices (with 1-turn post-exit suppression)
    active_partner_lows = {
        str(p).strip().lower() for p in (new_partners or ()) if str(p or "").strip()
    }
    just_exited_partners: list[str] = []
    _seen_exited_lows: set[str] = set()
    _has_exit_action = False
    for _act in (actions or ()):
        if not isinstance(_act, dict):
            continue
        _act_res_int = _act.get("resolved_intent") if isinstance(_act.get("resolved_intent"), dict) else {}
        _act_int = str(_act.get("intent") or _act_res_int.get("intent") or "").strip().lower()
        _act_ends = bool(
            _act.get("ends_dialogue")
            or _act.get("dismisses_npc")
            or _act_int == "dialogue_exit"
            or _act_res_int.get("ends_dialogue")
            or _act_res_int.get("dismisses_npc")
        )
        if not _act_ends:
            continue
        _has_exit_action = True
        _act_tnpc = str(_act.get("target_npc") or "").strip()
        if _act_tnpc:
            _tl = _act_tnpc.lower()
            if _tl not in active_partner_lows and _tl not in _seen_exited_lows:
                _seen_exited_lows.add(_tl)
                just_exited_partners.append(_act_tnpc)
    if _has_exit_action or (pre_turn_dialogue_partners and not new_partners):
        for _pre_p in (pre_turn_dialogue_partners or ()):
            _pre_s = str(_pre_p or "").strip()
            _pre_l = _pre_s.lower()
            if _pre_s and _pre_l not in active_partner_lows and _pre_l not in _seen_exited_lows:
                _seen_exited_lows.add(_pre_l)
                just_exited_partners.append(_pre_s)
    if _is_exiting_desire:
        _des_exit_cands: list[Any] = list(session.get("dialogue_partners") or [])
        _raw_dp_des = session.get("dialogue_partner")
        if isinstance(_raw_dp_des, list):
            _des_exit_cands.extend(_raw_dp_des)
        elif _raw_dp_des:
            _des_exit_cands.append(_raw_dp_des)
        for _cn_des in (session.get("current_npcs") or ()):
            if isinstance(_cn_des, dict) and (
                _cn_des.get("is_desire_room_partner")
                or _cn_des.get("is_desire_room_bystander")
                or str(_cn_des.get("npc_id") or "").strip().lower().startswith("desire_")
            ):
                _des_exit_cands.append(_cn_des.get("name") or "")
        for _dc_item in _des_exit_cands:
            _dc_s = str(_dc_item or "").strip()
            _dc_l = _dc_s.lower()
            if _dc_s and _dc_l not in _seen_exited_lows:
                _seen_exited_lows.add(_dc_l)
                just_exited_partners.append(_dc_s)
    if _is_exiting_sim:
        for _sim_src in (
            (session.get("nearby_enemies") or ()) if isinstance(session, dict) else (),
            (result.get("nearby_enemies") or ()) if isinstance(result, dict) else (),
        ):
            for _se_obj in _sim_src:
                if isinstance(_se_obj, dict):
                    _se_nm = str(_se_obj.get("name") or "").strip()
                    _se_l = _se_nm.lower()
                    if _se_nm and _se_l not in _seen_exited_lows:
                        _seen_exited_lows.add(_se_l)
                        just_exited_partners.append(_se_nm)
    if isinstance(result, dict) and just_exited_partners:
        result["_exited_partners"] = list(just_exited_partners)

    cleaned = clean_choices_impl(
        None,
        raw_choices or [],
        scenario=scen_key,
        location=eff_loc,
        char=lead_char,
        dialogue_partner=new_partners,
        current_npcs=eff_npcs,
        session_id=session_id,
        departed_npcs=eff_departed,
        session=session,
        exited_partners=just_exited_partners or None,
        exiting_desire_room=_is_exiting_desire,
        exiting_combat_sim=_is_exiting_sim,
    )

    from mechanics.combat.simulation_room import (
        COMBAT_SIM_INTENT,
        COMBAT_SIM_SUB_INTENTS,
        is_session_in_combat_sim,
    )
    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_ALCOVE_NODE_ID,
        DESIRE_ROOM_INTENT,
        DESIRE_ROOM_LOUNGE_NODE_ID,
        DESIRE_ROOM_SETUP_PHASES,
        DESIRE_ROOM_SUB_INTENTS,
        build_desire_room_prelude_fallbacks,
        build_desire_room_setup_choices,
        build_desire_room_stage_choices,
        get_desire_room_state,
        is_session_in_desire_room,
        list_eligible_desire_summon_contacts,
    )
    _in_desire_hybrid = (not _is_exiting_desire) and is_session_in_desire_room(session, session_id=session_id)
    _in_sim_hybrid = (not _is_exiting_sim) and is_session_in_combat_sim(session, session_id=session_id)

    def _strip_hybrid_room_debug_choices(items: list) -> list:
        out: list = []
        for it in (items or []):
            if not isinstance(it, dict):
                continue
            _it_int = str(it.get("intent") or "").strip().lower()
            _it_sub = str(it.get("sub_intent") or "").strip().lower()
            if not _in_desire_hybrid and (
                it.get("is_desire_room_choice")
                or _it_int == DESIRE_ROOM_INTENT
                or _it_sub in DESIRE_ROOM_SUB_INTENTS
            ):
                continue
            if not _in_sim_hybrid and (
                it.get("is_combat_sim_choice")
                or _it_int == COMBAT_SIM_INTENT
                or _it_sub in COMBAT_SIM_SUB_INTENTS
            ):
                continue
            out.append(it)
        return out

    if _in_desire_hybrid:
        _des_sid_h = int(session_id or (session or {}).get("id") or 0)
        _des_st_h = get_desire_room_state(_des_sid_h, session=session)
        _des_ph_h = str((_des_st_h or {}).get("phase") or "choose_room").strip().lower()
        _des_lang_h = str((session or {}).get("narration_language") or (session or {}).get("language") or "en")
        _des_pg_h = str((_des_st_h or {}).get("player_gender") or (lead_char or {}).get("gender") or "male")
        if _des_ph_h in DESIRE_ROOM_SETUP_PHASES:
            _des_elig_h = (
                list_eligible_desire_summon_contacts(_des_sid_h, player_char=lead_char, session=session)
                if _des_ph_h in ("choose_count", "choose_contact") and _des_sid_h
                else None
            )
            return _sanitize_choice_labels(
                build_desire_room_setup_choices(
                    _des_ph_h,
                    player_gender=_des_pg_h,
                    language=_des_lang_h,
                    eligible_contacts=_des_elig_h,
                )
            )
        _des_partners_h = [
            str(n).strip()
            for n in ((_des_st_h or {}).get("partner_names") or new_partners or [])
            if str(n).strip()
        ]
        romantic_out: list[dict] = []
        seen_rom: set[str] = set()
        _OVERHAUL_KEEP_SUBS = frozenset(
            {"ask_partner_desire", "player_yielded", "slow_down", "round_two", "relocate_private", "relocate_discreet", "decline_relocate"}
        )
        for _rc in cleaned:
            if not isinstance(_rc, dict):
                continue
            _rc_lbl = str(_rc.get("label") or "").strip()
            _rc_low = _rc_lbl.lower()
            _rc_int = str(_rc.get("intent") or "").strip().lower()
            _rc_sub = str(_rc.get("sub_intent") or "").strip().lower()
            if not _rc_lbl or _rc_low in seen_rom:
                continue
            _is_overhaul_keep = bool(
                _rc.get("_accept_active_bid")
                or _rc.get("accept_active_bid")
                or _rc.get("_is_bid_decline")
                or _rc.get("_free_bid")
                or _rc_sub in _OVERHAUL_KEEP_SUBS
                or str(_rc.get("target_node_id") or "").strip() in (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID)
            )
            if not _is_overhaul_keep and (
                _rc.get("is_desire_room_choice")
                or _rc.get("is_combat_sim_choice")
                or _rc.get("is_quest_action")
                or _rc.get("ends_dialogue")
                or _rc.get("_companion_speak_choice")
                or _rc_int in (
                    DESIRE_ROOM_INTENT,
                    "movement",
                    "fast_travel",
                    "travel",
                    "party_recruit",
                    "trade",
                    "combat_action",
                    "romantic_confession",
                    "pact_commune",
                    "pact_sever",
                    "pact_seal",
                    "pact_deepen",
                    "pact_haggle",
                    "pact_deaths_door",
                )
                or any(k in _rc_low for k in ("look around the room", "excuse yourself", "wake up & leave", "step away and end"))
            ):
                continue
            if _is_overhaul_keep and (_rc.get("ends_dialogue") or _rc_int == "romantic_confession"):
                continue
            _rc_copy = dict(_rc)
            if in_active_intimate_turn:
                _rc_copy["_intimate_scene_choice"] = True
            romantic_out.append(_rc_copy)
            seen_rom.add(_rc_low)
            if len(romantic_out) >= 6:
                break
        if len(romantic_out) < 5:
            _stage_pad = (
                build_desire_room_stage_choices(
                    _des_sid_h,
                    session=session,
                    player_char=lead_char,
                    physical_state=phys,
                    language=_des_lang_h,
                )
                if _des_sid_h
                else build_desire_room_prelude_fallbacks(_des_partners_h)
            )
            for _fb in _stage_pad:
                _fb_low = str(_fb.get("label") or "").strip().lower()
                if _fb_low and _fb_low not in seen_rom:
                    _fb_copy = dict(_fb)
                    if in_active_intimate_turn:
                        _fb_copy["_intimate_scene_choice"] = True
                    romantic_out.append(_fb_copy)
                    seen_rom.add(_fb_low)
                if len(romantic_out) >= 6:
                    break
        return _sanitize_choice_labels(romantic_out[:6])

    if in_active_intimate_turn:
        intimate_out = _sanitize_choice_labels(cleaned[:8])
        for _ic in intimate_out:
            if isinstance(_ic, dict):
                _ic["_intimate_scene_choice"] = True
        return intimate_out

    # 3b. Guarantee Quest / Story Climax Action Choices when at an active waypoint
    _adv_qids_raw: list[str] = []
    if isinstance(result, dict):
        _adv_qids_raw.extend(
            str(q).strip() for q in (result.get("_quests_advanced_this_turn") or []) if q
        )
    if isinstance(session, dict):
        _adv_qids_raw.extend(
            str(q).strip() for q in (session.get("_just_advanced_quest_ids") or []) if q
        )
        if isinstance(session.get("extra"), dict):
            _adv_qids_raw.extend(
                str(q).strip()
                for q in (session["extra"].get("_just_advanced_quest_ids") or [])
                if q
            )
    _adv_qids_turn = list(dict.fromkeys(_adv_qids_raw))
    _need_dialogue_handoff = bool(
        in_active_dialogue_turn
        and _adv_qids_turn
        and not any(isinstance(c, dict) and c.get("_quest_dialogue_handoff") for c in cleaned)
    )
    if (
        session_id
        and eff_loc
        and (
            not any(isinstance(c, dict) and c.get("is_quest_action") for c in cleaned)
            or not any(
                isinstance(c, dict)
                and c.get("is_quest_action")
                and c.get("is_story_quest")
                and not c.get("is_premature_climax")
                for c in cleaned
            )
            or _need_dialogue_handoff
        )
    ):
        try:
            tagged_fb = tag_and_enrich_quest_choices(
                cleaned,
                session_id,
                eff_loc,
                scen_key=scen_key,
                char=lead_char,
                dialogue_partner=new_partners,
                current_npcs=eff_npcs,
                allow_fallback=True,
                just_advanced_quest_ids=_adv_qids_turn,
            )
            if tagged_fb:
                for tc in tagged_fb:
                    if isinstance(tc, dict) and tc.get("label"):
                        tc["label"] = truncate_choice_label(_strip_leading_emojis(tc["label"]))
                cleaned = deduplicate_redundant_choices(tagged_fb)
        except Exception:
            pass

    # 4. Priority Engine Buttons
    priority_buttons, cleaned, has_access_barrier = _collect_priority_engine_buttons(
        raw_choices=raw_choices,
        cleaned=cleaned,
        stage_info=stage_info,
        schedule_transition_choice=schedule_transition_choice,
        schedule_stay_choice=schedule_stay_choice,
        new_partners=new_partners,
        session_id=session_id,
        eff_node_id=eff_node_id,
        session=session,
        actions=actions,
        in_active_dialogue_turn=in_active_dialogue_turn,
        scen_key=scen_key,
        party=party,
    )
    if not has_access_barrier and not in_active_intimate_turn and not _in_desire_hybrid and not _in_sim_hybrid:
        bridge_btns = _collect_chapter_bridge_buttons(session, eff_npcs, new_partners)
        if bridge_btns:
            existing_ctypes = {
                str(b.get("contract_type") or "").strip().lower()
                for b in priority_buttons
                if isinstance(b, dict)
            }
            fresh_bridge = [
                b for b in bridge_btns if str(b.get("contract_type") or "").lower() not in existing_ctypes
            ]
            priority_buttons = (fresh_bridge + priority_buttons)[:2]

    # 4c. Active Non-Intimate Conversation -> 3-Band Architecture
    if in_active_dialogue_turn and not in_active_intimate_turn and not has_access_barrier:
        sess_for_bands = dict(session)
        if eff_loc:
            sess_for_bands["current_location"] = eff_loc
        if eff_node_id:
            sess_for_bands["current_node_id"] = eff_node_id
        merged_choices = enforce_conversation_choice_bands(
            cleaned_choices=cleaned,
            session=sess_for_bands,
            partners=new_partners,
            party=party,
            current_npcs=eff_npcs,
            priority_buttons=priority_buttons,
            actions=actions,
        )
    else:
        seen_labels = set()
        merged_choices = []
        for pc in priority_buttons:
            if len(merged_choices) >= 2:
                break
            lbl_k = str(pc.get("label", "")).strip().lower()
            if lbl_k and lbl_k not in seen_labels:
                seen_labels.add(lbl_k)
                pc["_priority_slot"] = True
                pc["_server_stamped"] = True
                merged_choices.append(pc)

        for cc in cleaned:
            if not isinstance(cc, dict):
                continue
            lbl_k = str(cc.get("label", "")).strip().lower()
            if not lbl_k or lbl_k in seen_labels:
                continue
            if carrying_tether and any(w in lbl_k for w in ("attack", "strike")):
                continue
            seen_labels.add(lbl_k)
            merged_choices.append(cc)

        merged_choices = deduplicate_redundant_choices(
            merged_choices,
            ignore_names=list(new_partners or [])
            + [game_engine._get_npc_name(n) for n in (eff_npcs or []) if n]
            + [
                str(c.get("target_npc") or "").strip()
                for c in merged_choices
                if isinstance(c, dict) and c.get("_companion_speak_choice") and c.get("target_npc")
            ],
        )

        # Open-scene stat-aware anti-repeat (never starves below 4 story choices)
        _excluded_recent_intents: frozenset[str] = frozenset({
            "movement",
            "dialogue_exit",
            "redress",
            "pickup_item",
        })
        recent_entries: list[dict] = []
        for _act in (actions or ()):
            if not isinstance(_act, dict):
                continue
            _a_intent = str(_act.get("intent") or "").strip().lower()
            _a_sub = str(_act.get("sub_intent") or "").strip().lower()
            if _a_intent in _excluded_recent_intents or _a_sub in _excluded_recent_intents:
                continue
            _a_stat = str(_act.get("stat") or "").strip().upper()
            if _a_stat == "FREE":
                continue
            _a_tier = str(_act.get("tier") or "").strip().lower()
            _a_chk = _act.get("check")
            if isinstance(_a_chk, dict):
                _a_chk_tier = str(_a_chk.get("tier") or "").strip().lower()
                _a_has_chk = bool(_a_chk_tier)
            elif hasattr(_a_chk, "tier"):
                _a_chk_tier = str(getattr(_a_chk, "tier") or "").strip().lower()
                _a_has_chk = bool(_a_chk_tier)
            else:
                _a_chk_str = str(_a_chk or "").strip()
                _a_chk_tier = _a_chk_str.lower()
                _a_has_chk = bool(_a_chk_str)
            if _a_tier == "free" or _a_chk_tier == "free":
                continue
            if _a_stat in ("NONE", "") and not _a_tier and not _a_has_chk:
                continue
            recent_entries.append(_act)
        _hist_list = session.get("history") if isinstance(session.get("history"), list) else []
        if _hist_list:
            _last_h = _hist_list[-1]
            if isinstance(_last_h, dict):
                _h_loc = str(_last_h.get("location") or "").strip().lower()
                _eff_loc_low = str(eff_loc or "").strip().lower()
                _h_intent = str(_last_h.get("intent") or "").strip().lower()
                _h_sub = str(_last_h.get("sub_intent") or "").strip().lower()
                if (
                    _h_loc
                    and _eff_loc_low
                    and _h_loc == _eff_loc_low
                    and _h_intent not in _excluded_recent_intents
                    and _h_sub not in _excluded_recent_intents
                ):
                    _h_stat = str(_last_h.get("stat") or "").strip().upper()
                    _h_tier = str(_last_h.get("tier") or "").strip().lower()
                    if _h_stat != "FREE" and (
                        _h_stat not in ("NONE", "")
                        or _h_tier not in ("", "free", "action")
                    ):
                        recent_entries.append(_last_h)

        if recent_entries:
            from mechanics.narrative import is_near_repeat_of_recent_action

            _ar_ignore_names = list(new_partners or []) + [
                game_engine._get_npc_name(n) for n in (eff_npcs or []) if n
            ]

            def _is_anti_repeat_eligible(ch: dict) -> bool:
                if not isinstance(ch, dict):
                    return False
                _ch_intent = str(ch.get("intent") or "").strip().lower()
                _ch_sub = str(ch.get("sub_intent") or "").strip().lower()
                _ch_lbl = str(ch.get("label") or "").strip().lower()
                if (
                    ch.get("_access_barrier")
                    or ch.get("_priority_slot")
                    or ch.get("_realm_portal")
                    or ch.get("_stealth_injected")
                    or ch.get("_auto_injected_bystander")
                    or ch.get("_companion_speak_choice")
                    or ch.get("_tactical_cover_choice")
                    or ch.get("is_quest_action")
                    or ch.get("is_story_quest")
                    or ch.get("is_climax_action")
                    or ch.get("_python_verified_quest")
                    or ch.get("_quest_dialogue_handoff")
                    or ch.get("is_bounty")
                    or ch.get("quest_id")
                    or ch.get("bounty_id")
                    or _ch_intent in ("anomalous_incursion_action", "anomalous_site_action")
                    or ch.get("site_action")
                    or ch.get("site_id")
                    or _ch_sub in ("redress", "pickup_item")
                    or "observe your surroundings" in _ch_lbl
                    or ch.get("ends_dialogue")
                    or ch.get("_pinned_dialogue_exit")
                    or str(ch.get("stat") or "").strip().upper() == "FREE"
                ):
                    return False
                return True

            _story_remaining = sum(1 for _mc in merged_choices if _is_anti_repeat_eligible(_mc))
            _kept_after_ar: list[dict] = []
            for _mc in merged_choices:
                if _is_anti_repeat_eligible(_mc) and is_near_repeat_of_recent_action(
                    str(_mc.get("label") or ""),
                    recent_entries,
                    candidate_stat=str(_mc.get("stat") or ""),
                    ignore_names=_ar_ignore_names,
                ):
                    if _story_remaining >= 5:
                        _story_remaining -= 1
                        continue
                    _mc["_demoted_repeat"] = True
                _kept_after_ar.append(_mc)
            merged_choices = _kept_after_ar

        merged_choices = _scale_open_exploration_choices(
            merged_choices, eff_npcs, session=session
        )

    # 5. Utility Free Actions
    merged_choices = _append_utility_free_actions(
        merged_choices,
        party=party,
        actors={} if _is_exiting_desire else actors,
        carrying_tether=carrying_tether,
        in_active_intimate_turn=in_active_intimate_turn,
        phys={} if _is_exiting_desire else phys,
    )

    if in_active_dialogue_turn and not in_active_intimate_turn and not has_access_barrier:
        merged_choices = pin_dialogue_exit_last(
            merged_choices,
            new_partners,
            max_total=8,
        )

    merged_choices = order_choices_canonically(
        merged_choices,
        in_dialogue=in_active_dialogue_turn,
    )
    merged_choices = _strip_hybrid_room_debug_choices(merged_choices)
    return _sanitize_choice_labels(merged_choices)
