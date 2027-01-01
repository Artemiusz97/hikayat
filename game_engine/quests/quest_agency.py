from __future__ import annotations

import copy
import logging
import re
import time
from typing import Any, Dict, List, Mapping, Optional

log = logging.getLogger(__name__)

import db
from mechanics.system import skill_check
from game_engine.quests.quest_lifecycle import (
    complete_remediation_bounty_if_linked,
    evaluate_skipped_threatened_optionals,
    resolve_chapter_transition,
    sanitize_dossier_prose,
)
from mechanics.narrative.quests.campaign_spine import update_campaign_ending_axes
from mechanics.narrative.quests.clues import evaluate_clue_deduction
from mechanics.narrative.quests.heat_engine import (
    _is_v2_dossier,
    adjust_quest_heat,
)
from mechanics.narrative.quests.situation_evaluator import (
    _ensure_direct_client_turn_in,
    _recompute_unknowns_and_climax,
)
from mechanics.narrative.scene.dossier_compiler import format_venue_display
from mechanics.narrative.quests.quest_engines import (
    get_masked_climax_teaser,
    normalize_quest_locale,
    render_world_scar_spec,
)
from mechanics.narrative.quests.threat_clock import (
    get_threat_clock_view,
    get_threat_threshold_text,
)
from mechanics.world.locations.access_gate import get_node_effective_access_info
from mechanics.world.locations.hierarchy import (
    clean_narrative_location_arrows,
    dedupe_location_stutter,
    format_clean_location_badge,
    resolve_session_location_tokens,
)
from mechanics.world.events.engine import spawn_quest_world_scar


def _safe_int_eq(val_a: Any, val_b: Any) -> bool:
    try:
        return val_a is not None and val_b is not None and int(val_a) == int(val_b)
    except (ValueError, TypeError):
        return False


def _normalize_clue_graph_list(raw_cg: Any) -> List[Dict[str, Any]]:
    if isinstance(raw_cg, dict):
        items = raw_cg.get("nodes") if isinstance(raw_cg.get("nodes"), (list, tuple)) else list(raw_cg.values())
    elif isinstance(raw_cg, (list, tuple)):
        items = raw_cg
    else:
        return []
    return [n for n in items if isinstance(n, dict)]


def _normalize_lead_target_key(waypoint_or_lead: Dict[str, Any]) -> str:
    raw = (
        waypoint_or_lead.get("lead_id")
        or waypoint_or_lead.get("target_npc")
        or waypoint_or_lead.get("stage_label")
        or waypoint_or_lead.get("title")
        or f"stage_{waypoint_or_lead.get('stage_index', 1)}"
    )
    return str(raw).strip().lower()


def _is_v2_red_herring_allowed(
    dossier: Mapping[str, Any],
    quest: Mapping[str, Any] | None = None,
) -> bool:
    """Red herrings are permitted strictly on main_story MYSTERY_CASE / SOCIAL_BROKERAGE dossiers."""
    family = str(dossier.get("family_tier") or "").strip().lower()
    is_main = family in ("story", "main_story") or bool((quest or {}).get("is_story_quest"))
    engine = str(dossier.get("engine") or (quest or {}).get("engine") or "").strip().upper()
    return is_main and engine in ("MYSTERY_CASE", "SOCIAL_BROKERAGE")


def _match_clue_graph_node(
    cg: List[Dict[str, Any]],
    quest_id: str,
    clue_row: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    c_qid = str(clue_row.get("quest_id") or "").strip()
    if c_qid and c_qid != str(quest_id or "").strip():
        return None
    raw_id = clue_row.get("id")
    c_title = str(clue_row.get("title") or "").strip().lower()
    for n in cg:
        if _safe_int_eq(n.get("clue_id"), raw_id):
            return n
        if str(n.get("title") or "").strip().lower() == c_title and c_title:
            return n
    return None


def _is_red_herring_node(node: Mapping[str, Any] | None) -> bool:
    return bool(
        node
        and (node.get("is_red_herring") or str(node.get("clue_tier") or "").strip().lower() == "red_herring")
    )


def _apply_accusation_faction_rep_penalty(
    session_id: int,
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any],
    *,
    delta: int = -15,
) -> int:
    """Apply sponsoring/linked faction reputation penalty once for a wrong formal accusation."""
    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    q_notes = str((quest or {}).get("quest_notes") or "")
    fac_match = re.search(r"faction:\s*(?:faction:)?([A-Za-z0-9_-]+)", q_notes, re.IGNORECASE)
    fac_id = (
        fac_match.group(1)
        if fac_match
        else str(sg.get("faction_id") or climax.get("faction_id") or dossier.get("faction_id") or "").strip()
    )
    if not fac_id:
        return 0
    fac_norm = fac_id.lower()
    fac_spaced = fac_norm.replace("_", " ")
    try:
        with db.get_conn() as conn:
            cur = conn.execute(
                """UPDATE factions
                   SET reputation_score = MAX(-100, MIN(100, reputation_score + ?)), updated_at=?
                   WHERE session_id=? AND (faction_id=? OR faction_id=? OR lower(name)=? OR lower(name)=?)""",
                (int(delta), time.time(), session_id, fac_norm, fac_spaced, fac_norm, fac_spaced),
            )
            return int(delta) if cur.rowcount > 0 else 0
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return 0


