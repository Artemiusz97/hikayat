"""Contextual Story Quest compilation, LLM story-quest generation, clue note guards, and campaign goal sync.

Belongs here: deterministic chapter storylet quest creation, async LLM story-quest polish, clue deduplication helpers, and campaign goal progress sync.
Does not belong here: turn-time quest updates (`updates.py`) or waypoint arrival execution (`pre_turn.py`).
"""
from __future__ import annotations

from contextlib import nullcontext
import logging
import re

import db
import game_engine
from content import scenario_data
from mechanics.world.locations import is_school_scenario, process_llm_location_update
from ...core import MAX_CAMPAIGN_CHAPTERS, NEXT_STORY_QUEST_SCHEMA


def create_contextual_story_quest_data(
    session_id: int,
    session: dict,
    chapter_num: int = 1,
    starting_hook_context: dict = None,
    previous_completed_title: str = None
) -> dict:
    """Deterministic, scenario-tailored Story Quest compiler (`<20ms` offline-safe).
    Delegates Story Quest creation to the Triple-Peak Storylet Deck (`Ch. 3, 6, 8, 9, 10` peaks)
    and outputs `1 Main Objective` (`id=0`, `2` stages on Buildup / `3` stages on Peak) +
    `1–3` Typed `1`-Beat Optionals (`id=1..3`: `aid`, `bypass`, `alternative`, `threatened`)
    with `deadline_day = None` across all 21 scenarios and 5 locales (`en, pl, ms, zh, de`)."""
    sess_dict = session if isinstance(session, dict) else {}
    scen_key = str(sess_dict.get("scenario") or "fantasy")
    raw_lang = str(sess_dict.get("narration_language") or sess_dict.get("language") or "en")
    ch_clamped = max(1, min(11, int(chapter_num or 1)))

    loc = (sess_dict.get("current_location") or "").strip()
    if not loc and starting_hook_context:
        loc = (starting_hook_context.get("suggested_location") or "").strip()
    if not loc and sess_dict.get("current_node_id"):
        try:
            node = db.get_world_node(session_id, sess_dict["current_node_id"])
            if node:
                ancestors = db.get_node_ancestors(session_id, sess_dict["current_node_id"])
                chain = [a["name"] for a in reversed(ancestors)] + [node["name"]]
                loc = " ➔ ".join(chain)
        except Exception:
            pass

    from mechanics.world.locations import (
        get_discovered_primary_locations,
        sanitize_location_target,
        resolve_session_location_tokens,
        format_clean_location_prose,
        clean_narrative_location_arrows,
    )
    from mechanics.narrative.quests.quest_engines import (
        normalize_quest_locale,
        render_optional_objective_template,
    )
    from mechanics.narrative.quests.campaign_spine import (
        PEAK_CHAPTERS,
        _build_universal_chapters_blueprint,
        _default_ending_axes,
        _roll_hidden_campaign_bible,
        compile_or_get_campaign_spine,
        select_chapter_storylet,
    )
    from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype

    eff_lang = normalize_quest_locale(raw_lang)

    if loc and "{" in loc:
        loc = resolve_session_location_tokens(session_id, loc, scen_key)

    zones_dict = get_discovered_primary_locations(session_id, scen_key)
    avail_locs_list = []
    for z, prims in zones_dict.items():
        z_res = resolve_session_location_tokens(session_id, z, scen_key)
        for p in prims[:2]:
            p_res = resolve_session_location_tokens(session_id, p, scen_key)
            avail_locs_list.append(f"{z_res} ➔ {p_res}")

    from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
    danger_locs = [l for l in avail_locs_list if not is_safe_sanctuary_location(l)]
    field_locs = danger_locs if danger_locs else avail_locs_list

    anchor_loc = loc
    if (not anchor_loc or is_safe_sanctuary_location(anchor_loc)) and starting_hook_context:
        cand_anchor = str(starting_hook_context.get("suggested_location") or "").strip()
        if cand_anchor and "{" in cand_anchor:
            cand_anchor = resolve_session_location_tokens(session_id, cand_anchor, scen_key)
        if cand_anchor and not is_safe_sanctuary_location(cand_anchor):
            anchor_loc = cand_anchor
            loc = cand_anchor

    if anchor_loc and not is_safe_sanctuary_location(anchor_loc):
        anchor_parts = [p.strip() for p in anchor_loc.replace("->", "➔").split("➔") if p.strip()]
        anchor_zone = anchor_parts[0].lower() if anchor_parts else ""
        anchor_primary = anchor_parts[1].lower() if len(anchor_parts) >= 2 else ""
        anchor_tier2 = f"{anchor_parts[0]} ➔ {anchor_parts[1]}" if len(anchor_parts) >= 2 else anchor_loc
        keep_3tier = len(anchor_parts) >= 3 and is_safe_sanctuary_location(anchor_tier2)
        anchor_venue = anchor_loc if keep_3tier else anchor_tier2

        def _loc_rank(entry: str) -> int:
            e_parts = [p.strip().lower() for p in str(entry or "").replace("->", "➔").split("➔") if p.strip()]
            if anchor_primary and anchor_primary in e_parts:
                return 0
            if anchor_zone and e_parts and e_parts[0] == anchor_zone:
                return 1
            return 2

        field_locs = sorted(field_locs, key=_loc_rank)
        if (starting_hook_context or keep_3tier) and anchor_venue not in field_locs:
            field_locs = [anchor_venue] + [fl for fl in field_locs if fl != anchor_venue]
    elif starting_hook_context and field_locs:
        hook_hint_blob = " ".join(
            str(starting_hook_context.get(k) or "")
            for k in ("story_quest_title", "story_quest_objective", "hook_text", "opening_narrative", "scene_title")
        ).lower()
        hook_tokens = {
            w for w in "".join(ch if ch.isalnum() else " " for ch in hook_hint_blob).split()
            if len(w) >= 4
        }
        raw_start_loc = str(sess_dict.get("current_location") or starting_hook_context.get("suggested_location") or "").strip()
        start_zone = raw_start_loc.replace("->", "➔").split("➔")[0].strip().lower() if raw_start_loc else ""

        def _hook_rank(entry: str) -> tuple[int, int]:
            e_low = str(entry or "").lower()
            e_zone = e_low.replace("->", "➔").split("➔")[0].strip()
            e_tokens = {w for w in "".join(ch if ch.isalnum() else " " for ch in e_low).split() if len(w) >= 4}
            overlap = len(hook_tokens & e_tokens)
            same_zone = 1 if (start_zone and e_zone == start_zone) else 0
            return (-overlap, -same_zone)

        field_locs = sorted(field_locs, key=_hook_rank)

    if not loc or is_safe_sanctuary_location(loc):
        if field_locs:
            loc = field_locs[0]
        else:
            try:
                from mechanics.world.locations.seeding import get_default_tiered_location
                dz, dp, _ = get_default_tiered_location(scen_key, session_id=session_id)
                loc = f"{dz} ➔ {dp}"
            except Exception:
                loc = "Ashford Academy" if is_school_scenario(scen_key) else "Central District"

    loc1 = field_locs[0] if len(field_locs) > 0 else loc
    loc2 = field_locs[1] if len(field_locs) > 1 else loc1
    loc3 = field_locs[2] if len(field_locs) > 2 else (field_locs[0] if field_locs else loc)
    loc1_short = format_clean_location_prose(loc1, include_zone=False) or "the sector"
    loc2_short = format_clean_location_prose(loc2, include_zone=False) or loc1_short
    loc3_prose = format_clean_location_prose(loc3, include_zone=True, preposition="in") or loc1_short

    persisted_sess = None
    if session_id:
        try:
            persisted_sess = db.get_session(session_id)
        except Exception:
            persisted_sess = None

    if persisted_sess:
        spine = compile_or_get_campaign_spine(session_id=session_id, scen_key=scen_key, lang=eff_lang)
        storylet = select_chapter_storylet(session_id, ch_clamped, spine=spine, venue_name=loc1, lang=eff_lang)
    else:
        mm_default_name = "President Kaelen" if is_school_scenario(scen_key) else "Lord Vaelen"
        lts_mem = [
            {"slot": 1, "name": "Envoy Sera", "status": "active"},
            {"slot": 2, "name": "Warden Thorne", "status": "active"},
        ]
        hb = _roll_hidden_campaign_bible(int(session_id or 1), scen_key, mm_default_name, lts_mem)
        mm_cfg = hb.get("crisis") or {}
        mm_prof = {
            "name": mm_default_name,
            "title": (mm_cfg.get("title") or {}).get(eff_lang) or "The Hidden Architect",
            "goal": (mm_cfg.get("goal") or {}).get(eff_lang) or "reshape the realm",
            "omen": (mm_cfg.get("omen") or {}).get(eff_lang) or "ominous signs",
        }
        ch_bps = _build_universal_chapters_blueprint(
            int(session_id or 1),
            scen_key,
            mm_prof,
            lts_mem,
            hb,
            bool(scenario_data.is_non_combat_scenario(scen_key)),
            lang=eff_lang,
        )
        mem_spine = {
            "session_id": int(session_id or 1),
            "scenario": scen_key,
            "mastermind_profile": mm_prof,
            "lieutenants_roster": lts_mem,
            "chapters_blueprint": ch_bps,
            "hidden_bible": hb,
            "ending_axes": _default_ending_axes(),
            "climax_status": "pending",
            "epilogue_status": "pending",
        }
        storylet = select_chapter_storylet(0, ch_clamped, spine=mem_spine, venue_name=loc1, lang=eff_lang)
        spine = mem_spine

    title = str(storylet.get("title") or f"Chapter #{ch_clamped}")
    archetype = str(storylet.get("engine") or "MYSTERY_CASE")
    objective = str(storylet.get("objective") or "Advance the chapter objective.")
    is_peak = bool(ch_clamped in PEAK_CHAPTERS)
    main_stage_count = 4 if is_peak else 3
    feat_lt = str(storylet.get("featured_lieutenant") or "the Vanguard Envoy")
    mm_name = str((spine.get("mastermind_profile") or {}).get("name") or feat_lt)
    target_npc = mm_name if ch_clamped == 10 else feat_lt

    ent_name_sq = ""
    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        try:
            from mechanics.narrative.quests.blueprints import generate_anomalous_campaign_blueprint
            bp = generate_anomalous_campaign_blueprint(session_id, sess_dict)
            anomaly = bp.get("world_ending_anomaly") or {}
            ent_name_sq = str(anomaly.get("name") or "")
            if ent_name_sq and ent_name_sq not in title and ent_name_sq not in objective and ch_clamped in (1, 10, 11):
                objective = f"{objective} ({ent_name_sq})"
        except Exception:
            pass

    if starting_hook_context and ch_clamped == 1:
        arch_title = (
            starting_hook_context.get("archetype_title")
            or str(starting_hook_context.get("archetype") or "").replace("_", " ").title()
        ).strip()
        if arch_title and arch_title.lower() not in title.lower():
            title = f"{title} — {arch_title}"

    seed_val = int(session_id or 1) * 37 + ch_clamped * 19
    opt_min = int(storylet.get("optional_min") or (2 if is_peak else 1))
    opt_max = int(storylet.get("optional_max") or (2 if ch_clamped == 11 else 3))
    opt_count = opt_min + (seed_val % max(1, (opt_max - opt_min + 1)))
    opt_count = max(1, min(3, opt_count))

    if ch_clamped in (8, 9):
        role_pool = ["threatened", "aid", "alternative"]
    elif is_peak:
        role_pool = ["aid", "bypass", "alternative"]
    elif opt_count == 1:
        role_pool = ["aid" if (seed_val % 2 == 0) else "bypass"]
    elif opt_count == 2:
        role_pool = ["aid", "alternative" if ch_clamped >= 2 else "bypass"]
    else:
        role_pool = ["aid", "bypass", "alternative"]
    chosen_roles = role_pool[:opt_count]

    clean_title = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, title, scen_key))
    from mechanics.narrative.quests.chapter_plan import (
        is_generic_chapter_template_title,
        synthesize_contextual_story_title,
    )
    if is_generic_chapter_template_title(clean_title):
        hook_arch_sq = str((starting_hook_context or {}).get("archetype_title") or (starting_hook_context or {}).get("archetype") or "").strip()
        clean_title = synthesize_contextual_story_title(
            session_id=int(session_id or 1),
            chapter_num=ch_clamped,
            scen_key=scen_key,
            venue_short="" if loc1_short == "the sector" else loc1_short,
            antagonist_name="" if target_npc in ("the Vanguard Envoy", "adversary") else target_npc,
            anomaly_name=ent_name_sq,
            hook_archetype=hook_arch_sq,
            lang=eff_lang,
        )
    clean_obj = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, objective, scen_key))

    sub_objs: list[dict] = [
        {
            "id": 0,
            "archetype": archetype,
            "blueprint_id": get_blueprint_for_archetype(archetype, clean_obj),
            "text": clean_obj,
            "is_optional": False,
            "is_main": True,
            "role": "main",
            "is_discovered": True,
            "status": "active",
            "completed": False,
        }
    ]

    main_wps: list[dict] = [
        {
            "stage_index": 1,
            "stage_label": clean_narrative_location_arrows(f"Establish approach and field leverage around {loc1_short}"),
            "target_location": resolve_session_location_tokens(session_id, loc1, scen_key),
            "target_npc": "",
            "completion_trigger": "action",
            "status": "active",
        }
    ]
    if main_stage_count >= 3:
        main_wps.append(
            {
                "stage_index": 2,
                "stage_label": clean_narrative_location_arrows(f"Breach the inner defense nexus at {loc2_short}"),
                "target_location": resolve_session_location_tokens(session_id, loc2, scen_key),
                "target_npc": "",
                "completion_trigger": "action",
                "status": "locked",
            }
        )
    main_wps.append(
        {
            "stage_index": len(main_wps) + 1,
            "stage_label": clean_narrative_location_arrows(f"Resolve the decisive confrontation with {target_npc} {loc3_prose}"),
            "target_location": resolve_session_location_tokens(session_id, loc3, scen_key),
            "target_npc": target_npc,
            "completion_trigger": "action",
            "status": "locked",
        }
    )
    sub_waypoints: dict[int, list[dict]] = {0: main_wps}

    opt_locs = [loc2, loc3, loc1]
    for idx_opt, opt_role in enumerate(chosen_roles, start=1):
        opt_loc_raw = resolve_session_location_tokens(session_id, opt_locs[(idx_opt - 1) % len(opt_locs)], scen_key)
        opt_venue_clean = format_clean_location_prose(opt_loc_raw, include_zone=False) or loc2_short
        rendered = render_optional_objective_template(
            role=opt_role,
            slots={
                "venue": opt_venue_clean,
                "target": target_npc,
                "informant": feat_lt,
                "ally": feat_lt,
                "faction": "Rival Envoy",
            },
            seed_idx=seed_val + idx_opt,
            lang=eff_lang,
            scenario_key=scen_key,
        )
        is_disc = False if (opt_role == "alternative" and idx_opt >= 2) else True
        opt_text = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, rendered["label"], scen_key))
        opt_hint = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, rendered["stakes_hint"], scen_key))
        sub_objs.append(
            {
                "id": idx_opt,
                "optional_id": f"CH{ch_clamped}-OPT{idx_opt}",
                "archetype": rendered["badge"],
                "blueprint_id": get_blueprint_for_archetype(opt_role, opt_text),
                "text": opt_text,
                "is_optional": True,
                "is_main": False,
                "role": opt_role,
                "badge": rendered["badge"],
                "stakes_hint": opt_hint,
                "is_discovered": is_disc,
                "unlock_trigger": "clue_found" if not is_disc else "upfront",
                "status": "active",
                "completed": False,
            }
        )
        sub_waypoints[idx_opt] = [
            {
                "stage_index": 1,
                "stage_label": opt_text,
                "target_location": opt_loc_raw,
                "target_npc": feat_lt if opt_role in ("alternative", "threatened") else "",
                "completion_trigger": "action",
                "status": "active" if is_disc else "locked",
            }
        ]

    if persisted_sess:
        with db.UnitOfWork() if not db.is_in_readonly_uow() else nullcontext():
            for wps in sub_waypoints.values():
                for wp in wps:
                    t_loc = (wp.get("target_location") or "").strip()
                    if t_loc:
                        clean_t = sanitize_location_target(t_loc, session_id=session_id, scen_key=scen_key)
                        process_llm_location_update(session_id, clean_t, scen_key)

    return {
        "title": clean_title,
        "archetype": archetype,
        "objective": clean_obj,
        "sub_objectives": sub_objs,
        "sub_waypoints": sub_waypoints,
        "is_peak_chapter": is_peak,
        "deadline_day": None,
        "deadline_minute": None,
        "dossier_stage": "compiled",
    }

