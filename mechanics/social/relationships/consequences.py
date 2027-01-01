from __future__ import annotations

"""Deterministic Social Turn Consequences, Bystander Ripples & Fog-of-War Dossier Unmasking.

Handles:
1. 4-tier check outcome adjustments (`CHA` -1 non-crit fail cushion, covert magic detection backfire).
2. Non-cruel `friction_rivalry` respect payoffs with Proud/Rebellious/Delinquent NPCs + `rival` tie formation.
3. Connected bystander reactions (romantic partner jealousy on bold flirts; kin/best-friend defensiveness on cruel insults).
4. Fog-of-War `"???"` Dossier fact selection and Gift preference auto-unmasking.
"""

import json
import logging
import re
import sqlite3
from typing import Any, Mapping

import db
from content import scenario_data
from mechanics.narrative.scene.intent import is_movement_intent
from mechanics.social.conversation import locales, pacing
from mechanics.social.factions.hierarchy.resolver import clear_npc_etiquette_strikes
from mechanics.social.relationships.relationships_engine import safe_get_contacts
import mechanics.characters.persona as persona
import mechanics.social.relationships.relationship_graph as rg

log = logging.getLogger(__name__)

RESPECTS_FRICTION_TOKENS: tuple[str, ...] = (
    "proud",
    "rebellious",
    "delinquent",
    "stoic",
    "fierce",
    "bold",
    "competitive",
    "stubborn",
    "brat",
    "warrior",
    "mercenary",
    "rival",
)


def resolve_canonical_npc_dossier_facts(
    contact_or_npc: dict[str, Any] | None,
    *,
    scenario: str = "fantasy",
) -> dict[str, list[str]]:
    """Computes an NPC's deterministic underlying traits, likes, and dislikes without exposing them to UI."""
    c = dict(contact_or_npc or {})
    basic = c.get("basic_info") if isinstance(c.get("basic_info"), dict) else {}
    name = str(c.get("name") or basic.get("name") or c.get("npc_id") or "npc").strip()
    role = str(basic.get("role") or basic.get("occupation") or c.get("role") or "").strip()
    race = str(c.get("race") or basic.get("race") or "human").strip()
    desc = basic.get("description") or c.get("description") or ""
    if isinstance(desc, dict):
        desc = " ".join(str(v) for v in desc.values() if v)

    raw_traits = list(c.get("unlocked_traits") or c.get("traits") or basic.get("traits") or [])
    raw_prefs: list[str] = []
    if isinstance(c.get("preferences"), list):
        raw_prefs.extend(str(x) for x in c["preferences"] if str(x).strip() and "???" not in str(x))
    if isinstance(c.get("dislikes"), list):
        for d in c["dislikes"]:
            if str(d).strip() and "???" not in str(d):
                raw_prefs.append(persona.format_preference_phrase(str(d), is_dislike=True))
    if not raw_prefs:
        for l_item in (basic.get("likes") or []):
            if str(l_item).strip():
                raw_prefs.append(persona.format_preference_phrase(str(l_item), is_dislike=False))
        for d_item in (basic.get("dislikes") or []):
            if str(d_item).strip():
                raw_prefs.append(persona.format_preference_phrase(str(d_item), is_dislike=True))

    traits_clean = [t for t in raw_traits if str(t).strip() and "???" not in str(t)]
    gender = str(c.get("gender") or basic.get("gender") or "").strip()
    gen_traits, gen_prefs = persona.split_traits_and_preferences(
        traits_clean,
        raw_prefs,
        role=role,
        race=race or "human",
        seed_str=f"{name}_{desc}_{scenario}",
        gender=gender,
    )
    likes, dislikes = persona.categorize_likes_and_dislikes(
        gen_prefs,
        traits=gen_traits,
        role=role,
        race=race or "human",
        desc=f"{name}_{desc}",
        gender=gender,
    )
    return {
        "traits": [str(t).strip() for t in gen_traits if str(t).strip()],
        "likes": [str(l).strip() for l in likes if str(l).strip()],
        "dislikes": [str(d).strip() for d in dislikes if str(d).strip()],
    }


def _npc_respects_friction(contact_obj: dict[str, Any] | None, canonical_traits: list[str]) -> bool:
    basic = (contact_obj or {}).get("basic_info") if isinstance((contact_obj or {}).get("basic_info"), dict) else {}
    haystack = " ".join(
        [
            " ".join(canonical_traits),
            str(basic.get("role") or ""),
            str(basic.get("description") or ""),
            str((contact_obj or {}).get("role") or ""),
        ]
    ).lower()
    return any(tok in haystack for tok in RESPECTS_FRICTION_TOKENS)


def _evaluate_bystander_deltas(
    session_id: int,
    target_npc_name: str,
    category: str,
    outcome_tier: str,
    is_cruel: bool,
    present_bystanders: list[str] | None,
) -> dict[str, int]:
    deltas: dict[str, int] = {}
    if not session_id or not present_bystanders:
        return deltas

    target_canon = rg.canonical_person_key(target_npc_name)
    try:
        player_ties = rg.get_ties(session_id, "player")
    except Exception:
        player_ties = []
    try:
        target_ties = rg.get_ties(session_id, target_canon)
    except Exception:
        target_ties = []

    player_rom_partners: set[str] = set()
    for t in player_ties:
        if str(t.get("status") or "active") != "active":
            continue
        other = t.get("person_b_key") if t.get("person_a_key") == "player" else t.get("person_a_key")
        if other and str(t.get("tie_type") or "") in rg.ROMANTIC_TYPES:
            player_rom_partners.add(str(other))

    target_allies: set[str] = set()
    target_rivals: set[str] = set()
    for t in target_ties:
        if str(t.get("status") or "active") != "active":
            continue
        other = t.get("person_b_key") if t.get("person_a_key") == target_canon else t.get("person_a_key")
        if not other or other == "player":
            continue
        tt = str(t.get("tie_type") or "")
        if tt in (rg.ROMANTIC_TYPES | {rg.TIETYPE_BEST_FRIEND, rg.TIETYPE_FRIEND}):
            target_allies.add(str(other))
        elif tt in rg.ANTAGONISTIC_TYPES:
            target_rivals.add(str(other))

    for by_name in present_bystanders:
        b_clean = str(by_name or "").strip()
        if not b_clean or b_clean.lower() == target_npc_name.strip().lower():
            continue
        b_canon = rg.canonical_person_key(b_clean)
        delta = 0

        # 1. Publicly flirting with someone else in front of a romantic partner sparks jealousy
        if category == "flirt_chemistry" and b_canon in player_rom_partners:
            delta = -3 if outcome_tier in ("success", "crit_success", "critical_success") else -2
        # 2. Cruel hostility / humiliation in front of target's partner/best-friend vs rival
        elif is_cruel or (category == "friction_rivalry" and outcome_tier in ("crit_fail", "critical_failure")):
            if b_canon in target_allies:
                delta = -2
            elif b_canon in target_rivals and is_cruel:
                delta = 1

        deltas[b_clean] = delta

    return deltas


