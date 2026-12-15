"""Pure Layer-2 validation, clamping, recurring resolution, and sanitization for UI-only Personal Calendar Pins."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from mechanics.system.text_bounds import CALENDAR_MAX_PINS_PER_USER, CALENDAR_PIN_TEXT_MAX

from .calendar_engine import resolve_calendar_date
from .constants import (
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    VALID_SEASON_LENGTHS,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]+")


def clean_pin_text(raw_text: Any, *, strict: bool = False) -> str:
    """Normalize personal calendar pin text without mutating visible user prose; enforces 80-char bound."""
    text = _CONTROL_CHAR_RE.sub(" ", "" if raw_text is None else str(raw_text))
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        if strict:
            raise ValueError("Pin reminder text cannot be empty.")
        return ""
    if len(text) > CALENDAR_PIN_TEXT_MAX:
        if strict:
            raise ValueError(f"Pin reminder text must be at most {CALENDAR_PIN_TEXT_MAX} characters.")
        return text[:CALENDAR_PIN_TEXT_MAX].rstrip()
    return text


def validate_and_normalize_pin_payload(
    year: Any,
    season: Any,
    day_of_season: Any,
    text: Any,
    *,
    recurring: Any = False,
    season_length: int = DEFAULT_SEASON_LENGTH,
    origin_season_length: Any = None,
    pin_id: str = "",
    strict: bool = True,
) -> Dict[str, Any]:
    """Validate and normalize a personal calendar pin payload."""
    clean_text = clean_pin_text(text, strict=strict)
    if not clean_text:
        raise ValueError("Pin reminder text cannot be empty.")

    if isinstance(year, bool) or year is None:
        if strict:
            raise ValueError("Pin year must be a valid integer between 1 and 9999.")
        parsed_year = 1
    else:
        try:
            parsed_year = int(year)
        except (TypeError, ValueError) as exc:
            if strict:
                raise ValueError("Pin year must be a valid integer between 1 and 9999.") from exc
            parsed_year = 1
    if strict and not (1 <= parsed_year <= 9999):
        raise ValueError("Pin year must be between 1 and 9999.")
    parsed_year = max(1, min(9999, parsed_year))

    raw_season_str = str(season or "").strip().lower()
    if strict and raw_season_str not in SEASONS:
        raise ValueError(f"Pin season must be one of: {', '.join(SEASONS)}.")
    norm_season = normalize_season_key(raw_season_str)

    if origin_season_length is not None:
        if isinstance(origin_season_length, bool):
            if strict:
                raise ValueError("Invalid season length for calendar pin.")
            eff_origin_slen = normalize_season_length(season_length)
        else:
            try:
                cand_slen = int(origin_season_length)
            except (TypeError, ValueError) as exc:
                if strict:
                    raise ValueError("Invalid season length for calendar pin.") from exc
                cand_slen = normalize_season_length(season_length)
            if strict and cand_slen not in VALID_SEASON_LENGTHS:
                raise ValueError("origin_season_length must be 14, 21, or 28.")
            eff_origin_slen = normalize_season_length(cand_slen)
    else:
        eff_origin_slen = normalize_season_length(season_length)

    if isinstance(day_of_season, bool) or day_of_season is None:
        if strict:
            raise ValueError("Pin day_of_season must be an integer.")
        parsed_day = 1
    else:
        try:
            parsed_day = int(day_of_season)
        except (TypeError, ValueError) as exc:
            if strict:
                raise ValueError("Pin day_of_season must be an integer.") from exc
            parsed_day = 1
    if strict and not (1 <= parsed_day <= eff_origin_slen):
        raise ValueError(f"Pin day_of_season must be between 1 and {eff_origin_slen}.")
    parsed_day = max(1, min(eff_origin_slen, parsed_day))

    clean_id = str(pin_id or "").strip()[:64]
    out: Dict[str, Any] = {
        "year": parsed_year,
        "season": norm_season,
        "day_of_season": parsed_day,
        "text": clean_text,
        "recurring": bool(recurring),
        "origin_season_length": eff_origin_slen,
    }
    if clean_id:
        out["id"] = clean_id
    return out


def clamp_pin_day_for_season_length(pin: Mapping[str, Any], target_season_length: int) -> int:
    """Safely clamp a pin's `day_of_season` when active `season_length` shrinks."""
    slen = normalize_season_length(target_season_length)
    try:
        raw_day = int(pin.get("day_of_season") or 1)
    except (TypeError, ValueError):
        raw_day = 1
    return max(1, min(slen, raw_day))


