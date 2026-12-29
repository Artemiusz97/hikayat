"""Deterministic daily bounty replenishment, anomalous mandatory dispatches, and loot confiscation rules.

Belongs here: daily board top-ups, anomalous quest board parsing, mandatory HQ dispatches, and eligibility checks.
Does not belong here: archetype catalogs (`bounty_catalog.py`) or scope classification (`bounty_scoping.py`).
"""
from __future__ import annotations

import uuid

import db
from content import scenario_data
from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
from mechanics.system.text_bounds import DISPLAY_TITLE_MAX_LEN, truncate_display_text
from .bounty_catalog import (
    ANOMALOUS_BOUNTY_ARCHETYPES,
    ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS,
    _resolve_session_location,
    resolve_bounty_archetype_key,
    resolve_or_seed_bounty_client,
)
from .bounty_factions import (
    build_consequence_followup_bounty,
    seed_contact_commission_if_eligible,
)
from .bounty_scoping import (
    _build_anomalous_fallback_bounties,
    _collect_anomalous_bounty_candidate_locations,
    _filter_general_bounties,
    _should_wiretap_reveal_dossier,
)

_MAND_STATIC_SINGLE_LOC_LABELS: frozenset[str] = frozenset(
    {
        "Contain Anomalous Phenomenon",
        "Quarantine Perimeter Defense",
        "Consecrate Ley-Fracture Node",
        "Investigate Anomalous Phenomenon",
        "Spatial Distortion Mapping",
        "Disrupt Cult Ritual / Clandestine Auction",
        "Cognitohazard & Urban Legend Suppression",
        "Harvest Unblemished Resonance Core",
        "Invert Suppression Seal",
        "Scrub Compromised Telemetry",
    }
)


