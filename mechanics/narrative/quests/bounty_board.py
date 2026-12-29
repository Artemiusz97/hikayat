"""General & school bounty board generation and school club fallback synthesis.

Belongs here: LLM general notice-board generation, DB persistence, and school club fallback bounties.
Does not belong here: faction-exclusive boards (`bounty_factions.py`) or daily tick replenishment (`bounty_lifecycle.py`).
"""
from __future__ import annotations

import uuid

import db
from content import scenario_data
from llm_client import call_llm_json
from mechanics.system.text_bounds import (
    DISPLAY_DESC_MAX_LEN,
    DISPLAY_TITLE_MAX_LEN,
    truncate_display_text,
)
from mechanics.world.venues.zone_pool_seeder import (
    ensure_zone_citizen_pool_seeded,
    resolve_zone_id_for_location,
)
from .bounty_catalog import (
    ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS,
    BOUNTY_BOARD_SCHEMA,
    _safe_bounty_int,
    build_bounty_system_prompt,
    log,
    resolve_or_seed_bounty_client,
)
from .bounty_scoping import (
    _build_anomalous_fallback_bounties,
    _build_cross_realm_expedition_hints,
    _collect_anomalous_bounty_candidate_locations,
    _extract_bounties_list,
    _filter_general_bounties,
    _filter_locs_by_realm,
    _get_session_curr_realm_id,
    _should_wiretap_reveal_dossier,
    cleanup_stale_adult_school_bounties,
    is_school_bounty_quest,
)


def lazy_seed_bounty_target_zone(
    session_id: int,
    target_location: str,
    scen_key: str,
    *,
    turn_number: int = 0,
) -> list[dict]:
    """Lazily seed a non-hidden zone targeted by a bounty; never bypasses hidden enclave fog-of-war."""
    sid = int(session_id or 0)
    raw_loc = str(target_location or "").strip()
    if sid <= 0 or not raw_loc or db.is_in_readonly_uow():
        return []
    all_nodes = [n for n in (db.get_session_world_nodes(sid) or []) if isinstance(n, dict)]
    zone_id = resolve_zone_id_for_location(raw_loc, all_nodes)
    if not zone_id:
        return []
    return ensure_zone_citizen_pool_seeded(
        sid,
        zone_id,
        scen_key=str(scen_key or "fantasy"),
        turn_number=turn_number,
        allow_hidden=False,
    )


