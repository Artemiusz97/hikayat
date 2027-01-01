"""Pure Layer-2 deterministic 2-Stage Entity Pact Taboo breach detector.

Belongs here: inspecting concrete turn actions, combat outcomes, and flaked commitments
against active contracts' `taboo_id` rules without LLM hallucination or DB writes.
Does not belong here: SQLite mutations (`db/`), FastAPI (`api/`), or TurnService loops.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping

_SMASH_MIRROR_RE = re.compile(r"\b(?:smash|shatter|break|crack|punch)\b[^.!?;]*\bmirror\b", re.IGNORECASE)
_DISARM_SURRENDER_RE = re.compile(r"\b(?:surrender|hand over|drop|yield)\b[^.!?;]*\b(?:gun|firearm|weapon|rifle|pistol)\b", re.IGNORECASE)
_GROVEL_BEG_RE = re.compile(r"\b(?:beg|grovel|plead on (?:my|your) knees|apologize submissively)\b", re.IGNORECASE)
_BURN_BOOKS_RE = re.compile(r"\b(?:burn|torch|incinerate)\b[^.!?;]*\b(?:book|scroll|library|archive|tome)\b", re.IGNORECASE)
_MEDICAL_SCAN_RE = re.compile(r"\b(?:submit|volunteer|consent)\b[^.!?;]*\b(?:containment|quarantine|full[- ]body)\s+scan\b", re.IGNORECASE)
_POLICE_DISPATCH_RE = re.compile(r"\b(?:call|dial|alert)\b[^.!?;]*\b(?:police|911|dispatch|precinct)\b", re.IGNORECASE)
_FIRE_ITEM_RE = re.compile(
    r"\b(?:light|ignite|kindle|set|spark|burn|toss|throw|hurl|start|fuel)\b[^.!?;]*\b(?:bonfire|molotov|firebomb|incendiary|torch|fire)\b|\bcommit\s+arson\b|\barson\b",
    re.IGNORECASE,
)
_PASSIVE_FIRE_RE = re.compile(r"\b(?:inspect|examine|look\s+at|check|carry|hold|extinguish|douse|snuff|put\s+out|unlit|cold)\b", re.IGNORECASE)
_FALSIFY_EVIDENCE_RE = re.compile(r"\b(?:destroy|burn|fabricate|falsify|erase)\b[^.!?;]*\b(?:clue|evidence|case file)\b", re.IGNORECASE)
_REFUSE_TRIAGE_RE = re.compile(r"\b(?:refuse|ignore|abandon)\b[^.!?;]*\b(?:triage|first aid|wound|healing|ichor)\b", re.IGNORECASE)
_NEGATION_PREFIX_RE = re.compile(
    r"\b(?:do\s+not|don't|does\s+not|doesn't|did\s+not|didn't|never|not|refuse(?:\s+to)?|refusing(?:\s+to)?|decline(?:\s+to)?|declining(?:\s+to)?|avoid|avoiding|won't|will\s+not|cannot|can't|stop|prevent)\b",
    re.IGNORECASE,
)
_NEGATE_REFUSAL_RE = re.compile(
    r"\b(?:do\s+not|don't|never|won't|will\s+not|refuse\s+to)\s+(?:refuse|ignore|abandon)\b",
    re.IGNORECASE,
)


def _action_succeeded(action: Any) -> bool:
    if not isinstance(action, Mapping):
        return True
    if action.get("success") is False:
        return False
    chk = action.get("check")
    if isinstance(chk, Mapping):
        if chk.get("succeeded") is False or chk.get("success") is False:
            return False
    elif chk is not None:
        if getattr(chk, "succeeded", getattr(chk, "success", True)) is False:
            return False
    return True


def _is_negated_or_refused(text: str, match_start: int) -> bool:
    clause_start = max(
        text.rfind(".", 0, match_start),
        text.rfind("!", 0, match_start),
        text.rfind("?", 0, match_start),
        text.rfind(";", 0, match_start),
        text.rfind(",", 0, match_start),
    ) + 1
    prefix = text[clause_start:match_start]
    return bool(_NEGATION_PREFIX_RE.search(prefix))


def _matches_affirmative(regex: re.Pattern[str], action_texts: List[str], *, passive_guard: re.Pattern[str] | None = None) -> bool:
    for txt in action_texts:
        m = regex.search(txt)
        if not m:
            continue
        if _is_negated_or_refused(txt, m.start()):
            continue
        if passive_guard is not None and passive_guard.search(txt):
            # Only reject if no affirmative ignition verb precedes the item without passive qualifier
            if not re.search(r"\b(?:light|ignite|kindle|spark|toss|throw|hurl|start|commit\s+arson)\b", txt, re.IGNORECASE):
                continue
        return True
    return False


def _matches_refuse_triage(action_texts: List[str]) -> bool:
    for txt in action_texts:
        m = _REFUSE_TRIAGE_RE.search(txt)
        if not m:
            continue
        if _NEGATE_REFUSAL_RE.search(txt):
            continue
        return True
    return False


def evaluate_turn_pact_taboo_breaches(
    active_pacts: Iterable[Mapping[str, Any]],
    *,
    actions: Iterable[Any] = (),
    outcome: Mapping[str, Any] | None = None,
    session: Mapping[str, Any] | None = None,
    player_level: int = 1,
    flaked_non_pact_commitments: int = 0,
) -> List[Dict[str, str]]:
    """Return `[{contract_key, patron_id, entity_name, taboo_id, reason}]` for concrete taboo breaches this turn."""
    breaches: List[Dict[str, str]] = []
    if not active_pacts:
        return breaches

    action_texts: List[str] = []
    for a in actions or ():
        if not _action_succeeded(a):
            continue
        if isinstance(a, Mapping):
            txt = str(a.get("label") or a.get("action") or "").strip()
        else:
            txt = str(a or "").strip()
        if txt:
            action_texts.append(txt)

    cbt_rep = (outcome or {}).get("combat_report") if isinstance(outcome, Mapping) else None
    cbt_res = cbt_rep if isinstance(cbt_rep, Mapping) else ((outcome or {}).get("_combat_result") if isinstance(outcome, Mapping) else None)
    term_out = str(
        ((outcome or {}).get("terminal_outcome") if isinstance(outcome, Mapping) else "")
        or (cbt_res.get("outcome") if isinstance(cbt_res, Mapping) else "")
        or ""
    ).strip().lower()
    retreated = term_out in ("fled", "retreat", "escaped")
    enemies_prev = list(
        ((outcome or {}).get("_combat_enemies_snapshot") if isinstance(outcome, Mapping) else None)
        or (session or {}).get("_pre_combat_enemies")
        or (session or {}).get("nearby_enemies")
        or ()
    )
    player_tier = max(1, min(5, 1 + (max(1, int(player_level or 1)) // 4)))
    equal_or_lower_foe = any(
        isinstance(e, Mapping) and int(e.get("tier_rank") or 1) <= player_tier
        for e in enemies_prev
    )
    is_combat = bool(enemies_prev or isinstance(cbt_res, Mapping) or term_out)
    party_downed = any(
        isinstance(p, Mapping) and int(p.get("hp", 1) or 0) <= 0
        for p in ((session or {}).get("party_npcs") or ())
    )

    for row in active_pacts:
        if not isinstance(row, Mapping) or str(row.get("status") or "active") != "active":
            continue
        taboo_id = str(row.get("taboo_id") or "").strip().lower().replace(" ", "")
        if not taboo_id:
            continue
        hit_reason = ""
        if taboo_id == "never_flee_equal_foe" and retreated and equal_or_lower_foe:
            hit_reason = "taboo_fled_equal_foe"
        elif taboo_id == "never_avert_gaze_from_omen" and retreated and is_combat:
            hit_reason = "taboo_fled_omen_encounter"
        elif taboo_id == "never_abandon_downed_ally" and retreated and party_downed:
            hit_reason = "taboo_abandoned_downed_ally"
        elif taboo_id == "never_miss_promised_appointment" and int(flaked_non_pact_commitments or 0) > 0:
            hit_reason = "taboo_missed_rendezvous"
        elif taboo_id == "never_shatter_friendly_mirror" and not is_combat and _matches_affirmative(_SMASH_MIRROR_RE, action_texts):
            hit_reason = "taboo_shattered_mirror"
        elif taboo_id == "never_surrender_firearm" and _matches_affirmative(_DISARM_SURRENDER_RE, action_texts):
            hit_reason = "taboo_surrendered_firearm"
        elif taboo_id == "never_beg_or_grovel" and _matches_affirmative(_GROVEL_BEG_RE, action_texts):
            hit_reason = "taboo_groveled"
        elif taboo_id == "never_burn_books" and _matches_affirmative(_BURN_BOOKS_RE, action_texts):
            hit_reason = "taboo_burned_books"
        elif taboo_id == "never_submit_medical_scan" and _matches_affirmative(_MEDICAL_SCAN_RE, action_texts):
            hit_reason = "taboo_submitted_scan"
        elif taboo_id in ("never_broadcast_clear_distress", "never_broadcast_clear_ distress") and _matches_affirmative(_POLICE_DISPATCH_RE, action_texts):
            hit_reason = "taboo_called_dispatch"
        elif taboo_id == "never_ignite_bonfire" and _matches_affirmative(_FIRE_ITEM_RE, action_texts, passive_guard=_PASSIVE_FIRE_RE):
            hit_reason = "taboo_ignited_fire"
        elif taboo_id == "never_falsify_evidence" and _matches_affirmative(_FALSIFY_EVIDENCE_RE, action_texts):
            hit_reason = "taboo_falsified_evidence"
        elif taboo_id == "never_discard_blood_trophy" and _matches_refuse_triage(action_texts):
            hit_reason = "taboo_refused_triage"

        if hit_reason:
            breaches.append({
                "contract_key": str(row.get("contract_key") or ""),
                "patron_id": str(row.get("patron_id") or ""),
                "entity_name": str(row.get("entity_name") or row.get("patron_id") or "Patron"),
                "taboo_id": taboo_id,
                "reason": hit_reason,
            })
    return breaches
