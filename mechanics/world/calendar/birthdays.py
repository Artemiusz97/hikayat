"""Pure deterministic NPC birthday computation and relationship/household visibility filters."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

import localization

from .calendar_engine import _season_entry
from .constants import (
    DEFAULT_SEASON_LENGTH,
    SEASONS,
    VALID_SEASON_LENGTHS,
    normalize_season_key,
    normalize_season_length,
    parse_calendar_state,
)
from .weather_engine import resolve_overlay_profile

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
        except (TypeError, ValueError):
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


_CLEAR_BIRTHDAY_TOKENS = frozenset({"", "none", "null", "clear", "unset"})
_HOSTILE_ESTRANGED_BIRTHDAY_TOKENS = frozenset({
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
_UNSAFE_DROPBY_NODE_KEYWORDS = (
    "dungeon",
    "lair",
    "crypt",
    "catacomb",
    "abandoned",
    "incursion",
    "anomaly_site",
    "breach",
    "rift",
    "sewer",
    "boss",
    "combat_sim",
    "desire_room",
    "chemical_storage",
    "boiler_cellar",
    "prison",
    "cell_block",
    "forbidden",
    "restricted",
)
_UNSAFE_DROPBY_ACCESS_TIERS = frozenset({
    "restricted",
    "locked",
    "forbidden",
    "staff_only",
    "classified",
    "hostile",
    "stealth_required",
})
_BIRTHDAY_TREAT_MERCHANT_TYPES = frozenset({
    "cafe_merchant",
    "food_merchant",
    "tavern_merchant",
    "bakery_merchant",
})
_BIRTHDAY_TREAT_VENUE_KEYWORDS = (
    "cafe",
    "café",
    "coffee",
    "bakery",
    "patisserie",
    "roastery",
    "tea house",
    "tavern",
    "inn",
    "pub",
    "saloon",
    "cantina",
    "taproom",
    "bistro",
)


def _birthday_genre_bucket(scenario_key: str) -> str:
    prof = resolve_overlay_profile(scenario_key)
    if prof in ("post_apoc", "cyberpunk", "sci_fi"):
        return prof
    scen_low = str(scenario_key or "fantasy").strip().lower()
    if "steampunk" in scen_low:
        return "steampunk"
    if any(
        tok in scen_low
        for tok in ("high_school", "slice_of_life", "school", "modern", "anomalous", "urban")
    ):
        return "modern"
    return "fantasy"


def sanitize_player_birthday(
    raw_season: Any,
    raw_day: Any,
    raw_origin_season_length: Any = None,
    *,
    default_season_length: int = DEFAULT_SEASON_LENGTH,
    strict: bool = False,
) -> Optional[Dict[str, Any]]:
    """Validate and normalize a character's `(birthday_season, birthday_day, birthday_origin_season_length)`."""
    season_str = "" if raw_season is None else str(raw_season).strip().lower()
    day_is_empty = raw_day is None or (isinstance(raw_day, str) and str(raw_day).strip().lower() in _CLEAR_BIRTHDAY_TOKENS)
    season_is_empty = season_str in _CLEAR_BIRTHDAY_TOKENS

    if season_is_empty and day_is_empty:
        return None
    if season_is_empty or day_is_empty:
        if strict:
            raise ValueError("Both birthday_season and birthday_day must be provided together.")
        return None

    if season_str not in SEASONS:
        if strict:
            raise ValueError(f"birthday_season must be one of: {', '.join(SEASONS)}.")
        return None

    if raw_origin_season_length is not None and not (
        isinstance(raw_origin_season_length, str) and not raw_origin_season_length.strip()
    ):
        if isinstance(raw_origin_season_length, bool):
            if strict:
                raise ValueError("birthday_origin_season_length must be 14, 21, or 28.")
            origin_slen = normalize_season_length(default_season_length)
        else:
            try:
                cand_slen = int(raw_origin_season_length)
            except (TypeError, ValueError) as exc:
                if strict:
                    raise ValueError("birthday_origin_season_length must be 14, 21, or 28.") from exc
                cand_slen = normalize_season_length(default_season_length)
            if cand_slen not in VALID_SEASON_LENGTHS:
                if strict:
                    raise ValueError("birthday_origin_season_length must be 14, 21, or 28.")
                origin_slen = normalize_season_length(default_season_length)
            else:
                origin_slen = cand_slen
    else:
        origin_slen = normalize_season_length(default_season_length)

    if isinstance(raw_day, bool):
        if strict:
            raise ValueError("birthday_day must be an integer within the selected season length.")
        return None
    try:
        day_int = int(raw_day)
    except (TypeError, ValueError) as exc:
        if strict:
            raise ValueError("birthday_day must be an integer within the selected season length.") from exc
        return None

    if day_int < 1 or day_int > origin_slen:
        if strict:
            raise ValueError(f"birthday_day must be between 1 and {origin_slen}.")
        day_int = max(1, min(origin_slen, day_int))

    return {
        "birthday_season": season_str,
        "birthday_day": day_int,
        "birthday_origin_season_length": origin_slen,
    }


