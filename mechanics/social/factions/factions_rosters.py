"""Session starter faction seeding and contact-to-faction roster synchronization.

Belongs here: school/world starter faction reconciliation, lorebook seeding, and contact roster matching.
Does not belong here: LLM prompt formatting (`factions_leadership.py`) or agent dossier state (`factions_anomalous.py`).
"""
from __future__ import annotations

import re
from typing import Any

from content import scenario_data
from db.social.roster_adapters import slugify_npc_id
from .factions_access import infer_anomalous_faction_archetype, is_school_club_faction
from .factions_catalog import (
    ANOMALOUS_OUTLAW_ARCHETYPES,
    get_hierarchy,
    is_spirit_court_faction,
)
from .factions_leadership import (
    _derive_role_key,
    _is_anomalous_adult_faction,
    _random_npc_name,
    _resolve_faction_hq_node_id,
    _unique_slug_id,
    _uow_ctx,
    generate_procedural_leadership_roster,
)


# ---------------------------------------------------------------- Session Seeding
def _role_leadership_rank_weight(role_str: str) -> int:
    """Returns a leadership priority weight (0-4) based on a character's role title."""
    r_low = str(role_str or "").lower().replace("-", " ").strip()
    if not r_low:
        return 0
    if "vice president" in r_low or r_low.endswith(" vp") or "deputy" in r_low:
        return 3
    if any(w in r_low for w in ("president", "director", "chief editor", "captain", "senior lead", "boss", "founder")):
        return 4
    if any(w in r_low for w in ("lead", "treasurer", "secretary", "investigator", "enforcer")):
        return 2
    if any(w in r_low for w in ("representative", "columnist", "painter", "assistant", "guard", "sprinter", "runner", "sketch artist", "clarinetist")):
        return 1
    return 0


def _match_school_roster_to_faction(
    faction_name: str,
    school_roster: list[dict],
    template: str,
    category: str = "",
    exclude_names: set[str] | None = None,
    hq_location: str = "",
) -> list[dict]:
    tiers = get_hierarchy(template)
    fac_lower = faction_name.lower()
    excl_low = {str(x).strip().lower() for x in (exclude_names or set()) if x}

    # Exclude Faculty and town citizens from student clubs, councils, and gangs unless explicitly a faculty faction
    is_faculty_faction = any(k in fac_lower for k in ("faculty", "staff", "teacher", "administration", "board"))
    non_student_grades = ("faculty", "citizen", "youth peer", "staff", "adult", "civilian")
    pool = [
        c for c in school_roster
        if (str(c.get("grade", "")).strip().lower() == "faculty") == is_faculty_faction
        and str(c.get("grade", "")).strip().lower() not in ("citizen", "youth peer")
        and (is_faculty_faction or str(c.get("grade", "")).strip().lower() not in non_student_grades)
        and str(c.get("name", "")).strip().lower() not in excl_low
    ]
    if not pool and not excl_low and not is_faculty_faction:
        pool = [
            c for c in school_roster
            if str(c.get("grade", "")).strip().lower() not in non_student_grades
        ]

    is_nsfw_club_faction = (
        str(category or "").strip().lower() == "nsfw_club"
        or any(
            str(c.get("club", "")).strip().lower() == fac_lower
            and (str(c.get("clique", "")).strip().lower() == "hedonists" or c.get("faction_category") == "nsfw_club")
            for c in pool
        )
    )

    primary_matched = []
    secondary_matched = []

    if is_nsfw_club_faction:
        for c in pool:
            club_low = str(c.get("club", "")).strip().lower()
            clique_low = str(c.get("clique", "")).strip().lower()
            if club_low == fac_lower or clique_low == "hedonists" or c.get("faction_category") == "nsfw_club":
                primary_matched.append(c)
    else:
        pool = [
            c for c in pool
            if str(c.get("clique", "")).strip().lower() != "hedonists" and c.get("faction_category") != "nsfw_club"
        ]
        if "council" in fac_lower or "student" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Student Council" or re.search(r"\bcouncil\b|\bclass representative\b|\bhallway monitor\b", r_low):
                    primary_matched.append(c)
        elif "drama" in fac_lower or "theater" in fac_lower or "theatre" in fac_lower or re.search(r"\barts?\b", fac_lower):
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                # Strictly exclude Martial Arts / Athletic Directorate from Drama & Arts clubs
                if club == "Athletic Directorate" or "martial art" in r_low:
                    continue
                if club in ("Arts & Drama Society", "Drama Club") or re.search(r"\b(drama|theater|theatre|stage|acting)\b", r_low):
                    primary_matched.append(c)
                elif club in ("Fine Arts Guild", "Arts & Music Wing") or re.search(r"\b(sketch artist|clarinetist|musician|choir)\b", r_low):
                    secondary_matched.append(c)
        elif "occult" in fac_lower or "mystery" in fac_lower or "paranormal" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Occult & Mystery Club" or re.search(r"\b(occult|mystery|tarot|paranormal)\b", r_low):
                    primary_matched.append(c)
                elif club in ("Literature & Book Circle", "Library Archives", "Astronomy & Physics Circle") or re.search(r"\b(bookworm|library|astronomer)\b", r_low):
                    secondary_matched.append(c)
        elif template == "delinquents" or any(w in fac_lower for w in ("delinquent", "rebel", "wildcat", "brawler", "gang", "blazer")):
            hq_low = f"{fac_lower} {hq_location or ''}".lower()
            is_boiler_turf = any(k in hq_low for k in ("boiler", "abandoned", "rust"))
            is_shed_turf = any(k in hq_low for k in ("behind gym", "shed"))
            turf_primary = []
            general_rebel_primary = []
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                clique = str(c.get("clique", ""))
                fac_str = str(c.get("primary_facility", "")).lower()
                club_str = str(c.get("club", "")).lower()
                comb_turf = f"{fac_str} {club_str} {r_low}"
                if clique in ("Rebels", "Slackers") or "delinquent" in club_str or re.search(r"\b(delinquent|rebel|slacker)\b", r_low):
                    if (is_boiler_turf and ("boiler" in comb_turf or "abandoned" in comb_turf)) or (
                        is_shed_turf and ("behind gym" in comb_turf or "shed" in comb_turf)
                    ):
                        turf_primary.append(c)
                    elif (is_boiler_turf and ("behind gym" in comb_turf or "shed" in comb_turf)) or (
                        is_shed_turf and ("boiler" in comb_turf or "abandoned" in comb_turf)
                    ):
                        continue
                    else:
                        general_rebel_primary.append(c)
                elif "brawler" in fac_str or "rooftop" in fac_str:
                    secondary_matched.append(c)
            primary_matched.extend(turf_primary + general_rebel_primary)
        elif any(w in fac_lower for w in ("esport", "gaming", "video game", "arcade")):
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club_low = str(c.get("club", "")).lower()
                clique_low = str(c.get("clique", "")).lower()
                if (
                    "gaming" in club_low or "esport" in club_low or "arcade" in club_low
                    or re.search(r"\b(esports?|gamer|gaming|arcade|speedrunner|streamer|console)\b", r_low)
                    or clique_low == "gamers"
                ):
                    primary_matched.append(c)
                elif "computer" in club_low or "tech" in club_low or clique_low == "nerds":
                    secondary_matched.append(c)
        elif ("athletic" in fac_lower or "varsity" in fac_lower or "sports" in fac_lower) and "esport" not in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Athletic Directorate" or re.search(r"\b(varsity|captain|sprinter|swim|basketball|runner|track|martial arts)\b", r_low):
                    primary_matched.append(c)
        elif "journalism" in fac_lower or "newspaper" in fac_lower or "media" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Journalism & Media" or re.search(r"\b(editor|columnist|reporter|broadcast)\b", r_low):
                    primary_matched.append(c)
        elif "science" in fac_lower or "robotics" in fac_lower:
            for c in pool:
                r_low = str(c.get("role", "")).lower()
                club = str(c.get("club", ""))
                if club == "Science & Robotics Club" or re.search(r"\b(robotics|science|chemistry|lab assistant)\b", r_low):
                    primary_matched.append(c)

    if not primary_matched and not secondary_matched:
        return []

    grade_weight = {"Faculty": 5, "Senior": 4, "Junior": 3, "Sophomore": 2, "Freshman": 1}
    primary_sorted = sorted(
        primary_matched,
        key=lambda x: (_role_leadership_rank_weight(x.get("role", "")), grade_weight.get(x.get("grade"), 0)),
        reverse=True,
    )
    secondary_sorted = sorted(
        secondary_matched,
        key=lambda x: (_role_leadership_rank_weight(x.get("role", "")), grade_weight.get(x.get("grade"), 0)),
        reverse=True,
    )
    matched_sorted = primary_sorted + [c for c in secondary_sorted if c not in primary_sorted]

    roster = []
    used_indices = 0
    used_names = {str(c.get("name", "")).strip() for c in school_roster if c.get("name")}
    if exclude_names:
        used_names.update(str(x).strip() for x in exclude_names if x)
    for tier in reversed(tiers):
        if used_indices < len(matched_sorted):
            char = matched_sorted[used_indices]
            roster.append({
                "rank": tier["rank"],
                "title": tier["title"],
                "name": char["name"],
                "npc_id": str(char.get("npc_id") or slugify_npc_id(char["name"])),
                "race": char.get("race", ""),
                "gender": char.get("gender", ""),
                "is_player": False,
                "is_vacant": False
            })
            used_indices += 1
        else:
            gen_name = _random_npc_name(used_names, "high_school_drama")
            used_names.add(gen_name)
            roster.append({
                "rank": tier["rank"],
                "title": tier["title"],
                "name": gen_name,
                "npc_id": slugify_npc_id(gen_name),
                "race": "",
                "is_player": False,
                "is_vacant": False,
                "is_synthetic_officer": True,
            })
    roster.sort(key=lambda x: x["rank"], reverse=True)
    return roster


