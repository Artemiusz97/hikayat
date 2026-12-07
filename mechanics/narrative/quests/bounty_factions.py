"""Faction-exclusive bounty boards, consequence follow-ups, and NPC contact commissions.

Belongs here: faction HQ notice boards, rep reward extraction, consequence follow-ups, and contact commissions.
Does not belong here: general notice boards (`bounty_board.py`) or mandatory daily dispatches (`bounty_lifecycle.py`).
"""
from __future__ import annotations

import re
import uuid

import db
from content import scenario_data
from llm_client import call_llm_json
from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
from mechanics.system.text_bounds import (
    DISPLAY_DESC_MAX_LEN,
    DISPLAY_TITLE_MAX_LEN,
    truncate_display_text,
)
from .bounty_board import _build_school_club_fallback_bounties
from .bounty_catalog import (
    ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS,
    _resolve_session_location,
    _safe_bounty_int,
    log,
    resolve_or_seed_bounty_client,
)
from .bounty_scoping import (
    _build_anomalous_fallback_bounties,
    _collect_anomalous_bounty_candidate_locations,
    _extract_bounties_list,
    _filter_locations_anti_self_target,
    _filter_locs_by_realm,
    _get_session_curr_realm_id,
    _should_wiretap_reveal_dossier,
)


# ---------------------------------------------------------------- Faction Bounty Board
FACTION_BOUNTY_SCHEMA = """{
  "bounties": [
    {
      "quest_type": "string, creative faction-appropriate archetype",
      "title": "string, evocative max 50 chars title",
      "objective": "string, rich 1-2 sentence objective tied to faction goals",
      "client_npc": "string, full name of the faction officer or liaison requesting the mission",
      "client_location": "string, faction HQ or outpost location (Zone -> Primary Place)",
      "required_item": "string, specific supply, relic, or cipher item to gather/deliver if applicable, or empty string",
      "reward_xp": integer 80-200,
      "reward_gold": integer 10-80,
      "reward_item": "string, faction-themed item/equipment or empty string",
      "faction_rep_reward": integer 5-20,
      "waypoints": [
        {
          "stage_index": 1,
          "stage_label": "string, specific 1-sentence task for this stage",
          "target_location": "string, Zone -> Primary Place format",
          "target_npc": "string, NPC name to meet/contact, or empty string",
          "completion_trigger": "arrival OR skill_check",
          "resource_target": 0
        }
      ]
    }
  ]
}"""

FACTION_BOUNTY_SYSTEM_PROMPT = (
    "Generate 3 faction-exclusive bounty board postings for the given faction.\n"
    "Bounties MUST be strongly tied to the faction's identity, goals, and rivalries.\n"
    "Every bounty MUST specify a named `client_npc` (the faction officer/liaison) and `client_location`.\n"
    "For supply, delivery, or scavenging tasks, specify the exact item in `required_item`.\n"
    "Each bounty MUST include a `faction_rep_reward` integer (5-20) in addition to gold/XP.\n"
    "Include a `waypoints` array (2-3 stages) with 'Zone -> Primary Place' target_location spanning distinct sites.\n"
    "Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."
)