def _extract_player_social_non_combat_mods(player_char: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return non-combat breakpoint mods for social energy, drain, and daily hangout affinity bonuses."""
    if not isinstance(player_char, Mapping) or not player_char:
        return {}
    try:
        from mechanics.attributes import evaluate_attribute_passives
        from mechanics.combat.attributes import compute_effective_special_modifiers

        eq_list = [
            it for it in (player_char.get("equipped_items") or player_char.get("_preloaded_inventory") or ())
            if isinstance(it, Mapping) and (it.get("equipped") or it.get("is_equipped") or "equipped" not in it)
        ]
        spec = compute_effective_special_modifiers(player_char, eq_list)
        eff_st = spec.get("effective") or {}
        base_st = (
            player_char.get("_base_stats")
            if isinstance(player_char.get("_base_stats"), Mapping)
            else (spec.get("base") or {})
        )
        return dict(
            evaluate_attribute_passives(eff_st, base_st, actor_role="player", is_non_combat=True).get("non_combat_mods") or {}
        )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return {}


def evaluate_bystander_openness_flavor(
    present_bystanders: list[str] | None,
    target_npc_name: str = "",
    *,
    category: str = "",
    is_provocative: bool = False,
    session_id: int = 0,
    contacts: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Returns Openness-colored qualitative reaction cues for partner jealousy and bystander PDA/attire."""
    if not present_bystanders:
        return []
    from mechanics.intimacy import normalize_openness_tier

    c_list = list(contacts or [])
    if not c_list and session_id:
        try:
            c_list = db.get_contacts(int(session_id)) or []
        except Exception:
            c_list = []
    by_name_map: dict[str, dict[str, Any]] = {}
    for row in c_list:
        if isinstance(row, dict) and row.get("name"):
            by_name_map[str(row["name"]).strip().lower()] = row

    player_rom_partners: set[str] = set()
    if session_id:
        try:
            for t in (rg.get_ties(int(session_id), "player") or []):
                if str(t.get("status") or "active") != "active":
                    continue
                other = t.get("person_b_key") if t.get("person_a_key") == "player" else t.get("person_a_key")
                if other and str(t.get("tie_type") or "") in rg.ROMANTIC_TYPES:
                    player_rom_partners.add(str(other))
        except Exception:
            pass

    target_low = str(target_npc_name or "").strip().lower()
    cues: list[dict[str, str]] = []
    for raw_b in present_bystanders:
        b_name = str(raw_b or "").strip()
        if not b_name or b_name.lower() == target_low:
            continue
        b_row = by_name_map.get(b_name.lower()) or {}
        b_app = b_row.get("appearance") if isinstance(b_row.get("appearance"), dict) else {}
        op_tier = normalize_openness_tier(b_app.get("erotic_openness") or b_app.get("openness") or "moderate")
        b_canon = rg.canonical_person_key(b_name)
        is_rom_partner = b_canon in player_rom_partners or str(b_row.get("relationship_track") or b_row.get("track") or "").lower() == "romantic"

        if category == "flirt_chemistry" and is_rom_partner:
            if op_tier == "prude":
                tone = "hurt, indignant dignity at your brazen public flirting"
            elif op_tier in ("bold", "shameless"):
                tone = "a sharp, territorial stare with a pointed teasing challenge"
            else:
                tone = "stung, coolly guarded withdrawal"
            cues.append({"npc_name": b_name, "openness_tier": op_tier, "kind": "partner_jealousy", "cue": tone})
        elif category == "flirt_chemistry" or is_provocative:
            if op_tier == "prude":
                tone = "averts eyes with stiff, scandalized disapproval"
            elif op_tier in ("bold", "shameless"):
                tone = "watches with an unbothered smirk and cheeky amusement"
            else:
                tone = "casts a surprised, slightly flustered side-glance"
            cues.append({"npc_name": b_name, "openness_tier": op_tier, "kind": "bystander_pda", "cue": tone})
    return cues


def _has_explicit_topic_intent(query_low: str, keywords: tuple[str, ...], *, exclusions: tuple[str, ...] = ()) -> bool:
    if not query_low:
        return False
    if exclusions and any(ex in query_low for ex in exclusions):
        return False
    return any(
        bool(re.search(rf"\b{re.escape(kw)}\b", query_low)) if kw.isascii() else (kw in query_low)
        for kw in keywords
    )


_SCHEDULE_INQUIRY_KEYWORDS: tuple[str, ...] = (
    "routine", "schedule", "daily life", "shift", "working hours", "free time",
    "harmonogram", "rutyna", "rutin", "jadual", "zeitplan", "tagesablauf", "日程", "作息",
)
_LIKES_INQUIRY_KEYWORDS: tuple[str, ...] = (
    "like", "likes", "favorite", "favorites", "favourite", "favourites", "enjoy",
    "hobby", "hobbies", "interest", "interests", "passion", "fond of",
    "lubi", "ulubion", "zainteresowania", "suka", "kegemaran", "hobi",
    "mögen", "magst", "liebling", "hobbys", "喜欢", "爱好", "喜好",
)
_DISLIKES_INQUIRY_KEYWORDS: tuple[str, ...] = (
    "dislike", "dislikes", "hate", "hates", "pet peeve", "can't stand", "bother",
    "averse", "aversion", "annoy", "nie lubi", "nienawidzi", "benci", "tidak suka",
    "abneigung", "hasst", "讨厌", "厌恶",
)
_INTIMATE_INQUIRY_EXCLUSIONS: tuple[str, ...] = (
    "in bed", "likes oral", "likes anal", "dislikes oral", "dislikes anal",
    "turn on", "turn-on", "turn off", "turn-off", "fetish", "kink", "sensitive spot",
)


def select_and_record_dialogue_discoveries(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    category: str,
    topic_id: str = "",
    action_text: str = "",
    outcome_tier: str = "success",
    contact_obj: dict[str, Any] | None = None,
    scenario: str = "fantasy",
    turn_number: int = 0,
    earshot_character_ids: list[int] | None = None,
) -> list[dict[str, str]]:
    """Unlocks observable traits on passing dialogue, and only unlocks likes/dislikes/schedule when explicitly asked."""
    tier = str(outcome_tier or "").strip().lower()
    cat = str(category or "").strip().lower()
    is_pass = tier in ("success", "crit_success", "critical_success", "partial_success", "mixed_success")

    allows_reveal = is_pass and cat in ("get_to_know", "friendly_situational", "callbacks_history", "friction_rivalry", "flirt_chemistry")
    if not allows_reveal or not session_id:
        return []

    canon_facts = resolve_canonical_npc_dossier_facts(contact_obj or {"name": npc_name}, scenario=scenario)
    existing = db.get_contact_dossier_discoveries(session_id, int(character_id or 0), npc_name)
    known_keys = {f"{d['fact_category']}:{str(d['fact_value']).lower()}" for d in existing}
    has_sched = any(d["fact_category"] == "schedule" for d in existing)

    query_low = f"{topic_id or ''} {action_text or ''}".strip().lower()
    asked_schedule = _has_explicit_topic_intent(query_low, _SCHEDULE_INQUIRY_KEYWORDS)
    asked_likes = _has_explicit_topic_intent(query_low, _LIKES_INQUIRY_KEYWORDS, exclusions=_INTIMATE_INQUIRY_EXCLUSIONS)
    asked_dislikes = _has_explicit_topic_intent(query_low, _DISLIKES_INQUIRY_KEYWORDS, exclusions=_INTIMATE_INQUIRY_EXCLUSIONS)

    candidates: list[dict[str, str]] = []
    if asked_schedule and not has_sched:
        candidates.append({"fact_category": "schedule", "fact_key": "schedule:all", "fact_value": "Daily Routine"})
    if asked_likes:
        for lk in canon_facts["likes"]:
            if f"like:{lk.lower()}" not in known_keys:
                candidates.append({"fact_category": "like", "fact_key": f"like:{lk.lower()}", "fact_value": lk})
    if asked_dislikes:
        for dl in canon_facts["dislikes"]:
            if f"dislike:{dl.lower()}" not in known_keys:
                candidates.append({"fact_category": "dislike", "fact_key": f"dislike:{dl.lower()}", "fact_value": dl})

    for tr in canon_facts["traits"]:
        if f"trait:{tr.lower()}" not in known_keys:
            candidates.append({"fact_category": "trait", "fact_key": f"trait:{tr.lower()}", "fact_value": tr})

    if not candidates:
        return []

    reveal_count = 2 if tier in ("crit_success", "critical_success") else 1
    chosen = candidates[:reveal_count]
    char_targets = list(earshot_character_ids) if earshot_character_ids else [int(character_id or 0)]
    if int(character_id or 0) not in char_targets:
        char_targets.insert(0, int(character_id or 0))

    db.record_contact_dossier_discoveries(
        session_id,
        npc_name,
        chosen,
        character_ids=char_targets,
        discovered_turn=turn_number,
        primary_character_id=int(character_id or 0),
        discovery_source="dialogue",
    )
    return chosen


def extract_natural_dialogue_discoveries(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    contact_obj: dict[str, Any] | None = None,
    narrative_text: str = "",
    rel_update: dict[str, Any] | None = None,
    action_text: str = "",
    check_succeeded: bool = True,
    scenario: str = "fantasy",
    turn_number: int = 0,
    earshot_character_ids: list[int] | None = None,
) -> list[dict[str, str]]:
    """Records canonical likes, dislikes, and intimate facts actually mentioned by an NPC in dialogue."""
    if not session_id or not npc_name or not check_succeeded:
        return []
    contact = dict(contact_obj or {"name": npc_name})
    canon_facts = resolve_canonical_npc_dossier_facts(contact, scenario=scenario)
    app = contact.get("appearance") if isinstance(contact.get("appearance"), dict) else {}
    prof = contact.get("intimate_profile") if isinstance(contact.get("intimate_profile"), dict) else {}

    existing = db.get_contact_dossier_discoveries(session_id, int(character_id or 0), npc_name)
    known_keys = {f"{d['fact_category']}:{str(d['fact_value']).lower()}" for d in existing}

    rel = rel_update if isinstance(rel_update, dict) else {}

    def _to_list(val: Any) -> list[str]:
        if isinstance(val, (list, tuple)):
            return [str(x).strip() for x in val if str(x or "").strip()]
        if isinstance(val, str) and val.strip():
            return [x.strip() for x in val.split(",") if x.strip()]
        return []

    disc_likes_in = {x.lower() for x in _to_list(rel.get("disclosed_likes"))}
    disc_dislikes_in = {x.lower() for x in _to_list(rel.get("disclosed_dislikes"))}
    disc_intimate_in = {x.lower() for x in _to_list(rel.get("disclosed_intimate_facts"))}

    prose_str = str(narrative_text or "").strip()
    quoted_segments = re.findall(r'["“\']([^"”\']{3,})["”\']', prose_str)
    speech_low = (" ".join(quoted_segments) if quoted_segments else "").lower()
    prose_low = prose_str.lower()
    act_low = str(action_text or "").lower()

    _STOP = {"likes", "dislikes", "prefers", "loves", "enjoys", "hates", "avoids", "with", "that", "this", "very", "much", "into"}

    def _core(raw: str) -> str:
        s = re.sub(r"\([^)]*\)", "", str(raw or "")).strip()
        s = re.sub(r"^(likes|dislikes|prefers|loves|enjoys|hates|fears|avoids)\s+", "", s, flags=re.IGNORECASE).strip()
        return s

    def _matches_claim(core: str, raw: str, llm_claims: set[str]) -> bool:
        c_low = core.lower()
        r_low = raw.lower()
        if len(c_low) < 4:
            return False
        matched_llm = any(cl == r_low or cl == c_low or (len(cl) >= 4 and (cl in c_low or c_low in cl)) for cl in llm_claims)
        if matched_llm:
            if not prose_low or len(prose_low) < 20:
                return True
            sig_toks = [t for t in re.findall(r"[a-z0-9]{4,}", c_low) if t not in _STOP]
            if not sig_toks:
                return c_low in prose_low or c_low in act_low
            return any(t in prose_low or t in act_low for t in sig_toks)
        if speech_low and re.search(rf"\b{re.escape(c_low)}\b", speech_low):
            return True
        return False

    matched: list[dict[str, str]] = []

    for lk in canon_facts["likes"]:
        core = _core(lk)
        fk = f"like:{lk.lower()}"
        if fk not in known_keys and _matches_claim(core, lk, disc_likes_in):
            matched.append({"fact_category": "like", "fact_key": fk, "fact_value": lk})

    for dl in canon_facts["dislikes"]:
        core = _core(dl)
        fk = f"dislike:{dl.lower()}"
        if fk not in known_keys and _matches_claim(core, dl, disc_dislikes_in):
            matched.append({"fact_category": "dislike", "fact_key": fk, "fact_value": dl})

    from content.scenario_data import is_nsfw_scenario as _is_nsfw_nat
    if _is_nsfw_nat(scenario):
        def _app_val(key: str) -> Any:
            return app.get(key) or prof.get(key) or contact.get(key)

        _int_sources: list[tuple[str, Any]] = [
            ("sensitive_spot", _app_val("sensitive_spots") or _app_val("erogenous_zones")),
            ("desire", _app_val("desires_and_kinks") or _app_val("turn_ons")),
            ("kink", _app_val("fetishes")),
            ("turn_off", _app_val("turn_offs")),
            ("act_pref", _app_val("act_likes")),
            ("act_pref", _app_val("act_dislikes")),
        ]
        _ip_nat = _app_val("intimate_preferences")
        if isinstance(_ip_nat, dict):
            from mechanics.intimacy.preferences import get_preference_spec as _gps_nat

            for _k_nat in (_ip_nat.get("likes") or ()):
                _sp_nat = _gps_nat(str(_k_nat))
                if _sp_nat:
                    _cat_nat = "desire" if _sp_nat.domain == "touch_foreplay" else "act_pref"
                    _int_sources.append((_cat_nat, [_sp_nat.name]))
            if _ip_nat.get("signature_kink"):
                _sp_sk = _gps_nat(str(_ip_nat["signature_kink"]))
                if _sp_sk:
                    _int_sources.append(("kink", [_sp_sk.name]))
            for _d_nat in (_ip_nat.get("dislikes") or ()):
                _sp_dn = _gps_nat(str(_d_nat))
                if _sp_dn:
                    _cat_dn = "turn_off" if _sp_dn.domain == "dealbreakers" else "act_pref"
                    _int_sources.append((_cat_dn, [_sp_dn.name]))
            for _h_nat in (_ip_nat.get("hard_limits") or ()):
                _sp_hn = _gps_nat(str(_h_nat))
                if _sp_hn:
                    _int_sources.append(("turn_off", [_sp_hn.name]))
        for cat_i, raw_field in _int_sources:
            items_i = [x.strip() for x in raw_field] if isinstance(raw_field, list) else [x.strip() for x in str(raw_field or "").split(",") if x.strip()]
            for raw_it in items_i:
                core_i = _core(raw_it)
                if not core_i or core_i.lower() in ("none", "unknown", "none (vanilla)"):
                    continue
                fk_i = f"{cat_i}:{core_i.lower()}"
                if fk_i not in known_keys and _matches_claim(core_i, raw_it, disc_intimate_in):
                    matched.append({"fact_category": cat_i, "fact_key": fk_i, "fact_value": core_i})

        raw_op = str(_app_val("erotic_openness") or _app_val("openness") or "").strip()
        if raw_op:
            from mechanics.intimacy import get_erotic_openness_label, normalize_openness_tier
            op_tier = normalize_openness_tier(raw_op)
            op_disp = get_erotic_openness_label(op_tier).split("(")[0].strip()
            fk_op = f"openness:{op_tier}"
            if f"openness:{op_disp.lower()}" not in known_keys and any(
                any(tok in cl for tok in ("openness", op_tier, "prude", "modest", "reserved", "bold", "shameless"))
                for cl in disc_intimate_in
            ):
                matched.append({"fact_category": "openness", "fact_key": fk_op, "fact_value": op_disp})

    if not matched:
        return []

    deduped: list[dict[str, str]] = []
    seen_k: set[str] = set()
    for item in matched:
        if item["fact_key"] not in seen_k:
            seen_k.add(item["fact_key"])
            deduped.append(item)

    char_targets = list(earshot_character_ids) if earshot_character_ids else [int(character_id or 0)]
    if int(character_id or 0) not in char_targets:
        char_targets.insert(0, int(character_id or 0))

    db.record_contact_dossier_discoveries(
        session_id,
        npc_name,
        deduped,
        character_ids=char_targets,
        discovered_turn=turn_number,
        primary_character_id=int(character_id or 0),
        discovery_source="dialogue_mention",
    )
    return deduped


def evaluate_social_turn_consequences(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    stat: str = "CHA",
    category: str = "friendly_situational",
    topic_id: str = "",
    action_text: str = "",
    outcome_tier: str = "success",
    base_affinity_delta: int = 0,
    is_cruel: bool = False,
    is_covert_ability: bool = False,
    present_bystanders: list[str] | None = None,
    earshot_character_ids: list[int] | None = None,
    scenario: str = "fantasy",
    turn_number: int = 0,
    already_cushioned: bool = False,
) -> dict[str, Any]:
    """Evaluates 4-tier social check consequences, CHA fail cushioning, rivalry respect, and bystander ripples."""
    st = str(stat or "CHA").strip().upper()
    cat = str(category or "").strip().lower()
    tier = str(outcome_tier or "success").strip().lower()
    adj_delta = int(base_affinity_delta or 0)
    cha_cushioned = bool(already_cushioned)
    magic_backfire = False
    rival_sparked = False

    contact_obj: dict[str, Any] | None = None
    if session_id:
        try:
            canon_target = db.canon_social_npc_id(npc_name)
            for c_row in safe_get_contacts(session_id, character_id=int(character_id or 0), ensure_scene=False):
                if db.canon_social_npc_id(c_row.get("npc_id") or c_row.get("name") or "") == canon_target:
                    contact_obj = c_row
                    break
            if contact_obj is None:
                contact_obj = db.get_world_roster_npc(session_id, npc_name, include_legacy_rosters=True)
        except Exception:
            contact_obj = None

    canon_facts = resolve_canonical_npc_dossier_facts(contact_obj or {"name": npc_name}, scenario=scenario)

    # 1. Covert mental/charm magic detection backfire on fail / crit_fail
    if is_covert_ability and tier in ("fail", "failure", "crit_fail", "critical_failure"):
        magic_backfire = True
        adj_delta = min(adj_delta, -6 if tier in ("crit_fail", "critical_failure") else -4)
    # 2. CHA cushions non-crit fail affinity loss by +1 (up to 0 ceiling)
    elif st == "CHA" and tier in ("fail", "failure") and adj_delta < 0 and not already_cushioned:
        adj_delta = min(0, adj_delta + 1)
        cha_cushioned = True

    # 3. Non-cruel Friction pass: grudging respect with Proud/Rebellious NPCs + rival tie
    if cat == "friction_rivalry" and not is_cruel and tier in ("success", "crit_success", "critical_success"):
        if _npc_respects_friction(contact_obj, canon_facts["traits"]):
            adj_delta = max(2 if tier == "success" else 3, adj_delta)
        else:
            adj_delta = max(0, adj_delta)

        if session_id:
            try:
                existing_ties = rg.get_ties(session_id, "player")
                npc_pkey = rg.canonical_person_key(npc_name)
                has_close_bond = any(
                    str(t.get("status") or "active") == "active"
                    and (t.get("person_a_key") == npc_pkey or t.get("person_b_key") == npc_pkey)
                    and str(t.get("tie_type") or "") in (
                        rg.ROMANTIC_TYPES | {rg.TIETYPE_FRIEND, rg.TIETYPE_BEST_FRIEND, rg.TIETYPE_RIVAL}
                    )
                    for t in existing_ties
                )
                if not has_close_bond:
                    rg.form_tie(session_id, "player", npc_name, rg.TIETYPE_RIVAL, closeness=45, turn=turn_number)
                    rival_sparked = True
                elif any(
                    str(t.get("status") or "active") == "active"
                    and (t.get("person_a_key") == npc_pkey or t.get("person_b_key") == npc_pkey)
                    and str(t.get("tie_type") or "") == rg.TIETYPE_RIVAL
                    for t in existing_ties
                ):
                    rival_sparked = True
            except Exception:
                pass

    # 4. Clearing Clear-the-Air gate when a clear_the_air stance succeeds
    #    Gate reset + etiquette strike reset commit together in one UnitOfWork (nested-safe).
    cleared_etiquette_strikes: dict[str, int] | None = None
    if cat == "clear_the_air" and tier in ("success", "crit_success", "critical_success") and session_id:
        try:
            with db.UnitOfWork():
                db.clear_clear_the_air_gate(session_id, npc_name)
                sess_cta = db.get_session(session_id) or {}
                raw_strikes = sess_cta.get("etiquette_strikes")
                if isinstance(raw_strikes, dict) and raw_strikes:
                    cleaned_strikes = clear_npc_etiquette_strikes(raw_strikes, npc_name)
                    if len(cleaned_strikes) != len(raw_strikes):
                        db.update_session(session_id, extra={"etiquette_strikes": cleaned_strikes or None})
                    cleared_etiquette_strikes = cleaned_strikes
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception as cta_exc:
            log.warning("Clear-the-Air reset failed for %s in session %s: %s", npc_name, session_id, cta_exc)

    # 4b. High School Conduct Crackdown scar reduces positive campus affinity gains by 20%
    if session_id and adj_delta >= 2:
        try:
            eff_scen = str(scenario or (db.get_session_meta(session_id) or {}).get("scenario") or "")
            if eff_scen and scenario_data.is_high_school_scenario(eff_scen):
                macro_evs = db.get_world_events(session_id, entity_type="macro_event") or []
                has_crackdown = False
                for m_ev in macro_evs:
                    if not isinstance(m_ev, dict):
                        continue
                    if str(m_ev.get("status") or "active").strip().lower() != "active":
                        continue
                    raw_meta = m_ev.get("metadata") if m_ev.get("metadata") is not None else m_ev.get("metadata_json")
                    raw_mods = m_ev.get("modifiers") if m_ev.get("modifiers") is not None else m_ev.get("modifiers_json")
                    m_meta = raw_meta if isinstance(raw_meta, dict) else (json.loads(raw_meta) if isinstance(raw_meta, str) and raw_meta.strip() else {})
                    m_mods = raw_mods if isinstance(raw_mods, dict) else (json.loads(raw_mods) if isinstance(raw_mods, str) and raw_mods.strip() else {})
                    hay = " ".join(
                        str(x or "").strip().lower()
                        for x in (
                            m_ev.get("event_key"),
                            m_ev.get("template_key"),
                            m_meta.get("scar_key"),
                            m_meta.get("scar_type"),
                            m_mods.get("scar_key"),
                            m_mods.get("scar_type"),
                        )
                        if x
                    )
                    if "hs_scar_conduct_crackdown" in hay:
                        has_crackdown = True
                        break
                if has_crackdown:
                    adj_delta = max(1, int(adj_delta * 0.8))
        except sqlite3.OperationalError:
            pass

    # 5. Connected bystander reactions (partners, allies, rivals; unrelated bystanders stay 0)
    bystander_deltas = _evaluate_bystander_deltas(
        session_id=session_id,
        target_npc_name=npc_name,
        category=cat,
        outcome_tier=tier,
        is_cruel=is_cruel,
        present_bystanders=present_bystanders,
    )

    # 6. Unlock Dossier facts on passing check (only traits unless player explicitly asked topic)
    discoveries = select_and_record_dialogue_discoveries(
        session_id=session_id,
        character_id=character_id,
        npc_name=npc_name,
        category=cat,
        topic_id=topic_id,
        action_text=action_text,
        outcome_tier=tier,
        contact_obj=contact_obj,
        scenario=scenario,
        turn_number=turn_number,
        earshot_character_ids=earshot_character_ids,
    )

    return {
        "adjusted_affinity_delta": adj_delta,
        "cha_cushioned": cha_cushioned,
        "magic_backfire": magic_backfire,
        "rival_sparked": rival_sparked,
        "bystander_deltas": bystander_deltas,
        "discoveries": discoveries,
        "cleared_etiquette_strikes": cleared_etiquette_strikes,
    }


def unmask_preferences_on_gift(
    session_id: int,
    character_id: int,
    npc_name: str,
    item_name: str,
    *,
    turn_number: int = 0,
    earshot_character_ids: list[int] | None = None,
    scenario: str = "fantasy",
) -> list[dict[str, str]]:
    """Auto-unmasks any Like or Dislike matched by a gifted item in contact_dossier_discoveries."""
    gift_clean = str(item_name or "").strip().lower()
    if not session_id or not gift_clean:
        return []

    contact_obj = None
    canon_target = db.canon_social_npc_id(npc_name)
    for c_row in db.get_contacts(session_id, character_id=int(character_id or 0)):
        if db.canon_social_npc_id(c_row.get("npc_id") or c_row.get("name") or "") == canon_target:
            contact_obj = c_row
            break

    canon_facts = resolve_canonical_npc_dossier_facts(contact_obj or {"name": npc_name}, scenario=scenario)
    gift_base = re.sub(r"\b(aged|cheap|vintage|rare|imported|instant|sweet|fresh|warm|hot|cold|bowl|of|box|cup)\b", "", gift_clean).strip()

    matched_records: list[dict[str, str]] = []
    for fact_cat, items in (("like", canon_facts["likes"]), ("dislike", canon_facts["dislikes"])):
        for p_phrase in items:
            p_core = re.sub(
                r"^(likes|dislikes|prefers|loves|enjoys|hates|fears|avoids)\s+",
                "",
                p_phrase,
                flags=re.IGNORECASE,
            ).strip().lower()
            if not p_core:
                continue
            if (
                p_core in gift_clean
                or gift_clean in p_core
                or (gift_base and len(gift_base) >= 3 and (gift_base in p_core or p_core in gift_base))
            ):
                matched_records.append(
                    {
                        "fact_category": fact_cat,
                        "fact_key": f"{fact_cat}:{p_phrase.lower()}",
                        "fact_value": p_phrase,
                    }
                )

    if matched_records:
        targets = list(earshot_character_ids) if earshot_character_ids else [int(character_id or 0)]
        db.record_contact_dossier_discoveries(
            session_id,
            npc_name,
            matched_records,
            character_ids=targets,
            discovered_turn=turn_number,
            primary_character_id=int(character_id or 0),
            discovery_source="gift",
        )
    return matched_records


def is_contact_exempt_from_fog_of_war(
    contact_obj: dict[str, Any],
    *,
    session_id: int | None = None,
    party_npc_keys: set[str] | None = None,
    kin_npc_keys: set[str] | None = None,
    romantic_npc_keys: set[str] | None = None,
) -> tuple[bool, bool]:
    """Returns (exempt_basic_dossier, exempt_intimate_dossier)."""
    c = contact_obj or {}
    nid = db.canon_social_npc_id(c.get("npc_id") or c.get("name") or "")
    basic = c.get("basic_info") if isinstance(c.get("basic_info"), dict) else {}
    rel_role = str(basic.get("relationship_to_player") or "").strip().lower()
    score = int(c.get("relationship_score") or 0)
    track = str(c.get("track") or "").strip().lower()

    is_kin = bool(
        (kin_npc_keys and nid in kin_npc_keys)
        or basic.get("is_player_kin")
        or basic.get("is_household_member")
        or any(k in rel_role for k in ("sister", "brother", "mother", "father", "sibling", "parent", "cousin", "spouse", "wife", "husband"))
    )

    if session_id and nid and not is_kin:
        try:
            ex_sets = db.get_player_fow_exemption_sets(int(session_id))
            is_kin = is_kin or (nid in ex_sets.get("kin_npc_keys", set()))
        except Exception:
            pass

    # Only starting household/kin keep basic profile visible; intimate prefs require natural mention/inquiry/action
    return bool(is_kin), False


INTIMATE_DISCOVERY_CATEGORIES: tuple[str, ...] = (
    "sensitive_spot",
    "desire",
    "kink",
    "turn_off",
    "act_pref",
    "undergarment",
    "openness",
)

_INTIMATE_CATEGORY_PILL_KEY: dict[str, str] = {
    "sensitive_spot": "sensitive_spot_unlocked",
    "desire": "desire_unlocked",
    "kink": "kink_unlocked",
    "turn_off": "turn_off_unlocked",
    "act_pref": "act_pref_unlocked",
    "undergarment": "undergarment_unlocked",
    "openness": "openness_unlocked",
}


def build_intimate_discovery_pills(
    new_discoveries: list[dict[str, Any]] | None,
    lang: str = "en",
) -> list[str]:
    """Builds concise player-facing pills from newly recorded intimate dossier discoveries.

    1-2 discoveries emit individual category pills; 3+ bundle into one summary pill.
    """
    rows = [
        d for d in (new_discoveries or [])
        if isinstance(d, dict) and str(d.get("fact_category") or "").strip().lower() in _INTIMATE_CATEGORY_PILL_KEY
    ]
    if not rows:
        return []

    seen: set[tuple[str, str]] = set()
    deduped: list[dict[str, Any]] = []
    for r in rows:
        cat = str(r.get("fact_category") or "").strip().lower()
        val = str(r.get("fact_value") or r.get("fact_key") or "").strip()
        if not val or val == "*":
            continue
        sig = (cat, val.lower())
        if sig in seen:
            continue
        seen.add(sig)
        deduped.append({"category": cat, "value": val})

    if not deduped:
        return []

    eff_lang = locales.normalize_social_lang(lang)
    import localization as _loc_pills
    from mechanics.intimacy.preferences import resolve_preference_id as _res_pid_pills

    def _loc_pref_detail(cat: str, raw_val: str) -> str:
        if cat in ("desire", "kink", "turn_off", "act_pref"):
            _pid = _res_pid_pills(raw_val)
            if _pid:
                return _loc_pills.translate_intimate_preference(_pid, eff_lang) or raw_val
        return raw_val

    if len(deduped) <= 2:
        pills: list[str] = []
        for item in deduped:
            pk = _INTIMATE_CATEGORY_PILL_KEY[item["category"]]
            pills.append(locales.format_feedback_pill(pk, _loc_pref_detail(item["category"], item["value"]), lang=eff_lang))
        return pills

    preview = ", ".join(_loc_pref_detail(item["category"], item["value"]) for item in deduped[:2])
    detail = f"{preview} (+{len(deduped) - 2})" if len(deduped) > 2 else preview
    return [locales.format_feedback_pill("intimate_insights_bundle", detail, lang=eff_lang)]


def extract_discovered_body_prefs(disc_rows: list[dict[str, Any]] | None) -> set[str]:
    """Extract normalized canonical keys and display values for discovered `body_pref` records."""
    found: set[str] = set()
    for d in (disc_rows or ()):
        if not isinstance(d, dict) or str(d.get("fact_category") or "").strip().lower() != "body_pref":
            continue
        fval = str(d.get("fact_value") or "").strip().lower()
        if fval:
            found.add(fval)
        fkey = str(d.get("fact_key") or "").strip().lower()
        if fkey.startswith("body_pref:") and ":" in fkey:
            suffix = fkey.split(":", 1)[1].strip()
            if suffix:
                found.add(suffix)
    return found


def apply_fog_of_war_to_enriched_contact(
    enriched_contact: dict[str, Any],
    *,
    session_id: int | None = None,
    character_id: int = 0,
    preloaded_discoveries: list[dict[str, Any]] | None = None,
    lang: str = "en",
    party_npc_keys: set[str] | None = None,
    kin_npc_keys: set[str] | None = None,
    romantic_npc_keys: set[str] | None = None,
    is_nsfw: bool | None = None,
) -> dict[str, Any]:
    """Masks unrevealed Traits, Likes, Dislikes, Schedule, and Intimate fields with '???' unless discovered or exempt."""
    c = dict(enriched_contact or {})
    if c.get("debug_revealed"):
        return c
    # Never expose unmasked debug_profile over HTTP when debug mode is disabled
    c.pop("debug_profile", None)

    sid = int(session_id or c.get("session_id") or 0)
    cid = int(character_id or c.get("character_id") or 0)
    nid = db.canon_social_npc_id(c.get("npc_id") or c.get("name") or "")

    exempt_basic, exempt_intimate = is_contact_exempt_from_fog_of_war(
        c,
        session_id=sid if (party_npc_keys is None and kin_npc_keys is None and romantic_npc_keys is None) else None,
        party_npc_keys=party_npc_keys,
        kin_npc_keys=kin_npc_keys,
        romantic_npc_keys=romantic_npc_keys,
    )

    disc_rows = (
        preloaded_discoveries
        if preloaded_discoveries is not None
        else (db.get_contact_dossier_discoveries(sid, cid, nid) if (sid and nid) else [])
    )

    wildcards = {
        d["fact_category"]
        for d in disc_rows
        if str(d.get("fact_key") or "").endswith(":*") or str(d.get("fact_value") or "") == "*"
    }
    known_traits = {str(d["fact_value"]).strip().lower() for d in disc_rows if d.get("fact_category") == "trait"}
    known_likes = {str(d["fact_value"]).strip().lower() for d in disc_rows if d.get("fact_category") == "like"}
    known_dislikes = {str(d["fact_value"]).strip().lower() for d in disc_rows if d.get("fact_category") == "dislike"}
    discovered_body_prefs = extract_discovered_body_prefs(disc_rows)
    discovered_intimate: dict[str, set[str]] = {cat: set() for cat in INTIMATE_DISCOVERY_CATEGORIES}
    for _dr in disc_rows:
        if not isinstance(_dr, dict):
            continue
        _fcat = str(_dr.get("fact_category") or "").strip().lower()
        _fval = str(_dr.get("fact_value") or _dr.get("fact_key") or "").strip()
        if _fcat in discovered_intimate and _fval:
            discovered_intimate[_fcat].add(_fval)
    any_intimate_disc = any(bool(v) for v in discovered_intimate.values())
    sched_known = exempt_basic or ("schedule" in wildcards) or any(d.get("fact_category") == "schedule" for d in disc_rows)
    intimate_known = exempt_intimate or ("intimate" in wildcards) or any(d.get("fact_category") == "intimate" for d in disc_rows)
    if is_nsfw is not None:
        _is_nsfw_fow = bool(is_nsfw)
    elif "is_nsfw" in c and c.get("is_nsfw") is not None:
        _is_nsfw_fow = bool(c.get("is_nsfw"))
    elif c.get("scenario"):
        from content.scenario_data import is_nsfw_scenario as _is_nsfw_scen_fow
        _is_nsfw_fow = bool(_is_nsfw_scen_fow(str(c.get("scenario"))))
    elif sid:
        _sess_fow = db.get_session(sid)
        if isinstance(_sess_fow, dict) and _sess_fow:
            from content.scenario_data import is_nsfw_scenario as _is_nsfw_scen_fow
            _is_nsfw_fow = bool(
                _is_nsfw_scen_fow(str(_sess_fow.get("scenario") or ""))
                or ("nsfw" in str(_sess_fow.get("tags") or "").lower())
            )
        else:
            _is_nsfw_fow = False
    else:
        _is_nsfw_fow = False
    from mechanics.characters.rosters.roster_tags import is_child_record as _is_child_fow_contact

    if _is_child_fow_contact(c, scen_key=str(c.get("scenario") or "")):
        _is_nsfw_fow = False
    c["is_nsfw"] = bool(_is_nsfw_fow)
    _rf_pre_fow = c.get("revealed_flags") if isinstance(c.get("revealed_flags"), dict) else {}
    _app_pre_fow = c.get("appearance") if isinstance(c.get("appearance"), dict) else {}
    openness_unlocked = bool(
        _is_nsfw_fow
        and (
            intimate_known
            or ("openness" in wildcards)
            or bool(discovered_intimate.get("openness"))
            or bool(_rf_pre_fow.get("openness_revealed"))
            or bool(c.get("openness_revealed"))
            or bool(_app_pre_fow.get("openness_revealed"))
        )
    )
    from mechanics.intimacy.constants import GENERAL_BODY_PREFERENCE_KEYS, INTIMATE_BODY_PREFERENCE_KEYS
    bp_full_unlocked = bool(
        intimate_known
        or ("body_pref" in wildcards)
        or bool(_rf_pre_fow.get("body_preferences_revealed"))
        or bool(c.get("body_preferences_revealed"))
        or bool(_app_pre_fow.get("body_preferences_revealed"))
    )
    def _is_bp_key_visible(raw_k: Any, *, intimate_only: bool = False) -> bool:
        lk = str(raw_k or "").strip().lower()
        if not lk:
            return False
        if intimate_only and lk not in INTIMATE_BODY_PREFERENCE_KEYS:
            return False
        if bp_full_unlocked or lk in discovered_body_prefs:
            return True
        if (not intimate_only) and exempt_basic and lk in GENERAL_BODY_PREFERENCE_KEYS:
            return True
        return False

    slot_mask = locales.get_masked_placeholder("slot", lang=lang)
    sched_mask = locales.get_masked_placeholder("schedule", lang=lang)

    def _mask_list(items: list[Any], known_set: set[str], cat_wildcard: str) -> list[str]:
        if exempt_basic or (cat_wildcard in wildcards):
            return [str(x) for x in items if str(x).strip()]
        masked_out: list[str] = []
        for raw_item in items:
            s_val = str(raw_item or "").strip()
            if not s_val:
                continue
            s_low = s_val.lower()
            s_core = re.sub(r"^(likes|dislikes|prefers|loves|enjoys|hates|fears|avoids)\s+", "", s_low).strip()
            if s_low in known_set or any(s_core and (s_core == k or s_core in k or k in s_low) for k in known_set):
                masked_out.append(s_val)
            else:
                masked_out.append(slot_mask)
        return masked_out or [slot_mask]

    c["unlocked_traits"] = _mask_list(list(c.get("unlocked_traits") or c.get("traits") or []), known_traits, "trait")
    c["traits"] = list(c["unlocked_traits"])
    c["preferences"] = _mask_list(list(c.get("preferences") or []), known_likes, "like")
    c["dislikes"] = _mask_list(list(c.get("dislikes") or []), known_dislikes, "dislike")
    c["schedule_revealed"] = bool(sched_known)
    if not sched_known:
        c["known_schedule"] = sched_mask
        if "schedule_summary" in c:
            c["schedule_summary"] = sched_mask
        if isinstance(c.get("basic_info"), dict) and (
            "known_schedule" in c["basic_info"] or "schedule_summary" in c["basic_info"]
        ):
            c["basic_info"] = dict(c["basic_info"])
            if "known_schedule" in c["basic_info"]:
                c["basic_info"]["known_schedule"] = sched_mask
            if "schedule_summary" in c["basic_info"]:
                c["basic_info"]["schedule_summary"] = sched_mask

    for _raw_json_k in (
        "unlocked_traits_json",
        "preferences_json",
        "appearance_json",
        "intimate_profile_json",
        "intimate_memories_json",
        "rel_history_json",
    ):
        c.pop(_raw_json_k, None)

    c["intimate_dossier_revealed"] = bool(intimate_known) if _is_nsfw_fow else False
    _chem_already_scoped = bool(c.pop("_enriched_chemistry_scoped", False))
    if not _is_nsfw_fow:
        c["past_intimate_history"] = ""
        c["past_intimate_entries"] = []
        c["intimate_memories"] = []
        c["intimate_profile"] = {}
        c["intimate_sections"] = {}
        c["intimate_structured"] = {}
        c["intimate_chemistry"] = {}
        c["shared_intimacy_stats"] = {}
        if isinstance(c.get("appearance"), dict):
            scrubbed_sfw_app = dict(c["appearance"])
            for _sfw_app_k in (
                "anatomy", "experience", "undergarments", "bra", "underwear",
                "breast_size", "penis_size", "asset_texture", "rear_size", "rear_texture",
                "intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                "virginity_intercourse", "virginity_oral", "virginity_manual", "virginity_anal",
                "intimate_demeanor", "intimate_dynamic", "erotic_openness", "openness",
                "sensitive_spots", "erogenous_zones", "turn_ons", "turn_offs",
                "fetishes", "kinks", "desires_and_kinks",
                "act_likes", "act_dislikes", "favorite_acts", "disliked_acts", "intimate_preferences",
                "intimate_memories", "past_intimate_history", "past_intimate_entries",
                "intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed",
                "anal_revealed", "demeanor_revealed", "dynamic_revealed", "openness_revealed",
                "sensitive_spots_revealed", "turn_ons_revealed", "turn_offs_revealed",
                "fetishes_revealed", "act_preferences_revealed", "underwear_revealed", "all_revealed",
            ):
                scrubbed_sfw_app.pop(_sfw_app_k, None)
            if discovered_body_prefs or bp_full_unlocked or exempt_basic:
                if isinstance(scrubbed_sfw_app.get("body_likes"), list):
                    scrubbed_sfw_app["body_likes"] = [
                        k for k in scrubbed_sfw_app["body_likes"]
                        if str(k).strip().lower() in GENERAL_BODY_PREFERENCE_KEYS
                        and _is_bp_key_visible(k, intimate_only=False)
                    ]
                if isinstance(scrubbed_sfw_app.get("body_dislikes"), list):
                    scrubbed_sfw_app["body_dislikes"] = [
                        k for k in scrubbed_sfw_app["body_dislikes"]
                        if str(k).strip().lower() in GENERAL_BODY_PREFERENCE_KEYS
                        and _is_bp_key_visible(k, intimate_only=False)
                    ]
                if not bp_full_unlocked:
                    scrubbed_sfw_app.pop("body_preferences_revealed", None)
            else:
                scrubbed_sfw_app.pop("body_likes", None)
                scrubbed_sfw_app.pop("body_dislikes", None)
                scrubbed_sfw_app.pop("body_preferences_revealed", None)
            c["appearance"] = scrubbed_sfw_app
    elif not intimate_known:
        c["past_intimate_history"] = ""
        c["past_intimate_entries"] = []
        c["intimate_memories"] = []
        c["intimate_profile"] = {}
        if not int((c.get("shared_intimacy_stats") or {}).get("shared_encounters") or 0):
            c["shared_intimacy_stats"] = {}

        if not _chem_already_scoped:
            try:
                from mechanics.intimacy import build_intimate_chemistry_summary
                c["intimate_chemistry"] = build_intimate_chemistry_summary(
                    c,
                    intimate_unlocked=False,
                    revealed_flags=c.get("revealed_flags") if isinstance(c.get("revealed_flags"), dict) else None,
                    discovered_intimate=discovered_intimate,
                    discovered_body_prefs=discovered_body_prefs,
                    is_nsfw=_is_nsfw_fow,
                    openness_unlocked=openness_unlocked,
                )
            except Exception:
                c["intimate_chemistry"] = {}

        if _is_nsfw_fow and isinstance(c.get("intimate_structured"), dict) and c["intimate_structured"]:
            from mechanics.intimacy import strip_internal_item_tags

            def _disc_norm(cat_k: str) -> set[str]:
                return {
                    strip_internal_item_tags(str(x)).lower()
                    for x in (discovered_intimate.get(cat_k) or set())
                    if str(x).strip()
                }

            _ds_spots = _disc_norm("sensitive_spot")
            _ds_des = _disc_norm("desire")
            _ds_kink = _disc_norm("kink")
            _ds_to = _disc_norm("turn_off")
            _ds_act = _disc_norm("act_pref")
            _ds_und = _disc_norm("undergarment")
            _rf_fow = c.get("revealed_flags") if isinstance(c.get("revealed_flags"), dict) else {}

            def _mask_struct_items(items_raw: Any, known_s: set[str], full_flag: str, keep_curious: bool = False) -> list[dict[str, Any]]:
                if not isinstance(items_raw, list):
                    return []
                is_full = bool(_rf_fow.get(full_flag))
                out_list: list[dict[str, Any]] = []
                for it in items_raw:
                    if not isinstance(it, dict):
                        continue
                    lbl = strip_internal_item_tags(str(it.get("label") or "")).strip()
                    was_masked = bool(it.get("masked")) or lbl in ("", "???")
                    if not was_masked and (is_full or lbl.lower() in known_s):
                        entry = {"label": lbl, "masked": False}
                        if keep_curious:
                            entry["curious"] = bool(it.get("curious"))
                        out_list.append(entry)
                    else:
                        entry = {"label": "???", "masked": True}
                        if keep_curious:
                            entry["curious"] = False
                        out_list.append(entry)
                return out_list

            st_in = dict(c["intimate_structured"])
            _in_open = st_in.get("openness") if isinstance(st_in.get("openness"), dict) else {}
            _in_comfort = st_in.get("with_you_comfort") if isinstance(st_in.get("with_you_comfort"), dict) else None
            _in_contrast = st_in.get("openness_contrast") if isinstance(st_in.get("openness_contrast"), dict) else None
            _dem_dyn_both = bool(_rf_fow.get("demeanor_revealed") and _rf_fow.get("dynamic_revealed"))
            _raw_app_pre = c.get("appearance") if isinstance(c.get("appearance"), dict) else {}
            _raw_open_pre = _raw_app_pre.get("erotic_openness") or _raw_app_pre.get("openness")
            if _raw_open_pre in (None, ""):
                for _dr_op in reversed(disc_rows):
                    if isinstance(_dr_op, dict) and str(_dr_op.get("fact_category") or "").strip().lower() == "openness":
                        _fk_op = str(_dr_op.get("fact_key") or "").strip()
                        _raw_open_pre = (
                            _fk_op.split(":", 1)[1].strip()
                            if ":" in _fk_op
                            else str(_dr_op.get("fact_value") or "").strip()
                        )
                        if _raw_open_pre:
                            break
            _st_open_out: dict[str, Any] = {"tier": "", "label": "???", "masked": True}
            if openness_unlocked:
                if _in_open and not _in_open.get("masked"):
                    _st_open_out = dict(_in_open, masked=False)
                elif _raw_open_pre not in (None, ""):
                    from mechanics.intimacy import get_erotic_openness_label, normalize_openness_tier
                    _op_t_fow = normalize_openness_tier(_raw_open_pre)
                    _st_open_out = {
                        "tier": _op_t_fow,
                        "label": get_erotic_openness_label(_raw_open_pre),
                        "masked": False,
                    }
            _eff_comfort_out = None
            if openness_unlocked and not _st_open_out.get("masked"):
                if isinstance(_in_comfort, dict):
                    _eff_comfort_out = dict(_in_comfort)
                elif _raw_open_pre not in (None, "") or _st_open_out.get("tier"):
                    from mechanics.intimacy import compute_with_you_comfort
                    _sh_fow = len(c.get("gameplay_intimate_events") or []) or int(
                        (c.get("shared_intimacy_stats") or {}).get("shared_encounters") or 0
                    )
                    _c_inf_fow = compute_with_you_comfort(
                        _raw_open_pre or _st_open_out.get("tier") or "moderate",
                        relationship_score=int(c.get("relationship_score", c.get("score", 0)) or 0),
                        relationship_track=str(
                            c.get("relationship_track")
                            or c.get("track")
                            or ("romantic" if int(c.get("relationship_score", c.get("score", 0)) or 0) >= 100 else "platonic")
                        ),
                        shared_intimate_count=_sh_fow,
                        is_hostile=(str(c.get("disposition") or "").strip().lower() == "hostile"),
                        attentive_matches=len(_ds_des | _ds_kink | _ds_act | _ds_to),
                    )
                    if _c_inf_fow.get("show_badge"):
                        _eff_comfort_out = {
                            "stage": _c_inf_fow["stage"],
                            "badge_key": _c_inf_fow["badge_key"],
                            "badge_label": _c_inf_fow["badge_label"],
                        }
            _eff_contrast_out = None
            if _dem_dyn_both and not _st_open_out.get("masked"):
                if isinstance(_in_contrast, dict) and _in_contrast:
                    _eff_contrast_out = dict(_in_contrast)
                else:
                    try:
                        from mechanics.intimacy import resolve_openness_contrast
                        _sh_cont_fow = len(c.get("gameplay_intimate_events") or []) or int(
                            (c.get("shared_intimacy_stats") or {}).get("shared_encounters") or 0
                        )
                        _dyn_lines_raw = (c.get("intimate_sections") or {}).get("dynamic") or []
                        _dem_str_fow = str(_raw_app_pre.get("intimate_demeanor") or "")
                        _dyn_str_fow = str(_raw_app_pre.get("intimate_dynamic") or "")
                        for _dl_f in _dyn_lines_raw:
                            _dls = str(_dl_f or "")
                            if "**Demeanor**" in _dls and ":" in _dls and not _dem_str_fow:
                                _dem_str_fow = _dls.split(":", 1)[1].strip()
                            elif "**Dynamic**" in _dls and ":" in _dls and not _dyn_str_fow:
                                _dyn_str_fow = _dls.split(":", 1)[1].strip()
                        _ic_fow = str(_raw_app_pre.get("intercourse_experience") or _raw_app_pre.get("predetermined_intercourse") or "").strip().lower()
                        _c_cont_fow = resolve_openness_contrast(
                            _raw_open_pre or _st_open_out.get("tier") or "moderate",
                            _dem_str_fow,
                            _dyn_str_fow,
                            intercourse_experience=_ic_fow,
                            shared_intimate_count=_sh_cont_fow,
                            comfort_stage=(_eff_comfort_out or {}).get("stage", ""),
                        )
                        if isinstance(_c_cont_fow, dict) and _c_cont_fow.get("archetype"):
                            _eff_contrast_out = _c_cont_fow
                    except Exception:
                        _eff_contrast_out = None
            st_out: dict[str, Any] = {
                "anatomy": dict(st_in["anatomy"]) if isinstance(st_in.get("anatomy"), dict) else None,
                "experience": [dict(x) for x in st_in["experience"] if isinstance(x, dict)] if isinstance(st_in.get("experience"), list) else None,
                "openness": _st_open_out,
                "with_you_comfort": _eff_comfort_out,
                "openness_contrast": _eff_contrast_out,
                "sensitive_spots": _mask_struct_items(st_in.get("sensitive_spots"), _ds_spots, "sensitive_spots_revealed"),
                "desires": _mask_struct_items(st_in.get("desires"), _ds_des, "turn_ons_revealed"),
                "turn_offs": _mask_struct_items(st_in.get("turn_offs"), _ds_to, "turn_offs_revealed"),
                "act_likes": _mask_struct_items(st_in.get("act_likes"), _ds_act, "act_preferences_revealed", keep_curious=True),
                "act_dislikes": _mask_struct_items(st_in.get("act_dislikes"), _ds_act, "act_preferences_revealed"),
                "body_likes": [
                    k for k in (st_in.get("body_likes") or [])
                    if _is_bp_key_visible(k, intimate_only=True)
                ],
                "body_dislikes": [
                    k for k in (st_in.get("body_dislikes") or [])
                    if _is_bp_key_visible(k, intimate_only=True)
                ],
            }
            raw_ak = st_in.get("active_kink")
            if isinstance(raw_ak, dict):
                ak_lbl = strip_internal_item_tags(str(raw_ak.get("label") or "")).strip()
                if not raw_ak.get("masked") and ak_lbl and ak_lbl != "???":
                    _ak_parts = [p.strip() for p in ak_lbl.split(",") if p.strip() and p.strip() != "???"]
                    _ak_has_hid = "???" in ak_lbl
                    if _rf_fow.get("fetishes_revealed"):
                        st_out["active_kink"] = {"label": ", ".join(_ak_parts) or ak_lbl, "masked": False}
                    else:
                        from mechanics.intimacy.preferences import resolve_preference_id as _res_pid_ak
                        _ds_kink_ids = {_res_pid_ak(x) for x in _ds_kink if _res_pid_ak(x)}
                        _vis_ak_p = [
                            p for p in _ak_parts
                            if p.lower() in _ds_kink
                            or ((_res_pid_ak(p) or "") and _res_pid_ak(p) in _ds_kink_ids)
                        ]
                        _any_hid_ak = _ak_has_hid or (len(_vis_ak_p) < len(_ak_parts))
                        if _vis_ak_p:
                            st_out["active_kink"] = {
                                "label": ", ".join(_vis_ak_p + (["???"] if _any_hid_ak else [])),
                                "masked": False,
                            }
                        else:
                            st_out["active_kink"] = {"label": "???", "masked": True}
                else:
                    st_out["active_kink"] = {"label": "???", "masked": True}
            else:
                st_out["active_kink"] = None

            raw_u = st_in.get("undergarments") if isinstance(st_in.get("undergarments"), dict) else {}
            u_bra = str(raw_u.get("bra") or "").strip()
            u_und = str(raw_u.get("underwear") or "").strip()
            bra_ok = bool(_rf_fow.get("underwear_revealed") or (not raw_u.get("bra_masked") and ("bra" in _ds_und or (u_bra and u_bra.lower() in _ds_und))))
            und_ok = bool(_rf_fow.get("underwear_revealed") or (not raw_u.get("underwear_masked") and ("underwear" in _ds_und or (u_und and u_und.lower() in _ds_und))))
            st_out["undergarments"] = {
                "bra": u_bra if (bra_ok and u_bra and u_bra != "???") else ("???" if u_bra else ""),
                "bra_masked": bool(u_bra and not (bra_ok and u_bra != "???")),
                "underwear": u_und if (und_ok and u_und and u_und != "???") else "???",
                "underwear_masked": not bool(und_ok and u_und and u_und != "???"),
            }
            raw_prefs_in = st_in.get("preferences") if isinstance(st_in.get("preferences"), dict) else None
            if raw_prefs_in is not None:
                from mechanics.intimacy.preferences import resolve_preference_id as _res_pid_fow
                _disc_pref_union = _ds_des | _ds_kink | _ds_act | _ds_to

                def _pref_known(it_p: dict[str, Any], full_flags: tuple[str, ...]) -> bool:
                    if any(bool(_rf_fow.get(ff)) for ff in full_flags):
                        return True
                    pid_p = str(it_p.get("id") or _res_pid_fow(it_p.get("label")) or "").strip().lower()
                    lbl_p = strip_internal_item_tags(str(it_p.get("label") or "")).strip().lower()
                    return bool((pid_p and pid_p in _disc_pref_union) or (lbl_p and lbl_p in _disc_pref_union))

                _likes_fow: list[dict[str, Any]] = []
                for _it_l in raw_prefs_in.get("likes") or []:
                    if not isinstance(_it_l, dict):
                        continue
                    _is_body_l = bool(_it_l.get("is_body") or _it_l.get("domain") == "body")
                    _lbl_l = strip_internal_item_tags(str(_it_l.get("label") or "")).strip()
                    _was_m_l = bool(_it_l.get("masked")) or _lbl_l in ("", "???")
                    if _is_body_l:
                        _b_key_l = str(_it_l.get("id") or "").strip().lower()
                        if _b_key_l not in INTIMATE_BODY_PREFERENCE_KEYS:
                            continue
                        _b_ok_l = _is_bp_key_visible(_b_key_l, intimate_only=True)
                        if not _was_m_l and _b_ok_l:
                            _likes_fow.append({
                                "id": _b_key_l,
                                "label": _lbl_l,
                                "domain": "body",
                                "is_body": True,
                                "is_kink": False,
                                "curious": False,
                                "masked": False,
                            })
                        else:
                            _likes_fow.append({
                                "id": "",
                                "label": "???",
                                "domain": "body",
                                "is_body": True,
                                "is_kink": False,
                                "curious": False,
                                "masked": True,
                            })
                        continue
                    _flags_l = ("fetishes_revealed",) if _it_l.get("is_kink") else (
                        ("act_preferences_revealed",) if _it_l.get("domain") == "acts_positions" else ("turn_ons_revealed",)
                    )
                    if not _was_m_l and _pref_known(_it_l, _flags_l):
                        _likes_fow.append({
                            "id": str(_it_l.get("id") or ""),
                            "label": _lbl_l,
                            "domain": str(_it_l.get("domain") or "touch_foreplay"),
                            "is_kink": bool(_it_l.get("is_kink")),
                            "curious": bool(_it_l.get("curious")),
                            "masked": False,
                        })
                    else:
                        _likes_fow.append({
                            "id": "",
                            "label": "???",
                            "domain": str(_it_l.get("domain") or "touch_foreplay"),
                            "is_kink": bool(_it_l.get("is_kink")),
                            "curious": False,
                            "masked": True,
                        })

                _limits_fow: list[dict[str, Any]] = []
                for _it_m in raw_prefs_in.get("limits") or []:
                    if not isinstance(_it_m, dict):
                        continue
                    _is_body_m = bool(_it_m.get("is_body") or _it_m.get("domain") == "body")
                    _lbl_m = strip_internal_item_tags(str(_it_m.get("label") or "")).strip()
                    _was_m_m = bool(_it_m.get("masked")) or _lbl_m in ("", "???")
                    if _is_body_m:
                        _b_key_m = str(_it_m.get("id") or "").strip().lower()
                        if _b_key_m not in INTIMATE_BODY_PREFERENCE_KEYS:
                            continue
                        _b_ok_m = _is_bp_key_visible(_b_key_m, intimate_only=True)
                        if not _was_m_m and _b_ok_m:
                            _limits_fow.append({
                                "id": _b_key_m,
                                "label": _lbl_m,
                                "domain": "body",
                                "is_body": True,
                                "severity": "dislike",
                                "masked": False,
                            })
                        else:
                            _limits_fow.append({
                                "id": "",
                                "label": "???",
                                "domain": "body",
                                "is_body": True,
                                "severity": "dislike",
                                "masked": True,
                            })
                        continue
                    _flags_m = ("turn_offs_revealed",) if str(_it_m.get("domain") or "") == "dealbreakers" else ("act_preferences_revealed", "turn_offs_revealed")
                    if not _was_m_m and _pref_known(_it_m, _flags_m):
                        _limits_fow.append({
                            "id": str(_it_m.get("id") or ""),
                            "label": _lbl_m,
                            "domain": str(_it_m.get("domain") or "dealbreakers"),
                            "severity": "dislike",
                            "masked": False,
                        })
                    else:
                        _limits_fow.append({
                            "id": "",
                            "label": "???",
                            "domain": str(_it_m.get("domain") or "dealbreakers"),
                            "severity": "dislike",
                            "masked": True,
                        })
                st_out["preferences"] = {"likes": _likes_fow, "limits": _limits_fow}

            c["intimate_structured"] = st_out

        if not _is_nsfw_fow and isinstance(c.get("intimate_structured"), dict):
            c["intimate_structured"] = {}

        masked_intimate_line = f"• {locales.get_masked_placeholder('intimate', lang=lang)}"
        if _is_nsfw_fow and isinstance(c.get("intimate_sections"), dict) and c["intimate_sections"]:
            masked_sections: dict[str, Any] = {
                k: [masked_intimate_line]
                for k in c["intimate_sections"]
            }
            if discovered_body_prefs or bp_full_unlocked:
                st_bp = c.get("intimate_structured") if isinstance(c.get("intimate_structured"), dict) else None
                preserved_bp: list[str] = []
                if st_bp is not None:
                    _bp_fow_labels = {
                        "smaller_bb": "Smaller Breasts",
                        "bigger_bb": "Bigger Breasts",
                        "smaller_ass": "Smaller Rear",
                        "bigger_ass": "Bigger Rear",
                    }
                    _bp_likes_vis = [_bp_fow_labels[k] for k in (st_bp.get("body_likes") or []) if k in _bp_fow_labels]
                    _bp_dislikes_vis = [_bp_fow_labels[k] for k in (st_bp.get("body_dislikes") or []) if k in _bp_fow_labels]
                    _bp_seg: list[str] = []
                    if _bp_likes_vis:
                        _bp_seg.append("Likes " + ", ".join(_bp_likes_vis))
                    if _bp_dislikes_vis:
                        _bp_seg.append("Dislikes " + ", ".join(_bp_dislikes_vis))
                    if _bp_seg:
                        preserved_bp = [f"• **Body Preferences**: {'; '.join(_bp_seg)}"]
                else:
                    orig_desires = c["intimate_sections"].get("desires_and_turn_offs") or []
                    preserved_bp = [
                        str(line)
                        for line in orig_desires
                        if isinstance(line, str) and "Body Preferences" in line
                    ]
                if preserved_bp:
                    masked_sections["desires_and_turn_offs"] = preserved_bp + [masked_intimate_line]
            if any_intimate_disc and isinstance(c.get("intimate_structured"), dict):
                st_sec = c["intimate_structured"]
                vis_sp = [x["label"] for x in (st_sec.get("sensitive_spots") or []) if not x.get("masked")]
                if vis_sp:
                    has_hid_sp = any(x.get("masked") for x in (st_sec.get("sensitive_spots") or []))
                    masked_sections["sensitive_spots"] = [
                        f"• **Sensitive Spots**: {', '.join(vis_sp + (['???'] if has_hid_sp else []))}"
                    ]
                vis_des = [x["label"] for x in (st_sec.get("desires") or []) if not x.get("masked")]
                ak_sec = st_sec.get("active_kink")
                if isinstance(ak_sec, dict) and not ak_sec.get("masked") and ak_sec.get("label"):
                    vis_des.append(ak_sec["label"])
                vis_to = [x["label"] for x in (st_sec.get("turn_offs") or []) if not x.get("masked")]
                if vis_des or vis_to:
                    des_lines_p = list(masked_sections.get("desires_and_turn_offs") or [])
                    des_lines_p = [l for l in des_lines_p if "Body Preferences" in l]
                    if vis_des:
                        des_lines_p.insert(0, f"• **Desires & Kinks**: {', '.join(vis_des + (['???'] if any(x.get('masked') for x in (st_sec.get('desires') or [])) else []))}")
                    elif st_sec.get("desires") or st_sec.get("active_kink"):
                        des_lines_p.insert(0, f"• **Desires & Kinks**: {slot_mask}")
                    if vis_to:
                        des_lines_p.append(f"• **Turn-Offs**: {', '.join(vis_to + (['???'] if any(x.get('masked') for x in (st_sec.get('turn_offs') or [])) else []))}")
                    elif st_sec.get("turn_offs"):
                        des_lines_p.append(f"• **Turn-Offs**: {slot_mask}")
                    if des_lines_p:
                        masked_sections["desires_and_turn_offs"] = des_lines_p
                vis_al = [x["label"] for x in (st_sec.get("act_likes") or []) if not x.get("masked")]
                vis_ad = [x["label"] for x in (st_sec.get("act_dislikes") or []) if not x.get("masked")]
                if vis_al or vis_ad:
                    act_lines_p = []
                    if vis_al:
                        act_lines_p.append(f"• **Preferred / Likes**: {', '.join(vis_al + (['???'] if any(x.get('masked') for x in (st_sec.get('act_likes') or [])) else []))}")
                    elif st_sec.get("act_likes"):
                        act_lines_p.append(f"• **Preferred / Likes**: {slot_mask}")
                    if vis_ad:
                        act_lines_p.append(f"• **Aversions / Dislikes**: {', '.join(vis_ad + (['???'] if any(x.get('masked') for x in (st_sec.get('act_dislikes') or [])) else []))}")
                    elif st_sec.get("act_dislikes"):
                        act_lines_p.append(f"• **Aversions / Dislikes**: {slot_mask}")
                    masked_sections["act_preferences"] = act_lines_p
                u_sec = st_sec.get("undergarments") if isinstance(st_sec.get("undergarments"), dict) else {}
                if (u_sec.get("bra") and not u_sec.get("bra_masked")) or (u_sec.get("underwear") and not u_sec.get("underwear_masked")):
                    u_lines_p = []
                    if u_sec.get("bra"):
                        u_lines_p.append(f"• **Bra**: {u_sec['bra'] if not u_sec.get('bra_masked') else slot_mask}")
                    u_lines_p.append(f"• **Underwear**: {u_sec['underwear'] if not u_sec.get('underwear_masked') else slot_mask}")
                    masked_sections["undergarments"] = u_lines_p
            _rf_dyn = c.get("revealed_flags") if isinstance(c.get("revealed_flags"), dict) else {}
            _orig_dyn_lines = [str(x) for x in (c["intimate_sections"].get("dynamic") or [])]
            _dem_rev_line = next((l for l in _orig_dyn_lines if "**Demeanor**" in l), "") if _rf_dyn.get("demeanor_revealed") else ""
            _dyn_rev_line = next((l for l in _orig_dyn_lines if "**Dynamic**" in l), "") if _rf_dyn.get("dynamic_revealed") else ""
            _st_open_sec = c["intimate_structured"].get("openness") if isinstance(c.get("intimate_structured"), dict) else None
            _st_comf_sec = c["intimate_structured"].get("with_you_comfort") if isinstance(c.get("intimate_structured"), dict) else None
            _has_open_line = bool(
                openness_unlocked
                and isinstance(_st_open_sec, dict)
                and not _st_open_sec.get("masked")
                and _st_open_sec.get("label")
            )
            if _has_open_line or _dem_rev_line or _dyn_rev_line:
                if _has_open_line:
                    _open_sec_line = f"• **Openness**: {_st_open_sec['label']}"
                    if isinstance(_st_comf_sec, dict) and _st_comf_sec.get("badge_label"):
                        _open_sec_line += f" • **With-You Comfort**: {_st_comf_sec['badge_label']}"
                else:
                    _open_sec_line = f"• **Openness**: {slot_mask}"
                masked_sections["dynamic"] = [
                    _dem_rev_line or f"• **Demeanor**: {slot_mask}",
                    _dyn_rev_line or f"• **Dynamic**: {slot_mask}",
                    _open_sec_line,
                ]
            c["intimate_sections"] = masked_sections
        elif not _is_nsfw_fow and isinstance(c.get("intimate_sections"), dict):
            c["intimate_sections"] = {}
        if isinstance(c.get("appearance"), dict):
            scrubbed_app = dict(c["appearance"])
            _kept_open_val = (scrubbed_app.get("erotic_openness") or scrubbed_app.get("openness")) if openness_unlocked else None
            for _secret_k in (
                "anatomy", "experience",
                "intercourse_experience", "oral_experience", "manual_experience", "anal_experience",
                "intimate_demeanor", "intimate_dynamic", "erotic_openness", "openness",
                "bra", "underwear", "undergarments", "asset_texture", "rear_texture",
                "sensitive_spots", "erogenous_zones", "turn_ons", "turn_offs",
                "fetishes", "kinks", "desires_and_kinks",
                "act_likes", "act_dislikes", "favorite_acts", "disliked_acts", "intimate_preferences",
                "penis_size", "intimate_memories",
                "intimate_revealed", "intercourse_revealed", "oral_revealed", "manual_revealed",
                "anal_revealed", "demeanor_revealed", "dynamic_revealed", "openness_revealed",
                "sensitive_spots_revealed", "turn_ons_revealed", "turn_offs_revealed",
                "fetishes_revealed", "act_preferences_revealed", "underwear_revealed", "all_revealed",
            ):
                scrubbed_app.pop(_secret_k, None)
            if openness_unlocked:
                _open_tier_norm = ""
                if isinstance(c.get("intimate_structured"), dict):
                    _st_o_app = c["intimate_structured"].get("openness")
                    if isinstance(_st_o_app, dict) and not _st_o_app.get("masked"):
                        _open_tier_norm = str(_st_o_app.get("tier") or "").strip().lower()
                if not _open_tier_norm and _kept_open_val not in (None, ""):
                    from mechanics.intimacy import normalize_openness_tier
                    _open_tier_norm = normalize_openness_tier(_kept_open_val)
                if _open_tier_norm:
                    scrubbed_app["erotic_openness"] = _open_tier_norm
                    scrubbed_app["openness_revealed"] = True
            if scrubbed_app.get("breast_size"):
                from mechanics.intimacy.appearance import strip_asset_texture_from_size
                stripped_b = strip_asset_texture_from_size(str(scrubbed_app["breast_size"]), gender="female")
                if stripped_b:
                    scrubbed_app["breast_size"] = stripped_b
            if scrubbed_app.get("rear_size"):
                from mechanics.intimacy.appearance import strip_rear_texture_from_size
                stripped_r = strip_rear_texture_from_size(str(scrubbed_app["rear_size"]))
                if stripped_r:
                    scrubbed_app["rear_size"] = stripped_r
            if discovered_body_prefs or bp_full_unlocked or exempt_basic:
                if isinstance(scrubbed_app.get("body_likes"), list):
                    scrubbed_app["body_likes"] = [
                        k for k in scrubbed_app["body_likes"]
                        if _is_bp_key_visible(k, intimate_only=False)
                    ]
                if isinstance(scrubbed_app.get("body_dislikes"), list):
                    scrubbed_app["body_dislikes"] = [
                        k for k in scrubbed_app["body_dislikes"]
                        if _is_bp_key_visible(k, intimate_only=False)
                    ]
                if not bp_full_unlocked:
                    scrubbed_app.pop("body_preferences_revealed", None)
            else:
                scrubbed_app.pop("body_likes", None)
                scrubbed_app.pop("body_dislikes", None)
                scrubbed_app.pop("body_preferences_revealed", None)
            c["appearance"] = scrubbed_app
        if isinstance(c.get("revealed_flags"), dict):
            scrubbed_flags = dict(c["revealed_flags"])
            for _rf_k in list(scrubbed_flags.keys()):
                if _rf_k != "mannerisms_revealed":
                    scrubbed_flags.pop(_rf_k, None)
            c["revealed_flags"] = scrubbed_flags

    return c


_DUTY_ROLE_TOKENS: tuple[str, ...] = (
    "merchant",
    "shopkeeper",
    "vendor",
    "bartender",
    "innkeeper",
    "teacher",
    "professor",
    "faculty",
    "instructor",
    "clerk",
    "guard",
    "warden",
    "principal",
    "headmaster",
    "librarian",
)


def _is_duty_stationed_npc(
    target_scene_npc: dict[str, Any] | None,
    contact_obj: dict[str, Any] | None,
) -> bool:
    for ent in (target_scene_npc, contact_obj):
        if not isinstance(ent, dict):
            continue
        if ent.get("is_merchant") or ent.get("is_shopkeeper") or ent.get("is_faculty") or ent.get("is_vendor"):
            return True
        basic = ent.get("basic_info") if isinstance(ent.get("basic_info"), dict) else {}
        role_blob = " ".join(
            str(x or "")
            for x in (
                ent.get("role"),
                ent.get("occupation"),
                basic.get("role"),
                basic.get("occupation"),
            )
        ).lower()
        if any(tok in role_blob for tok in _DUTY_ROLE_TOKENS):
            return True
    return False


def _extract_player_char(party: list[Any] | None) -> dict[str, Any] | None:
    if not party:
        return None
    first = party[0]
    if isinstance(first, (tuple, list)) and first and isinstance(first[0], dict):
        return first[0]
    if isinstance(first, dict):
        return first
    return None


def _lookup_npc_record(
    session_id: int,
    character_id: int,
    npc_name: str,
    target_scene_npc: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if session_id and npc_name:
        try:
            canon_target = db.canon_social_npc_id(npc_name)
            for c_row in safe_get_contacts(session_id, character_id=int(character_id or 0), ensure_scene=False):
                if db.canon_social_npc_id(c_row.get("npc_id") or c_row.get("name") or "") == canon_target:
                    return c_row
            wr = db.get_world_roster_npc(session_id, npc_name, include_legacy_rosters=True)
            if isinstance(wr, dict):
                return wr
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
    if isinstance(target_scene_npc, dict):
        return dict(target_scene_npc)
    return {"name": npc_name} if npc_name else None


def _resolve_topic_alignment(
    topic_id: str,
    matched_hobbies: list[str],
    profile: Any,
) -> str:
    from mechanics.characters.traits import resolve_topic_id

    canon_tid = resolve_topic_id(topic_id) if topic_id else ""
    if canon_tid and canon_tid in set(profile.disliked_topics):
        return "disliked"
    if canon_tid and canon_tid in set(profile.liked_topics):
        return "liked"
    if matched_hobbies and (set(h.lower() for h in matched_hobbies) & set(profile.hobbies)):
        return "liked"
    return "neutral"


def _resolve_ambient_weather_nudge(
    sess: dict[str, Any],
    profile: Any,
    *,
    is_weather_commiseration: bool = False,
) -> tuple[float, int]:
    from mechanics.characters.traits.hobbies_topics import (
        SEVERE_WEATHER_ARCHETYPES,
        WEATHER_GROUP_MAP,
    )

    pre_meta = sess.get("_pre_turn_social_meta") if isinstance(sess.get("_pre_turn_social_meta"), dict) else {}
    raw_weather = str(
        pre_meta.get("weather_archetype")
        or sess.get("weather")
        or sess.get("current_weather")
        or ""
    ).strip().lower()
    season = str(
        pre_meta.get("season")
        or sess.get("season")
        or sess.get("current_season")
        or ""
    ).strip().lower()

    fest_keys: set[str] = set()
    meta_fks = pre_meta.get("active_festival_keys")
    if isinstance(meta_fks, (list, tuple, set)):
        for fk in meta_fks:
            fk_clean = str(fk or "").strip().lower()
            if fk_clean:
                fest_keys.add(fk_clean)
    raw_fest = sess.get("active_festival") or ""
    if isinstance(raw_fest, dict):
        fk_top = str(raw_fest.get("id") or raw_fest.get("festival_id") or raw_fest.get("key") or "").strip().lower()
        if fk_top:
            fest_keys.add(fk_top)
    elif raw_fest:
        fest_keys.add(str(raw_fest).strip().lower())

    cal_state = (
        sess.get("calendar_state")
        if isinstance(sess.get("calendar_state"), dict)
        else sess.get("calendar_state_json")
    )
    if (not raw_weather or not season) and cal_state:
        try:
            from mechanics.world.calendar import (
                normalize_season_length,
                resolve_calendar_date,
                resolve_current_weather,
            )

            cal_day = int(sess.get("current_day") or 1)
            cal_min = int(sess.get("current_minute") if sess.get("current_minute") is not None else 480)
            slen = normalize_season_length(sess.get("season_length"))
            if not season:
                cal_date = resolve_calendar_date(cal_day, season_length=slen, calendar_state=cal_state)
                season = str((cal_date or {}).get("season") or "").strip().lower()
            if not raw_weather:
                cal_w = resolve_current_weather(
                    int(sess.get("id") or 0),
                    cal_day,
                    cal_min,
                    season_length=slen,
                    calendar_state=cal_state,
                    scenario_key=str(sess.get("scenario") or "fantasy"),
                )
                cal_w_active = (
                    cal_w.get("active")
                    if isinstance(cal_w, dict) and isinstance(cal_w.get("active"), dict)
                    else {}
                )
                raw_weather = str(
                    cal_w_active.get("archetype")
                    or (cal_w.get("archetype") if isinstance(cal_w, dict) else "")
                    or ""
                ).strip().lower()
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    weather_grp = WEATHER_GROUP_MAP.get(raw_weather, raw_weather)
    fav_fest = str(profile.favorite_festival or "").lower()
    _liked_ws = set(getattr(profile, "liked_weathers", ()) or ())
    if not _liked_ws and str(profile.liked_weather or "").strip():
        _liked_ws.add(str(profile.liked_weather).lower())
    _disliked_ws = set(getattr(profile, "disliked_weathers", ()) or ())
    if not _disliked_ws and str(profile.disliked_weather or "").strip():
        _disliked_ws.add(str(profile.disliked_weather).lower())
    _liked_ss = set(getattr(profile, "liked_seasons", ()) or ())
    if not _liked_ss and str(profile.liked_season or "").strip():
        _liked_ss.add(str(profile.liked_season).lower())
    if (
        (weather_grp and weather_grp in _liked_ws)
        or (season and season in _liked_ss)
        or (fav_fest and fav_fest in fest_keys)
    ):
        return 0.90, 1
    if (
        raw_weather in SEVERE_WEATHER_ARCHETYPES
        and weather_grp
        and weather_grp in _disliked_ws
    ):
        return (1.00 if is_weather_commiseration else 1.10), 0
    return 1.00, 0


def _extract_npc_appearance(contact_obj: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(contact_obj, dict):
        return {}
    app = contact_obj.get("appearance")
    if isinstance(app, str) and app.strip().startswith("{"):
        try:
            app = json.loads(app)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            app = {}
    if isinstance(app, dict) and app:
        return app
    basic = contact_obj.get("basic_info")
    if isinstance(basic, str) and basic.strip().startswith("{"):
        try:
            basic = json.loads(basic)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            basic = {}
    if isinstance(basic, dict) and isinstance(basic.get("appearance"), dict):
        return dict(basic["appearance"])
    return {}


def _evaluate_intimate_reaction(
    action_text: str,
    contact_obj: dict[str, Any] | None,
    *,
    sub_intent: str = "",
    has_bystanders: bool = False,
    intent_category: str = "",
) -> tuple[bool, bool]:
    """Return `(hit_liked_turn_on_or_act, hit_disliked_turn_off_or_act)` for `lewd` / group earshot checks."""
    app = _extract_npc_appearance(contact_obj)
    if not app or not action_text:
        return False, False
    turn_ons = str(app.get("turn_ons") or app.get("desires_and_kinks") or "").strip()
    sensitive_spots = str(app.get("sensitive_spots") or "").strip()
    fetishes = str(app.get("fetishes") or "").strip()
    turn_offs = str(app.get("turn_offs") or "").strip()
    act_likes = str(app.get("act_likes") or "").strip()
    act_dislikes = str(app.get("act_dislikes") or "").strip()
    act_low = action_text.lower()
    from mechanics.intimacy import (
        evaluate_environmental_turn_offs,
        is_turn_off_triggered,
        match_act_preferences,
        match_desires_and_kinks,
        match_sensitive_spots,
    )

    hit_off = False
    if turn_offs and turn_offs.lower() not in ("none", "unknown"):
        env_offs = evaluate_environmental_turn_offs(
            turn_offs,
            has_bystanders=has_bystanders,
            intent_category=intent_category,
            is_active_intimacy=False,
            action_text=act_low,
        )
        hit_off = bool(
            is_turn_off_triggered(action_text, turn_offs, act_likes or turn_ons) or env_offs
        )
    liked_acts, disliked_acts = match_act_preferences(
        act_low, act_likes, act_dislikes, sub_intent=sub_intent
    )
    if disliked_acts:
        hit_off = True
    m_spots = match_sensitive_spots(act_low, sensitive_spots) if sensitive_spots else []
    m_desires, m_kinks = match_desires_and_kinks(act_low, turn_ons, fetishes) if (turn_ons or fetishes) else ([], [])
    hit_on = bool(liked_acts or m_spots or m_desires or m_kinks)
    return hit_on, hit_off


def _evaluate_stance_social_delta(
    action: dict[str, Any] | None,
    profile: Any,
    *,
    contact_obj: dict[str, Any] | None = None,
    social_cat: str = "",
    has_bystanders: bool = False,
    is_fail: bool = False,
) -> tuple[int, int]:
    act = action or {}
    lbl = str(act.get("label") or act.get("text") or "").strip()
    if social_cat == "lewd" and contact_obj is not None and lbl:
        hit_on, hit_off = _evaluate_intimate_reaction(
            lbl,
            contact_obj,
            sub_intent=str(act.get("sub_intent") or "").strip().lower(),
            has_bystanders=has_bystanders,
            intent_category=str(act.get("intent") or "").strip().lower(),
        )
        if hit_off:
            return (15 if is_fail else 10), -2
        if hit_on:
            return -3, 1

    c_meta = act.get("_custom_social_meta") if isinstance(act.get("_custom_social_meta"), dict) else {}
    liked_hits = {str(x).strip().lower() for x in (c_meta.get("matched_stances_like") or ()) if str(x or "").strip()}
    disliked_hits = {str(x).strip().lower() for x in (c_meta.get("matched_stances_dislike") or ()) if str(x or "").strip()}
    if not liked_hits and not disliked_hits and lbl:
        from game_engine.text.matching import matches_keyword_boundary
        from mechanics.characters.traits import SOCIAL_STANCES_DISLIKES, SOCIAL_STANCES_LIKES

        for sid in profile.liked_stances:
            spec = SOCIAL_STANCES_LIKES.get(sid) or {}
            if matches_keyword_boundary(lbl, spec.get("triggers") or (), allow_negated=False):
                liked_hits.add(sid)
                break
        for sid in profile.disliked_stances:
            spec = SOCIAL_STANCES_DISLIKES.get(sid) or {}
            if matches_keyword_boundary(lbl, spec.get("triggers") or (), allow_negated=False):
                disliked_hits.add(sid)
                break
    if disliked_hits & set(profile.disliked_stances):
        return (15 if is_fail else 10), -2
    if liked_hits & set(profile.liked_stances):
        return -3, 1
    return 0, 0


def _remove_npc_from_scene_and_partners(
    session: dict[str, Any] | None,
    outcome: dict[str, Any],
    npc_name: str,
    *,
    remove_from_scene: bool = True,
) -> None:
    n_low = str(npc_name or "").strip().lower()
    if not n_low:
        return
    sess = session if isinstance(session, dict) else {}
    cur_dps = list(outcome.get("dialogue_partners") or sess.get("dialogue_partners") or [])
    rem_dps = [p for p in cur_dps if str(p).strip().lower() != n_low]
    outcome["dialogue_partners"] = rem_dps
    outcome["dialogue_partner"] = rem_dps[0] if rem_dps else None
    if isinstance(session, dict):
        session["dialogue_partners"] = rem_dps
        session["dialogue_partner"] = rem_dps[0] if rem_dps else None
    if not rem_dps:
        outcome["has_exited_convo"] = True
    if remove_from_scene and isinstance(outcome.get("npcs_present"), list):
        outcome["npcs_present"] = [
            ent
            for ent in outcome["npcs_present"]
            if str(ent.get("name") if isinstance(ent, dict) else ent).strip().lower() != n_low
        ]


def _sync_extended_stay_energy_departure(
    session: dict[str, Any] | None,
    outcome: dict[str, Any],
    npc_name: str,
    *,
    vibe_tier: str = "casual",
    lang: str = "en",
) -> dict[str, Any] | None:
    if not isinstance(session, dict) or not npc_name:
        return None
    from mechanics.social.relationships.departure import (
        _canon_npc_key,
        _format_departure_dest_label,
        get_npc_departure_states,
        save_npc_departure_states,
    )

    states = get_npc_departure_states(session)
    p_key = _canon_npc_key(npc_name)
    st = states.get(p_key)
    if not isinstance(st, dict) or st.get("stage") != "extended_stay":
        return None
    dest_loc = str(st.get("target_location") or "")
    dest_nid = str(st.get("target_node_id") or "")
    dest_clean = _format_departure_dest_label(dest_loc, dest_nid) or "their next obligation"
    st["stage"] = "completed_block"
    st["turns_remaining"] = 0
    states[p_key] = st
    save_npc_departure_states(session, states, persist_db=bool(session.get("id")))
    _remove_npc_from_scene_and_partners(session, outcome, npc_name, remove_from_scene=True)

    dep_recs = outcome.setdefault("departing_for_schedule", [])
    if isinstance(dep_recs, list) and not any(
        isinstance(r, dict) and str(r.get("name") or "").strip().lower() == npc_name.strip().lower()
        for r in dep_recs
    ):
        dep_recs.append(
            {
                "name": npc_name,
                "target_location": dest_loc,
                "target_node_id": dest_nid,
                "reason": "extended_stay_energy_depleted",
            }
        )
    for list_key in ("npc_departures", "departed_characters"):
        dep_names = outcome.setdefault(list_key, [])
        if isinstance(dep_names, list) and npc_name not in dep_names:
            dep_names.append(npc_name)

    dir_list = outcome.setdefault("_social_departure_directives", [])
    if isinstance(dir_list, list):
        if str(vibe_tier or "casual").strip().lower() == "awkward":
            dir_list.append(
                f"\n[STAY EXTENSION ENDED — SOCIAL ENERGY DEPLETED]: {npc_name}'s patience ran dry while already late. "
                f"Have {npc_name} cut things short awkwardly and physically depart the scene for {dest_clean}!\n"
            )
        else:
            dir_list.append(
                f"\n[STAY EXTENSION ENDED — SOCIAL ENERGY DEPLETED]: {npc_name} is out of energy and really has to run. "
                f"Have {npc_name} wrap up warmly and physically depart the scene for {dest_clean}!\n"
            )
    return locales.build_turn_feedback_pill_payload(
        "extended_stay_energy_depleted",
        detail=npc_name,
        lang=lang,
        tone="warning" if str(vibe_tier or "").strip().lower() == "awkward" else "neutral",
    )


def _maybe_discover_observed_hobby(
    session_id: int,
    character_id: int,
    npc_name: str,
    scene_npc: dict[str, Any] | None,
    profile: Any,
    *,
    earshot_character_ids: list[int],
    turn_number: int,
    lang: str,
) -> list[dict[str, Any]]:
    if not session_id or not npc_name or not isinstance(scene_npc, dict):
        return []
    act_key = str(scene_npc.get("activity_key") or "").strip().lower()
    if not act_key or not profile.hobbies:
        return []
    from mechanics.characters.traits import HOBBY_CATALOG

    matched_records: list[dict[str, str]] = []
    for hid in profile.hobbies:
        spec = HOBBY_CATALOG.get(hid)
        if not spec:
            continue
        act_keys = {str(k).strip().lower() for k in (spec.get("activity_keys") or ())}
        if act_key in act_keys:
            matched_records.append(
                {
                    "fact_category": "hobby",
                    "fact_key": f"hobby:{hid}",
                    "fact_value": str(spec.get("label") or hid.replace("_", " ").title()),
                }
            )
    if not matched_records:
        return []
    existing_keys: set[str] = set()
    try:
        for row in db.get_contact_dossier_discoveries(session_id, int(character_id or 0), npc_name) or []:
            if isinstance(row, dict) and str(row.get("fact_category") or "").strip().lower() == "hobby":
                existing_keys.add(str(row.get("fact_key") or "").strip().lower())
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        existing_keys = set()

    fresh = [r for r in matched_records if r["fact_key"].lower() not in existing_keys]
    if not fresh:
        return []
    targets = list(earshot_character_ids) if earshot_character_ids else [int(character_id or 0)]
    inserted = db.record_contact_dossier_discoveries(
        session_id,
        npc_name,
        fresh,
        character_ids=targets,
        discovered_turn=turn_number,
        primary_character_id=int(character_id or 0),
        discovery_source="observed_activity",
    )
    if not inserted:
        return []
    return [
        locales.build_turn_feedback_pill_payload(
            "hobby_unlocked", detail=rec["fact_value"], lang=lang, tone="positive"
        )
        for rec in fresh
    ]


def _maybe_discover_dialogue_facts(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    topic_id: str,
    social_topic_id: str,
    matched_hobbies: list[str],
    action: dict[str, Any] | None,
    profile: Any,
    earshot_character_ids: list[int] | None = None,
    turn_number: int = 0,
    scen: str = "fantasy",
    lang: str = "en",
) -> list[dict[str, Any]]:
    """Persists matching hobby, topic, and seasonal taste facts uncovered via dialogue."""
    if not session_id or not npc_name:
        return []
    from mechanics.characters.traits.hobbies_topics import (
        HOBBY_CATALOG,
        get_season_display_label,
        get_topic_display_label,
        get_weather_group_display_label,
        map_weather_to_group,
        resolve_topic_id,
    )

    act = action or {}
    candidates: list[tuple[str, str, str, str, str]] = []
    seen_cands: set[tuple[str, str]] = set()

    def _add_cand(f_cat: str, f_key: str, en_val: str, pill_key: str, pill_detail: str) -> None:
        ck = (f_cat.lower(), f_key.lower())
        if not f_cat or not f_key or not en_val or ck in seen_cands:
            return
        seen_cands.add(ck)
        candidates.append((f_cat, f_key, en_val, pill_key, pill_detail or en_val))

    raw_tid = str(topic_id or "").strip().lower()
    raw_stid = str(social_topic_id or "").strip().lower()
    raw_hobby_ids: list[str] = [str(h).strip().lower() for h in (matched_hobbies or []) if str(h or "").strip()]
    explicit_hid = str(act.get("_hobby_id") or "").strip().lower()
    if explicit_hid:
        raw_hobby_ids.append(explicit_hid)
    for rt in (raw_tid, raw_stid):
        for pref in ("get_to_know:hobby_", "hobby_"):
            if rt.startswith(pref):
                raw_hobby_ids.append(rt[len(pref):].strip())
                break

    prof_hobbies = {str(h).strip().lower() for h in (getattr(profile, "hobbies", ()) or ())}
    for hid in raw_hobby_ids:
        if hid and hid in prof_hobbies:
            spec = HOBBY_CATALOG.get(hid) or {}
            en_lbl = str(spec.get("label") or hid.replace("_", " ").title())
            _add_cand(
                "hobby",
                f"hobby:{hid}",
                en_lbl,
                "hobby_unlocked",
                locales.get_hobby_label(hid, lang=lang) or en_lbl,
            )

    prof_liked_t = {resolve_topic_id(t) for t in (getattr(profile, "liked_topics", ()) or ()) if t}
    prof_disliked_t = {resolve_topic_id(t) for t in (getattr(profile, "disliked_topics", ()) or ()) if t}
    for rt in (raw_stid, raw_tid):
        if not rt:
            continue
        t_slug = rt.split(":", 1)[1].strip() if ":" in rt else rt
        if t_slug.startswith("topic_"):
            t_slug = t_slug[len("topic_"):].strip()
        if any(t_slug.startswith(p) for p in ("calendar_", "hobby_", "weather_", "season_", "festival_")):
            continue
        t_canon = resolve_topic_id(t_slug)
        if not t_canon:
            continue
        if t_canon in prof_liked_t:
            en_lbl = get_topic_display_label(t_canon, scenario=scen)
            _add_cand(
                "liked_topic",
                f"liked_topic:{t_canon}",
                en_lbl,
                "liked_topic_unlocked",
                locales.get_topic_label(t_canon, lang=lang, scenario=scen) or en_lbl,
            )
        elif t_canon in prof_disliked_t:
            en_lbl = get_topic_display_label(t_canon, scenario=scen)
            _add_cand(
                "disliked_topic",
                f"disliked_topic:{t_canon}",
                en_lbl,
                "disliked_topic_unlocked",
                locales.get_topic_label(t_canon, lang=lang, scenario=scen) or en_lbl,
            )

    liked_ws = {str(x).strip().lower() for x in (getattr(profile, "liked_weathers", ()) or ()) if str(x).strip()}
    if not liked_ws and str(getattr(profile, "liked_weather", "") or "").strip():
        liked_ws.add(str(getattr(profile, "liked_weather")).strip().lower())
    disliked_ws = {str(x).strip().lower() for x in (getattr(profile, "disliked_weathers", ()) or ()) if str(x).strip()}
    if not disliked_ws and str(getattr(profile, "disliked_weather", "") or "").strip():
        disliked_ws.add(str(getattr(profile, "disliked_weather")).strip().lower())
    liked_ss = {str(x).strip().lower() for x in (getattr(profile, "liked_seasons", ()) or ()) if str(x).strip()}
    if not liked_ss and str(getattr(profile, "liked_season", "") or "").strip():
        liked_ss.add(str(getattr(profile, "liked_season")).strip().lower())
    disliked_ss = {str(x).strip().lower() for x in (getattr(profile, "disliked_seasons", ()) or ()) if str(x).strip()}
    if not disliked_ss and str(getattr(profile, "disliked_season", "") or "").strip():
        disliked_ss.add(str(getattr(profile, "disliked_season")).strip().lower())
    fav_f = str(getattr(profile, "favorite_festival", "") or "").strip().lower()
    fav_f_title = str(getattr(profile, "favorite_festival_title", "") or "").strip()

    for rt in (raw_tid, raw_stid):
        if not rt:
            continue
        for pref in ("friendly_situational:calendar_weather_", "calendar_weather_", "weather_"):
            if rt.startswith(pref):
                raw_wg = rt[len(pref):].strip()
                wg = map_weather_to_group(raw_wg) or raw_wg
                if wg and wg in liked_ws:
                    en_lbl = get_weather_group_display_label(wg)
                    _add_cand(
                        "liked_weather",
                        f"liked_weather:{wg}",
                        en_lbl,
                        "seasonal_taste_unlocked",
                        locales.get_weather_group_label(wg, lang=lang) or en_lbl,
                    )
                elif wg and wg in disliked_ws:
                    en_lbl = get_weather_group_display_label(wg)
                    _add_cand(
                        "disliked_weather",
                        f"disliked_weather:{wg}",
                        en_lbl,
                        "seasonal_taste_unlocked",
                        locales.get_weather_group_label(wg, lang=lang) or en_lbl,
                    )
                break
        for pref in ("friendly_situational:calendar_season_", "calendar_season_", "season_"):
            if rt.startswith(pref):
                sz = rt[len(pref):].strip()
                if sz and sz in liked_ss:
                    en_lbl = get_season_display_label(sz)
                    _add_cand(
                        "liked_season",
                        f"liked_season:{sz}",
                        en_lbl,
                        "seasonal_taste_unlocked",
                        locales.get_season_label(sz, lang=lang) or en_lbl,
                    )
                elif sz and sz in disliked_ss:
                    en_lbl = get_season_display_label(sz)
                    _add_cand(
                        "disliked_season",
                        f"disliked_season:{sz}",
                        en_lbl,
                        "seasonal_taste_unlocked",
                        locales.get_season_label(sz, lang=lang) or en_lbl,
                    )
                break
        for pref in (
            "friendly_situational:calendar_upcoming_fest_",
            "callbacks_history:calendar_past_fest_",
            "friendly_situational:calendar_fest_",
            "callbacks_history:calendar_festival_",
            "friendly_situational:calendar_festival_",
            "calendar_upcoming_fest_",
            "calendar_past_fest_",
            "calendar_fest_",
            "calendar_festival_",
            "festival_",
        ):
            if rt.startswith(pref):
                fid = rt[len(pref):].strip()
                if fid and fav_f and fid == fav_f:
                    f_lbl = fav_f_title or fid.replace("_", " ").title()
                    _add_cand("favorite_festival", f"favorite_festival:{fid}", f_lbl, "seasonal_taste_unlocked", f_lbl)
                break

    if not candidates:
        return []

    existing_keys: set[tuple[str, str]] = set()
    try:
        for row in db.get_contact_dossier_discoveries(session_id, int(character_id or 0), npc_name) or []:
            if isinstance(row, dict):
                existing_keys.add(
                    (
                        str(row.get("fact_category") or "").strip().lower(),
                        str(row.get("fact_key") or "").strip().lower(),
                    )
                )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        existing_keys = set()

    fresh = [c for c in candidates if (c[0].lower(), c[1].lower()) not in existing_keys]
    if not fresh:
        return []
    targets = list(earshot_character_ids) if earshot_character_ids else [int(character_id or 0)]
    inserted = db.record_contact_dossier_discoveries(
        session_id,
        npc_name,
        [
            {"fact_category": f_cat, "fact_key": f_key, "fact_value": en_val}
            for f_cat, f_key, en_val, _pk, _pd in fresh
        ],
        character_ids=targets,
        discovered_turn=turn_number,
        primary_character_id=int(character_id or 0),
        discovery_source="dialogue",
    )
    if not inserted:
        return []
    return [
        locales.build_turn_feedback_pill_payload(pill_key, detail=pill_detail, lang=lang, tone="positive")
        for _f_cat, _f_key, _en_val, pill_key, pill_detail in fresh
    ]


def _apply_group_conversation_ripples(
    *,
    session_id: int,
    character_id: int,
    addressed_npc_name: str,
    group_partners: list[str],
    base_turn_drain: int,
    social_cat: str,
    social_topic_id: str,
    matched_hobbies: list[str],
    action_text: str = "",
    action_sub_intent: str = "",
    action_intent: str = "",
    has_bystanders: bool = False,
    session: dict[str, Any] | None,
    outcome: dict[str, Any],
    all_scene_npcs: list[Any] | None,
    earshot_character_ids: list[int],
    cur_day: int,
    cur_min: int,
    scen: str,
    lang: str,
    turn_number: int,
    is_nsfw: bool,
    party_names_low: set[str],
    active_quest_blob: str,
    cannot_walk_away_room: bool,
) -> list[dict[str, Any]]:
    from mechanics.social.conversation.social_profile import resolve_npc_social_profile

    sess = session if isinstance(session, dict) else {}
    addr_low = addressed_npc_name.strip().lower()
    seen_pairs = outcome.setdefault("_group_rippled_turn_pairs", set())
    if not isinstance(seen_pairs, set):
        seen_pairs = set(seen_pairs)
        outcome["_group_rippled_turn_pairs"] = seen_pairs

    pills: list[dict[str, Any]] = []
    scene_map: dict[str, dict[str, Any]] = {}
    for sn in (all_scene_npcs or []):
        if isinstance(sn, dict) and sn.get("name"):
            scene_map[str(sn["name"]).strip().lower()] = sn

    for listener_raw in group_partners:
        listener_name = str(listener_raw or "").strip()
        l_low = listener_name.lower()
        if not listener_name or l_low == addr_low:
            continue
        pair_key = (addr_low, l_low)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        l_scene = scene_map.get(l_low)
        l_contact = _lookup_npc_record(session_id, character_id, listener_name, l_scene)
        l_profile = resolve_npc_social_profile(
            l_contact or {"name": listener_name},
            session=sess,
            is_nsfw=is_nsfw,
            allows_flirt=False,
            current_minute=cur_min,
        )
        l_align = _resolve_topic_alignment(social_topic_id, matched_hobbies, l_profile)
        if social_cat == "lewd" and l_profile.openness_tier == "prude":
            l_align = "disliked"
        if l_align != "disliked" and action_text:
            _l_on, l_turn_off = _evaluate_intimate_reaction(
                action_text,
                l_contact,
                sub_intent=action_sub_intent,
                has_bystanders=has_bystanders,
                intent_category=action_intent,
            )
            if l_turn_off:
                l_align = "disliked"

        if l_align == "liked":
            l_drain = 0
            l_vibe = 1
            chime_list = outcome.setdefault("_group_chime_in_npcs", [])
            if listener_name not in chime_list:
                chime_list.append(listener_name)
            if social_topic_id and session_id:
                try:
                    from mechanics.characters.traits import CORE_TOPIC_CATALOG, GENRE_SUPERNATURAL_TOPICS, resolve_topic_id

                    t_canon = resolve_topic_id(social_topic_id)
                    if t_canon in set(l_profile.liked_topics):
                        t_spec = CORE_TOPIC_CATALOG.get(t_canon) or GENRE_SUPERNATURAL_TOPICS.get(t_canon) or {}
                        t_lbl = str(t_spec.get("label") or t_canon.replace("_", " ").title())
                        fk_lt = f"liked_topic:{t_canon}"
                        existing_lt = {
                            (
                                str(r.get("fact_category") or "").strip().lower(),
                                str(r.get("fact_key") or "").strip().lower(),
                            )
                            for r in (db.get_contact_dossier_discoveries(session_id, int(character_id or 0), listener_name) or [])
                            if isinstance(r, dict)
                        }
                        if ("liked_topic", fk_lt.lower()) not in existing_lt:
                            ins_lt = db.record_contact_dossier_discoveries(
                                session_id,
                                listener_name,
                                [{"fact_category": "liked_topic", "fact_key": fk_lt, "fact_value": t_lbl}],
                                character_ids=earshot_character_ids or [int(character_id or 0)],
                                discovered_turn=turn_number,
                                primary_character_id=int(character_id or 0),
                                discovery_source="group_dialogue",
                            )
                            if ins_lt:
                                pills.append(
                                    locales.build_turn_feedback_pill_payload(
                                        "liked_topic_unlocked",
                                        detail=locales.get_topic_label(t_canon, lang=lang, scenario=scen) or t_lbl,
                                        lang=lang,
                                        tone="positive",
                                    )
                                )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    pass
        elif l_align == "disliked":
            l_drain = max(2, round(base_turn_drain * 0.65)) if base_turn_drain > 0 else 6
            l_vibe = -2
            ann_list = outcome.setdefault("_group_annoyed_npcs", [])
            if listener_name not in ann_list:
                ann_list.append(listener_name)
        else:
            l_drain = max(2, round(base_turn_drain * 0.25)) if base_turn_drain > 0 else 0
            l_vibe = 0

        l_is_party = l_low in party_names_low
        l_is_quest = bool(
            (l_scene or {}).get("quest_protected")
            or (l_scene or {}).get("is_quest_giver")
            or (l_low in active_quest_blob)
        )
        l_is_duty = _is_duty_stationed_npc(l_scene, l_contact)
        l_cannot_leave = bool(cannot_walk_away_room or (l_scene or {}).get("is_desire_room_partner"))
        l_outcome_tier = "fail" if l_align == "disliked" else "free"
        l_after = pacing.apply_social_energy_and_vibe_turn(
            session_id,
            listener_name,
            drain=l_drain,
            vibe_delta=l_vibe,
            category=social_cat,
            profile=l_profile,
            current_day=cur_day,
            current_minute=cur_min,
            scenario=scen,
            outcome_tier=l_outcome_tier,
            is_quest_stationed_here=l_is_quest,
            is_party_member=l_is_party,
            is_duty_or_non_contact=l_is_duty,
            cannot_walk_away=l_cannot_leave,
            turn_updated=turn_number,
        )
        if int(l_after.get("current_composure", 100)) <= 0:
            l_st = str(l_after.get("composure_state") or "composed")
            l_dep_pill = _sync_extended_stay_energy_departure(
                session,
                outcome,
                listener_name,
                vibe_tier=str(l_after.get("vibe_tier") or "casual"),
                lang=lang,
            )
            if l_dep_pill is not None:
                pills.append(l_dep_pill)
            elif l_st == "cold_shoulder":
                pills.append(
                    locales.build_turn_feedback_pill_payload("cold_shoulder", detail=listener_name, lang=lang, tone="warning")
                )
            elif l_st == "focus_on_road":
                pills.append(
                    locales.build_turn_feedback_pill_payload("focus_on_road", detail=listener_name, lang=lang, tone="warning")
                )
            elif l_st == "walked_away" and not l_cannot_leave:
                _remove_npc_from_scene_and_partners(session, outcome, listener_name, remove_from_scene=True)
    return pills


def apply_v50_social_turn_for_npc(
    session_id: int,
    character_id: int,
    npc_name: str,
    *,
    raw_delta: int,
    action: dict[str, Any] | None,
    session: dict[str, Any] | None,
    outcome: dict[str, Any],
    party: list[Any] | None = None,
    all_scene_npcs: list[Any] | None = None,
    target_scene_npc: dict[str, Any] | None = None,
    already_cushioned: bool = False,
    is_gift: bool = False,
    gift_item_name: str = "",
    is_confession: bool = False,
    is_intimate_turn: bool = False,
    turn_number: int = 1,
    contact_eligible: bool = True,
) -> dict[str, Any]:
    """Orchestrates Social Energy, Vibe, staleness, soft taper, milestones, group ripples & observed hobbies."""
    if not session_id or not npc_name:
        return {"delta": int(raw_delta or 0), "pills": [], "mood_payload": None}

    sess = session if isinstance(session, dict) else {}
    if is_intimate_turn or bool(sess.get("_in_active_erotic_dlg")):
        return {"delta": int(raw_delta or 0), "pills": [], "mood_payload": None}

    lang = locales.normalize_social_lang(str(sess.get("language") or "en"))
    scen = str(sess.get("scenario") or "fantasy")
    cur_day = int(sess.get("current_day") or 1)
    cur_min = int(sess.get("current_minute") or 480)
    cur_loc = str(outcome.get("location") or sess.get("current_location") or "")
    venue_leaf = cur_loc.split("➔")[-1].strip() if "➔" in cur_loc else cur_loc.strip()

    from mechanics.narrative.scene.intent import is_dialogue_exit_action
    from mechanics.social.conversation.social_profile import (
        canonicalize_social_category,
        evaluate_dialogue_privacy_modifiers,
        evaluate_player_common_ground,
        resolve_effective_dialogue_privacy,
        resolve_npc_social_profile,
    )

    if action and is_dialogue_exit_action(action):
        return {"delta": int(raw_delta or 0), "pills": [], "mood_payload": None}

    earshot_cids: list[int] = []
    party_names_low: set[str] = set()
    for entry in (party or []):
        p_c = entry[0] if isinstance(entry, (tuple, list)) else entry
        if isinstance(p_c, dict):
            if p_c.get("id") is not None:
                earshot_cids.append(int(p_c["id"]))
            if p_c.get("name"):
                party_names_low.add(str(p_c["name"]).strip().lower())
    if int(character_id or 0) not in earshot_cids:
        earshot_cids.insert(0, int(character_id or 0))

    n_low = npc_name.strip().lower()
    contact_obj = _lookup_npc_record(session_id, int(character_id or 0), npc_name, target_scene_npc)
    is_nsfw = bool(scenario_data.is_nsfw_scenario(sess))
    is_on_date = bool((action or {}).get("is_private_meetup"))
    try:
        from mechanics.social.conversation.conversation_choices import resolve_partner_conversation_profile

        prof_conv = resolve_partner_conversation_profile(sess, npc_name, party=party, current_npcs=all_scene_npcs)
        is_on_date = bool(is_on_date or prof_conv.get("is_private_meetup"))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass

    allows_flirt = False
    if contact_eligible and is_nsfw:
        try:
            from mechanics.social.conversation.deck import _npc_allows_flirt

            allows_flirt = bool(
                _npc_allows_flirt(
                    npc_name,
                    target_scene_npc,
                    contact_obj,
                    scen,
                    session=sess,
                    session_id=session_id,
                    player_char=_extract_player_char(party),
                )
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            allows_flirt = False

    npc_profile = resolve_npc_social_profile(
        contact_obj or target_scene_npc or {"name": npc_name},
        session=sess,
        is_nsfw=is_nsfw,
        allows_flirt=allows_flirt,
        is_private_meetup=is_on_date,
        current_minute=cur_min,
    )

    act_stat = str((action or {}).get("stat") or "NONE").upper()
    act_req = int((action or {}).get("requirement") or 0)
    act_intent = str((action or {}).get("intent") or "").lower().strip()
    is_free_init = bool(
        not action
        or act_intent == "dialogue_init"
        or (act_stat in ("NONE", "FREE") and act_req <= 0 and not is_gift)
    )

    if is_free_init:
        init_score = int((contact_obj or {}).get("relationship_score", (contact_obj or {}).get("score", 0)) or 0)
        _init_amb_mult, init_amb_lift = _resolve_ambient_weather_nudge(sess, npc_profile)
        comp_sync = pacing.sync_and_get_composure(
            session_id,
            npc_name,
            current_day=cur_day,
            current_minute=cur_min,
            scenario=scen,
            max_composure=npc_profile.max_social_energy,
            is_on_date=is_on_date,
            ambient_vibe_lift=init_amb_lift,
            relationship_score=init_score,
            apply_hangout_start_vibe=True,
            turn_updated=turn_number,
        )
        m_str = str(comp_sync.get("mood") or "Engaged")
        cta = bool(int(comp_sync.get("clear_the_air_required") or 0) == 1)
        band_init = pacing.derive_energy_band_and_vibe(
            int(comp_sync.get("current_composure") if comp_sync.get("current_composure") is not None else npc_profile.max_social_energy),
            int(comp_sync.get("max_composure") or npc_profile.max_social_energy),
            int(comp_sync.get("vibe_score") or 0),
            str(comp_sync.get("composure_state") or "composed"),
            clear_the_air_required=cta,
        )
        init_pills: list[dict[str, Any]] = []
        if cta:
            init_pills.append(
                locales.build_turn_feedback_pill_payload("clear_the_air", detail=npc_name, lang=lang, tone="warning")
            )
        if contact_eligible:
            init_pills.extend(
                _maybe_discover_observed_hobby(
                    session_id,
                    int(character_id or 0),
                    npc_name,
                    target_scene_npc,
                    npc_profile,
                    earshot_character_ids=earshot_cids,
                    turn_number=turn_number,
                    lang=lang,
                )
            )
        return {
            "delta": int(raw_delta or 0),
            "pills": init_pills,
            "mood_payload": {
                "npc_name": npc_name,
                "mood": m_str,
                "mood_label": locales.get_mood_label(m_str, lang=lang),
                "composure_state": str(comp_sync.get("composure_state") or "composed"),
                "clear_the_air": cta,
                "energy_band": band_init["energy_band"],
                "energy_pct": band_init["energy_pct"],
                "vibe_score": band_init["vibe_score"],
                "vibe_tier": band_init["vibe_tier"],
            },
        }

    from mechanics.social.conversation.conversation_choices import _infer_social_category_from_choice

    act = action or {}
    cat = str(act.get("category") or "").strip().lower()
    if not cat:
        cat = _infer_social_category_from_choice(act)
    social_cat = canonicalize_social_category(str(act.get("social_category") or cat or "friendly"))
    topic_id = str(act.get("topic_id") or "").strip()
    social_topic_id = str(act.get("social_topic_id") or topic_id or "").strip()
    raw_matched_hobbies = act.get("_matched_hobbies") or ()
    matched_hobbies = (
        [str(h).strip().lower() for h in raw_matched_hobbies if str(h or "").strip()]
        if isinstance(raw_matched_hobbies, (list, tuple, set))
        else []
    )

    tier = str(act.get("tier") or "").strip().lower()
    if not tier:
        chk = act.get("check")
        if hasattr(chk, "tier") and chk.tier is not None:
            tier = str(chk.tier).lower()
        elif isinstance(chk, dict):
            tier = str(chk.get("tier") or "success").lower()
        else:
            tier = "success" if bool(act.get("success", True)) else "fail"
    is_crit_success = tier in ("crit_success", "critical_success")
    is_success = tier in ("success", "partial_success", "mixed_success")
    is_fail = tier in ("fail", "failure")
    is_crit_fail = tier in ("crit_fail", "critical_failure")
    succeeded = bool(is_crit_success or is_success)

    is_quest_act = bool(
        act.get("is_quest_action")
        or act.get("quest_id")
        or act.get("_active_quest_inquiry")
        or act.get("_is_world_rumor_inquiry")
        or act.get("_is_break_the_news")
        or act.get("clue_pair_ids")
        or act.get("is_climax_action")
        or act.get("is_story_quest")
        or social_cat == "quest"
    )
    _dep_act = str(act.get("departure_action") or "").strip().lower()
    is_walk_along = bool(act.get("_walk_along") or act_intent in ("walk_along", "accompanied_travel"))
    is_utility_act = bool(
        act_intent in ("phone_contact_exchange", "contact_exchange", "party_recruit", "convince_stay", "walk_along", "accompanied_travel", "privacy_nudge")
        or _dep_act == "convince_stay"
        or act.get("_convince_stay")
        or act.get("_privacy_nudge")
        or is_walk_along
    )
    is_accept_active_bid = bool(act.get("_accept_active_bid"))
    is_steered_reply = bool(act.get("_steered_reply"))
    is_weather_comm = bool(act.get("_is_weather_commiseration"))
    custom_meta = act.get("_custom_social_meta") if isinstance(act.get("_custom_social_meta"), dict) else {}
    is_custom_act = bool(act.get("type") == "custom" or custom_meta)
    is_free_action_turn = act_stat in ("NONE", "FREE") and not is_gift
    is_free_hostile = bool(
        is_free_action_turn
        and (
            int(raw_delta or 0) <= -2
            or str(act.get("interaction_tone") or "").strip().lower() == "hostile"
        )
    )
    is_hostile_or_pushy = bool(
        custom_meta.get("is_hostile_or_pushy")
        or is_free_hostile
        or (bool(act.get("is_cruel")) and (is_fail or is_crit_fail or is_free_action_turn))
    )

    present_bystanders: list[str] = []
    for sn in (all_scene_npcs or []):
        sn_nm = str(sn.get("name") if isinstance(sn, dict) else sn).strip()
        if sn_nm and sn_nm.lower() != n_low and sn_nm.lower() not in party_names_low:
            present_bystanders.append(sn_nm)

    eff_privacy = str(act.get("_effective_dialogue_privacy") or "").strip().lower()
    if not eff_privacy:
        eff_privacy = resolve_effective_dialogue_privacy(
            cur_loc,
            str(sess.get("current_node_id") or ""),
            int(session_id or 0),
            bystander_count=len(present_bystanders),
        )
    priv_mod = evaluate_dialogue_privacy_modifiers(social_cat, eff_privacy, npc_profile)
    ambient_weather_mult, ambient_vibe_lift = _resolve_ambient_weather_nudge(
        sess, npc_profile, is_weather_commiseration=is_weather_comm
    )
    cur_score_now = int((contact_obj or {}).get("relationship_score", (contact_obj or {}).get("score", 0)) or 0)

    player_char_pre = _extract_player_char(party)
    player_soc_mods = _extract_player_social_non_combat_mods(player_char_pre)
    pl_se_bonus = int(player_soc_mods.get("social_energy_bonus", 0) or 0)
    # Read pre-turn composure WITHOUT persisting day/block rollover so is_new_hangout stays intact.
    pre_comp = pacing.sync_and_get_composure(
        session_id,
        npc_name,
        current_day=cur_day,
        current_minute=cur_min,
        scenario=scen,
        max_composure=npc_profile.max_social_energy,
        social_energy_bonus=pl_se_bonus,
        is_on_date=is_on_date,
        ambient_vibe_lift=ambient_vibe_lift,
        relationship_score=cur_score_now,
        apply_hangout_start_vibe=True,
        turn_updated=turn_number,
        persist_db=False,
    )
    pre_is_new_hangout = bool(pre_comp.get("is_new_hangout"))
    pre_state = str(pre_comp.get("composure_state") or "composed")
    pre_vibe_tier = str(pre_comp.get("vibe_tier") or "casual").lower()
    pre_energy = int(
        pre_comp.get("current_composure")
        if pre_comp.get("current_composure") is not None
        else npc_profile.max_social_energy
    )

    is_warm_romantic_continuity = bool(
        pre_vibe_tier in ("warm", "clicking")
        and (is_accept_active_bid or act.get("_romantic_ladder") or social_cat in ("flirty", "lewd"))
    )
    is_unwanted_lewd_escalation = bool(
        social_cat == "lewd"
        and pre_vibe_tier not in ("warm", "clicking")
        and (is_hostile_or_pushy or is_fail or is_crit_fail or bool(priv_mod["harsh_rebuke"]))
    )

    # Spec §3.4 #3: Custom casual text (or non-escalating unwanted lewd) during warm_wrapup yields 0 affinity + polite brush-off.
    is_polite_brushoff = bool(
        pre_state == "warm_wrapup"
        and pre_energy <= 0
        and is_custom_act
        and not is_quest_act
        and not is_gift
        and not is_utility_act
        and not is_hostile_or_pushy
        and not is_accept_active_bid
        and not bool(act.get("_romantic_ladder"))
        and not is_warm_romantic_continuity
        and not is_unwanted_lewd_escalation
        and social_cat not in ("quest", "utility", "exit")
    )
    if is_polite_brushoff:
        band_bp = pacing.derive_energy_band_and_vibe(
            0,
            int(pre_comp.get("max_composure") or npc_profile.max_social_energy),
            int(pre_comp.get("vibe_score") or 0),
            "warm_wrapup",
            clear_the_air_required=bool(int(pre_comp.get("clear_the_air_required") or 0) == 1),
        )
        m_str_bp = str(pre_comp.get("mood") or "Drained")
        brush_list = outcome.setdefault("_social_brushoff_npcs", [])
        if npc_name not in brush_list:
            brush_list.append(npc_name)
        return {
            "delta": 0,
            "pills": [],
            "mood_payload": {
                "npc_name": npc_name,
                "mood": m_str_bp,
                "mood_label": locales.get_mood_label(m_str_bp, lang=lang),
                "composure_state": "warm_wrapup",
                "clear_the_air": bool(int(pre_comp.get("clear_the_air_required") or 0) == 1),
                "energy_band": band_bp["energy_band"],
                "energy_pct": band_bp["energy_pct"],
                "vibe_score": band_bp["vibe_score"],
                "vibe_tier": band_bp["vibe_tier"],
                "polite_brushoff": True,
            },
        }

    pills: list[dict[str, Any]] = []
    final_delta = int(raw_delta or 0)
    adj_delta = final_delta
    magic_backfire = False
    cha_cushioned = bool(already_cushioned)

    topic_alignment = _resolve_topic_alignment(social_topic_id, matched_hobbies, npc_profile)
    stance_delta, stance_vibe = _evaluate_stance_social_delta(
        act,
        npc_profile,
        contact_obj=contact_obj,
        social_cat=social_cat,
        has_bystanders=bool(present_bystanders),
        is_fail=(is_fail or is_crit_fail),
    )
    player_char = _extract_player_char(party)
    is_common_ground = evaluate_player_common_ground(
        player_char,
        npc_profile,
        topic_id=social_topic_id,
        hobby_id=(matched_hobbies[0] if matched_hobbies else ""),
    )
    staleness_k = pacing.count_category_staleness(
        pacing.parse_recent_categories(pre_comp.get("recent_categories_json")),
        social_cat,
    )

    conseq: dict[str, Any] = {}
    if contact_eligible:
        conseq = evaluate_social_turn_consequences(
            session_id=session_id,
            character_id=int(character_id or 0),
            npc_name=npc_name,
            stat=act_stat if act_stat not in ("NONE", "FREE", "ITEM") else "CHA",
            category=cat,
            topic_id=topic_id,
            action_text=str(act.get("label") or ""),
            outcome_tier=tier,
            base_affinity_delta=final_delta,
            is_cruel=bool(act.get("is_cruel")),
            is_covert_ability=bool(act.get("is_covert_ability")),
            present_bystanders=present_bystanders,
            earshot_character_ids=earshot_cids,
            scenario=scen,
            turn_number=turn_number,
            already_cushioned=already_cushioned,
        )
        magic_backfire = bool(conseq.get("magic_backfire"))
        cha_cushioned = bool(conseq.get("cha_cushioned") or already_cushioned)
        adj_delta = int(conseq.get("adjusted_affinity_delta") or 0)
        if conseq.get("cleared_etiquette_strikes") is not None and isinstance(session, dict):
            session["etiquette_strikes"] = dict(conseq["cleared_etiquette_strikes"])

    hit_disliked_gift = bool(is_gift and (final_delta < 0 or adj_delta < 0))
    is_exempt = bool(
        is_quest_act
        or is_utility_act
        or is_accept_active_bid
        or (is_gift and not hit_disliked_gift)
    )

    drain_info = pacing.compute_social_energy_drain(
        outcome_tier=tier if not (act_stat in ("NONE", "FREE") and not is_gift) else "free",
        category=social_cat,
        profile=npc_profile,
        vibe_tier=pre_vibe_tier,
        staleness_count=staleness_k,
        topic_alignment=topic_alignment,
        stance_delta=stance_delta,
        is_common_ground=is_common_ground,
        is_steered_reply=is_steered_reply,
        privacy_drain_mult=float(priv_mod["drain_mult"]),
        ambient_weather_mult=ambient_weather_mult,
        social_drain_mult=float(player_soc_mods.get("social_drain_mult", 1.0) or 1.0),
        banter_social_energy_mult=float(player_soc_mods.get("banter_social_energy_mult", 1.0) or 1.0),
        is_dm=False,
        is_exempt=is_exempt,
        is_magic_backfire=magic_backfire,
        is_cha_cushion=cha_cushioned,
        is_free_hostile=is_free_hostile,
        is_disliked_gift=hit_disliked_gift,
    )
    if drain_info["is_stale"]:
        outcome["topic_stale"] = True
        if adj_delta > 0:
            adj_delta = max(1, round(adj_delta * float(drain_info["affinity_stale_mult"])))

    cha_hangout_bonus_applied = False
    cha_daily_b = int(player_soc_mods.get("daily_hangout_affinity_bonus", 0) or 0)
    if contact_eligible and adj_delta > 0 and not is_gift and not is_quest_act and cha_daily_b > 0:
        try:
            _drv_raw = pre_comp.get("drive_state_json") or "{}"
            _drv_obj = json.loads(_drv_raw) if isinstance(_drv_raw, str) else dict(_drv_raw)
            if not isinstance(_drv_obj, dict):
                _drv_obj = {}
        except (TypeError, ValueError):
            _drv_obj = {}
        if int(_drv_obj.get("last_cha_hangout_bonus_day") or 0) != int(cur_day):
            adj_delta += cha_daily_b
            cha_hangout_bonus_applied = True
    if contact_eligible:
        cur_score = int((contact_obj or {}).get("relationship_score", (contact_obj or {}).get("score", 0)) or 0)
        raw_events = (contact_obj or {}).get("gameplay_intimate_events")
        shared_intimate = (
            len(raw_events)
            if isinstance(raw_events, (list, tuple))
            else int((contact_obj or {}).get("shared_intimate_count") or 0)
        )
        milestone_ctx = {
            "track": str((contact_obj or {}).get("relationship_track") or (contact_obj or {}).get("track") or "platonic"),
            "shared_intimate_count": shared_intimate,
        }
        dig = pacing.apply_soft_daily_affinity_taper(
            session_id,
            int(character_id or 0),
            npc_name,
            raw_delta=adj_delta,
            current_score=cur_score,
            current_day=cur_day,
            is_on_date=is_on_date,
            is_gift=(is_gift and adj_delta > 0),
            is_confession=is_confession,
            milestone_ctx=milestone_ctx,
            turn_updated=turn_number,
        )
        final_delta = int(dig["applied_delta"])
        if is_gift and adj_delta > 0:
            try:
                db.record_npc_social_milestone(session_id, npc_name, increment_gifts=1, turn_updated=turn_number)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass

        cat_to_pill = {
            "trait": "trait_unlocked",
            "like": "like_unlocked",
            "dislike": "dislike_unlocked",
            "schedule": "schedule_unlocked",
            "intimate": "intimate_unlocked",
        }
        for d_item in (conseq.get("discoveries") or []):
            pkey = cat_to_pill.get(str(d_item.get("fact_category") or ""), "trait_unlocked")
            pills.append(
                locales.build_turn_feedback_pill_payload(
                    pkey, detail=str(d_item.get("fact_value") or ""), lang=lang, tone="positive"
                )
            )

        if is_gift and gift_item_name:
            gift_unmasked = unmask_preferences_on_gift(
                session_id=session_id,
                character_id=int(character_id or 0),
                npc_name=npc_name,
                item_name=gift_item_name,
                turn_number=turn_number,
                earshot_character_ids=earshot_cids,
                scenario=scen,
            )
            for gu in gift_unmasked:
                g_pkey = "dislike_unlocked" if gu.get("fact_category") == "dislike" else "like_unlocked"
                pills.append(
                    locales.build_turn_feedback_pill_payload(
                        g_pkey, detail=str(gu.get("fact_value") or ""), lang=lang, tone="positive"
                    )
                )

        if conseq.get("rival_sparked"):
            pills.append(
                locales.build_turn_feedback_pill_payload("rival_sparked", detail=npc_name, lang=lang, tone="warning")
            )
        if dig.get("milestone_gate"):
            pills.append(
                locales.build_turn_feedback_pill_payload(
                    str(dig["milestone_gate"]), detail=npc_name, lang=lang, tone="neutral"
                )
            )
        elif dig.get("tapered"):
            pills.append(
                locales.build_turn_feedback_pill_payload("bond_settling", detail=npc_name, lang=lang, tone="neutral")
            )

        for b_name, b_del in (conseq.get("bystander_deltas") or {}).items():
            if int(b_del or 0) != 0:
                b_contact = db.get_contact(session_id, b_name, character_id=int(character_id or 0))
                if b_contact:
                    db.upsert_contact(
                        session_id=session_id,
                        character_id=int(character_id or 0),
                        npc_id=b_name,
                        name=b_name,
                        delta_score=int(b_del),
                    )
                else:
                    b_wr = db.get_world_roster_npc(session_id, b_name, include_legacy_rosters=False)
                    if b_wr:
                        upd_b_wr = db.record_world_roster_interaction(
                            session_id,
                            b_wr.get("npc_id") or b_name,
                            delta_score=int(b_del),
                            met_in_person=True,
                            turn_number=turn_number,
                        ) or b_wr
                        from mechanics.social.relationships.relationships_engine import should_promote_roster_npc_to_contact
                        do_prom_b, prom_reason_b = should_promote_roster_npc_to_contact(
                            upd_b_wr,
                            affinity=int(upd_b_wr.get("affinity_score") or 0),
                            scenario=scen,
                            session_id=session_id,
                        )
                        if do_prom_b:
                            db.promote_world_roster_to_contact(
                                session_id,
                                int(character_id or 0),
                                upd_b_wr.get("name") or b_name,
                                reason=prom_reason_b or "bystander_delta",
                                has_contact_info=bool((upd_b_wr.get("basic_info") or {}).get("has_contact_info") is True),
                                turn_number=turn_number,
                            )
                    elif not (db.get_session_world_nodes(session_id) or []):
                        db.upsert_contact(
                            session_id=session_id,
                            character_id=int(character_id or 0),
                            npc_id=b_name,
                            name=b_name,
                            delta_score=int(b_del),
                        )

        if not is_gift:
            eff_tid = topic_id or social_topic_id or f"{cat}:dialogue_turn"
            pacing.record_topic_resolution(
                session_id,
                int(character_id or 0),
                npc_name,
                topic_id=eff_tid,
                category=cat,
                outcome_tier=tier,
                current_day=cur_day,
                current_minute=cur_min,
                venue_leaf=venue_leaf,
                turn_updated=turn_number,
            )
            if tier in ("fail", "failure", "crit_fail", "critical_failure"):
                pills.append(
                    locales.build_turn_feedback_pill_payload("topic_locked", detail=npc_name, lang=lang, tone="warning")
                )

    # Compute per-turn Vibe shift per Spec §3.3
    if hit_disliked_gift:
        vibe_delta = -4
    elif is_crit_success:
        vibe_delta = 3
    elif is_success:
        vibe_delta = 2 if (topic_alignment == "liked" or stance_delta < 0 or is_common_ground or is_steered_reply) else 1
    elif is_crit_fail:
        vibe_delta = -5
    elif is_fail:
        vibe_delta = -3 if (topic_alignment == "disliked" or stance_delta > 0) else -2
    elif is_free_hostile:
        vibe_delta = -4
    elif str(act.get("interaction_tone") or "").strip().lower() in ("warm", "flirtatious"):
        vibe_delta = 1
    else:
        vibe_delta = 0

    if is_steered_reply and not (is_fail or is_crit_fail):
        vibe_delta += 1
    if drain_info["is_stale"]:
        vibe_delta -= 1
    if stance_vibe and not hit_disliked_gift and not is_crit_fail:
        vibe_delta += stance_vibe
    vibe_delta += int(priv_mod["vibe_delta"] or 0)

    active_quest_blob = str(db.get_quests(session_id, status="active") or []).lower()
    is_party_member = any(
        isinstance(pm, dict) and str(pm.get("name") or "").strip().lower() == n_low
        for pm in (db.get_session_party_npcs(session_id) or [])
    )
    party_roster_low = party_names_low | {
        str(pm.get("name") or "").strip().lower()
        for pm in (db.get_session_party_npcs(session_id) or [])
        if isinstance(pm, dict) and pm.get("name")
    }
    is_quest_stationed_here = bool(
        (target_scene_npc or {}).get("quest_protected")
        or (target_scene_npc or {}).get("is_quest_giver")
        or (n_low in active_quest_blob)
    )
    is_duty_or_non_contact = bool(not contact_eligible or _is_duty_stationed_npc(target_scene_npc, contact_obj))

    from mechanics.intimacy.desire_room import is_session_in_desire_room

    _t_npc_basic = (target_scene_npc or {}).get("basic_info")
    if isinstance(_t_npc_basic, str):
        try:
            _t_npc_basic = json.loads(_t_npc_basic)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            _t_npc_basic = {}
    in_desire_room_now = bool(is_session_in_desire_room(sess))
    is_desire_partner = bool(
        (target_scene_npc or {}).get("is_desire_room_partner")
        or (isinstance(_t_npc_basic, dict) and _t_npc_basic.get("is_desire_room_partner"))
        or str((target_scene_npc or {}).get("npc_id") or "").startswith("desire_")
    )
    cannot_walk_away = bool(in_desire_room_now or is_desire_partner)
    is_romantic_continuity = bool(
        is_accept_active_bid
        or act.get("_romantic_ladder")
        or (social_cat in ("flirty", "lewd") and pre_vibe_tier in ("warm", "clicking"))
    )

    cur_dps_before = list(outcome.get("dialogue_partners") or sess.get("dialogue_partners") or [])
    comp_after = pacing.apply_social_energy_and_vibe_turn(
        session_id,
        npc_name,
        drain=int(drain_info["drain"]),
        vibe_delta=vibe_delta,
        category=social_cat,
        profile=npc_profile,
        current_day=cur_day,
        current_minute=cur_min,
        scenario=scen,
        outcome_tier=tier,
        is_quest_stationed_here=is_quest_stationed_here,
        is_party_member=is_party_member,
        is_duty_or_non_contact=is_duty_or_non_contact,
        cannot_walk_away=cannot_walk_away,
        harsh_rebuke=bool(
            priv_mod["harsh_rebuke"]
            or is_free_hostile
            or (bool(act.get("is_cruel")) and (is_fail or is_crit_fail))
        ),
        is_romantic_continuity=is_romantic_continuity,
        is_free_hostile=is_free_hostile,
        is_on_date=is_on_date,
        ambient_vibe_lift=ambient_vibe_lift,
        relationship_score=cur_score_now,
        is_new_hangout=pre_is_new_hangout,
        social_energy_bonus=pl_se_bonus,
        turn_updated=turn_number,
    )
    if cha_hangout_bonus_applied and session_id:
        try:
            _cd_raw = comp_after.get("drive_state_json") or "{}"
            _cd_obj = json.loads(_cd_raw) if isinstance(_cd_raw, str) else dict(_cd_raw)
            if not isinstance(_cd_obj, dict):
                _cd_obj = {}
            _cd_obj["last_cha_hangout_bonus_day"] = int(cur_day)
            db.upsert_npc_social_composure(
                session_id,
                npc_name,
                drive_state_json=json.dumps(_cd_obj),
                turn_updated=turn_number,
            )
            comp_after["drive_state_json"] = json.dumps(_cd_obj)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    # Once-per-day Second Wind on liked gift or successful walk-along (Spec §3.4 #4)
    if (is_gift and adj_delta > 0 and not hit_disliked_gift) or (is_walk_along and succeeded):
        sw = pacing.grant_second_wind(
            session_id,
            npc_name,
            current_day=cur_day,
            current_minute=cur_min,
            scenario=scen,
            turn_updated=turn_number,
        )
        if sw.get("granted"):
            comp_after = dict(sw["state"])
            pills.append(
                locales.build_turn_feedback_pill_payload("second_wind", detail=npc_name, lang=lang, tone="positive")
            )

    c_st = str(comp_after.get("composure_state") or "composed")
    if int(comp_after.get("current_composure", 100)) <= 0:
        dep_pill = _sync_extended_stay_energy_departure(
            session,
            outcome,
            npc_name,
            vibe_tier=str(comp_after.get("vibe_tier") or "casual"),
            lang=lang,
        )
        if dep_pill is not None:
            pills.append(dep_pill)
        elif c_st == "cold_shoulder":
            pills.append(
                locales.build_turn_feedback_pill_payload("cold_shoulder", detail=npc_name, lang=lang, tone="warning")
            )
        elif c_st == "focus_on_road":
            pills.append(
                locales.build_turn_feedback_pill_payload("focus_on_road", detail=npc_name, lang=lang, tone="warning")
            )
        elif c_st == "walked_away" and not cannot_walk_away:
            _remove_npc_from_scene_and_partners(session, outcome, npc_name, remove_from_scene=True)

    # Group conversation ripples across listening partners (Spec §7.4)
    if len(cur_dps_before) >= 2 and not is_exempt:
        pills.extend(
            _apply_group_conversation_ripples(
                session_id=session_id,
                character_id=int(character_id or 0),
                addressed_npc_name=npc_name,
                group_partners=cur_dps_before,
                base_turn_drain=int(drain_info["drain"]),
                social_cat=social_cat,
                social_topic_id=social_topic_id,
                matched_hobbies=matched_hobbies,
                action_text=str(act.get("label") or act.get("text") or ""),
                action_sub_intent=str(act.get("sub_intent") or "").strip().lower(),
                action_intent=act_intent,
                has_bystanders=bool(present_bystanders),
                session=session,
                outcome=outcome,
                all_scene_npcs=all_scene_npcs,
                earshot_character_ids=earshot_cids,
                cur_day=cur_day,
                cur_min=cur_min,
                scen=scen,
                lang=lang,
                turn_number=turn_number,
                is_nsfw=is_nsfw,
                party_names_low=party_roster_low,
                active_quest_blob=active_quest_blob,
                cannot_walk_away_room=in_desire_room_now,
            )
        )

    # Visual room auto-discovery of hobby (Spec §6.5) + dialogue discovery of topics/hobbies/seasonal tastes
    if contact_eligible:
        pills.extend(
            _maybe_discover_dialogue_facts(
                session_id,
                int(character_id or 0),
                npc_name,
                topic_id=topic_id,
                social_topic_id=social_topic_id,
                matched_hobbies=matched_hobbies,
                action=act,
                profile=npc_profile,
                earshot_character_ids=earshot_cids,
                turn_number=turn_number,
                scen=scen,
                lang=lang,
            )
        )
        pills.extend(
            _maybe_discover_observed_hobby(
                session_id,
                int(character_id or 0),
                npc_name,
                target_scene_npc,
                npc_profile,
                earshot_character_ids=earshot_cids,
                turn_number=turn_number,
                lang=lang,
            )
        )

    band_after = pacing.derive_energy_band_and_vibe(
        int(comp_after.get("current_composure") if comp_after.get("current_composure") is not None else npc_profile.max_social_energy),
        int(comp_after.get("max_composure") or npc_profile.max_social_energy),
        int(comp_after.get("vibe_score") or 0),
        c_st,
        clear_the_air_required=bool(int(comp_after.get("clear_the_air_required") or 0) == 1),
    )
    mood_str = str(comp_after.get("mood") or "Engaged")
    mood_payload = {
        "npc_name": npc_name,
        "mood": mood_str,
        "mood_label": locales.get_mood_label(mood_str, lang=lang),
        "composure_state": c_st,
        "clear_the_air": bool(int(comp_after.get("clear_the_air_required") or 0) == 1),
        "energy_band": band_after["energy_band"],
        "energy_pct": band_after["energy_pct"],
        "vibe_score": band_after["vibe_score"],
        "vibe_tier": band_after["vibe_tier"],
    }
    return {
        "delta": final_delta,
        "pills": pills,
        "mood_payload": mood_payload,
    }


def finalize_v50_social_turn(
    session_id: int,
    character_id: int,
    *,
    outcome: dict[str, Any],
    session: dict[str, Any] | None,
    actions: list[Any] | None,
    party: list[Any] | None,
    all_scene_npcs: list[Any] | None,
    handled_npc_ids: set[str],
    accumulated_pills: list[dict[str, Any]],
    latest_mood: dict[str, Any] | None,
    is_intimate_turn: bool,
    turn_number: int,
    snapshot_db: bool = True,
) -> None:
    """Drains Composure for non-contact partners (Merchants/Faculty), attaches UI mood/pills, and snapshots turn."""
    if not session_id:
        return
    sess = session if isinstance(session, dict) else {}
    primary_act = actions[0] if (actions and isinstance(actions[0], dict)) else None
    _out_dps = outcome.get("dialogue_partners")
    active_dps = list(
        _out_dps
        if ("dialogue_partners" in outcome and _out_dps is not None)
        else (sess.get("dialogue_partners") or [])
    )
    if not is_intimate_turn and active_dps:
        _p_intent = str((primary_act or {}).get("intent") or "").strip().lower()
        _cand_tgt = (
            str((primary_act or {}).get("target_npc") or "").strip()
            if (_p_intent == "accompanied_travel" or not is_movement_intent(_p_intent))
            else ""
        )
        _known_scene_or_dp = {str(x).strip().lower() for x in active_dps if str(x or "").strip()}
        for _sn in (all_scene_npcs or []):
            _sn_nm = (_sn.get("name") if isinstance(_sn, dict) else str(_sn or "")).strip()
            if _sn_nm:
                _known_scene_or_dp.add(_sn_nm.lower())
        if _cand_tgt and _cand_tgt.lower() not in _known_scene_or_dp:
            _cand_tgt = ""
        lead_dp = (_cand_tgt or str(active_dps[0] or "")).strip()
        if lead_dp and db.canon_social_npc_id(lead_dp) not in handled_npc_ids:
            extra = apply_v50_social_turn_for_npc(
                session_id=session_id,
                character_id=character_id,
                npc_name=lead_dp,
                raw_delta=0,
                action=primary_act,
                session=session,
                outcome=outcome,
                party=party,
                all_scene_npcs=all_scene_npcs,
                is_intimate_turn=is_intimate_turn,
                turn_number=turn_number,
                contact_eligible=False,
            )
            accumulated_pills.extend(extra.get("pills") or [])
            if extra.get("mood_payload"):
                latest_mood = extra["mood_payload"]

    dedup_pills: list[dict[str, Any]] = []
    seen_p: set[tuple[str, str]] = set()
    for p in accumulated_pills:
        if not isinstance(p, dict):
            continue
        pk = (str(p.get("key") or ""), str(p.get("detail") or ""))
        if pk not in seen_p:
            seen_p.add(pk)
            dedup_pills.append(p)

    outcome["social_feedback_pills"] = dedup_pills
    if latest_mood and active_dps:
        outcome["active_dialogue_mood"] = latest_mood
    else:
        outcome["active_dialogue_mood"] = None

    if isinstance(session, dict):
        session["social_feedback_pills"] = dedup_pills
        session["active_dialogue_mood"] = outcome["active_dialogue_mood"]

    if snapshot_db:
        db.snapshot_session_social_state_for_turn(session_id, turn_number)