def pin_matches_year(pin: Mapping[str, Any], target_year: int) -> bool:
    """Return True if a personal pin falls in `target_year` (recurring matches `target_year >= start_year`)."""
    ty = max(1, int(target_year or 1))
    try:
        start_y = max(1, int(pin.get("year") or 1))
    except (TypeError, ValueError):
        start_y = 1
    if bool(pin.get("recurring")):
        return ty >= start_y
    return ty == start_y


def _sanitize_single_user_pins(norm_uid: str, pin_list: Any) -> List[Dict[str, Any]]:
    """Sanitize one user's raw pin list with strict count (30) and text (80) caps."""
    if not isinstance(pin_list, Sequence) or isinstance(pin_list, (str, bytes)):
        return []
    seen_ids: set[str] = set()
    user_pins: List[Dict[str, Any]] = []
    for idx, item in enumerate(pin_list):
        if len(user_pins) >= CALENDAR_MAX_PINS_PER_USER:
            break
        if not isinstance(item, Mapping):
            continue
        try:
            norm_item = validate_and_normalize_pin_payload(
                item.get("year", 1),
                item.get("season", "spring"),
                item.get("day_of_season", 1),
                item.get("text", ""),
                recurring=bool(item.get("recurring")),
                origin_season_length=item.get("origin_season_length", DEFAULT_SEASON_LENGTH),
                pin_id=str(item.get("id") or f"pin_{norm_uid}_{idx + 1}"),
                strict=False,
            )
        except ValueError:
            continue
        pid = str(norm_item.get("id") or f"pin_{norm_uid}_{idx + 1}")
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        norm_item["id"] = pid
        user_pins.append(norm_item)
    return user_pins


def _sanitize_pins_for_user_id(raw_pins: Any, uid_int: int) -> List[Dict[str, Any]]:
    """Sanitize and return only `uid_int`'s bucket from `calendar_state['pins']`."""
    if not isinstance(raw_pins, Mapping) or uid_int <= 0:
        return []
    uid_key = str(uid_int)
    raw_bucket = raw_pins.get(uid_key)
    if raw_bucket is None and uid_int in raw_pins:
        raw_bucket = raw_pins.get(uid_int)
    if raw_bucket is None:
        for uid_raw, pin_list in raw_pins.items():
            uid_s = str(uid_raw or "").strip()
            if uid_s.isdigit() and int(uid_s) == uid_int:
                raw_bucket = pin_list
    if raw_bucket is None:
        return []
    return _sanitize_single_user_pins(uid_key, raw_bucket)


def sanitize_pins_map(raw_pins: Any) -> Dict[str, List[Dict[str, Any]]]:
    """Sanitize `calendar_state['pins']` per user with strict count (30) and text (80) caps."""
    if not isinstance(raw_pins, Mapping):
        return {}
    clean_map: Dict[str, List[Dict[str, Any]]] = {}
    for uid_raw, pin_list in raw_pins.items():
        uid_str = str(uid_raw or "").strip()
        if not uid_str.isdigit() or int(uid_str) <= 0 or not isinstance(pin_list, Sequence) or isinstance(pin_list, (str, bytes)):
            continue
        norm_uid = str(int(uid_str))
        user_pins = _sanitize_single_user_pins(norm_uid, pin_list)
        if user_pins:
            clean_map[norm_uid] = user_pins
    return clean_map