async def generate_faction_bounty_board(session: dict, faction: dict,
                                         force_refresh: bool = False) -> list[dict]:
    """
    Generate 3 faction-exclusive bounty board postings rewarding both gold/XP and faction reputation.
    """
    from game_engine import _scenario_block
    session_id = session["id"]
    faction_id = faction.get("faction_id", "")
    faction_name = faction.get("name", "Faction")

    is_spirit_court = (
        str(faction.get("category") or "").strip().lower() == "spirit_court"
        or str(faction.get("hierarchy_template") or "").strip().lower() == "spirit_court"
        or str(faction_id or "").strip().lower()
        in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul")
    )
    if is_spirit_court:
        from mechanics.magic.spells.spirit_court_perks import resolve_village_key_for_spirit_faction
        from mechanics.narrative.quests.spirit_court_bounties import generate_spirit_court_commission_board

        sc_vk = resolve_village_key_for_spirit_faction(faction)
        if sc_vk:
            return await db.adb(
                generate_spirit_court_commission_board,
                int(session_id),
                sc_vk,
                current_day=session.get("current_day"),
                scenario=str(session.get("scenario") or ""),
                force_refresh=bool(force_refresh),
                persist_db=True,
            )
        return []

    if not force_refresh:
        # Check for cached faction bounties (stored with quest_notes matching faction_id)
        avail_q = await db.adb(db.get_session_quests, session_id, status="Available")
        existing = [
            q for q in (avail_q or [])
            if q.get("quest_notes", "").startswith(f"faction:{faction_id}")
        ]
        if len(existing) >= 3:
            return existing
    else:
        # Clear stale unaccepted faction bounties for this faction upon refresh
        def _clear_stale_faction_bounties():
            with db.get_conn() as conn:
                stale_rows = conn.execute(
                    "SELECT quest_id FROM quests WHERE session_id=? AND status='Available' AND quest_notes LIKE ?",
                    (session_id, f"faction:{faction_id}%")
                ).fetchall()
                stale_qids = [r["quest_id"] for r in stale_rows if r and r["quest_id"]]
                if stale_qids:
                    q_ph = ",".join("?" for _ in stale_qids)
                    conn.execute(f"DELETE FROM quest_waypoints WHERE session_id=? AND quest_id IN ({q_ph})", [session_id] + stale_qids)
                    conn.execute(f"DELETE FROM quest_dossiers WHERE session_id=? AND quest_id IN ({q_ph})", [session_id] + stale_qids)
                    conn.execute(f"DELETE FROM quests WHERE session_id=? AND quest_id IN ({q_ph})", [session_id] + stale_qids)
        await db.adb(_clear_stale_faction_bounties)

    scen_block = _scenario_block(session)
    loc = faction.get("hq_location_id") or session.get("current_location", "the faction HQ")
    scen_key = session.get("scenario")

    from mechanics.social.factions.factions_engine import is_school_club_faction
    is_club_fac = is_school_club_faction(faction)
    is_occult_club = bool(
        is_club_fac
        and any(k in faction_name.lower() for k in ("occult", "mystery", "paranormal", "supernatural"))
    )
    is_anom = scenario_data.is_anomalous_incursions_scenario(scen_key)
    f_arch = ""
    anom_fac_hints = ""
    candidate_locations = []
    if is_club_fac:
        raw_club_cat = str(faction.get("category") or faction.get("hierarchy_template") or "").strip().lower()
        f_arch = (
            raw_club_cat
            if raw_club_cat in ("school_club", "club", "council", "delinquents", "sports", "nsfw_club", "discipline")
            else "school_club"
        )
        if is_anom:
            candidate_locations = _collect_anomalous_bounty_candidate_locations(session_id, scen_key)
            if is_occult_club:
                anom_fac_hints = (
                    "HYBRID CAMPUS MYSTERY & OCCULT BOARD RULES:\n"
                    "- Generate 2 grounded campus mystery / folklore investigation requests and 1 low-tier anomalous campus investigation.\n"
                    "- NEVER use numeric threat grades (e.g. never say 'Grade-4').\n\n"
                )
            else:
                anom_fac_hints = (
                    f"HIGH SCHOOL CLUB COMMISSION RULES ({faction_name}):\n"
                    "- Generate mundane high school club, social, supply-run, rehearsal/tournament, council governance, or turf tasks appropriate for teenagers.\n"
                    "- Do NOT generate supernatural anomaly containment or military/agency protocols for this club.\n\n"
                )
    elif is_anom:
        from mechanics.social.factions.factions_engine import infer_anomalous_faction_archetype
        f_arch = infer_anomalous_faction_archetype(faction)
        candidate_locations = _collect_anomalous_bounty_candidate_locations(
            session_id,
            scen_key,
            exclude_faction_arch=f_arch,
        )
        pref_archs = ", ".join(ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS.get(f_arch, ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS["public_agency"]))
        anom_fac_hints = (
            f"ANOMALOUS FACTION BOARD ARCHETYPE BIAS ({f_arch}):\n"
            f"- Prioritize these archetypes for {faction_name}: {pref_archs}.\n"
            f"- NEVER target own faction HQ, safehouses, or members of {faction_name}.\n"
            f"- NEVER use numeric threat grades (e.g. never say 'Grade-4').\n\n"
        )

    user_prompt = (
        f"{scen_block}\n"
        f"Faction: {faction_name} (Category: {faction.get('category', 'guild')})\n"
        f"Faction HQ: {loc}\n"
        f"Faction Reputation: {faction.get('reputation_score', 0):+d}\n\n"
        f"{anom_fac_hints}"
        f"Generate 3 exclusive faction bounties for the {faction_name} notice board.\n"
        f"Respond with JSON matching exactly this schema:\n{FACTION_BOUNTY_SCHEMA}"
    )

    from mechanics.world.locations import clean_narrative_location_arrows, format_clean_location_prose
    loc_short = format_clean_location_prose(loc, include_zone=False)
    loc_prose = format_clean_location_prose(loc, include_zone=True, preposition="in")
    bounties_raw = []
    try:
        from game_engine.prompts.prompt_layout import build_side_channel_language_directive
        fac_lang_dir = build_side_channel_language_directive(
            session,
            text_fields=("title", "objective", "required_item", "reward_item", "waypoints[].stage_label"),
            preserve_fields=("quest_type", "client_npc", "client_location", "waypoints[].target_location", "waypoints[].target_npc", "waypoints[].completion_trigger"),
            style="narrative",
        )
        fac_sys_prompt = f"{FACTION_BOUNTY_SYSTEM_PROMPT}\n\n{fac_lang_dir}" if fac_lang_dir else FACTION_BOUNTY_SYSTEM_PROMPT
        result = await call_llm_json(fac_sys_prompt, user_prompt, temperature=0.8,
                                      is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True)
        bounties_raw = _extract_bounties_list(result)
    except Exception as _fac_err:
        log.warning("Dynamic faction bounty LLM generation failed: %s. Using fallback.", _fac_err)
        bounties_raw = []

    if not bounties_raw:
        if is_club_fac:
            bounties_raw = _build_school_club_fallback_bounties(
                session_id=session_id,
                scen_key=str(scen_key or "high_school_drama"),
                faction=faction,
                default_loc=loc,
                candidate_locations=candidate_locations,
                is_anom=is_anom,
                is_occult=is_occult_club,
            )
        elif is_anom:
            bounties_raw = _build_anomalous_fallback_bounties(
                session_id=session_id,
                board_key=f_arch or "public_agency",
                default_loc=loc,
                candidate_locations=candidate_locations,
                faction_name=faction_name,
                seed_offset=sum(ord(c) for c in str(faction_id or faction_name)),
            )
        else:
            from mechanics.world.locations import get_discovered_primary_locations
            zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
            all_disc = [f"{z} ➔ {p}" for z, prims in zones_dict.items() for p in prims] if isinstance(zones_dict, dict) else list(zones_dict)
            _fac_curr_realm = _get_session_curr_realm_id(session_id)
            if _fac_curr_realm:
                _fac_scoped = _filter_locs_by_realm(session_id, all_disc, _fac_curr_realm)
                if _fac_scoped:
                    all_disc = _fac_scoped
            field_cands = [d for d in all_disc if d.strip().lower() != loc.strip().lower() and not is_safe_sanctuary_location(d)]
            target_field_loc = field_cands[0] if field_cands else ("Wilds Outer Perimeter ➔ Outpost" if not is_safe_sanctuary_location(loc) else "Wilds Outer Perimeter ➔ Outpost")
            field_short = format_clean_location_prose(target_field_loc, include_zone=False)
            field_prose = format_clean_location_prose(target_field_loc, include_zone=True, preposition="in")

            bounties_raw = [
            {
                "quest_type": "Faction Operation",
                "title": f"Patrol for {faction_name}",
                "objective": f"Conduct reconnaissance around the outskirts near {field_prose} for {faction_name}.",
                "client_npc": f"{faction_name} Vanguard",
                "client_location": loc,
                "reward_xp": 120,
                "reward_gold": 40,
                "reward_item": "Faction Commendation",
                "faction_rep_reward": 10,
                "waypoints": [
                    {"stage_index": 1, "stage_label": f"Patrol the perimeter at {field_short}", "target_location": target_field_loc, "completion_trigger": "arrival"}
                ]
            },
            {
                "quest_type": "Faction Supply",
                "title": f"Resource Delivery to {faction_name}",
                "objective": f"Secure and deliver critical supplies to {faction_name} headquarters.",
                "client_npc": f"{faction_name} Quartermaster",
                "client_location": loc,
                "required_item": "Supply Ration",
                "reward_xp": 100,
                "reward_gold": 35,
                "reward_item": "Supply Ration",
                "faction_rep_reward": 10,
                "waypoints": [
                    {"stage_index": 1, "stage_label": f"Deliver supplies to {loc_short}", "target_location": loc, "completion_trigger": "arrival"}
                ]
            },
            {
                "quest_type": "Faction Subterfuge",
                "title": f"Intelligence Gathering for {faction_name}",
                "objective": f"Investigate rival movements near {field_prose}.",
                "client_npc": f"{faction_name} Spymaster",
                "client_location": loc,
                "reward_xp": 150,
                "reward_gold": 50,
                "reward_item": "Ciphered Scroll",
                "faction_rep_reward": 15,
                "waypoints": [
                    {"stage_index": 1, "stage_label": f"Scout area near {field_short}", "target_location": target_field_loc, "completion_trigger": "arrival"}
                ]
            }
        ]

    def _save_faction_bounties_sync(raw_list):
        from mechanics.world.locations import parse_tiered_location
        wiretap_fb = _should_wiretap_reveal_dossier(session_id, f_arch or "freelance_app")
        safe_cand_locs = _filter_locations_anti_self_target(candidate_locations or [], f_arch or "")
        for idx, b in enumerate(raw_list):
            if not isinstance(b, dict) or not b.get("title"):
                continue
            if is_anom and f_arch in ("cult_faction", "clandestine_faction") and safe_cand_locs:
                fb_safe_loc = safe_cand_locs[idx % len(safe_cand_locs)]
                for wp_i in (b.get("waypoints") or []):
                    if isinstance(wp_i, dict) and wp_i.get("target_location"):
                        if _filter_locations_anti_self_target([str(wp_i["target_location"])], f_arch) != [str(wp_i["target_location"])]:
                            wp_i["target_location"] = fb_safe_loc
            b_id = f"FBNT-{uuid.uuid4().hex[:8].upper()}"
            q_type = str(b.get("quest_type", "Faction Bounty"))
            obj_text = truncate_display_text(clean_narrative_location_arrows(str(b.get("objective", "Complete the faction task."))), DISPLAY_DESC_MAX_LEN)
            title_text = truncate_display_text(clean_narrative_location_arrows(str(b.get("title"))), DISPLAY_TITLE_MAX_LEN)
            faction_rep_reward = max(5, min(20, _safe_bounty_int(b.get("faction_rep_reward"), 10)))

            from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype, infer_required_item_and_count_from_text
            blueprint_id = get_blueprint_for_archetype(q_type, obj_text)
            client_npc, client_loc = resolve_or_seed_bounty_client(session_id, session, b, loc, index=idx)
            if client_loc:
                from mechanics.world.locations import parse_tiered_location
                z_c, p_c, _ = parse_tiered_location(client_loc, scen_key, session_id=session_id)
                client_loc = f"{z_c} ➔ {p_c}"

            req_item = str(b.get("required_item", "") or "").strip()
            req_count = 1
            if not req_item and blueprint_id == "ACQUISITION":
                req_item, req_count = infer_required_item_and_count_from_text(obj_text, title_text)
            elif req_item:
                _, inf_cnt = infer_required_item_and_count_from_text(obj_text, title_text)
                if inf_cnt > 1:
                    req_count = inf_cnt

            from mechanics.narrative.quests.blueprints import roll_quest_deadline
            d_day, d_min = roll_quest_deadline(
                blueprint_id=blueprint_id,
                quest_type=q_type,
                title=title_text,
                objective=obj_text,
                current_day=int(session.get("current_day") or 1) if session else 1,
                current_minute=int(session.get("current_minute") or 480) if session else 480,
                is_story_quest=False,
                seed_str=b_id,
            )

            q_notes = f"faction:{faction_id}|board_source:{f_arch}|rep_reward:{faction_rep_reward}" if (f_arch and (is_anom or is_club_fac)) else f"faction:{faction_id}|rep_reward:{faction_rep_reward}"
            should_attach_anom_bp = is_anom and (
                not is_club_fac
                or (
                    is_occult_club
                    and (
                        isinstance(b.get("anomaly_blueprint"), dict)
                        or any(k in str(q_type or "").lower() for k in ("anomal", "entity", "relic", "phenomenon", "containment"))
                    )
                )
            )
            if should_attach_anom_bp:
                from mechanics.world.anomalies.anomaly_engine import generate_anomaly_blueprint, serialize_blueprint_note
                is_nh_fb = ("non-hostile" in str(q_type or "").lower() or "shepherd hunted entity" in str(q_type or "").lower() or "poach live specimen" in str(q_type or "").lower() or bool(b.get("non_hostile_temperament")))
                bp_fb = b.get("anomaly_blueprint")
                if not isinstance(bp_fb, dict):
                    bp_fb = generate_anomaly_blueprint(
                        session_id=session_id,
                        location_str=loc,
                        disposition="non_hostile" if is_nh_fb else "hostile",
                        seed_key=b_id,
                        scen_key=str(scen_key or "anomalous_incursions"),
                    )
                if wiretap_fb:
                    from mechanics.world.folklore.folklore_mechanics import unmask_blueprint_disguise
                    bp_fb, _ = unmask_blueprint_disguise(bp_fb)
                if is_nh_fb:
                    from mechanics.world.events.anomalous import get_non_hostile_entity_temperament, extract_non_hostile_entity_name
                    from mechanics.world.folklore.folklore_mechanics import get_public_anomaly_name
                    nh_t = str(b.get("non_hostile_temperament") or bp_fb.get("temperament") or get_non_hostile_entity_temperament(seed_key=b_id))
                    nh_e = str(b.get("entity_name") or get_public_anomaly_name(bp_fb, dossier_revealed=wiretap_fb, fallback="") or extract_non_hostile_entity_name({"title": title_text, "objective": obj_text}))
                    q_notes = f"{q_notes}|non_hostile_temperament:{nh_t}|entity_name:{nh_e}"
                d_flag_fb = 1 if wiretap_fb else 0
                q_notes = f"{q_notes}|dossier_revealed:{d_flag_fb}|{serialize_blueprint_note(bp_fb)}"
            from mechanics.narrative.scene.dossier_compiler import compile_bounty_pitch_stub
            from mechanics.narrative.quests.quest_engines import resolve_quest_engine
            _eng_fb = resolve_quest_engine(q_type, obj_text)["engine"]
            db.upsert_quest(
                session_id=session_id,
                quest_id=b_id,
                quest_type=q_type,
                title=title_text,
                objective=obj_text,
                progress=f"0/{req_count} {req_item} Collected" if (blueprint_id == "ACQUISITION" and req_item) else "0/1 Target Sighted",
                current_clues="",
                status="Available",
                reward_xp=max(60, min(250, _safe_bounty_int(b.get("reward_xp"), 120))),
                reward_gold=max(5, min(120, _safe_bounty_int(b.get("reward_gold"), 30))),
                reward_stat_points=0,
                reward_item=truncate_display_text(str(b.get("reward_item", "") or ""), DISPLAY_TITLE_MAX_LEN),
                quest_notes=q_notes,
                blueprint_id=blueprint_id,
                client_npc=client_npc,
                client_location=client_loc,
                required_item=req_item,
                required_item_count=req_count,
                deadline_day=d_day,
                deadline_minute=d_min,
                engine=_eng_fb,
                dossier_stage="pitch",
            )
            compile_bounty_pitch_stub(
                session_id=session_id,
                quest_id=b_id,
                tag_or_archetype=q_type,
                title=title_text,
                public_pitch=obj_text,
                client_npc=client_npc,
                client_location=client_loc,
                reward_gold=max(5, min(120, _safe_bounty_int(b.get("reward_gold"), 30))),
                reward_xp=max(60, min(250, _safe_bounty_int(b.get("reward_xp"), 120))),
                reward_item=truncate_display_text(str(b.get("reward_item", "") or ""), DISPLAY_TITLE_MAX_LEN),
                deadline_day=d_day,
                deadline_minute=d_min,
                scen_key=scen_key,
            )
            from mechanics.world.waypoints import ensure_multi_stage_waypoints
            raw_waypoints = b.get("waypoints") or []
            validated_wps = ensure_multi_stage_waypoints(
                raw_waypoints,
                default_loc=loc,
                archetype=q_type,
                session_id=session_id,
                scen_key=scen_key,
                client_npc=client_npc,
                client_location=client_loc,
                required_item=req_item,
            )
            if validated_wps:
                for wp in validated_wps:
                    if wp.get("stage_label"):
                        wp["stage_label"] = clean_narrative_location_arrows(wp["stage_label"])
                    raw_tgt = wp.get("target_location", "")
                    if raw_tgt:
                        raw_parts = [x.strip() for x in raw_tgt.replace("->", "➔").split("➔") if x.strip()]
                        z_norm, p_norm, s_norm = parse_tiered_location(raw_tgt, scen_key, session_id=session_id)
                        if s_norm and len(raw_parts) >= 3:
                            wp["target_location"] = f"{z_norm} ➔ {p_norm} ➔ {s_norm}"
                        else:
                            wp["target_location"] = f"{z_norm} ➔ {p_norm}"
                db.save_quest_waypoints(session_id=session_id, quest_id=b_id,
                                        waypoints=validated_wps, sub_obj_id=None)

        return [
            q for q in (db.get_session_quests(session_id, status="Available") or [])
            if q.get("quest_notes", "").startswith(f"faction:{faction_id}")
        ]

    return await db.adb(_save_faction_bounties_sync, bounties_raw)


