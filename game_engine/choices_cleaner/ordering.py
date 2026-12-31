"""Canonical choice tier sorting, label tag sanitization, scaling, and free-utility injection."""
from __future__ import annotations

import re
from typing import Any, Dict, Tuple

import game_engine
from .stems import MAX_SCALED_OPEN_CHOICES, truncate_choice_label


def _sanitize_choice_labels(choices: list) -> list:
    """Strip any leaked internal tags or raw HP/MP/DC tokens from final choice labels."""
    for ch in choices:
        if isinstance(ch, dict) and isinstance(ch.get("label"), str) and ch["label"]:
            sanitized = game_engine.sanitize_internal_tags_and_raw_stats(ch["label"]).strip()
            ch["label"] = truncate_choice_label(sanitized) or ch["label"]
    return choices


def order_choices_canonically(
    choices: list,
    *,
    in_dialogue: bool = False,
    in_combat: bool = False,
    in_intimate: bool = False,
) -> list:
    """Stably sort non-combat/non-intimate choices: Barriers -> Story Quest -> Bounty/Quest -> Engine Priority -> General -> Utilities/Exits."""
    if not choices:
        return []
    items = list(choices)
    if in_combat or in_intimate or any(not isinstance(c, dict) for c in items):
        return items
    if any(
        c.get("is_combat_sim_choice")
        or c.get("is_desire_room_choice")
        or c.get("_intimate_scene_choice")
        or c.get("_stage_2_ultimatum_locked")
        or str(c.get("sub_intent") or "").startswith("combat_")
        or str(c.get("choice_type") or "") in ("attack", "spell", "tactic", "flee")
        for c in items
    ):
        return items

    def _sort_key(c: Dict[str, Any]) -> Tuple[int, int]:
        lbl_low = str(c.get("label") or "").strip().lower()
        intent_low = str(c.get("intent") or "").strip().lower()
        sub_intent_low = str(c.get("sub_intent") or "").strip().lower()
        stat_up = str(c.get("stat") or "NONE").strip().upper()
        qid_up = str(c.get("quest_id") or "").strip().upper()
        ctype_low = str(c.get("contract_type") or "").strip().lower()

        is_q_handoff = bool(c.get("_quest_dialogue_handoff"))
        is_verified_q = bool(
            c.get("is_quest_action")
            or c.get("_python_verified_quest")
            or is_q_handoff
            or (c.get("incursion_action") and qid_up)
        )
        is_story_q = bool(c.get("is_story_quest") or (is_verified_q and qid_up.startswith("SQ-")))
        is_climax_q = bool(c.get("is_climax_action") or ctype_low == "climax")
        is_premature_climax = bool(c.get("is_premature_climax") or c.get("rush_climax"))

        # Tier 0: Hard scene locks / barriers / restraint break-free overrides
        if (
            c.get("_access_barrier")
            or "break free from" in lbl_low
            or "cut the bindings" in lbl_low
            or lbl_low.startswith("cover yourself")
        ):
            return (0, 0)

        # Tier 1: Main / Story Quest (ALWAYS FIRST)
        if is_climax_q and not is_premature_climax:
            return (1, 0)
        if is_story_q and not is_premature_climax:
            return (1, 1)
        if (is_climax_q or is_story_q) and is_premature_climax:
            return (1, 2)

        # Tier 2: Bounty / Side Quest / Caseboard Synthesis (IMMEDIATELY AFTER STORY QUEST)
        if is_verified_q:
            return (2, 0)
        if sub_intent_low == "deduce_clues" or bool(c.get("clue_pair_ids")):
            return (2, 1)

        # Tier 5: Trailing exits & free utility actions
        if not is_q_handoff and (
            c.get("_pinned_dialogue_exit")
            or intent_low == "dialogue_exit"
            or bool(c.get("ends_dialogue"))
        ):
            return (5, 2)
        if "observe your surroundings" in lbl_low or (
            intent_low == "area_scout"
            and stat_up in ("FREE", "NONE", "")
            and int(c.get("requirement") or 0) <= 0
        ):
            return (5, 1)
        if (
            sub_intent_low == "redress"
            or "redress / get dressed" in lbl_low
            or "put down what you are carrying" in lbl_low
            or "retrieve your clothes and get dressed" in lbl_low
        ):
            return (5, 0)

        # Dialogue Band 3 Pre-Exit Utilities (stay right before dialogue_exit)
        if in_dialogue and (
            intent_low
            in ("phone_contact_exchange", "party_recruit", "join_activity", "epistemic_containment")
            or bool(c.get("_convince_stay") or c.get("departure_action") == "convince_stay")
            or (
                not bool(c.get("_accept_active_bid"))
                and (
                    bool(
                        c.get("is_privacy_nudge")
                        or c.get("_privacy_nudge")
                        or sub_intent_low in ("privacy_nudge", "relocate_discreet", "relocate_private")
                    )
                    or "for privacy" in lbl_low
                    or (intent_low == "movement" and "quieter" in lbl_low)
                )
            )
            or "walk with " in lbl_low
        ):
            return (4, 1)

        # Tier 3: Non-quest priority engine slots & ambient scene encounters (open exploration)
        if not in_dialogue:
            if c.get("_realm_portal"):
                return (3, 2)
            if c.get("_priority_slot"):
                return (3, 0)
            if any(k in lbl_low for k in ("[meetup]", "[wait]")):
                return (3, 1)
            if intent_low in ("anomalous_incursion_action", "anomalous_site_action") or bool(
                c.get("site_action") or c.get("site_id")
            ):
                return (3, 2)
            if c.get("_demoted_repeat"):
                return (4, 1)
            if c.get("_stealth_injected"):
                return (4, 2)
            if c.get("_auto_injected_bystander") or c.get("_companion_speak_choice") or c.get("_overhear_choice"):
                return (4, 3)

        # Tier 4: Contextual roleplay, fresh LLM story, LLM-authored NPC choices, and non-quest travel
        return (4, 0)

    return sorted(items, key=_sort_key)


