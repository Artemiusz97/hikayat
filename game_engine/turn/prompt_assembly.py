from __future__ import annotations

from contextlib import nullcontext
import hashlib
import re
import time
from typing import Any, Mapping, Sequence
import db
from db import adb
import game_engine
import llm_client
from config import LLM_PASS2_TIMEOUT, LLM_STREAM_TOTAL_DEADLINE
from game_engine.core import uses_nsfw_model
from game_engine.prompts.narration_contract import (
    resolve_protagonist_voice,
    resolve_style_and_pacing,
)
from mechanics.combat import is_in_combat
from mechanics.narrative import build_choice_focus_directive, classify_turn_beat
from mechanics.social.conversation.overhear import (
    eligible_overhear_npcs,
    is_explicit_overhear_action,
    select_ambient_overhear_beat,
)
from .generation import log
from .phase_state import PreTurnState, PromptAssemblyState
from models.llm_schemas import DeterministicCombatNarration, DeterministicTurnNarration


def _is_staged_merchant_npc(npc: object) -> bool:
    if not isinstance(npc, dict):
        return False
    if game_engine.is_merchant_character(npc):
        return True
    if npc.get("merchant_archetypes") or str(npc.get("origin") or "").lower() == "roaming_merchant":
        return True
    b_info = npc.get("basic_info")
    return bool(isinstance(b_info, dict) and b_info.get("merchant_archetypes"))


def _build_staged_merchant_cue(scene_npcs: list | None) -> str:
    names = [
        game_engine._get_npc_name(n)
        for n in (scene_npcs or [])
        if _is_staged_merchant_npc(n) and game_engine._get_npc_name(n)
    ]
    if not names:
        return ""
    unique_names = ", ".join(dict.fromkeys(names))
    return (
        f"\n[MERCHANT ON-SITE ({unique_names})]: A dedicated UI Shop button handles browsing/buying/selling—"
        "do NOT generate skill-check choices for basic shopping or invent extra roadside merchants.\n"
    )


def _format_prose_name_list(names: list[str]) -> str:
    cleaned = [str(n).strip() for n in (names or []) if str(n).strip()][:3]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} and {cleaned[1]}"
    return f"{cleaned[0]}, {cleaned[1]}, and {cleaned[2]}"


def build_classroom_scene_directive(acad_result: dict | None) -> str:
    """Build a compact zero-stat-leakage `[CLASSROOM_SCENE_DIRECTIVE]` (or study cue) from an academic result."""
    if not isinstance(acad_result, dict) or not acad_result.get("ok"):
        return ""
    kind = str(acad_result.get("kind") or ("study" if "study_pts_gained" in acad_result and "subject" not in acad_result else "class")).strip().lower()
    if kind == "study":
        raw_loc = str(acad_result.get("location_name") or "a quiet study table").strip()
        clean_loc = raw_loc.split("➔")[-1].strip() or "the quiet study area"
        chk = acad_result.get("check_result") if isinstance(acad_result.get("check_result"), dict) else {}
        tier = str(chk.get("tier") or "success").strip().lower()
        if tier == "crit_success":
            mood = "sharp insight clicks effortlessly together while reviewing notes"
        elif tier == "success":
            mood = "steady, quiet focus carries the study session forward"
        else:
            mood = "heavy concentration pays off slowly despite scattered thoughts"
        return (
            f"\n[CLASSROOM_SCENE_DIRECTIVE]: Focused independent study at {clean_loc}; {mood}. "
            "Keep prose grounded and atmospheric with zero numerical scores, grades, or stat references.\n"
        )

    effort = str(acad_result.get("effort") or "regular").strip().lower()
    teacher = str(acad_result.get("teacher_name") or "the homeroom teacher").strip()
    subject = str(acad_result.get("subject") or "the scheduled lesson").strip()
    classmates_list = [str(n).strip() for n in (acad_result.get("present_classmates") or []) if str(n).strip()][:3]
    classmates_str = _format_prose_name_list(classmates_list)
    peer_clause = f" Present classmates nearby include {classmates_str}." if classmates_str else ""
    slot_phrase = "morning" if str(acad_result.get("session_slot") or "morning") in ("1", "morning") else "afternoon"

    if effort == "excused":
        return (
            f"\n[CLASSROOM_SCENE_DIRECTIVE]: Excused absence for {subject} taught by {teacher}.{peer_clause} "
            f"The {slot_phrase} period passes quietly off the seating chart on official grounds, ending as the {slot_phrase} dismissal bell rings.\n"
        )

    if acad_result.get("is_late"):
        arrival_phrase = "rushed, late arrival slipping in after the opening bell"
    elif acad_result.get("needs_travel"):
        arrival_phrase = "hurried transit from off-campus, sliding into a seat just before the bell settles"
    else:
        arrival_phrase = "punctual arrival settled cleanly before the lesson begins"

    effort_moods = {
        "extra": "deeply attentive, leaning in with earnest effort and careful notes",
        "regular": "steady, composed participation keeping pace with the lecture",
        "daydream": "quietly daydreaming by the window, letting mind and body rest through the lecture",
    }
    mood_phrase = effort_moods.get(effort, effort_moods["regular"])
    return (
        f"\n[CLASSROOM_SCENE_DIRECTIVE]: {subject} led by {teacher}; {arrival_phrase}.{peer_clause} "
        f"Effort mood: {mood_phrase}. Wrap up the scene naturally as the {slot_phrase} dismissal bell rings. "
        "Describe concrete classroom moments matching the active narrative style — never cite grades, points, timers, stats, or mechanics.\n"
    )


_Z3_SOCIAL_FORBIDDEN_RE = re.compile(
    r"\b(?:S[0-6]|DC|wants_romance|lustful|afterglow|s0_drive|social_s0|"
    r"warm_wrapup|cold_shoulder|focus_on_road|walked_away|active_steered_hook|"
    r"all_talk_tease|hook_type|vibe_tier|vibe_score|energy_band|"
    r"provocative_voice_level|topic_stale|liked_topic|disliked_topic|mutual_tie|"
    r"sunny_clear|breeze_mild|fog_overcast|rain_storms|snow_cold)\b"
    r"|\b\d+(?:\.\d+)?%?",
    re.IGNORECASE,
)

_WEATHER_PROSE_LABELS: dict[str, str] = {
    "sunny_clear": "sunny and clear weather",
    "breeze_mild": "mild breezy days",
    "fog_overcast": "foggy overcast skies",
    "rain_storms": "rain and storms",
    "snow_cold": "snow and crisp cold weather",
}

_SEASON_PROSE_LABELS: dict[str, str] = {
    "spring": "spring",
    "summer": "summer",
    "autumn": "autumn",
    "winter": "winter",
}


def _sanitize_zone3_social_text(raw: Any) -> str:
    cleaned = _Z3_SOCIAL_FORBIDDEN_RE.sub("", str(raw or ""))
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" :-,;.")
    return cleaned


def _lookup_casefold(mapping: Mapping[str, Any] | None, name: str, default: Any = None) -> Any:
    if not isinstance(mapping, Mapping) or not name:
        return default
    if name in mapping:
        return mapping[name]
    low = name.strip().lower()
    for k, v in mapping.items():
        if str(k).strip().lower() == low:
            return v
    return default


def _build_seasonal_taste_fact_line(
    npc_label: str,
    profile: Any,
    *,
    weather_arch: str,
    season_key: str,
    active_fest_keys: set[str],
    active_fest_titles: list[str],
    force_include: bool,
) -> str:
    from mechanics.characters.traits import map_weather_to_group

    cur_w_grp = map_weather_to_group(weather_arch) if weather_arch else ""
    cur_season = str(season_key or "").strip().lower()
    liked_ws = [str(x).strip().lower() for x in (getattr(profile, "liked_weathers", ()) or ()) if str(x).strip()]
    if not liked_ws and str(getattr(profile, "liked_weather", "") or "").strip():
        liked_ws = [str(getattr(profile, "liked_weather")).strip().lower()]
    disliked_ws = [str(x).strip().lower() for x in (getattr(profile, "disliked_weathers", ()) or ()) if str(x).strip()]
    if not disliked_ws and str(getattr(profile, "disliked_weather", "") or "").strip():
        disliked_ws = [str(getattr(profile, "disliked_weather")).strip().lower()]
    liked_ss = [str(x).strip().lower() for x in (getattr(profile, "liked_seasons", ()) or ()) if str(x).strip()]
    if not liked_ss and str(getattr(profile, "liked_season", "") or "").strip():
        liked_ss = [str(getattr(profile, "liked_season")).strip().lower()]
    disliked_ss = [str(x).strip().lower() for x in (getattr(profile, "disliked_seasons", ()) or ()) if str(x).strip()]
    if not disliked_ss and str(getattr(profile, "disliked_season", "") or "").strip():
        disliked_ss = [str(getattr(profile, "disliked_season")).strip().lower()]
    fav_fest_key = str(getattr(profile, "favorite_festival", "") or "").strip().lower()
    fav_fest_title = _sanitize_zone3_social_text(getattr(profile, "favorite_festival_title", "") or "")

    relevant = force_include or bool(
        (cur_w_grp and cur_w_grp in (set(liked_ws) | set(disliked_ws)))
        or (cur_season and cur_season in (set(liked_ss) | set(disliked_ss)))
        or (fav_fest_key and fav_fest_key in active_fest_keys)
        or (fav_fest_title and any(fav_fest_title.lower() in t.lower() for t in active_fest_titles))
    )
    if not relevant:
        return ""

    facts: list[str] = []
    _lw_prose = [_WEATHER_PROSE_LABELS[w] for w in liked_ws if w in _WEATHER_PROSE_LABELS]
    if _lw_prose:
        facts.append("genuinely enjoys " + " and ".join(_lw_prose))
    _dw_prose = [_WEATHER_PROSE_LABELS[w] for w in disliked_ws if w in _WEATHER_PROSE_LABELS]
    if _dw_prose:
        facts.append("dislikes " + " and ".join(_dw_prose))
    _ls_prose = [_SEASON_PROSE_LABELS[s] for s in liked_ss if s in _SEASON_PROSE_LABELS]
    if _ls_prose:
        facts.append("favors " + " and ".join(_ls_prose))
    _ds_prose = [_SEASON_PROSE_LABELS[s] for s in disliked_ss if s in _SEASON_PROSE_LABELS]
    if _ds_prose:
        facts.append("feels drained by " + " and ".join(_ds_prose))
    if fav_fest_title:
        facts.append(f"loves {fav_fest_title}")
    if not facts:
        return ""
    return f"- Canonical seasonal taste for {npc_label} (never contradict in dialogue): " + "; ".join(facts) + "."


def _build_steered_hook_line(
    npc_label: str,
    hook: Mapping[str, Any],
    *,
    allow_provocative: bool,
) -> str:
    h_type = str(hook.get("hook_type") or "").strip().lower()
    h_label = _sanitize_zone3_social_text(hook.get("label") or "")
    if not h_label:
        return ""
    if h_type == "provocative":
        if not allow_provocative:
            return ""
        return (
            f"- Steered opening for {npc_label}: work {h_label} smoothly into their reply "
            "to test the player's nerve and leave room to volley back."
        )
    if h_type == "hobby":
        return (
            f"- Steered opening for {npc_label}: naturally bring up their pastime ({h_label}) "
            "and leave an inviting opening for the player to catch the pass."
        )
    if h_type == "disliked_topic":
        return (
            f"- Steered opening for {npc_label}: share a light gripe about {h_label} "
            "and invite the player to weigh in."
        )
    if h_type == "mutual_tie":
        return (
            f"- Steered opening for {npc_label}: mention someone you both know ({h_label}) "
            "in passing and leave a thread to follow up on."
        )
    return (
        f"- Steered opening for {npc_label}: bring up {h_label} enthusiastically "
        "and invite the player's take."
    )


