from __future__ import annotations

"""Pack A — Social, Companion Bond, Trait AI & Morale Combat Bridge.

Plugs purely onto Milestone 1's 3-hook bridge spine (`bridge.py` + `events.py`):
- Hook 1 provider (`"social_bridge"`):
  * *Trusted* (`affinity >= 100`): 1/encounter **Synergy Follow-up** (`50%` strike)
    when the player lands a `crit_success` or applies a `hard_cc` status.
  * *Devoted* (`affinity >= 200`): 1/encounter **Guardian Intercept** on an otherwise
    lethal hit against the player (`-65%` dmg, player stays `>= 1 HP`, evaluated
    *before* solo companion extraction).
  * Trait-driven AI profiles attached per companion in `ctx.companion_perks["companions"]`.
  * Morale-driven `Parley / Intimidate` scaling on `CHA`, faction standing, and foe
    `<35% HP` or outnumbered.
- Hook 3 subscriber (`CombatEndedEvent`):
  * Post-victory **Camaraderie** affinity bump (`+1` standard, `+2` elite/boss,
    max 1/encounter; skipped on `spar_end` / `sim_end`).
  * 1-turn **Post-Combat Composure Buffer** (`post_combat_composure_until_turn = turn + 1`).
  * Deterministic, phone-gated **Hospital Check-In DM** on `defeat_extracted`
    (zero extra LLM calls; disabled in non-phone scenarios like `fantasy`).
"""

import logging
import random
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from localization import get_combat_bridge_label
from mechanics.characters.traits.core import get_trait
from mechanics.combat.attributes import calculate_combat_attributes, resolve_party_command_aura
from mechanics.combat.bridge import (
    CombatContext,
    CombatModifierChip,
    register_context_provider,
)
from mechanics.combat.damage import apply_damage_to_combatant
from mechanics.combat.enemies import get_enemy_armor_profile, get_enemy_weapon_profile
from mechanics.combat.formulas import calculate_tactical_damage
from mechanics.combat.types import get_combatant_stat
from mechanics.narrative.scene.events import CombatEndedEvent, bus

log = logging.getLogger("hikayat.combat.bridges.social")

AFFINITY_TRUSTED_THRESHOLD: int = 100
AFFINITY_DEVOTED_THRESHOLD: int = 200
SYNERGY_FOLLOWUP_DAMAGE_MULT: float = 0.50
GUARDIAN_INTERCEPT_DAMAGE_MULT: float = 0.35
MORALE_PARLEY_HP_THRESHOLD: float = 0.35
CAMARADERIE_STANDARD_DELTA: int = 1
CAMARADERIE_ELITE_BOSS_DELTA: int = 2

TRAIT_AI_GROUPS: Dict[str, frozenset[str]] = {
    "peel_guard": frozenset({"protective"}),
    "debuff_low_dt": frozenset({"cunning", "strategic"}),
    "triage_cleanse": frozenset({"empathetic", "gentle"}),
    "burst": frozenset({"reckless", "competitive", "ambitious"}),
}

_TERMINAL_COMPOSURE_OUTCOMES: frozenset[str] = frozenset({
    "victory",
    "defeat_extracted",
    "retreat",
    "parley_resolved",
})


def _slugify(value: str, fallback: str = "actor") -> str:
    clean = "".join(ch if ch.isalnum() else "_" for ch in str(value or "").strip().lower()).strip("_")
    while "__" in clean:
        clean = clean.replace("__", "_")
    return clean or fallback


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or isinstance(value, bool):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _session_language(session: Mapping[str, Any] | None) -> str:
    if isinstance(session, Mapping):
        raw = session.get("narration_language") or session.get("language") or "en"
        return str(raw or "en").strip().lower()[:2] or "en"
    return "en"


def _get_session_bridge_state(session: Any) -> Dict[str, Any]:
    if not isinstance(session, dict):
        return {}
    state = session.get("_social_bridge_state")
    if not isinstance(state, dict):
        state = {}
        session["_social_bridge_state"] = state
    return state


def _is_player_combatant(
    actor: Mapping[str, Any],
    player_chars: Sequence[Mapping[str, Any]] = (),
) -> bool:
    if actor.get("_is_party_npc") or actor.get("is_summon") or actor.get("is_autonomous_construct"):
        return False
    etype = str(actor.get("entity_type") or "").strip().lower()
    if etype in ("enemy", "companion", "construct", "summon"):
        return False
    if etype == "player":
        return True
    if player_chars:
        p_ids = {id(p) for p in player_chars if isinstance(p, Mapping)}
        if id(actor) in p_ids:
            return True
        p_uids = {p.get("user_id") for p in player_chars if isinstance(p, Mapping) and p.get("user_id") is not None}
        if actor.get("user_id") is not None and actor.get("user_id") in p_uids:
            return True
        p_names = {str(p.get("name") or "").strip().lower() for p in player_chars if isinstance(p, Mapping) and p.get("name")}
        a_name = str(actor.get("name") or "").strip().lower()
        if a_name and a_name in p_names:
            return True
        return False
    return actor.get("user_id") is not None


def _match_contact(
    companion: Mapping[str, Any],
    contacts: Sequence[Mapping[str, Any]],
) -> Optional[Mapping[str, Any]]:
    if not contacts:
        return None
    cand_keys: List[str] = []
    for raw_k in (companion.get("npc_id"), companion.get("npc_key"), companion.get("name")):
        s = str(raw_k or "").strip().lower()
        if s:
            cand_keys.append(s)
            cand_keys.append(db.canon_social_npc_id(s))
    cand_set = {k for k in cand_keys if k}
    if not cand_set:
        return None
    for row in contacts:
        if not isinstance(row, Mapping):
            continue
        r_id = str(row.get("npc_id") or "").strip().lower()
        r_nm = str(row.get("name") or "").strip().lower()
        if r_id in cand_set or r_nm in cand_set or db.canon_social_npc_id(r_nm or r_id) in cand_set:
            return row
    return None