def _scale_open_exploration_choices(
    merged_choices: list[dict],
    eff_npcs: list,
    *,
    session: dict | None = None,
) -> list[dict]:
    """Preserve pinned items, up to 5 LLM story choices, companions, and up to 8 ranked bystanders."""
    present_npc_lowers: set[str] = set()
    npc_meta_by_low: dict[str, dict] = {}
    scene_order_by_low: dict[str, int] = {}
    for pos, n in enumerate(eff_npcs or []):
        if not n:
            continue
        nm = game_engine._get_npc_name(n).strip()
        if not nm:
            continue
        nm_low = nm.lower()
        present_npc_lowers.add(nm_low)
        scene_order_by_low.setdefault(nm_low, pos)
        if isinstance(n, dict):
            npc_meta_by_low.setdefault(nm_low, n)

    contact_by_low: dict[str, dict] = {}
    quest_npc_lows: set[str] = set()
    quest_blob_parts: list[str] = []

    sess_dict = session if isinstance(session, dict) else {}
    sess_id = sess_dict.get("id")

    for c_rec in (sess_dict.get("contacts") or ()):
        if isinstance(c_rec, dict):
            cn = str(c_rec.get("name") or c_rec.get("npc_id") or "").strip().lower()
            if cn:
                contact_by_low.setdefault(cn, c_rec)
    for q_rec in (sess_dict.get("active_quests") or sess_dict.get("quests") or ()):
        if not isinstance(q_rec, dict):
            continue
        if str(q_rec.get("status") or "Active").lower() != "active":
            continue
        for q_key in ("target_npc", "giver", "npc_name"):
            qv = str(q_rec.get(q_key) or "").strip().lower()
            if qv:
                quest_npc_lows.add(qv)
        for q_txt_key in ("title", "objective", "description", "quest_notes"):
            qtv = str(q_rec.get(q_txt_key) or "").strip().lower()
            if qtv:
                quest_blob_parts.append(qtv)

    if sess_id:
        import sqlite3
        import db

        if not contact_by_low:
            try:
                for c_rec in db.get_contacts(int(sess_id), resolve_relations=False, ensure_scene=False) or []:
                    if isinstance(c_rec, dict):
                        cn = str(c_rec.get("name") or "").strip().lower()
                        if cn:
                            contact_by_low.setdefault(cn, c_rec)
            except (sqlite3.Error, RuntimeError, ValueError, TypeError):
                pass
        if not quest_blob_parts and not quest_npc_lows:
            try:
                for q_rec in db.get_session_quests(int(sess_id), status="Active", resolve_schedule=False) or []:
                    if not isinstance(q_rec, dict):
                        continue
                    for q_key in ("target_npc", "giver", "npc_name"):
                        qv = str(q_rec.get(q_key) or "").strip().lower()
                        if qv:
                            quest_npc_lows.add(qv)
                    for q_txt_key in ("title", "objective", "description", "quest_notes"):
                        qtv = str(q_rec.get(q_txt_key) or "").strip().lower()
                        if qtv:
                            quest_blob_parts.append(qtv)
                for wp_rec in db.get_all_session_active_waypoints(int(sess_id), resolve_schedule=False) or []:
                    if not isinstance(wp_rec, dict):
                        continue
                    for wp_key in ("target_npc", "npc_name"):
                        wv = str(wp_rec.get(wp_key) or "").strip().lower()
                        if wv:
                            quest_npc_lows.add(wv)
                    for wp_txt_key in ("label", "objective", "description", "quest_notes"):
                        wtv = str(wp_rec.get(wp_txt_key) or "").strip().lower()
                        if wtv:
                            quest_blob_parts.append(wtv)
            except (sqlite3.Error, RuntimeError, ValueError, TypeError):
                pass

    quest_blob_low = " ".join(quest_blob_parts)

    def _is_pinned_open_choice(ch: dict) -> bool:
        intent_low = str(ch.get("intent") or "").strip().lower()
        sub_low = str(ch.get("sub_intent") or "").strip().lower()
        stat_up = str(ch.get("stat") or "").strip().upper()
        lbl_low = str(ch.get("label") or "").strip().lower()
        return bool(
            ch.get("_access_barrier")
            or ch.get("_priority_slot")
            or ch.get("is_quest_action")
            or ch.get("is_story_quest")
            or ch.get("is_climax_action")
            or ch.get("_python_verified_quest")
            or ch.get("_quest_dialogue_handoff")
            or ch.get("is_bounty")
            or ch.get("quest_id")
            or ch.get("bounty_id")
            or ch.get("_realm_portal")
            or ch.get("_stealth_injected")
            or ch.get("_tactical_cover_choice")
            or intent_low in ("anomalous_incursion_action", "anomalous_site_action")
            or ch.get("site_action")
            or ch.get("site_id")
            or stat_up == "FREE"
            or sub_low in ("redress", "pickup_item")
            or ch.get("ends_dialogue")
            or ch.get("_pinned_dialogue_exit")
            or "observe your surroundings" in lbl_low
        )

    def _is_llm_npc_story_choice(ch: dict) -> bool:
        if ch.get("_auto_injected_bystander") or ch.get("_companion_speak_choice"):
            return False
        if ch.get("_npc_speak_choice"):
            return True
        t_npc_low = str(ch.get("target_npc") or "").strip().lower()
        return bool(t_npc_low and t_npc_low in present_npc_lowers)

    def _bystander_rank(ch: dict, fallback_idx: int) -> Tuple[int, int, int, int]:
        t_name = str(ch.get("target_npc") or "").strip().lower()
        npc_meta = npc_meta_by_low.get(t_name) or {}
        contact_meta = contact_by_low.get(t_name) or {}
        raw_score = contact_meta.get("relationship_score")
        if raw_score is None:
            raw_score = contact_meta.get("affinity")
        if raw_score is None:
            raw_score = npc_meta.get("relationship_score")
        if raw_score is None:
            raw_score = npc_meta.get("affinity")
        aff_score = int(raw_score) if isinstance(raw_score, (int, float)) else 0
        pos_rank = scene_order_by_low.get(t_name, fallback_idx)

        is_quest_linked = bool(
            ch.get("linked_quest_id")
            or ch.get("quest_id")
            or ch.get("is_quest_action")
            or npc_meta.get("quest_linked")
            or npc_meta.get("linked_quest_id")
            or (t_name and t_name in quest_npc_lows)
            or (t_name and quest_blob_low and t_name in quest_blob_low)
        )
        if is_quest_linked:
            return (0, 0, -abs(aff_score), pos_rank)

        track_val = str(
            contact_meta.get("track")
            or contact_meta.get("relationship_track")
            or npc_meta.get("track")
            or npc_meta.get("relationship_track")
            or ""
        ).strip().lower()
        is_romantic = bool(
            track_val in ("romantic", "romance", "lover", "partner", "spouse", "dating", "crush")
            or npc_meta.get("is_romantic")
            or contact_meta.get("is_romantic")
        )
        is_known = bool(t_name and t_name in contact_by_low) or bool(npc_meta.get("is_known_contact"))
        if is_romantic or aff_score >= 20 or is_known:
            sub_rank = 0 if is_romantic else (1 if aff_score >= 20 else 2)
            return (1, sub_rank, -aff_score, pos_rank)

        return (2, 0, 0, pos_rank)

    pinned_indices: list[int] = []
    story_indices: list[int] = []
    companion_indices: list[int] = []
    overhear_indices: list[int] = []
    bystander_indices: list[int] = []
    for idx, ch in enumerate(merged_choices):
        if not isinstance(ch, dict):
            continue
        if _is_pinned_open_choice(ch):
            pinned_indices.append(idx)
        elif ch.get("_companion_speak_choice"):
            companion_indices.append(idx)
        elif ch.get("_overhear_choice"):
            overhear_indices.append(idx)
        elif ch.get("_auto_injected_bystander"):
            bystander_indices.append(idx)
        else:
            story_indices.append(idx)

    selected_story = sorted(
        story_indices,
        key=lambda i: (
            1 if merged_choices[i].get("_demoted_repeat") else 0,
            0 if _is_llm_npc_story_choice(merged_choices[i]) else 1,
            i,
        ),
    )[:5]
    selected_bystanders = sorted(
        bystander_indices,
        key=lambda i: _bystander_rank(merged_choices[i], i),
    )[:8]

    kept_pinned = pinned_indices[:MAX_SCALED_OPEN_CHOICES]
    rem = max(0, MAX_SCALED_OPEN_CHOICES - len(kept_pinned))
    kept_story = selected_story[:rem]
    rem = max(0, rem - len(kept_story))
    kept_companions = companion_indices[:rem]
    rem = max(0, rem - len(kept_companions))
    kept_overhear = overhear_indices[:rem]
    rem = max(0, rem - len(kept_overhear))
    kept_bystanders = selected_bystanders[:rem]
    kept_pinned_set = set(kept_pinned)
    kept_story_set = set(kept_story)
    kept_companions_set = set(kept_companions)
    kept_overhear_set = set(kept_overhear)
    base_ordered = [
        ch
        for idx, ch in enumerate(merged_choices)
        if idx in kept_pinned_set or idx in kept_story_set or idx in kept_companions_set or idx in kept_overhear_set
    ]
    return base_ordered + [merged_choices[idx] for idx in kept_bystanders]