def _resolve_v2_caseboard_pair(
    session_id: int,
    dos: Mapping[str, Any],
    clue_a: Mapping[str, Any],
    clue_b: Mapping[str, Any],
    *,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Optional Caseboard pairing for Truth Graph v2 quests: any two distinct non-red-herring clues succeed."""
    qid = str(dos.get("quest_id") or "").strip()
    q_obj = db.get_quest_by_id(session_id, qid) or {}
    cg = _normalize_clue_graph_list(dos.get("clue_graph"))
    node_a = _match_clue_graph_node(cg, qid, clue_a) if cg else None
    node_b = _match_clue_graph_node(cg, qid, clue_b) if cg else None

    if _is_red_herring_node(node_a) or _is_red_herring_node(node_b):
        if _is_v2_red_herring_allowed(dos, q_obj):
            return {
                "is_valid": False,
                "is_red_herring": True,
                "quest_id": qid,
                "title": "Red Herring Rejected",
                "detail_text": "Cross-referencing exposes one of these items as an uncorroborated plant. Genuine leads remain unconsumed.",
                "xp_awarded": 0,
            }
        return {
            "is_valid": False,
            "is_red_herring": False,
            "red_herring_disallowed": True,
            "quest_id": qid,
            "title": "Red Herring Disallowed",
            "detail_text": "Red-herring leads are not permitted on this contract.",
            "xp_awarded": 0,
        }

    if node_a is not None and node_b is not None:
        same_ck = bool(node_a.get("clue_key") and node_a.get("clue_key") == node_b.get("clue_key"))
        if same_ck or node_a is node_b:
            return {
                "is_valid": False,
                "quest_id": qid,
                "title": "Duplicate Lead",
                "detail_text": "Select two distinct evidence leads to form a Caseboard deduction.",
                "xp_awarded": 0,
            }

    prev_climax = copy.deepcopy(dict(dos.get("climax_spec") or {}))
    prev_twist = copy.deepcopy(dict(dos.get("twist_spec") or {}))
    climax = copy.deepcopy(prev_climax)
    twist = copy.deepcopy(prev_twist)
    sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))

    climax["is_unlocked"] = True
    climax["shortcut_unlocked"] = True
    climax["bypass_unlocked"] = True
    climax["gate_type"] = "open"
    climax["gate_mode"] = "open"
    clr_locs = [str(x) for x in (climax.get("earned_clearance_locations") or []) if x]
    clx_l = str(climax.get("location") or "").strip()
    if clx_l and clx_l not in clr_locs:
        clr_locs.append(clx_l)
    climax["earned_clearance_locations"] = clr_locs

    all_unk_ids = {
        str(u.get("unknown_id") or "").strip()
        for u in (sg.get("unknowns") or ())
        if isinstance(u, Mapping) and str(u.get("unknown_id") or "").strip()
    }
    _recompute_unknowns_and_climax(
        sg,
        climax,
        resolved_unknown_ids=all_unk_ids,
        resolved_by="caseboard_breakthrough",
    )

    twist_alts_added: List[Dict[str, Any]] = []
    if twist.get("has_twist"):
        twist["is_discovered"] = True
        world_nodes = db.get_session_world_nodes(session_id) or []
        nodes_by_id = {
            str(n.get("node_id") or "").strip(): n
            for n in world_nodes
            if isinstance(n, Mapping) and n.get("node_id")
        }
        dos_with_twist = dict(dos)
        dos_with_twist["twist_spec"] = twist
        _, twist_alts_added = _sync_twist_turn_in_or_climax_alternates(
            quest_id=qid,
            quest_row=q_obj,
            dossier=dos_with_twist,
            sg=sg,
            nodes_by_id=nodes_by_id,
        )

    climax["situation_graph"] = sg
    sess_for_turn = db.get_session(session_id) or {}
    eff_turn = int(db.infer_session_turn(sess_for_turn))
    cur_ch = int(db.get_session_chapter(session_id) or 1)
    culprit_label = str(climax.get("true_culprit") or climax.get("target_npc") or "Confirmed Trail").strip()
    conclusion = sanitize_dossier_prose(
        str(
            (node_a or {}).get("conclusion")
            or (node_b or {}).get("conclusion")
            or f"Corroborated evidence identifies {culprit_label} and confirms the route to {climax.get('location') or 'the primary target'}."
        )
    )
    title_out = f"Breakthrough: {culprit_label}"
    unlocked_opts: List[Any] = []
    synth_id = 0

    with db.UnitOfWork():
        db.unlock_climax_waypoint(
            session_id,
            qid,
            str(climax.get("location") or ""),
            str(climax.get("true_culprit") or climax.get("target_npc") or ""),
        )
        if climax != prev_climax:
            db.append_dossier_state_event(session_id, qid, eff_turn, "climax_spec", prev_climax, climax)
        if twist != prev_twist:
            db.append_dossier_state_event(session_id, qid, eff_turn, "twist_spec", prev_twist, twist)
        db.upsert_quest_dossier(
            session_id,
            qid,
            climax_spec=climax,
            twist_spec=twist,
            engaged_flag=1,
            sync_projection=True,
        )

        if twist.get("is_discovered") and twist.get("twist_type") == "client_culprit":
            cb_flip = dos.get("cast_bindings") or {}
            cli_flip = str((cb_flip.get("client") or {}).get("name") or "").strip() if isinstance(cb_flip.get("client"), dict) else ""
            if cli_flip and cli_flip.lower() != str(climax.get("true_culprit") or "").strip().lower():
                try:
                    from mechanics.narrative.quests.chapter_plan import (
                        apply_deterministic_downstream_restitch,
                        schedule_restitch_downstream_quest_stages,
                    )

                    restitched_cb = apply_deterministic_downstream_restitch(
                        session_id,
                        qid,
                        "twist_culprit_flip",
                        {"new_culprit": cli_flip},
                    )
                    if restitched_cb:
                        climax = dict(restitched_cb.get("climax_spec") or climax)
                    schedule_restitch_downstream_quest_stages(
                        session_id,
                        qid,
                        "twist_culprit_flip",
                        {"new_culprit": cli_flip},
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as exc:
                    log.debug("Downstream twist restitch skipped for %s: %s", qid, exc)

        try:
            from game_engine.quests.quest_turn_resolver import unlock_hidden_quest_optional
            unlocked_opts = unlock_hidden_quest_optional(
                session_id, quest_id=qid, trigger_source="clue_found", turn_number=eff_turn
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as exc:
            log.debug("unlock_hidden_quest_optional skipped for %s: %s", qid, exc)

        if "anomaly_bp:" in str(q_obj.get("quest_notes") or "") or "anomaly_blueprint:" in str(q_obj.get("quest_notes") or ""):
            try:
                from mechanics.world.events.anomalous import reveal_anomaly_dossier
                reveal_anomaly_dossier(session_id, quest_id=qid)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as exc:
                log.debug("reveal_anomaly_dossier skipped for %s: %s", qid, exc)

        synth_id = db.synthesize_deduction_clue(
            session_id,
            [int(clue_a["id"]), int(clue_b["id"])],
            title_out,
            conclusion,
            chapter=cur_ch,
        )
        if synth_id:
            db.verify_session_clue(int(synth_id), session_id=session_id)
        _caseboard_owner = db.get_session_owner_id(session_id)
        for uid in ([_caseboard_owner] if _caseboard_owner else ([int(user_id)] if user_id else [])):
            try:
                db.add_xp(int(uid), 50, session_id=session_id)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as exc:
                log.debug("Caseboard XP award failed for user %s: %s", uid, exc)

    return {
        "is_valid": True,
        "partial_corroboration": False,
        "shortcut_unlocked": True,
        "threat_clock_paused": False,
        "quest_id": qid,
        "synthesized_clue_id": synth_id,
        "title": title_out,
        "detail_text": conclusion,
        "climax_unlocked": bool(climax.get("is_unlocked")),
        "twist_revealed": bool(twist.get("is_discovered")),
        "twist_alternates_added": twist_alts_added,
        "unlocked_optionals": unlocked_opts,
        "xp_awarded": 50,
    }


def resolve_caseboard_deduction(
    session_id: int,
    clue_a_id: int,
    clue_b_id: Optional[int] = None,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Deterministic Logic Caseboard Pairing (Decision 16):
    - Evaluates `clue_graph` edges deterministically (ZERO fake percentage RNG rolls!).
    - Rejects red herrings cleanly without consuming genuine leads.
    - Valid corroborating pairs unlock `climax_spec['is_unlocked'] = True`, reveal `twist_spec['is_discovered'] = True`,
      synthesize a Breakthrough clue, and award `+50 XP`.
    """
    if not clue_a_id:
        return {"is_valid": False, "title": "Missing Lead", "detail_text": "Select an initial evidence lead."}
    # Folklore Recognition (-1 Stage 1 Clue Requirement, min 1) for previously Verified/Contained Codex entities
    clue_a = db.get_session_clue_by_id(int(clue_a_id)) if clue_a_id else None
    if clue_a and not clue_a.get("is_consumed"):
        qid_rec = str(clue_a.get("quest_id") or "")
        q_rec = db.get_quest_by_id(session_id, qid_rec) if qid_rec else None
        if q_rec and ("anomaly_bp:" in str(q_rec.get("quest_notes") or "") or "anomaly_blueprint:" in str(q_rec.get("quest_notes") or "")):
            try:
                from mechanics.world.anomalies.anomaly_engine import parse_blueprint_from_notes
                from mechanics.world.events.anomalous import reveal_anomaly_dossier
                bp_rec = parse_blueprint_from_notes(str(q_rec.get("quest_notes") or ""))
                uids_rec = db.get_session_participant_user_ids(session_id) or ([int(user_id)] if user_id else [])
                if bp_rec and bp_rec.get("codex_id") and db.user_has_folklore_recognition(
                    uids_rec, str(bp_rec["codex_id"]), session_id=session_id
                ):
                    dos_rec = db.get_quest_dossier(session_id, qid_rec)
                    cg_rec = _normalize_clue_graph_list((dos_rec or {}).get("clue_graph"))
                    is_rh = any(
                        (n.get("clue_id") and _safe_int_eq(n["clue_id"], clue_a_id) and n.get("is_red_herring"))
                        for n in cg_rec
                    )
                    if not is_rh and (not clue_b_id or _safe_int_eq(clue_a_id, clue_b_id)):
                        rev_rec = reveal_anomaly_dossier(session_id, quest_id=qid_rec)
                        bp_unm = rev_rec.get("blueprint") or bp_rec
                        canon_nm = str(bp_unm.get("canonical_name") or bp_unm.get("name") or "Known Folklore Entity")
                        if dos_rec:
                            prev_c = dict(dos_rec.get("climax_spec") or {})
                            climax_r = dict(prev_c)
                            climax_r["is_unlocked"] = True
                            db.unlock_climax_waypoint(session_id, qid_rec, str(climax_r.get("location") or ""), str(climax_r.get("true_culprit") or canon_nm))
                            eff_t = int(db.infer_session_turn(db.get_session(session_id) or {}))
                            if climax_r != prev_c:
                                db.append_dossier_state_event(session_id, qid_rec, eff_t, "climax_spec", prev_c, climax_r)
                            db.upsert_quest_dossier(session_id, qid_rec, climax_spec=climax_r, engaged_flag=1)
                        unlocked_opts_r = []
                        try:
                            from game_engine.quests.quest_turn_resolver import unlock_hidden_quest_optional
                            unlocked_opts_r = unlock_hidden_quest_optional(session_id, quest_id=qid_rec, trigger_source="clue_found")
                        except Exception:
                            pass
                        cur_ch_r = int(db.get_session_chapter(session_id) or 1)
                        title_r = f"Folklore Recognition: {canon_nm}"
                        detail_r = f"Prior Codex knowledge immediately identified {canon_nm}'s signature from a single field clue!"
                        synth_r = db.synthesize_deduction_clue(session_id, [int(clue_a_id)], title_r, detail_r, chapter=cur_ch_r)
                        for uid_r in uids_rec:
                            try:
                                db.add_xp(int(uid_r), 50, session_id=session_id)
                            except Exception:
                                pass
                        return {
                            "is_valid": True,
                            "folklore_recognition": True,
                            "quest_id": qid_rec,
                            "synthesized_clue_id": synth_r,
                            "title": title_r,
                            "detail_text": detail_r,
                            "climax_unlocked": True,
                            "unlocked_optionals": unlocked_opts_r,
                            "xp_awarded": 50,
                        }
            except Exception:
                pass

    if clue_a and clue_a.get("is_consumed"):
        return {
            "is_valid": False,
            "title": "Lead Already Consumed",
            "detail_text": "This evidence lead was already consumed in a prior breakthrough.",
        }

    if not clue_b_id or (clue_b_id and int(clue_a_id) == int(clue_b_id)):
        return {
            "is_valid": False,
            "title": "Folklore Recognition Required",
            "detail_text": "Single-clue deduction requires prior Folklore Recognition (verified in Codex) for this entity.",
        }

    clue_b = db.get_session_clue_by_id(int(clue_b_id))
    if not clue_a or not clue_b:
        return {"is_valid": False, "title": "Missing Evidence", "detail_text": "One or both evidence records were not found."}
    if clue_a.get("is_consumed") or clue_b.get("is_consumed"):
        return {"is_valid": False, "title": "Already Synthesized", "detail_text": "One or both leads have already been consumed."}

    qid_a = str(clue_a.get("quest_id") or "").strip()
    qid_b = str(clue_b.get("quest_id") or "").strip()
    if qid_a and qid_a == qid_b:
        dos_same = db.get_quest_dossier(session_id, qid_a)
        if dos_same and _is_v2_dossier(dos_same):
            return _resolve_v2_caseboard_pair(session_id, dos_same, clue_a, clue_b, user_id=user_id)

    qids_to_check = [q for q in (clue_a.get("quest_id"), clue_b.get("quest_id")) if q]
    dossiers = (
        [d for qid in dict.fromkeys(qids_to_check) if (d := db.get_quest_dossier(session_id, str(qid)))]
        or db.get_session_quest_dossiers(session_id, status_stage="compiled")
    )

    for dos in dossiers:
        cg = _normalize_clue_graph_list(dos.get("clue_graph"))
        if not cg:
            continue

        def _match_node(clue_row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            c_qid = str(clue_row.get("quest_id") or "").strip()
            if c_qid and c_qid != str(dos.get("quest_id") or "").strip():
                return None
            raw_id = clue_row.get("id")
            c_title = str(clue_row.get("title") or "").strip().lower()
            for n in cg:
                if _safe_int_eq(n.get("clue_id"), raw_id):
                    return n
                if str(n.get("title") or "").strip().lower() == c_title and c_title:
                    return n
            return None

        node_a = _match_node(clue_a)
        node_b = _match_node(clue_b)
        if node_a or node_b:
            is_a_rh = bool(node_a and (node_a.get("is_red_herring") or str(node_a.get("clue_tier") or "").lower() == "red_herring"))
            is_b_rh = bool(node_b and (node_b.get("is_red_herring") or str(node_b.get("clue_tier") or "").lower() == "red_herring"))
            if is_a_rh or is_b_rh:
                if _is_v2_dossier(dos) and not _is_v2_red_herring_allowed(
                    dos, db.get_quest_by_id(session_id, str(dos.get("quest_id") or ""))
                ):
                    return {
                        "is_valid": False,
                        "is_red_herring": False,
                        "red_herring_disallowed": True,
                        "title": "Red Herring Disallowed",
                        "detail_text": "Red-herring leads are not permitted on this contract.",
                        "xp_awarded": 0,
                    }
                return {
                    "is_valid": False,
                    "is_red_herring": True,
                    "title": "Red Herring Rejected",
                    "detail_text": "Cross-referencing exposes one of these items as an uncorroborated plant. Genuine leads remain unconsumed.",
                    "xp_awarded": 0,
                }
            def _nodes_paired(na: Dict[str, Any], nb: Dict[str, Any], other_cid: Any) -> bool:
                pw_raw = na.get("paired_with") if na.get("paired_with") is not None else na.get("pairs_with")
                pw_list = pw_raw if isinstance(pw_raw, list) else ([pw_raw] if pw_raw is not None else [])
                pw_strs = {str(x).strip() for x in pw_list if x is not None and str(x).strip()}
                cand_strs = {
                    str(nb.get("clue_key") or "").strip(),
                    str(nb.get("clue_id") or "").strip(),
                    str(other_cid or "").strip(),
                } - {""}
                return bool(pw_strs & cand_strs)

            if node_a and node_b:
                same_ck = bool(node_a.get("clue_key") and node_a.get("clue_key") == node_b.get("clue_key"))
                if same_ck or node_a is node_b:
                    continue
                grp_a = str(node_a.get("corroboration_group") or dos["quest_id"]).strip()
                grp_b = str(node_b.get("corroboration_group") or dos["quest_id"]).strip()
                same_group = bool(grp_a and grp_b and grp_a == grp_b)
                tier_a = str(node_a.get("clue_tier") or "").strip().lower()
                tier_b = str(node_b.get("clue_tier") or "").strip().lower()
                legacy_paired = _nodes_paired(node_a, node_b, clue_b_id) or _nodes_paired(node_b, node_a, clue_a_id)

                if tier_a == "key_clue" and tier_b == "key_clue" and same_group and not legacy_paired:
                    climax_ro = dos.get("climax_spec") or {}
                    twist_ro = dos.get("twist_spec") or {}
                    clk_ro = climax_ro.get("threat_clock") or {}
                    return {
                        "is_valid": True,
                        "partial_corroboration": True,
                        "shortcut_unlocked": False,
                        "threat_clock_paused": bool(clk_ro.get("paused_by_breakthrough") or clk_ro.get("paused")),
                        "quest_id": str(dos["quest_id"]),
                        "title": "Corroborating Lead Confirmed",
                        "detail_text": (
                            "Both stage findings align along the same investigation chain. "
                            "Pair either Key Clue with a Bonus or Optional corroborating lead to trigger a direct Breakthrough shortcut."
                        ),
                        "climax_unlocked": bool(climax_ro.get("is_unlocked")),
                        "twist_revealed": bool(twist_ro.get("is_discovered")),
                        "xp_awarded": 0,
                    }

                has_corroborator = same_group and ("corroborating" in (tier_a, tier_b))
                if not (has_corroborator or legacy_paired):
                    continue

                qid = str(dos["quest_id"])
                prev_climax = copy.deepcopy(dos.get("climax_spec") or {})
                prev_twist = copy.deepcopy(dos.get("twist_spec") or {})
                climax = copy.deepcopy(prev_climax)
                twist = copy.deepcopy(prev_twist)
                if has_corroborator or node_a.get("unlocks_climax") or node_b.get("unlocks_climax"):
                    climax["is_unlocked"] = True
                    climax["shortcut_unlocked"] = True
                    climax["bypass_unlocked"] = True
                    clr_locs = [str(x) for x in (climax.get("earned_clearance_locations") or []) if x]
                    clx_l = str(climax.get("location") or "").strip()
                    if clx_l and clx_l not in clr_locs:
                        clr_locs.append(clx_l)
                    climax["earned_clearance_locations"] = clr_locs
                    m_stages = [dict(st) for st in (climax.get("main_stages") or []) if isinstance(st, dict)]
                    has_explicit_climax = any(bool(s.get("is_climax_stage")) for s in m_stages)
                    for idx_ms, st_item in enumerate(m_stages):
                        is_clx = bool(st_item.get("is_climax_stage")) or (not has_explicit_climax and idx_ms == len(m_stages) - 1)
                        if is_clx:
                            st_item["status"] = "active"
                        elif str(st_item.get("status") or "").lower() not in ("completed", "bypassed") and not st_item.get("completed"):
                            st_item["status"] = "bypassed"
                    climax["main_stages"] = m_stages
                    clk_bt = dict(climax.get("threat_clock") or {})
                    clk_bt["paused_by_breakthrough"] = True
                    climax["threat_clock"] = clk_bt
                    db.unlock_climax_waypoint(
                        session_id,
                        qid,
                        str(climax.get("location") or ""),
                        str(climax.get("true_culprit") or ""),
                    )
                if (has_corroborator or node_a.get("reveals_twist") or node_b.get("reveals_twist")) and twist.get("has_twist"):
                    twist["is_discovered"] = True
                sess_for_turn = db.get_session(session_id) or {}
                eff_turn = int(db.infer_session_turn(sess_for_turn))
                if climax != prev_climax:
                    db.append_dossier_state_event(session_id, qid, eff_turn, "climax_spec", prev_climax, climax)
                if twist != prev_twist:
                    db.append_dossier_state_event(session_id, qid, eff_turn, "twist_spec", prev_twist, twist)
                db.upsert_quest_dossier(
                    session_id,
                    qid,
                    climax_spec=climax,
                    twist_spec=twist,
                    engaged_flag=1,
                    sync_projection=True,
                )
                if twist.get("is_discovered") and twist.get("twist_type") == "client_culprit":
                    cb_flip = dos.get("cast_bindings") or {}
                    cli_flip = str((cb_flip.get("client") or {}).get("name") or "").strip() if isinstance(cb_flip.get("client"), dict) else ""
                    if cli_flip and cli_flip.lower() != str(climax.get("true_culprit") or "").strip().lower():
                        try:
                            from mechanics.narrative.quests.chapter_plan import (
                                apply_deterministic_downstream_restitch,
                                schedule_restitch_downstream_quest_stages,
                            )

                            restitched_cb = apply_deterministic_downstream_restitch(
                                session_id,
                                qid,
                                "twist_culprit_flip",
                                {"new_culprit": cli_flip},
                            )
                            if restitched_cb:
                                climax = dict(restitched_cb.get("climax_spec") or climax)
                            schedule_restitch_downstream_quest_stages(
                                session_id,
                                qid,
                                "twist_culprit_flip",
                                {"new_culprit": cli_flip},
                            )
                        except Exception:
                            pass
                unlocked_opts = []
                try:
                    from game_engine.quests.quest_turn_resolver import unlock_hidden_quest_optional
                    unlocked_opts = unlock_hidden_quest_optional(session_id, quest_id=qid, trigger_source="clue_found", turn_number=eff_turn)
                except Exception:
                    pass
                q_chk_anom = db.get_quest_by_id(session_id, qid) or {}
                if "anomaly_bp:" in str(q_chk_anom.get("quest_notes") or "") or "anomaly_blueprint:" in str(q_chk_anom.get("quest_notes") or ""):
                    try:
                        from mechanics.world.events.anomalous import reveal_anomaly_dossier
                        reveal_anomaly_dossier(session_id, quest_id=qid)
                    except Exception:
                        pass

                cur_ch = int(db.get_session_chapter(session_id) or 1)
                conclusion = sanitize_dossier_prose(
                    str(
                        node_a.get("conclusion")
                        or node_b.get("conclusion")
                        or f"Corroborated evidence confirms the route to {climax.get('location') or 'the primary target'}."
                    )
                )
                title_out = f"Breakthrough: {climax.get('true_culprit') or 'Confirmed Trail'}"
                synth_id = db.synthesize_deduction_clue(
                    session_id,
                    [int(clue_a_id), int(clue_b_id)],
                    title_out,
                    conclusion,
                    chapter=cur_ch,
                )
                _ded_owner = db.get_session_owner_id(session_id)
                for uid in ([_ded_owner] if _ded_owner else ([int(user_id)] if user_id else [])):
                    try:
                        db.add_xp(int(uid), 50, session_id=session_id)
                    except Exception:
                        pass
                clk_final = climax.get("threat_clock") or {}
                return {
                    "is_valid": True,
                    "partial_corroboration": False,
                    "shortcut_unlocked": bool(climax.get("shortcut_unlocked")),
                    "threat_clock_paused": bool(clk_final.get("paused_by_breakthrough") or clk_final.get("paused")),
                    "quest_id": qid,
                    "synthesized_clue_id": synth_id,
                    "title": title_out,
                    "detail_text": conclusion,
                    "climax_unlocked": bool(climax.get("is_unlocked")),
                    "twist_revealed": bool(twist.get("is_discovered")),
                    "unlocked_optionals": unlocked_opts,
                    "xp_awarded": 50,
                }

    sess = db.get_session(session_id) or {}
    scen_key = str(sess.get("scenario") or "fantasy")
    is_valid, title, detail_text = evaluate_clue_deduction(clue_a, clue_b, scen_key=scen_key)
    if not is_valid:
        return {"is_valid": False, "title": title or "No Logical Link", "detail_text": detail_text, "xp_awarded": 0}

    cur_ch = int(db.get_session_chapter(session_id) or 1)
    synth_id = db.synthesize_deduction_clue(
        session_id,
        [int(clue_a_id), int(clue_b_id)],
        title,
        detail_text,
        chapter=cur_ch,
    )
    _ded_owner2 = db.get_session_owner_id(session_id)
    for uid in ([_ded_owner2] if _ded_owner2 else ([int(user_id)] if user_id else [])):
        try:
            db.add_xp(int(uid), 50, session_id=session_id)
        except Exception:
            pass
    return {
        "is_valid": True,
        "synthesized_clue_id": synth_id,
        "title": title,
        "detail_text": detail_text,
        "xp_awarded": 50,
    }


_AUTHORITY_VENUE_KEYWORDS: tuple[str, ...] = (
    "agency hq", "headquarters", "bureau", "city hall", "civic court", "guard post",
    "barracks", "precinct", "police", "tribunal", "courtroom", "magistrate",
    "student council", "guild hall", "guildhall", "command center", "directorate",
    "shrine office", "consulate", "embassy", "watch house",
)

_FENCE_SHADY_KEYWORDS: tuple[str, ...] = (
    "black market", "pawn", "fence", "exchange", "syndicate", "smuggl",
    "under-city", "undercity", "catacomb", "backroom", "back room", "night market",
    "auction", "dockside", "dive bar", "merchant", "shop", "market", "bazaar",
    "store", "curio", "boutique", "vendor", "trader", "stall",
)

_MERCHANT_NPC_KEYWORDS: tuple[str, ...] = (
    "merchant", "shopkeeper", "vendor", "trader", "broker", "fence", "smuggler",
    "pawnbroker", "appraiser", "clerk", "dealer", "fixer", "quartermaster",
)

_ACCUSATION_ELIGIBLE_ENGINES: frozenset[str] = frozenset({"MYSTERY_CASE", "SOCIAL_BROKERAGE"})
_NON_ACCUSATION_FAMILIES: frozenset[str] = frozenset({"dispatch", "rumor", "minor", "micro"})
_NON_ACCUSATION_PREFIXES: tuple[str, ...] = ("MAND-", "RMR-", "MNR-")
_NON_CULPRIT_ARCHETYPE_KEYWORDS: tuple[str, ...] = (
    "anomalous entity",
    "anomalous phenomenon",
    "hunted entity",
    "live specimen",
    "spatial distortion",
    "dungeon mapping",
    "rune archaeology",
    "derelict",
    "toxic",
    "containment",
)


def _is_anomalous_or_nonperson_actor(
    entry: Any,
    name: str = "",
    quest: Mapping[str, Any] | None = None,
) -> bool:
    """Return True when an actor record, name, or quest denotes an anomaly or anonymous dispatch role."""
    if isinstance(entry, Mapping):
        if entry.get("is_anomalous_entity"):
            return True
        if str(entry.get("npc_type") or "").strip().lower() == "anomaly":
            return True
        if str(entry.get("race") or "").strip().lower() == "anomaly":
            return True
        if str(entry.get("social_role_type") or "").strip().lower() == "anomaly":
            return True
        if str(entry.get("anomalous_npc_tag") or "").strip().lower() == "anomaly_entity":
            return True
    name_low = str(name or (entry.get("name") if isinstance(entry, Mapping) else "") or "").strip().lower()
    if name_low.endswith("dispatch officer"):
        return True
    if isinstance(quest, Mapping):
        notes_low = str(quest.get("quest_notes") or "").lower()
        if any(mk in notes_low for mk in ("anomaly_bp:", "anomaly_blueprint:", "non_hostile_temperament:")):
            return True
        if isinstance(quest.get("anomaly_blueprint"), Mapping) and quest.get("anomaly_blueprint"):
            return True
        if str(quest.get("anomaly_blueprint_json") or "").strip() not in ("", "{}"):
            return True
        if str(quest.get("quest_id") or "").strip().upper().startswith("MAND-"):
            return True
    return False


def quest_supports_suspect_accusation(
    quest: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None,
) -> bool:
    """Return True strictly for secret-gate MYSTERY_CASE / SOCIAL_BROKERAGE whodunit quests."""
    if not isinstance(dossier, Mapping) or dossier.get("status_stage") != "compiled":
        return False
    engine = str(dossier.get("engine") or (quest or {}).get("engine") or "").strip().upper()
    if engine not in _ACCUSATION_ELIGIBLE_ENGINES:
        return False
    family = str(dossier.get("family_tier") or "").strip().lower()
    qid = str((quest or {}).get("quest_id") or dossier.get("quest_id") or "").strip().upper()
    if family in _NON_ACCUSATION_FAMILIES or qid.startswith(_NON_ACCUSATION_PREFIXES):
        return False
    climax = dossier.get("climax_spec") or {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    is_v2_unsolved_culprit = bool(sg and climax_sg and not climax_sg.get("is_culprit_known"))
    gate = str(climax.get("gate_type") or climax.get("gate_mode") or "").strip().lower()
    if gate != "secret" and not is_v2_unsolved_culprit:
        return False
    if isinstance(quest, Mapping):
        if str(quest.get("blueprint_id") or "").strip().upper() == "EXPLORATION_HAZARD":
            return False
        notes_low = str(quest.get("quest_notes") or "").lower()
        if any(mk in notes_low for mk in ("anomaly_bp:", "anomaly_blueprint:", "non_hostile_temperament:", "mandatory_daily:1")):
            return False
        if isinstance(quest.get("anomaly_blueprint"), Mapping) and quest.get("anomaly_blueprint"):
            return False
        if str(quest.get("anomaly_blueprint_json") or "").strip() not in ("", "{}"):
            return False
        probe = " ".join(
            str(quest.get(k) or "") for k in ("quest_type", "title", "objective")
        ).lower()
        if any(kw in probe for kw in _NON_CULPRIT_ARCHETYPE_KEYWORDS):
            return False
    cb = dossier.get("cast_bindings") or {}
    target_entry = cb.get("target") if isinstance(cb, Mapping) else None
    target_name = str(target_entry.get("name") or "") if isinstance(target_entry, Mapping) else ""
    if _is_anomalous_or_nonperson_actor(target_entry, target_name, quest):
        return False
    true_culprit = str(climax.get("true_culprit") or "").strip()
    if not true_culprit:
        return False
    if _is_anomalous_or_nonperson_actor(target_entry if target_name.lower() == true_culprit.lower() else None, true_culprit, quest):
        return False
    return True


def _is_human_witness_record(rec: Mapping[str, Any]) -> bool:
    if rec.get("is_anomalous_entity"):
        return False
    if str(rec.get("npc_type") or "").strip().lower() == "anomaly":
        return False
    return True


def _extract_scene_npc_records(sess: Mapping[str, Any] | None) -> List[Dict[str, Any]]:
    """Collect normalized `{name, role, is_anomalous_entity, npc_type}` records for NPCs physically present."""
    if not isinstance(sess, Mapping):
        return []
    out: List[Dict[str, Any]] = []
    seen_low: set[str] = set()
    for list_key in ("current_npcs", "party_npcs", "temporary_companions"):
        raw = sess.get(list_key)
        if not isinstance(raw, (list, tuple)):
            continue
        for item in raw:
            if isinstance(item, Mapping):
                nm = str(item.get("name") or item.get("npc_name") or "").strip()
                role = str(item.get("role") or (item.get("basic_info") or {}).get("role") or "").strip()
                is_anom = bool(
                    item.get("is_anomalous_entity")
                    or str(item.get("npc_type") or "").strip().lower() == "anomaly"
                    or str(item.get("race") or "").strip().lower() == "anomaly"
                    or str(item.get("social_role_type") or "").strip().lower() == "anomaly"
                    or str(item.get("anomalous_npc_tag") or "").strip().lower() == "anomaly_entity"
                )
                npc_type = str(item.get("npc_type") or ("anomaly" if is_anom else "npc")).strip().lower()
            elif isinstance(item, str):
                nm, role, is_anom, npc_type = item.strip(), "", False, "npc"
            else:
                continue
            if nm and nm.lower() != "none" and nm.lower() not in seen_low:
                seen_low.add(nm.lower())
                out.append({
                    "name": nm,
                    "role": role,
                    "is_anomalous_entity": is_anom,
                    "npc_type": npc_type,
                })
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    for dp in get_session_dialogue_partners(dict(sess)):
        nm = str(dp or "").strip()
        if nm and nm.lower() != "none" and nm.lower() not in seen_low:
            seen_low.add(nm.lower())
            out.append({
                "name": nm,
                "role": "",
                "is_anomalous_entity": False,
                "npc_type": "npc",
            })
    return out


def _is_npc_in_session_scene(sess: Mapping[str, Any] | None, npc_name: str) -> bool:
    """Return True strictly when *npc_name* is physically present in the active scene."""
    target = str(npc_name or "").strip()
    if not target or not isinstance(sess, Mapping):
        return False
    from mechanics.characters.physical_state import actor_key_matches
    for rec in _extract_scene_npc_records(sess):
        if actor_key_matches(rec["name"], target) or actor_key_matches(target, rec["name"]):
            return True
    return False


def _location_matches_hint(curr_loc: str, hint_loc: str) -> bool:
    a = str(curr_loc or "").strip().lower()
    b = str(hint_loc or "").strip().lower()
    if not a or not b:
        return False
    return b in a or a in b or b.split("➔")[-1].strip() in a


def _has_public_witness_or_authority(
    sess: Mapping[str, Any] | None,
    q: Mapping[str, Any] | None,
    dossier: Mapping[str, Any] | None,
    suspect_name: str,
) -> bool:
    """Return True strictly when human witnesses, the client, or staffed authorities are physically present."""
    if not isinstance(sess, Mapping):
        return False
    from mechanics.characters.physical_state import actor_key_matches
    human_scene_npcs = [rec for rec in _extract_scene_npc_records(sess) if _is_human_witness_record(rec)]
    if not human_scene_npcs:
        return False
    suspect_clean = str(suspect_name or "").strip()
    suspect_here = bool(
        suspect_clean
        and any(
            actor_key_matches(rec["name"], suspect_clean) or actor_key_matches(suspect_clean, rec["name"])
            for rec in human_scene_npcs
        )
    )
    other_witnesses = [
        rec for rec in human_scene_npcs
        if not (suspect_clean and (actor_key_matches(rec["name"], suspect_clean) or actor_key_matches(suspect_clean, rec["name"])))
    ]
    if suspect_here and len(other_witnesses) >= 1:
        return True
    client_npc = str(
        (q or {}).get("client_npc")
        or ((dossier or {}).get("cast_bindings") or {}).get("client", {}).get("name")
        or ""
    ).strip()
    if client_npc and any(
        actor_key_matches(rec["name"], client_npc) or actor_key_matches(client_npc, rec["name"])
        for rec in human_scene_npcs
    ):
        return True
    curr_loc = str(sess.get("current_location") or "").strip()
    curr_nid = str(sess.get("current_node_id") or "").strip().lower()
    probe = f"{curr_loc} {curr_nid}".lower()
    return bool(len(other_witnesses) >= 1 and any(kw in probe for kw in _AUTHORITY_VENUE_KEYWORDS))


def _is_at_fence_or_merchant(sess: Mapping[str, Any] | None, session_id: int = 0) -> bool:
    """Return True if a merchant/fence NPC is present or the player is at a merchant/shady venue."""
    if not isinstance(sess, Mapping):
        return False
    if isinstance(sess.get("merchant"), Mapping) and sess["merchant"].get("is_active"):
        return True
    for rec in _extract_scene_npc_records(sess):
        role_low = rec["role"].lower()
        if any(kw in role_low for kw in _MERCHANT_NPC_KEYWORDS):
            return True
    curr_loc = str(sess.get("current_location") or "").strip()
    curr_nid = str(sess.get("current_node_id") or "").strip().lower()
    probe = f"{curr_loc} {curr_nid}".lower()
    if any(kw in probe for kw in _FENCE_SHADY_KEYWORDS):
        return True
    try:
        from mechanics.world.locations import location_has_merchant_shop
        if curr_loc and location_has_merchant_shop(curr_loc, scen_key=str(sess.get("scenario") or "")):
            return True
    except Exception:
        pass
    if session_id and curr_nid:
        try:
            node = db.get_world_node(session_id, curr_nid)
            if isinstance(node, Mapping) and str(node.get("category") or "").strip().lower() == "commercial":
                return True
        except Exception:
            pass
    return False


def resolve_suspect_accusation(
    session_id: int,
    quest_id: str,
    suspect_name: str,
    mode: str = "private",
    user_id: Optional[int] = None,
    turn_number: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Private Confrontation vs. Formal Public Accusation (Decision 16):
    - Enforces scene presence: private requires suspect in scene; formal requires witnesses, authority hub, or client.
    - Correct culprit -> unlocks Climax confrontation + reveals twist if client/accomplice.
    - Wrong suspect (`mode == 'private'`) -> `-5` rapport with suspect + `+1` `alert_level` (quest stays Active unless Alert maxes).
    - Wrong suspect (`mode == 'formal'`) -> Quest `Failed` immediately + persistent `WorldScar`!
    """
    from game_engine.quests.quest_engine import apply_quest_failure_consequences

    q = db.get_quest_by_id(session_id, quest_id)
    dossier = db.get_quest_dossier(session_id, quest_id)
    if not q or not dossier:
        return {"success": False, "status_code": 404, "reason": "Quest dossier not found."}
    if not quest_supports_suspect_accusation(q, dossier):
        return {
            "success": False,
            "status_code": 400,
            "reason": "This contract does not involve suspect accusations.",
        }

    sess = db.get_session(session_id) or {}
    eff_turn = int(turn_number if turn_number is not None else db.infer_session_turn(sess))
    climax = dict(dossier.get("climax_spec") or {})
    twist = dict(dossier.get("twist_spec") or {})
    true_culprit = str(climax.get("true_culprit") or "").strip()
    accused_clean = str(suspect_name or "").strip()
    cb_chk = dossier.get("cast_bindings") or {}
    for cb_entry in (cb_chk.values() if isinstance(cb_chk, Mapping) else ()):
        if isinstance(cb_entry, Mapping):
            cb_nm = str(cb_entry.get("name") or "").strip()
            if cb_nm and accused_clean and cb_nm.lower() == accused_clean.lower() and _is_anomalous_or_nonperson_actor(cb_entry, cb_nm, q):
                return {
                    "success": False,
                    "status_code": 400,
                    "reason": "Anomalous entities cannot be formally accused as suspects.",
                }
    if accused_clean and _is_anomalous_or_nonperson_actor(None, accused_clean, q):
        return {
            "success": False,
            "status_code": 400,
            "reason": "Anomalous entities cannot be formally accused as suspects.",
        }
    mode_norm = str(mode or "private").strip().lower()

    if mode_norm == "private":
        if not _is_npc_in_session_scene(sess, accused_clean):
            return {
                "success": False,
                "status_code": 400,
                "requires_presence": True,
                "reason": f"{accused_clean or 'The suspect'} is not present here to confront privately.",
            }
    elif not _has_public_witness_or_authority(sess, q, dossier, accused_clean):
        return {
            "success": False,
            "status_code": 400,
            "requires_presence": True,
            "reason": "You must be with witnesses, authorities, or the contract client to make a formal public accusation.",
        }

    if true_culprit and accused_clean.lower() == true_culprit.lower():
        climax["is_unlocked"] = True
        db.unlock_climax_waypoint(session_id, quest_id, str(climax.get("location") or ""), true_culprit)
        if twist.get("has_twist"):
            twist["is_discovered"] = True
        if _is_v2_dossier(dossier):
            sg_ok = copy.deepcopy(dict(climax.get("situation_graph") or {}))
            climax["gate_type"] = "open"
            climax["gate_mode"] = "open"
            all_unk_ids = {
                str(u.get("unknown_id") or "").strip()
                for u in (sg_ok.get("unknowns") or ())
                if isinstance(u, Mapping) and str(u.get("unknown_id") or "").strip()
            }
            _recompute_unknowns_and_climax(
                sg_ok, climax, resolved_unknown_ids=all_unk_ids, resolved_by="accusation"
            )
            if twist.get("is_discovered"):
                world_nodes = db.get_session_world_nodes(session_id) or []
                nodes_by_id = {
                    str(n.get("node_id") or "").strip(): n
                    for n in world_nodes
                    if isinstance(n, Mapping) and n.get("node_id")
                }
                dos_with_twist = dict(dossier)
                dos_with_twist["twist_spec"] = twist
                _sync_twist_turn_in_or_climax_alternates(
                    quest_id=quest_id,
                    quest_row=q,
                    dossier=dos_with_twist,
                    sg=sg_ok,
                    nodes_by_id=nodes_by_id,
                )
            climax["situation_graph"] = sg_ok
        db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, climax_spec=climax, twist_spec=twist, sync_projection=_is_v2_dossier(dossier))
        return {
            "success": True,
            "correct": True,
            "suspect": true_culprit,
            "mode": mode,
            "climax_unlocked": True,
            "twist_discovered": bool(twist.get("is_discovered")),
            "message": f"Confirmed! {true_culprit} is the true culprit—final confrontation unlocked.",
        }

    if _is_v2_dossier(dossier):
        is_story = bool(q.get("is_story_quest") or str(dossier.get("family_tier") or "").strip().lower() in ("story", "main_story"))
        if mode_norm == "private":
            with db.UnitOfWork() as uow_conn:
                if accused_clean:
                    try:
                        db.update_relationship_score(session_id, accused_clean, delta_score=-5)
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception as exc:
                        log.debug("Private accusation affinity penalty failed for %s: %s", accused_clean, exc)
                heat_res = adjust_quest_heat(
                    session_id,
                    quest_id,
                    1,
                    reason="wrong_private_accusation",
                    turn_number=eff_turn,
                    conn=uow_conn,
                )
                new_heat = int(heat_res.get("filled") or 0)
                max_heat = int(heat_res.get("max_segments") or 6)
                failed_priv = bool(heat_res.get("failed"))
                if failed_priv:
                    db.fail_quest_and_waypoints(
                        session_id,
                        quest_id,
                        resolution_approach="wrong_private_accusation",
                        progress_note="Failed (Heat Maxed)",
                    )
                    db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", "Active", "Failed")
                    db.append_dossier_state_event(
                        session_id, quest_id, eff_turn, "outcome_tier", str(dossier.get("outcome_tier") or ""), "failure"
                    )
                    db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, outcome_tier="failure")
            return {
                "success": True,
                "correct": False,
                "mode": "private",
                "quest_status": "Failed" if failed_priv else "Active",
                "outcome_tier": "failure" if failed_priv else str(dossier.get("outcome_tier") or ""),
                "alert_level": new_heat,
                "max_alert": max_heat,
                "heat_filled": new_heat,
                "heat_delta": int(heat_res.get("delta") or 0),
                "rapport_delta": -5,
                "world_scar": heat_res.get("world_scar"),
                "message": (
                    f"{accused_clean} angrily denies the private accusation (-5 Affinity, +1 Heat). "
                    f"Heat reached {new_heat}/{max_heat}!"
                ),
            }

        scar_ev = None
        warrant_blown = False
        bounty_failed = False
        rep_delta = 0
        with db.UnitOfWork() as uow_conn:
            heat_res = adjust_quest_heat(
                session_id,
                quest_id,
                3,
                reason="wrong_formal_accusation",
                turn_number=eff_turn,
                conn=uow_conn,
            )
            new_heat = int(heat_res.get("filled") or 0)
            max_heat = int(heat_res.get("max_segments") or 6)
            if accused_clean:
                try:
                    db.update_relationship_score(session_id, accused_clean, delta_score=-15)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as exc:
                    log.debug("Formal accusation affinity penalty failed for %s: %s", accused_clean, exc)
            rep_delta = _apply_accusation_faction_rep_penalty(session_id, q, dossier, delta=-15)
            sg_v2 = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
            warrant_flagged = bool(
                sg_v2.get("requires_warrant")
                or climax.get("requires_warrant")
                or sg_v2.get("warrant_blown")
                or climax.get("warrant_blown")
            )
            bounty_failed = (not is_story) and (bool(heat_res.get("failed")) or warrant_flagged)
            if bounty_failed:
                latest_dos = db.get_quest_dossier(session_id, quest_id, conn=uow_conn) or dossier
                upd_climax = copy.deepcopy(dict(latest_dos.get("climax_spec") or climax))
                upd_sg = dict(upd_climax.get("situation_graph") or {})
                warrant_blown = bool(warrant_flagged and not is_story)
                if warrant_blown:
                    upd_sg["warrant_blown"] = True
                    upd_climax["warrant_blown"] = True
                upd_sg["status"] = "failed"
                upd_climax["failed"] = True
                upd_climax["situation_graph"] = upd_sg
                db.fail_quest_and_waypoints(
                    session_id,
                    quest_id,
                    resolution_approach="false_public_accusation",
                    progress_note="Failed (False Public Accusation)",
                )
                scar_ev = heat_res.get("world_scar")
                if scar_ev is None:
                    venue = str(upd_climax.get("location") or sess.get("current_location") or "Tribunal")
                    scar_node_id = str((upd_sg.get("climax") or {}).get("node_id") or upd_climax.get("node_id") or "")
                    scar_faction = str(upd_sg.get("faction_id") or upd_climax.get("faction_id") or dossier.get("faction_id") or "")
                    scar_ev = spawn_quest_world_scar(
                        session_id=session_id,
                        source_quest_id=quest_id,
                        scar_spec=render_world_scar_spec(engine="SOCIAL_BROKERAGE", venue_name=venue),
                        location_name=venue,
                        location_node_id=scar_node_id,
                        faction_id=scar_faction,
                        turn_number=eff_turn,
                        spawn_remediation_bounty=False,
                        scar_tier="bounty",
                    )
                db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", "Active", "Failed")
                db.append_dossier_state_event(
                    session_id, quest_id, eff_turn, "outcome_tier", str(dossier.get("outcome_tier") or ""), "failure"
                )
                db.upsert_quest_dossier(
                    session_id, quest_id, engaged_flag=1, outcome_tier="failure", climax_spec=upd_climax, sync_projection=True, conn=uow_conn
                )
            elif is_story and new_heat >= max_heat and str(dossier.get("outcome_tier") or "") != "pyrrhic":
                db.append_dossier_state_event(
                    session_id, quest_id, eff_turn, "outcome_tier", str(dossier.get("outcome_tier") or ""), "pyrrhic"
                )
                db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, outcome_tier="pyrrhic", conn=uow_conn)

        if bounty_failed:
            return {
                "success": True,
                "correct": False,
                "mode": "formal",
                "quest_status": "Failed",
                "outcome_tier": "failure",
                "warrant_blown": warrant_blown,
                "alert_level": new_heat,
                "max_alert": max_heat,
                "heat_filled": new_heat,
                "heat_delta": int(heat_res.get("delta") or 0),
                "rapport_delta": -15,
                "faction_rep_delta": rep_delta,
                "world_scar": scar_ev,
                "message": f"False formal accusation against {accused_clean} blew the contract (+3 Heat, -15 Affinity/Reputation)!",
            }

        out_tier = "pyrrhic" if (is_story and new_heat >= max_heat) else str(dossier.get("outcome_tier") or "")
        return {
            "success": True,
            "correct": False,
            "mode": "formal",
            "quest_status": "Active",
            "outcome_tier": out_tier,
            "warrant_blown": False,
            "alert_level": new_heat,
            "max_alert": max_heat,
            "heat_filled": new_heat,
            "heat_delta": int(heat_res.get("delta") or 0),
            "rapport_delta": -15,
            "faction_rep_delta": rep_delta,
            "world_scar_pending": bool(heat_res.get("world_scar_pending")),
            "message": (
                f"False formal accusation against {accused_clean} sparks public backlash (+3 Heat, -15 Affinity/Reputation). "
                "The investigation remains recoverable under heightened scrutiny."
            ),
        }

    if str(mode or "private").strip().lower() == "private":
        if accused_clean:
            try:
                db.update_relationship_score(session_id, accused_clean, delta_score=-5)
            except Exception:
                pass
        prev_alert = int(dossier.get("alert_level") or 0)
        max_alert = int(dossier.get("max_alert") or 4)
        new_alert = min(max_alert, prev_alert + 1)
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "alert_level", prev_alert, new_alert)
        db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, alert_level=new_alert)

        if new_alert >= max_alert:
            is_story = bool(q.get("is_story_quest"))
            _acc_owner = db.get_session_owner_id(session_id)
            uids = [int(user_id)] if user_id else ([_acc_owner] if _acc_owner else [])
            if not is_story:
                fail_res = apply_quest_failure_consequences(
                    session_id, q, uids, reason="alert_peaked_wrong_accusations", session=sess
                )
                venue = str(climax.get("location") or sess.get("current_location") or "Underground Den")
                scar_ev = spawn_quest_world_scar(
                    session_id=session_id,
                    source_quest_id=quest_id,
                    scar_spec=render_world_scar_spec(
                        engine=str(dossier.get("engine") or "SOCIAL_BROKERAGE"), venue_name=venue
                    ),
                    location_name=venue,
                    turn_number=eff_turn,
                )
                db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", "Active", "Failed")
                db.append_dossier_state_event(
                    session_id, quest_id, eff_turn, "outcome_tier", str(dossier.get("outcome_tier") or ""), "failure"
                )
                db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, outcome_tier="failure")
                return {
                    "success": True,
                    "correct": False,
                    "mode": "private",
                    "quest_status": "Failed",
                    "outcome_tier": "failure",
                    "alert_level": new_alert,
                    "max_alert": max_alert,
                    "rapport_delta": -5,
                    "world_scar": scar_ev,
                    "failure_details": fail_res,
                    "message": (
                        f"{accused_clean} angrily denies the private accusation (-5 Rapport). Alert has peaked "
                        f"({new_alert}/{max_alert})! The true culprit was tipped off and fled the district—investigation collapsed!"
                    ),
                }
            else:
                db.append_dossier_state_event(
                    session_id, quest_id, eff_turn, "outcome_tier", str(dossier.get("outcome_tier") or ""), "pyrrhic"
                )
                db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, outcome_tier="pyrrhic")
                return {
                    "success": True,
                    "correct": False,
                    "mode": "private",
                    "quest_status": "Active",
                    "outcome_tier": "pyrrhic",
                    "alert_level": new_alert,
                    "max_alert": max_alert,
                    "rapport_delta": -5,
                    "message": (
                        f"{accused_clean} denies the accusation (-5 Rapport). Alert has peaked ({new_alert}/{max_alert})! "
                        f"The culprit has heavily fortified their position—the confrontation will be perilous!"
                    ),
                }

        return {
            "success": True,
            "correct": False,
            "mode": "private",
            "quest_status": "Active",
            "alert_level": new_alert,
            "max_alert": max_alert,
            "rapport_delta": -5,
            "message": f"{accused_clean} angrily denies the private accusation (-5 Rapport, +1 Alert).",
        }

    _acc_owner2 = db.get_session_owner_id(session_id)
    uids = [int(user_id)] if user_id else ([_acc_owner2] if _acc_owner2 else [])
    fail_res = apply_quest_failure_consequences(session_id, q, uids, reason="false_public_accusation", session=sess)
    venue = str(climax.get("location") or sess.get("current_location") or "Tribunal")
    scar_ev = spawn_quest_world_scar(
        session_id=session_id,
        source_quest_id=quest_id,
        scar_spec=render_world_scar_spec(engine="SOCIAL_BROKERAGE", venue_name=venue),
        location_name=venue,
        turn_number=eff_turn,
    )
    db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", "Active", "Failed")
    db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", dossier.get("outcome_tier", ""), "failure")
    db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, outcome_tier="failure")
    return {
        "success": True,
        "correct": False,
        "mode": "formal",
        "quest_status": "Failed",
        "outcome_tier": "failure",
        "world_scar": scar_ev,
        "failure_details": fail_res,
        "message": f"False formal accusation against {accused_clean} collapsed the case in public scandal!",
    }


def acquire_quest_macguffin(
    session_id: int,
    quest_id: str,
    user_id: int,
) -> Optional[Dict[str, Any]]:
    """Spawns the quest's tangible `[ITEM_JSON]`/`[GEAR_JSON]` MacGuffin into player inventory with `is_quest_locked=1`."""
    dossier = db.get_quest_dossier(session_id, quest_id)
    if not dossier:
        return None
    t_item = dict(dossier.get("tangible_item") or {})
    if not t_item.get("has_item") or t_item.get("disposition") not in ("unclaimed", None, ""):
        return t_item

    item_id = db.add_item(
        int(user_id),
        str(t_item["name"]),
        str(t_item.get("item_type") or "Quest Item"),
        str(t_item.get("effect_payload") or "[ITEM_JSON]{\"category\":\"artifact\"}"),
        force=True,
        is_quest_locked=1,
        linked_quest_id=quest_id,
    )
    t_item["disposition"] = "acquired"
    t_item["inventory_id"] = item_id
    db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, tangible_item=t_item)
    return t_item


def _try_record_apex_completion(
    session_id: int,
    quest: Mapping[str, Any],
    party_user_ids: List[int],
) -> Optional[Dict[str, Any]]:
    try:
        from mechanics.narrative.quests.bounty import record_seasonal_apex_completion_and_grant_trophy

        return record_seasonal_apex_completion_and_grant_trophy(session_id, quest, party_user_ids)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None


def _sync_twist_turn_in_or_climax_alternates(
    *,
    quest_id: str,
    quest_row: Mapping[str, Any],
    dossier: Mapping[str, Any],
    sg: dict[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[bool, list[dict[str, Any]]]:
    """Attach twist alternates to Turn-In only when ready; otherwise attach to the active climax objective."""
    t_rules = dossier.get("turn_in_rules") if isinstance(dossier.get("turn_in_rules"), Mapping) else {}
    turn_in_mode = str(t_rules.get("mode") or sg.get("turn_in_mode") or "in_field").strip().lower()
    objs = [o for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
    has_ti_obj = any(str(o.get("kind") or "").lower() == "turn_in" for o in objs)
    non_ti_objs = [o for o in objs if str(o.get("kind") or "").lower() != "turn_in"]
    finished_stats = ("completed", "done", "bypassed", "superseded")
    all_non_ti_done = bool(non_ti_objs) and all(
        str(o.get("status") or "active").strip().lower() in finished_stats
        for o in non_ti_objs
    )
    if (turn_in_mode == "direct_client" and all_non_ti_done) or has_ti_obj:
        return _ensure_direct_client_turn_in(
            quest_id=quest_id,
            quest_row=quest_row,
            dossier=dossier,
            sg=sg,
            nodes_by_id=nodes_by_id,
        )

    twist = dossier.get("twist_spec") if isinstance(dossier.get("twist_spec"), Mapping) else {}
    if not (twist.get("has_twist") and twist.get("is_discovered")):
        return False, []

    objectives = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
    climax_obj_id = str((sg.get("climax") or {}).get("objective_id") or "").strip()
    target_idx = next(
        (
            i
            for i, o in enumerate(objectives)
            if climax_obj_id
            and str(o.get("obj_id") or o.get("objective_id") or "").strip() == climax_obj_id
            and str(o.get("kind") or "").lower() != "turn_in"
        ),
        None,
    )
    if target_idx is None:
        target_idx = next(
            (
                i
                for i, o in enumerate(objectives)
                if str(o.get("kind") or "").lower() != "turn_in"
                and str(o.get("status") or "active").strip().lower() not in finished_stats
            ),
            None,
        )
    if target_idx is None:
        return False, []

    target_obj = dict(objectives[target_idx])
    target_oid = str(target_obj.get("obj_id") or target_obj.get("objective_id") or "").strip()
    cb = dossier.get("cast_bindings") if isinstance(dossier.get("cast_bindings"), Mapping) else {}
    cb_client = cb.get("client") if isinstance(cb.get("client"), Mapping) else {}
    client_name = str(
        quest_row.get("client_npc") or cb_client.get("name") or sg.get("client_name") or "the client"
    ).strip()
    client_node_id = str(cb_client.get("node_id") or sg.get("client_node_id") or "").strip()
    alternates = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
    existing_methods = {
        str(a.get("method") or "").strip().lower()
        for a in alternates
        if str(a.get("target_objective_id") or "").strip() == target_oid
    }
    target_alt_ids = [str(x) for x in (target_obj.get("alternate_ids") or ()) if str(x or "").strip()]
    added: list[dict[str, Any]] = []
    mutated = False

    def _attach(method: str, label: str) -> None:
        nonlocal mutated
        if method in existing_methods:
            return
        alt_id = f"{quest_id}-ALT-TW-{method.upper()}"
        alt_obj = {
            "alt_id": alt_id,
            "tier": "strategic",
            "target_objective_id": target_oid,
            "method": method,
            "label": label,
            "is_discovered": True,
            "discovered_via": "twist_discovery",
            "status": "active",
            "touched": True,
            "bypasses_objective_ids": [],
            "target_node_id": client_node_id,
            "target_npc_id": str(cb_client.get("npc_id") or ""),
            "cost_currency": 0,
            "required_item_tag": "",
            "required_faction_id": "",
            "min_affinity": None,
            "heat_delta": 0,
        }
        alternates.append(alt_obj)
        existing_methods.add(method)
        if alt_id not in target_alt_ids:
            target_alt_ids.append(alt_id)
        added.append(dict(alt_obj))
        mutated = True

    ally_name = str(twist.get("ally_npc") or "the other side").strip()
    if twist.get("side_switch_available", True):
        _attach("side_switch", f"Side with {ally_name} instead")
    if twist.get("blackmail_available", True):
        _attach("blackmail_client", f"Blackmail {client_name} with the uncovered truth")

    if mutated:
        target_obj["alternate_ids"] = target_alt_ids
        objectives[target_idx] = target_obj
        sg["objectives"] = objectives
        sg["alternates"] = alternates
    return mutated, added


def _complete_v2_turn_in_climax(climax: dict[str, Any]) -> None:
    """Mark a v2 dossier's `situation_graph`, climax flags, and `turn_in` objectives completed."""
    sg_cur = climax.get("situation_graph")
    if not isinstance(sg_cur, Mapping):
        return
    try:
        schema_ver = int(climax.get("schema_version") or 1)
    except (TypeError, ValueError):
        schema_ver = 1
    if schema_ver < 2:
        return
    sg_next = copy.deepcopy(dict(sg_cur))
    sg_next["status"] = "completed"
    clx_sg = dict(sg_next.get("climax") or {})
    clx_sg["completed"] = True
    sg_next["climax"] = clx_sg
    objs_next = [dict(o) for o in (sg_next.get("objectives") or []) if isinstance(o, Mapping)]
    for obj_item in objs_next:
        if (
            str(obj_item.get("kind") or "").lower() == "turn_in"
            and str(obj_item.get("status") or "").strip().lower()
            not in ("completed", "done", "bypassed", "superseded")
        ):
            obj_item["status"] = "completed"
            obj_item["touched"] = True
    sg_next["objectives"] = objs_next
    climax["situation_graph"] = sg_next
    climax["completed"] = True


def resolve_quest_turn_in_or_betrayal(
    session_id: int,
    quest_id: str,
    user_id: int,
    disposition: str = "deliver",
    party_user_ids: Optional[List[int]] = None,
    current_location: str = "",
    turn_number: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Context-Smart Turn-In, `2x` Twist Blackmail, Side-Switching & Tangible MacGuffin Agency (Decisions 12 & 17):
    Supported `disposition`:
    - `'deliver'`: Standard completion (`in_field` vs `direct_client` check).
    - `'side_switch'`: Side with uncovered twist target (`twist_resolution`, `1.25x` gold).
    - `'blackmail_client'`: Leverage uncovered client twist for `2x` hush-money gold.
    - `'keep'`: Unlock & keep/equip/consume tangible MacGuffin (`is_quest_locked=0` + client betrayal fallout).
    - `'destroy'`: Destroy dangerous MacGuffin.
    - `'fence'`: Sell MacGuffin to black market (`fencing_gold` + `pending_retaliation` + `WorldScar`).
    """
    from game_engine.quests.quest_engine import apply_quest_failure_consequences

    q = db.get_quest_by_id(session_id, quest_id)
    dossier = db.get_quest_dossier(session_id, quest_id)
    if not q or not dossier:
        return {"success": False, "status_code": 404, "reason": "Quest or dossier not found."}

    sess = db.get_session(session_id) or {}
    eff_turn = int(turn_number if turn_number is not None else db.infer_session_turn(sess))
    _ti_owner = db.get_session_owner_id(session_id)
    uids = list(party_user_ids or ([_ti_owner] if _ti_owner else []) or [int(user_id)])
    prev_item = dict(dossier.get("tangible_item") or {})
    prev_twist = dict(dossier.get("twist_spec") or {})
    prev_status = str(q.get("status") or "Active")
    prev_tier = str(dossier.get("outcome_tier") or "")
    prev_alert = int(dossier.get("alert_level") or 0)
    t_item = dict(prev_item)
    twist = dict(prev_twist)
    econ = dict(dossier.get("contract_economy") or {})
    t_rules = dict(dossier.get("turn_in_rules") or {})
    climax = dict(dossier.get("climax_spec") or {})
    is_v2_ti = _is_v2_situation_dossier(dossier)
    client_npc = str(q.get("client_npc") or (dossier.get("cast_bindings") or {}).get("client", {}).get("name") or "")
    base_gold = int(econ.get("base_gold") or q.get("reward_gold") or 50)
    adv_paid = int(econ.get("upfront_advance_gold") or 0) if econ.get("advance_taken") else 0
    base_xp = int(q.get("reward_xp") or 100)
    disp = str(disposition or "deliver").strip().lower()

    if prev_status.lower() in ("completed", "failed", "abandoned") or int(q.get("reward_claimed") or 0) == 1:
        return {"success": False, "status_code": 400, "reason": "This contract has already been completed or closed."}

    if disp == "deliver":
        if q.get("is_story_quest"):
            if is_v2_ti:
                sg_chk = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
                non_ti_chk = [
                    o
                    for o in (sg_chk.get("objectives") or [])
                    if isinstance(o, Mapping) and str(o.get("kind") or "").lower() != "turn_in"
                ]
                non_climax_pending = any(
                    str(o.get("status") or "active").strip().lower()
                    not in ("completed", "done", "bypassed", "superseded")
                    for o in non_ti_chk
                )
                if (
                    not climax.get("completed")
                    and not (sg_chk.get("climax") or {}).get("completed")
                    and non_climax_pending
                ):
                    return {
                        "success": False,
                        "status_code": 400,
                        "reason": "Main story stages must be completed before turning in this chapter objective.",
                    }
            else:
                m_stages_chk = [ms for ms in (climax.get("main_stages") or []) if isinstance(ms, dict)]
                non_climax_pending = any(
                    not ms.get("is_climax_stage") and str(ms.get("status") or "").lower() not in ("completed", "bypassed")
                    for ms in m_stages_chk
                )
                sub_objs_chk = q.get("sub_objectives") or []
                sub_pending = bool(sub_objs_chk) and not db.is_quest_main_objectives_complete(sub_objs_chk)
                if not climax.get("completed") and (non_climax_pending or sub_pending):
                    return {
                        "success": False,
                        "status_code": 400,
                        "reason": "Main story stages must be completed before turning in this chapter objective.",
                    }
        eff_loc = (current_location or str(sess.get("current_location") or "")).strip()
        if t_rules.get("mode") == "direct_client" and eff_loc:
            req_loc = str(q.get("client_location") or "").strip()
            client_present = bool(client_npc and _is_npc_in_session_scene(sess, client_npc))
            if not client_present and req_loc and not _location_matches_hint(eff_loc, req_loc):
                return {
                    "success": False,
                    "status_code": 400,
                    "requires_client_return": True,
                    "client_location": req_loc,
                    "reason": f"Direct handoff required: return to {client_npc or 'the client'} at {req_loc}.",
                }
        if (
            str(q.get("required_item") or "").strip()
            and t_item.get("has_item")
            and str(t_item.get("disposition") or "unclaimed").strip().lower() not in ("acquired", "delivered")
        ):
            return {
                "success": False,
                "status_code": 400,
                "reason": "You must recover the quest item before delivering this contract.",
            }
        if t_item.get("has_item") and t_item.get("name"):
            db.set_item_quest_lock(int(user_id), quest_id, locked=0, session_id=session_id)
            db.remove_item_by_name(int(user_id), str(t_item["name"]), session_id=session_id)
            t_item["disposition"] = "delivered"

        net_gold = max(0, base_gold - adv_paid)
        try:
            from content.scenario_data import is_anomalous_incursions_scenario
            from services.anomalous_containment_service import persist_anomalous_quest_containment
            if is_anomalous_incursions_scenario(str(sess.get("scenario") or "")):
                res_tax = persist_anomalous_quest_containment(session_id, q, int(user_id), party_user_ids=uids)
                if res_tax.get("confiscate_gold"):
                    net_gold = 0
        except Exception:
            pass
        prev_climax = dict(climax)
        if climax.get("main_stages"):
            m_stages = [dict(ms) for ms in (climax.get("main_stages") or [])]
            for ms in m_stages:
                ms["status"] = "completed"
                ms["completed"] = True
            climax["main_stages"] = m_stages
            climax["completed"] = True
        if is_v2_ti:
            _complete_v2_turn_in_climax(climax)
        with db.get_conn() as conn:
            conn.execute("UPDATE quests SET status='Completed', reward_claimed=1, updated_at=? WHERE session_id=? AND quest_id=?", (time.time(), session_id, quest_id))
        for uid in uids:
            db.apply_hp_mp_delta(int(uid), gold_delta=net_gold, session_id=session_id)
            db.add_xp(int(uid), base_xp, session_id=session_id)
        if t_item != prev_item:
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "tangible_item", prev_item, t_item)
        if climax != prev_climax:
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "climax_spec", prev_climax, climax)
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Completed")
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", prev_tier, "clean_success")
        saved_del = db.upsert_quest_dossier(session_id, quest_id, climax_spec=climax, tangible_item=t_item, outcome_tier="clean_success")
        if is_v2_ti or climax.get("main_stages") or any(l.get("is_optional") for l in (dossier.get("leads_graph") or [])):
            db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved_del)
        lifted_scars = complete_remediation_bounty_if_linked(session_id, quest_id, turn_number=eff_turn)
        if not q.get("is_story_quest"):
            evaluate_skipped_threatened_optionals(session_id, quest_id, dossier=saved_del, turn_number=eff_turn)
        ch_res = resolve_chapter_transition(session_id, q, status="Completed", party_user_ids=uids) if q.get("is_story_quest") else None
        apex_res = _try_record_apex_completion(session_id, q, uids)
        deliver_out: dict[str, Any] = {
            "success": True,
            "disposition": "deliver",
            "quest_status": "Completed",
            "outcome_tier": "clean_success",
            "gold_awarded": net_gold,
            "xp_awarded": base_xp,
            "lifted_world_scars": lifted_scars,
            "chapter_transition": ch_res,
        }
        if isinstance(apex_res, dict) and apex_res.get("trophy_item"):
            deliver_out["trophy_item"] = apex_res["trophy_item"]
        return deliver_out

    if disp == "side_switch":
        if not (twist.get("has_twist") and twist.get("is_discovered") and twist.get("side_switch_available")):
            return {"success": False, "status_code": 400, "reason": "No uncovered side-switch twist is available on this contract."}
        twist_target = str(
            twist.get("ally_npc")
            or (dossier.get("cast_bindings") or {}).get("target", {}).get("name")
            or dossier.get("target_npc")
            or ""
        ).strip()
        eff_loc_sw = (current_location or str(sess.get("current_location") or "")).strip()
        target_loc_sw = str(twist.get("target_location") or climax.get("location") or "").strip()
        if twist_target and not _is_npc_in_session_scene(sess, twist_target) and not (target_loc_sw and _location_matches_hint(eff_loc_sw, target_loc_sw)):
            return {
                "success": False,
                "status_code": 400,
                "requires_presence": True,
                "reason": f"You must meet {twist_target} in person to side-switch on this contract.",
            }
        if t_item.get("has_item") and t_item.get("name"):
            db.set_item_quest_lock(int(user_id), quest_id, locked=0, session_id=session_id)
            db.remove_item_by_name(int(user_id), str(t_item["name"]), session_id=session_id)
            t_item["disposition"] = "delivered_to_twist_ally"
        twist["sided_with_twist"] = True
        payout = max(0, int(round(base_gold * 1.25)) - adv_paid)
        try:
            from content.scenario_data import is_anomalous_incursions_scenario
            from services.anomalous_containment_service import persist_anomalous_quest_containment
            if is_anomalous_incursions_scenario(str(sess.get("scenario") or "")):
                res_tax = persist_anomalous_quest_containment(session_id, q, int(user_id), party_user_ids=uids)
                if res_tax.get("confiscate_gold"):
                    payout = 0
        except Exception:
            pass
        xp_out = int(round(base_xp * 1.15))
        with db.get_conn() as conn:
            conn.execute("UPDATE quests SET status='Completed', reward_claimed=1, updated_at=? WHERE session_id=? AND quest_id=?", (time.time(), session_id, quest_id))
        for uid in uids:
            db.apply_hp_mp_delta(int(uid), gold_delta=payout, session_id=session_id)
            db.add_xp(int(uid), xp_out, session_id=session_id)
        if client_npc:
            try:
                db.update_relationship_score(session_id, client_npc, delta_score=-15)
            except Exception:
                pass
        prev_climax_sw = dict(climax)
        if climax.get("main_stages"):
            m_stages_sw = [dict(ms) for ms in (climax.get("main_stages") or [])]
            for ms in m_stages_sw:
                ms["status"] = "completed"
                ms["completed"] = True
            climax["main_stages"] = m_stages_sw
            climax["completed"] = True
        if is_v2_ti:
            _complete_v2_turn_in_climax(climax)
        if t_item != prev_item:
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "tangible_item", prev_item, t_item)
        if climax != prev_climax_sw:
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "climax_spec", prev_climax_sw, climax)
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "twist_spec", prev_twist, twist)
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Completed")
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", prev_tier, "twist_resolution")
        saved_sw = db.upsert_quest_dossier(session_id, quest_id, climax_spec=climax, twist_spec=twist, tangible_item=t_item, outcome_tier="twist_resolution")
        if is_v2_ti or climax.get("main_stages") or any(l.get("is_optional") for l in (dossier.get("leads_graph") or [])):
            db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved_sw)
        ch_res_sw = None
        if not q.get("is_story_quest"):
            evaluate_skipped_threatened_optionals(session_id, quest_id, dossier=saved_sw, turn_number=eff_turn)
        else:
            update_campaign_ending_axes(session_id, turn_number=eff_turn, faction_pillar="reform", truth_stance="exposed")
            ch_res_sw = resolve_chapter_transition(session_id, q, status="Completed", party_user_ids=uids)
        apex_res_sw = _try_record_apex_completion(session_id, q, uids)
        sw_out: dict[str, Any] = {
            "success": True,
            "disposition": "side_switch",
            "quest_status": "Completed",
            "outcome_tier": "twist_resolution",
            "gold_awarded": payout,
            "xp_awarded": xp_out,
            "chapter_transition": ch_res_sw,
        }
        if isinstance(apex_res_sw, dict) and apex_res_sw.get("trophy_item"):
            sw_out["trophy_item"] = apex_res_sw["trophy_item"]
        return sw_out

    if disp == "blackmail_client":
        if not (twist.get("has_twist") and twist.get("is_discovered") and twist.get("blackmail_available")):
            return {"success": False, "status_code": 400, "reason": "Uncover incriminating client twist evidence before attempting blackmail."}
        eff_loc_bm = (current_location or str(sess.get("current_location") or "")).strip()
        req_loc_bm = str(q.get("client_location") or "").strip()
        if client_npc and not _is_npc_in_session_scene(sess, client_npc) and not (req_loc_bm and _location_matches_hint(eff_loc_bm, req_loc_bm)):
            return {
                "success": False,
                "status_code": 400,
                "requires_presence": True,
                "reason": f"You must confront {client_npc} in person to attempt blackmail.",
            }
        char = db.get_character(int(user_id), session_id=session_id) or {}
        cha_val = int(char.get("cha", 5) or 5)
        chk = skill_check.resolve_check(stat_name="CHA", stat_value=cha_val, requirement=4)
        if chk.succeeded:
            hush_gold = max(0, int(round(base_gold * float(twist.get("blackmail_multiplier") or 2.0))) - adv_paid)
            twist["hush_money_claimed"] = True
            prev_climax_bm = dict(climax)
            if climax.get("main_stages"):
                m_stages_bm = [dict(ms) for ms in (climax.get("main_stages") or [])]
                for ms in m_stages_bm:
                    ms["status"] = "completed"
                    ms["completed"] = True
                climax["main_stages"] = m_stages_bm
                climax["completed"] = True
            if is_v2_ti:
                _complete_v2_turn_in_climax(climax)
            with db.get_conn() as conn:
                conn.execute("UPDATE quests SET status='Completed', reward_claimed=1, updated_at=? WHERE session_id=? AND quest_id=?", (time.time(), session_id, quest_id))
            db.apply_hp_mp_delta(int(user_id), gold_delta=hush_gold, session_id=session_id)
            db.add_xp(int(user_id), base_xp, session_id=session_id)
            if climax != prev_climax_bm:
                db.append_dossier_state_event(session_id, quest_id, eff_turn, "climax_spec", prev_climax_bm, climax)
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "twist_spec", prev_twist, twist)
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Completed")
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", prev_tier, "twist_resolution")
            saved_bm = db.upsert_quest_dossier(session_id, quest_id, climax_spec=climax, twist_spec=twist, outcome_tier="twist_resolution")
            if is_v2_ti or climax.get("main_stages") or any(l.get("is_optional") for l in (dossier.get("leads_graph") or [])):
                db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved_bm)
            ch_res_bm = None
            if not q.get("is_story_quest"):
                evaluate_skipped_threatened_optionals(session_id, quest_id, dossier=saved_bm, turn_number=eff_turn)
            else:
                update_campaign_ending_axes(session_id, turn_number=eff_turn, faction_pillar="shadow", truth_stance="buried", lock_golden=True)
                ch_res_bm = resolve_chapter_transition(session_id, q, status="Completed", party_user_ids=uids)
            apex_res_bm = _try_record_apex_completion(session_id, q, uids)
            bm_out: dict[str, Any] = {
                "success": True,
                "disposition": "blackmail_client",
                "blackmail_succeeded": True,
                "quest_status": "Completed",
                "outcome_tier": "twist_resolution",
                "gold_awarded": hush_gold,
                "xp_awarded": base_xp,
                "chapter_transition": ch_res_bm,
            }
            if isinstance(apex_res_bm, dict) and apex_res_bm.get("trophy_item"):
                bm_out["trophy_item"] = apex_res_bm["trophy_item"]
            return bm_out
        db.update_session(
            session_id,
            extra={
                "pending_retaliation": {
                    "quest_id": quest_id,
                    "quest_title": q.get("title", "Contract"),
                    "enemy_name": f"{client_npc or 'Client'}'s Enforcer",
                    "origin_location": str(sess.get("current_location") or ""),
                }
            },
        )
        if is_v2_ti:
            adjust_quest_heat(
                session_id,
                quest_id,
                2,
                reason="failed_blackmail",
                turn_number=eff_turn,
            )
            refreshed_bm = db.get_quest_dossier(session_id, quest_id) or {}
            if not int(refreshed_bm.get("engaged_flag") or 0):
                db.upsert_quest_dossier(session_id, quest_id, engaged_flag=1, sync_projection=True)
                refreshed_bm = db.get_quest_dossier(session_id, quest_id) or refreshed_bm
            new_alert = int(refreshed_bm.get("alert_level") or prev_alert)
        else:
            new_alert = min(int(dossier.get("max_alert") or 4), prev_alert + 2)
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "alert_level", prev_alert, new_alert)
            db.upsert_quest_dossier(session_id, quest_id, alert_level=new_alert, engaged_flag=1)
        return {
            "success": True,
            "disposition": "blackmail_client",
            "blackmail_succeeded": False,
            "quest_status": "Active",
            "alert_level": new_alert,
            "retaliation_queued": True,
        }

    if disp in ("keep", "fence", "destroy"):
        if not t_item.get("has_item"):
            return {"success": False, "status_code": 400, "reason": "This contract has no tangible MacGuffin item."}
        if str(t_item.get("disposition") or "unclaimed").strip().lower() != "acquired":
            return {"success": False, "status_code": 400, "reason": "Acquire the quest item before deciding how to dispose of it."}
        item_name = str(t_item["name"])
        db.set_item_quest_lock(int(user_id), quest_id, locked=0, session_id=session_id)

        fenced_gold = 0
        if disp == "fence":
            if not _is_at_fence_or_merchant(sess, session_id):
                return {
                    "success": False,
                    "status_code": 400,
                    "requires_presence": True,
                    "reason": "Visit a merchant, market, or shady contact to fence this item.",
                }
            db.remove_item_by_name(int(user_id), item_name, session_id=session_id)
            fenced_gold = int(t_item.get("fencing_gold") or round(base_gold * 1.5))
            db.apply_hp_mp_delta(int(user_id), gold_delta=fenced_gold, session_id=session_id)
            t_item["disposition"] = "fenced"
            t_item["pending_retaliation"] = True
        elif disp == "destroy":
            db.remove_item_by_name(int(user_id), item_name, session_id=session_id)
            t_item["disposition"] = "destroyed"
        else:
            t_item["disposition"] = "kept"
            t_item["is_quest_locked"] = 0
            t_item["pending_retaliation"] = True

        if disp == "destroy" and twist.get("twist_type") == "cursed_payload":
            with db.get_conn() as conn:
                conn.execute("UPDATE quests SET status='Completed', reward_claimed=1, updated_at=? WHERE session_id=? AND quest_id=?", (time.time(), session_id, quest_id))
            db.add_xp(int(user_id), base_xp, session_id=session_id)
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "tangible_item", prev_item, t_item)
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Completed")
            db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", prev_tier, "twist_resolution")
            db.upsert_quest_dossier(session_id, quest_id, tangible_item=t_item, outcome_tier="twist_resolution")
            apex_res_dest = _try_record_apex_completion(session_id, q, uids)
            dest_out: dict[str, Any] = {
                "success": True,
                "disposition": "destroy",
                "quest_status": "Completed",
                "outcome_tier": "twist_resolution",
                "gold_awarded": 0,
                "xp_awarded": base_xp,
            }
            if isinstance(apex_res_dest, dict) and apex_res_dest.get("trophy_item"):
                dest_out["trophy_item"] = apex_res_dest["trophy_item"]
            return dest_out

        apply_quest_failure_consequences(session_id, q, uids, reason=f"macguffin_{disp}", session=sess)
        if client_npc:
            try:
                db.update_relationship_score(session_id, client_npc, delta_score=-20)
            except Exception:
                pass
        db.update_session(
            session_id,
            extra={
                "pending_retaliation": {
                    "quest_id": quest_id,
                    "quest_title": q.get("title", "Contract"),
                    "enemy_name": f"{client_npc or 'Syndicate'}'s Bounty Hunter",
                    "origin_location": str(sess.get("current_location") or ""),
                }
            },
        )
        venue = str(climax.get("location") or sess.get("current_location") or "District")
        scar_ev = spawn_quest_world_scar(
            session_id=session_id,
            source_quest_id=quest_id,
            scar_spec=render_world_scar_spec(engine=str(dossier.get("engine") or "ACQUISITION_EXCHANGE"), venue_name=venue),
            location_name=venue,
            turn_number=eff_turn,
        )
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "tangible_item", prev_item, t_item)
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "quest_status", prev_status, "Failed")
        db.append_dossier_state_event(session_id, quest_id, eff_turn, "outcome_tier", prev_tier, "failure")
        db.upsert_quest_dossier(session_id, quest_id, tangible_item=t_item, outcome_tier="failure")
        return {
            "success": True,
            "disposition": disp,
            "quest_status": "Failed",
            "outcome_tier": "failure",
            "gold_awarded": fenced_gold,
            "retaliation_queued": True,
            "world_scar": scar_ev,
        }

    return {"success": False, "status_code": 400, "reason": f"Unsupported disposition '{disposition}'."}


def evaluate_schedule_curfew_and_coop_precedence(
    session_id: int,
    session: Optional[Dict[str, Any]],
    actions: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Live NPC Schedules, Curfew Stealth Pivot & Phone Meetup Luring:
    - Detects `curfew_active` / `is_trespassing` via `access_gate` to unlock after-hours stealth (`HEIST_BREACH`).
    - Detects active `commitments` Phone meetup luring for quest targets.
    """
    del actions
    sess = session or db.get_session(session_id) or {}
    cur_node = str(sess.get("current_node_id") or sess.get("current_location") or "")
    cur_day = int(sess.get("current_day", 1) or 1)
    cur_min = int(sess.get("current_minute", 480) or 480)
    scen = str(sess.get("scenario") or "")
    access_info = (
        get_node_effective_access_info(session_id, cur_node, current_day=cur_day, current_minute=cur_min, scen_key=scen)
        if (session_id and cur_node)
        else {}
    )
    curfew_stealth_open = bool(access_info.get("curfew_active") or access_info.get("is_trespassing"))

    lured_npcs: List[str] = []
    if session_id:
        try:
            for cm in (db.get_active_commitments(session_id) or []):
                if str(cm.get("status") or "").lower() in ("active", "accepted", "arrived") and cm.get("npc_name"):
                    lured_npcs.append(str(cm["npc_name"]))
        except Exception:
            pass

    return {
        "curfew_stealth_open": curfew_stealth_open,
        "access_info": access_info,
        "lured_meetup_npcs": lured_npcs,
    }


def _is_v2_situation_dossier(dossier: Mapping[str, Any] | None) -> bool:
    if not isinstance(dossier, Mapping):
        return False
    if str(dossier.get("status_stage") or "").strip().lower() == "pitch":
        return False
    climax = dossier.get("climax_spec")
    if not isinstance(climax, Mapping):
        return False
    try:
        schema_ver = int(climax.get("schema_version") or 1)
    except (TypeError, ValueError):
        schema_ver = 1
    return schema_ver >= 2 and isinstance(climax.get("situation_graph"), Mapping)


def _collect_v2_secret_terms(
    dossier: Mapping[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[bool, bool, str, str, list[str], list[str], list[str]]:
    """Return `(is_loc_known, is_culprit_known, secret_nid, secret_npc_id, id_tokens, loc_names, culprit_names)`."""
    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    is_loc_known = bool(climax_sg.get("is_location_known", False))
    is_culprit_known = bool(climax_sg.get("is_culprit_known", False))
    secret_nid = str(climax_sg.get("node_id") or climax.get("node_id") or "").strip()
    secret_npc_id = str(climax_sg.get("culprit_npc_id") or "").strip()

    id_tokens: list[str] = []
    loc_names: list[str] = []
    culprit_names: list[str] = []

    def _add_unique(bucket: list[str], value: str, min_len: int = 2) -> None:
        cleaned = str(value or "").strip()
        if len(cleaned) >= min_len and all(cleaned.lower() != existing.lower() for existing in bucket):
            bucket.append(cleaned)

    def _add_loc_variants(raw_loc: str) -> None:
        txt = str(raw_loc or "").strip()
        if not txt:
            return
        _add_unique(loc_names, txt, min_len=3)
        parts = [p.strip() for p in re.split(r"\s*(?:➔|->|✖)\s*", txt) if p.strip()]
        if parts:
            _add_unique(loc_names, parts[-1], min_len=3)

    if not is_loc_known:
        _add_unique(id_tokens, secret_nid, min_len=3)
        _add_loc_variants(str(climax.get("location") or ""))
        _add_loc_variants(str(climax.get("target_location") or ""))
        node_row = nodes_by_id.get(secret_nid)
        if isinstance(node_row, Mapping):
            _add_unique(loc_names, str(node_row.get("name") or ""), min_len=3)
        for unk in (sg.get("unknowns") or []):
            if isinstance(unk, Mapping) and not unk.get("resolved"):
                tv = unk.get("truth_value") if isinstance(unk.get("truth_value"), Mapping) else {}
                if str(unk.get("kind") or "") in ("unknown_location", "locked_access"):
                    _add_unique(id_tokens, str(tv.get("node_id") or ""), min_len=3)
                    _add_loc_variants(str(tv.get("location_display") or ""))

    if not is_culprit_known:
        _add_unique(id_tokens, secret_npc_id, min_len=3)
        _add_unique(culprit_names, str(climax.get("true_culprit") or ""), min_len=2)
        _add_unique(culprit_names, str(climax.get("target_npc") or ""), min_len=2)
        cb = dossier.get("cast_bindings") if isinstance(dossier.get("cast_bindings"), Mapping) else {}
        cb_target = cb.get("target") if isinstance(cb.get("target"), Mapping) else {}
        _add_unique(culprit_names, str(cb_target.get("name") or ""), min_len=2)
        for unk in (sg.get("unknowns") or []):
            if isinstance(unk, Mapping) and not unk.get("resolved"):
                tv = unk.get("truth_value") if isinstance(unk.get("truth_value"), Mapping) else {}
                if str(unk.get("kind") or "") == "unknown_identity":
                    _add_unique(id_tokens, str(tv.get("npc_id") or ""), min_len=3)
                    _add_unique(culprit_names, str(tv.get("npc_name") or ""), min_len=2)

    id_tokens.sort(key=len, reverse=True)
    loc_names.sort(key=len, reverse=True)
    culprit_names.sort(key=len, reverse=True)
    return is_loc_known, is_culprit_known, secret_nid, secret_npc_id, id_tokens, loc_names, culprit_names


def _replace_secret_term(text: str, term: str, replacement: str, *, exact_substring: bool = False) -> str:
    if not text or not term:
        return text
    if exact_substring or any("\u4e00" <= ch <= "\u9fff" for ch in term):
        pat = re.compile(re.escape(term), re.IGNORECASE)
    else:
        pat = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
    return pat.sub(replacement, text)


def _scrub_v2_prose(
    text: str,
    *,
    session_id: int,
    scen_key: str,
    reveal_all: bool,
    id_tokens: List[str],
    loc_names: List[str],
    culprit_names: List[str],
) -> str:
    if not text:
        return ""
    cleaned = resolve_session_location_tokens(session_id, str(text), scen_key)
    cleaned = clean_narrative_location_arrows(cleaned)
    cleaned = sanitize_dossier_prose(cleaned)
    if not reveal_all:
        for tok in id_tokens:
            cleaned = _replace_secret_term(cleaned, tok, "", exact_substring=True)
        for nm in loc_names:
            cleaned = _replace_secret_term(cleaned, nm, "an unknown location")
        for cnm in culprit_names:
            cleaned = _replace_secret_term(cleaned, cnm, "the suspect")
        cleaned = re.sub(r"\(\s*/\s*\)|\(\s*\)", "", cleaned)
        cleaned = sanitize_dossier_prose(cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _resolve_v2_node_location(
    nodes_by_id: Mapping[str, Mapping[str, Any]],
    node_id: str,
    fallback_loc: str,
    session_id: int,
    scen_key: str,
) -> str:
    raw = str(fallback_loc or "").strip()
    if not raw and node_id and node_id in nodes_by_id:
        segs: list[str] = []
        cur: Mapping[str, Any] | None = nodes_by_id.get(node_id)
        seen: set[str] = set()
        while isinstance(cur, Mapping) and len(segs) < 3:
            cid = str(cur.get("node_id") or "").strip()
            if cid in seen:
                break
            seen.add(cid)
            ntype = str(cur.get("node_type") or "").strip().upper()
            cname = str(cur.get("name") or "").strip()
            if cname and ntype != "REALM":
                segs.append(cname)
            if ntype == "ZONE":
                break
            pid = str(cur.get("parent_id") or "").strip()
            cur = nodes_by_id.get(pid) if pid else None
        if segs:
            raw = " ➔ ".join(reversed(segs))
    if not raw:
        return ""
    resolved = resolve_session_location_tokens(session_id, raw, scen_key)
    return dedupe_location_stutter(resolved)


def build_situation_ui_projection(
    session_id: int,
    quest: Mapping[str, Any],
    dossier: Mapping[str, Any] | None,
    *,
    reveal_all: bool = False,
    lang: str = "en",
) -> dict[str, Any] | None:
    """Build a Fog-of-War sanitized Truth Graph v2 `situation` projection for the SPA & API."""
    if not _is_v2_situation_dossier(dossier):
        return None
    assert dossier is not None
    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}

    sid = int(session_id or 0)
    sess = db.get_session_meta(sid) if sid > 0 else {}
    scen_key = str((sess or {}).get("scenario") or "fantasy").strip() or "fantasy"
    eff_lang = normalize_quest_locale(
        lang or (sess or {}).get("narration_language") or (sess or {}).get("language") or "en"
    )
    all_nodes = (db.get_session_world_nodes(sid) or []) if sid > 0 else []
    nodes_by_id: dict[str, Mapping[str, Any]] = {
        str(n.get("node_id") or "").strip(): n
        for n in all_nodes
        if isinstance(n, Mapping) and n.get("node_id")
    }

    (
        raw_loc_known,
        raw_culprit_known,
        secret_nid,
        secret_npc_id,
        id_tokens,
        loc_names,
        culprit_names,
    ) = _collect_v2_secret_terms(dossier, nodes_by_id)
    is_loc_known = bool(reveal_all or raw_loc_known)
    is_culprit_known = bool(reveal_all or raw_culprit_known)

    def _scrub(val: str) -> str:
        return _scrub_v2_prose(
            val,
            session_id=sid,
            scen_key=scen_key,
            reveal_all=reveal_all,
            id_tokens=id_tokens,
            loc_names=loc_names,
            culprit_names=culprit_names,
        )

    anchors_list = [a for a in (sg.get("anchors") or []) if isinstance(a, Mapping)]
    anchors_by_id = {str(a.get("anchor_id") or ""): a for a in anchors_list if a.get("anchor_id")}
    alts_list = [a for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
    alts_by_id = {str(a.get("alt_id") or ""): a for a in alts_list if a.get("alt_id")}

    hidden_statuses = {"hidden", "locked", "undiscovered", "superseded"}
    objectives_out: list[dict[str, Any]] = []
    for idx_obj, obj in enumerate(sg.get("objectives") or []):
        if not isinstance(obj, Mapping):
            continue
        seen_lead_keys: set[tuple[str, str]] = set()
        obj_status = str(obj.get("status") or "active").strip().lower()
        if not reveal_all and obj_status in hidden_statuses:
            continue
        oid = str(obj.get("obj_id") or obj.get("objective_id") or f"obj-{idx_obj}")

        lead_items: list[Mapping[str, Any]] = []
        seen_aids: set[str] = set()
        for aid in (obj.get("lead_ids") or []):
            anc = anchors_by_id.get(str(aid or ""))
            if anc is not None and str(anc.get("anchor_id") or "") not in seen_aids:
                seen_aids.add(str(anc.get("anchor_id") or ""))
                lead_items.append(anc)
        for anc in anchors_list:
            aid_str = str(anc.get("anchor_id") or "")
            if aid_str and aid_str not in seen_aids and str(anc.get("objective_id") or "") == oid:
                seen_aids.add(aid_str)
                lead_items.append(anc)

        visible_leads: list[dict[str, Any]] = []
        for anc in lead_items:
            anc_stat = str(anc.get("status") or "open").strip().lower()
            if not reveal_all and anc_stat in ("hidden", "locked", "undiscovered"):
                continue
            anc_nid = str(anc.get("node_id") or "").strip()
            if not is_loc_known and secret_nid and anc_nid == secret_nid:
                raw_loc, loc_disp = "", ""
            else:
                raw_loc = _resolve_v2_node_location(
                    nodes_by_id,
                    anc_nid,
                    str(anc.get("location") or ""),
                    sid,
                    scen_key,
                )
                if not is_loc_known and raw_loc:
                    if any(ln.lower() in raw_loc.lower() for ln in loc_names):
                        raw_loc = ""
                loc_disp = format_clean_location_badge(raw_loc, include_zone=True) if raw_loc else ""
            anc_npc = str(anc.get("npc_name") or "").strip()
            if not is_culprit_known and (
                (secret_npc_id and str(anc.get("npc_id") or "").strip() == secret_npc_id)
                or (anc_npc and any(cn.lower() in anc_npc.lower() for cn in culprit_names))
            ):
                anc_npc = ""
            clean_label = _scrub(str(anc.get("label") or ""))
            dedupe_key = (clean_label.strip().lower(), (raw_loc or loc_disp).strip().lower())
            if dedupe_key in seen_lead_keys and (dedupe_key[0] or dedupe_key[1]):
                continue
            if dedupe_key[0] or dedupe_key[1]:
                seen_lead_keys.add(dedupe_key)
            lead_out: dict[str, Any] = {
                "anchor_id": str(anc.get("anchor_id") or ""),
                "label": clean_label,
                "location": raw_loc,
                "location_display": loc_disp,
                "npc_name": _scrub(anc_npc) if anc_npc else "",
                "fact_type": str(anc.get("fact_type") or ""),
                "status": anc_stat,
            }
            if reveal_all or anc_stat in ("claimed", "completed"):
                rf = _scrub(str(anc.get("reveal_fact") or ""))
                if rf:
                    lead_out["reveal_fact"] = rf
            visible_leads.append(lead_out)

        alt_items: list[Mapping[str, Any]] = []
        seen_alt_ids: set[str] = set()
        for alt_id in (obj.get("alternate_ids") or []):
            alt = alts_by_id.get(str(alt_id or ""))
            if alt is not None and str(alt.get("alt_id") or "") not in seen_alt_ids:
                seen_alt_ids.add(str(alt.get("alt_id") or ""))
                alt_items.append(alt)
        for alt in alts_list:
            aid_str = str(alt.get("alt_id") or "")
            if aid_str and aid_str not in seen_alt_ids and str(alt.get("target_objective_id") or "") == oid:
                seen_alt_ids.add(aid_str)
                alt_items.append(alt)

        visible_alts: list[dict[str, Any]] = []
        for alt in alt_items:
            alt_stat = str(alt.get("status") or "active").strip().lower()
            is_disc = bool(alt.get("is_discovered", False))
            if not reveal_all and (not is_disc or alt_stat in ("hidden", "locked", "undiscovered")):
                continue
            visible_alts.append(
                {
                    "alt_id": str(alt.get("alt_id") or ""),
                    "label": _scrub(str(alt.get("label") or "")),
                    "tier": str(alt.get("tier") or "tactical").strip().lower(),
                    "method": str(alt.get("method") or ""),
                    "status": alt_stat,
                    "is_discovered": is_disc,
                    "completed": alt_stat in ("completed", "done"),
                    "failed": alt_stat == "failed",
                    "bypassed": alt_stat == "bypassed",
                    "locked_out": alt_stat == "locked_out",
                }
            )

        objectives_out.append(
            {
                "obj_id": oid,
                "objective_id": oid,
                "label": _scrub(str(obj.get("label") or "")),
                "kind": str(obj.get("kind") or ""),
                "status": obj_status,
                "completed": obj_status in ("completed", "done"),
                "failed": obj_status == "failed",
                "bypassed": obj_status == "bypassed",
                "leads": visible_leads,
                "alternates": visible_alts,
            }
        )

    raw_heat = sg.get("heat") if isinstance(sg.get("heat"), Mapping) else {}
    max_seg = max(1, int(raw_heat.get("max_segments") or 6))
    filled = max(0, min(max_seg, int(raw_heat.get("filled") or 0)))
    heat_enabled = bool(raw_heat.get("enabled", False))
    status_label = ""
    if heat_enabled and filled >= 2:
        hit_seg = 6 if filled >= 6 else (4 if filled >= 4 else 2)
        th_info = get_threat_threshold_text(hit_seg, eff_lang)
        status_label = sanitize_dossier_prose(
            re.sub(r"\b\d+/\d+\b", "", str(th_info.get("title") or "")).strip()
        )
    heat_out: dict[str, Any] = {
        "enabled": heat_enabled,
        "filled": filled,
        "max_segments": max_seg,
        "engaged": bool(raw_heat.get("engaged", False)),
        "paused": bool(raw_heat.get("paused", False)),
        "status_label": status_label,
    }

    twist = dict(dossier.get("twist_spec") or {})
    twist_visible = bool(twist.get("has_twist") and (reveal_all or twist.get("is_discovered")))
    uncovered_twist = (
        {
            "is_discovered": True,
            "twist_type": str(twist.get("twist_type") or ""),
            "summary": _scrub(str(twist.get("summary") or "")),
        }
        if twist_visible
        else None
    )

    climax_out: dict[str, Any] = {
        "is_location_known": is_loc_known,
        "is_culprit_known": is_culprit_known,
        "completed": bool(climax_sg.get("completed", False)),
        "sequence_broken": bool(climax_sg.get("sequence_broken", False)),
    }
    if is_loc_known:
        climax_out["node_id"] = secret_nid
        c_loc_raw = _resolve_v2_node_location(
            nodes_by_id,
            secret_nid,
            str(climax.get("location") or ""),
            sid,
            scen_key,
        )
        climax_out["location"] = c_loc_raw
        climax_out["location_display"] = format_clean_location_badge(c_loc_raw, include_zone=True) if c_loc_raw else ""
    if is_culprit_known:
        climax_out["culprit_npc_id"] = secret_npc_id
        c_name = _scrub(str(climax.get("true_culprit") or climax.get("target_npc") or ""))
        if c_name:
            climax_out["culprit_name"] = c_name

    situation_out: dict[str, Any] = {
        "schema_version": 2,
        "tier": str(sg.get("tier") or dossier.get("family_tier") or "bounty_gig"),
        "engine": str(sg.get("engine") or dossier.get("engine") or ""),
        "status": str(sg.get("status") or "active"),
        "goal_summary": _scrub(str(sg.get("goal_summary") or quest.get("objective") or "")),
        "objectives": objectives_out,
        "heat": heat_out,
        "uncovered_twist": uncovered_twist,
        "climax": climax_out,
    }
    if reveal_all:
        situation_out["unknowns"] = copy.deepcopy(list(sg.get("unknowns") or []))
    return situation_out


def redact_quest_for_fog_of_war(
    session_id: int,
    quest: Dict[str, Any],
    reveal_all: bool = False,
    lang: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Diegetic Fog-of-War Quest Dict Sanitizer for REST/WebSocket adapters:
    - Filters `is_discovered == False` Optionals out of BOTH `optional_objectives` and `sub_objectives`.
    - Strips internal JSON tags and raw `DC`/`HP`/`MP` leaks via `sanitize_dossier_prose`.
    - Hides locked `secret`-gate `true_culprit` and secret climax venue from `stages` / `main_objective`.
    - Attaches `fow` (`build_fog_of_war_quest_payload`) and removes raw internal `dossier` blob.
    """
    q_out = dict(quest or {})
    q_out.pop("_split_brain_checked", None)
    dos = q_out.get("dossier")
    fow = build_fog_of_war_quest_payload(
        session_id,
        q_out,
        dossier=dos,
        reveal_all=reveal_all,
        lang=lang,
    )
    q_out["fow"] = fow
    if isinstance(fow.get("situation"), dict):
        q_out["situation"] = fow["situation"]
    q_out.pop("dossier", None)
    q_out.pop("quest_notes", None)
    q_out.pop("sub_objectives_json", None)
    q_out.pop("anomaly_blueprint", None)
    q_out.pop("anomaly_blueprint_json", None)

    sess_red = db.get_session_meta(session_id) or {} if session_id else {}
    scen_red = str(sess_red.get("scenario") or "fantasy").strip() or "fantasy"
    is_v2_red = _is_v2_situation_dossier(dos)
    v2_scrub_active = False
    v2_loc_known = True
    v2_culp_known = True
    v2_secret_nid = ""
    v2_secret_npc_id = ""
    v2_id_toks: List[str] = []
    v2_loc_nms: List[str] = []
    v2_culp_nms: List[str] = []
    if is_v2_red and not reveal_all and isinstance(dos, Mapping):
        v2_scrub_active = True
        nodes_red = {
            str(n.get("node_id") or "").strip(): n
            for n in (db.get_session_world_nodes(session_id) or [])
            if isinstance(n, Mapping) and n.get("node_id")
        } if session_id else {}
        (
            v2_loc_known,
            v2_culp_known,
            v2_secret_nid,
            v2_secret_npc_id,
            v2_id_toks,
            v2_loc_nms,
            v2_culp_nms,
        ) = _collect_v2_secret_terms(dos, nodes_red)

    def _clean_prose(val: str) -> str:
        if v2_scrub_active:
            return _scrub_v2_prose(
                str(val or ""),
                session_id=session_id,
                scen_key=scen_red,
                reveal_all=False,
                id_tokens=v2_id_toks,
                loc_names=v2_loc_nms,
                culprit_names=v2_culp_nms,
            )
        return sanitize_dossier_prose(str(val or ""))

    def _has_v2_secret(val: str, names: List[str]) -> bool:
        txt = str(val or "")
        if not txt:
            return False
        txt_low = txt.lower()
        for tok in v2_id_toks:
            if tok and tok.lower() in txt_low:
                return True
        for nm in names:
            if nm and _replace_secret_term(txt, nm, "__HK_REDACTED__") != txt:
                return True
        return False

    q_out["title"] = _clean_prose(str(q_out.get("title") or ""))
    q_out["objective"] = _clean_prose(str(q_out.get("objective") or ""))
    if q_out.get("stage_label"):
        q_out["stage_label"] = _clean_prose(str(q_out["stage_label"]))
    if v2_scrub_active:
        if not v2_loc_known:
            q_out["target_location"] = "Hidden Lair"
            q_out.pop("climax_location", None)
            if (
                (v2_secret_nid and str(q_out.get("target_node_id") or "").strip() == v2_secret_nid)
                or _has_v2_secret(str(q_out.get("target_node_id") or ""), [])
            ):
                q_out["target_node_id"] = ""
            for loc_k in ("static_target_location", "effective_location"):
                if loc_k in q_out:
                    q_out[loc_k] = "Hidden Lair"
            q_out.pop("live_scheduled_location", None)
        if not v2_culp_known:
            q_out["target_npc"] = ""
    q_out["is_peak_chapter"] = bool(fow.get("is_peak_chapter"))
    if q_out.get("is_story_quest"):
        q_out["deadline_day"] = None
        q_out["deadline_minute"] = None

    raw_subs = list(q_out.get("sub_objectives") or [])
    filtered_subs: List[Dict[str, Any]] = []
    climax_unlocked = bool((fow.get("climax") or {}).get("is_unlocked", True))
    climax_loc_cmp = str(((dos or {}).get("climax_spec") or {}).get("location") or "").strip().lower()
    total_main_st = len((fow.get("main_objective") or {}).get("stages") or [])
    secret_culprit_cmp = str(((dos or {}).get("climax_spec") or {}).get("true_culprit") or "").strip().lower()
    hidden_sub_ids: set[int] = set()
    for _s in raw_subs:
        if (
            isinstance(_s, dict)
            and not reveal_all
            and bool(_s.get("is_optional"))
            and not bool(_s.get("is_discovered", True))
        ):
            _sid_raw = _s.get("id")
            if _sid_raw is not None:
                try:
                    hidden_sub_ids.add(int(_sid_raw))
                except (TypeError, ValueError):
                    pass

    def _wp_in_hidden_sub(w: Dict[str, Any]) -> bool:
        if not hidden_sub_ids:
            return False
        raw_id = w.get("sub_obj_id")
        if raw_id is None:
            return False
        try:
            return int(raw_id) in hidden_sub_ids
        except (TypeError, ValueError):
            return False

    def _redact_waypoint(w: Dict[str, Any]) -> Dict[str, Any]:
        w_c = dict(w)
        is_locked_secret_wp = bool(
            not climax_unlocked
            and not reveal_all
            and total_main_st > 0
            and int(w_c.get("sub_obj_id", -1) if w_c.get("sub_obj_id") is not None else -1) == 0
            and int(w_c.get("stage_index") or 0) >= total_main_st
        )
        leaks_climax_loc = bool(
            not climax_unlocked
            and not reveal_all
            and climax_loc_cmp
            and any(
                str(w_c.get(k) or "").strip().lower() == climax_loc_cmp
                for k in ("target_location", "static_target_location", "effective_location", "live_scheduled_location")
            )
        )
        leaks_v2_loc = bool(
            v2_scrub_active
            and not v2_loc_known
            and (
                (v2_secret_nid and str(w_c.get("target_node_id") or "").strip() == v2_secret_nid)
                or _has_v2_secret(str(w_c.get("target_node_id") or ""), [])
                or any(
                    _has_v2_secret(str(w_c.get(k) or ""), v2_loc_nms)
                    for k in ("target_location", "static_target_location", "effective_location", "live_scheduled_location")
                )
            )
        )
        if is_locked_secret_wp:
            w_c["stage_label"] = masked_teaser_red
            if "text" in w_c:
                w_c["text"] = masked_teaser_red
        else:
            if w_c.get("stage_label"):
                w_c["stage_label"] = _clean_prose(str(w_c["stage_label"]))
            if w_c.get("text"):
                w_c["text"] = _clean_prose(str(w_c["text"]))
        if is_locked_secret_wp or leaks_climax_loc or leaks_v2_loc:
            w_c["target_location"] = "Hidden Lair"
            w_c["static_target_location"] = "Hidden Lair"
            w_c["effective_location"] = "Hidden Lair"
            w_c.pop("live_scheduled_location", None)
            if leaks_v2_loc:
                w_c["target_node_id"] = ""
            w_c["target_npc"] = ""
        elif v2_scrub_active and not v2_culp_known and (
            (v2_secret_npc_id and str(w_c.get("target_npc") or "").strip() == v2_secret_npc_id)
            or _has_v2_secret(str(w_c.get("target_npc") or ""), v2_culp_nms)
        ):
            w_c["target_npc"] = ""
        if (
            not climax_unlocked
            and not reveal_all
            and secret_culprit_cmp
            and str(w_c.get("target_npc") or "").strip().lower() == secret_culprit_cmp
        ):
            w_c["target_npc"] = ""
        return w_c

    lang_red = str(sess_red.get("narration_language") or sess_red.get("language") or "en").strip().lower() or "en"
    masked_teaser_red = get_masked_climax_teaser(
        str((dos or {}).get("engine") or q_out.get("engine") or "MYSTERY_CASE"),
        (dos or {}).get("climax_spec") or {},
        lang=lang_red,
    )

    for so in raw_subs:
        if not isinstance(so, dict):
            continue
        if not reveal_all and bool(so.get("is_optional")) and not bool(so.get("is_discovered", True)):
            continue
        so_clean = dict(so)
        so_clean["text"] = _clean_prose(str(so_clean.get("text") or so_clean.get("label") or ""))
        if "label" in so_clean and so_clean.get("label"):
            so_clean["label"] = _clean_prose(str(so_clean["label"]))
        if so_clean.get("stage_label"):
            so_clean["stage_label"] = _clean_prose(str(so_clean["stage_label"]))
        if so_clean.get("stakes_hint"):
            so_clean["stakes_hint"] = _clean_prose(str(so_clean["stakes_hint"]))
        if v2_scrub_active:
            if not v2_loc_known:
                if (
                    (v2_secret_nid and str(so_clean.get("target_node_id") or "").strip() == v2_secret_nid)
                    or _has_v2_secret(str(so_clean.get("target_node_id") or ""), [])
                ):
                    so_clean["target_node_id"] = ""
                for loc_k in ("target_location", "static_target_location", "effective_location"):
                    if loc_k in so_clean and _has_v2_secret(str(so_clean.get(loc_k) or ""), v2_loc_nms):
                        so_clean[loc_k] = "Hidden Lair"
                if "live_scheduled_location" in so_clean and _has_v2_secret(str(so_clean.get("live_scheduled_location") or ""), v2_loc_nms):
                    so_clean.pop("live_scheduled_location", None)
            if not v2_culp_known and _has_v2_secret(str(so_clean.get("target_npc") or ""), v2_culp_nms):
                so_clean["target_npc"] = ""
        if so_clean.get("stages"):
            clean_st: List[Dict[str, Any]] = []
            tot_st = len(so_clean["stages"])
            for idx_s, st in enumerate(so_clean["stages"]):
                st_c = dict(st)
                is_final_secret = (
                    not bool(so_clean.get("is_optional"))
                    and not climax_unlocked
                    and not reveal_all
                    and idx_s == tot_st - 1
                )
                if is_final_secret:
                    st_c["stage_label"] = masked_teaser_red
                    st_c["text"] = masked_teaser_red
                    st_c["target_location"] = "Hidden Lair"
                    if "static_target_location" in st_c:
                        st_c["static_target_location"] = "Hidden Lair"
                    if "effective_location" in st_c:
                        st_c["effective_location"] = "Hidden Lair"
                    st_c.pop("live_scheduled_location", None)
                    st_c["target_npc"] = ""
                    st_c["clue_sources"] = []
                else:
                    st_c["stage_label"] = _clean_prose(str(st_c.get("stage_label") or st_c.get("text") or ""))
                    st_c["text"] = st_c["stage_label"]
                clean_st.append(st_c)
            so_clean["stages"] = clean_st
        if isinstance(so_clean.get("active_waypoint"), dict):
            so_clean["active_waypoint"] = _redact_waypoint(so_clean["active_waypoint"])
        so_clean.pop("waypoints", None)
        filtered_subs.append(so_clean)

    q_out["sub_objectives"] = filtered_subs
    _stages_replaced = False
    if fow.get("has_structured_objectives"):
        q_out["has_structured_objectives"] = True
        q_out["main_objective"] = fow.get("main_objective")
        q_out["optional_objectives"] = fow.get("optional_objectives") or []
        if fow.get("main_objective") and (fow["main_objective"].get("stages") or []):
            q_out["stages"] = fow["main_objective"]["stages"]
            _stages_replaced = True
    else:
        if isinstance(q_out.get("main_objective"), dict):
            clean_main = next(
                (s for s in filtered_subs if isinstance(s, dict) and not bool(s.get("is_optional"))),
                None,
            )
            if clean_main is not None:
                q_out["main_objective"] = dict(clean_main)
            else:
                mo_clean = dict(q_out["main_objective"])
                for mk in ("title", "text", "label", "stage_label", "stakes_hint"):
                    if mo_clean.get(mk):
                        mo_clean[mk] = _clean_prose(str(mo_clean[mk]))
                if isinstance(mo_clean.get("active_waypoint"), dict):
                    mo_clean["active_waypoint"] = _redact_waypoint(mo_clean["active_waypoint"])
                if isinstance(mo_clean.get("stages"), list):
                    mo_clean["stages"] = [
                        {
                            **dict(st),
                            "stage_label": _clean_prose(str(st.get("stage_label") or st.get("text") or "")),
                            "text": _clean_prose(str(st.get("text") or st.get("stage_label") or "")),
                        }
                        for st in mo_clean["stages"]
                        if isinstance(st, dict)
                    ]
                mo_clean.pop("waypoints", None)
                q_out["main_objective"] = mo_clean
        if isinstance(q_out.get("optional_objectives"), list):
            q_out["optional_objectives"] = [
                dict(s) for s in filtered_subs if isinstance(s, dict) and bool(s.get("is_optional"))
            ]
    if not _stages_replaced and q_out.get("stages"):
        q_out["stages"] = [
            {
                **dict(st),
                "stage_label": _clean_prose(str(st.get("stage_label") or st.get("text") or "")),
                "text": _clean_prose(str(st.get("text") or st.get("stage_label") or "")),
            }
            for st in q_out["stages"]
            if isinstance(st, dict)
        ]

    if not climax_unlocked and not reveal_all:
        climax_loc_raw = str(((dos or {}).get("climax_spec") or {}).get("location") or "").strip()
        cur_tloc = str(q_out.get("target_location") or "").strip()
        if cur_tloc and (
            (climax_loc_raw and cur_tloc.lower() == climax_loc_raw.lower())
            or not climax_unlocked
            and not q_out.get("climax_ready")
            and q_out.get("has_structured_objectives")
            and len((fow.get("main_objective") or {}).get("stages") or []) > 0
            and str(((fow.get("main_objective") or {}).get("stages") or [])[-1].get("status") or "").lower() == "active"
        ):
            q_out["target_location"] = "Hidden Lair"
            if "static_target_location" in q_out:
                q_out["static_target_location"] = "Hidden Lair"
            if "effective_location" in q_out:
                q_out["effective_location"] = "Hidden Lair"
            q_out.pop("live_scheduled_location", None)
            q_out["target_npc"] = ""
        elif climax_loc_raw:
            for loc_k in ("static_target_location", "effective_location"):
                if str(q_out.get(loc_k) or "").strip().lower() == climax_loc_raw.lower():
                    q_out[loc_k] = "Hidden Lair"
            if str(q_out.get("live_scheduled_location") or "").strip().lower() == climax_loc_raw.lower():
                q_out.pop("live_scheduled_location", None)

    if isinstance(q_out.get("active_waypoints"), list):
        q_out["active_waypoints"] = [
            _redact_waypoint(w)
            for w in q_out["active_waypoints"]
            if isinstance(w, dict) and not _wp_in_hidden_sub(w)
        ]

    if isinstance(q_out.get("active_waypoint"), dict):
        if _wp_in_hidden_sub(q_out["active_waypoint"]):
            q_out["active_waypoint"] = (
                q_out["active_waypoints"][0]
                if isinstance(q_out.get("active_waypoints"), list) and q_out["active_waypoints"]
                else None
            )
        else:
            q_out["active_waypoint"] = _redact_waypoint(q_out["active_waypoint"])

    if q_out.get("waypoints"):
        q_out["waypoints"] = [
            _redact_waypoint(w)
            for w in q_out["waypoints"]
            if isinstance(w, dict) and not _wp_in_hidden_sub(w)
        ]
    return q_out


def build_fog_of_war_quest_payload(
    session_id: int,
    quest: Dict[str, Any],
    dossier: Optional[Dict[str, Any]] = None,
    reveal_all: bool = False,
    session: Optional[Dict[str, Any]] = None,
    lang: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Progressive Fog-of-War Serializer (Decision 10):
    Exposes Main Objective stages, discovered `(Optional)` objectives (with role badge & 1-line `stakes_hint`),
    Alert meter, Burned approaches, and Turn-In mode while hiding `is_discovered == False` optionals,
    un-scouted enemy rosters, secret climax culprits, ending math, and undiscovered twists.
    """
    qid = str(quest.get("quest_id") or "")
    dos = dossier if dossier is not None else (quest.get("dossier") or (db.get_quest_dossier(session_id, qid) if session_id and qid else None))
    if not dos:
        return {"dossier_stage": quest.get("dossier_stage") or "legacy", "has_structured_objectives": False}

    stage = str(dos.get("status_stage") or quest.get("dossier_stage") or "pitch")
    if stage == "pitch":
        stub = dict(dos.get("pitch_stub") or {})
        return {
            "dossier_stage": "pitch",
            "has_structured_objectives": False,
            "engine": dos.get("engine") or stub.get("engine") or "",
            "danger_tier": int(dos.get("danger_tier") or stub.get("danger_tier") or 1),
            "public_pitch": sanitize_dossier_prose(str(stub.get("public_pitch") or quest.get("objective") or "")),
            "client_npc": stub.get("client_npc") or quest.get("client_npc") or "",
            "client_location": stub.get("client_location") or quest.get("client_location") or "",
            "allows_upfront_advance": True,
        }

    climax = dict(dos.get("climax_spec") or {})
    twist = dict(dos.get("twist_spec") or {})
    t_item = dict(dos.get("tangible_item") or {})
    t_rules = dict(dos.get("turn_in_rules") or {})
    econ = dict(dos.get("contract_economy") or {})
    burned_map = dict(dos.get("burned_approaches") or {})
    is_v2_dos = _is_v2_situation_dossier(dos)
    sg_v2 = (climax.get("situation_graph") or {}) if is_v2_dos else {}
    climax_sg_v2 = (sg_v2.get("climax") or {}) if isinstance(sg_v2.get("climax"), Mapping) else {}
    climax_unlocked = (
        bool(
            reveal_all
            or climax_sg_v2.get("sequence_broken")
            or (climax_sg_v2.get("is_location_known") and climax_sg_v2.get("is_culprit_known"))
        )
        if is_v2_dos
        else bool(reveal_all or climax.get("gate_type") == "open" or climax.get("is_unlocked"))
    )
    twist_visible = bool(twist.get("has_twist") and (reveal_all or twist.get("is_discovered")))
    raw_leads = list(dos.get("leads_graph") or [])
    has_structured = False if is_v2_dos else bool(climax.get("main_stages") or any(isinstance(l, dict) and l.get("is_optional") for l in raw_leads))

    visible_leads: List[Dict[str, Any]] = []
    optional_objectives: List[Dict[str, Any]] = []
    for ld in ([] if is_v2_dos else raw_leads):
        if not reveal_all and not ld.get("is_discovered", True):
            continue
        t_key = _normalize_lead_target_key(ld)
        burned_here = [str(x).upper() for x in (burned_map.get(t_key) or [])]
        scouted = bool(reveal_all or ld.get("roster_scouted") or ld.get("roster_cleared"))
        roster = list(ld.get("encounter_roster") or [])
        approaches_out = [
            {
                "approach_id": a.get("approach_id"),
                "stat": a.get("stat"),
                "label": sanitize_dossier_prose(str(a.get("label") or "")),
                "gold_cost": a.get("gold_cost", 0),
                "after_hours_pivot": bool(a.get("after_hours_pivot")),
                "burned": str(a.get("stat") or "").upper() in burned_here
                or str(a.get("approach_id") or "").upper() in burned_here,
            }
            for a in (ld.get("approaches") or [])
        ]
        clean_title = sanitize_dossier_prose(str(ld.get("title") or ld.get("label") or ""))
        clean_hint = sanitize_dossier_prose(str(ld.get("stakes_hint") or ""))
        ld_status = str(ld.get("status") or "active")
        lead_entry = {
            "lead_id": ld.get("lead_id"),
            "optional_id": ld.get("optional_id") or ld.get("lead_id"),
            "sub_obj_id": ld.get("sub_obj_id"),
            "is_optional": bool(ld.get("is_optional")),
            "role": ld.get("role") or "aid",
            "badge": sanitize_dossier_prose(str(ld.get("badge") or "")),
            "stakes_hint": clean_hint,
            "title": clean_title,
            "flavor_note": sanitize_dossier_prose(str(ld.get("flavor_note") or "")),
            "status": ld_status,
            "lockout_reason": str(ld.get("lockout_reason") or ""),
            "bonus_claimed": bool(ld.get("bonus_claimed")),
            "target_npc": ld.get("target_npc") or "",
            "target_location": ld.get("target_location") or "",
            "approaches": approaches_out,
            "has_combat_pack": len(roster) > 0,
            "roster_scouted": scouted,
            "roster_cleared": bool(ld.get("roster_cleared")),
            "scouted_enemies": (
                [{"name": sanitize_dossier_prose(str(e.get("name") or "")), "role": e.get("archetype") or e.get("tier_label") or "Hostile"} for e in roster]
                if scouted and roster
                else []
            ),
            "supports_phone_lure": bool(ld.get("supports_phone_lure")),
        }
        visible_leads.append(lead_entry)
        if ld.get("is_optional"):
            optional_objectives.append(
                {
                    "id": int(ld.get("sub_obj_id") or len(optional_objectives) + 1),
                    "optional_id": ld.get("optional_id") or ld.get("lead_id"),
                    "lead_id": ld.get("lead_id"),
                    "is_optional": True,
                    "role": str(ld.get("role") or "aid"),
                    "badge": sanitize_dossier_prose(str(ld.get("badge") or f"Optional — {str(ld.get('role') or 'aid').title()}")),
                    "title": clean_title,
                    "text": clean_title,
                    "stakes_hint": clean_hint,
                    "flavor_note": sanitize_dossier_prose(str(ld.get("flavor_note") or "")),
                    "status": ld_status,
                    "completed": ld_status == "completed",
                    "failed": ld_status == "failed",
                    "bypassed": ld_status == "bypassed",
                    "locked_out": ld_status == "locked_out",
                    "lockout_reason": str(ld.get("lockout_reason") or ""),
                    "bonus_claimed": bool(ld.get("bonus_claimed")),
                    "target_npc": ld.get("target_npc") or "",
                    "target_location": ld.get("target_location") or "",
                    "approaches": approaches_out,
                }
            )

    main_objective: Optional[Dict[str, Any]] = None
    if has_structured:
        raw_main_stages = list(climax.get("main_stages") or [])
        wp_status_by_idx = {}
        if session_id:
            try:
                for wp_row in (db.get_quest_waypoints(session_id, qid, sub_obj_id=0) or []):
                    wp_status_by_idx[int(wp_row.get("stage_index") or 1)] = str(wp_row.get("status") or "").lower()
            except Exception:
                pass

        fow_main_stages: List[Dict[str, Any]] = []
        eff_sess_fow = session if session is not None else (db.get_session(session_id) if session_id else {})
        cur_loc_fow = str((eff_sess_fow or {}).get("current_location") or "").strip()
        lang_fow_ms = str(lang or (eff_sess_fow or {}).get("narration_language") or (eff_sess_fow or {}).get("language") or "en").strip().lower() or "en"
        masked_climax_teaser = get_masked_climax_teaser(
            str(dos.get("engine") or quest.get("engine") or "MYSTERY_CASE"),
            climax,
            lang=lang_fow_ms,
        )
        for idx_ms, ms in enumerate(raw_main_stages):
            st_idx = int(ms.get("stage_index", idx_ms + 1) or (idx_ms + 1))
            live_wp_stat = wp_status_by_idx.get(st_idx)
            is_secret_climax = bool(ms.get("is_climax_stage") and not climax_unlocked and not reveal_all)
            ms_stat = str(ms.get("status") or "locked")
            if live_wp_stat in ("completed", "bypassed"):
                ms_stat = live_wp_stat
            elif live_wp_stat == "active" and ms_stat == "locked" and (not is_secret_climax or climax_unlocked):
                ms_stat = "active"
            ms_done = ms_stat.lower() in ("completed", "bypassed") or bool(ms.get("completed"))
            ms_lbl = (
                masked_climax_teaser
                if is_secret_climax
                else sanitize_dossier_prose(str(ms.get("stage_label") or ms.get("label") or ""))
            )
            sanitized_sources: List[Dict[str, Any]] = []
            if not is_secret_climax and (ms_stat.lower() == "active" or ms_done or reveal_all):
                for raw_src in (ms.get("clue_sources") or []):
                    if not isinstance(raw_src, dict):
                        continue
                    src_stat = str(raw_src.get("status") or "open").lower()
                    is_bonus = bool(raw_src.get("bonus"))
                    if ms_done and not reveal_all and src_stat != "claimed" and not is_bonus:
                        continue
                    src_loc = str(raw_src.get("location") or "").strip()
                    loc_disp = (
                        format_venue_display(src_loc, style="badge")
                        if src_loc and src_loc != "Hidden Lair"
                        else src_loc
                    )
                    src_npc = str(raw_src.get("npc_name") or raw_src.get("npc") or "").strip()
                    off_hours_fb = bool(raw_src.get("off_hours_fallback"))
                    if (
                        not off_hours_fb
                        and src_stat == "open"
                        and str(raw_src.get("kind") or "").lower() == "witness"
                        and src_npc
                        and session_id
                        and cur_loc_fow
                        and src_loc
                    ):
                        try:
                            from mechanics.world.waypoints.matching import (
                                check_location_matches_waypoint,
                                is_waypoint_npc_present_in_scene,
                            )
                            if (
                                check_location_matches_waypoint(cur_loc_fow, src_loc, session_id=session_id)
                                and not is_waypoint_npc_present_in_scene(session_id, src_npc, session=eff_sess_fow)
                            ):
                                off_hours_fb = True
                        except Exception:
                            pass
                    sanitized_sources.append(
                        {
                            "source_id": str(raw_src.get("source_id") or ""),
                            "kind": str(raw_src.get("kind") or "item"),
                            "location": src_loc,
                            "location_display": loc_disp,
                            "npc": src_npc,
                            "label": sanitize_dossier_prose(str(raw_src.get("label") or "")),
                            "approach_hint": sanitize_dossier_prose(str(raw_src.get("approach_hint") or "")),
                            "stat": str(raw_src.get("stat") or ""),
                            "status": src_stat,
                            "bonus": is_bonus,
                            "off_hours_fallback": off_hours_fb,
                        }
                    )
            stage_payload: Dict[str, Any] = {
                "stage_index": int(ms.get("stage_index", idx_ms + 1) or (idx_ms + 1)),
                "stage_label": ms_lbl,
                "text": ms_lbl,
                "target_location": "Hidden Lair" if is_secret_climax else str(ms.get("target_location") or ""),
                "target_npc": "" if is_secret_climax else str(ms.get("target_npc") or ""),
                "status": ms_stat,
                "completed": ms_done,
                "bypassed": ms_stat.lower() == "bypassed",
                "completion_trigger": str(ms.get("completion_trigger") or "action"),
                "clue_sources": sanitized_sources,
            }
            if (ms_done or reveal_all) and ms.get("key_clue"):
                raw_kc = ms.get("key_clue")
                if isinstance(raw_kc, dict):
                    kc_title = sanitize_dossier_prose(
                        str(raw_kc.get("title") or raw_kc.get("label") or raw_kc.get("name") or "")
                    )
                    kc_lead = sanitize_dossier_prose(
                        str(raw_kc.get("lead_text") or raw_kc.get("clue_text") or "")
                    )
                    stage_payload["key_clue"] = (
                        f"{kc_title} — {kc_lead}"
                        if (kc_title and kc_lead and kc_lead.lower() != kc_title.lower())
                        else (kc_title or kc_lead)
                    )
                    stage_payload["key_clue_meta"] = {
                        "title": kc_title,
                        "lead_text": kc_lead,
                        "clue_id": str(raw_kc.get("clue_id") or ""),
                    }
                else:
                    stage_payload["key_clue"] = sanitize_dossier_prose(str(raw_kc or ""))
            fow_main_stages.append(stage_payload)
        cur_stage_obj = next((s for s in fow_main_stages if not s["completed"]), fow_main_stages[-1] if fow_main_stages else None)
        all_main_done = bool(
            climax.get("completed")
            or climax.get("boss_defeated")
            or (fow_main_stages and all(s["completed"] for s in fow_main_stages))
        )
        main_title = sanitize_dossier_prose(
            str(climax.get("main_objective_text") or climax.get("label") or quest.get("objective") or quest.get("title") or "")
        )
        main_objective = {
            "id": 0,
            "is_optional": False,
            "title": main_title,
            "text": main_title,
            "stages": fow_main_stages,
            "current_stage": int(cur_stage_obj["stage_index"]) if cur_stage_obj else 1,
            "total_stages": len(fow_main_stages),
            "completed_stages": sum(1 for s in fow_main_stages if s["completed"]),
            "completed": all_main_done,
            "aid_dc_reduction": int(climax.get("aid_dc_reduction") or 0),
            "bypass_unlocked": bool(climax.get("bypass_unlocked")),
        }

    is_v2_dos = _is_v2_situation_dossier(dos)
    sg_v2 = (climax.get("situation_graph") or {}) if is_v2_dos else {}
    climax_sg_v2 = (sg_v2.get("climax") or {}) if isinstance(sg_v2.get("climax"), Mapping) else {}
    climax_loc_known = bool(reveal_all or climax_sg_v2.get("is_location_known", False)) if is_v2_dos else climax_unlocked
    climax_culprit_known = bool(reveal_all or climax_sg_v2.get("is_culprit_known", False)) if is_v2_dos else climax_unlocked

    suspect_pool: List[str] = []
    cb = dos.get("cast_bindings") or {}
    if quest_supports_suspect_accusation(quest, dos):
        if reveal_all or (climax_culprit_known and (climax_unlocked or twist_visible)):
            for r_key in ("target", "accomplice", "client", "informant"):
                cb_entry = cb.get(r_key)
                nm = str(cb_entry.get("name") or "").strip() if isinstance(cb_entry, dict) else ""
                if nm and not _is_anomalous_or_nonperson_actor(cb_entry, nm, quest) and nm not in suspect_pool:
                    suspect_pool.append(nm)
        else:
            hidden_culp_low = (
                str(climax.get("true_culprit") or "").strip().lower()
                if (is_v2_dos and not climax_culprit_known)
                else ""
            )
            known_npcs: set[str] = set()
            clue_linked_npcs: set[str] = set()
            q_id_cmp = str(quest.get("quest_id") or dos.get("quest_id") or "").strip()
            for c in (db.get_session_clues(session_id) or []):
                if not isinstance(c, Mapping):
                    continue
                c_qid = str(c.get("quest_id") or "").strip()
                if c_qid and q_id_cmp and c_qid != q_id_cmp:
                    continue
                lnpc = str(c.get("linked_npc") or "").strip().lower()
                if lnpc:
                    known_npcs.add(lnpc)
                    clue_linked_npcs.add(lnpc)
            for ld in raw_leads:
                if ld.get("is_discovered", True) and (
                    ld.get("status") in ("unlocked", "active", "completed") or ld.get("roster_cleared")
                ):
                    tn = str(ld.get("target_npc") or "").strip().lower()
                    if tn:
                        known_npcs.add(tn)
            for r_key in ("target", "accomplice", "informant", "client"):
                cb_entry = cb.get(r_key)
                nm = str(cb_entry.get("name") or "").strip() if isinstance(cb_entry, dict) else ""
                if not nm or _is_anomalous_or_nonperson_actor(cb_entry, nm, quest):
                    continue
                nm_low = nm.lower()
                if hidden_culp_low and nm_low == hidden_culp_low:
                    continue
                if r_key == "client" and nm_low not in clue_linked_npcs:
                    continue
                if nm_low in known_npcs and nm not in suspect_pool:
                    suspect_pool.append(nm)

    sess_for_tc = session if isinstance(session, dict) else ((db.get_session(session_id) or {}) if session_id else {})
    lang_for_tc = (
        str(lang or sess_for_tc.get("narration_language") or sess_for_tc.get("language") or "en").strip().lower()
        or "en"
    )
    threat_clock_view = get_threat_clock_view(dos, session=sess_for_tc, quest=quest, lang=lang_for_tc)
    climax_teaser_out = get_masked_climax_teaser(str(dos.get("engine") or quest.get("engine") or "MYSTERY_CASE"), climax, lang=lang_for_tc)
    situation_ui = (
        build_situation_ui_projection(
            session_id,
            quest,
            dos,
            reveal_all=reveal_all,
            lang=lang_for_tc,
        )
        if is_v2_dos
        else None
    )
    eff_alert_level = int((situation_ui or {}).get("heat", {}).get("filled") or 0) if situation_ui is not None else int(dos.get("alert_level") or 0)
    eff_max_alert = int((situation_ui or {}).get("heat", {}).get("max_segments") or 6) if situation_ui is not None else int(dos.get("max_alert") or 4)

    fow_payload: Dict[str, Any] = {
        "dossier_stage": "compiled",
        "has_structured_objectives": has_structured,
        "is_peak_chapter": bool(climax.get("is_peak_chapter")),
        "engine": dos.get("engine") or "",
        "family_tier": dos.get("family_tier") or "bounty",
        "danger_tier": int(dos.get("danger_tier") or 1),
        "alert_level": eff_alert_level,
        "max_alert": eff_max_alert,
        "threat_clock": threat_clock_view,
        "engaged_flag": int(dos.get("engaged_flag") or 0),
        "rescue_shield_used": int(dos.get("rescue_shield_used") or 0),
        "outcome_tier": dos.get("outcome_tier") or "",
        "main_objective": main_objective,
        "optional_objectives": optional_objectives,
        "leads": visible_leads,
        "climax": {
            "gate_type": climax.get("gate_type") or "open",
            "is_unlocked": climax_unlocked,
            "location": climax.get("location") if climax_loc_known else climax_teaser_out,
            "masked_climax_teaser": climax_teaser_out,
            "true_culprit": climax.get("true_culprit") if climax_culprit_known else "",
            "has_boss_encounter": climax.get("boss_sheet") is not None,
            "boss_name": sanitize_dossier_prose(str((climax.get("boss_sheet") or {}).get("name") or "")) if climax_culprit_known and climax.get("boss_sheet") else "",
            "reinforcements_count": len(climax.get("reinforcements") or []),
            "aid_dc_reduction": int(climax.get("aid_dc_reduction") or 0),
            "bypass_unlocked": bool(climax.get("bypass_unlocked")),
        },
        "twist": (
            {
                "is_discovered": True,
                "twist_type": twist.get("twist_type"),
                "summary": sanitize_dossier_prose(str(twist.get("summary") or "")),
                "side_switch_available": bool(twist.get("side_switch_available")),
                "blackmail_available": bool(twist.get("blackmail_available")),
            }
            if twist_visible
            else {"is_discovered": False}
        ),
        "tangible_item": (
            {
                "has_item": True,
                "name": sanitize_dossier_prose(str(t_item.get("name") or "")),
                "disposition": t_item.get("disposition"),
                "is_quest_locked": int(t_item.get("is_quest_locked") or 0),
                "fencing_gold": int(t_item.get("fencing_gold") or 0),
            }
            if t_item.get("has_item")
            else {"has_item": False}
        ),
        "turn_in_rules": t_rules,
        "contract_economy": {
            "base_gold": int(econ.get("base_gold") or quest.get("reward_gold") or 0),
            "advance_taken": bool(econ.get("advance_taken")),
            "upfront_advance_gold": int(econ.get("upfront_advance_gold") or 0),
            "bribes_spent_gold": int(econ.get("bribes_spent_gold") or 0),
        },
        "suspect_pool": suspect_pool,
        "clue_pair_hints_available": len(dos.get("clue_graph") or []) >= 2,
    }
    if situation_ui is not None:
        fow_payload["situation"] = situation_ui
    return fow_payload


def build_fog_of_war_quest_prompt_block(
    session_id: int,
    session: Optional[Dict[str, Any]] = None,
    in_intimate_scene: bool = False,
) -> str:
    """
    Builds a compact, stat-leak-free narrator context block for active `QuestDossier` & `CampaignSpine`.
    Strictly suppresses mid-act waypoint reminders during intimate acts (`in_intimate_scene=True`).
    """
    if not session_id or in_intimate_scene:
        return ""

    lines: List[str] = []
    spine = db.get_campaign_spine(session_id)
    cur_ch = int(db.get_session_chapter(session_id) or 1)
    if spine:
        ch_bp = (spine.get("chapters_blueprint") or {}).get(str(cur_ch)) or {}
        pacing = sanitize_dossier_prose(str(ch_bp.get("pacing_directive") or ""))
        peak_tag = " [PEAK SET-PIECE CHAPTER]" if ch_bp.get("is_peak") else ""
        if pacing:
            lines.append(f"[CAMPAIGN CHAPTER {cur_ch}{peak_tag} FOCUS]: {pacing}")

    sess_obj = session if isinstance(session, dict) else ((db.get_session(session_id) or {}) if session_id else {})
    scen_val = str(sess_obj.get("scenario") or "fantasy").strip() or "fantasy"
    lang_val = (
        str(sess_obj.get("narration_language") or sess_obj.get("language") or "en").strip().lower()
        or "en"
    )
    v2_nodes_by_id: Optional[Dict[str, Mapping[str, Any]]] = None

    pre_turn_res = sess_obj.get("_pre_turn_quest_res") if isinstance(sess_obj, dict) else None
    staged_advances = (pre_turn_res.get("staged_advances") or {}) if isinstance(pre_turn_res, dict) else {}
    preview_kc_by_qid = (pre_turn_res.get("preview_key_clues_by_qid") or {}) if isinstance(pre_turn_res, dict) else {}
    opt_cons = (pre_turn_res.get("optional_consequences") or []) if isinstance(pre_turn_res, dict) else []

    for q in (db.get_session_quests(session_id, status="Active") or [])[:4]:
        dos = q.get("dossier")
        if not dos or dos.get("status_stage") != "compiled":
            continue
        if dos.get("engine") == "INTIMATE_LIAISON" and in_intimate_scene:
            continue
        qid_str = str(q.get("quest_id") or "")
        matching_adv = None
        matching_adv_is_main = False
        if isinstance(staged_advances, dict):
            primary_adv = staged_advances.get(f"{qid_str}:0")
            if not isinstance(primary_adv, dict):
                primary_adv = staged_advances.get(f"{qid_str}:None")
            if isinstance(primary_adv, dict):
                matching_adv = primary_adv
                matching_adv_is_main = primary_adv.get("sub_obj_id") in (None, 0)
            else:
                for adv_k, adv_v in staged_advances.items():
                    if str(adv_k).startswith(f"{qid_str}:") and isinstance(adv_v, dict):
                        matching_adv = adv_v
                        break
        fow = build_fog_of_war_quest_payload(session_id, q, dossier=dos, reveal_all=False, session=sess_obj)
        sit = fow.get("situation")
        if isinstance(sit, dict):
            if v2_nodes_by_id is None:
                v2_nodes_by_id = {
                    str(n.get("node_id") or "").strip(): n
                    for n in (db.get_session_world_nodes(session_id) or [])
                    if isinstance(n, Mapping) and n.get("node_id")
                }
            _lk, _ck, _snid, _snpc, id_toks, loc_nms, culp_nms = _collect_v2_secret_terms(dos, v2_nodes_by_id)

            def _scrub_v2_prompt_text(raw_val: Any) -> str:
                return _scrub_v2_prose(
                    str(raw_val or ""),
                    session_id=session_id,
                    scen_key=scen_val,
                    reveal_all=False,
                    id_tokens=id_toks,
                    loc_names=loc_nms,
                    culprit_names=culp_nms,
                )

            open_objs = [
                o
                for o in (sit.get("objectives") or [])
                if isinstance(o, dict) and str(o.get("status") or "").strip().lower() in ("open", "active")
            ]
            primary_obj = open_objs[0] if open_objs else None
            cur_obj_lbl = (
                _scrub_v2_prompt_text(primary_obj.get("label"))
                if primary_obj is not None and primary_obj.get("label")
                else (_scrub_v2_prompt_text(sit.get("goal_summary")) or "Ready for final resolution")
            )

            open_lead_hints: List[str] = []
            disc_alt_labels: List[str] = []
            for obj_item in open_objs:
                for raw_ld in (obj_item.get("leads") or []):
                    if not isinstance(raw_ld, dict):
                        continue
                    if str(raw_ld.get("status") or "open").strip().lower() not in ("open", "active"):
                        continue
                    ld_lbl = _scrub_v2_prompt_text(raw_ld.get("label"))
                    ld_loc = format_venue_display(str(raw_ld.get("location") or ""), style="prose")
                    if ld_lbl and ld_loc and ld_loc.lower() not in ld_lbl.lower():
                        hint = f"{ld_lbl} ({ld_loc})"
                    else:
                        hint = ld_lbl
                    if hint and hint not in open_lead_hints:
                        open_lead_hints.append(hint)
                for raw_alt in (obj_item.get("alternates") or []):
                    if not isinstance(raw_alt, dict) or not raw_alt.get("is_discovered"):
                        continue
                    if str(raw_alt.get("status") or "active").strip().lower() not in ("open", "active"):
                        continue
                    alt_lbl = _scrub_v2_prompt_text(raw_alt.get("label"))
                    if alt_lbl and alt_lbl not in disc_alt_labels:
                        disc_alt_labels.append(alt_lbl)

            just_uncovered_v2: List[str] = []
            if isinstance(matching_adv, dict):
                ov_fact = _scrub_v2_prompt_text(matching_adv.get("reveal") or matching_adv.get("key_clue_lead") or "")
                if ov_fact:
                    just_uncovered_v2.append(ov_fact)
                ov_kc_lead = _scrub_v2_prompt_text(matching_adv.get("key_clue_lead") or "")
                if ov_kc_lead and ov_kc_lead not in just_uncovered_v2:
                    just_uncovered_v2.append(ov_kc_lead)
            q_preview_kc_v2 = preview_kc_by_qid.get(qid_str) if isinstance(preview_kc_by_qid, dict) else None
            if isinstance(q_preview_kc_v2, dict) and q_preview_kc_v2.get("lead_text"):
                pk_v2 = _scrub_v2_prompt_text(q_preview_kc_v2["lead_text"])
                if pk_v2 and pk_v2 not in just_uncovered_v2:
                    just_uncovered_v2.append(pk_v2)

            v2_parts: List[str] = [f"Objective: {cur_obj_lbl}"]
            if open_lead_hints:
                v2_parts.append(f"Open Leads: {'; '.join(open_lead_hints[:3])}")
            if just_uncovered_v2:
                v2_parts.append(f"Just Uncovered: {'; '.join(just_uncovered_v2[:2])}")
            if disc_alt_labels:
                v2_parts.append(f"Alternate Routes: {'; '.join(disc_alt_labels[:2])}")
            twist_v2 = sit.get("uncovered_twist")
            if isinstance(twist_v2, dict) and twist_v2.get("is_discovered") and twist_v2.get("summary"):
                v2_parts.append(f"Uncovered Twist: {_scrub_v2_prompt_text(twist_v2['summary'])}")

            lines.append(f"- {_scrub_v2_prompt_text(q.get('title') or 'Contract')} ({' | '.join(v2_parts)})")

            heat_view = sit.get("heat")
            if isinstance(heat_view, dict) and heat_view.get("enabled"):
                h_filled = int(heat_view.get("filled") or 0)
                if not heat_view.get("paused") and h_filled >= 2:
                    hit_seg = 6 if h_filled >= 6 else (4 if h_filled >= 4 else 2)
                    th_info = get_threat_threshold_text(hit_seg, lang_val)
                    th_title = sanitize_dossier_prose(re.sub(r"\b\d+/\d+\b", "", str(th_info.get("title") or "")).strip())
                    raw_dir = re.sub(r"^\[[^\]]+\]\s*:?\s*", "", str(th_info.get("directive") or "")).strip()
                    clean_dir = sanitize_dossier_prose(re.sub(r"\b\d+/\d+\b", "", raw_dir).strip())
                    lines.append(f"  [OPPOSITION PRESSURE — {th_title}]: {clean_dir}")
        elif fow.get("has_structured_objectives") and fow.get("main_objective"):
            mo = fow["main_objective"]
            cur_st_obj = next((s for s in (mo.get("stages") or []) if not s.get("completed")), None)
            cur_st_lbl = (
                cur_st_obj.get("stage_label")
                if isinstance(cur_st_obj, dict) and cur_st_obj.get("stage_label")
                else (mo.get("title") or "Final resolution")
            )
            just_uncovered_parts: List[str] = []
            if isinstance(matching_adv, dict):
                nxt_wp_ov = matching_adv.get("next_waypoint") or {}
                if matching_adv_is_main:
                    if matching_adv.get("all_stages_complete"):
                        cur_st_lbl = "Ready for final confrontation"
                    elif isinstance(nxt_wp_ov, dict) and nxt_wp_ov.get("stage_label"):
                        cur_st_lbl = sanitize_dossier_prose(str(nxt_wp_ov["stage_label"]))
                ov_fact = sanitize_dossier_prose(str(matching_adv.get("reveal") or matching_adv.get("key_clue_lead") or ""))
                if ov_fact:
                    just_uncovered_parts.append(ov_fact)
                ov_kc_lead = sanitize_dossier_prose(str(matching_adv.get("key_clue_lead") or ""))
                if ov_kc_lead and ov_kc_lead not in just_uncovered_parts:
                    just_uncovered_parts.append(ov_kc_lead)
                q_preview_kc = preview_kc_by_qid.get(qid_str) if isinstance(preview_kc_by_qid, dict) else None
                if isinstance(q_preview_kc, dict) and q_preview_kc.get("lead_text"):
                    pk_txt = sanitize_dossier_prose(str(q_preview_kc["lead_text"]))
                    if pk_txt and pk_txt not in just_uncovered_parts:
                        just_uncovered_parts.append(pk_txt)
            opt_deltas_q = [oc for oc in opt_cons if isinstance(oc, dict) and str(oc.get("quest_id") or "") == qid_str]
            opt_delta_tags: List[str] = []
            for oc in opt_deltas_q:
                if int(oc.get("aid_dc_reduction") or 0) > 0:
                    opt_delta_tags.append("confrontation weakened")
                if oc.get("bypass_unlocked"):
                    opt_delta_tags.append("bypass unlocked")
                if oc.get("threat_clock_pushed_back"):
                    opt_delta_tags.append("opposition pressure pushed back")
            open_src_hints: List[str] = []
            if isinstance(cur_st_obj, dict) and not matching_adv_is_main:
                for raw_src in (cur_st_obj.get("clue_sources") or []):
                    if not isinstance(raw_src, dict) or str(raw_src.get("status") or "").lower() != "open":
                        continue
                    hint_txt = str(raw_src.get("approach_hint") or raw_src.get("label") or "").strip()
                    prose_loc = format_venue_display(str(raw_src.get("location") or ""), style="prose")
                    if hint_txt and prose_loc:
                        open_src_hints.append(f"{hint_txt} ({prose_loc})")
                    elif hint_txt:
                        open_src_hints.append(hint_txt)
            leads_part = f" | Open Clue Avenues: {'; '.join(open_src_hints[:3])}" if open_src_hints else ""
            uncov_part = f" | Just Uncovered: {'; '.join(just_uncovered_parts[:2])}" if just_uncovered_parts else ""
            opt_eff_part = f" | Advantage: {'; '.join(dict.fromkeys(opt_delta_tags))}" if opt_delta_tags else ""
            disc_opts = [
                f"{opt['title']} [{str(opt.get('role') or 'aid').upper()}]"
                for opt in (fow.get("optional_objectives") or [])
                if opt.get("status") == "active"
            ]
            opt_part = f" | Optional Routes: {'; '.join(disc_opts[:2])}" if disc_opts else ""
            twist_note = f" | Uncovered Twist: {fow['twist']['summary']}" if (fow.get("twist") or {}).get("is_discovered") else ""
            lines.append(
                f"- {sanitize_dossier_prose(q.get('title', 'Contract'))} "
                f"(Main Stage: {cur_st_lbl}{leads_part}{uncov_part}{opt_eff_part}{opt_part}{twist_note})"
            )
            tc = fow.get("threat_clock")
            if isinstance(tc, dict) and tc.get("enabled"):
                filled = int(tc.get("filled") or 0)
                if tc.get("engaged") and not tc.get("paused") and filled >= 2:
                    hit_seg = 6 if filled >= 6 else (4 if filled >= 4 else 2)
                    th_info = get_threat_threshold_text(hit_seg, lang_val)
                    th_title = sanitize_dossier_prose(re.sub(r"\b\d+/\d+\b", "", str(th_info.get("title") or "")).strip())
                    raw_dir = re.sub(r"^\[[^\]]+\]\s*:?\s*", "", str(th_info.get("directive") or "")).strip()
                    clean_dir = sanitize_dossier_prose(re.sub(r"\b\d+/\d+\b", "", raw_dir).strip())
                    lines.append(
                        f"  [OPPOSITION PRESSURE — {th_title}]: {clean_dir}"
                    )
        else:
            active_titles = [ld["title"] for ld in (fow.get("leads") or []) if ld.get("status") == "active"]
            lead_summary = "; ".join(active_titles[:2]) if active_titles else "Ready for final resolution"
            twist_note = f" | Uncovered Twist: {fow['twist']['summary']}" if (fow.get("twist") or {}).get("is_discovered") else ""
            lines.append(
                f"- {sanitize_dossier_prose(q.get('title', 'Contract'))} ({dos.get('engine')}): {lead_summary}{twist_note}"
            )

    return "\n".join(lines)


format_fow_dossier_for_narrator = build_fog_of_war_quest_prompt_block


def prune_completed_stage_choices(
    choices: List[Dict[str, Any]],
    waypoint_notices: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Prunes choices targeting waypoint stages marked completed in waypoint_notices."""
    if not choices or not waypoint_notices:
        return choices

    completed_stages = set()
    for wn in waypoint_notices:
        if isinstance(wn, dict):
            wq = str(wn.get("quest_id") or "")
            raw_wso = wn.get("sub_obj_id")
            wso = str(raw_wso) if raw_wso is not None else ""
            wst = wn.get("stage_completed") if wn.get("stage_completed") is not None else wn.get("completed_stage_index")
            if wst is not None:
                completed_stages.add((wq, wso, int(wst)))

    if not completed_stages:
        return choices

    pruned = []
    for c in choices:
        if isinstance(c, dict):
            cq = str(c.get("quest_id") or "")
            raw_cso = c.get("sub_obj_id")
            cso = str(raw_cso) if raw_cso is not None else ""
            cst = c.get("stage_index")
            if cst is not None and (cq, cso, int(cst)) in completed_stages:
                continue
        pruned.append(c)
    return pruned

