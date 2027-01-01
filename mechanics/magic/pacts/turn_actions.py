"""Turn-based Entity Pact negotiation, tithe status projection, choice builders & haggling.

Belongs here: structured `tithe_status` computation (read-only), Patron NPC Occult Inquiry &
Bargain choice decks, contextual location-gated tithe / cleansing / Death's-Door choices,
freeform Patron intent classification, and atomic turn execution (`pact_commune`, `pact_seal`,
`pact_deepen`, `pact_sever`, `pact_haggle`, `pact_deaths_door`).
Does not belong here: FastAPI routes (`api/`) or React JSX (`web/`).
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from .appraisal import (
    RESONANCE_XP_THRESHOLDS,
    can_afford_stat_locks,
    compute_tier_locks_for_patron,
    evaluate_patron_appraisal,
    get_pact_slot_capacity,
)
from .catalog import (
    get_patron_by_id,
    is_entity_contracts_scenario,
    is_patron_allowed_in_scenario,
)
from .dwellings import (
    evaluate_patron_tithe_venue,
    get_primary_dwelling_node_ids_for_patron,
)
from .formatting import _clean_tag_leak_tokens, build_pact_turn_stage_direction

log = logging.getLogger(__name__)

PACT_TURN_INTENTS: Tuple[str, ...] = (
    "pact_commune",
    "pact_seal",
    "pact_deepen",
    "pact_sever",
    "pact_haggle",
    "pact_deaths_door",
)


def _format_node_location_value(
    node_id: str,
    nodes_by_id: Mapping[str, Mapping[str, Any]],
) -> str:
    """Format `Zone ➔ Facility ➔ Room` from in-memory `world_nodes`."""
    if not node_id or node_id not in nodes_by_id:
        return ""
    parts: List[str] = []
    cur = node_id
    seen: set[str] = set()
    while cur and cur in nodes_by_id and cur not in seen:
        seen.add(cur)
        nd = nodes_by_id[cur]
        ntype = str(nd.get("node_type") or "").upper()
        if ntype == "REALM":
            break
        nm = str(nd.get("name") or "").strip()
        if nm:
            parts.append(nm)
        cur = str(nd.get("parent_id") or "").strip()
    parts.reverse()
    if len(parts) > 3:
        return " ➔ ".join([parts[0], parts[1], parts[-1]])
    return " ➔ ".join(parts)


def resolve_patron_dwelling_link(
    patron_id: str,
    nodes: Sequence[Mapping[str, Any]],
    *,
    scenario_or_key: Any = None,
) -> Dict[str, str]:
    """Return `{node_id, location_value, label}` for a Patron's canonical dwelling room."""
    pid = str(patron_id or "").strip()
    if not pid or not nodes:
        return {"node_id": "", "location_value": "", "label": ""}
    by_id: Dict[str, Mapping[str, Any]] = {}
    matched_nid = ""
    for nd in nodes:
        if not isinstance(nd, Mapping):
            continue
        nid = str(nd.get("node_id") or "").strip()
        if nid:
            by_id[nid] = nd
        raw_st = nd.get("state_json")
        st: Mapping[str, Any] = {}
        if isinstance(raw_st, Mapping):
            st = raw_st
        elif isinstance(raw_st, str) and raw_st.strip():
            try:
                parsed = json.loads(raw_st)
                if isinstance(parsed, dict):
                    st = parsed
            except (TypeError, ValueError):
                st = {}
        if st.get("is_patron_dwelling") and str(st.get("patron_id") or "").strip() == pid:
            if not matched_nid:
                matched_nid = nid
    if not matched_nid:
        for cand_nid in get_primary_dwelling_node_ids_for_patron(pid, scenario_or_key=scenario_or_key):
            if cand_nid in by_id:
                matched_nid = cand_nid
                break
    if not matched_nid:
        return {"node_id": "", "location_value": "", "label": ""}
    lbl = str((by_id.get(matched_nid) or {}).get("name") or matched_nid)
    return {
        "node_id": matched_nid,
        "location_value": _format_node_location_value(matched_nid, by_id),
        "label": lbl,
    }


def _find_matching_offering_item(
    inventory: Sequence[Mapping[str, Any]] | None,
    keywords: Sequence[str],
    appeasement_tags: Sequence[str] = (),
) -> Optional[Dict[str, Any]]:
    kws = [str(k).strip().lower() for k in (keywords or ()) if str(k or "").strip()]
    tags = [str(t).strip().lower().replace("_", " ") for t in (appeasement_tags or ()) if str(t or "").strip()]
    search_terms = list(dict.fromkeys(tags + kws))
    if not search_terms or not inventory:
        return None
    for it in inventory:
        if not isinstance(it, Mapping):
            continue
        if it.get("equipped") or it.get("is_pact_locked") or it.get("is_quest_locked"):
            continue
        nm_low = str(it.get("name") or "").strip().lower()
        eff_low = str(it.get("effect") or "").strip().lower()
        if any(term in nm_low for term in search_terms) or any(term in eff_low for term in tags):
            return {"id": it.get("id"), "name": str(it.get("name") or "Offering")}
    return None


def compute_tithe_status_for_contract(
    contract_row: Mapping[str, Any],
    patron: Mapping[str, Any],
    session: Mapping[str, Any],
    char: Mapping[str, Any],
    *,
    inventory: Sequence[Mapping[str, Any]] | None = None,
    cult_discount_active: bool = False,
    dwelling_link: Mapping[str, str] | None = None,
) -> Dict[str, Any]:
    """Read-only upfront tribute, venue gate, and Commune eligibility projection."""
    cur_day = max(1, int(session.get("current_day") or 1))
    tithe = dict(contract_row.get("tithe_schedule") or {}) if isinstance(contract_row.get("tithe_schedule"), Mapping) else {}
    patron_tithe = ((patron.get("costs") or {}).get("tithe")) if isinstance(patron.get("costs"), Mapping) else None
    has_recurring = bool(tithe.get("interval_days") or (isinstance(patron_tithe, Mapping) and patron_tithe.get("interval_days")))
    blood_debt = int(contract_row.get("unpaid_blood_debt") or 0)
    breach_stage = int(contract_row.get("breach_stage") or 0)
    needs_tribute = has_recurring or blood_debt > 0 or breach_stage >= 1

    keywords = list(tithe.get("item_keywords") or (patron_tithe or {}).get("item_keywords") or [])
    appease_tags = list(tithe.get("appeasement_tags") or (patron_tithe or {}).get("appeasement_tags") or [])
    raw_label = str(tithe.get("label") or (patron_tithe or {}).get("label") or "").strip()
    if appease_tags and (not raw_label or raw_label.endswith("Ritual Offering")):
        raw_label = f"{appease_tags[0].replace('_', ' ').title()} Offering"
    if not raw_label and needs_tribute:
        raw_label = "Ritual Tribute"

    base_credit = int(tithe.get("credit_fallback") or (patron_tithe or {}).get("credit_fallback") or 0)
    if needs_tribute and base_credit <= 0:
        base_credit = 50
    if blood_debt > 0:
        base_credit += blood_debt * 2
    credit_cost = max(1, int(round(base_credit * 0.50))) if (needs_tribute and cult_discount_active and base_credit > 0) else base_credit

    matched_item = _find_matching_offering_item(inventory, keywords, appease_tags) if needs_tribute else None
    cur_gold = int(char.get("gold") or 0)
    can_afford_credits = bool(not needs_tribute or cur_gold >= credit_cost)

    due_day = tithe.get("next_due_day")
    due_in_days: Optional[int] = (int(due_day) - cur_day) if due_day is not None else None
    is_overdue = bool(due_in_days is not None and due_in_days < 0)

    own_nids = [dwelling_link["node_id"]] if (dwelling_link and dwelling_link.get("node_id")) else []
    venue_eval = evaluate_patron_tithe_venue(patron, session, dwelling_node_ids=own_nids)

    meta = contract_row.get("metadata") if isinstance(contract_row.get("metadata"), Mapping) else {}
    last_free_day = int(meta.get("last_free_commune_day") or 0)
    can_free_res_today = bool(not has_recurring and last_free_day != cur_day)

    blocked_reason = ""
    if not venue_eval["eligible"]:
        blocked_reason = venue_eval["reason"]
    elif needs_tribute and not matched_item and not can_afford_credits:
        if keywords:
            hint_kw = ", ".join(k.title() for k in keywords[:2])
            blocked_reason = f"Requires {hint_kw} or {credit_cost} Cr (have {cur_gold} Cr)."
        else:
            blocked_reason = f"Requires {credit_cost} Cr (have {cur_gold} Cr)."

    return {
        "has_recurring_tithe": has_recurring,
        "is_non_tithe": not has_recurring,
        "needs_tribute": needs_tribute,
        "due_in_days": due_in_days,
        "is_overdue": is_overdue,
        "next_due_day": int(due_day) if due_day is not None else None,
        "required_label": raw_label,
        "accepted_keywords": keywords[:4],
        "matching_inventory_item": matched_item,
        "credit_fallback_cost": credit_cost,
        "cult_discount_applied": bool(needs_tribute and cult_discount_active),
        "can_afford_credits": can_afford_credits,
        "blood_debt": blood_debt,
        "venue_eligible": bool(venue_eval["eligible"]),
        "venue_group": venue_eval["venue_group"],
        "allowed_places_label": venue_eval["allowed_places_label"],
        "at_own_dwelling": bool(venue_eval["at_own_dwelling"]),
        "can_commune_now": not bool(blocked_reason),
        "commune_blocked_reason": blocked_reason,
        "can_gain_free_resonance_today": can_free_res_today,
        "dwelling_node_id": (dwelling_link or {}).get("node_id", ""),
        "dwelling_location_value": (dwelling_link or {}).get("location_value", ""),
        "dwelling_label": (dwelling_link or {}).get("label", ""),
    }


