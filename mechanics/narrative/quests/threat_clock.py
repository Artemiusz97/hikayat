from __future__ import annotations

import copy
import logging
from typing import Any, Dict, List, Optional

from content import scenario_data
from mechanics.narrative.quests.quest_engines import (
    load_quest_engines_catalog,
    normalize_quest_locale,
)

log = logging.getLogger(__name__)

THREAT_CLOCK_MAX_SEGMENTS = 6
THREAT_CLOCK_MINUTES_PER_TICK = 240  # 1 tick per 4 in-game hours


def is_threat_clock_eligible(
    session: Optional[dict[str, Any]],
    quest: Optional[dict[str, Any]],
    dossier: Optional[dict[str, Any]],
) -> bool:
    """Story quests in Chapters 1-10 (non-Endless, non-Ch.11+) use a 6-segment Threat Clock."""
    if not isinstance(dossier, dict):
        return False
    family = str(dossier.get("family_tier") or "").strip().lower()
    is_story = bool(
        family == "story"
        or (isinstance(quest, dict) and quest.get("is_story_quest"))
    )
    if not is_story:
        return False
    if isinstance(session, dict) and session.get("endless_mode_unlocked"):
        return False
    ch = int(
        (session or {}).get("current_chapter")
        or (session or {}).get("chapter")
        or (session or {}).get("chapter_number")
        or ((dossier.get("climax_spec") or {}).get("chapter"))
        or 1
    )
    return 1 <= ch < 11


def build_initial_threat_clock(
    *,
    chapter: int = 1,
    endless_mode_unlocked: bool = False,
) -> Dict[str, Any]:
    """Returns a fresh unengaged 0/6 Threat Clock structure for `climax_spec['threat_clock']`."""
    enabled = (1 <= int(chapter or 1) < 11) and not bool(endless_mode_unlocked)
    return {
        "enabled": enabled,
        "filled": 0,
        "max_segments": THREAT_CLOCK_MAX_SEGMENTS,
        "last_tick_minute_abs": None,
        "pending_minutes": 0,
        "crossed_thresholds": [],
        "reinforced": False,
        "world_scar_pending": False,
        "paused_by_breakthrough": False,
        "paused": False,
        "pushed_back": False,
        "last_consequence_note": "",
        "last_consequence_event": None,
    }


def _abs_minutes(day: int, minute: int) -> int:
    return (max(1, int(day or 1)) - 1) * 1440 + max(0, int(minute or 0))


def _ensure_clock_dict(climax: Dict[str, Any], eligible: bool) -> Dict[str, Any]:
    raw = climax.get("threat_clock")
    clk = dict(raw) if isinstance(raw, dict) else build_initial_threat_clock(chapter=int(climax.get("chapter") or 1))
    clk["enabled"] = bool(eligible)
    clk["max_segments"] = int(clk.get("max_segments") or THREAT_CLOCK_MAX_SEGMENTS)
    clk["filled"] = max(0, min(clk["max_segments"], int(clk.get("filled") or 0)))
    clk["pending_minutes"] = max(0, int(clk.get("pending_minutes") or 0))
    clk["crossed_thresholds"] = [int(x) for x in (clk.get("crossed_thresholds") or []) if isinstance(x, (int, float, str)) and str(x).isdigit()]
    clk["reinforced"] = bool(clk.get("reinforced", False))
    clk["world_scar_pending"] = bool(clk.get("world_scar_pending", False))
    clk["paused_by_breakthrough"] = bool(clk.get("paused_by_breakthrough", False))
    clk["paused"] = bool(clk.get("paused", False))
    clk["pushed_back"] = bool(clk.get("pushed_back", False))
    clk["last_consequence_event"] = raw.get("last_consequence_event") if isinstance(raw, dict) else None
    return clk


def get_threat_threshold_text(segment: int, lang: str = "en") -> Dict[str, str]:
    """Returns localized `{title, teaser, directive}` for thresholds 2, 4, 6 from `quest_engines.json`."""
    eff_lang = normalize_quest_locale(lang)
    catalog = load_quest_engines_catalog()
    thresholds = catalog.get("threat_thresholds") or {}
    entry = thresholds.get(str(segment)) or {}
    loc_entry = entry.get(eff_lang) or entry.get("en") or {}
    if isinstance(loc_entry, dict) and loc_entry:
        return {
            "title": str(loc_entry.get("title") or f"Threshold {segment}/6"),
            "teaser": str(loc_entry.get("teaser") or ""),
            "directive": str(loc_entry.get("directive") or ""),
        }
    return {"title": f"Threshold {segment}/6", "teaser": "", "directive": ""}


def format_threat_consequence(
    event: Optional[Dict[str, Any]],
    lang: str = "en",
) -> str:
    """Renders a structured threat consequence event into localized display text."""
    if not isinstance(event, dict):
        return ""
    ev_type = str(event.get("type") or "").strip()
    if not ev_type:
        return ""
    param = str(event.get("param") or "").strip()
    eff_lang = normalize_quest_locale(lang)
    catalog = load_quest_engines_catalog()
    consequences = (catalog.get("threat_thresholds") or {}).get("consequences") or {}
    loc_dict = consequences.get(eff_lang) or consequences.get("en") or {}
    template = str(loc_dict.get(ev_type) or "")
    if template:
        if "{param}" in template:
            if param:
                return template.replace("{param}", param)
            return (
                template.replace(" ({param})", "")
                .replace("（{param}）", "")
                .replace(": {param}", "")
                .replace("：{param}", "")
                .replace("{param}", "")
                .strip()
            )
        return template
    fallbacks = {
        "lead_cold": f"Lead gone cold ({param})" if param else "Lead gone cold",
        "threatened_lost": f"Threatened objective lost: {param}" if param else "Threatened objective lost",
        "alert_up": f"Opposition Alert +1 ({param})" if param else "Opposition Alert +1",
        "reinforced": "Climax reinforced with enemy vanguard",
    }
    return fallbacks.get(ev_type, "")


