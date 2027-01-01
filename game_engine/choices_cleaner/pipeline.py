"""Core multi-stage choice normalization, open-hub NPC injection, pruning, and enrichment pipeline."""
from __future__ import annotations

from contextlib import nullcontext
import re
from typing import Any, List, Sequence

import db
from db import STAT_COLUMN
import game_engine
from content import namegen
from content import scenario_data
from game_engine.text.matching import matches_keyword_boundary
from mechanics.world.venues.mobility import is_dialogue_partner as _is_dialogue_partner
from .dialogue_stage import _filter_and_enrich_dialogue_choices, _hydrate_intimate_scene_state
from .inventory_rules import (
    _extract_offered_item_and_target,
    _get_player_inventory_items,
    _is_exempt_offering,
    _is_item_in_inventory,
    infer_choice_stat_and_dc,
    is_dialogue_exit_action,
    is_exempt_free_action,
    is_malformed_choice_label,
)
from .stems import (
    DEFAULT_STAT_FALLBACK_LABELS,
    MAX_CHOICE_PIPELINE_INPUT,
    _RECRUIT_CHOICE_KEYWORDS,
    _get_effective_first_name,
    _is_generic_examine_choice,
    _safe_int,
    _strip_leading_emojis,
    _strip_wrapping_quotes,
    deduplicate_redundant_choices,
    truncate_choice_label,
)

_ABSENT_TOKEN_STOPWORDS = frozenset({
    "the", "and", "one", "two", "red", "old", "new", "man", "guy",
    "boy", "her", "she", "him", "his", "well", "will", "can", "may",
})

_LEADING_CHOICE_STAT_PREFIX_RE = re.compile(
    r"^(?:[\[<]?\s*(?:STR|PER|END|CHA|INT|AGI|LUK|WIS|VIT|ITEM|NONE|FREE)\s*[\]>]?\s*\|\s*(?:[\[<]?\s*(?:(?:DC|REQ|REQUIREMENT)\s*[:=]?\s*)?\d{1,2}\s*[\]>]?\s*\|\s*)?)+",
    re.IGNORECASE,
)

_LEADING_LEAKED_TOPIC_PREFIX_RE = re.compile(
    r"^(?:"
    r"(?:topic_id|category|target_prop_slug|prop_slug|prop_action|intent|sub_intent|ends_dialogue|dismisses_npc|quest_id|mp_cost|gold_spent)\s*[:=]\s*[^\s|]*\s*\|\s*"
    r"|(?:target|target_npc)\s*[:=]\s*[^|]*\|\s*"
    r"|(?:get_to_know|friendly_situational|humor_banter|flirt_chemistry|friction_rivalry|callbacks_history|clear_the_air|deep_vulnerability|romantic_warm|direct_reply|intimate_[a-z0-9_]+|ability_[a-z0-9_]+):[a-z0-9_.-]+\s*\|\s*"
    r")+",
    re.IGNORECASE,
)

_LEAKED_TOPIC_SEG_RE = re.compile(
    r"(?:topic_id\s*[:=]\s*([^\s|]+)|category\s*[:=]\s*([^\s|]+)|((?:get_to_know|friendly_situational|humor_banter|flirt_chemistry|friction_rivalry|callbacks_history|clear_the_air|deep_vulnerability|romantic_warm|direct_reply|intimate_[a-z0-9_]+|ability_[a-z0-9_]+):[a-z0-9_.-]+))",
    re.IGNORECASE,
)

_EMPTY_TOPIC_PLACEHOLDERS = frozenset({"", "none", "null", "n/a", "na", "-", "—"})


def _extract_leaked_topic_meta(label: str) -> tuple[str, str]:
    """Extract leaked topic_id/category from a leading pipe metadata prefix before stripping."""
    after_stat = _LEADING_CHOICE_STAT_PREFIX_RE.sub("", str(label or "")).lstrip()
    m_pref = _LEADING_LEAKED_TOPIC_PREFIX_RE.match(after_stat)
    if not m_pref:
        return "", ""
    tid = ""
    cat = ""
    for m in _LEAKED_TOPIC_SEG_RE.finditer(m_pref.group(0)):
        if m.group(1) and not tid:
            cand = m.group(1).strip().strip("\"'").strip()
            if cand.lower() not in _EMPTY_TOPIC_PLACEHOLDERS:
                tid = cand
        elif m.group(2) and not cat:
            cand = m.group(2).strip().strip("\"'").strip().lower()
            if cand not in _EMPTY_TOPIC_PLACEHOLDERS:
                cat = cand
        elif m.group(3) and not tid:
            cand = m.group(3).strip().strip("\"'").strip()
            if cand.lower() not in _EMPTY_TOPIC_PLACEHOLDERS:
                tid = cand
    if tid and not cat and ":" in tid:
        cat = tid.split(":", 1)[0].lower()
    return tid, cat


def _strip_leading_choice_stat_prefix(label: str) -> str:
    """Strip any leaked leading `STAT | [DC |]`, social `topic_id`/`category` pipe prefix, or stray unmatched trailing `]`."""
    out = str(label or "").strip()
    while True:
        nxt = _LEADING_CHOICE_STAT_PREFIX_RE.sub("", out).strip()
        nxt = _LEADING_LEAKED_TOPIC_PREFIX_RE.sub("", nxt).strip()
        if nxt == out:
            break
        out = nxt
    if out and "[" not in out and out.endswith("]"):
        out = out[:-1].rstrip()
    return out

_PRESERVED_EXTRA_CHOICE_KEYS = (
    "hit_chance",
    "choice_type",
    "attack_type",
    "action_category",
    "dual_wield",
    "stance",
    "label_detail",
    "spell_id",
    "combat_target",
    "combat_tactical_archetype",
    "item_name",
    "item",
    "item_consumed",
    "skip_minutes",
    "sleep_mode",
    "approach",
    "gold_cost",
    "dc_mod",
    "clue_source_id",
    "is_bonus_clue",
    "_priority_slot",
    "clue_pair_ids",
    "is_phase2_choice",
    "incursion_action",
    "incursion_id",
    "breach_id",
    "offering_item_name",
    "trap_choice_kind",
    "is_anomaly_inquiry",
    "_npc_speak_choice",
    "_companion_speak_choice",
    "_pinned_dialogue_exit",
    "sapience",
    "dossier_revealed",
    "taboo_exploited_stat",
    "property_id",
    "price",
    "topic_id",
    "category",
    "is_covert_ability",
    "is_direct_reply",
    "is_cruel",
    "_seed_reconciled",
    "_band",
    "_privacy_nudge",
    "is_privacy_nudge",
    "_relocation_tier",
    "_partner_treating_love_hotel",
    "_requires_residence_unlock",
    "_fogged_residence_npc",
    "_partner_on_shift",
    "suite_fee",
    "_convince_stay",
    "departure_action",
    "event_key",
    "_active_quest_inquiry",
    "_is_world_rumor_inquiry",
    "_is_break_the_news",
    "linked_quest_id",
    "_topic_sig",
    "_deterministic_supplement",
    "_quest_dialogue_handoff",
    "_access_barrier",
    "site_action",
    "site_id",
    "_intimate_scene_choice",
    "pickup_item_name",
    "_stealth_injected",
    "target_prop_slug",
    "prop_action",
    "patron_id",
    "payment_mode",
    "pact_tier",
    "pact_channel",
    "_tactical_cover_choice",
    "action_lens",
    "sub_intent",
    "pref_ids",
    "scandal_partner_key",
    "is_combat_sim_choice",
    "is_desire_room_choice",
)

_SERVER_STAMPED_EXTRA_CHOICE_KEYS = (
    "_free_bid",
    "free_bid",
    "_accept_active_bid",
    "accept_active_bid",
    "_is_bid_decline",
    "want_id",
    "want_category",
    "pref_ids",
    "bid_type",
    "stage_target",
    "round_two",
    "finish_me",
    "guaranteed_consent",
    "partner_treating_love_hotel",
    "requires_residence_unlock",
    "fogged_residence_npc",
    "suite_fee",
    "create_alcove_spec",
    "_auto_injected_bystander",
    "_overhear_choice",
    "_realm_portal",
    "_demoted_repeat",
    "_anomalous_approved_recruit",
    "_secret_privacy_context",
    "cast_mode",
    "imbue_element",
    "item_id",
    "tactical_tags",
    "disabled",
    "locked_by_restraint",
    "auto_hit",
    "action_priority",
    "can_afford",
    "is_ultimate",
    "pip_cost",
    "cast_mode_locked",
    "weakness_coverage",
    "relic_harmony",
    "resonance_active",
    "grants_cover",
    "cover_bonus",
    "cover_tier",
    "is_break_free",
    "is_taboo_exploit",
    "_combat_deck_card",
)


