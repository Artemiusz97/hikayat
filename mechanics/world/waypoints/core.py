from __future__ import annotations
"""
Waypoint LLM prompt blocks, UI markers, and session persistence.
"""
import re
from typing import Optional

import db
from mechanics.narrative.quests.blueprints import _scrub_comms_text
from .templates import ensure_multi_stage_waypoints
from .matching import (
    check_location_matches_waypoint,
    get_story_quest_climax_location,
    normalize_waypoint_trigger,
    resolve_effective_waypoint_location,
    is_waypoint_npc_present_in_scene,
    resolve_waypoint_target_npc,
    can_waypoint_match_via_npc_presence,
)



def build_waypoint_prompt_block(session_id: int, current_location: str, destination_location: str = "", session: Optional[dict] = None) -> str:
    """Builds the [ACTIVE QUEST WAYPOINTS] block for the LLM system prompt."""
    ctx = session.get("_ctx") if isinstance(session, dict) else None
    if session_id:
        try:
            from mechanics.characters.physical_state import is_erotic_intimate_contact
            phys_st = (session.get("physical_state") if isinstance(session, dict) else None) or db.get_session_physical_state(session_id)
            if isinstance(phys_st, dict):
                ic_str = str(phys_st.get("intimate_contact", "") or "")
                if is_erotic_intimate_contact(ic_str) or "aftercare" in ic_str.lower():
                    return ""
        except Exception:
            pass
    active_wps = (
        list(ctx.active_waypoints)
        if ctx is not None and getattr(ctx, "_cache", None) and "active_waypoints" in ctx._cache
        else db.get_all_session_active_waypoints(session_id)
    )
    story_quest, climax_loc = get_story_quest_climax_location(session_id)

    pre_turn_res = session.get("_pre_turn_quest_res") if isinstance(session, dict) else {}
    staged_advances = pre_turn_res.get("staged_advances") or {} if isinstance(pre_turn_res, dict) else {}
    pk_by_qid = pre_turn_res.get("preview_key_clues_by_qid") or {} if isinstance(pre_turn_res, dict) else {}

    resolved_payoff_notices = []
    if staged_advances:
        filtered_wps = []
        for wp in active_wps:
            wp_qid = str(wp.get("quest_id") or "")
            wp_so = wp.get("sub_obj_id")
            adv_key = f"{wp_qid}:{wp_so}"
            if adv_key in staged_advances:
                adv = staged_advances[adv_key]
                wp_pk = pk_by_qid.get(wp_qid) if isinstance(pk_by_qid, dict) else None
                payoff_details = []
                if adv.get("reveal"):
                    clean_rev = _scrub_comms_text(str(adv["reveal"]))
                    if clean_rev:
                        payoff_details.append(clean_rev)
                elif adv.get("key_clue_lead"):
                    clean_lead = _scrub_comms_text(str(adv["key_clue_lead"]))
                    if clean_lead:
                        payoff_details.append(clean_lead)
                elif adv.get("key_clue_title"):
                    clean_title = _scrub_comms_text(str(adv["key_clue_title"]))
                    if clean_title:
                        payoff_details.append(clean_title)
                elif isinstance(wp_pk, dict) and wp_pk.get("title"):
                    clean_pk = _scrub_comms_text(str(wp_pk["title"]))
                    if clean_pk:
                        payoff_details.append(clean_pk)
                if adv.get("handover"):
                    clean_ho = _scrub_comms_text(str(adv["handover"]))
                    if clean_ho:
                        payoff_details.append(f"Handover: {clean_ho}")
                if adv.get("next_pointer"):
                    clean_np = _scrub_comms_text(str(adv["next_pointer"]))
                    if clean_np:
                        payoff_details.append(f"Next: {clean_np}")
                detail_str = f" ({'; '.join(payoff_details)})" if payoff_details else ""
                if adv.get("fail_forward"):
                    resolved_payoff_notices.append(
                        f"  [QUEST BEAT RESOLVED — FAIL-FORWARD PAYOFF]: The stage for '{wp.get('quest_title', 'Quest')}' shifted via complication{detail_str}! "
                        f"Narrate the setback and resulting pivot vividly."
                    )
                else:
                    resolved_payoff_notices.append(
                        f"  [QUEST BEAT RESOLVED — MANDATORY PAYOFF]: The prior stage for '{wp.get('quest_title', 'Quest')}' was completed this turn{detail_str}! "
                        f"Narrate the breakthrough/discovery vividly and transition smoothly to the next objective."
                    )
                nxt_wp = adv.get("next_waypoint")
                if nxt_wp and not adv.get("all_stages_complete"):
                    nxt_wp_merged = dict(wp)
                    nxt_wp_merged.update(nxt_wp)
                    filtered_wps.append(nxt_wp_merged)
            else:
                filtered_wps.append(wp)
        active_wps = filtered_wps

    # --- Phone Appointments: inject meetup NPC presence ---
    appointment_lines = []
    pending_appointments = (
        list(ctx.pending_appointments)
        if ctx is not None and getattr(ctx, "_cache", None) and "pending_appointments" in ctx._cache
        else db.get_phone_appointments(session_id, status="pending")
    )
    for appt in pending_appointments:
        appt_loc = appt.get("rendezvous_location", "")
        npc_name = appt.get("npc_name", "")
        npc_id = appt.get("npc_id", "")
        if not appt_loc or not npc_name:
            continue
        at_rendezvous = check_location_matches_waypoint(current_location, appt_loc) or (
            bool(destination_location) and check_location_matches_waypoint(destination_location, appt_loc)
        )
        if at_rendezvous:
            appointment_lines.append(
                f"💌 MEETUP APPOINTMENT — {npc_name} agreed via DM to meet here at {appt_loc}.\n"
                f"   => {npc_name} IS PRESENT AT THIS LOCATION waiting for the player. You MUST include "
                f"them in `npcs_present` and narrate their arrival/presence in the scene. "
                f"Do NOT have them be absent or mention they haven't arrived. They are here."
            )

    if not active_wps and not (story_quest and climax_loc) and not appointment_lines:
        return ""

    lines = []
    if appointment_lines:
        lines.append("PHONE MEETUP APPOINTMENTS (Python-Enforced):")
        lines.extend(appointment_lines)
        lines.append("")

    if not active_wps and not (story_quest and climax_loc):
        return "\n".join(lines)

    lines.append("ACTIVE QUEST WAYPOINTS (Python-Enforced):")
    if resolved_payoff_notices:
        lines.extend(resolved_payoff_notices)
        lines.append("")


    if story_quest and climax_loc:
        at_climax = check_location_matches_waypoint(current_location, climax_loc)
        lines.append(f"  ⚡ [STORY QUEST CLIMAX ENCOUNTER READY: {story_quest.get('title', 'Story Quest')}]")
        lines.append(f"    Target: {climax_loc}")
        lines.append(f"    Player: {current_location or '(unknown)'} {'(AT CLIMAX TARGET)' if at_climax else '(NOT at climax target)'}")
        if at_climax:
            lines.append("    => ⚡ MANDATORY CLIMAX ENCOUNTER: All sub-objectives complete! Stage the high-stakes confrontation / boss fight / showdown this turn!")
            lines.append("    => You MUST include a dedicated climax choice in `next_choices` marked with ⚡.")
        else:
            lines.append(f"    => Player must travel to: {climax_loc} for the final showdown. Offer travel or direction choices.")
        lines.append("")

    for wp in active_wps:
        quest_title = wp.get("quest_title", "")
        sub_obj_id = wp.get("sub_obj_id")
        target_loc = resolve_effective_waypoint_location(session_id, wp)
        target_npc = resolve_waypoint_target_npc(session_id, wp) or wp.get("target_npc", "")
        trigger = normalize_waypoint_trigger(wp.get("completion_trigger"), target_npc=str(target_npc or ""))
        label = wp.get("stage_label", "")
        resource_target = int(wp.get("resource_target", 0))
        resource_collected = int(wp.get("resource_collected", 0))

        can_npc_match = can_waypoint_match_via_npc_presence(target_npc, wp.get("stage_key", ""), current_location, wp)
        from .matching import get_matching_clue_sources_for_location
        from mechanics.world.locations.hierarchy import format_clean_location_prose

        clue_info = get_matching_clue_sources_for_location(
            session_id,
            wp.get("quest_id", ""),
            sub_obj_id,
            current_location,
            waypoint=wp,
            include_bonus=True,
        )
        matched_open_sources = clue_info.get("matching_open_sources") or []
        matched_bonus_sources = clue_info.get("matching_bonus_sources") or []
        if clue_info.get("is_clue_stage") or trigger == "key_clue":
            at_target = bool(matched_open_sources) or bool(matched_bonus_sources)
        else:
            at_target = (
                check_location_matches_waypoint(current_location, target_loc, session_id=session_id)
                or (bool(target_npc) and can_npc_match and is_waypoint_npc_present_in_scene(session_id, target_npc))
            )

        header = f"  [{quest_title}" + (" Main Objective]" if sub_obj_id == 0 else (f" Sub-Obj #{sub_obj_id}]" if sub_obj_id is not None else "]"))
        lines.append(header)
        lines.append(f"    Stage: \"{label}\"")
        if clue_info.get("is_clue_stage") and (clue_info.get("open_sources") or []):
            open_srcs = clue_info.get("open_sources") or []
            src_desc = "; ".join(
                f"{str(s.get('approach_hint') or 'Investigate')} ({format_clean_location_prose(str(s.get('location') or ''), include_zone=True)})"
                for s in open_srcs[:3]
            )
            lines.append(f"    Key Clue Paths ({len(open_srcs)} open): {src_desc}")
        elif target_loc:
            clean_target_prose = format_clean_location_prose(target_loc, include_zone=True) or target_loc
            npc_part = f" | Contact: {target_npc}" if target_npc else ""
            lines.append(f"    Target: {clean_target_prose}{npc_part}")
        v_phases = wp.get("valid_time_phases") or []
        if v_phases:
            lines.append(f"    Valid Time Window: {', '.join(v_phases)}")
        d_day = wp.get("deadline_day")
        if d_day is not None:
            curr_day, _, _ = db.get_session_time(session_id) if session_id else (1, 480, 0)
            days_left = max(0, int(d_day) - int(curr_day or 1))
            lines.append(f"    Deadline: Day {d_day} ({days_left} day(s) remaining)")
        lines.append(f"    Player: {current_location or '(unknown)'} {'(AT TARGET)' if at_target else '(NOT at target)'}")

        if at_target:
            if trigger in ("skill_check", "action", "talk_to_npc", "inspect_prop", "defeat_target", "resource_progress", "key_clue"):
                if resource_target > 0:
                    remaining = resource_target - resource_collected
                    lines.append(f"    => RESOURCE GATHER: {resource_collected}/{resource_target} collected. {remaining} more needed.")
                    lines.append("    => Skill check success tier determines resources found: crit=all, success=half.")
                else:
                    lines.append("    => ACTIVE LOCAL QUEST OBJECTIVE AT CURRENT LOCATION:")
                    if matched_open_sources:
                        first_hint = str(matched_open_sources[0].get("approach_hint") or label)
                        lines.append(f"       You MUST include at least one dedicated natural-sentence choice in `next_choices` (NO `[Main]`/`[Side]`/`[Story Quest]`/`[Bounty]` bracket prefixes and NO `Question X regarding ...`) allowing the player to investigate this clue source: '{first_hint}'.")
                    elif matched_bonus_sources:
                        b_hint = str(matched_bonus_sources[0].get("approach_hint") or label)
                        lines.append(f"       Optional corroborating evidence available here: '{b_hint}'. Include a natural plain-sentence choice to examine it.")
                    else:
                        lines.append(f"       You MUST include at least one dedicated natural-sentence choice in `next_choices` (NO `[Main]`/`[Side]`/`[Story Quest]`/`[Bounty]` bracket prefixes and NO `Question X regarding ...`) allowing the player to directly progress this stage ('{label}').")
                    try:
                        from content import scenario_data
                        sess_chk = db.get_session_meta(session_id) if session_id else None
                        scen_chk = str((sess_chk or {}).get("scenario") or "fantasy")
                        if scenario_data.is_anomalous_incursions_scenario(scen_chk):
                            from mechanics.world.events.anomalous import (
                                is_non_hostile_entity_containment_waypoint,
                                extract_non_hostile_entity_name,
                                get_non_hostile_entity_temperament,
                                get_temperament_scene_hint,
                            )
                            if is_non_hostile_entity_containment_waypoint(wp):
                                q_id_wp = str(wp.get("quest_id") or "")
                                q_notes_wp = str(wp.get("quest_notes") or "")
                                ent_nm = extract_non_hostile_entity_name(wp)
                                temp_val = get_non_hostile_entity_temperament(seed_key=q_id_wp, quest_notes=q_notes_wp)
                                temp_hint = get_temperament_scene_hint(ent_nm, temp_val)
                                lines.append(
                                    f"       [NON-HOSTILE ENTITY CONTAINMENT DIRECTIVE]: {ent_nm} is NON-HOSTILE when encountered. "
                                    f"Do NOT start combat automatically (`enemies_in_combat` MUST stay empty unless already fighting). "
                                    f"Telegraph its temperament in the scene: {temp_hint}"
                                )
                    except Exception:
                        pass
        else:
            lines.append(f"    => [STRICT LOCATION LOCK]: The objective target is at: '{target_loc}'. The player is currently at: '{current_location or '(unknown)'}'.")
            lines.append(f"    => STRICT RULE: DO NOT generate active quest/bounty interaction/investigation choices for this remote objective at this location.")
            lines.append(f"    => Offer ONLY travel or navigation choices toward '{target_loc}'.")
            lines.append("    => [POST-OBJECTIVE / TRAVEL TRANSITION]: If the local objective at the current room was completed, do NOT generate redundant micro-checks on the solved obstacle. Prioritize travel choices toward target locations, speaking with present NPCs, or resting.")
        lines.append("")

    return "\n".join(lines)