def _build_provocative_voice_line(
    npc_label: str,
    profile: Any,
    *,
    is_nsfw: bool,
    allows_flirt: bool,
    effective_privacy: str,
) -> str:
    prov_tags = {
        str(t).strip().lower()
        for t in (getattr(profile, "provocative_tags", ()) or ())
        if str(t).strip()
    }
    if not prov_tags:
        return ""

    if not is_nsfw:
        if "candid" in prov_tags:
            return (
                f"- Voice tone for {npc_label}: plainspoken, blunt candor — direct, honest, "
                "and unvarnished in everyday conversation, without coyness or sugarcoating."
            )
        return ""

    if not allows_flirt:
        return ""

    prov_level = int(getattr(profile, "provocative_voice_level", 0) or 0)
    if prov_level <= 0:
        return ""

    has_public_thrill = bool(getattr(profile, "has_public_thrill", False))
    priv = str(effective_privacy or "public").strip().lower()
    if prov_level >= 3:
        cadence_desc = (
            "regularly weaves unsolicited risqué observations and frank sensual candor into everyday banter, "
            "openly flirting and testing boundaries in normal conversation"
        )
    elif prov_level == 2:
        cadence_desc = (
            "leans into confident teasing, playful banter, and occasional provocative remarks aimed at testing the player's nerve"
        )
    else:
        cadence_desc = (
            "uses blunt, direct, unvarnished phrasing with occasional salty or earthy remarks, "
            "speaking plainspokenly without coyness"
        )

    if priv == "public" and not ("shameless" in prov_tags and has_public_thrill):
        privacy_desc = (
            "Because others may be within earshot, keep the edge in cheeky innuendo, brazen double entendres, "
            "and casual saltiness rather than explicit monologue."
        )
    else:
        privacy_desc = (
            "With true privacy secured, speak with unfiltered candor — openly lewd, provocative, "
            "and unrestrained remarks flow naturally at their usual cadence."
        )

    line = f"- Voice tone for {npc_label}: {cadence_desc}. {privacy_desc}"
    contrast_arch = str(getattr(profile, "contrast_archetype", "") or "").strip().lower()
    openness = str(getattr(profile, "openness_tier", "") or "").strip().lower()
    if contrast_arch == "all_talk_tease" or ("provocateur" in prov_tags and openness == "prude"):
        line += (
            f" Underneath the big talk, {npc_label} is all bluff — if the player calls their bluff with a bold "
            "or flirty comeback, let them turn visibly flustered and blushing."
        )
    return line


def build_zone3_social_directives(
    session: Mapping[str, Any] | None,
    partners: Sequence[str] | None,
    profiles: Mapping[str, Any] | None,
    turn_social_meta: Mapping[str, Any] | None = None,
) -> str:
    """Build strictly Zone-3 natural-prose social directives with zero raw numbers, DCs, or internal enums."""
    from content.scenario_data import is_nsfw_scenario as _is_nsfw_z3
    from mechanics.characters.rosters.origin_mode import is_child_player_profile
    from mechanics.characters.rosters.roster_tags import is_child_record

    sess = dict(session) if isinstance(session, Mapping) else {}
    meta = dict(turn_social_meta) if isinstance(turn_social_meta, Mapping) else {}
    prof_map = dict(profiles) if isinstance(profiles, Mapping) else {}
    clean_partners = [str(p).strip() for p in (partners or ()) if str(p).strip()]

    has_child_block = bool(meta.get("has_child_romance_block") or sess.get("_has_child_romance_block"))
    player_char = meta.get("player_char") if isinstance(meta.get("player_char"), Mapping) else None
    is_child_player = is_child_player_profile(sess, player_char)
    scen_key = str(sess.get("scenario") or "").strip()
    eff_is_nsfw = (
        False
        if (has_child_block or is_child_player)
        else (bool(_is_nsfw_z3(scen_key)) if scen_key else bool(meta.get("is_nsfw")))
    )
    eff_privacy = str(meta.get("effective_privacy") or "public").strip().lower()
    if eff_privacy not in ("public", "discreet", "private"):
        eff_privacy = "public"

    comp_states_map = meta.get("composure_states") if isinstance(meta.get("composure_states"), Mapping) else {}
    vibe_tiers_map = meta.get("vibe_tiers") if isinstance(meta.get("vibe_tiers"), Mapping) else {}
    flirt_map = meta.get("allows_flirt_by_npc") if isinstance(meta.get("allows_flirt_by_npc"), Mapping) else {}
    records_map = meta.get("partner_records") if isinstance(meta.get("partner_records"), Mapping) else {}
    hooks_map = meta.get("active_steered_hooks") if isinstance(meta.get("active_steered_hooks"), Mapping) else {}
    sess_drives = sess.get("npc_drives") if isinstance(sess.get("npc_drives"), Mapping) else {}

    weather_arch = str(meta.get("weather_archetype") or "").strip().lower()
    season_key = str(meta.get("season") or "").strip().lower()
    active_fest_keys = {str(k).strip().lower() for k in (meta.get("active_festival_keys") or ()) if str(k).strip()}
    active_fest_titles = [
        _sanitize_zone3_social_text(t)
        for t in (meta.get("active_festival_titles") or ())
        if _sanitize_zone3_social_text(t)
    ]
    force_seasonal = bool(meta.get("include_seasonal_facts") or meta.get("seasonal_topic_active"))

    lines: list[str] = []

    for p_name in clean_partners:
        safe_p = _sanitize_zone3_social_text(p_name) or "They"
        prof = _lookup_casefold(prof_map, p_name)
        comp_state = str(_lookup_casefold(comp_states_map, p_name, "") or "").strip().lower()
        vibe_tier = str(_lookup_casefold(vibe_tiers_map, p_name, "casual") or "casual").strip().lower()
        rec = _lookup_casefold(records_map, p_name)
        if not comp_state and isinstance(rec, Mapping):
            comp_state = str(rec.get("composure_state") or "").strip().lower()
        clear_req = bool(isinstance(rec, Mapping) and int(rec.get("clear_the_air_required") or 0) == 1)

        if comp_state == "warm_wrapup":
            if vibe_tier in ("warm", "clicking"):
                lines.append(
                    f"- Warm wind-down for {safe_p}: they stay in the room and naturally wind down casual chatter on a friendly note "
                    "(e.g., losing track of time and suggesting catching up later), while keeping lingering romantic warmth open."
                )
            else:
                lines.append(
                    f"- Warm wind-down for {safe_p}: they stay nearby and gently wind down casual conversation on a friendly note, "
                    "suggesting catching up again later."
                )

        if prof is not None:
            s_line = _build_seasonal_taste_fact_line(
                safe_p,
                prof,
                weather_arch=weather_arch,
                season_key=season_key,
                active_fest_keys=active_fest_keys,
                active_fest_titles=active_fest_titles,
                force_include=force_seasonal,
            )
            if s_line:
                lines.append(s_line)

        anom_tag = str(getattr(prof, "anomalous_tag", "") or "").strip().lower() if prof is not None else ""
        is_child_npc = bool(isinstance(rec, Mapping) and is_child_record(dict(rec), scen_key=scen_key or "fantasy"))
        explicit_flirt = _lookup_casefold(flirt_map, p_name, None)
        can_flirt_here = bool(
            not has_child_block
            and not is_child_player
            and not is_child_npc
            and not clear_req
            and anom_tag not in ("anomaly", "anomaly_entity")
            and comp_state not in ("cold_shoulder", "walked_away", "focus_on_road")
            and (True if explicit_flirt is None else bool(explicit_flirt))
        )

        hook = _lookup_casefold(hooks_map, p_name)
        if not isinstance(hook, Mapping):
            drv = _lookup_casefold(sess_drives, p_name)
            if isinstance(drv, Mapping) and isinstance(drv.get("active_steered_hook"), Mapping):
                hook = drv["active_steered_hook"]
        if isinstance(hook, Mapping) and comp_state not in ("cold_shoulder", "walked_away", "focus_on_road"):
            h_line = _build_steered_hook_line(
                safe_p,
                hook,
                allow_provocative=bool(eff_is_nsfw and can_flirt_here),
            )
            if h_line:
                lines.append(h_line)

        _z3_phys = (sess.get("_physical_state") or sess.get("physical_state") or {}) if isinstance(sess, Mapping) else {}
        _z3_flow = _z3_phys.get("intimacy_flow") if isinstance(_z3_phys, Mapping) and isinstance(_z3_phys.get("intimacy_flow"), Mapping) else {}
        _z3_stage = str(_z3_flow.get("stage") or "").strip().upper()
        _z3_exc_active = bool((_z3_phys.get("excitement") or {}).get("active")) if isinstance(_z3_phys, Mapping) and isinstance(_z3_phys.get("excitement"), Mapping) else False
        _in_active_s3_s5 = _z3_stage in ("S3", "S4", "S5") or _z3_exc_active
        if prof is not None and not _in_active_s3_s5 and not is_child_npc and not is_child_player and anom_tag not in ("anomaly", "anomaly_entity") and not clear_req and comp_state not in ("cold_shoulder", "walked_away", "focus_on_road"):
            v_line = _build_provocative_voice_line(
                safe_p,
                prof,
                is_nsfw=eff_is_nsfw,
                allows_flirt=can_flirt_here,
                effective_privacy=eff_privacy,
            )
            if v_line:
                lines.append(v_line)

        if not _in_active_s3_s5 and anom_tag not in ("anomaly", "anomaly_entity"):
            stature_line = _build_npc_stature_cue_line(
                safe_p,
                p_name,
                rec=rec if isinstance(rec, Mapping) else None,
                session=sess,
                scen_key=scen_key,
            )
            if stature_line:
                lines.append(stature_line)

    _z3_phys_pl = (sess.get("_physical_state") or sess.get("physical_state") or {}) if isinstance(sess, Mapping) else {}
    _z3_flow_pl = _z3_phys_pl.get("intimacy_flow") if isinstance(_z3_phys_pl, Mapping) and isinstance(_z3_phys_pl.get("intimacy_flow"), Mapping) else {}
    _z3_in_intimate = str(_z3_flow_pl.get("stage") or "").strip().upper() in ("S3", "S4", "S5") or (
        bool((_z3_phys_pl.get("excitement") or {}).get("active"))
        if isinstance(_z3_phys_pl, Mapping) and isinstance(_z3_phys_pl.get("excitement"), Mapping)
        else False
    )
    if not _z3_in_intimate:
        _pl_char_z3 = meta.get("acting_char") if isinstance(meta.get("acting_char"), Mapping) else None
        if _pl_char_z3 is None and isinstance(sess, Mapping):
            _pl_list_z3 = sess.get("party") or sess.get("players")
            if isinstance(_pl_list_z3, list) and _pl_list_z3:
                _p0_z3 = _pl_list_z3[0]
                _pl_char_z3 = _p0_z3[0] if isinstance(_p0_z3, (list, tuple)) and _p0_z3 and isinstance(_p0_z3[0], Mapping) else (_p0_z3 if isinstance(_p0_z3, Mapping) else None)
        if _pl_char_z3 is None and isinstance(meta.get("party"), list) and meta["party"]:
            _pm0 = meta["party"][0]
            _pl_char_z3 = _pm0[0] if isinstance(_pm0, (list, tuple)) and _pm0 and isinstance(_pm0[0], Mapping) else (_pm0 if isinstance(_pm0, Mapping) else None)
        if isinstance(_pl_char_z3, Mapping):
            _apt_z3_line = _build_player_non_combat_aptitude_cue_line(
                _pl_char_z3,
                _pl_char_z3.get("equipped_items") or _pl_char_z3.get("inventory"),
                scen_key,
            )
            if _apt_z3_line:
                lines.append(_apt_z3_line)

    brushoffs = list(meta.get("_social_brushoff_npcs") or ())
    if brushoffs:
        b_names = _format_prose_name_list([_sanitize_zone3_social_text(n) for n in brushoffs if _sanitize_zone3_social_text(n)])
        if b_names:
            lines.append(
                f"- Polite breather for {b_names}: gently reiterate they need a short breather before picking casual chatter back up, "
                "staying polite rather than snapping."
            )

    if bool(meta.get("topic_stale")):
        lines.append(
            "- Conversation pacing: the exchange has been circling the same ground; show light restlessness or gentle teasing "
            "and naturally invite a fresh topic."
        )

    chime_ins = list(meta.get("_group_chime_in_npcs") or ())
    if chime_ins:
        c_names = _format_prose_name_list([_sanitize_zone3_social_text(n) for n in chime_ins if _sanitize_zone3_social_text(n)])
        if c_names:
            lines.append(
                f"- Group listener chime-in ({c_names}): perk up at the subject and chime in warmly with their own take."
            )

    annoyed = list(meta.get("_group_annoyed_npcs") or ())
    if annoyed:
        a_names = _format_prose_name_list([_sanitize_zone3_social_text(n) for n in annoyed if _sanitize_zone3_social_text(n)])
        if a_names:
            lines.append(
                f"- Group listener reaction ({a_names}): show brief discomfort, dry irritation, or a quiet grimace at what was said in earshot."
            )

    dep_dirs = list(meta.get("_social_departure_directives") or ())
    for raw_dep in dep_dirs:
        dep_text = str(raw_dep).replace("[", "").replace("]", "")
        dep_text = re.sub(r"\bin\s+about\s+\d+\s*(?:minutes?|mins?)\b", "shortly", dep_text, flags=re.IGNORECASE)
        dep_text = re.sub(r"\bin\s+\d+\s*(?:minutes?|mins?)\b", "shortly", dep_text, flags=re.IGNORECASE)
        dep_text = re.sub(r"\babout\s+\d+\s*(?:minutes?|mins?)\b", "a short while", dep_text, flags=re.IGNORECASE)
        safe_dep = _sanitize_zone3_social_text(dep_text)
        if safe_dep:
            lines.append(f"- Departure cue: {safe_dep}.")

    if not lines:
        return ""
    return "[SOCIAL & VOICE DIRECTIVES]:\n" + "\n".join(lines) + "\n"


