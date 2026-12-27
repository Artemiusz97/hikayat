"""Pure Layer-2 Social Scandal & Taboo Engine.

Belongs here: deterministic classification of sensitive/taboo romantic pairs
(`kin_taboo`, `authority_taboo`, `rival_faction_taboo`, `infidelity_taboo`),
two-stage exposure transitions (`secret` -> `witnessed` -> `exposed`), witness
hush/silence resolution, stigma decay windows, trait-scaled witness reactions,
and compact prompt directives. Does not belong here: SQLite queries (`db/`),
turn orchestration (`game_engine/`), or delivery adapters (`api/`).
"""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

from mechanics.social.factions.hierarchy.resolver import (
    _are_factions_rival,
    resolve_social_standing,
)

SCANDAL_TYPES: tuple[str, ...] = (
    "kin_taboo",
    "authority_taboo",
    "rival_faction_taboo",
    "infidelity_taboo",
)

HOT_DECAY_DAYS: dict[str, int] = {
    "kin_taboo": 21,
    "authority_taboo": 14,
    "rival_faction_taboo": 14,
    "infidelity_taboo": 14,
}

_PRIVACY_ORDER: dict[str, int] = {
    "public": 0,
    "discreet": 1,
    "private": 2,
}

_CONDEMN_TRAITS: frozenset[str] = frozenset({
    "honorable", "proud", "commanding", "diligent", "perfectionist", "guarded", "stoic",
})
_GOSSIP_TRAITS: frozenset[str] = frozenset({
    "cynical", "mischievous", "strategic", "competitive", "outgoing",
})
_KIN_REFUSAL_TRAITS: frozenset[str] = frozenset({
    "honorable", "diligent", "guarded",
})


def _extract_trait_set(entity: Mapping[str, Any] | None) -> set[str]:
    if not isinstance(entity, Mapping):
        return set()
    bi = entity.get("basic_info") if isinstance(entity.get("basic_info"), Mapping) else {}
    raw = entity.get("unlocked_traits") or entity.get("traits") or bi.get("traits") or ()
    items = [t.strip() for t in raw.split(",")] if isinstance(raw, str) else list(raw)
    out: set[str] = set()
    for it in items:
        val = it.get("name") if isinstance(it, Mapping) else it
        clean = str(val or "").strip().lower().replace("-", "_").replace(" ", "_")
        if clean:
            out.add(clean)
    return out


def _extract_openness(entity: Mapping[str, Any] | None) -> str:
    if not isinstance(entity, Mapping):
        return "moderate"
    app = entity.get("appearance") if isinstance(entity.get("appearance"), Mapping) else {}
    bi = entity.get("basic_info") if isinstance(entity.get("basic_info"), Mapping) else {}
    raw = str(
        app.get("erotic_openness")
        or app.get("openness")
        or entity.get("erotic_openness")
        or entity.get("openness")
        or bi.get("openness")
        or "moderate"
    ).strip().lower()
    if any(k in raw for k in ("shameless", "lewd")):
        return "shameless"
    if any(k in raw for k in ("bold", "uninhibited")):
        return "bold"
    if any(k in raw for k in ("prude", "modest", "chaste")):
        return "prude"
    return "moderate"


def _canon_key(val: Any) -> str:
    if isinstance(val, Mapping):
        raw = val.get("person_key") or val.get("npc_id") or val.get("name") or ""
    else:
        raw = val or ""
    return str(raw).strip().lower().replace(" ", "_")


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def privacy_meets_requirement(venue_privacy: str, min_privacy: str) -> bool:
    v_lvl = _PRIVACY_ORDER.get(str(venue_privacy or "public").strip().lower(), 0)
    m_lvl = _PRIVACY_ORDER.get(str(min_privacy or "public").strip().lower(), 0)
    return v_lvl >= m_lvl