def get_active_local_quest_hooks(session_id: int, current_location: str) -> list[dict]:
    """Returns all active quest waypoints that match the player's current location."""
    active_wps = db.get_all_session_active_waypoints(session_id)
    matched = []
    for wp in active_wps:
        target_loc = resolve_effective_waypoint_location(session_id, wp)
        t_npc = resolve_waypoint_target_npc(session_id, wp) or wp.get("target_npc", "")
        can_npc_match = can_waypoint_match_via_npc_presence(t_npc, wp.get("stage_key", ""), current_location, wp)
        if (target_loc and check_location_matches_waypoint(current_location, target_loc)) or (
            t_npc and can_npc_match and is_waypoint_npc_present_in_scene(session_id, t_npc)
        ):
            matched.append(wp)
    return matched


# ---------------------------------------------------------------- Location UI Markers

def _is_academic_main_quest(quest_id: object, quest_type: object = "") -> bool:
    return (
        str(quest_id or "").strip().lower().startswith("acad_main_")
        or str(quest_type or "").strip().lower() == "academic main quest"
    )


def ensure_quest_waypoints_exist(session_id: int):
    """Guarantees that active quests with sub-objectives have corresponding waypoints in DB."""
    if not session_id:
        return
    if not db.is_in_readonly_uow():
        try:
            db.delete_quest_waypoints(int(session_id), quest_id_prefix="acad_main_")
        except Exception:
            pass
    sess = db.get_session(session_id)
    scen_key = sess.get("scenario", "fantasy") if sess else "fantasy"
    quests = db.get_session_quests(session_id, status="Active")
    existing_locs = db.get_session_locations(session_id) if session_id else []

    for q in quests:
        qid = q.get("quest_id")
        if _is_academic_main_quest(qid, q.get("quest_type")):
            continue
        sub_objs = q.get("sub_objectives") or []
        if not qid or not sub_objs:
            continue
        with db.get_conn() as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) as cnt FROM quest_waypoints WHERE session_id=? AND quest_id=?",
                (session_id, qid)
            ).fetchone()["cnt"]
        if cnt == 0 and (q.get("has_structured_objectives") or str(q.get("dossier_stage") or "") == "compiled"):
            db.sync_quest_projection_from_dossier(session_id, qid)
            continue
        if cnt == 0:
            for so in sub_objs:
                if not isinstance(so, dict) or so.get("completed"):
                    continue
                so_id = so.get("id", 1)
                so_text = so.get("text", "")
                arch = so.get("archetype", "default")
                
                target_loc = ""
                for loc_row in existing_locs:
                    p_name = loc_row.get("primary_name", "")
                    z_name = loc_row.get("zone_name", "")
                    if p_name and (p_name.lower() in so_text.lower() or any(w in so_text.lower() for w in p_name.lower().split() if len(w) > 4)):
                        target_loc = f"{z_name} ➔ {p_name}"
                        break
                
                if not target_loc and existing_locs:
                    idx = (int(so_id) - 1) % len(existing_locs)
                    target_loc = f"{existing_locs[idx].get('zone_name')} ➔ {existing_locs[idx].get('primary_name')}"
                
                if target_loc and "{" in target_loc:
                    from mechanics.world.locations.hierarchy import resolve_session_location_tokens
                    target_loc = resolve_session_location_tokens(session_id, target_loc, scen_key)

                wps = ensure_multi_stage_waypoints([], default_loc=target_loc, archetype=arch)
                if wps:
                    db.save_quest_waypoints(session_id, qid, wps, sub_obj_id=so_id)


