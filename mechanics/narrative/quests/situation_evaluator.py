"""Layer-2 Cross-System Situation Evaluator, Concrete Turn-In Objectives & Organic Sequence-Breaking.

Evaluates Truth Graph v2 `situation_graph` state deterministically against live turn
context (spatial node, living NPC presence/turnover, stealth stage, economy/gold,
factions, affinity, epistemic secrets, inventory/spells, commitments, Codex recognition),
handles public-venue `client_culprit` safety guarding, activates concrete `direct_client`
Turn-In objectives with Option-B twist/MacGuffin alternates, and processes external
signals (`phone_dm`, `peerpulse_rumor`, `epistemic_secret`, `commitment_scheduled`,
`merchant_purchase`, `codex_recognition`).

Zero `fastapi`/`api` imports and zero `+4 DC` premature sequence-break penalties.
"""
from __future__ import annotations

import copy
import logging
import re
from typing import Any, Literal, Mapping, Sequence

import db
from content import scenario_data
from mechanics.narrative.quests.anchor_fallbacks import resolve_anchor_availability_and_fallbacks
from mechanics.narrative.quests.heat_engine import (
    _is_v2_dossier,
    _merge_state_event,
    adjust_quest_heat,
)
from mechanics.world.presence.presence_graph import npc_aliases, slugify_key
from mechanics.world.venues.venue_templates import parse_node_state
from mechanics.world.waypoints.matching import check_location_matches_waypoint

log = logging.getLogger(__name__)

SignalKind = Literal[
    "phone_dm",
    "peerpulse_rumor",
    "epistemic_secret",
    "commitment_scheduled",
    "merchant_purchase",
    "codex_recognition",
]

_TERMINAL_STATUSES: frozenset[str] = frozenset({
    "completed",
    "done",
    "failed",
    "abandoned",
    "cancelled",
    "expired",
})

_FINISHED_OBJ_STATUSES: frozenset[str] = frozenset({
    "completed",
    "done",
    "bypassed",
    "superseded",
})

_OPTION_B_TURN_IN_METHODS: frozenset[str] = frozenset({
    "side_switch",
    "blackmail_client",
    "keep",
    "fence",
    "destroy",
})

_PUBLIC_VENUE_PROFILES: frozenset[str] = frozenset({
    "agency_canteen",
    "agency_lobby",
    "apothecary_curio",
    "arcade",
    "bakery",
    "bar_nightlife",
    "black_market",
    "cafe",
    "convenience_konbini",
    "general_shop",
    "gift_shop",
    "plaza_commons",
    "restaurant",
    "school_cafeteria",
    "spirit_market_stall",
    "tavern_inn",
})

_PUBLIC_VENUE_KEYWORDS: tuple[str, ...] = (
    "bar",
    "cafe",
    "café",
    "pub",
    "tavern",
    "inn",
    "plaza",
    "market",
    "square",
    "bazaar",
    "park",
    "lobby",
    "canteen",
    "cafeteria",
    "bakery",
    "shop",
    "store",
    "konbini",
    "arcade",
    "restaurant",
    "diner",
    "hallway",
    "street",
)

_PRIVATE_CLIMAX_KEYWORDS: tuple[str, ...] = (
    "vault",
    "sanctum",
    "lair",
    "hideout",
    "basement",
    "cellar",
    "chamber",
    "backroom",
    "back_room",
    "storage",
    "crypt",
    "bunker",
    "restricted",
    "private",
    "safehouse",
    "sub-cellar",
    "containment",
)

_CONFRONT_INTENTS: frozenset[str] = frozenset({
    "attack",
    "combat",
    "combat_action",
    "accuse",
    "confront",
    "arrest",
    "detain",
    "ambush",
    "threaten",
})

_CONFRONT_SUB_INTENTS: frozenset[str] = frozenset({
    "accuse",
    "confront",
    "accuse_private",
    "accuse_formal",
    "ambush",
})

_CONFRONT_WORD_RE: re.Pattern[str] = re.compile(
    r"\b(?:accuse|confront|expose|unmask|attack|ambush|arrest|strike|fight|challenge|corner|blame|draw weapon)\b",
    re.IGNORECASE,
)

_BRIBE_WORD_RE: re.Pattern[str] = re.compile(
    r"\b(?:bribe|pay off|pay|tip|hush money|black market|street broker|buy lead|buy access)\b",
    re.IGNORECASE,
)

_STEALTH_WORD_RE: re.Pattern[str] = re.compile(
    r"\b(?:sneak|stealth|slip in|infiltrate|break in|after hours|after closing|picklock|creep)\b",
    re.IGNORECASE,
)

_AUTHORITY_WORD_RE: re.Pattern[str] = re.compile(
    r"\b(?:pull rank|badge|authority|warrant|credentials|official order|faction)\b",
    re.IGNORECASE,
)

_FAVOR_WORD_RE: re.Pattern[str] = re.compile(
    r"\b(?:favor|owe me|vouch|back me up|look the other way|slip me|cover for|help me out)\b",
    re.IGNORECASE,
)

_INVESTIGATE_WORD_RE: re.Pattern[str] = re.compile(
    r"\b(?:inspect|search|check|examine|investigate|read|ask|question|talk|listen|rumor|whisper|trace|probe|press)\b",
    re.IGNORECASE,
)

_DISP_MAP: dict[str, str] = {
    "turn_in_deliver": "deliver",
    "turn_in_side_switch": "side_switch",
    "turn_in_blackmail": "blackmail_client",
    "turn_in_keep": "keep",
    "turn_in_fence": "fence",
    "turn_in_destroy": "destroy",
    "deliver": "deliver",
    "side_switch": "side_switch",
    "blackmail_client": "blackmail_client",
    "keep": "keep",
    "fence": "fence",
    "destroy": "destroy",
}


def _noop_result(climax_spec: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "mutated": False,
        "updated_climax_spec": copy.deepcopy(dict(climax_spec or {})),
        "claimed_anchors": [],
        "completed_objectives": [],
        "discovered_alternates": [],
        "sequence_broken": False,
        "heat_delta": 0,
        "currency_delta": 0,
        "directives": [],
        "needs_custom_judge": False,
        "auto_complete_in_field": False,
        "requested_turn_in_disposition": "",
        "turn_in_quest_id": "",
    }


def _obj_id(obj: Mapping[str, Any]) -> str:
    return str(obj.get("obj_id") or obj.get("objective_id") or "").strip()


def _extract_action_text(action: Mapping[str, Any]) -> str:
    return str(
        action.get("label")
        or action.get("action")
        or action.get("text")
        or action.get("custom_action_text")
        or ""
    ).strip()


def is_confrontational_action(action: Mapping[str, Any] | None) -> bool:
    """Return True when an action expresses hostile, accusatory, or confrontational intent."""
    if not isinstance(action, Mapping):
        return False
    if action.get("is_climax_action") or action.get("rush_climax") or int(action.get("stage_index") or 0) == 99:
        return True
    intent = str(action.get("intent") or "").strip().lower()
    if intent in _CONFRONT_INTENTS:
        return True
    sub_intent = str(action.get("sub_intent") or "").strip().lower()
    if sub_intent in _CONFRONT_SUB_INTENTS:
        return True
    qra = str(action.get("quest_resolution_action") or "").strip().lower()
    if qra in ("accuse_private", "accuse_formal"):
        return True
    text = _extract_action_text(action)
    return bool(text and _CONFRONT_WORD_RE.search(text))


def is_private_or_restricted_climax_node(
    node: Mapping[str, Any] | None,
    *,
    node_id: str = "",
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
    climax_spec: Mapping[str, Any] | None = None,
) -> bool:
    """Return True for private/restricted climax spaces; False for open public venues."""
    cs = climax_spec if isinstance(climax_spec, Mapping) else {}
    sg = cs.get("situation_graph") if isinstance(cs.get("situation_graph"), Mapping) else {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}

    if climax_sg.get("is_public_venue") is True:
        return False
    if climax_sg.get("is_private_node") is True:
        return True

    eff_node: Mapping[str, Any] | None = node if isinstance(node, Mapping) else None
    eff_nid = str(node_id or (eff_node or {}).get("node_id") or climax_sg.get("node_id") or cs.get("node_id") or "").strip()
    if eff_node is None and eff_nid and isinstance(nodes_by_id, Mapping):
        eff_node = nodes_by_id.get(eff_nid)

    if isinstance(eff_node, Mapping):
        # Walk node and ancestors for inherited private/restricted tier
        cur: Mapping[str, Any] | None = eff_node
        seen: set[str] = set()
        while isinstance(cur, Mapping):
            cid = str(cur.get("node_id") or "").strip()
            if cid:
                if cid in seen:
                    break
                seen.add(cid)
            tier = str(cur.get("access_tier") or "").strip().lower()
            if tier in ("private", "restricted"):
                return True
            st = parse_node_state(cur)
            if st.get("is_private") is True or st.get("is_restricted") is True or st.get("is_hidden") is True:
                return True
            if st.get("is_player_residence") is True or st.get("is_climax_sanctum") is True:
                return True
            pid = str(cur.get("parent_id") or "").strip()
            cur = nodes_by_id.get(pid) if (pid and isinstance(nodes_by_id, Mapping)) else None

        root_state = parse_node_state(eff_node)
        if root_state.get("is_public") is True:
            return False
        vprof = str(root_state.get("venue_profile") or "").strip().lower()
        if vprof in _PUBLIC_VENUE_PROFILES:
            return False
        if str(eff_node.get("access_tier") or "").strip().lower() == "open":
            return False

    # Fallback when node row is absent or untagged
    hint = f"{eff_nid} {str((eff_node or {}).get('name') or '')} {str(cs.get('location') or '')}".lower()
    if any(kw in hint for kw in _PRIVATE_CLIMAX_KEYWORDS):
        return True
    if any(kw in hint for kw in _PUBLIC_VENUE_KEYWORDS):
        return False
    return False


