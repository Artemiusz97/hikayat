from __future__ import annotations

import copy
import importlib
import importlib.util
import inspect
import json
import logging
import re
import sqlite3
import sys
import time
import uuid
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from db import adb
import localization
from content import namegen
from content import scenario_data
from mechanics.system import skill_check
from mechanics.system.text_bounds import (
    DISPLAY_DESC_MAX_LEN,
    DISPLAY_TITLE_MAX_LEN,
    truncate_display_text,
)
from mechanics.narrative.quests.blueprints import get_max_campaign_chapters
from mechanics.narrative.quests.bounty import evaluate_anomalous_bounty_eligibility
from mechanics.narrative.quests.campaign_spine import (
    SEASONAL_HS_MAX_CHAPTERS,
    SEASONAL_HS_PEAK_CHAPTERS,
    SEMESTER_ARC_IDLE_MESSAGE,
    compile_chronicle_tapestry,
    compile_or_get_campaign_spine,
    is_seasonal_high_school_spine,
    select_chapter_storylet,
    update_campaign_ending_axes,
)
from mechanics.narrative.scene.dossier_compiler import (
    compile_quest_dossier,
    infer_quest_family_tier,
)
from mechanics.narrative.quests.quest_engines import (
    build_turn_in_rules,
    normalize_quest_locale,
    render_world_scar_spec,
)
from mechanics.world.events.engine import (
    resolve_world_scar_via_bounty,
    spawn_endless_mode_contracts,
    spawn_quest_world_scar,
)

logger = logging.getLogger(__name__)

_INTERNAL_TAG_RE = re.compile(r"\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON)\][^\n]*", re.IGNORECASE)
_STAT_LEAK_RE = re.compile(r"(?:\bDC\s*\d+|\b\d+\s*(?:HP|MP)|(?<!\w)[+-]?\d+%\s*chance\b)", re.IGNORECASE)


def sanitize_dossier_prose(text: str) -> str:
    """Strips internal JSON tags and raw HP/MP/DC stat leaks from player-facing quest prose."""
    if not text:
        return ""
    cleaned = _INTERNAL_TAG_RE.sub("", str(text))
    cleaned = _STAT_LEAK_RE.sub("", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def compile_campaign_spine_at_turn_zero(
    session_id: int,
    scen_key: str = "",
    lang: str = "en",
    scenario_key: str = "",
    **kwargs: Any,
) -> Dict[str, Any]:
    """
    Turn 0 hook across ALL scenarios:
    Deterministically compiles the 11-chapter `CampaignSpine` and compiles Chapter 1's
    `QuestDossier` if an active Story Quest already exists.
    """
    if not session_id:
        return {}
    sess = db.get_session_meta(session_id) or {}
    eff_scen = str(scenario_key or scen_key or sess.get("scenario") or "fantasy")
    eff_lang = normalize_quest_locale(lang or sess.get("narration_language") or sess.get("language") or "en")

    spine = compile_or_get_campaign_spine(session_id=session_id, scen_key=eff_scen, lang=eff_lang)

    active_sq = db.get_active_story_quest(session_id)
    if active_sq and active_sq.get("quest_id"):
        sq_id = str(active_sq["quest_id"])
        is_legacy_midchapter = bool(
            not active_sq.get("has_structured_objectives")
            and str(active_sq.get("dossier_stage") or "legacy") == "legacy"
            and len(active_sq.get("sub_objectives") or []) > 0
        )
        existing_dos = db.get_quest_dossier(session_id, sq_id)
        if not is_legacy_midchapter and (not existing_dos or existing_dos.get("status_stage") != "compiled"):
            ch1_bp = (spine.get("chapters_blueprint") or {}).get("1") or {}
            feat_lt = ch1_bp.get("featured_lieutenant")
            feat_lt_name = str(feat_lt.get("name") if isinstance(feat_lt, dict) else (feat_lt or ""))
            turn0_wps = [
                w for w in (db.get_quest_waypoints(session_id, sq_id, sub_obj_id=0) or [])
                if isinstance(w, dict) and str(w.get("target_location") or "").strip()
            ]
            pref_climax_loc = str(turn0_wps[-1]["target_location"]).strip() if turn0_wps else ""
            compile_quest_dossier(
                session_id=session_id,
                quest_id=sq_id,
                tag_or_archetype=str(ch1_bp.get("engine") or active_sq.get("quest_type") or "MYSTERY_CASE"),
                title=str(active_sq.get("title") or ch1_bp.get("title_template") or "Chapter #1"),
                objective=str(active_sq.get("objective") or ""),
                family_tier="story",
                chapter=int(db.get_session_chapter(session_id) or 1),
                turn_number=0,
                target_npc=feat_lt_name,
                preferred_location=pref_climax_loc,
                reward_gold=int(active_sq.get("reward_gold") or 70),
                scen_key=eff_scen,
                lang=eff_lang,
            )
    return spine


def seed_or_discover_dossier_clue(
    session_id: int,
    quest_id: str,
    clue_index: int = 0,
    source_location: str = "",
    conn: Optional[Any] = None,
) -> Optional[Dict[str, Any]]:
    """
    Materializes a predetermined clue from `dossier.clue_graph` into `session_clues`
    and records its integer `clue_id` back into `clue_graph` for deterministic pairing.
    """
    dossier = db.get_quest_dossier(session_id, quest_id, conn=conn)
    if not dossier:
        return None
    raw_cg = dossier.get("clue_graph")
    if isinstance(raw_cg, dict):
        cg_items = raw_cg.get("nodes") if isinstance(raw_cg.get("nodes"), (list, tuple)) else list(raw_cg.values())
    elif isinstance(raw_cg, (list, tuple)):
        cg_items = raw_cg
    else:
        cg_items = []
    clue_graph = [n for n in cg_items if isinstance(n, dict)]
    if not clue_graph or clue_index < 0 or clue_index >= len(clue_graph):
        return None

    node = dict(clue_graph[clue_index])
    if node.get("clue_id") is not None:
        try:
            cid_int = int(node["clue_id"])
            existing_c = db.get_session_clue_by_id(cid_int, conn=conn)
            if existing_c:
                return existing_c
        except (ValueError, TypeError):
            pass

    sess = db.get_session_meta(session_id) or {}
    cur_ch = int(db.get_session_chapter(session_id) or 1)
    loc = str(source_location or (dossier.get("climax_spec") or {}).get("location") or sess.get("current_location") or "District")
    suspect_name = str(
        (dossier.get("climax_spec") or {}).get("innocent_suspect")
        if node.get("is_red_herring")
        else (dossier.get("climax_spec") or {}).get("true_culprit") or ""
    )
    cat = "testimonial" if "testimony" in str(node.get("title") or "").lower() else "physical"

    clue_id = db.add_session_clue(
        session_id=session_id,
        title=sanitize_dossier_prose(str(node.get("title") or "Investigation Lead")).strip(),
        lead_text=sanitize_dossier_prose(str(node.get("lead_text") or "Uncovered corroborating evidence.")),
        category=cat,
        source_location=loc,
        linked_npc=suspect_name,
        quest_id=quest_id,
        chapter=cur_ch,
        conn=conn,
    )
    node["clue_id"] = int(clue_id)
    clue_graph[clue_index] = node
    db.upsert_quest_dossier(session_id, quest_id, clue_graph=clue_graph, conn=conn)
    return db.get_session_clue_by_id(int(clue_id), conn=conn)


def sync_waypoints_from_dossier(
    session_id: int,
    quest_id: str,
    dossier: Dict[str, Any],
    force_replace: bool = False,
) -> List[Dict[str, Any]]:
    """
    Synchronizes `quest_waypoints` and `quests.sub_objectives_json` for a compiled `QuestDossier`
    (`1 Main Objective` on `sub_obj_id = 0` + `1–3` Typed Optionals on `sub_obj_id = 1..3`),
    while preserving legacy un-structured waypoints when no `main_stages` exist.
    """
    climax = dict((dossier or {}).get("climax_spec") or {})
    leads = list((dossier or {}).get("leads_graph") or [])
    if climax.get("main_stages") or any(isinstance(ld, dict) and ld.get("is_optional") for ld in leads):
        db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=dossier)
        return db.get_quest_waypoints(session_id, quest_id, sub_obj_id=None) or []

    existing_wps = db.get_quest_waypoints(session_id, quest_id, sub_obj_id=None) or []
    from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
    has_sanctuary_wp = any(is_safe_sanctuary_location(w.get("target_location", "")) for w in existing_wps)
    if existing_wps and not force_replace and len(existing_wps) >= 2 and not has_sanctuary_wp:
        return existing_wps

    climax_loc = str(climax.get("location") or "Central District")
    waypoints: List[Dict[str, Any]] = []

    for idx, ld in enumerate(leads, start=1):
        waypoints.append(
            {
                "stage_index": idx,
                "stage_label": truncate_display_text(sanitize_dossier_prose(str(ld.get("title") or f"Investigate Lead #{idx}")), DISPLAY_DESC_MAX_LEN),
                "target_location": str(ld.get("target_location") or climax_loc).strip()[:DISPLAY_DESC_MAX_LEN].rstrip(),
                "target_npc": str(ld.get("target_npc") or "").strip()[:DISPLAY_TITLE_MAX_LEN].rstrip(),
                "completion_trigger": "skill_check",
                "status": "active",
            }
        )

    climax_unlocked = bool(climax.get("gate_type") == "open" or climax.get("is_unlocked"))
    target_culprit = str(climax.get("true_culprit") or "") if climax_unlocked else ""
    waypoints.append(
        {
            "stage_index": len(waypoints) + 1,
            "stage_label": truncate_display_text(sanitize_dossier_prose(f"Resolve final confrontation at {climax_loc}"), DISPLAY_DESC_MAX_LEN),
            "target_location": climax_loc.strip()[:DISPLAY_DESC_MAX_LEN].rstrip(),
            "target_npc": target_culprit.strip()[:DISPLAY_TITLE_MAX_LEN].rstrip(),
            "completion_trigger": "skill_check",
            "status": "active" if climax_unlocked else "locked",
        }
    )

    if len(waypoints) < 2:
        waypoints.insert(
            0,
            {
                "stage_index": 1,
                "stage_label": f"Investigate {climax_loc} and inspect the perimeter",
                "target_location": climax_loc.strip()[:DISPLAY_DESC_MAX_LEN].rstrip(),
                "completion_trigger": "inspect_prop",
                "status": "active",
            },
        )
        for i, w in enumerate(waypoints, start=1):
            w["stage_index"] = i

    db.save_quest_waypoints(session_id, quest_id, waypoints, sub_obj_id=None)
    return db.get_quest_waypoints(session_id, quest_id, sub_obj_id=None) or waypoints


def sync_dossier_main_stage_advance(
    session_id: int,
    quest_id: str,
    completed_stage_idx: int,
    cur_loc: str = "",
    conn: Optional[Any] = None,
) -> Dict[str, Any]:
    """Atomically resolves Main Stage completion, unlocks Secret Climax (D2),
    materializes non-duplicate clue nodes, and projects into quests/waypoints."""
    def _run(c: Any) -> Dict[str, Any]:
        dos = db.get_quest_dossier(session_id, quest_id, conn=c)
        if not dos:
            return {}

        climax = dict(dos.get("climax_spec") or {})
        main_stages = [dict(s) for s in (climax.get("main_stages") or [])]
        if not main_stages:
            return {}

        gate_type = str(climax.get("gate_type") or climax.get("gate_mode") or "open").lower()
        tot_stages = len(main_stages)
        target_ms = next((m for m in main_stages if int(m.get("stage_index") or 1) == completed_stage_idx), None)
        clock_pending = bool(target_ms.pop("_clock_decrement_pending", False)) if isinstance(target_ms, dict) else False
        newly_completed = bool(
            target_ms
            and not bool(target_ms.get("is_climax_stage"))
            and (
                clock_pending
                or (
                    not bool(target_ms.get("completed"))
                    and str(target_ms.get("status") or "").lower() not in ("completed", "bypassed")
                )
            )
        )

        # D2 Dual-Path: Unlock Climax BEFORE setting next stage status
        climax_unlocked = False
        if completed_stage_idx >= tot_stages - 1 and gate_type == "secret":
            climax["is_unlocked"] = True
            climax["secret_lair_locked"] = False
            climax_unlocked = True
            db.unlock_climax_waypoint(
                session_id, quest_id,
                str(climax.get("location") or ""),
                str(climax.get("true_culprit") or ""),
                conn=c,
            )

        # Advance stages and grant handover entry clearance for newly unlocked stage/climax rooms
        newly_unlocked_locs: List[str] = []
        for idx_s, s in enumerate(main_stages):
            s.pop("_clock_decrement_pending", None)
            st_idx = int(s.get("stage_index", idx_s + 1) or (idx_s + 1))
            if st_idx <= completed_stage_idx:
                s["status"] = "completed"
                s["completed"] = True
            elif st_idx == completed_stage_idx + 1:
                is_climax = bool(s.get("is_climax_stage") or st_idx == tot_stages)
                if not is_climax or gate_type != "secret" or bool(climax.get("is_unlocked")):
                    s["status"] = "active"
                    s["completed"] = False
                    nxt_loc = str(s.get("target_location") or (climax.get("location") if is_climax else "") or "").strip()
                    if nxt_loc:
                        newly_unlocked_locs.append(nxt_loc)
                else:
                    s["status"] = "locked"
            else:
                if not s.get("completed"):
                    s["status"] = "locked"

        if newly_unlocked_locs or climax_unlocked:
            existing_clr = [str(x) for x in (climax.get("earned_clearance_locations") or []) if x]
            for cl_loc in newly_unlocked_locs + ([str(climax.get("location") or "").strip()] if climax_unlocked else []):
                if cl_loc and cl_loc not in existing_clr:
                    existing_clr.append(cl_loc)
            climax["earned_clearance_locations"] = existing_clr

        climax["main_stages"] = main_stages

        # Materialize clue for the completed stage without duplicate add_session_clue spam
        if completed_stage_idx >= 1:
            seed_or_discover_dossier_clue(session_id, quest_id, clue_index=completed_stage_idx - 1, source_location=cur_loc, conn=c)

        eff_t = int(db.get_effective_session_turn(session_id, conn=c))
        saved = db.upsert_quest_dossier(
            session_id,
            quest_id,
            climax_spec=climax,
            turn_number=eff_t,
            sync_projection=True,
            conn=c,
        )
        if newly_completed and completed_stage_idx >= 1:
            try:
                from mechanics.narrative.quests.threat_clock import decrement_threat_clock
                decrement_threat_clock(session_id, quest_id, delta=1, turn_number=eff_t, conn=c)
                saved = db.get_quest_dossier(session_id, quest_id, conn=c) or saved
            except Exception:
                pass
        if saved:
            db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved, conn=c)
            res_dict = dict(saved)
            res_dict["climax_unlocked"] = climax_unlocked
            res_dict["completed_stage_idx"] = completed_stage_idx
            res_dict["next_stage_idx"] = completed_stage_idx + 1
            res_dict["total_stages"] = tot_stages
            return res_dict

        return {
            "quest_id": quest_id,
            "completed_stage_idx": completed_stage_idx,
            "next_stage_idx": completed_stage_idx + 1,
            "climax_unlocked": climax_unlocked,
            "total_stages": tot_stages,
        }

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as uow_c:
        return _run(uow_c)


