"""Pure Layer-2 Patron NPC actor builders, Astral Communion presence, and Z2/Z3 directives.

Belongs here: converting a Patron definition (dwelling-bound, Crimson Auction rotating lot,
captured specimen, or Sanctuary Astral Communion projection) into a strictly non-contact
`anomaly_entity` scene NPC dict, plus zero-digit qualitative voice & contention prompt cues.
Does not belong here: SQLite queries (`db/`), FastAPI (`api/`), or TurnService loops.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping

from .appraisal import evaluate_patron_appraisal
from .catalog import (
    apply_patron_variant_and_locale,
    get_patron_by_id,
    is_patron_allowed_in_scenario,
)
from .dwellings import resolve_weekly_auction_cage_patron_id
from .formatting import _clean_tag_leak_tokens


def is_patron_entity_actor(actor: Any) -> bool:
    """Return True if an NPC/contact dict represents an interactive Entity Patron."""
    if not isinstance(actor, Mapping):
        return False
    basic = actor.get("basic_info") if isinstance(actor.get("basic_info"), Mapping) else {}
    for src in (actor, basic):
        if src.get("is_patron_entity") or src.get("is_astral_communion"):
            return True
        if str(src.get("role") or "").strip().lower() in (
            "entity patron",
            "contained entity patron",
            "astral patron presence",
        ):
            return True
    return False


def resolve_dwelling_patron_id(
    node_state: Mapping[str, Any] | None,
    *,
    session_id: int,
    current_day: int,
    rotation_pool: Iterable[str] = (),
) -> str:
    """Resolve which Patron occupies an `is_patron_dwelling` room right now."""
    if not isinstance(node_state, Mapping) or not node_state.get("is_patron_dwelling"):
        return ""
    fixed_pid = str(node_state.get("patron_id") or "").strip()
    if fixed_pid:
        return fixed_pid
    cage_slot = node_state.get("auction_cage_slot")
    if cage_slot is not None:
        try:
            slot_idx = int(cage_slot)
        except (TypeError, ValueError):
            return ""
        return resolve_weekly_auction_cage_patron_id(
            int(session_id or 0),
            int(current_day or 1),
            slot_idx,
            list(rotation_pool),
        )
    return ""


def build_patron_npc_actor(
    patron: Mapping[str, Any],
    *,
    char: Mapping[str, Any] | None = None,
    is_containment_chamber: bool = False,
    is_astral_communion: bool = False,
    is_bound_to_player: bool = False,
    bound_contract_row: Mapping[str, Any] | None = None,
    is_spurned: bool = False,
    exclusive_tier3_holder: str = "",
    scenario_or_key: Any = None,
    lang: str = "en",
) -> Dict[str, Any]:
    """Build a first-class interactive, strictly non-contact Patron NPC dict for scene staging."""
    enriched = apply_patron_variant_and_locale(dict(patron), scenario_or_key=scenario_or_key, lang=lang)
    pid = str(enriched.get("patron_id") or "").strip()
    disp_name = _clean_tag_leak_tokens(str(enriched.get("display_name") or enriched.get("name") or pid))
    disp_title = _clean_tag_leak_tokens(str(enriched.get("display_title") or enriched.get("title") or "Anomalous Entity"))
    appraisal = evaluate_patron_appraisal(dict(char or {}), enriched)
    vis = enriched.get("visuals") or {}
    tell_prose = _clean_tag_leak_tokens(str(vis.get("rest_tell_prose") or "an eerie covenant stillness"))
    role_lbl = (
        "Astral Patron Presence"
        if is_astral_communion
        else ("Contained Entity Patron" if is_containment_chamber else "Entity Patron")
    )
    bound_tier = int((bound_contract_row or {}).get("tier") or 0) if is_bound_to_player else 0
    breach_stage = int((bound_contract_row or {}).get("breach_stage") or 0) if is_bound_to_player else 0

    return {
        "name": disp_name,
        "npc_id": f"patron_npc_{pid}",
        "role": role_lbl,
        "title": disp_title,
        "description": _clean_tag_leak_tokens(str(enriched.get("summary") or disp_title)),
        "npc_type": "anomaly",
        "social_role_type": "anomaly",
        "anomalous_npc_tag": "anomaly_entity",
        "is_anomalous_entity": True,
        "is_patron_entity": True,
        "can_befriend": False,
        "can_add_contact": False,
        "can_recruit": False,
        "patron_id": pid,
        "codex_id": str(enriched.get("codex_id") or ""),
        "element": str(enriched.get("element") or "aether"),
        "synergy_stat": str(enriched.get("synergy_stat") or "INT"),
        "is_containment_chamber": bool(is_containment_chamber and not is_astral_communion),
        "is_astral_communion": bool(is_astral_communion),
        "astral_private": bool(is_astral_communion),
        "is_bound_to_player": bool(is_bound_to_player),
        "bound_tier": bound_tier,
        "breach_stage": breach_stage,
        "is_spurned": bool(is_spurned),
        "exclusive_tier3_holder": str(exclusive_tier3_holder or "").strip(),
        "appraisal_state": str(appraisal.get("state") or "neutral"),
        "appraisal_quote": _clean_tag_leak_tokens(str(appraisal.get("quote") or "")),
        "rest_tell_prose": tell_prose,
        "status_effects": ["Bound Covenant" if is_bound_to_player else ("Astral Echo" if is_astral_communion else "Present")],
        "stage_role": "dialogue_partner" if is_astral_communion else "patron_entity",
        "attention_ring": "ring_1_active_partner",
        "basic_info": {
            "role": role_lbl,
            "anomalous_npc_tag": "anomaly_entity",
            "is_anomalous_entity": True,
            "is_patron_entity": True,
            "patron_id": pid,
        },
    }


def build_patron_scene_directives(
    patron_npcs: Iterable[Mapping[str, Any]],
    *,
    current_minute: int = 480,
    scenario_or_key: Any = None,
) -> List[str]:
    """Emit zero-digit qualitative Z2/Z3 stage directives for staged Patron NPCs."""
    directives: List[str] = []
    min_val = int(current_minute or 480) % 1440
    is_dusk_or_after_school = min_val >= 940 or min_val < 360  # 15:40 onward or pre-dawn

    for npc in patron_npcs or ():
        if not isinstance(npc, Mapping) or not npc.get("is_patron_entity"):
            continue
        pid = str(npc.get("patron_id") or "").strip()
        name = _clean_tag_leak_tokens(str(npc.get("name") or pid or "the entity"))
        patron = get_patron_by_id(pid, scenario_or_key=scenario_or_key) or {}
        if patron and not is_patron_allowed_in_scenario(patron, scenario_or_key):
            continue
        quote = _clean_tag_leak_tokens(str(npc.get("appraisal_quote") or ""))
        app_state = str(npc.get("appraisal_state") or "neutral")
        parts: List[str] = [
            f"[PATRON ENTITY PRESENT — {name}]: Alien, non-human covenant patron ({app_state} regard for the protagonist)."
            " STRICT SOCIAL LOCK: Never treat it as a friend, classmate, contact, or romance target; keep its voice eerie, detached, and transactional."
        ]
        if npc.get("is_astral_communion"):
            parts.append(
                "PRIVATE THRESHOLD COMMUNION: Speaking internally through the protagonist's covenant mark."
                " Unawakened civilians in the room cannot see or hear it (do NOT trigger civilian panic)."
                " Awakened companions sense only a faint uncanny pressure."
            )
        elif npc.get("is_containment_chamber"):
            parts.append(
                "WARD-SEALED CONTAINMENT: Separated from the protagonist by thick reinforced ward-glass and intercom;"
                " physical melee or casual touch cannot pass the barrier unless an exorcism duel shatters the seal."
            )
        else:
            parts.append(
                "PARLEY-FIRST DWELLING: The entity watches calmly from its isolated domain, preferring a bargain over violence unless deliberately attacked."
            )

        if pid in ("patron_1540_clocktower_fiend", "patron_13th_step_mirror_double", "patron_arterial_stitch_nurse") and is_dusk_or_after_school:
            parts.append("AFTER-HOURS RESONANCE: The campus stillness deepens its presence with heightened eerie atmosphere.")

        vip_holder = _clean_tag_leak_tokens(str(npc.get("exclusive_tier3_holder") or ""))
        if vip_holder:
            parts.append(
                f"EXCLUSIVE CORE CONTENTION: Its supreme covenant core is currently bound to {vip_holder};"
                " in dialogue, the entity explicitly names or hints at that rival vessel while remaining open to lesser terms."
            )

        if patron.get("bound_gear"):
            slot_lbl = _clean_tag_leak_tokens(str((patron.get("bound_gear") or {}).get("slot") or "equipment slot"))
            parts.append(
                f"SYMBIOTIC BINDING NOTE: Deepening or sealing this pact physically grafts an entity-bound armament onto the bearer's {slot_lbl}."
            )

        if quote:
            parts.append(f"Voice cue: \"{quote}\"")

        directives.append(" ".join(parts))

    return directives
