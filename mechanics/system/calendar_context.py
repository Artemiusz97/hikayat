"""DB-aware session context bridge for Hikayat's pure calendar and festival engines."""
from __future__ import annotations

import json
import re
from contextlib import nullcontext
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

import db
from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
from mechanics.characters.rosters.roster_tags import is_child_record
from mechanics.world.calendar import (
    SPIRIT_REALM_ID,
    build_date_festival_bundle,
    build_festival_callback_prompt_cue,
    evaluate_holiday_or_birthday_gift_bonus,
    find_prior_festival_memory,
    normalize_season_length,
    parse_calendar_state,
    prune_year_keyed_map,
    record_festival_memory_entry,
    resolve_birthday_seed,
    resolve_birthdays_for_date,
    resolve_calendar_date,
    resolve_festivals_for_date,
    resolve_player_birthdays_for_date,
    resolve_player_birthdays_for_year,
    resolve_scenario_festival_profile,
    resolve_visible_birthdays_for_year,
    resolve_year_festivals,
    select_festival_memory_companions,
)
from .seasonal_context import (
    build_seasonal_turn_prose_cue,
    build_session_travel_weather_context,
    evaluate_travel_weather_delay_from_context,
    resolve_session_outdoor_travel_weather_delay,
    resolve_session_seasonal_mechanics_context,
    sync_scene_outdoor_wetness,
)

_HOUSEHOLD_FAMILY_ROLES = frozenset({
    "spouse",
    "husband",
    "wife",
    "partner",
    "parent",
    "father",
    "mother",
    "mom",
    "dad",
    "sibling",
    "brother",
    "sister",
    "child",
    "son",
    "daughter",
    "player",
    "self",
})

_VILLAGE_VEIL_NODES: Dict[str, Tuple[str, ...]] = {
    "kitsune": ("loc_hidden_kitsune_village", "sub_kitsune_inner_plaza", "zone_spirit_kitsune"),
    "bunian": ("loc_hidden_bunian_village", "sub_bunian_inner_plaza", "zone_spirit_bunian"),
    "ghoul": ("loc_hidden_ghoul_village", "sub_ghoul_inner_plaza", "zone_spirit_ghoul"),
}


def _parse_node_state(node: Mapping[str, Any] | None) -> Dict[str, Any]:
    if not isinstance(node, Mapping):
        return {}
    raw = node.get("state_json")
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
            return dict(loaded) if isinstance(loaded, Mapping) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def resolve_session_is_adult_ahs(
    session: Mapping[str, Any] | None,
    *,
    session_id: int = 0,
    scen_key: str = "",
) -> bool:
    """Return True only when the session is Anomalous High School with an explicit adult origin."""
    eff_scen = str(scen_key or (session or {}).get("scenario") or "").strip()
    if not eff_scen and session_id:
        meta = db.get_session_meta(int(session_id)) or {}
        eff_scen = str(meta.get("scenario") or "").strip()
    return bool(is_adult_ahs_operative_fail_closed(session, session_id=int(session_id or 0), scen_key=eff_scen))


def detect_session_veil_discovery(
    session_id: int,
    *,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
    session: Optional[Mapping[str, Any]] = None,
) -> Tuple[Set[str], bool]:
    """Detect discovered folklore villages and Spirit Realm visibility from session world nodes."""
    discovered_villages: Set[str] = {
        str(v).strip().lower()
        for v in ((session or {}).get("_staged_attuned_villages") or ())
        if str(v).strip()
    }
    spirit_discovered = False

    if isinstance(session, Mapping):
        active_realm = str(session.get("active_realm_id") or "").strip()
        rh_realm = str((session.get("realm_hud") or {}).get("realm_id") or "").strip() if isinstance(session.get("realm_hud"), Mapping) else ""
        if SPIRIT_REALM_ID in (active_realm, rh_realm):
            spirit_discovered = True

    eff_nodes = nodes
    if eff_nodes is None and session_id:
        eff_nodes = db.get_session_world_nodes(int(session_id)) or []

    node_map = {
        str(n.get("node_id") or ""): n
        for n in (eff_nodes or ())
        if isinstance(n, Mapping) and n.get("node_id")
    }

    spirit_root = node_map.get(SPIRIT_REALM_ID)
    if spirit_root is not None:
        st_root = _parse_node_state(spirit_root)
        if st_root.get("discovered") is True or st_root.get("unlocked_permanent") or st_root.get("is_hidden") is False:
            spirit_discovered = True

    for nid, n_obj in node_map.items():
        if nid.startswith("zone_spirit_"):
            z_st = _parse_node_state(n_obj)
            if z_st.get("discovered") is True or z_st.get("is_hidden") is False:
                spirit_discovered = True

    for village_key, candidate_nids in _VILLAGE_VEIL_NODES.items():
        for cnid in candidate_nids:
            n_obj = node_map.get(cnid)
            if n_obj is None:
                continue
            st = _parse_node_state(n_obj)
            if st.get("veil_atonement_required"):
                continue
            if st.get("veil_attuned") or st.get("unlocked_permanent") or (
                st.get("discovered") is True and not st.get("is_hidden", True)
            ) or (cnid.startswith("zone_spirit_") and st.get("is_hidden") is False):
                discovered_villages.add(village_key)
                if cnid.startswith("zone_spirit_"):
                    spirit_discovered = True
                break

    return discovered_villages, spirit_discovered


