from __future__ import annotations
"""
Post-LLM combat reconciliation, defeat routing, loot distribution, and session state cleanup.
"""
import hashlib
import logging
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

import db
from content import scenario_data
from mechanics.attributes import compute_catchup_xp_mult, evaluate_attribute_passives
from mechanics.system.text_bounds import MAX_CHOICE_LABEL_LEN, truncate_on_word_boundary
from .formulas import (
    calculate_opposed_dc,
)
from .status_effects import normalize_status_effect
from .post_combat import (
    cleanup_anomalous_combat_session_state,  # static-check: ignore[unused-import]
    decay_round_threat,  # static-check: ignore[unused-import]
    finalize_post_combat_state,
    prune_dead_combat_state,  # static-check: ignore[unused-import]
)

logger = logging.getLogger(__name__)


def _check_feral_hunt(
    session_id: int,
    session: Dict[str, Any] | None,
    dead_enemies: List[Any],
) -> tuple[Dict[str, Any], ...]:
    """Returns `(feral_mod,)` when Feral Al-Ghul Pack Hunt is active and feral enemies fell in Barrowlands/Mire."""
    from mechanics.world.events.spirit_realm_events import (
        get_feral_ghul_hunt_modifiers,
        is_feral_spirit_pack_enemy,
    )
    nid = str((session or {}).get("current_node_id") or "")
    mod = get_feral_ghul_hunt_modifiers(session_id, nid)
    if not mod.get("active"):
        return ()
    if not any(is_feral_spirit_pack_enemy(de) for de in (dead_enemies or [])):
        return ()
    return (mod,)

_CASTER_DROP_ARCHETYPES: frozenset[str] = frozenset({
    "Caster",
    "Psionic Alien",
    "Netrunner Spec-Op",
    "Cognitohazard Caster",
})

_CASTER_TITLE_TOKENS: tuple[str, ...] = (
    "caster", "mage", "wizard", "sorcerer", "warlock", "shaman",
    "netrunner", "psion", "lich", "archmage", "necromancer",
    "witch", "hag", "chemist", "technomancer", "cleric", "priest",
    "druid", "occultist",
)

_CASTER_TITLE_RE: re.Pattern[str] = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in _CASTER_TITLE_TOKENS) + r")\b"
)

_ELEM_THEME_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:pyro|flame\b|fire\b|inferno|ember)"), "fire"),
    (re.compile(r"\b(?:frost|ice\b|cryo|blizzard|glacier)"), "ice"),
    (re.compile(r"\b(?:storm|thunder|lightning|volt|shock|netrunner|emp\b)"), "electric"),
    (re.compile(r"\b(?:venom|plague|poison|acid\b|chemist|hag\b|blight\b)"), "bio"),
    (re.compile(r"\b(?:shadow|void\b|necromanc|lich\b|blood|dark\b|abyss)"), "dark"),
    (re.compile(r"\b(?:holy\b|radiant|solar|seraph|cleric\b|priest\b)"), "holy"),
    (re.compile(r"\b(?:psion|psychic|mind\b|neural|cognito)"), "psychic"),
    (re.compile(r"\b(?:water\b|tidal|hydro)"), "water"),
    (re.compile(r"\b(?:wind\b|gale\b|aero)"), "wind"),
    (re.compile(r"\b(?:earth\b|stone\b|terra)"), "earth"),
)

_ART_THEME_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:psion|mind\b|neural|illusion|mirage)"), "noetics"),
    (re.compile(r"\b(?:necromanc|lich\b|curse\b|hex\b|bane\b|blight\b|hag\b)"), "bane"),
    (re.compile(r"\b(?:shaman\b|summon|conjurer|druid\b|caller\b)"), "calling"),
    (re.compile(r"\b(?:cleric\b|priest\b|warden\b|abjurer\b|healer\b|paladin\b)"), "bastion"),
    (re.compile(r"\b(?:chemist|alchemist|chrono|transmuter|flux\b)"), "flux"),
)

_AFFIX_TO_ELEMENT: Dict[str, str] = {
    "Volatile": "fire",
    "Overclocked": "electric",
    "Vampiric": "dark",
    "Corrosive": "bio",
    "Grounded": "earth",
    "Hydro-Shielded": "water",
    "Tempest-Wreathed": "wind",
    "Phasing": "arcane",
}


def _is_caster_enemy(enemy: Mapping[str, Any]) -> bool:
    if bool(enemy.get("is_caster")):
        return True
    arch = str(enemy.get("archetype") or "").strip()
    if arch in _CASTER_DROP_ARCHETYPES:
        return True
    arch_low = arch.lower()
    name_low = str(enemy.get("name") or "").lower()
    if _CASTER_TITLE_RE.search(arch_low) or _CASTER_TITLE_RE.search(name_low):
        return True
    if str(enemy.get("intent_code") or "").strip().lower() == "magic" or bool(enemy.get("telegraphed_overcast")):
        return True
    if enemy.get("spells") or enemy.get("spell_ids") or enemy.get("spell_art") or enemy.get("art"):
        return True
    wp = enemy.get("weapon_profile")
    if isinstance(wp, Mapping) and (
        int(wp.get("matk_bonus", 0) or 0) > 0
        or "magical" in (wp.get("damage_types") or {})
    ):
        return True
    return False


def _resolve_caster_theme(enemy: Mapping[str, Any], spell_mode: str) -> tuple[str, str]:
    from mechanics.magic.spells.arts import canonicalize_art
    from mechanics.system.elements import resolve_canonical_element

    raw_elem = enemy.get("element") or enemy.get("spell_element") or enemy.get("damage_type")
    if not raw_elem and isinstance(enemy.get("telegraphed_overcast"), Mapping):
        raw_elem = enemy["telegraphed_overcast"].get("element")
    if not raw_elem and isinstance(enemy.get("telegraphed_skill"), Mapping):
        raw_elem = enemy["telegraphed_skill"].get("element")
    if not raw_elem and isinstance(enemy.get("weapon_profile"), Mapping):
        dtypes = enemy["weapon_profile"].get("damage_types")
        if isinstance(dtypes, Mapping):
            for k in dtypes:
                if str(k).lower() not in ("physical", "magical", "ballistic", "slashing", "piercing", "bludgeoning"):
                    raw_elem = str(k)
                    break
    if not raw_elem:
        for afx in (enemy.get("affixes") or ()):
            if str(afx) in _AFFIX_TO_ELEMENT:
                raw_elem = _AFFIX_TO_ELEMENT[str(afx)]
                break

    name_low = str(enemy.get("name") or "").lower()
    arch_low = str(enemy.get("archetype") or "").lower()
    corpus = f"{name_low} {arch_low} {str(enemy.get('essence') or '').lower()}"
    if not raw_elem:
        for pat, elem_val in _ELEM_THEME_RULES:
            if pat.search(corpus):
                raw_elem = elem_val
                break
    if not raw_elem:
        raw_elem = "electric" if spell_mode == "tech_protocol" else "arcane"

    elem = resolve_canonical_element(str(raw_elem))

    raw_art = enemy.get("art") or enemy.get("spell_art")
    if not raw_art and isinstance(enemy.get("telegraphed_overcast"), Mapping):
        raw_art = enemy["telegraphed_overcast"].get("art")
    if raw_art:
        art = canonicalize_art(str(raw_art))
    elif elem == "psychic" or arch_low == "psionic alien":
        art = "noetics"
    else:
        art = "conduit"
        for pat, art_val in _ART_THEME_RULES:
            if pat.search(name_low):
                art = art_val
                break

    return art, elem


def _roll_caster_spellbook_drops(
    session: Optional[Dict[str, Any]],
    dead_enemies: List[Any],
    llm_outcome: Dict[str, Any],
    scen_key: str,
) -> List[Dict[str, Any]]:
    from mechanics.magic.spells.arts import resolve_spell_system_mode
    from mechanics.magic.spells.procedural import generate_procedural_spellbook_item

    spell_mode = resolve_spell_system_mode(scen_key)
    if spell_mode not in ("arcane", "tech_protocol"):
        return []

    fallback_dicts: Dict[str, Dict[str, Any]] = {}
    for entry in (llm_outcome.get("_dead_enemies") or ()):
        if isinstance(entry, dict) and entry.get("name"):
            fallback_dicts[str(entry["name"]).strip().lower()] = entry

    sess_id = int((session or {}).get("id") or 0)
    turn_count = int((session or {}).get("turn_count") or 0)

    drops: List[Dict[str, Any]] = []
    for raw_de in dead_enemies:
        de: Optional[Mapping[str, Any]] = None
        if isinstance(raw_de, Mapping):
            de = raw_de
        elif isinstance(raw_de, str):
            de = fallback_dicts.get(raw_de.strip().lower())
        if not isinstance(de, Mapping) or not _is_caster_enemy(de):
            continue

        tier_rank = int(de.get("tier_rank") or 2)
        rank_low = str(de.get("rank") or "").strip().lower()
        is_boss = bool(de.get("is_boss")) or rank_low in ("boss", "miniboss") or tier_rank >= 4
        is_elite = bool(de.get("is_elite")) or rank_low == "elite" or tier_rank == 3
        if not (is_boss or is_elite):
            continue

        seed_str = f"caster_drop:{sess_id}:{turn_count}:{de.get('id') or ''}:{de.get('name') or ''}:{scen_key}"
        if not is_boss:
            digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
            roll = int.from_bytes(digest[:4], "big") / 4294967296.0
            if roll >= 0.40:
                continue

        drop_tier = 1 if (bool(de.get("is_boss")) or rank_low == "boss" or tier_rank >= 5) else 2
        art, elem = _resolve_caster_theme(de, spell_mode)
        sb_item = generate_procedural_spellbook_item(
            scenario=scen_key,
            tier=drop_tier,
            art=art,
            element=elem,
            seed=seed_str,
        )
        if isinstance(sb_item, dict) and sb_item.get("item_type") == "Spellbook":
            drops.append(sb_item)
    return drops