def _parse_and_normalize_raw_choices(
    cls,
    choices: list,
    *,
    scenario: str,
    location: str,
    char: dict | None,
    dialogue_partner: str | list | None,
    current_npcs: list | None,
    session_id: int | None,
    is_non_combat: bool,
    session: dict | None = None,
    exited_partners: Sequence[str] | None = None,
    suppress_intimate_partner_recovery: bool = False,
) -> tuple[list[dict], List[str]]:
    """Stage 1: Parse dialogue partners, normalize raw choice entries, and apply appointment embargo."""
    from mechanics.magic.spells.arts import resolve_spell_system_mode
    from mechanics.narrative.scene.intent import IntentContext, resolve_action_intent
    from mechanics.characters.rosters.anomalous_npc_tags import TAG_CIVILIAN, classify_anomalous_npc_tag
    from mechanics.intimacy.intimate_excitement import is_intimate_action_label
    from mechanics.characters.physical_state import is_erotic_intimate_contact
    from mechanics.social.relationships.relationships_engine import normalize_recruitment_choice_label
    from mechanics.world.locations import get_primary_location_name
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    from mechanics.world.waypoints import check_location_matches_waypoint

    _spell_sys_mode_cc = resolve_spell_system_mode(scenario)

    partners_list: List[str] = []
    if dialogue_partner:
        raw_dp_items = (
            dialogue_partner if isinstance(dialogue_partner, list) else [dialogue_partner]
        )
        for raw_dp in raw_dp_items:
            for chunk in str(raw_dp).split(","):
                for sp in chunk.split(" and "):
                    if sp.strip():
                        partners_list.append(sp.strip())

    active_appts: list = []
    if session_id:
        try:
            active_appts = db.get_active_rendezvous_appointments(session_id) or []
        except Exception:
            active_appts = []

    cleaned: list[dict] = []
    if isinstance(choices, list):
        for c in choices[:MAX_CHOICE_PIPELINE_INPUT]:
            if isinstance(c, str):
                raw_s = game_engine.sanitize_internal_tags_and_raw_stats(str(c).strip()).strip()
                leaked_tid, leaked_cat = _extract_leaked_topic_meta(raw_s)
                label_str = _strip_leading_choice_stat_prefix(raw_s)
                if not label_str or is_malformed_choice_label(label_str):
                    continue
                stat, req_v = infer_choice_stat_and_dc(label_str, char=char)
                if label_str.startswith("[") and "]" in label_str:
                    prefix = label_str[1 : label_str.index("]")].upper()
                    if prefix in (
                        "AGI",
                        "CHA",
                        "STR",
                        "INT",
                        "PER",
                        "END",
                        "LUK",
                        "WIS",
                        "VIT",
                        "ITEM",
                        "NONE",
                        "FREE",
                    ):
                        stat = prefix
                        req_v = (
                            10
                            if prefix
                            in ("AGI", "CHA", "STR", "INT", "PER", "END", "LUK", "WIS", "VIT")
                            else 0
                        )
                c = {
                    "label": label_str,
                    "stat": stat,
                    "requirement": req_v,
                    "mp_cost": 0,
                    "is_phase2_choice": True,
                }
                if leaked_tid:
                    c["topic_id"] = leaked_tid
                if leaked_cat:
                    c["category"] = leaked_cat
            elif not isinstance(c, dict):
                continue

            raw_label = c.get("label") or c.get("text") or c.get("action")
            raw_lbl_str = (
                game_engine.sanitize_internal_tags_and_raw_stats(str(raw_label).strip()).strip()
                if raw_label is not None
                else ""
            )
            leaked_m = re.match(
                r"^[\[<]?\s*(STR|PER|END|CHA|INT|AGI|LUK|WIS|VIT|ITEM|NONE|FREE)\s*[\]>]?\s*\|\s*(?:[\[<]?\s*(?:(?:DC|REQ|REQUIREMENT)\s*[:=]?\s*)?(\d{1,2})\s*[\]>]?\s*\|\s*)?",
                raw_lbl_str,
                re.IGNORECASE,
            )
            leaked_tid_d, leaked_cat_d = _extract_leaked_topic_meta(raw_lbl_str) if raw_lbl_str else ("", "")
            label_str = _strip_leading_choice_stat_prefix(raw_lbl_str) if raw_lbl_str else ""
            if not label_str or is_malformed_choice_label(label_str):
                continue
            if (leaked_tid_d and not c.get("topic_id")) or (leaked_cat_d and not c.get("category")):
                c = dict(c)
                if leaked_tid_d and not c.get("topic_id"):
                    c["topic_id"] = leaked_tid_d
                if leaked_cat_d and not c.get("category"):
                    c["category"] = leaked_cat_d
            if leaked_m and str(c.get("stat") or "").upper() in ("", "NONE", "FREE"):
                c = dict(c)
                parsed_st = leaked_m.group(1).upper()
                c["stat"] = "NONE" if parsed_st == "FREE" else parsed_st
                if leaked_m.group(2) is not None and int(c.get("requirement") or 0) <= 0:
                    c["requirement"] = 0 if c["stat"] in ("NONE", "ITEM") else max(0, min(15, int(leaked_m.group(2))))
            if _is_generic_examine_choice(c, label_str):
                continue
            label_lower = label_str.lower()

            stat = c.get("stat")
            if not isinstance(stat, str) or (
                stat not in STAT_COLUMN and stat not in ("ITEM", "NONE", "FREE")
            ):
                if label_str.startswith("[") and "]" in label_str:
                    prefix = label_str[1 : label_str.index("]")].upper()
                    stat = (
                        prefix
                        if (prefix in STAT_COLUMN or prefix in ("ITEM", "NONE", "FREE"))
                        else "AGI"
                    )
                else:
                    stat = "AGI"

            req_val = c.get("requirement")
            if req_val is None:
                req_val = c.get("dc", 6)
            requirement = (
                cls._safe_int(req_val, default=6)
                if cls is not None and hasattr(cls, "_safe_int")
                else _safe_int(req_val, default=6)
            )

            mp_val = c.get("mp_cost", 0)
            mp_cost = (
                cls._safe_int(mp_val, default=0)
                if cls is not None and hasattr(cls, "_safe_int")
                else _safe_int(mp_val, default=0)
            )

            is_party_recruit = c.get("intent") == "party_recruit" or matches_keyword_boundary(
                label_lower, _RECRUIT_CHOICE_KEYWORDS
            )
            if is_non_combat and is_party_recruit:
                continue
            t_npc_rec = str(c.get("target_npc") or "").strip()
            if not t_npc_rec and partners_list:
                for p_cand in partners_list:
                    if p_cand and p_cand.lower() in label_lower:
                        t_npc_rec = p_cand
                        break
                if not t_npc_rec and len(partners_list) == 1:
                    t_npc_rec = partners_list[0]
            if is_party_recruit and session_id:
                try:
                    if scenario_data.is_anomalous_incursions_scenario(scenario):
                        scene_ent_cc = next(
                            (
                                n
                                for n in (current_npcs or [])
                                if isinstance(n, dict)
                                and t_npc_rec
                                and str(n.get("name") or "").strip().lower() == t_npc_rec.lower()
                            ),
                            None,
                        )
                        if (
                            t_npc_rec
                            and classify_anomalous_npc_tag(
                                scene_ent_cc or t_npc_rec, session_id=session_id, scen_key=scenario
                            )
                            == TAG_CIVILIAN
                        ):
                            continue
                except Exception:
                    pass

            has_explicit_quest_tag = bool(
                c.get("is_quest_action")
                or c.get("is_story_quest")
                or c.get("is_climax_action")
                or "sq-" in str(c.get("quest_id", "")).lower()
                or any(
                    k in label_lower
                    for k in (
                        "[story climax",
                        "[höhepunkt der geschichte",
                        "[kemuncak cerita",
                        "[punkt kulminacyjny",
                        "[剧情高潮",
                        "[story quest",
                        "[hauptquest",
                        "[misi utama",
                        "[zadanie główne",
                        "[主线任务",
                        "[bounty",
                        "[kopfgeld",
                        "[ganjaran",
                        "[zlecenie",
                        "[悬赏",
                    )
                )
            )
            _preserve_anom_brackets = bool(
                c.get("is_anomaly_inquiry")
                or c.get("intent") == "property_purchase"
                or c.get("incursion_action")
                or c.get("trap_choice_kind")
                or (c.get("_server_stamped") and c.get("sapience"))
                or str(c.get("approach") or "").startswith(("nh_", "anomaly_", "question_trap"))
            )
            if _preserve_anom_brackets and not has_explicit_quest_tag:
                clean_label_str = label_str.strip()
            else:
                clean_label_str = (
                    re.sub(
                        r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[(?:Main|Side|Optional[^\]\r\n]*|Quest|Meetup|Treffen|Pertemuan|Spotkanie|碰头|碰面|会面|Story Quest(?:\s*\|[^\]\r\n]+)?|Hauptquest(?:\s*\|[^\]\r\n]+)?|Misi Utama(?:\s*\|[^\]\r\n]+)?|Zadanie Główne(?:\s*\|[^\]\r\n]+)?|主线任务(?:\s*\|[^\]\r\n]+)?|Bounty(?:\s*\|[^\]\r\n]+)?|Kopfgeld(?:\s*\|[^\]\r\n]+)?|Ganjaran(?:\s*\|[^\]\r\n]+)?|Zlecenie(?:\s*\|[^\]\r\n]+)?|悬赏(?:\s*\|[^\]\r\n]+)?|Story Climax(?:\s*-\s*[^\]\r\n]+)?|Höhepunkt der Geschichte(?:\s*-\s*[^\]\r\n]+)?|Kemuncak Cerita(?:\s*-\s*[^\]\r\n]+)?|Punkt Kulminacyjny(?:\s*-\s*[^\]\r\n]+)?|剧情高潮(?:\s*-\s*[^\]\r\n]+)?)\]\s*)+",
                        "",
                        _strip_leading_emojis(label_str),
                        flags=re.IGNORECASE,
                    ).strip()
                    or _strip_leading_emojis(label_str)
                )
            clean_label_str = game_engine.sanitize_internal_tags_and_raw_stats(
                clean_label_str
            ).strip()
            if (
                not clean_label_str
                or clean_label_str.lower() in ("act", "action", "choice", "none", "null")
                or is_malformed_choice_label(clean_label_str)
            ):
                clean_label_str = getattr(
                    cls, "STAT_FALLBACK_LABELS", DEFAULT_STAT_FALLBACK_LABELS
                ).get(stat, "Take action")
            elif is_party_recruit:
                try:
                    clean_label_str = normalize_recruitment_choice_label(
                        clean_label_str, scenario=scenario, target_npc=t_npc_rec
                    )
                except Exception:
                    pass

            if active_appts:
                try:
                    is_embargoed_leak = False
                    for appt in active_appts:
                        if appt.get("is_confidential") and appt.get("topic"):
                            appt_loc = appt.get("rendezvous_location", "")
                            if not (
                                check_location_matches_waypoint(location, appt_loc)
                                or check_location_matches_waypoint(appt_loc, location)
                            ):
                                top_words = [
                                    w
                                    for w in re.split(r"\W+", appt["topic"].lower())
                                    if len(w) >= 4
                                    and w
                                    not in ("with", "about", "that", "this", "from", "the", "their")
                                ]
                                if any(w in label_lower for w in top_words):
                                    is_embargoed_leak = True
                                    break
                    if is_embargoed_leak:
                        continue

                    for appt in active_appts:
                        appt_loc = appt.get("rendezvous_location", "")
                        n_name = appt.get("npc_name", "")
                        if appt_loc and n_name:
                            appt_p = get_primary_location_name(appt_loc).lower()
                            if (
                                appt_p
                                and appt_p in label_lower
                                and "(meetup:" not in clean_label_str.lower()
                            ):
                                clean_label_str = f"{clean_label_str} (Meetup: {n_name})"
                                break
                except Exception:
                    pass

            _is_intimate_lbl = is_intimate_action_label(clean_label_str)
            _dp_items = (
                dialogue_partner
                if isinstance(dialogue_partner, list)
                else ([dialogue_partner] if dialogue_partner else [])
            )
            _dp_str = str(_dp_items[0] if _dp_items else "").strip()
            ctx_early = IntentContext(
                dialogue_partner=_dp_str,
                dialogue_partners=[str(p).strip() for p in _dp_items if p],
                current_zone=location,
                present_npcs=current_npcs or [],
                scenario=scenario,
            )
            parsed_early = resolve_action_intent(
                c if isinstance(c, dict) else clean_label_str, ctx_early
            )
            early_intent = c.get("intent") or (
                parsed_early.category.value if parsed_early else "general_action"
            )
            early_sub_intent = c.get("sub_intent") or (
                parsed_early.sub_target if parsed_early else ""
            )
            early_target_npc = _strip_wrapping_quotes(
                c.get("target_npc") or (parsed_early.target_entity if parsed_early else "")
            )
            if _spell_sys_mode_cc == "none":
                _act_cat_cc = str(c.get("action_category") or "").strip().lower()
                _intent_cc = str(early_intent or c.get("intent") or "").strip().lower()
                _sub_cc = str(early_sub_intent or c.get("sub_intent") or "").strip().lower()
                if (
                    c.get("spell_id")
                    or _act_cat_cc == "magic"
                    or _intent_cc in ("cast_spell", "magic")
                    or _sub_cc in ("cast_spell", "magic", "combat_magic")
                ):
                    continue

            _is_server_stamped = bool(
                c.get("_server_stamped") or c.get("_python_verified_quest") or c.get("_priority_slot")
            )
            if _is_intimate_lbl:
                _verified_quest = False
            elif "_python_verified_quest" in c:
                _verified_quest = bool(c.get("_python_verified_quest"))
            elif _is_server_stamped or not session_id:
                _verified_quest = bool(c.get("is_quest_action", False))
            else:
                _verified_quest = False

            _has_legit_mp_mechanic = bool(
                c.get("spell_id")
                or c.get("is_covert_ability")
                or _is_server_stamped
                or c.get("_deterministic_supplement")
                or c.get("incursion_action")
            )
            safe_mp_cost = max(0, min(250, mp_cost)) if _has_legit_mp_mechanic else 0

            entry_dict = {
                "label": truncate_choice_label(clean_label_str),
                "stat": stat,
                "requirement": max(0, min(20, requirement)),
                "mp_cost": safe_mp_cost,
                "gold_spent": max(
                    0, _safe_int(c.get("gold_spent", c.get("gold_cost", 0)), default=0) or 0
                ),
                "triggers_loot_roll": bool(c.get("triggers_loot_roll", False)),
                "is_fallback": bool(c.get("is_fallback", False)),
                "_server_stamped": bool(_is_server_stamped or _verified_quest),
                "_python_verified_quest": _verified_quest,
                "is_quest_action": _verified_quest,
                "is_climax_action": bool(c.get("is_climax_action", False) and _verified_quest),
                "is_premature_climax": bool(
                    c.get("is_premature_climax", False) and _verified_quest
                ),
                "rush_climax": bool(
                    c.get("rush_climax", False)
                    and (_verified_quest or _is_server_stamped or not session_id)
                ),
                "off_hours_fallback": bool(
                    c.get("off_hours_fallback", False)
                    and (_verified_quest or _is_server_stamped or not session_id)
                ),
                "is_story_quest": bool(c.get("is_story_quest", False) and _verified_quest),
                "breakthrough_leveraged": bool(c.get("breakthrough_leveraged", False))
                if (_is_server_stamped or _verified_quest or not session_id)
                else False,
                "intent": early_intent,
                "sub_intent": early_sub_intent,
                "target_npc": early_target_npc,
                "ends_dialogue": bool(c.get("ends_dialogue", False)),
                "dismisses_npc": bool(c.get("dismisses_npc", False)),
                "target_node_id": str(c.get("target_node_id") or "")
                if (_is_server_stamped or not session_id)
                else "",
                "target_location": str(c.get("target_location") or ""),
                "quest_id": c.get("quest_id", "")
                if (_verified_quest or _is_server_stamped or not session_id)
                else "",
                "sub_obj_id": c.get("sub_obj_id")
                if (_verified_quest or _is_server_stamped or not session_id)
                else None,
                "_raw_sub_obj_id": c.get("sub_obj_id")
                if (_is_server_stamped or not session_id)
                else None,
                "stage_index": c.get("stage_index") if _verified_quest else None,
                "contract_type": c.get("contract_type", "")
                if (
                    _verified_quest
                    or (
                        _is_server_stamped
                        and str(c.get("contract_type") or "").strip().lower()
                        in ("chapter_bridge_advance", "chapter_bridge_debrief")
                    )
                )
                else "",
            }
            for _extra_k in _PRESERVED_EXTRA_CHOICE_KEYS:
                if _extra_k in c and c[_extra_k] is not None:
                    val_extra = c[_extra_k]
                    if _extra_k in ("topic_id", "category") and isinstance(val_extra, str):
                        val_extra = _strip_wrapping_quotes(val_extra)
                    entry_dict[_extra_k] = val_extra
            if _is_server_stamped or not session_id:
                for _extra_k in _SERVER_STAMPED_EXTRA_CHOICE_KEYS:
                    if _extra_k in c and c[_extra_k] is not None:
                        entry_dict[_extra_k] = c[_extra_k]
            cleaned.append(entry_dict)

    if not partners_list and session_id and not suppress_intimate_partner_recovery:
        _exited_lows_rec = {
            str(p).strip().lower() for p in (exited_partners or ()) if str(p or "").strip()
        }
        try:
            _cc_phys = (
                (session.get("_physical_state") if isinstance(session, dict) else None)
                or (session.get("physical_state") if isinstance(session, dict) else None)
                or db.get_session_physical_state(session_id)
                or {}
            )
            _cc_ic = str(_cc_phys.get("intimate_contact", ""))
            if is_erotic_intimate_contact(_cc_ic):
                if " with " in _cc_ic:
                    _rec_p = _cc_ic.split(" with ", 1)[1].split("(")[0].strip()
                    if _rec_p and _rec_p.lower() != "partner":
                        for _chunk in _rec_p.split(","):
                            for _sp in _chunk.split(" and "):
                                _sp_s = _sp.strip()
                                if (
                                    _sp_s
                                    and _sp_s.lower() != "partner"
                                    and _sp_s.lower() not in _exited_lows_rec
                                ):
                                    partners_list.append(_sp_s)
                if not partners_list:
                    _cc_sess = db.get_session(session_id) or {}
                    try:
                        _raw_rec_dps = get_session_dialogue_partners(_cc_sess)
                    except Exception:
                        _dp_val = _cc_sess.get("dialogue_partners") or _cc_sess.get(
                            "dialogue_partner"
                        )
                        if isinstance(_dp_val, list):
                            _raw_rec_dps = [str(p).strip() for p in _dp_val if str(p).strip()]
                        elif isinstance(_dp_val, str) and _dp_val.strip():
                            _raw_rec_dps = [_dp_val.strip()]
                        else:
                            _raw_rec_dps = []
                    partners_list = [
                        p
                        for p in _raw_rec_dps
                        if str(p).strip().lower() not in _exited_lows_rec
                    ]
        except Exception:
            pass

    return cleaned, partners_list