def get_threat_clock_view(
    dossier: Optional[Dict[str, Any]],
    session: Optional[Dict[str, Any]] = None,
    quest: Optional[Dict[str, Any]] = None,
    lang: str = "en",
) -> Optional[Dict[str, Any]]:
    """Builds a UI-safe read projection of the active chapter Threat Clock."""
    if not isinstance(dossier, dict):
        return None
    if not is_threat_clock_eligible(session, quest, dossier):
        return None
    climax = dossier.get("climax_spec") or {}
    clk = _ensure_clock_dict(climax, True)
    filled = int(clk["filled"])
    max_seg = int(clk["max_segments"])
    qid_str = str((quest or {}).get("quest_id") or dossier.get("quest_id") or "")
    next_th = 2 if filled < 2 else (4 if filled < 4 else (6 if filled < 6 else 6))
    next_info = get_threat_threshold_text(next_th, lang=lang)
    return {
        "enabled": True,
        "engaged": bool(dossier.get("engaged_flag")),
        "paused": bool(clk.get("paused_by_breakthrough") or clk.get("paused") or _is_in_climax_combat(session, qid_str, climax)),
        "paused_by_breakthrough": bool(clk.get("paused_by_breakthrough")),
        "pushed_back": bool(clk.get("pushed_back")),
        "filled": filled,
        "max_segments": max_seg,
        "next_threshold": next_th,
        "next_threshold_label": next_info.get("title", ""),
        "next_threshold_teaser": next_info.get("teaser", ""),
        "reinforced": bool(clk.get("reinforced")),
        "world_scar_pending": bool(clk.get("world_scar_pending")),
        "last_consequence_note": str(clk.get("last_consequence_note") or ""),
        "last_consequence_event": clk.get("last_consequence_event"),
    }


def _is_in_climax_combat(session: Optional[dict[str, Any]], quest_id: str, climax: dict[str, Any]) -> bool:
    """Q7: Clock pauses during climax boss combat."""
    if not isinstance(session, dict):
        return False
    active_enc = session.get("_active_quest_encounter") or {}
    if isinstance(active_enc, dict) and active_enc.get("quest_id") == quest_id and active_enc.get("is_climax_boss"):
        if session.get("nearby_enemies"):
            return True
    enemies = session.get("nearby_enemies") or []
    if isinstance(enemies, list):
        for en in enemies:
            if isinstance(en, dict) and en.get("linked_quest_id") == quest_id:
                ms = climax.get("main_stages") or []
                climax_stage = next((s for s in ms if isinstance(s, dict) and s.get("is_climax_stage")), None)
                if climax_stage and str(climax_stage.get("status") or "").lower() == "active":
                    return True
    return False


def _merge_clock_state_event(
    events: list[dict[str, Any]],
    turn: int,
    kind: str,
    prev: Any,
    next_: Any,
) -> list[dict[str, Any]]:
    """Insert or coalesce a `(turn, kind)` event, keeping initial `prev` and dropping no-ops."""
    t_int = int(turn)
    k_str = str(kind)
    out = [dict(e) for e in (events or []) if isinstance(e, dict)]
    for idx in range(len(out) - 1, -1, -1):
        ev = out[idx]
        if int(ev.get("turn", -1)) == t_int and str(ev.get("kind") or "") == k_str:
            orig_prev = ev.get("prev")
            if orig_prev == next_:
                del out[idx]
            else:
                out[idx] = {
                    "turn": t_int,
                    "kind": k_str,
                    "prev": orig_prev,
                    "next": copy.deepcopy(next_),
                }
            return out
    if prev != next_:
        out.append(
            {
                "turn": t_int,
                "kind": k_str,
                "prev": copy.deepcopy(prev),
                "next": copy.deepcopy(next_),
            }
        )
    return out


def mark_chapter_clock_engaged(
    session_id: int,
    quest_id: str,
    current_day: Optional[int] = None,
    current_minute: Optional[int] = None,
    eff_turn: Optional[int] = None,
    conn: Any = None,
) -> bool:
    """E1: Sets `engaged_flag = 1` and initializes `last_tick_minute_abs` to now without backlog ticks."""
    import db

    if not session_id or not quest_id:
        return False
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return mark_chapter_clock_engaged(
                session_id,
                quest_id,
                current_day=current_day,
                current_minute=current_minute,
                eff_turn=eff_turn,
                conn=uow_conn,
            )
    dossier = db.get_quest_dossier(session_id, quest_id, conn=conn)
    if not dossier:
        return False
    raw_climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), dict) else {}
    raw_clk = raw_climax.get("threat_clock") if isinstance(raw_climax.get("threat_clock"), dict) else None
    if (
        int(dossier.get("engaged_flag") or 0) != 0
        and raw_clk is not None
        and raw_clk.get("last_tick_minute_abs") is not None
    ):
        return False
    sess = db.get_session_meta(session_id) or {}
    q = db.get_minimal_story_quest(session_id, quest_id, conn=conn)
    if current_day is None or current_minute is None:
        current_day, current_minute, _ = db.get_session_time(session_id)
    abs_now = _abs_minutes(current_day, current_minute)
    eligible = is_threat_clock_eligible(sess, q, dossier)
    climax = copy.deepcopy(dossier.get("climax_spec") or {})
    clk = _ensure_clock_dict(climax, eligible)
    changed = False
    turn_num = int(eff_turn if eff_turn is not None else db.get_effective_session_turn(session_id, sess=sess, conn=conn))
    merged_events = list(dossier.get("state_events") or [])

    if int(dossier.get("engaged_flag") or 0) == 0:
        merged_events = _merge_clock_state_event(merged_events, turn_num, "engaged_flag", 0, 1)
        changed = True
    if clk.get("last_tick_minute_abs") is None:
        prev_c = copy.deepcopy(climax)
        clk["last_tick_minute_abs"] = abs_now
        clk["pending_minutes"] = 0
        climax["threat_clock"] = clk
        merged_events = _merge_clock_state_event(merged_events, turn_num, "climax_spec", prev_c, climax)
        changed = True
    else:
        climax["threat_clock"] = clk

    if changed:
        db.upsert_quest_dossier(
            session_id,
            quest_id,
            engaged_flag=1,
            climax_spec=climax,
            state_events=merged_events,
            turn_number=turn_num,
            conn=conn,
        )
    return changed


