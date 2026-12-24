"""Post-turn actor pose validation, micro-blocking/composure evolution, peer cues, and stage delta resolution.

Belongs here: `apply_llm_actor_pose_micro_updates`, `update_stage_blocking_and_composure_post_turn`,
`format_ring2_attentive_peer_cues`, and `resolve_post_turn_stage_delta`.
Does not belong here: pre-turn movement/presence staging (`pre_turn.py`, `destination_resolver.py`, `presence_staging.py`).
"""
from __future__ import annotations

from typing import Any, Optional

import db
from game_engine.core import _get_npc_name
from mechanics.characters.persona.actor_card import derive_initial_micro_blocking
from mechanics.social.relationships.relationships_engine import safe_get_contacts
from mechanics.world.locations import (
    RESERVED_STAGE_STATE_KEYS,
    humanize_focal_point,
    resolve_player_actor_key,
)
from mechanics.world.presence.schedules import get_time_block_key
from mechanics.world.presence.schedule_blocks import get_detailed_npc_time_phase

from .helpers import _resolve_anchor_char_name, _session_has_world_nodes


def apply_llm_actor_pose_micro_updates(
    session: dict,
    actor_poses: dict | None,
    *,
    actions: list | None = None,
    stage_npcs: list | None = None,
    party: list | None = None,
    detailed_props: list[dict] | None = None,
    player_has_structured_anchor: bool = False,
    anchored_actor_keys: Any = None,
    target_node_id: Optional[str] = None,
    location_changed: bool = False,
) -> dict[str, Any]:
    """
    Validates LLM `actor_poses` (`anchor_prop`, `proximity`) against room props and present `stage_npcs`:
    - Player `anchor_prop` applies per actor only when Priority 1 (`target_prop_slug` or prose/step-out anchor) did not already lock that actor.
    - Origin-room props echoed during travel are rejected rather than teleported into the destination room.
    - Plausible unlisted micro-spots become ephemeral `focal_point`s (humanized cleanly without mutating `props`).
    - Present NPCs receive validated `anchor_prop_slug`/`anchor_prop_name` and `proximity` updates via unique personal token matching.
    - Absent NPCs are strictly rejected to preserve cast isolation.
    """
    summary: dict[str, Any] = {
        "player_focal_updated": False,
        "npc_anchor_updated": [],
        "npc_proximity_updated": set(),
        "rejected_absent_npcs": [],
    }
    if not isinstance(session, dict) or not isinstance(actor_poses, dict) or not actor_poses:
        return summary

    from game_engine.npcs.cast_planner import resolve_present_pose_actor
    from mechanics.world.locations.seeds import (
        classify_node_prop,
        get_detailed_node_props,
        get_room_contextual_props,
        resolve_actor_anchor_prop,
        slugify_location,
    )

    scene_stage_state = session.setdefault("scene_stage_state", {})
    player_anchors = scene_stage_state.setdefault("player_anchors", {})
    sess_id = int(session.get("id") or 0)
    scen_key = str(session.get("scenario") or "high_school_drama").strip()
    curr_nid = str(target_node_id or session.get("current_node_id") or "").strip()
    if not curr_nid and sess_id and session.get("current_location"):
        try:
            curr_nid = str(db.resolve_node_id_from_location(sess_id, session["current_location"]) or "").strip()
        except Exception:
            curr_nid = ""
    prev_nid_travel = str(session.get("previous_node_id") or "").strip()
    origin_props_cache: Optional[list[dict]] = None

    def _is_origin_room_prop_leak(raw_val: str) -> bool:
        nonlocal origin_props_cache
        if not (location_changed and prev_nid_travel and prev_nid_travel != curr_nid and raw_val):
            return False
        if origin_props_cache is None:
            try:
                origin_props_cache = get_detailed_node_props(sess_id, prev_nid_travel, scenario_key=scen_key) or []
            except Exception:
                origin_props_cache = []
        if not origin_props_cache:
            return False
        orig_chk = resolve_actor_anchor_prop(
            raw_val,
            origin_props_cache,
            session_id=sess_id,
            node_id=prev_nid_travel,
            scenario_key=scen_key,
        )
        return bool(orig_chk.get("anchor_prop_slug") and not orig_chk.get("is_ephemeral"))

    if detailed_props is None:
        if curr_nid:
            detailed_props = get_detailed_node_props(sess_id, curr_nid, scenario_key=scen_key)
        elif session.get("current_location"):
            detailed_props = [
                {**classify_node_prop(lbl), "slug": slugify_location(lbl)}
                for lbl in get_room_contextual_props(str(session["current_location"]))
                if lbl
            ]
        else:
            detailed_props = []

    def _resolve_safe_anchor(raw_anchor_val: str, *, char_name: str = "") -> Optional[tuple[str, str, dict]]:
        anchor_info = resolve_actor_anchor_prop(
            raw_anchor_val,
            detailed_props,
            session_id=sess_id,
            node_id=curr_nid,
            scenario_key=scen_key,
            char_name=char_name,
        )
        is_eph = bool(anchor_info.get("is_ephemeral"))
        if is_eph and _is_origin_room_prop_leak(raw_anchor_val):
            return None
        raw_fp_label = str(
            (anchor_info.get("anchor_prop_name") if is_eph else (anchor_info.get("matched_prop_name") or anchor_info.get("anchor_prop_name")))
            or raw_anchor_val
        )[:100]
        fp_label = (
            humanize_focal_point(
                raw_fp_label,
                detailed_props=detailed_props,
                session_id=sess_id,
                node_id=curr_nid,
                scenario_key=scen_key,
                char_name=char_name,
            )
            or raw_fp_label
        )[:100]
        anc_slug = "" if is_eph else str(anchor_info.get("anchor_prop_slug") or "")
        return fp_label, anc_slug, dict(anchor_info.get("prop_info") or {})

    # Identify player names, co-op user IDs, and per-player actions without leaking across co-op teammates
    action_by_char_low: dict[str, dict] = {}
    action_by_uid: dict[str, dict] = {}
    for act_it in (actions or []):
        if not isinstance(act_it, dict):
            continue
        cn = str(act_it.get("character_name") or (act_it.get("char") or {}).get("name") or "").strip().lower()
        if cn:
            action_by_char_low[cn] = act_it
        a_uid = act_it.get("user_id") if act_it.get("user_id") is not None else (act_it.get("char") or {}).get("user_id")
        if a_uid is not None:
            action_by_uid[str(a_uid)] = act_it

    is_multi_party = len(party or []) > 1 or len(action_by_uid) > 1 or len(action_by_char_low) > 1
    single_default_act = actions[0] if (actions and len(party or []) <= 1 and len(actions) == 1 and isinstance(actions[0], dict)) else None
    player_name_meta: dict[str, tuple[Optional[dict], Optional[Any], str]] = {}
    if not is_multi_party:
        _solo_uid = session.get("user_id") or session.get("host_user_id")
        _solo_cname = str(session.get("character_name") or "")
        player_name_meta["player"] = (single_default_act, _solo_uid, _solo_cname)
        player_name_meta["you"] = (single_default_act, _solo_uid, _solo_cname)
    elif len(actions or []) == 1 and isinstance(actions[0], dict):
        _act0 = actions[0]
        _act0_uid = _act0.get("user_id") if _act0.get("user_id") is not None else (_act0.get("char") or {}).get("user_id")
        _act0_cname = _resolve_anchor_char_name(_act0, party=party, fallback=str(session.get("character_name") or ""))
        if _act0_uid is not None or _act0_cname:
            player_name_meta["player"] = (_act0, _act0_uid, _act0_cname)
            player_name_meta["you"] = (_act0, _act0_uid, _act0_cname)
    if session.get("character_name"):
        sc_nm = str(session["character_name"]).strip()
        sc_low = sc_nm.lower()
        sc_uid = session.get("user_id") or session.get("host_user_id")
        player_name_meta[sc_low] = (
            action_by_char_low.get(sc_low) or (action_by_uid.get(str(sc_uid)) if sc_uid is not None else None) or single_default_act,
            sc_uid,
            sc_nm,
        )
    for entry in (party or []):
        p_char = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        if isinstance(p_char, dict) and p_char.get("name"):
            p_nm = str(p_char["name"]).strip()
            p_low = p_nm.lower()
            p_uid = p_char.get("user_id")
            matched_act = action_by_char_low.get(p_low) or (action_by_uid.get(str(p_uid)) if p_uid is not None else None) or single_default_act
            player_name_meta[p_low] = (matched_act, p_uid, p_nm)
    for cn_low, cn_act in action_by_char_low.items():
        if cn_low not in player_name_meta:
            cn_uid = cn_act.get("user_id") if cn_act.get("user_id") is not None else (cn_act.get("char") or {}).get("user_id")
            cn_disp = str(cn_act.get("character_name") or (cn_act.get("char") or {}).get("name") or "").strip()
            player_name_meta[cn_low] = (cn_act, cn_uid, cn_disp)

    explicit_anchored_keys = {str(k) for k in (anchored_actor_keys or ()) if k}
    lead_key = resolve_player_actor_key(actions[0] if actions else None, session=session, party=party)

    # Strict present-NPC lookup from `stage_npcs`
    auth_npcs = stage_npcs if stage_npcs is not None else (session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [])
    party_names_set = set(player_name_meta.keys()) | {"player", "you"}

    stealth_st = session.get("stealth_state") if isinstance(session.get("stealth_state"), dict) else {}
    stealth_mode_active = str(stealth_st.get("stance") or "").lower() == "stealth" or str(stealth_st.get("player_stance") or "").lower() == "stealth"
    valid_prox_set = {"across_room", "conversational_distance", "side_by_side", "personal_space"}

    for raw_actor, raw_pose in actor_poses.items():
        actor_clean = str(raw_actor or "").strip()
        if not actor_clean:
            continue
        pose = raw_pose.model_dump() if hasattr(raw_pose, "model_dump") else (raw_pose if isinstance(raw_pose, dict) else {})
        if not isinstance(pose, dict):
            continue
        raw_anchor = str(pose.get("anchor_prop") or "").strip()
        raw_prox = str(pose.get("proximity") or "").strip().lower().replace("-", "_").replace(" ", "_")
        valid_prox = raw_prox if raw_prox in valid_prox_set else ""
        actor_low = actor_clean.lower()
        if actor_low in ("player", "you", "user", "protagonist", "pc", "me") and actor_low not in player_name_meta:
            if player_name_meta:
                actor_low = next(iter(player_name_meta.keys()))
            else:
                continue

        # Player actor handling (Priority 2: yield per actor to Priority 1 / pre-turn structured or step-out anchor)
        if actor_low in player_name_meta:
            if not raw_anchor:
                continue
            act_ref, actor_uid, party_cname = player_name_meta[actor_low]
            if act_ref is None and actor_uid is not None:
                act_ref = action_by_uid.get(str(actor_uid))
            key_act_obj = (
                act_ref
                if (isinstance(act_ref, dict) and (actor_uid is not None or isinstance(act_ref.get("char"), dict)))
                else (
                    {"user_id": actor_uid, "char": {"name": party_cname or actor_clean}}
                    if (actor_uid is not None or party_cname or actor_clean)
                    else None
                )
            )
            act_key = resolve_player_actor_key(
                key_act_obj,
                user_id=actor_uid,
                session=session,
                party=party,
            )
            actor_has_struct_anchor = bool(
                (act_key in explicit_anchored_keys)
                or (isinstance(act_ref, dict) and str(act_ref.get("target_prop_slug") or "").strip())
                or (player_has_structured_anchor and not explicit_anchored_keys and (not is_multi_party or act_key == lead_key))
            )
            if actor_has_struct_anchor:
                continue
            _pose_cname = _resolve_anchor_char_name(act_ref, party=party, fallback=party_cname or actor_clean)
            resolved_p = _resolve_safe_anchor(raw_anchor, char_name=_pose_cname)
            if resolved_p is None:
                continue
            fp_label, anc_slug, prop_info = resolved_p
            can_cover = bool(prop_info.get("is_hiding_spot") or int(prop_info.get("cover_bonus") or 0) >= 2)
            act_wants_cov = bool(
                isinstance(act_ref, dict)
                and (
                    act_ref.get("is_stealth")
                    or act_ref.get("stance") == "stealth"
                    or act_ref.get("sub_intent") == "hide"
                    or act_ref.get("prop_action") == "hide"
                )
            )
            cover_active = bool((stealth_mode_active or act_wants_cov) and can_cover)
            _pa_pose = {
                "focal_point": fp_label,
                "anchor_prop_slug": anc_slug,
                "cover_active": cover_active,
            }
            if _pose_cname:
                _pa_pose["char_name"] = _pose_cname
            player_anchors[act_key] = _pa_pose
            if act_key == lead_key or (not is_multi_party and len(player_anchors) == 1):
                session["focal_point"] = fp_label
                session["_llm_pose_focal_point"] = fp_label
            summary["player_focal_updated"] = True
            continue

        # Present NPC validation (strictly reject absent NPCs)
        matched_npc_disp = resolve_present_pose_actor(actor_clean, auth_npcs, party_names=party_names_set)
        if not matched_npc_disp:
            summary["rejected_absent_npcs"].append(actor_clean)
            continue
        matched_npc_key = matched_npc_disp.strip().lower()

        npc_state = scene_stage_state.setdefault(
            matched_npc_key,
            {"micro_blocking": {"proximity": "conversational_distance", "prop_focus": "relaxed"}},
        )
        if not isinstance(npc_state, dict):
            continue
        mb = npc_state.setdefault("micro_blocking", {})
        if raw_anchor:
            resolved_n = _resolve_safe_anchor(raw_anchor, char_name=matched_npc_disp)
            if resolved_n is not None:
                fp_label, anc_slug, _ = resolved_n
                mb["anchor_prop_slug"] = anc_slug
                mb["anchor_prop_name"] = fp_label
                summary["npc_anchor_updated"].append(matched_npc_key)
        if valid_prox:
            mb["proximity"] = valid_prox
            summary["npc_proximity_updated"].add(matched_npc_key)

    return summary


