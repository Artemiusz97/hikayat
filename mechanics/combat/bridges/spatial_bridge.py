from __future__ import annotations

"""Pack B — Spatial, Cover, Posture, Stealth, Acoustic, Garment Wear & Retreat Combat Bridge.

Plugs purely onto Milestone 1's 3-hook bridge spine (`bridge.py` + `events.py`):
- Hook 1 provider (`"spatial_bridge"`):
  * Real prop cover (`resolve_actor_cover_bonus`):
    - Light Cover (`cover_bonus == 2`): `+10` Ranged EVA, `+2` Ranged DT (bypassed by `melee`).
    - Heavy Cover (`cover_bonus >= 4`): `+18` Ranged EVA, `+4` Ranged DT (bypassed by `melee`).
  * Physical posture & restraints:
    - `Prone`: `-15 INIT`, `-10` Melee EVA, `+10` Ranged EVA.
    - `Restrained`: `-30 INIT`, `-20` EVA, locks offensive slots until **Break Free** succeeds.
  * Venue lighting & armor acoustic noise feeding into in-combat `Vanish` odds.
  * Best uncovered room cover prop discovery for dynamic `DEFENSIVE_GUARD` upgrade.
- Hook 2 subscriber (`CombatRoundResolvedEvent`):
  * Acoustic alert tracking on loud combat rounds (firearms/explosions/heavy spells/loud melee).
- Hook 3 subscriber (`CombatEndedEvent`):
  * Composure (`COMPOSURE_DISHEVELED` / `COMPOSURE_EXHAUSTED`) and garment wear
    (`apply_garment_transition`) on `defeat_extracted` / heavy / fire / acid hits.
  * Acoustic alert bump persistence when `persist_db=True`.
  * Graph-routed retreat population via `resolve_flee_destination()` respecting `lockdown_until_cleared`.
"""

import logging
import random
import re
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import db
from localization import get_combat_bridge_label
from mechanics.characters.physical_state import (
    COMPOSURE_COMPOSED,
    COMPOSURE_DISHEVELED,
    COMPOSURE_EXHAUSTED,
    SLOT_BOTTOM,
    SLOT_OUTERWEAR,
    SLOT_TOP,
    STATE_DISHEVELED,
    STATE_WORN,
    apply_garment_transition,
    is_actor_restrained,
    match_actor_key,
    normalize_garment_state,
    upsert_actor_physical_state,
)
from mechanics.combat.bridge import (
    CombatContext,
    CombatModifierChip,
    register_context_provider,
)
from mechanics.combat.status_effects import extract_status_effect_modifiers
from mechanics.narrative.scene.events import CombatEndedEvent, CombatRoundResolvedEvent, bus
from mechanics.stealth import (
    apply_acoustic_alert_bump,
    calculate_action_noise,
    calculate_armor_noise,
    calculate_lighting_modifier,
    calculate_opposed_stealth_odds,
    filter_equipped_stealth_items,
    resolve_actor_cover_bonus,
    resolve_scene_environment_context,
    resolve_scene_target_per,
)
from mechanics.world.locations.pathfinding import resolve_flee_destination
from mechanics.world.locations.seeds import (
    classify_node_prop,
    get_detailed_node_props,
    resolve_player_actor_key,
)

log = logging.getLogger("hikayat.combat.bridges.spatial")

LIGHT_COVER_RANGED_EVA_BONUS: int = 10
LIGHT_COVER_RANGED_DT_BONUS: int = 2
HEAVY_COVER_RANGED_EVA_BONUS: int = 18
HEAVY_COVER_RANGED_DT_BONUS: int = 4

PRONE_INIT_MOD: int = -15
PRONE_MELEE_EVA_MOD: int = -10
PRONE_RANGED_EVA_MOD: int = 10

RESTRAINED_INIT_MOD: int = -30
RESTRAINED_EVA_MOD: int = -20

HEAVY_HIT_COMPOSURE_HP_RATIO: float = 0.20
LOUD_COMBAT_NOISE_THRESHOLD: int = 25

_WEAR_DAMAGE_TYPES: frozenset[str] = frozenset({
    "fire",
    "flame",
    "burn",
    "acid",
    "corrosive",
    "bio",
    "explosion",
    "explosive",
})
_FIREARM_ARCHETYPES: frozenset[str] = frozenset({
    "pistol",
    "revolver",
    "rifle",
    "carbine",
    "shotgun",
    "smg",
    "sniper",
    "firearm",
    "gun",
    "handgun",
    "blaster",
    "cannon",
    "launcher",
})
_LOUD_MELEE_TOKENS: Tuple[str, ...] = (
    "cleave",
    "smash",
    "slam",
    "thunder",
    "crush",
    "shatter",
    "shockwave",
    "explosion",
    "explosive",
    "grenade",
    "detonate",
    "bomb",
    "molotov",
)
_DISCREET_CONSUMABLE_ARCHETYPES: frozenset[str] = frozenset({
    "smoke_bomb",
    "blade_venom",
})
_LOUD_THROWABLE_ARCHETYPES: frozenset[str] = frozenset({
    "incendiary_bomb",
    "cryo_flask",
    "arc_emp_grenade",
    "caustic_acid_flask",
    "consecrated_salt_bomb",
    "concussion_charge",
    "flashbang",
})
_DISCREET_ITEM_NAME_TOKENS: Tuple[str, ...] = (
    "smoke bomb",
    "smokebomb",
    "smoke canister",
    "incense smokebomb",
    "blade venom",
    "weapon coating",
    "blade coating",
    "venom oil",
)
_LOUD_THROWABLE_NAME_TOKENS: Tuple[str, ...] = (
    "grenade",
    "flashbang",
    "incendiary",
    "cryo flask",
    "acid flask",
    "caustic flask",
    "emp grenade",
    "salt bomb",
    "concussion charge",
    "molotov",
    "explos",
    "detonat",
)
_RESTRAINED_TOKENS: Tuple[str, ...] = (
    "restrained",
    "restraint",
    "bound",
    "tied",
    "shackled",
    "handcuffed",
    "grappled",
    "pinned down",
    "tethered",
)
_PRONE_TOKENS: Tuple[str, ...] = ("prone", "knocked down", "floored")
_RANGED_TYPES: frozenset[str] = frozenset({"ranged", "firearm", "ballistic", "shot", "bullet", "arrow"})
_MELEE_TYPES: frozenset[str] = frozenset({"melee", "slash", "slashing", "hack", "thrust", "pierce", "piercing", "blunt", "bludgeoning", "unarmed"})


def _slugify(value: str, fallback: str = "actor") -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")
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


def _actor_scope_label(actor: Mapping[str, Any], fallback: str = "party") -> str:
    name = str(actor.get("name") or actor.get("character_name") or "").strip()
    if name:
        return name
    uid = actor.get("user_id") or actor.get("id")
    if uid is not None and str(uid).strip():
        return f"uid:{uid}"
    return fallback


