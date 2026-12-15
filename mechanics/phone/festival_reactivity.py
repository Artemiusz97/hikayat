"""Proactive festival & birthday smartphone feed and DM reactivity engine."""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence

import db
import localization
from mechanics.characters.rosters.origin_mode import is_child_player_profile, resolve_player_age_profile
from mechanics.system.calendar_context import resolve_session_festival_context
from mechanics.world.calendar import (
    classify_callback_companion_status,
    find_prior_festival_memory,
    make_player_birthday_award_key,
    parse_calendar_state,
    prune_player_birthday_awarded,
    prune_year_keyed_map,
    resolve_upcoming_weather_front_advisory,
)

from .branding import get_phone_branding, scenario_has_smartphone
from .gossip_feed import is_stale_campus_gossip_post

_EXCLUDED_CONTACT_STATUSES = frozenset({"deceased", "dead", "killed", "perished", "hostile", "enemy", "estranged"})
_EXCLUDED_CONTACT_TRACKS = frozenset({"hostile", "enemy", "antagonist", "estranged", "rival", "ex", "ex_partner", "ex_spouse", "broken_up"})


def _prune_sent_festival_phone(sent_map: Mapping[str, Any] | None, curr_year: int) -> Dict[str, Any]:
    return prune_year_keyed_map(
        sent_map,
        curr_year,
        prefixes=("feed", "dm", "bday_dm", "front_adv"),
        keep_unmatched=True,
    )


def _contact_score(contact: Mapping[str, Any]) -> int:
    raw_score = contact.get("relationship_score")
    if raw_score is None:
        raw_score = contact.get("affinity_score")
    if raw_score is None:
        raw_score = contact.get("affinity")
    try:
        return int(raw_score or 0)
    except (TypeError, ValueError):
        return 0


def _is_household_contact(contact: Mapping[str, Any], player_hh_id: int | None) -> bool:
    if not isinstance(contact, Mapping):
        return False
    if player_hh_id is not None and contact.get("household_id") is not None:
        try:
            if int(contact["household_id"]) == int(player_hh_id):
                return True
        except (TypeError, ValueError):
            pass
    basic = contact.get("basic_info") if isinstance(contact.get("basic_info"), Mapping) else {}
    role = str(contact.get("family_role") or basic.get("family_role") or contact.get("relationship_role") or "").strip().lower()
    return role in {"spouse", "husband", "wife", "partner", "parent", "father", "mother", "mom", "dad", "sibling", "brother", "sister", "child", "son", "daughter"}


def _rank_eligible_close_contacts(
    contacts: Sequence[Mapping[str, Any]],
    *,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
) -> List[Mapping[str, Any]]:
    eligible = [c for c in contacts if _is_eligible_close_contact(c, person_ties=person_ties)]
    eligible.sort(
        key=lambda c: (
            0 if str(c.get("track") or "").lower() == "romantic" else 1,
            -_contact_score(c),
            _canon_contact_key(c.get("npc_id") or c.get("name")),
        )
    )
    return eligible


