"""Layer-2 Workshop Spellcraft Engine (Inscribe Rune, Reforge Rune, Commission Grimoire).

Pure Layer-2 module: depends only on ``mechanics.magic.spells`` and stdlib.
Never imports ``db/``, ``services/``, ``api/``, or ``fastapi``.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
from typing import Any, Mapping

from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

from .arts import ARCANE_ARTS, canonicalize_art, resolve_spell_system_mode
from .catalog import (
    METAMAGIC_RUNES,
    RUNE_BUDGET_BY_TIER,
    canonicalize_spell_id,
    is_rune_compatible_with_spell,
)
from .procedural import generate_procedural_spell
from .registry import SPELL_REGISTRY, _hydrate_spell_metadata, get_spell

SPELLCRAFT_ACTIONS: tuple[str, ...] = (
    "inscribe_rune",
    "reforge_rune",
    "commission_grimoire",
)

INSCRIBE_COSTS_BY_TIER: dict[int, int] = {
    3: 90,
    2: 180,
    1: 320,
}

REFORGE_COSTS_BY_TIER: dict[int, int] = {
    3: 45,
    2: 90,
    1: 160,
}

COMMISSION_COSTS_BY_TIER: dict[int, int] = {
    3: 120,
    2: 340,
    1: 950,
}

_PHONE_MERCHANT_TYPES: frozenset[str] = frozenset({
    "online_general",
    "online_delivery",
    "school_mart",
    "online_merchant",
})

_NON_WORKSHOP_MERCHANT_TYPES: frozenset[str] = frozenset({
    "food_merchant",
    "cafe_merchant",
    "restaurant_merchant",
    "convenience_merchant",
    "potion_merchant",
    "gift_merchant",
    "nightclub_merchant",
    "student_merchant",
    "bazaar_foxfire_tea_stall",
    "bazaar_cempaka_kuih_stall",
})

_NON_SPELLCRAFT_SPECIALIST_TYPES: frozenset[str] = (
    _PHONE_MERCHANT_TYPES
    | _NON_WORKSHOP_MERCHANT_TYPES
    | frozenset({
        "weapon_merchant",
        "armor_merchant",
        "clothes_merchant",
        "accessories_merchant",
        "brand_clothes_merchant",
        "adult_store_merchant",
        "ranger_station_outfitter",
        "school_merchant",
    })
)

_MASTER_FACTION_ARCHETYPES: frozenset[str] = frozenset({
    "public_agency",
    "private_agency_1",
    "private_agency_2",
    "monastic_order",
    "cult_faction",
    "clandestine_faction",
})

_SPELLCRAFT_BASE_MERCHANT_TYPES: frozenset[str] = frozenset({
    "magic_merchant",
    "spellbook_merchant",
    "general_merchant",
})

_SPELLCRAFT_FACTION_MERCHANT_TYPES: frozenset[str] = frozenset({
    "faction_quartermaster",
    "quartermaster",
    "faction_merchant",
    "faction_vendor",
    "guild_merchant",
    "guild_quartermaster",
    "sanctum_merchant",
    "monastic_quartermaster",
    "arcane_merchant",
})


def _parse_skill_progress(char: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(char, Mapping):
        return {}
    raw = char.get("skill_progress")
    if isinstance(raw, Mapping):
        return copy.deepcopy(dict(raw))
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _write_skill_progress(char: dict[str, Any], progress: dict[str, Any]) -> None:
    if isinstance(char.get("skill_progress"), str):
        char["skill_progress"] = json.dumps(progress)
    else:
        char["skill_progress"] = progress


def _parse_learned_spells(char: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(char, Mapping):
        return []
    raw = char.get("learned_spells")
    if isinstance(raw, list):
        return [str(s) for s in raw if s]
    if isinstance(raw, (tuple, set)):
        return [str(s) for s in raw if s]
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(s) for s in parsed if s]
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return []


def _write_learned_spells(char: dict[str, Any], spells: list[str]) -> None:
    if isinstance(char.get("learned_spells"), str):
        char["learned_spells"] = json.dumps(spells)
    else:
        char["learned_spells"] = spells


def _resolve_scenario_input(session: Mapping[str, Any] | None, char: Mapping[str, Any] | None) -> Any:
    if isinstance(session, Mapping) and (
        session.get("scenario") is not None
        or session.get("tags") is not None
        or session.get("combinator_genres") is not None
        or session.get("genre") is not None
    ):
        return session
    if isinstance(char, Mapping) and char.get("scenario") is not None:
        return char.get("scenario")
    return "fantasy"


def _is_spellcraft_enabled(
    *,
    session: Mapping[str, Any] | None,
    char: Mapping[str, Any] | None,
    merchant_type: str | None,
    is_master_venue: bool,
    is_phone_shop: bool,
) -> tuple[bool, str, str]:
    scen_in = _resolve_scenario_input(session, char)
    spell_mode = resolve_spell_system_mode(scen_in)
    mtype = str(merchant_type or "").strip().lower()

    if is_phone_shop or mtype in _PHONE_MERCHANT_TYPES:
        return False, spell_mode, "Spellcraft is unavailable via phone or online stores."
    if spell_mode != "arcane":
        return False, spell_mode, "Workshop Spellcraft is only available in arcane magic settings."

    merch_meta = (session.get("merchant") if isinstance(session, Mapping) else None) or {}
    fac_arch = str(
        (merch_meta.get("shop_faction_archetype") if isinstance(merch_meta, Mapping) else "")
        or ""
    ).strip().lower()
    is_fac_qm = bool(isinstance(merch_meta, Mapping) and merch_meta.get("is_faction_quartermaster"))

    if mtype in _SPELLCRAFT_BASE_MERCHANT_TYPES:
        return True, spell_mode, ""
    if (is_fac_qm or fac_arch in _MASTER_FACTION_ARCHETYPES) and mtype not in _NON_WORKSHOP_MERCHANT_TYPES:
        return True, spell_mode, ""
    if is_master_venue and mtype in _SPELLCRAFT_FACTION_MERCHANT_TYPES:
        return True, spell_mode, ""
    if is_master_venue and mtype not in _NON_SPELLCRAFT_SPECIALIST_TYPES and not mtype:
        return True, spell_mode, ""

    return False, spell_mode, "This venue does not offer arcane Spellcraft services."


def _deterministic_rng(*parts: Any) -> tuple[random.Random, str]:
    payload = json.dumps(parts, sort_keys=True, default=str)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return random.Random(digest), digest


def _resolve_spell_def(
    spell_id: str | None,
    *,
    session: Mapping[str, Any] | None = None,
    char: Mapping[str, Any] | None = None,
) -> tuple[str, dict[str, Any] | None]:
    raw = str(spell_id or "").strip()
    if not raw:
        return "", None
    canon = canonicalize_spell_id(raw)
    for container in (session, char):
        if isinstance(container, Mapping):
            proc_map = container.get("procedural_spells")
            if isinstance(proc_map, Mapping):
                for k in (canon, raw):
                    if k and isinstance(proc_map.get(k), Mapping):
                        return canon, copy.deepcopy(dict(proc_map[k]))
    sp = get_spell(canon) or get_spell(raw)
    if isinstance(sp, Mapping):
        return str(sp.get("id") or canon), copy.deepcopy(dict(sp))
    return canon, None


def _is_spellcraft_eligible_spell(canon_id: str, spell_def: Mapping[str, Any] | None) -> bool:
    if not canon_id or not isinstance(spell_def, Mapping):
        return False
    if canon_id.startswith(("awk_", "pact_", "spirit_summon_")):
        return False
    if spell_def.get("anomalous_only") or spell_def.get("is_awakened_innate") or spell_def.get("is_pact_skill"):
        return False
    if spell_def.get("is_ultimate") and int(spell_def.get("pip_cost", 0) or 0) > 0:
        return False
    return True


def _get_effective_actor_runes(
    canon_id: str,
    spell_def: Mapping[str, Any],
    skill_progress: Mapping[str, Any],
) -> list[str]:
    inscribed = skill_progress.get("inscribed_spell_runes")
    if isinstance(inscribed, Mapping):
        for k in (canon_id, str(spell_def.get("id") or "")):
            if k and isinstance(inscribed.get(k), (list, tuple)):
                return [str(r).strip().lower() for r in inscribed[k] if str(r or "").strip()]
    base_raw = spell_def.get("runes") if isinstance(spell_def.get("runes"), (list, tuple)) else spell_def.get("affixes")
    if isinstance(base_raw, (list, tuple)):
        seen: list[str] = []
        for r in base_raw:
            r_low = str(r or "").strip().lower()
            if r_low and r_low not in seen:
                seen.append(r_low)
        return seen
    return []


def _get_reforge_count(canon_id: str, skill_progress: Mapping[str, Any]) -> int:
    counts = skill_progress.get("spell_reforge_counts")
    if isinstance(counts, Mapping):
        try:
            return max(0, int(counts.get(canon_id, 0) or 0))
        except (TypeError, ValueError):
            return 0
    return 0


def _build_rune_offers(
    *,
    session_id: int,
    char_id: int,
    canon_id: str,
    spell_def: Mapping[str, Any],
    current_runes: list[str],
    action: str,
    reforge_count: int,
) -> tuple[list[dict[str, Any]], str]:
    tier = max(1, min(3, int(spell_def.get("tier") or 3)))
    rune_cap = int(RUNE_BUDGET_BY_TIER.get(tier, 1) or 1)
    if action == "inscribe_rune" and len(current_runes) >= rune_cap:
        return [], "Spell has reached its maximum rune capacity for this tier."
    if action == "reforge_rune" and not current_runes:
        return [], "Spell has no inscribed runes to reforge."

    excluded = set(current_runes)
    candidates = [
        r_id
        for r_id in METAMAGIC_RUNES
        if r_id not in excluded and is_rune_compatible_with_spell(r_id, spell_def)
    ]
    if not candidates:
        return [], "No additional compatible metamagic runes remain for this spell."

    rng, _ = _deterministic_rng(session_id, char_id, canon_id, action, reforge_count)
    pick_count = min(3, len(candidates))
    sampled = rng.sample(candidates, pick_count)
    cost = (
        INSCRIBE_COSTS_BY_TIER.get(tier, 90)
        if action == "inscribe_rune"
        else REFORGE_COSTS_BY_TIER.get(tier, 45)
    )
    offers: list[dict[str, Any]] = []
    for rune_id in sampled:
        r_meta = METAMAGIC_RUNES[rune_id]
        offers.append({
            "choice_key": f"{action}:{canon_id}:{rune_id}",
            "rune_id": rune_id,
            "name": r_meta["name"],
            "type": r_meta["type"],
            "description": r_meta["description"],
            "cost": cost,
            "tier": tier,
        })
    return offers, ""


def _normalize_commission_filters(tier: Any, art: str | None, element: str | None) -> tuple[int, str, str]:
    try:
        eff_tier = int(3 if tier is None else tier)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid grimoire tier '{tier}'.") from exc
    if eff_tier not in (1, 2, 3):
        raise ValueError(f"Grimoire tier must be 1, 2, or 3 (got {eff_tier}).")

    raw_art = str(art or "any").strip().lower()
    if raw_art in ("", "any", "random"):
        eff_art = "any"
    else:
        eff_art = canonicalize_art(raw_art)
        if eff_art not in ARCANE_ARTS:
            raise ValueError(f"Unsupported Arcane Art '{art}'.")

    raw_elem = str(element or "any").strip().lower()
    if raw_elem in ("", "any", "random"):
        eff_element = "any"
    else:
        eff_element = resolve_canonical_element(raw_elem)
        if eff_element not in CANONICAL_ELEMENTS:
            raise ValueError(f"Unsupported element '{element}'.")

    return eff_tier, eff_art, eff_element


def _build_commission_offers(
    *,
    session_id: int,
    char_id: int,
    scenario: Any,
    is_master_venue: bool,
    tier: int,
    art: str,
    element: str,
    commission_count: int,
) -> tuple[list[dict[str, Any]], str]:
    if tier == 1 and not is_master_venue:
        return [], "Master Tier 1 commissioning requires a Master magic or faction venue."

    rng, digest = _deterministic_rng(session_id, char_id, tier, art, element, commission_count)
    cost = COMMISSION_COSTS_BY_TIER.get(tier, 120)

    if art == "any":
        if element == "psychic":
            art_choices = ["noetics", "conduit", "bane"]
        else:
            art_choices = rng.sample(list(ARCANE_ARTS), 3)
    else:
        art_choices = [art, art, art]

    if element == "any":
        elem_choices = rng.sample(list(CANONICAL_ELEMENTS), 3)
    else:
        elem_choices = [element, element, element]

    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    offers: list[dict[str, Any]] = []
    for idx in range(3):
        offer_art = art_choices[idx]
        offer_elem = elem_choices[idx]
        if offer_art == "noetics" and element == "any" and idx == 0:
            offer_elem = "psychic"

        chosen_spell: dict[str, Any] | None = None
        for attempt in range(12):
            sub_seed = f"{digest}:offer:{idx}:{attempt}"
            cand = generate_procedural_spell(
                scenario=str(scenario if isinstance(scenario, str) else ((scenario or {}).get("scenario") or "fantasy")),
                tier=tier,
                art=offer_art,
                element=offer_elem,
                seed=sub_seed,
            )
            cid = str(cand.get("id") or "")
            cname = str(cand.get("name") or "")
            if cid and cid not in seen_ids and cname not in seen_names:
                chosen_spell = cand
                seen_ids.add(cid)
                seen_names.add(cname)
                break
        if chosen_spell is None:
            chosen_spell = generate_procedural_spell(
                scenario=str(scenario if isinstance(scenario, str) else ((scenario or {}).get("scenario") or "fantasy")),
                tier=tier,
                art=offer_art,
                element=offer_elem,
                seed=f"{digest}:fallback:{idx}",
            )
            base_id = str(chosen_spell.get("id") or f"proc_{offer_art}_t{tier}")
            while base_id in seen_ids:
                base_id = f"{base_id}_{idx}"
            chosen_spell["id"] = base_id
            seen_ids.add(base_id)

        offers.append({
            "choice_key": f"commission:{idx}:{chosen_spell['id']}",
            "spell_id": chosen_spell["id"],
            "name": chosen_spell["name"],
            "tier": tier,
            "art": chosen_spell.get("art", offer_art),
            "element": chosen_spell.get("canonical_element") or resolve_canonical_element(chosen_spell.get("damage_type") or offer_elem),
            "discipline": chosen_spell.get("discipline", "attack"),
            "mp_cost": int(chosen_spell.get("mp_cost") or 0),
            "runes": list(chosen_spell.get("runes") or []),
            "cost": cost,
            "description": chosen_spell.get("description", ""),
            "spell": chosen_spell,
        })
    return offers, ""


def get_spellcraft_preview(
    *,
    session: Mapping[str, Any] | None,
    char: Mapping[str, Any] | None,
    merchant_type: str | None,
    is_master_venue: bool,
    is_phone_shop: bool,
    tier: int = 3,
    art: str = "any",
    element: str = "any",
    spell_id: str | None = None,
    action: str | None = None,
) -> dict[str, Any]:
    """Build deterministic Workshop Spellcraft preview data and Pick-1-of-3 offers."""
    enabled, spell_mode, disabled_reason = _is_spellcraft_enabled(
        session=session,
        char=char,
        merchant_type=merchant_type,
        is_master_venue=is_master_venue,
        is_phone_shop=is_phone_shop,
    )
    capabilities = {
        "spellcraft_enabled": enabled,
        "inscribe_rune_enabled": enabled,
        "reforge_rune_enabled": enabled,
        "commission_grimoire_enabled": enabled,
        "commission_tiers": ([3, 2, 1] if is_master_venue else [3, 2]) if enabled else [],
    }
    costs_payload = {
        "inscribe_rune": dict(INSCRIBE_COSTS_BY_TIER),
        "reforge_rune": dict(REFORGE_COSTS_BY_TIER),
        "commission_grimoire": dict(COMMISSION_COSTS_BY_TIER),
    }

    if not enabled:
        return {
            "capabilities": capabilities,
            "spell_system_mode": spell_mode,
            "venue_tier": "master" if is_master_venue else "street",
            "is_master_venue": bool(is_master_venue),
            "costs": costs_payload,
            "spells": [],
            "offers": [],
            "available": False,
            "reason": disabled_reason,
        }

    session_id = int((session or {}).get("id") or 0)
    char_id = int((char or {}).get("id") or (char or {}).get("user_id") or 0)
    progress = _parse_skill_progress(char)
    learned_raw = _parse_learned_spells(char)
    seen_canon: set[str] = set()
    learned_canon: list[str] = []
    for raw_sid in learned_raw:
        c_sid = canonicalize_spell_id(raw_sid)
        if c_sid and c_sid not in seen_canon:
            seen_canon.add(c_sid)
            learned_canon.append(c_sid)

    spells_summary: list[dict[str, Any]] = []
    for c_sid in learned_canon:
        resolved_id, sp_def = _resolve_spell_def(c_sid, session=session, char=char)
        if not _is_spellcraft_eligible_spell(resolved_id, sp_def) or sp_def is None:
            continue
        sp_tier = max(1, min(3, int(sp_def.get("tier") or 3)))
        rune_cap = int(RUNE_BUDGET_BY_TIER.get(sp_tier, 1) or 1)
        cur_runes = _get_effective_actor_runes(resolved_id, sp_def, progress)
        spells_summary.append({
            "spell_id": resolved_id,
            "name": str(sp_def.get("name") or resolved_id),
            "art": canonicalize_art(sp_def.get("art") or sp_def.get("school")),
            "element": str(sp_def.get("canonical_element") or resolve_canonical_element(sp_def.get("damage_type") or "arcane")),
            "tier": sp_tier,
            "runes": list(cur_runes),
            "rune_slots_used": len(cur_runes),
            "rune_slots_max": rune_cap,
            "can_inscribe": len(cur_runes) < rune_cap,
            "can_reforge": len(cur_runes) > 0,
            "inscribe_cost": INSCRIBE_COSTS_BY_TIER[sp_tier],
            "reforge_cost": REFORGE_COSTS_BY_TIER[sp_tier],
        })

    eff_action = str(action or "").strip().lower()
    if not eff_action:
        eff_action = "inscribe_rune" if spell_id else "commission_grimoire"

    offers: list[dict[str, Any]] = []
    avail = True
    reason = ""

    if eff_action in ("inscribe_rune", "reforge_rune"):
        if not spell_id:
            avail = False
            reason = "Select a learned spell first."
        else:
            canon_sid, sp_def = _resolve_spell_def(spell_id, session=session, char=char)
            if canon_sid not in seen_canon:
                avail = False
                reason = "You have not learned this spell."
            elif not _is_spellcraft_eligible_spell(canon_sid, sp_def) or sp_def is None:
                avail = False
                reason = "This spell cannot be modified through Workshop Spellcraft."
            else:
                cur_runes = _get_effective_actor_runes(canon_sid, sp_def, progress)
                ref_cnt = _get_reforge_count(canon_sid, progress)
                offers, reason = _build_rune_offers(
                    session_id=session_id,
                    char_id=char_id,
                    canon_id=canon_sid,
                    spell_def=sp_def,
                    current_runes=cur_runes,
                    action=eff_action,
                    reforge_count=ref_cnt,
                )
                avail = bool(offers)
    elif eff_action == "commission_grimoire":
        eff_tier, eff_art, eff_elem = _normalize_commission_filters(tier, art, element)
        comm_cnt = max(0, int(progress.get("spell_commission_count", 0) or 0))
        offers, reason = _build_commission_offers(
            session_id=session_id,
            char_id=char_id,
            scenario=_resolve_scenario_input(session, char),
            is_master_venue=bool(is_master_venue),
            tier=eff_tier,
            art=eff_art,
            element=eff_elem,
            commission_count=comm_cnt,
        )
        avail = bool(offers)
    else:
        avail = False
        reason = f"Unsupported Spellcraft action '{action}'."

    return {
        "capabilities": capabilities,
        "spell_system_mode": spell_mode,
        "venue_tier": "master" if is_master_venue else "street",
        "is_master_venue": bool(is_master_venue),
        "costs": costs_payload,
        "spells": spells_summary,
        "action": eff_action,
        "offers": offers,
        "available": avail,
        "reason": reason,
    }


def apply_spellcraft_action(
    *,
    session: dict[str, Any] | None,
    char: dict[str, Any],
    action: str,
    merchant_type: str | None,
    is_master_venue: bool,
    is_phone_shop: bool,
    choice_key: str,
    spell_id: str | None = None,
    slot_index: int | None = None,
    tier: int | None = None,
    art: str = "any",
    element: str = "any",
) -> dict[str, Any]:
    """Deterministically apply a validated Workshop Spellcraft action without mutating global procedural spells.

    Raises ``ValueError`` on ineligible venues, forged ``choice_key``, capped spells,
    disallowed Tier 1 commissioning at Street venues, or insufficient gold — with zero
    state or gold mutation.
    """
    act = str(action or "").strip().lower()
    if act not in SPELLCRAFT_ACTIONS:
        raise ValueError(f"Unsupported Spellcraft action '{action}'.")

    enabled, _, disabled_reason = _is_spellcraft_enabled(
        session=session,
        char=char,
        merchant_type=merchant_type,
        is_master_venue=is_master_venue,
        is_phone_shop=is_phone_shop,
    )
    if not enabled:
        raise ValueError(disabled_reason or "Workshop Spellcraft is unavailable at this venue.")

    c_key = str(choice_key or "").strip()
    if not c_key:
        raise ValueError("Missing choice_key for Spellcraft action.")

    session_id = int((session or {}).get("id") or 0)
    char_id = int(char.get("id") or char.get("user_id") or 0)
    progress = _parse_skill_progress(char)
    learned_list = _parse_learned_spells(char)
    learned_canon = {canonicalize_spell_id(s) for s in learned_list if s}
    avail_gold = int(char.get("gold") or 0)

    if act in ("inscribe_rune", "reforge_rune"):
        canon_sid, sp_def = _resolve_spell_def(spell_id, session=session, char=char)
        if not canon_sid or canon_sid not in learned_canon:
            raise ValueError("You have not learned that spell.")
        if not _is_spellcraft_eligible_spell(canon_sid, sp_def) or sp_def is None:
            raise ValueError("This spell is ineligible for rune Spellcraft.")

        cur_runes = _get_effective_actor_runes(canon_sid, sp_def, progress)
        ref_cnt = _get_reforge_count(canon_sid, progress)
        offers, offer_err = _build_rune_offers(
            session_id=session_id,
            char_id=char_id,
            canon_id=canon_sid,
            spell_def=sp_def,
            current_runes=cur_runes,
            action=act,
            reforge_count=ref_cnt,
        )
        if not offers:
            raise ValueError(offer_err or "No rune offers available for this spell.")

        matched_offer = next((o for o in offers if o["choice_key"] == c_key), None)
        if matched_offer is None:
            raise ValueError(f"Invalid or forged Spellcraft choice_key '{choice_key}'.")

        chosen_rune = str(matched_offer["rune_id"])
        cost = int(matched_offer["cost"])
        if avail_gold < cost:
            raise ValueError(f"Insufficient gold: need {cost}G, have {avail_gold}G.")

        if act == "inscribe_rune":
            new_runes = list(cur_runes) + [chosen_rune]
            replaced_rune = None
        else:
            eff_slot = 0 if slot_index is None else int(slot_index)
            if eff_slot < 0 or eff_slot >= len(cur_runes):
                raise ValueError(f"Invalid rune slot_index {slot_index}.")
            new_runes = list(cur_runes)
            replaced_rune = new_runes[eff_slot]
            new_runes[eff_slot] = chosen_rune

        inscribed_map = dict(progress.get("inscribed_spell_runes") or {})
        inscribed_map[canon_sid] = new_runes
        progress["inscribed_spell_runes"] = inscribed_map

        reforge_counts = dict(progress.get("spell_reforge_counts") or {})
        reforge_counts[canon_sid] = ref_cnt + 1
        progress["spell_reforge_counts"] = reforge_counts

        char["gold"] = avail_gold - cost
        _write_skill_progress(char, progress)

        return {
            "action": act,
            "spell_id": canon_sid,
            "rune_id": chosen_rune,
            "replaced_rune": replaced_rune,
            "runes": list(new_runes),
            "cost": cost,
            "gold_delta": -cost,
            "gold": char["gold"],
            "skill_progress": progress,
            "learned_spells": learned_list,
            "char": char,
        }

    # commission_grimoire
    eff_tier, eff_art, eff_elem = _normalize_commission_filters(3 if tier is None else tier, art, element)
    comm_cnt = max(0, int(progress.get("spell_commission_count", 0) or 0))
    offers, offer_err = _build_commission_offers(
        session_id=session_id,
        char_id=char_id,
        scenario=_resolve_scenario_input(session, char),
        is_master_venue=bool(is_master_venue),
        tier=eff_tier,
        art=eff_art,
        element=eff_elem,
        commission_count=comm_cnt,
    )
    if not offers:
        raise ValueError(offer_err or "Commission grimoire unavailable at this venue.")

    matched_offer = next((o for o in offers if o["choice_key"] == c_key), None)
    if matched_offer is None:
        raise ValueError(f"Invalid or forged grimoire choice_key '{choice_key}'.")

    cost = int(matched_offer["cost"])
    if avail_gold < cost:
        raise ValueError(f"Insufficient gold: need {cost}G, have {avail_gold}G.")

    proc_spell = copy.deepcopy(matched_offer["spell"])
    proc_id = str(proc_spell["id"])
    _hydrate_spell_metadata(proc_spell)
    SPELL_REGISTRY[proc_id] = copy.deepcopy(proc_spell)
    if isinstance(session, dict):
        proc_store = session.setdefault("procedural_spells", {})
        if isinstance(proc_store, dict):
            proc_store[proc_id] = copy.deepcopy(proc_spell)

    if proc_id not in learned_list:
        learned_list.append(proc_id)
    progress["spell_commission_count"] = comm_cnt + 1

    char["gold"] = avail_gold - cost
    _write_learned_spells(char, learned_list)
    _write_skill_progress(char, progress)

    return {
        "action": "commission_grimoire",
        "spell_id": proc_id,
        "spell": proc_spell,
        "procedural_spell": proc_spell,
        "tier": eff_tier,
        "art": proc_spell.get("art", eff_art),
        "element": proc_spell.get("canonical_element") or eff_elem,
        "runes": list(proc_spell.get("runes") or []),
        "cost": cost,
        "gold_delta": -cost,
        "gold": char["gold"],
        "skill_progress": progress,
        "learned_spells": learned_list,
        "char": char,
    }


__all__ = [
    "COMMISSION_COSTS_BY_TIER",
    "INSCRIBE_COSTS_BY_TIER",
    "REFORGE_COSTS_BY_TIER",
    "SPELLCRAFT_ACTIONS",
    "apply_spellcraft_action",
    "get_spellcraft_preview",
]
