"""mechanics/combat/precompute.py

Unified Tactical Combat Round orchestrator (Phases 1-3): initializes
session combatants/ledgers, delegates Phase 1 (Player), Phase 2 (Allies),
and Phase 3 (Enemies), aggregates rewards/summons/telemetry, and builds
the zero-stat-leakage LLM narrative directive.
"""
from __future__ import annotations

import copy
import json
import logging
import random
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

import db
from content import scenario_data
from mechanics.combat.attributes import compute_actor_effective_caps
from mechanics.combat.awakened_resonance import (
    ensure_autonomous_construct,
    init_enemy_stability_profile,
    tick_enemy_breach_recovery,
)
from mechanics.combat.damage import apply_damage_to_combatant
from mechanics.combat.enemies import build_companion_stat_sheet, build_enemy_stat_sheet
from mechanics.stealth import clear_all_combat_vanished
from content.scenario_data import is_mechanic_enabled

from .ally_turn import resolve_ally_combat_phase  # static-check: ignore[unused-import]
from .bridge import CombatContext, emit_combat_event, get_scenario_adapter
from .enemy_turn import resolve_enemy_combat_phase  # static-check: ignore[unused-import]
from .loadouts import TIER_RANK_TO_ROLE, ensure_combatant_loadout, reset_combatant_cooldowns
from .player_turn import resolve_player_combat_phase  # static-check: ignore[unused-import]
from .report import (
    build_combat_report,
    is_auto_non_lethal_scenario,
    resolve_scenario_extraction,
    stabilize_downed_companions,
)
from .round_engine import execute_dynamic_round
from .reconcile import (
    _extract_party_user_ids,
    _is_bestiary_eligible_enemy,
    cleanup_anomalous_combat_session_state,
)
from .sparring import resolve_sparring_defeat
from .status_effects import apply_status_effect, clear_combat_statuses
from .targeting import (
    arm_boss_telegraph,  # static-check: ignore[unused-import]
    check_boss_telegraph_interrupt,
    resolve_threat_target,  # static-check: ignore[unused-import]
    update_threat_on_action,
)
from .types import get_combatant_stat
from .vitals_ledger import create_vitals_ledger, record_vitals_event

logger = logging.getLogger(__name__)
_get_entity_stat = get_combatant_stat

_HAZARD_STAT_COL_MAP: Dict[str, str] = {
    "STR": "str_",
    "PER": "per_",
    "END": "end_",
    "CHA": "cha",
    "INT": "int_",
    "AGI": "agi",
    "LUK": "luk",
}


def resolve_combat_seasonal_context(
    session: Any,
    party: Optional[List[Any]] = None,
    *,
    acting_char: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolve seasonal combat modifiers for the active round with site/indoor/stasis awareness."""
    if not isinstance(session, Mapping):
        return {"combat_modifiers": {}, "weather_context": {}}
    sess_id = int(session.get("id") or session.get("session_id") or 0)
    from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

    explicit_weather = session.get("weather") if isinstance(session.get("weather"), Mapping) else None
    sc_ctx = resolve_session_seasonal_mechanics_context(
        sess_id,
        session,
        party=party,
        actor_char=acting_char,
        in_combat=True,
        weather_payload=explicit_weather,
    )
    return {
        "combat_modifiers": dict(sc_ctx.get("combat_modifiers") or {}),
        "weather_context": sc_ctx,
    }


from .formulas import is_combat_target_wet  # static-check: ignore[unused-import]


def _has_active_status_named(actor: Mapping[str, Any], status_name: str) -> bool:
    target = str(status_name or "").strip().lower().replace("_", " ")
    if not target:
        return False
    for raw in actor.get("status_effects") or ():
        s_raw = str(raw.get("name") or "") if isinstance(raw, Mapping) else str(raw or "")
        s_clean = re.sub(r"\s*\[.*?\]", "", s_raw).strip().lower().replace("_", " ")
        if s_clean == target or target in s_clean:
            return True
    return False


def _is_combatant_hazard_immune(actor: Mapping[str, Any], hazard_id: str, status_risk: str) -> bool:
    """Exempt combatants already afflicted or naturally immune to the active weather hazard."""
    if _has_active_status_named(actor, status_risk):
        return True

    h_low = str(hazard_id or "").strip().lower()
    st_low = str(status_risk or "").strip().lower()
    corpus_parts: List[str] = [
        str(actor.get("name") or ""),
        str(actor.get("archetype") or ""),
        str(actor.get("race") or ""),
        str(actor.get("species") or ""),
        str(actor.get("role") or ""),
        str(actor.get("primary_element") or ""),
        str(actor.get("element") or ""),
    ]
    for list_k in ("tags", "resistances", "immunities", "affixes"):
        val = actor.get(list_k)
        if isinstance(val, (list, tuple, set)):
            corpus_parts.extend(str(x) for x in val if x)
        elif isinstance(val, str) and val:
            corpus_parts.append(val)
    corpus = " ".join(corpus_parts).lower()

    if any(tok in corpus for tok in ("hazmat", "power armor", "powered armor", "vacuum_sealed", "rad_sealed", "sealed")):
        if st_low in ("radiation_sickness", "corrosive_burn", "smog_irritation", "emp_static", "dread_chill"):
            return True
    if any(tok in corpus for tok in ("construct", "mech", "robot", "android", "synth", "automaton", "golem")):
        if st_low in ("radiation_sickness", "smog_irritation", "corrosive_burn", "cryo_chill", "marrow_frost", "dread_chill"):
            return True
    if any(tok in corpus for tok in ("frost", "ice", "snow", "cryo", "winter", "blizzard", "yuki", "glacial")):
        if st_low in ("cryo_chill", "deep_freeze", "marrow_frost") or "frost" in h_low or "blizzard" in h_low or "whiteout" in h_low:
            return True
    if any(tok in corpus for tok in ("fire", "flame", "solar", "ember", "inferno", "magma")):
        if st_low == "radiation_glare" or "solar" in h_low:
            return True
    if any(tok in corpus for tok in ("rad", "mutant", "ghoul", "wasteland", "ooze", "slime", "irradiated")):
        if st_low in ("radiation_sickness", "corrosive_burn") or "rad" in h_low or "acid" in h_low:
            return True
    if any(tok in corpus for tok in ("spirit", "ghost", "wraith", "specter", "undead", "void", "shadow", "dark", "anomalous", "kitsune", "bunian", "abyss")):
        if st_low in ("dread_chill", "marrow_frost") or "blood_mist" in h_low:
            return True
    return False


def _resolve_combatant_readiness_for_hazard(
    actor: Mapping[str, Any],
    ctx: Mapping[str, Any],
    *,
    is_acting_player: bool = False,
) -> Dict[str, Any]:
    w_ctx = ctx.get("seasonal_weather_context") if isinstance(ctx.get("seasonal_weather_context"), Mapping) else {}
    if is_acting_player and isinstance(w_ctx.get("player_readiness"), Mapping) and w_ctx.get("player_readiness"):
        return dict(w_ctx["player_readiness"])
    if isinstance(actor.get("readiness"), Mapping):
        return dict(actor["readiness"])

    from mechanics.world.calendar import inspect_actor_weather_readiness

    sess = ctx.get("session") if isinstance(ctx.get("session"), Mapping) else {}
    uid = int(actor.get("user_id") or 0)
    pre_eq = sess.get("_preloaded_equipment_by_uid") if isinstance(sess.get("_preloaded_equipment_by_uid"), Mapping) else {}
    pre_inv = sess.get("_preloaded_inventory_by_uid") if isinstance(sess.get("_preloaded_inventory_by_uid"), Mapping) else {}
    eq = actor.get("equipped") or actor.get("equipment") or (pre_eq.get(uid) if uid else None) or ()
    inv = actor.get("inventory") or actor.get("inventory_items") or (pre_inv.get(uid) if uid else None) or ()
    phys_state: Optional[Mapping[str, Any]] = actor.get("physical_state") if isinstance(actor.get("physical_state"), Mapping) else None
    if phys_state is None:
        raw_phys = w_ctx.get("physical_state") if isinstance(w_ctx.get("physical_state"), Mapping) else sess.get("physical_state")
        actors_map = raw_phys.get("actors") if isinstance(raw_phys, Mapping) and isinstance(raw_phys.get("actors"), Mapping) else {}
        nm_low = str(actor.get("name") or "").strip().lower()
        for ak, av in actors_map.items():
            if not isinstance(av, Mapping):
                continue
            if str(ak).strip().lower() == nm_low or str(av.get("name") or "").strip().lower() == nm_low:
                phys_state = av
                break
    return inspect_actor_weather_readiness(eq, inv, phys_state)


def _apply_combat_genre_overlay_hazard(
    ctx: Dict[str, Any],
    combat_log: List[str],
    *,
    living_allies: Optional[List[Dict[str, Any]]] = None,
    surviving_enemies: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Evaluate active outdoor genre-overlay weather hazard against all living unprotected outdoor combatants."""
    mods = ctx.get("seasonal_combat_modifiers")
    if not isinstance(mods, Mapping) or not mods.get("is_active"):
        return []
    hazard = mods.get("genre_hazard")
    if not isinstance(hazard, Mapping):
        return []

    acting_char = ctx.get("acting_char_data") if isinstance(ctx.get("acting_char_data"), dict) else None
    sess = ctx.get("session") if isinstance(ctx.get("session"), Mapping) else {}

    combatants: List[Tuple[Dict[str, Any], bool]] = []
    seen_ids: set[int] = set()

    def _add_actor(actor_obj: Any, *, is_acting: bool = False) -> None:
        if not isinstance(actor_obj, dict) or int(actor_obj.get("hp", 0) or 0) <= 0:
            return
        oid = id(actor_obj)
        if oid in seen_ids:
            return
        seen_ids.add(oid)
        combatants.append((actor_obj, is_acting))

    if acting_char is not None:
        _add_actor(acting_char, is_acting=True)
    for p_entry in ctx.get("party") or ():
        p_char = p_entry[0] if isinstance(p_entry, (list, tuple)) and p_entry else p_entry
        if isinstance(p_char, dict):
            _add_actor(p_char, is_acting=(p_char is acting_char))
    for ally_c in (living_allies if living_allies is not None else (ctx.get("active_party_npcs") or ())):
        _add_actor(ally_c, is_acting=False)
    for enemy_c in (surviving_enemies if surviving_enemies is not None else (sess.get("nearby_enemies") or ())):
        _add_actor(enemy_c, is_acting=False)

    if not combatants:
        return []

    req_tag = str(hazard.get("required_protection_tag") or "").strip().lower()
    alt_tags = [str(t).strip().lower() for t in (hazard.get("alt_protection_tags") or ()) if str(t).strip()]
    stat_code = str(hazard.get("check_stat") or "END").strip().upper()
    stat_col = _HAZARD_STAT_COL_MAP.get(stat_code, "end_")
    intensity = str(mods.get("intensity") or "balanced").strip().lower()
    req_dc = 9 if intensity == "harsh" else 7
    status_risk = str(hazard.get("status_risk") or "Exposed").strip() or "Exposed"
    hazard_id = str(hazard.get("id") or "")
    hz_name = str(hazard.get("name") or hazard_id or "Weather Hazard").strip()

    from mechanics.system import skill_check

    victim_names: List[str] = []
    events: List[Dict[str, Any]] = []
    for actor, is_acting in combatants:
        if _is_combatant_hazard_immune(actor, hazard_id, status_risk):
            continue
        a_rd = _resolve_combatant_readiness_for_hazard(actor, ctx, is_acting_player=is_acting)
        prot_lookup = {
            "rad_sealed": bool(a_rd.get("rad_sealed")),
            "rainproof": bool(a_rd.get("rainproof") or a_rd.get("has_umbrella") or a_rd.get("rad_sealed")),
            "winter_insulated": bool(a_rd.get("winter_insulated") or a_rd.get("has_hand_warmer") or a_rd.get("rad_sealed")),
            "breathable": bool(a_rd.get("breathable") or a_rd.get("has_cooling_parasol")),
        }
        if any(prot_lookup.get(tag, False) for tag in (req_tag, *alt_tags) if tag):
            continue

        stat_val = int(actor.get(stat_col) or actor.get(stat_code.lower()) or actor.get(stat_code) or 5)
        luk_val = int(actor.get("luk") or actor.get("LUK") or 5)
        chk = skill_check.resolve_check(stat_val, req_dc, luk_val, is_combat=False)
        if chk.tier in ("success", "crit_success"):
            continue

        act_name = str(
            (ctx.get("acting_char_name") if is_acting else None)
            or actor.get("name")
            or "Combatant"
        )
        apply_status_effect(actor, f"{status_risk} [1 turn]", combat_log=None, source="weather_hazard")
        if act_name not in victim_names:
            victim_names.append(act_name)
        events.append({
            "actor_name": act_name,
            "hazard_id": str(hazard_id or hz_name),
            "hazard_name": hz_name,
            "status_inflicted": status_risk,
            "check_stat": stat_code,
            "tier": chk.tier,
        })

    if victim_names:
        combat_log.append(
            f"⚠️ **{hz_name}** battered **{', '.join(victim_names)}** through unprotected gear ({stat_code} check failed) — suffered **{status_risk}**!"
        )
    return events

COMBAT_SYSTEM_PROMPT = """You are the Game Master in COMBAT ENCOUNTER state.
Active Hostile Enemies are attacking the party!
RULES:
- Every choice in `next_choices` MUST be an immediate, tactical action addressing the CURRENT state of the enemy.
- Do NOT offer passive exploration or room investigation choices while combat is active.
- DYNAMIC CHOICE VARIETY:
  * The 4 choices in `next_choices` MUST change and adapt dynamically every turn based on the enemy's current injuries, posture, and tactical complications narrated in `outcome_narrative` & `next_narrative`.
  * NEVER generate identical choice labels or repeated item actions from previous turns.
  * Offer a diverse mix of tactical approaches across DIFFERENT stats (STR, AGI, END, INT, PER, CHA, LUK):
    - Melee / Weapon Strike (STR/AGI)
    - Ranged / Firearms (PER/AGI)
    - Environmental / Ley-Line / Spell Trap (INT/PER)
    - Weakness Exploit / Anatomical Target (INT/PER)
    - Taunt / Intimidation / Distraction (CHA)
    - Guard / Parry / Brace (END)
    - Tactical Dodge / Flank / Counter (AGI/LUK)
- STRICT IMMERSION RULE (NO NUMBERS / STATS IN NARRATIVE):
  * NEVER write raw mechanical stats, numeric HP values, roll numbers, or damage point numbers inside `outcome_narrative` or `next_narrative`.
  * STRICTLY PROHIBITED in story prose: "75/100 HP", "25 points of force", "loses 9 HP, dropping to 51/60", "INT check success".
  * Describe ALL injuries, damage, and stamina purely through immersive physical & sensory descriptions (e.g., "splintered wooden torso", "heavy crack against her ribs", "staggered but holding firm").
  * All numeric HP changes and resource tracking belong strictly in `character_outcomes` and UI stat panels, NEVER in the story prose!
- ENEMY HEALTH & DEFEAT RULES:
  * Read the DETERMINISTIC COMBAT RESULT directive carefully for the enemy's health status!
  * IF THE ENEMY HAS HP REMAINING (HP > 0): The enemy is STILL ALIVE, STANDING, AND FIGHTING. Describe it as wounded, staggered, or damaged, but STILL ACTIVE and attacking. Do NOT narrate its death, explosion, collapse, or destruction.
  * IF THE DIRECTIVE DECLARES "ENEMY DEFEATED" (HP <= 0): You MUST narrate the enemy's complete collapse, destruction, or death in this turn's narrative.
  * When an enemy is vanquished (HP 0), generate dynamic post-combat exploration choices in `next_choices`.
- NO INVESTIGATION CLUES IN COMBAT: Do NOT generate or discover new investigation clues or story notes during active combat. Focus purely on immediate tactical combat actions.
- Status Effects: `status_effects` for characters/enemies MUST be short 1-3 word tags (e.g., "Bleeding", "Stunned", "Prone", "Poisoned"). NO narrative action phrases. Prune when resolved (max 4).
- If a player check fails, narrate the enemy retaliating with physical or magical HP damage.
- The player characters and enemies are locked in a life-or-death struggle. Make descriptions visceral and high-stakes.
"""

COMBAT_CHOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "outcome_narrative": {"type": "string", "description": "Dynamic, visceral story about the combat outcomes and enemy retaliation."},
        "next_choices": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Specific action text incorporating player's equipped items."},
                    "stat": {"type": "string", "enum": ["STR", "AGI", "END", "INT", "PER", "CHA", "LUK"]},
                    "requirement": {"type": "integer", "description": "Difficulty from 2 to 12"},
                    "choice_type": {
                        "type": "string",
                        "enum": [
                            "MELEE_SLASHING_PIERCING", "MELEE_BLUNT", "RANGED_ATTACK", "MAGIC_ATTACK",
                            "ENVIRONMENTAL_TRAP", "WEAKNESS_EXPLOIT", "DIPLOMACY_TAUNT",
                            "DEFENSIVE_GUARD", "EVADE_TACTICAL_FLEE",
                        ],
                    },
                    "incursion_action": {"type": "string", "description": "Optional deterministic incursion action key when resolving an anomalous breach."},
                },
                "required": ["label", "stat", "requirement", "choice_type"],
            },
            "minItems": 4,
            "maxItems": 7,
            "description": "Provide 4-7 distinct combat choices. Note: Python will replace these with code-driven choices — just output valid choices.",
        },
        "choices": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "stat": {"type": "string"}, "requirement": {"type": "integer"}, "incursion_action": {"type": "string"}},
            },
        },
        "nearby_enemies": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "level": {"type": "integer"}, "hp": {"type": "integer"}, "max_hp": {"type": "integer"}},
            },
        },
        "character_outcomes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"}, "hp_change": {"type": "integer"}, "mp_change": {"type": "integer"},
                    "gold_change": {"type": "integer"}, "items_gained": {"type": "array", "items": {"type": "string"}},
                    "items_lost": {"type": "array", "items": {"type": "string"}}, "status_effects": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "image_prompt": {"type": "string", "description": "Short (1-2 sentence) visual description of the combat scene."},
    },
    "required": ["outcome_narrative", "next_choices"],
}