def _extract_waiting_outside_low(session_obj: dict | None) -> set[str]:
    """Return lowercased companion names/IDs waiting outside the current restricted area."""
    if not isinstance(session_obj, dict):
        return set()
    raw_wait = (
        session_obj.get("waiting_outside_companions")
        if "waiting_outside_companions" in session_obj
        else (session_obj.get("extra") or {}).get("waiting_outside_companions")
    )
    wait_set: set[str] = set()
    for w_item in (raw_wait or ()):
        if isinstance(w_item, dict):
            for key in ("name", "npc_id"):
                val = str(w_item.get(key) or "").strip().lower()
                if val:
                    wait_set.add(val)
        elif isinstance(w_item, str) and w_item.strip():
            wait_set.add(w_item.strip().lower())
    return wait_set


def _get_companion_speak_prefixes_low() -> tuple[str, ...]:
    """Collect localized lowercased 'Speak with companion:' prefixes from all loaded locales."""
    import localization

    prefixes: list[str] = []
    for mod in (getattr(localization, "LOCALES", None) or {}).values():
        tmpl = str(getattr(mod, "SPEAK_WITH_COMPANION_TEMPLATE", "") or "")
        if "{name}" in tmpl:
            pfx = tmpl.split("{name}", 1)[0].strip().lower()
            if pfx and pfx not in prefixes:
                prefixes.append(pfx)
    if "speak with companion:" not in prefixes:
        prefixes.insert(0, "speak with companion:")
    return tuple(prefixes)


def _is_companion_unavailable(comp: dict, waiting_low: set[str]) -> bool:
    """Return True if a companion is waiting outside, dead/fallen, or anomalous."""
    if (
        comp.get("is_anomalous_entity")
        or comp.get("non_hostile_anomaly")
        or comp.get("anomalous_npc_tag") == "anomaly"
        or comp.get("deceased")
        or comp.get("is_deceased")
    ):
        return True
    nm_low = str(comp.get("name") or "").strip().lower()
    nid_low = str(comp.get("npc_id") or "").strip().lower()
    if (nm_low and nm_low in waiting_low) or (nid_low and nid_low in waiting_low):
        return True
    if "hp" in comp and comp.get("hp") is not None:
        try:
            if int(comp.get("hp") or 0) <= 0:
                return True
        except (TypeError, ValueError):
            pass
    status_list = comp.get("status_effects") or []
    if isinstance(status_list, str):
        status_low = status_list.lower()
    else:
        status_low = " ".join(
            str(s.get("name", s) if isinstance(s, dict) else s)
            for s in status_list
        ).lower()
    return any(tok in status_low for tok in ("unconscious", "fallen", "dead", "deceased", "defeated"))


def _resolve_eligible_party_companions(
    cleaned: list[dict],
    *,
    location: str,
    char: dict | None,
    partners_list: List[str],
    session_id: int | None,
    session: dict | None = None,
    is_active_intimate: bool = False,
) -> tuple[list[str], str]:
    """Return up to 2 eligible companion names plus active language, or ([], lang) when suppressed."""
    sess_obj = (
        dict(session)
        if isinstance(session, dict)
        else (dict(db.get_session(session_id) or {}) if session_id else {})
    )
    lang = str(sess_obj.get("narration_language") or sess_obj.get("language") or "en").strip().lower()[:2] or "en"

    # Suppress in active dialogue or active combat
    if partners_list:
        return [], lang
    from mechanics.combat import is_in_combat

    if game_engine.get_active_enemies(sess_obj) or is_in_combat(sess_obj):
        return [], lang

    # Suppress during active threshold barriers
    stage_st = sess_obj.get("scene_stage_state") if isinstance(sess_obj.get("scene_stage_state"), dict) else {}
    barrier = stage_st.get("active_threshold_barrier")
    if isinstance(barrier, dict) and (barrier.get("barrier_node_id") or barrier.get("label")):
        return [], lang
    if any(isinstance(c, dict) and c.get("_access_barrier") for c in (cleaned or ())):
        return [], lang

    # Suppress during active intimate scenes or grappled/restrained states
    from mechanics.characters.physical_state import _match_actor_key, is_erotic_intimate_contact

    phys = (
        sess_obj.get("_physical_state")
        or sess_obj.get("physical_state")
        or (db.get_session_physical_state(session_id) if session_id else None)
        or {}
    )
    if is_active_intimate:
        return [], lang
    if isinstance(phys, dict):
        ic_str = str(phys.get("intimate_contact", "") or "")
        if is_erotic_intimate_contact(ic_str) or "aftercare" in ic_str.lower():
            return [], lang
        actors = phys.get("actors")
        char_nm = str((char or {}).get("name") or "").strip() if isinstance(char, dict) else ""
        if isinstance(actors, dict) and char_nm:
            m_key = _match_actor_key(char_nm, actors)
            lead_phys = actors.get(m_key) if m_key in actors else None
            if isinstance(lead_phys, dict):
                tether = str(lead_phys.get("tether") or "").strip()
                tether_low = tether.lower()
                if tether and tether_low not in ("none", "false", "") and not any(
                    w in tether_low for w in ("carry", "holding", "carrying")
                ):
                    return [], lang

    # Suppress in companion-restricted realms or nodes
    if session_id:
        eff_nid = str(sess_obj.get("current_node_id") or "").strip()
        if not eff_nid and location:
            try:
                eff_nid = str(db.resolve_node_id_from_location(session_id, location) or "").strip()
            except Exception:
                eff_nid = ""
        if eff_nid:
            try:
                from mechanics.world.locations.realms import get_realm_rules_for_node, parse_node_state_json

                if (get_realm_rules_for_node(session_id, eff_nid) or {}).get("restrict_companions"):
                    return [], lang
                wn = db.get_world_node(session_id, eff_nid)
                if isinstance(wn, dict):
                    wn_state = parse_node_state_json(wn.get("state_json"))
                    if wn.get("restrict_companions") or wn_state.get("restrict_companions"):
                        return [], lang
            except Exception:
                pass

    if "party_npcs" in sess_obj and sess_obj.get("party_npcs") is not None:
        raw_party_npcs = sess_obj.get("party_npcs") or []
    elif session_id:
        try:
            raw_party_npcs = db.get_session_party_npcs(session_id) or []
        except Exception:
            raw_party_npcs = []
    else:
        raw_party_npcs = []

    waiting_low = _extract_waiting_outside_low(sess_obj)
    eligible: list[str] = []
    seen_lows: set[str] = set()
    for comp in raw_party_npcs:
        if isinstance(comp, str):
            c_name = comp.strip()
            c_low = c_name.lower()
            if c_name and c_low not in waiting_low and c_low not in seen_lows:
                seen_lows.add(c_low)
                eligible.append(c_name)
        elif isinstance(comp, dict):
            if _is_companion_unavailable(comp, waiting_low):
                continue
            c_name = str(comp.get("name") or "").strip()
            c_low = c_name.lower()
            if c_name and c_low not in seen_lows:
                seen_lows.add(c_low)
                eligible.append(c_name)
        if len(eligible) >= 2:
            break
    return eligible, lang


def _is_generic_companion_speak_choice(
    ch: dict,
    companion_lows: set[str],
    companion_names: list[str],
) -> bool:
    """Return True when a non-quest choice duplicates generic dialogue initiation for an active companion."""
    if not isinstance(ch, dict) or not companion_lows:
        return False
    if ch.get("is_quest_action") or ch.get("is_story_quest") or ch.get("_quest_dialogue_handoff"):
        return False
    t_npc_low = str(ch.get("target_npc") or "").strip().lower()
    c_intent = str(ch.get("intent") or "").strip().lower()
    c_lbl_low = str(ch.get("label") or "").strip().lower()
    if ch.get("_npc_speak_choice") and (
        t_npc_low in companion_lows
        or any(re.search(rf"\b{re.escape(cn.lower())}\b", c_lbl_low) for cn in companion_names)
    ):
        return True
    if c_intent == "dialogue_init" and t_npc_low in companion_lows:
        return True
    for c_nm in companion_names:
        c_esc = re.escape(c_nm.strip().lower())
        if re.match(
            rf"^(?:speak|talk|converse|chat|greet)\s*(?:with\s+|to\s+)?{c_esc}(?:\s*\(.*?\))?[.!?]?$",
            c_lbl_low,
            re.IGNORECASE,
        ):
            return True
    return False


_CJK_CHAR_RE = re.compile(
    r"[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"
)


