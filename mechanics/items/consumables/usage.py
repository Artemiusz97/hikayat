from __future__ import annotations

import copy
import json
import math
import re
import zlib
from contextlib import nullcontext
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import db
from mechanics.system.skill_check import resolve_check

from .catalog import CONSUMABLE_ARCHETYPES
from .effects import (
    apply_slotted_consumable_status,
    build_consumable_status_instance,
    compute_abs_minute_day0,
)
from .metadata import (
    can_share_consumable,
    compute_consumable_restore,
    normalize_consumable_metadata,
    parse_consumable_metadata,
    parse_digital_item_metadata,
    is_digital_item,
    parse_item_tier,
    is_key_item,
    is_giftable_item,
    parse_item_effect,
    serialize_consumable_metadata,
)


def _resolve_effective_caps(
    user_id: int,
    char: Mapping[str, Any] | None,
    session_id: Optional[int],
) -> Tuple[int, int]:
    """Return `(effective_max_hp, effective_max_mp)` including equipped gear and active status bonuses."""
    from content import character_data as cd
    c_dict = dict(char) if isinstance(char, Mapping) else {}
    c_lvl_cap = max(1, int(c_dict.get("level") or 1))
    _fb_hp = cd.derive_hp(int(c_dict.get("end_") or 1), c_lvl_cap)
    _fb_mp = cd.derive_mp(int(c_dict.get("end_") or 1), int(c_dict.get("int_") or 1), c_lvl_cap)
    base_hp = max(1, int(c_dict.get("max_hp") or c_dict.get("hp") or _fb_hp))
    base_mp = max(0, int(c_dict.get("max_mp") if c_dict.get("max_mp") is not None else _fb_mp))
    if not user_id or not c_dict:
        return base_hp, base_mp
    try:
        if "status_effects" not in c_dict or c_dict.get("status_effects") is None:
            c_dict["status_effects"] = db.get_status_effects(
                user_id,
                character_id=c_dict.get("id"),
                session_id=session_id,
            ) or []
        eq_map = db.call_with_supported_kwargs(
            db.get_equipment,
            user_id,
            char=c_dict,
            session_id=session_id,
        ) or {}
        eq_list = [v for v in eq_map.values() if isinstance(v, dict)]
        if eq_list or c_dict.get("status_effects"):
            from mechanics.combat.attributes import calculate_combat_attributes

            attrs = calculate_combat_attributes(
                c_dict,
                eq_list,
                scenario=str(c_dict.get("scenario") or "fantasy"),
                allow_non_combat=True,
                session_id=int(session_id or 0),
            )
            return (
                max(1, int(attrs.get("effective_max_hp") or base_hp)),
                max(0, int(attrs.get("effective_max_mp") if attrs.get("effective_max_mp") is not None else base_mp)),
            )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return base_hp, base_mp


_TIMED_CONSUMABLE_MIRROR_NAMES: frozenset[str] = frozenset({
    "drowsy", "asleep", "loosened", "aroused", "relaxed & warm",
    "well-fed", "refreshed", "focused", "tipsy", "drunk",
    "pheromone aura", "scent-masked", "poisoned", "weakened",
})


def _clean_status_label_lower(entry: Any) -> str:
    raw = str(entry.get("name") or "") if isinstance(entry, Mapping) else str(entry or "")
    return re.sub(r"\s*\[.*?\]", "", raw).strip().lower()


def _session_now_abs_minute(session: Mapping[str, Any] | None) -> int:
    cur_day = max(1, int((session or {}).get("current_day") or 1))
    cur_min = int((session or {}).get("current_minute") or 480) % 1440
    return compute_abs_minute_day0(cur_day, cur_min)


def _is_in_desire_room_sandbox(session: Mapping[str, Any] | None, session_id: Optional[int] = None) -> bool:
    from mechanics.intimacy.desire_room import is_session_in_desire_room

    return bool(is_session_in_desire_room(dict(session) if isinstance(session, Mapping) else None, session_id=session_id))


def _is_alcohol_status_entry(entry: Any) -> bool:
    if isinstance(entry, Mapping):
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
        if bool(meta.get("is_alcohol")) or str(meta.get("alcohol_stage") or "").strip().lower() in ("tipsy", "drunk"):
            return True
    return _clean_status_label_lower(entry) in ("tipsy", "drunk")


def _strip_alcohol_statuses(status_effects: Sequence[Any]) -> Tuple[List[Any], bool]:
    kept: List[Any] = []
    removed = False
    for entry in (status_effects or ()):
        if _is_alcohol_status_entry(entry):
            removed = True
            continue
        kept.append(entry)
    return kept, removed


def _extract_tipsy_cha_lift(status_effects: Sequence[Any]) -> int:
    for entry in (status_effects or ()):
        if not isinstance(entry, Mapping) or not _is_alcohol_status_entry(entry):
            continue
        meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
        mods = meta.get("modifiers") if isinstance(meta.get("modifiers"), Mapping) else {}
        sp = mods.get("special_deltas") if isinstance(mods.get("special_deltas"), Mapping) else {}
        cha_v = int(sp.get("CHA") or 0)
        if cha_v > 0:
            return cha_v
        if mods.get("cha_cap") is not None:
            return int(mods.get("cha_cap") or 0)
    return 0


def _build_status_instance_for_item(
    item: Mapping[str, Any],
    existing_statuses: Sequence[Any],
    now_abs_minute: int,
    *,
    source: str = "consumable",
) -> Tuple[Optional[Dict[str, Any]], bool]:
    raw_meta = parse_consumable_metadata(item)
    norm_meta = normalize_consumable_metadata(raw_meta, item)
    arch_id = str(norm_meta.get("archetype_id") or "").strip().lower()
    is_alcohol = bool(norm_meta.get("is_alcohol") or arch_id == "alcohol_spirit")
    is_drunk_escalation = bool(is_alcohol and any(_is_alcohol_status_entry(s) for s in (existing_statuses or ())))

    build_item: Mapping[str, Any] = item
    if is_alcohol and not isinstance(norm_meta.get("alcohol_stages"), Mapping):
        enriched_meta = copy.deepcopy(norm_meta)
        enriched_meta["is_alcohol"] = True
        enriched_meta["alcohol_stages"] = copy.deepcopy(CONSUMABLE_ARCHETYPES["alcohol_spirit"]["alcohol_stages"])
        build_item = {**dict(item), "effect": serialize_consumable_metadata(enriched_meta)}

    new_inst = build_consumable_status_instance(
        build_item,
        now_abs_minute=now_abs_minute,
        source=source,
        is_drunk_escalation=is_drunk_escalation,
    )
    if new_inst is not None and is_drunk_escalation:
        mods = new_inst.setdefault("metadata", {}).setdefault("modifiers", {})
        cha_cap = int(mods.get("cha_cap") or 0)
        if cha_cap > 0:
            prev_cha = _extract_tipsy_cha_lift(existing_statuses)
            eff_cha = min(prev_cha if prev_cha > 0 else cha_cap, cha_cap)
            sp = mods.setdefault("special_deltas", {})
            sp["CHA"] = eff_cha
    return new_inst, is_drunk_escalation


def _is_consumable_mirror_status(entry: Any, now_abs_minute: int) -> bool:
    if not isinstance(entry, Mapping):
        return False
    name_low = _clean_status_label_lower(entry)
    if not name_low:
        return False
    meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
    exp = meta.get("expires_at_minute")
    if exp is not None:
        try:
            if int(exp) <= int(now_abs_minute):
                return False
        except (TypeError, ValueError):
            pass
    if (
        meta.get("consumable_slot")
        or meta.get("archetype_id")
        or exp is not None
        or name_low in _TIMED_CONSUMABLE_MIRROR_NAMES
    ):
        return True
    return False


def sync_npc_consumable_statuses_to_drive_state(
    session_id: int,
    npc_name: str,
    status_effects: Sequence[Any],
    *,
    now_abs_minute: int = 0,
) -> List[Dict[str, Any]]:
    """Mirror active timed NPC consumable statuses into `npc_social_composure.drive_state_json`."""
    if not session_id or not str(npc_name or "").strip():
        return []
    drive_state = db.get_npc_drive_state(int(session_id), str(npc_name).strip()) or {}
    mirrored = [
        copy.deepcopy(dict(s))
        for s in (status_effects or ())
        if _is_consumable_mirror_status(s, now_abs_minute)
    ]
    drive_state["active_consumable_statuses"] = mirrored
    db.upsert_npc_drive_state(int(session_id), str(npc_name).strip(), drive_state)
    return mirrored


def hydrate_npc_consumable_statuses(
    session_id: int,
    npcs: List[Any],
    *,
    now_abs_minute: int = 0,
) -> List[Any]:
    """Hydrate unexpired mirrored consumable statuses from `drive_state_json` onto NPC dicts and prune expired ones."""
    if not session_id or not isinstance(npcs, list):
        return npcs if isinstance(npcs, list) else []
    for npc in npcs:
        if not isinstance(npc, dict):
            continue
        npc_name = str(npc.get("name") or "").strip()
        if not npc_name:
            continue
        drive_state = db.get_npc_drive_state(int(session_id), npc_name) or {}
        stored = [dict(s) for s in (drive_state.get("active_consumable_statuses") or []) if isinstance(s, Mapping)]
        valid_stored = [s for s in stored if _is_consumable_mirror_status(s, now_abs_minute)]
        if len(valid_stored) != len(stored):
            drive_state["active_consumable_statuses"] = valid_stored
            db.upsert_npc_drive_state(int(session_id), npc_name, drive_state)

        cur_effs: List[Any] = []
        for entry in (npc.get("status_effects") or []):
            if isinstance(entry, Mapping):
                e_meta = entry.get("metadata") if isinstance(entry.get("metadata"), Mapping) else {}
                e_exp = e_meta.get("expires_at_minute")
                if e_exp is not None:
                    try:
                        if int(e_exp) <= int(now_abs_minute):
                            continue
                    except (TypeError, ValueError):
                        pass
            cur_effs.append(entry)

        for vs in valid_stored:
            vs_meta = vs.get("metadata") if isinstance(vs.get("metadata"), Mapping) else {}
            vs_slot = str(vs_meta.get("consumable_slot") or "").strip().lower()
            vs_name = _clean_status_label_lower(vs)
            if vs_slot:
                cur_effs, _ = apply_slotted_consumable_status(cur_effs, vs)
            else:
                cur_effs = [
                    e for e in cur_effs
                    if _clean_status_label_lower(e) != vs_name
                ]
                cur_effs.append(copy.deepcopy(vs))
        npc["status_effects"] = cur_effs
    return npcs


def hydrate_session_npc_consumable_statuses(session: Optional[Dict[str, Any]]) -> None:
    """Hydrate mirrored consumable statuses onto both `current_npcs` and `party_npcs` of a session dict."""
    if not isinstance(session, dict):
        return
    sid = int(session.get("id") or 0)
    if sid <= 0:
        return
    now_abs = _session_now_abs_minute(session)
    if isinstance(session.get("current_npcs"), list) and session["current_npcs"]:
        hydrate_npc_consumable_statuses(sid, session["current_npcs"], now_abs_minute=now_abs)
    if isinstance(session.get("party_npcs"), list) and session["party_npcs"]:
        hydrate_npc_consumable_statuses(sid, session["party_npcs"], now_abs_minute=now_abs)


def _apply_excitement_boost(
    session_id: Optional[int],
    session: Optional[Dict[str, Any]],
    actor_name: str,
    boost: int,
    *,
    aroused_turns: int = 4,
) -> int:
    """Lift actor's excitement meter by `boost`, clamped `<= 85` (never forces instant climax)."""
    if not actor_name or boost <= 0:
        return 0
    phys_st: Dict[str, Any] = {}
    if isinstance(session, dict) and isinstance(session.get("physical_state"), dict):
        phys_st = copy.deepcopy(session["physical_state"])
    elif session_id:
        loaded = db.get_session_physical_state(int(session_id))
        if isinstance(loaded, dict):
            phys_st = copy.deepcopy(loaded)

    exc = phys_st.setdefault("excitement", {})
    actors = exc.setdefault("actors", {})
    clean_nm = str(actor_name).strip()
    matched_key = next(
        (k for k in actors if str(k).strip().lower() == clean_nm.lower()),
        None,
    )
    if matched_key is None:
        matched_key = clean_nm
        actors[matched_key] = {
            "meter": 0,
            "max": 100,
            "delta": 0,
            "status": "Aroused",
            "aroused_turns": aroused_turns,
        }
    entry = actors[matched_key]
    cur_m = int(entry.get("meter") or 0)
    new_m = cur_m if cur_m >= 85 else min(85, cur_m + int(boost))
    entry["meter"] = new_m
    entry["delta"] = max(0, new_m - cur_m)
    entry["status"] = "Aroused"
    entry["aroused_turns"] = max(int(entry.get("aroused_turns") or 0), int(aroused_turns))

    if isinstance(session, dict):
        session["physical_state"] = phys_st
    if session_id:
        db.update_session_physical_state(int(session_id), phys_st)
    return new_m