def replenish_daily_bounties_deterministic(
    session_id: int,
    session: dict = None,
    force: bool = False,
    *,
    sync_festivals: bool = True,
) -> list[dict]:
    """
    Deterministically replenishes the session's Available bounty board postings up to 3:
    1. Checks for Consequence Follow-Up Bounties ('BNT-FLW-...').
    2. Checks for Contact Personal Commissions ('COMM-...').
    3. Fills remaining slots with deterministic blueprint templates without blocking LLM calls.
    """
    from mechanics.narrative.quests.blueprints import roll_quest_deadline
    if not session_id:
        return []

    if session is None:
        session = db.get_session(session_id) or {"id": session_id}
    scen_key = session.get("scenario") or "fantasy"
    curr_day = int(session.get("current_day") or 1)
    curr_min = int(session.get("current_minute") or 480)
    cur_loc = _resolve_session_location(session_id, session, scen_key)

    if sync_festivals:
        from mechanics.narrative.quests.festival_bounties import (
            sync_festival_bounties_for_session,
            sync_seasonal_apex_contract_for_session,
        )
        try:
            sync_festival_bounties_for_session(session_id, session=session, current_day=curr_day)
            sync_seasonal_apex_contract_for_session(session_id, session=session, current_day=curr_day)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    avail = _filter_general_bounties(db.get_session_quests(session_id, status="Available") or [])
    if len(avail) >= 3 and not force:
        return avail

    # 1. Consequence Follow-Up
    if len(avail) < 3:
        flw = build_consequence_followup_bounty(session_id, session=session)
        if flw:
            avail.append(flw)

    # 2. Contact Commission
    if len(avail) < 3:
        comm = seed_contact_commission_if_eligible(session_id, session=session)
        if comm:
            avail.append(comm)

    # 3. Deterministic Templates if still < 3
    from mechanics.world.locations import get_discovered_primary_locations
    zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
    discovered_locs = [f"{z} ➔ {p}" for z, prims in zones_dict.items() for p in prims] if isinstance(zones_dict, dict) else list(zones_dict)
    alt_locs = [dl for dl in discovered_locs if dl.strip().lower() != cur_loc.strip().lower() and not is_safe_sanctuary_location(dl)]
    default_field_loc = "Metropolitan Grid ➔ Civic Plaza" if scenario_data.is_anomalous_incursions_scenario(scen_key) else "Town Outskirts ➔ Wilderness Perimeter"
    sec_loc = alt_locs[0] if alt_locs else (cur_loc if not is_safe_sanctuary_location(cur_loc) else default_field_loc)
    ter_loc = alt_locs[1] if len(alt_locs) >= 2 else sec_loc

    if scenario_data.is_anomalous_incursions_scenario(scen_key):
        from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype
        anom_loc_pool = _collect_anomalous_bounty_candidate_locations(session_id, scen_key)
        anom_loc_pool = [c for c in anom_loc_pool if not is_safe_sanctuary_location(c)]
        anom_fallback_loc = "Metropolitan Grid ➔ Civic Plaza" if is_safe_sanctuary_location(cur_loc) else cur_loc
        anom_alt = [dl for dl in anom_loc_pool if dl.strip().lower() != cur_loc.strip().lower() and not is_safe_sanctuary_location(dl)] or alt_locs or [anom_fallback_loc]
        anom_cands = _build_anomalous_fallback_bounties(
            session_id=session_id,
            board_key="freelance_app",
            default_loc=cur_loc,
            candidate_locations=anom_alt,
            seed_offset=curr_day * 7,
        )
        fallback_templates = [
            {
                "blueprint_id": get_blueprint_for_archetype(ac["quest_type"]),
                "quest_type": ac["quest_type"],
                "title": ac["title"],
                "objective": ac["objective"],
                "reward_xp": ac["reward_xp"],
                "reward_gold": ac["reward_gold"],
                "req_item": ac.get("required_item", ""),
                "stages": ac["waypoints"],
                "anomaly_blueprint": ac.get("anomaly_blueprint"),
                "non_hostile_temperament": ac.get("non_hostile_temperament", ""),
                "entity_name": ac.get("entity_name", ""),
            }
            for ac in anom_cands
        ]
    else:
        from mechanics.world.locations import format_clean_location_prose
        cur_short = format_clean_location_prose(cur_loc, include_zone=False)
        sec_prose = format_clean_location_prose(sec_loc, include_zone=True, preposition="in")
        sec_short = format_clean_location_prose(sec_loc, include_zone=False)
        ter_prose = format_clean_location_prose(ter_loc, include_zone=True, preposition="in")
        ter_short = format_clean_location_prose(ter_loc, include_zone=False)
        fallback_templates = [
            {
                "blueprint_id": "ACQUISITION",
                "quest_type": "Resource Scavenge",
                "title": "Stockpile Scavenge",
                "objective": f"Gather vital supplies and materials from {sec_prose} for the local guild stockpile.",
                "reward_xp": 120,
                "reward_gold": 35,
                "req_item": "Supply Crate",
                "stages": [
                    {"stage_index": 1, "stage_label": f"Scout the perimeter of {cur_short} for supply leads", "target_location": cur_loc, "completion_trigger": "inspect_prop"},
                    {"stage_index": 2, "stage_label": f"Collect the Supply Crate at {sec_short}", "target_location": sec_loc, "completion_trigger": "skill_check"},
                ]
            },
            {
                "blueprint_id": "INVESTIGATION",
                "quest_type": "Perimeter Patrol",
                "title": "Perimeter Security Sweep",
                "objective": f"Conduct a reconnaissance sweep around {sec_prose} to assess recent disturbances.",
                "reward_xp": 130,
                "reward_gold": 40,
                "req_item": "",
                "stages": [
                    {"stage_index": 1, "stage_label": f"Patrol the boundaries of {cur_short}", "target_location": cur_loc, "completion_trigger": "action"},
                    {"stage_index": 2, "stage_label": f"Examine physical clues and inspect the perimeter at {sec_short}", "target_location": sec_loc, "completion_trigger": "skill_check"},
                ]
            },
            {
                "blueprint_id": "NEUTRALIZATION",
                "quest_type": "Bounty Hunting",
                "title": "Rogue Marauder Bounty",
                "objective": f"A hostile marauder is reported roaming near {ter_prose}. Track and subdue them.",
                "reward_xp": 150,
                "reward_gold": 45,
                "req_item": "",
                "stages": [
                    {"stage_index": 1, "stage_label": f"Track the marauder's trail from {cur_short}", "target_location": cur_loc, "completion_trigger": "inspect_prop"},
                    {"stage_index": 2, "stage_label": f"Confront the marauder at {ter_short} and neutralize the threat", "target_location": ter_loc, "completion_trigger": "skill_check"},
                ]
            },
        ]

    from mechanics.world.waypoints import ensure_multi_stage_waypoints

    try:
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import (
            compute_bounty_seasonal_weight,
            normalize_season_length,
            resolve_current_weather,
        )

        _f_ctx_r = resolve_session_festival_context(session_id, session=session, current_day=curr_day, include_birthdays=False)
        if not _f_ctx_r.get("is_temporal_stasis"):
            _r_season = str((_f_ctx_r.get("calendar_date") or {}).get("season") or "spring")
            _r_weather_res = resolve_current_weather(
                session_id,
                curr_day,
                curr_min,
                season_length=normalize_season_length(session.get("season_length")),
                calendar_state=session.get("calendar_state") or session.get("calendar_state_json"),
                scenario_key=str(scen_key or "fantasy"),
            )
            _r_warch = str(((_r_weather_res.get("active") if isinstance(_r_weather_res.get("active"), dict) else {}) or {}).get("archetype") or "clear")
            fallback_templates.sort(
                key=lambda tmpl_v: compute_bounty_seasonal_weight(
                    resolve_bounty_archetype_key(str(tmpl_v.get("quest_type") or "")),
                    season=_r_season,
                    weather_archetype=_r_warch,
                ),
                reverse=True,
            )
    except Exception:
        pass

    t_idx = 0
    while len(avail) < 3 and t_idx < len(fallback_templates):
        tmpl = fallback_templates[t_idx]
        t_idx += 1
        b_id = f"BNT-{uuid.uuid4().hex[:8].upper()}"
        client_name, client_loc = resolve_or_seed_bounty_client(
            session_id,
            session,
            {"quest_type": tmpl["quest_type"]},
            cur_loc,
            index=t_idx,
        )

        d_day, d_min = roll_quest_deadline(
            blueprint_id=tmpl["blueprint_id"],
            quest_type=tmpl["quest_type"],
            title=tmpl["title"],
            objective=tmpl["objective"],
            current_day=curr_day,
            current_minute=curr_min,
            is_story_quest=False,
            seed_str=b_id,
        )
        from mechanics.narrative.scene.dossier_compiler import compile_bounty_pitch_stub
        from mechanics.narrative.quests.quest_engines import resolve_quest_engine
        _eng_rep = resolve_quest_engine(tmpl["quest_type"], tmpl["objective"])["engine"]
        rep_q_notes = "board_source:freelance_app" if scenario_data.is_anomalous_incursions_scenario(scen_key) else ""
        if scenario_data.is_anomalous_incursions_scenario(scen_key):
            from mechanics.world.anomalies.anomaly_engine import generate_anomaly_blueprint, serialize_blueprint_note
            wiretap_rep = _should_wiretap_reveal_dossier(session_id, "freelance_app")
            bp_rep = tmpl.get("anomaly_blueprint")
            if not isinstance(bp_rep, dict):
                bp_rep = generate_anomaly_blueprint(
                    session_id=session_id,
                    location_str=cur_loc,
                    disposition="non_hostile" if "non-hostile" in str(tmpl.get("quest_type") or "").lower() else "hostile",
                    seed_key=b_id,
                    scen_key=str(scen_key or "anomalous_incursions"),
                )
            if wiretap_rep:
                from mechanics.world.folklore.folklore_mechanics import unmask_blueprint_disguise
                bp_rep, _ = unmask_blueprint_disguise(bp_rep)
            if tmpl.get("non_hostile_temperament"):
                from mechanics.world.folklore.folklore_mechanics import get_public_anomaly_name
                _rep_pub = tmpl.get("entity_name") or get_public_anomaly_name(bp_rep, dossier_revealed=wiretap_rep, fallback=str(bp_rep.get("name", "")))
                _rep_pub = str(_rep_pub).replace("|", " ")
                rep_q_notes = f"{rep_q_notes}|non_hostile_temperament:{tmpl['non_hostile_temperament']}|entity_name:{_rep_pub}"
            d_flag_rep = 1 if wiretap_rep else 0
            rep_q_notes = f"{rep_q_notes}|dossier_revealed:{d_flag_rep}|{serialize_blueprint_note(bp_rep)}"
        db.upsert_quest(
            session_id=session_id,
            quest_id=b_id,
            quest_type=tmpl["quest_type"],
            title=tmpl["title"],
            objective=tmpl["objective"],
            progress="0/1 In Progress",
            current_clues="",
            status="Available",
            reward_xp=tmpl["reward_xp"],
            reward_gold=tmpl["reward_gold"],
            quest_notes=rep_q_notes,
            blueprint_id=tmpl["blueprint_id"],
            client_npc=client_name,
            client_location=client_loc,
            required_item=tmpl["req_item"],
            required_item_count=1 if tmpl["req_item"] else 0,
            deadline_day=d_day,
            deadline_minute=d_min,
            engine=_eng_rep,
            dossier_stage="pitch",
        )
        compile_bounty_pitch_stub(
            session_id=session_id,
            quest_id=b_id,
            tag_or_archetype=tmpl["quest_type"],
            title=tmpl["title"],
            public_pitch=tmpl["objective"],
            client_npc=client_name,
            client_location=client_loc,
            reward_gold=tmpl["reward_gold"],
            reward_xp=tmpl["reward_xp"],
            deadline_day=d_day,
            deadline_minute=d_min,
            scen_key=scen_key,
        )
        raw_wps = [dict(s) for s in tmpl["stages"]]
        wps = ensure_multi_stage_waypoints(
            raw_wps,
            default_loc=cur_loc,
            archetype=tmpl["quest_type"],
            session_id=session_id,
            scen_key=scen_key,
            secondary_loc=sec_loc,
            tertiary_loc=ter_loc,
            client_npc=client_name,
            client_location=client_loc,
            required_item=tmpl["req_item"],
        )
        if wps:
            db.save_quest_waypoints(session_id, b_id, wps, sub_obj_id=None)

        new_q = db.get_quest_by_id(session_id, b_id)
        if new_q:
            avail.append(new_q)

    return _filter_general_bounties(db.get_session_quests(session_id, status="Available"))