def _name_appears_in_label(token_low: str, label_low: str) -> bool:
    """Match an NPC name or unique token inside a choice label across Latin and CJK scripts."""
    if not token_low or not label_low:
        return False
    if _CJK_CHAR_RE.search(token_low):
        return token_low in label_low
    if _CJK_CHAR_RE.search(label_low):
        return bool(
            re.search(rf"(?<![a-z0-9]){re.escape(token_low)}(?![a-z0-9])", label_low)
        )
    return bool(re.search(rf"\b{re.escape(token_low)}\b", label_low))


def _normalize_and_inject_open_hub_choices(
    cleaned: list[dict],
    *,
    scenario: str,
    location: str,
    char: dict | None,
    current_npcs: list | None,
    partners_list: List[str],
    session_id: int | None,
    session: dict | None = None,
    is_active_intimate: bool = False,
    exited_partners: Sequence[str] | None = None,
) -> list[dict]:
    """Open Hub Free-Action Normalizer + present-NPC Speak auto-injector."""
    from mechanics.narrative.scene.intent import IntentContext

    npc_names = [game_engine._get_npc_name(n) for n in (current_npcs or []) if n]
    ctx_hub = IntentContext(
        current_zone=location or "", present_npcs=npc_names, scenario=scenario
    )
    for c in cleaned:
        lbl = c.get("label", "")
        if is_exempt_free_action(c, in_dialogue_mode=False, context=ctx_hub):
            c["stat"] = "NONE"
            c["requirement"] = 0
            c["mp_cost"] = 0
        elif c.get("stat") in ("NONE", "FREE", None, "") or c.get("requirement", 0) <= 0:
            c["stat"], c["requirement"] = infer_choice_stat_and_dc(
                lbl, default_stat="CHA", default_dc=6, char=char
            )

    active_partner_lows = {
        str(p).strip().lower() for p in (partners_list or ()) if str(p or "").strip()
    }
    exited_lows = {
        str(p).strip().lower() for p in (exited_partners or ()) if str(p or "").strip()
    } - active_partner_lows
    if exited_lows:
        cleaned = [
            c
            for c in cleaned
            if not (
                isinstance(c, dict)
                and c.get("_auto_injected_bystander")
                and str(c.get("target_npc") or "").strip().lower() in exited_lows
            )
        ]

    cleaned = [c for c in cleaned if not (isinstance(c, dict) and c.get("_companion_speak_choice"))]
    companion_names, sess_lang = _resolve_eligible_party_companions(
        cleaned,
        location=location,
        char=char,
        partners_list=partners_list,
        session_id=session_id,
        session=session,
        is_active_intimate=is_active_intimate,
    )
    if exited_lows:
        companion_names = [
            nm for nm in companion_names if str(nm or "").strip().lower() not in exited_lows
        ]
    companion_lows = {nm.strip().lower() for nm in companion_names if nm}
    if companion_lows:
        cleaned = [
            c
            for c in cleaned
            if not _is_generic_companion_speak_choice(c, companion_lows, companion_names)
        ]

    import localization

    _lang_key = (sess_lang or "en").lower().strip()[:2]
    _loc_mod = localization.LOCALES.get(_lang_key, localization.LOCALES["en"])
    _en_mod = localization.LOCALES["en"]
    _loc_init_prefixes = tuple(
        str(p or "").strip().lower()
        for p in (
            tuple(getattr(_loc_mod, "DIALOGUE_INIT_PREFIXES", ()) or ())
            + tuple(getattr(_en_mod, "DIALOGUE_INIT_PREFIXES", ()) or ())
        )
        if str(p or "").strip()
    )
    _loc_tmpl_raw = str(getattr(_loc_mod, "SPEAK_WITH_NPC_TEMPLATE", "") or "").strip().lower()
    _loc_tmpl_re = None
    if "{name}" in _loc_tmpl_raw:
        _t_pre, _t_post = _loc_tmpl_raw.split("{name}", 1)
        if _t_pre or _t_post:
            _loc_tmpl_re = re.compile(rf"^{re.escape(_t_pre)}.+{re.escape(_t_post)}")

    missing_npc_choices: list[dict] = []
    if current_npcs and isinstance(current_npcs, list):
        active_npcs = []
        for n in current_npcs:
            if not n:
                continue
            if isinstance(n, dict):
                if (
                    n.get("is_anomalous_entity")
                    or n.get("non_hostile_anomaly")
                    or n.get("uncanny_presence")
                ):
                    continue
                n_name = (n.get("name") or "").strip()
                status_list = n.get("status_effects") or []
                status_str = " ".join(
                    str(s.get("name", s) if isinstance(s, dict) else s) for s in status_list
                ).lower()
                if any(s in status_str for s in ["unconscious", "fallen", "dead", "defeated"]):
                    continue
                role = n.get("role") or ""
                if n_name:
                    active_npcs.append((n_name, role))
            elif isinstance(n, str) and n.strip():
                active_npcs.append((n.strip(), ""))

        all_active_npc_names = [nm for nm, _ in active_npcs]
        for n_name, n_role in active_npcs:
            n_low = n_name.lower()
            if n_low in companion_lows or n_low in exited_lows:
                continue
            unique_tokens = [
                t.lower()
                for t in namegen.get_unique_person_tokens(n_name, peer_names=all_active_npc_names)
                if len(t) >= 3
                and t.lower()
                not in (
                    "the",
                    "elder",
                    "lord",
                    "lady",
                    "sir",
                    "madam",
                    "captain",
                    "dr",
                    "mr",
                    "ms",
                    "mrs",
                    "scholar",
                    "guardian",
                    "druid",
                    "coach",
                    "officer",
                )
            ]
            already_represented = _is_dialogue_partner(n_name, partners_list)
            if not already_represented:
                for c_existing in cleaned:
                    if not isinstance(c_existing, dict):
                        continue
                    c_lbl_low = str(c_existing.get("label") or "").lower()
                    c_t_npc = str(c_existing.get("target_npc") or "").strip().lower()
                    c_intent = str(c_existing.get("intent") or "").lower()
                    name_matched = bool(
                        c_t_npc == n_low
                        or _name_appears_in_label(n_low, c_lbl_low)
                        or any(_name_appears_in_label(tok, c_lbl_low) for tok in unique_tokens)
                    )
                    if not name_matched:
                        continue
                    has_social_verb = (
                        c_intent in ("dialogue_init", "dialogue_turn")
                        or bool(_loc_tmpl_re and _loc_tmpl_re.search(c_lbl_low))
                        or any(
                            c_lbl_low.startswith(pfx)
                            or bool(_CJK_CHAR_RE.search(pfx) and pfx in c_lbl_low)
                            for pfx in _loc_init_prefixes
                        )
                        or any(
                            v in c_lbl_low
                            for v in (
                                "speak",
                                "talk",
                                "ask",
                                "greet",
                                "approach",
                                "chat",
                                "confront",
                                "join",
                                "call out",
                                "introduce",
                                "check on",
                                "sit with",
                                "wave to",
                                "listen to",
                            )
                        )
                    )
                    if has_social_verb or c_t_npc == n_low:
                        c_existing["_npc_speak_choice"] = True
                        if not c_existing.get("target_npc"):
                            c_existing["target_npc"] = n_name
                        already_represented = True
                        break
            if not already_represented:
                missing_npc_choices.append(
                    {
                        "label": localization.format_speak_with_npc_label(
                            n_name, role=n_role, language=sess_lang
                        ),
                        "stat": "NONE",
                        "requirement": 0,
                        "mp_cost": 0,
                        "intent": "dialogue_init",
                        "target_npc": n_name,
                        "_npc_speak_choice": True,
                        "_auto_injected_bystander": True,
                        "_server_stamped": True,
                        "is_fallback": not bool(cleaned),
                    }
                )

    companion_speak_choices = [
        {
            "label": localization.format_speak_with_companion_label(c_nm, language=sess_lang)
            or f"Speak with companion: {c_nm}",
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "dialogue_init",
            "target_npc": c_nm,
            "_companion_speak_choice": True,
            "_server_stamped": True,
        }
        for c_nm in companion_names
    ]
    injected_social_choices = missing_npc_choices + companion_speak_choices
    if not partners_list and not is_active_intimate:
        from mechanics.combat.simulation_room import is_session_in_combat_sim
        from mechanics.intimacy.desire_room import is_session_in_desire_room

        _oh_special_room = isinstance(session, dict) and (
            is_session_in_desire_room(session) or is_session_in_combat_sim(session)
        )
        _oh_enemies = (session.get("nearby_enemies") if isinstance(session, dict) else None) or []
        _oh_in_combat = bool(_oh_enemies)
        if not _oh_in_combat and not _oh_special_room:
            from mechanics.social.conversation.overhear import eligible_overhear_npcs

            _oh_already = any(
                isinstance(c, dict)
                and (
                    c.get("_overhear_choice")
                    or str(c.get("sub_intent") or "").strip().lower()
                    in ("eavesdrop", "overhear", "listen_in")
                )
                for c in cleaned
            )
            if not _oh_already:
                _oh_enemy_names = [
                    game_engine._get_npc_name(e)
                    for e in _oh_enemies
                    if game_engine._get_npc_name(e)
                ]
                _oh_pool = eligible_overhear_npcs(
                    current_npcs,
                    dialogue_partners=partners_list,
                    enemy_names=_oh_enemy_names,
                )
                if len(_oh_pool) >= 2:
                    _oh_label = localization.format_overhear_pair_label(
                        _oh_pool[0], _oh_pool[1], language=sess_lang
                    )
                    if _oh_label:
                        injected_social_choices.append(
                            {
                                "label": _oh_label,
                                "stat": "NONE",
                                "requirement": 0,
                                "mp_cost": 0,
                                "intent": "social_observe",
                                "sub_intent": "eavesdrop",
                                "overhear_speakers": [_oh_pool[0], _oh_pool[1]],
                                "_overhear_choice": True,
                                "_server_stamped": True,
                            }
                        )
    if injected_social_choices:
        cleaned = cleaned + injected_social_choices

    if session_id:
        try:
            from mechanics.world.locations.realms import get_portal_choices_at_node
            _sess_portal = db.get_session_meta(session_id)
            _cur_nid_p = (_sess_portal or {}).get("current_node_id") or (
                db.resolve_node_id_from_location(session_id, location) if location else None
            )
            if _cur_nid_p:
                portal_opts = get_portal_choices_at_node(session_id, str(_cur_nid_p)) or []
                existing_p_keys = {
                    (
                        str(c.get("sub_intent") or "").lower(),
                        str(c.get("target_node_id") or ""),
                        str(c.get("target_realm_id") or ""),
                    )
                    for c in cleaned
                    if isinstance(c, dict)
                }
                to_add_p: list[dict] = []
                for po in portal_opts[:3]:
                    pk = (
                        str(po.get("sub_intent") or "").lower(),
                        str(po.get("target_node_id") or ""),
                        str(po.get("target_realm_id") or ""),
                    )
                    if pk not in existing_p_keys:
                        po_copy = dict(po)
                        po_copy["_realm_portal"] = True
                        po_copy["_server_stamped"] = True
                        to_add_p.append(po_copy)
                        existing_p_keys.add(pk)
                if to_add_p:
                    cleaned = cleaned + to_add_p
        except Exception:
            pass

    return cleaned