def classify_pair_scandal(
    session: Mapping[str, Any] | None,
    player_char: Mapping[str, Any] | None,
    npc: Mapping[str, Any] | None,
    *,
    factions: Optional[Sequence[Mapping[str, Any]]] = None,
    social_ties: Optional[Sequence[Mapping[str, Any]]] = None,
    kinship_relation: str = "",
) -> Optional[dict[str, Any]]:
    """Classifies whether a romantic/intimate player-NPC pairing triggers a scandal type."""
    if not isinstance(npc, Mapping):
        return None
    sess = session if isinstance(session, Mapping) else {}
    pc = player_char if isinstance(player_char, Mapping) else {"name": "Player"}
    scen = str(sess.get("scenario") or npc.get("scenario") or "")
    npc_traits = _extract_trait_set(npc)
    npc_open = _extract_openness(npc)
    npc_aff = _safe_int(npc.get("relationship_score", npc.get("affinity", 0)), 0)

    # 1. Adult sibling kinship taboo (strictest)
    if str(kinship_relation or "").strip().lower() == "sibling":
        refusal_active = (
            (npc_open == "prude" or bool(npc_traits & _KIN_REFUSAL_TRAITS))
            and npc_aff < 180
        )
        return {
            "scandal_type": "kin_taboo",
            "dc_surcharge": 6,
            "min_privacy": "private",
            "min_affinity": 120,
            "requires_player_initiation": True,
            "refusal_floor": refusal_active,
        }

    # 2. Authority taboo (student <-> faculty/principal, or same-faction subordinate <-> Tier 3+ superior)
    sp_st = resolve_social_standing(pc, factions=factions, scenario=scen, is_player=True)
    tg_st = resolve_social_standing(npc, factions=factions, scenario=scen, is_player=False)
    same_fac = bool(sp_st.faction_id and tg_st.faction_id and sp_st.faction_id.lower() == tg_st.faction_id.lower())
    is_school_faculty_pair = (
        tg_st.domain == "academic_civic"
        and not tg_st.is_student_leader
        and tg_st.authority_tier >= 3
        and str(sp_st.age_group or "").lower() == "teen"
    ) or (
        sp_st.domain == "academic_civic"
        and not sp_st.is_student_leader
        and sp_st.authority_tier >= 3
        and str(tg_st.age_group or "").lower() == "teen"
    )
    is_org_superior_pair = same_fac and (
        (tg_st.authority_tier >= 3 and tg_st.authority_tier > sp_st.authority_tier)
        or (sp_st.authority_tier >= 3 and sp_st.authority_tier > tg_st.authority_tier)
    )
    if is_school_faculty_pair or is_org_superior_pair:
        return {
            "scandal_type": "authority_taboo",
            "dc_surcharge": 4,
            "min_privacy": "discreet",
            "min_affinity": 60,
            "requires_player_initiation": False,
            "refusal_floor": False,
        }

    # 3. Rival faction taboo
    if _are_factions_rival(sp_st.faction_id, tg_st.faction_id, factions):
        return {
            "scandal_type": "rival_faction_taboo",
            "dc_surcharge": 3,
            "min_privacy": "public",
            "min_affinity": 40,
            "requires_player_initiation": False,
            "refusal_floor": False,
        }

    # 4. Infidelity taboo (either party has an active non-open partner other than each other)
    npc_key = _canon_key(npc)
    for t in (social_ties or ()):
        if not isinstance(t, Mapping):
            continue
        if str(t.get("status") or "active").lower() != "active":
            continue
        t_type = str(t.get("tie_type") or "").lower()
        if t_type not in ("dating", "engaged", "married"):
            continue
        pa = _canon_key(t.get("person_a_key"))
        pb = _canon_key(t.get("person_b_key"))
        other = pb if pa == "player" else (pa if pb == "player" else "")
        if other and other != npc_key:
            return {
                "scandal_type": "infidelity_taboo",
                "dc_surcharge": 3,
                "min_privacy": "discreet",
                "min_affinity": 40,
                "requires_player_initiation": False,
                "refusal_floor": False,
            }
        if npc_key and npc_key in (pa, pb) and "player" not in (pa, pb):
            return {
                "scandal_type": "infidelity_taboo",
                "dc_surcharge": 3,
                "min_privacy": "discreet",
                "min_affinity": 40,
                "requires_player_initiation": False,
                "refusal_floor": False,
            }

    return None


