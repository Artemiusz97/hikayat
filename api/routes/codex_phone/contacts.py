from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from fastapi import APIRouter, Query, Request

import db
from db import adb
import mechanics.social.relationships.relationships_engine
from mechanics.world.presence.calendar_schedule_ctx import build_calendar_schedule_context
from ...security import resolve_debug_reveal_all, verify_session_participant
from .common import (
    _get_contacts_ro,
    _infer_school_grade_badge,
    _verify_missing_session_codex_auth,
)

router = APIRouter()


def _index_npc_records(
    rows: list[dict[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_key: dict[str, dict[str, Any]] = {}
    by_name_low: dict[str, dict[str, Any]] = {}
    for row in (rows or []):
        if not isinstance(row, dict):
            continue
        for raw_k in (row.get("npc_key"), row.get("npc_id"), row.get("name")):
            s_val = str(raw_k or "").strip()
            if not s_val:
                continue
            by_key.setdefault(s_val.lower(), row)
            canon_k = db.canon_social_npc_id(s_val)
            if canon_k:
                by_key.setdefault(canon_k, row)
        nm_low = str(row.get("name") or "").strip().lower()
        if nm_low:
            by_name_low.setdefault(nm_low, row)
    return by_key, by_name_low


def _extract_player_last_name(session_id: int, character_id: int) -> str:
    p_name = ""
    if character_id:
        try:
            char_row = db.get_character_by_id(int(character_id))
            p_name = str((char_row or {}).get("name") or "").strip()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            p_name = ""
    if not p_name and session_id:
        try:
            sess_row = db.get_session(int(session_id))
            sess_cid = int((sess_row or {}).get("character_id") or 0)
            if sess_cid and sess_cid != character_id:
                char_row = db.get_character_by_id(sess_cid)
                p_name = str((char_row or {}).get("name") or "").strip()
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            p_name = ""
    parts = [p for p in p_name.split() if p]
    return parts[-1] if parts else ""


def _resolve_player_effective_per(
    player_char: dict[str, Any] | None,
    character_id: int = 0,
    session_id: int | None = None,
) -> int:
    if not isinstance(player_char, dict):
        return 1
    eff_map = player_char.get("effective_stats")
    if isinstance(eff_map, dict) and eff_map.get("PER") is not None:
        try:
            return max(1, int(eff_map["PER"]))
        except (TypeError, ValueError):
            pass
    try:
        owner_uid = int(player_char.get("user_id") or 0)
    except (TypeError, ValueError):
        owner_uid = 0
    raw_sid = session_id if session_id else player_char.get("active_session_id")
    try:
        sid_arg = int(raw_sid) if raw_sid else None
    except (TypeError, ValueError):
        sid_arg = None
    char_arg = (
        player_char
        if player_char.get("id") is not None or not character_id
        else {**player_char, "id": int(character_id)}
    )
    equipped_inv: list[dict[str, Any]] = []
    if owner_uid > 0:
        try:
            equipped_inv = [
                it for it in (db.get_inventory(owner_uid, char=char_arg, session_id=sid_arg) or [])
                if isinstance(it, dict) and (it.get("equipped") or it.get("is_equipped"))
            ]
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            equipped_inv = []
    if equipped_inv:
        try:
            from mechanics.combat.attributes import compute_effective_special_modifiers

            spec_mods = compute_effective_special_modifiers(player_char, equipped_inv)
            eff_per = (spec_mods.get("effective") or {}).get("PER")
            if eff_per is not None:
                return max(1, int(eff_per))
        except (ImportError, AttributeError, TypeError, ValueError):
            pass
    stats_m = player_char.get("stats") if isinstance(player_char.get("stats"), dict) else {}
    for src in (player_char, stats_m):
        for key in ("per_", "PER", "per"):
            val = src.get(key)
            if val is not None:
                try:
                    return max(1, int(val))
                except (TypeError, ValueError):
                    pass
    return 1


def _preload_fog_of_war_context(
    session_id: int,
    character_id: int,
    party_names: set[str] | None = None,
    lang: str = "en",
    preloaded_contacts: list[dict[str, Any]] | None = None,
    preloaded_party_npcs: list[dict[str, Any]] | None = None,
    scen_key: str = "",
    preloaded_session: dict[str, Any] | None = None,
    preloaded_player_char: dict[str, Any] | None = None,
    request_user_id: int = 0,
) -> dict:
    """Batch-loads dossier, roster, node, property, tie, and exemption context in O(1) queries."""
    import mechanics.social.relationships.relationship_graph as rg

    cid = int(character_id or 0)
    sid = int(session_id or 0)
    eff_session: dict[str, Any] | None = dict(preloaded_session) if isinstance(preloaded_session, dict) else None
    try:
        disc_by_npc = db.get_contact_dossier_discoveries_batch(sid, cid) if sid else {}
    except (sqlite3.Error, AttributeError, TypeError, ValueError):
        disc_by_npc = {}
    try:
        ex_sets = db.get_player_fow_exemption_sets(sid) if sid else {}
    except (sqlite3.Error, AttributeError, TypeError, ValueError):
        ex_sets = {}

    party_npc_keys = set((ex_sets or {}).get("party_npc_keys") or set()) | {
        db.canon_social_npc_id(n) for n in (party_names or set()) if str(n).strip()
    }
    kin_npc_keys = set((ex_sets or {}).get("kin_npc_keys") or set())
    romantic_npc_keys = set((ex_sets or {}).get("romantic_npc_keys") or set())

    nodes_by_id: dict[str, dict[str, Any]] = {}
    roster_rows: list[dict[str, Any]] = []
    primary_property: dict[str, Any] | None = None
    person_ties: list[dict[str, Any]] = []
    scandal_ties_by_npc: dict[str, dict[str, Any]] = {}
    active_ties_by_person: dict[str, list[dict[str, Any]]] = {}
    active_events: list[dict[str, Any]] = []
    eff_contacts: list[dict[str, Any]] = list(preloaded_contacts or []) if preloaded_contacts is not None else []
    eff_party_npcs: list[dict[str, Any]] = list(preloaded_party_npcs or []) if preloaded_party_npcs is not None else []
    player_last_name = ""
    faction_state: dict[str, Any] | None = None
    anomalous_agent_roster: list[dict[str, Any]] | None = None

    if sid:
        try:
            raw_nodes = db.get_session_world_nodes(sid) or []
            nodes_by_id = {
                str(n["node_id"]): n
                for n in raw_nodes
                if isinstance(n, dict) and n.get("node_id")
            }
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            nodes_by_id = {}
        try:
            roster_rows = [
                r for r in (db.get_world_roster(sid, include_legacy_rosters=True) or []) if isinstance(r, dict)
            ]
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            roster_rows = []
        try:
            prop = db.get_primary_property(sid)
            primary_property = dict(prop) if isinstance(prop, dict) else None
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            primary_property = None
        try:
            t_rows = db.get_session_active_social_ties(sid)
            for tr in t_rows:
                td = dict(tr)
                pa = str(td.get("person_a_key") or "").strip().lower()
                pb = str(td.get("person_b_key") or "").strip().lower()
                if pa:
                    active_ties_by_person.setdefault(pa, []).append(td)
                if pb and pb != pa:
                    active_ties_by_person.setdefault(pb, []).append(td)
                if pa == "player" or pb == "player" or pa.startswith("player:") or pb.startswith("player:"):
                    person_ties.append(td)
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            active_ties_by_person = {}
            try:
                if hasattr(rg, "get_person_ties"):
                    person_ties = rg.get_person_ties(sid, "player") or []
                elif hasattr(rg, "get_ties"):
                    person_ties = rg.get_ties(sid, "player") or []
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                person_ties = []
        for _pt in person_ties:
            if not isinstance(_pt, dict):
                continue
            _pa = str(_pt.get("person_a_key") or "").strip().lower()
            _pb = str(_pt.get("person_b_key") or "").strip().lower()
            _other_k = _pb if (_pa == "player" or _pa.startswith("player:")) else (_pa if (_pb == "player" or _pb.startswith("player:")) else "")
            if not _other_k:
                continue
            _raw_sm = _pt.get("metadata_json") if "metadata_json" in _pt else _pt.get("metadata")
            if isinstance(_raw_sm, str) and _raw_sm.strip():
                try:
                    _sm_dict = json.loads(_raw_sm)
                except (ValueError, TypeError):
                    _sm_dict = {}
            elif isinstance(_raw_sm, dict):
                _sm_dict = _raw_sm
            else:
                _sm_dict = {}
            if not isinstance(_sm_dict, dict) or not str(_sm_dict.get("scandal_type") or "").strip():
                continue
            _entry = {
                "visibility": str(_pt.get("visibility") or "secret").strip().lower(),
                "metadata": _sm_dict,
            }
            scandal_ties_by_npc[db.canon_social_npc_id(_other_k)] = _entry
            scandal_ties_by_npc[_other_k] = _entry
        try:
            active_events = [
                ev for ev in (db.get_world_events(sid, entity_type="macro_event") or []) if isinstance(ev, dict)
            ]
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            active_events = []
        if preloaded_contacts is None:
            try:
                eff_contacts = (
                    mechanics.social.relationships.relationships_engine.safe_get_contacts(
                        sid, cid or None, resolve_relations=False, ensure_scene=False
                    )
                    or []
                )
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                eff_contacts = []
        if preloaded_party_npcs is None:
            try:
                eff_party_npcs = db.get_session_party_npcs(sid) or []
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                eff_party_npcs = []
        if eff_session is None:
            try:
                s_row = db.get_session(sid)
                eff_session = dict(s_row) if isinstance(s_row, dict) else s_row
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                eff_session = None
        player_last_name = _extract_player_last_name(sid, cid)
        if eff_session is not None:
            raw_ar = eff_session.get("anomalous_agent_roster") or (
                eff_session.get("extra", {}).get("anomalous_agent_roster")
                if isinstance(eff_session.get("extra"), dict)
                else None
            )
            anomalous_agent_roster = [a for a in raw_ar if isinstance(a, dict)] if isinstance(raw_ar, list) else []
        if scen_key:
            try:
                from content.scenario_data import is_anomalous_incursions_scenario

                if is_anomalous_incursions_scenario(scen_key):
                    raw_af = (eff_session or {}).get("anomalous_faction_state") if isinstance(eff_session, dict) else None
                    if isinstance(raw_af, dict) and raw_af:
                        faction_state = dict(raw_af)
                    else:
                        st_fid = (
                            str((eff_session or {}).get("starting_faction_id") or "").strip().lower()
                            if isinstance(eff_session, dict)
                            else ""
                        )
                        faction_state = {"faction_archetype_key": st_fid} if st_fid else {}
            except (sqlite3.Error, AttributeError, TypeError, ValueError):
                faction_state = None

    roster_by_key, roster_by_name_low = _index_npc_records(roster_rows)
    contacts_by_key, contacts_by_name_low = _index_npc_records(eff_contacts)

    current_day: int | None = None
    current_minute: int | None = None
    if isinstance(eff_session, dict):
        if eff_session.get("current_day") is not None:
            current_day = int(eff_session.get("current_day") or 1)
        if eff_session.get("current_minute") is not None:
            current_minute = int(eff_session.get("current_minute"))
    elif sid:
        try:
            db_day, db_min, _ = db.get_session_time(sid)
            current_day = int(db_day or 1)
            current_minute = int(db_min) if db_min is not None else None
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            pass
    player_home_node_id = str(
        (primary_property or {}).get("node_id")
        or (eff_session.get("player_home_node_id") if isinstance(eff_session, dict) else "")
        or ""
    ).strip()

    eff_player_char: dict[str, Any] | None = dict(preloaded_player_char) if isinstance(preloaded_player_char, dict) else None
    if eff_player_char is None and (cid > 0 or sid > 0 or request_user_id or (isinstance(eff_session, dict) and eff_session.get("host_user_id"))):
        try:
            _pc_row = mechanics.social.relationships.relationships_engine.resolve_session_player_character(
                session_id=sid,
                character_id=cid,
                user_id=int(request_user_id or 0),
                session=eff_session,
            )
            if isinstance(_pc_row, dict):
                eff_player_char = dict(_pc_row)
        except (sqlite3.Error, AttributeError, TypeError, ValueError):
            eff_player_char = None

    calendar_ctx = None
    if current_day is not None:
        calendar_ctx = build_calendar_schedule_context(
            sid,
            str(scen_key or (eff_session or {}).get("scenario") or "fantasy"),
            int(current_day),
            int(480 if current_minute is None else current_minute),
            session=eff_session,
            nodes_by_id=nodes_by_id,
            roster_rows=roster_rows,
            contacts=eff_contacts,
            active_events=active_events,
            include_birthdays=True,
        )

    player_per = _resolve_player_effective_per(eff_player_char, cid, session_id=sid)

    return {
        "character_id": cid,
        "lang": str(lang or "en"),
        "session": eff_session,
        "player_char": eff_player_char,
        "player_per": player_per,
        "disc_by_npc": disc_by_npc,
        "party_npc_keys": party_npc_keys,
        "kin_npc_keys": kin_npc_keys,
        "romantic_npc_keys": romantic_npc_keys,
        "nodes_by_id": nodes_by_id,
        "roster_rows": roster_rows,
        "roster_by_key": roster_by_key,
        "roster_by_name_low": roster_by_name_low,
        "primary_property": primary_property,
        "contacts": eff_contacts,
        "contacts_by_key": contacts_by_key,
        "contacts_by_name_low": contacts_by_name_low,
        "person_ties": person_ties,
        "scandal_ties_by_npc": scandal_ties_by_npc,
        "active_ties_by_person": active_ties_by_person,
        "active_events": active_events,
        "current_day": current_day,
        "current_minute": current_minute,
        "player_home_node_id": player_home_node_id,
        "player_last_name": player_last_name,
        "household_cache": {},
        "party_npcs": eff_party_npcs,
        "faction_state": faction_state,
        "anomalous_agent_roster": anomalous_agent_roster if sid else None,
        "calendar_ctx": calendar_ctx,
        "preloaded": True,
    }


def _lookup_indexed_npc(
    fow_context: dict,
    by_key_field: str,
    by_name_field: str,
    c_in: dict,
) -> dict | None:
    by_key = fow_context.get(by_key_field) or {}
    by_name_low = fow_context.get(by_name_field) or {}
    for cand in (c_in.get("npc_key"), c_in.get("npc_id"), c_in.get("name")):
        s_val = str(cand or "").strip()
        if not s_val:
            continue
        hit = by_key.get(db.canon_social_npc_id(s_val)) or by_key.get(s_val.lower())
        if isinstance(hit, dict):
            return hit
    nm_low = str(c_in.get("name") or "").strip().lower()
    if nm_low and isinstance(by_name_low.get(nm_low), dict):
        return by_name_low[nm_low]
    return None


def _resolve_faction_affiliation(res: dict) -> str:
    """Returns the NPC's faction/agency affiliation, never echoing the school club as a faction."""
    b_inf = res.get("basic_info") if isinstance(res.get("basic_info"), dict) else {}
    if res.get("is_citizen") and not res.get("is_special_agent") and str(b_inf.get("club_role") or "").lower().startswith("club "):
        return ""
    club_low = str(res.get("club") or b_inf.get("club") or "").strip().lower()
    for cand in (
        res.get("faction_name"),
        b_inf.get("faction_name"),
        b_inf.get("faction"),
        res.get("faction"),
        b_inf.get("affiliation"),
        res.get("affiliation"),
    ):
        val = str(cand or "").strip()
        if val and val.lower() not in ("none", "unaffiliated", "unknown") and val.lower() != club_low:
            return val
    return ""


def _enrich_contact_record(
    c_raw: dict,
    session_id: int,
    scen_key: str,
    debug_reveal_all: bool,
    phys_st: dict | None = None,
    party_names: set[str] | None = None,
    fow_context: dict | None = None,
) -> dict:
    from mechanics.social.relationships.relationships_engine import enrich_contact_dossier
    from mechanics.characters.rosters.roster_tags import resolve_character_badges
    from mechanics.world.presence.routine_disclosure import (
        apply_known_routine_to_contact,
        build_known_routine_payload,
    )

    c_in = dict(c_raw or {})
    preloaded_disc = None
    fow_lang = "en"
    fow_char_id = int(c_in.get("character_id") or 0)
    party_keys = None
    kin_keys = None
    rom_keys = None
    is_fow_preloaded = False
    preloaded_party_npcs = None
    preloaded_faction_state = None
    preloaded_agent_roster = None
    preloaded_session = None
    preloaded_player_char = None
    if isinstance(fow_context, dict):
        is_fow_preloaded = bool(fow_context.get("preloaded"))
        if fow_context.get("character_id") and not c_in.get("character_id"):
            fow_char_id = int(fow_context["character_id"])
            c_in["character_id"] = fow_char_id
        fow_lang = str(fow_context.get("lang") or "en")
        canon_nid = db.canon_social_npc_id(c_in.get("npc_id") or c_in.get("name") or "")
        canon_name = db.canon_social_npc_id(c_in.get("name") or "")
        disc_map = fow_context.get("disc_by_npc")
        if isinstance(disc_map, dict):
            preloaded_disc = disc_map.get(canon_nid)
            if preloaded_disc is None and canon_name:
                preloaded_disc = disc_map.get(canon_name)
            if preloaded_disc is None:
                preloaded_disc = []
        party_keys = fow_context.get("party_npc_keys")
        kin_keys = fow_context.get("kin_npc_keys")
        rom_keys = fow_context.get("romantic_npc_keys")
        preloaded_party_npcs = fow_context.get("party_npcs")
        preloaded_faction_state = fow_context.get("faction_state")
        preloaded_agent_roster = fow_context.get("anomalous_agent_roster")
        preloaded_session = fow_context.get("session")
        preloaded_player_char = fow_context.get("player_char")

    _c_basic_raw = c_in.get("basic_info")
    _is_desire_partner_flag = bool(isinstance(_c_basic_raw, dict) and _c_basic_raw.get("is_desire_room_partner"))
    _desire_partner_reveal = False
    if not debug_reveal_all:
        from mechanics.intimacy.desire_room import get_desire_room_state, is_session_in_desire_room

        _eff_desire_sess = (
            preloaded_session
            if isinstance(preloaded_session, dict)
            else (db.get_session_meta(session_id) if session_id else None)
        )
        if is_session_in_desire_room(_eff_desire_sess):
            if _is_desire_partner_flag:
                _desire_partner_reveal = True
            else:
                _d_st_c = get_desire_room_state(int(session_id or 0), session=_eff_desire_sess)
                _summoned_ids = {
                    str(x).strip().lower()
                    for x in ((_d_st_c or {}).get("summoned_contact_ids") or [])
                    if str(x).strip()
                }
                _c_nid_low = str(c_in.get("npc_id") or "").strip().lower()
                _desire_partner_reveal = bool(_c_nid_low and _c_nid_low in _summoned_ids)
    effective_debug_reveal = bool(debug_reveal_all or _desire_partner_reveal)

    res = enrich_contact_dossier(
        c_in,
        session_id,
        scen_key,
        debug_reveal_all=effective_debug_reveal,
        phys_st=phys_st,
        preloaded_discoveries=preloaded_disc,
        lang=fow_lang,
        party_npc_keys=party_keys,
        kin_npc_keys=kin_keys,
        romantic_npc_keys=rom_keys,
        read_only=is_fow_preloaded,
        preloaded_party_npcs=preloaded_party_npcs,
        preloaded_faction_state=preloaded_faction_state,
        preloaded_agent_roster=preloaded_agent_roster,
        preloaded_session=preloaded_session,
        player_char=preloaded_player_char,
    )
    if not res.get("grade"):
        b_inf = res.get("basic_info") or {}
        raw_g = b_inf.get("grade") if isinstance(b_inf, dict) else ""
        inferred = _infer_school_grade_badge(res.get("role") or "", raw_g, scen_key)
        if inferred:
            res["grade"] = inferred

    is_acq_row = str(c_in.get("tier_status") or "").strip().lower() == "acquaintance"
    c_badges = resolve_character_badges(
        res,
        scen_key=scen_key,
        party_names=party_names,
        is_contact=not is_acq_row,
        is_blocked=bool(res.get("is_blocked")),
    )
    res["standing"] = c_badges.standing
    res["age_group"] = c_badges.age_group
    res["badges"] = c_badges.badges
    res["is_student"] = c_badges.is_student
    res["is_faculty"] = c_badges.is_faculty
    res["is_staff"] = c_badges.is_staff
    res["is_citizen"] = c_badges.is_citizen
    res["is_merchant"] = c_badges.is_merchant
    res["is_special_agent"] = c_badges.is_special_agent

    if not res.get("is_student"):
        res["club"] = ""
        if isinstance(res.get("basic_info"), dict):
            res["basic_info"]["club"] = ""
        cur_r = str(res.get("role") or (res.get("basic_info") or {}).get("role") or "").strip()
        if cur_r.lower() in (
            "club member",
            "club officer",
            "club vice president",
            "club secretary",
            "club treasurer",
            "events coordinator",
        ):
            desc_str = str(res.get("description") or (res.get("basic_info") or {}).get("description") or "")
            m_p = re.search(r"\(([^)]{3,45})\)", desc_str)
            healed_role = (
                m_p.group(1).strip()
                if (m_p and not any(k in m_p.group(1).lower() for k in ("née", "nee", "formerly")))
                else "Citizen"
            )
            res["role"] = healed_role
            res["public_role"] = healed_role
            if isinstance(res.get("basic_info"), dict):
                res["basic_info"]["role"] = healed_role
                res["basic_info"]["public_role"] = healed_role
                res["basic_info"].pop("club_role", None)
                if res.get("is_citizen") and not res.get("is_special_agent"):
                    res["basic_info"].pop("faction", None)
                    res.pop("faction", None)

    res["faction_affiliation"] = _resolve_faction_affiliation(res)

    matched_roster: dict[str, Any] | None = None
    if is_fow_preloaded and isinstance(fow_context, dict):
        matched_roster = _lookup_indexed_npc(fow_context, "roster_by_key", "roster_by_name_low", c_in)
        matched_contact = _lookup_indexed_npc(fow_context, "contacts_by_key", "contacts_by_name_low", c_in)
        eff_contact_row = None if (is_acq_row and matched_contact is None) else (matched_contact or c_in)
        known_routine = build_known_routine_payload(
            res,
            session_id=session_id,
            scen_key=scen_key,
            lang=fow_lang,
            debug_reveal_all=effective_debug_reveal,
            nodes_by_id=fow_context.get("nodes_by_id"),
            roster_row=matched_roster,
            contact_row=eff_contact_row,
            primary_property=fow_context.get("primary_property"),
            contacts=fow_context.get("contacts"),
            person_ties=fow_context.get("person_ties"),
            household_cache=fow_context.get("household_cache"),
            player_last_name=fow_context.get("player_last_name"),
            party_npc_keys=party_keys,
            kin_npc_keys=kin_keys,
            romantic_npc_keys=rom_keys,
            discovered_dossier_rows=preloaded_disc if preloaded_disc is not None else [],
            character_id=fow_char_id,
            preloaded=True,
            fow_schedule_revealed=bool(res.get("schedule_revealed")),
            current_day=fow_context.get("current_day"),
            current_minute=fow_context.get("current_minute"),
            active_ties_by_person=fow_context.get("active_ties_by_person"),
            roster_by_key=fow_context.get("roster_by_key"),
            active_events=fow_context.get("active_events") or (),
            player_home_node_id=str(fow_context.get("player_home_node_id") or ""),
            calendar_ctx=fow_context.get("calendar_ctx"),
        )
    else:
        _ctx_map = fow_context if isinstance(fow_context, dict) else {}
        known_routine = build_known_routine_payload(
            res,
            session_id=session_id,
            scen_key=scen_key,
            lang=fow_lang,
            debug_reveal_all=effective_debug_reveal,
            roster_row=c_in if is_acq_row else None,
            contact_row=None if is_acq_row else c_in,
            party_npc_keys=party_keys,
            kin_npc_keys=kin_keys,
            romantic_npc_keys=rom_keys,
            discovered_dossier_rows=preloaded_disc,
            character_id=fow_char_id,
            fow_schedule_revealed=bool(res.get("schedule_revealed")),
            current_day=_ctx_map.get("current_day"),
            current_minute=_ctx_map.get("current_minute"),
            active_events=_ctx_map.get("active_events") or (),
            calendar_ctx=_ctx_map.get("calendar_ctx"),
        )

    from mechanics.intimacy import normalize_contact_axis_fields
    from mechanics.social.relationships.scandal import compute_scandal_decay_state

    apply_known_routine_to_contact(res, known_routine, lang=fow_lang)
    scandal_status: dict[str, Any] | None = None
    _sc_map = fow_context.get("scandal_ties_by_npc") if isinstance(fow_context, dict) else None
    _sc_hit = None
    if isinstance(_sc_map, dict):
        for _cand_k in (c_in.get("npc_id"), res.get("npc_id"), c_in.get("name"), res.get("name")):
            _ck = str(_cand_k or "").strip()
            if not _ck:
                continue
            _sc_hit = _sc_map.get(db.canon_social_npc_id(_ck)) or _sc_map.get(_ck.lower())
            if _sc_hit is not None:
                break
    elif isinstance(fow_context, dict) and isinstance(fow_context.get("person_ties"), list):
        _cand_keys = {
            db.canon_social_npc_id(str(v).strip())
            for v in (c_in.get("npc_id"), res.get("npc_id"), c_in.get("name"), res.get("name"))
            if str(v or "").strip()
        }
        for _pt in fow_context["person_ties"]:
            if not isinstance(_pt, dict):
                continue
            _pa = str(_pt.get("person_a_key") or "").strip().lower()
            _pb = str(_pt.get("person_b_key") or "").strip().lower()
            _ok = _pb if (_pa == "player" or _pa.startswith("player:")) else (_pa if (_pb == "player" or _pb.startswith("player:")) else "")
            if not _ok or db.canon_social_npc_id(_ok) not in _cand_keys:
                continue
            _raw_sm = _pt.get("metadata_json") if "metadata_json" in _pt else _pt.get("metadata")
            if isinstance(_raw_sm, str) and _raw_sm.strip():
                try:
                    _sm_d = json.loads(_raw_sm)
                except (ValueError, TypeError):
                    _sm_d = {}
            elif isinstance(_raw_sm, dict):
                _sm_d = _raw_sm
            else:
                _sm_d = {}
            if isinstance(_sm_d, dict) and str(_sm_d.get("scandal_type") or "").strip():
                _sc_hit = {
                    "visibility": str(_pt.get("visibility") or "secret").strip().lower(),
                    "metadata": _sm_d,
                }
                break
    if isinstance(_sc_hit, dict):
        _s_meta = _sc_hit.get("metadata") if isinstance(_sc_hit.get("metadata"), dict) else {}
        _s_type = str(_s_meta.get("scandal_type") or "").strip()
        _s_vis = str(_sc_hit.get("visibility") or "secret").strip().lower()
        if _s_type:
            _w_set = {str(w).strip().lower() for w in (_s_meta.get("witnessed_by") or ()) if str(w).strip()}
            _h_set = {str(h).strip().lower() for h in (_s_meta.get("hushed_by") or ()) if str(h).strip()}
            _cur_day_sc = int((fow_context.get("current_day") if isinstance(fow_context, dict) else 1) or 1)
            _decay_sc = compute_scandal_decay_state(_s_meta, _cur_day_sc)
            scandal_status = {
                "state": _s_vis,
                "scandal_type": _s_type,
                "is_hot": bool(_decay_sc.get("is_hot")) if _s_vis == "exposed" else False,
                "witness_count": len(_w_set - _h_set),
            }
    res["scandal_status"] = scandal_status
    res["hobbies"] = list(res.get("hobbies") or [])
    res["liked_topics"] = list(res.get("liked_topics") or [])
    res["disliked_topics"] = list(res.get("disliked_topics") or [])
    res["seasonal_tastes"] = {
        "liked_season": str(res.get("liked_season") or ""),
        "liked_season_key": str(res.get("liked_season_key") or ""),
        "liked_seasons": list(res.get("liked_seasons") or ()),
        "liked_season_keys": list(res.get("liked_season_keys") or ()),
        "disliked_season": str(res.get("disliked_season") or ""),
        "disliked_season_key": str(res.get("disliked_season_key") or ""),
        "disliked_seasons": list(res.get("disliked_seasons") or ()),
        "disliked_season_keys": list(res.get("disliked_season_keys") or ()),
        "liked_weather": str(res.get("liked_weather") or ""),
        "liked_weather_key": str(res.get("liked_weather_key") or ""),
        "liked_weathers": list(res.get("liked_weathers") or ()),
        "liked_weather_keys": list(res.get("liked_weather_keys") or ()),
        "disliked_weather": str(res.get("disliked_weather") or ""),
        "disliked_weather_key": str(res.get("disliked_weather_key") or ""),
        "disliked_weathers": list(res.get("disliked_weathers") or ()),
        "disliked_weather_keys": list(res.get("disliked_weather_keys") or ()),
        "favorite_festival": str(res.get("favorite_festival") or ""),
        "favorite_festival_title": str(res.get("favorite_festival_title") or ""),
    }

    from mechanics.attributes import resolve_npc_dossier_visibility

    c_basic_raw = c_in.get("basic_info")
    if isinstance(c_basic_raw, str):
        try:
            c_basic_raw = json.loads(c_basic_raw)
        except (TypeError, ValueError):
            c_basic_raw = {}
    c_basic_dict = dict(c_basic_raw) if isinstance(c_basic_raw, dict) else {}
    roster_basic_raw = matched_roster.get("basic_info") if isinstance(matched_roster, dict) else None
    if isinstance(roster_basic_raw, str):
        try:
            roster_basic_raw = json.loads(roster_basic_raw)
        except (TypeError, ValueError):
            roster_basic_raw = {}
    roster_basic_dict = dict(roster_basic_raw) if isinstance(roster_basic_raw, dict) else {}
    res_basic_dict = res.get("basic_info") if isinstance(res.get("basic_info"), dict) else {}
    merged_basic_for_prof = {**roster_basic_dict, **res_basic_dict, **c_basic_dict}
    prof_source = {
        **res,
        **{k: v for k, v in c_in.items() if k != "basic_info" and v is not None},
        "basic_info": merged_basic_for_prof,
    }
    intr_prof = db.resolve_npc_intrinsic_profile(
        session_id,
        prof_source,
        scenario=scen_key,
        persist=False,
    )
    res_name_low = str(res.get("name") or c_in.get("name") or "").strip().lower()
    res_nid_canon = db.canon_social_npc_id(res.get("npc_id") or c_in.get("npc_id") or res_name_low)
    eff_in_party = bool(
        res.get("is_in_party")
        or (party_names and res_name_low in party_names)
        or (party_keys and (res_nid_canon in party_keys or db.canon_social_npc_id(res_name_low) in party_keys))
    )
    player_joined_fid = str((preloaded_player_char or {}).get("joined_faction_id") or "").strip().lower()
    sess_faction_key = str((preloaded_faction_state or {}).get("faction_archetype_key") or "").strip().lower()
    npc_fid = str(
        res.get("faction_id")
        or merged_basic_for_prof.get("faction_id")
        or c_in.get("faction_id")
        or ""
    ).strip().lower()
    eff_same_faction = bool(
        res.get("same_faction_colleague")
        or res.get("same_faction")
        or merged_basic_for_prof.get("same_faction")
        or (player_joined_fid and npc_fid and player_joined_fid == npc_fid)
        or (sess_faction_key and sess_faction_key != "freelancer" and npc_fid and sess_faction_key == npc_fid)
    )
    eff_player_per = int(
        (fow_context.get("player_per") if isinstance(fow_context, dict) and fow_context.get("player_per") is not None else None)
        or c_in.get("player_per")
        or _resolve_player_effective_per(preloaded_player_char, fow_char_id, session_id=session_id)
    )
    eff_per_examined = bool(
        res.get("per_examined")
        or c_in.get("per_examined")
        or merged_basic_for_prof.get("per_examined")
    )
    eff_combat_scanned = bool(
        res.get("combat_scanned")
        or c_in.get("combat_scanned")
        or merged_basic_for_prof.get("combat_scanned")
        or res.get("dossier_intel_unlocked")
        or merged_basic_for_prof.get("dossier_intel_unlocked")
    )
    eff_secret_revealed = bool(
        res.get("secret_revealed")
        or res.get("hidden_secret_revealed")
        or c_in.get("secret_revealed")
        or c_in.get("hidden_secret_revealed")
        or merged_basic_for_prof.get("secret_revealed")
        or merged_basic_for_prof.get("hidden_secret_revealed")
    )
    try:
        eff_dossier_attr_stage = max(
            0,
            min(
                2,
                int(
                    merged_basic_for_prof.get("dossier_attr_stage")
                    if merged_basic_for_prof.get("dossier_attr_stage") is not None
                    else (c_in.get("dossier_attr_stage") or 0)
                ),
            ),
        )
    except (TypeError, ValueError):
        eff_dossier_attr_stage = 0
    eff_affinity = int(
        res.get("relationship_score")
        if res.get("relationship_score") is not None
        else (res.get("affinity_score") or res.get("affinity") or 0)
    )
    eff_hidden_stature_flag = False
    if isinstance(preloaded_player_char, dict):
        from mechanics.attributes import CORE_ATTRIBUTES, STAT_COLUMN_MAP, resolve_apex_stat

        _pc_base_stats = (
            dict(preloaded_player_char["_base_stats"])
            if isinstance(preloaded_player_char.get("_base_stats"), dict)
            else {
                s: int(preloaded_player_char.get(STAT_COLUMN_MAP[s]) or 1)
                for s in CORE_ATTRIBUTES
            }
        )
        if (
            not isinstance(preloaded_player_char.get("_base_stats"), dict)
            and preloaded_player_char.get("_spirit_court_bonuses_applied")
            and isinstance(preloaded_player_char.get("_spirit_court_stat_bonuses"), dict)
        ):
            _sc_h = preloaded_player_char["_spirit_court_stat_bonuses"]
            for s in CORE_ATTRIBUTES:
                _pc_base_stats[s] = max(1, _pc_base_stats[s] - int(_sc_h.get(s, 0) or 0))
        eff_hidden_stature_flag = resolve_apex_stat(_pc_base_stats) == "PER"
    res["intrinsic_dossier"] = resolve_npc_dossier_visibility(
        intr_prof,
        affinity=eff_affinity,
        dossier_stage=eff_dossier_attr_stage,
        is_in_party=eff_in_party,
        same_faction=eff_same_faction,
        player_per=eff_player_per,
        per_examined=eff_per_examined,
        combat_scanned=eff_combat_scanned,
        debug_reveal=effective_debug_reveal,
        secret_revealed=eff_secret_revealed,
        player_has_hidden_stature_flag=eff_hidden_stature_flag,
    )
    _hidden_bi_keys = frozenset({"intrinsic_profile", "combat_stats", "equipped_items", "max_hp", "max_mp"})
    if isinstance(res.get("basic_info"), dict):
        res["basic_info"] = {
            k: v for k, v in res["basic_info"].items() if k not in _hidden_bi_keys
        }
    dbg_prof = res.get("debug_profile")
    if isinstance(dbg_prof, dict) and isinstance(dbg_prof.get("basic_info"), dict):
        dbg_prof_copy = dict(dbg_prof)
        dbg_prof_copy["basic_info"] = {
            k: v for k, v in dbg_prof["basic_info"].items() if k not in _hidden_bi_keys
        }
        res["debug_profile"] = dbg_prof_copy
    res.pop("intrinsic_profile", None)
    res.pop("basic_info_json", None)
    return normalize_contact_axis_fields(res)


def _build_acquaintance_input_dict(
    row: dict[str, Any],
    session_id: int,
    nodes_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    raw_basic = row.get("basic_info")
    if isinstance(raw_basic, str) and raw_basic.strip():
        try:
            raw_basic = json.loads(raw_basic)
        except (TypeError, ValueError):
            raw_basic = {}
    r_basic = dict(raw_basic) if isinstance(raw_basic, dict) else {}

    raw_app = row.get("appearance")
    if isinstance(raw_app, str) and raw_app.strip():
        try:
            raw_app = json.loads(raw_app)
        except (TypeError, ValueError):
            raw_app = {}
    r_app = dict(raw_app) if isinstance(raw_app, dict) else {}

    raw_traits = row.get("traits")
    if isinstance(raw_traits, str) and raw_traits.strip():
        try:
            raw_traits = json.loads(raw_traits)
        except (TypeError, ValueError):
            raw_traits = []
    traits_list = list(raw_traits) if isinstance(raw_traits, list) else []

    raw_slots = row.get("discovered_slots")
    if not raw_slots and isinstance(row.get("discovered_slots_json"), str) and row["discovered_slots_json"].strip():
        try:
            raw_slots = json.loads(row["discovered_slots_json"])
        except (TypeError, ValueError):
            raw_slots = {}
    slots_dict = dict(raw_slots) if isinstance(raw_slots, dict) else {}

    npc_id = str(row.get("npc_id") or row.get("npc_key") or db.canon_social_npc_id(row.get("name") or "")).strip()
    npc_key = str(row.get("npc_key") or db.canon_social_npc_id(npc_id or row.get("name") or "")).strip()
    score = int(row.get("affinity_score") or 0)
    work_nid = str(row.get("workplace_node_id") or r_basic.get("workplace_node_id") or "").strip()
    work_node = nodes_by_id.get(work_nid) if work_nid else None
    work_label = str(
        (work_node or {}).get("name")
        or r_basic.get("workplace_label")
        or r_basic.get("workplace")
        or r_basic.get("primary_facility")
        or ""
    ).strip()

    return {
        "id": f"acq_{npc_key or db.canon_social_npc_id(row.get('name') or 'npc')}",
        "session_id": session_id,
        "npc_id": npc_id,
        "npc_key": npc_key,
        "name": str(row.get("name") or r_basic.get("name") or "Unknown").strip(),
        "role": str(row.get("role") or r_basic.get("role") or "").strip(),
        "gender": str(row.get("gender") or r_basic.get("gender") or "").strip(),
        "race": str(row.get("race") or r_basic.get("race") or "human").strip(),
        "age_group": str(row.get("age_group") or r_basic.get("age_group") or "").strip(),
        "tier_status": "acquaintance",
        "origin": str(row.get("origin") or "").strip(),
        "affinity_score": score,
        "relationship_score": score,
        "first_met_turn": int(row.get("first_met_turn") or 0),
        "met_in_person": bool(row.get("met_in_person", 1)),
        "staff_status": str(row.get("staff_status") or "active").strip(),
        "workplace_node_id": work_nid,
        "workplace_label": work_label,
        "home_node_id": str(row.get("home_node_id") or "").strip(),
        "hangout_node_id": str(row.get("hangout_node_id") or "").strip(),
        "shift_profile": str(row.get("shift_profile") or "").strip(),
        "residence_unlocked": bool(row.get("residence_unlocked")),
        "discovered_slots": slots_dict,
        "has_contact_info": bool(r_basic.get("has_contact_info") is True),
        "basic_info": r_basic,
        "appearance": r_app,
        "traits": traits_list,
        "unlocked_traits": list(traits_list),
    }


def _collect_contact_identity_keys(rows: list[dict[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for c in rows:
        if not isinstance(c, dict):
            continue
        for raw_k in (c.get("npc_key"), c.get("npc_id"), c.get("name")):
            s_val = str(raw_k or "").strip()
            if not s_val:
                continue
            keys.add(s_val.lower())
            canon_k = db.canon_social_npc_id(s_val)
            if canon_k:
                keys.add(canon_k)
    return keys


def _build_contacts_and_acquaintances_payload(
    session_id: int,
    char_id: int,
    scen_key: str,
    debug_reveal_all: bool,
    phys_st: dict | None,
    party_npcs: list[dict] | None,
    party_names: set[str],
    ui_lang: str,
    contacts: list[dict[str, Any]],
    unlocked_raw: list[dict[str, Any]],
    preloaded_session: dict[str, Any] | None = None,
    preloaded_player_char: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from mechanics.social.relationships.relationships_engine import can_player_dm_contact

    fow = _preload_fog_of_war_context(
        session_id,
        char_id,
        party_names,
        ui_lang,
        preloaded_contacts=contacts,
        preloaded_party_npcs=party_npcs,
        scen_key=scen_key,
        preloaded_session=preloaded_session,
        preloaded_player_char=preloaded_player_char,
    )
    enriched_contacts = [
        {
            **_enrich_contact_record(
                c,
                session_id,
                scen_key,
                debug_reveal_all,
                phys_st=phys_st,
                party_names=party_names,
                fow_context=fow,
            ),
            "can_dm": can_player_dm_contact(
                c,
                party_names=party_names,
                scenario=scen_key,
                preloaded_session=fow.get("session"),
                skip_session_lookup=True,
            ),
        }
        for c in unlocked_raw
    ]

    return enriched_contacts, []


@router.get("/api/contacts/{session_id}")
async def get_contacts(session_id: int, user_id: int | None = Query(None), request: Request = None):
    """Fetches explicitly added NPC contacts and starting family (`acquaintances` retired to Known Characters)."""
    user_id = user_id if isinstance(user_id, (int, str)) and not isinstance(user_id, bool) else None
    raw_sess = await adb(db.get_session, session_id)
    verified_uid = None
    if raw_sess:
        _, verified_uid = await verify_session_participant(request, session_id, user_id, session=raw_sess)
    else:
        await _verify_missing_session_codex_auth(request, user_id)
    session = raw_sess or {}
    scen_key = session.get("scenario", "fantasy")
    phys_st = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else None
    valid_uid = (
        user_id
        if isinstance(user_id, int)
        else (int(user_id) if isinstance(user_id, str) and user_id.isdigit() else None)
    )
    lookup_uid = verified_uid or valid_uid or session.get("host_user_id") or 0
    settings = await adb(db.get_settings, lookup_uid) if lookup_uid else {}
    debug_reveal_all = await resolve_debug_reveal_all(request, settings)
    from content.scenario_data import is_nsfw_scenario

    char_row = await adb(db.get_character, lookup_uid, session_id=session_id) if lookup_uid else None
    char_id = char_row.get("id", 0) if char_row else 0
    contacts = await _get_contacts_ro(session_id, char_id)
    if not contacts and lookup_uid and char_id != lookup_uid:
        contacts = await _get_contacts_ro(session_id, lookup_uid)
    from mechanics.social.relationships.relationships_engine import collect_met_npc_names, is_unlocked_contact

    party_npcs = await adb(db.get_session_party_npcs, session_id)
    party_names = {str(p.get("name", "")).strip().lower() for p in (party_npcs or [])}
    met_names = collect_met_npc_names(session, party_npcs=party_npcs)

    unlocked_raw = [
        c
        for c in (contacts or [])
        if is_unlocked_contact(
            c,
            party_names,
            met_in_story_names=met_names,
            preloaded_session=session,
            skip_session_lookup=True,
        )
    ]
    ui_lang = str((settings or {}).get("ui_language") or "en")
    enriched_contacts, enriched_acquaintances = await adb(
        _build_contacts_and_acquaintances_payload,
        session_id,
        char_id,
        scen_key,
        debug_reveal_all,
        phys_st,
        party_npcs,
        party_names,
        ui_lang,
        contacts,
        unlocked_raw,
        preloaded_session=session,
        preloaded_player_char=char_row,
    )
    return {
        "contacts": enriched_contacts,
        "acquaintances": enriched_acquaintances,
        "is_nsfw": is_nsfw_scenario(scen_key),
        "scenario": scen_key,
    }
