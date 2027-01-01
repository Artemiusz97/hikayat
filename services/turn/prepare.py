from __future__ import annotations

import json
import math
import random
import re
import time
import db
from db import adb
import game_engine
import llm_client
import localization
from content import scenario_data
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.world.locations.seeds import get_detailed_node_props
from models.llm_schemas import _coerce_prop_action, _coerce_target_prop_slug
from typing import Any, Dict, List, Mapping, Optional, Sequence
from .models import _get_turn_service, get_active_turn_timer, log, logger


_ROMANTIC_CHILD_GUARD_INTENTS = frozenset({
    "date_invite",
    "romantic_confession",
    "affection_touch",
    "intimate_act",
})
_ROMANTIC_CHILD_GUARD_CATS = frozenset({
    "date_invite",
    "romantic_confession",
    "affection",
    "affection_touch",
    "intimate_act",
})
_ROMANTIC_CHILD_GUARD_SUB_INTENTS = frozenset({
    "kiss", "foreplay", "manual_give", "manual_receive", "manual_mutual",
    "oral_give", "oral_receive", "oral_mutual", "intercourse",
    "anal_give", "anal_receive", "anal_mutual", "date", "confession",
    "date_invite", "romantic_confession",
})


def _is_romantic_child_guard_trigger(intent: Any, category: Any, sub_intent: Any) -> bool:
    """Return True when an action's intent, category, or sub_intent denotes romantic/intimate pursuit."""
    return (
        str(intent or "").strip().lower() in _ROMANTIC_CHILD_GUARD_INTENTS
        or str(category or "").strip().lower() in _ROMANTIC_CHILD_GUARD_CATS
        or str(sub_intent or "").strip().lower() in _ROMANTIC_CHILD_GUARD_SUB_INTENTS
    )


def _safe_minute(val: Any, default: int = 480) -> int:
    """Safely parses a minute value, preserving `0` (midnight) while handling None or empty strings."""
    if val is None or (isinstance(val, str) and not val.strip()):
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


_STAT_CHECK_EDGE_KEYS: Dict[str, frozenset[str]] = {
    "STR": frozenset({"athletics", "pe", "physical_club", "bold", "physical_presence", "intimidate", "intimidation"}),
    "AGI": frozenset({"nimble_banter", "timing", "quick_escape", "curfew_evasion", "flee", "stealth", "disengagement"}),
    "END": frozenset({"composure", "pushback", "anti_coercion"}),
    "INT": frozenset({"clue", "research", "exam", "academic", "debate", "deduction"}),
    "PER": frozenset({"PER", "detail", "examine", "lie_detect", "call_bluff", "vibe_read", "read_intent"}),
    "CHA": frozenset({"persuade", "charm", "bluff", "social", "barter", "leadership", "clear_the_air"}),
    "LUK": frozenset({"LUK", "wildcard"}),
}


def resolve_choice_check_edge(
    choice: Mapping[str, Any],
    stat_key: str,
    check_edges: Mapping[str, int] | None,
    *,
    extra_category: str = "",
) -> int:
    """Resolve the active breakpoint/Apex check edge applicable to a choice without double-counting aliases."""
    if not isinstance(check_edges, Mapping) or not check_edges:
        return 0
    allowed = _STAT_CHECK_EDGE_KEYS.get(stat_key, frozenset())
    if not allowed:
        return 0
    tags: set[str] = {stat_key}
    for fld in (
        "intent",
        "sub_intent",
        "action_category",
        "category",
        "social_category",
        "prop_action",
        "choice_type",
    ):
        raw_v = str(choice.get(fld) or "").strip().lower()
        if raw_v:
            tags.add(raw_v)
    if extra_category:
        tags.add(str(extra_category).strip().lower())
    if (
        str(choice.get("action_category") or "").strip().lower() in ("social", "dialogue")
        or str(choice.get("category") or "").strip().lower() in ("social", "dialogue")
        or bool(choice.get("social_category"))
        or str(choice.get("intent") or "").strip().lower().startswith("social")
    ):
        tags.add("social")
    if choice.get("is_quest_action") or choice.get("quest_id"):
        tags.add("clue")
    if (
        str(choice.get("prop_action") or "").strip().lower() in ("examine", "inspect", "search", "investigate")
        or str(choice.get("intent") or "").strip().lower() in ("examine", "investigate")
    ):
        tags.add("examine")
        tags.add("detail")
    if choice.get("is_stealth"):
        tags.add("stealth")
    matched = [int(check_edges[k]) for k in tags if k in allowed and k in check_edges]
    return max(matched) if matched else 0


async def _find_first_child_npc_target(
    session_obj: dict[str, Any] | None,
    candidates: list[str] | tuple[str, ...],
    char_id_val: int,
    scen_str: str,
) -> str | None:
    """Returns the first candidate NPC name confirmed to be a child, batching DB fallbacks into one ReadUnitOfWork."""
    clean_cands: List[str] = []
    seen_cands: set[str] = set()
    for cand in (candidates or ()):
        clean_nm = str(cand or "").strip()
        if not clean_nm:
            continue
        low_nm = clean_nm.lower()
        if low_nm in seen_cands:
            continue
        seen_cands.add(low_nm)
        clean_cands.append(clean_nm)
    if not clean_cands:
        return None

    from mechanics.characters.rosters.roster_tags import (
        age_group_from_numeric_age,
        derive_age_group,
        is_child_age_group,
        normalize_age_group,
    )

    def _entry_explicit_age_group(entry: Any) -> str:
        if not isinstance(entry, dict):
            return ""
        binfo = entry.get("basic_info") if isinstance(entry.get("basic_info"), dict) else {}
        app_info = entry.get("appearance") if isinstance(entry.get("appearance"), dict) else {}
        for cand in (entry.get("age_group"), binfo.get("age_group"), app_info.get("age_group")):
            norm = normalize_age_group(cand)
            if norm:
                return norm
        race_h = str(entry.get("race") or binfo.get("race") or "")
        raw_race_h = str(entry.get("raw_race") or binfo.get("raw_race") or "")
        for a_cand in (entry.get("age"), binfo.get("age")):
            if a_cand not in (None, "", "None", "Unknown"):
                inf = age_group_from_numeric_age(a_cand, race=race_h, raw_race=raw_race_h)
                if inf:
                    return inf
        return ""

    def _entry_derived_age_group(entry: Any) -> str:
        if not isinstance(entry, dict):
            return ""
        binfo = entry.get("basic_info") if isinstance(entry.get("basic_info"), dict) else {}
        role_h = str(entry.get("role") or entry.get("occupation") or binfo.get("role") or binfo.get("occupation") or "")
        grade_h = str(entry.get("grade") or binfo.get("grade") or "")
        if role_h or grade_h:
            return derive_age_group(grade=grade_h, role=role_h, scen_key=scen_str)
        return ""

    all_mem_entries: List[dict[str, Any]] = []
    all_mem_names: List[str] = []
    if isinstance(session_obj, dict):
        for list_key in ("current_npcs", "npcs_present", "party_npcs"):
            for ent in (session_obj.get(list_key) or []):
                if not isinstance(ent, dict):
                    continue
                all_mem_entries.append(ent)
                nm_str = str(ent.get("name") or "").strip()
                if nm_str:
                    all_mem_names.append(nm_str)

    token_cache: dict[str, set[str]] = {}
    if all_mem_entries:
        from content import namegen as _ng_child_chk
        for ent in all_mem_entries:
            e_name = str(ent.get("name") or "").strip()
            if e_name and e_name not in token_cache:
                token_cache[e_name] = {
                    str(tok).strip().lower()
                    for tok in _ng_child_chk.get_unique_person_tokens(e_name, peer_names=all_mem_names, min_len=2)
                }

    unresolved: List[tuple[int, str, str, str, str]] = []
    first_mem_child_idx: int | None = None
    for idx, clean_nm in enumerate(clean_cands):
        low_nm = clean_nm.lower()
        slug_nm = low_nm.replace(" ", "_")
        mem_explicit = ""
        mem_derived = ""
        mem_is_child = False
        for ent in all_mem_entries:
            e_name = str(ent.get("name") or "").strip()
            e_name_low = e_name.lower()
            e_nid = str(ent.get("npc_id") or "").strip().lower()
            is_tok_match = bool(e_name and low_nm and low_nm in token_cache.get(e_name, ()))
            if e_name_low == low_nm or e_nid == slug_nm or e_nid == low_nm or is_tok_match:
                exp_ag = _entry_explicit_age_group(ent)
                if exp_ag:
                    if is_child_age_group(exp_ag):
                        mem_is_child = True
                        break
                    if not mem_explicit:
                        mem_explicit = exp_ag
                drv_ag = _entry_derived_age_group(ent)
                if drv_ag == "child":
                    mem_is_child = True
                    break
                if drv_ag and not mem_derived:
                    mem_derived = drv_ag
        if mem_is_child:
            first_mem_child_idx = idx
            break
        if mem_explicit:
            continue
        unresolved.append((idx, clean_nm, low_nm, slug_nm, mem_derived))

    sess_id_val = session_obj.get("id") if isinstance(session_obj, dict) else None
    if sess_id_val and unresolved:
        def _lookup_db_batch() -> dict[int, str]:
            resolved_db: dict[int, str] = {}
            with db.ReadUnitOfWork():
                for idx, clean_nm, low_nm, slug_nm, _mem_drv in unresolved:
                    c_hit = db.get_contact(int(sess_id_val), clean_nm, int(char_id_val or 0))
                    if not c_hit and slug_nm != low_nm:
                        c_hit = db.get_contact(int(sess_id_val), slug_nm, int(char_id_val or 0))
                    wr_hit = db.get_world_roster_npc(int(sess_id_val), clean_nm)
                    lb_hit = db.get_lorebook_entity(int(sess_id_val), clean_nm)
                    found_ag = ""
                    for rec in (c_hit, wr_hit, lb_hit):
                        exp_ag = _entry_explicit_age_group(rec)
                        if exp_ag:
                            found_ag = exp_ag
                            break
                    if not found_ag:
                        for rec in (c_hit, wr_hit, lb_hit):
                            drv_ag = _entry_derived_age_group(rec)
                            if drv_ag:
                                found_ag = drv_ag
                                break
                    if found_ag:
                        resolved_db[idx] = found_ag
                        if is_child_age_group(found_ag):
                            break
            return resolved_db

        db_ages = await adb(_lookup_db_batch)
        for idx, clean_nm, _low_nm, _slug_nm, mem_derived in unresolved:
            ag = db_ages.get(idx) or mem_derived
            if ag and is_child_age_group(ag):
                return clean_nm
    else:
        for _idx, clean_nm, _low_nm, _slug_nm, mem_derived in unresolved:
            if mem_derived and is_child_age_group(mem_derived):
                return clean_nm

    if first_mem_child_idx is not None:
        return clean_cands[first_mem_child_idx]
    return None


async def _is_target_npc_child(
    session_obj: dict[str, Any] | None,
    dp_name: str,
    char_id_val: int,
    scen_str: str,
) -> bool:
    """Determines whether a named target NPC is a child (strictly platonic boundary)."""
    if not str(dp_name or "").strip():
        return False
    return bool(await _find_first_child_npc_target(session_obj, [dp_name], char_id_val, scen_str))


_NON_CONSUMABLE_OOC_TYPES = frozenset({
    "weapon", "main weapon", "off-hand weapon", "shield", "armor",
    "head", "headwear", "helmet", "face", "facewear", "eyewear", "mask",
    "gloves", "handwear", "shoes", "footwear", "clothing",
    "outer top", "inner top", "top", "bottom", "outerwear",
    "bra", "underwear", "lingerie", "accessory", "gear", "key item", "spellbook",
})


def _extract_ooc_use_verb_hint(text: str, language: str = "en") -> Optional[str]:
    """Detect localized `use` consumable verbs across all 5 locales and return candidate item hint."""
    raw = str(text or "").strip()
    low = raw.lower()
    if not low:
        return None
    short_lang = str(language or "en").strip().lower().split("-")[0].split("_")[0]
    mod_order: list[Any] = []
    if short_lang in localization.LOCALES:
        mod_order.append(localization.LOCALES[short_lang])
    for lk, lmod in localization.LOCALES.items():
        if lk != short_lang:
            mod_order.append(lmod)
    phrases: list[str] = []
    for mod in mod_order:
        tbl = getattr(mod, "CONSUMABLE_VERB_KEYWORDS", None)
        if isinstance(tbl, Mapping):
            for w in (tbl.get("use") or ()):
                ws = str(w).strip().lower()
                if ws and ws not in phrases:
                    phrases.append(ws)
    for phrase in sorted(phrases, key=len, reverse=True):
        is_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in phrase)
        if is_cjk:
            idx = low.find(phrase)
            if idx != -1:
                rest = raw[idx + len(phrase):].strip(" .!?,;:")
                return re.sub(r"^(?:的|一瓶|一杯|一颗|一个|一块|一些)", "", rest).strip() or raw
        else:
            m = re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(phrase)}\b\s*(.+)$", raw, re.IGNORECASE)
            if m:
                rest = m.group(1).strip(" .!?,;:")
                rest = re.sub(r"^(?:a|an|the|my|some)\s+", "", rest, flags=re.IGNORECASE).strip()
                if rest:
                    return rest
    return None


def _detect_custom_cast_mode(text: str, language: str = "en") -> str:
    """Detect Snap / Standard / Overcast (including Resonance Tempo) from `localization`."""
    low = str(text or "").strip().lower()
    if not low:
        return "standard"
    short_lang = str(language or "en").strip().lower().split("-")[0].split("_")[0]
    mods = [localization.LOCALES[short_lang]] if short_lang in localization.LOCALES else []
    if localization.LOCALES["en"] not in mods:
        mods.append(localization.LOCALES["en"])
    for mode in ("overcast", "snap", "standard"):
        for mod in mods:
            tbl = getattr(mod, "COMBAT_CAST_MODE_KEYWORDS", None)
            if not isinstance(tbl, Mapping):
                continue
            for phrase in (tbl.get(mode) or ()):
                p = str(phrase).strip().lower()
                if not p:
                    continue
                if any("\u4e00" <= ch <= "\u9fff" for ch in p):
                    if p in low:
                        return mode
                elif re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(p)}", low):
                    return mode
    return "standard"


def _match_ooc_owned_spell_sync(
    *,
    custom_text: str,
    spell_hint: str,
    cast_mode_hint: str,
    language: str,
    user_id: int,
    session_id: int,
    session: Optional[Dict[str, Any]],
    char: Dict[str, Any],
    inventory: Optional[List[Dict[str, Any]]] = None,
) -> tuple[Optional[str], Optional[Dict[str, Any]], str]:
    """Strictly match an OOC custom spell command against owned/innate spells (`db.get_learned_spells` / `get_spell`)."""
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.magic.spells import (
        build_awakened_kit_ids,
        canonicalize_spell_id,
        derive_default_3axis,
        get_actor_spell,
        get_spell,
    )

    skill_prog = db.get_skill_progress(char)
    char_id = char.get("id")
    owned_candidates: list[tuple[str, str, Dict[str, Any]]] = []
    seen_ids: set[str] = set()
    proc_map = (
        session.get("procedural_spells")
        if isinstance(session, dict) and isinstance(session.get("procedural_spells"), Mapping)
        else {}
    )

    def _add_owned(raw_sid: Any, explicit_def: Optional[Dict[str, Any]] = None) -> None:
        sid = str(raw_sid or (explicit_def.get("id") if isinstance(explicit_def, Mapping) else "") or "").strip()
        if not sid:
            return
        canon = canonicalize_spell_id(sid)
        sp_def = (
            dict(explicit_def)
            if isinstance(explicit_def, Mapping)
            else (
                get_actor_spell(canon, skill_prog)
                or get_spell(canon)
                or get_spell(sid)
                or (dict(proc_map[canon]) if isinstance(proc_map.get(canon), Mapping) else None)
                or (dict(proc_map[sid]) if isinstance(proc_map.get(sid), Mapping) else None)
            )
        )
        if not isinstance(sp_def, dict):
            return
        resolved_id = str(sp_def.get("id") or canon)
        if resolved_id in seen_ids:
            return
        seen_ids.add(resolved_id)
        owned_candidates.append((resolved_id, str(sp_def.get("name") or "").strip(), sp_def))

    learned_list = db.get_learned_spells(user_id, char=char, character_id=char_id, session_id=session_id) or []
    for sid in learned_list:
        _add_owned(sid)

    for raw_sp_seq in (
        char.get("spells"),
        skill_prog.get("innate_spells"),
        skill_prog.get("equipped_relic_spells"),
        skill_prog.get("equipped_granted_spells"),
    ):
        if isinstance(raw_sp_seq, (list, tuple, set)):
            for entry in raw_sp_seq:
                if isinstance(entry, Mapping):
                    _add_owned(entry.get("id"), dict(entry))
                else:
                    _add_owned(entry)

    for eq_it in (inventory or ()):
        if not isinstance(eq_it, Mapping) or not eq_it.get("equipped"):
            continue
        eq_meta = parse_equipment_metadata(dict(eq_it)) or {}
        g_sp = eq_meta.get("granted_spell")
        g_id = eq_meta.get("granted_spell_id") or (g_sp.get("id") if isinstance(g_sp, Mapping) else None)
        if g_id:
            _add_owned(g_id, dict(g_sp) if isinstance(g_sp, Mapping) else None)

    scen = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
    if scenario_data.is_anomalous_incursions_scenario(scen) and (
        char.get("attribute") or char.get("combat_archetype") or char.get("ability_medium") or skill_prog.get("innate_spells")
    ):
        def_a, def_ar, def_m = derive_default_3axis(char_class=str(char.get("char_class") or ""), seed=char.get("name"))
        for k_sid in build_awakened_kit_ids(
            char.get("attribute") or def_a,
            char.get("combat_archetype") or def_ar,
            char.get("ability_medium") or def_m,
        ):
            _add_owned(k_sid)

    if not owned_candidates:
        return None, None, "standard"

    raw_cm_hint = str(cast_mode_hint or "").strip().lower()
    eff_cm = raw_cm_hint if raw_cm_hint in ("snap", "standard", "overcast") else _detect_custom_cast_mode(custom_text, language)

    hint_clean = str(spell_hint or "").strip()
    if hint_clean:
        hint_low = hint_clean.lower()
        hint_canon = canonicalize_spell_id(hint_clean).lower()
        for res_id, sp_name, sp_def in owned_candidates:
            if hint_low == res_id.lower() or hint_canon == res_id.lower() or (sp_name and hint_low == sp_name.lower()):
                return res_id, sp_def, eff_cm

    # Only inspect custom_text directly when an explicit cast cue / cast-mode keyword is present
    low_txt = str(custom_text or "").strip().lower()
    explicit_cast_phrases: list[str] = [
        "cast", "snap cast", "snap-cast", "quick cast", "quick-cast", "spell", "cantrip",
        "incantation", "conjure", "channel", "rzuć czar", "rzucam czar", "zaklęcie",
        "lontar sihir", "wirke", "zauber", "zaubere", "施法", "法术", "咒语",
    ]
    for mod in localization.LOCALES.values():
        cm_tbl = getattr(mod, "COMBAT_CAST_MODE_KEYWORDS", None)
        if isinstance(cm_tbl, Mapping):
            for mode_k in ("snap", "overcast", "standard"):
                for p in (cm_tbl.get(mode_k) or ()):
                    ps = str(p).strip().lower()
                    if ps and ps not in explicit_cast_phrases:
                        explicit_cast_phrases.append(ps)

    has_cast_cue = any(
        (p in low_txt) if any("\u4e00" <= ch <= "\u9fff" for ch in p)
        else bool(re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(p)}(?![a-zA-Z0-9\u00C0-\u024F])", low_txt))
        for p in explicit_cast_phrases
    )
    if not has_cast_cue:
        return None, None, "standard"

    for res_id, sp_name, sp_def in owned_candidates:
        sp_low = sp_name.lower()
        if not sp_low:
            continue
        if any("\u4e00" <= ch <= "\u9fff" for ch in sp_low):
            if sp_low in low_txt:
                return res_id, sp_def, eff_cm
        elif len(sp_low) >= 3 and re.search(rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(sp_low)}(?![a-zA-Z0-9\u00C0-\u024F])", low_txt):
            return res_id, sp_def, eff_cm

    return None, None, "standard"


def _text_contains_item_boundary(haystack: str, needle: str) -> bool:
    """Return True when `needle` appears in `haystack` with Unicode/Latin word boundaries."""
    hay_low = str(haystack or "").strip().lower()
    needle_low = str(needle or "").strip().lower()
    if not hay_low or not needle_low:
        return False
    if any("\u4e00" <= ch <= "\u9fff" for ch in needle_low):
        return needle_low in hay_low
    return bool(
        re.search(
            rf"(?<![a-zA-Z0-9\u00C0-\u024F]){re.escape(needle_low)}(?![a-zA-Z0-9\u00C0-\u024F])",
            hay_low,
        )
    )


def _match_consumable_from_inventory(
    text: str,
    inventory: Optional[Sequence[Mapping[str, Any]]],
    *,
    preferred_name: str = "",
) -> Optional[Dict[str, Any]]:
    """Find the best matching inventory item referenced by `preferred_name` or `text`."""
    if not inventory:
        return None
    pref_low = str(preferred_name or "").strip().lower()
    if pref_low:
        exact = next(
            (dict(it) for it in inventory if isinstance(it, Mapping) and str(it.get("name") or "").strip().lower() == pref_low),
            None,
        )
        if exact is not None:
            return exact
        bounded_pref: Optional[Dict[str, Any]] = None
        bounded_pref_len = 0
        for it in inventory:
            if not isinstance(it, Mapping):
                continue
            nm = str(it.get("name") or "").strip().lower()
            if nm and _text_contains_item_boundary(pref_low, nm) and len(nm) > bounded_pref_len:
                bounded_pref = dict(it)
                bounded_pref_len = len(nm)
        if bounded_pref is not None:
            return bounded_pref
    text_low = str(text or "").strip().lower()
    if not text_low:
        return None
    best: Optional[Dict[str, Any]] = None
    best_len = 0
    for it in inventory:
        if not isinstance(it, Mapping):
            continue
        nm = str(it.get("name") or "").strip().lower()
        if nm and _text_contains_item_boundary(text_low, nm) and len(nm) > best_len:
            best = dict(it)
            best_len = len(nm)
    return best


async def _validate_consumable_turn_guards(
    *,
    item: Mapping[str, Any],
    session: Optional[Dict[str, Any]],
    session_id: int,
    char: Mapping[str, Any],
    target_type: str,
    target_name: str,
    target_user_id: Optional[int],
    in_combat: bool,
    is_gift: bool = False,
    is_share: bool = False,
) -> None:
    """Enforce Option 1 combat guards, OOC covert guards, child-alcohol, and NSFW gates."""
    from mechanics.items.consumables import (
        can_share_consumable,
        is_combat_quick_belt_consumable,
        normalize_consumable_metadata,
        parse_consumable_metadata,
    )

    norm = normalize_consumable_metadata(parse_consumable_metadata(item), item)
    arch_id = str(norm.get("archetype_id") or "").strip().lower()
    narr_eff = str(norm.get("narrative_effect") or "").strip().lower()
    role = str(norm.get("consumable_role") or "").strip().lower()

    if is_share:
        if in_combat:
            raise ValueError("Meals and drinks can only be shared outside combat.")
        if not can_share_consumable(item):
            raise ValueError("Only food and drinks can be shared.")
    elif in_combat and not is_gift:
        if role in ("food", "drink"):
            raise ValueError("Food and drinks can only be consumed outside combat.")
        if (
            arch_id in ("truth_serum", "sleeping_draught", "covert_toxin")
            or narr_eff in ("truth_serum", "sleeping_draught", "covert_toxin")
        ):
            raise ValueError("Covert vials (truth serum, sleeping draught, covert toxin) can only be used outside combat.")
        if not is_combat_quick_belt_consumable(item):
            raise ValueError("This item cannot be used in combat.")

    scen_str = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
    is_nsfw = bool(scenario_data.is_nsfw_scenario(scen_str))
    pc_is_child = bool(is_child_player_profile(session, char))
    tgt_is_child = False
    ttype_low = str(target_type or "self").strip().lower()
    if ttype_low == "player" and target_user_id is not None:
        tgt_char = await adb(db.get_character, int(target_user_id), session_id=session_id)
        if isinstance(tgt_char, Mapping):
            tgt_is_child = bool(is_child_player_profile(session, tgt_char))
    elif ttype_low in ("npc", "contact", "companion") and target_name:
        tgt_is_child = await _is_target_npc_child(session, target_name, int(char.get("id") or 0), scen_str)

    is_nsfw_item = bool(
        norm.get("requires_nsfw")
        or arch_id in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil")
        or narr_eff in ("aphrodisiac_elixir", "pheromone_perfume", "warming_massage_oil")
    )
    if is_nsfw_item and (not is_nsfw or pc_is_child or tgt_is_child):
        raise ValueError("Adult narrative consumables cannot be used in SFW scenarios or with child characters.")

    if bool(norm.get("is_alcohol") or arch_id == "alcohol_spirit") and (pc_is_child or tgt_is_child):
        raise ValueError("Alcoholic consumables cannot be used by or shared with child characters.")

    if (
        arch_id in ("covert_toxin", "sleeping_draught", "truth_serum")
        or narr_eff in ("covert_toxin", "sleeping_draught", "truth_serum")
    ) and (pc_is_child or tgt_is_child):
        raise ValueError("Covert vials cannot be used by or against child characters.")


def _safe_int(val: Any, default: int = 0) -> int:
    """Safely coerces untrusted numeric values to `int` without raising TypeError/OverflowError."""
    if val is None:
        return default
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, float):
        return int(val) if math.isfinite(val) else default
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return default
        try:
            f_val = float(s)
        except (TypeError, ValueError, OverflowError):
            return default
        return int(f_val) if math.isfinite(f_val) else default
    try:
        return int(val)
    except (TypeError, ValueError, OverflowError):
        return default


_WAIT_REST_SIMPLE_RE = re.compile(
    r"^(?:wait|rest|sleep|nap|pass(?: the)? time)(?:\s+for\s+\d+(?:\.\d+)?\s+(?:minutes?|hours?))?\.?$",
    re.I,
)
_WAIT_MODAL_TMPL_RE = re.compile(
    r"^I wait and pass the time for \d+(?:\.\d+)? (?:minutes?|hours?) until Day \d+ at [0-9: ]{1,8}(?:AM|PM)?\.$",
    re.I,
)
_SLEEP_MODAL_TMPL_RE = re.compile(
    r"^I turn in (?:for the night )?on the ([\w '\-/()]{1,48}) and sleep "
    r"(?:for \d+(?:\.\d+)? (?:minutes?|hours?) while outside mortal time remains frozen"
    r"|until morning at [0-9: ]{1,8}(?:AM|PM)?)\.$",
    re.I,
)
_NAP_MODAL_TMPL_RE = re.compile(
    r"^I lie down on the ([\w '\-/()]{1,48}) and take a \d+(?:\.\d+)? (?:minutes?|hours?) nap "
    r"(?:while outside mortal time remains frozen|until [0-9: ]{1,8}(?:AM|PM)?)\.$",
    re.I,
)
_SURF_CONJ_RE = re.compile(r"\b(?:and|then|while|after|before)\b", re.I)


def _is_safe_wait_rest_label(text: Any) -> bool:
    """Returns True only when wait/rest prose is empty, canonical short text, or a known TimeSkipModal template."""
    s = str(text or "").strip()
    if not s:
        return True
    if _WAIT_REST_SIMPLE_RE.fullmatch(s) or _WAIT_MODAL_TMPL_RE.fullmatch(s):
        return True
    m_surf = _SLEEP_MODAL_TMPL_RE.fullmatch(s) or _NAP_MODAL_TMPL_RE.fullmatch(s)
    if m_surf:
        return not bool(_SURF_CONJ_RE.search(m_surf.group(1)))
    return False