def _apply_threshold_consequences(
    session_id: int,
    dossier: Dict[str, Any],
    quest: Optional[Dict[str, Any]],
    sess: Dict[str, Any],
    climax: Dict[str, Any],
    clk: Dict[str, Any],
    eff_turn: int,
    conn: Any = None,
    prev_climax: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Applies Q9/E5 threshold escalation when filled crosses 2, 4, or 6."""
    import db

    qid = str(dossier.get("quest_id") or "")
    lang = normalize_quest_locale(sess.get("language") or "en")
    filled = int(clk.get("filled") or 0)
    crossed = list(clk.get("crossed_thresholds") or [])
    directives: List[str] = []
    notes: List[str] = []
    events: List[Dict[str, Any]] = []

    leads = [dict(l) for l in (dossier.get("leads_graph") or []) if isinstance(l, dict)]
    leads_changed = False
    new_alert = int(dossier.get("alert_level") or 0)
    alert_changed = False
    sync_needed = False

    if filled >= 2 and 2 not in crossed:
        crossed.append(2)
        th2 = get_threat_threshold_text(2, lang=lang)
        if th2.get("directive"):
            directives.append(th2["directive"])
        notes.append(th2.get("title") or "2/6 Closing Window")

    if filled >= 4 and 4 not in crossed:
        crossed.append(4)
        th4 = get_threat_threshold_text(4, lang=lang)
        # E5 Anti-Lockout: never chill the last open clue source!
        stages = [dict(s) for s in (climax.get("main_stages") or []) if isinstance(s, dict)]
        chilled = False
        for s_idx, st in enumerate(stages):
            if str(st.get("status") or "").lower() != "active" or st.get("is_climax_stage"):
                continue
            sources = [dict(src) for src in (st.get("clue_sources") or []) if isinstance(src, dict)]
            open_indices = [i for i, src in enumerate(sources) if str(src.get("status") or "open").lower() == "open"]
            if len(open_indices) >= 2:
                # Prefer burning a secondary open source so the primary or remaining source stays open
                victim_i = open_indices[-1]
                sources[victim_i]["status"] = "cold"
                st["clue_sources"] = sources
                stages[s_idx] = st
                climax["main_stages"] = stages
                chilled = True
                sync_needed = True
                src_loc = sources[victim_i].get("location") or ""
                from mechanics.world.locations.hierarchy import get_clean_leaf_location
                clean_leaf = get_clean_leaf_location(src_loc, default="source")
                events.append({"type": "lead_cold", "param": clean_leaf, "threshold": 4})
                notes.append(f"Lead gone cold ({clean_leaf})")
            break

        if not chilled:
            # Fallback 1: lose one active threatened Optional
            for li, ld in enumerate(leads):
                if (
                    ld.get("is_optional")
                    and str(ld.get("role") or "").lower() == "threatened"
                    and str(ld.get("status") or "active").lower() == "active"
                ):
                    ld["status"] = "failed"
                    ld["failed"] = True
                    leads[li] = ld
                    leads_changed = True
                    sync_needed = True
                    opt_title = str(ld.get("label") or ld.get("title") or "Optional")
                    events.append({"type": "threatened_lost", "param": opt_title, "threshold": 4})
                    notes.append(f"Threatened objective lost: {opt_title}")
                    chilled = True
                    break

        if not chilled:
            # Fallback 2: +1 alert_level
            max_alert = int(dossier.get("max_alert") or 3)
            if new_alert < max_alert:
                new_alert += 1
                alert_changed = True
                events.append({"type": "alert_up", "param": f"{new_alert}/{max_alert}", "threshold": 4})
                notes.append(f"Opposition Alert +1 ({new_alert}/{max_alert})")

        if th4.get("directive"):
            directives.append(th4["directive"])

    if filled >= 6 and 6 not in crossed:
        crossed.append(6)
        th6 = get_threat_threshold_text(6, lang=lang)
        clk["world_scar_pending"] = True
        climax["escalated"] = True
        scen_key = str(sess.get("scenario") or "fantasy")
        is_combat_capable = (
            not scenario_data.is_non_combat_scenario(scen_key)
            and str(dossier.get("engine") or "").upper() != "INTIMATE_LIAISON"
        )
        if is_combat_capable:
            clk["reinforced"] = True
            reinf_name = ""
            reinf = [dict(r) for r in (climax.get("reinforcements") or []) if isinstance(r, dict)]
            if not any(r.get("from_threat_clock") for r in reinf):
                climax_loc = str(climax.get("target_location") or climax.get("location") or "")
                chapter_num = int(
                    sess.get("current_chapter")
                    or sess.get("chapter")
                    or sess.get("chapter_number")
                    or climax.get("chapter")
                    or 1
                )
                try:
                    from mechanics.combat.enemies import generate_scenario_enemy
                    reinf_foe = generate_scenario_enemy(
                        scenario=scen_key,
                        location=climax_loc,
                        chapter=chapter_num,
                        language=lang,
                        exact_tier=2,
                    )
                except Exception as exc:
                    log.warning("generate_scenario_enemy failed in threat_clock: %s", exc)
                    reinf_foe = {
                        "name": "Clockwork Vanguard Detail" if "fantasy" not in scen_key else "Reinforced Sentinel Guard",
                        "hp": 40,
                        "max_hp": 40,
                    }
                reinf_foe["from_threat_clock"] = True
                reinf_foe["tier_label"] = "Threat Clock Reinforcement"
                reinf_name = str(reinf_foe.get("name") or "")
                reinf.append(reinf_foe)
                climax["reinforcements"] = reinf
            events.append({"type": "reinforced", "param": reinf_name, "threshold": 6})
            notes.append(th6.get("title") or "6/6 Climax Reinforced")
            if th6.get("directive"):
                directives.append(th6["directive"])
        else:
            events.append({"type": "alert_up", "param": "Climax Escalation", "threshold": 6})
            notes.append("6/6 Maximum Escalation")

    clk["crossed_thresholds"] = sorted(set(crossed))
    if events:
        clk["last_consequence_event"] = events[-1]
        formatted_note = format_threat_consequence(events[-1], lang=lang)
        if formatted_note:
            clk["last_consequence_note"] = formatted_note[:160]
    elif notes:
        clk["last_consequence_note"] = "; ".join(notes)[:160]
    climax["threat_clock"] = clk

    merged_events = list(dossier.get("state_events") or [])
    if prev_climax is not None:
        merged_events = _merge_clock_state_event(merged_events, eff_turn, "climax_spec", prev_climax, climax)
    if leads_changed:
        merged_events = _merge_clock_state_event(merged_events, eff_turn, "leads_graph", list(dossier.get("leads_graph") or []), leads)
    if alert_changed:
        merged_events = _merge_clock_state_event(merged_events, eff_turn, "alert_level", int(dossier.get("alert_level") or 0), new_alert)

    saved = db.upsert_quest_dossier(
        session_id,
        qid,
        alert_level=new_alert if alert_changed else None,
        leads_graph=leads if leads_changed else None,
        climax_spec=climax,
        state_events=merged_events,
        turn_number=eff_turn,
        conn=conn,
    )
    if sync_needed and saved:
        try:
            db.sync_quest_projection_from_dossier(session_id, qid, dossier=saved, conn=conn)
        except Exception as exc:
            log.warning("sync_quest_projection_from_dossier failed inside threat_clock for %s: %s", qid, exc)

    return {"directives": directives, "notes": notes, "clock": clk}


def _is_v2_dossier_dict(dossier: Optional[dict[str, Any]]) -> bool:
    if not isinstance(dossier, dict):
        return False
    climax = dossier.get("climax_spec")
    if not isinstance(climax, dict):
        return False
    try:
        schema_ver = int(climax.get("schema_version") or 1)
    except (TypeError, ValueError):
        schema_ver = 1
    return schema_ver >= 2 and isinstance(climax.get("situation_graph"), dict)


def advance_threat_clock_by_segments(
    session_id: int,
    quest_id: str,
    *,
    delta: int = 1,
    reason: str = "scene_friction",
    turn_number: int = 0,
    conn: Any = None,
) -> Dict[str, Any]:
    """Advance an engaged, eligible, unpaused Story Quest Threat Clock by `delta` segments."""
    import db

    sid = int(session_id or 0)
    qid = str(quest_id or "").strip()
    eff_delta = int(delta or 0)
    if sid <= 0 or not qid or eff_delta <= 0:
        return {
            "ticked": False,
            "ticks_added": 0,
            "reason": str(reason or "no_op"),
            "directives": [],
            "notes": [],
        }

    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return advance_threat_clock_by_segments(
                sid,
                qid,
                delta=eff_delta,
                reason=reason,
                turn_number=turn_number,
                conn=uow_conn,
            )

    sess = db.get_session_meta(sid) or {}
    q = db.get_minimal_story_quest(sid, qid, conn=conn)
    dossier = db.get_quest_dossier(sid, qid, conn=conn)
    if not dossier:
        return {
            "ticked": False,
            "ticks_added": 0,
            "reason": "no_dossier",
            "directives": [],
            "notes": [],
        }

    if _is_v2_dossier_dict(dossier):
        from mechanics.narrative.quests.heat_engine import (
            HEAT_MAX_SEGMENTS,
            _ensure_heat_dict,
            adjust_quest_heat,
            is_heat_eligible,
        )

        if not is_heat_eligible(sess, q, dossier):
            return {
                "ticked": False,
                "ticks_added": 0,
                "eligible": False,
                "directives": [],
                "notes": [],
            }
        climax_v2 = dossier.get("climax_spec") or {}
        sg_v2 = climax_v2.get("situation_graph") or {}
        heat_v2 = _ensure_heat_dict(dict(sg_v2), True, default_time_pressure=True)
        legacy_clk_v2 = climax_v2.get("threat_clock") if isinstance(climax_v2.get("threat_clock"), dict) else {}
        is_engaged_v2 = bool(heat_v2.get("engaged") or int(dossier.get("engaged_flag") or 0) != 0)
        if not is_engaged_v2:
            return {
                "ticked": False,
                "ticks_added": 0,
                "unengaged": True,
                "directives": [],
                "notes": [],
            }
        in_cbt_v2 = _is_in_climax_combat(sess, qid, climax_v2)
        if heat_v2.get("paused") or legacy_clk_v2.get("paused_by_breakthrough") or in_cbt_v2:
            return {
                "ticked": False,
                "ticks_added": 0,
                "paused": True,
                "directives": [],
                "notes": [],
            }
        eff_turn_v2 = int(turn_number if turn_number else db.get_effective_session_turn(sid, sess=sess, conn=conn))
        res_h = adjust_quest_heat(
            sid,
            qid,
            eff_delta,
            reason=reason,
            turn_number=eff_turn_v2,
            conn=conn,
        )
        added_v2 = max(0, int(res_h.get("delta") or 0))
        return {
            "ticked": bool(res_h.get("changed") and added_v2 > 0),
            "ticks_added": added_v2,
            "old_filled": int(res_h.get("old_filled", res_h.get("filled") or 0)),
            "filled": int(res_h.get("filled") or 0),
            "max_segments": int(res_h.get("max_segments") or HEAT_MAX_SEGMENTS),
            "reason": str(reason or "scene_friction"),
            "clock": res_h.get("heat"),
            "directives": list(res_h.get("directives") or []),
            "notes": list(res_h.get("directives") or []),
        }

    if not is_threat_clock_eligible(sess, q, dossier):
        return {
            "ticked": False,
            "ticks_added": 0,
            "eligible": False,
            "directives": [],
            "notes": [],
        }

    if int(dossier.get("engaged_flag") or 0) == 0:
        return {
            "ticked": False,
            "ticks_added": 0,
            "unengaged": True,
            "directives": [],
            "notes": [],
        }

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    clk = _ensure_clock_dict(climax, True)
    in_combat = _is_in_climax_combat(sess, qid, climax)
    if clk.get("paused_by_breakthrough") or clk.get("paused") or in_combat:
        return {
            "ticked": False,
            "ticks_added": 0,
            "paused": True,
            "clock": clk,
            "directives": [],
            "notes": [],
        }

    old_filled = int(clk["filled"])
    max_seg = int(clk["max_segments"])
    new_filled = min(max_seg, old_filled + eff_delta)
    ticks_added = max(0, new_filled - old_filled)
    if ticks_added <= 0:
        return {
            "ticked": False,
            "ticks_added": 0,
            "old_filled": old_filled,
            "filled": old_filled,
            "max_segments": max_seg,
            "reason": str(reason or "scene_friction"),
            "clock": clk,
            "directives": [],
            "notes": [],
        }

    clk["filled"] = new_filled
    clk["pushed_back"] = False
    climax["threat_clock"] = clk
    eff_turn = int(turn_number if turn_number else db.get_effective_session_turn(sid, sess=sess, conn=conn))
    cons_res = _apply_threshold_consequences(
        session_id=sid,
        dossier=dossier,
        quest=q,
        sess=sess,
        climax=climax,
        clk=clk,
        eff_turn=eff_turn,
        conn=conn,
        prev_climax=prev_climax,
    )
    final_clk = cons_res.get("clock") or clk
    return {
        "ticked": True,
        "ticks_added": ticks_added,
        "old_filled": old_filled,
        "filled": int(final_clk.get("filled", new_filled)),
        "max_segments": max_seg,
        "reason": str(reason or "scene_friction"),
        "clock": final_clk,
        "directives": list(cons_res.get("directives") or []),
        "notes": list(cons_res.get("notes") or []),
    }


def _tick_threat_clock_v1(
    session_id: int,
    new_day: int,
    new_minute: int,
    *,
    turn_number: Optional[int] = None,
    conn: Any = None,
) -> Dict[str, Any]:
    """Legacy v1 Threat Clock tick (1 tick per 240 in-game minutes)."""
    import db

    if not session_id:
        return {"ticked": False, "ticks_added": 0, "directives": []}
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return _tick_threat_clock_v1(
                session_id,
                new_day,
                new_minute,
                turn_number=turn_number,
                conn=uow_conn,
            )
    sess = db.get_session_meta(session_id) or {}
    sq = db.get_minimal_story_quest(session_id, None, conn=conn)
    if not sq:
        return {"ticked": False, "ticks_added": 0, "directives": []}
    qid = str(sq.get("quest_id") or "")
    dossier = db.get_quest_dossier(session_id, qid, conn=conn)
    if not dossier or not is_threat_clock_eligible(sess, sq, dossier):
        return {"ticked": False, "ticks_added": 0, "directives": []}

    climax = copy.deepcopy(dossier.get("climax_spec") or {})
    clk_pre = _ensure_clock_dict(climax, True)
    _in_combat = _is_in_climax_combat(sess, qid, climax)
    if clk_pre.get("paused_by_breakthrough") or clk_pre.get("paused") or _in_combat:
        return {
            "ticked": False,
            "ticks_added": 0,
            "paused": True,
            "paused_by_breakthrough": bool(clk_pre.get("paused_by_breakthrough")),
            "paused_climax_combat": bool(_in_combat),
            "clock": clk_pre,
            "directives": [],
        }

    # E1: never tick before chapter engagement
    if int(dossier.get("engaged_flag") or 0) == 0:
        return {"ticked": False, "ticks_added": 0, "unengaged": True, "directives": []}

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    clk = _ensure_clock_dict(climax, True)
    abs_now = _abs_minutes(new_day, new_minute)
    eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(session_id, sess=sess, conn=conn))

    last_abs = clk.get("last_tick_minute_abs")
    if last_abs is None:
        clk["last_tick_minute_abs"] = abs_now
        clk["pending_minutes"] = 0
        climax["threat_clock"] = clk
        merged_events = _merge_clock_state_event(
            list(dossier.get("state_events") or []),
            eff_turn,
            "climax_spec",
            prev_climax,
            climax,
        )
        db.upsert_quest_dossier(
            session_id,
            qid,
            climax_spec=climax,
            state_events=merged_events,
            turn_number=eff_turn,
            conn=conn,
        )
        return {"ticked": False, "ticks_added": 0, "initialized": True, "clock": clk, "directives": []}

    delta = max(0, abs_now - int(last_abs))
    if delta <= 0:
        return {"ticked": False, "ticks_added": 0, "clock": clk, "directives": []}

    old_filled = int(clk["filled"])
    max_seg = int(clk["max_segments"])
    pending_before = int(clk.get("pending_minutes") or 0)
    base_total = pending_before + delta
    base_ticks = base_total // THREAT_CLOCK_MINUTES_PER_TICK
    base_rem = base_total % THREAT_CLOCK_MINUTES_PER_TICK
    base_filled = min(max_seg, old_filled + base_ticks)

    conv_mult = 1.0
    conv_titles: List[str] = []
    conv_applied = False
    conv_capped = False
    try:
        from mechanics.system.calendar_context import _detect_session_stasis, resolve_session_festival_context
        from mechanics.world.calendar import SPIRIT_REALM_ID, normalize_seasonal_intensity
        from mechanics.world.locations.realms import get_node_realm_id, get_realm_time_scale

        scen_key = str(sess.get("scenario") or "fantasy")
        curr_nid = str(sess.get("current_node_id") or "").strip()
        in_stasis = bool(_detect_session_stasis(sess))
        if not in_stasis and curr_nid:
            if float(get_realm_time_scale(session_id, curr_nid)) <= 0.0 or str(get_node_realm_id(session_id, curr_nid) or "") == SPIRIT_REALM_ID:
                in_stasis = True
        if (not in_stasis) and scenario_data.is_combat_enabled(scen_key):
            intensity = normalize_seasonal_intensity(sess.get("seasonal_mechanics_intensity"))
            if intensity != "cozy":
                f_ctx = resolve_session_festival_context(
                    session_id,
                    sess,
                    current_day=int(new_day or 1),
                    include_birthdays=False,
                )
                if not f_ctx.get("is_temporal_stasis"):
                    occult_evs = [
                        ev
                        for ev in ((f_ctx.get("festival_bundle") or {}).get("occult_events") or ())
                        if isinstance(ev, dict) and not ev.get("is_masked_omen")
                    ]
                    if occult_evs:
                        conv_mult = 1.5 if intensity == "harsh" else 1.25
                        conv_titles = [
                            str(ev.get("title") or "").strip()
                            for ev in occult_evs
                            if str(ev.get("title") or "").strip()
                        ]
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        conv_mult = 1.0

    if conv_mult > 1.0:
        eff_delta = int(round(delta * conv_mult))
        scaled_total = pending_before + eff_delta
        scaled_ticks = scaled_total // THREAT_CLOCK_MINUTES_PER_TICK
        rem = scaled_total % THREAT_CLOCK_MINUTES_PER_TICK
        non_lethal_cap = max(base_filled, max_seg - 1)
        new_filled = min(non_lethal_cap, old_filled + scaled_ticks)
        conv_applied = new_filled > base_filled or (scaled_total > base_total)
        conv_capped = (old_filled + scaled_ticks) >= max_seg and new_filled < max_seg
    else:
        rem = base_rem
        new_filled = base_filled

    clk["last_tick_minute_abs"] = abs_now
    clk["pending_minutes"] = rem
    clk["filled"] = new_filled
    if new_filled > old_filled:
        clk["pushed_back"] = False
    climax["threat_clock"] = clk

    cons_res = _apply_threshold_consequences(
        session_id=session_id,
        dossier=dossier,
        quest=sq,
        sess=sess,
        climax=climax,
        clk=clk,
        eff_turn=eff_turn,
        conn=conn,
        prev_climax=prev_climax,
    )
    out_directives = list(cons_res.get("directives") or [])
    if conv_applied and (new_filled > old_filled or conv_capped):
        conv_lbl = conv_titles[0] if conv_titles else "an occult convergence"
        if conv_capped:
            out_directives.append(
                f"[CONVERGENCE WARNING]: The ominous pressure of {conv_lbl} drives the looming crisis to the very brink — move decisively before the final threshold breaks."
            )
        elif new_filled > base_filled:
            out_directives.append(
                f"[CONVERGENCE WARNING]: {conv_lbl} quickens unseen currents, tightening the pressure around this unfolding crisis."
            )
    return {
        "ticked": new_filled > old_filled,
        "ticks_added": max(0, new_filled - old_filled),
        "filled": new_filled,
        "max_segments": clk["max_segments"],
        "convergence_accelerated": conv_applied,
        "clock": cons_res.get("clock") or clk,
        "directives": out_directives,
        "notes": cons_res.get("notes") or [],
    }


def tick_threat_clock(
    session_id: int,
    new_day: int,
    new_minute: int,
    *,
    turn_number: Optional[int] = None,
    conn: Any = None,
) -> Dict[str, Any]:
    """
    Advances the active chapter's Threat Clock (delegates v2 dossiers to `heat_engine.tick_quest_heat`
    and preserves legacy v1 ticking at 1 tick per 240 in-game minutes).
    """
    import db

    if not session_id:
        return {"ticked": False, "ticks_added": 0, "directives": []}
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return tick_threat_clock(
                session_id,
                new_day,
                new_minute,
                turn_number=turn_number,
                conn=uow_conn,
            )
    sq = db.get_minimal_story_quest(session_id, None, conn=conn)
    if sq:
        qid = str(sq.get("quest_id") or "")
        dossier = db.get_quest_dossier(session_id, qid, conn=conn)
        if _is_v2_dossier_dict(dossier):
            from mechanics.narrative.quests.heat_engine import tick_quest_heat

            return tick_quest_heat(
                session_id,
                new_day,
                new_minute,
                turn_number=turn_number,
                conn=conn,
            )
    return _tick_threat_clock_v1(
        session_id,
        new_day,
        new_minute,
        turn_number=turn_number,
        conn=conn,
    )


def decrement_threat_clock(
    session_id: int,
    quest_id: str,
    delta: int = 1,
    *,
    turn_number: Optional[int] = None,
    conn: Any = None,
) -> Optional[Dict[str, Any]]:
    """Q8: Completing a main stage takes back 1 Threat Clock tick (`max(0, filled - 1)`)."""
    import db

    if not session_id or not quest_id:
        return None
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return decrement_threat_clock(
                session_id,
                quest_id,
                delta=delta,
                turn_number=turn_number,
                conn=uow_conn,
            )
    sess = db.get_session_meta(session_id) or {}
    q = db.get_minimal_story_quest(session_id, quest_id, conn=conn)
    dossier = db.get_quest_dossier(session_id, quest_id, conn=conn)
    if _is_v2_dossier_dict(dossier):
        from mechanics.narrative.quests.heat_engine import adjust_quest_heat

        res = adjust_quest_heat(
            session_id,
            quest_id,
            -max(1, int(delta or 1)),
            reason="stage_complete",
            turn_number=turn_number,
            conn=conn,
        )
        return res.get("heat") if res.get("eligible") else None
    if not dossier or not is_threat_clock_eligible(sess, q, dossier):
        return None
    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    clk = _ensure_clock_dict(climax, True)
    old_filled = int(clk["filled"])
    new_filled = max(0, old_filled - max(1, int(delta or 1)))
    if new_filled == old_filled:
        return clk
    clk["filled"] = new_filled
    climax["threat_clock"] = clk
    eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(session_id, sess=sess, conn=conn))
    db.append_dossier_state_event(session_id, quest_id, eff_turn, "climax_spec", prev_climax, climax, conn=conn)
    db.upsert_quest_dossier(session_id, quest_id, climax_spec=climax, conn=conn)
    return clk


def apply_optional_pushback_to_climax(
    climax: Dict[str, Any],
    *,
    delta: int = 1,
    clear_base_guards: bool = False,
    clock_eligible: bool = True,
) -> Dict[str, Any]:
    """Mutates `climax` in-place for `aid`/`bypass` counter-play (`F-4` safe reinforcement stripping)."""
    reinf = [dict(r) for r in (climax.get("reinforcements") or []) if isinstance(r, dict)]
    eff_delta = max(1, int(delta or 1))
    removed_clock = 0
    kept_reinf: List[Dict[str, Any]] = []
    stripped_names: List[str] = []
    for r in reinf:
        if r.get("from_rush"):
            kept_reinf.append(r)
        elif r.get("from_threat_clock"):
            if removed_clock < eff_delta:
                removed_clock += 1
                stripped_names.append(str(r.get("name") or ""))
            else:
                kept_reinf.append(r)
        elif clear_base_guards:
            stripped_names.append(str(r.get("name") or ""))
        else:
            kept_reinf.append(r)
    climax["reinforcements"] = kept_reinf
    if clear_base_guards and not any(r.get("from_rush") for r in kept_reinf):
        climax["rush_un_nerfed_buffs"] = {}

    if not clock_eligible:
        return {
            "pushed_back": False,
            "old_filled": 0,
            "filled": 0,
            "stripped_reinforcements": stripped_names,
            "clock": climax.get("threat_clock"),
        }

    clk = _ensure_clock_dict(climax, True)
    old_filled = int(clk["filled"])
    new_filled = max(0, old_filled - eff_delta)
    pushed_back = new_filled < old_filled
    clk["filled"] = new_filled
    if pushed_back:
        clk["pushed_back"] = True
    clk["crossed_thresholds"] = [int(t) for t in (clk.get("crossed_thresholds") or []) if int(t) <= new_filled]
    clk["world_scar_pending"] = bool(new_filled >= int(clk.get("max_segments") or THREAT_CLOCK_MAX_SEGMENTS))
    clk["reinforced"] = any(bool(r.get("from_threat_clock")) for r in kept_reinf)
    climax["threat_clock"] = clk
    return {
        "pushed_back": pushed_back,
        "old_filled": old_filled,
        "filled": new_filled,
        "stripped_reinforcements": stripped_names,
        "clock": clk,
    }


def pushback_threat_clock_from_optional(
    session_id: int,
    quest_id: str,
    delta: int = 1,
    *,
    clear_base_guards: bool = False,
    turn_number: Optional[int] = None,
    conn: Any = None,
) -> Dict[str, Any]:
    """D5: Decrements the active chapter's Threat Clock by `delta` and strips `<=delta` `from_threat_clock` adds."""
    import db

    if not session_id or not quest_id:
        return {"pushed_back": False, "filled": 0, "stripped_reinforcements": []}
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return pushback_threat_clock_from_optional(
                session_id,
                quest_id,
                delta=delta,
                clear_base_guards=clear_base_guards,
                turn_number=turn_number,
                conn=uow_conn,
            )
    sess = db.get_session_meta(session_id) or {}
    q = db.get_minimal_story_quest(session_id, quest_id, conn=conn)
    dossier = db.get_quest_dossier(session_id, quest_id, conn=conn)
    if not dossier:
        return {"pushed_back": False, "filled": 0, "stripped_reinforcements": []}
    if _is_v2_dossier_dict(dossier):
        from mechanics.narrative.quests.heat_engine import adjust_quest_heat

        res = adjust_quest_heat(
            session_id,
            quest_id,
            -max(1, int(delta or 1)),
            reason="optional_pushback",
            clear_base_guards=clear_base_guards,
            turn_number=turn_number,
            conn=conn,
        )
        return {
            "pushed_back": bool(res.get("changed")),
            "old_filled": int(res.get("old_filled", res.get("filled") or 0)),
            "filled": int(res.get("filled") or 0),
            "stripped_reinforcements": list(res.get("stripped_reinforcements") or []),
            "clock": res.get("heat"),
        }
    eligible = is_threat_clock_eligible(sess, q, dossier)
    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    res = apply_optional_pushback_to_climax(
        climax,
        delta=delta,
        clear_base_guards=clear_base_guards,
        clock_eligible=eligible,
    )
    if climax != prev_climax:
        eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(session_id, sess=sess, conn=conn))
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "climax_spec", prev_climax, climax, conn=conn)
        db.upsert_quest_dossier(session_id, quest_id, climax_spec=climax, conn=conn)
    return res