def _classify_waypoint_marker(marker: str) -> tuple[str, str]:
    """Maps a waypoint marker string to (kind, quest_tag)."""
    m = str(marker or "")
    if "⚡" in m or "[Story Climax]" in m:
        return ("climax", "⚡ Story Climax")
    if "⭐" in m or "[Story]" in m or "[Bonus Lead]" in m:
        return ("story", "⭐ Story Quest")
    if "[Bounty]" in m or any(ic in m for ic in ("🎯", "🛡️", "👹", "💋", "🕵️")):
        return ("bounty", "🎯 Bounty Target")
    if "💌" in m or "[Meetup]" in m:
        return ("meetup", "💌 Meetup")
    return ("", "")


def _collect_raw_waypoint_items(
    session_id: int,
    *,
    ensure_waypoints: bool = True,
) -> list[tuple[str, str, str]]:
    """Collects (target_location, marker_tag, target_npc) tuples across all active waypoint sources."""
    if ensure_waypoints:
        ensure_quest_waypoints_exist(session_id)
    active_wps = db.get_all_session_active_waypoints(session_id)
    items: list[tuple[str, str, str]] = []

    # 0. Phone Meetup Appointments — 💌 marker on rendezvous location (pending or arrived)
    appointments = (db.get_phone_appointments(session_id, status="pending") or []) + (db.get_phone_appointments(session_id, status="arrived") or [])
    for appt in appointments:
        appt_loc = appt.get("rendezvous_location", "")
        npc_name = appt.get("npc_name", "")
        if appt_loc and npc_name:
            tag_label = f"💌 [Meetup] {npc_name} is here" if appt.get("status") == "arrived" else f"💌 [Meetup] {npc_name} is waiting here"
            items.append((appt_loc, tag_label, str(npc_name).strip()))

    # 1. Check for active Story Quest in Climax Ready state
    story_quest, climax_loc = get_story_quest_climax_location(session_id)
    if story_quest and climax_loc:
        climax_title = story_quest.get("title", "Story Quest")
        tag = f"⚡ [Story Climax] {climax_title} — Final Showdown"
        items.append((climax_loc, tag, ""))

    for wp in active_wps:
        if _is_academic_main_quest(wp.get("quest_id"), wp.get("quest_type")):
            continue
        target_loc = resolve_effective_waypoint_location(session_id, wp).strip()
        if not target_loc:
            continue
        quest_title = wp.get("quest_title", "Quest")
        is_story = bool(wp.get("is_story_quest"))
        sub_obj_id = wp.get("sub_obj_id")
        sub_label = wp.get("stage_label", "")
        target_npc = (wp.get("target_npc") or "").strip()
        npc_suffix = f" (👤 {target_npc})" if target_npc else ""

        if is_story and sub_obj_id is not None:
            icon = "\u2b50"
            tag = f"{icon} [Story] {sub_label}{npc_suffix}"
        else:
            q_type = (wp.get("quest_type") or "Bounty").lower()
            if any(k in q_type for k in ("escort", "rescue")):
                icon = "\U0001f6e1\ufe0f"
            elif any(k in q_type for k in ("hunt", "extermination")):
                icon = "\U0001f479"
            elif any(k in q_type for k in ("allure", "seduction")):
                icon = "\U0001f48b"
            elif any(k in q_type for k in ("infiltration", "heist", "espionage")):
                icon = "\U0001f575\ufe0f"
            else:
                icon = "\U0001f3af"
            stage_part = f" — {sub_label}" if sub_label else ""
            tag = f"{icon} [Bounty] {quest_title}{stage_part}{npc_suffix}"

        items.append((target_loc, tag, target_npc))
        # For key_clue waypoints, mark all alternate open clue_sources locations on the map as well
        if wp.get("completion_trigger") == "key_clue" and (sub_obj_id in (None, 0)):
            dos_m = db.get_quest_dossier(session_id, wp.get("quest_id", ""))
            for ms_m in ((dos_m or {}).get("climax_spec") or {}).get("main_stages") or []:
                if int(ms_m.get("stage_index") or 0) == int(wp.get("stage_index") or 1):
                    for src_m in (ms_m.get("clue_sources") or []):
                        if isinstance(src_m, dict) and str(src_m.get("status") or "open").lower() == "open":
                            s_loc_m = str(src_m.get("location") or "").strip()
                            if s_loc_m:
                                items.append((s_loc_m, tag, target_npc))

    # Mark unclaimed Bonus Leads (bonus=True) left behind on earlier completed/bypassed stages of active quests
    active_quests_map = {
        str(q.get("quest_id") or ""): str(q.get("title") or "Quest")
        for q in (db.get_session_quests(session_id, status="Active") or [])
        if q.get("quest_id")
    }
    for dos_b in (db.get_session_quest_dossiers(session_id, status_stage="compiled") or []):
        b_qid = str(dos_b.get("quest_id") or "")
        if b_qid not in active_quests_map:
            continue
        b_title = active_quests_map[b_qid]
        for ms_b in ((dos_b.get("climax_spec") or {}).get("main_stages") or []):
            if not isinstance(ms_b, dict):
                continue
            ms_stat_b = str(ms_b.get("status") or "").lower()
            if not (ms_b.get("completed") or ms_stat_b in ("completed", "bypassed")):
                continue
            for src_b in (ms_b.get("clue_sources") or []):
                if not isinstance(src_b, dict) or not src_b.get("bonus"):
                    continue
                if str(src_b.get("status") or "").lower() in ("closed", "open"):
                    b_loc = str(src_b.get("location") or "").strip()
                    if b_loc:
                        b_hint = str(src_b.get("approach_hint") or src_b.get("label") or b_title).strip()
                        items.append((b_loc, f"⭐ [Bonus Lead] {b_hint}", ""))

    return items