def sync_faction_rosters_with_contacts(session_id: int) -> list[dict]:
    """
    Synchronizes faction leadership rosters with established character contacts and school_directory.
    1. Self-heals student faction rosters that mistakenly contain Faculty or mismatched clubs.
    2. Places established contacts with matching faction/club titles into their canonical rank,
       cascading displaced non-contact officers down by one rank instead of deleting them.
    3. Preserves rich narrative descriptions and dispositions in lorebook while keeping
       generic officer descriptions up to date.
    4. Bidirectionally syncs faction officers into school_directory in school scenarios.
    """
    import db
    from mechanics.world.locations.seeds import is_school_scenario

    factions = db.get_factions(session_id)
    if not factions:
        return []

    sess = db.get_session_meta(session_id)
    scen_key = sess.get("scenario", "fantasy") if sess else "fantasy"
    from content import scenario_data as _sd_sync
    is_school = is_school_scenario(scen_key) or _sd_sync.is_anomalous_high_school_scenario(scen_key)

    contacts = db.get_contacts(session_id, resolve_relations=False) or []
    school_roster = db.get_school_roster(session_id) if is_school else []
    dir_by_name = {str(r.get("name", "")).strip().lower(): r for r in (school_roster or []) if r.get("name")}

    existing_lore_persons = {}
    try:
        lb = db.get_lorebook(session_id) or {}
        for p in lb.get("person", []):
            if p.get("name"):
                existing_lore_persons[str(p["name"]).strip().lower()] = p
    except Exception:
        pass

    generic_desc_re = re.compile(r"^[A-Za-z0-9 &'\-]{2,40} of [A-Za-z0-9 &'\-]{2,45}\.$", re.IGNORECASE)

    def _normalize_title(t: str) -> str:
        t_clean = str(t or "").lower().replace("-", " ")
        for prefix in ("student council", "council", "club", "disciplinary", "salon"):
            t_clean = t_clean.replace(prefix, "")
        t_clean = t_clean.replace("&", " ").strip()
        return " ".join(t_clean.split())

    def _clubs_match(fac_low: str, club_low: str) -> bool:
        if not fac_low or not club_low:
            return False
        if fac_low in club_low or club_low in fac_low:
            return True
        if "drama" in fac_low and any(w in club_low for w in ("drama", "theater", "theatre")):
            return True
        if "council" in fac_low and "council" in club_low:
            return True
        if "occult" in fac_low and ("occult" in club_low or "mystery" in club_low):
            return True
        if ("esport" in fac_low or "gaming" in fac_low) and any(w in club_low for w in ("esport", "gaming", "arcade")):
            return True
        if ("esport" not in fac_low and "esport" not in club_low) and (
            "athletic" in fac_low or "varsity" in fac_low or "sports" in fac_low
        ) and any(w in club_low for w in ("athletic", "varsity", "sports")):
            return True
        return False

    updated_any = False
    new_dir_entries = []

    for f in factions:
        roster = list(f.get("leadership_roster") or [])
        if not roster:
            continue

        fac_name_orig = f.get("name", "")
        fac_name = fac_name_orig.lower()
        roster_modified = False
        displaced_off_roster = set()
        changed_member_names: set[str] = set()

        # 1. Self-heal student faction rosters if they contain Faculty or wrong-club entries (e.g. Martial Arts in Drama Club)
        if is_school and school_roster and is_school_club_faction(f):
            is_fac_faction = any(k in fac_name for k in ("faculty", "staff", "teacher", "administration", "board"))
            if not is_fac_faction:
                has_invalid_member = False
                for r_entry in roster:
                    m_name_low = str(r_entry.get("name", "")).strip().lower()
                    dir_entry = dir_by_name.get(m_name_low)
                    if dir_entry:
                        if str(dir_entry.get("grade", "")).strip().lower() == "faculty":
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                        elif ("drama" in fac_name or "theater" in fac_name) and (
                            dir_entry.get("club") == "Athletic Directorate" or "martial art" in str(dir_entry.get("role", "")).lower()
                        ):
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                        elif ("occult" in fac_name or "mystery" in fac_name) and (
                            dir_entry.get("clique") == "Rebels" or "delinquent" in str(dir_entry.get("role", "")).lower()
                        ):
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                        elif ("esport" in fac_name or "gaming" in fac_name) and (
                            dir_entry.get("club") == "Athletic Directorate" or "varsity" in str(dir_entry.get("role", "")).lower()
                        ):
                            has_invalid_member = True
                            displaced_off_roster.add(m_name_low)
                if has_invalid_member:
                    rebuilt = _match_school_roster_to_faction(fac_name_orig, school_roster, f.get("hierarchy_template", "club"), category=f.get("category", ""), hq_location=f.get("hq_location_id", ""))
                    if rebuilt and len(rebuilt) == len(roster):
                        roster = rebuilt
                        roster_modified = True
                        changed_member_names.update(
                            str(re_item.get("name") or "").strip().lower()
                            for re_item in roster
                            if re_item.get("name")
                        )

        # 2. Match contacts to ranks in this faction
        contact_by_rank: dict[int, dict] = {}
        for r_entry in roster:
            r_title = r_entry.get("title", "").strip().lower()
            r_rank = r_entry.get("rank", 1)
            if not r_title or r_entry.get("is_player"):
                continue

            for c in contacts:
                c_name = c.get("name", "").strip()
                if not c_name:
                    continue
                b = c.get("basic_info") or {}
                c_role = str(b.get("role") or c.get("role") or "").strip().lower()
                c_club_role = str(b.get("club_role") or "").strip().lower()
                c_club = str(b.get("club") or b.get("faction") or b.get("faction_affiliation") or c.get("faction") or "").strip().lower()

                if (not c_role or c_role in ("student", "companion", "resident", "contact", "none")) and not c_club_role:
                    continue

                # Ensure contact's club/faction actually belongs to this faction before matching titles
                faction_matches = _clubs_match(fac_name, c_club) or (fac_name in c_role)
                if not faction_matches and any(w in fac_name for w in ("council", "disciplinary")):
                    faction_matches = any(w in c_role for w in ("council", "disciplinary")) or any(w in c_club for w in ("council", "disciplinary"))
                if not faction_matches:
                    continue

                is_match = False
                role_candidates = [c_role] if c_role else []
                if c_club_role and (not c_role or ("vice" in c_role) == ("vice" in c_club_role)):
                    role_candidates.append(c_club_role)

                for cand_role in role_candidates:
                    if not cand_role:
                        continue
                    if cand_role.replace("-", " ") == r_title.replace("-", " "):
                        is_match = True
                        break
                    norm_cand = _normalize_title(cand_role)
                    norm_r = _normalize_title(r_title)
                    if norm_cand and norm_cand == norm_r:
                        is_match = True
                        break

                if is_match:
                    contact_by_rank[r_rank] = c
                    break

        # 3. Apply contact assignments and cascade displaced officers down by one rank
        if contact_by_rank:
            roster.sort(key=lambda x: x.get("rank", 0), reverse=True)
            contact_names_low = {c["name"].strip().lower() for c in contact_by_rank.values() if c.get("name")}
            assigned_names_low = set()
            carry_over_name = None
            carry_over_npc_id = ""

            for r_entry in roster:
                if r_entry.get("is_player"):
                    if r_entry.get("name"):
                        assigned_names_low.add(r_entry["name"].strip().lower())
                    continue

                r_rank = r_entry.get("rank", 1)
                old_name = str(r_entry.get("name") or "").strip()
                old_npc_id = str(r_entry.get("npc_id") or "").strip()
                old_low = old_name.lower()

                if r_rank in contact_by_rank:
                    matched_c_row = contact_by_rank[r_rank]
                    new_name = matched_c_row["name"].strip()
                    new_npc_id = str(matched_c_row.get("npc_id") or slugify_npc_id(new_name)).strip()
                    new_low = new_name.lower()
                    if old_name and old_low != new_low and old_low not in contact_names_low and old_low not in assigned_names_low and carry_over_name is None:
                        carry_over_name = old_name
                        carry_over_npc_id = old_npc_id
                    if old_name != new_name or old_npc_id != new_npc_id:
                        r_entry["name"] = new_name
                        r_entry["npc_id"] = new_npc_id
                        r_entry["is_vacant"] = False
                        roster_modified = True
                        changed_member_names.add(new_low)
                    assigned_names_low.add(new_low)
                else:
                    if carry_over_name and carry_over_name.lower() not in assigned_names_low and carry_over_name.lower() not in contact_names_low:
                        next_carry = old_name if (old_name and old_low not in assigned_names_low and old_low not in contact_names_low) else None
                        next_carry_id = old_npc_id if next_carry else ""
                        if r_entry.get("name") != carry_over_name or str(r_entry.get("npc_id") or "") != carry_over_npc_id:
                            r_entry["name"] = carry_over_name
                            r_entry["npc_id"] = carry_over_npc_id or slugify_npc_id(carry_over_name)
                            r_entry["is_vacant"] = False
                            roster_modified = True
                            changed_member_names.add(carry_over_name.lower())
                        assigned_names_low.add(carry_over_name.lower())
                        carry_over_name = next_carry
                        carry_over_npc_id = next_carry_id
                    else:
                        if old_low:
                            assigned_names_low.add(old_low)

            if carry_over_name and carry_over_name.lower() not in assigned_names_low:
                displaced_off_roster.add(carry_over_name.lower())

        for r_entry in roster:
            m_name = str(r_entry.get("name") or "").strip()
            if not m_name or r_entry.get("is_vacant") or r_entry.get("is_player"):
                continue
            if not r_entry.get("race"):
                m_low = m_name.lower()
                if m_low in dir_by_name and dir_by_name[m_low].get("race"):
                    r_entry["race"] = dir_by_name[m_low]["race"]
                else:
                    c_match = next((c for c in contacts if c.get("name", "").strip().lower() == m_low), None)
                    if c_match and c_match.get("race"):
                        r_entry["race"] = c_match["race"]
                    else:
                        from mechanics.characters.races import normalize_race
                        r_entry["race"] = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{m_low}")
                roster_modified = True

        if roster_modified:
            f["leadership_roster"] = roster
            db.update_faction_leadership_roster(session_id, f["faction_id"], roster)
            updated_any = True

        # 4. Sync roster members with lorebook (preserving rich narrative descriptions) and school_directory
        for r_entry in roster:
            m_name = str(r_entry.get("name") or "").strip()
            if not m_name or r_entry.get("is_vacant") or r_entry.get("is_player"):
                continue
            m_low = m_name.lower()
            r_title = r_entry.get("title", "Member")
            generic_desc = f"{r_title} of {fac_name_orig}."

            existing_lb = existing_lore_persons.get(m_low)
            should_update_lb = False
            desc_to_write = ""
            disp_to_write = "neutral"

            if not existing_lb:
                should_update_lb = True
                desc_to_write = generic_desc
            else:
                cur_lb_desc = str(existing_lb.get("description") or "").strip()
                cur_lb_disp = str(existing_lb.get("disposition") or "neutral").strip() or "neutral"
                cur_lb_fac = str(existing_lb.get("faction") or "").strip()
                disp_to_write = cur_lb_disp
                if not cur_lb_desc or generic_desc_re.match(cur_lb_desc):
                    if cur_lb_desc != generic_desc or cur_lb_fac != fac_name_orig:
                        should_update_lb = True
                        desc_to_write = generic_desc
                elif cur_lb_fac != fac_name_orig:
                    should_update_lb = True
                    desc_to_write = ""  # Preserves existing rich description via COALESCE(NULLIF(?, ''), description)

            matched_c = contact_by_rank.get(r_entry.get("rank", 0))
            if should_update_lb or m_low in changed_member_names:
                try:
                    from mechanics.characters.persona import infer_contact_gender
                    m_gender = r_entry.get("gender") or (matched_c.get("gender") if matched_c else None) or infer_contact_gender({"name": m_name}) or "female"
                    db.upsert_lorebook_entity(
                        session_id=session_id,
                        entity_type="person",
                        name=m_name,
                        description=desc_to_write,
                        disposition=disp_to_write,
                        faction=fac_name_orig,
                        gender=m_gender
                    )
                except Exception:
                    pass

            # Bidirectional sync to school_directory ONLY for non-synthetic school club/student faction officers
            # (never dump unmet synthetic filler officers into the student-only directory).
            if (
                is_school
                and is_school_club_faction(f)
                and not r_entry.get("is_synthetic_officer")
                and m_low not in dir_by_name
            ):
                b_info = (matched_c.get("basic_info") or {}) if matched_c else {}
                c_grade = str(b_info.get("grade") or ("Senior" if r_entry.get("rank", 1) >= 3 else "Junior")).strip()
                c_role_str = str(b_info.get("role") or r_title).strip()
                c_fac_loc = str(b_info.get("location") or f.get("hq_location_id") or "").strip()
                c_desc_str = str(b_info.get("description") or generic_desc).strip()
                from mechanics.characters.persona import infer_contact_gender
                from mechanics.characters.races import normalize_race
                m_gender = r_entry.get("gender") or (matched_c.get("gender") if matched_c else None) or (b_info.get("gender") if b_info else None) or infer_contact_gender({"name": m_name}) or "female"
                m_race = r_entry.get("race") or (matched_c.get("race") if matched_c else None) or (b_info.get("race") if b_info else None)
                if not m_race:
                    m_race = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{m_low}")
                else:
                    m_race = normalize_race(m_race, scen_key=scen_key, seed=f"{session_id}:officer:{m_low}")
                new_rec = {
                    "session_id": session_id,
                    "npc_id": m_low.replace(" ", "_"),
                    "name": m_name,
                    "gender": m_gender,
                    "race": m_race,
                    "role": c_role_str,
                    "grade": c_grade,
                    "club": fac_name_orig,
                    "clique": str(b_info.get("clique") or fac_name_orig),
                    "primary_facility": c_fac_loc,
                    "secondary_facility": "",
                    "sibling_name": str(b_info.get("sibling_name") or ""),
                    "personality_summary": c_desc_str,
                    "is_hydrated": 1,
                }
                new_dir_entries.append(new_rec)
                dir_by_name[m_low] = new_rec

        # Clean up stale generic lorebook descriptions for anyone displaced off the 4-tier roster
        for disp_low in displaced_off_roster:
            existing_lb = existing_lore_persons.get(disp_low)
            if existing_lb:
                cur_lb_desc = str(existing_lb.get("description") or "").strip()
                if generic_desc_re.match(cur_lb_desc):
                    dir_entry = dir_by_name.get(disp_low)
                    if dir_entry:
                        new_d = f"{dir_entry.get('role', 'Student')} ({dir_entry.get('grade', 'Student')})."
                        new_fac = dir_entry.get("club", "")
                        try:
                            with db.get_conn() as conn:
                                conn.execute(
                                    "UPDATE lorebook SET description=?, faction=? WHERE session_id=? AND LOWER(name)=?",
                                    (new_d, new_fac, session_id, disp_low)
                                )
                        except Exception:
                            pass

    if new_dir_entries:
        try:
            db.save_school_roster(session_id, new_dir_entries)
        except Exception:
            pass

    if is_school:
        try:
            from mechanics.characters.rosters.employment_policy import heal_invalid_teen_civilian_employment

            heal_invalid_teen_civilian_employment(session_id, scen_key=scen_key, factions=factions)
        except Exception:
            pass

    if updated_any:
        return db.get_factions(session_id)
    return factions


