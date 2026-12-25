"""Layer-2 Prologue predicates and gating helpers (initial slice; full compiler added in Task 5).

Belongs here: pure read-only predicates distinguishing Prologue quests and Prologue Bounty Board locking.
Does not belong here: SQLite queries (`db/`), FastAPI routes (`api/`), or LLM calls (`llm_client/`).
"""
from __future__ import annotations

import json
from typing import Any, Mapping


def _extract_session_extra(session: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return extra
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, Mapping):
                return parsed
        except (TypeError, ValueError):
            return {}
    return {}


def _get_session_attr(session: Mapping[str, Any] | None, key: str, default: Any = None) -> Any:
    if not isinstance(session, Mapping):
        return default
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = _extract_session_extra(session)
    if key in extra and extra.get(key) is not None:
        return extra.get(key)
    return default


def is_prologue_quest(quest_or_dossier: Mapping[str, Any] | None) -> bool:
    """Return True when a quest row or dossier dict represents a Prologue quest."""
    if not isinstance(quest_or_dossier, Mapping):
        return False
    if str(quest_or_dossier.get("family_tier") or "").strip().lower() == "prologue":
        return True
    climax_spec = quest_or_dossier.get("climax_spec")
    if isinstance(climax_spec, Mapping) and bool(climax_spec.get("is_prologue")):
        return True
    qid = str(quest_or_dossier.get("quest_id") or "").strip().upper()
    return qid.startswith("SQ-PRO-")


def is_bounty_board_locked_for_prologue(session: Mapping[str, Any] | None) -> bool:
    """Return True during the Prologue or the Prologue-to-Chapter-1 Aftermath bridge."""
    if not isinstance(session, Mapping):
        return False
    phase = str(_get_session_attr(session, "campaign_phase", "") or "").strip().lower()
    if phase == "prologue":
        return True
    if phase == "chapter_aftermath":
        bridge = _get_session_attr(session, "chapter_bridge")
        if isinstance(bridge, Mapping) and bool(bridge.get("is_from_prologue")):
            return True
    return False