def _has_haggled_patron(session: Mapping[str, Any] | None, patron_id: str) -> bool:
    if not isinstance(session, Mapping) or not patron_id:
        return False
    h_map = session.get("pact_haggle_results")
    if isinstance(h_map, Mapping) and patron_id in h_map:
        return True
    return False


def _get_haggle_override_state(session: Mapping[str, Any] | None, patron_id: str) -> Optional[str]:
    if not isinstance(session, Mapping) or not patron_id:
        return None
    h_map = session.get("pact_haggle_results")
    if isinstance(h_map, Mapping):
        entry = h_map.get(patron_id)
        if isinstance(entry, Mapping) and entry.get("improved_state"):
            return str(entry["improved_state"])
    return None


def build_patron_dialogue_choices(
    patron_npc: Mapping[str, Any],
    *,
    session: Mapping[str, Any],
    char: Mapping[str, Any],
    active_pacts: Sequence[Mapping[str, Any]] = (),
    inventory: Sequence[Mapping[str, Any]] | None = None,
    world_nodes: Sequence[Mapping[str, Any]] = (),
    scenario_or_key: Any = None,
) -> List[Dict[str, Any]]:
    """Build the dedicated Occult Inquiry & Bargain choice deck for conversing with a Patron NPC."""
    pid = str(patron_npc.get("patron_id") or "").strip()
    patron = get_patron_by_id(pid, scenario_or_key=scenario_or_key) or {}
    if not patron:
        return []
    name = _clean_tag_leak_tokens(str(patron_npc.get("name") or patron.get("display_name") or pid))
    syn_stat = str(patron.get("synergy_stat") or "INT").upper()
    bound_row = next((p for p in active_pacts if str(p.get("patron_id")) == pid), None)
    is_bound = bound_row is not None
    sid = int(session.get("id") or 0)
    uid = int(char.get("user_id") or session.get("host_user_id") or 0)
    spurned = bool(patron_npc.get("is_spurned")) or (db.is_patron_spurned_for_holder(sid, uid, pid) if sid and uid else False)
    appraisal = evaluate_patron_appraisal(dict(char or {}), patron)
    ov_state = _get_haggle_override_state(session, pid)
    eff_app_state = ov_state or str(appraisal.get("state") or "neutral")
    ex_holder = str(patron_npc.get("exclusive_tier3_holder") or "")

    _inq_stat = syn_stat if syn_stat in ("STR", "PER", "END", "CHA", "INT", "AGI", "LUK") else "CHA"
    choices: List[Dict[str, Any]] = [
        {
            "label": f"Ask {name} about its origin and true nature",
            "stat": "INT",
            "requirement": 5,
            "mp_cost": 0,
            "intent": "dialogue_reply",
            "target_npc": name,
            "patron_id": pid,
            "category": "deep",
        },
        {
            "label": f"Ask {name} to name its covenant terms and taboo",
            "stat": "PER",
            "requirement": 5,
            "mp_cost": 0,
            "intent": "dialogue_reply",
            "target_npc": name,
            "patron_id": pid,
            "category": "quest",
        },
    ]

    if is_bound:
        choices.append({
            "label": f"Ask {name} for an occult omen on your current leads",
            "stat": _inq_stat,
            "requirement": 6,
            "mp_cost": 0,
            "intent": "dialogue_reply",
            "target_npc": name,
            "patron_id": pid,
            "category": "deep",
        })

    if not spurned and eff_app_state in ("neutral", "disdained") and not _has_haggled_patron(session, pid):
        h_stat = syn_stat if syn_stat in ("STR", "PER", "END", "CHA", "INT", "AGI", "LUK") else "CHA"
        choices.append({
            "label": f"Prove your worth to {name} (Haggle Terms)",
            "stat": h_stat,
            "requirement": 7 if eff_app_state == "disdained" else 6,
            "mp_cost": 0,
            "intent": "pact_haggle",
            "patron_id": pid,
            "target_npc": name,
        })

    if not is_bound and not spurned:
        slot_cap = get_pact_slot_capacity(dict(char or {}))
        t1_locks, _ = compute_tier_locks_for_patron(patron, 1, eff_app_state)
        ok_stats, _ = can_afford_stat_locks(dict(char or {}), t1_locks, list(active_pacts))
        if len(active_pacts) < slot_cap and ok_stats:
            choices.append({
                "label": f"Seal Tier I Covenant with {name}",
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "pact_seal",
                "patron_id": pid,
                "pact_tier": 1,
                "target_npc": name,
            })
            if eff_app_state == "favored" and not ex_holder:
                choices.append({
                    "label": f"Seal Tier III Exclusive Covenant with {name}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_seal",
                    "patron_id": pid,
                    "pact_tier": 3,
                    "target_npc": name,
                })
    elif is_bound and bound_row is not None:
        cur_tier = int(bound_row.get("tier") or 1)
        next_tier = cur_tier + 1 if cur_tier < 3 else None
        breach = int(bound_row.get("breach_stage") or 0)
        if next_tier:
            req_xp = RESONANCE_XP_THRESHOLDS.get(next_tier, 99)
            xp_ok = eff_app_state == "favored" or int(bound_row.get("resonance_xp") or 0) >= req_xp
            disdained_blk = eff_app_state == "disdained" and next_tier >= 3
            ex_blk = next_tier == 3 and bool(ex_holder)
            if breach == 0 and xp_ok and not disdained_blk and not ex_blk:
                roman = ("I", "II", "III")[next_tier - 1]
                choices.append({
                    "label": f"Deepen Covenant with {name} to Tier {roman}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_deepen",
                    "patron_id": pid,
                    "pact_tier": next_tier,
                    "target_npc": name,
                })

        meta = bound_row.get("metadata") if isinstance(bound_row.get("metadata"), Mapping) else {}
        regulated = bool(meta.get("regulated", True))
        # Direct tithe offering inside the Patron's dwelling or Astral Audience
        cult_discount = False
        try:
            from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
            f_st = get_anomalous_faction_state(sid, uid, persist_db=False) if sid else {}
            cult_discount = bool(faction_bonus_active("cult_faction", f_st))
        except Exception:
            cult_discount = False
        d_link = resolve_patron_dwelling_link(pid, world_nodes, scenario_or_key=scenario_or_key)
        t_stat = compute_tithe_status_for_contract(
            bound_row,
            patron,
            session,
            char,
            inventory=inventory,
            cult_discount_active=cult_discount,
            dwelling_link=d_link,
        )
        if t_stat["needs_tribute"] and t_stat["venue_eligible"] and t_stat["can_commune_now"]:
            if t_stat["matching_inventory_item"]:
                it_nm = t_stat["matching_inventory_item"]["name"]
                choices.append({
                    "label": f"Offer {it_nm} to {name} (Pay Tithe)",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_commune",
                    "patron_id": pid,
                    "payment_mode": "item",
                    "target_npc": name,
                })
            else:
                cr_cost = int(t_stat["credit_fallback_cost"] or 0)
                choices.append({
                    "label": f"Pay {cr_cost} Cr Ritual Tithe to {name}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_commune",
                    "patron_id": pid,
                    "payment_mode": "credits",
                    "target_npc": name,
                })

        if cur_tier < 3 and breach == 0 and regulated:
            fee = 140 * max(1, cur_tier)
            choices.append({
                "label": f"Petition {name} for Release ({fee} Cr Tribute)",
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "pact_sever",
                "patron_id": pid,
                "pact_channel": "patron",
                "target_npc": name,
            })
        else:
            choices.append({
                "label": f"Break Covenant with {name} (Exorcism Duel)",
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "pact_sever",
                "patron_id": pid,
                "pact_channel": "patron",
                "target_npc": name,
            })

    dismiss_lbl = f"Dismiss {name}'s Astral Presence" if patron_npc.get("is_astral_communion") else f"Step away from {name}"
    choices.append({
        "label": dismiss_lbl,
        "stat": "NONE",
        "requirement": 0,
        "mp_cost": 0,
        "intent": "dialogue_exit",
        "ends_dialogue": True,
        "_pinned_dialogue_exit": True,
        "target_npc": name,
    })
    return choices