def resolve_player_household_id(
    session_id: int,
    *,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    session: Optional[Mapping[str, Any]] = None,
) -> Optional[int]:
    """Return the player household ID using the household registry first, else contact metadata."""
    if session_id:
        try:
            hh = db.get_household_by_key(int(session_id), "player_protected")
            if isinstance(hh, Mapping) and hh.get("id"):
                return int(hh["id"])
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    if isinstance(session, Mapping) and session.get("player_household_id"):
        try:
            hh_val = int(session["player_household_id"])
            if hh_val > 0:
                return hh_val
        except (TypeError, ValueError):
            pass

    for c in contacts or ():
        if not isinstance(c, Mapping):
            continue
        hh_raw = c.get("household_id")
        if not hh_raw:
            continue
        role = str(c.get("household_role") or (c.get("basic_info") or {}).get("household_role") or "").strip().lower()
        if role in _HOUSEHOLD_FAMILY_ROLES:
            try:
                hh_val = int(hh_raw)
                if hh_val > 0:
                    return hh_val
            except (TypeError, ValueError):
                continue
    return None


def _detect_session_stasis(session: Mapping[str, Any] | None) -> bool:
    if not isinstance(session, Mapping):
        return False
    rh = session.get("realm_hud")
    if isinstance(rh, Mapping):
        ts = rh.get("time_scale", 1.0)
        try:
            if float(1.0 if ts is None else ts) <= 0.0:
                return True
        except (TypeError, ValueError):
            pass
        if str(rh.get("realm_id") or "") == SPIRIT_REALM_ID:
            return True
    cal = session.get("calendar")
    if isinstance(cal, Mapping) and cal.get("is_temporal_stasis"):
        return True
    return str(session.get("active_realm_id") or "") == SPIRIT_REALM_ID


def has_child_npc_in_scene(
    present_npcs: Sequence[Any] | None,
    *,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    session_id: int = 0,
    scen_key: str = "",
) -> bool:
    """Return True if any active scene NPC (dict or string name) resolves to a child character."""
    entries = list(present_npcs or ())
    if not entries:
        return False

    unresolved: List[str] = []
    for item in entries:
        if isinstance(item, Mapping):
            if is_child_record(item, scen_key=scen_key):
                return True
            for k in ("npc_id", "npc_key", "name", "display_name"):
                v = str(item.get(k) or "").strip()
                if v:
                    unresolved.append(v)
        elif isinstance(item, str) and item.strip():
            unresolved.append(item.strip())

    if not unresolved:
        return False

    eff_contacts = contacts
    if eff_contacts is None and session_id:
        eff_contacts = db.get_contacts(int(session_id), ensure_scene=False) or []

    if not eff_contacts:
        return False

    contact_lookup: Dict[str, Mapping[str, Any]] = {}
    for c in eff_contacts:
        if not isinstance(c, Mapping):
            continue
        for k in ("npc_id", "npc_key", "name", "display_name"):
            raw = str(c.get(k) or "").strip()
            if raw:
                low = raw.lower()
                slug = re.sub(r"[\s_]+", "_", low)
                contact_lookup.setdefault(low, c)
                contact_lookup.setdefault(slug, c)

    for raw_name in unresolved:
        low = raw_name.lower()
        slug = re.sub(r"[\s_]+", "_", low)
        matched = contact_lookup.get(low) or contact_lookup.get(slug)
        if matched is not None and is_child_record(matched, scen_key=scen_key):
            return True
    return False


