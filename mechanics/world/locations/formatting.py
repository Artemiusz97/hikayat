from __future__ import annotations
from .constants import *
import json
import re
from typing import Any, Dict, List, Mapping
import db
from content import scenario_data
from .seeds import *
from .seeds import build_node_props_index, slugify_location

def _is_npc_aware_of_secret_residue(
    npc: Any,
    *,
    participants_low: set[str],
    origin_nid_low: str,
    curr_nid_low: str,
    by_holder: dict[str, list[dict[str, Any]]],
    facts_by_key: dict[str, dict[str, Any]],
) -> bool:
    if not isinstance(npc, dict):
        return True
    aliases = {
        str(npc.get(f) or "").strip().lower()
        for f in ("name", "npc_id", "person_key", "npc_key")
        if str(npc.get(f) or "").strip()
    }
    if not aliases or "player" in aliases:
        return True
    if aliases & participants_low:
        return True
    target_locs = {x for x in (origin_nid_low, curr_nid_low) if x}
    for alias in aliases:
        for kr in (by_holder.get(alias) or ()):
            if str(kr.get("containment_state") or "").strip().lower() == "wiped":
                continue
            fact = facts_by_key.get(str(kr.get("fact_key") or "")) or {}
            if str(fact.get("category") or "").strip().lower() not in ("affair", "crime", "secret"):
                continue
            f_loc = str(fact.get("location_node_id") or "").strip().lower()
            if not f_loc or f_loc in target_locs:
                return True
    return False


def build_node_sensory_and_memory_block(
    session_id: int,
    curr_node: dict,
    current_day: int,
    current_minute: int,
    scen_key: str = "",
    *,
    present_npcs: list | None = None,
    session: dict | None = None,
) -> str:
    """Synthesizes indoor/outdoor time-of-day lighting, acoustics, curfew tension, and persistent room memory."""
    from mechanics.characters.rosters.origin_mode import is_adult_ahs_operative_fail_closed
    from mechanics.world.presence.schedules import get_time_block_key
    from mechanics.world.locations.access_gate import is_curfew_active, get_node_effective_access_info
    from mechanics.world.presence.world_schedule import (
        is_abandoned_school_node,
        is_high_school_setting,
        is_university_node_or_location,
        is_weekend,
    )

    sess_row: dict | None = dict(session) if isinstance(session, dict) else None
    if sess_row is None and session_id:
        try:
            sess_row = db.get_session_meta(session_id)
        except Exception:
            sess_row = None
    if not scen_key:
        scen_key = str((sess_row or {}).get("scenario") or "high_school_drama")

    is_hs = is_high_school_setting(scen_key)
    is_adult_ahs = is_adult_ahs_operative_fail_closed(sess_row, session_id=session_id, scen_key=scen_key)
    is_anomalous_scen = (
        scenario_data.is_anomalous_incursions_scenario(scen_key)
        or scenario_data.is_anomalous_high_school_scenario(scen_key)
    )
    is_gore_scen = scenario_data.is_gore_scenario(scen_key)
    safe_min = int(current_minute or 0) % 1440
    time_block = get_time_block_key(current_minute)
    is_enc = int(curr_node.get("is_enclosed", 1))
    is_academic = curr_node.get("category") == "academic"
    curr_nid = str(curr_node.get("node_id") or "")
    has_db_node = bool(session_id and curr_nid and db.get_world_node(session_id, curr_nid))
    parent_node = (
        db.get_world_node(session_id, curr_node["parent_id"])
        if (session_id and curr_node.get("parent_id"))
        else None
    )
    is_abandoned_wing = is_abandoned_school_node(curr_node, parent_node)
    is_uni_node = is_university_node_or_location(curr_node, parent_node)
    access_info = get_node_effective_access_info(
        session_id,
        curr_nid,
        current_day=current_day,
        current_minute=current_minute,
        scen_key=scen_key,
        session=sess_row,
    )
    _breach_or_open = bool(
        has_db_node
        and (
            access_info.get("schedule_reason_code") == "after_hours_anomaly_breach"
            or (
                access_info.get("is_unlocked")
                and not access_info.get("curfew_active")
                and access_info.get("status_badge") != "Open"
            )
        )
    )
    is_after_hours_campus = (
        is_hs
        and is_academic
        and not is_abandoned_wing
        and not is_uni_node
        and not is_adult_ahs
        and not _breach_or_open
        and (safe_min >= 1200 or safe_min < 420)
    )
    is_weekend_day = is_weekend(current_day)
    node_probe = f"{curr_node.get('node_id', '')} {curr_node.get('name', '')} {curr_node.get('parent_id', '')}".lower()
    is_theme_park = is_anomalous_scen and any(
        k in node_probe for k in ("zone_theme_park", "loc_theme_park", "theme park", "amusement resort", "loc_tp_")
    )
    is_tp_anomalous_shift = is_theme_park and (safe_min >= 1320 or safe_min < 480)
    is_tp_witching_peak = is_tp_anomalous_shift and (0 <= safe_min < 180)

    from mechanics.world.anomalies.sites.catalog import (
        THEME_PARK_EPICENTER_IDS,
        THEME_PARK_SITE_ID,
        get_anomalous_site_spec,
        is_site_dormant_by_schedule,
        is_site_pacified,
        resolve_anomalous_site,
    )
    anom_spec = resolve_anomalous_site(curr_node=curr_node) if is_anomalous_scen else None

    # Time-of-day sensory profiles (respecting 20:00-07:00 campus lockdown, weekend quiet, & 22:00 Theme Park Anomalous Shift)
    if is_tp_anomalous_shift:
        lighting = (
            "Warped violet-magenta carnival neon and impossible mirror reflections pulsing through stagnant mist"
            if is_enc
            else "Flickering midway bulbs bleeding unnatural violet static into coastal night fog"
        )
        acoustics = (
            "Distorted, backward-looping calliope melodies and glass-chime echoes with zero civilian chatter"
            if is_enc
            else "Creaking phantom roller-coaster tracks, reversed carousel organ notes, and ozone hum"
        )
    elif is_after_hours_campus:
        lighting = "Darkened interior illuminated only by pale moonlight or dim dawn light through glass and security fixtures" if is_enc else "Quiet campus grounds under dim twilight or pale early-dawn sky"
        acoustics = "Hushed, empty after-hours stillness where every whisper and footstep reverberates" if is_enc else "Still, deserted campus air and distant town hum"
    elif time_block == "morning":
        lighting = "Crisp morning sunlight slanting through window panes onto dust motes" if is_enc else "Cool, refreshing morning air under bright early daylight"
        if is_hs and is_academic and is_weekend_day:
            acoustics = "Quiet, empty weekend stillness with only distant practice sounds outside" if is_enc else "Peaceful weekend morning breeze with sparse club activity in the distance"
        else:
            acoustics = "Quiet morning murmur with rhythmic hallway footsteps in the distance" if is_enc else "Chirping birds and gentle breeze blowing across open paths"
    elif time_block == "lunch":
        lighting = "Bright midday illumination casting sharp shadows" if is_enc else "Warm overhead sun shining brightly"
        if is_hs and is_academic and is_weekend_day:
            acoustics = "Calm weekend midday quiet indoors" if is_enc else "Relaxed weekend midday breeze and distant athletic training"
        else:
            acoustics = "Lively laughter, chatter, and clatter of lunch trays echoing throughout" if is_enc else "Bustling social activity and pleasant midday breeze"
    elif time_block == "afternoon":
        lighting = "Warm afternoon light turning golden along polished floors" if is_enc else "Warm golden rays and lengthening afternoon shadows"
        acoustics = "Subtle hum of academic or club activities, turning pages, and focused dialogue" if is_enc else "Distant shouts from practice fields and rustling leaves"
    elif time_block == "evening":
        lighting = "Amber dusk glow outside fading into soft fluorescent corridor lighting" if is_enc else "Crimson-violet sunset twilight sky with streetlamps flickering on"
        acoustics = "Footsteps of late departures echoing in increasingly quiet spaces" if is_enc else "Cooling evening breeze and ambient dusk quiet"
    else:  # night
        lighting = "Darkened interior illuminated only by pale moonlight through glass or dim security fixtures" if is_enc else "Dark night sky under stars, quiet moonlight casting long deep shadows"
        acoustics = "Hushed, secretive acoustics where every whisper and footstep reverberates" if is_enc else "Nocturnal stillness, chilly night wind, and distant city hum"

    lines = [
        f"- Physical Environment & Atmosphere: {'Enclosed Interior' if is_enc else 'Open-Air Exterior'} | {lighting} | {acoustics}."
    ]
    detailed_props = get_detailed_node_props(session_id, curr_node.get("node_id", ""), scenario_key=scen_key)
    raw_room_atm = str(curr_node.get("atmosphere") or "").strip()
    is_room_node = str(curr_node.get("node_type") or "").upper() == "ROOM"
    room_sensory = ""
    if raw_room_atm and is_room_node:
        room_sensory = raw_room_atm
        if raw_room_atm.startswith("{"):
            try:
                parsed_atm = json.loads(raw_room_atm)
                room_sensory = str(parsed_atm.get("sensory") or "").strip()
            except Exception:
                room_sensory = ""
    if is_room_node and not room_sensory and detailed_props:
        sensory_props = [p["name"] for p in detailed_props if p.get("is_sensory")]
        hiding_props = [p["name"] for p in detailed_props if p.get("is_hiding_spot")]
        clue_props = [p["name"] for p in detailed_props if p.get("is_clue_container")]
        feat_names = (sensory_props + clue_props + hiding_props + [p["name"] for p in detailed_props])
        dedup_feats: list[str] = []
        for fn in feat_names:
            if fn and fn not in dedup_feats:
                dedup_feats.append(fn)
            if len(dedup_feats) >= 2:
                break
        if dedup_feats:
            amb_space = "sheltered interior" if is_enc else "open-air grounds"
            feat_phrase = " and ".join(dedup_feats)
            room_sensory = f"Quiet {time_block} texture across this {amb_space}, anchored by {feat_phrase}."
    if room_sensory and room_sensory not in lines[0]:
        lines.append(f"- Room Atmosphere & Sensory: {room_sensory}")

    if curr_nid:
        try:
            from .propagation import build_adjacent_acoustic_bleed_line
            bleed_line = build_adjacent_acoustic_bleed_line(
                int(session_id or 0),
                curr_nid,
                current_day=int(current_day or 1),
                current_minute=int(480 if current_minute is None else current_minute),
                scen_key=scen_key,
                session=sess_row,
            )
            if bleed_line:
                lines.append(f"- Adjacent Ambient Acoustics: {bleed_line}")
        except Exception:
            pass

    # Curfew & After-Hours Trespassing tension check
    c_start = curr_node.get("curfew_start_min")
    c_end = curr_node.get("curfew_end_min")
    _stair_breach_fallback = (
        not has_db_node
        and any(k in node_probe for k in ("loc_13th_stairwell", "sub_4th_floor_landing", "sub_mirror_washroom", "sub_13th_step"))
        and (safe_min >= 1200 or safe_min < 360)
    )
    _curfew_warranted = (
        bool(access_info.get("curfew_active") or access_info.get("is_trespassing"))
        if has_db_node
        else (
            (is_curfew_active(c_start, c_end, current_minute) or safe_min >= 1200 or safe_min < 420)
            and not _stair_breach_fallback
        )
    )
    if is_hs and is_abandoned_wing:
        lines.append(
            "- [ABANDONED SCHOOL BUILDING — UNRESTRICTED 24/7]: "
            "Nobody bothers to lock the doors or patrol this derelict wing. It remains accessible at all hours."
        )
    elif is_hs and is_academic and not is_uni_node and not is_adult_ahs and not _breach_or_open and _curfew_warranted:
        lines.append(
            "- [CAMPUS CURFEW & AFTER-HOURS TRESPASSING (20:00–07:00) — AFTER-HOURS TENSION]: "
            "All students and teachers have returned home, main corridor lights are dark, exterior doors are locked from the outside (exit remains unobstructed), "
            "and security footsteps echo down distant halls. Staying on campus during these hours is considered trespassing; maintain a hushed, illicit after-hours atmosphere."
        )
    elif is_tp_anomalous_shift:
        tp_spec = get_anomalous_site_spec(THEME_PARK_SITE_ID) or {}
        tp_base = str(tp_spec.get("base_horror_sensory") or (
            "The Theme Park & Amusement Resort has closed to the public at night and entered its Anomalous Shift; "
            "all mundane tourists and park staff are gone, rides turn on by themselves, and mirror reflections move independently."
        ))
        tp_line = f"- [THEME PARK ANOMALOUS SHIFT — CARNIVAL NIGHTMARE]: {tp_base}"
        if is_gore_scen and tp_spec.get("gore_horror_sensory"):
            tp_line += f" {tp_spec['gore_horror_sensory']}"
        if is_tp_witching_peak and tp_spec.get("witching_peak_sensory"):
            tp_line += f" {tp_spec['witching_peak_sensory']}"
        lines.append(tp_line)
        tp_rule = tp_spec.get("domain_rule") if isinstance(tp_spec.get("domain_rule"), dict) else {}
        if tp_rule.get("name") and tp_rule.get("hazard_cue"):
            lines.append(f"- [ACTIVE DOMAIN RULE — {tp_rule['name']}]: {tp_rule['hazard_cue']}")
    elif is_theme_park and 1290 <= safe_min < 1320:
        lines.append(
            "- [THEME PARK CLOSING WARNING — PRE-SHIFT EVACUATION]: "
            "Park loudspeakers broadcast final closing chimes urging families toward the exits before nightfall, "
            "while faint ozone static and flickering ride lights foreshadow the impending Anomalous Shift."
        )
    elif is_theme_park and curr_nid.lower() in THEME_PARK_EPICENTER_IDS:
        tp_spec = get_anomalous_site_spec(THEME_PARK_SITE_ID) or {}
        if tp_spec.get("daytime_cordon_sensory"):
            lines.append(f"- [CORDONED DURING PUBLIC HOURS — BUREAU WARNING]: {tp_spec['daytime_cordon_sensory']}")

    if is_anomalous_scen and anom_spec and anom_spec.get("site_type") != "theme_park_night":
        if is_site_dormant_by_schedule(anom_spec, scen_key=scen_key, current_minute=safe_min, node_id=curr_nid):
            lines.append(
                "- [ANOMALOUS SITE DORMANT (DAYTIME HOURS) — DUSTY STILLNESS]: "
                "Daylight keeps the site's darker spatial phenomenon dormant for now; only stale dust and faint chill linger along untouched masonry."
            )
        elif session_id and is_site_pacified(session_id, site_id=anom_spec["site_id"], node_id=curr_nid):
            pac_txt = str(anom_spec.get("pacified_sensory") or "The lethal anomaly has been contained into eerie quiet.")
            amb_txt = str((anom_spec.get("domain_rule") or {}).get("ambient_summary") or "").strip()
            lines.append(
                f"- [STABILIZED ANOMALOUS SITE — PERSISTENT AMBIENT EFFECT]: {pac_txt}"
                + (f" (Ambient Resonance: {amb_txt})" if amb_txt else "")
            )
        else:
            grade_r = str(anom_spec.get("threat_grade_roman") or "I")
            subgenre = str(anom_spec.get("horror_subgenre") or "Anomalous Hazard")
            sensory_txt = str(anom_spec.get("base_horror_sensory") or "")
            if is_gore_scen and anom_spec.get("gore_horror_sensory"):
                sensory_txt = f"{sensory_txt} {anom_spec['gore_horror_sensory']}".strip()
            lines.append(f"- [ANOMALOUS SITE HORROR — GRADE {grade_r} ({subgenre})]: {sensory_txt}")
            rule = anom_spec.get("domain_rule") if isinstance(anom_spec.get("domain_rule"), dict) else {}
            if rule.get("name") and rule.get("hazard_cue"):
                lines.append(f"- [ACTIVE DOMAIN RULE — {rule['name']}]: {rule['hazard_cue']}")

    # Room memory / scene residue check (with Z2 epistemic privacy guard when unaware NPCs are present)
    res_log = list(access_info.get("scene_residue_log") or [])
    fallback_residue = str(access_info.get("scene_residue") or "")
    if not res_log and fallback_residue:
        res_log = [{
            "text": fallback_residue,
            "is_secret_residue": any(tok in fallback_residue.lower() for tok in ("intimate encounter", "bypassed security")),
            "participants": [],
            "origin_node_id": "",
        }]

    curr_node_type = str(curr_node.get("node_type") or "").strip().upper()
    curr_nid_low = curr_nid.strip().lower()
    epistemic_matrix: dict[str, Any] = {}
    has_secret_entry = any(
        isinstance(m, dict)
        and (
            bool(m.get("is_secret_residue"))
            or any(tok in str(m.get("text") or "").lower() for tok in ("intimate encounter", "bypassed security"))
        )
        for m in res_log
    )
    if res_log and present_npcs and has_secret_entry and session_id:
        epistemic_matrix = db.preload_epistemic_matrix(session_id)

    by_holder = epistemic_matrix.get("by_holder") or {}
    facts_by_key = epistemic_matrix.get("facts_by_key") or {}
    visible_log: list[dict[str, Any]] = []
    guard_unaware_names: list[str] = []

    for m in res_log:
        if not isinstance(m, dict) or not m.get("text"):
            continue
        m_txt_low = str(m.get("text") or "").lower()
        is_secret_m = bool(m.get("is_secret_residue")) or any(
            tok in m_txt_low for tok in ("intimate encounter", "bypassed security")
        )
        origin_nid = str(m.get("origin_node_id") or "").strip().lower()
        if is_secret_m and present_npcs:
            parts_low = {str(p or "").strip().lower() for p in (m.get("participants") or ()) if str(p or "").strip()}
            unaware_here: list[str] = []
            for p_npc in present_npcs:
                if not isinstance(p_npc, dict):
                    continue
                p_name = str(p_npc.get("name") or "").strip()
                if not p_name:
                    continue
                if not _is_npc_aware_of_secret_residue(
                    p_npc,
                    participants_low=parts_low,
                    origin_nid_low=origin_nid,
                    curr_nid_low=curr_nid_low,
                    by_holder=by_holder,
                    facts_by_key=facts_by_key,
                ):
                    if p_name not in unaware_here:
                        unaware_here.append(p_name)

            if unaware_here and curr_node_type == "FACILITY" and (not origin_nid or origin_nid != curr_nid_low):
                continue
            for uname in unaware_here:
                if uname not in guard_unaware_names:
                    guard_unaware_names.append(uname)

        visible_log.append(m)

    if visible_log:
        lines.append("- PERSISTENT ROOM MEMORY (Past Moments Recorded in this Space):")
        for m in visible_log:
            lines.append(f"  * {m['text']}")
        if guard_unaware_names:
            lines.append(
                f"  * [EPISTEMIC PRIVACY GUARD]: Present NPC(s) ({', '.join(guard_unaware_names)}) "
                "were NOT part of and do NOT know about this private/illicit room memory—"
                "do NOT have them react to or reference it unless explicitly told."
            )
        lines.append("  (Subtly weave this history or emotional residue into your narration when relevant.)")

    if access_info.get("is_unlocked") and access_info.get("access_tier") in ("restricted", "private"):
        lines.append("- ACCESS PERMISSION: Door unlocked (access granted for this session/day).")

    try:
        from .residences import get_player_owned_or_starter_property_for_node
        owned_res = get_player_owned_or_starter_property_for_node(session_id, curr_node.get("node_id", ""))
        if owned_res:
            cat_meta = owned_res.get("catalog_entry") or {}
            qual_sensory = str(cat_meta.get("luxury_sensory") or cat_meta.get("description") or "").strip()
            if qual_sensory:
                lines.append(
                    f"- PRIVATE RESIDENCE AMBIENCE: Player's personal safe haven ({qual_sensory}). "
                    "Convey comfort and privacy through sensory prose only—never mention game numbers or bonuses."
                )
    except Exception:
        pass

    room_props = (
        [f"[{p['slug']}] {p['name']}" for p in detailed_props if p.get("name") and p.get("slug")]
        if detailed_props
        else [
            f"[{slugify_location(pn)}] {pn}"
            for pn in get_node_props(session_id, curr_node.get("node_id", ""), scenario_key=scen_key)
            if pn
        ]
    )
    if room_props:
        lines.append(f"- Room Props & Micro-Anchors (`[slug]` for `target_prop_slug` / `anchor_prop`): {', '.join(room_props)}.")
        lines.append(
            "- CLOSED-PROP GROUNDING: Ground all room furniture, fixtures, and NPC leaning/postures strictly in the listed Room Props & Micro-Anchors above. "
            "Do NOT invent out-of-venue architectural fixtures or machinery absent from this list (e.g., workbenches or industrial manifolds in a lobby/office)."
        )
        searched_props = [p["name"] for p in detailed_props if p.get("is_searched") or p.get("is_looted")]
        if searched_props:
            lines.append(f"- Previously Searched Props: {', '.join(searched_props)}.")
        disturbed_props = [p["name"] for p in detailed_props if p.get("disturbed")]
        if disturbed_props:
            lines.append(f"- Disturbed Props: {', '.join(disturbed_props)}.")

    return "\n".join(lines)


