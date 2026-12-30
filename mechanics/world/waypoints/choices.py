from __future__ import annotations
"""
Quest action choice generation and metadata tagging for the LLM.
"""
import re
import json
from typing import Optional, Any

import db
from mechanics.narrative.quests.heat_engine import _is_v2_dossier
from mechanics.system.text_bounds import MAX_CHOICE_LABEL_LEN, truncate_on_word_boundary
from .matching import check_location_matches_waypoint, get_story_quest_climax_location

_V2_LEADING_BADGE_RE = re.compile(r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝🗣️⚖️📦🕵️🎒🔥💰\s]+|\[[^\]\r\n]{1,40}\]\s*)+")
_V2_META_CHIP_RE = re.compile(
    r"\s*(?:\[(?:Option-B|DC\s*\d+|ALT|Main|Side|Quest|Story Quest|Bounty|Optional[^\]\r\n]*)\]"
    r"|\((?:STR|PER|END|CHA|INT|AGI|LUK|ITEM|NONE|FREE|Auto-Success|[+-]\s*\d+\s*DC|DC\s*\d+)\))\s*",
    re.IGNORECASE,
)
_OPTION_B_QRA_MAP: dict[str, str] = {
    "side_switch": "turn_in_side_switch",
    "blackmail_client": "turn_in_blackmail",
    "keep": "turn_in_keep",
    "fence": "turn_in_fence",
    "destroy": "turn_in_destroy",
}


def _is_v2_climax_ready_for_promotion(
    session_id: int,
    dossier: Optional[dict[str, Any]],
) -> bool:
    """Guard v2 climax promotion: refuse unknown location or public venue with unknown culprit."""
    if not _is_v2_dossier(dossier):
        return True
    climax_spec = (dossier or {}).get("climax_spec") or {}
    sg = climax_spec.get("situation_graph") or {}
    climax_sg = sg.get("climax") if isinstance(sg.get("climax"), dict) else {}
    if not bool(climax_sg.get("is_location_known", False)):
        return False
    if bool(climax_sg.get("is_culprit_known", False)):
        return True
    from mechanics.narrative.quests.situation_evaluator import is_private_or_restricted_climax_node

    nodes_by_id = (
        {
            str(n.get("node_id") or "").strip(): n
            for n in (db.get_session_world_nodes(session_id) or [])
            if isinstance(n, dict) and n.get("node_id")
        }
        if session_id
        else {}
    )
    climax_nid = str(climax_sg.get("node_id") or climax_spec.get("node_id") or "").strip()
    return bool(
        is_private_or_restricted_climax_node(
            nodes_by_id.get(climax_nid),
            node_id=climax_nid,
            nodes_by_id=nodes_by_id,
            climax_spec=climax_spec,
        )
    )


def _strip_v2_choice_meta_chips(label: str) -> str:
    """Strip stat badges, DC tags, and meta chips from player-facing v2 quest choice labels."""
    cleaned = _V2_LEADING_BADGE_RE.sub("", str(label or "").strip())
    cleaned = _V2_META_CHIP_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned or str(label or "").strip()