def ensure_story_quest_exists(session: dict) -> dict | None:
    """Returns the active Story Quest if one exists with valid objectives.
    If an existing Story Quest is a generic placeholder with 0 sub-objectives,
    or if no Story Quest exists at all, heals/creates it using the contextual
    generator to guarantee 3 progressive sub-quests and waypoints are always present."""
    if isinstance(session, dict):
        _extra = session.get("extra") if isinstance(session.get("extra"), dict) else {}
        if not _extra and isinstance(session.get("extra_json"), str) and session["extra_json"].strip():
            import json as _json_sq
            try:
                _parsed_sq = _json_sq.loads(session["extra_json"])
                if isinstance(_parsed_sq, dict):
                    _extra = _parsed_sq
            except (TypeError, ValueError):
                _extra = {}
        _phase = str(session.get("campaign_phase") or _extra.get("campaign_phase") or "").strip().lower()
        _hs_idle = bool(session.get("semester_arc_idle") or _extra.get("semester_arc_idle"))
        if _phase == "chapter_aftermath" or _hs_idle:
            return None
    session_id = session["id"]
    with db.ReadUnitOfWork():
        cur_ch = db.get_session_chapter(session_id) or 1
        sq = db.get_active_story_quest(session_id)
    if sq:
        sub_objs = sq.get("sub_objectives") or []
        is_generic = (
            sq.get("title") == "Story Quest #1: A New Adventure Begins" or
            sq.get("objective") == "Explore the area and uncover what dangers or mysteries await." or
            len(sub_objs) == 0
        )
        if not is_generic and len(sub_objs) >= 1:
            # Self-healing for unrendered location tokens or raw arrow strings in prose
            scen_key = session.get("scenario", "fantasy")
            so_texts = " ".join(str(so.get("text") or "") for so in sub_objs if isinstance(so, dict))
            raw_check = f"{sq.get('title', '')} {sq.get('objective', '')} {so_texts}"
            if ("{" in raw_check and "session_" in raw_check) or "➔" in raw_check or "->" in raw_check:
                from mechanics.world.locations import resolve_session_location_tokens, clean_narrative_location_arrows
                sq_title = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, sq.get("title") or "", scen_key))
                sq_obj = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, sq.get("objective") or "", scen_key))
                sq_sub = []
                for so in sub_objs:
                    if isinstance(so, dict):
                        so_c = dict(so)
                        if "text" in so_c:
                            so_c["text"] = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, so_c["text"], scen_key))
                        sq_sub.append(so_c)
                    else:
                        sq_sub.append(so)
                sq_changed = (
                    sq_title != (sq.get("title") or "")
                    or sq_obj != (sq.get("objective") or "")
                    or sq_sub != sub_objs
                )
                if sq_changed:
                    db.upsert_quest(
                        session_id=session_id,
                        quest_id=sq["quest_id"],
                        quest_type=sq.get("quest_type") or "Story Quest",
                        title=sq_title,
                        objective=sq_obj,
                        progress=sq.get("progress") or "Active",
                        current_clues=sq.get("current_clues") or "",
                        status=sq.get("status") or "Active",
                        reward_xp=sq.get("reward_xp") or 250,
                        reward_gold=sq.get("reward_gold") or 60,
                        is_story_quest=1,
                        clues_required=sq.get("clues_required") or len(sq_sub),
                        sub_objectives=sq_sub,
                    )
                wp_updates: list[tuple[str, str, int]] = []
                if sq_changed or ("{" in raw_check and "session_" in raw_check):
                    wp_rows = db.get_quest_waypoint_labels(session_id, sq["quest_id"])
                    for wp_r in wp_rows:
                        tl = wp_r["target_location"] or ""
                        sl = wp_r["stage_label"] or ""
                        tl_f = resolve_session_location_tokens(session_id, tl, scen_key)
                        sl_f = clean_narrative_location_arrows(resolve_session_location_tokens(session_id, sl, scen_key))
                        if tl_f != tl or sl_f != sl:
                            wp_updates.append((tl_f, sl_f, wp_r["id"]))
                    if wp_updates:
                        db.batch_update_quest_waypoint_labels(wp_updates)
                if sq_changed or wp_updates:
                    sq = db.get_active_story_quest(session_id)
            try:
                from game_engine.quests.quest_lifecycle import compile_campaign_spine_at_turn_zero
                compile_campaign_spine_at_turn_zero(
                    session_id,
                    scen_key=str(session.get("scenario") or "fantasy"),
                    lang=str(session.get("narration_language") or session.get("language") or "en"),
                )
            except Exception:
                pass
            return sq
        # Self-healing path: existing quest is missing objectives
        sq_id = sq["quest_id"]
    else:
        import uuid
        sq_id = f"SQ-{uuid.uuid4().hex[:8].upper()}"

    data = create_contextual_story_quest_data(session_id, session, chapter_num=cur_ch)
    sub_objs = data.get("sub_objectives") or []
    sub_waypoints = data.get("sub_waypoints") or {}

    healed_quest = db.upsert_quest(
        session_id=session_id,
        quest_id=sq_id,
        quest_type=data.get("archetype") or "Story Quest",
        title=data.get("title") or f"Chapter #{cur_ch} Objective",
        objective=data.get("objective") or "Explore the area and resolve regional mysteries.",
        progress="0/1 Main Objective" if any(isinstance(s, dict) and s.get("id") == 0 for s in sub_objs) else (f"0/{len(sub_objs)} Cleared" if sub_objs else f"Quest #{cur_ch}"),
        current_clues="",
        status="Active",
        reward_xp=250 + (cur_ch * 30),
        reward_gold=60 + (cur_ch * 10),
        is_story_quest=1,
        clues_required=1,
        sub_objectives=sub_objs,
        deadline_day=None,
        deadline_minute=None,
        dossier_stage="compiled",
    )

    for so in sub_objs:
        so_id = so.get("id")
        wps = sub_waypoints.get(so_id) or []
        if wps:
            db.save_quest_waypoints(session_id=session_id, quest_id=sq_id, waypoints=wps, sub_obj_id=so_id)

    try:
        from game_engine.quests.quest_lifecycle import compile_campaign_spine_at_turn_zero
        compile_campaign_spine_at_turn_zero(
            session_id,
            scen_key=str(session.get("scenario") or "fantasy"),
            lang=str(session.get("narration_language") or session.get("language") or "en"),
        )
        dos_chk = db.get_quest_dossier(session_id, sq_id)
        if dos_chk:
            ps_chk = dict(dos_chk.get("pitch_stub") or {})
            if str(ps_chk.get("title_source") or "").strip().lower() not in ("opening_scene", "llm", "chapter_plan"):
                ps_chk["title_source"] = "contextual_fallback"
                db.upsert_quest_dossier(
                    session_id,
                    sq_id,
                    pitch_stub=ps_chk,
                    is_baseline_enrichment=True,
                    sync_projection=False,
                )
    except Exception:
        pass

    return db.get_active_story_quest(session_id) or healed_quest