def award_post_combat_auto_loot(
    session: Dict[str, Any],
    party: Optional[List[Any]],
    dead_enemies: List[Any],
    llm_outcome: Dict[str, Any],
    *,
    confiscated: bool = False,
    killed_non_hostiles_count: int = 0,
    fled_enemy_dicts: Optional[List[Any]] = None,
    persist_db: bool = True,
) -> List[str]:
    """
    Immediately rolls and awards Curated WYSIWYG spoils per living human party member
    upon victory (<=1 equipment + <=1 consumable per player scaled by LUK; 1 Boss
    spellbook/relic per party). Phase-2 reinforcements never bypass caps or duplicate
    Boss drops; morale-routed fled foes only contribute explicitly dropped weapons.
    """
    if confiscated or (not dead_enemies and not fled_enemy_dicts) or (dead_enemies and killed_non_hostiles_count >= len(dead_enemies) and not fled_enemy_dicts):
        return []
    if not isinstance(llm_outcome, dict):
        return []

    scen_key = str((session or {}).get("scenario") or "fantasy").strip() or "fantasy"
    from mechanics.enemies.equipment import extract_enemy_loot_candidates
    from mechanics.items.consumables.generators import generate_random_consumable
    from mechanics.items import generate_random_equipment

    c_outcomes = llm_outcome.setdefault("character_outcomes", [])
    auth_loot = llm_outcome.setdefault("_authorized_loot", [])
    auth_meta = llm_outcome.setdefault("_authorized_loot_meta", {})

    eligible_dead = [
        de for de in (dead_enemies or ())
        if not (
            isinstance(de, dict)
            and (
                de.get("is_phase2_reinforcement")
                or de.get("is_combat_sim_enemy")
                or de.get("is_sparring_monster")
                or de.get("sparring")
                or de.get("requires_non_lethal_subdue")
                or de.get("non_lethal_ko")
            )
        )
    ]
    wysiwyg_equip_pool: List[Dict[str, Any]] = []
    wysiwyg_cons_pool: List[Dict[str, Any]] = []
    wysiwyg_salvage_pool: List[Dict[str, Any]] = []
    has_tracked_wysiwyg = False
    has_tracked_consumables = False
    for de in eligible_dead:
        if not isinstance(de, dict):
            continue
        is_legacy_untracked = bool(de.get("_legacy_hydrated"))
        if not (is_legacy_untracked and not de.get("equipped_items") and not de.get("salvage_drops") and not de.get("carried_consumables")):
            if "gear_mode" in de or "equipped_items" in de or "carried_consumables" in de or "salvage_drops" in de:
                has_tracked_wysiwyg = True
        if not (is_legacy_untracked and not de.get("carried_consumables")):
            if "carried_consumables" in de:
                has_tracked_consumables = True
        cands = extract_enemy_loot_candidates(de)
        wysiwyg_equip_pool.extend(cands["equipment"])
        wysiwyg_cons_pool.extend(cands["consumables"])
        wysiwyg_salvage_pool.extend(cands["salvage"])
    for fe in (fled_enemy_dicts or ()):
        if not isinstance(fe, dict) or fe.get("is_phase2_reinforcement") or fe.get("is_combat_sim_enemy"):
            continue
        dw = fe.get("_dropped_weapon")
        if isinstance(dw, Mapping) and str(dw.get("name") or "").strip() and not dw.get("is_natural"):
            wysiwyg_equip_pool.append(dict(dw))
            has_tracked_wysiwyg = True

    if not eligible_dead and not wysiwyg_equip_pool:
        return []

    # Estimate highest tier from eligible defeated enemies (excluding Phase-2 reinforcements)
    max_tier = 3
    for de in eligible_dead:
        if isinstance(de, dict):
            t_val = de.get("tier") or de.get("tier_rank")
            if isinstance(t_val, int):
                max_tier = min(max_tier, max(1, min(3, t_val)))

    # Active Veiled World Event hook: Feral Al-Ghul Pack Hunt boosts loot tier & awards +5 cull rep
    sess_id = int((session or {}).get("id") or 0)
    if sess_id and eligible_dead and any(is_feral := _check_feral_hunt(sess_id, session, eligible_dead)):
        feral_mod = is_feral[0]
        if feral_mod.get("loot_tier_bonus"):
            max_tier = max(1, max_tier - int(feral_mod["loot_tier_bonus"]))
        cull_rep = int(feral_mod.get("cull_rep_bonus") or 0)
        if cull_rep > 0 and persist_db:
            try:
                from mechanics.world.locations.spirit_realm.folklore_spirit_courts import (
                    SPIRIT_COURT_FACTIONS,
                    adjust_spirit_court_reputation,
                )
                target_vk = "ghoul" if db.get_faction(sess_id, SPIRIT_COURT_FACTIONS["ghoul"]["faction_id"]) else next(
                    (
                        vk for vk in ("kitsune", "bunian", "ghoul")
                        if db.get_faction(sess_id, SPIRIT_COURT_FACTIONS[vk]["faction_id"])
                    ),
                    "ghoul",
                )
                adj_feral = adjust_spirit_court_reputation(
                    sess_id,
                    target_vk,
                    cull_rep,
                    reason="feral_ghul_pack_hunt_cull",
                )
                llm_outcome["_feral_hunt_cull_bonus"] = {
                    "village_key": target_vk,
                    "rep_gained": int(adj_feral.get("delta") or cull_rep),
                    "loot_tier_boosted": int(feral_mod.get("loot_tier_bonus") or 0),
                }
            except Exception as _feral_exc:
                logger.warning("Feral hunt cull rep award skipped for session %s: %s", sess_id, _feral_exc)

    loot_display_names: List[str] = []
    living_chars: List[Dict[str, Any]] = []
    for p_entry in (party or []):
        c_dict = p_entry[0] if isinstance(p_entry, (tuple, list)) and p_entry else (p_entry if isinstance(p_entry, dict) else None)
        if not isinstance(c_dict, dict) or not c_dict.get("name"):
            continue
        p_nm = str(c_dict["name"]).strip()
        cur_hp = int(c_dict.get("hp", 10) if c_dict.get("hp") is not None else 10)
        matching_co = next(
            (co for co in c_outcomes if isinstance(co, dict) and str(co.get("name") or "").strip().lower() == p_nm.lower()),
            None,
        )
        proj_hp = cur_hp + (int(matching_co.get("hp_change", 0) or 0) if matching_co else 0)
        if proj_hp > 0:
            living_chars.append(c_dict)

    caster_spellbook_drops = _roll_caster_spellbook_drops(session, eligible_dead, llm_outcome, scen_key)[:1]

    for idx_lc, c_dict in enumerate(living_chars):
        p_nm = str(c_dict["name"]).strip()
        p_lvl = max(1, int(c_dict.get("level", 1) or 1))
        from mechanics.combat.attributes import compute_effective_special_modifiers
        _loot_uid = c_dict.get("user_id")
        _pre_eq_map = session.get("_preloaded_equipment_by_uid") if isinstance(session, Mapping) else None
        _loot_eq: list[Any] = []
        if _loot_uid and isinstance(_pre_eq_map, Mapping):
            try:
                _eq_r = _pre_eq_map.get(int(_loot_uid))
                if isinstance(_eq_r, Mapping):
                    _loot_eq = [dict(v) for v in _eq_r.values() if isinstance(v, Mapping)]
                elif isinstance(_eq_r, (list, tuple)):
                    _loot_eq = [dict(v) for v in _eq_r if isinstance(v, Mapping)]
            except (TypeError, ValueError):
                _loot_eq = []
        if not _loot_eq and isinstance(c_dict.get("equipped_items"), (list, tuple)):
            _loot_eq = [dict(v) for v in c_dict["equipped_items"] if isinstance(v, Mapping)]
        _sc_loot = c_dict.get("_spirit_court_stat_bonuses") if isinstance(c_dict.get("_spirit_court_stat_bonuses"), Mapping) else None
        _spec_loot = compute_effective_special_modifiers(c_dict, _loot_eq, spirit_court_bonuses=_sc_loot)
        _eff_loot = _spec_loot.get("effective") or c_dict
        _base_loot = c_dict.get("_base_stats") if isinstance(c_dict.get("_base_stats"), Mapping) else (_spec_loot.get("base") or c_dict)
        p_luk = max(1, int(_eff_loot.get("LUK", c_dict.get("luk", c_dict.get("luk_", 1))) or 1))
        luk_bp_mods = evaluate_attribute_passives(_eff_loot, _base_loot, actor_role="player", is_non_combat=False)["combat_mods"]
        uncommon_loot_b = float(luk_bp_mods.get("uncommon_loot_weight_bonus", 0.0) or 0.0)
        rare_loot_b = float(luk_bp_mods.get("rare_loot_weight_bonus", 0.0) or 0.0)
        mythic_loot_b = float(luk_bp_mods.get("mythic_loot_weight_bonus", 0.0) or 0.0)

        drops: List[Dict[str, Any]] = []
        salvage_rolled = False
        if idx_lc == 0 and caster_spellbook_drops:
            drops.extend(caster_spellbook_drops)
        if wysiwyg_cons_pool:
            drops.append(dict(random.choice(wysiwyg_cons_pool)))
        elif not has_tracked_consumables and eligible_dead:
            try:
                cons = generate_random_consumable(scenario=scen_key, party_level=p_lvl, context="combat")
                if isinstance(cons, dict) and cons.get("name"):
                    drops.append(cons)
            except Exception:
                pass
        elif wysiwyg_salvage_pool and not wysiwyg_equip_pool:
            drops.append(dict(random.choice(wysiwyg_salvage_pool)))
            salvage_rolled = True

        equip_chance = (
            0.25
            + max(0, p_luk - 5) * 0.02
            + uncommon_loot_b * 0.50
            + rare_loot_b * 0.50
            + mythic_loot_b * 0.40
            + (0.15 if len(eligible_dead) > 1 or max_tier < 3 else 0.0)
        )
        if random.random() < min(0.85, equip_chance):
            if wysiwyg_equip_pool:
                drops.append(dict(random.choice(wysiwyg_equip_pool)))
            elif wysiwyg_salvage_pool and not salvage_rolled:
                drops.append(dict(random.choice(wysiwyg_salvage_pool)))
            elif not has_tracked_wysiwyg and eligible_dead:
                try:
                    eq_slot = random.choice(("Main Weapon", "Armor", "Accessory 1", "Gloves", "Shoes"))
                    tier_upgrade_roll = random.random()
                    base_eq_tier = max_tier if tier_upgrade_roll < 0.5 else (1 if p_lvl >= 10 else (2 if p_lvl >= 5 else 3))
                    if mythic_loot_b > 0.0 and random.random() < mythic_loot_b:
                        eq_tier = 1
                    elif rare_loot_b > 0.0 and random.random() < rare_loot_b:
                        eq_tier = max(1, min(2, base_eq_tier))
                    elif uncommon_loot_b > 0.0 and random.random() < uncommon_loot_b:
                        eq_tier = max(1, base_eq_tier - 1)
                    else:
                        eq_tier = base_eq_tier
                    eq = generate_random_equipment(scenario=scen_key, slot=eq_slot, tier=eq_tier)
                    if isinstance(eq, dict) and eq.get("name"):
                        drops.append(eq)
                except Exception:
                    pass

        if not drops:
            continue

        co_entry = next(
            (co for co in c_outcomes if isinstance(co, dict) and str(co.get("name") or "").strip().lower() == p_nm.lower()),
            None,
        )
        if co_entry is None:
            co_entry = {"name": p_nm, "hp_change": 0, "mp_change": 0, "gold_change": 0, "xp_change": 0, "items_gained": []}
            c_outcomes.append(co_entry)
        gained_list = co_entry.setdefault("items_gained", [])

        for drop in drops:
            d_name = str(drop["name"]).strip()
            if not d_name:
                continue
            gained_list.append(d_name)
            if d_name not in auth_loot:
                auth_loot.append(d_name)
            d_type = str(drop.get("item_type") or "Potion")
            d_eff = str(drop.get("effect") or drop.get("description") or "")
            if d_type.strip().lower() == "consumable" and not d_eff.strip():
                from mechanics.items.consumables.synthesizer import synthesize_consumable

                d_tier = max(1, min(3, 4 - int(drop.get("value_tier") or 1)))
                _fb_cons = synthesize_consumable(
                    "trail_ration",
                    tier=d_tier,
                    genre=scen_key,
                    name_override=d_name,
                    allow_secondary_roll=False,
                )
                d_eff = str(_fb_cons.get("effect") or "")
            auth_meta[d_name.lower()] = {
                "name": d_name,
                "item_type": d_type,
                "effect": d_eff,
                "slot_cost": int(drop["slot_cost"]) if drop.get("slot_cost") is not None else 1,
            }
            loot_display_names.append(d_name)

    if loot_display_names:
        cur_notice = str(llm_outcome.get("_combat_resolved_notice") or "").strip()
        spoils_line = f"🎒 **Spoils Recovered:** {', '.join(loot_display_names)}"
        if spoils_line not in cur_notice:
            llm_outcome["_combat_resolved_notice"] = f"{cur_notice}\n{spoils_line}".strip()
    return loot_display_names


