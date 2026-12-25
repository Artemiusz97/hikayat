from __future__ import annotations
"""
Hikayat - Clues & Caseboard Mechanics Module
Provides evidence categorization, context formatting for LLM turns,
and deductive synthesis logic for combining clues into narrative breakthroughs.
"""
import logging
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence
import db

log = logging.getLogger("hikayat.clues")

CATEGORY_ICONS = {
    "physical": "🔍",
    "testimonial": "🗣️",
    "digital": "💾",
    "document": "📄",
    "deduction": "⚡"
}

TESTIMONIAL_KEYWORDS = {
    "witness", "said", "whisper", "whispered", "admit", "admitted",
    "testified", "overheard", "rumor", "heard", "claimed", "told",
    "confessed", "stated", "interview", "testimony", "interrogation"
}

DIGITAL_KEYWORDS = {
    "phone", "message", "email", "sms", "text", "app", "post",
    "terminal", "net", "network", "hack", "data", "recording",
    "video", "audio", "photo", "peerpulse", "netwire", "server", "code"
}

DOCUMENT_KEYWORDS = {
    "note", "letter", "paper", "diary", "journal", "report",
    "ledger", "blueprint", "document", "file", "record", "archive",
    "receipt", "form", "memo", "schedule", "roster"
}


def categorize_clue(lead_text: str) -> str:
    """Infers the evidence category from lead text keywords."""
    if not lead_text:
        return "physical"
    text_low = lead_text.lower()
    words = set(re.findall(r'\b[a-z]{3,}\b', text_low))

    if words & DIGITAL_KEYWORDS:
        return "digital"
    if words & TESTIMONIAL_KEYWORDS:
        return "testimonial"
    if words & DOCUMENT_KEYWORDS:
        return "document"
    return "physical"


def format_caseboard_prompt_context(session_id: int, max_clues: int = 6) -> str:
    """Formats active leads and verified deductions into an LLM prompt context block."""
    clues = db.get_session_clues(session_id)
    if not clues:
        return ""

    verified = [c for c in clues if c.get("is_verified")]
    open_leads = [c for c in clues if not c.get("is_verified")]

    lines = ["INVESTIGATION EVIDENCE CASEBOARD:"]
    if verified:
        lines.append("• [VERIFIED DEDUCTIONS & FACTS]:")
        for c in verified[:3]:
            icon = CATEGORY_ICONS.get(c.get("category", "physical"), "🔍")
            npc_tag = f" (Linked: {c['linked_npc']})" if c.get("linked_npc") else ""
            lines.append(f"  {icon} {c['title']}: {c['lead_text']}{npc_tag}")

    if open_leads:
        lines.append("• [OPEN LEADS & EVIDENCE UNDER INVESTIGATION]:")
        for c in open_leads[:max_clues]:
            icon = CATEGORY_ICONS.get(c.get("category", "physical"), "🔍")
            loc_tag = f" @ {c['source_location']}" if c.get("source_location") else ""
            npc_tag = f" (Suspect: {c['linked_npc']})" if c.get("linked_npc") else ""
            lines.append(f"  {icon} {c['title']}: {c['lead_text']}{loc_tag}{npc_tag}")

    return "\n".join(lines)


