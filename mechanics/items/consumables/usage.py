from __future__ import annotations

import json
import math
import zlib
from contextlib import nullcontext
from typing import Any, Dict, List, Mapping, Optional, Tuple
import db
from mechanics.system.skill_check import resolve_check

from .metadata import (
    compute_consumable_restore,
    parse_consumable_metadata,
    parse_digital_item_metadata,
    is_digital_item,
    parse_item_tier,
    is_key_item,
    is_giftable_item,
    parse_item_effect,
)


def _resolve_effective_caps(
    user_id: int,
    char: Mapping[str, Any] | None,
    session_id: Optional[int],
) -> Tuple[int, int]:
    """Return `(effective_max_hp, effective_max_mp)` including equipped gear bonuses."""
    c_dict = dict(char) if isinstance(char, Mapping) else {}
    base_hp = max(1, int(c_dict.get("max_hp") or c_dict.get("hp") or 100))
    base_mp = max(0, int(c_dict.get("max_mp") if c_dict.get("max_mp") is not None else 50))
    if not user_id or not c_dict:
        return base_hp, base_mp
    try:
        eq_map = db.call_with_supported_kwargs(
            db.get_equipment,
            user_id,
            char=c_dict,
            session_id=session_id,
        ) or {}
        eq_list = [v for v in eq_map.values() if isinstance(v, dict)]
        if eq_list:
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


