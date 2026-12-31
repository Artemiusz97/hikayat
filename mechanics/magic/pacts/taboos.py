"""Pure Layer-2 deterministic 2-Stage Entity Pact Taboo breach detector.

Belongs here: inspecting concrete turn actions, combat outcomes, and flaked commitments
against active contracts' `taboo_id` rules without LLM hallucination or DB writes.
Does not belong here: SQLite mutations (`db/`), FastAPI (`api/`), or TurnService loops.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping

_SMASH_MIRROR_RE = re.compile(r"\b(?:smash|shatter|break|crack|punch)\b.*\bmirror\b", re.IGNORECASE)
_DISARM_SURRENDER_RE = re.compile(r"\b(?:surrender|hand over|drop|yield)\b.*\b(?:gun|firearm|weapon|rifle|pistol)\b", re.IGNORECASE)
_GROVEL_BEG_RE = re.compile(r"\b(?:beg|grovel|plead on (?:my|your) knees|apologize submissively)\b", re.IGNORECASE)
_BURN_BOOKS_RE = re.compile(r"\b(?:burn|torch|incinerate)\b.*\b(?:book|scroll|library|archive|tome)\b", re.IGNORECASE)
_MEDICAL_SCAN_RE = re.compile(r"\b(?:submit|volunteer|consent)\b.*\b(?:containment|quarantine|full[- ]body)\s+scan\b", re.IGNORECASE)
_POLICE_DISPATCH_RE = re.compile(r"\b(?:call|dial|alert)\b.*\b(?:police|911|dispatch|precinct)\b", re.IGNORECASE)
_FIRE_ITEM_RE = re.compile(r"\b(?:bonfire|arson|molotov|firebomb|incendiary|torch)\b", re.IGNORECASE)
_FALSIFY_EVIDENCE_RE = re.compile(r"\b(?:destroy|burn|fabricate|falsify|erase)\b.*\b(?:clue|evidence|case file)\b", re.IGNORECASE)
_REFUSE_TRIAGE_RE = re.compile(r"\b(?:refuse|ignore|abandon)\b.*\b(?:triage|first aid|wound|healing|ichor)\b", re.IGNORECASE)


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
        if isinstance(a, Mapping):
            action_texts.append(str(a.get("label") or a.get("action") or ""))
        else:
            action_texts.append(str(a or ""))
    corpus = " ".join(t for t in action_texts if t).strip()
    cbt_res = (outcome or {}).get("_combat_result") if isinstance(outcome, Mapping) else None
    retreated = bool(
        isinstance(cbt_res, Mapping) and str(cbt_res.get("outcome") or "").lower() in ("fled", "retreat", "escaped")
    )
    enemies_prev = list((session or {}).get("_pre_combat_enemies") or (session or {}).get("nearby_enemies") or ())
    player_tier = max(1, min(5, 1 + (max(1, int(player_level or 1)) // 4)))
    equal_or_lower_foe = any(
        isinstance(e, Mapping) and int(e.get("tier_rank") or 1) <= player_tier
        for e in enemies_prev
    )
    is_combat = bool(enemies_prev or isinstance(cbt_res, Mapping))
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
        elif taboo_id == "never_shatter_friendly_mirror" and not is_combat and _SMASH_MIRROR_RE.search(corpus):
            hit_reason = "taboo_shattered_mirror"
        elif taboo_id == "never_surrender_firearm" and _DISARM_SURRENDER_RE.search(corpus):
            hit_reason = "taboo_surrendered_firearm"
        elif taboo_id == "never_beg_or_grovel" and _GROVEL_BEG_RE.search(corpus):
            hit_reason = "taboo_groveled"
        elif taboo_id == "never_burn_books" and _BURN_BOOKS_RE.search(corpus):
            hit_reason = "taboo_burned_books"
        elif taboo_id == "never_submit_medical_scan" and _MEDICAL_SCAN_RE.search(corpus):
            hit_reason = "taboo_submitted_scan"
        elif taboo_id in ("never_broadcast_clear_distress", "never_broadcast_clear_ distress") and _POLICE_DISPATCH_RE.search(corpus):
            hit_reason = "taboo_called_dispatch"
        elif taboo_id == "never_ignite_bonfire" and _FIRE_ITEM_RE.search(corpus):
            hit_reason = "taboo_ignited_fire"
        elif taboo_id == "never_falsify_evidence" and _FALSIFY_EVIDENCE_RE.search(corpus):
            hit_reason = "taboo_falsified_evidence"
        elif taboo_id == "never_discard_blood_trophy" and _REFUSE_TRIAGE_RE.search(corpus):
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