def _is_decisive_vanguard_or_boss_victory(enemies: Optional[list[dict[str, Any]]] | Any) -> bool:
    for foe in enemies or ():
        if not isinstance(foe, dict):
            continue
        tier_low = str(foe.get("tier") or "").strip().lower()
        try:
            tier_rank = int(foe.get("tier_rank") or 0)
        except (TypeError, ValueError):
            tier_rank = 0
        if (
            tier_low in ("boss", "miniboss", "vanguard", "elite")
            or tier_rank >= 3
            or foe.get("is_boss")
            or foe.get("is_climax_boss")
            or foe.get("is_site_locus_boss")
            or foe.get("is_vanguard")
            or foe.get("from_threat_clock")
        ):
            return True
    return False


def adjust_threat_clock_for_combat(
    session_id: int,
    outcome: str,
    *,
    enemies: Any = (),
    turn_number: Optional[int] = None,
    persist_db: bool = True,
    conn: Any = None,
) -> Dict[str, Any]:
    """Adjust an eligible active story-quest Threat Clock for combat outcome.

    - `defeat_extracted`: `+1` segment (clamped `[0, max_segments]`)
    - decisive vanguard/boss `victory`: `-1` segment (clamped `[0, max_segments]`)
    Performs zero SQLite mutations when `persist_db=False`.
    """
    import db

    clean_outcome = str(outcome or "").strip().lower()
    if clean_outcome == "defeat_extracted":
        desired_delta = 1
    elif clean_outcome == "victory" and _is_decisive_vanguard_or_boss_victory(enemies):
        desired_delta = -1
    else:
        return {"eligible": False, "delta": 0, "filled": 0, "max_segments": THREAT_CLOCK_MAX_SEGMENTS, "persisted": False}

    sid = int(session_id or 0)
    if sid <= 0:
        return {"eligible": False, "delta": 0, "filled": 0, "max_segments": THREAT_CLOCK_MAX_SEGMENTS, "persisted": False}

    if persist_db and conn is None:
        with db.UnitOfWork() as uow_conn:
            return adjust_threat_clock_for_combat(
                sid,
                clean_outcome,
                enemies=enemies,
                turn_number=turn_number,
                persist_db=True,
                conn=uow_conn,
            )

    sess = db.get_session_meta(sid) or {}
    sq = db.get_minimal_story_quest(sid, None, conn=conn)
    if not sq:
        return {"eligible": False, "delta": 0, "filled": 0, "max_segments": THREAT_CLOCK_MAX_SEGMENTS, "persisted": False}
    qid = str(sq.get("quest_id") or "")
    dossier = db.get_quest_dossier(sid, qid, conn=conn)
    if _is_v2_dossier_dict(dossier):
        from mechanics.narrative.quests.heat_engine import (
            HEAT_MAX_SEGMENTS,
            adjust_quest_heat,
            is_heat_eligible,
        )

        if not is_heat_eligible(sess, sq, dossier):
            return {"eligible": False, "delta": 0, "filled": 0, "max_segments": HEAT_MAX_SEGMENTS, "persisted": False}
        if not persist_db:
            sg_h = ((dossier.get("climax_spec") or {}).get("situation_graph") or {}).get("heat") or {}
            old_h = int(sg_h.get("filled") or 0)
            max_h = int(sg_h.get("max_segments") or HEAT_MAX_SEGMENTS)
            target_h = max(0, min(max_h, old_h + desired_delta))
            return {
                "eligible": True,
                "quest_id": qid,
                "delta": target_h - old_h,
                "old_filled": old_h,
                "filled": target_h,
                "max_segments": max_h,
                "persisted": False,
            }
        res_h = adjust_quest_heat(
            sid,
            qid,
            desired_delta,
            reason=f"combat_{clean_outcome}",
            turn_number=turn_number,
            conn=conn,
        )
        return {
            "eligible": bool(res_h.get("eligible")),
            "quest_id": qid,
            "delta": int(res_h.get("delta") or 0),
            "old_filled": int(res_h.get("old_filled", res_h.get("filled") or 0)),
            "filled": int(res_h.get("filled") or 0),
            "max_segments": int(res_h.get("max_segments") or HEAT_MAX_SEGMENTS),
            "notes": list(res_h.get("directives") or []),
            "persisted": bool(res_h.get("changed")),
        }
    if not dossier or not is_threat_clock_eligible(sess, sq, dossier):
        return {"eligible": False, "delta": 0, "filled": 0, "max_segments": THREAT_CLOCK_MAX_SEGMENTS, "persisted": False}

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    clk = _ensure_clock_dict(climax, True)
    old_filled = int(clk["filled"])
    max_seg = int(clk["max_segments"])
    target_filled = max(0, min(max_seg, old_filled + desired_delta))
    actual_delta = target_filled - old_filled
    if actual_delta == 0:
        return {
            "eligible": True,
            "quest_id": qid,
            "delta": 0,
            "old_filled": old_filled,
            "filled": old_filled,
            "max_segments": max_seg,
            "persisted": False,
        }

    if not persist_db:
        return {
            "eligible": True,
            "quest_id": qid,
            "delta": actual_delta,
            "old_filled": old_filled,
            "filled": target_filled,
            "max_segments": max_seg,
            "persisted": False,
        }

    eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(sid, sess=sess, conn=conn))
    if actual_delta > 0:
        clk["filled"] = target_filled
        clk["pushed_back"] = False
        climax["threat_clock"] = clk
        cons_res = _apply_threshold_consequences(
            session_id=sid,
            dossier=dossier,
            quest=sq,
            sess=sess,
            climax=climax,
            clk=clk,
            eff_turn=eff_turn,
            conn=conn,
            prev_climax=prev_climax,
        )
        final_clk = cons_res.get("clock") or clk
        return {
            "eligible": True,
            "quest_id": qid,
            "delta": actual_delta,
            "old_filled": old_filled,
            "filled": int(final_clk.get("filled", target_filled)),
            "max_segments": max_seg,
            "notes": cons_res.get("notes") or [],
            "persisted": True,
        }

    updated_clk = decrement_threat_clock(sid, qid, delta=abs(actual_delta), turn_number=eff_turn, conn=conn) or clk
    return {
        "eligible": True,
        "quest_id": qid,
        "delta": actual_delta,
        "old_filled": old_filled,
        "filled": int(updated_clk.get("filled", target_filled)),
        "max_segments": max_seg,
        "persisted": True,
    }


