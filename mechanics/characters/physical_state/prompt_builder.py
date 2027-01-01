"""LLM continuity prompt formatting for actor postures, garment layers, props, and intimate focus.

Belongs here: building NSFW, combat, and exploration physical continuity blocks for system prompts.
Does not belong here: SQLite mutations (`garments_db.py`) or location transition rules (`transitions_gifts.py`).
"""
from __future__ import annotations

import copy
from typing import Any, Dict, List

import db
from .defaults import (
    ALL_GARMENT_SLOTS,
    COMPOSURE_COMPOSED,
    STATE_NONE,
    STATE_REMOVED,
    STATE_WORN,
    _infer_initial_undergarments_state,
    detect_intimate_disengagement,
    init_default_physical_state,
    is_erotic_intimate_contact,
)
from .garments_db import (
    _match_actor_key,
    normalize_garment_state,
)


def _fmt_outer_or_foot_label(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return s
    low = s.lower()
    if low.startswith(("worn", "disheveled", "displaced", "removed", "none", "stripped", "unbuttoned", "open")):
        return s
    if normalize_garment_state(s) == STATE_WORN and low not in ("clothed", "on"):
        return f"worn ({s})"
    return s


def build_physical_prompt_block(session: dict, party: list, is_combat: bool = False,
                                 is_nsfw: bool = False, actions: list = None) -> str:
    """Builds a compact ~30-75 token continuity anchor to inject into the LLM system/user prompt."""
    session_id = session.get("id", 0)
    raw_sess_phys = session.get("physical_state")
    if isinstance(raw_sess_phys, dict) and raw_sess_phys.get("actors"):
        state = copy.deepcopy(raw_sess_phys)
    else:
        state = (db.get_session_physical_state(session_id) if session_id else None) or (copy.deepcopy(raw_sess_phys) if isinstance(raw_sess_phys, dict) else {})

    if not state or not isinstance(state, dict) or not state.get("actors"):
        scen_key = session.get("scenario", "fantasy")
        state = init_default_physical_state(session_id, party, scen_key)

    actors = state.get("actors", {})
    props = state.get("props", {})
    intimate_contact = state.get("intimate_contact", "none")

    party_names = set()
    human_player_names = set()
    lead_char: dict[str, Any] | None = None
    if party and isinstance(party, list):
        for entry in party:
            char = entry[0] if isinstance(entry, (tuple, list)) else entry
            if isinstance(char, dict) and char.get("name"):
                if lead_char is None:
                    lead_char = char
                c_name = char["name"].strip()
                party_names.add(c_name.lower())
                human_player_names.add(c_name.lower())
                matched_key = _match_actor_key(c_name, actors)
                if matched_key not in actors:
                    u_top_init, u_bot_init = _infer_initial_undergarments_state(char, session.get("scenario", "fantasy"), session_id=session_id)
                    actors[c_name] = {
                        "posture": "Standing alert",
                        "holding": "Empty hands",
                        "clothing": {
                            "outerwear": "none",
                            "top": "Clothed",
                            "bottom": "Clothed",
                            "under_top": u_top_init,
                            "under_bottom": u_bot_init,
                            "footwear": "Worn",
                        },
                        "stance": "Ready",
                        "composure": COMPOSURE_COMPOSED,
                    }
                    matched_key = c_name
                if matched_key in actors:
                    inv = entry[1] if isinstance(entry, (tuple, list)) and len(entry) > 1 else []
                    held_parts = []
                    eq_top = None
                    eq_outer = None
                    eq_outer_top_name: str | None = None
                    eq_armor_item: dict[str, Any] | None = None
                    eq_bot = None
                    eq_head = None
                    eq_face = None
                    eq_gloves = None
                    if isinstance(inv, list):
                        for item in inv:
                            if not isinstance(item, dict):
                                continue
                            if "equipped" in item and not bool(item.get("equipped")):
                                continue
                            s = item.get("slot")
                            n = item.get("name")
                            if s in ("Main Weapon", "Weapon", "Mainhand", "Main Hand") and n:
                                held_parts.append(str(n))
                            elif s in ("Off-Hand Weapon", "Shield", "Offhand", "Off-hand", "Off Hand") and n:
                                held_parts.append(str(n))
                            elif s in ("Outer Top", "Outerwear") and n:
                                eq_outer_top_name = str(n)
                            elif s == "Armor" and n:
                                eq_armor_item = item
                            elif s in ("Inner Top", "Top") and n:
                                eq_top = n
                            elif s == "Bottom" and n:
                                eq_bot = n
                            elif s == "Head" and n:
                                eq_head = n
                            elif s == "Face" and n:
                                eq_face = n
                            elif s == "Gloves" and n:
                                eq_gloves = n

                    if eq_armor_item is not None:
                        from mechanics.items.equipment.metadata import parse_equipment_metadata as _parse_eq_meta
                        from mechanics.items.equipment.slots import derive_armor_coverage as _derive_armor_cov
                        arm_meta = _parse_eq_meta(eq_armor_item)
                        arm_name = str(eq_armor_item.get("name") or "")
                        if _derive_armor_cov(eq_armor_item, arm_meta) != "concealable":
                            eq_outer = f"{eq_outer_top_name} over {arm_name}" if eq_outer_top_name else arm_name
                        else:
                            eq_outer = eq_outer_top_name or arm_name
                        if not eq_top and arm_name:
                            eq_top = arm_name
                    else:
                        eq_outer = eq_outer_top_name

                    eq_weapon = " & ".join(held_parts) if held_parts else None

                    curr_hold = actors[matched_key].get("holding")
                    if is_combat:
                        # Downed combatants drop items and have empty hands
                        if "downed" in str(actors[matched_key].get("posture", "")).lower() or actors[matched_key].get("stance") == "Incapacitated":
                            actors[matched_key]["holding"] = "Dropped / Empty hands"
                        # Active environmental room props in hand are retained as improvised weapons
                        elif curr_hold and curr_hold in props:
                            pass
                        else:
                            actors[matched_key]["holding"] = eq_weapon or "Empty hands"
                    elif curr_hold == "Weapon":
                        actors[matched_key]["holding"] = "Empty hands"
                    if eq_weapon:
                        actors[matched_key]["_equipped_weapon_label"] = eq_weapon

                    # Synchronize generic clothing placeholder with equipped armor/clothing
                    # Never overwrite explicit Removed/None states from live physical state
                    cloth = actors[matched_key].get("clothing")
                    if isinstance(cloth, dict):
                        if ("outerwear" not in cloth) or str(cloth.get("outerwear") or "").strip().lower() in ("none", ""):
                            if eq_outer:
                                cloth["outerwear"] = eq_outer
                        if cloth.get("top") in ("Clothed", "clothed") and eq_top:
                            cloth["top"] = eq_top
                        if cloth.get("bottom") in ("Clothed", "clothed") and eq_bot:
                            cloth["bottom"] = eq_bot
                        if eq_head and ("head" not in cloth or cloth.get("head") is None or str(cloth.get("head")).strip().lower() in ("", "none")):
                            cloth["head"] = eq_head
                        if eq_face and ("face" not in cloth or cloth.get("face") is None or str(cloth.get("face")).strip().lower() in ("", "none")):
                            cloth["face"] = eq_face
                        if eq_gloves and ("gloves" not in cloth or cloth.get("gloves") is None or str(cloth.get("gloves")).strip().lower() in ("", "none")):
                            cloth["gloves"] = eq_gloves
                        eq_acc_map = {}
                        if eq_head:
                            eq_acc_map["head"] = eq_head
                        if eq_face:
                            eq_acc_map["face"] = eq_face
                        if eq_gloves:
                            eq_acc_map["gloves"] = eq_gloves
                        if eq_outer:
                            eq_acc_map["outerwear"] = eq_outer
                        if eq_acc_map:
                            actors[matched_key]["_equipped_acc_labels"] = eq_acc_map

    # Include recruited party companions (session["party_npcs"]) in party_names and ensure baseline grounding
    party_npcs = (session.get("party_npcs") or []) if session else []
    if isinstance(party_npcs, list):
        for p_npc in party_npcs:
            if isinstance(p_npc, dict) and p_npc.get("name"):
                pn = p_npc["name"].strip()
                party_names.add(pn.lower())
                matched_comp = _match_actor_key(pn, actors)
                if matched_comp not in actors:
                    _comp_race_low = str(p_npc.get("race") or "").strip().lower()
                    _is_myobu_comp = _comp_race_low == "kitsune:myobu_fox"
                    _is_ghoul_canid_comp = _comp_race_low == "ghoul:canid"
                    _is_folklore_beast_comp = _is_myobu_comp or _is_ghoul_canid_comp
                    u_top, u_bot = ("none", "none") if _is_folklore_beast_comp else _infer_initial_undergarments_state(p_npc, session.get("scenario", "fantasy"), session_id=session.get("id"))
                    _beast_posture = "Poised on four silent canid paws" if _is_ghoul_canid_comp else "Poised on four spirit-fox paws"
                    _beast_holding = "Pale ash mist" if _is_ghoul_canid_comp else "Foxfire wisps"
                    actors[pn] = {
                        "posture": _beast_posture if _is_folklore_beast_comp else "Standing alert with party",
                        "holding": _beast_holding if _is_folklore_beast_comp else (p_npc.get("weapon") or "Equipped weapon"),
                        "clothing": {slot: STATE_NONE for slot in ALL_GARMENT_SLOTS} if _is_folklore_beast_comp else {
                            "outerwear": "none",
                            "top": "Clothed",
                            "bottom": "Clothed",
                            "under_top": u_top,
                            "under_bottom": u_bot,
                            "footwear": "Worn",
                        },
                        "stance": "Ready",
                        "composure": COMPOSURE_COMPOSED,
                        "is_wet": False,
                        "is_bloodied": False,
                        "climax_count": 0,
                        "in_refractory": False,
                    }

    def _actor_sort_priority(item):
        name, data = item
        if not isinstance(data, dict):
            return 3
        # Deceased characters sort last
        if data.get("stance") == "Dead" or "deceased" in str(data.get("posture", "")).lower():
            return 2
        # Living party members / companions sort first
        if name.strip().lower() in party_names:
            return 0
        # Living NPCs sort next
        return 1

    sorted_actors = sorted(actors.items(), key=_actor_sort_priority)

    _pb_node_id = str(session.get("current_node_id") or "").strip() if isinstance(session, dict) else ""
    _pb_allowed_props: set[str] = set()
    if props and session_id and _pb_node_id:
        try:
            from .defaults import is_prop_allowed_for_node, resolve_node_canonical_props
            _pb_allowed_props = resolve_node_canonical_props(session_id, _pb_node_id, str(session.get("scenario") or "fantasy"))
            if _pb_allowed_props:
                props = {
                    pk: pv
                    for pk, pv in props.items()
                    if is_prop_allowed_for_node(pk, str(pv or ""), _pb_allowed_props)
                }
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    lines = []

    # 1. SENSUAL / NSFW INTIMATE MODE
    is_disengaging = detect_intimate_disengagement(actions) if actions else False
    is_erotic_contact = is_erotic_intimate_contact(intimate_contact) and not is_disengaging
    if is_nsfw and not is_erotic_contact and not is_disengaging and actions:
        try:
            from mechanics.intimacy.intimate_excitement import classify_intimate_act
            _act_ok = True
            _act_strs = []
            for _a in (actions if isinstance(actions, list) else [actions]):
                if isinstance(_a, dict):
                    _chk = _a.get("check")
                    _tier = getattr(_chk, "tier", None) or (_chk.get("tier") if isinstance(_chk, dict) else None)
                    if _a.get("success") is False or _tier in ("fail", "crit_fail"):
                        _act_ok = False
                        break
                    _act_strs.append(str(_a.get("label", "")))
                else:
                    _act_strs.append(str(_a))
            if _act_ok and _act_strs:
                _cand_p_names = []
                if isinstance(session, dict):
                    try:
                        from mechanics.world.venues.mobility import get_session_dialogue_partners
                        _cand_p_names.extend(get_session_dialogue_partners(session))
                    except Exception:
                        pass
                for _an, _ in sorted_actors:
                    if _an.strip().lower() not in human_player_names and _an not in _cand_p_names:
                        _cand_p_names.append(_an)
                _joined_acts = " ".join(_act_strs)
                for _cp_name in (_cand_p_names or ["Partner"]):
                    _act_cl = classify_intimate_act(_joined_acts, intimate_contact_str=str(intimate_contact), partner_name=_cp_name)
                    if _act_cl.get("act_type", "none") not in ("none", "foreplay_nongenital"):
                        is_erotic_contact = True
                        break
        except Exception:
            pass
    if is_nsfw and is_erotic_contact:
        lines.append("### 💋 INTIMATE & PHYSICAL STATE (Internal Continuity Anchor):")
        lines.append("- Actors & Clothing:")
        for name, data in sorted_actors:
            if not isinstance(data, dict):
                continue
            posture = data.get("posture", "Standing")
            cloth = data.get("clothing", {})
            head = cloth.get("head")
            face = cloth.get("face")
            gloves = cloth.get("gloves")
            outer = cloth.get("outerwear")
            top = cloth.get("top", "Clothed")
            bot = cloth.get("bottom", "Clothed")
            u_top = cloth.get("under_top", "Worn")
            u_bot = cloth.get("under_bottom", "Worn")
            foot = cloth.get("footwear")
            holding = data.get("holding", "Empty hands")

            cloth_summary_parts = []
            _eq_acc = data.get("_equipped_acc_labels") if isinstance(data.get("_equipped_acc_labels"), dict) else {}
            _eq_wpn = str(data.get("_equipped_weapon_label") or "").strip()
            if head and str(head).strip().lower() not in ("none", "") and normalize_garment_state(str(head)) != STATE_NONE:
                if normalize_garment_state(str(head)) == STATE_REMOVED:
                    cloth_summary_parts.append("Head: Removed")
                else:
                    cloth_summary_parts.append(f"Head: {_fmt_outer_or_foot_label(head)}")
            elif _eq_acc.get("head") and head and normalize_garment_state(str(head)) == STATE_NONE:
                cloth_summary_parts.append("Head: Removed")
            if face and str(face).strip().lower() not in ("none", "") and normalize_garment_state(str(face)) != STATE_NONE:
                cloth_summary_parts.append("Face: Removed" if normalize_garment_state(str(face)) == STATE_REMOVED else f"Face: {_fmt_outer_or_foot_label(face)}")
            if outer and str(outer).lower() not in ("none", ""):
                cloth_summary_parts.append("Outerwear: Removed" if normalize_garment_state(str(outer)) == STATE_REMOVED else f"Outerwear: {_fmt_outer_or_foot_label(outer)}")
            cloth_summary_parts.append(f"Top: {top}")
            cloth_summary_parts.append(f"Bottom: {bot}")
            if gloves and str(gloves).strip().lower() not in ("none", "") and normalize_garment_state(str(gloves)) != STATE_NONE:
                cloth_summary_parts.append("Gloves: Removed (bare hands)" if normalize_garment_state(str(gloves)) == STATE_REMOVED else f"Gloves: {_fmt_outer_or_foot_label(gloves)}")
            elif _eq_acc.get("gloves") and gloves and normalize_garment_state(str(gloves)) == STATE_NONE:
                cloth_summary_parts.append("Gloves: Removed (bare hands)")
            if foot and str(foot).lower() not in ("worn", "none", ""):
                cloth_summary_parts.append("Footwear: Removed (barefoot)" if normalize_garment_state(str(foot)) == STATE_REMOVED else f"Footwear: {_fmt_outer_or_foot_label(foot)}")
            cloth_summary = ", ".join(cloth_summary_parts)

            if "none" in str(u_top).lower() or "none" in str(u_bot).lower():
                cloth_summary += f", Underwear: [Top: {u_top}, Bottom: {u_bot}]"
            elif u_top not in ("Worn", "on", "clothed") or u_bot not in ("Worn", "on", "clothed"):
                cloth_summary += f", Underwear: [Top: {u_top}, Bottom: {u_bot}]"

            holding_display = holding
            if _eq_wpn and str(holding or "").strip().lower() in ("", "none", "empty hands", "dropped / empty hands"):
                holding_display = f"{holding or 'Empty hands'} ({_eq_wpn} holstered/set aside)"
            _act_disp_i = str(data.get("current_action") or "").strip()
            _act_tag_i = f" [Action: {_act_disp_i}]" if _act_disp_i else ""
            actor_line = f"  * {name}: [Posture: {posture}]{_act_tag_i} [Clothing: {cloth_summary}] [Hands: {holding_display}]"
            comp = data.get("composure")
            if comp and comp != COMPOSURE_COMPOSED:
                actor_line += f" [Composure: {comp}]"
            if data.get("is_wet"):
                actor_line += " [Wet]"
            if data.get("is_bloodied"):
                actor_line += " [Bloodied]"

            lines.append(actor_line)

        lines.append(f"- Intimate Contact Stage: {intimate_contact}")
        from localization import is_dialogue_focal_label
        grounded_surface = str(session.get("focal_point") or "").strip() if isinstance(session, dict) else ""
        if is_dialogue_focal_label(grounded_surface):
            grounded_surface = ""
        if not grounded_surface and isinstance(session, dict) and isinstance(session.get("scene_stage_state"), dict):
            _pa_map = session["scene_stage_state"].get("player_anchors")
            if isinstance(_pa_map, dict):
                for _pa_rec in _pa_map.values():
                    if isinstance(_pa_rec, dict) and _pa_rec.get("focal_point") and not _pa_rec.get("is_dialogue_focal"):
                        _cand_sf = str(_pa_rec["focal_point"]).strip()
                        if not is_dialogue_focal_label(_cand_sf):
                            grounded_surface = _cand_sf
                            break
        if grounded_surface and "outside the locked entrance" not in grounded_surface.lower():
            lines.append(f"- [GROUNDED SCENE SURFACE: {grounded_surface}]")
        exc_info = state.get("excitement", {}) if isinstance(state, dict) else {}
        if isinstance(exc_info, dict) and exc_info.get("active"):
            last_act = str(exc_info.get("last_act") or "foreplay_nongenital").replace("_", " ")
            exc_actors = exc_info.get("actors", {}) or {}
            meter_parts = []
            for a_name, a_val in exc_actors.items():
                if isinstance(a_val, dict):
                    m_pct = a_val.get("meter", 0)
                    m_st = a_val.get("status", "Warming Up")
                    if a_val.get("just_climaxed") and int(m_pct or 0) < 100:
                        meter_parts.append(f"{a_name}: Climax Reached (Hypersensitive)")
                    else:
                        meter_parts.append(f"{a_name}: {m_pct}% ({m_st})")
            if meter_parts:
                lines.append(f"- Active Intimate Act: {last_act.upper()} | Excitement Meters: {' | '.join(meter_parts)}")
            from mechanics.intimacy.intimate_excitement import (
                describe_partner_arousal_qualitative as _desc_ar_q,
                get_partner_aroused_stack_count as _get_ar_cnt,
            )
            _arousal_cues = []
            for a_name, a_val in exc_actors.items():
                if not isinstance(a_val, dict) or a_name.strip().lower() in human_player_names:
                    continue
                _cue_txt = _desc_ar_q(_get_ar_cnt(a_val), int(a_val.get("put_off_turns", 0) or 0))
                if _cue_txt:
                    _arousal_cues.append(f"{a_name}: {_cue_txt}")
            if _arousal_cues:
                lines.append(f"- Partner Arousal Readiness: {' | '.join(_arousal_cues)}")
        lines.append(
            "- CONTINUITY DIRECTIVE: Strictly respect clothing removal states, worn undergarments, "
            "and each actor's exact current posture (e.g. kneeling, seated, standing, lying down), facing, and active intimate act directionality "
            "(who is giving vs receiving: e.g. non-genital foreplay, oral give/receive, manual give/receive, or penetrative intercourse). "
            "CLOTHING BARRIERS: Always inspect each actor's [Clothing: ...] state BEFORE narrating skin-to-skin, oral, manual-genital, or penetrative contact. "
            "If an actor's Bottom or Underwear is still worn (not Displaced, Removed, None, or Commando), you MUST explicitly narrate unfastening, pulling down, lifting, pushing aside, or removing those blocking clothes FIRST before contact. "
            "MICRO-SPATIAL TRANSITIONS: Never teleport characters between giving/receiving roles or opposite positions; if switching acts or roles (e.g. giving oral -> receiving oral, or oral -> intercourse), narrate the full physical repositioning step-by-step first. "
            "In `next_choices`, align every option with current postures, clothing states (explicitly mentioning pulling down/aside still-worn blocking garments), "
            "explicit transition verbs for any role/position switch, "
            "and the characters' current Excitement Meter percentages (only offer climax/finishing choices when a character's meter is high >= 85%, "
            "and allow natural transitions between acts/positions plus 1 natural pause/disengage option). "
            "If your prose loosens, pulls aside, puts back on, or removes any garment or accessory (outerwear, top, bottom, under_top, under_bottom, gloves, footwear, head, face) not already matching its state above, emit an @@META line: cloth: <Actor Name> | <slot>=<worn|disheveled|displaced|removed>. "
            "If your prose shifts any character's posture or physical position (e.g., kneeling between thighs, lying on back, straddling lap, on hands and knees, leaning over, seated upright), emit an @@META line: pose: <Actor Name> | <concise posture>. "
            "STRICTLY FORBIDDEN: Do NOT offer free exit aftercare choices (`NONE | 0`) until the player character reaches climax (excitement: 100%); once all active partner(s) climax, one skill-checked `CHA` aftercare option may accompany continuation choices. "
            "NEVER splice quest objectives, bounties, clues, documents, or room investigation props into intimate choices, "
            "and NEVER prefix intimate choices with ⭐, 🎯, or ⚡. "
            "If an actor is not wearing a bra or underwear underneath (e.g. Bra-less or Commando), "
            "they are completely bare underneath their clothes: NEVER describe unclasping, stripping, or removing a non-existent undergarment "
            "(NEVER describe peeling back, sliding aside, snapping, or removing non-existent panties or unhooking a non-existent bra)."
        )

        climax_info = state.get("climax_state", {}) if isinstance(state, dict) else {}
        ic_low_str = str(intimate_contact).lower()
        partner_peaked = climax_info.get("partner_climaxed", False) or "partner reached climax" in ic_low_str or "partner peaked" in ic_low_str
        player_peaked = (climax_info.get("player_climaxed", False) or "player reached climax" in ic_low_str) and "hypersensitive ongoing" not in ic_low_str
        premature_fin = (
            (bool(exc_info.get("premature_finish", False)) if isinstance(exc_info, dict) else False)
            or ("partner unsatisfied" in ic_low_str and "hypersensitive ongoing" not in ic_low_str)
        )
        partner_dem = bool(exc_info.get("partner_demanded", True)) if isinstance(exc_info, dict) else True
        unsat_list = (exc_info.get("unsatisfied_partners") if isinstance(exc_info, dict) else None) or []
        unsat_target_str = " and ".join(unsat_list) if unsat_list else "the partner"
        p_clim_map = climax_info.get("partner_climaxes") if isinstance(climax_info, dict) else None
        is_multi_partner_climax = isinstance(p_clim_map, dict) and len(p_clim_map) >= 2
        _exc_act_map_pb = (exc_info.get("actors") if isinstance(exc_info, dict) and isinstance(exc_info.get("actors"), dict) else {}) or {}
        player_just_climaxed = bool(
            any(
                isinstance(av, dict) and av.get("just_climaxed") and str(ak).strip().lower() in human_player_names
                for ak, av in _exc_act_map_pb.items()
            )
        )
        partner_just_climaxed = bool(
            any(
                isinstance(av, dict) and av.get("just_climaxed") and str(ak).strip().lower() not in human_player_names
                for ak, av in _exc_act_map_pb.items()
            )
        )
        if player_peaked and premature_fin:
            if partner_dem:
                lines.append(
                    f"- POST-CLIMAX UNSATISFIED PARTNER (DEMAND ACTIVE): The player character finished first while {unsat_target_str} is still aroused and unsatisfied! "
                    f"In `next_choices`, dynamically generate choices for the player to satisfy {unsat_target_str} using hands/fingers ([AGI]), mouth/tongue ([CHA]), "
                    "pushing through exhaustion ([END]), or resting in aftercare."
                )
            else:
                lines.append(
                    f"- POST-CLIMAX UNSATISFIED PARTNER: The player character finished first while {unsat_target_str} has not yet climaxed. "
                    f"In `next_choices`, dynamically offer options to tenderly please {unsat_target_str if unsat_list else 'her'} with hands/mouth or transition into warm aftercare."
                )
        elif (player_peaked or player_just_climaxed) and (partner_peaked or partner_just_climaxed):
            lines.append(
                "- MUTUAL CLIMAX REACHED: Both the player character and partner(s) have reached climax in this beat; "
                "depict BOTH climaxes vividly (never omit the player character's release), then allow natural transition into aftercare or hypersensitive continuation if unsatisfied."
            )
        elif player_just_climaxed:
            lines.append(
                "- PLAYER CLIMAX REACHED (HYPERSENSITIVE): The player character has just reached climax in this beat; "
                "depict their peak vividly and note lingering hypersensitive warmth as the scene continues naturally."
            )
        elif partner_peaked and (not player_peaked or "hypersensitive ongoing" in ic_low_str):
            primacy_lead = (
                "At least one NPC partner reached climax in the previous beat, but the player character has NOT finished yet!"
                if is_multi_partner_climax
                else "The NPC partner reached climax in the previous beat, but the player character has NOT finished yet!"
            )
            lines.append(
                f"- PLAYER CLIMAX PRIMACY ACTIVE: {primacy_lead} "
                "DO NOT narrate collapsing together or ending the session until the player character reaches climax or explicitly chooses to stop. "
                "Offer dynamic continuation, position shift, or release choices matching the current act and posture; once all active partner(s) have climaxed, you may also include one skill-checked `CHA` option to proceed to tender aftercare (keep any `NONE | 0` exit as a natural pause/withdrawal)."
            )
        else:
            lines.append(
                "- PACING DIRECTIVE: Do NOT narrate either character reaching climax until their Excitement Meter reaches 100%, "
                "and do NOT narrate collapsing into post-coital sleep/aftercare until the encounter concludes. "
                "STRICTLY FORBIDDEN: Do NOT offer aftercare options or aftercare choices in `next_choices` until the player character or all active partner(s) reach climax."
            )

        try:
            from mechanics.intimacy.intimate_excitement import (
                build_intimate_choice_blueprints,
                extract_worn_garment_summary,
                has_blocking_lower_garment,
                infer_last_act_from_state,
            )
            partners_list = []
            if isinstance(session, dict):
                try:
                    from mechanics.world.venues.mobility import get_session_dialogue_partners
                    partners_list = get_session_dialogue_partners(session)
                except Exception:
                    dp_val = session.get("dialogue_partners") or session.get("dialogue_partner")
                    if isinstance(dp_val, list):
                        partners_list = [str(p).strip() for p in dp_val if str(p).strip()]
                    elif isinstance(dp_val, str) and dp_val.strip():
                        partners_list = [dp_val.strip()]

            def _add_partner_if_missing(cand_p: str) -> None:
                c_str = str(cand_p or "").strip()
                if not c_str or c_str.lower() in ("partner", "none") or c_str.lower() in human_player_names:
                    return
                c_low = c_str.lower()
                c_first = (c_low.split() or [""])[0]
                for existing in partners_list:
                    ex_low = existing.lower()
                    ex_first = (ex_low.split() or [""])[0]
                    if c_low == ex_low or (len(c_first) >= 3 and c_first == ex_first):
                        return
                partners_list.append(c_str)

            if isinstance(exc_info, dict) and exc_info.get("active"):
                for cp_item in (exc_info.get("current_partners") or []):
                    _add_partner_if_missing(cp_item)
            if " with " in str(intimate_contact):
                rec_p = str(intimate_contact).split(" with ", 1)[1].split("(")[0].strip()
                if rec_p and rec_p.lower() != "partner":
                    for chunk in rec_p.split(","):
                        for sp in chunk.split(" and "):
                            _add_partner_if_missing(sp)
            if not partners_list:
                for a_name, _ in sorted_actors:
                    if a_name.strip().lower() not in human_player_names:
                        partners_list.append(a_name)
                        break

            partner_target = partners_list[0] if partners_list else "Partner"
            matched_partner_actor = _match_actor_key(partner_target, actors) if partner_target else ""

            player_posture_str = ""
            partner_posture_str = ""
            player_cloth_bp = None
            player_canon_bp = None
            partner_cloth_bp = None
            partner_canon_bp = None
            for a_name, a_data in sorted_actors:
                if not isinstance(a_data, dict):
                    continue
                if matched_partner_actor and a_name == matched_partner_actor:
                    if not partner_posture_str:
                        partner_posture_str = str(a_data.get("posture", ""))
                    if partner_cloth_bp is None and isinstance(a_data.get("clothing"), dict):
                        partner_cloth_bp = a_data.get("clothing")
                        partner_canon_bp = a_data.get("canonical_outfit") if isinstance(a_data.get("canonical_outfit"), dict) else None
                elif a_name.strip().lower() in human_player_names and not player_posture_str:
                    player_posture_str = str(a_data.get("posture", ""))
                    if player_cloth_bp is None and isinstance(a_data.get("clothing"), dict):
                        player_cloth_bp = a_data.get("clothing")
                        player_canon_bp = a_data.get("canonical_outfit") if isinstance(a_data.get("canonical_outfit"), dict) else None
                elif not partner_posture_str:
                    partner_posture_str = str(a_data.get("posture", ""))
                    if partner_cloth_bp is None and isinstance(a_data.get("clothing"), dict):
                        partner_cloth_bp = a_data.get("clothing")
                        partner_canon_bp = a_data.get("canonical_outfit") if isinstance(a_data.get("canonical_outfit"), dict) else None

            exc_actors_map = (exc_info.get("actors", {}) if isinstance(exc_info, dict) else {}) or {}
            matched_partner_exc = _match_actor_key(partner_target, exc_actors_map) if partner_target else ""
            p_meter_val = 0
            n_meter_val = 0
            for k_act, v_act in exc_actors_map.items():
                if not isinstance(v_act, dict):
                    continue
                if matched_partner_exc and k_act == matched_partner_exc:
                    n_meter_val = int(v_act.get("meter", 0) or 0)
                elif k_act.strip().lower() in human_player_names:
                    p_meter_val = int(v_act.get("meter", 0) or 0)
                elif not matched_partner_exc and not n_meter_val:
                    n_meter_val = int(v_act.get("meter", 0) or 0)

            contacts = []
            if isinstance(session, dict) and session.get("id"):
                try:
                    contacts = db.get_contacts(session["id"]) or []
                except Exception:
                    contacts = []

            spots_val = None
            discovered_intimate_bp: Dict[str, Any] = {}
            if partner_target and contacts:
                pt_low = partner_target.lower()
                pt_first = (pt_low.split() or [""])[0]
                for c_rec in contacts:
                    c_name_low = str(c_rec.get("name", "")).strip().lower()
                    c_first = (c_name_low.split() or [""])[0]
                    if c_name_low == pt_low or (pt_first and len(pt_first) >= 3 and c_first == pt_first):
                        c_appr = c_rec.get("appearance") or {}
                        if isinstance(c_appr, dict):
                            if c_appr.get("sensitive_spots_revealed") or c_appr.get("turn_ons_revealed"):
                                spots_val = c_appr.get("sensitive_spots")
                            if c_appr.get("turn_ons_revealed"):
                                discovered_intimate_bp["desires"] = c_appr.get("desires") or c_appr.get("turn_ons")
                            if c_appr.get("fetishes_revealed"):
                                discovered_intimate_bp["kinks"] = c_appr.get("fetishes") or c_appr.get("kinks")
                            if c_appr.get("act_preferences_revealed"):
                                discovered_intimate_bp["act_likes"] = c_appr.get("act_likes") or c_appr.get("favorite_acts")
                                discovered_intimate_bp["act_dislikes"] = c_appr.get("act_dislikes") or c_appr.get("disliked_acts")
                        if isinstance(session, dict) and session.get("id"):
                            try:
                                _cid_bp = int(session.get("character_id") or 0)
                                _nid_bp = c_rec.get("npc_id") or c_rec.get("name") or partner_target
                                _disc_rows_bp = db.get_contact_dossier_discoveries(session["id"], _cid_bp, _nid_bp) or []
                                _cat_map = {
                                    "sensitive_spot": "sensitive_spots",
                                    "desire": "desires",
                                    "kink": "kinks",
                                    "act_pref": "act_likes",
                                }
                                for _dr in _disc_rows_bp:
                                    if not isinstance(_dr, dict):
                                        continue
                                    _cat = str(_dr.get("fact_category") or _dr.get("category") or "").strip().lower()
                                    _lbl = str(_dr.get("fact_value") or _dr.get("item_label") or _dr.get("fact_key") or _dr.get("item_key") or "").strip()
                                    if not _lbl:
                                        continue
                                    if _cat == "act_pref":
                                        from mechanics.intimacy.preferences import normalize_intimate_preferences, resolve_preference_id
                                        _np_bp = normalize_intimate_preferences(c_appr if isinstance(c_appr, dict) else {})
                                        _cid_dr = resolve_preference_id(_lbl)
                                        _raw_likes = str((c_appr.get("act_likes") if isinstance(c_appr, dict) else "") or "").lower()
                                        _raw_dislikes = str((c_appr.get("act_dislikes") if isinstance(c_appr, dict) else "") or "").lower()
                                        _lbl_low = _lbl.lower()
                                        if _cid_dr and _cid_dr in (_np_bp.get("dislikes") or []):
                                            from mechanics.intimacy.preferences import INTIMATE_PREFERENCE_CATALOG as _IPC_BP
                                            _sp_bp = _IPC_BP.get(_cid_dr)
                                            _tgt = "turn_offs" if (_sp_bp and _sp_bp.domain == "dealbreakers") else "act_dislikes"
                                        elif _cid_dr and _cid_dr in (_np_bp.get("likes") or []):
                                            _tgt = "act_likes"
                                        else:
                                            _tgt = "act_dislikes" if (_lbl_low in _raw_dislikes and _lbl_low not in _raw_likes) else "act_likes"
                                        discovered_intimate_bp.setdefault(_tgt, [])
                                        if isinstance(discovered_intimate_bp[_tgt], list):
                                            discovered_intimate_bp[_tgt].append(_lbl)
                                    elif _cat == "turn_off":
                                        discovered_intimate_bp.setdefault("turn_offs", [])
                                        if isinstance(discovered_intimate_bp["turn_offs"], list):
                                            discovered_intimate_bp["turn_offs"].append(_lbl)
                                    elif _cat in _cat_map:
                                        _tk = _cat_map[_cat]
                                        discovered_intimate_bp.setdefault(_tk, [])
                                        if isinstance(discovered_intimate_bp[_tk], list):
                                            discovered_intimate_bp[_tk].append(_lbl)
                                if not spots_val and discovered_intimate_bp.get("sensitive_spots"):
                                    spots_val = discovered_intimate_bp["sensitive_spots"]
                            except Exception:
                                pass
                        break

            # Multi-partner assembly
            partner_climaxes_map = climax_info.get("partner_climaxes") if isinstance(climax_info, dict) else None
            partner_actors_list = []
            if len(partners_list) >= 2:
                for p_cand in partners_list:
                    p_cand_match = _match_actor_key(p_cand, exc_actors_map) if p_cand else ""
                    p_cand_meter = 0
                    if p_cand_match and p_cand_match in exc_actors_map:
                        p_cand_meter = int(exc_actors_map[p_cand_match].get("meter", 0) or 0)
                    else:
                        for k_act, v_act in exc_actors_map.items():
                            if isinstance(v_act, dict) and _match_actor_key(p_cand, {k_act: True}) == k_act:
                                p_cand_meter = int(v_act.get("meter", 0) or 0)
                                break

                    p_pa_cand = _match_actor_key(p_cand, actors) if p_cand else ""
                    p_cand_posture = ""
                    if p_pa_cand and p_pa_cand in actors:
                        p_cand_posture = str(actors[p_pa_cand].get("posture", ""))
                    else:
                        for k_pa, v_pa in actors.items():
                            if isinstance(v_pa, dict) and _match_actor_key(p_cand, {k_pa: True}) == k_pa:
                                p_cand_posture = str(v_pa.get("posture", ""))
                                break

                    p_cand_spots = None
                    p_cand_gender = "Female"
                    if contacts:
                        p_low = p_cand.lower()
                        p_first = (p_low.split() or [""])[0]
                        for c_rec in contacts:
                            c_name_low = str(c_rec.get("name", "")).strip().lower()
                            c_first = (c_name_low.split() or [""])[0]
                            if c_name_low == p_low or (p_first and len(p_first) >= 3 and c_first == p_first):
                                p_cand_gender = c_rec.get("gender") or (c_rec.get("appearance") or {}).get("gender") or "Female"
                                c_appr = c_rec.get("appearance") or {}
                                if isinstance(c_appr, dict) and (c_appr.get("sensitive_spots_revealed") or c_appr.get("turn_ons_revealed")):
                                    p_cand_spots = c_appr.get("sensitive_spots")
                                break

                    p_cand_clim = False
                    if partner_climaxes_map and isinstance(partner_climaxes_map, dict):
                        p_clim_k = _match_actor_key(p_cand, partner_climaxes_map)
                        p_cand_clim = bool(partner_climaxes_map.get(p_clim_k or p_cand, False))
                    else:
                        p_cand_clim = bool(partner_peaked)

                    partner_actors_list.append({
                        "name": p_cand,
                        "meter": p_cand_meter,
                        "posture": p_cand_posture,
                        "climaxed": p_cand_clim,
                        "sensitive_spots": p_cand_spots,
                        "gender": p_cand_gender,
                    })

            if partner_actors_list:
                n_meter_val = max(int(p.get("meter", 0) or 0) for p in partner_actors_list)

            _act_text = " ".join(
                str(a.get("label", "") if isinstance(a, dict) else a)
                for a in (actions or [])
            )
            primary_gender = "Female"
            openness_profile_bp = None
            demeanor_bp = ""
            dynamic_bp = ""
            if contacts and partner_target:
                from mechanics.intimacy import (
                    compute_with_you_comfort,
                    normalize_openness_tier,
                    resolve_openness_contrast,
                )
                p_low = partner_target.lower()
                p_first = (p_low.split() or [""])[0]
                for c_rec in contacts:
                    c_name_low = str(c_rec.get("name", "")).strip().lower()
                    c_first = (c_name_low.split() or [""])[0]
                    if c_name_low == p_low or (p_first and len(p_first) >= 3 and c_first == p_first):
                        primary_gender = c_rec.get("gender") or (c_rec.get("appearance") or {}).get("gender") or "Female"
                        _c_app_bp = c_rec.get("appearance") or {}
                        demeanor_bp = str(_c_app_bp.get("intimate_demeanor") or c_rec.get("intimate_demeanor") or "")
                        dynamic_bp = str(_c_app_bp.get("intimate_dynamic") or _c_app_bp.get("dynamic") or c_rec.get("intimate_dynamic") or "")
                        _raw_op_bp = _c_app_bp.get("erotic_openness") or _c_app_bp.get("openness") or ""
                        if _raw_op_bp:
                            _op_t_bp = normalize_openness_tier(_raw_op_bp)
                            _sh_bp = int(len(c_rec.get("gameplay_intimate_events") or []))
                            _pre_cm_bp = compute_with_you_comfort(
                                _op_t_bp,
                                relationship_score=int(c_rec.get("relationship_score", c_rec.get("score", 0)) or 0),
                                relationship_track=str(c_rec.get("relationship_track") or c_rec.get("track") or "platonic"),
                                shared_intimate_count=_sh_bp,
                                is_hostile=(str(c_rec.get("disposition") or "").strip().lower() == "hostile"),
                            )
                            _cont_bp = resolve_openness_contrast(
                                _op_t_bp,
                                _c_app_bp.get("intimate_demeanor") or "",
                                _c_app_bp.get("intimate_dynamic") or _c_app_bp.get("dynamic") or "",
                                intercourse_experience=str(_c_app_bp.get("intercourse_experience") or ""),
                                shared_intimate_count=_sh_bp,
                                comfort_stage=_pre_cm_bp["stage"],
                            )
                            _cm_bp = compute_with_you_comfort(
                                _op_t_bp,
                                relationship_score=int(c_rec.get("relationship_score", c_rec.get("score", 0)) or 0),
                                relationship_track=str(c_rec.get("relationship_track") or c_rec.get("track") or "platonic"),
                                shared_intimate_count=_sh_bp,
                                is_hostile=(str(c_rec.get("disposition") or "").strip().lower() == "hostile"),
                                contrast_archetype=_cont_bp["archetype"],
                                bluff_crack_active=_cont_bp["bluff_crack_active"],
                            )
                            openness_profile_bp = {
                                "tier": _op_t_bp,
                                "comfort_stage": _cm_bp["stage"],
                                "contrast_archetype": _cont_bp["archetype"],
                                "bluff_crack_active": bool(_cont_bp["bluff_crack_active"]),
                                "hidden_fire_active": bool(_cont_bp["archetype"] == "hidden_fire" and _cont_bp["mechanical_active"]),
                            }
                        break

            _flow_bp = state.get("intimacy_flow") if isinstance(state, dict) and isinstance(state.get("intimacy_flow"), dict) else {}
            _stage_bp = str(_flow_bp.get("stage") or (exc_info.get("stage") if isinstance(exc_info, dict) else "") or "").strip().upper()
            _active_bid_bp = dict(_flow_bp["active_bid"]) if isinstance(_flow_bp.get("active_bid"), dict) else None
            _scene_pos_bp = str((state.get("scene_position") if isinstance(state, dict) else "") or _flow_bp.get("scene_position") or "")
            _surface_bp = str((state.get("contact_surface") if isinstance(state, dict) else "") or _flow_bp.get("contact_surface") or "")
            _recent_lbls_bp: List[str] = []
            if isinstance(session, dict) and isinstance(session.get("history"), list):
                for _h_bp in session["history"][-4:]:
                    if isinstance(_h_bp, dict) and _h_bp.get("type") == "action" and _h_bp.get("action"):
                        _recent_lbls_bp.append(str(_h_bp["action"]))
            _sat_map_pb: Dict[str, str] = {}
            if isinstance(exc_info, dict):
                for _sk_pb, _sv_pb in (exc_info.get("partner_satisfaction") or {}).items():
                    if _sk_pb and _sv_pb:
                        _sat_map_pb[str(_sk_pb)] = str(_sv_pb).strip().lower()
                for _ek_pb, _ev_pb in (exc_info.get("actors") or {}).items():
                    if isinstance(_ev_pb, dict) and _ev_pb.get("satisfaction_state"):
                        _sat_map_pb.setdefault(str(_ek_pb), str(_ev_pb["satisfaction_state"]).strip().lower())
            _pl_gender_pb = str((lead_char.get("gender") if isinstance(lead_char, dict) else "") or "Male")
            _pl_app_pb = (lead_char.get("appearance") if isinstance(lead_char, dict) and isinstance(lead_char.get("appearance"), dict) else {})
            _pl_has_penis_pb = _pl_app_pb.get("has_penis") if "has_penis" in _pl_app_pb else (lead_char.get("has_penis") if isinstance(lead_char, dict) and "has_penis" in lead_char else None)
            bp = build_intimate_choice_blueprints(
                partner_name=partner_target,
                last_act=infer_last_act_from_state(state, action_str=_act_text),
                player_posture=player_posture_str,
                partner_posture=partner_posture_str,
                player_meter=p_meter_val,
                partner_meter=n_meter_val,
                partner_climaxed=bool(partner_peaked),
                player_climaxed=bool(player_peaked),
                premature_finish=bool(premature_fin),
                partner_demanded=bool(partner_dem),
                sensitive_spots=spots_val,
                partner_actors=partner_actors_list if len(partner_actors_list) >= 2 else None,
                partner_gender=primary_gender,
                discovered_intimate=discovered_intimate_bp or None,
                openness_profile=openness_profile_bp,
                stage=_stage_bp if _stage_bp in ("S3", "S4", "S5", "S6") else "",
                active_bid=_active_bid_bp,
                player_bottom_worn=has_blocking_lower_garment(player_cloth_bp, player_canon_bp),
                partner_bottom_worn=has_blocking_lower_garment(partner_cloth_bp, partner_canon_bp),
                demeanor=demeanor_bp,
                dynamic=dynamic_bp,
                scene_position=_scene_pos_bp,
                contact_surface=_surface_bp,
                player_worn_garments=extract_worn_garment_summary(player_cloth_bp, player_canon_bp),
                partner_worn_garments=extract_worn_garment_summary(partner_cloth_bp, partner_canon_bp),
                recent_choice_labels=_recent_lbls_bp[-2:],
                partner_satisfaction_map=_sat_map_pb,
                player_gender=_pl_gender_pb,
                player_has_penis=_pl_has_penis_pb,
            )
            lines.extend(bp.get("guide_lines", []))
        except Exception:
            pass


    # 2. TACTICAL COMBAT MODE
    elif is_combat:
        lines.append("### ⚔️ TACTICAL COMBAT STANCES & ENGAGEMENT (Internal Continuity Anchor):")
        lines.append("- Combatant Stances & Hands:")
        for name, data in sorted_actors:
            if not isinstance(data, dict):
                continue
            posture = data.get("posture", "Standing")
            holding = data.get("holding", "Equipped weapon")
            stance = data.get("stance", "Guarded")
            rel_pos = data.get("relative_position")
            tether = data.get("tether")
            
            _act_disp_c = str(data.get("current_action") or "").strip()
            _act_tag_c = f" [Action: {_act_disp_c}]" if _act_disp_c else ""
            line_str = f"  * {name}: [Stance: {stance}] [Posture: {posture}]{_act_tag_c} [Wielding: {holding}]"
            if rel_pos:
                line_str += f" [Pos: {rel_pos}]"
            if tether:
                line_str += f" [Tether: {tether}]"
            comp = data.get("composure")
            if comp and comp != COMPOSURE_COMPOSED:
                line_str += f" [Composure: {comp}]"
            if data.get("is_wet"):
                line_str += " [Wet]"
            if data.get("is_bloodied"):
                line_str += " [Bloodied]"
            lines.append(line_str)

        combat_focus = state.get("combat_focus", "none")
        if combat_focus and combat_focus != "none":
            lines.append(f"- Tactical Focus: {combat_focus}")

        import game_engine
        monsters = game_engine.get_active_enemies(session)
        if isinstance(monsters, list) and monsters:
            m_names = [str(m.get("name", "Monster")) if isinstance(m, dict) else str(m) for m in monsters if m]
            if m_names:
                lines.append(f"- Enemies Engaged: {', '.join(m_names)}")

        if props:
            recent_props = list(props.items())[-3:]
            prop_str = ", ".join(f"{k} ({v})" for k, v in recent_props)
            lines.append(f"- Cover / Environment Props: {prop_str}")
        lines.append(
            "- CONTINUITY DIRECTIVE: Maintain weapon hands, combat positions (Melee vs Backline Cover), "
            "and prone/knockdown conditions consistently without contradictory weapon shifts."
        )

    # 3. STANDARD EXPLORATION / SOCIAL MODE
    else:
        from mechanics.characters.rosters.origin_mode import is_child_player_profile as _is_child_profile
        is_child_prompt = _is_child_profile(session if isinstance(session, dict) else {}, lead_char)
        lines.append("### 🪑 PHYSICAL SCENE & MICRO-STATE (Internal Continuity Anchor):")
        lines.append("- Positions & Held Objects:")
        has_any_commando_or_braless = False
        has_any_provocative = False
        for name, data in sorted_actors[:5]:
            if not isinstance(data, dict):
                continue
            posture = data.get("posture", "Standing")
            holding = data.get("holding", "Empty hands")
            rel_pos = data.get("relative_position")
            tether = data.get("tether")
            
            cloth = data.get("clothing") if isinstance(data.get("clothing"), dict) else {}
            head = cloth.get("head")
            face = cloth.get("face")
            gloves = cloth.get("gloves")
            outer = cloth.get("outerwear")
            top = cloth.get("top", "Clothed")
            bot = cloth.get("bottom", "Clothed")
            u_top = cloth.get("under_top", "Worn")
            u_bot = cloth.get("under_bottom", "Worn")
            foot = cloth.get("footwear")

            u_top_low = str(u_top).lower()
            u_bot_low = str(u_bot).lower()
            has_special_under = (
                ("n/a" not in u_top_low and any(k in u_top_low for k in ("none", "bra-less", "braless", "free"))) or
                ("n/a" not in u_bot_low and any(k in u_bot_low for k in ("none", "commando", "freeball")))
            )
            if has_special_under:
                has_any_commando_or_braless = True

            if (
                "[provocative]" in str(top).lower() or
                "[provocative]" in str(bot).lower() or
                "[provocative]" in str(outer).lower() or
                "provocative" in str(cloth.get("social_flags", [])).lower()
            ):
                has_any_provocative = True

            _eq_acc = data.get("_equipped_acc_labels") if isinstance(data.get("_equipped_acc_labels"), dict) else {}
            _eq_wpn = str(data.get("_equipped_weapon_label") or "").strip()
            holding_display = holding
            if _eq_wpn and str(holding or "").strip().lower() in ("", "none", "empty hands", "dropped / empty hands"):
                holding_display = f"{holding or 'Empty hands'} ({_eq_wpn} holstered/set aside)"
            _act_disp_pb = str(data.get("current_action") or "").strip()
            _act_tag_pb = f" [Action: {_act_disp_pb}]" if _act_disp_pb else ""
            line_str = f"  * {name}: [Posture: {posture}]{_act_tag_pb} [Holding: {holding_display}]"
            has_special_head = bool(head and str(head).strip().lower() not in ("none", "") and normalize_garment_state(str(head)) != STATE_NONE)
            has_special_face = bool(face and str(face).strip().lower() not in ("none", "") and normalize_garment_state(str(face)) != STATE_NONE)
            has_special_gloves = bool(gloves and str(gloves).strip().lower() not in ("none", "") and normalize_garment_state(str(gloves)) != STATE_NONE)
            has_special_outer = outer and str(outer).lower() not in ("none", "")
            has_special_foot = foot and str(foot).lower() not in ("worn", "none", "")
            if is_nsfw or has_special_under or has_special_head or has_special_face or has_special_gloves or has_special_outer or (top and top != "Clothed") or (bot and bot != "Clothed") or has_special_foot:
                cloth_summary_parts = []
                if has_special_head:
                    cloth_summary_parts.append("Head: Removed" if normalize_garment_state(str(head)) == STATE_REMOVED else f"Head: {_fmt_outer_or_foot_label(head)}")
                if has_special_face:
                    cloth_summary_parts.append("Face: Removed" if normalize_garment_state(str(face)) == STATE_REMOVED else f"Face: {_fmt_outer_or_foot_label(face)}")
                if has_special_outer:
                    cloth_summary_parts.append("Outerwear: Removed" if normalize_garment_state(str(outer)) == STATE_REMOVED else f"Outerwear: {_fmt_outer_or_foot_label(outer)}")
                cloth_summary_parts.append(f"Top: {top}")
                cloth_summary_parts.append(f"Bottom: {bot}")
                if has_special_gloves:
                    cloth_summary_parts.append("Gloves: Removed (bare hands)" if normalize_garment_state(str(gloves)) == STATE_REMOVED else f"Gloves: {_fmt_outer_or_foot_label(gloves)}")
                if has_special_foot:
                    cloth_summary_parts.append("Footwear: Removed (barefoot)" if normalize_garment_state(str(foot)) == STATE_REMOVED else f"Footwear: {_fmt_outer_or_foot_label(foot)}")
                cloth_summary = ", ".join(cloth_summary_parts)

                if (is_nsfw or has_special_under) and not is_child_prompt and (u_top or u_bot):
                    cloth_summary += f", Underwear: [Top: {u_top}, Bottom: {u_bot}]"
                line_str += f" [Clothing: {cloth_summary}]"

            if rel_pos:
                line_str += f" [Pos: {rel_pos}]"
            if tether:
                line_str += f" [Tether: {tether}]"
            comp = data.get("composure")
            if comp and comp != COMPOSURE_COMPOSED:
                line_str += f" [Composure: {comp}]"
            if data.get("is_wet"):
                line_str += " [Wet]"
            if data.get("is_bloodied"):
                line_str += " [Bloodied]"
            lines.append(line_str)

        if props:
            recent_props = list(props.items())[-4:]
            prop_str = ", ".join(f"{k} ({v})" for k, v in recent_props)
            lines.append(f"- Interactive Props in Reach: {prop_str}")

        if intimate_contact != "none":
            lines.append(f"- Ongoing Physical Contact: {intimate_contact}")

        lines.append(
            "- CONTINUITY DIRECTIVE: Maintain physical consistency with these postures, actions, and held items. "
            "Items, food, or props held by or associated with NPCs belong strictly to that NPC and NEVER transfer to the player's possession without an explicit narrative handoff/exchange. "
            "In `next_choices`, NEVER generate choices offering or sharing items the player does not carry in their inventory. "
            "If an actor moves, stands, holsters/draws a weapon, or puts down an object, emit updated `pose:` in `@@META` (optionally with `action=<concise action>`). "
            "If an actor removes or puts back on gloves, headwear, facewear, outerwear, or footwear, emit `cloth: <Actor Name> | <gloves|head|face|outerwear|footwear>=<removed|worn>` in `@@META`. "
            "Do NOT reference removed gloves/gear or holstered weapons as actively worn or in-hand."
        )
        if (is_nsfw or has_any_commando_or_braless) and not is_child_prompt:
            lines.append(
                "- UNDERGARMENT CONTINUITY: Strictly respect worn undergarments and commando/bra-less states. "
                "If an actor is wearing NO underwear (e.g. None (Commando)) or NO bra (e.g. None (Bra-less)), "
                "they are completely bare underneath their clothing. "
                "STRICTLY FORBIDDEN: If their skirt, dress, or bottoms are lifted, opened, pulled down, or revealed, "
                "NEVER narrate peeling back, sliding aside, snapping, or removing phantom panties/underwear—they are completely bare underneath."
            )
        if has_any_provocative:
            lines.append(
                "- DRESS CODE & PROVOCATIVE ATTIRE CONTINUITY: One or more actors are wearing noticeably revealing or provocative attire ([provocative]). "
                "In public school areas, faculty/teachers should deliver strict reprimands or dress-code warnings, and peers will tease, whisper, or blush. "
                "In intimate or private settings, this bold attire naturally amplifies tension, excitement, and flirtatious reactions."
            )

    return "\n".join(lines)
