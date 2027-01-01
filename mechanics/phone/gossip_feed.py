from __future__ import annotations
"""
In-universe social media gossip feed generation, clue logging, and rumor scouring for Hikayat.
"""
import json
import random
import re
import sqlite3
import time
from typing import Any, Mapping, Sequence
import db
import localization
from content import scenario_data
from llm_client import call_llm_json
_ORIG_CALL_LLM_JSON = call_llm_json


def _resolve_phone_llm_fn():
    import mechanics.phone as _phone_pkg
    if call_llm_json is not _ORIG_CALL_LLM_JSON:
        return call_llm_json
    return getattr(_phone_pkg, "call_llm_json", call_llm_json)
from mechanics.system import skill_check
from .branding import get_phone_branding

GOSSIP_FEED_SCHEMA = """{
  "posts": [
    {
      "author_name": "string, in-universe character or nickname",
      "author_handle": "string, e.g. @vulpine_queen or @cyber_runner",
      "content": "string, 1-2 sentence flavorful social media post",
      "tag": "string, short hashtag or category like #CampusLife, #StudyStruggles, or #NetAlert",
      "likes": 12,
      "time_ago": "string, e.g. 5m ago"
    }
  ]
}"""


_SCAR_PEERPULSE_META: dict[str, tuple[str, str, str]] = {
    "hs_scar_early_curfew": ("Campus Watch", "@campus_watch", "peerpulse_scar_early_curfew"),
    "hs_scar_condemned_wing": ("Hallway Whispers", "@hallway_pulse", "peerpulse_scar_condemned_wing"),
    "hs_scar_club_lockout": ("Club Bulletin", "@club_desk", "peerpulse_scar_club_lockout"),
    "hs_scar_conduct_crackdown": ("Student Pulse", "@pulse_daily", "peerpulse_scar_conduct_crackdown"),
}


def build_academic_peerpulse_events(
    player_rank: int | None = None,
    prev_rank: int | None = None,
    total_students: int = 17,
    snow_closure_active: bool = False,
    active_scars: Sequence[Any] | None = None,
    report_card_term: int | None = None,
    report_card_grade: str | None = None,
    player_name: str | None = None,
    school_year_number: int = 1,
    current_term: int = 1,
    current_day: int = 1,
    session_id: int = 0,
    language: str = "en",
) -> list[dict[str, Any]]:
    """Build deterministic PeerPulse social buzz posts for academic ranks, report cards, snow closures, and scars."""
    posts: list[dict[str, Any]] = []
    lang = str(language or "en").strip().lower().split("-")[0][:2] or "en"
    who = str(player_name or "someone in homeroom").strip() or "someone in homeroom"
    total = max(0, int(total_students or 0))
    rank_val = int(player_rank) if player_rank is not None else None
    prev_val = int(prev_rank) if prev_rank is not None else None

    if rank_val == 1 and (prev_val is None or prev_val != 1):
        posts.append(
            {
                "id": f"acad_rank_one_{session_id}_{school_year_number}_{current_term}_{current_day}",
                "author_name": "Homeroom Buzz",
                "author_handle": "@homeroom_buzz",
                "content": localization.get_academic_string("peerpulse_rank_one", language=lang, who=who),
                "tag": "rank_one",
                "clue_hook": "",
                "likes": 64,
                "time_ago": "Just now",
                "is_lead": False,
            }
        )
    elif (
        rank_val is not None
        and total >= 3
        and rank_val > (total - 3)
        and (prev_val is None or prev_val <= 0 or prev_val <= (total - 3))
    ):
        posts.append(
            {
                "id": f"acad_bottom_three_{session_id}_{school_year_number}_{current_term}_{current_day}",
                "author_name": "Campus Rumor Mill",
                "author_handle": "@campus_anon",
                "content": localization.get_academic_string("peerpulse_bottom_three", language=lang, who=who),
                "tag": "bottom_three",
                "clue_hook": "",
                "likes": 27,
                "time_ago": "Just now",
                "is_lead": False,
            }
        )

    if report_card_term is not None and int(report_card_term) > 0:
        term_num = int(report_card_term)
        grade_note = f" ({str(report_card_grade).strip()})" if str(report_card_grade or "").strip() else ""
        posts.append(
            {
                "id": f"acad_report_card_{session_id}_{school_year_number}_{term_num}",
                "author_name": "Student Council Notice",
                "author_handle": "@stuco_bulletin",
                "content": localization.get_academic_string(
                    "peerpulse_report_card",
                    language=lang,
                    term=term_num,
                    grade_note=grade_note,
                ),
                "tag": "report_card",
                "clue_hook": "",
                "likes": 48,
                "time_ago": "Just now",
                "is_lead": False,
            }
        )

    if snow_closure_active:
        posts.append(
            {
                "id": f"acad_snow_closure_{session_id}_{school_year_number}_{current_term}_{current_day}",
                "author_name": "Transit & School Desk",
                "author_handle": "@snow_alert",
                "content": localization.get_academic_string("peerpulse_snow_closure", language=lang),
                "tag": "snow_closure",
                "clue_hook": "",
                "likes": 79,
                "time_ago": "Just now",
                "is_lead": False,
            }
        )

    seen_scars: set[str] = set()
    for raw_scar in active_scars or ():
        if isinstance(raw_scar, Mapping):
            scar_key = str(raw_scar.get("scar_key") or raw_scar.get("event_key") or "").strip().lower()
            scar_title = str(raw_scar.get("title") or "").strip()
        else:
            scar_key = str(raw_scar or "").strip().lower()
            scar_title = ""
        if not scar_key or scar_key in seen_scars:
            continue
        seen_scars.add(scar_key)
        copy_spec = _SCAR_PEERPULSE_META.get(scar_key)
        if copy_spec is not None:
            author_name, author_handle, str_key = copy_spec
            content = localization.get_academic_string(str_key, language=lang)
        else:
            author_name = "Campus Watch"
            author_handle = "@campus_watch"
            if scar_title and "hs_scar_" not in scar_title.lower():
                content = f"Campus is still reeling from the {scar_title} fallout—everyone in the corridors is talking about what comes next."
            else:
                content = "Campus is still reeling from the latest semester incident—hallway chatter hasn't slowed down all day."
        posts.append(
            {
                "id": f"acad_scar_{session_id}_{scar_key}",
                "author_name": author_name,
                "author_handle": author_handle,
                "content": content,
                "tag": "arc_scar",
                "clue_hook": "",
                "likes": 53,
                "time_ago": "Just now",
                "is_lead": False,
            }
        )

    return posts