def build_contextual_pact_scene_choices(
    session: Mapping[str, Any],
    char: Mapping[str, Any],
    *,
    active_pacts: Sequence[Mapping[str, Any]],
    inventory: Sequence[Mapping[str, Any]] | None = None,
    scenario_or_key: Any = None,
    world_nodes: Sequence[Mapping[str, Any]] = (),
) -> List[Dict[str, Any]]:
    """Build contextual location-gated tithe offering and Shrine/Clinic cleansing choices."""
    if not active_pacts or not isinstance(session, Mapping):
        return []
    scen_key = str(scenario_or_key or session.get("scenario") or "")
    if not is_entity_contracts_scenario(scen_key):
        return []
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    if is_session_in_combat_sim(dict(session)) or is_session_in_desire_room(dict(session)):
        return []
    enemies = [e for e in (session.get("nearby_enemies") or ()) if isinstance(e, Mapping) and int(e.get("hp", 0) or 0) > 0]
    if enemies:
        return []

    sid = int(session.get("id") or 0)
    uid = int(char.get("user_id") or session.get("host_user_id") or 0)
    cult_discount = False
    try:
        from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
        f_st = get_anomalous_faction_state(sid, uid, persist_db=False) if sid else {}
        cult_discount = bool(faction_bonus_active("cult_faction", f_st))
    except Exception:
        cult_discount = False

    loc_corpus = " ".join(
        str(session.get(k) or "") for k in ("current_node_id", "current_location", "location", "focal_point")
    ).strip().lower()
    at_shrine_or_clinic = any(
        k in loc_corpus
        for k in ("shrine", "temple", "pagoda", "sanctuary", "clinic", "hospital", "infirmary", "medical", "containment", "altar")
    )

    injected: List[Dict[str, Any]] = []
    for row in active_pacts:
        if not isinstance(row, Mapping) or str(row.get("status") or "active") != "active":
            continue
        pid = str(row.get("patron_id") or "").strip()
        patron = get_patron_by_id(pid, scenario_or_key=scen_key)
        if not patron:
            continue
        d_link = resolve_patron_dwelling_link(pid, world_nodes, scenario_or_key=scen_key)
        t_stat = compute_tithe_status_for_contract(
            row,
            patron,
            session,
            char,
            inventory=inventory,
            cult_discount_active=cult_discount,
            dwelling_link=d_link,
        )
        p_disp = _clean_tag_leak_tokens(str(patron.get("display_name") or row.get("entity_name") or pid))

        # Location-gated Tithe Choice (due <= 1d, overdue, breached/indebted, or inside Patron's dwelling)
        should_offer_tithe = bool(
            t_stat["needs_tribute"]
            and t_stat["venue_eligible"]
            and t_stat["can_commune_now"]
            and (
                t_stat["is_overdue"]
                or (t_stat["due_in_days"] is not None and t_stat["due_in_days"] <= 1)
                or int(row.get("breach_stage") or 0) >= 1
                or int(row.get("unpaid_blood_debt") or 0) > 0
                or t_stat["at_own_dwelling"]
            )
        )
        if should_offer_tithe:
            if t_stat["matching_inventory_item"]:
                it_nm = t_stat["matching_inventory_item"]["name"]
                injected.append({
                    "label": f"Offer {it_nm} to {p_disp} (Pay Tithe)",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_commune",
                    "patron_id": pid,
                    "payment_mode": "item",
                })
            else:
                cr_cost = t_stat["credit_fallback_cost"]
                injected.append({
                    "label": f"Pay {cr_cost} Cr Ritual Tithe to {p_disp}",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_commune",
                    "patron_id": pid,
                    "payment_mode": "credits",
                })

        # Shrine / Clinic peaceful cleansing choice for unbreached regulated Tier I-II pacts
        cur_tier = int(row.get("tier") or 1)
        meta = row.get("metadata") if isinstance(row.get("metadata"), Mapping) else {}
        if at_shrine_or_clinic and cur_tier < 3 and int(row.get("breach_stage") or 0) == 0 and bool(meta.get("regulated", True)):
            fee = 80 * max(1, cur_tier)
            if int(char.get("gold") or 0) >= fee:
                injected.append({
                    "label": f"Request Cleansing Rite for {p_disp} ({fee} Cr)",
                    "stat": "NONE",
                    "requirement": 0,
                    "mp_cost": 0,
                    "intent": "pact_sever",
                    "patron_id": pid,
                    "pact_channel": "shrine_clinic",
                })
    return injected[:3]


def build_deaths_door_combat_choice(
    char: Mapping[str, Any],
    session: Mapping[str, Any],
    active_pacts: Sequence[Mapping[str, Any]],
    *,
    scenario_or_key: Any = None,
) -> Optional[Dict[str, Any]]:
    """Inject a single active-combat Death's-Door Whisper choice when HP <= 20% with an open slot."""
    if not isinstance(session, Mapping) or not isinstance(char, Mapping):
        return None
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    if is_session_in_combat_sim(dict(session)) or is_session_in_desire_room(dict(session)):
        return None
    enemies = [e for e in (session.get("nearby_enemies") or ()) if isinstance(e, Mapping) and int(e.get("hp", 0) or 0) > 0]
    if not enemies:
        return None
    cur_hp = int(char.get("hp") or 0)
    max_hp = max(1, int(char.get("max_hp") or 100))
    if not (0 < cur_hp <= max(1, int(max_hp * 0.20))):
        return None
    if len(active_pacts) >= get_pact_slot_capacity(dict(char)):
        return None
    sid = int(session.get("id") or 0)
    uid = int(char.get("user_id") or session.get("host_user_id") or 0)
    signed_ids = {str(p.get("patron_id") or "") for p in active_pacts}
    scen_key = str(scenario_or_key or session.get("scenario") or "")
    from .resolver import DEATHS_DOOR_PATRON_IDS
    for pid in DEATHS_DOOR_PATRON_IDS:
        if pid in signed_ids:
            continue
        if sid and uid and db.is_patron_spurned_for_holder(sid, uid, pid):
            continue
        pat = get_patron_by_id(pid, scenario_or_key=scen_key)
        if not pat or not is_patron_allowed_in_scenario(pat, scen_key):
            continue
        p_disp = _clean_tag_leak_tokens(str(pat.get("display_name") or pid))
        return {
            "label": f"Answer Death's-Door Whisper ({p_disp}) — Seal Desperate Tier I Pact",
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "pact_deaths_door",
            "patron_id": pid,
            "pact_tier": 1,
            "choice_type": "REPOSITION",
            "action_category": "tactics",
            "tactical_tags": ["Death's-Door", "Desperate Pact"],
            "label_detail": "Seal an emergency Tier I covenant to surge back from the brink at the cost of a permanent vow.",
        }
    return None