def _build_player_non_combat_aptitude_cue_line(
    char: Mapping[str, Any] | None,
    equipped_items: Any = None,
    scenario: str = "",
) -> str:
    """Emit at most one compact zero-digit Zone-3 qualitative cue for active non-combat flavor flags."""
    if not isinstance(char, Mapping) or not char:
        return ""
    try:
        from content.scenario_data import is_non_combat_scenario
        from mechanics.attributes import evaluate_attribute_passives
        from mechanics.combat.attributes import compute_effective_special_modifiers

        eq_list = [
            it for it in (equipped_items or ())
            if isinstance(it, Mapping) and (it.get("equipped") or it.get("is_equipped") or "equipped" not in it)
        ]
        spec = compute_effective_special_modifiers(char, eq_list)
        eff_st = spec.get("effective") or {}
        base_st = char.get("_base_stats") if isinstance(char.get("_base_stats"), Mapping) else (spec.get("base") or {})
        nc_mods = evaluate_attribute_passives(
            eff_st,
            base_st,
            actor_role="player",
            is_non_combat=is_non_combat_scenario(str(scenario or char.get("scenario") or "")),
        ).get("non_combat_mods") or {}
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        return ""

    flag_phrases: list[tuple[str, str]] = [
        ("physical_challenge_dominance", "commanding physical ease"),
        ("mundane_labor_effortless", "effortless physical endurance"),
        ("awkward_scene_disengage", "graceful exits from tense moments"),
        ("effortless_timing", "effortless timing and poise"),
        ("auto_spot_contradictions", "quick to spot contradictions"),
        ("early_mood_shift_read", "attuned to subtle mood shifts"),
        ("effortless_motive_read", "uncanny read on motives"),
        ("effortless_crowd_rapport", "natural crowd rapport"),
        ("awkward_slip_recovery", "smooth recovery from awkward slips"),
    ]
    active_phrases = [phrase for key, phrase in flag_phrases if nc_mods.get(key)][:3]
    if not active_phrases:
        return ""
    joined = ", ".join(active_phrases)
    clean = re.sub(r"\[[A-Z0-9_]*JSON\]", "", joined, flags=re.IGNORECASE)
    clean = re.sub(r"\d+", "", clean)
    clean = " ".join(clean.split())
    if not clean:
        return ""
    return f"- Player Aptitudes: {clean}."


def _build_npc_stature_cue_line(
    safe_name: str,
    raw_name: str,
    *,
    rec: Mapping[str, Any] | None = None,
    session: Mapping[str, Any] | None = None,
    scen_key: str = "",
) -> str:
    """Emit a compact Zone-3 qualitative NPC stature cue with zero digits or JSON tags.

    Respects `hidden_level_masked` cover masking until `secret_revealed` is true.
    """
    from mechanics.attributes import build_qualitative_actor_cue
    from mechanics.social.conversation.social_profile import resolve_npc_intrinsic_profile_safe

    npc_rec: dict[str, Any] = dict(rec) if isinstance(rec, Mapping) else {}
    if not npc_rec and isinstance(session, Mapping):
        raw_low = str(raw_name or "").strip().lower()
        for cand in (session.get("current_npcs") or session.get("npcs_present") or ()):
            if isinstance(cand, Mapping) and str(cand.get("name") or "").strip().lower() == raw_low:
                npc_rec = dict(cand)
                break
    if not npc_rec.get("name"):
        npc_rec["name"] = raw_name

    intr_prof = resolve_npc_intrinsic_profile_safe(npc_rec, session=session, scenario=scen_key)
    binfo = npc_rec.get("basic_info") if isinstance(npc_rec.get("basic_info"), Mapping) else {}
    secret_rev = bool(npc_rec.get("secret_revealed") or binfo.get("secret_revealed"))
    use_cover = bool(intr_prof.get("hidden_level_masked") and not secret_rev)
    shown_stats = (intr_prof.get("cover_stats") if use_cover else None) or intr_prof.get("stats") or {}
    shown_level = int((intr_prof.get("cover_level") if use_cover else None) or intr_prof.get("intrinsic_level") or 1)
    role_label = str(npc_rec.get("role") or binfo.get("role") or "").strip()
    raw_cue = build_qualitative_actor_cue(
        shown_stats,
        shown_level,
        is_player=False,
        role_label=role_label,
    )
    clean_cue = _sanitize_zone3_social_text(raw_cue)
    clean_cue = re.sub(r"\[[A-Z0-9_]*JSON\]", "", clean_cue, flags=re.IGNORECASE)
    clean_cue = re.sub(r"\d+", "", clean_cue)
    clean_cue = " ".join(clean_cue.split())
    if not clean_cue:
        return ""
    return f"- Presence ({safe_name}): {clean_cue}"


def _strip_digits_for_combat_prose(raw: Any, fallback: str = "") -> str:
    """Strip raw numeric stat tokens, alphanumeric digits, `%`, and internal JSON tags for Zone-3 combat prose."""
    text = str(raw or "").strip()
    text = re.sub(r"\[(?:ITEM_JSON|GEAR_JSON|SPELLBOOK_JSON|CONSUMABLE_JSON)\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\d+(?:\.\d+)?%?", "", text)
    text = text.replace("%", "")
    text = re.sub(r"\b(?:HP|MP|DC|INIT|DMG|GOLD)\b", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).strip(" :-,;.")
    return text or fallback


def _match_action_for_party_char(
    char: Mapping[str, Any],
    actions: Sequence[Any] | None,
    *,
    single_party: bool,
) -> Mapping[str, Any] | None:
    """Find the matching turn action dict for a party character."""
    if not actions:
        return None
    char_uid = char.get("user_id")
    char_id = char.get("id")
    char_name = str(char.get("name") or "").strip().lower()
    for act in actions:
        if not isinstance(act, Mapping):
            continue
        if char_uid is not None and act.get("user_id") is not None:
            try:
                if int(act["user_id"]) == int(char_uid):
                    return act
            except (TypeError, ValueError):
                pass
        if char_id is not None and act.get("character_id") is not None:
            try:
                if int(act["character_id"]) == int(char_id):
                    return act
            except (TypeError, ValueError):
                pass
        act_cname = str(act.get("character_name") or act.get("actor_name") or "").strip().lower()
        if char_name and act_cname and char_name == act_cname:
            return act
    if single_party:
        for act in actions:
            if isinstance(act, Mapping):
                return act
    return None


def build_zone3_magic_and_consumable_cues(
    session: Mapping[str, Any] | None,
    party: Sequence[Any] | None,
    actions: Sequence[Any] | None = None,
    current_npcs: Sequence[Any] | None = None,
) -> str:
    """Build volatile Zone-3 qualitative magic and consumable cues without digits, stats, or JSON tags."""
    from game_engine.prompts.context import (
        format_magic_context_cues,
        format_qualitative_consumable_cues,
    )
    from mechanics.magic.spells import canonicalize_spell_id, get_actor_spell, get_spell

    party_entries = list(party or ())
    if not party_entries and isinstance(session, Mapping) and isinstance(session.get("party"), (list, tuple)):
        party_entries = list(session["party"])

    cue_lines: list[str] = []
    seen_lines: set[str] = set()
    single_party = len(party_entries) == 1

    for idx, entry in enumerate(party_entries):
        char = entry[0] if isinstance(entry, (tuple, list)) and entry else entry
        if not isinstance(char, Mapping):
            continue
        eq_inv = (
            entry[1]
            if isinstance(entry, (tuple, list)) and len(entry) > 1 and isinstance(entry[1], list)
            else (char.get("inventory") if isinstance(char.get("inventory"), list) else None)
        )
        matched_act = _match_action_for_party_char(char, actions, single_party=single_party)
        active_spell: Mapping[str, Any] | None = None
        active_cm = "standard"
        active_imbue: str | None = None
        if isinstance(matched_act, Mapping):
            active_cm = str(matched_act.get("cast_mode") or "standard").strip().lower() or "standard"
            raw_imbue = matched_act.get("imbue_element")
            active_imbue = str(raw_imbue).strip().lower() if raw_imbue else None
            raw_sid = str(matched_act.get("spell_id") or "").strip()
            if raw_sid:
                canon_sid = canonicalize_spell_id(raw_sid)
                raw_sp = char.get("skill_progress")
                sp_prog = raw_sp if isinstance(raw_sp, Mapping) else {}
                proc_map = session.get("procedural_spells") if isinstance(session, Mapping) and isinstance(session.get("procedural_spells"), Mapping) else {}
                active_spell = (
                    get_actor_spell(canon_sid, sp_prog)
                    or get_spell(canon_sid)
                    or get_spell(raw_sid)
                    or (proc_map.get(canon_sid) if isinstance(proc_map.get(canon_sid), Mapping) else None)
                    or (proc_map.get(raw_sid) if isinstance(proc_map.get(raw_sid), Mapping) else None)
                    or (matched_act.get("spell") if isinstance(matched_act.get("spell"), Mapping) else None)
                )
        magic_cue = format_magic_context_cues(
            char,
            session=session,
            inventory=eq_inv,
            spell=active_spell,
            cast_mode=active_cm,
            imbued_element=active_imbue,
        )
        if magic_cue and magic_cue not in seen_lines:
            seen_lines.add(magic_cue)
            cue_lines.append(magic_cue)

        cons_cue = format_qualitative_consumable_cues(char, current_npcs if idx == 0 else None)
        if cons_cue and cons_cue not in seen_lines:
            seen_lines.add(cons_cue)
            cue_lines.append(cons_cue)

    if not party_entries and current_npcs:
        npc_cons_cue = format_qualitative_consumable_cues(None, current_npcs)
        if npc_cons_cue and npc_cons_cue not in seen_lines:
            seen_lines.add(npc_cons_cue)
            cue_lines.append(npc_cons_cue)

    if not cue_lines:
        return ""
    return "[ACTIVE MAGIC & CONSUMABLE CUES]:\n" + "\n".join(cue_lines)


