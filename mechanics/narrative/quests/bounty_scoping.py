"""Bounty scope classification, realm/site location filters, and deterministic anomalous fallbacks.

Belongs here: school/faction/generic board scoping, realm location filtering, and fallback bounty synthesizers.
Does not belong here: LLM board calls (`bounty_board.py`) or daily replenishment (`bounty_lifecycle.py`).
"""
from __future__ import annotations

from typing import Any

import db
from mechanics.narrative.scene.dossier_compiler import is_safe_sanctuary_location
from .bounty_catalog import (
    ANOMALOUS_BOUNTY_ARCHETYPES,
    ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS,
    resolve_bounty_archetype_key,
)


_ANOMALOUS_CONSOLIDATED_COMPLEX_IDS = {
    "loc_general_hospital",
    "loc_theme_park",
    "loc_eastern_temple",
    "loc_botanical_zoo",
}
_ANOMALOUS_SAFE_HQ_FACILITY_IDS = {
    "loc_agency_hq",
    "loc_private_hq_1",
    "loc_private_hq_2",
    "loc_player_house",
}


def _filter_locations_anti_self_target(locations: list[str], faction_arch: str = "") -> list[str]:
    """Ensures Cult and Syndicate bounties never assign raids or hostile dispatches against their own HQ/members."""
    arch = str(faction_arch or "").strip().lower()
    if arch == "cult_faction":
        self_tokens = (
            "loc_cult_sanctum_hq", "sub_cult_", "hidden sanctum", "ward-sealed threshold",
            "acolyte cloister", "resonant fracture altar", "sacrificial entity holding",
            "forbidden apocrypha", "abyssal conduit",
        )
    elif arch == "clandestine_faction":
        self_tokens = (
            "loc_clandestine_syndicate_hq", "sub_synd_", "shadow exchange",
            "biometric vault door", "mercenary security guardroom", "black-budget brokerage",
            "contraband entity auction", "weaponized cognitohazard", "directorate black-ledger",
        )
    else:
        return list(locations)
    def _is_self_hq(loc: Any) -> bool:
        loc_low = str(loc or "").lower()
        if "sub_cult_res_" in loc_low or "sub_synd_res_" in loc_low:
            return False
        return any(tok in loc_low for tok in self_tokens)

    filtered = [loc for loc in locations if not _is_self_hq(loc)]
    return filtered or list(locations)


def _should_wiretap_reveal_dossier(session_id: int | None, board_src: str) -> bool:
    """Syndicate Signal Wiretap perk: auto-reveals anomaly dossiers on Syndicate and Freelance bounties."""
    if not session_id:
        return False
    b_low = str(board_src or "").strip().lower()
    if b_low not in ("clandestine_faction", "freelance_app"):
        return False
    from mechanics.social.factions.factions_engine import get_anomalous_faction_state
    f_state = get_anomalous_faction_state(int(session_id))
    return str((f_state or {}).get("faction_archetype_key") or "").strip().lower() == "clandestine_faction"


def _get_session_curr_realm_id(session_id: int) -> str:
    if not session_id:
        return ""
    try:
        from mechanics.world.locations.realms import get_node_realm_id
        sess = db.get_session(session_id) or {}
        cur_nid = str(sess.get("current_node_id") or "").strip()
        if not cur_nid and sess.get("current_location"):
            cur_nid = db.resolve_node_id_from_location(session_id, sess["current_location"]) or ""
        return get_node_realm_id(session_id, cur_nid) if cur_nid else ""
    except Exception:
        return ""


def _filter_locs_by_realm(session_id: int, locs: list[str], curr_realm_id: str) -> list[str]:
    """Keeps only location strings belonging to curr_realm_id when realm boundaries exist."""
    if not session_id or not curr_realm_id or not locs:
        return list(locs)
    try:
        from mechanics.world.locations.realms import get_node_realm_id_in_memory
        nodes = db.get_session_world_nodes(session_id) or []
        if not any(str(n.get("node_type") or "").upper() == "REALM" for n in nodes):
            return list(locs)
        n_map = {n["node_id"]: n for n in nodes if n.get("node_id")}
        kept: list[str] = []
        for loc_str in locs:
            nid = db.resolve_node_id_from_location(session_id, loc_str, preferred_realm_id=curr_realm_id)
            if not nid or get_node_realm_id_in_memory(nid, n_map) == curr_realm_id:
                kept.append(loc_str)
        return kept
    except Exception:
        return list(locs)


