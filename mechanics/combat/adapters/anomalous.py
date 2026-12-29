from __future__ import annotations

"""Anomalous Incursions & Anomalous High combat adapter.

Isolates all anomalous-only mechanics behind the `CombatScenarioAdapter` Protocol:
- Stability / Weakness / Breach & Super Break
- 3-Pip Encounter Ultimate economy (including +1 Pip on weapon & Relic hits)
- Autonomous Construct decoy lifecycle
- Folklore Vessel/Master Tethers
- Entity Pacts / Patron Kin Authority references
- Round-1 Resonance Scan Active auto-reveal & Tier-5 Keystone hooks
- `resolve_anomalous_emergency_extraction` & anomalous site collapse on defeat
"""

import json
from typing import Any, Dict, List, Mapping, Optional

from mechanics.combat.awakened_resonance import (
    apply_stability_and_break,
    compute_stability_shred,
    ensure_autonomous_construct,
    evaluate_tier_passives,
    get_seasonal_weather_shred_mult,
    get_starting_encounter_pips,
    init_enemy_stability_profile,
    update_encounter_pips,
)
from mechanics.combat.bridge import CombatContext, CombatModifierChip
from mechanics.combat.status_effects import apply_status_effect, lookup_status_registry_entry, normalize_status_effect
from mechanics.items.consumables.effects import compute_abs_minute_day0
from mechanics.magic.spells.awakened_kits import normalize_anomalous_attribute


def _is_scan_buff_active(until_raw: Any, session: Optional[Mapping[str, Any]]) -> bool:
    """Return True when a Resonance Scan timestamp is active against canonical day0 time."""
    try:
        until_val = int(until_raw)
    except (TypeError, ValueError):
        return False
    if until_val <= 0:
        return False
    cur_day = max(1, int((session or {}).get("current_day") or 1))
    cur_min = int((session or {}).get("current_minute") or 0) % 1440
    now_day0 = compute_abs_minute_day0(cur_day, cur_min)
    if until_val <= now_day0:
        return False
    if until_val < 1440:
        return True
    now_day1 = (cur_day * 1440) + cur_min
    if until_val > now_day1:
        return True
    return until_val <= (now_day0 + 60)


def _consume_resonance_scan_until_minute(
    session: Optional[Dict[str, Any]],
    combatants: List[Dict[str, Any]],
) -> bool:
    """Read and consume `resonance_scan_until_minute` from session or actor skill_progress; returns True if active."""
    found_vals: List[Any] = []
    if isinstance(session, dict):
        if "resonance_scan_until_minute" in session:
            found_vals.append(session.pop("resonance_scan_until_minute", None))
        extra = session.get("extra")
        if isinstance(extra, dict) and "resonance_scan_until_minute" in extra:
            found_vals.append(extra.pop("resonance_scan_until_minute", None))

    for actor in combatants:
        if not isinstance(actor, dict):
            continue
        if "resonance_scan_until_minute" in actor:
            found_vals.append(actor.pop("resonance_scan_until_minute", None))
        raw_sp = actor.get("skill_progress")
        if isinstance(raw_sp, dict) and "resonance_scan_until_minute" in raw_sp:
            found_vals.append(raw_sp.pop("resonance_scan_until_minute", None))
        elif isinstance(raw_sp, str) and "resonance_scan_until_minute" in raw_sp:
            try:
                sp_dict = json.loads(raw_sp)
                if isinstance(sp_dict, dict) and "resonance_scan_until_minute" in sp_dict:
                    found_vals.append(sp_dict.pop("resonance_scan_until_minute", None))
                    actor["skill_progress"] = json.dumps(sp_dict)
            except Exception:
                pass

    return any(_is_scan_buff_active(v, session) for v in found_vals)


