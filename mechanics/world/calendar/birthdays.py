"""Pure deterministic NPC birthday computation and relationship/household visibility filters."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

from .calendar_engine import _season_entry
from .constants import (
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)

_DECEASED_STATUSES = frozenset({"deceased", "dead", "killed", "perished"})
_FAMILY_RELATION_TOKENS = ("spouse", "husband", "wife", "partner", "parent", "mother", "father", "mom", "dad", "sibling", "brother", "sister", "child", "son", "daughter", "family", "household")


def resolve_birthday_seed(
    session_id: int,
    calendar_state: Mapping[str, Any] | str | None = None,
) -> int:
    """Return immutable `calendar_state['birthday_seed']` if present and positive, else `session_id`."""
    state = parse_calendar_state(calendar_state)
    raw_seed = state.get("birthday_seed")
    if raw_seed is not None and not isinstance(raw_seed, bool):
        try:
            parsed = int(raw_seed)
            if parsed > 0:
                return parsed
        except (TypeError, ValueError):
            pass
    try:
        return int(session_id or 0)
    except (TypeError, ValueError):
        return 0


def compute_npc_birthday(
    session_id: int,
    npc_key: str,
    season_length: int = DEFAULT_SEASON_LENGTH,
    *,
    birthday_seed: Optional[int] = None,
) -> Dict[str, Any]:
    """Compute a deterministic proportional birthday `(season, day_of_season)` from `(birthday_seed|session_id, npc_key)`."""
    if birthday_seed is not None and not isinstance(birthday_seed, bool):
        try:
            seed_num = int(birthday_seed)
            sid = seed_num if seed_num > 0 else int(session_id or 0)
        except (TypeError, ValueError):
            sid = int(session_id or 0)
    else:
        sid = int(session_id or 0)
    canon_npc = re.sub(r"[\s_]+", "_", str(npc_key or "").strip().lower())
    slen = normalize_season_length(season_length)

    h = hashlib.blake2b(digest_size=16)
    h.update(f"hikayat_bday:{sid}:{canon_npc}".encode("utf-8", errors="replace"))
    digest = h.digest()
    raw_season = int.from_bytes(digest[:8], "big")
    raw_frac = int.from_bytes(digest[8:], "big")

    season_index = raw_season % len(SEASONS)
    season = SEASONS[season_index]
    frac = raw_frac / float(1 << 64)
    day_of_season = 1 + min(slen - 1, int(frac * slen))
    entry = _season_entry(season)

    return {
        "npc_key": str(npc_key or "").strip() or canon_npc,
        "canon_npc_key": canon_npc,
        "season": season,
        "season_index": season_index,
        "season_name": str(entry.get("name") or season.capitalize()),
        "day_of_season": day_of_season,
        "season_length": slen,
    }


def _is_deceased_contact(contact: Mapping[str, Any]) -> bool:
    status = str(contact.get("status") or "").strip().lower()
    if status in _DECEASED_STATUSES:
        return True
    if bool(contact.get("is_deceased")) or bool(contact.get("is_dead")):
        return True
    if contact.get("is_alive") is False or contact.get("is_alive") == 0:
        return True
    return False


def _is_household_member(contact: Mapping[str, Any], *, player_household_id: Optional[int] = None) -> bool:
    if bool(contact.get("is_household_member")) or bool(contact.get("in_player_household")):
        return True
    if player_household_id is not None and contact.get("household_id") is not None:
        try:
            if int(contact["household_id"]) == int(player_household_id) and int(player_household_id) > 0:
                return True
        except (TypeError, ValueError):
            pass
    rel_text = " ".join(
        str(contact.get(k) or "")
        for k in ("household_role", "relation", "relationship_role", "family_role")
    ).strip().lower()
    if rel_text and any(tok in rel_text for tok in _FAMILY_RELATION_TOKENS):
        return True
    extra = contact.get("extra_json") or contact.get("extra")
    if isinstance(extra, str) and extra.strip():
        try:
            extra = json.loads(extra)
        except Exception:
            extra = None
    if isinstance(extra, Mapping):
        if bool(extra.get("is_household_member")):
            return True
        if player_household_id is not None and extra.get("household_id") is not None:
            try:
                if int(extra["household_id"]) == int(player_household_id) and int(player_household_id) > 0:
                    return True
            except (TypeError, ValueError):
                pass
    return False


def is_contact_birthday_visible(
    contact: Mapping[str, Any],
    *,
    player_household_id: Optional[int] = None,
) -> bool:
    """Return True iff the living contact's birthday should surface on calendar/HUD (`score >= 10`, romantic, or household)."""
    if not isinstance(contact, Mapping) or _is_deceased_contact(contact):
        return False

    name = str(contact.get("npc_key") or contact.get("npc_id") or contact.get("name") or "").strip()
    if not name:
        return False

    if _is_household_member(contact, player_household_id=player_household_id):
        return True

    track = str(contact.get("track") or contact.get("relationship_track") or "").strip().lower()
    if track == "romantic":
        return True

    raw_score = contact.get("relationship_score")
    if raw_score is None:
        raw_score = contact.get("affinity_score")
    try:
        score = int(raw_score or 0)
    except (TypeError, ValueError):
        score = 0
    return score >= 10