_TIER_REWARD_SCALING: Dict[int, tuple[int, int]] = {
    1: (40, 15),
    2: (75, 25),
    3: (150, 60),
    4: (260, 120),
    5: (450, 250),
}


def is_in_combat(session: dict) -> bool:
    """Return True ONLY if tactical_combat is allowed for scenario AND hostiles are present."""
    if not session:
        return False
    scen_key = session.get("scenario", "fantasy")
    import game_engine
    has_hostiles = bool(game_engine.get_active_enemies(session))
    return is_mechanic_enabled(scen_key, "tactical_combat") and has_hostiles


def get_combat_prompt_and_schema(session: dict, party: list):
    """Returns specialized prompt & schema for combat turns."""
    return COMBAT_SYSTEM_PROMPT, COMBAT_CHOICE_SCHEMA


def _parse_status_list(char_obj: Dict[str, Any]) -> None:
    se = char_obj.get("status_effects")
    if isinstance(se, str):
        try:
            char_obj["status_effects"] = json.loads(se) if se.strip().startswith("[") else ([se] if se.strip() else [])
        except Exception:
            char_obj["status_effects"] = [se] if se.strip() else []
    elif not isinstance(se, list):
        char_obj["status_effects"] = []


def _sanitize_log_for_narrative(log_lines: List[str]) -> List[str]:
    qualitative_lines: List[str] = []
    def _dmg_sub(m: re.Match[str]) -> str:
        try:
            val = int(m.group(1))
        except Exception:
            val = 15
        if val >= 40:
            return "struck with devastating force"
        if val >= 20:
            return "landed a heavy blow"
        if val >= 10:
            return "landed a solid strike"
        return "landed a glancing hit"

    for line in log_lines:
        s = line
        s = re.sub(r"(?:Dealt \*\*|for \*\*|dealing \*\*)(\d+)(?: explosive| splash)? damage\*\*", _dmg_sub, s, flags=re.IGNORECASE)
        s = re.sub(r"(?:Restored|Healed) \*\*\+?(\d+) HP\*\*", "restored vitality", s, flags=re.IGNORECASE)
        s = re.sub(r"\(\d+/\d+ HP\)", "(weakened)", s, flags=re.IGNORECASE)
        s = re.sub(r"\b\d+\s*HP\b", "vitality", s, flags=re.IGNORECASE)
        s = re.sub(r"\*\*\+\d+ MP\*\*", "restoring mana", s, flags=re.IGNORECASE)
        s = re.sub(r"drained \*\*-\d+ HP\*\*", "drained vitality", s, flags=re.IGNORECASE)
        s = re.sub(r"-\d+ MP", "expending mana", s, flags=re.IGNORECASE)
        s = re.sub(r"\b\d+%\s*(?:damage|reduction|mitigation)?", "substantial force", s, flags=re.IGNORECASE)
        s = re.sub(r"\b\+\d+%\s*[^)]*", "augmented force", s, flags=re.IGNORECASE)
        s = re.sub(r"lost \*\*\d+ gold\*\*", "lost vital supplies", s, flags=re.IGNORECASE)
        s = re.sub(r"\[-?\d+%\s*[^\]]*\]", "", s)
        s = re.sub(r"\[\d+\s*turns?\]", "", s, flags=re.IGNORECASE)
        s = re.sub(r"\*\*(\d+)\*\*", r"\1", s)
        s = re.sub(r"\b\d+\b", "", s)
        qualitative_lines.append(s)
    return qualitative_lines


