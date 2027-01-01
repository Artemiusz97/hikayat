"""Turn state update merging, equipped outfit restoration, location transitions, and wearable gifts.

Belongs here: post-turn physical state delta application, travel redress rules, and NPC gifted wardrobe updates.
Does not belong here: venue privacy predicates (`venues_barriers.py`) or prompt serialization (`prompt_builder.py`).
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, Mapping, Optional

import db
from mechanics.characters.persona.core import is_male_gender
from .defaults import (
    ALL_GARMENT_SLOTS,
    COMPOSURE_COMPOSED,
    COMPOSURE_EXHAUSTED,
    OPTIONAL_ACCESSORY_GARMENT_SLOTS,
    SLOT_BOTTOM,
    SLOT_FOOTWEAR,
    SLOT_OUTERWEAR,
    SLOT_TOP,
    SLOT_UNDER_BOTTOM,
    SLOT_UNDER_TOP,
    STATE_NONE,
    _extract_equipped_garment_snapshot,
    _infer_initial_undergarments_state,
    _preserve_explicit_none_undergarment,
    is_prop_allowed_for_node,
    log,
)
from .garments_db import (
    _canonical_clothing_slot,
    _match_actor_key,
    apply_garment_transition,
    find_player_actor_key,
    get_actor_physical_state,
    sync_state_dict_to_db,
)
from .venues_barriers import (
    redress_actor_to_canonical,
    resolve_canonical_wardrobe,
)


def _is_name_allowed(name: str, allowed_names: set) -> bool:
    if not allowed_names:
        return True
    n_clean = name.strip().lower()
    if n_clean in allowed_names:
        return True
    from content import namegen
    allowed_list = [str(a).strip().lower() for a in allowed_names if a]
    n_toks = namegen.get_unique_person_tokens(n_clean, min_len=2)
    for a in allowed_list:
        a_toks = namegen.get_unique_person_tokens(a, peer_names=allowed_list, min_len=2)
        if n_toks & a_toks:
            return True
        if a.rstrip(".") not in namegen.NAME_PARTICLES_AND_HONORIFICS and n_clean.rstrip(".") not in namegen.NAME_PARTICLES_AND_HONORIFICS:
            if (len(a) >= 3 and re.search(rf'\b{re.escape(a)}\b', n_clean)) or (
                len(n_clean) >= 3 and re.search(rf'\b{re.escape(n_clean)}\b', a)
            ):
                return True
    return False


def merge_physical_state_updates(current_state: dict, updates: dict, party: list = None,
                                 scen_key: str = "fantasy", session_id: int = 0,
                                 allowed_room_props: set[str] | list[str] | None = None) -> dict:
    """Safely merges delta updates from turn resolution into the persistent session physical state."""
    if not isinstance(current_state, dict):
        current_state = {}

    actors = dict(current_state.get("actors") or {})
    props = dict(current_state.get("props") or {})
    intimate_contact = current_state.get("intimate_contact", "none")
    combat_focus = current_state.get("combat_focus", "none")
    dropped_items = list(current_state.get("dropped_items") or [])

    if hasattr(updates, "model_dump"):
        updates = updates.model_dump(exclude_unset=False)
    elif not isinstance(updates, dict):
        res = {
            "actors": actors,
            "props": props,
            "intimate_contact": intimate_contact,
            "combat_focus": combat_focus,
            "dropped_items": dropped_items,
        }
        if "climax_state" in current_state:
            res["climax_state"] = current_state["climax_state"]
        if "excitement" in current_state:
            res["excitement"] = current_state["excitement"]
        if "intimacy_flow" in current_state and isinstance(current_state["intimacy_flow"], dict):
            res["intimacy_flow"] = copy.deepcopy(current_state["intimacy_flow"])
        if "dropped_item_meta" in current_state:
            res["dropped_item_meta"] = current_state["dropped_item_meta"]
        if "pockets_emptied" in current_state:
            res["pockets_emptied"] = current_state["pockets_emptied"]
        return res

    # 1. Update Actors
    raw_actors = updates.get("actors") or updates.get("characters") or {}
    if hasattr(raw_actors, "model_dump"):
        raw_actors = raw_actors.model_dump()
    if isinstance(raw_actors, list):
        list_actors = {}
        for item in raw_actors:
            if hasattr(item, "model_dump"):
                item = item.model_dump()
            if isinstance(item, dict) and item.get("name"):
                list_actors[item["name"]] = item
        raw_actors = list_actors

    if isinstance(raw_actors, dict):
        for name, u_data in raw_actors.items():
            name_str = str(name).strip()
            if not name_str or name_str.startswith("_") or len(name_str) > 60 or name_str.lower() in (
                "props", "intimate_contact", "combat_focus", "location", "npcs_present",
                "npc_departures", "nearby_enemies", "merchant_encounter", "faction_updates",
                "faction_promotion_result", "image_prompt"
            ):
                continue
            if hasattr(u_data, "model_dump"):
                u_data = u_data.model_dump()
            if not isinstance(u_data, dict):
                continue
            matched_key = _match_actor_key(name, actors)
            if str(name).strip().lower() in ("player", "you", "user", "protagonist", "pc", "me"):
                p_found = find_player_actor_key(actors, party=party, session_id=session_id)
                if p_found and p_found in actors:
                    matched_key = p_found
            existing = dict(actors.get(matched_key) or {})

            if u_data.get("posture"):
                existing["posture"] = str(u_data["posture"])[:100]
            if u_data.get("current_action") or u_data.get("action"):
                existing["current_action"] = str(u_data.get("current_action") or u_data.get("action"))[:100]
            if u_data.get("holding") is not None:
                existing["holding"] = str(u_data["holding"])[:100]
            if u_data.get("stance"):
                existing["stance"] = str(u_data["stance"])[:60]
            if "composure" in u_data:
                existing["composure"] = str(u_data["composure"])[:50]
            if "is_wet" in u_data:
                existing["is_wet"] = 1 if u_data["is_wet"] else 0
            if "is_bloodied" in u_data:
                existing["is_bloodied"] = 1 if u_data["is_bloodied"] else 0
            if "climax_count" in u_data:
                existing["climax_count"] = int(u_data["climax_count"] or 0)
            if "in_refractory" in u_data:
                existing["in_refractory"] = 1 if u_data["in_refractory"] else 0
            if "tether_type" in u_data:
                existing["tether_type"] = str(u_data["tether_type"])[:50]
            if "tether_partner" in u_data:
                existing["tether_partner"] = str(u_data["tether_partner"])[:100]
            
            if "relative_position" in u_data:
                r_val = str(u_data["relative_position"]).strip() if u_data["relative_position"] else ""
                if r_val and r_val.lower() not in ("none", "clear", "default", "null", "false"):
                    existing["relative_position"] = r_val[:100]
                else:
                    existing.pop("relative_position", None)
                    existing.pop("relative_target", None)
                    
            if "tether" in u_data:
                t_val = str(u_data["tether"]).strip() if u_data["tether"] else ""
                if t_val and t_val.lower() not in ("none", "free", "unbound", "clear", "null", "false"):
                    existing["tether"] = t_val[:100]
                else:
                    existing.pop("tether", None)
                    existing["tether_type"] = "none"
                    existing["tether_partner"] = ""

            # Clothing delta updates with Auto-Cascading FSM (Invariant 1)
            cloth_val = u_data.get("clothing")
            if hasattr(cloth_val, "model_dump"):
                cloth_val = cloth_val.model_dump()
            if isinstance(cloth_val, dict):
                curr_cloth = dict(existing.get("clothing") or {
                    "top": "Clothed", "bottom": "Clothed", "under_top": "Worn", "under_bottom": "Worn"
                })
                for c_slot, c_val in cloth_val.items():
                    if c_val is not None:
                        s_slot = _canonical_clothing_slot(c_slot)
                        s_val = str(c_val)[:80]
                        curr_cloth = apply_garment_transition(curr_cloth, s_slot, s_val)
                existing["clothing"] = curr_cloth

            # Invariant 14: Downed or incapacitated combatants drop held weapons/shields
            st_low = str(existing.get("stance", "")).lower()
            pos_low = str(existing.get("posture", "")).lower()
            if st_low in ("downed", "incapacitated", "dead") or any(w in pos_low for w in ("downed", "unconscious", "deceased")):
                holding_val = str(existing.get("holding") or "").strip()
                if holding_val and holding_val.lower() not in ("empty hands", "dropped / empty hands", "none", ""):
                    dropped_items.append(f"{matched_key}'s {holding_val}")
                    existing["holding"] = "Dropped / Empty hands"

            # Removed garments are managed strictly via redress/straighten choices (not floor pickups)
            actors[matched_key] = existing

    # 2. Update Props (gated against canonical node room_props when available)
    _allowed_props_set = {str(x).strip().lower() for x in (allowed_room_props or []) if str(x).strip()} if allowed_room_props else None

    def _upsert_prop(p_name: str, p_state: str):
        if _allowed_props_set and not is_prop_allowed_for_node(p_name, p_state, _allowed_props_set):
            return
        target_k = p_name
        for existing_k in list(props.keys()):
            if existing_k.lower() == p_name.lower():
                target_k = existing_k
                break
        props[target_k] = p_state

    if _allowed_props_set:
        props = {
            pk: pv
            for pk, pv in props.items()
            if is_prop_allowed_for_node(pk, str(pv or ""), _allowed_props_set)
        }

    raw_props = updates.get("props") or updates.get("interactive_props") or []
    if hasattr(raw_props, "model_dump"):
        raw_props = raw_props.model_dump()
    if isinstance(raw_props, list):
        for p in raw_props:
            if hasattr(p, "model_dump"):
                p = p.model_dump()
            if isinstance(p, dict) and p.get("name"):
                p_name = str(p["name"])[:60]
                p_state = str(p.get("state", "Modified"))[:100]
                _upsert_prop(p_name, p_state)
            elif isinstance(p, str) and p.strip():
                p_name = p.strip()[:60]
                _upsert_prop(p_name, "Present")
    elif isinstance(raw_props, dict):
        for k, v in raw_props.items():
            p_name = str(k)[:60]
            p_state = str(v)[:100]
            _upsert_prop(p_name, p_state)

    # Remove room prop if an actor is currently holding it
    for a_data in actors.values():
        if isinstance(a_data, dict):
            h = str(a_data.get("holding") or "").strip()
            if h:
                matched_prop = next((k for k in props if k.lower() == h.lower()), None)
                if matched_prop:
                    props.pop(matched_prop, None)

    # Cap props to most recent 8 items
    if len(props) > 8:
        props = dict(list(props.items())[-8:])

    # 3. Update Intimate / Combat contact stages
    if updates.get("intimate_contact"):
        intimate_contact = str(updates["intimate_contact"])[:150]
    if updates.get("combat_focus"):
        combat_focus = str(updates["combat_focus"])[:150]
        
    if updates.get("dropped_items"):
        for d_item in updates["dropped_items"]:
            if d_item and str(d_item).strip() and str(d_item).strip() not in dropped_items:
                dropped_items.append(str(d_item).strip())

    # 4. Update Intimate Climax State & Invariant 13 Consequences
    climax_state = dict(current_state.get("climax_state") or {"partner_climaxed": False, "player_climaxed": False, "partner_climaxes": {}})
    climax_state.setdefault("partner_climaxes", {})
    if updates.get("player_climaxed") is not None:
        climax_state["player_climaxed"] = bool(updates["player_climaxed"])
    if updates.get("partner_climaxed") is not None:
        climax_state["partner_climaxed"] = bool(updates["partner_climaxed"])
    if "partner reached climax" in str(intimate_contact).lower() or "partner peaked" in str(intimate_contact).lower():
        climax_state["partner_climaxed"] = True

    p_match = find_player_actor_key(actors, party=party, session_id=session_id) or _match_actor_key("player", actors)

    if climax_state.get("player_climaxed"):
        if p_match in actors and isinstance(actors[p_match], dict):
            p_act = actors[p_match]
            p_act["climax_count"] = int(p_act.get("climax_count") or 0) + 1
            p_act["in_refractory"] = 1
            p_act["composure"] = COMPOSURE_EXHAUSTED
            p_act["is_wet"] = 1
            p_post = str(p_act.get("posture") or "").lower()
            if any(s in p_post for s in ("standing", "kneeling", "ready", "combat", "neutral")):
                p_act["posture"] = "Resting / Embracing after climax"

    if climax_state.get("partner_climaxed"):
        p_clim_map = climax_state.get("partner_climaxes")
        if isinstance(p_clim_map, dict) and p_clim_map:
            for pk, pv in p_clim_map.items():
                if pv:
                    m_p = _match_actor_key(pk, actors)
                    if m_p in actors and m_p != p_match and isinstance(actors[m_p], dict):
                        a_act = actors[m_p]
                        a_act["climax_count"] = int(a_act.get("climax_count") or 0) + 1
                        a_act["in_refractory"] = 1
                        a_act["composure"] = COMPOSURE_EXHAUSTED
                        a_act["is_wet"] = 1
                        a_post = str(a_act.get("posture") or "").lower()
                        if any(s in a_post for s in ("standing", "kneeling", "ready", "combat", "neutral")):
                            a_act["posture"] = "Resting / Embracing after climax"
        else:
            target_p = None
            if " with " in str(intimate_contact):
                cand_p = str(intimate_contact).split(" with ")[-1].split("(")[0].strip()
                if cand_p.lower() not in ("you", "player", "me", "myself", "hero", "partner", "none"):
                    target_p = cand_p
            if target_p:
                m_p = _match_actor_key(target_p, actors)
                if m_p in actors and m_p != p_match and isinstance(actors[m_p], dict):
                    a_act = actors[m_p]
                    a_act["climax_count"] = int(a_act.get("climax_count") or 0) + 1
                    a_act["in_refractory"] = 1
                    a_act["composure"] = COMPOSURE_EXHAUSTED
                    a_act["is_wet"] = 1
                    a_post = str(a_act.get("posture") or "").lower()
                    if any(s in a_post for s in ("standing", "kneeling", "ready", "combat", "neutral")):
                        a_act["posture"] = "Resting / Embracing after climax"
            else:
                for a_k, a_act in actors.items():
                    if a_k != p_match and isinstance(a_act, dict):
                        a_act["climax_count"] = int(a_act.get("climax_count") or 0) + 1
                        a_act["in_refractory"] = 1
                        a_act["composure"] = COMPOSURE_EXHAUSTED
                        a_act["is_wet"] = 1
                        a_post = str(a_act.get("posture") or "").lower()
                        if any(s in a_post for s in ("standing", "kneeling", "ready", "combat", "neutral")):
                            a_act["posture"] = "Resting / Embracing after climax"
                        break

    if len(dropped_items) > 10:
        dropped_items = dropped_items[-10:]

    res = {
        "actors": actors,
        "props": props,
        "intimate_contact": intimate_contact,
        "combat_focus": combat_focus,
        "dropped_items": dropped_items,
        "climax_state": climax_state,
    }
    if "excitement" in current_state:
        res["excitement"] = current_state["excitement"]
    if isinstance(updates, dict) and "excitement" in updates:
        res["excitement"] = updates["excitement"]
    if "intimacy_flow" in current_state and isinstance(current_state["intimacy_flow"], dict):
        res["intimacy_flow"] = copy.deepcopy(current_state["intimacy_flow"])
    if isinstance(updates, dict) and isinstance(updates.get("intimacy_flow"), dict):
        res["intimacy_flow"] = copy.deepcopy(updates["intimacy_flow"])
    if "dropped_item_meta" in current_state and isinstance(current_state["dropped_item_meta"], dict):
        res["dropped_item_meta"] = dict(current_state["dropped_item_meta"])
    if isinstance(updates, dict) and isinstance(updates.get("dropped_item_meta"), dict):
        res.setdefault("dropped_item_meta", {}).update(updates["dropped_item_meta"])
    if "pockets_emptied" in current_state and isinstance(current_state["pockets_emptied"], list):
        res["pockets_emptied"] = list(current_state["pockets_emptied"])
    if isinstance(updates, dict) and isinstance(updates.get("pockets_emptied"), list):
        merged_pockets = list(res.get("pockets_emptied") or [])
        for p in updates["pockets_emptied"]:
            if p not in merged_pockets:
                merged_pockets.append(p)
        res["pockets_emptied"] = merged_pockets

    if session_id:
        try:
            sync_state_dict_to_db(session_id, res)
        except Exception as e:
            log.warning(f"Failed to sync state dict to db in merge_physical_state_updates: {e}")

    return res


def restore_equipped_outfit(
    current_state: dict,
    party: list,
    scen_key: str = "fantasy",
    session_id: int = 0,
    *,
    session: Optional[dict] = None,
    preserve_removed_accessories: bool = False,
    draw_weapon: bool = False,
) -> dict:
    """Restores equipped clothing layers for party members and redresses conscious NPCs.

    When `preserve_removed_accessories=True`, removed accessory/outerwear slots stay removed
    (for sibling-room moves within the same building). Weapons are only placed in hand when
    `draw_weapon=True`.
    """
    if not isinstance(current_state, dict):
        return current_state

    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.items.equipment.slots import is_undergarment_slots_enabled

    actors = current_state.get("actors") or {}
    handled_keys = set()
    sess_row = session if isinstance(session, dict) else None
    eff_scen = scen_key
    if sess_row is None and session_id:
        try:
            sess_row = db.get_session_meta(session_id)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            sess_row = None
    if isinstance(sess_row, dict) and scen_key == "fantasy" and sess_row.get("scenario"):
        eff_scen = str(sess_row["scenario"])

    if party and isinstance(party, list):
        for entry in party:
            char = entry[0] if isinstance(entry, (tuple, list)) else entry
            inv = entry[1] if isinstance(entry, (tuple, list)) and len(entry) > 1 else (char.get("inventory") if isinstance(char, dict) else [])
            if not isinstance(char, dict) or not char.get("name"):
                continue
            c_name = char["name"]
            matched_key = _match_actor_key(c_name, actors)
            if matched_key not in actors:
                continue
            handled_keys.add(matched_key)
                
            a_data = actors[matched_key]
            if not isinstance(a_data, dict):
                continue
                
            stance = str(a_data.get("stance", "")).lower()
            if stance == "dead" or "deceased" in str(a_data.get("posture", "")).lower():
                continue
                
            canon_outfit = dict(a_data.get("canonical_outfit") or {})
            row_act: Optional[Dict[str, Any]] = None
            if session_id:
                try:
                    row_act = get_actor_physical_state(session_id, matched_key)
                    if not canon_outfit and row_act and row_act.get("canonical_outfit"):
                        canon_outfit = dict(row_act["canonical_outfit"])
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    row_act = None
            char_with_inv = dict(char)
            if inv and "inventory" not in char_with_inv:
                char_with_inv["inventory"] = inv
            wardrobe = resolve_canonical_wardrobe(char_with_inv, scen_key=eff_scen, session_id=session_id)

            fb_outerwear = canon_outfit.get("outerwear") or wardrobe[SLOT_OUTERWEAR]["item_name"] or "none"
            fb_top = canon_outfit.get("top") or wardrobe[SLOT_TOP]["item_name"] or "Clothed"
            fb_bottom = canon_outfit.get("bottom") or wardrobe[SLOT_BOTTOM]["item_name"] or "Clothed"
            fb_footwear = canon_outfit.get("footwear") or "Worn"
            char_app = char.get("appearance") if isinstance(char.get("appearance"), dict) else {}
            is_male_char = is_male_gender(str(char.get("gender") or char_app.get("gender") or ""))
            eff_sess_ctx = sess_row if isinstance(sess_row, dict) else {"scenario": eff_scen}
            undergarments_on = is_undergarment_slots_enabled(
                eff_scen,
                is_child=is_child_player_profile(eff_sess_ctx, char),
            )
            snap = _extract_equipped_garment_snapshot(
                inv,
                fallback_outerwear=fb_outerwear,
                fallback_top=fb_top,
                fallback_bottom=fb_bottom,
                fallback_footwear=fb_footwear,
                is_male=is_male_char,
                undergarments_enabled=undergarments_on,
            )

            u_top_def, u_bot_def = _infer_initial_undergarments_state(char, eff_scen, session_id)
            cloth = a_data.get("clothing") or {}
            row_cloth = (row_act or {}).get("clothing") if isinstance((row_act or {}).get("clothing"), dict) else {}

            u_top = (
                snap["under_top"]
                if snap["under_top"] is not None
                else (
                    _preserve_explicit_none_undergarment(cloth.get(SLOT_UNDER_TOP) if isinstance(cloth, dict) else None, SLOT_UNDER_TOP, is_male=is_male_char)
                    or _preserve_explicit_none_undergarment(canon_outfit.get(SLOT_UNDER_TOP), SLOT_UNDER_TOP, is_male=is_male_char)
                    or _preserve_explicit_none_undergarment(row_cloth.get(SLOT_UNDER_TOP), SLOT_UNDER_TOP, is_male=is_male_char)
                    or u_top_def
                )
            )
            u_bot = (
                snap["under_bottom"]
                if snap["under_bottom"] is not None
                else (
                    _preserve_explicit_none_undergarment(cloth.get(SLOT_UNDER_BOTTOM) if isinstance(cloth, dict) else None, SLOT_UNDER_BOTTOM, is_male=is_male_char)
                    or _preserve_explicit_none_undergarment(canon_outfit.get(SLOT_UNDER_BOTTOM), SLOT_UNDER_BOTTOM, is_male=is_male_char)
                    or _preserve_explicit_none_undergarment(row_cloth.get(SLOT_UNDER_BOTTOM), SLOT_UNDER_BOTTOM, is_male=is_male_char)
                    or u_bot_def
                )
            )

            from .continuity import classify_holding_kind, normalize_holding_is_empty

            if draw_weapon and snap["holding"]:
                actors[matched_key]["holding"] = snap["holding"]
            elif not draw_weapon:
                cur_hold_val = str(actors[matched_key].get("holding") or "").strip()
                if not normalize_holding_is_empty(cur_hold_val):
                    h_kind = classify_holding_kind(cur_hold_val, equipped_weapon=snap["holding"])
                    if h_kind != "portable_prop":
                        actors[matched_key]["holding"] = "Empty hands"
                else:
                    actors[matched_key]["holding"] = "Empty hands"

            # Restore canonical/equipped layers (preserving removed accessories within same building)
            if isinstance(cloth, dict):
                _acc_keep_slots = (SLOT_OUTERWEAR, SLOT_FOOTWEAR, *OPTIONAL_ACCESSORY_GARMENT_SLOTS)

                def _is_kept_removed(slot_key: str) -> bool:
                    if not preserve_removed_accessories or slot_key not in _acc_keep_slots:
                        return False
                    raw_cur = str(cloth.get(slot_key) or "").strip().lower()
                    return raw_cur.startswith("removed") or raw_cur == "removed"

                if not _is_kept_removed("outerwear"):
                    cloth["outerwear"] = snap["outerwear"]
                cloth["top"] = snap["top"]
                cloth["bottom"] = snap["bottom"]
                cloth["under_top"] = u_top
                cloth["under_bottom"] = u_bot
                if not _is_kept_removed("footwear"):
                    cloth["footwear"] = snap["footwear"]
                has_inv_list = isinstance(inv, list) and len(inv) > 0
                for opt_slot in OPTIONAL_ACCESSORY_GARMENT_SLOTS:
                    if _is_kept_removed(opt_slot):
                        continue
                    if opt_slot in snap["optional"]:
                        cloth[opt_slot] = snap["optional"][opt_slot]
                    elif not has_inv_list and canon_outfit.get(opt_slot) and str(canon_outfit[opt_slot]).strip().lower() not in ("", "none"):
                        cloth[opt_slot] = canon_outfit[opt_slot]
                    elif opt_slot in cloth:
                        cloth[opt_slot] = STATE_NONE
                actors[matched_key]["clothing"] = cloth
            actors[matched_key]["composure"] = COMPOSURE_COMPOSED

    # Also redress any conscious non-party NPC actors whose clothing was removed/undone during intimacy
    _undressed_tokens = ("removed", "none", "stripped", "pulled", "unbuttoned", "open", "disheveled", "displaced", "undone", "naked", "bare")
    if session_id and db.is_in_uow():
        has_unhandled_conscious = any(
            a_key not in handled_keys
            and isinstance(a_data, dict)
            and str(a_data.get("stance", "")).lower() not in ("dead", "incapacitated")
            and not any(
                w in str(a_data.get("posture", "")).lower()
                for w in ("deceased", "downed", "unconscious")
            )
            for a_key, a_data in actors.items()
        )
        if has_unhandled_conscious:
            try:
                db.get_contacts(session_id, resolve_relations=False, ensure_scene=False)
            except Exception:
                pass
    for a_key, a_data in actors.items():
        if a_key in handled_keys or not isinstance(a_data, dict):
            continue
        stance = str(a_data.get("stance", "")).lower()
        posture_low = str(a_data.get("posture", "")).lower()
        if stance in ("dead", "incapacitated") or any(w in posture_low for w in ("deceased", "downed", "unconscious")):
            continue
        cloth = a_data.get("clothing")
        canon_outfit = dict(a_data.get("canonical_outfit") or {})
        npc_contact = None
        if session_id:
            try:
                if not canon_outfit:
                    row_act = get_actor_physical_state(session_id, a_key)
                    if row_act and row_act.get("canonical_outfit"):
                        canon_outfit = dict(row_act["canonical_outfit"])
                npc_contact = db.get_contact(session_id, a_key, resolve_relations=False)
            except Exception:
                pass
        u_top_def, u_bot_def = _infer_initial_undergarments_state(
            npc_contact if isinstance(npc_contact, dict) else {"name": a_key, "gender": a_data.get("gender", "female")},
            scen_key=scen_key,
            session_id=session_id,
        )
        active_preset = str(a_data.get("active_outfit_preset") or "").strip()
        if not canon_outfit and (isinstance(npc_contact, dict) or (active_preset and a_data.get("wardrobe_meta"))):
            target_obj = npc_contact if isinstance(npc_contact, dict) else {"name": a_key, "gender": a_data.get("gender", "female")}
            w_npc = resolve_canonical_wardrobe(
                target_obj,
                scen_key=scen_key,
                session_id=session_id,
                preset_key=active_preset or None,
            )
            canon_outfit = {
                "outerwear": w_npc[SLOT_OUTERWEAR]["item_name"] or "none",
                "top": w_npc[SLOT_TOP]["item_name"] or "Clothed",
                "bottom": w_npc[SLOT_BOTTOM]["item_name"] or "Clothed",
                "under_top": STATE_NONE if w_npc[SLOT_UNDER_TOP]["state"] == STATE_NONE else (w_npc[SLOT_UNDER_TOP]["item_name"] or u_top_def),
                "under_bottom": STATE_NONE if w_npc[SLOT_UNDER_BOTTOM]["state"] == STATE_NONE else (w_npc[SLOT_UNDER_BOTTOM]["item_name"] or u_bot_def),
                "footwear": w_npc[SLOT_FOOTWEAR]["item_name"] or "Worn",
            }

        if isinstance(cloth, dict):
            if canon_outfit:
                cloth = redress_actor_to_canonical(cloth, canon_outfit)
            else:
                if any(t in str(cloth.get("top", "")).lower() for t in _undressed_tokens):
                    cloth["top"] = "Clothed"
                if any(t in str(cloth.get("bottom", "")).lower() for t in _undressed_tokens):
                    cloth["bottom"] = "Clothed"
                if any(t in str(cloth.get("outerwear", "")).lower() for t in _undressed_tokens):
                    cloth["outerwear"] = "none"
                if any(t in str(cloth.get("footwear", "")).lower() for t in _undressed_tokens):
                    cloth["footwear"] = "Worn"
                if any(t in str(cloth.get("under_top", "")).lower() for t in ("removed", "stripped", "pulled", "displaced", "unclasped", "undone")):
                    cloth["under_top"] = u_top_def
                if any(t in str(cloth.get("under_bottom", "")).lower() for t in ("removed", "stripped", "pulled", "displaced", "undone")):
                    cloth["under_bottom"] = u_bot_def
            actors[a_key]["clothing"] = cloth
            actors[a_key]["composure"] = COMPOSURE_COMPOSED
            
    # Clear dropped clothing items upon redressing (Invariant 11)
    dropped = list(current_state.get("dropped_items") or [])
    if dropped:
        cleaned_dropped = []
        drop_slots = ALL_GARMENT_SLOTS + OPTIONAL_ACCESSORY_GARMENT_SLOTS
        for d in dropped:
            d_str = str(d).lower()
            if any(slot in d_str for slot in drop_slots):
                continue
            cleaned_dropped.append(d)
        current_state["dropped_items"] = cleaned_dropped

    current_state["actors"] = actors
    return current_state


def handle_location_transition(
    current_state: dict,
    party: list = None,
    retained_names: set | list = None,
    session_id: int = 0,
    *,
    session: Optional[Dict[str, Any]] = None,
    npcs_by_name: Optional[Dict[str, Any]] = None,
    old_loc: str = "",
    new_loc: str = "",
    old_node_id: str = "",
    new_node_id: str = "",
    old_day: int = 1,
    old_min: int = 480,
    new_day: int = 1,
    new_min: int = 480,
    skip_minutes: int = 0,
    sleep_mode: str = "",
    active_incursion: Any = None,
    nodes_by_id: Optional[Mapping[str, Any]] = None,
    actions: Optional[list] = None,
) -> dict:
    """Purges location-bound room furniture/props while preserving actor postures, garments, and personal gear."""
    if not isinstance(current_state, dict):
        return {"actors": {}, "props": {}, "intimate_contact": "none", "combat_focus": "none"}

    party_names = set()
    allowed_names = set()
    if party and isinstance(party, list):
        for entry in party:
            char = entry[0] if isinstance(entry, (tuple, list)) else entry
            if isinstance(char, dict) and char.get("name"):
                p_clean = char["name"].strip().lower()
                party_names.add(p_clean)
                allowed_names.add(p_clean)

    if retained_names:
        for r_name in retained_names:
            if isinstance(r_name, str) and r_name.strip():
                allowed_names.add(r_name.strip().lower())
            elif isinstance(r_name, dict) and r_name.get("name"):
                allowed_names.add(r_name["name"].strip().lower())

    old_props = set(k.strip().lower() for k in (current_state.get("props") or {}).keys())

    actors = {}
    for name, data in (current_state.get("actors") or {}).items():
        if isinstance(data, dict):
            if allowed_names and not _is_name_allowed(name, allowed_names):
                continue
            actor_copy = dict(data)
            posture_lower = actor_copy.get("posture", "").lower()
            stance = actor_copy.get("stance", "")

            # Deceased characters: do not transition deceased non-party NPCs; preserve corpse posture without resurrection
            if stance == "Dead" or "deceased" in posture_lower:
                if not _is_name_allowed(name, party_names):
                    continue
                actor_copy["posture"] = "Deceased / Motionless"
                actor_copy["holding"] = "Dropped / Empty hands"
                actor_copy["stance"] = "Dead"
                actors[name] = actor_copy
                continue

            # Incapacitated / Downed characters: keep them down when arriving in new room
            if stance == "Incapacitated" or any(w in posture_lower for w in ("downed", "unconscious", "prone")):
                actor_copy["posture"] = "Downed / Unconscious in new area"
                actor_copy["holding"] = "Dropped / Empty hands"
                actor_copy["stance"] = "Incapacitated"
                actors[name] = actor_copy
                continue

            # Conscious characters arriving: reset sitting / resting / intimate postures to standing
            if any(w in posture_lower for w in (
                "seated", "sitting", "chair", "sofa", "couch", "bed", "mattress", "floor", "desk", "reclining",
                "kneeling", "lying", "aftercare", "aftershocks", "trembling", "cuddling", "embracing",
                "straddling", "maintaining", "receiving", "leaning back", "resting",
            )):
                actor_copy["posture"] = "Standing / arriving in new area"

            # 3-way holding lifecycle:
            # - room props drop on room exit
            # - weapons auto-holster on travel
            # - portable props persist across travel (umbrella auto-stows indoors unless kept)
            from .continuity import _has_keep_umbrella_indoor_intent, classify_holding_kind, is_umbrella_item

            raw_holding = str(actor_copy.get("holding") or "").strip()
            holding_low = raw_holding.lower()
            if holding_low:
                if holding_low in old_props:
                    actor_copy["holding"] = "Empty hands"
                else:
                    h_kind = classify_holding_kind(raw_holding, room_props=old_props)
                    if h_kind == "weapon":
                        actor_copy["holding"] = "Empty hands"
                    elif h_kind == "portable_prop" and is_umbrella_item(raw_holding):
                        try:
                            from mechanics.world.calendar import is_scene_sheltered_or_indoor

                            _dst_node = nodes_by_id.get(str(new_node_id or "").strip()) if isinstance(nodes_by_id, Mapping) else None
                            _dst_indoor = bool(
                                is_scene_sheltered_or_indoor(
                                    session if isinstance(session, dict) else None,
                                    current_node=_dst_node if isinstance(_dst_node, Mapping) else None,
                                    location=str(new_loc or ""),
                                )
                            )
                            if _dst_indoor and not _has_keep_umbrella_indoor_intent(actions):
                                actor_copy["holding"] = "Empty hands"
                        except Exception:
                            pass

            # Clear room-specific relative position anchor and stale posture qualifier upon room transition
            actor_copy.pop("relative_position", None)
            actor_copy.pop("relative_target", None)
            actor_copy["posture_qualifier"] = ""

            # If tether is anchored to an old room fixture or non-transitioned entity, clear it (preserve carried burdens)
            tether = str(actor_copy.get("tether") or actor_copy.get("tether_partner") or "").strip()
            if tether and not any(w in tether.lower() for w in ("carry", "holding", "carrying")):
                actor_copy.pop("tether", None)
                actor_copy["tether_type"] = "none"
                actor_copy["tether_partner"] = ""

            actors[name] = actor_copy

    new_state = {
        "actors": actors,
        "props": {},
        "intimate_contact": "none",
        "combat_focus": "none",
        "scene_position": "",
        "contact_surface": "",
        "dropped_items": [],
        "climax_state": {"partner_climaxed": False, "player_climaxed": False, "partner_climaxes": {}},
    }
    if "pockets_emptied" in current_state and isinstance(current_state["pockets_emptied"], list):
        new_state["pockets_emptied"] = list(current_state["pockets_emptied"])
    if "excitement" in current_state and isinstance(current_state["excitement"], dict):
        exc_copy = dict(current_state["excitement"])
        exc_copy["active"] = False
        exc_copy["last_act"] = "none"
        exc_copy["premature_finish"] = False
        exc_copy["partner_demanded"] = False
        exc_copy["unsatisfied_partner"] = ""
        exc_copy["unsatisfied_partners"] = []
        exc_copy["simultaneous_partner_climax"] = False
        exc_copy["mutual_group_climax"] = False
        new_state["excitement"] = exc_copy

    eff_session = (
        session
        if isinstance(session, dict)
        else ((db.get_session(session_id) if session_id and session_id > 0 else None) or {})
    )
    if isinstance(current_state.get("intimacy_flow"), dict):
        from mechanics.social.drives.constants import STAGE_KEY_MAP
        from mechanics.social.drives.wants import normalize_stage_code

        flow_copy = copy.deepcopy(current_state["intimacy_flow"])
        dp_single = eff_session.get("dialogue_partner")
        dp_list = eff_session.get("dialogue_partners")
        has_active_dlg = bool(
            (isinstance(dp_single, str) and dp_single.strip() and dp_single.strip().lower() != "none")
            or (isinstance(dp_single, (list, tuple)) and any(str(x or "").strip() for x in dp_single))
            or (isinstance(dp_list, (list, tuple)) and any(str(x or "").strip() for x in dp_list))
        )
        cur_flow_stage = normalize_stage_code(flow_copy.get("stage"), default="S0")
        if cur_flow_stage in ("S3", "S4", "S5", "S6"):
            next_flow_stage = "S2" if has_active_dlg else "S0"
            flow_copy["stage"] = next_flow_stage
            flow_copy["stage_key"] = STAGE_KEY_MAP[next_flow_stage]
            flow_copy["scene_position"] = ""
            flow_copy["contact_surface"] = ""
            if next_flow_stage == "S0":
                flow_copy["romantic_heat"] = 0
                flow_copy["active_bid"] = None
        elif cur_flow_stage in ("S1", "S2"):
            if has_active_dlg:
                flow_copy["stage"] = cur_flow_stage
                flow_copy["stage_key"] = STAGE_KEY_MAP[cur_flow_stage]
            else:
                flow_copy["stage"] = "S0"
                flow_copy["stage_key"] = STAGE_KEY_MAP["S0"]
                flow_copy["romantic_heat"] = 0
                flow_copy["active_bid"] = None
        else:
            flow_copy["stage"] = cur_flow_stage
            flow_copy["stage_key"] = STAGE_KEY_MAP.get(cur_flow_stage, "social")

        if "excitement" in new_state and isinstance(new_state["excitement"], dict):
            new_state["excitement"]["bar_visible"] = flow_copy["stage"] in ("S1", "S2")
            new_state["excitement"]["stage"] = flow_copy["stage"]
            new_state["excitement"]["stage_key"] = flow_copy["stage_key"]
        new_state["intimacy_flow"] = flow_copy
    
    # Auto-redress upon transitioning locations (preserve removed accessories across sibling rooms in same building)
    from .continuity import are_locations_same_building

    same_building = (
        False
        if sleep_mode
        else are_locations_same_building(
            session_id,
            old_node_id=old_node_id,
            new_node_id=new_node_id,
            old_loc=old_loc,
            new_loc=new_loc,
            nodes_by_id=nodes_by_id,
        )
    )
    resolved_scen = str(eff_session.get("scenario") or eff_session.get("scenario_key") or "fantasy")
    new_state = restore_equipped_outfit(
        new_state,
        party,
        scen_key=resolved_scen,
        session_id=session_id,
        session=session if isinstance(session, dict) else None,
        preserve_removed_accessories=same_building,
        draw_weapon=False,
    )
    if session is not None or new_loc or old_loc or new_node_id:
        try:
            from mechanics.characters.wardrobe.resolver import evaluate_turn_wardrobe_transitions

            new_state = evaluate_turn_wardrobe_transitions(
                new_state,
                session=session,
                party=party,
                npcs_by_name=npcs_by_name,
                old_loc=old_loc,
                new_loc=new_loc,
                old_node_id=old_node_id,
                new_node_id=new_node_id,
                old_day=old_day,
                old_min=old_min,
                new_day=new_day,
                new_min=new_min,
                skip_minutes=skip_minutes,
                sleep_mode=sleep_mode,
                retained_names=retained_names,
                active_incursion=active_incursion,
                location_changed=True if (new_loc and new_loc != old_loc) or (new_node_id and new_node_id != old_node_id) else None,
            )
        except Exception:
            pass
    return new_state


def classify_wearable_gift_slot(
    item_dict: Optional[Dict[str, Any]] = None,
    item_name: str = "",
) -> Optional[str]:
    """
    Classifies a gifted item into a canonical NPC `gifted_wardrobe` category
    (`Lingerie`, `Outerwear`, `Top`, `Bottom`, `Footwear`, `Accessory`),
    or returns `None` for non-wearable gifts (food, drinks, plushies, candles, etc.).
    """
    it = item_dict if isinstance(item_dict, dict) else {}
    meta = it.get("metadata") if isinstance(it.get("metadata"), dict) else {}
    if not meta and it.get("effect"):
        try:
            from mechanics.items.envelope import parse_item
            parsed = parse_item(it)
            if isinstance(parsed, dict):
                meta = parsed
        except Exception:
            meta = {}

    name_low = str(item_name or it.get("name") or meta.get("name") or "").strip().lower()
    itype_low = str(it.get("item_type") or meta.get("item_type") or "").strip().lower()
    slot_low = str(it.get("slot") or meta.get("slot") or "").strip().lower()

    if itype_low in ("food", "drink", "potion", "consumable", "spellbook", "weapon", "shield"):
        return None

    if (
        itype_low == "lingerie"
        or slot_low == "lingerie"
        or any(k in name_low for k in ("lingerie", "corset", "bra", "panties", "garter", "babydoll", "negligee", "teddy"))
    ):
        return "Lingerie"

    if (
        itype_low == "outerwear"
        or slot_low == "outerwear"
        or any(k in name_low for k in ("coat", "blazer", "jacket", "cardigan", "parka", "overcoat", "cape", "bathrobe"))
    ):
        return "Outerwear"

    if (
        itype_low == "top"
        or slot_low == "top"
        or any(k in name_low for k in (
            "blouse", "shirt", "sweater", "hoodie", "tunic", "vest", "dress", "sundress", "gown", "camisole",
            "pajama", "pyjama", "nightgown", "nightie", "sleepwear", "sleep shirt", "sleep shorts", "nightshirt", "silk slip",
        ))
    ):
        return "Top"

    if (
        itype_low == "bottom"
        or slot_low == "bottom"
        or any(k in name_low for k in ("skirt", "slacks", "trousers", "jeans", "shorts", "leggings"))
    ):
        return "Bottom"

    if (
        itype_low in ("shoes", "footwear")
        or slot_low in ("shoes", "footwear")
        or any(k in name_low for k in ("sneakers", "loafers", "heels", "boots", "sandals"))
    ):
        return "Footwear"

    if (
        itype_low == "accessory"
        or slot_low.startswith("accessory")
        or any(
            k in name_low
            for k in (
                "necklace", "locket", "pendant", "ring", "bracelet", "watch", "wristwatch",
                "hairpin", "ribbon", "tie", "scarf", "earrings", "choker", "glasses", "sunglasses", "cuffs",
            )
        )
    ):
        return "Accessory"

    if itype_low in ("clothing", "apparel", "garment", "outfit", "sleepwear"):
        return "Top"

    return None


def apply_wearable_gift_to_npc(
    session_id: int,
    character_id: int,
    npc_name: str,
    item_dict: Optional[Dict[str, Any]] = None,
    item_name: str = "",
    *,
    scen_key: str = "",
    location_str: str = "",
    node_id: str = "",
    current_day: Optional[int] = None,
    current_minute: Optional[int] = None,
) -> Optional[str]:
    """
    Persists a gifted wearable garment/accessory/lingerie into the recipient NPC's
    `basic_info.gifted_wardrobe_by_preset` + legacy `gifted_wardrobe`, and updates their
    live `physical_state` wardrobe only when venue/preset-appropriate.
    """
    if not session_id or not npc_name:
        return None
    clean_item = str(item_name or (item_dict or {}).get("name") or "").strip()
    if not clean_item:
        return None
    slot_cat = classify_wearable_gift_slot(item_dict, clean_item)
    if not slot_cat:
        return None

    contact = db.get_contact(session_id, npc_name, character_id)
    if not contact and character_id:
        contact = db.get_contact(session_id, npc_name, 0)
    if not contact:
        slug = npc_name.lower().strip().replace(" ", "_")
        contact = db.get_contact(session_id, slug, character_id) or db.get_contact(session_id, slug, 0)

    s_row = {}
    if session_id:
        try:
            s_row = db.get_session(session_id) or {}
        except Exception:
            s_row = {}

    child_blocked = False
    try:
        from mechanics.characters.rosters.origin_mode import is_child_player_profile

        giver_char = None
        if character_id:
            giver_char = db.get_character_by_id(int(character_id))
        if giver_char is None and session_id:
            for cand_c in (db.get_session_characters(int(session_id)) or []):
                if isinstance(cand_c, dict) and (
                    not character_id or int(cand_c.get("id") or 0) == int(character_id)
                ):
                    giver_char = cand_c
                    break
        child_blocked = bool(
            (isinstance(s_row, dict) and s_row.get("_has_child_romance_block"))
            or is_child_player_profile(s_row, giver_char)
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        child_blocked = False

    loc_val = str(location_str or s_row.get("current_location") or "")
    nid_val = str(node_id or s_row.get("current_node_id") or "")
    scen_val = str(scen_key or s_row.get("scenario") or s_row.get("scenario_key") or "fantasy")
    day_val = int(current_day if current_day is not None else (s_row.get("current_day") or 1))
    min_val = int(current_minute if current_minute is not None else (s_row.get("current_minute") if s_row.get("current_minute") is not None else 480))

    npc_disp = str((contact or {}).get("name") or npc_name).strip()
    state = db.get_session_physical_state(session_id)
    cur_active_preset = ""
    matched_key = ""
    if isinstance(state, dict) and isinstance(state.get("actors"), dict):
        matched_key = _match_actor_key(npc_disp, state["actors"])
        if matched_key in state["actors"] and isinstance(state["actors"][matched_key], dict):
            cur_active_preset = str(state["actors"][matched_key].get("active_outfit_preset") or "")

    routed_blocked = False
    try:
        from mechanics.characters.wardrobe.requests import route_wearable_gift_to_preset

        routed = route_wearable_gift_to_preset(
            item_dict,
            clean_item,
            contact or {"name": npc_disp},
            scen_key=scen_val,
            location_str=loc_val,
            node_id=nid_val,
            current_day=day_val,
            current_minute=min_val,
            current_active_preset=cur_active_preset,
            child_romance_blocked=child_blocked,
        )
        binfo = routed["basic_info"]
        should_equip_now = bool(routed.get("should_equip_now"))
        routed_blocked = routed.get("defer_note") == "blocked_child_safety"
        slot_cat = routed.get("slot_category") or slot_cat
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        binfo = dict((contact or {}).get("basic_info") or {})
        try:
            from mechanics.characters.wardrobe.requests import is_spicy_wearable_gift

            is_spicy_fallback = is_spicy_wearable_gift(item_dict, clean_item)
        except Exception:
            is_spicy_fallback = slot_cat == "Lingerie"
        if child_blocked or is_spicy_fallback:
            # Fail closed on routing exceptions for spicy wearables or child-blocked contexts
            should_equip_now = False
            routed_blocked = True
        else:
            gw = dict(binfo.get("gifted_wardrobe") or {})
            gw[slot_cat] = clean_item
            binfo["gifted_wardrobe"] = gw
            should_equip_now = True

    if routed_blocked:
        return None

    npc_id_val = str((contact or {}).get("npc_id") or npc_name.lower().strip().replace(" ", "_"))
    db.upsert_contact(
        session_id=session_id,
        character_id=character_id,
        npc_id=npc_id_val,
        name=npc_disp,
        basic_info=binfo,
    )

    if should_equip_now:
        try:
            if isinstance(state, dict) and isinstance(state.get("actors"), dict) and matched_key in state["actors"]:
                actor = state["actors"][matched_key]
                if isinstance(actor, dict):
                    cloth = dict(actor.get("clothing") or {})
                    canon = dict(actor.get("canonical_outfit") or {})
                    if slot_cat == "Outerwear":
                        cloth[SLOT_OUTERWEAR] = clean_item
                        canon[SLOT_OUTERWEAR] = clean_item
                    elif slot_cat == "Top":
                        cloth[SLOT_TOP] = clean_item
                        canon[SLOT_TOP] = clean_item
                    elif slot_cat == "Bottom":
                        cloth[SLOT_BOTTOM] = clean_item
                        canon[SLOT_BOTTOM] = clean_item
                    elif slot_cat == "Footwear":
                        cloth[SLOT_FOOTWEAR] = clean_item
                        canon[SLOT_FOOTWEAR] = clean_item
                    elif slot_cat == "Lingerie":
                        is_male_actor = "none (n/a)" in str(cloth.get(SLOT_UNDER_TOP, "")).lower()
                        if not is_male_actor:
                            cloth[SLOT_UNDER_TOP] = f"Worn ({clean_item})"
                            canon[SLOT_UNDER_TOP] = f"Worn ({clean_item})"
                        cloth[SLOT_UNDER_BOTTOM] = f"Worn ({clean_item})"
                        canon[SLOT_UNDER_BOTTOM] = f"Worn ({clean_item})"
                    elif slot_cat == "Accessory":
                        cur_top = str(cloth.get(SLOT_TOP) or "Clothed")
                        if clean_item.lower() not in cur_top.lower():
                            cloth[SLOT_TOP] = f"{cur_top} (wearing {clean_item})"
                        cur_canon_top = str(canon.get(SLOT_TOP) or cur_top)
                        if clean_item.lower() not in cur_canon_top.lower():
                            canon[SLOT_TOP] = f"{cur_canon_top} (wearing {clean_item})"
                    actor["clothing"] = cloth
                    actor["canonical_outfit"] = canon
                    state["actors"][matched_key] = actor
                    db.update_session_physical_state(session_id, state)
                    sync_state_dict_to_db(session_id, state)
        except Exception:
            pass

    return slot_cat