def _prune_absent_completed_and_unowned(
    cleaned: list[dict],
    *,
    location: str,
    char: dict | None,
    current_npcs: list | None,
    partners_list: List[str],
    session_id: int | None,
) -> list[dict]:
    """Prune absent contacts, completed sub-objective actions/sites, unowned item offers, and duplicate speak choices."""
    if session_id and cleaned:
        present_npc_tokens = set()
        if current_npcs and isinstance(current_npcs, list):
            for n in current_npcs:
                if not n:
                    continue
                n_name_val = game_engine._get_npc_name(n).lower()
                if n_name_val:
                    present_npc_tokens.add(n_name_val)
                    for tok in n_name_val.split():
                        if len(tok) > 2:
                            present_npc_tokens.add(tok)

        if partners_list:
            for dp in partners_list:
                dp_val = str(dp or "").strip().lower()
                if dp_val:
                    present_npc_tokens.add(dp_val)
                    for tok in dp_val.split():
                        if len(tok) > 2:
                            present_npc_tokens.add(tok)

        try:
            for p in db.get_session_party_npcs(session_id):
                p_name_val = str(p.get("name") or "").strip().lower()
                if p_name_val:
                    present_npc_tokens.add(p_name_val)
                    for tok in p_name_val.split():
                        if len(tok) > 2:
                            present_npc_tokens.add(tok)
        except Exception:
            pass

        present_full_names = {tok for tok in present_npc_tokens if " " in tok} | {
            str(dp or "").strip().lower() for dp in (partners_list or []) if str(dp or "").strip()
        }
        try:
            all_session_contacts = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False)
        except Exception:
            all_session_contacts = []
        all_choice_peer_names = list(present_full_names) + [
            str(cr.get("name") or "").strip() for cr in all_session_contacts if cr.get("name")
        ]
        present_disambig_tokens: set[str] = set()
        for pfn in present_full_names:
            present_disambig_tokens |= namegen.get_unique_person_tokens(
                pfn, peer_names=all_choice_peer_names, min_len=2
            )
        for s_tok in present_npc_tokens:
            if " " not in s_tok and s_tok.rstrip(".") not in namegen.NAME_PARTICLES_AND_HONORIFICS:
                if not any(s_tok in pfn.split() for pfn in present_full_names):
                    present_disambig_tokens.add(s_tok)

        known_absent_names = set()
        absent_disambig_map: dict[str, set[str]] = {}
        for c_rec in all_session_contacts:
            c_nm = str(c_rec.get("name") or c_rec.get("npc_id") or "").strip().lower()
            if not c_nm or c_nm in present_full_names or c_nm in present_disambig_tokens:
                continue
            c_toks = namegen.get_unique_person_tokens(
                c_nm, peer_names=all_choice_peer_names, min_len=3
            )
            if not (c_toks & present_disambig_tokens):
                known_absent_names.add(c_nm)
                absent_disambig_map[c_nm] = c_toks

        if known_absent_names:
            filtered_absent_choices = []
            for c in cleaned:
                if isinstance(c, dict) and c.get("_companion_speak_choice"):
                    filtered_absent_choices.append(c)
                    continue
                lbl = c.get("label", "").lower()
                is_phone = any(
                    pkw in lbl
                    for pkw in (
                        "[phone]",
                        "call ",
                        "text ",
                        "message ",
                        "dm ",
                        "send a message",
                        "phone call",
                    )
                )
                is_travel_back = any(
                    tv in lbl
                    for tv in (
                        "travel to",
                        "travel toward",
                        "head toward",
                        "head to",
                        "return to",
                        "go to",
                        "seek out",
                    )
                )
                if not is_phone and not is_travel_back:
                    targets_absent = False
                    for an in known_absent_names:
                        an_pats = []
                        if an in lbl:
                            an_pats.extend((
                                rf"\b(?:glance|look|turn|wink|smile|nod|step|walk|reach|listen|talk|speak|converse|chat|greet|approach|meet|interview|interrogate|tell|ask|signal)\s+(?:at|to|toward|with)?\s*{re.escape(an)}\b",
                                rf"\b(?:hand|give|offer|pass|show)\s+.*?\bto\s+{re.escape(an)}\b",
                            ))
                        for an_tok in absent_disambig_map.get(an, set()):
                            if (
                                an_tok != an
                                and len(an_tok) >= 3
                                and an_tok not in _ABSENT_TOKEN_STOPWORDS
                                and an_tok in lbl
                            ):
                                an_pats.append(
                                    rf"\b(?:glance|look|turn|wink|smile|nod|step|walk|reach|listen|talk|speak|converse|chat|greet|approach|meet|interview|interrogate|tell|ask|signal)\s+(?:at|to|toward|with)?\s*{re.escape(an_tok)}\b"
                                )
                                an_pats.append(
                                    rf"\b(?:hand|give|offer|pass|show)\s+.*?\bto\s+{re.escape(an_tok)}\b"
                                )
                        for pat in an_pats:
                            if re.search(pat, lbl):
                                targets_absent = True
                                break
                        if targets_absent:
                            break
                    if targets_absent:
                        continue
                filtered_absent_choices.append(c)
            if filtered_absent_choices:
                cleaned = filtered_absent_choices

        # Prune choices targeting un-staged unnamed NPC roles (e.g. "Ask the fox vendor...") in staged scenes
        _unnamed_role_target_re = re.compile(
            r"\b(?:ask|talk\s+to|speak\s+(?:to|with)|greet|approach|buy\s+from|question|chat\s+with|confront|interview|haggle\s+with)\s+"
            r"(?:the|a|an)\s+(?:[a-z]+(?:-[a-z]+)?\s+){0,2}"
            r"(vendor|merchant|shopkeeper|peddler|stallkeeper|hawker|barista|bartender|innkeeper|waitress|waiter|clerk|cashier|receptionist)\b",
            re.IGNORECASE,
        )
        _staged_role_blob_parts = []
        for _sn in (current_npcs or []):
            if isinstance(_sn, dict):
                _staged_role_blob_parts.append(
                    " ".join(
                        str(x or "")
                        for x in (
                            _sn.get("name"),
                            _sn.get("role"),
                            _sn.get("occupation"),
                            _sn.get("race"),
                            (_sn.get("basic_info") or {}).get("role") if isinstance(_sn.get("basic_info"), dict) else "",
                        )
                    ).lower()
                )
        try:
            _sess_for_merch = db.get_session_meta(session_id) if session_id else None
        except Exception:
            _sess_for_merch = None
        _has_active_merch = bool(
            isinstance(_sess_for_merch, dict)
            and (
                (isinstance(_sess_for_merch.get("merchant_encounter"), dict) and _sess_for_merch["merchant_encounter"].get("present"))
                or any(
                    isinstance(_sn, dict)
                    and (game_engine.is_merchant_character(_sn) or _sn.get("merchant_archetypes"))
                    for _sn in (current_npcs or [])
                )
            )
        )
        _staged_role_blob = " ".join(_staged_role_blob_parts)
        _filtered_role_choices = []
        for c in cleaned:
            if isinstance(c, dict) and not c.get("target_npc"):
                _lbl_r = str(c.get("label") or "")
                _rm = _unnamed_role_target_re.search(_lbl_r)
                if _rm:
                    _role_word = _rm.group(1).lower()
                    _is_merch_role = _role_word in ("vendor", "merchant", "shopkeeper", "peddler", "stallkeeper", "hawker")
                    if _is_merch_role and _has_active_merch:
                        _filtered_role_choices.append(c)
                        continue
                    if not (_role_word in _staged_role_blob):
                        continue
            _filtered_role_choices.append(c)
        if _filtered_role_choices:
            cleaned = _filtered_role_choices

    # Completed Sub-Objective Location & Action Pruning
    if session_id and cleaned:
        try:
            active_quests = db.get_session_quests(session_id, status="Active")
            completed_site_keywords = set()
            completed_sub_ids = set()
            completed_action_phrases = []
            stopwords = {
                "enter",
                "trace",
                "source",
                "before",
                "collapses",
                "recover",
                "sanctum",
                "where",
                "which",
                "whose",
                "their",
                "trust",
                "proving",
                "threatens",
                "explain",
                "memory",
                "living",
                "ancient",
                "overgrown",
                "flooded",
                "roots",
                "forest",
                "woods",
                "party",
                "hero",
                "with",
                "from",
                "that",
                "this",
                "into",
                "after",
                "then",
                "your",
                "will",
                "have",
                "turn",
                "seek",
                "about",
                "finding",
                "learn",
                "investigate",
                "evidence",
                "order",
                "tackle",
                "report",
                "return",
                "consult",
                "records",
                "public",
                "ledger",
                "fire",
                "blue",
                "check",
                "stage",
                "task",
                "objective",
                "reach",
                "travel",
                "area",
                "place",
                "room",
            }
            for q in active_quests:
                sub_objs = q.get("sub_objectives") or []
                for so in sub_objs:
                    if isinstance(so, dict) and so.get("completed"):
                        so_id = so.get("id")
                        if so_id is not None:
                            completed_sub_ids.add(str(so_id))
                        raw_txt = str(so.get("text", ""))
                        completed_action_phrases.append(raw_txt.lower())
                        so_text = (raw_txt + " " + str(so.get("archetype", ""))).lower()
                        for token in re.findall(r"\b[a-z]{4,}\b", so_text):
                            if token not in stopwords:
                                completed_site_keywords.add(token)

            if completed_site_keywords or completed_sub_ids:
                cur_loc_lower = str(location or "").lower()
                filtered_choices = []
                for c in cleaned:
                    raw_lbl = c.get("label", "").lower()
                    raw_sub_id = (
                        c.get("sub_obj_id")
                        if c.get("sub_obj_id") is not None
                        else c.get("_raw_sub_obj_id")
                    )
                    c_sub_id = str(raw_sub_id) if raw_sub_id is not None else ""
                    if c_sub_id and c_sub_id in completed_sub_ids:
                        continue

                    is_travel_or_guide = any(
                        v in raw_lbl
                        for v in [
                            "travel",
                            "head to",
                            "head toward",
                            "journey to",
                            "journey toward",
                            "walk to",
                            "guide to",
                            "guide toward",
                            "lead to",
                            "lead toward",
                            "lead the way",
                            "return to",
                            "toward the",
                            "towards the",
                            "path to",
                            "route to",
                            "way to",
                        ]
                    )
                    targets_completed_travel = is_travel_or_guide and any(
                        kw in raw_lbl for kw in completed_site_keywords if kw not in cur_loc_lower
                    )
                    if targets_completed_travel:
                        continue

                    targets_completed_action = False
                    for phrase in completed_action_phrases:
                        p_keywords = [
                            w
                            for w in re.findall(r"\b[a-z]{4,}\b", phrase)
                            if w not in stopwords and w != "left"
                        ]
                        matched_kws = [kw for kw in p_keywords if kw in raw_lbl]
                        if len(p_keywords) >= 2 and (
                            len(matched_kws) >= 3 or len(matched_kws) == len(p_keywords)
                        ):
                            targets_completed_action = True
                            break
                    if targets_completed_action:
                        continue

                    filtered_choices.append(c)

                if len(filtered_choices) >= 2:
                    cleaned = filtered_choices
        except Exception:
            pass

    for _c_tmp in cleaned:
        if isinstance(_c_tmp, dict):
            _c_tmp.pop("_raw_sub_obj_id", None)

    # Unowned Item Offering & Inventory Possession Guardrail
    player_inv = _get_player_inventory_items(char=char, session_id=session_id)
    filtered_inventory_choices = []
    for c in cleaned:
        lbl = c.get("label", "")
        _, offered_item = _extract_offered_item_and_target(lbl)
        if offered_item:
            if _is_exempt_offering(offered_item) or _is_item_in_inventory(offered_item, player_inv):
                filtered_inventory_choices.append(c)
            continue
        filtered_inventory_choices.append(c)
    cleaned = filtered_inventory_choices

    # Deduplication & Speak-Choice Consolidation Pass
    companion_choice_names = [
        str(c.get("target_npc") or "").strip()
        for c in (cleaned or [])
        if isinstance(c, dict) and c.get("_companion_speak_choice") and c.get("target_npc")
    ]
    dedup_ignore_names = list(partners_list or []) + [
        game_engine._get_npc_name(n) for n in (current_npcs or []) if n
    ] + companion_choice_names
    companion_prefixes_low = _get_companion_speak_prefixes_low()
    if cleaned:
        unique_choices = []
        seen_labels = set()
        seen_speak_npcs = set()
        for c in cleaned:
            lbl = str(c.get("label") or "").strip()
            if not lbl:
                continue
            lbl_norm = lbl.lower()
            if lbl_norm in seen_labels:
                continue
            target_npc_key = ""
            if c.get("_companion_speak_choice"):
                target_npc_key = str(c.get("target_npc") or "").strip().lower()
            if not target_npc_key:
                for pfx in companion_prefixes_low:
                    if lbl_norm.startswith(pfx):
                        target_npc_key = lbl_norm[len(pfx):].strip().lower()
                        break
            if not target_npc_key:
                speak_match = re.match(
                    r"^(?:speak|talk|converse)\s+(?:with|to)\s+([A-Za-z0-9_\-'\s]+?)(?:\s*\(.*?\))?$",
                    lbl_norm,
                    re.IGNORECASE,
                )
                if speak_match:
                    target_npc_key = speak_match.group(1).strip().lower()
            if target_npc_key:
                if target_npc_key in seen_speak_npcs:
                    continue
                seen_speak_npcs.add(target_npc_key)
            seen_labels.add(lbl_norm)
            unique_choices.append(c)
        cleaned = deduplicate_redundant_choices(unique_choices, ignore_names=dedup_ignore_names)

    return cleaned


