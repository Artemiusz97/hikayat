"""Layer-2 deterministic passive overhear & ambient NPC-to-NPC banter selector.

Selects an organic or explicitly eavesdropped two-NPC aside when at least two
named non-hostile NPCs share an open room. Emits zero-digit, mechanics-free
Z3 prompt cues (safe against ``_Z3_SOCIAL_FORBIDDEN_RE``) and never invokes I/O
or database APIs.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

_OVERHEAR_SUB_INTENTS: frozenset[str] = frozenset({"eavesdrop", "overhear", "listen_in"})

_OVERHEAR_PHRASES: tuple[str, ...] = (
    "listen in",
    "eavesdrop",
    "overhear",
    "przysłuch",
    "curi dengar",
    "lausche",
    "belausch",
    "旁听",
    "偷听",
)

_GENERIC_NPC_LABELS: frozenset[str] = frozenset(
    {
        "none",
        "crowd",
        "passerby",
        "passersby",
        "bystander",
        "bystanders",
        "villager",
        "villagers",
        "townsfolk",
        "student",
        "students",
        "guard",
        "guards",
        "stranger",
        "strangers",
        "patron",
        "patrons",
        "everyone",
        "someone",
    }
)

_BLOCKED_ORGANIC_INTENTS: frozenset[str] = frozenset(
    {"dialogue_init", "dialogue_turn", "combat", "attack", "movement"}
)

_FORBIDDEN_TOKENS_RE = re.compile(
    r"\b(?:S[0-6]|DC|wants_romance|lustful|afterglow|s0_drive|social_s0|"
    r"warm_wrapup|cold_shoulder|focus_on_road|walked_away|active_steered_hook|"
    r"all_talk_tease|hook_type|vibe_tier|vibe_score|energy_band|"
    r"provocative_voice_level|topic_stale|liked_topic|disliked_topic|mutual_tie|"
    r"sunny_clear|breeze_mild|fog_overcast|rain_storms|snow_cold)\b"
    r"|\b\d+(?:\.\d+)?%?",
    re.IGNORECASE,
)

_TIE_TOPIC_LABELS: dict[str, str] = {
    "rival": "a sharp exchange reflecting their rivalry",
    "rivalry": "a sharp exchange reflecting their rivalry",
    "enemy": "tense murmurs reflecting old bad blood",
    "friend": "catching up quietly as close friends",
    "best_friend": "easy banter between close friends",
    "close_friend": "easy banter between close friends",
    "sibling": "a familiar bickering moment between siblings",
    "family": "a quiet family matter",
    "parent": "a quiet family check-in",
    "partner": "a hushed exchange between partners",
    "lover": "a hushed exchange between lovers",
    "crush": "an awkward, warm aside between them",
    "colleague": "shop talk about shared duties",
    "coworker": "shop talk about shared duties",
    "mentor": "a brief word of advice from mentor to student",
    "student": "a brief word of advice from mentor to student",
    "ally": "a quick quiet check on their shared plans",
    "ex": "a careful, guarded exchange about old history",
}


@dataclass(frozen=True)
class OverhearBeat:
    """Deterministic ambient NPC-to-NPC overhear beat ready for Z3 injection."""

    speakers: tuple[str, str]
    topic_kind: str  # "epistemic_rumor" | "social_tie" | "world_atmosphere"
    topic_summary: str
    surfaced_fact_key: str = ""
    source_actor_key: str = ""
    is_explicit: bool = False
    compact_directive: str = ""


def _actor_key(name: str) -> str:
    return re.sub(r"\s+", "_", str(name or "").strip().lower())


def _sanitize_prose_fragment(raw: Any) -> str:
    cleaned = _FORBIDDEN_TOKENS_RE.sub("", str(raw or ""))
    cleaned = re.sub(r"[\[\]{}]", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" :-,;.")
    return cleaned


def _extract_npc_name(entry: Any) -> str:
    if isinstance(entry, Mapping):
        raw = entry.get("name") or entry.get("npc_name") or ""
    else:
        raw = entry or ""
    return str(raw).strip()


def _matches_overhear_phrase(text_low: str, phrase: str) -> bool:
    if any("\u4e00" <= ch <= "\u9fff" for ch in phrase):
        return phrase in text_low
    return bool(re.search(rf"(?<![^\W_]){re.escape(phrase)}(?![^\W_])", text_low, flags=re.UNICODE))


def is_explicit_overhear_action(actions: Sequence[Any] | None) -> bool:
    """Return True when the player explicitly chooses to listen in / eavesdrop."""
    if not actions:
        return False
    for act in actions:
        if isinstance(act, Mapping):
            if bool(act.get("_overhear_choice")):
                return True
            sub_intent = str(act.get("sub_intent") or "").strip().lower()
            if sub_intent in _OVERHEAR_SUB_INTENTS:
                return True
            raw_text = " ".join(
                str(act.get(k) or "")
                for k in ("label", "text", "custom_action_text", "action")
            ).lower()
        else:
            raw_text = str(act or "").lower()
        if raw_text and any(_matches_overhear_phrase(raw_text, phrase) for phrase in _OVERHEAR_PHRASES):
            return True
    return False


def eligible_overhear_npcs(
    present_npcs: Sequence[Any] | None,
    *,
    dialogue_partners: Sequence[str] | None = (),
    departing_names: Sequence[str] | None = (),
    enemy_names: Sequence[str] | None = (),
) -> list[str]:
    """Return ordered, deduplicated named non-hostile NPCs eligible for an ambient aside."""
    if dialogue_partners and any(str(p or "").strip() for p in dialogue_partners):
        return []
    blocked = {
        str(n or "").strip().lower()
        for n in (*(departing_names or ()), *(enemy_names or ()))
        if str(n or "").strip()
    }
    seen: set[str] = set()
    out: list[str] = []
    for entry in present_npcs or ():
        name = _extract_npc_name(entry)
        low = name.lower()
        if not name or low in seen or low in blocked or low in _GENERIC_NPC_LABELS:
            continue
        if isinstance(entry, Mapping):
            if bool(entry.get("is_departing")) or bool(entry.get("departed")) or bool(entry.get("is_hostile")):
                continue
        seen.add(low)
        out.append(name)
    return out


def _extract_tie_pair(tie: Mapping[str, Any]) -> tuple[str, str, str]:
    a = str(
        tie.get("person_a_key")
        or tie.get("actor_a_key")
        or tie.get("npc_a")
        or tie.get("source_actor_key")
        or ""
    ).strip().lower()
    b = str(
        tie.get("person_b_key")
        or tie.get("actor_b_key")
        or tie.get("npc_b")
        or tie.get("target_actor_key")
        or ""
    ).strip().lower()
    rel = str(tie.get("tie_type") or tie.get("relation_type") or tie.get("relationship") or "").strip().lower()
    return a, b, rel


def _find_partner_name(
    primary_name: str,
    pool: Sequence[str],
    social_ties: Sequence[Mapping[str, Any]] | None,
) -> str:
    prim_low = primary_name.lower()
    prim_key = _actor_key(primary_name)
    name_by_key = {_actor_key(n): n for n in pool}
    name_by_low = {n.lower(): n for n in pool}

    for tie in social_ties or ():
        if not isinstance(tie, Mapping):
            continue
        ta, tb, _rel = _extract_tie_pair(tie)
        other_k = ""
        if ta in (prim_key, prim_low):
            other_k = tb
        elif tb in (prim_key, prim_low):
            other_k = ta
        if other_k:
            cand = name_by_key.get(other_k) or name_by_low.get(other_k)
            if cand and cand.lower() != prim_low:
                return cand
    for cand in pool:
        if cand.lower() != prim_low:
            return cand
    return pool[0]


def _pick_epistemic_candidate(
    pool: Sequence[str],
    epistemic_matrix: Mapping[str, Any] | None,
    social_ties: Sequence[Mapping[str, Any]] | None,
    turn_count: int,
    *,
    allow_adult_topics: bool = True,
) -> tuple[str, str, str, str, str] | None:
    if not isinstance(epistemic_matrix, Mapping):
        return None
    facts_by_key = epistemic_matrix.get("facts_by_key")
    by_holder = epistemic_matrix.get("by_holder")
    by_fact = epistemic_matrix.get("by_fact")
    if not isinstance(facts_by_key, Mapping) or not isinstance(by_holder, Mapping):
        return None

    candidates: list[tuple[str, str, str, str, str]] = []
    for name in pool:
        keys_to_try = (_actor_key(name), name.lower())
        seen_hk: set[str] = set()
        for hk in keys_to_try:
            if not hk or hk in seen_hk:
                continue
            seen_hk.add(hk)
            rows = by_holder.get(hk)
            if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
                continue
            for row in rows:
                if not isinstance(row, Mapping):
                    continue
                if str(row.get("containment_state") or "active").strip().lower() != "active":
                    continue
                if int(row.get("player_aware") or 0) != 0:
                    continue
                fkey = str(row.get("fact_key") or "").strip()
                if not fkey:
                    continue
                fact = facts_by_key.get(fkey)
                if not isinstance(fact, Mapping):
                    continue
                if str(fact.get("status") or "active").strip().lower() != "active":
                    continue
                if not allow_adult_topics and str(fact.get("category") or "").strip().lower() == "affair":
                    continue
                if isinstance(by_fact, Mapping):
                    fact_holders = by_fact.get(fkey)
                    culprit_key = str(fact.get("culprit_actor_key") or "").strip().lower()
                    if culprit_key != "player" and isinstance(fact_holders, Mapping) and "player" in fact_holders:
                        continue
                summary = _sanitize_prose_fragment(fact.get("summary") or "")
                if not summary:
                    continue
                partner = _find_partner_name(name, pool, social_ties)
                candidates.append((name, partner, summary, fkey, hk))
    if not candidates:
        return None
    return candidates[max(0, int(turn_count)) % len(candidates)]


def _pick_tie_candidate(
    pool: Sequence[str],
    social_ties: Sequence[Mapping[str, Any]] | None,
    turn_count: int,
) -> tuple[str, str, str] | None:
    if not social_ties:
        return None
    name_by_key = {_actor_key(n): n for n in pool}
    name_by_low = {n.lower(): n for n in pool}
    candidates: list[tuple[str, str, str]] = []
    seen_pairs: set[frozenset[str]] = set()
    for tie in social_ties:
        if not isinstance(tie, Mapping):
            continue
        ta, tb, rel = _extract_tie_pair(tie)
        na = name_by_key.get(ta) or name_by_low.get(ta)
        nb = name_by_key.get(tb) or name_by_low.get(tb)
        if not na or not nb or na.lower() == nb.lower():
            continue
        pair_key = frozenset((na.lower(), nb.lower()))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        topic = _TIE_TOPIC_LABELS.get(rel) or (
            f"a quiet aside shaped by their bond as {_sanitize_prose_fragment(rel)}"
            if _sanitize_prose_fragment(rel)
            else "a brief personal catch-up"
        )
        candidates.append((na, nb, topic))
    if not candidates:
        return None
    return candidates[max(0, int(turn_count)) % len(candidates)]


def _has_blocked_organic_intent(actions: Sequence[Any] | None) -> bool:
    if not actions:
        return False
    for act in actions:
        if not isinstance(act, Mapping):
            continue
        intent = str(act.get("intent") or "").strip().lower()
        if intent in _BLOCKED_ORGANIC_INTENTS:
            return True
    return False


def _extract_requested_overhear_pair(actions: Sequence[Any] | None, pool: Sequence[str]) -> tuple[str, str] | None:
    if not actions or len(pool) < 2:
        return None
    pool_by_low = {n.lower(): n for n in pool}
    for act in actions:
        if not isinstance(act, Mapping):
            continue
        raw_pair = act.get("overhear_speakers")
        if isinstance(raw_pair, Sequence) and not isinstance(raw_pair, (str, bytes)) and len(raw_pair) >= 2:
            na = pool_by_low.get(str(raw_pair[0] or "").strip().lower())
            nb = pool_by_low.get(str(raw_pair[1] or "").strip().lower())
            if na and nb and na.lower() != nb.lower():
                return (na, nb)
    return None


def select_ambient_overhear_beat(
    *,
    present_npcs: Sequence[Any] | None,
    dialogue_partners: Sequence[str] | None = (),
    departing_names: Sequence[str] | None = (),
    enemy_names: Sequence[str] | None = (),
    in_combat: bool = False,
    in_active_intimacy: bool = False,
    is_movement: bool = False,
    actions: Sequence[Any] | None = None,
    turn_count: int = 0,
    last_overhear_turn: int = -99,
    social_ties: Sequence[Mapping[str, Any]] | None = None,
    epistemic_matrix: Mapping[str, Any] | None = None,
    weather_label: str = "",
    active_festival_titles: Sequence[str] = (),
    location_name: str = "",
    cadence_turns: int = 3,
    allow_adult_topics: bool = True,
) -> OverhearBeat | None:
    """Deterministically select an ambient two-NPC overhear beat, or ``None`` if ineligible."""
    if in_combat or in_active_intimacy:
        return None
    pool = eligible_overhear_npcs(
        present_npcs,
        dialogue_partners=dialogue_partners,
        departing_names=departing_names,
        enemy_names=enemy_names,
    )
    if len(pool) < 2:
        return None

    explicit = is_explicit_overhear_action(actions)
    t_num = int(turn_count or 0)
    last_t = int(-99 if last_overhear_turn is None else last_overhear_turn)
    if not explicit:
        if is_movement or t_num < 1 or (t_num - last_t) < max(1, int(cadence_turns)):
            return None
        if _has_blocked_organic_intent(actions):
            return None

    requested_pair = _extract_requested_overhear_pair(actions, pool) if explicit else None
    eff_pool = list(requested_pair) if requested_pair else pool

    surfaced_fact_key = ""
    source_actor_key = ""
    ep_pick = _pick_epistemic_candidate(
        eff_pool,
        epistemic_matrix,
        social_ties,
        t_num,
        allow_adult_topics=allow_adult_topics,
    )
    if ep_pick is not None:
        raw_a, raw_b, topic_summary, surfaced_fact_key, source_actor_key = ep_pick
        topic_kind = "epistemic_rumor"
    else:
        tie_pick = _pick_tie_candidate(eff_pool, social_ties, t_num)
        if tie_pick is not None:
            raw_a, raw_b, topic_summary = tie_pick
            topic_kind = "social_tie"
        else:
            if requested_pair:
                raw_a, raw_b = requested_pair
            else:
                idx_a = max(0, t_num) % len(eff_pool)
                idx_b = (idx_a + 1) % len(eff_pool)
                raw_a, raw_b = eff_pool[idx_a], eff_pool[idx_b]
            topic_kind = "world_atmosphere"
            fest_clean = _sanitize_prose_fragment(active_festival_titles[0]) if active_festival_titles else ""
            weather_clean = _sanitize_prose_fragment(weather_label)
            loc_tail = str(location_name or "").split("➔")[-1].split("->")[-1].strip()
            loc_clean = _sanitize_prose_fragment(loc_tail)
            if fest_clean:
                topic_summary = f"preparations and gossip around {fest_clean}"
            elif weather_clean:
                topic_summary = f"remarks about the {weather_clean} outside"
            elif loc_clean:
                topic_summary = f"quiet local chatter around {loc_clean}"
            else:
                topic_summary = "quiet local chatter"

    safe_a = _sanitize_prose_fragment(raw_a) or "one bystander"
    safe_b = _sanitize_prose_fragment(raw_b) or "another bystander"
    safe_topic = _sanitize_prose_fragment(topic_summary) or "quiet local chatter"

    if explicit:
        directive = (
            f"[AMBIENT OVERHEAR BEAT: As the protagonist listens quietly nearby, {safe_a} and {safe_b} "
            f"share a natural in-character aside in @@NEXT concerning {safe_topic}. "
            "Keep their voices distinct with zero mechanics jargon, and leave a natural opening to step in or stay quiet.]"
        )
    else:
        directive = (
            f"[AMBIENT OVERHEAR BEAT: As the room settles in @@NEXT, let {safe_a} and {safe_b} "
            f"exchange a brief background aside within earshot concerning {safe_topic} — "
            "organic ambient texture the protagonist may either follow up on or let pass.]"
        )

    return OverhearBeat(
        speakers=(safe_a, safe_b),
        topic_kind=topic_kind,
        topic_summary=safe_topic,
        surfaced_fact_key=surfaced_fact_key,
        source_actor_key=source_actor_key,
        is_explicit=explicit,
        compact_directive=directive,
    )


__all__ = [
    "OverhearBeat",
    "eligible_overhear_npcs",
    "is_explicit_overhear_action",
    "select_ambient_overhear_beat",
]