def _seed_faction_roster_lorebook(session_id: int, faction_name: str, roster: list[dict], scen_key: str) -> None:
    """Seeds named faction roster members into the lorebook for canonical grounding."""
    import db
    from mechanics.characters.races import normalize_race
    from mechanics.characters.persona import infer_contact_gender
    from mechanics.characters.rosters.population_seeder import collect_session_species_coat_counts
    from mechanics.intimacy.appearance import normalize_appearance

    used_coat_counts = collect_session_species_coat_counts(session_id) if session_id else {}
    for member in roster:
        if member.get("is_vacant") or not member.get("name"):
            continue
        member_name = member["name"]
        member_title = member.get("title", "")
        description = f"{member_title} of {faction_name}." if member_title else f"Member of {faction_name}."

        if member.get("race"):
            member_race = normalize_race(member["race"], scen_key=scen_key, seed=member_name)
        else:
            fallback_race = normalize_race("", scen_key=scen_key, seed=member_name)
            member_race = fallback_race if fallback_race != "human" else ""

        member_gender = member.get("gender") or infer_contact_gender({"name": member_name}) or "female"
        member_app = normalize_appearance(
            {},
            gender=member_gender,
            race=member_race,
            scen_key=scen_key,
            desc=description,
            name=member_name,
            used_coat_counts=used_coat_counts,
        )

        try:
            db.upsert_lorebook_entity(
                session_id=session_id,
                entity_type="person",
                name=member_name,
                description=description,
                disposition="neutral",
                faction=faction_name,
                traits=[],
                motivation="",
                mannerisms="",
                race=member_race,
                gender=member_gender,
                appearance=member_app,
            )
        except Exception:
            pass