def resolve_visible_birthdays_for_year(
    session_id: int,
    contacts: Sequence[Mapping[str, Any]] | None,
    season_length: int = DEFAULT_SEASON_LENGTH,
    *,
    player_household_id: Optional[int] = None,
    birthday_seed: Optional[int] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Return visible NPC birthdays indexed by `f'{season}:{day_of_season}'`."""
    slen = normalize_season_length(season_length)
    by_day: Dict[str, List[Dict[str, Any]]] = {}
    seen_npc: set[str] = set()

    for c in contacts or ():
        if not is_contact_birthday_visible(c, player_household_id=player_household_id):
            continue
        npc_key = str(c.get("npc_key") or c.get("npc_id") or c.get("name") or "").strip()
        canon = re.sub(r"[\s_]+", "_", npc_key.lower()) if npc_key else ""
        if not canon or canon in seen_npc:
            continue
        seen_npc.add(canon)
        bday = compute_npc_birthday(session_id, npc_key, season_length=slen, birthday_seed=birthday_seed)
        display_name = str(c.get("display_name") or c.get("name") or npc_key).strip()
        entry = {
            **bday,
            "name": display_name,
            "npc_key": npc_key,
            "role": str(c.get("role") or ""),
            "track": str(c.get("track") or "platonic"),
            "relationship_score": int(c.get("relationship_score") or 0),
        }
        bucket_key = f"{bday['season']}:{bday['day_of_season']}"
        by_day.setdefault(bucket_key, []).append(entry)

    for key in by_day:
        by_day[key].sort(key=lambda item: (-int(item.get("relationship_score") or 0), item["canon_npc_key"]))
    return by_day


def resolve_birthdays_for_date(
    session_id: int,
    calendar_date: Mapping[str, Any],
    contacts: Sequence[Mapping[str, Any]] | None,
    *,
    player_household_id: Optional[int] = None,
    birthday_seed: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Return all visible NPC birthdays falling on `calendar_date`."""
    slen = normalize_season_length(calendar_date.get("season_length") or DEFAULT_SEASON_LENGTH)
    season = normalize_season_key(calendar_date.get("season"))
    dos = max(1, min(slen, int(calendar_date.get("day_of_season") or 1)))
    yearly = resolve_visible_birthdays_for_year(
        session_id,
        contacts,
        season_length=slen,
        player_household_id=player_household_id,
        birthday_seed=birthday_seed,
    )
    return list(yearly.get(f"{season}:{dos}") or [])


__all__ = [
    "compute_npc_birthday",
    "is_contact_birthday_visible",
    "resolve_birthday_seed",
    "resolve_birthdays_for_date",
    "resolve_visible_birthdays_for_year",
]