def format_llm_location_context(
    session_id: int,
    current_location_raw: str,
    scenario_key: str,
    char_name: str = "",
    *,
    present_npcs: list | None = None,
    ensure_seeded: bool = True,
) -> str:
    """Formats the location context string and real-time movement rules for the LLM prompt."""

    if not is_location_engine_enabled(scenario_key):

        return ""



    if ensure_seeded:
        ensure_session_locations_seeded(session_id, scenario_key, char_name=char_name)

    zone, primary, sub = parse_tiered_location(current_location_raw, scenario_key, session_id=session_id, char_name=char_name)

    formatted_current = format_tiered_location_string(zone, primary, sub)



    existing = db.get_session_locations(session_id)
    world_nodes = db.get_session_world_nodes(session_id) if hasattr(db, "get_session_world_nodes") else []
    nodes_by_id = {
        str(n.get("node_id") or ""): n
        for n in (world_nodes or [])
        if isinstance(n, dict) and str(n.get("node_id") or "")
    }
    session = db.get_session_meta(session_id) if session_id else None
    curr_node_id = session.get("current_node_id") if session else None
    if not curr_node_id and session_id and current_location_raw:
        curr_node_id = db.resolve_node_id_from_location(session_id, current_location_raw, prefer_facility=False)
    curr_node = nodes_by_id.get(str(curr_node_id or "")) or (
        db.get_world_node(session_id, curr_node_id) if (session_id and curr_node_id) else None
    )
    from .realms.hierarchy import format_tiered_location_in_memory
    from .room_tree import (
        CONTAINER_SPACE_ROLES,
        get_node_space_role,
        get_owning_unit_in_memory,
        get_room_depth_below_facility_in_memory,
        is_unit_interior_hidden,
    )
    if curr_node_id and nodes_by_id and get_room_depth_below_facility_in_memory(str(curr_node_id), nodes_by_id) >= 2:
        deep_fmt = format_tiered_location_in_memory(str(curr_node_id), nodes_by_id)
        if deep_fmt:
            formatted_current = deep_fmt

    zone_atm = ""
    fac_atm = ""

    # 1. First probe spatial graph world_nodes for explicit tier atmosphere
    for n in world_nodes:
        if n.get("node_type") == "ZONE" and n.get("name") == zone and n.get("atmosphere"):
            zone_atm = n.get("atmosphere")
        elif n.get("node_type") == "FACILITY" and n.get("name") == primary and n.get("atmosphere"):
            fac_atm = n.get("atmosphere")

    # 2. Fall back to session_locations rows
    if not fac_atm:
        for r in existing:
            if r.get("zone_name") == zone and r.get("primary_name") == primary and r.get("atmosphere"):
                fac_atm = r.get("atmosphere")
                break

    if not zone_atm:
        for r in existing:
            if r.get("zone_name") == zone and r.get("atmosphere"):
                zone_atm = r.get("atmosphere")
                break

    zone_data = parse_zone_environment_data(zone_atm)
    fac_data = parse_zone_environment_data(fac_atm)

    env_lines = []
    if zone_data.get("theme"):
        env_lines.append(f"- Zone Theme: {zone_data['theme']}")
    if fac_data.get("theme") and fac_data.get("theme") != zone_data.get("theme"):
        env_lines.append(f"- Facility Architecture & Theme: {fac_data['theme']}")

    fac_features = fac_data.get("features")
    zone_features = zone_data.get("features")
    if fac_features:
        env_lines.append(f"- Facility Features: {fac_features}")
    elif zone_features:
        env_lines.append(f"- Environmental Features: {zone_features}")

    fac_sensory = fac_data.get("sensory")
    zone_sensory = zone_data.get("sensory")
    if fac_sensory:
        env_lines.append(f"- Ambient Facility Atmosphere: {fac_sensory}")
    elif zone_sensory:
        env_lines.append(f"- Ambient Sensory: {zone_sensory}")

    env_text = ("\n" + "\n".join(env_lines)) if env_lines else ""



    arch_label, _ = get_location_archetype(primary, zone_name=zone, scen_key=scenario_key)



    has_school_campus = scenario_data.has_school_campus_mechanics(scenario_key)
    is_ahs_scen = scenario_data.is_anomalous_high_school_scenario(scenario_key)
    campus_name = get_session_school_name(session_id, scenario_key) if has_school_campus else ""
    athletics_name = get_session_athletics_complex_name(session_id, scenario_key) if has_school_campus else ""
    commons_name = get_session_student_commons_name(session_id, scenario_key) if has_school_campus else ""
    arts_name = get_session_cultural_arts_name(session_id, scenario_key) if has_school_campus else ""
    abandoned_name = get_session_abandoned_campus_name(session_id, scenario_key) if has_school_campus else ""
    comm_name = get_session_commercial_district_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""
    res_name = get_session_residential_neighborhood_name(session_id, scenario_key) if is_school_scenario(scenario_key) else ""

    district_lines = []
    if is_school_scenario(scenario_key):
        if campus_name:
            district_lines.append(f"- [Campus - Academic Wing & Entrance Gate]: '{campus_name}' (Classrooms, Homeroom, Teachers' Staff Room, Library, Chemistry Lab, Rooftop, Shoe Lockers & Main Gate)")
        if athletics_name:
            district_lines.append(f"- [Campus - Athletics Complex]: '{athletics_name}' (Main Gymnasium, 400m Running Track, Stadium Field, Swimming Pool Facility, Martial Arts Dojo, Behind Gym Sheds)")
        if commons_name:
            district_lines.append(f"- [Campus - Social Commons & Dining]: '{commons_name}' (Central Courtyard Fountain, Cherry Tree, Campus Dining Hall & Cafeteria, Vending Machine Pavilion, Botanical Glasshouse)")
        if arts_name:
            district_lines.append(f"- [Campus - Cultural Arts & Student Union]: '{arts_name}' (Student Council Office, School Auditorium Stage, Music Wing Rehearsal Hall, Fine Arts Studio, Broadcasting Room, Clubrooms)")
        if abandoned_name:
            district_lines.append(f"- [Campus - Abandoned Old Campus]: '{abandoned_name}' (Decaying Clock Tower, Old Storage Room 3-B, Derelict Old Gymnasium, Boarded Old Infirmary, Overgrown Wings)")
    elif is_ahs_scen and campus_name:
        district_lines.append(
            f"- [Campus - Unified High School Zone]: '{campus_name}' "
            f"(Main Academic Building, Courtyard & Cafeteria, Athletics & Track, Cultural Arts & Student Union, "
            f"and {abandoned_name or 'Abandoned Old Campus Wing'} with Dusty Annex Clockwork Archive)"
        )
    elif campus_name:
        district_lines.append(f"- [Campus]: '{campus_name}' (Classrooms, Facilities, School Grounds)")

    if comm_name:
        district_lines.append(f"- [Commercial]: '{comm_name}' (Shops, Cafés, Entertainment & Arcades)")
    if res_name:
        district_lines.append(f"- [Residential]: '{res_name}' (Family Residences, Houses, Apartments, Neighborhood Parks)")

    regional_block = ("REGIONAL DISTRICT HIGHLIGHTS:\n" + "\n".join(district_lines) + "\n\n") if district_lines else ""

    res_rule = f"- RESIDENTIAL ZONE RULE: All NPC and Player houses, family residences, apartments, and residential cul-de-sacs MUST ALWAYS be placed in the zone tagged [Residential] ('{res_name}'). NEVER place a character's house inside the Commercial District or School Campus.\n- HOUSEHOLD NAMING CONVENTION: Use the family surname for character residences (e.g. '{res_name} ➔ Anderson Residence ➔ Living Room'). Sibling/family characters share the same household.\n" if res_name else ""

    campus_rules = ""
    if has_school_campus:
        campus_rules = (
            f"- CAMPUS ZONE & BUILDING TOPOGRAPHY: The school campus is unified under the Zone '{campus_name}', which contains dedicated Tier 2 building complexes: 'Main Campus Building' (Academic classrooms, Homeroom, Library, Staff Room, Main Gates), '{athletics_name}' (Gymnasium & Varsity Court, Track, Pool, Dojo, Behind-Gym Sheds), '{commons_name}' (Central Courtyard, Cafeteria, Botanical Glasshouse), 'Student Council Office' (dedicated council suite, directive board, requisition counter & archive vault), 'Campus Auditorium & Drama Theater' (proscenium stage, box office, callboard, costume wardrobe & dressing suite), '{arts_name}' (Music/Art Studios, Media Room, Occult Room 3-B & Esports Clubroom), and '{abandoned_name}' (Old Campus, Boiler-Room Den & hidden underground wings). Place specific rooms/facilities in Tier 3, and use `focal_point` for room furniture/micro-spots.\n"
            f"- CHARACTER'S DESK RULE: A student character's personal desk (e.g. 'Player's Desk' / '<Name>'s Desk') ONLY exists in their designated homeroom classroom. In the Student Council Office, use 'President's Desk', 'Meeting Table', or 'Archive Files & Safe'—NEVER place or generate a student's personal homeroom desk in the council office or other rooms.\n"
        )



    # Format established nearby destinations catalog

    nearby_blocks = []

    curr_zone_places: Dict[str, List[str]] = {}

    for r in existing:

        if r.get("zone_name", "").strip().lower() == zone.strip().lower():

            p_name = r.get("primary_name", "")

            s_name = r.get("sub_name", "")

            if p_name:

                curr_zone_places.setdefault(p_name, [])

                if s_name and s_name not in ("Main Area", "") and s_name not in curr_zone_places[p_name]:

                    curr_zone_places[p_name].append(s_name)



    if curr_zone_places:

        p_lines = []

        for p_k, p_subs in list(curr_zone_places.items())[:6]:

            subs_str = f" ({', '.join(p_subs[:3])})" if p_subs else ""

            p_lines.append(f"  * {p_k}{subs_str}")

        nearby_blocks.append(f"- [Current Zone: {zone}]:\n" + "\n".join(p_lines))



    # Connected zones (e.g. Student Commons if in Arts, Academic, Athletics, Abandoned)
    connected_zones = []
    if has_school_campus:

        if zone.strip().lower() == arts_name.strip().lower() and commons_name:

            connected_zones.append(commons_name)

        elif zone.strip().lower() == athletics_name.strip().lower() and commons_name:

            connected_zones.append(commons_name)

        elif zone.strip().lower() == abandoned_name.strip().lower() and commons_name:

            connected_zones.append(commons_name)

        elif zone.strip().lower() == campus_name.strip().lower() and commons_name:

            connected_zones.append(commons_name)

        elif zone.strip().lower() == commons_name.strip().lower():

            connected_zones.extend([z for z in (arts_name, campus_name, athletics_name) if z])



    for cz in connected_zones:

        cz_places: Dict[str, List[str]] = {}

        for r in existing:

            if r.get("zone_name", "").strip().lower() == cz.strip().lower():

                p_name = r.get("primary_name", "")

                s_name = r.get("sub_name", "")

                if p_name:

                    cz_places.setdefault(p_name, [])

                    if s_name and s_name not in ("Main Area", "") and s_name not in cz_places[p_name]:

                        cz_places[p_name].append(s_name)

        if cz_places:

            p_lines = []

            for p_k, p_subs in list(cz_places.items())[:5]:

                subs_str = f" ({', '.join(p_subs[:3])})" if p_subs else ""

                p_lines.append(f"  * {p_k}{subs_str}")

            nearby_blocks.append(f"- [Connected Zone (5m walk): {cz}]:\n" + "\n".join(p_lines))



    nearby_dest_section = ""
    if nearby_blocks:
        nearby_dest_section = (
            "ESTABLISHED NEARBY DESTINATIONS (PREFER MATCHING THESE BEFORE CREATING NEW PLACES):\n"
            + "\n".join(nearby_blocks)
            + "\n\n"
        )

    curr_day, curr_min, _ = db.get_session_time(session_id) if session_id else (1, 480, "morning")

    graph_section = ""
    if session_id and curr_node:
        outgoing = db.get_outgoing_edges(session_id, curr_node_id)
        edge_lines = []
        from .pathfinding import is_node_hidden
        curr_owning_unit = get_owning_unit_in_memory(str(curr_node_id), nodes_by_id) if nodes_by_id else None
        curr_unit_id = str((curr_owning_unit or {}).get("node_id") or "")
        _fmt_eval_ctx: dict[str, Any] | None = None
        for e in outgoing:
            to_id = e.get("to_node_id")
            if str(e.get("edge_type") or "") == "leyline_spirit_passage" and int(e.get("is_locked") or 0) == 1:
                continue
            target_w_node = nodes_by_id.get(str(to_id or "")) or (db.get_world_node(session_id, to_id) if to_id else None)
            if target_w_node and is_node_hidden(target_w_node):
                continue
            if target_w_node and nodes_by_id:
                t_unit = get_owning_unit_in_memory(str(to_id or ""), nodes_by_id)
                t_unit_id = str((t_unit or {}).get("node_id") or "")
                # Never dump interior child rooms of a locked/hidden NPC unit into adjacent edges
                if t_unit and str(to_id or "") != t_unit_id and t_unit_id != curr_unit_id:
                    if _fmt_eval_ctx is None:
                        from .access_gate import build_access_eval_context
                        _fmt_eval_ctx = build_access_eval_context(
                            session_id,
                            scen_key=scenario_key,
                            session=dict(session) if isinstance(session, dict) else None,
                            all_nodes=list(nodes_by_id.values()),
                        )
                    if is_unit_interior_hidden(t_unit, nodes_by_id, eval_ctx=_fmt_eval_ctx):
                        continue
            to_name = e.get("to_node_name") or to_id
            t_min = e.get("travel_minutes", 1)
            is_locked = e.get("is_locked", 0)
            lock_desc = " [LOCKED]" if is_locked else ""
            edge_lines.append(f"  * Node [{to_id}] '{to_name}' ({t_min}m travel{lock_desc})")

        edges_text = "\n".join(edge_lines) if edge_lines else "  * (No outgoing paths; enclosed dead-end)"
        sample_node_id = outgoing[0]['to_node_id'] if outgoing else 'node_id'
        is_thub = db.is_node_or_parent_transit_hub(session_id, curr_node_id)
        thub_note = " [Transit Hub Fast-Travel Enabled]" if is_thub else ""
        curr_role = get_node_space_role(curr_node)
        role_note = ""
        if curr_role in CONTAINER_SPACE_ROLES:
            role_note = " [Unit/Suite]"
        elif curr_role == "alcove":
            role_note = " [Unenclosed Discreet Alcove — shielded sightline, sound carries to parent room]"

        sensory_memory_text = build_node_sensory_and_memory_block(
            session_id,
            curr_node,
            curr_day,
            curr_min,
            scen_key=scenario_key,
            present_npcs=present_npcs,
        )

        graph_section = (
            f"SPATIAL GRAPH TOPOGRAPHY & DIRECTLY CONNECTED EDGES:\n"
            f"- Current Spatial Node: [{curr_node['node_id']}] '{curr_node['name']}' (Type: {curr_node['node_type']}, Privacy: {curr_node.get('privacy_level', 'semi_private')}, Access: {curr_node.get('access_tier', 'open')}){role_note}{thub_note}\n"
            f"{sensory_memory_text}\n"
            f"- Directly Traversable Adjacent Pathways (Edges):\n{edges_text}\n\n"
            f"- SPATIAL MOVEMENT & DIALOGUE GATING RULE:\n"
            f"  1. If the player's choice is a TRAVEL / MOVEMENT action: select one of the adjacent nodes above and output its node ID in `destination_node_id` (e.g. '{sample_node_id}').\n"
            f"  2. If the player is NOT traveling (dialogue, social chat, skill check, observation, romantic/intimate encounter, sitting down): leave `destination_node_id` as null/empty, keep `location` identical, and update `focal_point` (and optional `@@META` `pose:` `anchor_prop=` / `proximity=` or `@@CHOICES` `target_prop_slug=` using a listed `[slug]` prop) for micro-positioning. The macro location will strictly NOT change.\n\n"
        )

    realm_block = ""
    if session_id and curr_node_id:
        try:
            from .realms import build_session_realm_summary
            r_sum = build_session_realm_summary(session_id, curr_node_id)
            curr_r = r_sum.get("current_realm")
            if r_sum.get("show_realm_badge") and isinstance(curr_r, dict):
                flags = []
                if curr_r.get("is_mobile_vessel") and curr_r.get("docked_realm_name"):
                    flags.append(f"Docked at: {curr_r['docked_realm_name']}")
                if curr_r.get("realm_kind") == "spirit_world":
                    safe_m_fmt = int(480 if curr_min is None else curr_min) % 1440
                    tide_lbl = (
                        "Silver Mist-Tide (06:00-17:59; soft perpetual twilight mist)"
                        if 360 <= safe_m_fmt < 1080
                        else "Lantern-Tide / Deep Starlight (18:00-05:59; glowing kitsunebi & humanoid shrine forms active)"
                    )
                    flags.append(tide_lbl)
                    flags.append("Comms Isolated (Befriended Spirit Relay contacts reachable)")
                elif curr_r.get("comms_isolated"):
                    flags.append("Comms Isolated (no signal)")
                if float(curr_r.get("time_scale", 1.0)) <= 0.0:
                    flags.append("Temporal Stasis (outside clock frozen)")
                if curr_r.get("exit_mode") == "lockdown_until_cleared" and not curr_r.get("pacified"):
                    flags.append("Return Portal Sealed (lockdown until cleared)")
                flag_txt = f" [{', '.join(flags)}]" if flags else ""
                realm_block = f"- Current Realm: {curr_r.get('name', '')}{flag_txt}\n"
        except Exception:
            realm_block = ""

    return (
        f"CURRENT SCENE LOCATION (Tiered 3-Level Spatial System):\n"
        f"{realm_block}"
        f"- Current Position: {formatted_current}{env_text}\n"
        f"- Current Breakdown: [Tier 1: Zone/Biome] = '{zone}' | [Tier 2: Physical Place ({arch_label})] = '{primary}' | [Tier 3: Sub-Location/Spot] = '{sub}'\n\n"
        f"{graph_section}"
        f"{regional_block}"
        f"{nearby_dest_section}"

        f"SPATIAL SYSTEM RULES:\n"

        f"- AUTHORITATIVE LOCATION LOCK: Macro location transitions are resolved deterministically BEFORE narration. On non-movement turns (dialogue, exiting dialogue, inspection, rest, social checks), keep the entire scene strictly inside '{formatted_current}'. NEVER narrate leaving through doors onto another street/bazaar/district or mutating `location` unless the player's action explicitly travels there.\n"

        f"- Instruction: Maintain the 3-tier hierarchy `Zone Name ➔ Primary Place ➔ Sub-Location`.\n"

        f"- GROUNDED PHYSICAL RULE FOR TIER 2: Tier 2 (Primary Place) MUST ALWAYS be a concrete physical structure, settlement, building, establishment, or distinct geographical feature (e.g. 'Hunter\'s Outpost', 'Old Timber Mill', 'Gnarled Root Archway', 'Bramble-Choked Den', 'Class 1-A (Homeroom)'). NEVER output poetic event titles or abstract phrases (e.g. 'The Blue Flame Beyond the Roots', 'A Quiet Moment', 'The Meeting') as Tier 2.\n"

        f"- EXISTING-LOCATION-FIRST DIRECTIVE: On explicit travel turns when characters leave an enclosed room to talk privately, seek fresh air, go to gardens/courtyard, or visit a terrace, match an established nearby venue from the catalog above rather than fabricating duplicate venues.\n"

        f"- PHYSICAL CONTAINER COMPATIBILITY RULE: Enclosed interior rooms (e.g. '{primary}', 'Homeroom Classroom', 'Teachers\' Staff Room', 'Chemistry Lab') CAN NEVER physically contain outdoor or transitional spaces like a terrace, garden, courtyard, balcony, or rooftop as Tier 3.\n"

        f"- HIERARCHY CONTINUITY RULE: Keep Tier 2 and Tier 3 identical whenever characters remain physically inside '{primary}' (e.g. ending a conversation, sitting at a desk, looking through files, walking to the window).\n"

        f"{campus_rules}"

        f"{res_rule}"

        f"- NO UNILATERAL EXITS: Only narrate leaving '{primary}' or entering another building/corridor/street when the player's chosen action explicitly directs travel/movement.\n"

    )