def _enemy_has_unsealed_tether(enemy: dict) -> bool:
    """True when an anomaly is still anchored by an unsealed Vessel Tether (no Vault capture until sealed)."""
    if not isinstance(enemy, dict) or enemy.get("tether_sealed") or enemy.get("taboo_exploited"):
        return False
    try:
        from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state
        ts = get_enemy_tether_state(enemy)
    except Exception:
        return False
    return bool(ts and not ts.get("sealed"))


def _record_non_incursion_anomaly_kills(session: dict, party: Optional[list], dead_dicts: list) -> None:
    """
    Records Folklore Codex / field-log / retirement progress for hostile anomalies defeated in combat that are
    NOT tied to a Daily Breach (handled by `mark_hostile_incursion_resolved_on_victory`) and NOT objects
    (handled by `handle_secured_object_anomaly_conversion`). Unsealed tether dispersals only count as a sighting.
    """
    sess_id = int(session.get("id") or 0)
    if not sess_id:
        return
    party_uids = [
        int(p[0]["user_id"])
        for p in (party or [])
        if p and isinstance(p[0], dict) and p[0].get("user_id")
    ]
    for d in (dead_dicts or []):
        if not isinstance(d, dict) or d.get("requires_non_lethal_subdue") or d.get("non_lethal_ko"):
            continue
        if d.get("incursion_id") or d.get("breach_id"):
            continue
        bp = d.get("anomaly_blueprint") if isinstance(d.get("anomaly_blueprint"), dict) else {}
        if not bp or str(d.get("anomaly_type") or bp.get("type") or "").lower() == "object":
            continue
        if not (bp.get("blueprint_id") or bp.get("codex_id")):
            continue
        dispersed = bool(d.get("prevent_vault_capture") or d.get("tether_dispersed_unsealed"))
        stage = "sighted" if dispersed else "contained"
        try:
            db.record_session_anomaly_field_log(
                sess_id,
                bp,
                stage=stage,
                location=str(session.get("current_location") or ""),
                resolution_method="Neutralized in Combat" if not dispersed else "Dispersed (Unsealed Tether)",
            )
            codex_id = str(bp.get("codex_id") or "")
            if codex_id:
                p_uids = db.get_session_participant_user_ids(sess_id)
                for u in party_uids:
                    if u not in p_uids:
                        p_uids.append(u)
                db.record_folklore_codex_progress(p_uids, codex_id, stage=stage)
                if not dispersed:
                    db.retire_or_cooldown_folklore_in_session(
                        sess_id,
                        codex_id,
                        uniqueness=str(bp.get("uniqueness") or "species"),
                        current_day=int(session.get("current_day") or 1),
                        cooldown_days=int(bp.get("cooldown_days") or 4),
                    )
        except Exception as rec_err:  # noqa: BLE001 - codex bookkeeping must never break combat reconciliation
            logger.warning("Folklore codex kill record failed for %s: %s", d.get("name"), rec_err)


def _persist_singular_folklore_states(
    session: Optional[Dict[str, Any]],
    *,
    escaped_or_spared_dicts: List[Any],
    dead_enemy_dicts: List[Any],
    persist_db: bool = True,
) -> None:
    """Persist escaped/spared non-Vault `singular` folklore state into `sessions.extra_json`."""
    if not isinstance(session, dict) or not escaped_or_spared_dicts:
        return
    from mechanics.enemies.anomalous_bridge import capture_singular_folklore_state

    dead_codex_ids = {
        str(d.get("codex_id") or ((d.get("anomaly_blueprint") or {}).get("codex_id")) or "").strip()
        for d in (dead_enemy_dicts or ())
        if isinstance(d, Mapping)
    }
    dead_codex_ids.discard("")
    cur_day = int(session.get("current_day") or 1)
    states = dict(session.get("singular_folklore_states") or {})
    changed = False
    for ent in escaped_or_spared_dicts:
        if not isinstance(ent, Mapping):
            continue
        if (
            ent.get("contained_via_parley")
            or ent.get("is_combat_sim_enemy")
            or ent.get("is_sparring_monster")
            or ent.get("sparring")
            or ent.get("dead")
        ):
            continue
        snap = capture_singular_folklore_state(ent, current_day=cur_day)
        if not snap or snap["codex_id"] in dead_codex_ids:
            continue
        states[snap["codex_id"]] = snap
        changed = True
    if not changed:
        return
    session["singular_folklore_states"] = states
    if persist_db and session.get("id"):
        db.update_session(int(session["id"]), extra={"singular_folklore_states": states})


_BESTIARY_EXCLUDED_FLAGS: tuple[str, ...] = (
    "is_combat_sim_enemy",
    "is_sparring_monster",
    "sparring",
    "is_promoted_from_npc",
    "is_unclassified_fallback",
    "is_supernatural_anomaly",
    "is_anomalous_manifestation",
    "is_canonical_folklore",
    "incursion_id",
    "breach_id",
    "requires_non_lethal_subdue",
    "contained_via_parley",
    "is_anomalous_entity",
    "category_tag",
)

_EXPLICIT_ANOMALY_CATEGORIES: frozenset[str] = frozenset({
    "anomaly",
    "anomalous",
    "cognitohazard",
    "spatial_warp",
    "bio_aberration",
    "cursed_relic",
    "spectral_echo",
})

_ANOMALOUS_ESSENCE_TOKENS: frozenset[str] = frozenset({
    "anomalous",
    "eldritch",
    "void",
    "spectral",
})

_ANOMALY_CHECK_HINT_KEYS: tuple[str, ...] = (
    "category",
    "categories",
    "enemy_type",
    "essence",
    "lineage",
    "is_human_operative",
    "is_anomalous_entity",
    "category_tag",
)


def _extract_party_user_ids(session: Optional[Mapping[str, Any]], party: Any) -> list[int]:
    """Unwrap dict, 1-tuple `(char,)`, or 2-tuple `(char, inv)` party entries with `host_user_id` fallback."""
    uids: list[int] = []
    seen: set[int] = set()
    for p_entry in (party or ()):
        if isinstance(p_entry, (tuple, list)):
            char_obj = p_entry[0] if p_entry else None
        else:
            char_obj = p_entry
        if isinstance(char_obj, Mapping) and char_obj.get("user_id") is not None:
            raw_uid = char_obj.get("user_id")
            if isinstance(raw_uid, bool):
                continue
            try:
                uid = int(raw_uid)
            except (TypeError, ValueError):
                continue
            if uid > 0 and uid not in seen:
                seen.add(uid)
                uids.append(uid)
    if not uids and isinstance(session, Mapping) and session.get("host_user_id") is not None:
        raw_host = session.get("host_user_id")
        if not isinstance(raw_host, bool):
            try:
                host_uid = int(raw_host)
            except (TypeError, ValueError):
                host_uid = 0
            if host_uid > 0:
                uids.append(host_uid)
    return uids


def _is_bestiary_eligible_enemy(enemy: Any, *, genre_family: str = "") -> bool:
    """Return True strictly for non-sim, non-sparring, non-NPC, non-anomaly Bestiary species."""
    if not isinstance(enemy, Mapping):
        return False
    sp_id = str(enemy.get("species_id") or "").strip()
    if not sp_id:
        return False
    for flag in _BESTIARY_EXCLUDED_FLAGS:
        if enemy.get(flag):
            return False
    if enemy.get("anomaly_blueprint"):
        return False

    for cat_key in ("category", "categories", "enemy_type"):
        raw_val = enemy.get(cat_key)
        if isinstance(raw_val, str):
            if raw_val.strip().lower() in _EXPLICIT_ANOMALY_CATEGORIES:
                return False
        elif isinstance(raw_val, (list, tuple, set, frozenset)):
            if any(str(item or "").strip().lower() in _EXPLICIT_ANOMALY_CATEGORIES for item in raw_val):
                return False

    physiology = enemy.get("physiology") if isinstance(enemy.get("physiology"), Mapping) else {}
    essence = str(physiology.get("essence") or enemy.get("essence") or "").strip().lower()
    if essence in _ANOMALOUS_ESSENCE_TOKENS:
        return False

    from mechanics.characters.rosters.anomalous_npc_tags import is_supernatural_anomalous_entity
    from mechanics.enemies.catalog import get_species, resolve_enemy_genre_family

    eff_genre = (
        str(genre_family).strip().lower()
        if genre_family
        else (
            resolve_enemy_genre_family(str(enemy.get("genre_family")))
            if enemy.get("genre_family")
            else ""
        )
    )
    if eff_genre == "anomalous_incursions":
        if is_supernatural_anomalous_entity(dict(enemy)):
            return False
    elif get_species(sp_id) is None and (
        any(enemy.get(k) is not None for k in _ANOMALY_CHECK_HINT_KEYS)
        or physiology.get("lineage") is not None
        or physiology.get("essence") is not None
    ):
        if is_supernatural_anomalous_entity(dict(enemy)):
            return False

    return True


def _enemy_resolution_key(enemy: Mapping[str, Any]) -> tuple[str, str]:
    eid = str(enemy.get("id") or "").strip()
    ename = _enemy_display_name(enemy).lower()
    return (eid, ename)