def _parse_json_mapping(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
    return {}


def _is_snow_closure_active(session_id: int, session: Mapping[str, Any]) -> bool:
    cal_hud = session.get("calendar") if isinstance(session.get("calendar"), Mapping) else {}
    for fest in (cal_hud.get("active_festivals") or ()):
        if not isinstance(fest, Mapping):
            continue
        fid = str(fest.get("id") or "").strip().lower()
        slot_id = str(fest.get("slot_id") or "").strip().lower()
        if fid == "hs_winter_snow_closure" or slot_id == "hs_snow_closure":
            return True
    try:
        from mechanics.world.calendar.calendar_engine import resolve_calendar_date
        from mechanics.world.calendar.festival_engine import resolve_festivals_for_date

        cal_state = _parse_json_mapping(
            session.get("calendar_state")
            if session.get("calendar_state") is not None
            else session.get("calendar_state_json")
        )
        if not isinstance(cal_state.get("anchor"), Mapping):
            cal_state["anchor"] = {"anchor_day": 1, "year": 1, "season_index": 2, "day_of_season": 1}
        curr_day = max(1, int(session.get("current_day") or 1))
        slen = int(session.get("season_length") or cal_state.get("season_length") or 21)
        cal_date = resolve_calendar_date(curr_day, season_length=slen, calendar_state=cal_state)
        if str(cal_date.get("season") or "").lower() == "winter":
            bundle = resolve_festivals_for_date(cal_date, str(session.get("scenario") or "high_school_drama"))
            for ev in (bundle.get("all_events") or ()):
                if isinstance(ev, Mapping) and str(ev.get("id") or "").lower() == "hs_winter_snow_closure":
                    return True
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    return False


def _load_academic_peerpulse_events(session_id: int, session: Mapping[str, Any]) -> list[dict[str, Any]]:
    if not session_id:
        return []
    with db.ReadUnitOfWork():
        acad_state = db.get_academic_state(int(session_id))
        if acad_state is None or int(acad_state.get("is_active", 0) or 0) == 0:
            return []
        ranks = db.list_academic_ranks(int(session_id))
        player_row = next((r for r in ranks if int(r.get("is_player") or 0) == 1), None)
        player_rank = int(player_row["current_rank"]) if (player_row and player_row.get("current_rank")) else None
        prev_rank = int(player_row["prev_rank"]) if (player_row and player_row.get("prev_rank")) else None
        player_name = str((player_row or {}).get("display_name") or "").strip() or None
        actor_key = str((player_row or {}).get("actor_key") or "").strip()
        stu = db.get_academic_student(int(session_id), actor_key) if actor_key else None

        current_term = int(acad_state.get("current_term") or 1)
        school_year_number = int(acad_state.get("school_year_number") or 1)
        current_day = int(session.get("current_day") or acad_state.get("today_day") or 1)

        report_card_term: int | None = None
        report_card_grade: str | None = None
        term_scores = _parse_json_mapping((stu or {}).get("term_scores_json"))
        candidate_terms = (current_term, current_term - 1) if current_term > 1 else (current_term,)
        for candidate_term in candidate_terms:
            term_bucket = term_scores.get(str(candidate_term))
            if isinstance(term_bucket, Mapping) and (
                term_bucket.get("exam_score") is not None or term_bucket.get("exam_pct") is not None
            ):
                report_card_term = candidate_term
                report_card_grade = str(term_bucket.get("grade_letter") or "").strip() or None
                break

        try:
            macro_events = db.get_world_events(int(session_id), entity_type="macro_event") or []
        except sqlite3.OperationalError:
            macro_events = []
        active_scars: list[dict[str, Any]] = []
        for ev in macro_events:
            if not isinstance(ev, Mapping) or str(ev.get("status") or "active").strip().lower() != "active":
                continue
            meta = _parse_json_mapping(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
            mods = _parse_json_mapping(ev.get("modifiers") if ev.get("modifiers") is not None else ev.get("modifiers_json"))
            for cand in (
                ev.get("event_key"),
                ev.get("template_key"),
                meta.get("scar_key"),
                meta.get("scar_type"),
                mods.get("scar_key"),
                mods.get("scar_type"),
            ):
                cand_str = str(cand or "").strip()
                if cand_str.lower().startswith("hs_scar_"):
                    active_scars.append({"scar_key": cand_str, "title": str(ev.get("title") or "")})
                    break

        snow_active = _is_snow_closure_active(int(session_id), session)
        sess_lang = str(session.get("narration_language") or session.get("language") or "en")
        return build_academic_peerpulse_events(
            player_rank=player_rank,
            prev_rank=prev_rank,
            total_students=len(ranks),
            snow_closure_active=snow_active,
            active_scars=active_scars,
            report_card_term=report_card_term,
            report_card_grade=report_card_grade,
            player_name=player_name,
            school_year_number=school_year_number,
            current_term=current_term,
            current_day=current_day,
            session_id=int(session_id),
            language=sess_lang,
        )


def _merge_academic_peerpulse_posts(
    acad_posts: Sequence[Mapping[str, Any]],
    existing_posts: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    seen = {
        (str(p.get("tag") or "").strip(), str(p.get("content") or "").strip())
        for p in existing_posts
        if isinstance(p, Mapping)
    }
    fresh: list[dict[str, Any]] = []
    for ap in acad_posts:
        if not isinstance(ap, Mapping):
            continue
        sig = (str(ap.get("tag") or "").strip(), str(ap.get("content") or "").strip())
        if sig not in seen:
            seen.add(sig)
            fresh.append(dict(ap))
    return fresh


async def generate_gossip_feed_posts(session: dict, force_refresh: bool = False) -> list[dict]:
    """Retrieves cached social feed posts or generates 4 fresh posts via fast LLM call."""
    session_id = session["id"]
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    player_profile = resolve_player_age_profile(session)
    is_student = bool(player_profile.get("is_student"))
    acad_posts: list[dict[str, Any]] = []
    if is_student and session_id:
        acad_posts = await db.adb(_load_academic_peerpulse_events, int(session_id), dict(session))

    if not force_refresh:
        existing = await db.adb(db.get_gossip_feed, session_id, limit=6)
        if not is_student and existing:
            existing = [p for p in existing if not is_stale_campus_gossip_post(p)]
        if existing and len(existing) >= 3:
            if acad_posts:
                recent_all = await db.adb(db.get_gossip_feed, session_id, limit=25)
                new_acad = _merge_academic_peerpulse_posts(acad_posts, recent_all or existing)
                if new_acad:
                    await db.adb(db.save_gossip_feed, session_id, new_acad)
                    return new_acad + list(existing)
            return existing

    scen_key = session.get("scenario", "fantasy")
    branding = get_phone_branding(scen_key, session=session, is_student=is_student)
    from mechanics.world.locations import get_zone_location_name
    current_loc = get_zone_location_name(session.get("current_location", "Local Area"))
    sq = await db.adb(db.get_active_story_quest, session_id)
    sq_title = sq.get("title", "Ongoing Mystery") if sq else "Daily Happenings"
    sq_obj = sq.get("objective", "") if sq else ""

    school_hints = ""
    if is_student:
        from mechanics.characters.rosters.school_roster import ensure_school_directory_exists
        roster = await db.adb(ensure_school_directory_exists, session)
        if roster:
            seniors = [c for c in roster if c.get("grade") == "Senior"]
            juniors = [c for c in roster if c.get("grade") == "Junior"]
            under = [c for c in roster if c.get("grade") in ("Sophomore", "Freshman")]
            faculty = [c for c in roster if c.get("grade") == "Faculty"]
            town_youth = [c for c in roster if c.get("grade") in ("Youth Peer", "Citizen")]

            sample = []
            if seniors: sample.append(seniors[(session_id + 1) % len(seniors)])
            if juniors: sample.append(juniors[(session_id + 2) % len(juniors)])
            if under: sample.append(under[(session_id + 3) % len(under)])
            if faculty: sample.append(faculty[(session_id + 4) % len(faculty)])
            if town_youth: sample.append(town_youth[(session_id + 5) % len(town_youth)])

            chars_info = [
                f"- {c['name']} [{c.get('grade')}] ({c.get('role')} | Club: {c.get('club')}) — Located: {c.get('primary_facility')}"
                for c in sample
            ]
            school_hints = (
                "\nCAMPUS RESIDENTS & STUDENT DIRECTORY CONTEXT:\n"
                "Ground these timeline posts around actual campus residents, student council politics, club activities, sibling banter, or teacher quirks:\n"
                + "\n".join(chars_info) + "\n"
                "- Characters may post under recognizable handles, share jokes, complain about homework, or discuss club events.\n"
            )
    else:
        school_hints = (
            "\nADULT CITY & FIELD DISPATCH CONTEXT:\n"
            "- Protagonist is an adult field operative/resident — keep timeline chatter centered on city districts, transit disruptions, guild/agency bulletins, local businesses, and metro rumors.\n"
            "- Do NOT mention high school homework, cafeteria food, freshman pranks, or teen club gossip.\n"
        )

    guideline_scope = (
        "slice-of-life updates, banter, club photos/announcements, jokes, sub-tweets, peer opinions"
        if is_student
        else "district chatter, municipal alerts, transit updates, local shop buzz, street rumors, network opinions"
    )
    system_prompt = (
        f"Generate 4 short, realistic social media posts / timeline updates for a {scen_key} roleplay story.\n"
        f"Platform: {branding['feed_app_name']}.\n"
        f"Current Location: {current_loc}. Active Chapter Stakes: {sq_title} — {sq_obj[:150]}.\n"
        f"{school_hints}"
        f"Guidelines:\n"
        f"- Posts should feel like a real social media timeline ({guideline_scope}).\n"
        f"- Set `likes` to an integer between 3 and 85.\n"
        f"Respond with ONLY a single valid JSON object matching the schema exactly, no prose or code fences."
    )
    try:
        from llm_client import is_nsfw_configured
        snap_we = session.get("_world_events_snapshot") or await db.adb(db.get_world_events_snapshot, session_id)
        allow_nsfw = scenario_data.uses_nsfw_model(scen_key) and is_nsfw_configured()

        from mechanics.world.events.formatting import extract_minor_events, resolve_event_description

        pulse_lines = []
        for _ev in (snap_we.get("active_macro_events") or [])[:2]:
            pulse_lines.append(f"- WORLD EVENT: {_ev.get('title')} — {resolve_event_description(_ev, allow_nsfw)}")
        for _rm in (snap_we.get("discovered_rumors") or [])[:2]:
            pulse_lines.append(f"- TRENDING RUMOR: {_rm.get('title')} — {resolve_event_description(_rm, allow_nsfw)}")
        minors = extract_minor_events(snap_we)
        for _mn in (minors or [])[:2]:
            pulse_lines.append(f"- LOCAL CHATTER: {_mn.get('title')} — {resolve_event_description(_mn, allow_nsfw)}")
        if pulse_lines:
            system_prompt += "\nACTIVE WORLD PULSE (Reference at least one naturally in timeline chatter):\n" + "\n".join(pulse_lines) + "\n"
    except Exception:
        pass
    try:
        from mechanics.characters.rosters.origin_mode import is_child_player_profile
        from mechanics.system.calendar_context import resolve_session_festival_context

        def _resolve_gossip_fest_ctx() -> dict:
            with db.ReadUnitOfWork():
                strip_nsfw = bool(session.get("_has_child_romance_block") or is_child_player_profile(session))
                if not strip_nsfw and "_has_child_romance_block" not in session and session_id:
                    for _pc in (db.get_session_characters(int(session_id)) or []):
                        if isinstance(_pc, dict) and is_child_player_profile(session, _pc):
                            strip_nsfw = True
                            break
                return resolve_session_festival_context(
                    session_id,
                    session,
                    strip_nsfw=strip_nsfw,
                    include_birthdays=False,
                )

        fest_ctx = await db.adb(_resolve_gossip_fest_ctx)
        if not fest_ctx.get("is_temporal_stasis"):
            fest_lines = []
            for _fev in ((fest_ctx.get("festival_bundle") or {}).get("all_events") or ()):
                if not isinstance(_fev, dict) or _fev.get("is_masked_omen"):
                    continue
                if _fev.get("kind") != "landmark":
                    continue
                _ftitle = str(_fev.get("title") or "").strip()
                _fsum = str(_fev.get("short_summary") or "").strip()
                if _ftitle:
                    fest_lines.append(f"- {_ftitle}: {_fsum}" if _fsum else f"- {_ftitle}")
            if fest_lines:
                system_prompt += (
                    "\nACTIVE FESTIVALS & SEASONAL BUZZ (Reflect today's public festival atmosphere if appropriate; never mention secret occult events):\n"
                    + "\n".join(fest_lines[:3])
                    + "\n"
                )
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    try:
        from mechanics.characters.rosters.population_seeder import is_population_seeding_supported
        if is_population_seeding_supported(scen_key):
            wr_locals = [
                r for r in (await db.adb(db.get_world_roster, session_id, include_legacy_rosters=False) or [])
                if str(r.get("staff_status") or "active").lower() == "active"
                and str(r.get("origin") or "").lower() in ("roaming_citizen", "district_merchant", "roaming_merchant", "civic_staff", "campus_seed")
                and r.get("name")
            ]
            if wr_locals:
                picked = [wr_locals[(session_id + idx * 13) % len(wr_locals)] for idx in range(min(4, len(wr_locals)))]
                wr_lines = [f"- {w['name']} ({w.get('role') or 'Local resident'})" for w in picked]
                system_prompt += (
                    "\nLOCAL DISTRICT RESIDENTS & MERCHANTS (Reference naturally in ambient posts; do NOT promote to contacts):\n"
                    + "\n".join(wr_lines) + "\n"
                )
    except Exception:
        pass
    from game_engine.prompts.prompt_layout import build_side_channel_language_directive
    try:
        from mechanics.social.factions.hierarchy import build_gossip_hierarchy_directive
        _gf_cached_factions = session.get("_cached_factions")

        def _gf_read_bundle() -> tuple:
            with db.ReadUnitOfWork():
                facs = _gf_cached_factions if _gf_cached_factions else (db.get_factions(session_id) or [])
                lore = (db.get_lorebook(session_id) or {}).get("person") or []
                cons = db.get_contacts(session_id) or []
            return list(facs or []), list(lore), list(cons)

        if session_id:
            _gf_factions, _gf_lore, _gf_contacts = await db.adb(_gf_read_bundle)
        else:
            _gf_factions, _gf_lore, _gf_contacts = list(_gf_cached_factions or []), [], []
        _gf_npcs_by_low: dict[str, dict] = {}
        for _g_src in (_gf_lore + _gf_contacts + list(session.get("current_npcs") or [])):
            if isinstance(_g_src, dict) and _g_src.get("name"):
                _gk = str(_g_src["name"]).strip().lower()
                _merged_g = dict(_gf_npcs_by_low.get(_gk) or {})
                _merged_g.update(_g_src)
                _gf_npcs_by_low[_gk] = _merged_g
        _gf_dir = build_gossip_hierarchy_directive(
            list(_gf_npcs_by_low.values()),
            factions=_gf_factions,
            scenario=scen_key,
            language=str(session.get("narration_language") or session.get("language") or "en"),
        )
        if _gf_dir:
            system_prompt += f"\n{_gf_dir}\n"
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        pass
    feed_lang_dir = build_side_channel_language_directive(
        session,
        text_fields=("posts[].content", "posts[].tag", "posts[].time_ago"),
        preserve_fields=("posts[].author_name", "posts[].author_handle"),
        style="sms",
    )
    if feed_lang_dir:
        system_prompt += f"\n{feed_lang_dir}\n"
    user_prompt = f"Active Scenario: {scen_key}\nGenerate 4 fresh timeline posts for {branding['feed_app_name']}:\n{GOSSIP_FEED_SCHEMA}"

    result = await _resolve_phone_llm_fn()(system_prompt, user_prompt, temperature=0.8, is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True)
    posts = result.get("posts", [])
    if not posts:
        if is_student:
            posts = [
                {
                    "author_name": "Campus Watch",
                    "author_handle": "@campus_anon",
                    "content": f"Heard strange whispers near {current_loc} earlier today... anyone else notice?",
                    "tag": "#Rumors",
                    "likes": 24,
                    "clue_hook": "",
                    "time_ago": "10m ago"
                },
                {
                    "author_name": "Student Pulse",
                    "author_handle": "@pulse_daily",
                    "content": "Cafeteria is serving matcha parfaits today! Long lines already forming.",
                    "tag": "#CampusLife",
                    "likes": 42,
                    "clue_hook": "",
                    "time_ago": "25m ago"
                }
            ]
        else:
            _fb_arch = "clear"
            try:
                from mechanics.world.calendar import normalize_season_length, resolve_current_weather

                _fb_w = resolve_current_weather(
                    int(session_id or 0),
                    int(session.get("current_day") or 1),
                    int(480 if session.get("current_minute") is None else session.get("current_minute")),
                    season_length=normalize_season_length(session.get("season_length")),
                    calendar_state=session.get("calendar_state") or session.get("calendar_state_json"),
                    scenario_key=scen_key,
                )
                _fb_arch = str(((_fb_w.get("active") if isinstance(_fb_w.get("active"), dict) else {}) or {}).get("archetype") or "clear").lower()
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                _fb_arch = "clear"

            _weather_posts = {
                "light_rain": "Light drizzle rolled across the avenue; commuters are crowding under cafe awnings.",
                "heavy_rain": "Heavy downpours cleared out downtown stalls early; delivery couriers are backed up.",
                "thunderstorm": "Thunderstorms rattled the grid near the plazas; most open-air stalls closed early.",
                "fog": "Thick evening fog rolled off the riverfront, slowing crosstown shuttles to a crawl.",
                "light_snow": "Flurries dusted the sidewalks downtown; corner bakeries are packed for hot drinks.",
                "heavy_snow": "Heavy snowfall piled up along the curb; transit teams are out salting the main avenues.",
                "blizzard": "Whiteout winds forced open-air vendors indoors; stay warm if you're heading out.",
                "heatwave": "Blistering heat has everyone ducking into air-conditioned arcades and shaded alleys.",
            }
            _ambient_msg = _weather_posts.get(
                _fb_arch,
                "Clear skies over the district tonight; street stalls and late-shift couriers are moving smoothly.",
            )
            posts = [
                {
                    "author_name": "Metro Traffic Desk",
                    "author_handle": "@metro_watch",
                    "content": f"Heavy foot traffic and unusual delays reported near {current_loc} this shift.",
                    "tag": "#MetroWatch",
                    "likes": 24,
                    "clue_hook": "",
                    "time_ago": "10m ago"
                },
                {
                    "author_name": "District Pulse",
                    "author_handle": "@city_pulse",
                    "content": _ambient_msg,
                    "tag": "#CityChatter",
                    "likes": 36,
                    "clue_hook": "",
                    "time_ago": "25m ago"
                }
            ]

    if acad_posts:
        recent_all = await db.adb(db.get_gossip_feed, session_id, limit=25)
        new_acad = _merge_academic_peerpulse_posts(
            acad_posts,
            list(recent_all or []) + list(posts),
        )
        if new_acad:
            posts = new_acad + list(posts)

    await db.adb(db.save_gossip_feed, session_id, posts)
    return posts


_CAMPUS_SPAM_HANDLES = frozenset({
    "@campus_anon",
    "@pulse_daily",
    "@drama_radar",
    "@late_night_chatter",
    "@study_struggles",
})
_CAMPUS_SPAM_AUTHORS = frozenset({
    "campus watch",
    "student pulse",
    "campus lurker",
    "anon student",
})
_CAMPUS_SPAM_TAGS = frozenset({
    "#campuschat",
    "#campuslife",
})
_CAMPUS_SPAM_CONTENT = (
    "matcha parfaits",
    "cafeteria",
    "freshman prank",
    "drama club",
)


def is_stale_campus_gossip_post(post: dict | None) -> bool:
    """Return True if a feed post is a canned student/campus template post unsuitable for adult feeds."""
    if not isinstance(post, dict):
        return False
    handle = str(post.get("author_handle") or "").strip().lower()
    author = str(post.get("author_name") or "").strip().lower()
    tag = str(post.get("tag") or "").strip().lower()
    content = str(post.get("content") or "").strip().lower()
    if handle in _CAMPUS_SPAM_HANDLES or author in _CAMPUS_SPAM_AUTHORS or tag in _CAMPUS_SPAM_TAGS:
        return True
    return any(tok in content for tok in _CAMPUS_SPAM_CONTENT)


def cleanup_stale_campus_gossip_for_adult(session_id: int, session: dict | None = None) -> int:
    """Remove canned campus/student gossip posts from `phone_gossip_feed` when PC is an adult."""
    if not session_id:
        return 0
    sess = session if isinstance(session, dict) else (db.get_session(int(session_id)) or {})
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    if resolve_player_age_profile(sess).get("is_student"):
        return 0
    existing = db.get_gossip_feed(int(session_id), limit=50) or []
    stale_ids = [
        int(p["id"])
        for p in existing
        if is_stale_campus_gossip_post(p) and isinstance(p.get("id"), int)
    ]
    if stale_ids:
        return db.delete_phone_gossip_posts_by_ids(int(session_id), stale_ids)
    return 0


def log_gossip_clue_to_quest(session_id: int, clue_text: str) -> bool:
    """Saves a discovered social feed clue into the active Story Quest's current_clues and session_clues table."""
    if not clue_text:
        return False
    active_sq = db.get_active_story_quest(session_id)
    cur_ch = db.get_session_chapter(session_id) or 1

    session = db.get_session(session_id)
    scen_key = session.get("scenario", "high_school_drama") if session else "high_school_drama"
    branding = get_phone_branding(scen_key, session=session)
    from mechanics.narrative.quests.clues import categorize_clue
    db.add_session_clue(
        session_id=session_id,
        title=clue_text.strip()[:60],
        lead_text=clue_text.strip(),
        category=categorize_clue(clue_text),
        source_location=f"{branding.get('feed_app_name', 'Social Feed')}",
        chapter=cur_ch,
        quest_id=active_sq["quest_id"] if active_sq else ""
    )

    if not active_sq:
        return True

    existing_clues = active_sq.get("current_clues") or ""
    clue_bullet = f"• {clue_text.strip()}"
    if clue_bullet in existing_clues:
        return True  # Already logged

    combined = f"{existing_clues}\n{clue_bullet}".strip()
    db.upsert_quest(
        session_id=session_id,
        quest_id=active_sq["quest_id"],
        quest_type=active_sq.get("quest_type", "Story Quest"),
        title=active_sq["title"],
        objective=active_sq["objective"],
        progress=active_sq.get("progress", ""),
        current_clues=combined,
        status="Active",
        reward_xp=active_sq.get("reward_xp", 100),
        reward_gold=active_sq.get("reward_gold", 25),
        reward_stat_points=active_sq.get("reward_stat_points", 0),
        reward_item=active_sq.get("reward_item", ""),
        is_story_quest=1,
        quest_notes=active_sq.get("quest_notes")
    )
    return True


def get_social_state_summary(session_id: int, session: dict = None) -> dict:
    """Returns rumor charges, turn count, and active friend request cooldowns."""
    if not session:
        session = db.get_session(session_id) or {}
    turn_count = len(session.get("history", []))
    state = db.get_phone_social_state(session_id) or {}

    last_turn = state.get("rumor_last_turn", 0)
    charges = state.get("rumor_charges")

    # Reset charges to 3 if 5 turns have elapsed or never initialized
    if charges is None or (turn_count - last_turn >= 5):
        charges = 3
        state["rumor_charges"] = 3
        state["rumor_last_turn"] = turn_count
        db.update_phone_social_state(session_id, state)

    return {
        "charges": int(charges),
        "turn_count": turn_count,
        "state": state
    }


async def scour_feed_for_rumor(session: dict, user_id: int) -> dict:
    """
    Executes a difficult investigation check on the social feed for real chapter rumors.
    Consumes 1 charge (max 3, resets every 5 turns).
    """
    session_id = session["id"]

    def _load_and_consume_rumor_charge():
        with db.UnitOfWork():
            c_row = db.get_character(user_id, session_id=session_id) or db.get_character(user_id)
            sm = get_social_state_summary(session_id, session)
            if sm["charges"] <= 0:
                return c_row, sm, False
            sm["charges"] -= 1
            sm["state"]["rumor_charges"] = sm["charges"]
            sm["state"]["rumor_last_turn"] = sm["turn_count"]
            db.update_phone_social_state(session_id, sm["state"])
            return c_row, sm, True

    char, summary, _consumed = await db.adb(_load_and_consume_rumor_charge)
    charges = summary["charges"]
    turn_count = summary["turn_count"]
    state = summary["state"]

    if not _consumed:
        return {
            "success": False,
            "error": "exhausted",
            "charges_left": 0,
            "message": "📵 **No new feeds or trending whispers available right now.**\nCheck back in a few turns once new discussions trend!"
        }

    from mechanics.attributes import evaluate_attribute_passives
    from mechanics.combat.attributes import compute_effective_special_modifiers

    _gf_eq_map = await db.adb(db.get_equipment, user_id, char=char, session_id=session_id) if char else {}
    _gf_eq_items = [dict(v) for v in (_gf_eq_map or {}).values() if isinstance(v, dict)]
    _gf_spec = compute_effective_special_modifiers(char or {}, _gf_eq_items)
    _gf_eff = _gf_spec.get("effective") or {}
    _gf_base = (char or {}).get("_base_stats") if isinstance((char or {}).get("_base_stats"), dict) else (_gf_spec.get("base") or {})
    _gf_passives = evaluate_attribute_passives(_gf_eff, _gf_base, actor_role="player", is_non_combat=True)
    _gf_edges = _gf_passives.get("check_edges") or {}
    _gf_nc = _gf_passives.get("non_combat_mods") or {}
    per_val = max(1, int(_gf_eff.get("PER", (char or {}).get("per_", 1)) or 1))
    int_val = max(1, int(_gf_eff.get("INT", (char or {}).get("int_", 1)) or 1))
    if per_val >= int_val:
        stat_name = "PER"
        stat_val = per_val + max(int(_gf_edges.get("PER", 0) or 0), int(_gf_edges.get("detail", 0) or 0))
    else:
        stat_name = "INT"
        stat_val = int_val + max(int(_gf_edges.get("clue", 0) or 0), int(_gf_edges.get("research", 0) or 0))

    dc = 7  # Recalibrated DC on 1-10 scale to simulate unreliability/noise of internet forum digging
    luk_val = max(1, int(_gf_eff.get("LUK", (char or {}).get("luk", 1)) or 1))
    check_res = skill_check.resolve_check(
        stat_val,
        dc,
        luck=luk_val,
        zero_crit_fail_at_50=bool(_gf_nc.get("zero_crit_fail_at_50_pct_odds")),
        crit_fail_soften_chance=float(_gf_nc.get("non_combat_crit_fail_soften", 0.0) or 0.0),
    )
    check = {
        "stat": stat_name,
        "chance": check_res.chance,
        "tier": check_res.tier,
        "tier_label": check_res.tier_label,
        "succeeded": check_res.succeeded
    }

    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile
    is_student = bool(resolve_player_age_profile(session, char).get("is_student"))
    scen_key = session.get("scenario", "fantasy")
    sq = await db.adb(db.get_active_story_quest, session_id)
    sq_title = sq.get("title", "Active Mystery") if sq else "Daily Happenings"
    sq_obj = sq.get("objective", "") if sq else ""
    loc = session.get("current_location", "the local area")

    if check["succeeded"]:
        source_examples = (
            "anonymous student post, leaked audio file, overheard locker room chat"
            if is_student
            else "verified street tip, transit dispatch leak, municipal bulletin thread"
        )
        system_prompt = (
            f"Generate 1 high-value, juicy investigation rumor or breakthrough lead for a {scen_key} mystery.\n"
            f"Stakes: {sq_title} — {sq_obj[:150]}.\n"
            f"Location: {loc}.\n"
            f"Output a JSON object with: {{\"clue\": \"string (1-2 sentences of valuable clue)\", \"source\": \"string (e.g. {source_examples})\"}}"
        )
        from game_engine.prompts.prompt_layout import build_side_channel_language_directive
        rumor_lang_dir = build_side_channel_language_directive(session, text_fields=("clue", "source"), style="narrative")
        if rumor_lang_dir:
            system_prompt += f"\n{rumor_lang_dir}"
        res = await _resolve_phone_llm_fn()(system_prompt, "Generate verified rumor lead:", temperature=0.7, is_nsfw=scenario_data.uses_nsfw_model(scen_key), use_utility=True)
        clue_text = res.get("clue") or f"Unusual after-hours movement reported near {loc} connected to {sq_title}."
        source = res.get("source") or "Encrypted Forum Thread"
        discovered_rm = None
        world_pulse_payload = None
        try:
            from mechanics.world.events.engine import (
                build_client_world_pulse_payload,
                discover_hidden_rumor_from_feed,
            )
            discovered_rm = await db.adb(discover_hidden_rumor_from_feed, session_id, "phone_gossip_feed")
            if discovered_rm:
                clue_text = f"[{discovered_rm['title']}] {discovered_rm['description']}"
                world_pulse_payload = await db.adb(build_client_world_pulse_payload, session_id)
        except Exception:
            discovered_rm = None

        insider_handle = "@campus_insider" if is_student else "@field_insider"
        lead_post = {
            "id": f"lead_{int(time.time())}_{random.randint(100, 999)}",
            "author_name": source,
            "author_handle": "@whisper_wire" if "audio" in source.lower() or "thread" in source.lower() else insider_handle,
            "content": clue_text,
            "tag": "#VerifiedLead",
            "clue_hook": clue_text,
            "likes": random.randint(28, 88),
            "time_ago": "Just now",
            "is_lead": True
        }

        def _persist_rumor_lead():
            with db.UnitOfWork() as uow_conn:
                log_gossip_clue_to_quest(session_id, clue_text)
                current_feed = db.get_gossip_feed(session_id, limit=20) or []
                already_has = any(str(p.get("content") or "") == clue_text for p in current_feed)
                if not already_has:
                    db.save_gossip_feed(session_id, [lead_post])
                upd_feed = db.get_gossip_feed(session_id, limit=20) or [lead_post]
                sig_hits = []
                rm_map = discovered_rm if isinstance(discovered_rm, Mapping) else {}
                rumor_node_id = str(rm_map.get("node_id") or rm_map.get("location_node_id") or "").strip()
                rumor_npc_id = str(rm_map.get("npc_id") or rm_map.get("linked_npc") or "").strip()
                try:
                    from mechanics.narrative.quests.situation_evaluator import apply_situation_external_signal

                    sig_hits = apply_situation_external_signal(
                        session_id,
                        signal_kind="peerpulse_rumor",
                        npc_id=rumor_npc_id,
                        node_id=rumor_node_id,
                        text=clue_text,
                        conn=uow_conn,
                    )
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    sig_hits = []

                sightings: list[dict[str, str]] = []
                try:
                    from mechanics.enemies.catalog import (
                        list_species_for_genre,
                        resolve_enemy_genre_family,
                    )
                    clue_low = str(clue_text or "").lower()
                    genre_fam = resolve_enemy_genre_family(str(session.get("scenario") or "fantasy"))
                    for sp in list_species_for_genre(str(session.get("scenario") or "fantasy")):
                        sp_id = str(sp.get("species_id") or "").strip()
                        sp_name = str(sp.get("name") or "").strip()
                        sp_disp = str(sp.get("display_name") or "").strip()
                        if not sp_id:
                            continue
                        candidates = [sp_name.lower(), sp_disp.lower(), sp_id.replace("_", " ").lower()]
                        sp_locales = sp.get("locales")
                        if isinstance(sp_locales, dict):
                            for _loc_val in sp_locales.values():
                                if isinstance(_loc_val, dict) and _loc_val.get("name"):
                                    candidates.append(str(_loc_val["name"]).strip().lower())
                        if any(
                            (
                                (any("\u4e00" <= ch <= "\u9fff" for ch in cand) and len(cand) >= 2 and cand in clue_low)
                                or (len(cand) >= 4 and re.search(rf"\b{re.escape(cand)}\b", clue_low))
                            )
                            for cand in candidates
                            if cand
                        ):
                            db.record_bestiary_progress(
                                session_id,
                                [int(user_id)],
                                sp_id,
                                genre_family=genre_fam,
                                stage="sighted",
                                turn_number=int(session.get("turn_count") or 0),
                                conn=uow_conn,
                            )
                            sightings.append({"species_id": sp_id, "name": sp_name or sp_id})
                            break
                except (NameError, UnboundLocalError, ImportError):
                    raise
                except Exception:
                    sightings = []

                return upd_feed, sig_hits, sightings

        updated_feed, situation_signals, bestiary_sightings = await db.adb(_persist_rumor_lead)

        out_res = {
            "success": True,
            "check": check,
            "clue": clue_text,
            "source": source,
            "charges_left": charges,
            "tier_label": check["tier_label"],
            "feed_post": lead_post,
            "discovered_rumor": discovered_rm,
            "bestiary_sightings": bestiary_sightings,
            "gossip_feed": updated_feed,
        }
        if situation_signals:
            out_res["situation_signals"] = situation_signals
        if world_pulse_payload is not None:
            out_res["world_pulse"] = world_pulse_payload
        return out_res
    else:
        if is_student:
            fallbacks = [
                f"Someone posted a blurry photo claiming it was proof of secret activity, but comments proved it was just a freshman prank.",
                f"A sensational thread about {loc} was quickly deleted as fake news and clickbait.",
                f"Scrolled through pages of memes, study complaints, and cafeteria arguments with no credible leads.",
                f"An alarming post turned out to just be students rehearsing a dramatic scene for the drama club."
            ]
            red_herring = random.choice(fallbacks)
            noise_post = {
                "id": f"noise_{int(time.time())}_{random.randint(100, 999)}",
                "author_name": random.choice(["Campus Lurker", "Anon Student", "Corridor Whispers", "Meme Archivist"]),
                "author_handle": random.choice(["@campus_anon", "@drama_radar", "@late_night_chatter", "@study_struggles"]),
                "content": red_herring,
                "tag": "#CampusChat",
                "clue_hook": "",
                "likes": random.randint(3, 19),
                "time_ago": "Just now",
                "is_lead": False
            }
        else:
            fallbacks = [
                f"A blurry street clip near {loc} drew dozens of comments before turning out to be a false traffic alert.",
                f"A sensational dispatch rumor about {loc} was quickly flagged as clickbait.",
                f"Scrolled past dead-end commuter gripes and metro transit complaints with no credible leads.",
                f"False alarm on local frequencies — just utility crews running overdue grid maintenance."
            ]
            red_herring = random.choice(fallbacks)
            noise_post = {
                "id": f"noise_{int(time.time())}_{random.randint(100, 999)}",
                "author_name": random.choice(["Night Shift Dispatch", "Metro Observer", "Street Ticker", "Grid Static"]),
                "author_handle": random.choice(["@metro_anon", "@city_chatter", "@signal_noise", "@transit_watch"]),
                "content": red_herring,
                "tag": random.choice(["#MetroWatch", "#CityChatter"]),
                "clue_hook": "",
                "likes": random.randint(3, 19),
                "time_ago": "Just now",
                "is_lead": False
            }

        def _persist_rumor_noise():
            with db.UnitOfWork():
                db.save_gossip_feed(session_id, [noise_post])
                return db.get_gossip_feed(session_id, limit=20) or [noise_post]

        updated_feed = await db.adb(_persist_rumor_noise)

        return {
            "success": False,
            "check": check,
            "red_herring": red_herring,
            "charges_left": charges,
            "tier_label": check["tier_label"],
            "feed_post": noise_post,
            "gossip_feed": updated_feed
        }


def queue_witness_gossip_post(
    session_id: int,
    witness_name: str,
    player_name: str,
    partner_name: str,
    location_display: str,
    event_kind: str = "romantic",
) -> dict:
    """
    Instantly queues a 0ms procedural social feed rumor post when a witness spots
    a romantic, intimate, or illicit interaction in a semi-public/public node.
    """
    from content import namegen
    loc_short = str(location_display or "campus").split("➔")[-1].strip() or "the hallway"
    witness_given = namegen.get_given_name(str(witness_name or "")) or str(witness_name or "anon")
    handle_slug = "".join(c for c in witness_given.lower() if c.isalnum()) or "campus_watch"
    author_handle = f"@{handle_slug}_spotted"

    if event_kind == "secret_affair":
        templates = [
            f"Wait—isn't {player_name} already taken?! Just spotted them getting super intimate with {partner_name} at {loc_short}! 👀💔",
            f"Major drama alert: saw {player_name} sneaking around with {partner_name} near {loc_short} behind their partner's back! 🤫🔥",
            f"Someone check on {player_name}'s partner... they were definitely not 'just talking' with {partner_name} at {loc_short}! 🚨",
        ]
        tag = "#SecretAffair"
    elif event_kind == "affair_exposed":
        templates = [
            f"BOMBSHELL BREAKUP: {player_name} was caught sneaking around with {partner_name} at {loc_short}—their relationship is officially OVER! 💔🚨",
            f"Everyone is talking about it: {player_name}'s secret tryst with {partner_name} at {loc_short} just blew up in the open! Instant breakup! 😱🔥",
            f"Campus scandal of the semester—{player_name} got exposed cheating with {partner_name} near {loc_short} and got dumped on the spot! 👀💥",
        ]
        tag = "#BreakupBombshell"
    elif event_kind == "restroom_intrusion":
        templates = [
            f"PSA: {player_name} literally just got caught barging into {loc_short} and kicked right out into the hall!! 😳🚨",
            f"Cannot believe {player_name} actually walked into {loc_short} and got busted on the spot... Student Council already heard! 🙈📢",
            f"Major awkwardness alert—someone just screamed at {player_name} for wandering into {loc_short}! Watch where you're going!! 👀🚨",
        ]
        tag = "#CampusScandal"
    elif event_kind in ("intimate", "romantic"):
        templates = [
            f"Wait, did anyone else just see {player_name} and {partner_name} getting super close at {loc_short}?! 👀🔥",
            f"Pretty sure I just walked past {player_name} and {partner_name} having a private moment near {loc_short}... my lips are sealed 🤫✨",
            f"Spotted {player_name} and {partner_name} together at {loc_short}. Someone's definitely more than just friends! 💬",
        ]
        tag = "#Spotted"
    elif event_kind in ("scandal", "indecency", "exposure"):
        templates = [
            f"OMG did anyone else just see {player_name} walking around practically uncovered at {loc_short}?! 😳🚨",
            f"Someone hand {player_name} a cloak or call security! Completely exposed right at {loc_short}... cannot unsee! 🙈🔥",
            f"Major wardrobe malfunction or total shamelessness?! Saw {player_name} exposed out in the open near {loc_short}! 😱",
        ]
        tag = "#Scandal" if event_kind == "scandal" else "#Indecency"
    else:
        templates = [
            f"Saw {player_name} skulking around {loc_short} just now... what is going on over there? 👀",
            f"Something sketchy is definitely happening near {loc_short}. Saw {player_name} right in the middle of it.",
        ]
        tag = "#RumorAlert"

    content = templates[session_id % len(templates)]
    post = {
        "id": f"witness_{int(time.time())}_{random.randint(100, 999)}",
        "author_name": witness_name or "Anonymous Bystander",
        "author_handle": author_handle,
        "content": content,
        "tag": tag,
        "clue_hook": "",
        "likes": random.randint(15, 65),
        "time_ago": "Just now",
        "is_lead": False,
    }
    db.save_gossip_feed(session_id, [post])
    try:
        from mechanics.world.events.social_hooks import evaluate_witness_catch_scandal_gate
        post["scandal_gate"] = evaluate_witness_catch_scandal_gate(
            session_id=session_id,
            witness_name=witness_name,
            partner_name=partner_name,
            location_display=location_display,
            event_kind=event_kind,
            is_high_profile=event_kind in ("affair_exposed", "secret_affair"),
        )
    except Exception:
        post["scandal_gate"] = {"spawned_scandal": False}
    return post


_SCANDAL_GOSSIP_META: dict[str, tuple[str, str]] = {
    "kin_taboo": ("scandal_kin_exposed", "#TabooScandal"),
    "authority_taboo": ("scandal_authority_exposed", "#AuthorityScandal"),
    "rival_faction_taboo": ("scandal_rival_exposed", "#RivalScandal"),
    "infidelity_taboo": ("scandal_infidelity_exposed", "#SecretAffair"),
}


def queue_scandal_gossip_post(
    session_id: int,
    scandal_type: str,
    player_name: str,
    partner_name: str,
    witness_name: str,
    location_display: str,
    *,
    language: str = "en",
) -> dict:
    """Queue a localized social-feed scandal post for an exposed taboo pairing.

    Inserts only the new row via `db.save_gossip_feed(session_id, [post])` so
    existing feed entries are not duplicated and turn rollback cleanly prunes it.
    """
    from content import namegen

    sc_key = str(scandal_type or "").strip().lower()
    str_key, tag = _SCANDAL_GOSSIP_META.get(sc_key, ("scandal_infidelity_exposed", "#SecretAffair"))
    loc_short = str(location_display or "town").split("➔")[-1].strip() or "town"
    w_disp = str(witness_name or "Anonymous Bystander").strip() or "Anonymous Bystander"
    witness_given = namegen.get_given_name(w_disp) or w_disp
    handle_slug = "".join(c for c in witness_given.lower() if c.isalnum()) or "watch"
    lang = str(language or "en").strip().lower().split("-")[0][:2] or "en"
    content = localization.get_scandal_string(
        str_key,
        language=lang,
        witness=w_disp,
        player=str(player_name or "Someone").strip() or "Someone",
        partner=str(partner_name or "someone").strip() or "someone",
        location=loc_short,
    )
    post = {
        "id": f"scandal_{sc_key}_{int(time.time())}_{random.randint(100, 999)}",
        "author_name": w_disp,
        "author_handle": f"@{handle_slug}_spotted",
        "content": content,
        "tag": tag,
        "clue_hook": "",
        "likes": random.randint(25, 95),
        "time_ago": "Just now",
        "is_lead": False,
        "scandal_type": sc_key,
    }
    db.save_gossip_feed(session_id, [post])
    return post


def build_combat_peerpulse_event(
    session_id: int,
    session: Mapping[str, Any],
    outcome: str,
    *,
    enemies: Sequence[Mapping[str, Any]] = (),
    location: str = "",
    current_day: int = 1,
    is_public_brawl: bool = False,
    language: str = "en",
    persist_db: bool = True,
) -> dict[str, Any] | None:
    """Emit a deterministic, zero-LLM, phone-gated PeerPulse combat buzz post.

    Throttles strictly to `1` combat post per in-game day plus `1` extraction post
    per in-game day. Strictly skips scenarios without smartphones (e.g. `fantasy`).
    """
    from .branding import scenario_has_smartphone

    sess = session if isinstance(session, Mapping) else {}
    scen_key = str(sess.get("scenario") or "fantasy").strip().lower()
    if not scenario_has_smartphone(scen_key):
        return None

    clean_outcome = str(outcome or "").strip().lower()
    is_extraction = clean_outcome == "defeat_extracted"
    is_boss = any(
        isinstance(e, Mapping)
        and (
            e.get("is_boss")
            or e.get("is_climax_boss")
            or e.get("is_site_locus_boss")
            or str(e.get("tier") or "").strip().lower() in ("boss", "miniboss")
            or int(e.get("tier_rank") or 0) >= 4
        )
        for e in (enemies or ())
    )
    if not (is_extraction or is_boss or is_public_brawl):
        return None

    day_key = str(max(1, int(current_day or sess.get("current_day") or 1)))
    bucket_name = "extraction" if is_extraction else "combat"
    extra_map = _parse_json_mapping(
        sess.get("extra") if sess.get("extra") is not None else sess.get("extra_json")
    )
    throttle_raw = sess.get("peerpulse_combat_throttle")
    if not isinstance(throttle_raw, Mapping):
        throttle_raw = extra_map.get("peerpulse_combat_throttle")
    throttle_map: dict[str, dict[str, int]] = (
        {str(k): dict(v) for k, v in throttle_raw.items() if isinstance(v, Mapping)}
        if isinstance(throttle_raw, Mapping)
        else {}
    )
    day_bucket = dict(throttle_map.get(day_key) or {})
    if int(day_bucket.get(bucket_name) or 0) >= 1:
        return None

    lang = str(language or sess.get("narration_language") or sess.get("language") or "en").strip().lower()[:2] or "en"
    loc_short = str(location or sess.get("current_location") or "downtown").split("➔")[-1].strip() or "downtown"
    label_key = "peerpulse.combat_extraction" if is_extraction else "peerpulse.combat_notable"
    content = localization.get_combat_bridge_label(label_key, lang, location=loc_short)

    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    is_student = bool(resolve_player_age_profile(dict(sess)).get("is_student"))
    author_name = "Campus Watch" if is_student else "Metro Watch"
    author_handle = "@campus_watch" if is_student else "@metro_watch"
    post: dict[str, Any] = {
        "id": f"combat_{bucket_name}_{int(session_id or 0)}_d{day_key}",
        "author_name": author_name,
        "author_handle": author_handle,
        "content": content,
        "tag": "combat_extraction" if is_extraction else "combat_notable",
        "clue_hook": "",
        "likes": 47 if is_extraction else 39,
        "time_ago": "Just now",
        "is_lead": False,
    }

    if persist_db and int(session_id or 0) > 0:
        sid = int(session_id)
        db.save_gossip_feed(sid, [post])
        day_bucket[bucket_name] = 1
        throttle_map[day_key] = day_bucket
        db.update_session(sid, extra={"peerpulse_combat_throttle": throttle_map})

    return post
