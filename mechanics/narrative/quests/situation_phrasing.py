"""Lightweight grounded Utility-LLM phrasing overlay for Truth Graph v2 quests.

Belongs here: Fog-of-War prompt construction, `SituationPhrasingPlan` validation
against stat/tag leaks and hidden climax secrets, untouched-only pure hot-swap, and
async orchestration via `await adb(...)` with zero DB locks held across LLM calls.

Does not belong here: structural quest graph compilation (`situation_compiler.py`),
turn resolution (`situation_evaluator.py`), or FastAPI delivery (`api/`).
"""
from __future__ import annotations

import copy
import json
import logging
import re
import time
from typing import Any, Mapping, Sequence

import db
from db import adb
import llm_client
from content import scenario_data
from mechanics.narrative.quests.heat_engine import _is_v2_dossier
from mechanics.narrative.quests.quest_engines import normalize_quest_locale
from mechanics.system.text_bounds import DISPLAY_TITLE_MAX_LEN, truncate_display_text
from models.llm_schemas import SituationPhrasingPlan

log = logging.getLogger(__name__)

_OPEN_STATUSES: frozenset[str] = frozenset({"open", "active"})
_TERMINAL_STATUSES: frozenset[str] = frozenset({
    "completed",
    "done",
    "failed",
    "abandoned",
    "cancelled",
    "expired",
})

_INTERNAL_JSON_TAG_RE: re.Pattern[str] = re.compile(
    r"(?:\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON|AUDITOR_NOTE)\]|(?:ITEM|GEAR|SPELLBOOK)_JSON)",
    re.IGNORECASE,
)
_RAW_STAT_TOKEN_RE: re.Pattern[str] = re.compile(
    r"(?:\b(?:HP|MP|DC|XP)\b"
    r"|(?i:\b(?:hp|mp|dc|xp)\s*[:=#+\-]?\s*\d+\b|\b\d+\s*(?:hp|mp|dc|xp)\b)"
    r"|\b\d+(?:\.\d+)?\s*%"
    r"|\b\d+\s*/\s*\d+\b"
    r"|\{\s*[a-z_]+\s*\})"
)
_GENERIC_TITLE_RE: re.Pattern[str] = re.compile(
    r"^(?:(?:chapter|rozdzia[lł]|bab|kapitel)\s*#?\d+\b|第\s*\d+\s*章|story\s+quest\s*#?\d+\s*:|active\s+objective\b)",
    re.IGNORECASE,
)

_PHRASING_SYSTEM_PROMPT = (
    "You polish player-facing prose phrasing ONLY for an already-compiled quest graph.\n"
    "Rules:\n"
    "1. Preserve every ID exactly as given. Do NOT invent new IDs, locations, NPCs, or twists.\n"
    "2. Do NOT mention internal IDs, HP, MP, DC, XP, percentages, fractions, or JSON tags.\n"
    "3. Keep titles concise (3-8 words), dramatic_question and fallout_hook under 22 words each.\n"
    "4. Write in the requested language code using grounded, evocative, non-spoiler phrasing.\n"
    "5. Output ONLY a single JSON object matching SituationPhrasingPlan: "
    "{title, goal_summary, objectives: {obj_id: str}, anchors: {anchor_id: {label, reveal_fact}}, "
    "alternates: {alt_id: str}, dramatic_question, fallout_hook}."
)


def _is_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _is_generic_title(title: str) -> bool:
    cleaned = str(title or "").strip()
    return len(cleaned) < 4 or bool(_GENERIC_TITLE_RE.search(cleaned))


def _is_item_untouched(item: Mapping[str, Any], *, is_alternate: bool = False, is_anchor: bool = False) -> bool:
    if bool(item.get("touched")):
        return False
    status = str(item.get("status") or "open").strip().lower()
    if status not in _OPEN_STATUSES:
        return False
    if is_alternate and bool(item.get("is_discovered")):
        return False
    if is_anchor and (item.get("claimed_by") or item.get("clue_id") is not None):
        return False
    return True