def evaluate_scandal_exposure(
    tie_meta: Mapping[str, Any] | None,
    witnesses: Sequence[Mapping[str, Any]] | None,
    *,
    venue_privacy: str = "public",
    current_day: int = 1,
    current_turn: int = 0,
    current_visibility: str = "secret",
) -> dict[str, Any]:
    """Transitions a taboo tie across `secret` -> `witnessed` -> `exposed`."""
    meta = dict(tie_meta or {})
    meta.pop("_turn_snapshots", None)
    w_list = [str(w).strip().lower() for w in (meta.get("witnessed_by") or ()) if str(w).strip()]
    h_list = [str(h).strip().lower() for h in (meta.get("hushed_by") or ()) if str(h).strip()]
    h_set = set(h_list)
    seen_w = set(w_list)
    newly_witnessed: list[str] = []

    for w_obj in (witnesses or ()):
        w_key = _canon_key(w_obj)
        if not w_key or w_key == "player":
            continue
        if w_key in h_set:
            continue
        if w_key not in seen_w:
            w_list.append(w_key)
            seen_w.add(w_key)
            newly_witnessed.append(w_key)

    unhushed_witnesses = [w for w in w_list if w not in h_set]
    priv_low = str(venue_privacy or "public").strip().lower()
    was_exposed = str(current_visibility or "").lower() == "exposed" or meta.get("exposed_day") is not None

    if was_exposed:
        vis = "exposed"
    elif unhushed_witnesses and (priv_low == "public" or len(unhushed_witnesses) >= 2):
        vis = "exposed"
    elif unhushed_witnesses:
        vis = "witnessed"
    else:
        vis = "secret"

    newly_exposed = (vis == "exposed" and not was_exposed)
    if newly_exposed:
        meta["exposed_day"] = max(1, _safe_int(current_day, 1))
        meta["exposed_turn"] = max(0, _safe_int(current_turn, 0))

    meta["witnessed_by"] = w_list
    meta["hushed_by"] = h_list
    return {
        "visibility": vis,
        "metadata": meta,
        "newly_exposed": newly_exposed,
        "newly_witnessed_by": newly_witnessed,
        "unhushed_witnesses": unhushed_witnesses,
    }


def resolve_hush_attempt(
    tie_meta: Mapping[str, Any] | None,
    witness_key: str,
    check_tier: str,
    *,
    current_day: int = 1,
    current_turn: int = 0,
) -> dict[str, Any]:
    """Resolves a player `hush_secret` attempt against a lone witness."""
    meta = dict(tie_meta or {})
    meta.pop("_turn_snapshots", None)
    w_key = _canon_key(witness_key)
    w_list = [str(w).strip().lower() for w in (meta.get("witnessed_by") or ()) if str(w).strip()]
    h_list = [str(h).strip().lower() for h in (meta.get("hushed_by") or ()) if str(h).strip()]
    tier_low = str(check_tier or "").strip().lower().replace(" ", "_")

    if tier_low in ("success", "crit_success", "critical_success"):
        if w_key and w_key not in h_list:
            h_list.append(w_key)
        meta["hushed_by"] = h_list
        meta["witnessed_by"] = w_list
        unhushed = [w for w in w_list if w not in set(h_list)]
        vis = "secret" if not unhushed else "witnessed"
        return {
            "visibility": vis,
            "metadata": meta,
            "hushed": True,
            "exposed": False,
            "backlash": False,
        }

    # Failure / Critical Failure triggers immediate exposure backlash
    meta["witnessed_by"] = w_list if (not w_key or w_key in w_list) else w_list + [w_key]
    meta["hushed_by"] = h_list
    meta["exposed_day"] = max(1, _safe_int(current_day, 1))
    meta["exposed_turn"] = max(0, _safe_int(current_turn, 0))
    return {
        "visibility": "exposed",
        "metadata": meta,
        "hushed": False,
        "exposed": True,
        "backlash": True,
    }


def compute_scandal_decay_state(
    tie_meta: Mapping[str, Any] | None,
    current_day: int,
) -> dict[str, Any]:
    """Returns whether an exposed scandal is still `hot` or has cooled to `lingering`."""
    meta = tie_meta if isinstance(tie_meta, Mapping) else {}
    sc_type = str(meta.get("scandal_type") or "").strip().lower()
    window = HOT_DECAY_DAYS.get(sc_type, 14)
    exp_day = meta.get("exposed_day")
    if exp_day is None:
        return {"phase": "secret", "is_hot": False, "days_remaining": 0, "dc_penalty": 0, "stigma_mult": 0.0}
    elapsed = max(0, _safe_int(current_day, 1) - _safe_int(exp_day, 1))
    if elapsed < window:
        return {
            "phase": "hot",
            "is_hot": True,
            "days_remaining": window - elapsed,
            "dc_penalty": 2,
            "stigma_mult": 1.0,
        }
    return {
        "phase": "lingering",
        "is_hot": False,
        "days_remaining": 0,
        "dc_penalty": 1,
        "stigma_mult": 0.5,
    }