async def _load_room_props_for_validation(
    session_id: Any,
    session: Any,
    *,
    char_name: str = "",
    current_day: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Loads current-room props (graph node props, else contextual location props) for client prop validation."""
    if not isinstance(session, dict):
        return []
    nid = str(session.get("current_node_id") or "").strip()
    loc = str(session.get("current_location") or "").strip()
    if not nid and session_id and loc:
        nid = str(await adb(db.resolve_node_id_from_location, int(session_id), loc) or "").strip()
    if nid:
        props = await adb(
            get_detailed_node_props,
            int(session_id or 0),
            nid,
            scenario_key=str(session.get("scenario") or ""),
            char_name=char_name,
            current_day=current_day,
        )
        if props:
            return [dict(p) for p in props if isinstance(p, dict)]
    if not loc:
        return []
    from mechanics.world.locations.seeds import classify_node_prop, get_room_contextual_props, slugify_location

    return [
        {"name": lbl, **classify_node_prop(lbl), "slug": slugify_location(lbl)}
        for lbl in (get_room_contextual_props(loc) or ())
        if lbl
    ]


_ACADEMIC_CLASS_SUB_INTENTS = frozenset({
    "class_extra_effort",
    "class_regular",
    "class_daydream",
    "class_excused_pass",
})
_ACADEMIC_EXAM_SUB_INTENTS = frozenset({
    "exam_focus",
    "exam_steady",
    "exam_gamble",
})
_ACADEMIC_STUDY_SUB_INTENT = "academic_study"
_ACADEMIC_DEFAULT_LABELS = {
    "class_extra_effort": "Attend Class (Extra Effort)",
    "class_regular": "Attend Class (Regular)",
    "class_daydream": "Attend Class (Daydream)",
    "class_excused_pass": "Use Excused Pass",
    "exam_focus": "Take Term Exam (Focus)",
    "exam_steady": "Take Term Exam (Steady)",
    "exam_gamble": "Take Term Exam (Gamble)",
    "academic_study": "Study for Term Exams",
}


def _coerce_academic_direct_choice(raw_dc: Dict[str, Any], raw_lbl: str = "") -> Optional[Dict[str, Any]]:
    """Validate and lock authoritative academic `direct_choice` payloads (`attend_class`, `take_term_exam`, `academic_study`)."""
    intent = str(raw_dc.get("intent") or "").strip().lower()
    sub = str(raw_dc.get("sub_intent") or "").strip().lower()
    if intent == "attend_class":
        eff_sub = sub or "class_regular"
        if eff_sub not in _ACADEMIC_CLASS_SUB_INTENTS:
            raise ValueError(f"Invalid attend_class sub_intent: {eff_sub}")
        slot_val = _safe_int(raw_dc.get("session_slot"), 0)
        locked: Dict[str, Any] = {
            "label": raw_lbl or _ACADEMIC_DEFAULT_LABELS[eff_sub],
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "attend_class",
            "sub_intent": eff_sub,
            "is_academic_choice": True,
        }
        if slot_val in (1, 2):
            locked["session_slot"] = slot_val
        return locked
    if intent == "take_term_exam":
        eff_sub = sub or "exam_steady"
        if eff_sub not in _ACADEMIC_EXAM_SUB_INTENTS:
            raise ValueError(f"Invalid take_term_exam sub_intent: {eff_sub}")
        slot_val = _safe_int(raw_dc.get("session_slot"), 0)
        locked = {
            "label": raw_lbl or _ACADEMIC_DEFAULT_LABELS[eff_sub],
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "take_term_exam",
            "sub_intent": eff_sub,
            "is_academic_choice": True,
        }
        if slot_val in (1, 2):
            locked["session_slot"] = slot_val
        return locked
    if sub == _ACADEMIC_STUDY_SUB_INTENT:
        return {
            "label": raw_lbl or _ACADEMIC_DEFAULT_LABELS[_ACADEMIC_STUDY_SUB_INTENT],
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "general_action",
            "sub_intent": _ACADEMIC_STUDY_SUB_INTENT,
            "is_academic_choice": True,
        }
    return None


def _sanitize_spell_cast_fields(
    target_dict: Dict[str, Any],
    sp_def: Optional[Dict[str, Any]] = None,
) -> tuple[str, Optional[str], Optional[str]]:
    """Normalize `cast_mode`, `ally_target`, and `imbue_element` on a spell action dict."""
    from mechanics.magic.spells import CAST_MODES, canonicalize_spell_id
    from mechanics.system.elements import CANONICAL_ELEMENTS, resolve_canonical_element

    raw_sid = str(target_dict.get("spell_id") or (sp_def.get("id") if isinstance(sp_def, dict) else "") or "").strip()
    canon_sid = canonicalize_spell_id(raw_sid) if raw_sid else ""
    is_locked_std = False
    if isinstance(sp_def, dict):
        if str(sp_def.get("cast_mode_locked") or "").strip().lower() == "standard":
            is_locked_std = True
        elif bool(sp_def.get("is_basic_strike")) or bool(sp_def.get("is_pact_skill")) or (
            bool(sp_def.get("is_ultimate")) and int(sp_def.get("pip_cost", 0) or 0) > 0
        ):
            is_locked_std = True
    if canon_sid in ("clarity_t3_st", "mana_tide_t2_st") or canon_sid.startswith(("awk_basic_", "pact_")):
        is_locked_std = True

    raw_cm = str(target_dict.get("cast_mode") or "standard").strip().lower()
    eff_cm = "standard" if is_locked_std else (raw_cm if raw_cm in CAST_MODES else "standard")
    target_dict["cast_mode"] = eff_cm

    raw_at = str(target_dict.get("ally_target") or "").strip()
    if raw_at:
        target_dict["ally_target"] = raw_at
    else:
        target_dict.pop("ally_target", None)

    raw_ie = str(target_dict.get("imbue_element") or "").strip().lower()
    canon_ie = resolve_canonical_element(raw_ie) if raw_ie else ""
    eff_ie = canon_ie if canon_ie in CANONICAL_ELEMENTS else None
    if eff_ie:
        target_dict["imbue_element"] = eff_ie
    else:
        target_dict.pop("imbue_element", None)

    return eff_cm, (raw_at or None), eff_ie


def _strip_unowned_spell_fields(target_dict: Dict[str, Any]) -> None:
    """Strip unverified spell casting keys cleanly without deducting MP or mutating DB."""
    for _sp_k in (
        "spell_id",
        "cast_mode",
        "ally_target",
        "imbue_element",
        "is_basic_strike",
        "is_pact_skill",
        "contract_key",
        "patron_id",
        "mp_cost",
        "choice_type",
        "action_category",
        "stat",
        "hit_chance",
        "is_silent",
        "acc_mod",
        "crit_bonus",
    ):
        target_dict.pop(_sp_k, None)


def _compute_spell_effective_mp_sync(
    *,
    char: Dict[str, Any],
    inventory: Optional[List[Dict[str, Any]]],
    scenario: str,
    session_id: int,
    sp_def: Dict[str, Any],
    cast_mode: str,
    is_basic_strike: bool,
) -> int:
    """Compute effective spell MP cost synchronously inside ``await adb(...)``."""
    from mechanics.combat.attributes import calculate_combat_attributes
    from mechanics.magic.spells import compute_effective_spell_mp_cost

    p_attrs = calculate_combat_attributes(
        char,
        inventory,
        scenario=scenario,
        allow_non_combat=True,
        session_id=session_id,
    )
    return compute_effective_spell_mp_cost(
        sp_def,
        player_attrs=p_attrs,
        status_effects=char.get("status_effects"),
        cast_mode=cast_mode,
        is_basic_strike=is_basic_strike,
    )


def _verify_and_resolve_owned_spell_sync(
    *,
    spell_id: str,
    user_id: int,
    session_id: int,
    session: Optional[Dict[str, Any]],
    char: Dict[str, Any],
    inventory: Optional[List[Dict[str, Any]]] = None,
) -> tuple[bool, Optional[Dict[str, Any]], Dict[str, Any]]:
    """Verify actor spell ownership (`learned_spells`, equipped relics, Awakened innates, Pacts, Spirit Courts).

    Must run synchronously (via ``await adb(...)`` from async callers) so DB reads remain pool-safe.
    """
    from mechanics.items.equipment import parse_equipment_metadata
    from mechanics.magic.spells import (
        build_awakened_kit_ids,
        canonicalize_spell_id,
        derive_default_3axis,
        get_actor_spell,
        get_awakened_basic_strike,
        get_spell,
    )
    from mechanics.magic.spells.spirit_court_perks import is_spirit_court_summon_spell_active

    raw_sid = str(spell_id or "").strip()
    if not raw_sid:
        return False, None, {}
    canon_sid = canonicalize_spell_id(raw_sid)
    scen = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
    is_anom = scenario_data.is_anomalous_incursions_scenario(scen)
    skill_prog = db.get_skill_progress(char)

    # 1. Active Entity Pact spells
    if raw_sid.startswith("pact_"):
        if not session_id or not user_id:
            return False, None, {}
        try:
            from mechanics.magic.pacts import build_pact_spell_def, build_pact_spell_id, get_patron_by_id

            active_pacts = list(char.get("active_pacts") or []) or (
                db.get_player_active_pacts(int(session_id), int(user_id)) or []
            )
            cont_rec = list((session or {}).get("contained_anomalies_log") or []) if isinstance(session, dict) else []
            for p_row in active_pacts:
                pat_rec = get_patron_by_id(
                    str(p_row.get("patron_id") or ""),
                    scenario_or_key=scen,
                    contained_records=cont_rec,
                )
                if pat_rec and build_pact_spell_id(pat_rec, int(p_row.get("tier") or 1)) == raw_sid:
                    sp_def = build_pact_spell_def(pat_rec, int(p_row.get("tier") or 1))
                    return True, sp_def, {
                        "canonical_spell_id": raw_sid,
                        "is_pact_skill": True,
                        "contract_key": p_row.get("contract_key", ""),
                        "patron_id": pat_rec["patron_id"],
                    }
        except Exception:
            return False, None, {}
        return False, None, {}

    # 2. Active Spirit Court Sworn Ally summons
    if raw_sid.startswith("spirit_summon_"):
        if session_id and is_spirit_court_summon_spell_active(int(session_id), raw_sid):
            sp_def = get_spell(raw_sid)
            if isinstance(sp_def, dict):
                return True, sp_def, {"canonical_spell_id": raw_sid}
        return False, None, {}

    # 3. Awakened 0-MP Basic Strikes
    has_anom_kit_fields = bool(
        char.get("attribute") or char.get("combat_archetype") or char.get("ability_medium") or skill_prog.get("innate_spells")
    )
    if raw_sid.startswith("awk_basic_"):
        if not (is_anom or has_anom_kit_fields):
            return False, None, {}
        sp_def = get_actor_spell(raw_sid, skill_prog) or get_spell(raw_sid)
        if not isinstance(sp_def, dict):
            def_a, _, def_m = derive_default_3axis(
                char_class=str(char.get("char_class") or ""),
                seed=char.get("name"),
            )
            p_attr = str(char.get("attribute") or def_a)
            p_med = str(char.get("ability_medium") or def_m)
            eq_weapon = next(
                (
                    it for it in (inventory or ())
                    if isinstance(it, dict) and it.get("equipped") and str(it.get("slot") or "").strip() in ("Main Weapon", "Weapon")
                ),
                None,
            )
            sp_def = get_awakened_basic_strike(p_attr, p_med, equipped_weapon=eq_weapon)
        if isinstance(sp_def, dict):
            return True, sp_def, {"canonical_spell_id": str(sp_def.get("id") or raw_sid)}
        return False, None, {}

    # 4. Learned spells (canonicalized), Equipped Relic granted_spell, or Active Awakened Innates
    char_id = char.get("id")
    owned = bool(
        db.has_learned_spell(user_id, canon_sid, char=char, character_id=char_id, session_id=session_id)
        or db.has_learned_spell(user_id, raw_sid, char=char, character_id=char_id, session_id=session_id)
    )
    if not owned:
        learned_list = db.get_learned_spells(user_id, char=char, character_id=char_id, session_id=session_id) or []
        owned = any(canonicalize_spell_id(str(s or "")) == canon_sid for s in learned_list if s)

    relic_defs: dict[str, Dict[str, Any]] = {}
    if not owned:
        relic_ids: set[str] = {
            canonicalize_spell_id(str(s))
            for s in (skill_prog.get("equipped_relic_spells") or ())
            if s
        } | {
            canonicalize_spell_id(str(s))
            for s in (skill_prog.get("equipped_granted_spells") or ())
            if s
        }
        for eq_it in (inventory or ()):
            if not isinstance(eq_it, dict) or not eq_it.get("equipped"):
                continue
            eq_meta = parse_equipment_metadata(eq_it) or {}
            g_sp = eq_meta.get("granted_spell")
            g_id = eq_meta.get("granted_spell_id") or (g_sp.get("id") if isinstance(g_sp, dict) else None)
            if g_id:
                c_gid = canonicalize_spell_id(str(g_id))
                relic_ids.add(c_gid)
                if isinstance(g_sp, dict):
                    relic_defs[c_gid] = g_sp
        if canon_sid in relic_ids or raw_sid in relic_ids:
            owned = True

    if not owned:
        innate_ids: set[str] = {
            canonicalize_spell_id(str(s))
            for s in (skill_prog.get("innate_spells") or ())
            if s
        }
        if is_anom and has_anom_kit_fields:
            def_a, def_ar, def_m = derive_default_3axis(
                char_class=str(char.get("char_class") or ""),
                seed=char.get("name"),
            )
            kit_ids = build_awakened_kit_ids(
                char.get("attribute") or def_a,
                char.get("combat_archetype") or def_ar,
                char.get("ability_medium") or def_m,
            )
            innate_ids.update(canonicalize_spell_id(str(k)) for k in kit_ids)
        if canon_sid in innate_ids or raw_sid in innate_ids:
            owned = True

    if not owned:
        return False, None, {}

    sp_def = (
        get_actor_spell(canon_sid, skill_prog)
        or get_spell(canon_sid)
        or get_actor_spell(raw_sid, skill_prog)
        or get_spell(raw_sid)
        or relic_defs.get(canon_sid)
    )
    if not isinstance(sp_def, dict):
        return False, None, {}
    resolved_id = str(sp_def.get("id") or canon_sid)
    return True, sp_def, {"canonical_spell_id": resolved_id}


async def _reconcile_client_direct_choice(
    session_id: int,
    user_id: int,
    session: Optional[Dict[str, Any]],
    char: Dict[str, Any],
    choices: Optional[List[Dict[str, Any]]],
    raw_dc: Dict[str, Any],
    combat_target: Optional[str],
    is_stealth_req: bool,
    req_intent: Optional[str] = None,
    preloaded_inventory: Optional[List[Dict[str, Any]]] = None,
    combat_sim_route_authorized: bool = False,
    desire_room_route_authorized: bool = False,
) -> Dict[str, Any]:
    """
    Reconcile an untrusted HTTP client `direct_choice` dict against authoritative
    server choices, tactical combat decks, spell registry, or world-map nodes.
    """
    cleaned = dict(raw_dc)
    raw_lbl = str(cleaned.get("label") or cleaned.get("text") or "").strip()
    raw_id = str(cleaned.get("id") or "").strip()

    # 1. Exact match against server-persisted session choices
    if isinstance(choices, list):
        for sc in choices:
            if not isinstance(sc, dict) and not hasattr(sc, "get"):
                continue
            sc_id = str(sc.get("id") or "").strip()
            sc_lbl = str(sc.get("label") or sc.get("text") or "").strip()
            if (raw_id and sc_id and raw_id == sc_id) or (raw_lbl and sc_lbl and raw_lbl == sc_lbl):
                return dict(sc)

    if combat_sim_route_authorized:
        from mechanics.combat.simulation_room import COMBAT_SIM_INTENT
        _sim_sub = str(raw_dc.get("sub_intent") or "").strip().lower()
        if str(raw_dc.get("intent") or "").strip().lower() == COMBAT_SIM_INTENT and _sim_sub in ("combat_sim_enter", "combat_sim_exit"):
            return {
                "label": raw_lbl or ("Teleport into Combat Simulation Room" if _sim_sub == "combat_sim_enter" else "Leave Simulation Room"),
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": COMBAT_SIM_INTENT,
                "sub_intent": _sim_sub,
                "is_combat_sim_choice": True,
            }

    if desire_room_route_authorized:
        from mechanics.intimacy.desire_room import DESIRE_ROOM_INTENT
        _des_sub = str(raw_dc.get("sub_intent") or "").strip().lower()
        if str(raw_dc.get("intent") or "").strip().lower() == DESIRE_ROOM_INTENT and _des_sub in ("desire_room_enter", "desire_room_exit"):
            return {
                "label": raw_lbl or ("Enter Room of Desires" if _des_sub == "desire_room_enter" else "Wake Up & Leave Room of Desires"),
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": DESIRE_ROOM_INTENT,
                "sub_intent": _des_sub,
                "is_desire_room_choice": True,
            }

    _acad_dc = _coerce_academic_direct_choice(raw_dc, raw_lbl=raw_lbl)
    if _acad_dc is not None:
        return _acad_dc

    # Strip client mechanical overrides & privileged quest/spoofing keys
    for _strip_k in (
        "stat",
        "requirement",
        "hit_chance",
        "is_basic_strike",
        "free_pass",
        "_mp_already_deducted",
        "_gold_already_deducted",
        "quest_id",
        "sub_obj_id",
        "stage_index",
        "is_quest_action",
        "quest_resolution_action",
        "is_climax_action",
        "is_story_quest",
        "_python_verified_quest",
        "triggers_loot_roll",
        "breakthrough_leveraged",
        "_server_stamped",
        "clue_pair_ids",
        "approach",
        "is_anomaly_inquiry",
        "topic_id",
        "category",
        "is_covert_ability",
        "is_direct_reply",
        "_seed_reconciled",
        "_pact_cast_meta",
        "pact_hp_cost",
        "pact_credit_cost",
        "is_lethal_overdraw",
        "appraisal_state",
        "_epistemic_verified",
        "hush_gold_override",
        "effective_dc_mod",
        "telltale_revealed",
        "_activity_reconciled",
        "target_prop_slug",
        "prop_action",
        "sub_intent",
        "_etiquette_eval",
        "_accept_active_bid",
        "accept_active_bid",
        "_free_bid",
        "free_bid",
        "_is_bid_decline",
        "want_id",
        "want_category",
        "bid_type",
        "stage_target",
        "round_two",
        "finish_me",
        "guaranteed_consent",
        "_bid_performance_tier",
        "_bid_performance_multiplier",
        "create_alcove_spec",
    ):
        cleaned.pop(_strip_k, None)

    _combat_tactic_ok = (
        isinstance(session, dict)
        and bool(session.get("nearby_enemies"))
        and str(cleaned.get("incursion_action") or "").strip().lower()
        in {
            "subdue",
            "combat_persuade",
            "sever_tether",
            "folklore_offering_rite",
            "exploit_taboo",
            "invoke_patron_authority",
            "accept_boss_pact_surrender",
        }
    )
    if not _combat_tactic_ok:
        for _inc_k in ("incursion_action", "incursion_id", "breach_id"):
            cleaned.pop(_inc_k, None)

    _site_act_ok = (
        isinstance(session, dict)
        and not session.get("nearby_enemies")
        and str(cleaned.get("intent") or "").strip().lower() == "anomalous_site_action"
        and str(cleaned.get("site_action") or "").strip().lower() in {"puzzle_step", "harvest", "overdraw"}
        and bool(cleaned.get("site_id"))
    )
    if not _site_act_ok:
        for _sk_k in ("site_action", "site_id", "step_index", "use_ward", "ward_item_name"):
            cleaned.pop(_sk_k, None)

    inventory = list(preloaded_inventory) if preloaded_inventory is not None else (await adb(db.get_inventory, user_id) or [])

    # 2. Match against server-generated Tactical Combat Deck when enemies are present
    enemies = (session.get("nearby_enemies") if isinstance(session, dict) else None) or []
    active_enemies = [e for e in enemies if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0]
    if active_enemies:
        try:
            from mechanics.narrative.scene.choice_generator import generate_categorized_combat_actions
            target_e = None
            if combat_target:
                target_e = next(
                    (e for e in active_enemies if str(e.get("name") or "").strip().lower() == str(combat_target).strip().lower() or (e.get("id") is not None and str(e.get("id")) == str(combat_target))),
                    None,
                )
            cand_enemies = [target_e] if target_e else active_enemies
            party_arg = [(dict(char), list(inventory))]
            for enem in cand_enemies:
                deck = generate_categorized_combat_actions(
                    party=party_arg,
                    monster=enem,
                    location=(session.get("current_location") if isinstance(session, dict) else None) or "area",
                    scenario=(session.get("scenario") if isinstance(session, dict) else None) or "fantasy",
                    session=session,
                ) or {}
                deck_cards: List[Dict[str, Any]] = []
                for k_list in ("attacks", "magic", "tactics"):
                    deck_cards.extend([c for c in (deck.get(k_list) or []) if isinstance(c, dict)])
                if isinstance(deck.get("flee"), dict):
                    deck_cards.append(deck["flee"])
                _dc_intent = str(cleaned.get("intent") or req_intent or "").strip().lower()
                _dc_ctype = str(cleaned.get("choice_type") or "").strip().upper()
                from mechanics.magic.spells import canonicalize_spell_id as _canon_sid_deck

                _cleaned_canon_sid = _canon_sid_deck(str(cleaned.get("spell_id") or "").strip()) if cleaned.get("spell_id") else ""
                for dc_card in deck_cards:
                    dc_lbl = str(dc_card.get("label") or dc_card.get("text") or "").strip()
                    dc_ctype = str(dc_card.get("choice_type") or "").strip().upper()
                    dc_stance = str(dc_card.get("stance") or "").strip().lower()
                    dc_cat = str(dc_card.get("action_category") or "").strip().lower()
                    _dc_card_sid = _canon_sid_deck(str(dc_card.get("spell_id") or "").strip()) if dc_card.get("spell_id") else ""
                    if _cleaned_canon_sid and _dc_card_sid != _cleaned_canon_sid:
                        continue
                    if (
                        (raw_lbl and dc_lbl and raw_lbl == dc_lbl)
                        or (_cleaned_canon_sid and _dc_card_sid and _dc_card_sid == _cleaned_canon_sid)
                        or (cleaned.get("incursion_action") and dc_card.get("incursion_action") == cleaned.get("incursion_action"))
                        or ((_dc_intent == "stealth_hide" or _dc_ctype == "STEALTH_VANISH") and dc_ctype == "STEALTH_VANISH")
                        or (_dc_intent == "stealth_backstab" and dc_stance == "stealth" and dc_cat == "attack")
                    ):
                        matched_card = dict(dc_card)
                        if combat_target and not matched_card.get("combat_target"):
                            matched_card["combat_target"] = combat_target
                        if matched_card.get("spell_id"):
                            from mechanics.magic.spells import get_actor_spell, get_spell

                            _m_sid = _canon_sid_deck(str(matched_card["spell_id"]))
                            matched_card["spell_id"] = _m_sid
                            for _cf_k in ("cast_mode", "ally_target", "imbue_element"):
                                if cleaned.get(_cf_k) is not None and _cf_k not in matched_card:
                                    matched_card[_cf_k] = cleaned[_cf_k]
                                elif _cf_k == "cast_mode" and cleaned.get("cast_mode"):
                                    matched_card["cast_mode"] = cleaned["cast_mode"]
                            _m_sp = get_actor_spell(_m_sid, db.get_skill_progress(char)) or get_spell(_m_sid)
                            _eff_cm_m, _, _ = _sanitize_spell_cast_fields(matched_card, _m_sp)
                            if isinstance(_m_sp, dict):
                                _scen_m = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
                                matched_card["mp_cost"] = await adb(
                                    _compute_spell_effective_mp_sync,
                                    char=char,
                                    inventory=inventory,
                                    scenario=_scen_m,
                                    session_id=session_id,
                                    sp_def=_m_sp,
                                    cast_mode=_eff_cm_m,
                                    is_basic_strike=bool(matched_card.get("is_basic_strike") or _m_sid.startswith("awk_basic_")),
                                )
                        return matched_card
        except Exception as _deck_err:
            log.debug("Combat deck reconciliation skipped: %s", _deck_err)

    # 3. Authoritative Spell Registry lookup when `spell_id` is supplied (with strict ownership gate)
    spell_id = str(cleaned.get("spell_id") or "").strip()
    if spell_id:
        owned, sp_def, sp_extra = await adb(
            _verify_and_resolve_owned_spell_sync,
            spell_id=spell_id,
            user_id=user_id,
            session_id=session_id,
            session=session,
            char=char,
            inventory=inventory,
        )
        if owned and isinstance(sp_def, dict):
            resolved_sid = str(sp_extra.get("canonical_spell_id") or sp_def.get("id") or spell_id)
            cleaned["spell_id"] = resolved_sid
            if sp_extra.get("is_pact_skill"):
                cleaned["is_pact_skill"] = True
                cleaned["contract_key"] = sp_extra.get("contract_key", "")
                cleaned["patron_id"] = sp_extra.get("patron_id", "")
            eff_cm, _, _ = _sanitize_spell_cast_fields(cleaned, sp_def)
            sp_stat = str(sp_def.get("stat") or "INT").upper()
            if sp_stat not in db.STAT_COLUMN:
                sp_stat = "INT"
            scen_sp = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
            is_basic = resolved_sid.startswith("awk_basic_")
            cleaned["stat"] = sp_stat
            cleaned["requirement"] = max(5, int(sp_def.get("requirement", 5) or 5))
            cleaned["mp_cost"] = await adb(
                _compute_spell_effective_mp_sync,
                char=char,
                inventory=inventory,
                scenario=scen_sp,
                session_id=session_id,
                sp_def=sp_def,
                cast_mode=eff_cm,
                is_basic_strike=is_basic,
            )
            cleaned["is_basic_strike"] = is_basic
            cleaned["action_category"] = cleaned.get("action_category") or "magic"
            cleaned["label"] = raw_lbl or str(sp_def.get("name") or resolved_sid)
            return cleaned
        _strip_unowned_spell_fields(cleaned)
        raise PermissionError(f"Spell '{spell_id}' is not learned or granted!")

    # 3b. Authoritative Realty Property Deed Purchase Reconciliation
    if not active_enemies and session_id and (
        str(cleaned.get("intent") or "").strip().lower() == "property_purchase"
        or cleaned.get("property_id")
    ):
        from mechanics.world.locations.realty_catalog import (
            resolve_realty_entry,
            find_realty_by_node_id,
            resolve_single_room_unit_template_id,
        )
        prop_id_req = str(cleaned.get("property_id") or "").strip()
        cat_entry = resolve_realty_entry(prop_id_req, session_or_id=session or session_id) if prop_id_req else None
        if not cat_entry and cleaned.get("target_node_id"):
            _raw_tnid = str(cleaned["target_node_id"]).strip()
            cat_entry = find_realty_by_node_id(_raw_tnid, session_or_id=session or session_id)
            if not cat_entry and "__" in _raw_tnid:
                cat_entry = find_realty_by_node_id(_raw_tnid.split("__", 1)[0], session_or_id=session or session_id)
        if cat_entry:
            _prop_target_nid = str(cat_entry["bedroom_node_id"])
            _prop_target_name = str(cat_entry["bedroom_name"])
            _prop_tpl_id = str(
                cat_entry.get("unit_template_id")
                or resolve_single_room_unit_template_id(_prop_target_nid)
            ).strip()
            if _prop_tpl_id:
                from mechanics.world.locations.unit_templates import UNIT_TEMPLATES
                _tpl_rooms = UNIT_TEMPLATES.get(_prop_tpl_id) or []
                _ent_spec = next((r for r in _tpl_rooms if r.get("is_entrance")), None) or (
                    _tpl_rooms[0] if _tpl_rooms else None
                )
                if _ent_spec:
                    _prop_target_nid = f"{cat_entry['bedroom_node_id']}__{_ent_spec['slug']}"
                    _prop_target_name = str(_ent_spec["name"])
            cleaned["stat"] = "FREE"
            cleaned["requirement"] = 0
            cleaned["mp_cost"] = 0
            cleaned["intent"] = "property_purchase"
            cleaned["action_category"] = "movement"
            cleaned["property_id"] = cat_entry["property_id"]
            cleaned["price"] = int(cat_entry["price"])
            cleaned["target_node_id"] = _prop_target_nid
            cleaned["target_location"] = f"{cat_entry['zone_name']} ➔ {cat_entry['name']} ➔ {_prop_target_name}"
            cleaned["label"] = f"[For Sale — {cat_entry['price']}g] Purchase {cat_entry['name']} Deed"
            return cleaned
        cleaned.pop("property_id", None)
        cleaned.pop("price", None)

    # 3c. Verified Portal Crossing / Mobile Vessel Direct Choice
    _req_sub_int = str(cleaned.get("sub_intent") or "").strip().lower()
    if _req_sub_int in ("portal_cross", "starship_jump", "recall_starship"):
        if not active_enemies and session_id:
            from mechanics.world.locations.realms import get_portal_choices_at_node
            curr_nid = (session.get("current_node_id") if isinstance(session, dict) else None) or ""
            if not curr_nid and isinstance(session, dict) and session.get("current_location"):
                curr_nid = await adb(db.resolve_node_id_from_location, session_id, session["current_location"]) or ""
            if curr_nid:
                valid_portals = await adb(get_portal_choices_at_node, session_id, curr_nid)
                req_tr = str(cleaned.get("target_realm_id") or "").strip()
                req_vr = str(cleaned.get("vessel_realm_id") or "").strip()
                req_tn = str(cleaned.get("target_node_id") or "").strip()
                for vp in valid_portals:
                    if str(vp.get("sub_intent") or "").lower() != _req_sub_int:
                        continue
                    if req_tr and str(vp.get("target_realm_id") or "") != req_tr:
                        continue
                    if req_vr and str(vp.get("vessel_realm_id") or "") != req_vr:
                        continue
                    if req_tn and str(vp.get("target_node_id") or "") != req_tn:
                        continue
                    return dict(vp)
        cleaned.pop("sub_intent", None)
        cleaned.pop("target_realm_id", None)
        cleaned.pop("vessel_realm_id", None)
        cleaned.pop("portal_edge_type", None)
        cleaned.pop("target_node_id", None)
        cleaned.pop("target_location", None)

    # 4. Verified World Node Fast-Travel
    _ft_req_intent = str(cleaned.get("intent") or req_intent or "").strip().lower()
    _ft_allow_intents = frozenset({
        "", "fast_travel", "move", "move_location", "travel", "navigate",
        "enter_location", "exit_location", "go_to", "return_home",
    })
    _ft_is_move_cat = (
        str(cleaned.get("action_category") or "").strip().lower() == "movement"
        and _ft_req_intent not in (
            "pact_commune", "pact_seal", "pact_deepen", "pact_sever",
            "pact_haggle", "pact_deaths_door", "pact_provoke_wild",
        )
    )
    if cleaned.get("target_node_id") and session_id and (_ft_req_intent in _ft_allow_intents or _ft_is_move_cat):
        cand_nid = str(cleaned["target_node_id"])
        curr_nid_ft = (session.get("current_node_id") if isinstance(session, dict) else None) or ""
        curr_loc_ft = (session.get("current_location") if isinstance(session, dict) else None) or ""

        def _validate_same_realm_fast_travel_node() -> dict[str, Any] | None:
            from mechanics.world.locations.realms import (
                get_node_realm_id_in_memory,
                is_node_or_realm_hidden_in_memory,
            )

            nodes_list = db.get_session_world_nodes(session_id) or []
            nodes_by_id = {
                str(n["node_id"]): n
                for n in nodes_list
                if isinstance(n, dict) and n.get("node_id")
            }
            target_row = nodes_by_id.get(cand_nid)
            if not target_row:
                return None
            if str(target_row.get("node_type") or "").upper() == "REALM":
                return None
            if is_node_or_realm_hidden_in_memory(cand_nid, nodes_by_id):
                return None
            eff_curr_nid = curr_nid_ft or (
                (db.resolve_node_id_from_location(session_id, curr_loc_ft) or "") if curr_loc_ft else ""
            )
            if eff_curr_nid and eff_curr_nid in nodes_by_id:
                curr_realm_id = get_node_realm_id_in_memory(eff_curr_nid, nodes_by_id)
                cand_realm_id = get_node_realm_id_in_memory(cand_nid, nodes_by_id)
                if curr_realm_id and cand_realm_id and cand_realm_id != curr_realm_id:
                    return None
            return target_row

        wn_row = (await adb(_validate_same_realm_fast_travel_node)) if not active_enemies else None
        if wn_row and not active_enemies:
            cleaned["stat"] = "FREE"
            cleaned["requirement"] = 0
            cleaned["mp_cost"] = 0
            cleaned["intent"] = cleaned.get("intent") or "fast_travel"
            cleaned["action_category"] = cleaned.get("action_category") or "movement"
            cleaned["label"] = raw_lbl or f"Travel to {wn_row.get('name', cand_nid)}"
            return cleaned
        cleaned.pop("target_node_id", None)
        cleaned.pop("target_location", None)

    # 5. Verified Inventory Item Use (ownership validated strictly before stamping ITEM)
    if (
        str(raw_dc.get("stat") or "").upper() == "ITEM"
        or cleaned.get("item_name")
        or cleaned.get("item_id")
        or isinstance(cleaned.get("item"), dict)
    ):
        cand_item_id = _safe_int(
            cleaned.get("item_id")
            or (cleaned["item"].get("id") if isinstance(cleaned.get("item"), dict) else 0),
            0,
        )
        cand_item_name = str(
            cleaned.get("item_name")
            or (cleaned["item"].get("name") if isinstance(cleaned.get("item"), dict) else "")
            or ""
        ).strip()
        inv = inventory
        matched_inv = None
        for _inv_row in (inv or []):
            if not isinstance(_inv_row, dict):
                continue
            _inv_id = _safe_int(_inv_row.get("id"), 0)
            _inv_name = str(_inv_row.get("name") or "").strip()
            if cand_item_id > 0 and _inv_id == cand_item_id:
                matched_inv = _inv_row
                break
            if cand_item_name and _inv_name and _inv_name.lower() == cand_item_name.lower():
                matched_inv = _inv_row
                break
        if matched_inv is not None:
            matched_nm = str(matched_inv.get("name") or "item").strip() or "item"
            cleaned["stat"] = "ITEM"
            cleaned["requirement"] = 0
            cleaned["mp_cost"] = 0
            cleaned["item_id"] = matched_inv.get("id")
            cleaned["item_name"] = matched_nm
            cleaned["item"] = dict(matched_inv)
            cleaned["label"] = (
                raw_lbl
                if (raw_lbl and matched_nm.lower() in raw_lbl.lower())
                else f"Use {matched_nm}"
            )
            return cleaned
        for _it_k in ("item_id", "item_name", "item", "item_consumed"):
            cleaned.pop(_it_k, None)

    # 5b. Entity Contract Turn Intents (`pact_commune`, `pact_seal`, `pact_deepen`, `pact_sever`, `pact_haggle`, `pact_deaths_door`)
    raw_intent = str(cleaned.get("intent") or req_intent or "").strip().lower()
    if raw_intent in (
        "pact_commune", "pact_seal", "pact_deepen", "pact_sever", "pact_haggle", "pact_deaths_door",
    ):
        pact_pid = str(cleaned.get("patron_id") or raw_dc.get("patron_id") or "").strip()
        if pact_pid:
            from mechanics.magic.pacts import is_patron_entity_actor as _is_pat_actor_dc

            _sess_dc = session if isinstance(session, dict) else {}
            _present_pids = {
                str(n.get("patron_id") or "").strip()
                for n in (_sess_dc.get("current_npcs") or ())
                if isinstance(n, dict) and _is_pat_actor_dc(n)
            }
            _ast_dc = _sess_dc.get("_active_astral_patron")
            if isinstance(_ast_dc, dict) and _ast_dc.get("patron_id"):
                _present_pids.add(str(_ast_dc["patron_id"]).strip())
            _pact_channel_dc = str(cleaned.get("pact_channel") or raw_dc.get("pact_channel") or "patron").strip().lower()
            _loc_corpus_dc = " ".join(
                str(_sess_dc.get(k) or "") for k in ("current_node_id", "current_location", "location", "focal_point")
            ).strip().lower()
            _at_shrine_clinic_dc = any(
                k in _loc_corpus_dc
                for k in ("shrine", "temple", "pagoda", "sanctuary", "clinic", "hospital", "infirmary", "medical", "containment", "altar")
            )
            _cur_hp_dc = int(char.get("hp") or 0)
            _max_hp_dc = max(1, int(char.get("max_hp") or 100))

            _pact_eligible = False
            if raw_intent in ("pact_seal", "pact_haggle", "pact_deepen"):
                _pact_eligible = (not active_enemies) and (pact_pid in _present_pids)
            elif raw_intent == "pact_sever":
                _pact_eligible = (not active_enemies) and (
                    _at_shrine_clinic_dc if _pact_channel_dc == "shrine_clinic" else (pact_pid in _present_pids)
                )
            elif raw_intent == "pact_deaths_door":
                from mechanics.magic.pacts import DEATHS_DOOR_PATRON_IDS as _DD_PIDS_DC
                _pact_eligible = (
                    bool(active_enemies)
                    and (pact_pid in _DD_PIDS_DC)
                    and (0 < _cur_hp_dc <= max(1, int(_max_hp_dc * 0.20)))
                )
            elif raw_intent == "pact_commune":
                _pact_eligible = not active_enemies

            if _pact_eligible and raw_intent == "pact_haggle":
                from mechanics.magic.pacts.turn_actions import _has_haggled_patron as _has_hag_dc
                if _has_hag_dc(_sess_dc, pact_pid):
                    _pact_eligible = False

            if _pact_eligible:
                cleaned["intent"] = raw_intent
                cleaned["patron_id"] = pact_pid
                if raw_dc.get("payment_mode") or cleaned.get("payment_mode"):
                    cleaned["payment_mode"] = str(cleaned.get("payment_mode") or raw_dc.get("payment_mode") or "auto").strip().lower()
                if raw_intent == "pact_deaths_door":
                    cleaned["pact_tier"] = 1
                elif raw_dc.get("pact_tier") or cleaned.get("pact_tier"):
                    cleaned["pact_tier"] = max(1, min(3, _safe_int(cleaned.get("pact_tier") or raw_dc.get("pact_tier"), 1)))
                if raw_dc.get("pact_channel") or cleaned.get("pact_channel"):
                    cleaned["pact_channel"] = _pact_channel_dc
                cleaned["mp_cost"] = 0
                if raw_intent == "pact_commune":
                    cleaned["skip_minutes"] = max(15, _safe_int(cleaned.get("skip_minutes"), 15))
                if raw_intent == "pact_haggle":
                    _h_syn = "CHA"
                    _h_req_dc = 6
                    try:
                        from mechanics.magic.pacts import (
                            evaluate_patron_appraisal as _epa_dc,
                            get_patron_by_id as _get_pat_h,
                        )
                        from mechanics.magic.pacts.turn_actions import _get_haggle_override_state as _get_hag_ov_dc
                        _h_pat = _get_pat_h(
                            pact_pid,
                            scenario_or_key=str(_sess_dc.get("scenario") or char.get("scenario") or ""),
                            contained_records=list(_sess_dc.get("contained_anomalies_log") or []),
                        )
                        if isinstance(_h_pat, dict):
                            _cand_syn = str(_h_pat.get("synergy_stat") or "CHA").strip().upper()
                            if _cand_syn in db.STAT_COLUMN:
                                _h_syn = _cand_syn
                            _eff_app_dc = (
                                _get_hag_ov_dc(_sess_dc, pact_pid)
                                or str((_epa_dc(char, _h_pat) or {}).get("state") or "neutral")
                            )
                            _h_req_dc = 7 if _eff_app_dc == "disdained" else 6
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        _h_syn = "CHA"
                        _h_req_dc = 6
                    _raw_h_stat = str(raw_dc.get("stat") or "").strip().upper()
                    h_stat = _raw_h_stat if _raw_h_stat in (_h_syn, "CHA") else _h_syn
                    cleaned["stat"] = h_stat
                    cleaned["requirement"] = _h_req_dc
                else:
                    cleaned["stat"] = "NONE"
                    cleaned["requirement"] = 0
                cleaned["label"] = raw_lbl or raw_intent.replace("_", " ").title()
                return cleaned
            for _pk_strip in ("intent", "patron_id", "payment_mode", "pact_tier", "pact_channel"):
                cleaned.pop(_pk_strip, None)

    # 5c. Freeform dialogue targeting a present Patron NPC (bargain/seal/sever/commune + provocation guard)
    if not active_enemies and isinstance(session, dict) and raw_lbl:
        try:
            from mechanics.magic.pacts import (
                classify_freeform_patron_intent,
                is_patron_entity_actor,
                match_hostile_patron_target,
            )
            _pat_npcs_now = [
                n for n in (session.get("current_npcs") or ())
                if isinstance(n, dict) and is_patron_entity_actor(n)
            ]
            if _pat_npcs_now:
                _cls_pat = classify_freeform_patron_intent(raw_lbl, _pat_npcs_now)
                if _cls_pat is not None:
                    _p_int, _p_id = _cls_pat
                    cleaned["intent"] = _p_int
                    cleaned["patron_id"] = _p_id
                    cleaned["mp_cost"] = 0
                    if _p_int == "pact_commune":
                        cleaned["skip_minutes"] = 15
                    if _p_int == "pact_haggle":
                        _h_target = next((p for p in _pat_npcs_now if str(p.get("patron_id") or "") == _p_id), _pat_npcs_now[0])
                        _syn = str(_h_target.get("synergy_stat") or "CHA").upper()
                        cleaned["stat"] = _syn if _syn in db.STAT_COLUMN else "CHA"
                        _h_req = 6
                        try:
                            from mechanics.magic.pacts import evaluate_patron_appraisal as _epa_ff, get_patron_by_id as _gp_ff
                            _pat_ff = _gp_ff(_p_id, scenario_or_key=str(session.get("scenario") or char.get("scenario") or ""), contained_records=list(session.get("contained_anomalies_log") or []))
                            if isinstance(_pat_ff, dict):
                                from mechanics.magic.pacts.turn_actions import _get_haggle_override_state as _get_hag_ov_ff
                                _h_app = _get_hag_ov_ff(session, _p_id) or str((_epa_ff(char, _pat_ff) or {}).get("state") or "neutral")
                                _h_req = 7 if _h_app == "disdained" else 6
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            _h_req = 6
                        cleaned["requirement"] = _h_req
                    else:
                        cleaned["stat"] = "NONE"
                        cleaned["requirement"] = 0
                    cleaned["label"] = raw_lbl
                    return cleaned
                _t_pn = match_hostile_patron_target(raw_lbl, _pat_npcs_now)
                if _t_pn is not None:
                    if _t_pn.get("is_containment_chamber"):
                        cleaned["intent"] = "pact_ward_glass_blocked"
                        cleaned["patron_id"] = str(_t_pn.get("patron_id") or "")
                        cleaned["stat"] = "NONE"
                        cleaned["requirement"] = 0
                        cleaned["mp_cost"] = 0
                        cleaned["_patron_ward_glass_blocked"] = True
                        return cleaned
                    cleaned["intent"] = "pact_provoke_wild"
                    cleaned["patron_id"] = str(_t_pn.get("patron_id") or "")
                    cleaned["stat"] = "NONE"
                    cleaned["requirement"] = 0
                    cleaned["mp_cost"] = 0
                    return cleaned
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    # 6. Verified Non-Combat Wait/Rest or Present-NPC Dialogue Initiation
    if not active_enemies and raw_intent in ("wait_time", "rest_sleep"):
        if _is_safe_wait_rest_label(raw_lbl):
            cleaned["stat"] = "NONE"
            cleaned["requirement"] = 0
            cleaned["mp_cost"] = 0
            cleaned["intent"] = raw_intent
            cleaned["label"] = raw_lbl or ("Rest" if raw_intent == "rest_sleep" else "Wait")
            return cleaned
        for _w_k in ("intent", "skip_minutes", "sleep_mode"):
            cleaned.pop(_w_k, None)
    if not active_enemies and (
        raw_intent == "dialogue_init"
        or raw_dc.get("_npc_speak_choice")
        or raw_dc.get("_companion_speak_choice")
    ):
        t_npc = str(cleaned.get("target_npc") or "").strip().lower()
        curr_npcs = (session.get("current_npcs") if isinstance(session, dict) else None) or []
        npc_present = any(
            t_npc and t_npc == str(game_engine._get_npc_name(n) or "").strip().lower()
            for n in curr_npcs
        )
        if not npc_present and t_npc and isinstance(session, dict):
            raw_wait = (
                session.get("waiting_outside_companions")
                if "waiting_outside_companions" in session
                else (session.get("extra") or {}).get("waiting_outside_companions")
            )
            waiting_low = {
                str(w.get(k) if isinstance(w, dict) else w).strip().lower()
                for w in (raw_wait or ())
                for k in (("name", "npc_id") if isinstance(w, dict) else ("_",))
                if (w.get(k) if isinstance(w, dict) else w)
            }
            realm_restricted = False
            eff_nid = str(session.get("current_node_id") or "").strip()
            if session_id and eff_nid:
                def _is_companion_realm_restricted() -> bool:
                    from mechanics.world.locations.realms import get_realm_rules_for_node, parse_node_state_json
                    if (get_realm_rules_for_node(session_id, eff_nid) or {}).get("restrict_companions"):
                        return True
                    wn = db.get_world_node(session_id, eff_nid)
                    if isinstance(wn, dict):
                        wn_state = parse_node_state_json(wn.get("state_json"))
                        return bool(wn.get("restrict_companions") or wn_state.get("restrict_companions"))
                    return False

                realm_restricted = await adb(_is_companion_realm_restricted)
            if not realm_restricted and t_npc not in waiting_low:
                party_list = session.get("party_npcs")
                if party_list is None and session_id:
                    party_list = await adb(db.get_session_party_npcs, session_id)
                for c_obj in (party_list or ()):
                    if isinstance(c_obj, dict):
                        c_nm_low = str(c_obj.get("name") or "").strip().lower()
                        c_id_low = str(c_obj.get("npc_id") or "").strip().lower()
                        if (
                            (c_nm_low == t_npc or c_id_low == t_npc)
                            and not (c_obj.get("deceased") or c_obj.get("is_deceased"))
                            and not (c_obj.get("is_anomalous_entity") or c_obj.get("non_hostile_anomaly"))
                            and c_nm_low not in waiting_low
                            and c_id_low not in waiting_low
                        ):
                            npc_present = True
                            break
                    elif isinstance(c_obj, str) and c_obj.strip().lower() == t_npc:
                        npc_present = True
                        break
        if npc_present:
            cleaned["stat"] = "NONE"
            cleaned["requirement"] = 0
            cleaned["mp_cost"] = 0
            cleaned["intent"] = "dialogue_init"
            if raw_dc.get("_companion_speak_choice"):
                cleaned["_companion_speak_choice"] = True
            cleaned["label"] = raw_lbl or f"Speak with {cleaned.get('target_npc')}"
            return cleaned
    if (
        not active_enemies
        and isinstance(session, dict)
        and (
            raw_intent == "dialogue_exit"
            or bool(raw_dc.get("ends_dialogue"))
            or bool(raw_dc.get("_pinned_dialogue_exit"))
        )
    ):
        from mechanics.social.conversation.conversation_choices import build_pinned_leave_choice
        from mechanics.world.venues.mobility import get_session_dialogue_partners
        active_dps = get_session_dialogue_partners(session)
        if active_dps:
            exit_card = build_pinned_leave_choice(active_dps)
            if raw_lbl:
                exit_card["label"] = raw_lbl
            return exit_card

    if not active_enemies and isinstance(session, dict) and isinstance(session.get("_dealt_social_seeds"), list):
        cand_tid = str(raw_dc.get("topic_id") or "").strip()
        if cand_tid:
            matched_seed = next(
                (
                    s for s in session["_dealt_social_seeds"]
                    if isinstance(s, dict) and str(s.get("topic_id") or "").strip() == cand_tid
                ),
                None,
            )
            if matched_seed:
                s_stat = str(matched_seed.get("stat") or "CHA").upper()
                cleaned["stat"] = s_stat if s_stat in db.STAT_COLUMN else "CHA"
                cleaned["requirement"] = max(1, min(14, int(matched_seed.get("dc") or 6)))
                cleaned["mp_cost"] = max(0, int(matched_seed.get("mp_cost") or 0))
                cleaned["topic_id"] = cand_tid
                cleaned["category"] = str(matched_seed.get("category") or cleaned.get("category") or "")
                cleaned["target_npc"] = str(matched_seed.get("target_npc") or cleaned.get("target_npc") or "")
                cleaned["is_covert_ability"] = bool(matched_seed.get("is_covert_ability"))
                cleaned["is_direct_reply"] = bool(matched_seed.get("is_direct_reply"))
                if matched_seed.get("edge_hint"):
                    cleaned["edge_hint"] = str(matched_seed["edge_hint"])
                for _opp_k in ("npc_defending_stat", "category_offset", "leverage_shift"):
                    if matched_seed.get(_opp_k) is not None:
                        cleaned[_opp_k] = int(matched_seed[_opp_k])
                cleaned["_seed_reconciled"] = True
                cleaned["label"] = raw_lbl or "Speak"
                return cleaned

    # 6B. Server-side Join Activity seed reconciliation (F6.1)
    cand_act_key = str(raw_dc.get("activity_key") or "").strip().lower()
    if not active_enemies and (raw_intent == "join_activity" or cand_act_key):
        stage_pool: List[Dict[str, Any]] = []
        if isinstance(session, dict):
            for src_k in ("pre_turn_stage_npcs", "current_npcs"):
                for _sn in (session.get(src_k) or []):
                    if isinstance(_sn, dict):
                        stage_pool.append(_sn)
        cand_tgt_low = str(raw_dc.get("target_npc") or cleaned.get("target_npc") or "").strip().lower()
        matched_npc = None
        matched_act_seed = None
        for _sn in stage_pool:
            _jseed = _sn.get("join_activity_seed")
            if not isinstance(_jseed, dict):
                continue
            _sn_keys = {
                str(_sn.get("name") or "").strip().lower(),
                str(_sn.get("npc_id") or "").strip().lower(),
                str(_sn.get("person_key") or "").strip().lower(),
            }
            _sk = str(_jseed.get("activity_key") or "").strip().lower()
            if (cand_tgt_low and cand_tgt_low in _sn_keys) or (cand_act_key and cand_act_key == _sk):
                matched_npc = _sn
                matched_act_seed = _jseed
                break
        if matched_act_seed is not None and matched_npc is not None:
            from mechanics.social.conversation.activity_tags import get_activity_situational_dc_mod
            _a_stat = str(matched_act_seed.get("stat") or "CHA").strip().upper()
            _a_dc = max(5, min(8, int(matched_act_seed.get("dc") or 6)))
            _a_dc = max(5, min(8, _a_dc + get_activity_situational_dc_mod(matched_npc, "join_activity", raw_lbl)))
            cleaned["stat"] = _a_stat if _a_stat in db.STAT_COLUMN else "CHA"
            cleaned["requirement"] = _a_dc
            cleaned["mp_cost"] = 0
            cleaned["intent"] = "join_activity"
            cleaned["action_category"] = "social"
            cleaned["target_npc"] = str(matched_npc.get("name") or raw_dc.get("target_npc") or "")
            cleaned["activity_key"] = str(matched_act_seed.get("activity_key") or cand_act_key)
            cleaned["_activity_reconciled"] = True
            cleaned["label"] = raw_lbl or f"Join {cleaned['target_npc']} ({cleaned['activity_key']})"
            return cleaned

    # 6C. Server-side Epistemic Containment & Hush Bribe verification (D-6 / B16)
    _CONTAINMENT_SUB_INTENTS = {
        "hush_bribe",
        "threaten_silence",
        "confide",
        "deny",
        "present_proof",
        "destroy_proof",
        "discretion_request",
        "use_leverage",
        "warn_target",
    }
    cand_sub_intent = str(raw_dc.get("sub_intent") or cleaned.get("sub_intent") or "").strip().lower()
    if not active_enemies and (raw_intent == "epistemic_containment" or cand_sub_intent in _CONTAINMENT_SUB_INTENTS):
        eff_sub = cand_sub_intent if cand_sub_intent in _CONTAINMENT_SUB_INTENTS else "discretion_request"
        cand_fkey = str(raw_dc.get("fact_key") or cleaned.get("fact_key") or "").strip()
        cand_tgt = str(raw_dc.get("target_npc") or cleaned.get("target_npc") or "").strip()
        cand_tgt_k = cand_tgt.lower().replace(" ", "_")

        def _load_epistemic_containment_bundle() -> tuple[Any, bool, int]:
            if not (session_id and cand_fkey):
                return None, False, 0
            with db.ReadUnitOfWork():
                f_row = db.get_epistemic_fact(session_id, cand_fkey)
                t_rows = (
                    db.get_epistemic_knowledge_rows(session_id, fact_key=cand_fkey, holder_actor_key=cand_tgt_k)
                    if (f_row and cand_tgt_k)
                    else []
                )
                t_know = t_rows[0] if t_rows else None
                forged_hid = bool(
                    eff_sub in ("hush_bribe", "threaten_silence", "discretion_request", "deny")
                    and isinstance(t_know, dict)
                    and int(t_know.get("player_aware") or 0) == 0
                )
                ex_dc = 0
                if (
                    f_row
                    and not forged_hid
                    and eff_sub in ("hush_bribe", "threaten_silence", "discretion_request")
                    and cand_tgt_k
                ):
                    subj_k = str(f_row.get("subject_actor_key") or "").strip().lower().replace(" ", "_")
                    if subj_k:
                        from mechanics.social.relationships import relationship_graph as _rg_ep
                        from mechanics.social.epistemic.epistemic_engine import _is_kin_roommate_or_best_friend
                        _ties = _rg_ep.get_ties(session_id, cand_tgt_k) if session_id else []
                        _contacts = db.get_contacts(session_id) if session_id else []
                        if _is_kin_roommate_or_best_friend(
                            subj_k, cand_tgt_k, social_ties=_ties, contacts=_contacts
                        ):
                            ex_dc = 2
                return f_row, forged_hid, ex_dc

        fact_row, _forged_hidden, _pre_extra_dc = await adb(_load_epistemic_containment_bundle)
        if not fact_row or _forged_hidden:
            for _ek in (
                "intent",
                "sub_intent",
                "fact_key",
                "target_npc",
                "hush_gold",
                "hush_gold_override",
                "effective_dc_mod",
                "_epistemic_verified",
            ):
                cleaned.pop(_ek, None)
        else:
            severity_val = int((fact_row or {}).get("severity") or 1)
            extra_dc = _pre_extra_dc
            req_gold = 0
            if eff_sub == "hush_bribe":
                req_gold = max(25, 25 * max(1, severity_val))
                client_gold = int(raw_dc.get("hush_gold") or 0)
                if client_gold > req_gold:
                    req_gold = client_gold
                char_gold = int((char or {}).get("gold") or 0)
                if char_gold < req_gold:
                    raise ValueError(f"Insufficient gold for hush bribe ({char_gold}g < {req_gold}g)")
            if eff_sub == "threaten_silence":
                e_stat, base_dc = "STR", 7
            elif eff_sub in ("present_proof", "destroy_proof"):
                e_stat, base_dc = "INT", 6
            else:
                e_stat, base_dc = "CHA", 6 + (1 if eff_sub == "use_leverage" else 0)
            cleaned.update({
                "stat": e_stat,
                "requirement": max(5, min(14, base_dc + extra_dc)),
                "mp_cost": 0,
                "intent": "epistemic_containment",
                "sub_intent": eff_sub,
                "fact_key": cand_fkey,
                "target_npc": cand_tgt,
                "hush_gold": req_gold,
                "effective_dc_mod": extra_dc,
                "_epistemic_verified": True,
                "action_category": "social",
                "label": raw_lbl or f"{eff_sub.replace('_', ' ').title()}",
            })
            return cleaned

    # 3d. Lone-Witness Scandal Hush Utility Choice
    _raw_topic_id_dc = str(raw_dc.get("topic_id") or cleaned.get("topic_id") or "").strip()
    if (
        not active_enemies
        and (cand_sub_intent == "hush_secret" or _raw_topic_id_dc.startswith("utility:hush_secret:"))
    ):
        _sc_partner_k = str(raw_dc.get("scandal_partner_key") or cleaned.get("scandal_partner_key") or "").strip().lower()
        if not _sc_partner_k and _raw_topic_id_dc.startswith("utility:hush_secret:"):
            _sc_partner_k = _raw_topic_id_dc.split("utility:hush_secret:", 1)[1].strip().lower()
        _cand_h_tgt = str(raw_dc.get("target_npc") or cleaned.get("target_npc") or "").strip()
        _raw_h_stat = str(raw_dc.get("stat") or "CHA").strip().upper()
        _eff_h_stat = _raw_h_stat if _raw_h_stat in ("CHA", "INT", "STR") else "CHA"
        _valid_hush = False
        if session_id and _sc_partner_k:
            def _check_hush_tie() -> bool:
                with db.ReadUnitOfWork():
                    t_rows = db.get_session_active_social_ties(int(session_id)) or []
                    for tr in t_rows:
                        td = dict(tr)
                        if str(td.get("visibility") or "").strip().lower() != "witnessed":
                            continue
                        pa = str(td.get("person_a_key") or "").strip().lower()
                        pb = str(td.get("person_b_key") or "").strip().lower()
                        if (pa == "player" and pb == _sc_partner_k) or (pb == "player" and pa == _sc_partner_k):
                            return True
                    return False
            _valid_hush = await adb(_check_hush_tie)
        if _valid_hush:
            cleaned.update({
                "stat": _eff_h_stat,
                "requirement": 7,
                "mp_cost": 0,
                "intent": "social",
                "sub_intent": "hush_secret",
                "scandal_partner_key": _sc_partner_k,
                "target_npc": _cand_h_tgt,
                "action_category": "social",
                "label": raw_lbl or f"Hush {_cand_h_tgt or 'witness'}",
            })
            return cleaned
        cleaned.pop("sub_intent", None)
        cleaned.pop("scandal_partner_key", None)

    # 6D. Server-side Anomalous Site Puzzle / Harvest Reconciliation
    if (
        not active_enemies
        and session_id
        and raw_intent == "anomalous_site_action"
        and str(cleaned.get("site_action") or "").strip().lower() in ("puzzle_step", "harvest", "overdraw")
        and cleaned.get("site_id")
    ):
        try:
            from mechanics.world.anomalies.sites import build_site_harvest_choices, build_site_puzzle_choices
            _cur_day_s = int((session or {}).get("current_day", 1) or 1)
            _cur_min_s = _safe_minute((session or {}).get("current_minute"), 720)
            _cur_loc_s = str((session or {}).get("current_location") or "")
            _cur_nid_s = str((session or {}).get("current_node_id") or "")
            _cur_scen_s = str((session or {}).get("scenario") or "anomalous_incursions")

            def _build_site_reconcile_cards() -> list:
                return (
                    build_site_puzzle_choices(
                        int(session_id),
                        location_str=_cur_loc_s,
                        node_id=_cur_nid_s,
                        scen_key=_cur_scen_s,
                        current_day=_cur_day_s,
                        current_minute=_cur_min_s,
                        inventory=inventory,
                        session=session,
                    )
                    + build_site_harvest_choices(
                        int(session_id),
                        location_str=_cur_loc_s,
                        node_id=_cur_nid_s,
                        scen_key=_cur_scen_s,
                        current_day=_cur_day_s,
                    )
                )

            _cand_cards_s = await adb(_build_site_reconcile_cards)
            _req_sa = str(cleaned.get("site_action") or "").strip().lower()
            _req_sid = str(cleaned.get("site_id") or "").strip().lower()
            _req_ward = bool(cleaned.get("use_ward"))
            _matched_s = next(
                (
                    c for c in _cand_cards_s
                    if str(c.get("site_action") or "").lower() == _req_sa
                    and str(c.get("site_id") or "").lower() == _req_sid
                    and (_req_sa != "puzzle_step" or bool(c.get("use_ward")) == _req_ward)
                ),
                None,
            )
            if _matched_s:
                cleaned.update(_matched_s)
                return cleaned
        except Exception:
            pass
        for _sk_k in ("site_action", "site_id", "step_index", "use_ward", "ward_item_name"):
            cleaned.pop(_sk_k, None)

    # 6E. Verified Examine Ground Item / Pickable Prop Pickup Reconciliation
    pickup_cand_raw = str(cleaned.get("pickup_item_name") or "").strip()
    if pickup_cand_raw:
        matched_pickup_raw = None
        matched_pickup_display = None
        try:
            from mechanics.narrative.scene.examine import _PICKABLE_PROP_KEYWORDS, _strip_item_tags

            phys_pick = (
                (session.get("physical_state") if isinstance(session, dict) else None)
                or (await adb(db.get_session_physical_state, session_id) if session_id else None)
                or {}
            )
            pickup_cand_clean_low = _strip_item_tags(pickup_cand_raw).lower()
            pickup_cand_raw_low = pickup_cand_raw.lower()

            for d_item in (phys_pick.get("dropped_items") or [] if isinstance(phys_pick, dict) else []):
                raw_d = str(d_item.get("name") or "").strip() if isinstance(d_item, dict) else str(d_item or "").strip()
                if not raw_d:
                    continue
                clean_d = _strip_item_tags(raw_d)
                if raw_d.lower() == pickup_cand_raw_low or (clean_d and clean_d.lower() == pickup_cand_clean_low):
                    matched_pickup_raw = raw_d
                    matched_pickup_display = clean_d or raw_d
                    break

            if not matched_pickup_raw and isinstance(phys_pick, dict) and isinstance(phys_pick.get("props"), dict):
                for pk, pv in phys_pick["props"].items():
                    raw_pk = str(pk or "").strip()
                    if not raw_pk:
                        continue
                    pv_low = str(pv or "").strip().lower()
                    if not any(kw in pv_low for kw in _PICKABLE_PROP_KEYWORDS):
                        continue
                    clean_pk = _strip_item_tags(raw_pk)
                    if raw_pk.lower() == pickup_cand_raw_low or (clean_pk and clean_pk.lower() == pickup_cand_clean_low):
                        matched_pickup_raw = raw_pk
                        matched_pickup_display = clean_pk or raw_pk
                        break
        except Exception:
            matched_pickup_raw = None

        if matched_pickup_raw:
            cleaned.update({
                "label": raw_lbl or f"Pick up {matched_pickup_display}",
                "stat": "FREE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "general_action",
                "sub_intent": "pickup_item",
                "pickup_item_name": matched_pickup_raw,
                "_server_stamped": True,
            })
            return cleaned
        cleaned.pop("pickup_item_name", None)

    # 7. UI Tactical/Stealth/Dialogue Fallback Cards & Unmatched Payloads -> Deterministic Rolled Check (DC >= 6, NEVER FREE/NONE)
    act_cat_hint = str(cleaned.get("action_category") or "").strip().lower()
    choice_type_hint = str(cleaned.get("choice_type") or "").strip().lower()
    raw_stat_hint = str(raw_dc.get("stat") or "").strip().upper()
    try:
        raw_req_val = int(raw_dc.get("requirement", 0) or 0)
    except (TypeError, ValueError):
        raw_req_val = 0
    enforced_req = max(6, min(20, raw_req_val))
    if not active_enemies and isinstance(session, dict):
        _tgt_act_low = str(cleaned.get("target_npc") or raw_dc.get("target_npc") or "").strip().lower()
        _act_npcs = list(session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [])
        _matched_act_npc = next(
            (
                _an for _an in _act_npcs
                if isinstance(_an, dict) and _tgt_act_low and _tgt_act_low in {
                    str(_an.get("name") or "").strip().lower(),
                    str(_an.get("npc_id") or "").strip().lower(),
                    str(_an.get("person_key") or "").strip().lower(),
                }
            ),
            None,
        )
        if _matched_act_npc is not None:
            from mechanics.social.conversation.activity_tags import get_activity_situational_dc_mod
            enforced_req = max(
                4,
                min(20, enforced_req + get_activity_situational_dc_mod(_matched_act_npc, str(cleaned.get("intent") or raw_intent or ""), raw_lbl)),
            )

    inferred_stat = ""
    try:
        from mechanics.narrative.scene.intent import IntentCategory, classify_action_intent
        parsed_intent = classify_action_intent(raw_lbl or "Act")
        p_cat = getattr(parsed_intent, "category", None)
        if p_cat in (
            IntentCategory.AFFECTION_TOUCH,
            IntentCategory.ROMANTIC_CONFESSION,
            IntentCategory.SOCIAL_INVITE,
            IntentCategory.PARTY_RECRUIT,
        ):
            inferred_stat = "CHA"
        elif p_cat == IntentCategory.STEALTH_COVERT:
            inferred_stat = "INT" if getattr(parsed_intent, "sub_target", "") == "lockpick" else "AGI"
        elif p_cat == IntentCategory.INVESTIGATE_CLUE:
            inferred_stat = "PER"
    except Exception:
        inferred_stat = ""

    if is_stealth_req or act_cat_hint == "stealth":
        c_stat = "AGI"
    elif active_enemies or act_cat_hint in ("attack", "tactic", "combat_attack"):
        c_stat = raw_stat_hint if raw_stat_hint in db.STAT_COLUMN else "STR"
    elif inferred_stat in db.STAT_COLUMN:
        c_stat = inferred_stat
    elif choice_type_hint in ("dialogue", "social", "intimate", "romance"):
        c_stat = "CHA"
    elif raw_stat_hint in db.STAT_COLUMN:
        c_stat = raw_stat_hint
    else:
        c_stat = "PER"

    cleaned.update({
        "stat": c_stat,
        "requirement": enforced_req,
        "mp_cost": max(0, _safe_int(cleaned.get("mp_cost"), 0)),
        "action_category": cleaned.get("action_category") or ("dialogue" if c_stat == "CHA" else "custom"),
        "intent": cleaned.get("intent") or "general_action",
        "label": raw_lbl or "Action",
    })
    return cleaned


async def prepare_and_roll_action(
    session_id: int,
    user_id: int,
    raw_pick: Dict[str, Any],
    session: Optional[Dict[str, Any]] = None,
    char: Optional[Dict[str, Any]] = None,
    choices: Optional[List[Dict[str, Any]]] = None,
    enforce_explicit_mp: bool = True,
) -> Dict[str, Any]:
    """
    Single source of truth for pre-turn action classification, MP/Item/Gold deduction,
    NPC trait & intimate DC modifiers, and deterministic skill check rolling for the Web API.
    """
    from mechanics.system import skill_check
    from mechanics.narrative.scene.intent import classify_action_intent
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    from mechanics.characters.traits import get_combined_dc_modifiers
    from mechanics.intimacy import calculate_intimate_action_dc_modifier

    # Idempotency guard: if raw_pick is already a resolved action with a CheckResult, return it directly
    if (
        isinstance(raw_pick, dict)
        and not raw_pick.get("_untrusted_client_pick")
        and raw_pick.get("check") is not None
        and raw_pick.get("char")
    ):
        chk = raw_pick["check"]
        if isinstance(chk, dict):
            raw_pick = dict(raw_pick)
            raw_pick["check"] = skill_check.CheckResult(
                chance=int(chk.get("chance") if chk.get("chance") is not None else 100),
                roll=float(chk.get("roll") if chk.get("roll") is not None else 100.0),
                tier=str(chk.get("tier") or "success"),
                tier_label=str(chk.get("tier_label") or "Success"),
                succeeded=bool(chk.get("succeeded", True)),
                requirement=int(chk.get("requirement", raw_pick.get("requirement", 0)) or 0),
            )
        return raw_pick

    _pt_timer = get_active_turn_timer()
    _t_prep_start = time.perf_counter()
    _prep_preload_ms = 0.0
    _prep_classify_ms = 0.0

    _caller_supplied_session = session is not None
    _t_bundle_start = time.perf_counter()

    def _preload_prepare_bundle_and_hydrate() -> Dict[str, Any]:
        with db.ReadUnitOfWork():
            bundle = db.preload_prepare_action_bundle(
                session_id,
                user_id,
                session=session,
                char=char,
            )
            eff_s = bundle.get("session")
            if isinstance(eff_s, dict) and eff_s.get("id"):
                from mechanics.items.consumables.usage import hydrate_session_npc_consumable_statuses

                if _caller_supplied_session:
                    eff_s = dict(eff_s)
                    bundle["session"] = eff_s
                hydrate_session_npc_consumable_statuses(eff_s)
                eff_c = bundle.get("char")
                try:
                    from mechanics.system.calendar_context import (
                        resolve_session_festival_context as _resolve_festival_ctx_pre,
                    )

                    _strip_f_pre = bool(
                        eff_s.get("_has_child_romance_block")
                        or (isinstance(eff_c, dict) and is_child_player_profile(eff_s, eff_c))
                    )
                    bundle["festival_dc_ctx"] = _resolve_festival_ctx_pre(
                        int(eff_s["id"]),
                        eff_s,
                        nodes=bundle.get("world_nodes"),
                        strip_nsfw=_strip_f_pre,
                        include_birthdays=False,
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    bundle["festival_dc_ctx"] = None
            return bundle

    _pre_bundle = await adb(_preload_prepare_bundle_and_hydrate)
    _prep_preload_ms += (time.perf_counter() - _t_bundle_start) * 1000.0
    if session is None:
        if not _pre_bundle.get("session"):
            raise ValueError(f"Session {session_id} not found")
        session = dict(_pre_bundle["session"])
    elif isinstance(_pre_bundle.get("session"), dict):
        session = dict(_pre_bundle["session"])

    if not _pre_bundle.get("char"):
        raise LookupError("Character not found")
    char = dict(_pre_bundle["char"])

    if isinstance(session, dict) and session.get("id") and "_world_events_snapshot" not in session:
        we_snap_val = _pre_bundle.get("world_events_snapshot")
        session["_world_events_snapshot"] = we_snap_val if we_snap_val is not None else {}

    # Normalize payload fields from client request
    choice_index = raw_pick.get("choice_index")
    custom_text = raw_pick.get("custom_action_text") or raw_pick.get("custom_text")
    direct_choice = raw_pick.get("direct_choice")
    combat_target = raw_pick.get("combat_target")
    req_intent = raw_pick.get("intent")
    req_target_npc = raw_pick.get("target_npc") or raw_pick.get("target_name")
    req_skip_minutes = raw_pick.get("skip_minutes")
    req_sleep_mode = raw_pick.get("sleep_mode")
    req_item_id = raw_pick.get("item_id")
    req_target_type = raw_pick.get("target_type")
    req_target_name = raw_pick.get("target_name") or raw_pick.get("target_npc")
    req_target_user_id = raw_pick.get("target_user_id")
    req_prop_slug_early = _coerce_target_prop_slug(raw_pick.get("target_prop_slug"))
    req_prop_action_early = _coerce_prop_action(raw_pick.get("prop_action"))
    req_sub_intent_early = str(raw_pick.get("sub_intent") or "").strip().lower()
    req_spell_id = str(raw_pick.get("spell_id") or "").strip() or None
    req_cast_mode = str(raw_pick.get("cast_mode") or "").strip().lower() or None
    req_ally_target = str(raw_pick.get("ally_target") or "").strip() or None
    req_imbue_element = str(raw_pick.get("imbue_element") or "").strip().lower() or None
    is_item_action = bool(raw_pick.get("is_item_action") or raw_pick.get("stat") == "ITEM")
    is_stealth_req = bool(
        raw_pick.get("is_stealth")
        or (raw_pick.get("stance") == "stealth")
        or (isinstance(raw_pick.get("action"), dict) and (raw_pick["action"].get("is_stealth") or raw_pick["action"].get("stance") == "stealth"))
    )

    if isinstance(raw_pick.get("action"), dict):
        nested = raw_pick["action"]
        if choice_index is None and "choice_index" in nested:
            choice_index = nested.get("choice_index")
        if not custom_text:
            custom_text = nested.get("custom_action_text") or nested.get("custom_text")
        if direct_choice is None and isinstance(nested.get("direct_choice"), dict):
            direct_choice = nested.get("direct_choice")
        if not combat_target and nested.get("combat_target"):
            combat_target = nested.get("combat_target")
        if not req_intent and nested.get("intent"):
            req_intent = nested.get("intent")
        if not req_target_npc and (nested.get("target_npc") or nested.get("target_name")):
            req_target_npc = nested.get("target_npc") or nested.get("target_name")
        if req_skip_minutes is None and nested.get("skip_minutes") is not None:
            req_skip_minutes = nested.get("skip_minutes")
        if not req_sleep_mode and nested.get("sleep_mode"):
            req_sleep_mode = nested.get("sleep_mode")
        if req_item_id is None and nested.get("item_id") is not None:
            req_item_id = nested.get("item_id")
        if not req_target_type and nested.get("target_type"):
            req_target_type = nested.get("target_type")
        if not req_target_name and (nested.get("target_name") or nested.get("target_npc")):
            req_target_name = nested.get("target_name") or nested.get("target_npc")
        if req_target_user_id is None and nested.get("target_user_id") is not None:
            req_target_user_id = nested.get("target_user_id")
        if not req_prop_slug_early and nested.get("target_prop_slug"):
            req_prop_slug_early = _coerce_target_prop_slug(nested.get("target_prop_slug"))
        if not req_prop_action_early and nested.get("prop_action"):
            req_prop_action_early = _coerce_prop_action(nested.get("prop_action"))
        if not req_sub_intent_early and nested.get("sub_intent"):
            req_sub_intent_early = str(nested.get("sub_intent") or "").strip().lower()
        if not req_spell_id and nested.get("spell_id"):
            req_spell_id = str(nested.get("spell_id") or "").strip() or None
        if not req_cast_mode and nested.get("cast_mode"):
            req_cast_mode = str(nested.get("cast_mode") or "").strip().lower() or None
        if not req_ally_target and nested.get("ally_target"):
            req_ally_target = str(nested.get("ally_target") or "").strip() or None
        if not req_imbue_element and nested.get("imbue_element"):
            req_imbue_element = str(nested.get("imbue_element") or "").strip().lower() or None

    if direct_choice is None and choice_index is None and not custom_text and req_spell_id:
        direct_choice = {"spell_id": req_spell_id}
    if (
        direct_choice is None
        and choice_index is None
        and not custom_text
        and isinstance(raw_pick.get("action"), dict)
    ):
        _act_nested_p = raw_pick["action"]
        if (
            str(_act_nested_p.get("intent") or "").strip().lower()
            in ("pact_commune", "pact_seal", "pact_deepen", "pact_sever", "pact_haggle", "pact_deaths_door")
            and _act_nested_p.get("patron_id")
        ):
            direct_choice = dict(_act_nested_p)
    if isinstance(direct_choice, dict) and direct_choice:
        _merged_dc = dict(direct_choice)
        if req_spell_id and not _merged_dc.get("spell_id"):
            _merged_dc["spell_id"] = req_spell_id
        if req_cast_mode:
            _merged_dc["cast_mode"] = req_cast_mode
        if req_ally_target:
            _merged_dc["ally_target"] = req_ally_target
        if req_imbue_element:
            _merged_dc["imbue_element"] = req_imbue_element
        direct_choice = _merged_dc

    _rejected_custom_prop_meta = False
    _blocked_spoofed_wait = False
    # Untrusted Web picks: client-supplied prop/sub-intent metadata is only honored on custom
    # turns after server-side validation against the live room props (see custom branch below).
    _untrusted_pick = bool(raw_pick.get("_untrusted_client_pick"))
    _client_prop_validated = False
    _fp_is_step_out = False
    _fp_is_anchor_act = False
    _is_custom_shape = bool(custom_text and choice_index is None and not direct_choice)
    if _untrusted_pick and not _is_custom_shape:
        req_prop_slug_early = ""
        req_prop_action_early = ""
        req_sub_intent_early = ""
    if req_prop_action_early == "hide" and not _is_custom_shape:
        is_stealth_req = True

    user_settings = _pre_bundle.get("settings") or {}
    check_mode = user_settings.get("debug_check_mode", "off")
    preloaded_inventory: Optional[List[Dict[str, Any]]] = _pre_bundle.get("inventory")
    preloaded_factions: Optional[List[Dict[str, Any]]] = _pre_bundle.get("factions")
    preloaded_world_nodes: Optional[List[Dict[str, Any]]] = _pre_bundle.get("world_nodes")

    chosen: Dict[str, Any] = {}
    classification: Dict[str, Any] = {}
    inventory: Optional[List[Dict[str, Any]]] = preloaded_inventory
    is_custom = False
    is_standalone_direct_choice = False
    action_type = "choice"

    if choices is None and isinstance(session, dict):
        choices = session.get("choices") or []
    if isinstance(choices, list) and choices and isinstance(session, dict):
        from mechanics.social.conversation.conversation_choices import (
            ensure_active_dialogue_exit_choice,
            has_dialogue_exit_choice,
        )
        if not has_dialogue_exit_choice(choices):
            choices = await adb(ensure_active_dialogue_exit_choice, choices, session=session)

    if (req_intent in ("use_item", "gift_offer", "share_consumable") or req_item_id is not None) and not direct_choice and choice_index is None:
        from mechanics.combat import is_in_combat as _early_is_combat
        from mechanics.items.consumables import (
            classify_consumable_usage_mode,
            is_hostile_or_covert_consumable,
        )
        from mechanics.stealth import is_actor_hidden as _early_is_hidden

        if inventory is None:
            inventory = await adb(db.get_inventory, user_id)
        matched_db_item = None
        if req_item_id is not None:
            try:
                req_iid_int = int(req_item_id)
                matched_db_item = next(
                    (dict(it) for it in (inventory or []) if isinstance(it, dict) and int(it.get("id") or 0) == req_iid_int),
                    None,
                )
            except (TypeError, ValueError):
                matched_db_item = None
        if matched_db_item is None:
            cand_item_nm = str(
                raw_pick.get("item_name")
                or (raw_pick["action"].get("item_name") if isinstance(raw_pick.get("action"), dict) else "")
                or ""
            ).strip().lower()
            if cand_item_nm:
                matched_db_item = next(
                    (dict(it) for it in (inventory or []) if isinstance(it, dict) and str(it.get("name") or "").strip().lower() == cand_item_nm),
                    None,
                )
        if matched_db_item is None:
            raise ValueError("Item not found in your inventory.")

        eff_target_type = str(req_target_type or "self").strip().lower()
        eff_target_name = str(req_target_name or req_target_npc or combat_target or "self").strip()
        eff_target_uid: Optional[int] = None
        if req_target_user_id is not None:
            try:
                eff_target_uid = int(req_target_user_id)
            except (TypeError, ValueError):
                eff_target_uid = None
        in_combat_early = bool(isinstance(session, dict) and _early_is_combat(session))

        await _validate_consumable_turn_guards(
            item=matched_db_item,
            session=session,
            session_id=session_id,
            char=char,
            target_type=eff_target_type,
            target_name=eff_target_name,
            target_user_id=eff_target_uid,
            in_combat=in_combat_early,
            is_gift=(req_intent == "gift_offer"),
            is_share=(req_intent == "share_consumable"),
        )

        if req_intent == "share_consumable":
            if eff_target_type == "self" or not eff_target_name or eff_target_name.lower() in ("self", "yourself", "me"):
                raise ValueError("Select a companion, NPC, or party member to share this with.")
            if eff_target_type == "player" and eff_target_uid is not None:
                if int(eff_target_uid) == int(user_id):
                    raise ValueError("Select another player or NPC to share this with.")
                if session_id:
                    allowed_uids = set(await adb(db.get_session_participant_user_ids, int(session_id)) or [])
                    if allowed_uids and int(eff_target_uid) not in allowed_uids:
                        raise ValueError("Selected partner is not in this session.")
            chosen = {
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "label": custom_text or f"Share {matched_db_item['name']} with {eff_target_name}",
                "action_category": "social",
                "intent": "share_consumable",
                "sub_intent": "share_consumable",
                "item_id": matched_db_item.get("id"),
                "item_name": matched_db_item.get("name", ""),
                "item": dict(matched_db_item),
                "target_type": eff_target_type or "npc",
                "target_npc": eff_target_name,
                "target_name": eff_target_name,
                "target_user_id": eff_target_uid,
                "item_consumed": False,
            }
        elif req_intent == "gift_offer":
            if in_combat_early:
                raise ValueError("Cannot give gifts during combat.")
            if bool(matched_db_item.get("equipped")):
                raise ValueError("Unequip the item before giving it away.")
            if bool(matched_db_item.get("is_pact_locked")):
                raise ValueError("Pact-bound items cannot be given away.")
            if eff_target_type == "player" and eff_target_uid is not None:
                if int(eff_target_uid) == int(user_id):
                    raise ValueError("Cannot transfer an item to yourself.")
                if session_id:
                    allowed_uids = set(await adb(db.get_session_participant_user_ids, int(session_id)) or [])
                    if allowed_uids and int(eff_target_uid) not in allowed_uids:
                        raise ValueError("Selected recipient is not in this session.")
                slot_cost = int(matched_db_item["slot_cost"]) if matched_db_item.get("slot_cost") is not None else 1
                if slot_cost > 0:
                    can_fit = await adb(
                        db.can_add_item,
                        int(eff_target_uid),
                        slot_cost=slot_cost,
                        name=str(matched_db_item.get("name") or ""),
                        item_type=str(matched_db_item.get("item_type") or "Misc"),
                        effect=str(matched_db_item.get("effect") or ""),
                    )
                    if not can_fit:
                        raise ValueError(f"{eff_target_name or 'Recipient'}'s backpack is full.")
            chosen = {
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "label": custom_text or f"Give {matched_db_item['name']} to {eff_target_name}",
                "action_category": "gift_offer",
                "intent": "gift_offer",
                "sub_intent": "gift_offer",
                "item_id": matched_db_item.get("id"),
                "item_name": matched_db_item.get("name", ""),
                "item": dict(matched_db_item),
                "target_type": eff_target_type or "npc",
                "target_npc": eff_target_name,
                "target_name": eff_target_name,
                "target_user_id": eff_target_uid,
                "item_consumed": False,
            }
        else:
            use_stat = "ITEM"
            use_dc = 0
            use_sub_intent = "use_item"
            use_is_stealth = is_stealth_req
            if eff_target_type in ("npc", "contact", "companion") and not in_combat_early:
                hostile_cov = is_hostile_or_covert_consumable(matched_db_item)
                if hostile_cov:
                    it_low_ts = f"{matched_db_item.get('name', '')} {matched_db_item.get('effect', '')}".lower()
                    is_aphrodisiac = any(k in it_low_ts for k in ("aphrodisiac", "love potion")) and not any(
                        k in it_low_ts for k in ("poison", "sleep", "sedative", "paralyz", "toxin", "venom")
                    )
                    if is_aphrodisiac and session_id:
                        npc_contact = await adb(db.get_contact, int(session_id), eff_target_name.lower().replace(" ", "_"), int(char.get("id", 0) or 0))
                        if not npc_contact:
                            all_contacts = await adb(db.get_contacts, int(session_id), int(char.get("id", 0) or 0)) or []
                            eff_low_c = eff_target_name.strip().lower()
                            npc_contact = next(
                                (c for c in all_contacts if str(c.get("name") or "").strip().lower() == eff_low_c),
                                None,
                            )
                        c_score = int((npc_contact or {}).get("relationship_score") or 0)
                        c_track = str((npc_contact or {}).get("relationship_track") or (npc_contact or {}).get("track") or "").strip().lower()
                        if c_score >= 60 or c_track == "romantic":
                            hostile_cov = False
                if hostile_cov:
                    if is_stealth_req or (isinstance(session, dict) and _early_is_hidden(session, user_id)):
                        use_stat = "AGI"
                        use_dc = 8
                        use_sub_intent = "covert_dose"
                        use_is_stealth = True
                    elif (
                        classify_consumable_usage_mode(matched_db_item) in ("hybrid", "narrative")
                        and str(matched_db_item.get("item_type") or "").strip().lower() in ("drink", "food", "potion", "consumable")
                    ):
                        use_stat = "CHA"
                        use_dc = 9
                        use_sub_intent = "persuade_consume"
                    else:
                        use_stat = "AGI"
                        use_dc = 9
                        use_sub_intent = "force_consume"
            chosen = {
                "stat": use_stat,
                "requirement": use_dc,
                "mp_cost": 0,
                "label": custom_text or f"Use {matched_db_item['name']}",
                "action_category": "item",
                "intent": "use_item",
                "sub_intent": use_sub_intent,
                "item_id": matched_db_item.get("id"),
                "item_name": matched_db_item.get("name", ""),
                "item": dict(matched_db_item),
                "target_type": eff_target_type,
                "target_npc": eff_target_name if eff_target_type != "self" else "",
                "target_name": eff_target_name,
                "target_user_id": eff_target_uid,
                "combat_target": combat_target or (eff_target_name if eff_target_type in ("enemy", "monster") else None),
                "item_consumed": False,
                "is_stealth": use_is_stealth,
            }
            _req_nested_act = raw_pick.get("action") if isinstance(raw_pick.get("action"), dict) else {}
            _req_act_type_low = str(
                raw_pick.get("action_type") or _req_nested_act.get("action_type") or ""
            ).strip().lower()
            _is_req_quick_belt = bool(
                _req_act_type_low == "quick_belt_item"
                or raw_pick.get("quick_belt_item")
                or raw_pick.get("is_quick_belt")
                or _req_nested_act.get("quick_belt_item")
                or _req_nested_act.get("is_quick_belt")
            )
            if _is_req_quick_belt and in_combat_early:
                chosen["action_type"] = "quick_belt_item"
                chosen["action_priority"] = 100
            if use_is_stealth:
                is_stealth_req = True
    elif is_item_action and not direct_choice and choice_index is None:
        chosen = {
            "stat": "ITEM",
            "requirement": 0,
            "mp_cost": 0,
            "label": custom_text or f"Use {raw_pick.get('item_name', 'item')}",
            "action_category": "item",
            "intent": "general_action",
            "sub_intent": "use_item",
            "item_name": raw_pick.get("item_name", ""),
            "item": raw_pick.get("item"),
            "item_consumed": raw_pick.get("item_consumed", True),
        }
    elif choice_index is not None and isinstance(choices, list) and 0 <= choice_index < len(choices):
        chosen = dict(choices[choice_index])
        if chosen.get("spell_id"):
            if req_cast_mode:
                chosen["cast_mode"] = req_cast_mode
            if req_ally_target:
                chosen["ally_target"] = req_ally_target
            if req_imbue_element:
                chosen["imbue_element"] = req_imbue_element
            from mechanics.magic.spells import (
                canonicalize_spell_id,
                get_actor_spell,
                get_spell,
            )

            _ci_sid = canonicalize_spell_id(str(chosen["spell_id"]))
            chosen["spell_id"] = _ci_sid
            _ci_sp = get_actor_spell(_ci_sid, db.get_skill_progress(char)) or get_spell(_ci_sid)
            _ci_cm, _, _ = _sanitize_spell_cast_fields(chosen, _ci_sp)
            if isinstance(_ci_sp, dict):
                _ci_inv = inventory if inventory is not None else (await adb(db.get_inventory, user_id) or [])
                chosen["mp_cost"] = await adb(
                    _compute_spell_effective_mp_sync,
                    char=char,
                    inventory=_ci_inv,
                    scenario=str((session or {}).get("scenario") or char.get("scenario") or "fantasy"),
                    session_id=session_id,
                    sp_def=_ci_sp,
                    cast_mode=_ci_cm,
                    is_basic_strike=bool(chosen.get("is_basic_strike") or _ci_sid.startswith("awk_basic_")),
                )
    elif isinstance(direct_choice, dict) and direct_choice:
        is_standalone_direct_choice = True
        if raw_pick.get("_untrusted_client_pick"):
            chosen = await _get_turn_service()._reconcile_client_direct_choice(
                session_id=session_id,
                user_id=user_id,
                session=session,
                char=char,
                choices=choices,
                raw_dc=direct_choice,
                combat_target=combat_target,
                is_stealth_req=is_stealth_req,
                req_intent=req_intent,
                preloaded_inventory=inventory,
                combat_sim_route_authorized=bool(raw_pick.get("_combat_sim_route_authorized")),
                desire_room_route_authorized=bool(raw_pick.get("_desire_room_route_authorized")),
            )
        else:
            chosen = dict(direct_choice)
            # Strip privileged server-only spoofing keys on un-indexed client direct_choice payloads
            for _priv_k in (
                "_epistemic_verified",
                "hush_gold_override",
                "effective_dc_mod",
                "telltale_revealed",
                "_activity_reconciled",
                "quest_id",
                "sub_obj_id",
                "stage_index",
                "is_quest_action",
                "is_climax_action",
                "is_story_quest",
                "_python_verified_quest",
                "triggers_loot_roll",
                "breakthrough_leveraged",
                "_server_stamped",
                "clue_pair_ids",
                "approach",
                "is_anomaly_inquiry",
                "create_alcove_spec",
            ):
                chosen.pop(_priv_k, None)
            _combat_tactic_ok = (
                isinstance(session, dict)
                and bool(session.get("nearby_enemies"))
                and str(chosen.get("incursion_action") or "").strip().lower()
                in {"subdue", "combat_persuade", "sever_tether", "folklore_offering_rite", "exploit_taboo"}
            )
            if not _combat_tactic_ok:
                for _inc_k in ("incursion_action", "incursion_id", "breach_id"):
                    chosen.pop(_inc_k, None)
            _site_act_ok_t = (
                isinstance(session, dict)
                and not session.get("nearby_enemies")
                and str(chosen.get("intent") or "").strip().lower() == "anomalous_site_action"
                and str(chosen.get("site_action") or "").strip().lower() in {"puzzle_step", "harvest", "overdraw"}
                and bool(chosen.get("site_id"))
            )
            if not _site_act_ok_t:
                for _sk_k in ("site_action", "site_id", "step_index", "use_ward", "ward_item_name"):
                    chosen.pop(_sk_k, None)
            if chosen.get("spell_id"):
                _raw_sp_t = str(chosen["spell_id"])
                _dc_inv = inventory if inventory is not None else (await adb(db.get_inventory, user_id) or [])
                owned_t, sp_def_t, sp_extra_t = await adb(
                    _verify_and_resolve_owned_spell_sync,
                    spell_id=_raw_sp_t,
                    user_id=user_id,
                    session_id=session_id,
                    session=session,
                    char=char,
                    inventory=_dc_inv,
                )
                if owned_t and isinstance(sp_def_t, dict):
                    resolved_sid_t = str(sp_extra_t.get("canonical_spell_id") or sp_def_t.get("id") or _raw_sp_t)
                    chosen["spell_id"] = resolved_sid_t
                    if sp_extra_t.get("is_pact_skill"):
                        chosen["is_pact_skill"] = True
                        chosen["contract_key"] = sp_extra_t.get("contract_key", "")
                        chosen["patron_id"] = sp_extra_t.get("patron_id", "")
                    eff_cm_t, _, _ = _sanitize_spell_cast_fields(chosen, sp_def_t)
                    _scen_t = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
                    chosen["mp_cost"] = await adb(
                        _compute_spell_effective_mp_sync,
                        char=char,
                        inventory=_dc_inv,
                        scenario=_scen_t,
                        session_id=session_id,
                        sp_def=sp_def_t,
                        cast_mode=eff_cm_t,
                        is_basic_strike=bool(chosen.get("is_basic_strike") or resolved_sid_t.startswith("awk_basic_")),
                    )
                else:
                    _strip_unowned_spell_fields(chosen)
                    raise PermissionError(f"Spell '{_raw_sp_t}' is not learned or granted!")
            if chosen.get("target_node_id") and session_id:
                cand_nid = str(chosen["target_node_id"])
                wn_row = await adb(db.get_world_node, session_id, cand_nid)
                if not wn_row:
                    if not (
                        str(chosen.get("intent") or "").strip().lower() == "property_purchase"
                        and "__" in cand_nid
                        and await adb(db.get_world_node, session_id, cand_nid.split("__", 1)[0])
                    ):
                        chosen.pop("target_node_id", None)
    elif choice_index is not None:
        if not enforce_explicit_mp and isinstance(choices, list) and choices:
            chosen = dict(choices[0])
        elif not enforce_explicit_mp:
            chosen = {"stat": "PER", "requirement": 6, "mp_cost": 0, "label": "Proceed forward"}
        else:
            raise ValueError("Must provide choice_index, direct_choice, or custom_action_text")
    elif custom_text:
        is_custom = True
        action_type = "custom"
        _prop_fast_matched: Optional[Dict[str, Any]] = None
        _fp_is_step_out = req_sub_intent_early == "step_out_cover"
        _fp_is_anchor_act = bool(req_prop_action_early in ("move", "hide") or _fp_is_step_out)
        if req_prop_slug_early and (req_prop_action_early or _fp_is_step_out):
            _fp_is_cover = req_prop_action_early == "hide" and not _fp_is_step_out
            _fp_char_name = str((char or {}).get("name") or "") if isinstance(char, dict) else ""
            _fp_cur_day = int(session.get("current_day") or 1) if isinstance(session, dict) else 1
            _fp_props = await _load_room_props_for_validation(
                session_id,
                session,
                char_name=_fp_char_name,
                current_day=_fp_cur_day,
            )
            _slug_low = req_prop_slug_early.lower()
            _cand_prop = next(
                (
                    p for p in (_fp_props or ())
                    if isinstance(p, dict)
                    and (
                        str(p.get("slug") or "").strip().lower() == _slug_low
                        or str(p.get("name") or "").strip().lower() == _slug_low
                    )
                ),
                None,
            )
            if isinstance(_cand_prop, dict):
                _p_name = str(_cand_prop.get("name") or "").strip()
                _p_slug = str(_cand_prop.get("slug") or req_prop_slug_early).strip()
                _server_prop_labels = {
                    str(_sc_item.get("label") or _sc_item.get("text") or "").strip().casefold()
                    for _sc_item in (choices if isinstance(choices, list) else ())
                    if (
                        isinstance(_sc_item, dict)
                        and _sc_item.get("_server_stamped")
                        and str(_sc_item.get("target_prop_slug") or "").strip().lower() == _p_slug.lower()
                        and str(_sc_item.get("label") or _sc_item.get("text") or "").strip()
                    )
                }
                if _fp_is_anchor_act:
                    _can_cov = bool(_cand_prop.get("is_hiding_spot") or int(_cand_prop.get("cover_bonus") or 0) >= 2)
                    if not _fp_is_cover or _can_cov:
                        _tmpl_key = "step_out_prop" if _fp_is_step_out else ("take_cover_prop" if _fp_is_cover else "move_to_prop")
                        _allowed_labels = {
                            localization.format_room_anchor_template(_tmpl_key, _p_name, language=lg).strip().casefold()
                            for lg in localization.SUPPORTED_LOCALES
                            if _p_name
                        } | _server_prop_labels
                        if str(custom_text).strip().casefold() in _allowed_labels:
                            _client_prop_validated = True
                            req_prop_slug_early = _p_slug
                            if not (isinstance(session, dict) and session.get("nearby_enemies")):
                                _prop_fast_matched = {
                                    "slug": _p_slug,
                                    "is_cover_act": _fp_is_cover,
                                }
                elif req_prop_action_early in ("search", "interact"):
                    # Non-anchor prop actions keep their verified slug only when custom_text matches
                    # a server/localized prop prompt (anti-spoofing) and still roll via classification.
                    _cust_cf = str(custom_text).strip().casefold()
                    _non_anchor_ok = not _untrusted_pick
                    if _untrusted_pick:
                        if req_prop_action_early == "search":
                            _allowed_search_labels = {
                                localization.format_room_anchor_template("search_prop", _p_name, language=lg).strip().casefold()
                                for lg in localization.SUPPORTED_LOCALES
                                if _p_name
                            } | _server_prop_labels
                            _non_anchor_ok = _cust_cf in _allowed_search_labels
                        else:
                            _non_anchor_ok = (
                                _cust_cf in _server_prop_labels
                                or (bool(_p_name) and _p_name.casefold() in _cust_cf)
                            )
                    if _non_anchor_ok:
                        _client_prop_validated = True
                        req_prop_slug_early = _p_slug
        if not _client_prop_validated and (
            _fp_is_anchor_act
            or (_untrusted_pick and (req_prop_slug_early or req_prop_action_early or req_sub_intent_early))
        ):
            _rejected_custom_prop_meta = True

        _wait_rest_requested = (
            req_skip_minutes is not None
            or req_sleep_mode in ("sleep", "nap", "wait")
            or req_intent in ("wait_time", "rest_sleep")
        )
        if _wait_rest_requested and _untrusted_pick and custom_text and not _is_safe_wait_rest_label(custom_text):
            req_skip_minutes = None
            req_sleep_mode = ""
            if req_intent in ("wait_time", "rest_sleep"):
                req_intent = ""
            _wait_rest_requested = False
            _blocked_spoofed_wait = True

        if (
            not (isinstance(session, dict) and session.get("nearby_enemies"))
            and _wait_rest_requested
        ):
            classification = {
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "action_category": "rest" if req_sleep_mode in ("sleep", "nap") or req_intent == "rest_sleep" else "wait",
                "intent": req_intent or ("rest_sleep" if req_sleep_mode in ("sleep", "nap") else "wait_time"),
            }
            chosen = dict(classification)
            chosen["label"] = custom_text
            chosen["text"] = custom_text
        elif _prop_fast_matched is not None:
            is_cover_act = bool(_prop_fast_matched["is_cover_act"])
            if is_cover_act:
                is_stealth_req = True
            classification = {
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "action_category": "stealth" if is_cover_act else "movement",
                "intent": "stealth_covert" if is_cover_act else "movement",
                "sub_intent": "hide" if is_cover_act else (req_sub_intent_early or ""),
                "target_prop_slug": _prop_fast_matched["slug"],
                "prop_action": "move" if req_sub_intent_early == "step_out_cover" else req_prop_action_early,
                "is_stealth": is_cover_act,
                "stance": "stealth" if is_cover_act else None,
                "fast_path": True,
            }
            chosen = dict(classification)
            chosen["label"] = custom_text
            chosen["text"] = custom_text
        else:
            if inventory is None:
                inventory = await adb(db.get_inventory, user_id)
            _matched_patron_free = None
            if isinstance(session, dict) and not game_engine.get_active_enemies(session):
                try:
                    from mechanics.magic.pacts import (
                        classify_freeform_patron_intent as _cls_free_pat_cust,
                        evaluate_patron_appraisal as _epa_cust,
                        get_patron_by_id as _gp_cust,
                        is_entity_contracts_scenario as _is_ec_cust,
                        is_patron_entity_actor as _is_pat_cust,
                        match_hostile_patron_target as _match_hostile_pat_cust,
                    )
                    if _is_ec_cust(session.get("scenario", "")):
                        _pat_npcs_cust = [
                            n for n in (session.get("current_npcs") or ())
                            if isinstance(n, dict) and _is_pat_cust(n)
                        ]
                        if _pat_npcs_cust:
                            _cls_p_cust = _cls_free_pat_cust(custom_text, _pat_npcs_cust)
                            if _cls_p_cust is not None:
                                _p_int_c, _p_id_c = _cls_p_cust
                                _t_h_c = next((p for p in _pat_npcs_cust if str(p.get("patron_id") or "") == _p_id_c), _pat_npcs_cust[0])
                                _syn_c = str(_t_h_c.get("synergy_stat") or "CHA").strip().upper()
                                _h_req_c = 6
                                if _p_int_c == "pact_haggle":
                                    _pat_c_obj = _gp_cust(
                                        _p_id_c,
                                        scenario_or_key=str(session.get("scenario") or ""),
                                        contained_records=list(session.get("contained_anomalies_log") or []),
                                    )
                                    if isinstance(_pat_c_obj, dict) and isinstance(char, dict):
                                        from mechanics.magic.pacts.turn_actions import _get_haggle_override_state as _get_hag_ov_c
                                        _h_app_c = _get_hag_ov_c(session, _p_id_c) or str((_epa_cust(char, _pat_c_obj) or {}).get("state") or "neutral")
                                        _h_req_c = 7 if _h_app_c == "disdained" else 6
                                _matched_patron_free = {
                                    "fast_path": True,
                                    "intent": _p_int_c,
                                    "patron_id": _p_id_c,
                                    "mp_cost": 0,
                                    "stat": (_syn_c if _syn_c in db.STAT_COLUMN else "CHA") if _p_int_c == "pact_haggle" else "NONE",
                                    "requirement": _h_req_c if _p_int_c == "pact_haggle" else 0,
                                    "label": custom_text,
                                    "text": custom_text,
                                }
                                if _p_int_c == "pact_commune":
                                    _matched_patron_free["skip_minutes"] = 15
                            else:
                                _t_pn_c = _match_hostile_pat_cust(custom_text, _pat_npcs_cust)
                                if _t_pn_c is not None:
                                    _matched_patron_free = {
                                        "fast_path": True,
                                        "intent": "pact_ward_glass_blocked" if _t_pn_c.get("is_containment_chamber") else "pact_provoke_wild",
                                        "patron_id": str(_t_pn_c.get("patron_id") or ""),
                                        "stat": "NONE",
                                        "requirement": 0,
                                        "mp_cost": 0,
                                        "label": custom_text,
                                        "text": custom_text,
                                    }
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _matched_patron_free = None
            _matched_site_free = None
            if (
                _matched_patron_free is None
                and isinstance(session, dict)
                and session.get("id")
                and scenario_data.is_anomalous_incursions_scenario(session.get("scenario", ""))
                and not game_engine.get_active_enemies(session)
            ):
                try:
                    from mechanics.world.anomalies.sites import match_freeform_puzzle_action
                    _matched_site_free = await adb(
                        match_freeform_puzzle_action,
                        int(session["id"]),
                        custom_text,
                        location_str=str(session.get("current_location") or ""),
                        node_id=str(session.get("current_node_id") or ""),
                        scen_key=str(session.get("scenario") or "anomalous_incursions"),
                        current_day=int(session.get("current_day", 1) or 1),
                        current_minute=_safe_minute(session.get("current_minute"), 720),
                        inventory=inventory,
                        session=session,
                    )
                except Exception:
                    _matched_site_free = None
            if _matched_patron_free:
                classification = dict(_matched_patron_free)
                chosen = dict(_matched_patron_free)
            elif _matched_site_free:
                classification = dict(_matched_site_free)
                chosen = dict(_matched_site_free)
            else:
                _t_cls_custom = time.perf_counter()
                with llm_client.bind_llm_session(session_id):
                    classification = await game_engine.classify_custom_action(session, char, inventory, custom_text)
                _prep_classify_ms += (time.perf_counter() - _t_cls_custom) * 1000.0
                if not isinstance(classification, dict):
                    classification = dict(classification) if hasattr(classification, "items") else {}
                chosen = dict(classification)
            if not classification.get("fast_path") and not classification.get("_verified_ambient_intent"):
                _is_verified_cosmetic_rp = (
                    classification.get("_creativity_tier") == "cosmetic_rp"
                    and str(chosen.get("stat") or "").upper() == "NONE"
                    and int(chosen.get("requirement") or 0) == 0
                )
                if not _is_verified_cosmetic_rp:
                    if str(chosen.get("stat") or "").upper() not in db.STAT_COLUMN:
                        chosen["stat"] = "PER"
                    _in_dlg_custom = bool(isinstance(session, dict) and get_session_dialogue_partners(session))
                    _is_grounded_creative_dc = (
                        classification.get("_creativity_tier") == "grounded_creative"
                        and int(classification.get("_creative_dc_delta") or 0) < 0
                    )
                    chosen["requirement"] = (
                        max(3, min(12, int(chosen.get("requirement", 5) or 5)))
                        if (_in_dlg_custom or _is_grounded_creative_dc)
                        else max(6, int(chosen.get("requirement", 6) or 6))
                    )
            chosen["label"] = custom_text
            chosen["text"] = custom_text
            from mechanics.combat import is_in_combat as _custom_is_combat
            from mechanics.narrative.scene.intent import (
                IntentCategory as _CustomIntentCat,
                IntentContext as _CustomIntentCtx,
                classify_action_intent as _custom_cls_intent,
                classify_consumable_text_intent as _custom_cons_cls,
            )

            _in_cbt_custom = bool(isinstance(session, dict) and _custom_is_combat(session))
            _custom_npc_names = [
                str(n.get("name") or "")
                for n in (session.get("current_npcs") or [])
                if isinstance(n, Mapping) and n.get("name")
            ] if isinstance(session, dict) else []
            _custom_dps = get_session_dialogue_partners(session) if isinstance(session, dict) else []
            _custom_ictx = _CustomIntentCtx(
                dialogue_partner=_custom_dps[0] if _custom_dps else "",
                dialogue_partners=_custom_dps,
                present_npcs=_custom_npc_names,
            )
            _parsed_cons_intent = _custom_cls_intent(custom_text, context=_custom_ictx)
            _cons_verb_info = _custom_cons_cls(custom_text, context=_custom_ictx)
            _is_share_custom = bool(
                _parsed_cons_intent.category == _CustomIntentCat.SHARE_CONSUMABLE
                or str(chosen.get("intent") or "").strip().lower() == "share_consumable"
            )
            if _is_share_custom:
                _matched_share_item = _match_consumable_from_inventory(
                    custom_text,
                    inventory,
                    preferred_name=_cons_verb_info.get("item_name") or _parsed_cons_intent.sub_target or str(chosen.get("item_name") or ""),
                )
                if _in_cbt_custom:
                    raise ValueError("Meals and drinks can only be shared outside combat.")
                if _matched_share_item is not None:
                    _share_tgt = (
                        req_target_npc
                        or _parsed_cons_intent.target_entity
                        or _cons_verb_info.get("target_entity")
                        or str(chosen.get("target_npc") or "")
                        or (_custom_dps[0] if _custom_dps else "")
                    )
                    if not _share_tgt:
                        raise ValueError("Specify a companion, NPC, or party member to share with.")
                    await _validate_consumable_turn_guards(
                        item=_matched_share_item,
                        session=session,
                        session_id=session_id,
                        char=char,
                        target_type="npc",
                        target_name=_share_tgt,
                        target_user_id=None,
                        in_combat=_in_cbt_custom,
                        is_share=True,
                    )
                    chosen.update({
                        "stat": "NONE",
                        "requirement": 0,
                        "mp_cost": 0,
                        "action_category": "social",
                        "intent": "share_consumable",
                        "sub_intent": "share_consumable",
                        "item_id": _matched_share_item.get("id"),
                        "item_name": _matched_share_item.get("name", ""),
                        "item": dict(_matched_share_item),
                        "target_type": "npc",
                        "target_npc": _share_tgt,
                        "target_name": _share_tgt,
                        "item_consumed": False,
                    })
            elif _in_cbt_custom and (
                _cons_verb_info.get("verb_class") in ("eat_drink", "use", "dose", "coat", "throw")
                or str(chosen.get("intent") or "").strip().lower() == "use_item"
                or str(chosen.get("stat") or "").strip().upper() == "ITEM"
            ):
                _matched_cbt_item = chosen.get("item") if isinstance(chosen.get("item"), Mapping) else _match_consumable_from_inventory(
                    custom_text,
                    inventory,
                    preferred_name=_cons_verb_info.get("item_name") or str(chosen.get("item_name") or ""),
                )
                if _matched_cbt_item is not None:
                    await _validate_consumable_turn_guards(
                        item=_matched_cbt_item,
                        session=session,
                        session_id=session_id,
                        char=char,
                        target_type=str(chosen.get("target_type") or "self"),
                        target_name=str(chosen.get("target_npc") or chosen.get("target_name") or "self"),
                        target_user_id=chosen.get("target_user_id"),
                        in_combat=True,
                    )
                    chosen.update({
                        "stat": "ITEM",
                        "intent": "use_item",
                        "action_type": "quick_belt_item",
                        "item_id": _matched_cbt_item.get("id"),
                        "item_name": _matched_cbt_item.get("name", ""),
                        "item": dict(_matched_cbt_item),
                    })
            elif not _in_cbt_custom:
                _ooc_lang = str(
                    (session or {}).get("narration_language")
                    or (session or {}).get("language")
                    or "en"
                ) if isinstance(session, dict) else "en"
                _ooc_verb_cls = _cons_verb_info.get("verb_class")
                _ooc_use_hint = ""
                if _ooc_verb_cls is None:
                    _ooc_use_hint = _extract_ooc_use_verb_hint(custom_text, _ooc_lang) or ""
                    if _ooc_use_hint:
                        _ooc_verb_cls = "use"
                if _ooc_verb_cls in ("eat_drink", "use", "coat", "dose"):
                    _ooc_backpack_inv = [
                        it for it in (inventory or ())
                        if isinstance(it, Mapping)
                        and not it.get("equipped")
                        and str(it.get("item_type") or "").strip().lower() not in _NON_CONSUMABLE_OOC_TYPES
                    ]
                    _ooc_pref = _cons_verb_info.get("item_name") or _ooc_use_hint or str(chosen.get("item_name") or "")
                    _matched_ooc_item = _match_consumable_from_inventory(
                        custom_text,
                        _ooc_backpack_inv,
                        preferred_name=_ooc_pref,
                    )
                    if _matched_ooc_item is not None:
                        chosen.update({
                            "item_id": _matched_ooc_item.get("id"),
                            "item_name": _matched_ooc_item.get("name", ""),
                            "item": dict(_matched_ooc_item),
                            "intent": "use_item",
                        })
                if not chosen.get("spell_id") and not chosen.get("item_id"):
                    from mechanics.magic.spells.arts import resolve_spell_system_mode as _prep_spell_mode

                    if _prep_spell_mode(session) != "none":
                        _ooc_sid, _ooc_sp_def, _ooc_cm = await adb(
                            _match_ooc_owned_spell_sync,
                            custom_text=custom_text,
                            spell_hint=str(classification.get("spell_hint") or ""),
                            cast_mode_hint=str(classification.get("cast_mode") or ""),
                            language=_ooc_lang,
                            user_id=user_id,
                            session_id=session_id,
                            session=session,
                            char=char,
                            inventory=inventory,
                        )
                        if _ooc_sid and isinstance(_ooc_sp_def, dict):
                            chosen["spell_id"] = _ooc_sid
                            chosen["cast_mode"] = _ooc_cm
                            eff_cm_ooc, _, _ = _sanitize_spell_cast_fields(chosen, _ooc_sp_def)
                            _scen_ooc = str((session or {}).get("scenario") or char.get("scenario") or "fantasy")
                            chosen["mp_cost"] = await adb(
                                _compute_spell_effective_mp_sync,
                                char=char,
                                inventory=inventory,
                                scenario=_scen_ooc,
                                session_id=session_id,
                                sp_def=_ooc_sp_def,
                                cast_mode=eff_cm_ooc,
                                is_basic_strike=bool(chosen.get("is_basic_strike") or _ooc_sid.startswith("awk_basic_")),
                            )
            if is_custom and session_id:
                _t_qid = str(classification.get("targets_quest_id") or "").strip()
                if _t_qid:
                    try:
                        _q_chk = await adb(db.get_quest_by_id, session_id, _t_qid)
                    except Exception:
                        _q_chk = None
                    if isinstance(_q_chk, dict) and str(_q_chk.get("status") or "").lower() == "active":
                        chosen["quest_id"] = _t_qid
                        chosen["is_quest_action"] = True
                        chosen["_python_verified_quest"] = True
                        chosen["is_story_quest"] = bool(_q_chk.get("is_story_quest"))
                        if classification.get("targets_sub_obj_id") is not None:
                            try:
                                chosen["sub_obj_id"] = int(classification["targets_sub_obj_id"])
                            except (TypeError, ValueError):
                                pass
                        _q_app = str(classification.get("quest_approach") or "").strip().upper()
                        if _q_app:
                            chosen["quest_approach"] = _q_app
                            if not chosen.get("approach"):
                                chosen["approach"] = _q_app
    else:
        raise ValueError("Must provide choice_index, direct_choice, or custom_action_text")

    _chosen_intent_low = str(chosen.get("intent") or "").strip().lower()
    _chosen_sub_low = str(chosen.get("sub_intent") or "").strip().lower()
    if (
        _chosen_intent_low in ("use_item", "share_consumable")
        or _chosen_sub_low in ("use_item", "share_consumable", "covert_dose", "persuade_consume", "force_consume")
        or str(chosen.get("stat") or "").strip().upper() == "ITEM"
    ):
        _guard_item = chosen.get("item") if isinstance(chosen.get("item"), Mapping) else None
        if _guard_item is None and (chosen.get("item_id") is not None or chosen.get("item_name")):
            if inventory is None:
                inventory = await adb(db.get_inventory, user_id)
            _g_iid = chosen.get("item_id")
            if _g_iid is not None:
                try:
                    _guard_item = next((dict(it) for it in (inventory or []) if isinstance(it, Mapping) and int(it.get("id") or 0) == int(_g_iid)), None)
                except (TypeError, ValueError):
                    _guard_item = None
            if _guard_item is None and chosen.get("item_name"):
                _guard_item = _match_consumable_from_inventory("", inventory, preferred_name=str(chosen.get("item_name") or ""))
        if _guard_item is not None:
            from mechanics.combat import is_in_combat as _final_is_combat

            await _validate_consumable_turn_guards(
                item=_guard_item,
                session=session,
                session_id=session_id,
                char=char,
                target_type=str(chosen.get("target_type") or "self"),
                target_name=str(chosen.get("target_npc") or chosen.get("target_name") or "self"),
                target_user_id=chosen.get("target_user_id"),
                in_combat=bool(isinstance(session, dict) and _final_is_combat(session)),
                is_share=(_chosen_intent_low == "share_consumable" or _chosen_sub_low == "share_consumable"),
            )

    if (
        not is_custom
        and not chosen.get("_seed_reconciled")
        and chosen.get("topic_id")
        and isinstance(session, dict)
        and isinstance(session.get("_dealt_social_seeds"), list)
    ):
        _tid_match = next(
            (
                s for s in session["_dealt_social_seeds"]
                if isinstance(s, dict) and str(s.get("topic_id") or "").strip() == str(chosen.get("topic_id") or "").strip()
            ),
            None,
        )
        if _tid_match:
            _s_st = str(_tid_match.get("stat") or chosen.get("stat") or "CHA").upper()
            chosen["stat"] = _s_st if _s_st in db.STAT_COLUMN else "CHA"
            chosen["requirement"] = max(3, min(12, int(_tid_match.get("dc") or chosen.get("requirement") or 6)))
            chosen["mp_cost"] = max(0, int(_tid_match.get("mp_cost") or 0))
            chosen["category"] = str(_tid_match.get("category") or chosen.get("category") or "")
            chosen["target_npc"] = str(_tid_match.get("target_npc") or chosen.get("target_npc") or "")
            chosen["is_covert_ability"] = bool(_tid_match.get("is_covert_ability"))
            chosen["is_direct_reply"] = bool(_tid_match.get("is_direct_reply"))
            chosen["_seed_reconciled"] = True

    stat = str(chosen.get("stat", "STR") or "STR").upper()
    req_val = _safe_int(chosen.get("requirement", 5 if not is_custom else 6), 5 if not is_custom else 6)
    mp_cost = max(0, _safe_int(chosen.get("mp_cost", 0), 0))
    mp_spent = mp_cost
    label_text = str(chosen.get("label") or chosen.get("text") or custom_text or "Action")
    from mechanics.combat.simulation_room import (
        COMBAT_SIM_INTENT,
        COMBAT_SIM_SUB_INTENTS,
        is_session_in_combat_sim,
    )
    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_ALCOVE_NODE_ID,
        DESIRE_ROOM_COUNT_MAP,
        DESIRE_ROOM_INTENT,
        DESIRE_ROOM_JP_SPECIES_MAP,
        DESIRE_ROOM_LOUNGE_NODE_ID,
        DESIRE_ROOM_PICK_MAP,
        DESIRE_ROOM_SUB_INTENTS,
        get_desire_room_state,
        is_session_in_desire_room,
    )
    _sim_in_room_now = bool(isinstance(session, dict) and is_session_in_combat_sim(session))
    _des_in_room_now = bool(isinstance(session, dict) and is_session_in_desire_room(session))
    _sim_intent_cand = str(chosen.get("intent") or req_intent or "").strip().lower()
    _sim_sub_cand = str(chosen.get("sub_intent") or raw_pick.get("sub_intent") or "").strip().lower()
    if _sim_intent_cand == COMBAT_SIM_INTENT and _sim_sub_cand in COMBAT_SIM_SUB_INTENTS:
        _sim_scen_key = str((session or {}).get("scenario") or "fantasy")
        _sim_active_enemies = [
            e for e in ((session or {}).get("nearby_enemies") or [])
            if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
        ]
        if _sim_sub_cand == "combat_sim_enter":
            if raw_pick.get("_untrusted_client_pick") and not raw_pick.get("_combat_sim_route_authorized"):
                raise PermissionError("Debug authorization required to enter the Combat Simulation Room.")
            if not scenario_data.is_combat_enabled(_sim_scen_key):
                raise ValueError("Combat Simulator is unavailable in non-combat scenarios.")
            if _des_in_room_now:
                raise ValueError("Leave the Room of Desires before entering the Combat Simulation Room.")
            if _sim_in_room_now:
                raise ValueError("Already inside the Combat Simulation Room.")
            if _sim_active_enemies:
                raise ValueError("Finish active combat before entering the Combat Simulator.")
        elif _sim_sub_cand == "combat_sim_exit":
            if not _sim_in_room_now:
                raise ValueError("Not currently inside the Combat Simulation Room.")
        else:
            if not _sim_in_room_now:
                raise ValueError("Combat Simulator console actions are only available inside the simulation room.")
            if _sim_active_enemies:
                raise ValueError("Finish the current simulation bout before using console controls.")
        stat = "NONE"
        req_val = 0
        mp_cost = 0
        mp_spent = 0
        chosen["stat"] = "NONE"
        chosen["requirement"] = 0
        chosen["mp_cost"] = 0
        chosen["intent"] = COMBAT_SIM_INTENT
        chosen["sub_intent"] = _sim_sub_cand
        chosen["is_combat_sim_choice"] = True
    elif _sim_intent_cand == DESIRE_ROOM_INTENT and _sim_sub_cand in DESIRE_ROOM_SUB_INTENTS:
        _des_active_enemies = [
            e for e in ((session or {}).get("nearby_enemies") or [])
            if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
        ]
        if _sim_sub_cand == "desire_room_enter":
            if raw_pick.get("_untrusted_client_pick") and not raw_pick.get("_desire_room_route_authorized"):
                raise PermissionError("Debug authorization required to enter the Room of Desires.")
            if is_child_player_profile(session, char):
                raise PermissionError("Room of Desires is restricted to adult characters.")
            if not (bool((session or {}).get("is_nsfw")) or scenario_data.is_nsfw_scenario(str((session or {}).get("scenario") or "fantasy"))):
                raise ValueError("Room of Desires is only available in NSFW scenarios.")
            if _sim_in_room_now:
                raise ValueError("Leave the Combat Simulation Room before entering the Room of Desires.")
            if _des_in_room_now:
                raise ValueError("Already inside the Room of Desires.")
            if _des_active_enemies:
                raise ValueError("Finish active combat before entering the Room of Desires.")
        elif _sim_sub_cand == "desire_room_exit":
            if not _des_in_room_now:
                raise ValueError("Not currently inside the Room of Desires.")
        else:
            if not _des_in_room_now:
                raise ValueError("Room of Desires actions are only available inside the Room of Desires.")
            _des_st_chk = get_desire_room_state(int(session_id or 0), session=session)
            _des_phase_chk = str((_des_st_chk or {}).get("phase") or "choose_room").strip().lower()
            if _sim_sub_cand in DESIRE_ROOM_PICK_MAP:
                if _des_phase_chk != "choose_room":
                    raise ValueError("Room of Desires theme has already been chosen.")
            elif _sim_sub_cand in DESIRE_ROOM_COUNT_MAP or _sim_sub_cand == "desire_room_summon_contact":
                if _des_phase_chk != "choose_count":
                    raise ValueError("Select a Room of Desires theme before choosing partner count.")
            elif _sim_sub_cand in DESIRE_ROOM_JP_SPECIES_MAP:
                if _des_phase_chk != "choose_japanese_species":
                    raise ValueError("This species choice is only valid for the Japanese-Themed Tatami Suite.")
            elif _sim_sub_cand in ("desire_room_pick_contact", "desire_room_back_to_count"):
                if _des_phase_chk != "choose_contact":
                    raise ValueError("Contact picker is only active during campaign contact selection.")
                if _sim_sub_cand == "desire_room_pick_contact":
                    if not chosen.get("contact_npc_id") and raw_pick.get("contact_npc_id"):
                        chosen["contact_npc_id"] = str(raw_pick["contact_npc_id"])
                    if not chosen.get("target_npc") and raw_pick.get("target_npc"):
                        chosen["target_npc"] = str(raw_pick["target_npc"])
            else:
                if _des_phase_chk != "active":
                    raise ValueError("Room of Desires scene controls are only available after partners have spawned.")
        stat = "NONE"
        req_val = 0
        mp_cost = 0
        mp_spent = 0
        chosen["stat"] = "NONE"
        chosen["requirement"] = 0
        chosen["mp_cost"] = 0
        chosen["intent"] = DESIRE_ROOM_INTENT
        chosen["sub_intent"] = _sim_sub_cand
        chosen["is_desire_room_choice"] = True
        req_intent = DESIRE_ROOM_INTENT
    elif (
        _sim_intent_cand in ("attend_class", "take_term_exam")
        or _sim_sub_cand == _ACADEMIC_STUDY_SUB_INTENT
    ):
        _acad_locked = _coerce_academic_direct_choice(
            {
                **chosen,
                "intent": _sim_intent_cand,
                "sub_intent": _sim_sub_cand,
                "session_slot": chosen.get("session_slot") if chosen.get("session_slot") is not None else raw_pick.get("session_slot"),
            },
            raw_lbl=label_text,
        )
        if _acad_locked is not None:
            stat = "NONE"
            req_val = 0
            mp_cost = 0
            mp_spent = 0
            chosen.update(_acad_locked)
            label_text = str(_acad_locked["label"])
            req_intent = str(_acad_locked["intent"])
    elif _sim_in_room_now and is_custom:
        from mechanics.world.locations.movement import is_movement_action as _sim_is_move_act
        if (
            _sim_intent_cand in ("movement", "fast_travel", "portal_cross", "travel")
            or _sim_sub_cand in ("portal_cross", "starship_jump", "recall_starship")
            or _sim_is_move_act(label_text)
        ):
            chosen["intent"] = "general_action"
            chosen["sub_intent"] = ""
            chosen["target_node_id"] = ""
            chosen["target_location"] = ""
            chosen["target_realm_id"] = ""
            chosen["_combat_sim_travel_blocked"] = True
            if isinstance(classification, dict):
                classification["target_location"] = ""
                classification["sub_intent"] = ""
            req_intent = "general_action"
    elif _des_in_room_now and is_custom:
        from mechanics.world.locations.movement import is_movement_action as _des_is_move_act
        if (
            _sim_intent_cand in ("movement", "fast_travel", "portal_cross", "travel")
            or _sim_sub_cand in ("portal_cross", "starship_jump", "recall_starship")
            or _des_is_move_act(label_text)
        ):
            _des_st_mv = get_desire_room_state(int(session_id or 0), session=session)
            _des_theme_mv = str((_des_st_mv or {}).get("theme") or "").strip().lower()
            _des_tgt_nid = str(chosen.get("target_node_id") or "").strip()
            _lbl_low_mv = label_text.lower()
            _intra_lounge_ok = bool(
                _des_theme_mv == "lounge"
                and (
                    _des_tgt_nid in (DESIRE_ROOM_LOUNGE_NODE_ID, DESIRE_ROOM_ALCOVE_NODE_ID)
                    or _sim_sub_cand in ("relocate_private", "relocate_discreet", "privacy_nudge")
                    or any(tok in _lbl_low_mv for tok in ("private alcove", "alcove", "velvet lounge"))
                )
            )
            if _intra_lounge_ok:
                if not _des_tgt_nid and "alcove" in _lbl_low_mv:
                    chosen["target_node_id"] = DESIRE_ROOM_ALCOVE_NODE_ID
                elif not _des_tgt_nid and "lounge" in _lbl_low_mv:
                    chosen["target_node_id"] = DESIRE_ROOM_LOUNGE_NODE_ID
            else:
                chosen["intent"] = "general_action"
                chosen["sub_intent"] = ""
                chosen["target_node_id"] = ""
                chosen["target_location"] = ""
                chosen["target_realm_id"] = ""
                chosen["_desire_room_travel_blocked"] = True
                if isinstance(classification, dict):
                    classification["target_location"] = ""
                    classification["sub_intent"] = ""
                req_intent = "general_action"

    if session_id and str(chosen.get("intent") or req_intent or "").strip().lower() == "property_purchase":
        from mechanics.world.locations.realty_catalog import (
            resolve_realty_entry,
            find_realty_by_node_id,
            resolve_single_room_unit_template_id,
        )
        _prop_id_cand = str(chosen.get("property_id") or raw_pick.get("property_id") or "").strip()
        _cat_prop = resolve_realty_entry(_prop_id_cand, session_or_id=session or session_id) if _prop_id_cand else None
        if not _cat_prop and chosen.get("target_node_id"):
            _raw_prop_tnid = str(chosen["target_node_id"]).strip()
            _cat_prop = find_realty_by_node_id(_raw_prop_tnid, session_or_id=session or session_id)
            if not _cat_prop and "__" in _raw_prop_tnid:
                _cat_prop = find_realty_by_node_id(_raw_prop_tnid.split("__", 1)[0], session_or_id=session or session_id)
        if not _cat_prop:
            raise ValueError("Invalid or unavailable property deed.")
        _avail_g = int((char or {}).get("gold") or 0)
        if _avail_g < int(_cat_prop["price"]):
            raise ValueError(f"Insufficient gold to purchase {_cat_prop['name']} ({_cat_prop['price']}g required, {_avail_g}g available).")
        _prop_target_nid = str(_cat_prop["bedroom_node_id"])
        _prop_target_loc = f"{_cat_prop['zone_name']} ➔ {_cat_prop['name']} ➔ {_cat_prop['bedroom_name']}"
        _prop_tpl_id = str(
            _cat_prop.get("unit_template_id")
            or resolve_single_room_unit_template_id(_prop_target_nid)
        ).strip()
        if _prop_tpl_id:
            from mechanics.world.locations.pathfinding import format_node_hierarchy
            from mechanics.world.locations.unit_templates import ensure_unit_interior_materialized
            _buy_turn = int((session or {}).get("target_turn") or (int((session or {}).get("turn_count") or 0) + 1))
            _mat_res = await adb(ensure_unit_interior_materialized, session_id, _prop_target_nid, _buy_turn)
            _ent_nid = str((_mat_res or {}).get("entrance_node_id") or "").strip()
            if _ent_nid and _ent_nid != _prop_target_nid:
                _prop_target_nid = _ent_nid
                _prop_target_loc = await adb(format_node_hierarchy, session_id, _prop_target_nid)
            elif not _mat_res or not _mat_res.get("materialized"):
                log.warning(
                    "Property purchase materialization did not produce an entrance room for %s: %s",
                    _prop_target_nid,
                    (_mat_res or {}).get("reason") or "no_entrance",
                )
        stat = "FREE"
        req_val = 0
        mp_cost = 0
        mp_spent = 0
        chosen["stat"] = "FREE"
        chosen["requirement"] = 0
        chosen["mp_cost"] = 0
        chosen["intent"] = "property_purchase"
        chosen["property_id"] = _cat_prop["property_id"]
        chosen["price"] = int(_cat_prop["price"])
        chosen["target_node_id"] = _prop_target_nid
        chosen["target_location"] = _prop_target_loc
        label_text = f"[For Sale — {_cat_prop['price']}g] Purchase {_cat_prop['name']} Deed"

    _creative_dc_delta = int(classification.get("_creative_dc_delta") or 0) if is_custom else 0
    _initial_req_val = (
        max(1, req_val - _creative_dc_delta)
        if (_creative_dc_delta != 0 and req_val > 0)
        else req_val
    )
    _domain_dc_penalty = 0
    _etq_dc_delta = 0
    _urg_dc_delta = 0
    _sc_stat_bonus = 0

    _FREE_BID_TYPES_AND_SUBS = frozenset({
        "s0_drive", "social_s0", "relocate_private", "relocate_discreet", "date_invite", "romantic_confession", "aftercare", "s6"
    })
    _FREE_BID_STAGES = frozenset({"S0", "S1", "S2", "S6"})
    _EROTIC_S3_PLUS_SUBS = frozenset({
        "intercourse", "oral_give", "oral_receive", "oral_mutual",
        "manual_give", "manual_receive", "manual_mutual",
        "anal_give", "anal_receive", "anal_mutual", "foreplay",
        "self_pleasure_player", "self_pleasure_partner", "self_pleasure_mutual",
    })
    _phys_bid_ctx: Dict[str, Any] = {}
    if isinstance(session, dict) and isinstance(session.get("physical_state"), dict):
        _phys_bid_ctx = session["physical_state"]
    elif session_id:
        try:
            _phys_bid_ctx = (await adb(db.get_session_physical_state, session_id)) or {}
        except Exception:
            _phys_bid_ctx = {}
    _flow_bid_ctx = _phys_bid_ctx.get("intimacy_flow") if isinstance(_phys_bid_ctx.get("intimacy_flow"), dict) else {}
    _active_bid_ctx = _flow_bid_ctx.get("active_bid") if isinstance(_flow_bid_ctx.get("active_bid"), dict) else None
    _accept_active_bid = bool(chosen.get("_accept_active_bid") or chosen.get("accept_active_bid"))
    _free_bid = bool(chosen.get("_free_bid") or chosen.get("free_bid"))
    if not _accept_active_bid and isinstance(_active_bid_ctx, dict):
        _raw_accept_req = bool(
            not _untrusted_pick
            and (raw_pick.get("_accept_active_bid") or raw_pick.get("accept_active_bid"))
        )
        _lbl_low_bid = str(label_text or "").strip().lower()
        _is_bid_decline_lbl = any(
            k in _lbl_low_bid
            for k in ("not now", "not right now", "not yet", "slow down", "keep things friendly", "decline", "pass", "rather not")
        )
        _bid_npc_low = str(_active_bid_ctx.get("npc_name") or "").strip().lower()
        _req_tgt_low = str(req_target_npc or chosen.get("target_npc") or "").strip().lower()
        _tgt_compatible = (not _req_tgt_low) or (not _bid_npc_low) or (_req_tgt_low == _bid_npc_low) or (_bid_npc_low in _req_tgt_low)
        _is_bid_accept_lbl = bool(
            is_custom
            and _tgt_compatible
            and not _is_bid_decline_lbl
            and any(
                re.search(pat, _lbl_low_bid)
                for pat in (
                    r"\b(?:yes|yeah|sure|okay|alright|gladly)\b",
                    r"\b(?:i accept|accept (?:their|her|his)|follow (?:them|her|him)|go with (?:them|her|him)|take me|let'?s go|i feel the same)\b",
                )
            )
        )
        if _raw_accept_req or _is_bid_accept_lbl:
            _accept_active_bid = True
            if not chosen.get("target_npc") and _active_bid_ctx.get("npc_name"):
                chosen["target_npc"] = str(_active_bid_ctx["npc_name"])
            if not chosen.get("sub_intent") and _active_bid_ctx.get("bid_type"):
                chosen["sub_intent"] = str(_active_bid_ctx["bid_type"])

    _bid_sub_now = str(
        chosen.get("sub_intent") or (classification.get("sub_intent") if is_custom else "") or ""
    ).strip().lower()
    _bid_int_now = str(
        req_intent or chosen.get("intent") or (classification.get("intent") if is_custom else "") or ""
    ).strip().lower()
    _active_bid_type = str((_active_bid_ctx or {}).get("bid_type") or "").strip().lower()
    _active_bid_stage = str((_active_bid_ctx or {}).get("stage_target") or "").strip().upper()
    if _accept_active_bid and isinstance(_active_bid_ctx, dict):
        if _active_bid_type in ("relocate_private", "relocate_discreet") or _bid_sub_now in ("relocate_private", "relocate_discreet"):
            if not chosen.get("target_node_id") and _active_bid_ctx.get("target_node_id"):
                chosen["target_node_id"] = str(_active_bid_ctx["target_node_id"])
            if not chosen.get("target_location") and _active_bid_ctx.get("target_location"):
                chosen["target_location"] = str(_active_bid_ctx["target_location"])
            if not chosen.get("target_npc") and _active_bid_ctx.get("npc_name"):
                chosen["target_npc"] = str(_active_bid_ctx["npc_name"])
            if _active_bid_ctx.get("partner_treating_love_hotel"):
                chosen["_partner_treating_love_hotel"] = True
            if _active_bid_ctx.get("requires_residence_unlock"):
                chosen["_requires_residence_unlock"] = True
            if _active_bid_ctx.get("fogged_residence_npc"):
                chosen["_fogged_residence_npc"] = str(_active_bid_ctx["fogged_residence_npc"])
            if _active_bid_ctx.get("suite_fee"):
                chosen["suite_fee"] = int(_active_bid_ctx["suite_fee"])
            if not chosen.get("sub_intent"):
                eff_reloc_sub = _active_bid_type if _active_bid_type in ("relocate_private", "relocate_discreet") else "relocate_private"
                chosen["sub_intent"] = eff_reloc_sub
                _bid_sub_now = eff_reloc_sub

    _is_guaranteed_free_bid = bool(
        (_accept_active_bid or _free_bid)
        and (
            _free_bid
            or _active_bid_type in _FREE_BID_TYPES_AND_SUBS
            or _bid_sub_now in (_FREE_BID_TYPES_AND_SUBS | {"date", "confession", "kiss", "flirt", "flirt_chemistry", "romantic_warm"})
            or _bid_int_now in ("date_invite", "romantic_confession")
            or (_active_bid_stage in _FREE_BID_STAGES and _bid_sub_now not in _EROTIC_S3_PLUS_SUBS)
        )
    )
    if _is_guaranteed_free_bid:
        _free_bid = True
        _accept_active_bid = True
        stat = "FREE"
        req_val = 0
        mp_cost = 0
        mp_spent = 0
        chosen["stat"] = "FREE"
        chosen["requirement"] = 0
        chosen["mp_cost"] = 0
    if _accept_active_bid:
        chosen["_accept_active_bid"] = True
        chosen["accept_active_bid"] = True
        chosen["_free_bid"] = bool(_free_bid)
    # Strict bounded alcove creation gate: attach create_alcove_spec ONLY on explicit custom
    # discreet relocation/stealth movement requests with non-furniture spatial cues (never passive prose).
    if (
        session_id
        and is_custom
        and not _des_in_room_now
        and not (isinstance(session, dict) and session.get("nearby_enemies"))
        and not chosen.get("create_alcove_spec")
        and not chosen.get("target_node_id")
    ):
        _alc_int = str(chosen.get("intent") or req_intent or "").strip().lower()
        _alc_sub = str(chosen.get("sub_intent") or "").strip().lower()
        _alc_lbl = str(label_text or "").strip()
        _alc_lbl_low = _alc_lbl.lower()
        _alc_spatial_m = re.search(
            r"\b(?:step|slip|duck|tuck|head|move|retreat|slide|pull)\b.{0,32}\b"
            r"(?:booth|nook|alcove|corner|stacks|patio|balcony|landing|gallery|thicket|clearing|recess|veranda|arbor|grove|cubby|quiet spot|secluded spot|discreet spot|behind\s+(?:the\s+)?[a-z]+)\b",
            _alc_lbl_low,
        )
        if _alc_spatial_m and (
            _alc_sub in ("relocate_discreet", "privacy_nudge")
            or _alc_int in ("movement", "travel", "stealth_covert", "social_invite")
        ):
            _alc_curr_nid = str((session or {}).get("current_node_id") or "").strip()
            if _alc_curr_nid:
                from mechanics.world.locations.relocation import find_nearby_discreet_node
                from mechanics.world.locations.room_tree import (
                    _resolve_alcove_name,
                    get_dynamic_alcove_eligibility,
                )
                _existing_disc = await adb(find_nearby_discreet_node, session_id, _alc_curr_nid, session)
                if not _existing_disc:
                    _alc_ok, _ = await adb(get_dynamic_alcove_eligibility, session_id, _alc_curr_nid)
                    if _alc_ok:
                        _alc_curr_node = await adb(db.get_world_node, session_id, _alc_curr_nid)
                        _alc_phrase = _alc_lbl
                        _behind_m = re.search(r"\b(behind\s+(?:the\s+)?[a-z][a-z\s'-]{1,28})", _alc_lbl_low)
                        _noun_m = re.search(
                            r"\b((?:quiet|secluded|discreet|curtained|shaded|dark|rear|corner)?\s*"
                            r"(?:booth|nook|alcove|corner|stacks|patio|balcony|landing|gallery|thicket|clearing|recess|veranda|arbor|grove|cubby))\b",
                            _alc_lbl_low,
                        )
                        if _noun_m:
                            _alc_phrase = _noun_m.group(1).strip()
                        elif _behind_m:
                            _alc_phrase = _behind_m.group(1).strip()
                        _clean_alc_nm = _resolve_alcove_name(_alc_phrase, str((_alc_curr_node or {}).get("name") or ""))
                        if _clean_alc_nm:
                            _eff_alc_snd = (
                                "muffled"
                                if any(k in _clean_alc_nm.lower() for k in ("curtain", "booth", "screen", "stacks", "alcove", "nook"))
                                else "open"
                            )
                            chosen["sub_intent"] = _alc_sub if _alc_sub in ("relocate_discreet", "privacy_nudge") else "relocate_discreet"
                            chosen["create_alcove_spec"] = {
                                "parent_room_id": _alc_curr_nid,
                                "name": _clean_alc_nm,
                                "sound_transmission": _eff_alc_snd,
                            }
    _bid_perf_tier = "success"
    _bid_perf_mult = 1.0

    # ── Invariant 12 (A4): Restraint Hard-Gate on Travel / Movement ──────
    if session_id:
        try:
            from mechanics.world.locations.movement import is_movement_action
            from mechanics.characters.physical_state import find_player_actor_key, can_actor_travel_or_dual_wield
            act_intent_low = str(chosen.get("intent") or req_intent or "").lower()
            is_break_attempt = act_intent_low in ("break_free", "companion_free") or any(
                w in label_text.lower() for w in ("break free", "struggle", "slip out", "untie", "cut bonds", "cut my bonds")
            )
            if act_intent_low not in (COMBAT_SIM_INTENT, DESIRE_ROOM_INTENT) and not is_break_attempt and (act_intent_low in ("movement", "travel", "fast_travel") or is_movement_action(label_text)):
                phys_now = (
                    session["physical_state"]
                    if (
                        not _caller_supplied_session
                        and isinstance(session, dict)
                        and isinstance(session.get("physical_state"), dict)
                    )
                    else await adb(db.get_session_physical_state, session_id)
                )
                if phys_now and isinstance(phys_now.get("actors"), dict):
                    pk_now = find_player_actor_key(phys_now["actors"], party=[char], session_id=session_id)
                    p_actor_now = phys_now["actors"].get(pk_now) if pk_now else None
                    if p_actor_now:
                        can_move, move_reason = can_actor_travel_or_dual_wield(p_actor_now)
                        if not can_move:
                            raise ValueError(move_reason)
        except ValueError:
            raise
        except Exception:
            pass

    _sleep_mode_chk = str(req_sleep_mode or chosen.get("sleep_mode") or "").strip().lower()
    _sleep_int_chk = str(chosen.get("intent") or req_intent or "").strip().lower()
    if _sleep_mode_chk in ("sleep", "nap") or _sleep_int_chk == "rest_sleep":
        from mechanics.world.anomalies.sites.domain_rules import is_sleep_blocked_in_anomalous_zone
        _blocked_slp, _slp_reason = is_sleep_blocked_in_anomalous_zone(
            session_id=int(session_id or 0),
            location_name=str(session.get("current_location") or "") if isinstance(session, dict) else "",
            node_id=str(session.get("current_node_id") or "") if isinstance(session, dict) else "",
            current_minute=_safe_minute(session.get("current_minute"), 720) if isinstance(session, dict) else 720,
            scen_key=str(session.get("scenario") or "") if isinstance(session, dict) else "",
        )
        if _blocked_slp:
            raise ValueError(_slp_reason or "You cannot sleep or nap inside an active anomalous quarantine zone!")

    # ── Awakened Resonance 3-Pip Ultimate Gate, 0-MP Basic Strike & Entity Contracts ─
    chosen_spell_id = str(chosen.get("spell_id") or "").strip()
    if chosen_spell_id.startswith("spirit_summon_") and isinstance(session, dict) and session.get("id"):
        from mechanics.magic.spells.spirit_court_perks import is_spirit_court_summon_spell_active
        _sc_active = await adb(is_spirit_court_summon_spell_active, int(session["id"]), chosen_spell_id)
        if not _sc_active and not is_custom and enforce_explicit_mp:
            raise PermissionError("This Spirit Court summon requires Sworn Ally standing (90+).")
    if chosen_spell_id.startswith("awk_basic_") or (chosen.get("is_basic_strike") and not chosen_spell_id):
        mp_cost = 0
        mp_spent = 0
    elif chosen_spell_id.startswith("pact_") and isinstance(session, dict):
        mp_cost = 0
        mp_spent = 0
        sid_pact = int(session.get("id") or 0)
        if sid_pact and user_id:
            from mechanics.magic.pacts import build_pact_spell_id, compute_pact_cast_costs, get_patron_by_id
            active_pacts_pr = list(char.get("active_pacts") or [])
            if not active_pacts_pr:
                active_pacts_pr = await adb(db.get_player_active_pacts, sid_pact, int(user_id))
            scen_pr = str(session.get("scenario") or "anomalous_incursions")
            cont_pr = list(session.get("contained_anomalies_log") or [])
            matched_p_row = None
            matched_pat = None
            for _pr_row in (active_pacts_pr or []):
                _pat_cand = get_patron_by_id(str(_pr_row.get("patron_id") or ""), scenario_or_key=scen_pr, contained_records=cont_pr)
                if _pat_cand and build_pact_spell_id(_pat_cand, int(_pr_row.get("tier") or 1)) == chosen_spell_id:
                    matched_p_row = _pr_row
                    matched_pat = _pat_cand
                    break
            if not matched_p_row or not matched_pat:
                if not is_custom and enforce_explicit_mp:
                    raise PermissionError("You do not hold an active Entity Contract for that invocation!")
            else:
                cost_info = compute_pact_cast_costs(char, matched_p_row, matched_pat)
                if not cost_info["can_invoke"] and not is_custom and enforce_explicit_mp:
                    raise PermissionError(cost_info["blocked_reason"] or "Cannot invoke this Entity Contract right now!")
                chosen["is_pact_skill"] = True
                chosen["is_lethal_overdraw"] = bool(cost_info["is_lethal_overdraw"])
                chosen["_pact_cast_meta"] = {
                    **cost_info,
                    "contract_key": matched_p_row["contract_key"],
                    "patron_id": matched_p_row["patron_id"],
                    "patron_name": matched_pat["canonical_name"],
                }
    elif chosen_spell_id and isinstance(session, dict):
        from content import scenario_data as _ts_sd
        if _ts_sd.is_anomalous_incursions_scenario(session.get("scenario", "")):
            from mechanics.magic.spells.registry import get_spell as _ts_get_spell
            from mechanics.combat.awakened_resonance import get_starting_encounter_pips
            _ts_sp = _ts_get_spell(chosen_spell_id)
            if isinstance(_ts_sp, dict) and _ts_sp.get("is_ultimate") and int(_ts_sp.get("pip_cost", 0) or 0) > 0:
                mp_cost = 0
                mp_spent = 0
                req_pips = int(_ts_sp.get("pip_cost", 3))
                pips_map = session.get("player_resonance_pips") if isinstance(session.get("player_resonance_pips"), dict) else {}
                uid_key = str(user_id)
                cur_pips = int(pips_map[uid_key]) if uid_key in pips_map else get_starting_encounter_pips(int(char.get("level", 1) or 1))
                if cur_pips < req_pips and not is_custom and enforce_explicit_mp:
                    raise PermissionError(f"Not enough Resonance Pips for Signature Ultimate ({cur_pips}/{req_pips} Pips)!")

    # ── MP Validation & Improvisation Rule (staged for atomic commit) ─────
    if mp_cost > 0:
        if char.get("mp", 0) < mp_cost:
            if not is_custom and enforce_explicit_mp:
                raise PermissionError("Not enough MP for this action!")
            # Freeform custom text (or fallback): improvise with 0 MP and +2 DC penalty
            label_text += " (couldn't afford the full effort, improvised instead)"
            mp_spent = 0
            if stat not in ("NONE", "FREE", "ITEM"):
                req_val += 2

    # ── Gold Spending / Bribe Clamping Rule (staged for atomic commit) ───
    requested_gold = _safe_int(
        chosen.get("gold_spent")
        or chosen.get("gold_cost")
        or classification.get("gold_spent")
        or 0
    )
    avail_gold = max(0, int(char.get("gold", 0) or 0))
    actual_gold_spent = 0
    gold_shortfall_note = ""
    if requested_gold > 0 and requested_gold > avail_gold:
        req_val += 3
        gold_shortfall_note = (
            f"[SYSTEM NOTE: Player attempted to spend/offer {requested_gold} gold, "
            f"but only had {avail_gold} gold available (+3 DC penalty applied).]"
        )

    # ── Item Validation & Staged Consumption Rule ────────────────────────
    target_item_name = raw_pick.get("item_name") or chosen.get("item_name") or ""
    target_item_obj = raw_pick.get("item") or chosen.get("item")
    item_was_consumed = bool(chosen.get("item_consumed", False))

    if stat == "ITEM":
        if inventory is None:
            inventory = await adb(db.get_inventory, user_id)
        if not target_item_name and not target_item_obj:
            label_lower = label_text.lower()
            for inv_item in (inventory or []):
                iname = inv_item.get("name", "")
                if iname and iname.lower() in label_lower:
                    target_item_name = iname
                    target_item_obj = inv_item
                    break
        if not target_item_name and isinstance(target_item_obj, dict):
            target_item_name = target_item_obj.get("name", "")
        if target_item_name:
            verified_inv_item = next(
                (i for i in (inventory or []) if i.get("name", "").lower() == target_item_name.lower()),
                None,
            )
            if verified_inv_item is not None:
                target_item_obj = verified_inv_item
            elif is_standalone_direct_choice and enforce_explicit_mp:
                raise PermissionError(f"Item '{target_item_name}' is not in your inventory!")
        elif is_standalone_direct_choice and enforce_explicit_mp and target_item_obj is None:
            raise PermissionError("Item is not in your inventory!")
        if target_item_name and chosen.get("item_consumed", True) and target_item_obj is not None:
            from mechanics.combat import is_in_combat as _item_is_combat
            if not (isinstance(session, dict) and _item_is_combat(session)):
                item_was_consumed = True

    # ── Persona DC Modifiers ─────────────────────────────────────────
    child_romance_blocked = False
    child_blocked_npc = ""
    act_cat = str(chosen.get("action_category") or ("custom" if is_custom else "")).strip()
    deferred_dossier_discoveries: List[Dict[str, Any]] = []

    sess_dp = get_session_dialogue_partners(session) if isinstance(session, dict) else []
    explicit_target = (
        combat_target
        or req_target_npc
        or chosen.get("target_npc")
        or (classification.get("target_npc") if is_custom else None)
    )
    def _named_scene_npcs_in_label() -> List[str]:
        if not isinstance(session, dict):
            return []
        scene_pool = [
            str(n.get("name") or "").strip() if isinstance(n, dict) else str(n or "").strip()
            for n in (session.get("current_npcs") or [])
        ]
        scene_pool = [nm for nm in scene_pool if nm and nm.lower() != "none"]
        if not scene_pool:
            return []
        from content import namegen as _ng_scene_nm

        act_lbl_sc = label_text.lower()
        return [
            nm for nm in scene_pool
            if nm.lower() in act_lbl_sc
            or any(
                re.search(rf"\b{re.escape(tok)}\b", act_lbl_sc)
                for tok in _ng_scene_nm.get_unique_person_tokens(nm, peer_names=scene_pool, min_len=2)
            )
        ]

    _named_scene_matches = _named_scene_npcs_in_label()
    if not explicit_target:
        from content import namegen
        act_lbl = label_text.lower()
        named_dps = [
            dp for dp in sess_dp
            if dp and (
                dp.lower() in act_lbl
                or any(
                    re.search(rf"\b{re.escape(tok)}\b", act_lbl)
                    for tok in namegen.get_unique_person_tokens(dp, peer_names=sess_dp, min_len=2)
                )
            )
        ]
        if len(named_dps) == 1:
            explicit_target = named_dps[0]
        elif len(_named_scene_matches) == 1:
            explicit_target = _named_scene_matches[0]

    def _fallback_scene_npc_names() -> List[str]:
        if not isinstance(session, dict):
            return []
        scene_pool = [
            str(n.get("name") or "").strip() if isinstance(n, dict) else str(n or "").strip()
            for n in (session.get("current_npcs") or [])
        ]
        scene_pool = [nm for nm in scene_pool if nm and nm.lower() != "none"]
        if not scene_pool:
            return []
        return _named_scene_matches if _named_scene_matches else scene_pool

    target_candidates = [explicit_target] if explicit_target else list(sess_dp)
    _chosen_intent_pre = str(chosen.get("intent") or (classification.get("intent") if is_custom else "") or "").strip().lower()
    _chosen_sub_pre = str(chosen.get("sub_intent") or (classification.get("sub_intent") if is_custom else "") or "").strip().lower()
    from game_engine.text.matching import matches_keyword_boundary as _match_kw_bnd_pre
    from mechanics.social.conversation.social_profile import LEWD_EXPLICIT_KEYWORDS as _CS_LEWD_KWS_PRE
    _is_explicit_lewd_pre = bool(
        label_text and _match_kw_bnd_pre(label_text, _CS_LEWD_KWS_PRE, allow_negated=False)
    )
    is_romantic_attempt = (
        _is_romantic_child_guard_trigger(_chosen_intent_pre, act_cat, _chosen_sub_pre)
        or _is_explicit_lewd_pre
        or any(
            kw in label_text.lower()
            for kw in ("confess", "kiss", "flirt", "seduc", "intimate", "make out", "ask out", "romantic")
        )
    )
    if _named_scene_matches:
        _pre_raw_cands = list(_named_scene_matches)
        if explicit_target and explicit_target.strip().lower() not in {x.strip().lower() for x in _pre_raw_cands}:
            _pre_raw_cands.append(explicit_target)
        _pre_child_cands = _pre_raw_cands
    else:
        _pre_child_cands = target_candidates or (_fallback_scene_npc_names() if is_romantic_attempt else [])
    if is_romantic_attempt and _pre_child_cands:
        _scen_pre = str(session.get("scenario") or "fantasy") if isinstance(session, dict) else "fantasy"
        _cid_pre = int(char.get("id") or 0) if isinstance(char, dict) else 0
        _blocked_pre = await _find_first_child_npc_target(
            session if isinstance(session, dict) else None,
            _pre_child_cands,
            _cid_pre,
            _scen_pre,
        )
        if _blocked_pre:
            child_romance_blocked = True
            child_blocked_npc = _blocked_pre
        if child_romance_blocked:
            is_romantic_attempt = False
            act_cat = "dialogue"
            stat = "NONE"
            req_val = 0
            _accept_active_bid = False
            _free_bid = False
    _custom_social_category = ""
    _custom_social_topic_id = ""
    _custom_matched_hobbies: List[str] = []
    _custom_is_weather_commiseration = False
    _custom_social_meta: Optional[Dict[str, Any]] = None
    _effective_dialogue_privacy = ""
    _cs_trait_cat_dc = 0
    _cs_priv_cat_dc = 0
    _cs_npc_dict_saved: Optional[Dict[str, Any]] = None
    _cs_profile_saved: Any = None
    _opp_applied: Optional[Dict[str, Any]] = None
    _non_social_custom_cats = frozenset({
        "attack", "combat", "combat_attack", "combat_spell", "combat_flee", "tactic",
        "movement", "travel", "wait", "rest", "stealth",
    })
    _non_social_custom_intents = frozenset({
        "combat_attack", "combat_spell", "combat_flee", "combat_tactic",
        "movement", "travel", "wait_time", "rest_sleep", "stealth_covert", "dialogue_exit",
    })
    _is_custom_social_candidate = bool(
        is_custom
        and sess_dp
        and stat != "ITEM"
        and act_cat not in _non_social_custom_cats
        and _chosen_intent_pre not in _non_social_custom_intents
        and not bool(
            chosen.get("is_quest_action")
            or chosen.get("quest_id")
            or chosen.get("is_story_quest")
            or chosen.get("is_climax_action")
            or chosen.get("ends_dialogue")
        )
        and not (isinstance(session, dict) and game_engine.get_active_enemies(session))
    )
    _social_bystander_count = 0
    if _is_custom_social_candidate and isinstance(session, dict):
        _dp_low_set = {str(n or "").strip().lower() for n in sess_dp if str(n or "").strip()}
        _pl_nm_low = str((char or {}).get("name") or "").strip().lower()
        _seen_bystanders: set[str] = set()
        _raw_room_npcs_cs = session.get("npcs_present") or session.get("current_npcs") or []
        for _rn in (_raw_room_npcs_cs if isinstance(_raw_room_npcs_cs, list) else []):
            _rn_nm = str(_rn.get("name") or "").strip().lower() if isinstance(_rn, dict) else str(_rn or "").strip().lower()
            if _rn_nm and _rn_nm != "none" and _rn_nm not in _dp_low_set and _rn_nm != _pl_nm_low:
                _seen_bystanders.add(_rn_nm)
        _social_bystander_count = len(_seen_bystanders)
    fetched_contacts_by_low: Dict[str, Optional[Dict[str, Any]]] = {}
    _should_fetch_contacts = bool(
        not child_romance_blocked
        and target_candidates
        and isinstance(session, dict)
        and session.get("id")
        and (stat not in ("NONE", "FREE", "ITEM") or is_romantic_attempt or _is_custom_social_candidate)
    )
    _should_fetch_partners = bool(_should_fetch_contacts and is_romantic_attempt and stat not in ("NONE", "FREE", "ITEM"))
    _primary_dp_social = str(target_candidates[0] or "").strip() if target_candidates else ""
    _should_fetch_composure = bool(
        isinstance(session, dict)
        and session.get("id")
        and stat not in ("NONE", "FREE", "ITEM")
        and _primary_dp_social
        and (
            sess_dp
            or act_cat in ("dialogue", "romantic_confession", "social_invite", "affection", "disclosure_inquiry")
            or is_custom
        )
    )
    _should_fetch_topics = bool(_should_fetch_composure and is_custom)
    _cs_room_npc_pre: Optional[Dict[str, Any]] = None
    if _is_custom_social_candidate and isinstance(session, dict) and _primary_dp_social:
        for _rn_pre in (session.get("current_npcs") or session.get("npcs_present") or []):
            if isinstance(_rn_pre, dict) and str(_rn_pre.get("name") or "").strip().lower() == _primary_dp_social.lower():
                _cs_room_npc_pre = _rn_pre
                break
    _social_partners_by_low: Dict[str, Any] = {}
    _comp_ts_bundle: Optional[Dict[str, Any]] = None
    _topic_map_bundle: Dict[str, Any] = {}
    _cs_discoveries_bundle: List[Dict[str, Any]] = []
    _cs_npc_allows_flirt_bundle: Optional[bool] = None
    _cs_comp_state_bundle = ""
    _opp_intr_bundle: Dict[str, Dict[str, Any]] = {}
    _soc_bundle_err: Optional[Exception] = None

    if _should_fetch_contacts or _should_fetch_composure:
        _soc_sid = int(session["id"])
        _soc_cid = int((char or {}).get("id") or 0)
        _soc_scen = str(session.get("scenario") or "fantasy")
        _cur_day_bundle = int(session.get("current_day") or 1)
        _cur_min_bundle = _safe_minute(session.get("current_minute"), 480)

        def _load_social_target_bundle() -> tuple[
            Dict[str, Any],
            Dict[str, Any],
            Optional[Dict[str, Any]],
            Dict[str, Any],
            str,
            List[Dict[str, Any]],
            Optional[bool],
            str,
            Dict[str, Dict[str, Any]],
            Optional[Exception],
        ]:
            c_map: Dict[str, Any] = {}
            p_map: Dict[str, Any] = {}
            comp_res: Optional[Dict[str, Any]] = None
            t_res: Dict[str, Any] = {}
            eff_priv = ""
            disc_res: List[Dict[str, Any]] = []
            flirt_ok: Optional[bool] = None
            cs_comp_st = ""
            opp_intr_map: Dict[str, Dict[str, Any]] = {}
            soc_err: Optional[Exception] = None
            unenriched_targets: list[tuple[str, str, str]] = []
            with db.ReadUnitOfWork():
                if _should_fetch_contacts:
                    for dp_name in target_candidates:
                        if not dp_name:
                            continue
                        dp_low_k = str(dp_name).strip().lower()
                        dp_slug_k = dp_low_k.replace(" ", "_")
                        c_hit = db.get_contact(_soc_sid, dp_slug_k, _soc_cid)
                        c_map[dp_low_k] = c_hit
                        c_map[dp_slug_k] = c_hit
                        if (
                            isinstance(c_hit, dict)
                            and not c_hit.get("household_id")
                            and not (c_hit.get("relations") or {}).get("family")
                        ):
                            unenriched_targets.append((dp_name, dp_low_k, dp_slug_k))
                        if _should_fetch_partners:
                            try:
                                from mechanics.social.relationships import relationship_graph as _soc_rg
                                p_map[dp_low_k] = _soc_rg.get_current_partner(_soc_sid, _soc_rg.canonical_person_key(dp_name))
                            except Exception:
                                p_map[dp_low_k] = None
                if _should_fetch_composure:
                    try:
                        from mechanics.social.conversation import pacing as _soc_pacing
                        comp_res = _soc_pacing.sync_and_get_composure(
                            _soc_sid,
                            _primary_dp_social,
                            current_day=_cur_day_bundle,
                            current_minute=_cur_min_bundle,
                            scenario=_soc_scen,
                        )
                        if _should_fetch_topics:
                            t_res = db.get_social_topic_states(_soc_sid, _soc_cid, _primary_dp_social) or {}
                    except Exception as _sb_err:
                        soc_err = _sb_err
                if _is_custom_social_candidate and not child_romance_blocked:
                    try:
                        from mechanics.social.conversation.social_profile import resolve_effective_dialogue_privacy as _resolve_dlg_priv
                        eff_priv = _resolve_dlg_priv(
                            str(session.get("current_location") or ""),
                            str(session.get("current_node_id") or ""),
                            _soc_sid,
                            bystander_count=_social_bystander_count,
                        )
                    except (NameError, UnboundLocalError, ImportError):
                        raise
                    except Exception:
                        eff_priv = "public"
                    if _primary_dp_social:
                        try:
                            disc_res = db.get_contact_dossier_discoveries(_soc_sid, _soc_cid, _primary_dp_social) or []
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            disc_res = []
                        if comp_res is not None:
                            cs_comp_st = str(comp_res.get("composure_state") or "").strip().lower()
                        else:
                            try:
                                _cs_comp_row = db.get_npc_social_composure(_soc_sid, _primary_dp_social)
                                cs_comp_st = str((_cs_comp_row or {}).get("composure_state") or "").strip().lower()
                            except (NameError, UnboundLocalError, ImportError):
                                raise
                            except Exception:
                                cs_comp_st = ""
                        try:
                            from mechanics.social.conversation import deck as _cs_deck
                            flirt_ok = bool(
                                _cs_deck._npc_allows_flirt(
                                    _primary_dp_social,
                                    _cs_room_npc_pre,
                                    c_map.get(_primary_dp_social.lower()),
                                    _soc_scen,
                                    session=session,
                                    session_id=_soc_sid,
                                )
                            )
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            flirt_ok = False
            if unenriched_targets:
                with db.UnitOfWork():
                    for dp_name, dp_low_k, dp_slug_k in unenriched_targets:
                        c_fresh = db.get_contact(_soc_sid, dp_slug_k, _soc_cid)
                        c_map[dp_low_k] = c_fresh
                        c_map[dp_slug_k] = c_fresh
                        if _should_fetch_partners:
                            try:
                                from mechanics.social.relationships import relationship_graph as _soc_rg
                                p_map[dp_low_k] = _soc_rg.get_current_partner(_soc_sid, _soc_rg.canonical_person_key(dp_name))
                            except Exception:
                                p_map[dp_low_k] = None
                    if (
                        _is_custom_social_candidate
                        and not child_romance_blocked
                        and _primary_dp_social
                        and any(k == _primary_dp_social.lower() for _, k, _ in unenriched_targets)
                    ):
                        try:
                            from mechanics.social.conversation import deck as _cs_deck
                            flirt_ok = bool(
                                _cs_deck._npc_allows_flirt(
                                    _primary_dp_social,
                                    _cs_room_npc_pre,
                                    c_map.get(_primary_dp_social.lower()),
                                    _soc_scen,
                                    session=session,
                                    session_id=_soc_sid,
                                )
                            )
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            flirt_ok = False
            if _should_fetch_contacts:
                for _oi_name in target_candidates:
                    if not _oi_name:
                        continue
                    _oi_low = str(_oi_name).strip().lower()
                    _oi_rec = c_map.get(_oi_low)
                    if isinstance(_oi_rec, Mapping) and _oi_rec:
                        try:
                            _p_pre = db.resolve_npc_intrinsic_profile(
                                _soc_sid, _oi_rec, scenario=_soc_scen, persist=False
                            )
                            if isinstance(_p_pre, Mapping) and isinstance(_p_pre.get("stats"), Mapping):
                                opp_intr_map[_oi_low] = dict(_p_pre)
                        except (NameError, UnboundLocalError, ImportError):
                            raise
                        except Exception:
                            pass
            return c_map, p_map, comp_res, t_res, eff_priv, disc_res, flirt_ok, cs_comp_st, opp_intr_map, soc_err

        (
            fetched_contacts_by_low,
            _social_partners_by_low,
            _comp_ts_bundle,
            _topic_map_bundle,
            _effective_dialogue_privacy,
            _cs_discoveries_bundle,
            _cs_npc_allows_flirt_bundle,
            _cs_comp_state_bundle,
            _opp_intr_bundle,
            _soc_bundle_err,
        ) = await adb(_load_social_target_bundle)

    _romantic_body_pref_dc_mod = 0
    if _should_fetch_contacts:
        _pl_app = char.get("appearance") or {}
        if isinstance(_pl_app, str):
            try:
                _pl_app = json.loads(_pl_app)
            except Exception:
                _pl_app = {}
        _pl_app_dict = _pl_app if isinstance(_pl_app, dict) else {}
        for dp_name in target_candidates:
            if dp_name:
                c_rec = fetched_contacts_by_low.get(str(dp_name).strip().lower())
                if c_rec:
                    if stat not in ("NONE", "FREE", "ITEM"):
                        c_traits = c_rec.get("unlocked_traits") or c_rec.get("traits") or []
                        t_mods = get_combined_dc_modifiers(c_traits)
                        req_val += t_mods.get(stat, 0)
                    app_rec = c_rec.get("appearance", {})
                    if isinstance(app_rec, dict):
                        _is_active_int = False
                        if stat not in ("NONE", "FREE", "ITEM"):
                            _phys_s = session.get("physical_state") or {}
                            _exc_s = _phys_s.get("excitement") or {}
                            _exc_actors = _exc_s.get("actors") or {}
                            _dp_exc = _exc_actors.get(dp_name)
                            if not isinstance(_dp_exc, dict):
                                _dp_low = str(dp_name or "").strip().lower()
                                for _ak, _av in _exc_actors.items():
                                    if str(_ak).strip().lower() == _dp_low and isinstance(_av, dict):
                                        _dp_exc = _av
                                        break
                            _p_exc_val = int((_dp_exc or {}).get("meter", 0) or 0)

                            _pl_hp = int(char.get("hp", 10) or 10)
                            _pl_max_hp = max(1, int(char.get("max_hp", 10) or 10))
                            _pl_effs = char.get("status_effects") or []
                            if isinstance(_pl_effs, str):
                                try:
                                    _pl_effs = json.loads(_pl_effs)
                                except Exception:
                                    _pl_effs = [_pl_effs]
                            _player_bloodied = (_pl_hp <= (_pl_max_hp * 0.5)) or any(
                                any(w in str(ef).lower() for w in ("blood", "wound", "bleed", "filth", "dirty", "mud"))
                                for ef in (_pl_effs if isinstance(_pl_effs, list) else [])
                            )
                            _room_npcs = session.get("npcs_present") or session.get("current_npcs") or []
                            _t_lows = {str(t or "").strip().lower() for t in target_candidates if t}
                            _pl_low_nm = str(char.get("name") or "").strip().lower()
                            from mechanics.characters.physical_state import is_erotic_intimate_contact
                            _chosen_sub = str(chosen.get("sub_intent") or (classification.get("sub_intent") if is_custom else "") or "").strip()
                            _chosen_sub_low = _chosen_sub.lower()
                            _flow_st_prep = str((_phys_s.get("intimacy_flow") or {}).get("stage") or _exc_s.get("stage") or "").strip().upper()
                            _is_genital_or_s3_act = (
                                _chosen_sub_low in (
                                    "intercourse", "oral_give", "oral_receive", "oral_mutual",
                                    "manual_give", "manual_receive", "manual_mutual",
                                    "anal_give", "anal_receive", "anal_mutual", "foreplay",
                                    "self_pleasure_player", "self_pleasure_partner", "self_pleasure_mutual",
                                )
                                or any(
                                    k in label_text.lower()
                                    for k in (
                                        "undress", "strip", "naked", "nude", "oral", "intercourse",
                                        "penetrat", "fuck", "fondle", "grope", "squeeze breast",
                                        "squeeze ass", "finger",
                                    )
                                )
                            )
                            _is_s1_s2_warmup_only = (
                                (
                                    _flow_st_prep in ("S1", "S2")
                                    or _chosen_sub_low in (
                                        "kiss", "flirt", "flirt_chemistry", "romantic_warm",
                                        "date", "date_invite", "confession", "romantic_confession",
                                        "ask_partner_desire", "player_yielded", "relocate_private", "relocate_discreet",
                                    )
                                )
                                and not _is_genital_or_s3_act
                            )
                            _is_s1_s2_stage_inactive = (_flow_st_prep in ("S1", "S2") and not bool(_exc_s.get("active")))
                            _is_active_int = bool(
                                not _is_s1_s2_warmup_only
                                and (
                                    bool(_exc_s.get("active"))
                                    or _flow_st_prep in ("S3", "S4", "S5")
                                    or (is_erotic_intimate_contact(str(_phys_s.get("intimate_contact") or "")) and not _is_s1_s2_stage_inactive)
                                )
                            )
                            _co_partner_lows = set(_t_lows)
                            if _is_active_int:
                                for _cp_n in (_exc_s.get("current_partners") or []):
                                    if str(_cp_n or "").strip():
                                        _co_partner_lows.add(str(_cp_n).strip().lower())
                                for _dp_n in (sess_dp or []):
                                    if str(_dp_n or "").strip():
                                        _co_partner_lows.add(str(_dp_n).strip().lower())
                            _has_bystanders = any(
                                (isinstance(rn, dict) and str(rn.get("name") or "").strip().lower() not in _co_partner_lows and str(rn.get("name") or "").strip().lower() != _pl_low_nm)
                                or (isinstance(rn, str) and rn.strip().lower() not in _co_partner_lows and rn.strip().lower() != _pl_low_nm)
                                for rn in (_room_npcs if isinstance(_room_npcs, list) else [])
                            )
                            _c_shared_cnt = len(c_rec.get("gameplay_intimate_events") or [])
                            _c_rel_score = int(c_rec.get("relationship_score", c_rec.get("score", 0)) or 0)
                            _c_rel_track = str(c_rec.get("relationship_track") or c_rec.get("track") or "platonic")
                            _c_is_hostile = str(c_rec.get("disposition") or "").strip().lower() == "hostile"
                            from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_dr_prep
                            _lbl_low_prep = label_text.lower()
                            _eff_sub_prep = _chosen_sub
                            if not _eff_sub_prep and _is_active_int:
                                _is_hard_wd_prep = any(
                                    kw in _lbl_low_prep for kw in ("step back", "get dressed", "leave the room", "leave the bed", "part ways", "walk away")
                                )
                                if not _is_hard_wd_prep and any(
                                    kw in _lbl_low_prep for kw in ("aftercare", "pull out and cuddle", "stop and hold", "ease back and cuddle", "wrap up and cuddle", "cuddle instead")
                                ):
                                    _eff_sub_prep = "aftercare"
                            _p_sat_map_prep = _exc_s.get("partner_satisfaction") if isinstance(_exc_s.get("partner_satisfaction"), dict) else {}
                            _p_sat_prep = str((_dp_exc or {}).get("satisfaction_state") or _p_sat_map_prep.get(dp_name) or "").strip().lower()
                            if not _p_sat_prep and _p_sat_map_prep:
                                _dp_low_sat = str(dp_name or "").strip().lower()
                                for _sk_p, _sv_p in _p_sat_map_prep.items():
                                    if str(_sk_p).strip().lower() == _dp_low_sat:
                                        _p_sat_prep = str(_sv_p or "").strip().lower()
                                        break

                            _phys_flow_prep = _phys_s.get("intimacy_flow") if isinstance(_phys_s, dict) else None
                            _ref_dislikes_map = (
                                (_phys_flow_prep.get("refused_dislikes") or {})
                                if isinstance(_phys_flow_prep, dict)
                                else {}
                            )
                            _dp_ref_counts = (
                                _ref_dislikes_map.get(str(dp_name or "").strip().lower())
                                if isinstance(_ref_dislikes_map, dict)
                                else None
                            )
                            _repeat_ref_cnt = 0
                            if isinstance(_dp_ref_counts, dict):
                                from mechanics.intimacy.preferences import evaluate_turn_preferences as _eval_ref_prep
                                _ev_ref_prep = _eval_ref_prep(
                                    app_rec,
                                    action_text=label_text,
                                    scene_position=str((_phys_s or {}).get("scene_position") or ""),
                                    sub_intent=_eff_sub_prep,
                                    has_bystanders=(_has_bystanders if (_is_active_int or _is_genital_or_s3_act) else False),
                                    player_is_bloodied=_player_bloodied,
                                    intent_category=("affection_touch" if (_is_s1_s2_warmup_only and act_cat == "intimate_act") else act_cat),
                                    is_active_intimacy=_is_active_int,
                                    choice_pref_ids=(chosen.get("pref_ids") or chosen.get("choice_pref_ids")),
                                    status_effects=char.get("status_effects"),
                                    is_round_two=(_eff_sub_prep == "round_two"),
                                )
                                for _d_id_ref in (_ev_ref_prep.get("matched_dislike_ids") or ()):
                                    _repeat_ref_cnt = max(_repeat_ref_cnt, int(_dp_ref_counts.get(_d_id_ref, 0) or 0))
                                if _ev_ref_prep.get("custom_turn_off_hits"):
                                    for _ct_ref in _ev_ref_prep["custom_turn_off_hits"]:
                                        _repeat_ref_cnt = max(_repeat_ref_cnt, int(_dp_ref_counts.get(str(_ct_ref).lower(), 0) or 0))

                            _dp_aroused_stacks = (
                                len(_dp_exc.get("aroused_sources"))
                                if isinstance(_dp_exc, dict) and isinstance(_dp_exc.get("aroused_sources"), list)
                                else int((_dp_exc or {}).get("aroused_stacks") or 0)
                            )
                            req_val += calculate_intimate_action_dc_modifier(
                                label_text,
                                app_rec,
                                player_appearance=_pl_app_dict,
                                partner_excitement=_p_exc_val,
                                player_is_bloodied=_player_bloodied,
                                has_bystanders=(_has_bystanders if (_is_active_int or _is_genital_or_s3_act) else False),
                                intent_category=("affection_touch" if (_is_s1_s2_warmup_only and act_cat == "intimate_act") else act_cat),
                                is_active_intimacy=_is_active_int,
                                sub_intent=_eff_sub_prep,
                                relationship_score=_c_rel_score,
                                relationship_track=_c_rel_track,
                                shared_intimate_count=_c_shared_cnt,
                                is_hostile=_c_is_hostile,
                                in_desire_room=_is_dr_prep(session),
                                partner_satisfaction=_p_sat_prep,
                                scene_position=str((_phys_s or {}).get("scene_position") or ""),
                                choice_pref_ids=(chosen.get("pref_ids") or chosen.get("choice_pref_ids")),
                                status_effects=char.get("status_effects"),
                                is_round_two=(_eff_sub_prep == "round_two"),
                                repeat_refusal_count=_repeat_ref_cnt,
                                partner_aroused_stacks=_dp_aroused_stacks,
                            )
                        from content.scenario_data import is_nsfw_scenario as _is_nsfw_prep
                        if _is_nsfw_prep(str(session.get("scenario") or "fantasy")) and (is_romantic_attempt or _is_active_int if stat not in ("NONE", "FREE", "ITEM") else is_romantic_attempt):
                            from mechanics.intimacy import (
                                get_erotic_openness_label,
                                match_sensitive_spots,
                                normalize_openness_tier,
                            )
                            from mechanics.intimacy.preferences import (
                                INTIMATE_PREFERENCE_CATALOG,
                                evaluate_turn_preferences,
                            )
                            _prep_recs = []
                            _raw_op_prep = app_rec.get("erotic_openness") or app_rec.get("openness")
                            if _raw_op_prep not in (None, ""):
                                _op_t_prep = normalize_openness_tier(_raw_op_prep)
                                _prep_recs.append({
                                    "fact_category": "openness",
                                    "fact_key": f"openness:{_op_t_prep}",
                                    "fact_value": get_erotic_openness_label(_op_t_prep).split("(")[0].strip(),
                                })
                            for _sp in match_sensitive_spots(label_text, app_rec.get("sensitive_spots"))[:1]:
                                _spc = re.sub(r'\([^)]*\)', '', _sp).strip()
                                if _spc:
                                    _prep_recs.append({"fact_category": "sensitive_spot", "fact_key": f"sensitive_spot:{_spc.lower()}", "fact_value": _spc})
                            _phys_s_disc = (session.get("physical_state") if isinstance(session.get("physical_state"), dict) else {})
                            _eff_sub_disc = str(chosen.get("sub_intent") or (classification.get("sub_intent") if is_custom else "") or "").strip()
                            _ev_prep = evaluate_turn_preferences(
                                app_rec,
                                action_text=label_text,
                                scene_position=str(_phys_s_disc.get("scene_position") or ""),
                                sub_intent=_eff_sub_disc,
                                status_effects=char.get("status_effects"),
                                is_round_two=(_eff_sub_disc == "round_two"),
                                choice_pref_ids=(chosen.get("pref_ids") or chosen.get("choice_pref_ids")),
                            )
                            for _pd_id in (_ev_prep.get("matched_touch_pacing_ids") or [])[:1]:
                                _pd_sp = INTIMATE_PREFERENCE_CATALOG.get(_pd_id)
                                if _pd_sp:
                                    _prep_recs.append({"fact_category": "desire", "fact_key": f"desire:{_pd_id}", "fact_value": _pd_sp.name})
                            for _cl_hit in (_ev_prep.get("custom_like_hits") or [])[:1]:
                                if not (_ev_prep.get("matched_touch_pacing_ids")):
                                    _prep_recs.append({"fact_category": "desire", "fact_key": f"desire:{_cl_hit.lower()}", "fact_value": _cl_hit})
                            for _pk_id in (_ev_prep.get("matched_kink_ids") or [])[:1]:
                                _pk_sp = INTIMATE_PREFERENCE_CATALOG.get(_pk_id)
                                if _pk_sp:
                                    _prep_recs.append({"fact_category": "kink", "fact_key": f"kink:{_pk_id}", "fact_value": _pk_sp.name})
                            for _pa_id in (list(_ev_prep.get("matched_act_like_ids") or []) + list(_ev_prep.get("matched_dislike_ids") or []))[:1]:
                                _pa_sp = INTIMATE_PREFERENCE_CATALOG.get(_pa_id)
                                if _pa_sp:
                                    _prep_recs.append({"fact_category": "act_pref", "fact_key": f"act_pref:{_pa_id}", "fact_value": _pa_sp.name})
                            if _prep_recs:
                                deferred_dossier_discoveries.append({
                                    "npc_name": dp_name,
                                    "records": list(_prep_recs),
                                    "primary_character_id": int(char.get("id") or 0),
                                    "discovery_source": "intimacy",
                                })
                        if is_romantic_attempt:
                            from mechanics.intimacy import evaluate_height_preference, evaluate_physique_preference
                            _npc_traits_bp = c_rec.get("unlocked_traits") or c_rec.get("traits")
                            _h_eval = evaluate_height_preference(
                                _pl_app_dict,
                                app_rec,
                                npc_gender=str(c_rec.get("gender") or ""),
                                npc_race=str(c_rec.get("race") or ""),
                                npc_name=dp_name,
                                player_race=str(char.get("race") or ""),
                                npc_traits=_npc_traits_bp,
                            )
                            _pl_phys_app = dict(_pl_app_dict) if isinstance(_pl_app_dict, dict) else {}
                            if char.get("physique") and not _pl_phys_app.get("physique"):
                                _pl_phys_app["physique"] = char.get("physique")
                            _p_eval = evaluate_physique_preference(
                                _pl_phys_app,
                                app_rec,
                                npc_gender=str(c_rec.get("gender") or ""),
                                npc_race=str(c_rec.get("race") or ""),
                                npc_name=dp_name,
                                player_race=str(char.get("race") or ""),
                                npc_traits=_npc_traits_bp,
                            )
                            if stat not in ("NONE", "FREE", "ITEM"):
                                _bp_dc_step = int(_h_eval.get("dc_mod") or 0) + int(_p_eval.get("dc_mod") or 0)
                                req_val += _bp_dc_step
                                _romantic_body_pref_dc_mod += _bp_dc_step
                            _bp_disc_recs = []
                            _h_tp = _h_eval.get("triggered_pref")
                            if isinstance(_h_tp, dict) and _h_tp.get("fact_key"):
                                _bp_disc_recs.append({
                                    "fact_category": "body_pref",
                                    "fact_key": _h_tp["fact_key"],
                                    "fact_value": _h_tp["fact_value"],
                                })
                            _p_tp = _p_eval.get("triggered_pref")
                            if isinstance(_p_tp, dict) and _p_tp.get("fact_key"):
                                _bp_disc_recs.append({
                                    "fact_category": "body_pref",
                                    "fact_key": _p_tp["fact_key"],
                                    "fact_value": _p_tp["fact_value"],
                                })
                            if _bp_disc_recs:
                                deferred_dossier_discoveries.append({
                                    "npc_name": dp_name,
                                    "records": _bp_disc_recs,
                                    "primary_character_id": int(char.get("id") or 0),
                                    "discovery_source": "romance",
                                })
                if is_romantic_attempt and stat not in ("NONE", "FREE", "ITEM"):
                    try:
                        from mechanics.social.relationships import relationship_graph as rg
                        curr_p = _social_partners_by_low.get(str(dp_name).strip().lower())
                        if curr_p and not rg.is_player_person_key(curr_p.get("person_key")):
                            req_val += 3
                    except Exception:
                        pass

    _opp_mood_dc_mod = 0
    if _should_fetch_composure:
        try:
            if _soc_bundle_err is not None:
                raise _soc_bundle_err
            from mechanics.social.conversation import pacing as _ts_pacing
            from mechanics.social.conversation.conversation_choices import _infer_social_category_from_choice
            _cur_day_ts = int(session.get("current_day") or 1)
            _cur_min_ts = _safe_minute(session.get("current_minute"), 480)
            _comp_ts = _comp_ts_bundle or {}
            _, _mood_dc_mod = _ts_pacing.derive_mood_and_dc_mod(
                int(_comp_ts.get("current_composure", 100)),
                int(_comp_ts.get("max_composure", 100)),
                str(_comp_ts.get("composure_state") or "composed"),
                clear_the_air_required=bool(int(_comp_ts.get("clear_the_air_required") or 0) == 1),
            )
            _opp_mood_dc_mod = int(_mood_dc_mod or 0)
            if is_custom or not chosen.get("_seed_reconciled"):
                req_val += int(_mood_dc_mod or 0)
                if (
                    int(_comp_ts.get("current_composure", 100)) <= 0
                    and _ts_pacing.is_composure_locked_out(_comp_ts, _cur_day_ts, _cur_min_ts)
                    and str(_comp_ts.get("composure_state") or "") == "cold_shoulder"
                ):
                    req_val += 3

            if is_custom:
                _lbl_c = label_text.lower()
                _inf_cat = str(chosen.get("category") or "").strip().lower() or _infer_social_category_from_choice({"label": label_text})
                chosen["category"] = _inf_cat
                if any(w in _lbl_c for w in ("insult", "mock", "humiliate", "belittle", "sneer", "pathetic", "worthless", "trash")):
                    chosen["is_cruel"] = True
                if mp_cost > 0 and any(w in _lbl_c for w in ("charm", "mind", "telepath", "hypno", "compel", "glamour", "suggest")):
                    chosen["is_covert_ability"] = True

                _cid_ts = int((char or {}).get("id") or 0)
                _t_map = _topic_map_bundle
                _kw_map = {
                    "work_calling": ("work", "job", "duty", "duties", "club", "career", "calling", "profession"),
                    "passions_likes": ("like", "likes", "hobby", "hobbies", "passion", "favorite", "enjoy"),
                    "pet_peeves": ("dislike", "dislikes", "hate", "annoy", "pet peeve"),
                    "daily_routine": ("schedule", "routine", "usual", "hang out", "where do you"),
                    "family_roots": ("family", "hometown", "parents", "sibling", "brother", "sister", "childhood"),
                }
                _matched_locked_tid = ""
                for _tid_cand, _tr in (_t_map or {}).items():
                    if _ts_pacing.is_topic_available(
                        int(session["id"]),
                        _cid_ts,
                        _primary_dp_social,
                        _tid_cand,
                        current_day=_cur_day_ts,
                        current_minute=_cur_min_ts,
                        preloaded_states=_t_map,
                    ):
                        continue
                    _slug = _tid_cand.split(":", 1)[1] if ":" in _tid_cand else _tid_cand
                    if (
                        (chosen.get("topic_id") and str(chosen["topic_id"]) == _tid_cand)
                        or (_slug in _kw_map and any(kw in _lbl_c for kw in _kw_map[_slug]))
                        or (_tid_cand.startswith(f"{_inf_cat}:") and str(_tr.get("last_outcome") or "") in ("fail", "crit_fail"))
                    ):
                        _matched_locked_tid = _tid_cand
                        break
                if _matched_locked_tid:
                    chosen["_topic_locked_attempt"] = True
                    chosen["topic_id"] = _matched_locked_tid
                    req_val += 2
                elif not chosen.get("topic_id"):
                    chosen["topic_id"] = f"{_inf_cat}:custom_chat"
                req_val = max(3, min(15, req_val))
        except Exception as _soc_m_err:
            log.debug("Social custom metering skipped: %s", _soc_m_err)

    if _is_custom_social_candidate and not child_romance_blocked:
        try:
            from content.scenario_data import is_nsfw_scenario as _is_nsfw_cs
            from mechanics.social.conversation.social_profile import (
                classify_custom_social_action as _cls_custom_soc,
                evaluate_dialogue_privacy_modifiers as _eval_dlg_priv_mods,
                resolve_effective_dialogue_privacy as _resolve_dlg_priv_fb,
                resolve_npc_social_profile as _resolve_soc_prof,
            )
            _cs_scen = str(session.get("scenario") or "fantasy") if isinstance(session, dict) else "fantasy"
            _cs_is_nsfw = bool(_is_nsfw_cs(_cs_scen))
            _cs_target_name = _primary_dp_social or str(sess_dp[0] or "").strip()
            _cs_contact = fetched_contacts_by_low.get(_cs_target_name.lower()) if _cs_target_name else None
            _cs_npc_dict: Dict[str, Any] = {}
            if isinstance(_cs_room_npc_pre, dict) and _cs_target_name == _primary_dp_social:
                _cs_npc_dict.update(_cs_room_npc_pre)
            elif isinstance(session, dict) and _cs_target_name:
                for _rn_cs in (session.get("current_npcs") or session.get("npcs_present") or []):
                    if isinstance(_rn_cs, dict) and str(_rn_cs.get("name") or "").strip().lower() == _cs_target_name.lower():
                        _cs_npc_dict.update(_rn_cs)
                        break
            if isinstance(_cs_contact, dict):
                for _ck_cs, _cv_cs in _cs_contact.items():
                    if _ck_cs == "basic_info" and isinstance(_cv_cs, dict) and isinstance(_cs_npc_dict.get("basic_info"), dict):
                        _merged_bi = dict(_cs_npc_dict["basic_info"])
                        _merged_bi.update(_cv_cs)
                        _cs_npc_dict["basic_info"] = _merged_bi
                    elif _cv_cs not in (None, "", [], {}) or _ck_cs not in _cs_npc_dict:
                        _cs_npc_dict[_ck_cs] = _cv_cs
            if _cs_target_name and not _cs_npc_dict.get("name"):
                _cs_npc_dict["name"] = _cs_target_name
            from mechanics.characters.rosters.anomalous_npc_tags import TAG_ANOMALY_ENTITY as _TAG_ANOM_ENT_CS
            from mechanics.characters.rosters.roster_tags import is_child_record as _is_child_rec_cs
            _cs_bi = _cs_npc_dict.get("basic_info") if isinstance(_cs_npc_dict.get("basic_info"), dict) else {}
            _cs_srt = str(_cs_npc_dict.get("social_role_type") or _cs_bi.get("social_role_type") or "").strip().lower()
            _cs_is_family = bool(
                _cs_srt in ("family_relative", "parent")
                or _cs_npc_dict.get("is_family")
                or _cs_npc_dict.get("is_adult_family")
                or _cs_bi.get("is_family")
                or _cs_bi.get("is_adult_family")
            )
            _cs_is_child_target = bool(_is_child_rec_cs(_cs_npc_dict, scen_key=_cs_scen))
            if not _cs_is_child_target and target_candidates:
                _cs_scene_pool = (session.get("current_npcs") or session.get("npcs_present") or []) if isinstance(session, dict) else []
                for _tc_nm in target_candidates:
                    _tc_clean = str(_tc_nm or "").strip()
                    _tc_low = _tc_clean.lower()
                    if not _tc_low or _tc_low == _cs_target_name.lower():
                        continue
                    _tc_rec: Dict[str, Any] = {"name": _tc_clean}
                    for _rn_tc in _cs_scene_pool:
                        if isinstance(_rn_tc, dict) and str(_rn_tc.get("name") or "").strip().lower() == _tc_low:
                            _tc_rec.update(_rn_tc)
                            break
                    _tc_contact = fetched_contacts_by_low.get(_tc_low)
                    if isinstance(_tc_contact, dict):
                        for _tck, _tcv in _tc_contact.items():
                            if _tck == "basic_info" and isinstance(_tcv, dict) and isinstance(_tc_rec.get("basic_info"), dict):
                                _m_tc_bi = dict(_tc_rec["basic_info"])
                                _m_tc_bi.update(_tcv)
                                _tc_rec["basic_info"] = _m_tc_bi
                            elif _tcv not in (None, "", [], {}) or _tck not in _tc_rec:
                                _tc_rec[_tck] = _tcv
                    if _is_child_rec_cs(_tc_rec, scen_key=_cs_scen):
                        _cs_is_child_target = True
                        break
            _cs_is_child_player = bool(is_child_player_profile(session if isinstance(session, dict) else None, char))
            _cs_rel_score = _safe_int(_cs_npc_dict.get("relationship_score", _cs_npc_dict.get("score", 0)), 0)
            _cs_is_hostile = bool(
                str(_cs_npc_dict.get("disposition") or "").strip().lower() == "hostile"
                or _cs_rel_score <= -51
                or _cs_comp_state_bundle == "cold_shoulder"
            )
            _cs_role_low = str(_cs_npc_dict.get("role") or _cs_bi.get("role") or "").strip().lower()
            _cs_is_anomaly = bool(
                _cs_npc_dict.get("is_anomalous_entity")
                or _cs_bi.get("is_anomalous_entity")
                or _cs_srt == "anomaly"
                or str(_cs_npc_dict.get("npc_type") or _cs_bi.get("npc_type") or "").strip().lower() == "anomaly"
                or str(_cs_npc_dict.get("anomalous_npc_tag") or _cs_bi.get("anomalous_npc_tag") or "").strip().lower() == _TAG_ANOM_ENT_CS
                or any(k in _cs_role_low for k in ("non-hostile entity", "non-hostile object", "non-hostile phenomenon"))
            )
            if _cs_npc_allows_flirt_bundle is None:
                from mechanics.social.conversation import deck as _cs_deck_mem
                _cs_role_eligible = bool(
                    _cs_deck_mem._npc_allows_flirt(
                        _cs_target_name,
                        _cs_room_npc_pre,
                        _cs_contact,
                        _cs_scen,
                        session=session if isinstance(session, dict) else None,
                        session_id=0,
                    )
                )
            else:
                _cs_role_eligible = bool(_cs_npc_allows_flirt_bundle)
            _cs_allows_flirt = bool(
                not child_romance_blocked
                and not _cs_is_child_target
                and not _cs_is_child_player
                and not _cs_is_family
                and not _cs_is_hostile
                and not _cs_is_anomaly
                and _cs_role_eligible
            )
            _cs_profile = _resolve_soc_prof(
                _cs_npc_dict,
                session=session if isinstance(session, dict) else None,
                discoveries=_cs_discoveries_bundle,
                is_nsfw=_cs_is_nsfw,
                allows_flirt=_cs_allows_flirt,
                current_minute=_safe_minute(session.get("current_minute"), 480) if isinstance(session, dict) else 480,
                player_status_effects=char.get("status_effects") if isinstance(char, Mapping) else None,
            )
            if not _effective_dialogue_privacy and isinstance(session, dict):
                _cs_sid = int(session.get("id") or 0)
                _cs_loc = str(session.get("current_location") or "")
                _cs_nid = str(session.get("current_node_id") or "")

                def _load_eff_priv_fallback() -> str:
                    with db.ReadUnitOfWork():
                        return _resolve_dlg_priv_fb(
                            _cs_loc,
                            _cs_nid,
                            _cs_sid,
                            bystander_count=_social_bystander_count,
                        )

                _effective_dialogue_privacy = await adb(_load_eff_priv_fallback)
            _cs_meta = _cls_custom_soc(
                label_text,
                is_nsfw=_cs_is_nsfw,
                allows_flirt=_cs_allows_flirt,
                npc_profile=_cs_profile,
                scenario=_cs_scen,
            )
            _custom_social_category = str(_cs_meta.get("social_category") or "friendly")
            _cs_topics = list(_cs_meta.get("matched_topics") or [])
            _custom_social_topic_id = str(_cs_topics[0]) if _cs_topics else ""
            _custom_matched_hobbies = list(_cs_meta.get("matched_hobbies") or [])
            _custom_is_weather_commiseration = bool(_cs_meta.get("is_weather_commiseration"))
            _custom_social_meta = dict(_cs_meta)
            chosen["social_category"] = _custom_social_category
            chosen["social_topic_id"] = _custom_social_topic_id
            chosen["_matched_hobbies"] = list(_custom_matched_hobbies)
            chosen["_is_weather_commiseration"] = _custom_is_weather_commiseration
            chosen["_custom_social_meta"] = dict(_custom_social_meta)
            _cs_npc_dict_saved = dict(_cs_npc_dict)
            _cs_profile_saved = _cs_profile
            if stat not in ("NONE", "FREE", "ITEM") and _custom_social_category not in ("quest", "exit"):
                _cs_priv_eval = _eval_dlg_priv_mods(
                    _custom_social_category,
                    _effective_dialogue_privacy or "public",
                    _cs_profile,
                )
                _cs_trait_cat_dc = int(_cs_profile.category_dc_mods.get(_custom_social_category, 0) or 0)
                _cs_priv_cat_dc = int(_cs_priv_eval.get("dc_mod", 0) or 0)
                req_val = max(3, min(15, req_val + _cs_trait_cat_dc + _cs_priv_cat_dc))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _cs_err:
            log.debug("Custom social parity classifier skipped: %s", _cs_err)

    # ── Asymmetric Opposed Social Target (Freeform & Non-Seed LLM Social Actions) ──
    _opp_exempt = bool(
        child_romance_blocked
        or chosen.get("_seed_reconciled")
        or chosen.get("_opposed_dc_exempt")
        or _chosen_intent_pre in ("romantic_confession", "party_recruit")
        or str(chosen.get("intent") or "").strip().lower() in ("romantic_confession", "party_recruit")
        or chosen.get("is_quest_action")
        or chosen.get("quest_id")
        or chosen.get("is_story_quest")
        or chosen.get("is_climax_action")
        or chosen.get("ends_dialogue")
        or stat in ("NONE", "FREE", "ITEM")
        or req_val <= 0
        or (isinstance(session, dict) and game_engine.get_active_enemies(session))
    )
    _opp_social_cats = frozenset({
        "dialogue", "social", "social_invite", "affection", "disclosure_inquiry",
        "flirt", "flirty", "flirt_chemistry", "lewd", "lewd_explicit", "persuade",
        "debate", "deep", "friendly", "funny", "bold", "intimidate", "bluff",
        "lie", "dodge", "deceive", "call_bluff", "read_intent", "interrogation",
        "clear_the_air", "friction_rivalry", "humor_banter", "get_to_know",
        "callbacks_history", "friendly_situational",
    })
    _opp_social_intents = frozenset({
        "dialogue_init", "dialogue_reply", "flirt", "persuade", "bluff", "intimidate",
        "disclosure_inquiry", "affection_touch", "social", "social_sandbox",
    })
    _opp_is_social_action = bool(
        not _opp_exempt
        and act_cat not in _non_social_custom_cats
        and _chosen_intent_pre not in _non_social_custom_intents
        and (
            _is_custom_social_candidate
            or str(act_cat or "").strip().lower() in _opp_social_cats
            or str(chosen.get("category") or "").strip().lower() in _opp_social_cats
            or bool(chosen.get("social_category"))
            or _chosen_intent_pre in _opp_social_intents
            or _chosen_intent_pre.startswith("social")
        )
    )
    if _opp_is_social_action:
        _opp_target_name = str(
            explicit_target
            or chosen.get("target_npc")
            or (target_candidates[0] if target_candidates else "")
            or _primary_dp_social
            or ""
        ).strip()
        if not _opp_target_name and isinstance(session, dict):
            _lbl_opp_low = label_text.lower()
            for _rn_opp in (session.get("current_npcs") or session.get("npcs_present") or []):
                _rn_opp_nm = str(_rn_opp.get("name") if isinstance(_rn_opp, dict) else _rn_opp or "").strip()
                if _rn_opp_nm and len(_rn_opp_nm) >= 3 and _rn_opp_nm.lower() in _lbl_opp_low:
                    _opp_target_name = _rn_opp_nm
                    break
        if _opp_target_name:
            try:
                from mechanics.attributes import compute_opposed_social_target as _compute_opp_tgt
                from mechanics.social.conversation.deck import (
                    compute_consumable_social_modifiers as _compute_opp_cons,
                )
                from mechanics.social.conversation.social_profile import (
                    canonicalize_social_category as _canon_opp_cat,
                    compute_vibe_leverage_shift as _compute_opp_vibe_lev,
                    resolve_npc_intrinsic_profile_safe as _resolve_opp_intr_safe,
                    resolve_npc_social_profile as _resolve_opp_soc_prof,
                )

                _opp_scen = str((session or {}).get("scenario") or "fantasy") if isinstance(session, dict) else "fantasy"
                _opp_rec: Dict[str, Any] = {}
                if isinstance(_cs_npc_dict_saved, dict) and str(_cs_npc_dict_saved.get("name") or "").strip().lower() == _opp_target_name.lower():
                    _opp_rec.update(_cs_npc_dict_saved)
                else:
                    if isinstance(session, dict):
                        for _rn_o in (session.get("current_npcs") or session.get("npcs_present") or []):
                            if isinstance(_rn_o, dict) and str(_rn_o.get("name") or "").strip().lower() == _opp_target_name.lower():
                                _opp_rec.update(_rn_o)
                                break
                    _opp_ct = fetched_contacts_by_low.get(_opp_target_name.lower())
                    if isinstance(_opp_ct, dict):
                        for _ok, _ov in _opp_ct.items():
                            if _ok in ("basic_info", "appearance") and isinstance(_ov, dict) and isinstance(_opp_rec.get(_ok), dict):
                                _m_sub_o = dict(_opp_rec[_ok])
                                for _sk, _sv in _ov.items():
                                    if _sv not in (None, "", [], {}) or _sk not in _m_sub_o:
                                        _m_sub_o[_sk] = _sv
                                _opp_rec[_ok] = _m_sub_o
                            elif _ov not in (None, "", [], {}) or _ok not in _opp_rec:
                                _opp_rec[_ok] = _ov
                if not _opp_rec.get("name"):
                    _opp_rec["name"] = _opp_target_name

                _opp_sid = int((session or {}).get("id") or 0) if isinstance(session, dict) else 0

                _opp_pre_intr = _opp_intr_bundle.get(_opp_target_name.lower())
                if isinstance(_opp_pre_intr, dict) and isinstance(_opp_pre_intr.get("stats"), Mapping):
                    _opp_intr = _opp_pre_intr
                else:
                    def _load_opp_intrinsic() -> Dict[str, Any]:
                        if _opp_sid:
                            try:
                                _p_db = db.resolve_npc_intrinsic_profile(
                                    _opp_sid, _opp_rec, scenario=_opp_scen, persist=False
                                )
                                if isinstance(_p_db, Mapping) and isinstance(_p_db.get("stats"), Mapping):
                                    return dict(_p_db)
                            except Exception:
                                pass
                        return _resolve_opp_intr_safe(_opp_rec, session=session, scenario=_opp_scen)

                    _opp_intr = await adb(_load_opp_intrinsic)
                _raw_opp_cat = str(
                    _custom_social_category
                    or chosen.get("social_category")
                    or chosen.get("category")
                    or act_cat
                    or "friendly"
                ).strip().lower()
                _lbl_cat_low = label_text.lower()
                if re.search(r"\b(?:call\s+bluff|call\s+out|read\s+intent)\b", _lbl_cat_low):
                    _opp_cat = "call_bluff"
                elif re.search(r"\b(?:bluff|lie|lies|lied|fib|excuse|deceive)\b", _lbl_cat_low):
                    _opp_cat = "bluff"
                elif re.search(r"\b(?:intimidat\w*|threaten\w*)\b", _lbl_cat_low):
                    _opp_cat = "intimidate"
                elif re.search(r"\b(?:flirt\w*|charm\w*|seduc\w*)\b", _lbl_cat_low):
                    _opp_cat = "flirty"
                elif re.search(r"\b(?:persuad\w*|debate\w*|convince\w*|argue\w*)\b", _lbl_cat_low):
                    _opp_cat = "persuade"
                elif _raw_opp_cat in ("dialogue", "social", ""):
                    _opp_cat = "friendly"
                elif _raw_opp_cat in ("bluff", "lie", "dodge", "deceive", "call_bluff", "intimidate", "persuade", "interrogation", "clear_the_air", "flirt", "charm"):
                    _opp_cat = "flirty" if _raw_opp_cat in ("flirt", "charm") else _raw_opp_cat
                else:
                    _opp_cat = _canon_opp_cat(_raw_opp_cat)

                _opp_score = _safe_int(_opp_rec.get("relationship_score", _opp_rec.get("score", 0)), 0)
                _opp_track = str(_opp_rec.get("track") or _opp_rec.get("relationship_track") or "platonic").strip().lower()
                _opp_is_warm_flirt = bool(_opp_score >= 50 or _opp_track == "romantic")

                _opp_soc_prof = _cs_profile_saved if _cs_profile_saved is not None else _resolve_opp_soc_prof(
                    _opp_rec,
                    session=session if isinstance(session, dict) else None,
                    player_equipped_items=[
                        i for i in (inventory or ()) if isinstance(i, dict) and bool(i.get("equipped"))
                    ] if inventory is not None else None,
                    player_status_effects=char.get("status_effects") if isinstance(char, Mapping) else None,
                )
                _opp_openness = str(getattr(_opp_soc_prof, "openness_tier", "moderate") or "moderate").strip().lower()
                _opp_comfort = str(getattr(_opp_soc_prof, "comfort_stage", "guarded") or "guarded").strip().lower()
                _opp_is_guarded_prude = bool(_opp_openness == "prude" and _opp_comfort == "guarded")
                _opp_topic_id = str(
                    _custom_social_topic_id or chosen.get("social_topic_id") or chosen.get("topic_id") or ""
                ).strip()
                _opp_cons = _compute_opp_cons(
                    char.get("status_effects") if isinstance(char, Mapping) else (),
                    _opp_rec.get("status_effects"),
                    _opp_cat,
                    topic_id=_opp_topic_id,
                    clear_the_air_required=(_opp_cat == "clear_the_air"),
                    is_guarded_prude=_opp_is_guarded_prude,
                )
                _opp_vibe_lev = 0 if _opp_cat == "clear_the_air" else _compute_opp_vibe_lev(
                    _opp_soc_prof, consumable_dc_mod=int(_opp_cons["dc_mod"])
                )
                _opp_rel_mod = 0
                if _opp_cat in ("flirty", "lewd"):
                    if _opp_cat == "flirty":
                        if _opp_score >= 160:
                            _opp_rel_mod = -2
                        elif _opp_score >= 100:
                            _opp_rel_mod = -1
                    if _opp_openness == "shameless":
                        _opp_rel_mod -= 2
                    elif _opp_openness == "bold":
                        _opp_rel_mod -= 1
                    elif _opp_openness == "prude" and _opp_cat == "flirty":
                        if _opp_comfort == "guarded":
                            _opp_rel_mod += 2
                        elif _opp_comfort == "warming_up":
                            _opp_rel_mod += 1
                elif _opp_cat == "deep" and _opp_score >= 120:
                    _opp_rel_mod = -1
                _opp_veil_mod = 0
                if _opp_topic_id:
                    from mechanics.characters.rosters.anomalous_npc_tags import (
                        TAG_CIVILIAN as _TAG_CIV_OPP,
                        classify_anomalous_npc_tag as _cls_anom_opp,
                    )
                    from mechanics.characters.traits import resolve_topic_id as _res_topic_opp

                    _opp_eff_priv = str(_effective_dialogue_privacy or "public").strip().lower()
                    if _res_topic_opp(_opp_topic_id) == "anomalies_occult" and _opp_eff_priv == "public":
                        _opp_room_npcs = (
                            (session.get("npcs_present") or session.get("current_npcs") or ())
                            if isinstance(session, dict)
                            else ()
                        )
                        _opp_tgt_low = _opp_target_name.lower()
                        _opp_has_civ_bystander = any(
                            isinstance(_rn_v, dict)
                            and str(_rn_v.get("name") or "").strip().lower() not in ("", _opp_tgt_low)
                            and _cls_anom_opp(_rn_v, session_id=0, scen_key=_opp_scen, read_only=True) == _TAG_CIV_OPP
                            for _rn_v in _opp_room_npcs
                        )
                        if _opp_has_civ_bystander:
                            _opp_veil_mod = 2
                _opp_bp_dc_red = 0
                try:
                    from mechanics.attributes import evaluate_attribute_passives as _eval_opp_ap
                    from mechanics.combat.attributes import compute_effective_special_modifiers as _comp_opp_sm

                    _opp_eq_list = [
                        i for i in (inventory or ())
                        if isinstance(i, Mapping) and bool(i.get("equipped") or i.get("is_equipped"))
                    ]
                    _opp_sm = _comp_opp_sm(char if isinstance(char, Mapping) else {}, _opp_eq_list)
                    _opp_eff_st = _opp_sm.get("effective") or {}
                    _opp_base_st = (
                        char.get("_base_stats")
                        if isinstance(char, Mapping) and isinstance(char.get("_base_stats"), Mapping)
                        else (_opp_sm.get("base") or {})
                    )
                    _opp_nc_mods = _eval_opp_ap(
                        _opp_eff_st,
                        _opp_base_st,
                        actor_role="player",
                        is_non_combat=True,
                    ).get("non_combat_mods") or {}
                    if _opp_cat == "clear_the_air":
                        _opp_cha_no_cons = max(
                            1,
                            int(_opp_eff_st.get("CHA", 1) or 1)
                            - int((_opp_sm.get("status_deltas") or {}).get("CHA", 0) or 0),
                        )
                        _opp_cta_nc = _eval_opp_ap(
                            {**_opp_eff_st, "CHA": _opp_cha_no_cons},
                            _opp_base_st,
                            actor_role="player",
                            is_non_combat=True,
                        ).get("non_combat_mods") or {}
                        _opp_bp_dc_red += int(_opp_cta_nc.get("clear_the_air_dc_reduction", 0) or 0)
                    _lead_blob = f"{_opp_cat} {_opp_topic_id}".lower()
                    if any(tok in _lead_blob for tok in ("leader", "club", "council", "command")):
                        _opp_bp_dc_red += int(_opp_nc_mods.get("leadership_dc_reduction", 0) or 0)
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    _opp_bp_dc_red = 0
                _opp_raw_mod = (
                    _cs_trait_cat_dc
                    + _cs_priv_cat_dc
                    + _opp_rel_mod
                    + _opp_veil_mod
                    + _opp_mood_dc_mod
                    + int(_opp_cons["dc_mod"])
                    + _opp_vibe_lev
                    - _opp_bp_dc_red
                    + (2 if chosen.get("_topic_locked_attempt") else 0)
                )
                _opp_applied = _compute_opp_tgt(
                    _opp_cat,
                    _opp_intr.get("stats") or {},
                    approach_stat=stat,
                    raw_social_mod=_opp_raw_mod,
                    is_warm_flirt=_opp_is_warm_flirt,
                )
                req_val = max(1, min(15, int(_opp_applied["effective_target"]) + _romantic_body_pref_dc_mod))
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _opp_err:
                log.debug("Opposed social target evaluation skipped: %s", _opp_err)

    _domain_stat_bonus = 0
    _combined_dc_mod = 0
    _fog_cordon_active = False
    _shared_fest_dc_ctx: Dict[str, Any] | None = None
    _is_milestone_dc_exempt = bool(
        chosen.get("_opposed_dc_exempt")
        or _chosen_intent_pre in ("romantic_confession", "party_recruit")
        or str(chosen.get("intent") or "").strip().lower() in ("romantic_confession", "party_recruit")
    )
    if (
        isinstance(session, dict)
        and session.get("id")
        and stat not in ("NONE", "FREE", "ITEM")
        and req_val > 0
        and not _is_milestone_dc_exempt
    ):
        try:
            from mechanics.world.events.modifiers import (
                compute_event_dc_modifier,
                compute_rumor_defensive_dc,
            )
            _we_snap_dc = session.get("_world_events_snapshot")
            _event_dc_mod = int(
                compute_event_dc_modifier(
                    _we_snap_dc,
                    stat=stat,
                    location_node_id=str(session.get("current_node_id") or ""),
                    is_stealth=is_stealth_req,
                )
            )
            _fest_dc_mod = 0
            try:
                _pre_fest_ctx = _pre_bundle.get("festival_dc_ctx")
                if isinstance(_pre_fest_ctx, dict) and _pre_fest_ctx:
                    _shared_fest_dc_ctx = _pre_fest_ctx
                else:
                    from mechanics.system.calendar_context import resolve_session_festival_context

                    def _load_fest_dc_ctx() -> Dict[str, Any]:
                        with db.ReadUnitOfWork():
                            _strip_fest_nsfw = bool(
                                session.get("_has_child_romance_block")
                                or child_romance_blocked
                                or is_child_player_profile(session, char)
                            )
                            return resolve_session_festival_context(
                                int(session["id"]),
                                session,
                                nodes=preloaded_world_nodes,
                                strip_nsfw=_strip_fest_nsfw,
                                include_birthdays=False,
                            )

                    _shared_fest_dc_ctx = await adb(_load_fest_dc_ctx)
                if not _shared_fest_dc_ctx["is_temporal_stasis"]:
                    _dc_map = (_shared_fest_dc_ctx["festival_bundle"] or {}).get("dc_modifiers") or {}
                    if isinstance(_dc_map, dict):
                        _stat_key = str(stat or "").strip().upper()
                        _fest_dc_mod += int(_dc_map.get(_stat_key) or 0)
                        if is_stealth_req and "STEALTH" in _dc_map and _stat_key != "STEALTH":
                            _fest_dc_mod += int(_dc_map.get("STEALTH") or 0)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _fest_dc_err:
                log.debug("Calendar festival DC modifier skipped: %s", _fest_dc_err)

            _combined_dc_mod = max(-4, min(4, _event_dc_mod + _fest_dc_mod))
            req_val = max(1, req_val + _combined_dc_mod)
            try:
                from mechanics.world.events.modifiers import is_fog_cordon_active_at

                _fog_cordon_active = bool(
                    is_fog_cordon_active_at(_we_snap_dc, str(session.get("current_node_id") or ""))
                )
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                _fog_cordon_active = False
            if stat == "CHA" and target_candidates:
                req_val += compute_rumor_defensive_dc(_we_snap_dc, target=target_candidates)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as _we_dc_err:
            log.debug("World event DC modifier skipped: %s", _we_dc_err)
        try:
            from mechanics.magic.pacts import compute_pact_field_dc_modifier, is_entity_contracts_scenario
            if (
                not bool(session.get("nearby_enemies"))
                and is_entity_contracts_scenario(session.get("scenario", ""))
                and user_id
            ):
                _pacts_dc = list(char.get("active_pacts") or [])
                if not _pacts_dc:
                    _pacts_dc = await adb(db.get_player_active_pacts, int(session["id"]), int(user_id))
                if _pacts_dc:
                    req_val += compute_pact_field_dc_modifier(
                        _pacts_dc,
                        stat,
                        action_category=act_cat,
                        label_text=label_text,
                        scenario_or_key=session.get("scenario"),
                        session=session,
                    )
        except Exception as _pact_dc_err:
            log.debug("Pact field DC modifier skipped: %s", _pact_dc_err)
        try:
            from content import scenario_data as _ts_dom_sd
            if _ts_dom_sd.is_anomalous_incursions_scenario(session.get("scenario", "")):
                from mechanics.world.anomalies.sites import compute_domain_skill_check_modifiers
                _dom_chk = await adb(
                    compute_domain_skill_check_modifiers,
                    int(session["id"]),
                    session,
                    int(user_id or 0),
                    char,
                    stat,
                    inventory,
                )
                req_val += int(_dom_chk.get("dc_penalty") or 0)
                _domain_dc_penalty = int(_dom_chk.get("dc_penalty") or 0)
                _domain_stat_bonus = int(_dom_chk.get("stat_bonus") or 0)
        except Exception as _dom_dc_err:
            log.debug("Anomalous domain DC modifier skipped: %s", _dom_dc_err)

    if isinstance(chosen, dict) and (chosen.get("intent") == "break_the_news" or chosen.get("_is_break_the_news")):
        try:
            from mechanics.world.events.social_hooks import record_break_the_news_gossip
            _btn_npc = str(explicit_target or (target_candidates[0] if target_candidates else "")).strip()
            if _btn_npc and isinstance(session, dict) and session.get("id"):
                await adb(
                    record_break_the_news_gossip,
                    int(session["id"]),
                    int(session.get("current_day") or 1),
                    _btn_npc,
                    str(chosen.get("event_key") or ""),
                )
        except Exception as _btn_err:
            log.debug("record_break_the_news_gossip skipped: %s", _btn_err)

    _etiquette_eval: dict | None = None
    if isinstance(session, dict) and not session.get("nearby_enemies"):
        _etq_target = str(
            (target_candidates[0] if target_candidates else "")
            or sess_dp
            or session.get("dialogue_partner")
            or ""
        ).strip()
        if not _etq_target:
            _lbl_e_low = label_text.lower()
            for _cn in (session.get("current_npcs") or []):
                _cn_nm = str(_cn.get("name") if isinstance(_cn, dict) else _cn or "").strip()
                if _cn_nm and len(_cn_nm) >= 3 and _cn_nm.lower() in _lbl_e_low:
                    _etq_target = _cn_nm
                    break
        if _etq_target:
            try:
                from mechanics.social.factions.hierarchy import (
                    classify_player_etiquette_intent as _ts_classify_etq,
                    resolve_deference_protocol as _ts_resolve_proto,
                )

                def _resolve_etiquette_bundle() -> dict | None:
                    _factions_e: list = list(preloaded_factions) if preloaded_factions is not None else []
                    _lore_ppl_e: list = []
                    _contact_e: dict | None = None
                    _ties_e: list = []
                    _sid_e = int(session.get("id") or 0)
                    _etq_low = _etq_target.strip().lower()
                    _etq_slug = _etq_low.replace(" ", "_")
                    if _sid_e:
                        with db.ReadUnitOfWork():
                            if preloaded_factions is None:
                                _factions_e = db.get_factions(_sid_e) or []
                            _lore_ppl_e = (db.get_lorebook(_sid_e).get("person") or [])
                            _cid_e = int((char or {}).get("id") or 0)
                            if _etq_low in fetched_contacts_by_low:
                                _contact_e = fetched_contacts_by_low[_etq_low]
                            elif _etq_slug in fetched_contacts_by_low:
                                _contact_e = fetched_contacts_by_low[_etq_slug]
                            else:
                                _contact_e = db.get_contact(_sid_e, _etq_target, _cid_e) or db.get_contact(
                                    _sid_e, _etq_slug, _cid_e
                                )
                            try:
                                from mechanics.social.relationships import relationship_graph as _rg_e
                                _ties_e = _rg_e.get_ties(_sid_e, _etq_slug) or []
                            except Exception:
                                _ties_e = []
                    _stage_e = session.get("pre_turn_stage_npcs") or session.get("current_npcs") or []
                    _st_ent = next(
                        (n for n in _stage_e if isinstance(n, dict) and str(n.get("name", "")).strip().lower() == _etq_target.lower()),
                        {},
                    )
                    _lr_ent = next(
                        (l for l in _lore_ppl_e if isinstance(l, dict) and str(l.get("name", "")).strip().lower() == _etq_target.lower()),
                        {},
                    )
                    _tgt_ent = dict(_lr_ent)
                    _tgt_ent.update(_st_ent)
                    if not _tgt_ent.get("name"):
                        _tgt_ent["name"] = _etq_target
                    if isinstance(_contact_e, dict):
                        for _ck_e in ("relationship_score", "track", "gender", "unlocked_traits"):
                            if _contact_e.get(_ck_e) is not None and not _tgt_ent.get(_ck_e):
                                _tgt_ent[_ck_e] = _contact_e[_ck_e]
                    _bystanders_e = [
                        n for n in _stage_e
                        if isinstance(n, dict) and n.get("name") and str(n.get("name")).strip().lower() != _etq_target.lower()
                    ]
                    _proto_e = _ts_resolve_proto(
                        char,
                        _tgt_ent,
                        session=session,
                        factions=_factions_e,
                        relationship=_contact_e or _tgt_ent,
                        social_ties=_ties_e,
                        bystanders=_bystanders_e,
                        location=str(session.get("current_location") or ""),
                        is_private=not bool(_bystanders_e),
                        language=str(session.get("narration_language") or session.get("language") or "en"),
                        narrative_style=str(session.get("narrative_style") or ""),
                        is_speaker_player=True,
                        is_target_player=False,
                    )
                    return _ts_classify_etq(
                        label_text,
                        _proto_e,
                        language=str(session.get("narration_language") or session.get("language") or "en"),
                    )

                _etiquette_eval = await adb(_resolve_etiquette_bundle)
                if isinstance(_etiquette_eval, dict) and stat not in ("NONE", "FREE", "ITEM") and req_val > 0:
                    _req_before_etq = req_val
                    _etq_mod = int(_etiquette_eval.get("dc_mod") or 0)
                    if _etq_mod < 0 and stat == "CHA":
                        req_val = max(1, req_val + _etq_mod)
                    elif _etq_mod > 0:
                        req_val = min(15, max(1, req_val + _etq_mod))
                    _etq_dc_delta = req_val - _req_before_etq
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _etq_err:
                log.debug("Pre-roll etiquette evaluation skipped: %s", _etq_err)

    if stat not in ("NONE", "FREE", "ITEM") and req_val > 0:
        req_val = max(1, req_val)

    # ── Urgent Schedule Departure Hurry & Stage 2 Custom Auto-Fail ───────
    stage2_custom_auto_fail = False
    _req_before_urg = req_val
    if target_candidates and isinstance(session, dict):
        from mechanics.social.conversation.conversation_choices import get_npc_departure_states, is_convince_stay_action
        from mechanics.narrative.scene.intent import is_conversational_exit
        dep_states = get_npc_departure_states(session)
        if dep_states:
            for dp_name in target_candidates:
                if not dp_name:
                    continue
                dp_st = dep_states.get(re.sub(r"\s+", " ", str(dp_name).strip().lower()))
                if not dp_st:
                    continue
                stg = str(dp_st.get("stage") or "")
                if stg == "stage_2_ultimatum" and is_custom and not _free_bid:
                    stage2_custom_auto_fail = True
                    if stat in ("NONE", "FREE", ""):
                        stat = "CHA"
                    req_val = max(12, req_val)
                    break
                elif stg == "stage_1_warning" and is_custom and not _free_bid and not is_conversational_exit(label_text):
                    if is_convince_stay_action(label_text):
                        stat = "CHA"
                        req_val = max(6, req_val or 9)
                    elif stat in ("NONE", "FREE", "") or req_val <= 0:
                        stat = "CHA"
                        req_val = 9
                    elif stat != "ITEM":
                        req_val = min(15, max(7, req_val + 3))
                    break

    _urg_dc_delta = req_val - _req_before_urg

    # ── Roll Skill Check ─────────────────────────────────────────────────
    stat_col = db.STAT_COLUMN.get(stat, "str_" if not is_custom else "agi_")
    hit_chance = chosen.get("hit_chance")
    _defer_combat_attack_roll = False
    _has_active_combat_enemies = bool(
        isinstance(session, dict)
        and any(isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0 for e in (session.get("nearby_enemies") or []))
    )
    _is_combat_spell_action = bool(
        _has_active_combat_enemies
        and not stage2_custom_auto_fail
        and (
            bool(chosen.get("spell_id"))
            or str(act_cat or "").strip().lower() == "magic"
            or str(chosen.get("choice_type") or "").strip().upper() in ("MAGIC_SPELL", "MAGIC_ATTACK")
        )
    )
    _bd_has_check = False
    _bd_stat = stat
    _bd_base_stat = _safe_int(char.get(stat_col, 5), 5)
    _bd_effective_stat = _bd_base_stat
    _bd_bonuses: List[Dict[str, Any]] = []
    _bd_dc_modifiers: List[Dict[str, Any]] = []
    _bd_luck = _safe_int(char.get("luk", 3), 3)
    _bd_is_hit_chance = False
    _bd_is_stealth = False
    _bd_crit_succ = 0.0
    _bd_crit_fail = 0.0
    _bd_pyrrhic_pct = 0.0
    _bd_pyrrhic_span = 0.0
    _bd_edge_hint: Optional[str] = None
    from mechanics.combat import is_in_combat as _ts_is_in_combat
    _in_combat_chk = bool(isinstance(session, dict) and _ts_is_in_combat(session))
    _early_nested_chk = raw_pick.get("action") if isinstance(raw_pick.get("action"), dict) else {}
    _early_intent_chk = str(
        req_intent
        or chosen.get("intent")
        or (classification.get("intent") if is_custom else "")
        or ""
    ).strip().lower()
    _early_sub_chk = str(
        raw_pick.get("sub_intent")
        or _early_nested_chk.get("sub_intent")
        or chosen.get("sub_intent")
        or (classification.get("sub_intent") if is_custom else "")
        or ""
    ).strip().lower()
    _early_topic_chk = str(chosen.get("topic_id") or raw_pick.get("topic_id") or "").strip()
    if _early_topic_chk.startswith("utility:hush_secret:"):
        _early_sub_chk = "hush_secret"
    _early_cat_chk = str(act_cat or "").strip().lower()
    _BINARY_SPECIALIZED_INTENTS = frozenset({
        "pickpocket",
        "gamble",
        "anomalous_site_action",
        "party_recruit",
        "hush_secret",
    })
    _COMBAT_BINARY_INTENTS = frozenset({
        "combat_attack",
        "combat_magic",
        "combat_tactic",
        "combat_flee",
        "combat_spell",
        "attack",
    })
    _is_specialized_binary_chk = bool(
        _early_intent_chk in _BINARY_SPECIALIZED_INTENTS
        or _early_sub_chk in _BINARY_SPECIALIZED_INTENTS
        or _early_cat_chk in _BINARY_SPECIALIZED_INTENTS
        or bool(chosen.get("site_action"))
    )
    _is_combat_intent_chk = bool(
        _early_intent_chk in _COMBAT_BINARY_INTENTS
        or _early_sub_chk in _COMBAT_BINARY_INTENTS
        or _early_cat_chk in _COMBAT_BINARY_INTENTS
    )
    _flow_chk = _phys_bid_ctx.get("intimacy_flow") if isinstance(_phys_bid_ctx.get("intimacy_flow"), dict) else {}
    _exc_chk = _phys_bid_ctx.get("excitement") if isinstance(_phys_bid_ctx.get("excitement"), dict) else {}
    _flow_stage_chk = str(_flow_chk.get("stage") or _exc_chk.get("stage") or "").strip().upper()
    from mechanics.characters.physical_state import is_erotic_intimate_contact as _chk_erotic_ic
    _in_active_intimacy_chk = bool(
        _accept_active_bid
        or _flow_stage_chk in ("S3", "S4", "S5")
        or bool(_exc_chk.get("active"))
        or (
            _flow_stage_chk not in ("S0", "S1", "S2")
            and _chk_erotic_ic(str(_phys_bid_ctx.get("intimate_contact") or ""))
        )
    )
    _lbl_chk_low = label_text.lower()
    _is_erotic_attempt_chk = bool(
        _early_sub_chk in _EROTIC_S3_PLUS_SUBS
        or _early_sub_chk in ("undress_partner", "undress_self")
        or _early_intent_chk == "intimate_act"
        or _early_cat_chk == "intimate_act"
        or any(
            k in _lbl_chk_low
            for k in (
                "undress", "strip", "naked", "nude", "oral", "intercourse",
                "penetrat", "fuck", "fondle", "grope", "squeeze breast",
                "squeeze ass", "finger",
            )
        )
    )
    _sat_map_chk = _exc_chk.get("partner_satisfaction") if isinstance(_exc_chk.get("partner_satisfaction"), dict) else {}
    _exc_actors_chk = _exc_chk.get("actors") if isinstance(_exc_chk.get("actors"), dict) else {}
    _has_unsat_partner_chk = any(
        str(v or "").strip().lower() == "not_satisfied"
        for v in _sat_map_chk.values()
    ) or any(
        isinstance(av, dict) and str(av.get("satisfaction_state") or "").strip().lower() == "not_satisfied"
        for av in _exc_actors_chk.values()
    )
    _is_aftercare_attempt_chk = bool(
        _early_sub_chk == "aftercare"
        or any(
            kw in _lbl_chk_low
            for kw in ("aftercare", "pull out and cuddle", "stop and hold", "ease back and cuddle", "wrap up and cuddle", "cuddle instead")
        )
    )
    _HARD_INTIMACY_SUBS = frozenset({
        "confess_feelings",
        "propose_romance",
        "ask_consent",
        "force_consume",
        "covert_dose",
        "confession",
    })
    _is_hard_intimacy_gate_chk = bool(
        (_flow_stage_chk in ("", "S0", "S1", "S2") and not _in_active_intimacy_chk and _is_erotic_attempt_chk)
        or (_is_aftercare_attempt_chk and _has_unsat_partner_chk)
        or _early_sub_chk in _HARD_INTIMACY_SUBS
        or _early_intent_chk == "romantic_confession"
        or _early_cat_chk == "romantic_confession"
    )
    _allow_pyrrhic_chk = bool(
        not _in_combat_chk
        and hit_chance is None
        and not _is_combat_spell_action
        and not _is_combat_intent_chk
        and not child_romance_blocked
        and not _is_specialized_binary_chk
        and not _is_hard_intimacy_gate_chk
    )
    if stage2_custom_auto_fail:
        res = skill_check.CheckResult(
            chance=0, roll=100.0, tier="fail", tier_label="Failed", succeeded=False, requirement=req_val
        )
        rate = 0
        _bd_has_check = True
        _bd_stat = stat
        _bd_base_stat = _safe_int(char.get(stat_col, 5), 5)
        _bd_effective_stat = _bd_base_stat
    elif stat == "ITEM":
        res = skill_check.CheckResult(
            chance=100, roll=100.0, tier="success", tier_label="Item Used", succeeded=True, requirement=req_val
        )
        rate = 100
        _bd_has_check = False
    elif _is_combat_spell_action:
        _defer_combat_attack_roll = True
        rate = int(hit_chance) if hit_chance is not None else 0
        res = None
        _bd_has_check = False
    elif hit_chance is not None:
        rate = int(hit_chance)
        roll = round(random.uniform(0, 100), 1)
        if check_mode == "always_crit_success":
            tier, succeeded = "crit_success", True
            _bd_crit_succ, _bd_crit_fail = 100.0, 0.0
        elif check_mode == "always_success":
            tier, succeeded = "success", True
            _bd_crit_succ, _bd_crit_fail = 0.0, 0.0
        elif check_mode == "always_fail":
            tier, succeeded = "fail", False
            _bd_crit_succ, _bd_crit_fail = 0.0, 0.0
        elif check_mode == "always_crit_fail":
            tier, succeeded = "crit_fail", False
            _bd_crit_succ, _bd_crit_fail = 0.0, 100.0
        else:
            succeeded = roll <= rate
            crit_s_thresh = max(1, rate // 5)
            _bd_crit_succ = float(crit_s_thresh)
            _bd_crit_fail = max(0.0, 100.0 - max(95.0, float(rate)))
            if succeeded and roll <= crit_s_thresh:
                tier = "crit_success"
            elif succeeded:
                tier = "success"
            elif roll >= 95:
                tier = "crit_fail"
            else:
                tier = "fail"
        res = skill_check.CheckResult(
            chance=rate,
            roll=roll,
            tier=tier,
            tier_label=tier.replace("_", " ").title(),
            succeeded=succeeded,
            requirement=req_val,
        )
        _bd_has_check = True
        _bd_is_hit_chance = True
        _bd_effective_stat = _bd_base_stat
    elif stat in ("NONE", "FREE") or req_val <= 0:
        res = skill_check.CheckResult(
            chance=100, roll=100.0, tier="success", tier_label="Success", succeeded=True, requirement=req_val
        )
        rate = 100
        _bd_has_check = False
    else:
        _sc_stat_bonus = 0
        _seasonal_stat_bonus = 0
        _seasonal_exposure_penalty = 0
        _seasonal_fest_cha_bonus = 0
        _seasonal_ranged_per_delta = 0
        _env_cap_adjust = 0
        _gear_stat_bonus = 0
        _status_stat_bonus = 0
        _gear_luk_bonus = 0
        _status_luk_bonus = 0
        _sc_bonuses_chk: Dict[str, Any] = {}
        _chk_equipped_items: List[Dict[str, Any]] = [
            i for i in (inventory or ()) if isinstance(i, dict) and bool(i.get("equipped"))
        ]
        if isinstance(session, dict) and session.get("id"):
            try:
                from mechanics.magic.spells.spirit_court_perks import get_spirit_court_stat_bonuses
                if preloaded_factions is not None:
                    _sc_bonuses_chk = dict(get_spirit_court_stat_bonuses(int(session["id"]), preloaded_factions=preloaded_factions) or {})
                else:
                    _sc_bonuses_chk = dict(await adb(get_spirit_court_stat_bonuses, int(session["id"])) or {})
                _sc_stat_bonus = int(_sc_bonuses_chk.get(stat, 0) or 0)
            except Exception:
                _sc_bonuses_chk = {}
                _sc_stat_bonus = 0
            try:
                from mechanics.system.calendar_context import (
                    resolve_session_festival_context,
                    resolve_session_seasonal_mechanics_context,
                )

                def _load_seasonal_check_state() -> Dict[str, Any]:
                    _sess_chk_view = dict(session)
                    _pre_cfg = _pre_bundle.get("settings") if isinstance(_pre_bundle, dict) else None
                    if (
                        isinstance(_pre_cfg, dict)
                        and _pre_cfg.get("seasonal_mechanics_intensity")
                        and not _sess_chk_view.get("seasonal_mechanics_intensity")
                    ):
                        _sess_chk_view["seasonal_mechanics_intensity"] = _pre_cfg["seasonal_mechanics_intensity"]
                    _phys_pre = (
                        session.get("physical_state")
                        if ("physical_state" in session and isinstance(session.get("physical_state"), dict))
                        else None
                    )
                    _chk_scen = str(_sess_chk_view.get("scenario") or "")
                    _has_child_block = bool(
                        _sess_chk_view.get("_has_child_romance_block")
                        or child_romance_blocked
                        or is_child_player_profile(_sess_chk_view, char)
                    )
                    _chk_kwargs: Dict[str, Any] = {
                        "user_id": user_id,
                        "actor_char": char,
                        "inventory_items": inventory,
                        "physical_state": _phys_pre,
                        "nodes": preloaded_world_nodes,
                        "festival_ctx": _shared_fest_dc_ctx,
                    }
                    with db.ReadUnitOfWork():
                        if preloaded_inventory is not None and inventory is preloaded_inventory:
                            _eq_chk_list = [
                                i for i in inventory if isinstance(i, dict) and bool(i.get("equipped"))
                            ]
                        else:
                            _eq_chk_dict = db.get_equipment(user_id, char=char, session_id=int(session["id"])) or {}
                            _eq_chk_list = [v for v in _eq_chk_dict.values() if isinstance(v, dict)]
                        _chk_kwargs["equipped_items"] = _eq_chk_list
                        if _shared_fest_dc_ctx is not None:
                            _chk_kwargs["present_npcs"] = ()
                            _chk_kwargs["contacts"] = ()
                        elif _has_child_block or not scenario_data.is_nsfw_scenario(_chk_scen):
                            _chk_kwargs["festival_ctx"] = resolve_session_festival_context(
                                int(session["id"]),
                                _sess_chk_view,
                                nodes=preloaded_world_nodes,
                                strip_nsfw=_has_child_block,
                                include_birthdays=False,
                            )
                            _chk_kwargs["present_npcs"] = ()
                            _chk_kwargs["contacts"] = ()
                        _ctx_res = resolve_session_seasonal_mechanics_context(
                            int(session["id"]),
                            _sess_chk_view,
                            **_chk_kwargs,
                        )
                        _ctx_res["_equipped_items"] = _eq_chk_list
                        return _ctx_res

                _seasonal_chk_ctx = await adb(_load_seasonal_check_state)
                if isinstance(_seasonal_chk_ctx.get("_equipped_items"), list):
                    _chk_equipped_items = _seasonal_chk_ctx["_equipped_items"]
                _p_comf_chk = _seasonal_chk_ctx.get("player_comfort") or {}
                _seasonal_exposure_penalty = int((_p_comf_chk.get("check_modifiers") or {}).get(stat, 0) or 0)
                _seasonal_fest_cha_bonus = 0
                if stat == "PER" and (
                    session.get("nearby_enemies")
                    or (isinstance(chosen, dict) and str(chosen.get("attack_type") or "").lower() == "ranged")
                ):
                    _cmods_chk = _seasonal_chk_ctx.get("combat_modifiers") or {}
                    _chk_arch = str(_seasonal_chk_ctx.get("weather_archetype") or "").strip().lower()
                    if _cmods_chk.get("is_active") and not (_fog_cordon_active and _chk_arch == "fog"):
                        _seasonal_ranged_per_delta = int(_cmods_chk.get("ranged_per_delta") or 0)
                _seasonal_stat_bonus = _seasonal_exposure_penalty + _seasonal_fest_cha_bonus + _seasonal_ranged_per_delta
                # Cross-engine cap: net environmental swing (stat bonus vs. event/festival DC) stays within [-4, +4].
                _env_net = _seasonal_stat_bonus - int(_combined_dc_mod or 0)
                _env_net_capped = max(-4, min(4, _env_net))
                if _env_net_capped != _env_net:
                    _env_cap_adjust = _env_net_capped - _env_net
                    _seasonal_stat_bonus += _env_cap_adjust
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                _seasonal_stat_bonus = 0
                _env_cap_adjust = 0
        from mechanics.attributes import evaluate_attribute_passives, evaluate_choice_odds

        _spec_mods_chk: Dict[str, Any] = {}
        try:
            from mechanics.combat.attributes import compute_effective_special_modifiers

            _spec_mods_chk = compute_effective_special_modifiers(char, _chk_equipped_items)
            _gear_stat_bonus = int((_spec_mods_chk.get("gear_deltas") or {}).get(stat, 0) or 0)
            _status_stat_bonus = int((_spec_mods_chk.get("status_deltas") or {}).get(stat, 0) or 0)
            _gear_luk_bonus = int((_spec_mods_chk.get("gear_deltas") or {}).get("LUK", 0) or 0)
            _status_luk_bonus = int((_spec_mods_chk.get("status_deltas") or {}).get("LUK", 0) or 0)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _spec_mods_chk = {}
            _gear_stat_bonus = 0
            _status_stat_bonus = 0
            _gear_luk_bonus = 0
            _status_luk_bonus = 0

        _base_attr_chk = dict(_spec_mods_chk.get("base") or {})
        _eff_attr_chk = dict(_spec_mods_chk.get("effective") or {})
        for _sc_k, _sc_v in (_sc_bonuses_chk or {}).items():
            _sc_ku = str(_sc_k or "").strip().upper()
            if _sc_ku in _eff_attr_chk:
                _eff_attr_chk[_sc_ku] = max(1, int(_eff_attr_chk[_sc_ku]) + int(_sc_v or 0))
        if stat in _eff_attr_chk:
            _eff_attr_chk[stat] = max(
                1,
                int(_base_attr_chk.get(stat, _safe_int(char.get(stat_col, 5), 5)))
                + _domain_stat_bonus
                + _sc_stat_bonus
                + _seasonal_stat_bonus
                + _gear_stat_bonus
                + _status_stat_bonus,
            )

        _scen_chk_attr = (
            (session.get("scenario") if isinstance(session, dict) else None)
            or char.get("scenario")
            or "fantasy"
        )
        _attr_passives_chk = evaluate_attribute_passives(
            _eff_attr_chk,
            _base_attr_chk,
            actor_role="player",
            is_non_combat=scenario_data.is_non_combat_scenario(_scen_chk_attr),
        )
        _check_edges_chk = dict(_attr_passives_chk.get("check_edges") or {})
        _nc_mods_chk = _attr_passives_chk.get("non_combat_mods") or {}
        _raw_sf_cap_chk = int(_nc_mods_chk.get("study_fatigue_penalty_cap", -10))
        _sf_pen_cap_chk: Optional[int] = _raw_sf_cap_chk if _raw_sf_cap_chk > -10 else None

        _edge_src_choice = chosen if isinstance(chosen, dict) else {}
        _edge_extra_chk = resolve_choice_check_edge(
            _edge_src_choice,
            stat,
            _check_edges_chk,
            extra_category=str(act_cat or ""),
        )

        _raw_luk_base = int(char.get("luk", 1) if char.get("luk") is not None else 1)
        luk_val = max(
            1,
            int(
                (_eff_attr_chk or {}).get(
                    "LUK",
                    _raw_luk_base + _gear_luk_bonus + _status_luk_bonus,
                )
                or 1
            ),
        )
        _zero_cf_50_chk = bool(_nc_mods_chk.get("zero_crit_fail_at_50_pct_odds"))
        _cf_soften_chk = (
            float(_nc_mods_chk.get("non_combat_crit_fail_soften", 0.0) or 0.0)
            if not (isinstance(session, dict) and session.get("nearby_enemies"))
            else 0.0
        )
        _actor_statuses = char.get("status_effects") or []
        if "is_over_capacity" in char and char["is_over_capacity"] is not None:
            _is_over_cap_chk = bool(char["is_over_capacity"])
        elif user_id:
            _is_over_cap_chk = await adb(
                db.is_over_capacity_fast,
                int(user_id),
                inventory,
                char=char,
                session_id=int(session["id"]) if isinstance(session, dict) and session.get("id") else None,
            )
        else:
            _is_over_cap_chk = False
        _status_check_bonus_pct = skill_check.get_status_check_bonus_pct(
            _actor_statuses,
            stat,
            equipped_items=_chk_equipped_items,
            end_study_fatigue_cap=_sf_pen_cap_chk,
            is_over_capacity=_is_over_cap_chk,
        )
        if _gear_stat_bonus != 0:
            _bd_bonuses.append({"source": "equipment", "delta": int(_gear_stat_bonus)})
        if _status_stat_bonus != 0:
            _bd_bonuses.append({"source": "status_effect", "delta": int(_status_stat_bonus)})
        if _domain_stat_bonus != 0:
            _bd_bonuses.append({"source": "domain", "delta": int(_domain_stat_bonus)})
        if _sc_stat_bonus != 0:
            _bd_bonuses.append({"source": "spirit_court", "delta": int(_sc_stat_bonus)})
        if _seasonal_exposure_penalty != 0:
            _bd_bonuses.append({"source": "weather_exposure", "delta": int(_seasonal_exposure_penalty)})
        if _seasonal_ranged_per_delta != 0:
            _bd_bonuses.append({"source": "weather_visibility", "delta": int(_seasonal_ranged_per_delta)})
        if _env_cap_adjust != 0:
            _bd_bonuses.append({"source": "environment_cap", "delta": int(_env_cap_adjust)})

        _odds_choice_chk = dict(_edge_src_choice)
        _odds_choice_chk["stat"] = stat
        _odds_choice_chk["requirement"] = req_val
        _odds_choice_chk.pop("hit_chance", None)
        _odds_res_chk = evaluate_choice_odds(
            char,
            _odds_choice_chk,
            effective_stats=_eff_attr_chk if _eff_attr_chk else None,
            bonus_entries=_bd_bonuses,
            status_bonus_pct=0 if check_mode in (
                "always_success",
                "always_crit_success",
                "always_fail",
                "always_crit_fail",
            ) else _status_check_bonus_pct,
            edge_extra=_edge_extra_chk,
            check_mode=check_mode,
            luck_override=luk_val,
            zero_crit_fail_at_50=_zero_cf_50_chk,
            allow_pyrrhic=_allow_pyrrhic_chk,
        )
        stat_val = int(_odds_res_chk["effective_stat"])
        rate = int(_odds_res_chk["chance"])
        res = skill_check.resolve_check(
            stat_val,
            req_val,
            luk_val,
            check_mode=check_mode,
            status_bonus_pct=_status_check_bonus_pct,
            zero_crit_fail_at_50=_zero_cf_50_chk,
            crit_fail_soften_chance=_cf_soften_chk,
            allow_pyrrhic=_allow_pyrrhic_chk,
        )
        _bd_has_check = True
        _bd_stat = str(_odds_res_chk["stat"])
        _bd_base_stat = int(_odds_res_chk["base_stat"])
        _bd_effective_stat = stat_val
        _bd_luck = _safe_int(luk_val, 3)
        _bd_bonuses = list(_odds_res_chk["bonuses"])
        _bands_chk = skill_check.compute_effective_outcome_bands(
            int(getattr(res, "chance", rate) or rate),
            _bd_luck,
            check_mode=check_mode,
            allow_pyrrhic=_allow_pyrrhic_chk,
            zero_crit_fail_at_50=_zero_cf_50_chk,
        )
        _bd_crit_succ = float(_bands_chk["crit_success_pct"])
        _bd_crit_fail = float(_bands_chk["crit_fail_pct"])
        _bd_pyrrhic_pct = float(_bands_chk["pyrrhic_pct"])
        _bd_pyrrhic_span = float(_bands_chk["pyrrhic_span"])
        _bd_edge_hint = _odds_res_chk.get("edge_hint")

    if _accept_active_bid and not _free_bid and res is not None:
        _bid_perf_tier = str(getattr(res, "tier", "success") or "success").strip().lower()
        if _bid_perf_tier in ("fail", "crit_fail"):
            _bid_perf_mult = 0.85
        elif _bid_perf_tier == "crit_success":
            _bid_perf_mult = 1.20
        else:
            _bid_perf_mult = 1.0
        if not bool(getattr(res, "succeeded", True)):
            res = skill_check.CheckResult(
                chance=int(getattr(res, "chance", rate) or rate),
                roll=float(getattr(res, "roll", 50.0) or 50.0),
                tier=_bid_perf_tier,
                tier_label=str(getattr(res, "tier_label", "Success") or "Success"),
                succeeded=True,
                requirement=int(getattr(res, "requirement", req_val) or 0),
            )

    # ── Intent & Category Normalization ──────────────────────────────────
    act_intent = req_intent or chosen.get("intent") or (classification.get("intent") if is_custom else None)
    act_target = req_target_npc or chosen.get("target_npc") or (classification.get("target_npc") if is_custom else None)
    _nested_pick = raw_pick.get("action") if isinstance(raw_pick.get("action"), dict) else {}
    if _untrusted_pick:
        # Untrusted clients may only steer prop metadata on custom turns validated against live room props
        _allow_raw_prop = bool(is_custom and _client_prop_validated)
        _raw_sub_cand = str(raw_pick.get("sub_intent") or _nested_pick.get("sub_intent") or "").strip().lower()
        if _allow_raw_prop and _raw_sub_cand == "hide" and _fp_is_anchor_act and req_prop_action_early == "hide":
            _raw_sub_intent = "hide"
        elif _allow_raw_prop and _raw_sub_cand == "step_out_cover" and _fp_is_step_out:
            _raw_sub_intent = "step_out_cover"
        else:
            _raw_sub_intent = ""
    else:
        _allow_raw_prop = not (is_custom and _rejected_custom_prop_meta)
        _raw_sub_intent = raw_pick.get("sub_intent") or _nested_pick.get("sub_intent") or ""
    act_sub_intent = (
        _raw_sub_intent
        or chosen.get("sub_intent")
        or (classification.get("sub_intent") if is_custom else "")
        or ""
    )
    act_topic_id = str(chosen.get("topic_id") or raw_pick.get("topic_id") or "").strip()
    act_scandal_partner_key = str(
        chosen.get("scandal_partner_key") or raw_pick.get("scandal_partner_key") or ""
    ).strip().lower()
    if act_topic_id.startswith("utility:hush_secret:"):
        act_sub_intent = "hush_secret"
        if not act_scandal_partner_key:
            act_scandal_partner_key = act_topic_id.split("utility:hush_secret:", 1)[1].strip().lower()
    act_prop_action = _coerce_prop_action(
        ((raw_pick.get("prop_action") or _nested_pick.get("prop_action")) if _allow_raw_prop else "")
        or chosen.get("prop_action")
        or (classification.get("prop_action") if is_custom else "")
        or ""
    )
    req_target_prop_slug = _coerce_target_prop_slug(
        ((req_prop_slug_early or raw_pick.get("target_prop_slug") or _nested_pick.get("target_prop_slug")) if _allow_raw_prop else "")
        or chosen.get("target_prop_slug")
        or (classification.get("target_prop_slug") if is_custom else "")
        or ""
    )
    act_ends_dialogue = bool(chosen.get("ends_dialogue") or (classification.get("ends_dialogue") if is_custom else False))

    intent_source = "choice_tag" if (not is_custom and chosen.get("intent")) else ("utility_llm" if is_custom else "fallback")
    if not act_cat or act_cat == "custom" or not act_intent:
        if not act_intent:
            logger.warning("[TurnService] Action missing structured intent; falling back to regex classifier for '%s'", label_text)
            intent_source = "regex_fallback"
        _t_cls_re = time.perf_counter()
        parsed_i = classify_action_intent(label_text)
        _prep_classify_ms += (time.perf_counter() - _t_cls_re) * 1000.0
        if not act_cat or act_cat == "custom":
            act_cat = classification.get("action_category") or parsed_i.category.value
        if not act_intent:
            act_intent = parsed_i.category.value
        if not act_target and parsed_i.target_entity:
            act_target = parsed_i.target_entity
        if not act_sub_intent and parsed_i.sub_target:
            act_sub_intent = parsed_i.sub_target

    if act_prop_action == "hide":
        is_stealth_req = True
        if not act_sub_intent:
            act_sub_intent = "hide"
        if act_intent == "general_action":
            act_intent = "stealth_covert"
            act_cat = "stealth"

    if act_intent == "dialogue_exit":
        act_ends_dialogue = True

    if not child_romance_blocked and _is_romantic_child_guard_trigger(act_intent, act_cat, act_sub_intent):
        _post_named = _named_scene_npcs_in_label()
        if act_target:
            _post_cands = [act_target]
            for _nm_p in _post_named:
                if _nm_p.strip().lower() != str(act_target).strip().lower():
                    _post_cands.append(_nm_p)
        elif _post_named:
            _post_cands = list(_post_named)
        else:
            _post_cands = target_candidates or _fallback_scene_npc_names()
        _scen_post = str(session.get("scenario") or "fantasy") if isinstance(session, dict) else "fantasy"
        _cid_post = int(char.get("id") or 0) if isinstance(char, dict) else 0
        _blocked_post = await _find_first_child_npc_target(
            session if isinstance(session, dict) else None,
            _post_cands,
            _cid_post,
            _scen_post,
        )
        if _blocked_post:
            child_romance_blocked = True
            child_blocked_npc = _blocked_post
    if child_romance_blocked:
        act_cat = "dialogue"
        act_intent = "general_action"
        act_sub_intent = ""
        stat = "NONE"
        req_val = 0
        rate = 0
        res = skill_check.CheckResult(
            chance=0, roll=100.0, tier="fail", tier_label="Blocked", succeeded=False, requirement=0
        )
        _bd_has_check = False
        deferred_dossier_discoveries.clear()

    resolved_intent = {
        "intent": act_intent,
        "sub_intent": act_sub_intent,
        "pref_ids": [str(x).strip() for x in (chosen.get("pref_ids") or chosen.get("choice_pref_ids") or []) if str(x or "").strip()],
        "scandal_partner_key": act_scandal_partner_key,
        "target_npc": act_target or "",
        "target_prop_slug": req_target_prop_slug,
        "prop_action": act_prop_action,
        "ends_dialogue": act_ends_dialogue,
        "source": intent_source,
    }

    # ── Stealth Stance & Covert Action Resolution ─────────────────────────
    from mechanics.stealth import (
        get_session_stealth_state,
        is_actor_hidden,
        toggle_stealth_stance,
        break_stealth,
        apply_stealth_decay_turn,
        resolve_distraction_action,
        resolve_stealth_action,
        resolve_scene_environment_context,
    )

    st_state = get_session_stealth_state(session)
    prev_stealth_state = json.loads(json.dumps(st_state, default=str)) if isinstance(st_state, dict) else {}
    in_combat_now = bool(isinstance(session, dict) and _ts_is_in_combat(session))
    is_covert_intent = bool(act_intent == "stealth_covert" or act_cat == "stealth")
    actor_hidden_before = is_actor_hidden(session, user_id)
    effective_stealth = bool(
        is_stealth_req
        or is_covert_intent
        or (actor_hidden_before and raw_pick.get("stance") != "normal")
    )

    lbl_low = label_text.lower()
    stealth_outcome = None

    if not in_combat_now and isinstance(session, dict):
        # Assemble party + active companions for accurate companion noise math
        stealth_party = [(dict(char), [])]
        for comp_list_key in ("party_npcs", "temporary_companions"):
            for comp in (session.get(comp_list_key) or []):
                if isinstance(comp, dict):
                    stealth_party.append((comp, []))
        actor_inventory: list | None = None
        if preloaded_inventory is not None:
            actor_inventory = list(preloaded_inventory)
        elif session.get("id"):
            try:
                _sp_sid = int(session["id"])

                def _load_stealth_party_bundle() -> tuple[list[dict[str, Any]], dict[int, list[dict[str, Any]]]]:
                    with db.ReadUnitOfWork():
                        p_chars = db.get_session_characters(_sp_sid) or []
                        inv_map = db.get_inventories_for_characters(p_chars) if p_chars else {}
                        return list(p_chars), inv_map

                party_chars, inv_by_cid = await adb(_load_stealth_party_bundle)
                for m_char in (party_chars or []):
                    if not isinstance(m_char, dict):
                        continue
                    m_cid = int(m_char["id"]) if m_char.get("id") is not None else -1
                    m_inv = inv_by_cid.get(m_cid, [])
                    if m_char.get("user_id") == user_id:
                        actor_inventory = m_inv
                    else:
                        stealth_party.append((dict(m_char), m_inv))
            except Exception:
                pass

        if actor_inventory is None:
            actor_inventory = list(preloaded_inventory) if preloaded_inventory is not None else await adb(db.get_inventory, user_id, char)
        req_target_prop_slug = _coerce_target_prop_slug(
            req_target_prop_slug
            or (raw_pick.get("target_prop_slug") if _allow_raw_prop else "")
            or chosen.get("target_prop_slug")
            or ""
        )
        env_ctx = resolve_scene_environment_context(session)
        curr_min_st = _safe_minute(session.get("current_minute"), 480) if isinstance(session, dict) else 480
        base_req = int(chosen.get("requirement", req_val) or req_val) if not is_custom else int(classification.get("requirement", req_val) or req_val)
        dc_mod_stealth = max(0, int(req_val) - base_req)

        is_distraction_action = bool(
            chosen.get("sub_intent") == "stealth_distract"
            or act_sub_intent == "stealth_distract"
            or (
                is_covert_intent
                and any(k in lbl_low for k in ("distract", "diversion", "throw stone", "throw a stone", "small stone", "pebble", "noise distraction", "divert attention", "decoy"))
            )
        )
        is_freeze_blend_action = bool(
            effective_stealth
            and any(k in lbl_low for k in ("freeze & blend", "hold motionless", "hold still", "stay still in shadow"))
        )

        if is_distraction_action:
            if not is_actor_hidden(session, user_id) and is_stealth_req:
                toggle_stealth_stance(session, True, user_id=user_id)
            stealth_outcome = resolve_distraction_action(
                session=session,
                actor_char=char,
                equipped_items=actor_inventory,
                current_minute=curr_min_st,
                party=stealth_party,
                environment=env_ctx,
                check_mode=check_mode,
                user_id=user_id,
            )
            res = stealth_outcome["check"]
            rate = res.chance
            effective_stealth = is_actor_hidden(session, user_id) or bool(is_stealth_req or is_covert_intent)
        elif is_freeze_blend_action:
            toggle_stealth_stance(session, True, user_id=user_id)
            apply_stealth_decay_turn(session, is_waiting_still=True)
        elif effective_stealth:
            _magic_sp_obj = None
            _magic_sid = str(chosen.get("spell_id") or "").strip()
            if _magic_sid:
                from mechanics.magic.spells import canonicalize_spell_id, get_actor_spell, get_spell
                _canon_msid = canonicalize_spell_id(_magic_sid)
                _magic_sp_obj = get_actor_spell(_canon_msid) or get_spell(_canon_msid)
            if isinstance(_magic_sp_obj, dict):
                is_loud_magic = not bool(_magic_sp_obj.get("is_silent", False))
            elif chosen.get("spell_id") or act_cat == "magic":
                is_loud_magic = not bool(chosen.get("is_silent", False))
            else:
                is_loud_magic = False
            if act_intent in ("rest_sleep", "dialogue_init"):
                break_stealth(session, reason=act_intent, user_id=user_id)
                effective_stealth = False
            elif is_loud_magic:
                break_stealth(session, reason="unsuppressed_magic", user_id=user_id)
                effective_stealth = False
            else:
                if not is_actor_hidden(session, user_id):
                    toggle_stealth_stance(session, True, user_id=user_id)
                is_covert_check = bool(
                    is_covert_intent
                    or any(w in lbl_low for w in ("sneak", "creep", "infiltrate", "pickpocket", "shadow step", "silent takedown", "slip past", "lockpick", "pick the lock"))
                    or (stat == "AGI" and not any(w in lbl_low for w in ("flee", "sprint", "dodge", "chase")))
                )
                if is_covert_check:
                    _stealth_target_entity = {"name": act_target} if act_target else None
                    if act_target and isinstance(session, dict):
                        _act_tgt_low = str(act_target).strip().lower()
                        _scene_targets = list(session.get("current_npcs") or ()) + list(
                            session.get("nearby_enemies") or ()
                        )
                        _matched_tgt = next(
                            (
                                t
                                for t in _scene_targets
                                if isinstance(t, dict)
                                and str(t.get("name") or "").strip().lower() == _act_tgt_low
                            ),
                            None,
                        )
                        if _matched_tgt is None and _act_tgt_low:
                            _matched_tgt = next(
                                (
                                    t
                                    for t in _scene_targets
                                    if isinstance(t, dict)
                                    and str(t.get("name") or "").strip()
                                    and (
                                        _act_tgt_low in str(t.get("name") or "").strip().lower()
                                        or str(t.get("name") or "").strip().lower() in _act_tgt_low
                                    )
                                ),
                                None,
                            )
                        if _matched_tgt is not None:
                            _stealth_target_entity = _matched_tgt
                    stealth_outcome = resolve_stealth_action(
                        session=session,
                        actor_char=char,
                        action_data={
                            "label": label_text,
                            "action_type": chosen.get("choice_type", "stealth"),
                            "custom_action_text": label_text,
                            "target_npc": act_target,
                            "target_prop_slug": req_target_prop_slug,
                            "prop_action": act_prop_action,
                        },
                        target_entity=_stealth_target_entity,
                        party=stealth_party,
                        equipped_items=actor_inventory,
                        current_minute=curr_min_st,
                        environment=env_ctx,
                        check_mode=check_mode,
                        dc_modifier=dc_mod_stealth,
                        user_id=user_id,
                        allow_pyrrhic=bool(not in_combat_now and _allow_pyrrhic_chk),
                    )
                    res = stealth_outcome["check"]
                    rate = res.chance
                    effective_stealth = is_actor_hidden(session, user_id)
                else:
                    apply_stealth_decay_turn(session, is_waiting_still=("wait" in lbl_low))
        if not _caller_supplied_session and session.get("id") and session.get("stealth_state") != prev_stealth_state:
            await adb(db.update_session, session["id"], stealth_state=session["stealth_state"])

    if isinstance(stealth_outcome, dict):
        if stealth_outcome.get("was_free_distraction"):
            _bd_has_check = False
        else:
            _bd_has_check = True
            _bd_is_stealth = True
            _bd_is_hit_chance = False
            _bd_stat = "AGI"
            _agi_col_bd = db.STAT_COLUMN.get("AGI", "agi")
            _bd_base_stat = _safe_int(char.get(_agi_col_bd, char.get("agi_", 5)), 5)
            _st_odds = stealth_outcome.get("odds") if isinstance(stealth_outcome.get("odds"), dict) else {}
            _bd_effective_stat = _safe_int(_st_odds.get("stealth_rating"), _bd_base_stat)
            _bd_bonuses = []
            _g_st_bonus = _safe_int(_st_odds.get("gear_stealth_bonus"), 0)
            if _g_st_bonus != 0:
                _bd_bonuses.append({"source": "stealth_gear", "delta": _g_st_bonus})
            _cv_st_bonus = _safe_int(_st_odds.get("cover_bonus"), 0)
            if _cv_st_bonus != 0:
                _bd_bonuses.append({"source": "cover", "delta": _cv_st_bonus})
            _arm_noise = _safe_int(_st_odds.get("armor_noise"), 0)
            if _arm_noise != 0:
                _bd_bonuses.append({"source": "armor_noise", "delta": -abs(_arm_noise)})
            _comp_pen = _safe_int(_st_odds.get("companion_penalty"), 0)
            if _comp_pen != 0:
                _bd_bonuses.append({"source": "companions", "delta": -abs(_comp_pen)})
            _st_pyrrhic_eligible = bool(getattr(res, "pyrrhic_eligible", False))
            _st_eff_mode = (
                "off"
                if (check_mode == "always_pyrrhic_success" and not _st_pyrrhic_eligible)
                else check_mode
            )
            _st_zero_cf_50 = bool(
                isinstance(stealth_outcome.get("odds"), dict)
                and stealth_outcome["odds"].get("zero_crit_fail_at_50")
            )
            _st_bands = skill_check.compute_effective_outcome_bands(
                res.chance,
                _bd_luck,
                check_mode=_st_eff_mode,
                allow_pyrrhic=_st_pyrrhic_eligible,
                zero_crit_fail_at_50=_st_zero_cf_50,
            )
            _bd_crit_succ = float(_st_bands["crit_success_pct"])
            _bd_crit_fail = float(_st_bands["crit_fail_pct"])
            _bd_pyrrhic_pct = float(_st_bands["pyrrhic_pct"])
            _bd_pyrrhic_span = float(_st_bands["pyrrhic_span"])

    # D7: Deduct gold_spent only on succeeded checks OR gamble forfeitures (staged for atomic commit)
    if requested_gold > 0:
        should_spend_gold = bool((res.succeeded if res is not None else True) or str(act_sub_intent or "").lower() == "gamble")
        actual_gold_spent = min(requested_gold, avail_gold) if should_spend_gold else 0

    act_dismisses_npc = str(
        chosen.get("dismisses_npc")
        or (classification.get("dismisses_npc") if is_custom else "")
        or ""
    ).strip()
    raw_skip = None if _blocked_spoofed_wait else (
        req_skip_minutes if req_skip_minutes is not None else (
            chosen.get("skip_minutes") if chosen.get("skip_minutes") is not None else chosen.get("wait_minutes")
        )
    )
    if is_custom and _creative_dc_delta != 0:
        _bd_dc_modifiers.append({"source": "creative_approach", "delta": int(_creative_dc_delta)})
    if _domain_dc_penalty != 0:
        _bd_dc_modifiers.append({"source": "domain", "delta": int(_domain_dc_penalty)})
    if _etq_dc_delta != 0:
        _bd_dc_modifiers.append({"source": "etiquette", "delta": int(_etq_dc_delta)})
    if _urg_dc_delta != 0:
        _bd_dc_modifiers.append({"source": "urgency", "delta": int(_urg_dc_delta)})

    check_breakdown: Optional[Dict[str, Any]] = None
    if _bd_has_check:
        check_breakdown = {
            "stat": str(_bd_stat if _bd_is_stealth else stat or "").upper(),
            "base_stat": int(_bd_base_stat),
            "bonuses": list(_bd_bonuses),
            "effective_stat": int(_bd_effective_stat),
            "requirement": int(getattr(res, "requirement", req_val) or 0),
            "base_requirement": int(_initial_req_val),
            "dc_modifiers": list(_bd_dc_modifiers),
            "luck": int(_bd_luck),
            "chance": int(getattr(res, "chance", rate) or 0),
            "crit_fail_pct": round(float(_bd_crit_fail), 1),
            "crit_success_pct": round(float(_bd_crit_succ), 1),
            "pyrrhic_pct": round(float(_bd_pyrrhic_pct), 1),
            "pyrrhic_span": round(float(_bd_pyrrhic_span), 1),
            "softened_by_luck": bool(getattr(res, "softened_by_luck", False)),
            "roll": round(float(getattr(res, "roll", 0.0) or 0.0), 1),
            "tier": str(getattr(res, "tier", "fail") or "fail"),
            "tier_label": str(getattr(res, "tier_label", "Action") or "Action"),
            "check_mode": str(check_mode or "off"),
            "is_hit_chance": bool(_bd_is_hit_chance),
            "is_stealth": bool(_bd_is_stealth),
            "edge_hint": _bd_edge_hint,
            "npc_defending_stat": (
                int(_opp_applied["npc_defending_stat"])
                if isinstance(_opp_applied, dict)
                else (int(chosen["npc_defending_stat"]) if chosen.get("npc_defending_stat") is not None else None)
            ),
            "category_offset": (
                int(_opp_applied["category_offset"])
                if isinstance(_opp_applied, dict)
                else (int(chosen["category_offset"]) if chosen.get("category_offset") is not None else None)
            ),
            "leverage_shift": (
                int(_opp_applied["leverage_shift"])
                if isinstance(_opp_applied, dict)
                else (int(chosen["leverage_shift"]) if chosen.get("leverage_shift") is not None else None)
            ),
        }

    action = dict(chosen) if not is_custom else {}
    action.update({
        "is_non_lethal": bool(session.get("non_lethal_mode") or action.get("is_non_lethal") or (isinstance(chosen, dict) and chosen.get("is_non_lethal"))),
        "user_id": user_id,
        "character_name": char.get("name", "Player"),
        "char": dict(char),
        "stat": stat,
        "requirement": req_val,
        "mp_cost": mp_cost,
        "mp_spent": mp_spent,
        "_mp_already_deducted": False,
        "gold_spent": actual_gold_spent,
        "_requested_gold": requested_gold,
        "_gold_already_deducted": False,
        "_gold_shortfall_note": gold_shortfall_note,
        "rate": rate,
        "check": res,
        "check_breakdown": check_breakdown,
        "edge_hint": _bd_edge_hint,
        "npc_defending_stat": (
            int(_opp_applied["npc_defending_stat"])
            if isinstance(_opp_applied, dict)
            else (int(chosen["npc_defending_stat"]) if chosen.get("npc_defending_stat") is not None else None)
        ),
        "category_offset": (
            int(_opp_applied["category_offset"])
            if isinstance(_opp_applied, dict)
            else (int(chosen["category_offset"]) if chosen.get("category_offset") is not None else None)
        ),
        "leverage_shift": (
            int(_opp_applied["leverage_shift"])
            if isinstance(_opp_applied, dict)
            else (int(chosen["leverage_shift"]) if chosen.get("leverage_shift") is not None else None)
        ),
        "label": label_text,
        "success": res.succeeded if res is not None else True,
        "tier": res.tier if res is not None else "pending",
        "crit": (res.tier in ("crit_success", "crit_fail")) if res is not None else False,
        "roll": res.roll if res is not None else 0.0,
        "_defer_combat_attack_roll": bool(_defer_combat_attack_roll),
        "_check_mode": check_mode,
        "text": label_text,
        "type": action_type,
        "action_type": chosen.get("action_type") or "",
        "custom_action_text": custom_text if is_custom and custom_text else (chosen.get("custom_action_text") or ""),
        "choice_type": chosen.get("choice_type") or "",
        "action_category": act_cat,
        "intent": act_intent,
        "sub_intent": act_sub_intent,
        "pref_ids": [str(x).strip() for x in (chosen.get("pref_ids") or chosen.get("choice_pref_ids") or []) if str(x or "").strip()],
        "scandal_partner_key": act_scandal_partner_key,
        "target_npc": act_target or "",
        "target_prop_slug": _coerce_target_prop_slug(
            req_target_prop_slug
            or (raw_pick.get("target_prop_slug") if _allow_raw_prop else "")
            or chosen.get("target_prop_slug")
            or ""
        ),
        "prop_action": act_prop_action,
        "ends_dialogue": act_ends_dialogue,
        "_quest_dialogue_handoff": bool(chosen.get("_quest_dialogue_handoff", False)),
        "dismisses_npc": act_dismisses_npc,
        "_stage2_custom_auto_fail": stage2_custom_auto_fail,
        "resolved_intent": resolved_intent,
        "spell_id": chosen.get("spell_id") or "",
        "cast_mode": chosen.get("cast_mode") or ("standard" if chosen.get("spell_id") else None),
        "ally_target": chosen.get("ally_target"),
        "imbue_element": chosen.get("imbue_element"),
        "combat_target": combat_target or chosen.get("combat_target") or (classification.get("combat_target") if is_custom else None),
        "combat_tactical_archetype": chosen.get("combat_tactical_archetype") or (classification.get("combat_tactical_archetype", "") if is_custom else "") or "",
        "target_node_id": chosen.get("target_node_id") or "",
        "target_location": chosen.get("target_location") or (classification.get("target_location", "") if is_custom else "") or "",
        "create_alcove_spec": (
            dict(chosen["create_alcove_spec"])
            if isinstance(chosen.get("create_alcove_spec"), dict)
            else None
        ),
        "target_realm_id": str(chosen.get("target_realm_id") or ""),
        "vessel_realm_id": str(chosen.get("vessel_realm_id") or ""),
        "portal_edge_type": str(chosen.get("portal_edge_type") or ""),
        "spawns_npc_role": chosen.get("spawns_npc_role") or (classification.get("spawns_npc_role", "") if is_custom else "") or "",
        "triggers_loot_roll": bool(chosen.get("triggers_loot_roll") or (classification.get("triggers_loot_roll", False) if is_custom else False)),
        "is_quest_action": bool(chosen.get("is_quest_action", False)),
        "is_story_quest": bool(chosen.get("is_story_quest", False)),
        "is_climax_action": bool(chosen.get("is_climax_action", False)),
        "_python_verified_quest": bool(chosen.get("_python_verified_quest", False)),
        "quest_approach": str(chosen.get("quest_approach") or ""),
        "approach": str(chosen["approach"]) if chosen.get("approach") else None,
        "rush_climax": bool(chosen.get("rush_climax", False)),
        "off_hours_fallback": bool(chosen.get("off_hours_fallback", False)),
        "clue_source_id": str(chosen.get("clue_source_id") or ""),
        "is_bonus_clue": bool(chosen.get("is_bonus_clue", False)),
        "breakthrough_leveraged": bool(chosen.get("breakthrough_leveraged", False)),
        "clue_pair_ids": list(chosen.get("clue_pair_ids") or []),
        "quest_id": chosen.get("quest_id") or "",
        "sub_obj_id": chosen.get("sub_obj_id"),
        "stage_index": chosen.get("stage_index"),
        "contract_type": chosen.get("contract_type") or "",
        "item_id": chosen.get("item_id") or req_item_id,
        "item_name": target_item_name,
        "item": target_item_obj,
        "target_type": chosen.get("target_type") or req_target_type or "",
        "target_name": chosen.get("target_name") or req_target_name or act_target or "",
        "target_user_id": chosen.get("target_user_id") if chosen.get("target_user_id") is not None else req_target_user_id,
        "pickup_item_name": chosen.get("pickup_item_name") or "",
        "item_consumed": item_was_consumed,
        "_item_already_removed": False,
        "active_recall": classification.get("_active_recall") if is_custom else chosen.get("_active_recall"),
        "is_stealth": effective_stealth,
        "stance": "stealth" if effective_stealth else "normal",
        "stealth_state": session.get("stealth_state") if isinstance(session, dict) else None,
        "_prev_stealth_state": prev_stealth_state,
        "stealth_outcome": stealth_outcome,
        "skip_minutes": min(1440, max(0, _safe_int(raw_skip, 0))),
        "sleep_mode": str(req_sleep_mode or chosen.get("sleep_mode") or ""),
        "property_id": str(chosen.get("property_id") or ""),
        "price": max(0, _safe_int(chosen.get("price"), 0)),
        "topic_id": str(chosen.get("topic_id") or ""),
        "category": str(chosen.get("category") or ""),
        "is_covert_ability": bool(chosen.get("is_covert_ability")),
        "is_direct_reply": bool(chosen.get("is_direct_reply")),
        "is_cruel": bool(chosen.get("is_cruel")),
        "_topic_locked_attempt": bool(chosen.get("_topic_locked_attempt")),
        "site_action": str(chosen.get("site_action") or ""),
        "site_id": str(chosen.get("site_id") or ""),
        "step_index": chosen.get("step_index"),
        "use_ward": bool(chosen.get("use_ward")),
        "ward_item_name": str(chosen.get("ward_item_name") or ""),
        "_deferred_dossier_discoveries": deferred_dossier_discoveries,
        "_child_romance_blocked": child_romance_blocked,
        "_child_romance_blocked_npc": child_blocked_npc,
        "_combat_sim_travel_blocked": bool(chosen.get("_combat_sim_travel_blocked")),
        "_desire_room_travel_blocked": bool(chosen.get("_desire_room_travel_blocked")),
        "_accept_active_bid": bool(_accept_active_bid),
        "accept_active_bid": bool(_accept_active_bid),
        "_free_bid": bool(_free_bid),
        "_bid_performance_tier": str(_bid_perf_tier),
        "_bid_performance_multiplier": float(_bid_perf_mult),
    })
    for _pk_f in ("patron_id", "payment_mode", "pact_tier", "pact_channel"):
        if isinstance(chosen, dict) and chosen.get(_pk_f) is not None:
            action[_pk_f] = chosen[_pk_f]
    if isinstance(_etiquette_eval, dict):
        action["_etiquette_eval"] = dict(_etiquette_eval)
    if _custom_social_meta is not None and not child_romance_blocked:
        action["social_category"] = _custom_social_category
        action["social_topic_id"] = _custom_social_topic_id
        action["_matched_hobbies"] = list(_custom_matched_hobbies)
        action["_is_weather_commiseration"] = bool(_custom_is_weather_commiseration)
        action["_custom_social_meta"] = dict(_custom_social_meta)
        if _effective_dialogue_privacy:
            action["_effective_dialogue_privacy"] = _effective_dialogue_privacy
    if not action.get("active_recall") and isinstance(session, dict) and session.get("id") and label_text:
        from game_engine.turn.generation import extract_deterministic_recall_query
        from db.sessions.memory import active_recall_search
        _rc_sid = session["id"]

        def _run_direct_choice_recall():
            with db.ReadUnitOfWork():
                rq = extract_deterministic_recall_query(label_text, session_id=_rc_sid)
                return active_recall_search(_rc_sid, rq) if rq else None

        recall_hits = await adb(_run_direct_choice_recall)
        if recall_hits:
            action["active_recall"] = recall_hits
    if _pt_timer is not None:
        _total_prep_ms = max(0.0, (time.perf_counter() - _t_prep_start) * 1000.0)
        _mech_prep_ms = max(0.0, _total_prep_ms - _prep_preload_ms - _prep_classify_ms)
        _pt_timer.add_ms("preload_ms", _prep_preload_ms)
        _pt_timer.add_ms("classify_ms", _prep_classify_ms)
        _pt_timer.add_ms("mechanics_ms", _mech_prep_ms)
    return action
