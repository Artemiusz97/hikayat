"""Procedural faction leadership rosters, rank promotions, social modifiers, and LLM context.

Belongs here: leadership roster generation, promotion trials, affiliation odds, and prompt formatting.
Does not belong here: starter faction seeding (`factions_rosters.py`) or DB reputation state (`factions_anomalous.py`).
"""
from __future__ import annotations

import random
from contextlib import nullcontext
from typing import Any, Dict, List, Mapping, Optional

from content import scenario_data
from db.social.roster_adapters import slugify_npc_id
from .factions_access import infer_anomalous_faction_archetype, is_school_club_faction
from .factions_catalog import (
    ANOMALOUS_FACTION_SPECS,
    FACTION_HIERARCHIES,
    get_faction_tier,
    get_hierarchy,
    get_rank_title,
    guess_hierarchy_template,
    is_spirit_court_faction,
)

_ANOMALOUS_ADULT_ARCHETYPES: frozenset[str] = frozenset({
    "public_agency",
    "private_agency_1",
    "private_agency_2",
    "monastic_order",
    "cult_faction",
    "clandestine_faction",
})


def _uow_ctx() -> Any:
    """Participate in the caller's active UnitOfWork when present; otherwise open one."""
    import db

    return nullcontext() if db.is_in_uow() else db.UnitOfWork()


def _resolve_eff_scen_key(scen_key: str = "", session_id: int | None = None) -> str:
    eff_scen = str(scen_key or "").strip()
    if not eff_scen and session_id and int(session_id) > 0:
        import db

        meta = db.get_session_meta(int(session_id)) or {}
        eff_scen = str(meta.get("scenario") or "").strip()
    return eff_scen


def _is_anomalous_adult_faction(
    faction: Mapping[str, Any] | None,
    scen_key: str = "",
    *,
    session_id: int | None = None,
) -> bool:
    if not isinstance(faction, Mapping):
        return False
    eff_scen = _resolve_eff_scen_key(scen_key, session_id)
    if not scenario_data.is_anomalous_incursions_scenario(eff_scen):
        return False
    return infer_anomalous_faction_archetype(dict(faction)) in _ANOMALOUS_ADULT_ARCHETYPES


def _is_closed_special_cast_faction(
    faction: Mapping[str, Any] | None,
    scen_key: str = "",
    *,
    session_id: int | None = None,
) -> bool:
    if not isinstance(faction, Mapping):
        return False
    return (
        _is_anomalous_adult_faction(faction, scen_key=scen_key, session_id=session_id)
        or is_spirit_court_faction(faction)
    )


def _derive_role_key(role_or_title: Any) -> str:
    raw = str(role_or_title or "").strip()
    if not raw:
        return ""
    for sep in ("—", "–"):
        if sep in raw:
            raw = raw.split(sep)[-1].strip()
    return slugify_npc_id(raw)


def _resolve_faction_hq_node_id(session_id: int, faction: Mapping[str, Any]) -> str:
    import db

    hq_node = str(faction.get("hq_node_id") or "").strip()
    if hq_node:
        return hq_node
    hq_loc = str(faction.get("hq_location_id") or "").strip()
    if session_id and hq_loc:
        try:
            resolved = str(db.resolve_node_id_from_location(int(session_id), hq_loc) or "").strip()
            if resolved:
                return resolved
        except Exception:
            pass
    arch = infer_anomalous_faction_archetype(dict(faction))
    spec_hq = str((ANOMALOUS_FACTION_SPECS.get(arch) or {}).get("hq_id") or "").strip()
    return spec_hq


def _unique_slug_id(name: str, used_ids: set[str]) -> str:
    base = slugify_npc_id(name) or "faction_officer"
    cand = base
    idx = 2
    while cand.lower() in used_ids:
        cand = f"{base}_{idx}"
        idx += 1
    used_ids.add(cand.lower())
    return cand


# ---------------------------------------------------------------- Procedural Leadership Roster Generator
def _random_npc_name(used: set, scen_key: str = "") -> str:
    """Generate a unique scenario-accurate NPC name not already in `used`."""
    from content import namegen
    for _ in range(50):
        name = namegen.generate_person_name(scen_key or "fantasy")
        if name not in used:
            return name
    return namegen.generate_person_name(scen_key or "fantasy")


def generate_procedural_leadership_roster(arg1: str, arg2: str = "",
                                          arg3: str = "") -> List[Dict[str, Any]]:
    """
    Lazily generate a full leadership roster with unique random NPC names for each rank tier.
    Accepts (template, scen_key), (faction_name, template, scen_key), or keyword arguments.
    Returns list ordered rank 4 (leader) down to rank 1 (entry).
    Each entry: {rank, title, name, is_player, is_vacant}
    """

    # Disambiguate arguments
    template = ""
    scen_key = ""
    faction_name = ""

    known_templates = set(FACTION_HIERARCHIES.keys())
    known_scenarios = set(scenario_data.load_scenarios().keys())
    args = [a for a in (arg1, arg2, arg3) if a]

    for a in args:
        if a in known_templates and not template:
            template = a
        elif a in known_scenarios:
            scen_key = a
        elif not faction_name:
            faction_name = a

    if not template:
        if faction_name:
            template = guess_hierarchy_template(faction_name, scen_key)
        else:
            template = "default"

    tiers = get_hierarchy(template)
    used_names: set = set()
    used_ids: set[str] = set()
    roster = []
    for tier in reversed(tiers):  # Build from highest rank first
        name = _random_npc_name(used_names, scen_key)
        used_names.add(name)
        roster.append({
            "rank": tier["rank"],
            "title": tier["title"],
            "name": name,
            "npc_id": _unique_slug_id(name, used_ids),
            "is_player": False,
            "is_vacant": False,
        })
    roster.sort(key=lambda x: x["rank"], reverse=True)
    return roster


