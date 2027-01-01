from __future__ import annotations
from typing import Any, Mapping, Optional, Sequence
from game_engine.prompts.turn_context import (
    TurnExecutionContext,
    resolve_target_turn,
)
import copy
import db
import json
import re
import random
import logging
import game_engine
import localization

log = logging.getLogger(__name__)


def _match_ooc_consumable_by_localized_label(lbl: str, actor_inv: Sequence[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """Match an OOC consumable from `actor_inv` using 5-locale `CONSUMABLE_VERB_KEYWORDS`."""
    raw_lbl = str(lbl or "").strip()
    if not raw_lbl or not actor_inv:
        return None
    verb_phrases: list[str] = []
    for mod in localization.LOCALES.values():
        tbl = getattr(mod, "CONSUMABLE_VERB_KEYWORDS", None)
        if not isinstance(tbl, Mapping):
            continue
        for cls in ("use", "eat_drink", "coat", "throw", "dose"):
            for w in (tbl.get(cls) or ()):
                ws = str(w).strip().lower()
                if ws and ws not in verb_phrases:
                    verb_phrases.append(ws)
    low_lbl = raw_lbl.lower()
    cand_name = ""
    for phrase in sorted(verb_phrases, key=len, reverse=True):
        is_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in phrase)
        if is_cjk:
            idx = low_lbl.find(phrase)
            if idx != -1:
                rest = raw_lbl[idx + len(phrase):].strip(" .!?,;:")
                cand_name = re.sub(r"^(?:的|一瓶|一杯|一颗|一个|一块|一些)", "", rest).strip()
                break
        else:
            m = re.match(rf"^(?:{re.escape(phrase)})\b\s+(.+?)(?:\s+(?:on|at|with|into|na|z|do|dengan|pada|ke|mit|auf)\b|$)", raw_lbl, re.IGNORECASE)
            if m:
                cand_name = re.sub(r"^(?:a|an|the|my|some)\s+", "", m.group(1).strip(), flags=re.IGNORECASE).strip()
                break
    if not cand_name:
        cand_name = raw_lbl
    cand_clean = cand_name.lower().strip()
    for inv_it in actor_inv:
        if not isinstance(inv_it, Mapping):
            continue
        inv_n = str(inv_it.get("name", "")).strip().lower()
        if inv_n and cand_clean and (cand_clean in inv_n or inv_n in cand_clean):
            return dict(inv_it) if not isinstance(inv_it, dict) else inv_it
    # Longest inventory item name contained in label (covers e.g. 'Coat blade with <Item>')
    best_it: Optional[dict[str, Any]] = None
    best_len = 0
    for inv_it in actor_inv:
        if not isinstance(inv_it, Mapping):
            continue
        inv_n = str(inv_it.get("name", "")).strip().lower()
        if not inv_n:
            continue
        is_cjk_item = any("\u4e00" <= ch <= "\u9fff" for ch in inv_n)
        if is_cjk_item:
            if inv_n in low_lbl and len(inv_n) > best_len:
                best_it = dict(inv_it) if not isinstance(inv_it, dict) else inv_it
                best_len = len(inv_n)
        elif len(inv_n) >= 3 and re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(inv_n)}(?![a-zA-Z0-9\u00C0-\u024F])", low_lbl):
            if len(inv_n) > best_len:
                best_it = dict(inv_it) if not isinstance(inv_it, dict) else inv_it
                best_len = len(inv_n)
    return best_it


def _apply_ooc_companion_updates_to_session(
    session: Any,
    companion_updates: Sequence[Mapping[str, Any]],
    *,
    session_id: int = 0,
    persist_db: bool = False,
) -> bool:
    """Apply staged OOC spell updates (HP, temp_hp ceiling, statuses/cleanses, weapon_coating) onto session['party_npcs']."""
    if not companion_updates:
        return False
    if not isinstance(session, dict):
        if persist_db and session_id:
            session = {"id": session_id, "party_npcs": db.get_session_party_npcs(session_id) or []}
        else:
            return False
    party_npcs = session.get("party_npcs")
    if not isinstance(party_npcs, list):
        if persist_db and session_id:
            party_npcs = db.get_session_party_npcs(session_id) or []
            session["party_npcs"] = party_npcs
        else:
            return False
    mutated = False
    for t_upd in companion_updates:
        if not isinstance(t_upd, Mapping):
            continue
        upd_id = t_upd.get("id")
        upd_name = str(t_upd.get("name") or "").strip().lower()
        target_comp = None
        for comp in party_npcs:
            if not isinstance(comp, dict):
                continue
            if upd_id is not None and comp.get("id") is not None and str(comp.get("id")).strip() == str(upd_id).strip():
                target_comp = comp
                break
            c_name = str(comp.get("name") or "").strip().lower()
            if upd_name and c_name == upd_name:
                target_comp = comp
                break
        if target_comp is None:
            continue

        hp_healed = int(t_upd.get("hp_healed") or 0)
        if t_upd.get("hp") is not None and (hp_healed > 0 or target_comp.get("hp") is not None):
            new_hp = int(t_upd["hp"])
            if target_comp.get("hp") != new_hp:
                target_comp["hp"] = new_hp
                mutated = True

        t_thp = int(t_upd.get("temp_hp") or 0)
        if t_thp > 0:
            old_thp = int(target_comp.get("temp_hp") or 0)
            new_thp = max(old_thp, t_thp)
            if new_thp != old_thp or target_comp.get("temp_hp") != new_thp:
                target_comp["temp_hp"] = new_thp
                mutated = True

        if "status_effects" in t_upd and isinstance(t_upd.get("status_effects"), list):
            new_sts = list(t_upd["status_effects"])
            was_str = isinstance(target_comp.get("status_effects"), str)
            if new_sts or "status_effects" in target_comp or t_upd.get("cleansed"):
                target_comp["status_effects"] = json.dumps(new_sts) if was_str else new_sts
                mutated = True
        elif t_upd.get("cleansed"):
            cleansed_low = {str(c).strip().lower() for c in (t_upd.get("cleansed") or ()) if c}
            if cleansed_low:
                from mechanics.combat.status_effects import normalize_status_effect
                raw_st = target_comp.get("status_effects")
                was_str = isinstance(raw_st, str)
                cur_list: list[Any] = []
                if was_str:
                    try:
                        parsed = json.loads(raw_st)
                        cur_list = parsed if isinstance(parsed, list) else []
                    except Exception:
                        cur_list = []
                elif isinstance(raw_st, list):
                    cur_list = list(raw_st)
                kept = [
                    e for e in cur_list
                    if normalize_status_effect(e)["name"].strip().lower() not in cleansed_low
                ]
                if len(kept) != len(cur_list):
                    target_comp["status_effects"] = json.dumps(kept) if was_str else kept
                    mutated = True

        if isinstance(t_upd.get("weapon_coating"), Mapping):
            target_comp["weapon_coating"] = dict(t_upd["weapon_coating"])
            mutated = True
        if t_upd.get("catalyst_imbue_element"):
            target_comp["catalyst_imbue_element"] = str(t_upd["catalyst_imbue_element"])
            mutated = True

    if mutated and persist_db and session_id:
        db.update_session(int(session_id), party_npcs=party_npcs)
    return mutated

def extract_scene_fields(
    data: dict,
    session: dict | None = None,
    default_narrative: str = "",
) -> tuple[list[dict], str, str, object, list]:
    """Canonical helper to extract and normalize choices, narrative, scene_title, dialogue_partner, and npcs from LLM scene/outcome dicts."""
    if not data or not isinstance(data, dict):
        data = {}

    raw_choices = (
        data.get("next_choices")
        or data.get("choices")
        or data.get("actions")
        or data.get("options")
        or data.get("suggested_actions")
        or data.get("next_actions")
        or []
    )
    normalized_choices = [
        c if isinstance(c, dict) else (c.model_dump(exclude_unset=True) if hasattr(c, "model_dump") else {"label": str(c)})
        for c in raw_choices if c
    ]

    next_narrative = str(
        data.get("next_narrative")
        or data.get("narrative")
        or data.get("outcome_narrative")
        or data.get("story")
        or data.get("scene_text")
        or data.get("description")
        or (session.get("narrative") if isinstance(session, dict) and default_narrative else "")
        or default_narrative
        or ""
    ).strip()

    scene_title = str(
        data.get("scene_title")
        or data.get("title")
        or data.get("name")
        or data.get("scene_name")
        or (session.get("scene_title") if isinstance(session, dict) else None)
        or "Hikayat"
    ).strip()

    partner_arg = (
        data.get("dialogue_partners")
        if data.get("dialogue_partners") is not None
        else data.get("dialogue_partner")
    )

    if data.get("npcs_present") is not None:
        npcs_arg = data.get("npcs_present")
    elif data.get("current_npcs") is not None:
        npcs_arg = data.get("current_npcs")
    elif isinstance(session, dict):
        npcs_arg = session.get("current_npcs", [])
    else:
        npcs_arg = []

    has_exited = bool(
        data.get("has_exited_convo")
        or (session and session.get("has_exited_convo"))
    )

    if partner_arg == "__NOOP__":
        partner_arg = None

    if has_exited:
        # Player explicitly exited the conversation: strictly clear dialogue partner
        partner_arg = None

    return normalized_choices, next_narrative, scene_title, partner_arg, npcs_arg

def get_combined_narrative(outcome: dict) -> str:
    """Canonical helper to extract and combine all narrative fields from an outcome dict."""
    if not outcome or not isinstance(outcome, dict):
        return ""
    raw_joined = (
        str(outcome.get("outcome_narrative") or "") + " " +
        str(outcome.get("next_narrative") or "") + " " +
        str(outcome.get("narrative") or "")
    ).strip()
    cleaned = re.sub(r"<ref\b[^>]*>([\s\S]*?)</ref>", r"\1", raw_joined, flags=re.IGNORECASE)
    return re.sub(r"</?ref\b[^>]*$", "", cleaned, flags=re.IGNORECASE)

def is_check_success(check_obj, default_if_none: bool = True) -> bool:
    """Canonical evaluator for stat/skill check success across all engine structures.
    Safely handles CheckResult objects, dicts, and uppercase/lowercase tier strings.
    """
    if not check_obj:
        return default_if_none
    if hasattr(check_obj, "succeeded") and check_obj.succeeded is not None:
        return bool(check_obj.succeeded)
    if hasattr(check_obj, "is_success") and check_obj.is_success is not None:
        return bool(check_obj.is_success)
    if hasattr(check_obj, "tier") and check_obj.tier is not None:
        return str(check_obj.tier).lower() in ("success", "critical_success", "crit_success", "partial_success")
    if isinstance(check_obj, dict):
        if check_obj.get("succeeded") is not None:
            return bool(check_obj["succeeded"])
        if check_obj.get("is_success") is not None:
            return bool(check_obj["is_success"])
        tier_val = check_obj.get("tier")
        if tier_val is not None:
            return str(tier_val).lower() in ("success", "critical_success", "crit_success", "partial_success")
    return default_if_none