def _hydrate_friendly_allies(
    session: Any,
    player_chars: List[Dict[str, Any]],
    is_anom_combat: bool,
    sess_id_cbt: int,
    scen_cbt: str,
    lead_lvl_cbt: int,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    friendly_npcs: List[Dict[str, Any]] = []
    seen_ally_names: set[str] = set()
    active_party_npcs: List[Dict[str, Any]] = []

    if isinstance(session, dict):
        raw_p_npcs = session.get("party_npcs")
        if raw_p_npcs is None and sess_id_cbt:
            try:
                raw_p_npcs = db.get_session_party_npcs(sess_id_cbt)
            except Exception:
                raw_p_npcs = []
        active_party_npcs = [dict(p) for p in (raw_p_npcs or []) if isinstance(p, dict)]

    for p_comp in active_party_npcs:
        p_name_c = str(p_comp.get("name") or "").strip()
        if not p_name_c:
            continue
        if is_anom_combat:
            from mechanics.characters.rosters.anomalous_npc_tags import hydrate_anomalous_npc_profile
            prof = hydrate_anomalous_npc_profile(
                p_comp, session_id=sess_id_cbt, scen_key=scen_cbt, player_level=lead_lvl_cbt, is_party_companion=True
            )
            for fk in ("anomalous_npc_tag", "is_special_agent", "agent_tier", "agent_class", "innate_abilities", "weapon_profile", "attribute", "combat_archetype", "ability_medium"):
                if p_comp.get(fk) is None:
                    p_comp[fk] = prof.get(fk)
            if not p_comp.get("stats") or not isinstance(p_comp.get("stats"), dict):
                p_comp["stats"] = prof["stats"]
            cur_max_hp = int(p_comp.get("max_hp") or 0)
            if cur_max_hp < 100 and prof["anomalous_npc_tag"] in ("special_agent", "folklore_villager"):
                p_comp["max_hp"] = prof["max_hp"]
                cur_hp = prof["hp"] if p_comp.get("hp") is None else int(p_comp["hp"])
                p_comp["hp"] = min(prof["max_hp"], max(cur_hp, prof["hp"]))
                p_comp["max_mp"] = prof["max_mp"]
                cur_mp = prof["mp"] if p_comp.get("mp") is None else int(p_comp["mp"])
                p_comp["mp"] = min(prof["max_mp"], max(cur_mp, prof["mp"]))
            else:
                if p_comp.get("max_hp") is None:
                    p_comp["max_hp"] = prof["max_hp"]
                if p_comp.get("hp") is None:
                    p_comp["hp"] = p_comp["max_hp"]
                if prof["anomalous_npc_tag"] == "civilian":
                    p_comp["max_mp"] = 0
                    p_comp["mp"] = 0
                else:
                    if p_comp.get("max_mp") is None:
                        p_comp["max_mp"] = prof["max_mp"]
                    if p_comp.get("mp") is None:
                        p_comp["mp"] = prof["mp"]
        else:
            if not p_comp.get("stats") or not isinstance(p_comp.get("stats"), dict):
                p_comp["stats"] = build_companion_stat_sheet(p_comp.get("level") or 1, p_comp.get("archetype") or "Companion")
            if p_comp.get("max_hp") is None:
                p_comp["max_hp"] = int(p_comp["hp"]) if p_comp.get("hp") is not None else 50
            if p_comp.get("hp") is None:
                p_comp["hp"] = p_comp["max_hp"]
        p_comp["_is_party_npc"] = True
        friendly_npcs.append(p_comp)
        seen_ally_names.add(p_name_c.lower())

    current_npcs = [dict(npc) for npc in (session.get("current_npcs") or []) if isinstance(npc, dict)] if isinstance(session, dict) else []
    for npc in current_npcs:
        n_nm = str(npc.get("name") or "").strip()
        if not n_nm or n_nm.lower() in seen_ally_names:
            continue
        if npc.get("is_summon"):
            if not npc.get("stats") or not isinstance(npc.get("stats"), dict):
                npc["stats"] = build_companion_stat_sheet(npc.get("level") or 1, npc.get("archetype") or "Companion")
            if npc.get("max_hp") is None:
                npc["max_hp"] = int(npc["hp"]) if npc.get("hp") is not None else 50
            if npc.get("hp") is None:
                npc["hp"] = npc["max_hp"]
            if npc.get("level") is None:
                npc["level"] = 1
            friendly_npcs.append(npc)
            seen_ally_names.add(n_nm.lower())
            continue
        if is_anom_combat:
            from mechanics.characters.rosters.anomalous_npc_tags import (
                TAG_CIVILIAN,
                TAG_FOLKLORE_VILLAGER,
                TAG_SPECIAL_AGENT,
                hydrate_anomalous_npc_profile,
                is_civilian_forced_to_fight_as_ally,
            )
            prof_n = hydrate_anomalous_npc_profile(
                npc, session_id=sess_id_cbt, scen_key=scen_cbt, player_level=lead_lvl_cbt, is_party_companion=False
            )
            npc["anomalous_npc_tag"] = prof_n["anomalous_npc_tag"]
            npc["is_special_agent"] = prof_n["is_special_agent"]
            if prof_n["anomalous_npc_tag"] in (TAG_SPECIAL_AGENT, TAG_FOLKLORE_VILLAGER):
                if npc.get("hp") is None:
                    npc["hp"] = prof_n["hp"]
                npc["max_hp"] = prof_n["max_hp"]
                if npc.get("mp") is None:
                    npc["mp"] = prof_n["mp"]
                npc["max_mp"] = prof_n["max_mp"]
                npc["stats"] = npc.get("stats") or prof_n["stats"]
                if npc.get("level") is None:
                    npc["level"] = prof_n.get("level") or 1
                for fk in ("agent_tier", "agent_class", "innate_abilities", "weapon_profile", "attribute", "combat_archetype", "ability_medium"):
                    npc[fk] = prof_n.get(fk)
                if prof_n["anomalous_npc_tag"] == TAG_FOLKLORE_VILLAGER:
                    npc["is_folklore_villager"] = True
                    npc["is_beast_companion"] = bool(prof_n.get("is_beast_companion"))
                    npc["folklore_village"] = prof_n.get("folklore_village")
                friendly_npcs.append(npc)
                seen_ally_names.add(n_nm.lower())
            elif prof_n["anomalous_npc_tag"] == TAG_CIVILIAN:
                if npc.get("hp") is not None or is_civilian_forced_to_fight_as_ally(npc, session):
                    eff_max_hp = int(prof_n["max_hp"])
                    npc["max_hp"] = eff_max_hp
                    npc["hp"] = int(prof_n["hp"]) if npc.get("hp") is None else min(eff_max_hp, int(npc["hp"]))
                    npc["mp"] = 0
                    npc["max_mp"] = 0
                    if npc.get("level") is None:
                        npc["level"] = int(prof_n.get("level") or 1)
                    npc["innate_abilities"] = []
                    npc["stats"] = npc.get("stats") or prof_n["stats"]
                    npc["weapon_profile"] = npc.get("weapon_profile") or prof_n["weapon_profile"]
                    friendly_npcs.append(npc)
                    seen_ally_names.add(n_nm.lower())
        elif npc.get("hp") is not None:
            if not npc.get("stats") or not isinstance(npc.get("stats"), dict):
                npc["stats"] = build_companion_stat_sheet(npc.get("level") or 1, npc.get("archetype") or "Companion")
            if npc.get("max_hp") is None:
                npc["max_hp"] = int(npc["hp"])
            if npc.get("level") is None:
                npc["level"] = 1
            friendly_npcs.append(npc)
            seen_ally_names.add(n_nm.lower())

    dedup_names: set[str] = set()
    living_allies: List[Dict[str, Any]] = []
    for actor in (
        [p for p in player_chars if (p.get("hp") if p.get("hp") is not None else 1) > 0]
        + [c for c in friendly_npcs if (c.get("hp") if c.get("hp") is not None else 1) > 0]
    ):
        k_nm = str(actor.get("name") or "").strip().lower()
        if k_nm and k_nm in dedup_names:
            continue
        if k_nm:
            dedup_names.add(k_nm)
        living_allies.append(actor)
    if not living_allies and player_chars:
        living_allies = [player_chars[0]]

    active_constructs: List[Dict[str, Any]] = []
    if is_anom_combat and isinstance(session, dict):
        for c_unit in [dict(c) for c in (session.get("_active_constructs") or []) if isinstance(c, dict)]:
            c_skey = c_unit.get("summoner_key") or c_unit.get("owner_id") or c_unit.get("name")
            if not any(n.get("is_summon") and (n.get("summoner_key") or n.get("owner_id") or n.get("name")) == c_skey for n in current_npcs):
                current_npcs.append(c_unit)
            if int(c_unit.get("hp", 0) or 0) > 0 and not any(a.get("is_summon") and (a.get("summoner_key") or a.get("owner_id") or a.get("name")) == c_skey for a in living_allies):
                living_allies.append(c_unit)
            active_constructs.append(c_unit)
        for p_ch in player_chars:
            if str(p_ch.get("ability_medium") or "").strip().lower() == "autonomous_construct":
                owner_key = str(p_ch.get("id") or p_ch.get("name") or "player")
                owner_uid = p_ch.get("user_id") or p_ch.get("id")
                already_tracked = any(
                    isinstance(c, dict)
                    and c.get("is_summon")
                    and (c.get("summoner_key") == owner_key or (owner_uid is not None and c.get("owner_id") == owner_uid))
                    for c in (current_npcs + living_allies)
                )
                spawned = ensure_autonomous_construct(
                    p_ch, living_allies, force_resummon=(not already_tracked and not session.get("_construct_initialized_this_combat")), current_npcs=current_npcs
                )
                if spawned and spawned not in active_constructs:
                    active_constructs.append(spawned)
        session["_construct_initialized_this_combat"] = True

    return friendly_npcs, active_party_npcs, current_npcs, living_allies, active_constructs


def _sync_combat_entry_bestiary(
    session: Any,
    working_party: List[Any],
    enemies: List[Dict[str, Any]],
    combat_log: List[str],
    *,
    sess_id_cbt: int,
    scen_cbt: str,
    turn_count_cbt: int,
    persist_db: bool,
) -> None:
    """Batch-record `sighted` entries and apply current-session-only `Mastered` Round-1 weakness perks."""
    if sess_id_cbt <= 0 or not enemies:
        return
    from .simulation_room import is_session_in_combat_sim

    if is_session_in_combat_sim(session):
        return

    from mechanics.enemies.catalog import get_species, resolve_enemy_genre_family

    genre_family = resolve_enemy_genre_family(scen_cbt)
    eligible = [e for e in enemies if _is_bestiary_eligible_enemy(e, genre_family=genre_family)]
    if not eligible:
        return

    sighted_tier_by_sp: Dict[str, int] = {}
    mastery_species_needed: set[str] = set()
    for e in eligible:
        sp_id = str(e.get("species_id") or "").strip()
        if persist_db and not e.get("_bestiary_sighted_recorded"):
            t_rank = max(1, int(e.get("tier_rank") or 1))
            sighted_tier_by_sp[sp_id] = max(sighted_tier_by_sp.get(sp_id, 1), t_rank)
        if not e.get("_bestiary_mastery_checked"):
            mastery_species_needed.add(sp_id)

    if not sighted_tier_by_sp and not mastery_species_needed:
        return

    user_ids = _extract_party_user_ids(session if isinstance(session, Mapping) else None, working_party)
    turn_arg = turn_count_cbt if turn_count_cbt > 0 else None
    mastery_by_sp: Dict[str, bool] = {}

    def _run_bestiary_io(active_conn: Any) -> None:
        for sp_id in mastery_species_needed:
            mastery_by_sp[sp_id] = bool(
                db.session_has_bestiary_mastery(sess_id_cbt, sp_id, conn=active_conn)
            )
        for sp_id, max_tier in sighted_tier_by_sp.items():
            db.record_bestiary_progress(
                sess_id_cbt,
                user_ids,
                sp_id,
                genre_family=genre_family,
                stage="sighted",
                tier_rank=max_tier,
                turn_number=turn_arg,
                conn=active_conn,
            )

    try:
        if sighted_tier_by_sp:
            with db.UnitOfWork() as uow_conn:
                _run_bestiary_io(uow_conn)
        else:
            with db.ReadUnitOfWork() as read_conn:
                _run_bestiary_io(read_conn)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as exc:
        logger.warning("Bestiary combat-entry sync skipped for session %s: %s", sess_id_cbt, exc)
        return

    sp_cache: Dict[str, Optional[Dict[str, Any]]] = {}
    for e in eligible:
        sp_id = str(e.get("species_id") or "").strip()
        if sp_id in sighted_tier_by_sp:
            e["_bestiary_sighted_recorded"] = True
        if sp_id in mastery_by_sp:
            e["_bestiary_mastery_checked"] = True
            if mastery_by_sp[sp_id]:
                e["_bestiary_mastery_perk"] = True
                if not e.get("_bestiary_mastery_logged"):
                    e["_bestiary_mastery_logged"] = True
                    if sp_id not in sp_cache:
                        sp_cache[sp_id] = get_species(sp_id)
                    sp_entry = sp_cache[sp_id] or {}
                    weak_candidates = [
                        str(w).strip().lower()
                        for w in (e.get("weaknesses") or ())
                        if str(w).strip()
                    ]
                    if not weak_candidates:
                        cc = sp_entry.get("combat_chassis") if isinstance(sp_entry.get("combat_chassis"), Mapping) else {}
                        weak_candidates = [
                            str(w).strip().lower()
                            for w in (cc.get("canonical_weaknesses") or ())
                            if str(w).strip()
                        ]
                    existing_rev = list(e.get("revealed_weaknesses") or ())
                    rev_low = {str(w).strip().lower() for w in existing_rev if str(w).strip()}
                    newly_revealed = next((w for w in weak_candidates if w not in rev_low), None)
                    if newly_revealed:
                        existing_rev.append(newly_revealed)
                        e["revealed_weaknesses"] = list(dict.fromkeys(existing_rev))
                    sp_label = str(sp_entry.get("display_name") or e.get("species_label") or e.get("name") or sp_id).strip()
                    if newly_revealed:
                        combat_log.append(f"📖 Bestiary Mastery: Recognized {sp_label} vulnerability ({newly_revealed})!")
                    else:
                        combat_log.append(f"📖 Bestiary Mastery: Recognized {sp_label} vulnerability!")
            else:
                e["_bestiary_mastery_perk"] = False


def precompute_combat_turn(session: dict, party: list, actions: list, *, persist_db: bool = True) -> dict:
    """Executes the Unified 3-Phase Tactical Combat Round before LLM narration."""
    has_hostiles = session.get("nearby_enemies", [])
    if not has_hostiles:
        return {}

    scen_cbt = str(session.get("scenario") or "fantasy") if isinstance(session, dict) else "fantasy"
    from mechanics.enemies.ai import apply_leader_death_morale_cascade
    from mechanics.enemies.npc_bridge import adapt_hostile_npc_for_combat
    from mechanics.enemies.taxonomy import hydrate_legacy_enemy

    enemies: List[Dict[str, Any]] = []
    for raw_m in has_hostiles:
        m = dict(raw_m) if isinstance(raw_m, Mapping) else {}
        is_hostile_npc = bool(
            (m.get("adapt_from_npc") or m.get("npc_id") or m.get("is_npc"))
            and not m.get("is_promoted_from_npc")
            and not m.get("combat_loadout")
            and not m.get("species_id")
        )
        if is_hostile_npc:
            prev_hp = m.get("hp")
            prev_max_hp = m.get("max_hp")
            m = adapt_hostile_npc_for_combat(m, scen_cbt)
            if prev_max_hp is not None:
                m["max_hp"] = prev_max_hp
            if prev_hp is not None:
                m["hp"] = prev_hp
        elif not m.get("species_id") or not m.get("role_id") or not m.get("combat_loadout"):
            m = hydrate_legacy_enemy(m, scen_cbt)
        if not m.get("stats") or not isinstance(m.get("stats"), dict):
            role_t = TIER_RANK_TO_ROLE.get(int(m.get("tier_rank", 2) or 2), "standard")
            m["stats"] = build_enemy_stat_sheet(m.get("level") or 1, m.get("archetype") or "Brute", role_tier=role_t)
        if m.get("max_hp") is None:
            m["max_hp"] = 100
        if m.get("hp") is None:
            m["hp"] = m["max_hp"]
        if not m.get("combat_loadout"):
            ensure_combatant_loadout(m, scenario_key=scen_cbt)
        enemies.append(m)

    known_npc_names = {
        str(x.get("name") or "").strip().lower()
        for x in ((session.get("party_npcs") or []) + (session.get("current_npcs") or []))
        if isinstance(x, dict) and x.get("name")
    }
    player_chars: List[Dict[str, Any]] = []
    working_party: List[Any] = []
    live_to_working: Dict[int, Dict[str, Any]] = {}
    for idx_p, p in enumerate(party):
        is_seq = isinstance(p, (tuple, list))
        char_obj = p[0] if is_seq else p
        if not isinstance(char_obj, dict):
            working_party.append(p)
            continue
        nm_low = str(char_obj.get("name") or "").strip().lower()
        is_companion_entry = (
            idx_p > 0
            and char_obj.get("user_id") is None
            and (nm_low in known_npc_names or str(char_obj.get("id") or "").startswith("npc:") or char_obj.get("_is_party_npc"))
        )
        working_char = copy.deepcopy(char_obj)
        _parse_status_list(working_char)
        live_to_working[id(char_obj)] = working_char
        if is_seq:
            working_party.append((working_char, *p[1:]))
        else:
            working_party.append(working_char)
        if not is_companion_entry:
            player_chars.append(working_char)

    working_actions: List[Any] = []
    action_pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for raw_act in (actions or []):
        if isinstance(raw_act, dict) and id(raw_act.get("char")) in live_to_working:
            act_copy = dict(raw_act)
            act_copy["char"] = live_to_working[id(raw_act["char"])]
            working_actions.append(act_copy)
            action_pairs.append((raw_act, act_copy))
        else:
            working_actions.append(raw_act)

    acting_char_data = player_chars[0] if player_chars else {}
    acting_char_name = acting_char_data.get("name", "Hero")
    player_luk_val = acting_char_data.get("luk", 5)

    is_anom_combat = bool(isinstance(session, dict) and scenario_data.is_anomalous_incursions_scenario(scen_cbt))
    sess_id_cbt = int(session.get("id") or 0) if isinstance(session, dict) else 0
    lead_lvl_cbt = int(acting_char_data.get("level", 1) or 1)
    if is_anom_combat:
        for _em in enemies:
            init_enemy_stability_profile(_em)

    threat_ledger: Dict[str, Any] = session.setdefault("combat_threat_ledger", {})
    if not isinstance(threat_ledger, dict):
        threat_ledger = {}
        session["combat_threat_ledger"] = threat_ledger
    threat_matrix: Dict[str, Dict[str, float]] = threat_ledger.setdefault("threat_matrix", {})
    sticky_taunts: Dict[str, Dict[str, Any]] = threat_ledger.setdefault("sticky_taunts", {})

    boss_telegraph_state: Dict[str, Any] = session.setdefault("combat_boss_telegraph", {})
    if not isinstance(boss_telegraph_state, dict):
        boss_telegraph_state = {}
        session["combat_boss_telegraph"] = boss_telegraph_state

    turn_count_cbt = int(
        session.get("_target_turn")
        or session.get("combat_turn")
        or session.get("turn_count")
        or 0
    )
    _raw_cbt_round = session.get("combat_round") if isinstance(session, dict) else None
    try:
        combat_round = max(1, int(_raw_cbt_round)) if _raw_cbt_round is not None else 1
    except (TypeError, ValueError):
        combat_round = 1

    friendly_npcs, active_party_npcs, current_npcs, living_allies, active_constructs = _hydrate_friendly_allies(
        session, player_chars, is_anom_combat, sess_id_cbt, scen_cbt, lead_lvl_cbt
    )

    slain_civilians: List[Dict[str, Any]] = []
    combat_log: List[str] = []
    _sync_combat_entry_bestiary(
        session,
        working_party,
        enemies,
        combat_log,
        sess_id_cbt=sess_id_cbt,
        scen_cbt=scen_cbt,
        turn_count_cbt=turn_count_cbt,
        persist_db=persist_db,
    )
    if isinstance(session, dict):
        session["_pre_combat_enemies"] = [dict(e) for e in enemies if isinstance(e, dict)]

    player_damage_by_name = {p.get("name", "Hero"): 0 for p in player_chars}
    player_heal_by_name = {p.get("name", "Hero"): 0 for p in player_chars}
    player_mp_change_by_name = {p.get("name", "Hero"): 0 for p in player_chars}
    companion_damage_by_name = {c.get("name", "Companion"): 0 for c in friendly_npcs}
    companion_actions: List[Dict[str, Any]] = []
    enemy_damage_by_name = {m.get("name", "Enemy"): 0 for m in enemies}
    attackers_against_player: List[str] = []
    dead_enemies: List[str] = []
    dead_enemy_dicts: List[Dict[str, Any]] = []
    yielded_enemies: List[str] = []
    yielded_enemy_dicts: List[Dict[str, Any]] = []
    fled_enemies: List[str] = []
    fled_enemy_dicts: List[Dict[str, Any]] = []
    surrendered_enemies: List[str] = []
    surrendered_enemy_dicts: List[Dict[str, Any]] = []
    items_consumed_this_turn: List[str] = []

    is_non_lethal_active = bool(
        is_auto_non_lethal_scenario(scen_cbt)
        or (isinstance(session, dict) and session.get("non_lethal_mode"))
        or any(isinstance(a, dict) and a.get("is_non_lethal") for a in (actions or []))
    )
    companion_start_hp_by_name = {
        str(c.get("name") or "Companion"): max(0, int(c.get("hp") if c.get("hp") is not None else (c.get("max_hp") or 20)))
        for c in active_party_npcs
        if isinstance(c, dict)
    }
    initial_from_node_id = str(session.get("current_node_id") or "").strip() if isinstance(session, dict) else ""
    initial_from_location = str(session.get("current_location") or "").strip() if isinstance(session, dict) else ""
    initial_previous_node_id = str(session.get("previous_node_id") or "").strip() if isinstance(session, dict) else ""
    initial_day = int(session.get("current_day") or 1) if isinstance(session, dict) else 1
    initial_minute = (
        int(session.get("current_minute"))
        if isinstance(session, dict) and session.get("current_minute") is not None
        else 0
    )
    if sess_id_cbt > 0 and isinstance(session, dict) and session.get("current_minute") is None:
        try:
            initial_day, initial_minute, _ = db.get_session_time(sess_id_cbt)
        except Exception:
            pass
    initial_enemies_snapshot = [dict(m) for m in enemies if isinstance(m, dict)]
    initial_was_provoked = bool(session.get("was_provoked")) if isinstance(session, dict) else False
    initial_is_self_defense = bool(session.get("is_self_defense")) if isinstance(session, dict) else False
    all_enemies_sparring = bool(enemies) and all(bool(m.get("sparring")) for m in enemies)
    from mechanics.world.folklore.folklore_mechanics import get_enemy_tether_state, try_resolve_zero_hp_tether
    round_ctx_ref: Dict[str, Any] = {}

    def _register_kill(m: Dict[str, Any]) -> None:
        if m.get("hp", 0) <= 0 and m["name"] not in dead_enemies and m["name"] not in yielded_enemies and m["name"] not in fled_enemies:
            if m.get("sparring"):
                yielded_enemies.append(m["name"])
                m["hp"] = 1
                combat_log.append(f"⚔️ **{m['name']}** yields!")
            elif is_non_lethal_active:
                yielded_enemies.append(m["name"])
                ko_copy = dict(m)
                ko_copy["non_lethal_ko"] = True
                yielded_enemy_dicts.append(ko_copy)
                combat_log.append(f"🎯 **{m['name']}** was cleanly subdued and contained!")
            elif m.get("requires_non_lethal_subdue"):
                dead_enemies.append(m["name"])
                dead_enemy_dicts.append(dict(m))
                combat_log.append(f"💀 **{m['name']}** was destroyed by lethal force — specimen lost!")
            else:
                dead_enemies.append(m["name"])
                dead_enemy_dicts.append(dict(m))
                combat_log.append(f"💀 **{m['name']}** was defeated!")
                if int(m.get("tier_rank", 1) or 1) >= 3 and not m.get("_leader_cascade_applied"):
                    m["_leader_cascade_applied"] = True
                    cur_rc = round_ctx_ref.get("ctx")
                    if isinstance(cur_rc, dict):
                        cur_rc["_leader_fallen"] = True
                    for _cm in apply_leader_death_morale_cascade(m, [e for e in enemies if e is not m and int(e.get("hp", 0) or 0) > 0]):
                        combat_log.append(f"😱 {_cm}")
                if "Volatile" in m.get("affixes", []):
                    burst_dmg = max(10, int(m.get("max_hp", 60) * 0.25))
                    target_player = living_allies[0] if living_allies else None
                    if target_player:
                        vol_pre_lethal = None
                        cur_round_ctx = round_ctx_ref.get("ctx")
                        if isinstance(cur_round_ctx, dict) and any(target_player is pc for pc in (cur_round_ctx.get("player_chars") or ())):
                            from .enemy_turn import _build_pre_lethal_callback

                            vol_pre_lethal = _build_pre_lethal_callback(cur_round_ctx)
                        actual_burst = apply_damage_to_combatant(
                            target=target_player,
                            dmg=burst_dmg,
                            attacker=m,
                            combat_log=combat_log,
                            is_anom_combat=is_anom_combat,
                            pre_lethal_hook=vol_pre_lethal,
                        )
                        p_name = target_player.get("name", "Hero")
                        player_damage_by_name[p_name] = player_damage_by_name.get(p_name, 0) + actual_burst
                        combat_log.append(f"💥 **DEATH THROES!** **{m['name']}** violently detonated! Dealt **{actual_burst} explosive damage** to **{p_name}**!")

    def _apply_damage_to_enemy(m: Dict[str, Any], dmg: int, attacker: Any = None) -> int:
        if attacker is None:
            attacker = {"name": acting_char_name, "team": "ally", "entity_type": "player"}
        p_pierce = bool(m.get("_pierce_temp_hp_this_hit"))
        actual_dmg = apply_damage_to_combatant(
            target=m, dmg=dmg, attacker=attacker, combat_log=combat_log, is_anom_combat=is_anom_combat,
            non_lethal_mode=is_non_lethal_active, pierce_temp_hp=p_pierce,
        )
        m_name = m.get("name", "Enemy")
        enemy_damage_by_name[m_name] = enemy_damage_by_name.get(m_name, 0) + actual_dmg

        if actual_dmg > 0:
            atk_id = str(attacker.get("name") or acting_char_name)
            target_eid = str(m.get("id") or m.get("name"))
            all_eids = [str(e.get("id") or e.get("name")) for e in enemies if e.get("hp", 0) > 0]
            update_threat_on_action(
                threat_matrix, atk_id, "attack", [target_eid], all_eids, damage_dealt=actual_dmg, sticky_taunts=sticky_taunts
            )
            if m.get("telegraphed_skill"):
                cur_acc = m["telegraphed_skill"].setdefault("accumulated_interrupt_damage", 0) + actual_dmg
                m["telegraphed_skill"]["accumulated_interrupt_damage"] = cur_acc
                check_boss_telegraph_interrupt(m, cur_acc, boss_telegraph_state, combat_log)

        if m.get("hp", 0) <= 0:
            if is_anom_combat:
                if get_enemy_tether_state(m):
                    teth_res = try_resolve_zero_hp_tether(m)
                    if teth_res.get("outcome") == "reformed":
                        combat_log.append(teth_res["message"])
                        return actual_dmg
                    elif teth_res.get("outcome") == "unsealed_dispersion":
                        m["xp_multiplier"] = round(float(m.get("xp_multiplier", 1.0)) * float(teth_res.get("xp_mult", 0.60)), 2)
                        m["prevent_vault_capture"] = True
                        combat_log.append(teth_res["message"])
            _register_kill(m)
        elif m.get("requires_non_lethal_subdue") or is_non_lethal_active:
            sub_pct = float(m.get("subdue_threshold_pct") or 0.35)
            max_hp = int(m.get("max_hp", 100) or 100)
            if m["hp"] <= max(1, int(max_hp * sub_pct)) and not m.get("_containment_window_logged"):
                m["_containment_window_logged"] = True
                combat_log.append(
                    f"⚡ **{m['name']}** is weakened into the containment window — "
                    f"use **[🛡️ Subdue & Contain]** or **[🗣️ Persuade / Calm]** now before lethal damage kills it!"
                )
        return actual_dmg

    _added_eq_cache_key = False
    if isinstance(session, dict):
        if not isinstance(session.get("_preloaded_equipment_by_uid"), dict):
            session["_preloaded_equipment_by_uid"] = {}
            _added_eq_cache_key = True
        _pre_eq_map = session["_preloaded_equipment_by_uid"]
        for _pc in player_chars:
            if not isinstance(_pc, dict) or not _pc.get("user_id"):
                continue
            try:
                _pc_uid = int(_pc["user_id"])
            except (TypeError, ValueError):
                continue
            if _pc_uid > 0 and _pc_uid not in _pre_eq_map:
                _pre_eq_map[_pc_uid] = db.call_with_supported_kwargs(
                    db.get_equipment,
                    _pc_uid,
                    char=_pc,
                    session_id=sess_id_cbt,
                )

    effective_caps_by_cid: Dict[int, Tuple[int, int]] = {}
    working_start_snapshots: List[Tuple[Dict[str, Any], int, int, int, int]] = []
    used_ledger_ids: set[int] = set()
    pre_eq_lookup = (
        session.get("_preloaded_equipment_by_uid")
        if isinstance(session, dict) and isinstance(session.get("_preloaded_equipment_by_uid"), dict)
        else {}
    )
    for idx_pc, _pc in enumerate(player_chars):
        raw_cid = _pc.get("id")
        if raw_cid is not None:
            try:
                l_cid = int(raw_cid)
            except (TypeError, ValueError):
                l_cid = -(idx_pc + 1)
        elif _pc.get("user_id") is not None:
            try:
                cand_uid = int(_pc["user_id"])
            except (TypeError, ValueError):
                cand_uid = -(idx_pc + 1)
            l_cid = cand_uid if cand_uid not in used_ledger_ids else -(idx_pc + 1)
        else:
            l_cid = -(idx_pc + 1)
        while l_cid in used_ledger_ids:
            l_cid -= 1
        used_ledger_ids.add(l_cid)
        base_max_hp = max(1, int(_pc.get("max_hp") if _pc.get("max_hp") is not None else 100))
        base_max_mp = max(0, int(_pc.get("max_mp") if _pc.get("max_mp") is not None else 50))
        eff_max_hp = base_max_hp
        eff_max_mp = base_max_mp
        eq_list: List[Dict[str, Any]] = []
        if _pc.get("user_id"):
            try:
                pc_eq = pre_eq_lookup.get(int(_pc["user_id"]))
            except (TypeError, ValueError):
                pc_eq = None
            if isinstance(pc_eq, dict) and pc_eq:
                eq_list = [v for v in pc_eq.values() if isinstance(v, dict)]
        if eq_list or _pc.get("status_effects"):
            eff_max_hp, eff_max_mp = compute_actor_effective_caps(
                _pc,
                eq_list,
                scenario=scen_cbt,
                session_id=sess_id_cbt,
            )
        effective_caps_by_cid[l_cid] = (eff_max_hp, eff_max_mp)
        working_start_snapshots.append(
            (
                _pc,
                l_cid,
                max(0, int(_pc.get("hp") if _pc.get("hp") is not None else eff_max_hp)),
                max(0, int(_pc.get("temp_hp") or 0)),
                max(0, int(_pc.get("mp") if _pc.get("mp") is not None else eff_max_mp)),
            )
        )
    vitals_ledger = create_vitals_ledger(player_chars, effective_caps_by_cid=effective_caps_by_cid)

    try:
        seasonal_bundle = resolve_combat_seasonal_context(session, party=working_party, acting_char=acting_char_data)
        seasonal_combat_mods = seasonal_bundle["combat_modifiers"]
        seasonal_weather_ctx = seasonal_bundle["weather_context"]

        ctx: Dict[str, Any] = {
            "session": session, "party": working_party, "actions": working_actions, "enemies": enemies,
            "player_chars": player_chars, "acting_char_data": acting_char_data, "acting_char_name": acting_char_name,
            "player_luk_val": player_luk_val, "is_anom_combat": is_anom_combat, "sess_id_cbt": sess_id_cbt, "scen_cbt": scen_cbt,
            "friendly_npcs": friendly_npcs, "active_party_npcs": active_party_npcs, "current_npcs": current_npcs,
            "living_allies": living_allies, "active_constructs": active_constructs, "slain_civilians": slain_civilians,
            "combat_log": combat_log, "player_damage_by_name": player_damage_by_name,
            "player_heal_by_name": player_heal_by_name, "player_mp_change_by_name": player_mp_change_by_name,
            "companion_damage_by_name": companion_damage_by_name, "companion_actions": companion_actions,
            "enemy_damage_by_name": enemy_damage_by_name, "total_enemy_damage": 0, "total_player_damage": 0,
            "attackers_against_player": attackers_against_player, "dead_enemies": dead_enemies, "dead_enemy_dicts": dead_enemy_dicts,
            "yielded_enemies": yielded_enemies, "yielded_enemy_dicts": yielded_enemy_dicts, "fled_enemies": fled_enemies, "fled_enemy_dicts": fled_enemy_dicts,
            "surrendered_enemies": surrendered_enemies, "surrendered_enemy_dicts": surrendered_enemy_dicts,
            "fled_battle": False, "items_consumed_this_turn": items_consumed_this_turn,
            "is_non_lethal_active": is_non_lethal_active, "threat_ledger": threat_ledger, "threat_matrix": threat_matrix,
            "sticky_taunts": sticky_taunts, "boss_telegraph_state": boss_telegraph_state,
            "turn_count_cbt": turn_count_cbt, "combat_round": combat_round, "apply_damage_to_enemy": _apply_damage_to_enemy, "register_kill": _register_kill,
            "player_status_sync_by_name": {},
            "player_status_replace_names": set(),
            "seasonal_combat_modifiers": seasonal_combat_mods,
            "seasonal_weather_context": seasonal_weather_ctx,
            "seasonal_hazard_events": [],
        }

        ctx["effective_caps_by_cid"] = effective_caps_by_cid
        ctx["effective_caps_by_name"] = {
            str(wp_c.get("name") or "Hero"): effective_caps_by_cid[l_cid]
            for wp_c, l_cid, *_ in working_start_snapshots
            if l_cid in effective_caps_by_cid
        }
        ctx["ledger_id_by_char_obj"] = {id(wp_c): l_cid for wp_c, l_cid, *_ in working_start_snapshots}
        ctx["vitals_ledger"] = vitals_ledger
        ctx["persist_db"] = persist_db
        ctx["_defer_round_end_ledger"] = True
        rng = random.Random()
        ctx["rng"] = rng
        round_ctx_ref["ctx"] = ctx

        execute_dynamic_round(ctx, rng)
        for _raw_act, _act_copy in action_pairs:
            for _k, _v in _act_copy.items():
                if _k != "char" and (_k not in _raw_act or _raw_act[_k] != _v):
                    _raw_act[_k] = _v
    finally:
        if _added_eq_cache_key and isinstance(session, dict):
            session.pop("_preloaded_equipment_by_uid", None)

    current_npcs = ctx["current_npcs"]
    fled_battle = bool(ctx.get("fled_battle"))
    total_enemy_damage = int(ctx.get("total_enemy_damage", 0) or 0)
    total_player_damage = int(ctx.get("total_player_damage", 0) or 0)
    anom_passives = ctx.get("anom_passives") or {}

    active_sworn_courts: set[str] | None = None
    if sess_id_cbt and any(
        isinstance(n, dict) and n.get("is_summon") and n.get("spirit_court")
        for n in (current_npcs or [])
    ):
        from mechanics.magic.spells.spirit_court_perks import get_active_sworn_ally_courts
        active_sworn_courts = set(get_active_sworn_ally_courts(int(sess_id_cbt)))

    surviving_npcs: List[Dict[str, Any]] = []
    for npc in current_npcs:
        if npc.get("is_summon"):
            if (
                npc.get("spirit_court")
                and active_sworn_courts is not None
                and str(npc["spirit_court"]) not in active_sworn_courts
            ):
                combat_log.append(
                    f"⚠️ **{npc['name']}** dissolved as the Sovereign's Sworn Ally pact fell dormant (Spirit Court standing below 90)."
                )
                continue
            npc["summon_duration"] = int(npc.get("summon_duration") if npc.get("summon_duration") is not None else 1) - 1
            npc_hp = int(npc.get("hp") or 0)
            if npc["summon_duration"] <= 0 or npc_hp <= 0:
                if npc["summon_duration"] <= 0 and npc_hp > 0:
                    combat_log.append(f"✨ **{npc['name']}**'s duration expired and dissipated back to its planar realm.")
                continue
        surviving_npcs.append(npc)
    current_npcs = surviving_npcs

    xp_gain = 0
    gold_gain = 0
    surviving_enemies: List[Dict[str, Any]] = []

    def _enemy_tier_rewards(enemy: Dict[str, Any]) -> Tuple[int, int]:
        t_rank = enemy.get("tier_rank")
        if not t_rank:
            t_name = str(enemy.get("tier", "standard")).lower()
            t_rank = 5 if t_name == "boss" else (4 if t_name == "miniboss" else (3 if t_name == "elite" else (1 if t_name == "minion" else 2)))
        return _TIER_REWARD_SCALING.get(t_rank, (75, 25))

    if fled_battle:
        session["nearby_enemies"] = []
    else:
        for m in enemies:
            if m["name"] in yielded_enemies:
                pass
            elif m.get("surrendered") or m["name"] in surrendered_enemies:
                base_xp, _base_gold = _enemy_tier_rewards(m)
                mult = m.get("xp_multiplier", 1.0)
                # Surrender/parley awards 100% XP and 0 corpse gold/loot (deduplicated against fled_enemies).
                xp_gain += int(base_xp * mult)
            elif m["name"] in fled_enemies:
                pass
            elif m.get("is_subdued") and not m.get("requires_non_lethal_subdue"):
                m["non_lethal_ko"] = True
                if m["name"] not in dead_enemies:
                    dead_enemies.append(m["name"])
                    dead_enemy_dicts.append(dict(m))
                base_xp, base_gold = _enemy_tier_rewards(m)
                mult = m.get("xp_multiplier", 1.0)
                xp_gain += int(base_xp * mult)
                if not (m.get("sparring") or all_enemies_sparring):
                    gold_gain += int(base_gold * mult)
            elif m.get("hp", 0) <= 0:
                if is_anom_combat and m["name"] not in dead_enemies:
                    if get_enemy_tether_state(m):
                        teth_res = try_resolve_zero_hp_tether(m)
                        if teth_res.get("outcome") == "reformed":
                            combat_log.append(teth_res["message"])
                            surviving_enemies.append(m)
                            continue
                        elif teth_res.get("outcome") == "unsealed_dispersion":
                            m["xp_multiplier"] = round(float(m.get("xp_multiplier", 1.0)) * float(teth_res.get("xp_mult", 0.60)), 2)
                            m["prevent_vault_capture"] = True
                            combat_log.append(teth_res["message"])
                if m["name"] not in dead_enemies:
                    dead_enemies.append(m["name"])
                    dead_enemy_dicts.append(dict(m))
                if not m.get("requires_non_lethal_subdue"):
                    base_xp, base_gold = _enemy_tier_rewards(m)
                    mult = m.get("xp_multiplier", 1.0)
                    xp_gain += int(base_xp * mult)
                    gold_gain += int(base_gold * mult)
            else:
                surviving_enemies.append(m)

    # Pre-LLM terminal outcome classification (AFTER execute_dynamic_round & pre_lethal_hook / Guardian Intercept)
    from .simulation_room import is_session_in_combat_sim

    in_sim_room = is_session_in_combat_sim(session)
    living_players_post = [
        pc for pc in player_chars if isinstance(pc, dict) and int(pc.get("hp") or 0) > 0
    ]
    living_companions_post = [
        c for c in active_party_npcs if isinstance(c, dict) and int(c.get("hp") or 0) > 0
    ]
    is_solo_party = len(player_chars) <= 1
    all_players_downed = bool(player_chars) and not living_players_post
    solo_downed_with_companion = is_solo_party and all_players_downed and bool(living_companions_post)
    rescuing_companion_name = (
        str(living_companions_post[0].get("name") or "").strip()
        if solo_downed_with_companion
        else ""
    )

    if in_sim_room and (fled_battle or not surviving_enemies or all_players_downed):
        terminal_outcome = "sim_end"
    elif all_enemies_sparring and (fled_battle or not surviving_enemies or all_players_downed):
        terminal_outcome = "spar_end"
    elif all_players_downed:
        terminal_outcome = "defeat_extracted"
    elif fled_battle:
        terminal_outcome = "retreat"
    elif not surviving_enemies and surrendered_enemies and not dead_enemies:
        terminal_outcome = "parley_resolved"
    elif not surviving_enemies:
        terminal_outcome = "victory"
    else:
        terminal_outcome = "ongoing"

    combat_ctx_obj = ctx.get("combat_context")
    if not isinstance(combat_ctx_obj, CombatContext):
        combat_ctx_obj = CombatContext(
            session=session if isinstance(session, dict) else None,
            combatants=list(living_allies),
            enemies=list(enemies),
            scenario_key=scen_cbt,
        )
    scenario_adapter = ctx.get("scenario_adapter") or get_scenario_adapter(scen_cbt)

    extraction_block: Optional[Dict[str, Any]] = None
    retreat_block: Optional[Dict[str, Any]] = None
    staged_pc_ops: Dict[str, Any] = {}
    party_defeated_notice = ""
    recovery_choices: Optional[List[Dict[str, Any]]] = None
    cleared_combat_status_sync = False
    branch_flags: Dict[str, Any] = {}

    # Flush deferred in-round vitals before applying terminal triage/reset overrides.
    atk_label = ", ".join(attackers_against_player) if attackers_against_player else "enemy"
    in_round_snaps = ctx.get("_in_round_player_snapshots") if isinstance(ctx.get("_in_round_player_snapshots"), dict) else {}
    deferred_re_events = list(ctx.get("_round_end_ledger_events") or ())
    for wp_char, l_cid, s_hp, s_thp, s_mp in working_start_snapshots:
        if l_cid not in vitals_ledger:
            continue
        wp_name = str(wp_char.get("name") or "Hero")
        if id(wp_char) in in_round_snaps:
            e_hp, e_thp, e_mp = in_round_snaps[id(wp_char)]
        else:
            e_hp = max(0, int(wp_char.get("hp") if wp_char.get("hp") is not None else s_hp))
            e_thp = max(0, int(wp_char.get("temp_hp") or 0))
            e_mp = max(0, int(wp_char.get("mp") if wp_char.get("mp") is not None else s_mp))
        heal_amt = max(0, int(player_heal_by_name.get(wp_name, 0) or 0))
        dmg_amt = max(0, int(player_damage_by_name.get(wp_name, 0) or 0))
        thp_diff = e_thp - s_thp
        mp_diff = e_mp - s_mp
        if heal_amt > 0:
            record_vitals_event(vitals_ledger, l_cid, kind="heal", hp_delta=heal_amt, actor=wp_name)
        if dmg_amt > 0 or thp_diff < 0:
            record_vitals_event(
                vitals_ledger,
                l_cid,
                kind="damage",
                hp_delta=-dmg_amt if dmg_amt > 0 else 0,
                temp_hp_delta=thp_diff if thp_diff < 0 else 0,
                actor=atk_label,
            )
        if thp_diff > 0:
            record_vitals_event(vitals_ledger, l_cid, kind="temp_hp", temp_hp_delta=e_thp, actor=wp_name)
        if mp_diff != 0:
            record_vitals_event(
                vitals_ledger,
                l_cid,
                kind="mp_refund" if mp_diff > 0 else "mp_cost",
                mp_delta=mp_diff,
                actor=wp_name,
            )
        cur_entry = vitals_ledger[l_cid]
        if cur_entry["end_hp"] != e_hp or cur_entry["end_mp"] != e_mp or cur_entry["end_temp_hp"] != e_thp:
            if e_hp > cur_entry["end_hp"]:
                corr_kind = "heal"
            elif e_hp < cur_entry["end_hp"]:
                corr_kind = "damage"
            elif e_thp != cur_entry["end_temp_hp"]:
                corr_kind = "temp_hp"
            elif e_mp > cur_entry["end_mp"]:
                corr_kind = "mp_refund"
            else:
                corr_kind = "mp_cost"
            corr_thp_delta = 0
            if cur_entry["end_temp_hp"] != e_thp:
                corr_thp_delta = e_thp if e_thp > cur_entry["end_temp_hp"] else (e_thp - cur_entry["end_temp_hp"])
            record_vitals_event(
                vitals_ledger,
                l_cid,
                kind=corr_kind,
                temp_hp_delta=corr_thp_delta,
                override_hp=e_hp if cur_entry["end_hp"] != e_hp else None,
                override_mp=e_mp if cur_entry["end_mp"] != e_mp else None,
                actor=wp_name,
            )

    for re_ev in deferred_re_events:
        cid_ev = re_ev.get("character_id")
        if cid_ev in vitals_ledger:
            record_vitals_event(
                vitals_ledger,
                int(cid_ev),
                kind=str(re_ev.get("kind") or "regen"),
                hp_delta=int(re_ev.get("hp_delta", 0) or 0),
                temp_hp_delta=int(re_ev.get("temp_hp_delta", 0) or 0),
                mp_delta=int(re_ev.get("mp_delta", 0) or 0),
                actor=str(re_ev.get("actor") or ""),
            )

    status_sync_map: Dict[str, List[str]] = dict(ctx.get("player_status_sync_by_name") or {})
    if terminal_outcome == "defeat_extracted":
        extraction_block = resolve_scenario_extraction(
            session,
            working_party,
            adapter=scenario_adapter,
            rescuing_companion_name=rescuing_companion_name,
            combat_ctx=combat_ctx_obj,
            persist_db=False,
        )
        surviving_enemies = []
        xp_gain = 0
        fee_gold = int(extraction_block.get("fee_gold") or 0)
        gold_gain = -fee_gold
        rec_status = str(extraction_block.get("recovery_status") or "Extracted / Recovering")
        ext_branch = str(extraction_block.get("branch") or "standard")
        if ext_branch == "spirit_frontier":
            branch_flags["_spirit_warden_rescued"] = True
            branch_flags["_anomalous_extracted"] = False
            recovery_choices = [
                {"label": "Rest beside the ward-stone brazier and recover your breath", "stat": "END", "requirement": 4, "mp_cost": 0},
                {"label": "Ask Frontier Ward-Captain about Bleedwood threat patterns", "stat": "PER", "requirement": 4, "mp_cost": 0},
                {"label": "Walk back toward the Dusk Confluence River Tea-Pavilion", "stat": "CHA", "requirement": 4, "mp_cost": 0},
            ]
        elif ext_branch == "ephemeral_realm":
            branch_flags["_realm_extracted"] = True
            recovery_choices = [
                {"label": "Catch your breath and inspect your wounds", "stat": "END", "requirement": 4, "mp_cost": 0},
                {"label": "Check your gear and take stock of the extraction point", "stat": "PER", "requirement": 4, "mp_cost": 0},
                {"label": "Regroup with companions before planning your next move", "stat": "CHA", "requirement": 4, "mp_cost": 0},
            ]
        elif ext_branch == "anomalous":
            branch_flags["_anomalous_extracted"] = True
            recovery_choices = [
                {"label": "Check medical telemetry and stabilize your psychic resonance", "stat": "END", "requirement": 4, "mp_cost": 0},
                {"label": "Review field logs and inspect your tactical loadout", "stat": "PER", "requirement": 4, "mp_cost": 0},
                {"label": "Debrief with triage staff before redeploying to the breach", "stat": "CHA", "requirement": 4, "mp_cost": 0},
            ]
        else:
            recovery_choices = [
                {"label": "Rest and recuperate from your injuries", "stat": "END", "requirement": 4, "mp_cost": 0},
                {"label": "Assess your surroundings and check equipment", "stat": "PER", "requirement": 4, "mp_cost": 0},
                {"label": "Consult with companions about what happened", "stat": "CHA", "requirement": 4, "mp_cost": 0},
            ]

        if isinstance(session, dict):
            session["nearby_enemies"] = []
            session["current_location"] = extraction_block["to_location"]
            session["current_node_id"] = extraction_block["to_node_id"]
            session["focal_point"] = ""
            time_delta = int(extraction_block.get("time_skip_minutes") or 0)
            if time_delta > 0:
                staged_pc_ops["rescue_time_delta"] = time_delta
                if sess_id_cbt > 0:
                    c_day, c_min, _c_awake = db.get_session_time(sess_id_cbt)
                    tot_min = int(c_min) + time_delta
                    session["current_day"] = int(c_day) + (tot_min // 1440)
                    session["current_minute"] = tot_min % 1440
            if extraction_block.get("to_node_id") and extraction_block.get("to_location"):
                staged_pc_ops["rescue_node_id"] = str(extraction_block["to_node_id"])
                staged_pc_ops["rescue_location"] = str(extraction_block["to_location"])
                staged_pc_ops["clear_focal_point"] = True
            if extraction_block.get("collapse_realm_id"):
                staged_pc_ops["collapse_realm_id"] = str(extraction_block["collapse_realm_id"])
            staged_res = extraction_block.get("staged_adapter_result")
            if isinstance(staged_res, dict) and isinstance(staged_res.get("collapsed_site"), dict) and staged_res["collapsed_site"].get("staged"):
                staged_pc_ops["collapse_anomalous_site"] = {
                    k: v for k, v in staged_res["collapsed_site"].items() if k != "staged"
                }

        status_effects_by_uid: Dict[int, List[str]] = {}
        cleared_combat_status_sync = True
        for wp_char, l_cid, _s_hp, _s_thp, _s_mp in working_start_snapshots:
            eff_max_hp, eff_max_mp = effective_caps_by_cid.get(
                l_cid,
                (
                    max(1, int(wp_char.get("max_hp") or 30)),
                    max(0, int(wp_char.get("max_mp") or 0)),
                ),
            )
            triage_hp = max(1, eff_max_hp // 2)
            triage_mp = 0 if eff_max_mp <= 0 else max(1, eff_max_mp // 2)
            wp_char["hp"] = triage_hp
            wp_char["mp"] = triage_mp
            clear_combat_statuses(wp_char)
            st_list = [str(s) for s in (wp_char.get("status_effects") or []) if str(s)]
            if not any(rec_status.lower() in s.lower() for s in st_list):
                st_list.append(rec_status)
            wp_char["status_effects"] = st_list
            wp_name = str(wp_char.get("name") or "Hero")
            status_sync_map[wp_name] = list(st_list)
            if wp_char.get("user_id") is not None:
                status_effects_by_uid[int(wp_char["user_id"])] = list(st_list)
            from .bridges.spatial_bridge import (
                _record_triggered_impact as _rec_sp_imp,
                _slugify as _sp_slug,
                apply_combat_garment_and_composure_wear,
            )
            _def_wear = apply_combat_garment_and_composure_wear(
                session,
                wp_char,
                damage_taken=int(player_damage_by_name.get(wp_name, 0) or 0),
                effective_max_hp=eff_max_hp,
                defeat_extracted=True,
                persist_db=False,
            )
            if _def_wear is not None:
                ctx.setdefault("_combat_wear_events", []).append(
                    {
                        "actor": wp_name,
                        "composure": _def_wear["composure"],
                        "garments": dict(_def_wear["garments"]),
                        "damage_taken": int(player_damage_by_name.get(wp_name, 0) or 0),
                        "effective_max_hp": eff_max_hp,
                        "damage_types": [],
                        "defeat_extracted": True,
                    }
                )
                _rec_sp_imp(
                    combat_ctx_obj,
                    session,
                    impact_id=f"garment_wear_{_sp_slug(wp_name)}",
                    label_key="combat.impact.garment_wear",
                    fallback_key="impact.garment_wear",
                    actor=wp_name,
                    extra_fields={"composure": _def_wear["composure"]},
                )
            if l_cid in vitals_ledger:
                record_vitals_event(
                    vitals_ledger,
                    l_cid,
                    kind="triage",
                    override_hp=triage_hp,
                    override_mp=triage_mp,
                    actor=str(extraction_block.get("rescuer") or "Emergency Extraction"),
                )
        if status_effects_by_uid:
            staged_pc_ops["status_effects_by_uid"] = status_effects_by_uid

        for p_comp in active_party_npcs:
            if not isinstance(p_comp, dict):
                continue
            clear_combat_statuses(p_comp)
            c_max = max(1, int(p_comp.get("max_hp") or p_comp.get("hp") or 20))
            p_comp["hp"] = max(1, c_max // 2)
            c_sts = [str(s) for s in (p_comp.get("status_effects") or []) if str(s)]
            if not any(rec_status.lower() in s.lower() for s in c_sts):
                c_sts.append(rec_status)
            p_comp["status_effects"] = c_sts
        if active_party_npcs:
            staged_pc_ops["party_npcs"] = [{k: v for k, v in c.items() if k != "_is_party_npc"} for c in active_party_npcs]

        party_defeated_notice = (
            f"⚠️ **Emergency Extraction!** {extraction_block['rescuer']} pulled you out of "
            f"{extraction_block['from_location']} to **{extraction_block['to_location']}**. "
            "You awaken battered and stabilized."
        )
    elif terminal_outcome == "sim_end":
        surviving_enemies = []
        xp_gain = 0
        gold_gain = 0
        cleared_combat_status_sync = True
        branch_flags["_combat_sim_defeat_reset"] = True
        for wp_char, l_cid, _s_hp, _s_thp, _s_mp in working_start_snapshots:
            eff_max_hp, eff_max_mp = effective_caps_by_cid.get(
                l_cid,
                (
                    max(1, int(wp_char.get("max_hp") or 30)),
                    max(0, int(wp_char.get("max_mp") or 0)),
                ),
            )
            wp_char["hp"] = eff_max_hp
            wp_char["mp"] = eff_max_mp
            wp_char["status_effects"] = []
            status_sync_map[str(wp_char.get("name") or "Hero")] = []
            if l_cid in vitals_ledger:
                record_vitals_event(
                    vitals_ledger,
                    l_cid,
                    kind="triage",
                    override_hp=eff_max_hp,
                    override_mp=eff_max_mp,
                    actor="Simulation Reset",
                )
        for p_comp in active_party_npcs:
            if isinstance(p_comp, dict):
                c_max = max(1, int(p_comp.get("max_hp") or p_comp.get("hp") or 50))
                p_comp["hp"] = c_max
                p_comp["mp"] = max(0, int(p_comp.get("max_mp") or p_comp.get("mp") or 0))
                p_comp["status_effects"] = []
        if isinstance(session, dict):
            session["nearby_enemies"] = []
    elif terminal_outcome == "retreat":
        from .bridges.spatial_bridge import clear_actor_cover, resolve_combat_retreat
        retreat_block = resolve_combat_retreat(
            session,
            initial_from_node_id,
            initial_previous_node_id,
            from_location=initial_from_location,
        )
        if retreat_block.get("lockdown_blocked"):
            surviving_enemies = [m for m in enemies if int(m.get("hp", 0) or 0) > 0]
            fled_battle = False
            terminal_outcome = "ongoing"
            combat_log.append("🔒 Escape is blocked by the area lockdown — clear all hostiles first!")
            if isinstance(session, dict):
                session["nearby_enemies"] = surviving_enemies
        else:
            dest_nid = str(retreat_block.get("to_node_id") or initial_from_node_id)
            dest_loc = str(retreat_block.get("to_location") or initial_from_location)
            cleared_combat_status_sync = True
            for wp_char, _l_cid, _s_hp, _s_thp, _s_mp in working_start_snapshots:
                clear_combat_statuses(wp_char)
                clear_actor_cover(session, wp_char, user_id=wp_char.get("user_id"))
                status_sync_map[str(wp_char.get("name") or "Hero")] = list(wp_char.get("status_effects") or [])
            active_party_npcs = stabilize_downed_companions(active_party_npcs, clear_statuses=True)
            if isinstance(session, dict):
                session["nearby_enemies"] = []
                if dest_nid:
                    session["current_node_id"] = dest_nid
                if dest_loc:
                    session["current_location"] = dest_loc
    elif terminal_outcome in ("victory", "parley_resolved", "spar_end"):
        cleared_combat_status_sync = True
        if terminal_outcome == "spar_end":
            xp_gain = 0
            gold_gain = 0
            surviving_enemies = []
            if isinstance(session, dict):
                session["nearby_enemies"] = []
            for wp_char, l_cid, _s_hp, _s_thp, _s_mp in working_start_snapshots:
                if int(wp_char.get("hp") or 0) <= 0:
                    wp_char["hp"] = 1
                    if l_cid in vitals_ledger:
                        record_vitals_event(vitals_ledger, l_cid, kind="stabilize", override_hp=1, actor="Sparring Halt")
        for wp_char, _l_cid, _s_hp, _s_thp, _s_mp in working_start_snapshots:
            clear_combat_statuses(wp_char)
            status_sync_map[str(wp_char.get("name") or "Hero")] = list(wp_char.get("status_effects") or [])
        active_party_npcs = stabilize_downed_companions(active_party_npcs, clear_statuses=True)
        if terminal_outcome == "parley_resolved":
            gold_gain = 0

    for m in surviving_enemies:
        if m.pop("_primed_intent_this_turn", False):
            continue
        m_anom_tag = str(m.get("anomalous_npc_tag") or "").strip().lower()
        if m_anom_tag == "civilian":
            w_nm = str((m.get("weapon_profile") or {}).get("name") or "weapon")
            m["intent"] = f"Brandishing {w_nm} defensively"
            continue
        if m_anom_tag == "special_agent":
            m["intent"] = random.choice(["Calibrating anomalous resonance", "Preparing a tactical ability", "Lining up a mana-infused strike"])
            continue
        if m.get("tier_rank", 1) >= 3:
            arch = m.get("archetype", "Brute")
            intents = ["Preparing next strike", "Analyzing targets", "Shifting stance"]
            if arch in ("Stalker", "Assassin", "Dark Elf Assassin"):
                intents = ["Preparing to Ambush", "Fading into shadows", "Targeting the weak"]
            elif arch in ("Caster", "Psionic Alien", "Netrunner Spec-Op"):
                intents = ["Channeling a massive spell", "Drawing arcane energy", "Preparing a burst"]
            elif arch in ("Brute", "Heavy Mech", "Heavy Borg"):
                intents = ["Winding up a heavy swing", "Preparing a devastating crush", "Overcharging weapons"]
            elif arch in ("Guardian", "Corrupted Treant"):
                intents = ["Assuming a defensive posture", "Shielding allies", "Preparing a counter"]
            elif arch == "Void Swarm":
                intents = ["Preparing to swarm", "Multiplying rapidly"]
            m["intent"] = random.choice(intents)

    if is_anom_combat:
        for _sm in surviving_enemies:
            if _sm.get("_breached_this_round"):
                _sm.pop("_breached_this_round", None)
            elif _sm.get("is_breached"):
                tick_enemy_breach_recovery(_sm, combat_log)

    if surviving_enemies and not fled_battle and acting_char_data.get("hp", 0) > 0:
        p_attrs_end = ctx.get("player_attrs") or {}
        sig_passives_end = p_attrs_end.get("signature_passives") or {}
        sig_by_res = sig_passives_end.get("turn_regen_by_resource") or {}
        anom_reg_pct = float(anom_passives.get("turn_regen_pct", 0.0) or 0.0) if (is_anom_combat and anom_passives) else 0.0
        hp_reg_pct = min(0.08, anom_reg_pct + float(sig_by_res.get("hp", 0.0) or 0.0))
        mp_reg_pct = min(0.08, anom_reg_pct + float(sig_by_res.get("mp", 0.0) or 0.0))
        if not sig_by_res and anom_reg_pct <= 0.0:
            fallback_reg_pct = min(0.08, float(p_attrs_end.get("turn_regen_pct", 0.0) or 0.0))
            hp_reg_pct = fallback_reg_pct
            mp_reg_pct = fallback_reg_pct
        if hp_reg_pct > 0.0 or mp_reg_pct > 0.0:
            ac_caps = (ctx.get("effective_caps_by_name") or {}).get(acting_char_name)
            ac_max_hp = int(ac_caps[0]) if ac_caps is not None else max(1, int(acting_char_data.get("max_hp", 100) or 100))
            ac_max_mp = int(ac_caps[1]) if ac_caps is not None else max(0, int(acting_char_data.get("max_mp", 50) or 0))
            reg_hp = max(1, int(round(ac_max_hp * hp_reg_pct))) if hp_reg_pct > 0.0 else 0
            reg_mp = max(1, int(round(ac_max_mp * mp_reg_pct))) if (mp_reg_pct > 0.0 and ac_max_mp > 0) else 0
            if reg_hp > 0:
                acting_char_data["hp"] = min(ac_max_hp, acting_char_data.get("hp", 1) + reg_hp)
                player_heal_by_name[acting_char_name] = player_heal_by_name.get(acting_char_name, 0) + reg_hp
            if reg_mp > 0:
                acting_char_data["mp"] = min(ac_max_mp, acting_char_data.get("mp", 0) + reg_mp)
            if is_anom_combat and anom_reg_pct > 0.0:
                combat_log.append(f"✨ **Anomalous Vitality Pulse:** Restored **+{reg_hp} HP** and **+{reg_mp} MP**.")
            elif reg_hp > 0 or reg_mp > 0:
                parts = []
                if reg_hp > 0:
                    parts.append(f"**+{reg_hp} HP**")
                if reg_mp > 0:
                    parts.append(f"**+{reg_mp} MP**")
                combat_log.append(f"✨ **Mythic Regeneration:** Restored {' and '.join(parts)}.")

    if is_anom_combat and surviving_enemies and not fled_battle and anom_passives:
        curse_drain = int(anom_passives.get("cursed_hp_drain_per_turn", 0) or 0)
        if curse_drain > 0 and acting_char_data.get("hp", 0) > 1:
            actual_drain = min(acting_char_data.get("hp", 1) - 1, curse_drain)
            if actual_drain > 0:
                acting_char_data["hp"] -= actual_drain
                player_damage_by_name[acting_char_name] = player_damage_by_name.get(acting_char_name, 0) + actual_drain
                combat_log.append(f"🩸 **Cursed Relic Drain:** Parasitic resonance drained **-{actual_drain} HP**.")

    combat_over = terminal_outcome != "ongoing"
    if not combat_over:
        hz_events = _apply_combat_genre_overlay_hazard(
            ctx,
            combat_log,
            living_allies=living_allies,
            surviving_enemies=surviving_enemies,
        )
        if hz_events:
            ctx["seasonal_hazard_events"].extend(hz_events)
    session["nearby_enemies"] = surviving_enemies
    session["current_npcs"] = current_npcs
    if is_anom_combat and isinstance(session, dict):
        if combat_over:
            cleanup_anomalous_combat_session_state(session)
        else:
            for c_alive in living_allies:
                if isinstance(c_alive, dict) and c_alive.get("is_autonomous_construct") and c_alive not in current_npcs:
                    current_npcs.append(c_alive)
            session["current_npcs"] = current_npcs
            session["_active_constructs"] = [c for c in living_allies if c.get("is_autonomous_construct")]

    if active_party_npcs and isinstance(session, dict):
        persisted_party_npcs = []
        for p_comp in active_party_npcs:
            p_clean = {k: v for k, v in p_comp.items() if k not in ("_is_party_npc", "_stabilized_after_combat")}
            if combat_over:
                p_clean.pop("_used_ultimate_this_combat", None)
                reset_combatant_cooldowns(p_clean)
            persisted_party_npcs.append(p_clean)
        session["party_npcs"] = persisted_party_npcs
        if combat_over:
            for p_raw in working_party:
                p_obj = p_raw[0] if isinstance(p_raw, (tuple, list)) else p_raw
                if isinstance(p_obj, dict) and p_obj not in player_chars:
                    reset_combatant_cooldowns(p_obj)
        if sess_id_cbt and persist_db:
            try:
                db.set_session_party_npcs(sess_id_cbt, persisted_party_npcs)
            except Exception:
                pass

    next_combat_round: Optional[int] = None
    if combat_over and isinstance(session, dict):
        session.pop("combat_round", None)
        session.pop("_social_bridge_state", None)
        session.pop("_spatial_bridge_state", None)
        session.pop("_world_bridge_state", None)
        session.pop("_attribute_apex_state", None)
        clear_all_combat_vanished(session)
    elif isinstance(session, dict):
        next_combat_round = combat_round + 1
        session["combat_round"] = next_combat_round

    enemies_report_rows: List[Dict[str, Any]] = []
    for m in enemies:
        m_name = str(m.get("name") or "Enemy")
        if m_name in dead_enemies:
            e_stat = "defeated"
        elif m_name in yielded_enemies or m_name in surrendered_enemies or m.get("surrendered"):
            e_stat = "yielded"
        elif m_name in fled_enemies:
            e_stat = "fled"
        else:
            e_stat = "active" if terminal_outcome != "victory" else "defeated"
        t_val = str(m.get("tier") or TIER_RANK_TO_ROLE.get(int(m.get("tier_rank") or 2), "standard"))
        enemies_report_rows.append({
            "name": m_name,
            "status": e_stat,
            "tier": t_val,
            "damage_taken": int(enemy_damage_by_name.get(m_name, 0) or 0),
        })

    party_summary_rows: List[Dict[str, Any]] = []
    for wp_char, l_cid, s_hp, _s_thp, _s_mp in working_start_snapshots:
        wp_name = str(wp_char.get("name") or "Hero")
        eff_max_hp = int(effective_caps_by_cid.get(l_cid, (max(1, int(wp_char.get("max_hp") or 100)), 0))[0])
        end_hp_val = int(vitals_ledger[l_cid]["end_hp"]) if l_cid in vitals_ledger else max(0, int(wp_char.get("hp") or 0))
        party_summary_rows.append({
            "name": wp_name,
            "start_hp": int(s_hp),
            "end_hp": end_hp_val,
            "max_hp": eff_max_hp,
            "damage_dealt": int(total_enemy_damage if wp_char is acting_char_data else 0),
            "damage_taken": int(player_damage_by_name.get(wp_name, 0) or 0),
            "healing_done": int(player_heal_by_name.get(wp_name, 0) or 0),
            "downed": bool(wp_name in (ctx.get("player_downed_names") or ()) or terminal_outcome == "defeat_extracted"),
        })
    for p_comp in active_party_npcs:
        if not isinstance(p_comp, dict):
            continue
        c_nm = str(p_comp.get("name") or "Companion")
        c_max = max(1, int(p_comp.get("max_hp") or 20))
        party_summary_rows.append({
            "name": c_nm,
            "start_hp": int(companion_start_hp_by_name.get(c_nm, c_max)),
            "end_hp": max(0, int(p_comp.get("hp") or 0)),
            "max_hp": c_max,
            "damage_dealt": int(companion_damage_by_name.get(c_nm, 0) or 0),
            "damage_taken": 0,
            "healing_done": 0,
            "downed": bool(p_comp.get("_stabilized_after_combat") or int(p_comp.get("hp") or 0) <= 0),
        })

    qualitative_events = _sanitize_log_for_narrative(combat_log)
    round_log_rows: List[Dict[str, Any]] = []
    turn_order = list(ctx.get("round_turn_order") or ())
    for idx_rl, q_line in enumerate(qualitative_events):
        to_entry = turn_order[idx_rl] if idx_rl < len(turn_order) and isinstance(turn_order[idx_rl], dict) else {}
        round_log_rows.append({
            "round": max(1, int(turn_count_cbt or 1)),
            "order": idx_rl + 1,
            "actor": str(to_entry.get("name") or acting_char_name),
            "action": str(to_entry.get("side") or "combat"),
            "target": "",
            "result": terminal_outcome,
            "text": q_line,
        })

    initial_world_impacts: List[Dict[str, Any]] = [
        dict(imp)
        for imp in (combat_ctx_obj.extra.get("triggered_impacts") or ())
        if isinstance(imp, Mapping)
    ]
    combat_report = build_combat_report(
        session_id=sess_id_cbt,
        turn=max(1, int(turn_count_cbt or 1)),
        outcome=terminal_outcome,
        rounds_elapsed=max(1, int(turn_count_cbt or 1)),
        enemies=enemies_report_rows,
        party_summary=party_summary_rows,
        rewards={
            "xp": max(0, int(xp_gain)),
            "gold": max(0, int(gold_gain)),
            "items": [],
            "clues_recovered": [],
            "bounties_progressed": [],
        },
        extraction=extraction_block,
        retreat=retreat_block,
        world_impacts=initial_world_impacts,
        modifiers_applied=combat_ctx_obj.serialized_modifier_chips(),
        round_log=round_log_rows,
    )
    combat_report = scenario_adapter.enrich_combat_report(combat_ctx_obj, combat_report)
    if in_sim_room and isinstance(combat_report, dict):
        combat_report["is_combat_sim"] = True
    if combat_over and not in_sim_room:
        scenario_adapter.on_combat_end(combat_ctx_obj, combat_report)
        from mechanics.narrative.scene.events import CombatEndedEvent
        party_uids_ev = [
            int(pc["user_id"])
            for pc in player_chars
            if isinstance(pc, dict) and pc.get("user_id") is not None
        ]
        _ev_report_pre = dict(combat_report)
        _ev_report_pre["mode"] = "combat_contextual"
        _ev_report_pre["_combat_enemies_snapshot"] = initial_enemies_snapshot
        _ev_report_pre["_combat_non_lethal_ko"] = bool(is_non_lethal_active)
        _ev_report_pre["_combat_was_provoked"] = initial_was_provoked
        _ev_report_pre["_combat_is_self_defense"] = initial_is_self_defense
        _ev_report_pre["_combat_is_face_concealed"] = (
            bool(combat_ctx_obj.extra["is_face_concealed"])
            if "is_face_concealed" in combat_ctx_obj.extra
            else None
        )
        _ev_report_pre["_combat_pre_ext_day"] = int(initial_day)
        _ev_report_pre["_combat_pre_ext_minute"] = int(initial_minute)
        _ev_report_pre["_combat_origin_location"] = initial_from_location
        emit_combat_event(
            CombatEndedEvent(
                session_id=sess_id_cbt,
                turn=max(1, int(turn_count_cbt or 1)),
                outcome=terminal_outcome,
                combat_report=_ev_report_pre,
                location_node_id=initial_from_node_id,
                party_uids=party_uids_ev,
                surviving_witnesses=[],
                persist_db=False,
            )
        )
        if isinstance(_ev_report_pre.get("world_impacts"), list):
            combat_report["world_impacts"] = list(_ev_report_pre["world_impacts"])
        if isinstance(_ev_report_pre.get("extraction"), dict) and isinstance(combat_report.get("extraction"), dict):
            combat_report["extraction"]["medical_excuse_filed"] = bool(
                _ev_report_pre["extraction"].get("medical_excuse_filed")
            )
            combat_report["extraction"]["threat_clock_delta"] = int(
                _ev_report_pre["extraction"].get("threat_clock_delta") or 0
            )

    directive_lines = [
        "### DETERMINISTIC COMBAT ROUND OUTCOME (Follow in Story Narrative):",
        "- Combat Events this turn:\n  " + "\n  ".join(qualitative_events),
        "- STRICT IMMERSION RULE: Describe these tactical actions and physical consequences in prose without mentioning numeric HP numbers, damage digits, or stat math.",
    ]
    if terminal_outcome == "ongoing" and surviving_enemies:
        names = ", ".join(m["name"] for m in surviving_enemies)
        directive_lines.append(f"- Living Enemies: The {names} is/are STILL ALIVE and fighting. Do NOT narrate their defeat.")
        for _se in surviving_enemies:
            _tel = _se.get("telegraphed_skill")
            if isinstance(_tel, dict) and _tel:
                _s_lbl = str(_tel.get("skill_name") or "devastating strike")
                directive_lines.append(
                    f"- Boss Telegraph Windup: {_se['name']} is visibly gathering overwhelming power for {_s_lbl}! "
                    f"Narrate the urgent danger and interrupt opportunity qualitatively (zero raw numbers)."
                )
    elif terminal_outcome == "spar_end" and yielded_enemies:
        directive_lines.append(resolve_sparring_defeat({"name": yielded_enemies[0]}))
    elif terminal_outcome == "victory" and fled_enemies:
        actual_fled = [n for n in fled_enemies if n not in surrendered_enemies]
        if actual_fled:
            directive_lines.append(f"- Enemies Fled: {', '.join(actual_fled)} broke rank and fled the battlefield.")

    if slain_civilians:
        slain_desc = ", ".join(f"{sc['name']} (slain by {sc['killer']})" for sc in slain_civilians)
        directive_lines.append(
            f"- Unawakened Permadeath: {slain_desc} lacked any mana barrier and died permanently in the anomalous assault. "
            f"Narrate their fatal death with grim urban-horror gravity (zero raw HP digits)."
        )

    for wp_char, l_cid, _s_hp, _s_thp, _s_mp in working_start_snapshots:
        if l_cid not in vitals_ledger:
            continue
        f_hp = max(0, int(wp_char.get("hp") if wp_char.get("hp") is not None else _s_hp))
        f_thp = max(0, int(wp_char.get("temp_hp") or 0))
        f_mp = max(0, int(wp_char.get("mp") if wp_char.get("mp") is not None else _s_mp))
        cur_f = vitals_ledger[l_cid]
        if cur_f["end_hp"] != f_hp or cur_f["end_mp"] != f_mp or cur_f["end_temp_hp"] != f_thp:
            corr_thp = 0
            if cur_f["end_temp_hp"] != f_thp:
                corr_thp = f_thp if f_thp > cur_f["end_temp_hp"] else (f_thp - cur_f["end_temp_hp"])
            record_vitals_event(
                vitals_ledger,
                l_cid,
                kind="heal" if f_hp > cur_f["end_hp"] else ("damage" if f_hp < cur_f["end_hp"] else ("temp_hp" if f_thp != cur_f["end_temp_hp"] else ("mp_refund" if f_mp > cur_f["end_mp"] else "mp_cost"))),
                temp_hp_delta=corr_thp,
                override_hp=f_hp if cur_f["end_hp"] != f_hp else None,
                override_mp=f_mp if cur_f["end_mp"] != f_mp else None,
                actor=str(wp_char.get("name") or "Hero"),
            )

    out_pre: Dict[str, Any] = {
        "directive": "\n".join(directive_lines),
        "slain_civilians": slain_civilians,
        "combat_log": combat_log,
        "fled_battle": fled_battle,
        "terminal_outcome": terminal_outcome,
        "combat_report": combat_report,
        "extraction": extraction_block,
        "retreat": retreat_block,
        "non_lethal_enforced": is_non_lethal_active,
        "_pre_resolved_terminal_outcome": combat_over,
        "_combat_origin_node_id": initial_from_node_id,
        "_combat_max_noise_level": int(ctx.get("round_max_noise", 0) or 0),
        "_combat_acoustic_dirty": bool(ctx.get("_combat_acoustic_dirty")),
        "_combat_stealth_state": (
            dict(ctx["_combat_stealth_state"])
            if ctx.get("_combat_acoustic_dirty") and isinstance(ctx.get("_combat_stealth_state"), dict)
            else None
        ),
        "_combat_wear_events": list(ctx.get("_combat_wear_events") or ()),
        "_combat_enemies_snapshot": initial_enemies_snapshot,
        "_combat_non_lethal_ko": bool(is_non_lethal_active),
        "_combat_was_provoked": initial_was_provoked,
        "_combat_is_self_defense": initial_is_self_defense,
        "_combat_is_face_concealed": (
            bool(combat_ctx_obj.extra["is_face_concealed"])
            if "is_face_concealed" in combat_ctx_obj.extra
            else None
        ),
        "_combat_pre_ext_day": int(initial_day),
        "_combat_pre_ext_minute": int(initial_minute),
        "_combat_origin_location": initial_from_location,
        "_combat_round": combat_round,
        "_next_combat_round": next_combat_round,
        "_cleared_combat_status_sync": cleared_combat_status_sync,
        "player_damage_by_name": player_damage_by_name,
        "player_heal_by_name": player_heal_by_name,
        "player_mp_change_by_name": player_mp_change_by_name,
        "player_status_sync_by_name": status_sync_map,
        "_player_status_replace_names": sorted(ctx.get("player_status_replace_names") or ()),
        "companion_damage_by_name": companion_damage_by_name,
        "companion_actions": companion_actions,
        "enemy_damage_by_name": enemy_damage_by_name,
        "items_consumed": items_consumed_this_turn,
        "player_damage_taken": player_damage_by_name.get(acting_char_name, 0),
        "total_player_damage": total_player_damage,
        "xp_gain": xp_gain,
        "gold_gain": gold_gain,
        "dead_enemies": dead_enemies,
        "dead_enemy_dicts": dead_enemy_dicts,
        "dead_monsters": dead_enemies,
        "yielded_enemies": yielded_enemies,
        "yielded_enemy_dicts": yielded_enemy_dicts,
        "yielded_monsters": yielded_enemies,
        "fled_enemies": fled_enemies,
        "fled_enemy_dicts": fled_enemy_dicts,
        "fled_monsters": fled_enemies,
        "surrendered_enemies": surrendered_enemies,
        "surrendered_enemy_dicts": surrendered_enemy_dicts,
        "surrendered_monsters": surrendered_enemies,
        "enemy_damage": total_enemy_damage,
        "monster_damage": total_enemy_damage,
        "surviving_enemies": surviving_enemies,
        "surviving_monsters": surviving_enemies,
        "attackers_against_player": attackers_against_player,
        "acting_char_name": acting_char_name,
        "player_stats": acting_char_data,
        "current_npcs": current_npcs,
        "party_npcs": session.get("party_npcs", []) if isinstance(session, dict) else [],
        "player_resonance_pips": session.get("player_resonance_pips", {}) if isinstance(session, dict) else {},
        "seasonal_combat_modifiers": seasonal_combat_mods,
        "seasonal_hazard_events": ctx.get("seasonal_hazard_events", []),
        "round_turn_order": list(ctx.get("round_turn_order") or []),
        "player_downed_names": list(ctx.get("player_downed_names") or []),
        "_vitals_ledger": vitals_ledger,
        "_combat_vitals_authoritative": True,
    }
    if terminal_outcome == "defeat_extracted":
        out_pre["is_game_over"] = False
    if staged_pc_ops:
        out_pre["_staged_post_combat_ops"] = staged_pc_ops
    if party_defeated_notice:
        out_pre["_party_defeated_notice"] = party_defeated_notice
    if recovery_choices is not None:
        out_pre["_recovery_choices"] = recovery_choices
    out_pre.update(branch_flags)
    return out_pre
