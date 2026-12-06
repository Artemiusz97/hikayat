"""Refractory cooldown resolution and recovery status tags.

Belongs here: in-game clock cooldown checks and status tag formatters.
Does not belong here: excitement step calculation (`engine.py`) or choice blueprint generation (`blueprints.py`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple


def check_and_resolve_refractory_clock(
    session: Dict[str, Any],
    physical_state: Dict[str, Any]
) -> Tuple[bool, Optional[str]]:
    """
    Checks if active refractory cooldown in in-game clock has elapsed.
    Returns (is_recovered_now, toast_message).
    """
    excitement = physical_state.get("excitement", {}) if isinstance(physical_state, dict) else {}
    target_abs = excitement.get("refractory_until_minute") or (physical_state.get("refractory_until_minute") if isinstance(physical_state, dict) else None)
    target_turn = excitement.get("refractory_until_turn") or (physical_state.get("refractory_until_turn") if isinstance(physical_state, dict) else None)
    if not target_abs and not target_turn:
        return False, None

    if excitement.get("cooldown_notified"):
        return False, None

    curr_day = session.get("current_day", 1)
    curr_min = session.get("current_minute", 480)
    current_abs = (curr_day * 1440) + curr_min
    curr_turn = int(session.get("turn_count") or len(session.get("history") or []) or 0)

    is_elapsed = False
    if target_abs and current_abs >= int(target_abs):
        is_elapsed = True
    elif not target_abs and target_turn and curr_turn >= int(target_turn):
        is_elapsed = True

    if is_elapsed:
        excitement["cooldown_notified"] = True
        excitement["refractory_until_minute"] = None
        excitement["refractory_until_turn"] = 0
        excitement["player_in_refractory"] = False
        excitement["refractory_partners"] = {}
        if isinstance(physical_state, dict):
            physical_state["refractory_until_minute"] = None
            physical_state["refractory_until_turn"] = 0
        excitement["premature_finish"] = False
        excitement["partner_demanded"] = False
        excitement["unsatisfied_partner"] = ""
        excitement["unsatisfied_partners"] = []
        if isinstance(physical_state, dict):
            climax_st = physical_state.get("climax_state")
            if isinstance(climax_st, dict):
                climax_st["player_climaxed"] = False
                if not excitement.get("active", False):
                    climax_st["partner_climaxed"] = False
                    if "partner_climaxes" in climax_st and isinstance(climax_st["partner_climaxes"], dict):
                        for k in climax_st["partner_climaxes"]:
                            climax_st["partner_climaxes"][k] = False
            else:
                physical_state["climax_state"] = {"partner_climaxed": False, "player_climaxed": False, "partner_climaxes": {}}
            ic_now = str(physical_state.get("intimate_contact") or "")
            if "player reached climax spent" in ic_now.lower():
                physical_state["intimate_contact"] = re.sub(
                    r"\s*\(player reached climax spent[^\)]*\)",
                    "",
                    ic_now,
                    flags=re.IGNORECASE
                ).strip()
        for a_dict in (excitement.get("actors") or {}).values():
            if isinstance(a_dict, dict):
                if not excitement.get("active", False) or int(a_dict.get("meter", 0) or 0) >= 100 or "spent" in str(a_dict.get("status", "")).lower():
                    a_dict["meter"] = 0
                    a_dict["delta"] = 0
                    a_dict["status"] = "Warming Up"
        toast = "⚡ **Stamina Recovered:** Fully rested and ready for intimacy."
        return True, toast

    return False, None


def is_in_refractory_cooldown(
    session: Dict[str, Any],
    physical_state: Dict[str, Any]
) -> Tuple[bool, int]:
    """
    Returns (is_active, minutes_remaining).
    """
    excitement = physical_state.get("excitement", {}) if isinstance(physical_state, dict) else {}
    target_abs = excitement.get("refractory_until_minute") or (physical_state.get("refractory_until_minute") if isinstance(physical_state, dict) else None)
    if target_abs:
        curr_day = session.get("current_day", 1)
        curr_min = session.get("current_minute", 480)
        current_abs = (curr_day * 1440) + curr_min
        if current_abs < target_abs:
            return True, target_abs - current_abs

    target_turn = excitement.get("refractory_until_turn") or (physical_state.get("refractory_until_turn") if isinstance(physical_state, dict) else None)
    if target_turn:
        curr_turn = int(session.get("turn_count") or len(session.get("history") or []) or 0)
        if curr_turn < int(target_turn):
            return True, max(1, (int(target_turn) - curr_turn) * 10)

    return False, 0


def format_refractory_status_tag(mins_remaining: int) -> str:
    """Formats clock-accurate male refractory recovery status effect."""
    return f"Refractory Recovery [{max(1, int(mins_remaining))} min]"


def format_partner_recovery_status_tag(mins_remaining: int, gender: str = "Female") -> str:
    """Formats clock-accurate partner recovery/satisfied status effect."""
    gen = str(gender or "Female").lower()
    if "male" in gen and "female" not in gen:
        return f"Refractory Recovery [{max(1, int(mins_remaining))} min]"
    return f"Satisfied [{max(1, int(mins_remaining))} min]"
