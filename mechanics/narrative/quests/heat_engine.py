"""Pure-first Layer-2 Unified Heat (0/6) engine for Truth Graph v2 quests.

Belongs here: eligibility predicates, Heat state normalization, action-driven
adjustments (companion rescue shield, secondary-anchor chilling with anti-softlock,
reversible 6->5 pushback, 6/6 story reinforcement vs. bounty fail-forward scar),
gentle 360-minute ticking on engaged urgent main_story quests, opening hook delta
capping (<=3), and pure node Heat overlay derivation for `slot_modifiers.py`.

Zero `fastapi`/`api` imports and zero `+DC` penalties.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import sqlite3
from typing import Any, Mapping, Sequence

from content import scenario_data

log = logging.getLogger(__name__)

HEAT_MAX_SEGMENTS = 6
HEAT_MINUTES_PER_TICK = 360
OPENING_HOOK_HEAT_CAP = 3

_SPIRIT_REALM_ID = "realm_veiled_spirit_world"

_OPPOSITION_ENGINES: frozenset[str] = frozenset({
    "MYSTERY_CASE",
    "HEIST_BREACH",
    "HUNT_CONTAINMENT",
    "CRISIS_DEFENSE",
})

_COZY_TRACK_EXACT: frozenset[str] = frozenset({
    "slice_of_life",
    "campus_slice",
    "campus_slice_of_life",
    "school_life",
    "school_errand",
    "campus_errand",
    "cozy",
    "errand",
    "academic",
    "academic_quest",
    "club_activity",
    "romance",
})

_COZY_TRACK_SUBSTRINGS: tuple[str, ...] = (
    "slice_of_life",
    "campus_slice",
    "school_life",
    "cozy",
)

_COZY_TAGS: frozenset[str] = frozenset({
    "slice_of_life",
    "cozy",
    "errand",
    "academic",
    "campus_slice_of_life",
    "school_life",
})

_AGENCY_OR_OPPOSITION_TOKENS: tuple[str, ...] = (
    "agency",
    "bureau",
    "anomalous",
    "mcb",
    "incursion",
    "containment",
    "cult",
    "cabal",
    "syndicate",
    "veil",
    "spirit_court",
)

_AGENCY_OR_OPPOSITION_RE: re.Pattern[str] = re.compile(
    r"(?:^|[^a-z0-9])(?:"
    + "|".join(re.escape(tok) for tok in _AGENCY_OR_OPPOSITION_TOKENS)
    + r")(?:$|[^a-z0-9])"
)

_MAIN_STORY_TIERS: frozenset[str] = frozenset({"story", "main_story"})
_BOUNTY_TIERS: frozenset[str] = frozenset({"bounty", "bounty_gig"})
_NON_HEAT_PREFIXES: tuple[str, ...] = ("SQ-PRO-", "RMR-", "MNR-", "MAND-")
_CAMPUS_PREFIXES: tuple[str, ...] = ("ACA-", "CLB-", "SCH-")
_TERMINAL_STATUSES: frozenset[str] = frozenset({"completed", "failed", "abandoned", "cancelled", "expired"})


def _parse_extra_dict(session: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return dict(extra)
    raw = session.get("extra_json")
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            return {}
    return {}


def _is_v2_dossier(dossier: Mapping[str, Any] | None) -> bool:
    if not isinstance(dossier, Mapping):
        return False
    climax = dossier.get("climax_spec")
    if not isinstance(climax, Mapping):
        return False
    try:
        schema_ver = int(climax.get("schema_version") or 1)
    except (TypeError, ValueError):
        schema_ver = 1
    return schema_ver >= 2 and isinstance(climax.get("situation_graph"), Mapping)


def _abs_minutes(day: int, minute: int) -> int:
    return (max(1, int(day or 1)) - 1) * 1440 + max(0, int(minute or 0))


def _is_main_story_tier(quest: Mapping[str, Any] | None, dossier: Mapping[str, Any] | None) -> bool:
    family = str((dossier or {}).get("family_tier") or "").strip().lower()
    return bool(family in _MAIN_STORY_TIERS or (isinstance(quest, Mapping) and quest.get("is_story_quest")))


def _is_explicit_cozy_marked(
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None,
    climax: Mapping[str, Any],
    sg: Mapping[str, Any],
) -> bool:
    for container in (quest, dossier, climax, sg):
        if isinstance(container, Mapping) and container.get("is_cozy"):
            return True
        if isinstance(container, Mapping):
            raw_tags = container.get("tags")
            if isinstance(raw_tags, (list, tuple, set)):
                for tag in raw_tags:
                    if str(tag or "").strip().lower() in _COZY_TAGS:
                        return True
    notes = str((quest or {}).get("quest_notes") or "").strip().lower()
    return any(tok in notes for tok in ("cozy:1", "slice_of_life:1", "heat:disabled"))


def _is_cozy_track(
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None,
    climax: Mapping[str, Any],
    sg: Mapping[str, Any],
) -> bool:
    for raw_val in (
        (quest or {}).get("quest_type"),
        (dossier or {}).get("track"),
        climax.get("track"),
        sg.get("track"),
        (dossier or {}).get("genre_family"),
        climax.get("genre_family"),
        sg.get("genre_family"),
    ):
        txt = str(raw_val or "").strip().lower()
        if not txt:
            continue
        norm = re.sub(r"[\s\-]+", "_", txt)
        if norm in _COZY_TRACK_EXACT:
            return True
        if any(tok in norm for tok in _COZY_TRACK_SUBSTRINGS):
            return True
    return False


def _has_agency_or_opposition_marker(
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None,
    climax: Mapping[str, Any],
    sg: Mapping[str, Any],
) -> bool:
    for container in (quest, dossier, climax, sg):
        if isinstance(container, Mapping) and (container.get("is_agency_quest") or container.get("is_adversarial")):
            return True
    haystack = " ".join(
        str(val or "").strip().lower()
        for val in (
            (quest or {}).get("quest_type"),
            (quest or {}).get("quest_notes"),
            (dossier or {}).get("track"),
            (dossier or {}).get("faction_scope"),
            (dossier or {}).get("faction_id"),
            climax.get("track"),
            climax.get("faction_scope"),
            climax.get("faction_id"),
            climax.get("opposition_faction"),
            sg.get("track"),
            sg.get("faction_scope"),
            sg.get("faction_id"),
            sg.get("opposition_faction"),
        )
        if val
    )
    return bool(_AGENCY_OR_OPPOSITION_RE.search(haystack))


def is_heat_eligible(
    session: Mapping[str, Any] | None,
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None,
) -> bool:
    """Return True only for opposition quests eligible for Unified Heat (0/6)."""
    if not isinstance(dossier, Mapping):
        return False

    family = str(dossier.get("family_tier") or "").strip().lower()
    qid = str((quest or {}).get("quest_id") or dossier.get("quest_id") or "").strip().upper()
    if qid.startswith(_NON_HEAT_PREFIXES) or family == "micro":
        return False

    if isinstance(session, Mapping) and session.get("endless_mode_unlocked"):
        return False

    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}

    is_story = _is_main_story_tier(quest, dossier)
    if is_story:
        ch = int(
            (session or {}).get("current_chapter")
            or (session or {}).get("chapter")
            or (session or {}).get("chapter_number")
            or climax.get("chapter")
            or 1
        )
        if not (1 <= ch < 11):
            return False

    engine = str(dossier.get("engine") or (quest or {}).get("engine") or "").strip().upper()
    if engine == "INTIMATE_LIAISON":
        return False

    if _is_explicit_cozy_marked(quest, dossier, climax, sg):
        return False

    scen_key = str((session or {}).get("scenario") or "").strip().lower()
    is_ahs = False
    if scen_key:
        if "slice_of_life" in scen_key or scenario_data.has_tag(scen_key, "slice_of_life"):
            return False
        is_ahs = scenario_data.is_anomalous_high_school_scenario(scen_key)
        is_hs = scenario_data.is_high_school_scenario(scen_key)
        if is_hs and not is_ahs:
            return False
        if scenario_data.is_non_combat_scenario(scen_key) and not is_ahs:
            return False

    if is_ahs:
        if _has_agency_or_opposition_marker(quest, dossier, climax, sg):
            return True
        if qid.startswith(_CAMPUS_PREFIXES) or _is_cozy_track(quest, dossier, climax, sg):
            return False
        if is_story:
            return True
        return engine in _OPPOSITION_ENGINES

    if _is_cozy_track(quest, dossier, climax, sg):
        return False
    if is_story:
        return True
    if _has_agency_or_opposition_marker(quest, dossier, climax, sg):
        return True
    return engine in _OPPOSITION_ENGINES


def build_initial_heat_state(
    *,
    enabled: bool,
    time_pressure_enabled: bool = False,
) -> dict[str, Any]:
    """Build a fresh unengaged 0/6 Heat state matching Truth Graph v2 schema."""
    eff_enabled = bool(enabled)
    return {
        "enabled": eff_enabled,
        "filled": 0,
        "max_segments": HEAT_MAX_SEGMENTS,
        "time_pressure_enabled": bool(time_pressure_enabled) if eff_enabled else False,
        "engaged": False,
        "paused": False,
        "last_tick_minute_abs": None,
        "pending_minutes": 0,
        "crossed_thresholds": [],
        "reinforced": False,
        "world_scar_pending": False,
        "last_event": None,
    }


def _ensure_heat_dict(
    sg: dict[str, Any],
    eligible: bool,
    *,
    default_time_pressure: bool = False,
) -> dict[str, Any]:
    raw = sg.get("heat")
    if isinstance(raw, Mapping):
        heat = dict(raw)
    else:
        heat = build_initial_heat_state(enabled=eligible, time_pressure_enabled=default_time_pressure)
    heat["enabled"] = bool(eligible)
    max_seg = int(heat.get("max_segments") or HEAT_MAX_SEGMENTS)
    heat["max_segments"] = max(1, max_seg)
    heat["filled"] = max(0, min(heat["max_segments"], int(heat.get("filled") or 0)))
    heat["time_pressure_enabled"] = bool(heat.get("time_pressure_enabled", default_time_pressure)) if eligible else False
    heat["engaged"] = bool(heat.get("engaged", False))
    heat["paused"] = bool(heat.get("paused", False))
    heat["pending_minutes"] = max(0, int(heat.get("pending_minutes") or 0))
    crossed: list[int] = []
    for item in heat.get("crossed_thresholds") or ():
        if isinstance(item, (int, float)) or (isinstance(item, str) and item.isdigit()):
            val = int(item)
            if val not in crossed:
                crossed.append(val)
    heat["crossed_thresholds"] = sorted(crossed)
    heat["reinforced"] = bool(heat.get("reinforced", False))
    heat["world_scar_pending"] = bool(heat.get("world_scar_pending", False))
    if "last_event" not in heat:
        heat["last_event"] = None
    if "last_tick_minute_abs" not in heat:
        heat["last_tick_minute_abs"] = None
    return heat


def _merge_state_event(
    events: list[dict[str, Any]],
    turn: int,
    kind: str,
    prev: Any,
    next_: Any,
) -> list[dict[str, Any]]:
    t_int = int(turn)
    k_str = str(kind)
    out = [dict(e) for e in (events or []) if isinstance(e, Mapping)]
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


def _is_climax_unlocked_or_ready(climax: Mapping[str, Any], sg: Mapping[str, Any]) -> bool:
    if isinstance(sg, Mapping) and sg:
        climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        if climax.get("completed") or climax.get("boss_defeated") or climax_sg.get("completed"):
            return True
        if climax_sg.get("sequence_broken"):
            return True
        unknowns = sg.get("unknowns")
        all_unks_resolved = (
            all(bool(u.get("resolved")) for u in unknowns if isinstance(u, Mapping))
            if isinstance(unknowns, list) and unknowns
            else True
        )
        if climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known") and all_unks_resolved:
            return True
        return False
    if climax.get("is_unlocked") or climax.get("completed") or climax.get("boss_defeated"):
        return True
    return False


def _is_in_climax_combat(session: Mapping[str, Any], quest_id: str, climax: Mapping[str, Any], sg: Mapping[str, Any]) -> bool:
    enemies = session.get("nearby_enemies") or []
    if not isinstance(enemies, list) or not enemies:
        return False
    extra = _parse_extra_dict(session)
    active_enc = session.get("_active_quest_encounter") or extra.get("_active_quest_encounter") or {}
    if (
        isinstance(active_enc, Mapping)
        and str(active_enc.get("quest_id") or "") == quest_id
        and active_enc.get("is_climax_boss")
    ):
        return True
    climax_ready = _is_climax_unlocked_or_ready(climax, sg)
    for foe in enemies:
        if isinstance(foe, Mapping) and str(foe.get("linked_quest_id") or "") == quest_id and climax_ready:
            return True
    return False


def _is_session_in_stasis(session_id: int, sess: Mapping[str, Any], new_day: int) -> bool:
    extra = _parse_extra_dict(sess)
    if sess.get("is_temporal_stasis") or extra.get("is_temporal_stasis"):
        return True
    if str(sess.get("realm_id") or extra.get("realm_id") or "").strip() == _SPIRIT_REALM_ID:
        return True
    try:
        from mechanics.system.calendar_context import _detect_session_stasis, resolve_session_festival_context
        from mechanics.world.locations.realms import get_node_realm_id, get_realm_time_scale

        if _detect_session_stasis(dict(sess)):
            return True
        curr_nid = str(sess.get("current_node_id") or "").strip()
        if curr_nid and session_id > 0:
            if float(get_realm_time_scale(session_id, curr_nid)) <= 0.0:
                return True
            if str(get_node_realm_id(session_id, curr_nid) or "").strip() == _SPIRIT_REALM_ID:
                return True
        f_ctx = resolve_session_festival_context(
            session_id,
            dict(sess),
            current_day=int(new_day or 1),
            include_birthdays=False,
        )
        if isinstance(f_ctx, Mapping) and f_ctx.get("is_temporal_stasis"):
            return True
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return False
    return False


def _chill_secondary_open_anchor(sg: dict[str, Any]) -> dict[str, Any] | None:
    """Chill one secondary open anchor (never leaving any objective with 0 open anchors)."""
    anchors = sg.get("anchors")
    if not isinstance(anchors, list) or not anchors:
        return None
    active_obj_ids = {
        str(o.get("obj_id") or o.get("objective_id") or "").strip()
        for o in (sg.get("objectives") or ())
        if isinstance(o, Mapping) and str(o.get("status") or "").strip().lower() == "active"
    }
    grouped: dict[str, list[int]] = {}
    for idx, anc in enumerate(anchors):
        if not isinstance(anc, Mapping):
            continue
        if str(anc.get("status") or "open").strip().lower() != "open":
            continue
        obj_id = str(anc.get("objective_id") or "").strip()
        grouped.setdefault(obj_id, []).append(idx)

    ordered_keys = sorted(
        grouped.keys(),
        key=lambda oid: (0 if oid in active_obj_ids else 1, oid),
    )
    for oid in ordered_keys:
        open_indices = grouped[oid]
        if len(open_indices) >= 2:
            victim_idx = open_indices[-1]
            victim = dict(anchors[victim_idx])
            victim["status"] = "cold"
            anchors[victim_idx] = victim
            sg["anchors"] = anchors
            return victim
    return None


def _strip_heat_reinforcements(
    climax: dict[str, Any],
    *,
    max_strip: int,
    clear_base_guards: bool = False,
) -> list[str]:
    reinf = [dict(r) for r in (climax.get("reinforcements") or []) if isinstance(r, Mapping)]
    removed = 0
    kept: list[dict[str, Any]] = []
    stripped_names: list[str] = []
    for foe in reinf:
        if foe.get("from_rush"):
            kept.append(foe)
        elif foe.get("from_heat") or foe.get("from_threat_clock"):
            if removed < max_strip:
                removed += 1
                stripped_names.append(str(foe.get("name") or ""))
            else:
                kept.append(foe)
        elif clear_base_guards:
            stripped_names.append(str(foe.get("name") or ""))
        else:
            kept.append(foe)
    climax["reinforcements"] = kept
    if clear_base_guards and not any(foe.get("from_rush") for foe in kept):
        climax["rush_un_nerfed_buffs"] = {}
    return stripped_names


def _build_heat_reinforcement_foe(
    sess: Mapping[str, Any],
    climax: Mapping[str, Any],
) -> dict[str, Any]:
    scen_key = str(sess.get("scenario") or "fantasy")
    lang = str(sess.get("narration_language") or sess.get("language") or "en")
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

        foe = generate_scenario_enemy(
            scenario=scen_key,
            location=climax_loc,
            chapter=chapter_num,
            language=lang,
            exact_tier=2,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.warning("generate_scenario_enemy failed in heat_engine: %s", exc)
        foe = {
            "name": "Opposition Vanguard Detail" if "fantasy" not in scen_key else "Reinforced Sentinel Guard",
            "hp": 40,
            "max_hp": 40,
        }
    foe["from_heat"] = True
    foe["tier_label"] = "Heat Vanguard Reinforcement"
    return foe


def _apply_v2_thresholds(
    *,
    session_id: int,
    quest_id: str,
    dossier: Mapping[str, Any],
    quest: Mapping[str, Any] | None,
    sess: Mapping[str, Any],
    climax: dict[str, Any],
    sg: dict[str, Any],
    heat: dict[str, Any],
    reason: str,
    eff_turn: int,
    allow_bounty_fail: bool = True,
) -> dict[str, Any]:
    filled = int(heat["filled"])
    max_seg = int(heat["max_segments"])
    crossed = list(heat["crossed_thresholds"])
    events_log: list[dict[str, Any]] = []
    directives: list[str] = []
    failed = False
    world_scar: dict[str, Any] | None = None
    chilled_anchor: dict[str, Any] | None = None

    if filled >= 2 and 2 not in crossed:
        crossed.append(2)
        ev2 = {"type": "watchful", "reason": reason, "threshold": 2}
        events_log.append(ev2)
        directives.append("Opposition presence grows watchful around linked sites.")

    if filled >= 4 and 4 not in crossed:
        crossed.append(4)
        chilled_anchor = _chill_secondary_open_anchor(sg)
        if chilled_anchor is not None:
            ev4 = {
                "type": "lead_cold",
                "anchor_id": str(chilled_anchor.get("anchor_id") or ""),
                "param": str(chilled_anchor.get("label") or chilled_anchor.get("anchor_id") or ""),
                "reason": reason,
                "threshold": 4,
            }
        else:
            ev4 = {"type": "tightened", "reason": reason, "threshold": 4}
        events_log.append(ev4)
        directives.append("Local contacts pull back as scrutiny tightens around linked sites.")

    if filled >= max_seg and max_seg not in crossed:
        crossed.append(max_seg)
        is_story = _is_main_story_tier(quest, dossier)
        if is_story or not allow_bounty_fail:
            heat["world_scar_pending"] = True
            climax["escalated"] = True
            climax["escalated_by_heat"] = True
            scen_key = str(sess.get("scenario") or "fantasy")
            engine = str(dossier.get("engine") or (quest or {}).get("engine") or "").upper()
            is_combat_capable = (not scenario_data.is_non_combat_scenario(scen_key)) and engine != "INTIMATE_LIAISON"
            reinf_name = ""
            if is_combat_capable:
                heat["reinforced"] = True
                reinf = [dict(r) for r in (climax.get("reinforcements") or []) if isinstance(r, Mapping)]
                if not any(r.get("from_heat") or r.get("from_threat_clock") for r in reinf):
                    new_foe = _build_heat_reinforcement_foe(sess, climax)
                    reinf_name = str(new_foe.get("name") or "")
                    reinf.append(new_foe)
                    climax["reinforcements"] = reinf
            events_log.append({"type": "reinforced", "param": reinf_name, "reason": reason, "threshold": max_seg})
            directives.append("Opposition reinforcements move to secure the objective site.")
        else:
            import db
            from mechanics.world.events.engine import spawn_quest_world_scar

            failed = True
            heat["failed"] = True
            sg["status"] = "failed"
            climax["failed"] = True
            db.update_quest_status(session_id, quest_id, "Failed")
            climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
            scar_node_id = str(climax_sg.get("node_id") or climax.get("node_id") or sess.get("current_node_id") or "")
            scar_loc_name = str(climax.get("location") or sess.get("current_location") or "Local District")
            scar_faction = str(sg.get("faction_id") or climax.get("faction_id") or dossier.get("faction_id") or "")
            scar_res = spawn_quest_world_scar(
                session_id=session_id,
                source_quest_id=quest_id,
                scar_spec={
                    "scar_type": "blown_operation",
                    "scar_tier": "bounty",
                    "title": f"Fallout from {str((quest or {}).get('title') or quest_id)}",
                    "description": f"Cover broke on '{str((quest or {}).get('title') or quest_id)}', leaving lingering scrutiny.",
                },
                location_name=scar_loc_name,
                location_node_id=scar_node_id,
                faction_id=scar_faction,
                turn_number=eff_turn,
                spawn_remediation_bounty=False,
                scar_tier="bounty",
            )
            world_scar = scar_res if isinstance(scar_res, dict) else None
            events_log.append(
                {
                    "type": "bounty_failed",
                    "reason": reason,
                    "threshold": max_seg,
                    "scar_event_key": str((world_scar or {}).get("event_key") or ""),
                }
            )
            directives.append("Cover broke completely; the contract has failed.")

    heat["crossed_thresholds"] = sorted(set(crossed))
    if events_log:
        heat["last_event"] = events_log[-1]
    sg["heat"] = heat
    climax["situation_graph"] = sg

    return {
        "events": events_log,
        "directives": directives,
        "failed": failed,
        "world_scar": world_scar,
        "chilled_anchor": chilled_anchor,
    }


def adjust_quest_heat(
    session_id: int,
    quest_id: str,
    delta: int,
    *,
    reason: str = "",
    allow_rescue_shield: bool = False,
    clear_base_guards: bool = False,
    turn_number: int | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Adjust Unified Heat (0/6) for an eligible quest with zero DC penalty."""
    import db

    sid = int(session_id or 0)
    qid = str(quest_id or "").strip()
    if sid <= 0 or not qid:
        return {"eligible": False, "changed": False, "delta": 0, "filled": 0, "max_segments": HEAT_MAX_SEGMENTS}

    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return adjust_quest_heat(
                sid,
                qid,
                delta,
                reason=reason,
                allow_rescue_shield=allow_rescue_shield,
                clear_base_guards=clear_base_guards,
                turn_number=turn_number,
                conn=uow_conn,
            )

    sess = db.get_session_meta(sid) or {}
    quest = db.get_minimal_story_quest(sid, qid, conn=conn)
    dossier = db.get_quest_dossier(sid, qid, conn=conn)
    if not dossier or not is_heat_eligible(sess, quest, dossier):
        return {"eligible": False, "changed": False, "delta": 0, "filled": 0, "max_segments": HEAT_MAX_SEGMENTS}

    eff_delta = int(delta or 0)
    eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(sid, sess=sess, conn=conn))
    is_story = _is_main_story_tier(quest, dossier)

    if not _is_v2_dossier(dossier):
        from mechanics.narrative.quests import threat_clock

        if eff_delta < 0:
            res_v1 = threat_clock.pushback_threat_clock_from_optional(
                sid,
                qid,
                delta=abs(eff_delta),
                clear_base_guards=clear_base_guards,
                turn_number=eff_turn,
                conn=conn,
            )
            return {
                "eligible": True,
                "changed": bool(res_v1.get("pushed_back")),
                "shielded": False,
                "delta": -abs(eff_delta) if res_v1.get("pushed_back") else 0,
                "filled": int(res_v1.get("filled") or 0),
                "max_segments": HEAT_MAX_SEGMENTS,
                "stripped_reinforcements": list(res_v1.get("stripped_reinforcements") or []),
            }
        if eff_delta == 0:
            return {"eligible": True, "changed": False, "shielded": False, "delta": 0, "filled": int(dossier.get("alert_level") or 0), "max_segments": HEAT_MAX_SEGMENTS}
        prev_clk_c = copy.deepcopy(dossier.get("climax_spec") or {})
        clk_c = copy.deepcopy(prev_clk_c)
        clk = threat_clock._ensure_clock_dict(clk_c, True)
        old_v1 = int(clk["filled"])
        target_v1 = max(0, min(int(clk["max_segments"]), old_v1 + eff_delta))
        clk["filled"] = target_v1
        if target_v1 > old_v1:
            clk["pushed_back"] = False
        clk_c["threat_clock"] = clk
        cons_v1 = threat_clock._apply_threshold_consequences(
            session_id=sid,
            dossier=dossier,
            quest=quest,
            sess=sess,
            climax=clk_c,
            clk=clk,
            eff_turn=eff_turn,
            conn=conn,
            prev_climax=prev_clk_c,
        )
        final_clk = cons_v1.get("clock") or clk
        return {
            "eligible": True,
            "changed": int(final_clk["filled"]) != old_v1,
            "shielded": False,
            "delta": int(final_clk["filled"]) - old_v1,
            "old_filled": old_v1,
            "filled": int(final_clk["filled"]),
            "max_segments": int(final_clk["max_segments"]),
            "world_scar_pending": bool(final_clk.get("world_scar_pending")),
            "directives": list(cons_v1.get("directives") or []),
        }

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    sg = dict(climax.get("situation_graph") or {})
    heat = _ensure_heat_dict(sg, True, default_time_pressure=is_story)
    old_filled = int(heat["filled"])
    max_seg = int(heat["max_segments"])
    merged_events = list(dossier.get("state_events") or [])

    if eff_delta > 0 and allow_rescue_shield and int(dossier.get("rescue_shield_used") or 0) == 0:
        heat["last_event"] = {"type": "rescue_shield", "reason": reason, "absorbed": eff_delta}
        sg["heat"] = heat
        climax["situation_graph"] = sg
        merged_events = _merge_state_event(merged_events, eff_turn, "rescue_shield_used", 0, 1)
        merged_events = _merge_state_event(merged_events, eff_turn, "climax_spec", prev_climax, climax)
        db.upsert_quest_dossier(
            sid,
            qid,
            rescue_shield_used=1,
            alert_level=old_filled,
            max_alert=max_seg,
            climax_spec=climax,
            state_events=merged_events,
            turn_number=eff_turn,
            conn=conn,
        )
        return {
            "eligible": True,
            "changed": False,
            "shielded": True,
            "rescue_shield_used": True,
            "delta": 0,
            "old_filled": old_filled,
            "filled": old_filled,
            "max_segments": max_seg,
            "world_scar_pending": bool(heat["world_scar_pending"]),
            "failed": False,
            "heat": heat,
        }

    new_filled = max(0, min(max_seg, old_filled + eff_delta))
    actual_delta = new_filled - old_filled
    if actual_delta == 0:
        if eff_delta < 0 and clear_base_guards:
            stripped_zero = _strip_heat_reinforcements(
                climax,
                max_strip=max(1, abs(eff_delta)),
                clear_base_guards=True,
            )
            if climax != prev_climax:
                kept_reinf = climax.get("reinforcements") or []
                heat["reinforced"] = any(
                    isinstance(r, Mapping) and (r.get("from_heat") or r.get("from_threat_clock"))
                    for r in kept_reinf
                )
                sg["heat"] = heat
                climax["situation_graph"] = sg
                merged_events = _merge_state_event(merged_events, eff_turn, "climax_spec", prev_climax, climax)
                db.upsert_quest_dossier(
                    sid,
                    qid,
                    alert_level=old_filled,
                    max_alert=max_seg,
                    climax_spec=climax,
                    state_events=merged_events,
                    turn_number=eff_turn,
                    conn=conn,
                )
            return {
                "eligible": True,
                "changed": False,
                "shielded": False,
                "rescue_shield_used": bool(int(dossier.get("rescue_shield_used") or 0)),
                "delta": 0,
                "old_filled": old_filled,
                "filled": old_filled,
                "max_segments": max_seg,
                "world_scar_pending": bool(heat["world_scar_pending"]),
                "failed": bool(heat.get("failed")),
                "stripped_reinforcements": stripped_zero,
                "heat": heat,
            }
        return {
            "eligible": True,
            "changed": False,
            "shielded": False,
            "rescue_shield_used": bool(int(dossier.get("rescue_shield_used") or 0)),
            "delta": 0,
            "old_filled": old_filled,
            "filled": old_filled,
            "max_segments": max_seg,
            "world_scar_pending": bool(heat["world_scar_pending"]),
            "failed": bool(heat.get("failed")),
            "heat": heat,
        }

    stripped_names: list[str] = []
    directives: list[str] = []
    failed = False
    world_scar: dict[str, Any] | None = None
    chilled_anchor: dict[str, Any] | None = None

    heat["filled"] = new_filled
    if actual_delta < 0:
        stripped_names = _strip_heat_reinforcements(
            climax,
            max_strip=abs(actual_delta),
            clear_base_guards=clear_base_guards,
        )
        heat["crossed_thresholds"] = [t for t in heat["crossed_thresholds"] if t <= new_filled]
        if new_filled < max_seg:
            heat["world_scar_pending"] = False
            if climax.get("escalated_by_heat"):
                climax["escalated"] = False
                climax["escalated_by_heat"] = False
        kept_reinf = climax.get("reinforcements") or []
        heat["reinforced"] = any(
            isinstance(r, Mapping) and (r.get("from_heat") or r.get("from_threat_clock"))
            for r in kept_reinf
        )
        heat["last_event"] = {"type": "heat_reduced", "reason": reason, "delta": actual_delta}
        sg["heat"] = heat
        climax["situation_graph"] = sg
    else:
        thresh_res = _apply_v2_thresholds(
            session_id=sid,
            quest_id=qid,
            dossier=dossier,
            quest=quest,
            sess=sess,
            climax=climax,
            sg=sg,
            heat=heat,
            reason=reason,
            eff_turn=eff_turn,
            allow_bounty_fail=True,
        )
        directives = list(thresh_res["directives"])
        failed = bool(thresh_res["failed"])
        world_scar = thresh_res["world_scar"]
        chilled_anchor = thresh_res["chilled_anchor"]

    merged_events = _merge_state_event(merged_events, eff_turn, "climax_spec", prev_climax, climax)
    merged_events = _merge_state_event(merged_events, eff_turn, "alert_level", int(dossier.get("alert_level") or 0), new_filled)
    saved = db.upsert_quest_dossier(
        sid,
        qid,
        alert_level=new_filled,
        max_alert=max_seg,
        climax_spec=climax,
        state_events=merged_events,
        turn_number=eff_turn,
        conn=conn,
    )
    if (chilled_anchor is not None or failed) and saved:
        try:
            db.sync_quest_projection_from_dossier(sid, qid, dossier=saved, conn=conn)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
            log.warning("sync_quest_projection_from_dossier failed in heat_engine for %s: %s", qid, exc)

    return {
        "eligible": True,
        "changed": True,
        "shielded": False,
        "rescue_shield_used": bool(int(dossier.get("rescue_shield_used") or 0)),
        "delta": actual_delta,
        "old_filled": old_filled,
        "filled": new_filled,
        "max_segments": max_seg,
        "world_scar_pending": bool(heat["world_scar_pending"]),
        "failed": failed,
        "world_scar": world_scar,
        "chilled_anchor": chilled_anchor,
        "stripped_reinforcements": stripped_names,
        "directives": directives,
        "heat": heat,
    }