def _strip_one_negative_status(actor: Dict[str, Any]) -> Optional[str]:
    effects = actor.get("status_effects")
    if not isinstance(effects, list) or not effects:
        return None
    kept: List[Any] = []
    removed: Optional[str] = None
    for eff in effects:
        if removed is None:
            inst = normalize_status_effect(eff)
            nm = inst["name"].strip().lower()
            reg = lookup_status_registry_entry(nm)
            is_neg = (reg is not None and str(reg.get("category") or "") in ("debuff", "dot", "cc")) or (
                str(inst.get("category") or "").strip().lower() in ("debuff", "dot", "cc")
            )
            if is_neg:
                removed = inst["name"]
                continue
        kept.append(eff)
    if removed is not None:
        actor["status_effects"] = kept
    return removed


def _pip_key_for_actor(actor: Mapping[str, Any]) -> str:
    raw = actor.get("user_id") or actor.get("id") or actor.get("name") or "player"
    return str(raw)


def _enemy_key(enemy: Mapping[str, Any]) -> str:
    return str(enemy.get("name") or enemy.get("id") or "Anomaly").strip()


class AnomalousCombatAdapter:
    """CombatScenarioAdapter encapsulating Anomalous Incursions / Anomalous High systems."""

    def on_round_start(self, ctx: CombatContext) -> None:
        from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state

        session = ctx.session if isinstance(ctx.session, dict) else None
        pips_map: Dict[str, int] = {}
        if session is not None:
            raw_pm = session.get("player_resonance_pips")
            if isinstance(raw_pm, dict):
                pips_map = {str(k): int(v or 0) for k, v in raw_pm.items()}

        scan_active = _consume_resonance_scan_until_minute(session, ctx.combatants)

        # 1. Initialize enemy Stability/Weakness profiles and record Folklore Tether intel
        for enemy in ctx.enemies:
            if not isinstance(enemy, dict):
                continue
            if "max_stability" not in enemy or enemy.get("max_stability") is None:
                init_enemy_stability_profile(enemy, rng=ctx.rng)
            if scan_active:
                all_w = list(dict.fromkeys(list(enemy.get("revealed_weaknesses") or []) + list(enemy.get("weaknesses") or [])))
                enemy["revealed_weaknesses"] = all_w
                enemy["discovered_weaknesses"] = list(all_w)
                if enemy.get("hidden_weakness"):
                    enemy["hidden_weakness"] = None
                    enemy["hidden_weakness_revealed"] = True
                enemy["tactical_intel_active"] = True
            e_key = _enemy_key(enemy)
            intel = ctx.target_intel.setdefault(e_key, {})
            intel["stability"] = int(enemy.get("stability", 0) or 0)
            intel["max_stability"] = int(enemy.get("max_stability", 0) or 0)
            intel["is_breached"] = bool(enemy.get("is_breached"))
            intel["weaknesses"] = list(enemy.get("weaknesses") or [])
            intel["revealed_weaknesses"] = list(enemy.get("revealed_weaknesses") or [])
            if scan_active:
                intel["matched"] = True
                intel["source"] = "resonance_scan"
                intel["acc_bonus"] = max(10, int(intel.get("acc_bonus") or 0))
                intel["weakness_dmg_mult"] = max(1.15, float(intel.get("weakness_dmg_mult") or 1.0))
                intel["round_one_bonus_active"] = True
                intel["resistances"] = list(enemy.get("resistances") or [])
                intel["immunities"] = list(enemy.get("immunities") or [])
            tether_state = get_enemy_tether_state(enemy)
            if tether_state:
                intel["tether"] = dict(tether_state)

        if scan_active:
            ctx.add_chip(
                CombatModifierChip(
                    id="anomalous_resonance_scan",
                    source="anomalous_adapter",
                    label_key="combat.mod.tactical_intel",
                    label_fallback="Resonance Scan Active",
                    stat="ACC",
                    delta="+10",
                    tone="buff",
                    actor_scope="party",
                )
            )
            ctx.combat_log.append("👁️ **Resonance Scan Active!** Hidden anomalous weaknesses and Round-1 Tactical Intel unlocked!")

        # 2. Initialize encounter Ult Pips, Autonomous Constructs, and Entity Pact references
        active_constructs: List[Dict[str, Any]] = []
        if session is not None:
            active_constructs = [
                dict(c) for c in (session.get("_active_constructs") or []) if isinstance(c, dict)
            ]
        entity_pacts: List[Dict[str, Any]] = []
        if session is not None and isinstance(session.get("active_pacts"), list):
            entity_pacts.extend(dict(p) for p in session["active_pacts"] if isinstance(p, Mapping))

        for actor in ctx.combatants:
            if not isinstance(actor, dict):
                continue
            p_key = _pip_key_for_actor(actor)
            if p_key not in pips_map:
                tier = int(actor.get("tier") or actor.get("level") or 1)
                pips_map[p_key] = get_starting_encounter_pips(tier)
            if session is not None and isinstance(session.get("_resonance_focus"), Mapping) and p_key in session["_resonance_focus"]:
                actor["resonance_focus"] = max(0, min(3, int(session["_resonance_focus"][p_key] or 0)))
            actor_tier = int(actor.get("tier") or actor.get("level") or 1)
            t_mods = evaluate_tier_passives(actor, actor_tier).get("modifiers") or {}
            def_bonus_pct = float(t_mods.get("def_bonus_pct") or 0.0)
            if def_bonus_pct > 0.0:
                if not any("continental anchor" in normalize_status_effect(s)["name"].lower() for s in (actor.get("status_effects") or ())):
                    apply_status_effect(
                        actor,
                        f"Continental Anchor [+{int(round(def_bonus_pct * 100))}% DEF] [2 turns]",
                        source="keystone_t5",
                    )
            if str(actor.get("ability_medium") or "").strip().lower() == "autonomous_construct":
                spawned = ensure_autonomous_construct(
                    actor,
                    active_constructs,
                    force_resummon=False,
                    current_npcs=session.get("current_npcs") if session is not None else None,
                )
                if isinstance(spawned, dict) and spawned not in active_constructs:
                    active_constructs.append(spawned)
            patron_id = actor.get("active_patron_id") or actor.get("patron_id")
            if patron_id:
                entity_pacts.append({"actor": _enemy_key(actor), "patron_id": str(patron_id)})

        if session is not None:
            session["player_resonance_pips"] = pips_map
            if active_constructs:
                session["_active_constructs"] = active_constructs
        ctx.extra["player_resonance_pips"] = dict(pips_map)
        if active_constructs:
            ctx.extra["active_constructs"] = list(active_constructs)
        if entity_pacts:
            ctx.extra["entity_pacts"] = entity_pacts

    def on_attack_hit(
        self,
        ctx: CombatContext,
        attacker: Dict[str, Any],
        target: Dict[str, Any],
        result: Dict[str, Any],
    ) -> None:
        if not isinstance(result, dict) or not result.get("hit", True):
            return

        from mechanics.world.folklore.folklore_mechanics import (
            get_enemy_tether_state,
            try_resolve_zero_hp_tether,
        )

        # 1. Stability shred, Anomaly Breach & Super Break
        br_res: Dict[str, Any] = {"triggered_break": False, "bonus_pips": 0}
        raw_shred = result.get("base_shred")
        if raw_shred is not None:
            base_shred = int(raw_shred or 0)
        elif result.get("is_weapon_attack"):
            base_shred = 10
        else:
            base_shred = 0

        if (
            isinstance(target, dict)
            and int(target.get("max_stability", 0) or 0) > 0
            and not result.get("skip_stability_shred")
            and (base_shred > 0 or target.get("is_breached"))
        ):
            atk_attr = normalize_anomalous_attribute(
                result.get("attack_attr") or attacker.get("attribute") or "physical",
                fallback="physical",
            )
            atk_arch = str(attacker.get("combat_archetype") or "vanguard").strip().lower()
            seasonal_mods = ctx.weather_state.get("combat_modifiers") if isinstance(ctx.weather_state, Mapping) else None
            target_wet = bool(target.get("is_wet") or _enemy_key(target) in (ctx.weather_state.get("wet_actors") or ()))
            w_shred_mult = get_seasonal_weather_shred_mult(atk_attr, seasonal_mods, target_is_wet=target_wet)
            atk_tier = int(attacker.get("tier") or attacker.get("level") or 1) if isinstance(attacker, Mapping) else 1
            atk_t_mods = evaluate_tier_passives(dict(attacker), atk_tier).get("modifiers") or {} if isinstance(attacker, Mapping) else {}
            eff_base_shred = max(1, int(round(base_shred * float(result.get("poise_shred_mult") or 1.0))))
            shred_val = compute_stability_shred(
                eff_base_shred,
                atk_attr,
                atk_arch,
                str(attacker.get("attribute") or atk_attr),
                target,
                catalyst_bonus=float(result.get("catalyst_bonus") or 0.0),
                weather_shred_mult=w_shred_mult,
                shred_flat_bonus=int(atk_t_mods.get("shred_flat_bonus") or 0),
                off_weakness_shred_mult=float(result.get("off_weakness_shred_mult") or 0.0),
            )
            atk_power = int(result.get("attacker_power") or attacker.get("atk") or attacker.get("matk") or 25)
            br_res = apply_stability_and_break(
                target,
                shred_val,
                atk_attr,
                atk_power,
                ctx.combat_log,
                non_lethal_mode=bool(result.get("non_lethal_mode")),
                attacker_actor=attacker if isinstance(attacker, dict) else None,
            )
            if br_res.get("triggered_break"):
                if br_res.get("siphon_hp") and isinstance(attacker, dict) and int(attacker.get("hp", 0) or 0) > 0:
                    a_max_hp = max(1, int(attacker.get("max_hp") or 100))
                    attacker["hp"] = min(a_max_hp, int(attacker["hp"]) + int(br_res["siphon_hp"]))
                if br_res.get("mp_refund") and isinstance(attacker, dict):
                    a_max_mp = max(0, int(attacker.get("max_mp") or 50))
                    attacker["mp"] = min(a_max_mp, int(attacker.get("mp", 0) or 0) + int(br_res["mp_refund"]))
                if br_res.get("squad_heal"):
                    for ally_c in ctx.combatants:
                        if isinstance(ally_c, dict) and int(ally_c.get("hp", 0) or 0) > 0:
                            c_max_h = max(1, int(ally_c.get("max_hp") or 100))
                            ally_c["hp"] = min(c_max_h, int(ally_c["hp"]) + int(br_res["squad_heal"]))
                if br_res.get("squad_cleanse"):
                    cleanse_cnt = int(br_res["squad_cleanse"])
                    for ally_c in ctx.combatants:
                        if isinstance(ally_c, dict) and int(ally_c.get("hp", 0) or 0) > 0:
                            for _ in range(cleanse_cnt):
                                if _strip_one_negative_status(ally_c) is None:
                                    break
            result["stability_shred"] = shred_val
            result["break_result"] = br_res
            ctx.extra["last_break_result"] = br_res

        # 2. Ult Pip economy (+1 Pip on weapon, Relic, or ability hit, +1 on Break, +1 Pact Breach bonus, 0 on Ult cast)
        is_enemy_attacker = (
            not isinstance(attacker, dict)
            or bool(attacker.get("is_enemy"))
            or str(attacker.get("entity_type") or "").strip().lower() == "enemy"
            or any(attacker is e for e in ctx.enemies)
        )
        is_party_attacker = (not is_enemy_attacker) and (
            not ctx.combatants
            or any(
                attacker is c
                or (
                    attacker.get("user_id") is not None
                    and c.get("user_id") == attacker.get("user_id")
                )
                for c in ctx.combatants
                if isinstance(c, dict)
            )
        )
        if is_party_attacker:
            p_key = _pip_key_for_actor(attacker)
            session = ctx.session if isinstance(ctx.session, dict) else None
            pips_map: Dict[str, int] = {}
            if session is not None and isinstance(session.get("player_resonance_pips"), dict):
                pips_map = dict(session["player_resonance_pips"])
            elif isinstance(ctx.extra.get("player_resonance_pips"), dict):
                pips_map = dict(ctx.extra["player_resonance_pips"])
            cur_pips = int(pips_map.get(p_key, attacker.get("ult_pips", 0) or 0))
            pact_breach_bonus = 1 if (result.get("is_pact_skill") and br_res.get("triggered_break")) else 0
            new_pips = update_encounter_pips(
                cur_pips,
                hit_landed=True,
                triggered_break_this_turn=bool(br_res.get("triggered_break")),
                cast_ultimate=bool(result.get("cast_ultimate")),
                extra_break_pips=int(br_res.get("bonus_pips", 0) or 0) + pact_breach_bonus,
            )
            pips_map[p_key] = new_pips
            attacker["ult_pips"] = new_pips
            result["ult_pips"] = new_pips
            ctx.extra["player_resonance_pips"] = pips_map
            if session is not None:
                session["player_resonance_pips"] = pips_map

        # 3. Folklore Vessel / Master Tether 0-HP soft-lock-safe resolution
        if isinstance(target, dict) and int(target.get("hp", 0) or 0) <= 0 and get_enemy_tether_state(target):
            tether_res = try_resolve_zero_hp_tether(target)
            result["tether_resolution"] = tether_res
            if tether_res.get("message"):
                ctx.combat_log.append(str(tether_res["message"]))

    def on_defeat_extraction(
        self,
        ctx: CombatContext,
        session: Dict[str, Any],
        party: List[Any],
    ) -> Optional[Dict[str, Any]]:
        from mechanics.world.events.anomalous import resolve_anomalous_emergency_extraction

        session_id = int((session or {}).get("id") or (session or {}).get("session_id") or 0)
        lead_uid = 0
        if party:
            lead = party[0][0] if isinstance(party[0], (tuple, list)) and party[0] else party[0]
            if isinstance(lead, Mapping):
                lead_uid = int(lead.get("user_id") or lead.get("id") or 0)
        if not lead_uid and isinstance(session, Mapping):
            lead_uid = int(session.get("host_user_id") or 0)

        persist_db = bool(ctx.extra.get("persist_db", True))
        if not persist_db:
            staged_collapse: Dict[str, Any] = {}
            has_active_site = False
            if session_id > 0:
                try:
                    from mechanics.world.anomalies.sites import (
                        get_site_state_dict,
                        resolve_anomalous_site,
                    )
                    import db

                    nodes = db.get_session_world_nodes(session_id) or []
                    spec = resolve_anomalous_site(
                        node_id=str((session or {}).get("current_node_id") or ""),
                        location_str=str((session or {}).get("current_location") or ""),
                        session_nodes=nodes,
                    )
                    if spec and spec.get("site_type") in ("wild_facility", "embedded_wing"):
                        st = get_site_state_dict(session_id, str(spec["site_id"]), world_nodes=nodes)
                        has_active_site = not bool(st.get("pacified"))
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    has_active_site = False
                if has_active_site:
                    staged_collapse = {
                        "staged": True,
                        "node_id": str((session or {}).get("current_node_id") or ""),
                        "location": str((session or {}).get("current_location") or ""),
                        "day": int((session or {}).get("current_day", 1) or 1),
                        "turn": len((session or {}).get("history") or []) + 1,
                    }
            return {
                "extracted": False,
                "staged": True,
                "anomalous_extraction": True,
                "site_collapsed": has_active_site,
                "collapsed_site": staged_collapse,
            }

        if session_id <= 0:
            return {
                "extracted": False,
                "anomalous_extraction": True,
                "site_collapsed": False,
                "collapsed_site": {},
            }

        # `resolve_anomalous_emergency_extraction` collapses the active site once internally;
        # avoid calling `collapse_anomalous_site_on_extraction` redundantly beforehand.
        ext = resolve_anomalous_emergency_extraction(session_id, lead_uid, apply_vitals_to_db=False)
        out = dict(ext) if isinstance(ext, Mapping) else {}
        out["anomalous_extraction"] = True
        out["site_collapsed"] = bool(out.get("site_collapsed") is True)
        out["collapsed_site"] = {"delegated_to_extraction": True}
        return out

    def on_combat_end(self, ctx: CombatContext, report: Dict[str, Any]) -> None:
        from mechanics.combat.post_combat import cleanup_anomalous_combat_session_state

        for actor in ctx.combatants:
            if isinstance(actor, dict) and "resonance_focus" in actor:
                actor["resonance_focus"] = 0
        if isinstance(ctx.session, dict):
            ctx.session.pop("_resonance_focus", None)
            cleanup_anomalous_combat_session_state(ctx.session)
        if isinstance(report, dict):
            report["anomalous_cleanup_completed"] = True

    def enrich_combat_report(self, ctx: CombatContext, report: Dict[str, Any]) -> Dict[str, Any]:
        from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state

        if not isinstance(report, dict):
            return report
        if ctx.modifier_chips and "modifiers_applied" not in report:
            report["modifiers_applied"] = ctx.serialized_modifier_chips()

        enemy_stability: Dict[str, Dict[str, Any]] = {}
        tethers: Dict[str, Dict[str, Any]] = {}
        for enemy in ctx.enemies:
            if not isinstance(enemy, Mapping):
                continue
            e_key = _enemy_key(enemy)
            if "max_stability" in enemy:
                enemy_stability[e_key] = {
                    "stability": int(enemy.get("stability", 0) or 0),
                    "max_stability": int(enemy.get("max_stability", 0) or 0),
                    "is_breached": bool(enemy.get("is_breached")),
                    "weaknesses": list(enemy.get("weaknesses") or []),
                    "revealed_weaknesses": list(enemy.get("revealed_weaknesses") or []),
                }
            ts = get_enemy_tether_state(dict(enemy))
            if ts:
                tethers[e_key] = dict(ts)

        pips = dict(ctx.extra.get("player_resonance_pips") or {})
        if isinstance(ctx.session, Mapping) and isinstance(ctx.session.get("player_resonance_pips"), Mapping):
            pips = dict(ctx.session["player_resonance_pips"])

        report["anomalous_summary"] = {
            "player_resonance_pips": pips,
            "enemy_stability": enemy_stability,
            "tethers": tethers,
            "active_constructs": len(ctx.extra.get("active_constructs") or ()),
            "entity_pacts": list(ctx.extra.get("entity_pacts") or ()),
        }
        return report

    def get_tether_state(self, enemy: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Expose canonical Folklore Tether inspection through the anomalous adapter."""
        from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state

        return get_enemy_tether_state(enemy)

    def seal_tether(self, enemy: Dict[str, Any]) -> Dict[str, Any]:
        """Seal an enemy's Folklore Tether through the canonical resolver."""
        from mechanics.world.folklore.folklore_mechanics import seal_enemy_tether

        return seal_enemy_tether(enemy)

    def check_kin_authority(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        """Evaluate Entity Pact Kin Authority through the canonical pact resolver."""
        from mechanics.magic.pacts.resolver import evaluate_kin_authority

        return evaluate_kin_authority(*args, **kwargs)

    def resolve_containment(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        """Resolve mid-combat anomalous containment or Entity Covenant binding."""
        from mechanics.world.events.anomalous import resolve_anomalous_combat_containment

        return resolve_anomalous_combat_containment(*args, **kwargs)


__all__ = ["AnomalousCombatAdapter"]