def classify_freeform_patron_intent(
    text: str,
    present_patron_npcs: Sequence[Mapping[str, Any]],
) -> Optional[Tuple[str, str]]:
    """Classify custom freeform player dialogue targeting a staged Patron NPC."""
    low = str(text or "").strip().lower()
    if not low or not present_patron_npcs:
        return None
    target_npc = present_patron_npcs[0]
    for pn in present_patron_npcs:
        pn_nm = str(pn.get("name") or "").strip().lower()
        if pn_nm and pn_nm in low:
            target_npc = pn
            break
    pid = str(target_npc.get("patron_id") or "").strip()
    if not pid:
        return None
    if re.search(r"\b(break|sever|cancel|end|release|unbind|cleanse|exorcise)\b.*\b(pact|contract|covenant|bond|deal)\b", low) or re.search(r"\bpetition release\b", low):
        return ("pact_sever", pid)
    if re.search(r"\b(deepen|upgrade|strengthen|advance|tier\s*(?:ii|iii|2|3))\b", low):
        return ("pact_deepen", pid)
    if re.search(r"\b(haggle|negotiate|bargain|better terms|prove my worth|prove worth)\b", low):
        return ("pact_haggle", pid)
    if re.search(r"\b(pay|offer|tithe|tribute|offering|atone|blood debt|commune)\b", low):
        return ("pact_commune", pid)
    if re.search(r"\b(seal|sign|form|accept|forge|bind|take)\b.*\b(pact|contract|covenant|deal|terms)\b", low):
        return ("pact_seal", pid)
    return None


_SCENERY_WORDS = frozenset({
    "wall", "walls", "door", "doors", "floor", "ground", "ceiling", "roof",
    "window", "windows", "table", "chair", "crate", "crates", "box", "boxes",
    "pillar", "column", "lock", "gate", "barricade", "air", "sky", "stone",
    "desk", "locker", "tree", "bush", "mirror", "clock", "bell", "pipe",
})
_GENERIC_PATRON_WORDS = frozenset({"patron", "entity", "anomaly", "specimen", "ward-glass", "containment glass", "glass"})
_HOSTILE_PATRON_VERB_RE = re.compile(
    r"\b(?:attack|strike|slash|shoot|stab|kill|hit|punch|assault|ambush|smash|shatter)\b",
    re.IGNORECASE,
)


def match_hostile_patron_target(
    text: str,
    present_patron_npcs: Sequence[Mapping[str, Any]],
) -> Optional[Mapping[str, Any]]:
    """Return the targeted Patron NPC only when a hostile action explicitly references that Patron."""
    raw = str(text or "").strip()
    low = raw.lower()
    if not low or not present_patron_npcs or not _HOSTILE_PATRON_VERB_RE.search(low):
        return None
    for pn in present_patron_npcs:
        pn_nm = str(pn.get("name") or "").strip().lower()
        if pn_nm and pn_nm in low:
            return pn
    for pn in present_patron_npcs:
        pn_nm = str(pn.get("name") or "").strip().lower()
        tokens = [
            tok for tok in re.split(r"[^a-z0-9]+", pn_nm)
            if len(tok) >= 4 and tok not in _SCENERY_WORDS and tok not in ("the", "from", "with", "that", "this")
        ]
        if any(re.search(rf"\b{re.escape(tok)}\b", low) for tok in tokens):
            return pn
    if any(re.search(rf"\b{re.escape(kw)}\b", low) for kw in _GENERIC_PATRON_WORDS):
        if len(present_patron_npcs) == 1:
            return present_patron_npcs[0]
        # Prefer containment chamber glass target when multiple patrons are present and glass is named
        if "glass" in low:
            glass_pn = next((p for p in present_patron_npcs if p.get("is_containment_chamber")), None)
            if glass_pn is not None:
                return glass_pn
    return None


def _fulfill_pact_commitments_for_patron_in_conn(
    conn: sqlite3.Connection,
    session_id: int,
    patron_id: str,
    patron_name: str,
    *,
    contract_key: str = "",
    exclude_key: str = "",
) -> int:
    """Mark active/pending `pact_blood_debt` and `pact_tithe` obligations fulfilled for a patron."""
    now = time.time()
    target_key = patron_name.lower().replace(" ", "_")
    cnt = 0
    rows = conn.execute(
        """SELECT id, commitment_key, metadata_json, target_entity, status
           FROM commitments_ledger
           WHERE session_id = ? AND status IN ('active', 'pending')""",
        (int(session_id),),
    ).fetchall()
    for r in rows:
        row_ck = str(r["commitment_key"] or "")
        if exclude_key and row_ck == exclude_key:
            continue
        try:
            meta = json.loads(r["metadata_json"] or "{}")
        except (TypeError, ValueError):
            meta = {}
        if meta.get("subtype") not in ("pact_blood_debt", "pact_tithe"):
            continue
        if (
            (contract_key and str(meta.get("contract_key") or "") == contract_key)
            or str(meta.get("patron_id") or "") == str(patron_id)
            or str(r["target_entity"] or "").lower() == target_key
        ):
            conn.execute(
                "UPDATE commitments_ledger SET status = 'fulfilled', updated_at = ? WHERE id = ?",
                (now, r["id"]),
            )
            cnt += 1
    return cnt


def refresh_or_create_tithe_commitment_in_conn(
    conn: sqlite3.Connection,
    session_id: int,
    user_id: int,
    patron_id: str,
    contract_key: str,
    patron_name: str,
    tithe_schedule: Mapping[str, Any],
    *,
    turn_number: int = 1,
) -> None:
    """Keep recurring `pact_tithe` rows synced in `commitments_ledger` for the Agenda tab."""
    next_day = tithe_schedule.get("next_due_day")
    c_key = f"pact_tithe_{int(session_id)}_{patron_id}_{int(next_day)}" if next_day else ""
    _fulfill_pact_commitments_for_patron_in_conn(
        conn,
        session_id,
        patron_id,
        patron_name,
        contract_key=contract_key,
        exclude_key=c_key,
    )
    if not next_day:
        return
    now = time.time()
    target_key = patron_name.lower().replace(" ", "_")
    desc = f"Offer {tithe_schedule.get('label', 'tribute')} to {patron_name} before Day {int(next_day)}."
    new_meta = {
        "subtype": "pact_tithe",
        "patron_id": patron_id,
        "contract_key": contract_key,
        "holder_id": str(user_id),
    }
    existing_row = conn.execute(
        "SELECT id FROM commitments_ledger WHERE session_id = ? AND commitment_key = ? LIMIT 1",
        (int(session_id), c_key),
    ).fetchone()
    if existing_row is not None:
        conn.execute(
            """UPDATE commitments_ledger
               SET status = 'active',
                   target_entity = ?,
                   title = ?,
                   description = ?,
                   scheduled_day = ?,
                   metadata_json = ?,
                   turn_created = ?,
                   updated_at = ?
               WHERE id = ?""",
            (
                target_key,
                f"{patron_name} Tithe",
                desc,
                int(next_day),
                json.dumps(new_meta),
                int(turn_number),
                now,
                existing_row["id"] if isinstance(existing_row, Mapping) else existing_row[0],
            ),
        )
    else:
        conn.execute(
            """INSERT INTO commitments_ledger (
                   session_id, commitment_key, commitment_type, source_entity, target_entity,
                   title, description, scheduled_day, start_minute, end_minute,
                   status, origin, metadata_json, turn_created, created_at, updated_at
               ) VALUES (?, ?, 'promise', 'player', ?, ?, ?, ?, 0, 1439, 'active', 'in_person', ?, ?, ?, ?)""",
            (
                int(session_id),
                c_key,
                target_key,
                f"{patron_name} Tithe",
                desc,
                int(next_day),
                json.dumps(new_meta),
                int(turn_number),
                now,
                now,
            ),
        )


def _is_patron_present_for_turn_action(
    session: Mapping[str, Any],
    patron_id: str,
) -> bool:
    from .encounters import is_patron_entity_actor
    for n in (session.get("current_npcs") or ()):
        if isinstance(n, Mapping) and is_patron_entity_actor(n) and str(n.get("patron_id") or "").strip() == patron_id:
            return True
    ast = session.get("_active_astral_patron")
    if isinstance(ast, Mapping) and str(ast.get("patron_id") or "").strip() == patron_id:
        return True
    return False