def resolve_session_festival_context(
    session_id: int,
    session: Optional[Mapping[str, Any]] = None,
    *,
    current_day: Optional[int] = None,
    lang: Optional[str] = None,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    characters: Optional[Sequence[Mapping[str, Any]]] = None,
    debug_reveal_all: bool = False,
    strip_nsfw: bool = False,
    include_birthdays: bool = True,
    include_player_birthdays: Optional[bool] = None,
    is_temporal_stasis: Optional[bool] = None,
    calendar_date: Optional[Mapping[str, Any]] = None,
    calendar_state: Optional[Mapping[str, Any] | str] = None,
) -> Dict[str, Any]:
    """Resolve full calendar date, active festival bundle, and visible birthdays for a session."""
    sid = int(session_id or 0)
    sess: Dict[str, Any] = dict(session) if isinstance(session, Mapping) else {}
    if sid and (not sess or not sess.get("scenario") or "season_length" not in sess):
        db_meta = db.get_session_meta(sid) or {}
        if db_meta:
            merged = dict(db_meta)
            merged.update(sess)
            sess = merged

    scen_key = str(sess.get("scenario") or "fantasy")
    raw_cal_state = (
        calendar_state
        if calendar_state is not None
        else (
            sess.get("calendar_state")
            if isinstance(sess.get("calendar_state"), Mapping)
            else sess.get("calendar_state_json")
        )
    )
    cal_state = parse_calendar_state(raw_cal_state)
    bday_seed = resolve_birthday_seed(sid, cal_state)
    if isinstance(calendar_date, Mapping):
        cal_date = dict(calendar_date)
        slen = normalize_season_length(cal_date.get("season_length") or sess.get("season_length"))
    else:
        slen = normalize_season_length(sess.get("season_length"))
        eff_day = max(1, int(current_day if current_day is not None else (sess.get("current_day") or 1)))
        cal_date = resolve_calendar_date(eff_day, season_length=slen, calendar_state=cal_state)

    is_adult_ahs = bool(is_adult_ahs_operative_fail_closed(sess, session_id=sid, scen_key=scen_key))
    discovered_omens = [str(x).strip() for x in (cal_state.get("discovered_omens") or ()) if str(x).strip()]
    stasis = bool(is_temporal_stasis) if is_temporal_stasis is not None else _detect_session_stasis(sess)
    eff_lang = str(lang or sess.get("ui_language") or sess.get("language") or "en")

    year_plan: Optional[Dict[str, Any]] = None
    profile = resolve_scenario_festival_profile(scen_key, is_adult_ahs=is_adult_ahs)
    if stasis:
        fest_bundle = build_date_festival_bundle(
            [],
            profile=profile,
            has_occult_layer=bool(profile["has_occult_layer"]),
            strip_nsfw=strip_nsfw,
        )
        discovered_villages: Set[str] = set()
        rh_id = str((sess.get("realm_hud") or {}).get("realm_id") or "").strip() if isinstance(sess.get("realm_hud"), Mapping) else ""
        spirit_realm_discovered = SPIRIT_REALM_ID in (str(sess.get("active_realm_id") or "").strip(), rh_id)
    else:
        if profile["has_occult_layer"]:
            discovered_villages, spirit_realm_discovered = detect_session_veil_discovery(sid, nodes=nodes, session=sess)
        else:
            discovered_villages = set()
            spirit_realm_discovered = False
        year_plan = resolve_year_festivals(
            max(1, int(cal_date.get("year") or 1)),
            slen,
            scen_key,
            is_adult_ahs=is_adult_ahs,
            discovered_omens=discovered_omens,
            discovered_villages=discovered_villages,
            spirit_realm_discovered=spirit_realm_discovered,
            lang=eff_lang,
            debug_reveal_all=debug_reveal_all,
            strip_nsfw=strip_nsfw,
        )
        fest_bundle = resolve_festivals_for_date(
            cal_date,
            scen_key,
            is_adult_ahs=is_adult_ahs,
            discovered_omens=discovered_omens,
            discovered_villages=discovered_villages,
            spirit_realm_discovered=spirit_realm_discovered,
            lang=eff_lang,
            debug_reveal_all=debug_reveal_all,
            strip_nsfw=strip_nsfw,
            year_plan=year_plan,
        )

    player_hh_id: Optional[int] = None
    active_birthdays: List[Dict[str, Any]] = []
    if include_birthdays and not stasis and (contacts is not None or sid):
        eff_contacts = list(contacts) if contacts is not None else (db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or [])
        player_hh_id = resolve_player_household_id(sid, contacts=eff_contacts, session=sess)
        active_birthdays = resolve_birthdays_for_date(
            sid,
            cal_date,
            eff_contacts,
            player_household_id=player_hh_id,
            birthday_seed=bday_seed,
        )

    active_player_birthdays: List[Dict[str, Any]] = []
    eff_include_player_birthdays = (
        bool(include_birthdays)
        if include_player_birthdays is None
        else bool(include_player_birthdays)
    )
    if eff_include_player_birthdays and not stasis and (characters is not None or sid):
        eff_chars = list(characters) if characters is not None else (db.get_session_characters(sid, include_overrides=False) if sid else [])
        active_player_birthdays = resolve_player_birthdays_for_date(cal_date, eff_chars)

    return {
        "session": sess,
        "session_id": sid,
        "scenario_key": scen_key,
        "season_length": slen,
        "calendar_state": cal_state,
        "birthday_seed": bday_seed,
        "calendar_date": cal_date,
        "is_adult_ahs": is_adult_ahs,
        "discovered_omens": discovered_omens,
        "discovered_villages": discovered_villages,
        "spirit_realm_discovered": spirit_realm_discovered,
        "player_household_id": player_hh_id,
        "is_temporal_stasis": stasis,
        "year_plan": year_plan,
        "festival_bundle": fest_bundle,
        "active_birthdays": active_birthdays,
        "active_player_birthdays": active_player_birthdays,
    }


