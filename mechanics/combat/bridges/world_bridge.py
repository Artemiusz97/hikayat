from __future__ import annotations

"""Pack C — Campaign, Tactical Intel, Epistemic, PeerPulse, Threat Clock & Academic Combat Bridge.

Plugs purely onto Milestone 1's 3-hook bridge spine (`bridge.py` + `events.py`):
- Hook 1 provider (`"world_bridge"`):
  * Verified Caseboard clue / Folklore Codex match grants Round 1 **Tactical Intel**
    (`+10 ACC`, `+15%` weakness damage, weaknesses revealed upfront — flipping fog-of-war
    pills visible; unverified clues grant NOTHING and reveal NOTHING).
  * Face concealment (`_is_face_concealed`) prevents personal identification during brawls.
  * Allied/neutral faction standing (`>= 50`) unlocks authority stand-down leverage.
- Hook 3 subscriber (`CombatEndedEvent`):
  * Context-aware public-venue witness epistemic facts (self-defense/monster/bounty =
    neutral rumor, never crime; unprovoked civilian/guard = crime sev `1` KO / sev `3` lethal;
    masked = `culprit="unknown"`).
  * Deterministic, zero-LLM, phone-gated PeerPulse buzz (`1` combat post/day + `1` extraction).
  * Eligible story-quest Threat Clock (`+1` on `defeat_extracted`, `-1` on decisive vanguard/boss
    victory, clamped `[0, max_segments]`).
  * Pass-exempt school-hours `effort="medical_excuse"` (`0.0` neutral points) in
    `high_school_drama` and `anomalous_high` on `defeat_extracted`.
"""

import json
import logging
import random
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import db
from localization import get_combat_bridge_label
from mechanics.combat.bridge import (
    CombatContext,
    CombatModifierChip,
    register_context_provider,
)
from mechanics.narrative.scene.events import CombatEndedEvent, bus

log = logging.getLogger("hikayat.combat.bridges.world")

TACTICAL_INTEL_ACC_BONUS: int = 10
TACTICAL_INTEL_WEAKNESS_DMG_MULT: float = 1.15
AUTHORITY_STANDING_THRESHOLD: int = 50


def _slugify(value: str, fallback: str = "world") -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
    return clean or fallback


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or isinstance(value, bool):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _session_language(session: Mapping[str, Any] | None) -> str:
    if isinstance(session, Mapping):
        raw = session.get("narration_language") or session.get("language") or "en"
        return str(raw or "en").strip().lower()[:2] or "en"
    return "en"


def _get_world_bridge_state(session: Any) -> Dict[str, Any]:
    if not isinstance(session, dict):
        return {}
    state = session.get("_world_bridge_state")
    if not isinstance(state, dict):
        state = {}
        session["_world_bridge_state"] = state
    return state


def _current_combat_round(ctx: Mapping[str, Any] | None, session: Mapping[str, Any] | None = None) -> int:
    if isinstance(ctx, Mapping) and ctx.get("combat_round") is not None:
        return max(1, _safe_int(ctx.get("combat_round"), 1))
    if isinstance(session, Mapping) and session.get("combat_round") is not None:
        return max(1, _safe_int(session.get("combat_round"), 1))
    if isinstance(ctx, Mapping) and ctx.get("turn_count_cbt") is not None:
        return max(1, _safe_int(ctx.get("turn_count_cbt"), 1))
    return 1


def is_tactical_intel_round_one(ctx: Mapping[str, Any] | None, session: Mapping[str, Any] | None = None) -> bool:
    """Return True strictly on per-encounter Round 1 (independent of campaign session turn_count)."""
    return _current_combat_round(ctx, session) <= 1


def _strip_world_impact_prefixes(report: Dict[str, Any], prefixes: Sequence[str]) -> None:
    impacts = report.get("world_impacts")
    if not isinstance(impacts, list):
        return
    report["world_impacts"] = [
        imp
        for imp in impacts
        if not (
            isinstance(imp, Mapping)
            and imp.get("source") == "world_bridge"
            and any(str(imp.get("id") or "").startswith(p) for p in prefixes)
        )
    ]


