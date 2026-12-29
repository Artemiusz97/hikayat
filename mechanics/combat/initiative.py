"""mechanics/combat/initiative.py

Dynamic Initiative queue scoring, deterministic tie-breaking, action-priority
lookup, and side-effect-free turn-order prediction for Hikayat's combat engine.
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

from .status_effects import extract_status_effect_modifiers, get_status_stat_modifiers
from .types import get_combatant_stat

ACTION_PRIORITY: dict[str, int] = {
    "quick_belt": 100,
    "defend": 80,
    "ambush": 50,
    "quick": 20,
    "vanish": 20,
    "flee": 20,
    "standard": 0,
    "parley": 0,
    "heavy": -25,
    "telegraph_release": -25,
    "surprised": -100,
}

SIDE_RANK: dict[str, int] = {
    "player": 0,
    "ally": 1,
    "enemy": 2,
}

_PREDICT_MIDPOINT_JITTER = 3


def _resolve_combatant_agi(combatant: Mapping[str, Any]) -> int:
    if combatant.get("effective_agi") is not None:
        try:
            return int(combatant["effective_agi"])
        except (TypeError, ValueError):
            pass
    attrs = combatant.get("attrs")
    if isinstance(attrs, Mapping) and attrs.get("agi") is not None:
        try:
            return int(attrs["agi"])
        except (TypeError, ValueError):
            pass
    return int(get_combatant_stat(dict(combatant), "AGI", default=3))


def _resolve_combatant_per(combatant: Mapping[str, Any]) -> int:
    if combatant.get("effective_per") is not None:
        try:
            return int(combatant["effective_per"])
        except (TypeError, ValueError):
            pass
    attrs = combatant.get("attrs")
    if isinstance(attrs, Mapping) and attrs.get("per") is not None:
        try:
            return int(attrs["per"])
        except (TypeError, ValueError):
            pass
    return int(get_combatant_stat(dict(combatant), "PER", default=3))


def _resolve_gear_init_mod(combatant: Mapping[str, Any]) -> int:
    if combatant.get("gear_init_mod") is not None:
        try:
            return int(combatant["gear_init_mod"])
        except (TypeError, ValueError):
            pass
    attrs = combatant.get("attrs")
    if isinstance(attrs, Mapping) and attrs.get("gear_init_mod") is not None:
        try:
            return int(attrs["gear_init_mod"])
        except (TypeError, ValueError):
            pass
    return 0


def _infer_side(combatant: Mapping[str, Any]) -> str:
    explicit = str(combatant.get("side") or "").strip().lower()
    if explicit in SIDE_RANK:
        return explicit
    team = str(combatant.get("team") or "").strip().lower()
    entity_type = str(combatant.get("entity_type") or "").strip().lower()
    if entity_type == "player":
        return "player"
    if entity_type in ("companion", "construct", "summon", "special_agent", "civilian"):
        return "ally"
    if combatant.get("is_enemy") or team == "enemy" or entity_type == "enemy":
        return "enemy"
    if combatant.get("_is_party_npc") or combatant.get("is_summon") or combatant.get("is_autonomous_construct"):
        return "ally"
    if combatant.get("user_id") is not None and int(combatant.get("user_id") or 0) > 0:
        return "player"
    if team == "ally":
        return "ally"
    return "enemy"


def _has_surprised_status(combatant: Mapping[str, Any] | None) -> bool:
    if not isinstance(combatant, Mapping):
        return False
    for eff in combatant.get("status_effects") or ():
        parsed = extract_status_effect_modifiers(eff)
        if "surprised" in parsed["name"]:
            return True
    return False


def get_action_priority(
    action: Optional[Mapping[str, Any]] = None,
    *,
    side: str = "player",
    combatant: Optional[Mapping[str, Any]] = None,
    telegraph_releasing: bool = False,
) -> int:
    """Resolve canonical ACTION_PRIORITY offset for a queued actor action."""
    if isinstance(action, Mapping):
        raw_prio = action.get("action_priority")
        if raw_prio is not None and not isinstance(raw_prio, bool):
            try:
                return int(raw_prio)
            except (TypeError, ValueError):
                pass

    if _has_surprised_status(combatant):
        return ACTION_PRIORITY["surprised"]

    if side == "enemy" and telegraph_releasing:
        return ACTION_PRIORITY["telegraph_release"]

    if isinstance(action, Mapping):
        act_class = str(action.get("action_class") or "").strip().lower()
        if act_class in ACTION_PRIORITY:
            return ACTION_PRIORITY[act_class]
        act_type = str(action.get("action_type") or "").strip().lower()
        if act_type == "quick_belt_item" or action.get("quick_belt_item") or action.get("is_quick_belt"):
            return ACTION_PRIORITY["quick_belt"]

        c_type = str(action.get("choice_type") or "").strip().upper()
        a_cat = str(action.get("action_category") or "").strip().lower()
        tact = str(action.get("combat_tactical_archetype") or "").strip().lower()
        intent_code = str(action.get("intent_code") or "").strip().lower()

        if c_type == "DEFENSIVE_GUARD" or a_cat == "guard":
            return ACTION_PRIORITY["defend"]
        if action.get("is_ambush"):
            return ACTION_PRIORITY["ambush"]
        if c_type == "EVADE_TACTICAL_FLEE" or a_cat == "flee":
            return ACTION_PRIORITY["flee"]
        if c_type == "STEALTH_VANISH" or a_cat == "stealth":
            return ACTION_PRIORITY["vanish"]
        if str(action.get("stance") or "").strip().lower() == "quick":
            return ACTION_PRIORITY["quick"]
        if tact == "combat_parley":
            return ACTION_PRIORITY["parley"]
        if intent_code == "heavy":
            return ACTION_PRIORITY["heavy"]
        spell_id = str(action.get("spell_id") or "").strip()
        if spell_id:
            from mechanics.magic.spells.registry import get_spell
            sp = get_spell(spell_id)
            if isinstance(sp, Mapping) and sp.get("init_priority") is not None:
                try:
                    return int(sp["init_priority"])
                except (TypeError, ValueError):
                    pass

    if side == "enemy" and isinstance(combatant, Mapping):
        if isinstance(combatant.get("telegraphed_overcast"), Mapping) and combatant.get("telegraphed_overcast"):
            return int(combatant["telegraphed_overcast"].get("init_priority", ACTION_PRIORITY["heavy"]) or ACTION_PRIORITY["heavy"])
        if str(combatant.get("intent_code") or "").strip().lower() == "heavy":
            return ACTION_PRIORITY["heavy"]

    return ACTION_PRIORITY["standard"]


def compute_initiative_score(
    combatant: dict[str, Any],
    *,
    action_priority: int = 0,
    status_init_mod: int = 0,
    context_init_mod: int = 0,
    jitter: int = 0,
) -> int:
    """Compute exact Dynamic Initiative score.

    Formula: (AGI * 8) + (PER * 2) + gear_init_mod + action_priority + status_init_mod + context_init_mod + jitter
    """
    agi = _resolve_combatant_agi(combatant)
    per_ = _resolve_combatant_per(combatant)
    gear_init = _resolve_gear_init_mod(combatant)
    return int(
        (agi * 8)
        + (per_ * 2)
        + gear_init
        + int(action_priority)
        + int(status_init_mod)
        + int(context_init_mod)
        + int(jitter)
    )


def sort_turn_queue(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a deterministically sorted copy of initiative queue entries.

    Tie-breaker: (init_score desc, effective_agi desc, side_rank asc [player=0, ally=1, enemy=2], combatant_id asc)
    """
    def _sort_key(entry: Mapping[str, Any]) -> tuple[int, int, int, str]:
        score = int(entry.get("init_score", 0) or 0)
        eff_agi = int(entry.get("effective_agi", 0) or 0)
        raw_side = str(entry.get("side") or "enemy").strip().lower()
        side_rank = int(
            entry["side_rank"]
            if entry.get("side_rank") is not None
            else SIDE_RANK.get(raw_side, 2)
        )
        cid = str(entry.get("combatant_id") if entry.get("combatant_id") is not None else entry.get("id") or entry.get("name") or "")
        return (-score, -eff_agi, side_rank, cid)

    return sorted(list(entries), key=_sort_key)