def _append_utility_free_actions(
    merged_choices: list[dict],
    *,
    party: list | None,
    actors: dict,
    carrying_tether: str | None,
    in_active_intimate_turn: bool,
    phys: dict,
) -> list[dict]:
    """Append Redress, Put Down Burden, and Dropped-Item Pickup utility actions."""
    from mechanics.characters.physical_state import _match_actor_key

    for entry in party or []:
        char_obj = entry[0] if isinstance(entry, (tuple, list)) else entry
        if not isinstance(char_obj, dict) or not char_obj.get("name"):
            continue
        c_name = char_obj["name"]
        m_key = _match_actor_key(c_name, actors)
        if m_key in actors:
            cloth = actors[m_key].get("clothing", {})
            top = str(cloth.get("top", "")).lower()
            bottom = str(cloth.get("bottom", "")).lower()
            if any(
                w in top or w in bottom
                for w in ("none", "stripped", "removed", "naked", "bare", "undressed")
            ):
                if not any(
                    "redress" in str(c.get("label", "")).lower()
                    or "get dressed" in str(c.get("label", "")).lower()
                    for c in merged_choices
                ):
                    merged_choices.append(
                        {
                            "label": f"Redress / Get dressed ({c_name})",
                            "stat": "FREE",
                            "requirement": 0,
                            "mp_cost": 0,
                            "intent": "general_action",
                            "sub_intent": "redress",
                            "_server_stamped": True,
                        }
                    )

    if carrying_tether:
        merged_choices.append(
            {
                "label": f"Put down what you are carrying / {carrying_tether}",
                "stat": "FREE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "general_action",
                "_server_stamped": True,
            }
        )

    if not in_active_intimate_turn:
        pickable_candidates: list[tuple[str, str]] = []
        seen_pick_lows: set[str] = set()
        for d_item in (phys.get("dropped_items") or [] if isinstance(phys, dict) else []):
            raw_d = (
                str(d_item.get("name") or "").strip()
                if isinstance(d_item, dict)
                else str(d_item or "").strip()
            )
            clean_d = re.sub(
                r"\s*\[(?:GEAR|ITEM|CONSUMABLE|SPELLBOOK|DIGITAL)_JSON:.*$",
                "",
                raw_d,
                flags=re.IGNORECASE,
            ).strip()
            if clean_d and clean_d.lower() not in seen_pick_lows:
                seen_pick_lows.add(clean_d.lower())
                pickable_candidates.append((clean_d, raw_d))
        props_map_ch = (
            phys.get("props") if isinstance(phys, dict) and isinstance(phys.get("props"), dict) else {}
        )
        for pk, pv in props_map_ch.items():
            clean_pk = str(pk or "").strip()
            state_low = str(pv or "").strip().lower()
            if (
                clean_pk
                and clean_pk.lower() not in seen_pick_lows
                and any(
                    w in state_low
                    for w in (
                        "dropped",
                        "floor",
                        "ground",
                        "table",
                        "desk",
                        "counter",
                        "loose",
                        "discarded",
                        "left behind",
                    )
                )
            ):
                seen_pick_lows.add(clean_pk.lower())
                pickable_candidates.append((clean_pk, clean_pk))
        existing_pick_lbls = {
            str(c.get("label") or "").strip().lower()
            for c in merged_choices
            if isinstance(c, dict)
        }
        for clean_nm, raw_nm in pickable_candidates[:3]:
            pick_lbl = f"Pick up {clean_nm}"
            if pick_lbl.lower() not in existing_pick_lbls and not any(
                clean_nm.lower() in ex and "pick up" in ex for ex in existing_pick_lbls
            ):
                merged_choices.append(
                    {
                        "label": pick_lbl,
                        "stat": "FREE",
                        "requirement": 0,
                        "mp_cost": 0,
                        "intent": "general_action",
                        "sub_intent": "pickup_item",
                        "pickup_item_name": raw_nm,
                        "_server_stamped": True,
                    }
                )
                existing_pick_lbls.add(pick_lbl.lower())

    return merged_choices