def _remove_inventory_item_entry(
    user_id: int,
    item: Dict[str, Any],
    *,
    force: bool = False,
    char: Optional[Dict[str, Any]] = None,
) -> bool:
    """Removes the exact item row by ID when present, falling back to name lookup."""
    it_id = item.get("id") if isinstance(item, dict) else None
    if it_id is not None:
        try:
            if db.remove_item(user_id, int(it_id), force=force, char=char):
                return True
        except Exception:
            pass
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
    target_user_id: Optional[int] = None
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
    char = db.get_character(user_id, session_id=session_id) or {}
    player_cha = char.get("cha", 10)
    player_luk = char.get("luk", 10)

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

    # 2. Resolve Disliked Path with Charisma Check
    if is_disliked:
        check = resolve_check(player_cha, 6, player_luk)
        if not check.succeeded:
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
            _remove_inventory_item_entry(user_id, item, force=force_remove, char=char)
            return True, (
                f"💢 **Disliked Gift!** You offered {badge} **{item_name}** to **{target_name}**, but they strongly dislike {dislike_keyword or 'this kind of gift'}!\n"
                f"🎲 *CHA Check Failed ({check.chance}% chance — {check.tier_label})*\n"
                f"📉 Relationship with **{target_name}**: **{score_delta:+d} points**."
            ), score_delta
        else:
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
            _remove_inventory_item_entry(user_id, item, force=force_remove, char=char)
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
    _remove_inventory_item_entry(user_id, item, force=force_remove, char=char)

    return True, (
        f"{feedback_title}\n{reaction_text}{worn_note}\n"
        f"📈 Relationship with **{target_name}**: **+{score_delta} points**."
    ), score_delta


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
    Deducts 1 item from user's inventory and updates target vitals/status or triggers gifting.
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

        # If spellbook embeds procedural spell definition, register it immediately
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
    if target_type == "self" or target_name.lower() in ("yourself", "self", "me"):
        char = (db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(user_id)
        if not char:
            return False, "❌ Character not found."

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
                consume_item=item,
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

        # 1c. Standard Self Consumables + Hybrid Restore + Tactical Hooks + Cozy Indoor Bonus
        eff_max_hp, eff_max_mp = _resolve_effective_caps(user_id, char, eff_sid_use)
        item_tier = int(parsed.get("tier") or parse_item_tier(item))
        base_hp_restore = int(parsed["hp_restore"] or 0)
        base_mp_restore = int(parsed["mp_restore"] or 0)
        hp_restore = (
            max(base_hp_restore, compute_consumable_restore(item_tier, eff_max_hp))
            if base_hp_restore > 0
            else 0
        )
        mp_restore = (
            max(base_mp_restore, compute_consumable_restore(item_tier, eff_max_mp))
            if base_mp_restore > 0
            else 0
        )
        feedback: List[str] = []

        if eff_sid_use and (hp_restore > 0 or mp_restore > 0):
            try:
                from mechanics.system.calendar_context import resolve_session_seasonal_mechanics_context

                s_ctx_use = resolve_session_seasonal_mechanics_context(
                    eff_sid_use,
                    session,
                    user_id=user_id,
                    actor_char=char,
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

        actual_hp = min(hp_restore, max(0, eff_max_hp - int(char["hp"]))) if hp_restore > 0 else 0
        actual_mp = min(mp_restore, max(0, eff_max_mp - int(char["mp"]))) if mp_restore > 0 else 0

        db.apply_hp_mp_delta(
            user_id,
            hp_delta=actual_hp,
            mp_delta=actual_mp,
            character_id=char.get("id"),
            session_id=eff_sid_use,
            effective_max_hp=eff_max_hp,
            effective_max_mp=eff_max_mp,
        )

        clears_wet = bool(
            raw_meta_self.get("clears_wet")
            or item.get("clears_wet")
            or "clears_wet" in self_tags
            or any(kw in item_name_low for kw in ("towel", "hand-warmer", "hand warmer", "mulled wine", "onsen milk", "hearth cocoa"))
        )
        clears_thermal = bool(
            clears_wet
            or raw_meta_self.get("clears_thermal")
            or item.get("clears_thermal")
            or "clears_thermal" in self_tags
            or any(kw in item_name_low for kw in ("kakigori", "cooling mint"))
        )

        if parsed["cure_status"] or clears_wet or clears_thermal:
            status_list = db.get_status_effects(user_id, character_id=char.get("id"), session_id=eff_sid_use) or []
            cure_low = {str(c).strip().lower() for c in (parsed["cure_status"] or ())}
            cure_all = "all" in cure_low
            thermal_tokens = ("soaked", "drenched", "wet", "chilled", "overheated", "frostbitten")
            for st_entry in status_list:
                st_name = (
                    str((st_entry.get("metadata") or {}).get("raw_tag") or st_entry.get("name") or "").strip()
                    if isinstance(st_entry, dict)
                    else str(st_entry or "").strip()
                )
                if not st_name:
                    continue
                st_low = st_name.lower()
                should_remove = (
                    (parsed["cure_status"] and (cure_all or st_low in cure_low or any(c in st_low for c in cure_low)))
                    or (clears_thermal and any(tok in st_low for tok in thermal_tokens))
                )
                if should_remove:
                    db.remove_status_effect(user_id, st_name, character_id=char.get("id"), session_id=eff_sid_use)

        item_type_low = str(item.get("item_type") or "").strip().lower()
        item_cat_low = str(raw_meta_self.get("category") or item.get("category") or "").strip().lower()
        is_recovery_food_or_nurse = bool(
            item_type_low in ("food", "drink", "meal", "snack", "beverage")
            or item_cat_low in ("food", "drinks", "drink", "cafeteria", "vending", "snack", "meal", "nurse", "infirmary")
            or any(
                kw in item_name_low
                for kw in (
                    "bento", "onigiri", "sandwich", "ramen", "coffee", "latte", "tea",
                    "juice", "soda", "milk", "cocoa", "energy drink", "croissant",
                    "bread", "toast", "soup", "snack", "lunch", "painkiller", "nurse",
                )
            )
        )
        if is_recovery_food_or_nurse and char.get("id"):
            from mechanics.combat.status_effects import clear_classroom_fatigue_statuses
            cur_effs_food = db.get_status_effects(user_id, character_id=char.get("id"), session_id=eff_sid_use) or []
            food_clear = clear_classroom_fatigue_statuses(cur_effs_food, reason="food")
            if food_clear["cleared_tags"]:
                db.set_status_effects(
                    user_id,
                    food_clear["status_effects"],
                    character_id=char.get("id"),
                    session_id=eff_sid_use,
                )
                feedback.append(f"cleared {', '.join(food_clear['cleared_tags'])}")

        if clears_wet and eff_sid_use:
            try:
                from mechanics.characters.physical_state import canonical_actor_key, find_player_actor_key

                phys_st = db.get_session_physical_state(eff_sid_use)
                if isinstance(phys_st, dict) and isinstance(phys_st.get("actors"), dict):
                    actors_map = phys_st["actors"]
                    p_key = (
                        find_player_actor_key(actors_map, party=[char], session_id=eff_sid_use)
                        or canonical_actor_key(str(char.get("name") or "Player"))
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

        _remove_inventory_item_entry(user_id, item, char=char)

        if actual_hp > 0:
            feedback.append(f"+{actual_hp} ❤️")
        if actual_mp > 0:
            feedback.append(f"+{actual_mp} 💙")
        if parsed.get("buffs"):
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
                db.add_status_effect(user_id, f"[{lbl}] [{dur} turns]", character_id=char.get("id"), session_id=eff_sid_use)
        if parsed.get("tactical_kind") == "smoke_bomb":
            eva_b = int(parsed.get("vanish_eva_bonus") or 20)
            db.add_status_effect(
                user_id,
                f"Hidden in Shadows [+{eva_b} EVA] [2 turns]",
                character_id=char.get("id"),
                session_id=eff_sid_use,
            )
            if isinstance(session, dict):
                from mechanics.stealth import set_actor_combat_vanished

                set_actor_combat_vanished(session, True, user_id=user_id, also_set_hidden=True)
            feedback.append(f"+{eva_b} Vanish")
        elif parsed.get("tactical_kind") == "weapon_coating" and isinstance(parsed.get("weapon_coating"), dict):
            wc = parsed["weapon_coating"]
            c_elem = str(wc.get("element") or "fire").strip().lower()
            c_rounds = max(1, int(wc.get("rounds") or 3))
            c_pct = max(0.1, min(1.0, float(wc.get("convert_pct", 1.0) or 1.0)))
            pct_tag = f" [{int(round(c_pct * 100))}%]" if c_pct < 1.0 else ""
            existing_effs = db.get_status_effects(user_id, character_id=char.get("id"), session_id=eff_sid_use) or []
            from mechanics.combat.status_effects import is_weapon_coating_status

            for st_e in existing_effs:
                if is_weapon_coating_status(st_e):
                    st_lbl = (
                        str((st_e.get("metadata") or {}).get("raw_tag") or st_e.get("name") or "").strip()
                        if isinstance(st_e, dict)
                        else str(st_e or "").strip()
                    )
                    if st_lbl:
                        db.remove_status_effect(user_id, st_lbl, character_id=char.get("id"), session_id=eff_sid_use)
            db.add_status_effect(
                user_id,
                f"{c_elem.title()} Coating{pct_tag} [{c_rounds} turns]",
                character_id=char.get("id"),
                session_id=eff_sid_use,
            )
            feedback.append(f"{c_elem.title()} weapon coating ({c_rounds} rounds)")

        if parsed["cure_status"]:
            feedback.append(f"cleansed {', '.join(parsed['cure_status'])}")

        desc = f" ({', '.join(feedback)})" if feedback else ""
        new_char = (db.get_character_by_id(char["id"]) if char.get("id") else None) or db.get_character(user_id)
        return True, f"✨ You used **{item_name}** on yourself!{desc}\n❤️ **{new_char['hp']}/{eff_max_hp}** | 💙 **{new_char['mp']}/{eff_max_mp}**"

    # 2. Target: OTHER PLAYER (Multiplayer)
    elif target_type == "player" and target_user_id:
        actor_char = (db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(user_id)
        target_char = (db.get_character(target_user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(target_user_id)
        if not target_char:
            return False, f"❌ Player '{target_name}' not found."

        t_max_hp, t_max_mp = _resolve_effective_caps(target_user_id, target_char, eff_sid_use)
        item_tier = int(parsed.get("tier") or parse_item_tier(item))
        p_hp_req = max(int(parsed["hp_restore"]), compute_consumable_restore(item_tier, t_max_hp)) if parsed["hp_restore"] > 0 else 0
        p_mp_req = max(int(parsed["mp_restore"]), compute_consumable_restore(item_tier, t_max_mp)) if parsed["mp_restore"] > 0 else 0
        actual_hp = min(p_hp_req, max(0, t_max_hp - int(target_char["hp"]))) if p_hp_req > 0 else 0
        actual_mp = min(p_mp_req, max(0, t_max_mp - int(target_char["mp"]))) if p_mp_req > 0 else 0

        db.apply_hp_mp_delta(
            target_user_id,
            hp_delta=actual_hp,
            mp_delta=actual_mp,
            character_id=target_char.get("id"),
            session_id=eff_sid_use,
            effective_max_hp=t_max_hp,
            effective_max_mp=t_max_mp,
        )
        if parsed["cure_status"]:
            cure_low = {str(c).strip().lower() for c in parsed["cure_status"]}
            if "all" in cure_low:
                for st_entry in (db.get_status_effects(target_user_id, character_id=target_char.get("id"), session_id=eff_sid_use) or []):
                    st_name = (
                        str((st_entry.get("metadata") or {}).get("raw_tag") or st_entry.get("name") or "").strip()
                        if isinstance(st_entry, dict)
                        else str(st_entry or "").strip()
                    )
                    if st_name:
                        db.remove_status_effect(target_user_id, st_name, character_id=target_char.get("id"), session_id=eff_sid_use)
            else:
                for c in parsed["cure_status"]:
                    db.remove_status_effect(target_user_id, c, character_id=target_char.get("id"), session_id=eff_sid_use)

        feedback = []
        if actual_hp > 0:
            feedback.append(f"+{actual_hp} ❤️")
        if actual_mp > 0:
            feedback.append(f"+{actual_mp} 💙")
        if parsed.get("buffs"):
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
                db.add_status_effect(target_user_id, f"[{lbl}] [{dur} turns]", character_id=target_char.get("id"), session_id=eff_sid_use)
        if parsed["cure_status"]:
            feedback.append(f"cleansed {', '.join(parsed['cure_status'])}")

        _remove_inventory_item_entry(user_id, item, char=actor_char)
        new_target = (db.get_character_by_id(target_char["id"]) if target_char.get("id") else None) or db.get_character(target_user_id)
        desc = f" ({', '.join(feedback)})" if feedback else ""
        return True, (
            f"✨ You used **{item_name}** on **{target_char['name']}**!{desc}\n"
            f"❤️ **{new_target['hp']}/{new_target['max_hp']}** | 💙 **{new_target['mp']}/{new_target['max_mp']}**"
        )

    # 3. Target: COMPANION / NPC
    elif target_type in ("companion", "npc", "contact"):
        if mode == "gift":
            if is_giftable_item(item) or is_key_item(item) or item.get("item_type"):
                ok, gift_msg, _delta = evaluate_gift_reaction(user_id, item, target_name, session=session, target_user_id=target_user_id)
                return ok, gift_msg

        npcs = list(session.get("current_npcs") or []) if session else []
        target_low = str(target_name or "").strip().lower()
        npc_idx = next((idx for idx, n in enumerate(npcs) if isinstance(n, dict) and n.get("name", "").strip().lower() == target_low), None)
        target_npc = npcs[npc_idx] if npc_idx is not None else None

        actor_char = (db.get_character(user_id, session_id=eff_sid_use) if eff_sid_use else None) or db.get_character(user_id) or {}
        _remove_inventory_item_entry(user_id, item, char=actor_char)

        if target_npc is not None:
            item_tier = int(parsed.get("tier") or parse_item_tier(item))
            max_hp = int(target_npc.get("max_hp", 40) or 40)
            curr_hp = int(target_npc.get("hp", max_hp) if target_npc.get("hp") is not None else max_hp)
            n_hp_req = max(int(parsed["hp_restore"]), compute_consumable_restore(item_tier, max_hp)) if parsed["hp_restore"] > 0 else 0
            actual_hp = min(n_hp_req, max(0, max_hp - curr_hp)) if n_hp_req > 0 else 0
            target_npc["hp"] = min(max_hp, curr_hp + actual_hp)

            max_mp = int(target_npc.get("max_mp", 20) or 20)
            curr_mp = int(target_npc.get("mp", max_mp) if target_npc.get("mp") is not None else max_mp)
            n_mp_req = max(int(parsed["mp_restore"]), compute_consumable_restore(item_tier, max_mp)) if parsed["mp_restore"] > 0 else 0
            actual_mp = min(n_mp_req, max(0, max_mp - curr_mp)) if n_mp_req > 0 else 0
            target_npc["mp"] = min(max_mp, curr_mp + actual_mp)

            status_list = list(target_npc.get("status_effects") or [])
            cured_any = False
            if parsed["cure_status"] and status_list:
                before_len = len(status_list)
                if "all" in [str(c).lower() for c in parsed["cure_status"]]:
                    status_list = []
                else:
                    cure_low = {str(c).lower() for c in parsed["cure_status"]}
                    status_list = [s for s in status_list if str(s).lower() not in cure_low]
                cured_any = len(status_list) < before_len
            if parsed["inflict_status"]:
                for inf_s in parsed["inflict_status"]:
                    if inf_s not in status_list:
                        status_list.append(inf_s)
            if parsed.get("buffs"):
                for k in parsed["buffs"].keys():
                    tag = f"+{k.upper()}"
                    if tag not in status_list:
                        status_list.append(tag)
            target_npc["status_effects"] = status_list

            if session and session.get("id"):
                db.update_session_npcs(session["id"], npcs)
                session["current_npcs"] = npcs
                if (actual_hp > 0 or cured_any) and not parsed["inflict_status"]:
                    db.upsert_contact(
                        int(session["id"]),
                        target_npc.get("name", target_name).lower().replace(" ", "_"),
                        target_npc.get("name", target_name),
                        character_id=int(actor_char.get("id", 0) or 0),
                        delta_score=3,
                    )

            parts = []
            if actual_hp > 0:
                parts.append(f"+{actual_hp} ❤️")
            if actual_mp > 0:
                parts.append(f"+{actual_mp} 💙")
            if cured_any:
                parts.append("ailments cleansed")
            if parsed["inflict_status"]:
                parts.append(f"inflicted {', '.join(parsed['inflict_status'])}")
            desc = f" ({', '.join(parts)})" if parts else ""
            return True, f"✨ You used **{item_name}** on **{target_npc.get('name', target_name)}**!{desc}"

        return True, f"✨ You used **{item_name}** on **{target_name}**."

    # 4. Target: MONSTER / ENEMY (Combat Throwable or distraction)
    elif target_type in ("monster", "enemy") and session:
        monsters = session.get("nearby_enemies") or []
        monster = next((m for m in monsters if isinstance(m, dict) and m.get("name", "").lower() == target_name.lower()), None)
        _remove_inventory_item_entry(user_id, item)

        if monster and parsed.get("tactical_kind") == "flashbang":
            st_list = list(monster.get("status_effects") or [])
            for req_tag in ("Blinded [2 turns]", "Staggered [1 turn]"):
                req_key = req_tag.split("[", 1)[0].strip().lower()
                if not any(req_key in str(s).lower() for s in st_list):
                    st_list.append(req_tag)
            monster["status_effects"] = st_list
            if parsed["damage"] > 0:
                monster["hp"] = max(0, monster.get("hp", 30) - parsed["damage"])
            db.update_session_enemies(session["id"], monsters)
            return True, f"💥 You threw **{item_name}** at **{monster['name']}**, inflicting **Blinded** and **Staggered**!"
        elif monster and parsed["damage"] > 0:
            from mechanics.combat.formulas import apply_elemental_reaction_on_hit, is_combat_target_wet
            from mechanics.combat.status_effects import apply_status_effect

            base_throw_dmg = int(parsed["damage"])
            total_dmg = base_throw_dmg
            monster["hp"] = max(0, int(monster.get("hp", 30) or 0) - base_throw_dmg)
            throw_elem = _resolve_throwable_element(item, parsed, item_name)
            rx_res: Optional[Dict[str, Any]] = None
            rx_log: List[str] = []
            if throw_elem and int(monster.get("hp", 0) or 0) > 0:
                s_mods_t = session.get("seasonal_combat_modifiers") if isinstance(session.get("seasonal_combat_modifiers"), Mapping) else {}
                raw_wx_wet_t = bool(
                    session.get("weather_applies_wet")
                    or (s_mods_t.get("is_active") and s_mods_t.get("weather_applies_wet"))
                )
                wx_wet_t = bool(raw_wx_wet_t and is_combat_target_wet(monster, {"session": session}))
                rx_res = apply_elemental_reaction_on_hit(
                    monster,
                    throw_elem,
                    base_throw_dmg,
                    weather_applies_wet=wx_wet_t,
                    boss_telegraph_state=session.get("boss_telegraph_state") if isinstance(session.get("boss_telegraph_state"), dict) else None,
                    combat_log=rx_log,
                    source="throwable_reaction",
                )
                if rx_res and int(rx_res.get("bonus_damage", 0) or 0) > 0:
                    bonus_d = int(rx_res["bonus_damage"])
                    monster["hp"] = max(0, int(monster.get("hp", 0) or 0) - bonus_d)
                    total_dmg += bonus_d
            if int(monster.get("hp", 0) or 0) > 0 and parsed["inflict_status"] and not (rx_res and rx_res.get("skip_signature_ailment")):
                for inf_s in parsed["inflict_status"]:
                    apply_status_effect(monster, str(inf_s), source="throwable")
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
        _remove_inventory_item_entry(user_id, item)
        return True, f"🎯 You used **{item_name}** on **{target_name}**!"