def _build_cross_realm_expedition_hints(session_id: int, curr_realm_id: str) -> str:
    """Builds expedition hook hints pointing to discovered realms or locked Access Point hooks."""
    if not session_id or not curr_realm_id:
        return ""
    try:
        from mechanics.world.locations.realms import build_session_realm_summary
        r_sum = build_session_realm_summary(session_id)
        if not r_sum.get("show_realm_badge"):
            return ""
        gateways = list(r_sum.get("realm_gateways") or [])
        lines: list[str] = []
        for gw in gateways[:3]:
            ap_loc = gw.get("access_point_location") or gw.get("access_point_name") or ""
            tr_name = gw.get("target_realm_name") or ""
            if ap_loc and tr_name:
                status = "Locked Access Point Hook" if gw.get("is_locked") else "Open Gateway"
                lines.append(f"- Expedition Hook ({tr_name}, {status}): route Stage 1 via '{ap_loc}'")
        if not lines:
            return ""
        return (
            "\nOPTIONAL CROSS-REALM EXPEDITION ARCHETYPES (Rift Sealing, Off-World Hunt, Abyssal Purge):\n"
            + "\n".join(lines)
            + "\n- NEVER target rooms inside undiscovered hidden realms; point locked hooks to their Access Point.\n"
        )
    except Exception:
        return ""