# -----------------------------------------------------------------------------
# Anomalous Incursions: Mandatory Daily Bounty, Eligibility Matrix & Loot Rules
# -----------------------------------------------------------------------------

def parse_anomalous_quest_board_source(quest: dict, session_id: int | None = None) -> str:
    """
    Infers the originating board/source of a quest in Anomalous Incursions:
    - `'story_quest'` for Main Story Quests (`is_story_quest == 1`)
    - `'public_agency'`, `'private_agency_1'`, `'private_agency_2'`, `'monastic_order'`,
      `'cult_faction'`, `'clandestine_faction'`, or `'freelance_app'`.
    """
    if not quest:
        return "freelance_app"
    if quest.get("is_story_quest") or quest.get("quest_type") in ("Story Quest", "Main Quest"):
        return "story_quest"

    notes = str(quest.get("quest_notes") or "")
    if str(quest.get("board_source") or "").strip().lower() == "spirit_court":
        return "spirit_court"
    if str(quest.get("faction_id") or "").strip().lower() in (
        "faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul"
    ):
        return "spirit_court"
    faction_id = ""
    for part in notes.replace("\n", "|").split("|"):
        p = part.strip()
        if p.startswith("board_source:"):
            return p.split(":", 1)[1].strip().lower()
        if p.startswith("spirit_court:"):
            return "spirit_court"
        if p.startswith("faction:"):
            faction_id = p.split(":", 1)[1].strip()
    if faction_id.lower() in (
        "faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul"
    ):
        return "spirit_court"

    if faction_id and session_id:
        try:
            from mechanics.social.factions.factions_engine import infer_anomalous_faction_archetype
            fac = db.get_faction(session_id, faction_id)
            if fac:
                return infer_anomalous_faction_archetype(fac)
        except Exception:
            pass

    q_id = str(quest.get("quest_id") or "").upper()
    if q_id.startswith("MAND-"):
        if session_id:
            try:
                from mechanics.social.factions.factions_engine import get_anomalous_faction_state
                st = get_anomalous_faction_state(session_id)
                return str(st.get("faction_archetype_key") or "public_agency")
            except Exception:
                pass
        return "public_agency"
    return "freelance_app"