async def generate_story_quest(session_id: int, session: dict, chapter_num: int, previous_completed_title: str = None, starting_hook_context: dict = None) -> dict:
    """Dedicated LLM generator for Story Quests (Chapter 1, 2, 3...).
    Generates a unique story quest with 3 distinct regional destination locations and 3-stage progressive waypoints."""
    scen_block = game_engine._scenario_block(session)
    loc = session.get("current_location", "the current area")
    goals = await db.adb(db.get_session_campaign_goals, session_id)
    goals_summary = "\n".join(
        f"- [{g['id']}] {g['title']} ({g.get('progress_pct', 0)}%): {g.get('description', '')}"
        for g in goals
    ) if goals else "No campaign goals defined."

    scen_key = session.get("scenario", "fantasy")
    from mechanics.world.locations import get_discovered_primary_locations
    zones_dict = get_discovered_primary_locations(session_id, scen_key)
    avail_locs_list = []
    for z, prims in zones_dict.items():
        for p in prims[:2]:
            avail_locs_list.append(f"{z} -> {p}")
    avail_locs_text = ", ".join(avail_locs_list[:12]) if avail_locs_list else loc

    from mechanics.narrative.quests.blueprints import get_max_campaign_chapters, generate_anomalous_campaign_blueprint
    max_chapters = get_max_campaign_chapters(scen_key)
    is_anom_story = scenario_data.is_anomalous_incursions_scenario(scen_key)

    pacing_note = f"CAMPAIGN PACING: This is Chapter #{chapter_num} of {max_chapters}.\n"
    anom_story_context = ""
    if is_anom_story:
        bp = generate_anomalous_campaign_blueprint(session_id, session)
        ch_clamped = max(1, min(11, int(chapter_num or 1)))
        ch_spec = bp["chapters"].get(ch_clamped, bp["chapters"][1])
        anomaly = bp["world_ending_anomaly"]
        pacing_note += (
            f"ANOMALOUS INCURSIONS 11-CHAPTER ARC DIRECTIVE:\n"
            f"- World-Ending Antagonist: {anomaly.get('name')} ({anomaly.get('title')})\n"
            f"- Foreshadow Omen: {anomaly.get('foreshadow_sign')}\n"
            f"- {ch_spec['pacing_directive']}\n"
            f"- Required Sub-Quest Archetypes for this Chapter: {', '.join(ch_spec['sub_archetypes'])}\n"
            f"- NEVER use numeric threat grades (e.g. never say 'Grade-4').\n"
        )
        anom_story_context = (
            f"WORLD-ENDING ANOMALY DOSSIER: {anomaly.get('name')} — {ch_spec['pacing_directive']}\n"
            f"Use these 3 sub-quest archetypes in order: {', '.join(ch_spec['sub_archetypes'])}.\n\n"
        )
    elif chapter_num >= max_chapters:
        pacing_note += (
            f"🌅 [PLAYABLE EPILOGUE (Chapter {chapter_num}/{max_chapters})]: The overarching campaign threat is resolved!\n"
            "Stage a personal, atmospheric playable epilogue tying up companion arcs, regional fallout, and legacy choices before archiving or entering Endless Sandbox Mode.\n"
        )
    elif chapter_num == 10:
        pacing_note += (
            f"🏆 [GRAND FINALE CLIMAX (Chapter 10/{max_chapters})]: This is the climactic 10th showdown chapter of the campaign!\n"
            "The overarching objective and sub-quests MUST stage the ultimate culmination of the campaign, resolving the core mysteries and Campaign End Goals before Chapter 11's playable epilogue.\n"
        )
    elif chapter_num == (max_chapters // 2):
        pacing_note += (
            f"⚡ [MID-CAMPAIGN CLIMAX (Chapter {chapter_num}/{max_chapters})]: This is the halfway turning point of the campaign!\n"
            "Introduce major narrative escalations, shocking revelations, or rising stakes that propel the story into its darker or more intense second half.\n"
        )
    elif chapter_num == 9:
        pacing_note += (
            f"⚔️ [PENULTIMATE CHAPTER (Chapter 9/{max_chapters})]: The calm before the storm!\n"
            "The sub-quests should assemble the final keys, allies, preparations, and revelations needed for the upcoming grand finale in Chapter 10.\n"
        )

    from game_engine.prompts.prompt_layout import build_side_channel_language_directive
    sq_lang_dir = build_side_channel_language_directive(
        session,
        text_fields=("title", "objective", "sub_quests[].text", "sub_quests[].waypoints[].stage_label"),
        preserve_fields=("sub_quests[].archetype", "sub_quests[].waypoints[].target_location", "sub_quests[].waypoints[].completion_trigger"),
        style="narrative",
    )

    system_prompt = (
        f"You are a Game Master creating a Story Quest for Chapter #{chapter_num} of a text RPG.\n"
        f"{pacing_note}"
        f"Generate a completely UNIQUE, EVOCATIVE Story Quest tied directly to the scenario lore.\n"
        f"CRITICAL REQUIREMENTS:\n"
        f"1. You MUST output EXACTLY 3 distinct, independent sub-quests in the `sub_quests` JSON array (id: 1, id: 2, id: 3).\n"
        f"2. The 3 sub-quests MUST target DIFFERENT locations across the region (e.g. {avail_locs_text}).\n"
        f"3. Each sub-quest MUST include EXACTLY 3 progressive waypoints:\n"
        f"   - Stage 1: Scout, investigate leads, or speak with a local contact at Location A (`completion_trigger: 'action'` or `'inspect_prop'`).\n"
        f"   - Stage 2: Investigation, bypassing barriers, or harvesting/infiltrating (`completion_trigger: 'skill_check'`).\n"
        f"   - Stage 3: Resolving, securing evidence/relic, or confronting/delivering (`completion_trigger: 'skill_check'`).\n"
        f"   - Sub-quests MAY span across multiple distinct locations across their 3 stages (e.g. Stage 1 @ Location A -> Stage 2 @ Location B -> Stage 3 @ Location C).\n"
        f"4. Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences.\n"
        + (f"{sq_lang_dir}\n" if sq_lang_dir else "")
        + f"Schema:\n{NEXT_STORY_QUEST_SCHEMA}"
    )

    if previous_completed_title:
        context_line = f"Story Quest #{chapter_num - 1} just completed: '{previous_completed_title}'\n"
    elif starting_hook_context:
        arch_title = starting_hook_context.get("archetype_title") or starting_hook_context.get("archetype", "hub_launchpad").replace("_", " ").title()
        hook_text = starting_hook_context.get("hook_text", "")
        op_nar = starting_hook_context.get("opening_narrative", "")
        sc_title = starting_hook_context.get("scene_title", "")
        context_line = (
            f"This is Chapter #1: The opening chapter of the campaign.\n"
            f"OPENING INCITING INCIDENT [{arch_title}]: {hook_text}\n"
            + (f"OPENING SCENE TITLE: {sc_title}\n" if sc_title else "")
            + (f"OPENING NARRATIVE CONTEXT: {op_nar}\n" if op_nar else "")
            + f"DIRECTIVE FOR CHAPTER 1 QUEST: The Quest Title, primary overarching objective, and Sub-Quest #1 MUST be directly rooted in and continue from this opening {arch_title} incident. Sub-Quests #2 and #3 should expand into the broader regional mystery across other discovered locations.\n"
        )
    else:
        context_line = "This is Chapter #1: The opening chapter of the campaign.\n"

    school_context = ""
    if is_school_scenario(scen_key):
        from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
        roster = ensure_school_directory_exists(session)
        if roster:
            seniors = [c for c in roster if c.get("grade") == "Senior"]
            juniors = [c for c in roster if c.get("grade") == "Junior"]
            under = [c for c in roster if c.get("grade") in ("Sophomore", "Freshman")]
            faculty = [c for c in roster if c.get("grade") == "Faculty"]

            sample = []
            if seniors: sample.append(seniors[(session_id + chapter_num) % len(seniors)])
            if juniors: sample.append(juniors[(session_id + chapter_num + 1) % len(juniors)])
            if under: sample.append(under[(session_id + chapter_num + 2) % len(under)])
            if faculty: sample.append(faculty[(session_id + chapter_num + 3) % len(faculty)])

            leads = [
                f"- {c['name']} [{c.get('grade')}] ({c.get('role')} | Club: {c.get('club')}) @ {c.get('primary_facility')}"
                for c in sample
            ]
            school_context = (
                "CAMPUS DIRECTORY LEADS & GRADE DYNAMICS:\n"
                "Incorporate school facilities and the following students/faculty into the chapter sub-quests:\n"
                + "\n".join(leads) + "\n\n"
            )

    try:
        from mechanics.characters.rosters.population_seeder import is_population_seeding_supported
        if session_id and is_population_seeding_supported(scen_key):
            roster_rows = await db.adb(db.get_world_roster, session_id, include_legacy_rosters=False) or []
            wr_rows = [
                r for r in roster_rows
                if str(r.get("staff_status") or "active").lower() == "active"
                and str(r.get("origin") or "").lower() in ("district_merchant", "civic_staff", "roaming_citizen", "roaming_merchant")
                and r.get("name")
            ]
            if wr_rows:
                sample_w = [wr_rows[(session_id + chapter_num + idx * 17) % len(wr_rows)] for idx in range(min(3, len(wr_rows)))]
                w_leads = [f"- {w['name']} ({w.get('role') or 'Local Resident'}) @ {w.get('workplace_node_id') or 'District'}" for w in sample_w]
                school_context += (
                    "DISTRICT EYEWITNESSES & SHOPKEEPERS (Available as regional quest/rumor leads):\n"
                    + "\n".join(w_leads) + "\n\n"
                )
    except Exception:
        pass

    user_prompt = (
        f"{scen_block}\n"
        f"Current Starting Location: {loc}\n"
        f"{context_line}"
        f"{school_context}"
        f"{anom_story_context}"
        f"Long-Term Campaign End Goals:\n{goals_summary}\n\n"
        f"Available Regional Locations for Sub-Quests:\n{avail_locs_text}\n\n"
        f"Generate Story Quest #{chapter_num} with: a rich multi-sentence main objective and EXACTLY 3 specific, independent sub-quests "
        f"spanning across DIFFERENT locations from the regional list that players can pursue in any order."
    )

    result = None
    # PASS 1: Rich Contextual Generation
    try:
        result = await game_engine.call_llm_json(
            system_prompt, user_prompt, temperature=0.9,
            max_tokens=4096, retries=2, is_nsfw=scenario_data.uses_nsfw_model(session.get("scenario")), use_utility=True
        )
    except Exception as e:
        logging.getLogger(__name__).warning("generate_story_quest Pass 1 failed for Session %s: %s. Initiating Emergency Pass 2.", session_id, e)

    # PASS 2: Emergency Pass (Streamlined, low-latency prompt with standard model)
    if not result or not isinstance(result, dict) or not (result.get("sub_quests") or result.get("sub_objectives")):
        try:
            emergency_system = (
                f"You are a Game Master creating a Story Quest for Chapter #{chapter_num} of a text RPG.\n"
                + (f"{sq_lang_dir}\n" if sq_lang_dir else "")
                + f"CRITICAL REQUIREMENT: Output a single valid JSON object ONLY matching this schema:\n"
                f"{NEXT_STORY_QUEST_SCHEMA}"
            )
            emergency_user = (
                f"Scenario: {scen_key}. Location: {loc}.\n"
                f"{context_line}\n"
                f"Available Regional Locations:\n{avail_locs_text}\n\n"
                f"Generate Story Quest #{chapter_num} with a creative title, 2-sentence objective, and EXACTLY 3 distinct sub_quests across regional locations."
            )
            result = await game_engine.call_llm_json(
                emergency_system, emergency_user, temperature=0.7,
                max_tokens=2048, retries=1, is_nsfw=scenario_data.uses_nsfw_model(session.get("scenario")), use_utility=False
            )
        except Exception as e2:
            logging.getLogger(__name__).warning("generate_story_quest Emergency Pass 2 failed for Session %s: %s. Using deterministic fallback.", session_id, e2)
            result = None

    # PASS 3: Deterministic Contextual Storylet + Dossier Compiler (`<20ms` offline-safe)
    base_data = create_contextual_story_quest_data(
        session_id=session_id,
        session=session,
        chapter_num=chapter_num,
        starting_hook_context=starting_hook_context,
        previous_completed_title=previous_completed_title,
    )
    if not result or not isinstance(result, dict):
        return base_data

    from mechanics.world.locations import sanitize_location_target, clean_narrative_location_arrows
    from game_engine.quests.quest_lifecycle import sanitize_dossier_prose

    raw_sub = result.get("sub_quests") or result.get("sub_objectives") or []
    polished_texts: list[str] = []
    if isinstance(raw_sub, list):
        for item in raw_sub:
            if isinstance(item, str) and item.strip():
                polished_texts.append(sanitize_dossier_prose(clean_narrative_location_arrows(item.strip())))
            elif isinstance(item, dict):
                t_val = (item.get("text") or item.get("objective") or "").strip()
                if t_val:
                    polished_texts.append(sanitize_dossier_prose(clean_narrative_location_arrows(t_val)))

    clean_title = sanitize_dossier_prose(clean_narrative_location_arrows((result.get("title") or base_data["title"]).strip())) or base_data["title"]
    clean_obj = sanitize_dossier_prose(clean_narrative_location_arrows((result.get("objective") or base_data["objective"]).strip())) or base_data["objective"]
    clean_arch = (result.get("archetype") or base_data["archetype"]).strip() or base_data["archetype"]

    sub_objs = [dict(so) for so in (base_data.get("sub_objectives") or [])]
    sub_waypoints = {k: [dict(w) for w in v] for k, v in (base_data.get("sub_waypoints") or {}).items()}
    if sub_objs:
        sub_objs[0]["text"] = clean_obj
        sub_objs[0]["archetype"] = clean_arch
    for idx_opt, p_txt in enumerate(polished_texts, start=1):
        if idx_opt < len(sub_objs) and p_txt:
            sub_objs[idx_opt]["text"] = p_txt
            if idx_opt in sub_waypoints and sub_waypoints[idx_opt]:
                sub_waypoints[idx_opt][0]["stage_label"] = p_txt

    has_session_for_wp = bool(
        any((wp.get("target_location") or "").strip() for wps in sub_waypoints.values() for wp in wps)
        and await db.adb(db.get_session, session_id)
    )
    for wps in sub_waypoints.values():
        for wp in wps:
            if wp.get("stage_label"):
                wp["stage_label"] = clean_narrative_location_arrows(wp["stage_label"])
            t_loc = (wp.get("target_location") or "").strip()
            if t_loc and has_session_for_wp:
                clean_t = sanitize_location_target(t_loc, session_id=session_id, scen_key=scen_key)
                process_llm_location_update(session_id, clean_t, scen_key)

    return {
        "title": clean_title,
        "archetype": clean_arch,
        "objective": clean_obj,
        "sub_objectives": sub_objs,
        "sub_waypoints": sub_waypoints,
        "is_peak_chapter": base_data.get("is_peak_chapter", False),
        "deadline_day": None,
        "deadline_minute": None,
        "dossier_stage": "compiled",
    }

def _is_valid_investigation_note(clue: str) -> bool:
    """Validates that an investigation note is a meaningful story clue string."""
    if not clue or not isinstance(clue, str):
        return False
    s = clue.strip()
    return 10 <= len(s) <= 250 and len(s.split()) <= 40

def _is_similar_clue(new_clue: str, existing_clues: list[str]) -> bool:
    if not new_clue or not new_clue.strip():
        return True
    new_clean = new_clue.strip().lower()
    for ex in existing_clues:
        ex_clean = ex.strip().lower()
        if new_clean == ex_clean:
            return True
        t_new = set(re.findall(r'\b[a-z]{3,}\b', new_clean))
        t_ex = set(re.findall(r'\b[a-z]{3,}\b', ex_clean))
        if t_new and t_ex:
            intersection = t_new.intersection(t_ex)
            union = t_new.union(t_ex)
            if union and (len(intersection) / float(len(union))) >= 0.45:
                return True
    return False

def sync_deterministic_campaign_goals(session_id: int) -> None:
    """Computes campaign_goals progress_pct deterministically from chapter + Story Quest completion (D11)."""
    if not session_id:
        return
    goals = db.get_session_campaign_goals(session_id)
    if not goals:
        return
    cur_ch = db.get_session_chapter(session_id) or 1
    active_sq = db.get_active_story_quest(session_id)
    sub_ratio = 0.0
    if active_sq and isinstance(active_sq.get("sub_objectives"), list) and active_sq["sub_objectives"]:
        sub_ratio = db.compute_quest_main_progress_ratio(active_sq["sub_objectives"])
    det_pct = min(100, max(0, int(round(((max(1, cur_ch) - 1 + sub_ratio) / MAX_CAMPAIGN_CHAPTERS) * 100))))
    dirty_goals = False
    for g in goals:
        if det_pct > int(g.get("progress_pct", 0) or 0):
            g["progress_pct"] = det_pct
            dirty_goals = True
        if int(g.get("progress_pct", 0) or 0) >= 100 and g.get("status") != "Completed":
            g["status"] = "Completed"
            dirty_goals = True
    if dirty_goals:
        db.update_session_campaign_goals(session_id, goals)