def get_location_waypoint_entries(
    session_id: int,
    *,
    raw_items: list[tuple[str, str, str]] | None = None,
    ensure_waypoints: bool = True,
) -> list[dict]:
    """Returns structured active waypoint/meetup/bonus entries with resolved node_id and 3-tier location hints."""
    if not session_id:
        return []
    if raw_items is None:
        raw_items = _collect_raw_waypoint_items(session_id, ensure_waypoints=ensure_waypoints)
    delimiters = ["\u2794", "->", ">", "|"]
    entries: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for loc_string, tag, target_npc in raw_items:
        loc_clean = str(loc_string or "").strip()
        if not loc_clean or not tag:
            continue
        dedupe_key = (loc_clean.lower(), tag)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        parts = [loc_clean]
        for d in delimiters:
            if d in loc_clean:
                parts = [p.strip() for p in loc_clean.split(d) if p.strip()]
                break
        if len(parts) >= 2:
            z_hint = parts[0]
            p_hint = parts[1]
            s_hint = parts[2] if len(parts) >= 3 else ""
        else:
            z_hint = ""
            p_hint = parts[0] if parts else ""
            s_hint = ""

        target_node_id = ""
        try:
            target_node_id = db.resolve_node_id_from_location(session_id, loc_clean, prefer_facility=False) or ""
        except Exception:
            target_node_id = ""

        kind, quest_tag = _classify_waypoint_marker(tag)
        entries.append({
            "marker": tag,
            "kind": kind,
            "quest_tag": quest_tag,
            "target_location": loc_clean,
            "target_node_id": target_node_id,
            "target_npc": target_npc,
            "zone_hint": z_hint,
            "primary_hint": p_hint,
            "sub_hint": s_hint,
        })
    return entries