def sync_post_combat_bestiary(
    session: Optional[Mapping[str, Any]],
    party: Any,
    *,
    dead_dicts: Sequence[Any] = (),
    surrendered_dicts: Sequence[Any] = (),
    yielded_dicts: Sequence[Any] = (),
    fled_dicts: Sequence[Any] = (),
    conn: Any = None,
) -> dict[str, int]:
    """Batch-sync eligible defeated/pacified/fled enemies into Bestiary in one UnitOfWork."""
    if not isinstance(session, Mapping) or not session.get("id"):
        return {"recorded": 0, "skipped": 0}
    try:
        sess_id = int(session.get("id") or 0)
    except (TypeError, ValueError):
        return {"recorded": 0, "skipped": 0}
    if sess_id <= 0:
        return {"recorded": 0, "skipped": 0}

    from .simulation_room import is_session_in_combat_sim

    if is_session_in_combat_sim(dict(session)):
        return {"recorded": 0, "skipped": 0}

    from mechanics.enemies.catalog import resolve_enemy_genre_family

    genre_family = resolve_enemy_genre_family(str(session.get("scenario") or "fantasy"))
    user_ids = _extract_party_user_ids(session, party)
    turn_raw = session.get("_target_turn")
    if turn_raw is None:
        turn_raw = session.get("current_turn")
    if turn_raw is None:
        turn_raw = session.get("turn_count")
    try:
        turn_number: int | None = int(turn_raw) if turn_raw is not None else None
    except (TypeError, ValueError):
        turn_number = None

    pending: list[tuple[Mapping[str, Any], str, bool, bool, bool]] = []
    skipped = 0
    resolved_ids: set[str] = set()
    resolved_names: set[str] = set()

    for ent in (dead_dicts or ()):
        if not _is_bestiary_eligible_enemy(ent, genre_family=genre_family):
            skipped += 1
            continue
        stage = "analyzed" if ent.get("_bestiary_analyzed") else "defeated"
        pending.append((ent, stage, True, False, False))
        eid, ename = _enemy_resolution_key(ent)
        if eid:
            resolved_ids.add(eid)
        if ename:
            resolved_names.add(ename)

    for ent in (*list(surrendered_dicts or ()), *list(yielded_dicts or ())):
        if not _is_bestiary_eligible_enemy(ent, genre_family=genre_family):
            skipped += 1
            continue
        is_ko = bool(ent.get("non_lethal_ko"))
        stage = "analyzed" if ent.get("_bestiary_analyzed") else ("defeated" if is_ko else "pacified")
        pending.append((ent, stage, is_ko, not is_ko, False))
        eid, ename = _enemy_resolution_key(ent)
        if eid:
            resolved_ids.add(eid)
        if ename:
            resolved_names.add(ename)

    for ent in (fled_dicts or ()):
        if not _is_bestiary_eligible_enemy(ent, genre_family=genre_family):
            skipped += 1
            continue
        eid, ename = _enemy_resolution_key(ent)
        if ent.get("surrendered") or (eid and eid in resolved_ids) or (ename and ename in resolved_names):
            continue
        analyzed = bool(ent.get("_bestiary_analyzed"))
        has_discoveries = bool(
            ent.get("revealed_weaknesses")
            or ent.get("revealed_resistances")
            or ent.get("revealed_immunities")
            or ent.get("_observed_moves")
        )
        already_sighted = bool(ent.get("_bestiary_sighted_recorded"))
        if already_sighted and not analyzed and not has_discoveries:
            continue
        stage = "analyzed" if analyzed else "sighted"
        pending.append((ent, stage, False, False, not already_sighted))

    if not pending:
        return {"recorded": 0, "skipped": skipped}

    def _write_all(active_conn: Any) -> int:
        count = 0
        for ent, stage, is_defeated, is_pacified, inc_sighted in pending:
            sp_id = str(ent.get("species_id") or "").strip()
            db.record_bestiary_progress(
                sess_id,
                user_ids,
                sp_id,
                genre_family=genre_family,
                stage=stage,
                defeated=is_defeated,
                pacified=is_pacified,
                tier_rank=max(1, int(ent.get("tier_rank") or 1)),
                discovered_weaknesses=tuple(ent.get("revealed_weaknesses") or ()),
                discovered_resistances=tuple(ent.get("revealed_resistances") or ()),
                discovered_immunities=tuple(ent.get("revealed_immunities") or ()),
                discovered_moves=tuple(ent.get("_observed_moves") or ()),
                turn_number=turn_number,
                increment_sighted=inc_sighted,
                conn=active_conn,
            )
            count += 1
        return count

    if conn is not None:
        recorded = _write_all(conn)
    else:
        with db.UnitOfWork() as uow_conn:
            recorded = _write_all(uow_conn)
    return {"recorded": recorded, "skipped": skipped}


def _enemy_display_name(rec: Any) -> str:
    """Resolve an enemy record's display name with entity_name / public_name fallbacks."""
    if isinstance(rec, dict):
        return str(
            rec.get("name")
            or rec.get("entity_name")
            or rec.get("public_name")
            or ""
        ).strip()
    return str(rec or "").strip()