def _collect_anomalous_bounty_candidate_locations(
    session_id: int,
    scen_key: str,
    exclude_faction_arch: str = "",
) -> list[str]:
    """
    Collects candidate field locations for Anomalous Incursions bounties, expanding
    consolidated multi-wing complexes (`loc_general_hospital`, `loc_theme_park`,
    `loc_eastern_temple`, `loc_botanical_zoo`) to `Zone ➔ Complex ➔ Wing` while
    excluding safe Agency HQs, starter residences, and own outlaw HQ (`anti-self-targeting`).
    """
    ex_arch = str(exclude_faction_arch or "").strip().lower()
    candidates: list[str] = []
    if session_id:
        from mechanics.world.locations.residences import is_excluded_from_random_incursions
        sess: dict[str, Any] = {}
        player_props: list[dict[str, Any]] = []
        with db.ReadUnitOfWork():
            sess = db.get_session_meta(session_id) or {}
            player_props = db.get_player_properties(session_id) or []
            try:
                from mechanics.world.locations.realms import get_node_realm_id_in_memory
                curr_realm_id = _get_session_curr_realm_id(session_id)
                nodes = db.get_session_world_nodes(session_id) or []
                if nodes:
                    node_map = {n["node_id"]: n for n in nodes}
                    rooms_by_parent: dict[str, list[dict]] = {}
                    for n in nodes:
                        if n.get("node_type") == "ROOM" and n.get("parent_id"):
                            rooms_by_parent.setdefault(str(n["parent_id"]), []).append(n)
                    for n in nodes:
                        if n.get("node_type") != "FACILITY":
                            continue
                        nid = str(n.get("node_id") or "")
                        if curr_realm_id and get_node_realm_id_in_memory(nid, node_map) != curr_realm_id:
                            continue
                        if curr_realm_id == "realm_veiled_spirit_world" and str(n.get("parent_id") or "") not in (
                            "zone_spirit_wilds",
                            "zone_spirit_peaks",
                            "zone_spirit_mire",
                            "zone_spirit_boneyard",
                        ):
                            continue
                        if ex_arch == "cult_faction" and nid == "loc_cult_sanctum_hq":
                            continue
                        if ex_arch == "clandestine_faction" and nid == "loc_clandestine_syndicate_hq":
                            continue
                        if (
                            nid in _ANOMALOUS_SAFE_HQ_FACILITY_IDS
                            or nid.startswith("loc_hq_")
                            or is_excluded_from_random_incursions(
                                session_id,
                                node_id=nid,
                                parent_id=str(n.get("parent_id") or ""),
                                session=sess,
                                world_node=n,
                                world_node_loaded=True,
                                player_properties=player_props,
                            )
                        ):
                            continue
                        parent = node_map.get(n.get("parent_id"))
                        z_name = (parent["name"] if parent and str(parent.get("node_type") or "").upper() != "REALM" else "Metropolitan Grid")
                        if nid in _ANOMALOUS_CONSOLIDATED_COMPLEX_IDS:
                            for w in rooms_by_parent.get(nid, []):
                                if not w.get("name"):
                                    continue
                                if is_excluded_from_random_incursions(
                                    session_id,
                                    node_id=str(w.get("node_id") or ""),
                                    parent_id=str(w.get("parent_id") or ""),
                                    session=sess,
                                    world_node=w,
                                    world_node_loaded=True,
                                    player_properties=player_props,
                                ):
                                    continue
                                candidates.append(f"{z_name} ➔ {n['name']} ➔ {w['name']}")
                        elif n.get("name"):
                            candidates.append(f"{z_name} ➔ {n['name']}")
            except Exception:
                pass
        if not candidates:
            try:
                from mechanics.world.locations import get_discovered_primary_locations
                # Keep lazy seeding outside ReadUnitOfWork (ensure_session_locations_seeded writes when world_nodes is empty).
                zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
                with db.ReadUnitOfWork():
                    sess = db.get_session_meta(session_id) or sess
                    for z, prims in zones_dict.items():
                        for p in prims:
                            p_low = p.lower()
                            if "lobby" in p_low or "bedroom" in p_low or "hq" in p_low:
                                continue
                            loc_full = f"{z} ➔ {p}"
                            resolved_nid = db.resolve_node_id_from_location(session_id, loc_full, prefer_facility=True)
                            if is_excluded_from_random_incursions(
                                session_id,
                                node_id=resolved_nid or "",
                                location_str=loc_full,
                                session=sess,
                                player_properties=player_props,
                            ):
                                continue
                            candidates.append(loc_full)
            except Exception:
                pass
    if not candidates and not session_id:
        try:
            from mechanics.world.locations import get_discovered_primary_locations
            from mechanics.world.locations.residences import is_excluded_from_random_incursions
            zones_dict = get_discovered_primary_locations(session_id, scen_key) or {}
            for z, prims in zones_dict.items():
                for p in prims:
                    p_low = p.lower()
                    if "lobby" in p_low or "bedroom" in p_low or "hq" in p_low:
                        continue
                    loc_full = f"{z} ➔ {p}"
                    if is_excluded_from_random_incursions(session_id, node_id="", location_str=loc_full):
                        continue
                    candidates.append(loc_full)
        except Exception:
            pass
    return _filter_locations_anti_self_target(
        [c for c in candidates if not is_safe_sanctuary_location(c)],
        ex_arch,
    )