def promote_player_in_roster(
    roster: List[Dict[str, Any]],
    player_name: str,
    new_rank: int,
    template: str,
    *,
    session_id: int | None = None,
    faction_id: str | None = None,
    is_anomalous_5tier: bool = False,
    current_day: int = 1,
    turn_number: int = 1,
    scen_key: str = "",
) -> List[Dict[str, Any]]:
    """
    Usurp the NPC at new_rank, place the player there, and shift the displaced NPC down.
    For Anomalous 1-5 adult factions, never displaces the NPC Director or inserts `is_player`.
    When `session_id` and `faction_id` are provided, persists and reconciles atomically inside
    the caller's `db.UnitOfWork()`.
    """
    eff_anom_5tier = bool(is_anomalous_5tier)
    if not eff_anom_5tier and session_id and faction_id:
        import db
        fac_row = db.get_faction(int(session_id), str(faction_id))
        if fac_row and _is_anomalous_adult_faction(fac_row, scen_key=scen_key, session_id=int(session_id)):
            eff_anom_5tier = True

    if eff_anom_5tier:
        preserved = [dict(e) for e in (roster or [])]
        preserved.sort(key=lambda x: int(x.get("rank") or 0), reverse=True)
        if session_id and faction_id:
            reconcile_faction_officer_binding(
                int(session_id),
                faction_id=str(faction_id),
                event="sync",
                current_day=int(current_day or 1),
                turn_number=int(turn_number or 1),
                scen_key=scen_key,
            )
        return preserved

    new_title = get_rank_title(template, new_rank)
    displaced_entry: Optional[Dict[str, Any]] = None
    overwritten_entry: Optional[Dict[str, Any]] = None

    updated = []
    for entry in roster:
        if entry["rank"] == new_rank:
            if not entry.get("is_player") and not entry.get("is_vacant") and (entry.get("name") or entry.get("npc_id")):
                displaced_entry = dict(entry)
            updated.append({
                "rank": new_rank,
                "title": new_title,
                "name": player_name,
                "npc_id": "",
                "is_player": True,
                "is_vacant": False,
            })
        else:
            updated.append(dict(entry))

    # Shift displaced NPC to rank - 1 if a slot exists and is held by an NPC
    if displaced_entry:
        lower_rank = new_rank - 1
        if lower_rank >= 1:
            for entry in updated:
                if entry["rank"] == lower_rank and not entry.get("is_player"):
                    if not entry.get("is_vacant") and (entry.get("name") or entry.get("npc_id")):
                        ev_nid = str(entry.get("npc_id") or "").strip().lower()
                        disp_nid = str(displaced_entry.get("npc_id") or "").strip().lower()
                        ev_name = str(entry.get("name") or "").strip().lower()
                        disp_name = str(displaced_entry.get("name") or "").strip().lower()
                        if (ev_nid and ev_nid != disp_nid) or (not ev_nid and ev_name != disp_name):
                            overwritten_entry = dict(entry)
                    keep_rank = entry["rank"]
                    keep_title = entry.get("title") or get_rank_title(template, keep_rank)
                    entry.clear()
                    entry.update(displaced_entry)
                    entry["rank"] = keep_rank
                    entry["title"] = keep_title
                    entry["is_player"] = False
                    entry["is_vacant"] = False
                    entry.pop("vacant_since_day", None)
                    break

    updated.sort(key=lambda x: x["rank"], reverse=True)
    if session_id and faction_id:
        import db
        with _uow_ctx():
            sid_i = int(session_id)
            fid_s = str(faction_id)
            db.update_faction_leadership_roster(sid_i, fid_s, updated)
            reconcile_faction_officer_binding(
                sid_i,
                faction_id=fid_s,
                event="promote",
                current_day=int(current_day or 1),
                turn_number=int(turn_number or 1),
                scen_key=scen_key,
            )
            if overwritten_entry is not None:
                ov_key = str(overwritten_entry.get("npc_id") or overwritten_entry.get("name") or "").strip()
                fac_row_ov = db.get_faction(sid_i, fid_s) or {}
                hq_nid_ov = _resolve_faction_hq_node_id(sid_i, fac_row_ov) if fac_row_ov else ""
                wr_over = db.get_world_roster_npc(sid_i, ov_key, include_legacy_rosters=False) if ov_key else None
                if isinstance(wr_over, dict):
                    ov_bi = wr_over.get("basic_info") if isinstance(wr_over.get("basic_info"), dict) else {}
                    ov_bi_fid = str(ov_bi.get("faction_id") or "").strip().lower()
                    if ov_bi_fid in ("", fid_s.lower()):
                        wr_origin = str(wr_over.get("origin") or "").strip().lower()
                        wr_wp = str(wr_over.get("workplace_node_id") or "").strip().lower()
                        clear_wp = bool(
                            wr_origin == "faction_officer"
                            and hq_nid_ov
                            and wr_wp == hq_nid_ov.lower()
                        )
                        db.heal_world_roster_npc_employment(
                            sid_i,
                            str(wr_over.get("npc_id") or ov_key),
                            updates={"workplace_node_id": ""} if clear_wp else None,
                            remove_basic_keys=(
                                "faction_id",
                                "faction_name",
                                "faction_rank",
                                "faction_title",
                                "hq_node_id",
                            ),
                        )
    return updated


def remove_player_from_roster(
    roster: List[Dict[str, Any]],
    player_name: str,
    template: str,
    scen_key: str = "",
    *,
    session_id: int | None = None,
    faction_id: str | None = None,
    current_day: int = 1,
    turn_number: int = 1,
) -> List[Dict[str, Any]]:
    """Remove the player from the roster and replace their slot with a new procedural NPC."""
    used = {e["name"] for e in roster if not e.get("is_player") and e.get("name")}
    used_ids = {str(e.get("npc_id") or "").strip().lower() for e in roster if e.get("npc_id")}
    updated = []
    for entry in roster:
        if entry.get("is_player") and entry.get("name") == player_name:
            new_name = _random_npc_name(used, scen_key)
            used.add(new_name)
            updated.append({
                "rank": entry["rank"],
                "title": entry["title"],
                "name": new_name,
                "npc_id": _unique_slug_id(new_name, used_ids),
                "is_player": False,
                "is_vacant": False,
            })
        else:
            updated.append(dict(entry))
    updated.sort(key=lambda x: x["rank"], reverse=True)
    if session_id and faction_id:
        import db
        with _uow_ctx():
            db.update_faction_leadership_roster(int(session_id), str(faction_id), updated)
            reconcile_faction_officer_binding(
                int(session_id),
                faction_id=str(faction_id),
                event="leave",
                current_day=int(current_day or 1),
                turn_number=int(turn_number or 1),
                scen_key=scen_key,
            )
    return updated


def _resolve_target_faction_for_bind(
    session_id: int,
    factions: List[Dict[str, Any]],
    raw_faction_ref: str,
    facility_node_id: str,
) -> Optional[Dict[str, Any]]:
    import db

    ref_low = str(raw_faction_ref or "").strip().lower()
    fac_nid_low = str(facility_node_id or "").strip().lower()
    if not ref_low or ref_low == "@hq_faction":
        if fac_nid_low:
            for fac in factions:
                if str(fac.get("hq_node_id") or "").strip().lower() == fac_nid_low:
                    return fac
            by_hq = db.get_faction_by_hq(int(session_id), facility_node_id, preloaded_factions=factions)
            if isinstance(by_hq, dict):
                return by_hq
        return None

    for fac in factions:
        fid_low = str(fac.get("faction_id") or "").strip().lower()
        name_low = str(fac.get("name") or "").strip().lower()
        arch_low = infer_anomalous_faction_archetype(fac)
        if ref_low in (fid_low, name_low, arch_low):
            return fac
    return None


