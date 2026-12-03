"""Faction HQ access control, club facility gating, category tags, and active perks.

Belongs here: turf/club/HQ authorization checks, archetype inference, and perk resolution.
Does not belong here: hierarchy tables (`factions_catalog.py`) or roster seeding (`factions_rosters.py`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping

from .factions_catalog import (
    ANOMALOUS_OUTLAW_ARCHETYPES,
    SCHOOL_CLUB_CATEGORIES,
    get_anomalous_promotion_tiers_for_archetype,
    get_faction_tier,
)


def is_school_club_faction(faction: Dict[str, Any] | None) -> bool:
    """Returns True if `faction` is a High School Club / Student Council / Delinquent Gang rather than an Anomalous Agency."""
    if not isinstance(faction, dict):
        return False
    if str(faction.get("faction_domain") or "").strip().lower() == "school_club":
        return True
    cat = str(faction.get("category") or "").strip().lower()
    if cat in SCHOOL_CLUB_CATEGORIES:
        return True
    arch = infer_anomalous_faction_archetype(faction)
    if arch in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return False
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    if tmpl in ("council", "club", "delinquents", "discipline"):
        return True
    return False


_MAJOR_CLUB_FACILITY_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("student council office", ("loc_student_council_facility",)),
    ("campus auditorium & drama theater", ("loc_drama_club_facility",)),
    ("varsity athletic directorate & gymnasium", ("bld_school_athletics", "loc_school_athletics")),
    ("velvet basement salon", ("loc_nsfw_club_facility",)),
)


def validate_major_club_subroom_action(
    session_id: int,
    faction: Mapping[str, Any] | None,
    action: str,
    current_loc: str,
    scen_key: str = "",
) -> str | None:
    """
    Enforces strict sub-room specialization (D1) when the player is inside one of the
    4 Major School Club Tier 2 facilities on a 3-tier path (Zone -> Facility -> Room).
    Minor clubs and 2-tier paths remain unrestricted.
    """
    if not session_id or not isinstance(faction, Mapping) or not current_loc:
        return None
    curr_parts = [p.strip() for p in str(current_loc).replace("->", "➔").split("➔") if p.strip()]
    if len(curr_parts) < 3:
        return None

    target_hq_low = str(faction.get("hq_location_id") or "").strip().lower()
    target_hq_nid = str(faction.get("hq_node_id") or "").strip().lower()
    curr_fac_low = curr_parts[1].lower()
    matched_major_fac = ""
    for fac_nm, node_ids in _MAJOR_CLUB_FACILITY_SPECS:
        target_owns_fac = (fac_nm in target_hq_low) or (target_hq_nid in node_ids)
        player_in_fac = (fac_nm in curr_fac_low) or (curr_fac_low == fac_nm)
        if target_owns_fac and player_in_fac:
            matched_major_fac = fac_nm
            break
    if not matched_major_fac:
        return None

    act_low = str(action or "").strip().lower()
    if act_low in ("join", "transfer", "rest", "promote", "challenge_leader"):
        import db
        here_fac = db.get_faction_by_hq(session_id, current_loc)
        target_fid = str(faction.get("faction_id") or "").strip().lower()
        if not here_fac or str(here_fac.get("faction_id") or "").strip().lower() != target_fid:
            return f"Move to {faction.get('name', 'this club')}'s core HQ chamber before performing HQ operations."
        return None
    if act_low == "quartermaster":
        from mechanics.world.locations import location_has_merchant_shop
        if not location_has_merchant_shop(current_loc, scen_key=scen_key):
            return f"Move to {faction.get('name', 'this club')}'s Quartermaster / Supply Counter room to access requisition gear."
        return None
    if act_low == "bounty":
        from mechanics.world.locations import location_has_bounty_board
        if not location_has_bounty_board(current_loc, scen_key=scen_key):
            return f"Move to {faction.get('name', 'this club')}'s Notice Board / Ledger room to browse club assignments."
        return None
    return None


def check_rival_or_hostile_turf_block(
    session_id: int,
    faction: Mapping[str, Any] | None,
    user_id: int | None = None,
    session: Mapping[str, Any] | None = None,
) -> str | None:
    """
    Returns an explanatory block message when a rival group member or negatively-viewed
    character attempts to use a faction's safehouse rest or quartermaster stash.
    """
    if not session_id or not isinstance(faction, Mapping):
        return None
    import db

    target_fid = str(faction.get("faction_id") or "").strip().lower()
    target_name = str(faction.get("name") or "this group")
    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    is_gang = cat == "delinquents" or tmpl == "delinquents"
    rep = int(faction.get("reputation_score") or 0)
    if (is_gang and rep < 0) or (not is_gang and rep <= -31):
        return f"Hostile standing ({rep:+d} Rep) with {target_name} bars you from using their safehouse rest or supply stash."

    eff_sess = dict(session) if isinstance(session, Mapping) else (db.get_session(session_id) or {})
    lookup_uid = user_id or eff_sess.get("host_user_id")
    player_fids: set[str] = set()
    if lookup_uid:
        char = db.get_character(int(lookup_uid), session_id=session_id)
        jf = str((char or {}).get("joined_faction_id") or "").strip().lower()
        if jf:
            player_fids.add(jf)
    anom_state = eff_sess.get("anomalous_faction_state") if isinstance(eff_sess.get("anomalous_faction_state"), Mapping) else {}
    joined_club = str(anom_state.get("joined_club_name") or "").strip().lower().replace(" ", "_")
    if joined_club:
        player_fids.add(joined_club)

    target_rivals = {str(r).strip().lower() for r in (faction.get("rival_faction_ids") or []) if r}
    for pfid in player_fids:
        if not pfid or pfid == target_fid:
            continue
        if pfid in target_rivals:
            return f"Rival crew affiliation bars you from using {target_name}'s safehouse rest or supply stash."
        pf = db.get_faction(session_id, pfid)
        if pf:
            peer_rivals = {str(r).strip().lower() for r in (pf.get("rival_faction_ids") or []) if r}
            if target_fid in peer_rivals:
                return f"Rival crew affiliation with {pf.get('name', pfid)} bars you from using {target_name}'s safehouse rest or supply stash."
    return None


def validate_faction_hq_action_access(
    session_id: int,
    user_id: int | None,
    faction: Mapping[str, Any] | None,
    action: str,
    session: Mapping[str, Any] | None = None,
) -> tuple[bool, str, int]:
    """
    Headless single source of truth validating HQ actions (`rest`, `quartermaster`, `bounty`)
    across FastAPI and Discord adapters. Returns `(allowed, reason, http_status)`.
    """
    if not isinstance(faction, Mapping):
        return False, "Faction not found.", 404
    import db as _db
    from catalogs import scenario_data as _sd
    from .factions_anomalous import get_anomalous_faction_state

    eff_sess = dict(session) if isinstance(session, Mapping) else (_db.get_session(session_id) or {})
    scen_key = str(eff_sess.get("scenario") or "fantasy")
    act = str(action or "").strip().lower()
    fac_name = str(faction.get("name") or "this faction")
    rep = int(faction.get("reputation_score") or 0)
    tier = get_faction_tier(rep)

    if act in ("rest", "quartermaster"):
        turf_block = check_rival_or_hostile_turf_block(session_id, faction, user_id, eff_sess)
        if turf_block:
            return False, turf_block, 403

    is_anom = _sd.is_anomalous_incursions_scenario(scen_key)
    is_club = is_school_club_faction(dict(faction))
    is_spirit_court = (
        str(faction.get("category") or "").strip().lower() == "spirit_court"
        or str(faction.get("hierarchy_template") or "").strip().lower() == "spirit_court"
        or str(faction.get("faction_id") or "").strip().lower()
        in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul")
    )

    if is_spirit_court:
        from mechanics.magic.spells.spirit_court_perks import resolve_village_key_for_spirit_faction
        from mechanics.narrative.quests.spirit_court_bounties import is_spirit_court_bounty_board_eligible

        sc_vk = resolve_village_key_for_spirit_faction(faction)
        if act == "bounty":
            if not sc_vk or not is_spirit_court_bounty_board_eligible(session_id, sc_vk, rep):
                return (
                    False,
                    f"{fac_name} has sealed its commission board until exile atonement is completed (Standing > -61 required).",
                    403,
                )
            return True, "", 200
        if act == "rest":
            if rep < 1 or (sc_vk and not is_spirit_court_bounty_board_eligible(session_id, sc_vk, rep)):
                return (
                    False,
                    f"Threshold Guest standing (1+) with {fac_name} is required for complimentary safe rest.",
                    403,
                )
            return True, "", 200
        if act == "quartermaster":
            return (
                False,
                f"{fac_name} trades directly through enclave apothecary stalls and Night Market wing artisans.",
                400,
            )
        if act in ("join", "transfer", "leave", "promote", "challenge_leader"):
            return (
                False,
                f"{fac_name} is an autonomous Spirit Court; formal enlistment is not used.",
                400,
            )
        return True, "", 200

    if is_anom and is_club:
        if act == "quartermaster":
            a_st = get_anomalous_faction_state(session_id, user_id=user_id)
            joined_club = str(a_st.get("joined_club_name") or "")
            if joined_club.lower() != fac_name.lower():
                return False, f"Club quartermaster equipment is reserved for active members of {fac_name}.", 403
        return True, "", 200

    if is_anom and not is_club:
        fac_arch = infer_anomalous_faction_archetype(dict(faction))
        a_st = get_anomalous_faction_state(session_id, user_id=user_id)
        player_arch = str(a_st.get("faction_archetype_key") or "freelancer").strip().lower()
        if act == "rest":
            if player_arch != fac_arch:
                return False, f"Safehouse recovery quarters at {fac_name} are restricted to enlisted operatives.", 403
            return True, "", 200
        if act == "quartermaster":
            if fac_arch == "public_agency" and player_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
                return False, "Public Bureau HQ requisition stores blacklist unlicensed Cult and Syndicate operatives.", 403
            if fac_arch in (
                "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"
            ) and player_arch != fac_arch:
                return False, f"{fac_name} Quartermaster access is restricted exclusively to contracted operatives of this organization.", 403
            return True, "", 200
        if act == "bounty":
            if fac_arch == "public_agency" and player_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
                return False, "Public Agency contract boards blacklist unlicensed Cult and Syndicate operatives.", 403
            if fac_arch != "public_agency" and player_arch != fac_arch:
                return False, f"Internal dispatch contracts for {fac_name} are restricted to its enlisted operatives.", 403
            return True, "", 200
        return True, "", 200

    if act == "rest" and tier["tier_level"] < 2:
        return False, "You need Liked standing or higher (+1 Rep) to use the faction safehouse rest.", 400
    return True, "", 200


def is_nsfw_salon_faction(faction: Mapping[str, Any] | None) -> bool:
    """Returns True if `faction` represents the hidden Velvet Basement Salon NSFW club."""
    if not isinstance(faction, Mapping):
        return False
    f_id = str(faction.get("faction_id") or "").strip().lower()
    f_cat = str(faction.get("category") or "").strip().lower()
    f_hq = str(faction.get("hq_location_id") or "").strip().lower()
    f_hq_nid = str(faction.get("hq_node_id") or "").strip().lower()
    return (
        f_cat == "nsfw_club"
        or f_hq_nid in ("loc_nsfw_club_facility", "loc_nsfw_faction_hq")
        or "velvet basement" in f_hq
        or "loc_nsfw_" in f_hq
        or f_id == "velvet_basement_salon"
    )


def validate_club_quartermaster_hours(faction: Mapping[str, Any] | None, current_minute: int | None) -> str | None:
    """
    Enforces D2 operating hours for school club quartermaster access:
    official school clubs operate 07:00–20:00 daily; Delinquent Gangs & Velvet Basement Salon operate 24/7.
    """
    if not isinstance(faction, Mapping) or not is_school_club_faction(dict(faction)):
        return None
    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    if cat == "delinquents" or tmpl == "delinquents" or is_nsfw_salon_faction(faction):
        return None
    safe_min = int(current_minute if current_minute is not None else 600) % 1440
    if 420 <= safe_min < 1200:
        return None
    return f"{faction.get('name', 'Club')} Quartermaster requisition counter is closed outside campus hours (07:00–20:00)."


def resolve_board_club_faction_for_location(
    session_id: int,
    location_str: str,
    scen_key: str = "",
) -> dict[str, Any] | None:
    """
    When the player is at a Major Club Notice Board sub-room or a Minor Club
    all-in-one Tier 3 HQ room, returns that owning club faction so notice board
    generation auto-scopes to club-specific contracts (+ Reputation rewards).
    Returns None for general campus boards and urban Agency HQs.
    """
    if not session_id or not location_str:
        return None
    import json as _json
    import db
    from mechanics.world.locations.seeds import is_major_school_club

    parts = [p.strip() for p in str(location_str).replace("->", "➔").split("➔") if p.strip()]
    leaf_low = (parts[-1] if parts else str(location_str)).lower()
    if any(
        g in leaf_low
        for g in (
            "school gate", "main gate", "front gate",
            "entrance foyer", "shoe lockers",
            "central courtyard", "main courtyard",
        )
    ):
        return None

    nid = db.resolve_node_id_from_location(session_id, location_str, prefer_facility=False)
    node = db.get_world_node(session_id, nid) if nid else None
    node_meta: dict[str, Any] = {}
    if node and node.get("state_json"):
        try:
            raw_st = node["state_json"]
            node_meta = _json.loads(raw_st) if isinstance(raw_st, str) else dict(raw_st)
        except Exception:
            node_meta = {}

    if node_meta.get("faction_name") and (node_meta.get("has_bounty_board") or node_meta.get("is_minor_club_hq")):
        f = db.get_faction(session_id, str(node_meta["faction_name"]))
        if f and is_school_club_faction(f):
            return f

    if (
        nid == "loc_nsfw_request_board"
        or (node and node.get("parent_id") == "loc_nsfw_club_facility" and node_meta.get("has_bounty_board"))
        or any(k in leaf_low for k in ("whispered favors", "secret ledger", "velvet request"))
    ):
        for f in (db.get_factions(session_id) or []):
            if is_nsfw_salon_faction(f):
                return f

    parent_id = str((node or {}).get("parent_id") or "").strip()
    major_fac_ids = {
        "loc_student_council_facility",
        "loc_drama_club_facility",
        "bld_school_athletics",
        "loc_school_athletics",
    }
    if parent_id in major_fac_ids and node_meta.get("has_bounty_board"):
        f = db.get_faction_by_hq(session_id, parent_id)
        if f and is_school_club_faction(f):
            return f

    board_leaf_to_fac = (
        (("campus directive", "petition board"), "loc_student_council_facility", "Student Council"),
        (("production callboard", "backstage casting"), "loc_drama_club_facility", "Drama Club"),
        (("tournament roster", "challenge board"), "bld_school_athletics", "Varsity Athletic Directorate"),
    )
    for kws, hq_nid, fallback_name in board_leaf_to_fac:
        if any(k in leaf_low for k in kws):
            f = db.get_faction_by_hq(session_id, hq_nid) or db.get_faction(session_id, fallback_name)
            if f and is_school_club_faction(f):
                return f

    # Minor school clubs (all-in-one Tier 3 HQ rooms)
    if len(parts) >= 3 or (nid and (nid.startswith("sub_club_") or nid in ("loc_old_storage_3b", "loc_gaming_clubroom", "loc_behind_gym_sheds", "loc_delinquent_boiler_den"))):
        cand = (db.get_faction_by_hq(session_id, nid) if nid else None) or db.get_faction_by_hq(session_id, location_str)
        if cand and is_school_club_faction(cand) and not is_major_school_club(cand.get("name", ""), cand.get("hq_location_id", "")):
            return cand
    return None


def get_faction_category_tag(faction: Dict[str, Any] | None, scenario_key: str = "") -> Dict[str, Any]:
    """
    Returns visual badge and classification metadata to cleanly differentiate
    School Clubs, Student Councils, and Campus Circles from external Anomalous Agencies,
    Syndicates, Guilds, and regular factions.
    """
    if not isinstance(faction, dict):
        return {
            "key": "faction",
            "domain": "regular",
            "is_school_club": False,
            "label": "Faction",
            "icon": "🚩",
            "color": "gray",
        }

    cat = str(faction.get("category") or "").strip().lower()
    tmpl = str(faction.get("hierarchy_template") or "").strip().lower()
    name_l = str(faction.get("name") or "").strip().lower()
    if cat == "spirit_court" or tmpl == "spirit_court":
        return {
            "key": "spirit_court",
            "domain": "spirit_world",
            "is_school_club": False,
            "is_joinable": False,
            "label": "Spirit Court",
            "icon": "⛩️",
            "color": "cyan",
        }
    arch = infer_anomalous_faction_archetype(faction)

    # 1. School & Campus Categories (High School Drama, Anomalous High School)
    if cat == "council" or tmpl == "council" or "student council" in name_l:
        if "athletic" in name_l or "varsity" in name_l or cat == "sports":
            return {
                "key": "athletics",
                "domain": "school",
                "is_school_club": True,
                "label": "Varsity Athletics",
                "icon": "🏆",
                "color": "amber",
            }
        return {
            "key": "student_council",
            "domain": "school",
            "is_school_club": True,
            "label": "Student Council",
            "icon": "🏛️",
            "color": "purple",
        }

    if cat == "discipline" or tmpl == "discipline" or "disciplinary" in name_l:
        return {
            "key": "discipline",
            "domain": "school",
            "is_school_club": True,
            "label": "Disciplinary Committee",
            "icon": "⚖️",
            "color": "blue",
        }

    if cat == "sports" or "athletic" in name_l or "varsity" in name_l:
        return {
            "key": "athletics",
            "domain": "school",
            "is_school_club": True,
            "label": "Varsity Athletics",
            "icon": "🏆",
            "color": "amber",
        }

    if cat in ("delinquents",) or tmpl == "delinquents" or "outcasts" in name_l or "gang" in name_l:
        return {
            "key": "delinquents",
            "domain": "school",
            "is_school_club": True,
            "label": "Campus Rebels",
            "icon": "🔥",
            "color": "red",
        }

    if cat in ("nsfw_club",) or "rendezvous" in name_l or "salon" in name_l or "circle" in name_l:
        return {
            "key": "campus_circle",
            "domain": "school",
            "is_school_club": True,
            "label": "Campus Circle",
            "icon": "✨",
            "color": "pink",
        }

    if cat in ("club", "school_club") or tmpl == "club" or "club" in name_l or is_school_club_faction(faction):
        return {
            "key": "school_club",
            "domain": "school",
            "is_school_club": True,
            "label": "School Club",
            "icon": "🎓",
            "color": "cyan",
        }

    # 2. Anomalous Incursions & External Agencies
    if arch == "public_agency" or cat == "public_agency":
        return {
            "key": "public_agency",
            "domain": "regular",
            "is_school_club": False,
            "label": "Public Agency",
            "icon": "🏢",
            "color": "blue",
        }

    if arch in ("private_agency_1", "private_agency_2", "private_agency") or cat in ("private_agency_1", "private_agency_2", "private_agency") or tmpl in ("corpo", "small_agency"):
        return {
            "key": "private_agency",
            "domain": "regular",
            "is_school_club": False,
            "label": "Private Agency",
            "icon": "🛡️",
            "color": "indigo",
        }

    if arch == "monastic_order" or cat == "monastic_order" or tmpl in ("monastic", "shrine") or ("order" in cat and "exorcist" in name_l):
        return {
            "key": "monastic_order",
            "domain": "regular",
            "is_school_club": False,
            "label": "Monastic Order",
            "icon": "⛩️",
            "color": "yellow",
        }

    if arch == "cult_faction" or cat in ("cult_faction", "cult") or tmpl == "cult":
        return {
            "key": "cult",
            "domain": "regular",
            "is_school_club": False,
            "label": "Occult Cult",
            "icon": "👁️",
            "color": "purple",
        }

    if arch == "clandestine_faction" or cat in ("clandestine_faction", "syndicate") or tmpl == "syndicate" or "syndicate" in name_l:
        return {
            "key": "syndicate",
            "domain": "regular",
            "is_school_club": False,
            "label": "Syndicate",
            "icon": "🗡️",
            "color": "slate",
        }

    # 3. Traditional RPG & General Factions
    if tmpl == "guild" or cat == "guild" or "guild" in name_l:
        return {
            "key": "guild",
            "domain": "regular",
            "is_school_club": False,
            "label": "Guild",
            "icon": "⚔️",
            "color": "emerald",
        }

    if tmpl == "order" or cat == "order" or "order" in name_l:
        return {
            "key": "order",
            "domain": "regular",
            "is_school_club": False,
            "label": "Order",
            "icon": "🛡️",
            "color": "blue",
        }

    return {
        "key": "faction",
        "domain": "regular",
        "is_school_club": False,
        "label": "Faction",
        "icon": "🚩",
        "color": "gray",
    }


def get_anomalous_promotion_tier_info(rep_score: int, faction_archetype_key: str = "") -> Dict[str, Any]:
    """Returns the 1-5 Promotion Tier dictionary for a 0-100 Anomalous Incursions reputation score."""
    clamped = max(0, min(100, int(rep_score or 0)))
    tiers = get_anomalous_promotion_tiers_for_archetype(faction_archetype_key)
    for t in tiers:
        if t["min_rep"] <= clamped <= t["max_rep"]:
            return dict(t)
    return dict(tiers[0])


def infer_anomalous_faction_archetype(faction: Dict[str, Any]) -> str:
    """Infers which of the 6 fixed Anomalous Incursions archetypes a faction belongs to."""
    if not isinstance(faction, dict):
        return ""
    cat = str(faction.get("category") or "").strip().lower()
    hier_check = str(faction.get("hierarchy_template") or "").strip().lower()
    if cat == "spirit_court" or hier_check == "spirit_court":
        return ""
    arch = str(faction.get("archetype_key") or "").strip().lower()
    if arch in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return arch
    if cat in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return cat
    hq = str(faction.get("hq_location_id") or "").lower()
    hq_node = str(faction.get("hq_node_id") or "").strip().lower()
    hier = str(faction.get("hierarchy_template") or "").strip().lower()
    notes = str(faction.get("notes") or "").lower()
    name_l = str(faction.get("name") or "").lower()
    if hq_node == "loc_agency_hq":
        return "public_agency"
    if hq_node == "loc_private_hq_1":
        return "private_agency_1"
    if hq_node == "loc_private_hq_2":
        return "private_agency_2"
    if hq_node in ("loc_eastern_temple", "zone_eastern_temple"):
        return "monastic_order"
    if hq_node == "loc_cult_sanctum_hq":
        return "cult_faction"
    if hq_node == "loc_clandestine_syndicate_hq":
        return "clandestine_faction"
    if (
        "loc_hq_executive_dispatch" in hq
        or "executive & tactical dispatch" in hq
        or "state-sanctioned" in notes
        or "taxpayer" in notes
    ):
        return "public_agency"
    if "loc_et_main_sanctuary" in hq or "monastic" in notes or "exorcist" in name_l or "shrine" in name_l:
        return "monastic_order"
    if (
        "regional tower hq" in hq
        or "corporate tower hq" in hq
        or "tower hq" in hq
        or "loc_private_hq_1" in hq
        or "in-house by corporate r&d" in notes
        or "defense and containment conglomerate" in notes
    ):
        return "private_agency_1"
    if (
        "field office hq" in hq
        or "office hq" in hq
        or "operations spire hq" in hq
        or "operations hq" in hq
        or "loc_private_hq_2" in hq
        or "rival private" in notes
        or "tight-budget local private" in notes
        or "ordinary commercial office" in notes
        or "partner-owned private investigation" in notes
        or "brick commercial suite" in notes
    ):
        return "private_agency_2"
    if "hidden sanctum" in hq or "loc_cult_sanctum_hq" in hq or "congregation" in notes or "worship" in notes:
        return "cult_faction"
    if "shadow exchange" in hq or "loc_clandestine_syndicate_hq" in hq or "black-budget" in notes:
        return "clandestine_faction"
    if hier == "bureau":
        return "public_agency"
    if hier == "small_agency":
        return "private_agency_2"
    if hier == "corpo":
        return "private_agency_1"
    if cat == "private_agency":
        return "private_agency_1"
    return cat


def get_anomalous_faction_perks_list(archetype_key: str, promotion_tier: int = 1, salary_suspended: bool = False) -> List[str]:
    """Returns the faction-specific perks & restrictions list for Anomalous Incursions."""
    arch = str(archetype_key or "").strip().lower()
    tiers = get_anomalous_promotion_tiers_for_archetype(arch)
    t_info = next((t for t in tiers if t["tier"] == max(1, min(5, int(promotion_tier or 1)))), tiers[0])
    if arch == "public_agency":
        sal_str = f"Daily Salary: {t_info['daily_salary']}G/day (Tier {t_info['tier']} {t_info['title']})"
        if salary_suspended:
            sal_str += " [SUSPENDED - Complete Mandatory Bounty to restore]"
        return [
            sal_str,
            "Bureau Requisition Discount: Permanent 50% OFF at all Public Agency HQ stores",
            "Taxpayer Mandate: 0G & 0 Loot from Official Bureau Bounties & Main Story Quests (confiscated by Bureau)",
            "Freelance Exception: Keep 100% Gold & Loot from Smartphone Freelance App, Daily Incursions & Random Encounters",
            "Daily Mandatory Dispatch: Must complete within the day or suffer -15 Rep & potential demotion",
            "Jurisdiction Lock: Cannot accept Private Agency or Monastic Order bounties",
        ]
    elif arch in ("private_agency", "private_agency_1"):
        return [
            "Commission Operative: 0G Daily Salary — earn full contract payouts and keep 100% of anomaly loot",
            "Special Ordnance Vault: Smart-linked & experimental gear (+20% Anomalous Tag chance & +1 Tier Bias) at 1.35x specialty markup",
            "Public Agency Shops: Permitted to purchase at 1.0x standard price (no discount)",
            "Cross-Contracting: May accept own Corporate Conglomerate, Public Agency (paid contract), & Smartphone Freelance bounties",
            "Daily Mandatory Dispatch: Must complete within the day or suffer -15 Rep with the conglomerate",
            "Non-Compete Clause: Barred from Independent Private Agency & Monastic Order bounties",
        ]
    elif arch == "private_agency_2":
        return [
            "Retained Specialist: 0G Daily Salary — earn full contract payouts and keep 100% of anomaly loot",
            "Custom Gunsmith & Specialty Broker Armory: Custom-tuned & ward-fitted gear (+20% Anomalous Tag chance & +1 Tier Bias) at 1.35x broker rate",
            "Public Agency Shops: Permitted to purchase at 1.0x standard price (no discount)",
            "Cross-Contracting: May accept own Independent Agency, Public Agency (paid contract), & Smartphone Freelance bounties",
            "Daily Mandatory Dispatch: Must complete within the day or suffer -15 Rep with your firm",
            "Non-Compete Clause: Barred from Corporate Conglomerate & Monastic Order bounties",
        ]
    elif arch == "monastic_order":
        ration_str = "Sacred Shrine Ration: 100% FREE (0G) items at Shrine Shop (limited to 3 sacred items/day; 0G resale)"
        if salary_suspended:
            ration_str += " [SUSPENDED - Complete Mandatory Bounty to restore]"
        return [
            "Ascetic Vow: 0G Daily Salary & 0G Order Bounty Fee — but keep 100% of combat gold & loot drops from anomalies",
            ration_str,
            "Public Agency Shops: Permitted to purchase at 1.0x standard price (no discount)",
            "Cross-Contracting: May accept Monastic Order, Public Agency (paid contract), & Smartphone Freelance bounties",
            "Daily Mandatory Rite: Must complete within the day or suffer -15 Rep with the Order",
        ]
    elif arch == "cult_faction":
        tithe_str = "Forbidden Apocrypha Reliquary: 0.85x Tithe Discount (+25% Aether/Bio & cursed stock, 24/7 HQ access)"
        pact_str = "Sanctum Pact Altar: -50% Pact Tithe/Offering credit cost & peaceful Tier I–II unregulated pact severance"
        capture_str = "Vessel Consecration: +5 Promotion Rep & +25% Max MP restore on live entity containment (keep Object Relics)"
        site_str = "Site & Extraction Mastery: +1 daily Field Resonator Charge (halved 20% Overdraw Remnant risk), 0G Apotheca extraction & Sanctum Rift-Bleed immunity"
        if salary_suspended:
            tithe_str += " [SUSPENDED - Complete Mandatory Liturgy to restore]"
            capture_str += " [SUSPENDED]"
            site_str = "Site & Extraction Mastery: 0G Apotheca extraction & Sanctum Rift-Bleed immunity (+1 Resonator Charge & 20% Overdraw Remnant [SUSPENDED])"
        return [
            f"Covenant Initiate: 0G Daily Salary (Tier {t_info['tier']} {t_info['title']}) — keep 100% bounty cash & anomaly loot",
            tithe_str,
            pact_str,
            capture_str,
            site_str,
            "Outlaw Blacklist: Barred from all 4 licensed agency boards & Public Bureau HQ stores (Own Board, Freelance App & Story Quests open)",
            "Daily Mandatory Liturgy: Must complete within the day or suffer -15 Rep with the Cult",
        ]
    elif arch == "clandestine_faction":
        bounty_str = "Hazard Cut & Fence Network: +35% Gold on Syndicate bounties & +40% Fence Sell Bonus on non-purchased loot"
        harvest_str = "Black-Vault Salvage: +50G Specimen Commission on live containment & +25% Harvest Gold from stabilized sites"
        if salary_suspended:
            bounty_str += " [SUSPENDED - Complete Mandatory Directive to restore]"
            harvest_str += " [SUSPENDED]"
        return [
            f"Shadow Broker Asset: 0G Daily Salary (Tier {t_info['tier']} {t_info['title']}) — keep 100% combat spoils & Object Relics",
            bounty_str,
            "Black-Budget Brokerage Armory: 1.15x Contraband Armory (+25% Electric/Physical, stealth & Faraday stock, 24/7 HQ access)",
            "Signal Wiretap: Auto-reveals disguised anomaly dossiers on Syndicate & Freelance bounties + Overwatch Jamming immunity",
            harvest_str,
            "Outlaw Blacklist: Barred from all 4 licensed agency boards & Public Bureau HQ stores (Own Board, Freelance App & Story Quests open)",
            "Daily Mandatory Directive: Must complete within the day or suffer -15 Rep with the Syndicate",
        ]
    else:
        return [
            "Independent Freelancer: No daily salary & no mandatory daily bounty quota",
            "Contract Freedom: May accept Public Agency contract bounties & Smartphone Freelance App bounties (keep all loot)",
            "Merchant Access: Standard 1.0x pricing at Public Agency & City shops (Private & Shrine member perks locked)",
            "Open Recruitment: Visit any joinable Faction HQ at any time to enlist as a Tier 1 Probationary Agent",
        ]


# ---------------------------------------------------------------- Perks Evaluation
def get_active_perks(
    faction: Dict[str, Any],
    player_rank: int,
    reputation_score: int,
    salary_suspended: bool = False,
) -> List[str]:
    """Return list of active perk strings based on the player's rank and reputation score."""
    is_spirit_court = (
        str(faction.get("category") or "").strip().lower() == "spirit_court"
        or str(faction.get("hierarchy_template") or "").strip().lower() == "spirit_court"
        or str(faction.get("faction_id") or "").strip().lower()
        in ("faction_spirit_kitsune", "faction_spirit_bunian", "faction_spirit_ghoul")
    )
    if is_spirit_court:
        from mechanics.magic.spells.spirit_court_perks import get_spirit_court_active_perks
        return get_spirit_court_active_perks(faction, reputation_score)

    arch = infer_anomalous_faction_archetype(faction)
    if arch in ("public_agency", "private_agency_1", "private_agency_2", "monastic_order", "cult_faction", "clandestine_faction"):
        return get_anomalous_faction_perks_list(arch, max(1, int(player_rank or 1)), salary_suspended=bool(salary_suspended))

    if player_rank == 0:
        return []
    perks = []
    tier = get_faction_tier(reputation_score)
    tier_level = tier["tier_level"]
    discount = tier["discount_pct"]
    if discount > 0:
        perks.append(f"Quartermaster Discount: {discount}% off faction shop")
    if tier_level >= 2:
        perks.append("Safehouse Rest: Free HP/MP recovery at HQ (0 ambush risk)")
    if tier_level >= 3:
        perks.append("Social Advantage: +2 to skill checks with fellow members")
    return perks
