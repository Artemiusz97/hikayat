"""Shared helpers and typed phase state dataclasses for turn social reduction.

Belongs here: age-group helpers, roster-to-contact promotion, impression bonuses, and inter-phase contexts.
Does not belong here: SQLite persistence (`db/`) or FastAPI formatting (`api/`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any

import db


@dataclass
class _SocialPostTurnContext:
    """Explicit mutable phase state threaded across post-turn social reducers."""

    session_id: int
    session: dict[str, Any]
    party: list[Any]
    outcome: dict[str, Any]
    actions: list[Any]
    scen_key: str
    items_gained_by_user: dict[str, Any]
    first_char_id: int
    first_char_name: str
    party_names: set[str] = field(default_factory=set)
    all_scene_npcs: list[Any] = field(default_factory=list)
    quest_linked_lows: set[str] = field(default_factory=set)
    sc_slot: tuple[str, str, str] | None = None
    closed_world_sess: bool = False
    present_npc_names: set[str] = field(default_factory=set)
    overall_check_success: bool = True
    is_player_romantic_action: bool = False
    is_player_intimate_action: bool = False
    is_player_oral_action: bool = False
    is_player_intercourse_action: bool = False
    is_player_confession_action: bool = False
    is_player_affection_action: bool = False
    affection_target_npc: str | None = None
    gift_target_npc: str | None = None
    gift_item_name: str | None = None
    confession_target_npc: str | None = None
    narrative_text: str = ""
    combined_check_text: str = ""
    processed_npcs: set[str] = field(default_factory=set)
    v50_handled_npcs: set[str] = field(default_factory=set)
    v50_pills: list[dict[str, Any]] = field(default_factory=list)
    v50_latest_mood: dict[str, Any] | None = None
    v50_turn_num: int = 1
    deferred_tail_writes: list[Any] | None = None
    pending_passive_ops: list[tuple[str, Any]] = field(default_factory=list)
    seasonal_context: dict[str, Any] | None = None
    _seasonal_context_loaded: bool = False
    cached_player_inventory: list[Any] | None = None
    _player_inventory_loaded: bool = False


@dataclass
class _NpcRelUpdatePrep:
    """Per-NPC affinity/disclosure state passed from contact updates to milestones/ripples."""

    rel: dict[str, Any]
    npc_name: str
    n_low: str
    contact: dict[str, Any] | None
    existing_wr: dict[str, Any] | None
    delta: int
    is_child_target: bool
    traits: list[Any]
    prefs: list[Any]
    track: str
    existing_track: str
    intercourse_exp: Any
    oral_exp: Any
    milestone_ev: str
    custom_summary: Any
    is_confession_target_npc: bool
    app_dict: dict[str, Any]


def _resolve_social_npc_age_group(
    *,
    contact: dict[str, Any] | None = None,
    entity: dict[str, Any] | None = None,
    roster_entry: dict[str, Any] | None = None,
    rel: dict[str, Any] | None = None,
    scen_key: str = "",
) -> str:
    """Resolves canonical 6-tier age_group across contact/roster/entity/rel payloads."""
    import mechanics.characters.rosters.roster_tags as _rt

    race_hint = ""
    grade_hint = ""
    role_hint = ""
    num_age: Any = None
    for src in (contact, roster_entry, entity, rel):
        if not isinstance(src, dict):
            continue
        binfo = src.get("basic_info") if isinstance(src.get("basic_info"), dict) else {}
        for cand in (src.get("age_group"), binfo.get("age_group")):
            norm = _rt.normalize_age_group(cand)
            if norm:
                return norm
        if not race_hint:
            race_hint = str(src.get("race") or binfo.get("race") or "")
        if not grade_hint:
            grade_hint = str(src.get("grade") or binfo.get("grade") or "")
        if not role_hint:
            role_hint = str(src.get("role") or src.get("occupation") or binfo.get("role") or binfo.get("occupation") or "")
        if num_age is None:
            for a_cand in (src.get("age"), binfo.get("age")):
                if a_cand not in (None, "", "None", "Unknown"):
                    num_age = a_cand
                    break
    if num_age is not None:
        inferred = _rt.age_group_from_numeric_age(num_age, race=race_hint)
        if inferred:
            return inferred
    if role_hint or grade_hint or scen_key:
        return _rt.derive_age_group(grade=grade_hint, role=role_hint, scen_key=scen_key)
    return ""


def _is_child_npc_for_social(
    *,
    contact: dict[str, Any] | None = None,
    entity: dict[str, Any] | None = None,
    roster_entry: dict[str, Any] | None = None,
    rel: dict[str, Any] | None = None,
    scen_key: str = "",
) -> bool:
    """True strictly when an NPC resolves to age_group='child' (never checks household_role)."""
    import mechanics.characters.rosters.roster_tags as _rt

    return _rt.is_child_age_group(
        _resolve_social_npc_age_group(
            contact=contact,
            entity=entity,
            roster_entry=roster_entry,
            rel=rel,
            scen_key=scen_key,
        )
    )


def _promote_roster_npc_to_contact(
    session_id: int,
    first_char_id: int,
    npc_name: str,
    wr_entry: dict[str, Any],
    *,
    reason: str,
    has_contact_info: bool,
    turn_num: int,
    rel_binfo: dict[str, Any] | None = None,
    track: str = "platonic",
    traits: list | None = None,
    prefs: list | None = None,
    race: str = "",
    gender: str = "",
    appearance: dict | None = None,
    rom_mem: str | None = None,
    gen_mem: str | None = None,
    narrative_text: str = "",
    discovered_slot: tuple[str, str, str] | None = None,
) -> dict[str, Any] | None:
    """Promote a `world_roster` NPC into `contacts` and sync delta-free profile/memory fields."""

    promoted_row = db.promote_world_roster_to_contact(
        session_id,
        first_char_id,
        wr_entry.get("name") or npc_name,
        reason=reason,
        has_contact_info=has_contact_info,
        turn_number=turn_num,
        narrative_text=narrative_text,
        discovered_slot=discovered_slot,
    )
    if not promoted_row:
        return None
    prom_binfo = promoted_row.get("basic_info") if isinstance(promoted_row.get("basic_info"), dict) else {}
    binfo_covered = all(
        prom_binfo.get(k) == v
        for k, v in (rel_binfo or {}).items()
        if v not in (None, "", [], {})
    )
    prom_traits = {
        str(t).strip().lower()
        for t in (promoted_row.get("unlocked_traits") or [])
        if str(t or "").strip()
    }
    traits_covered = all(
        str(t).strip().lower() in prom_traits
        for t in (traits or [])
        if str(t or "").strip()
    )
    prom_prefs = {
        str(p).strip().lower()
        for p in (promoted_row.get("preferences") or [])
        if str(p or "").strip()
    }
    prefs_covered = all(
        str(p).strip().lower() in prom_prefs
        for p in (prefs or [])
        if str(p or "").strip()
    )
    prom_app = promoted_row.get("appearance") if isinstance(promoted_row.get("appearance"), dict) else {}
    app_covered = (not appearance) or all(
        prom_app.get(k) == v
        for k, v in (appearance or {}).items()
        if v not in (None, "", [], {})
    )
    if (
        binfo_covered
        and traits_covered
        and prefs_covered
        and app_covered
        and not rom_mem
        and not gen_mem
        and track == "platonic"
        and (not race or promoted_row.get("race"))
        and (not gender or promoted_row.get("gender"))
    ):
        return promoted_row
    return db.upsert_contact(
        session_id=session_id,
        character_id=first_char_id,
        npc_id=promoted_row.get("npc_id") or npc_name,
        name=promoted_row.get("name") or npc_name,
        basic_info=rel_binfo if rel_binfo else None,
        delta_score=0,
        track=track,
        new_traits=traits or [],
        new_preferences=prefs or [],
        race=race,
        gender=gender,
        appearance=appearance if appearance else None,
        new_memory=rom_mem,
        new_general_memory=gen_mem,
        narrative_text=narrative_text,
    )


def _extract_player_inventory_for_social(
    session: dict | None,
    party: list | None,
) -> list:
    inv: list = []
    if party:
        first_entry = party[0]
        if isinstance(first_entry, (tuple, list)) and len(first_entry) > 1 and isinstance(first_entry[1], list):
            inv = first_entry[1]
        else:
            p_char = first_entry[0] if isinstance(first_entry, (tuple, list)) else first_entry
            if isinstance(p_char, dict):
                if isinstance(p_char.get("inventory"), list):
                    inv = p_char["inventory"]
                elif p_char.get("user_id"):
                    try:
                        inv = db.get_inventory(int(p_char["user_id"])) or []
                    except Exception:
                        inv = []
    elif isinstance(session, dict):
        p_char = session.get("player_character")
        if isinstance(p_char, dict):
            if isinstance(p_char.get("inventory"), list):
                inv = p_char["inventory"]
            elif p_char.get("user_id"):
                try:
                    inv = db.get_inventory(int(p_char["user_id"])) or []
                except Exception:
                    inv = []
    return inv


def resolve_player_outfit_social_context(
    session: dict | None,
    party: list | None,
    *,
    venue_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute Outfit Cohesion (+5 Energy / +1 Vibe) and Armor Visibility (-5 Energy / -1 Vibe / +8 Intimidate)."""
    from mechanics.items.clothing import evaluate_outfit_cohesion

    inv = _extract_player_inventory_for_social(session, party)
    eff_venue: dict[str, Any] = dict(venue_context) if isinstance(venue_context, dict) else {}
    if not eff_venue and isinstance(session, dict):
        eff_venue = {
            "location": session.get("current_location") or "",
            "node_id": session.get("current_node_id") or "",
            "scenario": session.get("scenario") or "",
        }
    cohesion = evaluate_outfit_cohesion(inv, venue_context=eff_venue or None)
    if isinstance(session, dict):
        session["_player_outfit_cohesion"] = dict(cohesion)
    return cohesion