def get_faction_rep_reward_from_quest(quest: dict) -> int:
    """Extract the faction reputation reward embedded in quest_notes."""
    notes = quest.get("quest_notes") or ""
    try:
        for part in notes.split("|"):
            if part.startswith("rep_reward:"):
                return int(part.split(":")[1])
    except Exception:
        pass
    return 0


# -----------------------------------------------------------------------------
# Phase 4 Consequence Follow-Ups, Commissions & Board Replenishment
# -----------------------------------------------------------------------------

def build_consequence_followup_bounty(session_id: int, session: dict = None) -> dict | None:
    """
    Checks completed or failed quests for consequential narrative fallout (spared target,
    betrayed client, or failed strikes) and synthesizes a dedicated follow-up bounty.
    Tags the parent quest with 'followup_spawned:1'.
    """
    from mechanics.narrative.quests.blueprints import has_quest_note_flag, roll_quest_deadline
    from db.quests import append_quest_note_flag_in_db
    if not session_id:
        return None
    
    if session is None:
        session = db.get_session(session_id) or {"id": session_id}
    scen_key = session.get("scenario") or "fantasy"
    curr_day = int(session.get("current_day") or 1)
    curr_min = int(session.get("current_minute") or 480)
    cur_loc = _resolve_session_location(session_id, session, scen_key)

    all_quests = db.get_session_quests(session_id) or []
    candidate_q = None
    followup_type = None

    for q in all_quests:
        qid = q.get("quest_id", "")
        if not qid:
            continue
        q_notes = str(q.get("quest_notes") or "")
        if has_quest_note_flag(q_notes, "followup_spawned"):
            continue
        status = q.get("status", "")
        res_app = str(q.get("resolution_approach") or "").lower()
        prog = str(q.get("progress") or "").lower()

        if status == "Completed" and ("spared" in res_app or "spared" in prog):
            candidate_q = q
            followup_type = "spared"
            break
        elif status == "Failed" and ("betray" in res_app or "betray" in prog):
            candidate_q = q
            followup_type = "betrayed"
            break
        elif status == "Failed" and ("strikes" in res_app or "escaped" in prog or "failed" in prog):
            candidate_q = q
            followup_type = "escaped"
            break

    if not candidate_q or not followup_type:
        return None

    parent_qid = candidate_q.get("quest_id")
    target_npc = candidate_q.get("target_npc") or ""
    if not target_npc:
        q_wps = db.get_quest_waypoints(session_id, parent_qid, None) or []
        for w in q_wps:
            if w.get("target_npc"):
                target_npc = w["target_npc"]
                break
    if not target_npc:
        m = re.search(r'\b(?!Eliminate|Defeat|Capture|Track|Find|Slay|Hunt|Confront|Investigate|Search|Deliver|Protect)([A-Z][a-z]+)\b', candidate_q.get("title", ""))
        target_npc = m.group(1) if m else "the Target"
    client_npc = candidate_q.get("client_npc") or "the Client"
    parent_title = candidate_q.get("title", "Contract")

    b_id = f"BNT-FLW-{uuid.uuid4().hex[:6].upper()}"

    if followup_type == "spared":
        title = truncate_display_text(f"Consequence: Inquiries on {target_npc}", DISPLAY_TITLE_MAX_LEN)
        q_type = "Investigation"
        bp_id = "INVESTIGATION"
        obj_text = truncate_display_text(f"Inquiries are spreading regarding the sudden disappearance of {target_npc} after '{parent_title}'. Ensure your deception remains concealed.", DISPLAY_DESC_MAX_LEN)
        new_client = client_npc
        new_target = "Informant"
    elif followup_type == "betrayed":
        title = truncate_display_text(f"Retribution: {client_npc}'s Vengeance", DISPLAY_TITLE_MAX_LEN)
        q_type = "Rivalry"
        bp_id = "CONTEST_RIVALRY"
        obj_text = truncate_display_text(f"{client_npc} has dispatched enforcers to retaliate for your breach of contract on '{parent_title}'. Neutralize the threat before they strike.", DISPLAY_DESC_MAX_LEN)
        new_client = "Underworld Fixer"
        new_target = f"{client_npc}'s Enforcer"
    else:  # escaped
        title = truncate_display_text(f"Second Chance: Track {target_npc}", DISPLAY_TITLE_MAX_LEN)
        q_type = "Bounty Hunting"
        bp_id = "NEUTRALIZATION"
        obj_text = truncate_display_text(f"Fresh sightings of {target_npc} from '{parent_title}' have surfaced. Track them down and finish the botched contract.", DISPLAY_DESC_MAX_LEN)
        new_client = client_npc
        new_target = target_npc

    d_day, d_min = roll_quest_deadline(
        blueprint_id=bp_id,
        quest_type=q_type,
        title=title,
        objective=obj_text,
        current_day=curr_day,
        current_minute=curr_min,
        is_story_quest=False,
        seed_str=b_id,
    )

    from mechanics.narrative.scene.dossier_compiler import compile_bounty_pitch_stub
    from mechanics.narrative.quests.quest_engines import resolve_quest_engine
    _eng_fu = resolve_quest_engine(q_type, obj_text)["engine"]
    q_notes = f"followup_to:{parent_qid}"
    db.upsert_quest(
        session_id=session_id,
        quest_id=b_id,
        quest_type=q_type,
        title=title,
        objective=obj_text,
        progress="0/1 Target Located",
        current_clues="",
        status="Available",
        reward_xp=150,
        reward_gold=45,
        blueprint_id=bp_id,
        client_npc=new_client,
        client_location=cur_loc,
        deadline_day=d_day,
        deadline_minute=d_min,
        quest_notes=q_notes,
        engine=_eng_fu,
        dossier_stage="pitch",
    )
    compile_bounty_pitch_stub(
        session_id=session_id,
        quest_id=b_id,
        tag_or_archetype=q_type,
        title=title,
        public_pitch=obj_text,
        client_npc=new_client,
        client_location=cur_loc,
        reward_gold=45,
        reward_xp=150,
        deadline_day=d_day,
        deadline_minute=d_min,
        scen_key=scen_key,
    )

    # Waypoints: 2 stages (Stage 1 arrival/investigate, Stage 2 confront/resolve)
    from mechanics.world.waypoints import ensure_multi_stage_waypoints
    from mechanics.world.locations import get_discovered_primary_locations, format_clean_location_prose
    zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
    discovered_locs = [f"{z} ➔ {p}" for z, prims in zones_dict.items() for p in prims] if isinstance(zones_dict, dict) else list(zones_dict)
    alt_locs = [dl for dl in discovered_locs if dl.strip().lower() != cur_loc.strip().lower()]
    sec_loc = alt_locs[0] if alt_locs else cur_loc
    ter_loc = alt_locs[1] if len(alt_locs) >= 2 else sec_loc
    cur_loc_short = format_clean_location_prose(cur_loc, include_zone=False)

    raw_wps = [
        {"stage_index": 1, "stage_label": f"Investigate rumors of {new_target} at {cur_loc_short}", "target_location": cur_loc, "completion_trigger": "arrival"},
        {"stage_index": 2, "stage_label": f"Confront {new_target} and settle the matter", "target_location": sec_loc, "target_npc": new_target, "completion_trigger": "skill_check"},
    ]
    wps = ensure_multi_stage_waypoints(
        raw_wps,
        default_loc=cur_loc,
        archetype=q_type,
        session_id=session_id,
        scen_key=scen_key,
        secondary_loc=sec_loc,
        tertiary_loc=ter_loc,
        client_npc=new_client,
        client_location=cur_loc,
    )
    if wps:
        db.save_quest_waypoints(session_id, b_id, wps, sub_obj_id=None)

    # Mark parent quest
    append_quest_note_flag_in_db(session_id, parent_qid, "followup_spawned", "1")

    return db.get_quest_by_id(session_id, b_id)