def get_discovered_location_tree(
    session_id: int,
    scenario_key: str = "high_school_drama",
    *,
    already_seeded: bool = False,
    preloaded_rows: list[dict] | None = None,
) -> Dict[str, Dict[str, List[str]]]:

    """

    Returns discovered locations grouped by Zone ➔ Primary Place ➔ Sub-Locations.

    Useful for building /map commands and detailed location queries.

    """

    if not already_seeded:

        ensure_session_locations_seeded(session_id, scenario_key)

    rows = preloaded_rows if preloaded_rows is not None else db.get_session_locations(session_id)



    tree: Dict[str, Dict[str, List[str]]] = {}

    for r in rows:

        z = r.get("zone_name") or "Starting Zone"

        p = r.get("primary_name") or "Starting Location"

        s = r.get("sub_name") or "Focal Spot"

        if "{" in z or "{" in p or "{" in s:
            from .hierarchy import resolve_session_location_tokens
            z = resolve_session_location_tokens(session_id, z, scenario_key)
            p = resolve_session_location_tokens(session_id, p, scenario_key)
            s = resolve_session_location_tokens(session_id, s, scenario_key)

        if z not in tree:

            tree[z] = {}

        if p not in tree[z]:

            tree[z][p] = []

        if s not in tree[z][p]:

            tree[z][p].append(s)



    return tree

def get_discovered_primary_locations(
    session_id: int,
    scenario_key: str = "high_school_drama",
    *,
    realm_id: str | None = None,
    all_realms: bool = False,
) -> Dict[str, List[str]]:

    """

    Returns unique Primary Locations grouped by Zone.

    Used for the 'Move Location' button dropdown so players select rooms/buildings rather than micro-spots.

    """

    tree = get_discovered_location_tree(session_id, scenario_key)

    result: Dict[str, List[str]] = {}

    for zone_name, primaries in tree.items():

        result[zone_name] = list(primaries.keys())

    if all_realms or not session_id:
        return result

    try:
        all_nodes = db.get_session_world_nodes(session_id) or []
    except Exception:
        all_nodes = []

    if not any(str(n.get("node_type") or "").upper() == "REALM" for n in all_nodes):
        return result

    from .realms import get_node_realm_id_in_memory, get_primary_realm_in_memory

    nodes_map = {str(n["node_id"]): n for n in all_nodes if isinstance(n, dict) and n.get("node_id")}
    eff_realm_id = str(realm_id or "").strip()
    if not eff_realm_id:
        sess_row = db.get_session(session_id)
        c_nid = str((sess_row or {}).get("current_node_id") or "").strip()
        if c_nid and c_nid in nodes_map:
            eff_realm_id = get_node_realm_id_in_memory(c_nid, nodes_map)
        if not eff_realm_id:
            prim_r = get_primary_realm_in_memory(nodes_map)
            eff_realm_id = str((prim_r or {}).get("node_id") or "")

    if not eff_realm_id:
        return result

    realm_nodes_only = [
        n for n in all_nodes
        if str(n.get("node_type") or "").upper() != "REALM"
        and get_node_realm_id_in_memory(str(n.get("node_id") or ""), nodes_map) == eff_realm_id
    ]
    eff_r_name = str((nodes_map.get(eff_realm_id) or {}).get("name") or eff_realm_id)
    allowed_zone_names = {
        str(n.get("name") or "").strip().lower()
        for n in realm_nodes_only
        if str(n.get("node_type") or "").upper() == "ZONE" and n.get("name")
    }
    has_direct = any(
        str(n.get("parent_id") or "") == eff_realm_id
        and str(n.get("node_type") or "").upper() in ("FACILITY", "ROOM")
        for n in realm_nodes_only
    )
    if has_direct:
        allowed_zone_names.add(eff_r_name.strip().lower())

    filtered: Dict[str, List[str]] = {
        zk: zv for zk, zv in result.items()
        if zk.strip().lower() in allowed_zone_names
    }
    for rn in realm_nodes_only:
        r_type = str(rn.get("node_type") or "").upper()
        r_pid = str(rn.get("parent_id") or "")
        if r_type == "FACILITY":
            p_obj = nodes_map.get(r_pid)
            p_type = str((p_obj or {}).get("node_type") or "").upper()
            zn_nm = eff_r_name if p_type == "REALM" else str((p_obj or {}).get("name") or "")
            fac_nm = str(rn.get("name") or "")
            if zn_nm and fac_nm and fac_nm not in filtered.setdefault(zn_nm, []):
                filtered[zn_nm].append(fac_nm)
        elif r_type == "ROOM":
            p_obj = nodes_map.get(r_pid)
            if p_obj and str(p_obj.get("node_type") or "").upper() == "REALM":
                rm_nm = str(rn.get("name") or "")
                if rm_nm and eff_r_name not in filtered.get(eff_r_name, []):
                    filtered.setdefault(eff_r_name, []).append(eff_r_name)

    return filtered

def format_travel_eta_tag(minutes: int, is_same_zone: bool = False, scen_key: str = "fantasy", is_here: bool = False) -> str:
    """Formats a human-readable ETA badge string (e.g. 'Here', '~3m walk', '~12m transit', '~45m trek')."""
    if is_here or int(minutes or 0) <= 0:
        return "Here"
    mins = max(1, int(minutes))
    if mins < 60:
        dur = f"~{mins}m"
    else:
        hrs, rem = divmod(mins, 60)
        dur = f"~{hrs}h {rem}m" if rem else f"~{hrs}h"

    if is_same_zone or mins <= 6:
        return f"{dur} walk"

    sk = str(scen_key or "").lower()
    if any(k in sk for k in ("anomalous", "urban", "school", "slice_of_life", "cyberpunk", "sci_fi", "space", "steampunk")):
        return f"{dur} transit"
    return f"{dur} trek"


_QUEST_TAG_PRIORITY = (
    "⚡ Story Climax",
    "⭐ Story Quest",
    "🎯 Bounty Target",
    "💌 Meetup",
)
_QUEST_TAG_KIND = {
    "⚡ Story Climax": "climax",
    "⭐ Story Quest": "story",
    "🎯 Bounty Target": "bounty",
    "💌 Meetup": "meetup",
}


def _summarize_quest_markers(markers_list: list[str], classify_fn) -> tuple[list[str], str, str]:
    """Returns (distinct_tags_in_priority_order, primary_tag, primary_kind) for a list of marker strings."""
    found_tags: set[str] = set()
    for qm in (markers_list or []):
        _kind, tag = classify_fn(qm)
        if tag:
            found_tags.add(tag)
    ordered_tags = [t for t in _QUEST_TAG_PRIORITY if t in found_tags]
    primary_tag = ordered_tags[0] if ordered_tags else ""
    primary_kind = _QUEST_TAG_KIND.get(primary_tag, "")
    return ordered_tags, primary_tag, primary_kind


def _entry_matches_building(entry: dict, zone_name: str, place_name: str) -> bool:
    """Returns True when a waypoint entry's zone/primary hints are compatible with this building."""
    eh_p = str(entry.get("primary_hint") or "").strip().lower()
    eh_z = str(entry.get("zone_hint") or "").strip().lower()
    p_low = str(place_name or "").strip().lower()
    z_low = str(zone_name or "").strip().lower()
    p_ok = (not eh_p) or (eh_p == p_low) or (len(eh_p) >= 4 and (eh_p in p_low or p_low in eh_p))
    z_ok = (not eh_z) or (eh_z == z_low) or (len(eh_z) >= 4 and (eh_z in z_low or z_low in eh_z))
    return p_ok and z_ok


_CANONICAL_FEATURE_ICON_ORDER: tuple[str, ...] = (
    "hq",
    "board",
    "shop",
    "transit",
    "home",
    "patron",
    "unit",
    "alcove",
    "discreet",
    "private",
    "restricted",
)


def _order_feature_icons(icons: set[str] | list[str] | tuple[str, ...]) -> list[str]:
    present = {str(ic or "").strip().lower() for ic in icons if ic}
    return [ic for ic in _CANONICAL_FEATURE_ICON_ORDER if ic in present]


def _parse_room_state_dict(raw_node: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw_node, Mapping):
        return {}
    raw_st = raw_node.get("state_json")
    if isinstance(raw_st, Mapping):
        return dict(raw_st)
    if isinstance(raw_st, str) and raw_st.strip():
        try:
            parsed = json.loads(raw_st)
            return dict(parsed) if isinstance(parsed, Mapping) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def _sanitize_rolled_up_marker(marker: str, hidden_room_name: str, unit_name: str) -> str:
    """Replaces hidden interior room names in a rolled-up quest marker with the locked unit name."""
    raw = str(marker or "")
    h_name = str(hidden_room_name or "").strip()
    u_name = str(unit_name or "").strip()
    if not raw or not h_name or not u_name or h_name.lower() == u_name.lower():
        return raw
    if len(h_name) >= 3:
        pat = re.compile(rf"(?<!\w){re.escape(h_name)}(?!\w)", re.IGNORECASE)
        if pat.search(raw):
            return pat.sub(u_name, raw)
    if h_name.lower() in raw.lower():
        return re.sub(re.escape(h_name), u_name, raw, flags=re.IGNORECASE)
    return raw