def extract_character_birthday(char_or_appearance: Mapping[str, Any] | None) -> Optional[Dict[str, Any]]:
    """Extract sanitized birthday tuple `{birthday_season, birthday_day, birthday_origin_season_length}` from character data."""
    if not isinstance(char_or_appearance, Mapping):
        return None
    app_obj: Mapping[str, Any] | None = None
    if isinstance(char_or_appearance.get("appearance"), Mapping):
        app_obj = char_or_appearance["appearance"]
    elif isinstance(char_or_appearance.get("appearance_json"), Mapping):
        app_obj = char_or_appearance["appearance_json"]
    elif isinstance(char_or_appearance.get("appearance_json"), str) and char_or_appearance["appearance_json"].strip():
        try:
            loaded = json.loads(char_or_appearance["appearance_json"])
            if isinstance(loaded, Mapping):
                app_obj = loaded
        except (TypeError, ValueError):
            app_obj = None

    def _pick(key: str) -> Any:
        if app_obj is not None and app_obj.get(key) is not None:
            return app_obj.get(key)
        return char_or_appearance.get(key)

    return sanitize_player_birthday(
        _pick("birthday_season"),
        _pick("birthday_day"),
        _pick("birthday_origin_season_length"),
        strict=False,
    )


def map_player_birthday_to_season_length(
    birthday_season: str,
    birthday_day: int,
    origin_season_length: int,
    target_season_length: int,
) -> Dict[str, Any]:
    """Proportionally map a stored player birthday day across 14/21/28-day seasons (exact when equal)."""
    norm_season = normalize_season_key(birthday_season)
    orig_slen = normalize_season_length(origin_season_length)
    tgt_slen = normalize_season_length(target_season_length)
    orig_day = max(1, min(orig_slen, int(birthday_day or 1)))

    if orig_slen == tgt_slen or orig_slen <= 1:
        mapped_day = min(tgt_slen, orig_day)
    else:
        ratio = float(orig_day - 1) / float(orig_slen - 1)
        mapped_day = 1 + int(round(ratio * float(tgt_slen - 1)))
        mapped_day = max(1, min(tgt_slen, mapped_day))

    entry = _season_entry(norm_season)
    s_idx = SEASONS.index(norm_season)
    return {
        "season": norm_season,
        "season_index": s_idx,
        "season_name": str(entry.get("name") or norm_season.capitalize()),
        "day_of_season": mapped_day,
        "season_length": tgt_slen,
        "origin_day": orig_day,
        "origin_season_length": orig_slen,
    }