def prune_claimed_gift_bonuses(
    claimed_map: Mapping[str, Any] | None,
    current_year: int,
) -> Dict[str, Any]:
    """Prune gift-bonus claim records older than `(current_year - 1)`."""
    return prune_year_keyed_map(
        claimed_map,
        current_year,
        prefixes=("bday", "hol"),
        fallback_value_year_key="year",
    )


def _resolve_canonical_gift_npc_key(
    npc_name: str,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    *,
    session_id: int = 0,
) -> str:
    """Resolve an NPC name or display alias to its canonical contact identifier slug."""
    raw = str(npc_name or "").strip()
    if not raw:
        return ""
    raw_low = raw.lower()
    raw_slug = re.sub(r"[\s_]+", "_", raw_low)

    def _canon_from_contact(c: Mapping[str, Any]) -> str:
        cand = str(c.get("npc_id") or c.get("npc_key") or c.get("name") or "").strip().lower()
        return re.sub(r"[\s_]+", "_", cand) if cand else ""

    def _matches_contact(c: Mapping[str, Any]) -> bool:
        keys: Set[str] = set()
        for fld in ("npc_id", "npc_key", "name", "display_name"):
            v = str(c.get(fld) or "").strip().lower()
            if v:
                keys.add(v)
                keys.add(re.sub(r"[\s_]+", "_", v))
        binfo = c.get("basic_info")
        if isinstance(binfo, Mapping):
            for fld in ("display_name", "full_name", "alias"):
                v = str(binfo.get(fld) or "").strip().lower()
                if v:
                    keys.add(v)
                    keys.add(re.sub(r"[\s_]+", "_", v))
            for al in binfo.get("aliases") or ():
                v = str(al or "").strip().lower()
                if v:
                    keys.add(v)
                    keys.add(re.sub(r"[\s_]+", "_", v))
        return raw_low in keys or raw_slug in keys

    for c in contacts or ():
        if isinstance(c, Mapping) and _matches_contact(c):
            resolved = _canon_from_contact(c)
            if resolved:
                return resolved

    if session_id:
        direct = db.get_contact(int(session_id), raw)
        if isinstance(direct, Mapping):
            resolved = _canon_from_contact(direct)
            if resolved:
                return resolved
        for c in db.get_contacts(int(session_id), ensure_scene=False) or ():
            if isinstance(c, Mapping) and _matches_contact(c):
                resolved = _canon_from_contact(c)
                if resolved:
                    return resolved

    return raw_slug