def _apply_opening_hook_threat_clock_delta_v1(
    session_id: int,
    delta: int,
    *,
    current_day: int,
    current_minute: int,
    conn: Any = None,
) -> Dict[str, Any]:
    """Apply a one-shot deferred opening-hook Threat Clock delta without flipping `engaged_flag`.

    Preserves E1 gating in `tick_threat_clock()` so unengaged chapters never accumulate time ticks.
    """
    import db

    sid = int(session_id or 0)
    eff_delta = int(delta or 0)
    if sid <= 0 or eff_delta <= 0:
        return {"applied": False, "delta": 0, "reason": "no_op"}

    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return _apply_opening_hook_threat_clock_delta_v1(
                sid,
                eff_delta,
                current_day=current_day,
                current_minute=current_minute,
                conn=uow_conn,
            )

    sess = db.get_session_meta(sid) or {}
    sq = db.get_minimal_story_quest(sid, None, conn=conn)
    if not sq:
        return {"applied": False, "delta": 0, "reason": "no_story_quest"}
    qid = str(sq.get("quest_id") or "")
    dossier = db.get_quest_dossier(sid, qid, conn=conn)
    if not dossier or not is_threat_clock_eligible(sess, sq, dossier):
        return {"applied": False, "delta": 0, "reason": "ineligible"}

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    clk = _ensure_clock_dict(climax, True)
    if clk.get("opening_hook_delta_applied"):
        return {
            "applied": False,
            "delta": 0,
            "already_applied": True,
            "quest_id": qid,
            "filled": int(clk["filled"]),
            "max_segments": int(clk["max_segments"]),
            "clock": clk,
        }

    old_filled = int(clk["filled"])
    max_seg = int(clk["max_segments"])
    target_filled = max(0, min(max_seg, old_filled + eff_delta))
    actual_delta = target_filled - old_filled
    clk["filled"] = target_filled
    clk["opening_hook_delta_applied"] = True
    if actual_delta > 0:
        clk["pushed_back"] = False
    climax["threat_clock"] = clk

    eff_turn = int(db.get_effective_session_turn(sid, sess=sess, conn=conn))
    _ = (current_day, current_minute)
    cons_res = _apply_threshold_consequences(
        session_id=sid,
        dossier=dossier,
        quest=sq,
        sess=sess,
        climax=climax,
        clk=clk,
        eff_turn=eff_turn,
        conn=conn,
        prev_climax=prev_climax,
    )
    final_clk = cons_res.get("clock") or clk
    return {
        "applied": actual_delta > 0,
        "delta": actual_delta,
        "old_filled": old_filled,
        "filled": int(final_clk.get("filled", target_filled)),
        "max_segments": max_seg,
        "quest_id": qid,
        "clock": final_clk,
        "notes": cons_res.get("notes") or [],
        "directives": cons_res.get("directives") or [],
    }


