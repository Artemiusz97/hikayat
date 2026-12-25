"""Deterministic personalizer, live-world thread collector, and SDXL cue sanitizer for Living Starting Hooks."""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

import db
from content.scenario_data import (
    is_anomalous_high_school_scenario,
    is_anomalous_incursions_scenario,
    is_student_academic_session,
)
from mechanics.academics import (
    SESSION_WINDOWS,
    get_days_until_exam,
    get_term_for_season,
    is_regular_school_day,
    is_term_exam_day,
    resolve_class_slot,
)
from mechanics.world.calendar import (
    dedupe_sdxl_tag_chunks,
    evaluate_actor_thermal_comfort,
    inspect_actor_weather_readiness,
    normalize_season_length,
    parse_calendar_state,
    resolve_birthdays_for_date,
    resolve_calendar_date,
    resolve_current_weather,
    resolve_festivals_for_date,
    resolve_player_birthdays_for_date,
)

_EMPTY_WEAPON_TOKENS: frozenset[str] = frozenset(
    {"", "none", "unarmed", "empty", "empty hands", "n/a", "null", "fists", "bare hands"}
)
_VALID_HOLDING_POLICIES: frozenset[str] = frozenset({"weapon_or_prop", "scene_prop", "empty_hands"})

_WEAPON_PHRASE_RE = re.compile(
    r"\b("
    r"smart[- ]pistol|pistol|revolver|sidearm|handgun|firearm|gun|rifle|carbine|"
    r"shotgun|smg|submachine|sniper|blaster|cannon|crossbow|bow|dartgun|"
    r"katana|mono[- ]katana|sword|blade|dagger|knife|shiv|axe|hatchet|mace|hammer|"
    r"spear|halberd|glaive|rapier|saber|sabre|claymore|scythe|baton|crowbar|"
    r"staff|wand|rod|scepter|weapon|drawn\s+\w+|holstered\s+\w+"
    r")\b",
    re.IGNORECASE,
)
_PHANTOM_PISTOL_RE = re.compile(
    r"\b(smart[- ]pistol|drawn\s+pistol|sidearm|handgun|pistol)\b",
    re.IGNORECASE,
)

_RANGED_WEAPON_KW: tuple[str, ...] = (
    "pistol", "rifle", "bow", "crossbow", "gun", "smg", "shotgun", "sniper",
    "carbine", "blaster", "dart", "sling", "cannon", "revolver", "shuriken", "kunai",
)
_MAGIC_WEAPON_KW: tuple[str, ...] = (
    "staff", "wand", "grimoire", "tome", "orb", "talisman", "focus",
    "rod", "scepter", "sigil", "chime", "cyberdeck",
)
_MELEE_WEAPON_KW: tuple[str, ...] = (
    "katana", "sword", "blade", "dagger", "knife", "axe", "mace", "spear",
    "halberd", "hammer", "saber", "sabre", "club", "baton", "knuckle",
    "gauntlet", "whip", "scythe", "claymore", "rapier", "glaive", "crowbar", "pipe",
)

_CLASS_ANGLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "magic": (
        "mage", "wizard", "sorcerer", "warlock", "witch", "druid", "cleric",
        "shaman", "necromancer", "arcanist", "mystic", "esper", "exorcist",
        "thaumaturge", "ritualist", "netrunner", "technomancer", "psion",
    ),
    "stealth": (
        "rogue", "thief", "assassin", "ninja", "shadow", "infiltrator",
        "spy", "burglar", "phantom", "stalker", "ghost", "pickpocket",
    ),
    "ranged": (
        "ranger", "archer", "sniper", "gunslinger", "sharpshooter",
        "marksman", "gunner", "deadeye", "cowboy",
    ),
    "melee": (
        "samurai", "warrior", "fighter", "knight", "barbarian", "berserker",
        "monk", "brawler", "soldier", "guard", "enforcer", "ronin", "duelist",
        "gladiator", "vanguard", "striker", "paladin",
    ),
    "social": (
        "bard", "diplomat", "negotiator", "noble", "idol", "merchant",
        "face", "fixer", "envoy", "orator", "journalist", "student",
    ),
}