def _build_school_faction_roster(
    faction_name: str,
    school_roster: list[dict],
    template: str,
    category: str,
    scen_key: str,
    session_id: int,
    exclude_names: set[str] | None = None,
    hq_location: str = "",
) -> list[dict]:
    """Builds a school faction leadership roster from school_directory or procedural fallback."""
    roster: list[dict] = []
    if school_roster:
        roster = _match_school_roster_to_faction(
            faction_name,
            school_roster,
            template,
            category=category,
            exclude_names=exclude_names,
            hq_location=hq_location,
        )
    if not roster:
        roster = generate_procedural_leadership_roster(template, scen_key)
        from mechanics.characters.races import normalize_race
        for r in roster:
            if not r.get("race") and r.get("name"):
                r["race"] = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{r['name'].lower()}")
    return roster


def _reconcile_school_starter_factions_and_rivals(session_id: int, scen_key: str, existing: list[dict]) -> None:
    """
    Backfills missing pregenerated school clubs (Esports & Gaming Club, second
    delinquent gang), updates legacy HQ mappings to dedicated Major/Minor club
    nodes, and ensures delinquent gangs always list each other as rivals.
    Runs atomically inside a single `db.UnitOfWork()`.
    """
    import db
    from mechanics.world.locations.seeds import is_school_scenario

    if db.is_in_readonly_uow():
        return

    is_school = is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key)
    if not is_school or not existing:
        return

    with db.UnitOfWork():
        _reconcile_school_starter_factions_and_rivals_tx(session_id, scen_key, existing)