def resolve_faction_bound_slot_holder(
    session_id: int,
    bind_spec: Mapping[str, Any],
    *,
    facility_node_id: str,
) -> Dict[str, Any]:
    """Resolve who holds a `bind_faction_rank` venue slot without minting duplicate NPCs.

    Returns `{state: "npc"|"player"|"vacant", npc_id: str|None, faction_id: str|None, rank: int}`.
    Honors optional `role_key` tie-breaking across multi-agent tiers, defaulting to the
    first-listed active officer at that rank.
    """
    import db

    sid = int(session_id or 0)
    target_rank = int(bind_spec.get("rank") or 0)
    if sid <= 0 or target_rank <= 0:
        return {"state": "vacant", "npc_id": None, "faction_id": None, "rank": target_rank}

    factions = db.get_factions(sid) or []
    matched = _resolve_target_faction_for_bind(
        sid,
        factions,
        str(bind_spec.get("faction") or ""),
        str(facility_node_id or ""),
    )
    if not matched:
        return {"state": "vacant", "npc_id": None, "faction_id": None, "rank": target_rank}

    fid = str(matched.get("faction_id") or "")
    roster = matched.get("leadership_roster") or []
    at_rank = [e for e in roster if int(e.get("rank") or 0) == target_rank]
    if any(bool(e.get("is_player")) for e in at_rank):
        return {"state": "player", "npc_id": None, "faction_id": fid, "rank": target_rank}

    wr_by_id: Dict[str, Dict[str, Any]] = {}
    for wr in (db.get_world_roster(sid, include_legacy_rosters=False) or []):
        w_nid = str(wr.get("npc_id") or "").strip().lower()
        if w_nid:
            wr_by_id[w_nid] = wr

    active: List[Dict[str, Any]] = []
    for entry in at_rank:
        if entry.get("is_vacant"):
            continue
        raw_nid = str(entry.get("npc_id") or "").strip()
        raw_name = str(entry.get("name") or "").strip()
        if not raw_nid and not raw_name:
            continue
        eff_nid = raw_nid or slugify_npc_id(raw_name)
        wr_row = wr_by_id.get(eff_nid.lower())
        if wr_row and str(wr_row.get("staff_status") or "active").strip().lower() in ("dead", "arrested"):
            continue
        active.append(entry)

    if not active:
        return {"state": "vacant", "npc_id": None, "faction_id": fid, "rank": target_rank}

    role_key_want = slugify_npc_id(bind_spec.get("role_key") or "")
    chosen = active[0]
    if role_key_want:
        for entry in active:
            e_rk = slugify_npc_id(entry.get("role_key") or "")
            if e_rk and e_rk == role_key_want:
                chosen = entry
                break
            eff_nid = str(entry.get("npc_id") or slugify_npc_id(entry.get("name") or "")).strip().lower()
            wr_row = wr_by_id.get(eff_nid) or {}
            wr_bi = wr_row.get("basic_info") if isinstance(wr_row.get("basic_info"), dict) else {}
            wr_rk = slugify_npc_id(wr_bi.get("role_key") or wr_row.get("role") or "")
            title_rk = _derive_role_key(entry.get("title") or "")
            if role_key_want in (wr_rk, title_rk):
                chosen = entry
                break
        else:
            for entry in active:
                eff_nid = str(entry.get("npc_id") or slugify_npc_id(entry.get("name") or "")).strip().lower()
                wr_row = wr_by_id.get(eff_nid) or {}
                hay = f"{entry.get('role_key') or ''} {entry.get('title') or ''} {wr_row.get('role') or ''}".lower()
                if role_key_want.replace("_", " ") in hay or role_key_want in slugify_npc_id(hay):
                    chosen = entry
                    break

    chosen_nid = str(chosen.get("npc_id") or slugify_npc_id(chosen.get("name") or "")).strip()
    return {"state": "npc", "npc_id": chosen_nid or None, "faction_id": fid, "rank": target_rank}