def _inject_context_gated_tactical_cover_choice(
    cleaned: list[dict],
    *,
    sess_st_check: dict | None,
    scenario: str,
    location: str,
    char: dict | None,
    session_id: int | None,
    intimate_ctx: dict,
    is_stealth_warranted: bool,
    in_dialogue: bool = False,
) -> list[dict]:
    """Injects at most 1 tactical cover choice when stealth/warning applies or a player is already in cover."""
    if not isinstance(sess_st_check, dict):
        return cleaned

    from mechanics.world.locations import STEP_OUT_COVER_KEYWORDS, TAKE_COVER_KEYWORDS, get_player_anchor_record

    uid = (char or {}).get("user_id") if isinstance(char, dict) else None
    char_nm = str((char or {}).get("name") or "") if isinstance(char, dict) else ""
    anchor_rec = get_player_anchor_record(sess_st_check, user_id=uid, char_name=char_nm)
    in_cover = bool(anchor_rec.get("cover_active"))

    stage_st = sess_st_check.get("scene_stage_state") if isinstance(sess_st_check.get("scene_stage_state"), dict) else {}
    has_warning = bool(stage_st.get("sightline_warning_turn") or stage_st.get("acoustic_warning_turn"))
    if (in_dialogue or intimate_ctx.get("is_active_intimate")) and not has_warning and not in_cover:
        return cleaned
    from mechanics.combat import is_in_combat
    if is_in_combat(sess_st_check):
        return cleaned

    if not is_stealth_warranted and not has_warning and not in_cover:
        return cleaned

    for c in cleaned:
        if not isinstance(c, dict):
            continue
        lbl_low = str(c.get("label") or "").lower()
        if in_cover:
            if (
                c.get("_tactical_cover_choice")
                or c.get("sub_intent") == "step_out_cover"
                or any(k in lbl_low for k in STEP_OUT_COVER_KEYWORDS)
            ):
                return cleaned
        else:
            if (
                c.get("_tactical_cover_choice")
                or c.get("prop_action") == "hide"
                or c.get("sub_intent") in ("hide", "step_out_cover")
                or any(k in lbl_low for k in (*TAKE_COVER_KEYWORDS, *STEP_OUT_COVER_KEYWORDS))
            ):
                return cleaned

    from localization import format_room_anchor_template
    from mechanics.world.locations.seeds import classify_node_prop, get_detailed_node_props, get_room_contextual_props, slugify_location

    lang = str(sess_st_check.get("narration_language") or sess_st_check.get("language") or "en").lower().strip()[:2]

    tactical_choice: dict | None = None
    if in_cover:
        raw_fp = str(anchor_rec.get("focal_point") or "").strip()
        raw_slug = str(anchor_rec.get("anchor_prop_slug") or "").strip()
        curr_prop = raw_fp or (
            raw_slug.replace("_", " ").replace("-", " ").strip().title() if raw_slug else "cover"
        )
        tactical_choice = {
            "label": format_room_anchor_template("step_out_prop", curr_prop, language=lang),
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "movement",
            "sub_intent": "step_out_cover",
            "target_prop_slug": str(anchor_rec.get("anchor_prop_slug") or ""),
            "prop_action": "move",
            "_tactical_cover_choice": True,
            "_server_stamped": True,
        }
    else:
        sid_val = int(session_id or sess_st_check.get("id") or 0)
        curr_nid = str(sess_st_check.get("current_node_id") or "").strip()
        if not curr_nid and sid_val and location:
            try:
                curr_nid = str(db.resolve_node_id_from_location(sid_val, location) or "").strip()
            except Exception:
                curr_nid = ""
        detailed_props: list[dict] = []
        if curr_nid:
            try:
                detailed_props = get_detailed_node_props(sid_val, curr_nid, scenario_key=scenario, char_name=char_nm)
            except Exception:
                detailed_props = []
        if not detailed_props and location:
            detailed_props = [
                {**classify_node_prop(p_lbl), "slug": slugify_location(p_lbl)}
                for p_lbl in get_room_contextual_props(location)
            ]
        cover_cands = [
            (idx, p)
            for idx, p in enumerate(detailed_props)
            if isinstance(p, dict) and p.get("name") and (p.get("is_hiding_spot") or int(p.get("cover_bonus") or 0) >= 2)
        ]
        if cover_cands:
            _, best_prop = min(
                cover_cands,
                key=lambda item: (
                    -int(item[1].get("cover_bonus") or 0),
                    0 if item[1].get("is_hiding_spot") else 1,
                    item[0],
                ),
            )
            tactical_choice = {
                "label": format_room_anchor_template("take_cover_prop", best_prop["name"], language=lang),
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "stealth_covert",
                "sub_intent": "hide",
                "action_category": "stealth",
                "is_stealth": True,
                "stance": "stealth",
                "target_prop_slug": str(best_prop.get("slug") or ""),
                "prop_action": "hide",
                "_tactical_cover_choice": True,
                "_server_stamped": True,
            }

    if not tactical_choice:
        return cleaned

    out = list(cleaned)
    exit_idx = next(
        (
            i
            for i, c in enumerate(out)
            if isinstance(c, dict) and (c.get("_pinned_dialogue_exit") or c.get("intent") == "dialogue_exit" or c.get("ends_dialogue"))
        ),
        None,
    )
    if exit_idx is not None:
        out.insert(exit_idx, tactical_choice)
    else:
        out.append(tactical_choice)
    return out