_STAT_LEAK_RE = re.compile(
    r"\[(?:ITEM|CONSUMABLE|GEAR|SPELLBOOK)_JSON\]"
    r"|\[[A-Z0-9_]+(?:_JSON|:[^\]]*)\]"
    r"|\b(?:DC|HP|MP|INIT|AC|DT|DR|ATK|DMG)\s*:?\s*\d+(?:\s*/\s*\d+)?\b"
    r"|\b\d+(?:\s*/\s*\d+)?\s*(?:HP|MP|DC|INIT|%)\b"
    r"|\b(?:DC|HP|MP|INIT)\b(?=\s|$|[:.,;])",
    re.IGNORECASE,
)

_RAIN_ARCHETYPES: frozenset[str] = frozenset({"light_rain", "heavy_rain", "thunderstorm"})
_SNOW_ARCHETYPES: frozenset[str] = frozenset({"light_snow", "heavy_snow", "blizzard"})
_OVERCAST_ARCHETYPES: frozenset[str] = frozenset({"overcast", "fog"})
_CLEAR_ARCHETYPES: frozenset[str] = frozenset({"clear", "partly_cloudy", "breeze", "heatwave"})

_FORBIDDEN_INDOOR_TOKENS: tuple[str, ...] = (
    "wet pavement",
    "falling rain",
    "falling snow",
    "raindrops on skin",
    "downpour",
    "puddle",
    "soaked floor",
)
_FORBIDDEN_NIGHT_TOKENS: tuple[str, ...] = (
    "bright morning sun",
    "morning sun",
    "morning light",
    "morning glow",
    "midday sun",
    "noon sun",
    "afternoon sun",
    "harsh sunlight",
    "bright sunlight",
    "sunny",
    "sun-drenched",
    "sunlit",
    "clear blue sky",
    "blue sky",
    "daylight",
    "daytime",
    "dawn light",
    "sunrise",
    "golden hour",
)
_FORBIDDEN_EVENING_TOKENS: tuple[str, ...] = (
    "bright morning sun",
    "morning sun",
    "morning light",
    "midday sun",
    "noon sun",
    "high noon",
    "dawn light",
    "sunrise",
    "bright daylight",
)
_FORBIDDEN_AFTERNOON_TOKENS: tuple[str, ...] = (
    "morning sun",
    "morning light",
    "dawn light",
    "sunrise",
    "midnight",
    "moonlight",
    "starry night",
    "nighttime",
    "night sky",
)
_FORBIDDEN_MORNING_TOKENS: tuple[str, ...] = (
    "midnight",
    "moonlight",
    "starry night",
    "nighttime",
    "night sky",
    "sunset",
    "dusk",
    "late night",
)
_FORBIDDEN_RAIN_CONFLICTS: tuple[str, ...] = (
    "bright sun",
    "sunny",
    "sunlit",
    "sun-drenched",
    "sunshine",
    "blue sky",
    "clear sky",
    "dry pavement",
    "dry street",
    "dry road",
    "dry asphalt",
    "dry ground",
    "dusty dry",
    "heatwave",
    "falling snow",
    "snowfall",
    "snow-covered",
    "blizzard",
)
_FORBIDDEN_SNOW_CONFLICTS: tuple[str, ...] = (
    "bright sun",
    "sunny",
    "sunlit",
    "sun-drenched",
    "sunshine",
    "blue sky",
    "clear sky",
    "heatwave",
    "warm breeze",
    "balmy",
    "scorching",
    "dry warm",
    "heavy rain",
    "light rain",
    "falling rain",
    "pouring rain",
    "rainy",
    "drizzle",
    "downpour",
    "raindrops",
)
_FORBIDDEN_OVERCAST_CONFLICTS: tuple[str, ...] = (
    "bright sun",
    "sunny",
    "sun-drenched",
    "bright sunlight",
    "harsh sunlight",
    "clear blue sky",
    "blue sky",
    "clear sky",
    "heatwave",
)
_FORBIDDEN_CLEAR_CONFLICTS: tuple[str, ...] = (
    "heavy rain",
    "downpour",
    "thunderstorm",
    "pouring rain",
    "light rain",
    "falling rain",
    "raindrops",
    "wet pavement",
    "drenched",
    "heavy snow",
    "falling snow",
    "blizzard",
    "snowstorm",
    "light snow",
)