def _extract_raw_traits(
    companion: Mapping[str, Any],
    matched_contact: Optional[Mapping[str, Any]] = None,
) -> List[str]:
    found: List[str] = []
    seen: set[str] = set()

    def _add(raw_seq: Any) -> None:
        if isinstance(raw_seq, str):
            items: Sequence[Any] = [p.strip() for p in raw_seq.split(",") if p.strip()]
        elif isinstance(raw_seq, (list, tuple, set)):
            items = list(raw_seq)
        else:
            return
        for item in items:
            raw_txt = str(item or "").strip()
            if not raw_txt:
                continue
            t_def = get_trait(raw_txt)
            tid = str(t_def["id"]).strip().lower() if isinstance(t_def, Mapping) and t_def.get("id") else raw_txt.lower()
            if tid and tid not in seen:
                seen.add(tid)
                found.append(tid)

    _add(companion.get("traits"))
    _add(companion.get("unlocked_traits"))
    b_info = companion.get("basic_info")
    if isinstance(b_info, Mapping):
        _add(b_info.get("traits"))
    if isinstance(matched_contact, Mapping):
        _add(matched_contact.get("traits"))
        _add(matched_contact.get("unlocked_traits"))
        c_bi = matched_contact.get("basic_info")
        if isinstance(c_bi, Mapping):
            _add(c_bi.get("traits"))
    return found


def resolve_companion_affinity(
    session: Any,
    companion: Mapping[str, Any],
    *,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
) -> int:
    """Resolve effective affinity score for a companion from inline fields or session contacts."""
    for key in ("affinity", "relationship_score", "score"):
        raw = companion.get(key)
        if raw is not None and not isinstance(raw, bool):
            return _safe_int(raw, 0)
    contact_rows: Sequence[Mapping[str, Any]] = contacts if contacts is not None else ()
    if not contact_rows and isinstance(session, Mapping):
        raw_sess_contacts = session.get("contacts")
        if isinstance(raw_sess_contacts, list):
            contact_rows = raw_sess_contacts
        else:
            sid = _safe_int(session.get("id") or session.get("session_id"), 0)
            if sid > 0:
                try:
                    contact_rows = db.get_contacts(sid, ensure_scene=False) or ()
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    contact_rows = ()
    matched = _match_contact(companion, contact_rows)
    if isinstance(matched, Mapping):
        return _safe_int(matched.get("relationship_score", matched.get("score", 0)), 0)
    return 0