def resolve_player_birthdays_for_year(
    characters: Sequence[Mapping[str, Any]] | None,
    season_length: int = DEFAULT_SEASON_LENGTH,
) -> Dict[str, List[Dict[str, Any]]]:
    """Return active session player birthdays indexed by `f'{season}:{day_of_season}'` (Co-op aware)."""
    tgt_slen = normalize_season_length(season_length)
    by_day: Dict[str, List[Dict[str, Any]]] = {}
    seen_users: set[tuple[int, int]] = set()

    for ch in characters or ():
        if not isinstance(ch, Mapping):
            continue
        bday = extract_character_birthday(ch)
        if not bday:
            continue
        try:
            uid = int(ch.get("user_id") or 0)
        except (TypeError, ValueError):
            uid = 0
        try:
            cid = int(ch.get("id") or ch.get("character_id") or 0)
        except (TypeError, ValueError):
            cid = 0
        dedupe_k = (uid, cid if uid <= 0 else 0)
        if dedupe_k in seen_users:
            continue
        seen_users.add(dedupe_k)
        mapped = map_player_birthday_to_season_length(
            bday["birthday_season"],
            bday["birthday_day"],
            bday["birthday_origin_season_length"],
            tgt_slen,
        )
        p_name = str(ch.get("name") or ch.get("character_name") or "Traveler").strip() or "Traveler"
        entry = {
            **mapped,
            "user_id": uid,
            "character_id": cid,
            "name": p_name,
            "is_player": True,
        }
        sday_k = f"{mapped['season']}:{mapped['day_of_season']}"
        by_day.setdefault(sday_k, []).append(entry)

    for sday_k in by_day:
        by_day[sday_k].sort(key=lambda item: (int(item.get("user_id") or 0), str(item.get("name") or "").lower()))
    return by_day


def resolve_player_birthdays_for_date(
    calendar_date: Mapping[str, Any],
    characters: Sequence[Mapping[str, Any]] | None,
) -> List[Dict[str, Any]]:
    """Return all party player birthdays falling on `calendar_date`."""
    slen = normalize_season_length(calendar_date.get("season_length") or DEFAULT_SEASON_LENGTH)
    season = normalize_season_key(calendar_date.get("season"))
    dos = max(1, min(slen, int(calendar_date.get("day_of_season") or 1)))
    yearly = resolve_player_birthdays_for_year(characters, season_length=slen)
    return list(yearly.get(f"{season}:{dos}") or [])


def make_player_birthday_award_key(year: int, user_id: int, channel: str) -> str:
    """Build canonical dedupe key `f'{year}:{user_id}:{channel}'` (`channel` in `dm|treat|gift`)."""
    safe_y = max(1, int(year or 1))
    safe_uid = max(0, int(user_id or 0))
    ch = str(channel or "dm").strip().lower()
    if ch not in ("dm", "treat", "gift"):
        ch = "dm"
    return f"{safe_y}:{safe_uid}:{ch}"


def prune_player_birthday_awarded(
    awarded_map: Mapping[str, Any] | None,
    current_year: int,
) -> Dict[str, Any]:
    """Retain player birthday claim keys from `(current_year - 1)` onward."""
    if not isinstance(awarded_map, Mapping):
        return {}
    safe_year = max(1, int(current_year or 1))
    min_keep_year = max(1, safe_year - 1)
    kept: Dict[str, Any] = {}
    for k_raw, v_raw in awarded_map.items():
        if len(kept) >= 256:
            break
        k_str = str(k_raw or "").strip()
        m = re.match(r"^(\d+):(\d+):(dm|treat|gift)$", k_str)
        if not m:
            continue
        yr = int(m.group(1))
        uid = int(m.group(2))
        if yr < min_keep_year or uid <= 0:
            continue
        if isinstance(v_raw, bool):
            if v_raw:
                kept[k_str] = 1
        elif isinstance(v_raw, (int, float)):
            kept[k_str] = max(1, int(v_raw))
        elif isinstance(v_raw, Mapping):
            day_v = v_raw.get("day") or 1
            try:
                kept[k_str] = max(1, int(day_v))
            except (TypeError, ValueError):
                kept[k_str] = 1
    return kept


def is_birthday_treat_venue(
    merchant_type: str = "",
    location: str = "",
    node_name: str = "",
) -> bool:
    """Return True when the open physical shop represents a café, tavern, inn, or bakery."""
    mt = str(merchant_type or "").strip().lower()
    if mt in _BIRTHDAY_TREAT_MERCHANT_TYPES:
        return True
    blob = f"{location} {node_name}".lower()
    return any(kw in blob for kw in _BIRTHDAY_TREAT_VENUE_KEYWORDS)


