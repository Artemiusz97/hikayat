"""Gated social, phone, commitment, initial chemistry, and Folklore/Veil codex seeders for Living Starting Hooks."""
from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

import db
from content.scenario_data import (
    is_mechanic_enabled,
    is_nsfw_scenario,
    is_student_academic_session,
)
from mechanics.academics.calendar_terms import is_regular_school_day, is_term_exam_day
from mechanics.characters.rosters.origin_mode import is_child_player_profile
from mechanics.characters.rosters.roster_tags import is_child_record, resolve_record_age_group
from mechanics.narrative.hooks.personalizer import strip_stat_and_tag_leaks
from mechanics.narrative.hooks.schema import HookCastBinding
from mechanics.social.conversation.pacing import _derive_vibe_tier, resolve_schedule_block
from mechanics.system import commitments_engine
from mechanics.world.calendar.calendar_engine import resolve_calendar_date
from mechanics.world.folklore.folklore_codex import get_folklore_entry_by_id

_TEMPLATE_TOKEN_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
_LOC_SPLIT_RE = re.compile(r"\s*(?:➔|->|>|→)\s*")
_DEFAULT_CAL_ANCHOR: dict[str, int] = {"anchor_day": 1, "year": 1, "season_index": 2, "day_of_season": 1}
_VIBE_TAG_SCORES: dict[str, int] = {
    "clicking": 5,
    "warm_tension": 4,
    "warm": 3,
    "spark": 3,
    "curious": 2,
    "casual": 1,
}
_SAFE_STARTING_STAGES: frozenset[str] = frozenset({"S0", "S1"})


def _coerce_positive_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _coerce_int(raw: Any, default: int = 0) -> int:
    if isinstance(raw, bool) or raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _extract_location_leaf(location: str, fallback: str = "") -> str:
    raw = str(location or "").strip()
    if raw:
        parts = [p.strip() for p in _LOC_SPLIT_RE.split(raw) if p.strip()]
        if parts:
            return parts[-1]
    return str(fallback or "").strip()