def reconcile_faction_officer_binding(
    session_id: int,
    *,
    faction_id: int | str | None = None,
    npc_id: str = "",
    event: str = "sync",
    current_day: int = 1,
    turn_number: int = 1,
    scen_key: str = "",
) -> Dict[str, Any]:
    """Reconcile faction `leadership_roster_json` and `world_roster` officer bindings atomically.

    Never mints duplicate NPCs. On `event="casualty"`, immediately marks matching roster slot(s)
    vacant with `vacant_since_day=current_day`.
    """
    import db

    sid = int(session_id or 0)
    summary: Dict[str, Any] = {"updated_factions": 0, "vacated": [], "synced": 0}
    if sid <= 0 or db.is_in_readonly_uow():
        return summary

    evt = str(event or "sync").strip().lower()
    day_i = max(1, int(current_day or 1))
    turn_i = max(0, int(turn_number or 0))
    needle_raw = str(npc_id or "").strip().lower()
    needle_slug = slugify_npc_id(needle_raw) if needle_raw else ""

    with _uow_ctx():
        factions = db.get_factions(sid) or []
        if faction_id is not None and str(faction_id).strip() != "":
            fid_str = str(faction_id).strip().lower()
            target_factions = [
                f for f in factions
                if str(f.get("faction_id") or "").strip().lower() == fid_str
                or (str(f.get("id") or "") != "" and str(f.get("id")) == str(faction_id).strip())
            ]
        else:
            target_factions = factions

        if not target_factions:
            return summary

        eff_scen = _resolve_eff_scen_key(scen_key, sid) if evt == "leave" else str(scen_key or "").strip()
        wr_rows = db.get_world_roster(sid, include_legacy_rosters=False) or []
        wr_by_id: Dict[str, Dict[str, Any]] = {}
        wr_by_name: Dict[str, Dict[str, Any]] = {}
        for wr in wr_rows:
            w_nid = str(wr.get("npc_id") or "").strip().lower()
            w_nm = str(wr.get("name") or "").strip().lower()
            if w_nid:
                wr_by_id[w_nid] = wr
            if w_nm:
                wr_by_name[w_nm] = wr

        resolved_wr_nid = ""
        resolved_wr_name = ""
        if needle_raw:
            matched_wr = wr_by_id.get(needle_raw) or wr_by_id.get(needle_slug) or wr_by_name.get(needle_raw)
            if matched_wr:
                resolved_wr_nid = str(matched_wr.get("npc_id") or "").strip().lower()
                resolved_wr_name = str(matched_wr.get("name") or "").strip().lower()

        for fac in target_factions:
            fid = str(fac.get("faction_id") or "")
            fname = str(fac.get("name") or "")
            hq_node_id = _resolve_faction_hq_node_id(sid, fac)
            roster = [dict(e) for e in (fac.get("leadership_roster") or [])]
            if not roster:
                continue

            changed = False
            for entry in roster:
                if entry.get("is_player"):
                    continue
                e_nid = str(entry.get("npc_id") or "").strip()
                e_nid_low = e_nid.lower()
                e_name = str(entry.get("name") or "").strip()
                e_name_low = e_name.lower()
                e_slug = slugify_npc_id(e_name) if e_name else ""

                matches_target = False
                if evt == "casualty" and needle_raw:
                    matches_target = bool(
                        (e_nid_low and e_nid_low in (needle_raw, needle_slug, resolved_wr_nid))
                        or (e_name_low and e_name_low in (needle_raw, resolved_wr_name))
                        or (e_slug and e_slug in (needle_slug, resolved_wr_nid))
                    )
                elif evt == "sync" and not entry.get("is_vacant"):
                    wr_row = wr_by_id.get(e_nid_low) or wr_by_name.get(e_name_low)
                    if wr_row and str(wr_row.get("staff_status") or "active").strip().lower() in ("dead", "arrested"):
                        matches_target = True

                if matches_target and not entry.get("is_vacant"):
                    wr_row = wr_by_id.get(e_nid_low) or wr_by_name.get(e_name_low)
                    vac_day = day_i
                    if evt == "sync" and wr_row and int(wr_row.get("staff_status_day") or 0) > 0:
                        vac_day = int(wr_row["staff_status_day"])
                    entry["former_npc_id"] = e_nid or (str(wr_row.get("npc_id") or "") if wr_row else "")
                    entry["former_name"] = e_name
                    entry["npc_id"] = ""
                    entry["name"] = ""
                    entry["is_vacant"] = True
                    entry["vacant_since_day"] = vac_day
                    changed = True
                    summary["vacated"].append({
                        "faction_id": fid,
                        "rank": int(entry.get("rank") or 0),
                        "npc_id": entry["former_npc_id"],
                        "vacant_since_day": vac_day,
                    })
                    continue

                if evt in ("sync", "promote", "leave") and not entry.get("is_vacant") and (e_nid_low or e_name_low):
                    wr_row = wr_by_id.get(e_nid_low) or wr_by_name.get(e_name_low)
                    target_rank = int(entry.get("rank") or 1)
                    target_title = str(entry.get("title") or "")
                    if wr_row:
                        cur_bi = dict(wr_row.get("basic_info") or {})
                        needs_wr_update = (
                            cur_bi.get("faction_id") != fid
                            or cur_bi.get("faction_name") != fname
                            or cur_bi.get("faction_rank") != target_rank
                            or cur_bi.get("faction_title") != target_title
                            or (hq_node_id and cur_bi.get("hq_node_id") != hq_node_id)
                        )
                        if needs_wr_update:
                            cur_bi["faction_id"] = fid
                            cur_bi["faction_name"] = fname
                            cur_bi["faction_rank"] = target_rank
                            cur_bi["faction_title"] = target_title
                            if hq_node_id:
                                cur_bi["hq_node_id"] = hq_node_id
                            db.upsert_world_roster_npc(
                                sid,
                                {
                                    "npc_id": wr_row["npc_id"],
                                    "name": wr_row["name"],
                                    "origin": wr_row.get("origin") or "faction_officer",
                                    "basic_info": cur_bi,
                                },
                                turn_number=turn_i,
                            )
                            summary["synced"] += 1
                    elif evt == "leave" and not _is_closed_special_cast_faction(fac, scen_key=eff_scen):
                        new_nid = e_nid or slugify_npc_id(e_name)
                        new_name = e_name or new_nid
                        if new_nid and new_name:
                            new_bi: Dict[str, Any] = {
                                "faction_id": fid,
                                "faction_name": fname,
                                "faction_rank": target_rank,
                                "faction_title": target_title,
                                "role_key": _derive_role_key(target_title),
                            }
                            if hq_node_id:
                                new_bi["hq_node_id"] = hq_node_id
                            upserted_rep = db.upsert_world_roster_npc(
                                sid,
                                {
                                    "npc_id": new_nid,
                                    "name": new_name,
                                    "gender": str(entry.get("gender") or ""),
                                    "race": str(entry.get("race") or "human") or "human",
                                    "role": target_title or "Faction Officer",
                                    "origin": "faction_officer",
                                    "shift_profile": "student" if is_school_club_faction(fac) else "day",
                                    "workplace_node_id": hq_node_id,
                                    "basic_info": new_bi,
                                },
                                turn_number=turn_i,
                            )
                            if upserted_rep:
                                wr_by_id[new_nid.lower()] = upserted_rep
                                wr_by_name[new_name.lower()] = upserted_rep
                                summary["synced"] += 1

            if changed:
                db.update_faction_leadership_roster(sid, fid, roster)
                summary["updated_factions"] += 1

    return summary


def _find_club_replacement_student(
    school_roster: List[Dict[str, Any]],
    faction_name: str,
    used_ids_low: set[str],
    used_names_low: set[str],
    dead_ids_low: set[str],
) -> Optional[Dict[str, Any]]:
    fac_low = str(faction_name or "").strip().lower()
    if not fac_low or not school_roster:
        return None
    grade_weight = {"Senior": 4, "Junior": 3, "Sophomore": 2, "Freshman": 1}
    candidates: List[Dict[str, Any]] = []
    for stu in school_roster:
        if not isinstance(stu, dict):
            continue
        grade = str(stu.get("grade") or "").strip().lower()
        if grade in ("faculty", "staff", "citizen", "youth peer"):
            continue
        nm = str(stu.get("name") or "").strip()
        nid = str(stu.get("npc_id") or slugify_npc_id(nm)).strip()
        if not nm or not nid:
            continue
        if nid.lower() in used_ids_low or nm.lower() in used_names_low or nid.lower() in dead_ids_low:
            continue
        club_low = str(stu.get("club") or "").strip().lower()
        if not club_low:
            continue
        if club_low == fac_low or fac_low in club_low or club_low in fac_low:
            candidates.append(stu)
    if not candidates:
        return None
    candidates.sort(key=lambda s: grade_weight.get(str(s.get("grade") or ""), 0), reverse=True)
    return candidates[0]


