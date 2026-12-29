from __future__ import annotations
"""
Core Stealth & Infiltration Lifecycle Manager.

Manages per-player stealth stances + shared local room detection meters,
executes covert turn actions and anti-spam distractions, handles spatial
suspicion halving/resets and quiet-turn decay, and synthesizes zero-leakage
truth directives for LLM narration.
"""
from contextlib import nullcontext
from collections.abc import Mapping
import re
from typing import Dict, Any, Optional, List, Sequence, Tuple

import db

from mechanics.stealth.alert_tracker import (
    ALERT_UNAWARE,
    ALERT_DETECTED,
    get_alert_stage,
    accumulate_detection,
    apply_natural_decay,
    apply_spatial_transition_decay,
    apply_distraction,
    get_alert_badge_data,
)
from mechanics.stealth.formulas import (
    _extract_intrinsic_per_from_entity,
    _has_substantive_per_metadata,
    filter_equipped_stealth_items,
    calculate_opposed_stealth_odds,
    resolve_opposed_stealth_check,
    calculate_action_noise,
)

VOLUNTARY_DISENGAGE_REASONS = frozenset({
    "dialogue_init",
    "rest_sleep",
    "manual_disengage",
    "shop_browse",
})

_CIVILIAN_LOCATION_KEYWORDS = (
    "tavern", "inn", "market", "bazaar", "shop", "store", "boutique", "bakery",
    "cafe", "coffee", "plaza", "town square", "village", "residential", "bedroom",
    "living room", "kitchen", "classroom", "hallway", "cafeteria", "library",
    "infirmary", "clinic", "hospital", "guildhall", "lobby", "park", "station",
)

_HOSTILE_RESTRICTED_KEYWORDS = (
    "dungeon", "crypt", "vault", "stronghold", "fortress", "citadel", "lair",
    "den", "bandit", "cult", "syndicate", "armory", "sanctum", "ruins", "sewer",
    "catacomb", "laboratory", "black site", "restricted", "bunker", "incursion",
    "breach",
    "anomaly", "rift", "prison", "cellblock", "watchtower", "barracks",
)
_STEALTH_TRIGGER_KEYWORDS = _HOSTILE_RESTRICTED_KEYWORDS + (
    "staff room", "faculty lounge", "principal", "rooftop", "council archive",
    "chemical storage", "velvet basement", "containment",
    "classified", "after-hours", "curfew", "trespass", "trespassing",
)
_HOSTILE_RESTRICTED_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(
        re.escape(k).replace(r"\ ", r"[\s_-]+").replace(r"\-", r"[\s_-]+")
        for k in _STEALTH_TRIGGER_KEYWORDS
    )
    + r")(?![a-z0-9])",
    re.IGNORECASE,
)


def init_stealth_state(is_hidden: bool = True, user_id: Optional[int] = None) -> Dict[str, Any]:
    """Creates a new canonical stealth_state dictionary."""
    actors: Dict[str, Dict[str, bool]] = {}
    if user_id is not None:
        actors[str(user_id)] = {
            "is_hidden": bool(is_hidden),
            "combat_vanished": False,
        }
    return {
        "is_hidden": bool(is_hidden),
        "alert_level": ALERT_UNAWARE,
        "detection_meter": 0,
        "noise_level": 0,
        "last_alert_cause": None,
        "alert_event": None,
        "unpatrolled_turns": 0,
        "combat_vanished": False,
        "actors": actors,
        "anchor_node_id": None,
        "anchor_facility_id": None,
        "free_distraction_used": False,
        "failed_stealth_lockouts": {},
    }


def _normalize_stealth_state(st: Dict[str, Any]) -> Dict[str, Any]:
    """Ensures all canonical keys exist on an existing or legacy stealth_state dict."""
    st.setdefault("is_hidden", False)
    st["detection_meter"] = max(0, min(100, int(st.get("detection_meter", 0) or 0)))
    st["alert_level"] = st.get("alert_level") or get_alert_stage(st["detection_meter"])
    st.setdefault("noise_level", 0)
    st.setdefault("last_alert_cause", None)
    st.setdefault("alert_event", None)
    st.setdefault("unpatrolled_turns", 0)
    st.setdefault("combat_vanished", False)
    if not isinstance(st.get("actors"), dict):
        st["actors"] = {}
    st.setdefault("anchor_node_id", None)
    st.setdefault("anchor_facility_id", None)
    st.setdefault("free_distraction_used", False)
    if not isinstance(st.get("failed_stealth_lockouts"), dict):
        st["failed_stealth_lockouts"] = {}
    return st