def _slugify(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")


def _canon_npc_key(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    if hasattr(db, "canon_social_npc_id"):
        return str(db.canon_social_npc_id(text))
    return _slugify(text)


def _render_template(template: str, variables: Mapping[str, str]) -> str:
    raw = str(template or "").strip()
    if not raw:
        return ""

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return str(variables.get(key, "") or "")

    rendered = _TEMPLATE_TOKEN_RE.sub(_replace, raw)
    rendered = re.sub(r"\s{2,}", " ", rendered).strip()
    rendered = re.sub(r"\s+([.,!?;:])", r"\1", rendered)
    return strip_stat_and_tag_leaks(rendered)


def _resolve_binding_by_slot(
    bindings: Sequence[HookCastBinding],
    slot_index: Any,
    *,
    default_first: bool = True,
) -> HookCastBinding | None:
    if not bindings:
        return None
    if slot_index is not None and not isinstance(slot_index, bool):
        try:
            idx = int(slot_index)
        except (TypeError, ValueError):
            idx = -1
        if idx >= 0:
            for binding in bindings:
                if binding.slot_index == idx:
                    return binding
    return bindings[0] if default_first else None


def _build_template_vars(
    session: Mapping[str, Any],
    hook_ctx: Mapping[str, Any],
    bindings: Sequence[HookCastBinding],
    live_threads: Mapping[str, Any] | None,
) -> dict[str, str]:
    threads = live_threads if isinstance(live_threads, Mapping) else {}
    location_full = str(session.get("current_location") or hook_ctx.get("suggested_location") or "").strip()
    location_leaf = _extract_location_leaf(location_full, fallback=str(hook_ctx.get("preview_location") or ""))
    primary_npc = bindings[0].npc_name if bindings else ""
    return {
        "location": location_full,
        "location_leaf": location_leaf,
        "player_name": str(session.get("player_name") or "").strip(),
        "npc_name": primary_npc,
        "flashpoint_hint": str(threads.get("active_flashpoint") or threads.get("macro_conflict") or "").strip(),
        "rumor_hint": str(threads.get("world_rumor") or "").strip(),
        "arc_hint": str(threads.get("semester_arc_line") or threads.get("world_rumor") or "").strip(),
        "weather_hint": str(threads.get("weather_line") or "").strip(),
        "festival_hint": str(threads.get("festival_line") or "").strip(),
        "omen_hint": str(threads.get("awakened_omen_line") or "").strip(),
    }


def _extract_origin_mode(session: Mapping[str, Any]) -> str:
    direct = str(session.get("origin_mode") or "").strip()
    if direct:
        return direct
    extra = session.get("extra")
    if isinstance(extra, Mapping):
        return str(extra.get("origin_mode") or "").strip()
    return ""


def _resolve_is_school_day(
    session_id: int,
    session: Mapping[str, Any],
    scen_key: str,
    target_day: int,
) -> bool:
    if commitments_engine._is_session_school_day(session_id, target_day):
        return True
    origin_mode = _extract_origin_mode(session)
    if not is_student_academic_session(scen_key, origin_mode):
        return False
    # If academic_state already exists and returned False above, honor break/inactive status.
    get_acad = getattr(db, "get_academic_state", None)
    if callable(get_acad):
        try:
            acad_state = get_acad(session_id)
        except sqlite3.OperationalError:
            acad_state = None
        if acad_state is not None:
            return False

    cal_raw = session.get("calendar_state")
    if isinstance(cal_raw, Mapping):
        cal_state: dict[str, Any] = dict(cal_raw)
    elif isinstance(cal_raw, str) and cal_raw.strip().startswith("{"):
        try:
            loaded = json.loads(cal_raw)
            cal_state = dict(loaded) if isinstance(loaded, Mapping) else {}
        except (TypeError, ValueError):
            cal_state = {}
    else:
        cal_state = {}
    if not isinstance(cal_state.get("anchor"), Mapping):
        cal_state["anchor"] = dict(_DEFAULT_CAL_ANCHOR)
    season_len = _coerce_int(session.get("season_length") or cal_state.get("season_length"), 21)
    cal_d = resolve_calendar_date(max(1, target_day), season_length=season_len, calendar_state=cal_state)
    yr = int(cal_d["year"])
    sn = str(cal_d["season"])
    dos = int(cal_d["day_of_season"])
    slen = int(cal_d["season_length"])
    return bool(
        is_regular_school_day(yr, sn, dos, slen, scenario_key=scen_key)
        or is_term_exam_day(yr, sn, dos, slen, scenario_key=scen_key)
    )


def _seed_phone_sms(
    session_id: int,
    raw_sms: Any,
    bindings: Sequence[HookCastBinding],
    tpl_vars: Mapping[str, str],
) -> int:
    entries: list[Mapping[str, Any]] = []
    if isinstance(raw_sms, Mapping):
        entries = [raw_sms]
    elif isinstance(raw_sms, Sequence) and not isinstance(raw_sms, (str, bytes)):
        entries = [e for e in raw_sms if isinstance(e, Mapping)]

    inserted = 0
    for sms in entries:
        message = _render_template(str(sms.get("template") or sms.get("message") or sms.get("text") or ""), tpl_vars)
        if not message:
            continue
        binding = _resolve_binding_by_slot(bindings, sms.get("target_slot_index"), default_first=sms.get("target_slot_index") is not None)
        if binding is not None and binding.npc_name:
            sender = binding.npc_name
            contact_npc_id = _canon_npc_key(binding.npc_name)
        else:
            raw_sender_name = str(sms.get("sender_name") or "").strip()
            raw_sender_role = str(sms.get("sender_role") or "contact").strip()
            sender = raw_sender_name or raw_sender_role.replace("_", " ").title()
            contact_npc_id = _canon_npc_key(str(sms.get("contact_npc_id") or raw_sender_name or raw_sender_role))
        if not contact_npc_id:
            continue
        intent = str(sms.get("intent") or "chat").strip() or "chat"
        existing = db.get_phone_messages(session_id, contact_npc_id, limit=25)
        if any(
            str(m.get("sender") or "").strip().lower() == sender.lower()
            and str(m.get("message") or "").strip() == message
            for m in existing
            if isinstance(m, Mapping)
        ):
            continue
        row_id = db.save_phone_message(session_id, contact_npc_id, sender, message, intent=intent)
        if row_id:
            inserted += 1
    return inserted


def _seed_peer_pulse(
    session_id: int,
    raw_pulse: Any,
    tpl_vars: Mapping[str, str],
) -> int:
    entries: list[Mapping[str, Any]] = []
    if isinstance(raw_pulse, Mapping):
        entries = [raw_pulse]
    elif isinstance(raw_pulse, Sequence) and not isinstance(raw_pulse, (str, bytes)):
        entries = [e for e in raw_pulse if isinstance(e, Mapping)]

    if not entries:
        return 0

    existing_contents = {
        str(p.get("content") or "").strip()
        for p in (db.get_gossip_feed(session_id, limit=30) or [])
        if isinstance(p, Mapping)
    }
    posts_to_save: list[dict[str, str]] = []
    for pulse in entries:
        content = _render_template(str(pulse.get("template") or pulse.get("content") or pulse.get("text") or ""), tpl_vars)
        if not content or content in existing_contents:
            continue
        channel = str(pulse.get("channel") or "campus_buzz").strip()
        author_name = str(pulse.get("author_name") or "").strip() or channel.replace("_", " ").title()
        handle_slug = _slugify(channel) or "feed"
        author_handle = str(pulse.get("author_handle") or f"@{handle_slug}").strip()
        clue_hook = _render_template(str(pulse.get("clue_hook") or ""), tpl_vars)
        posts_to_save.append(
            {
                "author_name": author_name,
                "author_handle": author_handle,
                "content": content,
                "tag": str(pulse.get("tag") or channel).strip(),
                "clue_hook": clue_hook,
                "time_ago": str(pulse.get("time_ago") or "Just now").strip(),
            }
        )
        existing_contents.add(content)

    if not posts_to_save:
        return 0
    return len(db.save_gossip_feed(session_id, posts_to_save))


def _seed_commitment(
    session_id: int,
    session: Mapping[str, Any],
    hook_ctx: Mapping[str, Any],
    raw_cm: Mapping[str, Any],
    bindings: Sequence[HookCastBinding],
    tpl_vars: Mapping[str, str],
    *,
    scen_key: str,
    current_day: int,
    current_minute: int,
) -> tuple[list[int], str]:
    kind = str(raw_cm.get("kind") or "rendezvous").strip().lower()
    if kind not in ("rendezvous", "promise"):
        kind = "rendezvous"

    offset_min = max(0, _coerce_int(raw_cm.get("offset_minutes"), 60))
    duration_min = max(15, _coerce_int(raw_cm.get("duration_minutes"), 60))
    base_day = max(1, _coerce_int(current_day, 1))
    base_min = max(0, min(1439, _coerce_int(current_minute, 480)))
    abs_start = (base_day - 1) * 1440 + base_min + offset_min
    target_day = (abs_start // 1440) + 1
    target_min = abs_start % 1440

    if bool(raw_cm.get("avoid_school_hours", True)):
        is_school_day = _resolve_is_school_day(session_id, session, scen_key, target_day)
        if is_school_day:
            target_min = commitments_engine.avoid_school_class_hours(target_min, True)

    abs_end = (target_day - 1) * 1440 + target_min + duration_min
    end_day = (abs_end // 1440) + 1
    end_min = abs_end % 1440

    title = _render_template(str(raw_cm.get("title") or "Scheduled Check-In"), tpl_vars)
    desc = _render_template(str(raw_cm.get("purpose") or raw_cm.get("description") or title), tpl_vars)
    hook_id = str(hook_ctx.get("id") or "").strip()

    existing_rows = db.get_all_session_commitments(session_id)
    for row in existing_rows:
        if not isinstance(row, Mapping):
            continue
        if (
            str(row.get("commitment_type") or "").strip().lower() == kind
            and str(row.get("title") or "").strip().lower() == title.lower()
            and _coerce_int(row.get("scheduled_day"), 0) == target_day
            and _coerce_int(row.get("start_minute"), -1) == target_min
            and str(row.get("status") or "pending").strip().lower() in ("pending", "approaching", "active")
        ):
            return [], title

    binding = _resolve_binding_by_slot(bindings, raw_cm.get("target_slot_index"), default_first=True)
    target_name = binding.npc_name if binding is not None else ""
    meta = {"source": "starting_hook", "hook_id": hook_id}

    if kind == "promise":
        created = commitments_engine.create_promise(
            session_id,
            promiser="player",
            promisee=target_name or "contact",
            description=desc,
            deadline_day=end_day,
            deadline_minute=end_min,
            scheduled_day=target_day,
            start_minute=target_min,
            title=title,
            metadata=meta,
            turn_created=0,
        )
    else:
        node_id = str(raw_cm.get("location_node_id") or "").strip() or None
        cm_loc = str(raw_cm.get("location") or session.get("current_location") or hook_ctx.get("suggested_location") or "").strip()
        participants = (
            [{"npc_id": _canon_npc_key(target_name), "name": target_name}]
            if target_name
            else []
        )
        created = commitments_engine.create_rendezvous(
            session_id,
            organizer="player",
            participants=participants,
            location=cm_loc,
            day=target_day,
            end_day=end_day,
            start_minute=target_min,
            end_minute=end_min,
            title=title,
            description=desc,
            purpose=desc,
            origin="starting_hook",
            source_channel="hook_blueprint",
            node_id=node_id,
            metadata=meta,
            current_turn=0,
        )

    cid = _coerce_positive_int(created.get("id") if isinstance(created, Mapping) else None)
    return ([cid] if cid is not None else []), title


def _find_npc_record_in_session(session: Mapping[str, Any], npc_name: str) -> dict[str, Any] | None:
    target_low = str(npc_name or "").strip().lower()
    if not target_low:
        return None
    for entry in (session.get("current_npcs") or []):
        if isinstance(entry, Mapping) and str(entry.get("name") or "").strip().lower() == target_low:
            return dict(entry)
    return None


def _is_child_player_safe(
    session_id: int,
    session: Mapping[str, Any],
    is_child: bool,
) -> bool:
    if is_child or is_child_player_profile(session):
        return True
    char_row: dict[str, Any] | None = None
    char_id = _coerce_positive_int(session.get("character_id"))
    if char_id is not None:
        raw_char = db.get_character_by_id(char_id)
        if isinstance(raw_char, Mapping):
            char_row = dict(raw_char)
    else:
        host_uid = _coerce_positive_int(session.get("host_user_id"))
        if host_uid is not None:
            raw_char = db.get_character(host_uid, session_id=session_id)
            if isinstance(raw_char, Mapping):
                char_row = dict(raw_char)
    if char_row is not None:
        return is_child_player_profile(session, char_row)
    return False


def _is_child_target_npc_safe(
    session_id: int,
    session: Mapping[str, Any],
    binding: HookCastBinding,
    npc_id: str,
    scen_key: str,
) -> bool:
    if binding.is_child:
        return True
    npc_record = _find_npc_record_in_session(session, binding.npc_name)
    if npc_record is not None and is_child_record(npc_record, scen_key=scen_key):
        return True
    if npc_record is None or not resolve_record_age_group(npc_record, default_derive=False):
        contact_row = db.get_contact(session_id, npc_id)
        if isinstance(contact_row, Mapping) and is_child_record(contact_row, scen_key=scen_key):
            return True
        wr_row = db.get_world_roster_npc(session_id, binding.npc_name, include_legacy_rosters=True)
        if isinstance(wr_row, Mapping) and is_child_record(wr_row, scen_key=scen_key):
            return True
        target_low = binding.npc_name.strip().lower()
        target_id_low = npc_id.strip().lower()
        for row in (db.get_school_roster(session_id) or []):
            if not isinstance(row, Mapping):
                continue
            row_id = str(row.get("npc_id") or "").strip().lower()
            row_name = str(row.get("name") or "").strip().lower()
            if (row_id and row_id == target_id_low) or (row_name and row_name == target_low):
                if is_child_record(row, scen_key=scen_key):
                    return True
                break
    return False


def _seed_initial_chemistry(
    session_id: int,
    session: Mapping[str, Any],
    raw_chem: Mapping[str, Any],
    bindings: Sequence[HookCastBinding],
    *,
    is_child: bool,
    scen_key: str,
    current_day: int,
    current_minute: int,
) -> tuple[bool, str, str]:
    if not is_nsfw_scenario(scen_key):
        return False, "", ""
    # Double child fence: player check (caller flag + session + DB char row) AND target NPC check.
    if _is_child_player_safe(session_id, session, is_child):
        return False, "", ""

    binding = _resolve_binding_by_slot(bindings, raw_chem.get("target_slot_index"), default_first=True)
    if binding is None or not binding.npc_name:
        return False, "", ""
    npc_id = _canon_npc_key(binding.npc_name)
    if not npc_id:
        return False, "", ""
    if _is_child_target_npc_safe(session_id, session, binding, npc_id, scen_key):
        return False, "", ""

    raw_floor = str(raw_chem.get("stage_floor") or "S0").strip().upper()
    raw_cap = str(raw_chem.get("stage_cap") or "S1").strip().upper()
    eff_floor = raw_floor if raw_floor in _SAFE_STARTING_STAGES else "S0"
    eff_cap = raw_cap if raw_cap in _SAFE_STARTING_STAGES else "S1"
    if eff_floor == "S1":
        eff_cap = "S1"

    vibe_tag = str(raw_chem.get("vibe_tag") or "warm_tension").strip().lower() or "warm_tension"
    raw_vibe_score = raw_chem.get("vibe_score")
    if raw_vibe_score is not None and not isinstance(raw_vibe_score, bool):
        vibe_score = max(1, min(6, _coerce_int(raw_vibe_score, 3)))
    else:
        vibe_score = max(1, min(6, _VIBE_TAG_SCORES.get(vibe_tag, 3)))
    vibe_tier = _derive_vibe_tier(vibe_score)

    eff_day = max(1, _coerce_int(current_day, 1))
    eff_min = max(0, min(1439, _coerce_int(current_minute, 480)))
    block_key = resolve_schedule_block(eff_min, eff_day, scen_key)
    drive_state: dict[str, Any] = {
        "state": "neutral",
        "s0_drive": "romantic_spark",
        "day": eff_day,
        "block_key": block_key,
        "heat": 28 if eff_cap == "S1" else 16,
        "cooldown_until_block": "",
        "confession_cooldown_until_day": 0,
        "phone_prime": "none",
        "phone_prime_day": 0,
        "phone_prime_consumed": "",
        "last_bid_turn": 0,
        "stage_floor": eff_floor,
        "stage_cap": eff_cap,
        "vibe_tag": vibe_tag,
        "drive_kind": str(raw_chem.get("drive_kind") or "flirt_closeness").strip(),
        "source": "starting_hook",
    }

    db.upsert_npc_social_composure(
        session_id,
        npc_id,
        vibe_score=vibe_score,
        vibe_tier=vibe_tier,
        drive_state_json=json.dumps(drive_state),
        last_schedule_block=block_key,
        last_interaction_day=eff_day,
        last_interaction_minute=eff_min,
        turn_updated=0,
    )
    return True, binding.npc_name, eff_cap


def _resolve_session_user_ids(session_id: int, session: Mapping[str, Any]) -> list[int]:
    uids: list[int] = []
    for raw_uid in (db.get_session_members(session_id) or []):
        uid = _coerce_positive_int(raw_uid)
        if uid is not None and uid not in uids:
            uids.append(uid)
    if not uids:
        host_uid = _coerce_positive_int(session.get("host_user_id"))
        if host_uid is not None:
            uids.append(host_uid)
    return uids


def _seed_codex_or_rumor(
    session_id: int,
    session: Mapping[str, Any],
    codex_seed: Mapping[str, Any],
    tpl_vars: Mapping[str, str],
) -> tuple[bool, str, str]:
    raw_cid = str(codex_seed.get("codex_id") or "").strip()
    if raw_cid and get_folklore_entry_by_id(raw_cid) is not None:
        user_ids = _resolve_session_user_ids(session_id, session)
        if not user_ids:
            return False, "", ""
        result = db.record_folklore_codex_progress(
            user_ids,
            raw_cid,
            stage="sighted",
            session_id=session_id,
            turn_number=0,
        )
        return bool(result.get("updated")), raw_cid, "folklore_codex"

    loc_leaf = str(tpl_vars.get("location_leaf") or "").strip()
    default_name = f"Veil Rumor: {loc_leaf}" if loc_leaf else "Veil Rumor: Unexplained Sighting"
    rumor_name = _render_template(str(codex_seed.get("title") or default_name), tpl_vars)
    rumor_desc = _render_template(
        str(
            codex_seed.get("clue_summary")
            or codex_seed.get("summary")
            or "Unverified local accounts describe subtle disturbances after dusk."
        ),
        tpl_vars,
    )
    if not rumor_name or not rumor_desc:
        return False, "", ""

    existing = db.get_lorebook_entity(session_id, rumor_name)
    if existing is None:
        db.upsert_lorebook_entity(
            session_id,
            "lore",
            rumor_name,
            description=rumor_desc,
            disposition="neutral",
            status="rumor",
        )
    return True, "", "veil_rumor"


def seed_hook_social_state(
    session: dict[str, Any],
    hook_ctx: Mapping[str, Any],
    bindings: Sequence[HookCastBinding],
    *,
    is_child: bool = False,
    scen_key: str = "",
    current_day: int = 1,
    current_minute: int = 480,
    live_threads: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Seed gated phone leads, peer gossip, explicit commitments, S0-S1 chemistry, and codex/Veil rumors."""
    summary: dict[str, Any] = {
        "sms_count": 0,
        "gossip_count": 0,
        "commitment_ids": [],
        "commitment_title": "",
        "chemistry_applied": False,
        "chemistry_target": "",
        "chemistry_stage_cap": "",
        "codex_seeded": False,
        "codex_id": "",
        "codex_mode": "",
    }
    if not isinstance(hook_ctx, Mapping):
        return summary
    session_id = _coerce_positive_int(session.get("id")) if isinstance(session, Mapping) else None
    if session_id is None:
        return summary

    eff_scen = str(scen_key or session.get("scenario") or "").strip()
    tpl_vars = _build_template_vars(session, hook_ctx, bindings, live_threads)
    social_seeds = hook_ctx.get("social_seeds") if isinstance(hook_ctx.get("social_seeds"), Mapping) else None

    if social_seeds is not None:
        phone_enabled = bool(eff_scen) and bool(is_mechanic_enabled(eff_scen, "smartphone_hub"))
        if phone_enabled:
            if social_seeds.get("phone_sms"):
                summary["sms_count"] = _seed_phone_sms(session_id, social_seeds.get("phone_sms"), bindings, tpl_vars)
            if social_seeds.get("peer_pulse"):
                summary["gossip_count"] = _seed_peer_pulse(session_id, social_seeds.get("peer_pulse"), tpl_vars)

        raw_cm = social_seeds.get("commitment")
        if isinstance(raw_cm, Mapping) and raw_cm:
            cm_ids, cm_title = _seed_commitment(
                session_id,
                session,
                hook_ctx,
                raw_cm,
                bindings,
                tpl_vars,
                scen_key=eff_scen,
                current_day=current_day,
                current_minute=current_minute,
            )
            summary["commitment_ids"] = cm_ids
            summary["commitment_title"] = cm_title

        raw_chem = social_seeds.get("initial_chemistry")
        if isinstance(raw_chem, Mapping) and raw_chem:
            applied, target_name, stage_cap = _seed_initial_chemistry(
                session_id,
                session,
                raw_chem,
                bindings,
                is_child=is_child,
                scen_key=eff_scen,
                current_day=current_day,
                current_minute=current_minute,
            )
            summary["chemistry_applied"] = applied
            summary["chemistry_target"] = target_name
            summary["chemistry_stage_cap"] = stage_cap

    codex_seed = hook_ctx.get("codex_seed")
    if isinstance(codex_seed, Mapping) and codex_seed:
        seeded, codex_id, codex_mode = _seed_codex_or_rumor(session_id, session, codex_seed, tpl_vars)
        summary["codex_seeded"] = seeded
        summary["codex_id"] = codex_id
        summary["codex_mode"] = codex_mode

    return summary


__all__ = ["seed_hook_social_state"]