def update_stage_blocking_and_composure_post_turn(
    session: dict,
    actions: list,
    narrative: str,
    rel_deltas: dict = None,
    *,
    actor_poses: dict | None = None,
    stage_npcs: list | None = None,
    party: list | None = None,
    detailed_props: list[dict] | None = None,
    player_has_structured_anchor: bool = False,
    anchored_actor_keys: Any = None,
    target_node_id: Optional[str] = None,
    location_changed: bool = False,
    deferred_writes: Optional[list] = None,
) -> dict:
    """
    Deterministically evolves everyday micro-blocking (proximity, prop focus)
    and in-scene composure momentum (composed, flustered, warm_softened, prickly_defensive, intrigued)
    based on Priority 2 validated `actor_poses`, turn actions, relationship score deltas, and narrative.
    """
    if not isinstance(session, dict):
        return {}

    scene_stage_state = session.setdefault("scene_stage_state", {})
    pose_summary = apply_llm_actor_pose_micro_updates(
        session,
        actor_poses,
        actions=actions,
        stage_npcs=stage_npcs,
        party=party,
        detailed_props=detailed_props,
        player_has_structured_anchor=player_has_structured_anchor,
        anchored_actor_keys=anchored_actor_keys,
        target_node_id=target_node_id,
        location_changed=location_changed,
    )
    llm_prox_updated = set(pose_summary.get("npc_proximity_updated") or ())
    if not scene_stage_state:
        return scene_stage_state

    act_text = " ".join(str(a.get("label", "") if isinstance(a, dict) else a).lower() for a in (actions or []))
    nar_low = str(narrative or "").lower()
    combined_text = f"{act_text} {nar_low}"
    rel_deltas = rel_deltas or {}

    # Proximity cue keywords
    touch_kws = ("touch", "caress", "hold hand", "kiss", "embrace", "pull close", "wrap arms", "cuddle", "stroke", "undress")
    approach_kws = ("approach", "step closer", "walk over", "sit next", "sit beside", "close distance", "lean in", "join at the table", "take a seat", "sit with")
    retreat_kws = ("step back", "back away", "retreat", "leave distance", "walk away", "excuse yourself and leave", "pull away")

    # Composure cue keywords
    flirt_kws = ("flirt", "tease", "wink", "compliment appearance", "whisper warmly", "lean close", "boldly suggest")
    insult_kws = ("insult", "threaten", "demand", "mock", "caught in a lie", "lie", "deceive", "scoff")
    warm_kws = ("thank", "praise", "comfort", "reassure", "help", "gift", "agree", "encourage")
    probe_kws = ("investigate", "interrogate", "pry", "question motives", "press for truth", "curious about")
    suspicious_kws = ("snoop", "sneak", "stealth", "lockpick", "pick lock", "eavesdrop", "rummage", "search desk", "pocket", "caught snooping")
    suspicious_nar_cues = ("suspicious", "narrows their eyes", "narrowed their eyes", "what are you doing", "hiding something", "caught you", "caught in the act")

    any_check_failed = any(
        (a.get("check") and hasattr(a["check"], "succeeded") and not a["check"].succeeded)
        or a.get("success") is False
        for a in (actions or [])
        if isinstance(a, dict)
    )

    from content import namegen
    for npc_name_k, state in scene_stage_state.items():
        if npc_name_k in RESERVED_STAGE_STATE_KEYS or not isinstance(state, dict):
            continue

        mb = state.setdefault("micro_blocking", {})
        cur_prox = mb.get("proximity", "conversational_distance")
        npc_name_norm = npc_name_k.replace("_", " ").strip()
        npc_first = (npc_name_norm.split() or [""])[0]
        npc_given = namegen.extract_first_and_last_name(npc_name_norm)[0].lower().strip()
        npc_tokens = {t for t in (npc_first, npc_given) if len(t) >= 3 and t not in namegen.NAME_PARTICLES_AND_HONORIFICS}

        def _name_in(text: str) -> bool:
            return npc_name_k in text or npc_name_norm in text or any(f" {tok}" in f" {text}" for tok in npc_tokens)

        # 1. Proximity Evolution (Priority 3 fallback only if Priority 2 actor_poses did not set proximity)
        if npc_name_k not in llm_prox_updated:
            is_touch = (
                any(kw in combined_text and _name_in(combined_text) for kw in touch_kws)
                or (_name_in(act_text) and any(kw in act_text for kw in touch_kws))
                or (_name_in(combined_text) and "hold" in combined_text and "hand" in combined_text)
                or (_name_in(combined_text) and "take" in combined_text and "hand" in combined_text)
            )
            if is_touch:
                mb["proximity"] = "personal_space"
                mb["prop_focus"] = "set_aside"
            elif any(kw in combined_text and _name_in(combined_text) for kw in approach_kws) or (_name_in(act_text) and any(kw in act_text for kw in approach_kws)):
                if cur_prox == "across_room":
                    mb["proximity"] = "conversational_distance"
                elif cur_prox == "conversational_distance":
                    mb["proximity"] = "side_by_side"
                if mb.get("prop_focus") == "absorbed":
                    mb["prop_focus"] = "paused_attentive"
            elif any(kw in combined_text and _name_in(combined_text) for kw in retreat_kws) or (_name_in(act_text) and any(kw in act_text for kw in retreat_kws)):
                mb["proximity"] = "across_room"
                mb["prop_focus"] = "absorbed"

        # 2. Composure Momentum Evolution
        cur_comp = state.get("composure_state", "composed")
        cur_ttl = state.get("composure_ttl", 0)

        r_delta = (
            rel_deltas.get(npc_name_k)
            or rel_deltas.get(npc_name_norm)
            or rel_deltas.get(npc_first)
            or 0
        )
        has_new_trigger = False

        if r_delta >= 3 or (_name_in(act_text) and any(kw in act_text for kw in warm_kws)):
            state["composure_state"] = "warm_softened"
            state["composure_ttl"] = 2
            has_new_trigger = True
        elif (_name_in(act_text) and any(kw in act_text for kw in suspicious_kws) and any_check_failed) or (any(kw in combined_text for kw in suspicious_nar_cues) and _name_in(combined_text)):
            state["composure_state"] = "suspicious"
            state["composure_ttl"] = 2
            has_new_trigger = True
        elif r_delta <= -2 or (_name_in(act_text) and any(kw in act_text for kw in insult_kws)):
            state["composure_state"] = "prickly_defensive"
            state["composure_ttl"] = 3
            has_new_trigger = True
        elif _name_in(act_text) and any(kw in act_text for kw in flirt_kws):
            state["composure_state"] = "flustered"
            state["composure_ttl"] = 3
            has_new_trigger = True
        elif _name_in(act_text) and any(kw in act_text for kw in probe_kws):
            state["composure_state"] = "intrigued"
            state["composure_ttl"] = 2
            has_new_trigger = True

        if not has_new_trigger and cur_ttl > 0:
            new_ttl = cur_ttl - 1
            state["composure_ttl"] = new_ttl
            if new_ttl <= 0:
                state["composure_state"] = "composed"

    if session.get("id"):
        _sb_sid = session["id"]

        def _flush_stage_blocking(_sid: Any = _sb_sid, _state: dict = scene_stage_state) -> None:
            try:
                db.update_session(_sid, extra={"scene_stage_state": _state})
            except Exception:
                pass

        if deferred_writes is not None:
            _flush_stage_blocking._session_extra_patch = (int(_sb_sid), {"scene_stage_state": scene_stage_state})
            deferred_writes.append(_flush_stage_blocking)
        else:
            _flush_stage_blocking()

    return scene_stage_state