def apply_opening_hook_threat_clock_delta(
    session_id: int,
    delta: int,
    *,
    current_day: int,
    current_minute: int,
    conn: Any = None,
) -> Dict[str, Any]:
    """Delegates v2 dossiers to `heat_engine.apply_opening_hook_heat_delta` (capped at 3) and preserves v1."""
    import db

    sid = int(session_id or 0)
    eff_delta = int(delta or 0)
    if sid <= 0 or eff_delta <= 0:
        return {"applied": False, "delta": 0, "reason": "no_op"}
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return apply_opening_hook_threat_clock_delta(
                sid,
                eff_delta,
                current_day=current_day,
                current_minute=current_minute,
                conn=uow_conn,
            )
    sq = db.get_minimal_story_quest(sid, None, conn=conn)
    if sq:
        qid = str(sq.get("quest_id") or "")
        dossier = db.get_quest_dossier(sid, qid, conn=conn)
        if _is_v2_dossier_dict(dossier):
            from mechanics.narrative.quests.heat_engine import apply_opening_hook_heat_delta

            return apply_opening_hook_heat_delta(
                sid,
                eff_delta,
                current_day=current_day,
                current_minute=current_minute,
                conn=conn,
            )
    return _apply_opening_hook_threat_clock_delta_v1(
        sid,
        eff_delta,
        current_day=current_day,
        current_minute=current_minute,
        conn=conn,
    )