def evaluate_clue_deduction(clue_a: dict, clue_b: dict, scen_key: str = "fantasy") -> tuple[bool, str, str]:
    """
    Evaluates whether two evidence records can be logically connected into a Breakthrough.
    Returns: (is_valid, breakthrough_title, breakthrough_text)
    """
    if not clue_a or not clue_b or clue_a.get("id") == clue_b.get("id"):
        return False, "", "A clue cannot be connected to itself."

    text_a = f"{clue_a.get('title', '')} {clue_a.get('lead_text', '')}".lower()
    text_b = f"{clue_b.get('title', '')} {clue_b.get('lead_text', '')}".lower()

    tokens_a = set(re.findall(r'\b[a-z]{4,}\b', text_a)) - {
        "this", "that", "with", "from", "have", "been", "were", "what",
        "some", "found", "discovered", "lead", "note", "clue", "area"
    }
    tokens_b = set(re.findall(r'\b[a-z]{4,}\b', text_b)) - {
        "this", "that", "with", "from", "have", "been", "were", "what",
        "some", "found", "discovered", "lead", "note", "clue", "area"
    }

    overlap = tokens_a & tokens_b

    # Condition 1: Shared named suspect
    npc_a = str(clue_a.get("linked_npc") or "").strip().lower()
    npc_b = str(clue_b.get("linked_npc") or "").strip().lower()
    has_shared_npc = bool(npc_a and npc_b and (npc_a == npc_b or npc_a in npc_b or npc_b in npc_a))

    # Condition 2: Shared specific venue/location
    loc_a = str(clue_a.get("source_location") or "").strip().lower()
    loc_b = str(clue_b.get("source_location") or "").strip().lower()
    has_shared_loc = bool(loc_a and loc_b and loc_a not in ("unknown", "local area", "peerpulse feed", "social feed") and (loc_a == loc_b or loc_a in loc_b or loc_b in loc_a))

    # Condition 3: Significant keyword overlap (e.g. key, chemical, locker, midnight, stolen)
    has_keyword_synergy = len(overlap) >= 1

    if has_shared_npc or has_shared_loc or has_keyword_synergy:
        anchor = clue_a.get("linked_npc") or clue_b.get("linked_npc") or (list(overlap)[0].title() if overlap else "Evidence")
        title = f"Breakthrough: Connected {anchor}"
        
        detail_reasons = []
        if has_shared_npc:
            detail_reasons.append(f"Both leads directly implicate {anchor}")
        if has_shared_loc:
            detail_reasons.append(f"Physical trails converge at {clue_a.get('source_location') or clue_b.get('source_location')}")
        if overlap:
            matched_words = ", ".join(sorted(list(overlap))[:3])
            detail_reasons.append(f"Corroborating details match: [{matched_words}]")

        reason_str = "; ".join(detail_reasons)
        breakthrough_text = (
            f"By cross-referencing '{clue_a.get('title')}' with '{clue_b.get('title')}', "
            f"a decisive pattern emerges: {reason_str}. "
            f"This confirms the lead and unlocks direct confrontation options!"
        )
        return True, title, breakthrough_text

    return False, "", "These two pieces of evidence do not appear to have an obvious logical connection yet. Explore further or gather corroborating testimony."


_VERIFIED_CODEX_STAGES: frozenset[str] = frozenset({"verified", "contained"})
_INTEL_STOP_WORDS: frozenset[str] = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "have", "been",
    "were", "into", "near", "some", "found", "clue", "lead", "note",
    "verified", "target", "enemy", "report", "dossier", "entry", "combat",
})


def _extract_enemy_match_terms(enemy: Mapping[str, Any]) -> tuple[list[str], set[str], str]:
    bp = enemy.get("anomaly_blueprint") if isinstance(enemy.get("anomaly_blueprint"), Mapping) else {}
    codex_id = str(enemy.get("codex_id") or bp.get("codex_id") or "").strip().lower()
    raw_phrases = [
        str(enemy.get("name") or "").strip().lower(),
        str(enemy.get("archetype") or "").strip().lower(),
        str(enemy.get("faction") or "").strip().lower(),
        str(enemy.get("faction_id") or "").strip().lower().replace("_", " "),
        str(bp.get("name") or "").strip().lower(),
        str(bp.get("canonical_name") or "").strip().lower(),
    ]
    phrases = [p for p in raw_phrases if len(p) >= 3]
    tokens: set[str] = set()
    for p in phrases:
        for tok in re.findall(r"[a-z0-9]{4,}", p):
            if tok not in _INTEL_STOP_WORDS:
                tokens.add(tok)
    return phrases, tokens, codex_id


def _text_matches_enemy(text: str, phrases: Sequence[str], tokens: set[str]) -> bool:
    low = str(text or "").strip().lower()
    if not low:
        return False
    for phrase in phrases:
        if phrase in low:
            return True
    if not tokens:
        return False
    text_tokens = set(re.findall(r"[a-z0-9]{4,}", low)) - _INTEL_STOP_WORDS
    return bool(tokens & text_tokens)