def process_faction_succession_on_day_rollover(
    session_id: int,
    *,
    new_day: int,
    turn_number: int = 1,
    scen_key: str = "",
) -> List[Dict[str, Any]]:
    """Cascade vacant faction leadership ranks atomically on day rollover.

    - Skips any rank targeted by an active `pending_promotion` trial.
    - Cascades Rank `N-1 -> N`, updating promoted officer's `workplace_node_id`/`hq_node_id`.
    - Excludes `is_student_agent` entries from Adult Agency executive cascading succession.
    - Generic factions mint a fresh Rank-1 `origin="faction_officer"` in `world_roster`.
    - Closed Special Cast factions (Anomalous agencies / Spirit Courts) leave bottom rank vacant.
    - High School Clubs pull an unranked matching-club student from `school_directory`.
    """
    import db

    sid = int(session_id or 0)
    day_now = int(new_day or 1)
    turn_now = max(1, int(turn_number or 1))
    events: List[Dict[str, Any]] = []
    if sid <= 0 or db.is_in_readonly_uow():
        return events

    with _uow_ctx():
        sess = db.get_session(sid) or {}
        eff_scen = str(scen_key or sess.get("scenario") or "fantasy")
        sess_pending = sess.get("pending_promotion") if isinstance(sess.get("pending_promotion"), dict) else {}
        factions = db.get_factions(sid) or []
        if not factions:
            return events

        wr_rows = db.get_world_roster(sid, include_legacy_rosters=False) or []
        wr_by_id: Dict[str, Dict[str, Any]] = {
            str(wr.get("npc_id") or "").strip().lower(): wr for wr in wr_rows if wr.get("npc_id")
        }
        dead_ids_low: set[str] = {
            nid for nid, wr in wr_by_id.items()
            if str(wr.get("staff_status") or "active").strip().lower() in ("dead", "arrested")
        }
        taken_ids_low: set[str] = set(wr_by_id.keys())
        taken_names_low: set[str] = {
            str(wr.get("name") or "").strip().lower() for wr in wr_rows if wr.get("name")
        }
        school_roster_cache: Optional[List[Dict[str, Any]]] = None

        for fac in factions:
            fid = str(fac.get("faction_id") or "")
            fname = str(fac.get("name") or "")
            roster = [dict(e) for e in (fac.get("leadership_roster") or [])]
            if not roster or not any(bool(e.get("is_vacant")) for e in roster):
                continue

            skip_ranks: set[int] = set()
            if sess_pending and str(sess_pending.get("faction_id") or "").strip().lower() == fid.lower():
                if sess_pending.get("target_rank"):
                    skip_ranks.add(int(sess_pending["target_rank"]))
            fac_pending = fac.get("pending_promotion")
            if isinstance(fac_pending, dict) and fac_pending.get("target_rank"):
                skip_ranks.add(int(fac_pending["target_rank"]))

            is_anom_adult = _is_anomalous_adult_faction(fac, scen_key=eff_scen)
            is_closed = _is_closed_special_cast_faction(fac, scen_key=eff_scen)
            is_club = (not is_closed) and is_school_club_faction(fac)
            hq_node_id = _resolve_faction_hq_node_id(sid, fac)

            roster.sort(key=lambda e: int(e.get("rank") or 0), reverse=True)
            eligible_vacant_ranks: set[int] = set()
            for entry in roster:
                r_num = int(entry.get("rank") or 0)
                if entry.get("is_vacant") and not entry.get("is_player") and r_num not in skip_ranks:
                    vac_day = int(entry.get("vacant_since_day") or 0)
                    if vac_day < day_now:
                        eligible_vacant_ranks.add(r_num)

            if not eligible_vacant_ranks:
                continue

            changed = False
            # Capture vacated officers' former IDs/names BEFORE cascading overwrites those slots
            former_fac_ids: set[str] = {
                str(e.get("former_npc_id") or "").strip().lower() for e in roster if e.get("former_npc_id")
            }
            former_fac_names: set[str] = {
                str(e.get("former_name") or "").strip().lower() for e in roster if e.get("former_name")
            }
            # 1. Cascade strictly from highest rank down to lowest rank
            for idx, target in enumerate(roster):
                t_rank = int(target.get("rank") or 0)
                if not target.get("is_vacant") or target.get("is_player") or t_rank not in eligible_vacant_ranks:
                    continue

                cand_idx: Optional[int] = None
                for j in range(idx + 1, len(roster)):
                    cand = roster[j]
                    c_rank = int(cand.get("rank") or 0)
                    if c_rank in skip_ranks:
                        continue
                    if c_rank >= t_rank or cand.get("is_vacant") or cand.get("is_player"):
                        continue
                    c_nid = str(cand.get("npc_id") or "").strip()
                    c_name = str(cand.get("name") or "").strip()
                    if not c_nid and not c_name:
                        continue
                    eff_c_nid = c_nid or slugify_npc_id(c_name)
                    if eff_c_nid.lower() in dead_ids_low:
                        continue
                    wr_cand = wr_by_id.get(eff_c_nid.lower())
                    wr_bi = wr_cand.get("basic_info") if (wr_cand and isinstance(wr_cand.get("basic_info"), dict)) else {}
                    if is_anom_adult and (bool(cand.get("is_student_agent")) or bool(wr_bi.get("is_student_agent"))):
                        continue
                    cand_idx = j
                    break

                if cand_idx is None:
                    continue

                cand = roster[cand_idx]
                c_rank = int(cand.get("rank") or 0)
                keep_title = str(target.get("title") or "")
                promoted_payload = dict(cand)
                promoted_nid = str(promoted_payload.get("npc_id") or slugify_npc_id(promoted_payload.get("name") or "")).strip()
                promoted_payload["rank"] = t_rank
                promoted_payload["title"] = keep_title
                promoted_payload["npc_id"] = promoted_nid
                promoted_payload["is_player"] = False
                promoted_payload["is_vacant"] = False
                promoted_payload.pop("vacant_since_day", None)
                promoted_payload.pop("former_npc_id", None)
                promoted_payload.pop("former_name", None)
                roster[idx] = promoted_payload

                # Leave candidate's old slot vacant for further cascading / bottom refill
                roster[cand_idx] = {
                    "rank": c_rank,
                    "title": str(cand.get("title") or ""),
                    "name": "",
                    "npc_id": "",
                    "is_player": False,
                    "is_vacant": True,
                    "vacant_since_day": day_now,
                }
                eligible_vacant_ranks.discard(t_rank)
                if c_rank not in skip_ranks:
                    eligible_vacant_ranks.add(c_rank)

                wr_cand = wr_by_id.get(promoted_nid.lower())
                if wr_cand or hq_node_id:
                    merged_bi = dict((wr_cand or {}).get("basic_info") or {})
                    merged_bi["faction_id"] = fid
                    merged_bi["faction_name"] = fname
                    merged_bi["faction_rank"] = t_rank
                    merged_bi["faction_title"] = keep_title
                    if hq_node_id:
                        merged_bi["hq_node_id"] = hq_node_id
                    upserted = db.upsert_world_roster_npc(
                        sid,
                        {
                            "npc_id": promoted_nid,
                            "name": str(promoted_payload.get("name") or (wr_cand or {}).get("name") or promoted_nid),
                            "origin": (wr_cand or {}).get("origin") or "faction_officer",
                            "role": keep_title or (wr_cand or {}).get("role") or "Faction Officer",
                            "workplace_node_id": hq_node_id or str((wr_cand or {}).get("workplace_node_id") or ""),
                            "basic_info": merged_bi,
                        },
                        turn_number=turn_now,
                    )
                    if upserted:
                        wr_by_id[promoted_nid.lower()] = upserted

                changed = True
                events.append({
                    "faction_id": fid,
                    "action": "promoted",
                    "npc_id": promoted_nid,
                    "from_rank": c_rank,
                    "to_rank": t_rank,
                })

            # 2. Refill remaining eligible vacant slots (bottom-rank policy)
            used_fac_ids = {str(e.get("npc_id") or "").strip().lower() for e in roster if e.get("npc_id")} | former_fac_ids
            used_fac_names = {str(e.get("name") or "").strip().lower() for e in roster if e.get("name")} | former_fac_names

            for idx, slot in enumerate(roster):
                s_rank = int(slot.get("rank") or 0)
                if not slot.get("is_vacant") or slot.get("is_player") or s_rank not in eligible_vacant_ranks:
                    continue

                if is_closed:
                    # Closed Special Cast (Anomalous agencies & Spirit Courts) NEVER mint procedural officers
                    continue

                if is_club:
                    if school_roster_cache is None:
                        school_roster_cache = list(db.get_school_roster(sid) or [])
                    stu = _find_club_replacement_student(
                        school_roster_cache,
                        fname,
                        used_fac_ids,
                        used_fac_names,
                        dead_ids_low,
                    )
                    if not stu:
                        continue
                    s_name = str(stu["name"]).strip()
                    s_nid = str(stu.get("npc_id") or slugify_npc_id(s_name)).strip()
                    s_title = str(slot.get("title") or "")
                    roster[idx] = {
                        "rank": s_rank,
                        "title": s_title,
                        "name": s_name,
                        "npc_id": s_nid,
                        "race": stu.get("race", ""),
                        "gender": stu.get("gender", ""),
                        "is_player": False,
                        "is_vacant": False,
                    }
                    used_fac_ids.add(s_nid.lower())
                    used_fac_names.add(s_name.lower())
                    up_stu = db.upsert_world_roster_npc(
                        sid,
                        {
                            "npc_id": s_nid,
                            "name": s_name,
                            "gender": stu.get("gender", ""),
                            "race": stu.get("race", "human") or "human",
                            "role": s_title or str(stu.get("role") or "Club Member"),
                            "origin": "faction_officer",
                            "shift_profile": "student",
                            "workplace_node_id": hq_node_id or str(stu.get("primary_facility") or ""),
                            "basic_info": {
                                "faction_id": fid,
                                "faction_name": fname,
                                "faction_rank": s_rank,
                                "faction_title": s_title,
                                "hq_node_id": hq_node_id,
                                "grade": stu.get("grade", ""),
                                "club": stu.get("club", fname),
                            },
                        },
                        turn_number=turn_now,
                    )
                    if up_stu:
                        wr_by_id[s_nid.lower()] = up_stu
                    changed = True
                    events.append({
                        "faction_id": fid,
                        "action": "club_filled",
                        "npc_id": s_nid,
                        "rank": s_rank,
                    })
                    continue

                # Generic procedural faction: mint fresh Rank-1 `origin="faction_officer"`
                all_used_names = taken_names_low | used_fac_names
                all_used_ids = taken_ids_low | used_fac_ids
                new_name = _random_npc_name({n.title() for n in all_used_names}, eff_scen)
                if new_name.lower() in all_used_names:
                    new_name = f"{new_name} II"
                new_nid = _unique_slug_id(new_name, all_used_ids)
                s_title = str(slot.get("title") or "Field Officer")
                roster[idx] = {
                    "rank": s_rank,
                    "title": s_title,
                    "name": new_name,
                    "npc_id": new_nid,
                    "is_player": False,
                    "is_vacant": False,
                }
                taken_names_low.add(new_name.lower())
                taken_ids_low.add(new_nid.lower())
                used_fac_names.add(new_name.lower())
                used_fac_ids.add(new_nid.lower())
                up_new = db.upsert_world_roster_npc(
                    sid,
                    {
                        "npc_id": new_nid,
                        "name": new_name,
                        "role": s_title,
                        "origin": "faction_officer",
                        "shift_profile": "day",
                        "workplace_node_id": hq_node_id,
                        "basic_info": {
                            "faction_id": fid,
                            "faction_name": fname,
                            "faction_rank": s_rank,
                            "faction_title": s_title,
                            "hq_node_id": hq_node_id,
                            "role_key": _derive_role_key(s_title),
                        },
                    },
                    turn_number=turn_now,
                )
                if up_new:
                    wr_by_id[new_nid.lower()] = up_new
                changed = True
                events.append({
                    "faction_id": fid,
                    "action": "minted",
                    "npc_id": new_nid,
                    "rank": s_rank,
                })

            if changed:
                db.update_faction_leadership_roster(sid, fid, roster)

    return events