def _obj_id(obj: Mapping[str, Any]) -> str:
    return str(obj.get("obj_id") or obj.get("objective_id") or "").strip()


def _collect_secret_terms(
    situation_graph: Mapping[str, Any],
    *,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    climax_spec: Mapping[str, Any] | None = None,
    cast_bindings: Mapping[str, Any] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """Return `(id_tokens, loc_names, culprit_names)` that must not appear in phrasing."""
    sg = situation_graph if isinstance(situation_graph, Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    climax_env = climax_spec if isinstance(climax_spec, Mapping) else {}
    nodes = nodes_by_id if isinstance(nodes_by_id, Mapping) else {}

    is_loc_known = bool(climax_sg.get("is_location_known", False))
    is_culprit_known = bool(climax_sg.get("is_culprit_known", False))

    id_tokens: list[str] = []
    loc_names: list[str] = []
    culprit_names: list[str] = []

    def _add(bucket: list[str], val: Any, min_len: int = 2) -> None:
        cleaned = str(val or "").strip()
        if len(cleaned) >= min_len and all(cleaned.lower() != item.lower() for item in bucket):
            bucket.append(cleaned)

    def _add_loc(raw: Any) -> None:
        txt = str(raw or "").strip()
        if not txt:
            return
        _add(loc_names, txt, min_len=3)
        parts = [p.strip() for p in re.split(r"\s*(?:➔|->|✖)\s*", txt) if p.strip()]
        if parts:
            _add(loc_names, parts[-1], min_len=3)

    if not is_loc_known:
        secret_nid = str(climax_sg.get("node_id") or climax_env.get("node_id") or "").strip()
        _add(id_tokens, secret_nid, min_len=3)
        if secret_nid and isinstance(nodes.get(secret_nid), Mapping):
            _add(loc_names, nodes[secret_nid].get("name"), min_len=3)
        for key in ("location_name", "node_label", "location", "target_location"):
            _add_loc(climax_sg.get(key))
            _add_loc(climax_env.get(key))
        for unk in (sg.get("unknowns") or ()):
            if not isinstance(unk, Mapping) or unk.get("resolved"):
                continue
            if str(unk.get("kind") or "") in ("unknown_location", "locked_access"):
                tv = unk.get("truth_value") if isinstance(unk.get("truth_value"), Mapping) else {}
                _add(id_tokens, tv.get("node_id"), min_len=3)
                _add_loc(tv.get("location_display"))

    if not is_culprit_known:
        _add(id_tokens, climax_sg.get("culprit_npc_id"), min_len=3)
        for key in ("culprit_name", "culprit_label", "true_culprit", "target_npc"):
            for src in (climax_sg, climax_env):
                nm = str(src.get(key) or "").strip()
                if nm and nm.lower() not in ("adversary", "unknown", "none"):
                    _add(culprit_names, nm, min_len=2)
        if isinstance(cast_bindings, Mapping):
            cb_target = cast_bindings.get("target")
            if isinstance(cb_target, Mapping):
                cb_nm = str(cb_target.get("name") or "").strip()
                if cb_nm and cb_nm.lower() not in ("adversary", "unknown", "none"):
                    _add(culprit_names, cb_nm, min_len=2)
        for unk in (sg.get("unknowns") or ()):
            if not isinstance(unk, Mapping) or unk.get("resolved"):
                continue
            if str(unk.get("kind") or "") == "unknown_identity":
                tv = unk.get("truth_value") if isinstance(unk.get("truth_value"), Mapping) else {}
                _add(id_tokens, tv.get("npc_id"), min_len=3)
                _add(culprit_names, tv.get("npc_name"), min_len=2)

    id_tokens.sort(key=len, reverse=True)
    loc_names.sort(key=len, reverse=True)
    culprit_names.sort(key=len, reverse=True)
    return id_tokens, loc_names, culprit_names


def _find_text_leak_reason(
    text: str,
    *,
    id_tokens: Sequence[str],
    loc_names: Sequence[str],
    culprit_names: Sequence[str],
) -> str:
    if not text:
        return ""
    if _INTERNAL_JSON_TAG_RE.search(text):
        return "internal_tag_leak"
    if _RAW_STAT_TOKEN_RE.search(text):
        return "stat_leak"
    low = text.lower()
    for tok in id_tokens:
        if tok and tok.lower() in low:
            return f"hidden_id_leak:{tok}"
    for term in (*loc_names, *culprit_names):
        if not term:
            continue
        if _is_cjk(term):
            if term.lower() in low:
                return f"hidden_name_leak:{term}"
        elif re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE):
            return f"hidden_name_leak:{term}"
    return ""


def _scrub_prompt_text(
    text: Any,
    *,
    id_tokens: Sequence[str],
    loc_names: Sequence[str],
    culprit_names: Sequence[str],
) -> str:
    out = str(text or "").strip()
    for tok in id_tokens:
        if tok:
            out = re.compile(re.escape(tok), re.IGNORECASE).sub("", out)
    for term in loc_names:
        if not term:
            continue
        pat = re.compile(re.escape(term), re.IGNORECASE) if _is_cjk(term) else re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        out = pat.sub("an unknown site", out)
    for term in culprit_names:
        if not term:
            continue
        pat = re.compile(re.escape(term), re.IGNORECASE) if _is_cjk(term) else re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        out = pat.sub("the suspect", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def validate_situation_phrasing_plan(
    plan: SituationPhrasingPlan | Mapping[str, Any],
    situation_graph: Mapping[str, Any],
    *,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    climax_spec: Mapping[str, Any] | None = None,
    cast_bindings: Mapping[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Validate phrasing against stat/JSON tag leaks and hidden climax IDs/names."""
    if not isinstance(plan, (SituationPhrasingPlan, Mapping)):
        return False, ["Plan must be a SituationPhrasingPlan or mapping."]
    if not isinstance(situation_graph, Mapping):
        return False, ["situation_graph must be a mapping."]

    parsed = plan if isinstance(plan, SituationPhrasingPlan) else SituationPhrasingPlan.model_validate(dict(plan))
    id_tokens, loc_names, culprit_names = _collect_secret_terms(
        situation_graph,
        nodes_by_id=nodes_by_id,
        climax_spec=climax_spec,
        cast_bindings=cast_bindings,
    )

    errors: list[str] = []

    def _check(field_path: str, value: str) -> None:
        if not value:
            return
        reason = _find_text_leak_reason(
            value,
            id_tokens=id_tokens,
            loc_names=loc_names,
            culprit_names=culprit_names,
        )
        if reason:
            errors.append(f"{field_path}:{reason}")

    _check("title", parsed.title)
    _check("goal_summary", parsed.goal_summary)
    _check("dramatic_question", parsed.dramatic_question)
    _check("fallout_hook", parsed.fallout_hook)
    for oid, txt in parsed.objectives.items():
        _check(f"objectives.{oid}", txt)
    for aid, patch in parsed.anchors.items():
        _check(f"anchors.{aid}.label", str(patch.get("label") or ""))
        _check(f"anchors.{aid}.reveal_fact", str(patch.get("reveal_fact") or ""))
    for alt_id, txt in parsed.alternates.items():
        _check(f"alternates.{alt_id}", txt)

    return len(errors) == 0, errors


def apply_situation_phrasing_to_dossier(
    dossier: Mapping[str, Any],
    plan: SituationPhrasingPlan | Mapping[str, Any],
    *,
    preserve_non_generic_title: bool = False,
) -> dict[str, Any]:
    """Return a deep copy of `dossier` with phrasing applied strictly to untouched open/active items."""
    out = copy.deepcopy(dict(dossier or {}))
    if not _is_v2_dossier(out):
        return out
    if not isinstance(plan, (SituationPhrasingPlan, Mapping)):
        return out

    parsed = plan if isinstance(plan, SituationPhrasingPlan) else SituationPhrasingPlan.model_validate(dict(plan))
    climax = out["climax_spec"]
    sg = climax["situation_graph"]
    engaged = int(out.get("engaged_flag") or 0) != 0
    changed = False

    if not engaged and parsed.title and not _is_generic_title(parsed.title):
        pitch_stub = dict(out.get("pitch_stub") or {})
        existing_title = str(pitch_stub.get("title") or "").strip()
        existing_src = str(pitch_stub.get("title_source") or "").strip().lower()
        keep_existing = bool(
            preserve_non_generic_title
            and existing_title
            and existing_src != "contextual_fallback"
            and not _is_generic_title(existing_title)
        )
        if not keep_existing:
            clean_title = truncate_display_text(parsed.title, DISPLAY_TITLE_MAX_LEN)
            if clean_title and (clean_title != existing_title or existing_src != "situation_phrasing"):
                pitch_stub["title"] = clean_title
                pitch_stub["title_source"] = "situation_phrasing"
                out["pitch_stub"] = pitch_stub
                changed = True

    if not engaged and parsed.goal_summary:
        clean_goal = parsed.goal_summary[:320]
        if clean_goal != str(sg.get("goal_summary") or ""):
            sg["goal_summary"] = clean_goal
            climax["main_objective_text"] = clean_goal[:220]
            climax["label"] = clean_goal[:220]
            changed = True

    if parsed.dramatic_question and (not engaged or not str(climax.get("chapter_dramatic_question") or "").strip()):
        clean_dq = parsed.dramatic_question[:240]
        if clean_dq != str(climax.get("chapter_dramatic_question") or ""):
            climax["chapter_dramatic_question"] = clean_dq
            changed = True

    if parsed.fallout_hook and (not engaged or not str(climax.get("climax_fallout_hook") or "").strip()):
        clean_fh = parsed.fallout_hook[:240]
        if clean_fh != str(climax.get("climax_fallout_hook") or ""):
            climax["climax_fallout_hook"] = clean_fh
            changed = True

    if parsed.objectives:
        objs = list(sg.get("objectives") or [])
        for idx, obj in enumerate(objs):
            if not isinstance(obj, dict) or not _is_item_untouched(obj):
                continue
            oid = _obj_id(obj)
            new_lbl = parsed.objectives.get(oid, "")
            if new_lbl and new_lbl != str(obj.get("label") or ""):
                obj["label"] = new_lbl
                objs[idx] = obj
                changed = True
        sg["objectives"] = objs

    if parsed.anchors:
        ancs = list(sg.get("anchors") or [])
        for idx, anc in enumerate(ancs):
            if not isinstance(anc, dict) or not _is_item_untouched(anc, is_anchor=True):
                continue
            aid = str(anc.get("anchor_id") or "").strip()
            patch = parsed.anchors.get(aid)
            if not patch:
                continue
            new_lbl = str(patch.get("label") or "").strip()
            new_rev = str(patch.get("reveal_fact") or "").strip()
            if new_lbl and new_lbl != str(anc.get("label") or ""):
                anc["label"] = new_lbl
                changed = True
            if new_rev and new_rev != str(anc.get("reveal_fact") or ""):
                anc["reveal_fact"] = new_rev
                changed = True
            ancs[idx] = anc
        sg["anchors"] = ancs

    if parsed.alternates:
        alts = list(sg.get("alternates") or [])
        for idx, alt in enumerate(alts):
            if not isinstance(alt, dict) or not _is_item_untouched(alt, is_alternate=True):
                continue
            alt_id = str(alt.get("alt_id") or "").strip()
            new_lbl = parsed.alternates.get(alt_id, "")
            if new_lbl and new_lbl != str(alt.get("label") or ""):
                alt["label"] = new_lbl
                alts[idx] = alt
                changed = True
        sg["alternates"] = alts

    if changed:
        sg["phrasing_source"] = "llm_phrasing"
        climax["situation_graph"] = sg
        climax["chapter_plan_applied"] = True
        out["climax_spec"] = climax

    return out


def persist_situation_phrasing_plan_sync(
    session_id: int,
    quest_id: str,
    plan: SituationPhrasingPlan | Mapping[str, Any],
    *,
    preserve_non_generic_title: bool = False,
    conn: Any = None,
) -> dict[str, Any] | None:
    """Re-read a live v2 dossier inside a `db.UnitOfWork()` and hot-swap untouched phrasing."""
    sid = int(session_id or 0)
    qid = str(quest_id or "").strip()
    if sid <= 0 or not qid:
        return None
    if conn is None:
        with db.UnitOfWork() as uow_conn:
            return persist_situation_phrasing_plan_sync(
                sid,
                qid,
                plan,
                preserve_non_generic_title=preserve_non_generic_title,
                conn=uow_conn,
            )

    s_row = conn.execute("SELECT status FROM sessions WHERE id = ?", (sid,)).fetchone()
    if not s_row or str(s_row["status"] or "active").strip().lower() != "active":
        return None

    fresh_dos = db.get_quest_dossier(sid, qid, conn=conn)
    if not fresh_dos or not _is_v2_dossier(fresh_dos):
        return None

    q_row = None
    if str(fresh_dos.get("status_stage") or "").strip().lower() != "prewarmed":
        q_row = conn.execute(
            "SELECT title, objective, status FROM quests WHERE session_id = ? AND quest_id = ?",
            (sid, qid),
        ).fetchone()
        if q_row is not None and str(q_row["status"] or "").strip().lower() != "active":
            return None

    prev_climax = copy.deepcopy(dict(fresh_dos.get("climax_spec") or {}))
    prev_stub = copy.deepcopy(dict(fresh_dos.get("pitch_stub") or {}))
    updated = apply_situation_phrasing_to_dossier(
        fresh_dos,
        plan,
        preserve_non_generic_title=preserve_non_generic_title,
    )
    new_climax = updated.get("climax_spec") or {}
    new_stub = updated.get("pitch_stub") or {}
    if new_climax == prev_climax and new_stub == prev_stub:
        return fresh_dos

    engaged = int(fresh_dos.get("engaged_flag") or 0) != 0
    if not engaged and q_row is not None:
        new_title = str(new_stub.get("title") or "").strip() if new_stub != prev_stub else ""
        old_title = str(q_row["title"] or "").strip()
        new_goal = str((new_climax.get("situation_graph") or {}).get("goal_summary") or "").strip()
        old_goal = str(q_row["objective"] or "").strip()
        title_to_set = new_title if (new_title and new_title != old_title) else ""
        goal_to_set = new_goal[:220] if (new_goal and new_goal[:220] != old_goal) else ""
        if title_to_set and goal_to_set:
            conn.execute(
                "UPDATE quests SET title = ?, objective = ?, updated_at = ? WHERE session_id = ? AND quest_id = ?",
                (title_to_set, goal_to_set, time.time(), sid, qid),
            )
        elif title_to_set:
            conn.execute(
                "UPDATE quests SET title = ?, updated_at = ? WHERE session_id = ? AND quest_id = ?",
                (title_to_set, time.time(), sid, qid),
            )
        elif goal_to_set:
            conn.execute(
                "UPDATE quests SET objective = ?, updated_at = ? WHERE session_id = ? AND quest_id = ?",
                (goal_to_set, time.time(), sid, qid),
            )

    if engaged and new_climax != prev_climax:
        eff_turn = int(db.get_effective_session_turn(sid, conn=conn) or 0)
        db.append_dossier_state_event(sid, qid, eff_turn, "climax_spec", prev_climax, new_climax, conn=conn)

    upsert_kwargs: dict[str, Any] = {
        "climax_spec": new_climax,
        "is_baseline_enrichment": not engaged,
        "sync_projection": True,
        "conn": conn,
    }
    if new_stub != prev_stub:
        upsert_kwargs["pitch_stub"] = new_stub
    return db.upsert_quest_dossier(sid, qid, **upsert_kwargs)


def _build_phrasing_snapshot_sync(
    session_id: int,
    quest_id: str,
    dossier: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    with db.ReadUnitOfWork():
        sess = db.get_session_meta(session_id) or {}
        if str(sess.get("status") or "active").strip().lower() != "active":
            return None
        dos = dict(dossier) if isinstance(dossier, Mapping) else db.get_quest_dossier(session_id, quest_id)
        if not dos or not _is_v2_dossier(dos):
            return None
        climax = dos.get("climax_spec") or {}
        sg = climax.get("situation_graph") or {}
        tier = str(sg.get("tier") or "").strip().lower()
        if tier == "micro":
            return None
        if str(sg.get("status") or "active").strip().lower() in _TERMINAL_STATUSES:
            return None
        if climax.get("chapter_plan_applied") or str(sg.get("phrasing_source") or "") == "llm_phrasing":
            return None

        quest = db.get_quest_by_id(session_id, quest_id) or {}
        all_nodes = db.get_session_world_nodes(session_id) or []
        nodes_by_id = {
            str(n.get("node_id") or "").strip(): n
            for n in all_nodes
            if isinstance(n, Mapping) and n.get("node_id")
        }

        untouched_objs = [
            o for o in (sg.get("objectives") or [])
            if isinstance(o, Mapping) and _is_item_untouched(o) and _obj_id(o)
        ]
        untouched_ancs = [
            a for a in (sg.get("anchors") or [])
            if isinstance(a, Mapping) and _is_item_untouched(a, is_anchor=True) and str(a.get("anchor_id") or "").strip()
        ]
        untouched_alts = [
            a for a in (sg.get("alternates") or [])
            if isinstance(a, Mapping) and _is_item_untouched(a, is_alternate=True) and str(a.get("alt_id") or "").strip()
        ]
        if not untouched_objs and not untouched_ancs and not untouched_alts and int(dos.get("engaged_flag") or 0) != 0:
            return None

        cast_bindings = dos.get("cast_bindings") if isinstance(dos.get("cast_bindings"), Mapping) else {}
        id_tokens, loc_names, culprit_names = _collect_secret_terms(
            sg,
            nodes_by_id=nodes_by_id,
            climax_spec=climax,
            cast_bindings=cast_bindings,
        )
        climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        secret_nid = str(climax_sg.get("node_id") or climax.get("node_id") or "").strip() if not climax_sg.get("is_location_known") else ""
        secret_npc_id = str(climax_sg.get("culprit_npc_id") or "").strip() if not climax_sg.get("is_culprit_known") else ""

        def _sc(val: Any) -> str:
            return _scrub_prompt_text(val, id_tokens=id_tokens, loc_names=loc_names, culprit_names=culprit_names)

        payload_objs = [
            {"obj_id": _obj_id(o), "kind": str(o.get("kind") or "investigate"), "label": _sc(o.get("label"))}
            for o in untouched_objs
        ]
        payload_ancs = []
        for anc in untouched_ancs:
            anc_nid = str(anc.get("node_id") or "").strip()
            venue_name = ""
            if anc_nid and anc_nid != secret_nid and isinstance(nodes_by_id.get(anc_nid), Mapping):
                venue_name = _sc(nodes_by_id[anc_nid].get("name"))
            npc_name = ""
            if not (secret_npc_id and str(anc.get("npc_id") or "").strip() == secret_npc_id):
                npc_name = _sc(anc.get("npc_name"))
            payload_ancs.append({
                "anchor_id": str(anc.get("anchor_id") or "").strip(),
                "fact_type": str(anc.get("fact_type") or ""),
                "label": _sc(anc.get("label")),
                "reveal_fact": _sc(anc.get("reveal_fact")),
                "venue_name": venue_name,
                "npc_name": npc_name,
            })
        payload_alts = [
            {
                "alt_id": str(a.get("alt_id") or "").strip(),
                "tier": str(a.get("tier") or "tactical"),
                "method": str(a.get("method") or ""),
                "label": _sc(a.get("label")),
            }
            for a in untouched_alts
        ]

        scen_key = str(sess.get("scenario") or "fantasy")
        lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
        econ = dos.get("contract_economy") if isinstance(dos.get("contract_economy"), Mapping) else {}
        is_nsfw = bool(econ.get("uses_nsfw_routing") or scenario_data.uses_nsfw_model(scen_key))

        return {
            "dossier": dos,
            "sg": sg,
            "climax_spec": climax,
            "cast_bindings": cast_bindings,
            "nodes_by_id": nodes_by_id,
            "is_nsfw": is_nsfw,
            "user_prompt": json.dumps(
                {
                    "language": lang,
                    "scenario": scen_key,
                    "tier": tier,
                    "engine": str(sg.get("engine") or dos.get("engine") or ""),
                    "current_title": _sc(quest.get("title") or (dos.get("pitch_stub") or {}).get("title") or ""),
                    "goal_summary": _sc(sg.get("goal_summary") or quest.get("objective") or ""),
                    "objectives": payload_objs,
                    "anchors": payload_ancs,
                    "alternates": payload_alts,
                },
                ensure_ascii=False,
            ),
        }


async def _generate_validated_situation_phrasing_plan(
    session_id: int,
    quest_id: str,
    *,
    timeout_seconds: float = 18.0,
    dossier: Mapping[str, Any] | None = None,
) -> tuple[SituationPhrasingPlan | None, dict[str, Any] | None]:
    """Build a safe phrasing snapshot, call utility LLM outside locks, and validate output."""
    sid = int(session_id or 0)
    qid = str(quest_id or "").strip()
    if sid <= 0 or not qid:
        return None, None

    snap = await adb(_build_phrasing_snapshot_sync, sid, qid, dossier)
    if not snap:
        return None, None

    try:
        raw_res = await llm_client.call_llm_json(
            _PHRASING_SYSTEM_PROMPT,
            snap["user_prompt"],
            temperature=0.4,
            max_tokens=700,
            retries=0,
            is_nsfw=bool(snap["is_nsfw"]),
            use_utility=True,
            suppress_cot=True,
            timeout=timeout_seconds,
            response_model=None,
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.debug("SituationPhrasingPlan utility LLM skipped (%s/%s): %s", sid, qid, exc)
        return None, snap["dossier"]

    if not isinstance(raw_res, Mapping):
        return None, snap["dossier"]

    try:
        plan = SituationPhrasingPlan.model_validate(dict(raw_res))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.debug("SituationPhrasingPlan parse failed (%s/%s): %s", sid, qid, exc)
        return None, snap["dossier"]

    ok, reasons = validate_situation_phrasing_plan(
        plan,
        snap["sg"],
        nodes_by_id=snap["nodes_by_id"],
        climax_spec=snap["climax_spec"],
        cast_bindings=snap.get("cast_bindings"),
    )
    if not ok:
        log.warning("SituationPhrasingPlan rejected (%s/%s): %s", sid, qid, reasons)
        return None, snap["dossier"]

    return plan, snap["dossier"]


async def generate_and_apply_situation_phrasing(session_id: int, quest_id: str) -> dict[str, Any] | None:
    """Generate and apply grounded Utility-LLM phrasing for a non-micro Truth Graph v2 dossier."""
    plan, _dos = await _generate_validated_situation_phrasing_plan(session_id, quest_id)
    if plan is None:
        return None
    return await adb(persist_situation_phrasing_plan_sync, session_id, quest_id, plan)


__all__ = [
    "apply_situation_phrasing_to_dossier",
    "generate_and_apply_situation_phrasing",
    "persist_situation_phrasing_plan_sync",
    "validate_situation_phrasing_plan",
]
