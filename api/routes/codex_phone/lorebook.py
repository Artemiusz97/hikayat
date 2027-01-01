from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Query, Request

import db
from db import adb
import game_engine
from mechanics.characters.physical_state import match_actor_key
from mechanics.world.events.engine import build_client_world_pulse_payload
from ...security import resolve_debug_reveal_all, verify_session_participant
from .common import (
    _enrich_commitments_for_ui,
    _get_contacts_ro,
    _infer_school_grade_badge,
    _verify_missing_session_codex_auth,
)
from .contacts import _build_acquaintance_input_dict, _enrich_contact_record, _preload_fog_of_war_context

router = APIRouter()


def _parse_json_obj(val: Any, default: Any) -> Any:
    if isinstance(val, type(default)):
        return type(default)(val)
    if isinstance(val, str) and val.strip():
        try:
            parsed = json.loads(val)
            if isinstance(parsed, type(default)):
                return parsed
        except (TypeError, ValueError):
            pass
    return type(default)()


def _find_wr_entry(
    name: str,
    wr_by_name: dict[str, dict[str, Any]],
    wr_rows: list[dict[str, Any]],
) -> dict[str, Any] | None:
    low = str(name or "").strip().lower()
    if not low:
        return None
    direct = wr_by_name.get(low)
    if direct:
        return direct
    matched_key = match_actor_key(name, wr_by_name)
    if matched_key and matched_key in wr_by_name:
        return wr_by_name[matched_key]
    canon = db.canon_social_npc_id(name)
    for row in wr_rows:
        if not isinstance(row, dict):
            continue
        for k in (row.get("npc_key"), row.get("npc_id"), row.get("name")):
            if canon and db.canon_social_npc_id(k or "") == canon:
                return row
    return None