def resolve_pre_turn_vitals_and_resources(
    session: dict,
    party: list,
    actions: list | None = None,
    persist_db: bool = True,
    outcome_resolution: Any = None,
) -> dict:
    """
    Deterministic Pre-Turn Vitals, Gold Spending, and Procedural Loot Engine.
    Executes before calling the Narrator LLM so all resource mutations are locked in Python:
      1. Deducts ActionCommand.gold_spent on successful check (or forfeited gamble wager on fail, D7).
      2. Rolls procedural loot from mechanics/items/ when ActionCommand.triggers_loot_roll succeeds.
      3. Applies bounded non-combat hazard HP loss (5% on fail, 10% on crit_fail) on failed physical checks
         in combat-capable scenarios.
      4. Supports per-actor resolution and atomic post-narration DB staging (D3)
         when persist_db=False.
    """
    from content import scenario_data
    from mechanics.combat import is_in_combat

    if not actions:
        return {"character_outcomes": [], "stage_directives": [], "loot_items_rolled": []}

    if is_in_combat(session):
        return {"character_outcomes": [], "stage_directives": [], "loot_items_rolled": []}

    party_chars: list[dict] = []
    inv_by_uid: dict[int, list[dict]] = {}
    char_by_uid: dict[int, dict] = {}
    char_by_name: dict[str, dict] = {}
    for idx, p in enumerate(party or []):
        char = p[0] if isinstance(p, (tuple, list)) else p
        if not isinstance(char, dict):
            continue
        party_chars.append(char)
        c_uid = int(char.get("user_id") or -(idx + 1))
        char_by_uid[c_uid] = char
        if char.get("name"):
            char_by_name[str(char["name"]).strip().lower()] = char
        if isinstance(p, (tuple, list)) and len(p) > 1 and isinstance(p[1], list):
            inv_by_uid[c_uid] = list(p[1])
        elif c_uid > 0:
            inv_by_uid[c_uid] = list(db.get_inventory(c_uid) or [])
        else:
            inv_by_uid[c_uid] = []

    if not party_chars:
        return {"character_outcomes": [], "stage_directives": [], "loot_items_rolled": []}

    scen_key = session.get("scenario", "fantasy") if isinstance(session, dict) else "fantasy"
    is_non_combat_scen = scenario_data.is_non_combat_scenario(scen_key)
    session_id = session.get("id") if isinstance(session, dict) else 0

    def _ensure_actor_state(c_dict: dict) -> tuple[int, dict]:
        a_uid = int(c_dict.get("user_id") or 0)
        if a_uid not in actor_states:
            actor_states[a_uid] = {
                "char": c_dict,
                "name": c_dict.get("name", "Hero"),
                "hp_delta": 0,
                "mp_delta": 0,
                "gold_delta": 0,
                "items_gained": [],
                "items_lost": [],
                "status_effects": [],
                "authorized_gold_spend": 0,
                "authorized_gold_gain": 0,
                "authorized_hazard_dmg": 0,
                "authorized_mp_penalty": 0,
                "consumable_hp_gain": 0,
                "consumable_mp_gain": 0,
                "temp_hp_delta": 0,
            }
        return a_uid, actor_states[a_uid]

    def _actor_effective_caps(c_uid: int, c_dict: Mapping[str, Any]) -> tuple[int, int]:
        from mechanics.combat.attributes import compute_actor_effective_caps

        c_inv = inv_by_uid.get(c_uid) or ()
        c_eq = [it for it in c_inv if isinstance(it, Mapping) and it.get("equipped")]
        if not c_eq and c_uid > 0 and session_id:
            c_eq_map = db.call_with_supported_kwargs(
                db.get_equipment,
                c_uid,
                char=c_dict,
                session_id=session_id,
            ) or {}
            c_eq = [v for v in c_eq_map.values() if isinstance(v, Mapping)]
        return compute_actor_effective_caps(
            c_dict,
            c_eq,
            scenario=scen_key,
            session_id=session_id or None,
        )

    def _resolve_action_actor(act_dict: dict) -> dict:
        act_char_obj = act_dict.get("char") if isinstance(act_dict.get("char"), dict) else {}
        cand_uid = act_dict.get("user_id") or act_char_obj.get("user_id")
        cand_name_actor = str(act_char_obj.get("name") or act_dict.get("character_name") or "").strip().lower()
        resolved = None
        if cand_uid is not None:
            try:
                resolved = char_by_uid.get(int(cand_uid))
            except (ValueError, TypeError):
                resolved = None
        if resolved is None and cand_name_actor:
            resolved = char_by_name.get(cand_name_actor)
        if resolved is None:
            resolved = party_chars[0]
        return resolved

    actor_states: dict[int, dict] = {}
    _ensure_actor_state(party_chars[0])

    all_items_gained: list[str] = []
    all_items_lost: list[str] = []
    gifted_items: list[dict] = []
    media_captured: list[dict] = []
    consumed_items: list[dict] = []
    staged_consumable_removals: list[dict] = []
    staged_pickpocket_penalties: list[dict] = []
    staged_item_transfers: list[dict] = []
    staged_npc_gifts: list[dict] = []
    staged_npc_item_uses: list[dict] = []
    staged_self_item_uses: list[dict] = []
    staged_share_consumables: list[dict] = []
    staged_hostile_item_failures: list[dict] = []
    staged_physical_state_dirty = False
    authorized_temp_hp_by_user: dict[int, int] = {}
    authorized_ooc_hp_by_user: dict[int, int] = {}
    staged_ooc_skill_progress: dict[int, dict] = {}
    staged_ooc_status_effects: dict[int, list] = {}
    staged_ooc_cleansed_by_user: dict[int, list[str]] = {}
    staged_ooc_companion_updates: list[dict] = []
    staged_ooc_bestiary_scans: list[dict] = []
    staged_resonance_scan_until_minute: int | None = None
    staged_nearby_enemies: list[dict] | None = None
    staged_current_npcs: list[dict] | None = None
    staged_extra_anomaly_lists: dict[str, list[dict]] = {}
    stage_directives: list[str] = []
    _consumed_pre_hazard_uids: set[int] = set()
    _oc_hz_by_user = getattr(outcome_resolution, "hazard_damage_by_user", None)
    if not isinstance(_oc_hz_by_user, Mapping) and isinstance(outcome_resolution, Mapping):
        _oc_hz_by_user = outcome_resolution.get("hazard_damage_by_user")

    from mechanics.intimacy.desire_room import is_session_in_desire_room
    from mechanics.intimacy.intimate_excitement import is_intimate_action_label
    from mechanics.items.consumables.usage import hydrate_session_npc_consumable_statuses
    from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory, IntentContext
    from mechanics.narrative.scene.outcome_resolver import compute_hazard_damage, is_physical_hazard_action
    from mechanics.phone import scenario_has_smartphone

    in_desire_room_pre = bool(
        is_session_in_desire_room(
            session if isinstance(session, dict) else None,
            session_id=int(session_id or 0) or None,
        )
    )
    if isinstance(session, dict) and session_id:
        hydrate_session_npc_consumable_statuses(session)

    for act in actions:
        if not isinstance(act, dict):
            continue

        # Resolve acting character
        acting_char = _resolve_action_actor(act)

        actor_uid, a_st = _ensure_actor_state(acting_char)
        char_name = a_st["name"]
        char_level = int(acting_char.get("level", 1) or 1)
        max_hp = max(1, int(acting_char.get("max_hp", 100) or 100))
        actor_inv = inv_by_uid.get(actor_uid)
        if actor_inv is None:
            actor_inv = list(db.get_inventory(actor_uid) or []) if actor_uid > 0 else []
            inv_by_uid[actor_uid] = actor_inv

        chk = act.get("check")
        succeeded = is_check_success(chk, default_if_none=True)
        tier = str(
            getattr(chk, "tier", None)
            or (chk.get("tier") if isinstance(chk, dict) else None)
            or ("success" if succeeded else "fail")
        ).lower()
        stat = str(act.get("stat") or "NONE").upper()
        intent = str(act.get("intent") or act.get("action_category") or "").lower()
        sub_intent_act = str(act.get("sub_intent") or "").lower()
        lbl = str(act.get("label") or act.get("action") or "")
        lbl_low = lbl.lower()

        is_social_act = (
            intent in ("dialogue", "disclosure_inquiry", "affection", "social_invite", "romantic_confession", "party_recruit", "social", "intimate")
            or stat == "CHA"
            or is_intimate_action_label(lbl)
        )

        # 0. Out-of-Combat Spell Resolution & Staged MP Cost (D3)
        ooc_spell_id = str(act.get("spell_id") or "").strip()
        if ooc_spell_id and not act.get("_ooc_spell_resolved"):
            from mechanics.magic.spells import (
                canonicalize_spell_id,
                get_actor_spell,
                get_spell,
                resolve_ooc_spell_cast,
            )

            canon_ooc_sid = canonicalize_spell_id(ooc_spell_id)
            sp_prog_ooc = db.get_skill_progress(acting_char) if isinstance(acting_char, dict) else {}
            sp_def_ooc = (
                get_actor_spell(canon_ooc_sid, sp_prog_ooc)
                or get_spell(canon_ooc_sid)
                or get_spell(ooc_spell_id)
            )
            if sp_def_ooc is None and isinstance(session, dict) and isinstance(session.get("procedural_spells"), dict):
                sp_def_ooc = session["procedural_spells"].get(canon_ooc_sid) or session["procedural_spells"].get(ooc_spell_id)

            if isinstance(sp_def_ooc, dict):
                char_copy_ooc = dict(acting_char)
                char_copy_ooc["inventory"] = [
                    it for it in actor_inv if isinstance(it, Mapping) and it.get("equipped")
                ]
                if "skill_progress" not in char_copy_ooc or char_copy_ooc.get("skill_progress") is None:
                    char_copy_ooc["skill_progress"] = dict(sp_prog_ooc)
                party_comps_ooc: list[dict] = [dict(pc) for pc in party_chars if pc is not acting_char]
                if isinstance(session, dict) and isinstance(session.get("party_npcs"), list):
                    for comp in session["party_npcs"]:
                        if isinstance(comp, dict):
                            party_comps_ooc.append(dict(comp))
                sess_arg_ooc = session if (persist_db or not isinstance(session, dict)) else dict(session)
                if isinstance(sess_arg_ooc, dict) and isinstance(session, dict) and not persist_db:
                    for _anom_k in ("nearby_enemies", "current_npcs", "scene_anomalies", "anomalies", "active_anomalies"):
                        if isinstance(session.get(_anom_k), list):
                            sess_arg_ooc[_anom_k] = [dict(e) if isinstance(e, dict) else e for e in session[_anom_k]]

                ooc_res = resolve_ooc_spell_cast(
                    session=sess_arg_ooc,
                    char=char_copy_ooc,
                    spell_def=sp_def_ooc,
                    cast_mode=str(act.get("cast_mode") or "standard"),
                    ally_target=act.get("ally_target"),
                    imbue_element=act.get("imbue_element"),
                    party_companions=party_comps_ooc,
                )
                act["_ooc_spell_resolved"] = True
                act["_ooc_spell_result"] = ooc_res
                if ooc_res.get("stage_direction"):
                    stage_directives.append(str(ooc_res["stage_direction"]))

                if not ooc_res.get("ok"):
                    act["mp_spent"] = 0
                    act["_ooc_spell_blocked"] = True
                else:
                    ooc_mp_spent = int(ooc_res.get("mp_spent") or 0)
                    ooc_mp_gained = int(ooc_res.get("mp_gained") or 0)
                    act["mp_spent"] = ooc_mp_spent
                    if not act.get("_mp_already_deducted"):
                        a_st["mp_delta"] -= ooc_mp_spent
                    a_st["mp_delta"] += ooc_mp_gained
                    if ooc_mp_gained > 0:
                        a_st["consumable_mp_gain"] += ooc_mp_gained

                    persisted_actor_mp = False
                    for t_upd in (ooc_res.get("target_updates") or []):
                        if not isinstance(t_upd, dict):
                            continue
                        if t_upd.get("is_player") or t_upd.get("user_id") in char_by_uid:
                            tgt_c = acting_char if t_upd.get("is_player") else char_by_uid.get(int(t_upd["user_id"]))
                            if isinstance(tgt_c, dict):
                                t_uid, t_st = _ensure_actor_state(tgt_c)
                                h_gain = int(t_upd.get("hp_healed") or 0)
                                if h_gain > 0:
                                    t_st["hp_delta"] += h_gain
                                    t_st["consumable_hp_gain"] += h_gain
                                    authorized_ooc_hp_by_user[t_uid] = max(authorized_ooc_hp_by_user.get(t_uid, 0), h_gain)
                                t_thp = int(t_upd.get("temp_hp") or 0)
                                if t_thp > 0:
                                    authorized_temp_hp_by_user[t_uid] = max(authorized_temp_hp_by_user.get(t_uid, 0), t_thp)
                                    t_st["temp_hp_delta"] = max(int(t_st.get("temp_hp_delta") or 0), t_thp)
                                if persist_db:
                                    _t_eff_hp, _t_eff_mp = _actor_effective_caps(t_uid, tgt_c)
                                    net_mp_d = (ooc_mp_gained - ooc_mp_spent) if t_uid == actor_uid else 0
                                    if t_uid == actor_uid:
                                        persisted_actor_mp = True
                                    db.apply_hp_mp_delta(
                                        t_uid,
                                        hp_delta=h_gain,
                                        mp_delta=net_mp_d,
                                        temp_hp_delta=t_thp,
                                        character_id=tgt_c.get("id"),
                                        session_id=session_id or None,
                                        effective_max_hp=_t_eff_hp,
                                        effective_max_mp=_t_eff_mp,
                                    )
                                    if h_gain > 0:
                                        tgt_c["hp"] = min(_t_eff_hp, int(tgt_c.get("hp") or 0) + h_gain)
                                    if t_thp > 0:
                                        tgt_c["temp_hp"] = max(int(tgt_c.get("temp_hp") or 0), t_thp)
                                    if net_mp_d != 0:
                                        tgt_c["mp"] = max(0, min(_t_eff_mp, int(tgt_c.get("mp") or 0) + net_mp_d))
                        else:
                            staged_ooc_companion_updates.append(t_upd)

                    net_actor_mp = ooc_mp_gained - ooc_mp_spent
                    if persist_db and not persisted_actor_mp and net_actor_mp != 0:
                        _, _a_eff_mp = _actor_effective_caps(actor_uid, acting_char)
                        db.apply_hp_mp_delta(
                            actor_uid,
                            mp_delta=net_actor_mp,
                            character_id=acting_char.get("id"),
                            session_id=session_id or None,
                            effective_max_mp=_a_eff_mp,
                        )
                        acting_char["mp"] = max(0, min(_a_eff_mp, int(acting_char.get("mp") or 0) + net_actor_mp))
                    if persist_db:
                        act["_mp_already_deducted"] = True

                    new_prog_ooc = ooc_res.get("skill_progress")
                    if isinstance(new_prog_ooc, dict):
                        staged_ooc_skill_progress[actor_uid] = new_prog_ooc
                        if persist_db:
                            db.set_skill_progress(
                                actor_uid,
                                new_prog_ooc,
                                char=acting_char,
                                character_id=acting_char.get("id"),
                                session_id=session_id or None,
                            )
                    if ooc_res.get("resonance_scan_until_minute") is not None:
                        staged_resonance_scan_until_minute = int(ooc_res["resonance_scan_until_minute"])
                        if persist_db and isinstance(session, dict):
                            session["resonance_scan_until_minute"] = staged_resonance_scan_until_minute
                            if session_id:
                                db.update_session(session_id, extra={"resonance_scan_until_minute": staged_resonance_scan_until_minute})
                    if ooc_res.get("scan_mode") == "immediate_reveal" and isinstance(sess_arg_ooc, dict):
                        _anom_db_upd: dict[str, Any] = {}
                        if isinstance(sess_arg_ooc.get("nearby_enemies"), list) and sess_arg_ooc["nearby_enemies"]:
                            staged_nearby_enemies = [dict(e) if isinstance(e, dict) else e for e in sess_arg_ooc["nearby_enemies"]]
                            _anom_db_upd["nearby_enemies"] = staged_nearby_enemies
                            if persist_db and isinstance(session, dict):
                                session["nearby_enemies"] = staged_nearby_enemies
                        if isinstance(sess_arg_ooc.get("current_npcs"), list) and any(
                            isinstance(n, dict) and (n.get("is_anomaly") or n.get("is_hostile") or n.get("revealed_weaknesses") or n.get("hidden_weakness_revealed"))
                            for n in sess_arg_ooc["current_npcs"]
                        ):
                            staged_current_npcs = [dict(n) if isinstance(n, dict) else n for n in sess_arg_ooc["current_npcs"]]
                            _anom_db_upd["current_npcs"] = staged_current_npcs
                            if persist_db and isinstance(session, dict):
                                session["current_npcs"] = staged_current_npcs
                        for _ek_a in ("scene_anomalies", "anomalies", "active_anomalies"):
                            if isinstance(sess_arg_ooc.get(_ek_a), list) and sess_arg_ooc[_ek_a]:
                                _copied_a = [dict(e) if isinstance(e, dict) else e for e in sess_arg_ooc[_ek_a]]
                                staged_extra_anomaly_lists[_ek_a] = _copied_a
                                _anom_db_upd.setdefault("extra", {})[_ek_a] = _copied_a
                                if persist_db and isinstance(session, dict):
                                    session[_ek_a] = _copied_a
                        ooc_res["_staged_anomaly_updates"] = dict(_anom_db_upd)
                        if persist_db and session_id and _anom_db_upd:
                            db.update_session(session_id, **_anom_db_upd)
                        if session_id and actor_uid > 0:
                            from mechanics.combat.reconcile import _is_bestiary_eligible_enemy
                            from mechanics.enemies.catalog import resolve_enemy_genre_family

                            _scan_genre = resolve_enemy_genre_family(scen_key)
                            _scan_turn = int(
                                (session.get("_target_turn") if isinstance(session, dict) else None)
                                or (session.get("turn_count") if isinstance(session, dict) else None)
                                or 0
                            )
                            _scan_seen_sp: set[str] = set()
                            for _scanned_foe in (ooc_res.get("revealed_enemies") or ()):
                                if not _is_bestiary_eligible_enemy(_scanned_foe, genre_family=_scan_genre):
                                    continue
                                _sc_sp_id = str(_scanned_foe.get("species_id") or "").strip()
                                if not _sc_sp_id or _sc_sp_id in _scan_seen_sp:
                                    continue
                                _scan_seen_sp.add(_sc_sp_id)
                                _sc_payload = {
                                    "session_id": int(session_id),
                                    "user_ids": [int(pc.get("user_id")) for pc in party_chars if isinstance(pc, dict) and pc.get("user_id")],
                                    "species_id": _sc_sp_id,
                                    "genre_family": _scan_genre,
                                    "tier_rank": max(1, int(_scanned_foe.get("tier_rank") or 1)),
                                    "discovered_weaknesses": tuple(_scanned_foe.get("revealed_weaknesses") or ()),
                                    "turn_number": _scan_turn,
                                }
                                if persist_db:
                                    db.record_bestiary_progress(
                                        _sc_payload["session_id"],
                                        _sc_payload["user_ids"],
                                        _sc_payload["species_id"],
                                        genre_family=_sc_payload["genre_family"],
                                        stage="analyzed",
                                        tier_rank=_sc_payload["tier_rank"],
                                        discovered_weaknesses=_sc_payload["discovered_weaknesses"],
                                        turn_number=_sc_payload["turn_number"],
                                        increment_sighted=False,
                                    )
                                else:
                                    staged_ooc_bestiary_scans.append(_sc_payload)
                    cleansed_map_ooc = ooc_res.get("cleansed_by_target") or {}
                    if isinstance(cleansed_map_ooc, dict) and cleansed_map_ooc.get(char_name):
                        staged_ooc_cleansed_by_user[actor_uid] = [
                            str(c).strip().lower() for c in cleansed_map_ooc[char_name] if c
                        ]
                    raw_new_st_ooc = ooc_res.get("actor_status_effects")
                    if raw_new_st_ooc is None:
                        raw_new_st_ooc = char_copy_ooc.get("status_effects")
                    if raw_new_st_ooc != acting_char.get("status_effects") or ooc_res.get("imbue_element"):
                        if isinstance(raw_new_st_ooc, str):
                            try:
                                parsed_new_st = json.loads(raw_new_st_ooc)
                                list_new_st = parsed_new_st if isinstance(parsed_new_st, list) else []
                            except Exception:
                                list_new_st = []
                        elif isinstance(raw_new_st_ooc, list):
                            list_new_st = list(raw_new_st_ooc)
                        else:
                            list_new_st = []
                        staged_ooc_status_effects[actor_uid] = list_new_st
                        if persist_db:
                            db.set_status_effects(actor_uid, list_new_st, session_id=session_id or None, character_id=acting_char.get("id"))
                            acting_char["status_effects"] = json.dumps(list_new_st) if isinstance(acting_char.get("status_effects"), str) else list(list_new_st)
                            if ooc_res.get("imbue_element") and isinstance(char_copy_ooc.get("weapon_coating"), dict):
                                acting_char["weapon_coating"] = dict(char_copy_ooc["weapon_coating"])
                    if persist_db and ooc_res.get("target_updates"):
                        comp_upds = [
                            u for u in ooc_res["target_updates"]
                            if isinstance(u, dict) and not (u.get("is_player") or u.get("user_id") in char_by_uid)
                        ]
                        if comp_upds:
                            _apply_ooc_companion_updates_to_session(
                                session,
                                comp_upds,
                                session_id=session_id,
                                persist_db=True,
                            )
        else:
            act_mp_spent = int(act.get("mp_spent") or 0)
            if act_mp_spent > 0 and not act.get("_mp_already_deducted"):
                a_st["mp_delta"] -= act_mp_spent

        # 1. Gold Spending & Gamble Wager Rule (D7, D3)
        raw_gold_spent = int(act.get("gold_spent") or 0)
        is_gamble = sub_intent_act == "gamble" or intent == "gamble"
        if raw_gold_spent > 0:
            if succeeded or is_gamble:
                if "gold" in acting_char:
                    avail_gold = max(0, int(acting_char.get("gold", 0) or 0) - a_st["authorized_gold_spend"])
                    actual_spend = min(avail_gold, raw_gold_spent)
                else:
                    actual_spend = raw_gold_spent
                if actual_spend > 0:
                    if not act.get("_gold_already_deducted"):
                        a_st["gold_delta"] -= actual_spend
                        a_st["authorized_gold_spend"] += actual_spend
                        if persist_db:
                            act["_gold_already_deducted"] = True
                    if is_gamble and not succeeded:
                        stage_directives.append(
                            f"[STAGE DIRECTION — GAMBLE LOST]: {char_name} lost the wager and forfeited {actual_spend} Gold."
                        )
                    else:
                        stage_directives.append(
                            f"[STAGE DIRECTION — GOLD TRANSACTION]: {char_name} spent {actual_spend} Gold."
                        )
            else:
                act["_gold_spend_blocked_on_fail"] = True
                stage_directives.append(
                    f"[STAGE DIRECTION — TRANSACTION FAILED]: {char_name}'s attempt failed; 0 Gold was spent."
                )
        if act.get("_gold_shortfall_note"):
            stage_directives.append(str(act["_gold_shortfall_note"]))

        # 2. Procedural Loot Roll OR Scene Prop / Floor Drop / Foraging Pickup
        if bool(act.get("triggers_loot_roll")) and succeeded and not is_social_act:
            confiscate_loot_roll = False
            try:
                if scenario_data.is_anomalous_incursions_scenario(scen_key):
                    from mechanics.narrative.quests.bounty import should_confiscate_anomalous_combat_loot
                    confiscate_loot_roll = should_confiscate_anomalous_combat_loot(
                        int(session_id or 0),
                        session=session,
                        user_id=actor_uid,
                    )
            except Exception:
                confiscate_loot_roll = False
            if confiscate_loot_roll:
                stage_directives.append(
                    f"[STAGE DIRECTION — TAXPAYER MANDATE]: {char_name} tags all anomalous residue and evidence for Public Agency HQ confiscation (0 personal loot)."
                )
            else:
                try:
                    from mechanics.items.consumables.generators import generate_random_consumable
                    rolled_item = generate_random_consumable(scenario=scen_key, party_level=char_level, context="explore")
                    item_str = rolled_item.get("formatted_string") or rolled_item.get("name")
                    item_display = rolled_item.get("name") or "Supply Cache"
                    if item_str:
                        a_st["items_gained"].append(item_str)
                        all_items_gained.append(item_str)
                        stage_directives.append(
                            f"[STAGE DIRECTION — LOOT DISCOVERED]: {char_name}'s search succeeded and uncovered '{item_display}'. "
                            f"Narrate finding '{item_display}' in `outcome_narrative`."
                        )
                except Exception:
                    pass
        elif succeeded and intent != "anomalous_site_action" and not is_social_act and (
            sub_intent_act == "pickup_item"
            or any(kw in lbl_low for kw in ("pick up", "take the", "grab the", "collect the", "gather ", "forage ", "harvest "))
        ):
            phys_st = (session.get("physical_state") if isinstance(session, dict) else None) or (
                db.get_session_physical_state(session_id) if session_id else None
            ) or {}
            props_map = phys_st.get("props") if isinstance(phys_st, dict) else {}
            dropped_list = phys_st.get("dropped_items") if isinstance(phys_st, dict) else []
            pickup_cand_raw = str(act.get("pickup_item_name") or "").strip()
            pickup_cand_low = re.sub(r"\s*\[(?:GEAR|ITEM|CONSUMABLE|SPELLBOOK|DIGITAL)_JSON:.*$", "", pickup_cand_raw, flags=re.IGNORECASE).strip().lower()
            matched_prop = None
            matched_display = None
            if isinstance(props_map, dict):
                for pk in list(props_map.keys()):
                    pk_low = str(pk or "").strip().lower()
                    if pk and ((pickup_cand_low and pk_low == pickup_cand_low) or pk_low in lbl_low):
                        matched_prop = pk
                        matched_display = pk
                        props_map.pop(pk, None)
                        break
            if not matched_prop and isinstance(dropped_list, list):
                for di in list(dropped_list):
                    di_str = str(di or "").strip()
                    if not di_str:
                        continue
                    clean_di = re.sub(r"\s*\[(?:GEAR|ITEM|CONSUMABLE|SPELLBOOK|DIGITAL)_JSON:.*$", "", di_str, flags=re.IGNORECASE).strip()
                    if (
                        (pickup_cand_raw and di_str.lower() == pickup_cand_raw.lower())
                        or (pickup_cand_low and clean_di.lower() == pickup_cand_low)
                        or (clean_di and clean_di.lower() in lbl_low)
                        or di_str.lower() in lbl_low
                    ):
                        matched_prop = di_str
                        matched_display = clean_di or di_str
                        dropped_list.remove(di)
                        break
            if matched_prop and matched_prop not in a_st["items_gained"]:
                a_st["items_gained"].append(matched_prop)
                all_items_gained.append(matched_prop)
                if isinstance(session, dict) and isinstance(phys_st, dict):
                    session["physical_state"] = phys_st
                    if persist_db and session_id:
                        try:
                            db.update_session_physical_state(session_id, phys_st)
                        except Exception:
                            pass
                    else:
                        staged_physical_state_dirty = True
                stage_directives.append(
                    f"[STAGE DIRECTION — ITEM ACQUIRED]: {char_name} picked up '{matched_display or matched_prop}'. Narrate acquiring it."
                )
            elif any(kw in lbl_low for kw in ("forage ", "harvest ")) and not a_st["items_gained"]:
                try:
                    from mechanics.items.consumables.generators import generate_random_consumable
                    rolled_item = generate_random_consumable(scenario=scen_key, party_level=char_level, context="explore")
                    item_display = rolled_item.get("name") or "Foraged Supplies"
                    if item_display:
                        a_st["items_gained"].append(item_display)
                        all_items_gained.append(item_display)
                        stage_directives.append(
                            f"[STAGE DIRECTION — FORAGING SUCCESS]: {char_name} foraged '{item_display}'. Narrate gathering it."
                        )
                except Exception:
                    pass

        # 3. Pre-Turn Gift Offer Validation & Media Capture
        if succeeded and lbl:
            try:
                present_npc_names = [
                    (n.get("name") if isinstance(n, dict) else str(n))
                    for n in (session.get("current_npcs") or [])
                    if n
                ] if isinstance(session, dict) else []
                ictx = IntentContext(
                    current_zone=session.get("current_location", "") if isinstance(session, dict) else "",
                    present_npcs=present_npc_names,
                    scenario=scen_key,
                )
                parsed_intent = classify_action_intent(lbl, context=ictx)
                is_explicit_gift = bool(intent == "gift_offer" or sub_intent_act == "gift_offer")
                if (is_explicit_gift or parsed_intent.category == IntentCategory.GIFT_OFFER) and actor_inv:
                    matched_gift_it = None
                    req_gift_id = act.get("item_id")
                    if req_gift_id is not None:
                        try:
                            g_iid = int(req_gift_id)
                            matched_gift_it = next((inv_it for inv_it in actor_inv if isinstance(inv_it, dict) and int(inv_it.get("id") or 0) == g_iid), None)
                        except (TypeError, ValueError):
                            matched_gift_it = None
                    if matched_gift_it is None:
                        gift_cand = (act.get("item_name") or parsed_intent.sub_target or parsed_intent.metadata.get("item_name", "") or "").strip()
                        if gift_cand and gift_cand.lower() not in ("gift", "present"):
                            for inv_it in actor_inv:
                                it_name_c = str(inv_it.get("name", "")).strip()
                                if it_name_c and (gift_cand.lower() in it_name_c.lower() or it_name_c.lower() in gift_cand.lower()):
                                    matched_gift_it = inv_it
                                    break
                    if matched_gift_it is not None:
                        it_name = str(matched_gift_it.get("name", "")).strip()
                        eff_gift_ttype = str(act.get("target_type") or "").strip().lower()
                        eff_gift_uid = act.get("target_user_id")
                        target_recipient = (
                            act.get("target_name")
                            or act.get("target_npc")
                            or parsed_intent.target_entity
                            or (session.get("dialogue_partner") if isinstance(session, dict) else None)
                            or "NPC"
                        )
                        try:
                            actor_inv.remove(matched_gift_it)
                        except ValueError:
                            pass
                        if it_name:
                            a_st["items_lost"].append(it_name)
                            all_items_lost.append(it_name)
                        if eff_gift_ttype == "player" and eff_gift_uid is not None:
                            persisted_xfer = False
                            if persist_db and matched_gift_it.get("id") is not None:
                                ok_x, _msg_x, _ = db.transfer_item_between_users(actor_uid, int(eff_gift_uid), int(matched_gift_it["id"]), allow_quest_locked=True)
                                persisted_xfer = bool(ok_x)
                            staged_item_transfers.append({
                                "from_user_id": actor_uid,
                                "to_user_id": int(eff_gift_uid),
                                "item_id": matched_gift_it.get("id"),
                                "item_name": it_name,
                                "target_name": target_recipient,
                                "_persisted_in_db": persisted_xfer,
                            })
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM TRANSFERRED]: {char_name} handed '{it_name}' intact to party member {target_recipient} (item ownership transferred, NOT consumed). Narrate {target_recipient} receiving '{it_name}'."
                            )
                        else:
                            persisted_gift = False
                            gift_reaction_note = ""
                            if persist_db:
                                from mechanics.items.consumables import evaluate_gift_reaction
                                ok_g, g_msg, _ = evaluate_gift_reaction(actor_uid, matched_gift_it, str(target_recipient), session=session)
                                persisted_gift = bool(ok_g)
                                gift_reaction_note = str(g_msg or "")
                            gifted_items.append({
                                "user_id": actor_uid,
                                "npc_name": str(target_recipient),
                                "item_name": it_name,
                                "item_id": matched_gift_it.get("id"),
                                "_persisted_in_db": persisted_gift,
                            })
                            staged_npc_gifts.append({
                                "user_id": actor_uid,
                                "item": dict(matched_gift_it),
                                "target_name": str(target_recipient),
                                "_persisted_in_db": persisted_gift,
                            })
                            note_suffix = f" Outcome: {gift_reaction_note.replace('**', '')}" if gift_reaction_note else ""
                            stage_directives.append(
                                f"[STAGE DIRECTION — GIFT PRESENTED]: {char_name} gave '{it_name}' from their inventory to {target_recipient} without activating consumable effects.{note_suffix} Narrate {target_recipient} receiving and reacting to '{it_name}'."
                            )
                elif parsed_intent.category == IntentCategory.MEDIA_CAPTURE and scenario_has_smartphone(scen_key):
                    media_type = parsed_intent.metadata.get("media_type", "photo")
                    subject = (
                        parsed_intent.target_entity
                        or act.get("target_npc")
                        or (session.get("dialogue_partner") if isinstance(session, dict) else None)
                        or "Scene"
                    )
                    media_captured.append({
                        "user_id": actor_uid,
                        "media_type": media_type,
                        "subject": subject,
                        "location": session.get("current_location", "Local Area") if isinstance(session, dict) else "Local Area",
                    })
                    stage_directives.append(
                        f"[STAGE DIRECTION — MEDIA CAPTURED]: {char_name} captured a {media_type} of {subject} on their smartphone (saved to Photo Vault). Narrate taking the {media_type}."
                    )
            except Exception:
                pass

        # 4. Non-Combat Physical Hazard Damage on Pyrrhic / Failed Physical Checks
        tier_norm = tier.strip().replace("-", "_").replace(" ", "_")
        if (
            tier_norm in (
                "partial_success",
                "pyrrhic_success",
                "mixed_success",
                "fail",
                "failure",
                "crit_fail",
                "critical_failure",
                "critical_fail",
            )
            and is_physical_hazard_action(
                stat,
                lbl,
                is_combat_capable=not is_non_combat_scen,
                is_social_or_non_physical=is_social_act,
                intent=intent,
            )
        ):
            raw_req = act.get("requirement")
            if raw_req is None and chk is not None:
                raw_req = getattr(chk, "requirement", None) if not isinstance(chk, dict) else chk.get("requirement")
            try:
                req_val = max(1, int(raw_req)) if raw_req is not None else 10
            except (TypeError, ValueError):
                req_val = 10
            raw_cur_hp = acting_char.get("hp")
            try:
                cur_hp_val = int(raw_cur_hp) if raw_cur_hp is not None else None
            except (TypeError, ValueError):
                cur_hp_val = None
            if (
                isinstance(_oc_hz_by_user, Mapping)
                and actor_uid in _oc_hz_by_user
                and int(_oc_hz_by_user.get(actor_uid) or 0) > 0
            ):
                if actor_uid in _consumed_pre_hazard_uids:
                    dmg = 0
                else:
                    dmg = int(_oc_hz_by_user[actor_uid])
                    _consumed_pre_hazard_uids.add(actor_uid)
            else:
                _hz_eff_hp, _ = _actor_effective_caps(actor_uid, acting_char)
                _hz_res_pct = 0.0
                try:
                    from mechanics.combat.attributes import calculate_combat_attributes as _calc_hz_attrs

                    _hz_eq = [it for it in (actor_inv or ()) if isinstance(it, Mapping) and it.get("equipped")]
                    _hz_attrs = _calc_hz_attrs(acting_char, _hz_eq, scenario=scen_key, allow_non_combat=True, session_id=session_id or None)
                    _hz_res_pct = max(0.0, min(0.75, float(_hz_attrs.get("hazard_res", 0) or 0) / 100.0))
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _hz_res_pct = 0.0
                dmg = compute_hazard_damage(
                    req_val,
                    tier_norm,
                    _hz_eff_hp,
                    current_hp=cur_hp_val,
                    is_combat_capable=not is_non_combat_scen,
                    is_social_or_non_physical=is_social_act,
                    hazard_res_pct=_hz_res_pct,
                )
            if dmg > 0:
                a_st["hp_delta"] -= dmg
                a_st["authorized_hazard_dmg"] -= dmg
                if tier_norm in ("partial_success", "pyrrhic_success", "mixed_success"):
                    severity = "minor scrape"
                elif "crit" in tier_norm:
                    severity = "severe trauma"
                else:
                    severity = "sharp injury"
                stage_directives.append(
                    f"[STAGE DIRECTION — HAZARD CONSEQUENCE]: {char_name} suffered a {severity} during the {stat} attempt. "
                    f"Narrate the physical impact qualitatively without citing any numbers or points."
                )

        # 5. Deterministic Consumable Usage & Share Flow (D3 Atomic Staging when persist_db=False)
        is_share_act = bool(intent == "share_consumable" or sub_intent_act == "share_consumable")
        is_consumable_act = (
            not is_share_act
            and intent not in ("gift_offer",)
            and sub_intent_act not in ("gift_offer",)
            and (
                stat == "ITEM"
                or intent in ("use_item", "consumable")
                or sub_intent_act in ("use_item", "consumable", "covert_dose", "persuade_consume", "force_consume")
                or any(kw in lbl_low for kw in ("drink potion", "use potion", "consume potion", "take potion", "drink mana", "use healing", "drink elixir"))
            )
        )
        if is_share_act and actor_inv:
            from mechanics.items.consumables import can_share_consumable
            from mechanics.items.consumables.usage import share_consumable_with_target

            matched_share = None
            req_sh_iid = act.get("item_id") or ((act.get("item") or {}).get("id") if isinstance(act.get("item"), dict) else None)
            if req_sh_iid is not None:
                try:
                    sh_iid = int(req_sh_iid)
                    matched_share = next((inv_it for inv_it in actor_inv if isinstance(inv_it, dict) and int(inv_it.get("id") or 0) == sh_iid), None)
                except (TypeError, ValueError):
                    matched_share = None
            if matched_share is None:
                sh_cand = str((act.get("item") or {}).get("name") or act.get("item_name") or "").strip().lower()
                if sh_cand:
                    matched_share = next(
                        (inv_it for inv_it in actor_inv if isinstance(inv_it, dict) and (sh_cand in str(inv_it.get("name") or "").lower() or str(inv_it.get("name") or "").lower() in sh_cand)),
                        None,
                    )
            if matched_share and can_share_consumable(matched_share):
                sh_ttype = str(act.get("target_type") or "").strip().lower() or (
                    "player" if act.get("target_user_id") else "npc"
                )
                sh_tname = str(
                    act.get("target_name")
                    or act.get("target_npc")
                    or (session.get("dialogue_partner") if isinstance(session, dict) else "")
                    or "Companion"
                ).strip()
                sh_tuid = act.get("target_user_id")
                sh_id = matched_share.get("id")
                if persist_db:
                    pre_sh_hp = int(acting_char.get("hp", 0) or 0)
                    pre_sh_mp = int(acting_char.get("mp", 0) or 0)
                    ok_sh, _msg_sh, sh_info = share_consumable_with_target(
                        actor_uid,
                        matched_share,
                        sh_ttype,
                        sh_tname,
                        session=session,
                        target_user_id=int(sh_tuid) if sh_tuid is not None else None,
                    )
                    p_hp_applied = max(0, int((sh_info or {}).get("player_actual_hp") or 0))
                    p_mp_applied = max(0, int((sh_info or {}).get("player_actual_mp") or 0))
                    if ok_sh:
                        if not in_desire_room_pre:
                            try:
                                actor_inv.remove(matched_share)
                            except ValueError:
                                pass
                            a_st["items_lost"].append(matched_share["name"])
                            all_items_lost.append(matched_share["name"])
                        fresh_sh_actor = (
                            db.get_character_by_id(acting_char["id"])
                            if acting_char.get("id")
                            else db.get_character(actor_uid, session_id=session_id or None)
                        )
                        if isinstance(fresh_sh_actor, dict):
                            p_hp_applied = max(p_hp_applied, int(fresh_sh_actor.get("hp", pre_sh_hp) or 0) - pre_sh_hp)
                            p_mp_applied = max(p_mp_applied, int(fresh_sh_actor.get("mp", pre_sh_mp) or 0) - pre_sh_mp)
                            for _fk in ("hp", "mp", "temp_hp", "status_effects"):
                                if _fk in fresh_sh_actor:
                                    acting_char[_fk] = fresh_sh_actor[_fk]
                        a_st["consumable_hp_gain"] += p_hp_applied
                        a_st["consumable_mp_gain"] += p_mp_applied
                        consumed_items.append({
                            "user_id": actor_uid,
                            "actor_user_id": actor_uid,
                            "item_id": sh_id,
                            "item_name": matched_share["name"],
                            "hp_restore": p_hp_applied,
                            "mp_restore": p_mp_applied,
                            "_persisted_in_db": True,
                        })
                        if sh_info.get("stage_direction"):
                            stage_directives.append(str(sh_info["stage_direction"]))
                else:
                    if not in_desire_room_pre:
                        try:
                            actor_inv.remove(matched_share)
                        except ValueError:
                            pass
                        a_st["items_lost"].append(matched_share["name"])
                        all_items_lost.append(matched_share["name"])
                    consumed_items.append({
                        "user_id": actor_uid,
                        "actor_user_id": actor_uid,
                        "item_id": sh_id,
                        "item_name": matched_share["name"],
                        "hp_restore": 0,
                        "mp_restore": 0,
                        "_persisted_in_db": True,
                    })
                    staged_share_consumables.append({
                        "user_id": actor_uid,
                        "item": dict(matched_share),
                        "target_type": sh_ttype,
                        "target_name": sh_tname,
                        "target_user_id": int(sh_tuid) if sh_tuid is not None else None,
                    })
                    stage_directives.append(
                        f"[STAGE DIRECTION — SHARED CONSUMABLE]: {char_name} offered to share {matched_share['name']} with {sh_tname}. Narrate the moment naturally according to {sh_tname}'s disposition and preferences."
                    )
        elif is_consumable_act and actor_inv:
            matched_item = None
            req_use_iid = act.get("item_id") or ((act.get("item") or {}).get("id") if isinstance(act.get("item"), dict) else None)
            if req_use_iid is not None:
                try:
                    u_iid = int(req_use_iid)
                    matched_item = next((inv_it for inv_it in actor_inv if isinstance(inv_it, dict) and int(inv_it.get("id") or 0) == u_iid), None)
                except (TypeError, ValueError):
                    matched_item = None
            cand_name = (
                (act.get("item") or {}).get("name")
                or act.get("item_name")
                or ""
            )
            if matched_item is None and not cand_name:
                matched_item = _match_ooc_consumable_by_localized_label(lbl, actor_inv)

            if matched_item is None and cand_name:
                cand_clean = cand_name.lower().strip()
                for inv_it in actor_inv:
                    inv_n = str(inv_it.get("name", "")).strip().lower()
                    if cand_clean and (cand_clean in inv_n or inv_n in cand_clean):
                        matched_item = inv_it
                        break

            if matched_item:
                from mechanics.items.consumables import (
                    apply_item_to_target,
                    classify_consumable_usage_mode,
                    is_hostile_or_covert_consumable,
                    normalize_consumable_metadata,
                    parse_consumable_metadata,
                    parse_item_effect,
                )
                use_ttype = str(act.get("target_type") or "").strip().lower()
                use_tname = str(act.get("target_name") or act.get("target_character") or act.get("target_npc") or "").strip()
                if not use_ttype:
                    use_ttype = "player" if (act.get("target_user_id") or (use_tname and use_tname.lower() in char_by_name)) else "self"

                norm_item_meta = normalize_consumable_metadata(parse_consumable_metadata(matched_item), matched_item)
                arch_id_act = str(norm_item_meta.get("archetype_id") or "").strip().lower()
                narr_eff_act = str(norm_item_meta.get("narrative_effect") or "").strip().lower()

                if use_ttype in ("npc", "contact", "companion"):
                    eff_npc_name = use_tname or str(session.get("dialogue_partner") if isinstance(session, dict) else "") or "NPC"
                    is_hostile_use = (
                        sub_intent_act in ("covert_dose", "persuade_consume", "force_consume")
                        or is_hostile_or_covert_consumable(matched_item)
                    )
                    it_id = matched_item.get("id")
                    if not in_desire_room_pre:
                        try:
                            actor_inv.remove(matched_item)
                        except ValueError:
                            pass
                        a_st["items_lost"].append(matched_item["name"])
                        all_items_lost.append(matched_item["name"])

                    if is_hostile_use and not succeeded:
                        persisted_fail_rem = False
                        if persist_db and not in_desire_room_pre:
                            if it_id:
                                persisted_fail_rem = bool(db.remove_item(actor_uid, int(it_id)))
                            else:
                                persisted_fail_rem = bool(db.remove_item_by_name(actor_uid, matched_item["name"]))
                            if session_id and eff_npc_name:
                                try:
                                    db.update_relationship_score(session_id, eff_npc_name, delta_score=-15)
                                except Exception:
                                    pass
                        elif persist_db and in_desire_room_pre and session_id and eff_npc_name:
                            try:
                                db.update_relationship_score(session_id, eff_npc_name, delta_score=-15)
                            except Exception:
                                pass
                        consumed_items.append({
                            "user_id": actor_uid,
                            "actor_user_id": actor_uid,
                            "item_id": it_id,
                            "item_name": matched_item["name"],
                            "hp_restore": 0,
                            "mp_restore": 0,
                            "_persisted_in_db": persisted_fail_rem or in_desire_room_pre,
                        })
                        if not persist_db and not in_desire_room_pre:
                            staged_consumable_removals.append({
                                "user_id": actor_uid,
                                "item_id": it_id,
                                "item_name": matched_item["name"],
                            })
                        staged_hostile_item_failures.append({
                            "user_id": actor_uid,
                            "item_name": matched_item["name"],
                            "npc_name": eff_npc_name,
                            "delta_score": -15,
                            "alert_spike": 35,
                            "_persisted_in_db": bool(persist_db),
                        })
                        stage_directives.append(
                            f"[STAGE DIRECTION — COVERT/HOSTILE ITEM FAILED]: {eff_npc_name} caught or resisted {char_name}'s attempt to use '{matched_item['name']}'. The item was wasted. Narrate {eff_npc_name} reacting sharply."
                        )
                    else:
                        persisted_npc_use = False
                        if persist_db:
                            ok_u, _ = apply_item_to_target(
                                actor_uid,
                                matched_item,
                                use_ttype,
                                eff_npc_name,
                                session=session,
                                mode="use",
                            )
                            persisted_npc_use = bool(ok_u)
                        consumed_items.append({
                            "user_id": actor_uid,
                            "actor_user_id": actor_uid,
                            "item_id": it_id,
                            "item_name": matched_item["name"],
                            "hp_restore": 0,
                            "mp_restore": 0,
                            "_persisted_in_db": persisted_npc_use or in_desire_room_pre,
                        })
                        if not persist_db:
                            staged_npc_item_uses.append({
                                "user_id": actor_uid,
                                "item": dict(matched_item),
                                "target_type": use_ttype,
                                "target_name": eff_npc_name,
                                "_persisted_in_db": False,
                            })
                        if arch_id_act == "aphrodisiac_elixir" or narr_eff_act == "aphrodisiac_elixir":
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM EFFECT APPLIED]: {matched_item['name']} took effect on {eff_npc_name}, leaving them flushed and visibly aroused. Narrate {eff_npc_name}'s sensory reaction."
                            )
                        elif arch_id_act == "sleeping_draught" or narr_eff_act == "sleeping_draught":
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM EFFECT APPLIED]: {matched_item['name']} took effect on {eff_npc_name}, leaving them heavy-lidded and drowsy. Narrate {eff_npc_name}'s sluggish response."
                            )
                        elif arch_id_act == "truth_serum" or narr_eff_act == "truth_serum":
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM EFFECT APPLIED]: {matched_item['name']} took effect on {eff_npc_name}, leaving them unusually candid and relaxed. Narrate {eff_npc_name} opening up."
                            )
                        elif arch_id_act == "covert_toxin" or narr_eff_act == "covert_toxin":
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM EFFECT APPLIED]: {matched_item['name']} took effect on {eff_npc_name}, leaving them pale and visibly weakened. Narrate the subtle onset."
                            )
                        elif is_hostile_use:
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM EFFECT APPLIED]: {char_name} succeeded in administering '{matched_item['name']}' to {eff_npc_name}. Narrate the item taking effect cleanly."
                            )
                        else:
                            stage_directives.append(
                                f"[STAGE DIRECTION — ITEM ADMINISTERED]: {char_name} used '{matched_item['name']}' on {eff_npc_name}. Narrate {char_name} administering '{matched_item['name']}' and {eff_npc_name}'s response."
                            )
                else:
                    target_char = acting_char
                    recip_uid = actor_uid
                    target_uid_spec = act.get("target_user_id")
                    target_name_spec = use_tname.lower()
                    if target_uid_spec:
                        for pc in party_chars:
                            if pc.get("user_id") == target_uid_spec:
                                target_char = pc
                                recip_uid = int(target_uid_spec)
                                break
                    elif target_name_spec:
                        for pc in party_chars:
                            if str(pc.get("name", "")).strip().lower() == target_name_spec:
                                target_char = pc
                                recip_uid = int(pc.get("user_id") or actor_uid)
                                break

                    _, recip_st = _ensure_actor_state(target_char)
                    recip_hp = int(target_char.get("hp", 0) or 0) + recip_st["consumable_hp_gain"]
                    recip_mp = int(target_char.get("mp", 0) or 0) + recip_st["consumable_mp_gain"]
                    recip_max_hp, recip_max_mp = _actor_effective_caps(recip_uid, target_char)

                    parsed_eff = parse_item_effect(matched_item) if isinstance(matched_item, dict) else {}
                    hp_rest = int(parsed_eff.get("hp_restore", 0) or 0)
                    mp_rest = int(parsed_eff.get("mp_restore", 0) or 0)
                    u_mode = classify_consumable_usage_mode(matched_item)

                    is_hp_full = recip_hp >= recip_max_hp
                    is_mp_full = recip_mp >= recip_max_mp
                    has_extra_mech = bool(
                        parsed_eff.get("cure_status")
                        or parsed_eff.get("buffs")
                        or parsed_eff.get("buff_slot")
                        or parsed_eff.get("tactical_kind")
                        or norm_item_meta.get("thermal_effect")
                    )

                    wasted = False
                    if u_mode == "mechanical" and not has_extra_mech:
                        if hp_rest > 0 and mp_rest == 0 and is_hp_full:
                            wasted = True
                        elif mp_rest > 0 and hp_rest == 0 and is_mp_full:
                            wasted = True
                        elif hp_rest > 0 and mp_rest > 0 and is_hp_full and is_mp_full:
                            wasted = True

                    if wasted:
                        stage_directives.append(
                            f"[STAGE DIRECTION — ITEM UNUSED]: {char_name} reached for '{matched_item['name']}', but {target_char.get('name', 'their')} vitals are already full. Item was not consumed."
                        )
                    else:
                        it_id = matched_item.get("id")
                        if not in_desire_room_pre:
                            try:
                                actor_inv.remove(matched_item)
                            except ValueError:
                                pass
                            a_st["items_lost"].append(matched_item["name"])
                            all_items_lost.append(matched_item["name"])
                        consumed_items.append({
                            "user_id": recip_uid,
                            "actor_user_id": actor_uid,
                            "item_id": it_id,
                            "item_name": matched_item["name"],
                            "hp_restore": 0,
                            "mp_restore": 0,
                            "_persisted_in_db": True,
                        })
                        eff_self_ttype = "player" if recip_uid != actor_uid else "self"
                        eff_self_tname = str(target_char.get("name") or "self") if recip_uid != actor_uid else "self"
                        if persist_db:
                            pre_use_hp = int(target_char.get("hp", 0) or 0)
                            pre_use_mp = int(target_char.get("mp", 0) or 0)
                            apply_item_to_target(
                                actor_uid,
                                matched_item,
                                eff_self_ttype,
                                eff_self_tname,
                                session=session,
                                target_user_id=recip_uid if recip_uid != actor_uid else None,
                                mode="use",
                            )
                            fresh_t = (
                                db.get_character_by_id(target_char["id"])
                                if target_char.get("id")
                                else db.get_character(recip_uid, session_id=session_id or None)
                            )
                            if isinstance(fresh_t, dict):
                                ap_use_hp = max(0, int(fresh_t.get("hp", pre_use_hp) or 0) - pre_use_hp)
                                ap_use_mp = max(0, int(fresh_t.get("mp", pre_use_mp) or 0) - pre_use_mp)
                                recip_st["consumable_hp_gain"] += ap_use_hp
                                recip_st["consumable_mp_gain"] += ap_use_mp
                                if consumed_items and int(consumed_items[-1].get("user_id") or 0) == int(recip_uid):
                                    consumed_items[-1]["hp_restore"] = ap_use_hp
                                    consumed_items[-1]["mp_restore"] = ap_use_mp
                                for _fk in ("hp", "mp", "temp_hp", "status_effects"):
                                    if _fk in fresh_t:
                                        target_char[_fk] = fresh_t[_fk]
                        else:
                            staged_self_item_uses.append({
                                "user_id": actor_uid,
                                "target_user_id": recip_uid,
                                "item": dict(matched_item),
                                "target_type": eff_self_ttype,
                                "target_name": eff_self_tname,
                            })
                        stage_directives.append(
                            f"[STAGE DIRECTION — ITEM CONSUMED]: {char_name} used '{matched_item['name']}', feeling its effects take hold. Narrate using this item."
                        )

        # 6. Deterministic Pickpocketing & Theft (D3, D17)
        if sub_intent_act == "pickpocket" or (not is_social_act and any(kw in lbl_low for kw in ("pickpocket", "pick pocket", "steal from", "lift purse", "steal coin"))):
            target_npc = str(act.get("target_npc") or (session.get("dialogue_partner") if isinstance(session, dict) else None) or "target").strip()
            phys_st = (session.get("physical_state") if isinstance(session, dict) else None) or (
                db.get_session_physical_state(session_id) if session_id else None
            ) or {}
            pockets_emptied = phys_st.setdefault("pockets_emptied", [])
            target_clean = target_npc.lower().strip()

            if target_clean in [p.lower().strip() for p in pockets_emptied]:
                stage_directives.append(
                    f"[STAGE DIRECTION — PICKPOCKET FAILED]: {target_npc}'s pockets are already empty. No gold found."
                )
            elif succeeded:
                is_noble_or_merchant = any(kw in target_clean for kw in ("noble", "merchant", "shopkeeper", "aristocrat", "lord", "lady", "official", "guildmaster", "wealthy", "banker"))
                luk_stat = int(acting_char.get("luk_", 10) or 10)
                luk_bonus = max(0, (luk_stat - 10) * 2)

                if is_noble_or_merchant:
                    base_gold = random.randint(50, 100)
                else:
                    base_gold = random.randint(10, 25)
                bounty = base_gold + luk_bonus

                a_st["gold_delta"] += bounty
                a_st["authorized_gold_gain"] += bounty
                pockets_emptied.append(target_npc)
                if isinstance(session, dict):
                    session["physical_state"] = phys_st
                    if persist_db and session_id:
                        try:
                            db.update_session_physical_state(session_id, phys_st)
                        except Exception:
                            pass
                    else:
                        staged_physical_state_dirty = True
                stage_directives.append(
                    f"[STAGE DIRECTION — PICKPOCKET SUCCESS]: {char_name} pickpocketed {bounty} Gold from {target_npc}."
                )
            else:
                if persist_db and session_id and target_npc:
                    try:
                        db.update_relationship_score(session_id, target_npc, delta_score=-15)
                    except Exception:
                        pass
                elif session_id and target_npc:
                    staged_pickpocket_penalties.append({"npc_name": target_npc, "delta_score": -15})
                stage_directives.append(
                    f"[STAGE DIRECTION — PICKPOCKET CAUGHT]: {target_npc} caught {char_name} red-handed! (-15 Affinity). Guards are alerted."
                )

    # Stage domain MP penalties from OutcomeResolution without direct mutation on retries
    if outcome_resolution is not None:
        raw_mp_pen_map = (
            outcome_resolution.get("mp_penalty_by_user")
            if isinstance(outcome_resolution, Mapping)
            else getattr(outcome_resolution, "mp_penalty_by_user", None)
        )
        is_retry_res = bool(
            (
                outcome_resolution.get("is_retry")
                if isinstance(outcome_resolution, Mapping)
                else getattr(outcome_resolution, "is_retry", False)
            )
            or (isinstance(session, Mapping) and (session.get("_is_retry") or session.get("is_retry")))
        )
        already_staged_res = bool(
            isinstance(outcome_resolution, Mapping) and outcome_resolution.get("_mp_penalty_staged")
        )
        if isinstance(raw_mp_pen_map, Mapping) and not is_retry_res and not already_staged_res:
            for raw_u, raw_pen in raw_mp_pen_map.items():
                try:
                    pen_uid = int(raw_u)
                    pen_val = max(0, int(raw_pen or 0))
                except (TypeError, ValueError):
                    continue
                if pen_val <= 0 or pen_uid not in char_by_uid:
                    continue
                user_acts = [
                    a for a in actions
                    if isinstance(a, dict)
                    and int(_resolve_action_actor(a).get("user_id") or 0) == pen_uid
                ]
                if not user_acts or all(a.get("_outcome_mp_penalty_staged") for a in user_acts):
                    continue
                _, pen_st = _ensure_actor_state(char_by_uid[pen_uid])
                pen_st["mp_delta"] -= pen_val
                pen_st["authorized_mp_penalty"] += pen_val
                if persist_db:
                    for a in user_acts:
                        a["_outcome_mp_penalty_staged"] = True

    outcomes: list[dict] = []
    total_hp_delta = 0
    total_gold_delta = 0
    authorized_gold_spend_by_user: dict[int, int] = {}
    authorized_gold_gain_by_user: dict[int, int] = {}
    authorized_hazard_dmg_by_user: dict[int, int] = {}
    authorized_mp_penalty_by_user: dict[int, int] = {}
    consumable_hp_by_user: dict[int, int] = {}
    consumable_mp_by_user: dict[int, int] = {}

    for a_uid, st in actor_states.items():
        total_hp_delta += st["hp_delta"]
        total_gold_delta += st["gold_delta"]
        if st["authorized_gold_spend"] > 0:
            authorized_gold_spend_by_user[a_uid] = st["authorized_gold_spend"]
        if st["authorized_gold_gain"] > 0:
            authorized_gold_gain_by_user[a_uid] = st["authorized_gold_gain"]
        if st["authorized_hazard_dmg"] < 0:
            authorized_hazard_dmg_by_user[a_uid] = st["authorized_hazard_dmg"]
        if st["authorized_mp_penalty"] > 0:
            authorized_mp_penalty_by_user[a_uid] = st["authorized_mp_penalty"]
        if st["consumable_hp_gain"] > 0:
            consumable_hp_by_user[a_uid] = st["consumable_hp_gain"]
        if st["consumable_mp_gain"] > 0:
            consumable_mp_by_user[a_uid] = st["consumable_mp_gain"]
        if (
            st["hp_delta"] != 0
            or st["mp_delta"] != 0
            or st["gold_delta"] != 0
            or int(st.get("temp_hp_delta") or 0) != 0
            or st["items_gained"]
            or st["items_lost"]
            or st["status_effects"]
        ):
            outcomes.append({
                "name": st["name"],
                "hp_change": st["hp_delta"],
                "mp_change": st["mp_delta"],
                "temp_hp_change": int(st.get("temp_hp_delta") or 0),
                "gold_change": st["gold_delta"],
                "items_gained": list(st["items_gained"]),
                "items_lost": list(st["items_lost"]),
                "status_effects": list(st["status_effects"]),
            })

    return {
        "character_outcomes": outcomes,
        "stage_directives": stage_directives,
        "loot_items_rolled": all_items_gained,
        "gifted_items": gifted_items,
        "media_captured": media_captured,
        "consumed_items": consumed_items,
        "staged_consumable_removals": staged_consumable_removals,
        "staged_pickpocket_penalties": staged_pickpocket_penalties,
        "staged_item_transfers": staged_item_transfers,
        "staged_npc_gifts": staged_npc_gifts,
        "staged_npc_item_uses": staged_npc_item_uses,
        "staged_self_item_uses": staged_self_item_uses,
        "staged_share_consumables": staged_share_consumables,
        "staged_hostile_item_failures": staged_hostile_item_failures,
        "staged_physical_state": (session.get("physical_state") if staged_physical_state_dirty and isinstance(session, dict) else None),
        "authorized_gold_spend_by_user": authorized_gold_spend_by_user,
        "authorized_gold_gain_by_user": authorized_gold_gain_by_user,
        "authorized_hazard_dmg_by_user": authorized_hazard_dmg_by_user,
        "authorized_mp_penalty_by_user": authorized_mp_penalty_by_user,
        "authorized_temp_hp_by_user": authorized_temp_hp_by_user,
        "authorized_ooc_hp_by_user": authorized_ooc_hp_by_user,
        "staged_ooc_skill_progress": staged_ooc_skill_progress,
        "staged_ooc_status_effects": staged_ooc_status_effects,
        "staged_ooc_cleansed_by_user": staged_ooc_cleansed_by_user,
        "staged_ooc_companion_updates": staged_ooc_companion_updates,
        "staged_ooc_bestiary_scans": staged_ooc_bestiary_scans,
        "staged_resonance_scan_until_minute": staged_resonance_scan_until_minute,
        "staged_nearby_enemies": staged_nearby_enemies,
        "staged_current_npcs": staged_current_npcs,
        "staged_extra_anomaly_lists": staged_extra_anomaly_lists,
        "consumable_hp_by_user": consumable_hp_by_user,
        "consumable_mp_by_user": consumable_mp_by_user,
        "_persisted_pre_turn": bool(persist_db),
        "items_lost": all_items_lost,
        "gold_delta": total_gold_delta,
        "hp_delta": total_hp_delta,
    }