def _build_anomalous_fallback_bounties(
    session_id: int,
    board_key: str,
    default_loc: str,
    candidate_locations: list[str] | None = None,
    faction_name: str = "",
    seed_offset: int = 0,
) -> list[dict]:
    """Builds 3 deterministic scenario-specific bounties for Anomalous Incursions with faction flavor bias and pre-generated AnomalyBlueprints."""
    from mechanics.world.anomalies.anomaly_engine import generate_anomaly_blueprint

    sess = db.get_session(session_id) or {}
    scen_key = str(sess.get("scenario") or "anomalous_incursions")
    cur_min = int(sess.get("current_minute", 480) or 480)
    if session_id and _get_session_curr_realm_id(session_id) == "realm_veiled_spirit_world":
        frontier_rotations = (
            (
                "Cloud-Fang Crags Storm-Torii Clearance",
                "Discharge Storm-Split Torii Crackle",
                "Climb the gale-carved shale switchback of Storm-Split Torii Ridge and ground the surging fulgurite cairn.",
                "Cloud-Fang Crags — Storm-Riven Spirit Peaks ➔ Storm-Split Torii Ridge",
                "faction_spirit_kitsune",
                15,
                "Fulgurite Storm-Glass Shard",
            ),
            (
                "Sunken Lotus Mire Sanctuary Sweep",
                "Silence the Drowned Bronze Belfry Resonance",
                "Wade the ironwood boardwalk in Drowned Bell-Shrine Bog and quiet the wailing spirit-bell beneath the lotus.",
                "The Sunken Lotus Mire — Mist-Drowned Spirit Fen ➔ Drowned Bell-Shrine Bog",
                "faction_spirit_bunian",
                15,
                "Lotus-Verdigris Chime Bell",
            ),
            (
                "Ashen Barrowlands Pack Containment",
                "Cull the Feral Hollow Chalk-Wraiths",
                "Patrol Jackal-Watch Gallows Ridge in The Ashen Barrowlands and clear rogue anomalies stalking the moor.",
                "The Ashen Barrowlands — Morbid Graveyard Moor ➔ Jackal-Watch Gallows Ridge",
                "faction_spirit_ghoul",
                15,
                "Silver-Etched Myrrh Censer",
            ),
        )
        alt_frontier = frontier_rotations[abs(int(seed_offset or 0)) % len(frontier_rotations)]
        wilds_specs = (
            (
                "Corrupted Leyline Purge",
                "Purge Static-Choked Leyline Fracture",
                "Trace flickering city neon-static inside The Static-Choked Leyline Hollow and seal the bleeding fracture.",
                "The Weeping Bleedwood — Untamed Spirit Wilds ➔ The Static-Choked Leyline Hollow",
                "faction_spirit_bunian",
                15,
                "Cracked Leyline Amber Curio",
            ),
            (
                "Syndicate Spirit-Poacher Interception",
                "Dismantle Poacher Iron-Ward Snare",
                "Sweep the iron-warded ravine in The Weeping Bleedwood and shatter Syndicate poacher traps.",
                "The Weeping Bleedwood — Untamed Spirit Wilds ➔ Poacher's Iron-Ward Ravine",
                "faction_spirit_kitsune",
                15,
                "Dual-Realm Lantern Oil",
            ),
            alt_frontier,
        )
        spirit_results: list[dict] = []
        for idx_s, (q_tp, ttl, obj_t, tgt_l, fac_id_s, rep_r, reward_item_s) in enumerate(wilds_specs):
            bp_s = generate_anomaly_blueprint(
                session_id=session_id,
                seed_key=f"spirit_wilds_{seed_offset}_{idx_s}",
                scenario=scen_key,
                location=tgt_l,
                current_minute=cur_min,
                force_type="phenomenon" if idx_s == 0 else "entity",
                force_disposition="hostile",
                tier=2 + (idx_s % 2),
            )
            spirit_results.append({
                "quest_type": q_tp,
                "title": ttl,
                "objective": obj_t,
                "faction_id": fac_id_s,
                "reward_xp": 140 + (idx_s * 30),
                "reward_gold": 85 + (idx_s * 20),
                "reward_item": reward_item_s,
                "faction_rep_reward": rep_r,
                "anomaly_blueprint": bp_s,
                "entity_name": bp_s.get("name", "Bleedwood Apparition"),
                "waypoints": [
                    {
                        "stage_index": 1,
                        "stage_label": f"Enter {tgt_l.split('➔')[-1].strip()} and secure the perimeter",
                        "target_location": tgt_l,
                        "completion_trigger": "action",
                    },
                    {
                        "stage_index": 2,
                        "stage_label": f"Clear the threat at {tgt_l.split('➔')[-1].strip()}",
                        "target_location": tgt_l,
                        "completion_trigger": "skill_check",
                    },
                ],
            })
        return spirit_results

    cand_locs = _filter_locations_anti_self_target(
        [c.replace(" -> ", " ➔ ") for c in (candidate_locations or []) if c and not is_safe_sanctuary_location(c)],
        board_key,
    )
    if not cand_locs:
        def_clean = default_loc.replace(" -> ", " ➔ ") if default_loc else ""
        cand_locs = [def_clean] if (def_clean and not is_safe_sanctuary_location(def_clean)) else ["Metropolitan Grid ➔ Civic Plaza"]

    preferred_labels = list(
        ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS.get(
            board_key, ANOMALOUS_FACTION_BOARD_ARCHETYPE_WEIGHTS["freelance_app"]
        )
    )
    if session_id:
        try:
            from mechanics.system.calendar_context import resolve_session_festival_context
            from mechanics.world.calendar import (
                compute_bounty_seasonal_weight,
                normalize_season_length,
                resolve_current_weather,
            )

            sess_w_row = db.get_session_meta(int(session_id)) or db.get_session(int(session_id)) or {}
            f_ctx_b = resolve_session_festival_context(int(session_id), session=sess_w_row, include_birthdays=False)
            if not f_ctx_b.get("is_temporal_stasis"):
                b_season = str((f_ctx_b.get("calendar_date") or {}).get("season") or "spring")
                w_res_b = resolve_current_weather(
                    int(session_id),
                    int(sess_w_row.get("current_day") or 1),
                    int(cur_min),
                    season_length=normalize_season_length(sess_w_row.get("season_length")),
                    calendar_state=sess_w_row.get("calendar_state") or sess_w_row.get("calendar_state_json"),
                    scenario_key=scen_key,
                )
                b_weather = str(((w_res_b.get("active") if isinstance(w_res_b.get("active"), dict) else {}) or {}).get("archetype") or "clear")
                preferred_labels.sort(
                    key=lambda lbl_val: compute_bounty_seasonal_weight(
                        resolve_bounty_archetype_key(lbl_val),
                        season=b_season,
                        weather_archetype=b_weather,
                    ),
                    reverse=True,
                )
        except Exception:
            pass
    arch_by_label = {a["label"]: a for a in ANOMALOUS_BOUNTY_ARCHETYPES}
    wiretap_active = _should_wiretap_reveal_dossier(session_id, board_key)

    from mechanics.world.locations import format_clean_location_prose
    results: list[dict] = []
    for i in range(3):
        lbl = preferred_labels[(int(session_id or 1) + seed_offset + i) % len(preferred_labels)]
        arch_meta = arch_by_label.get(lbl, ANOMALOUS_BOUNTY_ARCHETYPES[i % len(ANOMALOUS_BOUNTY_ARCHETYPES)])
        tgt_loc = cand_locs[(int(session_id or 1) + seed_offset + i * 2) % len(cand_locs)]
        sec_loc = cand_locs[(int(session_id or 1) + seed_offset + i * 2 + 1) % len(cand_locs)]
        tgt_prose = format_clean_location_prose(tgt_loc, include_zone=True, preposition="in")
        tgt_short = format_clean_location_prose(tgt_loc, include_zone=False)
        sec_short = format_clean_location_prose(sec_loc, include_zone=False)

        lbl_low = lbl.lower()
        is_nh = ("non-hostile" in lbl_low or "shepherd hunted entity" in lbl_low or "poach live specimen" in lbl_low)
        if "altered item" in lbl_low or "relic" in lbl_low or "resonance core" in lbl_low:
            force_tp = "object"
        elif "phenomenon" in lbl_low or "distortion" in lbl_low or "ley-fracture" in lbl_low:
            force_tp = "phenomenon"
        else:
            force_tp = ("entity", "object", "phenomenon")[(int(session_id or 1) + seed_offset + i) % 3] if is_nh else "entity"

        p_lvl = 1
        try:
            uids = db.get_session_participant_user_ids(session_id)
            if uids:
                c_row = db.get_character(uids[0], session_id=session_id)
                p_lvl = int((c_row or {}).get("level", 1) or 1)
        except Exception:
            p_lvl = 1
        tier_calc = max(1, min(5, 1 + p_lvl // 4))

        bp = generate_anomaly_blueprint(
            session_id=session_id,
            seed_key=f"bnt_{board_key}_{seed_offset}_{i}",
            scenario=scen_key,
            location=tgt_loc,
            current_minute=cur_min,
            force_type=force_tp,
            force_disposition="non_hostile" if is_nh else "hostile",
            tier=tier_calc,
        )
        from mechanics.world.folklore.folklore_mechanics import get_public_anomaly_name, is_blueprint_disguised, unmask_blueprint_disguise
        if wiretap_active:
            bp, _ = unmask_blueprint_disguise(bp)
        entity_name = get_public_anomaly_name(bp, dossier_revealed=wiretap_active, fallback=bp["name"])
        disguised_flag = False if wiretap_active else is_blueprint_disguised(bp, dossier_revealed=False)
        pub_form_lbl = "Uncanny Presence" if disguised_flag else str(bp.get("form_label") or "Manifestation")
        pub_type = "unconfirmed" if disguised_flag else str(bp.get("type") or "entity")

        sponsor_prefix = f"[{faction_name}] " if faction_name and board_key != "freelance_app" else ""
        nh_temp = ""
        if is_nh:
            from mechanics.world.events.anomalous import get_temperament_brief_cue
            nh_temp = bp.get("non_hostile_temperament") or bp.get("temperament") or ("timid" if ((int(session_id or 1) + seed_offset + i) % 2 == 0) else "volatile")
            bp["temperament"] = nh_temp
            bp["non_hostile_temperament"] = nh_temp
            temp_cue = get_temperament_brief_cue(nh_temp)
            title = f"{arch_meta['title_prefix']}: {entity_name}"[:58]
            obj = f"{sponsor_prefix}Contain '{entity_name}' ({pub_type}/{pub_form_lbl}) alive at {tgt_prose}. {temp_cue}"[:200]
            stage_1_lbl = f"Arrive at {tgt_short} and observe '{entity_name}'s temperament"
            stage_2_lbl = f"Encounter and contain non-hostile entity '{entity_name}' alive at {sec_short}"
        elif "Entity" in lbl or "Relic" in lbl or "Phenomenon" in lbl:
            title = f"{arch_meta['title_prefix']}: {entity_name}"[:58]
            obj = f"{sponsor_prefix}{arch_meta['default_objective']} Target '{entity_name}' ({pub_form_lbl}) sighted at {tgt_prose}."[:200]
            stage_1_lbl = f"Arrive at {tgt_short} and establish perimeter scan"
            stage_2_lbl = f"Execute containment protocol for '{title}' at {sec_short}"
        else:
            fac_short = tgt_short
            title = f"{arch_meta['title_prefix']} at {fac_short}"[:58]
            obj = f"{sponsor_prefix}{arch_meta['default_objective']} Active location: {tgt_prose}."[:200]
            stage_1_lbl = f"Arrive at {tgt_short} and establish perimeter scan"
            stage_2_lbl = f"Execute containment protocol for '{title}' at {sec_short}"

        entry_dict = {
            "quest_type": lbl,
            "title": title,
            "objective": obj,
            "required_item": arch_meta.get("req_item", ""),
            "reward_xp": 50 + (30 * tier_calc) + (i * 15),
            "reward_gold": 40 + (25 * tier_calc) + (i * 15),
            "reward_item": "Trauma Medkit" if i == 0 else ("Cognitive Stabilizer Ampoule" if i == 1 else ""),
            "faction_rep_reward": 10,
            "anomaly_blueprint": bp,
            "entity_name": entity_name,
            "waypoints": [
                {"stage_index": 1, "stage_label": stage_1_lbl, "target_location": tgt_loc, "completion_trigger": "inspect_prop"},
                {"stage_index": 2, "stage_label": stage_2_lbl, "target_location": sec_loc, "completion_trigger": "skill_check"},
            ],
        }
        if is_nh:
            entry_dict["non_hostile_temperament"] = nh_temp
        results.append(entry_dict)
    return results


def _filter_general_bounties(rows: list[dict]) -> list[dict]:
    """Excludes Faction HQ, Festival (`FEST-*`), and Seasonal Apex (`APEX-*`) bounties from the 3-slot general pool."""
    return [
        q for q in (rows or [])
        if not str(q.get("quest_id") or "").upper().startswith(("FBNT-", "FEST-", "APEX-"))
        and "faction:" not in str(q.get("quest_notes") or "")
        and "festival_bounty:1" not in str(q.get("quest_notes") or "").lower()
        and "apex_contract:1" not in str(q.get("quest_notes") or "").lower()
    ]


_SCHOOL_BOARD_SOURCES = frozenset({
    "campus_general",
    "school_club",
    "club",
    "council",
    "delinquents",
    "sports",
    "nsfw_club",
    "discipline",
})

_FACTION_BOARD_SOURCES = frozenset({
    "public_agency",
    "private_agency_1",
    "private_agency_2",
    "monastic_order",
    "cult_faction",
    "clandestine_faction",
})

_SCHOOL_QUEST_TYPE_TOKENS = (
    "academic rescue",
    "campus errand",
    "gossip control",
    "election campaigning",
    "matchmaking",
    "secret admirer",
    "club showdown",
    "campus infiltration",
    "exam heist",
    "arcade rivalry",
    "urban legend dare",
)

_SCHOOL_TEXT_TOKENS = (
    "student council",
    "homeroom",
    "fifth period",
    "first period",
    "cram-session",
    "classmate",
    "cafeteria",
    "clubroom",
    "campus request",
)


def classify_bounty_scope(quest: dict | None, faction_map: dict[str, dict] | None = None) -> str:
    """Classify a quest/bounty into `'school'`, `'faction'`, or `'generic'`."""
    if not isinstance(quest, dict):
        return "generic"
    notes = str(quest.get("quest_notes") or "")
    qid = str(quest.get("quest_id") or "").upper()
    faction_id = ""
    board_src = ""
    for part in notes.replace("\n", "|").split("|"):
        p = part.strip()
        p_low = p.lower()
        if p_low.startswith("board_source:"):
            board_src = p_low.split(":", 1)[1].strip()
        elif p_low.startswith("faction:"):
            faction_id = p.split(":", 1)[1].strip()

    if board_src in _SCHOOL_BOARD_SOURCES:
        return "school"
    if faction_id:
        fac = (faction_map or {}).get(faction_id)
        if fac:
            from mechanics.social.factions.factions_engine import is_school_club_faction
            if is_school_club_faction(fac):
                return "school"
        elif faction_id.lower() in _SCHOOL_BOARD_SOURCES or "club" in faction_id.lower() or "council" in faction_id.lower():
            return "school"
        return "faction"
    if board_src in _FACTION_BOARD_SOURCES or qid.startswith(("FBNT-", "MAND-")):
        return "faction"
    if board_src == "freelance_app":
        return "generic"

    q_type_low = str(quest.get("quest_type") or "").strip().lower()
    if any(tok in q_type_low for tok in _SCHOOL_QUEST_TYPE_TOKENS):
        return "school"
    blob = f"{quest.get('title', '')} {quest.get('objective', '')}".lower()
    if any(tok in blob for tok in _SCHOOL_TEXT_TOKENS):
        return "school"
    return "generic"


def is_school_bounty_quest(quest: dict | None, faction_map: dict[str, dict] | None = None) -> bool:
    """Return True when a quest belongs to school/campus errands or school club commissions."""
    return classify_bounty_scope(quest, faction_map=faction_map) == "school"


def cleanup_stale_adult_school_bounties(session_id: int, session: dict | None = None) -> int:
    """Remove unaccepted (`status='Available'`) school/club bounties for adult PCs without touching Active/Completed."""
    if not session_id:
        return 0
    sess = session if isinstance(session, dict) else (db.get_session(int(session_id)) or {})
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    if resolve_player_age_profile(sess).get("is_student"):
        return 0

    avail = db.get_session_quests(int(session_id), status="Available") or []
    if not avail:
        return 0
    factions = db.get_factions(int(session_id)) or []
    faction_map = {str(f.get("faction_id") or ""): f for f in factions if isinstance(f, dict) and f.get("faction_id")}
    stale_qids = [
        str(q.get("quest_id"))
        for q in avail
        if q.get("quest_id") and is_school_bounty_quest(q, faction_map=faction_map)
    ]
    if not stale_qids:
        return 0
    with db.get_conn() as conn:
        q_ph = ",".join("?" for _ in stale_qids)
        conn.execute(f"DELETE FROM quest_waypoints WHERE session_id=? AND quest_id IN ({q_ph})", [int(session_id)] + stale_qids)
        conn.execute(f"DELETE FROM quest_dossiers WHERE session_id=? AND quest_id IN ({q_ph})", [int(session_id)] + stale_qids)
        conn.execute(f"DELETE FROM quests WHERE session_id=? AND quest_id IN ({q_ph}) AND status='Available'", [int(session_id)] + stale_qids)
    return len(stale_qids)


def _extract_bounties_list(result: Any) -> list:
    if isinstance(result, list):
        return [b for b in result if isinstance(b, dict)]
    if isinstance(result, dict):
        for k in ("bounties", "bounty_board", "contracts", "postings", "tasks", "quests"):
            val = result.get(k)
            if isinstance(val, list):
                return [b for b in val if isinstance(b, dict)]
    return []