def build_birthday_treat_item(
    scenario_key: str,
    *,
    lang: str = "en",
    year: int = 1,
    user_id: int = 0,
) -> Dict[str, Any]:
    """Build one 0-gold complimentary `[Birthday Treat]` shop item with zero-resale anti-exploit metadata."""
    bucket = _birthday_genre_bucket(scenario_key)
    norm_lang = str(lang or "en").strip().lower().split("-")[0][:2]
    name = localization.get_calendar_c2_label(f"treat_{bucket}_name", language=norm_lang)
    if "[Birthday Treat]" not in name:
        name = f"{name} [Birthday Treat]"
    desc = localization.get_calendar_c2_label(f"treat_{bucket}_desc", language=norm_lang)
    from mechanics.items.consumables.metadata import (
        normalize_consumable_metadata,
        serialize_consumable_metadata,
    )

    meta: Dict[str, Any] = {
        "name": name,
        "item_type": "Food",
        "tier": 2,
        "schema_version": 2,
        "consumable_role": "food",
        "purpose_tags": ["health", "utility"],
        "effect_tags": ["healing", "morale_boost"],
        "taste_tags": ["sweet", "comfort"],
        "hp_restore": 25,
        "mp_restore": 15,
        "buffs": {},
        "cure_status": [],
        "damage": 0,
        "tags": ["birthday_treat", "complimentary"],
        "store_category": "food",
        "is_birthday_treat": True,
        "shrine_sacred_grant": True,
        "purchase_price_paid": 0,
        "birthday_year": max(1, int(year or 1)),
        "birthday_user_id": max(0, int(user_id or 0)),
        "description": desc,
    }
    item_stub = {"name": name, "item_type": "Food", "tier": 2, "description": desc}
    meta = normalize_consumable_metadata(meta, item_stub)
    effect_str = serialize_consumable_metadata(meta)
    return {
        "id": f"birthday_treat_{max(1, int(year or 1))}_{max(0, int(user_id or 0))}",
        "name": name,
        "item_type": "Food",
        "slot": "",
        "description": desc,
        "price": 0,
        "base_price": 0,
        "final_price": 0,
        "quantity": 1,
        "tier": 2,
        "category": "food",
        "store_category": "food",
        "is_birthday_treat": True,
        "tags": ["birthday_treat", "complimentary"],
        "metadata": meta,
        "effect": effect_str,
    }


def is_safe_zone_for_birthday_dropby(
    node: Mapping[str, Any] | None,
    location: str = "",
    *,
    in_combat: bool = False,
    is_temporal_stasis: bool = False,
    active_events: Any = None,
) -> bool:
    """Return True iff the current location is a peaceful non-combat, non-stasis safe zone."""
    if in_combat or is_temporal_stasis:
        return False

    node_dict = node if isinstance(node, Mapping) else {}
    nid = str(node_dict.get("node_id") or "").strip().lower()
    node_name = str(node_dict.get("name") or "").strip().lower()
    loc_low = str(location or "").strip().lower()
    blob = f"{nid} {node_name} {loc_low}".strip()

    if any(kw in blob for kw in _UNSAFE_DROPBY_NODE_KEYWORDS):
        return False

    access_tier = str(node_dict.get("access_tier") or "open").strip().lower()
    if access_tier in _UNSAFE_DROPBY_ACCESS_TIERS:
        return False

    raw_state = node_dict.get("state_json")
    st_dict: Mapping[str, Any] = {}
    if isinstance(raw_state, Mapping):
        st_dict = raw_state
    elif isinstance(raw_state, str) and raw_state.strip():
        try:
            loaded = json.loads(raw_state)
            if isinstance(loaded, Mapping):
                st_dict = loaded
        except (TypeError, ValueError):
            st_dict = {}

    if (
        bool(node_dict.get("is_restricted"))
        or bool(node_dict.get("is_dungeon"))
        or bool(node_dict.get("is_hostile"))
        or bool(st_dict.get("is_restricted"))
        or bool(st_dict.get("is_dungeon"))
        or bool(st_dict.get("locked"))
        or bool(st_dict.get("trespassing"))
    ):
        return False

    if active_events and nid:
        events_list = (
            active_events.get("active_macro_events")
            if isinstance(active_events, Mapping)
            else active_events
        )
        for ev in events_list or ():
            if not isinstance(ev, Mapping):
                continue
            status = str(ev.get("status") or "active").strip().lower()
            if status in ("resolved", "expired", "completed", "inactive"):
                continue
            locked_nodes = {str(x).strip().lower() for x in (ev.get("locked_nodes") or ())}
            target_nid = str(ev.get("node_id") or ev.get("location_node_id") or "").strip().lower()
            subtype = str(ev.get("event_subtype") or "").strip().lower()
            if nid in locked_nodes or (nid == target_nid and subtype in ("lockdown", "incursion", "siege", "ambush")):
                return False

    return True


