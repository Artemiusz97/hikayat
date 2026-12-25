"""Layer-2 Prologue predicates, profile resolver, graph-proximity resolver, and 3-layer compiler.

Belongs here: pure Prologue predicates, 5-locale profile resolution, BFS proximity lookup over live
`world_nodes`/`world_edges`, and deterministic compilation of `SQ-PRO-*` Prologue quests & dossiers.
Does not belong here: FastAPI routes (`api/`), services (`services/`), or LLM calls (`llm_client/`).
"""
from __future__ import annotations

import copy
import json
import uuid
from collections import deque
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from typing import Any

import db
from content import load_prologue_profiles_catalog, scenario_data
from mechanics.narrative.quests.quest_engines import (
    build_engine_lead_approaches,
    normalize_quest_locale,
)
from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
from mechanics.world.locations.hierarchy import get_clean_leaf_location

PROLOGUE_REWARD_XP: int = 100
PROLOGUE_REWARD_GOLD: int = 30
PROLOGUE_STANDING_DELTA: int = 4

_VALID_ARCHETYPES: frozenset[str] = frozenset(
    {"hub_launchpad", "in_media_res", "delve_threshold"}
)
_MODIFIER_PREFIXES: tuple[str, ...] = ("nsfw_", "gore_", "furry_")
_ANOMALOUS_FACTIONS: frozenset[str] = frozenset(
    {
        "public_agency",
        "private_agency_1",
        "private_agency_2",
        "student_freelancer",
        "freelancer",
        "monastic_order",
        "cult_faction",
        "clandestine_faction",
    }
)
_PROFILE_ALIASES: dict[str, str] = {
    "space": "sci_fi",
    "isekai": "isekai_fantasy",
    "high_school": "high_school_drama",
    "school": "high_school_drama",
    "campus": "high_school_drama",
    "academy": "high_school_drama",
    "post_apocalypse": "nuclear_post_apocalypse",
    "post_apocalyptic": "nuclear_post_apocalypse",
    "nuclear": "nuclear_post_apocalypse",
    "cyber": "cyberpunk",
    "scifi": "sci_fi",
    "steam": "steampunk",
    "urban_anomalies": "anomalous_incursions",
    "anomalous_incursions_nsfw": "anomalous_incursions",
    "anomalous_high": "anomalous_high_school",
    "anomalous_school": "anomalous_high_school",
    "anomaly_school": "anomalous_high_school",
    "anomalous_academy": "anomalous_high_school",
    "modern": "slice_of_life",
    "daily_life": "slice_of_life",
    "cozy": "slice_of_life",
    "dark": "dark_fantasy",
    "horror": "dark_fantasy",
    "medieval": "fantasy",
}
_NON_COMBAT_APPROACH_STATS: list[str] = ["CHA", "INT", "PER", "AGI"]
_COMBAT_APPROACH_STATS: list[str] = ["PER", "INT", "CHA", "STR"]
_EARLY_NON_COMBAT_STATS: list[str] = ["CHA", "PER", "INT"]
_EARLY_COMBAT_STATS: list[str] = ["PER", "CHA", "INT"]


def _extract_session_extra(session: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return extra
    raw_extra = session.get("extra_json")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, Mapping):
                return parsed
        except (TypeError, ValueError):
            return {}
    return {}


def _get_session_attr(session: Mapping[str, Any] | None, key: str, default: Any = None) -> Any:
    if not isinstance(session, Mapping):
        return default
    if key in session and session.get(key) is not None:
        return session.get(key)
    extra = _extract_session_extra(session)
    if key in extra and extra.get(key) is not None:
        return extra.get(key)
    return default


def is_prologue_quest(quest_or_dossier: Mapping[str, Any] | None) -> bool:
    """Return True when a quest row or dossier dict represents a Prologue quest."""
    if not isinstance(quest_or_dossier, Mapping):
        return False
    if str(quest_or_dossier.get("family_tier") or "").strip().lower() == "prologue":
        return True
    climax_spec = quest_or_dossier.get("climax_spec")
    if isinstance(climax_spec, Mapping) and bool(climax_spec.get("is_prologue")):
        return True
    qid = str(quest_or_dossier.get("quest_id") or "").strip().upper()
    return qid.startswith("SQ-PRO-")


def is_bounty_board_locked_for_prologue(session: Mapping[str, Any] | None) -> bool:
    """Return True during the Prologue or the Prologue-to-Chapter-1 Aftermath bridge."""
    if not isinstance(session, Mapping):
        return False
    phase = str(_get_session_attr(session, "campaign_phase", "") or "").strip().lower()
    if phase == "prologue":
        return True
    if phase == "chapter_aftermath":
        bridge = _get_session_attr(session, "chapter_bridge")
        if isinstance(bridge, Mapping) and bool(bridge.get("is_from_prologue")):
            return True
    return False


def _strip_modifier_prefixes(raw_key: str) -> str:
    cleaned = str(raw_key or "").strip().lower()
    changed = True
    while changed and cleaned:
        changed = False
        for prefix in _MODIFIER_PREFIXES:
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix):]
                changed = True
    return cleaned


def _extract_custom_tags_list(
    session: Mapping[str, Any] | None,
    raw_custom_tags: Sequence[str] | None = None,
) -> list[str]:
    if raw_custom_tags is not None:
        return [str(t).strip() for t in raw_custom_tags if str(t or "").strip()]
    raw = _get_session_attr(session, "custom_tags")
    if isinstance(raw, (list, tuple)):
        return [str(t).strip() for t in raw if str(t or "").strip()]
    if isinstance(raw, str) and raw.strip():
        return [p.strip() for p in raw.split(",") if p.strip()]
    return []


def _normalize_profile_candidate(raw_key: str, catalog: Mapping[str, Any]) -> str:
    low = str(raw_key or "").strip().lower()
    if not low:
        return ""
    if low in catalog:
        return low
    if low in _PROFILE_ALIASES:
        mapped = _PROFILE_ALIASES[low]
        if mapped in catalog:
            return mapped
        low = mapped
    stripped = _strip_modifier_prefixes(low)
    if stripped in catalog:
        return stripped
    if stripped in _PROFILE_ALIASES and _PROFILE_ALIASES[stripped] in catalog:
        return _PROFILE_ALIASES[stripped]
    return stripped


