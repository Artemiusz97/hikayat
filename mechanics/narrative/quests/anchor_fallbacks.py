"""Pure-first Layer-2 anchor availability and non-softlocking fallback resolver.

Evaluates whether a Truth Graph v2 Venue-Slot / NPC anchor is currently on-shift
at its anchored venue, off-shift (exposing stealth, hangout, pair-tie, Phone DM,
and active shift-partner leads), seamlessly rebound to a `turnover_policy`
replacement hire after death/arrest/recruitment, or degraded to a physical
`workstation_trace` fallback during vacancy.

Zero `fastapi`/`api` imports and zero DB writes.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE
from mechanics.world.presence.anchor_schedule import resolve_anchor_effective_node
from mechanics.world.presence.presence_graph import (
    format_node_display_label,
    is_deceased_or_arrested,
    merge_npc_records,
    npc_aliases,
    parse_dict,
    slugify_key,
)
from mechanics.world.presence.schedule_blocks import get_time_block_key

_TURNOVER_UNAVAILABLE_STATUSES: frozenset[str] = frozenset({
    "dead",
    "arrested",
    "deceased",
    "removed",
    "missing",
    "departed",
    "in_party",
    "recruited",
    "retired",
})

_INACTIVE_TIE_STATUSES: frozenset[str] = frozenset({
    "ended",
    "archived",
    "inactive",
    "broken",
    "dissolved",
})


def _resolve_session_scenario(session_id: int, anchor: Mapping[str, Any]) -> str:
    explicit = str(anchor.get("scenario") or "").strip()
    if explicit:
        return explicit
    sid = int(session_id or 0)
    if sid <= 0:
        return "fantasy"
    import db

    try:
        meta = db.get_session_meta(sid) or {}
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return "fantasy"
    return str(meta.get("scenario") or "fantasy").strip() or "fantasy"


def _lookup_npc_row(
    mapping: Mapping[str, Any],
    *raw_keys: Any,
) -> dict[str, Any] | None:
    if not isinstance(mapping, Mapping):
        return None
    targets: set[str] = set()
    for rk in raw_keys:
        s = str(rk or "").strip()
        if not s:
            continue
        low = s.lower()
        targets.add(low)
        slug = slugify_key(s)
        if slug:
            targets.add(slug)
        hit = mapping.get(s) or mapping.get(low) or (mapping.get(slug) if slug else None)
        if isinstance(hit, Mapping):
            return dict(hit)
    if not targets:
        return None
    for val in mapping.values():
        if not isinstance(val, Mapping):
            continue
        if npc_aliases(val) & targets:
            return dict(val)
    return None


def _dedupe_rows(mapping: Mapping[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(mapping, Mapping):
        return []
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for val in mapping.values():
        if not isinstance(val, Mapping):
            continue
        nid = str(val.get("npc_id") or val.get("npc_key") or "").strip().lower()
        nm = slugify_key(val.get("name") or "")
        dedupe_key = nid or nm or str(id(val))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        out.append(dict(val))
    return out


def _is_unavailable_for_turnover(rec: Mapping[str, Any] | None) -> bool:
    if not isinstance(rec, Mapping):
        return True
    if is_deceased_or_arrested(rec) or rec.get("in_party") is True:
        return True
    bi = parse_dict(rec.get("basic_info"))
    status_val = str(rec.get("staff_status") or bi.get("staff_status") or "active").strip().lower()
    return status_val in _TURNOVER_UNAVAILABLE_STATUSES


def _is_active_roster_row(rec: Mapping[str, Any]) -> bool:
    if _is_unavailable_for_turnover(rec):
        return False
    bi = parse_dict(rec.get("basic_info"))
    status_val = str(rec.get("staff_status") or bi.get("staff_status") or "active").strip().lower()
    return status_val == "active"


def _clean_public_node_id(raw_nid: Any) -> str:
    nid = str(raw_nid or "").strip()
    if not nid or nid == SHARED_ABSTRACT_RESIDENCE_NODE:
        return ""
    return nid


def _node_label(node_id: str, nodes_by_id: Mapping[str, Any]) -> str:
    clean = _clean_public_node_id(node_id)
    if not clean:
        return "the venue"
    node_obj = nodes_by_id.get(clean)
    if isinstance(node_obj, Mapping) and str(node_obj.get("name") or "").strip():
        return str(node_obj["name"]).strip()
    formatted = format_node_display_label(clean, "", dict(nodes_by_id))
    return formatted or clean


def _eval_npc_shift_and_node(
    rec: Mapping[str, Any],
    *,
    current_day: int,
    current_minute: int,
    scen_key: str,
) -> tuple[bool, str, str]:
    probe = dict(rec)
    probe["_roster_premerged"] = True
    probe["_db_hydrated"] = True
    bi = parse_dict(probe.get("basic_info"))
    if str(probe.get("origin") or "").strip().lower() != "legacy_adapter":
        if probe.get("workplace_node_id") or bi.get("venue_slot_key") or probe.get("shift_profile"):
            probe["use_anchor_schedule"] = True
    a_map, (on_shift, shift_nid), _ov_reason, _ov_meta = resolve_anchor_effective_node(
        probe,
        current_day=max(1, int(current_day or 1)),
        current_minute=int(current_minute or 0) % 1440,
        scen_key=scen_key,
        session_id=None,
    )
    block_key = get_time_block_key(int(current_minute or 0) % 1440)
    sched_nid = str((a_map or {}).get(block_key) or "").strip() if isinstance(a_map, Mapping) else ""
    return bool(on_shift), str(shift_nid or "").strip(), sched_nid


def _find_replacement_hire(
    *,
    orig_aliases: set[str],
    orig_shift_profile: str,
    anchor_node_id: str,
    anchor_slot_key: str,
    roster_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    best_score: tuple[int, int] | None = None
    best_row: dict[str, Any] | None = None

    for cand in roster_rows:
        if not _is_active_roster_row(cand):
            continue
        cand_aliases = npc_aliases(cand)
        if cand_aliases & orig_aliases:
            continue
        cand_origin = str(cand.get("origin") or "").strip().lower()
        cand_bi = parse_dict(cand.get("basic_info"))
        cand_replaces = str(cand_bi.get("replaces_npc_id") or cand.get("replaces_npc_id") or "").strip().lower()
        cand_replaces_slug = slugify_key(cand_replaces)
        cand_slot = str(cand_bi.get("venue_slot_key") or cand.get("venue_slot_key") or "").strip()
        cand_work = str(cand.get("workplace_node_id") or cand_bi.get("workplace_node_id") or "").strip()
        cand_shift = str(cand.get("shift_profile") or cand_bi.get("shift_profile") or "").strip().lower()
        shift_penalty = 0 if (orig_shift_profile and cand_shift == orig_shift_profile) else 1

        has_conflicting_replaces = bool(
            ({cand_replaces, cand_replaces_slug} - {""})
            and not (({cand_replaces, cand_replaces_slug} - {""}) & orig_aliases)
        )
        has_conflicting_slot = bool(
            anchor_slot_key and cand_slot and cand_slot != anchor_slot_key
        )

        score: tuple[int, int] | None = None
        if cand_origin == "replacement_hire" and ({cand_replaces, cand_replaces_slug} - {""}) & orig_aliases:
            score = (0, shift_penalty)
        elif cand_origin == "replacement_hire" and anchor_slot_key and cand_slot == anchor_slot_key and not has_conflicting_replaces:
            score = (1, shift_penalty)
        elif (
            cand_origin == "replacement_hire"
            and anchor_node_id
            and cand_work == anchor_node_id
            and not has_conflicting_replaces
            and not has_conflicting_slot
        ):
            score = (2, shift_penalty)
        elif anchor_slot_key and cand_slot == anchor_slot_key and not has_conflicting_replaces:
            score = (3, shift_penalty)

        if score is not None and (best_score is None or score < best_score):
            best_score = score
            best_row = dict(cand)

    return best_row


def _build_workstation_trace_option(
    anchor_node_id: str,
    nodes_by_id: Mapping[str, Any],
    orig_npc_id: str,
    orig_npc_name: str,
) -> dict[str, Any]:
    venue_label = _node_label(anchor_node_id, nodes_by_id)
    if orig_npc_name:
        label = f"Inspect {orig_npc_name}'s workstation at {venue_label} for traces"
    else:
        label = f"Inspect the workstation at {venue_label} for traces"
    return {
        "kind": "workstation_trace",
        "node_id": _clean_public_node_id(anchor_node_id),
        "venue_name": venue_label,
        "replaces_npc_id": orig_npc_id,
        "label": label,
    }


def _collect_pair_tie_leads(
    *,
    subject_rec: Mapping[str, Any],
    subject_aliases: set[str],
    subject_name: str,
    roster_rows: Sequence[Mapping[str, Any]],
    roster_by_key: Mapping[str, Any],
    contacts_by_key: Mapping[str, Any],
    person_ties: Sequence[Mapping[str, Any]],
    current_day: int,
    current_minute: int,
    scen_key: str,
    nodes_by_id: Mapping[str, Any],
) -> list[dict[str, Any]]:
    subject_bi = parse_dict(subject_rec.get("basic_info"))
    pair_key = str(subject_bi.get("zone_pool_pair_key") or subject_rec.get("zone_pool_pair_key") or "").strip()

    partner_specs: list[tuple[dict[str, Any], str]] = []
    seen_partner_keys: set[str] = set()

    def _add_partner(cand: Mapping[str, Any] | None, tie_type: str) -> None:
        if not isinstance(cand, Mapping) or is_deceased_or_arrested(cand):
            return
        c_aliases = npc_aliases(cand)
        if not c_aliases or (c_aliases & subject_aliases):
            return
        c_key = str(cand.get("npc_id") or cand.get("npc_key") or slugify_key(cand.get("name") or "")).strip().lower()
        if not c_key or c_key in seen_partner_keys:
            return
        seen_partner_keys.add(c_key)
        partner_specs.append((dict(cand), tie_type))

    for tie in person_ties or ():
        if not isinstance(tie, Mapping):
            continue
        tie_status = str(tie.get("status") or "active").strip().lower()
        if tie_status in _INACTIVE_TIE_STATUSES:
            continue
        pa = str(tie.get("person_a_key") or "").strip().lower()
        pb = str(tie.get("person_b_key") or "").strip().lower()
        pa_slug = slugify_key(pa)
        pb_slug = slugify_key(pb)
        if ({pa, pa_slug} - {""}) & subject_aliases:
            other_raw = pb
        elif ({pb, pb_slug} - {""}) & subject_aliases:
            other_raw = pa
        else:
            continue
        if not other_raw or other_raw == "player" or other_raw.startswith("player:"):
            continue
        tie_type = str(tie.get("tie_type") or "associate").strip().lower()
        partner_r = _lookup_npc_row(roster_by_key, other_raw)
        partner_c = _lookup_npc_row(contacts_by_key, other_raw)
        merged_partner = merge_npc_records(partner_r, partner_c) if (partner_r or partner_c) else None
        _add_partner(merged_partner, tie_type)

    if pair_key:
        for cand in roster_rows:
            cand_bi = parse_dict(cand.get("basic_info"))
            cand_pk = str(cand_bi.get("zone_pool_pair_key") or cand.get("zone_pool_pair_key") or "").strip()
            if cand_pk and cand_pk == pair_key:
                _add_partner(cand, "pair_tie")

    options: list[dict[str, Any]] = []
    for partner_rec, tie_type in partner_specs:
        p_id = str(partner_rec.get("npc_id") or partner_rec.get("npc_key") or slugify_key(partner_rec.get("name") or "")).strip()
        p_name = str(partner_rec.get("name") or p_id).strip()
        p_bi = parse_dict(partner_rec.get("basic_info"))
        p_hangout = _clean_public_node_id(partner_rec.get("hangout_node_id") or p_bi.get("hangout_node_id"))
        p_work = _clean_public_node_id(partner_rec.get("workplace_node_id") or p_bi.get("workplace_node_id"))
        _, _, p_sched = _eval_npc_shift_and_node(
            partner_rec,
            current_day=current_day,
            current_minute=current_minute,
            scen_key=scen_key,
        )
        p_node = _clean_public_node_id(p_sched) or p_hangout or p_work
        p_node_label = _node_label(p_node, nodes_by_id) if p_node else ""
        label = (
            f"Track {subject_name} through {p_name} at {p_node_label}"
            if p_node_label
            else f"Track {subject_name} through {p_name}"
        )
        options.append({
            "kind": "pair_tie_lead",
            "npc_id": p_id,
            "npc_name": p_name,
            "tie_type": tie_type,
            "node_id": p_node,
            "hangout_node_id": p_hangout,
            "label": label,
        })
    return options


def _collect_off_shift_fallbacks(
    *,
    subject_rec: Mapping[str, Any],
    contact_row: Mapping[str, Any] | None,
    subject_id: str,
    subject_name: str,
    subject_aliases: set[str],
    anchor_node_id: str,
    nodes_by_id: Mapping[str, Any],
    roster_rows: Sequence[Mapping[str, Any]],
    roster_by_key: Mapping[str, Any],
    contacts_by_key: Mapping[str, Any],
    person_ties: Sequence[Mapping[str, Any]],
    current_day: int,
    current_minute: int,
    scen_key: str,
) -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    clean_anchor_nid = _clean_public_node_id(anchor_node_id)
    venue_label = _node_label(clean_anchor_nid, nodes_by_id)
    subject_bi = parse_dict(subject_rec.get("basic_info"))

    if clean_anchor_nid:
        options.append({
            "kind": "stealth_after_hours",
            "node_id": clean_anchor_nid,
            "venue_name": venue_label,
            "label": f"Inspect {venue_label} after hours",
        })

    hangout_nid = _clean_public_node_id(subject_rec.get("hangout_node_id") or subject_bi.get("hangout_node_id"))
    if hangout_nid and hangout_nid != clean_anchor_nid:
        hangout_label = _node_label(hangout_nid, nodes_by_id)
        options.append({
            "kind": "hangout_node_id",
            "node_id": hangout_nid,
            "hangout_node_id": hangout_nid,
            "npc_id": subject_id,
            "npc_name": subject_name,
            "label": f"Look for {subject_name} at {hangout_label}",
        })

    options.extend(
        _collect_pair_tie_leads(
            subject_rec=subject_rec,
            subject_aliases=subject_aliases,
            subject_name=subject_name,
            roster_rows=roster_rows,
            roster_by_key=roster_by_key,
            contacts_by_key=contacts_by_key,
            person_ties=person_ties,
            current_day=current_day,
            current_minute=current_minute,
            scen_key=scen_key,
            nodes_by_id=nodes_by_id,
        )
    )

    if isinstance(contact_row, Mapping) and not is_deceased_or_arrested(contact_row):
        c_bi = parse_dict(contact_row.get("basic_info"))
        if contact_row.get("has_phone_number", True) not in (False, 0, "0") and not c_bi.get("phone_blocked"):
            options.append({
                "kind": "phone_dm",
                "npc_id": subject_id,
                "npc_name": subject_name,
                "contact_id": contact_row.get("id") or contact_row.get("contact_id"),
                "label": f"Message {subject_name} via Phone DM",
            })

    if clean_anchor_nid:
        for cand in roster_rows:
            if not _is_active_roster_row(cand):
                continue
            if npc_aliases(cand) & subject_aliases:
                continue
            cand_bi = parse_dict(cand.get("basic_info"))
            cand_work = _clean_public_node_id(cand.get("workplace_node_id") or cand_bi.get("workplace_node_id"))
            if cand_work != clean_anchor_nid:
                continue
            sp_on_shift, sp_shift_nid, _ = _eval_npc_shift_and_node(
                cand,
                current_day=current_day,
                current_minute=current_minute,
                scen_key=scen_key,
            )
            if sp_on_shift and (not sp_shift_nid or sp_shift_nid == clean_anchor_nid):
                sp_id = str(cand.get("npc_id") or cand.get("npc_key") or slugify_key(cand.get("name") or "")).strip()
                sp_name = str(cand.get("name") or sp_id).strip()
                options.append({
                    "kind": "shift_partner",
                    "npc_id": sp_id,
                    "npc_name": sp_name,
                    "node_id": clean_anchor_nid,
                    "label": f"Ask {sp_name} on shift at {venue_label}",
                })

    if not options:
        options.append(
            _build_workstation_trace_option(clean_anchor_nid, nodes_by_id, subject_id, subject_name)
        )
    return options


def resolve_anchor_availability_and_fallbacks(
    session_id: int,
    anchor: Mapping[str, Any],
    *,
    current_day: int,
    current_minute: int,
    nodes_by_id: Mapping[str, Any],
    roster_by_key: Mapping[str, Any],
    contacts_by_key: Mapping[str, Any],
    person_ties: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Evaluate living-schedule availability, turnover replacement, and fallbacks for a v2 anchor."""
    anchor_map = anchor if isinstance(anchor, Mapping) else {}
    orig_npc_id = str(anchor_map.get("npc_id") or "").strip()
    orig_npc_name = str(anchor_map.get("npc_name") or "").strip()
    anchor_node_id = str(anchor_map.get("node_id") or "").strip()
    anchor_slot_key = str(anchor_map.get("venue_slot_key") or "").strip()

    if not orig_npc_id and not orig_npc_name:
        return {
            "status": "workstation_trace",
            "effective_npc_id": "",
            "effective_npc_name": "",
            "fallback_options": [
                _build_workstation_trace_option(anchor_node_id, nodes_by_id, "", "")
            ],
        }

    scen_key = _resolve_session_scenario(session_id, anchor_map)
    r_row = _lookup_npc_row(roster_by_key, orig_npc_id, orig_npc_name)
    c_row = _lookup_npc_row(contacts_by_key, orig_npc_id, orig_npc_name)
    merged: dict[str, Any] | None = merge_npc_records(r_row, c_row) if (r_row or c_row) else None
    roster_rows = _dedupe_rows(roster_by_key)

    eff_orig_id = str((merged or {}).get("npc_id") or orig_npc_id or slugify_key(orig_npc_name)).strip()
    eff_orig_name = str((merged or {}).get("name") or orig_npc_name or eff_orig_id).strip()
    orig_aliases = (
        (npc_aliases(merged) if merged else set())
        | {x.lower() for x in (orig_npc_id, orig_npc_name, eff_orig_id, eff_orig_name) if x}
        | {slugify_key(x) for x in (orig_npc_id, orig_npc_name, eff_orig_id, eff_orig_name) if x}
    )
    orig_aliases.discard("")
    orig_bi = parse_dict((merged or {}).get("basic_info"))
    eff_slot_key = anchor_slot_key or str(orig_bi.get("venue_slot_key") or "").strip()
    eff_anchor_nid = anchor_node_id or str((merged or {}).get("workplace_node_id") or orig_bi.get("workplace_node_id") or "").strip()
    orig_shift_profile = str((merged or {}).get("shift_profile") or orig_bi.get("shift_profile") or "").strip().lower()

    if _is_unavailable_for_turnover(merged):
        replacement = _find_replacement_hire(
            orig_aliases=orig_aliases,
            orig_shift_profile=orig_shift_profile,
            anchor_node_id=eff_anchor_nid,
            anchor_slot_key=eff_slot_key,
            roster_rows=roster_rows,
        )
        if replacement is None:
            return {
                "status": "workstation_trace",
                "effective_npc_id": "",
                "effective_npc_name": "",
                "fallback_options": [
                    _build_workstation_trace_option(eff_anchor_nid, nodes_by_id, eff_orig_id, eff_orig_name)
                ],
            }
        rep_id = str(replacement.get("npc_id") or replacement.get("npc_key") or slugify_key(replacement.get("name") or "")).strip()
        rep_name = str(replacement.get("name") or rep_id).strip()
        rep_contact = _lookup_npc_row(contacts_by_key, rep_id, rep_name)
        rep_merged = merge_npc_records(replacement, rep_contact)
        rep_aliases = npc_aliases(rep_merged) | {rep_id.lower(), slugify_key(rep_id), rep_name.lower(), slugify_key(rep_name)}
        rep_aliases.discard("")
        rep_on_shift, rep_shift_nid, rep_sched_nid = _eval_npc_shift_and_node(
            rep_merged,
            current_day=current_day,
            current_minute=current_minute,
            scen_key=scen_key,
        )
        rep_present = bool(
            (rep_on_shift and (not eff_anchor_nid or not rep_shift_nid or rep_shift_nid == eff_anchor_nid))
            or (eff_anchor_nid and rep_sched_nid == eff_anchor_nid)
        )
        rep_fallbacks: list[dict[str, Any]] = []
        if not rep_present:
            rep_fallbacks.extend(
                _collect_off_shift_fallbacks(
                    subject_rec=rep_merged,
                    contact_row=rep_contact,
                    subject_id=rep_id,
                    subject_name=rep_name,
                    subject_aliases=rep_aliases,
                    anchor_node_id=eff_anchor_nid,
                    nodes_by_id=nodes_by_id,
                    roster_rows=roster_rows,
                    roster_by_key=roster_by_key,
                    contacts_by_key=contacts_by_key,
                    person_ties=person_ties,
                    current_day=current_day,
                    current_minute=current_minute,
                    scen_key=scen_key,
                )
            )
        if not any(opt.get("kind") == "workstation_trace" for opt in rep_fallbacks):
            rep_fallbacks.append(
                _build_workstation_trace_option(eff_anchor_nid, nodes_by_id, eff_orig_id, eff_orig_name)
            )
        return {
            "status": "turnover_replaced",
            "effective_npc_id": rep_id,
            "effective_npc_name": rep_name,
            "fallback_options": rep_fallbacks,
        }

    assert merged is not None
    on_shift, shift_nid, sched_nid = _eval_npc_shift_and_node(
        merged,
        current_day=current_day,
        current_minute=current_minute,
        scen_key=scen_key,
    )
    is_present = bool(
        (on_shift and (not eff_anchor_nid or not shift_nid or shift_nid == eff_anchor_nid))
        or (eff_anchor_nid and sched_nid == eff_anchor_nid)
    )
    if is_present:
        return {
            "status": "present",
            "effective_npc_id": eff_orig_id,
            "effective_npc_name": eff_orig_name,
            "fallback_options": [],
        }

    fallbacks = _collect_off_shift_fallbacks(
        subject_rec=merged,
        contact_row=c_row,
        subject_id=eff_orig_id,
        subject_name=eff_orig_name,
        subject_aliases=orig_aliases,
        anchor_node_id=eff_anchor_nid,
        nodes_by_id=nodes_by_id,
        roster_rows=roster_rows,
        roster_by_key=roster_by_key,
        contacts_by_key=contacts_by_key,
        person_ties=person_ties,
        current_day=current_day,
        current_minute=current_minute,
        scen_key=scen_key,
    )
    return {
        "status": "off_shift",
        "effective_npc_id": eff_orig_id,
        "effective_npc_name": eff_orig_name,
        "fallback_options": fallbacks,
    }


__all__ = [
    "resolve_anchor_availability_and_fallbacks",
]