def dispatch_anomalous_mandatory_daily_bounty(
    session_id: int,
    current_day: int,
    faction_archetype_key: str,
    faction_name: str = "",
    scen_key: str = "anomalous_incursions",
) -> dict | None:
    """
    Automatically generates and inserts the player's Mandatory Daily Bounty (`status='Active'`)
    for `current_day` when affiliated with `public_agency`, `private_agency_1`, `private_agency_2`,
    `monastic_order`, `cult_faction`, or `clandestine_faction`. Freelancers (`freelancer`,
    `student_freelancer`) receive no mandatory daily bounty.
    """
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return None
    if session_id:
        from mechanics.narrative.quests.prologue_compiler import is_bounty_board_locked_for_prologue
        if is_bounty_board_locked_for_prologue(db.get_session_meta(session_id) or {}):
            return None
    arch = str(faction_archetype_key or "").strip().lower()
    if not arch or arch in ("freelancer", "student_freelancer"):
        return None

    day_num = max(1, int(current_day or 1))
    prefix = f"MAND-D{day_num}-"

    all_quests = db.get_session_quests(session_id) or []
    for q in all_quests:
        qid = str(q.get("quest_id") or "")
        if qid.startswith(prefix) and q.get("status") in ("Active", "Completed"):
            wps = q.get("waypoints") or []
            wp_loc = ""
            if isinstance(wps, list) and wps and isinstance(wps[0], dict):
                wp_loc = str(wps[0].get("target_location") or "").strip()
            return {
                "quest_id": qid,
                "title": q.get("title", ""),
                "quest_type": q.get("quest_type", ""),
                "objective": q.get("objective", ""),
                "location": q.get("target_location", "") or wp_loc or q.get("client_location", "") or "Metropolitan Grid",
                "deadline_day": day_num,
            }
        # Mark any uncompleted mandatory bounties from earlier days as Failed
        notes = str(q.get("quest_notes") or "")
        if ("mandatory_daily:1" in notes or qid.startswith("MAND-D")) and not qid.startswith(prefix) and q.get("status") == "Active":
            try:
                db.update_quest_status(session_id, qid, "Failed")
            except Exception:
                pass

    # Candidate city locations (outside safe Agency HQs / Player House, with consolidated complex wings expanded)
    candidate_locations = _collect_anomalous_bounty_candidate_locations(
        session_id,
        scen_key,
        exclude_faction_arch=arch,
    )
    if not candidate_locations:
        candidate_locations = ["Metropolitan Grid ➔ Central Transit Station", "Downtown Commercial District ➔ Neon Arcade Plaza"]

    from content import namegen
    from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype
    from mechanics.social.factions.factions_engine import get_anomalous_faction_state, save_anomalous_faction_state

    preferred = ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS.get(arch, ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS["public_agency"])
    arch_by_label = {a["label"]: a for a in ANOMALOUS_BOUNTY_ARCHETYPES}
    seed_idx = int(session_id or 1) * 31 + day_num * 17
    chosen_label = preferred[seed_idx % len(preferred)]
    meta = arch_by_label.get(chosen_label, ANOMALOUS_BOUNTY_ARCHETYPES[0])

    from mechanics.world.locations import format_clean_location_prose
    target_loc = candidate_locations[seed_idx % len(candidate_locations)]
    sec_loc = candidate_locations[(seed_idx + 3) % len(candidate_locations)]
    is_static_mand = chosen_label in _MAND_STATIC_SINGLE_LOC_LABELS
    eff_stage2_loc = target_loc if is_static_mand else sec_loc
    target_prose = format_clean_location_prose(target_loc, include_zone=True, preposition="in")
    target_short = format_clean_location_prose(target_loc, include_zone=False)
    entity_name = namegen.generate_anomalous_entity_name(hash_val=seed_idx)

    fac_label = faction_name or "Command Dispatch"
    q_id = f"{prefix}{uuid.uuid4().hex[:6].upper()}"
    chosen_low = chosen_label.lower()
    is_nh_mand = ("non-hostile" in chosen_low or "shepherd hunted entity" in chosen_low or "poach live specimen" in chosen_low)
    from mechanics.world.anomalies.anomaly_engine import generate_anomaly_blueprint, serialize_blueprint_note
    mand_p_lvl = 1
    try:
        p_uids = db.get_session_participant_user_ids(session_id)
        if p_uids:
            c_rec = db.get_character(p_uids[0], session_id=session_id)
            mand_p_lvl = int((c_rec or {}).get("level", 1) or 1)
    except Exception:
        mand_p_lvl = 1
    mand_tier = max(1, min(5, 1 + max((int(current_day or 1) - 1) // 3, mand_p_lvl // 4)))
    bp_mand = generate_anomaly_blueprint(
        session_id=session_id,
        location_str=target_loc,
        disposition="non_hostile" if is_nh_mand else "hostile",
        seed_key=q_id,
        scen_key=str(scen_key or "anomalous_incursions"),
        tier=mand_tier,
        tier_rank=mand_tier,
    )
    from mechanics.world.folklore.folklore_mechanics import get_public_anomaly_name, is_blueprint_disguised, unmask_blueprint_disguise
    wiretap_mand = _should_wiretap_reveal_dossier(session_id, arch)
    if wiretap_mand:
        bp_mand, _ = unmask_blueprint_disguise(bp_mand)
    entity_name = get_public_anomaly_name(bp_mand, dossier_revealed=wiretap_mand, fallback=str(bp_mand.get("name") or entity_name))
    disguised_mand = False if wiretap_mand else is_blueprint_disguised(bp_mand, dossier_revealed=False)
    mand_form_lbl = "Uncanny Presence" if disguised_mand else str(bp_mand.get("form_label") or "Anomaly")
    nh_mand_temp = ""
    if is_nh_mand:
        from mechanics.world.events.anomalous import get_non_hostile_entity_temperament, get_temperament_brief_cue
        nh_mand_temp = str(bp_mand.get("non_hostile_temperament") or bp_mand.get("temperament") or get_non_hostile_entity_temperament(seed_key=q_id))
        bp_mand["temperament"] = nh_mand_temp
        bp_mand["non_hostile_temperament"] = nh_mand_temp
        mand_cue = f"Form: {mand_form_lbl}. {get_temperament_brief_cue(nh_mand_temp)}"
        objective = (
            f"[MANDATORY DAILY DISPATCH — {fac_label}] Contain '{entity_name}' alive at {target_prose} before 24:00. {mand_cue}"
        )[:200]
    else:
        objective = (
            f"[MANDATORY DAILY DISPATCH — {fac_label}] {meta['default_objective']} "
            f"Respond to '{entity_name}' ({mand_form_lbl}) at {target_prose} before 24:00 today."
        )[:200]
    title = truncate_display_text(f"[Mandatory] {meta['title_prefix']}: {entity_name}", DISPLAY_TITLE_MAX_LEN)
    blueprint_id = get_blueprint_for_archetype(chosen_label, objective)
    req_item = meta.get("req_item", "")

    fac_state = get_anomalous_faction_state(session_id)
    fac_id = str(fac_state.get("joined_faction_id") or arch)
    q_notes = f"mandatory_daily:1|faction:{fac_id}|board_source:{arch}|rep_reward:15"
    if is_nh_mand:
        q_notes = f"{q_notes}|non_hostile_temperament:{nh_mand_temp}|entity_name:{entity_name}"
    d_flag_mand = 1 if wiretap_mand else 0
    q_notes = f"{q_notes}|dossier_revealed:{d_flag_mand}|{serialize_blueprint_note(bp_mand)}"

    # Base gold (confiscated automatically at claim time for Public Agency / Monastic Order)
    base_gold = 95 if arch in ("private_agency_1", "private_agency_2") else 75

    from mechanics.narrative.scene.dossier_compiler import compile_quest_dossier
    from mechanics.narrative.quests.quest_engines import resolve_quest_engine
    _eng_mand = resolve_quest_engine(chosen_label, objective)["engine"]
    mand_hq_loc = str(fac_state.get("hq_location") or "") if isinstance(fac_state, dict) else ""
    db.upsert_quest(
        session_id=session_id,
        quest_id=q_id,
        quest_type=chosen_label,
        title=title,
        objective=objective,
        progress=f"0/1 {req_item} Collected" if (blueprint_id == "ACQUISITION" and req_item) else "0/1 Target Sighted",
        current_clues="",
        status="Active",
        reward_xp=160,
        reward_gold=base_gold,
        reward_stat_points=0,
        reward_item="Trauma Medkit" if arch in ("private_agency_1", "private_agency_2", "monastic_order") else "",
        quest_notes=q_notes,
        blueprint_id=blueprint_id,
        client_npc=f"{fac_label} Dispatch Officer",
        client_location=mand_hq_loc,
        required_item=req_item,
        required_item_count=1 if req_item else 0,
        deadline_day=day_num,
        deadline_minute=1439,
        engine=_eng_mand,
        dossier_stage="compiled",
    )
    mand_dossier = compile_quest_dossier(
        session_id=session_id,
        quest_id=q_id,
        tag_or_archetype=chosen_label,
        title=title,
        objective=objective,
        family_tier="dispatch",
        danger_tier=2,
        client_npc=f"{fac_label} Dispatch Officer",
        target_npc=entity_name,
        preferred_location=eff_stage2_loc,
        required_item=req_item,
        reward_gold=base_gold,
        scen_key=scen_key,
    )

    stage_1_mand_lbl = (
        f"Verify and stabilize anomaly readings at {target_short}"
        if is_static_mand
        else f"Scan {target_short} to trace '{entity_name}'s trail"
    )
    stage_2_mand_lbl = (
        f"Encounter and contain non-hostile entity '{entity_name}' alive"
        if is_nh_mand
        else f"Resolve mandatory containment directive for '{entity_name}'"
    )
    if isinstance(mand_dossier, dict):
        mand_climax = dict(mand_dossier.get("climax_spec") or {})
        mand_stages = [dict(st) for st in (mand_climax.get("main_stages") or [])]
        if len(mand_stages) >= 2:
            mand_stages[0]["stage_label"] = stage_1_mand_lbl
            mand_stages[0]["target_location"] = target_loc
            mand_stages[0]["completion_trigger"] = "inspect_prop"
            mand_stages[-1]["stage_label"] = stage_2_mand_lbl
            mand_stages[-1]["target_location"] = eff_stage2_loc
            mand_stages[-1]["completion_trigger"] = "skill_check"
            mand_climax["location"] = eff_stage2_loc
            mand_climax["main_stages"] = mand_stages
            saved_mand = db.upsert_quest_dossier(session_id, q_id, climax_spec=mand_climax)
            db.sync_quest_projection_from_dossier(session_id, q_id, dossier=saved_mand or mand_dossier)

    if fac_state:
        fac_state["mandatory_bounty_id"] = q_id
        fac_state["mandatory_bounty_completed_today"] = False
        fac_state["mandatory_bounty_penalized_today"] = False
        save_anomalous_faction_state(session_id, fac_state)

    return {
        "quest_id": q_id,
        "title": title,
        "quest_type": chosen_label,
        "objective": objective,
        "location": target_loc,
        "deadline_day": day_num,
    }


def evaluate_anomalous_bounty_eligibility(
    session_id: int,
    user_id: int | None,
    quest: dict,
    session: dict | None = None,
    fac_state: dict | None = None,
) -> dict:
    """
    Evaluates whether the player's current Anomalous Incursions Faction Affiliation permits
    accepting `quest`, enforcing the strict Faction Bounty Eligibility Matrix:
    - `public_agency`: Public Agency + Smartphone Freelance App ONLY. Blocked from Private Agencies, Monastic Order, & Outlaws.
    - `private_agency_1`: Own Private #1 + Public Agency (Contract Work) + Freelance App. Blocked from Rival Private #2, Monastic Order, & Outlaws.
    - `private_agency_2`: Own Private #2 + Public Agency (Contract Work) + Freelance App. Blocked from Rival Private #1, Monastic Order, & Outlaws.
    - `monastic_order`: Own Monastic Order + Public Agency (Contract Work) + Freelance App. Blocked from Private Agencies #1/#2 & Outlaws.
    - `cult_faction`: Own Occult Cult + Freelance App + Story Quests ONLY. Barred from all 4 licensed boards & Syndicate.
    - `clandestine_faction`: Own Clandestine Syndicate + Freelance App + Story Quests ONLY. Barred from all 4 licensed boards & Cult.
    - `freelancer`: Public Agency (Contract Work) + Freelance App. Blocked from internal Private Agency, Monastic Order, & Outlaw boards.
    """
    from mechanics.social.factions.factions_engine import get_anomalous_faction_state

    if fac_state is None:
        fac_state = get_anomalous_faction_state(session_id, user_id=user_id)
    player_arch = str(fac_state.get("faction_archetype_key") or "public_agency")
    board_src = parse_anomalous_quest_board_source(quest, session_id=session_id)

    if board_src == "spirit_court":
        from mechanics.narrative.quests.spirit_court_bounties import can_accept_spirit_court_commission
        sc_ok, sc_reason = can_accept_spirit_court_commission(session_id, quest)
        return {
            "allowed": sc_ok,
            "player_faction": player_arch,
            "board_source": board_src,
            "is_contract_work": False,
            "reason": sc_reason,
        }

    if board_src in ("campus_general", "school_club", "club", "council", "delinquents", "sports", "nsfw_club", "discipline"):
        from mechanics.characters.rosters.origin_mode import is_student_operative
        sess_b = session if session is not None else (db.get_session(session_id) if session_id else {})
        if is_student_operative(sess_b):
            return {
                "allowed": True,
                "player_faction": player_arch,
                "board_source": board_src,
                "is_contract_work": False,
                "reason": "Authorized school club assignment.",
            }
        return {
            "allowed": False,
            "player_faction": player_arch,
            "board_source": board_src,
            "is_contract_work": False,
            "reason": "Adult Special Agents cannot accept internal High School student club assignments.",
        }

    allowed_map: dict[str, set[str]] = {
        "public_agency": {"public_agency", "freelance_app", "story_quest", "seasonal_apex"},
        "private_agency_1": {"private_agency_1", "public_agency", "freelance_app", "story_quest", "seasonal_apex"},
        "private_agency_2": {"private_agency_2", "public_agency", "freelance_app", "story_quest", "seasonal_apex"},
        "monastic_order": {"monastic_order", "public_agency", "freelance_app", "story_quest", "seasonal_apex"},
        "cult_faction": {"cult_faction", "freelance_app", "story_quest", "seasonal_apex"},
        "clandestine_faction": {"clandestine_faction", "freelance_app", "story_quest", "seasonal_apex"},
        "freelancer": {"public_agency", "freelance_app", "story_quest", "seasonal_apex"},
    }
    allowed_set = allowed_map.get(player_arch, {"public_agency", "freelance_app", "story_quest", "seasonal_apex"})
    is_allowed = board_src in allowed_set
    is_contract = is_allowed and board_src == "public_agency" and player_arch != "public_agency"

    if is_allowed:
        return {
            "allowed": True,
            "player_faction": player_arch,
            "board_source": board_src,
            "is_contract_work": is_contract,
            "reason": "Contract work authorized." if is_contract else "Authorized.",
        }

    if board_src in ("cult_faction", "clandestine_faction") and player_arch not in ("cult_faction", "clandestine_faction"):
        reason = "Licensed containment operatives and freelancers are barred from internal Occult Cult and Clandestine Syndicate boards."
    elif player_arch == "cult_faction":
        reason = "As an initiated Occult Cult member, all licensed containment boards and rival Syndicate listings are strictly closed to you (Cult Liturgies & Freelance App commissions remain open)."
    elif player_arch == "clandestine_faction":
        reason = "As an outlawed Clandestine Syndicate operative, all licensed agency boards and Cult liturgies are strictly closed to you (Syndicate Contracts & Freelance App commissions remain open)."
    elif player_arch == "public_agency":
        reason = "As a state-salaried Public Agency operative, jurisdiction law prohibits accepting bounties from Private Agencies, the Monastic Shrine Order, or Outlaw factions (Freelance App commissions remain permitted)."
    elif player_arch in ("private_agency_1", "private_agency_2"):
        if board_src in ("private_agency_1", "private_agency_2"):
            reason = "Corporate non-compete clauses prohibit accepting bounties from a rival Private Agency!"
        else:
            reason = "Private Agency operatives are not permitted to accept internal Monastic Shrine Order rites."
    elif player_arch == "monastic_order":
        reason = "Monastic Shrine Order vows prohibit accepting commercial contracts from Private Agencies (Public Agency contract work & Freelance App commissions are permitted)."
    else:
        reason = "Independent Freelancers lack security clearance for internal Private Agency, Monastic Shrine, or Outlaw boards (Public Agency contract work & Freelance App commissions are open)."

    return {
        "allowed": False,
        "player_faction": player_arch,
        "board_source": board_src,
        "is_contract_work": False,
        "reason": reason,
    }


def should_confiscate_anomalous_combat_loot(
    session_id: int,
    session: dict | None = None,
    user_id: int | None = None,
    defeated_enemies: list | None = None,
) -> bool:
    """
    Determines whether combat gold & fallen-anomaly loot must be confiscated under the
    Public Agency Taxpayer Mandate in Anomalous Incursions:
    - Returns `True` ONLY when:
      1. Scenario is `Anomalous Incursions` (or variant), AND
      2. Player belongs to `public_agency`, AND
      3. Combat is NOT a Daily Anomaly Breach or Random Encounter, AND
      4. Player is engaged on an Active Public Agency Bounty (`board_source == 'public_agency'` or `mandatory_daily:1`)
         or Main Story Quest (`is_story_quest == 1`), rather than a Freelance App commission.
    - Private Agencies, Monastic Shrine Order, and Freelancers ALWAYS return `False` (keep 100% combat spoils).
    """
    if session is None and session_id:
        session = db.get_session(session_id) or {}
    elif session is None:
        session = {}

    scen_key = str(session.get("scenario") or "fantasy")
    if not scenario_data.is_anomalous_incursions_scenario(scen_key):
        return False

    from mechanics.social.factions.factions_engine import get_anomalous_faction_state
    fac_state = get_anomalous_faction_state(session_id, user_id=user_id)
    if str(fac_state.get("faction_archetype_key") or "") != "public_agency":
        return False

    # 1. Check if combat came from a Daily Anomaly Breach, Site Locus/Remnant, or Random Encounter (player keeps loot!)
    for e in (defeated_enemies or []):
        if isinstance(e, dict) and (
            e.get("breach_id")
            or e.get("incursion_id")
            or e.get("is_random_encounter")
            or e.get("is_site_locus_boss")
            or e.get("is_remnant_manifestation")
        ):
            return False
    try:
        from mechanics.world.events.anomalous import get_active_incursion_at_location
        if get_active_incursion_at_location(session_id, session.get("current_location", ""), session.get("current_node_id", "")):
            return False
    except Exception:
        pass

    # Explicit override flag on session if set
    explicit_src = str(session.get("_active_combat_quest_source") or "").strip().lower()
    if explicit_src == "freelance_app":
        return False
    if explicit_src in ("public_agency", "story_quest"):
        return True

    # 2. Inspect active quests and waypoints relative to current location
    active_quests = db.get_session_quests(session_id, status="Active") or []
    raw_cur_loc = str(session.get("current_location") or "")
    cur_loc = raw_cur_loc.lower()
    cur_leaf = cur_loc.split("➔")[-1].strip() if "➔" in cur_loc else cur_loc
    cur_primary = ""
    try:
        from mechanics.world.locations import parse_tiered_location
        _, p_loc, _ = parse_tiered_location(raw_cur_loc, scen_key, session_id=session_id)
        cur_primary = str(p_loc or "").strip().lower()
    except Exception:
        parts_loc = [p.strip() for p in cur_loc.split("➔") if p.strip()]
        if len(parts_loc) >= 2:
            cur_primary = parts_loc[1]

    has_matching_freelance = False
    has_matching_public_or_story = False
    has_any_public_or_story = False
    has_any_freelance = False

    for q in active_quests:
        src = parse_anomalous_quest_board_source(q, session_id=session_id)
        qid = q.get("quest_id", "")
        wps = db.get_quest_waypoints(session_id, qid) if qid else []
        wp_match = any(
            (cur_primary and cur_primary in str(wp.get("target_location") or "").lower())
            or (cur_leaf and cur_leaf in str(wp.get("target_location") or "").lower())
            for wp in (wps or [])
        )
        if src == "freelance_app":
            has_any_freelance = True
            if wp_match:
                has_matching_freelance = True
        elif src in ("public_agency", "story_quest"):
            has_any_public_or_story = True
            if wp_match:
                has_matching_public_or_story = True

    if has_matching_freelance and not has_matching_public_or_story:
        return False
    if has_matching_public_or_story:
        return True
    if has_any_freelance and not has_any_public_or_story:
        return False
    return has_any_public_or_story