def _reconcile_school_starter_factions_and_rivals_tx(session_id: int, scen_key: str, existing: list[dict]) -> None:
    import db
    from content import namegen

    is_anom_hs = scenario_data.is_anomalous_high_school_scenario(scen_key)
    athletics_node = "loc_school_athletics" if is_anom_hs else "bld_school_athletics"

    school_roster: list[dict] = []
    def _get_school_roster() -> list[dict]:
        if not school_roster:
            from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
            school_roster.extend(ensure_school_directory_exists({"id": session_id, "scenario": scen_key}) or [])
        return school_roster

    is_seeded_starter_set = len(existing) >= 3
    has_gaming = any(any(k in (f.get("name") or "").lower() for k in ("esport", "gaming")) for f in existing)
    if is_seeded_starter_set and not has_gaming:
        sr = _get_school_roster()
        gaming_roster = _build_school_faction_roster(
            "Esports & Gaming Club", sr, "club", "club", scen_key, session_id
        )
        db.upsert_faction(
            session_id=session_id,
            name="Esports & Gaming Club",
            delta_score=0,
            category="club",
            hq_location_id="Esports & Gaming Clubroom",
            hq_node_id="loc_gaming_clubroom",
            notes="A competitive student club hosting LAN tournaments, retro arcade nights, and strategy scrimmages inside the General Student Clubroom Wing.",
            hierarchy_template="club",
            leadership_roster=gaming_roster,
        )
        _seed_faction_roster_lorebook(session_id, "Esports & Gaming Club", gaming_roster, scen_key)
        existing = db.get_factions(session_id)

    delinq_facs = [
        f for f in existing
        if f.get("category") == "delinquents" or f.get("hierarchy_template") == "delinquents"
    ]
    if (is_seeded_starter_set or len(delinq_facs) >= 1) and len(delinq_facs) < 2:
        sr = _get_school_roster()
        used_fac_names = {str(f.get("name", "")).strip() for f in existing if f.get("name")}
        used_member_names: set[str] = set()
        for df in delinq_facs:
            for r in (df.get("leadership_roster") or []):
                rn = str(r.get("name", "")).strip().lower()
                if rn:
                    used_member_names.add(rn)

        slots_to_add = [
            ("Behind Gym Storage Sheds", "loc_behind_gym_sheds",
             "A streetwise group of rebellious students and brawlers claiming the sheds behind the athletics complex."),
            ("Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den",
             "A rival gang of outcasts and street brawlers entrenched in the Abandoned Old Campus Wing boiler room, locked in constant turf rivalry with the gym-shed crew."),
        ]
        if len(delinq_facs) == 1:
            first_hq = (delinq_facs[0].get("hq_location_id") or "").strip()
            if first_hq == "Abandoned Wing Boiler-Room Den":
                slots_to_add = [slots_to_add[0]]
            else:
                slots_to_add = [slots_to_add[1]]

        for hq_name, hq_node, notes in slots_to_add:
            new_gang_name = ""
            for _ in range(20):
                cand = namegen.generate_faction_name("high_school_drama", "delinquents")
                if cand not in used_fac_names:
                    new_gang_name = cand
                    break
            if not new_gang_name or new_gang_name in used_fac_names:
                new_gang_name = "Boiler Room Strays" if "Boiler" in hq_name else "Gym Shed Wildcats"
                if new_gang_name in used_fac_names:
                    new_gang_name = f"{new_gang_name} Crew"
            used_fac_names.add(new_gang_name)

            gang_roster = _build_school_faction_roster(
                new_gang_name, sr, "delinquents", "delinquents", scen_key, session_id, exclude_names=used_member_names, hq_location=hq_name
            )
            for r in gang_roster:
                rn = str(r.get("name", "")).strip().lower()
                if rn:
                    used_member_names.add(rn)
            db.upsert_faction(
                session_id=session_id,
                name=new_gang_name,
                delta_score=0,
                category="delinquents",
                hq_location_id=hq_name,
                hq_node_id=hq_node,
                notes=notes,
                hierarchy_template="delinquents",
                leadership_roster=gang_roster,
            )
            _seed_faction_roster_lorebook(session_id, new_gang_name, gang_roster, scen_key)
        existing = db.get_factions(session_id)

    # Reconcile institutional HQ node/location IDs for existing sessions
    delinq_idx = 0
    for f in existing:
        if not is_school_club_faction(f):
            continue
        fname = f.get("name", "")
        flow = fname.lower()
        cat = str(f.get("category") or "").lower()
        tmpl = str(f.get("hierarchy_template") or "").lower()
        hq_loc = str(f.get("hq_location_id") or "")
        hq_node = str(f.get("hq_node_id") or "")

        target_loc = ""
        target_node = ""
        if "student council" in flow:
            if hq_node in ("", "loc_student_council", "sub_student_council") or not hq_loc:
                target_loc, target_node = "Student Council Office", "loc_student_council_facility"
        elif flow == "drama club" or "drama club" in flow:
            if hq_loc in ("", "School Auditorium Stage") or hq_node in ("", "loc_auditorium", "loc_auditorium_stage"):
                target_loc, target_node = "Campus Auditorium & Drama Theater", "loc_drama_club_facility"
        elif "varsity athletic" in flow or "athletic directorate" in flow:
            if (
                hq_loc in ("", "Main Gymnasium")
                or hq_node in ("", "loc_gym", "loc_sports_club_facility")
                or (not is_anom_hs and hq_node == "loc_school_athletics")
            ):
                target_loc, target_node = "Varsity Athletic Directorate & Gymnasium", athletics_node
        elif "occult" in flow:
            if not hq_loc or hq_node in ("", "sub_old_storage_3b", "sub_occult_clubroom"):
                target_loc, target_node = "Old Storage Room 3-B", "loc_old_storage_3b"
        elif "esport" in flow or "gaming" in flow:
            if hq_loc in ("", "Esports Clubroom & Media Lab") or not hq_node:
                target_loc, target_node = "Esports & Gaming Clubroom", "loc_gaming_clubroom"
        elif cat == "nsfw_club" or "velvet" in hq_loc.lower():
            if not hq_loc or hq_node in ("", "loc_abandoned_school_wing", "loc_nsfw_faction_hq"):
                target_loc, target_node = "Velvet Basement Salon", "loc_nsfw_club_facility"
        elif cat == "delinquents" or tmpl == "delinquents":
            if hq_loc == "Abandoned Wing Boiler-Room Den" or hq_node == "loc_delinquent_boiler_den":
                if not hq_loc or not hq_node:
                    target_loc, target_node = "Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den"
            elif hq_loc == "Behind Gym Storage Sheds" or hq_node in ("", "sub_custodian_boiler_locker"):
                if delinq_idx == 0 or hq_loc == "Behind Gym Storage Sheds" or hq_node == "sub_custodian_boiler_locker":
                    target_loc, target_node = "Behind Gym Storage Sheds", "loc_behind_gym_sheds"
                else:
                    target_loc, target_node = "Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den"
            elif not hq_loc or not hq_node:
                if delinq_idx == 0:
                    target_loc, target_node = "Behind Gym Storage Sheds", "loc_behind_gym_sheds"
                else:
                    target_loc, target_node = "Abandoned Wing Boiler-Room Den", "loc_delinquent_boiler_den"
            delinq_idx += 1

        if target_loc and target_node and (hq_loc != target_loc or hq_node != target_node):
            db.upsert_faction(
                session_id=session_id,
                name=fname,
                delta_score=0,
                hq_location_id=target_loc,
                hq_node_id=target_node,
            )

    # Always make delinquent gangs mutual rivals
    refreshed = db.get_factions(session_id)
    delinq_fids = [
        f["faction_id"]
        for f in refreshed
        if (f.get("category") == "delinquents" or f.get("hierarchy_template") == "delinquents")
        and f.get("faction_id")
    ]
    if len(delinq_fids) >= 2:
        for df in refreshed:
            if not (df.get("category") == "delinquents" or df.get("hierarchy_template") == "delinquents"):
                continue
            df_fid = df.get("faction_id", "")
            existing_rivals = list(df.get("rival_faction_ids") or [])
            merged = list(existing_rivals)
            for peer_fid in delinq_fids:
                if peer_fid and peer_fid != df_fid and peer_fid not in merged:
                    merged.append(peer_fid)
            if merged != existing_rivals:
                db.upsert_faction(
                    session_id=session_id,
                    name=df["name"],
                    delta_score=0,
                    rival_faction_ids=merged,
                )