def get_incumbent_at_rank(roster: List[Dict[str, Any]], target_rank: int) -> Optional[str]:
    """Return the name of whoever currently holds target_rank, or None if vacant/player."""
    for entry in roster:
        if entry["rank"] == target_rank:
            return entry.get("name") if not entry.get("is_player") else None
    return None


# ---------------------------------------------------------------- Promotion Trial Directives
def get_promotion_trial_directive(current_rank: int, target_rank: int,
                                  incumbent_name: str, faction_name: str,
                                  template: str, scen_key: str) -> str:
    """Build the LLM system directive string for a promotion trial scene."""
    from content.scenario_data import has_tag
    from mechanics.world.locations.seeds import is_school_scenario
    target_title = get_rank_title(template, target_rank)
    is_top = any(t.get("is_leader") and t["rank"] == target_rank for t in get_hierarchy(template))
    inc = incumbent_name or "the current holder"

    if template in ("alchemy", "academy"):
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Masterwork Symposium Defense. The player must synthesize "
                f"or defend an unprecedented alchemical formula or academic magnum opus before the senior council."
            )
            choices_note = (
                "Generate 3 choices: (1) precision distillation or formula proof [INT 9], "
                "(2) experimental catalyst discovery [PER 8], (3) symposium defense rhetoric [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to formulate a complex experimental elixir or solve an advanced scholarly treatise."
            )
            choices_note = (
                "Generate 3 choices: (1) rigorous analytical synthesis [INT 7], "
                "(2) rare reagent extraction [PER 7], (3) hazardous distillation endurance [END 6]."
            )
    elif template == "union":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Master Machining & Pressure Overhaul before the union delegates. "
                f"The player must repair a catastrophic steam boiler failure and win the assembly vote."
            )
            choices_note = (
                "Generate 3 choices: (1) thermodynamic schematic redesign [INT 9], "
                "(2) high-pressure manual valve overhaul [STR 8], (3) union floor rally speech [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"forge an intricate precision mechanism or resolve an industrial plant bottleneck."
            )
            choices_note = (
                "Generate 3 choices: (1) precision lathe machining [INT 7], "
                "(2) furnace heat endurance [END 7], (3) mechanical repair [STR 6]."
            )
    elif template == "fleet":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Flagship Tactical Simulation Drill. The player must navigate "
                f"a catastrophic fleet ambush and out-maneuver the incumbent's battle formation."
            )
            choices_note = (
                "Generate 3 choices: (1) tactical spatial navigation [INT 9], "
                "(2) precision evasive helm maneuvers [PER 8], (3) fleet-wide command presence [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to pilot a high-risk reconnaissance run through dangerous turbulence or hostile patrol grids."
            )
            choices_note = (
                "Generate 3 choices: (1) high-speed evasive piloting [AGI 7], "
                "(2) long-range sensor analysis [PER 7], (3) engine power rerouting [INT 6]."
            )
    elif template == "merchant":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a High-Stakes Bourse Auction & Trade Monopoly Play. "
                f"The player must corner the market and negotiate dominant commercial terms before the merchant council."
            )
            choices_note = (
                "Generate 3 choices: (1) ruthless market rhetoric & bluff [CHA 9], "
                "(2) speculative arbitrage calculations [INT 8], (3) appraisal of hidden counterfeit assets [PER 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"secure a lucrative new trade contract or resolve an escalating tariff dispute."
            )
            choices_note = (
                "Generate 3 choices: (1) commercial persuasion [CHA 7], "
                "(2) ledger audit & fiscal analysis [INT 7], (3) cargo inspection [PER 6]."
            )
    elif template == "inquisition":
        if is_top:
            trial_desc = (
                f"{inc} convenes a High Inquisitorial Tribunal & Trial of Purity. The player must root out "
                f"a hidden heresy within the chapterhouse and withstand the sacred rite of unyielding conviction."
            )
            choices_note = (
                "Generate 3 choices: (1) canonical theological interrogation [INT 9], "
                "(2) uncovering hidden unholy marks [PER 8], (3) endurance against demonic psychic taint [END 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to track down a fugitive rogue occultist or cleanse an active defiled site."
            )
            choices_note = (
                "Generate 3 choices: (1) tracking occult residue [PER 7], "
                "(2) rite of banishment [INT 7], (3) combat purge of monstrosities [STR 7]."
            )
    elif template == "cult":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a Forbidden Rite of Ascension before the dark entity. "
                f"The player must commune directly with the abyss and assert psychic dominance over the covenant."
            )
            choices_note = (
                "Generate 3 choices: (1) forbidden eldritch incantations [INT 9], "
                "(2) psychic will against eldritch madness [END 8], (3) commanding the lesser acolytes [CHA 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) demands the player "
                f"harvest a sacred blood essence or decipher an ancient cursed tablet."
            )
            choices_note = (
                "Generate 3 choices: (1) occult cipher translation [INT 7], "
                "(2) shadow stealth infiltration [AGI 7], (3) relic attunement [PER 6]."
            )
    elif template == "scavenger":
        if is_top:
            trial_desc = (
                f"{inc} challenges the player to a High-Danger Salvage Run in a collapsing pre-war ruin or derelict core. "
                f"The player must extract a legendary intact power reactor before rival scavengers or lethal hazards."
            )
            choices_note = (
                "Generate 3 choices: (1) structural hazard appraisal [PER 9], "
                "(2) navigating lethal radiation debris [AGI 8], (3) prying loose heavy bulkhead salvage [STR 8]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to recover, diagnose, and field-repair a severely damaged piece of advanced machinery."
            )
            choices_note = (
                "Generate 3 choices: (1) scrap jury-rigging [INT 7], "
                "(2) component scavenging [PER 7], (3) heavy scrap hauling [STR 6]."
            )
    elif is_school_scenario(scen_key):
        if is_top:
            trial_desc = (
                f"{inc} refuses to step down without a fight. They challenge the player to a full "
                f"student-body election or public showcase debate in front of the entire school."
            )
            choices_note = (
                "Generate 3 choices: (1) rhetoric speech [CHA 9], "
                "(2) logic argument [INT 8], (3) improvised performance [PER 7]."
            )
        else:
            trial_desc = (
                f"{inc} (current {get_rank_title(template, current_rank + 1)}) challenges the player "
                f"to prove their competence by managing a campus emergency or event crisis."
            )
            choices_note = (
                "Generate 3 choices: (1) organizational task [INT 7], "
                "(2) social diplomacy [CHA 8], (3) creative solution [PER 6]."
            )
    elif has_tag(scen_key, "fantasy") or has_tag(scen_key, "grimdark") or has_tag(scen_key, "dark_fantasy") or has_tag(scen_key, "steampunk"):
        if is_top:
            trial_desc = (
                f"{inc} steps into the sacred arena for a formal honor sparring duel — non-lethal, "
                f"the loser yields at 0 HP. Set `sparring: true` in the combat entity."
            )
            choices_note = (
                "Generate 3 combat choices: (1) strength assault [STR 9], "
                "(2) agility counter [AGI 8], (3) tactical feint [INT 7]."
            )
        else:
            trial_desc = (
                f"{inc} demands the player complete a dangerous field test that previously stumped them."
            )
            choices_note = (
                "Generate 3 choices: (1) endurance [END 7], (2) perception [PER 7], (3) strength [STR 8]."
            )
    elif has_tag(scen_key, "cyberpunk") or has_tag(scen_key, "space") or has_tag(scen_key, "sci_fi"):
        if is_top:
            trial_desc = (
                f"{inc} refuses to relinquish authority. The player must outmaneuver them in a boardroom "
                f"power play using leverage, data, or allies to force a resignation."
            )
            choices_note = (
                "Generate 3 choices: (1) present data leverage [INT 9], "
                "(2) persuade stakeholders [CHA 8], (3) hack private files [AGI 8]."
            )
        else:
            trial_desc = (
                f"{inc} sets up a live field contract — the player must complete it faster and cleaner."
            )
            choices_note = (
                "Generate 3 choices: (1) netrunning [INT 7], (2) stealth [AGI 7], (3) social engineering [CHA 7]."
            )
    else:
        trial_desc = (
            f"{inc} issues a formal challenge to prove the player's merit for "
            f"the position of {target_title} in {faction_name}."
        )
        choices_note = (
            "Generate 3 distinct skill check choices across STR, CHA, and INT. "
            "All represent different approaches to prove worthiness for this promotion."
        )

    return (
        f"FACTION PROMOTION TRIAL DIRECTIVE:\n"
        f"- Player challenges for rank [{target_title}] in [{faction_name}].\n"
        f"- Incumbent: {inc} (current holder of rank {target_rank}).\n"
        f"- Trial: {trial_desc}\n"
        f"- {choices_note}\n"
        f"- On success: narrate {inc} conceding defeat and the promotion being formally granted. "
        f"Set `faction_promotion_result` to 'success' in JSON outcome.\n"
        f"- On failure: {inc} retains rank. Tell the player to train harder and return. "
        f"Set `faction_promotion_result` to 'failure'. No permanent rep penalty on failure."
    )