def _build_combat_victory_quest_payoff_directive(
    session: dict,
    combat_report: Mapping[str, Any] | None,
    *,
    present_npc_names: Sequence[str] = (),
    existing_directive_note: str = "",
    actions: Sequence[Any] | None = None,
    preloaded_quest_data: Mapping[str, Any] | None = None,
    allow_db_fallback: bool = True,
) -> str:
    """Read-only pre-narration payoff for quest encounters (`resolve_quest_combat_outcome` remains sole DB mutator)."""
    if not isinstance(session, dict) or not isinstance(combat_report, Mapping):
        return ""
    outcome = str(combat_report.get("outcome") or "").strip().lower()
    if outcome not in ("victory", "parley_resolved"):
        return ""
    from mechanics.combat.simulation_room import is_session_in_combat_sim
    from mechanics.intimacy.desire_room import is_session_in_desire_room
    from game_engine.quests.story_director import (
        build_bounty_closure_payoff_directive,
        build_chapter_wrap_up_payoff_directive,
        build_quest_beat_payoff_directive,
        build_quest_closure_payoff_directive,
        resolve_genre_tone_bucket,
        resolve_story_director_scene_gate,
    )
    from mechanics.narrative.quests.prologue_compiler import is_prologue_quest

    if (
        is_session_in_combat_sim(session)
        or is_session_in_desire_room(session)
        or resolve_story_director_scene_gate(session, actions) == "suppressed"
    ):
        return ""
    for tag in ("[QUEST CLOSURE PAYOFF]", "[CHAPTER WRAP-UP PAYOFF]", "[BOUNTY CLOSURE PAYOFF]"):
        if tag in (existing_directive_note or ""):
            return ""
    q_enc = session.get("_active_quest_encounter")
    if not isinstance(q_enc, Mapping):
        return ""
    sid = int(session.get("id") or 0)
    qid = str(q_enc.get("quest_id") or "").strip()
    if not sid or not qid:
        return ""
    if isinstance(preloaded_quest_data, Mapping):
        q = preloaded_quest_data.get("quest")
        dos = preloaded_quest_data.get("dossier")
        cur_ch = int(preloaded_quest_data.get("current_chapter") or session.get("current_chapter") or 1)
    elif allow_db_fallback:
        q = db.get_quest_by_id(sid, qid)
        dos = db.get_quest_dossier(sid, qid)
        cur_ch = int(session.get("current_chapter") or db.get_session_chapter(sid) or 1)
    else:
        return ""
    if not isinstance(q, dict) or str(q.get("status") or "Active") != "Active" or not isinstance(dos, dict):
        return ""

    is_climax_boss = bool(q_enc.get("is_climax_boss"))
    lead_id = str(q_enc.get("lead_id") or "").strip()
    matched_lead: Mapping[str, Any] | None = None
    if not is_climax_boss:
        for ld in (dos.get("leads_graph") or ()):
            if not isinstance(ld, Mapping):
                continue
            if not ld.get("encounter_roster"):
                continue
            if not lead_id or str(ld.get("lead_id") or "").strip() == lead_id:
                matched_lead = ld
                break
        if matched_lead is None:
            return ""

    raw_tags = session.get("custom_tags")
    tags = list(raw_tags) if isinstance(raw_tags, (list, tuple)) else None
    tone_bucket = resolve_genre_tone_bucket(str(session.get("scenario") or "fantasy"), tags)
    climax = dos.get("climax_spec") if isinstance(dos.get("climax_spec"), dict) else {}
    q_title = str(q.get("title") or "Quest")
    fallout = str(climax.get("climax_fallout_hook") or "").strip()
    is_story = bool(q.get("is_story_quest") or q.get("quest_type") in ("Story Quest", "Main Quest"))
    is_pro = is_prologue_quest(dos) or is_prologue_quest(q)
    turn_in_mode = str(((dos.get("turn_in_rules") or {}) if isinstance(dos.get("turn_in_rules"), Mapping) else {}).get("mode") or "")

    if not is_climax_boss and matched_lead is not None:
        other_open_leads = any(
            isinstance(ld, Mapping)
            and ld is not matched_lead
            and not ld.get("roster_cleared")
            and str(ld.get("status") or "").lower() not in ("completed", "bypassed", "failed")
            for ld in (dos.get("leads_graph") or ())
        )
        incomplete_main_stages = any(
            isinstance(st, Mapping)
            and not st.get("completed")
            and str(st.get("status") or "").lower() not in ("completed", "bypassed")
            for st in (climax.get("main_stages") or ())
        )
        is_concluding_bounty = bool(
            not is_story
            and not is_pro
            and turn_in_mode == "in_field"
            and not other_open_leads
            and not incomplete_main_stages
        )
        if not is_concluding_bounty:
            if "[QUEST BEAT PAYOFF]" in (existing_directive_note or "") and q_title.lower() in (existing_directive_note or "").lower():
                return ""
            stage_label = str(
                matched_lead.get("title")
                or matched_lead.get("label")
                or matched_lead.get("lead_id")
                or "Encounter Cleared"
            )
            reveal_txt = (
                "The opposition yielded, opening a path forward."
                if outcome == "parley_resolved"
                else "The obstructing force fell, opening the way to the next lead."
            )
            next_st_lbl = ""
            for st in (climax.get("main_stages") or ()):
                if (
                    isinstance(st, Mapping)
                    and not st.get("completed")
                    and str(st.get("status") or "").lower() not in ("completed", "bypassed")
                ):
                    next_st_lbl = str(st.get("stage_label") or st.get("label") or "").strip()
                    break
            return build_quest_beat_payoff_directive(
                quest_title=q_title,
                stage_label=stage_label,
                reveal=reveal_txt,
                next_pointer=next_st_lbl,
                tone_bucket=tone_bucket,
            )

    if is_climax_boss and (is_story or is_pro):
        return build_chapter_wrap_up_payoff_directive(
            chapter=cur_ch,
            quest_title=q_title,
            outcome_kind=outcome,
            fallout_summary=fallout or "The decisive clash breaks the crisis open.",
            is_prologue=is_pro,
            tone_bucket=tone_bucket,
        )

    if not is_story and turn_in_mode == "in_field":
        client_name = str(q.get("client_npc") or "").strip()
        present_low = {str(n or "").strip().lower() for n in (present_npc_names or ())}
        return build_bounty_closure_payoff_directive(
            quest_title=q_title,
            client_name=client_name,
            client_present=bool(client_name and client_name.lower() in present_low),
            outcome_summary="The opposition yielded peacefully." if outcome == "parley_resolved" else "The opposition was defeated in the field.",
            tone_bucket=tone_bucket,
        )

    fate = (
        "The confrontation ended in a decisive truce."
        if outcome == "parley_resolved"
        else "The climax adversary fell decisively."
    )
    return build_quest_closure_payoff_directive(
        quest_title=q_title,
        fate_summary=fate,
        fallout_hook=fallout,
        tone_bucket=tone_bucket,
    )


def build_zone3_combat_terminal_directive(
    report: Mapping[str, Any] | None,
    *,
    ongoing_beats: list[str] | None = None,
) -> str:
    """Build strictly Zone-3 combat terminal narration directive with zero raw integers.

    Enforces the three-beat prose directive for `defeat_extracted` (collapse at
    `from_location`, rescue by `rescuer`, waking stabilized in triage at `to_location`).
    Never alters static Zones `Z0a`, `Z0b`, `Z1`, or `Z2`.
    """
    rep = report if isinstance(report, Mapping) else {}
    outcome = str(rep.get("outcome") or ("ongoing" if ongoing_beats else "")).strip()
    if not outcome:
        return ""

    if outcome == "defeat_extracted":
        ext = rep.get("extraction") if isinstance(rep.get("extraction"), Mapping) else {}
        from_loc = _strip_digits_for_combat_prose(ext.get("from_location"), "the battlefield")
        rescuer = _strip_digits_for_combat_prose(ext.get("rescuer"), "the rescue team")
        to_loc = _strip_digits_for_combat_prose(ext.get("to_location"), "the triage station")
        return (
            "[COMBAT TERMINAL DIRECTIVE — EMERGENCY EXTRACTION]:\n"
            "Narrate the end of this fight across three sequential prose beats, with zero numeric stats, "
            "health values, costs, time figures, or enemy counterattacks after collapse, and never depict permanent death.\n"
            f"- First beat: the decisive blow and collapse that ended the fight at {from_loc}.\n"
            f"- Second beat: the emergency extraction and rescue as {rescuer} pulls the fallen protagonist clear of danger.\n"
            f"- Third beat: waking battered and stabilized in triage recovery at {to_loc}.\n"
        )

    if outcome == "victory":
        return (
            "[COMBAT TERMINAL DIRECTIVE — VICTORY]:\n"
            "All hostiles are defeated and out of the fight. Forbid enemy counterattacks or lingering attacks. "
            "Narrate the decisive finishing sequence and the quiet aftermath with zero numeric stats or damage figures.\n"
        )

    if outcome == "retreat":
        ret = rep.get("retreat") if isinstance(rep.get("retreat"), Mapping) else {}
        from_loc = _strip_digits_for_combat_prose(ret.get("from_location"), "the engagement")
        to_loc = _strip_digits_for_combat_prose(ret.get("to_location"), "nearby cover")
        return (
            "[COMBAT TERMINAL DIRECTIVE — RETREAT]:\n"
            f"The party broke contact cleanly from {from_loc} and escaped into {to_loc}. "
            "Forbid follow-up hits from slower foes and describe the urgent withdrawal with zero numeric stats.\n"
        )

    if outcome == "parley_resolved":
        return (
            "[COMBAT TERMINAL DIRECTIVE — PARLEY RESOLVED]:\n"
            "The standoff de-escalated cleanly. Hostiles lowered their weapons, yielded, or withdrew peacefully. "
            "Forbid further attacks and narrate the tense truce with zero numeric stats.\n"
        )

    if outcome == "spar_end":
        return (
            "[COMBAT TERMINAL DIRECTIVE — SPARRING HALT]:\n"
            "The non-lethal sparring bout has ended on a clean halt. Lower weapons with mutual respect and reset "
            "without lasting injury or numeric stats.\n"
        )

    if outcome == "sim_end":
        return (
            "[COMBAT TERMINAL DIRECTIVE — SIMULATION HALT]:\n"
            "The simulation halted cleanly. Dematerialize the training grid and restore the party without lasting injury "
            "or numeric stats.\n"
        )

    clean_beats = [
        _strip_digits_for_combat_prose(b)
        for b in (ongoing_beats or ())
        if _strip_digits_for_combat_prose(b)
    ]
    if not clean_beats:
        return ""
    bullet_lines = "\n".join(f"- {beat}" for beat in clean_beats)
    return (
        "[COMBAT ACTIVE DIRECTIVE]:\n"
        "Combat continues; surviving hostiles remain active and dangerous. Narrate these ordered beats "
        "with zero numeric stats, health values, or damage figures:\n"
        f"{bullet_lines}\n"
    )


_EXCLUDED_RECENT_ACTION_INTENTS: frozenset[str] = frozenset({
    "movement",
    "dialogue_exit",
    "redress",
    "pickup_item",
})


def _collect_recent_room_actions(
    actions: Sequence[Any] | None,
    session: Mapping[str, Any] | None,
    scene_loc: str,
) -> list[str]:
    """Collect non-free, non-excluded recent actions for the current room."""
    recent_room_actions: list[str] = []
    for act in (actions or ()):
        if not isinstance(act, Mapping):
            continue
        act_intent = str(act.get("intent") or "").strip().lower()
        act_sub_intent = str(act.get("sub_intent") or "").strip().lower()
        if act_intent in _EXCLUDED_RECENT_ACTION_INTENTS or act_sub_intent in _EXCLUDED_RECENT_ACTION_INTENTS:
            continue
        a_stat = str(act.get("stat") or "").strip().upper()
        if a_stat == "FREE":
            continue
        if a_stat in ("NONE", "") and not str(act.get("tier") or act.get("check") or "").strip():
            continue
        a_lbl = str(act.get("label") or act.get("action") or act.get("text") or "").strip()
        if a_lbl:
            recent_room_actions.append(a_lbl)

    hist_list = session.get("history") if isinstance(session, Mapping) and isinstance(session.get("history"), list) else []
    if hist_list:
        last_h = hist_list[-1]
        if isinstance(last_h, Mapping):
            h_loc = str(last_h.get("location") or "").strip().lower()
            s_loc = str(scene_loc or "").strip().lower()
            h_intent = str(last_h.get("intent") or "").strip().lower()
            h_sub_intent = str(last_h.get("sub_intent") or "").strip().lower()
            if (
                h_loc
                and s_loc
                and h_loc == s_loc
                and h_intent not in _EXCLUDED_RECENT_ACTION_INTENTS
                and h_sub_intent not in _EXCLUDED_RECENT_ACTION_INTENTS
            ):
                h_stat = str(last_h.get("stat") or "").strip().upper()
                h_tier = str(last_h.get("tier") or "").strip().lower()
                if h_stat != "FREE" and (
                    h_stat not in ("NONE", "")
                    or h_tier not in ("", "free", "action")
                ):
                    h_lbl = str(last_h.get("label") or last_h.get("action") or last_h.get("text") or "").strip()
                    if h_lbl:
                        recent_room_actions.append(h_lbl)
    return recent_room_actions