def _overlay_wr_identity_and_workplace(
    target: dict[str, Any],
    wr_ent: dict[str, Any] | None,
    nodes_by_id: dict[str, dict[str, Any]],
    *,
    has_contact_row: bool,
    dir_entry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Overlays canonical world_roster visual/demographic/workplace fields onto a Known Character record."""
    if not isinstance(wr_ent, dict):
        return target
    wb = _parse_json_obj(wr_ent.get("basic_info"), {})
    wr_app = _parse_json_obj(wr_ent.get("appearance"), {})
    wr_traits = _parse_json_obj(wr_ent.get("traits"), [])
    cur_bi = _parse_json_obj(target.get("basic_info"), {})
    merged_bi = {**wb, **cur_bi}
    target["basic_info"] = merged_bi

    cur_app = _parse_json_obj(target.get("appearance"), {})
    merged_app = {**wr_app, **{k: v for k, v in cur_app.items() if v not in (None, "", "Unknown", "unknown")}}
    target["appearance"] = merged_app
    target["appearance_json"] = json.dumps(merged_app)

    cur_tr = _parse_json_obj(target.get("unlocked_traits") or target.get("traits"), [])
    seen_tr = {str(t).strip().lower() for t in cur_tr if str(t or "").strip()}
    for t in wr_traits:
        ts = str(t or "").strip()
        if ts and ts.lower() not in seen_tr:
            seen_tr.add(ts.lower())
            cur_tr.append(ts)
    target["traits"] = list(cur_tr)
    target["unlocked_traits"] = list(cur_tr)

    if not dir_entry:
        wr_g = str(wr_ent.get("gender") or wb.get("gender") or "").strip()
        cur_g = str(target.get("gender") or "").strip().lower()
        if wr_g and (not cur_g or cur_g in ("unknown", "none") or not has_contact_row):
            target["gender"] = wr_g
        wr_r = str(wr_ent.get("race") or wb.get("race") or "").strip()
        cur_r = str(target.get("race") or "").strip().lower()
        if wr_r and wr_r.lower() not in ("", "unknown") and (not has_contact_row or cur_r in ("", "unknown", "human")):
            target["race"] = wr_r

    if not target.get("age_group") and (wr_ent.get("age_group") or wb.get("age_group")):
        target["age_group"] = str(wr_ent.get("age_group") or wb.get("age_group"))
    if not target.get("grade") and wb.get("grade"):
        target["grade"] = wb["grade"]
    if not target.get("club") and wb.get("club"):
        target["club"] = wb["club"]
    if not target.get("role") or str(target.get("role")).lower() in ("none", "unknown", "acquaintance", "contact"):
        target["role"] = str(wr_ent.get("role") or wb.get("role") or target.get("role") or "")
    if not target.get("description") and (wr_ent.get("personality_summary") or wb.get("description")):
        target["description"] = str(wr_ent.get("personality_summary") or wb.get("description") or "")

    work_nid = str(wr_ent.get("workplace_node_id") or wb.get("workplace_node_id") or target.get("workplace_node_id") or "").strip()
    work_node = nodes_by_id.get(work_nid) if work_nid else None
    work_lbl = str(
        (work_node or {}).get("name")
        or wb.get("workplace_label")
        or wb.get("workplace")
        or wb.get("primary_facility")
        or target.get("workplace_label")
        or ""
    ).strip()
    target["workplace_node_id"] = work_nid
    target["workplace_label"] = work_lbl
    target["home_node_id"] = str(wr_ent.get("home_node_id") or target.get("home_node_id") or "")
    target["hangout_node_id"] = str(wr_ent.get("hangout_node_id") or target.get("hangout_node_id") or "")
    target["shift_profile"] = str(wr_ent.get("shift_profile") or target.get("shift_profile") or "")
    target["residence_unlocked"] = bool(wr_ent.get("residence_unlocked") or target.get("residence_unlocked"))
    if not target.get("discovered_slots") and wr_ent.get("discovered_slots"):
        target["discovered_slots"] = wr_ent["discovered_slots"]
    if not target.get("origin") and wr_ent.get("origin"):
        target["origin"] = str(wr_ent.get("origin") or "")
    if not target.get("npc_key") and wr_ent.get("npc_key"):
        target["npc_key"] = str(wr_ent.get("npc_key") or "")
    if not target.get("npc_id") and (wr_ent.get("npc_id") or wr_ent.get("npc_key")):
        target["npc_id"] = str(wr_ent.get("npc_id") or wr_ent.get("npc_key") or "")
    if not has_contact_row and wr_ent.get("affinity_score") is not None:
        wr_sc = int(wr_ent.get("affinity_score") or 0)
        target["affinity_score"] = wr_sc
        target["relationship_score"] = wr_sc
    return target


def _format_world_lore_entity_for_ui(ent: dict[str, Any]) -> dict[str, Any]:
    """Formats internal world_lore entries (such as `_macro_world_state`) for player-facing Codex UI."""
    out = dict(ent)
    raw_name = str(out.get("name") or "").strip()
    raw_type = str(out.get("entity_type") or "").strip()
    raw_desc = str(out.get("description") or "").strip()

    is_macro = bool(
        raw_name == "_macro_world_state"
        or "| CURRENT RUMOR:" in raw_desc
        or "| FLASHPOINT:" in raw_desc
    )
    if raw_type:
        out["entity_type_label"] = (
            "World Lore" if raw_type.lower() == "world_lore" else raw_type.replace("_", " ").title()
        )

    if is_macro:
        out["is_macro_world_state"] = True
        if raw_name == "_macro_world_state":
            out["raw_name"] = raw_name
            out["name"] = "Regional Power Dynamics"
            out["display_name"] = "Regional Power Dynamics"

        macro_conflict = raw_desc
        current_rumor = str(out.get("current_rumor") or "").strip()
        flashpoint = str(out.get("flashpoint") or "").strip()

        segments = re.split(r"\s*\|\s*(?=(?:CURRENT\s+RUMOR|FLASHPOINT)\s*:)", raw_desc, flags=re.IGNORECASE)
        conflict_parts: list[str] = []
        for seg in segments:
            s_clean = seg.strip()
            if not s_clean:
                continue
            m_rumor = re.match(r"^CURRENT\s+RUMOR\s*:\s*(.+)$", s_clean, flags=re.IGNORECASE | re.DOTALL)
            m_flash = re.match(r"^FLASHPOINT\s*:\s*(.+)$", s_clean, flags=re.IGNORECASE | re.DOTALL)
            if m_rumor:
                current_rumor = m_rumor.group(1).strip()
            elif m_flash:
                flashpoint = m_flash.group(1).strip()
            else:
                conflict_parts.append(s_clean)
        if conflict_parts:
            macro_conflict = " ".join(conflict_parts).strip()

        out["description"] = macro_conflict
        if current_rumor:
            out["current_rumor"] = current_rumor
        if flashpoint:
            out["flashpoint"] = flashpoint
            if not out.get("location"):
                out["location"] = flashpoint

    return out


@router.get("/api/lorebook/{session_id}")
async def get_lorebook(session_id: int, user_id: int | None = Query(None), request: Request = None):
    """Fetches lorebook entities grouped by category, restricting person entities to discovered characters."""
    from mechanics.characters.persona import infer_contact_gender
    from mechanics.intimacy.appearance import normalize_appearance

    user_id = user_id if isinstance(user_id, (int, str)) and not isinstance(user_id, bool) else None
    raw_sess = await adb(db.get_session, session_id)
    eff_uid = None
    if raw_sess:
        _, eff_uid = await verify_session_participant(request, session_id, user_id, session=raw_sess)
    else:
        await _verify_missing_session_codex_auth(request, user_id)
    session = raw_sess or {}
    scen_key = str(session.get("scenario") or "fantasy")
    curr_npcs = session.get("current_npcs") or []
    party_npcs = await adb(db.get_session_party_npcs, session_id) or []

    valid_uid = (
        user_id
        if isinstance(user_id, int)
        else (int(user_id) if isinstance(user_id, str) and user_id.isdigit() else None)
    )
    lookup_uid = valid_uid or eff_uid or session.get("host_user_id") or 0
    settings = await adb(db.get_settings, lookup_uid) if lookup_uid else {}
    debug_reveal_all = await resolve_debug_reveal_all(request, settings)
    phys_st = session.get("physical_state") if isinstance(session.get("physical_state"), dict) else None

    from content import scenario_data as _sd_lore

    if _sd_lore.is_anomalous_incursions_scenario(scen_key):
        from mechanics.characters.rosters.agent_roster import prune_unmet_preseeded_special_agents

        await adb(prune_unmet_preseeded_special_agents, session_id)

    grouped = await adb(db.get_lorebook, session_id)
    commitments = await adb(db.get_active_commitments, session_id)
    contacts = await _get_contacts_ro(session_id)
    school_roster = await adb(db.get_school_roster, session_id) or []
    dir_by_name = {str(d.get("name", "")).strip().lower(): d for d in school_roster if d.get("name")}
    wr_rows_codex = await adb(db.get_world_roster, session_id, include_legacy_rosters=False) or []
    wr_by_name = {str(w.get("name", "")).strip().lower(): w for w in wr_rows_codex if w.get("name")}

    contact_map = {(c.get("name") or "").lower().strip(): c for c in contacts if c.get("name")}

    char_row = await adb(db.get_character, lookup_uid, session_id=session_id) if lookup_uid else None
    player_char_name = str((char_row or {}).get("name") or session.get("character_name") or "").strip().lower()

    party_names = {
        str(p.get("name", "")).strip().lower()
        for p in (party_npcs or [])
        if isinstance(p, dict) and p.get("name")
    } | {str(p).strip().lower() for p in (party_npcs or []) if isinstance(p, str) and p.strip()}

    from mechanics.social.relationships.relationships_engine import (
        _is_ephemeral_desire_npc,
        collect_met_npc_names,
        is_npc_discovered_by_player,
        is_unlocked_contact,
    )

    real_contact_names: set[str] = {
        str(c.get("name") or "").strip().lower()
        for c in (contacts or [])
        if isinstance(c, dict) and c.get("name") and not _is_ephemeral_desire_npc(c)
    } | {
        str(w.get("name") or "").strip().lower()
        for w in (wr_rows_codex or [])
        if isinstance(w, dict)
        and w.get("name")
        and not _is_ephemeral_desire_npc(w)
        and (bool(w.get("met_in_person")) or str(w.get("tier_status") or "").strip().lower() in ("acquaintance", "promoted"))
    }
    ephemeral_desire_names: set[str] = {
        str(c.get("name") or "").strip().lower()
        for c in (contacts or [])
        if isinstance(c, dict) and c.get("name") and _is_ephemeral_desire_npc(c)
    } | {
        str(n.get("name") or "").strip().lower()
        for n in (curr_npcs or [])
        if isinstance(n, dict) and n.get("name") and _is_ephemeral_desire_npc(n)
    } | {
        str(w.get("name") or "").strip().lower()
        for w in (wr_rows_codex or [])
        if isinstance(w, dict) and w.get("name") and _is_ephemeral_desire_npc(w)
    }
    met_in_story_names = collect_met_npc_names(
        session,
        party_npcs=party_npcs,
        player_char_name=player_char_name,
        real_contact_names=real_contact_names,
    )
    codex_char_id = int((char_row or {}).get("id") or 0)
    codex_ui_lang = str((settings or {}).get("ui_language") or "en")
    codex_fow_ctx = await adb(
        _preload_fog_of_war_context,
        session_id,
        codex_char_id,
        party_names,
        codex_ui_lang,
        contacts,
        party_npcs,
        scen_key,
        session if raw_sess else None,
        char_row if isinstance(char_row, dict) else None,
    )

    nodes_by_id = (codex_fow_ctx or {}).get("nodes_by_id") or {}
    discovered_people_names = set()
    all_entities = []

    if isinstance(grouped, dict):
        for cat, items in list(grouped.items()):
            formatted_non_person: list[dict[str, Any]] = []
            for it in items:
                it_dict = dict(it)
                is_person = cat == "person" or it_dict.get("entity_type") == "person"

                if is_person:
                    p_name = (it_dict.get("name") or "").lower().strip()
                    if p_name == player_char_name:
                        continue
                    c = contact_map.get(p_name)
                    wr_ent = _find_wr_entry(it_dict.get("name") or p_name, wr_by_name, wr_rows_codex)
                    if (
                        (c is not None and _is_ephemeral_desire_npc(c))
                        or _is_ephemeral_desire_npc(it_dict)
                        or (wr_ent is not None and _is_ephemeral_desire_npc(wr_ent))
                        or p_name in ephemeral_desire_names
                    ):
                        continue
                    dir_entry = dir_by_name.get(p_name)
                    score = int(it_dict.get("relationship_score", 0) or 0)
                    if c:
                        score = int(c.get("relationship_score", 0) or 0)
                    elif wr_ent and wr_ent.get("affinity_score") is not None:
                        score = int(wr_ent.get("affinity_score") or 0)

                    is_discovered = is_npc_discovered_by_player(
                        p_name,
                        c,
                        met_in_story_names,
                        party_names=party_names,
                        score_override=score,
                    )
                    if not is_discovered:
                        continue

                    it_dict["relationship_score"] = score
                    if c:
                        b_info = _parse_json_obj(c.get("basic_info"), {})
                        it_dict["grade"] = it_dict.get("grade") or b_info.get("grade") or ""
                        it_dict["club"] = it_dict.get("club") or b_info.get("club") or ""
                        it_dict["mannerisms"] = it_dict.get("mannerisms") or b_info.get("mannerisms") or ""
                        it_dict["description"] = it_dict.get("description") or b_info.get("description") or ""
                        it_dict["race"] = c.get("race") or it_dict.get("race") or b_info.get("race") or "human"
                        it_dict["gender"] = c.get("gender") or it_dict.get("gender") or b_info.get("gender") or ""
                        it_dict["role"] = it_dict.get("role") or b_info.get("role") or b_info.get("occupation") or ""
                        if c.get("appearance"):
                            it_dict["appearance"] = c["appearance"]
                            it_dict["appearance_json"] = c.get("appearance_json") or json.dumps(c["appearance"])

                    if dir_entry:
                        it_dict["grade"] = it_dict.get("grade") or dir_entry.get("grade") or ""
                        it_dict["club"] = it_dict.get("club") or dir_entry.get("club") or ""
                        it_dict["mannerisms"] = it_dict.get("mannerisms") or dir_entry.get("mannerisms") or ""
                        it_dict["race"] = dir_entry["race"] if dir_entry.get("race") else (it_dict.get("race") or "human")
                        it_dict["gender"] = dir_entry["gender"] if dir_entry.get("gender") else (it_dict.get("gender") or "")
                        it_dict["role"] = it_dict.get("role") or dir_entry.get("role") or ""
                    if wr_ent:
                        _overlay_wr_identity_and_workplace(
                            it_dict,
                            wr_ent,
                            nodes_by_id,
                            has_contact_row=bool(c),
                            dir_entry=dir_entry,
                        )
                    if not c and wr_ent:
                        it_dict["tier_status"] = str(wr_ent.get("tier_status") or "acquaintance")

                    matched_curr_npc = next(
                        (n for n in curr_npcs if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == p_name),
                        None,
                    )
                    if matched_curr_npc:
                        c_role_val = matched_curr_npc.get("role")
                        if c_role_val and str(c_role_val).lower() != "none":
                            it_dict["role"] = it_dict.get("role") or str(c_role_val)
                        if matched_curr_npc.get("grade"):
                            it_dict["grade"] = it_dict.get("grade") or str(matched_curr_npc["grade"])
                        if matched_curr_npc.get("club"):
                            it_dict["club"] = it_dict.get("club") or str(matched_curr_npc["club"])

                    if not it_dict.get("role") or str(it_dict.get("role")).lower() == "none":
                        desc_str = str(it_dict.get("description") or "")
                        m_desc_role = re.search(r"\(([^)]+)\)", desc_str)
                        if m_desc_role:
                            extracted_role = m_desc_role.group(1).strip()
                            if extracted_role and not any(k in extracted_role.lower() for k in ("née", "nee", "formerly")):
                                it_dict["role"] = extracted_role

                    it_dict["grade"] = _infer_school_grade_badge(
                        it_dict.get("role") or "", it_dict.get("grade") or "", scen_key
                    )

                    raw_g = str(it_dict.get("gender") or "").strip().lower()
                    if not raw_g or raw_g in ("unknown", "none"):
                        it_dict["gender"] = (
                            infer_contact_gender({"name": it_dict.get("name"), "basic_info": it_dict}) or "female"
                        )

                    app = it_dict.get("appearance")
                    if isinstance(app, str):
                        try:
                            app = json.loads(app)
                        except (json.JSONDecodeError, TypeError, ValueError):
                            app = {}
                    if not isinstance(app, dict):
                        app = {}

                    has_full_app = bool(
                        app.get("eye_color") and app.get("hair_color") and (app.get("stature") or app.get("physique"))
                    )
                    if not has_full_app:
                        norm_app = normalize_appearance(
                            app,
                            gender=it_dict["gender"],
                            race=it_dict.get("race", "human"),
                            scen_key=scen_key,
                            desc=it_dict.get("description", ""),
                            name=it_dict.get("name", ""),
                        )
                        it_dict["appearance"] = norm_app
                        it_dict["appearance_json"] = json.dumps(norm_app)

                    it_basic = it_dict.get("basic_info") or {}
                    if isinstance(it_basic, str):
                        try:
                            it_basic = json.loads(it_basic)
                        except (json.JSONDecodeError, TypeError, ValueError):
                            it_basic = {}
                    if not it_basic.get("role"):
                        it_basic["role"] = it_dict.get("role") or ""
                    if not it_basic.get("grade"):
                        it_basic["grade"] = it_dict.get("grade") or ""
                    if not it_basic.get("club"):
                        it_basic["club"] = it_dict.get("club") or ""
                    it_basic.setdefault("race", it_dict.get("race") or "human")
                    it_basic.setdefault("gender", it_dict["gender"])
                    it_basic.setdefault("description", it_dict.get("description") or "")
                    it_basic.setdefault("mannerisms", it_dict.get("mannerisms") or "")
                    it_dict["basic_info"] = it_basic

                    pre_work_lbl = str(it_dict.get("workplace_label") or "")
                    pre_work_nid = str(it_dict.get("workplace_node_id") or "")
                    pre_origin = str(it_dict.get("origin") or "")
                    enriched_person = _enrich_contact_record(
                        it_dict,
                        session_id,
                        scen_key,
                        debug_reveal_all,
                        phys_st=phys_st,
                        party_names=party_names,
                        fow_context=codex_fow_ctx,
                    )
                    it_dict.update(enriched_person)
                    if pre_work_lbl and not it_dict.get("workplace_label"):
                        it_dict["workplace_label"] = pre_work_lbl
                    if pre_work_nid and not it_dict.get("workplace_node_id"):
                        it_dict["workplace_node_id"] = pre_work_nid
                    if pre_origin and not it_dict.get("origin"):
                        it_dict["origin"] = pre_origin
                    it_dict["is_contact"] = bool(
                        c is not None and is_unlocked_contact(c, party_names, met_in_story_names=met_in_story_names)
                    )
                    it_dict["is_discovered"] = True

                    discovered_people_names.add(p_name)
                    all_entities.append(it_dict)
                else:
                    formatted_ent = _format_world_lore_entity_for_ui(it_dict)
                    all_entities.append(formatted_ent)
                    formatted_non_person.append(formatted_ent)
            if cat != "person" and formatted_non_person:
                grouped[cat] = formatted_non_person

        for c in contacts:
            if _is_ephemeral_desire_npc(c):
                continue
            c_name = str(c.get("name") or "").strip()
            c_name_lower = c_name.lower()
            if not c_name or c_name_lower == player_char_name or c_name_lower in discovered_people_names:
                continue

            score = int(c.get("relationship_score", 0) or 0)
            is_discovered_c = is_npc_discovered_by_player(
                c_name_lower,
                c,
                met_in_story_names,
                party_names=party_names,
                score_override=score,
            )
            if not is_discovered_c:
                continue

            b_info = _parse_json_obj(c.get("basic_info"), {})
            dir_entry_c = dir_by_name.get(c_name_lower)
            wr_ent_c = _find_wr_entry(c_name, wr_by_name, wr_rows_codex)
            p_dict = dict(c)
            p_dict["name"] = c_name
            p_dict["basic_info"] = b_info
            if wr_ent_c:
                _overlay_wr_identity_and_workplace(
                    p_dict,
                    wr_ent_c,
                    nodes_by_id,
                    has_contact_row=True,
                    dir_entry=dir_entry_c,
                )
            p_bi = p_dict.get("basic_info") or {}
            c_gender = (
                (dir_entry_c.get("gender") if dir_entry_c else None)
                or p_dict.get("gender")
                or p_bi.get("gender")
                or (wr_ent_c.get("gender") if wr_ent_c else None)
                or infer_contact_gender({"name": c_name, "basic_info": p_bi})
                or "female"
            )
            c_race = (
                (dir_entry_c.get("race") if dir_entry_c else None)
                or p_dict.get("race")
                or p_bi.get("race")
                or (wr_ent_c.get("race") if wr_ent_c else None)
                or "human"
            )
            c_app = _parse_json_obj(p_dict.get("appearance"), {})
            if not (c_app.get("eye_color") and c_app.get("hair_color")):
                c_app = normalize_appearance(
                    c_app or {},
                    gender=c_gender,
                    race=c_race,
                    scen_key=scen_key,
                    desc=p_bi.get("description", ""),
                    name=c_name,
                )

            p_dict["role"] = (
                p_bi.get("role")
                or p_bi.get("occupation")
                or (dir_entry_c.get("role") if dir_entry_c else None)
                or p_dict.get("role")
                or "Contact"
            )
            p_dict["race"] = c_race
            p_dict["gender"] = c_gender
            raw_c_grade = p_bi.get("grade") or (dir_entry_c.get("grade") if dir_entry_c else "") or ""
            p_dict["grade"] = _infer_school_grade_badge(p_dict["role"], raw_c_grade, scen_key)
            p_dict["club"] = p_bi.get("club") or (dir_entry_c.get("club") if dir_entry_c else "") or ""
            p_dict["mannerisms"] = p_bi.get("mannerisms") or (dir_entry_c.get("mannerisms") if dir_entry_c else "") or ""
            p_dict["description"] = (
                p_bi.get("description") or (dir_entry_c.get("personality_summary") if dir_entry_c else "") or ""
            )
            p_dict["appearance"] = c_app
            p_dict["appearance_json"] = json.dumps(c_app)
            p_dict["entity_type"] = "person"
            p_dict["basic_info"] = p_bi
            p_dict["relationship_score"] = score
            p_dict["is_contact"] = bool(is_unlocked_contact(c, party_names, met_in_story_names=met_in_story_names))
            p_dict["is_discovered"] = True
            c_work_lbl = str(p_dict.get("workplace_label") or "")
            c_work_nid = str(p_dict.get("workplace_node_id") or "")
            c_origin = str(p_dict.get("origin") or "")

            enriched_p = _enrich_contact_record(
                p_dict,
                session_id,
                scen_key,
                debug_reveal_all,
                phys_st=phys_st,
                party_names=party_names,
                fow_context=codex_fow_ctx,
            )
            p_dict.update(enriched_p)
            if c_work_lbl and not p_dict.get("workplace_label"):
                p_dict["workplace_label"] = c_work_lbl
            if c_work_nid and not p_dict.get("workplace_node_id"):
                p_dict["workplace_node_id"] = c_work_nid
            if c_origin and not p_dict.get("origin"):
                p_dict["origin"] = c_origin
            grouped.setdefault("person", []).append(p_dict)
            all_entities.append(p_dict)
            discovered_people_names.add(c_name_lower)

        for met_name_lower in met_in_story_names:
            if met_name_lower in discovered_people_names or met_name_lower == player_char_name or met_name_lower in ephemeral_desire_names:
                continue
            wr_entry_m = _find_wr_entry(met_name_lower, wr_by_name, wr_rows_codex)
            r_entry = dir_by_name.get(met_name_lower) or wr_entry_m
            matched_curr_npc = None
            for n in curr_npcs:
                if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == met_name_lower:
                    matched_curr_npc = n
                    break
            if (
                (wr_entry_m is not None and _is_ephemeral_desire_npc(wr_entry_m))
                or (matched_curr_npc is not None and _is_ephemeral_desire_npc(matched_curr_npc))
            ):
                continue

            display_name = (
                (r_entry.get("name") if r_entry else None)
                or (matched_curr_npc.get("name") if matched_curr_npc else met_name_lower.title())
            )
            synth_gender = (
                (r_entry.get("gender") if r_entry else None)
                or (matched_curr_npc.get("gender") if matched_curr_npc else None)
                or infer_contact_gender({"name": display_name, "basic_info": matched_curr_npc or {}})
                or "female"
            )
            synth_race = (
                (r_entry.get("race") if r_entry else None)
                or (matched_curr_npc.get("race") if matched_curr_npc else None)
                or "human"
            )
            synth_role = (
                (r_entry.get("role") if r_entry else None)
                or (matched_curr_npc.get("role") if matched_curr_npc else "Acquaintance")
            )
            raw_s_grade = (
                (r_entry.get("grade") if r_entry else None)
                or (matched_curr_npc.get("grade") if matched_curr_npc else "")
                or ""
            )
            synth_grade = _infer_school_grade_badge(synth_role, raw_s_grade, scen_key)
            synth_club = (
                (r_entry.get("club") if r_entry else None)
                or (matched_curr_npc.get("club") if matched_curr_npc else "")
                or ""
            )
            synth_desc = (
                (r_entry.get("personality_summary") if r_entry else None)
                or (matched_curr_npc.get("description") if matched_curr_npc else "")
                or ""
            )
            r_app = _parse_json_obj(r_entry.get("appearance") if r_entry else None, {})
            scene_app = (
                matched_curr_npc.get("appearance")
                if isinstance(matched_curr_npc, dict) and isinstance(matched_curr_npc.get("appearance"), dict)
                else {}
            )
            seed_app = {**r_app, **{k: v for k, v in scene_app.items() if v not in (None, "", "Unknown", "unknown")}}
            if not (seed_app.get("eye_color") and seed_app.get("hair_color")):
                synth_app = normalize_appearance(
                    seed_app,
                    gender=synth_gender,
                    race=synth_race,
                    scen_key=scen_key,
                    desc=synth_desc,
                    name=display_name,
                )
            else:
                synth_app = seed_app
            p_dict = {
                "name": display_name,
                "formal_title": (r_entry.get("formal_title") if r_entry else "") or "",
                "role": synth_role,
                "grade": synth_grade,
                "club": synth_club,
                "race": synth_race,
                "gender": synth_gender,
                "description": synth_desc,
                "appearance": synth_app,
                "appearance_json": json.dumps(synth_app),
                "basic_info": {
                    "role": synth_role,
                    "grade": synth_grade,
                    "club": synth_club,
                    "race": synth_race,
                    "gender": synth_gender,
                    "description": synth_desc,
                },
                "entity_type": "person",
                "relationship_score": 0,
                "is_contact": False,
                "is_discovered": True,
            }
            if wr_entry_m:
                _overlay_wr_identity_and_workplace(
                    p_dict,
                    wr_entry_m,
                    nodes_by_id,
                    has_contact_row=False,
                    dir_entry=dir_by_name.get(met_name_lower),
                )
                p_dict["tier_status"] = str(wr_entry_m.get("tier_status") or "acquaintance")
            m_work_lbl = str(p_dict.get("workplace_label") or "")
            m_work_nid = str(p_dict.get("workplace_node_id") or "")
            m_origin = str(p_dict.get("origin") or "")
            m_tier = str(p_dict.get("tier_status") or "")
            enriched_p = _enrich_contact_record(
                p_dict,
                session_id,
                scen_key,
                debug_reveal_all,
                phys_st=phys_st,
                party_names=party_names,
                fow_context=codex_fow_ctx,
            )
            p_dict.update(enriched_p)
            if m_work_lbl and not p_dict.get("workplace_label"):
                p_dict["workplace_label"] = m_work_lbl
            if m_work_nid and not p_dict.get("workplace_node_id"):
                p_dict["workplace_node_id"] = m_work_nid
            if m_origin and not p_dict.get("origin"):
                p_dict["origin"] = m_origin
            if m_tier:
                p_dict["tier_status"] = m_tier
            p_dict["is_discovered"] = True
            grouped.setdefault("person", []).append(p_dict)
            all_entities.append(p_dict)
            discovered_people_names.add(met_name_lower)

        for wr in wr_rows_codex:
            if not isinstance(wr, dict) or _is_ephemeral_desire_npc(wr):
                continue
            wr_name = str(wr.get("name") or "").strip()
            wr_name_low = wr_name.lower()
            if not wr_name or wr_name_low == player_char_name or wr_name_low in discovered_people_names:
                continue
            wr_tier = str(wr.get("tier_status") or "").strip().lower()
            if not (bool(wr.get("met_in_person")) or wr_tier in ("acquaintance", "promoted")):
                continue
            wr_bi_d = _parse_json_obj(wr.get("basic_info"), {})
            if wr_bi_d.get("is_anomalous_entity") or wr_bi_d.get("non_hostile_anomaly"):
                continue
            if wr_bi_d.get("offscreen_ripple_only") and not wr.get("met_in_person"):
                continue

            wr_in = _build_acquaintance_input_dict(wr, session_id, nodes_by_id)
            wr_in["tier_status"] = wr_tier or "acquaintance"
            wr_gender = str(
                wr_in.get("gender")
                or infer_contact_gender({"name": wr_name, "basic_info": wr_in.get("basic_info") or {}})
                or "female"
            )
            wr_race = str(wr_in.get("race") or "human")
            wr_in["gender"] = wr_gender
            if not (wr_in["appearance"].get("eye_color") and wr_in["appearance"].get("hair_color")):
                wr_in["appearance"] = normalize_appearance(
                    wr_in["appearance"] or {},
                    gender=wr_gender,
                    race=wr_race,
                    scen_key=scen_key,
                    desc=str((wr_in.get("basic_info") or {}).get("description") or ""),
                    name=wr_name,
                )
            wr_in["appearance_json"] = json.dumps(wr_in["appearance"])
            wr_in["grade"] = _infer_school_grade_badge(
                wr_in.get("role") or "", str((wr_in.get("basic_info") or {}).get("grade") or ""), scen_key
            )
            wr_in["entity_type"] = "person"
            wr_in["is_contact"] = False
            wr_in["is_discovered"] = True
            wr_work_lbl = str(wr_in.get("workplace_label") or "")
            wr_work_nid = str(wr_in.get("workplace_node_id") or "")
            wr_origin = str(wr_in.get("origin") or "")
            enriched_wr = _enrich_contact_record(
                wr_in,
                session_id,
                scen_key,
                debug_reveal_all,
                phys_st=phys_st,
                party_names=party_names,
                fow_context=codex_fow_ctx,
            )
            wr_in.update(enriched_wr)
            if wr_work_lbl and not wr_in.get("workplace_label"):
                wr_in["workplace_label"] = wr_work_lbl
            if wr_work_nid and not wr_in.get("workplace_node_id"):
                wr_in["workplace_node_id"] = wr_work_nid
            if wr_origin and not wr_in.get("origin"):
                wr_in["origin"] = wr_origin
            wr_in["tier_status"] = wr_tier or "acquaintance"
            wr_in["is_contact"] = False
            wr_in["is_discovered"] = True
            grouped.setdefault("person", []).append(wr_in)
            all_entities.append(wr_in)
            discovered_people_names.add(wr_name_low)

        grouped["person"] = [e for e in all_entities if e.get("entity_type") == "person"]

    return {
        "categories": grouped,
        "entities": all_entities,
        "commitments": _enrich_commitments_for_ui(session_id, commitments, contacts),
        "world_pulse": await adb(build_client_world_pulse_payload, session_id),
    }


@router.get("/api/search/{session_id}")
async def search_session_archive(
    session_id: int,
    q: str = Query(..., min_length=2, max_length=120),
    limit: int = Query(20, ge=1, le=50),
    user_id: int | None = Query(None),
    request: Request = None,
):
    """Search across indexed session digests, history, clues, lorebook, contacts, quests, and phone messages."""
    session, auth_uid = await verify_session_participant(request, session_id, user_id)
    lookup_uid = auth_uid or session.get("host_user_id") or 0
    settings = await adb(db.get_settings, lookup_uid) if lookup_uid else {}
    reveal_all = await resolve_debug_reveal_all(request, settings)
    quest_redactor = (
        None
        if reveal_all
        else (lambda qd: game_engine.redact_quest_for_fog_of_war(session_id, qd, reveal_all=False))
    )
    return await adb(
        db.search_session_archive,
        session_id,
        q,
        limit=limit,
        reveal_all=reveal_all,
        quest_redactor=quest_redactor,
    )
