"""Bounded utility-LLM judge for creative freeform actions on Truth Graph v2 quests.

Belongs here: prompt construction without hidden climax secrets, `llm_client` utility
call (`use_utility=True, suppress_cot=True`), strict Python guardrails (failure/lock
short-circuits, item-teleportation rejection, hidden secret & stat/tag leak rejection,
ID validation against actual objectives/alternates), and transactional verdict
application via `adjust_quest_heat()`.

Does not belong here: deterministic rule matching (`situation_evaluator.py`) or
FastAPI route handlers (`api/`).
"""
from __future__ import annotations

import copy
import json
import logging
import re
from typing import Any, Mapping, Sequence

import db
from db import adb
import llm_client
from game_engine.quests.quest_agency import _collect_v2_secret_terms
from mechanics.narrative.quests.heat_engine import _is_v2_dossier, adjust_quest_heat
from mechanics.narrative.quests.situation_evaluator import (
    _FINISHED_OBJ_STATUSES,
    _TERMINAL_STATUSES,
    _obj_id,
    _persist_dossier_and_sync,
    _recompute_unknowns_and_climax,
)
from mechanics.system.input_sanitizer import fence_player_action
from models.llm_schemas import CustomQuestResolutionJudge

log = logging.getLogger(__name__)

_JUDGE_TIMEOUT_SECONDS = 15.0

_JUDGE_SYSTEM_PROMPT = (
    "You evaluate whether a player's succeeded creative freeform action plausibly solves "
    "an open quest objective, bypasses an obstacle, discovers an unrevealed alternate approach, "
    "or reveals a grounded non-spoiler lead.\n"
    "Rules:\n"
    "1. NEVER grant, conjure, spawn, or teleport items.\n"
    "2. NEVER invent objective or alternate IDs; use ONLY exact IDs listed in the prompt.\n"
    "3. NEVER reveal hidden culprits, hidden climax locations, internal node IDs, or game stats (HP, MP, DC, JSON tags).\n"
    "4. Return plausible=false and resolution_kind='none' if the action is unrelated, physically impossible, or lacks grounding.\n"
    "5. Output ONLY a single JSON object matching the CustomQuestResolutionJudge schema."
)

_FORBIDDEN_GRANT_KEYS: frozenset[str] = frozenset({
    "items_granted",
    "granted_items",
    "teleported_items",
    "spawn_item",
    "spawn_items",
    "add_item",
    "add_items",
    "added_items",
    "give_item",
    "inventory_delta",
    "item_teleport",
    "teleport_item",
    "rewards",
})

_ITEM_TELEPORT_RE: re.Pattern[str] = re.compile(
    r"(?:"
    r"\bteleport(?:s|ed|ing)?\b"
    r"|\bmaterialize[sd]?\b"
    r"|\bpull(?:s|ed|ing)?\b[^.]{0,40}\bout of thin air\b"
    r"|\bconjure[sd]?\b[^.]{0,40}\b(?:key|item|ledger|relic|artifact|evidence|card|badge|pass|scroll|weapon)\b"
    r"|\bsummon(?:s|ed|ing)?\b[^.]{0,30}\b(?:key|item|ledger|relic|artifact|evidence|card|badge|pass|scroll|weapon)\b"
    r"|\breach(?:es|ed|ing)?\s+(?:straight\s+)?(?:into|through)\s+(?:the\s+)?(?:sealed|locked)\s+(?:vault|safe|chest|room|door)\b"
    r")",
    re.IGNORECASE,
)

_INTERNAL_JSON_TAG_RE: re.Pattern[str] = re.compile(
    r"(?:\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|AUDITOR_NOTE)\]|(?:ITEM|GEAR|SPELLBOOK)_JSON)",
    re.IGNORECASE,
)

_RAW_STAT_TOKEN_RE: re.Pattern[str] = re.compile(
    r"(?:\b(?:HP|MP|DC)\b|(?i:\bdc\s*\d+\b|\b\d+\s*(?:hp|mp)\b)|\b\d+\s*%)"
)