def format_ring2_attentive_peer_cues(stage_npcs: list, active_partners: list = None) -> str:
    """
    Generates a compact prompt directive for Ring 2 peers (attentive in-room peers)
    allowing physical side-reactions or a brief 1-line reactive quip without hijacking the conversation.
    """
    if not stage_npcs:
        return ""

    ring2_peers = [
        n for n in stage_npcs
        if isinstance(n, dict) and n.get("attention_ring") == "ring_2_attentive_peer"
    ]
    if not ring2_peers:
        return ""

    partner_names = ", ".join(active_partners) if active_partners else "the player"
    peer_descriptions = []
    for p in ring2_peers:
        p_name = _get_npc_name(p)
        if not p_name:
            continue
        reason = "attentive companion" if p.get("stage_role") == "party_companion" else "observing from nearby"
        if str(p.get("track", "")).lower() == "romantic" or p.get("relationship_score", 0) >= 50:
            reason = "romantic interest / observant"
        elif p.get("role") in ("Rendezvous Partner", "Quest Target"):
            reason = "relevant to active plans"
        peer_descriptions.append(f"{p_name} ({reason})")

    peers_str = ", ".join(peer_descriptions)
    return (
        f"[RING 2: ATTENTIVE IN-ROOM PEERS ({peers_str})]:\n"
        f"- These characters are present in the room and closely observing the interaction with {partner_names}.\n"
        f"- PHYSICAL & AMBIENT SIDE-REACTIONS: When conversation topics touch their interests, loyalties, or relationships, they may react naturally with subtle body language (e.g. pausing, glancing over, smirking, a brief blush, or shifting posture).\n"
        f"- REACTIVE 1-LINER HOOK: An attentive peer may drop at most a brief 1-line reaction or quip, but MUST NEVER hijack the primary dialogue from {partner_names}.\n"
        f"- `@@CHOICES` may include 1 optional choice to acknowledge or address an attentive peer if they react.\n\n"
    )