def seed_contact_commission_if_eligible(session_id: int, session: dict = None) -> dict | None:
    """
    Checks for high-affinity contacts (relationship_score >= 25) without an active or prior commission.
    Seeds a bespoke high-paying Personal Commission ('COMM-...') and dispatches an incoming comms DM.
    """
    from mechanics.narrative.quests.blueprints import roll_quest_deadline
    if not session_id:
        return None

    if session is None:
        session = db.get_session(session_id) or {"id": session_id}
    scen_key = session.get("scenario") or "fantasy"
    curr_day = int(session.get("current_day") or 1)
    curr_min = int(session.get("current_minute") or 480)
    cur_loc = _resolve_session_location(session_id, session, scen_key)

    existing_quests = db.get_session_quests(session_id) or []
    # Cap active/available personal commissions to 1 at a time
    for q in existing_quests:
        if q.get("status") in ("Available", "Active") and (
            str(q.get("quest_id", "")).startswith("COMM-") or "commission:1" in str(q.get("quest_notes") or "")
        ):
            return None

    # Exclude contacts who currently have an active/available quest OR already issued a COMM- commission previously
    excluded_client_names = set()
    for q in existing_quests:
        c_nm = str(q.get("client_npc", "")).strip().lower()
        if not c_nm:
            continue
        if q.get("status") in ("Available", "Active"):
            excluded_client_names.add(c_nm)
        elif str(q.get("quest_id", "")).startswith("COMM-") or "commission:1" in str(q.get("quest_notes") or ""):
            excluded_client_names.add(c_nm)

    contacts = db.get_contacts(session_id) or []
    eligible_contact = None
    for c in contacts:
        if not isinstance(c, dict):
            continue
        c_name = str(c.get("name") or "").strip()
        if not c_name:
            continue
        score = int(c.get("relationship_score") or 0)
        if score >= 25 and c_name.lower() not in excluded_client_names:
            eligible_contact = c
            break

    if not eligible_contact:
        return None

    c_name = eligible_contact.get("name")
    b_info = eligible_contact.get("basic_info") if isinstance(eligible_contact.get("basic_info"), dict) else {}
    c_loc = (
        eligible_contact.get("location")
        or eligible_contact.get("primary_facility")
        or b_info.get("location")
        or b_info.get("primary_facility")
        or cur_loc
    )

    comm_id = f"COMM-{uuid.uuid4().hex[:6].upper()}"
    title = truncate_display_text(f"Discreet Favor: {c_name}'s Request", DISPLAY_TITLE_MAX_LEN)
    q_type = "Personal Commission"
    bp_id = "SOCIAL_MANIPULATION"
    obj_text = truncate_display_text(f"{c_name} reached out privately seeking your assistance with a delicate personal matter.", DISPLAY_DESC_MAX_LEN)

    d_day, d_min = roll_quest_deadline(
        blueprint_id=bp_id,
        quest_type=q_type,
        title=title,
        objective=obj_text,
        current_day=curr_day,
        current_minute=curr_min,
        is_story_quest=False,
        seed_str=comm_id,
    )

    from mechanics.narrative.scene.dossier_compiler import compile_bounty_pitch_stub
    q_notes = "commission:1"
    db.upsert_quest(
        session_id=session_id,
        quest_id=comm_id,
        quest_type=q_type,
        title=title,
        objective=obj_text,
        progress="0/1 Request Addressed",
        current_clues="",
        status="Available",
        reward_xp=180,
        reward_gold=60,  # 1.5x payout
        blueprint_id=bp_id,
        client_npc=c_name,
        client_location=c_loc,
        deadline_day=d_day,
        deadline_minute=d_min,
        quest_notes=q_notes,
        engine="SOCIAL_BROKERAGE",
        dossier_stage="pitch",
    )
    compile_bounty_pitch_stub(
        session_id=session_id,
        quest_id=comm_id,
        tag_or_archetype="SOCIAL_BROKERAGE",
        title=title,
        public_pitch=obj_text,
        client_npc=c_name,
        client_location=c_loc,
        reward_gold=60,
        reward_xp=180,
        deadline_day=d_day,
        deadline_minute=d_min,
        scen_key=scen_key,
    )

    from mechanics.world.waypoints import ensure_multi_stage_waypoints
    from mechanics.world.locations import get_discovered_primary_locations, format_clean_location_prose
    zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
    discovered_locs = [f"{z} ➔ {p}" for z, prims in zones_dict.items() for p in prims] if isinstance(zones_dict, dict) else list(zones_dict)
    alt_locs = [dl for dl in discovered_locs if dl.strip().lower() != c_loc.strip().lower()]
    sec_loc = alt_locs[0] if alt_locs else c_loc
    ter_loc = alt_locs[1] if len(alt_locs) >= 2 else sec_loc
    c_loc_short = format_clean_location_prose(c_loc, include_zone=False)

    raw_wps = [
        {"stage_index": 1, "stage_label": f"Meet with {c_name} at {c_loc_short} to discuss the matter", "target_location": c_loc, "target_npc": c_name, "completion_trigger": "arrival"},
        {"stage_index": 2, "stage_label": f"Resolve the confidential matter for {c_name}", "target_location": sec_loc, "completion_trigger": "skill_check"},
    ]
    wps = ensure_multi_stage_waypoints(
        raw_wps,
        default_loc=c_loc,
        archetype=q_type,
        session_id=session_id,
        scen_key=scen_key,
        secondary_loc=sec_loc,
        tertiary_loc=ter_loc,
        client_npc=c_name,
        client_location=c_loc,
    )
    if wps:
        db.save_quest_waypoints(session_id, comm_id, wps, sub_obj_id=None)

    # Phase 4 Comms: Send incoming Phone DM / Courier dispatch
    try:
        from game_engine.quests.quest_engine import send_quest_comms_message
        send_quest_comms_message(
            session_id=session_id,
            sender_npc_id=c_name,
            msg_type="contact_commission",
            quest_title=title,
            scen_key=scen_key,
        )
    except Exception:
        pass

    return db.get_quest_by_id(session_id, comm_id)