async def generate_bounty_board(
    session: dict | int,
    force_refresh: bool = False,
    board_scope: str | None = None,
) -> list[dict]:
    """Generates 3 dynamic bounty board postings for a session using LLM JSON completion."""
    from game_engine import _scenario_block
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
    from .bounty_factions import build_consequence_followup_bounty
    from .festival_bounties import (
        sync_festival_bounties_for_session,
        sync_seasonal_apex_contract_for_session,
    )

    if isinstance(session, (int, str)):
        session_id = int(session)
        session = await db.adb(db.get_session, session_id) or {"id": session_id}
    else:
        session_id = session["id"]

    def _sync_calendar_bounties_and_apex() -> None:
        with db.UnitOfWork():
            sync_festival_bounties_for_session(session_id, session)
            sync_seasonal_apex_contract_for_session(session_id, session)

    try:
        await db.adb(_sync_calendar_bounties_and_apex)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception as _fest_sync_err:
        log.debug("Festival/Apex bounty board sync skipped for session %s: %s", session_id, _fest_sync_err)

    scen_key = session.get("scenario")
    is_student = bool(resolve_player_age_profile(session).get("is_student"))
    req_scope = str(board_scope or "").strip().lower()
    if req_scope == "school" and is_student:
        effective_scope = "school"
    elif req_scope == "generic":
        effective_scope = "generic"
    else:
        effective_scope = "school" if scenario_data.is_school_scenario(scen_key) else "generic"

    if not force_refresh:
        avail_q = await db.adb(db.get_session_quests, session_id, status="Available")
        general_q = _filter_general_bounties(avail_q)
        if effective_scope == "school":
            existing = [q for q in general_q if is_school_bounty_quest(q)]
        else:
            existing = [q for q in general_q if not is_school_bounty_quest(q)]
        if len(existing) >= 3:
            return existing
    else:
        # Clear stale unaccepted bounties matching ONLY the active board_scope so scopes stay isolated
        def _clear_stale_scoped_bounties():
            if not is_student:
                cleanup_stale_adult_school_bounties(session_id, session=session)
            with db.get_conn() as conn:
                stale_rows = conn.execute(
                    "SELECT quest_id, quest_type, title, objective, quest_notes FROM quests WHERE session_id=? AND status='Available' AND (quest_id LIKE 'BNT-%' AND quest_id NOT LIKE 'BNT-FLW-%') AND quest_id NOT LIKE 'COMM-%' AND (quest_notes IS NULL OR (quest_notes NOT LIKE 'faction:%' AND quest_notes NOT LIKE '%commission:%' AND quest_notes NOT LIKE '%followup_to:%'))",
                    (session_id,)
                ).fetchall()
                stale_qids = [
                    r["quest_id"]
                    for r in stale_rows
                    if r and r["quest_id"] and (is_school_bounty_quest(dict(r)) == (effective_scope == "school"))
                ]
                if stale_qids:
                    q_ph = ",".join("?" for _ in stale_qids)
                    conn.execute(f"DELETE FROM quest_waypoints WHERE session_id=? AND quest_id IN ({q_ph})", [session_id] + stale_qids)
                    conn.execute(f"DELETE FROM quest_dossiers WHERE session_id=? AND quest_id IN ({q_ph})", [session_id] + stale_qids)
                    conn.execute(f"DELETE FROM quests WHERE session_id=? AND quest_id IN ({q_ph})", [session_id] + stale_qids)
            if effective_scope != "school":
                try:
                    build_consequence_followup_bounty(session_id, session=session)
                except Exception:
                    pass
        await db.adb(_clear_stale_scoped_bounties)


    scen_block = _scenario_block(session)
    loc = session.get("current_location", "the local hub")

    from game_engine.prompts.prompt_layout import build_side_channel_language_directive
    bounty_lang_dir = build_side_channel_language_directive(
        session,
        text_fields=("title", "objective", "required_item", "reward_item", "waypoints[].stage_label"),
        preserve_fields=("quest_type", "client_npc", "client_location", "waypoints[].target_location", "waypoints[].target_npc", "waypoints[].completion_trigger"),
        style="narrative",
    )
    b_season_val = None
    b_weather_val = None
    try:
        from mechanics.system.calendar_context import resolve_session_festival_context
        from mechanics.world.calendar import normalize_season_length, resolve_current_weather

        _f_ctx_b = await db.adb(resolve_session_festival_context, session_id, session, include_birthdays=False)
        if isinstance(_f_ctx_b, dict) and not _f_ctx_b.get("is_temporal_stasis"):
            b_season_val = str((_f_ctx_b.get("calendar_date") or {}).get("season") or "spring")
            _w_res_b = resolve_current_weather(
                session_id,
                int(session.get("current_day") or 1),
                int(480 if session.get("current_minute") is None else session.get("current_minute")),
                season_length=normalize_season_length(session.get("season_length")),
                calendar_state=session.get("calendar_state") or session.get("calendar_state_json"),
                scenario_key=str(scen_key or "fantasy"),
            )
            b_weather_val = str(((_w_res_b.get("active") if isinstance(_w_res_b.get("active"), dict) else {}) or {}).get("archetype") or "clear")
    except Exception:
        b_season_val = None
        b_weather_val = None
    system_prompt = build_bounty_system_prompt(scen_key, season=b_season_val, weather_archetype=b_weather_val)
    if bounty_lang_dir:
        system_prompt = f"{system_prompt}\n\n{bounty_lang_dir}"

    school_hints = ""
    if effective_scope == "school" and is_student:
        from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
        roster = ensure_school_directory_exists(session)
        if roster:
            seniors = [c for c in roster if c.get("grade") == "Senior"]
            juniors = [c for c in roster if c.get("grade") == "Junior"]
            under = [c for c in roster if c.get("grade") in ("Sophomore", "Freshman")]
            faculty = [c for c in roster if c.get("grade") == "Faculty"]

            sample = []
            if seniors: sample.append(seniors[(session_id + 1) % len(seniors)])
            if juniors: sample.append(juniors[(session_id + 2) % len(juniors)])
            if under: sample.append(under[(session_id + 3) % len(under)])
            if faculty: sample.append(faculty[(session_id + 4) % len(faculty)])

            student_lines = [
                f"- {c['name']} [{c.get('grade')}] ({c.get('role')} | Club: {c.get('club')}) — Stationed at: {c.get('primary_facility')}"
                for c in sample
            ]
            school_hints = (
                "\nCAMPUS DIRECTORY & GRADE HIERARCHY COMMISSIONS:\n"
                "You MUST ground these 3 campus requests in the school's actual student directory and grade dynamics:\n"
                + "\n".join(student_lines) + "\n"
                "- Ensure requests reflect grade dynamics across diverse aspects of campus life: e.g. an Upperclassman (Senior) delegating council/varsity responsibilities or club leadership, a Junior classmate requesting club showdown support, gossip investigation, or study pacts, an Underclassman (Freshman/Sophomore) asking for guidance or protection from upperclassmen, or a Faculty teacher offering extra credit or disciplinary tasks.\n"
                "- Each request MUST use a DIFFERENT scenario archetype (e.g. Gossip Control, Club Showdown, Exam Heist, Secret Admirer, Academic Rescue, Matchmaking, Campus Infiltration) — do NOT make all 3 requests the same archetype!\n"
                "- MULTI-LOCATION CAMPUS TRAVEL: Use real school facilities to create multi-stage journeys across facilities! For example: Meet Student A at Classroom 3-B (Stage 1) -> Deliver secret note to Senior B at Student Council Office (Stage 2) -> Return to Classroom 3-B to report back (Stage 3).\n"
            )

    loc_hints = ""
    candidate_locations = []
    _curr_bnt_realm = _get_session_curr_realm_id(session_id)
    from mechanics.world.locations import get_discovered_primary_locations, get_session_school_name
    zones_dict = get_discovered_primary_locations(session_id, scen_key)
    if scenario_data.is_anomalous_incursions_scenario(scen_key) and effective_scope != "school":
        candidate_locations = _collect_anomalous_bounty_candidate_locations(session_id, scen_key)
    if not candidate_locations:
        for z, prims in zones_dict.items():
            for p in prims:
                candidate_locations.append(f"{z} -> {p}")
    if _curr_bnt_realm:
        _scoped_cands = _filter_locs_by_realm(session_id, candidate_locations, _curr_bnt_realm)
        if _scoped_cands:
            candidate_locations = _scoped_cands

    if effective_scope == "school" and is_student:
        school_zone = get_session_school_name(session_id, scen_key) or "Main Academy Campus"
        athletics_zone = next((z for z in zones_dict if any(w in z.lower() for w in ["athletics", "grounds", "sports"])), "School Grounds & Athletics")
        commons_zone = next((z for z in zones_dict if any(w in z.lower() for w in ["commons", "plaza", "dining"])), "Student Commons & Central Plaza")
        arts_zone = next((z for z in zones_dict if any(w in z.lower() for w in ["cultural arts", "student union", "arts & union"])), "Cultural Arts & Student Union")
        abandoned_zone = next((z for z in zones_dict if any(w in z.lower() for w in ["abandoned", "old campus", "clock tower"])), "Abandoned Old Campus Building")

        # 1. Academic Wing
        academic_facilities = [
            f for f in zones_dict.get(school_zone, ["Homeroom Classroom", "School Library", "Chemistry & Science Lab", "School Rooftop", "Entrance Foyer & Shoe Lockers"])
            if f not in ("Science Wing", "Administration Wing", "Academic Wing", "East Wing")
        ]
        # 2. Athletics Complex
        athletics_facilities = zones_dict.get(athletics_zone, ["Main Gymnasium", "Athletic Field", "Swimming Pool Facility", "Martial Arts Dojo", "Behind Gym Storage Sheds"])
        # 3. Student Commons & Dining
        commons_facilities = zones_dict.get(commons_zone, ["Central Courtyard", "Campus Dining Hall & Cafeteria", "Vending Machine Pavilion", "Botanical Glasshouse"])
        # 4. Cultural Arts & Student Union
        arts_facilities = zones_dict.get(arts_zone, ["Student Council Office", "School Auditorium Stage", "Music Wing Rehearsal Hall", "Fine Arts Studio", "Campus Media & Broadcasting Room", "Student Clubroom Corridor"])
        # 5. Abandoned Old Campus
        _ahs_old = scenario_data.is_anomalous_high_school_scenario(scen_key)
        abandoned_facilities = zones_dict.get(abandoned_zone, ["Decaying Clock Tower", "Dusty Annex Clockwork Archive" if _ahs_old else "Old Storage Room 3-B", "Derelict Old Gymnasium", "Boarded Old Infirmary"])

        # 6. Commercial hangout & shopping spots
        commercial_zone = next((z for z in zones_dict if any(w in z.lower() for w in ["commercial", "strip", "market", "shops", "district"])), "Komorebi Commercial Strip")
        commercial_places = zones_dict.get(commercial_zone, ["Café Monolith", "Chrono-Quest Arcade", "Convenience Store", "Karaoke Lounge", "Vintage Bookstore"])

        # 7. Town / residential & parks
        residential_zone = next((z for z in zones_dict if any(w in z.lower() for w in ["residential", "town", "neighborhood"])), "Sakura Hill Residential Town")
        residential_places = [p for p in zones_dict.get(residential_zone, ["Greenwood Gardens"]) if "room" not in p.lower() and "house" not in p.lower()]
        if not residential_places:
            residential_places = ["Greenwood Gardens"]

        # 8. Off-campus nature & outings
        mystery_places = []
        for z, prims in zones_dict.items():
            if z not in (school_zone, athletics_zone, commons_zone, arts_zone, abandoned_zone, commercial_zone, residential_zone) and not any(w in z.lower() for w in ["anderson", "bedroom"]):
                for p in prims[:2]:
                    mystery_places.append(f"'{z} ➔ {p}'")
        if not mystery_places:
            mystery_places = [
                f"'Minami Coastal Pier & Bay ➔ Sandy Beach & Coastline'",
                f"'Mount Tsukimi Recreational Park ➔ Mountain Lake Pier'"
            ]

        academic_str = ", ".join(f"'{school_zone} ➔ {f}'" for f in academic_facilities[:6])
        athletics_str = ", ".join(f"'{athletics_zone} ➔ {f}'" for f in athletics_facilities[:5])
        commons_str = ", ".join(f"'{commons_zone} ➔ {f}'" for f in commons_facilities[:4])
        arts_str = ", ".join(f"'{arts_zone} ➔ {f}'" for f in arts_facilities[:5])
        abandoned_str = ", ".join(f"'{abandoned_zone} ➔ {f}'" for f in abandoned_facilities[:4])
        commercial_str = ", ".join(f"'{commercial_zone} ➔ {f}'" for f in commercial_places[:5])
        residential_str = ", ".join(f"'{residential_zone} ➔ {f}'" for f in residential_places[:3])
        mystery_str = ", ".join(mystery_places[:4])

        school_hints += (
            f"\nVALID REGIONAL DESTINATIONS FOR WAYPOINTS:\n"
            f"- School Campus (Academic Wing): {academic_str}\n"
            f"- School Grounds & Athletics Complex: {athletics_str}\n"
            f"- Student Commons & Campus Dining: {commons_str}\n"
            f"- Cultural Arts & Student Union: {arts_str}\n"
            f"- Abandoned Old Campus Building: {abandoned_str}\n"
            f"- Town & Commercial Hangouts: {commercial_str}\n"
            f"- Residential & Parks: {residential_str}\n"
            f"- Off-Campus Nature & Outings: {mystery_str}\n\n"
            f"APPROPRIATE NARRATIVE REASONS & OBJECTIVES FOR TARGETING WIDER AREAS:\n"
            f"Bounty requests MUST NOT be restricted to classrooms — student life extends across the entire district! Ground student requests with believable motivations:\n"
            f"1. Commercial Hangouts (Café, Arcade, Convenience Store, Karaoke, Bookstore):\n"
            f"   - Study Fuel & Sugar Runs: Buying specialty matcha lattes or pastries from Café Monolith to power an all-night cram session or appease a stressed student council member.\n"
            f"   - Arcade Rivalries & Favors: Helping an unconfident classmate win a rare crane machine plushie for their crush, or challenging a rival school's gaming champ at Chrono-Quest Arcade.\n"
            f"   - Supply Runs & Festival Prep: Running to the Convenience Store or Bookstore to buy emergency poster markers, snacks, or reference books for club activities.\n"
            f"   - Discretion & Gossip: Holding secret meetups in a Karaoke Lounge booth or café corner to trade sensitive rumors away from teachers and disciplinary prefects.\n"
            f"2. Athletics & Outdoor Grounds:\n"
            f"   - Varsity Scouting & Equipment: Infiltrating the opposing team's practice at the Main Gymnasium, retrieving a forgotten playbook from the field bleachers, or pool training bets.\n"
            f"   - Courtyard Meetups: Meeting discreetly under the cherry tree in the Central Courtyard for notes, lunch pacts, or confidential club recruitment.\n"
            f"3. Residential Town & Parks:\n"
            f"   - Park Study & Confessions: Meeting at the Greenwood Gardens gazebo/benches for tranquil tutoring or heartfelt confessions away from campus gossip.\n"
            f"   - Off-Campus Errands: Returning a classmate's lost notebook, jacket, or study notes to their neighborhood after school.\n"
            f"4. Off-Campus Mystery, Dares & Outings:\n"
            f"   - Occult Club Dares: Investigating an urban legend or retrieving an old relic from the Abandoned Old Campus Building on a dare.\n"
            f"   - Nature & Biology Projects: Collecting water/sand samples at Minami Coastal Beach or cataloging flora on Mount Tsukimi.\n\n"
            f"- STRICT RULE: 'target_location' MUST use 'Zone ➔ Primary Place' format (or 'Zone -> Primary Place') from the valid regional destinations above.\n"
            f"- STRICTLY FORBIDDEN: NEVER invent intermediate wings like 'Administration Wing'! Always use '{school_zone} ➔ Student Council Office', NOT '{school_zone} ➔ Administration Wing ➔ Student Council Office'.\n"
        )
    elif candidate_locations:
        loc_hints = "\nAvailable Regional Locations for Waypoints (current realm):\n" + "\n".join(f"- {l}" for l in candidate_locations[:8]) + "\n"
        loc_hints += _build_cross_realm_expedition_hints(session_id, _curr_bnt_realm)

    is_anom = scenario_data.is_anomalous_incursions_scenario(scen_key)
    anom_hints = ""
    if is_anom and effective_scope != "school":
        pref_archs = ", ".join(ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS["freelance_app"])
        anom_hints = (
            f"\nFREELANCE ANOMALY DISPATCH APP RULES:\n"
            f"- Prioritize civilian & freelance containment commissions from these archetypes: {pref_archs}.\n"
            f"- NEVER use numeric threat grades (e.g. never say 'Grade-4').\n"
        )

    user_prompt = (
        f"{scen_block}\n"
        f"Location: {loc}\n"
        f"{school_hints}\n"
        f"{anom_hints}\n"
        f"{loc_hints}\n"
        f"Generate 3 dynamic bounties for the local notice board.\n"
        f"Respond with JSON matching exactly this schema:\n{BOUNTY_BOARD_SCHEMA}"
    )

    bounties_raw = []
    try:
        result = await call_llm_json(system_prompt, user_prompt, temperature=0.8,
                                      is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True)
        bounties_raw = _extract_bounties_list(result)
    except Exception as _bnt_err:
        log.warning("Dynamic notice board LLM generation failed: %s. Using fallback.", _bnt_err)
        bounties_raw = []

    if not bounties_raw:
        if effective_scope == "school" and is_student:
            bounties_raw = [
                {
                    "quest_type": "Academic Rescue",
                    "title": "Study Notes Delivery",
                    "objective": "Deliver cram-session biology notes to a classmate before fifth period.",
                    "reward_xp": 120,
                    "reward_gold": 30,
                    "reward_item": "Study Highlighter",
                    "waypoints": [
                        {"stage_index": 1, "stage_label": "Pick up notes from homeroom desk", "target_location": loc, "completion_trigger": "action"}
                    ]
                },
                {
                    "quest_type": "Campus Errand",
                    "title": "Cafeteria Snack Courier",
                    "objective": "Rush to grab seasonal matcha pastries and drinks for the student council.",
                    "reward_xp": 100,
                    "reward_gold": 25,
                    "reward_item": "Matcha Snack Box",
                    "waypoints": [
                        {"stage_index": 1, "stage_label": "Secure order at the dining pavilion", "target_location": loc, "completion_trigger": "action"}
                    ]
                },
                {
                    "quest_type": "Gossip Control",
                    "title": "Lost Archive Key",
                    "objective": "Inquire quietly near the courtyard to recover a misplaced clubroom key.",
                    "reward_xp": 140,
                    "reward_gold": 40,
                    "reward_item": "Club Token",
                    "waypoints": [
                        {"stage_index": 1, "stage_label": "Search the courtyard benches", "target_location": loc, "completion_trigger": "skill_check"}
                    ]
                }
            ]
        elif is_anom:
            bounties_raw = _build_anomalous_fallback_bounties(
                session_id=session_id,
                board_key="freelance_app",
                default_loc=loc,
                candidate_locations=candidate_locations,
            )
        else:
            bounties_raw = [
                {
                    "quest_type": "Courier Commission",
                    "title": "Urgent Supply Courier",
                    "objective": "Deliver essential medical supplies to the nearby outpost depot.",
                    "reward_xp": 120,
                    "reward_gold": 35,
                    "reward_item": "Courier Canteen",
                    "waypoints": [
                        {"stage_index": 1, "stage_label": "Deliver package safely", "target_location": loc, "completion_trigger": "action"}
                    ]
                },
                {
                    "quest_type": "Perimeter Patrol",
                    "title": "District Scout Task",
                    "objective": "Survey the local sector boundaries for signs of anomalous interference.",
                    "reward_xp": 130,
                    "reward_gold": 40,
                    "reward_item": "Scout Scope",
                    "waypoints": [
                        {"stage_index": 1, "stage_label": "Patrol checkpoint", "target_location": loc, "completion_trigger": "skill_check"}
                    ]
                },
                {
                    "quest_type": "Contract Gig",
                    "title": "Discreet Information Drop",
                    "objective": "Leave an encoded tracking slate at the designated dead-drop receptacle.",
                    "reward_xp": 150,
                    "reward_gold": 45,
                    "reward_item": "",
                    "waypoints": [
                        {"stage_index": 1, "stage_label": "Deposit slate into container", "target_location": loc, "completion_trigger": "action"}
                    ]
                }
            ]

    def _save_bounties_sync(raw_list):
        from mechanics.world.locations import clean_narrative_location_arrows, parse_tiered_location
        from game_engine.quests.quest_lifecycle import sanitize_dossier_prose
        for idx, b in enumerate(raw_list):
            if not isinstance(b, dict):
                continue
            raw_title = b.get("title") or b.get("name") or b.get("quest_title")
            if not raw_title or not str(raw_title).strip():
                continue
            b_id = f"BNT-{uuid.uuid4().hex[:8].upper()}"
            q_type = str(b.get("quest_type", "Side Bounty"))
            raw_obj = b.get("objective") or b.get("description") or b.get("goal") or "Complete the bounty task."
            obj_text = truncate_display_text(sanitize_dossier_prose(clean_narrative_location_arrows(str(raw_obj))), DISPLAY_DESC_MAX_LEN)
            title_text = truncate_display_text(sanitize_dossier_prose(clean_narrative_location_arrows(str(raw_title))), DISPLAY_TITLE_MAX_LEN)

            from mechanics.narrative.quests.blueprints import get_blueprint_for_archetype, infer_required_item_and_count_from_text, roll_quest_deadline
            blueprint_id = get_blueprint_for_archetype(q_type, obj_text)
            lazy_seed_bounty_target_zone(
                session_id,
                str(b.get("client_location") or loc or ""),
                str(scen_key or "fantasy"),
            )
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

            if effective_scope == "school":
                q_notes_gen = "board_source:campus_general"
            else:
                q_notes_gen = "board_source:freelance_app"
            _spirit_fid = str(b.get("faction_id") or "").strip()
            if _spirit_fid in ("faction_spirit_kitsune", "faction_spirit_bunian"):
                _spirit_rep = _safe_bounty_int(b.get("faction_rep_reward"), 12)
                q_notes_gen = f"{q_notes_gen}|faction:{_spirit_fid}|rep_reward:{_spirit_rep}"
            if is_anom and effective_scope != "school":
                from mechanics.world.anomalies.anomaly_engine import generate_anomaly_blueprint, serialize_blueprint_note
                wiretap_gen = _should_wiretap_reveal_dossier(session_id, "freelance_app")
                is_nh_b = ("non-hostile" in str(q_type or "").lower() or bool(b.get("non_hostile_temperament")))
                bp_b = b.get("anomaly_blueprint")
                if not isinstance(bp_b, dict):
                    bp_b = generate_anomaly_blueprint(
                        session_id=session_id,
                        location_str=loc,
                        disposition="non_hostile" if is_nh_b else "hostile",
                        seed_key=b_id,
                        scen_key=str(scen_key or "anomalous_incursions"),
                    )
                if wiretap_gen:
                    from mechanics.world.folklore.folklore_mechanics import unmask_blueprint_disguise
                    bp_b, _ = unmask_blueprint_disguise(bp_b)
                if is_nh_b:
                    from mechanics.world.events.anomalous import get_non_hostile_entity_temperament, extract_non_hostile_entity_name
                    from mechanics.world.folklore.folklore_mechanics import get_public_anomaly_name
                    nh_t = str(b.get("non_hostile_temperament") or bp_b.get("temperament") or get_non_hostile_entity_temperament(seed_key=b_id))
                    nh_e = str(b.get("entity_name") or get_public_anomaly_name(bp_b, dossier_revealed=wiretap_gen, fallback="") or extract_non_hostile_entity_name({"title": title_text, "objective": obj_text}))
                    q_notes_gen = f"{q_notes_gen}|non_hostile_temperament:{nh_t}|entity_name:{nh_e}"
                d_flag = 1 if wiretap_gen else 0
                q_notes_gen = f"{q_notes_gen}|dossier_revealed:{d_flag}|{serialize_blueprint_note(bp_b)}"

            from mechanics.narrative.scene.dossier_compiler import compile_bounty_pitch_stub
            from mechanics.narrative.quests.quest_engines import resolve_quest_engine
            _eng_b = resolve_quest_engine(q_type, obj_text)["engine"]
            db.upsert_quest(
                session_id=session_id,
                quest_id=b_id,
                quest_type=q_type,
                title=title_text,
                objective=obj_text,
                progress=f"0/{req_count} {req_item} Collected" if (blueprint_id == "ACQUISITION" and req_item) else "0/1 Target Sighted",
                current_clues="",
                status="Available",
                reward_xp=_safe_bounty_int(b.get("reward_xp"), 120),
                reward_gold=_safe_bounty_int(b.get("reward_gold"), 35),
                reward_stat_points=0,
                reward_item=str(b.get("reward_item", "") or "").strip()[:DISPLAY_TITLE_MAX_LEN].rstrip(),
                quest_notes=q_notes_gen,
                blueprint_id=blueprint_id,
                client_npc=client_npc,
                client_location=client_loc,
                required_item=req_item,
                required_item_count=req_count,
                deadline_day=d_day,
                deadline_minute=d_min,
                engine=_eng_b,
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
                reward_gold=_safe_bounty_int(b.get("reward_gold"), 35),
                reward_xp=_safe_bounty_int(b.get("reward_xp"), 120),
                reward_item=str(b.get("reward_item", "") or "").strip()[:DISPLAY_TITLE_MAX_LEN].rstrip(),
                deadline_day=d_day,
                deadline_minute=d_min,
                scen_key=scen_key,
            )

            # Persist waypoints for this bounty
            from mechanics.world.waypoints import ensure_multi_stage_waypoints
            raw_waypoints = b.get("waypoints") or []
            sec_loc = candidate_locations[1] if len(candidate_locations) > 1 else ""
            tert_loc = candidate_locations[2] if len(candidate_locations) > 2 else ""
            validated_wps = ensure_multi_stage_waypoints(
                raw_waypoints,
                default_loc=loc,
                archetype=q_type,
                secondary_loc=sec_loc,
                tertiary_loc=tert_loc,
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
                db.save_quest_waypoints(session_id=session_id, quest_id=b_id, waypoints=validated_wps, sub_obj_id=None)

        all_avail = _filter_general_bounties(db.get_session_quests(session_id, status="Available"))
        if effective_scope == "school":
            return [q for q in all_avail if is_school_bounty_quest(q)]
        return [q for q in all_avail if not is_school_bounty_quest(q)]

    return await db.adb(_save_bounties_sync, bounties_raw)


def _build_school_club_fallback_bounties(
    *,
    session_id: int,
    scen_key: str,
    faction: dict,
    default_loc: str,
    candidate_locations: list[str] | None = None,
    is_anom: bool = False,
    is_occult: bool = False,
) -> list[dict]:
    """Builds 3 school/social/turf club commissions (plus 1 low-tier occult investigation for Occult Club in Anomalous HS)."""
    from mechanics.world.locations import (
        format_clean_location_prose,
        get_discovered_primary_locations,
        get_session_school_name,
    )

    faction_name = str(faction.get("name") or "School Club").strip()
    fac_low = faction_name.lower()
    cat_low = str(faction.get("category") or faction.get("hierarchy_template") or "").strip().lower()
    zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
    school_zone = get_session_school_name(session_id, scen_key) or "Main Academy Campus"

    campus_cands: list[str] = []
    town_cands: list[str] = []
    for z, prims in zones_dict.items():
        z_low = str(z).lower()
        for p in (prims or []):
            full = f"{z} ➔ {p}"
            if z == school_zone or any(k in z_low for k in ("academy", "high school", "school campus", "institute")):
                campus_cands.append(full)
            else:
                town_cands.append(full)

    campus_tgt = next((c for c in campus_cands if c.lower() != default_loc.lower()), None) or f"{school_zone} ➔ Central Courtyard"
    town_tgt = next((c for c in town_cands if any(k in c.lower() for k in ("cafe", "café", "bookstore", "arcade", "convenience", "square"))), None) or (town_cands[0] if town_cands else campus_tgt)
    c_short = format_clean_location_prose(campus_tgt, include_zone=False)
    t_short = format_clean_location_prose(town_tgt, include_zone=False)
    hq_short = format_clean_location_prose(default_loc or faction_name, include_zone=False)

    if cat_low == "delinquents" or any(k in fac_low for k in ("delinquent", "gang", "brawler", "wildcat", "stray")):
        entries = [
            {
                "quest_type": "Turf Patrol",
                "title": f"{faction_name}: Perimeter Check",
                "objective": f"Sweep around {c_short} and make sure rival crews stay off {faction_name}'s turf.",
                "client_npc": f"{faction_name} Lookout",
                "client_location": default_loc,
                "reward_xp": 120,
                "reward_gold": 40,
                "reward_item": "Wrapped Knuckle Tape",
                "faction_rep_reward": 12,
                "waypoints": [{"stage_index": 1, "stage_label": f"Check turf boundary at {c_short}", "target_location": campus_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Supply Stash Run",
                "title": "Convenience Run for the Crew",
                "objective": f"Pick up canned coffee and bandages near {t_short} and bring them back to {hq_short}.",
                "client_npc": f"{faction_name} Quartermaster",
                "client_location": default_loc,
                "reward_xp": 110,
                "reward_gold": 35,
                "reward_item": "Black Coffee Pack",
                "faction_rep_reward": 10,
                "waypoints": [{"stage_index": 1, "stage_label": f"Pick up supplies near {t_short}", "target_location": town_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Rumor Watch",
                "title": "Intercept Rival Gossip",
                "objective": f"Keep an ear out near {c_short} for plans brewing among rival delinquents.",
                "client_npc": f"{faction_name} Second-in-Command",
                "client_location": default_loc,
                "reward_xp": 140,
                "reward_gold": 45,
                "reward_item": "Brass Zippo Lighter",
                "faction_rep_reward": 15,
                "waypoints": [{"stage_index": 1, "stage_label": f"Scout rumors at {c_short}", "target_location": campus_tgt, "completion_trigger": "skill_check"}],
            },
        ]
    elif cat_low == "nsfw_club" or "velvet" in fac_low:
        entries = [
            {
                "quest_type": "Salon Errand",
                "title": "Discreet Perfumery Pickup",
                "objective": f"Collect custom silk ribbons and scented oils near {t_short} without drawing hall monitors' attention.",
                "client_npc": f"{faction_name} Steward",
                "client_location": default_loc,
                "reward_xp": 120,
                "reward_gold": 45,
                "reward_item": "Velvet Silk Ribbon",
                "faction_rep_reward": 12,
                "waypoints": [{"stage_index": 1, "stage_label": f"Retrieve sealed parcel near {t_short}", "target_location": town_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Private Invitation",
                "title": "Deliver Wax-Sealed Invite",
                "objective": f"Slip a wax-sealed salon card to a vetted upperclassman near {c_short}.",
                "client_npc": f"{faction_name} Host",
                "client_location": default_loc,
                "reward_xp": 130,
                "reward_gold": 50,
                "reward_item": "Wax Seal Stamp",
                "faction_rep_reward": 14,
                "waypoints": [{"stage_index": 1, "stage_label": f"Hand off invitation near {c_short}", "target_location": campus_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Secret Favor",
                "title": "After-Hours Alibi Cover",
                "objective": f"Check the cellar approaches around {c_short} to ensure evening guests arrive undisturbed.",
                "client_npc": f"{faction_name} Confidant",
                "client_location": default_loc,
                "reward_xp": 140,
                "reward_gold": 55,
                "reward_item": "Amber Phial",
                "faction_rep_reward": 15,
                "waypoints": [{"stage_index": 1, "stage_label": f"Verify cellar approach around {c_short}", "target_location": campus_tgt, "completion_trigger": "skill_check"}],
            },
        ]
    elif "council" in fac_low:
        entries = [
            {
                "quest_type": "Student Governance",
                "title": "Collect Club Budget Petitions",
                "objective": f"Gather signed budget forms around {c_short} ahead of the Student Council review.",
                "client_npc": "Student Council Secretary",
                "client_location": default_loc,
                "reward_xp": 120,
                "reward_gold": 35,
                "reward_item": "Stamped Council Seal",
                "faction_rep_reward": 10,
                "waypoints": [{"stage_index": 1, "stage_label": f"Collect forms near {c_short}", "target_location": campus_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Campus Outreach",
                "title": "Print & Post Festival Notices",
                "objective": f"Pick up calligraphy supplies near {t_short} for upcoming student assembly announcements.",
                "client_npc": "Student Council Treasurer",
                "client_location": default_loc,
                "reward_xp": 115,
                "reward_gold": 40,
                "reward_item": "Archival Stationery Set",
                "faction_rep_reward": 12,
                "waypoints": [{"stage_index": 1, "stage_label": f"Pick up stationery at {t_short}", "target_location": town_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Disciplinary Mediation",
                "title": "Resolve Locker Hall Dispute",
                "objective": f"Mediate an inter-club room reservation clash near {c_short} cleanly.",
                "client_npc": "Student Council President",
                "client_location": default_loc,
                "reward_xp": 145,
                "reward_gold": 50,
                "reward_item": "Executive Hall Pass",
                "faction_rep_reward": 15,
                "waypoints": [{"stage_index": 1, "stage_label": f"Mediate near {c_short}", "target_location": campus_tgt, "completion_trigger": "skill_check"}],
            },
        ]
    elif is_occult:
        entries = [
            {
                "quest_type": "Campus Mystery",
                "title": "Seven Wonders Note Verification",
                "objective": f"Compare old yearbook margin notes near {c_short} against rumors heard on campus.",
                "client_npc": f"{faction_name} Archivist",
                "client_location": default_loc,
                "reward_xp": 125,
                "reward_gold": 35,
                "reward_item": "Pressed Tarot Card",
                "faction_rep_reward": 12,
                "waypoints": [{"stage_index": 1, "stage_label": f"Check archive notes at {c_short}", "target_location": campus_tgt, "completion_trigger": "skill_check"}],
            },
            {
                "quest_type": "Folklore Dare",
                "title": "Recover Missing Candle Ledger",
                "objective": f"Track down a borrowed folklore almanac near {t_short} before the evening club circle.",
                "client_npc": f"{faction_name} President",
                "client_location": default_loc,
                "reward_xp": 120,
                "reward_gold": 35,
                "reward_item": "Antique Brass Charm",
                "faction_rep_reward": 10,
                "waypoints": [{"stage_index": 1, "stage_label": f"Recover almanac near {t_short}", "target_location": town_tgt, "completion_trigger": "action"}],
            },
        ]
        if is_anom:
            campus_anom_cands = [
                c for c in (candidate_locations or [])
                if school_zone.lower() in c.lower() or any(k in c.lower() for k in ("abandoned", "clock tower", "academy", "rooftop", "infirmary"))
            ] or campus_cands or candidate_locations
            anom_one = _build_anomalous_fallback_bounties(
                session_id=session_id,
                board_key="freelance_app",
                default_loc=campus_tgt,
                candidate_locations=campus_anom_cands,
                faction_name=faction_name,
                seed_offset=sum(ord(ch) for ch in faction_name) + 7,
            )[:1]
            if anom_one:
                entries.extend(anom_one)
        if len(entries) < 3:
            entries.append({
                "quest_type": "Late-Night Dare",
                "title": "Midnight Bell Acoustic Test",
                "objective": f"Record eerie draft echoes near {c_short} and log findings for Room 3-B.",
                "client_npc": f"{faction_name} Investigator",
                "client_location": default_loc,
                "reward_xp": 140,
                "reward_gold": 45,
                "reward_item": "Tape Recorder Cassette",
                "faction_rep_reward": 15,
                "waypoints": [{"stage_index": 1, "stage_label": f"Investigate drafts near {c_short}", "target_location": campus_tgt, "completion_trigger": "skill_check"}],
            })
        return entries[:3]
    else:
        entries = [
            {
                "quest_type": "Club Prep",
                "title": f"{faction_name}: Showcase Prep",
                "objective": f"Deliver rehearsal schedules and gear requisitions across {c_short}.",
                "client_npc": f"{faction_name} Officer",
                "client_location": default_loc,
                "reward_xp": 120,
                "reward_gold": 35,
                "reward_item": "Club Activity Pass",
                "faction_rep_reward": 10,
                "waypoints": [{"stage_index": 1, "stage_label": f"Deliver schedules at {c_short}", "target_location": campus_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Supply Courier",
                "title": f"Equipment Run for {faction_name}",
                "objective": f"Pick up fresh spare parts, snacks, and posters near {t_short} for {hq_short}.",
                "client_npc": f"{faction_name} Manager",
                "client_location": default_loc,
                "reward_xp": 115,
                "reward_gold": 35,
                "reward_item": "Club Supply Kit",
                "faction_rep_reward": 12,
                "waypoints": [{"stage_index": 1, "stage_label": f"Collect gear near {t_short}", "target_location": town_tgt, "completion_trigger": "action"}],
            },
            {
                "quest_type": "Member Recruitment",
                "title": f"Recruit New Blood for {faction_name}",
                "objective": f"Pitch club sign-ups to interested students hanging around {c_short}.",
                "client_npc": f"{faction_name} Captain",
                "client_location": default_loc,
                "reward_xp": 140,
                "reward_gold": 45,
                "reward_item": "Enamel Club Pin",
                "faction_rep_reward": 15,
                "waypoints": [{"stage_index": 1, "stage_label": f"Recruit students at {c_short}", "target_location": campus_tgt, "completion_trigger": "skill_check"}],
            },
        ]
    return entries