def _match_marker_to_sub_rooms(
    qm: str,
    entries_for_marker: list[dict],
    sub_details: list[dict],
    zone_name: str,
    place_name: str,
    *,
    hidden_desc_to_unit: Mapping[str, str] | None = None,
    hidden_name_to_unit: Mapping[str, list[str]] | None = None,
    hidden_matched_units: set[str] | None = None,
) -> list[int]:
    """Resolves a marker to matching Tier 3 room indices within this building in strict priority order."""
    if not sub_details:
        return []

    # Priority 1: Exact Room node_id match (rewriting hidden descendant IDs to their locked unit container)
    entry_node_ids: set[str] = set()
    for e in entries_for_marker:
        raw_enid = str(e.get("target_node_id") or "").strip()
        if not raw_enid:
            continue
        if hidden_desc_to_unit and raw_enid in hidden_desc_to_unit:
            entry_node_ids.add(str(hidden_desc_to_unit[raw_enid]))
        else:
            entry_node_ids.add(raw_enid)
    if entry_node_ids:
        nid_hits = [
            idx for idx, sd in enumerate(sub_details)
            if str(sd.get("node_id") or "").strip() in entry_node_ids
        ]
        if nid_hits:
            return nid_hits

    # Priority 2: Scoped sub_hint match inside THIS building (prevents cross-building collisions)
    p_low = str(place_name or "").strip().lower()
    z_low = str(zone_name or "").strip().lower()
    scoped_hints: list[str] = []
    for e in entries_for_marker:
        s_hint = str(e.get("sub_hint") or "").strip()
        if s_hint and _entry_matches_building(e, zone_name, place_name):
            scoped_hints.append(s_hint.lower())
        elif not s_hint:
            # Handle 2-tier shortcut 'Zone ➔ RoomName' scoped to this zone when primary_hint is NOT the building
            eh_p = str(e.get("primary_hint") or "").strip().lower()
            eh_z = str(e.get("zone_hint") or "").strip().lower()
            z_ok = (not eh_z) or (eh_z == z_low) or (len(eh_z) >= 4 and (eh_z in z_low or z_low in eh_z))
            not_building = bool(eh_p) and eh_p != p_low and eh_p not in p_low and p_low not in eh_p
            if z_ok and not_building:
                scoped_hints.append(eh_p)

    if scoped_hints:
        # 2a. Explicit reference to a locked unit name paired with a hidden descendant room hint
        if hidden_name_to_unit:
            qm_low_p2 = str(qm or "").lower()
            building_entries = [
                e for e in entries_for_marker
                if _entry_matches_building(e, zone_name, place_name)
            ]
            explicit_locked_units: set[str] = set()
            for sh in scoped_hints:
                for uid in (hidden_name_to_unit.get(sh) or ()):
                    u_row = next(
                        (sd for sd in sub_details if str(sd.get("node_id") or "").strip() == uid),
                        None,
                    )
                    u_nm_low = str((u_row or {}).get("name") or "").strip().lower()
                    if not u_nm_low:
                        continue
                    u_wb_pat = re.compile(rf"(?<!\w){re.escape(u_nm_low)}(?!\w)", re.IGNORECASE)
                    refs_in_marker = bool(u_wb_pat.search(qm_low_p2))
                    refs_in_entry = any(
                        u_nm_low in [
                            seg.strip().lower()
                            for seg in re.split(r"\s*(?:➔|->|>|/)\s*", str(e.get("target_location") or ""))
                            if seg.strip()
                        ]
                        or bool(u_wb_pat.search(str(e.get("sub_hint") or "")))
                        for e in building_entries
                    )
                    if refs_in_marker or refs_in_entry:
                        explicit_locked_units.add(uid)
            if explicit_locked_units:
                explicit_hits = [
                    idx for idx, sd in enumerate(sub_details)
                    if str(sd.get("node_id") or "").strip() in explicit_locked_units
                ]
                if explicit_hits:
                    if hidden_matched_units is not None:
                        hidden_matched_units.update(explicit_locked_units)
                    return explicit_hits
        # 2b. Match visible room names before falling back to hidden descendant names
        exact_hits = [
            idx for idx, sd in enumerate(sub_details)
            if str(sd.get("name") or "").strip().lower() in scoped_hints
        ]
        if exact_hits:
            return exact_hits
        partial_hits = [
            idx for idx, sd in enumerate(sub_details)
            if (sd_low := str(sd.get("name") or "").strip().lower())
            and any(
                (len(sh) >= 4 and len(sd_low) >= 4 and (sh in sd_low or sd_low in sh))
                for sh in scoped_hints
            )
        ]
        if partial_hits:
            return partial_hits
        # 2d. Fallback to hidden descendant room names only when no visible room matches
        if hidden_name_to_unit:
            mapped_units: set[str] = set()
            for sh in scoped_hints:
                for uid in (hidden_name_to_unit.get(sh) or ()):
                    mapped_units.add(uid)
            if mapped_units:
                hidden_hits = [
                    idx for idx, sd in enumerate(sub_details)
                    if str(sd.get("node_id") or "").strip() in mapped_units
                ]
                if hidden_hits:
                    if hidden_matched_units is not None:
                        hidden_matched_units.update(mapped_units)
                    return hidden_hits

    # Priority 3: Explicit room name appearing in marker text
    qm_low = str(qm or "").lower()
    wb_hits: list[tuple[int, int]] = []
    sub_hits: list[tuple[int, int]] = []
    for idx, sd in enumerate(sub_details):
        sd_low = str(sd.get("name") or "").strip().lower()
        if len(sd_low) < 5:
            continue
        if re.search(rf"(?<!\w){re.escape(sd_low)}(?!\w)", qm_low):
            wb_hits.append((idx, len(sd_low)))
        elif sd_low in qm_low:
            sub_hits.append((idx, len(sd_low)))
    chosen = wb_hits or sub_hits
    if chosen:
        max_len = max(length for _i, length in chosen)
        return [idx for idx, length in chosen if length == max_len]

    # Priority 4: Target NPC room inside THIS building
    npc_candidates: set[str] = set()
    for e in entries_for_marker:
        if _entry_matches_building(e, zone_name, place_name):
            npc = str(e.get("target_npc") or "").strip().lower()
            if npc:
                npc_candidates.add(npc)
    m_npc = re.search(r"\(👤\s*([^)]+)\)", str(qm or ""))
    if m_npc:
        npc_txt = m_npc.group(1).strip().lower()
        if npc_txt:
            npc_candidates.add(npc_txt)
    if npc_candidates:
        npc_hits = [
            idx for idx, sd in enumerate(sub_details)
            if any(
                str(kn.get("name") or "").strip().lower() in npc_candidates
                for kn in (sd.get("known_npcs_here") or [])
            )
        ]
        if npc_hits:
            return npc_hits

    return []


def _assign_tier3_markers_for_place(
    p_item: dict,
    z_nm: str,
    entries_by_marker: dict[str, list[dict]],
    entries_by_node_id: dict[str, list[dict]],
    child_rooms: list[dict],
    curr_sub: str,
    is_here_place: bool,
    is_same_z: bool,
    scen_key: str,
    classify_fn,
    *,
    hidden_desc_to_unit: Mapping[str, str] | None = None,
    node_by_id: Mapping[str, dict[str, Any]] | None = None,
    session_id: int = 0,
) -> None:
    """Pins Tier 3 quest/bounty markers onto sub_location_details and computes direct vs. sub quest metadata."""
    from .realms import format_tiered_location_in_memory

    p_nm = p_item.get("name", "")
    is_unpurchased = bool(p_item.get("is_unpurchased_realty"))
    sub_details = list(p_item.get("sub_location_details") or []) if not is_unpurchased else []

    if not is_unpurchased and not sub_details and p_item.get("sub_locations"):
        p_mins = int(p_item.get("travel_minutes") or (4 if is_same_z else 15))
        for s_name in (p_item.get("sub_locations") or []):
            s_str = str(s_name or "").strip()
            if not s_str:
                continue
            cr_here = bool(is_here_place and curr_sub and curr_sub.strip().lower() == s_str.lower())
            cr_mins = 0 if cr_here else (1 if is_here_place else max(1, p_mins + 1))
            sub_details.append({
                "node_id": "",
                "parent_node_id": str(p_item.get("node_id") or ""),
                "name": s_str,
                "depth": 1,
                "space_role": "room",
                "is_enclosed": True,
                "is_dynamic": False,
                "unit_interior_hidden": False,
                "descendant_count": 0,
                "feature_icons": [],
                "is_current_room": cr_here,
                "is_current_ancestor": False,
                "travel_minutes": cr_mins,
                "travel_tag": format_travel_eta_tag(cr_mins, is_same_zone=is_same_z, scen_key=scen_key, is_here=cr_here),
                "weather_delay_minutes": 0,
                "weather_delayed": False,
                "props": [],
                "access_tier": "open",
                "access_badge": "Open",
                "is_curfew_active": False,
                "schedule_locked": False,
                "is_unlocked": False,
                "scene_residue": "",
                "known_npcs_here": [],
                "known_npcs_total": 0,
                "unmet_activity_count": 0,
                "is_transit_hub": False,
                "is_faction_hq": False,
                "is_minor_club_hq": False,
                "has_bounty_board": False,
                "has_merchant_shop": False,
                "is_private": False,
                "is_discreet": False,
                "privacy_tier": "public",
                "badges": [],
                "anomalous_site_meta": None,
            })

    all_markers = list(p_item.get("quest_markers") or [])
    pnid = str(p_item.get("node_id") or "").strip()
    if pnid:
        for wpe in entries_by_node_id.get(pnid, ()):
            mk = wpe.get("marker") or ""
            if mk and mk not in all_markers:
                all_markers.append(mk)

    visible_room_ids = {
        str(cr.get("node_id") or "").strip()
        for cr in (child_rooms or [])
        if str(cr.get("node_id") or "").strip()
    }
    visible_room_ids.update(
        str(sd.get("node_id") or "").strip()
        for sd in sub_details
        if str(sd.get("node_id") or "").strip()
    )
    hidden_map_local: dict[str, str] = {}
    hidden_name_to_unit: dict[str, list[str]] = {}
    if hidden_desc_to_unit and visible_room_ids:
        for h_nid, u_nid in hidden_desc_to_unit.items():
            if u_nid in visible_room_ids:
                hidden_map_local[h_nid] = u_nid
                if node_by_id and h_nid in node_by_id:
                    h_nm_low = str(node_by_id[h_nid].get("name") or "").strip().lower()
                    if h_nm_low:
                        hidden_name_to_unit.setdefault(h_nm_low, []).append(u_nid)

    for cr in (child_rooms or []):
        cr_id = str(cr.get("node_id") or "").strip()
        if not cr_id:
            continue
        for wpe in entries_by_node_id.get(cr_id, ()):
            mk = wpe.get("marker") or ""
            if mk and mk not in all_markers:
                all_markers.append(mk)
    hidden_origin_units_by_marker: dict[str, set[str]] = {}
    for h_nid, u_nid in hidden_map_local.items():
        for wpe in entries_by_node_id.get(h_nid, ()):
            mk = wpe.get("marker") or ""
            if mk:
                hidden_origin_units_by_marker.setdefault(mk, set()).add(u_nid)
                if mk not in all_markers:
                    all_markers.append(mk)

    building_node_ids = {
        nid for nid in (
            [pnid]
            + list(visible_room_ids)
            + list(hidden_map_local.keys())
        )
        if nid
    }
    room_names_low = {
        str(sd.get("name") or "").strip().lower()
        for sd in sub_details
        if str(sd.get("name") or "").strip()
    }
    z_low = str(z_nm or "").strip().lower()

    filtered_markers: list[str] = []
    for qm in all_markers:
        qm_entries = entries_by_marker.get(qm) or []
        if not qm_entries:
            filtered_markers.append(qm)
            continue
        keep = False
        for e in qm_entries:
            e_nid = str(e.get("target_node_id") or "").strip()
            if e_nid and e_nid in building_node_ids:
                keep = True
                break
            if _entry_matches_building(e, z_nm, p_nm):
                keep = True
                break
            if not e.get("sub_hint"):
                eh_p = str(e.get("primary_hint") or "").strip().lower()
                eh_z = str(e.get("zone_hint") or "").strip().lower()
                z_ok = (not eh_z) or (eh_z == z_low) or (len(eh_z) >= 4 and (eh_z in z_low or z_low in eh_z))
                if z_ok and eh_p and eh_p in room_names_low:
                    keep = True
                    break
        if keep and qm not in filtered_markers:
            filtered_markers.append(qm)

    # Identify hidden room names per locked unit for marker text redaction
    hidden_names_by_unit_id: dict[str, list[str]] = {}
    if hidden_map_local and node_by_id:
        for h_nid, u_nid in hidden_map_local.items():
            h_nm = str((node_by_id.get(h_nid) or {}).get("name") or "").strip()
            if h_nm:
                hidden_names_by_unit_id.setdefault(u_nid, []).append(h_nm)

    def _sanitize_for_unit(raw_qm: str, unit_id: str) -> str:
        u_nm = str((node_by_id.get(unit_id) or {}).get("name") or "").strip() if node_by_id else ""
        cleaned = raw_qm
        for h_nm in sorted(hidden_names_by_unit_id.get(unit_id, ()), key=len, reverse=True):
            cleaned = _sanitize_rolled_up_marker(cleaned, h_nm, u_nm)
        return cleaned

    def _sanitize_for_units(raw_qm: str, unit_ids: set[str]) -> str:
        cleaned = raw_qm
        for unit_id in sorted(unit_ids):
            cleaned = _sanitize_for_unit(cleaned, unit_id)
        return cleaned

    room_markers: dict[int, list[str]] = {idx: [] for idx in range(len(sub_details))}
    direct_markers: list[str] = []
    sanitized_all_markers: list[str] = []

    for qm in filtered_markers:
        qm_entries = entries_by_marker.get(qm, ())
        origin_units = set(hidden_origin_units_by_marker.get(qm, ()))
        for e in qm_entries:
            raw_enid = str(e.get("target_node_id") or "").strip()
            if raw_enid and raw_enid in hidden_map_local:
                origin_units.add(hidden_map_local[raw_enid])
        matched_hidden_units: set[str] = set()
        matched_indices = (
            _match_marker_to_sub_rooms(
                qm,
                qm_entries,
                sub_details,
                z_nm,
                p_nm,
                hidden_desc_to_unit=hidden_map_local,
                hidden_name_to_unit=hidden_name_to_unit,
                hidden_matched_units=matched_hidden_units,
            )
            if not is_unpurchased and sub_details
            else []
        )
        redact_units = origin_units | matched_hidden_units
        if matched_indices:
            for idx in matched_indices:
                sd_nid = str(sub_details[idx].get("node_id") or "").strip()
                out_qm = _sanitize_for_unit(qm, sd_nid) if (sd_nid in redact_units and sd_nid in hidden_names_by_unit_id) else qm
                if out_qm not in room_markers[idx]:
                    room_markers[idx].append(out_qm)
                if out_qm not in sanitized_all_markers:
                    sanitized_all_markers.append(out_qm)
        else:
            out_qm = _sanitize_for_units(qm, origin_units) if origin_units else qm
            if out_qm not in direct_markers:
                direct_markers.append(out_qm)
            if out_qm not in sanitized_all_markers:
                sanitized_all_markers.append(out_qm)

    p_item["quest_markers"] = sanitized_all_markers
    _all_tags, all_primary_tag, _ = _summarize_quest_markers(sanitized_all_markers, classify_fn)
    p_item["quest_tag"] = all_primary_tag

    sub_tags_acc: set[str] = set()
    for idx, sd in enumerate(sub_details):
        r_mks = room_markers.get(idx, [])
        r_tags, r_primary, r_kind = _summarize_quest_markers(r_mks, classify_fn)
        sd_nid = str(sd.get("node_id") or "").strip()
        full_val = ""
        if sd_nid and node_by_id and sd_nid in node_by_id:
            full_val = format_tiered_location_in_memory(
                sd_nid,
                node_by_id,
                fallback_zone=z_nm,
                session_id=session_id,
            )
        sd["value"] = full_val or sd.get("value") or f"{z_nm} ➔ {p_nm} ➔ {sd['name']}"
        sd["quest_markers"] = list(r_mks)
        sd["quest_tags"] = r_tags
        sd["quest_tag"] = r_primary
        sd["quest_kind"] = r_kind
        sub_tags_acc.update(r_tags)

    if not is_unpurchased and sub_details:
        p_item["sub_location_details"] = sub_details

    d_tags, d_primary, _ = _summarize_quest_markers(direct_markers, classify_fn)
    p_item["direct_quest_markers"] = list(direct_markers)
    p_item["direct_quest_tag"] = d_primary
    p_item["direct_quest_tags"] = d_tags
    p_item["sub_quest_count"] = sum(len(sd.get("quest_markers") or []) for sd in sub_details)
    p_item["sub_quest_tags"] = [t for t in _QUEST_TAG_PRIORITY if t in sub_tags_acc]