def evaluate_witness_scandal_reaction(
    witness_npc: Mapping[str, Any] | None,
    scandal_type: str,
    exposure_stage: str,
    *,
    is_hot: bool = True,
) -> dict[str, Any]:
    """Computes trait-scaled witness reaction (condemn / gossip / warn) and faction rep penalty."""
    w = witness_npc if isinstance(witness_npc, Mapping) else {}
    traits = _extract_trait_set(w)
    openness = _extract_openness(w)
    bi = w.get("basic_info") if isinstance(w.get("basic_info"), Mapping) else {}
    role_low = str(w.get("role") or bi.get("role") or "").strip().lower()
    hh_low = str(w.get("household_role") or bi.get("household_role") or "").strip().lower()
    sc_low = str(scandal_type or "").strip().lower()
    w_name = str(w.get("name") or "Bystander").strip()

    is_authority_figure = any(k in role_low for k in ("teacher", "principal", "dean", "professor", "director", "parent")) or hh_low in ("father", "mother", "guardian")
    is_exposed = str(exposure_stage or "").lower() == "exposed"
    mult = 1.0 if is_hot else 0.5

    if openness == "prude" or (traits & _CONDEMN_TRAITS) or is_authority_figure:
        reaction_kind = "condemn"
        base_aff = -40 if sc_low == "kin_taboo" else -22
        dc_pen = 2 if is_hot else 1
        spreads_gossip = is_exposed
        prompt_cue = (
            f"{w_name} reacts with harsh, stern condemnation regarding the {sc_low.replace('_', ' ')} scandal."
        )
    elif traits & _GOSSIP_TRAITS:
        reaction_kind = "gossip"
        base_aff = -16 if sc_low == "kin_taboo" else -12
        dc_pen = 1 if is_hot else 0
        spreads_gossip = True
        prompt_cue = (
            f"{w_name} arches a sharp brow, clearly storing away this {sc_low.replace('_', ' ')} rumor to whisper around."
        )
    else:
        reaction_kind = "warn"
        base_aff = -12 if sc_low == "kin_taboo" else -8
        dc_pen = 0
        spreads_gossip = False
        prompt_cue = (
            f"{w_name} looks visibly shaken and urges discretion ('keep this behind closed doors')."
        )

    aff_delta = int(round(base_aff * mult))
    faction_rep_delta = 0
    if is_exposed and sc_low in ("authority_taboo", "rival_faction_taboo"):
        faction_rep_delta = -20 if is_hot else -10

    return {
        "reaction_kind": reaction_kind,
        "affinity_delta": aff_delta,
        "dc_penalty": dc_pen,
        "faction_rep_delta": faction_rep_delta,
        "spreads_gossip": spreads_gossip,
        "prompt_cue": prompt_cue,
    }


def build_scandal_prompt_block(
    present_npcs: Sequence[Any] | None,
    active_scandals: Sequence[Mapping[str, Any]] | None,
    current_day: int = 1,
) -> str:
    """Formats compact Z2/Z3 `[ACTIVE SECRET / SCANDAL]` cue strictly for relevant present NPCs."""
    if not active_scandals or not present_npcs:
        return ""
    present_keys = {_canon_key(n) for n in present_npcs if _canon_key(n)}
    if not present_keys:
        return ""

    lines: list[str] = []
    for sc in active_scandals:
        if not isinstance(sc, Mapping):
            continue
        p_key = _canon_key(sc.get("partner_key") or sc.get("partner_name"))
        p_name = str(sc.get("partner_name") or p_key).strip()
        vis = str(sc.get("visibility") or "secret").strip().lower()
        meta = sc.get("metadata") if isinstance(sc.get("metadata"), Mapping) else sc
        sc_type = str(meta.get("scandal_type") or "").strip().lower()
        if not sc_type:
            continue
        witnessed_by = {str(w).strip().lower() for w in (meta.get("witnessed_by") or ()) if w}
        hushed_by = {str(h).strip().lower() for h in (meta.get("hushed_by") or ()) if h}
        active_w_here = sorted((present_keys & witnessed_by) - hushed_by)
        partner_here = p_key in present_keys

        if vis == "secret" and partner_here and len(present_keys - {p_key}) > 0:
            lines.append(
                f"- SECRET ({sc_type.replace('_', ' ')} with {p_name}): Bystanders are present! "
                f"Both sides must keep appearances guarded and revert to formal/ordinary behavior until strictly alone."
            )
        elif vis == "witnessed" and active_w_here:
            w_disp = ", ".join(k.replace("_", " ").title() for k in active_w_here)
            lines.append(
                f"- WITNESSED SECRET ({sc_type.replace('_', ' ')} with {p_name}): {w_disp} knows and has NOT been hushed — "
                f"expect pointed glances, uneasy tension, or private confrontation."
            )
        elif vis == "exposed":
            decay = compute_scandal_decay_state(meta, current_day)
            tone = "fresh public scandal with harsh criticism and tense whispers" if decay["is_hot"] else "lingering whispered reputation"
            lines.append(
                f"- EXPOSED SCANDAL ({sc_type.replace('_', ' ')} with {p_name}, {decay['phase']}): Treat as {tone}."
            )

    if not lines:
        return ""
    return "[ACTIVE SECRET / SCANDAL]:\n" + "\n".join(lines[:4])