def get_location_waypoint_markers_and_entries(
    session_id: int,
    *,
    existing_locs: list[dict] | None = None,
    ensure_waypoints: bool = True,
) -> tuple[dict[str, list[str]], list[dict]]:
    """Collect active waypoint items once and return `(waypoint_markers, waypoint_entries)`."""
    if not session_id:
        return ({}, [])
    raw_items = _collect_raw_waypoint_items(session_id, ensure_waypoints=ensure_waypoints)
    markers = get_location_waypoint_markers(
        session_id,
        raw_items=raw_items,
        existing_locs=existing_locs,
        ensure_waypoints=False,
    )
    entries = get_location_waypoint_entries(
        session_id,
        raw_items=raw_items,
        ensure_waypoints=False,
    )
    return (markers, entries)


def get_location_waypoint_markers(
    session_id: int,
    *,
    raw_items: list[tuple[str, str, str]] | None = None,
    existing_locs: list[dict] | None = None,
    ensure_waypoints: bool = True,
) -> dict[str, list[str]]:
    """Returns dict mapping 'Zone ➔ Primary' (and canonical 3-tier / bare keys) -> [marker labels] for LocationSelectView."""
    if raw_items is None:
        raw_items = _collect_raw_waypoint_items(session_id, ensure_waypoints=ensure_waypoints)
    markers: dict[str, list[str]] = {}
    arrow = "\u2794"
    delimiters = [arrow, "->", ">", "|"]
    if existing_locs is None:
        existing_locs = db.get_session_locations(session_id) if session_id else []

    generic_template_zones = {
        "ancient woods", "woodlands & forest", "capital city", "central farmlands & plains",
        "high mountain range", "coastal harbor town", "deep cave network", "ancient dungeon complex",
        "desert dunes & oasis", "swamp & marshes", "volcanic ashlands", "frozen snow & tundra",
        "cursed shadowlands", "underworld chasm", "main academy campus", "main academy building"
    }

    def _register_location_marker(loc_string: str, tag: str):
        """Resolve a location string to map keys and append the tag, stacking alongside existing markers."""
        parts = [loc_string]
        for d in delimiters:
            if d in loc_string:
                parts = [p.strip() for p in loc_string.split(d) if p.strip()]
                break
        keys = []
        if len(parts) >= 2:
            z_tgt, p_tgt = parts[0], parts[1]
            s_tgt = parts[2] if len(parts) >= 3 else ""
            keys.extend([f"{z_tgt} {arrow} {p_tgt}", f"{z_tgt} -> {p_tgt}", p_tgt])
            if s_tgt:
                keys.extend([f"{z_tgt} {arrow} {p_tgt} {arrow} {s_tgt}", s_tgt])
            if existing_locs:
                z_words = set(re.findall(r"\b\w{3,}\b", z_tgt.lower()))
                for r in existing_locs:
                    r_p = r.get("primary_name", "")
                    r_z = r.get("zone_name", "")
                    r_s = r.get("sub_name", "")
                    if not (r_p and r_z):
                        continue
                    matches_p = (
                        r_p.lower() == p_tgt.lower()
                        or p_tgt.lower() in r_p.lower()
                        or r_p.lower() in p_tgt.lower()
                    )
                    matches_s = bool(r_s) and (
                        r_s.lower() == p_tgt.lower()
                        or p_tgt.lower() in r_s.lower()
                        or (bool(s_tgt) and (r_s.lower() == s_tgt.lower() or s_tgt.lower() in r_s.lower()))
                    )
                    if matches_p or matches_s:
                        r_z_words = set(re.findall(r"\b\w{3,}\b", r_z.lower()))
                        if z_tgt.lower() in generic_template_zones or not z_tgt or (z_words & r_z_words) or z_words.issubset(r_z_words):
                            keys.extend([f"{r_z} {arrow} {r_p}", f"{r_z} -> {r_p}", r_p])
                            if matches_s and r_s:
                                keys.extend([f"{r_z} {arrow} {r_p} {arrow} {r_s}", f"{r_z} {arrow} {r_s}", r_s])
        elif len(parts) == 1:
            p_tgt = parts[0]
            keys.append(p_tgt)
            if existing_locs:
                for r in existing_locs:
                    r_p = r.get("primary_name", "")
                    r_z = r.get("zone_name", "")
                    r_s = r.get("sub_name", "")
                    if r_z and (r_p.lower() == p_tgt.lower() or (r_s and r_s.lower() == p_tgt.lower())):
                        keys.extend([f"{r_z} {arrow} {r_p}", f"{r_z} -> {r_p}", r_p])
                        if r_s and r_s.lower() == p_tgt.lower():
                            keys.extend([f"{r_z} {arrow} {r_p} {arrow} {r_s}", r_s])
        for k in keys:
            if k not in markers:
                markers[k] = []
            if tag not in markers[k]:
                markers[k].append(tag)

    for loc_string, tag, _target_npc in raw_items:
        _register_location_marker(loc_string, tag)

    return markers