def _is_at_shrine_or_clinic(session: Mapping[str, Any]) -> bool:
    loc_corpus = " ".join(
        str(session.get(k) or "") for k in ("current_node_id", "current_location", "location", "focal_point")
    ).strip().lower()
    return any(
        k in loc_corpus
        for k in ("shrine", "temple", "pagoda", "sanctuary", "clinic", "hospital", "infirmary", "medical", "containment", "altar")
    )


def validate_pact_turn_intent_feasibility(
    action: Mapping[str, Any],
    session: Mapping[str, Any] | None,
    char: Mapping[str, Any] | None,
    *,
    scenario_or_key: Any = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[bool, str, str]:
    """Read-only feasibility check for pact intents. Returns `(ok, outcome_kind, reason)`."""
    if not isinstance(action, Mapping):
        return (False, "invalid", "Invalid pact action.")
    sess = session if isinstance(session, Mapping) else {}
    ch = char if isinstance(char, Mapping) else {}
    intent = str(action.get("intent") or "").strip().lower()
    pid = str(action.get("patron_id") or "").strip()
    scen_key = str(scenario_or_key or sess.get("scenario") or ch.get("scenario") or "")
    sid = int(sess.get("id") or 0)
    uid = int(ch.get("user_id") or sess.get("host_user_id") or 0)
    contained = list(sess.get("contained_anomalies_log") or ())
    patron = get_patron_by_id(pid, scenario_or_key=scen_key, contained_records=contained) if pid else None
    if not patron or not is_patron_allowed_in_scenario(patron, scen_key):
        return (False, "unreachable", "That entity is unreachable here.")

    active_pacts = list(ch.get("active_pacts") or ())
    if not active_pacts and sid and uid:
        active_pacts = db.get_player_active_pacts(sid, uid, conn=conn) or []
    cur_row = next((r for r in active_pacts if isinstance(r, Mapping) and str(r.get("patron_id") or "") == pid), None)
    enemies_alive = [e for e in (sess.get("nearby_enemies") or ()) if isinstance(e, Mapping) and int(e.get("hp", 0) or 0) > 0]

    if intent == "pact_haggle":
        if not _is_patron_present_for_turn_action(sess, pid):
            return (False, "not_present", "The entity is not present to bargain with.")
        if _has_haggled_patron(sess, pid):
            return (False, "already_haggled", "Already bargained with this entity.")
        return (True, "haggle", "")

    if intent == "pact_commune":
        if cur_row is None:
            return (False, "not_bound", "No active covenant with this entity.")
        if enemies_alive:
            return (False, "in_combat", "Cannot commune during active combat.")
        w_nodes = db.get_session_world_nodes(sid, conn=conn) if sid else []
        d_link = resolve_patron_dwelling_link(pid, w_nodes or [], scenario_or_key=scen_key)
        inv = db.get_inventory(uid, char=dict(ch) if ch else None, session_id=sid or None) if uid else []
        cult_disc = False
        try:
            from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
            f_st = get_anomalous_faction_state(sid, uid, persist_db=False) if sid and uid else {}
            cult_disc = bool(faction_bonus_active("cult_faction", f_st))
        except Exception:
            cult_disc = False
        t_stat = compute_tithe_status_for_contract(
            cur_row, patron, sess, ch,
            inventory=inv, cult_discount_active=cult_disc, dwelling_link=d_link,
        )
        if not t_stat["venue_eligible"]:
            return (False, "wrong_venue", str(t_stat.get("commune_blocked_reason") or "Ineligible communion venue."))
        if t_stat["needs_tribute"] and not t_stat["matching_inventory_item"] and not t_stat["can_afford_credits"]:
            return (False, "insufficient_tribute", str(t_stat.get("commune_blocked_reason") or "Insufficient tribute."))
        return (True, "commune", "")

    if intent in ("pact_seal", "pact_deaths_door"):
        is_dd = intent == "pact_deaths_door"
        from .resolver import DEATHS_DOOR_PATRON_IDS
        if is_dd:
            if pid not in DEATHS_DOOR_PATRON_IDS:
                return (False, "invalid_deaths_door", "This entity does not answer Death's-Door whispers.")
            cur_hp = int(ch.get("hp") or 0)
            max_hp = max(1, int(ch.get("max_hp") or 100))
            if not enemies_alive or not (0 < cur_hp <= max(1, int(max_hp * 0.20))):
                return (False, "not_deaths_door", "Death's-Door whisper is unavailable.")
            req_tier = 1
        else:
            if enemies_alive or not _is_patron_present_for_turn_action(sess, pid):
                return (False, "not_present", "The entity is not present to seal a covenant.")
            req_tier = max(1, min(3, int(action.get("pact_tier") or action.get("tier") or 1)))
        if cur_row is not None:
            return (False, "already_bound", "Already bound to this entity.")
        if sid and uid and db.is_patron_spurned_for_holder(sid, uid, pid):
            return (False, "spurned", "This entity has spurned you.")
        if len(active_pacts) >= get_pact_slot_capacity(dict(ch)):
            return (False, "slot_cap", "No open covenant slot remains.")
        appraisal = evaluate_patron_appraisal(dict(ch), patron)
        eff_app = _get_haggle_override_state(sess, pid) or str(appraisal.get("state") or "neutral")
        if req_tier == 3:
            if eff_app != "favored":
                return (False, "tier3_unfavored", "Tier III requires favored standing.")
            if sid and uid and db.get_exclusive_tier3_holder(sid, pid, exclude_holder_id=str(uid)):
                return (False, "tier3_taken", "Another vessel already holds this exclusive covenant.")
        locks, _ = compute_tier_locks_for_patron(patron, req_tier, eff_app)
        ok_stats, _ = can_afford_stat_locks(dict(ch), locks, list(active_pacts))
        if not ok_stats:
            return (False, "insufficient_stats", "Cannot sustain the required attribute lock.")
        return (True, "seal", "")

    if intent == "pact_deepen":
        if cur_row is None:
            return (False, "not_bound", "No active covenant with this entity.")
        if enemies_alive or not _is_patron_present_for_turn_action(sess, pid):
            return (False, "not_present", "The entity is not present to deepen the covenant.")
        cur_tier = int(cur_row.get("tier") or 1)
        target_t = int(action.get("pact_tier") or action.get("tier") or (cur_tier + 1))
        if target_t <= cur_tier or target_t > 3:
            return (False, "invalid_tier", "Cannot deepen to that tier.")
        if int(cur_row.get("breach_stage") or 0) > 0:
            return (False, "breached", "Cannot deepen a breached covenant.")
        appraisal = evaluate_patron_appraisal(dict(ch), patron)
        eff_app = _get_haggle_override_state(sess, pid) or str(appraisal.get("state") or "neutral")
        req_xp = RESONANCE_XP_THRESHOLDS.get(target_t, 99)
        if eff_app != "favored" and int(cur_row.get("resonance_xp") or 0) < req_xp:
            return (False, "insufficient_resonance", "Insufficient resonance to deepen.")
        if eff_app == "disdained" and target_t >= 3:
            return (False, "tier3_disdained", "Disdained regard forbids Tier III.")
        if target_t == 3 and sid and uid and db.get_exclusive_tier3_holder(sid, pid, exclude_holder_id=str(uid)):
            return (False, "tier3_taken", "Another vessel already holds this exclusive covenant.")
        locks, _ = compute_tier_locks_for_patron(patron, target_t, eff_app)
        other_pacts = [p for p in active_pacts if str(p.get("patron_id") or "") != pid]
        ok_stats, _ = can_afford_stat_locks(dict(ch), locks, other_pacts)
        if not ok_stats:
            return (False, "insufficient_stats", "Cannot sustain the required attribute lock.")
        return (True, "deepen", "")

    if intent == "pact_sever":
        if cur_row is None:
            return (False, "not_bound", "No active covenant with this entity.")
        cur_tier = int(cur_row.get("tier") or 1)
        breach = int(cur_row.get("breach_stage") or 0)
        meta = cur_row.get("metadata") if isinstance(cur_row.get("metadata"), Mapping) else {}
        regulated = bool(meta.get("regulated", True))
        channel = str(action.get("pact_channel") or "patron").strip().lower()
        if channel == "shrine_clinic":
            if not _is_at_shrine_or_clinic(sess):
                return (False, "wrong_venue", "Cleansing rites require a shrine or clinic.")
        elif not _is_patron_present_for_turn_action(sess, pid):
            return (False, "not_present", "The entity is not present to release.")
        if cur_tier < 3 and breach == 0 and regulated:
            fee = (80 if channel == "shrine_clinic" else 140) * max(1, cur_tier)
            if int(ch.get("gold") or 0) < fee:
                return (False, "insufficient_credits", f"Peaceful release requires {fee} Credits.")
            return (True, "sever_peaceful", "")
        return (True, "sever_exorcism", "")

    return (False, "unsupported", f"Unsupported pact intent: {intent}.")


def execute_pact_turn_intent(
    session_id: int,
    user_id: int,
    session: Dict[str, Any],
    char: Dict[str, Any],
    action: Mapping[str, Any],
    *,
    turn_number: int = 1,
    lang: str = "en",
    conn: Optional[sqlite3.Connection] = None,
    outcome: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute a turn-based Entity Pact intent atomically inside an active UoW `conn`."""
    from .resolver import (
        DEATHS_DOOR_PATRON_IDS,
        resolve_pact_occult_calendar_resonance,
        spawn_manifestation_exorcism_boss,
    )

    intent = str(action.get("intent") or "").strip().lower()
    pid = str(action.get("patron_id") or "").strip()
    scen_key = str(session.get("scenario") or "anomalous_incursions")
    cur_day = max(1, int(session.get("current_day") or 1))
    curr_nid = str(session.get("current_node_id") or "").strip()
    contained_records = list(session.get("contained_anomalies_log") or [])
    patron = get_patron_by_id(pid, scenario_or_key=scen_key, lang=lang, contained_records=contained_records)
    if not patron or not is_patron_allowed_in_scenario(patron, scen_key):
        return {"ok": False, "message": "That entity is unreachable here.", "stage_direction": ""}
    p_disp = _clean_tag_leak_tokens(str(patron.get("display_name") or patron.get("name") or pid))
    occult_res = resolve_pact_occult_calendar_resonance(session)
    res_gain = 2 if occult_res.get("is_occult_convergence") else 1

    def _run(c: sqlite3.Connection) -> Dict[str, Any]:
        active_pacts = db.get_player_active_pacts(session_id, user_id, conn=c)
        cur_row = next((r for r in active_pacts if str(r.get("patron_id")) == pid), None)

        if intent == "pact_commune":
            if not cur_row:
                return {"ok": False, "message": f"No active covenant with {p_disp}.", "stage_direction": ""}
            w_nodes = db.get_session_world_nodes(session_id, conn=c) or []
            d_link = resolve_patron_dwelling_link(pid, w_nodes, scenario_or_key=scen_key)
            cult_disc = False
            try:
                from mechanics.social.factions.factions_engine import faction_bonus_active, get_anomalous_faction_state
                f_st = get_anomalous_faction_state(session_id, user_id, persist_db=False)
                cult_disc = bool(faction_bonus_active("cult_faction", f_st))
            except Exception:
                cult_disc = False
            inv = db.get_inventory(user_id) or []
            t_stat = compute_tithe_status_for_contract(
                cur_row, patron, session, char,
                inventory=inv, cult_discount_active=cult_disc, dwelling_link=d_link,
            )
            if not t_stat["venue_eligible"]:
                return {"ok": False, "message": t_stat["commune_blocked_reason"], "stage_direction": ""}

            pay_mode = str(action.get("payment_mode") or "auto").strip().lower()
            payment_desc = "silent threshold communion"
            xp_delta = 0
            if t_stat["needs_tribute"]:
                matched_it = t_stat["matching_inventory_item"]
                cr_cost = int(t_stat["credit_fallback_cost"] or 0)
                if matched_it and pay_mode in ("item", "auto"):
                    db.remove_item(user_id, int(matched_it["id"]))
                    payment_desc = f"offered {matched_it['name']}"
                elif t_stat["can_afford_credits"]:
                    if cr_cost > 0:
                        db.apply_hp_mp_delta(user_id, gold_delta=-cr_cost, character_id=char.get("id"))
                    payment_desc = f"paid {cr_cost} Credits in ritual tribute"
                elif matched_it:
                    db.remove_item(user_id, int(matched_it["id"]))
                    payment_desc = f"offered {matched_it['name']}"
                else:
                    return {"ok": False, "message": t_stat["commune_blocked_reason"], "stage_direction": ""}
                xp_delta = res_gain
                updated_row = db.record_pact_resonance_and_charges(
                    session_id, cur_row["contract_key"], user_id=user_id, patron=patron,
                    xp_delta=xp_delta, current_day=cur_day, clear_breach=True,
                    advance_tithe=True, turn_number=turn_number, conn=c,
                )
                refresh_or_create_tithe_commitment_in_conn(
                    c, session_id, user_id, pid, cur_row["contract_key"],
                    str(cur_row.get("entity_name") or p_disp),
                    (updated_row or {}).get("tithe_schedule") or {},
                    turn_number=turn_number,
                )
            else:
                if t_stat["can_gain_free_resonance_today"]:
                    xp_delta = res_gain
                    meta_u = dict(cur_row.get("metadata") or {})
                    meta_u["last_free_commune_day"] = cur_day
                    c.execute(
                        "UPDATE session_entity_contracts SET metadata_json = ?, updated_at = ? WHERE session_id = ? AND contract_key = ?",
                        (json.dumps(meta_u), time.time(), session_id, cur_row["contract_key"]),
                    )
                db.record_pact_resonance_and_charges(
                    session_id, cur_row["contract_key"], user_id=user_id, patron=patron,
                    xp_delta=xp_delta, current_day=cur_day, clear_breach=False,
                    advance_tithe=False, turn_number=turn_number, conn=c,
                )

            session["_active_astral_patron"] = {"patron_id": pid, "node_id": curr_nid}
            db.update_session(session_id, extra={"_active_astral_patron": session["_active_astral_patron"]})
            st_dir = (
                f"[ENTITY COMMUNION DIRECTIVE]: The protagonist performs a private threshold communion with {p_disp} ({payment_desc})."
                " Unawakened bystanders cannot see or hear it; Awakened companions sense only a faint uncanny pressure."
                f" Portray {p_disp}'s alien, transactional response opening an audience for lore, omens, deepening, or release."
            )
            msg = f"Communed with {p_disp} ({payment_desc})" + (f"; Resonance +{xp_delta}." if xp_delta else ".")
            return {"ok": True, "action": "commune", "message": msg, "stage_direction": st_dir}

        if intent == "pact_haggle":
            if not _is_patron_present_for_turn_action(session, pid):
                return {"ok": False, "message": f"{p_disp} is not present to bargain with.", "stage_direction": ""}
            if _has_haggled_patron(session, pid):
                return {"ok": False, "message": f"You already bargained with {p_disp}.", "stage_direction": ""}
            app_now = evaluate_patron_appraisal(char, patron)["state"]
            chk = action.get("check")
            tier_out = str(
                getattr(chk, "tier", "")
                or (chk.get("tier") if isinstance(chk, Mapping) else "")
                or ""
            ).strip().lower()
            is_ok = bool(
                getattr(chk, "succeeded", getattr(chk, "success", False))
                if not isinstance(chk, Mapping)
                else chk.get("succeeded", chk.get("success", False))
            )
            improved = app_now
            pyrrhic_hit = False
            if tier_out in ("crit_success", "critical_success", "success") or (is_ok and tier_out != "partial_success"):
                if app_now == "disdained":
                    improved = "neutral"
                elif app_now == "neutral":
                    improved = "favored"
            elif tier_out == "partial_success":
                pyrrhic_hit = True
                if app_now == "disdained":
                    improved = "neutral"
            h_map = dict(session.get("pact_haggle_results") or {})
            h_entry: Dict[str, Any] = {
                "attempted": True,
                "tier": tier_out or ("success" if is_ok else "fail"),
                "improved_state": improved,
            }
            if pyrrhic_hit:
                h_entry["pyrrhic"] = True
            h_map[pid] = h_entry
            session["pact_haggle_results"] = h_map
            db.update_session(session_id, extra={"pact_haggle_results": h_map})
            if improved != app_now:
                if cur_row is not None:
                    new_sl, new_hp_lock = compute_tier_locks_for_patron(
                        patron, int(cur_row.get("tier") or 1), improved
                    )
                    meta_h = dict(cur_row.get("metadata") or {})
                    meta_h["max_hp_lock_pct"] = new_hp_lock
                    meta_h["haggle_appraisal_override"] = improved
                    c.execute(
                        """UPDATE session_entity_contracts
                           SET appraisal_state = ?, stat_locks_json = ?, metadata_json = ?, updated_at = ?
                           WHERE session_id = ? AND contract_key = ?""",
                        (
                            improved,
                            json.dumps(new_sl),
                            json.dumps(meta_h),
                            time.time(),
                            session_id,
                            cur_row["contract_key"],
                        ),
                    )
                if pyrrhic_hit:
                    st_dir = f"[PATRON BARGAIN DIRECTIVE]: {p_disp} accepts a grudging, stern concession and shifts its covenant regard to {improved} terms with visible impatience."
                    return {"ok": True, "action": "haggle", "message": f"{p_disp} concedes grudgingly to {improved.title()} terms.", "stage_direction": st_dir}
                st_dir = f"[PATRON BARGAIN DIRECTIVE]: {p_disp} grudgingly acknowledges the protagonist's resolve and softens its covenant regard toward {improved} terms."
                return {"ok": True, "action": "haggle", "message": f"{p_disp} softens its terms to {improved.title()}.", "stage_direction": st_dir}
            if pyrrhic_hit:
                st_dir = f"[PATRON BARGAIN DIRECTIVE]: {p_disp} grants only a faint nod of amusement while holding firm to its standing terms."
                return {"ok": True, "action": "haggle", "message": f"{p_disp} yields no ground despite your effort.", "stage_direction": st_dir}
            st_dir = f"[PATRON BARGAIN DIRECTIVE]: {p_disp} weighs the protagonist's pitch coldly and holds firm to its standing terms."
            return {"ok": True, "action": "haggle", "message": f"{p_disp} holds firm to its terms.", "stage_direction": st_dir}

        if intent in ("pact_seal", "pact_deaths_door"):
            is_dd = intent == "pact_deaths_door"
            if is_dd:
                if pid not in DEATHS_DOOR_PATRON_IDS:
                    return {"ok": False, "message": f"{p_disp} does not answer Death's-Door whispers.", "stage_direction": ""}
                _e_alive_dd = [e for e in (session.get("nearby_enemies") or ()) if isinstance(e, Mapping) and int(e.get("hp", 0) or 0) > 0]
                _cur_hp_dd = int(char.get("hp") or 0)
                _max_hp_dd = max(1, int(char.get("max_hp") or 100))
                if not _e_alive_dd or not (0 < _cur_hp_dd <= max(1, int(_max_hp_dd * 0.20))):
                    return {"ok": False, "message": "Death's-Door lifeline is not available.", "stage_direction": ""}
                req_tier = 1
            else:
                if not _is_patron_present_for_turn_action(session, pid):
                    return {"ok": False, "message": f"{p_disp} is not present to seal a covenant.", "stage_direction": ""}
                req_tier = max(1, min(3, int(action.get("pact_tier") or action.get("tier") or 1)))
            ov_state = _get_haggle_override_state(session, pid)
            extra_meta = {"discovery_channel": "deaths_door" if is_dd else "dwelling_dialogue"}
            if ov_state:
                extra_meta["haggle_appraisal_override"] = ov_state
            try:
                signed = db.sign_entity_contract(
                    session_id, user_id, patron, tier=req_tier,
                    turn_number=turn_number, current_day=cur_day,
                    is_deaths_door=is_dd, extra_metadata=extra_meta,
                )
            except ValueError as exc:
                return {"ok": False, "message": str(exc), "stage_direction": ""}
            tithe_sched = signed.get("tithe_schedule") or {}
            if tithe_sched.get("next_due_day"):
                refresh_or_create_tithe_commitment_in_conn(
                    c, session_id, user_id, pid, signed["contract_key"], p_disp,
                    tithe_sched, turn_number=turn_number,
                )
            if is_dd:
                # Modest emergency surge so answering the whisper matters tactically in live combat.
                applied_to_ledger = False
                if isinstance(outcome, dict) and (
                    outcome.get("_combat_vitals_authoritative") or isinstance(outcome.get("_vitals_ledger"), dict)
                ):
                    raw_vl = outcome.get("_vitals_ledger")
                    if isinstance(raw_vl, dict):
                        target_key = None
                        c_id_val = char.get("id")
                        for vl_k, vl_entry in raw_vl.items():
                            if not isinstance(vl_entry, dict):
                                continue
                            if (c_id_val is not None and str(vl_entry.get("character_id")) == str(c_id_val)) or (
                                vl_entry.get("user_id") is not None and int(vl_entry["user_id"]) == int(user_id)
                            ):
                                target_key = vl_k
                                break
                        if target_key is not None:
                            from mechanics.combat.vitals_ledger import record_vitals_event
                            eff_max_dd = int(raw_vl[target_key].get("effective_max_hp") or char.get("max_hp") or 100)
                            surge = max(12, round(eff_max_dd * 0.15))
                            record_vitals_event(
                                raw_vl,
                                target_key,
                                kind="heal",
                                hp_delta=surge,
                                actor="Death's-Door Pact",
                            )
                            char["hp"] = raw_vl[target_key]["end_hp"]
                            applied_to_ledger = True
                if not applied_to_ledger:
                    surge = max(12, round(int(char.get("max_hp") or 100) * 0.15))
                    db.apply_hp_mp_delta(user_id, hp_delta=surge, character_id=char.get("id"))
                    char["hp"] = min(int(char.get("max_hp") or 100), int(char.get("hp") or 0) + surge)
            st_dir = (
                f"[ENTITY COVENANT SEALED]: {p_disp} binds a new covenant with the protagonist in real time"
                + (" as an emergency lifeline at Death's Door." if is_dd else " after completing the threshold bargain.")
                + " Narrate the visceral physical mark forming without raw numbers."
            )
            return {"ok": True, "action": "seal", "contract": signed, "message": f"Sealed covenant with {p_disp}.", "stage_direction": st_dir}

        if intent == "pact_deepen":
            if not cur_row:
                return {"ok": False, "message": f"No active covenant with {p_disp}.", "stage_direction": ""}
            if not _is_patron_present_for_turn_action(session, pid):
                return {"ok": False, "message": f"{p_disp} is not present to deepen the covenant.", "stage_direction": ""}
            target_t = int(action.get("pact_tier") or action.get("tier") or (int(cur_row.get("tier") or 1) + 1))
            try:
                upgraded = db.upgrade_entity_contract_tier(
                    session_id, user_id, pid, patron, target_tier=target_t, turn_number=turn_number
                )
            except ValueError as exc:
                return {"ok": False, "message": str(exc), "stage_direction": ""}
            st_dir = f"[COVENANT DEEPENED]: {p_disp}'s seal deepens across the protagonist's flesh and presence, anchoring greater power."
            return {"ok": True, "action": "deepen", "contract": upgraded, "message": f"Deepened covenant with {p_disp} to Tier {upgraded['tier']}.", "stage_direction": st_dir}

        if intent == "pact_sever":
            if not cur_row:
                return {"ok": False, "message": f"No active covenant with {p_disp}.", "stage_direction": ""}
            cur_tier = int(cur_row.get("tier") or 1)
            breach = int(cur_row.get("breach_stage") or 0)
            meta = cur_row.get("metadata") if isinstance(cur_row.get("metadata"), Mapping) else {}
            regulated = bool(meta.get("regulated", True))
            channel = str(action.get("pact_channel") or "patron").strip().lower()
            if channel == "shrine_clinic":
                if not _is_at_shrine_or_clinic(session):
                    return {"ok": False, "message": "Cleansing rites require a shrine or clinic.", "stage_direction": ""}
            elif not _is_patron_present_for_turn_action(session, pid):
                return {"ok": False, "message": f"{p_disp} is not present to release.", "stage_direction": ""}
            if cur_tier < 3 and breach == 0 and regulated:
                fee = (80 if channel == "shrine_clinic" else 140) * max(1, cur_tier)
                if int(char.get("gold") or 0) < fee:
                    return {"ok": False, "message": f"Peaceful release requires {fee} Credits.", "stage_direction": ""}
                db.apply_hp_mp_delta(user_id, gold_delta=-fee, character_id=char.get("id"))
                sev = db.sever_entity_contract(session_id, user_id, pid, turn_number=turn_number, mark_spurned=False, conn=c)
                _fulfill_pact_commitments_for_patron_in_conn(
                    c,
                    session_id,
                    pid,
                    str(cur_row.get("entity_name") or p_disp),
                    contract_key=str(cur_row.get("contract_key") or ""),
                )
                session.pop("_active_astral_patron", None)
                db.update_session(session_id, extra={"_active_astral_patron": None})
                st_dir = f"[COVENANT RELEASED]: Through a formal rite, {p_disp} unbinds its covenant and withdraws cleanly."
                return {"ok": True, "action": "sever", "contract": sev, "message": f"Cleanly severed covenant with {p_disp}.", "stage_direction": st_dir}
            boss = spawn_manifestation_exorcism_boss(session_id, session, char, cur_row, patron)
            session.pop("_active_astral_patron", None)
            db.update_session(session_id, extra={"_active_astral_patron": None})
            st_dir = build_pact_turn_stage_direction([
                {"type": "exorcism_spawned", "actor": char.get("name", "You"), "patron_name": p_disp}
            ])
            return {
                "ok": True, "action": "sever_exorcism",
                "message": f"{p_disp} refuses release! Defeat {boss['name']} to sever the covenant!",
                "stage_direction": st_dir,
                "spawned_exorcism_boss": boss,
            }

        return {"ok": False, "message": f"Unsupported pact intent: {intent}.", "stage_direction": ""}

    if conn is not None:
        return _run(conn)
    with db.UnitOfWork() as c:
        return _run(c)


def build_pact_turn_intent_directive(
    action: Mapping[str, Any],
    session: Mapping[str, Any] | None,
    char: Mapping[str, Any] | None,
    *,
    scenario_or_key: Any = None,
) -> str:
    """Build a zero-digit qualitative Z3 pre-turn directive for pact negotiation and provocation intents."""
    if not isinstance(action, Mapping):
        return ""
    intent = str(action.get("intent") or "").strip().lower()
    if intent not in PACT_TURN_INTENTS and intent not in ("pact_ward_glass_blocked", "pact_provoke_wild"):
        return ""
    sess = session if isinstance(session, Mapping) else {}
    ch = char if isinstance(char, Mapping) else {}
    scen_key = str(scenario_or_key or sess.get("scenario") or ch.get("scenario") or "")
    pid = str(action.get("patron_id") or "").strip()
    contained = list(sess.get("contained_anomalies_log") or ())
    patron = get_patron_by_id(pid, scenario_or_key=scen_key, contained_records=contained) if pid else None
    p_disp = _clean_tag_leak_tokens(str((patron or {}).get("display_name") or (patron or {}).get("name") or pid or "the entity"))

    if intent == "pact_commune":
        ok_f, _, _ = validate_pact_turn_intent_feasibility(action, sess, ch, scenario_or_key=scen_key)
        if not ok_f:
            return (
                f"[ENTITY COMMUNION REFUSED]: The attempted communion with {p_disp} fails to take hold—the threshold or required tribute is lacking."
                " Keep prose qualitative without raw numbers, costs, or internal tags."
            )
        return (
            f"[ENTITY COMMUNION DIRECTIVE]: The protagonist performs a private threshold communion with {p_disp}."
            " Unawakened bystanders cannot see or hear it; Awakened companions sense only a faint uncanny pressure."
            f" Portray {p_disp}'s alien, transactional response opening an audience for lore, omens, deepening, or release."
            " Never include numeric stats, costs, percentages, or internal tags."
        )

    if intent == "pact_haggle":
        ok_f, _, _ = validate_pact_turn_intent_feasibility(action, sess, ch, scenario_or_key=scen_key)
        if not ok_f:
            return (
                f"[PATRON BARGAIN REFUSED]: {p_disp} declines to reopen terms here; the covenant standing remains unchanged."
                " Keep prose qualitative without raw numbers."
            )
        chk = action.get("check")
        tier_out = str(
            getattr(chk, "tier", "")
            or (chk.get("tier") if isinstance(chk, Mapping) else "")
            or ""
        ).strip().lower()
        is_ok = bool(
            getattr(chk, "succeeded", getattr(chk, "success", False))
            if not isinstance(chk, Mapping)
            else chk.get("succeeded", chk.get("success", False))
        )
        if tier_out in ("crit_success", "critical_success", "success") or (is_ok and tier_out != "partial_success"):
            return (
                f"[PATRON BARGAIN DIRECTIVE]: The protagonist makes a compelling case before {p_disp}."
                " The entity grudgingly acknowledges their resolve and softens its covenant regard."
                " Keep prose qualitative without raw numbers."
            )
        if tier_out == "partial_success":
            return (
                f"[PATRON BARGAIN DIRECTIVE]: The protagonist presses {p_disp} to a narrow, costly concession."
                " The entity answers with visible impatience and stern, demanding poise."
                " Keep prose qualitative without raw numbers."
            )
        return (
            f"[PATRON BARGAIN DIRECTIVE]: {p_disp} weighs the protagonist's pitch coldly and holds firm to its standing terms."
            " Keep prose qualitative without raw numbers."
        )

    if intent == "pact_seal":
        ok_f, _, _ = validate_pact_turn_intent_feasibility(action, sess, ch, scenario_or_key=scen_key)
        if not ok_f:
            return (
                f"[ENTITY COVENANT REFUSED]: The attempted covenant with {p_disp} fails to bind; the terms remain unsealed."
                " Keep prose qualitative without raw numbers or internal tags."
            )
        return (
            f"[ENTITY COVENANT SEALED]: {p_disp} binds a new covenant with the protagonist after the threshold bargain."
            " Narrate the visceral physical mark forming on the protagonist without raw numbers or internal tags."
        )

    if intent == "pact_deaths_door":
        ok_f, _, _ = validate_pact_turn_intent_feasibility(action, sess, ch, scenario_or_key=scen_key)
        if not ok_f:
            return (
                f"[ENTITY COVENANT REFUSED]: The desperate whisper from {p_disp} finds no hold and fades unanswered."
                " Keep prose qualitative without raw numbers or internal tags."
            )
        return (
            f"[ENTITY COVENANT SEALED]: At the brink of collapse, the protagonist answers {p_disp}'s desperate whisper."
            " Narrate the sudden lifeline and eerie mark searing into place as the battle rages, without raw numbers or internal tags."
        )

    if intent == "pact_deepen":
        ok_f, _, _ = validate_pact_turn_intent_feasibility(action, sess, ch, scenario_or_key=scen_key)
        if not ok_f:
            return (
                f"[COVENANT DEEPENING REFUSED]: {p_disp}'s mark resists deepening; the protagonist lacks sufficient standing or readiness, so the bond remains unchanged."
                " Keep prose qualitative without raw numbers or internal tags."
            )
        return (
            f"[COVENANT DEEPENED]: {p_disp}'s seal deepens across the protagonist's flesh and presence, anchoring greater power."
            " Keep prose qualitative without raw numbers or internal tags."
        )

    if intent == "pact_sever":
        ok_f, kind_f, _ = validate_pact_turn_intent_feasibility(action, sess, ch, scenario_or_key=scen_key)
        if not ok_f:
            return (
                f"[COVENANT RELEASE REFUSED]: The rite cannot unbind {p_disp}—the protagonist lacks the required tribute or standing, and the covenant remains bound."
                " Keep prose qualitative without raw numbers or internal tags."
            )
        if kind_f == "sever_peaceful":
            return (
                f"[COVENANT RELEASED]: Through a formal rite, {p_disp} unbinds its covenant and withdraws cleanly."
                " Keep prose qualitative without raw numbers or internal tags."
            )
        return (
            f"[EXORCISM DUEL]: {p_disp} refuses peaceful release! Its wrath erupts into a manifested duel to sever the covenant."
            " Keep prose qualitative without raw numbers or internal tags."
        )

    if intent == "pact_ward_glass_blocked":
        return (
            "[CONTAINMENT WARD-GLASS]: The reinforced barrier absorbs the blow effortlessly;"
            f" {p_disp} behind the ward-glass remains calm and unharmed."
        )

    if intent == "pact_provoke_wild":
        return (
            f"[PATRON PROVOKED]: Enraged at the assault inside its dwelling, {p_disp} manifests in full combat fury!"
            " Keep prose qualitative without raw numbers or internal tags."
        )

    return ""