def _apply_npc_vibe_and_energy_lift(
    session_id: int,
    npc_name: str,
    *,
    vibe_delta: int = 0,
    energy_delta: int = 0,
    share_log_entry: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Update `npc_social_composure` vibe, social energy, and optional `shared_consumable_log`."""
    from mechanics.social.conversation.pacing import VIBE_MAX, VIBE_MIN, _derive_vibe_tier

    existing = db.get_npc_social_composure(session_id, npc_name) or {}
    max_comp = max(20, int(existing.get("max_composure") or 100))
    cur_comp = int(existing.get("current_composure") if existing.get("current_composure") is not None else max_comp)
    new_comp = max(0, min(max_comp, cur_comp + int(energy_delta or 0)))

    prev_vibe = max(VIBE_MIN, min(VIBE_MAX, int(existing.get("vibe_score") or 0)))
    new_vibe = max(VIBE_MIN, min(VIBE_MAX, prev_vibe + int(vibe_delta or 0)))
    new_vibe_tier = _derive_vibe_tier(new_vibe)

    drive_state = db.get_npc_drive_state(session_id, npc_name) or {}
    if share_log_entry is not None:
        log_list = [e for e in (drive_state.get("shared_consumable_log") or []) if isinstance(e, dict)]
        log_list.append(share_log_entry)
        drive_state["shared_consumable_log"] = log_list[-24:]

    return db.upsert_npc_social_composure(
        session_id,
        npc_name,
        current_composure=new_comp,
        max_composure=max_comp,
        vibe_score=new_vibe,
        vibe_tier=new_vibe_tier,
        drive_state_json=json.dumps(drive_state, default=str),
    )


def _check_consumable_safety_gates(
    item: Mapping[str, Any],
    *,
    session: Optional[Mapping[str, Any]],
    actor_char: Optional[Mapping[str, Any]],
    target_npc_or_char: Optional[Mapping[str, Any]] = None,
    contact: Optional[Mapping[str, Any]] = None,
    session_id: Optional[int] = None,
    target_name: str = "",
    target_is_player: bool = False,
) -> Tuple[bool, str]:
    """Enforce NSFW, non-child, and alcohol safety gates before any inventory deduction."""
    from content.scenario_data import is_nsfw_scenario
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.characters.rosters.roster_tags import is_child_record

    norm = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    arch_id = str(norm.get("archetype_id") or "").strip().lower()
    narr_eff = str(norm.get("narrative_effect") or "").strip().lower()
    scen_key = str((session or {}).get("scenario") or (actor_char or {}).get("scenario") or "fantasy")
    is_nsfw = bool(is_nsfw_scenario(scen_key))

    pc_is_child = bool(is_child_player_profile(session, actor_char))
    tgt_is_child = False
    if target_is_player:
        if target_npc_or_char:
            tgt_is_child = bool(is_child_player_profile(session, target_npc_or_char))
    else:
        for cand_rec in (target_npc_or_char, contact):
            if cand_rec and is_child_record(cand_rec, scen_key=scen_key):
                tgt_is_child = True
                break
        if not tgt_is_child:
            eff_sid_g = int(session_id or (session or {}).get("id") or 0)
            eff_tname_g = str(
                target_name
                or (target_npc_or_char or {}).get("name")
                or (contact or {}).get("name")
                or ""
            ).strip()
            if eff_sid_g and eff_tname_g:
                try:
                    wr_rec = db.get_world_roster_npc(eff_sid_g, eff_tname_g, include_legacy_rosters=True)
                    if wr_rec and is_child_record(wr_rec, scen_key=scen_key):
                        tgt_is_child = True
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass

    is_nsfw_item = bool(
        norm.get("requires_nsfw")
        or arch_id in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil")
        or narr_eff in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil")
    )
    if is_nsfw_item and (not is_nsfw or pc_is_child or tgt_is_child):
        return False, "🚫 This adult narrative item cannot be used in SFW scenarios or with child characters."

    if bool(norm.get("is_alcohol") or arch_id == "alcohol_spirit") and (pc_is_child or tgt_is_child):
        return False, "🚫 Alcoholic items cannot be used by or shared with child characters."

    if (
        arch_id in ("covert_toxin", "sleeping_draught", "truth_serum")
        or narr_eff in ("covert_toxin", "sleeping_draught", "truth_serum")
    ) and (pc_is_child or tgt_is_child):
        return False, "🚫 Covert vials cannot be used by or against child characters."

    return True, ""


def _resolve_npc_and_contact(
    session_id: Optional[int],
    session: Optional[Dict[str, Any]],
    target_name: str,
    char_id: int,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], bool]:
    """Find target NPC across both `current_npcs` & `party_npcs`, plus contact record."""
    target_low = str(target_name or "").strip().lower()
    curr_npcs = list(session.get("current_npcs") or []) if isinstance(session, dict) else []
    party_npcs = (
        list(session.get("party_npcs") or [])
        if isinstance(session, dict) and isinstance(session.get("party_npcs"), list)
        else (db.get_session_party_npcs(int(session_id)) if session_id else [])
    )

    in_curr = next(
        (n for n in curr_npcs if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == target_low),
        None,
    )
    in_party = next(
        (n for n in party_npcs if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == target_low),
        None,
    )

    contact: Optional[Dict[str, Any]] = None
    if session_id and target_low:
        slug = target_low.replace(" ", "_")
        contact = db.get_contact(int(session_id), slug, char_id)
        if not contact and char_id:
            contact = db.get_contact(int(session_id), slug, 0)
        if not contact:
            for c in db.get_contacts(int(session_id), char_id):
                if (
                    str(c.get("name") or "").strip().lower() == target_low
                    or str(c.get("npc_id") or "").strip().lower() == slug
                ):
                    contact = c
                    break

    return (in_curr or in_party), contact, curr_npcs, party_npcs, (in_party is not None)


def _evaluate_consumable_taste_reaction(
    item: Mapping[str, Any],
    meta: Mapping[str, Any],
    target_npc: Optional[Mapping[str, Any]],
    contact: Optional[Mapping[str, Any]],
) -> str:
    """Return `'liked'`, `'disliked'`, or `'neutral'` based on NPC/contact traits and preferences."""
    taste_tags = [str(t).strip().lower() for t in (meta.get("taste_tags") or ()) if str(t).strip()]
    traits: List[str] = []
    preferences: List[str] = []
    if isinstance(contact, Mapping):
        traits.extend(str(t).lower() for t in (contact.get("unlocked_traits") or contact.get("traits") or ()))
        preferences.extend(str(p).lower() for p in (contact.get("preferences") or contact.get("unlocked_preferences") or ()))
    if isinstance(target_npc, Mapping):
        traits.extend(str(t).lower() for t in (target_npc.get("traits") or ()))
        preferences.extend(str(p).lower() for p in (target_npc.get("preferences") or ()))

    item_text = f"{item.get('name', '')} {item.get('description', '')} {item.get('item_type', '')}".lower()
    for pref in preferences + traits:
        p_clean = pref.lower()
        if any(k in p_clean for k in ("dislike", "hate", "refuses", "allergic")):
            if any(t in p_clean for t in taste_tags):
                return "disliked"
            clean_pref = (
                p_clean.replace("dislikes", "")
                .replace("dislike", "")
                .replace("hates", "")
                .replace("hate", "")
                .strip()
            )
            cand_words = [clean_pref]
            if clean_pref.endswith("s") and len(clean_pref) > 3:
                cand_words.append(clean_pref[:-1])
            cand_words.extend(w for w in clean_pref.split() if len(w) > 2)
            if any(w in item_text for w in cand_words if w):
                return "disliked"

    for pref in preferences + traits:
        p_clean = pref.lower()
        if any(k in p_clean for k in ("likes", "like", "loves", "love", "favorite", "craves", "fond of", "enjoys")):
            if any(t in p_clean for t in taste_tags):
                return "liked"
            clean_pref = (
                p_clean.replace("likes", "")
                .replace("like", "")
                .replace("loves", "")
                .replace("love", "")
                .strip()
            )
            if clean_pref and (clean_pref in item_text or str(item.get("name") or "").lower() in clean_pref):
                return "liked"
            cand_words = [clean_pref]
            if clean_pref.endswith("s") and len(clean_pref) > 3:
                cand_words.append(clean_pref[:-1])
            cand_words.extend(w for w in clean_pref.split() if len(w) > 2)
            if any(w in item_text for w in cand_words if w):
                return "liked"

    return "neutral"


def _remove_inventory_item_entry(
    user_id: int,
    item: Dict[str, Any],
    *,
    force: bool = False,
    char: Optional[Dict[str, Any]] = None,
    require_exact_item_id: bool = False,
) -> bool:
    """Removes the exact item row by ID when present, falling back to name lookup unless strict."""
    it_id = item.get("id") if isinstance(item, dict) else None
    if it_id is not None:
        try:
            if db.remove_item(user_id, int(it_id), force=force, char=char):
                return True
        except Exception:
            if require_exact_item_id:
                return False
        if require_exact_item_id:
            return False
    it_name = item.get("name", "") if isinstance(item, dict) else ""
    if it_name:
        return bool(db.remove_item_by_name(user_id, it_name, force=force, char=char))
    return False


def _extract_raw_item_meta(item: Dict[str, Any]) -> Dict[str, Any]:
    """Extract raw JSON metadata embedded in consumable/gear/item effect strings without stripping custom keys."""
    if not isinstance(item, dict):
        return {}
    cons_meta = parse_consumable_metadata(item)
    if isinstance(cons_meta, dict) and cons_meta is not item:
        return dict(cons_meta)
    direct_meta = item.get("metadata")
    if isinstance(direct_meta, dict):
        return dict(direct_meta)
    eff = str(item.get("effect") or "")
    for prefix in ("[CONSUMABLE_JSON]", "[ITEM_JSON]", "[GEAR_JSON]"):
        if eff.startswith(prefix):
            try:
                loaded = json.loads(eff[len(prefix):])
                if isinstance(loaded, dict):
                    return loaded
            except Exception:
                return {}
    return {}


def _is_omikuji_status_entry(entry: Any) -> bool:
    label = (
        str((entry.get("metadata") or {}).get("raw_tag") or entry.get("name") or "")
        if isinstance(entry, dict)
        else str(entry or "")
    ).strip().lower()
    return any(tok in label for tok in ("omikuji", "misfortune", "kyō", "kyo"))


def _merge_authoritative_omikuji_session(
    caller_sess: Optional[Mapping[str, Any]],
    db_meta: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    merged: Dict[str, Any] = dict(caller_sess) if isinstance(caller_sess, Mapping) else {}
    if isinstance(db_meta, Mapping) and db_meta:
        for auth_key in (
            "current_day",
            "calendar_state",
            "time_scale",
            "active_realm_id",
            "realm_hud",
            "is_temporal_stasis",
            "calendar",
            "narration_language",
            "language",
        ):
            if auth_key in db_meta and db_meta[auth_key] is not None:
                merged[auth_key] = db_meta[auth_key]
        merged.pop("calendar_state_json", None)
    return merged


def _is_session_in_temporal_stasis(sess: Mapping[str, Any]) -> bool:
    from mechanics.system.calendar_context import _detect_session_stasis

    if _detect_session_stasis(sess) or bool(sess.get("is_temporal_stasis")):
        return True
    raw_ts = sess.get("time_scale")
    if raw_ts is not None:
        try:
            if float(raw_ts) <= 0.0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def draw_session_omikuji(
    session_id: int,
    user_id: int,
    *,
    session: Optional[Dict[str, Any]] = None,
    at_shrine_redraw: bool = False,
    lang: str = "en",
    character_id: Optional[int] = None,
    persist_db: bool = True,
    consume_item: Optional[Dict[str, Any]] = None,
    consume_char: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Draw a deterministic daily Omikuji fortune with 1/day cap and single shrine misfortune redraw."""
    from mechanics.world.calendar import roll_omikuji_fortune

    sid = int(session_id or 0)
    uid = int(user_id or 0)
    actual_hp = 0
    actual_mp = 0
    applied_effects: List[str] = []

    with (db.UnitOfWork() if (persist_db and sid) else nullcontext()):
        db_meta = (db.get_session_meta(sid) or {}) if (persist_db and sid) else {}
        sess = _merge_authoritative_omikuji_session(session, db_meta) if (persist_db and sid) else (
            dict(session) if isinstance(session, dict) else (db.get_session_meta(sid) or {} if sid else {})
        )

        if _is_session_in_temporal_stasis(sess):
            return {
                "allowed": False,
                "ok": False,
                "reason": "temporal_stasis",
                "is_redraw": False,
                "applied_hp": 0,
                "applied_mp": 0,
                "formatted_message": "⏳ Time stands still here — Omikuji fortunes cannot be drawn in temporal stasis.",
            }

        char = (
            consume_char
            or (db.get_character_by_id(character_id) if (character_id and (sid or persist_db)) else None)
            or (db.get_character(uid, session_id=sid) if sid else None)
            or (db.get_character(uid) if (uid and (sid or persist_db)) else None)
        )
        eff_cid = int(character_id or (char.get("id") if isinstance(char, dict) else 0) or 0) or None

        eff_day = max(1, int(sess.get("current_day") or 1))
        cal_state = (
            sess.get("calendar_state")
            if isinstance(sess.get("calendar_state"), dict)
            else sess.get("calendar_state_json")
        )
        eff_lang = str(lang or sess.get("narration_language") or sess.get("language") or "en")

        res = roll_omikuji_fortune(
            session_id=sid,
            user_id=uid,
            current_day=eff_day,
            calendar_state=cal_state,
            at_shrine_redraw=bool(at_shrine_redraw),
            lang=eff_lang,
            character_id=eff_cid,
        )
        if not res.get("allowed"):
            reason = str(res.get("reason") or "already_drawn")
            if reason == "already_redrawn":
                msg = "⛩️ You already cleansed your misfortune at the shrine today. Return tomorrow for a fresh Omikuji."
            elif reason == "already_drawn":
                prev_tier = str(res.get("previous_tier") or "")
                if prev_tier == "minor_misfortune":
                    msg = "⛩️ You already drew **Minor Misfortune** today. Visit a shrine or sanctuary rack to redraw."
                else:
                    msg = "🏮 You have already drawn your Omikuji fortune for today."
            else:
                msg = "🏮 Shrine redraws are only permitted after drawing **Minor Misfortune**."
            return {**res, "ok": False, "applied_hp": 0, "applied_mp": 0, "formatted_message": msg}

        if persist_db and consume_item is not None:
            if not _remove_inventory_item_entry(uid, consume_item, char=consume_char or char):
                return {
                    **res,
                    "allowed": False,
                    "ok": False,
                    "reason": "item_missing",
                    "applied_hp": 0,
                    "applied_mp": 0,
                    "formatted_message": "❌ That Omikuji slip is no longer in your inventory.",
                }

        if persist_db and sid:
            db.update_session(sid, calendar_state=res["next_calendar_state"])
            if isinstance(session, dict):
                session["calendar_state"] = res["next_calendar_state"]

            if isinstance(char, dict):
                cid = char.get("id")
                if res.get("cleared_misfortune"):
                    cur_effs = db.get_status_effects(uid, character_id=cid, session_id=sid) or []
                    filtered_effs = [e for e in cur_effs if not _is_omikuji_status_entry(e)]
                    db.set_status_effects(uid, filtered_effs, character_id=cid, session_id=sid)

                hp_req = int(res.get("hp_restore") or 0)
                mp_req = int(res.get("mp_restore") or 0)
                max_hp = int(char.get("max_hp") or char.get("hp") or 0)
                cur_hp = int(char.get("hp") or 0)
                max_mp = int(char.get("max_mp") or char.get("mp") or 0)
                cur_mp = int(char.get("mp") or 0)
                actual_hp = min(hp_req, max(0, max_hp - cur_hp)) if hp_req > 0 else 0
                actual_mp = min(mp_req, max(0, max_mp - cur_mp)) if mp_req > 0 else 0
                if actual_hp > 0 or actual_mp > 0:
                    db.apply_hp_mp_delta(
                        uid,
                        hp_delta=actual_hp,
                        mp_delta=actual_mp,
                        character_id=cid,
                        session_id=sid,
                    )

                stat_mods = res.get("stat_modifiers") or {}
                for stat_k, stat_v in stat_mods.items():
                    iv = int(stat_v or 0)
                    if iv == 0:
                        continue
                    tag_prefix = "Omikuji-Misfortune" if res.get("is_misfortune") else "Omikuji-Blessing"
                    eff_label = f"{tag_prefix} [{iv:+d} {str(stat_k).upper()}]"
                    db.add_status_effect(uid, eff_label, character_id=cid, session_id=sid)
                    applied_effects.append(eff_label)

    if res.get("cleared_misfortune"):
        formatted_msg = (
            f"⛩️ **Shrine Redraw — {res.get('label', 'Omikuji')}!**\n"
            f"{res.get('message', '')}"
        ).strip()
    else:
        formatted_msg = (
            f"🎋 **Omikuji Fortune — {res.get('label', 'Omikuji')}**\n"
            f"{res.get('message', '')}"
        ).strip()
    return {
        **res,
        "ok": True,
        "applied_hp": actual_hp,
        "applied_mp": actual_mp,
        "applied_effects": applied_effects,
        "formatted_message": formatted_msg,
    }


def _resolve_throwable_element(
    item: Dict[str, Any],
    parsed: Mapping[str, Any],
    item_name: str,
) -> str:
    """Resolve elemental/damage channel for combat throwables from explicit metadata or tags/name."""
    raw_meta = _extract_raw_item_meta(item)
    explicit = str(
        raw_meta.get("damage_type")
        or raw_meta.get("element")
        or item.get("damage_type")
        or item.get("element")
        or parsed.get("damage_type")
        or parsed.get("element")
        or ""
    ).strip().lower()
    if explicit:
        return explicit
    eff_tags = {str(t).strip().lower() for t in (raw_meta.get("effect_tags") or ())}
    name_low = str(item_name or "").lower()
    if "explosive_fire" in eff_tags or any(k in name_low for k in ("firebomb", "molotov", "incendiary", "flame")):
        return "fire"
    if "corrosive_acid" in eff_tags or "toxic_cloud" in eff_tags or any(k in name_low for k in ("acid", "poison", "toxic", "venom")):
        return "bio"
    if any(k in name_low for k in ("shock", "arc", "emp", "volt", "lightning")):
        return "electric"
    if any(k in name_low for k in ("cryo", "frost", "ice", "freeze")):
        return "ice"
    if any(k in name_low for k in ("water", "hydro", "splash")):
        return "water"
    return ""


def _record_npc_gift_possession(
    session_id: Optional[int],
    target_name: str,
    char: Dict[str, Any],
    contact: Optional[Dict[str, Any]],
    item_name: str,
    turn_index: int = 0,
) -> Optional[Dict[str, Any]]:
    """Logs gifted item ownership onto NPC memories and contact basic_info without consuming effects."""
    if not session_id or not target_name or not item_name:
        return None
    player_name = str(char.get("name") or "Protagonist").strip() or "Protagonist"
    try:
        db.add_npc_memory(
            int(session_id),
            target_name,
            int(turn_index or 0),
            f"Received '{item_name}' as a gift from {player_name}.",
            importance=2,
        )
    except Exception:
        pass
    prev_info = (contact.get("basic_info") or {}) if isinstance(contact, dict) and isinstance(contact.get("basic_info"), dict) else {}
    existing_gifts = list(prev_info.get("received_gifts") or [])
    existing_gifts.append(item_name)
    return {"received_gifts": existing_gifts[-15:]}


def evaluate_gift_reaction(
    user_id: int,
    item: Dict[str, Any],
    target_name: str,
    session: Optional[Dict[str, Any]] = None,
    target_user_id: Optional[int] = None,
    *,
    char: Optional[Dict[str, Any]] = None,
    require_exact_item_id: bool = False,
) -> Tuple[bool, str, int]:
    """
    Evaluates gifting an item to an NPC or companion.
    Handles NPC preferences (Likes / Dislikes), Charisma checks on blunders, and relationship score updates.
    Returns (success_bool, formatted_message, score_delta).
    """
    session_id = session.get("id") if session else db.get_active_session_id_for_user(user_id)
    if not session_id:
        return False, "❌ No active session found.", 0

    item_name = item.get("name", "Gift")
    tier = parse_item_tier(item)
    char = dict(char) if isinstance(char, Mapping) and char else (db.get_character(user_id, session_id=session_id) or {})
    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    _gift_eq_map = db.get_equipment(user_id, char=char, session_id=session_id) or {} if char else {}
    _gift_eq_items = [dict(v) for v in _gift_eq_map.values() if isinstance(v, dict)]
    _gift_spec = compute_effective_special_modifiers(char, _gift_eq_items)
    _gift_eff = _gift_spec.get("effective") or {}
    _gift_base = char.get("_base_stats") if isinstance(char.get("_base_stats"), Mapping) else (_gift_spec.get("base") or {})
    _gift_passives = evaluate_attribute_passives(_gift_eff, _gift_base, actor_role="player", is_non_combat=True)
    _gift_edges = _gift_passives.get("check_edges") or {}
    _gift_nc = _gift_passives.get("non_combat_mods") or {}
    player_cha = max(1, int(_gift_eff.get("CHA", char.get("cha", 1)) or 1))
    player_luk = max(1, int(_gift_eff.get("LUK", char.get("luk", 1)) or 1))
    _gift_cha_edge = max(int(_gift_edges.get("social", 0) or 0), int(_gift_edges.get("charm", 0) or 0))

    # Extract structured consumable metadata if present
    meta = parse_consumable_metadata(item)
    taste_tags = [str(t).lower() for t in (meta.get("taste_tags") or [])] if meta else []
    purpose_tags = [str(p).lower() for p in (meta.get("purpose_tags") or [])] if meta else []

    # Resolve contact / NPC details
    contact = None
    if session_id:
        char_id = char.get("id", 0)
        contact = db.get_contact(session_id, target_name.lower().replace(" ", "_"), char_id)
        if not contact and char_id:
            contact = db.get_contact(session_id, target_name.lower().replace(" ", "_"), 0)
        if not contact:
            for c in db.get_contacts(session_id, char_id):
                if c.get("name", "").lower() == target_name.lower() or c.get("npc_id", "").lower() == target_name.lower().replace(" ", "_"):
                    contact = c
                    break

    traits = []
    preferences = []
    if contact:
        traits = [str(t).lower() for t in (contact.get("unlocked_traits") or contact.get("traits") or [])]
        preferences = [str(p).lower() for p in (contact.get("preferences") or contact.get("unlocked_preferences") or [])]

    # Search current_npcs if contact record is fresh
    if not preferences and session:
        npcs = session.get("current_npcs") or []
        for n in npcs:
            if isinstance(n, dict) and n.get("name", "").lower() == target_name.lower():
                traits.extend([str(t).lower() for t in (n.get("traits") or [])])
                preferences.extend([str(p).lower() for p in (n.get("preferences") or [])])

    item_text = f"{item_name} {item.get('description', '')} {item.get('item_type', '')}".lower()

    # 1. Check Dislikes
    is_disliked = False
    dislike_keyword = ""
    for pref in preferences + traits:
        p_clean = pref.lower()
        if "dislike" in p_clean or "hate" in p_clean or "refuses" in p_clean:
            matched_taste = next((t for t in taste_tags if t in p_clean), None)
            if matched_taste:
                is_disliked = True
                dislike_keyword = matched_taste
                break
            clean_pref = p_clean.replace("dislikes", "").replace("dislike", "").replace("hates", "").replace("hate", "").strip()
            cand_words = [clean_pref]
            if clean_pref.endswith("s") and len(clean_pref) > 3:
                cand_words.append(clean_pref[:-1])
            cand_words.extend([w for w in clean_pref.split() if len(w) > 2])
            if any(w.lower() in item_text for w in cand_words if w):
                is_disliked = True
                dislike_keyword = clean_pref
                break

    # Sensitive/modest check for NSFW novelties (canonical openness precedence + graduated Prude comfort)
    is_soft_lingerie = any(k in item_text for k in ("lingerie", "silk nightgown", "lace"))
    is_explicit_toy = any(k in item_text for k in ("adult toy", "pleasure", "bondage", "whip", "aphrodisiac"))
    if is_soft_lingerie or is_explicit_toy:
        c_app_gift = (contact or {}).get("appearance") if isinstance((contact or {}).get("appearance"), dict) else {}
        raw_op_gift = c_app_gift.get("erotic_openness") or c_app_gift.get("openness")
        if raw_op_gift not in (None, ""):
            from mechanics.intimacy import compute_with_you_comfort, normalize_openness_tier

            op_t_gift = normalize_openness_tier(raw_op_gift)
            if op_t_gift == "prude":
                fet_blob = str(c_app_gift.get("fetishes") or "").lower()
                matches_kink = (
                    ("lingerie" in fet_blob and is_soft_lingerie)
                    or ("bondage" in fet_blob and any(k in item_text for k in ("bondage", "whip")))
                    or (any(k in fet_blob for k in ("restraint", "silk")) and "bondage" in item_text)
                )
                if not matches_kink:
                    rel_score_g = int((contact or {}).get("relationship_score", (contact or {}).get("score", 0)) or 0)
                    rel_track_g = str((contact or {}).get("relationship_track") or (contact or {}).get("track") or "platonic")
                    sh_cnt_g = len((contact or {}).get("gameplay_intimate_events") or [])
                    is_host_g = str((contact or {}).get("disposition") or "").strip().lower() == "hostile"
                    comf_g = compute_with_you_comfort(
                        op_t_gift,
                        relationship_score=rel_score_g,
                        relationship_track=rel_track_g,
                        shared_intimate_count=sh_cnt_g,
                        is_hostile=is_host_g,
                    )
                    if comf_g["stage"] == "guarded":
                        is_disliked = True
                        dislike_keyword = "indecency"
                    elif comf_g["stage"] == "warming_up" and is_explicit_toy:
                        is_disliked = True
                        dislike_keyword = "indecency"
        elif any(t in " ".join(traits + preferences).lower() for t in ["shy", "modest", "innocent", "proper", "prude", "pious"]):
            is_disliked = True
            dislike_keyword = "indecency"

    # Base point allocations
    if tier == 1:
        base_gain = 12
        loved_gain = 18
        dislike_penalty = -8
    elif tier == 2:
        base_gain = 6
        loved_gain = 10
        dislike_penalty = -5
    else:
        base_gain = 3
        loved_gain = 5
        dislike_penalty = -3

    score_delta = base_gain
    badge = "⚪ Standard" if tier == 3 else ("🔷 Superior" if tier == 2 else "👑 Masterwork")
    turn_idx = int((session or {}).get("turn_count") or len((session or {}).get("history") or []) or 0)
    force_remove = bool(item.get("is_quest_locked") or is_key_item(item))

    # 2. Resolve Disliked Path with Opposed Charisma Recovery Check
    if is_disliked:
        from mechanics.attributes import compute_opposed_edge_hint, compute_opposed_social_target
        from mechanics.social.conversation.deck import compute_consumable_social_modifiers
        from mechanics.social.conversation.social_profile import (
            compute_vibe_leverage_shift,
            resolve_npc_intrinsic_profile_safe,
            resolve_npc_social_profile,
        )

        tgt_rec: Dict[str, Any] = dict(contact) if isinstance(contact, dict) else {"name": target_name}
        if session and not contact:
            for _n_rec in (session.get("current_npcs") or []):
                if isinstance(_n_rec, dict) and str(_n_rec.get("name") or "").strip().lower() == target_name.lower():
                    tgt_rec = dict(_n_rec)
                    break
        tgt_scen = str((session or {}).get("scenario") or "fantasy")
        try:
            intr_prof = db.resolve_npc_intrinsic_profile(
                int(session_id),
                tgt_rec,
                scenario=tgt_scen,
                persist=False,
            )
            if not (isinstance(intr_prof, dict) and isinstance(intr_prof.get("stats"), dict)):
                intr_prof = resolve_npc_intrinsic_profile_safe(tgt_rec, session=session, scenario=tgt_scen)
        except Exception:
            intr_prof = resolve_npc_intrinsic_profile_safe(tgt_rec, session=session, scenario=tgt_scen)

        rel_score_g = int(tgt_rec.get("relationship_score", tgt_rec.get("score", 0)) or 0)
        rel_track_g = str(tgt_rec.get("track") or tgt_rec.get("relationship_track") or "platonic").strip().lower()
        is_warm_gift = bool(rel_score_g >= 50 or rel_track_g == "romantic")
        if rel_score_g >= 100:
            raw_gift_mod = -2
        elif rel_score_g >= 50:
            raw_gift_mod = -1
        elif rel_score_g < 0:
            raw_gift_mod = 2
        elif rel_score_g < 15:
            raw_gift_mod = 1
        else:
            raw_gift_mod = 0
        if dislike_keyword == "indecency" and not is_warm_gift:
            raw_gift_mod += 2

        g_cons_mods = compute_consumable_social_modifiers(
            char.get("status_effects"),
            tgt_rec.get("status_effects"),
            "friendly",
        )
        g_soc_prof = resolve_npc_social_profile(
            tgt_rec,
            session=session,
            player_status_effects=char.get("status_effects"),
        )
        g_vibe_lev = compute_vibe_leverage_shift(g_soc_prof, consumable_dc_mod=int(g_cons_mods["dc_mod"]))
        raw_gift_mod += int(g_cons_mods["dc_mod"]) + g_vibe_lev

        opp_gift = compute_opposed_social_target(
            "friendly",
            intr_prof.get("stats") or {},
            approach_stat="CHA",
            raw_social_mod=raw_gift_mod,
            is_warm_flirt=is_warm_gift,
        )
        eff_gift_cha = max(1, int(player_cha) + int(g_cons_mods["consumable_cha_bonus"]) + _gift_cha_edge)
        gift_req = int(opp_gift["effective_target"])
        _gift_edge_hint = compute_opposed_edge_hint(eff_gift_cha, gift_req)
        check = resolve_check(
            eff_gift_cha,
            gift_req,
            player_luk,
            zero_crit_fail_at_50=bool(_gift_nc.get("zero_crit_fail_at_50_pct_odds")),
            crit_fail_soften_chance=float(_gift_nc.get("non_combat_crit_fail_soften", 0.0) or 0.0),
        )
        if not check.succeeded:
            if not _remove_inventory_item_entry(
                user_id,
                item,
                force=force_remove,
                char=char,
                require_exact_item_id=require_exact_item_id,
            ):
                return False, "Item is no longer in your inventory.", 0
            # Failed CHA check -> Relationship penalty
            score_delta = dislike_penalty
            if session_id:
                gift_info = _record_npc_gift_possession(session_id, target_name, char, contact, item_name, turn_idx)
                db.upsert_contact(
                    session_id,
                    target_name.lower().replace(" ", "_"),
                    target_name,
                    character_id=char.get("id", 0),
                    basic_info=gift_info,
                    delta_score=score_delta,
                )
            return True, (
                f"💢 **Disliked Gift!** You offered {badge} **{item_name}** to **{target_name}**, but they strongly dislike {dislike_keyword or 'this kind of gift'}!\n"
                f"🎲 *CHA Check Failed ({check.chance}% chance — {check.tier_label})*\n"
                f"📉 Relationship with **{target_name}**: **{score_delta:+d} points**."
            ), score_delta
        else:
            if not _remove_inventory_item_entry(
                user_id,
                item,
                force=force_remove,
                char=char,
                require_exact_item_id=require_exact_item_id,
            ):
                return False, "Item is no longer in your inventory.", 0
            # Passed CHA check -> Smooth recovery
            score_delta = 1
            if session_id:
                gift_info = _record_npc_gift_possession(session_id, target_name, char, contact, item_name, turn_idx)
                db.upsert_contact(
                    session_id,
                    target_name.lower().replace(" ", "_"),
                    target_name,
                    character_id=char.get("id", 0),
                    basic_info=gift_info,
                    delta_score=score_delta,
                )
            return True, (
                f"💬 **Charming Recovery!** **{target_name}** isn't fond of {dislike_keyword or 'this gift'}, but your charm and pleasant words saved the gesture!\n"
                f"🎲 *CHA Check Succeeded ({check.chance}% chance — {check.tier_label})*\n"
                f"📈 Relationship with **{target_name}**: **+1 point**."
            ), score_delta

    # 3. Check Loved / Preferred Items
    is_loved = False
    for pref in preferences + traits:
        p_clean = pref.lower()
        if any(k in p_clean for k in ["likes", "like", "loves", "love", "favorite", "craves", "fond of"]):
            if any(t in p_clean for t in taste_tags if t):
                is_loved = True
                break
            clean_pref = p_clean.replace("likes", "").replace("like", "").replace("loves", "").replace("love", "").strip()
            if clean_pref and (clean_pref in item_text or item_name.lower() in clean_pref):
                is_loved = True
                break
            cand_words = [clean_pref]
            if clean_pref.endswith("s") and len(clean_pref) > 3:
                cand_words.append(clean_pref[:-1])
            cand_words.extend([w for w in clean_pref.split() if len(w) > 2])
            if any(w.lower() in item_text for w in cand_words if w):
                is_loved = True
                break

    if is_loved:
        score_delta = loved_gain
        feedback_title = "🌟 **Favorite Gift!**"
        reaction_text = f"**{target_name}**'s eyes light up with pure delight upon seeing **{item_name}**!"
    else:
        score_delta = base_gain
        feedback_title = "🎁 **Gift Given!**"
        reaction_text = f"**{target_name}** warmly accepts the {badge} **{item_name}** with a smile."

    if not _remove_inventory_item_entry(
        user_id,
        item,
        force=force_remove,
        char=char,
        require_exact_item_id=require_exact_item_id,
    ):
        return False, "Item is no longer in your inventory.", 0

    worn_note = ""
    if session_id:
        from mechanics.system.calendar_context import claim_calendar_gift_bonus_for_session

        cal_gift = claim_calendar_gift_bonus_for_session(
            int(session_id),
            session,
            target_name,
            is_disliked=False,
            persist_db=True,
        )
        cal_gift_bonus = int(cal_gift.get("bonus") or 0)
        if cal_gift_bonus > 0:
            score_delta += cal_gift_bonus
            if cal_gift.get("reason") == "birthday":
                reaction_text += f" 🎂 (+{cal_gift_bonus} Birthday gift bonus)"
            else:
                _hol_title = str(cal_gift.get("holiday_title") or "Festival").strip()
                reaction_text += f" 🏮 (+{cal_gift_bonus} {_hol_title} gift bonus)"

        raw_meta_gift = _extract_raw_item_meta(item)
        gift_tags = {
            str(t).strip().lower()
            for t in (list(item.get("tags") or ()) + list(raw_meta_gift.get("tags") or ()))
            if str(t).strip()
        }
        fest_gift_bonus = int(item.get("social_affinity_bonus") or raw_meta_gift.get("social_affinity_bonus") or 0)
        if fest_gift_bonus <= 0 and (
            "festival_gift" in gift_tags
            or bool(item.get("festival_gift") or raw_meta_gift.get("festival_gift"))
        ):
            fest_gift_bonus = 2
        fest_gift_bonus = min(5, max(0, fest_gift_bonus))
        if fest_gift_bonus > 0:
            score_delta += fest_gift_bonus
            reaction_text += f" 🎁 (+{fest_gift_bonus} Seasonal festival keepsake bonus)"

        gift_info = _record_npc_gift_possession(session_id, target_name, char, contact, item_name, turn_idx)
        db.upsert_contact(
            session_id,
            target_name.lower().replace(" ", "_"),
            target_name,
            character_id=char.get("id", 0),
            basic_info=gift_info,
            delta_score=score_delta,
        )
        try:
            from mechanics.characters.physical_state import apply_wearable_gift_to_npc
            slot_equipped = apply_wearable_gift_to_npc(
                session_id=session_id,
                character_id=int(char.get("id", 0) or 0),
                npc_name=target_name,
                item_dict=item,
                item_name=item_name,
            )
            if slot_equipped:
                worn_note = f"\n👗 **{target_name}** gladly tries on and wears **{item_name}**!"
        except Exception:
            pass

    return True, (
        f"{feedback_title}\n{reaction_text}{worn_note}\n"
        f"📈 Relationship with **{target_name}**: **+{score_delta} points**."
    ), score_delta


def _apply_consumable_to_character(
    *,
    actor_uid: int,
    target_uid: int,
    target_char: Dict[str, Any],
    item: Dict[str, Any],
    parsed: Mapping[str, Any],
    session: Optional[Dict[str, Any]],
    eff_sid_use: Optional[int],
    deduct_from_actor: bool = True,
    actor_char: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Character consumable applicator (slotted buffs, cap_delta, alcohol, covert/narrative)."""
    from mechanics.combat.status_effects import (
        clear_classroom_fatigue_statuses,
        clear_hostile_statuses,
        is_weapon_coating_status,
    )

    norm_meta = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    arch_id = str(norm_meta.get("archetype_id") or "").strip().lower()
    narr_eff = str(norm_meta.get("narrative_effect") or "").strip().lower()
    role = str(norm_meta.get("consumable_role") or "potion").strip().lower()
    item_tier = max(1, min(3, int(norm_meta.get("tier") or parse_item_tier(item))))
    item_name = str(item.get("name") or "Item")
    target_cid = target_char.get("id")
    now_abs = _session_now_abs_minute(session)
    feedback: List[str] = []

    raw_tags = list(norm_meta.get("tags") or ()) + list(item.get("tags") or ())
    tags_set = {str(t).strip().lower() for t in raw_tags if str(t).strip()}

    cur_statuses = list(
        db.get_status_effects(target_uid, character_id=target_cid, session_id=eff_sid_use) or []
    )
    pre_eff_max_hp, pre_eff_max_mp = _resolve_effective_caps(
        target_uid,
        {**target_char, "status_effects": cur_statuses},
        eff_sid_use,
    )

    # Sobering (`caffeine_brew`, `herbal_tea`, `panacea_elixir` clear both Tipsy & Drunk)
    if arch_id in ("caffeine_brew", "herbal_tea", "panacea_elixir"):
        cur_statuses, sobered = _strip_alcohol_statuses(cur_statuses)
        if sobered:
            feedback.append("sobered up")

    thermal_eff = str(norm_meta.get("thermal_effect") or "").strip().lower()
    clears_wet = bool(
        norm_meta.get("clears_wet")
        or item.get("clears_wet")
        or "clears_wet" in tags_set
        or thermal_eff == "drying"
    )
    clears_thermal = bool(
        clears_wet
        or norm_meta.get("clears_thermal")
        or item.get("clears_thermal")
        or "clears_thermal" in tags_set
        or thermal_eff in ("warming", "cooling", "drying")
    )

    cure_list = [str(c).strip() for c in (parsed.get("cure_status") or ()) if str(c).strip()]
    cure_low = {c.lower() for c in cure_list}
    if cure_list:
        temp_ent: Dict[str, Any] = {"status_effects": list(cur_statuses)}
        if "all" in cure_low:
            cleared_names = clear_hostile_statuses(temp_ent)
        else:
            cleared_names = clear_hostile_statuses(temp_ent, targets=cure_list)
        cur_statuses = list(temp_ent["status_effects"])
        if cleared_names:
            feedback.append(f"cleansed {', '.join(cleared_names)}")

    if clears_thermal:
        if thermal_eff == "cooling" and not (clears_wet or norm_meta.get("clears_thermal") or item.get("clears_thermal")):
            thermal_tokens = ("overheated", "heavy_armor_overheat")
        elif thermal_eff == "warming" and not (clears_wet or norm_meta.get("clears_thermal") or item.get("clears_thermal")):
            thermal_tokens = ("chilled", "frostbitten", "soaked", "drenched", "wet")
        else:
            thermal_tokens = ("soaked", "drenched", "wet", "chilled", "overheated", "frostbitten")
        cur_statuses = [
            st for st in cur_statuses
            if not any(tok in _clean_status_label_lower(st) for tok in thermal_tokens)
        ]

    is_recovery_food_or_nurse = bool(
        role in ("food", "drink")
        or bool(norm_meta.get("study_fatigue_shield"))
        or bool(norm_meta.get("morale_boost"))
        or "study fatigue" in cure_low
        or "mental burnout" in cure_low
    )
    if is_recovery_food_or_nurse and target_cid:
        food_clear = clear_classroom_fatigue_statuses(cur_statuses, reason="food")
        if food_clear["cleared_tags"]:
            cur_statuses = list(food_clear["status_effects"])
            feedback.append(f"cleared {', '.join(food_clear['cleared_tags'])}")

    if clears_wet and eff_sid_use:
        try:
            from mechanics.characters.physical_state import canonical_actor_key, find_player_actor_key

            phys_st = db.get_session_physical_state(eff_sid_use)
            if isinstance(phys_st, dict) and isinstance(phys_st.get("actors"), dict):
                actors_map = phys_st["actors"]
                p_key = (
                    find_player_actor_key(actors_map, party=[target_char], session_id=eff_sid_use)
                    or canonical_actor_key(str(target_char.get("name") or "Player"))
                )
                actor_phys = actors_map.get(p_key)
                if isinstance(actor_phys, dict) and actor_phys.get("is_wet"):
                    actor_phys["is_wet"] = 0
                    db.update_session_physical_state(eff_sid_use, phys_st)
                    feedback.append("dried off")
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    applied_slot_name = ""
    new_inst, is_drunk = _build_status_instance_for_item(item, cur_statuses, now_abs)
    if new_inst is not None:
        if str(norm_meta.get("buff_slot") or "").strip().lower() == "coating":
            cur_statuses = [s for s in cur_statuses if not is_weapon_coating_status(s)]
        if arch_id == "aphrodisiac_elixir" or narr_eff == "aphrodisiac_elixir":
            dur_t = max(1, int(new_inst.get("remaining_duration") or {3: 4, 2: 6, 1: 8}[item_tier]))
            new_inst.setdefault("metadata", {})["expires_at_minute"] = now_abs + (dur_t * 15)
        cur_statuses, _replaced_prev = apply_slotted_consumable_status(cur_statuses, new_inst)
        applied_slot_name = str(new_inst.get("name") or "")
        if applied_slot_name:
            feedback.append(applied_slot_name)
    elif parsed.get("tactical_kind") == "smoke_bomb":
        eva_b = int(parsed.get("vanish_eva_bonus") or 20)
        cur_statuses.append(f"Hidden in Shadows [+{eva_b} EVA] [2 turns]")
        if isinstance(session, dict):
            from mechanics.stealth import set_actor_combat_vanished

            set_actor_combat_vanished(session, True, user_id=target_uid, also_set_hidden=True)
        feedback.append(f"+{eva_b} Vanish")
    elif parsed.get("tactical_kind") == "weapon_coating" and isinstance(parsed.get("weapon_coating"), dict):
        wc = parsed["weapon_coating"]
        c_elem = str(wc.get("element") or "fire").strip().lower()
        c_rounds = max(1, int(wc.get("rounds") or 3))
        c_pct = max(0.1, min(1.0, float(wc.get("convert_pct", 1.0) or 1.0)))
        pct_tag = f" [{int(round(c_pct * 100))}%]" if c_pct < 1.0 else ""
        cur_statuses = [s for s in cur_statuses if not is_weapon_coating_status(s)]
        cur_statuses.append(f"{c_elem.title()} Coating{pct_tag} [{c_rounds} turns]")
        feedback.append(f"{c_elem.title()} weapon coating ({c_rounds} rounds)")
    elif parsed.get("buffs"):
        dur = int(parsed.get("duration", 3) or 3)
        for k, v in parsed["buffs"].items():
            if k == "atk_pct":
                lbl = f"+{int(v * 100)}% ATK"
            elif k == "dr":
                lbl = f"+{int(v * 100)}% DR"
            elif k == "dt":
                lbl = f"+{v} DT"
            elif k == "eva":
                lbl = f"+{v}% EVA"
            else:
                lbl = f"+{v} {k.upper()}"
            feedback.append(lbl)
            cur_statuses.append(f"[{lbl}] [{dur} turns]")

    db.set_status_effects(target_uid, cur_statuses, character_id=target_cid, session_id=eff_sid_use)
    target_char["status_effects"] = list(cur_statuses)

    post_eff_max_hp, post_eff_max_mp = _resolve_effective_caps(
        target_uid,
        {**target_char, "status_effects": cur_statuses},
        eff_sid_use,
    )
    cap_delta_hp = max(0, post_eff_max_hp - pre_eff_max_hp)
    cap_delta_mp = max(0, post_eff_max_mp - pre_eff_max_mp)

    base_hp_restore = int(norm_meta.get("hp_restore") if norm_meta.get("hp_restore") is not None else parsed.get("hp_restore") or 0)
    base_mp_restore = int(norm_meta.get("mp_restore") if norm_meta.get("mp_restore") is not None else parsed.get("mp_restore") or 0)
    restore_scale = float(norm_meta.get("restore_scale") or 1.0) if norm_meta.get("restore_scale") else 1.0
    hp_restore = (
        int(round(max(base_hp_restore, compute_consumable_restore(item_tier, post_eff_max_hp, role=role, resource="hp")) * restore_scale))
        if base_hp_restore > 0
        else 0
    )
    mp_restore = (
        int(round(max(base_mp_restore, compute_consumable_restore(item_tier, post_eff_max_mp, role=role, resource="mp")) * restore_scale))
        if base_mp_restore > 0
        else 0
    )

    if eff_sid_use and hp_restore > 0 and role == "potion":
        try:
            from mechanics.magic.pacts import get_pact_potion_heal_multiplier, is_entity_contracts_scenario
            if is_entity_contracts_scenario(session.get("scenario", "") if isinstance(session, dict) else ""):
                _pacts_heal = db.get_player_active_pacts(eff_sid_use, target_uid) or []
                if _pacts_heal:
                    _pm_h = get_pact_potion_heal_multiplier(_pacts_heal, session.get("scenario", "") if isinstance(session, dict) else None)
                    if abs(_pm_h - 1.0) > 0.001:
                        hp_restore = max(1, int(round(hp_restore * _pm_h)))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    if eff_sid_use and (hp_restore > 0 or mp_restore > 0):
        try:
            from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

            s_ctx_use = resolve_session_seasonal_mechanics_context(
                eff_sid_use,
                session,
                user_id=target_uid,
                actor_char=target_char,
            )
            cozy_bonus = float((s_ctx_use.get("player_comfort") or {}).get("cozy_indoor_recovery_bonus") or 0.0)
            if cozy_bonus > 0.0:
                if hp_restore > 0:
                    hp_restore = int(math.ceil(hp_restore * (1.0 + cozy_bonus)))
                if mp_restore > 0:
                    mp_restore = int(math.ceil(mp_restore * (1.0 + cozy_bonus)))
                feedback.append("Cozy shelter bonus")
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    temp_hp_gain = 0
    if norm_meta.get("temp_hp") or arch_id == "aegis_barrier_phial":
        thp_base = int(norm_meta.get("temp_hp") or 0)
        thp_pct = float(norm_meta.get("temp_hp_pct") or 0.0)
        temp_hp_gain = max(thp_base, int(round(post_eff_max_hp * thp_pct)))

    cur_hp_val = int(target_char.get("hp") or 0)
    cur_mp_val = int(target_char.get("mp") or 0)
    total_hp_add = cap_delta_hp + hp_restore
    total_mp_add = cap_delta_mp + mp_restore
    actual_hp = min(total_hp_add, max(0, post_eff_max_hp - cur_hp_val)) if total_hp_add > 0 else 0
    actual_mp = min(total_mp_add, max(0, post_eff_max_mp - cur_mp_val)) if total_mp_add > 0 else 0

    safe_cap_hp = max(1, post_eff_max_hp) if cur_hp_val > 0 else post_eff_max_hp
    db.apply_hp_mp_delta(
        target_uid,
        hp_delta=actual_hp,
        mp_delta=actual_mp,
        temp_hp_delta=temp_hp_gain,
        character_id=target_cid,
        session_id=eff_sid_use,
        effective_max_hp=safe_cap_hp,
        effective_max_mp=post_eff_max_mp,
    )

    if arch_id == "aphrodisiac_elixir" or narr_eff == "aphrodisiac_elixir":
        exc_boost = int(norm_meta.get("excitement_boost") or {3: 15, 2: 25, 1: 35}[item_tier])
        _apply_excitement_boost(
            eff_sid_use,
            session,
            str(target_char.get("name") or "Player"),
            exc_boost,
            aroused_turns={3: 4, 2: 6, 1: 8}[item_tier],
        )

    if deduct_from_actor and not _is_in_desire_room_sandbox(session, session_id=eff_sid_use):
        _remove_inventory_item_entry(actor_uid, item, char=actor_char or target_char)

    if actual_hp > 0:
        feedback.append(f"+{actual_hp} ❤️")
    if actual_mp > 0:
        feedback.append(f"+{actual_mp} 💙")
    if temp_hp_gain > 0:
        feedback.append(f"+{temp_hp_gain} 🛡️")

    new_char = (db.get_character_by_id(target_cid) if target_cid else None) or db.get_character(target_uid, session_id=eff_sid_use)
    return True, ", ".join(feedback), {
        "actual_hp": actual_hp,
        "actual_mp": actual_mp,
        "cap_delta_hp": cap_delta_hp,
        "cap_delta_mp": cap_delta_mp,
        "effective_max_hp": safe_cap_hp,
        "effective_max_mp": post_eff_max_mp,
        "applied_status": applied_slot_name,
        "is_drunk": is_drunk,
        "char": new_char or target_char,
    }


def _apply_consumable_to_npc_record(
    *,
    target_npc: Dict[str, Any],
    eff_npc_name: str,
    item: Dict[str, Any],
    parsed: Mapping[str, Any],
    session: Optional[Dict[str, Any]],
    eff_sid_use: Optional[int],
    curr_npcs: List[Dict[str, Any]],
    party_npcs: List[Dict[str, Any]],
) -> Tuple[List[str], bool, bool]:
    """Apply healing, slotted buffs, alcohol, and covert/narrative statuses to an NPC across both current_npcs and party_npcs."""
    from mechanics.combat.status_effects import clear_hostile_statuses, is_weapon_coating_status

    norm_meta = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    arch_id = str(norm_meta.get("archetype_id") or "").strip().lower()
    narr_eff = str(norm_meta.get("narrative_effect") or "").strip().lower()
    role = str(norm_meta.get("consumable_role") or "potion").strip().lower()
    item_tier = max(1, min(3, int(norm_meta.get("tier") or parse_item_tier(item))))
    now_abs = _session_now_abs_minute(session)

    max_hp = int(target_npc.get("max_hp", 40) or 40)
    curr_hp = int(target_npc.get("hp", max_hp) if target_npc.get("hp") is not None else max_hp)
    base_hp_req = int(norm_meta.get("hp_restore") if norm_meta.get("hp_restore") is not None else parsed.get("hp_restore") or 0)
    restore_scale = float(norm_meta.get("restore_scale") or 1.0) if norm_meta.get("restore_scale") else 1.0
    n_hp_req = (
        int(round(max(base_hp_req, compute_consumable_restore(item_tier, max_hp, role=role, resource="hp")) * restore_scale))
        if base_hp_req > 0
        else 0
    )
    actual_hp = min(n_hp_req, max(0, max_hp - curr_hp)) if n_hp_req > 0 else 0
    new_hp = min(max_hp, curr_hp + actual_hp)

    max_mp = int(target_npc.get("max_mp", 20) or 20)
    curr_mp = int(target_npc.get("mp", max_mp) if target_npc.get("mp") is not None else max_mp)
    base_mp_req = int(norm_meta.get("mp_restore") if norm_meta.get("mp_restore") is not None else parsed.get("mp_restore") or 0)
    n_mp_req = (
        int(round(max(base_mp_req, compute_consumable_restore(item_tier, max_mp, role=role, resource="mp")) * restore_scale))
        if base_mp_req > 0
        else 0
    )
    actual_mp = min(n_mp_req, max(0, max_mp - curr_mp)) if n_mp_req > 0 else 0
    new_mp = min(max_mp, curr_mp + actual_mp)

    status_list = list(target_npc.get("status_effects") or [])
    if arch_id in ("caffeine_brew", "herbal_tea", "panacea_elixir"):
        status_list, _ = _strip_alcohol_statuses(status_list)

    cured_any = False
    cure_list = [str(c).strip() for c in (parsed.get("cure_status") or ()) if str(c).strip()]
    if cure_list and status_list:
        temp_npc: Dict[str, Any] = {"status_effects": list(status_list)}
        if "all" in {c.lower() for c in cure_list}:
            cleared_npc = clear_hostile_statuses(temp_npc)
        else:
            cleared_npc = clear_hostile_statuses(temp_npc, targets=cure_list)
        status_list = list(temp_npc["status_effects"])
        cured_any = bool(cleared_npc)

    parts: List[str] = []
    if actual_hp > 0:
        parts.append(f"+{actual_hp} ❤️")
    if actual_mp > 0:
        parts.append(f"+{actual_mp} 💙")
    if cured_any:
        parts.append("ailments cleansed")

    is_hostile_eff = False
    # Deterministic covert / narrative payoffs
    if arch_id == "covert_toxin" or narr_eff == "covert_toxin":
        is_hostile_eff = True
        p_turns = {3: 3, 2: 4, 1: 5}[item_tier]
        w_turns = {3: 2, 2: 3, 1: 3}[item_tier]
        exp_min = now_abs + 60
        for st_name, st_cat, st_turns, st_pot in (
            ("Poisoned", "dot", p_turns, 10.0),
            ("Weakened", "debuff", w_turns, 0.0),
        ):
            status_list = [s for s in status_list if _clean_status_label_lower(s) != st_name.lower()]
            status_list.append({
                "name": st_name,
                "category": st_cat,
                "duration_type": "turns",
                "remaining_duration": st_turns,
                "max_duration": st_turns,
                "duration": st_turns,
                "intensity_stacks": 1,
                "potency": st_pot,
                "source": "covert_toxin",
                "metadata": {
                    "archetype_id": "covert_toxin",
                    "abs_minute_epoch": "day0",
                    "applied_at_minute": now_abs,
                    "expires_at_minute": exp_min,
                },
            })
        # Non-lethal OOC floor 1 HP
        if new_hp < 1 and max_hp >= 1:
            new_hp = 1
        parts.append("inflicted Poisoned, Weakened")
    elif arch_id == "sleeping_draught" or narr_eff == "sleeping_draught":
        is_hostile_eff = True
        _boss_tokens = ("boss", "elite", "miniboss", "mini_boss")
        is_boss_or_elite = bool(
            target_npc.get("is_boss")
            or target_npc.get("is_elite")
            or int(target_npc.get("tier_rank") or 0) >= 3
            or str(target_npc.get("rank") or "").strip().lower() in _boss_tokens
            or str(target_npc.get("role") or "").strip().lower() in _boss_tokens
            or str(target_npc.get("npc_type") or "").strip().lower() in _boss_tokens
        )
        if not is_boss_or_elite and isinstance(session, Mapping):
            eff_low_b = eff_npc_name.strip().lower()
            for enm in (session.get("nearby_enemies") or ()):
                if isinstance(enm, Mapping) and str(enm.get("name") or "").strip().lower() == eff_low_b:
                    if (
                        enm.get("is_boss")
                        or enm.get("is_elite")
                        or int(enm.get("tier_rank") or 0) >= 3
                        or str(enm.get("rank") or "").strip().lower() in _boss_tokens
                    ):
                        is_boss_or_elite = True
                        break
        if item_tier == 3 or is_boss_or_elite:
            st_name = "Drowsy"
            st_cat = "debuff"
            dur_m = 60 if item_tier == 3 else (60 if item_tier == 2 else 120)
            st_mods: Dict[str, Any] = {"acc_flat": -15, "init_flat": -20, "special_deltas": {"PER": -2}}
        else:
            st_name = "Asleep"
            st_cat = "cc"
            dur_m = 30 if item_tier == 2 else 60
            st_mods = {}
        status_list = [s for s in status_list if _clean_status_label_lower(s) not in ("drowsy", "asleep")]
        status_list.append({
            "name": st_name,
            "category": st_cat,
            "duration_type": "minutes",
            "remaining_duration": dur_m,
            "max_duration": dur_m,
            "duration": dur_m,
            "intensity_stacks": 1,
            "potency": 0.0,
            "source": "sleeping_draught",
            "metadata": {
                "archetype_id": "sleeping_draught",
                "abs_minute_epoch": "day0",
                "applied_at_minute": now_abs,
                "expires_at_minute": now_abs + dur_m,
                "modifiers": st_mods,
            },
        })
        parts.append(f"inflicted {st_name}")
    elif arch_id == "truth_serum" or narr_eff == "truth_serum":
        is_hostile_eff = True
        dur_m = {3: 30, 2: 60, 1: 90}[item_tier]
        dc_mod = -2 if item_tier == 3 else -3
        status_list = [s for s in status_list if _clean_status_label_lower(s) != "loosened"]
        status_list.append({
            "name": "Loosened",
            "category": "social",
            "duration_type": "minutes",
            "remaining_duration": dur_m,
            "max_duration": dur_m,
            "duration": dur_m,
            "intensity_stacks": 1,
            "potency": 0.0,
            "source": "truth_serum",
            "metadata": {
                "archetype_id": "truth_serum",
                "abs_minute_epoch": "day0",
                "applied_at_minute": now_abs,
                "expires_at_minute": now_abs + dur_m,
                "modifiers": {"interrogation_dc_mod": dc_mod},
            },
        })
        parts.append("inflicted Loosened")
    else:
        new_inst, _is_drunk = _build_status_instance_for_item(item, status_list, now_abs)
        if new_inst is not None:
            if str(norm_meta.get("buff_slot") or "").strip().lower() == "coating":
                status_list = [s for s in status_list if not is_weapon_coating_status(s)]
            if arch_id == "aphrodisiac_elixir" or narr_eff == "aphrodisiac_elixir":
                dur_t = max(1, int(new_inst.get("remaining_duration") or {3: 4, 2: 6, 1: 8}[item_tier]))
                new_inst.setdefault("metadata", {})["expires_at_minute"] = now_abs + (dur_t * 15)
            status_list, _ = apply_slotted_consumable_status(status_list, new_inst)
            parts.append(str(new_inst.get("name") or "buffed"))

            if arch_id == "aphrodisiac_elixir" or narr_eff == "aphrodisiac_elixir":
                exc_boost = int(norm_meta.get("excitement_boost") or {3: 15, 2: 25, 1: 35}[item_tier])
                _apply_excitement_boost(
                    eff_sid_use,
                    session,
                    eff_npc_name,
                    exc_boost,
                    aroused_turns={3: 4, 2: 6, 1: 8}[item_tier],
                )
                if eff_sid_use:
                    _apply_npc_vibe_and_energy_lift(
                        int(eff_sid_use),
                        eff_npc_name,
                        vibe_delta={3: 10, 2: 15, 1: 20}[item_tier],
                    )
            elif arch_id == "warming_massage_oil" or narr_eff == "warming_massage_oil":
                if eff_sid_use:
                    _apply_npc_vibe_and_energy_lift(
                        int(eff_sid_use),
                        eff_npc_name,
                        vibe_delta=1 if item_tier == 3 else 2,
                    )
        else:
            if parsed.get("inflict_status"):
                for inf_s in parsed["inflict_status"]:
                    if inf_s not in status_list:
                        status_list.append(inf_s)
                parts.append(f"inflicted {', '.join(parsed['inflict_status'])}")
            if parsed.get("buffs"):
                for k in parsed["buffs"].keys():
                    tag = f"+{k.upper()}"
                    if tag not in status_list:
                        status_list.append(tag)

    # Sync vitals & statuses across all matching entries in both current_npcs and party_npcs
    eff_low = eff_npc_name.strip().lower()
    updated_curr = False
    for n in curr_npcs:
        if isinstance(n, dict) and str(n.get("name") or "").strip().lower() == eff_low:
            n["hp"] = new_hp
            n["mp"] = new_mp
            n["status_effects"] = copy.deepcopy(status_list)
            updated_curr = True
    updated_party = False
    for pn in party_npcs:
        if isinstance(pn, dict) and str(pn.get("name") or "").strip().lower() == eff_low:
            pn["hp"] = new_hp
            pn["mp"] = new_mp
            pn["status_effects"] = copy.deepcopy(status_list)
            updated_party = True

    if eff_sid_use:
        sync_npc_consumable_statuses_to_drive_state(
            int(eff_sid_use),
            eff_npc_name,
            status_list,
            now_abs_minute=now_abs,
        )
        if updated_curr:
            db.update_session_npcs(int(eff_sid_use), curr_npcs)
            if isinstance(session, dict):
                session["current_npcs"] = curr_npcs
        if updated_party:
            db.set_session_party_npcs(int(eff_sid_use), party_npcs)
            if isinstance(session, dict):
                session["party_npcs"] = party_npcs

    return parts, (actual_hp > 0 or cured_any), is_hostile_eff


def share_consumable_with_target(
    user_id: int,
    item: Dict[str, Any],
    target_type: str,
    target_name: str,
    session: Optional[Dict[str, Any]] = None,
    target_user_id: Optional[int] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Share a Food or Drink consumable (1-turn OOC social action) with a companion or NPC."""
    from mechanics.combat import is_in_combat
    from mechanics.world.presence.schedule_blocks import get_time_block_key

    eff_sid = int((session or {}).get("id") or 0) or db.get_active_session_id_for_user(user_id)
    if isinstance(session, dict) and is_in_combat(session):
        return False, "🚫 Food and drinks can only be shared outside combat.", {"reason": "in_combat"}
    if not can_share_consumable(item):
        return False, "🚫 Only food and drinks can be shared.", {"reason": "not_shareable"}

    actor_char = (db.get_character(user_id, session_id=eff_sid) if eff_sid else None) or db.get_character(user_id) or {}
    actor_name = str(actor_char.get("name") or "You").strip() or "You"
    item_name = str(item.get("name") or "Meal").strip()
    norm_meta = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    tier = max(1, min(3, int(norm_meta.get("tier") or parse_item_tier(item))))
    slot_label = "DRINK" if str(norm_meta.get("consumable_role") or "").lower() == "drink" else "MEAL"
    in_desire_room = _is_in_desire_room_sandbox(session, session_id=eff_sid)
    parsed = parse_item_effect(item)

    ttype_low = str(target_type or "npc").strip().lower()
    if ttype_low == "player" and target_user_id:
        tgt_char = (db.get_character(int(target_user_id), session_id=eff_sid) if eff_sid else None) or db.get_character(int(target_user_id))
        if not tgt_char:
            return False, f"❌ Player '{target_name}' not found.", {"reason": "target_not_found"}
        gate_ok, gate_msg = _check_consumable_safety_gates(
            item,
            session=session,
            actor_char=actor_char,
            target_npc_or_char=tgt_char,
            target_is_player=True,
        )
        if not gate_ok:
            return False, gate_msg, {"reason": "safety_blocked"}

        ok_a, _m_a, res_a = _apply_consumable_to_character(
            actor_uid=user_id,
            target_uid=user_id,
            target_char=actor_char,
            item=item,
            parsed=parsed,
            session=session,
            eff_sid_use=eff_sid,
            deduct_from_actor=True,
            actor_char=actor_char,
        )
        ok_b, _m_b, res_b = _apply_consumable_to_character(
            actor_uid=user_id,
            target_uid=int(target_user_id),
            target_char=tgt_char,
            item=item,
            parsed=parsed,
            session=session,
            eff_sid_use=eff_sid,
            deduct_from_actor=False,
            actor_char=actor_char,
        )
        tgt_disp = str(tgt_char.get("name") or target_name)
        stage_dir = (
            f"[STAGE DIRECTION — SHARED {slot_label}]: {actor_name} shared {item_name} with {tgt_disp}, "
            f"and both enjoyed the comforting moment together. Narrate sharing it warmly."
        )
        return (ok_a and ok_b), f"🍽️ Shared **{item_name}** with **{tgt_disp}**!", {
            "taste_reaction": "liked",
            "social_cap_reached": False,
            "affinity_delta": 0,
            "vibe_delta": 0,
            "social_energy_delta": 0,
            "player_buff_applied": res_a.get("applied_status") or "",
            "partner_buff_applied": res_b.get("applied_status") or "",
            "player_actual_hp": int(res_a.get("actual_hp") or 0),
            "player_actual_mp": int(res_a.get("actual_mp") or 0),
            "partner_actual_hp": int(res_b.get("actual_hp") or 0),
            "partner_actual_mp": int(res_b.get("actual_mp") or 0),
            "stage_direction": stage_dir,
            "desire_room_sandbox": in_desire_room,
        }

    # Companion / NPC share
    char_id = int(actor_char.get("id") or 0)
    target_npc, contact, curr_npcs, party_npcs, is_party_comp = _resolve_npc_and_contact(
        eff_sid, session, target_name, char_id
    )
    eff_npc_name = str(
        (target_npc or {}).get("name")
        or (contact or {}).get("name")
        or target_name
        or "Companion"
    ).strip()
    gate_ok, gate_msg = _check_consumable_safety_gates(
        item,
        session=session,
        actor_char=actor_char,
        target_npc_or_char=target_npc,
        contact=contact,
        session_id=eff_sid,
        target_name=eff_npc_name,
        target_is_player=False,
    )
    if not gate_ok:
        return False, gate_msg, {"reason": "safety_blocked"}

    taste_reaction = _evaluate_consumable_taste_reaction(item, norm_meta, target_npc, contact)

    cur_day = max(1, int((session or {}).get("current_day") or 1))
    cur_min = int((session or {}).get("current_minute") or 480) % 1440
    cur_block = get_time_block_key(cur_min)

    social_cap_reached = False
    if eff_sid and eff_npc_name:
        drive_state = db.get_npc_drive_state(int(eff_sid), eff_npc_name) or {}
        share_log = [e for e in (drive_state.get("shared_consumable_log") or []) if isinstance(e, dict)]
        same_block = any(
            int(e.get("day") or 0) == cur_day and str(e.get("block") or "").strip().lower() == cur_block
            for e in share_log
        )
        today_count = sum(1 for e in share_log if int(e.get("day") or 0) == cur_day)
        social_cap_reached = bool(same_block or today_count >= 2)

    if taste_reaction == "disliked" or social_cap_reached:
        affinity_delta = 0
        vibe_delta = 0
        energy_delta = 0
    elif taste_reaction == "liked":
        affinity_delta = {3: 4, 2: 6, 1: 10}[tier]
        vibe_delta = 15
        energy_delta = 15
    else:
        affinity_delta = {3: 2, 2: 4, 1: 6}[tier]
        vibe_delta = 10
        energy_delta = 10

    # Player ALWAYS receives full Meal/Drink buff + restore (deducting once unless in Desire Room)
    _ok_p, _msg_p, res_p = _apply_consumable_to_character(
        actor_uid=user_id,
        target_uid=user_id,
        target_char=actor_char,
        item=item,
        parsed=parsed,
        session=session,
        eff_sid_use=eff_sid,
        deduct_from_actor=True,
        actor_char=actor_char,
    )

    # Companion / NPC buff + restore when not disliked
    if taste_reaction != "disliked" and target_npc is not None:
        _apply_consumable_to_npc_record(
            target_npc=target_npc,
            eff_npc_name=eff_npc_name,
            item=item,
            parsed=parsed,
            session=session,
            eff_sid_use=eff_sid,
            curr_npcs=curr_npcs,
            party_npcs=party_npcs,
        )

    if eff_sid and eff_npc_name and taste_reaction != "disliked" and not social_cap_reached:
        db.upsert_contact(
            int(eff_sid),
            eff_npc_name.lower().replace(" ", "_"),
            eff_npc_name,
            character_id=char_id,
            delta_score=affinity_delta,
        )
        _apply_npc_vibe_and_energy_lift(
            int(eff_sid),
            eff_npc_name,
            vibe_delta=vibe_delta,
            energy_delta=energy_delta,
            share_log_entry={"day": cur_day, "block": cur_block},
        )

    if taste_reaction == "disliked":
        stage_dir = (
            f"[STAGE DIRECTION — SHARED {slot_label}]: {actor_name} offered to share {item_name} with {eff_npc_name}, "
            f"who politely declined a taste while {actor_name} enjoyed it."
        )
        msg_out = f"🍽️ You enjoyed **{item_name}** while **{eff_npc_name}** politely passed on a bite."
    elif social_cap_reached:
        stage_dir = (
            f"[STAGE DIRECTION — SHARED {slot_label}]: {actor_name} shared {item_name} with {eff_npc_name} again; "
            f"{eff_npc_name} kept things easygoing while {actor_name} refreshed themselves."
        )
        msg_out = f"🍽️ Shared **{item_name}** with **{eff_npc_name}** (you feel refreshed)."
    elif taste_reaction == "liked":
        stage_dir = (
            f"[STAGE DIRECTION — SHARED {slot_label}]: {actor_name} shared {item_name} with {eff_npc_name}, "
            f"who visibly lit up at the familiar favorite flavor. Narrate the warm shared moment."
        )
        msg_out = f"🍽️ Shared **{item_name}** with **{eff_npc_name}** — they loved it!"
    else:
        stage_dir = (
            f"[STAGE DIRECTION — SHARED {slot_label}]: {actor_name} shared {item_name} with {eff_npc_name}, "
            f"who gladly joined in and appreciated the gesture. Narrate sharing it together."
        )
        msg_out = f"🍽️ Shared **{item_name}** with **{eff_npc_name}**."

    return True, msg_out, {
        "taste_reaction": taste_reaction,
        "social_cap_reached": social_cap_reached,
        "affinity_delta": affinity_delta,
        "vibe_delta": vibe_delta,
        "social_energy_delta": energy_delta,
        "shared_day": cur_day,
        "shared_block": cur_block,
        "is_party_companion": is_party_comp,
        "player_buff_applied": res_p.get("applied_status") or "",
        "player_actual_hp": int(res_p.get("actual_hp") or 0),
        "player_actual_mp": int(res_p.get("actual_mp") or 0),
        "stage_direction": stage_dir,
        "desire_room_sandbox": in_desire_room,
    }


def apply_item_to_target(
    user_id: int,
    item: Dict[str, Any],
    target_type: str,
    target_name: str,
    session: Optional[Dict[str, Any]] = None,
    target_user_id: Optional[int] = None,
    *,
    mode: str = "use",
) -> Tuple[bool, str]:
    """
    Executes item usage on a designated target (Self, Companion, Other Player, Monster, NPC, or Ground).
    Deducts 1 item from user's inventory (unless inside Desire Room sandbox) and updates target vitals/status or triggers gifting.
    Returns (success_bool, message_string).
    """
    parsed = parse_item_effect(item)
    item_name = item.get("name", "Item")

    # Check if item is a Digital Media Item (Photo, Video)
    if is_digital_item(item):
        d_meta = parse_digital_item_metadata(item) or {}
        caption = d_meta.get("caption") or item.get("effect", "")
        contact_name = d_meta.get("contact_name", "Unknown Contact")
        media_type = d_meta.get("media_type", "photo")

        if "video" in media_type and ("nsfw" in media_type or "intimate" in media_type):
            type_title = "🔞 Intimate Video"
        elif "video" in media_type:
            type_title = "📹 Video"
        elif "nsfw" in media_type or "intimate" in media_type:
            type_title = "🔞 Intimate Photo"
        else:
            type_title = "📸 Photo"

        msg = (
            f"📱 **Viewing {type_title} from {contact_name}**\n"
            f"> *\"{caption}\"*\n\n"
            f"*(Digital media is stored on your device and remains in your inventory. Use 'Drop' if you wish to delete it).* "
        )
        return True, msg

    # Check if item is a Key Item / Narrative Artifact
    if is_key_item(item):
        clean_desc = str(item.get("effect") or "").replace("Important narrative item:", "").strip()
        desc_text = clean_desc if clean_desc else f"An essential narrative artifact: **{item_name}**."
        return True, (
            f"📜 **Examining Narrative Artifact: {item_name}**\n"
            f"> *\"{desc_text}\"*\n\n"
            f"*(Key items are permanent narrative artifacts and cannot be directly consumed. Present or use them during dialogue and story encounters).* "
        )

    # Check if item is a Spellbook / Grimoire
    is_spellbook = False
    spell_id = None
    if item.get("item_type") == "Spellbook" or item.get("effect", "").startswith("[SPELLBOOK_JSON]"):
        from mechanics.items.equipment import parse_equipment_metadata
        meta = parse_equipment_metadata(item)
        spell_id = meta.get("spell_id")
        is_spellbook = True
    elif any(item_name.lower().startswith(p) for p in ["spellbook:", "grimoire:", "tome:", "scroll:", "datapad:", "schematic:"]):
        is_spellbook = True
        parts = item_name.split(":", 1)
        if len(parts) > 1:
            sp_name = parts[1].strip()
            from mechanics.magic.spells import get_all_spells
            for sid, sp in get_all_spells().items():
                if sp["name"].lower() == sp_name.lower():
                    spell_id = sid
                    break

    if is_spellbook:
        scen_check = (session or {}).get("scenario", "")
        if not scen_check:
            try:
                active_sid = db.get_active_session_id_for_user(user_id)
                if active_sid:
                    s_row = db.get_session(active_sid)
                    if s_row:
                        scen_check = s_row.get("scenario", "")
                if not scen_check and user_id:
                    c_row = db.get_character(user_id)
                    if c_row:
                        scen_check = c_row.get("scenario", "")
            except Exception:
                pass
        from mechanics.magic.spells.arts import resolve_spell_system_mode

        spell_mode = resolve_spell_system_mode(scen_check)
        if spell_mode == "anomalous":
            return (
                False,
                "🚫 **Innate Ability Restriction:** In *Anomalous Incursions*, agents possess a fixed set of 5 innate special abilities and cannot learn new spells from spellbooks or grimoires. Only equipping **Anomalous** gear with an embedded ability can grant additional active skills.",
            )
        if spell_mode == "none":
            return (
                False,
                "🚫 **Spellcasting Unavailable:** Spellbooks, schematics, and arcane abilities cannot be learned in this setting.",
            )
        if not spell_id:
            return False, "❌ This spellbook appears illegible or damaged."
        from mechanics.magic.spells import get_spell, register_spell

        if "meta" in locals() and isinstance(meta, dict) and "spell_data" in meta:
            register_spell(meta["spell_data"])

        sp = get_spell(spell_id)
        if not sp and "meta" in locals() and isinstance(meta, dict) and "spell_data" in meta:
            sp = meta["spell_data"]

        sp_name = sp["name"] if sp else "Ancient Spell"

        eff_sid_sp = int((session or {}).get("id") or 0) or None
        char = db.get_character(user_id, session_id=eff_sid_sp) if eff_sid_sp else db.get_character(user_id)
        if db.has_learned_spell(user_id, spell_id, char=char, session_id=eff_sid_sp):
            return False, f"📖 You have already mastered **{sp_name}**!"

        spell_payload = meta.get("spell_data") if ("meta" in locals() and isinstance(meta, dict)) else None
        db.learn_spell(user_id, spell_id, spell_data=spell_payload, char=char, session_id=eff_sid_sp)
        db.remove_item(user_id, item["id"], char=char, session_id=eff_sid_sp)
        tier_str = sp.get("tier_name", "Basic") if sp else "Basic"
        disc_str = sp.get("discipline", "attack").title() if sp else "Magic"
        mp_cost = sp.get("mp_cost", 0) if sp else 0
        max_mp = char.get("max_mp", 0) if char else 0
        warning_note = ""
        if mp_cost > max_mp:
            warning_note = f"\n⚠️ *Note: This spell requires **{mp_cost} MP**, but your maximum MP capacity is currently **{max_mp} MP**. You will need to raise your INT/arcane pool before casting it in battle!*"
        return True, f"✨ **Spell Learned!** You studied **{item_name}** and mastered **{sp_name}** ({tier_str} {disc_str} Magic)!{warning_note}"

    eff_sid_use = int((session or {}).get("id") or 0) or None
    in_desire_room = _is_in_desire_room_sandbox(session, session_id=eff_sid_use)

    if mode == "share":
        ok_sh, msg_sh, _info_sh = share_consumable_with_target(
            user_id,
            item,
            target_type,
            target_name,
            session=session,
            target_user_id=target_user_id,
        )
        return ok_sh, msg_sh

    # Reusable drying utility (e.g., Undokai Sports Towel): clears is_wet without consuming the item.
    if mode != "gift" and target_type in ("self", "companion", "player", "npc", "contact"):
        from mechanics.items.seasonal_badges import can_item_dry_wet

        if can_item_dry_wet(item):
            dried_any = False
            display_tgt = "yourself"
            eff_target_uid = int(target_user_id) if target_type == "player" and target_user_id else user_id
            if target_type == "self" or target_name.lower() in ("yourself", "self", "me"):
                tgt_char = (
                    (db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None)
                    or db.get_character(user_id)
                )
                tgt_actor_name = str((tgt_char or {}).get("name") or "").strip()
                tgt_cid = (tgt_char or {}).get("id")
                display_tgt = tgt_actor_name or "yourself"
            elif target_type == "player":
                tgt_char = (
                    (db.get_character(eff_target_uid, session_id=eff_sid_use) if eff_sid_use else None)
                    or db.get_character(eff_target_uid)
                )
                if not tgt_char:
                    return False, "❌ Target player not found."
                tgt_actor_name = str(tgt_char.get("name") or target_name).strip()
                tgt_cid = tgt_char.get("id")
                display_tgt = tgt_actor_name or target_name
            else:
                tgt_char = None
                tgt_actor_name = str(target_name or "").strip()
                tgt_cid = None
                display_tgt = tgt_actor_name or "companion"

            if tgt_char is not None:
                for st_entry in (db.get_status_effects(eff_target_uid, character_id=tgt_cid, session_id=eff_sid_use) or []):
                    st_label = (
                        str((st_entry.get("metadata") or {}).get("raw_tag") or st_entry.get("name") or "").strip()
                        if isinstance(st_entry, dict)
                        else str(st_entry or "").strip()
                    )
                    if st_label and any(tok in st_label.lower() for tok in ("soaked", "drenched", "wet")):
                        db.remove_status_effect(eff_target_uid, st_label, character_id=tgt_cid, session_id=eff_sid_use)
                        dried_any = True
            if eff_sid_use and tgt_actor_name:
                try:
                    from mechanics.characters.physical_state import canonical_actor_key, match_actor_key

                    phys_st = db.get_session_physical_state(eff_sid_use)
                    if isinstance(phys_st, dict) and isinstance(phys_st.get("actors"), dict):
                        actors_map = phys_st["actors"]
                        matched_k = next(
                            (
                                ak
                                for ak, av in actors_map.items()
                                if isinstance(av, dict)
                                and str(av.get("name") or ak).strip().lower() == tgt_actor_name.lower()
                            ),
                            None,
                        )
                        if matched_k is None:
                            if tgt_char is not None:
                                c_key = canonical_actor_key(tgt_actor_name)
                                matched_k = c_key if c_key in actors_map else None
                                if matched_k is None:
                                    p_keys = [
                                        ak
                                        for ak, av in actors_map.items()
                                        if isinstance(av, dict) and av.get("actor_type") == "player"
                                    ]
                                    if len(p_keys) == 1:
                                        matched_k = p_keys[0]
                            else:
                                cand = match_actor_key(tgt_actor_name, actors_map)
                                matched_k = cand if cand in actors_map else None
                        if matched_k and isinstance(actors_map.get(matched_k), dict):
                            if actors_map[matched_k].get("is_wet"):
                                actors_map[matched_k]["is_wet"] = 0
                                db.update_session_physical_state(eff_sid_use, phys_st)
                                dried_any = True
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass
            if dried_any:
                return True, f"🧴 Used **{item_name}** to dry **{display_tgt}** cleanly (keepsake remains in pack)."
            return True, f"🧴 **{item_name}** is ready — **{display_tgt}** is already dry (keepsake remains in pack)."

    # 1. Target: SELF
    if (
        target_type == "self"
        or target_name.lower() in ("yourself", "self", "me")
        or (target_type == "player" and (target_user_id is None or int(target_user_id) == int(user_id)))
    ):
        char = (db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(user_id)
        if not char:
            return False, "❌ Character not found."

        gate_ok, gate_msg = _check_consumable_safety_gates(
            item,
            session=session,
            actor_char=char,
            target_npc_or_char=char,
            target_is_player=True,
        )
        if not gate_ok:
            return False, gate_msg

        raw_meta_self = _extract_raw_item_meta(item)
        self_tags = {
            str(t).strip().lower()
            for t in (list(raw_meta_self.get("tags") or ()) + list(item.get("tags") or ()))
            if str(t).strip()
        }
        item_name_low = str(item_name or "").strip().lower()
        eff_lang_use = str((session or {}).get("narration_language") or (session or {}).get("language") or "en")

        # 1a. Omikuji Fortune Slip (daily 1/day cap; single shrine redraw after Minor Misfortune)
        if "omikuji" in item_name_low or "omikuji" in self_tags:
            loc_low_use = str((session or {}).get("current_location") or "").lower()
            at_shrine_use = any(tok in loc_low_use for tok in ("shrine", "temple", "torii", "sanctuary"))
            omi_res = draw_session_omikuji(
                int(eff_sid_use or 0),
                user_id,
                session=session,
                at_shrine_redraw=at_shrine_use,
                lang=eff_lang_use,
                character_id=char.get("id"),
                consume_item=None if in_desire_room else item,
                consume_char=char,
            )
            if not omi_res.get("allowed"):
                return False, str(omi_res.get("formatted_message") or "🏮 Already drew Omikuji today.")
            return True, str(omi_res.get("formatted_message") or f"🎋 Used **{item_name}**.")

        # 1b. Festival Mystery Items (Angpao & Painted Renewal Egg) with strict anti-arbitrage payout cap
        mystery_kind = str(raw_meta_self.get("mystery_kind") or item.get("mystery_kind") or "").strip().lower()
        if not mystery_kind:
            if "angpao" in item_name_low:
                mystery_kind = "angpao"
            elif "renewal egg" in item_name_low:
                mystery_kind = "painted_renewal_egg"

        if mystery_kind in ("angpao", "painted_renewal_egg"):
            from mechanics.world.calendar import resolve_mystery_festival_item_outcome

            paid_raw = (
                raw_meta_self.get("purchase_price_paid")
                if raw_meta_self.get("purchase_price_paid") is not None
                else item.get("purchase_price_paid")
            )
            is_shrine_grant = bool(
                raw_meta_self.get("shrine_sacred_grant")
                or item.get("shrine_sacred_grant")
            )
            if is_shrine_grant:
                was_shop_bought = True
                purchase_price_paid = 0
            else:
                was_shop_bought = bool(
                    raw_meta_self.get("was_shop_bought")
                    or item.get("was_shop_bought")
                    or paid_raw is not None
                )
                purchase_price_paid = 0
                if paid_raw is not None:
                    try:
                        parsed_paid = float(paid_raw)
                        if math.isfinite(parsed_paid):
                            purchase_price_paid = max(0, int(parsed_paid))
                    except (TypeError, ValueError):
                        purchase_price_paid = 0
            eff_day_use = max(1, int((session or {}).get("current_day") or 1))
            party_lvl_use = max(1, int(char.get("level") or 1))
            raw_item_id = item.get("id")
            if raw_item_id is not None and str(raw_item_id).strip() != "":
                try:
                    draw_idx_use = max(0, int(raw_item_id))
                except (TypeError, ValueError):
                    draw_idx_use = zlib.crc32(f"{item_name}|{item.get('effect', '')}".encode("utf-8", errors="replace"))
            else:
                draw_idx_use = zlib.crc32(f"{item_name}|{item.get('effect', '')}".encode("utf-8", errors="replace"))

            myst_res = resolve_mystery_festival_item_outcome(
                item_kind=mystery_kind,
                session_id=int(eff_sid_use or 0),
                user_id=user_id,
                current_day=eff_day_use,
                draw_index=draw_idx_use,
                party_level=party_lvl_use,
                was_shop_bought=was_shop_bought,
                purchase_price_paid=purchase_price_paid,
                lang=eff_lang_use,
            )
            gold_aw = max(0, int(myst_res.get("gold_awarded") or 0))
            m_hp_req = max(0, int(myst_res.get("hp_restore") or 0))
            m_mp_req = max(0, int(myst_res.get("mp_restore") or 0))
            m_actual_hp = min(m_hp_req, max(0, int(char.get("max_hp") or 0) - int(char.get("hp") or 0))) if m_hp_req > 0 else 0
            m_actual_mp = min(m_mp_req, max(0, int(char.get("max_mp") or 0) - int(char.get("mp") or 0))) if m_mp_req > 0 else 0
            m_feedback: List[str] = []

            with db.UnitOfWork():
                if m_actual_hp > 0 or m_actual_mp > 0 or gold_aw > 0:
                    db.apply_hp_mp_delta(
                        user_id,
                        hp_delta=m_actual_hp,
                        mp_delta=m_actual_mp,
                        gold_delta=gold_aw,
                        character_id=char.get("id"),
                        session_id=eff_sid_use,
                    )
                if gold_aw > 0:
                    m_feedback.append(f"+{gold_aw} gold")
                if m_actual_hp > 0:
                    m_feedback.append(f"+{m_actual_hp} ❤️")
                if m_actual_mp > 0:
                    m_feedback.append(f"+{m_actual_mp} 💙")
                m_buffs = myst_res.get("buffs") if isinstance(myst_res.get("buffs"), dict) else {}
                for bk, bv in m_buffs.items():
                    iv = int(bv or 0)
                    if iv == 0:
                        continue
                    b_lbl = f"{iv:+d} {str(bk).upper()}"
                    m_feedback.append(b_lbl)
                    db.add_status_effect(
                        user_id,
                        f"[{b_lbl}] [10 turns]",
                        character_id=char.get("id"),
                        session_id=eff_sid_use,
                    )
                if not in_desire_room:
                    _remove_inventory_item_entry(user_id, item, char=char)

            new_char = (db.get_character_by_id(char["id"]) if char.get("id") else None) or db.get_character(user_id)
            m_title = str(myst_res.get("title") or item_name)
            m_note = str(myst_res.get("message") or "").strip()
            m_desc = f" ({', '.join(m_feedback)})" if m_feedback else ""
            note_line = f"\n{m_note}" if m_note else ""
            return True, (
                f"🧧 **{m_title}**!{m_desc}{note_line}\n"
                f"❤️ **{new_char['hp']}/{new_char['max_hp']}** | 💙 **{new_char['mp']}/{new_char['max_mp']}**"
            )

        # 1c. Standard Self Consumables + Slotted Buffs + cap_delta + Two-Stage Alcohol
        _ok_s, fb_str, res_s = _apply_consumable_to_character(
            actor_uid=user_id,
            target_uid=user_id,
            target_char=char,
            item=item,
            parsed=parsed,
            session=session,
            eff_sid_use=eff_sid_use,
            deduct_from_actor=True,
            actor_char=char,
        )
        desc = f" ({fb_str})" if fb_str else ""
        new_char = res_s["char"]
        return True, (
            f"✨ You used **{item_name}** on yourself!{desc}\n"
            f"❤️ **{new_char['hp']}/{res_s['effective_max_hp']}** | 💙 **{new_char['mp']}/{res_s['effective_max_mp']}**"
        )

    # 2. Target: OTHER PLAYER (rejected in solo sessions)
    elif target_type == "player" and target_user_id is not None and int(target_user_id) != int(user_id):
        return False, "❌ Target player is not in your session."

    # 3. Target: COMPANION / NPC
    elif target_type in ("companion", "npc", "contact"):
        actor_char = (db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(user_id) or {}
        char_id = int(actor_char.get("id") or 0)
        target_npc, contact, curr_npcs, party_npcs, _is_party = _resolve_npc_and_contact(
            eff_sid_use, session, target_name, char_id
        )
        gate_ok, gate_msg = _check_consumable_safety_gates(
            item,
            session=session,
            actor_char=actor_char,
            target_npc_or_char=target_npc,
            contact=contact,
            session_id=eff_sid_use,
            target_name=target_name,
            target_is_player=False,
        )
        if not gate_ok:
            return False, gate_msg

        if mode == "gift":
            if is_giftable_item(item) or is_key_item(item) or item.get("item_type"):
                ok, gift_msg, _delta = evaluate_gift_reaction(user_id, item, target_name, session=session, target_user_id=target_user_id)
                return ok, gift_msg

        if not in_desire_room:
            _remove_inventory_item_entry(user_id, item, char=actor_char)

        if target_npc is not None:
            eff_npc_name = str(target_npc.get("name") or target_name).strip()
            parts, helpful_action, is_hostile_eff = _apply_consumable_to_npc_record(
                target_npc=target_npc,
                eff_npc_name=eff_npc_name,
                item=item,
                parsed=parsed,
                session=session,
                eff_sid_use=eff_sid_use,
                curr_npcs=curr_npcs,
                party_npcs=party_npcs,
            )
            if eff_sid_use and helpful_action and not is_hostile_eff and not parsed.get("inflict_status"):
                db.upsert_contact(
                    int(eff_sid_use),
                    eff_npc_name.lower().replace(" ", "_"),
                    eff_npc_name,
                    character_id=char_id,
                    delta_score=3,
                )

            desc = f" ({', '.join(parts)})" if parts else ""
            return True, f"✨ You used **{item_name}** on **{eff_npc_name}**!{desc}"

        return True, f"✨ You used **{item_name}** on **{target_name}**."

    # 4. Target: MONSTER / ENEMY (Combat Throwable or distraction)
    elif target_type in ("monster", "enemy") and session:
        from mechanics.combat.attributes import calculate_combat_attributes
        from mechanics.combat.enemies import get_enemy_armor_profile
        from mechanics.combat.formulas import apply_elemental_reaction_on_hit, hydrate_enemy_dt_attrs, is_combat_target_wet
        from mechanics.combat.status_effects import apply_status_effect
        from mechanics.items.consumables.effects import compute_throwable_damage

        actor_char = (
            ((db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(user_id) or {})
            if user_id
            else {}
        )
        monsters = session.get("nearby_enemies") or []
        monster = next((m for m in monsters if isinstance(m, dict) and m.get("name", "").lower() == target_name.lower()), None)
        if not in_desire_room:
            _remove_inventory_item_entry(user_id, item, char=actor_char or None)

        eq_map_u = (
            db.call_with_supported_kwargs(db.get_equipment, user_id, char=actor_char, session_id=eff_sid_use)
            if user_id and actor_char
            else {}
        ) or {}
        eq_list_u = [v for v in eq_map_u.values() if isinstance(v, dict)]
        scen_u = str((session or {}).get("scenario") or actor_char.get("scenario") or "fantasy")
        player_attrs = (
            calculate_combat_attributes(
                actor_char,
                eq_list_u,
                scenario=scen_u,
                allow_non_combat=True,
                session_id=int(eff_sid_use or 0),
            )
            if actor_char
            else {"per": 5, "int": 5}
        )
        s_mods_t = session.get("seasonal_combat_modifiers") if isinstance(session.get("seasonal_combat_modifiers"), Mapping) else None
        foe_attrs: Dict[str, Any] = {}
        if monster:
            foe_armor = get_enemy_armor_profile(monster.get("archetype", "Brute"))
            foe_attrs = calculate_combat_attributes(monster)
            hydrate_enemy_dt_attrs(foe_attrs, foe_armor)
            foe_attrs.update({
                "armor_type": foe_armor.get("armor_type", "medium"),
                "weaknesses": monster.get("weaknesses", []),
                "resistances": monster.get("resistances", []),
                "immunities": monster.get("immunities", []),
                "physicality": monster.get("physicality", "corporeal"),
            })

        if monster and parsed.get("tactical_kind") == "flashbang":
            apply_status_effect(monster, "Blinded [2 turns]", source="flashbang", target_attrs=foe_attrs, source_attrs=player_attrs)
            apply_status_effect(monster, "Staggered [1 turn]", source="flashbang", target_attrs=foe_attrs, source_attrs=player_attrs)
            if parsed["damage"] > 0:
                fb_res = compute_throwable_damage(
                    item,
                    player_attrs,
                    foe_attrs,
                    is_splash=False,
                    seasonal_combat_mods=s_mods_t,
                )
                fb_dmg = int(fb_res["damage"])
                if fb_dmg > 0:
                    monster["hp"] = max(0, int(monster.get("hp", 30) or 0) - fb_dmg)
            db.update_session_enemies(session["id"], monsters)
            return True, f"💥 You threw **{item_name}** at **{monster['name']}**, inflicting **Blinded** and **Staggered**!"
        elif monster and parsed["damage"] > 0:
            th_res = compute_throwable_damage(
                item,
                player_attrs,
                foe_attrs,
                is_splash=False,
                seasonal_combat_mods=s_mods_t,
            )
            base_throw_dmg = int(th_res["damage"])
            total_dmg = base_throw_dmg
            monster["hp"] = max(0, int(monster.get("hp", 30) or 0) - base_throw_dmg)
            throw_elem = str(th_res.get("element") or _resolve_throwable_element(item, parsed, item_name))
            rx_res: Optional[Dict[str, Any]] = None
            rx_log: List[str] = []
            if base_throw_dmg > 0 and throw_elem and int(monster.get("hp", 0) or 0) > 0:
                raw_wx_wet_t = bool(
                    session.get("weather_applies_wet")
                    or (isinstance(s_mods_t, Mapping) and s_mods_t.get("is_active") and s_mods_t.get("weather_applies_wet"))
                )
                wx_wet_t = bool(raw_wx_wet_t and is_combat_target_wet(monster, {"session": session}))
                rx_res = apply_elemental_reaction_on_hit(
                    monster,
                    throw_elem,
                    base_throw_dmg,
                    target_attrs=foe_attrs,
                    weather_applies_wet=wx_wet_t,
                    boss_telegraph_state=session.get("boss_telegraph_state") if isinstance(session.get("boss_telegraph_state"), dict) else None,
                    combat_log=rx_log,
                    source="throwable_reaction",
                    source_attrs=player_attrs,
                )
                if rx_res and int(rx_res.get("bonus_damage", 0) or 0) > 0:
                    bonus_d = int(rx_res["bonus_damage"])
                    monster["hp"] = max(0, int(monster.get("hp", 0) or 0) - bonus_d)
                    total_dmg += bonus_d
            if int(monster.get("hp", 0) or 0) > 0 and parsed["inflict_status"] and not (rx_res and rx_res.get("skip_signature_ailment")):
                for inf_s in parsed["inflict_status"]:
                    apply_status_effect(monster, str(inf_s), source="throwable", target_attrs=foe_attrs, source_attrs=player_attrs)
            db.update_session_enemies(session["id"], monsters)
            rx_suffix = f" {' '.join(rx_log)}" if rx_log else ""
            return True, f"💥 You threw **{item_name}** at **{monster['name']}** dealing **{total_dmg} damage**!{rx_suffix} (❤️ {monster['hp']}/{monster.get('max_hp', 30)})"
        elif monster and parsed["hp_restore"] > 0:
            monster["hp"] = min(monster.get("max_hp", 30), monster.get("hp", 30) + parsed["hp_restore"])
            db.update_session_enemies(session["id"], monsters)
            return True, f"🧪 You threw a healing item at **{monster['name']}**! It healed for +{parsed['hp_restore']} ❤️ and looks deeply confused."

        return True, f"🎯 You used **{item_name}** on **{target_name}**!"

    # 5. Generic / Environment / Fallback
    else:
        if not in_desire_room:
            _remove_inventory_item_entry(user_id, item)
        return True, f"🎯 You used **{item_name}** on **{target_name}**!"

