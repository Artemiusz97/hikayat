from __future__ import annotations
from .constants import *
import db
from content import scenario_data
from mechanics.world.locations import *
from mechanics.characters.persona import *
from mechanics.intimacy import *
import game_engine

def _read_session_meta_value(session: dict | None, key: str, default=None):
    """Read a session flag from top-level dict, `extra`, or parsed `extra_json`."""
    if not isinstance(session, dict):
        return default
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = session.get("extra")
    if isinstance(extra, dict) and key in extra and extra.get(key) is not None:
        return extra.get(key)
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            import json as _json_sd
            parsed = _json_sd.loads(raw_extra)
            if isinstance(parsed, dict) and key in parsed and parsed.get(key) is not None:
                return parsed.get(key)
        except (TypeError, ValueError):
            return default
    return default


def _build_quest_and_bounty_directives(session: dict, ctx, include_fow: bool = True) -> tuple[str, str]:
    """Extracted Phase 2A Builder for Story Quests and Bounties."""
    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest
    from game_engine.quests.quest_lifecycle import sanitize_dossier_prose
    from game_engine.quests.story_director import (
        build_chapter_story_thread,
        build_dramatic_tension_dial,
        compute_tension_register,
        resolve_story_director_scene_gate,
    )

    actions_for_gate = getattr(ctx, "actions", None) if ctx is not None else None
    if resolve_story_director_scene_gate(session, actions_for_gate) == "suppressed":
        if isinstance(session, dict):
            session["_pre_turn_tension_register"] = ""
        return "", ""

    cur_chapter = db.get_session_chapter(session["id"])
    campaign_phase = str(_read_session_meta_value(session, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    goals_veiled_flag = bool(_read_session_meta_value(session, "campaign_end_goals_veiled", False))

    campaign_goals = db.get_session_campaign_goals(session["id"])

    prev_story_quest = ctx.story_quest if hasattr(ctx, "story_quest") else None
    created_or_updated = game_engine.ensure_story_quest_exists(session)
    if prev_story_quest is None and created_or_updated and hasattr(ctx, "invalidate"):
        ctx.invalidate("story_quest")
    story_quest = ctx.story_quest
    active_dossier = None
    if isinstance(story_quest, dict):
        if isinstance(story_quest.get("dossier"), dict):
            active_dossier = story_quest["dossier"]
        elif story_quest.get("quest_id") and session.get("id"):
            active_dossier = db.get_quest_dossier(session["id"], str(story_quest["quest_id"]))

    goals_veiled = bool(
        goals_veiled_flag
        or campaign_phase == "prologue"
        or is_prologue_quest(story_quest)
        or is_prologue_quest(active_dossier)
    )
    if goals_veiled:
        goals_context = "• Long-term campaign goals remain veiled until the opening arc concludes."
    else:
        goals_lines = []
        for g in campaign_goals:
            pct = g.get("progress_pct", 0)
            bar = "█" * (pct // 10) + "░" * (10 - (pct // 10))
            goals_lines.append(f"- [{g['id']}] **{g['title']}** `[{bar}] {pct}%`\n  *{g.get('description', '')}*")
        goals_context = "\n".join(goals_lines) if goals_lines else "• No campaign end goals established yet."

    aftermath_block = ""
    if campaign_phase == "chapter_aftermath":
        bridge = _read_session_meta_value(session, "chapter_bridge", None)
        fallout_raw = ""
        if isinstance(bridge, dict):
            fallout_raw = str(bridge.get("fallout_summary") or bridge.get("summary") or "").strip()
        fallout_clean = sanitize_dossier_prose(fallout_raw) if fallout_raw else "Recent events are still settling around the party."
        aftermath_block = (
            "[CHAPTER AFTERMATH INTERLUDE]\n"
            f"Fallout Settling: {fallout_clean}\n"
            "Give the scene room to breathe before introducing the next arc's opening thread."
        )

    wp_map: dict[tuple[str, int | None], dict] = {}
    if ctx and getattr(ctx, "active_waypoints", None):
        for w in ctx.active_waypoints:
            if isinstance(w, dict) and w.get("quest_id"):
                s_id = w.get("sub_obj_id") if w.get("sub_obj_id") is not None else w.get("sub_objective_id")
                try:
                    s_id_int = int(s_id) if s_id is not None else None
                except (TypeError, ValueError):
                    s_id_int = None
                wp_map[(str(w["quest_id"]), s_id_int)] = w

    if story_quest:

        clues_str = story_quest.get("current_clues") or ""

        parsed_clues = game_engine.parse_clue_list(clues_str)

        clue_count = len(parsed_clues)



        sub_objs = story_quest.get("sub_objectives", []) or []
        sub_obj_lines = []
        for so in sub_objs:
            if not isinstance(so, dict):
                continue
            is_opt = bool(so.get("is_optional"))
            if is_opt and not bool(so.get("is_discovered", True)):
                continue
            so_id = so.get("id")
            so_stat = str(so.get("status") or ("completed" if so.get("completed") else "active")).lower()
            box = "[x]" if so.get("completed") else ("[FAILED]" if so_stat == "failed" else ("[BYPASSED]" if so_stat == "bypassed" else ("[LOCKED]" if so_stat == "locked_out" else "[ ]")))
            wp_ctx = ""
            if not so.get("completed") and so_stat == "active" and so_id is not None and session.get("id"):
                sq_qid = str(story_quest.get("quest_id") or "")
                so_id_int = int(so_id)
                active_wp = (
                    so.get("active_waypoint")
                    or wp_map.get((sq_qid, so_id_int))
                    or (db.get_active_waypoint(session["id"], sq_qid, so_id_int) if not ctx else None)
                )
                if active_wp:
                    wps = so.get("waypoints") or db.get_quest_waypoints(session["id"], story_quest.get("quest_id", ""), so_id) or []
                    tot_st = len(wps) if wps else (1 if is_opt else 2)
                    st_idx = active_wp.get("stage_index", 1)
                    st_lbl = active_wp.get("stage_label", "")
                    st_loc = active_wp.get("target_location", "")
                    loc_part = f" @ {st_loc}" if st_loc else ""
                    wp_ctx = f" -> [ACTIVE STAGE {st_idx}/{tot_st}: {st_lbl}{loc_part}]"
            if is_opt:
                badge_lbl = so.get("badge") or f"Optional — {str(so.get('role') or 'aid').title()}"
                hint_part = f" ({so['stakes_hint']})" if so.get("stakes_hint") else ""
                sub_obj_lines.append(f"  {box} [{badge_lbl}] {so.get('text', '')}{hint_part}{wp_ctx}")
            elif so_id == 0 or so.get("is_main"):
                sub_obj_lines.append(f"  {box} ★ Main Objective: {so.get('text', '')}{wp_ctx}")
            else:
                arch_str = f" [{so['archetype']}]" if so.get("archetype") else ""
                sub_obj_lines.append(f"  {box} Sub-Quest #{so.get('id', '?')}{arch_str}: {so.get('text', '')}{wp_ctx}")
        sub_objs_context = "\n".join(sub_obj_lines) if sub_obj_lines else "  (No sub-quests listed)"



        concise_clues = "\n".join(f"• {c}" for c in parsed_clues[:6]) if parsed_clues else "• No clues discovered yet."



        all_sub_objs_done = bool(sub_objs and db.is_quest_main_objectives_complete(sub_objs))



        climax_note = ""

        goals_all_complete = (not goals_veiled) and bool(campaign_goals) and all(g.get("progress_pct", 0) >= 100 for g in campaign_goals)

        if goals_all_complete and all_sub_objs_done:

            climax_note = (

                "\n🏆 [GRAND CAMPAIGN FINALE ENCOUNTER]:\n"

                "All Campaign End Goals are achieved and all sub-quests are complete! You MUST stage the ultimate Grand Finale Encounter this turn!\n"

                "- Resolve every active Campaign End Goal with an epic final showdown or climax.\n"

                "- Require a decisive action or check to achieve total campaign victory!"

            )

        elif all_sub_objs_done:

            climax_note = (

                "\n⚡ [STORY QUEST CLIMAX ENCOUNTER READY]:\n"

                "All sub-quests are completed! You MUST generate a mandatory High-Stakes Climax Encounter this turn:\n"

                "- High School / Modern: Confronting the Big Bully, a tense public debate, or a major social exposure check.\n"

                "- Fantasy / Sci-Fi / Cyberpunk: A boss fight, high-DC magic sealing ritual, or intense escape.\n"

                "- Do NOT mark the story quest as Completed unless the player SUCCESSFULLY OVERCOMES this Climax Encounter!"

            )



        story_quest_context = (

            f"### 🏆 LONG-TERM CAMPAIGN END GOALS\n"

            f"{goals_context}\n\n"

            f"### 📜 ACTIVE STORY QUEST\n"

            f"- **Quest ID:** {story_quest['quest_id']}\n"

            f"- **Title:** {story_quest['title']}\n"

            f"- **Type / Archetype:** {story_quest.get('quest_type', 'Story Quest')}\n"

            f"- **Main Objective:** {story_quest['objective']}\n"

            f"- **Sub-Quests (Players can tackle in any order):**\n{sub_objs_context}\n"

            f"- **Canon Discoveries ({clue_count} established — weave into deductions & NPC reactions):**\n"

            f"{concise_clues}"

            f"{climax_note}"

        )

    else:

        story_quest_context = "No active Story Quest."

    pre_turn_quest_res = session.get("_pre_turn_quest_res") if isinstance(session, dict) else None
    sd_gate = resolve_story_director_scene_gate(
        session,
        actions_for_gate,
        active_quest=story_quest,
        active_dossier=active_dossier,
    )
    if sd_gate == "suppressed":
        aftermath_block = ""
    story_thread_block = build_chapter_story_thread(
        session,
        active_dossier,
        pre_turn_quest_res=pre_turn_quest_res,
        gate=sd_gate,
    )
    tension_dial_block = build_dramatic_tension_dial(
        session,
        active_dossier=active_dossier,
        pre_turn_quest_res=pre_turn_quest_res,
        gate=sd_gate,
        actions=actions_for_gate,
    )
    if isinstance(session, dict):
        if sd_gate == "suppressed":
            session["_pre_turn_tension_register"] = ""
        else:
            session["_pre_turn_tension_register"] = compute_tension_register(
                session,
                active_dossier=active_dossier,
                pre_turn_quest_res=pre_turn_quest_res,
            )
    extra_director_parts = [p for p in (aftermath_block, story_thread_block, tension_dial_block) if p]
    if extra_director_parts:
        story_quest_context = "\n\n".join([story_quest_context, *extra_director_parts]).strip()



    active_bounties = [q for q in (ctx.active_quests + ctx.active_bounties) if not q.get("is_story_quest") and q.get("quest_type") not in ("Story Quest", "Main Quest")]

    if active_bounties:

        bounty_lines = []

        for b in active_bounties[:3]:

            qid = str(b.get("quest_id") or "")

            active_wp = (
                wp_map.get((qid, None))
                or wp_map.get((qid, 0))
                or (
                    (db.get_active_waypoint(session["id"], qid, sub_obj_id=None) or db.get_active_waypoint(session["id"], qid, sub_obj_id=0))
                    if qid and not ctx
                    else None
                )
            )

            wp_info = ""

            if active_wp:

                s_idx = active_wp.get("stage_index", 1)

                s_lbl = active_wp.get("stage_label", "")

                s_loc = active_wp.get("target_location", "")

                s_npc = active_wp.get("target_npc", "")

                parts = [f"Stage {s_idx}: {s_lbl}"]

                if s_loc: parts.append(f"Location: {s_loc}")

                if s_npc: parts.append(f"Target NPC: {s_npc}")

                wp_info = f" [Current Task: {' | '.join(parts)}]"

            bounty_lines.append(f"- [quest_id: {qid}] [{b['quest_type']}] {b['title']}: {b['objective']}{wp_info}")

        side_bounties_context = "\n".join(bounty_lines)

    else:

        side_bounties_context = "No active side bounties."

    if include_fow and session and session.get("id"):
        try:
            from game_engine.quests.quest_agency import build_fog_of_war_quest_prompt_block
            fow_block = build_fog_of_war_quest_prompt_block(
                int(session["id"]),
                session=session,
                in_intimate_scene=False,
            )
            if fow_block:
                story_quest_context = f"{story_quest_context}\n\n{fow_block}".strip()
        except Exception:
            pass

    return story_quest_context, side_bounties_context

def _is_social_or_non_combat_action(a: dict, session: dict | None = None) -> bool:
    """Evaluate whether an action is conversational, social, intimate, or set in a non-combat scenario."""
    if session:
        scen = session.get("scenario") or session.get("scenario_key")
        if scenario_data.is_non_combat_scenario(scen):
            return True

    cat = str(a.get("action_category") or "").lower()
    if cat in ("dialogue", "disclosure_inquiry", "affection", "social_invite", "romantic_confession", "party_recruit", "social", "conversation", "chat", "flirt"):
        return True

    from mechanics.intimacy.intimate_excitement import is_intimate_action_label, matches_boundary
    from mechanics.characters.physical_state import is_erotic_intimate_contact
    lbl = str(a.get("label") or "").lower()
    if is_intimate_action_label(lbl):
        return True
    if isinstance(session, dict):
        phys = session.get("physical_state") or {}
        if is_erotic_intimate_contact(str(phys.get("intimate_contact", ""))):
            return True

    from mechanics.world.venues.mobility import get_session_dialogue_partners
    dp = get_session_dialogue_partners(session) if isinstance(session, dict) else []
    if dp and matches_boundary(lbl, ("talk", "speak", "ask", "tell", "say", "flirt", "tease", "confess", "whisper", "joke", "challenge", "inquire", "chat", "greet")):
        return True

    stat = str(a.get("stat") or "").upper()
    if stat == "CHA" and not any(kw in lbl for kw in ("rally", "battle", "war", "intimidate monster", "roar", "provoke")):
        return True

    # Investigative / observation checks outside combat
    if stat in ("PER", "INT", "LUK") and not any(kw in lbl for kw in ("trap", "hazard", "ambush", "defuse", "disarm", "dodge", "evade", "parry", "attack")):
        active_enemies = (game_engine.get_active_enemies(session) if isinstance(session, dict) else [])
        if not active_enemies:
            return True

    return False

def _build_player_actions_text(actions: list, session: dict | None = None) -> str:
    """Extracted Phase 2A Builder for Player Actions."""
    action_lines = []
    for a in actions:

        mp_val = a.get("mp_spent") if isinstance(a, dict) else 0
        mp_note = f" (spent {mp_val} MP)" if mp_val else ""

        stat = a.get("stat") if isinstance(a, dict) else None
        check_obj = a.get("check") if isinstance(a, dict) else None
        if isinstance(check_obj, dict):
            raw_tier = check_obj.get("tier") or check_obj.get("result_tier")
            if raw_tier is None and check_obj.get("succeeded") is not None:
                raw_tier = "success" if check_obj.get("succeeded") else "fail"
            chance = check_obj.get("chance", 100)
        elif check_obj is not None:
            raw_tier = getattr(check_obj, "tier", None) or getattr(check_obj, "result_tier", None)
            if raw_tier is None and getattr(check_obj, "succeeded", None) is not None:
                raw_tier = "success" if getattr(check_obj, "succeeded") else "fail"
            chance = getattr(check_obj, "chance", 100)
        else:
            raw_tier = "success"
            chance = 100

        norm_tier = str(raw_tier or "success").strip().lower().replace("-", "_").replace(" ", "_")
        if norm_tier in ("partial_success", "pyrrhic_success", "mixed_success"):
            tier = "partial_success"
        elif norm_tier in ("crit_fail", "critical_failure", "critical_fail"):
            tier = "crit_fail"
        elif norm_tier in ("fail", "failure"):
            tier = "fail"
        elif norm_tier in ("crit_success", "critical_success"):
            tier = "crit_success"
        else:
            tier = norm_tier

        c_name_act = (a.get("char") or {}).get("name") if isinstance(a.get("char"), dict) and (a.get("char") or {}).get("name") else "the protagonist"

        if stat in ("NONE", "FREE") or check_obj is None or (chance == 100 and tier == "success"):
            tier_directive = "Free Action / Standard Choice (Clean execution, no roll check needed)"

        elif tier == "partial_success":
            if _is_social_or_non_combat_action(a, session):
                tier_directive = (
                    "Pyrrhic Success (FAIL FORWARD: The character achieves the immediate goal, but at a real social, time, or composure cost — never block progress). "
                    "Follow any [OUTCOME & FRICTION] directive qualitatively in `@@OUTCOME` without inflicting physical injury or writing numeric digits or stat tags."
                )
            else:
                tier_directive = (
                    "Pyrrhic Success (FAIL FORWARD: The character achieves the immediate goal at a tangible cost such as a minor scrape, mana strain, suspicion rise, or time delay — never block progress). "
                    "Follow any [OUTCOME & FRICTION] directive qualitatively in `@@OUTCOME` (server deducts any unified hazard or strain cost automatically; never write numeric digits or stat tags)."
                )

        elif tier == "crit_fail":

            if _is_social_or_non_combat_action(a, session):
                tier_directive = (
                    f"Critical Failure (FAIL FORWARD: Severe social blunder, major embarrassment, dramatic confrontation, or critical clue blunder; flips scene stakes). "
                    f"[NON-COMBAT / SOCIAL RULE]: Do NOT inflict physical HP damage (hp_change MUST be 0)! "
                    f"Express failure through sharp conversational awkwardness, NPC suspicion or walking away, clue complications, or social friction in `@@OUTCOME` (affinity/reputation changes are resolved server-side; never output JSON fields)."
                )
            else:
                tier_directive = (
                    "Critical Failure (FAIL FORWARD: Catastrophic disaster, major trap trigger, or sudden ambush that flips scene stakes). "
                    f"[HAZARD CONSEQUENCE]: If a physical hazard or mishap strikes {c_name_act}, the server deducts the severe trauma automatically; "
                    "depict the physical impact qualitatively in `@@OUTCOME` without writing numeric digits or stat tags."
                )

        elif tier == "fail":

            if _is_social_or_non_combat_action(a, session):
                tier_directive = (
                    f"Failure (FAIL FORWARD: Suffer a complication, escalation, or success-at-a-cost; keep momentum moving!). "
                    f"[NON-COMBAT / SOCIAL RULE]: Do NOT inflict physical HP damage (hp_change MUST be 0)! "
                    f"Express failure through conversational awkwardness, defensive NPC reactions, clue ambiguity, or social friction in `@@OUTCOME` (affinity deltas are resolved server-side; never output JSON fields)."
                )
            else:
                tier_directive = (
                    "Failure (FAIL FORWARD: Suffer a complication, escalation, or success-at-a-cost; keep momentum moving!). "
                    f"[HAZARD CONSEQUENCE]: If a physical hazard or mishap strikes {c_name_act}, the server deducts the sharp injury automatically; "
                    "depict the physical impact qualitatively in `@@OUTCOME` without writing numeric digits or stat tags."
                )

        elif tier == "crit_success":

            tier_directive = "Critical Success (Flawless outcome + bonus insight, loot, or tactical advantage)"

        else:

            tier_directive = "Success (Standard clean outcome)"



        action_lbl = str(a.get("label", ""))

        action_lower = action_lbl.lower()

        if any(kw in action_lower for kw in ("loot", "search the fallen", "scavenge the fallen", "search the bodies", "search and loot", "inspect the fallen", "scavenge the remains", "gather spoils")):

            per_val = int(a["char"].get("per_", a["char"].get("per", 5)))

            luk_val = int(a["char"].get("luk", a["char"].get("luk", 5)))

            tier_directive += (

                f"\n  * BATTLEFIELD LOOTING & SPOILS SCALING (Perception: {per_val}, Luck: {luk_val}):\n"

                f"    - Free Action: The character successfully searches and loots the fallen enemies.\n"

                f"    - Perception ({per_val}): Directly controls the quantity and thoroughness of discoveries (e.g. concealed daggers, hidden coin pouches, keys, letters, enemy equipment).\n"

                f"    - Luck ({luk_val}): Directly controls item quality and rare bonus finds (e.g. pristine condition gear, rare materials, bonus coin pouches, magical/tech accessories).\n"

                f"    - Depict the scavenged discoveries clearly in the active narrative style in `@@OUTCOME` (loot items and currency are granted server-side; never output JSON fields or internal tags)."

            )



        has_chance = (isinstance(check_obj, dict) and check_obj.get("chance") is not None) or (check_obj is not None and hasattr(check_obj, "chance"))
        chance_note = f" (success chance was {chance}%)" if has_chance else ""
        c_name = a["char"]["name"] if isinstance(a.get("char"), dict) and a["char"].get("name") else "You"
        scen_for_act = str((session.get("scenario") if isinstance(session, dict) else None) or "fantasy")
        is_recruit_act = (
            str(a.get("intent") or "").lower() == "party_recruit"
            or any(
                kw in action_lower
                for kw in (
                    "join your party", "join our party", "join the party", "permanent companion",
                    "join your field team", "join your field party", "onto your field squad", "onto your field team",
                    "travel with your retinue", "join your retinue", "travel with your group", "join your group",
                    "run with your team", "join your team", "join your crew", "join your expedition crew",
                    "partner up and join", "team up and join", "team up and travel",
                )
            )
        )
        if is_recruit_act:
            try:
                from mechanics.social.relationships.relationships_engine import (
                    get_scenario_recruitment_phrasing,
                    normalize_recruitment_choice_label,
                )
                t_npc_act = str(a.get("target_npc") or "").strip()
                action_lbl = normalize_recruitment_choice_label(action_lbl, scenario=scen_for_act, target_npc=t_npc_act)
                rec_info = get_scenario_recruitment_phrasing(scen_for_act, npc_name=t_npc_act or "the NPC", player_name=c_name)
                tier_directive += (
                    f"\n  * NATURAL TEAM-UP / RECRUITMENT NARRATION DIRECTIVE: {rec_info['narration_guidance']}"
                )
            except Exception:
                pass
        from mechanics.system.input_sanitizer import fence_player_action, sanitize_character_name
        safe_c_name = sanitize_character_name(c_name, max_len=60, fallback="Hero")
        fenced_lbl = fence_player_action(action_lbl, max_len=400)
        action_lines.append(
            f"- {safe_c_name} chose to: {fenced_lbl}{mp_note} -> "
            f"Outcome (already determined, do not contradict): {tier_directive}{chance_note}"
        )
    stealth_directives = []
    if isinstance(session, dict) and session.get("stealth_state"):
        from mechanics.stealth.core import format_stealth_truth_directive
        s_dir = format_stealth_truth_directive(session)
        if s_dir:
            stealth_directives.append(s_dir.strip())
    elif any(isinstance(a, dict) and (a.get("is_stealth") or a.get("stance") == "stealth") for a in (actions or [])):
        from mechanics.stealth.core import format_stealth_truth_directive
        s_dir = format_stealth_truth_directive(session or {})
        if s_dir:
            stealth_directives.append(s_dir.strip())

    if stealth_directives:
        action_lines.append("\n" + "\n\n".join(stealth_directives))

    return "\n".join(action_lines)

def _build_history_context_sync(
    session: dict,
    ctx,
    budget=None,
    actions: list | None = None,
    effective_location: str = "",
    pre_turn_stage_npcs: list | None = None,
) -> str:
    """Extracted Phase 2A Builder for Memory and History (deterministic 2-signal recall, 0 HTTP embeddings)."""

    q_loc = str(effective_location or session.get("current_location") or "")
    raw_npcs = pre_turn_stage_npcs if pre_turn_stage_npcs is not None else (session.get("current_npcs") or [])
    present_npcs = [
        n.get("name", "") if isinstance(n, dict) else str(n)
        for n in raw_npcs
        if n
    ]
    q_npcs = " ".join(present_npcs)
    q_quest = ctx.story_quest.get("objective", "") if (ctx and getattr(ctx, "story_quest", None)) else ""
    q_actions = " ".join(
        str(a.get("label") or "")
        for a in (actions or [])
        if isinstance(a, dict) and a.get("label")
    )
    query_context = " ".join(part for part in (q_loc, q_npcs, q_quest, q_actions) if part).strip()

    active_quest_ids: list[str] = []
    seen_qids: set[str] = set()
    if ctx and getattr(ctx, "story_quest", None) and ctx.story_quest.get("quest_id"):
        sq_id = str(ctx.story_quest["quest_id"])
        active_quest_ids.append(sq_id)
        seen_qids.add(sq_id)
    for q_obj in (getattr(ctx, "active_quests", None) or []) + (getattr(ctx, "active_bounties", None) or []):
        if isinstance(q_obj, dict) and q_obj.get("quest_id"):
            qid_str = str(q_obj["quest_id"])
            if qid_str not in seen_qids:
                active_quest_ids.append(qid_str)
                seen_qids.add(qid_str)

    return game_engine._history_text(
        session["history"],
        session_id=session.get("id"),
        query_context=query_context,
        budget=budget,
        present_npcs=present_npcs,
        current_location=q_loc,
        active_quest_ids=active_quest_ids,
        epistemic_matrix=getattr(ctx, "epistemic_matrix", None) if ctx else None,
        session=session,
    )


async def _build_history_context(
    session: dict,
    ctx,
    budget=None,
    actions: list | None = None,
    effective_location: str = "",
    pre_turn_stage_npcs: list | None = None,
) -> str:
    """Async compatibility wrapper around `_build_history_context_sync`."""
    return _build_history_context_sync(
        session,
        ctx,
        budget=budget,
        actions=actions,
        effective_location=effective_location,
        pre_turn_stage_npcs=pre_turn_stage_npcs,
    )