# ---------------------------------------------------------------- NPC Affiliation
def get_npc_affiliation_chance(scen_key: str) -> float:
    """Return probability (0.0-1.0) that a newly generated NPC belongs to a faction."""
    from mechanics.world.locations.seeds import is_school_scenario
    if is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
        return 0.75
    return 0.40


def should_npc_have_faction(scen_key: str) -> bool:
    """Roll against faction affiliation probability for a newly generated NPC."""
    return random.random() < get_npc_affiliation_chance(scen_key)


# ---------------------------------------------------------------- Social Modifiers
def get_player_faction_social_modifier(player_faction_id: str, npc_faction_id: str,
                                       player_rep_score: int, is_rival: bool = False) -> int:
    """
    Return the social check modifier when interacting with an NPC based on faction alignment.
    Same faction: +2 | Rival faction: -2 to -3 | Unrelated: 0
    """
    if not player_faction_id or not npc_faction_id:
        return 0
    pid = (player_faction_id or "").strip().lower()
    nid = (npc_faction_id or "").strip().lower()
    if pid == nid:
        return 2
    if is_rival:
        tier_level = get_faction_tier(player_rep_score)["tier_level"]
        return -3 if tier_level <= -3 else -2
    return 0


# ---------------------------------------------------------------- LLM Context Formatting
def format_llm_faction_context(factions: List[Dict[str, Any]], max_items: int = 6,
                                player_faction_id: str = "", player_rank: int = 0,
                                player_title: str = "", include_standing: bool = True) -> str:
    """Compact FACTIONS block.

    include_standing=False drops the reputation tier/score and membership tag so the
    result is a stable roster (leaders / officers / rivals) suitable for the cached
    WORLD CANON prompt zone; pair it with `format_llm_faction_standings` in the
    volatile scene zone.
    """
    if not factions:
        return ""

    # Build a name lookup for compact rival display
    fac_name_map = {f.get("faction_id", ""): f.get("name", "") for f in factions}

    entries = []
    for f in factions[:max_items]:
        score = f.get("reputation_score", 0)
        tier = get_faction_tier(score)
        fname = f.get("name", "Unknown Faction")
        fid = f.get("faction_id", "")

        membership_str = ""
        if include_standing and player_faction_id and fid == player_faction_id and player_rank > 0:
            title = player_title or get_rank_title(f.get("hierarchy_template", "default"), player_rank)
            membership_str = f"|MEMBER:{title}"

        # Embed Rank-4 (top leader) and key officers globally — prevents LLM hallucination of leaders
        leader_str = ""
        officers_str = ""
        from mechanics.characters.races import format_race_display
        roster = f.get("leadership_roster") or []
        rank4_members = [
            r for r in roster
            if r.get("rank") == 4 and r.get("name") and not r.get("is_player") and not r.get("is_vacant")
        ]
        if rank4_members:
            l_mem = rank4_members[0]
            l_race = f" ({format_race_display(l_mem['race'])})" if l_mem.get("race") else ""
            leader_str = f"|Leader:{l_mem['name']}{l_race}"
        sub_officers = []
        # Sort roster entries deterministically by rank desc, then name asc
        sorted_roster = sorted(
            [r for r in roster if r.get("rank") in (3, 2) and r.get("name") and not r.get("is_player") and not r.get("is_vacant")],
            key=lambda x: (-int(x.get("rank", 0)), str(x.get("name", "")).lower())
        )
        for r in sorted_roster:
            r_race = f", {format_race_display(r['race'])}" if r.get("race") else ""
            sub_officers.append(f"{r['name']} ({r.get('title', 'Officer')}{r_race})")
        if sub_officers:
            officers_str = "|Officers:" + ", ".join(sub_officers[:2])

        # Embed rival faction names compactly (up to 2) for diplomatic grounding
        rival_ids = f.get("rival_faction_ids") or []
        rival_names = [fac_name_map[r] for r in rival_ids[:2] if r in fac_name_map and fac_name_map[r]]
        rival_str = ("|Rivals:" + ",".join(rival_names)) if rival_names else ""

        if include_standing:
            entries.append(f"{fname} [{tier['name']}|{score:+d}{membership_str}{leader_str}{officers_str}{rival_str}]")
        else:
            details = f"{leader_str}{officers_str}{rival_str}".lstrip("|")
            entries.append(f"{fname} [{details}]" if details else fname)

    return "FACTIONS: " + "; ".join(entries)


