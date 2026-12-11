from __future__ import annotations
"""
In-universe social media gossip feed generation, clue logging, and rumor scouring for Hikayat.
"""
import random
import time
import db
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


async def generate_gossip_feed_posts(session: dict, force_refresh: bool = False) -> list[dict]:
    """Retrieves cached social feed posts or generates 4 fresh posts via fast LLM call."""
    session_id = session["id"]
    from mechanics.characters.rosters.origin_mode import resolve_player_age_profile

    player_profile = resolve_player_age_profile(session)
    is_student = bool(player_profile.get("is_student"))

    if not force_refresh:
        existing = await db.adb(db.get_gossip_feed, session_id, limit=6)
        if not is_student and existing:
            existing = [p for p in existing if not is_stale_campus_gossip_post(p)]
        if existing and len(existing) >= 3:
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
    cleaned = [p for p in existing if not is_stale_campus_gossip_post(p)]
    removed = len(existing) - len(cleaned)
    if removed > 0:
        db.save_gossip_feed(int(session_id), cleaned)
    return removed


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
            c_row = db.get_character(user_id)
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

    per_val = char.get("per_", 10) if char else 10
    int_val = char.get("int_", 10) if char else 10
    if per_val >= int_val:
        stat_name = "PER"
        stat_val = per_val
    else:
        stat_name = "INT"
        stat_val = int_val

    dc = 14  # High DC to simulate unreliability/noise of internet forum digging
    luk_val = char.get("luk", 3) if char else 3
    check_res = skill_check.resolve_check(stat_val, dc, luck=luk_val)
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
            with db.UnitOfWork():
                log_gossip_clue_to_quest(session_id, clue_text)
                current_feed = db.get_gossip_feed(session_id, limit=20) or []
                upd_feed = [lead_post] + [p for p in current_feed if p.get("content") != clue_text][:19]
                db.save_gossip_feed(session_id, upd_feed)
                return upd_feed

        updated_feed = await db.adb(_persist_rumor_lead)

        out_res = {
            "success": True,
            "check": check,
            "clue": clue_text,
            "source": source,
            "charges_left": charges,
            "tier_label": check["tier_label"],
            "feed_post": lead_post,
            "discovered_rumor": discovered_rm,
            "gossip_feed": updated_feed,
        }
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
                current_feed = db.get_gossip_feed(session_id, limit=20) or []
                upd_feed = [noise_post] + [p for p in current_feed if p.get("content") != red_herring][:19]
                db.save_gossip_feed(session_id, upd_feed)
                return upd_feed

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
    current_feed = db.get_gossip_feed(session_id, limit=20) or []
    updated_feed = [post] + [p for p in current_feed if p.get("id") != post["id"]][:19]
    db.save_gossip_feed(session_id, updated_feed)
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