def predict_initiative_order(
    combatants: list[dict[str, Any]],
    *,
    player_preview_priority: int = 0,
) -> list[dict[str, Any]]:
    """Pure, read-only initiative preview using fixed midpoint jitter=3 and zero RNG mutation."""
    entries: List[Dict[str, Any]] = []
    source_list: Sequence[Mapping[str, Any]] = combatants or ()

    for idx, combatant in enumerate(source_list):
        if not isinstance(combatant, Mapping):
            continue
        if combatant.get("hp") is not None:
            try:
                if int(combatant["hp"]) <= 0:
                    continue
            except (TypeError, ValueError):
                pass

        c_dict = dict(combatant)
        side = _infer_side(c_dict)
        side_rank = SIDE_RANK.get(side, 2)
        cid = str(
            c_dict.get("combatant_id")
            if c_dict.get("combatant_id") is not None
            else (c_dict.get("id") if c_dict.get("id") is not None else (c_dict.get("name") or f"{side}_{idx}"))
        )
        telegraph_releasing = bool(
            side == "enemy" and isinstance(c_dict.get("telegraphed_skill"), Mapping) and c_dict.get("telegraphed_skill")
        )
        if side == "player" and player_preview_priority != 0:
            action_prio = int(player_preview_priority)
        else:
            action_prio = get_action_priority(
                None,
                side=side,
                combatant=c_dict,
                telegraph_releasing=telegraph_releasing,
            )

        if c_dict.get("status_init_mod") is not None:
            status_init_mod = int(c_dict["status_init_mod"])
        else:
            status_init_mod = int(round(get_status_stat_modifiers(c_dict).get("init_flat", 0.0)))

        context_init_mod = int(c_dict.get("context_init_mod", 0) or 0)
        eff_agi = _resolve_combatant_agi(c_dict)
        score = compute_initiative_score(
            c_dict,
            action_priority=action_prio,
            status_init_mod=status_init_mod,
            context_init_mod=context_init_mod,
            jitter=_PREDICT_MIDPOINT_JITTER,
        )
        entries.append(
            {
                "combatant_id": cid,
                "name": str(c_dict.get("name") or cid),
                "side": side,
                "side_rank": side_rank,
                "init_score": score,
                "effective_agi": eff_agi,
                "action_priority": action_prio,
                "status_init_mod": status_init_mod,
                "context_init_mod": context_init_mod,
                "jitter": _PREDICT_MIDPOINT_JITTER,
            }
        )

    return sort_turn_queue(entries)


__all__ = [
    "ACTION_PRIORITY",
    "SIDE_RANK",
    "compute_initiative_score",
    "get_action_priority",
    "predict_initiative_order",
    "sort_turn_queue",
]