def strip_stat_and_tag_leaks(text: str) -> str:
    """Remove raw stat numbers, DC/HP/MP/INIT tokens, and JSON envelope tags from prose cues."""
    cleaned = _STAT_LEAK_RE.sub("", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip(" ,;-|")


def _parse_json_mapping(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, Mapping):
                return dict(loaded)
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
    return {}


def _extract_item_name(raw_item: Any) -> str:
    if isinstance(raw_item, Mapping):
        candidate = str(raw_item.get("name") or raw_item.get("item_name") or "").strip()
    elif isinstance(raw_item, str):
        candidate = raw_item.strip()
    else:
        candidate = ""
    return "" if candidate.lower() in _EMPTY_WEAPON_TOKENS else candidate


def _extract_equipped_main_weapon(party_lead: Mapping[str, Any] | None) -> str:
    """Read equipped main weapon strictly from `party_lead` without guessing."""
    if not isinstance(party_lead, Mapping):
        return ""
    direct = _extract_item_name(party_lead.get("equipped_main_weapon"))
    if direct:
        return direct
    raw_eq = party_lead.get("equipment")
    if isinstance(raw_eq, str):
        eq_map = _parse_json_mapping(raw_eq)
    elif isinstance(raw_eq, Mapping):
        eq_map = raw_eq
    else:
        eq_map = {}
    if eq_map and "Main Weapon" in eq_map:
        return _extract_item_name(eq_map.get("Main Weapon"))
    return ""


def _extract_starting_prop_name(hook_ctx: Mapping[str, Any]) -> str:
    raw_prop = hook_ctx.get("starting_prop")
    if isinstance(raw_prop, Mapping):
        return str(raw_prop.get("name") or "").strip()
    return ""


def _coerce_stat(party_lead: Mapping[str, Any], *keys: str) -> float:
    stats_map = party_lead.get("stats") if isinstance(party_lead.get("stats"), Mapping) else {}
    for key in keys:
        val = party_lead.get(key)
        if val is None and stats_map:
            val = stats_map.get(key)
        if isinstance(val, bool) or val is None:
            continue
        try:
            return float(val)
        except (TypeError, ValueError):
            continue
    return 0.0


def _weapon_matches(weapon_low: str, keywords: tuple[str, ...]) -> bool:
    if not weapon_low:
        return False
    return any(kw in weapon_low for kw in keywords)


def classify_build_angle(party_lead: Mapping[str, Any] | None) -> str:
    """Classify the party lead's opening play angle as `melee|ranged|magic|social|stealth`."""
    if not isinstance(party_lead, Mapping):
        return "social"

    weapon_low = _extract_equipped_main_weapon(party_lead).lower()
    class_blob = " ".join(
        str(party_lead.get(k) or "").strip().lower()
        for k in ("char_class", "class_name", "role", "archetype", "background")
    )

    scores: dict[str, float] = {
        "social": 0.0,
        "melee": 0.0,
        "ranged": 0.0,
        "magic": 0.0,
        "stealth": 0.0,
    }

    if _weapon_matches(weapon_low, _RANGED_WEAPON_KW):
        scores["ranged"] += 4.0
    elif _weapon_matches(weapon_low, _MAGIC_WEAPON_KW):
        scores["magic"] += 4.0
    elif _weapon_matches(weapon_low, _MELEE_WEAPON_KW):
        scores["melee"] += 4.0

    for angle, kw_tuple in _CLASS_ANGLE_KEYWORDS.items():
        if any(kw in class_blob for kw in kw_tuple):
            scores[angle] += 3.0

    has_magic_kit = bool(
        party_lead.get("spells")
        or party_lead.get("innate_abilities")
        or party_lead.get("awakened_attribute")
    )
    if has_magic_kit:
        scores["magic"] += 2.0

    str_val = _coerce_stat(party_lead, "str_", "str", "STR")
    agi_val = _coerce_stat(party_lead, "agi", "AGI")
    int_val = _coerce_stat(party_lead, "int_", "int", "INT")
    cha_val = _coerce_stat(party_lead, "cha", "CHA")
    wis_val = _coerce_stat(party_lead, "wis", "WIS")
    end_val = _coerce_stat(party_lead, "end", "END")
    per_val = _coerce_stat(party_lead, "per", "perception", "PER")

    scores["melee"] += str_val * 0.5 + end_val * 0.15
    scores["ranged"] += agi_val * 0.35 + per_val * 0.25
    scores["magic"] += int_val * 0.4 + wis_val * 0.25
    scores["stealth"] += agi_val * 0.4 + per_val * 0.15
    scores["social"] += cha_val * 0.5 + wis_val * 0.15

    best_angle = "social"
    best_score = scores["social"]
    for angle in ("melee", "ranged", "magic", "stealth"):
        if scores[angle] > best_score:
            best_score = scores[angle]
            best_angle = angle
    return best_angle


def sync_initial_holding(
    initial_phys: Mapping[str, Any],
    party_lead: Mapping[str, Any] | None,
    hook_ctx: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a non-mutating copy of `initial_phys` with `holding` synced to the lead's real equipment."""
    synced: dict[str, Any] = dict(initial_phys or {})
    archetype = str(hook_ctx.get("archetype") or "").strip().lower()
    raw_policy = str(hook_ctx.get("holding_policy") or "").strip().lower()
    if raw_policy in _VALID_HOLDING_POLICIES:
        policy = raw_policy
    elif archetype == "hub_launchpad":
        policy = "scene_prop"
    else:
        policy = "weapon_or_prop"

    raw_holding = str(synced.get("holding") or "").strip()
    prop_name = _extract_starting_prop_name(hook_ctx)

    if policy == "empty_hands":
        synced["holding"] = "empty hands"
        return synced

    if policy == "scene_prop":
        if not raw_holding or _WEAPON_PHRASE_RE.search(raw_holding):
            synced["holding"] = prop_name if prop_name else "empty hands"
        return synced

    weapon = _extract_equipped_main_weapon(party_lead)
    if weapon:
        if not raw_holding or _WEAPON_PHRASE_RE.search(raw_holding):
            prefix = "drawn" if "drawn" in raw_holding.lower() or archetype == "in_media_res" else "ready"
            synced["holding"] = f"{prefix} {weapon}"
        return synced

    if not raw_holding or _WEAPON_PHRASE_RE.search(raw_holding):
        synced["holding"] = f"{prop_name} at the ready" if prop_name else "empty hands, ready"
    return synced


def _parse_macro_world_description(raw_desc: str) -> tuple[str, str, str]:
    macro_conflict = ""
    world_rumor = ""
    active_flashpoint = ""
    for raw_part in str(raw_desc or "").split("|"):
        part = raw_part.strip()
        if not part:
            continue
        low = part.lower()
        if low.startswith("current rumor:"):
            world_rumor = strip_stat_and_tag_leaks(part[len("current rumor:"):])
        elif low.startswith("rumor:"):
            world_rumor = strip_stat_and_tag_leaks(part[len("rumor:"):])
        elif low.startswith("flashpoint:"):
            active_flashpoint = strip_stat_and_tag_leaks(part[len("flashpoint:"):])
        elif not macro_conflict:
            macro_conflict = strip_stat_and_tag_leaks(part)
    return macro_conflict, world_rumor, active_flashpoint


def _resolve_origin_mode(session: Mapping[str, Any]) -> str:
    direct = str(session.get("origin_mode") or "").strip()
    if direct:
        return direct
    extra = _parse_json_mapping(session.get("extra") if session.get("extra") is not None else session.get("extra_json"))
    return str(extra.get("origin_mode") or "").strip()


def _format_minute_slot_hint(
    session_id: int,
    *,
    cal_date: Mapping[str, Any],
    current_minute: int,
    scen_key: str,
) -> str:
    year = int(cal_date.get("year") or 1)
    season = str(cal_date.get("season") or "autumn")
    dos = int(cal_date.get("day_of_season") or 1)
    slen = int(cal_date.get("season_length") or 21)
    if is_term_exam_day(year, season, dos, slen, scenario_key=scen_key):
        return "Term final exam day is today."

    days_left = get_days_until_exam(year, season, dos, slen, scenario_key=scen_key)
    min_of_day = int(current_minute or 0) % 1440
    if is_regular_school_day(year, season, dos, slen, scenario_key=scen_key):
        term = get_term_for_season(season)
        if min_of_day < SESSION_WINDOWS[1][0]:
            return "Classes begin later this morning."
        slot_num = 0
        if min_of_day <= SESSION_WINDOWS[1][3]:
            slot_num = 1
        elif min_of_day <= SESSION_WINDOWS[2][3]:
            slot_num = 2
        if slot_num > 0:
            slot_info = resolve_class_slot(session_id, term, dos, slot_num)
            subj = str(slot_info.get("subject") or "class").strip()
            room = str(slot_info.get("room_name") or "homeroom").strip()
            if slot_num == 1 and min_of_day < SESSION_WINDOWS[1][1]:
                return f"Homeroom and {subj} ({room}) are opening shortly."
            if slot_num == 1:
                return f"Morning session ({subj} in {room}) is underway."
            if min_of_day < SESSION_WINDOWS[2][0]:
                return f"Afternoon period ({subj} in {room}) begins later today."
            if min_of_day < SESSION_WINDOWS[2][1]:
                return f"Afternoon period ({subj} in {room}) starts soon."
            return f"Afternoon session ({subj} in {room}) is underway."

    if days_left == 0:
        return "Term final exam day is imminent."
    if days_left == 1:
        return "Term final exams arrive tomorrow."
    return "Regular school schedule resumes next session day."


def _extract_semester_arc_line(session_id: int) -> str:
    if session_id <= 0:
        return ""
    try:
        events = db.get_world_events(session_id, entity_type="macro_event") or []
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        events = []

    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        if str(ev.get("status") or "active").strip().lower() != "active":
            continue
        meta = _parse_json_mapping(ev.get("metadata") if ev.get("metadata") is not None else ev.get("metadata_json"))
        ek = str(ev.get("event_key") or "").strip().lower()
        tk = str(ev.get("template_key") or "").strip().lower()
        if meta.get("is_semester_arc") or meta.get("arc_id") or ek.startswith(("hs_arc_", "semester_arc_")) or tk.startswith(("hs_arc_", "semester_arc_")):
            title = str(ev.get("title") or ev.get("name") or meta.get("title") or "active semester arc").strip()
            return strip_stat_and_tag_leaks(title)

    try:
        acad_state = db.get_academic_state(session_id)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        acad_state = None
    if isinstance(acad_state, Mapping):
        outcomes = _parse_json_mapping(acad_state.get("arc_outcomes_json"))
        active_arc = outcomes.get("active_arc")
        if isinstance(active_arc, Mapping) and str(active_arc.get("status") or "active").strip().lower() == "active":
            title = str(active_arc.get("title") or active_arc.get("arc_id") or "active semester arc").strip()
            return strip_stat_and_tag_leaks(title)
    return ""


def collect_live_world_threads(
    session: Mapping[str, Any],
    party_lead: Mapping[str, Any] | None,
    *,
    current_day: int,
    current_minute: int,
    scen_key: str,
) -> dict[str, Any]:
    """Collect stat-free live world threads for Turn-0 hook hydration across optional subsystems."""
    threads: dict[str, Any] = {
        "macro_conflict": "",
        "world_rumor": "",
        "active_flashpoint": "",
        "weather_line": "",
        "festival_line": "",
        "birthday_line": "",
        "semester_arc_line": "",
        "class_countdown_line": "",
        "awakened_omen_line": "",
        "comfort_note": "",
    }
    sess_map = session if isinstance(session, Mapping) else {}
    safe_scen = str(scen_key or sess_map.get("scenario") or "fantasy").strip()
    origin_mode = _resolve_origin_mode(sess_map)
    try:
        sid = int(sess_map.get("id") or 0)
    except (TypeError, ValueError):
        sid = 0

    cal_state = parse_calendar_state(sess_map.get("calendar_state_json") or sess_map.get("calendar_state"))
    season_length = normalize_season_length(sess_map.get("season_length"))
    is_indoor = bool(sess_map.get("is_indoor"))

    # 1-3: Macro world state from lorebook
    if sid > 0:
        macro_entry: dict[str, Any] | None = None
        try:
            macro_entry = db.get_lorebook_entity(sid, "_macro_world_state")
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            macro_entry = None
        if isinstance(macro_entry, Mapping) and macro_entry.get("description"):
            macro_conflict, world_rumor, active_flashpoint = _parse_macro_world_description(
                str(macro_entry.get("description") or "")
            )
            threads["macro_conflict"] = macro_conflict
            threads["world_rumor"] = world_rumor
            threads["active_flashpoint"] = active_flashpoint

    # 4: Calendar & live weather
    cal_date: dict[str, Any] = {}
    weather_active: dict[str, Any] = {}
    try:
        cal_date = resolve_calendar_date(current_day, season_length=season_length, calendar_state=cal_state)
        weather_state = resolve_current_weather(
            sid,
            current_day,
            current_minute,
            season_length=season_length,
            calendar_state=cal_state,
            scenario_key=safe_scen,
            is_indoor=is_indoor,
            include_forecast=False,
        )
        raw_active = weather_state.get("active")
        weather_active = dict(raw_active) if isinstance(raw_active, Mapping) else {}
        label = str(weather_active.get("label") or "").strip()
        period = str(weather_active.get("period") or "").strip().lower()
        feel = str(weather_active.get("feel_label") or weather_active.get("feel_band") or "").strip()
        detail_parts = [p for p in (period, feel.lower() if feel else "") if p]
        if label:
            weather_raw = f"{label} ({', '.join(detail_parts)})" if detail_parts else label
            threads["weather_line"] = strip_stat_and_tag_leaks(weather_raw)
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        cal_date = {}
        weather_active = {}

    # 5 & 9: Festivals and occult omens
    occult_cue = ""
    if cal_date:
        is_adult_ahs = bool(
            is_anomalous_incursions_scenario(safe_scen)
            or (is_anomalous_high_school_scenario(safe_scen) and origin_mode.lower() in ("adult_agent", "adult"))
        )
        try:
            bundle = resolve_festivals_for_date(cal_date, safe_scen, is_adult_ahs=is_adult_ahs)
            events = bundle.get("all_events") or ()
            for ev in events:
                if not isinstance(ev, Mapping):
                    continue
                if bool(ev.get("is_occult")) and not occult_cue:
                    occult_cue = strip_stat_and_tag_leaks(
                        str(ev.get("llm_cue") or ev.get("title") or "")
                    )
                if not threads["festival_line"]:
                    if bool(ev.get("is_masked_omen")):
                        if not occult_cue:
                            occult_cue = strip_stat_and_tag_leaks(str(ev.get("llm_cue") or ""))
                        continue
                    title = str(ev.get("title") or ev.get("id") or "").strip()
                    if title:
                        threads["festival_line"] = strip_stat_and_tag_leaks(title)
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            occult_cue = ""

    # 6: Birthdays
    if cal_date:
        bday_names: list[str] = []
        if sid > 0:
            try:
                contacts = db.get_contacts(sid, resolve_relations=False, ensure_scene=False) or []
                for bday in resolve_birthdays_for_date(sid, cal_date, contacts):
                    nm = str(bday.get("name") or bday.get("npc_key") or "").strip()
                    if nm and nm not in bday_names:
                        bday_names.append(strip_stat_and_tag_leaks(nm))
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass
        if isinstance(party_lead, Mapping):
            try:
                for pbday in resolve_player_birthdays_for_date(cal_date, [party_lead]):
                    nm = str(pbday.get("name") or "").strip()
                    if nm and nm not in bday_names:
                        bday_names.append(strip_stat_and_tag_leaks(nm))
            except (NameError, UnboundLocalError, ImportError):
                raise
            except Exception:
                pass
        if bday_names:
            threads["birthday_line"] = f"Birthday today: {', '.join(bday_names)}"

    # 7-8: Academic semester arc & class countdown
    is_academic = False
    try:
        is_academic = bool(is_student_academic_session(safe_scen, origin_mode))
    except (NameError, UnboundLocalError, ImportError):
        raise
    except Exception:
        is_academic = False
    if is_academic and cal_date:
        try:
            threads["class_countdown_line"] = strip_stat_and_tag_leaks(
                _format_minute_slot_hint(
                    sid,
                    cal_date=cal_date,
                    current_minute=current_minute,
                    scen_key=safe_scen,
                )
            )
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass
        threads["semester_arc_line"] = _extract_semester_arc_line(sid)

    # 9: Awakened omen line
    if occult_cue:
        threads["awakened_omen_line"] = occult_cue
    elif (
        is_anomalous_high_school_scenario(safe_scen)
        or is_anomalous_incursions_scenario(safe_scen)
        or (
            isinstance(party_lead, Mapping)
            and bool(party_lead.get("awakened_attribute") or party_lead.get("hidden_awakened"))
        )
    ):
        threads["awakened_omen_line"] = "A faint resonant hum lingers beneath the ordinary noise of the district."

    # 10: Thermal comfort note (zero HP drain, prose cue only)
    if weather_active:
        try:
            lead_map = party_lead if isinstance(party_lead, Mapping) else {}
            readiness = inspect_actor_weather_readiness(
                lead_map.get("equipment") or lead_map.get("equipped") or (),
                lead_map.get("inventory") or (),
                lead_map.get("physical_state") if isinstance(lead_map.get("physical_state"), Mapping) else None,
            )
            comfort = evaluate_actor_thermal_comfort(
                weather_archetype=str(weather_active.get("archetype") or "clear"),
                feel_band=str(weather_active.get("feel_band") or "mild"),
                overlay_profile=str(weather_active.get("overlay_profile") or "standard"),
                is_indoor=is_indoor,
                readiness=readiness,
                location_text=str(sess_map.get("current_location") or ""),
                species=str(lead_map.get("species") or lead_map.get("race") or ""),
            )
            cues = comfort.get("prose_cues") or ()
            if cues:
                threads["comfort_note"] = strip_stat_and_tag_leaks(str(cues[0]))
        except (NameError, UnboundLocalError, ImportError):
            raise
        except Exception:
            pass

    return threads


def sanitize_opening_visual_cues(
    raw_cues: str,
    *,
    weather_ctx: Mapping[str, Any] | None,
    time_phase: str,
    space_role: str = "",
    party_lead: Mapping[str, Any] | None = None,
) -> str:
    """Sanitize opening SDXL visual cues so weather, time-of-day, shelter, and weapon match Day-1 state."""
    ctx_map = weather_ctx if isinstance(weather_ctx, Mapping) else {}
    raw_active = ctx_map.get("active")
    active = raw_active if isinstance(raw_active, Mapping) else ctx_map

    arch = str(active.get("archetype") or "").strip().lower()
    label = str(active.get("label") or "").strip()
    is_indoor = bool(active.get("is_indoor") or ctx_map.get("is_indoor"))
    phase_low = str(time_phase or "").strip().lower()
    role_low = str(space_role or "").strip().lower()

    forbidden: list[str] = []
    appended: list[str] = []

    if is_indoor:
        forbidden.extend(_FORBIDDEN_INDOOR_TOKENS)

    if phase_low in ("night", "midnight", "late_night"):
        forbidden.extend(_FORBIDDEN_NIGHT_TOKENS)
        appended.append("nighttime")
    elif phase_low in ("evening", "dusk", "sunset"):
        forbidden.extend(_FORBIDDEN_EVENING_TOKENS)
        appended.append("evening dusk light")
    elif phase_low in ("afternoon", "midday", "noon"):
        forbidden.extend(_FORBIDDEN_AFTERNOON_TOKENS)
        appended.append("afternoon light")
    elif phase_low in ("morning", "dawn", "sunrise"):
        forbidden.extend(_FORBIDDEN_MORNING_TOKENS)
        appended.append("morning light")

    label_low = label.lower() if label else arch.replace("_", " ")
    if arch in _RAIN_ARCHETYPES:
        forbidden.extend(_FORBIDDEN_RAIN_CONFLICTS)
        if is_indoor:
            custom_tag = str(active.get("sdxl_indoor_tags") or "").strip()
            appended.append(custom_tag or f"sheltered interior, {label_low or 'rain'} outside window")
        else:
            custom_tag = str(active.get("sdxl_outdoor_tags") or "").strip()
            appended.append(custom_tag or f"{label_low or 'rain'}, wet surfaces")
    elif arch in _SNOW_ARCHETYPES:
        forbidden.extend(_FORBIDDEN_SNOW_CONFLICTS)
        if is_indoor:
            custom_tag = str(active.get("sdxl_indoor_tags") or "").strip()
            appended.append(custom_tag or f"sheltered interior, {label_low or 'snow'} outside window")
        else:
            custom_tag = str(active.get("sdxl_outdoor_tags") or "").strip()
            appended.append(custom_tag or f"{label_low or 'snow'}, cold winter atmosphere")
    elif arch in _OVERCAST_ARCHETYPES:
        forbidden.extend(_FORBIDDEN_OVERCAST_CONFLICTS)
        custom_key = "sdxl_indoor_tags" if is_indoor else "sdxl_outdoor_tags"
        custom_tag = str(active.get(custom_key) or "").strip()
        if custom_tag:
            appended.append(custom_tag)
        elif arch == "fog":
            appended.append("misty fog outside window" if is_indoor else "misty fog")
        else:
            appended.append("overcast diffused light")
    elif arch in _CLEAR_ARCHETYPES:
        forbidden.extend(_FORBIDDEN_CLEAR_CONFLICTS)
        custom_key = "sdxl_indoor_tags" if is_indoor else "sdxl_outdoor_tags"
        custom_tag = str(active.get(custom_key) or "").strip()
        if custom_tag and not (phase_low in ("night", "midnight", "late_night") and "sun" in custom_tag.lower()):
            appended.append(custom_tag)
        elif not is_indoor and arch == "clear" and phase_low in ("night", "midnight", "late_night"):
            appended.append("clear night sky")

    if role_low == "alcove":
        appended.append("intimate alcove framing")

    if party_lead is not None:
        weapon_low = _extract_equipped_main_weapon(party_lead).lower()
        if "pistol" not in weapon_low and "sidearm" not in weapon_low and "handgun" not in weapon_low:
            if _PHANTOM_PISTOL_RE.search(str(raw_cues or "")):
                forbidden.extend(("smart-pistol", "smart pistol", "drawn pistol", "pistol", "handgun", "sidearm"))

    chunks: list[str] = [str(raw_cues or ""), *appended]
    return dedupe_sdxl_tag_chunks(chunks, forbidden_tokens=forbidden)


__all__ = [
    "classify_build_angle",
    "collect_live_world_threads",
    "sanitize_opening_visual_cues",
    "strip_stat_and_tag_leaks",
    "sync_initial_holding",
]