def _finalize_post_enrichment_filters(
    cleaned: list[dict],
    *,
    scenario: str,
    location: str,
    char: dict | None,
    dialogue_partner: str | list | None,
    partners_list: List[str],
    current_npcs: list | None,
    session_id: int | None,
    departed_npcs: list | None,
    is_non_combat: bool,
    intimate_ctx: dict,
    session: dict | None = None,
    is_combat_deck_batch: bool = False,
) -> list[dict]:
    """Sleep gating, quest waypoint tagging, universal intent stamping, replenishment, and stealth pruning."""
    from mechanics.narrative.scene.choice_generator import (
        generate_procedural_scene_choices,
        get_scenario_dialogue_fallbacks,
    )
    from mechanics.narrative.scene.intent import IntentContext, resolve_action_intent
    from mechanics.characters.rosters.anomalous_npc_tags import (
        TAG_FOLKLORE_VILLAGER,
        TAG_SPECIAL_AGENT,
        classify_anomalous_npc_tag,
    )
    from mechanics.social.conversation.conversation_choices import (
        get_npc_departure_states,
        is_choice_allowed_for_partner_profile,
        resolve_partner_conversation_profile,
    )
    from mechanics.stealth import (
        any_actor_hidden,
        is_stealth_choice_locked_out,
        is_stealth_context_warranted,
    )
    from mechanics.system.time_engine import (
        format_clock,
        get_location_sleep_context,
        is_nap_action,
        is_sleep_action,
        is_sleep_time,
    )
    from mechanics.world.waypoints import tag_and_enrich_quest_choices
    from mechanics.world.presence.world_schedule import get_scenario_wake_minute

    is_active_intimate = bool(intimate_ctx["is_active_intimate"])
    bp = intimate_ctx["bp"]
    dedup_ignore_names = list(partners_list or []) + [
        game_engine._get_npc_name(n) for n in (current_npcs or []) if n
    ]

    # 8. Nighttime / Bedtime Sleep Action Gating & Auto-Injection
    if session_id and not partners_list and not is_combat_deck_batch:
        try:
            _, curr_min, _ = db.get_session_time(session_id)
            sleep_ctx = get_location_sleep_context(location, scenario=scenario, session_id=session_id)
            if not sleep_ctx.get("can_sleep", False):
                cleaned = [
                    c
                    for c in cleaned
                    if not is_sleep_action(c.get("label", ""))
                    and not is_nap_action(c.get("label", ""))[0]
                    and c.get("intent") != "rest_sleep"
                ]
            elif is_sleep_time(curr_min, scen_key=scenario):
                has_sleep = any(is_sleep_action(c.get("label", "")) for c in cleaned)
                if not has_sleep:
                    wake_clock = format_clock(get_scenario_wake_minute(scenario))
                    surf = sleep_ctx.get("surface", "bed")
                    if surf == "bed":
                        lbl = f"🛏️ [Rest] Sleep in bed until morning ({wake_clock} AM)"
                    elif surf == "couch":
                        lbl = f"🛋️ [Rest] Sleep on sofa until morning ({wake_clock} AM)"
                    else:
                        lbl = f"🏕️ [Rest] Camp and sleep until morning ({wake_clock} AM)"
                    cleaned.append(
                        {
                            "label": lbl,
                            "stat": "NONE",
                            "requirement": 0,
                            "mp_cost": 0,
                            "is_fallback": False,
                            "intent": "rest_sleep",
                        }
                    )
        except Exception:
            pass

    # 8.5. Dynamic Quest Waypoint Metadata Tagging
    if session_id and location and cleaned and not is_active_intimate and not is_combat_deck_batch:
        try:
            tagged = tag_and_enrich_quest_choices(
                cleaned,
                session_id,
                location,
                scen_key=scenario,
                char=char,
                dialogue_partner=partners_list if partners_list else dialogue_partner,
                current_npcs=current_npcs,
                allow_fallback=False,
            )
            if tagged:
                for tc in tagged:
                    if isinstance(tc, dict) and tc.get("label"):
                        tc["label"] = truncate_choice_label(_strip_leading_emojis(tc["label"]))
                cleaned = deduplicate_redundant_choices(tagged, ignore_names=dedup_ignore_names)
        except Exception:
            pass

    # 9. Universal Intent Stamping
    try:
        npc_names = [game_engine._get_npc_name(n) for n in (current_npcs or []) if n]
        ctx = IntentContext(
            dialogue_partner=partners_list[0] if partners_list else "",
            dialogue_partners=partners_list,
            present_npcs=npc_names,
            scenario=scenario,
        )
        for c in cleaned:
            parsed = resolve_action_intent(c, ctx)
            if not c.get("intent") or c.get("intent") == "general_action":
                c["intent"] = parsed.category.value
            if not c.get("sub_intent") and parsed.sub_target:
                c["sub_intent"] = parsed.sub_target
            if not c.get("target_npc") and parsed.target_entity:
                c["target_npc"] = parsed.target_entity
            elif not c.get("target_npc") and partners_list:
                lbl_low = str(c.get("label", "")).lower()
                if any(re.search(rf"\b{pr}\b", lbl_low) for pr in ("her", "him", "she", "he", "them")) or parsed.category.value in (
                    "dialogue",
                    "social_interaction",
                    "flirt",
                    "gift_offer",
                ):
                    c["target_npc"] = partners_list[0]
    except Exception:
        pass

    if departed_npcs:
        departed_clean = [str(d).lower().strip() for d in departed_npcs if d]
        if departed_clean:
            filtered_departed = []
            for c in cleaned:
                lbl = str(c.get("label", "")).lower()
                tgt = str(c.get("target_npc", "")).lower()
                targets_departed = False
                for dep in departed_clean:
                    dep_first = _get_effective_first_name(dep)
                    if (
                        dep == tgt
                        or (dep_first and dep_first == tgt)
                        or re.search(rf"\b{re.escape(dep)}\b", lbl)
                        or (len(dep_first) >= 3 and re.search(rf"\b{re.escape(dep_first)}\b", lbl))
                    ):
                        targets_departed = True
                        break
                if not targets_departed:
                    filtered_departed.append(c)
            cleaned = filtered_departed

    partner_profile = None
    if session_id and partners_list and not is_active_intimate:
        try:
            sess_obj = db.get_session(session_id) or {
                "id": session_id,
                "scenario": scenario,
                "current_location": location,
            }
            partner_profile = resolve_partner_conversation_profile(
                sess_obj,
                partners_list[0],
                party=[(char, [])] if isinstance(char, dict) else None,
                current_npcs=current_npcs,
            )
            dep_st = get_npc_departure_states(sess_obj)
            allow_stay = any(
                dep_st.get(re.sub(r"\s+", " ", str(p).strip().lower()), {}).get("stage")
                in ("stage_1_warning", "stage_2_ultimatum")
                for p in partners_list
            )
            cleaned = [
                c
                for c in cleaned
                if is_choice_allowed_for_partner_profile(
                    c, partner_profile, session=sess_obj, allow_convince_stay=allow_stay
                )
            ]
        except Exception:
            partner_profile = None

    in_dlg = bool(partners_list)
    substantive_now = [c for c in cleaned if not is_dialogue_exit_action(c)]
    exit_now = [c for c in cleaned if is_dialogue_exit_action(c)]

    if in_dlg and not exit_now and partners_list:
        if len(partners_list) == 1:
            exit_label = f"Thank {partners_list[0]}, excuse yourself, and look around the room"
        elif len(partners_list) == 2:
            exit_label = f"Thank {partners_list[0]} and {partners_list[1]}, excuse yourself, and look around the room"
        else:
            exit_label = "Thank everyone, excuse yourself, and look around the room"
        exit_now.append(
            {
                "label": exit_label,
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "is_fallback": False,
                "intent": "dialogue_exit",
                "ends_dialogue": True,
            }
        )
        cleaned = substantive_now + exit_now

    flow_stage_ctx = str((intimate_ctx or {}).get("flow_stage") or "S0").strip().upper()
    is_staged_intimate_ctx = bool(is_active_intimate or flow_stage_ctx in ("S3", "S4", "S5", "S6"))
    eff_target_slots = (
        max(4, min(6, int((intimate_ctx or {}).get("target_slots") or 4)))
        if is_staged_intimate_ctx
        else 5
    )
    target_sub_cap = max(3, eff_target_slots - max(1, len(exit_now))) if is_staged_intimate_ctx else 4
    needs_replenishment = (
        (len(substantive_now) < min(3, target_sub_cap)) if in_dlg else (len(cleaned) < 4)
    )
    if needs_replenishment and not is_combat_deck_batch:
        existing_labels = {str(c.get("label", "")).strip().lower() for c in cleaned}
        if partners_list:
            primary_partner = partners_list[0]
            if is_staged_intimate_ctx and bp:
                dialogue_fallbacks = [dict(fb_c) for fb_c in bp["choices"]]
            else:
                bystanders = [
                    n
                    for n in (current_npcs or [])
                    if game_engine._get_npc_name(n)
                    and not _is_dialogue_partner(game_engine._get_npc_name(n), partners_list)
                ]
                dialogue_fallbacks = get_scenario_dialogue_fallbacks(
                    primary_partner,
                    scenario=scenario,
                    present_bystanders=bystanders,
                    location=location,
                    char=char,
                    affinity_score=int(partner_profile["score"]) if partner_profile else 0,
                    relationship_track=str(partner_profile["track"])
                    if partner_profile
                    else "platonic",
                    is_private_meetup=bool(partner_profile["is_private_meetup"])
                    if partner_profile
                    else False,
                )
            for fb in dialogue_fallbacks:
                fb_label = str(fb.get("label", "")).strip().lower()
                if fb_label not in existing_labels:
                    if is_dialogue_exit_action(fb):
                        if not exit_now:
                            exit_now.append(fb)
                    else:
                        if fb.get("_accept_active_bid") and not any(
                            x.get("_accept_active_bid") for x in substantive_now
                        ):
                            substantive_now.insert(0, fb)
                        else:
                            substantive_now.append(fb)
                    existing_labels.add(fb_label)
                    if len(substantive_now) >= target_sub_cap:
                        break
            cleaned = substantive_now[:target_sub_cap] + exit_now
        else:
            fallbacks = generate_procedural_scene_choices(scenario, location, char)
            for fb in fallbacks:
                fb_label = str(fb.get("label", "")).strip().lower()
                if fb_label and fb_label not in existing_labels:
                    if is_exempt_free_action(fb, in_dialogue_mode=False):
                        fb["stat"] = "NONE"
                        fb["requirement"] = 0
                        fb["mp_cost"] = 0
                    cleaned.append(fb)
                    existing_labels.add(fb_label)
                    if len(cleaned) >= 4:
                        break

    if is_non_combat:
        cleaned = [
            c
            for c in cleaned
            if not (
                c.get("intent") == "party_recruit"
                or matches_keyword_boundary(c.get("label", "").lower(), _RECRUIT_CHOICE_KEYWORDS)
            )
        ]
    elif session_id:
        try:
            if scenario_data.is_anomalous_incursions_scenario(scenario):
                filtered_anom_rec = []
                for c in cleaned:
                    c_lbl_low = str(c.get("label", "") if isinstance(c, dict) else "").lower()
                    is_rec_c = isinstance(c, dict) and (
                        c.get("intent") == "party_recruit"
                        or matches_keyword_boundary(c_lbl_low, _RECRUIT_CHOICE_KEYWORDS)
                    )
                    if is_rec_c:
                        t_n = str(c.get("target_npc") or "").strip()
                        if not t_n and partners_list:
                            for p_cand in partners_list:
                                if p_cand and p_cand.lower() in c_lbl_low:
                                    t_n = p_cand
                                    break
                            if not t_n and len(partners_list) == 1:
                                t_n = partners_list[0]
                        if t_n and classify_anomalous_npc_tag(
                            t_n, session_id=session_id, scen_key=scenario
                        ) not in (TAG_SPECIAL_AGENT, TAG_FOLKLORE_VILLAGER):
                            continue
                    filtered_anom_rec.append(c)
                cleaned = filtered_anom_rec
        except Exception:
            pass

    if session_id and partners_list:
        try:
            for p in partners_list:
                if p and db.get_contact_request_cooldown(session_id, p) > 0:
                    p_low = p.lower().strip()
                    p_first = p_low.split()[0] if p_low else ""
                    cleaned = [
                        c
                        for c in cleaned
                        if not (
                            any(
                                kw in str(c.get("label", "") if isinstance(c, dict) else c).lower()
                                for kw in ("phone number", "contact info", "line id")
                            )
                            and (
                                p_low
                                in str(c.get("label", "") if isinstance(c, dict) else c).lower()
                                or (
                                    p_first
                                    and p_first
                                    in str(c.get("label", "") if isinstance(c, dict) else c).lower()
                                )
                                or len(partners_list) == 1
                            )
                        )
                    ]
        except Exception:
            pass

    # Prune unwarranted stealth choices and locked-out failed stealth choices
    if not is_combat_deck_batch:
        sess_st_check = (
            dict(session)
            if isinstance(session, dict)
            else (
                db.get_session(session_id)
                if session_id
                else {"scenario": scenario, "current_location": location}
            )
        )
        if isinstance(sess_st_check, dict):
            sess_st_check = dict(sess_st_check)
            if location:
                sess_st_check["current_location"] = location
            if scenario:
                sess_st_check["scenario"] = scenario
        st_warranted_ctx = False
        try:
            st_warranted_ctx = bool(is_stealth_context_warranted(sess_st_check))
            st_warranted = st_warranted_ctx or bool(any_actor_hidden(sess_st_check))
            filtered_st: list[dict] = []
            for c in cleaned:
                if not isinstance(c, dict):
                    continue
                c_lbl = str(c.get("label") or "")
                c_lbl_low = c_lbl.lower()
                if is_stealth_choice_locked_out(sess_st_check, label=c_lbl):
                    continue
                _stage_st_chk = sess_st_check.get("scene_stage_state") if isinstance(sess_st_check, dict) and isinstance(sess_st_check.get("scene_stage_state"), dict) else {}
                _has_active_barrier = bool(
                    isinstance(_stage_st_chk.get("active_threshold_barrier"), dict)
                    and (_stage_st_chk["active_threshold_barrier"].get("barrier_node_id") or _stage_st_chk["active_threshold_barrier"].get("label"))
                )
                is_barrier_c = bool(
                    c.get("_priority_slot")
                    or c.get("_stealth_injected")
                    or c.get("is_phase2_choice")
                    or _has_active_barrier
                    or "outside the locked entrance" in str(location or "").lower()
                )
                if not st_warranted and not is_barrier_c:
                    if c.get("is_quest_action"):
                        if any(
                            tag in c_lbl_low
                            for tag in (
                                "[stealth & infiltration]",
                                "[diversion & stealth]",
                                "[careful bypass]",
                            )
                        ):
                            new_lbl = re.sub(
                                r"\[(stealth & infiltration|diversion & stealth|careful bypass)\]",
                                "[Methodical Survey]",
                                c_lbl,
                                flags=re.IGNORECASE,
                            )
                            new_lbl = re.sub(
                                r"\bslip past the sentries and\b",
                                "carefully inspect the area to",
                                new_lbl,
                                flags=re.IGNORECASE,
                            )
                            new_lbl = re.sub(
                                r"\busing stealth and careful footing\b",
                                "with careful observation",
                                new_lbl,
                                flags=re.IGNORECASE,
                            )
                            c["label"] = new_lbl
                            c["stat"] = "PER"
                            c["approach"] = "direct"
                            c["is_stealth"] = False
                            c.pop("stance", None)
                    else:
                        is_unwarranted_stealth_c = bool(
                            str(c.get("intent") or "").lower() in ("stealth_covert", "stealth")
                            or str(c.get("action_category") or "").lower() == "stealth"
                            or bool(c.get("is_stealth"))
                            or c.get("stance") == "stealth"
                            or any(
                                kw in c_lbl_low
                                for kw in (
                                    "shadow step",
                                    "[stealth",
                                    "[diversion & stealth]",
                                    "sneak past",
                                    "sneak into",
                                    "sneak through",
                                    "creep past",
                                    "creep through",
                                    "infiltrate ",
                                    "pickpocket ",
                                    "silent takedown",
                                    "lockpick ",
                                    "pick the lock",
                                    "slip past the sentr",
                                    "slip past the guard",
                                )
                            )
                        )
                        if is_unwarranted_stealth_c:
                            continue
                filtered_st.append(c)
            if filtered_st or not cleaned:
                cleaned = filtered_st
        except Exception:
            pass

        try:
            cleaned = _inject_context_gated_tactical_cover_choice(
                cleaned,
                sess_st_check=sess_st_check,
                scenario=scenario,
                location=location,
                char=char,
                session_id=session_id,
                intimate_ctx=intimate_ctx,
                is_stealth_warranted=st_warranted_ctx,
                in_dialogue=bool(partners_list),
            )
        except Exception:
            pass

    return cleaned


_UNSET = object()


