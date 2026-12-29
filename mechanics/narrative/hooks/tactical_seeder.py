"""Deterministic tactical bridge seeder for Living Starting Hooks."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import db
from content import scenario_data
from mechanics.combat.bridges.spatial_bridge import (
    anchor_actor_cover,
    resolve_best_room_cover_prop,
)
from mechanics.combat.bridges.world_bridge import is_tactical_intel_round_one
from mechanics.combat.enemies import (
    SCENARIO_ENEMY_TEMPLATES,
    _resolve_enemy_scenario_key,
    build_enemy_stat_sheet,
    derive_taxonomy_weaknesses,
    disambiguate_enemy_list,
    ensure_combatant_loadout,
    get_enemy_armor_profile,
    get_enemy_weapon_profile,
    infer_taxonomy_from_archetype,
)
from mechanics.narrative.hooks.personalizer import strip_stat_and_tag_leaks
from mechanics.narrative.hooks.schema import HookTacticalResult
from mechanics.narrative.quests.clues import categorize_clue, get_verified_combat_intel
from mechanics.world.locations.seeds import classify_node_prop

_MAX_HOOK_ENEMIES: int = 2
_ALLOWED_TACTICAL_MODES: frozenset[str] = frozenset({"tension_standoff", "active_skirmish"})
_ALLOWED_STARTING_TIERS: dict[str, int] = {"minion": 1, "standard": 2}
_TIER_BASE_HP: dict[int, int] = {1: 42, 2: 82}
_TIER_BASE_MP: int = 13


def _coerce_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _coerce_non_neg_int(raw: Any) -> int:
    if isinstance(raw, bool) or raw is None:
        return 0
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


def _extract_lead_actor(party: Sequence[Any], session: Mapping[str, Any]) -> tuple[dict[str, Any], int | None]:
    lead_dict: dict[str, Any] = {}
    lead_uid: int | None = None
    if party:
        first = party[0]
        if isinstance(first, (tuple, list)):
            if len(first) >= 1 and isinstance(first[0], Mapping):
                lead_dict = dict(first[0])
                lead_uid = _coerce_positive_int(lead_dict.get("user_id"))
                if lead_uid is None and len(first) >= 2:
                    lead_uid = _coerce_positive_int(first[1])
            elif len(first) >= 2 and isinstance(first[1], Mapping):
                lead_uid = _coerce_positive_int(first[0])
                lead_dict = dict(first[1])
        elif isinstance(first, Mapping):
            lead_dict = dict(first)
            lead_uid = _coerce_positive_int(lead_dict.get("user_id"))
    if not lead_dict:
        lead_dict = {"name": str(session.get("player_name") or "Player")}
    if lead_uid is None:
        lead_uid = _coerce_positive_int(lead_dict.get("user_id") or session.get("host_user_id"))
    return lead_dict, lead_uid


def _resolve_cover_prop(
    session: Mapping[str, Any],
    tactical_setup: Mapping[str, Any],
) -> dict[str, Any] | None:
    raw_cover = tactical_setup.get("cover_prop")
    explicit_tier = str(tactical_setup.get("cover_tier") or "").strip().lower()
    explicit_bonus = _coerce_non_neg_int(tactical_setup.get("cover_bonus"))

    prop_spec: dict[str, Any] | None = None
    if isinstance(raw_cover, Mapping):
        name = str(raw_cover.get("name") or raw_cover.get("label") or "").strip()
        if name:
            prop_spec = dict(raw_cover)
            prop_spec["name"] = name
            if not explicit_tier:
                explicit_tier = str(raw_cover.get("cover_tier") or "").strip().lower()
            if explicit_bonus <= 0:
                explicit_bonus = _coerce_non_neg_int(raw_cover.get("cover_bonus"))
    elif isinstance(raw_cover, str) and raw_cover.strip():
        prop_spec = {"name": raw_cover.strip()}

    if prop_spec is None:
        best = resolve_best_room_cover_prop(session)
        if isinstance(best, Mapping) and best.get("name"):
            prop_spec = dict(best)
    if prop_spec is None:
        return None

    classified = classify_node_prop(prop_spec["name"])
    bonus = explicit_bonus if explicit_bonus > 0 else _coerce_non_neg_int(prop_spec.get("cover_bonus"))
    if bonus <= 0:
        bonus = _coerce_non_neg_int(classified.get("cover_bonus"))
    if explicit_tier == "heavy":
        bonus = max(bonus, 4)
    elif explicit_tier == "light":
        bonus = max(bonus, 2)
    elif bonus <= 0:
        bonus = 2

    prop_spec["cover_bonus"] = bonus
    prop_spec["cover_tier"] = "heavy" if bonus >= 4 else "light"
    return prop_spec


def _seed_round1_intel_clue(
    session_id: int | None,
    session: Mapping[str, Any],
    tactical_setup: Mapping[str, Any],
) -> tuple[int | None, str]:
    raw_intel = tactical_setup.get("round1_intel")
    if not isinstance(raw_intel, Mapping):
        return None, ""

    target_phrase = str(raw_intel.get("target_phrase") or raw_intel.get("target") or "").strip()
    raw_title = str(raw_intel.get("title") or "").strip()
    raw_lead = str(raw_intel.get("lead_text") or raw_intel.get("text") or "").strip()
    linked_npc = str(raw_intel.get("linked_npc") or "").strip()

    if not target_phrase and not raw_title and not raw_lead:
        return None, ""

    title = raw_title or (f"Intel: {target_phrase}" if target_phrase else "Opening Tactical Intel")
    if not raw_lead and target_phrase:
        lead_text = f"Verified briefing highlights a tactical opening against {target_phrase}."
    else:
        lead_text = raw_lead
    if target_phrase:
        combined_low = f"{title} {lead_text} {linked_npc}".lower()
        if target_phrase.lower() not in combined_low:
            lead_text = f"{lead_text} ({target_phrase})".strip()

    category = str(raw_intel.get("category") or "").strip().lower() or categorize_clue(lead_text)
    topic = strip_stat_and_tag_leaks(target_phrase or title)
    if session_id is None:
        return None, topic

    existing = db.get_session_clues(session_id, is_verified=1) or []
    title_low = title.lower()
    lead_low = lead_text.lower()
    for row in existing:
        if not isinstance(row, Mapping):
            continue
        if (
            str(row.get("title") or "").strip().lower() == title_low
            and str(row.get("lead_text") or "").strip().lower() == lead_low
        ):
            return _coerce_positive_int(row.get("id")), topic

    chapter_num = max(1, _coerce_non_neg_int(session.get("current_chapter")) or 1)
    source_loc = str(session.get("current_location") or "").strip()
    clue_id = db.add_session_clue(
        session_id=session_id,
        title=title,
        lead_text=lead_text,
        category=category,
        source_location=source_loc,
        linked_npc=linked_npc,
        chapter=chapter_num,
        is_verified=0,
        turn_created=0,
    )
    if clue_id and clue_id > 0:
        db.verify_session_clue(clue_id, session_id=session_id)
        return int(clue_id), topic
    return None, topic


def _match_enemy_template(hint: str, scenario_lower: str) -> dict[str, Any] | None:
    clean_hint = str(hint or "").strip().lower()
    primary_pool = SCENARIO_ENEMY_TEMPLATES.get(scenario_lower, SCENARIO_ENEMY_TEMPLATES.get("fantasy", []))
    pools: list[list[dict[str, Any]]] = [primary_pool]
    for k, pool in SCENARIO_ENEMY_TEMPLATES.items():
        if k != scenario_lower:
            pools.append(pool)

    if not clean_hint:
        return primary_pool[0] if primary_pool else None

    for pool in pools:
        for tmpl in pool:
            if str(tmpl.get("name") or "").strip().lower() == clean_hint:
                return tmpl
    for pool in pools:
        for tmpl in pool:
            t_name = str(tmpl.get("name") or "").strip().lower()
            t_arch = str(tmpl.get("archetype") or "").strip().lower()
            if clean_hint in t_name or (t_name and t_name in clean_hint) or clean_hint == t_arch:
                return tmpl
    return None


def _build_fair_level1_enemies(
    tactical_setup: Mapping[str, Any],
    *,
    scen_key: str,
) -> list[dict[str, Any]]:
    scenario_lower = _resolve_enemy_scenario_key(scen_key)
    raw_specs = tactical_setup.get("enemies")
    specs: list[Any] = []
    if isinstance(raw_specs, Sequence) and not isinstance(raw_specs, (str, bytes)):
        specs = list(raw_specs)[:_MAX_HOOK_ENEMIES]
    if not specs:
        specs = [{}]

    pack_count = len(specs)
    built: list[dict[str, Any]] = []
    for raw_spec in specs:
        spec = dict(raw_spec) if isinstance(raw_spec, Mapping) else {"template_hint": str(raw_spec or "").strip()}
        hint = str(spec.get("template_hint") or spec.get("name") or spec.get("archetype") or "").strip()
        tmpl = _match_enemy_template(hint, scenario_lower)

        enemy_name = str(spec.get("name") or (tmpl.get("name") if tmpl else hint) or "Hostile Raider").strip()
        arch_name = str(spec.get("archetype") or (tmpl.get("archetype") if tmpl else "Skirmisher")).strip() or "Skirmisher"

        if isinstance(spec.get("category"), list) and spec["category"]:
            category = [str(c) for c in spec["category"] if str(c).strip()]
            form = str(spec.get("form") or "corporeal").strip() or "corporeal"
            essence = str(spec.get("essence") or "mundane").strip() or "mundane"
        elif tmpl is not None:
            category = list(tmpl.get("category") or ["humanoid"])
            form = str(tmpl.get("form") or "corporeal")
            essence = str(tmpl.get("essence") or "mundane")
        else:
            category, form, essence = infer_taxonomy_from_archetype(arch_name, scenario_lower)

        raw_tier = str(spec.get("role_tier") or spec.get("tier") or "").strip().lower()
        if raw_tier in _ALLOWED_STARTING_TIERS:
            role_tier = raw_tier
            tier_rank = _ALLOWED_STARTING_TIERS[raw_tier]
        elif pack_count >= 2:
            role_tier = "minion"
            tier_rank = 1
        else:
            role_tier = "standard"
            tier_rank = 2

        base_hp = _TIER_BASE_HP[tier_rank]
        max_hp = max(25, int(round(base_hp * (0.85 if pack_count >= 2 else 1.0))))
        stat_sheet = build_enemy_stat_sheet(level=1, archetype_name=arch_name, role_tier=role_tier)
        base_res, base_weak, base_imm = derive_taxonomy_weaknesses(category, form, essence)

        extra_weak = [str(w) for w in (spec.get("weaknesses") or ()) if str(w).strip()]
        extra_res = [str(r) for r in (spec.get("resistances") or ()) if str(r).strip()]
        extra_imm = [str(i) for i in (spec.get("immunities") or ()) if str(i).strip()]

        enemy_dict: dict[str, Any] = {
            "name": enemy_name,
            "base_name": enemy_name,
            "level": 1,
            "tier": role_tier,
            "tier_rank": tier_rank,
            "archetype": arch_name,
            "category": category,
            "form": form,
            "essence": essence,
            "affixes": [],
            "intent": None,
            "intent_code": None,
            "weapon_profile": get_enemy_weapon_profile(arch_name, tier_rank=tier_rank),
            "armor_profile": get_enemy_armor_profile(arch_name),
            "hp": max_hp,
            "max_hp": max_hp,
            "mp": _TIER_BASE_MP,
            "max_mp": _TIER_BASE_MP,
            "stats": stat_sheet,
            "status_effects": [],
            "resistances": list(dict.fromkeys([*base_res, *extra_res])),
            "weaknesses": list(dict.fromkeys([*base_weak, *extra_weak])),
            "immunities": list(dict.fromkeys([*base_imm, *extra_imm])),
            "source": "starting_hook",
        }
        if spec.get("faction"):
            enemy_dict["faction"] = str(spec["faction"]).strip()
        if spec.get("faction_id"):
            enemy_dict["faction_id"] = str(spec["faction_id"]).strip()

        ensure_combatant_loadout(enemy_dict, scenario_key=scenario_lower)
        built.append(enemy_dict)

    return disambiguate_enemy_list(built)[:_MAX_HOOK_ENEMIES]


def _apply_round1_intel_to_enemies(
    session_id: int | None,
    session: Mapping[str, Any],
    enemies: list[dict[str, Any]],
) -> None:
    if not enemies or not is_tactical_intel_round_one(None, session):
        return
    if session_id is None:
        return
    intel_map = get_verified_combat_intel(session_id, enemies)
    if not intel_map:
        return
    for enemy in enemies:
        name = str(enemy.get("name") or "").strip()
        intel = intel_map.get(name)
        if not isinstance(intel, Mapping) or not intel.get("matched"):
            continue
        enemy["tactical_intel_active"] = True
        weak_list = [str(w) for w in (intel.get("weaknesses") or ()) if str(w).strip()]
        if weak_list:
            existing_disc = [str(w) for w in (enemy.get("discovered_weaknesses") or ()) if str(w).strip()]
            enemy["discovered_weaknesses"] = list(dict.fromkeys([*existing_disc, *weak_list]))


def seed_hook_tactical_state(
    session: dict[str, Any],
    party: Sequence[Any],
    hook_ctx: Mapping[str, Any],
    *,
    scen_key: str = "",
) -> HookTacticalResult:
    """Seed Turn-0 cover anchor, verified Round-1 intel clue, and fair Level-1 skirmish enemies."""
    if not isinstance(hook_ctx, Mapping):
        return HookTacticalResult(mode="none")
    raw_tac = hook_ctx.get("tactical_setup")
    if not isinstance(raw_tac, Mapping):
        return HookTacticalResult(mode="none")

    raw_mode = str(raw_tac.get("mode") or "none").strip().lower()
    if raw_mode not in _ALLOWED_TACTICAL_MODES:
        return HookTacticalResult(mode="none")

    eff_scen = str(scen_key or session.get("scenario") or "").strip()
    is_non_combat = bool(eff_scen) and bool(scenario_data.is_non_combat_scenario(eff_scen))
    downgraded = False
    mode = raw_mode
    if mode == "active_skirmish" and is_non_combat:
        mode = "tension_standoff"
        downgraded = True

    non_lethal_default = bool(raw_tac.get("non_lethal_default")) or downgraded or is_non_combat
    threat_delta_pending = _coerce_non_neg_int(raw_tac.get("threat_clock_delta"))
    session_id = _coerce_positive_int(session.get("id")) if isinstance(session, Mapping) else None

    cover_prop_name = ""
    cover_tier = ""
    lead_actor, lead_uid = _extract_lead_actor(party, session)
    prop_spec = _resolve_cover_prop(session, raw_tac)
    if prop_spec is not None and isinstance(session, dict):
        anchor_rec = anchor_actor_cover(session, lead_actor, prop_spec, user_id=lead_uid)
        cover_prop_name = str(anchor_rec.get("focal_point") or prop_spec.get("name") or "")
        cover_tier = str(anchor_rec.get("cover_tier") or prop_spec.get("cover_tier") or "")

    clue_id, intel_topic = _seed_round1_intel_clue(session_id, session, raw_tac)

    enemies: list[dict[str, Any]] = []
    if mode == "active_skirmish":
        enemies = _build_fair_level1_enemies(raw_tac, scen_key=eff_scen)
        _apply_round1_intel_to_enemies(session_id, session, enemies)

    if isinstance(session, dict):
        session["nearby_enemies"] = enemies
        extra_dict = session.get("extra")
        if not isinstance(extra_dict, dict):
            extra_dict = {}
            session["extra"] = extra_dict
        extra_patch: dict[str, Any] = {
            "non_lethal_default": non_lethal_default,
            "threat_clock_delta_pending": threat_delta_pending,
        }
        if isinstance(session.get("scene_stage_state"), dict):
            extra_patch["scene_stage_state"] = session["scene_stage_state"]
        extra_dict.update(extra_patch)
        session["non_lethal_default"] = non_lethal_default
        session["threat_clock_delta_pending"] = threat_delta_pending

        if session_id is not None:
            update_kwargs: dict[str, Any] = {
                "extra": extra_patch,
                "nearby_enemies": enemies,
            }
            if cover_prop_name:
                update_kwargs["focal_point"] = cover_prop_name
            db.update_session(session_id, **update_kwargs)

    return HookTacticalResult(
        mode=mode,
        downgraded_from_skirmish=downgraded,
        non_lethal_default=non_lethal_default,
        cover_prop=cover_prop_name,
        cover_tier=cover_tier,
        round1_intel_clue_id=clue_id,
        round1_intel_topic=intel_topic,
        threat_clock_delta_pending=threat_delta_pending,
        enemies=enemies,
    )


__all__ = ["seed_hook_tactical_state"]