def heal_session_quests_on_load(session_id: int) -> bool:
    """Idempotently heals placeholder lieutenants, splices missing mid-stages,
    repairs Optional titles/rooms/spoilers, and converts active legacy clue-eligible stages (Q2)
    without DDL changes or N+1 query storms."""
    if not session_id:
        return False
    from mechanics.narrative.quests.campaign_spine import heal_campaign_spine_if_stale, _PLACEHOLDER_ACTOR_RE
    from mechanics.narrative.quests.chapter_plan import (
        build_chapter_plan_candidates,
        is_clue_based_quest,
        is_full_arc_blueprint_eligible,
    )
    from mechanics.narrative.quests.optional_objectives import (
        is_corrupted_or_generic_optional_lead,
        is_optional_lead_untouched,
        repair_dossier_optional_leads,
        schedule_background_optional_repair,
    )
    from mechanics.narrative.scene.dossier_compiler import (
        format_short_venue_display,
        get_protected_quest_cast_names,
        populate_stage_clue_sources,
    )
    from mechanics.narrative.quests.threat_clock import build_initial_threat_clock

    sess_meta = db.get_session(session_id) or {}
    lang_meta = normalize_quest_locale(sess_meta.get("narration_language") or sess_meta.get("language") or "en")
    scen_meta = str(sess_meta.get("scenario") or "fantasy")

    spine = db.get_campaign_spine(session_id)
    active_dossiers = db.get_session_quest_dossiers(session_id, status_stage="compiled") or []
    if not spine and not active_dossiers:
        return False

    healed_spine, rename_map = (
        heal_campaign_spine_if_stale(session_id, spine, auto_commit=False)
        if spine
        else (None, {})
    )
    story_dos = next((d for d in active_dossiers if d.get("family_tier") == "story"), None)

    needs_splice = False
    needs_target_fix = False
    needs_opt_fix = False
    needs_clock_init = False
    if story_dos:
        cs_s = story_dos.get("climax_spec") or {}
        ms = cs_s.get("main_stages") or []
        climax_done = bool(cs_s.get("completed"))
        needs_splice = (len(ms) < 3 and not climax_done)
        protected_low = get_protected_quest_cast_names(session_id)
        cur_tgt = str(story_dos.get("target_npc") or cs_s.get("true_culprit") or "").strip()
        if cur_tgt.lower() in protected_low or _PLACEHOLDER_ACTOR_RE.search(cur_tgt):
            needs_target_fix = True
        climax_loc = str(cs_s.get("location") or "")
        climax_short = format_short_venue_display(climax_loc)
        for ld in (story_dos.get("leads_graph") or []):
            if ld.get("target_location") == climax_loc or (climax_short and climax_short in str(ld.get("title") or ld.get("label") or "")):
                needs_opt_fix = True
        ch_num = int(cs_s.get("chapter") or 1)
        if ch_num < 11 and not isinstance(cs_s.get("threat_clock"), dict):
            needs_clock_init = True

    dossiers_needing_opt_heal: List[Dict[str, Any]] = []
    for dos_opt in active_dossiers:
        cs_o = dos_opt.get("climax_spec") or {}
        if cs_o.get("completed"):
            continue
        clx_o = str(cs_o.get("location") or "")
        gate_o = str(cs_o.get("gate_type") or cs_o.get("gate_mode") or "open").lower()
        if cs_o.get("is_unlocked"):
            gate_o = "open"
        culp_o = str(cs_o.get("true_culprit") or dos_opt.get("target_npc") or cs_o.get("target_npc") or "")
        burned_o = dos_opt.get("burned_approaches") or {}
        eng_o = str(dos_opt.get("engine") or "MYSTERY_CASE")
        seen_leaves_o: set[str] = set()
        dup_untouched = False
        bad_found = False
        for ld_o in (dos_opt.get("leads_graph") or []):
            if not isinstance(ld_o, dict) or not ld_o.get("is_optional"):
                continue
            untouched_o = is_optional_lead_untouched(ld_o, burned_map=burned_o)
            t_loc_o = str(ld_o.get("target_location") or "").strip()
            lf_o = t_loc_o.split("➔")[-1].split("->")[-1].strip().lower() if t_loc_o else ""
            if lf_o and lf_o in seen_leaves_o and untouched_o:
                dup_untouched = True
            if lf_o:
                seen_leaves_o.add(lf_o)
            if untouched_o and is_corrupted_or_generic_optional_lead(
                ld_o,
                lang=lang_meta,
                scen_key=scen_meta,
                engine=eng_o,
                secret_culprit=culp_o,
                climax_location=clx_o,
                gate_mode=gate_o,
            )[0]:
                bad_found = True
                break
        if not bad_found and dup_untouched:
            cands_chk = build_chapter_plan_candidates(session_id, dos_opt, climax_location=clx_o)
            if len(cands_chk.get("rooms") or []) >= 2:
                bad_found = True
        if bad_found:
            dossiers_needing_opt_heal.append(dos_opt)

    # Q2: Check active stage ONLY of existing clue-eligible quests lacking >=3 clue_sources
    dossiers_needing_q2: List[Dict[str, Any]] = []
    for dos_cand in active_dossiers:
        fam_c = str(dos_cand.get("family_tier") or "")
        eng_c = str(dos_cand.get("engine") or "")
        if not is_clue_based_quest(fam_c, eng_c):
            continue
        cs_c = dos_cand.get("climax_spec") or {}
        if cs_c.get("completed"):
            continue
        for st_c in (cs_c.get("main_stages") or []):
            if (
                isinstance(st_c, dict)
                and str(st_c.get("status") or "").lower() == "active"
                and not st_c.get("completed")
                and not st_c.get("is_climax_stage")
            ):
                srcs_c = [x for x in (st_c.get("clue_sources") or []) if isinstance(x, dict)]
                if str(st_c.get("completion_trigger") or "") != "key_clue" or len(srcs_c) < 3:
                    dossiers_needing_q2.append(dos_cand)
                break

    split_brain_healed = False
    for dos_cand in active_dossiers:
        qid_sb = str(dos_cand.get("quest_id") or "")
        if qid_sb:
            try:
                if db.reconcile_structured_quest_split_brain(session_id, qid_sb, dossier=dos_cand) is not None:
                    split_brain_healed = True
            except Exception:
                pass

    if (
        not rename_map
        and not needs_splice
        and not needs_target_fix
        and not needs_opt_fix
        and not needs_clock_init
        and not dossiers_needing_opt_heal
        and not dossiers_needing_q2
        and not split_brain_healed
        and healed_spine == spine
    ):
        return False  # Fast early-return: 0 writes

    qids_for_bg_opt_polish: List[str] = []
    with db.UnitOfWork() as conn:
        if spine and healed_spine is not None and healed_spine != spine:
            db.upsert_campaign_spine(session_id, healed_spine, conn=conn)

        if rename_map:
            for old_n, new_n in rename_map.items():
                conn.execute(
                    "UPDATE quests SET title=replace(title, ?, ?), objective=replace(objective, ?, ?) "
                    "WHERE session_id=? AND (title LIKE ? OR objective LIKE ?)",
                    (old_n, new_n, old_n, new_n, session_id, f"%{old_n}%", f"%{old_n}%")
                )
                conn.execute(
                    "UPDATE quest_waypoints SET stage_label=replace(stage_label, ?, ?), target_npc=replace(target_npc, ?, ?) "
                    "WHERE session_id=? AND (stage_label LIKE ? OR target_npc LIKE ?)",
                    (old_n, new_n, old_n, new_n, session_id, f"%{old_n}%", f"%{old_n}%")
                )
                conn.execute(
                    "UPDATE session_clues SET title=replace(title, ?, ?), lead_text=replace(lead_text, ?, ?), linked_npc=replace(linked_npc, ?, ?) "
                    "WHERE session_id=? AND (title LIKE ? OR lead_text LIKE ? OR linked_npc LIKE ?)",
                    (old_n, new_n, old_n, new_n, old_n, new_n, session_id, f"%{old_n}%", f"%{old_n}%", f"%{old_n}%")
                )

        if story_dos and healed_spine is not None and (rename_map or needs_splice or needs_target_fix or needs_opt_fix):
            _heal_story_dossier_atomic(session_id, story_dos, healed_spine, rename_map, needs_splice, conn=conn)

        for dos_opt in dossiers_needing_opt_heal:
            qid_opt = str(dos_opt.get("quest_id") or "")
            if not qid_opt:
                continue
            fresh_opt = db.get_quest_dossier(session_id, qid_opt, conn=conn) or dos_opt
            opt_changed, rep_leads = repair_dossier_optional_leads(
                session_id,
                fresh_opt,
                lang=lang_meta,
                scen_key=scen_meta,
            )
            if opt_changed:
                db.upsert_quest_dossier(
                    session_id,
                    qid_opt,
                    leads_graph=rep_leads,
                    sync_projection=True,
                    conn=conn,
                )
                if is_full_arc_blueprint_eligible(
                    str(fresh_opt.get("family_tier") or ""),
                    str(fresh_opt.get("engine") or ""),
                    qid_opt,
                ):
                    qids_for_bg_opt_polish.append(qid_opt)

        # Q2: Initialize missing threat_clock and convert active stage ONLY for clue-eligible dossiers
        sess_h = db.get_session(session_id) or {}
        lang_h = normalize_quest_locale(sess_h.get("narration_language") or sess_h.get("language") or "en")
        scen_h = str(sess_h.get("scenario") or "")
        q2_ids = {str(d.get("quest_id") or "") for d in dossiers_needing_q2}
        if needs_clock_init and story_dos and str(story_dos.get("quest_id") or "") not in q2_ids:
            q2_ids.add(str(story_dos.get("quest_id") or ""))
        for qid_q2 in sorted(x for x in q2_ids if x):
            fresh_q2 = db.get_quest_dossier(session_id, qid_q2, conn=conn)
            if not fresh_q2:
                continue
            clx_q2 = dict(fresh_q2.get("climax_spec") or {})
            changed_q2 = False
            if str(fresh_q2.get("family_tier") or "") == "story":
                ch_q2 = int(clx_q2.get("chapter") or sess_h.get("current_chapter") or sess_h.get("chapter") or 1)
                if ch_q2 < 11 and not isinstance(clx_q2.get("threat_clock"), dict):
                    clx_q2["threat_clock"] = build_initial_threat_clock(
                        chapter=ch_q2,
                        endless_mode_unlocked=bool(sess_h.get("endless_mode_unlocked")),
                    )
                    changed_q2 = True
            if is_clue_based_quest(str(fresh_q2.get("family_tier") or ""), str(fresh_q2.get("engine") or "")) and not clx_q2.get("completed"):
                ms_q2 = [dict(s) for s in (clx_q2.get("main_stages") or []) if isinstance(s, dict)]
                c_loc_q2 = str(clx_q2.get("location") or "")
                cands_q2 = build_chapter_plan_candidates(session_id, fresh_q2, climax_location=c_loc_q2)
                for idx_s, st_s in enumerate(ms_q2):
                    if str(st_s.get("status") or "").lower() == "active" and not st_s.get("completed") and not st_s.get("is_climax_stage"):
                        srcs_s = [x for x in (st_s.get("clue_sources") or []) if isinstance(x, dict)]
                        if str(st_s.get("completion_trigger") or "") != "key_clue" or len(srcs_s) < 3:
                            ms_q2[idx_s] = populate_stage_clue_sources(
                                session_id,
                                qid_q2,
                                st_s,
                                climax_loc=c_loc_q2,
                                leads_graph=list(fresh_q2.get("leads_graph") or []),
                                candidate_rooms=cands_q2.get("rooms"),
                                candidate_npcs=cands_q2.get("npcs"),
                                danger_tier=max(1, int(fresh_q2.get("danger_tier") or 1)),
                                lang=lang_h,
                                scen_key=scen_h,
                            )
                            changed_q2 = True
                        break  # Convert ONLY the active stage; leave finished & locked stages untouched
                if changed_q2:
                    clx_q2["main_stages"] = ms_q2
            if changed_q2:
                saved_q2 = db.upsert_quest_dossier(session_id, qid_q2, climax_spec=clx_q2, conn=conn)
                if saved_q2:
                    db.sync_quest_projection_from_dossier(session_id, qid_q2, dossier=saved_q2, conn=conn)

    for qid_bg in qids_for_bg_opt_polish:
        try:
            schedule_background_optional_repair(session_id, qid_bg)
        except Exception:
            pass

    return True


def _heal_story_dossier_atomic(session_id: int, dos: dict, spine: dict, rename_map: dict, needs_splice: bool, conn=None):
    from mechanics.narrative.scene.dossier_compiler import (
        build_spliced_mid_stage,
        format_short_venue_display,
        get_protected_quest_cast_names,
    )
    from mechanics.narrative.quests.campaign_spine import _PLACEHOLDER_ACTOR_RE
    qid = str(dos["quest_id"])
    climax = dict(dos.get("climax_spec") or {})
    leads = [dict(l) for l in (dos.get("leads_graph") or [])]
    cast = dict(dos.get("cast_bindings") or {})
    main_stages = [dict(s) for s in (climax.get("main_stages") or [])]

    # 1. Hot-swap protected or placeholder target
    protected_low = get_protected_quest_cast_names(session_id)
    cur_tgt = str(climax.get("true_culprit") or climax.get("target_npc") or dos.get("target_npc") or "")
    if cur_tgt.lower() in protected_low or _PLACEHOLDER_ACTOR_RE.search(cur_tgt):
        cur_ch = int(dos.get("chapter") or 1)
        feat_lt = (spine.get("chapters_blueprint") or {}).get(str(cur_ch), {}).get("featured_lieutenant")
        lt_name = str(feat_lt.get("name") if isinstance(feat_lt, dict) else (feat_lt or ""))
        if not lt_name or lt_name.lower() in protected_low or _PLACEHOLDER_ACTOR_RE.search(lt_name):
            active_lts = [lt for lt in (spine.get("lieutenants_roster") or []) if lt.get("status") == "active" and lt.get("name") and lt["name"].lower() not in protected_low and not _PLACEHOLDER_ACTOR_RE.search(lt["name"])]
            lt_name = active_lts[0]["name"] if active_lts else "Hostile Commander"
        climax["true_culprit"] = lt_name
        climax["target_npc"] = lt_name
        dos["target_npc"] = lt_name
        if "target" in cast and isinstance(cast["target"], dict):
            cast["target"]["name"] = lt_name

    # Apply rename_map to cast
    for r_k, r_v in cast.items():
        if isinstance(r_v, dict) and r_v.get("name") in rename_map:
            r_v["name"] = rename_map[r_v["name"]]

    # 2. Smart Splice (D1): Insert missing stages so Story Quests always have 3 main stages
    if needs_splice and len(main_stages) < 3:
        st1 = dict(main_stages[0]) if main_stages else {"stage_index": 1, "status": "active", "completed": False}
        st1["is_climax_stage"] = False
        if len(main_stages) >= 2:
            old_climax = dict(main_stages[1])
        else:
            old_climax = {
                "stage_index": 3,
                "stage_label": f"Confront {climax.get('true_culprit', 'the Mastermind')}",
                "target_location": str(climax.get("location") or ""),
                "target_npc": str(climax.get("true_culprit") or ""),
                "completion_trigger": "combat",
                "status": "locked",
                "completed": False,
                "is_climax_stage": True,
            }
        st1_done = bool(st1.get("completed") or str(st1.get("status") or "") in ("completed", "bypassed"))
        climax_loc = str(old_climax.get("target_location") or climax.get("location") or "")
        st1_loc = str(st1.get("target_location") or "")
        sess_heal = db.get_session(session_id) or {}
        eff_lang_heal = normalize_quest_locale(sess_heal.get("narration_language") or sess_heal.get("language") or "en")
        new_st2 = build_spliced_mid_stage(
            session_id,
            st1_loc=st1_loc,
            climax_loc=climax_loc,
            leads=leads,
            st1_done=st1_done,
            lang=eff_lang_heal,
        )

        def _clear_future_waypoints(c_db) -> None:
            c_db.execute("DELETE FROM quest_waypoints WHERE session_id=? AND quest_id=? AND sub_obj_id=0 AND stage_index >= 2", (session_id, qid))

        if conn is not None:
            _clear_future_waypoints(conn)
        else:
            with db.UnitOfWork() as uow_c:
                _clear_future_waypoints(uow_c)

        old_climax["stage_index"] = 3
        old_climax["status"] = "locked"
        old_climax["completed"] = False
        if old_climax.get("target_npc") and cur_tgt in rename_map:
            old_climax["target_npc"] = rename_map[cur_tgt]
        elif old_climax.get("target_npc") and old_climax["target_npc"].lower() in protected_low:
            old_climax["target_npc"] = climax.get("true_culprit")
        climax["main_stages"] = [st1, new_st2, old_climax]
        climax["main_stage_count"] = 3
        if str(climax.get("gate_type") or "").lower() == "secret":
            climax["is_unlocked"] = False

    # 3. Repair Optionals that leaked climax_loc
    climax_loc = str(climax.get("location") or "")
    climax_short = format_short_venue_display(climax_loc)
    for ld in leads:
        lead_loc = str(ld.get("target_location") or "")
        if lead_loc == climax_loc or not lead_loc:
            lead_loc = str(ld.get("lead_loc") or "District Forward Post")
            if lead_loc == climax_loc:
                lead_loc = "District Forward Post"
            ld["target_location"] = lead_loc
        lead_short = format_short_venue_display(lead_loc)
        for k in ("title", "label"):
            if k in ld and ld[k]:
                t = str(ld[k])
                if climax_loc and climax_loc in t:
                    t = t.replace(climax_loc, lead_short)
                if climax_short and climax_short in t:
                    t = t.replace(climax_short, lead_short)
                ld[k] = t

    saved = db.upsert_quest_dossier(session_id, qid, climax_spec=climax, leads_graph=leads, cast_bindings=cast, conn=conn)
    if saved:
        db.sync_quest_projection_from_dossier(session_id, qid, dossier=saved, conn=conn)