def _resolve_player_social_impression_bonus(
    session: dict | None,
    party: list | None,
    target_npc_name: str = "",
    *,
    seasonal_ctx: dict[str, Any] | None = None,
) -> tuple[int, str]:
    """
    Computes additive social/date affinity impression bonus from:
    1. Player's equipped Tier 2 (+2) or Tier 1 (+4) civilian fashion/accessories (`clothing.py`).
    2. Active Love Hotel suite ambiance (`Mirrored Velvet Suite` +1, `Rooftop Jacuzzi Suite` +3).
    3. Active festival attire bonus and outdoor duo umbrella sharing.
    Outfit Cohesion and overt armor penalties are evaluated separately via `resolve_player_outfit_social_context`
    so the +4 raw affinity cap remains intact.
    """
    from mechanics.characters.physical_state import canonical_actor_key, find_player_actor_key
    from mechanics.items.clothing import get_equipped_clothing_affinity_bonus

    total_bonus = 0
    reasons_parts: list[str] = []

    inv = _extract_player_inventory_for_social(session, party)

    player_phys: dict[str, Any] | None = None
    if isinstance(session, dict):
        sid_phys = int(session.get("id") or 0)
        raw_phys = session.get("physical_state")
        if isinstance(raw_phys, str) and raw_phys.strip().startswith("{"):
            try:
                raw_phys = json.loads(raw_phys)
            except (TypeError, ValueError):
                raw_phys = None
        if not (isinstance(raw_phys, dict) and (raw_phys.get("actors") or raw_phys.get("clothing") or raw_phys.get("garments"))) and sid_phys > 0:
            try:
                raw_phys = db.get_session_physical_state(sid_phys)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                raw_phys = None
        if isinstance(raw_phys, dict):
            actors_map = raw_phys.get("actors")
            if isinstance(actors_map, dict) and actors_map:
                p_key = find_player_actor_key(actors_map, party=party, session_id=sid_phys)
                if p_key and isinstance(actors_map.get(p_key), dict):
                    player_phys = dict(actors_map[p_key])
                    player_phys["intimate_contact"] = raw_phys.get(
                        "intimate_contact",
                        player_phys.get("intimate_contact", "none"),
                    )
            elif "clothing" in raw_phys or "garments" in raw_phys or "intimate_contact" in raw_phys:
                player_phys = dict(raw_phys)

    outfit_bonus, outfit_name = get_equipped_clothing_affinity_bonus(inv, physical_state=player_phys)
    if outfit_bonus > 0:
        total_bonus += outfit_bonus
        reasons_parts.append(f"Stylish outfit: {outfit_name}")

    resolve_player_outfit_social_context(session, party)

    if isinstance(session, dict):
        loc_probe = f"{session.get('current_node_id', '')} {session.get('current_location', '')}".lower()
        if "sub_love_hotel_jacuzzi" in loc_probe or "rooftop jacuzzi suite" in loc_probe:
            total_bonus += 3
            reasons_parts.append("Rooftop Jacuzzi Suite ambiance")
        elif "sub_love_hotel_mirrored" in loc_probe or "mirrored velvet suite" in loc_probe:
            total_bonus += 1
            reasons_parts.append("Mirrored Velvet Suite ambiance")

        sid_imp = int(session.get("id") or 0)
        if sid_imp > 0 or seasonal_ctx is not None:
            try:
                if seasonal_ctx is not None:
                    s_ctx = seasonal_ctx
                else:
                    from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

                    s_ctx = resolve_session_seasonal_mechanics_context(
                        sid_imp,
                        session,
                        present_npcs=session.get("current_npcs"),
                        party=party,
                        inventory_items=inv,
                    )
                fest_imp = int(
                    (s_ctx.get("player_comfort") or {}).get("festival_impression_bonus")
                    or (s_ctx.get("player_comfort") or {}).get("festival_cha_bonus")
                    or 0
                )
                if fest_imp > 0:
                    total_bonus += fest_imp
                    reasons_parts.append("Festival attire charm")

                duo = s_ctx.get("duo_umbrella") or {}
                if duo.get("shared") and not s_ctx.get("is_indoor") and not s_ctx.get("is_temporal_stasis"):
                    sh_name = str(duo.get("sheltered_npc_name") or "").strip()
                    sh_key = str(duo.get("sheltered_npc_key") or "").strip()
                    target_ck = canonical_actor_key(target_npc_name) if target_npc_name else ""
                    matches_target = (
                        not target_ck
                        or target_ck in {canonical_actor_key(sh_name), canonical_actor_key(sh_key)}
                    )
                    if matches_target:
                        duo_b = min(1, max(0, int(duo.get("social_mood_bonus") or 1)))
                        if duo_b > 0:
                            total_bonus += duo_b
                            reasons_parts.append("Shared umbrella warmth")
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass

    return total_bonus, " + ".join(reasons_parts)