def get_verified_combat_intel(
    session_id: int,
    enemies: Sequence[Mapping[str, Any]],
    *,
    user_ids: Sequence[int] = (),
    session_clues: Optional[Sequence[Mapping[str, Any]]] = None,
    codex_entries: Optional[Mapping[str, Mapping[str, Any]]] = None,
    anomaly_records: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Return Round 1 Tactical Intel keyed by enemy name for verified Caseboard clues or Codex matches.

    Unverified clues (`is_verified` falsy) and unverified/sighted-only Codex entries NEVER match.
    """
    enemy_list = [e for e in (enemies or ()) if isinstance(e, Mapping) and str(e.get("name") or "").strip()]
    if not enemy_list:
        return {}

    sid = int(session_id or 0)
    raw_clues: Sequence[Mapping[str, Any]]
    if session_clues is not None:
        raw_clues = session_clues
    elif sid > 0:
        raw_clues = db.get_session_clues(sid, is_verified=1) or ()
    else:
        raw_clues = ()
    verified_clues = [c for c in raw_clues if isinstance(c, Mapping) and bool(c.get("is_verified"))]

    codex_map: Dict[str, Mapping[str, Any]] = {}
    if isinstance(codex_entries, Mapping):
        for k, v in codex_entries.items():
            if isinstance(v, Mapping):
                stage = str(v.get("unlock_stage") or v.get("stage") or "").strip().lower()
                if stage in _VERIFIED_CODEX_STAGES:
                    codex_map[str(k).strip().lower()] = v
    elif user_ids:
        try:
            batch = db.get_users_folklore_codex_batch([int(u) for u in user_ids if u])
            for user_rows in (batch or {}).values():
                for cid, row in (user_rows or {}).items():
                    if isinstance(row, Mapping) and str(row.get("unlock_stage") or row.get("stage") or "").strip().lower() in _VERIFIED_CODEX_STAGES:
                        codex_map[str(cid).strip().lower()] = row
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            codex_map = {}

    verified_records: List[Mapping[str, Any]] = []
    raw_records: Sequence[Mapping[str, Any]]
    if anomaly_records is not None:
        raw_records = anomaly_records
    elif sid > 0:
        try:
            raw_records = db.get_session_anomaly_records(sid) or ()
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            raw_records = ()
    else:
        raw_records = ()
    for rec in raw_records:
        if not isinstance(rec, Mapping):
            continue
        stage = str(rec.get("stage") or rec.get("unlock_stage") or "").strip().lower()
        if stage in _VERIFIED_CODEX_STAGES or rec.get("dossier_revealed"):
            verified_records.append(rec)

    if not verified_clues and not codex_map and not verified_records:
        return {}

    intel_by_enemy: Dict[str, Dict[str, Any]] = {}
    for enemy in enemy_list:
        e_name = str(enemy["name"]).strip()
        phrases, tokens, codex_id = _extract_enemy_match_terms(enemy)

        matched_payload: Optional[Dict[str, Any]] = None
        for clue in verified_clues:
            linked_npc = str(clue.get("linked_npc") or "").strip().lower()
            clue_blob = f"{clue.get('title', '')} {clue.get('lead_text', '')} {linked_npc}"
            npc_hit = bool(linked_npc and any(linked_npc == p or linked_npc in p or p in linked_npc for p in phrases if p))
            if npc_hit or _text_matches_enemy(clue_blob, phrases, tokens):
                matched_payload = {
                    "matched": True,
                    "source": "caseboard",
                    "clue_title": str(clue.get("title") or "").strip(),
                    "codex_id": codex_id,
                    "acc_bonus": 10,
                    "weakness_dmg_mult": 1.15,
                    "weaknesses": [str(w) for w in (enemy.get("weaknesses") or ()) if w],
                    "resistances": [str(r) for r in (enemy.get("resistances") or ()) if r],
                    "immunities": [str(i) for i in (enemy.get("immunities") or ()) if i],
                }
                break

        if matched_payload is None and codex_id and codex_id in codex_map:
            matched_payload = {
                "matched": True,
                "source": "codex",
                "clue_title": "",
                "codex_id": codex_id,
                "acc_bonus": 10,
                "weakness_dmg_mult": 1.15,
                "weaknesses": [str(w) for w in (enemy.get("weaknesses") or ()) if w],
                "resistances": [str(r) for r in (enemy.get("resistances") or ()) if r],
                "immunities": [str(i) for i in (enemy.get("immunities") or ()) if i],
            }

        if matched_payload is None:
            for rec in verified_records:
                rec_cid = str(rec.get("codex_id") or "").strip().lower()
                rec_blob = f"{rec.get('name', '')} {rec.get('canonical_name', '')} {rec.get('entity_key', '')}"
                if (codex_id and rec_cid and codex_id == rec_cid) or _text_matches_enemy(rec_blob, phrases, tokens):
                    matched_payload = {
                        "matched": True,
                        "source": "codex",
                        "clue_title": str(rec.get("name") or rec.get("canonical_name") or "").strip(),
                        "codex_id": rec_cid or codex_id,
                        "acc_bonus": 10,
                        "weakness_dmg_mult": 1.15,
                        "weaknesses": [str(w) for w in (enemy.get("weaknesses") or ()) if w],
                        "resistances": [str(r) for r in (enemy.get("resistances") or ()) if r],
                        "immunities": [str(i) for i in (enemy.get("immunities") or ()) if i],
                    }
                    break

        if matched_payload is not None:
            intel_by_enemy[e_name] = matched_payload

    return intel_by_enemy