def format_llm_faction_standings(factions: List[Dict[str, Any]], max_items: int = 10,
                                 player_faction_id: str = "", player_rank: int = 0,
                                 player_title: str = "") -> str:
    """Live reputation standings only (tier|score|membership) for the volatile scene zone."""
    if not factions:
        return ""
    entries = []
    for f in factions[:max_items]:
        score = f.get("reputation_score", 0)
        tier = get_faction_tier(score)
        membership_str = ""
        if player_faction_id and f.get("faction_id", "") == player_faction_id and player_rank > 0:
            title = player_title or get_rank_title(f.get("hierarchy_template", "default"), player_rank)
            membership_str = f"|MEMBER:{title}"
        entries.append(f"{f.get('name', 'Unknown Faction')} [{tier['name']}|{score:+d}{membership_str}]")
    return "FACTION STANDINGS: " + "; ".join(entries)


def format_llm_player_faction_block(faction: Dict[str, Any], player_rank: int,
                                    player_title: str) -> str:
    """Format a compact block about the player's pledged faction for injection into GM prompt."""
    if not faction or player_rank == 0:
        return ""
    fname = faction.get("name", "Unknown")
    score = faction.get("reputation_score", 0)
    tier = get_faction_tier(score)
    hq = faction.get("hq_location_id", "")
    hq_str = f" | HQ: {hq}" if hq else ""
    arch = infer_anomalous_faction_archetype(faction)
    tone_line = ""
    if arch == "cult_faction":
        tone_line = (
            "\nOUTLAW FACTION TONE DIRECTIVE (OCCULT CULT): Municipal officials, police, and licensed containment agents "
            "treat the player with guarded suspicion or outright hostility; keep Bureau doors shut unless masked by pretext. "
            "Among Cult initiates, adopt an esoteric liturgical and vessel-communion register, and treat Syndicate relic traffickers as profane rivals."
        )
    elif arch == "clandestine_faction":
        tone_line = (
            "\nOUTLAW FACTION TONE DIRECTIVE (CLANDESTINE SYNDICATE): Municipal officials, police, and licensed containment agents "
            "treat the player as an unlicensed black-market operator; keep Bureau channels hostile unless handled off-the-books. "
            "Among Syndicate personnel, use a clipped, transactional noir register focused on leverage, cutouts, and custody, treating Cult zealots as dangerous liabilities."
        )
    return (
        f"PLAYER FACTION MEMBERSHIP: {fname} [{tier['name']}|{score:+d}] "
        f"Rank {player_rank}: {player_title}{hq_str}{tone_line}"
    )