def resolve_post_turn_stage_delta(
    session: dict,
    raw_npcs_present: list,
    narrative: str,
    actions: list = None,
    location_changed: bool = False,
    new_loc: str = "",
    contacts: list = None,
    scenario_key: str = "",
    excluded_names: set = None,
    skip_prose_departures: bool = False,
    staged_names: set | list | None = None,
) -> list:
    """
    Resolves the post-turn physical stage roster by applying stateful deltas:
    1. Uses session["pre_turn_stage_npcs"] as the baseline roster when not location_changed.
       If pre_turn_stage_npcs is absent or empty, falls back to raw_npcs_present.
    2. Removes NPCs in excluded_names (e.g. departed, left behind, or remote).
    3. Validates any newly reported NPC in raw_npcs_present not in baseline:
       - Rejects mentions only in absence/memory (is_mentioned_only_in_absence_or_memory)
       - Rejects stationary role-locked NPCs belonging to another room (is_character_mobile == False)
       - Accepts genuine walk-ins or explicitly approached/summoned characters.
    """
    actions = actions or []
    scenario_key = scenario_key or (session.get("scenario", "fantasy") if session else "fantasy")

    from content import namegen

    # Baseline selection
    # 1. Baseline determination
    pre_turn = session.get("pre_turn_stage_npcs") if session else None
    if not location_changed:
        if pre_turn and isinstance(pre_turn, list) and len(pre_turn) > 0:
            baseline = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in pre_turn]
        else:
            baseline = [dict(n) if isinstance(n, dict) else {"name": str(n)} for n in (raw_npcs_present or [])]
    else:
        # Location changed: arrival NPCs must pass absence, closed-world schedule/rendezvous/party, and mobility filters.
        baseline = []

    all_stage_peer_names = [
        _get_npc_name(x) for x in list(baseline) + list(raw_npcs_present or []) if _get_npc_name(x)
    ]

    # Extract warded companions waiting outside a restrict_companions realm so LLM hallucinations never leak them inside
    _wait_out_low: set[str] = set()
    if isinstance(session, dict):
        _raw_wait_delta = (
            session.get("waiting_outside_companions")
            if "waiting_outside_companions" in session
            else (session.get("extra") or {}).get("waiting_outside_companions")
        )
        for _w_item in (_raw_wait_delta or ()):
            if isinstance(_w_item, dict):
                _w_nm = _get_npc_name(_w_item).strip().lower()
                if _w_nm:
                    _wait_out_low.add(_w_nm)
                if _w_item.get("npc_id"):
                    _wait_out_low.add(str(_w_item["npc_id"]).strip().lower())
            elif isinstance(_w_item, str) and _w_item.strip():
                _wait_out_low.add(_w_item.strip().lower())

    # Normalize excluded names (e.g. left behind, remote, departed, or warded outside realm)
    clean_excluded = set()
    for ex in (excluded_names or set()):
        if ex:
            ex_s = str(ex).strip().lower()
            if ex_s:
                clean_excluded.add(ex_s)
                if " " in ex_s:
                    clean_excluded |= namegen.get_unique_person_tokens(ex_s, peer_names=all_stage_peer_names)
    for _w_ex in _wait_out_low:
        clean_excluded.add(_w_ex)
        if " " in _w_ex:
            clean_excluded |= namegen.get_unique_person_tokens(_w_ex, peer_names=all_stage_peer_names)

    # Collect nearby enemies to prevent hostile enemies from being staged as social bystanders
    enemy_names = set()
    if session and session.get("nearby_enemies"):
        for e in session["nearby_enemies"]:
            en = (_get_npc_name(e) if isinstance(e, dict) else (e if isinstance(e, str) else "")).strip().lower()
            if en:
                enemy_names.add(en)
                enemy_names |= namegen.get_unique_person_tokens(en, peer_names=all_stage_peer_names)

    # Collect player character names to prevent players being treated as staged NPCs
    player_names = set()
    if session and session.get("turn_order"):
        for uid in session["turn_order"]:
            try:
                with db.get_conn() as conn:
                    c_rows = conn.execute("SELECT name FROM characters WHERE user_id = ?", (uid,)).fetchall()
                    for cr in c_rows:
                        if cr["name"]:
                            pn = str(cr["name"]).strip().lower()
                            player_names.add(pn)
                            p_given = namegen.get_given_name(cr["name"]).strip().lower()
                            if len(p_given) >= 3 and p_given not in namegen.NAME_PARTICLES_AND_HONORIFICS:
                                player_names.add(p_given)
            except Exception:
                pass

    from game_engine.npcs.presence import is_mentioned_only_in_absence_or_memory
    from mechanics.world.venues.mobility import (
        is_character_mobile,
    )

    # 2. Structured Departures (dismisses_npc action tag; cast_events departures applied by CastPlanner)
    from game_engine.text.matching import matches_keyword_boundary
    departed_names = set()
    raw_present_low = {_get_npc_name(rn).strip().lower() for rn in (raw_npcs_present or []) if _get_npc_name(rn)}
    for a_dep in (actions or []):
        if isinstance(a_dep, dict):
            raw_d_val = a_dep.get("dismisses_npc")
            d_nm = ""
            if isinstance(raw_d_val, str) and raw_d_val.strip() and raw_d_val.strip().lower() not in ("true", "false", "0", "1"):
                d_nm = raw_d_val.strip().lower()
            elif raw_d_val and a_dep.get("target_npc"):
                d_nm = str(a_dep["target_npc"]).strip().lower()
            else:
                a_lbl_low = str(a_dep.get("label") or "").strip().lower()
                if a_lbl_low and any(kw in a_lbl_low for kw in ("goodbye", "farewell", "head home", "go home", "dismiss", "send away")):
                    for b_n in baseline:
                        b_nm = _get_npc_name(b_n).strip().lower()
                        b_toks = namegen.get_unique_person_tokens(b_nm, peer_names=baseline)
                        if b_nm and b_nm not in raw_present_low and any(
                            matches_keyword_boundary(a_lbl_low, tok) for tok in b_toks if len(tok) >= 2
                        ):
                            d_nm = b_nm
                            break
            if d_nm:
                departed_names.add(d_nm)
                departed_names |= namegen.get_unique_person_tokens(d_nm, peer_names=all_stage_peer_names)

    # Retain non-departed baseline NPCs
    retained_stage = []
    retained_names_lower = set()
    retained_token_owner: dict[str, dict] = {}
    for n in baseline:
        n_name = _get_npc_name(n)
        if not n_name:
            continue
        n_low = n_name.strip().lower()
        if n_low in player_names:
            continue
        n_toks = namegen.get_unique_person_tokens(n_name, peer_names=all_stage_peer_names)
        if n_low in departed_names or bool(n_toks & departed_names):
            continue
        if n_low in enemy_names or bool(n_toks & enemy_names):
            continue
        if n_low in clean_excluded or bool(n_toks & clean_excluded):
            continue
        retained_stage.append(n)
        retained_names_lower.add(n_low)
        for tok in n_toks:
            retained_names_lower.add(tok)
            retained_token_owner.setdefault(tok, n)

    # 3. Inspect newcomers in raw_npcs_present
    if contacts is None and session and session.get("id"):
        try:
            contacts = safe_get_contacts(session["id"], ensure_scene=False)
        except Exception:
            contacts = []
    contacts = contacts or []
    contacts_map = {str(c.get("name", "")).strip().lower(): c for c in contacts if isinstance(c, dict) and c.get("name")}
    world_roster_rows = []
    closed_world_active = False
    if session and session.get("id"):
        try:
            world_roster_rows = db.get_world_roster(session["id"], include_legacy_rosters=False) or []
            closed_world_active = bool(world_roster_rows or _session_has_world_nodes(session["id"]))
        except Exception:
            world_roster_rows = []
            closed_world_active = False
    world_roster_map = {
        str(r.get("name", "")).strip().lower(): r
        for r in world_roster_rows
        if isinstance(r, dict) and r.get("name")
    }
    party_names_lower: set[str] = set()
    pre_move_names_lower: set[str] = set()
    if session:
        for _grp in (session.get("party_npcs") or [], session.get("party") or [], session.get("temporary_companions") or []):
            for _item in _grp:
                _obj = _item[0] if isinstance(_item, (tuple, list)) and _item else _item
                _p_nm = _obj.get("name") if isinstance(_obj, dict) else (_obj if isinstance(_obj, str) else "")
                if _p_nm and str(_p_nm).strip():
                    party_names_lower.add(str(_p_nm).strip().lower())
        for _pm in list(session.get("current_npcs") or []) + list(session.get("pre_turn_stage_npcs") or []):
            _pm_nm = _get_npc_name(_pm).strip().lower()
            if _pm_nm:
                pre_move_names_lower.add(_pm_nm)
    if _wait_out_low:
        party_names_lower -= _wait_out_low
        pre_move_names_lower -= _wait_out_low
    appt_names_lower: set[str] = set()
    if closed_world_active and session and session.get("id"):
        try:
            from mechanics.system.commitments_engine import get_active_rendezvous_at_node
            s_day = int(session.get("current_day", 1) or 1)
            s_min = int(session.get("current_minute", 480) if session.get("current_minute") is not None else 480)
            for loc_p in [new_loc, session.get("current_node_id")]:
                if not loc_p:
                    continue
                for r in (get_active_rendezvous_at_node(session["id"], str(loc_p), current_day=s_day, current_minute=s_min) or []):
                    for p in (r.get("participants") or []):
                        if isinstance(p, dict) and p.get("name"):
                            appt_names_lower.add(str(p["name"]).strip().lower())
                    for k in ("npc_name", "target_npc", "target_entity"):
                        if r.get(k):
                            appt_names_lower.add(str(r[k]).strip().lower())
        except Exception:
            pass
    staged_names_low: set[str] = {str(s).strip().lower() for s in (staged_names or ()) if str(s).strip()}

    for cand in (raw_npcs_present or []):
        cand_name = _get_npc_name(cand)
        if not cand_name:
            continue
        c_low = cand_name.strip().lower()
        if c_low in player_names:
            continue
        c_toks = namegen.get_unique_person_tokens(cand_name, peer_names=all_stage_peer_names)
        if c_low in enemy_names or bool(c_toks & enemy_names):
            continue
        if c_low in clean_excluded or bool(c_toks & clean_excluded):
            continue

        # If already retained in stage, merge attributes if cand has extra info
        matched_retained_toks = ({c_low} | c_toks) & retained_names_lower
        if matched_retained_toks:
            existing = retained_token_owner.get(c_low)
            if existing is None:
                for m_tok in matched_retained_toks:
                    if m_tok in retained_token_owner:
                        existing = retained_token_owner[m_tok]
                        break
            if existing and isinstance(existing, dict) and isinstance(cand, dict):
                for k, v in cand.items():
                    if v not in (None, "", [], {}) and existing.get(k) in (None, "", [], {}):
                        existing[k] = v
            continue

        # If departed this turn, do not re-add
        if c_low in departed_names or bool(c_toks & departed_names):
            continue

        # Check absence/memory
        if narrative and is_mentioned_only_in_absence_or_memory(cand_name, narrative):
            continue

        # Check mobility & role locks
        matched_contact = contacts_map.get(c_low) or world_roster_map.get(c_low)
        if not matched_contact and c_toks:
            all_known_map = {**world_roster_map, **contacts_map}
            contact_keys_list = list(all_known_map.keys())
            c_matches = [
                c for k, c in all_known_map.items()
                if c_toks & namegen.get_unique_person_tokens(k, peer_names=contact_keys_list, min_len=2)
            ]
            if len(c_matches) == 1:
                matched_contact = c_matches[0]

        if closed_world_active:
            first_tok = c_low.split()[0] if c_low.split() else ""
            is_allowed_closed = (
                (c_low in party_names_lower)
                or (c_low in appt_names_lower)
                or (c_low in staged_names_low)
                or (len(first_tok) >= 3 and first_tok in staged_names_low)
                or bool(c_toks & staged_names_low)
            )
            if not is_allowed_closed and actions and session and (matched_contact is not None or c_low in pre_move_names_lower):
                try:
                    from mechanics.world.venues.mobility import has_narrative_continuity_bridge
                    if has_narrative_continuity_bridge(cand_name, session=session, actions=actions, new_loc=new_loc):
                        is_allowed_closed = True
                except Exception:
                    pass
            schedule_probe = matched_contact
            if schedule_probe is None and isinstance(cand, dict) and (
                cand.get("workplace_node_id")
                or cand.get("home_node_id")
                or cand.get("hangout_node_id")
                or cand.get("roaming_route")
            ):
                schedule_probe = cand
            if not is_allowed_closed and schedule_probe is not None:
                try:
                    from mechanics.world import resolve_anchor_schedule_nodes, is_npc_on_active_shift
                    eff_day = int(session.get("current_day", 1) or 1)
                    eff_min = int(session.get("current_minute", 480) if session.get("current_minute") is not None else 480)
                    _dest_nid = db.resolve_node_id_from_location(session["id"], new_loc) if new_loc else ""
                    curr_nid = str((_dest_nid if location_changed else "") or session.get("current_node_id") or _dest_nid or "")
                    curr_blk = get_time_block_key(eff_min)
                    curr_phase = get_detailed_npc_time_phase(eff_min, current_day=eff_day, scen_key=scenario_key)
                    on_s, w_nid = is_npc_on_active_shift(schedule_probe, eff_min, current_day=eff_day, scen_key=scenario_key, session_id=session["id"])
                    a_map = resolve_anchor_schedule_nodes(schedule_probe, current_day=eff_day, scen_key=scenario_key, session_id=session["id"], current_minute=eff_min)
                    s_nid = str((a_map or {}).get(curr_phase) or (a_map or {}).get(curr_blk) or "").strip()
                    for cnid in (w_nid if on_s else "", s_nid):
                        if cnid and curr_nid and (cnid == curr_nid or db.is_descendant_of(session["id"], curr_nid, cnid) or db.is_descendant_of(session["id"], cnid, curr_nid)):
                            is_allowed_closed = True
                            break
                except Exception:
                    is_allowed_closed = False
            if not is_allowed_closed:
                continue

        if matched_contact:
            if not is_character_mobile(cand_name, matched_contact, scen_key=scenario_key):
                c_loc = matched_contact.get("location") or (matched_contact.get("basic_info") or {}).get("location") or ""
                if c_loc and new_loc and c_loc.lower().strip() != new_loc.lower().strip():
                    continue

        eff_ts = (session.get("time_slot") or get_time_block_key(int(session.get("current_minute", 480) or 480))) if session else "morning"
        cand_dict = dict(cand) if isinstance(cand, dict) else {"name": cand_name}
        cand_dict["name"] = cand_name
        merged_cand = dict(matched_contact) if matched_contact else dict(cand_dict)
        for k, v in cand_dict.items():
            merged_cand[k] = v
        if "micro_blocking" not in cand_dict:
            cand_dict["micro_blocking"] = derive_initial_micro_blocking(
                npc=merged_cand,
                current_location=new_loc or (session.get("current_location", "") if session else ""),
                time_slot=eff_ts,
                stage_role=cand_dict.get("stage_role", "room_bystander"),
            )
        retained_stage.append(cand_dict)
        retained_names_lower.add(c_low)
        for tok in c_toks:
            retained_names_lower.add(tok)
            retained_token_owner.setdefault(tok, cand_dict)

    # 4. Ensure all retained NPCs have micro_blocking and pre-turn wardrobe preview initialized
    _pre_w_day = int(session.get("current_day", 1) or 1) if session else 1
    _pre_w_min = int(session.get("current_minute", 480) if session and session.get("current_minute") is not None else 480)
    _pre_w_loc = new_loc or (session.get("current_location", "") if session else "")
    _pre_w_nid = str(session.get("current_node_id") or "") if session else ""
    for n in retained_stage:
        if not isinstance(n, dict):
            continue
        n_name = _get_npc_name(n)
        n_low = n_name.lower().strip()
        matched_contact = contacts_map.get(n_low)
        merged_n = dict(matched_contact) if matched_contact else dict(n)
        for k, v in n.items():
            merged_n[k] = v
        if "micro_blocking" not in n:
            eff_ts = (session.get("time_slot") or get_time_block_key(int(session.get("current_minute", 480) or 480))) if session else "morning"
            n["micro_blocking"] = derive_initial_micro_blocking(
                npc=merged_n,
                current_location=_pre_w_loc,
                time_slot=eff_ts,
                stage_role=n.get("stage_role", "room_bystander"),
            )
        if "_resolved_wardrobe" not in n:
            try:
                from mechanics.characters.wardrobe.resolver import resolve_actor_wardrobe_state

                n["_resolved_wardrobe"] = resolve_actor_wardrobe_state(
                    merged_n,
                    session=session,
                    scen_key=scenario_key,
                    location_str=_pre_w_loc,
                    node_id=_pre_w_nid,
                    current_day=_pre_w_day,
                    current_minute=_pre_w_min,
                    is_colocated_with_player=True,
                    viewer_relationship=matched_contact,
                )
            except Exception:
                pass

    # Update session pre_turn_stage_npcs so subsequent operations/turns have fresh state
    if session is not None and isinstance(session, dict):
        session["pre_turn_stage_npcs"] = retained_stage

    return retained_stage