def apply_outcome(
    session_id: int,
    party: list,
    outcome,
    mp_already_spent: dict | None = None,
    actions: list | None = None,
    ctx: Optional[TurnExecutionContext] = None,
    defer_social_snapshot: bool = False,
    deferred_tail_writes: Optional[list] = None,
) -> dict:
    """Returns {user_id: [item_name, ...]} -- every item each character gained
    this turn, in the order the LLM listed them (duplicates preserved, so a
    caller can count "(xN)" for multiple copies of the same item). A user
    with no gains this turn is simply absent from the dict. This is purely
    additive: existing callers that ignore the return value are unaffected.
    """
    # Coerce Pydantic model to dict so all downstream .get() / [] calls work
    if getattr(outcome, "model_dump", None):
        outcome = outcome.model_dump(exclude_unset=False)
    if mp_already_spent is None:
        mp_already_spent = {}
    if actions is None:
        actions = []

    with db.UnitOfWork() as uow_conn:
        party_uids = [char["user_id"] for char, _ in party]
        session = db.get_session(session_id)
        _apply_realm_id: Optional[str] = None
        if session_id and isinstance(session, dict):
            _ar_nid = str(session.get("current_node_id") or "").strip()
            if _ar_nid:
                try:
                    from mechanics.world.locations.realms import get_node_realm_id as _core_get_node_realm_id
                    _apply_realm_id = str(_core_get_node_realm_id(int(session_id), _ar_nid) or "").strip()
                except Exception:
                    _apply_realm_id = None
        _TRACKED_SESS_KEYS = (
            "previous_node_id",
            "waiting_outside_companions",
            "nearby_enemies",
            "party_npcs",
            "combat_threat_ledger",
            "combat_boss_telegraph",
            "player_resonance_pips",
            "scene_stage_state",
            "_active_quest_encounter",
            "_just_advanced_quest_ids",
        )
        _orig_sess_vals: dict[str, Any] = dict(session) if isinstance(session, dict) else {}
        _orig_sess_dumps: dict[str, str] = (
            {k: json.dumps(session.get(k), sort_keys=True, default=str) for k in _TRACKED_SESS_KEYS if k in session}
            if isinstance(session, dict)
            else {}
        )
        _deferred_apply_extra: dict[str, Any] = {}
        _deferred_apply_cols: dict[str, Any] = {}
        _deferred_regen_targets: list[tuple[int, Any, Any]] = []

        # ── D3 Atomic Commit Step 1: Staged Spatial Graph Unlocks & Key Items ──
        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_spatial_mutations"), dict):
            sp_mut = outcome["_staged_spatial_mutations"]
            try:
                with db.savepoint(uow_conn, "sp_apply_unlock_nodes"):
                    from mechanics.world.locations.access_gate import record_node_unlock
                    for v_nid in (sp_mut.get("unlocked_nodes") or []):
                        if v_nid:
                            record_node_unlock(session_id, str(v_nid))
            except Exception as _sp_e:
                log.warning("Failed committing staged unlocked_nodes: %s", _sp_e)
            try:
                with db.savepoint(uow_conn, "sp_apply_unlock_edges"):
                    unlocked_edges = sp_mut.get("unlocked_edges") or []
                    if unlocked_edges:
                        with db.get_conn() as conn:
                            for edge_pair in unlocked_edges:
                                if isinstance(edge_pair, (tuple, list)) and len(edge_pair) == 2:
                                    u_n, v_n = edge_pair
                                    conn.execute(
                                        "UPDATE world_edges SET is_locked = 0 WHERE session_id = ? AND ((from_node_id = ? AND to_node_id = ?) OR (from_node_id = ? AND to_node_id = ? AND is_bidirectional = 1))",
                                        (session_id, u_n, v_n, v_n, u_n),
                                    )
            except Exception as _ed_e:
                log.warning("Failed committing staged unlocked_edges: %s", _ed_e)
            for k_it in (sp_mut.get("consumed_key_items") or []):
                if isinstance(k_it, dict) and k_it.get("user_id"):
                    try:
                        with db.savepoint(uow_conn, "sp_apply_key_item"):
                            if k_it.get("item_id"):
                                db.remove_item(int(k_it["user_id"]), int(k_it["item_id"]))
                            elif k_it.get("name"):
                                db.remove_item_by_name(int(k_it["user_id"]), str(k_it["name"]))
                    except Exception:
                        pass
            if ctx is not None and (
                sp_mut.get("unlocked_nodes") or sp_mut.get("unlocked_edges")
            ):
                ctx.invalidate("spatial_graph")

        # ── D3 Atomic Commit Step 2: Staged Clock / Sleep / Nap Progression ────
        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_time_op"), dict) and session_id:
            t_op = outcome["_staged_time_op"]
            op_kind = str(t_op.get("op") or "")
            t_uids = list(t_op.get("party_uids") or party_uids)
            try:
                with db.savepoint(uow_conn, "sp_apply_time_op"):
                    from mechanics.system.time_engine import (
                        apply_nap_rest,
                        apply_sleep_rest,
                        advance_time,
                    )
                    def _merge_time_fields_from_db(include_npcs: bool = False, include_physical: bool = True):
                        fresh_s = db.get_session_meta(session_id)
                        if isinstance(fresh_s, dict) and isinstance(session, dict):
                            for _tk in ("current_day", "current_minute", "consecutive_days_awake"):
                                if _tk in fresh_s:
                                    session[_tk] = fresh_s[_tk]
                            if include_physical:
                                fresh_phys = db.get_session_physical_state(session_id)
                                if fresh_phys is not None:
                                    session["physical_state"] = fresh_phys
                            if include_npcs and "current_npcs" in fresh_s:
                                session["current_npcs"] = fresh_s["current_npcs"]

                    pre_clk_day, pre_clk_min, _ = db.get_session_time(session_id)
                    if op_kind == "sleep":
                        sl_info = apply_sleep_rest(
                            session_id,
                            t_uids,
                            scen_key=str(t_op.get("scen_key") or (session.get("scenario", "fantasy") if session else "fantasy")),
                            recovery_ratio=float(t_op.get("recovery_ratio", 1.0)),
                            surface_label=str(t_op.get("surface_label") or "Bed"),
                            freeze_clock=bool(t_op.get("freeze_clock")),
                            override_clock_minutes=t_op.get("override_clock_minutes"),
                        )
                        outcome["_sleep_info"] = sl_info
                        has_morning_npcs = isinstance(sl_info.get("morning_npcs"), list)
                        if has_morning_npcs:
                            outcome["npcs_present"] = sl_info["morning_npcs"]
                        _merge_time_fields_from_db(include_npcs=has_morning_npcs)
                        party = [
                            (
                                (db.get_character_by_id(c["id"]) if c.get("id") else db.get_character(c["user_id"], session_id=session_id)) or c,
                                inv,
                            )
                            for c, inv in party
                        ]
                    elif op_kind == "nap":
                        np_info = apply_nap_rest(
                            session_id,
                            t_uids,
                            nap_minutes=int(t_op.get("nap_minutes", 120) or 120),
                            recovery_ratio=float(t_op.get("recovery_ratio", 1.0)),
                            surface_label=str(t_op.get("surface_label") or "Bed"),
                            freeze_clock=bool(t_op.get("freeze_clock")),
                            clock_minutes=t_op.get("clock_minutes"),
                            session=session,
                        )
                        outcome["_sleep_info"] = np_info
                        _merge_time_fields_from_db(include_npcs=False)
                        party = [
                            (
                                (db.get_character_by_id(c["id"]) if c.get("id") else db.get_character(c["user_id"], session_id=session_id)) or c,
                                inv,
                            )
                            for c, inv in party
                        ]
                    elif op_kind == "advance":
                        import inspect as _core_inspect
                        _at_sig = _core_inspect.signature(advance_time)
                        _at_has_var_kw = any(p.kind == _core_inspect.Parameter.VAR_KEYWORD for p in _at_sig.parameters.values())
                        _at_extra_kw: dict[str, Any] = {}
                        if _at_has_var_kw or "session_meta" in _at_sig.parameters:
                            _at_extra_kw["session_meta"] = session if isinstance(session, dict) else None
                        if _at_has_var_kw or "current_realm_id" in _at_sig.parameters:
                            _at_extra_kw["current_realm_id"] = _apply_realm_id
                        tm_info = advance_time(
                            session_id,
                            int(t_op.get("delta_minutes", 0) or 0),
                            party_uids=t_uids,
                            is_outdoor_travel=bool(t_op.get("is_outdoor_travel")),
                            **_at_extra_kw,
                        )
                        outcome["_time_info"] = tm_info
                        if (
                            isinstance(tm_info, dict)
                            and isinstance(session, dict)
                            and "new_day" in tm_info
                            and "new_minute" in tm_info
                            and "consecutive_days_awake" in tm_info
                        ):
                            session["current_day"] = tm_info["new_day"]
                            session["current_minute"] = tm_info["new_minute"]
                            session["consecutive_days_awake"] = tm_info["consecutive_days_awake"]
                        else:
                            _merge_time_fields_from_db(include_npcs=False, include_physical=False)
            except Exception as _tm_e:
                log.warning("Failed committing staged time op (%s): %s", op_kind, _tm_e)

        _dom_v = outcome.get("_staged_domain_vitals") if isinstance(outcome, dict) else None
        if isinstance(_dom_v, dict) and _dom_v.get("user_id"):
            try:
                with db.savepoint(uow_conn, "sp_apply_domain_vitals"):
                    _dv_uid = int(_dom_v["user_id"])
                    _dv_hp = int(_dom_v.get("hp_delta") or 0)
                    _dv_mp = int(_dom_v.get("mp_delta") or 0)
                    _dv_char = db.get_character(_dv_uid, session_id=session_id) if session_id else db.get_character(_dv_uid)
                    if isinstance(_dv_char, dict):
                        _cur_hp = int(_dv_char.get("hp", 20) or 20)
                        _max_hp = int(_dv_char.get("max_hp", _cur_hp) or _cur_hp)
                        _cur_mp = int(_dv_char.get("mp", 10) or 10)
                        _max_mp = int(_dv_char.get("max_mp", _cur_mp) or _cur_mp)
                        _eff_hp = (
                            max(_dv_hp, 1 - _cur_hp)
                            if _dv_hp < 0
                            else min(_dv_hp, max(0, _max_hp - _cur_hp))
                        )
                        _eff_mp = (
                            max(_dv_mp, -_cur_mp)
                            if _dv_mp < 0
                            else min(_dv_mp, max(0, _max_mp - _cur_mp))
                        )
                        if _eff_hp != 0 or _eff_mp != 0:
                            db.apply_hp_mp_delta(_dv_uid, hp_delta=_eff_hp, mp_delta=_eff_mp)
                            for _p_idx, (_pc, _pinv) in enumerate(party):
                                if isinstance(_pc, dict) and _pc.get("user_id") and int(_pc["user_id"]) == _dv_uid:
                                    _pc["hp"] = _cur_hp + _eff_hp
                                    _pc["mp"] = _cur_mp + _eff_mp
                                    party[_p_idx] = (_pc, _pinv)
            except Exception as _dv_err:
                log.warning("Failed committing staged domain vitals: %s", _dv_err)

        # ── D3 Atomic Commit Step 3: Staged Rendezvous & Cast State ────────────
        if isinstance(outcome, dict) and outcome.get("_completed_appointment_npc_ids") and session_id:
            for appt_npc_id in (outcome.get("_completed_appointment_npc_ids") or []):
                if appt_npc_id:
                    try:
                        with db.savepoint(uow_conn, "sp_apply_appt_status"):
                            db.update_phone_appointment_status(session_id, str(appt_npc_id), "completed")
                    except Exception:
                        pass
        _has_loc_stage_check = bool(
            isinstance(outcome, dict)
            and (
                outcome.get("location")
                or outcome.get("current_node_id")
                or "focal_point" in outcome
                or "_staged_waiting_outside_companions" in outcome
                or "_staged_relocation_extra" in outcome
                or "_staged_previous_node_id" in outcome
            )
        )
        _staged_r_ops_check = (
            outcome.get("_staged_realm_ops")
            if isinstance(outcome, dict) and isinstance(outcome.get("_staged_realm_ops"), dict)
            else {}
        )
        _staged_cast_extra: dict[str, Any] = {}
        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_cast_state"), dict) and isinstance(session, dict):
            try:
                _prev_cs_dump = json.dumps(session.get("cast_state"), sort_keys=True, default=str)
                with db.savepoint(uow_conn, "sp_apply_cast_state"):
                    from game_engine.npcs.cast_planner import save_cast_state
                    if session_id and (_has_loc_stage_check or _staged_r_ops_check):
                        save_cast_state(session, outcome["_staged_cast_state"], persist_db=False)
                        if "cast_state" in session and json.dumps(session.get("cast_state"), sort_keys=True, default=str) != _prev_cs_dump:
                            _staged_cast_extra["cast_state"] = session["cast_state"]
                    else:
                        save_cast_state(session, outcome["_staged_cast_state"], persist_db=False)
                        if "cast_state" in session and json.dumps(session.get("cast_state"), sort_keys=True, default=str) != _prev_cs_dump:
                            save_cast_state(session, outcome["_staged_cast_state"], persist_db=True)
            except Exception as _cs_e:
                log.warning("Failed committing staged cast_state: %s", _cs_e)
        if isinstance(outcome, dict) and session_id:
            _has_loc_stage = _has_loc_stage_check
            _staged_r_ops = _staged_r_ops_check
            if _has_loc_stage or _staged_r_ops or _staged_cast_extra:
                try:
                    with db.savepoint(uow_conn, "sp_apply_realm_ops"):
                        realm_sess_upd: dict[str, Any] = {}
                        if "focal_point" in outcome:
                            _fp_val = outcome["focal_point"] or ""
                            if _fp_val != (session.get("focal_point") or ""):
                                realm_sess_upd["focal_point"] = _fp_val
                        if outcome.get("location") and outcome["location"] != session.get("current_location"):
                            realm_sess_upd["current_location"] = outcome["location"]
                        if outcome.get("current_node_id") and outcome["current_node_id"] != session.get("current_node_id"):
                            realm_sess_upd["current_node_id"] = outcome["current_node_id"]
                        _r_extra_upd: dict[str, Any] = dict(_staged_cast_extra)
                        if "_staged_previous_node_id" in outcome:
                            _st_pnid = outcome["_staged_previous_node_id"]
                            if (
                                "previous_node_id" not in _orig_sess_dumps
                                or _st_pnid != _orig_sess_vals.get("previous_node_id")
                            ):
                                _r_extra_upd["previous_node_id"] = _st_pnid
                        if "_staged_waiting_outside_companions" in outcome:
                            _nxt_woc = list(outcome.get("_staged_waiting_outside_companions") or [])
                            if json.dumps(_nxt_woc, sort_keys=True, default=str) != _orig_sess_dumps.get("waiting_outside_companions"):
                                _r_extra_upd["waiting_outside_companions"] = _nxt_woc
                        if isinstance(outcome.get("_staged_relocation_extra"), dict):
                            for _rk, _rv in outcome["_staged_relocation_extra"].items():
                                _r_extra_upd[_rk] = _rv
                        if _r_extra_upd:
                            realm_sess_upd["extra"] = _r_extra_upd
                        if realm_sess_upd:
                            if (
                                deferred_tail_writes is not None
                                and not _staged_r_ops
                                and "current_location" not in realm_sess_upd
                                and "current_node_id" not in realm_sess_upd
                            ):
                                _ru_extra = realm_sess_upd.pop("extra", None)
                                if isinstance(_ru_extra, dict):
                                    _deferred_apply_extra.update(_ru_extra)
                                _deferred_apply_cols.update(realm_sess_upd)
                            else:
                                db.update_session(int(session_id), **realm_sess_upd)

                        if _staged_r_ops:
                            from mechanics.world.locations.realms import (
                                discover_realm,
                                execute_recall_starship,
                                execute_starship_jump,
                            )
                            _def_turn = resolve_target_turn(ctx, session, outcome) or 1
                            disc_op = _staged_r_ops.get("discover_realm_id")
                            if isinstance(disc_op, dict) and disc_op.get("realm_id"):
                                discover_realm(
                                    int(session_id),
                                    str(disc_op["realm_id"]),
                                    turn_number=int(disc_op.get("turn_number") or _def_turn),
                                    conn=uow_conn,
                                )
                            jmp_op = _staged_r_ops.get("starship_jump")
                            if isinstance(jmp_op, dict) and jmp_op.get("vessel_realm_id") and jmp_op.get("target_realm_id"):
                                execute_starship_jump(
                                    int(session_id),
                                    str(jmp_op["vessel_realm_id"]),
                                    str(jmp_op["target_realm_id"]),
                                    turn_number=int(jmp_op.get("turn_number") or _def_turn),
                                    persist_db=True,
                                    conn=uow_conn,
                                )
                            rc_op = _staged_r_ops.get("recall_starship")
                            if isinstance(rc_op, dict) and rc_op.get("vessel_realm_id") and rc_op.get("current_node_id"):
                                execute_recall_starship(
                                    int(session_id),
                                    str(rc_op["vessel_realm_id"]),
                                    str(rc_op["current_node_id"]),
                                    turn_number=int(rc_op.get("turn_number") or _def_turn),
                                    persist_db=True,
                                    conn=uow_conn,
                                )
                            session = db.get_session(session_id) or session
                            if ctx is not None:
                                ctx.invalidate("spatial_graph")
                        elif isinstance(session, dict):
                            if "focal_point" in outcome:
                                session["focal_point"] = outcome["focal_point"] or ""
                            if outcome.get("location"):
                                session["current_location"] = outcome["location"]
                            if outcome.get("current_node_id"):
                                session["current_node_id"] = outcome["current_node_id"]
                                _upd_wnode = db.get_world_node(int(session_id), str(outcome["current_node_id"]))
                                if _upd_wnode:
                                    session["current_world_node"] = _upd_wnode
                            if "_staged_previous_node_id" in outcome:
                                session["previous_node_id"] = outcome["_staged_previous_node_id"]
                            if "_staged_waiting_outside_companions" in outcome:
                                session["waiting_outside_companions"] = list(
                                    outcome.get("_staged_waiting_outside_companions") or []
                                )
                except (NameError, UnboundLocalError, ImportError, TypeError):
                    raise
                except Exception as _rlm_err:
                    log.warning("Failed committing staged realm ops: %s", _rlm_err)

        from mechanics.combat.simulation_room import COMBAT_SIM_INTENT, is_session_in_combat_sim
        from mechanics.intimacy.desire_room import DESIRE_ROOM_INTENT, get_desire_room_state, is_session_in_desire_room
        _sim_acts = [
            a for a in (actions or [])
            if isinstance(a, dict) and str(a.get("intent") or "").strip().lower() == COMBAT_SIM_INTENT
        ]
        _is_sim_exit_turn = any(str(a.get("sub_intent") or "").strip().lower() == "combat_sim_exit" for a in _sim_acts)
        _in_sim_turn = bool(is_session_in_combat_sim(session) or _sim_acts)

        _des_acts = [
            a for a in (actions or [])
            if isinstance(a, dict) and str(a.get("intent") or "").strip().lower() == DESIRE_ROOM_INTENT
        ]
        _is_des_exit_turn = any(str(a.get("sub_intent") or "").strip().lower() == "desire_room_exit" for a in _des_acts)
        _in_des_turn = bool(is_session_in_desire_room(session) or _des_acts)

        if _in_des_turn and not _is_des_exit_turn and isinstance(outcome, dict) and isinstance(outcome.get("npc_departures"), list):
            _des_st_core = get_desire_room_state(int(session_id or 0), session=session)
            _des_p_lows = {str(pn).strip().lower() for pn in (_des_st_core.get("partner_names") or []) if str(pn).strip()}
            if _des_p_lows:
                outcome["npc_departures"] = [
                    d for d in outcome["npc_departures"]
                    if str((d.get("name") if isinstance(d, dict) else d) or "").strip().lower() not in _des_p_lows
                ]

        if not _in_sim_turn and not _in_des_turn and isinstance(outcome, dict) and isinstance(outcome.get("_staged_folklore_ops"), dict) and session_id:
            try:
                with db.savepoint(uow_conn, "sp_apply_folklore_ops"):
                    from mechanics.characters.rosters.folklore_roster import commit_staged_folklore_ops
                    _fk_ops = outcome["_staged_folklore_ops"]
                    _fk_adv = (not bool(outcome.get("_staged_time_op"))) and (not bool(_fk_ops.get("is_retry")))
                    _fk_committed = commit_staged_folklore_ops(
                        session_id,
                        _fk_ops,
                        session=session,
                        turn_number=int(
                            (ctx.clock.target_turn if ctx is not None and ctx.clock.target_turn else None)
                            or outcome.get("_target_turn")
                            or (session.get("_target_turn") if isinstance(session, dict) else 0)
                            or 0
                        ),
                        advance_clock_on_expel=_fk_adv,
                    )
                    if _fk_committed.get("treaty_violation") and isinstance(_fk_committed["treaty_violation"], dict):
                        _tv = _fk_committed["treaty_violation"]
                        if _tv.get("ejected_location"):
                            outcome["location"] = _tv["ejected_location"]
                        if _tv.get("ejected_node_id"):
                            outcome["current_node_id"] = _tv["ejected_node_id"]
                            if isinstance(outcome.get("_staged_scene_residue"), dict):
                                outcome["_staged_scene_residue"]["node_id"] = _tv["ejected_node_id"]
                        outcome["focal_point"] = None
                        outcome["nearby_enemies"] = []
                    session = db.get_session(session_id) or session
                    if ctx is not None:
                        ctx.invalidate("spatial_graph")
            except (NameError, UnboundLocalError, ImportError, TypeError):
                raise
            except Exception as _fk_c_err:
                log.warning("Failed committing staged folklore ops: %s", _fk_c_err)

        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_post_combat_ops"), dict) and session_id:
            try:
                with db.savepoint(uow_conn, "sp_apply_post_combat_ops"):
                    _pc_ops = outcome["_staged_post_combat_ops"]
                    if _pc_ops.get("collapse_realm_id"):
                        from mechanics.world.locations.realms import collapse_dynamic_realm
                        collapse_dynamic_realm(int(session_id), str(_pc_ops["collapse_realm_id"]), conn=uow_conn)
                        if ctx is not None:
                            ctx.invalidate("spatial_graph")
                    if isinstance(_pc_ops.get("collapse_anomalous_site"), dict):
                        from mechanics.world.anomalies.sites import collapse_anomalous_site_on_extraction
                        _cas = _pc_ops["collapse_anomalous_site"]
                        collapse_anomalous_site_on_extraction(
                            int(session_id),
                            str(_cas.get("node_id") or ""),
                            str(_cas.get("location") or ""),
                            int(_cas.get("day") or 1),
                            int(_cas.get("turn") or 1),
                        )
                        if ctx is not None:
                            ctx.invalidate("spatial_graph")
                    from content import scenario_data as _pc_sd
                    _pc_scen_key = str(session.get("scenario") or "fantasy") if isinstance(session, dict) else "fantasy"
                    if deferred_tail_writes is not None and not _pc_sd.is_anomalous_incursions_scenario(_pc_scen_key):
                        for _se_uid, _se_list in (_pc_ops.get("status_effects_by_uid") or {}).items():
                            _matched_cid = None
                            for _pm_se in (party or ()):
                                _pc_se = _pm_se[0] if isinstance(_pm_se, (tuple, list)) and _pm_se else _pm_se
                                if (
                                    isinstance(_pc_se, dict)
                                    and _pc_se.get("user_id") is not None
                                    and int(_pc_se["user_id"]) == int(_se_uid)
                                ):
                                    _pc_se["status_effects"] = list(_se_list)
                                    _matched_cid = _pc_se.get("id")
                            deferred_tail_writes.append(
                                ("vitals_status", (int(_se_uid), list(_se_list), session_id, _matched_cid))
                            )
                    else:
                        for _se_uid, _se_list in (_pc_ops.get("status_effects_by_uid") or {}).items():
                            db.set_status_effects(int(_se_uid), list(_se_list))
                    if "party_npcs" in _pc_ops:
                        db.set_session_party_npcs(session_id, list(_pc_ops["party_npcs"] or []))
                    if _pc_ops.get("rescue_time_delta") is not None:
                        _r_td = max(0, int(_pc_ops["rescue_time_delta"] or 0))
                        _rc_day, _rc_min, _rc_awake = db.get_session_time(int(session_id))
                        _tot_rmin = int(_rc_min) + _r_td
                        _new_rday = int(_rc_day) + (_tot_rmin // 1440)
                        _new_rmin = _tot_rmin % 1440
                        db.update_session_time(int(session_id), _new_rday, _new_rmin, _rc_awake)
                        outcome["current_day"] = _new_rday
                        outcome["current_minute"] = _new_rmin
                        if isinstance(session, dict):
                            session["current_day"] = _new_rday
                            session["current_minute"] = _new_rmin
                        if _r_td > 0 or _new_rday != _rc_day or _new_rmin != _rc_min:
                            from mechanics.world.calendar import (
                                detect_calendar_and_weather_transitions,
                                is_scene_sheltered_or_indoor,
                                normalize_season_length,
                                resolve_current_weather,
                            )
                            from mechanics.system.calendar_context import resolve_session_festival_context
                            from mechanics.world.locations.realms.summary import build_session_realm_summary

                            _r_nid = str(
                                _pc_ops.get("rescue_node_id")
                                or (session.get("current_node_id") if isinstance(session, dict) else "")
                                or ""
                            ).strip()
                            _r_loc = str(
                                _pc_ops.get("rescue_location")
                                or (session.get("current_location") if isinstance(session, dict) else "")
                                or ""
                            )
                            _r_node = db.get_world_node(int(session_id), _r_nid) if _r_nid else None
                            _r_realm_sum = build_session_realm_summary(int(session_id), _r_nid)
                            _r_curr_r = _r_realm_sum.get("current_realm") or {}
                            _r_realm_id = str(_r_curr_r.get("realm_id") or "")
                            _r_ts_raw = _r_curr_r.get("time_scale", 1.0)
                            try:
                                _r_stasis = float(1.0 if _r_ts_raw is None else _r_ts_raw) <= 0.0
                            except (TypeError, ValueError):
                                _r_stasis = False
                            _r_slen = normalize_season_length(
                                session.get("season_length") if isinstance(session, dict) else 14
                            )
                            _r_cal_state = (
                                session.get("calendar_state")
                                if isinstance(session, dict) and isinstance(session.get("calendar_state"), dict)
                                else (session.get("calendar_state_json") if isinstance(session, dict) else None)
                            )
                            _r_indoor = is_scene_sheltered_or_indoor(
                                session if isinstance(session, dict) else None,
                                current_node=_r_node if isinstance(_r_node, dict) else None,
                                location=_r_loc,
                                realm_id=_r_realm_id,
                            )
                            _r_weather = resolve_current_weather(
                                int(session_id),
                                _new_rday,
                                _new_rmin,
                                season_length=_r_slen,
                                calendar_state=_r_cal_state,
                                scenario_key=_pc_scen_key,
                                realm_id=_r_realm_id,
                                is_temporal_stasis=_r_stasis,
                                is_indoor=_r_indoor,
                            )
                            _r_fest_ctx = resolve_session_festival_context(
                                int(session_id),
                                session if isinstance(session, dict) else None,
                                current_day=_new_rday,
                                is_temporal_stasis=_r_stasis,
                                calendar_state=_r_cal_state,
                                characters=[
                                    p[0] if isinstance(p, (tuple, list)) and isinstance(p[0], dict) else p
                                    for p in (party or ())
                                    if (isinstance(p, (tuple, list)) and p and isinstance(p[0], dict)) or isinstance(p, dict)
                                ],
                                include_player_birthdays=True,
                            )
                            _r_cal_date = _r_fest_ctx["calendar_date"]
                            _r_trans = detect_calendar_and_weather_transitions(
                                _r_cal_date,
                                _r_weather,
                                _r_cal_state,
                                active_festivals=_r_fest_ctx.get("festival_bundle"),
                                active_birthdays=_r_fest_ctx.get("active_birthdays"),
                                active_player_birthdays=_r_fest_ctx.get("active_player_birthdays"),
                            )
                            if isinstance(_r_trans.get("next_last_observed"), dict):
                                outcome["_pending_calendar_last_observed"] = dict(_r_trans["next_last_observed"])
                            if isinstance(_r_trans.get("arrival_toast"), dict):
                                outcome["_pending_season_arrival_toast"] = dict(_r_trans["arrival_toast"])
                            if _r_trans.get("llm_transition_cue"):
                                outcome["_calendar_transition_cue"] = str(_r_trans["llm_transition_cue"]).strip()
                            if _r_trans.get("newly_discovered_omens"):
                                outcome["_pending_discovered_omens"] = list(_r_trans["newly_discovered_omens"])
                    if _pc_ops.get("rescue_node_id") and _pc_ops.get("rescue_location"):
                        rescue_upd: dict[str, Any] = {
                            "current_node_id": str(_pc_ops["rescue_node_id"]),
                            "current_location": str(_pc_ops["rescue_location"]),
                            "nearby_enemies": [],
                        }
                        if _pc_ops.get("clear_focal_point"):
                            rescue_upd["focal_point"] = ""
                            if isinstance(session, dict):
                                session["focal_point"] = ""
                        if _pc_ops.get("clear_waiting_outside_companions"):
                            rescue_upd["extra"] = {"waiting_outside_companions": []}
                            if isinstance(session, dict):
                                session["waiting_outside_companions"] = []
                        db.update_session(int(session_id), **rescue_upd)
            except (NameError, UnboundLocalError, ImportError, TypeError):
                raise
            except Exception as _pc_c_err:
                log.warning("Failed committing staged post_combat ops: %s", _pc_c_err)

        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_roster_ops"), dict) and session_id:
            try:
                with db.savepoint(uow_conn, "sp_apply_roster_ops"):
                    _r_ops = outcome["_staged_roster_ops"]
                    from mechanics.world import (
                        ensure_roaming_merchants_seeded,
                        ensure_venue_staff_seeded,
                        ensure_zone_citizen_pool_seeded,
                        slot_fill_custom_action_role,
                    )
                    from mechanics.world.venues.venue_templates import is_node_staffable
                    from mechanics.characters.rosters.population_seeder import ensure_world_population_seeded

                    for _ps in (_r_ops.get("population_seed") or []):
                        if isinstance(_ps, dict):
                            ensure_world_population_seeded(
                                session_id,
                                scen_key=str(_ps.get("scen_key") or "fantasy"),
                                turn_number=int(_ps.get("turn_number") or 0),
                            )

                    for _vs in (_r_ops.get("venue_seeds") or []):
                        if not isinstance(_vs, dict) or not _vs.get("facility_node_id"):
                            continue
                        _vs_nid = str(_vs["facility_node_id"])
                        _vs_node = db.get_world_node(session_id, _vs_nid)
                        _vs_scen = str(_vs.get("scen_key") or "fantasy")
                        if isinstance(_vs_node, dict) and is_node_staffable(_vs_node, scen_key=_vs_scen):
                            ensure_venue_staff_seeded(
                                session_id,
                                _vs_nid,
                                scen_key=_vs_scen,
                                current_day=int(_vs.get("current_day") or 1),
                                turn_number=int(_vs.get("turn_number") or 1),
                            )
                    for _rm in (_r_ops.get("roaming_merchants") or []):
                        if not isinstance(_rm, dict):
                            continue
                        ensure_roaming_merchants_seeded(
                            session_id,
                            scen_key=str(_rm.get("scen_key") or "fantasy"),
                            turn_number=int(_rm.get("turn_number") or 1),
                        )
                    for _zp in (_r_ops.get("zone_pool_seeds") or []):
                        if not isinstance(_zp, dict) or not _zp.get("zone_node_id"):
                            continue
                        ensure_zone_citizen_pool_seeded(
                            session_id,
                            str(_zp["zone_node_id"]),
                            scen_key=str(_zp.get("scen_key") or "fantasy"),
                            turn_number=int(_zp.get("turn_number") or 0),
                            allow_hidden=bool(_zp.get("allow_hidden")),
                        )

                    for _sf in (_r_ops.get("role_slot_fills") or []):
                        if not isinstance(_sf, dict) or not _sf.get("facility_node_id"):
                            continue
                        _fnid = str(_sf["facility_node_id"])
                        _fnode = db.get_world_node(session_id, _fnid)
                        if isinstance(_fnode, dict) and is_node_staffable(_fnode, scen_key=str(_sf.get("scen_key") or "fantasy")):
                            ensure_venue_staff_seeded(
                                session_id,
                                _fnid,
                                scen_key=str(_sf.get("scen_key") or "fantasy"),
                                current_day=int(_sf.get("current_day") or 1),
                                turn_number=int(_sf.get("turn_number") or 0),
                            )
                        slot_row = slot_fill_custom_action_role(
                            session_id,
                            _fnid,
                            str(_sf.get("role_title") or ""),
                            scen_key=str(_sf.get("scen_key") or "fantasy"),
                            current_day=int(_sf.get("current_day") or 1),
                            current_minute=int(_sf.get("current_minute") if _sf.get("current_minute") is not None else 480),
                            turn_number=int(_sf.get("turn_number") or 0),
                        )
                        if isinstance(slot_row, dict) and slot_row.get("name"):
                            db.upsert_lorebook_entity(
                                session_id=session_id,
                                entity_type="person",
                                name=slot_row["name"],
                                description=str(_sf.get("lorebook_description") or f"{slot_row['name']} encountered nearby."),
                                disposition="neutral",
                                gender=str(_sf.get("gender") or slot_row.get("gender") or ""),
                                appearance=_sf.get("appearance") or slot_row.get("appearance"),
                                traits=list(_sf.get("traits") or []),
                            )
                    for _ru in (_r_ops.get("roster_upserts") or []):
                        if not isinstance(_ru, dict) or not isinstance(_ru.get("roster_payload"), dict):
                            continue
                        db.upsert_world_roster_npc(
                            session_id,
                            _ru["roster_payload"],
                            turn_number=int(_ru.get("turn_number") or 0),
                        )
                        if _ru.get("name"):
                            db.upsert_lorebook_entity(
                                session_id=session_id,
                                entity_type="person",
                                name=str(_ru["name"]),
                                description=str(_ru.get("lorebook_description") or f"{_ru['name']} encountered nearby."),
                                disposition="neutral",
                                gender=str(_ru.get("gender") or ""),
                                appearance=_ru.get("appearance"),
                                traits=list(_ru.get("traits") or []),
                            )
                    _eff_qsb_turn = resolve_target_turn(ctx, session, outcome)
                    for _qsb in (_r_ops.get("quest_seed_backfills") or []):
                        if isinstance(_qsb, dict) and _qsb.get("name"):
                            db.upsert_world_roster_npc(
                                session_id,
                                _qsb,
                                turn_number=int(_qsb.get("first_seen_turn") or _eff_qsb_turn or 0),
                            )
                    _vh_list = [v for v in (_r_ops.get("visual_hydrations") or []) if isinstance(v, dict)]
                    if _vh_list:
                        db.hydrate_world_roster_visuals(session_id, _vh_list)
                    _pd_bf = _r_ops.get("patron_dwelling_backfill")
                    if isinstance(_pd_bf, dict) and not session.get("_patron_dwellings_synced_v2"):
                        db.ensure_session_patron_dwellings_seeded(
                            int(session_id),
                            str(_pd_bf.get("scen_key") or session.get("scenario") or "anomalous_incursions"),
                        )
                        db.refresh_stale_folklore_contract_schedules(int(session_id))
                        session["_patron_dwellings_synced_v2"] = True
                        _deferred_apply_extra["_patron_dwellings_synced_v2"] = True
            except Exception as _ro_err:
                log.warning("Failed committing staged roster ops: %s", _ro_err)

        # Commit staged civilian permadeaths from combat outcome inside UnitOfWork (DEF-03)
        if isinstance(outcome, dict) and outcome.get("slain_civilians") and session_id:
            try:
                with db.savepoint(uow_conn, "sp_apply_civ_permadeath"):
                    from mechanics.characters.rosters.anomalous_npc_tags import apply_civilian_permadeath
                    for sc in outcome["slain_civilians"]:
                        if isinstance(sc, dict) and sc.get("name"):
                            apply_civilian_permadeath(session_id, session, sc["name"], sc.get("killer", "Anomalous Entity"), defer_db=False)
            except Exception as _sc_err:
                log.warning("Failed committing staged civilian permadeath: %s", _sc_err)

        scen_key_curr = session.get("scenario", "fantasy") if session else "fantasy"
        if not (isinstance(outcome, dict) and outcome.get("_person_names_sanitized")):
            game_engine._sanitize_outcome_person_names(outcome, session_id, scen_key_curr)

        items_gained_by_user: dict = {}
        if not _in_sim_turn and not _in_des_turn:
            _reduce_quests_and_waypoints(session_id, session, party_uids, outcome, actions, items_gained_by_user, ctx=ctx)
        scen_key = session.get("scenario", "fantasy") if session else "fantasy"

        is_combat = bool(outcome and (outcome.get("_combat_log") or outcome.get("_enemy_attack_notice") or game_engine.get_active_enemies(outcome)))
        if (
            not is_combat
            and not _is_sim_exit_turn
            and not _is_des_exit_turn
            and isinstance(outcome, dict)
            and actions
            and any(isinstance(a, dict) and a.get("spell_id") for a in actions)
        ):
            if not isinstance(outcome.get("_pre_turn_vitals"), dict):
                has_unresolved = any(
                    isinstance(a, dict) and a.get("spell_id") and not a.get("_ooc_spell_resolved")
                    for a in actions
                )
                if has_unresolved:
                    outcome["_pre_turn_vitals"] = resolve_pre_turn_vitals_and_resources(
                        session or {},
                        party,
                        actions,
                        persist_db=False,
                    )
                else:
                    synth_thp: dict[int, int] = {}
                    synth_hp: dict[int, int] = {}
                    synth_mp: dict[int, int] = {}
                    synth_prog: dict[int, dict] = {}
                    synth_status: dict[int, list] = {}
                    synth_cleansed: dict[int, list[str]] = {}
                    synth_companion_updates: list[dict] = []
                    synth_scan: int | None = None
                    synth_enemies: list[dict] | None = None
                    synth_npcs: list[dict] | None = None
                    synth_extra_anoms: dict[str, list[dict]] = {}
                    party_uid_set = {
                        int(c["user_id"])
                        for c, _ in party
                        if isinstance(c, dict) and c.get("user_id") is not None
                    }
                    for a in actions:
                        ooc_r = a.get("_ooc_spell_result") if isinstance(a, dict) else None
                        if not isinstance(ooc_r, dict) or not ooc_r.get("ok"):
                            continue
                        a_uid_o = int(a.get("user_id") or ((a.get("char") or {}).get("user_id") if isinstance(a.get("char"), dict) else 0) or (party[0][0]["user_id"] if party else 0))
                        if int(ooc_r.get("mp_gained") or 0) > 0:
                            synth_mp[a_uid_o] = synth_mp.get(a_uid_o, 0) + int(ooc_r["mp_gained"])
                        if isinstance(ooc_r.get("skill_progress"), dict):
                            synth_prog[a_uid_o] = dict(ooc_r["skill_progress"])
                        if isinstance(ooc_r.get("actor_status_effects"), list):
                            synth_status[a_uid_o] = list(ooc_r["actor_status_effects"])
                        _a_nm_o = str(((a.get("char") or {}).get("name") if isinstance(a.get("char"), dict) else "") or (party[0][0].get("name") if party else "") or "")
                        _cl_map_o = ooc_r.get("cleansed_by_target") or {}
                        if isinstance(_cl_map_o, dict) and _a_nm_o and _cl_map_o.get(_a_nm_o):
                            synth_cleansed[a_uid_o] = [str(c).strip().lower() for c in _cl_map_o[_a_nm_o] if c]
                        if ooc_r.get("resonance_scan_until_minute") is not None:
                            synth_scan = int(ooc_r["resonance_scan_until_minute"])
                        if ooc_r.get("scan_mode") == "immediate_reveal":
                            _sa_u = ooc_r.get("_staged_anomaly_updates") if isinstance(ooc_r.get("_staged_anomaly_updates"), dict) else {}
                            if isinstance(_sa_u.get("nearby_enemies"), list):
                                synth_enemies = [dict(e) if isinstance(e, dict) else e for e in _sa_u["nearby_enemies"]]
                            if isinstance(_sa_u.get("current_npcs"), list):
                                synth_npcs = [dict(n) if isinstance(n, dict) else n for n in _sa_u["current_npcs"]]
                            if isinstance(_sa_u.get("extra"), dict):
                                for _sek, _sev in _sa_u["extra"].items():
                                    if isinstance(_sev, list):
                                        synth_extra_anoms[_sek] = [dict(e) if isinstance(e, dict) else e for e in _sev]
                        for tu in (ooc_r.get("target_updates") or []):
                            if not isinstance(tu, dict):
                                continue
                            if tu.get("is_player") or (tu.get("user_id") is not None and int(tu["user_id"]) in party_uid_set):
                                tu_uid = int(tu.get("user_id") or a_uid_o)
                                if int(tu.get("temp_hp") or 0) > 0:
                                    synth_thp[tu_uid] = max(synth_thp.get(tu_uid, 0), int(tu["temp_hp"]))
                                if int(tu.get("hp_healed") or 0) > 0:
                                    synth_hp[tu_uid] = synth_hp.get(tu_uid, 0) + int(tu["hp_healed"])
                            else:
                                synth_companion_updates.append(tu)
                    outcome["_pre_turn_vitals"] = {
                        "_persisted_pre_turn": False,
                        "authorized_temp_hp_by_user": synth_thp,
                        "authorized_ooc_hp_by_user": synth_hp,
                        "consumable_mp_by_user": synth_mp,
                        "staged_ooc_skill_progress": synth_prog,
                        "staged_ooc_status_effects": synth_status,
                        "staged_ooc_cleansed_by_user": synth_cleansed,
                        "staged_ooc_companion_updates": synth_companion_updates,
                        "staged_resonance_scan_until_minute": synth_scan,
                        "staged_nearby_enemies": synth_enemies,
                        "staged_current_npcs": synth_npcs,
                        "staged_extra_anomaly_lists": synth_extra_anoms,
                    }

        _pv_ooc = outcome.get("_pre_turn_vitals") if isinstance(outcome, dict) else None
        if isinstance(_pv_ooc, dict) and not _pv_ooc.get("_persisted_pre_turn"):
            if _pv_ooc.get("staged_ooc_companion_updates"):
                if _apply_ooc_companion_updates_to_session(
                    session,
                    _pv_ooc["staged_ooc_companion_updates"],
                    session_id=session_id,
                    persist_db=False,
                ):
                    if isinstance(outcome.get("party_npcs"), list) and isinstance(session, dict) and isinstance(session.get("party_npcs"), list):
                        outcome["party_npcs"] = session["party_npcs"]
            for _sp_uid, _sp_prog in (_pv_ooc.get("staged_ooc_skill_progress") or {}).items():
                if _sp_uid and isinstance(_sp_prog, dict):
                    _matched_pc = next((c for c, _ in party if isinstance(c, dict) and int(c.get("user_id") or 0) == int(_sp_uid)), None)
                    db.set_skill_progress(
                        int(_sp_uid),
                        _sp_prog,
                        char=_matched_pc,
                        character_id=_matched_pc.get("id") if isinstance(_matched_pc, dict) else None,
                        session_id=session_id or None,
                    )
                    if isinstance(_matched_pc, dict):
                        _matched_pc["skill_progress"] = json.dumps(_sp_prog) if isinstance(_matched_pc.get("skill_progress"), str) else dict(_sp_prog)
            if _pv_ooc.get("staged_ooc_bestiary_scans"):
                for _bs_scan in _pv_ooc["staged_ooc_bestiary_scans"]:
                    if isinstance(_bs_scan, dict) and _bs_scan.get("species_id"):
                        db.record_bestiary_progress(
                            int(_bs_scan.get("session_id") or session_id),
                            _bs_scan.get("user_ids") or party_uids,
                            str(_bs_scan["species_id"]),
                            genre_family=str(_bs_scan.get("genre_family") or "fantasy"),
                            stage="analyzed",
                            tier_rank=max(1, int(_bs_scan.get("tier_rank") or 1)),
                            discovered_weaknesses=tuple(_bs_scan.get("discovered_weaknesses") or ()),
                            turn_number=_bs_scan.get("turn_number"),
                            increment_sighted=False,
                            conn=uow_conn,
                        )
            if _pv_ooc.get("staged_resonance_scan_until_minute") is not None:
                _scan_val = int(_pv_ooc["staged_resonance_scan_until_minute"])
                _deferred_apply_extra["resonance_scan_until_minute"] = _scan_val
                if isinstance(session, dict):
                    session["resonance_scan_until_minute"] = _scan_val
            if isinstance(_pv_ooc.get("staged_nearby_enemies"), list):
                _rev_enemies = [dict(e) if isinstance(e, dict) else e for e in _pv_ooc["staged_nearby_enemies"]]
                outcome["nearby_enemies"] = _rev_enemies
                if isinstance(session, dict):
                    session["nearby_enemies"] = _rev_enemies
            if isinstance(_pv_ooc.get("staged_current_npcs"), list):
                _rev_npcs = [dict(n) if isinstance(n, dict) else n for n in _pv_ooc["staged_current_npcs"]]
                _deferred_apply_cols["current_npcs"] = _rev_npcs
                outcome["npcs_present"] = _rev_npcs
                if isinstance(session, dict):
                    session["current_npcs"] = _rev_npcs
            for _ex_ak, _ex_av in (_pv_ooc.get("staged_extra_anomaly_lists") or {}).items():
                if _ex_ak and isinstance(_ex_av, list):
                    _copied_ex_av = [dict(e) if isinstance(e, dict) else e for e in _ex_av]
                    _deferred_apply_extra[_ex_ak] = _copied_ex_av
                    if isinstance(session, dict):
                        session[_ex_ak] = _copied_ex_av

        first_char_id = party[0][0]["id"] if party else 0
        first_char_name = party[0][0].get("name", "Player") if party else "Player"
        _staged_cons_hp_by_uid: dict[int, int] = {}
        _staged_cons_mp_by_uid: dict[int, int] = {}
        if isinstance(_pv_ooc, dict) and (
            _pv_ooc.get("staged_self_item_uses") or _pv_ooc.get("staged_share_consumables")
        ):
            from mechanics.items.consumables.usage import (
                apply_item_to_target as _apply_item_staged,
                share_consumable_with_target as _share_item_staged,
            )

            _has_unpersisted_ooc_spell = bool(
                not _pv_ooc.get("_persisted_pre_turn")
                and any(
                    (_pv_ooc.get(k) or {})
                    for k in (
                        "authorized_temp_hp_by_user",
                        "authorized_ooc_hp_by_user",
                        "consumable_mp_by_user",
                        "staged_ooc_skill_progress",
                        "staged_ooc_status_effects",
                    )
                )
            )
            _pre_staged_hp_mp: dict[int, tuple[int, int]] = {}
            for _p_c, _p_inv in party:
                if isinstance(_p_c, dict) and _p_c.get("user_id") is not None:
                    _pu_k = int(_p_c["user_id"])
                    _pre_staged_hp_mp[_pu_k] = (int(_p_c.get("hp", 0) or 0), int(_p_c.get("mp", 0) or 0))

            _touched_uids: set[int] = set()
            for _su in (_pv_ooc.get("staged_self_item_uses") or []):
                if not isinstance(_su, dict):
                    continue
                _su_uid = int(_su.get("user_id") or 0)
                _su_tuid = _su.get("target_user_id")
                _su_item = _su.get("item") if isinstance(_su.get("item"), dict) else {}
                if _su_uid and _su_item:
                    _apply_item_staged(
                        _su_uid,
                        _su_item,
                        str(_su.get("target_type") or "self"),
                        str(_su.get("target_name") or "self"),
                        session=session,
                        target_user_id=int(_su_tuid) if _su_tuid is not None else None,
                        mode="use",
                    )
                    _touched_uids.add(_su_uid)
                    if _su_tuid is not None:
                        _touched_uids.add(int(_su_tuid))
            for _sh in (_pv_ooc.get("staged_share_consumables") or []):
                if not isinstance(_sh, dict):
                    continue
                _sh_uid = int(_sh.get("user_id") or 0)
                _sh_tuid = _sh.get("target_user_id")
                _sh_item = _sh.get("item") if isinstance(_sh.get("item"), dict) else {}
                if _sh_uid and _sh_item:
                    _share_item_staged(
                        _sh_uid,
                        _sh_item,
                        str(_sh.get("target_type") or "npc"),
                        str(_sh.get("target_name") or "Companion"),
                        session=session,
                        target_user_id=int(_sh_tuid) if _sh_tuid is not None else None,
                    )
                    _touched_uids.add(_sh_uid)
                    if _sh_tuid is not None:
                        _touched_uids.add(int(_sh_tuid))
            if _touched_uids:
                for _p_c, _p_inv in party:
                    if isinstance(_p_c, dict) and _p_c.get("user_id") is not None and int(_p_c["user_id"]) in _touched_uids:
                        _pu_k = int(_p_c["user_id"])
                        _pre_h, _pre_m = _pre_staged_hp_mp.get(
                            _pu_k,
                            (int(_p_c.get("hp", 0) or 0), int(_p_c.get("mp", 0) or 0)),
                        )
                        _fresh_pc = (
                            db.get_character_by_id(_p_c["id"])
                            if _p_c.get("id")
                            else db.get_character(_pu_k, session_id=session_id)
                        )
                        if isinstance(_fresh_pc, dict):
                            _dh = max(0, int(_fresh_pc.get("hp", _pre_h) or 0) - _pre_h)
                            _dm = max(0, int(_fresh_pc.get("mp", _pre_m) or 0) - _pre_m)
                            if _dh > 0:
                                _staged_cons_hp_by_uid[_pu_k] = _staged_cons_hp_by_uid.get(_pu_k, 0) + _dh
                            if _dm > 0:
                                _staged_cons_mp_by_uid[_pu_k] = _staged_cons_mp_by_uid.get(_pu_k, 0) + _dm
                            for _fk in ("hp", "mp", "temp_hp", "status_effects"):
                                if _fk in _fresh_pc:
                                    _p_c[_fk] = _fresh_pc[_fk]
                            if (
                                isinstance(_pv_ooc.get("staged_ooc_status_effects"), dict)
                                and isinstance(_pv_ooc["staged_ooc_status_effects"].get(_pu_k), list)
                            ):
                                _raw_fresh_st = _fresh_pc.get("status_effects")
                                if isinstance(_raw_fresh_st, str):
                                    try:
                                        _parsed_fresh_st = json.loads(_raw_fresh_st)
                                    except Exception:
                                        _parsed_fresh_st = [_raw_fresh_st] if _raw_fresh_st else []
                                elif isinstance(_raw_fresh_st, list):
                                    _parsed_fresh_st = list(_raw_fresh_st)
                                else:
                                    _parsed_fresh_st = []

                                if _parsed_fresh_st:
                                    from mechanics.items.consumables.effects import apply_slotted_consumable_status as _merge_slotted_ooc

                                    _st_list_ooc = list(_pv_ooc["staged_ooc_status_effects"][_pu_k])
                                    _seen_ooc_names = {
                                        (str(s.get("name") if isinstance(s, dict) else s) or "").strip().lower()
                                        for s in _st_list_ooc
                                    }
                                    for _fs_item in _parsed_fresh_st:
                                        _fs_meta = _fs_item.get("metadata") if isinstance(_fs_item, dict) else None
                                        if isinstance(_fs_item, dict) and isinstance(_fs_meta, dict) and _fs_meta.get("consumable_slot"):
                                            _st_list_ooc, _ = _merge_slotted_ooc(_st_list_ooc, _fs_item)
                                            _seen_ooc_names = {
                                                (str(s.get("name") if isinstance(s, dict) else s) or "").strip().lower()
                                                for s in _st_list_ooc
                                            }
                                        else:
                                            _fs_nm = (str(_fs_item.get("name") if isinstance(_fs_item, dict) else _fs_item) or "").strip().lower()
                                            if _fs_nm and _fs_nm not in _seen_ooc_names:
                                                _st_list_ooc.append(_fs_item)
                                                _seen_ooc_names.add(_fs_nm)
                                    _pv_ooc["staged_ooc_status_effects"][_pu_k] = _st_list_ooc
                _pv_ooc["staged_self_item_uses"] = []
                _pv_ooc["staged_share_consumables"] = []

                _hp_rec = _pv_ooc.setdefault("consumable_hp_by_user", {})
                for _cu_id, _cu_dh in _staged_cons_hp_by_uid.items():
                    _hp_rec[_cu_id] = int(_hp_rec.get(_cu_id, 0) or 0) + int(_cu_dh)
                if not _has_unpersisted_ooc_spell:
                    _mp_rec = _pv_ooc.setdefault("consumable_mp_by_user", {})
                    for _cu_id, _cu_dm in _staged_cons_mp_by_uid.items():
                        _mp_rec[_cu_id] = int(_mp_rec.get(_cu_id, 0) or 0) + int(_cu_dm)
                    _pv_ooc["_persisted_pre_turn"] = True

        if (
            not is_combat
            and isinstance(outcome, dict)
            and isinstance(outcome.get("character_outcomes"), list)
            and isinstance(_pv_ooc, dict)
        ):
            _persisted_hp_to_strip: dict[int, int] = (
                {}
                if _pv_ooc.get("_persisted_pre_turn")
                else dict(_staged_cons_hp_by_uid)
            )
            _persisted_mp_to_strip: dict[int, int] = dict(_staged_cons_mp_by_uid)
            if _pv_ooc.get("_persisted_pre_turn"):
                for _mu_id, _mu_val in (_pv_ooc.get("consumable_mp_by_user") or {}).items():
                    try:
                        _mu_i = int(_mu_id)
                        _mv_i = max(0, int(_mu_val or 0))
                    except (TypeError, ValueError):
                        continue
                    if _mv_i > 0:
                        _persisted_mp_to_strip[_mu_i] = max(_persisted_mp_to_strip.get(_mu_i, 0), _mv_i)
            if _persisted_hp_to_strip or _persisted_mp_to_strip:
                _uid_by_char_name: dict[str, int] = {
                    str(_pc.get("name") or "").strip().lower(): int(_pc["user_id"])
                    for _pc, _ in party
                    if isinstance(_pc, dict) and _pc.get("name") and _pc.get("user_id") is not None
                }
                for _co_e in outcome["character_outcomes"]:
                    if not isinstance(_co_e, dict):
                        continue
                    _co_uid = _uid_by_char_name.get(str(_co_e.get("name") or "").strip().lower())
                    if _co_uid is None:
                        continue
                    _strip_h = int(_persisted_hp_to_strip.get(_co_uid, 0) or 0)
                    if _strip_h > 0:
                        try:
                            _raw_coh = int(_co_e.get("hp_change") or 0)
                        except (TypeError, ValueError):
                            _raw_coh = 0
                        if _raw_coh > 0:
                            _co_e["hp_change"] = max(0, _raw_coh - _strip_h)
                    _strip_m = int(_persisted_mp_to_strip.get(_co_uid, 0) or 0)
                    if _strip_m > 0:
                        try:
                            _raw_com = int(_co_e.get("mp_change") or 0)
                        except (TypeError, ValueError):
                            _raw_com = 0
                        if _raw_com > 0:
                            _co_e["mp_change"] = max(0, _raw_com - _strip_m)

        if not _is_sim_exit_turn and not _is_des_exit_turn:
            _reduce_vitals_and_inventory(session_id, session, party, outcome, mp_already_spent, scen_key, is_combat, items_gained_by_user, actions=actions, deferred_regen_targets=_deferred_regen_targets, deferred_tail_writes=deferred_tail_writes)
        if not _in_sim_turn and not _in_des_turn and isinstance(outcome, dict) and isinstance(outcome.get("_site_items_gained"), dict):
            for _suid, _sitems in outcome["_site_items_gained"].items():
                if _sitems:
                    items_gained_by_user.setdefault(int(_suid), []).extend(str(x) for x in _sitems if x)

        # ── Entity Contracts Post-Turn Toll, Lethal Overdraw, Breaches & Exorcisms ──
        if not _in_sim_turn and not _in_des_turn:
            _pact_sess_has_enemies = isinstance(session, dict) and ("nearby_enemies" in session)
            _pact_sess_enemies_snap = copy.deepcopy(session.get("nearby_enemies")) if _pact_sess_has_enemies else None
            _pact_out_keys = (
                "nearby_enemies",
                "_pact_turn_mutated",
                "_pact_notices",
                "_pact_ward_glass_blocked",
                "_pact_stage_directions",
            )
            _pact_out_snap = (
                {k: (k in outcome, copy.deepcopy(outcome.get(k))) for k in _pact_out_keys}
                if isinstance(outcome, dict)
                else {}
            )
            try:
                with db.savepoint(uow_conn, "sp_apply_pact_costs"):
                    from mechanics.magic.pacts import (
                        PACT_TURN_INTENTS,
                        evaluate_post_turn_pact_costs_and_breaches,
                        execute_pact_turn_intent,
                        get_patron_by_id,
                        is_entity_contracts_scenario,
                        spawn_wild_patron_boss,
                    )
                    if session_id and is_entity_contracts_scenario(scen_key):
                        _eff_pact_turn = resolve_target_turn(ctx, session, outcome)
                        _pact_dir_notes: list[str] = []
                        _first_uid_pact = int(party_uids[0]) if party_uids else 0
                        _first_char_pact = (
                            (party[0][0] if isinstance(party[0], (tuple, list)) else party[0])
                            if party
                            else {}
                        )
                        _party_chars_by_uid: dict[int, dict[str, Any]] = {}
                        for _pe_pact in (party or ()):
                            _pc_pact = _pe_pact[0] if isinstance(_pe_pact, (tuple, list)) and _pe_pact else _pe_pact
                            if isinstance(_pc_pact, dict):
                                _puid_raw = _pc_pact.get("user_id")
                                if _puid_raw is None and isinstance(_pe_pact, (tuple, list)) and len(_pe_pact) > 1:
                                    _puid_raw = _pe_pact[1]
                                try:
                                    _puid_int = int(_puid_raw or 0)
                                except (TypeError, ValueError):
                                    _puid_int = 0
                                if _puid_int:
                                    _party_chars_by_uid[_puid_int] = _pc_pact
                        for _p_act in (actions or ()):
                            if not isinstance(_p_act, dict):
                                continue
                            try:
                                _act_uid_pact = int(_p_act.get("user_id") or _first_uid_pact or 0)
                            except (TypeError, ValueError):
                                _act_uid_pact = _first_uid_pact
                            _act_char_pact = _party_chars_by_uid.get(_act_uid_pact) or _first_char_pact
                            _p_int = str(_p_act.get("intent") or "").strip().lower()
                            if _p_int in PACT_TURN_INTENTS and _act_uid_pact and _p_act.get("patron_id"):
                                _pact_res = execute_pact_turn_intent(
                                    int(session_id),
                                    _act_uid_pact,
                                    session if isinstance(session, dict) else {},
                                    dict(_act_char_pact or {}),
                                    _p_act,
                                    turn_number=_eff_pact_turn,
                                    conn=uow_conn,
                                    outcome=outcome if isinstance(outcome, dict) else None,
                                )
                                if _pact_res.get("spawned_exorcism_boss") and isinstance(outcome, dict):
                                    outcome["nearby_enemies"] = list(session.get("nearby_enemies") or [])
                                if _pact_res.get("stage_direction"):
                                    _pact_dir_notes.append(str(_pact_res["stage_direction"]))
                                if isinstance(outcome, dict):
                                    outcome["_pact_turn_mutated"] = True
                                    if _pact_res.get("message"):
                                        outcome.setdefault("_pact_notices", []).append(str(_pact_res["message"]))
                            elif _p_int == "pact_ward_glass_blocked" and isinstance(outcome, dict):
                                outcome["_pact_ward_glass_blocked"] = True
                                _pact_dir_notes.append(
                                    "[CONTAINMENT WARD-GLASS]: The reinforced barrier absorbs the blow effortlessly; the entity behind the glass remains unharmed."
                                )
                            elif _p_int == "pact_provoke_wild" and _p_act.get("patron_id"):
                                _wp = get_patron_by_id(
                                    str(_p_act["patron_id"]),
                                    scenario_or_key=scen_key,
                                    contained_records=list((session or {}).get("contained_anomalies_log") or []),
                                )
                                if _wp and isinstance(session, dict):
                                    spawn_wild_patron_boss(
                                        int(session_id), session, dict(_act_char_pact or {}), _wp,
                                    )
                                    if isinstance(outcome, dict):
                                        outcome["nearby_enemies"] = list(session.get("nearby_enemies") or [])
                                    _pact_dir_notes.append(
                                        f"[PATRON PROVOKED]: Enraged at the assault inside its dwelling, {_wp.get('display_name', 'the entity')} manifests in full combat fury!"
                                    )
                        evaluate_post_turn_pact_costs_and_breaches(
                            int(session_id),
                            session if isinstance(session, dict) else {},
                            party,
                            outcome if isinstance(outcome, dict) else {},
                            actions,
                            turn_number=_eff_pact_turn,
                            conn=uow_conn,
                            defer_intimate_tithe_check=True,
                        )
                        if _pact_dir_notes and isinstance(outcome, dict):
                            outcome["_pact_stage_directions"] = _pact_dir_notes
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _pact_err:
                if isinstance(session, dict):
                    if _pact_sess_has_enemies:
                        session["nearby_enemies"] = _pact_sess_enemies_snap
                    else:
                        session.pop("nearby_enemies", None)
                if isinstance(outcome, dict):
                    for _pk_r, (_pk_present, _pk_val) in _pact_out_snap.items():
                        if _pk_present:
                            outcome[_pk_r] = _pk_val
                        else:
                            outcome.pop(_pk_r, None)
                log.warning("Failed evaluating post-turn Entity Contracts: %s", _pact_err)

        # ── 0-HP Recovery: Anomalous Extraction OR D8 Non-Combat Hazard Knockout ──
        if not _in_sim_turn and not _in_des_turn:
            try:
                with db.savepoint(uow_conn, "sp_apply_zero_hp_recovery"):
                    from content import scenario_data
                    _recovery_chars_by_uid: dict[int, dict] = {}
                    def _load_recovery_char(uid_val: Any) -> Optional[dict]:
                        u_int = int(uid_val)
                        ch = _recovery_chars_by_uid.get(u_int)
                        if ch is None:
                            ch = db.get_character(u_int, session_id=session_id)
                            if isinstance(ch, dict):
                                _recovery_chars_by_uid[u_int] = ch
                        return ch

                    if party_uids and session_id and (
                        scenario_data.is_anomalous_incursions_scenario(scen_key)
                        or (not is_combat and not scenario_data.is_non_combat_scenario(scen_key))
                    ):
                        if not scenario_data.is_anomalous_incursions_scenario(scen_key):
                            for _pm_e in (party or ()):
                                _pc_e = _pm_e[0] if isinstance(_pm_e, (tuple, list)) and _pm_e else _pm_e
                                if isinstance(_pc_e, dict) and _pc_e.get("user_id") is not None:
                                    _recovery_chars_by_uid[int(_pc_e["user_id"])] = _pc_e
                        if scenario_data.is_anomalous_incursions_scenario(scen_key) or any(
                            int(_pu) not in _recovery_chars_by_uid for _pu in party_uids
                        ):
                            for _sc in (db.get_session_characters(session_id) or []):
                                if isinstance(_sc, dict) and _sc.get("user_id") is not None:
                                    _recovery_chars_by_uid[int(_sc["user_id"])] = _sc

                    if scenario_data.is_anomalous_incursions_scenario(scen_key) and party_uids and not (isinstance(outcome, dict) and outcome.get("_anomalous_extracted")):
                        downed_uids = [
                            u for u in party_uids
                            if int((_load_recovery_char(u) or {}).get("hp", 1) or 0) <= 0
                        ]
                        if downed_uids:
                            from mechanics.world.events.anomalous import resolve_anomalous_emergency_extraction
                            primary_downed_uid = downed_uids[0]
                            ext_res = resolve_anomalous_emergency_extraction(session_id, primary_downed_uid)
                            for extra_uid in downed_uids[1:]:
                                p_ch = _load_recovery_char(extra_uid)
                                if p_ch and int(p_ch.get("hp", 1) or 0) <= 0:
                                    t_hp = max(1, int(p_ch.get("max_hp", 20) or 20) // 2)
                                    t_mp = max(1, int(p_ch.get("max_mp", 10) or 10) // 2)
                                    db.apply_hp_mp_delta(
                                        extra_uid,
                                        hp_delta=max(0, t_hp - int(p_ch.get("hp", 0) or 0)),
                                        mp_delta=max(0, t_mp - int(p_ch.get("mp", 0) or 0)),
                                    )
                            if ext_res.get("extracted") and isinstance(outcome, dict):
                                outcome["_anomalous_extracted"] = True
                                outcome["_anomalous_extraction_vitals_persisted"] = True
                                outcome["location"] = ext_res["destination_location"]
                                outcome["current_node_id"] = ext_res["destination_node_id"]
                                outcome["focal_point"] = None
                                outcome["nearby_enemies"] = []
                                outcome["npcs_present"] = []
                                ext_note = ext_res.get("narrative", "")
                                if ext_note:
                                    outcome["outcome_narrative"] = f"{outcome.get('outcome_narrative', '')}\n\n{ext_note}".strip()
                                rec_choices = [
                                    {"label": "Check medical telemetry and stabilize your psychic resonance", "stat": "END", "requirement": 4, "mp_cost": 0, "_server_stamped": True},
                                    {"label": "Review field logs and inspect your tactical loadout", "stat": "PER", "requirement": 4, "mp_cost": 0, "_server_stamped": True},
                                    {"label": "Debrief with triage staff before redeploying to the breach", "stat": "CHA", "requirement": 4, "mp_cost": 0, "_server_stamped": True},
                                ]
                                outcome.pop("_hybrid_choices_built", None)
                                outcome["choices"] = rec_choices
                                outcome["next_choices"] = rec_choices
                                session = db.get_session(session_id) or session
                    elif (
                        not is_combat
                        and not scenario_data.is_non_combat_scenario(scen_key)
                        and party_uids
                        and isinstance(outcome, dict)
                        and not outcome.get("_party_defeated_notice")
                    ):
                        downed_chars = []
                        for p_uid in party_uids:
                            f_ch = _load_recovery_char(p_uid)
                            if f_ch and int(f_ch.get("hp", 1) or 0) <= 0:
                                downed_chars.append(f_ch)
                        if downed_chars:
                            for d_ch in downed_chars:
                                d_uid = d_ch["user_id"]
                                d_max_hp = max(1, int(d_ch.get("max_hp", 30) or 30))
                                revive_hp = max(1, d_max_hp // 2)
                                cur_hp = int(d_ch.get("hp", 0) or 0)
                                db.apply_hp_mp_delta(d_uid, hp_delta=max(1, revive_hp - cur_hp))
                                cur_effs = db.get_status_effects(d_uid)
                                if "Exhausted / Recovering" not in cur_effs:
                                    cur_effs.append("Exhausted / Recovering")
                                db.set_status_effects(d_uid, cur_effs)
                            if session_id:
                                from mechanics.system.time_engine import advance_time
                                ko_time = advance_time(session_id, 60, party_uids=party_uids)
                                outcome["_time_info"] = ko_time
                                session = db.get_session(session_id) or session
                            outcome["_party_defeated_notice"] = (
                                "💀 **Knocked Out!** Overwhelmed by severe physical hazards, you collapsed unconscious—awakening an hour later, battered and stabilized."
                            )
                            ko_choices = [
                                {"label": "Rest and recuperate from your injuries", "stat": "END", "requirement": 4, "mp_cost": 0, "_server_stamped": True},
                                {"label": "Assess your surroundings and check equipment", "stat": "PER", "requirement": 4, "mp_cost": 0, "_server_stamped": True},
                                {"label": "Consult with companions about what happened", "stat": "CHA", "requirement": 4, "mp_cost": 0, "_server_stamped": True},
                            ]
                            outcome.pop("_hybrid_choices_built", None)
                            outcome["choices"] = ko_choices
                            outcome["next_choices"] = ko_choices
            except Exception as e:
                log.warning("Failed 0-HP recovery check: %s", e)

        if not _in_sim_turn:
            if not _in_des_turn:
                _reduce_media_capture(session_id, session, party, outcome, actions, scen_key, items_gained_by_user)
                _reduce_entities_and_gifts(session_id, session, outcome, party, actions, is_combat, scen_key, deferred_regen_targets=_deferred_regen_targets)
            if not _is_des_exit_turn:
                _social_actions = [
                    _sa for _sa in (actions or ())
                    if not (
                        isinstance(_sa, dict)
                        and (
                            str(_sa.get("intent") or "").strip().lower() == "share_consumable"
                            or str(_sa.get("sub_intent") or "").strip().lower() in ("share_consumable", "covert_dose", "force_consume")
                        )
                    )
                ]
                _reduce_social_and_milestones(
                    session_id,
                    session,
                    party,
                    outcome,
                    _social_actions,
                    scen_key,
                    items_gained_by_user,
                    first_char_id,
                    first_char_name,
                    snapshot_db=False,
                    deferred_tail_writes=deferred_tail_writes,
                )
                if not _in_sim_turn and not _in_des_turn and session_id:
                    try:
                        with db.savepoint(uow_conn, "sp_apply_post_social_pact_tithes"):
                            from mechanics.magic.pacts import (
                                is_entity_contracts_scenario as _is_ec_ps,
                                settle_post_social_intimate_pact_tithes,
                            )
                            if _is_ec_ps(scen_key):
                                _eff_ps_turn = resolve_target_turn(ctx, session, outcome)
                                settle_post_social_intimate_pact_tithes(
                                    int(session_id),
                                    session if isinstance(session, dict) else {},
                                    party,
                                    outcome if isinstance(outcome, dict) else {},
                                    turn_number=_eff_ps_turn,
                                    conn=uow_conn,
                                )
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception as _ps_pact_err:
                        log.warning("Failed settling post-social intimate pact tithes: %s", _ps_pact_err)
            if not _in_des_turn:
                _reduce_factions(session_id, session, outcome, party, first_char_id)
                _reduce_deterministic_waypoints(session_id, session, outcome, party_uids, actions, ctx=ctx)
                if isinstance(outcome, dict) and session_id:
                    _raw_adv = list(outcome.get("_quests_advanced_this_turn") or [])
                    if ctx is not None:
                        _raw_adv.extend(ctx.world_stage.just_advanced_quest_ids)
                    _just_adv_qids = list(dict.fromkeys(str(q) for q in _raw_adv if q))
                    if ctx is not None:
                        ctx.world_stage.just_advanced_quest_ids = list(_just_adv_qids)
                    if isinstance(session, dict):
                        session["_just_advanced_quest_ids"] = _just_adv_qids
                    _adv_q_dump = json.dumps(_just_adv_qids, sort_keys=True, default=str)
                    if _adv_q_dump != _orig_sess_dumps.get("_just_advanced_quest_ids"):
                        _deferred_apply_extra["_just_advanced_quest_ids"] = _just_adv_qids
        _reduce_physical_state_and_memories(session_id, session, outcome, party, scen_key, actions, ctx=ctx, deferred_tail_writes=deferred_tail_writes)
        if session_id and isinstance(session, dict):
            try:
                from mechanics.system.calendar_context import sync_scene_outdoor_wetness

                _sess_wet_post = dict(session)
                _prev_node_w = _sess_wet_post.get("current_world_node")
                _prev_nid_w = str(_prev_node_w.get("node_id") or "").strip() if isinstance(_prev_node_w, dict) else ""
                _new_nid_w = str(outcome.get("current_node_id") or "").strip()
                if outcome.get("location"):
                    _sess_wet_post["current_location"] = outcome["location"]
                if _new_nid_w:
                    _sess_wet_post["current_node_id"] = outcome["current_node_id"]
                if (_new_nid_w and _new_nid_w != _prev_nid_w) or (
                    outcome.get("location")
                    and str(outcome["location"]).strip() != str(session.get("current_location") or "").strip()
                ):
                    _sess_wet_post.pop("current_world_node", None)
                    _sess_wet_post.pop("active_realm_id", None)
                    _sess_wet_post.pop("weather", None)
                _post_npcs_w = (
                    outcome.get("npcs_present")
                    if isinstance(outcome.get("npcs_present"), list)
                    else session.get("current_npcs")
                )
                _wet_phys = outcome.get("_physical_state")
                if not isinstance(_wet_phys, dict) and ctx is not None:
                    _w_st_p = getattr(getattr(ctx, "world_stage", None), "physical_state", None)
                    if isinstance(_w_st_p, dict):
                        _wet_phys = _w_st_p
                _wet_nodes = None
                if ctx is not None:
                    _sg = getattr(ctx, "spatial_graph", None)
                    _nbid = getattr(_sg, "nodes_by_id", None) if _sg is not None else None
                    if isinstance(_nbid, dict) and _nbid:
                        _wet_nodes = list(_nbid.values())
                _wet_res = sync_scene_outdoor_wetness(
                    int(session_id),
                    _sess_wet_post,
                    party=party,
                    present_npcs=_post_npcs_w,
                    physical_state=_wet_phys if isinstance(_wet_phys, dict) else None,
                    nodes=_wet_nodes,
                    in_combat=bool(is_combat),
                    persist_db=(deferred_tail_writes is None),
                )
                if deferred_tail_writes is not None and _wet_res.get("changed") and isinstance(_wet_res.get("physical_state"), dict):
                    _upd_wet_phys = _wet_res["physical_state"]
                    outcome["_physical_state"] = _upd_wet_phys
                    if ctx is not None and getattr(ctx, "world_stage", None) is not None:
                        ctx.world_stage.physical_state = _upd_wet_phys
                    session["physical_state"] = _upd_wet_phys
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _wet_post_err:
                log.debug("Post-turn outdoor wetness sync skipped: %s", _wet_post_err)
        if not outcome.get("_b17_neutralized"):
            _b17_killed = list(outcome.get("deceased_characters") or []) + list(outcome.get("dead_enemies") or [])
            _b17_ko = list(outcome.get("ko_characters") or [])
            if _b17_killed or _b17_ko:
                from mechanics.social.epistemic.epistemic_engine import neutralize_witnesses_from_combat_or_skill
                neutralize_witnesses_from_combat_or_skill(
                    session_id,
                    defeated_npcs=_b17_ko,
                    killed_npcs=_b17_killed,
                    present_witnesses=session.get("npcs") or [],
                    turn=int(session.get("turn_count") or 0),
                    location_node_id=str(session.get("current_node_id") or session.get("location") or ""),
                    mode="combat",
                )
                outcome["_b17_neutralized"] = True
            elif session_id and actions:
                _wipe_targets: list[str] = []
                _wipe_mode = ""
                for _act in actions:
                    if not isinstance(_act, dict):
                        continue
                    _st_a = str(_act.get("stat") or "NONE").upper()
                    if not is_check_success(_act.get("check"), default_if_none=(_st_a in ("NONE", "FREE"))):
                        continue
                    _sp_id = str(_act.get("spell_id") or "").strip().lower()
                    _sub_i = str(_act.get("sub_intent") or "").strip().lower()
                    _lbl_a = str(_act.get("label") or _act.get("action") or "").strip().lower()
                    _pact_meta = _act.get("_pact_cast_meta") if isinstance(_act.get("_pact_cast_meta"), dict) else {}
                    _is_pact = bool(_act.get("is_pact_skill") or _sp_id.startswith("pact_") or _pact_meta.get("patron_id"))
                    _patron_suppresses = False
                    if _is_pact and _pact_meta.get("patron_id"):
                        try:
                            from mechanics.magic.pacts import get_patron_by_id
                            _pat_obj = get_patron_by_id(str(_pact_meta["patron_id"]), scenario_or_key=scen_key)
                            _patron_suppresses = bool(((_pat_obj or {}).get("field_utility") or {}).get("suppresses_witness_heat"))
                        except Exception:
                            _patron_suppresses = False
                    _is_skill_wipe = (
                        _sub_i in ("memory_wipe", "patron_suppress_rumor", "scrub_witness")
                        or any(
                            tok in _sp_id or tok in _lbl_a
                            for tok in (
                                "obliviate", "memory_wipe", "wipe_memory", "mind_wipe", "memory_burn",
                                "neural_wipe", "scrub_witness", "forensic_erasure", "lye_fog",
                                "suppress_rumor", "erase witness", "wipe witness",
                            )
                        )
                    )
                    if not (_patron_suppresses or _is_skill_wipe):
                        continue
                    _wipe_mode = "pact" if (_is_pact or _patron_suppresses or _sub_i == "patron_suppress_rumor") else "skill"
                    _tgt_w = str(_act.get("target_npc") or "").strip().lower().replace(" ", "_")
                    if _tgt_w:
                        _wipe_targets.append(_tgt_w)
                    else:
                        for _sn in (session.get("npcs") or []):
                            if isinstance(_sn, dict):
                                _sk = str(_sn.get("person_key") or _sn.get("npc_id") or _sn.get("name") or "").strip().lower().replace(" ", "_")
                                if _sk:
                                    _wipe_targets.append(_sk)
                if _wipe_targets:
                    from mechanics.social.epistemic.epistemic_engine import neutralize_witnesses_from_combat_or_skill
                    neutralize_witnesses_from_combat_or_skill(
                        session_id,
                        defeated_npcs=[],
                        killed_npcs=list(dict.fromkeys(_wipe_targets)),
                        present_witnesses=[],
                        turn=int(session.get("turn_count") or 0),
                        location_node_id=str(session.get("current_node_id") or session.get("location") or ""),
                        mode=_wipe_mode or "skill",
                    )
                    outcome["_b17_neutralized"] = True

        # ── D16 Atomic Commit: Stealth Persistence, Spatial Reset & 100% Escalation ──
        try:
            with db.savepoint(uow_conn, "sp_apply_stealth_outcome"):
                from mechanics.stealth import reduce_stealth_turn_outcome
                reduce_stealth_turn_outcome(session_id, session, party, outcome, actions, scen_key, is_combat)
        except Exception as _st_e:
            log.warning("Failed reducing stealth turn outcome: %s", _st_e)

        # ── D3 Atomic Commit Step 4: Staged Scene Residue & Prop Deltas ───────
        if isinstance(outcome, dict) and isinstance(outcome.get("_staged_scene_residue"), dict) and session_id:
            sr_info = outcome["_staged_scene_residue"]
            sr_nid = str(sr_info.get("node_id") or "").strip()
            sr_dep_nid = str(sr_info.get("departed_node_id") or "").strip()
            if sr_nid or sr_dep_nid:
                try:
                    with db.savepoint(uow_conn, "sp_apply_scene_residue"):
                        _snap_turn_cnt = int((session or {}).get("turn_count") or 0)
                        for _snap_nid in (sr_nid, sr_dep_nid):
                            if _snap_nid:
                                db.ensure_turn_node_props_snapshot(
                                    session_id,
                                    _snap_turn_cnt,
                                    _snap_nid,
                                    conn=uow_conn,
                                )
                        from mechanics.world.locations.access_gate import record_turn_scene_residue
                        record_turn_scene_residue(
                            session_id,
                            sr_nid,
                            session or {},
                            outcome,
                            actions,
                            unlocked_by=str(sr_info.get("unlocked_by") or ""),
                            departed_node_id=sr_dep_nid,
                        )
                        if ctx is not None:
                            ctx.invalidate("spatial_graph")
                except Exception as _sr_e:
                    log.warning("Failed recording turn scene residue: %s", _sr_e)
        if isinstance(session, dict) and session_id:
            try:
                from mechanics.items.consumables.usage import hydrate_session_npc_consumable_statuses

                hydrate_session_npc_consumable_statuses(session)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _hyd_post_err:
                log.debug("Post-outcome NPC consumable status hydration skipped: %s", _hyd_post_err)
        # ── Nearby Enemies & Player Resonance Pips Persistence ──
        _combined_sess_upd: dict[str, Any] = {}
        if isinstance(outcome, dict) and session_id:
            sess_updates: dict[str, Any] = {}
            if "nearby_enemies" in outcome and outcome["nearby_enemies"] is not None:
                sess_updates["nearby_enemies"] = outcome["nearby_enemies"]
            if "party_npcs" in outcome and outcome["party_npcs"] is not None:
                sess_updates["party_npcs"] = outcome["party_npcs"]
            elif isinstance(session, dict) and "party_npcs" in session and session["party_npcs"] is not None:
                sess_updates["party_npcs"] = session["party_npcs"]
            if "player_resonance_pips" in outcome and outcome["player_resonance_pips"] is not None:
                sess_updates.setdefault("extra", {})["player_resonance_pips"] = outcome["player_resonance_pips"]
            # Phase 3 Combat Evolution: Persist Threat Ledger & Boss Telegraph
            if isinstance(session, dict):
                if "combat_threat_ledger" in session and session["combat_threat_ledger"] is not None:
                    sess_updates["combat_threat_ledger"] = session["combat_threat_ledger"]
                if "combat_boss_telegraph" in session and session["combat_boss_telegraph"] is not None:
                    sess_updates["combat_boss_telegraph"] = session["combat_boss_telegraph"]
                if isinstance(session.get("scene_stage_state"), dict):
                    sess_updates.setdefault("extra", {})["scene_stage_state"] = session["scene_stage_state"]
            if isinstance(outcome, dict):
                if "combat_threat_ledger" in outcome and outcome["combat_threat_ledger"] is not None:
                    sess_updates["combat_threat_ledger"] = outcome["combat_threat_ledger"]
                if "combat_boss_telegraph" in outcome and outcome["combat_boss_telegraph"] is not None:
                    sess_updates["combat_boss_telegraph"] = outcome["combat_boss_telegraph"]
            _has_outcome_q_enc = isinstance(outcome, dict) and "_active_quest_encounter" in outcome
            if _has_outcome_q_enc:
                _act_q_enc = outcome.get("_active_quest_encounter")
                if ctx is not None:
                    ctx.combat.active_quest_encounter = _act_q_enc if isinstance(_act_q_enc, dict) else None
            else:
                _act_q_enc = ctx.combat.active_quest_encounter if ctx is not None and ctx.combat.active_quest_encounter else None
            if _act_q_enc:
                sess_updates.setdefault("extra", {})["_active_quest_encounter"] = _act_q_enc
            elif _has_outcome_q_enc:
                sess_updates.setdefault("extra", {})["_active_quest_encounter"] = None
            if _deferred_apply_cols:
                for _dc_k, _dc_v in _deferred_apply_cols.items():
                    if _dc_k not in sess_updates:
                        if _dc_k in _orig_sess_dumps and json.dumps(_dc_v, sort_keys=True, default=str) == _orig_sess_dumps[_dc_k]:
                            continue
                        sess_updates[_dc_k] = _dc_v
            if _deferred_apply_extra:
                sess_updates.setdefault("extra", {}).update(_deferred_apply_extra)
            for _sk_cmp in ("nearby_enemies", "party_npcs", "combat_threat_ledger", "combat_boss_telegraph"):
                if (
                    _sk_cmp in sess_updates
                    and _sk_cmp in _orig_sess_dumps
                    and json.dumps(sess_updates[_sk_cmp], sort_keys=True, default=str) == _orig_sess_dumps[_sk_cmp]
                ):
                    sess_updates.pop(_sk_cmp, None)
            if isinstance(sess_updates.get("extra"), dict):
                for _ek_cmp, _ev_cmp in list(sess_updates["extra"].items()):
                    if (
                        _ek_cmp in _orig_sess_dumps
                        and json.dumps(_ev_cmp, sort_keys=True, default=str) == _orig_sess_dumps[_ek_cmp]
                    ):
                        sess_updates["extra"].pop(_ek_cmp, None)
                if not sess_updates["extra"]:
                    sess_updates.pop("extra", None)
            _combined_sess_upd = sess_updates
        elif session_id and (_deferred_apply_extra or _deferred_apply_cols):
            _combined_sess_upd = dict(_deferred_apply_cols)
            if _deferred_apply_extra:
                _combined_sess_upd["extra"] = dict(_deferred_apply_extra)

        if _combined_sess_upd and isinstance(session, dict):
            for _ms_k, _ms_v in _combined_sess_upd.items():
                if _ms_k == "extra" and isinstance(_ms_v, dict):
                    for _me_k, _me_v in _ms_v.items():
                        if _me_v is None:
                            session.pop(_me_k, None)
                        else:
                            session[_me_k] = _me_v
                else:
                    session[_ms_k] = _ms_v

        if deferred_tail_writes is not None:
            if _deferred_regen_targets:
                deferred_tail_writes.append(("regen", list(_deferred_regen_targets)))
            if _combined_sess_upd and session_id:
                deferred_tail_writes.append(("sess_updates", (session_id, _combined_sess_upd)))
        else:
            for _rg_uid, _rg_sid, _rg_cid in _deferred_regen_targets:
                if _rg_sid is not None or _rg_cid is not None:
                    db.apply_turn_regen(_rg_uid, session_id=_rg_sid, character_id=_rg_cid)
                else:
                    db.apply_turn_regen(_rg_uid)
            if _combined_sess_upd and session_id:
                try:
                    with db.savepoint(uow_conn, "sp_apply_sess_updates"):
                        db.update_session(session_id, **_combined_sess_upd)
                except Exception as _ne_e:
                    log.warning("Failed committing nearby_enemies / player_resonance_pips: %s", _ne_e)
        if session_id and not defer_social_snapshot:
            try:
                with db.savepoint(uow_conn, "sp_apply_v50_social_snap"):
                    db.snapshot_session_social_state_for_turn(
                        session_id, _resolve_current_turn_1based(session, outcome)
                    )
            except Exception as _v50_snap_err:
                log.warning("Deferred v50 social snapshot failed: %s", _v50_snap_err)

    if ctx is not None and isinstance(outcome, dict):
        ctx.notices.apply_to_outcome(outcome)
    # ── Background Digest Trigger ────────────────────────────────────────────
    # Schedule a non-blocking arc digest if an arc boundary was crossed this
    # turn (zone travel, dialogue exit, sub-quest completion, or history full).
    # This runs AFTER all DB writes so the digest captures a fully-committed state.
    try:
        session_for_digest = session or db.get_session(session_id)
        if session_for_digest:
            from mechanics.system.memory.digest import fire_digest_if_needed
            fire_digest_if_needed(
                session=session_for_digest,
                actions=actions or [],
                outcome=outcome,
                history_to_archive=session_for_digest.get("history") or [],
            )
    except Exception:
        pass  # digest is best-effort - never block the turn response

    try:
        from services.examine_service import invalidate_examine_cache
        invalidate_examine_cache(int(session_id))
    except Exception:
        pass

    return items_gained_by_user

def push_history(history: list, entry: str, limit: int | None = None) -> list:
    """
    Appends a new turn narrative to the session history.
    The default limit is RAW_HISTORY_LIMIT (4) from mechanics.system.memory.digest.
    """
    from mechanics.system.memory.digest import RAW_HISTORY_LIMIT
    
    if limit is None:
        limit = RAW_HISTORY_LIMIT
        
    # Anti-cliche filtering
    if hasattr(game_engine, 'sanitize_comparative_cliches'):
        entry = game_engine.sanitize_comparative_cliches(entry)
    
    # De-echoing: don't push identical back-to-back entries
    if history and history[-1] == entry:
        return history
        
    new_hist = history + [entry]
    if len(new_hist) > limit:
        new_hist = new_hist[-limit:]
    return new_hist



from .reducers import _reduce_quests_and_waypoints, _reduce_vitals_and_inventory, _reduce_factions, _reduce_deterministic_waypoints, _reduce_physical_state_and_memories, _reduce_entities_and_gifts, _reduce_media_capture, _resolve_current_turn_1based
from .social import _reduce_social_and_milestones