def _collect_in_context_v2_alternates(
    session_id: int,
    active_dossiers: dict[str, dict[str, Any]],
    current_location: str,
    session_row: Optional[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Surface discovered Option-B alternates ONLY when immediately in-context (zero stat/meta chips)."""
    if not session_id or not active_dossiers:
        return []
    from mechanics.narrative.quests.situation_evaluator import (
        _TERMINAL_STATUSES,
        _alias_set,
        _index_npc_rows,
        _npc_in_scene,
    )
    from mechanics.world.venues.mobility import get_session_dialogue_partners

    sess = session_row if isinstance(session_row, dict) else (db.get_session_meta(session_id) or {})
    present_npcs = list(sess.get("current_npcs") or sess.get("present_npcs") or [])
    dialogue_partners = list(get_session_dialogue_partners(sess) or [])
    curr_nid = str(
        sess.get("current_node_id")
        or (db.resolve_node_id_from_location(session_id, current_location) if current_location else "")
        or ""
    ).strip()

    roster_rows = db.get_world_roster(session_id, include_legacy_rosters=True) or []
    contacts_rows = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
    roster_by_key = _index_npc_rows([*roster_rows, *contacts_rows])
    nodes_by_id = {
        str(n.get("node_id") or "").strip(): n
        for n in (db.get_session_world_nodes(session_id) or [])
        if isinstance(n, dict) and n.get("node_id")
    }

    surfaced: list[dict[str, Any]] = []
    for qid, dos in active_dossiers.items():
        if not _is_v2_dossier(dos):
            continue
        climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), dict) else {}
        sg = climax.get("situation_graph") if isinstance(climax.get("situation_graph"), dict) else {}
        if str(sg.get("status") or "active").strip().lower() in _TERMINAL_STATUSES:
            continue
        is_story = str(dos.get("family_tier") or "").strip().lower() in ("story", "main_story") or str(qid).startswith("SQ-")

        for alt in (sg.get("alternates") or []):
            if not isinstance(alt, dict) or not alt.get("is_discovered"):
                continue
            if str(alt.get("status") or "active").strip().lower() not in ("active", "open"):
                continue
            t_npc_id = str(alt.get("target_npc_id") or "").strip()
            t_nid = str(alt.get("target_node_id") or "").strip()

            in_context = False
            alt_npc_disp = ""
            if t_npc_id:
                t_aliases = _alias_set(t_npc_id)
                if t_npc_id.lower() in roster_by_key:
                    row = roster_by_key[t_npc_id.lower()]
                    alt_npc_disp = str(row.get("name") or "")
                    t_aliases.update(_alias_set(row))
                for key in list(t_aliases):
                    row = roster_by_key.get(key)
                    if row:
                        t_aliases.update(_alias_set(row))
                        if not alt_npc_disp and row.get("name"):
                            alt_npc_disp = str(row["name"])
                in_context = _npc_in_scene(t_aliases, present_npcs, dialogue_partners)
            elif t_nid:
                t_node_name = str((nodes_by_id.get(t_nid) or {}).get("name") or "")
                in_context = bool(
                    (curr_nid and curr_nid == t_nid)
                    or (
                        current_location
                        and t_node_name
                        and check_location_matches_waypoint(
                            current_location,
                            t_node_name,
                            session_id=session_id,
                            current_node_id=curr_nid or None,
                            target_node_id=t_nid,
                        )
                    )
                )
            if not in_context:
                continue

            clean_lbl = _strip_v2_choice_meta_chips(str(alt.get("label") or ""))
            if not clean_lbl:
                continue
            method = str(alt.get("method") or "alternate").strip().lower()
            choice: dict[str, Any] = {
                "label": truncate_on_word_boundary(clean_lbl, MAX_CHOICE_LABEL_LEN),
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "quest_action",
                "sub_intent": "",
                "target_npc": alt_npc_disp or t_npc_id,
                "target_node_id": t_nid,
                "is_fallback": False,
                "quest_id": qid,
                "sub_obj_id": None,
                "stage_index": 1,
                "is_quest_action": True,
                "is_story_quest": is_story,
                "is_alternate": True,
                "is_premature_climax": False,
                "rush_climax": False,
                "alt_id": str(alt.get("alt_id") or ""),
                "contract_type": "alternate",
                "approach": method,
                "gold_cost": max(0, int(alt.get("cost_currency") or 0)),
                "_server_stamped": True,
                "_python_verified_quest": True,
            }
            if method in _OPTION_B_QRA_MAP:
                choice["quest_resolution_action"] = _OPTION_B_QRA_MAP[method]
            surfaced.append(choice)
    return surfaced


def _cap_v2_quest_choices(quest_choices: list[dict], v2_qids: set[str]) -> list[dict]:
    """Strip meta chips on v2 choices and cap stamped v2 choices to <= 2 concise options."""
    if not v2_qids or not quest_choices:
        return quest_choices
    legacy_choices: list[dict] = []
    v2_choices: list[dict] = []
    for qc in quest_choices:
        if isinstance(qc, dict) and str(qc.get("quest_id") or "") in v2_qids:
            clean = dict(qc)
            clean["label"] = truncate_on_word_boundary(
                _strip_v2_choice_meta_chips(str(clean.get("label") or "")),
                MAX_CHOICE_LABEL_LEN,
            )
            clean["is_premature_climax"] = False
            clean["rush_climax"] = False
            v2_choices.append(clean)
        else:
            legacy_choices.append(qc)
    if not v2_choices:
        return legacy_choices

    alt_seen = False
    lead_seen = False
    ranked: list[tuple[int, int, dict]] = []
    for idx, vc in enumerate(v2_choices):
        if vc.get("is_climax_action"):
            prio = 0
        elif vc.get("is_alternate") and not alt_seen:
            prio = 1
            alt_seen = True
        elif not vc.get("is_alternate") and not lead_seen:
            prio = 2
            lead_seen = True
        else:
            prio = 3
        ranked.append((prio, idx, vc))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return legacy_choices + [item[2] for item in ranked[:2]]


def has_caseboard_breakthrough_for_waypoint(
    session_id: int | dict, wp: dict, quest_obj: dict = None
) -> bool:
    """Checks if the quest associated with the waypoint has an active caseboard breakthrough tag."""
    from mechanics.narrative.quests.blueprints import has_quest_note_flag
    if quest_obj and has_quest_note_flag(quest_obj.get("quest_notes"), "caseboard_breakthrough"):
        return True
    if has_quest_note_flag(wp.get("quest_notes"), "caseboard_breakthrough"):
        return True
    sid = session_id if isinstance(session_id, int) else (session_id.get("id") if isinstance(session_id, dict) else 0)
    qid = wp.get("quest_id")
    if sid and qid:
        try:
            q_row = db.get_quest_by_id(sid, qid)
            if q_row and has_quest_note_flag(q_row.get("quest_notes"), "caseboard_breakthrough"):
                return True
        except Exception:
            pass
    return False


def get_active_companion_for_waypoint(session_id: int | dict, wp: dict) -> dict | None:
    """
    Returns the primary active companion in the party (or temporary hangout companion
    in non-combat scenarios) for waypoint assistance, if any.
    Enriches companion role/club from contacts if needed and prefers a role-matching companion.
    """
    sid = session_id if isinstance(session_id, int) else (session_id.get("id") if isinstance(session_id, dict) else 0)
    if not sid:
        return None
    try:
        # Phase 5 A18: Companion Assistance Privacy Gate
        sess = session_id if isinstance(session_id, dict) else db.get_session(sid)
        if isinstance(sess, dict):
            cur_nid = sess.get("current_node_id") or ""
            curr_node = db.get_world_node(sid, cur_nid) if cur_nid else None
            if curr_node and curr_node.get("privacy_level") == "private":
                intimate_active = bool(sess.get("_intimate_active") or sess.get("intimate_contact"))
                if not intimate_active:
                    return None

        party = list(db.get_session_party_npcs(sid) or [])
        temp_comps = list(db.get_temporary_companions(sid) or [])
        all_raw = party + temp_comps
        if not all_raw:
            return None

        target_npc_low = str((wp or {}).get("target_npc") or "").strip().lower()
        contacts_by_name = {}
        try:
            for c in (db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or []):
                if isinstance(c, dict) and c.get("name"):
                    contacts_by_name[str(c["name"]).strip().lower()] = c
        except Exception:
            pass

        candidates = []
        seen_names = set()
        for comp in all_raw:
            if not isinstance(comp, dict) or not comp.get("name"):
                continue
            c_name = str(comp["name"]).strip()
            c_low = c_name.lower()
            if c_low in seen_names:
                continue
            if target_npc_low and c_low == target_npc_low:
                continue
            seen_names.add(c_low)
            enriched = dict(comp)
            if not (enriched.get("role") or enriched.get("club")) and c_low in contacts_by_name:
                c_rec = contacts_by_name[c_low]
                b_info = c_rec.get("basic_info") if isinstance(c_rec.get("basic_info"), dict) else {}
                enriched["role"] = c_rec.get("role") or b_info.get("role") or b_info.get("occupation") or ""
                enriched["club"] = c_rec.get("club") or b_info.get("club") or ""
            candidates.append(enriched)

        if not candidates:
            return None

        if len(candidates) > 1 and wp:
            try:
                from mechanics.narrative.quests.blueprints import evaluate_companion_assist_for_blueprint, get_blueprint_for_archetype
                bp_id = wp.get("blueprint_id") or get_blueprint_for_archetype(wp.get("archetype", ""), wp.get("stage_label", ""))
                for cand in candidates:
                    if evaluate_companion_assist_for_blueprint(cand, bp_id).get("is_role_match"):
                        return cand
            except Exception:
                pass

        return candidates[0]
    except Exception:
        pass
    return None



def _char_stat_val(char_obj: Optional[dict], stat_name: str) -> Optional[int]:
    """Reads a character stat cleanly from either enriched `stats` dict or flat DB column."""
    if not isinstance(char_obj, dict) or not stat_name:
        return None
    st_key = str(stat_name).strip().upper()
    stats_map = char_obj.get("stats")
    if isinstance(stats_map, dict) and st_key in stats_map and stats_map.get(st_key) is not None:
        return int(stats_map[st_key])
    col_key = getattr(db, "STAT_COLUMN", {}).get(st_key)
    raw = char_obj.get(col_key) if col_key else None
    if raw is None and st_key in char_obj:
        raw = char_obj.get(st_key)
    if raw is None and st_key.lower() in char_obj:
        raw = char_obj.get(st_key.lower())
    return int(raw) if raw is not None else None


def _build_clue_source_choice(
    src: dict,
    char: Optional[dict],
    current_location: str,
    lang: str,
    quest_id: Any,
    sub_obj_id: Any,
    stage_index: int,
    is_story: bool,
    *,
    is_bonus: bool = False,
    fallback_hint: str = "",
    default_req: int = 3,
    target_npc: str = "",
    out_of_window_dc_penalty: int = 0,
    main_dc_adj: int = 0,
) -> dict:
    """Build a standardized `key_clue` quest action choice dict for either open or bonus clue sources."""
    off_hours = bool(src.get("off_hours_fallback"))
    raw_kind = str(src.get("kind") or "record")
    kind = raw_kind.lower()
    intent = "investigate_clue" if (off_hours or kind != "witness") else "dialogue_init"
    stat = "PER" if off_hours else str(src.get("stat") or ("CHA" if kind == "witness" else "PER")).upper()
    stat_val = _char_stat_val(char, stat)
    src_req = max(2, min(8, stat_val - 1)) if stat_val is not None else default_req
    dc_offset = int(src.get("dc_offset") or 0)
    if not is_bonus:
        if out_of_window_dc_penalty > 0:
            src_req = min(12, src_req + out_of_window_dc_penalty)
        if main_dc_adj != 0 or src.get("dc_offset"):
            src_req = max(2, min(14, src_req + main_dc_adj + dc_offset))
    if off_hours:
        from mechanics.narrative.scene.dossier_compiler import build_off_hours_trace_prose
        npc_for_prose = str(src.get("npc_name") or ("" if is_bonus else target_npc) or "")
        prose = build_off_hours_trace_prose(
            src.get("location") or current_location,
            npc_name=npc_for_prose,
            lang=lang,
        )
        hint = prose["label"]
        src_req = min(16, int(src_req) + 2)
        choice_npc = ""
    elif is_bonus:
        hint = str(src.get("approach_hint") or fallback_hint).strip()
        choice_npc = str(src.get("npc_name") or "")
    else:
        hint = str(src.get("approach_hint") or fallback_hint).strip().rstrip(".")
        choice_npc = str(src.get("npc_name") or target_npc or "").strip() if kind == "witness" else ""
    choice = {
        "label": f"{hint} ({stat})",
        "stat": stat,
        "requirement": src_req,
        "mp_cost": 0,
        "intent": intent,
        "sub_intent": "",
        "target_npc": choice_npc,
        "is_fallback": False,
        "quest_id": quest_id,
        "sub_obj_id": sub_obj_id,
        "stage_index": stage_index,
        "is_quest_action": True,
        "is_story_quest": is_story,
        "contract_type": "key_clue",
        "approach": "trace" if off_hours else (raw_kind if is_bonus else kind),
        "clue_source_id": str(src.get("source_id") or ""),
        "off_hours_fallback": off_hours,
        "_server_stamped": True,
        "_python_verified_quest": True,
        "gold_cost": 0,
        "dc_mod": (2 if off_hours else 0) if is_bonus else (out_of_window_dc_penalty + dc_offset + (2 if off_hours else 0)),
    }
    if is_bonus:
        choice["is_bonus_clue"] = True
    return choice


def generate_quest_action_choices(
    session_id: int | dict,
    current_location: str = "",
    scen_key: str = "fantasy",
    char: dict = None,
    dossier: Optional[dict] = None,
    session: Optional[dict] = None,
    session_time: Optional[tuple] = None,
) -> list[dict]:
    """
    Deterministically synthesizes dedicated Quest Action choices whenever the player is at the
    target location coordinates of an active waypoint stage or ready for a Story Quest Climax.
    Each choice is tagged with explicit quest metadata (quest_id, sub_obj_id, stage_index, is_quest_action=True).
    """
    _sess_cache: Optional[dict] = session if isinstance(session, dict) else None
    if isinstance(session_id, dict):
        sess_dict = session_id
        _sess_cache = sess_dict
        session_id = sess_dict.get("id") or 0
        if not current_location or isinstance(current_location, (list, tuple)):
            current_location = sess_dict.get("current_location", "")
        if scen_key == "fantasy" and sess_dict.get("scenario"):
            scen_key = sess_dict.get("scenario")

    if not session_id or not current_location:
        return []

    quest_choices = []
    _v2_qids: set[str] = set()
    _dossier_cache: dict[str, Any] = {}
    if isinstance(dossier, dict) and dossier.get("quest_id"):
        _dqid = str(dossier["quest_id"])
        _dossier_cache[_dqid] = dossier
        if _is_v2_dossier(dossier):
            _v2_qids.add(_dqid)

    # 1. Check if Story Quest is in Climax Ready state (or premature showdown)
    story_quest, climax_loc = get_story_quest_climax_location(session_id, allow_premature=True)
    if story_quest and climax_loc and check_location_matches_waypoint(current_location, climax_loc):
        sq_title = story_quest.get("title", "Story Quest")
        sq_qid = str(story_quest.get("quest_id") or "")
        sub_objs = story_quest.get("sub_objectives", []) or []
        _sq_dos = (
            story_quest.get("dossier")
            or (dossier if isinstance(dossier, dict) and str(dossier.get("quest_id") or "") == sq_qid else None)
            or (db.get_quest_dossier(session_id, sq_qid) if sq_qid else None)
            or {}
        )
        if sq_qid and _sq_dos:
            _dossier_cache.setdefault(sq_qid, _sq_dos)
        _is_v2_sq = _is_v2_dossier(_sq_dos)
        if _is_v2_sq and sq_qid:
            _v2_qids.add(sq_qid)
        _sq_cs = (_sq_dos.get("climax_spec") or {}) if isinstance(_sq_dos, dict) else {}
        _main_stages = _sq_cs.get("main_stages") or []
        _has_incomplete_ms = any(
            isinstance(ms, dict)
            and not ms.get("is_climax_stage")
            and str(ms.get("status") or "").lower() not in ("completed", "bypassed")
            for ms in _main_stages
        )
        is_premature = (
            False
            if _is_v2_sq
            else (
                _has_incomplete_ms
                if _main_stages
                else bool(sub_objs and not db.is_quest_main_objectives_complete(sub_objs))
            )
        )
        stat = "CHA" if "high_school" in scen_key or "modern" in scen_key else ("INT" if "sci" in scen_key else "STR")
        req = 6
        if char and isinstance(char.get("stats"), dict):
            c_stat = int(char["stats"].get(stat, 5))
            req = max(4, min(10, c_stat))
        if _is_v2_sq:
            req = max(2, min(14, req - int(_sq_cs.get("aid_dc_reduction") or 0)))
        else:
            req = max(2, min(14, req - int(_sq_cs.get("aid_dc_reduction") or 0) + int(_sq_cs.get("alert_dc_bonus") or 0)))
            if is_premature:
                req += 4  # Phase 5 A11: +4 DC penalty for premature confrontation (legacy v1 only)

        if is_premature:
            if _sess_cache is None and session_id:
                _sess_cache = db.get_session(session_id) or {}
            raw_lang = str((_sess_cache or {}).get("narration_language") or (_sess_cache or {}).get("language") or "en").strip().lower()[:2]
            _rush_labels = {
                "en": f"Confront the threat for '{sq_title}' without full evidence ({stat})",
                "pl": f"Staw czoła zagrożeniu w '{sq_title}' bez pełnych dowodów ({stat})",
                "ms": f"Hadapi ancaman '{sq_title}' secara langsung tanpa bukti penuh ({stat})",
                "zh": f"在证据不全时直面「{sq_title}」的威胁 ({stat})",
                "de": f"Bedrohung für '{sq_title}' ohne volle Beweise direkt stellen ({stat})",
            }
            climax_label = _rush_labels.get(raw_lang, _rush_labels["en"])
        else:
            clx_ms_list = [ms for ms in (_sq_cs.get("main_stages") or []) if isinstance(ms, dict)]
            clx_stage = next((ms for ms in clx_ms_list if ms.get("is_climax_stage")), None)
            if clx_stage is None and clx_ms_list:
                clx_stage = clx_ms_list[-1]
            bc_verb = str((((clx_stage or {}).get("beat_contract") or {}).get("player_verb") or (clx_stage or {}).get("stage_label") or "")).strip()
            has_leak = bool(
                not bc_verb
                or re.search(r"\b(?:HP|MP|DC)\b", bc_verb)
                or "_JSON" in bc_verb
                or "hidden lair" in bc_verb.lower()
                or "uncover leads" in bc_verb.lower()
            )
            if not has_leak:
                climax_label = bc_verb if (_is_v2_sq or bc_verb.endswith(")")) else f"{bc_verb} ({stat})"
            elif "high_school" in scen_key or "modern" in scen_key:
                climax_label = f"Present your resolution plan for '{sq_title}' and coordinate the student body" + ("" if _is_v2_sq else f" ({stat})")
            elif "cyberpunk" in scen_key or "scifi" in scen_key:
                climax_label = f"Execute the final operation and secure '{sq_title}'" + ("" if _is_v2_sq else f" ({stat})")
            elif "postapoc" in scen_key:
                climax_label = f"Rally the survivors and overcome the crisis of '{sq_title}'" + ("" if _is_v2_sq else f" ({stat})")
            elif "nsfw" in scen_key:
                climax_label = f"Take the decisive initiative and resolve '{sq_title}'" + ("" if _is_v2_sq else f" ({stat})")
            else:
                climax_label = f"Confront the threat and bring '{sq_title}' to a decisive resolution" + ("" if _is_v2_sq else f" ({stat})")

        if (not _is_v2_sq) or _is_v2_climax_ready_for_promotion(session_id, _sq_dos):
            quest_choices.append({
                "label": _strip_v2_choice_meta_chips(climax_label) if _is_v2_sq else climax_label,
                "stat": stat,
                "requirement": req,
                "mp_cost": 0,
                "intent": "general_action",
                "sub_intent": "",
                "target_npc": "",
                "is_fallback": False,
                "quest_id": sq_qid,
                "sub_obj_id": None,
                "stage_index": 99,
                "is_quest_action": True,
                "is_story_quest": True,
                "is_climax_action": True,
                "is_premature_climax": False if _is_v2_sq else is_premature,
                "rush_climax": False if _is_v2_sq else is_premature,
                "_server_stamped": True,
                "_python_verified_quest": True,
                "contract_type": "climax"
            })

    active_wps = db.get_all_session_active_waypoints(session_id)
    if session_id:
        _active_qids = {
            str(q.get("quest_id") or "")
            for q in (db.get_session_quests(session_id, status="Active") or [])
            if isinstance(q, dict) and q.get("quest_id")
        }
        for _dos_row in (db.get_session_quest_dossiers(session_id, status_stage="compiled") or []):
            _dq = str((_dos_row or {}).get("quest_id") or "")
            if _dq and _dq in _active_qids and _is_v2_dossier(_dos_row):
                _dossier_cache[_dq] = _dos_row
                _v2_qids.add(_dq)
    _in_context_v2_alts = (
        _collect_in_context_v2_alternates(
            session_id,
            {qid: _dossier_cache[qid] for qid in _v2_qids if qid in _dossier_cache},
            current_location,
            _sess_cache,
        )
        if _v2_qids
        else []
    )
    if not active_wps and not quest_choices and not _in_context_v2_alts:
        return []
    quest_choices.extend(_in_context_v2_alts)

    _wps_cache: dict[tuple, list] = {}
    _char_cache: dict[Any, Any] = {}
    _time_cache = (
        session_time
        if session_time is not None
        else (db.get_session_time(session_id) if session_id else (1, 480, 0))
    )

    for wp in active_wps:
        from .matching import (
            resolve_effective_waypoint_location,
            is_waypoint_npc_present_in_scene,
            resolve_waypoint_target_npc,
            can_waypoint_match_via_npc_presence,
            get_matching_clue_sources_for_location,
        )
        qid = wp.get("quest_id", "")
        qid_key = str(qid or "")
        if session_id and qid_key and qid_key not in _dossier_cache:
            _dossier_cache[qid_key] = db.get_quest_dossier(session_id, qid_key)
        _wp_dos = _dossier_cache.get(qid_key)
        target_loc = wp.get("target_location", "")
        target_npc = resolve_waypoint_target_npc(session_id, wp) or wp.get("target_npc", "")
        eff_loc = resolve_effective_waypoint_location(session_id, wp, session=_sess_cache, session_time=_time_cache) if session_id else target_loc
        static_loc = wp.get("static_target_location") or target_loc
        can_npc_match = can_waypoint_match_via_npc_presence(target_npc, wp.get("stage_key", ""), current_location, wp)
        clue_info = get_matching_clue_sources_for_location(
            session_id,
            qid,
            wp.get("sub_obj_id"),
            current_location,
            waypoint=wp,
            include_bonus=True,
            dossier=_wp_dos,
        )
        has_open_clue_here = bool(clue_info.get("matching_open_sources"))
        has_bonus_clue_here = bool(clue_info.get("matching_bonus_sources"))
        if clue_info.get("is_clue_stage") or str(wp.get("completion_trigger") or "") == "key_clue":
            loc_matched = has_open_clue_here
        else:
            loc_matched = (
                (eff_loc and check_location_matches_waypoint(current_location, eff_loc, session_id=session_id))
                or (static_loc and check_location_matches_waypoint(current_location, static_loc, session_id=session_id))
                or (bool(target_npc) and can_npc_match and is_waypoint_npc_present_in_scene(session_id, target_npc))
            )

        # Emit E2 bonus corroborating clue choices even when active stage is in another room
        if has_bonus_clue_here and len(quest_choices) < 3:
            b_qid = wp.get("quest_id", "")
            b_is_story = bool(wp.get("is_story_quest") or "SQ-" in str(b_qid) or "story" in str(b_qid).lower())
            if _sess_cache is None and session_id:
                _sess_cache = db.get_session(session_id) or {}
            b_eff_lang = str((_sess_cache or {}).get("narration_language") or (_sess_cache or {}).get("language") or "en")
            for bsrc in (clue_info.get("matching_bonus_sources") or []):
                if len(quest_choices) >= 3:
                    break
                quest_choices.append(
                    _build_clue_source_choice(
                        bsrc,
                        char,
                        current_location,
                        b_eff_lang,
                        b_qid,
                        wp.get("sub_obj_id"),
                        int(bsrc.get("_stage_index") or 1),
                        b_is_story,
                        is_bonus=True,
                        fallback_hint=f"Corroborate {(bsrc.get('_key_clue') or {}).get('title') or 'earlier lead'}",
                    )
                )

        if not loc_matched:
            continue

        from .matching import normalize_waypoint_trigger

        trigger = normalize_waypoint_trigger(
            wp.get("completion_trigger"),
            target_npc=str(target_npc or ""),
        )
        if trigger not in ("skill_check", "inspect_prop", "talk_to_npc", "resource_progress", "defeat_target", "action", "key_clue"):
            continue

        stage_label = wp.get("stage_label", "").strip()
        if not stage_label:
            continue

        qid = wp.get("quest_id", "")
        sub_obj_id = wp.get("sub_obj_id")
        stage_idx = wp.get("stage_index", 1)
        quest_title = wp.get("quest_title", "Quest")
        is_story = bool(wp.get("is_story_quest") or "SQ-" in str(qid) or "story" in str(qid).lower())
        prefix = "Story Quest" if is_story else "Bounty"
        icon = "⭐" if is_story else "🎯"
        bp_id = wp.get("blueprint_id") or ""
        _wp_cs = (_wp_dos or {}).get("climax_spec") or {}
        _wp_opt_lead = next(
            (ld for ld in ((_wp_dos or {}).get("leads_graph") or []) if isinstance(ld, dict) and ld.get("is_optional") and int(ld.get("sub_obj_id") or -1) == int(sub_obj_id if sub_obj_id is not None else -2)),
            None,
        )
        if _wp_opt_lead:
            _opt_badge = str(_wp_opt_lead.get("badge") or f"Optional — {str(_wp_opt_lead.get('role') or 'aid').title()}")
            prefix = f"{prefix} | {_opt_badge}"
        res_approach = str(wp.get("resolution_approach") or "")
        reward_gold = int(wp.get("reward_gold") or 30)

        # Check total stages for this sub_obj or quest
        _wp_cache_key = (session_id, qid, sub_obj_id)
        if _wp_cache_key not in _wps_cache:
            _wps_cache[_wp_cache_key] = db.get_quest_waypoints(session_id, qid, sub_obj_id) or []
        all_wps = _wps_cache[_wp_cache_key]
        total_stages = len(all_wps) or 1

        # Check player gold
        player_gold = 0
        if char and isinstance(char.get("gold"), (int, float)):
            player_gold = int(char["gold"])
        elif session_id:
            try:
                if _sess_cache is None:
                    _sess_cache = db.get_session(session_id) if not isinstance(session_id, dict) else session_id
                sess_obj = _sess_cache
                h_uid = sess_obj.get("host_user_id") if sess_obj else None
                if h_uid:
                    if h_uid not in _char_cache:
                        _char_cache[h_uid] = db.get_character(h_uid)
                    h_char = _char_cache.get(h_uid)
                    if h_char and isinstance(h_char.get("gold"), (int, float)):
                        player_gold = int(h_char["gold"])
            except Exception:
                pass

        # Phase 3: Off-Duty Guard & Time Window Evaluation
        from .matching import get_waypoint_npc_schedule_info
        from mechanics.narrative.quests.blueprints import evaluate_waypoint_time_window, is_purely_time_locked_stage

        curr_day, curr_min = _time_cache[0], _time_cache[1]
        sched_info = get_waypoint_npc_schedule_info(session_id, wp, session=_sess_cache, session_time=_time_cache) if session_id else {"is_off_duty": False}
        open_clue_srcs = list(clue_info.get("matching_open_sources") or []) if trigger == "key_clue" else []
        has_non_witness_open_source = any(
            isinstance(src, dict) and str(src.get("kind") or "").lower() != "witness"
            for src in open_clue_srcs
        )
        if sched_info.get("is_off_duty") and not (trigger == "key_clue" and has_non_witness_open_source):
            wait_m = int(sched_info.get("wait_until_morning_minutes") or 480)
            wake_clk = sched_info.get("wake_clock") or "07:30"
            quest_choices.append({
                "label": f"Wait until {wake_clk} to meet {target_npc} after their rest",
                "stat": "FREE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "general_action",
                "sub_intent": "",
                "target_npc": target_npc or "",
                "is_fallback": False,
                "quest_id": qid,
                "sub_obj_id": sub_obj_id,
                "stage_index": stage_idx,
                "is_quest_action": True,
                "is_story_quest": is_story,
                "contract_type": trigger,
                "approach": "wait_until_morning",
                "gold_cost": 0,
                "wait_minutes": wait_m,
            })
            if not (trigger == "key_clue" and open_clue_srcs):
                if len(quest_choices) >= 3:
                    break
                continue

        v_phases = wp.get("valid_time_phases") or []
        from mechanics.system.time_engine import resolve_session_season_key

        _wp_sess = session if isinstance(session, dict) else (session_id if isinstance(session_id, dict) else None)
        time_eval = evaluate_waypoint_time_window(
            curr_min, v_phases, season=resolve_session_season_key(_wp_sess, curr_day)
        )
        out_of_window_dc_penalty = 0
        if not sched_info.get("is_off_duty") and v_phases and not time_eval["is_valid"]:
            t_phase = time_eval["target_phase"]
            t_clock = time_eval["target_clock"]
            wait_m = int(time_eval["wait_minutes"] or 60)
            quest_choices.append({
                "label": f"Stake out the area until {t_clock} ({t_phase})",
                "stat": "FREE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "general_action",
                "sub_intent": "",
                "target_npc": target_npc or "",
                "is_fallback": False,
                "quest_id": qid,
                "sub_obj_id": sub_obj_id,
                "stage_index": stage_idx,
                "is_quest_action": True,
                "is_story_quest": is_story,
                "contract_type": trigger,
                "approach": "wait_for_window",
                "gold_cost": 0,
                "wait_minutes": wait_m,
            })
            if is_purely_time_locked_stage(stage_label, quest_title):
                if len(quest_choices) >= 3:
                    break
                continue
            out_of_window_dc_penalty = 3

        burned_opt_map = (_wp_dos or {}).get("burned_approaches") or {}
        unburned_opt_approaches: list[dict] = []
        prim_opt_ap: dict | None = None
        prim_opt_gold = 0
        prim_opt_approach = "direct"
        if isinstance(_wp_opt_lead, dict):
            opt_tkey = (
                f"{str(_wp_opt_lead.get('target_npc') or '').strip().lower()}@"
                f"{str(_wp_opt_lead.get('target_location') or '').strip().lower()}"
            )
            burned_opt_codes = {str(x).upper() for x in (burned_opt_map.get(opt_tkey) or [])}
            for ap in (_wp_opt_lead.get("approaches") or []):
                if not isinstance(ap, dict) or ap.get("burned"):
                    continue
                ap_id_u = str(ap.get("approach_id") or "").upper()
                ap_stat_u = str(ap.get("stat") or "PER").upper()
                if ap_id_u in burned_opt_codes or ap_stat_u in burned_opt_codes:
                    continue
                ap_gold = int(ap.get("gold_cost") or 0)
                if ap_id_u == "BRIBE" and ap_gold > 0 and player_gold < ap_gold:
                    continue
                unburned_opt_approaches.append(ap)

        # Deduce primary stat: prefer unburned optional lead approaches when available, else stage label keywords
        if unburned_opt_approaches:
            prim_opt_ap = next(
                (a for a in unburned_opt_approaches if str(a.get("stat") or "").upper() != "ITEM"),
                unburned_opt_approaches[0],
            )
            stat = str(prim_opt_ap.get("stat") or "PER").upper()
            prim_opt_gold = int(prim_opt_ap.get("gold_cost") or 0)
            prim_opt_approach = str(prim_opt_ap.get("approach_id") or "direct")
        else:
            label_lower = stage_label.lower()
            if any(w in label_lower for w in ("interrogate", "gossip", "convince", "persuade", "charm", "seduce", "negotiate", "confront", "talk", "speak")):
                stat = "CHA"
            elif any(w in label_lower for w in ("search", "investigate", "analyze", "decipher", "examine", "hack", "study", "identify", "read", "formula", "blueprint", "notes", "evidence")):
                stat = "INT"
            elif any(w in label_lower for w in ("sneak", "eavesdrop", "pick", "steal", "infiltrate", "bypass", "evade", "climb", "slip", "shadow")):
                stat = "AGI"
            elif any(w in label_lower for w in ("force", "pry", "break", "lift", "smash", "strike", "breach")):
                stat = "STR"
            elif any(w in label_lower for w in ("track", "scout", "spot", "perceive", "notice", "detect", "survey")):
                stat = "PER"
            elif any(w in label_lower for w in ("survive", "endure", "shield", "resist", "withstand")):
                stat = "END"
            else:
                stat = "INT" if "high_school" in scen_key or "modern" in scen_key else "AGI"

        req = 0 if stat == "ITEM" else 3
        _wp_is_v2 = _is_v2_dossier(_wp_dos)
        _main_dc_adj = (
            -int(_wp_cs.get("aid_dc_reduction") or 0)
            + (0 if _wp_is_v2 else int(_wp_cs.get("alert_dc_bonus") or 0))
            if (_wp_cs and not _wp_opt_lead)
            else 0
        )
        if stat != "ITEM" and char and isinstance(char.get("stats"), dict):
            c_stat = int(char["stats"].get(stat, 5))
            req = max(2, min(8, c_stat - 1))
        if stat != "ITEM" and out_of_window_dc_penalty > 0:
            req = min(12, req + out_of_window_dc_penalty)

        if stat != "ITEM" and _main_dc_adj != 0:
            req = max(2, min(14, req + _main_dc_adj))
        clean_stage = stage_label[0].upper() + stage_label[1:] if len(stage_label) > 1 else stage_label
        if clean_stage.endswith("."):
            clean_stage = clean_stage[:-1]

        req_item = wp.get("required_item") or wp.get("quest_required_item") or ""

        # Special Case: Anomalous Incursions Out-of-Combat Non-Hostile Entity Containment (all 4 narrative approaches)
        try:
            from content import scenario_data
            if scenario_data.is_anomalous_incursions_scenario(scen_key):
                from mechanics.world.events.anomalous import (
                    is_non_hostile_entity_containment_waypoint,
                    extract_non_hostile_entity_name,
                    build_non_hostile_narrative_choices,
                )
                if is_non_hostile_entity_containment_waypoint(wp, all_wps=all_wps):
                    ent_nm = extract_non_hostile_entity_name(wp)
                    nh_choices = build_non_hostile_narrative_choices(
                        ent_nm,
                        mode="quest",
                        char=char,
                        quest_id=qid,
                        sub_obj_id=sub_obj_id,
                        stage_index=stage_idx,
                        is_story_quest=is_story,
                        contract_type=trigger,
                        dc_mod=out_of_window_dc_penalty, session_id=session_id,
                    )
                    quest_choices.extend(nh_choices)
                    break
        except Exception:
            pass

        # Special Case: Guaranteed Stage 3 Turn-In after sparing the target
        if res_approach == "spared_deception" and stage_idx >= 3:
            choice_label = f"Present the staged proof of elimination to {target_npc or 'your client'} (Auto-Success)"
            quest_choices.append({
                "label": choice_label,
                "stat": "NONE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "dialogue_init" if trigger == "talk_to_npc" else "general_action",
                "sub_intent": "",
                "target_npc": target_npc or "",
                "is_fallback": False,
                "quest_id": qid,
                "sub_obj_id": sub_obj_id,
                "stage_index": stage_idx,
                "is_quest_action": True,
                "is_story_quest": is_story,
                "contract_type": trigger,
                "approach": "spared_turn_in",
                "gold_cost": 0,
                "dc_mod": 0,
            })
            if len(quest_choices) >= 3:
                break
            continue

        q_intent = "dialogue_init" if trigger == "talk_to_npc" else "investigate_clue"
        if trigger == "key_clue" and clue_info.get("matching_open_sources"):
            if _sess_cache is None and session_id:
                _sess_cache = db.get_session(session_id) or {}
            k_eff_lang = str((_sess_cache or {}).get("narration_language") or (_sess_cache or {}).get("language") or "en")
            for ksrc in (clue_info.get("matching_open_sources") or []):
                if len(quest_choices) >= 3:
                    break
                quest_choices.append(
                    _build_clue_source_choice(
                        ksrc,
                        char,
                        current_location,
                        k_eff_lang,
                        qid,
                        sub_obj_id,
                        stage_idx,
                        is_story,
                        is_bonus=False,
                        fallback_hint=clean_stage,
                        default_req=req,
                        target_npc=target_npc,
                        out_of_window_dc_penalty=out_of_window_dc_penalty,
                        main_dc_adj=_main_dc_adj,
                    )
                )
        else:
            if req_item and (target_npc or any(k in stage_label.lower() for k in ("deliver", "return", "give", "hand", "turn in"))):
                if req_item.lower() in clean_stage.lower():
                    choice_label = f"{clean_stage} ({stat})"
                else:
                    choice_label = f"Deliver {req_item} to {target_npc or clean_stage} ({stat})"
            elif target_npc and target_npc.lower() not in clean_stage.lower():
                choice_label = f"Speak with {target_npc} about {clean_stage} ({stat})"
            else:
                choice_label = f"{clean_stage} ({stat})"

            q_intent = "dialogue_init" if trigger == "talk_to_npc" else "investigate_clue"
            quest_choices.append({
                "label": choice_label,
                "stat": stat,
                "requirement": req,
                "mp_cost": 0,
                "intent": q_intent,
                "sub_intent": "",
                "target_npc": target_npc or "",
                "is_fallback": False,
                "quest_id": qid,
                "sub_obj_id": sub_obj_id,
                "stage_index": stage_idx,
                "is_quest_action": True,
                "is_story_quest": is_story,
                "contract_type": trigger,
                "approach": prim_opt_approach if _wp_opt_lead else "direct",
                "gold_cost": prim_opt_gold if _wp_opt_lead else 0,
                "dc_mod": out_of_window_dc_penalty,
            })

        # Phase 4: Caseboard Deduction Breakthrough Shortcut Choice
        if len(quest_choices) < 3 and has_caseboard_breakthrough_for_waypoint(session_id, wp):
            target_disp = target_npc or "the target"
            quest_choices.append({
                "label": f"Confront {target_disp} with verified caseboard deductions (Auto-Success)",
                "stat": "FREE",
                "requirement": 0,
                "mp_cost": 0,
                "intent": "dialogue_init" if trigger == "talk_to_npc" else "investigate_clue",
                "sub_intent": "",
                "target_npc": target_npc or "",
                "is_fallback": False,
                "quest_id": qid,
                "sub_obj_id": sub_obj_id,
                "stage_index": stage_idx,
                "is_quest_action": True,
                "is_story_quest": is_story,
                "contract_type": trigger,
                "approach": "breakthrough_leverage",
                "gold_cost": 0,
                "dc_mod": 0,
            })

        # Phase 4: Active Companion Assist Choice
        if len(quest_choices) < 3:
            active_companion = get_active_companion_for_waypoint(session_id, wp)
            if active_companion:
                from mechanics.narrative.quests.blueprints import evaluate_companion_assist_for_blueprint
                assist_info = evaluate_companion_assist_for_blueprint(active_companion, bp_id)
                comp_name = assist_info["companion_name"]
                if assist_info["is_role_match"]:
                    role_lbl = assist_info["matched_role_label"]
                    comp_lbl = f"Ask {comp_name} to use their {role_lbl} expertise to bypass the challenge (Auto-Success)"
                    c_stat = "FREE"
                    c_req = 0
                    c_dc_mod = 0
                else:
                    comp_lbl = f"Have {comp_name} assist and cover you (-3 DC) ({stat})"
                    c_stat = stat
                    c_req = max(2, req - 3)
                    c_dc_mod = -3

                quest_choices.append({
                    "label": comp_lbl,
                    "stat": c_stat,
                    "requirement": c_req,
                    "mp_cost": 0,
                    "intent": q_intent,
                    "sub_intent": "",
                    "target_npc": target_npc or "",
                    "is_fallback": False,
                    "quest_id": qid,
                    "sub_obj_id": sub_obj_id,
                    "stage_index": stage_idx,
                    "is_quest_action": True,
                    "is_story_quest": is_story,
                    "contract_type": trigger,
                    "approach": "companion_assist",
                    "gold_cost": 0,
                    "dc_mod": c_dc_mod,
                    "companion_name": comp_name,
                })

        # Multi-Approach Contrasting choices on active resolution stages (Stage >= 2 or single-stage action)
        if len(quest_choices) < 3 and (stage_idx >= 2 or total_stages == 1):
            try:
                from mechanics.narrative.quests.blueprints import build_stage_contrasting_approaches
                from mechanics.stealth import is_stealth_context_warranted, is_stealth_choice_locked_out
                sess_wp = db.get_session(session_id) if session_id else {"scenario": scen_key, "current_location": current_location}
                if isinstance(sess_wp, dict) and current_location:
                    sess_wp = dict(sess_wp)
                    sess_wp["current_location"] = current_location
                if _wp_opt_lead and len(unburned_opt_approaches) >= 2:
                    for ca_ap in [a for a in unburned_opt_approaches if a is not prim_opt_ap][:2]:
                        if len(quest_choices) >= 3:
                            break
                        ca_id = str(ca_ap.get("approach_id") or "").lower()
                        ca_stat = str(ca_ap.get("stat") or "PER").upper()
                        ca_gold = int(ca_ap.get("gold_cost") or 0)
                        if ca_id == "after_hours_stealth" and is_stealth_choice_locked_out(
                            sess_wp, label=str(ca_ap.get("label") or clean_stage)
                        ):
                            continue
                        if ca_id == "bribe":
                            ca_lbl = f"Offer discreet coin for: {clean_stage} ({ca_stat})"
                        elif ca_stat == "ITEM":
                            ca_lbl = f"Use gear or supplies for: {clean_stage} (ITEM)"
                        elif ca_id == "after_hours_stealth":
                            ca_lbl = f"Slip in after hours for: {clean_stage} ({ca_stat})"
                        elif target_npc and ca_stat == "CHA" and target_npc.lower() not in clean_stage.lower():
                            ca_lbl = f"Persuade {target_npc} on: {clean_stage} ({ca_stat})"
                        else:
                            ca_lbl = f"{clean_stage} — {ca_stat} tactic ({ca_stat})"
                        ca_req = 0
                        if ca_stat not in ("NONE", "FREE", "ITEM", None, ""):
                            ca_req = req if ca_stat == stat else max(2, min(8, int((char or {}).get("stats", {}).get(ca_stat, 5)) - 1))
                            if out_of_window_dc_penalty > 0:
                                ca_req = min(12, ca_req + out_of_window_dc_penalty)
                        quest_choices.append({
                            "label": ca_lbl,
                            "stat": ca_stat,
                            "requirement": ca_req,
                            "mp_cost": 0,
                            "intent": q_intent,
                            "sub_intent": "",
                            "target_npc": target_npc or "",
                            "is_fallback": False,
                            "quest_id": qid,
                            "sub_obj_id": sub_obj_id,
                            "stage_index": stage_idx,
                            "is_quest_action": True,
                            "is_story_quest": is_story,
                            "contract_type": trigger,
                            "approach": ca_id or "direct",
                            "gold_cost": ca_gold,
                            "dc_mod": out_of_window_dc_penalty,
                        })
                else:
                    st_warranted = is_stealth_context_warranted(sess_wp)
                    contrasting = build_stage_contrasting_approaches(
                        blueprint_id=bp_id,
                        stage_index=stage_idx,
                        total_stages=total_stages,
                        stage_label=stage_label,
                        target_npc=target_npc,
                        required_item=req_item,
                        reward_gold=reward_gold,
                        player_gold=player_gold,
                        is_story_quest=is_story,
                        stealth_warranted=st_warranted,
                    )
                    for ca in contrasting:
                        if len(quest_choices) >= 3:
                            break
                        ca_lbl = str(ca['label']).strip()
                        if ca.get("approach") == "stealth_guile" and is_stealth_choice_locked_out(sess_wp, label=ca_lbl):
                            continue
                        ca_stat = ca.get("stat", "AGI")
                        ca_req = 0
                        if ca_stat not in ("NONE", "FREE", None, ""):
                            ca_req = req if ca_stat == stat else max(2, min(8, int((char or {}).get("stats", {}).get(ca_stat, 5)) - 1))
                            if out_of_window_dc_penalty > 0:
                                ca_req = min(12, ca_req + out_of_window_dc_penalty)
                        quest_choices.append({
                            "label": ca_lbl,
                            "stat": ca_stat,
                            "requirement": ca_req,
                            "mp_cost": 0,
                            "intent": ca.get("intent", "general_action"),
                            "sub_intent": "",
                            "target_npc": target_npc or "",
                            "is_fallback": False,
                            "quest_id": qid,
                            "sub_obj_id": sub_obj_id,
                            "stage_index": stage_idx,
                            "is_quest_action": True,
                            "is_story_quest": is_story,
                            "contract_type": trigger,
                            "approach": ca.get("approach", "direct"),
                            "gold_cost": int(ca.get("gold_cost") or 0),
                            "dc_mod": out_of_window_dc_penalty,
                        })
            except Exception:
                pass

        if len(quest_choices) >= 3:
            break

    for qc in quest_choices:
        if isinstance(qc, dict) and qc.get("is_quest_action"):
            qc["_python_verified_quest"] = True
            qc["_server_stamped"] = True
            if int(qc.get("gold_cost") or 0) > 0 and not qc.get("gold_spent"):
                qc["gold_spent"] = int(qc["gold_cost"])
            if qc.get("approach") == "breakthrough_leverage":
                qc["breakthrough_leveraged"] = True
            if int(qc.get("wait_minutes") or 0) > 0 and not qc.get("skip_minutes"):
                qc["skip_minutes"] = int(qc["wait_minutes"])

    return _cap_v2_quest_choices(quest_choices, _v2_qids)


def _extract_word_stems(words: set[str] | list[str]) -> set[str]:
    """Returns a set of normalized root stems (>= 4 chars) for fuzzy keyword matching."""
    stems = set()
    for w in words:
        w = w.lower().strip()
        if len(w) < 4:
            continue
        stems.add(w)
        for suf in ("tions", "tion", "ings", "ing", "ments", "ment", "ness", "ities", "ity", "ed", "es", "ic", "al", "ly", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                stems.add(w[:-len(suf)])
                break
    return stems


def _strip_unverified_quest_flags(raw_choices: list) -> list:
    """Strips unverified quest tags, badges, and prefixes from choices when no quest matches the current location."""
    cleaned = []
    for c in raw_choices:
        if not isinstance(c, dict):
            cleaned.append(c)
            continue
        if c.get("_quest_dialogue_handoff") and (c.get("_python_verified_quest") or c.get("_server_stamped")):
            cleaned.append(dict(c))
            continue
        c_copy = dict(c)
        c_copy["is_quest_action"] = False
        c_copy["is_story_quest"] = False
        c_copy["is_climax_action"] = False
        c_copy["_python_verified_quest"] = False
        c_copy["quest_id"] = ""
        c_copy["sub_obj_id"] = None
        c_copy["stage_index"] = None
        c_copy["contract_type"] = ""
        lbl = str(c_copy.get("label", ""))
        lbl_clean = re.sub(r"^(?:[⭐🎯⚡🔹\s]+|\[(?:bounty|story quest|story climax|quest)\]\s*)+", "", lbl, flags=re.IGNORECASE).strip()
        if lbl_clean:
            c_copy["label"] = lbl_clean
        cleaned.append(c_copy)
    return cleaned


def _is_remote_node_revealed_and_reachable(
    session_id: int,
    curr_nid: str,
    dest_loc: str,
    allow_active_quest_node: bool = False,
) -> tuple[bool, str]:
    """Ensures a candidate remote destination is not a hidden/undiscovered node unless explicitly allowed for an active unlocked quest stage."""
    if not dest_loc:
        return False, ""
    if not session_id:
        return True, ""
    from mechanics.world.locations.pathfinding import is_node_hidden
    target_nid = str(db.resolve_node_id_from_location(session_id, dest_loc) or "")
    if not target_nid:
        return True, ""
    if curr_nid and target_nid == curr_nid:
        return False, target_nid
    node = db.get_world_node(session_id, target_nid)
    if is_node_hidden(node):
        st_raw = node.get("state_json") if isinstance(node, dict) else None
        try:
            st = json.loads(st_raw) if isinstance(st_raw, str) else (st_raw or {})
        except Exception:
            st = {}
        if not (isinstance(st, dict) and st.get("discovered") is True and not st.get("is_hidden")) and not allow_active_quest_node:
            return False, ""
    return True, target_nid


def _collect_remote_quest_candidates(
    session_id: int,
    current_location: str,
    session_row: Optional[dict],
    remote_wps: list[dict],
    story_quest: Optional[dict],
    climax_loc: Optional[str],
    climax_ready_at_loc: bool,
    dossier_cache: dict[str, Any],
    allowed_qids: Optional[set[str]] = None,
) -> list[dict[str, Any]]:
    """Builds ranked remote quest destination candidates with deadline/updated_at metadata."""
    curr_nid = str(
        (session_row or {}).get("current_node_id")
        or (db.resolve_node_id_from_location(session_id, current_location) if session_id and current_location else "")
        or ""
    )
    active_qs_by_id: dict[str, dict] = {}
    if session_id:
        try:
            for q_item in (db.get_session_quests(session_id, status="Active") or []):
                if isinstance(q_item, dict) and q_item.get("quest_id"):
                    active_qs_by_id[str(q_item["quest_id"])] = q_item
        except Exception:
            pass

    candidates: list[dict[str, Any]] = []
    for wp in remote_wps:
        wp_qid = str(wp.get("quest_id") or "")
        if allowed_qids is not None and wp_qid not in allowed_qids:
            continue
        is_story = bool(wp.get("is_story_quest") or "SQ-" in wp_qid or "story" in wp_qid.lower())
        wp_dos = dossier_cache.get(wp_qid) or (db.get_quest_dossier(session_id, wp_qid) if session_id and wp_qid else None) or {}
        if wp_qid and wp_qid not in dossier_cache:
            dossier_cache[wp_qid] = wp_dos
        wp_sub_id = wp.get("sub_obj_id")
        if wp_sub_id not in (None, 0):
            try:
                wp_sub_int = int(wp_sub_id)
                if any(
                    isinstance(ld, dict)
                    and ld.get("sub_obj_id") is not None
                    and int(ld["sub_obj_id"]) == wp_sub_int
                    and ld.get("is_discovered") is False
                    for ld in (wp_dos.get("leads_graph") or [])
                ):
                    continue
            except Exception:
                pass
        wp_cs = wp_dos.get("climax_spec") or {}
        gate_mode = str(wp_cs.get("gate_type") or wp_cs.get("gate_mode") or "").lower()
        secret_locked = ("secret" in gate_mode or "hidden" in gate_mode or "lair" in gate_mode) and not wp_cs.get("is_unlocked")
        secret_loc = str(wp_cs.get("location") or wp_cs.get("target_location") or "").strip() if secret_locked else ""
        clue_m = wp.get("_clue_match_info") or {}
        if clue_m.get("is_clue_stage") or str(wp.get("completion_trigger") or "") == "key_clue":
            open_srcs = [
                s for s in (clue_m.get("open_sources") or [])
                if isinstance(s, dict)
                and not s.get("bonus")
                and s.get("revealed") is not False
                and not s.get("is_hidden")
                and str(s.get("location") or "").strip()
            ]
            if not open_srcs:
                continue
            eff_raw = str(wp.get("_eff_loc") or wp.get("target_location") or "").strip()
            dest_loc = (
                eff_raw
                if (eff_raw and any(check_location_matches_waypoint(eff_raw, str(s["location"]), session_id=session_id) for s in open_srcs))
                else str(open_srcs[0]["location"]).strip()
            )
        else:
            dest_loc = str(wp.get("_eff_loc") or wp.get("target_location") or wp.get("static_target_location") or "").strip()
        if not dest_loc or dest_loc.lower() in ("local area", "area") or "hidden lair" in dest_loc.lower():
            continue
        is_secret_climax_wp = bool(
            secret_locked and (wp.get("is_climax_stage") or (secret_loc and check_location_matches_waypoint(dest_loc, secret_loc, session_id=session_id)))
        )
        if is_secret_climax_wp:
            continue
        if check_location_matches_waypoint(current_location, dest_loc, session_id=session_id):
            continue
        ok, tgt_nid = _is_remote_node_revealed_and_reachable(
            session_id,
            curr_nid,
            dest_loc,
            allow_active_quest_node=bool(wp.get("sub_obj_id") in (None, 0) and not is_secret_climax_wp),
        )
        if not ok:
            continue
        final_nid = tgt_nid or str(wp.get("target_node_id") or "")
        q_row = active_qs_by_id.get(wp_qid) or {}
        raw_dd = q_row.get("deadline_day")
        raw_dm = q_row.get("deadline_minute")
        dd_sort = int(raw_dd) if raw_dd is not None else 999999
        dm_sort = int(raw_dm) if raw_dm is not None else 999999
        upd_sort = -float(q_row.get("updated_at") or 0.0)
        candidates.append({
            "bucket": 0 if is_story else 2,
            "stage_idx": int(wp.get("stage_index") or 1),
            "qid": wp_qid,
            "sub_obj_id": wp.get("sub_obj_id"),
            "is_story": is_story,
            "dest_loc": dest_loc,
            "target_nid": final_nid,
            "deadline_sort": (dd_sort, dm_sort, upd_sort),
        })

    if story_quest and climax_loc and not climax_ready_at_loc:
        sq_qid = str(story_quest.get("quest_id") or "")
        if allowed_qids is None or sq_qid in allowed_qids:
            sq_dos = story_quest.get("dossier") or dossier_cache.get(sq_qid) or (db.get_quest_dossier(session_id, sq_qid) if session_id and sq_qid else None) or {}
            sq_cs = sq_dos.get("climax_spec") or {}
            climax_clean = str(climax_loc or "").strip()
            gate_mode = str(sq_cs.get("gate_type") or sq_cs.get("gate_mode") or "").lower()
            is_revealed_climax = bool(sq_cs.get("is_unlocked")) and not bool(sq_cs.get("is_hidden"))
            if (
                is_revealed_climax
                and climax_clean
                and climax_clean.lower() not in ("local area", "area")
                and "hidden lair" not in climax_clean.lower()
                and not ("secret" in gate_mode and not sq_cs.get("is_unlocked"))
                and not check_location_matches_waypoint(current_location, climax_clean, session_id=session_id)
            ):
                ok, tgt_nid = _is_remote_node_revealed_and_reachable(
                    session_id,
                    curr_nid,
                    climax_clean,
                    allow_active_quest_node=True,
                )
                if ok:
                    main_st = sq_cs.get("main_stages") or []
                    candidates.append({
                        "bucket": 1,
                        "stage_idx": max(1, len(main_st) + 1),
                        "qid": sq_qid,
                        "sub_obj_id": None,
                        "is_story": True,
                        "dest_loc": climax_clean,
                        "target_nid": tgt_nid or str(sq_cs.get("node_id") or ""),
                        "deadline_sort": (999999, 999999, 0.0),
                    })
    return candidates


def _upgrade_or_insert_remote_travel_candidate(
    cand: dict[str, Any],
    result_choices: list[dict],
    session_id: int,
    session_row: Optional[dict],
    eff_scen: str,
    intimate_excl_words: tuple[str, ...],
    insert_offset: int = 0,
) -> int:
    """Upgrades a matching LLM movement choice in-place or inserts a localized quest-travel choice; returns next offset."""
    from localization import format_quest_travel_label
    from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory, is_conversational_exit
    from mechanics.narrative.quests.quest_engines import normalize_quest_locale
    from mechanics.intimacy.intimate_excitement import is_intimate_action_label
    from mechanics.world.locations.hierarchy import format_clean_location_badge
    from mechanics.world.locations.movement import extract_movement_destination, is_movement_action

    dest_loc = cand["dest_loc"]
    wp_nid = cand["target_nid"]
    stage_idx = cand["stage_idx"]
    qid = cand["qid"]
    sub_obj_id = cand["sub_obj_id"]
    is_story = cand["is_story"]

    dest_parts = [p.strip().lower() for p in dest_loc.replace("->", "➔").split("➔") if p.strip()]
    dest_leaf = dest_parts[-1] if dest_parts else dest_loc.lower()
    if dest_leaf in ("main area", "area", "") and len(dest_parts) >= 2:
        dest_leaf = dest_parts[-2]

    for c in result_choices:
        if not isinstance(c, dict) or c.get("is_quest_action"):
            continue
        lbl_raw = str(c.get("label") or "")
        lbl_low = lbl_raw.lower()
        if is_intimate_action_label(lbl_low) or any(iw in lbl_low for iw in intimate_excl_words) or is_conversational_exit(lbl_low):
            continue
        if lbl_low.lstrip().startswith(("leave ", "exit ", "depart ")):
            continue
        c_int = str(c.get("intent") or "").strip().lower()
        is_mv = (
            c_int in ("movement", "travel", "fast_travel", "move")
            or is_movement_action(lbl_raw)
            or classify_action_intent(lbl_low).category == IntentCategory.MOVEMENT
        )
        if not is_mv:
            continue
        c_tgt = str(c.get("target_location") or "").strip()
        c_nid = str(c.get("target_node_id") or "").strip()
        ext_dest = extract_movement_destination(lbl_raw, session_id, scen_key=eff_scen) if session_id else None
        ext_loc = f"{ext_dest[0]} ➔ {ext_dest[1]}" if ext_dest else ""
        if (
            (wp_nid and c_nid and wp_nid == c_nid)
            or (c_tgt and check_location_matches_waypoint(c_tgt, dest_loc, session_id=session_id))
            or (ext_loc and check_location_matches_waypoint(ext_loc, dest_loc, session_id=session_id))
            or (len(dest_leaf) >= 4 and dest_leaf in lbl_low)
        ):
            node_id = wp_nid or c_nid or (str(db.resolve_node_id_from_location(session_id, dest_loc) or "") if session_id else "")
            c.update({
                "is_quest_action": True,
                "is_story_quest": is_story,
                "is_climax_action": False,
                "_python_verified_quest": True,
                "_server_stamped": True,
                "quest_id": qid,
                "sub_obj_id": sub_obj_id,
                "stage_index": stage_idx,
                "contract_type": "travel",
                "approach": "travel",
                "intent": "movement",
                "stat": "FREE",
                "requirement": 0,
                "mp_cost": 0,
                "target_location": dest_loc,
                "target_node_id": node_id,
            })
            c_idx = result_choices.index(c)
            result_choices.pop(c_idx)
            ins_idx = 0
            while ins_idx < len(result_choices) and isinstance(result_choices[ins_idx], dict) and result_choices[ins_idx].get("_priority_slot"):
                ins_idx += 1
            ins_pos = min(len(result_choices), ins_idx + insert_offset)
            result_choices.insert(ins_pos, c)
            return insert_offset + 1

    node_id = wp_nid or (str(db.resolve_node_id_from_location(session_id, dest_loc) or "") if session_id else "")
    eff_lang = normalize_quest_locale((session_row or {}).get("narration_language") or (session_row or {}).get("language") or "en")
    dest_disp = format_clean_location_badge(dest_loc, include_zone=True) or dest_loc
    lbl = format_quest_travel_label(dest_disp, eff_lang)
    ins_idx = 0
    while ins_idx < len(result_choices) and isinstance(result_choices[ins_idx], dict) and result_choices[ins_idx].get("_priority_slot"):
        ins_idx += 1
    ins_pos = min(len(result_choices), ins_idx + insert_offset)
    result_choices.insert(ins_pos, {
        "label": lbl,
        "stat": "FREE",
        "requirement": 0,
        "mp_cost": 0,
        "intent": "movement",
        "sub_intent": "",
        "target_npc": "",
        "is_fallback": False,
        "quest_id": qid,
        "sub_obj_id": sub_obj_id,
        "stage_index": stage_idx,
        "is_quest_action": True,
        "is_story_quest": is_story,
        "is_climax_action": False,
        "contract_type": "travel",
        "approach": "travel",
        "target_location": dest_loc,
        "target_node_id": node_id,
        "gold_cost": 0,
        "_priority_slot": False,
        "_python_verified_quest": True,
        "_server_stamped": True,
    })
    return insert_offset + 1


def _inject_or_upgrade_remote_quest_travel(
    result_choices: list[dict],
    session_id: int,
    current_location: str,
    session_row: Optional[dict],
    remote_wps: list[dict],
    story_quest: Optional[dict],
    climax_loc: Optional[str],
    climax_ready_at_loc: bool,
    dossier_cache: dict[str, Any],
    intimate_excl_words: tuple[str, ...],
) -> None:
    """Emits up to 2 remote [QUEST] travel choices in open exploration (1 Story + 1 tightest-deadline Bounty/Loyalty)."""
    has_non_premature_sq = any(
        isinstance(c, dict)
        and c.get("is_quest_action")
        and c.get("is_story_quest")
        and not c.get("is_premature_climax")
        for c in result_choices
    )

    has_non_story_q = any(
        isinstance(c, dict)
        and c.get("is_quest_action")
        and not c.get("is_story_quest")
        for c in result_choices
    )
    need_story_slot = not has_non_premature_sq
    need_bounty_slot = not has_non_story_q
    if not need_story_slot and not need_bounty_slot:
        return

    candidates = _collect_remote_quest_candidates(
        session_id=session_id,
        current_location=current_location,
        session_row=session_row,
        remote_wps=remote_wps,
        story_quest=story_quest,
        climax_loc=climax_loc,
        climax_ready_at_loc=climax_ready_at_loc,
        dossier_cache=dossier_cache,
    )
    if not candidates:
        return

    story_cands = sorted([c for c in candidates if c["is_story"]], key=lambda item: (item["bucket"], item["stage_idx"]))
    bounty_cands = sorted(
        [c for c in candidates if not c["is_story"]],
        key=lambda item: (*item["deadline_sort"], item["stage_idx"]),
    )

    selected: list[dict[str, Any]] = []
    chosen_story = story_cands[0] if (need_story_slot and story_cands) else None
    if chosen_story is not None:
        selected.append(chosen_story)

    if need_bounty_slot and bounty_cands:
        for b_cand in bounty_cands:
            if chosen_story is not None:
                same_nid = bool(b_cand["target_nid"] and chosen_story["target_nid"] and b_cand["target_nid"] == chosen_story["target_nid"])
                same_loc = check_location_matches_waypoint(b_cand["dest_loc"], chosen_story["dest_loc"], session_id=session_id)
                if same_nid or same_loc:
                    continue
            selected.append(b_cand)
            break

    eff_scen = str((session_row or {}).get("scenario") or "fantasy")
    offset = 0
    for cand in selected:
        offset = _upgrade_or_insert_remote_travel_candidate(
            cand=cand,
            result_choices=result_choices,
            session_id=session_id,
            session_row=session_row,
            eff_scen=eff_scen,
            intimate_excl_words=intimate_excl_words,
            insert_offset=offset,
        )


def _inject_dialogue_handoff_choice(
    result_choices: list[dict],
    session_id: int,
    current_location: str,
    session_row: Optional[dict],
    remote_wps: list[dict],
    story_quest: Optional[dict],
    climax_loc: Optional[str],
    climax_ready_at_loc: bool,
    dossier_cache: dict[str, Any],
    adv_qids: list[str],
    active_dps: list[str],
) -> None:
    """Injects 1 diegetic 5-locale dialogue-handoff choice when a quest beat just advanced in active dialogue."""
    if not adv_qids or not active_dps:
        return
    from localization import format_quest_dialogue_handoff_label
    from mechanics.narrative.quests.quest_engines import normalize_quest_locale
    from mechanics.world.locations.hierarchy import format_clean_location_badge

    candidates = _collect_remote_quest_candidates(
        session_id=session_id,
        current_location=current_location,
        session_row=session_row,
        remote_wps=remote_wps,
        story_quest=story_quest,
        climax_loc=climax_loc,
        climax_ready_at_loc=climax_ready_at_loc,
        dossier_cache=dossier_cache,
        allowed_qids=set(adv_qids),
    )
    if not candidates:
        return
    candidates.sort(key=lambda item: (0 if item["is_story"] else 1, item["bucket"], item["stage_idx"]))
    cand = candidates[0]
    if any(
        isinstance(c, dict)
        and c.get("_quest_dialogue_handoff")
        and str(c.get("quest_id") or "") == cand["qid"]
        for c in result_choices
    ):
        return

    node_id = cand["target_nid"] or (str(db.resolve_node_id_from_location(session_id, cand["dest_loc"]) or "") if session_id else "")
    eff_lang = normalize_quest_locale((session_row or {}).get("narration_language") or (session_row or {}).get("language") or "en")
    dest_disp = format_clean_location_badge(cand["dest_loc"], include_zone=True) or cand["dest_loc"]
    lbl = format_quest_dialogue_handoff_label(active_dps[0], dest_disp, eff_lang)
    result_choices.insert(0, {
        "label": lbl,
        "stat": "FREE",
        "requirement": 0,
        "mp_cost": 0,
        "intent": "movement",
        "sub_intent": "",
        "target_npc": active_dps[0],
        "ends_dialogue": True,
        "is_fallback": False,
        "quest_id": cand["qid"],
        "sub_obj_id": cand["sub_obj_id"],
        "stage_index": cand["stage_idx"],
        "is_quest_action": True,
        "is_story_quest": cand["is_story"],
        "is_climax_action": False,
        "contract_type": "travel",
        "approach": "travel",
        "target_location": cand["dest_loc"],
        "target_node_id": node_id,
        "gold_cost": 0,
        "_priority_slot": False,
        "_quest_dialogue_handoff": True,
        "_python_verified_quest": True,
        "_server_stamped": True,
    })


def tag_and_enrich_quest_choices(
    choices: list[dict],
    session_id: int,
    current_location: str,
    scen_key: str = "fantasy",
    char: dict = None,
    dialogue_partner: Any = ...,
    current_npcs: list = None,
    allow_fallback: bool = True,
    just_advanced_quest_ids: Optional[list[str]] = None,
) -> list[dict]:
    """
    Seamlessly inspects LLM-generated choices against active quest waypoints at the current location.
    1. Identifies if any LLM choice aligns with the active quest/waypoint (contextually or by keywords).
    2. Dynamically tags the best matching choice with ⭐ [Story Quest] / 🎯 [Bounty] and metadata.
    3. If no LLM choice matches the active quest at a required location, provides a fallback quest choice.
    4. Deduplicates redundant choices so the menu remains natural, distinct, and responsive.
    """
    if not choices:
        choices = []

    from mechanics.intimacy.intimate_excitement import is_intimate_action_label
    intimate_excl_words = (
        "climax", "orgasm", "rhythm", "thrust", "tongue", "fingers",
        "aftercare", "aftershocks", "tremors", "arousal", "pleasure", "lick",
        "fuck", "fucking", "fucked", "pussy", "cock", "clit", "straddle",
    )

    session_row = db.get_session_meta(session_id) if session_id else None

    is_restrained = False
    if session_id:
        try:
            from mechanics.characters.physical_state import (
                is_erotic_intimate_contact,
                check_venue_indecency_exposure,
                find_player_actor_key,
                is_actor_restrained,
            )
            phys_st = db.get_session_physical_state(session_id)
            if phys_st:
                ic_str = str(phys_st.get("intimate_contact", "") or "")
                actors_map = phys_st.get("actors") or {}
                p_key = find_player_actor_key(actors_map, party=[char] if char else None, session_id=session_id)
                player_actor = actors_map.get(p_key) if p_key else (actors_map.get("player") or actors_map.get("Player") or {})
                player_cloth = player_actor.get("clothing") or {}

                # Invariant 12: Restraint check & Travel inhibition
                if is_actor_restrained(player_actor):
                    is_restrained = True
                    from mechanics.world.locations.movement import is_movement_action
                    choices = [c for c in choices if not (isinstance(c, dict) and is_movement_action(c.get("label") or c.get("action") or ""))]
                    break_free_choice = {
                        "label": "⛓️ [Struggle] Attempt to slip out or break your restraints",
                        "action": "struggle to break free",
                        "intent": "break_free",
                        "is_emergency": True,
                        "is_quest_action": False,
                        "is_story_quest": False,
                    }
                    if not any("break" in str(c.get("label", "")).lower() or "struggle" in str(c.get("label", "")).lower() for c in choices if isinstance(c, dict)):
                        choices.insert(0, break_free_choice)

                    has_companions = bool(
                        current_npcs
                        or (session_row and (session_row.get("party_npcs") or session_row.get("party_npcs_json") or session_row.get("temporary_companions")))
                    )
                    if has_companions:
                        companion_cut_choice = {
                            "label": "🗣️ [Ask for Help] Signal your companion to cut and untie your bonds",
                            "action": "ask companion to cut bonds",
                            "intent": "companion_free",
                            "is_emergency": True,
                            "is_quest_action": False,
                            "is_story_quest": False,
                        }
                        if not any("companion" in str(c.get("label", "")).lower() and "cut" in str(c.get("label", "")).lower() for c in choices if isinstance(c, dict)):
                            choices.insert(1, companion_cut_choice)

                # Invariant 4: Check public venue indecency exposure
                p_gender = str(char.get("gender") or "female") if char else "female"
                exposure = check_venue_indecency_exposure(player_cloth, current_location, gender=p_gender)
                if exposure.get("requires_reaction"):
                    cover_choice = {
                        "label": "🛡️ [Cover Up] Quickly pull your garments together to hide your exposure",
                        "action": "cover_up",
                        "intent": "cover_up",
                        "is_emergency": True,
                        "is_quest_action": False,
                        "is_story_quest": False,
                    }
                    if not any("cover up" in str(c.get("label", "")).lower() for c in choices if isinstance(c, dict)):
                        choices.insert(0, cover_choice)

                # Invariant 2: Contextual Aftercare & Redressing (ignore natural 'none' on unworn outerwear / male under_top)
                is_aftercare = "aftercare" in ic_str.lower()
                is_erotic = is_erotic_intimate_contact(ic_str)
                if is_aftercare or is_erotic:
                    from mechanics.characters.physical_state import (
                        STATE_DISHEVELED,
                        STATE_DISPLACED,
                        STATE_REMOVED,
                        normalize_garment_state,
                    )
                    slot_states = [
                        normalize_garment_state(str(v or ""))
                        for v in player_cloth.values()
                        if v is not None and str(v).strip()
                    ]
                    has_removed_or_displaced = any(
                        st in (STATE_REMOVED, STATE_DISPLACED) for st in slot_states
                    )
                    has_disheveled_only = (not has_removed_or_displaced) and any(
                        st == STATE_DISHEVELED for st in slot_states
                    )
                    if has_removed_or_displaced:
                        get_dressed_choice = {
                            "label": "👔 [Get Dressed] Gather your clothes and redress yourself",
                            "action": "get dressed",
                            "intent": "redress",
                            "sub_intent": "redress",
                            "is_emergency": False,
                            "is_quest_action": False,
                            "is_story_quest": False,
                        }
                        if not any("get dressed" in str(c.get("label", "")).lower() or "redress" in str(c.get("label", "")).lower() for c in choices if isinstance(c, dict)):
                            choices.append(get_dressed_choice)
                    elif has_disheveled_only:
                        straighten_choice = {
                            "label": "👔 [Straighten Clothes] Straighten your clothes",
                            "action": "straighten your clothes",
                            "intent": "redress",
                            "sub_intent": "redress",
                            "is_emergency": False,
                            "is_quest_action": False,
                            "is_story_quest": False,
                        }
                        if not any("straighten" in str(c.get("label", "")).lower() or "redress" in str(c.get("label", "")).lower() for c in choices if isinstance(c, dict)):
                            choices.append(straighten_choice)

                    for c in choices:
                        if isinstance(c, dict):
                            c["is_quest_action"] = False
                            c["is_story_quest"] = False
                            c["is_climax_action"] = False
                            c["quest_id"] = ""
                            c["sub_obj_id"] = None
                            c["stage_index"] = None
                            c["contract_type"] = ""
                    return choices
        except Exception:
            pass

    active_wps = db.get_all_session_active_waypoints(session_id)
    story_quest, climax_loc = get_story_quest_climax_location(session_id)
    climax_ready_at_loc = bool(story_quest and climax_loc and check_location_matches_waypoint(current_location, climax_loc, session_id=session_id))
    rush_story_quest, rush_climax_loc = (
        (story_quest, climax_loc)
        if climax_ready_at_loc
        else get_story_quest_climax_location(session_id, allow_premature=True)
    )
    _rush_sq_dos = None
    _rush_sq_is_v2 = False
    if rush_story_quest and rush_story_quest.get("quest_id"):
        _rush_sq_dos = rush_story_quest.get("dossier") or db.get_quest_dossier(session_id, str(rush_story_quest["quest_id"]))
        _rush_sq_is_v2 = _is_v2_dossier(_rush_sq_dos)
    if (
        _rush_sq_is_v2
        and not climax_ready_at_loc
        and rush_climax_loc
        and check_location_matches_waypoint(current_location, rush_climax_loc, session_id=session_id)
        and _is_v2_climax_ready_for_promotion(session_id, _rush_sq_dos)
    ):
        story_quest, climax_loc = rush_story_quest, rush_climax_loc
        climax_ready_at_loc = True
    premature_rush_at_loc = bool(
        not _rush_sq_is_v2
        and not climax_ready_at_loc
        and rush_story_quest
        and rush_climax_loc
        and check_location_matches_waypoint(current_location, rush_climax_loc, session_id=session_id)
    )

    # Detect if characters are in active 1-on-1 or group dialogue
    from mechanics.world.venues.mobility import get_session_dialogue_partners
    if dialogue_partner is not ...:
        if isinstance(dialogue_partner, list):
            active_dps = [str(p).strip() for p in dialogue_partner if str(p).strip()]
        elif isinstance(dialogue_partner, str) and dialogue_partner.strip():
            active_dps = [dialogue_partner.strip()]
        else:
            active_dps = []
    else:
        active_dps = get_session_dialogue_partners(session_row)
    in_active_dialogue = bool(active_dps)
    dp_name = active_dps[0].lower() if in_active_dialogue else ""

    # Check if there are active rendezvous commitments at this location
    appts_at_loc = []
    try:
        from mechanics.system.commitments_engine import get_active_commitments
        appts = get_active_commitments(session_id, commitment_type="rendezvous", limit=20)
        for appt in appts:
            appt_loc = appt.get("target_location") or appt.get("rendezvous_location") or ""
            if appt_loc and check_location_matches_waypoint(current_location, appt_loc, session_id=session_id):
                appts_at_loc.append(appt)
    except Exception:
        pass

    from mechanics.combat import is_in_combat as _wp_is_in_combat
    _in_combat_now = bool(isinstance(session_row, dict) and _wp_is_in_combat(session_row))

    if not active_wps and not (story_quest and climax_loc) and not premature_rush_at_loc and not appts_at_loc:
        return _strip_unverified_quest_flags(choices)

    # Find active waypoints matching current location or NPC presence
    from .matching import (
        resolve_effective_waypoint_location,
        is_waypoint_npc_present_in_scene,
        resolve_waypoint_target_npc,
        can_waypoint_match_via_npc_presence,
        get_matching_clue_sources_for_location,
    )
    matching_wps = []
    remote_wps = []
    _dossier_cache: dict[str, Any] = {}
    _sess_time = db.get_session_time(session_id) if session_id else None
    for wp in active_wps:
        eff_loc = resolve_effective_waypoint_location(session_id, wp, session=session_row, session_time=_sess_time) if session_id else wp.get("target_location", "")
        t_npc = resolve_waypoint_target_npc(session_id, wp) or wp.get("target_npc", "")
        can_npc_match = can_waypoint_match_via_npc_presence(t_npc, wp.get("stage_key", ""), current_location, wp)
        wp_qid = str(wp.get("quest_id") or "")
        if wp_qid and wp_qid not in _dossier_cache:
            _dossier_cache[wp_qid] = db.get_quest_dossier(session_id, wp_qid) if session_id else None
        clue_m = get_matching_clue_sources_for_location(
            session_id,
            wp_qid,
            wp.get("sub_obj_id"),
            current_location,
            waypoint=wp,
            include_bonus=True,
            dossier=_dossier_cache.get(wp_qid),
        )
        if clue_m.get("is_clue_stage") or str(wp.get("completion_trigger") or "") == "key_clue":
            wp_matches_loc = bool(clue_m.get("matching_open_sources") or clue_m.get("matching_bonus_sources"))
        else:
            wp_matches_loc = bool(
                (eff_loc and check_location_matches_waypoint(current_location, eff_loc, session_id=session_id))
                or (bool(t_npc) and can_npc_match and is_waypoint_npc_present_in_scene(session_id, t_npc))
            )
        wp_tag_copy = dict(wp)
        wp_tag_copy["_clue_match_info"] = clue_m
        wp_tag_copy["_eff_loc"] = eff_loc
        if wp_matches_loc:
            matching_wps.append(wp_tag_copy)
        else:
            remote_wps.append(wp_tag_copy)

    raw_adv_qids = (
        just_advanced_quest_ids
        if just_advanced_quest_ids is not None
        else (
            (session_row or {}).get("_just_advanced_quest_ids")
            or (((session_row or {}).get("extra") or {}).get("_just_advanced_quest_ids") if isinstance((session_row or {}).get("extra"), dict) else None)
            or []
        )
    )
    adv_qids = [str(q).strip() for q in (raw_adv_qids or []) if str(q).strip()]

    can_inject_remote = bool(
        allow_fallback
        and not in_active_dialogue
        and not is_restrained
        and not _in_combat_now
        and (remote_wps or (story_quest and climax_loc and not climax_ready_at_loc))
    )
    can_inject_dialogue_handoff = bool(
        allow_fallback
        and in_active_dialogue
        and not is_restrained
        and not _in_combat_now
        and adv_qids
        and (remote_wps or (story_quest and climax_loc and not climax_ready_at_loc))
    )
    if not matching_wps and not climax_ready_at_loc and not premature_rush_at_loc and not appts_at_loc and not can_inject_remote and not can_inject_dialogue_handoff:
        return _strip_unverified_quest_flags(choices)

    result_choices = []
    seen_labels = set()
    for c in choices:
        if not isinstance(c, dict):
            continue
        c_label = str(c.get("label", "")).strip()
        c_label_clean = re.sub(r"^[⭐🎯⚡🔹\s\[\]]+", "", c_label).lower().strip()
        if not c_label_clean or c_label_clean in seen_labels:
            continue
        seen_labels.add(c_label_clean)
        c_copy = dict(c)
        if is_intimate_action_label(c_label_clean) or any(iw in c_label_clean for iw in intimate_excl_words):
            c_copy["is_quest_action"] = False
            c_copy["is_story_quest"] = False
            c_copy["is_climax_action"] = False
            c_copy["quest_id"] = ""
            c_copy["sub_obj_id"] = None
            c_copy["stage_index"] = None
            c_copy["contract_type"] = ""
        result_choices.append(c_copy)

    # 1. Check for Climax Ready Story Quest at current location
    if climax_ready_at_loc:
        sq_id = story_quest.get("quest_id", "")
        sq_title = story_quest.get("title", "Story Quest")
        
        already_tagged_climax = any(
            c.get("is_climax_action") or (c.get("is_quest_action") and c.get("quest_id") == sq_id)
            for c in result_choices
        )
        if not already_tagged_climax:
            climax_keywords = {
                "assert", "confront", "resolve", "implement", "plan", "order", "expose",
                "execute", "authority", "evidence", "sabotage", "lead", "demand", "challenge",
                "propose", "reorganization", "mandate", "showdown", "truth",
                "discuss", "negotiate", "convince", "persuade", "reassure", "address", "steps",
                "take charge", "rally", "unite", "reorganize", "stabilize", "settle", "present",
                "explain", "prove", "delegate", "action", "initiative", "next steps", "coordinate"
            }
            for w in re.findall(r"\w{3,}", sq_title.lower()):
                if w not in ("the", "and", "for", "with", "from", "that", "this"):
                    climax_keywords.add(w)
            for so in (story_quest.get("sub_objectives") or []):
                for w in re.findall(r"\w{3,}", (so.get("text", "") if isinstance(so, dict) else "").lower()):
                    if w not in ("the", "and", "for", "with", "from", "that", "this"):
                        climax_keywords.add(w)

            best_climax_choice = None
            best_climax_score = 0

            for c in result_choices:
                if c.get("is_quest_action"):
                    continue
                lbl = str(c.get("label", "")).lower()
                if is_intimate_action_label(lbl) or any(iw in lbl for iw in intimate_excl_words):
                    continue
                # Don't tag purely passive exits as the climax
                from mechanics.narrative.scene.intent import is_conversational_exit
                if c.get("stat") == "NONE" and c.get("requirement", 0) == 0 and (is_conversational_exit(lbl) or "look around" in lbl):
                    continue
                score = sum(1 for kw in climax_keywords if kw in lbl)
                if score > 0 and c.get("stat") not in ("NONE", None) and c.get("requirement", 0) > 0:
                    score += 1
                if score > best_climax_score:
                    best_climax_score = score
                    best_climax_choice = c

            if best_climax_choice and best_climax_score >= 1:
                best_climax_choice["is_quest_action"] = True
                best_climax_choice["is_climax_action"] = True
                best_climax_choice["is_story_quest"] = True
                best_climax_choice["_python_verified_quest"] = True
                best_climax_choice["quest_id"] = sq_id
                best_climax_choice["sub_obj_id"] = None
                best_climax_choice["stage_index"] = 99
                best_climax_choice["contract_type"] = "climax"
                # Upgrade stat to a meaningful check if it was NONE/0
                if best_climax_choice.get("stat") in ("NONE", None, "FREE") or best_climax_choice.get("requirement", 0) == 0:
                    c_stat = "CHA" if "high_school" in scen_key or "modern" in scen_key else "INT"
                    best_climax_choice["stat"] = c_stat
                    req = 6
                    if char and isinstance(char.get("stats"), dict):
                        req = max(4, min(10, int(char["stats"].get(c_stat, 5))))
                    best_climax_choice["requirement"] = req

                raw_label = str(best_climax_choice.get("label", ""))
                clean_lbl = re.sub(
                    r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[(?:Main|Side|Optional[^\]\r\n]*|Story Quest(?:\s*\|[^\]\r\n]+)?|Bounty(?:\s*\|[^\]\r\n]+)?|Story Climax(?:\s*-\s*Premature Showdown)?|Quest|[^\]]+)\]\s*)+",
                    "",
                    raw_label,
                    flags=re.IGNORECASE,
                ).strip()
                if clean_lbl:
                    best_climax_choice["label"] = clean_lbl
            else:
                if not in_active_dialogue and allow_fallback:
                    fallback_choices = generate_quest_action_choices(session_id, current_location, scen_key=scen_key, char=char)
                    if fallback_choices:
                        result_choices.insert(0, fallback_choices[0])

        for c in result_choices:
            if c.get("is_climax_action") or str(c.get("contract_type", "")).lower() == "climax":
                c["is_story_quest"] = True
                c["is_quest_action"] = True
                c["_python_verified_quest"] = True
                c["_server_stamped"] = True
                if _rush_sq_is_v2:
                    c["is_premature_climax"] = False
                    c["rush_climax"] = False
                raw_label = str(c.get("label", ""))
                clean_lbl = re.sub(
                    r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[(?:Main|Side|Optional[^\]\r\n]*|Story Quest(?:\s*\|[^\]\r\n]+)?|Bounty(?:\s*\|[^\]\r\n]+)?|Story Climax(?:\s*-\s*Premature Showdown)?|Quest|[^\]]+)\]\s*)+",
                    "",
                    raw_label,
                    flags=re.IGNORECASE,
                ).strip()
                if clean_lbl:
                    c["label"] = _strip_v2_choice_meta_chips(clean_lbl) if _rush_sq_is_v2 else clean_lbl
    elif premature_rush_at_loc and rush_story_quest:
        rush_sq_id = str(rush_story_quest.get("quest_id") or "")
        for c in result_choices:
            if (
                c.get("rush_climax")
                and c.get("is_climax_action")
                and str(c.get("quest_id") or "") == rush_sq_id
                and (c.get("_server_stamped") or c.get("_python_verified_quest"))
            ):
                c["is_story_quest"] = True
                c["is_quest_action"] = True
                c["_python_verified_quest"] = True
                c["_server_stamped"] = True
                c["rush_climax"] = True
                c["is_premature_climax"] = True
            elif c.get("rush_climax") or c.get("is_climax_action"):
                c["_python_verified_quest"] = False
    else:
        for c in result_choices:
            if c.get("rush_climax") or c.get("is_climax_action"):
                c["_python_verified_quest"] = False

    scene_npcs = current_npcs if current_npcs is not None else (session_row.get("current_npcs", []) if session_row else [])
    present_names = {str((n.get("name") or n.get("npc_name")) if isinstance(n, dict) else n).strip().lower() for n in (scene_npcs or []) if n}

    # For each matching waypoint, find the best matching choice
    for wp in matching_wps:
        qid = wp.get("quest_id", "")
        sub_obj_id = wp.get("sub_obj_id")
        stage_idx = wp.get("stage_index", 1)
        trigger = wp.get("completion_trigger", "skill_check")
        stage_label = str(wp.get("stage_label", "")).strip()
        target_npc = str(resolve_waypoint_target_npc(session_id, wp) or wp.get("target_npc", "")).strip().lower()
        is_story = bool(wp.get("is_story_quest") or "SQ-" in str(qid) or "story" in str(qid).lower())
        prefix = "Story Quest" if is_story else "Bounty"
        icon = "⭐" if is_story else "🎯"

        from mechanics.narrative.quests.blueprints import classify_choice_approach, calculate_quest_buyout_cost

        # Collect already tagged approaches for this quest
        tagged_approaches = set()
        for c in result_choices:
            if c.get("is_quest_action") and c.get("quest_id") == qid and c.get("_python_verified_quest"):
                c["is_story_quest"] = is_story
                raw_label = str(c.get("label", ""))
                clean_lbl = re.sub(
                    r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[(?:Main|Side|Optional[^\]\r\n]*|Story Quest(?:\s*\|[^\]\r\n]+)?|Bounty(?:\s*\|[^\]\r\n]+)?|Story Climax(?:\s*-\s*Premature Showdown)?|Quest)\]\s*)+",
                    "",
                    raw_label,
                    flags=re.IGNORECASE,
                ).strip()
                if clean_lbl:
                    c["label"] = clean_lbl
                app = c.get("approach") or classify_choice_approach(raw_label)
                c["approach"] = app
                tagged_approaches.add(app)

        if len(tagged_approaches) >= 3:
            continue

        npc_tokens = set()
        if target_npc:
            for w in target_npc.lower().split():
                if len(w) >= 3:
                    npc_tokens.add(w)
                    if w.startswith("arch") and len(w) >= 7:
                        npc_tokens.add(w[4:])

        # Check dialogue partner and room presence compatibility
        is_dp_match = True
        if in_active_dialogue:
            if not target_npc:
                is_dp_match = False
            elif dp_name and not (target_npc in dp_name or dp_name in target_npc or any(tok in dp_name for tok in npc_tokens)):
                is_dp_match = False

        if target_npc:
            is_npc_present = any(
                target_npc in pn or any(tok in pn for tok in npc_tokens)
                for pn in present_names
            ) if present_names else False
        else:
            is_npc_present = True

        # Extract sub_obj_text from sub_objectives_json if not directly present on wp
        sub_obj_text = str(wp.get("sub_obj_text") or "").strip()
        if not sub_obj_text and wp.get("sub_objectives_json"):
            try:
                raw_subs = wp["sub_objectives_json"]
                subs_list = json.loads(raw_subs) if isinstance(raw_subs, str) else raw_subs
                if isinstance(subs_list, list):
                    for so in subs_list:
                        if isinstance(so, dict) and str(so.get("id")) == str(sub_obj_id):
                            sub_obj_text = str(so.get("text", "")).strip()
                            break
            except Exception:
                pass

        # Keywords for scoring
        conversational_verbs = {"discuss", "talk", "ask", "chat", "speak", "greet", "inquire", "explain", "introduce"}
        generic_quest_words = {
            "with", "that", "this", "from", "into", "your", "their", "have", "about", "meet",
            "main", "quest", "story", "bounty", "find", "work", "then", "finally", "around",
            "where", "when", "what", "before", "after", "reach", "travel", "return", "collect"
        }
        ignore_words = generic_quest_words | npc_tokens | conversational_verbs

        stage_words = {
            w for w in re.findall(r"\w{4,}", stage_label.lower())
            if w not in ignore_words
        }
        sub_words = {
            w for w in re.findall(r"\w{4,}", sub_obj_text.lower())
            if w not in ignore_words
        }
        title_words = {
            w for w in re.findall(r"\w{4,}", str(wp.get("quest_title", "")).lower())
            if w not in ignore_words
        }

        b_contract = wp.get("beat_contract") or {}
        if not b_contract and session_id and qid:
            try:
                _dos_tmp = db.get_quest_dossier(session_id, qid)
                if _dos_tmp:
                    for _ms in ((_dos_tmp.get("climax_spec") or {}).get("main_stages") or []):
                        if int(_ms.get("stage_index") or 0) == stage_idx and _ms.get("beat_contract"):
                            b_contract = _ms["beat_contract"]
                            break
            except Exception:
                pass

        if b_contract:
            c_text = f"{b_contract.get('player_verb', '')} {b_contract.get('reveal', '')} {b_contract.get('handover', '')}".lower()
            stage_words.update(w for w in re.findall(r"\w{4,}", c_text) if w not in ignore_words)

        clue_m = wp.get("_clue_match_info") or {}
        for msrc in (clue_m.get("matching_open_sources") or []) + (clue_m.get("matching_bonus_sources") or []):
            m_txt = f"{msrc.get('approach_hint', '')} {msrc.get('npc_name', '')}".lower()
            stage_words.update(w for w in re.findall(r"\w{4,}", m_txt) if w not in ignore_words)
            for tok in str(msrc.get("npc_name") or "").lower().split():
                if len(tok) >= 3:
                    npc_tokens.add(tok)

        stage_stems = _extract_word_stems(stage_words)
        sub_stems = _extract_word_stems(sub_words | title_words)

        extra_keywords = set()
        if not in_active_dialogue:
            extra_keywords.update(npc_tokens)
            action_verbs = {"negotiate", "report", "submit", "evidence", "sabotage", "investigate", "present", "convince", "sanitized", "terms"}
            extra_keywords.update(action_verbs)

        # Unrelated NPC names present in the room (to prevent tagging a choice talking to Maya when Michael is the target)
        unrelated_npc_tokens = set()
        for pn in (present_names | ({dp_name} if dp_name else set())):
            if not pn:
                continue
            if target_npc and (target_npc in pn or any(tok in pn for tok in npc_tokens)):
                continue
            for tok in pn.split():
                if len(tok) >= 3 and tok not in ("the", "elder", "lord", "lady", "sir", "madam", "captain", "druid", "scholar", "guard"):
                    unrelated_npc_tokens.add(tok)

        # Score candidate choices and tag up to 3 distinct approaches
        from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory, is_conversational_exit
        target_loc_leaf = str(wp.get("target_location") or "").split("➔")[-1].split("->")[-1].strip().lower()
        clue_loc_leaves = {
            str(src.get("location") or "").split("➔")[-1].split("->")[-1].strip().lower()
            for src in (clue_m.get("matching_open_sources") or []) + (clue_m.get("matching_bonus_sources") or [])
            if isinstance(src, dict) and src.get("location")
        }
        valid_quest_loc_leaves = {lf for lf in ({target_loc_leaf} | clue_loc_leaves) if len(lf) >= 4}

        candidate_matches = []
        for c in result_choices:
            if c.get("is_quest_action"):
                continue
            lbl = str(c.get("label", "")).lower()
            if is_intimate_action_label(lbl) or any(iw in lbl for iw in intimate_excl_words):
                continue
            if c.get("stat") == "NONE" and c.get("requirement", 0) == 0 and (is_conversational_exit(lbl) or "look around" in lbl):
                continue
            if classify_action_intent(lbl).category == IntentCategory.MOVEMENT:
                if not any(lf in lbl for lf in valid_quest_loc_leaves):
                    continue

            score = 0.0
            substantive_matches = 0
            has_stage_match = False

            for kw in stage_stems:
                if kw in lbl:
                    score += 3.0 if kw in stage_words else 2.0
                    substantive_matches += 1
                    has_stage_match = True

            for kw in (sub_stems - stage_stems):
                if kw in lbl:
                    score += 2.0 if kw in sub_words else 1.5
                    substantive_matches += 1

            for kw in extra_keywords:
                if kw in lbl:
                    score += 1.0

            has_substantive_match = substantive_matches >= 1

            if in_active_dialogue and is_dp_match and not has_substantive_match:
                if any(w in lbl for w in ("ask", "question", "inquire", "confront", "press", "discuss", "demand", "show", "bribe", "negotiate", "tell", "explain", "clue", "ledger", "mission")):
                    substantive_matches += 1
                    has_substantive_match = True
                    score += 2.0

            if in_active_dialogue and not has_substantive_match:
                continue

            if not is_dp_match or not is_npc_present:
                addresses_unrelated_npc = any(f" {ut}" in f" {lbl}" for ut in unrelated_npc_tokens)
                if addresses_unrelated_npc or (substantive_matches < 2 and not has_stage_match):
                    continue

            if has_substantive_match and c.get("stat") not in ("NONE", "FREE", None) and (c.get("requirement") or 0) > 0:
                score += 0.5

            app_type = classify_choice_approach(lbl)
            if app_type != "direct":
                score += 1.0

            if score >= 1.0:
                candidate_matches.append((score, app_type, c))

        # Sort candidate matches by score DESC
        candidate_matches.sort(key=lambda x: x[0], reverse=True)
        for cand_score, cand_app, cand_choice in candidate_matches:
            if len(tagged_approaches) >= 3:
                break
            if cand_app in tagged_approaches:
                continue

            # Tag this distinct approach choice
            cand_choice["is_quest_action"] = True
            cand_choice["is_story_quest"] = is_story
            cand_choice["_python_verified_quest"] = True
            cand_choice["_server_stamped"] = True
            cand_choice["quest_id"] = qid
            cand_choice["sub_obj_id"] = sub_obj_id
            cand_choice["stage_index"] = stage_idx
            cand_choice["contract_type"] = trigger
            cand_choice["approach"] = cand_app
            if cand_app == "breakthrough_leverage":
                cand_choice["breakthrough_leveraged"] = True

            raw_label = str(cand_choice.get("label", ""))
            clean_lbl = re.sub(
                r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[(?:Main|Side|Optional[^\]\r\n]*|Story Quest(?:\s*\|[^\]\r\n]+)?|Bounty(?:\s*\|[^\]\r\n]+)?|Story Climax(?:\s*-\s*Premature Showdown)?|Quest|Breakthrough Leverage|Companion Assist:[^\]\r\n]*|Turn-In[^\]\r\n]*)\]\s*)+",
                "",
                raw_label,
                flags=re.IGNORECASE,
            ).strip()
            if clean_lbl:
                cand_choice["label"] = clean_lbl

            lbl_low = str(cand_choice.get("label", "")).lower()
            if cand_app in ("counter_offer", "buyout_bribe", "wait_for_window", "wait_until_morning", "breakthrough_leverage") or (cand_app == "companion_assist" and cand_choice.get("stat") == "FREE"):
                cand_choice["stat"] = "FREE"
                cand_choice["requirement"] = 0
                if cand_app == "buyout_bribe" and not cand_choice.get("gold_cost"):
                    cand_choice["gold_cost"] = calculate_quest_buyout_cost(wp)
                if cand_app == "buyout_bribe" and int(cand_choice.get("gold_cost") or 0) > 0:
                    cand_choice["gold_spent"] = int(cand_choice["gold_cost"])
            elif cand_app == "companion_assist":
                cand_choice["requirement"] = max(2, int(cand_choice.get("requirement") or 6) - 3)
                cand_choice["dc_mod"] = -3
            else:
                from mechanics.narrative.scene.intent import classify_action_intent, IntentCategory
                is_travel_quest = classify_action_intent(lbl_low).category == IntentCategory.MOVEMENT
                if not is_travel_quest:
                    if cand_choice.get("stat") in ("NONE", "FREE", None, "") or cand_choice.get("requirement", 0) <= 0:
                        stat_val = "CHA" if any(w in lbl_low for w in ("talk", "speak", "convince", "persuade", "question", "ask", "confront", "interrogate", "spare")) else ("INT" if any(w in lbl_low for w in ("search", "investigate", "examine", "analyze", "read", "hack", "evidence", "clue", "study", "forge")) else "PER")
                        cand_choice["stat"] = stat_val
                        req_val = 6
                        if char and isinstance(char.get("stats"), dict):
                            req_val = max(5, min(8, int(char["stats"].get(stat_val, 6))))
                        cand_choice["requirement"] = req_val

            tagged_approaches.add(cand_app)

        # Anomalous Incursions Non-Hostile Containment: ensure all 4 narrative approaches are offered in open exploration
        if not in_active_dialogue and allow_fallback:
            try:
                from content import scenario_data
                if scenario_data.is_anomalous_incursions_scenario(scen_key):
                    from mechanics.world.events.anomalous import (
                        is_non_hostile_entity_containment_waypoint,
                        extract_non_hostile_entity_name,
                        build_non_hostile_narrative_choices,
                    )
                    wp_all = db.get_quest_waypoints(session_id, qid, sub_obj_id) or []
                    if is_non_hostile_entity_containment_waypoint(wp, all_wps=wp_all):
                        ent_nm = extract_non_hostile_entity_name(wp)
                        nh_choices = build_non_hostile_narrative_choices(
                            ent_nm,
                            mode="quest",
                            char=char,
                            quest_id=qid,
                            sub_obj_id=sub_obj_id,
                            stage_index=stage_idx,
                            is_story_quest=is_story,
                            contract_type=trigger, session_id=session_id,
                        )
                        inserted_idx = 0
                        for nh_c in nh_choices:
                            nh_c["_python_verified_quest"] = True
                            nh_app = nh_c.get("approach", "")
                            if nh_app and nh_app not in tagged_approaches:
                                result_choices.insert(inserted_idx, nh_c)
                                inserted_idx += 1
                                tagged_approaches.add(nh_app)
                        continue
            except Exception:
                pass

        # Fallback handling
        allow_clue_fallback = is_npc_present or bool(clue_m.get("matching_open_sources"))
        if len(tagged_approaches) == 0 and is_dp_match and allow_clue_fallback:
            if not in_active_dialogue and allow_fallback:
                fallback_choices = generate_quest_action_choices(session_id, current_location, scen_key=scen_key, char=char)
                if fallback_choices:
                    for fb in fallback_choices[:2]:
                        fb["_python_verified_quest"] = True
                        result_choices.insert(0, fb)
                        tagged_approaches.add(fb.get("approach", "direct"))
            elif in_active_dialogue and target_npc and allow_fallback:
                is_physical = bool(trigger in ("inspect_prop", "defeat_target", "combat_victory") or any(kw in stage_label.lower() for kw in ("inspect physical", "traces", "search site", "breach the outer")))
                if not is_physical:
                    tgt_disp = target_npc.title()
                    verb = (b_contract.get("player_verb") or "").strip()
                    if verb:
                        c_lbl = verb
                    else:
                        clean_stg = re.sub(r"^(?:[⭐🎯⚡💌🔹🌙⏳🤝\s]+|\s*\[[^\]]+\]\s*)+", "", stage_label).strip() or stage_label
                        c_lbl = f"Speak with {tgt_disp} — {clean_stg}" if tgt_disp.lower() not in clean_stg.lower() else clean_stg
                    if not any(c_lbl.lower() in str(rc.get("label", "")).lower() for rc in result_choices if isinstance(rc, dict)):
                        in_dialogue_bounty_choice = {
                            "label": truncate_on_word_boundary(c_lbl, MAX_CHOICE_LABEL_LEN),
                            "stat": "CHA",
                            "requirement": 6,
                            "mp_cost": 0,
                            "is_quest_action": True,
                            "is_story_quest": is_story,
                            "_python_verified_quest": True,
                            "_server_stamped": True,
                            "quest_id": qid,
                            "sub_obj_id": sub_obj_id,
                            "stage_index": stage_idx,
                            "contract_type": trigger,
                            "approach": "direct",
                        }
                        result_choices.insert(0, in_dialogue_bounty_choice)
                        tagged_approaches.add("direct")

        # Guarantee at least 2 contrasting approaches at Stage >= 2 if in open exploration and choice budget permits
        elif stage_idx >= 2 and len(tagged_approaches) < 2 and not in_active_dialogue and allow_fallback and len(result_choices) < 8:
            fallback_choices = generate_quest_action_choices(session_id, current_location, scen_key=scen_key, char=char)
            for fb in fallback_choices:
                fb["_python_verified_quest"] = True
                fb_app = fb.get("approach", "direct")
                if fb_app not in tagged_approaches and len(result_choices) < 8:
                    result_choices.append(fb)
                    tagged_approaches.add(fb_app)
                    break

    # Rendezvous meetup choices: guarantee interaction/wait option ONLY when in open exploration (not in dialogue)
    try:
        dp_list = [p.lower() for p in active_dps]

        from mechanics.system.commitments_engine import get_active_commitments, _compute_abs_window, _canon_key
        active_commitments = get_active_commitments(session_id, commitment_type="rendezvous", limit=20)
        pending_appts = [c for c in active_commitments if c.get("status") in ("pending", "approaching")]
        arrived_appts = [c for c in active_commitments if c.get("status") in ("arrived", "in_progress")]

        # Build contact name lookup for resolving friendly display names
        known_contacts_map = {}
        if hasattr(db, "get_contacts") and session_id:
            try:
                for c in (db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []):
                    c_nm = str(c.get("name") or "").strip()
                    if not c_nm:
                        continue
                    for ck in (c.get("npc_id"), c_nm, _canon_key(c_nm)):
                        if ck:
                            known_contacts_map[str(ck).strip().lower()] = c_nm
            except Exception:
                pass

        curr_day, curr_min, _ = db.get_session_time(session_id) if hasattr(db, "get_session_time") else (1, 480, "")
        abs_now = (max(1, int(curr_day)) - 1) * 1440 + max(0, int(curr_min))
        scene_npc_names = {
            str((x.get("name") or x.get("npc_name")) if isinstance(x, dict) else x).strip().lower()
            for x in (current_npcs or [])
            if x
        }

        for appt in (pending_appts + arrived_appts):
            appt_loc = appt.get("target_location") or appt.get("rendezvous_location") or ""
            npc_name = appt.get("npc_name") or ""
            if (not npc_name or "_" in npc_name) and appt.get("participants"):
                for p in appt["participants"]:
                    p_key = str(p.get("person_key") or p.get("npc_id") or "").strip().lower()
                    if p.get("role") == "organizer" and p_key == "player":
                        continue
                    if p_key == "player":
                        continue
                    p_name = known_contacts_map.get(p_key) or p.get("name")
                    if p_name:
                        npc_name = p_name
                        break
            if not npc_name and appt.get("target_entity"):
                t_ent = str(appt["target_entity"]).strip().lower()
                npc_name = known_contacts_map.get(t_ent) or known_contacts_map.get(_canon_key(t_ent)) or t_ent.replace("_", " ").title()
            elif "_" in npc_name:
                npc_name = known_contacts_map.get(npc_name.strip().lower()) or npc_name.replace("_", " ").title()

            if not (appt_loc and npc_name and check_location_matches_waypoint(current_location, appt_loc, session_id=session_id)):
                continue

            s_day = max(1, int(appt.get("scheduled_day") or 1))
            start_min = int(appt.get("start_minute") or 0)
            abs_start, abs_end = _compute_abs_window(appt)
            appt_status = appt.get("status")

            is_same_day_early = (s_day == int(curr_day) and start_min > 0 and int(curr_min) < start_min and appt_status in ("pending", "approaching"))
            is_within_window = ((abs_start - 15) <= abs_now <= abs_end) or appt_status in ("arrived", "in_progress")

            if not is_same_day_early and not is_within_window:
                continue

            npc_low = npc_name.lower().strip()
            if appt_status in ("arrived", "in_progress") and scene_npc_names and npc_low not in scene_npc_names and not any(dp == npc_low for dp in dp_list):
                if not ((abs_start - 15) <= abs_now <= abs_end):
                    continue

            # If already in active dialogue with this NPC, NEVER inject an initiation/greeting choice!
            if any(dp in npc_low or npc_low in dp for dp in dp_list):
                continue
            npc_first = npc_low.split()[0] if npc_low else ""
            has_npc_choice = any(
                npc_low in str(c.get("label", "")).lower() or
                (len(npc_first) >= 3 and f" {npc_first}" in f" {str(c.get('label', '')).lower()}")
                for c in result_choices
            )
            if not has_npc_choice and not dp_list:
                # Invariant 12: Contextual Early Arrival Wait Action
                if is_same_day_early and npc_low not in scene_npc_names:
                    disp_h = ((start_min // 60) % 24)
                    ampm = "AM" if disp_h < 12 else "PM"
                    clock_h = disp_h % 12 or 12
                    time_str = f"{clock_h}:{start_min % 60:02d} {ampm}"
                    result_choices.insert(0, {
                        "label": f"⏳ [Wait] Wait for {npc_name} until {time_str}",
                        "stat": "NONE",
                        "requirement": 0,
                        "is_quest_action": False
                    })
                else:
                    result_choices.insert(0, {
                        "label": f"💌 [Meetup] Greet and talk with {npc_name}",
                        "stat": "NONE",
                        "requirement": 0,
                        "is_quest_action": False
                    })
    except Exception:
        pass

    if can_inject_remote:
        _inject_or_upgrade_remote_quest_travel(
            result_choices=result_choices,
            session_id=session_id,
            current_location=current_location,
            session_row=session_row,
            remote_wps=remote_wps,
            story_quest=story_quest,
            climax_loc=climax_loc,
            climax_ready_at_loc=climax_ready_at_loc,
            dossier_cache=_dossier_cache,
            intimate_excl_words=intimate_excl_words,
        )

    if can_inject_dialogue_handoff:
        _inject_dialogue_handoff_choice(
            result_choices=result_choices,
            session_id=session_id,
            current_location=current_location,
            session_row=session_row,
            remote_wps=remote_wps,
            story_quest=story_quest,
            climax_loc=climax_loc,
            climax_ready_at_loc=climax_ready_at_loc,
            dossier_cache=_dossier_cache,
            adv_qids=adv_qids,
            active_dps=active_dps,
        )

    if session_id and not _in_combat_now:
        try:
            inject_in_world_quest_agency_choices(
                result_choices=result_choices,
                session_id=session_id,
                session_row=session_row,
                current_location=current_location,
                current_npcs=current_npcs,
                active_dps=active_dps,
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    # Strict Final Location Lock Guard:
    # Any choice not verified against an active local waypoint at this location
    # MUST have is_quest_action set to False and all hallucinated quest badges removed.
    for c in result_choices:
        if isinstance(c, dict):
            if not c.get("_python_verified_quest"):
                c["is_quest_action"] = False
                c["is_story_quest"] = False
                c["is_climax_action"] = False
                c["quest_id"] = ""
                c["sub_obj_id"] = None
                c["stage_index"] = None
                c["contract_type"] = ""
                raw_lbl = str(c.get("label", ""))
                if any(k in raw_lbl.lower() for k in ("[bounty]", "[story quest]", "[story climax]", "[quest]", "🎯", "⭐", "⚡")):
                    clean_lbl = re.sub(r"^(?:[⭐🎯⚡🔹\s]+|\[(?:bounty|story quest|story climax|quest)\]\s*)+", "", raw_lbl, flags=re.IGNORECASE).strip()
                    if clean_lbl:
                        c["label"] = clean_lbl

    try:
        from game_engine.choices_cleaner import deduplicate_redundant_choices, order_choices_canonically
        result_choices = deduplicate_redundant_choices(result_choices)
        result_choices = order_choices_canonically(
            result_choices,
            in_dialogue=in_active_dialogue,
            in_combat=_in_combat_now,
        )
    except Exception:
        pass

    return result_choices


def inject_in_world_quest_agency_choices(
    result_choices: list,
    session_id: int,
    session_row: Any = None,
    current_location: str = "",
    current_npcs: list | None = None,
    active_dps: list | None = None,
) -> list:
    """Inject presence- and location-gated in-world quest resolution choices.

    Moves suspect confrontation/accusation, contract turn-in/betrayal/blackmail,
    and MacGuffin disposition actions strictly into scene-valid TurnService choices.
    """
    if not session_id or not isinstance(result_choices, list):
        return result_choices

    from game_engine.quests.quest_agency import (
        _has_public_witness_or_authority,
        _is_at_fence_or_merchant,
        _is_npc_in_session_scene,
        _location_matches_hint,
        build_fog_of_war_quest_payload,
        quest_supports_suspect_accusation,
    )

    scene_ctx: dict[str, Any] = dict(session_row) if isinstance(session_row, dict) else {}
    eff_loc = str(current_location or scene_ctx.get("current_location") or "").strip()
    if eff_loc:
        scene_ctx["current_location"] = eff_loc
    if current_npcs is not None:
        scene_ctx["current_npcs"] = list(current_npcs)
    if active_dps is not None:
        scene_ctx["dialogue_partners"] = list(active_dps)

    active_quests = db.get_session_quests(session_id, status="Active") or []
    if not active_quests:
        return result_choices

    seen_keys: set[tuple[str, str, str]] = set()
    for c in result_choices:
        if isinstance(c, dict) and c.get("quest_resolution_action"):
            seen_keys.add((
                str(c.get("quest_id") or ""),
                str(c.get("quest_resolution_action") or "").strip().lower(),
                str(c.get("target_npc") or "").strip().lower(),
            ))

    session_clues = db.get_session_clues(session_id) or []

    def _add(
        *,
        label: str,
        quest_id: str,
        is_story: bool,
        res_action: str,
        target_npc: str = "",
    ) -> None:
        key = (quest_id, res_action.lower(), target_npc.strip().lower())
        if key in seen_keys:
            return
        seen_keys.add(key)
        result_choices.append({
            "label": label,
            "stat": "NONE",
            "requirement": 0,
            "mp_cost": 0,
            "intent": "quest_action",
            "sub_intent": res_action,
            "target_npc": target_npc,
            "quest_id": quest_id,
            "is_quest_action": True,
            "is_story_quest": is_story,
            "quest_resolution_action": res_action,
            "_python_verified_quest": True,
            "_server_stamped": True,
        })

    for q in active_quests:
        if not isinstance(q, dict):
            continue
        qid = str(q.get("quest_id") or "").strip()
        if not qid:
            continue
        dos = q.get("dossier") or db.get_quest_dossier(session_id, qid)
        if not isinstance(dos, dict) or dos.get("status_stage") != "compiled":
            continue

        is_story = bool(q.get("is_story_quest") or q.get("quest_type") in ("Story Quest", "Main Quest"))
        fow = build_fog_of_war_quest_payload(
            session_id, q, dossier=dos, reveal_all=False, session=scene_ctx
        )
        climax = fow.get("climax") or {}
        twist = fow.get("twist") or {}
        t_item = fow.get("tangible_item") or {}
        t_rules = fow.get("turn_in_rules") or {}
        main_obj = fow.get("main_objective") or {}
        cb = dos.get("cast_bindings") or {}

        clue_linked_low = {
            str(cl.get("linked_npc") or "").strip().lower()
            for cl in session_clues
            if isinstance(cl, dict)
            and str(cl.get("quest_id") or "") == qid
            and not cl.get("is_consumed")
            and str(cl.get("linked_npc") or "").strip()
        }
        has_quest_clue = any(
            str(cl.get("quest_id") or "") == qid and not cl.get("is_consumed")
            for cl in session_clues
            if isinstance(cl, dict)
        )
        can_accuse_formally = bool(has_quest_clue or twist.get("is_discovered"))

        # 1. Presence- & witness/authority-gated suspect confrontations and accusations
        # Only eligible secret-gate MYSTERY_CASE / SOCIAL_BROKERAGE quests with unresolved culprits
        if quest_supports_suspect_accusation(q, dos) and not climax.get("is_unlocked"):
            raw_pool = [
                str(s or "").strip()
                for s in (fow.get("suspect_pool") or [])
                if str(s or "").strip()
            ]
            prioritized_suspects = sorted(
                raw_pool,
                key=lambda nm: (0 if nm.lower() in clue_linked_low else 1),
            )
            priv_added = 0
            form_added = 0
            for s_name in prioritized_suspects:
                if priv_added < 3 and _is_npc_in_session_scene(scene_ctx, s_name):
                    _add(
                        label=f"🗣️ [Confront] Confront {s_name} privately",
                        quest_id=qid,
                        is_story=is_story,
                        res_action="accuse_private",
                        target_npc=s_name,
                    )
                    priv_added += 1
                if (
                    form_added < 2
                    and can_accuse_formally
                    and _has_public_witness_or_authority(scene_ctx, q, dos, s_name)
                ):
                    _add(
                        label=f"⚖️ [Accuse] Accuse {s_name} publicly",
                        quest_id=qid,
                        is_story=is_story,
                        res_action="accuse_formal",
                        target_npc=s_name,
                    )
                    form_added += 1

        # 2. Client-location / presence-gated turn-in, side-switch, and blackmail
        has_acquired_item = bool(t_item.get("has_item") and t_item.get("disposition") == "acquired")
        has_unacquired_req = bool(q.get("required_item") and t_item.get("has_item") and not has_acquired_item)
        raw_climax_spec = dos.get("climax_spec") or {}
        can_deliver = bool(
            not has_unacquired_req
            and (
                t_rules.get("mode") == "direct_client"
                or raw_climax_spec.get("completed")
                or main_obj.get("completed")
                or q.get("climax_ready")
                or not (main_obj.get("stages") or [])
            )
        )
        client_npc = str(
            q.get("client_npc")
            or ((cb.get("client") or {}).get("name") if isinstance(cb.get("client"), dict) else "")
            or ""
        ).strip()
        client_loc = str(q.get("client_location") or "").strip()
        at_client = bool(
            (client_npc and _is_npc_in_session_scene(scene_ctx, client_npc))
            or (client_loc and _location_matches_hint(eff_loc, client_loc))
        )
        if can_deliver and at_client:
            who = client_npc or "the client"
            _add(
                label=f"📦 [Deliver] Hand over contract to {who}",
                quest_id=qid,
                is_story=is_story,
                res_action="turn_in_deliver",
                target_npc=client_npc,
            )
            if twist.get("is_discovered") and twist.get("side_switch_available"):
                _add(
                    label="🤝 [Side-Switch] Side with the rival contact instead",
                    quest_id=qid,
                    is_story=is_story,
                    res_action="turn_in_side_switch",
                    target_npc=client_npc,
                )
            if twist.get("is_discovered") and twist.get("blackmail_available"):
                _add(
                    label=f"🕵️ [Blackmail] Confront {who} and leverage the twist",
                    quest_id=qid,
                    is_story=is_story,
                    res_action="turn_in_blackmail",
                    target_npc=client_npc,
                )

        # 3. Acquired MacGuffin dispositions (fence gated on merchant/shady venue)
        if has_acquired_item:
            item_nm = str(t_item.get("name") or "the item").strip()
            _add(
                label=f"🎒 [Keep] Keep {item_nm} for yourself",
                quest_id=qid,
                is_story=is_story,
                res_action="turn_in_keep",
            )
            _add(
                label=f"🔥 [Destroy] Destroy {item_nm}",
                quest_id=qid,
                is_story=is_story,
                res_action="turn_in_destroy",
            )
            if _is_at_fence_or_merchant(scene_ctx, session_id=session_id):
                _add(
                    label=f"💰 [Fence] Sell {item_nm} on the black market",
                    quest_id=qid,
                    is_story=is_story,
                    res_action="turn_in_fence",
                )

    return result_choices


# ---------------------------------------------------------------- LLM System Prompt Block