def reconcile_combat_results(
    session: dict,
    llm_outcome: dict,
    precomputed: dict,
    party: list = None,
    *,
    persist_db: bool = True,
) -> dict:
    """Applies precomputed outcomes to the final LLM response and handles post-combat choices."""
    if not precomputed:
        return llm_outcome

    if "next_choices" in llm_outcome and "choices" not in llm_outcome:
        llm_outcome["choices"] = llm_outcome["next_choices"]
    elif "choices" in llm_outcome and "next_choices" not in llm_outcome:
        llm_outcome["next_choices"] = llm_outcome["choices"]

    # Session enemies, NPCs, and Resonance Pips were mutated by precompute_combat_turn (or passed in precomputed)
    if isinstance(precomputed, dict):
        if isinstance(precomputed.get("_vitals_ledger"), dict):
            llm_outcome["_vitals_ledger"] = precomputed["_vitals_ledger"]
        if precomputed.get("_combat_vitals_authoritative"):
            llm_outcome["_combat_vitals_authoritative"] = True
        if precomputed.get("terminal_outcome"):
            llm_outcome["terminal_outcome"] = precomputed["terminal_outcome"]
        if isinstance(precomputed.get("combat_report"), dict):
            llm_outcome["combat_report"] = precomputed["combat_report"]
        if isinstance(precomputed.get("combat_report"), dict) and precomputed["combat_report"].get("extraction") is not None:
            llm_outcome["extraction"] = dict(precomputed["combat_report"]["extraction"])
        elif precomputed.get("extraction") is not None:
            llm_outcome["extraction"] = precomputed["extraction"]
        if precomputed.get("retreat") is not None:
            llm_outcome["retreat"] = precomputed["retreat"]
        if precomputed.get("_pre_resolved_terminal_outcome"):
            llm_outcome["_pre_resolved_terminal_outcome"] = True
        if isinstance(precomputed.get("_staged_post_combat_ops"), dict):
            llm_outcome["_staged_post_combat_ops"] = dict(precomputed["_staged_post_combat_ops"])
        for _pf in (
            "_party_defeated_notice",
            "_anomalous_extracted",
            "_spirit_warden_rescued",
            "_realm_extracted",
            "_combat_sim_defeat_reset",
            "_combat_origin_node_id",
            "_combat_max_noise_level",
            "_combat_acoustic_dirty",
            "_combat_stealth_state",
            "_combat_wear_events",
            "_combat_enemies_snapshot",
            "_combat_non_lethal_ko",
            "_combat_was_provoked",
            "_combat_is_self_defense",
            "_combat_is_face_concealed",
            "_combat_pre_ext_day",
            "_combat_pre_ext_minute",
            "_combat_origin_location",
            "_combat_round",
            "_next_combat_round",
        ):
            if _pf in precomputed:
                llm_outcome[_pf] = precomputed[_pf]
        if precomputed.get("_combat_acoustic_dirty") and isinstance(precomputed.get("_combat_stealth_state"), dict):
            session["stealth_state"] = dict(precomputed["_combat_stealth_state"])
        if precomputed.get("terminal_outcome") == "defeat_extracted":
            llm_outcome["is_game_over"] = False
            if isinstance(precomputed.get("extraction"), dict):
                if precomputed["extraction"].get("to_location"):
                    session["current_location"] = precomputed["extraction"]["to_location"]
                    llm_outcome["location"] = precomputed["extraction"]["to_location"]
                if precomputed["extraction"].get("to_node_id"):
                    session["current_node_id"] = precomputed["extraction"]["to_node_id"]
                    llm_outcome["current_node_id"] = precomputed["extraction"]["to_node_id"]
                llm_outcome["focal_point"] = ""
        elif (
            precomputed.get("terminal_outcome") == "retreat"
            and isinstance(precomputed.get("retreat"), dict)
            and not precomputed["retreat"].get("lockdown_blocked")
        ):
            if precomputed["retreat"].get("to_location"):
                session["current_location"] = precomputed["retreat"]["to_location"]
                llm_outcome["location"] = precomputed["retreat"]["to_location"]
            if precomputed["retreat"].get("to_node_id"):
                session["current_node_id"] = precomputed["retreat"]["to_node_id"]
                llm_outcome["current_node_id"] = precomputed["retreat"]["to_node_id"]
        if precomputed.get("fled_battle"):
            session["nearby_enemies"] = []
            precomputed["surviving_enemies"] = []
        elif "surviving_enemies" in precomputed:
            session["nearby_enemies"] = precomputed["surviving_enemies"]
        if "party_npcs" in precomputed:
            session["party_npcs"] = precomputed["party_npcs"]
        if "player_resonance_pips" in precomputed:
            session["player_resonance_pips"] = precomputed["player_resonance_pips"]
    enemies = session.get("nearby_enemies", [])
    llm_outcome["nearby_enemies"] = enemies
    llm_outcome["npcs_present"] = session.get("current_npcs", [])
    if "party_npcs" in session:
        llm_outcome["party_npcs"] = session["party_npcs"]
    if "player_resonance_pips" in session:
        llm_outcome["player_resonance_pips"] = session["player_resonance_pips"]

    if isinstance(precomputed, list):
        actions = precomputed
        precomputed = {
            "dead_enemies": [],
            "dead_monsters": [],
            "yielded_enemies": [],
            "yielded_monsters": [],
            "combat_log": [],
            "player_damage_taken": 0,
            "xp_gain": 0,
            "gold_gain": 0
        }
        for act in actions:
            tier = act.get("tier")
            char_info = act.get("char", {})
            if tier == "crit_success":
                dmg = 45
                if enemies:
                    enemies[0]["hp"] = max(0, enemies[0].get("hp", 30) - dmg)
                    if enemies[0]["hp"] == 0:
                        dead_m = enemies.pop(0)
                        precomputed["dead_enemies"].append(dead_m.get("name", "Enemy"))
                        precomputed["dead_monsters"].append(dead_m.get("name", "Enemy"))
                        precomputed.setdefault("dead_enemy_dicts", []).append(dict(dead_m))
            elif tier == "crit_fail":
                char_name = char_info.get("name", "Hero")
                precomputed["acting_char_name"] = char_name
                precomputed["player_damage_taken"] = 25

    dead_enemies = precomputed.get("dead_enemies") or precomputed.get("dead_monsters", [])
    dead_enemy_dicts_rec = precomputed.get("dead_enemy_dicts") or []
    surrendered_enemy_dicts_rec = precomputed.get("surrendered_enemy_dicts") or []
    total_xp_gain = precomputed.get("xp_gain", 0)
    if total_xp_gain > 0 and not precomputed.get("_catchup_xp_applied"):
        lead_lvl_xp = 1
        if party and party[0]:
            p0_xp = party[0][0] if isinstance(party[0], (tuple, list)) else party[0]
            if isinstance(p0_xp, dict):
                lead_lvl_xp = max(1, int(p0_xp.get("level", 1) or 1))
        elif isinstance(precomputed.get("player_stats"), dict):
            lead_lvl_xp = max(1, int(precomputed["player_stats"].get("level", 1) or 1))
        slain_levels = [
            int(d["level"])
            for d in list(dead_enemy_dicts_rec) + list(surrendered_enemy_dicts_rec)
            if isinstance(d, dict) and d.get("level") and not d.get("requires_non_lethal_subdue")
        ]
        if slain_levels:
            avg_catchup = sum(compute_catchup_xp_mult(lead_lvl_xp, fl) for fl in slain_levels) / len(slain_levels)
            if avg_catchup > 1.0:
                total_xp_gain = int(round(total_xp_gain * avg_catchup))
    if dead_enemies or dead_enemy_dicts_rec:
        _dead_hook_entries: List[Any] = []
        _seen_dead_hook_low: set[str] = set()
        _non_lethal_counts_low: Dict[str, int] = {}
        _lethal_dict_counts_low: Dict[str, int] = {}
        for _d_cnt in dead_enemy_dicts_rec:
            if not isinstance(_d_cnt, dict):
                continue
            _d_low = _enemy_display_name(_d_cnt).lower()
            if not _d_low:
                continue
            if _d_cnt.get("non_lethal_ko"):
                _non_lethal_counts_low[_d_low] = _non_lethal_counts_low.get(_d_low, 0) + 1
            else:
                _lethal_dict_counts_low[_d_low] = _lethal_dict_counts_low.get(_d_low, 0) + 1
        for _de_rec in dead_enemy_dicts_rec:
            if isinstance(_de_rec, dict) and _de_rec.get("non_lethal_ko"):
                continue
            _de_low = _enemy_display_name(_de_rec).lower()
            if not _de_low or _de_low in _seen_dead_hook_low:
                continue
            _seen_dead_hook_low.add(_de_low)
            _dead_hook_entries.append(_de_rec)
        _remaining_nl = dict(_non_lethal_counts_low)
        _remaining_lethal_dict = dict(_lethal_dict_counts_low)
        for _de_str in dead_enemies:
            _de_low = _enemy_display_name(_de_str).lower()
            if not _de_low:
                continue
            if _remaining_lethal_dict.get(_de_low, 0) > 0:
                _remaining_lethal_dict[_de_low] -= 1
                continue
            if _remaining_nl.get(_de_low, 0) > 0:
                _remaining_nl[_de_low] -= 1
                continue
            if _de_low in _seen_dead_hook_low:
                continue
            _seen_dead_hook_low.add(_de_low)
            _dead_hook_entries.append(_de_str)
        if _dead_hook_entries:
            llm_outcome["_dead_enemies"] = _dead_hook_entries
    total_gold_gain = precomputed.get("gold_gain", 0)
    confiscate_anomalous_loot = False
    suppress_non_hostile_loot = False
    killed_nh_messages = []
    parley_contained_messages = []

    party_uids_rec = []
    for p in (party or []):
        p_obj = p[0] if isinstance(p, (tuple, list)) else p
        if isinstance(p_obj, dict) and p_obj.get("user_id"):
            party_uids_rec.append(p_obj.get("user_id"))
    lead_uid = party_uids_rec[0] if party_uids_rec else (session.get("host_user_id") if isinstance(session, dict) else None)

    killed_non_hostiles = [
        d for d in dead_enemy_dicts_rec
        if isinstance(d, dict) and d.get("requires_non_lethal_subdue") and not d.get("surrendered") and not d.get("non_lethal_ko")
    ]
    if killed_non_hostiles:
        if len(killed_non_hostiles) >= len(dead_enemies):
            total_gold_gain = 0
            suppress_non_hostile_loot = True
        if isinstance(session, dict) and session.get("id"):
            try:
                from mechanics.world.events.anomalous import handle_killed_non_hostile_entity
                for nh_dead in killed_non_hostiles:
                    nh_res = handle_killed_non_hostile_entity(
                        session_id=int(session["id"]),
                        dead_enemy=nh_dead,
                        user_id=lead_uid,
                        party_user_ids=party_uids_rec,
                        session=session,
                    )
                    if nh_res.get("message"):
                        killed_nh_messages.append(nh_res["message"])
            except Exception:
                pass

    parley_contained = [
        d for d in surrendered_enemy_dicts_rec
        if isinstance(d, dict) and d.get("contained_via_parley")
    ]
    if parley_contained and isinstance(session, dict) and session.get("id"):
        suppress_non_hostile_loot = True
        try:
            from mechanics.world.events.anomalous import (
                _complete_or_advance_linked_quest_containment,
                record_contained_anomaly_to_vault_log,
                _roll_optional_incursion_gear_drop,
            )
            sess_id_int = int(session["id"])
            scen_rec = str(session.get("scenario") or "anomalous_incursions")
            for p_ent in parley_contained:
                p_name = str(p_ent.get("name") or "Non-Hostile Entity")
                p_inc_id = str(p_ent.get("incursion_id") or "")
                p_qid = str(p_ent.get("linked_quest_id") or "")
                p_so_id = p_ent.get("linked_sub_obj_id")
                if p_inc_id:
                    fresh_s = db.get_session(sess_id_int) or session
                    incs = list(fresh_s.get("daily_incursions") or [])
                    t_inc = next((x for x in incs if x.get("incursion_id") == p_inc_id), None)
                    if t_inc and not t_inc.get("resolved"):
                        for x in incs:
                            if x.get("incursion_id") == p_inc_id:
                                x["resolved"] = True
                                x["agitated"] = False
                        db.update_session(sess_id_int, extra={"daily_incursions": incs})
                        session["daily_incursions"] = incs
                        g_gain = int(t_inc.get("reward_gold", 120) or 120)
                        x_gain = int(t_inc.get("reward_xp", 85) or 85)
                        if lead_uid:
                            db.apply_hp_mp_delta(lead_uid, gold_delta=g_gain, session_id=sess_id_int)
                            db.add_xp(lead_uid, x_gain, session_id=sess_id_int)
                        v_ent = record_contained_anomaly_to_vault_log(
                            session_id=sess_id_int,
                            entity_name=t_inc["entity_name"],
                            category_tag=t_inc["category_tag"],
                            subtype=t_inc["subtype"],
                            location=t_inc["location"],
                            containment_note=t_inc.get("containment_note", ""),
                            resolution_method="De-escalated & Contained in Combat",
                            user_id=lead_uid,
                        )
                        _roll_optional_incursion_gear_drop(lead_uid, scen_rec, session_id=sess_id_int)
                        parley_contained_messages.append(
                            f"🗣️ Contained **{t_inc['entity_name']}** alive via combat de-escalation! "
                            f"Earned +{g_gain}G, +{x_gain} XP, and logged into {v_ent['vault_facility']}."
                        )
                elif p_qid:
                    q_res = _complete_or_advance_linked_quest_containment(
                        session_id=sess_id_int,
                        quest_id=p_qid,
                        sub_obj_id=p_so_id,
                        entity_name=p_name,
                        category_tag=str(p_ent.get("category_tag") or "spatial_warp"),
                        resolution_method="De-escalated & Contained in Combat",
                        party_user_ids=party_uids_rec or ([lead_uid] if lead_uid else []),
                    )
                    v_fac = (q_res.get("vault_entry") or {}).get("vault_facility", "Containment Vault")
                    parley_contained_messages.append(
                        f"🗣️ Contained **{p_name}** alive via combat de-escalation and logged to {v_fac}!"
                    )
                elif p_ent.get("is_anomalous_manifestation"):
                    from mechanics.world.events.anomalous import resolve_anomalous_combat_containment
                    c_res = resolve_anomalous_combat_containment(
                        session_id=sess_id_int,
                        target_enemy=p_ent,
                        user_id=lead_uid,
                        party_user_ids=party_uids_rec or ([lead_uid] if lead_uid else []),
                        resolution_method="Live Capture (Mid-Combat Parley)",
                    )
                    if c_res and c_res.get("message"):
                        parley_contained_messages.append(str(c_res["message"]))
        except Exception:
            pass

    if isinstance(session, dict):
        if scenario_data.is_anomalous_incursions_scenario(session.get("scenario", "")):
            try:
                from mechanics.narrative.quests.bounty import should_confiscate_anomalous_combat_loot
                confiscate_anomalous_loot = should_confiscate_anomalous_combat_loot(
                    int(session.get("id") or 0),
                    session=session,
                    user_id=lead_uid,
                    defeated_enemies=dead_enemy_dicts_rec or dead_enemies,
                )
            except Exception:
                confiscate_anomalous_loot = False
    terminal_outcome = str(precomputed.get("terminal_outcome") or "").strip()
    if terminal_outcome == "parley_resolved":
        total_gold_gain = 0
        suppress_non_hostile_loot = True
        llm_outcome.pop("_combat_gold", None)
        if int(llm_outcome.get("gold_change") or 0) > 0:
            llm_outcome["gold_change"] = 0
        if isinstance(llm_outcome.get("character_outcomes"), list):
            for _p_co in llm_outcome["character_outcomes"]:
                if isinstance(_p_co, dict) and int(_p_co.get("gold_change") or 0) > 0:
                    _p_co["gold_change"] = 0
    if confiscate_anomalous_loot:
        total_gold_gain = 0
    if total_gold_gain > 0:
        llm_outcome["_combat_gold"] = int(llm_outcome.get("_combat_gold", 0) or 0) + total_gold_gain
    combat_log = precomputed.get("combat_log", [])
    player_damage_by_name = precomputed.get("player_damage_by_name", {})
    player_damage_taken = precomputed.get("player_damage_taken", 0)

    if combat_log:
        llm_outcome["_combat_log"] = combat_log

    yielded_enemies = precomputed.get("yielded_enemies") or precomputed.get("yielded_monsters", [])
    fled_enemies = precomputed.get("fled_enemies") or precomputed.get("fled_monsters", [])
    if terminal_outcome == "defeat_extracted":
        pass
    elif yielded_enemies and not enemies:
        llm_outcome["_combat_resolved_notice"] = f"⚔️ Duel Concluded! {', '.join(yielded_enemies)} yielded!"
        llm_outcome["faction_promotion_result"] = "success"
    elif precomputed.get("fled_battle") and not enemies:
        llm_outcome["_combat_resolved_notice"] = "🏃 Tactical Retreat! The party successfully disengaged and fled from combat."
    elif fled_enemies and not enemies:
        if parley_contained_messages:
            llm_outcome["_combat_resolved_notice"] = "\n".join(parley_contained_messages)
        else:
            llm_outcome["_combat_resolved_notice"] = f"⚔️ Encounter Survived! {', '.join(fled_enemies)} fled the battle!"
    elif dead_enemies and not enemies:
        if len(killed_non_hostiles) >= len(dead_enemies) and killed_nh_messages:
            llm_outcome["_combat_resolved_notice"] = "\n".join(killed_nh_messages)
        else:
            llm_outcome["_combat_resolved_notice"] = (
                f"⚔️ Victory! {', '.join(str(d.get('name') if isinstance(d, dict) else d) for d in dead_enemies)} defeated!\n"
                f"**Rewards:** +{total_xp_gain} XP, +0 Gold *(Taxpayer Mandate: All anomalous salvage & spoils requisitioned by Public Agency HQ)*"
                if confiscate_anomalous_loot
                else f"⚔️ Victory! {', '.join(str(d.get('name') if isinstance(d, dict) else d) for d in dead_enemies)} defeated!\n**Rewards:** +{total_xp_gain} XP, +{total_gold_gain} Gold"
            )
            if killed_nh_messages:
                llm_outcome["_combat_resolved_notice"] += "\n" + "\n".join(killed_nh_messages)
        # Fail-Forward Suspect Pocket Evidence Extraction on Combat Defeat (Phase 5 A14)
        try:
            if isinstance(session, dict) and session.get("id") and not llm_outcome.get("_pocket_evidence_extracted"):
                import game_engine as _ge_ev
                _rep_obj = llm_outcome.get("combat_report") if isinstance(llm_outcome.get("combat_report"), dict) else {}
                _ext_obj = _rep_obj.get("extraction") if isinstance(_rep_obj.get("extraction"), dict) else {}
                _ev_origin_loc = str(
                    llm_outcome.get("_combat_origin_location")
                    or _ext_obj.get("from_location")
                    or session.get("current_location")
                    or llm_outcome.get("_combat_origin_node_id")
                    or ""
                )
                _seen_clue_titles: set[str] = set()
                _rep_clues: list[dict[str, str]] = []
                if isinstance(llm_outcome.get("combat_report"), dict):
                    _rew_ev = llm_outcome["combat_report"].setdefault("rewards", {})
                    if isinstance(_rew_ev, dict):
                        for _ec in (_rew_ev.get("clues_recovered") or ()):
                            if isinstance(_ec, dict) and str(_ec.get("title") or "").strip():
                                _t_clean = str(_ec["title"]).strip()
                                _rep_clues.append({"title": _t_clean})
                                _seen_clue_titles.add(_t_clean.lower())
                for _de in (dead_enemies or []):
                    _de_name = str(_de.get("name") if isinstance(_de, dict) else _de).strip()
                    if _de_name:
                        _ev_res = _ge_ev.check_and_extract_defeated_suspect_evidence(
                            int(session["id"]),
                            _de_name,
                            cur_loc=_ev_origin_loc,
                        )
                        if _ev_res and _ev_res.get("title"):
                            _title_str = str(_ev_res["title"]).strip()
                            llm_outcome["_combat_resolved_notice"] += f"\n🔍 **Evidence Recovered:** {_title_str}"
                            if _title_str.lower() not in _seen_clue_titles:
                                _seen_clue_titles.add(_title_str.lower())
                                _rep_clues.append({"title": _title_str})
                if isinstance(llm_outcome.get("combat_report"), dict) and _rep_clues:
                    _rew_ev_out = llm_outcome["combat_report"].setdefault("rewards", {})
                    if isinstance(_rew_ev_out, dict):
                        _rew_ev_out["clues_recovered"] = _rep_clues
                llm_outcome["_pocket_evidence_extracted"] = True
        except Exception:
            pass
        # Resolve any linked Hostile Daily Anomaly Breach (excluding killed non-hostile entities)
        try:
            dead_dicts = precomputed.get("dead_enemy_dicts") or []
            inc_map = {}
            for d in dead_dicts:
                if isinstance(d, dict) and (d.get("incursion_id") or d.get("breach_id")) and not d.get("requires_non_lethal_subdue") and not d.get("non_lethal_ko"):
                    iid = str(d.get("incursion_id") or d.get("breach_id"))
                    inc_map[iid] = bool(d.get("prevent_vault_capture") or d.get("tether_dispersed_unsealed"))
            if inc_map and isinstance(session, dict) and session.get("id"):
                from mechanics.world.events.anomalous import mark_hostile_incursion_resolved_on_victory
                lead_uid_inc = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")
                for inc_id_done, skip_vault in inc_map.items():
                    inc_done_res = mark_hostile_incursion_resolved_on_victory(
                        int(session["id"]),
                        inc_id_done,
                        user_id=lead_uid_inc,
                        prevent_vault_capture=skip_vault,
                    )
                    if inc_done_res and inc_done_res.get("message"):
                        llm_outcome["_combat_resolved_notice"] += f"\n{inc_done_res['message']}"
            if isinstance(session, dict) and session.get("id"):
                from mechanics.world.anomalies.sites import complete_site_pacification
                _lead_uid_sb = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")
                _party_uids_sb = [p[0].get("user_id") for p in (party or []) if isinstance(p, (tuple, list)) and isinstance(p[0], dict) and p[0].get("user_id")]
                _scen_sb = str(session.get("scenario") or "anomalous_incursions")
                _day_sb = int(session.get("current_day", 1) or 1)
                _turn_sb = len(session.get("history") or []) + 1
                _seen_sites_sb: set[str] = set()
                for _d_sb in dead_dicts:
                    if not isinstance(_d_sb, dict) or _d_sb.get("requires_non_lethal_subdue") or _d_sb.get("non_lethal_ko"):
                        continue
                    if not _d_sb.get("is_site_locus_boss"):
                        continue
                    _sid_sb = str(_d_sb.get("anomalous_site_id") or session.get("current_node_id") or "").strip()
                    if not _sid_sb or _sid_sb in _seen_sites_sb:
                        continue
                    _seen_sites_sb.add(_sid_sb)
                    _pac_sb = complete_site_pacification(
                        int(session["id"]),
                        _sid_sb,
                        user_id=int(_lead_uid_sb or 1),
                        method="locus_boss_slain",
                        scen_key=_scen_sb,
                        current_day=_day_sb,
                        turn_number=_turn_sb,
                        party_user_ids=_party_uids_sb or None,
                    )
                    if isinstance(_pac_sb, dict) and _pac_sb.get("message"):
                        llm_outcome["_combat_resolved_notice"] += f"\n{_pac_sb['message']}"
                _wp_bonus_rec = (
                    0.0
                    if terminal_outcome == "parley_resolved"
                    else max(
                        (
                            float(d.get("anomalous_loot_bonus") or 0.0)
                            for d in dead_dicts
                            if isinstance(d, dict)
                            and not d.get("requires_non_lethal_subdue")
                            and not d.get("non_lethal_ko")
                        ),
                        default=0.0,
                    )
                )
                if _wp_bonus_rec > 0 and not confiscate_anomalous_loot and _lead_uid_sb and random.random() < _wp_bonus_rec:
                    from mechanics.items import generate_random_equipment
                    _wp_tier = 1 if random.random() < 0.35 else 2
                    _wp_slot = random.choice(("Main Weapon", "Armor", "Shield", "Accessory 1"))
                    _wp_eq = generate_random_equipment(scenario=_scen_sb, slot=_wp_slot, tier=_wp_tier, force_anomalous=True)
                    if isinstance(_wp_eq, dict) and _wp_eq.get("name"):
                        db.add_item(
                            int(_lead_uid_sb),
                            name=str(_wp_eq["name"]),
                            item_type=str(_wp_eq.get("item_type") or "equipment").lower(),
                            effect=str(_wp_eq.get("effect") or _wp_eq.get("description") or ""),
                            slot_cost=int(_wp_eq.get("slot_cost") or 1),
                            force=True,
                            session_id=int(session["id"]),
                        )
                        llm_outcome["_combat_resolved_notice"] += f"\n🎡 **Witching Peak Relic Salvage:** Recovered **`{_wp_eq['name']}`**!"
            if isinstance(session, dict) and session.get("id"):
                from mechanics.world.events.anomalous import handle_secured_object_anomaly_conversion
                lead_uid_obj = party[0][0].get("user_id") if (party and party[0] and isinstance(party[0][0], dict)) else session.get("host_user_id")
                scen_obj = str(session.get("scenario") or "anomalous_incursions")
                for d_obj in dead_dicts:
                    if not isinstance(d_obj, dict) or d_obj.get("requires_non_lethal_subdue") or d_obj.get("non_lethal_ko"):
                        continue
                    if d_obj.get("incursion_id") or d_obj.get("breach_id"):
                        continue
                    if d_obj.get("prevent_vault_capture") or d_obj.get("tether_dispersed_unsealed"):
                        continue
                    bp_obj = d_obj.get("anomaly_blueprint") if isinstance(d_obj.get("anomaly_blueprint"), dict) else {}
                    a_type_obj = str(d_obj.get("anomaly_type") or bp_obj.get("type") or "").lower()
                    if a_type_obj == "object":
                        conv_out = handle_secured_object_anomaly_conversion(
                            session_id=int(session["id"]),
                            user_id=lead_uid_obj,
                            blueprint=bp_obj or {"name": d_obj.get("name", "Anomalous Object"), "type": "object", "form": d_obj.get("anomaly_form", "impossible_weapon_relic"), "primary_element": d_obj.get("primary_element", "aether")},
                            scen_key=scen_obj,
                            entity_name=str(d_obj.get("name") or "Anomalous Object"),
                        )
                        if conv_out and conv_out.get("notice"):
                            llm_outcome["_combat_resolved_notice"] += f"\n{conv_out['notice']}"
            # Non-incursion hostile folklore kills (quest/bounty climax bosses, wild encounters) still update the
            # session field log, account-wide Folklore Codex (party credit), and singular retirement / species cooldown.
            if isinstance(session, dict) and session.get("id"):
                _record_non_incursion_anomaly_kills(session, party, dead_dicts)
        except Exception:
            pass

    if player_damage_taken > 0:
        acting_name = precomputed.get("acting_char_name", "Hero")
        attackers = precomputed.get("attackers_against_player", [])
        if len(attackers) == 1:
            llm_outcome["_enemy_attack_notice"] = f"💥 **{attackers[0]} Counter-Attack:** Dealt **{player_damage_taken} damage** to {acting_name}"
        elif len(attackers) > 1:
            llm_outcome["_enemy_attack_notice"] = f"💥 **Enemy Counter-Attacks ({', '.join(attackers)}):** Dealt **{player_damage_taken} total damage** to {acting_name}"
        else:
            target_name = enemies[0].get("name", "Enemy") if enemies else "Enemy"
            llm_outcome["_enemy_attack_notice"] = f"💥 **{target_name} Counter-Attack:** Dealt **{player_damage_taken} damage** to {acting_name}"

    # Process next choices
    llm_choices = llm_outcome.get("next_choices") or []

    if enemies and isinstance(llm_choices, list):
        target_m = enemies[0]
        m_stats = target_m.get("stats", {})
        p_stats = precomputed.get("player_stats", {})
        p_luk = p_stats.get("luk", 5)

        # Keep track of labels to prevent duplicates
        seen_labels = set()
        for c in llm_choices:
            if isinstance(c, dict):
                c_stat_name = c.get("stat", "STR")
                c_stat_key = f"{c_stat_name.lower()}_" if c_stat_name in ("STR", "PER", "END", "INT") else c_stat_name.lower()

                p_stat_val = p_stats.get(c_stat_key, 5)
                m_stat_val = m_stats.get(c_stat_name, 3)

                c["requirement"] = calculate_opposed_dc(p_stat_val, m_stat_val, p_luk)

                # Sanitize exact duplicates
                lbl = str(c.get("label", ""))
                if lbl in seen_labels:
                    c["label"] = f"{lbl} (Alternate Approach)"
                seen_labels.add(c["label"])

        # Inject Non-Lethal Persuade/Calm & Subdue & Contain for agitated non-hostile entities AND Born-Hostile Anomalies
        for e_sub in enemies:
            if isinstance(e_sub, dict) and (e_sub.get("requires_non_lethal_subdue") or e_sub.get("is_anomalous_manifestation")) and int(e_sub.get("hp", 0) or 0) > 0:
                e_hp = int(e_sub.get("hp", 10) or 10)
                e_max = max(1, int(e_sub.get("max_hp", 40) or 40))
                e_sap = str(e_sub.get("sapience") or "").strip().lower()
                is_born_h = bool(not e_sub.get("requires_non_lethal_subdue") and e_sub.get("is_anomalous_manifestation"))
                default_sub_pct = 0.50 if (is_born_h and e_sap == "instinctual") else 0.35
                sub_pct = float(e_sub.get("subdue_threshold_pct") or default_sub_pct)
                ent_disp = e_sub.get("name", "Entity")
                can_persuade = bool(e_sub.get("requires_non_lethal_subdue") or e_sap == "sapient")
                if can_persuade:
                    persuade_dc = 6 if (e_hp <= max(1, int(e_max * 0.50)) or bool(e_sub.get("taboo_exploited"))) else 8
                    persuade_lbl = f"🗣️ Persuade / Calm {ent_disp} (De-escalate)"
                    if not any(persuade_lbl.lower() in str(ch.get("label", "")).lower() for ch in llm_choices if isinstance(ch, dict)):
                        llm_choices.insert(0, {
                            "label": persuade_lbl,
                            "stat": "CHA",
                            "requirement": persuade_dc,
                            "mp_cost": 0,
                            "intent": "anomalous_incursion_action",
                            "incursion_action": "combat_persuade",
                            "incursion_id": e_sub.get("incursion_id", ""),
                            "quest_id": e_sub.get("linked_quest_id", ""),
                        })
                if e_hp <= max(1, int(e_max * sub_pct)) or bool(e_sub.get("is_breached")) or bool(e_sub.get("taboo_exploited")):
                    subdue_lbl = f"🛡️ Subdue & Contain {ent_disp}"
                    if not any(subdue_lbl.lower() in str(ch.get("label", "")).lower() for ch in llm_choices if isinstance(ch, dict)):
                        llm_choices.insert(0, {
                            "label": subdue_lbl,
                            "stat": "FREE",
                            "requirement": 0,
                            "mp_cost": 0,
                            "intent": "anomalous_incursion_action",
                            "incursion_action": "subdue",
                            "incursion_id": e_sub.get("incursion_id", ""),
                            "quest_id": e_sub.get("linked_quest_id", ""),
                        })
                # Inject Folklore Vessel/Master Tether Seal & Offering Counter-Rite when applicable
                try:
                    from mechanics.world.folklore.folklore_mechanics import (
                        find_matching_offering_in_inventory,
                        get_enemy_tether_state,
                    )
                    ts_cbt = get_enemy_tether_state(e_sub)
                    if ts_cbt and not ts_cbt.get("sealed") and not e_sub.get("tether_sealed"):
                        bp_e = e_sub.get("anomaly_blueprint") if isinstance(e_sub.get("anomaly_blueprint"), dict) else {}
                        if (
                            e_sub.get("tether_reformed_once")
                            or ts_cbt.get("reformed_once")
                            or e_sub.get("dossier_revealed")
                            or bp_e.get("dossier_revealed")
                        ):
                            vessel_nm = str(ts_cbt.get("vessel_name") or "Binding Vessel")
                            sever_lbl = f"🏺 Sever/Seal {vessel_nm} ({ent_disp})"
                            if not any(sever_lbl.lower() in str(ch.get("label", "")).lower() for ch in llm_choices if isinstance(ch, dict)):
                                llm_choices.insert(0, {
                                    "label": sever_lbl,
                                    "stat": str(ts_cbt.get("sever_stat") or "INT"),
                                    "requirement": 7,
                                    "mp_cost": 0,
                                    "intent": "anomalous_incursion_action",
                                    "incursion_action": "sever_tether",
                                    "incursion_id": e_sub.get("incursion_id", ""),
                                    "quest_id": e_sub.get("linked_quest_id", ""),
                                })
                    off_match = find_matching_offering_in_inventory(lead_uid, e_sub.get("anomaly_blueprint"))
                    if off_match:
                        off_lbl = f"🎁 Folklore Counter-Rite: Present {off_match['item_name']} ({ent_disp})"
                        if not any(off_lbl.lower() in str(ch.get("label", "")).lower() for ch in llm_choices if isinstance(ch, dict)):
                            llm_choices.insert(0, {
                                "label": off_lbl,
                                "stat": "INT",
                                "requirement": 5,
                                "mp_cost": 0,
                                "intent": "anomalous_incursion_action",
                                "incursion_action": "folklore_offering_rite",
                                "offering_item_name": off_match["item_name"],
                                "incursion_id": e_sub.get("incursion_id", ""),
                                "quest_id": e_sub.get("linked_quest_id", ""),
                            })
                except Exception:
                    pass
                llm_outcome["next_choices"] = llm_choices
                llm_outcome["choices"] = llm_choices

    # IF ALL ENEMIES DEFEATED -> Clear combat state and ensure dynamic post-combat choices!
    if not enemies and isinstance(precomputed.get("_recovery_choices"), list) and precomputed["_recovery_choices"]:
        rec_c = [dict(c) for c in precomputed["_recovery_choices"] if isinstance(c, dict)]
        llm_outcome["next_choices"] = rec_c
        llm_outcome["choices"] = rec_c
        session["current_npcs"] = [npc for npc in session.get("current_npcs", []) if not npc.get("is_summon")]
        llm_outcome["npcs_present"] = session["current_npcs"]
    elif not enemies:
        if isinstance(session, dict):
            from mechanics.stealth import clear_all_combat_vanished
            clear_all_combat_vanished(session)
        loc = session.get("current_location") or "area"
        llm_choices = llm_outcome.get("next_choices") or llm_outcome.get("choices") or []

        # 1. Filter LLM's natural scene/conversation/event choices (discarding leftover combat attacks & obsolete post-combat loot prompts)
        contextual_choices = []
        if isinstance(llm_choices, list):
            for c in llm_choices:
                if isinstance(c, dict):
                    lbl = str(c.get("label", "")).strip()
                    lbl_lower = lbl.lower()
                    if any(kw in lbl_lower for kw in ("attack", "strike with", "slash with", "thrust into", "fire 9mm", "shoot with", "channel spell against", "roundhouse kick")):
                        continue
                    if any(kw in lbl_lower for kw in ("loot", "search the body", "search the bodies", "search the fallen", "inspect the corpse", "strip the gear", "gather spoils")):
                        continue
                    contextual_choices.append({
                        "label": truncate_on_word_boundary(lbl, MAX_CHOICE_LABEL_LEN),
                        "stat": c.get("stat", "AGI"),
                        "requirement": max(0, min(20, int(c.get("requirement", 5)))),
                        "mp_cost": max(0, int(c.get("mp_cost", 0)))
                    })

        # 2. If LLM returned fewer than 3 valid contextual choices, supplement with procedural scene choices
        if len(contextual_choices) < 3:
            from mechanics.narrative.scene.choice_generator import generate_procedural_scene_choices
            scen_key = session.get("scenario", "fantasy")
            supplements = generate_procedural_scene_choices(scenario=scen_key, location=loc, char=precomputed.get("player_stats"))
            for s in supplements:
                if len(contextual_choices) >= 3:
                    break
                s_lbl = str(s.get("label", "")).strip()
                if not any(s_lbl.lower() in cc["label"].lower() for cc in contextual_choices):
                    contextual_choices.append(s)

        final_post_combat_choices = contextual_choices[:6]

        llm_outcome["next_choices"] = final_post_combat_choices
        llm_outcome["choices"] = final_post_combat_choices

        # Despawn all active summons immediately upon combat victory so they never linger in exploration scenes
        session["current_npcs"] = [npc for npc in session.get("current_npcs", []) if not npc.get("is_summon")]
        llm_outcome["npcs_present"] = session["current_npcs"]

    # HARD CODE ENFORCEMENT: Strip any clues or note discovery from combat turns
    llm_outcome.pop("_newly_discovered_clue", None)
    if "quest_updates" in llm_outcome and isinstance(llm_outcome["quest_updates"], list):
        for qu in llm_outcome["quest_updates"]:
            if isinstance(qu, dict):
                qu.pop("current_clues", None)

    # Set deterministic character outcomes (PREVENT DOUBLE DAMAGE SUBTRACTION BUG!)
    if "character_outcomes" not in llm_outcome or not isinstance(llm_outcome["character_outcomes"], list):
        llm_outcome["character_outcomes"] = []

    acting_char_name = precomputed.get("acting_char_name", "Hero")
    if not player_damage_by_name:
        player_damage_by_name = {acting_char_name: player_damage_taken}

    player_heal_by_name = precomputed.get("player_heal_by_name", {})
    player_mp_change_by_name = precomputed.get("player_mp_change_by_name", {})
    player_status_sync_by_name = precomputed.get("player_status_sync_by_name", {})
    replace_statuses_exact = bool(precomputed.get("_cleared_combat_status_sync"))
    replace_names_exact = {
        str(nm).strip().lower()
        for nm in (precomputed.get("_player_status_replace_names") or ())
        if str(nm).strip()
    }
    all_participant_names = set(
        list(player_damage_by_name.keys())
        + list(player_heal_by_name.keys())
        + list(player_mp_change_by_name.keys())
        + list(player_status_sync_by_name.keys())
    )
    ledger_by_name = {
        str(ev.get("name") or "").lower(): ev
        for ev in (precomputed.get("_vitals_ledger") or {}).values()
        if isinstance(ev, dict) and ev.get("name")
    }

    for p_name in all_participant_names:
        is_lead_actor = p_name.lower() == acting_char_name.lower()
        p_gold_delta = total_gold_gain if (terminal_outcome != "defeat_extracted" or is_lead_actor) else 0
        led_ev = ledger_by_name.get(p_name.lower())
        if terminal_outcome in ("defeat_extracted", "sim_end") and isinstance(led_ev, dict):
            net_hp = int(led_ev.get("hp_delta", 0) or 0)
            p_mp_delta = int(led_ev.get("mp_delta", 0) or 0)
        else:
            p_dmg = player_damage_by_name.get(p_name, 0)
            p_heal = player_heal_by_name.get(p_name, 0)
            net_hp = p_heal - p_dmg
            p_mp_delta = player_mp_change_by_name.get(p_name, 0)
        synced_statuses = list(player_status_sync_by_name.get(p_name) or [])
        is_exact_status_replace = (
            (replace_statuses_exact or p_name.strip().lower() in replace_names_exact)
            and p_name in player_status_sync_by_name
        )

        items_consumed = precomputed.get("items_consumed", []) if is_lead_actor else []
        found = False
        for co in llm_outcome["character_outcomes"]:
            if isinstance(co, dict) and co.get("name", "").lower() == p_name.lower():
                co["hp_change"] = net_hp
                if p_mp_delta != 0 or co.get("mp_change") is None:
                    co["mp_change"] = p_mp_delta
                co["gold_change"] = int(co.get("gold_change", 0) or 0) + p_gold_delta
                co["xp_change"] = int(co.get("xp_change", 0) or 0) + total_xp_gain
                if items_consumed:
                    co.setdefault("items_lost", []).extend(items_consumed)
                if is_exact_status_replace:
                    co["status_effects"] = list(synced_statuses)
                elif synced_statuses:
                    existing_st = co.setdefault("status_effects", [])
                    seen_names = {normalize_status_effect(s)["name"].strip().lower() for s in existing_st}
                    for st_entry in synced_statuses:
                        st_low = normalize_status_effect(st_entry)["name"].strip().lower()
                        if st_low and st_low not in seen_names:
                            existing_st.append(st_entry)
                            seen_names.add(st_low)
                found = True
                break
        if not found and (net_hp != 0 or p_mp_delta != 0 or total_xp_gain > 0 or p_gold_delta != 0 or items_consumed or synced_statuses or is_exact_status_replace):
            co_new: Dict[str, Any] = {
                "name": p_name,
                "hp_change": net_hp,
                "mp_change": p_mp_delta,
                "gold_change": p_gold_delta,
                "xp_change": total_xp_gain,
                "items_lost": list(items_consumed) if items_consumed else [],
            }
            if synced_statuses or is_exact_status_replace:
                co_new["status_effects"] = list(synced_statuses)
            llm_outcome["character_outcomes"].append(co_new)
        if total_xp_gain > 0:
            _auth_xp_map = llm_outcome.setdefault("_auth_combat_xp", {})
            _auth_xp_map[p_name.lower()] = int(_auth_xp_map.get(p_name.lower(), 0) or 0) + int(total_xp_gain)

    if (
        isinstance(session, dict)
        and session.get("id")
        and surrendered_enemy_dicts_rec
        and terminal_outcome not in ("sim_end", "spar_end")
    ):
        try:
            import game_engine as _ge_promo

            _promo_turn_raw = session.get("_target_turn")
            if _promo_turn_raw is None:
                _promo_turn_raw = session.get("current_turn")
            if _promo_turn_raw is None:
                _promo_turn_raw = llm_outcome.get("_combat_round")
            try:
                promo_turn = int(_promo_turn_raw or 0)
            except (TypeError, ValueError):
                promo_turn = 0
            sess_id_promo = int(session["id"])
            for s_ent in surrendered_enemy_dicts_rec:
                if not isinstance(s_ent, dict):
                    continue
                if (
                    s_ent.get("contained_via_parley")
                    or s_ent.get("non_lethal_ko")
                    or s_ent.get("is_combat_sim_enemy")
                    or s_ent.get("is_sparring_monster")
                    or s_ent.get("sparring")
                    or s_ent.get("is_promoted_from_npc")
                    or not s_ent.get("npc_capable")
                ):
                    continue
                outcome_kind = str(
                    s_ent.get("_promotion_outcome")
                    or ("pacified" if s_ent.get("pacified") else "surrendered")
                )
                promo_res = _ge_promo.stage_surrendered_enemy_as_neutral_npc(
                    sess_id_promo,
                    s_ent,
                    session,
                    outcome_kind=outcome_kind,
                    turn_number=promo_turn,
                )
                if promo_res:
                    llm_outcome["nearby_enemies"] = session.get("nearby_enemies", [])
                    llm_outcome["npcs_present"] = session.get("current_npcs", [])
                if promo_res and promo_res.get("notice"):
                    cur_n = str(llm_outcome.get("_combat_resolved_notice") or "").strip()
                    p_notice = str(promo_res["notice"]).strip()
                    if p_notice and p_notice not in cur_n:
                        llm_outcome["_combat_resolved_notice"] = f"{cur_n}\n{p_notice}".strip()
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as promo_exc:
            logger.warning("Enemy promotion hook skipped: %s", promo_exc)

    fled_enemy_dicts_rec = precomputed.get("fled_enemy_dicts") or []
    yielded_enemy_dicts_rec = precomputed.get("yielded_enemy_dicts") or []
    if (
        persist_db
        and isinstance(session, dict)
        and session.get("id")
        and terminal_outcome not in ("sim_end", "spar_end")
        and (dead_enemy_dicts_rec or surrendered_enemy_dicts_rec or yielded_enemy_dicts_rec or fled_enemy_dicts_rec)
    ):
        try:
            sync_post_combat_bestiary(
                session,
                party,
                dead_dicts=dead_enemy_dicts_rec,
                surrendered_dicts=surrendered_enemy_dicts_rec,
                yielded_dicts=yielded_enemy_dicts_rec,
                fled_dicts=fled_enemy_dicts_rec,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as bestiary_exc:
            logger.warning("Post-combat bestiary sync skipped: %s", bestiary_exc)
    surviving_singular_candidates = (
        [e for e in (enemies or ()) if isinstance(e, Mapping) and int(e.get("hp", 1) or 0) > 0]
        if terminal_outcome in ("retreat", "defeat_extracted")
        else []
    )
    all_singular_candidates = [
        *list(fled_enemy_dicts_rec),
        *list(surrendered_enemy_dicts_rec),
        *list(yielded_enemy_dicts_rec),
        *surviving_singular_candidates,
    ]
    if terminal_outcome not in ("sim_end", "spar_end") and all_singular_candidates:
        _persist_singular_folklore_states(
            session,
            escaped_or_spared_dicts=all_singular_candidates,
            dead_enemy_dicts=dead_enemy_dicts_rec,
            persist_db=persist_db,
        )
    awarded_items: List[str] = []
    if (
        (dead_enemies or fled_enemy_dicts_rec)
        and not enemies
        and terminal_outcome not in ("parley_resolved", "defeat_extracted", "retreat", "spar_end", "sim_end")
    ):
        awarded_items = award_post_combat_auto_loot(
            session,
            party,
            dead_enemy_dicts_rec or dead_enemies,
            llm_outcome,
            confiscated=confiscate_anomalous_loot,
            killed_non_hostiles_count=len(killed_non_hostiles),
            fled_enemy_dicts=fled_enemy_dicts_rec,
            persist_db=persist_db,
        )

    if isinstance(llm_outcome.get("combat_report"), dict):
        rep_rewards = llm_outcome["combat_report"].setdefault("rewards", {})
        if isinstance(rep_rewards, dict):
            rep_rewards["xp"] = max(0, int(total_xp_gain))
            rep_rewards["gold"] = max(0, int(total_gold_gain)) if terminal_outcome != "parley_resolved" else 0
            if terminal_outcome == "parley_resolved":
                rep_rewards["items"] = []
            elif awarded_items:
                existing_items = list(rep_rewards.get("items") or [])
                for it_nm in awarded_items:
                    existing_items.append({"name": str(it_nm), "qty": 1})
                rep_rewards["items"] = existing_items

    finalize_post_combat_state(
        session=session,
        llm_outcome=llm_outcome,
        enemies=enemies,
        party=party,
        total_xp_gain=total_xp_gain,
        dead_enemies=dead_enemies,
        dead_enemy_dicts_rec=dead_enemy_dicts_rec,
        persist_db=persist_db,
    )
    if (
        party
        and terminal_outcome != "defeat_extracted"
        and isinstance(llm_outcome.get("_vitals_ledger"), dict)
    ):
        ledger_entries = [
            ev for ev in llm_outcome["_vitals_ledger"].values() if isinstance(ev, dict)
        ]
        for p_item in party:
            char_obj = p_item[0] if isinstance(p_item, (tuple, list)) and p_item else p_item
            if not isinstance(char_obj, dict):
                continue
            matched_ev = None
            c_id = char_obj.get("id")
            c_uid = char_obj.get("user_id")
            c_name = str(char_obj.get("name") or "").strip().lower()
            for ev in ledger_entries:
                if c_id is not None and ev.get("character_id") is not None and str(ev.get("character_id")) == str(c_id):
                    matched_ev = ev
                    break
                if c_uid is not None and ev.get("user_id") is not None and str(ev.get("user_id")) == str(c_uid):
                    matched_ev = ev
                    break
                if c_name and str(ev.get("name") or "").strip().lower() == c_name:
                    matched_ev = ev
                    break
            if matched_ev is None:
                continue
            if matched_ev.get("end_hp") is not None:
                char_obj["hp"] = int(matched_ev["end_hp"])
            end_thp = int(matched_ev.get("end_temp_hp") or 0)
            if "temp_hp" in char_obj or end_thp > 0:
                char_obj["temp_hp"] = end_thp
            if "mp" in char_obj and matched_ev.get("end_mp") is not None:
                char_obj["mp"] = int(matched_ev["end_mp"])
    return llm_outcome

    