def claim_calendar_gift_bonus_for_session(
    session_id: int,
    session: Optional[Mapping[str, Any]],
    npc_name: str,
    *,
    is_disliked: bool = False,
    persist_db: bool = True,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    staged_claims: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate and atomically record one-time birthday (`+5`) or holiday (`+3`) gift bonus."""
    if is_disliked or not str(npc_name or "").strip():
        return {"bonus": 0, "reason": None, "claim_key": None, "already_claimed": False, "holiday_title": None}

    sid_int = int(session_id or 0)
    uow_cm = db.UnitOfWork() if (persist_db and sid_int) else nullcontext()
    with uow_cm:
        eff_contacts = list(contacts) if contacts is not None else (db.get_contacts(sid_int, resolve_relations=False, ensure_scene=False) or [] if sid_int else [])
        ctx = resolve_session_festival_context(
            sid_int,
            session,
            contacts=eff_contacts,
            include_birthdays=True,
        )
        if ctx["is_temporal_stasis"]:
            return {"bonus": 0, "reason": None, "claim_key": None, "already_claimed": False, "holiday_title": None}

        canon_target = _resolve_canonical_gift_npc_key(npc_name, eff_contacts, session_id=sid_int)
        cal_date = ctx["calendar_date"]
        cal_state = dict(ctx["calendar_state"] or {})
        merged_claimed: Dict[str, Any] = dict(cal_state.get("claimed_gift_bonuses") or {})
        if isinstance(session, Mapping) and isinstance(session.get("_turn_claimed_gift_bonuses"), Mapping):
            merged_claimed.update(session["_turn_claimed_gift_bonuses"])
        if isinstance(staged_claims, Mapping):
            merged_claimed.update(staged_claims)

        if persist_db and sid_int:
            fresh_sess = db.get_session_meta(sid_int) or {}
            fresh_state = parse_calendar_state(fresh_sess.get("calendar_state"))
            fresh_claimed = dict(fresh_state.get("claimed_gift_bonuses") or {})
            merged_claimed = {**fresh_claimed, **merged_claimed}
        else:
            fresh_state = cal_state

        res = evaluate_holiday_or_birthday_gift_bonus(
            cal_date,
            ctx["festival_bundle"],
            ctx["active_birthdays"],
            canon_target or npc_name,
            claimed_map=merged_claimed,
            is_disliked=False,
        )
        hol_meta = (ctx["festival_bundle"] or {}).get("gift_bonus_holiday")
        hol_title = str(hol_meta.get("title") or "") if isinstance(hol_meta, Mapping) else ""
        claim_key = res.get("claim_key")
        bonus = int(res.get("bonus") or 0)
        claim_entry: Optional[Dict[str, Any]] = None

        if bonus > 0 and claim_key:
            curr_year = int(cal_date["year"])
            claim_entry = {
                "day": int(cal_date["total_day"]),
                "year": curr_year,
                "bonus": bonus,
                "reason": str(res.get("reason") or ""),
            }
            if persist_db:
                if sid_int:
                    fresh_pruned = prune_claimed_gift_bonuses(fresh_state.get("claimed_gift_bonuses"), curr_year)
                    if str(claim_key) in fresh_pruned:
                        return {
                            "bonus": 0,
                            "reason": res.get("reason"),
                            "claim_key": claim_key,
                            "already_claimed": True,
                            "holiday_title": hol_title,
                            "claim_entry": None,
                        }
                    fresh_pruned[str(claim_key)] = claim_entry
                    fresh_state["claimed_gift_bonuses"] = fresh_pruned
                    db.update_session(sid_int, calendar_state=fresh_state)
                    if isinstance(session, dict):
                        session["calendar_state"] = dict(fresh_state)
                        session.setdefault("_turn_claimed_gift_bonuses", {})[str(claim_key)] = claim_entry
                else:
                    if isinstance(session, dict):
                        session.setdefault("_turn_claimed_gift_bonuses", {})[str(claim_key)] = claim_entry
                        pruned = prune_claimed_gift_bonuses(cal_state.get("claimed_gift_bonuses"), curr_year)
                        pruned[str(claim_key)] = claim_entry
                        cal_state["claimed_gift_bonuses"] = pruned
                        session["calendar_state"] = dict(cal_state)
            if staged_claims is not None:
                staged_claims[str(claim_key)] = claim_entry

        return {
            **res,
            "holiday_title": hol_title,
            "claim_entry": claim_entry,
        }


def build_upcoming_7d_markers(
    session_id: int,
    calendar_date: Mapping[str, Any],
    season_length: int,
    cal_state: Mapping[str, Any],
    scenario_key: str,
    *,
    is_adult_ahs: bool = False,
    discovered_omens: Sequence[str] = (),
    discovered_villages: Iterable[str] = (),
    spirit_realm_discovered: bool = False,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    characters: Optional[Sequence[Mapping[str, Any]]] = None,
    player_household_id: Optional[int] = None,
    lang: str = "en",
    debug_reveal_all: bool = False,
    strip_nsfw: bool = False,
    is_temporal_stasis: bool = False,
    year_plans: Optional[Dict[int, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build compact next-7-day festival and visible birthday markers for TimeSkipModal and Calendar API."""
    if is_temporal_stasis:
        return []
    slen = normalize_season_length(season_length)
    curr_total_day = max(1, int(calendar_date.get("total_day") or 1))
    bday_seed = resolve_birthday_seed(int(session_id or 0), cal_state)
    bdays_by_day = (
        resolve_visible_birthdays_for_year(
            int(session_id or 0),
            contacts,
            season_length=slen,
            player_household_id=player_household_id,
            birthday_seed=bday_seed,
        )
        if contacts
        else {}
    )
    player_bdays_by_day = (
        resolve_player_birthdays_for_year(characters, season_length=slen)
        if characters
        else {}
    )
    plans_cache: Dict[int, Dict[str, Any]] = year_plans if isinstance(year_plans, dict) else {}
    markers: List[Dict[str, Any]] = []

    for offset in range(1, 8):
        target_total_day = curr_total_day + offset
        d_obj = resolve_calendar_date(target_total_day, season_length=slen, calendar_state=cal_state)
        y_num = int(d_obj["year"])
        if y_num not in plans_cache:
            plans_cache[y_num] = resolve_year_festivals(
                y_num,
                slen,
                scenario_key,
                is_adult_ahs=is_adult_ahs,
                discovered_omens=discovered_omens,
                discovered_villages=list(discovered_villages),
                spirit_realm_discovered=spirit_realm_discovered,
                lang=lang,
                debug_reveal_all=debug_reveal_all,
                strip_nsfw=strip_nsfw,
            )
        bucket_key = f"{d_obj['season']}:{d_obj['day_of_season']}"
        raw_bucket = plans_cache[y_num]["by_season_day"].get(bucket_key) or []
        fests = [
            {
                "id": str(ev.get("id") or ""),
                "title": str(ev.get("title") or ""),
                "titles": dict(ev.get("titles") or {}),
                "emoji": str(ev.get("emoji") or "🎉"),
                "icon_key": str(ev.get("icon_key") or "sparkles"),
                "kind": str(ev.get("kind") or "landmark"),
                "is_occult": bool(ev.get("is_occult")),
            }
            for ev in raw_bucket
            if ev.get("kind") in ("landmark", "occult") and not ev.get("is_masked_omen")
        ]
        bdays = [
            {
                "npc_key": str(b.get("npc_key") or ""),
                "name": str(b.get("name") or b.get("npc_key") or ""),
            }
            for b in (bdays_by_day.get(bucket_key) or [])
            if isinstance(b, Mapping)
        ]
        pbdays = [
            {
                "user_id": int(pb.get("user_id") or 0),
                "character_id": int(pb.get("character_id") or 0),
                "name": str(pb.get("name") or "Traveler"),
                "is_player": True,
            }
            for pb in (player_bdays_by_day.get(bucket_key) or [])
            if isinstance(pb, Mapping)
        ]
        if fests or bdays or pbdays:
            markers.append(
                {
                    "total_day": target_total_day,
                    "offset": offset,
                    "year": y_num,
                    "season": d_obj["season"],
                    "season_name": d_obj["season_name"],
                    "day_of_season": int(d_obj["day_of_season"]),
                    "weekday_short": d_obj["weekday_short"],
                    "festivals": fests,
                    "birthdays": bdays,
                    "player_birthdays": pbdays,
                }
            )
    return markers


def _collect_visible_festival_events(active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None) -> List[Dict[str, Any]]:
    if isinstance(active_festivals, Mapping):
        if isinstance(active_festivals.get("all_events"), Sequence):
            candidates = list(active_festivals["all_events"])
        else:
            candidates = list(active_festivals.get("landmarks") or ()) + list(active_festivals.get("occult_events") or ())
    elif isinstance(active_festivals, Sequence) and not isinstance(active_festivals, (str, bytes)):
        candidates = list(active_festivals)
    else:
        candidates = []
    out: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for ev in candidates:
        if not isinstance(ev, Mapping):
            continue
        ev_kind = str(ev.get("kind") or "").strip().lower()
        fid = str(ev.get("id") or "").strip()
        if ev_kind not in ("landmark", "occult") or bool(ev.get("is_masked_omen")) or not fid or fid in seen_ids:
            continue
        seen_ids.add(fid)
        out.append(dict(ev))
    return out


def build_session_festival_callback_cues(
    session_id: int,
    calendar_state: Mapping[str, Any] | str | None,
    calendar_date: Mapping[str, Any],
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
    *,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    person_ties: Optional[Sequence[Mapping[str, Any]]] = None,
    lang: str = "en",
    is_temporal_stasis: bool = False,
) -> List[str]:
    """Return up to 2 relationship-guarded Year-2+ callback cues for active festivals."""
    curr_year = max(1, int((calendar_date or {}).get("year") or 1))
    if is_temporal_stasis or curr_year <= 1:
        return []
    visible = _collect_visible_festival_events(active_festivals)
    if not visible:
        return []

    eff_contacts = (
        list(contacts)
        if contacts is not None
        else (db.get_contacts(int(session_id), ensure_scene=False) or [] if session_id else [])
    )
    eff_ties = (
        list(person_ties)
        if person_ties is not None
        else (db.get_session_active_social_ties(int(session_id)) or [] if session_id else [])
    )
    cues: List[str] = []
    for ev in visible:
        prior = find_prior_festival_memory(calendar_state, str(ev["id"]), curr_year)
        if not prior:
            continue
        cue = build_festival_callback_prompt_cue(
            prior,
            curr_year,
            eff_contacts,
            person_ties=eff_ties,
            lang=lang,
        )
        if cue:
            cues.append(cue)
        if len(cues) >= 2:
            break
    return cues


def _is_location_at_festival_hub(
    location: str,
    curr_node_id: str,
    festival_event: Mapping[str, Any],
    *,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
) -> bool:
    hub_nodes = {str(n).strip().lower() for n in (festival_event.get("hub_nodes") or ()) if str(n).strip()}
    hub_zones = {str(z).strip().lower() for z in (festival_event.get("hub_zones") or ()) if str(z).strip()}
    nid_low = str(curr_node_id or "").strip().lower()
    loc_low = str(location or "").strip().lower()
    if nid_low and nid_low in hub_nodes:
        return True
    if nodes and nid_low:
        for n in nodes:
            if not isinstance(n, Mapping):
                continue
            if str(n.get("node_id") or "").strip().lower() == nid_low:
                parent_z = str(n.get("parent_zone_id") or n.get("zone_id") or "").strip().lower()
                if parent_z and (parent_z in hub_zones or parent_z in hub_nodes):
                    return True
                break
    for tok in hub_nodes | hub_zones:
        short_tok = tok.replace("loc_", "").replace("zone_", "").replace("_", " ")
        if short_tok and short_tok in loc_low:
            return True
    return any(kw in loc_low for kw in ("plaza", "square", "shrine", "temple", "market", "bazaar", "festival", "courtyard", "auditorium"))


def capture_session_festival_memories(
    session_id: int,
    session: Optional[Mapping[str, Any]],
    calendar_state: Mapping[str, Any] | str | None,
    *,
    calendar_date: Optional[Mapping[str, Any]] = None,
    active_festivals: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    interacted_npcs: Sequence[Any] = (),
    party_companions: Sequence[Any] = (),
    gifted_npcs: Sequence[Any] = (),
    commitment_npcs: Sequence[Any] = (),
    present_npcs: Sequence[Any] = (),
    completed_bounties: Sequence[str] = (),
    location: str = "",
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
    person_ties: Optional[Sequence[Mapping[str, Any]]] = None,
    nodes: Optional[Sequence[Mapping[str, Any]]] = None,
    is_temporal_stasis: Optional[bool] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Capture bounded Year-indexed festival memories for active mortal-realm landmark/occult festivals."""
    base_state = parse_calendar_state(calendar_state)
    sid = int(session_id or 0)
    stasis_known = is_temporal_stasis is not None
    stasis = bool(is_temporal_stasis) if stasis_known else _detect_session_stasis(session)
    if not stasis_known and not stasis and isinstance(session, Mapping):
        rh_mem = session.get("realm_hud")
        if isinstance(rh_mem, Mapping) and rh_mem.get("time_scale") is not None:
            try:
                stasis = float(rh_mem["time_scale"]) <= 0.0
                stasis_known = True
            except (TypeError, ValueError):
                pass
    if stasis:
        return base_state, False

    eff_nodes_pre: Optional[List[Mapping[str, Any]]] = list(nodes) if nodes is not None else None
    eff_cal_date = dict(calendar_date or {})
    eff_fests = active_festivals
    if not eff_cal_date or eff_fests is None:
        if eff_nodes_pre is None and sid > 0:
            scen_mem = str((session or {}).get("scenario") or "fantasy")
            is_adult_ahs_mem = bool(is_adult_ahs_operative_fail_closed(session, session_id=sid, scen_key=scen_mem))
            if resolve_scenario_festival_profile(scen_mem, is_adult_ahs=is_adult_ahs_mem).get("has_occult_layer"):
                eff_nodes_pre = db.get_session_world_nodes(sid) or []
        fest_ctx = resolve_session_festival_context(
            sid,
            session,
            nodes=eff_nodes_pre,
            contacts=contacts,
            is_temporal_stasis=False,
            calendar_date=calendar_date,
            calendar_state=base_state,
            include_birthdays=False,
            include_player_birthdays=False,
        )
        eff_cal_date = eff_cal_date or dict(fest_ctx.get("calendar_date") or {})
        eff_fests = eff_fests if eff_fests is not None else fest_ctx.get("festival_bundle")

    visible_fests = _collect_visible_festival_events(eff_fests)
    if not visible_fests:
        return base_state, False

    if not stasis_known and sid > 0:
        try:
            from mechanics.world.locations.realms import (
                get_node_realm_in_memory,
                get_realm_rules,
                get_realm_time_scale,
            )

            curr_nid_st = str((session or {}).get("current_node_id") or "").strip()
            if eff_nodes_pre is not None and curr_nid_st:
                nodes_map_st = {
                    str(n.get("node_id") or "").strip(): n
                    for n in eff_nodes_pre
                    if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
                }
                r_st = get_node_realm_in_memory(curr_nid_st, nodes_map_st) if curr_nid_st in nodes_map_st else None
                if isinstance(r_st, Mapping):
                    stasis = float(get_realm_rules(r_st).get("time_scale", 1.0) or 0.0) <= 0.0
            else:
                stasis = get_realm_time_scale(sid, curr_nid_st or None) <= 0.0
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    if stasis:
        return base_state, False

    eff_contacts = (
        list(contacts)
        if contacts is not None
        else (db.get_contacts(sid, ensure_scene=False) or [] if sid else [])
    )
    eff_ties = (
        list(person_ties)
        if person_ties is not None
        else (db.get_session_active_social_ties(sid) or [] if sid else [])
    )
    eff_nodes = (
        eff_nodes_pre
        if eff_nodes_pre is not None
        else (db.get_session_world_nodes(sid) or [] if sid else [])
    )
    eff_loc = str(location or (session or {}).get("current_location") or "").strip()
    eff_nid = str((session or {}).get("current_node_id") or "").strip()

    bounty_titles: List[str] = [str(b).strip() for b in (completed_bounties or ()) if str(b or "").strip()]
    if sid and not bounty_titles:
        try:
            q_rows = db.get_session_quests(sid, status="completed", resolve_schedule=False) or []
            curr_total_day = max(1, int(eff_cal_date.get("total_day") or 1))
            for q in q_rows:
                if not isinstance(q, Mapping):
                    continue
                qid = str(q.get("quest_id") or "").strip().upper()
                bsrc = str(q.get("board_source") or "").strip().lower()
                is_fest_or_apex = (
                    qid.startswith("APEX-")
                    or "festival" in bsrc
                    or "seasonal" in bsrc
                )
                if not is_fest_or_apex:
                    continue
                c_day = q.get("completed_day") or q.get("day")
                if c_day is not None and int(c_day) != curr_total_day:
                    continue
                q_title = str(q.get("title") or qid).strip()
                if q_title:
                    bounty_titles.append(q_title)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    next_state = dict(base_state)
    any_mutated = False
    for fest_ev in visible_fests:
        at_hub = _is_location_at_festival_hub(eff_loc, eff_nid, fest_ev, nodes=eff_nodes)
        companions = select_festival_memory_companions(
            interacted_npcs=interacted_npcs,
            party_companions=party_companions,
            gifted_npcs=gifted_npcs,
            commitment_npcs=commitment_npcs,
            present_npcs=present_npcs,
            contacts=eff_contacts,
            at_festival_hub=at_hub,
            person_ties=eff_ties,
        )
        next_state, did_mut = record_festival_memory_entry(
            next_state,
            eff_cal_date,
            fest_ev,
            companions=companions,
            completed_bounties=bounty_titles,
            location=eff_loc,
            is_temporal_stasis=stasis,
        )
        if did_mut:
            any_mutated = True
    return next_state, any_mutated


__all__ = [
    "build_seasonal_turn_prose_cue",
    "build_session_festival_callback_cues",
    "build_session_travel_weather_context",
    "build_upcoming_7d_markers",
    "capture_session_festival_memories",
    "claim_calendar_gift_bonus_for_session",
    "detect_session_veil_discovery",
    "evaluate_travel_weather_delay_from_context",
    "has_child_npc_in_scene",
    "prune_claimed_gift_bonuses",
    "resolve_player_household_id",
    "resolve_session_festival_context",
    "resolve_session_is_adult_ahs",
    "resolve_session_outdoor_travel_weather_delay",
    "resolve_session_seasonal_mechanics_context",
    "sync_scene_outdoor_wetness",
]