def _alias_set(*values: Any) -> set[str]:
    out: set[str] = set()
    for val in values:
        if isinstance(val, Mapping):
            out.update(npc_aliases(val))
            for key in ("npc_id", "npc_key", "name", "id"):
                s = str(val.get(key) or "").strip()
                if s:
                    out.add(s.lower())
                    slug = slugify_key(s)
                    if slug:
                        out.add(slug)
        else:
            s = str(val or "").strip()
            if s:
                out.add(s.lower())
                slug = slugify_key(s)
                if slug:
                    out.add(slug)
    out.discard("")
    return out


def _index_npc_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        rdict = dict(row)
        for key in _alias_set(rdict):
            indexed.setdefault(key, rdict)
    return indexed


def _npc_in_scene(
    target_aliases: set[str],
    present_npcs: Sequence[Mapping[str, Any]],
    dialogue_partners: Sequence[str],
) -> bool:
    if not target_aliases:
        return False
    for p in present_npcs or ():
        if isinstance(p, Mapping) and (_alias_set(p) & target_aliases):
            return True
    for dp in dialogue_partners or ():
        if _alias_set(dp) & target_aliases:
            return True
    return False


def _location_matches(
    session_id: int,
    current_node_id: str,
    current_location: str,
    target_node_id: str,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    t_nid = str(target_node_id or "").strip()
    if not t_nid:
        return False
    c_nid = str(current_node_id or "").strip()
    if c_nid and c_nid == t_nid:
        return True
    t_node = nodes_by_id.get(t_nid)
    t_name = str((t_node or {}).get("name") or "").strip()
    if current_location and t_name:
        return bool(
            check_location_matches_waypoint(
                current_location,
                t_name,
                session_id=session_id,
                current_node_id=c_nid or None,
                target_node_id=t_nid,
            )
        )
    if session_id and current_location:
        return bool(
            check_location_matches_waypoint(
                current_location,
                "",
                session_id=session_id,
                current_node_id=c_nid or None,
                target_node_id=t_nid,
            )
        )
    return False


def _expand_aliases(
    target_aliases: set[str],
    roster_by_key: Mapping[str, Mapping[str, Any]],
    present_npcs: Sequence[Mapping[str, Any]],
) -> set[str]:
    expanded = set(target_aliases)
    for k in list(target_aliases):
        row = roster_by_key.get(k)
        if row:
            expanded.update(_alias_set(row))
    for p in present_npcs or ():
        if isinstance(p, Mapping):
            pa = _alias_set(p)
            if pa & expanded:
                expanded.update(pa)
    return expanded


def _resolve_contact_affinity(
    target_aliases: set[str],
    contacts_rows: Sequence[Mapping[str, Any]],
    present_npcs: Sequence[Mapping[str, Any]],
    acting_char_id: int,
) -> int:
    best_score: int | None = None
    best_priority = 99
    for row in contacts_rows or ():
        if not isinstance(row, Mapping):
            continue
        if not (_alias_set(row) & target_aliases):
            continue
        row_cid = int(row.get("character_id") or 0)
        if acting_char_id and row_cid == acting_char_id:
            prio = 0
        elif row_cid == 0:
            prio = 1
        else:
            continue
        score = int(row.get("relationship_score") if row.get("relationship_score") is not None else (row.get("affinity") or 0))
        if prio < best_priority or (prio == best_priority and (best_score is None or score > best_score)):
            best_priority = prio
            best_score = score
    if best_score is not None:
        return best_score
    for p in present_npcs or ():
        if isinstance(p, Mapping) and (_alias_set(p) & target_aliases):
            for key in ("relationship_score", "affinity", "score"):
                if p.get(key) is not None:
                    return int(p.get(key) or 0)
    return 0


def _check_faction_authority(
    alt: Mapping[str, Any],
    sg: Mapping[str, Any],
    user_factions: Sequence[Mapping[str, Any]],
) -> bool:
    req_fid = str(alt.get("required_faction_id") or "").strip().lower()
    sg_fid = str(sg.get("faction_id") or "").strip().lower()
    for fac in user_factions or ():
        if not isinstance(fac, Mapping):
            continue
        fid = str(fac.get("faction_id") or fac.get("id") or "").strip().lower()
        is_member = bool(fac.get("is_member"))
        rank = int(fac.get("rank") or fac.get("member_rank") or 0)
        standing = int(fac.get("standing") or fac.get("reputation") or 0)
        has_clout = is_member or rank >= 1 or standing >= 10
        if not has_clout:
            continue
        if req_fid:
            if fid == req_fid:
                return True
        elif sg_fid:
            if fid == sg_fid:
                return True
        else:
            return True
    return False


def _item_matches_tag(item: Mapping[str, Any], req_tag: str) -> bool:
    norm_req = slugify_key(req_tag)
    if not norm_req:
        return True
    raw_tags: list[Any] = []
    for k in ("tags", "item_tags"):
        val = item.get(k)
        if isinstance(val, (list, tuple, set)):
            raw_tags.extend(val)
        elif isinstance(val, str) and val.strip():
            raw_tags.extend(val.split(","))
    for k in ("tag", "item_tag", "item_key", "category", "name", "id", "spell_id"):
        if item.get(k):
            raw_tags.append(item.get(k))
    for tok in raw_tags:
        tok_s = slugify_key(str(tok or ""))
        if tok_s and (tok_s == norm_req or norm_req in tok_s):
            return True
    return False


def _has_matching_epistemic_secret(
    epistemic_events: Sequence[Mapping[str, Any]],
    target_aliases: set[str],
) -> bool:
    for ev in epistemic_events or ():
        if not isinstance(ev, Mapping):
            continue
        ev_aliases = _alias_set(
            ev.get("target_npc_id"),
            ev.get("npc_id"),
            ev.get("subject_actor_key"),
            ev.get("npc_name"),
            ev.get("culprit_actor_key"),
        )
        cat = str(ev.get("category") or ev.get("kind") or "").strip().lower()
        if not target_aliases or (ev_aliases & target_aliases):
            if not cat or any(tok in cat for tok in ("secret", "leverage", "blackmail", "confession", "slot_secret")):
                return True
    return False


def _has_matching_commitment(
    active_commitments: Sequence[Mapping[str, Any]],
    target_aliases: set[str],
) -> bool:
    for cm in active_commitments or ():
        if not isinstance(cm, Mapping):
            continue
        cm_aliases = _alias_set(
            cm.get("npc_id"),
            cm.get("target_npc_id"),
            cm.get("npc_name"),
            cm.get("counterparty_key"),
            cm.get("title"),
        )
        if target_aliases and (cm_aliases & target_aliases):
            return True
    return False


def _record_anchor_clue(
    session_id: int,
    quest_id: str,
    anc: Mapping[str, Any],
    *,
    chapter: int,
    conn: Any = None,
) -> int:
    if session_id <= 0:
        return 0
    lead_text = str(anc.get("reveal_fact") or anc.get("label") or "").strip()
    if not lead_text:
        return 0
    raw_ft = str(anc.get("fact_type") or "physical").strip().lower()
    cat_map = {
        "testimony": "testimonial",
        "secret": "testimonial",
        "rumor": "testimonial",
        "record": "document",
        "physical": "physical",
        "access": "physical",
        "bypass": "physical",
    }
    try:
        return int(
            db.add_session_clue(
                session_id=session_id,
                title=str(anc.get("label") or lead_text)[:60],
                lead_text=lead_text,
                category=cat_map.get(raw_ft, "physical"),
                source_location=str(anc.get("node_id") or ""),
                linked_npc=str(anc.get("npc_name") or anc.get("npc_id") or ""),
                quest_id=quest_id,
                chapter=max(1, int(chapter or 1)),
                is_verified=0,
                conn=conn,
            )
            or 0
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        log.warning("add_session_clue failed in situation_evaluator: %s", exc)
        return 0


def _recompute_unknowns_and_climax(
    sg: dict[str, Any],
    climax: dict[str, Any],
    *,
    resolved_unknown_ids: set[str],
    resolved_by: str,
) -> tuple[bool, bool, list[str]]:
    """Update unknowns, objective readiness, and climax unlock flags. Return (mutated, climax_unlocked, unlocked_obj_ids)."""
    mutated = False
    unlocked_obj_ids: list[str] = []
    unknowns = [dict(u) for u in (sg.get("unknowns") or []) if isinstance(u, Mapping)]
    resolved_truth_by_id: dict[str, Mapping[str, Any]] = {}
    for unk in unknowns:
        uid = str(unk.get("unknown_id") or "").strip()
        if uid and uid in resolved_unknown_ids and not unk.get("resolved"):
            unk["resolved"] = True
            unk["resolved_by"] = resolved_by
            mutated = True
        if uid and unk.get("resolved") and isinstance(unk.get("truth_value"), Mapping):
            resolved_truth_by_id[uid] = unk["truth_value"]
    sg["unknowns"] = unknowns

    resolved_ids_all = {
        str(u.get("unknown_id") or "").strip()
        for u in unknowns
        if u.get("resolved") and str(u.get("unknown_id") or "").strip()
    }
    unresolved_kinds = {
        str(u.get("kind") or "").strip().lower()
        for u in unknowns
        if not u.get("resolved")
    }
    climax_sg = dict(sg.get("climax") or {})
    if unknowns:
        loc_known_now = not bool({"unknown_location", "locked_access"} & unresolved_kinds)
        culp_known_now = "unknown_identity" not in unresolved_kinds
        if loc_known_now and not climax_sg.get("is_location_known"):
            climax_sg["is_location_known"] = True
            mutated = True
        if culp_known_now and not climax_sg.get("is_culprit_known"):
            climax_sg["is_culprit_known"] = True
            mutated = True

    climax_unlocked = bool(climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known"))
    if climax_unlocked and not climax.get("is_unlocked"):
        climax["is_unlocked"] = True
        climax["gate_type"] = "open"
        climax["gate_mode"] = "open"
        mutated = True

    climax_obj_id = str(climax_sg.get("objective_id") or "").strip()
    objs = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
    for obj in objs:
        oid = _obj_id(obj)
        if str(obj.get("status") or "").lower() not in ("hidden", "locked"):
            continue
        if climax_obj_id and oid == climax_obj_id:
            if climax_unlocked:
                obj["status"] = "active"
                obj["target_node_id"] = str(climax_sg.get("node_id") or climax.get("node_id") or "")
                obj["target_npc_id"] = str(climax_sg.get("culprit_npc_id") or "")
                unlocked_obj_ids.append(oid)
                mutated = True
            continue
        req_unks = [str(x).strip() for x in (obj.get("requires_unknown_ids") or ()) if str(x or "").strip()]
        if req_unks and all(uid in resolved_ids_all for uid in req_unks):
            obj["status"] = "active"
            for uid in req_unks:
                tv = resolved_truth_by_id.get(uid) or {}
                if not obj.get("target_node_id") and tv.get("node_id"):
                    obj["target_node_id"] = str(tv["node_id"])
                if not obj.get("target_npc_id") and tv.get("npc_id"):
                    obj["target_npc_id"] = str(tv["npc_id"])
            unlocked_obj_ids.append(oid)
            mutated = True
    sg["objectives"] = objs

    sg["climax"] = climax_sg
    return mutated, climax_unlocked, unlocked_obj_ids


def _record_claimed_anchor_clue_tx(
    sid: int,
    dossier: Mapping[str, Any],
    anchor: Mapping[str, Any],
    *,
    conn: Any,
) -> dict[str, Any]:
    quest_id = str(dossier.get("quest_id") or "").strip()
    sess = (db.get_session_meta(sid) or {}) if sid > 0 else {}
    eff_turn = int(db.get_effective_session_turn(sid, sess=sess, conn=conn)) if sid > 0 else 0
    chapter = max(
        1,
        int(
            sess.get("current_chapter")
            or sess.get("chapter")
            or (dossier.get("climax_spec") or {}).get("chapter")
            or 1
        ),
    )

    prev_climax = copy.deepcopy(dict(dossier.get("climax_spec") or {}))
    climax = copy.deepcopy(prev_climax)
    sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))

    anc = dict(anchor)
    via = str(anc.get("claimed_via") or "anchor_claim").strip() or "anchor_claim"
    anc["status"] = "claimed"
    anc["touched"] = True
    anc["claimed_via"] = via

    clue_id = _record_anchor_clue(sid, quest_id, anc, chapter=chapter, conn=conn)
    if clue_id:
        anc["clue_id"] = clue_id

    anc_id = str(anc.get("anchor_id") or "").strip()
    anchors = [dict(a) for a in (sg.get("anchors") or []) if isinstance(a, Mapping)]
    matched_idx = next(
        (i for i, a in enumerate(anchors) if anc_id and str(a.get("anchor_id") or "").strip() == anc_id),
        None,
    )
    if matched_idx is not None:
        anchors[matched_idx] = anc
    else:
        anchors.append(anc)
    sg["anchors"] = anchors

    disc_alts: list[dict[str, Any]] = []
    alt_ids_to_reveal = {str(x) for x in (anc.get("discovers_alternate_ids") or ()) if str(x or "").strip()}
    if alt_ids_to_reveal:
        alts = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
        for idx_a, alt in enumerate(alts):
            if str(alt.get("alt_id") or "") in alt_ids_to_reveal and not alt.get("is_discovered"):
                alt["is_discovered"] = True
                alt["discovered_via"] = anc_id or via
                alts[idx_a] = alt
                disc_alts.append(dict(alt))
        sg["alternates"] = alts

    resolved_unknown_ids: list[str] = []
    unlocked_objs: list[str] = []
    climax_unlocked = False
    rev_unk_id = str(anc.get("reveals_unknown_id") or anc.get("unknown_id") or "").strip()
    if rev_unk_id:
        resolved_unknown_ids.append(rev_unk_id)
        _, climax_unlocked, unlocked_objs = _recompute_unknowns_and_climax(
            sg,
            climax,
            resolved_unknown_ids={rev_unk_id},
            resolved_by=anc_id or via,
        )
    else:
        climax_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        climax_unlocked = bool(climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known"))

    completed_objs: list[str] = []
    climax_sg_cur = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
    climax_obj_id = str(climax_sg_cur.get("objective_id") or "").strip()
    has_undefeated_boss = bool(climax.get("boss_sheet") and not climax.get("boss_defeated"))
    resolved_truth_by_id: dict[str, Mapping[str, Any]] = {
        str(u.get("unknown_id") or "").strip(): u["truth_value"]
        for u in (sg.get("unknowns") or ())
        if isinstance(u, Mapping)
        and u.get("resolved")
        and str(u.get("unknown_id") or "").strip()
        and isinstance(u.get("truth_value"), Mapping)
    }
    parent_oid = str(anc.get("objective_id") or "").strip()
    if parent_oid:
        objs = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
        for idx_o, obj in enumerate(objs):
            if _obj_id(obj) != parent_oid:
                continue
            if str(obj.get("status") or "active").lower() in _FINISHED_OBJ_STATUSES:
                continue
            if parent_oid == climax_obj_id or (has_undefeated_boss and climax_obj_id and parent_oid == climax_obj_id):
                res_unk_ids = [
                    str(u_id).strip()
                    for u_id in (obj.get("resolves_unknown_ids") or ())
                    if str(u_id or "").strip()
                ]
                for u_id in (*res_unk_ids, *resolved_unknown_ids):
                    tv = resolved_truth_by_id.get(u_id)
                    if not tv:
                        continue
                    if tv.get("node_id") and not obj.get("target_node_id") and climax_sg_cur.get("is_location_known"):
                        obj["target_node_id"] = str(tv["node_id"])
                    if tv.get("npc_id") and not obj.get("target_npc_id") and climax_sg_cur.get("is_culprit_known"):
                        obj["target_npc_id"] = str(tv["npc_id"])
                if climax_sg_cur.get("is_location_known") and not obj.get("target_node_id"):
                    obj["target_node_id"] = str(climax_sg_cur.get("node_id") or climax.get("node_id") or "")
                if climax_sg_cur.get("is_culprit_known") and not obj.get("target_npc_id"):
                    obj["target_npc_id"] = str(climax_sg_cur.get("culprit_npc_id") or "")
                obj["touched"] = True
                objs[idx_o] = obj
                continue
            obj["status"] = "completed"
            obj["touched"] = True
            objs[idx_o] = obj
            completed_objs.append(parent_oid)
        sg["objectives"] = objs

    climax["situation_graph"] = sg
    saved_dos: dict[str, Any] | None = None
    if sid > 0 and quest_id:
        saved_dos = _persist_dossier_and_sync(
            sid,
            quest_id,
            dossier,
            prev_climax=prev_climax,
            climax=climax,
            engaged=True,
            turn_number=eff_turn,
            conn=conn,
        )

    return {
        "clue_id": clue_id,
        "is_verified": 0,
        "anchor": anc,
        "resolved_unknown_ids": resolved_unknown_ids,
        "unlocked_objectives": unlocked_objs,
        "climax_unlocked": climax_unlocked,
        "discovered_alternates": disc_alts,
        "completed_objectives": completed_objs,
        "updated_climax_spec": climax,
        "dossier": saved_dos,
    }


def record_claimed_anchor_clue(
    session_id: int,
    dossier: Mapping[str, Any],
    anchor: Mapping[str, Any],
    *,
    conn: Any = None,
) -> dict[str, Any]:
    """Persist an unverified (`is_verified = 0`) anchor clue and auto-connect linked graph state.

    Marks the anchor claimed, resolves its linked `unknown_id`, unlocks newly known
    climax/objectives, sets `is_discovered = True` on linked `discovers_alternate_ids`,
    and completes the parent objective. Honors `conn` and rollback savepoints.
    """
    sid = int(session_id or 0)
    if not _is_v2_dossier(dossier) or not isinstance(anchor, Mapping):
        return {
            "clue_id": 0,
            "is_verified": 0,
            "anchor": dict(anchor) if isinstance(anchor, Mapping) else {},
            "resolved_unknown_ids": [],
            "unlocked_objectives": [],
            "climax_unlocked": False,
            "discovered_alternates": [],
            "completed_objectives": [],
            "updated_climax_spec": copy.deepcopy(dict((dossier or {}).get("climax_spec") or {})),
            "dossier": dict(dossier) if isinstance(dossier, Mapping) else None,
        }

    if conn is None and sid > 0:
        if db.is_in_uow():
            with db.get_conn() as active_conn:
                return _record_claimed_anchor_clue_tx(sid, dossier, anchor, conn=active_conn)
        with db.UnitOfWork() as uow_conn:
            return _record_claimed_anchor_clue_tx(sid, dossier, anchor, conn=uow_conn)

    return _record_claimed_anchor_clue_tx(sid, dossier, anchor, conn=conn)


def _ensure_direct_client_turn_in(
    *,
    quest_id: str,
    quest_row: Mapping[str, Any],
    dossier: Mapping[str, Any],
    sg: dict[str, Any],
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> tuple[bool, list[dict[str, Any]]]:
    """Activate `"Return to [Client] · [Location]"` and attach Option-B twist/MacGuffin alternates."""
    mutated = False
    new_alts_added: list[dict[str, Any]] = []
    objectives = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
    alternates = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]

    cb = dossier.get("cast_bindings") if isinstance(dossier.get("cast_bindings"), Mapping) else {}
    cb_client = cb.get("client") if isinstance(cb.get("client"), Mapping) else {}
    client_name = str(
        quest_row.get("client_npc")
        or cb_client.get("name")
        or sg.get("client_name")
        or "the client"
    ).strip()
    raw_client_loc = str(quest_row.get("client_location") or cb_client.get("location") or "").strip()
    client_node_id = str(cb_client.get("node_id") or sg.get("client_node_id") or "").strip()
    if not raw_client_loc and client_node_id and client_node_id in nodes_by_id:
        raw_client_loc = str(nodes_by_id[client_node_id].get("name") or "").strip()
    if client_node_id and client_node_id in nodes_by_id and nodes_by_id[client_node_id].get("name"):
        client_loc_short = str(nodes_by_id[client_node_id]["name"]).strip()
    else:
        client_loc_short = raw_client_loc.split("➔")[-1].strip() if raw_client_loc else ""
    turn_in_label = f"Return to {client_name} · {client_loc_short}" if client_loc_short else f"Return to {client_name}"

    turn_in_obj_id = f"{quest_id}-OBJ-TURNIN"
    ti_idx = next((i for i, o in enumerate(objectives) if str(o.get("kind") or "").lower() == "turn_in"), None)
    if ti_idx is None:
        ti_obj: dict[str, Any] = {
            "obj_id": turn_in_obj_id,
            "objective_id": turn_in_obj_id,
            "label": turn_in_label,
            "kind": "turn_in",
            "status": "active",
            "superseded_by": "",
            "touched": True,
            "resolves_unknown_ids": [],
            "requires_unknown_ids": [],
            "target_node_id": client_node_id,
            "zone_id": str(sg.get("zone_id") or ""),
            "target_npc_id": str(cb_client.get("npc_id") or ""),
            "lead_ids": [],
            "alternate_ids": [],
        }
        objectives.append(ti_obj)
        ti_idx = len(objectives) - 1
        mutated = True
    else:
        ti_obj = dict(objectives[ti_idx])
        turn_in_obj_id = _obj_id(ti_obj) or turn_in_obj_id
        if str(ti_obj.get("status") or "").lower() in ("hidden", "locked", ""):
            ti_obj["status"] = "active"
            ti_obj["touched"] = True
            mutated = True
        if ti_obj.get("label") != turn_in_label:
            ti_obj["label"] = turn_in_label
            mutated = True
        objectives[ti_idx] = ti_obj

    existing_methods_for_ti = {
        str(a.get("method") or "").strip().lower()
        for a in alternates
        if str(a.get("target_objective_id") or "") == turn_in_obj_id
    }
    ti_alt_ids = [str(x) for x in (ti_obj.get("alternate_ids") or ()) if str(x or "").strip()]

    def _attach_opt_b(method: str, label: str) -> None:
        nonlocal mutated
        if method in existing_methods_for_ti:
            return
        alt_id = f"{quest_id}-ALT-TI-{method.upper()}"
        alt_obj = {
            "alt_id": alt_id,
            "tier": "strategic",
            "target_objective_id": turn_in_obj_id,
            "method": method,
            "label": label,
            "is_discovered": True,
            "discovered_via": "field_completion",
            "status": "active",
            "touched": True,
            "bypasses_objective_ids": [],
            "target_node_id": client_node_id,
            "target_npc_id": str(cb_client.get("npc_id") or ""),
            "cost_currency": 0,
            "required_item_tag": "",
            "required_faction_id": "",
            "min_affinity": None,
            "heat_delta": 0,
        }
        alternates.append(alt_obj)
        existing_methods_for_ti.add(method)
        if alt_id not in ti_alt_ids:
            ti_alt_ids.append(alt_id)
        new_alts_added.append(dict(alt_obj))
        mutated = True

    twist = dossier.get("twist_spec") if isinstance(dossier.get("twist_spec"), Mapping) else {}
    if twist.get("has_twist") and twist.get("is_discovered"):
        ally_name = str(twist.get("ally_npc") or "the other side").strip()
        if twist.get("side_switch_available", True):
            _attach_opt_b("side_switch", f"Side with {ally_name} instead")
        if twist.get("blackmail_available", True):
            _attach_opt_b("blackmail_client", f"Blackmail {client_name} with the uncovered truth")

    t_item = dossier.get("tangible_item") if isinstance(dossier.get("tangible_item"), Mapping) else {}
    item_disp = str(t_item.get("disposition") or "unclaimed").strip().lower()
    if t_item.get("has_item") and item_disp in ("acquired", "carried", "held"):
        item_name = str(t_item.get("name") or "the artifact").strip()
        _attach_opt_b("keep", f"Keep {item_name} for yourself")
        _attach_opt_b("fence", f"Fence {item_name} on the black market")
        _attach_opt_b("destroy", f"Destroy {item_name}")

    ti_obj["alternate_ids"] = ti_alt_ids
    objectives[ti_idx] = ti_obj
    sg["objectives"] = objectives
    sg["alternates"] = alternates
    return mutated, new_alts_added


def _text_mentions_alias(text_low: str, aliases: set[str]) -> bool:
    if not text_low or not aliases:
        return False
    for tok in aliases:
        if len(tok) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", text_low):
            return True
    return False


def trigger_organic_sequence_break(
    sg: dict[str, Any],
    climax: dict[str, Any],
    *,
    climax_node_id: str,
    culprit_npc_id: str,
    twist_spec: dict[str, Any] | None = None,
    via: str = "sequence_break",
) -> tuple[bool, list[str]]:
    """Reveal hidden truth, supersede skipped prep objectives, and apply ZERO +4 DC penalty."""
    climax_sg = dict(sg.get("climax") or {})
    climax_obj_id = str(climax_sg.get("objective_id") or "").strip()
    mutated = False
    superseded_ids: list[str] = []

    if not climax_sg.get("sequence_broken"):
        climax_sg["sequence_broken"] = True
        mutated = True
    if not climax_sg.get("is_location_known"):
        climax_sg["is_location_known"] = True
        mutated = True
    if not climax_sg.get("is_culprit_known"):
        climax_sg["is_culprit_known"] = True
        mutated = True
    if not climax.get("is_unlocked"):
        climax["is_unlocked"] = True
        climax["gate_type"] = "open"
        climax["gate_mode"] = "open"
        mutated = True
    climax.pop("rush_dc_penalty", None)
    climax.pop("alert_dc_bonus", None)

    unknowns = [dict(u) for u in (sg.get("unknowns") or []) if isinstance(u, Mapping)]
    for unk in unknowns:
        if not unk.get("resolved"):
            unk["resolved"] = True
            unk["resolved_by"] = via
            mutated = True
    sg["unknowns"] = unknowns

    objectives = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
    for idx_o, obj in enumerate(objectives):
        oid = _obj_id(obj)
        stat = str(obj.get("status") or "active").strip().lower()
        kind = str(obj.get("kind") or "").strip().lower()
        if oid == climax_obj_id:
            if stat in ("hidden", "locked", ""):
                obj["status"] = "active"
                mutated = True
            if climax_node_id and not obj.get("target_node_id"):
                obj["target_node_id"] = climax_node_id
                mutated = True
            if culprit_npc_id and not obj.get("target_npc_id"):
                obj["target_npc_id"] = culprit_npc_id
                mutated = True
        elif kind != "turn_in" and stat in ("active", "hidden", "open"):
            obj["status"] = "superseded"
            obj["superseded_by"] = climax_obj_id
            obj["touched"] = True
            superseded_ids.append(oid)
            mutated = True
        objectives[idx_o] = obj

    if isinstance(twist_spec, dict) and twist_spec.get("has_twist") and not twist_spec.get("is_discovered"):
        if str(twist_spec.get("twist_type") or "").strip().lower() == "client_culprit":
            twist_spec["is_discovered"] = True
            mutated = True

    sg["objectives"] = objectives
    sg["climax"] = climax_sg
    return mutated, superseded_ids


def _persist_dossier_and_sync(
    session_id: int,
    quest_id: str,
    dossier: Mapping[str, Any],
    *,
    prev_climax: Mapping[str, Any],
    climax: dict[str, Any],
    prev_twist: Mapping[str, Any] | None = None,
    twist: dict[str, Any] | None = None,
    engaged: bool = False,
    turn_number: int = 0,
    conn: Any = None,
) -> dict[str, Any] | None:
    events = _merge_state_event(dossier.get("state_events"), turn_number, "climax_spec", prev_climax, climax)
    upsert_kw: dict[str, Any] = {
        "climax_spec": climax,
        "state_events": events,
        "turn_number": turn_number,
        "conn": conn,
    }
    if engaged:
        upsert_kw["engaged_flag"] = 1
    if prev_twist is not None and twist is not None and twist != prev_twist:
        upsert_kw["twist_spec"] = twist
    saved = db.upsert_quest_dossier(session_id, quest_id, **upsert_kw)
    if saved:
        try:
            db.sync_quest_projection_from_dossier(session_id, quest_id, dossier=saved, conn=conn)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as exc:
            log.warning("sync_quest_projection_from_dossier failed for %s: %s", quest_id, exc)
    return saved


def evaluate_situation_turn(
    session_id: int,
    dossier: Mapping[str, Any],
    *,
    action: Mapping[str, Any],
    current_node_id: str,
    current_location: str,
    present_npcs: Sequence[Mapping[str, Any]],
    dialogue_partners: Sequence[str],
    acting_user_id: int,
    is_success: bool,
    check_tier: str,
    stealth_alert_stage: str = "",
    active_commitments: Sequence[Mapping[str, Any]] = (),
    epistemic_events: Sequence[Mapping[str, Any]] = (),
    inventory_items: Sequence[Mapping[str, Any]] = (),
    user_factions: Sequence[Mapping[str, Any]] = (),
    codex_recognized: bool = False,
) -> dict[str, Any]:
    """Deterministically evaluate one turn against a Truth Graph v2 quest dossier."""
    if not _is_v2_dossier(dossier):
        return _noop_result(dossier.get("climax_spec") if isinstance(dossier, Mapping) else {})

    prev_climax = copy.deepcopy(dict(dossier.get("climax_spec") or {}))
    climax = copy.deepcopy(prev_climax)
    sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))
    if str(sg.get("status") or "active").strip().lower() in _TERMINAL_STATUSES:
        return _noop_result(prev_climax)

    sid = int(session_id or 0)
    quest_id = str(dossier.get("quest_id") or "").strip()
    sess = db.get_session_meta(sid) or {} if sid > 0 else {}
    quest_row = db.get_quest_by_id(sid, quest_id) or {} if (sid > 0 and quest_id) else {}
    eff_turn = int(db.get_effective_session_turn(sid, sess=sess)) if sid > 0 else 0
    cur_day = max(1, int(sess.get("current_day") or 1))
    cur_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 600)
    cur_ch = max(1, int(sess.get("current_chapter") or sess.get("chapter") or 1))

    world_nodes = (db.get_session_world_nodes(sid) or []) if sid > 0 else []
    nodes_by_id: dict[str, Mapping[str, Any]] = {
        str(n.get("node_id") or "").strip(): n
        for n in world_nodes
        if isinstance(n, Mapping) and n.get("node_id")
    }
    roster_rows = (db.get_world_roster(sid, include_legacy_rosters=True) or []) if sid > 0 else []
    contacts_rows = (db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or []) if sid > 0 else []
    roster_by_key = _index_npc_rows(roster_rows)
    contacts_by_key = _index_npc_rows(contacts_rows)
    acting_char = (db.get_character(int(acting_user_id), session_id=sid) or {}) if (sid > 0 and acting_user_id) else {}
    acting_char_id = int(acting_char.get("id") or 0)

    eff_action = action if isinstance(action, Mapping) else {}
    action_text = _extract_action_text(eff_action)
    action_low = action_text.lower()
    action_quest_id = str(eff_action.get("quest_id") or "").strip()
    action_alt_id = str(eff_action.get("alt_id") or "").strip()
    action_anchor_id = str(eff_action.get("anchor_id") or "").strip()
    action_method = str(eff_action.get("method") or eff_action.get("alternate_method") or "").strip().lower()
    action_intent = str(eff_action.get("intent") or "").strip().lower()
    action_approach = str(eff_action.get("approach") or "").strip().lower()
    is_climax_action = bool(
        eff_action.get("is_climax_action")
        or eff_action.get("rush_climax")
        or int(eff_action.get("stage_index") or 0) == 99
    )
    is_confront = is_confrontational_action(eff_action)
    is_stealth_stage_unaware = str(stealth_alert_stage or "").strip().upper() == "UNAWARE"
    is_stealth_detected = str(stealth_alert_stage or "").strip().upper() == "DETECTED"
    raw_disp = str(eff_action.get("disposition") or eff_action.get("quest_resolution_action") or "").strip().lower()
    explicit_disp = _DISP_MAP.get(raw_disp, "")
    targets_this_quest = bool(action_quest_id and action_quest_id == quest_id)
    targets_other_quest = bool(action_quest_id and action_quest_id != quest_id)

    climax_sg = dict(sg.get("climax") or {})
    climax_node_id = str(climax_sg.get("node_id") or climax.get("node_id") or "").strip()
    culprit_npc_id = str(climax_sg.get("culprit_npc_id") or "").strip()
    culprit_name = str(climax.get("true_culprit") or climax.get("target_npc") or "").strip()
    culprit_aliases = _alias_set(culprit_npc_id, culprit_name)
    climax_obj_id = str(climax_sg.get("objective_id") or "").strip()

    prev_twist = copy.deepcopy(dict(dossier.get("twist_spec") or {}))
    twist_mut = copy.deepcopy(prev_twist)

    claimed_anchors: list[dict[str, Any]] = []
    completed_objectives: list[str] = []
    discovered_alternates: list[dict[str, Any]] = []
    directives: list[str] = []
    sequence_broken = False
    mutated = False
    engaged_now = False
    currency_delta = 0
    requested_heat_delta = 0
    failure_heat_applied = False
    matched_any_rule = False
    should_call_turn_in_disp = ""

    # 1. Explicit Option-B Turn-In / Betrayal disposition
    if explicit_disp and (targets_this_quest or not targets_other_quest) and explicit_disp in _DISP_MAP.values():
        if raw_disp.startswith("turn_in_") or eff_action.get("disposition"):
            should_call_turn_in_disp = explicit_disp
            matched_any_rule = True

    # 2. Passive discovery checks (epistemic secrets, commitments, Codex recognition)
    alts_snapshot = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
    for idx_a, alt in enumerate(alts_snapshot):
        if str(alt.get("status") or "active").lower() not in ("active", "open"):
            continue
        if alt.get("is_discovered"):
            continue
        method = str(alt.get("method") or "").strip().lower()
        if method in _OPTION_B_TURN_IN_METHODS:
            continue
        t_aliases = _alias_set(alt.get("target_npc_id"))
        if method == "slot_secret_leverage" and epistemic_events and _has_matching_epistemic_secret(epistemic_events, t_aliases):
            alt["is_discovered"] = True
            alt["discovered_via"] = "epistemic_secret"
            alts_snapshot[idx_a] = alt
            discovered_alternates.append(dict(alt))
            mutated = True
        elif method == "commitment_lure" and active_commitments and _has_matching_commitment(active_commitments, t_aliases):
            alt["is_discovered"] = True
            alt["discovered_via"] = "commitment_scheduled"
            alts_snapshot[idx_a] = alt
            discovered_alternates.append(dict(alt))
            mutated = True
        elif method == "codex_rite" and codex_recognized:
            alt["is_discovered"] = True
            alt["discovered_via"] = "codex_recognition"
            alts_snapshot[idx_a] = alt
            discovered_alternates.append(dict(alt))
            mutated = True
    sg["alternates"] = alts_snapshot

    # 3. Organic Sequence-Breaking & Public-Venue `client_culprit` Safety Guard (Review Focus #2)
    in_climax_node = _location_matches(sid, current_node_id, current_location, climax_node_id, nodes_by_id)
    is_private_climax = is_private_or_restricted_climax_node(
        nodes_by_id.get(climax_node_id),
        node_id=climax_node_id,
        nodes_by_id=nodes_by_id,
        climax_spec=climax,
    )
    action_target_aliases = _alias_set(
        eff_action.get("target_npc"),
        eff_action.get("target_npc_id"),
        eff_action.get("combat_target"),
    )
    culprit_targeted = bool(
        (culprit_aliases and (action_target_aliases & culprit_aliases))
        or _text_mentions_alias(action_low, culprit_aliases)
        or (
            is_confront
            and _npc_in_scene(culprit_aliases, present_npcs, dialogue_partners)
            and (targets_this_quest or is_climax_action or not action_target_aliases)
        )
    )
    can_trigger_seq_break = bool(
        not targets_other_quest
        and (
            (in_climax_node and is_private_climax)
            or (culprit_targeted and is_confront)
        )
    )
    if can_trigger_seq_break:
        sb_mut, superseded = trigger_organic_sequence_break(
            sg,
            climax,
            climax_node_id=climax_node_id,
            culprit_npc_id=culprit_npc_id,
            twist_spec=twist_mut,
            via="confrontation" if (culprit_targeted and is_confront) else "room_entry",
        )
        if sb_mut:
            sequence_broken = True
            mutated = True
            engaged_now = True
            matched_any_rule = True
            if superseded:
                directives.append(
                    "Organic sequence-break: bypassed remaining leads and opened the confrontation directly."
                )
            else:
                directives.append("The confrontation is now live—no investigative detour required.")
        climax_sg = dict(sg.get("climax") or {})

    # 4. Multi-system Alternates Resolution
    if not targets_other_quest and not should_call_turn_in_disp:
        alts_work = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
        for idx_a, alt in enumerate(alts_work):
            if str(alt.get("status") or "active").strip().lower() not in ("active", "open"):
                continue
            alt_id = str(alt.get("alt_id") or "").strip()
            method = str(alt.get("method") or "").strip().lower()
            if method in _OPTION_B_TURN_IN_METHODS:
                continue
            t_nid = str(alt.get("target_node_id") or "").strip()
            t_aliases = _alias_set(alt.get("target_npc_id"))
            at_alt_node = _location_matches(sid, current_node_id, current_location, t_nid, nodes_by_id) if t_nid else False
            npc_present = _npc_in_scene(t_aliases, present_npcs, dialogue_partners) if t_aliases else False

            explicit_alt = bool((action_alt_id and action_alt_id == alt_id) or (action_method and action_method == method))
            if action_alt_id and action_alt_id != alt_id:
                continue

            matched_alt = False
            if method in ("bribe", "black_market"):
                if explicit_alt or ((at_alt_node or npc_present or targets_this_quest) and (action_approach in ("bribe", "pay", "black_market") or _BRIBE_WORD_RE.search(action_text))):
                    matched_alt = True
            elif method == "stealth_after_hours":
                is_st_act = bool(eff_action.get("is_stealth") or str(eff_action.get("stance") or "").lower() == "stealth" or action_intent == "stealth" or _STEALTH_WORD_RE.search(action_text))
                if explicit_alt or (at_alt_node and is_st_act):
                    if not is_stealth_stage_unaware:
                        if is_stealth_detected:
                            if not failure_heat_applied:
                                requested_heat_delta += 1
                                failure_heat_applied = True
                                directives.append("Spotted while infiltrating! Cover heat increased.")
                            matched_any_rule = True
                            break
                        continue
                    matched_alt = True
            elif method == "faction_authority":
                if explicit_alt or ((at_alt_node or targets_this_quest) and _AUTHORITY_WORD_RE.search(action_text)):
                    if _check_faction_authority(alt, sg, user_factions):
                        matched_alt = True
                    elif explicit_alt:
                        directives.append("You lack the faction standing to pull rank here.")
                        matched_any_rule = True
                        continue
            elif method == "social_favor":
                min_aff = int(alt.get("min_affinity") if alt.get("min_affinity") is not None else 20)
                if explicit_alt or ((npc_present or at_alt_node) and (action_intent in ("persuade", "favor") or _FAVOR_WORD_RE.search(action_text))):
                    favor_aliases = _expand_aliases(t_aliases, roster_by_key, present_npcs)
                    if _resolve_contact_affinity(favor_aliases, contacts_rows, present_npcs, acting_char_id) >= min_aff:
                        matched_alt = True
                    elif explicit_alt:
                        directives.append("That contact doesn't trust you enough yet to grant a favor.")
                        matched_any_rule = True
                        continue
            elif method == "slot_secret_leverage":
                if explicit_alt or (npc_present and alt.get("is_discovered") and _INVESTIGATE_WORD_RE.search(action_text)):
                    if alt.get("is_discovered") or _has_matching_epistemic_secret(epistemic_events, t_aliases):
                        matched_alt = True
                    elif explicit_alt:
                        directives.append("You don't yet hold leverage on this target.")
                        matched_any_rule = True
                        continue
            elif method == "item_or_spell":
                req_tag = str(alt.get("required_item_tag") or "").strip()
                is_item_act = bool(eff_action.get("is_item_action") or str(eff_action.get("stat") or "").upper() == "ITEM" or action_intent in ("item", "use_item", "spell", "cast"))
                if explicit_alt or (is_item_act and (at_alt_node or targets_this_quest)):
                    if any(isinstance(it, Mapping) and _item_matches_tag(it, req_tag) for it in (inventory_items or ())):
                        matched_alt = True
                    elif explicit_alt:
                        directives.append("You lack the required item or ward to use this shortcut.")
                        matched_any_rule = True
                        continue
            elif method == "codex_rite":
                if codex_recognized and (explicit_alt or targets_this_quest or at_alt_node):
                    matched_alt = True
            elif method == "phone_dm":
                if explicit_alt or action_intent in ("phone_dm", "dm", "text", "message"):
                    matched_alt = True
            elif method == "commitment_lure":
                if explicit_alt and _has_matching_commitment(active_commitments, t_aliases):
                    matched_alt = True
            elif method in ("conduit_bypass", "rival_deal"):
                if explicit_alt:
                    matched_alt = True

            if not matched_alt:
                continue

            matched_any_rule = True
            if not is_success:
                if not failure_heat_applied:
                    requested_heat_delta += 2 if str(check_tier or "").lower() == "critical_failure" else 1
                    failure_heat_applied = True
                    directives.append("The shortcut attempt slipped and drew opposition attention.")
                break

            if method in ("bribe", "black_market"):
                cost = max(0, int(alt.get("cost_currency") or eff_action.get("gold_cost") or 0))
                if cost > 0 and sid > 0 and acting_user_id:
                    cur_gold = int(acting_char.get("gold") or 0)
                    if cur_gold < cost:
                        directives.append(f"Insufficient funds to pay the bribe (requires {cost}).")
                        continue
                    db.apply_hp_mp_delta(int(acting_user_id), gold_delta=-cost, session_id=sid)
                    acting_char["gold"] = cur_gold - cost
                    currency_delta -= cost

            if not alt.get("is_discovered"):
                alt["is_discovered"] = True
                alt["discovered_via"] = "organic_action"
                discovered_alternates.append(dict(alt))
            alt["status"] = "completed"
            alt["touched"] = True
            alts_work[idx_a] = alt
            engaged_now = True
            mutated = True

            alt_heat_delta = int(alt.get("heat_delta") or 0)
            if alt_heat_delta != 0:
                requested_heat_delta += alt_heat_delta

            # Bypass any specified objectives
            bypass_ids = {str(x) for x in (alt.get("bypasses_objective_ids") or ()) if str(x or "").strip()}
            if bypass_ids:
                objs = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
                for idx_o, obj in enumerate(objs):
                    oid = _obj_id(obj)
                    if oid in bypass_ids and str(obj.get("status") or "").lower() not in _FINISHED_OBJ_STATUSES:
                        obj["status"] = "bypassed"
                        obj["touched"] = True
                        objs[idx_o] = obj
                        if oid not in completed_objectives:
                            completed_objectives.append(oid)
                sg["objectives"] = objs

            t_oid = str(alt.get("target_objective_id") or "").strip()
            if t_oid:
                objs = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
                for idx_o, obj in enumerate(objs):
                    if _obj_id(obj) != t_oid:
                        continue
                    res_unks = {str(u) for u in (obj.get("resolves_unknown_ids") or ()) if str(u or "").strip()}
                    if res_unks:
                        _recompute_unknowns_and_climax(sg, climax, resolved_unknown_ids=res_unks, resolved_by=alt_id)
                    if str(obj.get("status") or "").lower() not in _FINISHED_OBJ_STATUSES:
                        obj["status"] = "completed"
                        obj["touched"] = True
                        objs[idx_o] = obj
                        if t_oid not in completed_objectives:
                            completed_objectives.append(t_oid)
                sg["objectives"] = objs
            break
        sg["alternates"] = alts_work

    # 5. Anchor Claiming (including living-schedule turnover replacement & fallbacks)
    if not targets_other_quest and not should_call_turn_in_disp:
        anchors_work = [dict(a) for a in (sg.get("anchors") or []) if isinstance(a, Mapping)]
        for idx_anc, anc in enumerate(anchors_work):
            if str(anc.get("status") or "open").strip().lower() not in ("open", "active"):
                continue
            aid = str(anc.get("anchor_id") or "").strip()
            explicit_anc = bool(action_anchor_id and action_anchor_id == aid)
            if action_anchor_id and action_anchor_id != aid:
                continue

            at_anc_node = _location_matches(sid, current_node_id, current_location, str(anc.get("node_id") or ""), nodes_by_id)
            fact_type = str(anc.get("fact_type") or "physical").strip().lower()
            matched_anc = explicit_anc

            if not matched_anc and at_anc_node:
                if fact_type in ("testimony", "secret"):
                    avail = resolve_anchor_availability_and_fallbacks(
                        sid,
                        anc,
                        current_day=cur_day,
                        current_minute=cur_min,
                        nodes_by_id=nodes_by_id,
                        roster_by_key=roster_by_key,
                        contacts_by_key=contacts_by_key,
                    )
                    eff_aliases = _alias_set(avail.get("effective_npc_id"), avail.get("effective_npc_name"))
                    is_st_anc_act = bool(
                        eff_action.get("is_stealth")
                        or str(eff_action.get("stance") or "").lower() == "stealth"
                        or action_intent == "stealth"
                        or _STEALTH_WORD_RE.search(action_text)
                    )
                    if avail.get("status") in ("present", "turnover_replaced") and _npc_in_scene(eff_aliases, present_npcs, dialogue_partners):
                        matched_anc = bool(targets_this_quest or _INVESTIGATE_WORD_RE.search(action_text) or action_intent in ("ask", "investigate", "interrogate"))
                    elif avail.get("status") == "off_shift" and is_stealth_stage_unaware and (is_st_anc_act or targets_this_quest or _INVESTIGATE_WORD_RE.search(action_text)):
                        matched_anc = True
                    elif avail.get("status") == "workstation_trace" and (targets_this_quest or _INVESTIGATE_WORD_RE.search(action_text)):
                        matched_anc = True
                    elif avail.get("fallback_options"):
                        for fb_opt in avail["fallback_options"]:
                            if fb_opt.get("kind") in ("shift_partner", "pair_tie_lead"):
                                fb_aliases = _alias_set(fb_opt.get("npc_id"), fb_opt.get("npc_name"))
                                if _npc_in_scene(fb_aliases, present_npcs, dialogue_partners):
                                    matched_anc = True
                                    break
                elif fact_type in ("record", "physical", "access", "bypass"):
                    matched_anc = bool(targets_this_quest or _INVESTIGATE_WORD_RE.search(action_text) or action_intent in ("investigate", "search", "inspect", "examine"))
                elif fact_type == "rumor":
                    matched_anc = bool(targets_this_quest or _INVESTIGATE_WORD_RE.search(action_text) or action_intent in ("rumor", "investigate"))

            if not matched_anc:
                continue

            matched_any_rule = True
            if not is_success:
                if not failure_heat_applied:
                    requested_heat_delta += 2 if str(check_tier or "").lower() == "critical_failure" else 1
                    failure_heat_applied = True
                    directives.append("Your attempt at this lead fell short and raised opposition scrutiny.")
                break

            anc_to_claim = dict(anchors_work[idx_anc])
            anc_to_claim["claimed_via"] = "turn_action"
            climax_snap = copy.deepcopy(climax)
            climax_snap["situation_graph"] = copy.deepcopy(sg)
            working_dos = dict(dossier)
            working_dos["climax_spec"] = climax_snap
            rec_res = record_claimed_anchor_clue(sid, working_dos, anc_to_claim)
            climax = copy.deepcopy(rec_res["updated_climax_spec"])
            sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))
            if rec_res.get("dossier"):
                dossier = rec_res["dossier"]
                prev_climax = copy.deepcopy(climax)
            claimed_anchors.append(rec_res["anchor"])
            discovered_alternates.extend(rec_res["discovered_alternates"])
            for oid in rec_res["completed_objectives"]:
                if oid not in completed_objectives:
                    completed_objectives.append(oid)
            mutated = True
            engaged_now = True
            break

    # 6. Direct objective completion for anchorless objectives (e.g., bounty field work / climax resolution)
    if is_success and not targets_other_quest and not should_call_turn_in_disp:
        objs_work = [dict(o) for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
        anchors_by_obj: dict[str, list[Mapping[str, Any]]] = {}
        for anc in (sg.get("anchors") or []):
            if isinstance(anc, Mapping):
                anchors_by_obj.setdefault(str(anc.get("objective_id") or ""), []).append(anc)
        scen_eval = str(sess.get("scenario") or "fantasy")
        boss_blocks_climax = bool(
            climax.get("boss_sheet")
            and not climax.get("boss_defeated")
            and scenario_data.is_mechanic_enabled(scen_eval, "tactical_combat")
        )
        for idx_o, obj in enumerate(objs_work):
            oid = _obj_id(obj)
            if str(obj.get("status") or "active").lower() != "active":
                continue
            kind = str(obj.get("kind") or "").lower()
            if kind == "turn_in":
                continue
            is_climax_obj = bool(climax_obj_id and oid == climax_obj_id)
            if not is_climax_obj and anchors_by_obj.get(oid):
                continue
            t_nid = str(obj.get("target_node_id") or "").strip()
            at_obj_node = _location_matches(sid, current_node_id, current_location, t_nid, nodes_by_id) if t_nid else True
            if is_climax_obj and not (is_climax_action or (sequence_broken and is_confront)):
                continue
            if is_climax_obj and boss_blocks_climax:
                continue
            if at_obj_node and (targets_this_quest or is_climax_action):
                obj["status"] = "completed"
                obj["touched"] = True
                objs_work[idx_o] = obj
                if oid not in completed_objectives:
                    completed_objectives.append(oid)
                res_unks = {str(u) for u in (obj.get("resolves_unknown_ids") or ()) if str(u or "").strip()}
                if res_unks:
                    _recompute_unknowns_and_climax(sg, climax, resolved_unknown_ids=res_unks, resolved_by=oid)
                matched_any_rule = True
                mutated = True
                engaged_now = True
        sg["objectives"] = objs_work

    # 7. Concrete Failure Heat Routing (for targeted failures or DETECTED stealth)
    if not is_success and not failure_heat_applied and not matched_any_rule and not targets_other_quest:
        if targets_this_quest or is_climax_action or (is_stealth_detected and in_climax_node):
            requested_heat_delta += 2 if str(check_tier or "").lower() == "critical_failure" else 1
            failure_heat_applied = True
            directives.append("The failed attempt drew opposition attention.")

    # 8. Concrete Turn-In Objectives + Option-B Twists/MacGuffins OR `in_field` auto-completion
    is_story_quest = bool(quest_row.get("is_story_quest") or str(dossier.get("family_tier") or "").lower() in ("story", "main_story"))
    auto_complete_in_field = False
    if not should_call_turn_in_disp:
        all_objs = [o for o in (sg.get("objectives") or []) if isinstance(o, Mapping)]
        non_ti_objs = [o for o in all_objs if str(o.get("kind") or "").lower() != "turn_in"]
        all_field_done = bool(non_ti_objs) and all(
            str(o.get("status") or "active").strip().lower() in _FINISHED_OBJ_STATUSES
            for o in non_ti_objs
        )
        if all_field_done:
            t_rules = dossier.get("turn_in_rules") if isinstance(dossier.get("turn_in_rules"), Mapping) else {}
            turn_in_mode = str(t_rules.get("mode") or sg.get("turn_in_mode") or "in_field").strip().lower()
            if turn_in_mode == "direct_client":
                ti_mut, ti_alts = _ensure_direct_client_turn_in(
                    quest_id=quest_id,
                    quest_row=quest_row,
                    dossier=dossier,
                    sg=sg,
                    nodes_by_id=nodes_by_id,
                )
                if ti_mut:
                    mutated = True
                    discovered_alternates.extend(ti_alts)
                    directives.append("Field work complete—return to the client to resolve the contract.")
            elif not is_story_quest:
                auto_complete_in_field = True

    climax["situation_graph"] = sg

    # 9. Persist dossier mutations BEFORE calling adjust_quest_heat or turn-in so nothing overwrites fresh graph state
    if mutated and sid > 0 and quest_id and (climax != prev_climax or twist_mut != prev_twist):
        _persist_dossier_and_sync(
            sid,
            quest_id,
            dossier,
            prev_climax=prev_climax,
            climax=climax,
            prev_twist=prev_twist,
            twist=twist_mut,
            engaged=engaged_now,
            turn_number=eff_turn,
        )

    actual_heat_delta = 0
    if requested_heat_delta != 0 and sid > 0 and quest_id:
        allow_shield = bool(
            requested_heat_delta > 0
            and (eff_action.get("companion_rescue") or eff_action.get("allow_rescue_shield"))
        )
        heat_res = adjust_quest_heat(
            sid,
            quest_id,
            requested_heat_delta,
            reason="situation_evaluator",
            allow_rescue_shield=allow_shield,
            turn_number=eff_turn,
        )
        if heat_res.get("eligible"):
            actual_heat_delta = int(heat_res.get("delta") or 0)
            if actual_heat_delta != 0 or heat_res.get("shielded"):
                mutated = True
            directives.extend(str(d) for d in (heat_res.get("directives") or []) if d)
            refreshed = db.get_quest_dossier(sid, quest_id)
            if refreshed and isinstance(refreshed.get("climax_spec"), Mapping):
                climax = copy.deepcopy(dict(refreshed["climax_spec"]))

    auto_complete_flag = bool(auto_complete_in_field and not is_story_quest and not should_call_turn_in_disp)
    req_turn_in_disp = str(should_call_turn_in_disp or "")
    turn_in_qid = quest_id if (auto_complete_flag or req_turn_in_disp) else ""

    needs_custom_judge = bool(
        not matched_any_rule
        and not mutated
        and not auto_complete_flag
        and not req_turn_in_disp
        and (eff_action.get("custom_action_text") or eff_action.get("is_custom_action"))
    )

    return {
        "mutated": mutated,
        "updated_climax_spec": climax,
        "claimed_anchors": claimed_anchors,
        "completed_objectives": completed_objectives,
        "discovered_alternates": discovered_alternates,
        "sequence_broken": sequence_broken,
        "heat_delta": actual_heat_delta,
        "currency_delta": currency_delta,
        "directives": directives,
        "needs_custom_judge": needs_custom_judge,
        "auto_complete_in_field": auto_complete_flag,
        "requested_turn_in_disposition": req_turn_in_disp,
        "turn_in_quest_id": turn_in_qid,
    }


def _text_matches_v2_target(
    text_low: str,
    *,
    anc: Mapping[str, Any] | None = None,
    alt: Mapping[str, Any] | None = None,
    climax: Mapping[str, Any] | None = None,
    sg: Mapping[str, Any] | None = None,
    nodes_by_id: Mapping[str, Mapping[str, Any]] | None = None,
) -> bool:
    if not text_low:
        return False
    tokens: set[str] = set()
    if isinstance(anc, Mapping):
        tokens.update(_alias_set(anc.get("npc_name")))
        a_nid = str(anc.get("node_id") or "").strip()
        if a_nid and isinstance(nodes_by_id, Mapping) and a_nid in nodes_by_id:
            a_nm = str(nodes_by_id[a_nid].get("name") or "").strip().lower()
            if len(a_nm) >= 3:
                tokens.add(a_nm)
    if isinstance(alt, Mapping):
        tokens.update(_alias_set(alt.get("target_npc_id")))
        alt_nid = str(alt.get("target_node_id") or "").strip()
        if alt_nid and isinstance(nodes_by_id, Mapping) and alt_nid in nodes_by_id:
            alt_nm = str(nodes_by_id[alt_nid].get("name") or "").strip().lower()
            if len(alt_nm) >= 3:
                tokens.add(alt_nm)
    if isinstance(climax, Mapping):
        c_loc = str(climax.get("location") or "").split("➔")[-1].strip().lower()
        if len(c_loc) >= 3:
            tokens.add(c_loc)
        tokens.update(_alias_set(climax.get("true_culprit"), climax.get("target_npc")))
    if isinstance(sg, Mapping):
        c_sg = sg.get("climax") if isinstance(sg.get("climax"), Mapping) else {}
        c_nid = str(c_sg.get("node_id") or (climax or {}).get("node_id") or "").strip()
        if c_nid and isinstance(nodes_by_id, Mapping) and c_nid in nodes_by_id:
            cn_nm = str(nodes_by_id[c_nid].get("name") or "").strip().lower()
            if len(cn_nm) >= 3:
                tokens.add(cn_nm)
    return _text_mentions_alias(text_low, tokens)


def apply_situation_external_signal(
    session_id: int,
    *,
    signal_kind: SignalKind,
    npc_id: str = "",
    node_id: str = "",
    item_tag: str = "",
    text: str = "",
    conn: Any = None,
) -> list[dict[str, Any]]:
    """Propagate external Phone DM, PeerPulse, epistemic, commitment, merchant, or Codex signals across active v2 dossiers."""
    sid = int(session_id or 0)
    if sid <= 0:
        return []

    active_quests = {
        str(q.get("quest_id") or ""): dict(q)
        for q in (db.get_session_quests(sid, status="Active") or [])
        if isinstance(q, Mapping) and q.get("quest_id")
    }
    if not active_quests:
        return []

    dossiers = db.get_session_quest_dossiers(sid, status_stage="compiled", conn=conn) or []
    sess = db.get_session_meta(sid) or {}
    eff_turn = int(db.get_effective_session_turn(sid, sess=sess, conn=conn))
    cur_ch = max(1, int(sess.get("current_chapter") or sess.get("chapter") or 1))
    target_npc_aliases = _alias_set(npc_id)
    target_nid = str(node_id or "").strip()
    target_item_tag = slugify_key(item_tag)
    text_low = str(text or "").strip().lower()
    nodes_by_id: dict[str, Mapping[str, Any]] = {}
    if signal_kind in ("peerpulse_rumor", "codex_recognition") and text_low:
        nodes_by_id = {
            str(n.get("node_id") or "").strip(): n
            for n in (db.get_session_world_nodes(sid) or [])
            if isinstance(n, Mapping) and n.get("node_id")
        }

    results: list[dict[str, Any]] = []
    for dos in dossiers:
        qid = str(dos.get("quest_id") or "").strip()
        if qid not in active_quests or not _is_v2_dossier(dos):
            continue
        prev_climax = copy.deepcopy(dict(dos.get("climax_spec") or {}))
        climax = copy.deepcopy(prev_climax)
        sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))
        if str(sg.get("status") or "active").strip().lower() in _TERMINAL_STATUSES:
            continue

        claimed_anchors: list[dict[str, Any]] = []
        discovered_alternates: list[dict[str, Any]] = []
        completed_objectives: list[str] = []
        mutated = False

        # Anchor claims for rumor / testimony / secret signals (zero empty-filter wildcards)
        if signal_kind in ("phone_dm", "peerpulse_rumor", "epistemic_secret"):
            anchors_work = [dict(a) for a in (sg.get("anchors") or []) if isinstance(a, Mapping)]
            for idx_anc, anc in enumerate(anchors_work):
                if str(anc.get("status") or "open").strip().lower() not in ("open", "active"):
                    continue
                ft = str(anc.get("fact_type") or "").strip().lower()
                anc_nid = str(anc.get("node_id") or "").strip()
                anc_aliases = _alias_set(anc.get("npc_id"), anc.get("npc_name"))
                matched = False
                if signal_kind == "phone_dm" and ft in ("testimony", "rumor", "secret"):
                    matched = bool(target_npc_aliases and (anc_aliases & target_npc_aliases) and text_low)
                elif signal_kind == "epistemic_secret" and ft == "secret":
                    matched = bool(target_npc_aliases and (anc_aliases & target_npc_aliases))
                elif signal_kind == "peerpulse_rumor" and ft in ("rumor", "testimony"):
                    matched = bool(
                        (target_nid and anc_nid and anc_nid == target_nid)
                        or (target_npc_aliases and (anc_aliases & target_npc_aliases))
                        or (text_low and _text_matches_v2_target(text_low, anc=anc, climax=climax, sg=sg, nodes_by_id=nodes_by_id))
                    )
                if not matched:
                    continue
                anc_to_claim = dict(anchors_work[idx_anc])
                anc_to_claim["claimed_via"] = signal_kind
                climax_snap = copy.deepcopy(climax)
                climax_snap["situation_graph"] = copy.deepcopy(sg)
                working_dos = dict(dos)
                working_dos["climax_spec"] = climax_snap
                rec_res = record_claimed_anchor_clue(sid, working_dos, anc_to_claim, conn=conn)
                climax = copy.deepcopy(rec_res["updated_climax_spec"])
                sg = copy.deepcopy(dict(climax.get("situation_graph") or {}))
                if rec_res.get("dossier"):
                    dos = rec_res["dossier"]
                    prev_climax = copy.deepcopy(climax)
                claimed_anchors.append(rec_res["anchor"])
                discovered_alternates.extend(rec_res["discovered_alternates"])
                completed_objectives.extend(rec_res["completed_objectives"])
                mutated = True
                break

        # Discover matching alternates across all 6 external signal kinds (zero empty-filter wildcards)
        alts_work = [dict(a) for a in (sg.get("alternates") or []) if isinstance(a, Mapping)]
        for idx_a, alt in enumerate(alts_work):
            if alt.get("is_discovered") or str(alt.get("status") or "active").lower() not in ("active", "open"):
                continue
            method = str(alt.get("method") or "").strip().lower()
            if method in _OPTION_B_TURN_IN_METHODS:
                continue
            alt_nid = str(alt.get("target_node_id") or "").strip()
            alt_aliases = _alias_set(alt.get("target_npc_id"))
            alt_tag = slugify_key(str(alt.get("required_item_tag") or ""))
            disc = False
            if signal_kind == "phone_dm" and method == "phone_dm":
                disc = bool(target_npc_aliases and (alt_aliases & target_npc_aliases) and text_low)
            elif signal_kind == "peerpulse_rumor" and method in ("rival_deal", "black_market", "conduit_bypass"):
                disc = bool(
                    (target_nid and alt_nid and alt_nid == target_nid)
                    or (target_npc_aliases and (alt_aliases & target_npc_aliases))
                    or (text_low and _text_matches_v2_target(text_low, alt=alt, climax=climax, sg=sg, nodes_by_id=nodes_by_id))
                )
            elif signal_kind == "epistemic_secret" and method == "slot_secret_leverage":
                disc = bool(target_npc_aliases and (alt_aliases & target_npc_aliases))
            elif signal_kind == "commitment_scheduled" and method == "commitment_lure":
                disc = bool((target_npc_aliases and (alt_aliases & target_npc_aliases)) or (target_nid and alt_nid and alt_nid == target_nid))
            elif signal_kind == "merchant_purchase" and method in ("black_market", "item_or_spell"):
                disc = bool(
                    (target_item_tag and alt_tag and target_item_tag == alt_tag)
                    or (target_nid and alt_nid and alt_nid == target_nid)
                )
            elif signal_kind == "codex_recognition" and method == "codex_rite":
                disc = bool(
                    (target_item_tag and alt_tag and target_item_tag == alt_tag)
                    or (target_nid and alt_nid and alt_nid == target_nid)
                    or (target_npc_aliases and (alt_aliases & target_npc_aliases))
                    or (text_low and _text_matches_v2_target(text_low, alt=alt, climax=climax, sg=sg, nodes_by_id=nodes_by_id))
                )

            if disc:
                alt["is_discovered"] = True
                alt["discovered_via"] = signal_kind
                alts_work[idx_a] = alt
                discovered_alternates.append(dict(alt))
                mutated = True
        sg["alternates"] = alts_work

        if not mutated:
            continue

        climax["situation_graph"] = sg
        _persist_dossier_and_sync(
            sid,
            qid,
            dos,
            prev_climax=prev_climax,
            climax=climax,
            engaged=bool(claimed_anchors),
            turn_number=eff_turn,
            conn=conn,
        )
        climax_sg = dict(sg.get("climax") or {})
        results.append({
            "quest_id": qid,
            "signal_kind": signal_kind,
            "claimed_anchors": claimed_anchors,
            "discovered_alternates": discovered_alternates,
            "completed_objectives": completed_objectives,
            "climax_unlocked": bool(climax_sg.get("is_location_known") and climax_sg.get("is_culprit_known")),
        })

    return results


__all__ = [
    "SignalKind",
    "apply_situation_external_signal",
    "evaluate_situation_turn",
    "is_confrontational_action",
    "is_private_or_restricted_climax_node",
    "record_claimed_anchor_clue",
    "trigger_organic_sequence_break",
]