def _project_pin_for_year(pin: Mapping[str, Any], target_year: int, season_length: int) -> Dict[str, Any]:
    resolved_dos = clamp_pin_day_for_season_length(pin, season_length)
    return {
        "id": str(pin.get("id") or ""),
        "year": int(pin.get("year") or 1),
        "display_year": int(target_year),
        "season": normalize_season_key(pin.get("season")),
        "day_of_season": int(pin.get("day_of_season") or 1),
        "resolved_day_of_season": resolved_dos,
        "text": str(pin.get("text") or ""),
        "recurring": bool(pin.get("recurring")),
        "origin_season_length": normalize_season_length(pin.get("origin_season_length")),
    }


def resolve_user_pins_for_year(
    calendar_state: Mapping[str, Any] | str | None,
    user_id: int,
    target_year: int,
    season_length: int = DEFAULT_SEASON_LENGTH,
) -> Tuple[Dict[str, List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """Return `(pins_by_season_day, raw_user_pins)` strictly scoped to `user_id`."""
    uid_int = int(user_id or 0)
    if uid_int <= 0:
        return {}, []
    state = parse_calendar_state(calendar_state)
    user_pins = _sanitize_pins_for_user_id(state.get("pins"), uid_int)
    if not user_pins:
        return {}, []

    slen = normalize_season_length(season_length)
    ty = max(1, int(target_year or 1))
    by_sday: Dict[str, List[Dict[str, Any]]] = {}
    for pin in user_pins:
        if not pin_matches_year(pin, ty):
            continue
        proj = _project_pin_for_year(pin, ty, slen)
        sday_k = f"{proj['season']}:{proj['resolved_day_of_season']}"
        by_sday.setdefault(sday_k, []).append(proj)
    return by_sday, user_pins


def resolve_today_and_upcoming_7d_pins(
    calendar_state: Mapping[str, Any] | str | None,
    user_id: int,
    calendar_date: Mapping[str, Any],
    season_length: int = DEFAULT_SEASON_LENGTH,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return `(today_pins, upcoming_7d_pins)` for the requesting user without leaking to prompts or peers."""
    uid_int = int(user_id or 0)
    if uid_int <= 0:
        return [], []
    state = parse_calendar_state(calendar_state)
    user_pins = _sanitize_pins_for_user_id(state.get("pins"), uid_int)
    if not user_pins:
        return [], []

    slen = normalize_season_length(season_length or calendar_date.get("season_length"))
    curr_year = max(1, int(calendar_date.get("year") or 1))
    curr_season = normalize_season_key(calendar_date.get("season"))
    curr_dos = clamp_pin_day_for_season_length(
        {"day_of_season": calendar_date.get("day_of_season")},
        slen,
    )
    curr_total_day = max(1, int(calendar_date.get("total_day") or 1))

    today_pins: List[Dict[str, Any]] = []
    for pin in user_pins:
        if pin_matches_year(pin, curr_year):
            proj = _project_pin_for_year(pin, curr_year, slen)
            if proj["season"] == curr_season and proj["resolved_day_of_season"] == curr_dos:
                today_pins.append(proj)

    upcoming: List[Dict[str, Any]] = []
    for offset in range(1, 8):
        target_total = curr_total_day + offset
        d_obj = resolve_calendar_date(target_total, season_length=slen, calendar_state=state)
        dy = int(d_obj["year"])
        ds = normalize_season_key(d_obj["season"])
        ddos = int(d_obj["day_of_season"])
        for pin in user_pins:
            if not pin_matches_year(pin, dy):
                continue
            proj = _project_pin_for_year(pin, dy, slen)
            if proj["season"] == ds and proj["resolved_day_of_season"] == ddos:
                upcoming.append(
                    {
                        **proj,
                        "total_day": target_total,
                        "offset": offset,
                        "season_name": d_obj.get("season_name"),
                        "weekday_short": d_obj.get("weekday_short"),
                    }
                )

    return today_pins, upcoming


__all__ = [
    "clamp_pin_day_for_season_length",
    "clean_pin_text",
    "pin_matches_year",
    "resolve_today_and_upcoming_7d_pins",
    "resolve_user_pins_for_year",
    "sanitize_pins_map",
    "validate_and_normalize_pin_payload",
]
