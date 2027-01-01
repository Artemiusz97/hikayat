"""Deterministic Intimate Choreography, Posture Coherence Engine & Dynamic Action Resolver.

Belongs here: choreography matrices, compatibility classes, multi-partner posture/action sync, and non-intimate player action fallback.
Does not belong here: SQLite persistence (`db/`), REST enrichment (`api/`), or UI formatting (`web/src/`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

# Compatibility classes for coarse physical height/plane checks
_UPRIGHT_TOKENS: Tuple[str, ...] = ("standing", "leaning against wall", "pressed against wall", "pacing")
_ELEVATED_TOKENS: Tuple[str, ...] = (
    "seated", "sitting", "straddling", "on lap", "perched", "bent over",
    "leaning back", "leaning over", "leaning close", "maintaining manual rhythm",
)
_LOW_TOKENS: Tuple[str, ...] = ("kneeling", "crouching", "squatting", "on hands and knees", "on all fours")
_HORIZONTAL_TOKENS: Tuple[str, ...] = (
    "lying", "reclining", "supine", "prone", "side-by-side", "side by side",
    "resting", "head-to-foot", "trembling from aftershocks", "aftershocks",
    "catching breath", "spent", "sleeping", "in embrace", "holding all of", "holding both",
)

# Act -> variant -> (player_action, player_posture, partner_action, partner_posture, secondary_action, secondary_posture)
INTIMATE_CHOREOGRAPHY_MATRIX: Dict[str, Dict[str, Tuple[str, str, str, str, str, str]]] = {
    "oral_give": {
        "default": ("Giving oral", "Kneeling between thighs", "Receiving oral", "Lying on back", "Watching closely", "Seated nearby"),
        "standing": ("Giving oral", "Kneeling before partner", "Receiving oral", "Standing", "Watching closely", "Standing nearby"),
        "seated": ("Giving oral", "Kneeling between thighs", "Receiving oral", "Seated upright", "Watching closely", "Seated nearby"),
        "wall": ("Giving oral", "Kneeling before partner", "Receiving oral", "Leaning against wall", "Watching closely", "Standing nearby"),
    },
    "oral_receive": {
        "default": ("Receiving oral", "Lying on back", "Giving oral", "Kneeling between thighs", "Caressing closely", "Reclining beside"),
        "standing": ("Receiving oral", "Standing", "Giving oral", "Kneeling before partner", "Caressing from behind", "Standing close"),
        "seated": ("Receiving oral", "Seated upright", "Giving oral", "Kneeling between thighs", "Caressing closely", "Seated nearby"),
        "wall": ("Receiving oral", "Leaning against wall", "Giving oral", "Kneeling before partner", "Watching closely", "Standing nearby"),
    },
    "oral_mutual": {
        "default": ("Mutual oral", "Lying head-to-foot", "Mutual oral", "Lying head-to-foot", "Caressing closely", "Reclining beside"),
    },
    "manual_give": {
        "default": ("Using hands", "Leaning close beside partner", "Receiving manual", "Lying on back", "Watching closely", "Seated nearby"),
        "seated": ("Using hands", "Seated beside partner", "Receiving manual", "Seated upright", "Watching closely", "Seated nearby"),
        "standing": ("Using hands", "Standing close", "Receiving manual", "Standing close", "Watching closely", "Standing nearby"),
    },
    "manual_receive": {
        "default": ("Receiving manual", "Lying on back", "Using hands", "Leaning close beside partner", "Caressing closely", "Reclining beside"),
        "seated": ("Receiving manual", "Seated upright", "Using hands", "Seated beside partner", "Caressing closely", "Seated nearby"),
        "standing": ("Receiving manual", "Standing close", "Using hands", "Standing close", "Watching closely", "Standing nearby"),
    },
    "penetrative": {
        "default": ("Moving together", "Leaning over partner", "Moving together", "Lying on back", "Caressing closely", "Reclining beside"),
        "missionary": ("Moving together", "Leaning over partner", "Moving together", "Lying on back", "Caressing closely", "Reclining beside"),
        "cowgirl": ("Holding hips", "Lying on back", "Riding on top", "Straddling lap", "Watching closely", "Seated nearby"),
        "from_behind": ("Thrusting from behind", "Kneeling behind partner", "Taking from behind", "On hands and knees", "Kissing from front", "Kneeling ahead"),
        "spooning": ("Thrusting from behind", "Lying on side behind partner", "Taking from side", "Lying on side pressed back", "Caressing closely", "Lying facing"),
        "seated_lap": ("Holding hips", "Seated upright", "Riding on lap", "Straddling lap", "Caressing closely", "Seated beside"),
        "standing": ("Moving together", "Standing close", "Pressed close", "Leaning against wall", "Watching closely", "Standing nearby"),
        "wall": ("Moving together", "Standing close", "Pressed close", "Leaning against wall", "Watching closely", "Standing nearby"),
    },
    "anal_give": {
        "default": ("Anal intercourse", "Kneeling behind partner", "Receiving anal", "On hands and knees", "Kissing from front", "Kneeling ahead"),
        "from_behind": ("Anal intercourse", "Kneeling behind partner", "Receiving anal", "On hands and knees", "Kissing from front", "Kneeling ahead"),
        "spooning": ("Anal intercourse", "Lying on side behind partner", "Receiving anal", "Lying on side pressed back", "Caressing closely", "Lying facing"),
    },
    "anal_receive": {
        "default": ("Receiving anal", "On hands and knees", "Giving anal", "Kneeling behind partner", "Caressing closely", "Reclining ahead"),
        "from_behind": ("Receiving anal", "On hands and knees", "Giving anal", "Kneeling behind partner", "Caressing closely", "Reclining ahead"),
    },
    "self_pleasure_player": {
        "default": ("Self-pleasure", "Reclining", "Watching closely", "Seated nearby", "Watching closely", "Seated nearby"),
        "seated": ("Self-pleasure", "Seated upright", "Watching closely", "Seated nearby", "Watching closely", "Seated nearby"),
        "standing": ("Self-pleasure", "Standing", "Watching closely", "Standing nearby", "Watching closely", "Standing nearby"),
    },
    "self_pleasure_partner": {
        "default": ("Watching closely", "Seated nearby", "Self-pleasure", "Reclining", "Watching closely", "Seated nearby"),
        "seated": ("Watching closely", "Seated nearby", "Self-pleasure", "Seated upright", "Watching closely", "Seated nearby"),
    },
    "self_pleasure_mutual": {
        "default": ("Self-pleasure together", "Reclining facing", "Self-pleasure together", "Reclining facing", "Watching closely", "Seated nearby"),
        "seated": ("Self-pleasure together", "Seated facing", "Self-pleasure together", "Seated facing", "Watching closely", "Seated nearby"),
    },
    "foreplay_nongenital": {
        "default": ("Kissing and caressing", "Reclining close", "Kissing and caressing", "Reclining close", "Caressing closely", "Reclining beside"),
        "standing": ("Kissing and touching", "Standing close", "Kissing and touching", "Standing close", "Watching closely", "Standing nearby"),
        "seated": ("Kissing and touching", "Seated upright", "Kissing and touching", "Straddling lap", "Watching closely", "Seated nearby"),
        "embrace_standing": ("Kissing and touching", "Standing close", "Kissing and touching", "Standing close", "Watching closely", "Standing nearby"),
        "seated_lap": ("Kissing and touching", "Seated upright", "Kissing and touching", "Straddling lap", "Watching closely", "Seated nearby"),
        "reclining_foreplay": ("Kissing and caressing", "Reclining close", "Kissing and caressing", "Reclining close", "Caressing closely", "Reclining beside"),
    },
    "aftercare": {
        "default": ("Cuddling in aftercare", "Resting in embrace", "Resting in aftercare", "Resting close in embrace", "Resting close", "Resting beside"),
    },
}

_SURFACE_BEARING_ACTS = frozenset({
    "oral_give",
    "oral_receive",
    "oral_mutual",
    "manual_give",
    "manual_receive",
    "penetrative",
    "anal_give",
    "anal_receive",
    "self_pleasure_player",
    "self_pleasure_partner",
    "self_pleasure_mutual",
    "foreplay_nongenital",
    "aftercare",
})

# Allowed plane combinations `(player_plane, partner_plane)` per act_type
_COMPATIBLE_PLANE_PAIRS: Dict[str, Set[Tuple[str, str]]] = {
    "oral_give": {("low", "horizontal"), ("low", "elevated"), ("low", "upright")},
    "oral_receive": {("horizontal", "low"), ("elevated", "low"), ("upright", "low")},
    "oral_mutual": {("horizontal", "horizontal")},
    "manual_give": {("horizontal", "horizontal"), ("elevated", "horizontal"), ("elevated", "elevated"), ("upright", "upright"), ("low", "horizontal"), ("low", "elevated")},
    "manual_receive": {("horizontal", "horizontal"), ("horizontal", "elevated"), ("elevated", "elevated"), ("upright", "upright"), ("horizontal", "low"), ("elevated", "low")},
    "penetrative": {("horizontal", "horizontal"), ("elevated", "horizontal"), ("horizontal", "elevated"), ("low", "low"), ("elevated", "elevated"), ("upright", "upright")},
    "anal_give": {("low", "low"), ("horizontal", "horizontal"), ("upright", "upright"), ("upright", "elevated")},
    "anal_receive": {("low", "low"), ("horizontal", "horizontal"), ("upright", "upright"), ("elevated", "upright")},
    "self_pleasure_player": {("horizontal", "elevated"), ("horizontal", "horizontal"), ("horizontal", "upright"), ("elevated", "elevated"), ("elevated", "upright"), ("upright", "upright"), ("upright", "elevated")},
    "self_pleasure_partner": {("elevated", "horizontal"), ("horizontal", "horizontal"), ("upright", "horizontal"), ("elevated", "elevated"), ("upright", "elevated"), ("upright", "upright"), ("elevated", "upright")},
    "self_pleasure_mutual": {("horizontal", "horizontal"), ("elevated", "elevated"), ("upright", "upright")},
    "foreplay_nongenital": {("horizontal", "horizontal"), ("elevated", "elevated"), ("upright", "upright"), ("elevated", "horizontal"), ("horizontal", "elevated"), ("low", "horizontal"), ("horizontal", "low")},
    "aftercare": {("horizontal", "horizontal"), ("elevated", "elevated")},
}


def classify_posture_plane(posture: str) -> str:
    """Classify a posture string into 'upright', 'elevated', 'low', or 'horizontal'."""
    low = str(posture or "").strip().lower()
    if not low:
        return ""
    if any(tok in low for tok in _LOW_TOKENS):
        return "low"
    if any(tok in low for tok in _HORIZONTAL_TOKENS):
        return "horizontal"
    if any(tok in low for tok in _ELEVATED_TOKENS):
        return "elevated"
    if any(tok in low for tok in _UPRIGHT_TOKENS):
        return "upright"
    return ""


def _resolve_variant_key(act_norm: str, scene_position: str = "", action_str: str = "") -> str:
    pos_l = str(scene_position or "").strip().lower()
    txt = str(action_str or "").strip().lower()
    variants = INTIMATE_CHOREOGRAPHY_MATRIX.get(act_norm) or {}
    if pos_l in variants:
        return pos_l
    if any(k in txt for k in ("against the wall", "against wall", "pinned against wall")):
        if "wall" in variants:
            return "wall"
    if any(k in txt for k in ("standing", "on your feet", "on feet")):
        if "standing" in variants:
            return "standing"
    if any(k in txt for k in ("seated", "sitting", "couch", "sofa", "chair", "bench", "lap")):
        if "seated_lap" in variants and "lap" in txt:
            return "seated_lap"
        if "seated" in variants:
            return "seated"
    if "cowgirl" in pos_l or any(k in txt for k in ("cowgirl", "riding", "on top")):
        if "cowgirl" in variants:
            return "cowgirl"
    if "behind" in pos_l or any(k in txt for k in ("from behind", "doggy", "hands and knees")):
        if "from_behind" in variants:
            return "from_behind"
    if "spoon" in pos_l or "spoon" in txt:
        if "spooning" in variants:
            return "spooning"
    return "default"


def resolve_choreography_variant(
    act_type: str,
    scene_position: str = "",
    action_str: str = "",
    surface: str = "",
) -> Tuple[str, str, str, str, str, str]:
    """Return `(player_action, player_posture, partner_action, partner_posture, secondary_action, secondary_posture)`."""
    act_norm = str(act_type or "").strip().lower()
    if act_norm == "intercourse":
        act_norm = "penetrative"
    elif act_norm == "cuddle":
        act_norm = "aftercare"
    variants = INTIMATE_CHOREOGRAPHY_MATRIX.get(act_norm) or INTIMATE_CHOREOGRAPHY_MATRIX["foreplay_nongenital"]
    vkey = _resolve_variant_key(act_norm, scene_position=scene_position, action_str=action_str)
    p_act, p_pos, n_act, n_pos, s_act, s_pos = variants.get(vkey) or variants["default"]
    surf = str(surface or "").strip()
    if surf and act_norm in _SURFACE_BEARING_ACTS:
        if classify_posture_plane(p_pos) in ("horizontal", "low") and " on " not in p_pos.lower():
            p_pos = f"{p_pos} on {surf}"
        if classify_posture_plane(n_pos) in ("horizontal", "low") and " on " not in n_pos.lower():
            n_pos = f"{n_pos} on {surf}"
    return (p_act, p_pos, n_act, n_pos, s_act, s_pos)


_STAGE_NAME_ACTIONS = frozenset({"foreplay", "intercourse"})


def _needs_action_fill(raw: Any) -> bool:
    s = str(raw or "").strip()
    return (not s) or (s.lower() in _STAGE_NAME_ACTIONS)


def _is_protected_climax_or_aftercare_posture(raw: Any) -> bool:
    low = str(raw or "").strip().lower()
    return any(tok in low for tok in ("aftershocks", "in aftercare", "shared aftercare", "holding all of", "holding both"))


def reconcile_choreography_coherence(
    physical_state: Dict[str, Any],
    *,
    player_key: str,
    partner_keys: List[str],
    act_type: str,
    scene_position: str = "",
    contact_surface: str = "",
    action_str: str = "",
    meta_pose_actors: Optional[Set[str]] = None,
) -> bool:
    """Ensure coherent action/posture across player and ALL active partners (preserving compatible dynamic LLM pairs)."""
    if not isinstance(physical_state, dict):
        return False
    actors = physical_state.get("actors")
    if not isinstance(actors, dict) or not actors:
        return False
    act_norm = str(act_type or "").strip().lower()
    if act_norm in ("", "none"):
        return False
    if act_norm == "intercourse":
        act_norm = "penetrative"
    elif act_norm == "cuddle":
        act_norm = "aftercare"

    p_act, p_pos, n_act, n_pos, s_act, s_pos = resolve_choreography_variant(
        act_norm,
        scene_position=scene_position,
        action_str=action_str,
        surface=contact_surface,
    )
    meta_low = {str(k or "").strip().lower() for k in (meta_pose_actors or set()) if str(k or "").strip()}
    flow = physical_state.get("intimacy_flow") if isinstance(physical_state.get("intimacy_flow"), dict) else {}
    raw_partner_stages = flow.get("partner_stages") if isinstance(flow.get("partner_stages"), dict) else {}
    partner_stages = {
        str(k or "").strip().lower(): str(v or "").strip().upper()
        for k, v in raw_partner_stages.items()
        if str(k or "").strip()
    }

    p_entry = actors.get(player_key) if player_key in actors and isinstance(actors.get(player_key), dict) else None
    primary_key = partner_keys[0] if partner_keys else ""
    n_entry = actors.get(primary_key) if primary_key in actors and isinstance(actors.get(primary_key), dict) else None
    primary_stage = partner_stages.get(primary_key.strip().lower(), "") if primary_key else ""
    primary_is_s6_non_aftercare = bool(primary_stage == "S6" and act_norm != "aftercare")

    changed = False
    p_has_meta = bool(player_key and player_key.strip().lower() in meta_low)
    n_has_meta = bool(primary_key and primary_key.strip().lower() in meta_low)

    if primary_is_s6_non_aftercare and n_entry is not None:
        if not n_has_meta:
            n_entry["posture"] = f"Resting close on {contact_surface}" if contact_surface else "Resting close"
        n_entry["current_action"] = "Resting in aftercare"
        changed = True
        if p_entry is not None:
            if not p_has_meta or not classify_posture_plane(str(p_entry.get("posture") or "")):
                p_entry["posture"] = p_pos
                changed = True
            if _needs_action_fill(p_entry.get("current_action")):
                p_entry["current_action"] = p_act
                changed = True
    elif p_entry is not None and n_entry is not None:
        p_plane = classify_posture_plane(str(p_entry.get("posture") or ""))
        n_plane = classify_posture_plane(str(n_entry.get("posture") or ""))
        allowed_pairs = _COMPATIBLE_PLANE_PAIRS.get(act_norm) or set()
        planes_ok = bool(p_plane and n_plane and (not allowed_pairs or (p_plane, n_plane) in allowed_pairs))

        if p_has_meta and n_has_meta and planes_ok:
            # Preserve compatible dynamic LLM postures verbatim; fill missing or stage-name actions only
            if _needs_action_fill(p_entry.get("current_action")):
                p_entry["current_action"] = p_act
                changed = True
            if _needs_action_fill(n_entry.get("current_action")):
                n_entry["current_action"] = n_act
                changed = True
        elif p_has_meta and not n_has_meta and p_plane:
            if not planes_ok:
                n_fb_plane = classify_posture_plane(n_pos)
                if not allowed_pairs or (p_plane, n_fb_plane) in allowed_pairs:
                    n_entry["posture"] = n_pos
                    changed = True
                else:
                    if not _is_protected_climax_or_aftercare_posture(p_entry.get("posture")):
                        p_entry["posture"] = p_pos
                        changed = True
                    if not _is_protected_climax_or_aftercare_posture(n_entry.get("posture")):
                        n_entry["posture"] = n_pos
                        changed = True
            if _needs_action_fill(p_entry.get("current_action")):
                p_entry["current_action"] = p_act
            n_entry["current_action"] = n_act
            changed = True
        elif n_has_meta and not p_has_meta and n_plane:
            if not planes_ok:
                p_fb_plane = classify_posture_plane(p_pos)
                if not allowed_pairs or (p_fb_plane, n_plane) in allowed_pairs:
                    p_entry["posture"] = p_pos
                    changed = True
                else:
                    if not _is_protected_climax_or_aftercare_posture(p_entry.get("posture")):
                        p_entry["posture"] = p_pos
                        changed = True
                    if not _is_protected_climax_or_aftercare_posture(n_entry.get("posture")):
                        n_entry["posture"] = n_pos
                        changed = True
            if _needs_action_fill(n_entry.get("current_action")):
                n_entry["current_action"] = n_act
            p_entry["current_action"] = p_act
            changed = True
        else:
            p_cur_pos = str(p_entry.get("posture") or "").strip().lower()
            n_cur_pos = str(n_entry.get("posture") or "").strip().lower()
            if (not _is_protected_climax_or_aftercare_posture(p_entry.get("posture"))) and (
                not planes_ok or p_cur_pos in ("", "standing", "standing nearby")
            ):
                p_entry["posture"] = p_pos
                changed = True
            if (not _is_protected_climax_or_aftercare_posture(n_entry.get("posture"))) and (
                not planes_ok or n_cur_pos in ("", "standing", "standing nearby")
            ):
                n_entry["posture"] = n_pos
                changed = True
            p_entry["current_action"] = p_act
            n_entry["current_action"] = n_act
            changed = True
    elif p_entry is not None:
        # Solo mode self-pleasure or single-actor update
        if not p_has_meta or not classify_posture_plane(str(p_entry.get("posture") or "")):
            p_entry["posture"] = p_pos
            changed = True
        if _needs_action_fill(p_entry.get("current_action")) or act_norm.startswith("self_pleasure"):
            p_entry["current_action"] = p_act
            changed = True

    # Sync secondary partners (2nd/3rd+) so they never stay frozen at "Standing nearby" or pulled in from S0-S2
    for sec_key in partner_keys[1:]:
        s_entry = actors.get(sec_key)
        if not isinstance(s_entry, dict):
            continue
        sec_stage = partner_stages.get(sec_key.strip().lower(), "")
        sec_has_meta = sec_key.strip().lower() in meta_low
        if sec_stage == "S6":
            if not sec_has_meta:
                s_entry["posture"] = f"Resting close on {contact_surface}" if contact_surface else "Resting close"
            s_entry["current_action"] = "Resting in aftercare"
            changed = True
        elif sec_stage in ("S0", "S1", "S2"):
            if not sec_has_meta and _needs_action_fill(s_entry.get("current_action")):
                s_entry["current_action"] = "Watching closely"
                if not str(s_entry.get("posture") or "").strip():
                    s_entry["posture"] = "Seated nearby"
                changed = True
        elif not sec_has_meta:
            cur_s_pos = str(s_entry.get("posture") or "").strip().lower()
            if not cur_s_pos or cur_s_pos in ("standing", "standing nearby", "nearby"):
                s_entry["posture"] = f"{s_pos} on {contact_surface}" if (contact_surface and classify_posture_plane(s_pos) == "horizontal") else s_pos
            s_entry["current_action"] = s_act
            changed = True
        elif _needs_action_fill(s_entry.get("current_action")):
            s_entry["current_action"] = s_act
            changed = True

    return changed


def resolve_non_intimate_player_action(
    actions: Optional[List[Any]] = None,
    *,
    is_combat: bool = False,
    combat_target: str = "",
    is_stealth: bool = False,
    cover_active: bool = False,
    dialogue_partners: Optional[List[str]] = None,
    llm_action: str = "",
) -> str:
    """Resolve concise player action label outside active intimacy (dynamic LLM preferred, deterministic fallback)."""
    dyn = str(llm_action or "").replace("[", " ").replace("]", " ").strip()
    if dyn and dyn.lower() not in ("none", "null", "n/a", "-", "idle", "standing"):
        return dyn[:80]
    if is_combat:
        tgt = str(combat_target or "").strip()
        return f"Fighting {tgt}" if tgt else "In combat"
    if cover_active:
        return "Taking cover"
    if is_stealth:
        return "Sneaking"
    for a in (actions or []):
        if not isinstance(a, Mapping):
            continue
        ri = a.get("resolved_intent") if isinstance(a.get("resolved_intent"), Mapping) else {}
        intent_l = str(ri.get("intent") or a.get("intent") or "").strip().lower()
        sub_l = str(ri.get("sub_intent") or a.get("sub_intent") or "").strip().lower()
        if sub_l == "hide":
            return "Hiding"
        if intent_l == "rest_sleep":
            return "Resting"
        if intent_l == "investigate_clue":
            return "Investigating"
        if intent_l == "area_scout":
            return "Scouting"
        if intent_l == "inspect_board":
            return "Examining"
        if intent_l == "merchant_trade":
            return "Trading"
        if intent_l == "attend_class":
            return "In class"
        if intent_l == "take_term_exam":
            return "Taking exam"
        if intent_l == "movement":
            return "Exploring"
    dps = [str(n).strip() for n in (dialogue_partners or []) if str(n).strip()]
    if dps:
        if len(dps) == 1:
            return f"Talking with {dps[0]}"
        if len(dps) == 2:
            return f"Talking with {dps[0]} & {dps[1]}"
        return f"Talking with {dps[0]} + {len(dps) - 1}"
    return "Exploring"


__all__ = [
    "INTIMATE_CHOREOGRAPHY_MATRIX",
    "classify_posture_plane",
    "reconcile_choreography_coherence",
    "resolve_choreography_variant",
    "resolve_non_intimate_player_action",
]