def select_birthday_dropby_contact(
    contacts: Sequence[Mapping[str, Any]] | None,
    *,
    player_household_id: Optional[int] = None,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
) -> Optional[Dict[str, Any]]:
    """Select the highest-priority living, non-hostile, non-estranged close contact (`affinity >= 50` / partner / household)."""
    estranged_slugs: set[str] = set()
    for tie in person_ties or ():
        if not isinstance(tie, Mapping):
            continue
        t_type = str(tie.get("tie_type") or tie.get("relationship_type") or "").strip().lower()
        t_st = str(tie.get("status") or "active").strip().lower()
        t_end = str(tie.get("end_reason") or "").strip().lower()
        if t_st in ("inactive", "resolved", "cleared"):
            continue
        is_rom_break = t_type in ("partner", "spouse", "dating", "romantic") and t_end in (
            "breakup",
            "divorce",
            "estranged",
        )
        if t_type in _HOSTILE_ESTRANGED_BIRTHDAY_TOKENS or bool(tie.get("is_estranged")) or is_rom_break:
            pa = re.sub(r"[^a-z0-9]+", "_", str(tie.get("person_a_key") or tie.get("person_a") or tie.get("npc_a") or "").strip().lower()).strip("_")
            pb = re.sub(r"[^a-z0-9]+", "_", str(tie.get("person_b_key") or tie.get("person_b") or tie.get("npc_b") or "").strip().lower()).strip("_")
            if pa and pb:
                if pa == "player" or pa.startswith("player_"):
                    estranged_slugs.add(pb)
                elif pb == "player" or pb.startswith("player_"):
                    estranged_slugs.add(pa)
                continue
            for fld in ("npc_key", "target_npc"):
                raw = str(tie.get(fld) or "").strip().lower()
                if raw:
                    estranged_slugs.add(re.sub(r"[^a-z0-9]+", "_", raw).strip("_"))

    ranked: List[tuple[tuple[int, int, int, str], Dict[str, Any]]] = []
    for c in contacts or ():
        if not isinstance(c, Mapping) or _is_deceased_contact(c):
            continue
        basic = c.get("basic_info") if isinstance(c.get("basic_info"), Mapping) else {}
        status = str(c.get("status") or basic.get("status") or "").strip().lower()
        track = str(c.get("track") or c.get("relationship_track") or basic.get("track") or "").strip().lower()
        rel_role = str(c.get("relationship_role") or basic.get("relationship_role") or "").strip().lower()
        if (
            status in _HOSTILE_ESTRANGED_BIRTHDAY_TOKENS
            or track in _HOSTILE_ESTRANGED_BIRTHDAY_TOKENS
            or rel_role in _HOSTILE_ESTRANGED_BIRTHDAY_TOKENS
            or bool(c.get("is_hostile"))
            or bool(c.get("is_estranged"))
            or bool(c.get("ex_partner"))
            or bool(basic.get("deceased"))
            or bool(basic.get("estranged"))
            or bool(basic.get("ex_partner"))
        ):
            continue
        raw_key = str(c.get("npc_id") or c.get("npc_key") or c.get("name") or "").strip()
        disp_name = str(c.get("display_name") or c.get("name") or raw_key).strip()
        if not disp_name or disp_name.lower() == "none":
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", (raw_key or disp_name).lower()).strip("_")
        if slug in estranged_slugs or re.sub(r"[^a-z0-9]+", "_", disp_name.lower()).strip("_") in estranged_slugs:
            continue

        raw_score = c.get("relationship_score")
        if raw_score is None:
            raw_score = c.get("affinity_score")
        if raw_score is None:
            raw_score = c.get("affinity")
        try:
            score = int(raw_score or 0)
        except (TypeError, ValueError):
            score = 0
        if score < 0:
            continue

        is_hh = _is_household_member(c, player_household_id=player_household_id)
        is_rom = track == "romantic"
        if not (is_rom or is_hh or score >= 50):
            continue

        tier_rank = 0 if is_rom else (1 if is_hh else 2)
        sort_key = (tier_rank, -score, 0 if raw_key else 1, slug)
        ranked.append((sort_key, dict(c)))

    if not ranked:
        return None
    ranked.sort(key=lambda item: item[0])
    return ranked[0][1]