def _get_spatial_bridge_state(session: Any) -> Dict[str, Any]:
    if not isinstance(session, dict):
        return {}
    state = session.get("_spatial_bridge_state")
    if not isinstance(state, dict):
        state = {}
        session["_spatial_bridge_state"] = state
    return state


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


def _record_triggered_impact(
    combat_ctx: Optional[CombatContext],
    session: Any,
    *,
    impact_id: str,
    label_key: str,
    fallback_key: str,
    actor: str = "",
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    lang = _session_language(session if isinstance(session, Mapping) else None)
    payload: Dict[str, Any] = {
        "id": impact_id,
        "source": "spatial_bridge",
        "label_key": label_key,
        "label_fallback": get_combat_bridge_label(fallback_key, lang),
    }
    if actor:
        payload["actor"] = actor
    if extra_fields:
        payload.update(extra_fields)

    if isinstance(combat_ctx, CombatContext):
        impacts = combat_ctx.extra.setdefault("triggered_impacts", [])
        if not any(isinstance(i, Mapping) and i.get("id") == impact_id for i in impacts):
            impacts.append(dict(payload))

    if isinstance(session, dict):
        state = _get_spatial_bridge_state(session)
        s_impacts = state.setdefault("triggered_impacts", [])
        if not any(isinstance(i, Mapping) and i.get("id") == impact_id for i in s_impacts):
            s_impacts.append(dict(payload))

    return payload


def resolve_cover_bonuses(cover_bonus: int | Mapping[str, Any]) -> Dict[str, Any]:
    """Translate raw `cover_bonus` (0, 2 light, >=4 heavy) into combat EVA/DT bonuses."""
    raw_val = cover_bonus.get("cover_bonus", 0) if isinstance(cover_bonus, Mapping) else cover_bonus
    bonus_int = _safe_int(raw_val, 0)
    if bonus_int >= 4:
        return {
            "tier": "heavy",
            "cover_bonus": bonus_int,
            "ranged_eva_bonus": HEAVY_COVER_RANGED_EVA_BONUS,
            "ranged_dt_bonus": HEAVY_COVER_RANGED_DT_BONUS,
        }
    if bonus_int >= 2:
        return {
            "tier": "light",
            "cover_bonus": bonus_int,
            "ranged_eva_bonus": LIGHT_COVER_RANGED_EVA_BONUS,
            "ranged_dt_bonus": LIGHT_COVER_RANGED_DT_BONUS,
        }
    return {
        "tier": "none",
        "cover_bonus": 0,
        "ranged_eva_bonus": 0,
        "ranged_dt_bonus": 0,
    }


def resolve_attack_range_band(
    action: Optional[Mapping[str, Any]] = None,
    weapon_meta: Optional[Mapping[str, Any]] = None,
    attack_type: Optional[str] = None,
) -> str:
    """Resolve canonical attack range band (`melee`, `reach`, or `ranged`)."""
    act = action if isinstance(action, Mapping) else {}
    wmeta = weapon_meta if isinstance(weapon_meta, Mapping) else {}

    explicit = str(act.get("range_band") or "").strip().lower()
    if explicit in ("melee", "reach", "ranged"):
        return explicit

    c_type = str(act.get("choice_type") or "").strip().upper()
    if c_type == "RANGED_ATTACK":
        return "ranged"
    if c_type in ("MAGIC_SPELL", "MAGIC_ATTACK") or act.get("action_category") == "magic" or act.get("spell_id"):
        return "ranged"

    eff_atk_t = str(attack_type or act.get("attack_type") or "").strip().lower()
    if eff_atk_t in _RANGED_TYPES:
        return "ranged"
    if eff_atk_t == "reach":
        return "reach"
    if eff_atk_t in _MELEE_TYPES:
        return "melee"

    w_band = str(wmeta.get("range_band") or "").strip().lower()
    if w_band in ("melee", "reach", "ranged"):
        return w_band

    w_arch = str(wmeta.get("archetype") or "").strip().lower()
    if w_arch in _FIREARM_ARCHETYPES:
        return "ranged"

    w_types = [str(t or "").strip().lower() for t in (wmeta.get("attack_types") or ())]
    if any(t in _RANGED_TYPES for t in w_types):
        return "ranged"
    if "reach" in w_types:
        return "reach"
    return "melee"


def compute_effective_cover_modifiers(
    defender_name: str,
    combat_ctx: Optional[CombatContext],
    *,
    range_band: str = "melee",
) -> Tuple[int, int]:
    """Return `(ranged_eva_bonus, ranged_dt_bonus)` for `defender_name`.

    Melee attacks (`range_band == "melee"`) bypass cover completely.
    """
    if str(range_band or "melee").strip().lower() == "melee":
        return (0, 0)
    if not isinstance(combat_ctx, CombatContext) or not combat_ctx.cover_by_actor:
        return (0, 0)

    raw_entry: Any = combat_ctx.cover_by_actor.get(defender_name)
    if raw_entry is None and defender_name:
        low_target = defender_name.strip().lower()
        for k, v in combat_ctx.cover_by_actor.items():
            if str(k or "").strip().lower() == low_target:
                raw_entry = v
                break
    if raw_entry is None:
        return (0, 0)
    resolved = resolve_cover_bonuses(raw_entry)
    return (int(resolved["ranged_eva_bonus"]), int(resolved["ranged_dt_bonus"]))


def _get_raw_anchor_record(
    session: Optional[Mapping[str, Any]],
    *,
    user_id: Any = None,
    actor_key: Optional[str] = None,
    char_name: str = "",
) -> Dict[str, Any]:
    if not isinstance(session, Mapping):
        return {}
    st_map = session.get("scene_stage_state")
    if not isinstance(st_map, Mapping):
        return {}
    p_anchors = st_map.get("player_anchors")
    if not isinstance(p_anchors, Mapping):
        return {}

    cand_keys: List[str] = []
    if actor_key:
        cand_keys.append(str(actor_key))
    if user_id is not None:
        try:
            uid_int = int(user_id)
            cand_keys.extend([f"user_{uid_int}", str(uid_int)])
        except (TypeError, ValueError):
            cand_keys.append(str(user_id))
    clean_name = str(char_name or "").strip()
    if clean_name:
        cand_keys.append(f"char_{_slugify(clean_name)}")
    if not cand_keys:
        cand_keys.append("player")

    for ck in cand_keys:
        rec = p_anchors.get(ck)
        if isinstance(rec, Mapping):
            return dict(rec)
    if clean_name:
        c_low = clean_name.lower()
        for rec in p_anchors.values():
            if isinstance(rec, Mapping) and str(rec.get("char_name") or "").strip().lower() == c_low:
                return dict(rec)
    return {}


def _resolve_active_actor_cover_bonus(
    session: Optional[Mapping[str, Any]],
    actor: Mapping[str, Any],
) -> Tuple[int, str]:
    """Resolve active cover bonus (`0`, `2`, `4+`) and prop name while ignoring stale cross-room anchors."""
    if not isinstance(session, dict):
        return (0, "")
    raw_uid = actor.get("user_id")
    uid: Optional[int] = _safe_int(raw_uid, 0) if raw_uid is not None else None
    if uid == 0:
        uid = None
    char_name = str(actor.get("name") or actor.get("character_name") or "").strip()
    raw_rec = _get_raw_anchor_record(session, user_id=uid, char_name=char_name)

    curr_nid = str(session.get("current_node_id") or "").strip()
    rec_nid = str(raw_rec.get("node_id") or "").strip()
    if raw_rec and rec_nid and curr_nid and rec_nid != curr_nid:
        clear_actor_cover(session, actor, user_id=uid)
        return (0, "")

    if raw_rec and "cover_active" in raw_rec and not raw_rec.get("cover_active"):
        return (0, "")

    cover_bonus = resolve_actor_cover_bonus(session, user_id=uid, is_stealth_action=False)
    prop_name = str(raw_rec.get("focal_point") or "")
    if cover_bonus <= 0 and raw_rec.get("cover_active"):
        explicit_b = _safe_int(raw_rec.get("cover_bonus"), 0)
        if explicit_b > 0:
            cover_bonus = explicit_b
        elif prop_name:
            classified = classify_node_prop(prop_name)
            cover_bonus = _safe_int(classified.get("cover_bonus"), 0)
    return (max(0, cover_bonus), prop_name)


def _load_room_props_list(
    session: Optional[Mapping[str, Any]],
    *,
    detailed_props: Optional[Sequence[Any]] = None,
) -> List[Dict[str, Any]]:
    raw_list: Sequence[Any] = ()
    if detailed_props is not None:
        raw_list = detailed_props
    elif isinstance(session, Mapping):
        if isinstance(session.get("detailed_props"), list) and session["detailed_props"]:
            raw_list = session["detailed_props"]
        elif isinstance(session.get("room_props"), list) and session["room_props"]:
            raw_list = session["room_props"]
        else:
            sid = _safe_int(session.get("id") or session.get("session_id"), 0)
            curr_nid = str(session.get("current_node_id") or "").strip()
            scen = str(session.get("scenario") or "fantasy").strip()
            if sid > 0 and curr_nid:
                try:
                    raw_list = get_detailed_node_props(sid, curr_nid, scenario_key=scen) or ()
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    raw_list = ()
            elif curr_nid:
                try:
                    raw_list = get_detailed_node_props(0, curr_nid, scenario_key=scen) or ()
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    raw_list = ()

    normalized: List[Dict[str, Any]] = []
    for entry in raw_list:
        if isinstance(entry, Mapping):
            name = str(entry.get("name") or entry.get("label") or "").strip()
            if not name:
                continue
            info = classify_node_prop(name)
            merged = dict(info)
            merged.update(entry)
            merged["name"] = name
            merged["slug"] = str(merged.get("slug") or _slugify(name))
            merged["cover_bonus"] = _safe_int(merged.get("cover_bonus"), info["cover_bonus"])
            merged["cover_tier"] = "heavy" if merged["cover_bonus"] >= 4 else ("light" if merged["cover_bonus"] >= 2 else "none")
            normalized.append(merged)
        elif isinstance(entry, str) and entry.strip():
            info = classify_node_prop(entry.strip())
            info["slug"] = _slugify(entry.strip())
            normalized.append(info)
    return normalized


def resolve_best_room_cover_prop(
    session: Optional[Mapping[str, Any]],
    *,
    detailed_props: Optional[Sequence[Any]] = None,
    user_id: Any = None,
) -> Optional[Dict[str, Any]]:
    """Return the highest-cover prop (`cover_bonus >= 2`) available in the current room, or `None`."""
    _ = user_id
    props = _load_room_props_list(session, detailed_props=detailed_props)
    cover_props = [p for p in props if _safe_int(p.get("cover_bonus"), 0) >= 2]
    if not cover_props:
        return None
    cover_props.sort(
        key=lambda p: (
            -_safe_int(p.get("cover_bonus"), 0),
            not bool(p.get("is_hiding_spot")),
            str(p.get("name") or "").lower(),
        )
    )
    best = cover_props[0]
    c_bonus = _safe_int(best.get("cover_bonus"), 2)
    return {
        "name": str(best["name"]),
        "slug": str(best.get("slug") or _slugify(best["name"])),
        "cover_bonus": c_bonus,
        "cover_tier": "heavy" if c_bonus >= 4 else "light",
    }


def anchor_actor_cover(
    session: Any,
    actor: Mapping[str, Any],
    prop: Mapping[str, Any],
    *,
    user_id: Any = None,
) -> Dict[str, Any]:
    """Anchor an actor behind a cover prop inside `session['scene_stage_state']['player_anchors']`."""
    if not isinstance(session, dict) or not isinstance(prop, Mapping):
        return {}
    eff_uid = user_id if user_id is not None else actor.get("user_id")
    actor_key = resolve_player_actor_key(
        {"char": dict(actor), "user_id": eff_uid},
        session=session,
        user_id=eff_uid,
    )
    prop_name = str(prop.get("name") or prop.get("label") or "").strip()
    if not prop_name:
        return {}
    prop_slug = str(prop.get("slug") or _slugify(prop_name))
    c_bonus = _safe_int(prop.get("cover_bonus"), classify_node_prop(prop_name)["cover_bonus"])
    if c_bonus <= 0:
        c_bonus = 2

    st_map = session.setdefault("scene_stage_state", {})
    if not isinstance(st_map, dict):
        st_map = {}
        session["scene_stage_state"] = st_map
    p_anchors = st_map.setdefault("player_anchors", {})
    if not isinstance(p_anchors, dict):
        p_anchors = {}
        st_map["player_anchors"] = p_anchors

    record: Dict[str, Any] = {
        "focal_point": prop_name,
        "anchor_prop_slug": prop_slug,
        "cover_active": True,
        "cover_bonus": c_bonus,
        "cover_tier": "heavy" if c_bonus >= 4 else "light",
        "char_name": str(actor.get("name") or ""),
        "node_id": str(session.get("current_node_id") or ""),
    }
    p_anchors[actor_key] = record
    session["focal_point"] = prop_name
    return dict(record)


def clear_actor_cover(
    session: Any,
    actor: Optional[Mapping[str, Any]] = None,
    *,
    user_id: Any = None,
) -> bool:
    """Clear active cover anchor for `actor` in `session['scene_stage_state']['player_anchors']`."""
    if not isinstance(session, dict):
        return False
    st_map = session.get("scene_stage_state")
    if not isinstance(st_map, dict):
        return False
    p_anchors = st_map.get("player_anchors")
    if not isinstance(p_anchors, dict) or not p_anchors:
        return False

    eff_uid = user_id if user_id is not None else (actor.get("user_id") if isinstance(actor, Mapping) else None)
    char_name = str(actor.get("name") or "").strip() if isinstance(actor, Mapping) else ""
    cand_keys: List[str] = []
    if eff_uid is not None:
        try:
            cand_keys.extend([f"user_{int(eff_uid)}", str(int(eff_uid))])
        except (TypeError, ValueError):
            cand_keys.append(str(eff_uid))
    if char_name:
        cand_keys.append(f"char_{_slugify(char_name)}")
    if not cand_keys:
        cand_keys.append("player")

    cleared = False
    for ck in cand_keys:
        rec = p_anchors.get(ck)
        if isinstance(rec, dict) and rec.get("cover_active"):
            rec["cover_active"] = False
            cleared = True

    if not cleared and char_name:
        c_low = char_name.lower()
        for rec in p_anchors.values():
            if isinstance(rec, dict) and str(rec.get("char_name") or "").strip().lower() == c_low and rec.get("cover_active"):
                rec["cover_active"] = False
                cleared = True

    if not cleared and eff_uid is None and not char_name:
        for rec in p_anchors.values():
            if isinstance(rec, dict) and rec.get("cover_active"):
                rec["cover_active"] = False
                cleared = True

    return cleared


def _find_actor_physical_record(
    session: Optional[Mapping[str, Any]],
    actor: Mapping[str, Any],
) -> Tuple[str, Dict[str, Any]]:
    if not isinstance(session, Mapping):
        return ("", {})
    phys = session.get("physical_state")
    if not isinstance(phys, Mapping):
        return ("", {})
    actors_map = phys.get("actors")
    if not isinstance(actors_map, Mapping) or not actors_map:
        return ("", {})
    a_name = str(actor.get("name") or actor.get("character_name") or "").strip()
    if not a_name:
        return ("", {})
    matched_key = match_actor_key(a_name, dict(actors_map))
    if matched_key in actors_map and isinstance(actors_map[matched_key], Mapping):
        return (matched_key, dict(actors_map[matched_key]))
    low_name = a_name.lower()
    for k, val in actors_map.items():
        if str(k or "").strip().lower() == low_name and isinstance(val, Mapping):
            return (str(k), dict(val))
    return ("", {})


def resolve_actor_posture_state(
    session: Optional[Mapping[str, Any]],
    actor: Mapping[str, Any],
) -> Dict[str, Any]:
    """Resolve `Prone` / `Restrained` posture state and combat INIT/EVA modifiers."""
    if not isinstance(actor, Mapping):
        return {
            "is_prone": False,
            "is_restrained": False,
            "init_mod": 0,
            "melee_eva_mod": 0,
            "ranged_eva_mod": 0,
            "locks_offense": False,
        }

    is_prone = str(actor.get("posture") or "").strip().lower() in _PRONE_TOKENS
    is_restrained = is_actor_restrained(dict(actor))

    _, phys_rec = _find_actor_physical_record(session, actor)
    if phys_rec:
        if str(phys_rec.get("posture") or "").strip().lower() in _PRONE_TOKENS:
            is_prone = True
        if is_actor_restrained(phys_rec):
            is_restrained = True

    for raw_eff in actor.get("status_effects") or ():
        eff_name = extract_status_effect_modifiers(raw_eff)["name"]
        if any(tok in eff_name for tok in _PRONE_TOKENS):
            is_prone = True
        if any(tok in eff_name for tok in _RESTRAINED_TOKENS):
            is_restrained = True

    init_mod = (PRONE_INIT_MOD if is_prone else 0) + (RESTRAINED_INIT_MOD if is_restrained else 0)
    melee_eva_mod = (PRONE_MELEE_EVA_MOD if is_prone else 0) + (RESTRAINED_EVA_MOD if is_restrained else 0)
    ranged_eva_mod = (PRONE_RANGED_EVA_MOD if is_prone else 0) + (RESTRAINED_EVA_MOD if is_restrained else 0)
    return {
        "is_prone": is_prone,
        "is_restrained": is_restrained,
        "init_mod": init_mod,
        "melee_eva_mod": melee_eva_mod,
        "ranged_eva_mod": ranged_eva_mod,
        "locks_offense": is_restrained,
    }


def compute_combat_vanish_odds(
    session: Optional[Mapping[str, Any]],
    actor: Mapping[str, Any],
    target_enemy: Optional[Mapping[str, Any]] = None,
    *,
    equipped_items: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Feed armor acoustic noise and venue lighting into in-combat `Vanish` odds."""
    sess_dict = dict(session) if isinstance(session, Mapping) else {}
    eq_list = filter_equipped_stealth_items(list(equipped_items or ()))
    noise_pen, stealth_bonus = calculate_armor_noise(eq_list)
    env_ctx = resolve_scene_environment_context(sess_dict)
    raw_min = sess_dict.get("current_minute")
    curr_min = _safe_int(raw_min, 720) if raw_min is not None else None
    lighting_mod = calculate_lighting_modifier(curr_min, env_ctx)
    target_per = resolve_scene_target_per(
        sess_dict,
        target_entity=dict(target_enemy) if isinstance(target_enemy, Mapping) else None,
    )
    raw_stats = actor.get("stats") if isinstance(actor.get("stats"), Mapping) else actor
    odds = calculate_opposed_stealth_odds(
        actor_stats=dict(raw_stats),
        target_per=target_per,
        equipped_items=eq_list,
        current_minute=curr_min,
        environment=env_ctx,
        action_noise=0,
    )
    return {
        "success_chance": int(odds.get("success_chance", 50)),
        "noise_penalty": int(noise_pen),
        "stealth_bonus": int(stealth_bonus),
        "lighting_mod": int(lighting_mod),
    }


def classify_combat_action_noise(
    action: Optional[Mapping[str, Any]] = None,
    *,
    weapon_meta: Optional[Mapping[str, Any]] = None,
    spell: Optional[Mapping[str, Any]] = None,
    combat_log: Sequence[str] = (),
) -> int:
    """Classify combat action acoustic noise (`0`–`50`) for venue alert bumps."""
    from mechanics.items.mods import resolve_item_mod_bonuses

    act = action if isinstance(action, Mapping) else {}
    wmeta = weapon_meta if isinstance(weapon_meta, Mapping) else {}
    sp = spell if isinstance(spell, Mapping) else {}

    w_arch = str(wmeta.get("archetype") or "").strip().lower()
    w_name = str(wmeta.get("name") or "").strip().lower()
    lbl = str(act.get("label") or act.get("custom_action_text") or "").strip().lower()
    item_raw = act.get("item") if isinstance(act.get("item"), Mapping) else (
        act.get("quick_belt_item") if isinstance(act.get("quick_belt_item"), Mapping) else None
    )
    item_arch_id = ""
    item_tactical_kind = ""
    if item_raw is not None:
        from mechanics.items.consumables import normalize_consumable_metadata, parse_consumable_metadata

        item_meta = normalize_consumable_metadata(parse_consumable_metadata(item_raw), item_raw)
        item_arch_id = str(item_meta.get("archetype_id") or "").strip().lower()
        item_tactical_kind = str(item_meta.get("tactical_kind") or "").strip().lower()
        if item_arch_id in _DISCREET_CONSUMABLE_ARCHETYPES or item_tactical_kind in ("smoke_bomb", "weapon_coating"):
            return 10 if (item_arch_id == "smoke_bomb" or item_tactical_kind == "smoke_bomb") else 0
        if item_arch_id in _LOUD_THROWABLE_ARCHETYPES or item_tactical_kind == "flashbang":
            return 50

    combined = " ".join(
        p for p in (lbl, w_name, str(sp.get("name") or "").lower(), str(sp.get("damage_type") or "").lower()) if p
    )
    combined_no_smoke = re.sub(r"\bsmoke\s*bomb\b|\bsmokebomb\b|\bsmoke\s+canister\b", "", combined)
    if (
        not sp
        and any(tok in combined for tok in _DISCREET_ITEM_NAME_TOKENS)
        and not any(tok in combined_no_smoke for tok in _LOUD_THROWABLE_NAME_TOKENS)
        and "bomb" not in combined_no_smoke
    ):
        return 10 if "smoke" in combined else 0

    noise = int(calculate_action_noise(str(act.get("action_type") or ""), combined_no_smoke, weapon_meta=wmeta))

    w_traits = wmeta.get("traits") if isinstance(wmeta.get("traits"), Mapping) else {}
    raw_ft = w_traits.get("functional_traits") if isinstance(w_traits.get("functional_traits"), (list, tuple, set)) else ()
    w_mod_b = resolve_item_mod_bonuses(wmeta) if wmeta else {}
    mod_stealth = w_mod_b.get("stealth") if isinstance(w_mod_b.get("stealth"), Mapping) else {}
    mod_ft = w_mod_b.get("functional_traits") if isinstance(w_mod_b.get("functional_traits"), (list, tuple, set)) else ()
    is_suppressed = bool(
        mod_stealth.get("suppressed")
        or any(str(t or "").strip().lower() == "suppressed" for t in raw_ft)
        or any(str(t or "").strip().lower() == "suppressed" for t in mod_ft)
    )
    is_explosive = (
        any(tok in combined_no_smoke for tok in _LOUD_THROWABLE_NAME_TOKENS)
        or ("bomb" in combined_no_smoke)
    )
    is_firearm = (
        w_arch in _FIREARM_ARCHETYPES
        or any(tok in combined for tok in ("pistol", "rifle", "shotgun", "revolver", "firearm", "gunshot"))
    )

    if is_explosive:
        noise = max(noise, 50)
    elif is_firearm and is_suppressed and not sp:
        proj_type = str(wmeta.get("projectile_type") or "").strip().lower()
        is_heavy_firearm = (
            proj_type in ("rifle_round", "scatter_shot", "high_caliber_round")
            or w_arch in ("rifle", "carbine", "shotgun", "sniper")
            or any(tok in combined for tok in ("rifle", "shotgun", "sniper", "carbine"))
        )
        sup_cap = 18 if is_heavy_firearm else 12
        noise = min(noise, sup_cap)
    elif is_firearm:
        noise = max(noise, 50)
    elif sp:
        sp_target = str(sp.get("target_type") or "").strip().lower()
        sp_tier = _safe_int(sp.get("tier"), 3)
        if sp_target in ("aoe", "chain") or sp_tier in (1, 2):
            noise = max(noise, 35)
        elif str(sp.get("discipline") or "attack").strip().lower() == "attack":
            noise = max(noise, LOUD_COMBAT_NOISE_THRESHOLD)
    elif _safe_int(act.get("action_priority"), 0) <= -25 or any(tok in combined for tok in _LOUD_MELEE_TOKENS):
        noise = max(noise, LOUD_COMBAT_NOISE_THRESHOLD)

    if noise < LOUD_COMBAT_NOISE_THRESHOLD and combat_log:
        recent_txt = " ".join(str(line or "").lower() for line in combat_log[-4:])
        log_tokens = ("detonated", "explosion", "explosive", "fireball", "supreme attack unleashed")
        if not (is_firearm and is_suppressed and not is_explosive):
            log_tokens = log_tokens + ("gunfire",)
        if any(tok in recent_txt for tok in log_tokens):
            noise = max(noise, 50)
    return min(50, max(0, noise))


def _resolve_venue_sound_transmission(session: Mapping[str, Any], location_node_id: str) -> str:
    sid = _safe_int(session.get("id") or session.get("session_id"), 0)
    nid = str(location_node_id or session.get("current_node_id") or "").strip()
    if sid <= 0 or not nid:
        return "open"
    try:
        edges = db.get_session_world_edges(sid) or ()
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return "open"
    relevant = [
        str(e.get("sound_transmission") or "open").strip().lower()
        for e in edges
        if isinstance(e, Mapping) and (e.get("from_node_id") == nid or (e.get("is_bidirectional", 1) != 0 and e.get("to_node_id") == nid))
    ]
    if not relevant:
        return "open"
    if "open" in relevant:
        return "open"
    if "muffled" in relevant:
        return "muffled"
    return "blocked"


def apply_combat_acoustic_alert(
    session: Any,
    action_noise: int,
    *,
    location_node_id: str = "",
    persist_db: bool = False,
) -> Optional[Dict[str, Any]]:
    """Raise venue acoustic alertness on loud combat (`action_noise >= 25`)."""
    noise_val = _safe_int(action_noise, 0)
    if not isinstance(session, dict) or noise_val < LOUD_COMBAT_NOISE_THRESHOLD:
        return None
    tx = _resolve_venue_sound_transmission(session, location_node_id)
    if tx == "blocked":
        return None
    st = apply_acoustic_alert_bump(
        session,
        sound_transmission=tx,
        action_noise=noise_val,
        cause="loud_combat",
    )
    if persist_db:
        sid = _safe_int(session.get("id") or session.get("session_id"), 0)
        if sid > 0:
            db.update_session(sid, stealth_state=dict(st))
    return {
        "noise": noise_val,
        "sound_transmission": tx,
        "detection_meter": _safe_int(st.get("detection_meter"), 0),
        "alert_level": str(st.get("alert_level") or "unaware"),
    }


def compute_break_free_chance(
    actor: Mapping[str, Any],
    target_enemy: Optional[Mapping[str, Any]] = None,
) -> int:
    """Single-source-of-truth escape chance for `Break Free` when Restrained."""
    def _stat(obj: Mapping[str, Any], key: str, default: int) -> int:
        stats = obj.get("stats") if isinstance(obj.get("stats"), Mapping) else {}
        col_map = {"STR": "str_", "AGI": "agi"}
        raw = stats.get(key)
        if raw is None:
            raw = obj.get(col_map.get(key, key.lower()))
        if raw is None:
            raw = obj.get(key)
        if raw is None:
            raw = obj.get(key.lower())
        return _safe_int(raw, default)

    p_str = _stat(actor, "STR", 5)
    p_agi = _stat(actor, "AGI", 5)
    m_str = _stat(target_enemy, "STR", 3) if isinstance(target_enemy, Mapping) else 3
    return max(20, min(95, 55 + (max(p_str, p_agi) - m_str) * 8))


def apply_combat_garment_and_composure_wear(
    session: Any,
    actor: Mapping[str, Any],
    *,
    damage_taken: int = 0,
    effective_max_hp: int = 0,
    damage_types: Sequence[str] = (),
    defeat_extracted: bool = False,
    has_combat_armor: bool = False,
    persist_db: bool = False,
) -> Optional[Dict[str, Any]]:
    """Update composure (`disheveled`/`exhausted`) and garments via `apply_garment_transition()`.

    Returns `None` when the hit does not qualify or when no composure/garment state actually changed.
    Combat armor protects against non-elemental heavy hits below 35% max HP (fire/acid always wear).
    """
    if not isinstance(session, dict) or not isinstance(actor, Mapping):
        return None

    dmg_val = _safe_int(damage_taken, 0)
    max_hp = max(0, _safe_int(effective_max_hp or actor.get("max_hp"), 0))
    dtype_set = {str(dt or "").strip().lower() for dt in (damage_types or ()) if str(dt or "").strip()}
    is_elem_wear = bool(dtype_set & _WEAR_DAMAGE_TYPES)
    heavy_ratio = 0.35 if (has_combat_armor and not is_elem_wear) else HEAVY_HIT_COMPOSURE_HP_RATIO
    is_heavy_hit = bool(max_hp > 0 and dmg_val >= max(1, int(round(max_hp * heavy_ratio))))
    if not (defeat_extracted or is_heavy_hit or is_elem_wear):
        return None

    actor_name = str(actor.get("name") or actor.get("character_name") or "").strip() or "Hero"
    phys = session.get("physical_state")
    if not isinstance(phys, dict):
        phys = {"actors": {}}
        session["physical_state"] = phys
    actors_map = phys.get("actors")
    if not isinstance(actors_map, dict):
        actors_map = {}
        phys["actors"] = actors_map

    existing_key, existing_rec = _find_actor_physical_record(session, actor)
    target_key = existing_key or actor_name
    rec = dict(existing_rec) if existing_rec else {}

    curr_comp = str(rec.get("composure") or COMPOSURE_COMPOSED).strip().lower()
    if defeat_extracted or curr_comp == COMPOSURE_EXHAUSTED:
        new_comp = COMPOSURE_EXHAUSTED
    else:
        new_comp = COMPOSURE_DISHEVELED
    changed = new_comp != curr_comp
    rec["composure"] = new_comp

    has_clothing = "clothing" in rec and isinstance(rec.get("clothing"), Mapping)
    has_legacy_garments = not has_clothing and isinstance(rec.get("garments"), Mapping)
    if has_clothing:
        garments = dict(rec["clothing"])
    elif has_legacy_garments:
        garments = dict(rec["garments"])
    else:
        garments = {}

    transitioned_garments: Dict[str, Any] = {}
    slots_to_wear: List[str] = [SLOT_OUTERWEAR, SLOT_TOP]
    if defeat_extracted or is_elem_wear:
        slots_to_wear.append(SLOT_BOTTOM)
    for slot in slots_to_wear:
        if slot in garments:
            raw_val = str(garments.get(slot) or "")
            if normalize_garment_state(raw_val) == STATE_WORN:
                orig_item = raw_val.strip() if raw_val.strip().lower() not in (STATE_WORN, "clothed", "on", "") else None
                updated_garments = apply_garment_transition(garments, slot, STATE_DISHEVELED, item_name=orig_item)
                if updated_garments != garments:
                    for k_g, v_g in updated_garments.items():
                        if garments.get(k_g) != v_g:
                            transitioned_garments[k_g] = v_g
                    garments = updated_garments
                    changed = True
    rec["clothing"] = dict(garments)
    if has_legacy_garments:
        rec["garments"] = dict(garments)
    if not changed:
        return None

    actors_map[target_key] = rec

    if persist_db:
        sid = _safe_int(session.get("id") or session.get("session_id"), 0)
        if sid > 0:
            try:
                upsert_actor_physical_state(
                    sid,
                    actor_name,
                    {"composure": new_comp, "actor_type": "player"},
                    garments=dict(transitioned_garments) if transitioned_garments else None,
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as err:
                log.warning("spatial_bridge garment persistence failed for %s: %s", actor_name, err)

    return {
        "actor": actor_name,
        "composure": new_comp,
        "garments": dict(transitioned_garments),
        "reason": "defeat_extracted" if defeat_extracted else ("elemental_wear" if is_elem_wear else "heavy_hit"),
    }


def is_session_realm_locked_down(session: Optional[Mapping[str, Any]]) -> bool:
    """Return True when the session's active realm enforces `lockdown_until_cleared` and is not pacified."""
    if not isinstance(session, Mapping):
        return False
    if session.get("lockdown_until_cleared") is True:
        return True
    active_realm = session.get("active_realm")
    if isinstance(active_realm, Mapping):
        if active_realm.get("lockdown_until_cleared") is True:
            return True
        if str(active_realm.get("exit_mode") or "") == "lockdown_until_cleared" and not active_realm.get("pacified"):
            return True
    realm_hud = session.get("realm_hud")
    if isinstance(realm_hud, Mapping):
        if realm_hud.get("lockdown_until_cleared") is True:
            return True
        if str(realm_hud.get("exit_mode") or "") == "lockdown_until_cleared" and not realm_hud.get("pacified"):
            return True

    sid = _safe_int(session.get("id") or session.get("session_id"), 0)
    curr_nid = str(session.get("current_node_id") or "").strip()
    if sid > 0 and curr_nid:
        try:
            from mechanics.world.locations.realms import get_realm_rules_for_node

            rules = get_realm_rules_for_node(sid, curr_nid)
            return bool(str(rules.get("exit_mode") or "") == "lockdown_until_cleared" and not rules.get("pacified"))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            return False
    return False


def resolve_combat_retreat(
    session: Any,
    from_node_id: str,
    previous_node_id: str = "",
    *,
    from_location: str = "",
) -> Dict[str, Any]:
    """Resolve graph-routed combat retreat destination honoring `lockdown_until_cleared`."""
    sess = session if isinstance(session, Mapping) else {}
    sid = _safe_int(sess.get("id") or sess.get("session_id"), 0)
    origin_nid = str(from_node_id or sess.get("current_node_id") or "").strip()
    origin_loc = str(from_location or sess.get("current_location") or "the battlefield").strip()
    prev_nid = str(previous_node_id or sess.get("previous_node_id") or "").strip()

    probe_sess = dict(sess)
    if origin_nid:
        probe_sess["current_node_id"] = origin_nid
    lockdown_blocked = is_session_realm_locked_down(probe_sess)

    dest_nid = origin_nid
    dest_loc = origin_loc
    if not lockdown_blocked and sid > 0 and origin_nid:
        try:
            r_nid, r_loc = resolve_flee_destination(sid, origin_nid, prev_nid or None)
            if r_nid:
                dest_nid = r_nid
            if r_loc:
                dest_loc = r_loc
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as err:
            log.warning("resolve_flee_destination failed for session %s: %s", sid, err)

    return {
        "from_location": origin_loc,
        "to_location": origin_loc if lockdown_blocked else (dest_loc or origin_loc or "nearby cover"),
        "to_node_id": origin_nid if lockdown_blocked else dest_nid,
        "lockdown_blocked": lockdown_blocked,
    }


def spatial_context_provider(
    session: Any,
    combatants: Sequence[Dict[str, Any]],
    enemies: Sequence[Dict[str, Any]],
    ctx: CombatContext,
    *,
    scenario_key: str = "",
    rng: Optional[random.Random] = None,
) -> None:
    """Hook 1 provider surfacing tiered Cover, Prone/Restrained posture, Low Light, and best cover prop."""
    _ = (scenario_key, rng)
    sess = session if isinstance(session, dict) else {}
    lang = _session_language(sess)
    cover_details = ctx.extra.setdefault("cover_details_by_actor", {})
    posture_map = ctx.extra.setdefault("posture_by_actor", {})

    for actor in list(combatants or ()) + list(enemies or ()):
        if not isinstance(actor, Mapping):
            continue
        scope = _actor_scope_label(actor)
        scope_slug = _slugify(scope)

        # 1. Cover (upgrades generic stealth cover chip into Light / Heavy Cover)
        cover_bonus = _safe_int(ctx.cover_by_actor.get(scope), 0)
        if actor in combatants:
            resolved_b, _ = _resolve_active_actor_cover_bonus(sess, actor)
            if resolved_b > 0:
                cover_bonus = resolved_b
            elif scope in ctx.cover_by_actor and resolved_b == 0:
                raw_rec = _get_raw_anchor_record(
                    sess,
                    user_id=actor.get("user_id"),
                    char_name=str(actor.get("name") or ""),
                )
                if raw_rec and not raw_rec.get("cover_active"):
                    ctx.cover_by_actor.pop(scope, None)
                    cover_bonus = 0

        if cover_bonus >= 2:
            c_info = resolve_cover_bonuses(cover_bonus)
            ctx.cover_by_actor[scope] = cover_bonus
            cover_details[scope] = c_info
            # Replace generic M1 cover chip with canonical Light / Heavy Cover chip
            ctx.modifier_chips = [
                ch for ch in ctx.modifier_chips
                if not (ch.id == f"stealth_cover_{scope_slug}" and ch.actor_scope == scope)
            ]
            tier_key = "cover_heavy" if c_info["tier"] == "heavy" else "cover_light"
            ctx.add_chip(
                CombatModifierChip(
                    id=f"spatial_cover_{scope_slug}",
                    source="spatial_bridge",
                    label_key=f"combat.mod.{tier_key}",
                    label_fallback=get_combat_bridge_label(f"mod.{tier_key}", lang),
                    stat="RANGED_EVA/DT",
                    delta=f"+{c_info['ranged_eva_bonus']}/+{c_info['ranged_dt_bonus']}",
                    tone="buff",
                    actor_scope=scope,
                )
            )

        # 2. Posture (Prone / Restrained INIT & EVA modifiers)
        posture = resolve_actor_posture_state(sess, actor)
        posture_map[scope] = posture
        if posture["is_prone"]:
            ctx.record_stat_delta(scope, "init_mod", PRONE_INIT_MOD)
            ctx.add_chip(
                CombatModifierChip(
                    id=f"spatial_prone_{scope_slug}",
                    source="spatial_bridge",
                    label_key="combat.mod.prone",
                    label_fallback=get_combat_bridge_label("mod.prone", lang),
                    stat="INIT",
                    delta=PRONE_INIT_MOD,
                    tone="debuff",
                    actor_scope=scope,
                )
            )
        if posture["is_restrained"]:
            ctx.record_stat_delta(scope, "init_mod", RESTRAINED_INIT_MOD)
            ctx.add_chip(
                CombatModifierChip(
                    id=f"spatial_restrained_{scope_slug}",
                    source="spatial_bridge",
                    label_key="combat.mod.restrained",
                    label_fallback=get_combat_bridge_label("mod.restrained", lang),
                    stat="INIT",
                    delta=RESTRAINED_INIT_MOD,
                    tone="debuff",
                    actor_scope=scope,
                )
            )

    # 3. Lighting concealment chip
    env_ctx = resolve_scene_environment_context(sess)
    raw_min = sess.get("current_minute")
    curr_min = _safe_int(raw_min, 720) if raw_min is not None else None
    light_mod = calculate_lighting_modifier(curr_min, env_ctx)
    ctx.extra["lighting_stealth_mod"] = int(light_mod)
    if light_mod > 0:
        ctx.add_chip(
            CombatModifierChip(
                id="spatial_low_light",
                source="spatial_bridge",
                label_key="combat.mod.low_light",
                label_fallback=get_combat_bridge_label("mod.low_light", lang),
                stat="VANISH",
                delta=int(light_mod),
                tone="buff",
                actor_scope="party",
            )
        )

    # 4. Best uncovered room cover prop for dynamic DEFENSIVE_GUARD
    lead_player = combatants[0] if combatants else {}
    lead_scope = _actor_scope_label(lead_player) if isinstance(lead_player, Mapping) else ""
    if not ctx.cover_by_actor.get(lead_scope):
        best_prop = resolve_best_room_cover_prop(sess, user_id=lead_player.get("user_id") if isinstance(lead_player, Mapping) else None)
        if best_prop is not None:
            ctx.extra["best_cover_prop"] = best_prop

    # 5. Surface acoustic alert chip if venue noise is already loud
    st_state = sess.get("stealth_state") if isinstance(sess.get("stealth_state"), Mapping) else {}
    if _safe_int(st_state.get("noise_level"), 0) >= LOUD_COMBAT_NOISE_THRESHOLD:
        ctx.add_chip(
            CombatModifierChip(
                id="spatial_acoustic_alert",
                source="spatial_bridge",
                label_key="combat.mod.acoustic_alert",
                label_fallback=get_combat_bridge_label("mod.acoustic_alert", lang),
                stat="ALERT",
                delta=_safe_int(st_state.get("detection_meter"), 0),
                tone="neutral",
                actor_scope="all",
            )
        )


def handle_spatial_combat_round_resolved(event: CombatRoundResolvedEvent) -> None:
    """Hook 2 subscriber tracking loud combat noise metadata without violating `persist_db=False`."""
    noise_raw = str(event.noise_level or "normal").strip().lower()
    if noise_raw not in ("loud", "gunfire", "explosion", "heavy_spell"):
        return
    log.debug(
        "spatial_bridge observed loud CombatRoundResolvedEvent (session=%s round=%s noise=%s)",
        event.session_id,
        event.round_number,
        noise_raw,
    )


def handle_spatial_combat_ended(event: CombatEndedEvent) -> None:
    """Hook 3 subscriber finalizing retreat routing, garment wear, and acoustic alerts on combat end."""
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
            log.warning("spatial_bridge could not load session %s: %s", sid, err)

    from mechanics.combat.simulation_room import is_session_in_combat_sim

    raw_snap_sp = report.get("_combat_enemies_snapshot") or report.get("enemies") or ()
    snap_enemies_sp = [e for e in raw_snap_sp if isinstance(e, Mapping)]
    if (
        report.get("is_combat_sim")
        or is_session_in_combat_sim(sess)
        or (snap_enemies_sp and all(e.get("is_combat_sim_enemy") for e in snap_enemies_sp))
    ):
        return

    lang = _session_language(sess)
    state = _get_spatial_bridge_state(sess)
    for t_imp in state.get("triggered_impacts") or ():
        if isinstance(t_imp, dict):
            _append_unique_world_impact(report, dict(t_imp))

    existing_ids = {
        str(i.get("id") or "")
        for i in (report.get("world_impacts") or ())
        if isinstance(i, Mapping)
    }

    if outcome == "retreat" and not isinstance(report.get("retreat"), Mapping):
        report["retreat"] = resolve_combat_retreat(
            sess,
            str(event.location_node_id or sess.get("current_node_id") or ""),
            str(sess.get("previous_node_id") or ""),
            from_location=str(sess.get("current_location") or ""),
        )

    wear_events = report.get("_combat_wear_events")
    wear_already_persisted = bool(report.get("_combat_wear_persisted"))
    if isinstance(wear_events, list) and wear_events:
        for w_ev in wear_events:
            if not isinstance(w_ev, Mapping):
                continue
            w_actor = str(w_ev.get("actor") or "").strip()
            if not w_actor:
                continue
            if persist_db and sid > 0 and not wear_already_persisted:
                try:
                    w_garms_raw = w_ev.get("garments")
                    w_garms = dict(w_garms_raw) if isinstance(w_garms_raw, Mapping) and w_garms_raw else None
                    upsert_actor_physical_state(
                        sid,
                        w_actor,
                        {"composure": str(w_ev.get("composure") or COMPOSURE_DISHEVELED), "actor_type": "player"},
                        garments=w_garms,
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception as err:
                    log.warning("spatial_bridge garment persistence failed for %s: %s", w_actor, err)
            _append_unique_world_impact(
                report,
                {
                    "id": f"garment_wear_{_slugify(w_actor)}",
                    "source": "spatial_bridge",
                    "label_key": "combat.impact.garment_wear",
                    "label_fallback": get_combat_bridge_label("impact.garment_wear", lang),
                    "actor": w_actor,
                    "composure": str(w_ev.get("composure") or COMPOSURE_DISHEVELED),
                },
            )
    elif outcome == "defeat_extracted":
        for p_row in report.get("party_summary") or ():
            if not isinstance(p_row, Mapping):
                continue
            p_name = str(p_row.get("name") or "").strip()
            if not p_name:
                continue
            w_id = f"garment_wear_{_slugify(p_name)}"
            if w_id in existing_ids and not persist_db:
                continue
            wear_res = apply_combat_garment_and_composure_wear(
                sess,
                {"name": p_name, "max_hp": _safe_int(p_row.get("max_hp"), 100)},
                damage_taken=_safe_int(p_row.get("damage_taken"), 0),
                effective_max_hp=_safe_int(p_row.get("max_hp"), 100),
                defeat_extracted=True,
                persist_db=persist_db,
            )
            if wear_res is not None and w_id not in existing_ids:
                _append_unique_world_impact(
                    report,
                    {
                        "id": w_id,
                        "source": "spatial_bridge",
                        "label_key": "combat.impact.garment_wear",
                        "label_fallback": get_combat_bridge_label("impact.garment_wear", lang),
                        "actor": p_name,
                        "composure": wear_res["composure"],
                    },
                )

    max_noise = max(
        _safe_int(state.get("max_noise_level"), 0),
        _safe_int(report.get("_combat_max_noise_level"), 0),
    )
    if max_noise >= LOUD_COMBAT_NOISE_THRESHOLD:
        carried_st = report.get("_combat_stealth_state")
        if persist_db and sid > 0 and isinstance(carried_st, Mapping):
            db.update_session(sid, stealth_state=dict(carried_st))
            if "acoustic_alert" not in existing_ids:
                _append_unique_world_impact(
                    report,
                    {
                        "id": "acoustic_alert",
                        "source": "spatial_bridge",
                        "label_key": "combat.impact.acoustic_alert",
                        "label_fallback": get_combat_bridge_label("impact.acoustic_alert", lang),
                        "noise": max_noise,
                    },
                )
        elif "acoustic_alert" not in existing_ids or persist_db:
            alert_res = apply_combat_acoustic_alert(
                sess,
                max_noise,
                location_node_id=str(event.location_node_id or sess.get("current_node_id") or ""),
                persist_db=persist_db,
            )
            if alert_res is not None and "acoustic_alert" not in existing_ids:
                _append_unique_world_impact(
                    report,
                    {
                        "id": "acoustic_alert",
                        "source": "spatial_bridge",
                        "label_key": "combat.impact.acoustic_alert",
                        "label_fallback": get_combat_bridge_label("impact.acoustic_alert", lang),
                        "noise": alert_res["noise"],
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


def register_spatial_bridge() -> None:
    """Idempotently register Pack B Hook 1 provider and Hook 2/3 subscribers."""
    register_context_provider("spatial_bridge", spatial_context_provider)
    _subscribe_bridge_handler(CombatRoundResolvedEvent, handle_spatial_combat_round_resolved)
    _subscribe_bridge_handler(CombatEndedEvent, handle_spatial_combat_ended)


__all__ = [
    "HEAVY_COVER_RANGED_DT_BONUS",
    "HEAVY_COVER_RANGED_EVA_BONUS",
    "HEAVY_HIT_COMPOSURE_HP_RATIO",
    "LIGHT_COVER_RANGED_DT_BONUS",
    "LIGHT_COVER_RANGED_EVA_BONUS",
    "LOUD_COMBAT_NOISE_THRESHOLD",
    "PRONE_INIT_MOD",
    "PRONE_MELEE_EVA_MOD",
    "PRONE_RANGED_EVA_MOD",
    "RESTRAINED_EVA_MOD",
    "RESTRAINED_INIT_MOD",
    "anchor_actor_cover",
    "apply_combat_acoustic_alert",
    "apply_combat_garment_and_composure_wear",
    "classify_combat_action_noise",
    "clear_actor_cover",
    "compute_break_free_chance",
    "compute_combat_vanish_odds",
    "compute_effective_cover_modifiers",
    "handle_spatial_combat_ended",
    "handle_spatial_combat_round_resolved",
    "is_session_realm_locked_down",
    "register_spatial_bridge",
    "resolve_actor_posture_state",
    "resolve_attack_range_band",
    "resolve_best_room_cover_prop",
    "resolve_combat_retreat",
    "resolve_cover_bonuses",
    "spatial_context_provider",
]
