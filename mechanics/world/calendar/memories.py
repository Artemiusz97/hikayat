"""Pure deterministic Festival Memory / Scrapbook persistence and Year-2+ relationship-guarded callbacks."""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .constants import SEASONS, normalize_season_key, parse_calendar_state
from .formatting import _resolve_localized_festival_title, _sanitize_narrative_cue

FESTIVAL_MEMORY_RETENTION_YEARS: int = 5
MAX_FESTIVAL_MEMORIES: int = 80
MAX_FESTIVAL_MEMORY_COMPANIONS: int = 3
MAX_FESTIVAL_MEMORY_BOUNTIES: int = 4

_SEASON_INDEX_MAP: Dict[str, int] = {s: idx for idx, s in enumerate(SEASONS)}
_DECEASED_STATUSES = frozenset({"deceased", "dead", "killed", "perished"})
_HOSTILE_ESTRANGED_TOKENS = frozenset({
    "hostile",
    "enemy",
    "antagonist",
    "estranged",
    "rival",
    "ex",
    "ex_partner",
    "ex_spouse",
    "broken_up",
})
_UNNAMED_ACTOR_WORDS = frozenset({
    "stranger",
    "crowd",
    "passerby",
    "bystander",
    "unknown",
    "someone",
    "figure",
    "somebody",
    "pedestrian",
    "onlooker",
    "shadow",
    "voice",
    "unnamed",
    "anonymous",
})


def _canon_npc_slug(value: Any) -> str:
    clean = str(value or "").strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", clean).strip("_") if clean else ""


def _is_unnamed_actor(name: str, rec: Mapping[str, Any] | None = None) -> bool:
    clean = str(name or "").strip()
    if not clean:
        return True
    low = clean.lower()
    if low == "none" or low.startswith(("a ", "an ", "the ", "unnamed ", "unknown ")):
        return True
    if isinstance(rec, Mapping) and (rec.get("is_enemy") or rec.get("is_monster") or rec.get("is_anomalous_entity")):
        return True
    words = set(re.findall(r"[a-z]+", low))
    return bool(words & _UNNAMED_ACTOR_WORDS)


def make_festival_memory_key(year: int, festival_id: str) -> str:
    """Return canonical festival memory key `f'{year}:{festival_id}'`."""
    safe_y = max(1, int(year or 1))
    fid = str(festival_id or "").strip()[:80]
    return f"{safe_y}:{fid}"


def _find_matching_contact(
    npc_ident: str,
    contacts: Sequence[Mapping[str, Any]] | None,
) -> Optional[Mapping[str, Any]]:
    slug = _canon_npc_slug(npc_ident)
    low = str(npc_ident or "").strip().lower()
    if not slug and not low:
        return None
    for c in contacts or ():
        if not isinstance(c, Mapping):
            continue
        for fld in ("npc_id", "npc_key", "canon_npc_key", "person_key", "name", "display_name"):
            raw = str(c.get(fld) or "").strip()
            if not raw:
                continue
            if raw.lower() == low or (_canon_npc_slug(raw) == slug and slug):
                return c
    return None


def _has_estranged_tie(npc_slug: str, person_ties: Sequence[Mapping[str, Any]] | None) -> bool:
    if not npc_slug or not person_ties:
        return False
    for tie in person_ties:
        if not isinstance(tie, Mapping):
            continue
        t_type = str(tie.get("tie_type") or tie.get("relationship_type") or "").strip().lower()
        t_status = str(tie.get("status") or "active").strip().lower()
        t_end_reason = str(tie.get("end_reason") or "").strip().lower()
        if t_status in ("inactive", "resolved", "cleared"):
            continue
        is_romantic_break = t_type in ("partner", "spouse", "dating", "romantic") and t_end_reason in (
            "breakup",
            "divorce",
            "estranged",
        )
        if t_type not in _HOSTILE_ESTRANGED_TOKENS and not bool(tie.get("is_estranged")) and not is_romantic_break:
            continue
        pa = _canon_npc_slug(tie.get("person_a_key") or tie.get("person_a") or tie.get("npc_a"))
        pb = _canon_npc_slug(tie.get("person_b_key") or tie.get("person_b") or tie.get("npc_b"))
        if pa and pb:
            # Real social_ties rows connect two entities: ignore NPC-to-NPC procedural ties unless one side is the player.
            is_player_tie = (
                pa == "player"
                or pb == "player"
                or pa.startswith("player_")
                or pb.startswith("player_")
            )
            if not is_player_tie:
                continue
            other = pb if (pa == "player" or pa.startswith("player_")) else pa
            if other == npc_slug:
                return True
            continue
        for fld in ("npc_key", "target_npc", "target_key"):
            cand = _canon_npc_slug(tie.get(fld))
            if cand and cand == npc_slug:
                return True
    return False