def build_birthday_keepsake_gift(
    scenario_key: str,
    giver_name: str,
    *,
    year: int = 1,
    user_id: int = 0,
    lang: str = "en",
) -> Dict[str, Any]:
    """Build 1 small thematic keepsake gift delivered by a close contact on a safe-zone birthday drop-by."""
    bucket = _birthday_genre_bucket(scenario_key)
    norm_lang = str(lang or "en").strip().lower().split("-")[0][:2]
    item_name = localization.get_calendar_c2_label(f"gift_{bucket}_name", language=norm_lang)
    base_desc = localization.get_calendar_c2_label(f"gift_{bucket}_desc", language=norm_lang)
    clean_giver = str(giver_name or "a friend").strip()
    desc = f"{base_desc} (From {clean_giver})" if clean_giver else base_desc
    from mechanics.items.consumables.metadata import (
        normalize_consumable_metadata,
        serialize_consumable_metadata,
    )

    meta: Dict[str, Any] = {
        "name": item_name,
        "item_type": "Consumable",
        "tier": 2,
        "schema_version": 2,
        "consumable_role": "potion",
        "purpose_tags": ["utility", "buff"],
        "effect_tags": ["morale_boost", "mana_restore"],
        "hp_restore": 20,
        "mp_restore": 20,
        "tags": ["birthday_gift", "keepsake"],
        "is_birthday_gift": True,
        "shrine_sacred_grant": True,
        "purchase_price_paid": 0,
        "giver_name": clean_giver,
        "birthday_year": max(1, int(year or 1)),
        "birthday_user_id": max(0, int(user_id or 0)),
        "description": desc,
    }
    item_stub = {"name": item_name, "item_type": "Consumable", "tier": 2, "description": desc}
    meta = normalize_consumable_metadata(meta, item_stub)
    effect_str = serialize_consumable_metadata(meta)
    return {
        "name": item_name,
        "item_type": "Consumable",
        "effect": effect_str,
        "slot_cost": 1,
        "description": desc,
        "giver_name": clean_giver,
        "metadata": meta,
    }


__all__ = [
    "build_birthday_keepsake_gift",
    "build_birthday_treat_item",
    "compute_npc_birthday",
    "extract_character_birthday",
    "is_birthday_treat_venue",
    "is_contact_birthday_visible",
    "is_safe_zone_for_birthday_dropby",
    "make_player_birthday_award_key",
    "map_player_birthday_to_season_length",
    "prune_player_birthday_awarded",
    "resolve_birthday_seed",
    "resolve_birthdays_for_date",
    "resolve_player_birthdays_for_date",
    "resolve_player_birthdays_for_year",
    "resolve_visible_birthdays_for_year",
    "sanitize_player_birthday",
    "select_birthday_dropby_contact",
]