def _append_unique_world_impact(report: Dict[str, Any], entry: Dict[str, Any]) -> None:
    impacts = report.get("world_impacts")
    if not isinstance(impacts, list):
        impacts = []
        report["world_impacts"] = impacts
    eid = str(entry.get("id") or "")
    for existing in impacts:
        if isinstance(existing, Mapping) and str(existing.get("id") or "") == eid:
            return
    impacts.append(entry)


def _merge_unique_tags(existing: Any, additions: Sequence[str]) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for raw in list(existing or ()) + list(additions or ()):
        s = str(raw or "").strip()
        if not s or s == "?":
            continue
        low = s.lower()
        if low not in seen:
            seen.add(low)
            out.append(s)
    return out


def _apply_intel_reveal_to_enemy(enemy: Dict[str, Any], intel: Mapping[str, Any]) -> None:
    """Flip fog-of-war pills visible on an enemy when verified Tactical Intel matched."""
    weak_list = _merge_unique_tags(enemy.get("weaknesses"), intel.get("weaknesses") or ())
    res_list = _merge_unique_tags(enemy.get("resistances"), intel.get("resistances") or ())
    imm_list = _merge_unique_tags(enemy.get("immunities"), intel.get("immunities") or ())
    if weak_list:
        enemy["revealed_weaknesses"] = _merge_unique_tags(enemy.get("revealed_weaknesses"), weak_list)
        enemy["discovered_weaknesses"] = _merge_unique_tags(enemy.get("discovered_weaknesses"), weak_list)
        if enemy.get("hidden_weakness"):
            enemy["hidden_weakness_revealed"] = True
    if res_list:
        enemy["discovered_resistances"] = _merge_unique_tags(enemy.get("discovered_resistances"), res_list)
    if imm_list:
        enemy["discovered_immunities"] = _merge_unique_tags(enemy.get("discovered_immunities"), imm_list)
    enemy["tactical_intel_active"] = True