def classify_callback_companion_status(
    npc_key: str,
    contacts: Sequence[Mapping[str, Any]] | None,
    *,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    """Classify a prior festival companion as `'warm'`, `'deceased'`, or `'estranged_or_hostile'`."""
    slug = _canon_npc_slug(npc_key)
    contact = _find_matching_contact(npc_key, contacts)
    if contact is not None:
        basic = contact.get("basic_info") if isinstance(contact.get("basic_info"), Mapping) else {}
        status = str(contact.get("status") or basic.get("status") or "").strip().lower()
        if (
            status in _DECEASED_STATUSES
            or bool(contact.get("is_deceased"))
            or bool(contact.get("is_dead"))
            or bool(basic.get("deceased"))
            or contact.get("is_alive") is False
            or contact.get("is_alive") == 0
        ):
            return "deceased"

        track = str(
            contact.get("track")
            or contact.get("relationship_track")
            or basic.get("track")
            or ""
        ).strip().lower()
        rel_role = str(
            contact.get("relationship_role")
            or basic.get("relationship_role")
            or ""
        ).strip().lower()
        raw_score = contact.get("relationship_score")
        if raw_score is None:
            raw_score = contact.get("affinity_score")
        if raw_score is None:
            raw_score = contact.get("affinity")
        try:
            score = int(raw_score or 0)
        except (TypeError, ValueError):
            score = 0
        if (
            status in _HOSTILE_ESTRANGED_TOKENS
            or track in _HOSTILE_ESTRANGED_TOKENS
            or rel_role in _HOSTILE_ESTRANGED_TOKENS
            or bool(contact.get("is_hostile"))
            or bool(contact.get("is_estranged"))
            or bool(contact.get("ex_partner"))
            or bool(basic.get("estranged"))
            or bool(basic.get("ex_partner"))
            or score < 0
        ):
            return "estranged_or_hostile"

    if _has_estranged_tie(slug, person_ties):
        return "estranged_or_hostile"
    return "warm"


def select_festival_memory_companions(
    *,
    interacted_npcs: Sequence[Any] | None = (),
    party_companions: Sequence[Any] | None = (),
    gifted_npcs: Sequence[Any] | None = (),
    commitment_npcs: Sequence[Any] | None = (),
    present_npcs: Sequence[Any] | None = (),
    contacts: Sequence[Mapping[str, Any]] | None = (),
    at_festival_hub: bool = False,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
) -> List[Dict[str, str]]:
    """Select up to 3 high-signal companions captured for a festival turn without noise."""
    selected: List[Dict[str, str]] = []
    seen_slugs: set[str] = set()

    def _try_add(raw_entry: Any, signal: str) -> None:
        if len(selected) >= MAX_FESTIVAL_MEMORY_COMPANIONS:
            return
        if isinstance(raw_entry, Mapping):
            disp = str(raw_entry.get("name") or raw_entry.get("display_name") or raw_entry.get("npc_key") or "").strip()
            raw_key = str(raw_entry.get("npc_id") or raw_entry.get("npc_key") or disp).strip()
            rec_hint: Mapping[str, Any] | None = raw_entry
        else:
            disp = str(raw_entry or "").strip()
            raw_key = disp
            rec_hint = _find_matching_contact(disp, contacts)
        if not disp or _is_unnamed_actor(disp, rec_hint):
            return
        slug = _canon_npc_slug(raw_key or disp)
        if not slug or slug in seen_slugs:
            return
        if (
            classify_callback_companion_status(slug, contacts, person_ties=person_ties) != "warm"
            or classify_callback_companion_status(disp, contacts, person_ties=person_ties) != "warm"
        ):
            return
        c_match = _find_matching_contact(raw_key or disp, contacts)
        canon_name = str((c_match or {}).get("name") or disp).strip()
        canon_key = str((c_match or {}).get("npc_id") or (c_match or {}).get("npc_key") or slug).strip()
        seen_slugs.add(slug)
        if canon_name:
            seen_slugs.add(_canon_npc_slug(canon_name))
        selected.append(
            {
                "npc_key": canon_key[:80],
                "name": canon_name[:80],
                "signal": str(signal)[:32],
            }
        )

    for g_npc in gifted_npcs or ():
        _try_add(g_npc, "gift")
    for c_npc in commitment_npcs or ():
        _try_add(c_npc, "rendezvous")
    for i_npc in interacted_npcs or ():
        _try_add(i_npc, "interaction")
    for p_npc in party_companions or ():
        _try_add(p_npc, "party")

    if not selected and at_festival_hub and present_npcs:
        ranked_hub: List[tuple[int, str, Mapping[str, Any] | str]] = []
        for idx, pn in enumerate(present_npcs):
            if isinstance(pn, Mapping):
                nm = str(pn.get("name") or pn.get("npc_key") or "").strip()
                if not nm or _is_unnamed_actor(nm, pn):
                    continue
                c_hit = _find_matching_contact(nm, contacts)
                raw_aff = (c_hit or {}).get("relationship_score", (c_hit or {}).get("affinity", pn.get("affinity", pn.get("relationship_score", 0))))
                try:
                    aff = int(raw_aff or 0)
                except (TypeError, ValueError):
                    aff = 0
                ranked_hub.append((aff, nm, pn))
            elif isinstance(pn, str) and pn.strip() and not _is_unnamed_actor(pn.strip()):
                c_hit = _find_matching_contact(pn.strip(), contacts)
                try:
                    aff = int((c_hit or {}).get("relationship_score") or 0)
                except (TypeError, ValueError):
                    aff = 0
                ranked_hub.append((aff, pn.strip(), pn.strip()))
        ranked_hub.sort(key=lambda item: (-item[0], item[1].lower()))
        for _aff, _nm, pn_obj in ranked_hub:
            _try_add(pn_obj, "festival_hub")
            if selected:
                break

    return selected[:MAX_FESTIVAL_MEMORY_COMPANIONS]


def _sanitize_memory_entry(raw_key: str, raw_val: Any) -> Optional[Tuple[str, Dict[str, Any]]]:
    if not isinstance(raw_val, Mapping):
        return None
    fid = str(raw_val.get("festival_id") or "").strip()[:80]
    raw_yr = raw_val.get("year")
    if not fid and ":" in str(raw_key or ""):
        yr_part, fid_part = str(raw_key).split(":", 1)
        if raw_yr is None and yr_part.strip().isdigit():
            raw_yr = int(yr_part.strip())
        if not fid:
            fid = fid_part.strip()[:80]
    try:
        yr = max(1, min(9999, int(raw_yr or 1)))
    except (TypeError, ValueError):
        return None
    if not fid:
        return None
    season = normalize_season_key(raw_val.get("season"))
    try:
        dos = max(1, min(28, int(raw_val.get("day_of_season") or 1)))
    except (TypeError, ValueError):
        dos = 1
    try:
        total_day = max(1, int(raw_val.get("total_day") or 1))
    except (TypeError, ValueError):
        total_day = 1
    try:
        turns_played = max(1, int(raw_val.get("turns_played") or 1))
    except (TypeError, ValueError):
        turns_played = 1

    clean_companions: List[Dict[str, str]] = []
    seen_comp: set[str] = set()
    for comp in (raw_val.get("companions") or ()):
        if len(clean_companions) >= MAX_FESTIVAL_MEMORY_COMPANIONS:
            break
        if isinstance(comp, Mapping):
            c_name = str(comp.get("name") or comp.get("npc_key") or "").strip()[:80]
            c_key = str(comp.get("npc_key") or _canon_npc_slug(c_name)).strip()[:80]
            c_sig = str(comp.get("signal") or "interaction").strip()[:32]
        elif isinstance(comp, str) and comp.strip():
            c_name = comp.strip()[:80]
            c_key = _canon_npc_slug(c_name)[:80]
            c_sig = "interaction"
        else:
            continue
        slug = _canon_npc_slug(c_key or c_name)
        if not c_name or not slug or slug in seen_comp:
            continue
        seen_comp.add(slug)
        clean_companions.append({"npc_key": c_key or slug, "name": c_name, "signal": c_sig})

    clean_bounties: List[str] = []
    seen_b: set[str] = set()
    for b in (raw_val.get("completed_bounties") or ()):
        if len(clean_bounties) >= MAX_FESTIVAL_MEMORY_BOUNTIES:
            break
        b_str = str(b or "").strip()[:100]
        if b_str and b_str.lower() not in seen_b:
            seen_b.add(b_str.lower())
            clean_bounties.append(b_str)

    titles_raw = raw_val.get("titles")
    clean_titles: Dict[str, str] = {}
    if isinstance(titles_raw, Mapping):
        for tk, tv in titles_raw.items():
            tk_clean = str(tk or "").strip().lower()[:8]
            tv_clean = str(tv or "").strip()[:100]
            if tk_clean in ("en", "pl", "ms", "zh", "de") and tv_clean:
                clean_titles[tk_clean] = tv_clean

    canonical_key = make_festival_memory_key(yr, fid)
    return canonical_key, {
        "year": yr,
        "season": season,
        "day_of_season": dos,
        "total_day": total_day,
        "festival_id": fid,
        "festival_title": str(raw_val.get("festival_title") or fid).strip()[:100],
        "titles": clean_titles,
        "kind": str(raw_val.get("kind") or "landmark").strip()[:24],
        "is_occult": bool(raw_val.get("is_occult")),
        "emoji": str(raw_val.get("emoji") or "🎉").strip()[:12],
        "companions": clean_companions,
        "completed_bounties": clean_bounties,
        "solo": bool(raw_val.get("solo")) and not clean_companions,
        "location": str(raw_val.get("location") or "").strip()[:100],
        "turns_played": turns_played,
    }


def sanitize_festival_memories_map(
    raw_memories: Any,
    *,
    current_year: Optional[int] = None,
) -> Dict[str, Dict[str, Any]]:
    """Sanitize and bound `calendar_state['festival_memories']` for safe storage and save/load."""
    if not isinstance(raw_memories, Mapping):
        return {}
    min_year = (
        max(1, int(current_year) - FESTIVAL_MEMORY_RETENTION_YEARS)
        if current_year is not None
        else 1
    )
    sanitized: Dict[str, Dict[str, Any]] = {}
    for k_raw, v_raw in raw_memories.items():
        pair = _sanitize_memory_entry(str(k_raw or ""), v_raw)
        if pair is None:
            continue
        key_c, entry = pair
        if int(entry["year"]) < min_year:
            continue
        sanitized[key_c] = entry

    if len(sanitized) > MAX_FESTIVAL_MEMORIES:
        ordered = sorted(
            sanitized.items(),
            key=lambda kv: (-int(kv[1]["year"]), -int(kv[1]["total_day"]), kv[0]),
        )[:MAX_FESTIVAL_MEMORIES]
        sanitized = dict(ordered)
    return sanitized


def record_festival_memory_entry(
    calendar_state: Mapping[str, Any] | str | None,
    calendar_date: Mapping[str, Any],
    festival_event: Mapping[str, Any],
    *,
    companions: Sequence[Mapping[str, Any] | str] = (),
    completed_bounties: Sequence[str] = (),
    location: str = "",
    is_temporal_stasis: bool = False,
) -> Tuple[Dict[str, Any], bool]:
    """Upsert a bounded Festival Memory entry for an actively played mortal-realm festival turn."""
    state = parse_calendar_state(calendar_state)
    next_state = copy.deepcopy(state)
    if is_temporal_stasis or not isinstance(festival_event, Mapping):
        return next_state, False

    ev_kind = str(festival_event.get("kind") or "").strip().lower()
    fid = str(festival_event.get("id") or "").strip()[:80]
    if ev_kind not in ("landmark", "occult") or bool(festival_event.get("is_masked_omen")) or not fid:
        return next_state, False

    curr_year = max(1, int(calendar_date.get("year") or 1))
    curr_season = normalize_season_key(calendar_date.get("season"))
    curr_dos = max(1, min(28, int(calendar_date.get("day_of_season") or 1)))
    curr_total_day = max(1, int(calendar_date.get("total_day") or 1))

    existing_map = sanitize_festival_memories_map(next_state.get("festival_memories"), current_year=curr_year)
    mem_key = make_festival_memory_key(curr_year, fid)
    prev_entry = existing_map.get(mem_key)

    merged_companions: List[Dict[str, str]] = []
    seen_slugs: set[str] = set()
    for src_list in ((prev_entry or {}).get("companions") or (), companions or ()):
        for comp in src_list:
            if len(merged_companions) >= MAX_FESTIVAL_MEMORY_COMPANIONS:
                break
            if isinstance(comp, Mapping):
                nm = str(comp.get("name") or comp.get("npc_key") or "").strip()[:80]
                nk = str(comp.get("npc_key") or _canon_npc_slug(nm)).strip()[:80]
                sig = str(comp.get("signal") or "interaction").strip()[:32]
            elif isinstance(comp, str) and comp.strip():
                nm = comp.strip()[:80]
                nk = _canon_npc_slug(nm)[:80]
                sig = "interaction"
            else:
                continue
            slug = _canon_npc_slug(nk or nm)
            if not nm or not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            merged_companions.append({"npc_key": nk or slug, "name": nm, "signal": sig})

    merged_bounties: List[str] = []
    seen_b: set[str] = set()
    for b_src in ((prev_entry or {}).get("completed_bounties") or (), completed_bounties or ()):
        for b in b_src:
            if len(merged_bounties) >= MAX_FESTIVAL_MEMORY_BOUNTIES:
                break
            b_clean = str(b or "").strip()[:100]
            if b_clean and b_clean.lower() not in seen_b:
                seen_b.add(b_clean.lower())
                merged_bounties.append(b_clean)

    raw_titles = festival_event.get("titles")
    clean_titles: Dict[str, str] = {}
    if isinstance(raw_titles, Mapping):
        for tk, tv in raw_titles.items():
            tk_c = str(tk or "").strip().lower()[:8]
            tv_c = str(tv or "").strip()[:100]
            if tk_c in ("en", "pl", "ms", "zh", "de") and tv_c:
                clean_titles[tk_c] = tv_c

    loc_clean = str(location or (prev_entry or {}).get("location") or "").strip()[:100]
    new_entry: Dict[str, Any] = {
        "year": curr_year,
        "season": curr_season,
        "day_of_season": curr_dos,
        "total_day": curr_total_day,
        "festival_id": fid,
        "festival_title": str(festival_event.get("title") or (prev_entry or {}).get("festival_title") or fid).strip()[:100],
        "titles": clean_titles or dict((prev_entry or {}).get("titles") or {}),
        "kind": ev_kind,
        "is_occult": bool(festival_event.get("is_occult")),
        "emoji": str(festival_event.get("emoji") or (prev_entry or {}).get("emoji") or "🎉").strip()[:12],
        "companions": merged_companions,
        "completed_bounties": merged_bounties,
        "solo": len(merged_companions) == 0,
        "location": loc_clean,
        "turns_played": int((prev_entry or {}).get("turns_played") or 0) + 1,
    }
    existing_map[mem_key] = new_entry
    next_state["festival_memories"] = sanitize_festival_memories_map(existing_map, current_year=curr_year)
    return next_state, True


def find_prior_festival_memory(
    calendar_state: Mapping[str, Any] | str | None,
    festival_id: str,
    current_year: int,
) -> Optional[Dict[str, Any]]:
    """Return the most recent prior recorded memory for `festival_id` (preferring `year - 1`, else latest earlier year)."""
    target_fid = str(festival_id or "").strip()
    curr_yr = max(1, int(current_year or 1))
    if not target_fid or curr_yr <= 1:
        return None
    state = parse_calendar_state(calendar_state)
    memories = sanitize_festival_memories_map(state.get("festival_memories"))
    if not memories:
        return None
    exact_prev = memories.get(make_festival_memory_key(curr_yr - 1, target_fid))
    if exact_prev is not None:
        return dict(exact_prev)

    best_entry: Optional[Dict[str, Any]] = None
    best_year = 0
    for entry in memories.values():
        if str(entry.get("festival_id") or "").strip() != target_fid:
            continue
        ey = int(entry.get("year") or 0)
        if 0 < ey < curr_yr and ey > best_year:
            best_year = ey
            best_entry = dict(entry)
    return best_entry


def build_festival_callback_prompt_cue(
    prior_memory: Mapping[str, Any] | None,
    current_year: int,
    contacts: Sequence[Mapping[str, Any]] | None = (),
    *,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
    lang: str = "en",
) -> str:
    """Build a Year-2+ relationship-guarded callback cue without mutating historical memory."""
    if not isinstance(prior_memory, Mapping):
        return ""
    prev_year = int(prior_memory.get("year") or 0)
    curr_yr = max(1, int(current_year or 1))
    if prev_year <= 0 or prev_year >= curr_yr:
        return ""

    norm_lang = str(lang or "en").strip().lower().split("-")[0]
    fest_title = _resolve_localized_festival_title(
        {"id": prior_memory.get("festival_id"), "title": prior_memory.get("festival_title"), "titles": prior_memory.get("titles")},
        norm_lang,
    )
    when_label = "last year" if (curr_yr - prev_year) == 1 else f"Year {prev_year}"

    warm_names: List[str] = []
    deceased_names: List[str] = []
    had_raw_companions = False
    for comp in prior_memory.get("companions") or ():
        if not isinstance(comp, Mapping):
            continue
        c_key = str(comp.get("npc_key") or comp.get("name") or "").strip()
        c_name = str(comp.get("name") or c_key).strip()
        if not c_name:
            continue
        had_raw_companions = True
        rel_status = classify_callback_companion_status(
            c_key or c_name,
            contacts,
            person_ties=person_ties,
        )
        if rel_status == "warm":
            c_match = _find_matching_contact(c_key or c_name, contacts)
            disp = str((c_match or {}).get("name") or c_name).strip()
            if disp and disp not in warm_names:
                warm_names.append(disp)
        elif rel_status == "deceased":
            c_match = _find_matching_contact(c_key or c_name, contacts)
            disp = str((c_match or {}).get("name") or c_name).strip()
            if disp and disp not in deceased_names:
                deceased_names.append(disp)
        # estranged_or_hostile: omitted intentionally from warm nostalgic callbacks

    bounties = [str(b).strip() for b in (prior_memory.get("completed_bounties") or ()) if str(b).strip()]
    parts: List[str] = []
    if warm_names:
        parts.append(f"During {fest_title} in {when_label}, you shared the celebration with {', '.join(warm_names[:3])}.")
    elif bool(prior_memory.get("solo")) and not had_raw_companions:
        parts.append(f"You attended {fest_title} quietly on your own back in {when_label}.")

    if deceased_names:
        parts.append(
            f"Since {when_label}, {', '.join(deceased_names[:2])} has passed; allow a brief, quiet moment of remembrance if fitting."
        )

    if bounties:
        parts.append(f"Notable accomplishment remembered from {when_label}: {bounties[0]}.")

    if not parts:
        return ""
    return _sanitize_narrative_cue(" ".join(parts))


def resolve_festival_memories_for_year(
    calendar_state: Mapping[str, Any] | str | None,
    target_year: int,
    *,
    today_date: Optional[Mapping[str, Any]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Return past/played festival scrapbook entries for `target_year` indexed by `f'{season}:{day_of_season}'`."""
    state = parse_calendar_state(calendar_state)
    memories = sanitize_festival_memories_map(state.get("festival_memories"))
    if not memories:
        return {}

    ty = max(1, int(target_year or 1))
    today_tuple: Optional[Tuple[int, int, int]] = None
    if isinstance(today_date, Mapping) and today_date.get("year") is not None:
        t_y = int(today_date.get("year") or 1)
        t_s = int(
            today_date["season_index"]
            if today_date.get("season_index") is not None
            else _SEASON_INDEX_MAP.get(normalize_season_key(today_date.get("season")), 0)
        )
        t_d = int(today_date.get("day_of_season") or 1)
        today_tuple = (t_y, t_s, t_d)

    by_sday: Dict[str, List[Dict[str, Any]]] = {}
    for entry in memories.values():
        ey = int(entry.get("year") or 1)
        if ey != ty:
            continue
        es_key = normalize_season_key(entry.get("season"))
        es_idx = _SEASON_INDEX_MAP.get(es_key, 0)
        edos = int(entry.get("day_of_season") or 1)
        if today_tuple is not None and (ey, es_idx, edos) > today_tuple:
            continue
        bucket = f"{es_key}:{edos}"
        by_sday.setdefault(bucket, []).append(copy.deepcopy(entry))

    for bucket in by_sday:
        by_sday[bucket].sort(key=lambda item: (str(item.get("kind") or ""), str(item.get("festival_id") or "")))
    return by_sday


__all__ = [
    "FESTIVAL_MEMORY_RETENTION_YEARS",
    "MAX_FESTIVAL_MEMORIES",
    "MAX_FESTIVAL_MEMORY_BOUNTIES",
    "MAX_FESTIVAL_MEMORY_COMPANIONS",
    "build_festival_callback_prompt_cue",
    "classify_callback_companion_status",
    "find_prior_festival_memory",
    "make_festival_memory_key",
    "record_festival_memory_entry",
    "resolve_festival_memories_for_year",
    "sanitize_festival_memories_map",
    "select_festival_memory_companions",
]