def resolve_companion_trait_ai_profile(
    companion: Mapping[str, Any],
    *,
    contacts: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build deterministic trait-driven AI weights from a companion's active traits."""
    matched = _match_contact(companion, contacts or ())
    traits = _extract_raw_traits(companion, matched_contact=matched)
    trait_set = set(traits)

    peel_guard = bool(trait_set & TRAIT_AI_GROUPS["peel_guard"])
    debuff_low_dt = bool(trait_set & TRAIT_AI_GROUPS["debuff_low_dt"])
    triage_cleanse = bool(trait_set & TRAIT_AI_GROUPS["triage_cleanse"])
    burst = bool(trait_set & TRAIT_AI_GROUPS["burst"])

    priorities: List[str] = []
    if triage_cleanse:
        priorities.append("triage_cleanse")
    if peel_guard:
        priorities.append("peel_guard")
    if debuff_low_dt:
        priorities.append("debuff_low_dt")
    if burst:
        priorities.append("burst")

    return {
        "traits": traits,
        "priorities": priorities,
        "primary_style": priorities[0] if priorities else "balanced",
        "prefers_peel_guard": peel_guard,
        "prefers_debuffed_low_dt": debuff_low_dt,
        "prefers_triage_cleanse": triage_cleanse,
        "prefers_burst": burst,
        "triage_threshold": 0.55 if triage_cleanse else 0.30,
        "peel_threshold": 0.70 if peel_guard else 0.40,
        "skip_take_cover": burst,
    }


def _load_session_factions(session: Any) -> List[Dict[str, Any]]:
    if isinstance(session, Mapping):
        raw_fac = session.get("factions")
        if isinstance(raw_fac, list) and raw_fac:
            return [dict(f) for f in raw_fac if isinstance(f, Mapping)]
        sid = _safe_int(session.get("id") or session.get("session_id"), 0)
        if sid > 0:
            try:
                return [dict(f) for f in (db.get_factions(sid) or ()) if isinstance(f, Mapping)]
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                return []
    return []


def _resolve_parley_equipped_items(
    session: Any,
    actor: Mapping[str, Any],
    equipped_items: Optional[Sequence[Mapping[str, Any]]] = None,
) -> List[Mapping[str, Any]]:
    if equipped_items is not None:
        return [it for it in equipped_items if isinstance(it, Mapping)]
    for key in ("equipped_items", "equipment", "inventory"):
        raw_eq = actor.get(key)
        if isinstance(raw_eq, Mapping):
            return [v for v in raw_eq.values() if isinstance(v, Mapping)]
        if isinstance(raw_eq, Sequence) and not isinstance(raw_eq, (str, bytes)):
            return [v for v in raw_eq if isinstance(v, Mapping)]
    uid = _safe_int(actor.get("user_id"), 0)
    if isinstance(session, Mapping) and uid > 0:
        preloaded = session.get("_preloaded_equipment_by_uid")
        if isinstance(preloaded, Mapping) and isinstance(preloaded.get(uid), Mapping):
            return [v for v in preloaded[uid].values() if isinstance(v, Mapping)]
        sid = _safe_int(session.get("id") or session.get("session_id"), 0)
        if sid > 0:
            try:
                eq_map = db.get_equipment(uid, char=dict(actor), session_id=sid) or {}
                return [v for v in eq_map.values() if isinstance(v, Mapping)]
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                return []
    return []


def compute_morale_parley_bonus(
    session: Any,
    acting_char: Mapping[str, Any] | None,
    enemies: Sequence[Mapping[str, Any]],
    *,
    living_allies: Sequence[Mapping[str, Any]] = (),
    target_enemy: Optional[Mapping[str, Any]] = None,
    factions: Optional[Sequence[Mapping[str, Any]]] = None,
    authority_stand_down: Optional[Mapping[str, Any]] = None,
    equipped_items: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Compute morale-driven Parley / Intimidate leverage from CHA, faction standing, HP <35%, outnumbering, overt_heavy armor, and authority stand-down."""
    from mechanics.items.clothing import evaluate_outfit_cohesion

    actor = acting_char if isinstance(acting_char, Mapping) else {}
    cha_val = get_combatant_stat(dict(actor), "CHA", default=5)
    cha_bonus = max(0, cha_val - 3) * 4

    eq_items = _resolve_parley_equipped_items(session, actor, equipped_items=equipped_items)
    cohesion = evaluate_outfit_cohesion(eq_items, venue_context={"in_combat": True}) if eq_items else {
        "armor_visibility": "concealable",
        "intimidate_bonus": 0,
    }
    armor_visibility = str(cohesion.get("armor_visibility") or "concealable")
    armor_intimidate_bonus = int(cohesion.get("intimidate_bonus") or 0) if armor_visibility == "overt_heavy" else 0

    living_enemies = [
        e for e in (enemies or ())
        if isinstance(e, Mapping) and _safe_int(e.get("hp", 0), 0) > 0
    ]
    focus_enemies = (
        [target_enemy]
        if isinstance(target_enemy, Mapping) and _safe_int(target_enemy.get("hp", 0), 0) > 0
        else living_enemies
    )
    hp_low = any(
        (_safe_int(e.get("hp", 0), 0) / max(1.0, float(_safe_int(e.get("max_hp", 100), 100)))) < MORALE_PARLEY_HP_THRESHOLD
        for e in focus_enemies
    )
    hp_low_bonus = 20 if hp_low else 0

    living_ally_count = len([
        a for a in (living_allies or ())
        if isinstance(a, Mapping) and _safe_int(a.get("hp", 0), 0) > 0
    ])
    if living_ally_count == 0 and actor:
        living_ally_count = 1
    outnumbered = bool(living_enemies and living_ally_count > len(living_enemies))
    outnumbered_bonus = 15 if outnumbered else 0

    fac_rows = list(factions) if factions is not None else _load_session_factions(session)
    fac_bonus = 0
    best_standing = 0
    matched_faction = ""
    for foe in focus_enemies:
        if foe.get("faction_standing") is not None:
            st = _safe_int(foe.get("faction_standing"), 0)
            cand_b = max(-10, min(20, st // 5))
            if abs(cand_b) >= abs(fac_bonus):
                fac_bonus = cand_b
                best_standing = st
                matched_faction = str(foe.get("faction") or foe.get("faction_id") or "")
            continue
        raw_fid = str(foe.get("faction_id") or foe.get("faction") or "").strip().lower()
        if not raw_fid:
            continue
        raw_slug = raw_fid.replace(" ", "_")
        for fac in fac_rows:
            fid = str(fac.get("faction_id") or "").strip().lower()
            fnm = str(fac.get("name") or "").strip().lower()
            if raw_slug == fid or raw_fid == fnm or raw_fid in fnm:
                st = _safe_int(fac.get("reputation_score", fac.get("standing", 0)), 0)
                cand_b = max(-10, min(20, st // 5))
                if abs(cand_b) >= abs(fac_bonus):
                    fac_bonus = cand_b
                    best_standing = st
                    matched_faction = str(fac.get("name") or fid)

    auth_active = False
    auth_bonus = 0
    if isinstance(authority_stand_down, Mapping) and _safe_int(authority_stand_down.get("standing"), 0) >= 50:
        a_fid = str(authority_stand_down.get("faction_id") or "").strip().lower()
        a_fnm = str(authority_stand_down.get("faction_name") or "").strip().lower()
        a_enemy = str(authority_stand_down.get("enemy") or "").strip().lower()
        for foe in focus_enemies:
            f_fid = str(foe.get("faction_id") or foe.get("faction") or "").strip().lower()
            f_slug = f_fid.replace(" ", "_")
            f_nm = str(foe.get("name") or "").strip().lower()
            if (
                (a_fid and (a_fid == f_slug or a_fid == f_fid))
                or (a_fnm and f_fid and (f_fid in a_fnm or a_fnm in f_fid))
                or (a_enemy and f_nm == a_enemy)
            ):
                auth_active = True
                break
    if not auth_active and best_standing >= 50:
        auth_active = True
    if auth_active:
        auth_bonus = 20

    total_bonus = cha_bonus + hp_low_bonus + outnumbered_bonus + fac_bonus + auth_bonus + armor_intimidate_bonus
    dc_bonus = (
        (2 if hp_low else 0)
        + (1 if outnumbered else 0)
        + max(0, fac_bonus // 10)
        + (2 if auth_active else 0)
        + max(0, (cha_val - 5) // 2)
    )
    if actor:
        alive_non_summon = [
            a for a in (living_allies or ())
            if isinstance(a, Mapping)
            and _safe_int(a.get("hp", a.get("max_hp", 1)), 0) > 0
            and not a.get("is_summon")
            and not a.get("is_autonomous_construct")
        ]
        is_solo_parley = len(alive_non_summon) <= 1
        actor_aura = calculate_combat_attributes(
            dict(actor),
            eq_items,
            scenario=str(session.get("scenario") or "fantasy") if isinstance(session, Mapping) else "fantasy",
            allow_non_combat=True,
            actor_role="player",
            is_solo=is_solo_parley,
        ).get("party_command_aura") or {}
        dc_bonus += int(actor_aura.get("parley_dc_reduction", 0) or 0)
        if is_solo_parley and float(actor_aura.get("solo_parley_bonus_pct", 0.0) or 0.0) > 0.0:
            total_bonus += int(round(float(actor_aura["solo_parley_bonus_pct"]) * 100.0))
    return {
        "cha": cha_val,
        "cha_bonus": cha_bonus,
        "faction_bonus": fac_bonus,
        "faction_standing": best_standing,
        "faction_name": matched_faction,
        "hp_low": hp_low,
        "hp_low_bonus": hp_low_bonus,
        "outnumbered": outnumbered,
        "outnumbered_bonus": outnumbered_bonus,
        "authority_stand_down": auth_active,
        "authority_bonus": auth_bonus,
        "armor_visibility": armor_visibility,
        "armor_intimidate_bonus": armor_intimidate_bonus,
        "total_bonus": total_bonus,
        "dc_bonus": dc_bonus,
    }


def _record_triggered_impact(
    combat_ctx: Optional[CombatContext],
    session: Any,
    *,
    impact_id: str,
    label_key: str,
    fallback_key: str,
    actor: str,
    params: Optional[Dict[str, Any]] = None,
    delta: int | float | None = None,
) -> None:
    lang = _session_language(session if isinstance(session, Mapping) else None)
    fmt_kwargs = params or {}
    payload: Dict[str, Any] = {
        "id": impact_id,
        "source": "social_bridge",
        "label_key": label_key,
        "label_fallback": get_combat_bridge_label(fallback_key, lang, **fmt_kwargs),
        "actor": actor,
    }
    if params:
        payload["params"] = dict(params)
    if delta is not None:
        payload["delta"] = delta

    if isinstance(combat_ctx, CombatContext):
        impacts = combat_ctx.extra.setdefault("triggered_impacts", [])
        if not any(isinstance(i, Mapping) and i.get("id") == impact_id for i in impacts):
            impacts.append(payload)

    state = _get_session_bridge_state(session)
    if isinstance(session, dict):
        s_impacts = state.setdefault("triggered_impacts", [])
        if not any(isinstance(i, Mapping) and i.get("id") == impact_id for i in s_impacts):
            s_impacts.append(payload)


def _append_unique_world_impact(report: Dict[str, Any], entry: Dict[str, Any]) -> None:
    impacts = report.get("world_impacts")
    if not isinstance(impacts, list):
        impacts = []
        report["world_impacts"] = impacts
    eid = str(entry.get("id") or "")
    for existing in impacts:
        if isinstance(existing, Mapping) and str(existing.get("id") or "") == eid:
            return
    impacts.append(entry)


def _make_guardian_intercept_hook(
    devoted_companions: List[Dict[str, Any]],
    combat_ctx: CombatContext,
    session: Any,
) -> Callable[[Dict[str, Any], int, Optional[Dict[str, Any]], Dict[str, Any]], Dict[str, Any]]:
    """Build the pre-lethal Guardian Intercept callback for Devoted (affinity >= 200) companions."""

    def _guardian_intercept_hook(
        target: Dict[str, Any],
        incoming_dmg: int,
        attacker: Optional[Dict[str, Any]],
        round_ctx: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not isinstance(target, dict) or incoming_dmg <= 0:
            return {}
        player_chars = round_ctx.get("player_chars") if isinstance(round_ctx, Mapping) else ()
        if not _is_player_combatant(target, player_chars=player_chars or ()):
            return {}

        curr_hp = _safe_int(target.get("hp", target.get("max_hp", 100)), 0)
        curr_temp = _safe_int(target.get("temp_hp", 0), 0)
        if curr_hp <= 0 or (curr_hp + curr_temp - incoming_dmg) > 0:
            return {}

        eff_sess = round_ctx.get("session") if isinstance(round_ctx, Mapping) and isinstance(round_ctx.get("session"), dict) else session
        state = _get_session_bridge_state(eff_sess)
        if state.get("guardian_intercept_used") or combat_ctx.extra.get("guardian_intercept_used"):
            return {}

        live_allies = (
            list(round_ctx.get("living_allies") or ())
            if isinstance(round_ctx, Mapping)
            else list(combat_ctx.combatants or ())
        )
        live_by_name = {
            str(a.get("name") or "").strip().lower(): a
            for a in live_allies
            if isinstance(a, Mapping) and _safe_int(a.get("hp", 0), 0) > 0
        }
        chosen_comp: Optional[Mapping[str, Any]] = None
        for cand in devoted_companions:
            c_nm_low = str(cand.get("name") or "").strip().lower()
            if live_by_name:
                if c_nm_low in live_by_name:
                    chosen_comp = live_by_name[c_nm_low]
                    break
            elif _safe_int(cand.get("hp", 0), 0) > 0:
                chosen_comp = cand
                break
        if chosen_comp is None:
            return {}

        comp_name = str(chosen_comp.get("name") or "Companion")
        target_name = str(target.get("name") or "Hero")
        adjusted_dmg = max(0, int(round(incoming_dmg * GUARDIAN_INTERCEPT_DAMAGE_MULT)))

        combat_ctx.extra["guardian_intercept_used"] = True
        if isinstance(eff_sess, dict):
            state["guardian_intercept_used"] = True
            state["guardian_intercept_by"] = comp_name

        _record_triggered_impact(
            combat_ctx,
            eff_sess,
            impact_id=f"guardian_intercept_{_slugify(comp_name)}",
            label_key="combat.impact.guardian_intercept",
            fallback_key="impact.guardian_intercept",
            actor=comp_name,
        )
        return {
            "damage": adjusted_dmg,
            "floor_hp": 1,
            "intercepted": True,
            "companion": comp_name,
            "message": (
                f"🛡️ **{comp_name}** threw themselves in front of **{target_name}** "
                f"(*Guardian Intercept* — lethal blow blunted!)"
            ),
        }

    return _guardian_intercept_hook


def _make_synergy_followup_hook(
    trusted_companions: List[Dict[str, Any]],
    combat_ctx: CombatContext,
    session: Any,
) -> Callable[[Dict[str, Any], Dict[str, Any], Optional[Dict[str, Any]], str], Dict[str, Any]]:
    """Build the 1/encounter Trusted Synergy Follow-up callback (50% strike on player crit/hard CC)."""

    def _synergy_followup(
        round_ctx: Dict[str, Any],
        player_actor: Dict[str, Any],
        target_enemy: Optional[Dict[str, Any]],
        trigger_reason: str,
    ) -> Dict[str, Any]:
        if not isinstance(round_ctx, dict) or not isinstance(player_actor, dict):
            return {"triggered": False}
        eff_sess = round_ctx.get("session") if isinstance(round_ctx.get("session"), dict) else session
        state = _get_session_bridge_state(eff_sess)
        apex_state = (
            eff_sess.setdefault("_attribute_apex_state", {})
            if isinstance(eff_sess, dict)
            else {}
        )
        live_allies = list(round_ctx.get("living_allies") or combat_ctx.combatants or ())
        scen_k = str(round_ctx.get("scen_cbt") or combat_ctx.scenario_key or "fantasy")
        party_aura = resolve_party_command_aura(live_allies, scenario=scen_k, session=eff_sess if isinstance(eff_sess, Mapping) else None)
        synergy_cap_from_aura = min(2, 1 + int(party_aura.get("synergy_cap_bonus", 0) or 0))
        synergy_max = synergy_cap_from_aura
        if isinstance(eff_sess, dict):
            apex_state["synergy_max_per_combat"] = synergy_cap_from_aura
        cur_count = int(state.get("synergy_followup_count", combat_ctx.extra.get("synergy_followup_count", 0)) or 0)
        if state.get("synergy_followup_used") and cur_count == 0:
            cur_count = 1
        if cur_count >= synergy_max:
            return {"triggered": False}

        enemies = list(round_ctx.get("enemies") or ())
        foe: Optional[Dict[str, Any]] = None
        if isinstance(target_enemy, dict) and _safe_int(target_enemy.get("hp", 0), 0) > 0:
            foe = target_enemy
        else:
            foe = next((e for e in enemies if isinstance(e, dict) and _safe_int(e.get("hp", 0), 0) > 0), None)
        if foe is None:
            return {"triggered": False}

        live_by_name = {
            str(a.get("name") or "").strip().lower(): a
            for a in live_allies
            if isinstance(a, dict) and _safe_int(a.get("hp", 0), 0) > 0
        }
        comp: Optional[Dict[str, Any]] = None
        for cand in trusted_companions:
            nm_low = str(cand.get("name") or "").strip().lower()
            if nm_low in live_by_name:
                comp = live_by_name[nm_low]
                break
        if comp is None:
            return {"triggered": False}

        comp_name = str(comp.get("name") or "Companion")
        comp_arch = str(comp.get("archetype") or "Companion")
        comp_lvl = max(1, _safe_int(comp.get("level", 1), 1))
        comp_attrs = calculate_combat_attributes(comp, scenario=scen_k, allow_non_combat=True, actor_role="companion")
        if float(party_aura.get("atk_mult_bonus", 0.0) or 0.0) > 0.0:
            comp_attrs["atk"] = max(1, int(round(comp_attrs.get("atk", 15) * (1.0 + float(party_aura["atk_mult_bonus"])))))
            comp_attrs["matk"] = max(1, int(round(comp_attrs.get("matk", 15) * (1.0 + float(party_aura["matk_mult_bonus"])))))
        if int(party_aura.get("acc_bonus", 0) or 0) > 0:
            comp_attrs["acc"] = int(comp_attrs.get("acc", 66)) + int(party_aura["acc_bonus"])
            comp_attrs["macc"] = int(comp_attrs.get("macc", 66)) + int(party_aura["macc_bonus"])
        weapon_meta = dict(comp.get("weapon_profile") or get_enemy_weapon_profile(comp_arch))
        weapon_meta.pop("attack_profiles", None)

        foe_arch = str(foe.get("archetype") or "Brute")
        foe_armor = dict(foe.get("armor_profile") or get_enemy_armor_profile(foe_arch))
        foe_attrs = calculate_combat_attributes(foe, actor_role="enemy")
        foe_attrs.update({
            "weaknesses": foe.get("weaknesses", []),
            "resistances": foe.get("resistances", []),
            "immunities": foe.get("immunities", []),
            "physicality": foe.get("physicality", "corporeal"),
        })

        tres = calculate_tactical_damage(
            attacker_attrs=comp_attrs,
            defender_attrs=foe_attrs,
            weapon_meta=weapon_meta,
            armor_meta=foe_armor,
            tier="success",
            attacker_level=comp_lvl,
            defender_max_hp=max(1, _safe_int(foe.get("max_hp", 100), 100)),
        )
        syn_dmg_mult = SYNERGY_FOLLOWUP_DAMAGE_MULT * (1.0 + float(party_aura.get("synergy_damage_bonus_pct", 0.0) or 0.0))
        raw_dmg = max(1, int(round(max(2, _safe_int(tres.get("damage", 0), 0)) * syn_dmg_mult)))
        is_nl = bool(round_ctx.get("is_non_lethal_active") or foe.get("requires_non_lethal_subdue"))
        if is_nl:
            raw_dmg = min(max(0, _safe_int(foe.get("hp", 0), 0) - 1), raw_dmg)

        apply_fn = round_ctx.get("apply_damage_to_enemy")
        if callable(apply_fn):
            actual = _safe_int(apply_fn(foe, raw_dmg, attacker=comp), 0)
        else:
            actual = apply_damage_to_combatant(foe, raw_dmg, attacker=comp, non_lethal_mode=is_nl)

        new_count = cur_count + 1
        combat_ctx.extra["synergy_followup_count"] = new_count
        combat_ctx.extra["synergy_followup_used"] = new_count >= synergy_max
        if isinstance(eff_sess, dict):
            state["synergy_followup_count"] = new_count
            state["synergy_followup_used"] = new_count >= synergy_max
            state["synergy_followup_by"] = comp_name

        round_ctx["total_enemy_damage"] = _safe_int(round_ctx.get("total_enemy_damage", 0), 0) + actual
        comp_dmg_map = round_ctx.setdefault("companion_damage_by_name", {})
        comp_dmg_map[comp_name] = _safe_int(comp_dmg_map.get(comp_name, 0), 0) + actual
        p_name = str(player_actor.get("name") or "Hero")
        f_name = str(foe.get("name") or "Enemy")
        round_ctx.setdefault("combat_log", []).append(
            f"🤝 **{comp_name}** seized **{p_name}**'s opening ({trigger_reason}) with a **Synergy Follow-up** strike on **{f_name}** for **{actual} damage**!"
        )
        round_ctx.setdefault("companion_actions", []).append(
            {
                "actor": comp_name,
                "skill_id": "synergy_followup",
                "skill_name": "Synergy Follow-up",
                "target": f_name,
                "damage": actual,
                "trigger": trigger_reason,
            }
        )
        _record_triggered_impact(
            combat_ctx,
            eff_sess,
            impact_id=f"synergy_followup_{_slugify(comp_name)}",
            label_key="combat.impact.synergy_followup",
            fallback_key="impact.synergy_followup",
            actor=comp_name,
        )
        return {"triggered": True, "companion": comp_name, "target": f_name, "damage": actual}

    return _synergy_followup


def social_context_provider(
    session: Any,
    combatants: Sequence[Dict[str, Any]],
    enemies: Sequence[Dict[str, Any]],
    ctx: CombatContext,
    *,
    scenario_key: str = "",
    rng: Optional[random.Random] = None,
) -> None:
    """Hook 1 provider populating companion bond perks, trait AI profiles, and morale parley leverage."""
    _ = rng
    sess = session if isinstance(session, dict) else {}
    lang = _session_language(sess)
    state = _get_session_bridge_state(sess)

    # Preload contacts and factions once per context build (no N+1 DB calls)
    contacts: List[Dict[str, Any]] = []
    if isinstance(sess.get("contacts"), list):
        contacts = [dict(c) for c in sess["contacts"] if isinstance(c, Mapping)]
    else:
        sid = _safe_int(sess.get("id") or sess.get("session_id"), 0)
        if sid > 0:
            try:
                contacts = [dict(c) for c in (db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or ()) if isinstance(c, Mapping)]
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                contacts = []

    player_chars = [c for c in combatants if isinstance(c, dict) and _is_player_combatant(c)]
    if not player_chars and combatants:
        player_chars = [combatants[0]]

    party_npcs_by_name: Dict[str, Dict[str, Any]] = {}
    for raw_p in sess.get("party_npcs") or ():
        if isinstance(raw_p, dict) and raw_p.get("name"):
            party_npcs_by_name[str(raw_p["name"]).strip().lower()] = raw_p

    companion_candidates: List[Dict[str, Any]] = []
    seen_names: set[str] = set()
    for actor in list(combatants) + list(sess.get("party_npcs") or ()):
        if not isinstance(actor, dict):
            continue
        if _is_player_combatant(actor, player_chars=player_chars):
            continue
        if actor.get("is_summon") or actor.get("is_autonomous_construct"):
            continue
        nm = str(actor.get("name") or "").strip()
        if not nm or nm.lower() in seen_names:
            continue
        seen_names.add(nm.lower())
        merged = dict(party_npcs_by_name.get(nm.lower(), {}))
        merged.update(actor)
        companion_candidates.append(merged)

    comp_perks_map: Dict[str, Dict[str, Any]] = {}
    trusted_list: List[Dict[str, Any]] = []
    devoted_list: List[Dict[str, Any]] = []
    party_aura_ctx = resolve_party_command_aura(combatants, scenario=scenario_key or str(sess.get("scenario") or "fantasy"), session=sess)
    synergy_max_ctx = min(2, 1 + int(party_aura_ctx.get("synergy_cap_bonus", 0) or 0))
    if isinstance(sess, dict):
        apex_state_ctx = sess.setdefault("_attribute_apex_state", {})
        apex_state_ctx["synergy_max_per_combat"] = synergy_max_ctx
    synergy_count_ctx = int(state.get("synergy_followup_count", ctx.extra.get("synergy_followup_count", 0)) or 0)
    if state.get("synergy_followup_used") and synergy_count_ctx == 0:
        synergy_count_ctx = 1
    synergy_spent = synergy_count_ctx >= synergy_max_ctx
    intercept_spent = bool(state.get("guardian_intercept_used") or ctx.extra.get("guardian_intercept_used"))

    for comp in companion_candidates:
        c_name = str(comp.get("name") or "Companion")
        c_slug = _slugify(c_name)
        affinity = resolve_companion_affinity(sess, comp, contacts=contacts)
        trait_ai = resolve_companion_trait_ai_profile(comp, contacts=contacts)
        is_alive = _safe_int(comp.get("hp", comp.get("max_hp", 1)), 1) > 0
        is_trusted = affinity >= AFFINITY_TRUSTED_THRESHOLD
        is_devoted = affinity >= AFFINITY_DEVOTED_THRESHOLD
        tier = "devoted" if is_devoted else ("trusted" if is_trusted else "none")
        syn_avail = bool(is_alive and is_trusted and not synergy_spent)
        int_avail = bool(is_alive and is_devoted and not intercept_spent)

        comp_perks_map[c_name] = {
            "affinity": affinity,
            "tier": tier,
            "synergy_available": syn_avail,
            "intercept_available": int_avail,
            "trait_ai": trait_ai,
        }
        if is_alive and is_trusted:
            trusted_list.append(comp)
        if is_alive and is_devoted:
            devoted_list.append(comp)

        if syn_avail:
            ctx.add_chip(
                CombatModifierChip(
                    id=f"social_synergy_{c_slug}",
                    source="social_bridge",
                    label_key="combat.mod.synergy_followup",
                    label_fallback=get_combat_bridge_label("mod.synergy_followup", lang),
                    stat="SYNERGY",
                    delta="50%",
                    tone="buff",
                    actor_scope=c_name,
                )
            )
        if int_avail:
            ctx.add_chip(
                CombatModifierChip(
                    id=f"social_intercept_{c_slug}",
                    source="social_bridge",
                    label_key="combat.mod.guardian_intercept",
                    label_fallback=get_combat_bridge_label("mod.guardian_intercept", lang),
                    stat="INTERCEPT",
                    delta="-65%",
                    tone="buff",
                    actor_scope=c_name,
                )
            )

    ctx.companion_perks["companions"] = comp_perks_map
    if trusted_list:
        trusted_list.sort(key=lambda c: comp_perks_map[str(c["name"])]["affinity"], reverse=True)
        ctx.companion_perks["synergy_followup"] = _make_synergy_followup_hook(trusted_list, ctx, sess)
    if devoted_list:
        devoted_list.sort(key=lambda c: comp_perks_map[str(c["name"])]["affinity"], reverse=True)
        ctx.companion_perks["guardian_intercept"] = _make_guardian_intercept_hook(devoted_list, ctx, sess)

    # Morale-driven Parley / Intimidate bonus
    lead_player = player_chars[0] if player_chars else None
    morale_info = compute_morale_parley_bonus(
        sess,
        lead_player,
        enemies,
        living_allies=combatants,
    )
    ctx.extra["morale_parley"] = morale_info
    if morale_info["hp_low"] or morale_info["outnumbered"] or morale_info["faction_bonus"] > 0:
        ctx.add_chip(
            CombatModifierChip(
                id="social_morale_parley",
                source="social_bridge",
                label_key="combat.mod.morale_parley",
                label_fallback=get_combat_bridge_label("mod.morale_parley", lang),
                stat="PARLEY",
                delta=int(morale_info["total_bonus"]),
                tone="buff",
                actor_scope="party",
            )
        )


def _select_checkin_companion(
    session: Mapping[str, Any],
    report: Mapping[str, Any],
    contacts: Sequence[Mapping[str, Any]],
) -> Tuple[str, str]:
    extraction = report.get("extraction") if isinstance(report.get("extraction"), Mapping) else {}
    rescuer_name = str(extraction.get("rescuer") or "").strip()
    party_npcs = [n for n in (session.get("party_npcs") or ()) if isinstance(n, Mapping) and n.get("name")]

    contact_score_by_key: Dict[str, Tuple[int, str, str]] = {}
    for c in contacts:
        if not isinstance(c, Mapping):
            continue
        nm = str(c.get("name") or "").strip()
        nid = str(c.get("npc_id") or "").strip() or _slugify(nm)
        if not nm:
            continue
        score = _safe_int(c.get("relationship_score", 0), 0)
        contact_score_by_key[nm.lower()] = (score, nid, nm)
        contact_score_by_key[nid.lower()] = (score, nid, nm)

    if rescuer_name:
        r_low = rescuer_name.lower()
        if r_low in contact_score_by_key:
            _, r_id, r_nm = contact_score_by_key[r_low]
            return r_id, r_nm
        for p in party_npcs:
            if str(p.get("name") or "").strip().lower() == r_low:
                return str(p.get("npc_id") or _slugify(rescuer_name)), rescuer_name

    if party_npcs:
        best_p = max(
            party_npcs,
            key=lambda p: (
                contact_score_by_key.get(str(p.get("name") or "").strip().lower(), (0, "", ""))[0],
                _safe_int(p.get("affinity", p.get("relationship_score", 0)), 0),
            ),
        )
        p_nm = str(best_p.get("name") or "").strip()
        p_id = str(best_p.get("npc_id") or _slugify(p_nm))
        return p_id, p_nm

    if contacts:
        best_c = max(contacts, key=lambda c: _safe_int(c.get("relationship_score", 0), 0))
        c_nm = str(best_c.get("name") or "").strip()
        c_id = str(best_c.get("npc_id") or _slugify(c_nm))
        return c_id, c_nm

    return "", ""


def _resolve_camaraderie_delta(report: Mapping[str, Any]) -> int:
    for enemy in report.get("enemies") or ():
        if not isinstance(enemy, Mapping):
            continue
        tier_low = str(enemy.get("tier") or "").strip().lower()
        tier_rank = _safe_int(enemy.get("tier_rank", 0), 0)
        if tier_low in ("elite", "miniboss", "boss") or tier_rank >= 3:
            return CAMARADERIE_ELITE_BOSS_DELTA
    return CAMARADERIE_STANDARD_DELTA


def handle_social_combat_ended(event: CombatEndedEvent) -> None:
    """Hook 3 subscriber applying Camaraderie, 1-turn composure buffer, and phone-gated check-in DM."""
    report = event.combat_report if isinstance(event.combat_report, dict) else None
    if report is None:
        return

    outcome = str(event.outcome or report.get("outcome") or "").strip().lower()
    if outcome == "ongoing":
        return

    sid = _safe_int(event.session_id, 0)
    persist_db = bool(getattr(event, "persist_db", True))
    sess: Dict[str, Any] = {}
    if sid > 0:
        try:
            loaded = db.get_session(sid)
            if isinstance(loaded, dict):
                sess = loaded
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as err:
            log.warning("social_bridge could not load session %s: %s", sid, err)

    from mechanics.combat.simulation_room import is_session_in_combat_sim

    raw_snap_e = report.get("_combat_enemies_snapshot") or report.get("enemies") or ()
    snap_enemies_s = [e for e in raw_snap_e if isinstance(e, Mapping)]
    if (
        report.get("is_combat_sim")
        or is_session_in_combat_sim(sess)
        or (snap_enemies_s and all(e.get("is_combat_sim_enemy") for e in snap_enemies_s))
    ):
        return

    lang = _session_language(sess)
    scen_key = str(sess.get("scenario") or report.get("scenario") or "fantasy").strip().lower()
    report_id = str(report.get("report_id") or f"cbt_s{sid}_t{_safe_int(event.turn, 0)}")

    # Surface any triggered in-combat bond impacts stored on session bridge state
    bridge_state = _get_session_bridge_state(sess)
    for t_imp in bridge_state.get("triggered_impacts") or ():
        if isinstance(t_imp, dict):
            _append_unique_world_impact(report, dict(t_imp))

    # 1. Post-victory Camaraderie (+1 standard, +2 elite/boss; max 1/encounter; skip spar_end/sim_end)
    if outcome == "victory":
        already_awarded = str(
            sess.get("_camaraderie_awarded_report_id")
            or (sess.get("extra") or {}).get("_camaraderie_awarded_report_id")
            or ""
        )
        party_npcs = [
            p for p in (sess.get("party_npcs") or ())
            if isinstance(p, Mapping)
            and p.get("name")
            and not p.get("is_summon")
            and not p.get("is_autonomous_construct")
            and _safe_int(p.get("hp", p.get("max_hp", 1)), 1) > 0
        ]
        summary_by_name = {
            str(r.get("name") or "").strip().lower(): r
            for r in (report.get("party_summary") or ())
            if isinstance(r, Mapping) and r.get("name")
        }
        cam_delta = _resolve_camaraderie_delta(report)
        if party_npcs and already_awarded != report_id:
            lead_cid = 0
            if persist_db and sid > 0 and event.party_uids:
                try:
                    lead_char = db.get_character(int(event.party_uids[0]), session_id=sid)
                    if isinstance(lead_char, Mapping):
                        lead_cid = _safe_int(lead_char.get("id"), 0)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    lead_cid = 0

            existing_contacts: List[Dict[str, Any]] = []
            if persist_db and sid > 0:
                try:
                    existing_contacts = [
                        dict(c) for c in (db.get_contacts(sid, ensure_scene=False) or ()) if isinstance(c, Mapping)
                    ]
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    existing_contacts = []

            awarded_any = False
            for comp in party_npcs:
                c_name = str(comp.get("name") or "").strip()
                c_low = c_name.lower()
                if summary_by_name and c_low not in summary_by_name:
                    continue
                matched_contact = _match_contact(comp, existing_contacts)
                if isinstance(matched_contact, Mapping) and str(matched_contact.get("npc_id") or "").strip():
                    c_slug = str(matched_contact["npc_id"]).strip()
                else:
                    raw_cid = str(comp.get("npc_id") or comp.get("npc_key") or "").strip()
                    c_slug = str(db.canon_social_npc_id(raw_cid or c_name) or _slugify(raw_cid or c_name))
                if persist_db and sid > 0:
                    try:
                        db.upsert_contact(
                            sid,
                            c_slug,
                            c_name,
                            character_id=lead_cid,
                            delta_score=cam_delta,
                        )
                        awarded_any = True
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception as err:
                        log.warning("Camaraderie upsert failed for %s: %s", c_name, err)
                else:
                    awarded_any = True
                _append_unique_world_impact(
                    report,
                    {
                        "id": f"camaraderie_{_slugify(c_name)}",
                        "source": "social_bridge",
                        "label_key": "combat.impact.camaraderie",
                        "label_fallback": get_combat_bridge_label("impact.camaraderie", lang, amount=cam_delta),
                        "params": {"amount": cam_delta},
                        "actor": c_name,
                        "delta": cam_delta,
                    },
                )
            if persist_db and sid > 0 and awarded_any:
                try:
                    db.update_session(sid, extra={"_camaraderie_awarded_report_id": report_id})
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as err:
                    log.warning("Could not persist camaraderie guard for session %s: %s", sid, err)

    # 2. 1-turn Post-Combat Composure Buffer (suppresses idle/flirt drives on turn + 1)
    if outcome in _TERMINAL_COMPOSURE_OUTCOMES:
        buffer_until = _safe_int(event.turn, 0) + 1
        if persist_db and sid > 0:
            try:
                db.update_session(
                    sid,
                    extra={
                        "post_combat_composure_until_turn": buffer_until,
                        "post_combat_composure_turn": _safe_int(event.turn, 0),
                    },
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as err:
                log.warning("Could not persist composure buffer for session %s: %s", sid, err)
        _append_unique_world_impact(
            report,
            {
                "id": "composure_buffer",
                "source": "social_bridge",
                "label_key": "combat.impact.composure_buffer",
                "label_fallback": get_combat_bridge_label("impact.composure_buffer", lang),
                "until_turn": buffer_until,
            },
        )

    # 3. Deterministic Phone-Gated Hospital Check-In DM on defeat_extracted (zero extra LLM calls)
    if outcome == "defeat_extracted":
        from mechanics.phone.branding import scenario_has_smartphone

        if scenario_has_smartphone(scen_key):
            contacts: List[Dict[str, Any]] = []
            if sid > 0:
                try:
                    contacts = [dict(c) for c in (db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or ()) if isinstance(c, Mapping)]
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    contacts = []
            comp_id, comp_name = _select_checkin_companion(sess, report, contacts)
            if comp_id and comp_name:
                ext = report.get("extraction") if isinstance(report.get("extraction"), Mapping) else {}
                dest_loc = str(ext.get("to_location") or sess.get("current_location") or "triage")
                from mechanics.phone.messaging import send_hospital_checkin_dm

                dm_res = send_hospital_checkin_dm(
                    sid,
                    comp_name,
                    scenario_key=scen_key,
                    location=dest_loc,
                    npc_id=comp_id,
                    language=lang,
                    persist_db=persist_db,
                )
                if dm_res.get("sent") or dm_res.get("dry_run"):
                    _append_unique_world_impact(
                        report,
                        {
                            "id": f"hospital_checkin_dm_{_slugify(comp_name)}",
                            "source": "social_bridge",
                            "label_key": "combat.impact.hospital_checkin_dm",
                            "label_fallback": get_combat_bridge_label("impact.hospital_checkin_dm", lang),
                            "actor": comp_name,
                            "location": dest_loc,
                        },
                    )


def _subscribe_bridge_handler(event_type: type, handler: Callable[..., Any]) -> None:
    existing = bus._handlers.get(event_type, [])
    bus._handlers[event_type] = [
        fn
        for fn in existing
        if not (getattr(fn, "__module__", None) == __name__ and getattr(fn, "__name__", "") == handler.__name__)
    ]
    bus.subscribe(event_type, handler)


def register_social_bridge() -> None:
    """Idempotently register Pack A Hook 1 provider and Hook 3 CombatEndedEvent subscriber."""
    register_context_provider("social_bridge", social_context_provider)
    _subscribe_bridge_handler(CombatEndedEvent, handle_social_combat_ended)


__all__ = [
    "AFFINITY_DEVOTED_THRESHOLD",
    "AFFINITY_TRUSTED_THRESHOLD",
    "CAMARADERIE_ELITE_BOSS_DELTA",
    "CAMARADERIE_STANDARD_DELTA",
    "GUARDIAN_INTERCEPT_DAMAGE_MULT",
    "MORALE_PARLEY_HP_THRESHOLD",
    "SYNERGY_FOLLOWUP_DAMAGE_MULT",
    "TRAIT_AI_GROUPS",
    "compute_morale_parley_bonus",
    "handle_social_combat_ended",
    "register_social_bridge",
    "resolve_companion_affinity",
    "resolve_companion_trait_ai_profile",
    "social_context_provider",
]