def get_session_stealth_state(session: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Retrieve or initialize the persistent stealth_state from a session."""
    if not isinstance(session, dict):
        return init_stealth_state(False)

    st = session.get("stealth_state")
    if not isinstance(st, dict):
        st = init_stealth_state(False)
        session["stealth_state"] = st
    else:
        _normalize_stealth_state(st)
    return st


def set_session_stealth_state(session: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    """Update and normalize the session's in-memory stealth_state."""
    norm = _normalize_stealth_state(dict(state))
    if isinstance(session, dict):
        session["stealth_state"] = norm
    return norm


def _ensure_actor_entry(st: Dict[str, Any], user_id: int) -> Dict[str, bool]:
    """Gets or initializes a per-player stance entry inside st['actors']."""
    actors = st.setdefault("actors", {})
    uid_key = str(user_id)
    if uid_key not in actors or not isinstance(actors[uid_key], dict):
        if not actors:
            actors[uid_key] = {
                "is_hidden": bool(st.get("is_hidden", False)),
                "combat_vanished": bool(st.get("combat_vanished", False)),
            }
        else:
            actors[uid_key] = {
                "is_hidden": False,
                "combat_vanished": False,
            }
    return actors[uid_key]


def _recompute_top_level_flags(st: Dict[str, Any]) -> None:
    """Keeps top-level summary booleans synced with the actors map when populated."""
    actors = st.get("actors")
    if isinstance(actors, dict) and actors:
        st["is_hidden"] = any(bool(a.get("is_hidden")) for a in actors.values() if isinstance(a, dict))
        st["combat_vanished"] = any(bool(a.get("combat_vanished")) for a in actors.values() if isinstance(a, dict))


def is_actor_hidden(session: Optional[Dict[str, Any]], user_id: Optional[int] = None) -> bool:
    """Returns whether the specific user (or the session in solo mode) is currently in stealth stance."""
    st = get_session_stealth_state(session)
    actors = st.get("actors") or {}
    if user_id is not None and isinstance(actors, dict) and actors:
        uid_key = str(user_id)
        if uid_key in actors and isinstance(actors[uid_key], dict):
            return bool(actors[uid_key].get("is_hidden", False))
        return False
    return bool(st.get("is_hidden", False))


def is_actor_combat_vanished(session: Optional[Dict[str, Any]], user_id: Optional[int] = None) -> bool:
    """Returns whether the specific user (or the session in solo mode) is currently vanished in combat."""
    st = get_session_stealth_state(session)
    actors = st.get("actors") or {}
    if user_id is not None and isinstance(actors, dict) and actors:
        uid_key = str(user_id)
        if uid_key in actors and isinstance(actors[uid_key], dict):
            return bool(actors[uid_key].get("combat_vanished", False))
        return False
    return bool(st.get("combat_vanished", False))


def any_actor_hidden(session: Optional[Dict[str, Any]]) -> bool:
    """Returns True if at least one player in the session is currently in stealth stance."""
    st = get_session_stealth_state(session)
    actors = st.get("actors") or {}
    if isinstance(actors, dict) and actors:
        return any(bool(a.get("is_hidden")) for a in actors.values() if isinstance(a, dict))
    return bool(st.get("is_hidden", False))


def set_actor_combat_vanished(
    session: Dict[str, Any],
    vanished: bool,
    user_id: Optional[int] = None,
    also_set_hidden: Optional[bool] = None,
) -> Dict[str, Any]:
    """Sets or clears combat_vanished scoped to user_id (and syncs top-level summary)."""
    st = get_session_stealth_state(session)
    if user_id is not None:
        entry = _ensure_actor_entry(st, user_id)
        entry["combat_vanished"] = bool(vanished)
        if also_set_hidden is not None:
            entry["is_hidden"] = bool(also_set_hidden)
        elif vanished:
            entry["is_hidden"] = True
        _recompute_top_level_flags(st)
    else:
        st["combat_vanished"] = bool(vanished)
        if also_set_hidden is not None:
            st["is_hidden"] = bool(also_set_hidden)
        elif vanished:
            st["is_hidden"] = True
        for a in (st.get("actors") or {}).values():
            if isinstance(a, dict) and not vanished:
                a["combat_vanished"] = False
    return set_session_stealth_state(session, st)


def clear_all_combat_vanished(session: Dict[str, Any]) -> Dict[str, Any]:
    """Clears combat_vanished across all actors when a combat encounter ends."""
    st = get_session_stealth_state(session)
    st["combat_vanished"] = False
    for a in (st.get("actors") or {}).values():
        if isinstance(a, dict):
            a["combat_vanished"] = False
    return set_session_stealth_state(session, st)


def project_stealth_state_for_user(session: Optional[Dict[str, Any]], user_id: Optional[int] = None) -> Dict[str, Any]:
    """Returns a client-facing copy of stealth_state with is_hidden/combat_vanished projected for user_id."""
    st = dict(get_session_stealth_state(session))
    st["actors"] = {k: dict(v) for k, v in (st.get("actors") or {}).items() if isinstance(v, dict)}
    if user_id is not None and st["actors"]:
        st["is_hidden"] = is_actor_hidden(session, user_id)
        st["combat_vanished"] = is_actor_combat_vanished(session, user_id)
    return st


def toggle_stealth_stance(
    session: Dict[str, Any],
    active: bool,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Toggles the persistent covert stance ON or OFF (scoped per user_id in co-op).
    Clears stale alert causes so normal turns are never poisoned.
    """
    st = get_session_stealth_state(session)
    if user_id is not None:
        entry = _ensure_actor_entry(st, user_id)
        entry["is_hidden"] = bool(active)
        if not active:
            entry["combat_vanished"] = False
        _recompute_top_level_flags(st)
    else:
        st["is_hidden"] = bool(active)
        for a in (st.get("actors") or {}).values():
            if isinstance(a, dict):
                a["is_hidden"] = bool(active)
                if not active:
                    a["combat_vanished"] = False
        if not active:
            st["combat_vanished"] = False

    if not st["is_hidden"]:
        st["unpatrolled_turns"] = 0
    st["last_alert_cause"] = None
    st["alert_event"] = None
    return set_session_stealth_state(session, st)


def break_stealth(
    session: Dict[str, Any],
    reason: str = "detected",
    user_id: Optional[int] = None,
    break_all: bool = False,
) -> Dict[str, Any]:
    """
    Breaks cover immediately.
    - When user_id is provided and break_all is False, only that player's cover breaks,
      preserving covert positioning for hidden co-op teammates.
    - Voluntary disengagements (dialogue_init, rest_sleep) do not set hostile sentry alert_event.
    """
    st = get_session_stealth_state(session)
    reason_str = str(reason or "detected")

    if user_id is not None and not break_all:
        entry = _ensure_actor_entry(st, user_id)
        entry["is_hidden"] = False
        entry["combat_vanished"] = False
        _recompute_top_level_flags(st)
    else:
        st["is_hidden"] = False
        st["combat_vanished"] = False
        for a in (st.get("actors") or {}).values():
            if isinstance(a, dict):
                a["is_hidden"] = False
                a["combat_vanished"] = False

    st["last_alert_cause"] = reason_str
    if reason_str in VOLUNTARY_DISENGAGE_REASONS:
        st["alert_event"] = None
    else:
        st["alert_event"] = reason_str
    return set_session_stealth_state(session, st)


def consume_stealth_turn_transients(session: Dict[str, Any]) -> Dict[str, Any]:
    """
    Clears single-turn transient alert_event / last_alert_cause after turn narration
    is generated so old cover-break directives never bleed into future normal turns.
    """
    st = get_session_stealth_state(session)
    st["alert_event"] = None
    if not st.get("is_hidden"):
        st["last_alert_cause"] = None
        if st.get("detection_meter", 0) >= 100:
            st["detection_meter"] = 0
            st["alert_level"] = ALERT_UNAWARE
            st["free_distraction_used"] = False
    return set_session_stealth_state(session, st)


def apply_stealth_decay_turn(
    session: Dict[str, Any],
    is_waiting_still: bool = False,
) -> Dict[str, Any]:
    """
    Applies natural passive decay over a quiet turn (-10% standard, -15% if waiting/blending still).
    """
    st = get_session_stealth_state(session)
    if not any_actor_hidden(session):
        return st

    turns = int(st.get("unpatrolled_turns", 0) or 0) + 1
    st["unpatrolled_turns"] = turns

    step = 15 if is_waiting_still else 10
    new_meter, new_stage = apply_natural_decay(st.get("detection_meter", 0), quiet_turns=1, per_turn_decay=step)
    st["detection_meter"] = new_meter
    st["alert_level"] = new_stage
    if new_meter == 0:
        st["free_distraction_used"] = False
    return set_session_stealth_state(session, st)


def _resolve_node_facility_key(session_id: Optional[int], node_id: Optional[str], location_str: str = "") -> Tuple[str, str]:
    """Returns (room_or_node_key, facility_or_zone_key) for spatial suspicion transitions."""
    nid = str(node_id or "").strip()
    if session_id and nid:
        try:
            node = db.get_world_node(int(session_id), nid)
            if isinstance(node, dict):
                ntype = str(node.get("node_type") or "").upper()
                parent_id = str(node.get("parent_id") or "").strip()
                if ntype == "ROOM" and parent_id:
                    return nid, parent_id
                return nid, nid
        except Exception:
            pass

    loc = str(location_str or "").strip()
    if loc:
        parts = [p.strip().lower() for p in loc.replace("->", "➔").replace("•", "➔").split("➔") if p.strip()]
        if len(parts) >= 2:
            return parts[-1], "::".join(parts[:2]) if len(parts) >= 3 else parts[0]
        if len(parts) == 1:
            return parts[0], parts[0]
    return nid, nid


def apply_stealth_spatial_transition(
    session: Dict[str, Any],
    prev_node_id: Optional[str] = None,
    new_node_id: Optional[str] = None,
    prev_location: str = "",
    new_location: str = "",
) -> Dict[str, Any]:
    """
    Applies spatial suspicion rules when the party moves:
    - Leaving a facility/zone resets detection_meter to 0%.
    - Moving to an adjacent room inside the same facility halves detection_meter (// 2).
    """
    st = get_session_stealth_state(session)
    sid = session.get("id") if isinstance(session, dict) else None

    old_room, old_fac = _resolve_node_facility_key(sid, prev_node_id or st.get("anchor_node_id"), prev_location)
    new_room, new_fac = _resolve_node_facility_key(sid, new_node_id, new_location)

    if not new_room and not new_fac:
        return st

    st["anchor_node_id"] = new_node_id or new_room
    st["anchor_facility_id"] = new_fac

    if not old_room and not old_fac:
        return set_session_stealth_state(session, st)

    if old_room == new_room and old_fac == new_fac:
        return set_session_stealth_state(session, st)

    same_facility = bool(old_fac and new_fac and old_fac == new_fac)
    new_meter, new_stage = apply_spatial_transition_decay(st.get("detection_meter", 0), same_facility=same_facility)
    st["detection_meter"] = new_meter
    st["alert_level"] = new_stage
    st["free_distraction_used"] = False
    st["unpatrolled_turns"] = 0
    set_session_stealth_state(session, st)

    # Auto-exit stealth when arriving at a safe, open public room where stealth is not warranted
    if isinstance(session, dict) and any_actor_hidden(session):
        probe_sess = dict(session)
        if new_node_id:
            probe_sess["current_node_id"] = new_node_id
        if new_location:
            probe_sess["current_location"] = new_location
        if new_location != prev_location or new_node_id != prev_node_id:
            probe_sess["focal_point"] = ""
        if not is_stealth_context_warranted(probe_sess):
            toggle_stealth_stance(session, False)
            st = get_session_stealth_state(session)
            st["detection_meter"] = 0
            st["alert_level"] = ALERT_UNAWARE
            st["free_distraction_used"] = False
            set_session_stealth_state(session, st)

    return get_session_stealth_state(session)


def _get_session_time_block_tag(session: Optional[Dict[str, Any]]) -> str:
    if not isinstance(session, dict):
        return "1_morning"
    day = int(session.get("current_day", 1) or 1)
    minute = int(session.get("current_minute", 480) or 480)
    try:
        from mechanics.world.presence.schedules import get_time_block_key
        block = str(session.get("time_slot") or get_time_block_key(minute) or "morning")
    except Exception:
        block = str(session.get("time_slot") or "morning")
    return f"{day}_{block}"


def record_failed_stealth_lockout(
    session: Optional[Dict[str, Any]],
    node_id: str = "",
    label: str = "",
) -> None:
    """Records a time-block lockout for a failed stealth/covert action so it cannot be spammed."""
    if not isinstance(session, dict):
        return
    st = get_session_stealth_state(session)
    lockouts = st.setdefault("failed_stealth_lockouts", {})
    tb_tag = _get_session_time_block_tag(session)
    eff_nid = str(node_id or session.get("current_node_id") or "").strip().lower()
    lbl_sig = str(label or "").strip().lower()[:80]
    key = f"{eff_nid or 'loc'}:{tb_tag}"
    lockouts[key] = {
        "node_id": eff_nid,
        "label_sig": lbl_sig,
        "time_block": tb_tag,
    }
    if lbl_sig:
        lockouts[f"lbl:{lbl_sig}:{tb_tag}"] = {
            "node_id": eff_nid,
            "label_sig": lbl_sig,
            "time_block": tb_tag,
        }
    set_session_stealth_state(session, st)
    sid = session.get("id")
    if sid and eff_nid:
        try:
            db.update_world_node_state(int(sid), eff_nid, {"failed_block": tb_tag})
        except Exception:
            pass


def is_stealth_choice_locked_out(
    session: Optional[Dict[str, Any]],
    label: str = "",
    node_id: str = "",
) -> bool:
    """Returns True if the given stealth choice or node is locked out for the current time block."""
    if not isinstance(session, dict):
        return False
    st = get_session_stealth_state(session)
    lockouts = st.get("failed_stealth_lockouts")
    if not isinstance(lockouts, dict) or not lockouts:
        return False
    tb_tag = _get_session_time_block_tag(session)
    eff_nid = str(node_id or session.get("current_node_id") or "").strip().lower()
    lbl_sig = str(label or "").strip().lower()[:80]
    if lbl_sig and f"lbl:{lbl_sig}:{tb_tag}" in lockouts:
        return True
    if eff_nid and f"{eff_nid}:{tb_tag}" in lockouts:
        if not lbl_sig or any(
            k in lbl_sig
            for k in ("sneak", "stealth", "infiltrate", "lockpick", "pick the lock", "slip past", "creep", "shadow step", "careful bypass", "diversion")
        ):
            return True
    return False


def is_stealth_context_warranted(
    session: Optional[Dict[str, Any]],
    node: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Determines whether stealth actions and the manual Stealth/Distract dock buttons
    are contextually warranted in the current scene (Issue 1):
    - Warranted during combat, near living hostiles, or during an active anomaly breach.
    - Warranted inside or at the locked threshold of a `restricted` or `private` area (excluding player's home),
      or during active curfew / after-hours trespassing (`20:00–07:00`).
    - Warranted when an active local quest waypoint explicitly calls for covert/infiltration tactics.
    - Warranted when in an active compromised/intimate physical state in a public/semi-private venue.
    - Never warranted in open daytime school classrooms, hallways, cafeterias, gyms, shops, or the player's own home.
    """
    if not isinstance(session, dict):
        return False
    sid = session.get("id")
    with (db.ReadUnitOfWork() if sid else nullcontext()):
        return _is_stealth_context_warranted_impl(session, node=node)


def _is_stealth_context_warranted_impl(session: Dict[str, Any], node: Optional[Dict[str, Any]] = None) -> bool:

    # 1. Active combat or living hostiles
    try:
        from mechanics.combat import is_in_combat
        if is_in_combat(session):
            return True
    except Exception:
        pass
    enemies = [
        e for e in (session.get("nearby_enemies") or session.get("monsters") or [])
        if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
    ]
    if enemies:
        return True

    sid = session.get("id")
    scen = str(session.get("scenario") or "fantasy").strip().lower()
    curr_loc = str(session.get("current_location") or "").strip()
    curr_nid = str(session.get("current_node_id") or "").strip()
    focal_str = str(session.get("focal_point") or "").strip()
    loc_low = curr_loc.lower()
    focal_low = focal_str.lower()
    combined_loc = f"{loc_low} {focal_low} {curr_nid.lower()}".strip()

    # 2. Active anomaly breach at current location
    if sid and (curr_loc or curr_nid):
        try:
            from mechanics.world.events.anomalous import get_active_incursion_at_location
            inc = get_active_incursion_at_location(int(sid), location_str=curr_loc, node_id=curr_nid)
            if inc and not inc.get("resolved"):
                return True
        except Exception:
            pass

    # 3. Compromised / discreet physical state
    phys = session.get("_physical_state") or session.get("physical_state") or {}
    if isinstance(phys, dict):
        ic = str(phys.get("intimate_contact") or "").strip().lower()
        if ic and ic not in ("none", "false", "0"):
            return True

    # 4. Locked threshold barrier in scene_stage_state or focal_point / current_location
    stage_st = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
    active_barrier = stage_st.get("active_threshold_barrier") if isinstance(stage_st, dict) else None
    if isinstance(active_barrier, dict) and (active_barrier.get("barrier_node_id") or active_barrier.get("label")):
        return True
    if any(
        k in combined_loc
        for k in (
            "outside the locked entrance",
            "locked threshold",
            "restricted threshold",
            "caught trespassing",
            "after-hours trespassing",
        )
    ):
        return True

    # 5. Active local quest waypoint explicitly requiring stealth / infiltration / eavesdropping
    if sid and curr_loc:
        try:
            from mechanics.world.waypoints.core import get_active_local_quest_hooks
            hooks = get_active_local_quest_hooks(int(sid), curr_loc) or []
            covert_quest_kws = (
                "sneak", "infiltrate", "eavesdrop", "steal", "lockpick", "bypass",
                "trespass", "undisclosed", "covert", "heist", "spy", "tail", "smuggle",
            )
            for h in hooks:
                if not isinstance(h, dict):
                    continue
                if str(h.get("blueprint_id") or "").upper() == "HEIST_INFILTRATION":
                    return True
                h_txt = " ".join(
                    str(h.get(k) or "") for k in ("stage_label", "objective", "quest_notes", "title")
                ).lower()
                if any(kw in h_txt for kw in covert_quest_kws):
                    return True
        except Exception:
            pass

    # Player's own home / bedroom is never a stealth zone unless enemies/breaches are present
    from mechanics.world.locations.residences import is_residential_safe_zone
    if is_residential_safe_zone(int(sid or 0), node_id=curr_nid, location_str=curr_loc, session=session):
        return False

    curr_day = int(session.get("current_day", 1) or 1)
    curr_min = int(session.get("current_minute", 480) or 480)
    safe_min = curr_min % 1440

    # 6. Check current node access tier, curfew, and schedule lock
    w_node = node if isinstance(node, dict) else (session.get("current_world_node") if isinstance(session.get("current_world_node"), dict) else None)
    eff_nid = ""
    acc: Optional[Dict[str, Any]] = None
    has_db_node = False
    if sid and (curr_nid or curr_loc):
        try:
            from mechanics.world.locations.access_gate import get_node_effective_access_info
            eff_nid = curr_nid or db.resolve_node_id_from_location(int(sid), curr_loc) or ""
            if eff_nid:
                if is_residential_safe_zone(int(sid or 0), node_id=eff_nid, location_str=curr_loc, session=session):
                    return False
                has_db_node = db.get_world_node(int(sid), eff_nid) is not None
                acc = get_node_effective_access_info(
                    int(sid), eff_nid, current_day=curr_day, current_minute=curr_min, scen_key=scen, session=session
                )
                if (
                    acc.get("access_tier") in ("restricted", "private", "locked")
                    or acc.get("curfew_active")
                    or acc.get("is_trespassing")
                    or acc.get("schedule_locked")
                ):
                    return True
        except Exception:
            pass

    if isinstance(w_node, dict):
        if str(w_node.get("access_tier") or "").lower() in ("restricted", "private", "locked"):
            return True

    # Explicit restricted/hostile/curfew keywords in location string (word-bounded so
    # substrings like "den" in "student"/"garden" or "cult" in "cultural" never misfire)
    if _HOSTILE_RESTRICTED_RE.search(combined_loc):
        return True

    # High School Night Curfew (20:00–07:00) on campus
    try:
        from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
        from mechanics.world.presence.world_schedule import (
            is_abandoned_school_node,
            is_campus_node_or_location,
            is_high_school_setting,
            is_university_node_or_location,
        )
        is_adult_ahs = is_adult_ahs_operative_fail_closed(session, session_id=int(sid or 0), scen_key=scen)
        is_uni = is_university_node_or_location(w_node, location_str=curr_loc, node_id=curr_nid)
        is_abandoned = is_abandoned_school_node(w_node, location_str=curr_loc, node_id=curr_nid)
        breach_open = bool(
            has_db_node
            and isinstance(acc, dict)
            and (
                acc.get("schedule_reason_code") == "after_hours_anomaly_breach"
                or (
                    acc.get("is_unlocked")
                    and not acc.get("curfew_active")
                    and acc.get("status_badge") != "Open"
                )
            )
        )
        if (
            is_high_school_setting(scen)
            and not is_adult_ahs
            and not is_uni
            and not is_abandoned
            and not breach_open
            and (safe_min >= 1200 or safe_min < 420)
        ):
            if is_campus_node_or_location(w_node, location_str=curr_loc, session_id=int(sid or 0), scen_key=scen):
                return True
    except Exception:
        pass

    # In High School, Slice of Life, and Anomalous Incursions, open civilian/campus/agency rooms never warrant stealth
    try:
        from content.scenario_data import is_anomalous_incursions_scenario
        from mechanics.world.presence.world_schedule import is_high_school_setting
        if is_high_school_setting(scen) or "slice_of_life" in scen or is_anomalous_incursions_scenario(scen):
            return False
    except Exception:
        if any(k in scen for k in ("high_school", "highschool", "school", "academy", "slice_of_life", "anomalous", "urban_anomalies")):
            return False

    # Classic dungeon/fantasy/cyberpunk scenarios allow stealth unless in an open civilian/mundane venue
    if any(
        k in combined_loc
        for k in ("homeroom", "classroom", "cafeteria", "swimming pool", "main gymnasium") + _CIVILIAN_LOCATION_KEYWORDS
    ):
        return False
    return True


def is_strict_trespass_or_restricted_stealth_zone(
    session: Optional[Dict[str, Any]],
    action_data: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Returns True when a failed stealth check must immediately escalate to 100% detection,
    evict the player to the nearest open public location, and lock out the failed stealth option
    for the current time block (Issue 11).
    """
    if not isinstance(session, dict):
        return False
    scen = str(session.get("scenario") or "fantasy").strip().lower()
    try:
        from content.scenario_data import is_anomalous_incursions_scenario, is_non_combat_scenario
        from mechanics.world.presence.world_schedule import is_high_school_setting
        if is_high_school_setting(scen) or is_non_combat_scenario(scen) or is_anomalous_incursions_scenario(scen) or "slice_of_life" in scen:
            return True
    except Exception:
        if any(k in scen for k in ("high_school", "highschool", "school", "academy", "slice_of_life", "anomalous")):
            return True

    sid = session.get("id")
    curr_nid = str(session.get("current_node_id") or "").strip()
    curr_loc = str(session.get("current_location") or "").strip()
    act_lbl = str((action_data or {}).get("label") or (action_data or {}).get("custom_action_text") or "").lower()
    target_nid = str((action_data or {}).get("target_node_id") or "").strip()

    if sid:
        try:
            from mechanics.world.locations.access_gate import get_node_effective_access_info
            curr_day = int(session.get("current_day", 1) or 1)
            curr_min = int(session.get("current_minute", 480) or 480)
            for check_nid in (target_nid, curr_nid):
                if check_nid:
                    acc = get_node_effective_access_info(
                        int(sid), check_nid, current_day=curr_day, current_minute=curr_min, scen_key=scen
                    )
                    if (
                        acc.get("access_tier") in ("restricted", "private", "locked")
                        or acc.get("curfew_active")
                        or acc.get("is_trespassing")
                        or acc.get("schedule_locked")
                    ):
                        return True
        except Exception:
            pass

    stage_st_z = session.get("scene_stage_state") if isinstance(session.get("scene_stage_state"), dict) else {}
    active_barrier_z = stage_st_z.get("active_threshold_barrier") if isinstance(stage_st_z, dict) else None
    barrier_lbl_z = str(active_barrier_z.get("label") or "") if isinstance(active_barrier_z, dict) else ""
    combined = f"{curr_loc.lower()} {str(session.get('focal_point') or '').lower()} {barrier_lbl_z.lower()} {act_lbl}"
    if any(
        k in combined
        for k in (
            "restricted", "private", "locked", "curfew", "trespass", "staff room", "faculty",
            "principal", "rooftop", "archive", "chemical", "lockpick", "pick the lock", "sneak in", "break in",
        )
    ):
        return True
    return False


def apply_acoustic_alert_bump(
    session: Dict[str, Any],
    *,
    sound_transmission: str = "open",
    action_noise: int = 25,
    cause: str = "adjacent_acoustic_alert",
) -> Dict[str, Any]:
    """
    Raises stealth suspicion/alert on a loud 1-hop acoustic event without bypassing
    the player's 1-turn tactical response window (`blocked` edges emit zero bump).
    """
    st = get_session_stealth_state(session)
    tx = str(sound_transmission or "blocked").strip().lower()
    if tx == "blocked":
        return st
    bump = 25 if tx == "open" else 15
    cur_meter = int(st.get("detection_meter", 0) or 0)
    new_meter = max(cur_meter, min(85, cur_meter + bump))
    new_stage = get_alert_stage(new_meter)
    st["detection_meter"] = new_meter
    st["alert_level"] = new_stage
    st["noise_level"] = max(int(st.get("noise_level", 0) or 0), int(action_noise or 0))
    st["last_alert_cause"] = cause
    st["alert_event"] = cause
    return set_session_stealth_state(session, st)


def apply_stealth_distraction(session: Dict[str, Any], reduction: int = 30) -> Dict[str, Any]:
    """
    Applies a direct active distraction reduction (e.g. first free pebble throw in a room/cycle).
    """
    st = get_session_stealth_state(session)
    new_meter, new_stage = apply_distraction(st.get("detection_meter", 0), reduction=reduction)
    st["detection_meter"] = new_meter
    st["alert_level"] = new_stage
    st["last_alert_cause"] = "distraction_deployed"
    st["alert_event"] = "distraction_deployed"
    st["free_distraction_used"] = True
    if new_meter == 0:
        st["free_distraction_used"] = False
    return set_session_stealth_state(session, st)


def _resolve_session_stealth_weather(
    session: Optional[Dict[str, Any]],
    *,
    user_id: Optional[int] = None,
    actor_char: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(session, dict):
        return None, None
    sctx = session.get("seasonal_mechanics_context")
    if isinstance(sctx, dict) and isinstance(sctx.get("stealth_modifiers"), dict):
        return dict(sctx["stealth_modifiers"]), str(sctx.get("season") or "spring")
    direct = session.get("seasonal_stealth_modifiers")
    if isinstance(direct, dict):
        cal_raw = session.get("calendar") if isinstance(session.get("calendar"), dict) else {}
        return dict(direct), str(cal_raw.get("season") or "spring")
    try:
        from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

        sid = int(session.get("id") or session.get("session_id") or 0)
        explicit_weather = session.get("weather") if isinstance(session.get("weather"), dict) else None
        sc_ctx = resolve_session_seasonal_mechanics_context(
            sid,
            session,
            user_id=user_id,
            actor_char=actor_char,
            weather_payload=explicit_weather,
        )
        return dict(sc_ctx.get("stealth_modifiers") or {}), str(sc_ctx.get("season") or "spring")
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return None, None


def resolve_distraction_action(
    session: Dict[str, Any],
    actor_char: Dict[str, Any],
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    current_minute: Optional[int] = None,
    party: Optional[List[Any]] = None,
    environment: str = "",
    check_mode: str = "off",
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Resolves a distraction action with anti-spam protection:
    - First distraction per room/alert cycle reliably sheds -30% roll-free.
    - Repeat distractions in the same cycle require a contested trick check (-25% on success, +15%/+25% backfire on failure).
    """
    from mechanics.system.skill_check import CheckResult
    st = get_session_stealth_state(session)
    eff_uid = user_id if user_id is not None else actor_char.get("user_id")

    if not st.get("free_distraction_used", False):
        apply_stealth_distraction(session, reduction=30)
        st = get_session_stealth_state(session)
        free_res = CheckResult(
            chance=100,
            roll=50.0,
            tier="success",
            tier_label="Success",
            succeeded=True,
            requirement=0,
        )
        return {
            "check": free_res,
            "was_free_distraction": True,
            "stealth_state": dict(st),
            "alert_badge": get_alert_badge_data(st["detection_meter"], is_hidden=is_actor_hidden(session, eff_uid)),
            "trigger_combat": False,
            "trigger_confrontation": False,
        }

    target_per = resolve_scene_target_per(session)
    target_statuses = _resolve_scene_target_statuses(session)
    actor_stats = actor_char.get("stats") or actor_char
    luck = int(actor_stats.get("LUK", actor_stats.get("luk", 3)) or 3)
    weather_mods, season_key = _resolve_session_stealth_weather(session, user_id=eff_uid, actor_char=actor_char)
    check_res, odds = resolve_opposed_stealth_check(
        actor_stats=actor_stats,
        target_per=target_per,
        equipped_items=equipped_items,
        current_minute=current_minute,
        party=party,
        alert_stage=st.get("alert_level", ALERT_UNAWARE),
        is_invisible=False,
        environment=environment,
        action_noise=0,
        luck=luck,
        check_mode=check_mode,
        dc_modifier=2,
        weather_modifiers=weather_mods,
        season=season_key,
        target_statuses=target_statuses,
        allow_pyrrhic=False,
    )

    if check_res.succeeded:
        red = 30 if check_res.tier == "crit_success" else 25
        new_meter, new_stage = apply_distraction(st.get("detection_meter", 0), reduction=red)
        st["detection_meter"] = new_meter
        st["alert_level"] = new_stage
        st["last_alert_cause"] = "distraction_deployed"
        st["alert_event"] = "distraction_deployed"
    else:
        backfire = 25 if check_res.tier in ("crit_fail", "critical_failure") else 15
        new_meter = min(100, int(st.get("detection_meter", 0) or 0) + backfire)
        new_stage = get_alert_stage(new_meter)
        st["detection_meter"] = new_meter
        st["alert_level"] = new_stage
        st["last_alert_cause"] = "distraction_backfired"
        st["alert_event"] = "distraction_backfired"

    trigger_combat = False
    trigger_confrontation = False
    if st["detection_meter"] >= 100 or st["alert_level"] == ALERT_DETECTED:
        break_stealth(session, reason="detected_at_100_percent", user_id=eff_uid)
        st = get_session_stealth_state(session)
        trigger_combat, trigger_confrontation = classify_detection_escalation(session)
    else:
        set_session_stealth_state(session, st)

    return {
        "check": check_res,
        "odds": odds,
        "was_free_distraction": False,
        "stealth_state": dict(st),
        "alert_badge": get_alert_badge_data(st["detection_meter"], is_hidden=is_actor_hidden(session, eff_uid)),
        "trigger_combat": trigger_combat,
        "trigger_confrontation": trigger_confrontation,
    }


def resolve_scene_target_per(
    session: Optional[Dict[str, Any]],
    target_entity: Optional[Dict[str, Any]] = None,
    target_name: str = "",
) -> int:
    """
    Deterministically resolves the opposing sentry/NPC Perception stat from target_entity,
    nearby_enemies, current_npcs (using procedural intrinsic PER), or restricted node security tier.
    """
    w_seed = int(session.get("world_seed") or session.get("id") or 0) if isinstance(session, Mapping) else 0
    scen_val = str(session.get("scenario") or "fantasy") if isinstance(session, Mapping) else "fantasy"

    if isinstance(target_entity, dict) and _has_substantive_per_metadata(target_entity):
        return _extract_intrinsic_per_from_entity(target_entity, world_seed=w_seed, scenario=scen_val)

    if not isinstance(session, dict):
        if isinstance(target_entity, dict) and (target_entity.get("name") or target_entity.get("npc_id")):
            return _extract_intrinsic_per_from_entity(target_entity, world_seed=w_seed, scenario=scen_val)
        return 3

    t_low = str(
        target_name
        or (target_entity.get("name") if isinstance(target_entity, dict) else "")
        or (target_entity.get("npc_id") if isinstance(target_entity, dict) else "")
        or ""
    ).strip().lower()

    def _matches_target_name(cand: Mapping[str, Any]) -> bool:
        c_name = str(cand.get("name") or "").strip().lower()
        c_id = str(cand.get("npc_id") or "").strip().lower()
        return bool(
            (c_name and (t_low in c_name or c_name in t_low))
            or (c_id and c_id == t_low)
        )

    enemies = [e for e in (session.get("nearby_enemies") or session.get("monsters") or []) if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0]
    npcs = [n for n in (session.get("current_npcs") or []) if isinstance(n, dict)]

    if t_low:
        matched_e = next((e for e in enemies if _matches_target_name(e)), None)
        if matched_e:
            return _extract_intrinsic_per_from_entity(matched_e, world_seed=w_seed, scenario=scen_val)
        matched_n = next((n for n in npcs if _matches_target_name(n)), None)
        if matched_n:
            return _extract_intrinsic_per_from_entity(matched_n, world_seed=w_seed, scenario=scen_val)

    if enemies:
        return max(
            _extract_intrinsic_per_from_entity(e, world_seed=w_seed, scenario=scen_val)
            for e in enemies
        )

    if npcs:
        return max(
            _extract_intrinsic_per_from_entity(n, world_seed=w_seed, scenario=scen_val)
            for n in npcs
        )

    loc_low = str(session.get("current_location") or "").lower()
    w_node = session.get("current_world_node") if isinstance(session.get("current_world_node"), dict) else {}
    tier_low = str(w_node.get("access_tier") or "").lower()
    if tier_low in ("restricted", "locked", "private") or any(k in loc_low for k in _HOSTILE_RESTRICTED_KEYWORDS):
        return 4

    return 3


def resolve_scene_environment_context(session: Optional[Dict[str, Any]], explicit_env: str = "") -> str:
    """Combines explicit environment hints with session weather, location, and focal_point."""
    if explicit_env:
        return explicit_env
    if not isinstance(session, dict):
        return ""
    raw_w = session.get("weather")
    if isinstance(raw_w, Mapping):
        active_w = raw_w.get("active") if isinstance(raw_w.get("active"), Mapping) else raw_w
        weather_hint = str(active_w.get("archetype") or "")
    else:
        weather_hint = str(raw_w or "")
    parts = [
        weather_hint,
        str(session.get("environment") or ""),
        str(session.get("current_location") or ""),
        str(session.get("focal_point") or ""),
    ]
    return " ".join(p for p in parts if p).strip()


def classify_detection_escalation(session: Optional[Dict[str, Any]]) -> Tuple[bool, bool]:
    """
    Context-aware 100% detection escalation (User Decision A2):
    Returns (trigger_combat, trigger_confrontation).
    - Non-combat scenarios -> always confrontation (False, True).
    - Combat scenarios -> immediate combat (True, False) if living hostiles are present
      or inside a hostile/restricted dungeon/vault (or unspecified infiltration zone);
      active guard/bystander confrontation first (False, True) in neutral civilian settlements.
    """
    if not isinstance(session, dict):
        return True, False

    from content.scenario_data import is_non_combat_scenario
    scen = str(session.get("scenario") or "fantasy").strip().lower()
    if is_non_combat_scenario(scen) or scen in ("high_school_drama", "highschool", "slice_of_life"):
        return False, True

    enemies = [e for e in (session.get("nearby_enemies") or session.get("monsters") or []) if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0]
    if enemies:
        return True, False

    loc_low = str(session.get("current_location") or "").lower()
    focal_low = str(session.get("focal_point") or "").lower()
    combined_loc = f"{loc_low} {focal_low}".strip()
    w_node = session.get("current_world_node") if isinstance(session.get("current_world_node"), dict) else {}
    tier_low = str(w_node.get("access_tier") or "").lower()

    if tier_low == "restricted" or any(k in combined_loc for k in _HOSTILE_RESTRICTED_KEYWORDS):
        return True, False

    if combined_loc and any(k in combined_loc for k in _CIVILIAN_LOCATION_KEYWORDS):
        return False, True

    return True, False


def resolve_actor_cover_bonus(
    session: Optional[Dict[str, Any]],
    user_id: Optional[int] = None,
    *,
    action_text: str = "",
    target_prop_slug: str = "",
    is_stealth_action: bool = False,
) -> int:
    """Resolves active prop cover_bonus (0, 2 light, 4 heavy) for an actor's stealth check."""
    if not isinstance(session, dict):
        return 0
    from mechanics.world.locations.seeds import get_player_anchor_record, resolve_actor_anchor_prop

    anchor_rec = get_player_anchor_record(session, user_id=user_id)
    cover_active = bool(anchor_rec.get("cover_active"))
    probe_target = str(target_prop_slug or anchor_rec.get("anchor_prop_slug") or anchor_rec.get("focal_point") or "").strip()
    if not probe_target:
        return 0

    sid = int(session.get("id") or 0)
    curr_nid = str(session.get("current_node_id") or "").strip()
    scen = str(session.get("scenario") or "high_school_drama").strip()
    anchor_info = resolve_actor_anchor_prop(
        probe_target,
        session_id=sid,
        node_id=curr_nid,
        scenario_key=scen,
    )
    prop_info = anchor_info.get("prop_info") or {}
    c_bonus = int(prop_info.get("cover_bonus") or 0)
    if c_bonus <= 0 and prop_info.get("is_hiding_spot"):
        c_bonus = 2
    if c_bonus <= 0:
        return 0

    if cover_active:
        return c_bonus
    if is_stealth_action and (
        bool(target_prop_slug)
        or bool(anchor_info.get("anchor_prop_slug"))
        or bool(prop_info.get("is_hiding_spot"))
        or any(k in f"{probe_target} {action_text}".lower() for k in ("behind", "under", "cover", "hide", "duck", "crouch"))
    ):
        return c_bonus
    return 0


def _resolve_preview_stealth_dc_modifier(session: Optional[Dict[str, Any]]) -> int:
    """Mirror the turn pipeline's world-event + festival AGI/STEALTH DC delta for UI odds previews.

    The turn pipeline only applies positive (harder) DC deltas to opposed stealth, clamped to [-4, +4].
    """
    if not isinstance(session, dict) or not session.get("id"):
        return 0
    total = 0
    try:
        from mechanics.world.events.modifiers import compute_event_dc_modifier

        total += int(
            compute_event_dc_modifier(
                session.get("_world_events_snapshot"),
                stat="AGI",
                location_node_id=str(session.get("current_node_id") or ""),
                is_stealth=True,
            )
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    try:
        from mechanics.system.calendar_context import resolve_session_festival_context

        f_ctx = resolve_session_festival_context(int(session["id"]), session, include_birthdays=False)
        if not f_ctx.get("is_temporal_stasis"):
            dc_map = (f_ctx.get("festival_bundle") or {}).get("dc_modifiers") or {}
            if isinstance(dc_map, dict):
                total += int(dc_map.get("AGI") or 0) + int(dc_map.get("STEALTH") or 0)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return max(0, min(4, total))


def _extract_active_weapon_meta(
    equipped_items: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Return parsed metadata dict for the equipped Main Weapon, or None."""
    active_items = filter_equipped_stealth_items(
        list(equipped_items.values()) if isinstance(equipped_items, Mapping) else equipped_items
    )
    if not active_items:
        return None
    from mechanics.stealth.formulas import _extract_item_stealth_meta

    for item in active_items:
        meta = _extract_item_stealth_meta(item)
        slot_raw = str(item.get("slot") or meta.get("slot") or "").strip().lower()
        if slot_raw in ("main weapon", "main_weapon", "mainhand", "main hand"):
            return meta or dict(item)
    return None


def _resolve_scene_target_statuses(
    session: Optional[Dict[str, Any]],
    target_entity: Optional[Dict[str, Any]] = None,
    target_name: str = "",
) -> Any:
    """Resolve live status_effects for the opposing sentry/NPC from target_entity or scene rosters."""
    if isinstance(target_entity, Mapping) and target_entity.get("status_effects"):
        return target_entity.get("status_effects")
    if not isinstance(session, Mapping):
        return None
    t_low = str(
        target_name
        or (target_entity.get("name") if isinstance(target_entity, Mapping) else "")
        or ""
    ).strip().lower()
    if not t_low:
        return None

    candidates: List[Mapping[str, Any]] = []
    for raw_e in (session.get("nearby_enemies") or session.get("monsters") or ()):
        if isinstance(raw_e, Mapping) and int(raw_e.get("hp", 1) or 0) > 0:
            candidates.append(raw_e)
    for raw_n in (session.get("current_npcs") or ()):
        if isinstance(raw_n, Mapping):
            candidates.append(raw_n)

    exact = next(
        (c for c in candidates if str(c.get("name") or "").strip().lower() == t_low),
        None,
    )
    if exact is not None:
        return exact.get("status_effects")
    partial = next(
        (
            c
            for c in candidates
            if str(c.get("name") or "").strip()
            and (
                t_low in str(c.get("name") or "").strip().lower()
                or str(c.get("name") or "").strip().lower() in t_low
            )
        ),
        None,
    )
    return partial.get("status_effects") if partial is not None else None


def compute_choice_stealth_odds(
    session: Optional[Dict[str, Any]],
    actor_char: Optional[Dict[str, Any]],
    choice: Dict[str, Any],
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    party: Optional[List[Any]] = None,
    user_id: Optional[int] = None,
) -> Optional[int]:
    """
    Computes unified opposed stealth success_pct for UI choice enrichment (Web API)
    when the choice is a covert action or the actor is actively sneaking outside combat.
    Returns None if standard stat-vs-DC odds should be used instead.
    """
    if not isinstance(actor_char, dict) or not isinstance(choice, dict):
        return None
    if isinstance(session, dict):
        from mechanics.combat import is_in_combat
        if is_in_combat(session):
            return None

    stat = str(choice.get("stat") or "").upper()
    req = int(choice.get("requirement", 0) or 0)
    if stat in ("NONE", "FREE", "ITEM") or req <= 0:
        return None

    lbl_low = str(choice.get("label") or "").lower()
    intent_low = str(choice.get("intent") or choice.get("action_category") or "").lower()
    if any(w in lbl_low for w in ("distract", "diversion", "throw a stone", "throw stone", "pebble", "freeze & blend", "hold still")):
        st_chk = get_session_stealth_state(session)
        if not st_chk.get("free_distraction_used", False) and any(w in lbl_low for w in ("distract", "diversion", "stone", "pebble")):
            return 100

    eff_uid = user_id if user_id is not None else actor_char.get("user_id")
    hidden_now = is_actor_hidden(session, eff_uid) or bool(choice.get("is_stealth")) or choice.get("stance") == "stealth"
    is_covert_choice = (
        intent_low in ("stealth_covert", "stealth")
        or any(w in lbl_low for w in ("sneak", "stealth", "creep", "infiltrate", "pickpocket", "shadow step", "silent takedown", "slip past", "pick the lock", "lockpick"))
    )
    if not (is_covert_choice or (hidden_now and stat == "AGI" and not any(w in lbl_low for w in ("flee", "sprint", "dodge", "chase")))):
        return None

    st = get_session_stealth_state(session)
    raw_tgt_ent = choice.get("target_entity")
    tgt_ent_dict = dict(raw_tgt_ent) if isinstance(raw_tgt_ent, Mapping) else None
    target_name = str(
        choice.get("target_npc")
        or (tgt_ent_dict.get("name") if tgt_ent_dict else raw_tgt_ent)
        or ""
    )
    target_per = resolve_scene_target_per(session, target_entity=tgt_ent_dict, target_name=target_name)
    target_statuses = _resolve_scene_target_statuses(session, target_entity=tgt_ent_dict, target_name=target_name)
    curr_min = session.get("current_minute") if isinstance(session, dict) else None
    env = resolve_scene_environment_context(session)
    weather_mods, season_key = _resolve_session_stealth_weather(session, user_id=eff_uid, actor_char=actor_char)
    status_effects = actor_char.get("status_effects") or []
    is_invisible = any("invisib" in str(eff).lower() or "optical_camo" in str(eff).lower() for eff in status_effects)
    wpn_meta = _extract_active_weapon_meta(equipped_items)
    action_noise = calculate_action_noise(
        choice.get("action_type", ""),
        lbl_low,
        weather_modifiers=weather_mods,
        weapon_meta=wpn_meta,
        actor_statuses=status_effects,
    )
    cover_bonus = resolve_actor_cover_bonus(
        session,
        user_id=eff_uid,
        action_text=lbl_low,
        target_prop_slug=str(choice.get("target_prop_slug") or ""),
        is_stealth_action=bool(hidden_now or is_covert_choice),
    )
    preview_dc_mod = _resolve_preview_stealth_dc_modifier(session)

    eff_stealth_stats = _build_effective_stealth_actor_stats(actor_char, equipped_items, session)
    odds = calculate_opposed_stealth_odds(
        actor_stats=eff_stealth_stats,
        target_per=target_per,
        equipped_items=filter_equipped_stealth_items(equipped_items),
        current_minute=curr_min,
        party=party,
        alert_stage=st.get("alert_level", ALERT_UNAWARE),
        is_invisible=is_invisible,
        environment=env,
        crowd_density=str((session.get("crowd_state") or {}).get("density") or "") if isinstance(session, dict) else "",
        action_is_overt=any(w in lbl_low for w in ("attack", "assault", "strike", "break", "smash", "cast", "intim", "flash", "grope", "strip", "rob")),
        action_noise=action_noise,
        cover_bonus=cover_bonus,
        dc_modifier=preview_dc_mod,
        weather_modifiers=weather_mods,
        season=season_key,
        target_statuses=target_statuses,
    )
    return int(odds["success_chance"])


def _build_effective_stealth_actor_stats(
    actor_char: Mapping[str, Any],
    equipped_items: Optional[Sequence[Dict[str, Any]]],
    session: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Compute effective AGI/LUK plus AGI 4/7/11 stealth breakpoint modifiers for preview and roll parity."""
    from content.scenario_data import is_non_combat_scenario
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    eq_filt = filter_equipped_stealth_items(equipped_items)
    spec = compute_effective_special_modifiers(actor_char, eq_filt)
    eff_map = dict(spec.get("effective") or {})
    base_map = (
        dict(actor_char["_base_stats"])
        if isinstance(actor_char.get("_base_stats"), Mapping)
        else dict(spec.get("base") or {})
    )
    scen_s = str((session or {}).get("scenario") or actor_char.get("scenario") or "fantasy")
    is_nc = is_non_combat_scenario(scen_s)
    passives = evaluate_attribute_passives(eff_map, base_map, actor_role="player", is_non_combat=is_nc)
    nc_mods = passives.get("non_combat_mods") or {}
    c_mods = passives.get("combat_mods") or {}
    edges = passives.get("check_edges") or {}
    st_bonus = int((nc_mods if is_nc else c_mods).get("stealth_bonus", 0) or 0)
    st_noise_delta = int(nc_mods.get("stealth_noise_delta", 0) or 0)
    st_edge = int(edges.get("stealth", 0) or 0)

    out = dict(actor_char.get("stats") or actor_char)
    if actor_char.get("status_effects") is not None and "status_effects" not in out:
        out["status_effects"] = actor_char.get("status_effects")
    out["AGI"] = max(1, int(eff_map.get("AGI", out.get("AGI", out.get("agi", 1))) or 1))
    out["agi"] = out["AGI"]
    out["LUK"] = max(1, int(eff_map.get("LUK", out.get("LUK", out.get("luk", 1))) or 1))
    out["luk"] = out["LUK"]
    out["_bp_stealth_bonus"] = st_bonus
    out["_bp_stealth_noise_delta"] = st_noise_delta
    out["_bp_stealth_edge"] = st_edge
    out["_bp_zero_crit_fail_at_50"] = bool(nc_mods.get("zero_crit_fail_at_50_pct_odds"))
    out["_bp_crit_fail_soften"] = float(nc_mods.get("non_combat_crit_fail_soften", 0.0) or 0.0)
    return out


def resolve_stealth_action(
    session: Dict[str, Any],
    actor_char: Dict[str, Any],
    action_data: Dict[str, Any],
    target_entity: Optional[Dict[str, Any]] = None,
    party: Optional[List[Any]] = None,
    equipped_items: Optional[List[Dict[str, Any]]] = None,
    current_minute: Optional[int] = None,
    environment: str = "",
    check_mode: str = "off",
    dc_modifier: int = 0,
    user_id: Optional[int] = None,
    allow_pyrrhic: bool = True,
) -> Dict[str, Any]:
    """
    Executes a covert action within a session, deterministically computing
    opposed check odds, resolving rolls, adjusting detection meter,
    and evaluating context-aware 100% escalation.
    """
    st = get_session_stealth_state(session)
    eff_uid = user_id if user_id is not None else actor_char.get("user_id")
    actor_stats = _build_effective_stealth_actor_stats(actor_char, equipped_items, session)

    target_name = str(
        action_data.get("target_npc")
        or action_data.get("target_entity")
        or (target_entity.get("name") if isinstance(target_entity, dict) else "")
        or ""
    )
    target_per = resolve_scene_target_per(session, target_entity=target_entity, target_name=target_name)
    target_statuses = _resolve_scene_target_statuses(session, target_entity=target_entity, target_name=target_name)
    eff_env = resolve_scene_environment_context(session, explicit_env=environment)
    weather_mods, season_key = _resolve_session_stealth_weather(session, user_id=eff_uid, actor_char=actor_char)

    status_effects = actor_char.get("status_effects") or []
    is_invisible = any("invisib" in str(eff).lower() or "optical_camo" in str(eff).lower() for eff in status_effects)
    wpn_meta = _extract_active_weapon_meta(equipped_items)

    action_label = str(action_data.get("label") or action_data.get("custom_action_text") or "")
    action_noise = calculate_action_noise(
        action_data.get("action_type", ""),
        action_label,
        weather_modifiers=weather_mods,
        weapon_meta=wpn_meta,
        actor_statuses=status_effects,
    )

    current_stage = st.get("alert_level", ALERT_UNAWARE)
    luck = int(actor_stats.get("LUK", actor_stats.get("luk", 3)) or 3)
    cover_bonus = resolve_actor_cover_bonus(
        session,
        user_id=eff_uid,
        action_text=action_label,
        target_prop_slug=str(action_data.get("target_prop_slug") or ""),
        is_stealth_action=True,
    )

    is_restricted_zone = is_strict_trespass_or_restricted_stealth_zone(session, action_data)
    eff_allow_pyrrhic = bool(
        allow_pyrrhic
        and not is_restricted_zone
        and int(st.get("detection_meter", 0) or 0) < 90
    )

    check_res, odds = resolve_opposed_stealth_check(
        actor_stats=actor_stats,
        target_per=target_per,
        equipped_items=filter_equipped_stealth_items(equipped_items),
        current_minute=current_minute,
        party=party,
        alert_stage=current_stage,
        is_invisible=is_invisible,
        environment=eff_env,
        crowd_density=str((session.get("crowd_state") or {}).get("density") or "") if isinstance(session, dict) else "",
        action_is_overt=any(w in action_label.lower() for w in ("attack", "assault", "strike", "break", "smash", "cast", "intim", "flash", "grope", "strip", "rob")),
        action_noise=action_noise,
        luck=luck,
        check_mode=check_mode,
        dc_modifier=dc_modifier,
        cover_bonus=cover_bonus,
        weather_modifiers=weather_mods,
        season=season_key,
        target_statuses=target_statuses,
        allow_pyrrhic=eff_allow_pyrrhic,
        zero_crit_fail_at_50=bool(actor_stats.get("_bp_zero_crit_fail_at_50")),
        crit_fail_soften_chance=float(actor_stats.get("_bp_crit_fail_soften", 0.0) or 0.0),
    )

    new_meter, new_stage = accumulate_detection(
        current_meter=st.get("detection_meter", 0),
        check_tier=check_res.tier,
        margin=abs(odds["diff"]) / 10.0 if not check_res.succeeded else 0.0,
        action_noise=action_noise,
    )

    if not check_res.succeeded and is_restricted_zone:
        new_meter = 100
        new_stage = ALERT_DETECTED
        record_failed_stealth_lockout(
            session,
            node_id=str(action_data.get("target_node_id") or session.get("current_node_id") or ""),
            label=action_label,
        )

    st["detection_meter"] = new_meter
    st["alert_level"] = new_stage
    st["noise_level"] = action_noise
    if check_res.succeeded and check_res.tier != "partial_success":
        st["alert_event"] = None
    else:
        st["unpatrolled_turns"] = 0
        st["alert_event"] = "suspicion_raised"
    set_session_stealth_state(session, st)

    trigger_combat = False
    trigger_confrontation = False

    if new_stage == ALERT_DETECTED or new_meter >= 100:
        break_stealth(session, reason="detected_at_100_percent", user_id=eff_uid)
        st = get_session_stealth_state(session)
        trigger_combat, trigger_confrontation = classify_detection_escalation(session)

    hidden_for_actor = is_actor_hidden(session, eff_uid)
    badge = get_alert_badge_data(new_meter, is_hidden=hidden_for_actor)

    return {
        "check": check_res,
        "odds": odds,
        "stealth_state": dict(st),
        "alert_badge": badge,
        "trigger_combat": trigger_combat,
        "trigger_confrontation": trigger_confrontation,
        "directive": format_stealth_truth_directive(session, st, user_id=eff_uid),
    }


def format_stealth_truth_directive(
    session: Dict[str, Any],
    state: Optional[Dict[str, Any]] = None,
    user_id: Optional[int] = None,
) -> str:
    """
    Synthesizes an immutable prompt directive enforcing covert rules for narration
    while strictly forbidding raw meter/percentage stat leakage in prose.
    """
    st = state if isinstance(state, dict) else get_session_stealth_state(session)
    is_hidden = is_actor_hidden(session, user_id) if (user_id is not None and isinstance(session, dict)) else bool(st.get("is_hidden", False))
    stage = str(st.get("alert_level", ALERT_UNAWARE) or ALERT_UNAWARE).upper()
    meter = int(st.get("detection_meter", 0) or 0)

    if not is_hidden:
        cause = st.get("alert_event") or st.get("last_alert_cause")
        if cause and str(cause) not in VOLUNTARY_DISENGAGE_REASONS:
            human_cause = str(cause).replace("_", " ")
            return (
                f"\n[MANDATORY STEALTH DIRECTIVE]: PLAYER COVER WAS JUST BROKEN ({human_cause}). "
                f"Sentries or bystanders have spotted the actor. Narrate immediate open confrontation, reaction, or inquiry. "
                f"NEVER mention raw percentages, meter numbers, or internal code tags in narrative prose.\n"
            )
        return ""

    if stage == "UNAWARE":
        stage_desc = "Sentries maintain relaxed, routine duties and have no suspicion."
        tension_desc = "minimal"
    elif stage == "SUSPICIOUS":
        stage_desc = "A nearby guard heard a subtle sound or saw a shifting shadow and is pausing to inspect the area, WITHOUT seeing who caused it."
        tension_desc = "rising" if meter < 45 else "tense"
    elif stage == "SEARCHING":
        stage_desc = "Guards are actively searching with lanterns, weapons drawn, or sweeping scanners, WITHOUT yet locking eyes on the hidden actor."
        tension_desc = "high" if meter < 85 else "razor-thin"
    else:
        stage_desc = "Guards are fully alerted and searching aggressively."
        tension_desc = "critical"

    return (
        f"\n[MANDATORY STEALTH & CONCEALMENT DIRECTIVE]:\n"
        f"- Covert Stance: ACTIVE (actor concealed in shadow/cover).\n"
        f"- Alert Stage: {stage} (suspicion tension: {tension_desc}).\n"
        f"- Sentry Awareness: {stage_desc}\n"
        f"- TRUTH RULE: The actor remains UNSEEN in shadow/cover. Sentries have NOT visually identified the actor yet. "
        f"Do NOT narrate casual open conversation, walking in plain sight, or sentries addressing the hidden actor face-to-face.\n"
        f"- PROSE GUARDRAIL: NEVER mention raw detection numbers, percentages, stage enums, or internal flags in player-facing prose.\n"
    )