def ensure_starter_factions(session_id: int, scenario_key: str = "fantasy") -> list[dict]:
    """
    Ensures pre-discovered starter factions exist in SQLite for the session.
    If no factions are recorded yet for this session, populates the scenario's
    starter factions, generates 4-tier procedural NPC leadership rosters with
    proper personal names, and saves them into SQLite.
    Also seeds named roster members into the lorebook so the LLM knows their
    canonical full names before the player meets them in-game.
    """
    import db
    from content import namegen
    from mechanics.world.locations.seeds import is_school_scenario

    scen_key = scenario_key or "fantasy"
    existing = db.get_factions(session_id)
    if db.is_in_readonly_uow():
        return existing
    if existing:
        _reconcile_school_starter_factions_and_rivals(session_id, scen_key, existing)
        return sync_faction_rosters_with_contacts(session_id)

    is_nsfw = scenario_data.is_nsfw_scenario(scen_key)
    is_anom = scenario_data.is_anomalous_incursions_scenario(scen_key)
    starters = namegen.get_scenario_starter_factions(
        scen_key, is_nsfw=is_nsfw, hash_val=db.get_session_world_seed(int(session_id)) if session_id else 1
    )

    school_roster = []
    if is_school_scenario(scen_key) or scenario_data.is_anomalous_high_school_scenario(scen_key):
        from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
        school_roster = ensure_school_directory_exists({"id": session_id, "scenario": scen_key})

    # Pre-calculate faction IDs for diplomacy matrix in Anomalous Incursions
    arch_to_fid = {}
    for fac in starters:
        arch = fac.get("archetype_key", "")
        if arch:
            arch_to_fid[arch] = fac["name"].strip().lower().replace(" ", "_")

    delinquent_fids = [
        fac["name"].strip().lower().replace(" ", "_")
        for fac in starters
        if fac.get("category") == "delinquents" or fac.get("hierarchy_template") == "delinquents"
    ]
    used_delinquent_names: set[str] = set()

    for fac in starters:
        name = fac["name"]
        template = fac.get("hierarchy_template", "guild")
        arch_key = fac.get("archetype_key", "")
        category = arch_key if (is_anom and arch_key) else fac.get("category", "guild")
        hq = fac.get("hq_location_id", "")
        notes = fac.get("notes", "")
        is_delinq_fac = (template == "delinquents" or category == "delinquents")

        roster = []
        if school_roster and not arch_key:
            roster = _match_school_roster_to_faction(
                name,
                school_roster,
                template,
                category=category,
                exclude_names=used_delinquent_names if is_delinq_fac else None,
                hq_location=hq,
            )

        if not roster:
            roster = generate_procedural_leadership_roster(template, scen_key)
            if school_roster and arch_key:
                # Never let throwaway anomalous placeholder officers collide with real student names
                # (which triggers heal_invalid_teen_civilian_employment to purge the student).
                taken_student_names = {
                    str(s.get("name") or "").strip() for s in school_roster if s.get("name")
                }
                taken_student_low = {nm.lower() for nm in taken_student_names}
                for r in roster:
                    rn = str(r.get("name") or "").strip()
                    if rn and rn.lower() in taken_student_low:
                        new_nm = _random_npc_name(taken_student_names, scen_key)
                        taken_student_names.add(new_nm)
                        taken_student_low.add(new_nm.lower())
                        r["name"] = new_nm
                        r["npc_id"] = slugify_npc_id(new_nm)
            from mechanics.characters.races import normalize_race
            for r in roster:
                if not r.get("race") and r.get("name"):
                    r["race"] = normalize_race("", scen_key=scen_key, seed=f"{session_id}:officer:{r['name'].lower()}")

        if is_delinq_fac:
            for r in roster:
                rn = str(r.get("name", "")).strip().lower()
                if rn:
                    used_delinquent_names.add(rn)

        initial_delta = 0
        allied_ids = []
        rival_ids = []
        if is_anom and arch_key:
            sess_seed = db.get_session(session_id) or {}
            player_start_arch = str(
                sess_seed.get("anomalous_starting_faction") or sess_seed.get("starting_faction_id") or ""
            ).strip().lower()
            friendly_archs = ["public_agency", "private_agency_1", "private_agency_2", "monastic_order"]
            outlaw_archs = ["cult_faction", "clandestine_faction"]
            if player_start_arch in ANOMALOUS_OUTLAW_ARCHETYPES:
                if arch_key == player_start_arch:
                    initial_delta = 25
                    rival_ids = [arch_to_fid[a] for a in friendly_archs + outlaw_archs if a != arch_key and a in arch_to_fid]
                else:
                    initial_delta = -25
                    if arch_key in friendly_archs:
                        allied_ids = [arch_to_fid[a] for a in friendly_archs if a != arch_key and a in arch_to_fid]
                        rival_ids = [arch_to_fid[a] for a in outlaw_archs if a in arch_to_fid]
                        if arch_key == "private_agency_1" and "private_agency_2" in arch_to_fid:
                            rival_ids.insert(0, arch_to_fid["private_agency_2"])
                        elif arch_key == "private_agency_2" and "private_agency_1" in arch_to_fid:
                            rival_ids.insert(0, arch_to_fid["private_agency_1"])
                    else:
                        rival_ids = [arch_to_fid[a] for a in friendly_archs + outlaw_archs if a != arch_key and a in arch_to_fid]
            elif arch_key in friendly_archs:
                initial_delta = 25
                allied_ids = [arch_to_fid[a] for a in friendly_archs if a != arch_key and a in arch_to_fid]
                rival_ids = [arch_to_fid[a] for a in outlaw_archs if a in arch_to_fid]
                if arch_key == "private_agency_1" and "private_agency_2" in arch_to_fid:
                    rival_ids.insert(0, arch_to_fid["private_agency_2"])
                elif arch_key == "private_agency_2" and "private_agency_1" in arch_to_fid:
                    rival_ids.insert(0, arch_to_fid["private_agency_1"])
            else:
                initial_delta = -25
                rival_ids = [arch_to_fid[a] for a in friendly_archs + outlaw_archs if a != arch_key and a in arch_to_fid]
        elif is_delinq_fac and len(delinquent_fids) >= 2:
            cur_fid = name.strip().lower().replace(" ", "_")
            rival_ids = [fid for fid in delinquent_fids if fid != cur_fid]

        db.upsert_faction(
            session_id=session_id,
            name=name,
            delta_score=initial_delta,
            category=category,
            hq_location_id=hq,
            hq_node_id=fac.get("hq_node_id", ""),
            notes=notes,
            hierarchy_template=template,
            leadership_roster=roster,
            rival_faction_ids=rival_ids,
            allied_faction_ids=allied_ids,
        )

        # Seed named roster members into the lorebook so the LLM knows their
        # canonical full names before the player physically meets them.
        # In Anomalous scenarios, ensure_anomalous_agent_roster below replaces
        # generic placeholder officers with the canonical Special Agents roster.
        if not is_anom:
            _seed_faction_roster_lorebook(session_id, name, roster, scen_key)

    if is_anom:
        try:
            from mechanics.characters.rosters.agent_roster import ensure_anomalous_agent_roster
            ensure_anomalous_agent_roster(session_id, scen_key)
        except Exception:
            pass
        backfill_missing_faction_npc_ids(session_id, scen_key=scen_key)

    return sync_faction_rosters_with_contacts(session_id)