def _resolve_authority_standing(
    session: Mapping[str, Any],
    enemies: Sequence[Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    sid = _safe_int(session.get("id") or session.get("session_id"), 0)
    fac_rows: List[Mapping[str, Any]] = []
    if isinstance(session.get("factions"), list):
        fac_rows = [f for f in session["factions"] if isinstance(f, Mapping)]
    elif sid > 0:
        try:
            fac_rows = [f for f in (db.get_factions(sid) or ()) if isinstance(f, Mapping)]
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            fac_rows = []
    if not fac_rows:
        return None

    for foe in enemies or ():
        if not isinstance(foe, Mapping):
            continue
        raw_fid = str(foe.get("faction_id") or foe.get("faction") or "").strip().lower()
        if not raw_fid:
            continue
        fid_slug = raw_fid.replace(" ", "_")
        for fac in fac_rows:
            fid = str(fac.get("faction_id") or "").strip().lower()
            fnm = str(fac.get("name") or "").strip().lower()
            if fid_slug == fid or raw_fid == fnm or raw_fid in fnm:
                standing = _safe_int(fac.get("reputation_score", fac.get("standing", 0)), 0)
                if standing >= AUTHORITY_STANDING_THRESHOLD:
                    return {
                        "faction_id": str(fac.get("faction_id") or fid),
                        "faction_name": str(fac.get("name") or fid),
                        "standing": standing,
                        "enemy": str(foe.get("name") or ""),
                    }
    return None


def world_context_provider(
    session: Any,
    combatants: Sequence[Dict[str, Any]],
    enemies: Sequence[Dict[str, Any]],
    ctx: CombatContext,
    *,
    scenario_key: str = "",
    rng: Optional[random.Random] = None,
) -> None:
    """Hook 1 provider supplying Tactical Intel, face concealment, and authority stand-down state."""
    _ = (scenario_key, rng)
    sess = session if isinstance(session, dict) else {}
    from mechanics.combat.simulation_room import is_session_in_combat_sim

    if is_session_in_combat_sim(sess):
        return
    sid = _safe_int(sess.get("id") or sess.get("session_id"), 0)
    lang = _session_language(sess)

    party_uids = [
        _safe_int(c.get("user_id"), 0)
        for c in (combatants or ())
        if isinstance(c, Mapping) and _safe_int(c.get("user_id"), 0) > 0
    ]

    # 1. Verified Caseboard clue / Folklore Codex Tactical Intel
    from mechanics.narrative.quests.clues import get_verified_combat_intel

    intel_map = get_verified_combat_intel(
        sid,
        enemies,
        user_ids=party_uids,
        session_clues=sess.get("session_clues") if isinstance(sess.get("session_clues"), list) else None,
        codex_entries=sess.get("folklore_codex") if isinstance(sess.get("folklore_codex"), Mapping) else None,
        anomaly_records=sess.get("anomaly_records") if isinstance(sess.get("anomaly_records"), list) else None,
    )
    if intel_map:
        impacts = ctx.extra.setdefault("triggered_impacts", [])
        is_round_1 = is_tactical_intel_round_one(None, sess)
        for foe in enemies or ():
            if not isinstance(foe, dict):
                continue
            f_name = str(foe.get("name") or "").strip()
            matched = intel_map.get(f_name)
            if not isinstance(matched, Mapping) or not matched.get("matched"):
                continue
            entry = dict(matched)
            entry["acc_bonus"] = TACTICAL_INTEL_ACC_BONUS if is_round_1 else 0
            entry["weakness_dmg_mult"] = TACTICAL_INTEL_WEAKNESS_DMG_MULT if is_round_1 else 1.0
            entry["round_one_bonus_active"] = is_round_1
            existing = ctx.target_intel.setdefault(f_name, {})
            existing.update(entry)
            _apply_intel_reveal_to_enemy(foe, entry)

            if is_round_1:
                f_slug = _slugify(f_name)
                ctx.add_chip(
                    CombatModifierChip(
                        id=f"world_intel_{f_slug}",
                        source="world_bridge",
                        label_key="combat.mod.tactical_intel",
                        label_fallback=get_combat_bridge_label("mod.tactical_intel", lang),
                        stat="ACC",
                        delta=f"+{TACTICAL_INTEL_ACC_BONUS}",
                        tone="buff",
                        actor_scope=f_name,
                    )
                )
                imp_id = f"tactical_intel_{f_slug}"
                if not any(isinstance(i, Mapping) and i.get("id") == imp_id for i in impacts):
                    impacts.append(
                        {
                            "id": imp_id,
                            "source": "world_bridge",
                            "label_key": "combat.impact.tactical_intel",
                            "label_fallback": get_combat_bridge_label("impact.tactical_intel", lang),
                            "target": f_name,
                            "intel_source": str(entry.get("source") or "caseboard"),
                        }
                    )

    # 2. Face concealment governing recognition/anonymization
    from mechanics.social.epistemic.epistemic_engine import _is_face_concealed

    concealed = _is_face_concealed(sess, {})
    ctx.extra["is_face_concealed"] = bool(concealed)
    if concealed:
        ctx.add_chip(
            CombatModifierChip(
                id="world_masked_identity",
                source="world_bridge",
                label_key="combat.mod.masked_identity",
                label_fallback=get_combat_bridge_label("mod.masked_identity", lang),
                stat="IDENTITY",
                delta="masked",
                tone="neutral",
                actor_scope="party",
            )
        )

    # 3. Faction authority standing stand-down eligibility
    auth_info = _resolve_authority_standing(sess, enemies)
    if auth_info is not None:
        ctx.extra["authority_stand_down"] = auth_info
        ctx.add_chip(
            CombatModifierChip(
                id="world_authority_standing",
                source="world_bridge",
                label_key="combat.mod.authority_standing",
                label_fallback=get_combat_bridge_label("mod.authority_standing", lang),
                stat="AUTHORITY",
                delta="stand_down",
                tone="buff",
                actor_scope="party",
            )
        )


def _resolve_enemies_snapshot(report: Mapping[str, Any]) -> List[Dict[str, Any]]:
    raw_snap = report.get("_combat_enemies_snapshot")
    if isinstance(raw_snap, list) and raw_snap:
        return [dict(e) for e in raw_snap if isinstance(e, Mapping)]
    return [dict(e) for e in (report.get("enemies") or ()) if isinstance(e, Mapping)]


def _parse_extra_dict(sess: Mapping[str, Any]) -> Dict[str, Any]:
    raw_ex = sess.get("extra")
    if isinstance(raw_ex, Mapping):
        return dict(raw_ex)
    raw_json = sess.get("extra_json")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, Mapping):
                return dict(parsed)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    elif isinstance(raw_json, Mapping):
        return dict(raw_json)
    return {}


def _is_public_venue_for_node(session_id: int, session: Mapping[str, Any], node_id: str, location_str: str) -> bool:
    from mechanics.characters.physical_state.venues_barriers import classify_venue_privacy_tier

    node_row: Optional[Mapping[str, Any]] = None
    if session_id > 0 and node_id:
        try:
            node_row = db.get_world_node(session_id, node_id)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            node_row = None
    tier = classify_venue_privacy_tier(
        location_str=str((node_row or {}).get("name") or location_str or session.get("current_location") or ""),
        node_id=node_id,
        node=dict(node_row) if isinstance(node_row, Mapping) else None,
    )
    return tier == "public"


def handle_world_combat_ended(event: CombatEndedEvent) -> None:
    """Hook 3 subscriber applying epistemic witness facts, PeerPulse buzz, Threat Clock, and medical excuses."""
    report = event.combat_report if isinstance(event.combat_report, dict) else None
    if report is None:
        return
    outcome = str(event.outcome or report.get("outcome") or "").strip().lower()
    if outcome == "ongoing":
        return

    sid = _safe_int(event.session_id, 0)
    persist_db = bool(getattr(event, "persist_db", True))
    sess: Dict[str, Any] = {}
    if sid > 0:
        try:
            loaded = db.get_session(sid)
            if isinstance(loaded, dict):
                sess = loaded
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as err:
            log.warning("world_bridge could not load session %s: %s", sid, err)

    lang = _session_language(sess)
    report_id = str(report.get("report_id") or f"cbt_s{sid}_t{_safe_int(event.turn, 0)}")
    loc_node_id = str(event.location_node_id or sess.get("current_node_id") or "").strip()
    origin_loc = str(
        report.get("_combat_origin_location")
        or (report.get("extraction") or {}).get("from_location")
        or (report.get("retreat") or {}).get("from_location")
        or report.get("current_location")
        or sess.get("current_location")
        or ""
    ).strip()
    enemies_snap = _resolve_enemies_snapshot(report)
    from mechanics.combat.simulation_room import is_session_in_combat_sim

    if (
        report.get("is_combat_sim")
        or is_session_in_combat_sim(sess)
        or (enemies_snap and all(isinstance(e, Mapping) and e.get("is_combat_sim_enemy") for e in enemies_snap))
    ):
        return
    pre_ext_day = _safe_int(report.get("_combat_pre_ext_day"), _safe_int(sess.get("current_day"), 1))
    pre_ext_minute_raw = report.get("_combat_pre_ext_minute")
    pre_ext_minute = _safe_int(
        pre_ext_minute_raw if pre_ext_minute_raw is not None else sess.get("current_minute"),
        0,
    )

    # 1. Context-aware public-venue witness epistemic facts
    if outcome in ("victory", "defeat_extracted", "retreat", "parley_resolved") and event.surviving_witnesses:
        from mechanics.social.epistemic.epistemic_engine import record_combat_witness_facts

        non_lethal_ko = bool(report.get("_combat_non_lethal_ko"))
        was_provoked = bool(report.get("_combat_was_provoked"))
        is_self_defense = bool(report.get("_combat_is_self_defense"))
        raw_concealed = report.get("_combat_is_face_concealed")
        is_concealed: Optional[bool] = bool(raw_concealed) if raw_concealed is not None else None
        ep_res = record_combat_witness_facts(
            sid,
            sess,
            outcome,
            location_node_id=loc_node_id,
            surviving_witnesses=event.surviving_witnesses or (),
            enemies=enemies_snap,
            non_lethal_ko=non_lethal_ko,
            was_provoked=was_provoked,
            is_self_defense=is_self_defense,
            is_face_concealed=is_concealed,
            turn=_safe_int(event.turn, 0),
            persist_db=persist_db,
        )
        if ep_res.get("published"):
            is_crime = bool(ep_res.get("is_crime"))
            _append_unique_world_impact(
                report,
                {
                    "id": f"witness_{'crime' if is_crime else 'rumor'}_{_slugify(report_id)}",
                    "source": "world_bridge",
                    "label_key": "combat.impact.witness_crime" if is_crime else "combat.impact.witness_rumor",
                    "label_fallback": get_combat_bridge_label(
                        "impact.witness_crime" if is_crime else "impact.witness_rumor",
                        lang,
                    ),
                    "severity": int(ep_res.get("severity", 1)),
                    "culprit": str(ep_res.get("culprit_actor_key") or "player"),
                },
            )

    # 2. Deterministic throttled PeerPulse buzz (phone-enabled scenarios only)
    if outcome in ("victory", "defeat_extracted", "parley_resolved", "retreat"):
        from mechanics.phone.gossip_feed import build_combat_peerpulse_event

        is_public_brawl = _is_public_venue_for_node(sid, sess, loc_node_id, origin_loc)
        pp_loc = (
            str((report.get("extraction") or {}).get("to_location") or origin_loc)
            if outcome == "defeat_extracted"
            else origin_loc
        )
        pp_post = build_combat_peerpulse_event(
            sid,
            sess,
            outcome,
            enemies=enemies_snap,
            location=pp_loc,
            current_day=pre_ext_day,
            is_public_brawl=is_public_brawl,
            language=lang,
            persist_db=persist_db,
        )
        if pp_post is not None:
            _append_unique_world_impact(
                report,
                {
                    "id": f"peerpulse_{_slugify(str(pp_post.get('id') or report_id))}",
                    "source": "world_bridge",
                    "label_key": "combat.impact.peerpulse_buzz",
                    "label_fallback": get_combat_bridge_label("impact.peerpulse_buzz", lang),
                    "tag": str(pp_post.get("tag") or "combat_notable"),
                },
            )
        elif persist_db:
            _strip_world_impact_prefixes(report, ("peerpulse_",))

    # 3. Eligible story-quest Threat Clock (+1 extraction, -1 decisive vanguard/boss victory)
    extra_map = _parse_extra_dict(sess)
    tc_guard_key = "_threat_clock_applied_report_id"
    if outcome in ("defeat_extracted", "victory") and sid > 0:
        from mechanics.narrative.quests.threat_clock import adjust_threat_clock_for_combat

        already_ticked = str(sess.get(tc_guard_key) or extra_map.get(tc_guard_key) or "") == report_id
        tc_res = adjust_threat_clock_for_combat(
            sid,
            outcome,
            enemies=enemies_snap,
            turn_number=_safe_int(event.turn, 0) or None,
            persist_db=(persist_db and not already_ticked),
        )
        tc_delta = _safe_int(tc_res.get("delta"), 0)
        if tc_delta != 0:
            if persist_db and not already_ticked and tc_res.get("persisted"):
                try:
                    db.update_session(sid, extra={tc_guard_key: report_id})
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as err:
                    log.warning("Could not persist threat clock guard for session %s: %s", sid, err)
            if outcome == "defeat_extracted" and isinstance(report.get("extraction"), dict):
                report["extraction"]["threat_clock_delta"] = tc_delta
            if tc_delta > 0:
                _append_unique_world_impact(
                    report,
                    {
                        "id": f"threat_clock_up_{_slugify(report_id)}",
                        "source": "world_bridge",
                        "label_key": "combat.impact.threat_clock_up",
                        "label_fallback": get_combat_bridge_label("impact.threat_clock_up", lang),
                        "delta": tc_delta,
                    },
                )
            else:
                _append_unique_world_impact(
                    report,
                    {
                        "id": f"threat_clock_down_{_slugify(report_id)}",
                        "source": "world_bridge",
                        "label_key": "combat.impact.threat_clock_down",
                        "label_fallback": get_combat_bridge_label("impact.threat_clock_down", lang),
                        "delta": tc_delta,
                    },
                )
        elif persist_db and not already_ticked:
            if isinstance(report.get("extraction"), dict):
                report["extraction"]["threat_clock_delta"] = 0
            _strip_world_impact_prefixes(report, ("threat_clock_up_", "threat_clock_down_"))

    # 4. School-hours pass-exempt medical excuse (high_school_drama / anomalous_high)
    if outcome == "defeat_extracted" and sid > 0:
        lead_uid = _safe_int(event.party_uids[0], 0) if event.party_uids else _safe_int(sess.get("host_user_id"), 0)
        med_res: Dict[str, Any] = {"filed": False, "eligible": False}
        if lead_uid > 0:
            from mechanics.academics.attendance import file_medical_excuse_for_extraction

            med_res = file_medical_excuse_for_extraction(
                sid,
                lead_uid,
                current_day=pre_ext_day,
                current_minute=pre_ext_minute,
                turn_number=_safe_int(event.turn, 0),
                session=sess,
                persist_db=persist_db,
            )
        if persist_db:
            filed_ok = bool(med_res.get("filed"))
            if isinstance(report.get("extraction"), dict):
                report["extraction"]["medical_excuse_filed"] = filed_ok
            if filed_ok:
                _append_unique_world_impact(
                    report,
                    {
                        "id": f"medical_excuse_{_slugify(report_id)}",
                        "source": "world_bridge",
                        "label_key": "combat.impact.medical_excuse",
                        "label_fallback": get_combat_bridge_label("impact.medical_excuse", lang),
                    },
                )
            else:
                _strip_world_impact_prefixes(report, ("medical_excuse_",))
        elif med_res.get("filed") or med_res.get("eligible"):
            if isinstance(report.get("extraction"), dict):
                report["extraction"]["medical_excuse_filed"] = True
            _append_unique_world_impact(
                report,
                {
                    "id": f"medical_excuse_{_slugify(report_id)}",
                    "source": "world_bridge",
                    "label_key": "combat.impact.medical_excuse",
                    "label_fallback": get_combat_bridge_label("impact.medical_excuse", lang),
                },
            )


def _subscribe_bridge_handler(event_type: type, handler: Callable[..., Any]) -> None:
    existing = bus._handlers.get(event_type, [])
    bus._handlers[event_type] = [
        fn
        for fn in existing
        if not (getattr(fn, "__module__", None) == __name__ and getattr(fn, "__name__", "") == handler.__name__)
    ]
    bus.subscribe(event_type, handler)


def register_world_bridge() -> None:
    """Idempotently register Pack C Hook 1 provider and Hook 3 CombatEndedEvent subscriber."""
    register_context_provider("world_bridge", world_context_provider)
    _subscribe_bridge_handler(CombatEndedEvent, handle_world_combat_ended)


__all__ = [
    "AUTHORITY_STANDING_THRESHOLD",
    "TACTICAL_INTEL_ACC_BONUS",
    "TACTICAL_INTEL_WEAKNESS_DMG_MULT",
    "handle_world_combat_ended",
    "is_tactical_intel_round_one",
    "register_world_bridge",
    "world_context_provider",
]