async def assemble_and_call_turn_llm(
    session: dict,
    party: list,
    actions: list,
    pre_state: PreTurnState,
    *,
    stream_callback=None,
) -> PromptAssemblyState:
    t_prompt_start = time.perf_counter()
    _in_aftercare_for_core = pre_state._in_aftercare_for_core
    _in_intimate_for_core = pre_state._in_intimate_for_core
    _we_snap = pre_state._we_snap
    actions_text = pre_state.actions_text
    active_quests_str = pre_state.active_quests_str
    active_recall_blocks = pre_state.active_recall_blocks
    ambush_monsters = pre_state.ambush_monsters
    ambush_triggered = pre_state.ambush_triggered
    budget = pre_state.budget
    caseboard_block = pre_state.caseboard_block
    cast_plan = pre_state.cast_plan
    dialogue_prompt_block = pre_state.dialogue_prompt_block
    directive_note = pre_state.directive_note
    effective_location = pre_state.effective_location
    fow_dossier_block = pre_state.fow_dossier_block
    has_exited_convo = pre_state.has_exited_convo
    hist_text = pre_state.hist_text
    mode = pre_state.mode
    new_partners = pre_state.new_partners
    phys_prompt_block = pre_state.phys_prompt_block
    import game_engine.prompts.prompt_layout as prompt_layout
    raw_scene_ctx = pre_state.raw_scene_ctx
    scene_loc = pre_state.scene_loc
    scene_npcs_for_prompt = pre_state.scene_npcs_for_prompt
    simultaneity_note = pre_state.simultaneity_note
    stage_info = pre_state.stage_info
    time_prompt_block = pre_state.time_prompt_block
    calendar_transition_cue = str(getattr(pre_state, "calendar_transition_cue", "") or "").strip()
    seasonal_turn_cue = str(getattr(pre_state, "seasonal_turn_cue", "") or "").strip()
    weather_epoch_key = str(getattr(pre_state, "weather_epoch_key", "") or "")
    world_bundle = pre_state.world_bundle
    wp_block = pre_state.wp_block
    _child_blocked_npcs = [
        str(a.get("_child_romance_blocked_npc") or "a child character").strip()
        for a in (actions or [])
        if isinstance(a, dict) and a.get("_child_romance_blocked")
    ]
    _has_child_romance_block = bool(_child_blocked_npcs)
    if _has_child_romance_block:
        _blocked_names = ", ".join(dict.fromkeys(_child_blocked_npcs))
        directive_note += (
            f"\n[PRE-TURN CHILD SAFETY BLOCK]: The player's romantic or intimate advance involving a child character ({_blocked_names}) "
            "was BLOCKED by the engine. Narrate an immediate, firm, strictly platonic deflection or mundane interruption. "
            "NEVER depict romantic, flirtatious, suggestive, or intimate behavior with a child, and generate only strictly platonic/exploration choices.\n"
        )
    # --- DYNAMIC TOKEN BUDGETING ---
    trimmed_scene_ctx = budget.trim(raw_scene_ctx, "lore")
    trimmed_wp = ""
    trimmed_caseboard = ""
    trimmed_fow = ""
    if not _in_intimate_for_core and not _in_aftercare_for_core:
        trimmed_wp = budget.trim(wp_block, "quest")
        trimmed_caseboard = budget.trim(caseboard_block, "caseboard")
        trimmed_fow = budget.trim(fow_dossier_block, "quest")

    _presence_note = (
        "[CASEBOARD & WAYPOINT PRESENCE NOTE: NPCs named or referenced in clues, caseboard entries, or waypoints "
        "(e.g. clue sources, suspects, archivists) are background investigation records. They are NOT physically present "
        "in the current room unless explicitly listed in 'NPCs currently present'. NEVER narrate them acting, watching, or standing in this scene.]"
    )
    _quest_bucket = "\n\n".join(
        p
        for p in (
            "" if (_in_intimate_for_core or _in_aftercare_for_core) else str(active_quests_str or "").strip(),
            trimmed_wp.strip(),
            trimmed_fow.strip(),
        )
        if p
    )
    _caseboard_bucket = trimmed_caseboard.strip()
    _wp_clean_marker = trimmed_wp.strip()
    _wp_first_line = _wp_clean_marker.splitlines()[0].strip()[:48] if _wp_clean_marker else ""

    def _build_quest_and_board_for_epoch(quest_val: str, caseboard_val: str) -> tuple[str, str]:
        q_clean = str(quest_val or "").strip()
        cb_clean = str(caseboard_val or "").strip()
        board_parts: list[str] = []
        if cb_clean:
            board_parts.append(cb_clean)
        has_wp_fragment = bool(
            _wp_clean_marker
            and (_wp_clean_marker in q_clean or (_wp_first_line and _wp_first_line in q_clean))
        )
        if cb_clean or has_wp_fragment:
            board_parts.append(_presence_note)
        q_out = f"{q_clean}\n\n" if q_clean else ""
        b_out = ("\n\n".join(board_parts) + "\n\n") if board_parts else ""
        return q_out, b_out

    digest_part, history_part, commitments_part = prompt_layout.split_history_and_digest(hist_text)
    if digest_part:
        digest_part = budget.trim(digest_part, "digest")
    if history_part:
        history_part = budget.trim_keep_tail(history_part, "history")
    trimmed_history = "\n\n".join(p for p in (digest_part, history_part, commitments_part) if p)
    trimmed_dialogue = budget.trim(dialogue_prompt_block, "dialogue")

    active_recall_text = ""

    if active_recall_blocks:

        # Deduplicate and format

        unique_recalls = list(dict.fromkeys(active_recall_blocks))

        recall_lines = "\n".join(f"• {r}" for r in unique_recalls)

        active_recall_text = f"\n\n[PLAYER ACTIVE RECALL - The player explicitly searched their memory. You MUST weave these facts into your response]:\n{recall_lines}"

    ambush_req_note = ""
    if ambush_triggered and ambush_monsters:
        e_names = ", ".join(m["name"] for m in ambush_monsters if m.get("name"))
        p_names = ", ".join(c.get("name", "Hero") for c, _ in (party or []) if isinstance(c, dict) and c.get("name")) or "the player"
        pres_npcs = [
            game_engine._get_npc_name(n)
            for n in (session.get("current_npcs") or [])
            if game_engine._get_npc_name(n) and game_engine._get_npc_name(n).lower() != "none"
        ]
        react_who = f"{p_names} and {', '.join(pres_npcs)}" if pres_npcs else p_names
        ambush_req_note = (
            f"- MANDATORY ENEMY ENCOUNTER NARRATION: Hostile enemies ({e_names}) appear in this turn! "
            f"In `@@OUTCOME`, explicitly name {e_names} and depict how they interrupted/attacked during the action; "
            f"in `@@NEXT`, describe how {react_who} reacted and set the immediate tactical stakes.\n"
        )
    else:
        ambush_req_note = (
            "- ENEMY ENCOUNTER CONSISTENCY: Whenever hostile enemies are present in `ENEMIES CURRENTLY NEARBY`, "
            "your narrative MUST explicitly describe how those enemies appeared in the scene and how the player and any present characters/NPCs react to the encounter.\n"
        )

    if any(w in actions_text.lower() for w in ("observe your surroundings", "inspect those present", "survey the room and present")):
        directive_note += (
            "\n[OBSERVATION DIRECTIVE]: The player is actively inspecting the room and characters. "
            "In your narrative, give a sharp Perception-based snapshot matching the active narrative style detailing the immediate physical environment, "
            "hidden details, and the postures/expressions of present characters.\n"
        )

    _is_move_pa = bool((stage_info or {}).get("is_movement"))
    _loc_label_pa = str(effective_location or scene_loc or session.get("current_location") or "the current room").strip()
    if has_exited_convo:
        if _is_move_pa:
            directive_note += (
                "\n[CONVERSATIONAL END & MOVEMENT DIRECTIVE]:\n"
                "The player has concluded the conversation and is moving to the designated destination.\n"
                "- In `@@OUTCOME`, narrate the brief parting gesture inside the starting room. "
                "EVERY character from the previous conversation MUST STOP talking with the player! DO NOT reopen the conversation!\n"
                "- In `@@NEXT`, transition cleanly to the designated destination only.\n"
                "- In `@@CHOICES`, generate OPEN EXPLORATION or room inspection choices for the new area.\n"
            )
        else:
            directive_note += (
                "\n[CONVERSATIONAL END DIRECTIVE — STAY IN CURRENT ROOM]:\n"
                f"The player has concluded the conversation, stepped back, or stopped talking while remaining inside {_loc_label_pa}.\n"
                "- In `@@OUTCOME`, narrate only the brief parting gesture or stepping back a few paces inside this room. "
                "EVERY character present MUST STOP talking with the player! DO NOT reopen the conversation!\n"
                f"- In `@@NEXT`, stay strictly inside {_loc_label_pa}: describe the quiet room atmosphere, present props, or ambient details. "
                "DO NOT walk through doors into another building/street/bazaar, DO NOT imply the location changed, and DO NOT invent un-staged vendors or strangers.\n"
                "- In `@@CHOICES`, generate OPEN EXPLORATION or room inspection choices grounded in the current room. DO NOT generate active dialogue choices.\n"
            )

    if not _is_move_pa and _loc_label_pa:
        directive_note += (
            "\n[STATIONARY LOCATION LOCK]:\n"
            f"- The player did NOT travel this turn and remains physically inside: {_loc_label_pa}.\n"
            "- STRICTLY FORBIDDEN: Do NOT narrate walking outside, stepping through doors onto a street/bazaar/district, or relocating to another room or venue.\n"
            "- Do NOT introduce un-staged strangers, vendors, or crowd roles unless listed under PRESENT CHARACTERS.\n"
        )

    # Check access gate prompt directive from stage_info
    if stage_info.get("access_gate", {}).get("prompt_directive"):
        directive_note += f"\n{stage_info['access_gate']['prompt_directive']}\n"

    merchant_cue = _build_staged_merchant_cue(scene_npcs_for_prompt)
    if merchant_cue:
        directive_note += merchant_cue

    _acad_scene_res_pa = getattr(pre_state, "academic_scene_result", None)
    if not isinstance(_acad_scene_res_pa, dict):
        for _aa_pa in (actions or ()):
            if isinstance(_aa_pa, dict) and isinstance(_aa_pa.get("_academic_resolved"), dict) and _aa_pa["_academic_resolved"].get("ok"):
                _acad_scene_res_pa = _aa_pa["_academic_resolved"]
                break
    _acad_directive_pa = build_classroom_scene_directive(_acad_scene_res_pa)
    if _acad_directive_pa:
        directive_note += _acad_directive_pa

    # Urgent Schedule Departure State Machine & 3-Band Conversation Prompt Directive
    schedule_transition_choice = None
    schedule_stay_choice = None
    departing_for_schedule = []
    from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_in_desire_pa
    if pre_state.precomputed_departure_bundle is not None:
        _dep_dir_delta, departing_for_schedule, new_partners, _clear_dlg = pre_state.precomputed_departure_bundle
        if _dep_dir_delta:
            directive_note += _dep_dir_delta
        if _clear_dlg:
            dialogue_prompt_block = ""
            trimmed_dialogue = ""
    elif (
        (new_partners or has_exited_convo)
        and not _in_intimate_for_core
        and not is_in_combat(session)
        and not _is_in_desire_pa(session)
    ):
        def _eval_departure_and_directive_bundle() -> tuple[str, list, list[str], bool]:
            from mechanics.social.conversation.conversation_choices import (
                build_conversation_prompt_directive,
                evaluate_conversation_departure_turn,
            )
            with db.UnitOfWork() if session.get("id") else nullcontext():
                dep_eval = evaluate_conversation_departure_turn(
                    session=session,
                    actions=actions,
                    new_partners=new_partners,
                    has_exited_convo=has_exited_convo,
                    party=party,
                    stage_info=stage_info,
                    pre_turn_partners=list(pre_state._pre_turn_dialogue_partners or []),
                )
                dep_dir_note = str(dep_eval.get("directive_note") or "")
                dep_list = list(dep_eval.get("departing_for_schedule") or [])
                active_p = list(dep_eval.get("active_partners") or [])
                dep_profiles = dep_eval.get("partner_profiles") or {}
                if cast_plan is not None:
                    cast_plan.dialogue_partners = [
                        p for p in cast_plan.dialogue_partners
                        if any(p.strip().lower() == np.strip().lower() for np in active_p)
                    ]
                    for dep_rec in dep_list:
                        dep_nm = str(dep_rec.get("name") or "").strip()
                        if dep_nm and dep_nm not in cast_plan.departing_npcs:
                            cast_plan.departing_npcs.append(dep_nm)
                if active_p:
                    if isinstance(session.get("_dealt_social_seeds"), list) and session.get("_dealt_social_seeds"):
                        _valid_np_low = {str(np).strip().lower() for np in active_p if str(np).strip()}
                        _kept_seeds = [
                            s for s in session["_dealt_social_seeds"]
                            if isinstance(s, dict) and str(s.get("target_npc") or "").strip().lower() in _valid_np_low
                        ]
                        if not _kept_seeds:
                            try:
                                from mechanics.social.conversation import deck as _core_deck
                                _kept_seeds = _core_deck.deal_social_deck_seeds(
                                    session=session,
                                    partners=active_p,
                                    party=party,
                                    current_npcs=session.get("pre_turn_stage_npcs") or session.get("current_npcs") or [],
                                    desired_count=4,
                                )
                            except Exception:
                                _kept_seeds = []
                        session["_dealt_social_seeds"] = _kept_seeds
                    lead_p_low = str(active_p[0]).strip().lower()
                    dep_dir_note += build_conversation_prompt_directive(
                        session,
                        active_p,
                        party=party,
                        preloaded_profile=dep_profiles.get(lead_p_low),
                    )
                    return dep_dir_note, dep_list, active_p, False
                session.pop("_dealt_social_seeds", None)
                return dep_dir_note, dep_list, active_p, True

        try:
            _dep_dir_delta, departing_for_schedule, new_partners, _clear_dlg = await adb(
                _eval_departure_and_directive_bundle
            )
            if _dep_dir_delta:
                directive_note += _dep_dir_delta
            if _clear_dlg:
                dialogue_prompt_block = ""
                trimmed_dialogue = ""
        except Exception as _conv_dep_err:
            log.warning("Failed evaluating conversation departure state: %s", _conv_dep_err)

    # --- 4-Zone Prompt Caching Architecture ---
    enemies_list = session.get('nearby_enemies', [])
    enemies_str = ""
    if enemies_list:
        enemies_str = "\nENEMIES CURRENTLY NEARBY:\n" + "\n".join(
            game_engine._describe_tracked_entity(e) for e in enemies_list
        ) + "\n"

    if party and not session.get("lead_character_gender"):
        lead_c = party[0][0] if isinstance(party[0], (tuple, list)) else party[0]
        if isinstance(lead_c, dict):
            session["lead_character_gender"] = lead_c.get("gender", "male")

    zone_0 = prompt_layout.build_static_core(mode, "turn")
    zone_1 = prompt_layout.build_session_zone(session)
    _pa_ctx_z1b = pre_state.ctx
    _pa_cache_z1b = getattr(_pa_ctx_z1b, "_cache", None) if _pa_ctx_z1b is not None else None
    _z1b_kwargs: dict[str, Any] = {"prompt_profile": budget.prompt_profile}
    if isinstance(_pa_cache_z1b, dict):
        if "campaign_spine" in _pa_cache_z1b:
            _z1b_kwargs["preloaded_spine"] = _pa_cache_z1b["campaign_spine"]
            _z1b_kwargs["spine_preloaded"] = True
        if "story_quest" in _pa_cache_z1b:
            _z1b_kwargs["preloaded_story_quest"] = _pa_cache_z1b["story_quest"]
            _z1b_kwargs["story_quest_preloaded"] = True
    zone_1b = prompt_layout.build_world_canon_zone(session, world=world_bundle, **_z1b_kwargs)
    _we_nsfw = False if _has_child_romance_block else uses_nsfw_model(session.get("scenario"))
    _we_lang = str(session.get("narration_language") or session.get("language") or "en")
    from mechanics.world.events.formatting import format_macro_events_for_z2, format_rumors_for_z3
    _pa_realm_id = ""
    if session.get("id") and session.get("current_node_id"):
        _pa_nid_str = str(session["current_node_id"])
        _pa_realm_resolved = False
        _pa_ctx = pre_state.ctx
        if _pa_ctx is not None:
            try:
                _pa_sg = _pa_ctx.spatial_graph
                if _pa_sg is not None and _pa_sg.nodes_by_id and _pa_nid_str in _pa_sg.nodes_by_id:
                    _pa_realm_id = _pa_sg.realm_id_by_node.get(_pa_nid_str, "")
                    _pa_realm_resolved = True
            except Exception:
                _pa_realm_id = ""
        if not _pa_realm_resolved:
            try:
                from mechanics.world.locations.realms import get_node_realm_id
                _pa_realm_id = await adb(get_node_realm_id, int(session["id"]), _pa_nid_str)
            except Exception:
                _pa_realm_id = ""
    macro_events_z2 = format_macro_events_for_z2(
        _we_snap, lang=_we_lang, is_nsfw_enabled=_we_nsfw, current_realm_id=_pa_realm_id
    )
    _macro_events_sig = (
        hashlib.sha1(macro_events_z2.encode("utf-8")).hexdigest()[:10]
        if macro_events_z2
        else ""
    )
    rumors_z3 = format_rumors_for_z3(
        _we_snap, lang=_we_lang, is_nsfw_enabled=_we_nsfw, current_location=str(scene_loc or ""), current_realm_id=_pa_realm_id
    )
    # Z2 ordered least -> most volatile and strictly static/weather-invariant. Live vitals,
    # enemies, clock/weather, and physical state reside strictly in Z3 (resolve_prompt_epoch).
    fresh_zone_2 = "\n".join(p for p in [
        f"CHARACTER SHEET(S):\n{game_engine._party_sheet_text(party, session=session, static_only=True)}",
        f"{prompt_layout.SCENE_CONTEXT_HEADER}\n{trimmed_scene_ctx}",
        macro_events_z2,
    ] if p)

    present_npc_names = [
        nm
        for nm in (game_engine._get_npc_name(n) for n in (scene_npcs_for_prompt or []))
        if nm and nm.lower() != "none"
    ]
    epoch_enemy_names = [
        nm
        for nm in (game_engine._get_npc_name(e) for e in (enemies_list or []))
        if nm and nm.lower() != "none"
    ]
    if pre_state.last_turn_summary is not None:
        _last_turn_summary = pre_state.last_turn_summary
    else:
        from mechanics.combat.simulation_room import is_session_in_combat_sim as _is_in_sim_pa
        from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_in_desire_hist_pa
        _raw_hist_pa = list(session.get("history") or [])
        if not _is_in_sim_pa(session):
            _raw_hist_pa = [
                _hp for _hp in _raw_hist_pa
                if not (isinstance(_hp, dict) and _hp.get("is_combat_sim"))
            ]
        if not _is_in_desire_hist_pa(session):
            _raw_hist_pa = [
                _hp for _hp in _raw_hist_pa
                if not (isinstance(_hp, dict) and _hp.get("is_desire_room"))
            ]
        _hist_tail = _raw_hist_pa[-1:]
        _last_turn_summary = (
            game_engine._history_text(_hist_tail, session_id=session.get("id"), session=session)
            if _hist_tail
            else ""
        )

    eff_active_quests, eff_quest_board = _build_quest_and_board_for_epoch(_quest_bucket, _caseboard_bucket)
    zone_2, user_prompt_prefix, _next_prompt_epoch = prompt_layout.resolve_prompt_epoch(
        session=session,
        mode=mode,
        scene_loc=str(scene_loc or ""),
        party=party,
        present_npc_names=present_npc_names,
        fresh_zone_2=fresh_zone_2,
        phys_prompt_block=phys_prompt_block,
        time_prompt_block=time_prompt_block,
        active_quests_str=eff_active_quests,
        quest_board_text=eff_quest_board,
        rumors_z3=rumors_z3,
        trimmed_history=trimmed_history,
        active_recall_text=active_recall_text,
        last_turn_summary=_last_turn_summary,
        enemy_names=epoch_enemy_names,
        enemies_str=enemies_str,
        weather_epoch_key=weather_epoch_key,
        prompt_profile=budget.prompt_profile,
        macro_events_sig=_macro_events_sig,
        present_npcs=scene_npcs_for_prompt,
    )

    cal_transition_note = (
        f"[SEASONAL / WEATHER TRANSITION]: {calendar_transition_cue}\n\n"
        if calendar_transition_cue
        else ""
    )
    trimmed_seasonal_cue = budget.trim(seasonal_turn_cue, "seasonal") if seasonal_turn_cue else ""
    seasonal_turn_note = (
        f"[SEASONAL ATMOSPHERE & COMFORT]: {trimmed_seasonal_cue}\n\n"
        if trimmed_seasonal_cue
        else ""
    )
    _cr_phys = (session.get("_physical_state") or session.get("physical_state") or {}) if isinstance(session, dict) else {}
    _cr_flow = _cr_phys.get("intimacy_flow") if isinstance(_cr_phys, dict) and isinstance(_cr_phys.get("intimacy_flow"), dict) else {}
    _cr_stage = str(_cr_flow.get("stage") or "").strip().upper()
    _cr_in_int = bool(
        _cr_stage in ("S3", "S4", "S5")
        or (isinstance(_cr_phys, dict) and isinstance(_cr_phys.get("excitement"), dict) and _cr_phys["excitement"].get("active"))
    )
    _pre_cbt_rep_pa = (
        pre_state.precomputed.get("combat_report")
        if isinstance(getattr(pre_state, "precomputed", None), Mapping)
        else None
    )
    _preloaded_cbt_quest_payoff: dict[str, Any] | None = None
    if (
        isinstance(_pre_cbt_rep_pa, Mapping)
        and str(_pre_cbt_rep_pa.get("outcome") or "").strip().lower() in ("victory", "parley_resolved")
        and isinstance(session, dict)
        and isinstance(session.get("_active_quest_encounter"), Mapping)
        and "[QUEST CLOSURE PAYOFF]" not in (directive_note or "")
        and "[CHAPTER WRAP-UP PAYOFF]" not in (directive_note or "")
        and "[BOUNTY CLOSURE PAYOFF]" not in (directive_note or "")
    ):
        from mechanics.combat.simulation_room import is_session_in_combat_sim as _is_cbt_sim_pa
        from mechanics.intimacy.desire_room import is_session_in_desire_room as _is_desire_pa
        from game_engine.quests.story_director import resolve_story_director_scene_gate as _sd_gate_pa

        if not (
            _is_cbt_sim_pa(session)
            or _is_desire_pa(session)
            or _sd_gate_pa(session, actions) == "suppressed"
        ):
            _q_enc_pa = session["_active_quest_encounter"]
            _sid_pa = int(session.get("id") or 0)
            _qid_pa = str(_q_enc_pa.get("quest_id") or "").strip()
            if _sid_pa and _qid_pa:
                def _load_cbt_payoff_bundle() -> dict[str, Any]:
                    with db.ReadUnitOfWork():
                        _q_pa = db.get_quest_by_id(_sid_pa, _qid_pa)
                        _dos_pa = db.get_quest_dossier(_sid_pa, _qid_pa)
                        _ch_pa = int(session.get("current_chapter") or db.get_session_chapter(_sid_pa) or 1)
                        return {"quest": _q_pa, "dossier": _dos_pa, "current_chapter": _ch_pa}

                _preloaded_cbt_quest_payoff = await adb(_load_cbt_payoff_bundle)

    _z3_cbt_payoff_cached = ""
    if isinstance(_pre_cbt_rep_pa, Mapping) and str(_pre_cbt_rep_pa.get("outcome") or "") not in ("", "ongoing"):
        _z3_cbt_payoff_cached = _build_combat_victory_quest_payoff_directive(
            session,
            _pre_cbt_rep_pa,
            present_npc_names=present_npc_names,
            existing_directive_note=directive_note or "",
            actions=actions,
            preloaded_quest_data=_preloaded_cbt_quest_payoff,
            allow_db_fallback=False,
        )

    if mode == "combat" or ambush_triggered:
        _beat_scene_mode = "combat"
    elif _cr_in_int or _in_intimate_for_core:
        _beat_scene_mode = "nsfw_intimate"
    elif new_partners:
        _beat_scene_mode = "dialogue"
    else:
        _b_mode_obj = getattr(budget, "mode", None)
        _beat_scene_mode = (
            str(_b_mode_obj.value if hasattr(_b_mode_obj, "value") else _b_mode_obj or "exploration")
            .strip()
            .lower()
            or "exploration"
        )

    _prev_epoch_pa = session.get("prompt_epoch") if isinstance(session, dict) and isinstance(session.get("prompt_epoch"), dict) else {}
    _known_prev_low_pa = {
        str(n).strip().lower()
        for n in (_prev_epoch_pa.get("known_present_npcs") or ())
        if str(n).strip()
    }
    _sess_prev_low_pa = {
        game_engine._get_npc_name(n).strip().lower()
        for n in (session.get("current_npcs") or ())
        if isinstance(session, dict) and game_engine._get_npc_name(n)
    } if isinstance(session, dict) else set()
    if not _is_move_pa:
        if _known_prev_low_pa and str(_prev_epoch_pa.get("location") or "") == str(scene_loc or ""):
            _arrived_low_pa = {
                nm.strip().lower()
                for nm in present_npc_names
                if nm.strip().lower() not in _known_prev_low_pa
            }
        else:
            _arrived_low_pa = {
                nm.strip().lower()
                for nm in present_npc_names
                if nm.strip().lower() not in _sess_prev_low_pa
            }
    else:
        _arrived_low_pa = set()
    _cast_arrivals_count_pa = len(_arrived_low_pa)
    _departing_low_pa = {
        str(n).strip().lower()
        for n in (getattr(cast_plan, "departing_npcs", None) or ())
        if str(n).strip()
    }
    _departing_low_pa.update(
        str(d.get("name") or "").strip().lower()
        for d in (departing_for_schedule or ())
        if isinstance(d, dict) and str(d.get("name") or "").strip()
    )
    _cast_departures_count_pa = len(_departing_low_pa)

    _raw_q_flags_pa = getattr(pre_state, "quest_beat_flags", None)
    _quest_beat_flags_pa: dict[str, bool] = {
        "has_payoff": bool((_raw_q_flags_pa or {}).get("has_payoff")) or ("[QUEST BEAT PAYOFF]" in _z3_cbt_payoff_cached),
        "has_closure": bool((_raw_q_flags_pa or {}).get("has_closure"))
        or ("[QUEST CLOSURE PAYOFF]" in _z3_cbt_payoff_cached)
        or ("[CHAPTER WRAP-UP PAYOFF]" in _z3_cbt_payoff_cached)
        or ("[BOUNTY CLOSURE PAYOFF]" in _z3_cbt_payoff_cached),
        "has_complication": bool((_raw_q_flags_pa or {}).get("has_complication"))
        or ("[QUEST COMPLICATION PAYOFF]" in _z3_cbt_payoff_cached),
    }
    _is_major_milestone_pa = bool(getattr(pre_state, "is_major_milestone", False)) or (
        "[CHAPTER WRAP-UP PAYOFF]" in _z3_cbt_payoff_cached
    )
    _tension_register_pa = str(getattr(pre_state, "tension_register", "") or "")
    _is_desire_setup_pa = bool(getattr(pre_state, "is_desire_setup", False))
    _enemies_defeated_count_pa = int(getattr(pre_state, "enemies_defeated_count", 0) or 0)

    _exc_pa = (
        (pre_state.pre_intimate_res.get("excitement_res") if isinstance(getattr(pre_state, "pre_intimate_res", None), Mapping) else None)
        or (session.get("_pre_turn_excitement_res") if isinstance(session, dict) else None)
        or {}
    )
    _is_climax_beat_pa = bool(
        isinstance(_exc_pa, Mapping)
        and (_exc_pa.get("player_newly_climaxed") or _exc_pa.get("newly_climaxed_partners"))
    )
    _prev_cr_stage = str(_cr_flow.get("previous_stage") or _cr_flow.get("prev_stage") or "").strip().upper()
    _beat_intimate_stage = (
        f"{_prev_cr_stage}->{_cr_stage}"
        if (_prev_cr_stage and _cr_stage and _prev_cr_stage != _cr_stage)
        else _cr_stage
    )
    _, _eff_pacing_pa, _eff_dialogue_pa = resolve_style_and_pacing(session if isinstance(session, dict) else None)
    _eff_voice_pa = resolve_protagonist_voice(session if isinstance(session, dict) else None)

    _outcome_res_pa = getattr(pre_state, "outcome_resolution", None)
    _outcome_directive_pa = str(
        _outcome_res_pa.get("compact_directive")
        if isinstance(_outcome_res_pa, Mapping)
        else (getattr(_outcome_res_pa, "compact_directive", "") or "")
    ).strip()
    outcome_inputs: dict[str, Any] = {}
    if _outcome_res_pa is not None:
        outcome_inputs = {
            "primary_tier": str(
                _outcome_res_pa.get("primary_tier")
                if isinstance(_outcome_res_pa, Mapping)
                else (getattr(_outcome_res_pa, "primary_tier", "free") or "free")
            ),
            "is_pyrrhic": bool(
                _outcome_res_pa.get("is_pyrrhic")
                if isinstance(_outcome_res_pa, Mapping)
                else getattr(_outcome_res_pa, "is_pyrrhic", False)
            ),
            "friction_event": str(
                _outcome_res_pa.get("friction_event")
                if isinstance(_outcome_res_pa, Mapping)
                else (getattr(_outcome_res_pa, "friction_event", "none") or "none")
            ),
            "compact_directive": _outcome_directive_pa,
        }

    beat_inputs: dict[str, Any] = {
        "is_movement": bool(_is_move_pa),
        "scene_mode": _beat_scene_mode,
        "tension_register": _tension_register_pa,
        "is_desire_setup": _is_desire_setup_pa,
        "quest_beat_flags": dict(_quest_beat_flags_pa),
        "cast_arrivals_count": _cast_arrivals_count_pa,
        "cast_departures_count": _cast_departures_count_pa,
        "ambush_triggered": bool(ambush_triggered),
        "enemies_defeated_count": _enemies_defeated_count_pa,
        "is_major_milestone": _is_major_milestone_pa,
    }
    _beat_profile_pa = classify_turn_beat(
        actions=actions,
        scene_mode=_beat_scene_mode,
        pacing=_eff_pacing_pa,
        dialogue_mode=_eff_dialogue_pa,
        protagonist_voice=_eff_voice_pa,
        is_movement=bool(_is_move_pa),
        has_exited_convo=bool(has_exited_convo),
        ambush_triggered=bool(ambush_triggered),
        cast_arrivals_count=_cast_arrivals_count_pa,
        cast_departures_count=_cast_departures_count_pa,
        has_quest_payoff=_quest_beat_flags_pa["has_payoff"],
        has_quest_closure=_quest_beat_flags_pa["has_closure"],
        has_quest_complication=_quest_beat_flags_pa["has_complication"],
        tension_register=_tension_register_pa,
        in_active_intimacy=bool(_cr_in_int or _in_intimate_for_core),
        intimate_stage=_beat_intimate_stage,
        is_climax_beat=_is_climax_beat_pa,
        is_desire_setup=_is_desire_setup_pa,
        enemies_defeated_count=_enemies_defeated_count_pa,
        is_combat_exchange=(mode == "combat"),
        is_major_milestone=_is_major_milestone_pa,
        outcome_resolution=_outcome_res_pa,
    )
    _recent_room_actions = _collect_recent_room_actions(actions, session, str(scene_loc or ""))

    _lead_char_cf: Mapping[str, Any] | None = None
    _lead_inv_cf: list[Any] | None = None
    if party:
        _p0_cf = party[0]
        if isinstance(_p0_cf, (tuple, list)) and _p0_cf:
            if isinstance(_p0_cf[0], Mapping):
                _lead_char_cf = _p0_cf[0]
            if len(_p0_cf) > 1 and isinstance(_p0_cf[1], (list, tuple)):
                _lead_inv_cf = list(_p0_cf[1])
        elif isinstance(_p0_cf, Mapping):
            _lead_char_cf = _p0_cf
    if _lead_inv_cf is None and _lead_char_cf is not None and isinstance(_lead_char_cf.get("inventory"), (list, tuple)):
        _lead_inv_cf = list(_lead_char_cf["inventory"])
    _lead_spells_cf: list[Any] = []
    if _lead_char_cf is not None:
        _raw_sp_cf = _lead_char_cf.get("spells") or _lead_char_cf.get("learned_spells")
        if isinstance(_raw_sp_cf, (list, tuple)):
            _lead_spells_cf.extend(_raw_sp_cf)
    if not _lead_spells_cf and isinstance(session, Mapping):
        _raw_sess_sp_cf = session.get("spells")
        if isinstance(_raw_sess_sp_cf, (list, tuple)):
            _lead_spells_cf.extend(_raw_sess_sp_cf)

    from content.scenario_data import is_non_combat_scenario as _is_non_combat_cf

    _scen_key_cf = str((session.get("scenario") if isinstance(session, Mapping) else "") or "").strip()
    _is_non_combat_flag_cf = bool(_scen_key_cf and _is_non_combat_cf(_scen_key_cf))
    _choice_focus_profile_pa = build_choice_focus_directive(
        outcome_resolution=_outcome_res_pa,
        recent_actions=_recent_room_actions,
        char=_lead_char_cf,
        inventory=_lead_inv_cf,
        spells=_lead_spells_cf or None,
        is_non_combat=_is_non_combat_flag_cf,
        scene_mode=_beat_scene_mode,
        pacing=_eff_pacing_pa,
        in_active_intimacy=bool(_cr_in_int or _in_intimate_for_core),
        in_combat=(mode == "combat" or bool(ambush_triggered)),
        is_desire_setup=bool(_is_desire_setup_pa),
    )
    _choice_focus_directive_pa = _choice_focus_profile_pa.compact_directive

    _overhear_directive_pa = ""
    _overhear_beat_meta_pa: dict[str, Any] | None = None
    _oh_sid = int((session.get("id") if isinstance(session, Mapping) else 0) or getattr(pre_state, "session_id_val", 0) or 0)
    _oh_in_combat = (mode == "combat") or bool(ambush_triggered)
    _oh_in_intimacy = bool(_cr_in_int or _in_intimate_for_core)
    _oh_turn_count = int((session.get("turn_count") if isinstance(session, Mapping) else 0) or 0)
    _oh_last_turn_raw = session.get("last_overhear_turn") if isinstance(session, Mapping) else None
    _oh_last_turn = int(-99 if _oh_last_turn_raw is None else _oh_last_turn_raw)
    _oh_explicit = is_explicit_overhear_action(actions)
    _oh_enemy_names = tuple(
        game_engine._get_npc_name(e)
        for e in ((session.get("nearby_enemies") if isinstance(session, Mapping) else None) or ())
        if game_engine._get_npc_name(e)
    )
    _oh_eligible_pool = (
        eligible_overhear_npcs(
            scene_npcs_for_prompt,
            dialogue_partners=new_partners,
            departing_names=_departing_low_pa,
            enemy_names=_oh_enemy_names,
        )
        if (not _oh_in_combat and not _oh_in_intimacy and not new_partners)
        else []
    )
    _oh_cadence_ok = _oh_explicit or (
        not _is_move_pa and _oh_turn_count >= 1 and (_oh_turn_count - _oh_last_turn) >= 3
    )
    if len(_oh_eligible_pool) >= 2 and _oh_cadence_ok:
        _oh_ep_matrix: dict[str, Any] = {}
        _oh_social_ties: list[dict[str, Any]] = []
        _oh_contacts: list[dict[str, Any]] | None = (
            session.get("contacts")
            if isinstance(session, Mapping) and isinstance(session.get("contacts"), list)
            else None
        )
        if _oh_sid:
            from mechanics.social.epistemic.epistemic_propagation import _actor_key as _ep_actor_key

            _oh_actor_keys = list(
                dict.fromkeys(
                    k
                    for nm in _oh_eligible_pool
                    if nm.strip()
                    for k in (_ep_actor_key(nm), re.sub(r"\s+", "_", nm.strip().lower()), nm.strip().lower())
                    if k
                )
            )

            def _load_overhear_context() -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]] | None]:
                with db.ReadUnitOfWork():
                    ep_mat = db.preload_epistemic_matrix(_oh_sid, actor_keys=_oh_actor_keys) or {}
                    ties = db.get_session_active_social_ties(_oh_sid) or []
                    contacts_out = _oh_contacts if _oh_contacts is not None else (db.get_contacts(_oh_sid) or [])
                    return ep_mat, ties, contacts_out

            try:
                _oh_ep_matrix, _oh_social_ties, _oh_contacts = await adb(_load_overhear_context)
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception as _oh_load_err:
                log.debug("Overhear context load skipped: %s", _oh_load_err)

        from mechanics.characters.rosters.origin_mode import is_child_player_profile as _is_child_player_oh
        from mechanics.system.calendar_context import has_child_npc_in_scene as _has_child_npc_oh

        _oh_allow_adult = not (
            bool(_has_child_romance_block)
            or _is_child_player_oh(session, _lead_char_cf)
            or _has_child_npc_oh(scene_npcs_for_prompt, contacts=_oh_contacts, scen_key=_scen_key_cf)
        )
        from mechanics.characters.traits import map_weather_to_group as _map_wx_oh

        _oh_sc_pa = getattr(pre_state, "seasonal_mechanics_ctx", None)
        _oh_weather_arch = str(_oh_sc_pa.get("weather_archetype") or "").strip().lower() if isinstance(_oh_sc_pa, Mapping) else ""
        _oh_weather_grp = _map_wx_oh(_oh_weather_arch) if _oh_weather_arch else ""
        _oh_weather_label = _WEATHER_PROSE_LABELS.get(_oh_weather_grp or _oh_weather_arch, "")
        _oh_fest_titles = tuple(
            str(t).strip()
            for t in (
                ((session.get("_pre_turn_social_meta") if isinstance(session, Mapping) else None) or {}).get("active_festival_titles")
                or ()
            )
            if str(t).strip()
        )
        _oh_beat = select_ambient_overhear_beat(
            present_npcs=scene_npcs_for_prompt,
            dialogue_partners=new_partners,
            departing_names=_departing_low_pa,
            enemy_names=_oh_enemy_names,
            in_combat=_oh_in_combat,
            in_active_intimacy=_oh_in_intimacy,
            is_movement=bool(_is_move_pa),
            actions=actions,
            turn_count=_oh_turn_count,
            last_overhear_turn=_oh_last_turn,
            social_ties=_oh_social_ties,
            epistemic_matrix=_oh_ep_matrix,
            weather_label=_oh_weather_label,
            active_festival_titles=_oh_fest_titles,
            location_name=str(scene_loc or ""),
            allow_adult_topics=_oh_allow_adult,
        )
        if _oh_beat is not None:
            _overhear_directive_pa = _oh_beat.compact_directive
            _overhear_beat_meta_pa = {
                "speakers": list(_oh_beat.speakers),
                "topic_kind": _oh_beat.topic_kind,
                "topic_summary": _oh_beat.topic_summary,
                "surfaced_fact_key": _oh_beat.surfaced_fact_key,
                "source_actor_key": _oh_beat.source_actor_key,
                "is_explicit": _oh_beat.is_explicit,
            }

    closing_reminder_str = prompt_layout.build_closing_reminder(
        session,
        in_active_intimacy=_cr_in_int,
        intimate_stage=_cr_stage,
        beat_profile=_beat_profile_pa,
        outcome_directive=_outcome_directive_pa,
        choice_focus_directive=_choice_focus_directive_pa,
    )

    def _assemble_user_prompt(prefix_str: str, seasonal_str: str, dlg_str: str) -> str:
        eff_seas = f"{seasonal_str.rstrip()}\n\n" if str(seasonal_str or "").strip() else ""
        eff_dlg = (
            (dlg_str if dlg_str.endswith("\n") else f"{dlg_str}\n")
            if str(dlg_str or "").strip()
            else ""
        )
        z3_drive_dir = str((session or {}).get("_pre_turn_drive_directive") or "").strip() if isinstance(session, dict) else ""
        eff_drive_note = (
            f"{z3_drive_dir}\n\n"
            if (z3_drive_dir and z3_drive_dir not in (directive_note or ""))
            else ""
        )
        _pre_soc_meta = (session or {}).get("_pre_turn_social_meta") if isinstance(session, dict) else None
        _z3_meta: dict[str, Any] = dict(_pre_soc_meta) if isinstance(_pre_soc_meta, dict) else {}
        if _has_child_romance_block:
            _z3_meta["has_child_romance_block"] = True
        if party and not _z3_meta.get("player_char"):
            _p0_pa = party[0][0] if isinstance(party[0], (tuple, list)) and party[0] else party[0]
            if isinstance(_p0_pa, dict):
                _z3_meta["player_char"] = _p0_pa
        _sc_pa = getattr(pre_state, "seasonal_mechanics_ctx", None)
        if isinstance(_sc_pa, dict):
            if not _z3_meta.get("weather_archetype") and _sc_pa.get("weather_archetype"):
                _z3_meta["weather_archetype"] = str(_sc_pa["weather_archetype"])
            if not _z3_meta.get("season") and _sc_pa.get("season"):
                _z3_meta["season"] = str(_sc_pa["season"])
        _z3_social_dir = build_zone3_social_directives(
            session,
            new_partners,
            _z3_meta.get("profiles") or {},
            _z3_meta,
        )
        eff_z3_social = f"{_z3_social_dir}\n" if _z3_social_dir else ""
        if _overhear_directive_pa:
            eff_z3_social = f"{eff_z3_social}{_overhear_directive_pa}\n"
        _pre_cbt_rep = (
            pre_state.precomputed.get("combat_report")
            if isinstance(getattr(pre_state, "precomputed", None), Mapping)
            else None
        )
        _z3_combat_term = ""
        if isinstance(_pre_cbt_rep, Mapping) and str(_pre_cbt_rep.get("outcome") or "") not in ("", "ongoing"):
            if "[COMBAT TERMINAL DIRECTIVE" not in (directive_note or ""):
                _z3_combat_term = build_zone3_combat_terminal_directive(_pre_cbt_rep)
            _z3_cbt_payoff = _z3_cbt_payoff_cached
            if _z3_cbt_payoff:
                _z3_combat_term = "\n\n".join(p for p in (_z3_combat_term.strip(), _z3_cbt_payoff.strip()) if p)
        eff_z3_combat_term = f"{_z3_combat_term}\n" if _z3_combat_term else ""
        _z3_magic_cons = build_zone3_magic_and_consumable_cues(
            session,
            party,
            actions,
            current_npcs=scene_npcs_for_prompt,
        )
        eff_z3_magic_cons = f"{_z3_magic_cons}\n\n" if _z3_magic_cons else ""
        return (
            f"{prefix_str}"
            f"{cal_transition_note}"
            f"{eff_seas}"
            f"{eff_z3_magic_cons}"
            f"ACTIONS:\n{actions_text}\n{simultaneity_note}\n{directive_note}\n{eff_z3_combat_term}{eff_drive_note}{eff_z3_social}\n"
            f"{eff_dlg}"
            f"{ambush_req_note}"
            f"{closing_reminder_str}"
        )

    user_prompt = _assemble_user_prompt(user_prompt_prefix, seasonal_turn_note, trimmed_dialogue)
    final_system_prompt_list = prompt_layout.assemble_system_prompt(zone_0, zone_1, zone_1b, zone_2)

    shed_sections: list[str] = []
    if getattr(budget, "max_prompt_chars", 0) > 0:
        sheddable = {
            "lore": rumors_z3,
            "digest": digest_part,
            "seasonal": seasonal_turn_note,
            "caseboard": _caseboard_bucket,
            "quest": _quest_bucket,
            "dialogue": trimmed_dialogue,
            "history": history_part,
        }
        total_prompt_chars = len(final_system_prompt_list) + len(user_prompt)
        if total_prompt_chars > budget.max_prompt_chars:
            fixed_chars = max(0, total_prompt_chars - sum(len(v) for v in sheddable.values()))
            shed_out, shed_sections = budget.apply_global_ceiling(sheddable, fixed_chars=fixed_chars)
            if shed_sections:
                rebuilt_history = "\n\n".join(
                    p for p in (shed_out["digest"], shed_out["history"], commitments_part) if p
                )
                rebuilt_q, rebuilt_board = _build_quest_and_board_for_epoch(
                    shed_out["quest"], shed_out["caseboard"]
                )
                rebuilt_rumors = f"{shed_out['lore'].rstrip()}\n\n" if shed_out["lore"].strip() else ""
                zone_2, user_prompt_prefix, _next_prompt_epoch = prompt_layout.resolve_prompt_epoch(
                    session=session,
                    mode=mode,
                    scene_loc=str(scene_loc or ""),
                    party=party,
                    present_npc_names=present_npc_names,
                    fresh_zone_2=fresh_zone_2,
                    phys_prompt_block=phys_prompt_block,
                    time_prompt_block=time_prompt_block,
                    active_quests_str=rebuilt_q,
                    quest_board_text=rebuilt_board,
                    rumors_z3=rebuilt_rumors,
                    trimmed_history=rebuilt_history,
                    active_recall_text=active_recall_text,
                    last_turn_summary=_last_turn_summary,
                    enemy_names=epoch_enemy_names,
                    enemies_str=enemies_str,
                    weather_epoch_key=weather_epoch_key,
                    prompt_profile=budget.prompt_profile,
                    macro_events_sig=_macro_events_sig,
                    omit_epoch_log=("history" in shed_sections),
                    present_npcs=scene_npcs_for_prompt,
                )
                user_prompt = _assemble_user_prompt(
                    user_prompt_prefix, shed_out["seasonal"], shed_out["dialogue"]
                )
                final_system_prompt_list = prompt_layout.assemble_system_prompt(
                    zone_0, zone_1, zone_1b, zone_2
                )
                log.debug(
                    "Applied global prompt ceiling (%s/%s chars); shed_sections=%s",
                    len(final_system_prompt_list) + len(user_prompt),
                    budget.max_prompt_chars,
                    shed_sections,
                )
    log.debug("prompt zones %s sizes %s",
              prompt_layout.zone_fingerprints(zone_0, zone_1, zone_1b, zone_2),
              [len(z) for z in (zone_0, zone_1, zone_1b, zone_2)])
    total_prompt_chars = len(final_system_prompt_list) + len(user_prompt)
    est_prompt_tokens = budget.estimate_tokens(total_prompt_chars)
    log.debug(
        "prompt_budget profile=%s mode=%s lang=%s total_chars=%d est_tokens=%d zones=%s shed=%s",
        budget.prompt_profile,
        budget.mode.value if hasattr(budget.mode, "value") else str(budget.mode),
        budget.lang,
        total_prompt_chars,
        est_prompt_tokens,
        [len(z) for z in (zone_0, zone_1, zone_1b, zone_2)],
        shed_sections,
    )

    is_nsfw_flag = False if _has_child_romance_block else uses_nsfw_model(session.get("scenario"))
    response_schema = DeterministicCombatNarration if mode == "combat" else DeterministicTurnNarration

    if pre_state.ctx is not None:
        pre_state.ctx.phase_timings["prompt_build_ms"] = (
            float(pre_state.ctx.phase_timings.get("prompt_build_ms", 0.0) or 0.0)
            + (time.perf_counter() - t_prompt_start) * 1000.0
        )

    result = None
    t_llm_call = time.perf_counter()
    try:
        llm_client.set_last_stream_metrics(None)
        llm_client.record_prompt_budget_metrics(budget.prompt_profile, est_prompt_tokens, shed_sections)
        with llm_client.narration_sampling_context(session, is_nsfw=is_nsfw_flag):
            if stream_callback:
                result = await game_engine.call_llm_json_stream(
                    final_system_prompt_list, user_prompt,
                    on_narrative_token=stream_callback,
                    is_nsfw=is_nsfw_flag,
                    timeout=LLM_STREAM_TOTAL_DEADLINE,
                    response_model=response_schema,
                    system_zones=(zone_0, zone_1, zone_1b, zone_2),
                )
            else:
                result = await game_engine.call_llm_json(
                    final_system_prompt_list, user_prompt,
                    is_nsfw=is_nsfw_flag,
                    timeout=LLM_PASS2_TIMEOUT,
                    response_model=response_schema,
                    system_zones=(zone_0, zone_1, zone_1b, zone_2),
                )
    except Exception as llm_err:
        log.warning(
            "LLM generation pass failed during turn resolution (%s: %s). Activating deterministic fallback narration.",
            type(llm_err).__name__,
            llm_err,
        )
        result = {
            "is_fallback": True,
            "_is_fallback_narrative": True,
            "fallback_reason": "models_unavailable",
            "outcome_narrative": "",
            "next_narrative": "",
            "scene_title": session.get("scene_title") or "Continuing the Journey",
            "location": effective_location or session.get("current_location", ""),
            "choices": [],
            "next_choices": [],
        }
    finally:
        llm_client.clear_prompt_budget_metrics()
        llm_elapsed_ms = max(0.0, (time.perf_counter() - t_llm_call) * 1000.0)
        if pre_state.ctx is not None:
            try:
                stream_metrics = llm_client.get_last_stream_metrics()
            except Exception:
                stream_metrics = None
            if stream_metrics and stream_metrics.get("ttft_ms") is not None:
                pre_state.ctx.phase_timings["llm_ttft_ms"] = float(stream_metrics["ttft_ms"])
                pre_state.ctx.phase_timings["llm_stream_ms"] = float(stream_metrics.get("stream_ms") or 0.0)
            else:
                pre_state.ctx.phase_timings["llm_ttft_ms"] = llm_elapsed_ms
                pre_state.ctx.phase_timings["llm_stream_ms"] = 0.0
    return PromptAssemblyState(
        _next_prompt_epoch=_next_prompt_epoch,
        departing_for_schedule=departing_for_schedule,
        final_system_prompt_list=final_system_prompt_list,
        new_partners=new_partners,
        result=result,
        schedule_stay_choice=schedule_stay_choice,
        schedule_transition_choice=schedule_transition_choice,
        shed_sections=shed_sections,
        user_prompt=user_prompt,
        beat_inputs=beat_inputs,
        outcome_inputs=outcome_inputs,
        choice_focus_directive=_choice_focus_directive_pa,
        overhear_beat=_overhear_beat_meta_pa,
    )