def _load_faction_binding_pools(session_id: int) -> dict[str, Any]:
    """Load world_roster, contacts, agent_roster, folklore_roster, and school_directory once."""
    import db

    sess = db.get_session(session_id) or {}
    extra = sess.get("extra") if isinstance(sess.get("extra"), dict) else {}
    wr_rows = db.get_world_roster(session_id, include_legacy_rosters=False) or []
    contacts_rows = db.get_contacts(session_id, resolve_relations=False, ensure_scene=False) or []
    agent_roster = db.get_anomalous_agent_roster(session_id) or []
    school_roster = db.get_school_roster(session_id) or []
    raw_folklore = sess.get("folklore_villager_roster") or extra.get("folklore_villager_roster") or []
    folklore_roster = [r for r in raw_folklore if isinstance(r, dict)] if isinstance(raw_folklore, list) else []

    by_name: dict[str, dict[str, Any]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    agent_by_faction_role: dict[tuple[str, str], dict[str, Any]] = {}
    agent_by_faction_rank: dict[tuple[str, int], list[dict[str, Any]]] = {}

    def _register(row: dict[str, Any], source_tag: str) -> None:
        if not isinstance(row, dict):
            return
        nm = str(row.get("name") or "").strip()
        nid = str(row.get("npc_id") or "").strip()
        if not nid:
            return
        wrapped = {"npc_id": nid, "name": nm, "row": row, "source": source_tag}
        by_id.setdefault(nid.lower(), wrapped)
        if nm:
            by_name.setdefault(nm.lower(), wrapped)

    # Precedence: canonical Special Cast rosters -> world_roster -> contacts
    for ag in agent_roster:
        if not isinstance(ag, dict):
            continue
        _register(ag, "agent_roster")
        ag_fac = str(ag.get("faction_archetype_key") or ag.get("faction_id") or "").strip().lower()
        ag_role = _derive_role_key(ag.get("role") or "")
        ag_tier = int(ag.get("agent_tier") or ag.get("rank") or 0)
        if ag_fac and ag_role:
            agent_by_faction_role.setdefault((ag_fac, ag_role), ag)
        if ag_fac and ag_tier > 0:
            agent_by_faction_rank.setdefault((ag_fac, ag_tier), []).append(ag)

    for fk in folklore_roster:
        _register(fk, "folklore_roster")
    for sr in school_roster:
        _register(sr, "school_directory")
    for wr in wr_rows:
        _register(wr, "world_roster")
    for c_row in contacts_rows:
        _register(c_row, "contacts")

    return {
        "session": sess,
        "wr_rows": wr_rows,
        "wr_by_id": {str(r.get("npc_id") or "").strip().lower(): r for r in wr_rows if r.get("npc_id")},
        "contacts_rows": contacts_rows,
        "agent_roster": agent_roster,
        "folklore_roster": folklore_roster,
        "school_roster": school_roster,
        "by_name": by_name,
        "by_id": by_id,
        "agent_by_faction_role": agent_by_faction_role,
        "agent_by_faction_rank": agent_by_faction_rank,
    }


def backfill_missing_faction_npc_ids(session_id: int, scen_key: str = "") -> int:
    """Backfill missing `npc_id` (and `role_key`/`is_student_agent` on Special Agents) in
    `factions.leadership_roster_json` by matching name then faction-scoped role against existing
    `agent_roster` / `folklore_roster` / `school_directory` / `world_roster` / `contacts` rows.
    Never mints duplicate officers.
    """
    import db

    sid = int(session_id or 0)
    if sid <= 0 or db.is_in_readonly_uow():
        return 0

    backfilled = 0
    with _uow_ctx():
        factions = db.get_factions(sid) or []
        if not factions:
            return 0
        pools = _load_faction_binding_pools(sid)
        eff_scen = str(scen_key or (pools.get("session") or {}).get("scenario") or "").strip()
        by_name = pools["by_name"]
        by_id = pools["by_id"]
        wr_rows = pools["wr_rows"]
        contacts_rows = pools["contacts_rows"]
        agent_roster = pools["agent_roster"]
        folklore_roster = pools["folklore_roster"]
        school_roster = pools["school_roster"]
        agent_by_faction_role = pools["agent_by_faction_role"]
        agent_by_faction_rank = pools["agent_by_faction_rank"]

        for fac in factions:
            fid = str(fac.get("faction_id") or "")
            f_arch = infer_anomalous_faction_archetype(fac)
            is_anom_adult = _is_anomalous_adult_faction(fac, scen_key=eff_scen)
            is_spirit = is_spirit_court_faction(fac)
            roster = [dict(e) for e in (fac.get("leadership_roster") or [])]
            if not roster:
                continue

            claimed_ids: set[str] = {
                str(e.get("npc_id") or "").strip().lower()
                for e in roster
                if e.get("npc_id")
            }
            changed = False

            for entry in roster:
                if entry.get("is_player") or entry.get("is_vacant"):
                    continue
                cur_nid = str(entry.get("npc_id") or "").strip()
                cur_name = str(entry.get("name") or "").strip()
                entry_rank = int(entry.get("rank") or 0)
                entry_rk = _derive_role_key(entry.get("role_key") or entry.get("title") or "")

                if cur_nid:
                    # Enrich missing metadata from canonical agent_roster without overwriting npc_id
                    matched_existing = by_id.get(cur_nid.lower())
                    if matched_existing and matched_existing["source"] == "agent_roster":
                        ag_row = matched_existing["row"]
                        if "is_student_agent" not in entry:
                            entry["is_student_agent"] = bool(ag_row.get("is_student_agent"))
                            changed = True
                        if not entry.get("role_key") and ag_row.get("role"):
                            entry["role_key"] = _derive_role_key(ag_row["role"])
                            changed = True
                    continue

                matched_nid = ""
                matched_row: dict[str, Any] | None = None
                matched_source = ""

                # 1. Exact case-insensitive name match against existing pools
                if cur_name and cur_name.lower() in by_name:
                    hit = by_name[cur_name.lower()]
                    cand_nid = str(hit["npc_id"])
                    if cand_nid.lower() not in claimed_ids:
                        matched_nid = cand_nid
                        matched_row = hit["row"]
                        matched_source = hit["source"]

                # 2. Fallback role match within faction scope (handles legacy alias drift)
                if not matched_nid and entry_rk:
                    if is_anom_adult and f_arch:
                        ag_hit = agent_by_faction_role.get((f_arch, entry_rk))
                        if ag_hit and str(ag_hit.get("npc_id") or "").lower() not in claimed_ids:
                            matched_nid = str(ag_hit["npc_id"])
                            matched_row = ag_hit
                            matched_source = "agent_roster"
                        elif not matched_nid and entry_rank > 0:
                            for ag_cand in agent_by_faction_rank.get((f_arch, entry_rank), []):
                                c_nid = str(ag_cand.get("npc_id") or "")
                                if c_nid and c_nid.lower() not in claimed_ids:
                                    matched_nid = c_nid
                                    matched_row = ag_cand
                                    matched_source = "agent_roster"
                                    break
                    if not matched_nid:
                        for pool_rows, src_tag in ((wr_rows, "world_roster"), (contacts_rows, "contacts"), (school_roster, "school_directory")):
                            for prow in pool_rows:
                                p_nid = str(prow.get("npc_id") or "").strip()
                                if not p_nid or p_nid.lower() in claimed_ids:
                                    continue
                                p_bi = prow.get("basic_info") if isinstance(prow.get("basic_info"), dict) else {}
                                p_fac = str(p_bi.get("faction_id") or p_bi.get("club") or prow.get("club") or "").strip().lower()
                                if p_fac and p_fac not in (fid.lower(), str(fac.get("name") or "").lower(), f_arch):
                                    continue
                                p_rk = _derive_role_key(p_bi.get("role_key") or prow.get("role") or p_bi.get("role") or "")
                                if p_rk and p_rk == entry_rk:
                                    matched_nid = p_nid
                                    matched_row = prow
                                    matched_source = src_tag
                                    break
                            if matched_nid:
                                break

                if matched_nid:
                    entry["npc_id"] = matched_nid
                    claimed_ids.add(matched_nid.lower())
                    if matched_source == "agent_roster" and matched_row is not None:
                        entry["is_student_agent"] = bool(matched_row.get("is_student_agent"))
                        if not entry.get("role_key") and matched_row.get("role"):
                            entry["role_key"] = _derive_role_key(matched_row["role"])
                    elif not entry.get("role_key") and entry_rk:
                        entry["role_key"] = entry_rk
                    changed = True
                    backfilled += 1
                    continue

                # 3. Ruling 4: never synthesize throwaway npc_ids for closed Special Cast factions
                #    whose cast roster hasn't been seeded yet.
                if (is_anom_adult and not agent_roster) or (is_spirit and not folklore_roster):
                    continue

                if cur_name:
                    new_nid = _unique_slug_id(cur_name, claimed_ids)
                    entry["npc_id"] = new_nid
                    if not entry.get("role_key") and entry_rk:
                        entry["role_key"] = entry_rk
                    changed = True
                    backfilled += 1

            if changed:
                db.update_faction_leadership_roster(sid, fid, roster)

    return backfilled


def bind_starter_faction_officers_to_world_roster(session_id: int, scen_key: str) -> int:
    """Idempotently bind every non-vacant, non-player faction officer to `world_roster`.

    Skips closed Special Cast factions (Anomalous Adult Agencies, Spirit Courts, School Clubs)
    whose cast roster has not been seeded yet so calling once after Step 3
    (`ensure_session_spatial_graph_seeded`) and again after Step 5/7 binds real Special Cast
    `npc_id`s without minting throwaway procedural officers.
    """
    import db

    sid = int(session_id or 0)
    if sid <= 0 or db.is_in_readonly_uow():
        return 0

    eff_scen = str(scen_key or "fantasy")
    bound_count = 0
    with _uow_ctx():
        backfill_missing_faction_npc_ids(sid, scen_key=eff_scen)
        factions = db.get_factions(sid) or []
        if not factions:
            return 0
        pools = _load_faction_binding_pools(sid)
        wr_by_id = pools["wr_by_id"]
        by_id = pools["by_id"]
        by_name = pools["by_name"]
        agent_roster = pools["agent_roster"]
        folklore_roster = pools["folklore_roster"]
        school_roster = pools["school_roster"]

        is_anom_scen = scenario_data.is_anomalous_incursions_scenario(eff_scen)
        is_campus_scen = (
            scenario_data.is_school_scenario(eff_scen)
            or scenario_data.has_school_campus_mechanics(eff_scen)
        )
        for fac in factions:
            fid = str(fac.get("faction_id") or "")
            fname = str(fac.get("name") or "")
            is_anom_adult = is_anom_scen and _is_anomalous_adult_faction(fac, scen_key=eff_scen)
            is_spirit = is_spirit_court_faction(fac)
            is_club = is_campus_scen and (not is_anom_adult and not is_spirit) and is_school_club_faction(fac)

            if is_anom_adult and not agent_roster:
                continue
            if is_spirit and not folklore_roster and not any(
                (str(e.get("name") or "").strip().lower() in by_name)
                or (str(e.get("npc_id") or "").strip().lower() in by_id)
                for e in (fac.get("leadership_roster") or [])
                if isinstance(e, dict)
            ):
                continue
            if is_club and not school_roster:
                continue

            hq_node_id = _resolve_faction_hq_node_id(sid, fac)
            roster = [dict(e) for e in (fac.get("leadership_roster") or [])]
            roster_dirty = False
            claimed_ids: set[str] = {
                str(e.get("npc_id") or "").strip().lower() for e in roster if e.get("npc_id")
            }

            for entry in roster:
                if entry.get("is_player") or entry.get("is_vacant"):
                    continue
                e_name = str(entry.get("name") or "").strip()
                if not e_name:
                    continue
                e_nid = str(entry.get("npc_id") or "").strip()
                if not e_nid:
                    if is_anom_adult or is_spirit:
                        continue
                    e_nid = _unique_slug_id(e_name, claimed_ids)
                    entry["npc_id"] = e_nid
                    roster_dirty = True

                cast_hit = by_id.get(e_nid.lower()) or by_name.get(e_name.lower())
                cast_row = cast_hit["row"] if cast_hit else {}
                cast_source = cast_hit["source"] if cast_hit else ""
                existing_wr = wr_by_id.get(e_nid.lower())
                if existing_wr is None and cast_source == "world_roster":
                    existing_wr = cast_row

                is_student_ag = bool(entry.get("is_student_agent") or cast_row.get("is_student_agent"))
                role_label = str(cast_row.get("role") or entry.get("title") or "Faction Officer").strip()
                role_key = str(entry.get("role_key") or _derive_role_key(role_label))
                if role_key and not entry.get("role_key"):
                    entry["role_key"] = role_key
                    roster_dirty = True
                if cast_source == "agent_roster" and "is_student_agent" not in entry:
                    entry["is_student_agent"] = is_student_ag
                    roster_dirty = True

                workplace = str(
                    (existing_wr or {}).get("workplace_node_id")
                    or cast_row.get("workplace_node_id")
                    or cast_row.get("primary_node_id")
                    or hq_node_id
                    or ""
                ).strip()
                home_nid = str(
                    (existing_wr or {}).get("home_node_id")
                    or cast_row.get("home_node_id")
                    or cast_row.get("residence_node_id")
                    or ""
                ).strip()
                hangout_nid = str(
                    (existing_wr or {}).get("hangout_node_id")
                    or cast_row.get("hangout_node_id")
                    or cast_row.get("secondary_node_id")
                    or ""
                ).strip()

                grade_low = str(cast_row.get("grade") or "").strip().lower()
                shift_prof = "student" if (is_student_ag or grade_low in ("freshman", "sophomore", "junior", "senior", "student")) else "day"
                if existing_wr and existing_wr.get("shift_profile"):
                    shift_prof = str(existing_wr["shift_profile"])

                basic_info: dict[str, Any] = {
                    "faction_id": fid,
                    "faction_name": fname,
                    "faction_rank": int(entry.get("rank") or 1),
                    "faction_title": str(entry.get("title") or ""),
                    "hq_node_id": hq_node_id,
                    "role_key": role_key,
                    "is_student_agent": is_student_ag,
                }
                if cast_source == "agent_roster":
                    basic_info["is_special_agent"] = True
                    basic_info["anomalous_npc_tag"] = "special_agent"
                elif cast_source == "folklore_roster":
                    basic_info["is_folklore_villager"] = True
                    basic_info["anomalous_npc_tag"] = "folklore_villager"
                elif is_club and cast_row.get("club"):
                    basic_info["club"] = str(cast_row["club"])
                    basic_info["grade"] = str(cast_row.get("grade") or "")

                payload: dict[str, Any] = {
                    "npc_id": e_nid,
                    "name": e_name,
                    "gender": str(entry.get("gender") or cast_row.get("gender") or (existing_wr or {}).get("gender") or ""),
                    "race": str(entry.get("race") or cast_row.get("race") or (existing_wr or {}).get("race") or "human") or "human",
                    "role": role_label,
                    "origin": str((existing_wr or {}).get("origin") or "faction_officer"),
                    "shift_profile": shift_prof,
                    "workplace_node_id": workplace,
                    "home_node_id": home_nid,
                    "hangout_node_id": hangout_nid,
                    "basic_info": basic_info,
                }
                if isinstance(cast_row.get("appearance"), dict) and cast_row["appearance"]:
                    payload["appearance"] = cast_row["appearance"]

                upserted = db.upsert_world_roster_npc(sid, payload, turn_number=0)
                if upserted:
                    wr_by_id[e_nid.lower()] = upserted
                    bound_count += 1

            if roster_dirty:
                db.update_faction_leadership_roster(sid, fid, roster)

    return bound_count


ensure_session_factions_seeded = ensure_starter_factions