_BLOCKED_OBJ_STATUSES: frozenset[str] = _FINISHED_OBJ_STATUSES | frozenset({"hidden", "locked"})
_BLOCKED_ALT_STATUSES: frozenset[str] = _FINISHED_OBJ_STATUSES | frozenset({"locked", "burned", "failed"})


def _reject(reason: str) -> dict[str, Any]:
    return {
        "accepted": False,
        "plausible": False,
        "resolution_kind": "none",
        "resolved_objective_id": "",
        "discovered_alternate_id": "",
        "revealed_lead_summary": "",
        "reasoning": str(reason or "").strip(),
        "heat_delta": 0,
        "items_granted": [],
    }


def _collect_judge_secret_terms(
    dossier: Mapping[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[bool, bool, str, str, list[str], list[str], list[str]]:
    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}

    is_loc_known, is_culprit_known, secret_nid, secret_npc_id, id_tokens, loc_names, culprit_names = (
        _collect_v2_secret_terms(dossier, nodes_by_id or {})
    )

    def _add(bucket: list[str], value: Any, min_len: int = 2) -> None:
        cleaned = str(value or "").strip()
        if len(cleaned) >= min_len and all(cleaned.lower() != x.lower() for x in bucket):
            bucket.append(cleaned)

    if not is_loc_known:
        for extra_loc in (
            climax.get("location_name"),
            climax.get("node_label"),
            climax_sg.get("location_name"),
            climax_sg.get("node_label"),
            climax_sg.get("label"),
        ):
            _add(loc_names, extra_loc, min_len=3)
    if not is_culprit_known:
        for extra_culp in (
            climax.get("culprit_name"),
            climax_sg.get("culprit_name"),
            climax_sg.get("culprit_label"),
        ):
            _add(culprit_names, extra_culp, min_len=2)
    return is_loc_known, is_culprit_known, secret_nid, secret_npc_id, id_tokens, loc_names, culprit_names


def _contains_secret_or_stat_leak(
    text: str,
    *,
    id_tokens: Sequence[str],
    loc_names: Sequence[str],
    culprit_names: Sequence[str],
) -> str:
    """Return a non-empty leak reason if `text` exposes hidden quest truths or stat/JSON tags."""
    if not text:
        return ""
    if _INTERNAL_JSON_TAG_RE.search(text):
        return "internal_tag_leak"
    if _RAW_STAT_TOKEN_RE.search(text):
        return "stat_leak"
    low = text.lower()
    for tok in id_tokens:
        if tok and tok.lower() in low:
            return "hidden_id_leak"
    for term in (*loc_names, *culprit_names):
        if not term:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in term):
            if term.lower() in low:
                return "hidden_truth_leak"
        elif re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE):
            return "hidden_truth_leak"
    return ""


def _has_forbidden_grant_payload(raw_res: Any) -> bool:
    sources: list[Mapping[str, Any]] = []
    if isinstance(raw_res, Mapping):
        sources.append(raw_res)
    extras = getattr(raw_res, "model_extra", None)
    if isinstance(extras, Mapping):
        sources.append(extras)
    for src in sources:
        for key in _FORBIDDEN_GRANT_KEYS:
            val = src.get(key)
            if val:
                return True
    return False