def tick_quest_heat(
    session_id: int,
    new_day: int,
    new_minute: int,
    *,
    turn_number: int | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Advance Heat by 1 / 360 min ONLY for engaged urgent v2 main_story quests."""
    import db

    sid = int(session_id or 0)
    if sid <= 0:
        return {"ticked": False, "ticks_added": 0, "directives": []}

    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return tick_quest_heat(
                sid,
                new_day,
                new_minute,
                turn_number=turn_number,
                conn=uow_conn,
            )

    sess = db.get_session_meta(sid) or {}
    sq = db.get_minimal_story_quest(sid, None, conn=conn)
    if not sq:
        return {"ticked": False, "ticks_added": 0, "directives": []}
    qid = str(sq.get("quest_id") or "")
    dossier = db.get_quest_dossier(sid, qid, conn=conn)
    if not dossier or not is_heat_eligible(sess, sq, dossier):
        return {"ticked": False, "ticks_added": 0, "directives": []}

    if not _is_v2_dossier(dossier):
        from mechanics.narrative.quests import threat_clock

        return threat_clock._tick_threat_clock_v1(
            sid,
            new_day,
            new_minute,
            turn_number=turn_number,
            conn=conn,
        )

    family = str(dossier.get("family_tier") or "").strip().lower()
    if family not in _MAIN_STORY_TIERS and not bool(sq.get("is_story_quest")):
        return {"ticked": False, "ticks_added": 0, "directives": []}

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    sg = dict(climax.get("situation_graph") or {})
    heat = _ensure_heat_dict(sg, True, default_time_pressure=True)

    if not heat.get("time_pressure_enabled"):
        return {"ticked": False, "ticks_added": 0, "paused": False, "time_pressure_disabled": True, "heat": heat, "directives": []}

    legacy_clk = climax.get("threat_clock") if isinstance(climax.get("threat_clock"), Mapping) else {}
    in_combat = _is_in_climax_combat(sess, qid, climax, sg)
    climax_ready = _is_climax_unlocked_or_ready(climax, sg)
    in_stasis = _is_session_in_stasis(sid, sess, new_day)
    abs_now = _abs_minutes(new_day, new_minute)
    if heat.get("paused") or legacy_clk.get("paused_by_breakthrough") or climax_ready or in_combat or in_stasis:
        last_abs_paused = heat.get("last_tick_minute_abs")
        if last_abs_paused is not None and abs_now > int(last_abs_paused):
            eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(sid, sess=sess, conn=conn))
            heat["last_tick_minute_abs"] = abs_now
            sg["heat"] = heat
            climax["situation_graph"] = sg
            merged_events = _merge_state_event(list(dossier.get("state_events") or []), eff_turn, "climax_spec", prev_climax, climax)
            db.upsert_quest_dossier(
                sid,
                qid,
                climax_spec=climax,
                state_events=merged_events,
                turn_number=eff_turn,
                conn=conn,
            )
        return {
            "ticked": False,
            "ticks_added": 0,
            "paused": True,
            "paused_climax_ready": bool(climax_ready),
            "paused_climax_combat": bool(in_combat),
            "paused_stasis": bool(in_stasis),
            "heat": heat,
            "directives": [],
        }

    is_engaged = bool(heat.get("engaged") or int(dossier.get("engaged_flag") or 0) != 0)
    if not is_engaged:
        return {"ticked": False, "ticks_added": 0, "unengaged": True, "heat": heat, "directives": []}

    eff_turn = int(turn_number if turn_number is not None else db.get_effective_session_turn(sid, sess=sess, conn=conn))
    last_abs = heat.get("last_tick_minute_abs")
    if last_abs is None:
        heat["last_tick_minute_abs"] = abs_now
        heat["pending_minutes"] = 0
        sg["heat"] = heat
        climax["situation_graph"] = sg
        merged_events = _merge_state_event(list(dossier.get("state_events") or []), eff_turn, "climax_spec", prev_climax, climax)
        db.upsert_quest_dossier(
            sid,
            qid,
            climax_spec=climax,
            state_events=merged_events,
            turn_number=eff_turn,
            conn=conn,
        )
        return {"ticked": False, "ticks_added": 0, "initialized": True, "filled": int(heat["filled"]), "heat": heat, "directives": []}

    delta_min = max(0, abs_now - int(last_abs))
    if delta_min <= 0:
        return {"ticked": False, "ticks_added": 0, "filled": int(heat["filled"]), "heat": heat, "directives": []}

    old_filled = int(heat["filled"])
    max_seg = int(heat["max_segments"])
    total_min = int(heat.get("pending_minutes") or 0) + delta_min
    ticks_to_add = total_min // HEAT_MINUTES_PER_TICK
    rem_min = total_min % HEAT_MINUTES_PER_TICK
    new_filled = min(max_seg, old_filled + ticks_to_add)

    heat["last_tick_minute_abs"] = abs_now
    heat["pending_minutes"] = rem_min
    heat["filled"] = new_filled
    sg["heat"] = heat
    climax["situation_graph"] = sg

    directives: list[str] = []
    chilled_anchor: dict[str, Any] | None = None
    if new_filled > old_filled:
        thresh_res = _apply_v2_thresholds(
            session_id=sid,
            quest_id=qid,
            dossier=dossier,
            quest=sq,
            sess=sess,
            climax=climax,
            sg=sg,
            heat=heat,
            reason="time_tick",
            eff_turn=eff_turn,
            allow_bounty_fail=False,
        )
        directives = list(thresh_res["directives"])
        chilled_anchor = thresh_res["chilled_anchor"]

    merged_events = _merge_state_event(list(dossier.get("state_events") or []), eff_turn, "climax_spec", prev_climax, climax)
    merged_events = _merge_state_event(merged_events, eff_turn, "alert_level", int(dossier.get("alert_level") or 0), new_filled)
    saved = db.upsert_quest_dossier(
        sid,
        qid,
        alert_level=new_filled,
        max_alert=max_seg,
        climax_spec=climax,
        state_events=merged_events,
        turn_number=eff_turn,
        conn=conn,
    )
    if chilled_anchor is not None and saved:
        try:
            db.sync_quest_projection_from_dossier(sid, qid, dossier=saved, conn=conn)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
            log.warning("sync_quest_projection_from_dossier failed in tick_quest_heat for %s: %s", qid, exc)

    return {
        "ticked": new_filled > old_filled,
        "ticks_added": max(0, new_filled - old_filled),
        "filled": new_filled,
        "max_segments": max_seg,
        "heat": heat,
        "directives": directives,
    }


def apply_opening_hook_heat_delta(
    session_id: int,
    delta: int,
    *,
    current_day: int = 1,
    current_minute: int = 480,
    conn: Any = None,
) -> dict[str, Any]:
    """Apply a one-shot opening-hook Heat delta (capped at 3) without flipping engaged_flag."""
    import db

    sid = int(session_id or 0)
    raw_delta = int(delta or 0)
    if sid <= 0 or raw_delta <= 0:
        return {"applied": False, "delta": 0, "reason": "no_op"}

    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return apply_opening_hook_heat_delta(
                sid,
                raw_delta,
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
    if not dossier:
        return {"applied": False, "delta": 0, "reason": "no_dossier"}

    if not _is_v2_dossier(dossier):
        from mechanics.narrative.quests import threat_clock

        return threat_clock._apply_opening_hook_threat_clock_delta_v1(
            sid,
            raw_delta,
            current_day=current_day,
            current_minute=current_minute,
            conn=conn,
        )

    if not is_heat_eligible(sess, sq, dossier):
        return {"applied": False, "delta": 0, "reason": "ineligible"}

    prev_climax = copy.deepcopy(dossier.get("climax_spec") or {})
    climax = copy.deepcopy(prev_climax)
    sg = dict(climax.get("situation_graph") or {})
    heat = _ensure_heat_dict(sg, True, default_time_pressure=True)

    if heat.get("opening_hook_delta_applied"):
        return {
            "applied": False,
            "delta": 0,
            "already_applied": True,
            "quest_id": qid,
            "filled": int(heat["filled"]),
            "max_segments": int(heat["max_segments"]),
            "heat": heat,
        }

    old_filled = int(heat["filled"])
    capped_delta = min(OPENING_HOOK_HEAT_CAP, raw_delta)
    target_filled = max(old_filled, min(OPENING_HOOK_HEAT_CAP, old_filled + capped_delta))
    actual_delta = target_filled - old_filled
    heat["filled"] = target_filled
    heat["opening_hook_delta_applied"] = True
    sg["heat"] = heat
    climax["situation_graph"] = sg

    eff_turn = int(db.get_effective_session_turn(sid, sess=sess, conn=conn))
    _ = (current_day, current_minute)
    directives: list[str] = []
    if actual_delta > 0:
        thresh_res = _apply_v2_thresholds(
            session_id=sid,
            quest_id=qid,
            dossier=dossier,
            quest=sq,
            sess=sess,
            climax=climax,
            sg=sg,
            heat=heat,
            reason="opening_hook",
            eff_turn=eff_turn,
            allow_bounty_fail=False,
        )
        directives = list(thresh_res["directives"])

    merged_events = _merge_state_event(list(dossier.get("state_events") or []), eff_turn, "climax_spec", prev_climax, climax)
    merged_events = _merge_state_event(merged_events, eff_turn, "alert_level", int(dossier.get("alert_level") or 0), target_filled)
    db.upsert_quest_dossier(
        sid,
        qid,
        alert_level=target_filled,
        max_alert=int(heat["max_segments"]),
        climax_spec=climax,
        state_events=merged_events,
        turn_number=eff_turn,
        conn=conn,
    )
    return {
        "applied": actual_delta > 0,
        "delta": actual_delta,
        "old_filled": old_filled,
        "filled": target_filled,
        "max_segments": int(heat["max_segments"]),
        "quest_id": qid,
        "heat": heat,
        "directives": directives,
    }


def _has_faction_token(text: str, tokens: tuple[str, ...]) -> bool:
    if not text:
        return False
    pattern = (
        r"(?:^|[^a-z0-9])(?:"
        + "|".join(re.escape(tok) for tok in tokens)
        + r")(?:$|[^a-z0-9])"
    )
    return bool(re.search(pattern, text))


def _classify_overlay_faction(
    dossier: Mapping[str, Any],
    climax: Mapping[str, Any],
    sg: Mapping[str, Any],
) -> tuple[str, str, str, str, str, str, bool]:
    qid_up = str(dossier.get("quest_id") or "").strip().upper()
    raw_scope = str(
        sg.get("faction_scope")
        or climax.get("faction_scope")
        or dossier.get("faction_scope")
        or ""
    ).strip().lower()
    faction_id = str(
        sg.get("opposition_faction")
        or climax.get("opposition_faction")
        or dossier.get("opposition_faction")
        or sg.get("faction_id")
        or climax.get("faction_id")
        or dossier.get("faction_id")
        or ""
    ).strip()
    hint = f"{raw_scope} {faction_id.lower()}"

    is_spirit = bool(
        qid_up.startswith("SPC-")
        or sg.get("realm_id") == _SPIRIT_REALM_ID
        or climax.get("realm_id") == _SPIRIT_REALM_ID
        or _has_faction_token(hint, ("spirit", "yokai", "fae", "veiled", "spirit_court"))
    )
    if is_spirit:
        return (
            raw_scope or "spirit_court",
            faction_id,
            "Spirit Sentinel",
            "Sentinel",
            "Veiled Sentinel",
            "spirit",
            True,
        )
    if _has_faction_token(hint, ("syndicate", "cartel", "mafia", "gang", "smuggler", "black_market", "yakuza")):
        return (
            raw_scope or "syndicate",
            faction_id,
            "Syndicate Lookout",
            "Lookout",
            "Street Lookout",
            "civilian",
            False,
        )
    if _has_faction_token(hint, ("cult", "occult", "cabal", "sect", "ritual")):
        return (
            raw_scope or "cult",
            faction_id,
            "Cult Watcher",
            "Watcher",
            "Quiet Watcher",
            "civilian",
            False,
        )
    if _has_faction_token(hint, ("public_agency", "agency", "bureau", "mcb", "guard", "watch", "police", "precinct")):
        return (
            raw_scope or "public_agency",
            faction_id,
            "Agency Cordon Officer",
            "Guard",
            "Cordon Officer",
            "civilian",
            False,
        )
    return (
        raw_scope or "opposition",
        faction_id,
        "Opposition Lookout",
        "Lookout",
        "Watchful Lookout",
        "civilian",
        False,
    )


def build_quest_heat_overlays_for_node(
    dossiers: Sequence[Mapping[str, Any]],
    node: Mapping[str, Any],
    *,
    is_spirit_realm: bool = False,
) -> list[dict[str, Any]]:
    """Derive pure read-time Heat overlay descriptors matching `node`."""
    if not isinstance(node, Mapping) or not dossiers:
        return []

    node_id = str(node.get("node_id") or node.get("id") or "").strip().lower()
    parent_id = str(node.get("parent_id") or "").strip().lower()
    zone_id = str(node.get("zone_id") or "").strip().lower()
    candidates = {x for x in (node_id, parent_id, zone_id) if x}
    if not candidates:
        return []

    eff_spirit = bool(
        is_spirit_realm
        or str(node.get("realm_id") or "").strip() == _SPIRIT_REALM_ID
    )

    overlays: list[dict[str, Any]] = []
    for dossier in dossiers:
        if not isinstance(dossier, Mapping):
            continue
        climax = dossier.get("climax_spec")
        if not isinstance(climax, Mapping):
            continue
        sg = climax.get("situation_graph")
        if not isinstance(sg, Mapping):
            continue
        heat = sg.get("heat")
        if not isinstance(heat, Mapping) or not heat.get("enabled"):
            continue
        filled = int(heat.get("filled") or 0)
        if filled < 2:
            continue
        if (
            climax.get("completed")
            or climax.get("boss_defeated")
            or climax.get("failed")
            or heat.get("failed")
            or str(sg.get("status") or "").strip().lower() in _TERMINAL_STATUSES
        ):
            continue

        linked_nodes: set[str] = set()
        linked_zones: set[str] = set()
        climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        for raw_nid in (
            climax_sg.get("node_id"),
            climax.get("node_id"),
            climax.get("target_node_id"),
        ):
            cleaned = str(raw_nid or "").strip().lower()
            if cleaned:
                linked_nodes.add(cleaned)
        for raw_zid in (sg.get("zone_id"), climax.get("zone_id"), climax_sg.get("zone_id")):
            cleaned = str(raw_zid or "").strip().lower()
            if cleaned:
                linked_zones.add(cleaned)
        for anc in sg.get("anchors") or ():
            if not isinstance(anc, Mapping):
                continue
            if str(anc.get("status") or "open").strip().lower() == "burned":
                continue
            a_nid = str(anc.get("node_id") or "").strip().lower()
            a_zid = str(anc.get("zone_id") or "").strip().lower()
            if a_nid:
                linked_nodes.add(a_nid)
            if a_zid:
                linked_zones.add(a_zid)
        for obj in sg.get("objectives") or ():
            if not isinstance(obj, Mapping):
                continue
            if str(obj.get("status") or "").strip().lower() in _TERMINAL_STATUSES:
                continue
            o_nid = str(obj.get("target_node_id") or "").strip().lower()
            o_zid = str(obj.get("zone_id") or "").strip().lower()
            if o_nid:
                linked_nodes.add(o_nid)
            if o_zid:
                linked_zones.add(o_zid)

        if not ((linked_nodes | linked_zones) & candidates):
            continue

        (
            faction_scope,
            faction_id,
            lookout_role,
            lookout_occ,
            lookout_pub,
            anomalous_tag,
            is_spirit_overlay,
        ) = _classify_overlay_faction(dossier, climax, sg)

        if eff_spirit and not is_spirit_overlay:
            continue

        overlays.append(
            {
                "quest_id": str(dossier.get("quest_id") or ""),
                "heat_filled": filled,
                "max_segments": int(heat.get("max_segments") or HEAT_MAX_SEGMENTS),
                "node_ids": sorted(linked_nodes),
                "zone_ids": sorted(linked_zones),
                "faction_scope": faction_scope,
                "faction_id": faction_id,
                "lookout_role": lookout_role,
                "lookout_occupation": lookout_occ,
                "lookout_public_role": lookout_pub,
                "anomalous_npc_tag": anomalous_tag,
                "is_spirit_realm_overlay": is_spirit_overlay,
            }
        )

    return overlays


__all__ = [
    "HEAT_MAX_SEGMENTS",
    "HEAT_MINUTES_PER_TICK",
    "OPENING_HOOK_HEAT_CAP",
    "adjust_quest_heat",
    "apply_opening_hook_heat_delta",
    "build_initial_heat_state",
    "build_quest_heat_overlays_for_node",
    "is_heat_eligible",
    "tick_quest_heat",
]