def resolve_prologue_profile(
    scenario_key: str,
    *,
    origin_mode: str = "",
    starting_faction: str = "",
    custom_tags: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Resolve a deep-copied 5-locale Prologue profile for scenario, origin, faction, or custom tags."""
    catalog = load_prologue_profiles_catalog()
    default_key = "default" if "default" in catalog else next(iter(catalog))

    scen_clean = str(scenario_key or "").strip().lower()
    origin_clean = str(origin_mode or "").strip().lower()
    faction_clean = str(starting_faction or "").strip().lower()

    candidate = ""
    if scen_clean == "custom" or scen_clean.startswith(("custom_", "custom:")):
        tags_to_check: list[str] = [
            str(t).strip().lower() for t in (custom_tags or ()) if str(t or "").strip()
        ]
        if not tags_to_check:
            suffix = ""
            if scen_clean.startswith("custom_combinator_"):
                suffix = scen_clean[len("custom_combinator_"):]
            elif scen_clean.startswith("custom:"):
                suffix = scen_clean[len("custom:"):]
            elif scen_clean.startswith("custom_"):
                suffix = scen_clean[len("custom_"):]
            if suffix:
                norm_suffix = _normalize_profile_candidate(suffix, catalog)
                if norm_suffix in catalog or norm_suffix == "anomalous_high_school":
                    tags_to_check = [norm_suffix]
                else:
                    tags_to_check = [
                        str(t).strip().lower()
                        for t in scenario_data.resolve_tag_keys(suffix)
                        if str(t or "").strip()
                    ]
        for tag in tags_to_check:
            norm_tag = _normalize_profile_candidate(tag, catalog)
            if "anomalous" in norm_tag or norm_tag == "urban_anomalies":
                candidate = norm_tag
                break
            if norm_tag in catalog:
                candidate = norm_tag
                break
        if not candidate:
            candidate = "fantasy" if "fantasy" in catalog else default_key
    else:
        candidate = _normalize_profile_candidate(scen_clean, catalog)

    is_anomalous = (
        "anomalous" in scen_clean
        or "anomalous" in candidate
        or candidate == "urban_anomalies"
        or faction_clean in _ANOMALOUS_FACTIONS
    )
    if is_anomalous:
        if origin_clean == "student" or faction_clean == "student_freelancer":
            anom_key = "anomalous:student_freelancer"
            if anom_key in catalog:
                return copy.deepcopy(dict(catalog[anom_key]))
        if faction_clean:
            fac_key = f"anomalous:{faction_clean}"
            if fac_key in catalog:
                return copy.deepcopy(dict(catalog[fac_key]))
        if "anomalous_high_school" in scen_clean or "anomalous_high_school" in candidate:
            anom_key = "anomalous:student_freelancer"
            if anom_key in catalog:
                return copy.deepcopy(dict(catalog[anom_key]))
        if "anomalous_incursions" in catalog:
            return copy.deepcopy(dict(catalog["anomalous_incursions"]))

    if candidate in catalog:
        return copy.deepcopy(dict(catalog[candidate]))

    resolved = scenario_data.resolve_scenario_key(scen_clean) if scen_clean and scen_clean != "custom" else ""
    if resolved:
        norm_res = _normalize_profile_candidate(resolved, catalog)
        if norm_res in catalog:
            return copy.deepcopy(dict(catalog[norm_res]))

    return copy.deepcopy(dict(catalog[default_key]))


def _format_node_location(
    session_id: int,
    node_id: str,
    nodes_by_id: Mapping[str, dict[str, Any]],
) -> str:
    if not node_id or node_id not in nodes_by_id:
        return ""
    formatted = ""
    try:
        formatted = str(
            db.format_node_tiered_location(
                session_id, node_id, nodes_by_id=dict(nodes_by_id)
            )
            or ""
        ).strip()
    except Exception:
        formatted = ""
    if formatted:
        return formatted
    return str(nodes_by_id[node_id].get("name") or node_id).strip()


def _build_bfs_neighbors(
    nodes_by_id: Mapping[str, dict[str, Any]],
    edges: Sequence[Mapping[str, Any]],
    origin_node_id: str,
    max_hops: int,
) -> list[tuple[int, str, dict[str, Any]]]:
    if not origin_node_id or origin_node_id not in nodes_by_id:
        return []
    adj: dict[str, list[str]] = {}
    for edge in edges:
        if not isinstance(edge, Mapping):
            continue
        if int(edge.get("is_locked") or 0) == 1:
            continue
        u = str(edge.get("from_node_id") or "").strip()
        v = str(edge.get("to_node_id") or "").strip()
        if not u or not v or u == v:
            continue
        if u not in nodes_by_id or v not in nodes_by_id:
            continue
        adj.setdefault(u, []).append(v)
        is_bidir = int(edge.get("is_bidirectional", 1) if edge.get("is_bidirectional") is not None else 1)
        if is_bidir != 0:
            adj.setdefault(v, []).append(u)

    visited: set[str] = {origin_node_id}
    queue: deque[tuple[int, str]] = deque([(0, origin_node_id)])
    results: list[tuple[int, str, dict[str, Any]]] = []
    cap_hops = max(0, int(max_hops))

    while queue:
        hop, cur_id = queue.popleft()
        cur_node = nodes_by_id[cur_id]
        results.append((hop, cur_id, cur_node))
        if hop >= cap_hops:
            continue
        for nxt_id in adj.get(cur_id, ()):
            if nxt_id in visited:
                continue
            nxt_node = nodes_by_id[nxt_id]
            if int(nxt_node.get("is_hidden") or 0) == 1:
                continue
            visited.add(nxt_id)
            queue.append((hop + 1, nxt_id))
    return results


def _is_room_node(node: Mapping[str, Any]) -> bool:
    return str(node.get("node_type") or "").strip().upper() == "ROOM"


def _is_node_non_sanctuary(
    session_id: int,
    node_id: str,
    nodes_by_id: Mapping[str, dict[str, Any]],
) -> bool:
    loc = _format_node_location(session_id, node_id, nodes_by_id)
    if not loc:
        return True
    return not is_safe_sanctuary_location(loc)


def _node_matches_keywords(
    node_id: str,
    node: Mapping[str, Any],
    keywords_low: Sequence[str],
) -> bool:
    if not keywords_low:
        return False
    haystack = f"{str(node.get('name') or '').lower()} {node_id.lower().replace('_', ' ')}"
    return any(kw in haystack for kw in keywords_low)


def _select_nearby_node(
    session_id: int,
    origin_node_id: str,
    keywords: Sequence[str],
    *,
    explicit_node_id: str = "",
    max_hops: int = 2,
    prefer_exclude_ids: Sequence[str] = (),
    priority_keywords: Sequence[str] = (),
) -> tuple[str, str]:
    world_nodes = db.get_session_world_nodes(session_id) or []
    if not world_nodes:
        return ("", "")

    nodes_by_id: dict[str, dict[str, Any]] = {
        str(n["node_id"]).strip(): dict(n)
        for n in world_nodes
        if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
    }
    if not nodes_by_id:
        return ("", "")

    explicit_clean = str(explicit_node_id or "").strip()
    if explicit_clean and explicit_clean in nodes_by_id:
        return (explicit_clean, _format_node_location(session_id, explicit_clean, nodes_by_id))

    origin_clean = str(origin_node_id or "").strip()
    edges = db.get_session_world_edges(session_id) or []
    bfs_entries = _build_bfs_neighbors(nodes_by_id, edges, origin_clean, max_hops)
    exclude_set = {str(x).strip() for x in prefer_exclude_ids if str(x or "").strip()}
    keywords_low = [str(k).strip().lower() for k in keywords if str(k or "").strip()]
    prio_low = [str(k).strip().lower() for k in priority_keywords if str(k or "").strip()]

    # Step 2: keyword match within BFS 0..max_hops (prefer priority keywords, non-excluded ROOMs, non-sanctuary, closer hop).
    kw_candidates: list[tuple[int, int, int, int, int, str]] = []
    for hop, nid, node in bfs_entries:
        is_prio = _node_matches_keywords(nid, node, prio_low)
        if not is_prio and not _node_matches_keywords(nid, node, keywords_low):
            continue
        not_prio = 0 if is_prio else 1
        is_excluded = 1 if nid in exclude_set else 0
        not_room = 0 if _is_room_node(node) else 1
        is_sanct = 0 if _is_node_non_sanctuary(session_id, nid, nodes_by_id) else 1
        kw_candidates.append((not_prio, is_excluded, not_room, is_sanct, hop, nid))
    if kw_candidates:
        kw_candidates.sort()
        chosen_id = kw_candidates[0][5]
        return (chosen_id, _format_node_location(session_id, chosen_id, nodes_by_id))

    # Step 3: nearest non-sanctuary ROOM within BFS 0..max_hops, else opening room, else first visible ROOM.
    non_sanct_rooms: list[tuple[int, int, str]] = []
    for hop, nid, node in bfs_entries:
        if not _is_room_node(node):
            continue
        if not _is_node_non_sanctuary(session_id, nid, nodes_by_id):
            continue
        is_excluded = 1 if nid in exclude_set else 0
        non_sanct_rooms.append((is_excluded, hop, nid))
    if non_sanct_rooms:
        non_sanct_rooms.sort()
        chosen_id = non_sanct_rooms[0][2]
        return (chosen_id, _format_node_location(session_id, chosen_id, nodes_by_id))

    if origin_clean and origin_clean in nodes_by_id:
        return (origin_clean, _format_node_location(session_id, origin_clean, nodes_by_id))

    visible_rooms = [
        (nid, node)
        for nid, node in nodes_by_id.items()
        if _is_room_node(node) and int(node.get("is_hidden") or 0) == 0
    ]
    if visible_rooms:
        chosen_id = visible_rooms[0][0]
        return (chosen_id, _format_node_location(session_id, chosen_id, nodes_by_id))

    fallback_id = next(iter(nodes_by_id))
    return (fallback_id, _format_node_location(session_id, fallback_id, nodes_by_id))


def resolve_prologue_nearby_node(
    session_id: int,
    origin_node_id: str,
    keywords: Sequence[str],
    *,
    explicit_node_id: str = "",
    max_hops: int = 2,
) -> tuple[str, str]:
    """Resolve a live `world_nodes` room within `0–max_hops` of `origin_node_id` via BFS.

    Priority: (1) valid `explicit_node_id`, (2) keyword match within `max_hops`,
    (3) nearest non-sanctuary `ROOM` or opening room fallback. Never hallucinates rooms.
    """
    return _select_nearby_node(
        session_id,
        origin_node_id,
        keywords,
        explicit_node_id=explicit_node_id,
        max_hops=max_hops,
    )


def _format_template(template: str, slots: Mapping[str, str]) -> str:
    result = str(template or "")
    for key, val in slots.items():
        result = result.replace("{" + key + "}", str(val or ""))
    return result.strip()


def _extract_cast_slot_names(
    hook_ctx: Mapping[str, Any],
    hydrated: Any,
    fallback_role: str,
) -> list[str]:
    names: list[str] = []
    bindings = getattr(hydrated, "cast_bindings", None) if hydrated is not None else None
    if isinstance(bindings, Sequence) and not isinstance(bindings, (str, bytes)):
        indexed: list[tuple[int, str]] = []
        for pos, binding in enumerate(bindings):
            if isinstance(binding, Mapping):
                raw_idx = binding.get("slot_index")
                slot_idx = pos if raw_idx is None else int(raw_idx)
                npc_name = str(binding.get("npc_name") or "").strip()
            else:
                raw_idx = getattr(binding, "slot_index", None)
                slot_idx = pos if raw_idx is None else int(raw_idx)
                npc_name = str(getattr(binding, "npc_name", "") or "").strip()
            indexed.append((slot_idx, npc_name))
        indexed.sort(key=lambda pair: pair[0])
        names = [n for _, n in indexed]

    if not names:
        raw_slots = hook_ctx.get("cast_slots")
        if isinstance(raw_slots, Sequence) and not isinstance(raw_slots, (str, bytes)):
            for slot in raw_slots:
                if isinstance(slot, Mapping):
                    names.append(
                        str(
                            slot.get("npc_name")
                            or slot.get("fallback_role")
                            or slot.get("role_hint")
                            or fallback_role
                        ).strip()
                    )

    if not names:
        names = [fallback_role]
    elif not names[0]:
        names[0] = fallback_role
    return names


def _build_prologue_approaches(
    *,
    is_non_combat: bool,
    is_final_beat: bool,
    approach_labels: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if is_final_beat:
        stats_list = _NON_COMBAT_APPROACH_STATS if is_non_combat else _COMBAT_APPROACH_STATS
    else:
        stats_list = _EARLY_NON_COMBAT_STATS if is_non_combat else _EARLY_COMBAT_STATS

    raw_approaches = build_engine_lead_approaches(
        stats_list, danger_tier=1, allow_curfew_stealth=False
    )
    out: list[dict[str, Any]] = []
    for appr in raw_approaches:
        stat_code = str(appr.get("stat") or "PER").upper()
        label_override = str(approach_labels.get(stat_code) or "").strip()
        if label_override:
            appr["label"] = label_override
        elif is_non_combat:
            appr["label"] = "Take a thoughtful approach"
        out.append(appr)
    return out


def _resolve_override_text(
    override: Mapping[str, Any] | None,
    field: str,
    lang: str,
    fallback: str,
) -> str:
    if not isinstance(override, Mapping):
        return fallback
    locales_map = override.get("locales")
    if isinstance(locales_map, Mapping):
        loc_entry = locales_map.get(lang)
        if isinstance(loc_entry, Mapping):
            val = str(loc_entry.get(field) or "").strip()
            if val:
                return val
    direct = str(override.get(field) or "").strip()
    return direct if direct else fallback


def _build_stage_dict(
    *,
    stage_index: int,
    label: str,
    node_id: str,
    location: str,
    npc_name: str,
    trigger: str,
    is_active: bool,
    is_final: bool,
    is_non_combat: bool,
    approach_labels: Mapping[str, Any],
    contract_template: Mapping[str, Any],
    slots: Mapping[str, str],
    beat_override: Mapping[str, Any] | None = None,
    is_private_suite_beat: bool = False,
    deferred_until_exit_or_next_day: bool = False,
) -> dict[str, Any]:
    raw_eff_label = _resolve_override_text(
        beat_override, "label", str(slots.get("_lang") or "en"), label
    )
    eff_label = _format_template(raw_eff_label, slots) if raw_eff_label != label else label
    eff_trigger = trigger
    if isinstance(beat_override, Mapping) and str(beat_override.get("trigger") or "").strip():
        eff_trigger = str(beat_override["trigger"]).strip()

    verb = _format_template(str(contract_template.get("player_verb") or eff_label), slots)
    reveal = _format_template(str(contract_template.get("reveal") or ""), slots)
    handover = _format_template(str(contract_template.get("handover") or ""), slots)
    next_ptr = _format_template(
        str(contract_template.get("next_pointer") or slots.get("next_venue") or ""), slots
    )
    bc_override = beat_override.get("beat_contract") if isinstance(beat_override, Mapping) else None
    if isinstance(bc_override, Mapping):
        if str(bc_override.get("player_verb") or "").strip():
            verb = _format_template(str(bc_override["player_verb"]), slots)
        if str(bc_override.get("reveal") or "").strip():
            reveal = _format_template(str(bc_override["reveal"]), slots)
        if str(bc_override.get("handover") or "").strip():
            handover = _format_template(str(bc_override["handover"]), slots)
        if str(bc_override.get("next_pointer") or "").strip():
            next_ptr = _format_template(str(bc_override["next_pointer"]), slots)

    stage: dict[str, Any] = {
        "stage_index": stage_index,
        "stage_label": eff_label,
        "target_node_id": node_id,
        "target_location": location,
        "target_npc": npc_name,
        "completion_trigger": eff_trigger,
        "approaches": _build_prologue_approaches(
            is_non_combat=is_non_combat,
            is_final_beat=is_final,
            approach_labels=approach_labels,
        ),
        "status": "active" if is_active else "locked",
        "can_be_bypassed": not is_final,
        "follow_npc_schedule": 0,
        "is_climax_stage": is_final,
        "beat_contract": {
            "player_verb": verb,
            "reveal": reveal,
            "handover": handover,
            "next_pointer": next_ptr,
            "is_dialogue_beat": bool(npc_name and eff_trigger in ("talk_to_npc", "action")),
        },
    }
    if is_private_suite_beat:
        stage["is_private_suite_beat"] = True
    if deferred_until_exit_or_next_day:
        stage["deferred_until_exit_or_next_day"] = True
    return stage


def _resolve_opening_node_and_location(
    session_id: int,
    session: Mapping[str, Any],
    hook_ctx: Mapping[str, Any],
) -> tuple[str, str]:
    world_nodes = db.get_session_world_nodes(session_id) or []
    nodes_by_id: dict[str, dict[str, Any]] = {
        str(n["node_id"]).strip(): dict(n)
        for n in world_nodes
        if isinstance(n, Mapping) and str(n.get("node_id") or "").strip()
    }
    suggested_loc = str(
        hook_ctx.get("suggested_location") or session.get("current_location") or ""
    ).strip()

    for raw_nid in (
        hook_ctx.get("resolved_node_id"),
        hook_ctx.get("location_node_id"),
        session.get("current_node_id"),
    ):
        nid = str(raw_nid or "").strip()
        if nid and nid in nodes_by_id:
            return (nid, _format_node_location(session_id, nid, nodes_by_id))

    if suggested_loc and nodes_by_id:
        try:
            resolved_nid = str(db.resolve_node_id_from_location(session_id, suggested_loc) or "").strip()
        except Exception:
            resolved_nid = ""
        if resolved_nid and resolved_nid in nodes_by_id:
            return (resolved_nid, _format_node_location(session_id, resolved_nid, nodes_by_id))

    if nodes_by_id:
        for nid, node in nodes_by_id.items():
            if _is_room_node(node) and int(node.get("is_hidden") or 0) == 0:
                return (nid, _format_node_location(session_id, nid, nodes_by_id))
        first_id = next(iter(nodes_by_id))
        return (first_id, _format_node_location(session_id, first_id, nodes_by_id))

    return ("", suggested_loc)


def _get_beat_override(
    prologue_spec: Mapping[str, Any] | None,
    idx: int,
) -> Mapping[str, Any] | None:
    if not isinstance(prologue_spec, Mapping):
        return None
    beats = prologue_spec.get("beats")
    if isinstance(beats, Sequence) and not isinstance(beats, (str, bytes)) and idx < len(beats):
        entry = beats[idx]
        if isinstance(entry, Mapping):
            return entry
    return None


def compile_prologue_dossier(
    session_id: int,
    session: Mapping[str, Any],
    hook_ctx: Mapping[str, Any],
    *,
    hydrated: Any = None,
    lang: str = "en",
    turn_number: int = 0,
) -> dict[str, Any]:
    """Compile and persist a compact 3-layer `SQ-PRO-*` Prologue quest & dossier.

    Guarantees `quest_type='Prologue'`, `family_tier='prologue'`, `is_story_quest=1`,
    no deadline, `reward_xp=100`, `reward_gold=30`, `threat_clock.enabled=False`,
    `leads_graph=[]`, zero WorldScars, and live `world_nodes` room binding.
    """
    sess = session if isinstance(session, Mapping) else {}
    hctx = hook_ctx if isinstance(hook_ctx, Mapping) else {}

    eff_scen = str(sess.get("scenario") or hctx.get("scenario") or "fantasy")
    eff_lang = normalize_quest_locale(
        lang or sess.get("narration_language") or sess.get("language") or "en"
    )
    custom_tags = _extract_custom_tags_list(sess)
    origin_mode = str(_get_session_attr(sess, "origin_mode", "") or "").strip()
    starting_faction = str(
        _get_session_attr(sess, "starting_faction", "")
        or _get_session_attr(sess, "joined_faction_id", "")
        or hctx.get("faction")
        or ""
    ).strip()

    profile = resolve_prologue_profile(
        eff_scen,
        origin_mode=origin_mode,
        starting_faction=starting_faction,
        custom_tags=custom_tags,
    )
    profile_key = str(profile.get("profile_key") or "default")
    locales = profile.get("locales") if isinstance(profile.get("locales"), Mapping) else {}
    loc_pack = (
        locales.get(eff_lang)
        if isinstance(locales.get(eff_lang), Mapping)
        else (locales.get("en") if isinstance(locales.get("en"), Mapping) else {})
    )
    approach_labels = (
        loc_pack.get("approach_labels")
        if isinstance(loc_pack.get("approach_labels"), Mapping)
        else {}
    )
    beat_contracts = (
        loc_pack.get("beat_contracts")
        if isinstance(loc_pack.get("beat_contracts"), Mapping)
        else {}
    )
    is_non_combat = bool(profile.get("is_non_combat")) or bool(
        scenario_data.is_non_combat_scenario(eff_scen)
    )
    standing_faction = starting_faction or str(profile.get("standing_faction") or "").strip()
    standing_delta = PROLOGUE_STANDING_DELTA if standing_faction else 0

    raw_arch = str(hctx.get("archetype") or "hub_launchpad").strip().lower()
    archetype = raw_arch if raw_arch in _VALID_ARCHETYPES else "hub_launchpad"
    is_mature = bool(hctx.get("mature_only"))

    prologue_spec_raw = hctx.get("prologue_spec")
    prologue_spec: Mapping[str, Any] | None = (
        prologue_spec_raw if isinstance(prologue_spec_raw, Mapping) else None
    )

    fallback_role = str(loc_pack.get("contact_role") or "Local Contact").strip()
    cast_names = _extract_cast_slot_names(hctx, hydrated, fallback_role)
    slot_0_npc = cast_names[0]

    def _slot_npc(override: Mapping[str, Any] | None, default_name: str) -> str:
        if isinstance(override, Mapping) and override.get("npc_slot") is not None:
            try:
                s_idx = int(override["npc_slot"])
            except (TypeError, ValueError):
                return default_name
            if 0 <= s_idx < len(cast_names) and cast_names[s_idx]:
                return cast_names[s_idx]
        return default_name

    opening_node_id, opening_loc = _resolve_opening_node_and_location(session_id, sess, hctx)
    anchor_kws = [str(k) for k in (profile.get("anchor_room_keywords") or ())]
    incident_kws = [str(k) for k in (profile.get("incident_room_keywords") or ())]

    def _room_hint(override: Mapping[str, Any] | None) -> str:
        return str(override.get("room_hint") or "").strip() if isinstance(override, Mapping) else ""

    def _beat_keywords(base_kws: Sequence[str], override: Mapping[str, Any] | None) -> list[str]:
        hint = _room_hint(override)
        return ([hint] + list(base_kws)) if hint else list(base_kws)

    def _explicit_nid(override: Mapping[str, Any] | None) -> str:
        if not isinstance(override, Mapping):
            return ""
        return str(override.get("node_id") or "").strip()

    def _resolve_override_node(
        origin_nid: str,
        base_kws: Sequence[str],
        override: Mapping[str, Any] | None,
        *,
        max_hops: int = 2,
        prefer_exclude_ids: Sequence[str] = (),
    ) -> tuple[str, str]:
        hint = _room_hint(override)
        return _select_nearby_node(
            session_id,
            origin_nid,
            _beat_keywords(base_kws, override),
            explicit_node_id=_explicit_nid(override),
            max_hops=max_hops,
            prefer_exclude_ids=prefer_exclude_ids,
            priority_keywords=(hint,) if hint else (),
        )

    def _venue_leaf(loc_str: str) -> str:
        return get_clean_leaf_location(loc_str, default="this area")

    quest_title = _resolve_override_text(
        prologue_spec,
        "title",
        eff_lang,
        str(loc_pack.get("title") or "Opening Spark").strip(),
    )
    horizon_text = str(loc_pack.get("horizon") or "").strip()

    main_stages: list[dict[str, Any]] = []
    if archetype == "hub_launchpad":
        ov1 = _get_beat_override(prologue_spec, 0)
        ov2 = _get_beat_override(prologue_spec, 1)
        ov3 = _get_beat_override(prologue_spec, 2)

        exp1 = _explicit_nid(ov1)
        hint1 = _room_hint(ov1)
        if exp1 or hint1:
            n1_id, n1_loc = _resolve_override_node(opening_node_id, anchor_kws, ov1)
        else:
            n1_id, n1_loc = opening_node_id, opening_loc

        n2_id, n2_loc = _resolve_override_node(
            opening_node_id,
            incident_kws,
            ov2,
            max_hops=2,
            prefer_exclude_ids=(opening_node_id,) if opening_node_id else (),
        )
        exp3 = _explicit_nid(ov3)
        hint3 = _room_hint(ov3)
        n3_id, n3_loc = (
            _resolve_override_node(n2_id or opening_node_id, incident_kws, ov3, max_hops=2)
            if (exp3 or hint3)
            else (n2_id, n2_loc)
        )

        npc1 = _slot_npc(ov1, slot_0_npc)
        npc2 = _slot_npc(ov2, "")
        npc3 = _slot_npc(ov3, "")
        v1, v2, v3 = _venue_leaf(n1_loc), _venue_leaf(n2_loc), _venue_leaf(n3_loc)

        slots1 = {"contact": npc1, "venue": v1, "next_venue": v2, "_lang": eff_lang}
        slots2 = {"contact": npc2 or npc1, "venue": v2, "next_venue": v3, "_lang": eff_lang}
        slots3 = {"contact": npc3 or npc1, "venue": v3, "next_venue": v3, "_lang": eff_lang}

        lbl1_tmpl = str(
            ((loc_pack.get("mature_beat1_label") or loc_pack.get("anchor_label")) if is_mature else loc_pack.get("anchor_label"))
            or "Check in with {contact}"
        )
        lbl2_tmpl = str(
            ((loc_pack.get("mature_beat2_label") or loc_pack.get("incident_label")) if is_mature else loc_pack.get("incident_label"))
            or "Inspect {venue}"
        )
        lbl3_tmpl = str(loc_pack.get("resolve_label") or "Resolve {venue}")

        main_stages = [
            _build_stage_dict(
                stage_index=1,
                label=_format_template(lbl1_tmpl, slots1),
                node_id=n1_id,
                location=n1_loc,
                npc_name=npc1,
                trigger="talk_to_npc",
                is_active=True,
                is_final=False,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("hub_1") or {},
                slots=slots1,
                beat_override=ov1,
                is_private_suite_beat=is_mature,
            ),
            _build_stage_dict(
                stage_index=2,
                label=_format_template(lbl2_tmpl, slots2),
                node_id=n2_id,
                location=n2_loc,
                npc_name=npc2,
                trigger="action",
                is_active=False,
                is_final=False,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("hub_2") or {},
                slots=slots2,
                beat_override=ov2,
                deferred_until_exit_or_next_day=is_mature,
            ),
            _build_stage_dict(
                stage_index=3,
                label=_format_template(lbl3_tmpl, slots3),
                node_id=n3_id,
                location=n3_loc,
                npc_name=npc3,
                trigger="action",
                is_active=False,
                is_final=True,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("hub_3") or {},
                slots=slots3,
                beat_override=ov3,
            ),
        ]
    elif archetype == "in_media_res":
        ov1 = _get_beat_override(prologue_spec, 0)
        ov2 = _get_beat_override(prologue_spec, 1)

        exp1 = _explicit_nid(ov1)
        hint1 = _room_hint(ov1)
        n1_id, n1_loc = (
            _resolve_override_node(opening_node_id, incident_kws, ov1)
            if (exp1 or hint1)
            else (opening_node_id, opening_loc)
        )
        exp2 = _explicit_nid(ov2)
        hint2 = _room_hint(ov2)
        n2_id, n2_loc = (
            _resolve_override_node(opening_node_id, anchor_kws, ov2)
            if (exp2 or hint2)
            else (opening_node_id, opening_loc)
        )
        npc1 = _slot_npc(ov1, slot_0_npc if is_mature else "")
        npc2 = _slot_npc(ov2, slot_0_npc)
        v1, v2 = _venue_leaf(n1_loc), _venue_leaf(n2_loc)

        slots1 = {"contact": npc1 or slot_0_npc, "venue": v1, "next_venue": v2, "_lang": eff_lang}
        slots2 = {"contact": npc2, "venue": v2, "next_venue": v2, "_lang": eff_lang}

        lbl1_tmpl = str(
            ((loc_pack.get("mature_beat1_label") or loc_pack.get("crisis_label")) if is_mature else loc_pack.get("crisis_label"))
            or "Stabilize {venue}"
        )
        lbl2_tmpl = str(
            ((loc_pack.get("mature_beat2_label") or loc_pack.get("debrief_label")) if is_mature else loc_pack.get("debrief_label"))
            or "Debrief with {contact}"
        )

        main_stages = [
            _build_stage_dict(
                stage_index=1,
                label=_format_template(lbl1_tmpl, slots1),
                node_id=n1_id,
                location=n1_loc,
                npc_name=npc1,
                trigger="action",
                is_active=True,
                is_final=False,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("imr_1") or {},
                slots=slots1,
                beat_override=ov1,
                is_private_suite_beat=is_mature,
            ),
            _build_stage_dict(
                stage_index=2,
                label=_format_template(lbl2_tmpl, slots2),
                node_id=n2_id,
                location=n2_loc,
                npc_name=npc2,
                trigger="talk_to_npc",
                is_active=False,
                is_final=True,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("imr_2") or {},
                slots=slots2,
                beat_override=ov2,
                deferred_until_exit_or_next_day=is_mature,
            ),
        ]
    else:  # delve_threshold
        ov1 = _get_beat_override(prologue_spec, 0)
        ov2 = _get_beat_override(prologue_spec, 1)

        exp1 = _explicit_nid(ov1)
        hint1 = _room_hint(ov1)
        if is_mature and not (exp1 or hint1):
            n1_id, n1_loc = opening_node_id, opening_loc
        else:
            n1_id, n1_loc = _resolve_override_node(
                opening_node_id,
                incident_kws,
                ov1,
                max_hops=1,
                prefer_exclude_ids=(opening_node_id,) if (opening_node_id and not is_mature) else (),
            )
        exp2 = _explicit_nid(ov2)
        hint2 = _room_hint(ov2)
        n2_id, n2_loc = (
            _resolve_override_node(n1_id or opening_node_id, incident_kws, ov2, max_hops=2)
            if (exp2 or hint2)
            else (
                _select_nearby_node(
                    session_id,
                    opening_node_id,
                    incident_kws,
                    max_hops=2,
                    prefer_exclude_ids=(opening_node_id,) if opening_node_id else (),
                )
                if is_mature
                else (n1_id, n1_loc)
            )
        )
        npc1 = _slot_npc(ov1, slot_0_npc)
        npc2 = _slot_npc(ov2, "")
        v1, v2 = _venue_leaf(n1_loc), _venue_leaf(n2_loc)

        slots1 = {"contact": npc1, "venue": v1, "next_venue": v2, "_lang": eff_lang}
        slots2 = {"contact": npc2 or slot_0_npc, "venue": v2, "next_venue": v2, "_lang": eff_lang}

        lbl1_tmpl = str(
            ((loc_pack.get("mature_beat1_label") or loc_pack.get("breach_label")) if is_mature else loc_pack.get("breach_label"))
            or "Enter {venue}"
        )
        lbl2_tmpl = str(
            ((loc_pack.get("mature_beat2_label") or loc_pack.get("chamber_label")) if is_mature else loc_pack.get("chamber_label"))
            or "Resolve {venue}"
        )

        main_stages = [
            _build_stage_dict(
                stage_index=1,
                label=_format_template(lbl1_tmpl, slots1),
                node_id=n1_id,
                location=n1_loc,
                npc_name=npc1,
                trigger="action",
                is_active=True,
                is_final=False,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("delve_1") or {},
                slots=slots1,
                beat_override=ov1,
                is_private_suite_beat=is_mature,
            ),
            _build_stage_dict(
                stage_index=2,
                label=_format_template(lbl2_tmpl, slots2),
                node_id=n2_id,
                location=n2_loc,
                npc_name=npc2,
                trigger="action",
                is_active=False,
                is_final=True,
                is_non_combat=is_non_combat,
                approach_labels=approach_labels,
                contract_template=beat_contracts.get("delve_2") or {},
                slots=slots2,
                beat_override=ov2,
                deferred_until_exit_or_next_day=is_mature,
            ),
        ]

    final_stage = main_stages[-1]
    quest_objective = horizon_text or final_stage["stage_label"]
    final_reveal = str((final_stage.get("beat_contract") or {}).get("reveal") or horizon_text).strip()
    quest_id = f"SQ-PRO-{uuid.uuid4().hex[:8].upper()}"
    engine = "SOCIAL_BROKERAGE" if is_non_combat else "MYSTERY_CASE"

    climax_spec: dict[str, Any] = {
        "has_structured_model": True,
        "is_prologue": True,
        "archetype": archetype,
        "profile_key": profile_key,
        "opening_node_id": opening_node_id,
        "opening_location": opening_loc,
        "start_day": int(_get_session_attr(sess, "current_day", 1) or 1),
        "gate_type": "open",
        "gate_mode": "open",
        "is_unlocked": True,
        "masked_climax_teaser": horizon_text,
        "earned_clearance_locations": [],
        "is_peak_chapter": False,
        "chapter": 1,
        "main_objective_text": quest_objective,
        "label": quest_objective,
        "main_stage_count": len(main_stages),
        "main_stages": main_stages,
        "location": str(final_stage.get("target_location") or opening_loc),
        "target_location": str(final_stage.get("target_location") or opening_loc),
        "target_node_id": str(final_stage.get("target_node_id") or opening_node_id),
        "target_npc": str(final_stage.get("target_npc") or ""),
        "scene_priority": 1,
        "chapter_dramatic_question": horizon_text,
        "climax_fallout_hook": final_reveal,
        "is_non_combat": is_non_combat,
        "mature_slow_burn": is_mature,
        "standing_faction": standing_faction,
        "standing_delta": standing_delta,
        "threat_clock": {"enabled": False, "filled": 0, "max": 6},
        "boss_sheet": None,
        "boss_escalation_only": True,
    }

    outcomes_matrix: dict[str, Any] = {
        "clean_success": {
            "gold_multiplier": 1.0,
            "xp_multiplier": 1.0,
            "spawns_world_scar": False,
        },
        "failure": {
            "gold_multiplier": 1.0,
            "xp_multiplier": 1.0,
            "spawns_world_scar": False,
            "triggers_hard_game_over": False,
            "fail_forward": True,
        },
    }

    cast_bindings: dict[str, Any] = {
        "client": {
            "name": slot_0_npc,
            "role": fallback_role,
            "status": "alive",
        }
    }

    quest_notes = (
        f"prologue:1;archetype:{archetype};profile:{profile_key};"
        f"standing_delta:{standing_delta}"
    )

    uow_ctx = nullcontext() if db.is_in_uow() else db.UnitOfWork()
    with uow_ctx:
        db.upsert_quest(
            session_id,
            quest_id=quest_id,
            quest_type="Prologue",
            title=quest_title,
            objective=quest_objective,
            progress=f"0/{len(main_stages)} Steps",
            status="Active",
            reward_xp=PROLOGUE_REWARD_XP,
            reward_gold=PROLOGUE_REWARD_GOLD,
            is_story_quest=1,
            clues_required=0,
            quest_notes=quest_notes,
            client_npc=slot_0_npc,
            client_location=opening_loc,
            deadline_day=None,
            deadline_minute=None,
            engine=engine,
            dossier_stage="compiled",
        )
        saved = db.upsert_quest_dossier(
            session_id,
            quest_id,
            engine=engine,
            family_tier="prologue",
            danger_tier=1,
            status_stage="compiled",
            compiled_at_turn=int(turn_number or 0),
            pitch_stub={
                "quest_id": quest_id,
                "title": quest_title,
                "engine": engine,
                "public_pitch": quest_objective,
                "is_prologue": True,
            },
            cast_bindings=cast_bindings,
            leads_graph=[],
            clue_graph=[],
            climax_spec=climax_spec,
            tangible_item={"has_item": False, "disposition": "none"},
            contract_economy={
                "base_gold": PROLOGUE_REWARD_GOLD,
                "haggled_bonus_gold": 0,
                "upfront_advance_gold": 0,
                "advance_taken": False,
                "bribes_spent_gold": 0,
                "uses_nsfw_routing": bool(scenario_data.uses_nsfw_model(eff_scen)),
            },
            turn_in_rules={"mode": "in_field"},
            outcomes_matrix=outcomes_matrix,
        ) or {}
        db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved)

    out = dict(saved)
    out.update(
        {
            "quest_id": quest_id,
            "quest_type": "Prologue",
            "title": quest_title,
            "objective": quest_objective,
            "family_tier": "prologue",
            "is_story_quest": 1,
            "deadline_day": None,
            "deadline_minute": None,
            "reward_xp": PROLOGUE_REWARD_XP,
            "reward_gold": PROLOGUE_REWARD_GOLD,
            "standing_faction": standing_faction,
            "standing_delta": standing_delta,
            "leads_graph": [],
            "climax_spec": climax_spec,
            "outcomes_matrix": outcomes_matrix,
        }
    )
    return out


import re

_POLISH_STAT_LEAK_RE = re.compile(
    r"(?:\[(?:ITEM|GEAR|SPELLBOOK)_JSON\]"
    r"|\b(?:HP|MP|DC|XP)\s*[:=#]?\s*\d+"
    r"|\b\d+\s*(?:HP|MP|XP)\b"
    r"|[+-]?\d+(?:\.\d+)?\s*%"
    r"|\{\s*[a-z_]+\s*\})",
    re.IGNORECASE,
)

_INTIMATE_SUB_INTENTS: frozenset[str] = frozenset(
    {
        "kiss",
        "foreplay",
        "manual_give",
        "manual_receive",
        "manual_mutual",
        "oral_give",
        "oral_receive",
        "oral_mutual",
        "intercourse",
        "anal_give",
        "anal_receive",
        "anal_mutual",
        "aftercare",
        "redress",
        "undress_partner",
        "undress_self",
        "round_two",
        "relocate_private",
        "relocate_discreet",
        "desire_room_enter",
        "desire_room_jump_high_heat",
        "desire_room_jump_aftercare",
    }
)


def _is_clean_polish_text(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    clean = val.strip()
    if len(clean) < 3 or len(clean) > 200:
        return False
    return not bool(_POLISH_STAT_LEAK_RE.search(clean))


def is_prologue_beat_deferred(
    dossier: Mapping[str, Any] | None,
    stage_index: int,
    session: Mapping[str, Any] | None,
    *,
    action_intent: str = "",
    action_sub_intent: str = "",
    is_nsfw_action: bool = False,
) -> bool:
    """Return True when a `mature_only` Prologue beat must remain dormant."""
    if not isinstance(dossier, Mapping):
        return False
    climax = dossier.get("climax_spec")
    if not isinstance(climax, Mapping):
        return False
    stages = climax.get("main_stages")
    if not isinstance(stages, Sequence) or isinstance(stages, (str, bytes)):
        return False
    target_stage: Mapping[str, Any] | None = None
    first_stage: Mapping[str, Any] | None = None
    for idx_z, st in enumerate(stages):
        if not isinstance(st, Mapping):
            continue
        if first_stage is None:
            first_stage = st
        st_i = int(st.get("stage_index") or (idx_z + 1))
        if st_i == int(stage_index):
            target_stage = st
    if target_stage is None or not bool(target_stage.get("deferred_until_exit_or_next_day")):
        return False

    sess = session if isinstance(session, Mapping) else {}
    # Always keep deferred Beat 2 dormant during active intimacy or aftercare.
    if bool(_get_session_attr(sess, "_in_active_erotic_dlg", False)):
        return True
    if is_nsfw_action:
        return True
    intent_low = str(action_intent or "").strip().lower()
    sub_low = str(action_sub_intent or "").strip().lower()
    if intent_low in ("intimate_act", "debug_desire_room") or sub_low in _INTIMATE_SUB_INTENTS:
        return True
    phys = _get_session_attr(sess, "physical_state") or _get_session_attr(sess, "player_physical_state")
    if isinstance(phys, Mapping):
        ic_str = str(phys.get("intimate_contact") or "").strip()
        if ic_str:
            from mechanics.characters.physical_state import is_erotic_intimate_contact
            if is_erotic_intimate_contact(ic_str) or "aftercare" in ic_str.lower():
                return True

    # Unlock once the day advances past start_day OR the player exits the opening room.
    start_day = int(climax.get("start_day") or 1)
    cur_day = int(_get_session_attr(sess, "current_day", 1) or 1)
    if cur_day > start_day:
        return False

    opening_node_id = str(
        climax.get("opening_node_id") or (first_stage.get("target_node_id") if first_stage else "") or ""
    ).strip()
    opening_loc = str(
        climax.get("opening_location") or (first_stage.get("target_location") if first_stage else "") or ""
    ).strip().lower()
    cur_node_id = str(_get_session_attr(sess, "current_node_id", "") or "").strip()
    cur_loc = str(_get_session_attr(sess, "current_location", "") or "").strip().lower()

    if cur_node_id and opening_node_id:
        return cur_node_id == opening_node_id
    if cur_loc and opening_loc:
        return cur_loc == opening_loc
    return True


async def polish_prologue_beats(
    session_id: int,
    quest_id: str,
    dossier: Mapping[str, Any],
    hook_ctx: Mapping[str, Any],
    *,
    timeout_seconds: float = 12.0,
    max_tokens: int = 700,
) -> dict[str, Any] | None:
    """Optionally polish Prologue text labels via 1 utility LLM call (`retries=0`).

    Strictly preserves `target_node_id`, `target_location`, `target_npc`, `approaches`,
    `completion_trigger`, `world_nodes`, `cast_slots`, rewards, and safety flags.
    Returns the updated dossier dict on change, or `None` on silent deterministic fallback.
    """
    import logging
    import llm_client
    from db import adb

    log = logging.getLogger(__name__)
    if not session_id or not quest_id or not isinstance(dossier, Mapping):
        return None
    climax_in = dossier.get("climax_spec")
    if not isinstance(climax_in, Mapping):
        return None
    stages_in = [dict(s) for s in (climax_in.get("main_stages") or ()) if isinstance(s, Mapping)]
    if not stages_in:
        return None

    try:
        sess = await adb(db.get_session_meta, int(session_id)) or {}
        if str(sess.get("status") or "active").strip().lower() != "active":
            return None
        scen_key = str(sess.get("scenario") or hook_ctx.get("scenario") or "fantasy")
        lang = normalize_quest_locale(sess.get("narration_language") or sess.get("language") or "en")
        is_nsfw = bool(scenario_data.uses_nsfw_model(scen_key))

        sys_p = (
            f"Polish ONLY the player-facing Prologue title and beat wording in language '{lang}' "
            "to fit the opening hook tone. Never leak HP, MP, DC, XP, %, or JSON tags. "
            "Do NOT change rooms, NPCs, or stage counts. Return strict JSON: "
            '{"title": str, "stages": [{"stage_index": int, "stage_label": str, '
            '"player_verb": str, "reveal": str, "handover": str, "next_pointer": str}]}'
        )
        usr_p = json.dumps(
            {
                "hook_id": str(hook_ctx.get("id") or hook_ctx.get("hook_id") or ""),
                "hook_title": str(hook_ctx.get("title") or ""),
                "hook_tone": str(hook_ctx.get("archetype") or ""),
                "current_title": str(dossier.get("title") or (dossier.get("pitch_stub") or {}).get("title") or ""),
                "stages": [
                    {
                        "stage_index": int(st.get("stage_index") or idx_z),
                        "stage_label": str(st.get("stage_label") or ""),
                        "target_npc": str(st.get("target_npc") or ""),
                        "target_location": str(st.get("target_location") or ""),
                        "beat_contract": dict(st.get("beat_contract") or {}),
                    }
                    for idx_z, st in enumerate(stages_in, 1)
                ],
            },
            ensure_ascii=False,
        )
        raw = await llm_client.call_llm_json(
            sys_p,
            usr_p,
            max_tokens=int(max_tokens),
            retries=0,
            is_nsfw=is_nsfw,
            use_utility=True,
            timeout=float(timeout_seconds),
        )
        if not isinstance(raw, dict):
            return None

        new_title = raw.get("title") if _is_clean_polish_text(raw.get("title")) else None
        raw_stages = raw.get("stages") if isinstance(raw.get("stages"), list) else []
        patch_by_idx: dict[int, dict[str, Any]] = {}
        for item in raw_stages:
            if not isinstance(item, dict):
                continue
            try:
                s_idx = int(item.get("stage_index") or 0)
            except (TypeError, ValueError):
                continue
            if s_idx > 0:
                patch_by_idx[s_idx] = item

        if not new_title and not patch_by_idx:
            return None

        def _apply_sync() -> dict[str, Any] | None:
            with db.UnitOfWork() as conn:
                fresh = db.get_quest_dossier(int(session_id), str(quest_id), conn=conn)
                if not fresh or not is_prologue_quest(fresh):
                    return None
                climax_f = copy.deepcopy(dict(fresh.get("climax_spec") or {}))
                stages_f = [dict(s) for s in (climax_f.get("main_stages") or ()) if isinstance(s, Mapping)]
                changed = False
                for idx_z, st in enumerate(stages_f):
                    s_i = int(st.get("stage_index") or (idx_z + 1))
                    patch = patch_by_idx.get(s_i)
                    if not patch:
                        continue
                    if _is_clean_polish_text(patch.get("stage_label")):
                        st["stage_label"] = str(patch["stage_label"]).strip()
                        changed = True
                    bc = dict(st.get("beat_contract") or {})
                    bc_changed = False
                    for field in ("player_verb", "reveal", "handover", "next_pointer"):
                        if _is_clean_polish_text(patch.get(field)):
                            bc[field] = str(patch[field]).strip()
                            bc_changed = True
                    if bc_changed:
                        st["beat_contract"] = bc
                        changed = True
                    stages_f[idx_z] = st

                pitch_f = dict(fresh.get("pitch_stub") or {})
                title_to_save: str | None = None
                if new_title:
                    title_to_save = str(new_title).strip()
                    pitch_f["title"] = title_to_save
                    changed = True
                if not changed:
                    return None

                climax_f["main_stages"] = stages_f
                if title_to_save:
                    conn.execute(
                        "UPDATE quests SET title = ? WHERE session_id = ? AND quest_id = ?",
                        (title_to_save, int(session_id), str(quest_id)),
                    )
                saved = db.upsert_quest_dossier(
                    int(session_id),
                    str(quest_id),
                    climax_spec=climax_f,
                    pitch_stub=pitch_f,
                    conn=conn,
                )
                if saved:
                    db.sync_quest_projection_from_dossier(
                        int(session_id), str(quest_id), dossier=saved, conn=conn
                    )
                    out = dict(saved)
                    if title_to_save:
                        out["title"] = title_to_save
                    else:
                        out["title"] = str(pitch_f.get("title") or "")
                    return out
                return None

        return await adb(_apply_sync)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.debug("polish_prologue_beats skipped (deterministic fallback kept): %s", exc)
        return None


__all__ = [
    "PROLOGUE_REWARD_GOLD",
    "PROLOGUE_REWARD_XP",
    "PROLOGUE_STANDING_DELTA",
    "compile_prologue_dossier",
    "is_bounty_board_locked_for_prologue",
    "is_prologue_beat_deferred",
    "is_prologue_quest",
    "polish_prologue_beats",
    "resolve_prologue_nearby_node",
    "resolve_prologue_profile",
]