def _build_safe_judge_prompt(
    sg: Mapping[str, Any],
    *,
    action_text: str,
    current_node_id: str,
    present_npc_ids: Sequence[str],
) -> str:
    """Build a Fog-of-War safe judge prompt containing zero hidden climax IDs/names."""
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    climax_unlocked = bool(climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known"))
    climax_obj_id = str(climax_sg.get("objective_id") or "").strip()

    open_objectives = []
    for obj in (sg.get("objectives") or []):
        if not isinstance(obj, Mapping):
            continue
        oid = _obj_id(obj)
        status = str(obj.get("status") or "active").strip().lower()
        if status in _BLOCKED_OBJ_STATUSES:
            continue
        if climax_obj_id and oid == climax_obj_id and not climax_unlocked:
            continue
        open_objectives.append({
            "objective_id": oid,
            "kind": str(obj.get("kind") or "investigate"),
            "label": str(obj.get("label") or "")[:160],
        })

    undiscovered_alternates = []
    for alt in (sg.get("alternates") or []):
        if not isinstance(alt, Mapping):
            continue
        if alt.get("is_discovered"):
            continue
        status = str(alt.get("status") or "active").strip().lower()
        if status in _BLOCKED_ALT_STATUSES:
            continue
        undiscovered_alternates.append({
            "alt_id": str(alt.get("alt_id") or ""),
            "target_objective_id": str(alt.get("target_objective_id") or ""),
            "method": str(alt.get("method") or ""),
            "label": str(alt.get("label") or "")[:160],
        })

    npc_list = [str(n).strip() for n in (present_npc_ids or ()) if str(n or "").strip()][:12]
    payload = {
        "current_node_id": str(current_node_id or "").strip(),
        "present_npc_ids": npc_list,
        "open_objectives": open_objectives,
        "undiscovered_alternates": undiscovered_alternates,
    }
    return (
        f"Context:\n{json.dumps(payload, ensure_ascii=True)}\n\n"
        f"Player action (already succeeded):\n{fence_player_action(action_text, max_len=400)}\n\n"
        "Respond with JSON: plausible, resolution_kind, resolved_objective_id, "
        "discovered_alternate_id, revealed_lead_summary, reasoning."
    )


async def evaluate_custom_quest_action(
    session_id: int,
    dossier: Mapping[str, Any],
    *,
    action_text: str,
    current_node_id: str,
    present_npc_ids: Sequence[str],
    is_success: bool,
    physical_lock_blocked: bool = False,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate a succeeded freeform custom action against a Truth Graph v2 dossier.

    Pure evaluation (zero SQLite writes) so it is safe to run across threads from
    `run_coroutine_threadsafe` without deadlocking an active savepoint. Transactional
    persistence is handled by `apply_custom_judge_verdict()`.
    """
    if not is_success:
        return _reject("action_failed")
    if physical_lock_blocked:
        return _reject("physical_lock_blocked")
    cleaned_action = str(action_text or "").strip()
    if not cleaned_action:
        return _reject("empty_action")
    if not _is_v2_dossier(dossier):
        return _reject("not_v2_dossier")
    if _ITEM_TELEPORT_RE.search(cleaned_action):
        return _reject("item_teleport_rejected")

    climax = dossier.get("climax_spec") if isinstance(dossier.get("climax_spec"), Mapping) else {}
    sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), Mapping) else {}
    if str(sg.get("status") or "active").strip().lower() in _TERMINAL_STATUSES:
        return _reject("quest_not_active")

    sid = int(session_id or 0)
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    raw_loc_known = bool(climax_sg.get("is_location_known", False))
    resolved_nodes: dict[str, Mapping[str, Any]] = {}
    if nodes_by_id is not None:
        resolved_nodes = {
            str(k).strip(): v
            for k, v in nodes_by_id.items()
            if str(k or "").strip() and isinstance(v, Mapping)
        }
    elif sid > 0 and not raw_loc_known:
        try:
            for row in (await adb(db.get_session_world_nodes, sid) or []):
                if isinstance(row, Mapping) and row.get("node_id"):
                    resolved_nodes[str(row["node_id"]).strip()] = row
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as exc:
            log.debug("world_nodes lookup skipped in situation_judge: %s", exc)

    is_loc_known, is_culprit_known, _secret_nid, _secret_npc_id, id_tokens, loc_names, culprit_names = (
        _collect_judge_secret_terms(dossier, resolved_nodes)
    )
    climax_obj_id = str(climax_sg.get("objective_id") or "").strip()
    climax_unlocked = bool(is_loc_known and is_culprit_known)

    user_prompt = _build_safe_judge_prompt(
        sg,
        action_text=cleaned_action,
        current_node_id=current_node_id,
        present_npc_ids=present_npc_ids,
    )

    try:
        raw_res = await llm_client.call_llm_json(
            _JUDGE_SYSTEM_PROMPT,
            user_prompt,
            temperature=0.1,
            max_tokens=300,
            retries=0,
            use_utility=True,
            suppress_cot=True,
            timeout=_JUDGE_TIMEOUT_SECONDS,
            response_model=None,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.warning("Custom quest judge utility LLM failed: %s", exc)
        return _reject("llm_unavailable")

    if _has_forbidden_grant_payload(raw_res):
        return _reject("item_teleport_rejected")

    try:
        judge = raw_res if isinstance(raw_res, CustomQuestResolutionJudge) else CustomQuestResolutionJudge.model_validate(raw_res)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return _reject("invalid_verdict")

    if not judge.plausible or judge.resolution_kind == "none":
        return _reject(judge.reasoning or "not_plausible")

    if _ITEM_TELEPORT_RE.search(judge.revealed_lead_summary) or _ITEM_TELEPORT_RE.search(judge.reasoning):
        return _reject("item_teleport_rejected")

    summary_leak = _contains_secret_or_stat_leak(
        judge.revealed_lead_summary,
        id_tokens=id_tokens,
        loc_names=loc_names,
        culprit_names=culprit_names,
    )
    if summary_leak:
        return _reject(summary_leak)

    objs_by_id: dict[str, Mapping[str, Any]] = {
        _obj_id(o): o
        for o in (sg.get("objectives") or [])
        if isinstance(o, Mapping) and _obj_id(o)
    }
    alts_by_id: dict[str, Mapping[str, Any]] = {
        str(a.get("alt_id") or "").strip(): a
        for a in (sg.get("alternates") or [])
        if isinstance(a, Mapping) and str(a.get("alt_id") or "").strip()
    }

    kind = judge.resolution_kind
    resolved_obj_id = ""
    discovered_alt_id = ""
    revealed_summary = ""
    heat_delta = 0

    if kind in ("tactical_solve", "strategic_bypass"):
        cand_oid = judge.resolved_objective_id
        target_obj = objs_by_id.get(cand_oid)
        if target_obj is None:
            return _reject("unknown_objective_id")
        if str(target_obj.get("status") or "active").strip().lower() in _BLOCKED_OBJ_STATUSES:
            return _reject("objective_not_open")
        if climax_obj_id and cand_oid == climax_obj_id and not climax_unlocked:
            return _reject("hidden_climax_objective")
        resolved_obj_id = cand_oid
        heat_delta = -1
    elif kind == "discover_alternate":
        cand_aid = judge.discovered_alternate_id
        target_alt = alts_by_id.get(cand_aid)
        if target_alt is None:
            return _reject("unknown_alternate_id")
        if target_alt.get("is_discovered"):
            return _reject("alternate_already_discovered")
        if str(target_alt.get("status") or "active").strip().lower() in _BLOCKED_ALT_STATUSES:
            return _reject("alternate_not_active")
        discovered_alt_id = cand_aid
    elif kind == "reveal_lead":
        if not judge.revealed_lead_summary:
            return _reject("empty_lead_summary")
        revealed_summary = judge.revealed_lead_summary

    return {
        "accepted": True,
        "plausible": True,
        "resolution_kind": kind,
        "resolved_objective_id": resolved_obj_id,
        "discovered_alternate_id": discovered_alt_id,
        "revealed_lead_summary": revealed_summary,
        "reasoning": judge.reasoning,
        "heat_delta": heat_delta,
        "items_granted": [],
    }


def apply_custom_judge_verdict(
    session_id: int,
    dossier: Mapping[str, Any],
    verdict: Mapping[str, Any],
    *,
    current_node_id: str = "",
    chapter: int = 1,
    turn_number: int = 0,
    conn: Any = None,
) -> dict[str, Any]:
    """Apply an accepted judge verdict inside the caller's UoW/savepoint and adjust Heat."""
    if not isinstance(verdict, Mapping) or not verdict.get("accepted"):
        return {"applied": False, "heat_applied": 0}
    sid = int(session_id or 0)
    qid = str((dossier or {}).get("quest_id") or "").strip()
    if sid <= 0 or not qid or not _is_v2_dossier(dossier):
        return {"applied": False, "heat_applied": 0}

    live_dos = db.get_quest_dossier(sid, qid, conn=conn) or dossier
    prev_climax = copy.deepcopy(dict(live_dos.get("climax_spec") or {}))
    climax = copy.deepcopy(prev_climax)
    sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))
    if str(sg.get("status") or "active").strip().lower() in _TERMINAL_STATUSES:
        return {"applied": False, "heat_applied": 0}

    kind = str(verdict.get("resolution_kind") or "none").strip().lower()
    mutated = False
    directive = ""

    if kind in ("tactical_solve", "strategic_bypass"):
        oid = str(verdict.get("resolved_objective_id") or "").strip()
        objs = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
        for idx, obj in enumerate(objs):
            if _obj_id(obj) != oid:
                continue
            if str(obj.get("status") or "active").strip().lower() in _BLOCKED_OBJ_STATUSES:
                break
            obj["status"] = "bypassed" if kind == "strategic_bypass" else "completed"
            obj["touched"] = True
            obj["resolved_via"] = "custom_judge"
            objs[idx] = obj
            sg["objectives"] = objs
            res_unks = {str(u) for u in (obj.get("resolves_unknown_ids") or ()) if str(u or "").strip()}
            if res_unks:
                _recompute_unknowns_and_climax(sg, climax, resolved_unknown_ids=res_unks, resolved_by=f"custom_judge:{oid}")
            mutated = True
            directive = f"Creative solution succeeded on '{str(obj.get('label') or 'the objective')}', catching the opposition off guard."
            break
    elif kind == "discover_alternate":
        aid = str(verdict.get("discovered_alternate_id") or "").strip()
        alts = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
        for idx, alt in enumerate(alts):
            if str(alt.get("alt_id") or "").strip() != aid:
                continue
            if alt.get("is_discovered") or str(alt.get("status") or "active").strip().lower() in _BLOCKED_ALT_STATUSES:
                break
            alt["is_discovered"] = True
            alt["discovered_via"] = "custom_judge"
            alts[idx] = alt
            sg["alternates"] = alts
            mutated = True
            directive = f"Creative action uncovered a new approach: {str(alt.get('label') or 'alternate lead')}."
            break
    elif kind == "reveal_lead":
        summary = str(verdict.get("revealed_lead_summary") or "").strip()
        if summary:
            db.add_session_clue(
                session_id=sid,
                title=summary[:60],
                lead_text=summary,
                category="physical",
                source_location=str(current_node_id or ""),
                linked_npc="",
                quest_id=qid,
                chapter=max(1, int(chapter or 1)),
                conn=conn,
            )
            mutated = True
            directive = f"Creative action revealed a lead: {summary}"

    if not mutated:
        return {"applied": False, "heat_applied": 0}

    if kind in ("tactical_solve", "strategic_bypass", "discover_alternate"):
        climax["situation_graph"] = sg
        _persist_dossier_and_sync(
            sid,
            qid,
            live_dos,
            prev_climax=prev_climax,
            climax=climax,
            engaged=True,
            turn_number=turn_number,
            conn=conn,
        )

    heat_applied = 0
    heat_delta = int(verdict.get("heat_delta") or 0)
    if heat_delta < 0 and kind in ("tactical_solve", "strategic_bypass"):
        heat_res = adjust_quest_heat(
            sid,
            qid,
            heat_delta,
            reason="custom_creative_solve",
            turn_number=turn_number,
            conn=conn,
        )
        heat_applied = int(heat_res.get("delta") or 0)

    return {"applied": True, "heat_applied": heat_applied, "directive": directive}


__all__ = [
    "apply_custom_judge_verdict",
    "evaluate_custom_quest_action",
]