def build_location_occupancy_index(
    session_id: int,
    *,
    scen_key: str,
    curr_day: int,
    curr_min: int,
    node_by_id: Mapping[str, dict[str, Any]],
    contacts: list[dict] | None = None,
    world_roster_rows: list[dict] | None = None,
    school_roster: list[dict] | None = None,
    rendezvous_commitments: list[dict] | None = None,
    session: Mapping[str, Any] | None = None,
    curr_node_id: str = "",
    hidden_node_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Compute unified Tier-2 facility and Tier-3 room NPC occupancy across appointments, contacts, world_roster, and school_roster."""
    from mechanics.world.presence.schedules import get_npc_scheduled_node_id
    from mechanics.world.presence.anchor_schedule import is_npc_on_active_shift, resolve_anchor_schedule_nodes
    from mechanics.world.presence.presence_graph import (
        is_discreet_or_secluded_room as _is_discreet_room_occ,
        slugify_key as _slug_occ,
    )
    from mechanics.world.locations.residence_fog import SHARED_ABSTRACT_RESIDENCE_NODE
    from mechanics.world.presence.schedule_blocks import get_detailed_npc_time_phase, get_time_block_key
    from .room_tree import get_descendants_in_memory, get_owning_facility_in_memory

    occ_by_node: dict[str, dict[str, Any]] = {}
    eff_sid = session_id if session_id else None
    preloaded_story_wps: list[dict] = []
    preloaded_active_events: list[dict] = []
    if eff_sid:
        try:
            preloaded_story_wps = db.get_story_active_waypoints_for_schedule(int(eff_sid)) or []
        except Exception:
            preloaded_story_wps = []
        try:
            preloaded_active_events = db.get_world_events(int(eff_sid), entity_type="macro_event") or []
        except Exception:
            preloaded_active_events = []

    curr_blk_occ = get_time_block_key(curr_min)
    active_reloc_by_alias: dict[str, dict[str, Any]] = {}
    if isinstance(session, Mapping):
        raw_rel_ov = session.get("npc_relocated_overrides")
        if not isinstance(raw_rel_ov, Mapping) and isinstance(session.get("extra"), Mapping):
            raw_rel_ov = session["extra"].get("npc_relocated_overrides")
        if isinstance(raw_rel_ov, Mapping):
            for ov_k, r_rec in raw_rel_ov.items():
                if not isinstance(r_rec, Mapping):
                    continue
                if int(r_rec.get("day") or curr_day) != int(curr_day or 1):
                    continue
                dep_min_raw = r_rec.get("minute")
                dep_min = int(dep_min_raw) if dep_min_raw is not None else int(curr_min or 480)
                r_blk = str(r_rec.get("block") or "").strip().lower()
                same_blk = (not r_blk) or (r_blk == curr_blk_occ)
                if not same_blk and not (0 <= (int(curr_min or 480) - dep_min) <= 180):
                    continue
                r_nm = str(r_rec.get("name") or "").strip()
                ov_entry = dict(r_rec)
                for tok in (str(ov_k or "").strip().lower(), r_nm.lower(), _slug_occ(r_nm)):
                    if tok:
                        active_reloc_by_alias[tok] = ov_entry

    def _apply_reloc_override(npc_name: str, npc_id_raw: str, sched_nid: str) -> str:
        if not active_reloc_by_alias:
            return sched_nid
        nm_low = str(npc_name or "").strip().lower()
        ov = (
            active_reloc_by_alias.get(nm_low)
            or active_reloc_by_alias.get(_slug_occ(nm_low))
            or active_reloc_by_alias.get(str(npc_id_raw or "").strip().lower())
        )
        if not ov:
            return sched_nid
        dest_nid = str(ov.get("node_id") or "").strip()
        if dest_nid:
            return dest_nid
        dep_from_nid = str(ov.get("departed_from_node_id") or "").strip()
        if not dep_from_nid or dep_from_nid == sched_nid:
            return ""
        return sched_nid

    def _get_occ(nid: str) -> dict[str, Any]:
        if nid not in occ_by_node:
            occ_by_node[nid] = {"known_npcs": [], "unmet_count": 0}
        return occ_by_node[nid]

    def _target_occ_ids(raw_nid: str) -> list[str]:
        if not raw_nid:
            return []
        if hidden_node_ids and raw_nid in hidden_node_ids:
            return []
        n_obj = node_by_id.get(raw_nid)
        is_room = bool(n_obj and n_obj.get("node_type") == "ROOM")
        if is_room:
            fac_node = get_owning_facility_in_memory(raw_nid, node_by_id)
            fac_id = str((fac_node or {}).get("node_id") or "")
            if fac_id and fac_id != raw_nid:
                return [raw_nid, fac_id]
            p_id = str(n_obj.get("parent_id") or "")
            if p_id and p_id != raw_nid:
                p_obj = node_by_id.get(p_id)
                if p_obj and str(p_obj.get("node_type") or "").upper() != "ROOM":
                    return [raw_nid, p_id]
        return [raw_nid]

    def _record_npc_occ(raw_nid: str, npc_name: str, status: str) -> None:
        if not raw_nid or not npc_name:
            return
        npc_low = npc_name.lower()
        for oid in _target_occ_ids(raw_nid):
            occ = _get_occ(oid)
            if not any(kn["name"].lower() == npc_low for kn in occ["known_npcs"]):
                occ["known_npcs"].append({"name": npc_name, "status": status})

    def _increment_unmet_occ(raw_nid: str) -> None:
        for oid in _target_occ_ids(raw_nid):
            _get_occ(oid)["unmet_count"] += 1

    phone_appts: list[dict] = []
    if session_id and hasattr(db, "get_phone_appointments"):
        phone_appts = (
            (db.get_phone_appointments(session_id, status="pending") or [])
            + (db.get_phone_appointments(session_id, status="arrived") or [])
        )
    commitments: list[dict] = []
    if rendezvous_commitments is not None:
        commitments = list(rendezvous_commitments)
    elif session_id:
        try:
            from mechanics.system.commitments_engine import get_active_commitments
            commitments = get_active_commitments(session_id, commitment_type="rendezvous", limit=25) or []
        except Exception:
            commitments = []

    for appt in list(phone_appts) + list(commitments):
        if not isinstance(appt, dict):
            continue
        tgt = appt.get("target_node_id")
        a_loc = appt.get("target_location") or appt.get("rendezvous_location") or ""
        if not tgt and a_loc and session_id:
            tgt = db.resolve_node_id_from_location(session_id, a_loc, prefer_facility=False)
        if not tgt:
            continue
        a_nm = (appt.get("npc_name") or "").strip()
        if not a_nm and appt.get("participants"):
            for pt in appt["participants"]:
                if isinstance(pt, dict) and pt.get("role") != "organizer" and pt.get("person_key") != "player":
                    a_nm = (pt.get("name") or pt.get("person_key") or "").strip()
                    if a_nm:
                        break
        if not a_nm and appt.get("target_entity") and appt.get("target_entity") not in ("player", "group"):
            a_nm = str(appt["target_entity"]).replace("_", " ").title()
        if a_nm:
            _record_npc_occ(str(tgt), a_nm, "Rendezvous")

    contacts_list = contacts if contacts is not None else ((db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []) if session_id else [])
    world_roster_list = (
        world_roster_rows
        if world_roster_rows is not None
        else ((db.get_world_roster(session_id, include_legacy_rosters=False) or []) if (session_id and hasattr(db, "get_world_roster")) else [])
    )
    roster_list = (
        school_roster
        if school_roster is not None
        else ((db.get_school_roster(session_id) or []) if (session_id and hasattr(db, "get_school_roster")) else [])
    )

    world_roster_by_low = {
        str(w.get("name") or "").strip().lower(): w
        for w in world_roster_list
        if isinstance(w, dict) and w.get("name")
    }

    c_names_lower: set[str] = set()
    for c in contacts_list:
        if not isinstance(c, dict):
            continue
        cn = (c.get("name") or "").strip()
        if not cn:
            continue
        c_names_lower.add(cn.lower())
        c_probe = c
        c_wr = world_roster_by_low.get(cn.lower())
        if isinstance(c_wr, dict):
            c_bi = c.get("basic_info") if isinstance(c.get("basic_info"), dict) else {}
            w_bi = c_wr.get("basic_info") if isinstance(c_wr.get("basic_info"), dict) else {}
            c_probe = {
                **c_wr,
                **c,
                "basic_info": {**w_bi, **c_bi},
                "_roster_premerged": True,
                "_db_hydrated": True,
            }
        snid = get_npc_scheduled_node_id(
            c_probe,
            current_minute=curr_min,
            scen_key=scen_key,
            current_day=curr_day,
            session_id=eff_sid,
            story_waypoints=preloaded_story_wps,
            active_events=preloaded_active_events,
        )
        snid = _apply_reloc_override(cn, str(c_probe.get("npc_id") or ""), str(snid or ""))
        if snid:
            _record_npc_occ(str(snid), cn, "Routine")

    seen_roster_names_lower: set[str] = set()
    curr_phase_occ = get_detailed_npc_time_phase(curr_min, current_day=curr_day, scen_key=scen_key)
    for wr in world_roster_list:
        if not isinstance(wr, dict):
            continue
        wr_nm = str(wr.get("name") or "").strip()
        if not wr_nm or wr_nm.lower() in c_names_lower:
            continue
        if str(wr.get("origin") or "").strip().lower() == "legacy_adapter":
            continue
        if str(wr.get("staff_status") or "active").strip().lower() != "active":
            continue
        wr_pre = {**wr, "_roster_premerged": True}
        a_map = resolve_anchor_schedule_nodes(
            wr_pre, current_day=curr_day, scen_key=scen_key, session_id=eff_sid, current_minute=curr_min
        )
        on_sh, work_nid = is_npc_on_active_shift(
            wr_pre, curr_min, current_day=curr_day, scen_key=scen_key, session_id=eff_sid
        )
        sched_nid = (
            (work_nid if (on_sh and work_nid) else "")
            or str((a_map or {}).get(curr_phase_occ) or (a_map or {}).get(curr_blk_occ) or "").strip()
        )
        if sched_nid and bool((wr.get("basic_info") or {}).get("merchant_archetypes")):
            _wr_sn_obj = node_by_id.get(sched_nid)
            if _is_discreet_room_occ(_wr_sn_obj):
                _wr_sn_pid = str((_wr_sn_obj or {}).get("parent_id") or "").strip()
                _wr_p_obj = node_by_id.get(_wr_sn_pid) if _wr_sn_pid else None
                if _wr_p_obj and str(_wr_p_obj.get("node_type") or "").upper() == "ROOM":
                    sched_nid = _wr_sn_pid
        sched_nid = _apply_reloc_override(wr_nm, str(wr.get("npc_id") or wr.get("person_key") or ""), sched_nid)
        if not sched_nid or sched_nid in (SHARED_ABSTRACT_RESIDENCE_NODE, "loc_rival_academy_away"):
            continue
        if wr.get("met_in_person") or int(wr.get("affinity_score") or 0) != 0:
            _record_npc_occ(sched_nid, wr_nm, "Routine")
        else:
            _increment_unmet_occ(sched_nid)
        seen_roster_names_lower.add(wr_nm.lower())

    for r in roster_list:
        if not isinstance(r, dict):
            continue
        rn = (r.get("name") or "").strip()
        if not rn or rn.lower() in c_names_lower or rn.lower() in seen_roster_names_lower:
            continue
        snid = get_npc_scheduled_node_id(
            r,
            current_minute=curr_min,
            scen_key=scen_key,
            current_day=curr_day,
            session_id=eff_sid,
            story_waypoints=preloaded_story_wps,
            active_events=preloaded_active_events,
        )
        snid = _apply_reloc_override(rn, str(r.get("npc_id") or ""), str(snid or ""))
        if snid:
            _increment_unmet_occ(str(snid))

    eff_curr_nid = str(curr_node_id or (session.get("current_node_id") if isinstance(session, Mapping) else "") or "").strip()
    live_raw_npcs = session.get("current_npcs") if isinstance(session, Mapping) else None
    has_live_scene_state = bool(
        isinstance(live_raw_npcs, list)
        and (
            bool(live_raw_npcs)
            or int(session.get("turn_count") or session.get("turn_number") or 0) > 0
            or bool(session.get("history"))
        )
    )
    if eff_curr_nid and has_live_scene_state:
        live_names_by_low: dict[str, str] = {}
        for live_n in live_raw_npcs:
            l_nm = (str(live_n.get("name") or "") if isinstance(live_n, Mapping) else str(live_n or "")).strip()
            if l_nm:
                live_names_by_low[l_nm.lower()] = l_nm
        curr_occ = _get_occ(eff_curr_nid)
        removed_lows: set[str] = set()
        kept_curr_npcs: list[dict[str, Any]] = []
        for kn in curr_occ["known_npcs"]:
            kn_low = str(kn.get("name") or "").strip().lower()
            if kn_low in live_names_by_low:
                kept_curr_npcs.append(kn)
            else:
                removed_lows.add(kn_low)
        curr_occ["known_npcs"] = kept_curr_npcs
        if removed_lows:
            curr_fac_node = get_owning_facility_in_memory(eff_curr_nid, node_by_id)
            fac_id = str((curr_fac_node or {}).get("node_id") or "")
            if fac_id and fac_id in occ_by_node:
                sibling_present_lows: set[str] = set()
                for other_node in get_descendants_in_memory(fac_id, node_by_id):
                    other_nid = str(other_node.get("node_id") or "")
                    if not other_nid or other_nid == eff_curr_nid:
                        continue
                    if hidden_node_ids and other_nid in hidden_node_ids:
                        continue
                    if str(other_node.get("node_type") or "").upper() == "ROOM":
                        for o_kn in (occ_by_node.get(other_nid) or {}).get("known_npcs", []):
                            sibling_present_lows.add(str(o_kn.get("name") or "").strip().lower())
                occ_by_node[fac_id]["known_npcs"] = [
                    kn for kn in occ_by_node[fac_id]["known_npcs"]
                    if str(kn.get("name") or "").strip().lower() not in (removed_lows - sibling_present_lows)
                ]
        for l_low, l_disp in live_names_by_low.items():
            if not any(str(kn.get("name") or "").strip().lower() == l_low for kn in curr_occ["known_npcs"]):
                _record_npc_occ(eff_curr_nid, l_disp, "Present")

    return occ_by_node


def get_zone_summary_tree(
    session_id: int,
    scen_key: str = "fantasy",
    current_loc: str = "",
    char_name: str = "",
    *,
    ensure_waypoints: bool = True,
    realm_id: str | None = None,
) -> list[dict]:

    """

    Returns an aggregated list of discovered Zones with their metadata, primary locations,

    atmosphere, tags, and waypoint markers. Used by the interactive World Map UI.

    """

    readonly_mode = db.is_in_readonly_uow()
    if not readonly_mode:
        ensure_session_locations_seeded(session_id, scen_key, char_name=char_name)

    rows = db.get_session_locations(session_id)

    tree = get_discovered_location_tree(
        session_id,
        scen_key,
        already_seeded=True,
        preloaded_rows=rows,
    )

    from mechanics.world.waypoints import get_location_waypoint_markers_and_entries
    from mechanics.world.waypoints.core import _classify_waypoint_marker
    from mechanics.world.venues.mobility import calculate_route_travel_time

    waypoint_markers, wp_entries = get_location_waypoint_markers_and_entries(
        session_id,
        existing_locs=rows,
        ensure_waypoints=ensure_waypoints and not readonly_mode,
    )

    sess_row = db.get_session(session_id) if session_id else None
    eff_curr_loc = current_loc or (sess_row.get("current_location") if sess_row else "") or ""

    curr_z, curr_p, curr_sub = (
        parse_tiered_location(eff_curr_loc, scen_key, session_id=session_id, char_name=char_name)
        if eff_curr_loc else ("", "", "")
    )



    # Fetch atmosphere for each zone, preferring authoritative ZONE world_nodes before session_locations

    all_nodes: list[dict] = []
    if session_id:
        try:
            all_nodes = db.get_session_world_nodes(session_id) or []
        except Exception:
            all_nodes = []

    from .realms import (
        PORTAL_EDGE_TYPES,
        get_node_realm_id_in_memory,
        get_primary_realm_in_memory,
        get_realm_rules,
    )

    realm_nodes_map = {n["node_id"]: n for n in all_nodes if isinstance(n, dict) and n.get("node_id")}
    has_realms = any(str(n.get("node_type") or "").upper() == "REALM" for n in all_nodes)
    eff_realm_id = str(realm_id or "").strip()
    if has_realms and not eff_realm_id:
        _c_nid = (sess_row.get("current_node_id") if sess_row else "") or ""
        if not _c_nid and eff_curr_loc:
            _c_nid = db.resolve_node_id_from_location(session_id, eff_curr_loc) or ""
        if _c_nid and _c_nid in realm_nodes_map:
            eff_realm_id = get_node_realm_id_in_memory(_c_nid, realm_nodes_map)
        if not eff_realm_id:
            _prim_r = get_primary_realm_in_memory(realm_nodes_map)
            eff_realm_id = str((_prim_r or {}).get("node_id") or "")

    # Realm-scoped structural tree supplementation & filtering
    if has_realms and eff_realm_id:
        eff_r_node = realm_nodes_map.get(eff_realm_id)
        eff_r_name = str((eff_r_node or {}).get("name") or eff_realm_id)
        realm_nodes_only = [
            n for n in all_nodes
            if str(n.get("node_type") or "").upper() != "REALM"
            and get_node_realm_id_in_memory(str(n.get("node_id") or ""), realm_nodes_map) == eff_realm_id
        ]
        curr_nid_vis = str((sess_row or {}).get("current_node_id") or "").strip()
        curr_zone_vis = ""
        curr_fac_vis = ""
        if curr_nid_vis and curr_nid_vis in realm_nodes_map:
            _cn = realm_nodes_map[curr_nid_vis]
            _ct = str(_cn.get("node_type") or "").upper()
            if _ct == "ZONE":
                curr_zone_vis = curr_nid_vis
            elif _ct == "FACILITY":
                curr_fac_vis = curr_nid_vis
                curr_zone_vis = str(_cn.get("parent_id") or "")
            elif _ct == "ROOM":
                curr_fac_vis = str(_cn.get("parent_id") or "")
                _cf = realm_nodes_map.get(curr_fac_vis) or {}
                curr_zone_vis = str(_cf.get("parent_id") or "")

        def _node_is_hidden_unrevealed(n_dict: dict) -> bool:
            raw_st = n_dict.get("state_json")
            if isinstance(raw_st, str) and raw_st.strip():
                try:
                    st = json.loads(raw_st)
                except Exception:
                    st = {}
            elif isinstance(raw_st, dict):
                st = raw_st
            else:
                st = {}
            if not isinstance(st, dict):
                return False
            return bool(st.get("is_hidden")) and not bool(st.get("discovered", False))

        hidden_zone_ids = {
            str(zn.get("node_id") or "")
            for zn in realm_nodes_only
            if str(zn.get("node_type") or "").upper() == "ZONE"
            and zn.get("node_id")
            and str(zn.get("node_id")) != curr_zone_vis
            and _node_is_hidden_unrevealed(zn)
        }
        hidden_fac_ids = {
            str(fn.get("node_id") or "")
            for fn in realm_nodes_only
            if str(fn.get("node_type") or "").upper() == "FACILITY"
            and fn.get("node_id")
            and str(fn.get("node_id")) != curr_fac_vis
            and (
                str(fn.get("parent_id") or "") in hidden_zone_ids
                or _node_is_hidden_unrevealed(fn)
            )
        }
        # Ensure standard (ZONE->FACILITY->ROOM), compact (REALM->FACILITY->ROOM), and pocket (REALM->ROOM) layouts appear cleanly
        for rn in realm_nodes_only:
            rn_id = str(rn.get("node_id") or "")
            r_type = str(rn.get("node_type") or "").upper()
            r_pid = str(rn.get("parent_id") or "")
            if r_type == "ZONE":
                if rn_id in hidden_zone_ids:
                    continue
                zn_nm = str(rn.get("name") or "")
                if zn_nm and zn_nm not in tree:
                    tree[zn_nm] = {}
            elif r_type == "FACILITY":
                if rn_id in hidden_fac_ids or r_pid in hidden_zone_ids:
                    continue
                fac_nm = str(rn.get("name") or "")
                if r_pid == eff_realm_id:
                    if fac_nm:
                        tree.setdefault(eff_r_name, {}).setdefault(fac_nm, [])
                else:
                    p_obj = realm_nodes_map.get(r_pid)
                    if p_obj and str(p_obj.get("node_type") or "").upper() == "ZONE":
                        zn_nm = str(p_obj.get("name") or "")
                        if zn_nm and fac_nm:
                            tree.setdefault(zn_nm, {}).setdefault(fac_nm, [])
            elif r_type == "ROOM":
                if r_pid in hidden_fac_ids or r_pid in hidden_zone_ids or _node_is_hidden_unrevealed(rn):
                    continue
                p_obj = realm_nodes_map.get(r_pid)
                p_type = str((p_obj or {}).get("node_type") or "").upper()
                rm_nm = str(rn.get("name") or "")
                if p_type == "REALM" and rm_nm:
                    subs_list = tree.setdefault(eff_r_name, {}).setdefault(eff_r_name, [])
                    if rm_nm not in subs_list:
                        subs_list.append(rm_nm)
                elif p_type == "FACILITY" and p_obj and rm_nm:
                    fac_nm = str(p_obj.get("name") or "")
                    gp_id = str(p_obj.get("parent_id") or "")
                    if gp_id in hidden_zone_ids:
                        continue
                    if gp_id == eff_realm_id:
                        if fac_nm:
                            subs_list = tree.setdefault(eff_r_name, {}).setdefault(fac_nm, [])
                            if rm_nm not in subs_list:
                                subs_list.append(rm_nm)
                    else:
                        gp_obj = realm_nodes_map.get(gp_id)
                        if gp_obj and str(gp_obj.get("node_type") or "").upper() == "ZONE":
                            zn_nm = str(gp_obj.get("name") or "")
                            if zn_nm and fac_nm:
                                subs_list = tree.setdefault(zn_nm, {}).setdefault(fac_nm, [])
                                if rm_nm not in subs_list:
                                    subs_list.append(rm_nm)

        # Build allowed zone/facility set strictly inside eff_realm_id
        allowed_zone_names = {
            str(n.get("name") or "").strip().lower()
            for n in realm_nodes_only
            if str(n.get("node_type") or "").upper() == "ZONE"
            and n.get("name")
            and str(n.get("node_id") or "") not in hidden_zone_ids
        }
        has_direct_realm_children = any(
            str(n.get("parent_id") or "") == eff_realm_id and str(n.get("node_type") or "").upper() in ("FACILITY", "ROOM")
            for n in realm_nodes_only
        )
        if has_direct_realm_children:
            allowed_zone_names.add(eff_r_name.strip().lower())
        tree = {
            zk: zv for zk, zv in tree.items()
            if zk.strip().lower() in allowed_zone_names
        }
        all_nodes = [n for n in all_nodes if n in realm_nodes_only or n.get("node_id") == eff_realm_id]
        # Restrict parse_tiered_location to eff_realm_id when current loc shares a name
        if curr_node_id := (sess_row.get("current_node_id") if sess_row else None):
            if curr_node_id in realm_nodes_map and get_node_realm_id_in_memory(curr_node_id, realm_nodes_map) == eff_realm_id:
                _curr_fmt = db.format_node_tiered_location(session_id, curr_node_id)
                if _curr_fmt:
                    curr_z, curr_p, curr_sub = parse_tiered_location(_curr_fmt, scen_key, session_id=session_id, char_name=char_name)

    zone_atm_map: dict[str, str] = {}

    try:
        for zn in all_nodes:
            if zn.get("node_type") == "ZONE" and zn.get("name") and zn.get("atmosphere"):
                zone_atm_map[zn["name"]] = zn["atmosphere"]
    except Exception:
        pass

    for r in rows:

        z = r.get("zone_name")

        atm = r.get("atmosphere")

        if z and atm:
            existing_atm = zone_atm_map.get(z, "")
            if not existing_atm or (
                existing_atm.startswith("The dedicated headquarters of ")
                and str(atm).strip().startswith("{")
            ):
                zone_atm_map[z] = atm

    session_factions: list[dict] = []
    if session_id:
        try:
            session_factions = db.get_factions(session_id) or []
        except Exception:
            session_factions = []
    preloaded_p_house = ""
    if session_id or char_name:
        try:
            preloaded_p_house = get_session_player_house_name(session_id, char_name=char_name, scenario_key=scen_key)
        except Exception:
            preloaded_p_house = ""

    summary_list = []

    for zone_name in sorted(tree.keys()):

        primaries_dict = tree[zone_name]

        primary_items = []

        zone_tags_set = set()



        for primary_name in sorted(primaries_dict.keys()):

            val_str = f"{zone_name} ➔ {primary_name}"

            emoji = get_location_emoji(
                primary_name,
                zone_name=zone_name,
                waypoint_markers=waypoint_markers,
                session_id=session_id,
                scen_key=scen_key,
                char_name=char_name,
                preloaded_factions=session_factions,
                player_house_name=preloaded_p_house,
            )

            

            # Check waypoint tags
            wp_tags = waypoint_markers.get(val_str)
            if not wp_tags:
                val_low = val_str.lower()
                for mk_k, mk_v in waypoint_markers.items():
                    if mk_k.lower() == val_low:
                        wp_tags = mk_v
                        break
            if not wp_tags:
                wp_tags = waypoint_markers.get(primary_name) or []
            if not wp_tags:
                sub_tag_acc = []
                for sub_loc_nm in primaries_dict.get(primary_name, []):
                    for cand_k in (f"{zone_name} ➔ {primary_name} ➔ {sub_loc_nm}", f"{zone_name} ➔ {sub_loc_nm}", sub_loc_nm):
                        for t_item in (waypoint_markers.get(cand_k) or []):
                            if t_item not in sub_tag_acc:
                                sub_tag_acc.append(t_item)
                wp_tags = sub_tag_acc

            desc_parts = []
            if wp_tags:
                for t in wp_tags:
                    clean_t = t.split("]", 1)[-1].strip() if "]" in t else t
                    if clean_t and clean_t not in desc_parts:
                        desc_parts.append(clean_t)

            loc_badges = []
            if wp_tags:
                if any("⚡" in t or "[Story Climax]" in t for t in wp_tags):
                    loc_badges.append("⚡")
                    zone_tags_set.add("⚡ Story Climax")
                if any("⭐" in t or "[Story]" in t for t in wp_tags):
                    loc_badges.append("⭐")
                    zone_tags_set.add("⭐ Story Quest")
                if any("🎯" in t or "[Bounty]" in t for t in wp_tags):
                    loc_badges.append("🎯")
                    zone_tags_set.add("🎯 Bounty Target")
                if any("💌" in t or "[Meetup]" in t for t in wp_tags):
                    loc_badges.append("💌")
                    zone_tags_set.add("💌 Meetup")

            if location_has_bounty_board(primary_name, scen_key=scen_key):
                nb_label, nb_emoji = get_notice_board_label(scen_key)
                loc_badges.append(nb_emoji)

            if location_has_merchant_shop(primary_name, scen_key=scen_key):
                loc_badges.append("🛍️")

            if location_has_faction_hq(primary_name, session_id=session_id, preloaded_factions=session_factions):
                loc_badges.append("🏛️")
                zone_tags_set.add("🏛️ Faction HQ")

            if preloaded_p_house and primary_name == preloaded_p_house:
                loc_badges.append("🏠")
                zone_tags_set.add("🏠 Home")

            arch_label, arch_emoji = get_location_archetype(primary_name, zone_name=zone_name, scen_key=scen_key)
            final_emoji = "🏠" if emoji == "🏠" else (arch_emoji or emoji)
            badge_str = " ".join(loc_badges)

            primary_items.append({
                "name": primary_name,
                "emoji": final_emoji,
                "archetype": arch_label,
                "archetype_emoji": arch_emoji,
                "badges": badge_str,
                "quest_tag": "⚡ Story Climax" if "⚡" in loc_badges else ("⭐ Story Quest" if "⭐" in loc_badges else ("🎯 Bounty Target" if "🎯" in loc_badges else ("💌 Meetup" if "💌" in loc_badges else ""))),
                "quest_markers": list(wp_tags),
                "value": val_str,
                "description": badge_str,
                "sub_locations": primaries_dict[primary_name]
            })

        # Safe Hub / Frontier / Environmental Hazard tags only apply to wilderness/expedition genres.
        # Grounded modern, slice-of-life, high school, and anomalous incursion scenarios omit them.
        from content.scenario_data import is_mechanic_enabled, is_anomalous_incursions_scenario
        scen_low = str(scen_key or "").lower()
        is_modern_grounded_scen = (
            is_school_scenario(scen_key)
            or is_anomalous_incursions_scenario(scen_key)
            or any(k in scen_low for k in ("slice_of_life", "modern", "urban", "romance", "drama"))
        )
        combat_enabled = is_mechanic_enabled(scen_key, "tactical_combat")
        is_quest_only_hostility = is_anomalous_incursions_scenario(scen_key)
        show_danger_zone_tags = combat_enabled and not is_quest_only_hostility and not is_modern_grounded_scen

        # Check hazard and frontier tags based on zone name / theme (only in wilderness/expedition genres)
        z_lower = zone_name.lower()
        if not is_modern_grounded_scen:
            if not is_quest_only_hostility and any(
                re.search(rf"\b{re.escape(k)}\b", z_lower)
                for k in (
                    "frontier", "chasm", "crag", "crags", "badlands", "waste", "wasteland", "cursed", "dungeon", "crater", "ruins",
                    "swamp", "marsh", "planet", "asteroid", "tundra", "ashland", "moors", "catacombs",
                    "caldera", "lava", "magma", "cinder", "pyre", "volcanic", "volcano", "abyss", "fissure", "trench", "rift", "crypt",
                    "vault", "labyrinth", "mire", "bog", "fen", "permafrost", "dreadfall", "shadowveil", "void"
                )
            ):
                if not is_hub_location(zone_name):
                    zone_tags_set.add("🧭 Frontier")

            if any(re.search(rf"\b{re.escape(k)}\b", z_lower) for k in ("volcanic", "ashland", "caldera", "foundry", "desert", "dunes", "sands", "magma", "lava", "cinder", "infernal", "pyre", "sunscorched")):
                zone_tags_set.add("🌋 Extreme Heat")
            elif any(re.search(rf"\b{re.escape(k)}\b", z_lower) for k in ("ice", "tundra", "frost", "snow", "glacial", "cryo", "everwinter", "permafrost", "blizzard", "rimewind")):
                zone_tags_set.add("❄️ Freezing Tundra")
            elif any(re.search(rf"\b{re.escape(k)}\b", z_lower) for k in ("irradiated", "toxic", "radiation", "fallout")):
                zone_tags_set.add("☢️ Radiation Hazard")
            elif any(re.search(rf"\b{re.escape(k)}\b", z_lower) for k in ("seaside", "coastal", "beach", "harbor", "ocean", "bay", "port", "quay", "pier", "tidehaven")):
                zone_tags_set.add("🌊 Coastal")
            elif any(re.search(rf"\b{re.escape(k)}\b", z_lower) for k in ("airship", "zeppelin", "leviathan", "sovereign", "ironclad", "kraken", "dreadnought", "titan", "swallow", "hms", "zephyr", "aether", "celestial", "gargantuan")):
                zone_tags_set.add("🎈 Airship")

        if is_hub_location(zone_name) and show_danger_zone_tags:
            zone_tags_set.add("🛡️ Safe Hub")

        is_curr = bool(curr_z and zone_name.strip().lower() == curr_z.strip().lower())
        atm_raw = zone_atm_map.get(zone_name, "")
        env_data = parse_zone_environment_data(atm_raw)
        theme_tagline = env_data.get("theme") or (env_data.get("sensory") if not env_data.get("features") else "")
        if not theme_tagline:
            theme_tagline = infer_zone_theme_fallback(zone_name, scen_key)

        zone_quest_markers = []
        for p_item in primary_items:
            for qm in (p_item.get("quest_markers") or []):
                zone_quest_markers.append({
                    "place_name": p_item["name"],
                    "value": p_item["value"],
                    "marker": qm,
                    "quest_tag": p_item.get("quest_tag", ""),
                })

        summary_list.append({
            "zone_name": zone_name,
            "emoji": get_zone_emoji(zone_name, scen_key),
            "theme": theme_tagline,
            "atmosphere": env_data.get("sensory") or atm_raw,
            "is_current": is_curr,
            "is_hub": is_hub_location(zone_name) if show_danger_zone_tags else False,
            "places_count": len(primary_items),
            "primary_locations": primary_items,
            "active_tags": sorted(list(zone_tags_set)),
            "quest_markers": zone_quest_markers,
            "quest_count": len(zone_quest_markers),
        })

    if session_id:
        try:
            from mechanics.world.locations.access_gate import (
                build_access_eval_context,
                get_node_effective_access_info,
            )

            curr_day, curr_min, _ = db.get_session_time(session_id)

            node_by_id: dict[str, dict] = {}
            rooms_by_parent: dict[str, list[dict]] = {}
            fac_zone_id_by_name_lower: dict[str, str] = {}
            for _wn in all_nodes:
                if not isinstance(_wn, dict):
                    continue
                _wn_id = _wn.get("node_id")
                if not _wn_id:
                    continue
                node_by_id[_wn_id] = _wn
                _wn_type = str(_wn.get("node_type") or "").upper()
                if _wn_type == "ROOM":
                    _wn_pid = _wn.get("parent_id")
                    if _wn_pid:
                        rooms_by_parent.setdefault(_wn_pid, []).append(_wn)
                if _wn_type in ("FACILITY", "ZONE"):
                    _wn_name_low = str(_wn.get("name") or "").strip().lower()
                    if _wn_name_low:
                        fac_zone_id_by_name_lower.setdefault(_wn_name_low, _wn_id)

            eval_ctx = build_access_eval_context(
                session_id,
                scen_key=scen_key,
                session=sess_row if isinstance(sess_row, dict) else None,
                all_nodes=all_nodes,
            )
            props_ctx = build_node_props_index(
                session_id,
                scenario_key=scen_key,
                char_name=char_name,
                all_nodes=all_nodes,
                node_by_id=eval_ctx["node_by_id"],
                state_by_id=eval_ctx["state_by_id"],
            )

            _is_anom_atlas = (
                scenario_data.is_anomalous_incursions_scenario(scen_key)
                or scenario_data.is_anomalous_high_school_scenario(scen_key)
            )
            _anom_res_stat = None
            _anom_resolve_fn = None
            _anom_meta_fn = None
            _anom_node_match_index: tuple = ()
            if _is_anom_atlas:
                try:
                    from mechanics.world.anomalies.sites.catalog import (
                        build_session_node_match_index,
                        resolve_anomalous_site,
                    )
                    from mechanics.world.anomalies.sites.domain_rules import (
                        build_site_map_meta,
                        get_resonator_charges_status,
                    )
                    _anom_resolve_fn = resolve_anomalous_site
                    _anom_meta_fn = build_site_map_meta
                    _anom_node_match_index = build_session_node_match_index(all_nodes)
                    _anom_res_stat = get_resonator_charges_status(
                        session_id, world_nodes=all_nodes, current_day=curr_day, session=sess_row
                    )
                except Exception:
                    _anom_res_stat = None
                    _anom_resolve_fn = None
                    _anom_meta_fn = None
                    _anom_node_match_index = ()

            curr_node_id = None
            if eff_realm_id and sess_row and sess_row.get("current_node_id"):
                curr_node_id = sess_row.get("current_node_id")
            if not curr_node_id and current_loc:
                curr_node_id = db.resolve_node_id_from_location(
                    session_id, eff_curr_loc, preferred_realm_id=eff_realm_id
                )
            if not curr_node_id and sess_row:
                curr_node_id = sess_row.get("current_node_id")
            if not curr_node_id and eff_curr_loc:
                curr_node_id = db.resolve_node_id_from_location(
                    session_id, eff_curr_loc, preferred_realm_id=eff_realm_id
                )

            if curr_node_id and curr_node_id not in node_by_id and hasattr(db.world, "_LEGACY_NODE_ID_ALIASES"):
                curr_node_id = db.world._LEGACY_NODE_ID_ALIASES.get(curr_node_id, curr_node_id)

            from .room_tree import (
                CONTAINER_SPACE_ROLES,
                get_descendants_in_memory,
                get_node_space_role,
                get_owning_facility_in_memory,
                get_room_depth_below_facility_in_memory,
                is_unit_interior_hidden,
            )

            room_eval_ctx = {
                **eval_ctx,
                "current_node_id": str(curr_node_id or ""),
                "current_day": curr_day,
            }
            owned_prop_ids: set[str] = set()
            for _pp in (eval_ctx.get("player_properties") or ()):
                if isinstance(_pp, Mapping):
                    for _pk in ("facility_node_id", "node_id", "unit_node_id"):
                        _pv = str(_pp.get(_pk) or "").strip()
                        if _pv:
                            owned_prop_ids.add(_pv)
                elif isinstance(_pp, str) and _pp.strip():
                    owned_prop_ids.add(_pp.strip())

            # Compute hidden unit interiors (map every hidden descendant to the outermost locked unit container)
            hidden_unit_ids: set[str] = set()
            for _wn in all_nodes:
                if not isinstance(_wn, dict) or str(_wn.get("node_type") or "").upper() != "ROOM":
                    continue
                if get_node_space_role(_wn) in CONTAINER_SPACE_ROLES and is_unit_interior_hidden(
                    _wn, node_by_id, eval_ctx=room_eval_ctx
                ):
                    _uid = str(_wn.get("node_id") or "").strip()
                    if _uid:
                        hidden_unit_ids.add(_uid)
            hidden_desc_to_unit: dict[str, str] = {}
            for _u_nid in hidden_unit_ids:
                _has_hidden_anc = False
                _ptr = str((node_by_id.get(_u_nid) or {}).get("parent_id") or "").strip()
                _seen_p: set[str] = {_u_nid}
                while _ptr and _ptr not in _seen_p:
                    _seen_p.add(_ptr)
                    if _ptr in hidden_unit_ids:
                        _has_hidden_anc = True
                        break
                    _p_obj = node_by_id.get(_ptr)
                    if not _p_obj or str(_p_obj.get("node_type") or "").upper() != "ROOM":
                        break
                    _ptr = str(_p_obj.get("parent_id") or "").strip()
                if _has_hidden_anc:
                    continue
                for _desc in get_descendants_in_memory(_u_nid, node_by_id):
                    _d_nid = str(_desc.get("node_id") or "").strip()
                    if _d_nid and _d_nid != _u_nid:
                        hidden_desc_to_unit[_d_nid] = _u_nid

            _curr_nid_str = str(curr_node_id or "").strip()
            hidden_occ_node_ids: set[str] = set(hidden_desc_to_unit.keys())
            for _u_nid in hidden_unit_ids:
                if _u_nid == _curr_nid_str:
                    continue
                _u_desc_ids = {
                    str(_d.get("node_id") or "").strip()
                    for _d in get_descendants_in_memory(_u_nid, node_by_id)
                    if str(_d.get("node_id") or "").strip()
                }
                if _curr_nid_str and _curr_nid_str in _u_desc_ids:
                    continue
                hidden_occ_node_ids.add(_u_nid)
            for _wn in all_nodes:
                if not isinstance(_wn, dict) or str(_wn.get("node_type") or "").upper() != "ROOM":
                    continue
                _w_nid = str(_wn.get("node_id") or "").strip()
                if not _w_nid or _w_nid == _curr_nid_str:
                    continue
                _w_st = eval_ctx["state_by_id"].get(_w_nid) or _parse_room_state_dict(_wn)
                if _w_st.get("is_hidden") and not _w_st.get("discovered"):
                    hidden_occ_node_ids.add(_w_nid)
                    for _wd in get_descendants_in_memory(_w_nid, node_by_id):
                        _wd_nid = str(_wd.get("node_id") or "").strip()
                        if _wd_nid and _wd_nid != _curr_nid_str:
                            hidden_occ_node_ids.add(_wd_nid)

            occ_by_node = build_location_occupancy_index(
                session_id,
                scen_key=scen_key,
                curr_day=curr_day,
                curr_min=curr_min,
                node_by_id=node_by_id,
                session=sess_row if isinstance(sess_row, dict) else None,
                curr_node_id=_curr_nid_str,
                hidden_node_ids=hidden_occ_node_ids if hidden_occ_node_ids else None,
            )

            # Single-source Dijkstra from current node across world_edges + room/facility links
            import heapq
            from collections import defaultdict
            all_edges = db.get_session_world_edges(session_id) or []
            if session_id:
                for zn_node in all_nodes:
                    _z_r = get_realm_rules(zn_node) if str(zn_node.get("node_type") or "").upper() == "REALM" else None
                    _ = _z_r

            dist_map: dict[str, int] = {}
            if curr_node_id and all_nodes:
                adj = defaultdict(list)
                for e in all_edges:
                    u, v = e.get("from_node_id"), e.get("to_node_id")
                    etype = str(e.get("edge_type") or "")
                    w = max(1, int(e.get("travel_minutes") or 2))
                    if not u or not v:
                        continue
                    if has_realms and eff_realm_id:
                        u_r = get_node_realm_id_in_memory(str(u), realm_nodes_map)
                        v_r = get_node_realm_id_in_memory(str(v), realm_nodes_map)
                        is_intra_leyline_open = (
                            u_r == eff_realm_id
                            and v_r == eff_realm_id
                            and etype == "leyline_spirit_passage"
                            and int(e.get("is_locked") or 0) == 0
                        )
                        if u_r != eff_realm_id or v_r != eff_realm_id or (etype in PORTAL_EDGE_TYPES and not is_intra_leyline_open):
                            continue
                    adj[u].append((v, w))
                    if e.get("is_bidirectional", 1):
                        adj[v].append((u, w))
                mega_ids = {
                    "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
                    "loc_general_hospital", "loc_theme_park", "loc_eastern_temple",
                    "loc_botanical_zoo", "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
                }
                for n in all_nodes:
                    pid, nid = n.get("parent_id"), n.get("node_id")
                    if pid and nid and ((n.get("node_type") == "ROOM" and pid not in mega_ids) or pid == curr_node_id):
                        adj[pid].append((nid, 1))
                        adj[nid].append((pid, 1))
                dist_map[curr_node_id] = 0
                pq = [(0, curr_node_id)]
                while pq:
                    d_u, u_id = heapq.heappop(pq)
                    if d_u > dist_map.get(u_id, 10**9):
                        continue
                    for v_id, w_uv in adj.get(u_id, []):
                        nd = d_u + w_uv
                        if nd < dist_map.get(v_id, 10**9):
                            dist_map[v_id] = nd
                            heapq.heappush(pq, (nd, v_id))

            curr_node_obj = node_by_id.get(curr_node_id) if curr_node_id else None
            _curr_fac_obj = (
                get_owning_facility_in_memory(curr_node_id, node_by_id)
                if (curr_node_obj and curr_node_obj.get("node_type") == "ROOM")
                else curr_node_obj
            )
            curr_fac_id = str((_curr_fac_obj or {}).get("node_id") or curr_node_id or "")

            from .seeding import has_player_nsfw_salon_membership_or_standing, reveal_hidden_club_facility
            has_nsfw_club_access = has_player_nsfw_salon_membership_or_standing(
                session_id,
                session=sess_row if isinstance(sess_row, dict) else None,
                for_atlas_visibility=True,
            )

            entries_by_marker: dict[str, list[dict]] = {}
            entries_by_node_id: dict[str, list[dict]] = {}
            for wpe in wp_entries:
                m_key = wpe.get("marker") or ""
                if m_key:
                    entries_by_marker.setdefault(m_key, []).append(wpe)
                n_key = wpe.get("target_node_id") or ""
                if n_key:
                    entries_by_node_id.setdefault(n_key, []).append(wpe)

            for z_item in summary_list:
                z_nm = z_item["zone_name"]
                is_same_z = bool(z_item.get("is_current"))
                zone_min_candidates = []
                visible_primaries = []
                for p_item in z_item.get("primary_locations", []):
                    p_nm = p_item["name"]
                    val_str = f"{z_nm} ➔ {p_nm}"
                    pnid = (
                        fac_zone_id_by_name_lower.get(p_nm.strip().lower())
                        if not any(sep in p_nm for sep in ("->", "➔", ">", "/"))
                        else None
                    )
                    if not pnid:
                        pnid = db.resolve_node_id_from_location(
                            session_id,
                            val_str,
                            prefer_facility=True,
                            preferred_realm_id=eff_realm_id,
                        )
                    is_here_place = bool(
                        (pnid and pnid == curr_fac_id)
                        or (is_same_z and curr_p and curr_p.strip().lower() == p_nm.strip().lower())
                    )
                    p_item["is_current_place"] = is_here_place
                    if pnid:
                        _raw_desc_rooms = [
                            d for d in get_descendants_in_memory(pnid, node_by_id)
                            if str(d.get("node_type") or "").upper() == "ROOM"
                        ]
                        child_rooms = [
                            d for d in _raw_desc_rooms
                            if str(d.get("node_id") or "") not in hidden_desc_to_unit
                        ]
                        _hidden_unrev_local: set[str] = set()
                        for _d in child_rooms:
                            _d_nid = str(_d.get("node_id") or "")
                            _d_st = eval_ctx["state_by_id"].get(_d_nid) or _parse_room_state_dict(_d)
                            if _d_st.get("is_hidden") and not _d_st.get("discovered") and _d_nid != curr_node_id:
                                _hidden_unrev_local.add(_d_nid)
                        if _hidden_unrev_local:
                            for _uh in list(_hidden_unrev_local):
                                for _uh_d in get_descendants_in_memory(_uh, node_by_id):
                                    _uh_did = str(_uh_d.get("node_id") or "")
                                    if _uh_did:
                                        _hidden_unrev_local.add(_uh_did)
                            child_rooms = [
                                d for d in child_rooms
                                if str(d.get("node_id") or "") not in _hidden_unrev_local
                            ]
                    else:
                        child_rooms = []

                    if is_here_place:
                        p_mins = 0
                    elif pnid and pnid in dist_map:
                        p_mins = max(1, dist_map[pnid])
                    elif child_rooms and any(cr["node_id"] in dist_map for cr in child_rooms):
                        p_mins = max(1, min(dist_map[cr["node_id"]] for cr in child_rooms if cr["node_id"] in dist_map))
                    elif eff_curr_loc:
                        p_mins = calculate_route_travel_time(eff_curr_loc, val_str, scen_key=scen_key, session_id=0)
                    else:
                        p_mins = 4 if is_same_z else 15

                    p_item["travel_minutes"] = p_mins
                    p_item["travel_tag"] = format_travel_eta_tag(p_mins, is_same_zone=is_same_z, scen_key=scen_key, is_here=is_here_place)
                    if not is_here_place:
                        zone_min_candidates.append(p_mins)

                    if pnid:
                        acc = get_node_effective_access_info(
                            session_id,
                            pnid,
                            current_day=curr_day,
                            current_minute=curr_min,
                            scen_key=scen_key,
                            session=sess_row if isinstance(sess_row, dict) else None,
                            quest_gate_snapshot=eval_ctx["quest_gate_snapshot"],
                            eval_ctx=eval_ctx,
                        )
                        p_occ = occ_by_node.get(pnid, {"known_npcs": [], "unmet_count": 0})
                        p_item["node_id"] = pnid
                        p_item["access_tier"] = acc.get("access_tier", "open")
                        p_item["access_badge"] = acc.get("status_badge", "Open")
                        p_item["is_curfew_active"] = acc.get("curfew_active", False)
                        p_item["schedule_locked"] = acc.get("schedule_locked", False)
                        p_item["is_trespassing"] = acc.get("is_trespassing", False)
                        p_item["is_unlocked"] = acc.get("is_unlocked", False)
                        p_item["scene_residue"] = acc.get("scene_residue") or p_item.get("scene_residue") or ""
                        full_known_npcs = list(p_occ["known_npcs"])
                        p_item["known_npcs_here"] = full_known_npcs
                        p_item["known_npcs_total"] = len(full_known_npcs)
                        p_item["unmet_activity_count"] = p_occ["unmet_count"]
                        if _is_anom_atlas and _anom_resolve_fn and _anom_meta_fn:
                            try:
                                _p_anom_spec = _anom_resolve_fn(
                                    node_id=pnid,
                                    location_str=val_str,
                                    curr_node=node_by_id.get(pnid),
                                    node_match_index=_anom_node_match_index,
                                )
                                if _p_anom_spec and _p_anom_spec.get("site_type") != "embedded_wing":
                                    p_item["anomalous_site_meta"] = _anom_meta_fn(
                                        session_id,
                                        _p_anom_spec,
                                        current_minute=curr_min,
                                        current_day=curr_day,
                                        scen_key=scen_key,
                                        world_nodes=all_nodes,
                                        resonator_status=_anom_res_stat,
                                    )
                            except Exception:
                                pass

                        from .residences import is_unpurchased_realty_node
                        unbought_realty = is_unpurchased_realty_node(
                            session_id,
                            pnid,
                            session=sess_row,
                            player_properties=eval_ctx["player_properties"],
                        )
                        if unbought_realty:
                            p_item["is_unpurchased_realty"] = True
                            p_item["realty_price"] = int(unbought_realty.get("price") or 0)
                            p_item["realty_property_id"] = str(unbought_realty.get("property_id") or "")
                            p_item["sub_location_details"] = []
                            p_item["sub_locations"] = []
                            p_item["room_tree"] = []
                            p_item["total_room_count"] = 0
                            p_item["known_npcs_by_room"] = []
                            child_rooms = []

                        _has_valid_curr_nid = bool(curr_node_id and curr_node_id in node_by_id)
                        sub_details = []
                        for cr in child_rooms:
                            cr_id = str(cr["node_id"])
                            cr_name = cr.get("name", "")
                            cr_role = get_node_space_role(cr)
                            cr_depth = get_room_depth_below_facility_in_memory(cr_id, node_by_id)
                            cr_parent_id = str(cr.get("parent_id") or "")
                            cr_unit_hidden = cr_id in hidden_unit_ids
                            cr_is_here = bool(
                                cr_id == curr_node_id
                                if _has_valid_curr_nid
                                else (is_here_place and curr_sub and curr_sub.strip().lower() == cr_name.strip().lower())
                            )
                            if cr_is_here:
                                cr_mins = 0
                            elif cr_id in dist_map:
                                cr_mins = max(1, dist_map[cr_id])
                            elif is_here_place:
                                cr_mins = 3 if pnid in {
                                    "loc_agency_hq", "loc_private_hq_1", "loc_private_hq_2",
                                    "loc_general_hospital", "loc_theme_park", "loc_eastern_temple",
                                    "loc_botanical_zoo", "loc_cult_sanctum_hq", "loc_clandestine_syndicate_hq",
                                } else 1
                            else:
                                cr_mins = max(1, p_mins + 1)

                            cr_acc = get_node_effective_access_info(
                                session_id,
                                cr_id,
                                current_day=curr_day,
                                current_minute=curr_min,
                                scen_key=scen_key,
                                session=sess_row if isinstance(sess_row, dict) else None,
                                quest_gate_snapshot=eval_ctx["quest_gate_snapshot"],
                                eval_ctx=eval_ctx,
                            )
                            cr_occ = occ_by_node.get(cr_id, {"known_npcs": [], "unmet_count": 0})
                            if not p_item.get("scene_residue") and cr_acc.get("scene_residue"):
                                p_item["scene_residue"] = cr_acc.get("scene_residue")
                            cr_meta: dict[str, Any] = eval_ctx["state_by_id"].get(cr_id) or {}
                            cr_is_transit = bool(cr.get("is_transit_hub") or cr_meta.get("is_transit_hub"))
                            cr_is_faction_hq = bool(
                                cr_meta.get("is_faction_hq")
                                or location_has_faction_hq(
                                    cr_name,
                                    session_id=session_id,
                                    preloaded_factions=session_factions,
                                )
                            )
                            cr_is_minor_hq = bool(cr_meta.get("is_minor_club_hq"))
                            cr_has_board = False if cr_role == "alcove" else bool(
                                cr_meta.get("has_bounty_board")
                                or cr_is_minor_hq
                                or location_has_bounty_board(
                                    cr_name,
                                    scen_key=scen_key,
                                    node=cr,
                                    session_id=session_id,
                                    node_id=cr_id,
                                )
                            )
                            from mechanics.characters.physical_state.venues_barriers import classify_venue_privacy_tier
                            cr_privacy_tier = classify_venue_privacy_tier(
                                location_str=cr_name,
                                node_id=cr_id,
                                node=cr,
                                state_meta=cr_meta,
                            )
                            cr_is_private = cr_privacy_tier == "private"
                            cr_is_discreet = cr_privacy_tier == "discreet"
                            cr_allow_parent_service = bool(cr_meta.get("allow_parent_service"))
                            cr_is_secluded_non_shop = (
                                (not cr_is_minor_hq)
                                and (not cr_meta.get("has_merchant_shop"))
                                and (not cr_allow_parent_service)
                                and (cr_is_private or cr_is_discreet)
                            )
                            cr_has_shop = False if cr_is_secluded_non_shop else bool(
                                cr_meta.get("has_merchant_shop")
                                or cr_is_minor_hq
                                or location_has_merchant_shop(cr_name, scen_key=scen_key)
                            )
                            cr_is_home = bool(
                                cr_id in owned_prop_ids
                                or cr_meta.get("is_player_owned") is True
                                or cr_meta.get("player_owned") is True
                                or cr_meta.get("owned_by_player") is True
                            )
                            cr_is_patron_dwelling = bool(cr_meta.get("is_patron_dwelling"))
                            cr_access_tier = str(cr_acc.get("access_tier") or "open").strip().lower()
                            cr_feature_icon_set: set[str] = set()
                            if cr_is_faction_hq:
                                cr_feature_icon_set.add("hq")
                            if cr_has_board:
                                cr_feature_icon_set.add("board")
                            if cr_has_shop:
                                cr_feature_icon_set.add("shop")
                            if cr_is_transit:
                                cr_feature_icon_set.add("transit")
                            if cr_is_home:
                                cr_feature_icon_set.add("home")
                            if cr_is_patron_dwelling:
                                cr_feature_icon_set.add("patron")
                            if cr_role in CONTAINER_SPACE_ROLES:
                                cr_feature_icon_set.add("unit")
                            if cr_role == "alcove":
                                cr_feature_icon_set.add("alcove")
                            if cr_is_discreet:
                                cr_feature_icon_set.add("discreet")
                            if cr_is_private:
                                cr_feature_icon_set.add("private")
                            if cr_access_tier == "restricted":
                                cr_feature_icon_set.add("restricted")
                            cr_feature_icons = _order_feature_icons(cr_feature_icon_set)
                            cr_badges: list[str] = []
                            if cr_is_faction_hq:
                                cr_badges.append("🏛️")
                            if cr_has_board:
                                _, cr_nb_emoji = get_notice_board_label(scen_key)
                                cr_badges.append(cr_nb_emoji)
                            if cr_has_shop:
                                cr_badges.append("🛍️")
                            if cr_is_transit:
                                cr_badges.append("🚀")
                            if cr_is_private:
                                cr_badges.append("🔒")
                            elif cr_is_discreet:
                                cr_badges.append("🤫")
                            cr_sub_meta = None
                            if _is_anom_atlas and _anom_resolve_fn and _anom_meta_fn:
                                try:
                                    _cr_spec = _anom_resolve_fn(
                                        node_id=cr_id,
                                        location_str=cr_name,
                                        curr_node=cr,
                                        node_match_index=_anom_node_match_index,
                                    )
                                    if _cr_spec and _cr_spec.get("site_type") == "embedded_wing":
                                        cr_sub_meta = _anom_meta_fn(
                                            session_id,
                                            _cr_spec,
                                            current_minute=curr_min,
                                            current_day=curr_day,
                                            scen_key=scen_key,
                                            world_nodes=all_nodes,
                                            resonator_status=_anom_res_stat,
                                        )
                                except Exception:
                                    cr_sub_meta = None
                            cr_raw_enc = cr.get("is_enclosed")
                            cr_is_enclosed = bool(int(cr_raw_enc)) if cr_raw_enc is not None else True
                            sub_details.append({
                                "node_id": cr_id,
                                "parent_node_id": cr_parent_id,
                                "name": cr_name,
                                "depth": max(1, int(cr_depth or 1)),
                                "space_role": cr_role,
                                "is_enclosed": cr_is_enclosed,
                                "is_dynamic": bool(int(cr.get("is_dynamic") or 0)),
                                "unit_interior_hidden": cr_unit_hidden,
                                "descendant_count": 0,
                                "feature_icons": cr_feature_icons,
                                "is_current_room": cr_is_here,
                                "is_current_ancestor": False,
                                "travel_minutes": cr_mins,
                                "travel_tag": format_travel_eta_tag(cr_mins, is_same_zone=is_same_z, scen_key=scen_key, is_here=cr_is_here),
                                "weather_delay_minutes": 0,
                                "weather_delayed": False,
                                "props": get_node_props(
                                    session_id,
                                    cr_id,
                                    scenario_key=scen_key,
                                    char_name=char_name,
                                    props_ctx=props_ctx,
                                ),
                                "access_tier": cr_acc.get("access_tier", "open"),
                                "access_badge": cr_acc.get("status_badge", "Open"),
                                "is_curfew_active": bool(cr_acc.get("curfew_active", False)),
                                "schedule_locked": bool(cr_acc.get("schedule_locked", False)),
                                "is_unlocked": cr_acc.get("is_unlocked", False),
                                "scene_residue": cr_acc.get("scene_residue") or "",
                                "known_npcs_here": list(cr_occ["known_npcs"]),
                                "known_npcs_total": len(cr_occ["known_npcs"]),
                                "unmet_activity_count": cr_occ["unmet_count"],
                                "is_transit_hub": cr_is_transit,
                                "is_faction_hq": cr_is_faction_hq,
                                "is_minor_club_hq": cr_is_minor_hq,
                                "has_bounty_board": cr_has_board,
                                "has_merchant_shop": cr_has_shop,
                                "is_private": cr_is_private,
                                "is_discreet": cr_is_discreet,
                                "is_patron_dwelling": cr_is_patron_dwelling,
                                "privacy_tier": cr_privacy_tier,
                                "badges": cr_badges,
                                "anomalous_site_meta": cr_sub_meta,
                                "_is_entrance": bool(cr_meta.get("is_entrance") or cr.get("is_entrance")),
                            })
                        p_item["sub_location_details"] = sub_details

                    _assign_tier3_markers_for_place(
                        p_item,
                        z_nm,
                        entries_by_marker,
                        entries_by_node_id,
                        child_rooms,
                        curr_sub,
                        is_here_place,
                        is_same_z,
                        scen_key,
                        _classify_waypoint_marker,
                        hidden_desc_to_unit=hidden_desc_to_unit,
                        node_by_id=node_by_id,
                        session_id=session_id,
                    )

                    # Build recursive room_tree from real parent_id chains
                    final_subs = list(p_item.get("sub_location_details") or [])
                    sub_ids_present = {
                        str(sd.get("node_id") or "").strip()
                        for sd in final_subs
                        if str(sd.get("node_id") or "").strip()
                    }
                    tree_children_by_parent: dict[str, list[dict]] = {}
                    tree_roots: list[dict] = []
                    for sd in final_subs:
                        sd_pid = str(sd.get("parent_node_id") or "").strip()
                        if sd_pid and sd_pid in sub_ids_present and sd_pid != str(sd.get("node_id") or "").strip():
                            tree_children_by_parent.setdefault(sd_pid, []).append(sd)
                        else:
                            tree_roots.append(sd)

                    def _build_room_node(sd_src: dict) -> tuple[dict, set[str]]:
                        node_out = {k: v for k, v in sd_src.items() if k != "_is_entrance"}
                        nid_src = str(node_out.get("node_id") or "").strip()
                        own_npc_lows = {
                            str(kn.get("name") or "").strip().lower()
                            for kn in (node_out.get("known_npcs_here") or [])
                            if isinstance(kn, Mapping) and str(kn.get("name") or "").strip()
                        }
                        if node_out.get("unit_interior_hidden"):
                            node_out["children"] = []
                            node_out["descendant_count"] = 0
                            node_out["is_current_ancestor"] = False
                            node_out["known_npcs_total"] = len(own_npc_lows)
                            return node_out, own_npc_lows
                        raw_kids = tree_children_by_parent.get(nid_src, ())
                        built_pairs = [_build_room_node(rk) for rk in raw_kids]
                        built_pairs.sort(
                            key=lambda pair: (
                                0 if (pair[0].get("is_current_room") or pair[0].get("is_current_ancestor")) else 1,
                                0 if pair[0].get("quest_markers") else 1,
                                0 if (
                                    (node_by_id.get(str(pair[0].get("node_id") or "")) or {}).get("is_entrance")
                                    or (eval_ctx["state_by_id"].get(str(pair[0].get("node_id") or "")) or {}).get("is_entrance")
                                ) else 1,
                                str(pair[0].get("name") or "").lower(),
                            )
                        )
                        children_nodes = [pair[0] for pair in built_pairs]
                        npc_union = set(own_npc_lows)
                        for _kid, kid_npcs in built_pairs:
                            npc_union.update(kid_npcs)
                        node_out["children"] = children_nodes
                        node_out["descendant_count"] = sum(
                            1 + int(c.get("descendant_count") or 0) for c in children_nodes
                        )
                        node_out["is_current_ancestor"] = any(
                            bool(c.get("is_current_room") or c.get("is_current_ancestor"))
                            for c in children_nodes
                        )
                        if any(
                            bool(c.get("is_patron_dwelling")) or ("patron" in (c.get("feature_icons") or ()))
                            for c in children_nodes
                        ):
                            kid_icons = set(node_out.get("feature_icons") or ())
                            kid_icons.add("patron")
                            node_out["feature_icons"] = _order_feature_icons(kid_icons)
                        node_out["known_npcs_total"] = len(npc_union)
                        return node_out, npc_union

                    root_pairs = [_build_room_node(r) for r in tree_roots]
                    root_pairs.sort(
                        key=lambda pair: (
                            0 if (pair[0].get("is_current_room") or pair[0].get("is_current_ancestor")) else 1,
                            0 if pair[0].get("quest_markers") else 1,
                            0 if (
                                (node_by_id.get(str(pair[0].get("node_id") or "")) or {}).get("is_entrance")
                                or (eval_ctx["state_by_id"].get(str(pair[0].get("node_id") or "")) or {}).get("is_entrance")
                            ) else 1,
                            str(pair[0].get("name") or "").lower(),
                        )
                    )
                    room_tree = [pair[0] for pair in root_pairs]

                    flat_sub_details: list[dict] = []
                    room_feature_icons: set[str] = set()
                    has_explicit_room_transit = False
                    known_npcs_by_room: list[dict[str, Any]] = []
                    seen_room_npc_lows: set[str] = set()

                    def _flatten_room_tree(nodes: list[dict]) -> None:
                        nonlocal has_explicit_room_transit
                        for nd in nodes:
                            flat_sub_details.append({k: v for k, v in nd.items() if k != "children"})
                            for ic in (nd.get("feature_icons") or ()):
                                if ic != "transit":
                                    room_feature_icons.add(ic)
                            nd_id = str(nd.get("node_id") or "").strip()
                            nd_meta = (eval_ctx["state_by_id"].get(nd_id) or {}) if nd_id else {}
                            if (
                                bool(nd_meta.get("is_transit_hub"))
                                or bool(nd_meta.get("portals"))
                                or (
                                    nd_id in ("sub_kitsune_inner_plaza", "sub_bunian_inner_plaza", "sub_ghoul_inner_plaza")
                                    and bool(nd.get("is_transit_hub"))
                                )
                            ):
                                has_explicit_room_transit = True
                            direct_names: list[str] = []
                            for kn in (nd.get("known_npcs_here") or []):
                                kn_nm = str(kn.get("name") or "").strip() if isinstance(kn, Mapping) else str(kn or "").strip()
                                if kn_nm and kn_nm not in direct_names:
                                    direct_names.append(kn_nm)
                                    seen_room_npc_lows.add(kn_nm.lower())
                            if direct_names:
                                known_npcs_by_room.append({
                                    "room_name": str(nd.get("name") or ""),
                                    "npc_names": direct_names,
                                })
                            _flatten_room_tree(nd.get("children") or [])

                    _flatten_room_tree(room_tree)
                    p_item["room_tree"] = room_tree
                    p_item["total_room_count"] = len(flat_sub_details)
                    if not p_item.get("is_unpurchased_realty"):
                        p_item["sub_location_details"] = flat_sub_details
                        p_item["sub_locations"] = [str(sd.get("name") or "") for sd in flat_sub_details]

                    leftover_fac_npcs: list[str] = []
                    for kn in (p_item.get("known_npcs_here") or []):
                        kn_nm = str(kn.get("name") or "").strip() if isinstance(kn, Mapping) else str(kn or "").strip()
                        if kn_nm and kn_nm.lower() not in seen_room_npc_lows and kn_nm not in leftover_fac_npcs:
                            leftover_fac_npcs.append(kn_nm)
                    if leftover_fac_npcs:
                        known_npcs_by_room.append({
                            "room_name": str(p_item.get("name") or ""),
                            "npc_names": leftover_fac_npcs,
                        })
                    p_item["known_npcs_by_room"] = known_npcs_by_room

                    fac_feature_icons: set[str] = set(room_feature_icons)
                    fac_node_obj = node_by_id.get(pnid) if pnid else None
                    fac_meta_obj = (eval_ctx["state_by_id"].get(pnid) or {}) if pnid else {}
                    if location_has_faction_hq(p_nm, session_id=session_id, preloaded_factions=session_factions) or fac_meta_obj.get("is_faction_hq"):
                        fac_feature_icons.add("hq")
                    if location_has_bounty_board(p_nm, scen_key=scen_key, node=fac_node_obj, session_id=session_id, node_id=pnid or "") or fac_meta_obj.get("has_bounty_board"):
                        fac_feature_icons.add("board")
                    if location_has_merchant_shop(p_nm, scen_key=scen_key) or fac_meta_obj.get("has_merchant_shop"):
                        fac_feature_icons.add("shop")
                    if bool((fac_node_obj or {}).get("is_transit_hub") or fac_meta_obj.get("is_transit_hub") or has_explicit_room_transit):
                        fac_feature_icons.add("transit")
                    if bool((preloaded_p_house and p_nm == preloaded_p_house) or (pnid and pnid in owned_prop_ids)):
                        fac_feature_icons.add("home")
                    fac_access_tier = str(p_item.get("access_tier") or "open").strip().lower()
                    if fac_access_tier == "restricted":
                        fac_feature_icons.add("restricted")
                    elif fac_access_tier == "private":
                        fac_feature_icons.add("private")
                    p_item["feature_icons"] = _order_feature_icons(fac_feature_icons)

                    p_state_meta = (eval_ctx["state_by_id"].get(pnid) or {}) if pnid else {}
                    if p_state_meta.get("is_hidden") and not p_state_meta.get("discovered"):
                        is_club_revealed = bool(
                            is_here_place
                            or p_item.get("quest_markers")
                            or (pnid and (pnid == "loc_nsfw_club_facility" or p_state_meta.get("nsfw_only")) and (has_nsfw_club_access or p_item.get("is_unlocked")))
                        )
                        if not is_club_revealed:
                            continue
                        if pnid and session_id and not readonly_mode:
                            try:
                                reveal_hidden_club_facility(session_id, pnid)
                            except Exception:
                                pass
                    visible_primaries.append(p_item)
                if len(visible_primaries) != len(z_item.get("primary_locations", [])):
                    z_item["primary_locations"] = visible_primaries
                    z_item["places_count"] = len(visible_primaries)

                rebuilt_z_markers: list[dict] = []
                z_tag_merge = {t for t in (z_item.get("active_tags") or []) if t not in _QUEST_TAG_PRIORITY}
                for p_vis in z_item.get("primary_locations", []):
                    for sd in (p_vis.get("sub_location_details") or []):
                        for qm in (sd.get("quest_markers") or []):
                            rebuilt_z_markers.append({
                                "place_name": p_vis["name"],
                                "sub_name": sd["name"],
                                "value": sd.get("value") or f"{z_nm} ➔ {p_vis['name']} ➔ {sd['name']}",
                                "marker": qm,
                                "quest_tag": sd.get("quest_tag") or p_vis.get("quest_tag", ""),
                            })
                    for qm in (p_vis.get("direct_quest_markers") or []):
                        rebuilt_z_markers.append({
                            "place_name": p_vis["name"],
                            "sub_name": "",
                            "value": p_vis.get("value") or f"{z_nm} ➔ {p_vis['name']}",
                            "marker": qm,
                            "quest_tag": p_vis.get("direct_quest_tag") or p_vis.get("quest_tag", ""),
                        })
                    z_tag_merge.update(p_vis.get("sub_quest_tags") or [])
                    z_tag_merge.update(p_vis.get("direct_quest_tags") or [])
                z_item["quest_markers"] = rebuilt_z_markers
                z_item["quest_count"] = len(rebuilt_z_markers)
                z_item["active_tags"] = sorted(z_tag_merge)

                if is_same_z:
                    z_item["travel_minutes"] = 0
                    z_item["travel_tag"] = "Here"
                else:
                    z_mins = min(zone_min_candidates) if zone_min_candidates else (
                        calculate_route_travel_time(eff_curr_loc, z_nm, scen_key=scen_key, session_id=0) if eff_curr_loc else 15
                    )
                    z_item["travel_minutes"] = z_mins
                    z_item["travel_tag"] = format_travel_eta_tag(z_mins, is_same_zone=False, scen_key=scen_key, is_here=False)
        except Exception:
            pass

    for z_item in summary_list:
        is_same_z = bool(z_item.get("is_current"))
        if "travel_tag" not in z_item:
            z_mins = 0 if is_same_z else (calculate_route_travel_time(eff_curr_loc, z_item["zone_name"], scen_key=scen_key, session_id=0) if eff_curr_loc else 15)
            z_item["travel_minutes"] = z_mins
            z_item["travel_tag"] = format_travel_eta_tag(z_mins, is_same_zone=False, scen_key=scen_key, is_here=is_same_z)
        for p_item in z_item.get("primary_locations", []):
            if "travel_tag" not in p_item:
                is_here_p = bool(is_same_z and curr_p and curr_p.strip().lower() == p_item["name"].strip().lower())
                p_mins = 0 if is_here_p else (calculate_route_travel_time(eff_curr_loc, p_item["value"], scen_key=scen_key, session_id=0) if eff_curr_loc else (4 if is_same_z else 15))
                p_item["is_current_place"] = is_here_p
                p_item["travel_minutes"] = p_mins
                p_item["travel_tag"] = format_travel_eta_tag(p_mins, is_same_zone=is_same_z, scen_key=scen_key, is_here=is_here_p)
            p_item.setdefault("direct_quest_markers", list(p_item.get("quest_markers") or []))
            p_item.setdefault("direct_quest_tag", p_item.get("quest_tag", ""))
            p_item.setdefault("direct_quest_tags", _summarize_quest_markers(p_item["direct_quest_markers"], _classify_waypoint_marker)[0])
            p_item.setdefault("sub_quest_count", 0)
            p_item.setdefault("sub_quest_tags", [])
            p_item.setdefault("room_tree", [])
            p_item.setdefault("total_room_count", 0)
            p_item.setdefault("known_npcs_by_room", [])
            p_item.setdefault("feature_icons", [])

    return summary_list


from .seeding import ensure_session_locations_seeded
from .hierarchy import format_tiered_location_string, infer_zone_theme_fallback, parse_tiered_location, parse_zone_environment_data
from .attributes import (
    get_location_archetype, get_location_emoji, get_notice_board_label,
    get_zone_emoji, is_hub_location, is_location_engine_enabled,
    location_has_bounty_board, location_has_faction_hq, location_has_merchant_shop
)