def _pick_deterministic_index(seed_key: str, count: int) -> int:
    if count <= 1:
        return 0
    digest = hashlib.blake2b(seed_key.encode("utf-8", errors="replace"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % count


def _is_eligible_close_contact(
    contact: Mapping[str, Any],
    *,
    person_ties: Sequence[Mapping[str, Any]] | None = None,
    min_score: int = 25,
) -> bool:
    if not isinstance(contact, Mapping):
        return False
    name = str(contact.get("name") or contact.get("npc_key") or "").strip()
    if not name or name.lower() == "none":
        return False
    basic = contact.get("basic_info") if isinstance(contact.get("basic_info"), Mapping) else {}
    status = str(contact.get("status") or basic.get("status") or "").strip().lower()
    track = str(contact.get("track") or contact.get("relationship_track") or basic.get("track") or "").strip().lower()
    rel_role = str(contact.get("relationship_role") or basic.get("relationship_role") or "").strip().lower()
    if status in _EXCLUDED_CONTACT_STATUSES or track in _EXCLUDED_CONTACT_TRACKS or rel_role in _EXCLUDED_CONTACT_TRACKS:
        return False
    if (
        bool(contact.get("is_deceased"))
        or bool(contact.get("is_dead"))
        or bool(contact.get("is_hostile"))
        or bool(contact.get("is_estranged"))
        or bool(contact.get("ex_partner"))
        or bool(basic.get("deceased"))
        or bool(basic.get("estranged"))
        or bool(basic.get("ex_partner"))
    ):
        return False
    if contact.get("is_alive") is False or contact.get("is_alive") == 0:
        return False
    npc_ident = str(contact.get("npc_id") or contact.get("npc_key") or name).strip()
    if classify_callback_companion_status(npc_ident, [contact], person_ties=person_ties) != "warm":
        return False
    score = _contact_score(contact)
    if score < 0:
        return False
    return track == "romantic" or score >= min_score


def _render_template(text: str, year: int) -> str:
    return str(text or "").replace("{year}", str(int(year))).strip()


def _pick_primary_buzz_event(events: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not events:
        return None
    for ev in events:
        if isinstance(ev.get("phone_buzz"), Mapping) and ev.get("kind") == "landmark":
            return ev
    for ev in events:
        if isinstance(ev.get("phone_buzz"), Mapping):
            return ev
    for ev in events:
        if ev.get("kind") == "landmark":
            return ev
    return events[0]


def _canon_contact_key(val: Any) -> str:
    clean = str(val or "").strip().lower()
    return re.sub(r"[\s_]+", "_", clean) if clean else ""


def _contact_matches_birthday(contact: Mapping[str, Any], b_canon: str, b_name_slug: str) -> bool:
    for fld in ("npc_id", "npc_key", "name", "display_name"):
        cand = _canon_contact_key(contact.get(fld))
        if cand and cand in (b_canon, b_name_slug):
            return True
    return False


def dispatch_festival_phone_reactivity(
    session_id: int,
    session: Mapping[str, Any] | None = None,
    *,
    cal_state: Optional[Dict[str, Any]] = None,
    is_silent_seed: bool = False,
    persist_calendar_state: bool = True,
    turn_number: Optional[int] = None,
) -> Dict[str, Any]:
    """Emit up to 1 deduped festival feed post and 1 close-NPC DM/birthday nudge on active calendar dates."""
    if not session_id or is_silent_seed:
        return {
            "feed_posted": False,
            "front_advisory_posted": False,
            "dm_sent": False,
            "player_birthday_dm_sent": False,
            "player_birthday_dm_count": 0,
            "sent_festival_phone": {},
            "player_birthday_awarded": {},
            "gossip_row_ids": [],
            "message_row_ids": [],
        }

    sess = dict(session) if isinstance(session, Mapping) else (db.get_session(int(session_id)) or {})
    scen_key = str(sess.get("scenario") or "fantasy")
    if not scenario_has_smartphone(scen_key):
        return {
            "feed_posted": False,
            "front_advisory_posted": False,
            "dm_sent": False,
            "player_birthday_dm_sent": False,
            "player_birthday_dm_count": 0,
            "sent_festival_phone": {},
            "player_birthday_awarded": {},
            "gossip_row_ids": [],
            "message_row_ids": [],
        }

    strip_nsfw = bool(sess.get("_has_child_romance_block") or is_child_player_profile(sess))
    session_chars: List[Dict[str, Any]] = []
    try:
        session_chars = list(db.get_session_characters(int(session_id)) or [])
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        session_chars = []
    if not strip_nsfw and "_has_child_romance_block" not in sess:
        for _pchar in session_chars:
            if isinstance(_pchar, Mapping) and is_child_player_profile(sess, _pchar):
                strip_nsfw = True
                break
    contacts = db.get_contacts(int(session_id), ensure_scene=False) or []
    person_ties = db.get_session_active_social_ties(int(session_id)) or []
    fest_ctx = resolve_session_festival_context(
        int(session_id),
        sess,
        contacts=contacts,
        characters=session_chars,
        strip_nsfw=strip_nsfw,
        include_birthdays=True,
        include_player_birthdays=True,
    )
    if fest_ctx.get("is_temporal_stasis"):
        return {
            "feed_posted": False,
            "front_advisory_posted": False,
            "dm_sent": False,
            "player_birthday_dm_sent": False,
            "player_birthday_dm_count": 0,
            "sent_festival_phone": {},
            "player_birthday_awarded": {},
            "gossip_row_ids": [],
            "message_row_ids": [],
        }

    eff_cal_state = cal_state if isinstance(cal_state, dict) else parse_calendar_state(fest_ctx.get("calendar_state"))
    cal_date = fest_ctx["calendar_date"]
    curr_year = int(cal_date.get("year") or 1)
    curr_total_day = int(cal_date.get("total_day") or 1)

    sent_map = _prune_sent_festival_phone(eff_cal_state.get("sent_festival_phone"), curr_year)
    bday_awarded = prune_player_birthday_awarded(eff_cal_state.get("player_birthday_awarded"), curr_year)

    visible_events = [
        dict(ev)
        for ev in ((fest_ctx.get("festival_bundle") or {}).get("all_events") or ())
        if isinstance(ev, Mapping)
        and ev.get("kind") in ("landmark", "occult")
        and not bool(ev.get("is_masked_omen"))
        and str(ev.get("id") or "").strip()
    ]
    primary_ev = _pick_primary_buzz_event(visible_events)
    age_profile = resolve_player_age_profile(sess)
    is_student = bool(age_profile.get("is_student"))
    branding = get_phone_branding(scen_key, session=sess, is_student=is_student)

    feed_posted = False
    front_advisory_posted = False
    dm_sent = False
    player_birthday_dm_count = 0
    eff_lang = str(sess.get("narration_language") or sess.get("ui_language") or sess.get("language") or "en")
    norm_lang = eff_lang.strip().lower().split("-")[0][:2] or "en"
    gossip_row_ids: List[int] = []
    message_row_ids: List[int] = []
    ranked_contacts: Optional[List[Mapping[str, Any]]] = None

    def _get_ranked_contacts() -> List[Mapping[str, Any]]:
        nonlocal ranked_contacts
        if ranked_contacts is None:
            ranked_contacts = _rank_eligible_close_contacts(contacts, person_ties=person_ties)
        return ranked_contacts

    if primary_ev is not None:
        fest_id = str(primary_ev["id"])
        fest_title = str(primary_ev.get("title") or fest_id).strip()
        fest_summary = str(primary_ev.get("short_summary") or "").strip()
        buzz = primary_ev.get("phone_buzz") if isinstance(primary_ev.get("phone_buzz"), Mapping) else {}
        hashtag = str(buzz.get("hashtag") or "").strip()
        if not hashtag:
            hashtag = "#CampusEvent" if is_student else "#CityPulse"

        feed_key = f"feed:{curr_year}:{fest_id}"
        if feed_key not in sent_map:
            raw_content = (
                buzz.get("student_post")
                if is_student
                else (buzz.get("metro_post") or buzz.get("student_post"))
            )
            content = _render_template(str(raw_content or ""), curr_year)
            if not content:
                content = f"{fest_title} — {fest_summary}" if fest_summary else f"{fest_title} underway today."

            likes = 18 + _pick_deterministic_index(f"{session_id}:{curr_year}:{fest_id}:likes", 52)
            post: Dict[str, Any] = {
                "author_name": str(branding.get("student_feed_author") or "Student Bulletin")
                if is_student
                else "Metro Dispatch",
                "author_handle": "@student_union" if is_student else "@metro_watch",
                "content": content,
                "tag": hashtag,
                "likes": likes,
                "clue_hook": "",
                "time_ago": "Just now",
            }
            if not is_student and is_stale_campus_gossip_post(post):
                post["author_name"] = "Metro Dispatch"
                post["author_handle"] = "@metro_watch"
                post["tag"] = "#CityPulse"
                post["content"] = f"{fest_title} — {fest_summary}" if fest_summary else f"{fest_title} active across town today."

            saved_gossip = db.save_gossip_feed(int(session_id), [post])
            if isinstance(saved_gossip, list):
                gossip_row_ids.extend(int(gid) for gid in saved_gossip if int(gid or 0) > 0)
            sent_map[feed_key] = curr_total_day
            feed_posted = True

        dm_key = f"dm:{curr_year}:{fest_id}"
        eligible_contacts = _get_ranked_contacts()
        if dm_key not in sent_map and eligible_contacts:
            prior_mem = find_prior_festival_memory(eff_cal_state, fest_id, curr_year) if curr_year > 1 else None
            top_contact = eligible_contacts[0]
            dm_text = ""
            if isinstance(prior_mem, Mapping):
                prior_yr = int(prior_mem.get("year") or 1)
                prior_warm_slugs = {
                    _canon_contact_key(comp.get("npc_key") or comp.get("name"))
                    for comp in (prior_mem.get("companions") or ())
                    if isinstance(comp, Mapping)
                    and classify_callback_companion_status(
                        str(comp.get("npc_key") or comp.get("name") or ""),
                        contacts,
                        person_ties=person_ties,
                    )
                    == "warm"
                }
                matched_prior_sender = next(
                    (
                        c
                        for c in eligible_contacts
                        if _canon_contact_key(c.get("npc_id") or c.get("npc_key") or c.get("name")) in prior_warm_slugs
                        or _canon_contact_key(c.get("name")) in prior_warm_slugs
                    ),
                    None,
                )
                if matched_prior_sender is not None:
                    top_contact = matched_prior_sender
                    cb_key = "festival_callback_dm_last_year" if prior_yr == (curr_year - 1) else "festival_callback_dm_prior_year"
                    tpl = localization.get_calendar_c2_label(cb_key, language=norm_lang)
                    dm_text = tpl.replace("{festival}", fest_title).replace("{year}", str(prior_yr))
                elif bool(prior_mem.get("solo")) and not prior_warm_slugs:
                    cb_key = "festival_callback_dm_last_year" if prior_yr == (curr_year - 1) else "festival_callback_dm_prior_year"
                    tpl = localization.get_calendar_c2_label(cb_key, language=norm_lang)
                    dm_text = tpl.replace("{festival}", fest_title).replace("{year}", str(prior_yr))
            contact_npc_id = _canon_contact_key(top_contact.get("npc_id") or top_contact.get("name"))
            if not dm_text:
                dm_choices = [
                    _render_template(str(msg), curr_year)
                    for msg in (buzz.get("dm_greetings") or ())
                    if str(msg or "").strip()
                ]
                if dm_choices:
                    idx = _pick_deterministic_index(f"{session_id}:{curr_year}:{fest_id}:{contact_npc_id}", len(dm_choices))
                    dm_text = dm_choices[idx]
                else:
                    dm_text = localization.get_calendar_c2_label("festival_dm_fallback", language=norm_lang).replace(
                        "{festival}",
                        fest_title,
                    )
            if contact_npc_id and dm_text:
                msg_row_id = db.save_phone_message(
                    int(session_id),
                    contact_npc_id,
                    sender="npc",
                    message=dm_text,
                    intent="festival_greeting",
                )
                if msg_row_id:
                    message_row_ids.append(int(msg_row_id))
                sent_map[dm_key] = curr_total_day
                dm_sent = True

    if not feed_posted:
        advisory = resolve_upcoming_weather_front_advisory(
            int(session_id),
            curr_total_day,
            season_length=int(fest_ctx.get("season_length") or 21),
            calendar_state=eff_cal_state,
            scenario_key=scen_key,
            realm_id=str(sess.get("active_realm_id") or "").strip(),
            advance_days=2,
            lang=eff_lang,
        )
        if advisory is not None and int(advisory.get("days_until") or 0) == 2:
            f_year = int(advisory.get("year") or curr_year)
            f_season = str(advisory.get("season") or "spring")
            f_start = int(advisory.get("start_day") or 1)
            f_id = str(advisory.get("id") or "front")
            front_key = f"front_adv:{f_year}:{f_season}:{f_start}:{f_id}"
            if front_key not in sent_map:
                front_name = str(advisory.get("name") or f_id)
                adv_content = localization.format_weather_front_advisory(
                    front_name,
                    days_until=2,
                    audience="student" if is_student else "metro",
                    language=eff_lang,
                )
                likes = 14 + _pick_deterministic_index(f"{session_id}:{front_key}:likes", 44)
                adv_post: Dict[str, Any] = {
                    "author_name": str(branding.get("student_feed_author") or "Student Bulletin")
                    if is_student
                    else "Metro Dispatch",
                    "author_handle": "@student_union" if is_student else "@metro_watch",
                    "content": adv_content,
                    "tag": str(advisory.get("phone_hashtag") or "#WeatherAdvisory"),
                    "likes": likes,
                    "clue_hook": "",
                    "time_ago": "Just now",
                }
                if not is_student and is_stale_campus_gossip_post(adv_post):
                    adv_post["author_name"] = "Metro Dispatch"
                    adv_post["author_handle"] = "@metro_watch"
                    adv_post["tag"] = "#WeatherAdvisory"
                    adv_post["content"] = localization.format_weather_front_advisory(
                        front_name,
                        days_until=2,
                        audience="metro",
                        language=eff_lang,
                    )
                saved_adv = db.save_gossip_feed(int(session_id), [adv_post])
                if isinstance(saved_adv, list):
                    gossip_row_ids.extend(int(gid) for gid in saved_adv if int(gid or 0) > 0)
                sent_map[front_key] = curr_total_day
                feed_posted = True
                front_advisory_posted = True

    active_birthdays = fest_ctx.get("active_birthdays") or []
    if not dm_sent and active_birthdays:
        eligible_contacts = _get_ranked_contacts()
        if eligible_contacts:
            for bday in active_birthdays:
                if not isinstance(bday, Mapping):
                    continue
                b_canon = _canon_contact_key(bday.get("canon_npc_key") or bday.get("npc_key") or bday.get("name"))
                b_name = str(bday.get("name") or bday.get("npc_key") or "").strip()
                b_name_slug = _canon_contact_key(b_name)
                bday_dm_key = f"bday_dm:{curr_year}:{b_canon}"
                if not b_canon or bday_dm_key in sent_map:
                    continue
                non_bday_sender = next(
                    (c for c in eligible_contacts if not _contact_matches_birthday(c, b_canon, b_name_slug)),
                    None,
                )
                if non_bday_sender is not None:
                    sender_id = _canon_contact_key(non_bday_sender.get("npc_id") or non_bday_sender.get("name"))
                    dm_msg = localization.get_calendar_c2_label(
                        "npc_birthday_reminder_dm",
                        language=norm_lang,
                    ).replace("{name}", b_name)
                else:
                    b_match = next(
                        (c for c in eligible_contacts if _contact_matches_birthday(c, b_canon, b_name_slug)),
                        None,
                    )
                    if b_match is None:
                        continue
                    sender_id = _canon_contact_key(b_match.get("npc_id") or b_match.get("name"))
                    dm_msg = localization.get_calendar_c2_label("npc_birthday_self_dm", language=norm_lang)
                if sender_id:
                    msg_row_id = db.save_phone_message(
                        int(session_id),
                        sender_id,
                        sender="npc",
                        message=dm_msg,
                        intent="birthday_nudge",
                    )
                    if msg_row_id:
                        message_row_ids.append(int(msg_row_id))
                    sent_map[bday_dm_key] = curr_total_day
                    dm_sent = True
                    break

    # Independent Player Birthday DM budget (never suppressed by Landmark Festival DMs)
    active_player_birthdays = fest_ctx.get("active_player_birthdays") or []
    player_hh_id = fest_ctx.get("player_household_id")
    if active_player_birthdays:
        close_pbday_contacts = [
            c
            for c in contacts
            if _is_eligible_close_contact(c, person_ties=person_ties, min_score=50)
            or (
                _is_household_contact(c, player_hh_id)
                and _is_eligible_close_contact(c, person_ties=person_ties, min_score=0)
            )
        ]
        close_pbday_contacts.sort(
            key=lambda c: (
                0 if str(c.get("track") or "").lower() == "romantic" else (1 if _is_household_contact(c, player_hh_id) else 2),
                -_contact_score(c),
                _canon_contact_key(c.get("npc_id") or c.get("name")),
            )
        )
        pbday_templates = [
            localization.get_calendar_c2_label(f"player_birthday_dm_{i}", language=norm_lang)
            for i in range(1, 4)
        ]
        pbday_templates = [t for t in pbday_templates if t]
        rom_pbday_tpl = localization.get_calendar_c2_label("player_birthday_dm_romantic", language=norm_lang)
        hh_pbday_tpl = localization.get_calendar_c2_label("player_birthday_dm_household", language=norm_lang)
        for pb in active_player_birthdays:
            if not isinstance(pb, Mapping):
                continue
            pb_uid = int(pb.get("user_id") or 0)
            if pb_uid <= 0 or not close_pbday_contacts:
                continue
            award_k = make_player_birthday_award_key(curr_year, pb_uid, "dm")
            if award_k in bday_awarded:
                continue
            pb_name = str(pb.get("name") or "Traveler").strip() or "Traveler"
            sent_for_user = 0
            for c_idx, sender_c in enumerate(close_pbday_contacts[:3]):
                sender_id = _canon_contact_key(sender_c.get("npc_id") or sender_c.get("name"))
                if not sender_id or not pbday_templates:
                    continue
                if str(sender_c.get("track") or "").strip().lower() == "romantic" and rom_pbday_tpl:
                    chosen_tpl = rom_pbday_tpl
                elif _is_household_contact(sender_c, player_hh_id) and hh_pbday_tpl:
                    chosen_tpl = hh_pbday_tpl
                else:
                    t_idx = _pick_deterministic_index(f"{session_id}:{curr_year}:{pb_uid}:{sender_id}:{c_idx}", len(pbday_templates))
                    chosen_tpl = pbday_templates[t_idx]
                dm_msg = chosen_tpl.replace("{name}", pb_name).strip()
                if not dm_msg:
                    continue
                msg_row_id = db.save_phone_message(
                    int(session_id),
                    sender_id,
                    sender="npc",
                    message=dm_msg,
                    intent="player_birthday_greeting",
                )
                if msg_row_id:
                    message_row_ids.append(int(msg_row_id))
                sent_for_user += 1
                player_birthday_dm_count += 1
            if sent_for_user > 0:
                bday_awarded[award_k] = curr_total_day

    eff_cal_state["sent_festival_phone"] = sent_map
    if bday_awarded:
        eff_cal_state["player_birthday_awarded"] = bday_awarded
    any_phone_activity = bool(feed_posted or dm_sent or player_birthday_dm_count > 0)
    if persist_calendar_state and any_phone_activity:
        upd_kwargs: Dict[str, Any] = {"calendar_state": eff_cal_state}
        if gossip_row_ids or message_row_ids:
            eff_turn = int(
                turn_number
                if turn_number is not None
                else (db.get_effective_session_turn(int(session_id), sess=sess) or 0)
            )
            cur_extra = sess.get("extra") if isinstance(sess.get("extra"), Mapping) else {}
            fp_rows = [dict(r) for r in (cur_extra.get("_festival_phone_turn_rows") or ()) if isinstance(r, Mapping)]
            fp_rows.append(
                {
                    "turn": eff_turn,
                    "gossip_ids": list(gossip_row_ids),
                    "message_ids": list(message_row_ids),
                }
            )
            upd_kwargs["extra"] = {"_festival_phone_turn_rows": fp_rows[-30:]}
        db.update_session(int(session_id), **upd_kwargs)

    return {
        "feed_posted": feed_posted,
        "front_advisory_posted": front_advisory_posted,
        "dm_sent": dm_sent,
        "player_birthday_dm_sent": player_birthday_dm_count > 0,
        "player_birthday_dm_count": player_birthday_dm_count,
        "sent_festival_phone": sent_map,
        "player_birthday_awarded": bday_awarded,
        "gossip_row_ids": gossip_row_ids,
        "message_row_ids": message_row_ids,
    }


__all__ = ["dispatch_festival_phone_reactivity"]
