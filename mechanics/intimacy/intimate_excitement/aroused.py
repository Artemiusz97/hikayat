"""Partner-only distinct-act Aroused stack tracking, decay, and qualitative cues.

Belongs here: normalizing, ticking, refreshing, dropping, retaining, and formatting
per-partner `aroused_sources` entries (`[{"source": "<cat>", "turns": 4}, ...]`, max 4).
Does not belong here: excitement bar delta math (`modifiers.py`), turn orchestration (`engine.py`),
or DB schemas (`db/`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from mechanics.intimacy.constants import (
    AROUSED_STACK_BONUS_PER_STACK,
    AROUSED_STACK_DURATION,
    AROUSED_STACK_MAX,
)

AROUSED_SOURCE_PRIORITY: tuple[str, ...] = (
    "sensitive_spot",
    "kink_desire",
    "undressing",
    "service_act",
    "voyeur_watch",
    "kissing",
    "caress_touch",
    "flirt_tease",
)

AROUSED_SOURCE_LABELS: Dict[str, str] = {
    "flirt_tease": "Flirting & teasing",
    "kissing": "Kissing",
    "caress_touch": "Caressing & embrace",
    "undressing": "Undressing",
    "sensitive_spot": "Sensitive spot",
    "kink_desire": "Desire & kink",
    "service_act": "Giving pleasure",
    "voyeur_watch": "Watching",
}

_FLIRT_RE = re.compile(
    r"\b(?:flirt\w*|teas\w*|whisper\w*|compliment\w*|banter\w*|seduc\w*|sweet\s+nothing\w*|dirty\s+talk|murmur\w*)\b",
    re.IGNORECASE,
)
_KISS_RE = re.compile(
    r"\b(?:kiss\w*|make\s+out|making\s+out|nuzzl\w*|lips?\s+(?:on|against|meet|part)|peck\w*)\b",
    re.IGNORECASE,
)
_CARESS_RE = re.compile(
    r"\b(?:caress\w*|embrac\w*|hug\w*|cuddl\w*|hold\s+close|holding\s+close|hold\s+(?:her|his|their)\s+hand\w*|"
    r"stroke\w*\s+(?:her|his|their)\s+(?:hair|cheek|back|neck|shoulder|thigh|waist|arm)|"
    r"massag\w*|fondl\w*|grop\w*|cup\w*\s+(?:her|his|their)|interlock\s+fingers|press\w*\s+close|pull\w*\s+close|rub\w*)\b",
    re.IGNORECASE,
)
_UNDRESS_RE = re.compile(
    r"\b(?:undress\w*|unbutton\w*|unzip\w*|unclasp\w*|untie\w*|strip\w*|slip\s+off|peel\s+off|pull\s+off|"
    r"pull\s+down|take\s+off|remove\s+(?:her|his|their)|expose\w*|bare\s+(?:her|his|their))\b",
    re.IGNORECASE,
)


def normalize_aroused_sources(raw: Any) -> List[Dict[str, Any]]:
    """Normalize a raw `aroused_sources` payload into unique bounded dicts."""
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    cleaned: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        src = str(item.get("source") or "").strip().lower()
        if src not in AROUSED_SOURCE_LABELS or src in seen:
            continue
        try:
            turns = int(item.get("turns") or 0)
        except (TypeError, ValueError):
            turns = 0
        if turns <= 0:
            continue
        seen.add(src)
        cleaned.append({"source": src, "turns": min(AROUSED_STACK_DURATION, turns)})
        if len(cleaned) >= AROUSED_STACK_MAX:
            break
    return cleaned


def _sync_aroused_actor_fields(actor_data: Dict[str, Any], sources: List[Dict[str, Any]]) -> None:
    actor_data["aroused_sources"] = sources
    actor_data["aroused_stacks"] = len(sources)
    actor_data["aroused_turns"] = max((int(e["turns"]) for e in sources), default=0)


def extract_partner_arousal_sources(
    *,
    action_str: str = "",
    act_type: str = "",
    sub_intent: str = "",
    is_targeted: bool = True,
    is_genital_turn: bool = False,
    newly_displaced: bool = False,
    sensitive_spot_matched: bool = False,
    matched_kink_or_desire: bool = False,
    partner_giving_service: bool = False,
    is_watching_explicit: bool = False,
) -> List[str]:
    """Return distinct `Aroused` category IDs detected for a partner in priority order."""
    detected: set[str] = set()
    act_l = str(action_str or "").lower()
    sub_l = str(sub_intent or "").strip().lower()
    type_l = str(act_type or "").strip().lower()

    # Multi-partner isolation: untargeted watching partners only earn voyeur_watch on explicit genital/self-pleasure
    if not is_targeted:
        if is_watching_explicit:
            detected.add("voyeur_watch")
        return [cat for cat in AROUSED_SOURCE_PRIORITY if cat in detected]

    if is_watching_explicit:
        detected.add("voyeur_watch")

    if sensitive_spot_matched:
        detected.add("sensitive_spot")

    if matched_kink_or_desire:
        detected.add("kink_desire")

    if newly_displaced or sub_l in ("undress_partner", "undress_self") or type_l in ("undress_partner", "undress_self") or _UNDRESS_RE.search(act_l):
        detected.add("undressing")

    if partner_giving_service:
        detected.add("service_act")

    if sub_l == "kiss" or _KISS_RE.search(act_l):
        detected.add("kissing")

    if _CARESS_RE.search(act_l) or (not is_genital_turn and sub_l == "foreplay" and not detected):
        detected.add("caress_touch")

    if sub_l in ("flirt", "flirt_chemistry", "romantic_warm") or _FLIRT_RE.search(act_l):
        detected.add("flirt_tease")

    return [cat for cat in AROUSED_SOURCE_PRIORITY if cat in detected]


def tick_and_apply_partner_aroused_sources(
    actor_data: Dict[str, Any],
    detected_sources: Sequence[str],
    *,
    allow_earn: bool = True,
    tick_existing: bool = True,
) -> List[Dict[str, Any]]:
    """Tick existing stacks independently (-1t when tick_existing), refresh matched active stacks, and earn at most 1 new stack."""
    existing = normalize_aroused_sources(actor_data.get("aroused_sources"))
    det_ordered = [c for c in AROUSED_SOURCE_PRIORITY if c in set(detected_sources)]
    det_set = set(det_ordered)

    updated: List[Dict[str, Any]] = []
    active_names: set[str] = set()
    for entry in existing:
        src = entry["source"]
        if src in det_set:
            updated.append({"source": src, "turns": AROUSED_STACK_DURATION})
            active_names.add(src)
        else:
            next_t = (int(entry["turns"]) - 1) if tick_existing else int(entry["turns"])
            if next_t > 0:
                updated.append({"source": src, "turns": next_t})
                active_names.add(src)

    if allow_earn:
        new_cat: Optional[str] = next((c for c in det_ordered if c not in active_names), None)
        if new_cat is not None:
            if len(updated) < AROUSED_STACK_MAX:
                updated.append({"source": new_cat, "turns": AROUSED_STACK_DURATION})
            else:
                # Replace the shortest-timer stack if it has decayed below full duration
                min_idx = min(range(len(updated)), key=lambda i: (int(updated[i]["turns"]), i))
                if int(updated[min_idx]["turns"]) < AROUSED_STACK_DURATION:
                    updated[min_idx] = {"source": new_cat, "turns": AROUSED_STACK_DURATION}

    _sync_aroused_actor_fields(actor_data, updated)
    return updated


def drop_partner_aroused_stacks(actor_data: Dict[str, Any], count: int) -> List[Dict[str, Any]]:
    """Remove `count` shortest-timer Aroused stacks (e.g. failed disliked act)."""
    sources = normalize_aroused_sources(actor_data.get("aroused_sources"))
    drop_n = max(0, int(count or 0))
    if drop_n <= 0 or not sources:
        _sync_aroused_actor_fields(actor_data, sources)
        return sources
    indexed = sorted(enumerate(sources), key=lambda pair: (int(pair[1]["turns"]), pair[0]))
    drop_indices = {idx for idx, _ in indexed[:drop_n]}
    kept = [entry for idx, entry in enumerate(sources) if idx not in drop_indices]
    _sync_aroused_actor_fields(actor_data, kept)
    return kept


def retain_top_partner_aroused_stacks(actor_data: Dict[str, Any], keep: int = 2) -> List[Dict[str, Any]]:
    """Retain up to `keep` highest-timer Aroused stacks (e.g. female climax -> Hypersensitive)."""
    sources = normalize_aroused_sources(actor_data.get("aroused_sources"))
    keep_n = max(0, int(keep or 0))
    if len(sources) <= keep_n:
        _sync_aroused_actor_fields(actor_data, sources)
        return sources
    ranked = sorted(enumerate(sources), key=lambda pair: (-int(pair[1]["turns"]), pair[0]))
    keep_indices = {idx for idx, _ in ranked[:keep_n]}
    kept = [entry for idx, entry in enumerate(sources) if idx in keep_indices]
    _sync_aroused_actor_fields(actor_data, kept)
    return kept


def clear_actor_aroused_sources(actor_data: Dict[str, Any]) -> None:
    """Clear all Aroused stack tracking fields on an actor entry."""
    _sync_aroused_actor_fields(actor_data, [])


def get_partner_aroused_stack_count(actor_data: Optional[Dict[str, Any]]) -> int:
    """Return active distinct-act Aroused stack count (0..4) for a partner actor dict."""
    if not isinstance(actor_data, dict):
        return 0
    sources = normalize_aroused_sources(actor_data.get("aroused_sources"))
    return len(sources)


def get_partner_aroused_dc_relief(stacks: int) -> int:
    """Return positive DC relief magnitude (0, 1, or 2) granted by partner Aroused stacks."""
    cnt = max(0, int(stacks or 0))
    if cnt >= 4:
        return 2
    if cnt >= 2:
        return 1
    return 0


def format_aroused_status_detail(sources: Sequence[Dict[str, Any]]) -> str:
    """Build fallback English tooltip breakdown for a partner's Aroused stacks."""
    norm = normalize_aroused_sources(list(sources))
    if not norm:
        return ""
    cnt = len(norm)
    bonus_pct = int(round(cnt * AROUSED_STACK_BONUS_PER_STACK * 100))
    dc_relief = get_partner_aroused_dc_relief(cnt)
    parts = [f"+{bonus_pct}% excitement gain"]
    if dc_relief > 0:
        parts.append(f"-{dc_relief} escalation DC")
    src_parts = [f"{AROUSED_SOURCE_LABELS.get(e['source'], e['source'])} ({e['turns']}t)" for e in norm]
    parts.append(", ".join(src_parts))
    return " · ".join(parts)


def describe_partner_arousal_qualitative(stacks: int, put_off_turns: int = 0) -> str:
    """Return a zero-digit qualitative prompt cue describing partner arousal readiness / put-off mood."""
    cnt = max(0, min(AROUSED_STACK_MAX, int(stacks or 0)))
    po = max(0, int(put_off_turns or 0))
    if po > 0:
        return "momentarily put off and hesitant after a disliked move; needs gentler attunement to warm back up"
    if cnt >= 4:
        return "trembling with pent-up need"
    if cnt == 3:
        return "breathless and eager"
    if cnt == 2:
        return "visibly flushed and responsive"
    if cnt == 1:
        return "lightly flushed and warming up"
    return ""