async def enrich_dossier_with_utility_llm(
    session_id: int,
    quest_id: str,
    dossier: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Retired 6s utility-LLM dossier pass (replaced by 30s background ChapterPlan pre-generation).
    Preserved as an instantaneous deterministic passthrough for legacy callers and `game_engine` exports.
    """
    return dossier or (await adb(db.get_quest_dossier, session_id, quest_id)) or {}


def accept_bounty_contract(
    session_id: int,
    quest_id: str,
    user_id: Optional[int] = None,
    haggle_advance: bool = False,
    turn_number: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Stage-1 -> Stage-2 Bounty Transition (`Available -> Active`, `pitch -> compiled`):
    - Enforces 3-bounty cap & Anomalous faction eligibility.
    - Compiles full hidden `QuestDossier` deterministically (`<20ms`).
    - Spawns tangible locked MacGuffin hook if applicable & syncs waypoints.
    - Optionally resolves upfront `CHA` Gold advance (`haggle_advance=True`).
    """
    sess = db.get_session(session_id) or {"id": session_id}
    scen_key = str(sess.get("scenario") or "fantasy")
    eff_uid = int(user_id) if user_id is not None else int(sess.get("host_user_id") or 0)

    from mechanics.narrative.quests.prologue_compiler import is_bounty_board_locked_for_prologue

    if is_bounty_board_locked_for_prologue(sess):
        lock_settings = (db.get_settings(eff_uid) or {}) if eff_uid else {}
        lock_lang = normalize_quest_locale(
            lock_settings.get("ui_language")
            or lock_settings.get("language")
            or sess.get("ui_language")
            or sess.get("narration_language")
            or sess.get("language")
            or "en"
        )
        return {
            "success": False,
            "status_code": 400,
            "reason": localization.get_quest_ui_label("bounty_board_locked_prologue", language=lock_lang),
        }

    quest = db.get_quest_by_id(session_id, quest_id)
    if not quest:
        return {"success": False, "status_code": 404, "reason": "Bounty contract not found."}
    if quest.get("status") not in ("Available", "Active"):
        return {"success": False, "status_code": 400, "reason": "Contract is no longer available."}

    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        elig = evaluate_anomalous_bounty_eligibility(session_id, eff_uid or None, quest)
        if not elig.get("allowed", True):
            return {
                "success": False,
                "status_code": 400,
                "reason": elig.get("reason") or "Faction rules prohibit accepting this bounty.",
            }

    from game_engine.quests.quest_engine import can_accept_side_bounty
    from mechanics.narrative.quests.spirit_court_bounties import (
        can_accept_spirit_court_commission,
        is_spirit_court_quest,
    )
    if quest.get("status") == "Available":
        if is_spirit_court_quest(quest):
            sc_ok, sc_reason = can_accept_spirit_court_commission(session_id, quest)
            if not sc_ok:
                return {"success": False, "status_code": 400, "reason": sc_reason}
        elif not can_accept_side_bounty(session_id, quest):
            from mechanics.narrative.quests.festival_bounties import is_festival_bounty_quest

            max_msg = (
                "Maximum 2 active festival bounties reached! Complete or abandon one first."
                if is_festival_bounty_quest(quest)
                else "Maximum 3 active side bounties reached! Complete or abandon one first."
            )
            return {
                "success": False,
                "status_code": 400,
                "reason": max_msg,
            }

    was_pitch = str(quest.get("dossier_stage") or "") == "pitch"
    eff_turn = int(turn_number if turn_number is not None else db.infer_session_turn(sess))
    cur_ch = int(db.get_session_chapter(session_id) or 1)

    db.update_quest_status(session_id, quest_id, "Active")

    q_notes = str(quest.get("quest_notes") or "")
    if "dossier_revealed:0" in q_notes:
        from mechanics.narrative.quests.bounty import parse_anomalous_quest_board_source
        from mechanics.social.factions.factions_engine import get_anomalous_faction_state
        from mechanics.world.events.anomalous import reveal_anomaly_dossier

        board_src = str(parse_anomalous_quest_board_source(quest, session_id=session_id) or "").strip().lower()
        fac_st = get_anomalous_faction_state(session_id, user_id=eff_uid)
        if (
            str(fac_st.get("faction_archetype_key") or "").strip().lower() == "clandestine_faction"
            and board_src in ("clandestine_faction", "freelance_app")
        ):
            reveal_anomaly_dossier(session_id, quest_id=quest_id)
            refreshed_q = db.get_quest_by_id(session_id, quest_id)
            if isinstance(refreshed_q, dict):
                quest = refreshed_q

    fam_tier = infer_quest_family_tier(
        quest_id=quest_id,
        quest_type=str(quest.get("quest_type") or ""),
        is_story_quest=bool(quest.get("is_story_quest")),
        quest_notes=str(quest.get("quest_notes") or ""),
    )
    dossier = compile_quest_dossier(
        session_id=session_id,
        quest_id=quest_id,
        tag_or_archetype=str(quest.get("engine") or quest.get("quest_type") or quest.get("blueprint_id") or "Investigation"),
        title=str(quest.get("title") or ""),
        objective=str(quest.get("objective") or ""),
        family_tier=fam_tier,
        chapter=cur_ch,
        turn_number=eff_turn,
        client_npc=str(quest.get("client_npc") or ""),
        preferred_location=str(quest.get("client_location") or sess.get("current_location") or ""),
        required_item=str(quest.get("required_item") or ""),
        reward_gold=int(quest.get("reward_gold") or 50),
        scen_key=scen_key,
        lang=str(sess.get("narration_language") or sess.get("language") or "en"),
    )

    sync_waypoints_from_dossier(session_id, quest_id, dossier, force_replace=False)

    advance_result: Optional[Dict[str, Any]] = None
    if haggle_advance and eff_uid:
        econ = dict(dossier.get("contract_economy") or {})
        if not econ.get("advance_taken"):
            char = db.get_character(eff_uid) or {}
            cha_val = int(char.get("cha", 5) or 5)
            chk = skill_check.resolve_check(stat_name="CHA", stat_value=cha_val, requirement=6)
            if chk.succeeded:
                base_gold = int(econ.get("base_gold") or quest.get("reward_gold") or 50)
                adv_gold = max(10, int(round(base_gold * (0.35 if chk.tier == "crit_success" else 0.25))))
                db.apply_hp_mp_delta(eff_uid, gold_delta=adv_gold)
                econ["advance_taken"] = True
                econ["upfront_advance_gold"] = adv_gold
                t_rules = build_turn_in_rules(
                    engine=str(dossier.get("engine") or "MYSTERY_CASE"),
                    has_physical_macguffin=bool((dossier.get("tangible_item") or {}).get("has_item")),
                    requires_prisoner_handoff=bool((dossier.get("turn_in_rules") or {}).get("requires_prisoner_handoff")),
                    twist_spec=dossier.get("twist_spec"),
                    advance_haggled=True,
                )
                dossier = db.upsert_quest_dossier(
                    session_id,
                    quest_id,
                    contract_economy=econ,
                    turn_in_rules=t_rules,
                    engaged_flag=1,
                ) or dossier
                advance_result = {
                    "succeeded": True,
                    "advance_gold": adv_gold,
                    "tier": chk.tier,
                    "roll": chk.roll,
                    "chance": chk.chance,
                }
            else:
                advance_result = {
                    "succeeded": False,
                    "advance_gold": 0,
                    "tier": chk.tier,
                    "roll": chk.roll,
                    "chance": chk.chance,
                }

    if is_spirit_court_quest(quest):
        try:
            from mechanics.narrative.quests.spirit_court_bounties import record_spirit_court_commission_accepted
            record_spirit_court_commission_accepted(session_id, quest_id, turn_number=eff_turn)
        except Exception as _spc_exc:
            logger.warning("Failed to record accepted spirit commission %s for session %s: %s", quest_id, session_id, _spc_exc)

    return {
        "success": True,
        "quest_id": quest_id,
        "status": "Active",
        "dossier": dossier,
        "advance_result": advance_result,
        "message": f"Accepted contract: {quest.get('title', 'Bounty')}!",
    }


async def accept_bounty_contract_async(
    session_id: int,
    quest_id: str,
    user_id: Optional[int] = None,
    haggle_advance: bool = False,
    enrich_llm: bool = False,
) -> Dict[str, Any]:
    """Async lock-safe Stage-2 bounty compiler for REST/WebSocket adapters."""
    from mechanics.system.concurrency import distributed_adventure_lock

    eff_uid = user_id if (user_id and user_id > 0) else None
    async with distributed_adventure_lock(eff_uid, session_id):
        res = await adb(
            accept_bounty_contract,
            session_id,
            quest_id,
            user_id,
            haggle_advance,
            None,
        )
    if res.get("success"):
        dos_b = res.get("dossier") or {}
        from mechanics.narrative.quests.chapter_plan import (
            apply_chapter_plan_to_dossier,
            compile_or_apply_eager_quest_plan,
            is_full_arc_blueprint_eligible,
        )

        if is_full_arc_blueprint_eligible(
            str(dos_b.get("family_tier") or ""),
            str(dos_b.get("engine") or ""),
            quest_id,
        ):
            plan_b = await compile_or_apply_eager_quest_plan(
                session_id,
                quest_id,
                timeout_seconds=18.0,
                dossier=dos_b,
                defer_apply=True,
            )
            if plan_b:
                async with distributed_adventure_lock(eff_uid, session_id):
                    updated_dos = await adb(apply_chapter_plan_to_dossier, session_id, quest_id, plan_b)
                    if updated_dos:
                        res["dossier"] = updated_dos
                    refreshed_q = await adb(db.get_quest_by_id, session_id, quest_id)
                    if refreshed_q:
                        res["quest"] = refreshed_q
    return res


def forfeit_side_bounty(
    session_id: int,
    quest_id: str,
    party_user_ids: Optional[List[int]] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Abandons/forfeits an active side bounty with Commitment Point-of-No-Return & Host Guard:
    - Co-op Host Guard: only `host_user_id` may abandon/forfeit when `mode in ('turn', 'sync')` or `len(members) > 1`.
    - Unengaged (`engaged_flag == 0`) AND `>24h` (`>1440` mins) remaining -> `-5` client affinity, `status='Abandoned'`, zero `WorldScar`.
    - Engaged (`engaged_flag == 1`) OR `<=24h` remaining -> `status='Failed'` + `apply_quest_failure_consequences` + `WorldScar`.
    """
    q = db.get_quest_by_id(session_id, quest_id)
    if not q or q.get("is_story_quest"):
        return {"success": False, "status_code": 400, "reason": "Cannot forfeit story quest"}

    q_notes = str(q.get("quest_notes") or "")
    if str(quest_id).upper().startswith("MAND-") or "mandatory_daily:1" in q_notes:
        return {"success": False, "status_code": 400, "reason": "Mandatory Daily Dispatches cannot be abandoned."}

    sess = db.get_session(session_id) or {}
    members = db.get_session_members(session_id) or []
    is_coop = str(sess.get("mode") or "solo").lower() in ("turn", "sync") or len(members) > 1
    actor_uid = user_id if user_id is not None else (party_user_ids[0] if party_user_ids and len(party_user_ids) == 1 else None)
    host_uid = sess.get("host_user_id")
    if is_coop and actor_uid is not None and host_uid is not None and int(actor_uid) != int(host_uid):
        return {
            "success": False,
            "status_code": 403,
            "reason": "Only the session host can abandon or forfeit active contracts in co-op.",
        }

    dossier = db.get_quest_dossier(session_id, quest_id)
    engaged = bool(dossier and int(dossier.get("engaged_flag") or 0) == 1)

    d_day = q.get("deadline_day")
    d_min = int(q.get("deadline_minute") or 0)
    if d_day is not None:
        cur_day, cur_min, _ = db.get_session_time(session_id)
        mins_remaining = (int(d_day) - int(cur_day)) * 1440 + (d_min - int(cur_min))
    else:
        mins_remaining = 999999

    eff_turn = db.infer_session_turn(sess)
    prev_status = str(q.get("status") or "Active")

    if not engaged and mins_remaining > 1440:
        now = time.time()
        with db.get_conn() as conn:
            conn.execute(
                "UPDATE quests SET status='Abandoned', updated_at=? WHERE session_id=? AND quest_id=?",
                (now, session_id, quest_id),
            )
            conn.execute(
                "UPDATE quest_waypoints SET status='abandoned', updated_at=? WHERE session_id=? AND quest_id=?",
                (now, session_id, quest_id),
            )
        if dossier:
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Abandoned")
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", dossier.get("outcome_tier", ""), "abandoned")
            db.upsert_quest_dossier(session_id, quest_id, outcome_tier="abandoned")

        client_npc = q.get("client_npc") or ""
        if client_npc:
            try:
                db.update_relationship_score(session_id, client_npc, delta_score=-5)
            except Exception:
                pass
        return {
            "success": True,
            "status": "Abandoned",
            "forfeit_mode": "clean_abandon",
            "world_scar_spawned": False,
        }

    # Commitment Point-of-No-Return crossed -> Contract Failure + WorldScar!
    from game_engine.quests.quest_engine import apply_quest_failure_consequences

    uids = list(party_user_ids or ([int(actor_uid)] if actor_uid is not None else members))
    fail_res = apply_quest_failure_consequences(
        session_id,
        q,
        uids,
        reason="forfeited_after_commitment",
        session=sess,
    )
    engine = str((dossier or {}).get("engine") or q.get("engine") or "MYSTERY_CASE")
    venue = str(
        ((dossier or {}).get("climax_spec") or {}).get("location")
        or q.get("client_location")
        or sess.get("current_location")
        or "District"
    )
    scar_spec = (
        (((dossier or {}).get("outcomes_matrix") or {}).get("failure") or {}).get("world_scar")
        or render_world_scar_spec(engine=engine, venue_name=venue)
    )
    scar_ev = spawn_quest_world_scar(
        session_id=session_id,
        source_quest_id=quest_id,
        scar_spec=scar_spec,
        location_name=venue,
        turn_number=eff_turn,
    )
    if dossier:
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Failed")
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", dossier.get("outcome_tier", ""), "failure")
        db.upsert_quest_dossier(session_id, quest_id, outcome_tier="failure")

    return {
        "success": True,
        "status": "Failed",
        "forfeit_mode": "engaged_failure",
        "world_scar_spawned": True,
        "world_scar": scar_ev,
        "failure_details": fail_res,
    }


def build_universal_epilogue_choices(scen_key: str, ending_id: str = "") -> List[Dict[str, Any]]:
    if ending_id == "fallen_world":
        endless_label = "♾️ Continue in Fallen-World Resistance Mode"
    elif scenario_data.is_anomalous_incursions_scenario(scen_key):
        endless_label = "♾️ Continue in Endless Containment Mode"
    else:
        endless_label = "♾️ Continue in Endless Sandbox Mode"
    return [
        {
            "label": "🏁 Conclude Campaign (Archive Chronicle)",
            "stat": "FREE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "epilogue_conclude_campaign",
        },
        {
            "label": endless_label,
            "stat": "FREE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "epilogue_endless_mode",
        },
    ]


def evaluate_skipped_threatened_optionals(
    session_id: int,
    quest_id: str,
    dossier: Optional[Dict[str, Any]] = None,
    turn_number: Optional[int] = None,
    lang: str = "en",
) -> List[Dict[str, Any]]:
    """
    Evaluates skipped Optionals upon quest/chapter resolution:
    - Standard `aid` / `bypass` / `alternative` Optionals carry ZERO world/ally fallout when skipped.
    - Selectively flagged `role == 'threatened'` Optionals spawn targeted fallout (`WorldScar` + collateral toll).
    - Enforces **Fair Inner-Circle Jeopardy**: party/romances/family NEVER suffer off-screen permadeath;
      permanent loss triggers ONLY when an explicit on-screen rescue beat (`on_screen_triage_presented` or `failed`)
      was abandoned or failed on-screen.
    """
    dos = dossier or (db.get_quest_dossier(session_id, quest_id) if session_id and quest_id else None)
    if not dos:
        return []

    sess = db.get_session(session_id) or {}
    eff_turn = int(turn_number if turn_number is not None else db.infer_session_turn(sess))
    prev_leads = [dict(l) for l in (dos.get("leads_graph") or [])]
    leads = [dict(l) for l in prev_leads]
    is_story = str(dos.get("family_tier") or "") == "story"
    ch_num = int((dos.get("climax_spec") or {}).get("chapter") or dos.get("chapter") or db.get_session_chapter(session_id) or 1)
    fallout_events: List[Dict[str, Any]] = []
    mutated = False

    for idx, ld in enumerate(leads):
        role = str(ld.get("role") or "").strip().lower()
        st = str(ld.get("status") or "active").strip().lower()
        if role != "threatened":
            continue
        if st in ("completed", "skipped_fallout"):
            continue

        mutated = True
        was_failed_on_screen = st == "failed" or bool(ld.get("on_screen_triage_presented"))
        ld["status"] = "failed" if st == "failed" else "skipped_fallout"
        leads[idx] = ld

        venue = str(ld.get("target_location") or (dos.get("climax_spec") or {}).get("location") or sess.get("current_location") or "District")
        ally_name = str(ld.get("target_npc") or ld.get("implicated_ally_npc") or "").strip()
        is_inner_circle = bool(
            ld.get("fair_jeopardy_on_screen_only")
            or ld.get("is_inner_circle_rescue")
            or ld.get("implicated_ally_npc")
        )

        scar_tier = "peak" if (is_story and ch_num in (3, 6, 8, 9, 10)) else ("buildup" if is_story else "bounty")
        scar_spec = render_world_scar_spec(
            engine=str(dos.get("engine") or "CRISIS_DEFENSE"),
            venue_name=venue,
            lang=lang,
        )
        scar_spec["scar_tier"] = scar_tier
        scar_spec["chapter_number"] = ch_num
        scar_ev = spawn_quest_world_scar(
            session_id=session_id,
            source_quest_id=f"{quest_id}_OPT{idx + 1}",
            scar_spec=scar_spec,
            location_name=venue,
            turn_number=eff_turn,
            scar_tier=scar_tier,
        )

        inner_circle_lost = False
        if ally_name:
            if is_inner_circle:
                if was_failed_on_screen:
                    inner_circle_lost = True
                    update_campaign_ending_axes(
                        session_id,
                        collateral_delta=1,
                        inner_circle_loss=ally_name,
                        turn_number=eff_turn,
                    )
                else:
                    # Fair Jeopardy Invariant: ZERO off-screen permadeath for inner-circle allies!
                    try:
                        db.update_relationship_score(session_id, ally_name, delta_score=-10)
                    except Exception:
                        pass
                    if is_story:
                        update_campaign_ending_axes(session_id, collateral_delta=1, turn_number=eff_turn)
            else:
                try:
                    db.update_relationship_score(session_id, ally_name, delta_score=-15)
                except Exception:
                    pass
                if is_story:
                    update_campaign_ending_axes(session_id, collateral_delta=1, turn_number=eff_turn)
        elif is_story:
            update_campaign_ending_axes(session_id, collateral_delta=1, turn_number=eff_turn)

        fallout_events.append(
            {
                "optional_id": ld.get("optional_id") or ld.get("lead_id"),
                "target_npc": ally_name,
                "target_location": venue,
                "inner_circle_lost": inner_circle_lost,
                "world_scar": scar_ev,
            }
        )

    if mutated:
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "leads_graph", prev_leads, leads)
        saved = db.upsert_quest_dossier(session_id, quest_id, leads_graph=leads)
        if saved:
            db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved)

    return fallout_events


def hot_swap_dossier_entities(
    session_id: int,
    dossier: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Live Entity Continuity & Hot-Swap Patching (Option C):
    Audits cast_bindings of a prewarmed dossier against live SQLite contacts/world state.
    If a bound NPC (target, client, informant) died or became unavailable during Chapter N,
    hot-swaps them with their designated role successor or dead-drop cipher fallback
    without invalidating prewarmed stage structures or narrative flavor.
    """
    if not dossier or not isinstance(dossier, dict):
        return dossier

    qid = str(dossier.get("quest_id") or "")
    cast = dict(dossier.get("cast_bindings") or {})
    climax = dict(dossier.get("climax_spec") or {})
    leads = [dict(l) for l in (dossier.get("leads_graph") or [])]
    mutated = False

    contacts = db.get_contacts(session_id) if session_id else []
    contacts_by_name = {str(c.get("name") or "").lower(): c for c in contacts if isinstance(c, dict)}
    contacts_by_id = {int(c.get("id")): c for c in contacts if isinstance(c, dict) and c.get("id") is not None}

    spine = db.get_campaign_spine(session_id) if session_id else {}
    lts = [lt for lt in (spine.get("lieutenants_roster") or []) if isinstance(lt, dict)]
    dead_lts = {
        str(lt.get("name") or "").strip().lower()
        for lt in lts
        if str(lt.get("status") or "").lower() in ("dead", "slain", "recruited", "executed")
    }

    def _is_npc_dead_or_hostile(cid: Any, name: str) -> bool:
        n_low = str(name or "").strip().lower()
        if n_low in dead_lts:
            return True
        c = None
        if cid is not None:
            try:
                c = contacts_by_id.get(int(cid))
            except (ValueError, TypeError):
                pass
        if not c and n_low:
            c = contacts_by_name.get(n_low)
        if not c:
            return False
        b_info = c.get("basic_info") if isinstance(c.get("basic_info"), dict) else {}
        if str(c.get("status") or "").lower() == "dead" or str(b_info.get("status") or "").lower() == "dead":
            return True
        if c.get("is_alive") is False or b_info.get("is_alive") is False:
            return True
        if c.get("health") is not None and int(c.get("health", 1) or 0) <= 0:
            return True
        return False

    # 1. Target hot-swap
    tgt = dict(cast.get("target") or {})
    tgt_name = str(tgt.get("name") or climax.get("target_npc") or "")
    tgt_cid = tgt.get("contact_id")
    if tgt_name and _is_npc_dead_or_hostile(tgt_cid, tgt_name):
        spine = db.get_campaign_spine(session_id) if session_id else {}
        lts = [lt for lt in (spine.get("lieutenants_roster") or []) if isinstance(lt, dict)]
        alive_lts = [
            str(lt.get("name"))
            for lt in lts
            if lt.get("name") and not _is_npc_dead_or_hostile(None, str(lt.get("name")))
        ]
        if alive_lts:
            succ_name = alive_lts[0]
        else:
            scen = str((db.get_session(session_id) or {}).get("scenario") or "fantasy")
            succ_name = namegen.generate_npc_name(scenario=scen)

        tgt["name"] = succ_name
        tgt["status"] = "alive"
        tgt["successor_of"] = tgt_name
        cast["target"] = tgt
        climax["target_npc"] = succ_name
        if isinstance(climax.get("boss_sheet"), dict):
            climax["boss_sheet"]["name"] = succ_name
        for ms in (climax.get("main_stages") or []):
            if isinstance(ms, dict):
                if ms.get("target_npc") == tgt_name:
                    ms["target_npc"] = succ_name
                if tgt_name in str(ms.get("label") or ""):
                    ms["label"] = str(ms["label"]).replace(tgt_name, succ_name)
        mutated = True

    # 2. Informant hot-swap
    inf = dict(cast.get("informant") or {})
    inf_name = str(inf.get("name") or "")
    inf_cid = inf.get("contact_id")
    if inf_name and _is_npc_dead_or_hostile(inf_cid, inf_name):
        inf["status"] = "dead"
        inf["fallback_on_death"] = "lootable_cipher_or_room_search"
        cast["informant"] = inf
        for l in leads:
            if l.get("informant_npc") == inf_name or inf_name in str(l.get("flavor_note") or ""):
                l["informant_npc"] = ""
                l["fallback_cipher"] = True
                l["flavor_note"] = f"Recover {inf_name}'s hidden cipher drop or encrypted field journal."
        mutated = True

    # 3. Client hot-swap
    cli = dict(cast.get("client") or {})
    cli_name = str(cli.get("name") or "")
    cli_cid = cli.get("contact_id")
    if cli_name and _is_npc_dead_or_hostile(cli_cid, cli_name):
        cli["status"] = "dead"
        cli["fallback_on_death"] = "contract_void_or_successor"
        scen = str((db.get_session(session_id) or {}).get("scenario") or "fantasy")
        succ_cli = namegen.generate_npc_name(scenario=scen)
        cli["name"] = succ_cli
        cli["successor_of"] = cli_name
        cast["client"] = cli
        mutated = True

    if mutated and qid:
        dossier["cast_bindings"] = cast
        dossier["climax_spec"] = climax
        dossier["leads_graph"] = leads
        db.upsert_quest_dossier(
            session_id,
            qid,
            cast_bindings=cast,
            climax_spec=climax,
            leads_graph=leads,
        )

    return dossier


_IN_FLIGHT_PREWARMS: set[tuple[int, int]] = set()


async def prewarm_chapter_ahead(
    session_id: int,
    current_chapter: int,
    target_chapter: int,
) -> Optional[str]:
    """
    Asynchronous JIT Chapter N+1 Prewarming Worker (Option C):
    Compiles the target chapter's Storylet + QuestDossier with status_stage='prewarmed'
    during Chapter N, and asynchronously enriches it via the utility LLM.
    Guarantees 0ms chapter transition without blocking the player's current turn.
    """
    from mechanics.system.concurrency import acquire_background_session_lock

    pw_key = (int(session_id), int(target_chapter))
    if not session_id or pw_key in _IN_FLIGHT_PREWARMS:
        return None
    _IN_FLIGHT_PREWARMS.add(pw_key)
    try:
        existing = await adb(db.get_prewarmed_quest_dossier, session_id, target_chapter)
        if existing and existing.get("quest_id"):
            return str(existing["quest_id"])

        sess = await adb(db.get_session, session_id) or {"id": session_id}
        scen_key = str(sess.get("scenario") or "fantasy")
        lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
        eff_turn = db.infer_session_turn(sess)

        spine = await adb(compile_or_get_campaign_spine, session_id, scen_key=scen_key, lang=lang)
        if is_seasonal_high_school_spine(spine):
            cur_term = ((max(1, int(current_chapter)) - 1) // 3) + 1
            tgt_term = ((max(1, int(target_chapter)) - 1) // 3) + 1
            if (
                bool(sess.get("semester_arc_idle"))
                or int(current_chapter) in SEASONAL_HS_PEAK_CHAPTERS
                or tgt_term > cur_term
                or int(target_chapter) > SEASONAL_HS_MAX_CHAPTERS
            ):
                return None
        from mechanics.narrative.scene.dossier_compiler import select_deconflicted_climax_location
        cand_venue, _ = await adb(
            select_deconflicted_climax_location,
            session_id,
            "",
            family_tier="story",
            objective_hint=f"Chapter {target_chapter}",
            scen_key=scen_key,
        )
        storylet = await adb(select_chapter_storylet, session_id, target_chapter, spine=spine, lang=lang, venue_name=cand_venue)
        ch_bp = (spine.get("chapters_blueprint") or {}).get(str(target_chapter)) or {}

        pre_sq_id = f"SQ-PRE-{uuid.uuid4().hex[:8].upper()}"
        pre_title = sanitize_dossier_prose(str(storylet.get("title") or ch_bp.get("title_template") or f"Chapter #{target_chapter}"))
        pre_engine = str(storylet.get("engine") or ch_bp.get("engine") or "MYSTERY_CASE")
        pre_obj = sanitize_dossier_prose(
            str(storylet.get("objective") or ch_bp.get("pacing_directive") or "A new chapter unfolds...")
        )

        feat_lt = str(storylet.get("featured_lieutenant") or ch_bp.get("featured_lieutenant") or "")
        mm_name = str((spine.get("mastermind_profile") or {}).get("name") or "")
        target_for_ch = mm_name if target_chapter == 10 else feat_lt

        # Serialize initial prewarm write against active turns / parallel prewarms
        async with acquire_background_session_lock(session_id) as locked:
            if not locked:
                return None
            sess_live = await adb(db.get_session, session_id)
            if not sess_live or str(sess_live.get("status") or "active").strip().lower() != "active":
                return None
            existing_now = await adb(db.get_prewarmed_quest_dossier, session_id, target_chapter)
            if existing_now and existing_now.get("quest_id"):
                return str(existing_now["quest_id"])
            live_phase = str(sess_live.get("campaign_phase") or "chapter_active").strip().lower()
            live_bridge = sess_live.get("chapter_bridge") if isinstance(sess_live.get("chapter_bridge"), dict) else {}
            live_chapter = int(await adb(db.get_session_chapter, session_id) or 1)
            allow_prologue_ch1 = int(target_chapter) == 1 and (
                live_phase == "prologue"
                or (live_phase == "chapter_aftermath" and bool(live_bridge.get("is_from_prologue")))
            )
            if not allow_prologue_ch1 and live_chapter >= int(target_chapter):
                return None
            pre_dossier = await adb(
                compile_quest_dossier,
                session_id=session_id,
                quest_id=pre_sq_id,
                tag_or_archetype=pre_engine,
                title=pre_title,
                objective=pre_obj,
                family_tier="story",
                chapter=target_chapter,
                turn_number=eff_turn,
                target_npc=target_for_ch,
                preferred_location=cand_venue,
                reward_gold=60 + (target_chapter * 10),
                scen_key=scen_key,
                lang=lang,
                status_stage="prewarmed",
            )

        # Write strict validated AI ChapterPlan with 30s timeout & 1 repair retry (unlocked during LLM call)
        try:
            from mechanics.narrative.quests.chapter_plan import (
                apply_chapter_plan_to_dossier,
                generate_chapter_plan_with_resilience,
            )
            plan = await generate_chapter_plan_with_resilience(session_id, pre_sq_id, pre_dossier, timeout_seconds=30.0)
            if plan:
                async with acquire_background_session_lock(session_id) as locked_apply:
                    if locked_apply:
                        sess_apply = await adb(db.get_session, session_id)
                        if not sess_apply or str(sess_apply.get("status") or "active").strip().lower() != "active":
                            return None
                        cur = await adb(db.get_quest_dossier, session_id, pre_sq_id)
                        if cur and str(cur.get("status_stage") or "") == "prewarmed":
                            await adb(apply_chapter_plan_to_dossier, session_id, pre_sq_id, plan)
        except Exception as _plan_err:
            logger.debug("Prewarmed chapter AI ChapterPlan skipped (non-fatal): %s", _plan_err)

        return pre_sq_id
    except Exception as exc:
        logger.warning("prewarm_chapter_ahead failed (non-fatal): %s", exc)
        return None
    finally:
        _IN_FLIGHT_PREWARMS.discard(pw_key)


_STUDENT_GRADES_ORDER: Tuple[str, ...] = ("Freshman", "Sophomore", "Junior", "Senior")
_GRADE_PROMOTION_MAP: Dict[str, str] = {
    "Freshman": "Sophomore",
    "Sophomore": "Junior",
    "Junior": "Senior",
}

# Optional Task 15 hook registries (`clear_year_campus_scars`, `draw_semester_arcs`).
_summer_scar_cleanup_hook: Optional[Callable[..., Any]] = None
_semester_arc_draw_hook: Optional[Callable[..., Any]] = None


def register_summer_scar_cleanup_hook(hook: Optional[Callable[..., Any]]) -> None:
    """Register or clear the optional Summer campus WorldScar cleanup hook used on NG+ rollover."""
    global _summer_scar_cleanup_hook
    _summer_scar_cleanup_hook = hook


def register_semester_arc_draw_hook(hook: Optional[Callable[..., Any]]) -> None:
    """Register or clear the optional Year 2+ semester-arc draw hook used on NG+ rollover."""
    global _semester_arc_draw_hook
    _semester_arc_draw_hook = hook


def _resolve_semester_arcs_callable(
    attr_name: str,
    registered: Optional[Callable[..., Any]],
) -> Optional[Callable[..., Any]]:
    if callable(registered):
        return registered
    mod = sys.modules.get("mechanics.academics.semester_arcs")
    if mod is None and importlib.util.find_spec("mechanics.academics.semester_arcs") is not None:
        mod = importlib.import_module("mechanics.academics.semester_arcs")
    if mod is not None:
        candidate = getattr(mod, attr_name, None)
        if callable(candidate):
            return candidate
    return None


def _invoke_hook_filtered(
    hook: Callable[..., Any],
    session_id: int,
    candidate_kwargs: Dict[str, Any],
) -> Any:
    sig = inspect.signature(hook)
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    filtered = (
        candidate_kwargs
        if has_var_kw
        else {k: v for k, v in candidate_kwargs.items() if k in sig.parameters}
    )
    return hook(int(session_id), **filtered)


def _parse_json_dict(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _parse_json_list(raw: Any) -> List[Any]:
    if isinstance(raw, (list, tuple)):
        return list(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return []


def _classify_grade_tier(letter: str) -> str:
    norm = str(letter or "F").strip().upper()
    if norm in ("S", "A"):
        return "S/A"
    if norm in ("B", "C"):
        return "B/C"
    if norm == "D":
        return "D"
    return "F"


def _resolve_primary_academic_student(
    session_id: int,
    sess: Mapping[str, Any],
    conn: Optional[Any] = None,
) -> Tuple[str, Optional[int], Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    all_students = db.list_academic_students(session_id, conn=conn)
    raw_host = sess.get("host_user_id")
    host_uid: Optional[int] = int(raw_host) if raw_host is not None else None
    stu: Optional[Dict[str, Any]] = None
    if host_uid is not None:
        target_key = f"player:{host_uid}"
        stu = next((s for s in all_students if str(s.get("actor_key") or "") == target_key), None)
    if stu is None and all_students:
        stu = all_students[0]
    if stu is not None:
        lead_key = str(stu.get("actor_key") or f"player:{host_uid or 1}")
        if stu.get("user_id") is not None:
            host_uid = int(stu["user_id"])
    else:
        lead_key = f"player:{host_uid if host_uid is not None else 1}"
    return lead_key, host_uid, stu, all_students


def _resolve_session_student_grade(
    session_id: int,
    sess: Mapping[str, Any],
    user_id: Optional[int],
) -> str:
    from mechanics.characters.rosters.origin_mode import normalize_student_grade

    raw_sess_grade = str(sess.get("student_grade") or "").strip()
    if raw_sess_grade:
        return normalize_student_grade(raw_sess_grade)

    if user_id is not None:
        char = db.get_character(int(user_id), session_id=session_id)
        if isinstance(char, Mapping):
            direct = str(char.get("student_grade") or "").strip()
            if direct:
                return normalize_student_grade(direct)
            app = _parse_json_dict(char.get("appearance"))
            if not app:
                app = _parse_json_dict(char.get("appearance_json"))
            app_grade = str(app.get("student_grade") or "").strip()
            if app_grade:
                return normalize_student_grade(app_grade)

    return "Freshman"


def _resolve_final_grade_and_rank(
    session_id: int,
    lead_actor_key: str,
    stu: Optional[Mapping[str, Any]],
    conn: Optional[Any] = None,
) -> Tuple[Optional[float], str, str, Optional[int], bool]:
    from mechanics.academics.grading import compute_year_final_grade, score_to_letter

    raw_score = (stu or {}).get("final_grade_score")
    grade_score: Optional[float] = float(raw_score) if raw_score is not None else None
    grade_letter = str((stu or {}).get("final_grade_letter") or "").strip().upper()
    if not grade_letter:
        if grade_score is not None:
            grade_letter = score_to_letter(grade_score)
        else:
            term_scores = _parse_json_dict((stu or {}).get("term_scores_json"))
            if term_scores:
                calc = compute_year_final_grade(term_scores)
                grade_score = float(calc["final_grade_score"])
                grade_letter = str(calc["grade_letter"])
            else:
                grade_letter = "F"

    raw_rank = (stu or {}).get("final_rank")
    final_rank: Optional[int] = int(raw_rank) if raw_rank is not None else None
    if final_rank is None:
        ranks = db.list_academic_ranks(session_id, conn=conn)
        r_row = next((r for r in ranks if str(r.get("actor_key") or "") == lead_actor_key), None)
        if r_row and int(r_row.get("current_rank") or 0) > 0:
            final_rank = int(r_row["current_rank"])

    grade_tier = _classify_grade_tier(grade_letter)
    passed = grade_letter != "F"
    return grade_score, grade_letter, grade_tier, final_rank, passed


def _all_students_completed_finals(session_id: int) -> bool:
    students = db.list_academic_students(session_id)
    if not students:
        return True
    return all(int(s.get("final_exam_completed") or 0) == 1 for s in students)


def _fallback_clear_campus_scars(
    session_id: int,
    current_day: int,
    turn_number: int,
) -> Dict[str, Any]:
    cleared: List[str] = []
    events = db.get_world_events(session_id, include_hidden=True, statuses=("active",)) or []
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        ev_key = str(ev.get("event_key") or "").strip()
        if not ev_key:
            continue
        meta = _parse_json_dict(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
        is_campus = (
            ev_key.lower().startswith("hs_scar_")
            or bool(meta.get("is_campus_scar"))
            or str(meta.get("scar_scope") or "").strip().lower() == "campus"
        )
        if not is_campus:
            continue
        ok = db.resolve_world_event(
            session_id,
            ev_key,
            "expired",
            current_day=max(1, int(current_day)),
            current_minute=480,
            turn_number=int(turn_number),
            aftermath_hours=0,
        )
        if ok:
            cleared.append(ev_key)
    return {"cleared_scars": cleared, "fallback": True}


def trigger_graduation_or_promotion_epilogue(
    session_id: int,
    turn_number: int,
) -> Dict[str, Any]:
    """
    Triggers the grade-aware Direct Epilogue (`epilogue_ch11`) or enforces AHS Case A/B sync:
    - Seniors & standard HS -> `epilogue_frame == "graduation"`.
    - AHS Freshman/Sophomore/Junior (defaulting missing `student_grade` from char or `"Freshman"`)
      -> `epilogue_frame == "promotion"`.
    - AHS Case A (Term 4 finals finished before Anomaly defeated): sets `permanent_school_break = 1`,
      locks final grade/rank, and waits until the Anomaly climax unifies the epilogue.
    - AHS Case B (Anomaly defeated before Finals): defers `epilogue_ch11` / `epilogue_ready = True`
      / Chronicle Tapestry until `final_exam_completed == 1`.
    """
    sid = int(session_id or 0)
    t_num = int(turn_number or 0)
    if sid <= 0:
        return {"ok": False, "triggered": False, "reason": "invalid_session"}

    sess = db.get_session(sid) or {"id": sid}
    scen_key = str(sess.get("scenario") or "high_school_drama")
    lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
    acad_state = db.get_academic_state(sid)
    if not acad_state or int(acad_state.get("is_active", 0) or 0) == 0:
        return {"ok": False, "triggered": False, "reason": "academic_inactive"}

    is_standard_hs = scenario_data.is_preset_high_school_session(scen_key)
    is_ahs = scenario_data.is_anomalous_high_school_scenario(scen_key)
    lead_akey, host_uid, stu, _ = _resolve_primary_academic_student(sid, sess)
    student_grade = _resolve_session_student_grade(sid, sess, host_uid)
    epilogue_frame = "graduation" if (is_standard_hs or student_grade == "Senior") else "promotion"

    grade_score, grade_letter, grade_tier, final_rank, passed = _resolve_final_grade_and_rank(
        sid, lead_akey, stu
    )
    finals_done = _all_students_completed_finals(sid)
    anomaly_defeated = int(acad_state.get("anomaly_defeated") or 0) == 1

    # Case B guard: Anomaly defeated (or standard HS) but finals not yet completed
    if not finals_done:
        return {
            "ok": True,
            "triggered": False,
            "case": "B_anomaly_before_finals" if (is_ahs and anomaly_defeated) else "awaiting_finals",
            "deferred_for_finals": True,
            "epilogue_ready": False,
            "epilogue_frame": epilogue_frame,
            "student_grade": student_grade,
            "grade_letter": grade_letter,
            "grade_score": grade_score,
            "grade_tier": grade_tier,
            "final_rank": final_rank,
            "passed": passed,
            "directive": (
                "[FINAL EXAMS PENDING]: The academic year's epilogue awaits completion of Term 4 final exams."
            ),
        }

    # Case A: AHS Term 4 Finals finished BEFORE Anomaly climax -> lock break & wait for climax
    if is_ahs and not anomaly_defeated:
        cur_school_year = int(acad_state.get("school_year_number") or 1)
        updated_state = db.upsert_academic_state(
            sid,
            permanent_school_break=1,
            updated_turn=t_num,
        )
        db.update_session(
            sid,
            extra={
                "finals_locked_before_anomaly": True,
                "epilogue_ready": False,
                "epilogue_frame": epilogue_frame,
                "epilogue_grade_letter": grade_letter,
                "epilogue_grade_tier": grade_tier,
            },
        )
        existing_term4_events = db.list_academic_events(sid, term=4)
        has_locked_break_ev = any(
            str(ev.get("event_type") or "") == "finals_locked_break"
            and int(_parse_json_dict(ev.get("metadata_json")).get("school_year_number") or 1) == cur_school_year
            for ev in existing_term4_events
        )
        if not has_locked_break_ev:
            db.append_academic_event(
                sid,
                lead_akey,
                4,
                int(sess.get("current_day") or acad_state.get("today_day") or 1),
                0,
                "finals_locked_break",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "school_year_number": cur_school_year,
                    "epilogue_frame": epilogue_frame,
                    "student_grade": student_grade,
                    "grade_letter": grade_letter,
                    "grade_score": grade_score,
                    "grade_tier": grade_tier,
                    "final_rank": final_rank,
                    "state_snapshot": updated_state,
                    "student_snapshot": stu,
                },
                turn_number=t_num,
            )
        return {
            "ok": True,
            "triggered": False,
            "case": "A_finals_before_anomaly",
            "deferred_for_anomaly": True,
            "permanent_school_break": True,
            "epilogue_ready": False,
            "epilogue_frame": epilogue_frame,
            "student_grade": student_grade,
            "grade_letter": grade_letter,
            "grade_score": grade_score,
            "grade_tier": grade_tier,
            "final_rank": final_rank,
            "passed": passed,
            "directive": sanitize_dossier_prose(
                f"[TERM 4 FINALS LOCKED — {epilogue_frame.upper()} PENDING]: "
                f"Classes conclude for the year and your final standing (Grade {grade_letter}) is sealed. "
                "The anomaly remains unresolved; continue until its climax unifies the epilogue."
            ),
        }

    # Direct Epilogue (`epilogue_ch11`): standard HS after Finals, or AHS once both Finals & Anomaly are complete
    tapestry = compile_chronicle_tapestry(session_id=sid, lang=lang, turn_number=t_num)
    ending_id = str(tapestry.get("ending_id") or "")
    epilogue_choices = build_universal_epilogue_choices(scen_key, ending_id=ending_id)

    spine = compile_or_get_campaign_spine(sid, scen_key=scen_key, lang=lang)
    spine_events = list(spine.get("state_events") or [])
    spine_events.append(
        {
            "turn": t_num,
            "kind": "epilogue_status",
            "prev": spine.get("epilogue_status", "pending"),
            "next": "awaiting_choice",
        }
    )
    db.upsert_campaign_spine(
        sid,
        scen_key,
        epilogue_status="awaiting_choice",
        chronicle_tapestry=tapestry,
        state_events=spine_events,
    )
    db.set_session_chapter(sid, 11)
    db.update_session(
        sid,
        extra={
            "epilogue_ready": True,
            "epilogue_choices": epilogue_choices,
            "chronicle_tapestry": tapestry,
            "epilogue_frame": epilogue_frame,
            "epilogue_grade_letter": grade_letter,
            "epilogue_grade_tier": grade_tier,
            "epilogue_stage": "epilogue_ch11",
            "finals_locked_before_anomaly": None,
            "awaiting_final_exams": None,
        },
    )
    db.append_academic_event(
        sid,
        lead_akey,
        4,
        int(sess.get("current_day") or acad_state.get("today_day") or 1),
        0,
        "epilogue_triggered",
        points_delta=0.0,
        is_late=0,
        metadata={
            "epilogue_frame": epilogue_frame,
            "student_grade": student_grade,
            "grade_letter": grade_letter,
            "grade_score": grade_score,
            "grade_tier": grade_tier,
            "final_rank": final_rank,
            "ending_id": ending_id,
            "state_snapshot": acad_state,
            "student_snapshot": stu,
        },
        turn_number=t_num,
    )

    outcome_tag = "REPEAT YEAR" if not passed else epilogue_frame.upper()
    directive = sanitize_dossier_prose(
        f"[MANDATORY {outcome_tag} EPILOGUE — Grade {grade_letter} ({grade_tier}) / "
        f"{tapestry.get('ending_title', 'Chronicle Complete')}]: "
        "Present the 4-Slide Chronicle Tapestry and the choice between [Archive Chronicle] and [Endless Mode]."
    )
    return {
        "ok": True,
        "triggered": True,
        "case": "unified_epilogue" if is_ahs else "direct_epilogue",
        "epilogue_stage": "epilogue_ch11",
        "epilogue_ready": True,
        "epilogue_frame": epilogue_frame,
        "student_grade": student_grade,
        "grade_letter": grade_letter,
        "grade_score": grade_score,
        "grade_tier": grade_tier,
        "final_rank": final_rank,
        "passed": passed,
        "will_repeat_year": not passed,
        "ending_id": ending_id,
        "ending_title": str(tapestry.get("ending_title") or ""),
        "world_outcome_x_grade": f"{ending_id}:{grade_tier}",
        "epilogue_choices": epilogue_choices,
        "chronicle_tapestry": tapestry,
        "directive": directive,
    }


def start_ng_plus_school_year(
    session_id: int,
    turn_number: int,
) -> Dict[str, Any]:
    """
    NG+ School Year Rollover invoked from `resolve_epilogue_choice()` on Endless Mode:
    - Passed Senior / standard HS -> sets `permanent_school_break = 1` (transcript frozen).
    - Passed Freshman/Sophomore/Junior OR failed `F` (any grade) -> increments `school_year_number`,
      promotes `student_grade` by +1 on pass (keeps grade on `F`), appends snapshot to `past_years_json`,
      resets `current_term = 1` anchored to Autumn Day 1, retains exact same 16 homeroom classmates
      (scores reset to baseline, `status = 'active'`), clears prior campus `WorldScar`s via hook (with
      fallback resolution), resets student term flags, appends `year_ng_plus` ledger event, and invokes
      optional 4-plot HS arc draw hook for AHS Year 2+.
    """
    sid = int(session_id or 0)
    t_num = int(turn_number or 0)
    if sid <= 0:
        return {"ok": False, "rolled_over": False, "reason": "invalid_session"}

    sess = db.get_session(sid) or {"id": sid}
    scen_key = str(sess.get("scenario") or "high_school_drama")
    is_standard_hs = scenario_data.is_preset_high_school_session(scen_key)
    is_ahs = scenario_data.is_anomalous_high_school_scenario(scen_key)

    scar_cleanup_result: Any = None
    drawn_arcs_result: Any = None

    with db.UnitOfWork() as conn:
        acad_state = db.get_academic_state(sid, conn=conn)
        if not acad_state or int(acad_state.get("is_active", 0) or 0) == 0:
            return {"ok": False, "rolled_over": False, "reason": "academic_inactive"}

        lead_akey, host_uid, stu, all_students = _resolve_primary_academic_student(sid, sess, conn=conn)
        current_grade = _resolve_session_student_grade(sid, sess, host_uid)
        lead_score, lead_letter, grade_tier, lead_rank, passed = _resolve_final_grade_and_rank(
            sid, lead_akey, stu, conn=conn
        )
        old_year = int(acad_state.get("school_year_number") or 1)

        # Passed Senior / passed standard HS -> freeze transcript permanently
        if passed and (is_standard_hs or current_grade == "Senior"):
            updated_state = db.upsert_academic_state(
                sid,
                permanent_school_break=1,
                updated_turn=t_num,
                conn=conn,
            )
            ranks_now = db.list_academic_ranks(sid, conn=conn)
            db.append_academic_event(
                sid,
                lead_akey,
                4,
                int(sess.get("current_day") or acad_state.get("today_day") or 1),
                0,
                "transcript_frozen",
                points_delta=0.0,
                is_late=0,
                metadata={
                    "reason": "graduated_senior_or_standard_hs",
                    "school_year_number": old_year,
                    "student_grade": current_grade,
                    "final_grade_letter": lead_letter,
                    "final_grade_score": lead_score,
                    "final_rank": lead_rank,
                    "state_snapshot": updated_state,
                    "student_snapshot": stu,
                    "ranks_snapshot": ranks_now,
                },
                turn_number=t_num,
                conn=conn,
            )
            return {
                "ok": True,
                "rolled_over": False,
                "permanent_school_break": True,
                "transcript_frozen": True,
                "school_year_number": old_year,
                "student_grade": current_grade,
                "grade_letter": lead_letter,
                "grade_tier": grade_tier,
                "final_rank": lead_rank,
                "reason": "graduated_senior_or_standard_hs",
            }

        # Roll over to School Year N+1 (promotion on pass for Freshman/Sophomore/Junior, repeat on F)
        new_year = old_year + 1
        promoted = bool(passed and current_grade in _GRADE_PROMOTION_MAP)
        next_grade = _GRADE_PROMOTION_MAP[current_grade] if promoted else current_grade

        spine = db.get_campaign_spine(sid) or {}
        tapestry = spine.get("chronicle_tapestry") or {}
        ending_id = str(tapestry.get("ending_id") or "")

        past_years = _parse_json_list(acad_state.get("past_years_json"))
        prev_rolled_arcs = _parse_json_list(acad_state.get("rolled_arc_ids_json"))
        prev_arc_outcomes = _parse_json_dict(acad_state.get("arc_outcomes_json"))
        lead_term_scores = _parse_json_dict((stu or {}).get("term_scores_json"))

        year_snapshot: Dict[str, Any] = {
            "school_year_number": old_year,
            "student_grade": current_grade,
            "next_grade": next_grade,
            "promoted": promoted,
            "repeated": not passed,
            "final_grade_score": lead_score,
            "final_grade_letter": lead_letter,
            "grade_tier": grade_tier,
            "final_rank": lead_rank,
            "ending_id": ending_id,
            "epilogue_frame": "graduation" if (is_standard_hs or current_grade == "Senior") else "promotion",
            "term_scores": lead_term_scores,
            "rolled_arc_ids": prev_rolled_arcs,
            "arc_outcomes": prev_arc_outcomes,
            "students": [
                {
                    "actor_key": str(s.get("actor_key") or ""),
                    "user_id": s.get("user_id"),
                    "final_grade_score": s.get("final_grade_score"),
                    "final_grade_letter": str(s.get("final_grade_letter") or ""),
                    "final_rank": s.get("final_rank"),
                }
                for s in all_students
            ],
            "archived_turn": t_num,
        }
        past_years.append(year_snapshot)

        new_day = max(1, int(sess.get("current_day") or acad_state.get("today_day") or 1) + 1)
        cal_state = _parse_json_dict(
            sess.get("calendar_state") if sess.get("calendar_state") is not None else sess.get("calendar_state_json")
        )
        cal_state["anchor"] = {
            "anchor_day": new_day,
            "year": new_year,
            "season_index": 2,  # Autumn
            "day_of_season": 1,
        }

        updated_state = db.upsert_academic_state(
            sid,
            is_active=1,
            school_year_number=new_year,
            current_term=1,
            today_day=new_day,
            permanent_school_break=0,
            rolled_arc_ids=[],
            arc_outcomes={},
            past_years=past_years,
            updated_turn=t_num,
            conn=conn,
        )

        # Reset all student term flags (preserve actor rows)
        updated_lead_student: Optional[Dict[str, Any]] = None
        for s_row in all_students:
            s_akey = str(s_row.get("actor_key") or "")
            if not s_akey:
                continue
            s_uid = int(s_row["user_id"]) if s_row.get("user_id") is not None else None
            reset_stu = db.upsert_academic_student(
                sid,
                s_akey,
                user_id=s_uid,
                term_scores={},
                attendance_stats={},
                today_day=new_day,
                session1_status="pending",
                session2_status="pending",
                extra_effort_today=0,
                studied_today=0,
                excused_passes_used_term=0,
                study_points_term=0.0,
                final_exam_completed=0,
                final_grade_score=None,
                final_grade_letter="",
                final_rank=None,
                updated_turn=t_num,
                conn=conn,
            )
            if s_akey == lead_akey:
                updated_lead_student = reset_stu

        # Retain exact same 16 homeroom classmates (+ player row(s)), reset scores to baseline & reinstate status='active'
        existing_ranks = db.list_academic_ranks(sid, conn=conn)
        reset_ranks_in: List[Dict[str, Any]] = []
        for r in existing_ranks:
            nr = dict(r)
            baseline = 72.0 if nr.get("baseline_aptitude") is None else float(nr["baseline_aptitude"])
            nr["current_score"] = baseline
            nr["prev_rank"] = 0
            nr["status"] = "active"
            nr["updated_turn"] = t_num
            reset_ranks_in.append(nr)
        reset_ranks_in.sort(key=lambda item: (-float(item["current_score"]), str(item["actor_key"])))
        for idx, nr in enumerate(reset_ranks_in, start=1):
            nr["current_rank"] = idx
        reset_ranks = db.replace_academic_ranks(sid, reset_ranks_in, conn=conn)

        db.update_session(
            sid,
            calendar_state=cal_state,
            current_day=new_day,
            current_minute=480,
            consecutive_days_awake=0,
            extra={
                "student_grade": next_grade,
                "campaign_phase": "chapter_active",
                "chapter_bridge": None,
                "campaign_end_goals_veiled": False,
                "pending_ch1_threat_clock_delta": None,
                "epilogue_ready": False,
                "epilogue_stage": None,
                "epilogue_frame": None,
                "epilogue_grade_letter": None,
                "epilogue_grade_tier": None,
                "semester_arc_idle": None,
                "semester_arc_idle_term": None,
                "semester_arc_idle_message": None,
                "finals_locked_before_anomaly": None,
                "awaiting_final_exams": None,
            },
        )

        # Reset acad_main_<sid> back to Active (Term 1 Autumn) if present
        acad_main_qid = f"acad_main_{sid}"
        existing_acad_main = db.get_quest_by_id(sid, acad_main_qid)
        if existing_acad_main is not None:
            db.upsert_quest(
                sid,
                quest_id=acad_main_qid,
                quest_type=str(existing_acad_main.get("quest_type") or "Academic Main Quest"),
                title=str(existing_acad_main.get("title") or "Academic Year"),
                objective=str(existing_acad_main.get("objective") or "Complete all four school terms from Autumn Term 1 through the Final Exam in Term 4."),
                progress="Term 1 Autumn",
                status="Active",
                reward_xp=int(existing_acad_main.get("reward_xp") or 250),
                reward_gold=int(existing_acad_main.get("reward_gold") or 100),
                is_story_quest=int(existing_acad_main.get("is_story_quest") or 0),
                clues_required=int(existing_acad_main.get("clues_required") or 0),
                sub_objectives=[
                    {"id": 1, "label": "Term 1 Autumn", "status": "active", "completed": False},
                    {"id": 2, "label": "Term 2 Winter", "status": "pending", "completed": False},
                    {"id": 3, "label": "Term 3 Spring", "status": "pending", "completed": False},
                    {"id": 4, "label": "Term 4 Final Exam", "status": "pending", "completed": False},
                ],
            )

        # Clear prior campus WorldScars over Summer Vacation via optional hook (no swallowed ImportError)
        cleanup_hook = _resolve_semester_arcs_callable("clear_year_campus_scars", _summer_scar_cleanup_hook)
        if cleanup_hook is not None:
            scar_cleanup_result = _invoke_hook_filtered(
                cleanup_hook,
                sid,
                {"turn_number": t_num, "day_number": new_day, "school_year_number": new_year},
            )
        else:
            scar_cleanup_result = _fallback_clear_campus_scars(sid, new_day, t_num)

        # Draw & persist fresh 4-plot semester arcs for both preset High School and post-Anomaly AHS Year 2+
        if is_standard_hs or is_ahs:
            draw_hook = _resolve_semester_arcs_callable("draw_semester_arcs", _semester_arc_draw_hook)
            if draw_hook is not None:
                drawn_arcs_result = _invoke_hook_filtered(
                    draw_hook,
                    sid,
                    {
                        "school_year_number": new_year,
                        "year_number": new_year,
                        "year": new_year,
                        "is_ng_plus": True,
                        "turn_number": t_num,
                        "scenario_key": scen_key,
                        "prev_year_arc_ids": prev_rolled_arcs,
                    },
                )
                persisted_arcs: List[str] = []
                if isinstance(drawn_arcs_result, (list, tuple)):
                    persisted_arcs = [str(a).strip() for a in drawn_arcs_result if str(a or "").strip()]
                elif isinstance(drawn_arcs_result, Mapping):
                    raw_ids = drawn_arcs_result.get("arc_ids") or drawn_arcs_result.get("rolled_arc_ids") or []
                    if isinstance(raw_ids, (list, tuple)):
                        persisted_arcs = [str(a).strip() for a in raw_ids if str(a or "").strip()]
                if persisted_arcs:
                    updated_state = db.upsert_academic_state(
                        sid,
                        rolled_arc_ids=persisted_arcs,
                        updated_turn=t_num,
                        conn=conn,
                    )

        # Reset chapter to 1, recompile Year N+1 spine, and activate SQ-Y{new_year}-T1C1
        eff_lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
        db.set_session_chapter(sid, 1)
        compile_or_get_campaign_spine(sid, scen_key=scen_key, lang=eff_lang, force_recompile=True)
        activate_hook = _resolve_semester_arcs_callable("activate_next_semester_arc_chapter", None)
        if activate_hook is not None:
            _invoke_hook_filtered(
                activate_hook,
                sid,
                {"completed_term": 0, "turn_number": t_num},
            )
            updated_state = db.get_academic_state(sid, conn=conn) or updated_state

        db.append_academic_event(
            sid,
            lead_akey,
            1,
            new_day,
            0,
            "year_ng_plus",
            points_delta=0.0,
            is_late=0,
            metadata={
                "previous_year_number": old_year,
                "school_year_number": new_year,
                "previous_grade": current_grade,
                "student_grade": next_grade,
                "promoted": promoted,
                "repeated": not passed,
                "cleared_scars": scar_cleanup_result,
                "drawn_arcs": drawn_arcs_result,
                "state_snapshot": updated_state,
                "student_snapshot": updated_lead_student,
                "ranks_snapshot": reset_ranks,
            },
            turn_number=t_num,
            conn=conn,
        )

    return {
        "ok": True,
        "rolled_over": True,
        "permanent_school_break": False,
        "transcript_frozen": False,
        "previous_year_number": old_year,
        "school_year_number": new_year,
        "current_term": 1,
        "previous_grade": current_grade,
        "student_grade": next_grade,
        "promoted": promoted,
        "repeated": not passed,
        "current_day": new_day,
        "cleared_scars": scar_cleanup_result,
        "drawn_arcs": drawn_arcs_result,
        "ranks": reset_ranks,
    }


_post_prologue_promotion_hook: Optional[Callable[..., Any]] = None


def register_post_prologue_promotion_hook(hook: Optional[Callable[..., Any]]) -> None:
    """Register or clear the optional post-Prologue-to-Chapter-1 promotion hook."""
    global _post_prologue_promotion_hook
    _post_prologue_promotion_hook = hook


def get_post_prologue_promotion_hook() -> Optional[Callable[..., Any]]:
    """Return the currently registered post-Prologue-to-Chapter-1 promotion hook, if any."""
    return _post_prologue_promotion_hook


def run_deferred_anomalous_watch_roll(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    **_kwargs: Any,
) -> Dict[str, Any]:
    """Default post-Prologue hook: roll deferred Anomalous Watch incursions + SMS without firing MAND-D1."""
    sess = dict(session) if isinstance(session, Mapping) else (db.get_session(session_id) or {})
    scen_key = str(sess.get("scenario") or "fantasy")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return {"ran": False, "reason": "non_anomalous"}
    cur_day = max(1, int(sess.get("current_day") or 1))
    existing_today = [
        inc
        for inc in (sess.get("daily_incursions") or sess.get("daily_breaches") or ())
        if isinstance(inc, Mapping) and int(inc.get("day", 0) or 0) == cur_day
    ]
    if existing_today:
        return {"ran": False, "reason": "already_rolled", "incursions": existing_today}
    from mechanics.world.events.anomalous import roll_daily_anomalous_incursions

    inc_res = roll_daily_anomalous_incursions(session_id, cur_day, scen_key=scen_key)
    sms_text = str(inc_res.get("broadcast_sms") or "").strip()
    if sms_text:
        try:
            db.save_phone_message(
                session_id,
                "Metropolitan Anomaly Watch",
                "npc",
                sms_text,
                intent="quest_comms",
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    return {
        "ran": True,
        "day": cur_day,
        "incursions": list(inc_res.get("incursions") or []),
        "broadcast_sms": sms_text,
    }


_CHAPTER_BRIDGE_EXTRA_KEYS: Tuple[str, ...] = (
    "campaign_phase",
    "chapter_bridge",
    "campaign_end_goals_veiled",
    "pending_ch1_threat_clock_delta",
)

_PRIVATE_ROOM_KEYWORDS: Tuple[str, ...] = (
    "bedroom",
    "suite",
    "apartment",
    "dorm room",
    "private room",
    "hotel room",
    "motel",
    "quarters",
    "alcove",
    "cabin",
    "sanctum",
    "bathroom",
    "restroom",
    "bath",
    "study",
    "office",
    "home",
    "condo",
    "penthouse",
)

_WILDERNESS_KEYWORDS: Tuple[str, ...] = (
    "wilderness",
    "forest",
    "woods",
    "ruins",
    "ruin",
    "cavern",
    "cave",
    "dungeon",
    "wasteland",
    "desert",
    "mountain",
    "swamp",
    "marsh",
    "trail",
    "ridge",
    "canyon",
    "valley",
    "outskirts",
    "field",
    "plains",
    "moor",
    "jungle",
    "tundra",
    "shoreline",
    "shore",
    "cliff",
    "catacomb",
    "crypt",
    "abyss",
)


def _read_bridge_session_field(session: Optional[Mapping[str, Any]], key: str, default: Any = None) -> Any:
    if not isinstance(session, Mapping):
        return default
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = session.get("extra")
    if isinstance(extra, Mapping) and key in extra and extra.get(key) is not None:
        return extra.get(key)
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, Mapping) and key in parsed and parsed.get(key) is not None:
                return parsed.get(key)
        except (TypeError, ValueError):
            return default
    return default


def _snapshot_bridge_session_state(sess: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    raw_bridge = _read_bridge_session_field(sess, "chapter_bridge", None)
    raw_delta = _read_bridge_session_field(sess, "pending_ch1_threat_clock_delta", None)
    pending_delta: Optional[int] = None
    if raw_delta is not None:
        try:
            pending_delta = int(raw_delta)
        except (TypeError, ValueError):
            pending_delta = None
    return {
        "campaign_phase": str(_read_bridge_session_field(sess, "campaign_phase", "chapter_active") or "chapter_active"),
        "chapter_bridge": copy.deepcopy(dict(raw_bridge)) if isinstance(raw_bridge, Mapping) else None,
        "campaign_end_goals_veiled": bool(_read_bridge_session_field(sess, "campaign_end_goals_veiled", False)),
        "pending_ch1_threat_clock_delta": pending_delta,
    }


def _append_story_feed_banner(outcome: Optional[Dict[str, Any]], banner: Dict[str, Any]) -> None:
    if not isinstance(outcome, dict) or not isinstance(banner, dict):
        return
    existing = list(outcome.get("_story_feed_banners") or [])
    key = (str(banner.get("kind") or ""), int(banner.get("chapter") or 0), str(banner.get("title") or ""))
    if any(
        (str(b.get("kind") or ""), int(b.get("chapter") or 0), str(b.get("title") or "")) == key
        for b in existing
        if isinstance(b, dict)
    ):
        return
    existing.append(dict(banner))
    outcome["_story_feed_banners"] = existing


def _extract_prologue_thread(dossier: Optional[Mapping[str, Any]], fallback: str = "") -> str:
    if isinstance(dossier, Mapping):
        climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
        parts: List[str] = []
        for st in reversed(list(climax.get("main_stages") or ())):
            if not isinstance(st, Mapping):
                continue
            bc = st.get("beat_contract") if isinstance(st.get("beat_contract"), Mapping) else {}
            reveal = sanitize_dossier_prose(str(bc.get("reveal") or ""))
            handover = sanitize_dossier_prose(str(bc.get("handover") or ""))
            if reveal:
                parts.append(reveal)
            if handover:
                parts.append(handover)
            if parts:
                break
        if parts:
            return " ".join(parts).strip()
        hook = sanitize_dossier_prose(str(climax.get("climax_fallout_hook") or ""))
        if hook:
            return hook
    return sanitize_dossier_prose(str(fallback or ""))


def _build_chapter_fallout_summary(
    *,
    is_prologue: bool,
    outcome_kind: str,
    quest_title: str,
    dossier: Optional[Mapping[str, Any]],
) -> str:
    if is_prologue:
        extracted = _extract_prologue_thread(dossier)
        if extracted:
            return extracted
        return f"The opening disturbance around {sanitize_dossier_prose(quest_title) or 'the scene'} has settled, leaving a faint lingering clue."
    if isinstance(dossier, Mapping):
        climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
        hook = sanitize_dossier_prose(str(climax.get("climax_fallout_hook") or ""))
        if hook:
            return hook
    clean_title = sanitize_dossier_prose(quest_title) or "the crisis"
    if outcome_kind == "fallen_world":
        return f"The collapse of {clean_title} leaves the realm under dark control as survivors regroup."
    if outcome_kind == "fail_forward":
        return f"The fallout from {clean_title} shifts the balance, leaving fresh scars across the district."
    return f"With {clean_title} resolved, the immediate storm passes while quieter ripples spread."


def _build_inciting_teaser(session_id: int, to_chapter: int, spine: Mapping[str, Any]) -> str:
    prewarmed = db.get_prewarmed_quest_dossier(session_id, to_chapter)
    if isinstance(prewarmed, Mapping):
        stub = prewarmed.get("pitch_stub") if isinstance(prewarmed.get("pitch_stub"), Mapping) else {}
        pitch = sanitize_dossier_prose(str(stub.get("public_pitch") or stub.get("title") or ""))
        if pitch:
            return pitch
    ch_bp = (spine.get("chapters_blueprint") or {}).get(str(to_chapter)) if isinstance(spine, Mapping) else {}
    if isinstance(ch_bp, Mapping):
        hint = sanitize_dossier_prose(str(ch_bp.get("title_template") or ch_bp.get("pacing_directive") or ""))
        if hint:
            return hint
    return "A new thread begins to stir."


def _normalize_npc_names(raw_npcs: Optional[Sequence[Any]]) -> List[str]:
    names: List[str] = []
    for item in (raw_npcs or ()):
        nm = str(item.get("name") if isinstance(item, Mapping) else item or "").strip()
        if nm and nm.lower() not in ("none", "null", "unknown") and nm not in names:
            names.append(nm)
    return names


def _resolve_inciting_hook_delivery_mode(
    session: Mapping[str, Any],
    *,
    present_npcs: Optional[Sequence[Any]] = None,
    current_location: str = "",
) -> str:
    loc_text = str(current_location or session.get("current_location") or "").strip().lower()
    node = session.get("current_world_node") if isinstance(session.get("current_world_node"), Mapping) else {}
    node_type = str(node.get("node_type") or node.get("location_category") or "").strip().lower()
    node_name = str(node.get("name") or "").strip().lower()
    combined_loc = f"{loc_text} {node_name}".strip()
    privacy_tier = str(node.get("privacy_tier") or "").strip().lower()
    is_private_node = bool(node.get("is_private")) or privacy_tier in ("private", "intimate")

    if node_type in ("wilderness", "dungeon", "ruin", "field") or any(k in combined_loc for k in _WILDERNESS_KEYWORDS):
        return "wilderness_omen"

    eff_npcs = _normalize_npc_names(present_npcs if present_npcs is not None else session.get("current_npcs"))
    if is_private_node or any(k in combined_loc for k in _PRIVATE_ROOM_KEYWORDS) or not eff_npcs:
        return "comms"

    return "present_ally"


_BRIDGE_COMMS_TEMPLATES: Dict[str, Dict[str, str]] = {
    "en": {
        "modern": "New lead on '{title}': {teaser}",
        "classic": "A sealed dispatch arrives concerning '{title}': {teaser}",
        "fallback_title": "a new matter",
        "fallback_teaser": "Word has arrived requiring your attention.",
        "sender_modern": "Dispatch",
        "sender_classic": "Guild Handler",
    },
    "pl": {
        "modern": "Nowy trop w sprawie '{title}': {teaser}",
        "classic": "Nadeszła zapieczętowana depesza w sprawie '{title}': {teaser}",
        "fallback_title": "nowa sprawa",
        "fallback_teaser": "Nadeszła wiadomość wymagająca Twojej uwagi.",
        "sender_modern": "Centrala",
        "sender_classic": "Opiekun Gildii",
    },
    "ms": {
        "modern": "Petunjuk baharu tentang '{title}': {teaser}",
        "classic": "Utusan bermeterai tiba mengenai '{title}': {teaser}",
        "fallback_title": "urusan baharu",
        "fallback_teaser": "Khabar telah tiba yang memerlukan perhatianmu.",
        "sender_modern": "Pusat Tugas",
        "sender_classic": "Pengendali Persatuan",
    },
    "de": {
        "modern": "Neue Spur zu '{title}': {teaser}",
        "classic": "Eine versiegelte Depesche trifft zu '{title}' ein: {teaser}",
        "fallback_title": "eine neue Angelegenheit",
        "fallback_teaser": "Eine Nachricht ist eingetroffen, die deine Aufmerksamkeit erfordert.",
        "sender_modern": "Zentrale",
        "sender_classic": "Gildenführer",
    },
    "zh": {
        "modern": "关于“{title}”的新线索：{teaser}",
        "classic": "一封关于“{title}”的密封急报送达：{teaser}",
        "fallback_title": "新的委托",
        "fallback_teaser": "传来需要你留意的新消息。",
        "sender_modern": "调度中心",
        "sender_classic": "公会联络官",
    },
}


def _dispatch_bridge_comms_message(
    session_id: int,
    *,
    sender_name: str,
    next_title: str,
    teaser: str,
    scen_key: str,
    lang: str = "en",
) -> Optional[str]:
    if not session_id:
        return None
    from mechanics.narrative.quests.blueprints import _scrub_comms_text
    from mechanics.system.time_engine import is_modern_setting

    eff_lang = normalize_quest_locale(lang)
    loc_pack = _BRIDGE_COMMS_TEMPLATES.get(eff_lang) or _BRIDGE_COMMS_TEMPLATES["en"]
    is_modern = is_modern_setting(scen_key) or "school" in str(scen_key or "").lower()
    channel_prefix = "📱 [SMS / DM]" if is_modern else "🦅 [Guild Courier]"
    clean_title = sanitize_dossier_prose(_scrub_comms_text(next_title)) or loc_pack["fallback_title"]
    clean_teaser = sanitize_dossier_prose(_scrub_comms_text(teaser)) or loc_pack["fallback_teaser"]
    tmpl = loc_pack["modern"] if is_modern else loc_pack["classic"]
    body = tmpl.format(title=clean_title, teaser=clean_teaser)
    default_sender = loc_pack["sender_modern"] if is_modern else loc_pack["sender_classic"]
    eff_sender = str(sender_name or default_sender).strip()
    try:
        db.save_phone_message(
            session_id=session_id,
            contact_npc_id=eff_sender,
            sender="npc",
            message=f"{channel_prefix} {body}",
            intent="quest_comms",
        )
        return f"[INCOMING QUEST COMMS - {channel_prefix}]: {body}"
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None


def record_chapter_bridge_state_event(
    session_id: int,
    turn_number: int,
    prev_state: Mapping[str, Any],
    next_state: Mapping[str, Any],
    *,
    conn: Any = None,
) -> None:
    """Append a `chapter_bridge` rollback mirror event to `campaign_spines.state_events_json`."""
    sid = int(session_id or 0)
    if sid <= 0:
        return
    event = {
        "turn": int(turn_number),
        "kind": "chapter_bridge",
        "prev": copy.deepcopy(dict(prev_state)),
        "next": copy.deepcopy(dict(next_state)),
    }
    now = time.time()

    def _run(c: Any) -> None:
        row = c.execute(
            "SELECT state_events_json FROM campaign_spines WHERE session_id = ?",
            (sid,),
        ).fetchone()
        if not row:
            return
        raw_ev = row["state_events_json"]
        try:
            events = json.loads(raw_ev or "[]") if isinstance(raw_ev, str) else list(raw_ev or [])
        except (TypeError, ValueError):
            events = []
        if not isinstance(events, list):
            events = []
        events.append(event)
        c.execute(
            "UPDATE campaign_spines SET state_events_json = ?, updated_at = ? WHERE session_id = ?",
            (json.dumps(events, default=str), now, sid),
        )

    if conn is not None:
        _run(conn)
        return
    with db.UnitOfWork() as c:
        row_chk = c.execute("SELECT 1 FROM campaign_spines WHERE session_id = ?", (sid,)).fetchone()
        if not row_chk:
            sess_meta = db.get_session_meta(sid) or {}
            compile_or_get_campaign_spine(
                sid,
                scen_key=str(sess_meta.get("scenario") or "fantasy"),
                lang=normalize_quest_locale(sess_meta.get("narration_language") or sess_meta.get("language") or "en"),
            )
        _run(c)


def _activate_chapter_quest_and_dossier(
    session_id: int,
    next_ch: int,
    *,
    spine: Mapping[str, Any],
    is_seasonal_hs: bool,
    scen_key: str,
    lang: str,
    eff_turn: int,
    prologue_thread: str = "",
    defer_chapter_plan: bool = False,
) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """Promote a prewarmed dossier for `next_ch` or compile one deterministically."""
    from mechanics.narrative.quests.chapter_plan import (
        is_full_arc_blueprint_eligible,
        schedule_background_chapter_plan,
    )

    prewarmed = db.get_prewarmed_quest_dossier(session_id, next_ch)
    if prewarmed and prewarmed.get("quest_id"):
        pre_qid = str(prewarmed["quest_id"])
        patched_dossier = hot_swap_dossier_entities(session_id, prewarmed)
        db.promote_prewarmed_dossier(session_id, pre_qid, turn_number=eff_turn)

        stub = dict(patched_dossier.get("pitch_stub") or {})
        climax_p = dict(patched_dossier.get("climax_spec") or {})
        if prologue_thread and next_ch == 1:
            climax_p["prologue_thread"] = prologue_thread
            patched_dossier["climax_spec"] = climax_p
            db.upsert_quest_dossier(session_id, pre_qid, climax_spec=climax_p, sync_projection=False)
        next_sq_id = pre_qid
        next_title = sanitize_dossier_prose(str(stub.get("title") or f"Chapter #{next_ch}"))
        next_engine = str(patched_dossier.get("engine") or "MYSTERY_CASE")
        next_obj = sanitize_dossier_prose(
            str(climax_p.get("main_objective_text") or climax_p.get("label") or stub.get("public_pitch") or "A new chapter unfolds...")
        )

        next_quest = db.upsert_quest(
            session_id=session_id,
            quest_id=next_sq_id,
            quest_type="Story Quest",
            title=next_title,
            objective=next_obj,
            progress="0/1 Main Objective",
            current_clues="",
            status="Active",
            reward_xp=250 + (next_ch * 30),
            reward_gold=60 + (next_ch * 10),
            is_story_quest=1,
            clues_required=1,
            sub_objectives=[],
            deadline_day=None,
            deadline_minute=None,
            engine=next_engine,
            dossier_stage="compiled",
        )
        db.sync_quest_projection_from_dossier(session_id, next_sq_id, dossier=patched_dossier)
        if (
            not defer_chapter_plan
            and is_full_arc_blueprint_eligible("story", next_engine, next_sq_id)
            and not (patched_dossier.get("climax_spec") or {}).get("chapter_plan_applied")
        ):
            schedule_background_chapter_plan(session_id, next_sq_id)
        next_dossier = patched_dossier
        refreshed_next_quest = db.get_quest_by_id(session_id, next_sq_id) or next_quest
    else:
        spine_for_next = db.get_campaign_spine(session_id) or dict(spine)
        ch_bp = (spine_for_next.get("chapters_blueprint") or {}).get(str(next_ch)) or {}
        cand_venue = str(ch_bp.get("preferred_location") or "").strip() if is_seasonal_hs else ""
        if not cand_venue:
            from mechanics.narrative.scene.dossier_compiler import select_deconflicted_climax_location
            cand_venue, _ = select_deconflicted_climax_location(
                session_id, "", family_tier="story", objective_hint=f"Chapter {next_ch}", scen_key=scen_key
            )
        storylet = select_chapter_storylet(session_id, next_ch, spine=spine_for_next, lang=lang, venue_name=cand_venue)

        next_sq_id = f"SQ-{uuid.uuid4().hex[:8].upper()}"
        next_title = sanitize_dossier_prose(str(storylet.get("title") or ch_bp.get("title_template") or f"Chapter #{next_ch}"))
        next_engine = str(storylet.get("engine") or ch_bp.get("engine") or "MYSTERY_CASE")
        next_obj = sanitize_dossier_prose(
            str(storylet.get("objective") or ch_bp.get("pacing_directive") or "A new chapter unfolds...")
        )

        next_quest = db.upsert_quest(
            session_id=session_id,
            quest_id=next_sq_id,
            quest_type="Story Quest",
            title=next_title,
            objective=next_obj,
            progress="0/1 Main Objective",
            current_clues="",
            status="Active",
            reward_xp=250 + (next_ch * 30),
            reward_gold=60 + (next_ch * 10),
            is_story_quest=1,
            clues_required=1,
            sub_objectives=[],
            deadline_day=None,
            deadline_minute=None,
            engine=next_engine,
            dossier_stage="compiled",
        )

        feat_lt = str(storylet.get("featured_lieutenant") or ch_bp.get("featured_lieutenant") or "")
        mm_name = str((spine_for_next.get("mastermind_profile") or {}).get("name") or "")
        target_for_ch = "" if is_seasonal_hs else (mm_name if next_ch == 10 else feat_lt)

        next_dossier = compile_quest_dossier(
            session_id=session_id,
            quest_id=next_sq_id,
            tag_or_archetype=next_engine,
            title=next_title,
            objective=next_obj,
            family_tier="story",
            chapter=next_ch,
            turn_number=eff_turn,
            target_npc=target_for_ch,
            preferred_location=cand_venue,
            reward_gold=60 + (next_ch * 10),
            scen_key=scen_key,
            lang=lang,
        )
        if prologue_thread and next_ch == 1:
            clx_new = dict((next_dossier or {}).get("climax_spec") or {})
            clx_new["prologue_thread"] = prologue_thread
            next_dossier = dict(next_dossier or {})
            next_dossier["climax_spec"] = clx_new
            db.upsert_quest_dossier(session_id, next_sq_id, climax_spec=clx_new, sync_projection=False)
        if not defer_chapter_plan and is_full_arc_blueprint_eligible("story", next_engine, next_sq_id):
            schedule_background_chapter_plan(session_id, next_sq_id)
        refreshed_next_quest = db.get_quest_by_id(session_id, next_sq_id) or next_quest
    return next_sq_id, refreshed_next_quest, next_dossier


def activate_bridged_chapter(
    session_id: int,
    *,
    trigger_reason: str = "turns",
    present_npcs: Optional[Sequence[Any]] = None,
    current_location: str = "",
    party_user_ids: Optional[Sequence[int]] = None,
    outcome: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Activate the target chapter after a `chapter_aftermath` breathing-room bridge."""
    from game_engine.quests.story_director import (
        build_inciting_hook_directive,
        resolve_genre_tone_bucket,
    )

    _ = party_user_ids
    sess = db.get_session(session_id) or {"id": session_id}
    phase = str(_read_bridge_session_field(sess, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    bridge = _read_bridge_session_field(sess, "chapter_bridge", None)
    if phase != "chapter_aftermath" or not isinstance(bridge, Mapping):
        return {
            "activated": False,
            "already_active": True,
            "chapter": int(db.get_session_chapter(session_id) or 1),
        }

    prev_bridge_state = _snapshot_bridge_session_state(sess)
    scen_key = str(sess.get("scenario") or "fantasy")
    lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
    eff_turn = db.get_effective_session_turn(session_id, sess=sess)
    spine = compile_or_get_campaign_spine(session_id, scen_key=scen_key, lang=lang)
    is_seasonal_hs = is_seasonal_high_school_spine(spine)
    tone_bucket = resolve_genre_tone_bucket(scen_key, sess.get("custom_tags"))

    to_ch = int(bridge.get("to_chapter") or 1)
    from_ch = int(bridge.get("from_chapter") or to_ch)
    is_from_prologue = bool(bridge.get("is_from_prologue"))
    outcome_kind = str(bridge.get("outcome_kind") or "victory")
    fallout_summary = sanitize_dossier_prose(str(bridge.get("fallout_summary") or ""))
    inciting_teaser = sanitize_dossier_prose(str(bridge.get("inciting_teaser") or ""))
    prologue_thread = sanitize_dossier_prose(str(bridge.get("prologue_thread") or (fallout_summary if is_from_prologue else "")))
    pending_tc_delta = _read_bridge_session_field(sess, "pending_ch1_threat_clock_delta", None)

    tc_apply_res: Optional[Dict[str, Any]] = None
    with db.UnitOfWork() as uow_conn:
        next_sq_id, refreshed_next_quest, next_dossier = _activate_chapter_quest_and_dossier(
            session_id,
            to_ch,
            spine=spine,
            is_seasonal_hs=is_seasonal_hs,
            scen_key=scen_key,
            lang=lang,
            eff_turn=eff_turn,
            prologue_thread=prologue_thread if is_from_prologue else "",
            defer_chapter_plan=True,
        )
        next_title = sanitize_dossier_prose(str((refreshed_next_quest or {}).get("title") or f"Chapter #{to_ch}"))

        db.set_session_chapter(session_id, to_ch)
        extra_updates: Dict[str, Any] = {
            "campaign_phase": "chapter_active",
            "chapter_bridge": None,
        }
        if is_from_prologue:
            extra_updates["campaign_end_goals_veiled"] = False
        if is_seasonal_hs:
            extra_updates["semester_arc_idle"] = False
            extra_updates["semester_arc_idle_term"] = None
            extra_updates["semester_arc_idle_message"] = ""
        db.update_session(session_id, extra=extra_updates)

        if is_from_prologue and pending_tc_delta is not None:
            try:
                delta_val = int(pending_tc_delta)
            except (TypeError, ValueError):
                delta_val = 0
            if delta_val > 0:
                from mechanics.narrative.quests.threat_clock import apply_opening_hook_threat_clock_delta

                tc_apply_res = apply_opening_hook_threat_clock_delta(
                    session_id,
                    delta_val,
                    current_day=int(sess.get("current_day") or 1),
                    current_minute=int(sess.get("current_minute") or 480),
                    conn=uow_conn,
                )
                if isinstance(next_dossier, dict):
                    refreshed_dos = db.get_quest_dossier(session_id, next_sq_id, conn=uow_conn)
                    if refreshed_dos:
                        next_dossier = refreshed_dos
            db.update_session(session_id, extra={"pending_ch1_threat_clock_delta": None})

        next_bridge_state = {
            "campaign_phase": "chapter_active",
            "chapter_bridge": None,
            "campaign_end_goals_veiled": False if is_from_prologue else prev_bridge_state["campaign_end_goals_veiled"],
            "pending_ch1_threat_clock_delta": None if is_from_prologue else prev_bridge_state["pending_ch1_threat_clock_delta"],
        }
        record_chapter_bridge_state_event(session_id, eff_turn, prev_bridge_state, next_bridge_state, conn=uow_conn)

    from mechanics.narrative.quests.chapter_plan import (
        is_full_arc_blueprint_eligible,
        schedule_background_chapter_plan,
    )

    next_engine_str = str((next_dossier or {}).get("engine") or (refreshed_next_quest or {}).get("engine") or "MYSTERY_CASE")
    if (
        is_full_arc_blueprint_eligible("story", next_engine_str, next_sq_id)
        and not ((next_dossier or {}).get("climax_spec") or {}).get("chapter_plan_applied")
    ):
        schedule_background_chapter_plan(session_id, next_sq_id)

    # Pre-Flight Ruling 2: Post-promotion hook point for deferred Chapter 1 hooks (with lazy Anomalous fallback).
    hook_res: Any = None
    if is_from_prologue:
        sess_post = db.get_session(session_id) or {}
        eff_hook = _post_prologue_promotion_hook or run_deferred_anomalous_watch_roll
        try:
            hook_res = eff_hook(
                session_id=session_id,
                session=sess_post,
                quest=refreshed_next_quest,
                dossier=next_dossier,
                turn_number=eff_turn,
                outcome=outcome,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _hook_err:
            logger.warning("post_prologue_promotion_hook failed (non-fatal): %s", _hook_err)

    delivery_mode = _resolve_inciting_hook_delivery_mode(
        sess,
        present_npcs=present_npcs,
        current_location=current_location,
    )
    comms_dir: Optional[str] = None
    if delivery_mode == "comms":
        sender_name = str(
            (next_dossier or {}).get("client_npc")
            or ((next_dossier or {}).get("cast_bindings") or {}).get("client", {}).get("name")
            or ""
        ).strip()
        comms_dir = _dispatch_bridge_comms_message(
            session_id,
            sender_name=sender_name,
            next_title=next_title,
            teaser=inciting_teaser or fallout_summary,
            scen_key=scen_key,
            lang=lang,
        )

    inciting_dir = build_inciting_hook_directive(
        next_chapter=to_ch,
        next_title=next_title,
        delivery_mode=delivery_mode,  # type: ignore[arg-type]
        fallout_summary=fallout_summary,
        prologue_thread=prologue_thread if is_from_prologue else "",
        hook_teaser=inciting_teaser,
        tone_bucket=tone_bucket,
    )
    combined_directive = f"{inciting_dir}\n{comms_dir}".strip() if comms_dir else inciting_dir

    banner = {
        "kind": "chapter_opened",
        "chapter": to_ch,
        "title": next_title,
        "outcome_kind": outcome_kind,
        "is_prologue": False,
        "fallout_summary": fallout_summary,
    }
    _append_story_feed_banner(outcome, banner)

    return {
        "activated": True,
        "chapter": to_ch,
        "previous_chapter": from_ch,
        "is_from_prologue": is_from_prologue,
        "trigger_reason": trigger_reason,
        "delivery_mode": delivery_mode,
        "comms_directive": comms_dir,
        "next_quest_id": next_sq_id,
        "next_quest": refreshed_next_quest,
        "next_dossier": next_dossier,
        "prologue_thread": prologue_thread if is_from_prologue else "",
        "threat_clock_applied": tc_apply_res,
        "post_promotion_hook_result": hook_res,
        "story_feed_banners": [banner],
        "directive": combined_directive,
    }


def evaluate_chapter_bridge_pre_turn(
    session: Dict[str, Any],
    actions: Optional[Sequence[Any]],
    *,
    persist_db: bool = True,
    in_combat: bool = False,
) -> Dict[str, Any]:
    """Evaluate `chapter_aftermath` countdown, debrief, lead advance, and sleep rollover."""
    from game_engine.quests.story_director import (
        build_inciting_hook_directive,
        resolve_genre_tone_bucket,
        resolve_story_director_scene_gate,
    )

    sess = session if isinstance(session, dict) else {}
    phase = str(_read_bridge_session_field(sess, "campaign_phase", "chapter_active") or "chapter_active").strip().lower()
    bridge = _read_bridge_session_field(sess, "chapter_bridge", None)
    if phase != "chapter_aftermath" or not isinstance(bridge, Mapping):
        return {
            "active": False,
            "paused": False,
            "triggered": False,
            "directives": [],
            "story_feed_banners": [],
        }

    session_id = int(sess.get("id") or 0)
    sd_gate = resolve_story_director_scene_gate(sess, actions, in_combat=in_combat)
    has_enemies = False
    for enemy in (sess.get("nearby_enemies") or ()):
        if isinstance(enemy, Mapping):
            hp = enemy.get("hp")
            if hp is None:
                has_enemies = True
                break
            try:
                if int(hp) > 0:
                    has_enemies = True
                    break
            except (TypeError, ValueError):
                has_enemies = True
                break
        elif str(enemy or "").strip().lower() not in ("", "none", "null", "[]"):
            has_enemies = True
            break

    elapsed = int(bridge.get("aftermath_turns_elapsed") or 0)
    max_turns = max(1, int(bridge.get("max_aftermath_turns") or 2))
    paused = bool(
        in_combat
        or bool(sess.get("is_in_combat"))
        or bool(sess.get("in_combat"))
        or has_enemies
        or sd_gate == "suppressed"
    )
    if paused:
        return {
            "active": True,
            "paused": True,
            "triggered": False,
            "aftermath_turns_elapsed": elapsed,
            "directives": [],
            "story_feed_banners": [],
        }

    picked_advance = False
    picked_debrief = False
    debrief_npc = ""
    for act in (actions or ()):
        if not isinstance(act, Mapping):
            continue
        ctype = str(act.get("contract_type") or "").strip().lower()
        if ctype == "chapter_bridge_advance":
            picked_advance = True
        elif ctype == "chapter_bridge_debrief":
            picked_debrief = True
            debrief_npc = str(act.get("target_npc") or "").strip()

    entered_day = int(bridge.get("entered_day") or 1)
    current_day = int(sess.get("current_day") or entered_day)
    day_rolled = current_day > entered_day

    if picked_advance or day_rolled or elapsed >= max_turns:
        trigger_reason = "lead" if picked_advance else ("sleep" if day_rolled else "turns")
        if not persist_db:
            scen_key = str(sess.get("scenario") or "fantasy")
            tone_bucket = resolve_genre_tone_bucket(scen_key, sess.get("custom_tags"))
            delivery_mode = _resolve_inciting_hook_delivery_mode(
                sess,
                present_npcs=sess.get("current_npcs"),
                current_location=str(sess.get("current_location") or ""),
            )
            to_ch = int(bridge.get("to_chapter") or 1)
            preview_dir = build_inciting_hook_directive(
                next_chapter=to_ch,
                next_title=str(bridge.get("inciting_teaser") or f"Chapter {to_ch}"),
                delivery_mode=delivery_mode,  # type: ignore[arg-type]
                fallout_summary=str(bridge.get("fallout_summary") or ""),
                prologue_thread=str(bridge.get("prologue_thread") or (bridge.get("fallout_summary") if bridge.get("is_from_prologue") else "")),
                hook_teaser=str(bridge.get("inciting_teaser") or ""),
                tone_bucket=tone_bucket,
            )
            return {
                "active": True,
                "paused": False,
                "triggered": True,
                "pending_activation": True,
                "trigger_reason": trigger_reason,
                "delivery_mode": delivery_mode,
                "aftermath_turns_elapsed": elapsed,
                "directives": [preview_dir],
                "story_feed_banners": [],
            }
        act_res = activate_bridged_chapter(
            session_id,
            trigger_reason=trigger_reason,
            present_npcs=sess.get("current_npcs"),
            current_location=str(sess.get("current_location") or ""),
        )
        sess["campaign_phase"] = "chapter_active"
        sess["chapter_bridge"] = None
        sess["chapter"] = int(act_res.get("chapter") or sess.get("chapter") or 1)
        if act_res.get("is_from_prologue"):
            sess["campaign_end_goals_veiled"] = False
            sess.pop("pending_ch1_threat_clock_delta", None)
        return {
            "active": True,
            "paused": False,
            "triggered": True,
            "activated": bool(act_res.get("activated")),
            "trigger_reason": trigger_reason,
            "activation_result": act_res,
            "directives": [str(act_res.get("directive") or "")] if act_res.get("directive") else [],
            "story_feed_banners": list(act_res.get("story_feed_banners") or []),
        }

    if picked_debrief and not bool(bridge.get("debrief_done")):
        if not debrief_npc:
            present = _normalize_npc_names(sess.get("current_npcs"))
            debrief_npc = present[0] if present else ""
        debrief_line = (
            f"[CHAPTER DEBRIEF WITH {debrief_npc or 'ALLY'}]: Pause for a grounded emotional debrief "
            f"reflecting on '{sanitize_dossier_prose(str(bridge.get('from_title') or 'the recent events'))}' "
            f"({sanitize_dossier_prose(str(bridge.get('fallout_summary') or ''))})."
        )
        if not persist_db:
            return {
                "active": True,
                "paused": False,
                "triggered": False,
                "debrief_done": False,
                "debrief_pending": True,
                "debrief_npc": debrief_npc,
                "aftermath_turns_elapsed": elapsed,
                "directives": [debrief_line],
                "story_feed_banners": [],
            }
        prev_state = _snapshot_bridge_session_state(sess)
        bridge_mut = copy.deepcopy(dict(bridge))
        bridge_mut["debrief_done"] = True
        eff_turn = db.get_effective_session_turn(session_id, sess=sess)
        db.update_session(session_id, extra={"chapter_bridge": bridge_mut})
        next_state = _snapshot_bridge_session_state({**sess, "chapter_bridge": bridge_mut})
        record_chapter_bridge_state_event(session_id, eff_turn, prev_state, next_state)
        if debrief_npc:
            db.update_relationship_score(session_id, debrief_npc, delta_score=2)
            try:
                mem_fact = (
                    f"Debriefed after {sanitize_dossier_prose(str(bridge.get('from_title') or 'the recent chapter'))}: "
                    f"{sanitize_dossier_prose(str(bridge.get('fallout_summary') or ''))}"
                )[:240]
                db.add_npc_memory(session_id, debrief_npc, eff_turn, mem_fact, sentiment_delta=2, importance=2)
            except Exception as _mem_err:
                logger.debug("Debrief memory skipped (non-fatal): %s", _mem_err)
        sess["chapter_bridge"] = bridge_mut
        return {
            "active": True,
            "paused": False,
            "triggered": False,
            "debrief_done": True,
            "debrief_npc": debrief_npc,
            "aftermath_turns_elapsed": elapsed,
            "directives": [debrief_line],
            "story_feed_banners": [],
        }

    # Normal eligible Aftermath turn: increment counter on persist_db=True only.
    if not persist_db:
        return {
            "active": True,
            "paused": False,
            "triggered": False,
            "incremented": False,
            "pending_increment": True,
            "aftermath_turns_elapsed": elapsed,
            "directives": [],
            "story_feed_banners": [],
        }

    prev_state = _snapshot_bridge_session_state(sess)
    bridge_mut = copy.deepcopy(dict(bridge))
    bridge_mut["aftermath_turns_elapsed"] = elapsed + 1
    eff_turn = db.get_effective_session_turn(session_id, sess=sess)
    db.update_session(session_id, extra={"chapter_bridge": bridge_mut})
    next_state = _snapshot_bridge_session_state({**sess, "chapter_bridge": bridge_mut})
    record_chapter_bridge_state_event(session_id, eff_turn, prev_state, next_state)
    sess["chapter_bridge"] = bridge_mut
    return {
        "active": True,
        "paused": False,
        "triggered": False,
        "incremented": True,
        "aftermath_turns_elapsed": elapsed + 1,
        "directives": [],
        "story_feed_banners": [],
    }


def resolve_chapter_transition(
    session_id: int,
    quest: Dict[str, Any],
    status: str = "Completed",
    reason: str = "",
    party_user_ids: Optional[List[int]] = None,
    outcome: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Universal 11-Chapter Triple-Peak Campaign Spine Progression & Finale State Machine:
    - Ch. 1–9 (`Completed` OR fail-forward `Failed`): evaluates skipped `threatened` Optionals
      (zero penalty on standard `aid`/`bypass`/`alternative` Optionals), stacks Two-Tier `WorldScar`
      on failure, advances to `cur_ch + 1`, and deterministically compiles the next Storylet + `QuestDossier`
      with `deadline_day = None`.
    - Ch. 10 Grand Climax:
      * Combat OR non-combat defeat (`status == 'Failed'`) -> **Playable Fallen-World `Ch. 11`**
        (`climax_status = 'fallen_world'`, `epilogue_status = 'ch11_fallen_active'`), NEVER abrupt Hard Game Over!
      * Victory -> advances to **Ending-Specific Playable Epilogue `Ch. 11`** (`climax_status = 'victory'`).
    - Ch. 11 Completion: compiles 4-Slide **Chronicle Tapestry** (`World`, `Factions`, `Bonds`, `Earned Title`)
      and unlocks `[Archive Chronicle]` vs. **Stateful Endless Mode** (including Fallen-World Resistance).
    """
    sess = db.get_session(session_id) or {"id": session_id}
    scen_key = str(sess.get("scenario") or "fantasy")
    lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
    eff_turn = db.get_effective_session_turn(session_id, sess=sess)
    cur_ch = int(db.get_session_chapter(session_id) or 1)
    max_ch = get_max_campaign_chapters(scen_key)

    spine = compile_or_get_campaign_spine(session_id, scen_key=scen_key, lang=lang)
    is_seasonal_hs = is_seasonal_high_school_spine(spine)
    if is_seasonal_hs:
        max_ch = SEASONAL_HS_MAX_CHAPTERS
    mm_name = str((spine.get("mastermind_profile") or {}).get("name") or "")
    qid = str(quest.get("quest_id") or "")
    dossier = db.get_quest_dossier(session_id, qid) if qid else None
    quest_ch = int(
        (dossier or {}).get("chapter")
        or ((dossier or {}).get("climax_spec") or {}).get("chapter")
        or quest.get("chapter")
        or 0
    )

    # Idempotency guard: prevent duplicate chapter transitions in the same turn, for an already-advanced chapter,
    # or across later turns while paused at a seasonal High School term-boundary idle gate.
    _raw_last_t = sess.get("_last_transition_turn")
    if qid and sess.get("_last_transition_quest_id") == qid and _raw_last_t is not None and int(_raw_last_t) == eff_turn:
        same_turn_res: Dict[str, Any] = {"chapter": cur_ch, "already_transitioned": True}
        if is_seasonal_hs and bool(sess.get("semester_arc_idle")):
            same_turn_res["semester_arc_idle"] = True
        return same_turn_res
    if quest_ch > 0 and cur_ch > quest_ch:
        return {"chapter": cur_ch, "already_transitioned": True}
    if is_seasonal_hs and (
        (qid and sess.get("_last_transition_quest_id") == qid)
        or (
            bool(sess.get("semester_arc_idle"))
            and int(sess.get("semester_arc_idle_term") or 0) == ((max(1, cur_ch) - 1) // 3) + 1
        )
    ):
        return {"chapter": cur_ch, "already_transitioned": True, "semester_arc_idle": True}

    climax_spec = (dossier or {}).get("climax_spec") or {}
    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest
    from game_engine.quests.story_director import (
        build_chapter_wrap_up_payoff_directive,
        resolve_genre_tone_bucket,
    )

    tone_bucket = resolve_genre_tone_bucket(scen_key, sess.get("custom_tags"))
    _cur_phase = str(_read_bridge_session_field(sess, "campaign_phase", "") or "").strip().lower()
    _cur_bridge = _read_bridge_session_field(sess, "chapter_bridge", None)
    is_pro = bool(
        is_prologue_quest(dossier)
        or is_prologue_quest(quest)
        or _cur_phase == "prologue"
    )
    if is_pro and _cur_phase != "prologue" and (
        (qid and sess.get("_last_transition_quest_id") == qid)
        or (
            _cur_phase == "chapter_aftermath"
            and isinstance(_cur_bridge, Mapping)
            and bool(_cur_bridge.get("is_from_prologue"))
            and (not qid or str(_cur_bridge.get("from_quest_id") or "") == qid)
        )
        or (
            bool(qid)
            and str((db.get_quest_by_id(session_id, qid) or {}).get("status") or "") == "Completed"
        )
    ):
        return {"chapter": cur_ch, "already_transitioned": True}
    if is_pro:
        from mechanics.narrative.quests.prologue_compiler import PROLOGUE_STANDING_DELTA

        pro_title = sanitize_dossier_prose(str(quest.get("title") or (dossier or {}).get("title") or "Prologue"))
        standing_delta = int(climax_spec.get("standing_delta") or 0)
        standing_faction = str(
            climax_spec.get("standing_faction")
            or _read_bridge_session_field(sess, "anomalous_starting_faction", "")
            or _read_bridge_session_field(sess, "starting_faction", "")
            or ""
        ).strip()
        target_fac_id = ""
        if standing_faction and scenario_data.is_anomalous_incursions_scenario(scen_key):
            try:
                from mechanics.social.factions.factions_engine import get_anomalous_faction_state
                fac_st_pro = get_anomalous_faction_state(
                    session_id,
                    user_id=party_user_ids[0] if party_user_ids else sess.get("host_user_id"),
                )
                target_fac_id = str(fac_st_pro.get("joined_faction_id") or "").strip()
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                target_fac_id = ""

        pro_fallout = _build_chapter_fallout_summary(
            is_prologue=True,
            outcome_kind="victory",
            quest_title=pro_title,
            dossier=dossier,
        )
        pro_thread = _extract_prologue_thread(dossier, fallback=pro_fallout)
        pro_teaser = _build_inciting_teaser(session_id, 1, spine)
        prev_pro_state = _snapshot_bridge_session_state(sess)
        pro_bridge: Dict[str, Any] = {
            "from_chapter": 1,
            "to_chapter": 1,
            "is_from_prologue": True,
            "from_quest_id": qid,
            "from_title": pro_title,
            "outcome_kind": "victory",
            "fallout_summary": pro_fallout,
            "prologue_thread": pro_thread,
            "inciting_teaser": pro_teaser,
            "aftermath_turns_elapsed": 0,
            "max_aftermath_turns": 2,
            "entered_day": int(sess.get("current_day") or 1),
            "entered_turn": eff_turn,
            "debrief_done": False,
        }
        next_pro_state = _snapshot_bridge_session_state(
            {
                **sess,
                "campaign_phase": "chapter_aftermath",
                "chapter_bridge": pro_bridge,
                "campaign_end_goals_veiled": True,
            }
        )

        # Keep Prologue completion, +PROLOGUE_STANDING_DELTA reward, and aftermath transition atomic.
        with db.UnitOfWork() as conn:
            transitioned_from_active = False
            if qid:
                cur_row = conn.execute(
                    "SELECT status FROM quests WHERE session_id = ? AND quest_id = ?",
                    (session_id, qid),
                ).fetchone()
                if cur_row and str(cur_row["status"]) == "Active":
                    conn.execute(
                        "UPDATE quests SET status = 'Completed', updated_at = ? WHERE session_id = ? AND quest_id = ?",
                        (time.time(), session_id, qid),
                    )
                    transitioned_from_active = True
                if transitioned_from_active:
                    db.append_dossier_state_event(
                        session_id, qid, eff_turn, "quest_status", "Active", "Completed", conn=conn
                    )
            else:
                transitioned_from_active = True

            # Award starting faction standing (+PROLOGUE_STANDING_DELTA) once upon Prologue conclusion.
            if transitioned_from_active and standing_delta == 0 and standing_faction:
                standing_delta = PROLOGUE_STANDING_DELTA
            if transitioned_from_active and standing_delta > 0 and standing_faction:
                cand_norm = standing_faction.lower().replace(" ", "_")
                target_norm = target_fac_id.lower().replace(" ", "_") if target_fac_id else ""
                fac_row = None
                if target_norm:
                    fac_row = conn.execute(
                        "SELECT id FROM factions WHERE session_id = ? AND lower(faction_id) = ? LIMIT 1",
                        (session_id, target_norm),
                    ).fetchone()
                if fac_row is None:
                    fac_row = conn.execute(
                        "SELECT id FROM factions WHERE session_id = ? AND (lower(faction_id) = ? OR lower(name) = ?) LIMIT 1",
                        (session_id, cand_norm, standing_faction.lower()),
                    ).fetchone()
                if fac_row is not None:
                    conn.execute(
                        "UPDATE factions SET reputation_score = MAX(-100, MIN(100, reputation_score + ?)), updated_at = ? WHERE id = ?",
                        (standing_delta, time.time(), fac_row["id"]),
                    )

            db.set_session_chapter(session_id, 1)
            db.update_session(
                session_id,
                extra={
                    "campaign_phase": "chapter_aftermath",
                    "chapter_bridge": pro_bridge,
                    "campaign_end_goals_veiled": True,
                    "_last_transition_quest_id": qid,
                    "_last_transition_turn": eff_turn,
                },
            )
            record_chapter_bridge_state_event(session_id, eff_turn, prev_pro_state, next_pro_state, conn=conn)
        pro_banner = {
            "kind": "prologue_concluded",
            "chapter": 1,
            "title": pro_title,
            "outcome_kind": "victory",
            "is_prologue": True,
            "fallout_summary": pro_fallout,
        }
        _append_story_feed_banner(outcome, pro_banner)
        pro_dir = build_chapter_wrap_up_payoff_directive(
            chapter=1,
            quest_title=pro_title,
            outcome_kind="victory",
            fallout_summary=pro_fallout,
            is_prologue=True,
            tone_bucket=tone_bucket,
        )
        pro_payload: Dict[str, Any] = {
            "chapter": 1,
            "previous_chapter": 1,
            "next_chapter": 1,
            "campaign_phase": "chapter_aftermath",
            "chapter_bridge": pro_bridge,
            "is_from_prologue": True,
            "next_quest_id": None,
            "next_quest": None,
            "prewarm_chapter": 1,
            "fail_forward": False,
            "hard_game_over": False,
            "threatened_fallout": [],
            "world_scar": None,
            "story_feed_banners": [pro_banner],
            "directive": pro_dir,
        }
        if isinstance(outcome, dict):
            outcome["chapter_transition"] = pro_payload
        return pro_payload

    # Evaluate selectively threatened Optionals (standard Optionals have zero skip penalty)
    threatened_fallout: List[Dict[str, Any]] = []
    threatened_ch_cap = SEASONAL_HS_MAX_CHAPTERS if is_seasonal_hs else 10
    if qid and dossier and cur_ch <= threatened_ch_cap:
        threatened_fallout = evaluate_skipped_threatened_optionals(
            session_id=session_id,
            quest_id=qid,
            dossier=dossier,
            turn_number=eff_turn,
            lang=lang,
        )

    # Update deterministic campaign goals floor
    goals = db.get_session_campaign_goals(session_id)
    if goals and status == "Completed":
        new_floor = min(100, int((cur_ch / max(1, max_ch)) * 100))
        for g in goals:
            g["progress_pct"] = max(int(g.get("progress_pct", 0) or 0), new_floor)
            if cur_ch >= max_ch or g["progress_pct"] >= 100:
                g["progress_pct"] = 100
                g["status"] = "Completed"
        db.update_session_campaign_goals(session_id, goals)

    is_ahs_student = bool(
        scenario_data.is_anomalous_high_school_scenario(scen_key)
        and scenario_data.is_student_academic_session(scen_key, sess.get("origin_mode"))
    )
    acad_state = db.get_academic_state(session_id) if is_ahs_student else None
    has_active_ahs_acad = bool(acad_state and int(acad_state.get("is_active", 0) or 0) == 1)

    # 1. Chapter 11 Completion -> 4-Slide Chronicle Tapestry + Post-Epilogue Choice (Archive vs. Endless Mode)
    if not is_seasonal_hs and cur_ch >= 11 and not sess.get("endless_mode_unlocked"):
        if qid:
            with db.get_conn() as conn:
                conn.execute(
                    "UPDATE quests SET status = ?, updated_at = ? WHERE session_id = ? AND quest_id = ? AND status = 'Active'",
                    ("Failed" if status == "Failed" else "Completed", time.time(), session_id, qid),
                )
        if has_active_ahs_acad and not _all_students_completed_finals(session_id):
            if status != "Failed":
                db.upsert_academic_state(session_id, anomaly_defeated=1, updated_turn=eff_turn)
            fresh_spine = db.get_campaign_spine(session_id) or spine
            spine_events = list(fresh_spine.get("state_events") or [])
            spine_events.append(
                {
                    "turn": eff_turn,
                    "kind": "epilogue_status",
                    "prev": fresh_spine.get("epilogue_status", "pending"),
                    "next": "awaiting_finals",
                }
            )
            db.upsert_campaign_spine(
                session_id,
                scen_key,
                epilogue_status="awaiting_finals",
                state_events=spine_events,
            )
            db.update_session(
                session_id,
                extra={
                    "epilogue_ready": False,
                    "anomaly_defeated": bool(status != "Failed" or int((acad_state or {}).get("anomaly_defeated") or 0) == 1),
                    "awaiting_final_exams": True,
                    "_last_transition_quest_id": qid,
                    "_last_transition_turn": eff_turn,
                },
            )
            deferred_payload: Dict[str, Any] = {
                "chapter": cur_ch,
                "deferred_for_finals": True,
                "epilogue_ready": False,
                "anomaly_defeated": bool(status != "Failed" or int((acad_state or {}).get("anomaly_defeated") or 0) == 1),
                "epilogue_status": "awaiting_finals",
                "directive": (
                    "[FINAL EXAMS PENDING]: The anomaly climax has concluded, but Term 4 final exams remain. "
                    "Complete final exams to unlock the unified epilogue and Chronicle Tapestry."
                ),
            }
            if isinstance(outcome, dict):
                outcome["epilogue_ready"] = False
                outcome["deferred_for_finals"] = True
            return deferred_payload
        tapestry = compile_chronicle_tapestry(session_id=session_id, lang=lang, turn_number=eff_turn)
        ending_id = str(tapestry.get("ending_id") or "")
        epilogue_choices = build_universal_epilogue_choices(scen_key, ending_id=ending_id)
        fresh_spine = db.get_campaign_spine(session_id) or spine
        spine_events = list(fresh_spine.get("state_events") or [])
        spine_events.append(
            {
                "turn": eff_turn,
                "kind": "epilogue_status",
                "prev": fresh_spine.get("epilogue_status", "pending"),
                "next": "awaiting_choice",
            }
        )
        db.upsert_campaign_spine(
            session_id,
            scen_key,
            epilogue_status="awaiting_choice",
            chronicle_tapestry=tapestry,
            state_events=spine_events,
        )
        db.update_session(
            session_id,
            extra={
                "epilogue_ready": True,
                "epilogue_choices": epilogue_choices,
                "chronicle_tapestry": tapestry,
                "_last_transition_quest_id": qid,
                "_last_transition_turn": eff_turn,
            },
        )
        if isinstance(outcome, dict):
            outcome["epilogue_ready"] = True
            outcome["epilogue_choices"] = epilogue_choices
            outcome["chronicle_tapestry"] = tapestry
        return {
            "chapter": cur_ch,
            "epilogue_ready": True,
            "epilogue_choices": epilogue_choices,
            "chronicle_tapestry": tapestry,
            "directive": (
                f"[MANDATORY CAMPAIGN EPILOGUE RESOLUTION — {tapestry.get('ending_title', 'Chronicle Complete')}]: "
                "Playable Epilogue Chapter 11 completed! Present the 4-Slide Chronicle Tapestry and the choice "
                "between [Archive Chronicle] and [Endless Mode]."
            ),
        }

    # 2. Chapters 1-10 Advance (Completed OR Fail-Forward, including Playable Fallen-World Ch. 11 on Ch. 10 Defeat!)
    world_scar_ev: Optional[Dict[str, Any]] = None
    is_ch10_fallen = bool(not is_seasonal_hs and cur_ch == 10 and status == "Failed")
    is_seasonal_term_boundary = bool(is_seasonal_hs and cur_ch in SEASONAL_HS_PEAK_CHAPTERS)
    peak_set = SEASONAL_HS_PEAK_CHAPTERS if is_seasonal_hs else (3, 6, 8, 9, 10)
    threat_clk = dict(climax_spec.get("threat_clock") or {})
    clock_scar_pending = bool(threat_clk.get("world_scar_pending"))
    if (status == "Failed" or clock_scar_pending) and not (is_seasonal_term_boundary and status == "Failed"):
        eng = str((dossier or {}).get("engine") or quest.get("engine") or "CRISIS_DEFENSE")
        venue = str(climax_spec.get("location") or sess.get("current_location") or "Central District")
        scar_tier = "peak" if cur_ch in peak_set else "buildup"
        scar_spec = dict(
            (((dossier or {}).get("outcomes_matrix") or {}).get("failure") or {}).get("world_scar")
            or render_world_scar_spec(engine=eng, venue_name=venue, lang=lang)
        )
        scar_spec["scar_tier"] = scar_tier
        scar_spec["chapter_number"] = cur_ch
        if clock_scar_pending and status != "Failed":
            scar_spec["threat_clock_overrun"] = True
        if not is_seasonal_hs and status == "Failed" and cur_ch in (8, 9, 10):
            scar_spec["lockdown"] = True
        world_scar_ev = spawn_quest_world_scar(
            session_id=session_id,
            source_quest_id=qid or f"CH{cur_ch}",
            scar_spec=scar_spec,
            location_name=venue,
            turn_number=eff_turn,
            scar_tier=scar_tier,
        )
    if status == "Failed":
        update_campaign_ending_axes(
            session_id=session_id,
            collateral_delta=2 if cur_ch in peak_set else 1,
            ch10_defeated=(None if is_seasonal_hs else (is_ch10_fallen or None)),
            turn_number=eff_turn,
        )

    # Seasonal High School term-boundary idle gate (completing or failing Term T Ch. 3 at cur_ch in 3, 6, 9, 12)
    if is_seasonal_term_boundary:
        term_idx = cur_ch // 3
        term_key = str(term_idx)
        final_q_status = "Failed" if status == "Failed" else "Completed"
        if qid:
            with db.get_conn() as conn:
                cur_row = conn.execute(
                    "SELECT status FROM quests WHERE session_id = ? AND quest_id = ?",
                    (session_id, qid),
                ).fetchone()
                if cur_row and str(cur_row["status"]) == "Active":
                    conn.execute(
                        "UPDATE quests SET status = ?, updated_at = ? WHERE session_id = ? AND quest_id = ?",
                        (final_q_status, time.time(), session_id, qid),
                    )
            db.append_dossier_state_event(session_id, qid, eff_turn, "quest_status", "Active", final_q_status)

        ch_bp_term = (spine.get("chapters_blueprint") or {}).get(str(cur_ch)) or {}
        outcome_entry: Dict[str, Any] = {}
        if status == "Failed":
            from mechanics.academics.semester_arcs import expire_and_scar_term_arc

            scar_res = expire_and_scar_term_arc(
                session_id,
                term=term_idx,
                turn_number=eff_turn,
                activate_next_term=False,
            )
            if isinstance(scar_res.get("outcome"), Mapping):
                outcome_entry = dict(scar_res["outcome"])
            if scar_res.get("event_key"):
                world_scar_ev = db.get_world_event_by_key(session_id, str(scar_res["event_key"])) or scar_res
            else:
                world_scar_ev = scar_res if not scar_res.get("skipped") else None
        else:
            try:
                hs_acad = db.get_academic_state(session_id)
                outcomes = _parse_json_dict((hs_acad or {}).get("arc_outcomes_json"))
                rolled = _parse_json_list((hs_acad or {}).get("rolled_arc_ids_json"))
                prev_term_entry = outcomes.get(term_key)
                outcome_entry = dict(prev_term_entry) if isinstance(prev_term_entry, Mapping) else {}
                fallback_arc_id = str(rolled[term_idx - 1]) if len(rolled) >= term_idx else ""
                outcome_entry["arc_id"] = str(outcome_entry.get("arc_id") or ch_bp_term.get("arc_id") or fallback_arc_id)
                outcome_entry["title"] = str(outcome_entry.get("title") or ch_bp_term.get("arc_title") or outcome_entry["arc_id"])
                outcome_entry["term"] = term_idx
                outcome_entry["status"] = "completed"
                outcome_entry["completed_chapter"] = cur_ch
                outcome_entry["turn_number"] = eff_turn
                outcomes[term_key] = outcome_entry
                if isinstance(outcomes.get("active_arc"), Mapping):
                    act_arc = outcomes["active_arc"]
                    if str(act_arc.get("arc_id") or "") == outcome_entry["arc_id"] or int(act_arc.get("term") or 0) == term_idx:
                        outcomes.pop("active_arc", None)
                if hs_acad is not None:
                    db.upsert_academic_state(
                        session_id,
                        arc_outcomes=outcomes,
                        updated_turn=eff_turn,
                    )
            except sqlite3.OperationalError:
                outcome_entry = {
                    "arc_id": str(ch_bp_term.get("arc_id") or ""),
                    "title": str(ch_bp_term.get("arc_title") or ""),
                    "term": term_idx,
                    "status": "completed",
                    "completed_chapter": cur_ch,
                    "turn_number": eff_turn,
                }

        db.update_session(
            session_id,
            extra={
                "semester_arc_idle": True,
                "semester_arc_idle_term": term_idx,
                "semester_arc_idle_message": SEMESTER_ARC_IDLE_MESSAGE,
                "_last_transition_quest_id": qid,
                "_last_transition_turn": eff_turn,
            },
        )
        hs_title = sanitize_dossier_prose(str(quest.get("title") or outcome_entry.get("title") or f"Chapter {cur_ch}"))
        hs_outcome_kind = "fail_forward" if status == "Failed" else "victory"
        hs_fallout = _build_chapter_fallout_summary(
            is_prologue=False,
            outcome_kind=hs_outcome_kind,
            quest_title=hs_title,
            dossier=dossier,
        )
        hs_banner = {
            "kind": "chapter_concluded",
            "chapter": cur_ch,
            "title": hs_title,
            "outcome_kind": hs_outcome_kind,
            "is_prologue": False,
            "fallout_summary": hs_fallout,
        }
        _append_story_feed_banner(outcome, hs_banner)
        hs_wrap_dir = build_chapter_wrap_up_payoff_directive(
            chapter=cur_ch,
            quest_title=hs_title,
            outcome_kind=hs_outcome_kind,
            fallout_summary=hs_fallout,
            is_prologue=False,
            tone_bucket=tone_bucket,
        )
        idle_payload: Dict[str, Any] = {
            "chapter": cur_ch,
            "previous_chapter": cur_ch,
            "term": term_idx,
            "term_arc_complete": True,
            "semester_arc_idle": True,
            "idle_message": SEMESTER_ARC_IDLE_MESSAGE,
            "prewarm_paused": True,
            "arc_outcome": outcome_entry,
            "next_quest_id": None,
            "next_quest": None,
            "fail_forward": bool(status == "Failed"),
            "hard_game_over": False,
            "threatened_fallout": threatened_fallout,
            "world_scar": world_scar_ev,
            "story_feed_banners": [hs_banner],
            "directive": f"[{SEMESTER_ARC_IDLE_MESSAGE}]\n{hs_wrap_dir}",
        }
        if isinstance(outcome, dict):
            outcome["chapter_transition"] = idle_payload
        return idle_payload

    if not is_seasonal_hs and cur_ch == 10:
        fresh_spine = db.get_campaign_spine(session_id) or spine
        spine_events = list(fresh_spine.get("state_events") or [])
        if has_active_ahs_acad and not is_ch10_fallen:
            db.upsert_academic_state(session_id, anomaly_defeated=1, updated_turn=eff_turn)
            finals_done_ch10 = _all_students_completed_finals(session_id)
            if not finals_done_ch10:
                # Case B: Anomaly defeated before Term 4 Finals -> defer epilogue_ch11 & tapestry until Finals finish
                if qid:
                    with db.get_conn() as conn:
                        cur_row = conn.execute(
                            "SELECT status FROM quests WHERE session_id = ? AND quest_id = ?",
                            (session_id, qid),
                        ).fetchone()
                        if cur_row and str(cur_row["status"]) == "Active":
                            conn.execute(
                                "UPDATE quests SET status = 'Completed', updated_at = ? WHERE session_id = ? AND quest_id = ?",
                                (time.time(), session_id, qid),
                            )
                    db.append_dossier_state_event(session_id, qid, eff_turn, "quest_status", "Active", "Completed")
                spine_events.append(
                    {"turn": eff_turn, "kind": "climax_status", "prev": fresh_spine.get("climax_status", "pending"), "next": "victory"}
                )
                spine_events.append(
                    {"turn": eff_turn, "kind": "epilogue_status", "prev": fresh_spine.get("epilogue_status", "pending"), "next": "awaiting_finals"}
                )
                db.upsert_campaign_spine(
                    session_id,
                    scen_key,
                    climax_status="victory",
                    epilogue_status="awaiting_finals",
                    state_events=spine_events,
                )
                db.update_session(
                    session_id,
                    extra={
                        "epilogue_ready": False,
                        "anomaly_defeated": True,
                        "awaiting_final_exams": True,
                        "_last_transition_quest_id": qid,
                        "_last_transition_turn": eff_turn,
                    },
                )
                case_b_payload: Dict[str, Any] = {
                    "chapter": cur_ch,
                    "previous_chapter": cur_ch,
                    "anomaly_defeated": True,
                    "deferred_for_finals": True,
                    "epilogue_ready": False,
                    "epilogue_status": "awaiting_finals",
                    "threatened_fallout": threatened_fallout,
                    "world_scar": world_scar_ev,
                    "directive": (
                        "[ANOMALY DEFEATED — FINAL EXAMS PENDING]: The campus threat is resolved, "
                        "but the epilogue and Chronicle Tapestry remain sealed until Term 4 final exams are completed."
                    ),
                }
                if isinstance(outcome, dict):
                    outcome["chapter_transition"] = case_b_payload
                    outcome["epilogue_ready"] = False
                return case_b_payload

            # Case A completion: Finals already finished before Anomaly -> trigger unified World Outcome × Grade Tier epilogue
            if qid:
                with db.get_conn() as conn:
                    cur_row = conn.execute(
                        "SELECT status FROM quests WHERE session_id = ? AND quest_id = ?",
                        (session_id, qid),
                    ).fetchone()
                    if cur_row and str(cur_row["status"]) == "Active":
                        conn.execute(
                            "UPDATE quests SET status = 'Completed', updated_at = ? WHERE session_id = ? AND quest_id = ?",
                            (time.time(), session_id, qid),
                        )
                db.append_dossier_state_event(session_id, qid, eff_turn, "quest_status", "Active", "Completed")
            spine_events.append(
                {"turn": eff_turn, "kind": "climax_status", "prev": fresh_spine.get("climax_status", "pending"), "next": "victory"}
            )
            db.upsert_campaign_spine(
                session_id,
                scen_key,
                climax_status="victory",
                state_events=spine_events,
            )
            ep_res = trigger_graduation_or_promotion_epilogue(session_id, eff_turn)
            db.update_session(
                session_id,
                extra={"_last_transition_quest_id": qid, "_last_transition_turn": eff_turn},
            )
            unified_payload: Dict[str, Any] = {
                **ep_res,
                "chapter": 11,
                "previous_chapter": cur_ch,
                "anomaly_defeated": True,
                "threatened_fallout": threatened_fallout,
                "world_scar": world_scar_ev,
            }
            if isinstance(outcome, dict):
                outcome["epilogue_ready"] = bool(ep_res.get("epilogue_ready"))
                outcome["epilogue_choices"] = ep_res.get("epilogue_choices")
                outcome["chronicle_tapestry"] = ep_res.get("chronicle_tapestry")
                outcome["chapter_transition"] = unified_payload
            return unified_payload

        new_climax_st = "fallen_world" if is_ch10_fallen else "victory"
        new_epilogue_st = "ch11_fallen_active" if is_ch10_fallen else "ch11_active"
        spine_events.append(
            {"turn": eff_turn, "kind": "climax_status", "prev": fresh_spine.get("climax_status", "pending"), "next": new_climax_st}
        )
        spine_events.append(
            {"turn": eff_turn, "kind": "epilogue_status", "prev": fresh_spine.get("epilogue_status", "pending"), "next": new_epilogue_st}
        )
        spine = db.upsert_campaign_spine(
            session_id,
            scen_key,
            climax_status=new_climax_st,
            epilogue_status=new_epilogue_st,
            state_events=spine_events,
        ) or fresh_spine
        if is_ch10_fallen:
            db.update_session(
                session_id,
                extra={
                    "campaign_game_over": False,
                    "fallen_world": True,
                    "epilogue_ready": False,
                },
            )
            if isinstance(outcome, dict):
                outcome["campaign_game_over"] = False
                outcome["fallen_world"] = True

    # Ensure the resolved story quest row is no longer 'Active' before inserting the next chapter's quest
    if qid:
        final_q_status = "Failed" if status == "Failed" else "Completed"
        with db.get_conn() as conn:
            cur_row = conn.execute(
                "SELECT status FROM quests WHERE session_id = ? AND quest_id = ?",
                (session_id, qid),
            ).fetchone()
            if cur_row and str(cur_row["status"]) == "Active":
                conn.execute(
                    "UPDATE quests SET status = ?, updated_at = ? WHERE session_id = ? AND quest_id = ?",
                    (final_q_status, time.time(), session_id, qid),
                )
        db.append_dossier_state_event(session_id, qid, eff_turn, "quest_status", "Active", final_q_status)

    if not is_seasonal_hs and cur_ch >= 11 and sess.get("endless_mode_unlocked"):
        db.set_session_chapter(session_id, 11)
        return {
            "chapter": 11,
            "endless_mode": True,
            "message": "Campaign chronicle concluded! Endless Mode active.",
        }

    next_ch = cur_ch + 1
    from_title = sanitize_dossier_prose(str(quest.get("title") or (dossier or {}).get("title") or f"Chapter {cur_ch}"))
    outcome_kind = "fallen_world" if is_ch10_fallen else ("fail_forward" if status == "Failed" else "victory")
    fallout_summary = _build_chapter_fallout_summary(
        is_prologue=False,
        outcome_kind=outcome_kind,
        quest_title=from_title,
        dossier=dossier,
    )
    concluded_banner = {
        "kind": "chapter_concluded",
        "chapter": cur_ch,
        "title": from_title,
        "outcome_kind": outcome_kind,
        "is_prologue": False,
        "fallout_summary": fallout_summary,
    }
    wrap_up_dir = build_chapter_wrap_up_payoff_directive(
        chapter=cur_ch,
        quest_title=from_title,
        outcome_kind=outcome_kind,
        fallout_summary=fallout_summary,
        is_prologue=False,
        tone_bucket=tone_bucket,
    )

    # Ch. 10 Victory transitions directly into Ch. 11 Playable Epilogue (no multi-turn Aftermath gap).
    if not is_seasonal_hs and cur_ch == 10 and not is_ch10_fallen:
        next_sq_id, refreshed_next_quest, next_dossier = _activate_chapter_quest_and_dossier(
            session_id,
            next_ch,
            spine=spine,
            is_seasonal_hs=False,
            scen_key=scen_key,
            lang=lang,
            eff_turn=eff_turn,
        )
        db.set_session_chapter(session_id, next_ch)
        db.update_session(
            session_id,
            extra={
                "campaign_phase": "chapter_active",
                "chapter_bridge": None,
                "_last_transition_quest_id": qid,
                "_last_transition_turn": eff_turn,
            },
        )
        opened_banner = {
            "kind": "chapter_opened",
            "chapter": next_ch,
            "title": sanitize_dossier_prose(str((refreshed_next_quest or {}).get("title") or f"Chapter #{next_ch}")),
            "outcome_kind": outcome_kind,
            "is_prologue": False,
            "fallout_summary": fallout_summary,
        }
        _append_story_feed_banner(outcome, concluded_banner)
        _append_story_feed_banner(outcome, opened_banner)
        direct_payload: Dict[str, Any] = {
            "chapter": next_ch,
            "previous_chapter": cur_ch,
            "next_quest_id": next_sq_id,
            "next_quest": refreshed_next_quest,
            "next_dossier": next_dossier,
            "fail_forward": False,
            "hard_game_over": False,
            "fallen_world": False,
            "threatened_fallout": threatened_fallout,
            "world_scar": world_scar_ev,
            "story_feed_banners": [concluded_banner, opened_banner],
            "directive": wrap_up_dir,
        }
        if outcome is not None and isinstance(outcome, dict):
            outcome["chapter_transition"] = direct_payload
        return direct_payload

    # Option 1 Inter-Chapter Bridge: Ch. 1..9 (incl. HS intra-term) & Ch. 10 Fallen World enter chapter_aftermath.
    prev_bridge_state = _snapshot_bridge_session_state(sess)
    inciting_teaser = _build_inciting_teaser(session_id, next_ch, spine)
    bridge_obj: Dict[str, Any] = {
        "from_chapter": cur_ch,
        "to_chapter": next_ch,
        "is_from_prologue": False,
        "from_quest_id": qid,
        "from_title": from_title,
        "outcome_kind": outcome_kind,
        "fallout_summary": fallout_summary,
        "inciting_teaser": inciting_teaser,
        "aftermath_turns_elapsed": 0,
        "max_aftermath_turns": 2,
        "entered_day": int(sess.get("current_day") or 1),
        "entered_turn": eff_turn,
        "debrief_done": False,
    }
    sess_extra_updates: Dict[str, Any] = {
        "campaign_phase": "chapter_aftermath",
        "chapter_bridge": bridge_obj,
        "_last_transition_quest_id": qid,
        "_last_transition_turn": eff_turn,
    }
    if is_seasonal_hs:
        sess_extra_updates["semester_arc_idle"] = False
        sess_extra_updates["semester_arc_idle_term"] = None
        sess_extra_updates["semester_arc_idle_message"] = ""
    with db.UnitOfWork() as uow_conn:
        db.update_session(session_id, extra=sess_extra_updates)
        next_bridge_state = _snapshot_bridge_session_state({**sess, **sess_extra_updates})
        record_chapter_bridge_state_event(
            session_id, eff_turn, prev_bridge_state, next_bridge_state, conn=uow_conn
        )
    _append_story_feed_banner(outcome, concluded_banner)

    if is_ch10_fallen:
        mm_display = mm_name or "the Mastermind"
        wrap_up_dir = (
            f"{wrap_up_dir}\n"
            f"[MANDATORY PLAYABLE FALLEN-WORLD EPILOGUE (CHAPTER 11)]: {mm_display} prevailed in Chapter 10! "
            "Give the party a gritty aftermath beat before underground resistance Chapter 11 opens."
        )

    res_payload: Dict[str, Any] = {
        "chapter": cur_ch,
        "previous_chapter": cur_ch,
        "next_chapter": next_ch,
        "campaign_phase": "chapter_aftermath",
        "chapter_bridge": bridge_obj,
        "next_quest_id": None,
        "next_quest": None,
        "prewarm_chapter": next_ch,
        "fail_forward": bool(status == "Failed"),
        "hard_game_over": False,
        "fallen_world": is_ch10_fallen,
        "threatened_fallout": threatened_fallout,
        "world_scar": world_scar_ev,
        "story_feed_banners": [concluded_banner],
        "directive": wrap_up_dir,
    }
    if outcome is not None and isinstance(outcome, dict):
        outcome["chapter_transition"] = res_payload
    return res_payload


def resolve_epilogue_choice(
    session_id: int,
    intent: str,
    party_user_ids: Any = None,
    turn_number: Optional[int] = None,
) -> Dict[str, Any]:
    """Handles post-Chapter-11 `[Archive Chronicle]` vs `[Endless Sandbox Mode]` player selection."""
    sess = db.get_session(session_id) or {"id": session_id}
    scen_key = str(sess.get("scenario") or "fantasy")
    spine = compile_or_get_campaign_spine(session_id, scen_key=scen_key)
    events = list(spine.get("state_events") or [])
    norm_intent = str(intent or "").strip().lower()
    t_num = (
        int(party_user_ids)
        if isinstance(party_user_ids, int) and not isinstance(party_user_ids, bool)
        else int(turn_number if turn_number is not None else db.infer_session_turn(sess))
    )

    if norm_intent in ("epilogue_conclude_campaign", "archive", "conclude", "archive_chronicle"):
        events.append({"turn": t_num, "kind": "epilogue_status", "prev": spine.get("epilogue_status", "awaiting_choice"), "next": "archived"})
        db.upsert_campaign_spine(session_id, scen_key, epilogue_status="archived", state_events=events)
        db.update_session(
            session_id,
            extra={
                "epilogue_ready": False,
                "chronicle_archived": True,
                "campaign_archived": True,
                "campaign_concluded": True,
            },
        )
        return {
            "mode": "archived",
            "chronicle_archived": True,
            "campaign_archived": True,
            "directive": "[CAMPAIGN CHRONICLE ARCHIVED]: Deliver a resonant closing reflection sealing this legend in the Hall of Chronicles.",
        }

    events.append({"turn": t_num, "kind": "epilogue_status", "prev": spine.get("epilogue_status", "awaiting_choice"), "next": "endless_sandbox"})
    db.upsert_campaign_spine(session_id, scen_key, epilogue_status="endless_sandbox", state_events=events)
    db.update_session(
        session_id,
        extra={
            "epilogue_ready": False,
            "endless_mode_unlocked": True,
        },
    )
    ng_plus_res: Optional[Dict[str, Any]] = None
    acad_state = db.get_academic_state(session_id)
    if (
        acad_state is not None
        and int(acad_state.get("is_active", 0) or 0) == 1
        and scenario_data.is_student_academic_session(scen_key, sess.get("origin_mode"))
    ):
        ng_plus_res = start_ng_plus_school_year(session_id=session_id, turn_number=t_num)
    spawned = spawn_endless_mode_contracts(session_id=session_id, turn_number=t_num)
    res_dict: Dict[str, Any] = {
        "mode": "endless_sandbox",
        "endless_mode_unlocked": True,
        "spawned_contracts": spawned,
        "directive": (
            "[ENDLESS SANDBOX MODE UNLOCKED]: The main campaign arc has concluded, opening open-world Nemesis Hunts, "
            "Remediation Bounties, Companion Loyalty milestones, and Faction Mini-Arcs!"
        ),
    }
    if ng_plus_res is not None:
        res_dict["ng_plus"] = ng_plus_res
        res_dict["permanent_school_break"] = bool(ng_plus_res.get("permanent_school_break"))
        res_dict["school_year_number"] = ng_plus_res.get("school_year_number")
        res_dict["student_grade"] = ng_plus_res.get("student_grade")
    return res_dict


def complete_remediation_bounty_if_linked(
    session_id: int,
    quest_id: str,
    turn_number: Optional[int] = None,
) -> List[str]:
    """Lifts any persistent `WorldScar` linked to a completed Remediation Bounty."""
    return resolve_world_scar_via_bounty(session_id=session_id, quest_id=quest_id, turn_number=turn_number)