def clean_choices_impl(
    cls,
    choices: Any = _UNSET,
    scenario: str = "fantasy",
    location: str = "",
    char: dict = None,
    dialogue_partner: str = None,
    current_npcs: list = None,
    session_id: int = None,
    departed_npcs: list = None,
    session: dict = None,
    exited_partners: Sequence[str] | None = None,
    exiting_desire_room: bool = False,
    exiting_combat_sim: bool = False,
) -> list:
    if choices is _UNSET:
        choices = cls if isinstance(cls, list) else []
        cls = None
    from mechanics.combat.simulation_room import (
        COMBAT_SIM_INTENT,
        COMBAT_SIM_SUB_INTENTS,
        build_combat_sim_console_choices,
        is_session_in_combat_sim,
    )
    _sim_sess_obj = session if isinstance(session, dict) else (db.get_session_meta(session_id) if session_id else None)
    _in_sim_now = (not exiting_combat_sim) and bool(
        isinstance(_sim_sess_obj, dict) and is_session_in_combat_sim(_sim_sess_obj)
    )
    if _in_sim_now:
        _sim_active_enemies = [
            e for e in (_sim_sess_obj.get("nearby_enemies") or [])
            if isinstance(e, dict) and int(e.get("hp", 1) or 0) > 0
        ]
        if not _sim_active_enemies:
            _sim_lang = str(_sim_sess_obj.get("narration_language") or _sim_sess_obj.get("language") or "en")
            return build_combat_sim_console_choices(language=_sim_lang)
    from mechanics.intimacy.desire_room import (
        DESIRE_ROOM_INTENT,
        DESIRE_ROOM_SETUP_PHASES,
        DESIRE_ROOM_SUB_INTENTS,
        build_desire_room_setup_choices,
        get_desire_room_state,
        is_session_in_desire_room,
        list_eligible_desire_summon_contacts,
    )
    _in_des_now = (not exiting_desire_room) and bool(
        isinstance(_sim_sess_obj, dict) and is_session_in_desire_room(_sim_sess_obj)
    )
    if _in_des_now:
        _des_sid_p = int(_sim_sess_obj.get("id") or session_id or 0)
        _des_st_p = get_desire_room_state(_des_sid_p, session=_sim_sess_obj)
        _des_ph_p = str((_des_st_p or {}).get("phase") or "choose_room").strip().lower()
        if _des_ph_p in DESIRE_ROOM_SETUP_PHASES:
            _des_lang_p = str(_sim_sess_obj.get("narration_language") or _sim_sess_obj.get("language") or "en")
            _des_pg_p = str((_des_st_p or {}).get("player_gender") or (char or {}).get("gender") or "male")
            _des_elig_p = (
                list_eligible_desire_summon_contacts(_des_sid_p, player_char=char, session=_sim_sess_obj)
                if _des_ph_p in ("choose_count", "choose_contact") and _des_sid_p
                else None
            )
            return build_desire_room_setup_choices(
                _des_ph_p,
                player_gender=_des_pg_p,
                language=_des_lang_p,
                eligible_contacts=_des_elig_p,
            )

    def _strip_inactive_room_choices(items: list) -> list:
        out = []
        for it in (items or []):
            if isinstance(it, dict):
                _it_int = str(it.get("intent") or "").strip().lower()
                _it_sub = str(it.get("sub_intent") or "").strip().lower()
                if not _in_sim_now and (
                    it.get("is_combat_sim_choice")
                    or _it_int == COMBAT_SIM_INTENT
                    or _it_sub in COMBAT_SIM_SUB_INTENTS
                ):
                    continue
                if not _in_des_now and (
                    it.get("is_desire_room_choice")
                    or _it_int == DESIRE_ROOM_INTENT
                    or _it_sub in DESIRE_ROOM_SUB_INTENTS
                ):
                    continue
            out.append(it)
        return out

    choices = _strip_inactive_room_choices(list(choices or []))
    is_non_combat = (
        scenario_data.is_non_combat_scenario(scenario)
        or scenario_data.has_tag(scenario, "non_combat")
        or not scenario_data.is_mechanic_enabled(scenario, "tactical_combat")
    )

    cleaned, partners_list = _parse_and_normalize_raw_choices(
        cls,
        choices,
        scenario=scenario,
        location=location,
        char=char,
        dialogue_partner=dialogue_partner,
        current_npcs=current_npcs,
        session_id=session_id,
        is_non_combat=is_non_combat,
        session=session,
        exited_partners=exited_partners,
        suppress_intimate_partner_recovery=bool(exiting_desire_room),
    )
    raw_choices_empty = not bool(cleaned)

    intimate_ctx = (
        {
            "is_active_intimate": False,
            "bp": None,
            "player_already_finished": False,
            "player_spent_and_finished": False,
            "partner_climaxed": False,
            "premature_finish": False,
            "partner_demanded": False,
            "in_refr_cooldown": False,
            "player_in_refr_cooldown": False,
            "last_act": "none",
            "player_meter": 0,
            "partner_meter": 0,
            "player_posture": "",
            "partner_posture": "",
            "partner_climaxes_map": None,
            "partner_satisfaction_map": {},
            "all_partners_climaxed": False,
            "ic_str": "",
            "climax_st": {},
            "phys_st": {},
            "primary_partner": "",
            "flow_stage": "S0",
            "active_bid": None,
            "allow_round_two": False,
            "unlocked_variations": [],
            "target_slots": 4,
        }
        if exiting_desire_room
        else _hydrate_intimate_scene_state(
            partners_list=partners_list,
            session_id=session_id,
            char=char,
            raw_choices_empty=raw_choices_empty,
            session=session,
        )
    )

    _is_combat_deck_batch = bool(cleaned) and all(
        isinstance(c, dict) and c.get("_combat_deck_card") for c in cleaned
    )
    if (cleaned or intimate_ctx["is_active_intimate"]) and partners_list:
        cleaned = _filter_and_enrich_dialogue_choices(
            cleaned,
            partners_list=partners_list,
            intimate_ctx=intimate_ctx,
            scenario=scenario,
            location=location,
            char=char,
            current_npcs=current_npcs,
            session_id=session_id,
            session=session,
            is_non_combat=is_non_combat,
            raw_choices_empty=raw_choices_empty,
        )
    elif not _is_combat_deck_batch:
        cleaned = _normalize_and_inject_open_hub_choices(
            cleaned,
            scenario=scenario,
            location=location,
            char=char,
            current_npcs=current_npcs,
            partners_list=partners_list,
            session_id=session_id,
            session=session,
            is_active_intimate=bool(intimate_ctx["is_active_intimate"]),
            exited_partners=exited_partners,
        )

    cleaned = _prune_absent_completed_and_unowned(
        cleaned,
        location=location,
        char=char,
        current_npcs=current_npcs,
        partners_list=partners_list,
        session_id=session_id,
    )

    finalized = _finalize_post_enrichment_filters(
        cleaned,
        scenario=scenario,
        location=location,
        char=char,
        dialogue_partner=dialogue_partner,
        partners_list=partners_list,
        current_npcs=current_npcs,
        session_id=session_id,
        departed_npcs=departed_npcs,
        is_non_combat=is_non_combat,
        intimate_ctx=intimate_ctx,
        session=session,
        is_combat_deck_batch=_is_combat_deck_batch,
    )
    if not exiting_desire_room:
        _phys_for_guard = (
            (intimate_ctx.get("phys_st") if isinstance(intimate_ctx, dict) else None)
            or (session.get("physical_state") if isinstance(session, dict) else None)
            or (db.get_session_physical_state(session_id) if session_id else None)
        )
        if isinstance(_phys_for_guard, dict) and _phys_for_guard.get("actors"):
            from .physical_guard import filter_and_sanitize_physical_choices

            _guard_party = [(char, [])] if isinstance(char, dict) else None
            _guard_dps = None
            if isinstance(session, dict):
                _raw_dps = session.get("dialogue_partners")
                if isinstance(_raw_dps, list) and _raw_dps:
                    _guard_dps = _raw_dps
                elif session.get("dialogue_partner") and str(session.get("dialogue_partner")).strip().lower() != "none":
                    _guard_dps = [str(session["dialogue_partner"]).strip()]
            finalized = filter_and_sanitize_physical_choices(
                finalized,
                _phys_for_guard,
                party=_guard_party,
                session_id=int(session_id or 0),
                dialogue_partners=_guard_dps,
            )
    return _strip_inactive_room_choices(
        _inject_patron_and_tithe_choices(
            finalized,
            scenario=scenario,
            char=char,
            current_npcs=current_npcs,
            partners_list=partners_list,
            session_id=session_id,
            session=session,
            is_combat_deck_batch=_is_combat_deck_batch,
            exited_partners=exited_partners,
        )
    )


def _inject_patron_and_tithe_choices(
    choices: list,
    *,
    scenario: str,
    char: dict | None,
    current_npcs: list | None,
    partners_list: list | None,
    session_id: int | None,
    session: dict | None,
    is_combat_deck_batch: bool,
    exited_partners: set | list | tuple | None = None,
) -> list:
    """Replace social choices with Patron Occult Inquiry deck or append location-gated tithe choices."""
    if is_combat_deck_batch or not isinstance(session, dict) or not isinstance(char, dict):
        return choices
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    if is_session_in_combat_sim(session) or is_session_in_desire_room(session):
        return choices
    try:
        from mechanics.magic.pacts import (
            build_contextual_pact_scene_choices,
            build_patron_dialogue_choices,
            build_patron_npc_actor,
            get_patron_by_id,
            is_entity_contracts_scenario,
            is_patron_allowed_in_scenario,
            is_patron_entity_actor,
        )
        scen_key = str(scenario or session.get("scenario") or "")
        if not is_entity_contracts_scenario(scen_key):
            return choices
        enemies = [
            e for e in (session.get("nearby_enemies") or ())
            if isinstance(e, dict) and int(e.get("hp", 0) or 0) > 0
        ]
        if enemies:
            return choices
        sid = int(session_id or session.get("id") or 0)
        uid = int(char.get("user_id") or session.get("host_user_id") or 0)
        active_pacts = list(char.get("active_pacts") or [])
        if not active_pacts and sid and uid:
            active_pacts = db.get_player_active_pacts(sid, uid) or []

        scene_npcs = [n for n in (current_npcs or session.get("current_npcs") or ()) if isinstance(n, dict)]
        patron_npcs = [n for n in scene_npcs if is_patron_entity_actor(n)]
        exited_lows = {str(p or "").strip().lower() for p in (exited_partners or ()) if p}
        partner_lows = {str(p or "").strip().lower() for p in (partners_list or ()) if p} - exited_lows
        active_patron = next(
            (pn for pn in patron_npcs if str(pn.get("name") or "").strip().lower() in partner_lows),
            None,
        )
        if (
            active_patron is None
            and len(patron_npcs) == 1
            and len(scene_npcs) == 1
            and str(patron_npcs[0].get("name") or "").strip().lower() not in exited_lows
        ):
            active_patron = patron_npcs[0]
        if active_patron is None:
            astral_info = session.get("_active_astral_patron")
            if isinstance(astral_info, dict) and astral_info.get("patron_id"):
                ast_pid = str(astral_info["patron_id"]).strip()
                matched_row = next(
                    (p for p in active_pacts if isinstance(p, dict) and str(p.get("patron_id") or "") == ast_pid),
                    None,
                )
                if matched_row is not None:
                    ast_pat = get_patron_by_id(
                        ast_pid,
                        scenario_or_key=scen_key,
                        contained_records=list(session.get("contained_anomalies_log") or ()),
                    )
                    if ast_pat and is_patron_allowed_in_scenario(ast_pat, scen_key):
                        active_patron = build_patron_npc_actor(
                            ast_pat,
                            char=char,
                            is_astral_communion=True,
                            is_bound_to_player=True,
                            bound_contract_row=matched_row,
                            scenario_or_key=scen_key,
                        )

        if active_patron is None and not active_pacts:
            return choices
        inv = db.get_inventory(uid) if uid else []
        w_nodes = db.get_session_world_nodes(sid) if sid else []

        if active_patron is not None:
            return build_patron_dialogue_choices(
                active_patron,
                session=session,
                char=char,
                active_pacts=active_pacts,
                inventory=inv,
                world_nodes=w_nodes,
                scenario_or_key=scen_key,
            )

        if not active_pacts:
            return choices
        contextual = build_contextual_pact_scene_choices(
            session,
            char,
            active_pacts=active_pacts,
            inventory=inv,
            scenario_or_key=scen_key,
            world_nodes=w_nodes,
        )
        if not contextual:
            return choices
        out = list(choices or [])
        seen_keys = {
            (str(c.get("intent") or "").lower(), str(c.get("patron_id") or ""))
            for c in out
            if isinstance(c, dict) and c.get("intent") and c.get("patron_id")
        }
        for cc in contextual:
            ck = (str(cc.get("intent") or "").lower(), str(cc.get("patron_id") or ""))
            if ck not in seen_keys:
                seen_keys.add(ck)
                out.append(cc)
        return out
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return choices


def sanitize_and_diversify_choices(
    choices: list,
    scenario: str = "fantasy",
    location: str = "",
    char: dict = None,
    dialogue_partner: str | list = None,
    current_npcs: list = None,
    session_id: int = None,
    departed_npcs: list = None,
    session: dict = None,
    exited_partners: Sequence[str] | None = None,
) -> list:
    """Framework-agnostic entrypoint for cleaning and diversifying scene choices."""
    _eff_sid = session_id or (session.get("id") if isinstance(session, dict) else None)
    with db.ReadUnitOfWork() if _eff_sid else nullcontext():
        return clean_choices_impl(
            None,
            choices,
            scenario=scenario,
            location=location,
            char=char,
            dialogue_partner=dialogue_partner,
            current_npcs=current_npcs,
            session_id=session_id,
            departed_npcs=departed_npcs,
            session=session,
            exited_partners=exited_partners,
        )
